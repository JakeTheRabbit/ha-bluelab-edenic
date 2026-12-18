"""Sensor platform for Bluelab Edenic."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfConductivity,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EdenicConfigEntry
from .const import DOSING_EVENTS, MEASUREMENTS
from .coordinator import RANGE_HIGH, RANGE_LOW, RANGE_OK, EdenicDataUpdateCoordinator
from .entity import EdenicEntity
from .models import EdenicDeviceData

try:  # Home Assistant 2026.8+
    from homeassistant.const import UnitOfRatio

    PARTS_PER_MILLION = UnitOfRatio.PARTS_PER_MILLION
except ImportError:  # pragma: no cover - older Home Assistant
    from homeassistant.const import CONCENTRATION_PARTS_PER_MILLION as PARTS_PER_MILLION

PROBE_OK = "ok"
PROBE_STATES = [PROBE_OK, "over_range", "under_range"]


def _to_float(val: Any) -> float | None:
    """Safely coerce a value to float."""
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _ec(data: EdenicDeviceData) -> float | None:
    return _to_float(data.telemetry.get("electrical_conductivity"))


def _scaled_ec(factor: float, digits: int) -> Callable[[EdenicDeviceData], float | None]:
    def _value(data: EdenicDeviceData) -> float | None:
        ec = _ec(data)
        return None if ec is None else round(ec * factor, digits)

    return _value


def _mode(raw: Any) -> str | None:
    """Return the device mode as a known enum option."""
    mode = str(raw).lower() if raw is not None else None
    return mode if mode in ("monitor", "control") else None


def _humanize_key(raw_key: str) -> str:
    """Convert an API key like 'setting.ph_high_alarm' into a readable name."""
    cleaned = raw_key
    for prefix in ("setting.", "alarm.", "state."):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.replace("_", " ").strip().capitalize()


@dataclass(frozen=True, kw_only=True)
class EdenicSensorDescription(SensorEntityDescription):
    """Describes an Edenic sensor entity."""

    value_fn: Callable[[EdenicDeviceData], Any] | None = None
    coordinator_fn: Callable[[EdenicDataUpdateCoordinator, str], Any] | None = None
    source: str  # "telemetry", "setting", "derived" or "dosing"
    source_key: str


TELEMETRY_DESCRIPTIONS: dict[str, EdenicSensorDescription] = {
    "ph": EdenicSensorDescription(
        key="ph",
        translation_key="ph",
        device_class=SensorDeviceClass.PH,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        source="telemetry",
        source_key="ph",
        value_fn=lambda d: _to_float(d.telemetry.get("ph")),
    ),
    "temperature": EdenicSensorDescription(
        key="temperature",
        translation_key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        source="telemetry",
        source_key="temperature",
        value_fn=lambda d: _to_float(d.telemetry.get("temperature")),
    ),
    "electrical_conductivity": EdenicSensorDescription(
        key="electrical_conductivity",
        translation_key="electrical_conductivity",
        device_class=SensorDeviceClass.CONDUCTIVITY,
        native_unit_of_measurement=UnitOfConductivity.MILLISIEMENS_PER_CM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        source="telemetry",
        source_key="electrical_conductivity",
        value_fn=_ec,
    ),
    "current_sw_version": EdenicSensorDescription(
        key="current_sw_version",
        translation_key="current_sw_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        source="telemetry",
        source_key="current_sw_version",
        value_fn=lambda d: d.telemetry.get("current_sw_version"),
    ),
}

LAST_READING_DESCRIPTION = EdenicSensorDescription(
    key="last_reading",
    translation_key="last_reading",
    device_class=SensorDeviceClass.TIMESTAMP,
    entity_category=EntityCategory.DIAGNOSTIC,
    source="derived",
    source_key="last_reading",
    value_fn=lambda d: d.last_reading,
)

# Conversions from EC (mS/cm) to the other scales growers use.
EC_CONVERSION_DESCRIPTIONS: tuple[EdenicSensorDescription, ...] = (
    EdenicSensorDescription(
        key="conductivity_factor",
        translation_key="conductivity_factor",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
        source="derived",
        source_key="electrical_conductivity",
        value_fn=_scaled_ec(10, 2),
    ),
    EdenicSensorDescription(
        key="tds_500",
        translation_key="tds_500",
        native_unit_of_measurement=PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
        source="derived",
        source_key="electrical_conductivity",
        value_fn=_scaled_ec(500, 0),
    ),
    EdenicSensorDescription(
        key="tds_700",
        translation_key="tds_700",
        native_unit_of_measurement=PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
        source="derived",
        source_key="electrical_conductivity",
        value_fn=_scaled_ec(700, 0),
    ),
)


def _range_description(measurement: str) -> EdenicSensorDescription:
    return EdenicSensorDescription(
        key=f"{measurement}_status",
        translation_key=f"{measurement}_status",
        device_class=SensorDeviceClass.ENUM,
        options=[RANGE_LOW, RANGE_OK, RANGE_HIGH],
        source="derived",
        source_key=measurement,
        coordinator_fn=lambda c, dev, m=measurement: c.range_state(dev, m),
    )


def _probe_description(measurement: str) -> EdenicSensorDescription:
    return EdenicSensorDescription(
        key=f"{measurement}_probe",
        translation_key=f"{measurement}_probe",
        device_class=SensorDeviceClass.ENUM,
        options=PROBE_STATES,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="derived",
        source_key=measurement,
        value_fn=lambda d, m=measurement: d.telemetry_status.get(m, PROBE_OK)
        if m in d.telemetry
        else None,
    )


def _dosing_descriptions(event: str) -> tuple[EdenicSensorDescription, ...]:
    return (
        EdenicSensorDescription(
            key=f"{event}_runtime_today",
            translation_key=f"{event}_runtime_today",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.MINUTES,
            state_class=SensorStateClass.TOTAL_INCREASING,
            suggested_display_precision=1,
            source="dosing",
            source_key=event,
            coordinator_fn=lambda c, dev, e=event: c.runtime.get(dev, {}).get(e, {}).get("seconds"),
        ),
        EdenicSensorDescription(
            key=f"{event}_last_run",
            translation_key=f"{event}_last_run",
            device_class=SensorDeviceClass.TIMESTAMP,
            source="dosing",
            source_key=event,
            coordinator_fn=lambda c, dev, e=event: c.runtime.get(dev, {}).get(e, {}).get("last_on"),
        ),
    )


def _setting(key: str, **kwargs: Any) -> EdenicSensorDescription:
    safe = key.replace(".", "_")
    return EdenicSensorDescription(
        key=safe,
        translation_key=safe,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key=key,
        value_fn=lambda d, k=key: _to_float(d.settings.get(k)),
        **kwargs,
    )


_PH = {"device_class": SensorDeviceClass.PH, "suggested_display_precision": 2}
_EC = {
    "device_class": SensorDeviceClass.CONDUCTIVITY,
    "native_unit_of_measurement": UnitOfConductivity.MILLISIEMENS_PER_CM,
    "suggested_display_precision": 2,
}
_TEMP = {
    "device_class": SensorDeviceClass.TEMPERATURE,
    "native_unit_of_measurement": UnitOfTemperature.CELSIUS,
    "suggested_display_precision": 1,
}

SETTING_DESCRIPTIONS: dict[str, EdenicSensorDescription] = {
    "setting.device_mode": EdenicSensorDescription(
        key="setting_device_mode",
        translation_key="setting_device_mode",
        device_class=SensorDeviceClass.ENUM,
        options=["monitor", "control"],
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.device_mode",
        value_fn=lambda d: _mode(d.settings.get("setting.device_mode")),
    ),
    "setting.ph_high_alarm": _setting("setting.ph_high_alarm", **_PH),
    "setting.ph_low_alarm": _setting("setting.ph_low_alarm", **_PH),
    "setting.ec_high_alarm": _setting("setting.ec_high_alarm", **_EC),
    "setting.ec_low_alarm": _setting("setting.ec_low_alarm", **_EC),
    "setting.temp_high_alarm": _setting("setting.temp_high_alarm", **_TEMP),
    "setting.temp_low_alarm": _setting("setting.temp_low_alarm", **_TEMP),
    "setting.ph_setpoint": _setting("setting.ph_setpoint", **_PH),
    "setting.ec_setpoint": _setting("setting.ec_setpoint", **_EC),
    "setting.temp_setpoint": _setting("setting.temp_setpoint", **_TEMP),
    "setting.dose_count_ec_hour_limit": _setting("setting.dose_count_ec_hour_limit"),
    "setting.dose_count_ph_hour_limit": _setting("setting.dose_count_ph_hour_limit"),
    "setting.alarm_detent_secs": _setting(
        "setting.alarm_detent_secs",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
    ),
}

# device_name becomes the HA device name.
SKIP_SETTING_KEYS = {"setting.device_name"}


def _build_dynamic_telemetry_description(key: str) -> EdenicSensorDescription:
    """Create a generic sensor description for an unknown telemetry key."""
    return EdenicSensorDescription(
        key=f"telemetry_{key}",
        name=_humanize_key(key),
        source="telemetry",
        source_key=key,
        value_fn=lambda d, k=key: d.telemetry.get(k),
    )


def _build_dynamic_setting_description(key: str) -> EdenicSensorDescription:
    """Create a generic diagnostic sensor description for an unknown non-bool setting."""
    return EdenicSensorDescription(
        key=key.replace(".", "_"),
        name=_humanize_key(key),
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key=key,
        value_fn=lambda d, k=key: d.settings.get(k),
    )


def _descriptions_for(
    coordinator: EdenicDataUpdateCoordinator, device_id: str, device: EdenicDeviceData
) -> list[EdenicSensorDescription]:
    """Return every sensor description that applies to a device right now."""
    descriptions: list[EdenicSensorDescription] = []
    for key in device.telemetry:
        descriptions.append(
            TELEMETRY_DESCRIPTIONS.get(key) or _build_dynamic_telemetry_description(key)
        )
    for measurement in MEASUREMENTS:
        if measurement in device.telemetry:
            descriptions.append(_range_description(measurement))
            descriptions.append(_probe_description(measurement))
    if "electrical_conductivity" in device.telemetry:
        descriptions.extend(EC_CONVERSION_DESCRIPTIONS)
    if device.last_reading is not None:
        descriptions.append(LAST_READING_DESCRIPTION)
    for key, value in device.settings.items():
        if key in SKIP_SETTING_KEYS or isinstance(value, (bool, dict, list)):
            continue
        descriptions.append(
            SETTING_DESCRIPTIONS.get(key) or _build_dynamic_setting_description(key)
        )
    for event in coordinator.runtime.get(device_id, {}):
        if event in DOSING_EVENTS:
            descriptions.extend(_dosing_descriptions(event))
    return descriptions


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdenicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Bluelab Edenic sensors from a config entry."""
    coordinator = entry.runtime_data
    added: set[tuple[str, str]] = set()

    @callback
    def _async_discover_entities() -> None:
        if not coordinator.data:
            return
        new_entities: list[EdenicSensorEntity] = []
        for device_id, device in coordinator.data.items():
            for desc in _descriptions_for(coordinator, device_id, device):
                uid = (device_id, desc.key)
                if uid not in added:
                    added.add(uid)
                    new_entities.append(EdenicSensorEntity(coordinator, device_id, desc))
        if new_entities:
            async_add_entities(new_entities)

    _async_discover_entities()
    entry.async_on_unload(coordinator.async_add_listener(_async_discover_entities))


