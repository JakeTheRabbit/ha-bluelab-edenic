"""DataUpdateCoordinator for Bluelab Edenic."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    EdenicApiClient,
    EdenicApiError,
    EdenicAuthError,
    EdenicConnectionError,
    EdenicRateLimitError,
)
from .const import (
    CONF_INCLUDE_EMPTY_DEVICES,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEVICE_LIST_REFRESH_INTERVAL,
    DOMAIN,
)
from .models import EdenicDeviceData, parse_device_snapshot

_LOGGER = logging.getLogger(__name__)


class EdenicDataUpdateCoordinator(DataUpdateCoordinator[dict[str, EdenicDeviceData]]):
    """Coordinator that polls Bluelab Edenic devices, telemetry, and attributes."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        client: EdenicApiClient,
        entry: ConfigEntry,
    ) -> None:
        """Initialize the coordinator."""
        scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self.include_empty_devices: bool = entry.options.get(
            CONF_INCLUDE_EMPTY_DEVICES, False
        )
        self._cached_devices: list[dict[str, Any]] = []
        self._poll_count = 0

    async def _async_update_data(self) -> dict[str, EdenicDeviceData]:
        """Fetch latest data for all devices in the organization."""
        try:
            if not self._cached_devices or self._poll_count % DEVICE_LIST_REFRESH_INTERVAL == 0:
                self._cached_devices = await self.client.async_get_devices()
            self._poll_count += 1
        except EdenicAuthError as err:
            raise ConfigEntryAuthFailed(
                "Edenic API key is invalid or expired"
            ) from err
        except (EdenicConnectionError, EdenicApiError) as err:
            raise UpdateFailed(f"Failed to list Edenic devices: {err}") from err

        result: dict[str, EdenicDeviceData] = {}
        previous = self.data or {}
        succeeded = 0
        failed = 0
        last_error: Exception | None = None

        for raw_device in self._cached_devices:
            device_id = str(raw_device["id"])
            try:
                raw_telemetry = await self.client.async_get_telemetry(device_id)
                raw_attributes = await self.client.async_get_device_attributes(device_id)
            except EdenicAuthError as err:
                raise ConfigEntryAuthFailed(
                    "Edenic API key is invalid or expired"
                ) from err
            except EdenicRateLimitError as err:
                failed += 1
                last_error = err
                _LOGGER.warning(
                    "Rate limit hit for Edenic device %s; keeping previous data",
                    device_id,
                )
                if device_id in previous:
                    result[device_id] = previous[device_id]
                continue
            except (EdenicConnectionError, EdenicApiError) as err:
                failed += 1
                last_error = err
                _LOGGER.warning(
                    "Error updating Edenic device %s: %s", device_id, err
                )
                if device_id in previous:
                    result[device_id] = previous[device_id]
                continue

            succeeded += 1
            snapshot = parse_device_snapshot(raw_device, raw_telemetry, raw_attributes)
            if snapshot.has_data or self.include_empty_devices:
                result[device_id] = snapshot

        if self._cached_devices and succeeded == 0:
            raise UpdateFailed(
                f"Failed to update all {failed} Edenic device(s): {last_error}"
            ) from last_error

        return result
