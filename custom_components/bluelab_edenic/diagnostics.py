"""Diagnostics support for Bluelab Edenic."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import EdenicConfigEntry
from .const import CONF_API_KEY, CONF_ORG_ID

TO_REDACT = {
    CONF_API_KEY,
    CONF_ORG_ID,
    "organisationId",
    "organizationId",
    "userId",
    "Authorization",
    "title",
}

TO_REDACT_RAW_DEVICE = TO_REDACT | {"name"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EdenicConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry with sensitive fields redacted."""
    coordinator = entry.runtime_data
    devices_dump: dict[str, Any] = {}

    if coordinator.data:
        for device_id, dev in coordinator.data.items():
            devices_dump[device_id] = {
                "name": dev.name,
                "model": dev.model,
                "sw_version": dev.sw_version,
                "telemetry": dev.telemetry,
                "last_reading": dev.last_reading.isoformat() if dev.last_reading else None,
                "alarms": dev.alarms,
                "settings": dev.settings,
                "probe_status": dev.telemetry_status,
                "targets": coordinator.targets.get(device_id, {}),
                "dosing_runtime": {
                    event: {**info, "last_on": info["last_on"].isoformat() if info.get("last_on") else None}
                    for event, info in coordinator.runtime.get(device_id, {}).items()
                },
                "raw_device": async_redact_data(dev.raw_device, TO_REDACT_RAW_DEVICE),
            }

    return async_redact_data(
        {
            "config_entry": {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "devices": devices_dump,
        },
        TO_REDACT,
    )
