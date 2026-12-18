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
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EdenicConfigEntry
from .coordinator import EdenicDataUpdateCoordinator, EdenicDeviceData
from .entity import EdenicEntity


def _to_float(val: Any) -> float | None:
    """Safely coerce a value to float."""
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _humanize_key(raw_key: str) -> str:
    """Convert an API key like 'setting.ph_high_alarm' into a readable name."""
    cleaned = raw_key
    for prefix in ("setting.", "alarm.", "state."):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.replace("_", " ").strip().title()


@dataclass(frozen=True, kw_only=True)
class EdenicSensorDescription(SensorEntityDescription):
    """Describes an Edenic sensor entity."""

    value_fn: Callable[[EdenicDeviceData], Any]
    source: str  # "telemetry", "setting", or "computed"
    source_key: str


TELEMETRY_DESCRIPTIONS: dict[str, EdenicSensorDescription] = {
    "ph": EdenicSensorDescription(
        key="ph",
        translation_key="ph",
        device_class=SensorDeviceClass.PH,
        state_class=SensorStateClass.MEASUREMENT,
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
        icon="mdi:flash",
        source="telemetry",
        source_key="electrical_conductivity",
        value_fn=lambda d: _to_float(d.telemetry.get("electrical_conductivity")),
    ),
    "current_sw_version": EdenicSensorDescription(
        key="current_sw_version",
        translation_key="current_sw_version",
        icon="mdi:chip",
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
    icon="mdi:clock-outline",
    entity_category=EntityCategory.DIAGNOSTIC,
    source="computed",
    source_key="last_reading",
    value_fn=lambda d: d.last_reading,
)

SETTING_DESCRIPTIONS: dict[str, EdenicSensorDescription] = {
    "setting.device_mode": EdenicSensorDescription(
        key="setting_device_mode",
        translation_key="setting_device_mode",
        icon="mdi:cog",
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.device_mode",
        value_fn=lambda d: d.settings.get("setting.device_mode"),
    ),
    "setting.ph_high_alarm": EdenicSensorDescription(
        key="setting_ph_high_alarm",
        translation_key="setting_ph_high_alarm",
        device_class=SensorDeviceClass.PH,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.ph_high_alarm",
        value_fn=lambda d: _to_float(d.settings.get("setting.ph_high_alarm")),
    ),
    "setting.ph_low_alarm": EdenicSensorDescription(
        key="setting_ph_low_alarm",
        translation_key="setting_ph_low_alarm",
        device_class=SensorDeviceClass.PH,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.ph_low_alarm",
        value_fn=lambda d: _to_float(d.settings.get("setting.ph_low_alarm")),
    ),
    "setting.ec_high_alarm": EdenicSensorDescription(
        key="setting_ec_high_alarm",
        translation_key="setting_ec_high_alarm",
        device_class=SensorDeviceClass.CONDUCTIVITY,
        native_unit_of_measurement=UnitOfConductivity.MILLISIEMENS_PER_CM,
        icon="mdi:flash-alert",
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.ec_high_alarm",
        value_fn=lambda d: _to_float(d.settings.get("setting.ec_high_alarm")),
    ),
    "setting.ec_low_alarm": EdenicSensorDescription(
        key="setting_ec_low_alarm",
        translation_key="setting_ec_low_alarm",
        device_class=SensorDeviceClass.CONDUCTIVITY,
        native_unit_of_measurement=UnitOfConductivity.MILLISIEMENS_PER_CM,
        icon="mdi:flash-alert-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.ec_low_alarm",
        value_fn=lambda d: _to_float(d.settings.get("setting.ec_low_alarm")),
    ),
    "setting.temp_high_alarm": EdenicSensorDescription(
        key="setting_temp_high_alarm",
        translation_key="setting_temp_high_alarm",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.temp_high_alarm",
        value_fn=lambda d: _to_float(d.settings.get("setting.temp_high_alarm")),
    ),
    "setting.temp_low_alarm": EdenicSensorDescription(
        key="setting_temp_low_alarm",
        translation_key="setting_temp_low_alarm",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.temp_low_alarm",
        value_fn=lambda d: _to_float(d.settings.get("setting.temp_low_alarm")),
    ),
    "setting.ph_setpoint": EdenicSensorDescription(
        key="setting_ph_setpoint",
        translation_key="setting_ph_setpoint",
        device_class=SensorDeviceClass.PH,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.ph_setpoint",
        value_fn=lambda d: _to_float(d.settings.get("setting.ph_setpoint")),
    ),
    "setting.ec_setpoint": EdenicSensorDescription(
        key="setting_ec_setpoint",
        translation_key="setting_ec_setpoint",
        device_class=SensorDeviceClass.CONDUCTIVITY,
        native_unit_of_measurement=UnitOfConductivity.MILLISIEMENS_PER_CM,
        icon="mdi:flash",
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.ec_setpoint",
        value_fn=lambda d: _to_float(d.settings.get("setting.ec_setpoint")),
    ),
    "setting.temp_setpoint": EdenicSensorDescription(
        key="setting_temp_setpoint",
        translation_key="setting_temp_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.temp_setpoint",
        value_fn=lambda d: _to_float(d.settings.get("setting.temp_setpoint")),
    ),
    "setting.dose_count_ec_hour_limit": EdenicSensorDescription(
        key="setting_dose_count_ec_hour_limit",
        translation_key="setting_dose_count_ec_hour_limit",
        icon="mdi:counter",
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.dose_count_ec_hour_limit",
        value_fn=lambda d: _to_float(d.settings.get("setting.dose_count_ec_hour_limit")),
    ),
    "setting.dose_count_ph_hour_limit": EdenicSensorDescription(
        key="setting_dose_count_ph_hour_limit",
        translation_key="setting_dose_count_ph_hour_limit",
        icon="mdi:counter",
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.dose_count_ph_hour_limit",
        value_fn=lambda d: _to_float(d.settings.get("setting.dose_count_ph_hour_limit")),
    ),
    "setting.alarm_detent_secs": EdenicSensorDescription(
        key="setting_alarm_detent_secs",
        translation_key="setting_alarm_detent_secs",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key="setting.alarm_detent_secs",
        value_fn=lambda d: _to_float(d.settings.get("setting.alarm_detent_secs")),
    ),
}

# Settings handled elsewhere (device_name is the HA device name; booleans go to binary_sensor)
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
    safe_key = key.replace(".", "_")
    return EdenicSensorDescription(
        key=safe_key,
        name=_humanize_key(key),
        entity_category=EntityCategory.DIAGNOSTIC,
        source="setting",
        source_key=key,
        value_fn=lambda d, k=key: d.settings.get(k),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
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
            # 1. Telemetry sensors
            for tel_key in device.telemetry:
                desc = TELEMETRY_DESCRIPTIONS.get(tel_key) or _build_dynamic_telemetry_description(tel_key)
                uid = (device_id, desc.key)
                if uid not in added:
                    added.add(uid)
                    new_entities.append(EdenicSensorEntity(coordinator, device_id, desc))

            # 2. Computed last_reading timestamp sensor
            if device.last_reading is not None:
                uid = (device_id, LAST_READING_DESCRIPTION.key)
                if uid not in added:
                    added.add(uid)
                    new_entities.append(
                        EdenicSensorEntity(coordinator, device_id, LAST_READING_DESCRIPTION)
                    )

            # 3. Non-boolean setting sensors
            for set_key, set_val in device.settings.items():
                if set_key in SKIP_SETTING_KEYS or isinstance(set_val, bool):
                    continue
                if isinstance(set_val, (dict, list)):
                    continue
                desc = SETTING_DESCRIPTIONS.get(set_key) or _build_dynamic_setting_description(set_key)
                uid = (device_id, desc.key)
                if uid not in added:
                    added.add(uid)
                    new_entities.append(EdenicSensorEntity(coordinator, device_id, desc))

        if new_entities:
            async_add_entities(new_entities)

    _async_discover_entities()
    entry.async_on_unload(coordinator.async_add_listener(_async_discover_entities))


class EdenicSensorEntity(EdenicEntity, SensorEntity):
    """Sensor entity representing a Bluelab Edenic telemetry or setting value."""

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
        val = self.entity_description.value_fn(data)
        if self.entity_description.device_class == SensorDeviceClass.TIMESTAMP:
            return val if isinstance(val, datetime) else None
        return val

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose probe range status (e.g., over_range/under_range) when present."""
        data = self.device_data
        if data is None or self.entity_description.source != "telemetry":
            return None
        status = data.telemetry_status.get(self.entity_description.source_key)
        if status is not None:
            return {"probe_status": status}
        return None
