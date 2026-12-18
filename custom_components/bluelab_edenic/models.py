"""Data models and payload parsers for Bluelab Edenic."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any


@dataclass
class EdenicDeviceData:
    """Normalized state snapshot for a single Bluelab Edenic device."""

    device_id: str
    raw_device: dict[str, Any]
    name: str
    model: str
    sw_version: str | None = None
    telemetry: dict[str, Any] = field(default_factory=dict)
    telemetry_status: dict[str, str] = field(default_factory=dict)
    telemetry_ts: dict[str, int] = field(default_factory=dict)
    last_reading: datetime | None = None
    alarms: dict[str, bool] = field(default_factory=dict)
    settings: dict[str, Any] = field(default_factory=dict)
    raw_attributes: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def has_data(self) -> bool:
        """Return True if the device has any telemetry or attributes."""
        return bool(self.telemetry or self.alarms or self.settings)


def _unwrap_telemetry_value(raw_val: Any) -> tuple[Any, str | None]:
    """Unwrap Edenic telemetry values, including status objects like '{"s":"over_range","v":14.0}'."""
    if isinstance(raw_val, str) and raw_val.startswith("{") and raw_val.endswith("}"):
        try:
            parsed = json.loads(raw_val)
            if isinstance(parsed, dict) and "v" in parsed:
                status = parsed.get("s")
                return parsed["v"], str(status) if status is not None else None
        except (ValueError, TypeError):
            pass
    elif isinstance(raw_val, dict) and "v" in raw_val:
        status = raw_val.get("s")
        return raw_val["v"], str(status) if status is not None else None
    return raw_val, None


def _parse_bool_attribute(raw_val: Any) -> bool:
    """Parse an Edenic boolean attribute value, unwrapping dicts and string booleans."""
    if isinstance(raw_val, dict) and "value" in raw_val:
        raw_val = raw_val["value"]
    elif isinstance(raw_val, str) and raw_val.startswith("{") and raw_val.endswith("}"):
        try:
            parsed = json.loads(raw_val)
            if isinstance(parsed, dict) and "value" in parsed:
                raw_val = parsed["value"]
        except (ValueError, TypeError):
            pass

    if isinstance(raw_val, bool):
        return raw_val
    if isinstance(raw_val, (int, float)):
        return raw_val != 0
    if isinstance(raw_val, str):
        normalized = raw_val.strip().lower()
        if normalized in ("true", "1", "yes", "on"):
            return True
        if normalized in ("false", "0", "no", "off", ""):
            return False
        return False
    return False


def parse_device_snapshot(
    raw_device: dict[str, Any],
    raw_telemetry: dict[str, list[dict[str, Any]]],
    raw_attributes: list[dict[str, Any]],
) -> EdenicDeviceData:
    """Parse raw Edenic API payloads into an EdenicDeviceData object."""
    device_id = str(raw_device["id"])
    additional = raw_device.get("additionalInfo") or {}

    telemetry: dict[str, Any] = {}
    telemetry_status: dict[str, str] = {}
    telemetry_ts: dict[str, int] = {}
    latest_ts_ms: int | None = None

    for key, entries in raw_telemetry.items():
        if not isinstance(entries, list) or not entries:
            continue
        first = entries[0]
        if not isinstance(first, dict):
            continue
        val, status = _unwrap_telemetry_value(first.get("value"))
        telemetry[key] = val
        if status is not None:
            telemetry_status[key] = status
        ts = first.get("ts")
        if isinstance(ts, (int, float)):
            ts_int = int(ts)
            telemetry_ts[key] = ts_int
            if key != "current_sw_version" and (latest_ts_ms is None or ts_int > latest_ts_ms):
                latest_ts_ms = ts_int

    alarms: dict[str, bool] = {}
    settings: dict[str, Any] = {}
    attrs_by_key: dict[str, dict[str, Any]] = {}

    for attr in raw_attributes:
        key = attr.get("key")
        if not isinstance(key, str):
            continue
        attrs_by_key[key] = attr
        raw_val = attr.get("value")
        if key.startswith("alarm."):
            alarms[key] = _parse_bool_attribute(raw_val)
        elif key.startswith("setting."):
            if isinstance(raw_val, dict) and "value" in raw_val:
                settings[key] = raw_val["value"]
            else:
                settings[key] = raw_val
        else:
            if isinstance(raw_val, dict) and "value" in raw_val:
                settings[key] = raw_val["value"]
            else:
                settings[key] = raw_val

    name = (
        settings.get("setting.device_name")
        or raw_device.get("label")
        or additional.get("deviceIdentifier")
        or f"Bluelab {device_id[:8]}"
    )

    sub_type = additional.get("deviceSubType")
    model_raw = additional.get("model")
    if sub_type:
        model = str(sub_type)
    elif model_raw and str(model_raw).lower() != "model":
        model = str(model_raw)
    else:
        model = "Bluelab Edenic Device"

    sw_version = (
        str(telemetry["current_sw_version"])
        if telemetry.get("current_sw_version") is not None
        else None
    )

    last_reading = (
        datetime.fromtimestamp(latest_ts_ms / 1000, tz=timezone.utc)
        if latest_ts_ms is not None
        else None
    )

    return EdenicDeviceData(
        device_id=device_id,
        raw_device=raw_device,
        name=str(name),
        model=model,
        sw_version=sw_version,
        telemetry=telemetry,
        telemetry_status=telemetry_status,
        telemetry_ts=telemetry_ts,
        last_reading=last_reading,
        alarms=alarms,
        settings=settings,
        raw_attributes=attrs_by_key,
    )
