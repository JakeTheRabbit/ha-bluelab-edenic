"""Async client for the Bluelab Edenic v1 REST API."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import time
from typing import Any

import aiohttp

DEFAULT_API_BASE_URL = "https://api.edenic.io/api/v1"
DEFAULT_API_TIMEOUT = 20

# Edenic allows one call per minute per device on each rate-limited endpoint.
RATE_LIMIT_SECONDS = 61.0


class EdenicApiError(Exception):
    """Base exception for Edenic API errors."""


class EdenicAuthError(EdenicApiError):
    """Raised when the API key or organization ID is rejected (401/403)."""


class EdenicRateLimitError(EdenicApiError):
    """Raised when the Edenic API returns HTTP 429 Too Many Requests."""


class EdenicThrottledError(EdenicRateLimitError):
    """Raised locally when a call is skipped to stay inside the rate limit."""


class EdenicConnectionError(EdenicApiError):
    """Raised on network or timeout errors communicating with Edenic."""


class EdenicUnsupportedError(EdenicApiError):
    """Raised when an endpoint is not available for a device (HTTP 400/404)."""


class _RateLimiter:
    """Spaces calls so each (device, endpoint) pair is hit at most once per window."""

    def __init__(self, window: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._window = window
        self._clock = clock
        self._last: dict[tuple[str, str], float] = {}
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    def wait_time(self, bucket: tuple[str, str]) -> float:
        """Return seconds until the bucket may be called again."""
        last = self._last.get(bucket)
        if last is None:
            return 0.0
        return max(0.0, self._window - (self._clock() - last))

    async def acquire(self, bucket: tuple[str, str], wait: bool) -> None:
        """Reserve a call slot, waiting if needed (or raising if wait is False)."""
        lock = self._locks.setdefault(bucket, asyncio.Lock())
        async with lock:
            delay = self.wait_time(bucket)
            if delay > 0:
                if not wait:
                    raise EdenicThrottledError(
                        f"Skipped call to avoid the Edenic rate limit ({delay:.0f}s left)"
                    )
                await asyncio.sleep(delay)
            self._last[bucket] = self._clock()


class EdenicApiClient:
    """Async HTTP client for Edenic by Bluelab (https://api-docs.edenic.io)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        organization_id: str,
        api_key: str,
        base_url: str = DEFAULT_API_BASE_URL,
        timeout: int = DEFAULT_API_TIMEOUT,
    ) -> None:
        """Initialize the Edenic API client."""
        self._session = session
        self._org_id = organization_id.strip()
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self.limiter = _RateLimiter(RATE_LIMIT_SECONDS)

    @property
    def organization_id(self) -> str:
        """Return the organization UUID."""
        return self._org_id

    def _headers(self) -> dict[str, str]:
        """Return headers required by the Edenic API (raw key, no Bearer prefix)."""
        return {
            "Authorization": self._api_key,
            "Accept": "application/json",
        }

    async def _request(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Perform an authenticated GET request against the Edenic API."""
        url = f"{self._base_url}/{path.lstrip('/')}"
        try:
            async with asyncio.timeout(self._timeout):
                async with self._session.get(
                    url,
                    headers=self._headers(),
                    params=params,
                ) as response:
                    if response.status in (401, 403):
                        text = await response.text()
                        raise EdenicAuthError(
                            f"Authentication failed ({response.status}): {text}"
                        )
                    if response.status == 429:
                        raise EdenicRateLimitError(
                            "Edenic API rate limit exceeded (1 request/minute/device)"
                        )
                    if response.status in (400, 404):
                        text = await response.text()
                        raise EdenicUnsupportedError(
                            f"Edenic API rejected {path} ({response.status}): {text}"
                        )
                    if response.status >= 400:
                        text = await response.text()
                        raise EdenicApiError(
                            f"Edenic API error {response.status} for {path}: {text}"
                        )
                    try:
                        return await response.json(content_type=None)
                    except (ValueError, TypeError) as err:
                        raise EdenicApiError(
                            f"Invalid JSON response from Edenic API ({path}): {err}"
                        ) from err
        except EdenicApiError:
            raise
        except TimeoutError as err:
            raise EdenicConnectionError(
                f"Timeout communicating with Edenic API ({path})"
            ) from err
        except aiohttp.ClientError as err:
            raise EdenicConnectionError(
                f"Network error communicating with Edenic API ({path}): {err}"
            ) from err

    async def async_get_devices(self) -> list[dict[str, Any]]:
        """Fetch all non-deleted devices belonging to the organization."""
        data = await self._request(f"device/{self._org_id}")
        if not isinstance(data, list):
            raise EdenicApiError(f"Unexpected /device response type: {type(data).__name__}")
        return [d for d in data if isinstance(d, dict) and not d.get("deleted", False)]

    async def async_get_telemetry(
        self,
        device_id: str,
        keys: list[str] | None = None,
        *,
        wait: bool = False,
    ) -> dict[str, list[dict[str, Any]]]:
        """Fetch the latest telemetry for a device."""
        await self.limiter.acquire((device_id, "telemetry"), wait)
        params = {"keys": ",".join(keys)} if keys else None
        data = await self._request(f"telemetry/{device_id}", params=params)
        if not isinstance(data, dict):
            return {}
        return data

    async def async_get_telemetry_history(
        self,
        device_id: str,
        keys: list[str],
        start_ms: int,
        end_ms: int,
        interval_ms: int | None = None,
        agg: str = "AVG",
    ) -> dict[str, list[dict[str, Any]]]:
        """Fetch telemetry history (max 500 points per call).

        Shares the telemetry rate limit, so this waits for a free slot.
        """
        params: dict[str, Any] = {
            "keys": ",".join(keys),
            "startTs": int(start_ms),
            "endTs": int(end_ms),
            "agg": agg,
            "orderBy": "ASC",
        }
        if interval_ms and agg != "NONE":
            params["interval"] = int(interval_ms)
        await self.limiter.acquire((device_id, "telemetry"), True)
        data = await self._request(f"telemetry/{device_id}", params=params)
        if not isinstance(data, dict):
            return {}
        return data

    async def async_get_device_attributes(
        self,
        device_id: str,
        keys: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch current device attributes (alarms and settings)."""
        params = {"keys": ",".join(keys)} if keys else None
        data = await self._request(f"device-attribute/{device_id}", params=params)
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]

    async def async_get_runtime(
        self,
        device_id: str,
        start_ms: int,
        end_ms: int,
    ) -> list[dict[str, Any]]:
        """Fetch automation runtimes (Pro Controller, pH Controller, IntelliDose only)."""
        await self.limiter.acquire((device_id, "automation"), False)
        data = await self._request(
            f"device-automation-event/runtime/{device_id}",
            params={"startTs": int(start_ms), "endTs": int(end_ms)},
        )
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]

    async def async_validate_credentials(self) -> list[dict[str, Any]]:
        """Validate organization ID and API key by listing devices."""
        return await self.async_get_devices()
