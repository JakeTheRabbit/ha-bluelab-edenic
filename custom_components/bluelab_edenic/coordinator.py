"""DataUpdateCoordinator for Bluelab Edenic."""

from __future__ import annotations

from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    EdenicApiClient,
    EdenicApiError,
    EdenicAuthError,
    EdenicThrottledError,
    EdenicUnsupportedError,
)
from .const import (
    CONF_INCLUDE_EMPTY_DEVICES,
    CONF_SCAN_INTERVAL,
    CONF_STALE_MINUTES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STALE_MINUTES,
    DEFAULT_TARGETS,
    DEVICE_LIST_REFRESH_INTERVAL,
    DOMAIN,
    DOSING_REFRESH_SECONDS,
    EVENT_DEVICE_TRIGGER,
    MEASUREMENTS,
)
from .models import EdenicDeviceData, parse_device_snapshot, parse_runtime

_LOGGER = logging.getLogger(__name__)

RANGE_LOW = "low"
RANGE_HIGH = "high"
RANGE_OK = "ok"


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
        self.stale_seconds: int = (
            entry.options.get(CONF_STALE_MINUTES, DEFAULT_STALE_MINUTES) * 60
        )
        self._cached_devices: list[dict[str, Any]] = []
        self._poll_count = 0

        # Local target ranges, written by the number platform.
        self.targets: dict[str, dict[str, list[float]]] = {}
        # Dosing runtimes for controllers: {device_id: {event_name: {...}}}.
        self.runtime: dict[str, dict[str, dict[str, Any]]] = {}
        self._runtime_polled: dict[str, float] = {}
        self._runtime_unsupported: set[str] = set()
        # Last evaluated states, used to fire device triggers on transitions.
        self._last_states: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ polling

    async def _async_update_data(self) -> dict[str, EdenicDeviceData]:
        """Fetch latest data for all devices in the organization."""
        try:
            if not self._cached_devices or self._poll_count % DEVICE_LIST_REFRESH_INTERVAL == 0:
                self._cached_devices = await self.client.async_get_devices()
            self._poll_count += 1
        except EdenicAuthError as err:
            raise ConfigEntryAuthFailed("Edenic API key is invalid or expired") from err
        except EdenicApiError as err:
            raise UpdateFailed(f"Failed to list Edenic devices: {err}") from err

        result: dict[str, EdenicDeviceData] = {}
        previous = self.data or {}
        succeeded = 0
        last_error: Exception | None = None

        for raw_device in self._cached_devices:
            device_id = str(raw_device["id"])
            try:
                raw_telemetry = await self.client.async_get_telemetry(device_id)
                raw_attributes = await self.client.async_get_device_attributes(device_id)
            except EdenicAuthError as err:
                raise ConfigEntryAuthFailed("Edenic API key is invalid or expired") from err
            except EdenicThrottledError:
                # A history import is using this device's slot; keep the last snapshot.
                succeeded += 1
                if device_id in previous:
                    result[device_id] = previous[device_id]
                continue
            except EdenicApiError as err:
                last_error = err
                _LOGGER.warning("Error updating Edenic device %s: %s", device_id, err)
                if device_id in previous:
                    result[device_id] = previous[device_id]
                continue

            succeeded += 1
            snapshot = parse_device_snapshot(raw_device, raw_telemetry, raw_attributes)
            if snapshot.has_data or self.include_empty_devices:
                result[device_id] = snapshot
                if snapshot.has_data and supports_dosing(snapshot):
                    await self._async_update_runtime(device_id)

        if self._cached_devices and succeeded == 0:
            raise UpdateFailed(
                f"Failed to update all {len(self._cached_devices)} Edenic device(s): {last_error}"
            ) from last_error

        return result

    async def _async_update_runtime(self, device_id: str) -> None:
        """Refresh today's dosing runtime for a controller, at most every few minutes."""
        if device_id in self._runtime_unsupported:
            return
        now = time.monotonic()
        if now - self._runtime_polled.get(device_id, -DOSING_REFRESH_SECONDS) < DOSING_REFRESH_SECONDS:
            return
        start = dt_util.start_of_local_day()
        try:
            payload = await self.client.async_get_runtime(
                device_id,
                int(start.timestamp() * 1000),
                int(dt_util.utcnow().timestamp() * 1000),
            )
        except EdenicUnsupportedError:
            _LOGGER.debug("Device %s does not report dosing runtime", device_id)
            self._runtime_unsupported.add(device_id)
            return
        except EdenicThrottledError:
            return
        except EdenicApiError as err:
            _LOGGER.debug("Dosing runtime update failed for %s: %s", device_id, err)
            return
        self._runtime_polled[device_id] = now
        self.runtime[device_id] = parse_runtime(payload)

    # --------------------------------------------------------- derived states

    def target(self, device_id: str, measurement: str) -> list[float]:
        """Return the [low, high] target range for a measurement."""
        device_targets = self.targets.setdefault(device_id, {})
        if measurement not in device_targets:
            device_targets[measurement] = list(DEFAULT_TARGETS[measurement])
        return device_targets[measurement]

    def range_state(self, device_id: str, measurement: str) -> str | None:
        """Return 'low', 'high' or 'ok' for a measurement against its target range."""
        data = (self.data or {}).get(device_id)
        if data is None or measurement not in data.telemetry:
            return None
        probe = data.telemetry_status.get(measurement)
        if probe == "under_range":
            return RANGE_LOW
        if probe == "over_range":
            return RANGE_HIGH
        try:
            value = float(data.telemetry[measurement])
        except (TypeError, ValueError):
            return None
        low, high = self.target(device_id, measurement)
        if value < low:
            return RANGE_LOW
        if value > high:
            return RANGE_HIGH
        return RANGE_OK

    def is_online(self, device_id: str) -> bool | None:
        """Return True when the device has reported within the stale window."""
        data = (self.data or {}).get(device_id)
        if data is None:
            return None
        age = data.reading_age(dt_util.utcnow())
        if age is None:
            return None
        return age <= self.stale_seconds

    # ------------------------------------------------------- device triggers

    @callback
    def async_evaluate_triggers(self) -> None:
        """Compare derived states with the previous run and fire trigger events."""
        if not self.data:
            return
        registry = dr.async_get(self.hass)
        for device_id, data in self.data.items():
            states: dict[str, Any] = {f"alarm:{key}": on for key, on in data.alarms.items()}
            for measurement in MEASUREMENTS:
                states[f"range:{measurement}"] = self.range_state(device_id, measurement)
            states["online"] = self.is_online(device_id)

            previous = self._last_states.get(device_id)
            self._last_states[device_id] = states
            if previous is None:
                continue

            device = find_device(registry, device_id, self.config_entry.entry_id)
            if device is None:
                continue
            for key, value in states.items():
                old = previous.get(key)
                if old is None or value is None or old == value:
                    continue
                trigger = _transition_trigger(key, old, value)
                if trigger is None:
                    continue
                trigger_type, extra = trigger
                self.hass.bus.async_fire(
                    EVENT_DEVICE_TRIGGER,
                    {"device_id": device.id, "type": trigger_type, **extra},
                )

    @callback
    def _async_refresh_finished(self) -> None:
        """Evaluate triggers after every refresh."""
        super()._async_refresh_finished()
        self.async_evaluate_triggers()