class EdenicSensorEntity(EdenicEntity, SensorEntity):
    """Sensor entity representing a Bluelab Edenic value."""

    entity_description: EdenicSensorDescription

    def __init__(
        self,
        coordinator: EdenicDataUpdateCoordinator,
        device_id: str,
        description: EdenicSensorDescription,
    ) -> None:
        """Initialize the Edenic sensor."""
        super().__init__(coordinator, device_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | int | str | datetime | None:
        """Return the sensor value."""
        data = self.device_data
        if data is None:
            return None
        desc = self.entity_description
        if desc.coordinator_fn is not None:
            val = desc.coordinator_fn(self.coordinator, self._device_id)
        elif desc.value_fn is not None:
            val = desc.value_fn(data)
        else:
            return None
        if desc.device_class == SensorDeviceClass.TIMESTAMP:
            return val if isinstance(val, datetime) else None
        return val

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose the target range on status sensors and probe range on measurements."""
        data = self.device_data
        desc = self.entity_description
        if data is None:
            return None
        if desc.key == f"{desc.source_key}_status":
            low, high = self.coordinator.target(self._device_id, desc.source_key)
            return {"target_low": low, "target_high": high}
        if desc.source == "telemetry":
            status = data.telemetry_status.get(desc.source_key)
            if status is not None:
                return {"probe_status": status}
        return None
