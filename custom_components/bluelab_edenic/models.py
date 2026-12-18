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
    mac: str | None = None
    model_id: str | None = None

    def reading_age(self, now: datetime) -> float | None:
        """Return seconds since the newest reading, or None if unknown."""
        if self.last_reading is None:
            return None
        return (now - self.last_reading).total_seconds()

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


def _parse_mac(raw_name: Any) -> str | None:
    """Extract the MAC address from an Edenic device name like '<org>__aabbccddeeff'."""
    if not isinstance(raw_name, str) or "__" not in raw_name:
        return None
    suffix = raw_name.rsplit("__", 1)[1].lower()
    if len(suffix) != 12 or any(c not in "0123456789abcdef" for c in suffix):
        return None
    return ":".join(suffix[i : i + 2] for i in range(0, 12, 2))


def parse_runtime(payload: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Normalize a runtime response into {event_name: {seconds, events, last_on}}."""
    result: dict[str, dict[str, Any]] = {}
    for item in payload:
        meta = item.get("metadata") or {}
        name = meta.get("eventName")
        if not isinstance(name, str):
            continue
        last_on: datetime | None = None
        for event in item.get("events") or []:
            if not isinstance(event, dict) or event.get("state") != "ON":
                continue
            when = _parse_edenic_time(event.get("time"))
            if when is not None and (last_on is None or when > last_on):
                last_on = when
        result[name] = {
            "seconds": _parse_hms(meta.get("totalRuntime")),
            "events": int(meta.get("totalEvents") or 0),
            "last_on": last_on,
        }
    return result


def _parse_hms(raw: Any) -> int:
    """Parse 'hh:mm:ss' into seconds (0 when missing or malformed)."""
    if not isinstance(raw, str):
        return 0
    try:
        hours, minutes, seconds = (int(float(part)) for part in raw.split(":"))
    except ValueError:
        return 0
    return hours * 3600 + minutes * 60 + seconds


def _parse_edenic_time(raw: Any) -> datetime | None:
    """Parse an Edenic event time ('2026-02-25T22:16:33.919', UTC) into a datetime."""
    if not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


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

    mac = _parse_mac(raw_device.get("name"))
    model_id = str(model_raw) if model_raw and str(model_raw).lower() != "model" else None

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
        mac=mac,
        model_id=model_id,
    )
