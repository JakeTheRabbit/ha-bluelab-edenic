"""Async client for the Bluelab Edenic v1 REST API."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

DEFAULT_API_BASE_URL = "https://api.edenic.io/api/v1"
DEFAULT_API_TIMEOUT = 20


class EdenicApiError(Exception):
    """Base exception for Edenic API errors."""


class EdenicAuthError(EdenicApiError):
    """Raised when the API key or organization ID is rejected (401/403)."""


class EdenicRateLimitError(EdenicApiError):
    """Raised when the Edenic API returns HTTP 429 Too Many Requests."""


class EdenicConnectionError(EdenicApiError):
    """Raised on network or timeout errors communicating with Edenic."""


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
                            "Edenic API rate limit exceeded (max 1 telemetry req/min/device)"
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
        except (EdenicApiError,):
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
    ) -> dict[str, list[dict[str, Any]]]:
        """Fetch the latest telemetry for a device."""
        params = {"keys": ",".join(keys)} if keys else None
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

    async def async_validate_credentials(self) -> list[dict[str, Any]]:
        """Validate organization ID and API key by listing devices."""
        return await self.async_get_devices()
