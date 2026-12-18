"""Describe Bluelab Edenic events in the logbook."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, EVENT_DEVICE_TRIGGER

_MEASUREMENT_NAMES = {"ph": "pH", "electrical_conductivity": "EC", "temperature": "Temperature"}


def _message(data: dict[str, Any]) -> str:
    trigger_type: str = data.get("type", "")
    if trigger_type == "alarm_raised":
        return f"raised the {data.get('alarm', '').replace('_', ' ')} alarm"
    if trigger_type == "alarm_cleared":
        return f"cleared the {data.get('alarm', '').replace('_', ' ')} alarm"
    if trigger_type == "offline":
        return "stopped reporting readings"
    if trigger_type == "online":
        return "is reporting readings again"
    for key, name in _MEASUREMENT_NAMES.items():
        if trigger_type == f"{key}_out_of_range":
            return f"{name} went {'below' if data.get('direction') == 'low' else 'above'} its target range"
        if trigger_type == f"{key}_back_in_range":
            return f"{name} is back in its target range"
    return trigger_type.replace("_", " ")


@callback
def async_describe_events(
    hass: HomeAssistant,
    async_describe_event: Callable[[str, str, Callable[[Event], dict[str, str]]], None],
) -> None:
    """Register logbook descriptions for device trigger events."""
    registry = dr.async_get(hass)

    @callback
    def _describe(event: Event) -> dict[str, str]:
        device = registry.async_get(event.data.get("device_id", ""))
        name = (device.name_by_user or device.name) if device else "Bluelab"
        return {"name": name or "Bluelab", "message": _message(event.data)}

    async_describe_event(DOMAIN, EVENT_DEVICE_TRIGGER, _describe)