def find_device(
    registry: dr.DeviceRegistry, device_id: str, entry_id: str
) -> dr.DeviceEntry | None:
    """Look up a Bluelab device, using the per-entry lookup on newer Home Assistant."""
    if hasattr(registry, "async_get_device_by_identifier"):
        return registry.async_get_device_by_identifier((DOMAIN, device_id), entry_id)
    return registry.async_get_device(identifiers={(DOMAIN, device_id)})


def supports_dosing(data: EdenicDeviceData) -> bool:
    """Return True for device types that run dosing automations."""
    return "guardian" not in data.model.lower()


def _transition_trigger(key: str, old: Any, new: Any) -> tuple[str, dict[str, Any]] | None:
    """Map a state change to a device trigger type and extra event data."""
    if key.startswith("alarm:"):
        alarm = key.split(":", 1)[1].removeprefix("alarm.")
        return ("alarm_raised" if new else "alarm_cleared"), {"alarm": alarm}
    if key.startswith("range:"):
        measurement = key.split(":", 1)[1]
        if new == RANGE_OK:
            return f"{measurement}_back_in_range", {}
        if old == RANGE_OK:
            return f"{measurement}_out_of_range", {"direction": new}
        return None
    if key == "online":
        return ("online" if new else "offline"), {}
    return None
