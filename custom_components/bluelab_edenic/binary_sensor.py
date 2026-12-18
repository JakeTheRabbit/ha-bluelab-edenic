"""Binary sensor platform for Bluelab Edenic."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EdenicConfigEntry
from .const import MEASUREMENTS
from .coordinator import RANGE_OK, EdenicDataUpdateCoordinator
from .entity import EdenicEntity
from .models import EdenicDeviceData


def _humanize_key(raw_key: str) -> str:
    """Convert an API key like 'alarm.ph_high_alarm' into a readable name."""
    cleaned = raw_key
    for prefix in ("alarm.", "setting.", "state."):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.replace("_", " ").strip().capitalize()


@dataclass(frozen=True, kw_only=True)
class EdenicBinarySensorDescription(BinarySensorEntityDescription):
    """Describes an Edenic binary sensor entity."""

    value_fn: Callable[[EdenicDeviceData], bool | None] | None = None
    coordinator_fn: Callable[[EdenicDataUpdateCoordinator, str], bool | None] | None = None


ALARM_DESCRIPTIONS: dict[str, EdenicBinarySensorDescription] = {
    "alarm.calibration_required": EdenicBinarySensorDescription(
        key="alarm_calibration_required",
        translation_key="alarm_calibration_required",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.alarms.get("alarm.calibration_required"),
    ),
    "alarm.ph_high_alarm": EdenicBinarySensorDescription(
        key="alarm_ph_high",
        translation_key="alarm_ph_high",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.ph_high_alarm"),
    ),
    "alarm.ph_low_alarm": EdenicBinarySensorDescription(
        key="alarm_ph_low",
        translation_key="alarm_ph_low",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.ph_low_alarm"),
    ),
    "alarm.ec_high_alarm": EdenicBinarySensorDescription(
        key="alarm_ec_high",
        translation_key="alarm_ec_high",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.ec_high_alarm"),
    ),
    "alarm.ec_low_alarm": EdenicBinarySensorDescription(
        key="alarm_ec_low",
        translation_key="alarm_ec_low",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.ec_low_alarm"),
    ),
    "alarm.temp_high_alarm": EdenicBinarySensorDescription(
        key="alarm_temp_high",
        translation_key="alarm_temp_high",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.temp_high_alarm"),
    ),
    "alarm.temp_low_alarm": EdenicBinarySensorDescription(
        key="alarm_temp_low",
        translation_key="alarm_temp_low",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.temp_low_alarm"),
    ),
    # Pro Controller / pH Controller / IntelliDose lockouts
    "alarm.pod_change_lockout": EdenicBinarySensorDescription(
        key="alarm_pod_change_lockout",
        translation_key="alarm_pod_change_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.pod_change_lockout"),
    ),
    "alarm.ineffective_control_lockout": EdenicBinarySensorDescription(
        key="alarm_ineffective_control_lockout",
        translation_key="alarm_ineffective_control_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.ineffective_control_lockout"),
    ),
    "alarm.low_ec_lockout": EdenicBinarySensorDescription(
        key="alarm_low_ec_lockout",
        translation_key="alarm_low_ec_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.low_ec_lockout"),
    ),
    "alarm.other_lockout": EdenicBinarySensorDescription(
        key="alarm_other_lockout",
        translation_key="alarm_other_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.other_lockout"),
    ),
    "alarm.normally_closed_lockout": EdenicBinarySensorDescription(
        key="alarm_normally_closed_lockout",
        translation_key="alarm_normally_closed_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.normally_closed_lockout"),
    ),
    "alarm.normally_open_lockout": EdenicBinarySensorDescription(
        key="alarm_normally_open_lockout",
        translation_key="alarm_normally_open_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.normally_open_lockout"),
    ),
    "alarm.ec_range_lockout": EdenicBinarySensorDescription(
        key="alarm_ec_range_lockout",
        translation_key="alarm_ec_range_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.ec_range_lockout"),
    ),
    "alarm.ph_range_lockout": EdenicBinarySensorDescription(
        key="alarm_ph_range_lockout",
        translation_key="alarm_ph_range_lockout",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.alarms.get("alarm.ph_range_lockout"),
    ),
}

BOOL_SETTING_DESCRIPTIONS: dict[str, EdenicBinarySensorDescription] = {
    "setting.alarms": EdenicBinarySensorDescription(
        key="setting_alarms",
        translation_key="setting_alarms",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: bool(d.settings["setting.alarms"])
        if "setting.alarms" in d.settings
        else None,
    ),
    "setting.dosecount_limits_enabled": EdenicBinarySensorDescription(
        key="setting_dosecount_limits_enabled",
        translation_key="setting_dosecount_limits_enabled",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: bool(d.settings["setting.dosecount_limits_enabled"])
        if "setting.dosecount_limits_enabled" in d.settings
        else None,
    ),
    "setting.dosecount_alarm_enabled": EdenicBinarySensorDescription(
        key="setting_dosecount_alarm_enabled",
        translation_key="setting_dosecount_alarm_enabled",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: bool(d.settings["setting.dosecount_alarm_enabled"])
        if "setting.dosecount_alarm_enabled" in d.settings
        else None,
    ),
}


def attention_reasons(coordinator: EdenicDataUpdateCoordinator, device_id: str) -> list[str]:
    """Return the reasons a device needs attention (empty when all is well)."""
    data = (coordinator.data or {}).get(device_id)
    if data is None:
        return []
    reasons = [key.removeprefix("alarm.") for key, on in data.alarms.items() if on]
    for measurement in MEASUREMENTS:
        state = coordinator.range_state(device_id, measurement)
        if state is not None and state != RANGE_OK:
            reasons.append(f"{measurement}_{state}")
    if coordinator.is_online(device_id) is False:
        reasons.append("offline")
    return reasons


ONLINE_DESCRIPTION = EdenicBinarySensorDescription(
    key="online",
    translation_key="online",
    device_class=BinarySensorDeviceClass.CONNECTIVITY,
    entity_category=EntityCategory.DIAGNOSTIC,
    coordinator_fn=lambda c, dev: c.is_online(dev),
)

ATTENTION_DESCRIPTION = EdenicBinarySensorDescription(
    key="needs_attention",
    translation_key="needs_attention",
    device_class=BinarySensorDeviceClass.PROBLEM,
    coordinator_fn=lambda c, dev: bool(attention_reasons(c, dev)),
)


def _build_dynamic_alarm_description(key: str) -> EdenicBinarySensorDescription:
    """Create a generic problem binary_sensor description for an unknown alarm key."""
    return EdenicBinarySensorDescription(
        key=key.replace(".", "_"),
        name=_humanize_key(key),
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d, k=key: d.alarms.get(k),
    )


def _build_dynamic_bool_setting_description(key: str) -> EdenicBinarySensorDescription:
    """Create a generic diagnostic binary_sensor description for a boolean setting."""
    return EdenicBinarySensorDescription(
        key=key.replace(".", "_"),
        name=_humanize_key(key),
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d, k=key: bool(d.settings[k]) if k in d.settings else None,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdenicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Bluelab Edenic binary sensors from a config entry."""
    coordinator = entry.runtime_data
    added: set[tuple[str, str]] = set()

    @callback
    def _async_discover_entities() -> None:
        if not coordinator.data:
            return
        new_entities: list[EdenicBinarySensorEntity] = []

        for device_id, device in coordinator.data.items():
            # 0. Summary sensors
            for desc in (ATTENTION_DESCRIPTION, ONLINE_DESCRIPTION):
                uid = (device_id, desc.key)
                if uid not in added:
                    added.add(uid)
                    new_entities.append(EdenicBinarySensorEntity(coordinator, device_id, desc))

            # 1. Alarm binary sensors
            for alarm_key in device.alarms:
                desc = ALARM_DESCRIPTIONS.get(alarm_key) or _build_dynamic_alarm_description(alarm_key)
                uid = (device_id, desc.key)
                if uid not in added:
                    added.add(uid)
                    new_entities.append(
                        EdenicBinarySensorEntity(coordinator, device_id, desc)
                    )

            # 2. Boolean setting binary sensors
            for set_key, set_val in device.settings.items():
                if not isinstance(set_val, bool):
                    continue
                desc = BOOL_SETTING_DESCRIPTIONS.get(set_key) or _build_dynamic_bool_setting_description(set_key)
                uid = (device_id, desc.key)
                if uid not in added:
                    added.add(uid)
                    new_entities.append(
                        EdenicBinarySensorEntity(coordinator, device_id, desc)
                    )

        if new_entities:
            async_add_entities(new_entities)

    _async_discover_entities()
    entry.async_on_unload(coordinator.async_add_listener(_async_discover_entities))


class EdenicBinarySensorEntity(EdenicEntity, BinarySensorEntity):
    """Binary sensor entity representing a Bluelab Edenic alarm or boolean setting."""

    entity_description: EdenicBinarySensorDescription

    def __init__(
        self,
        coordinator: EdenicDataUpdateCoordinator,
        device_id: str,
        description: EdenicBinarySensorDescription,
    ) -> None:
        """Initialize the Edenic binary sensor."""
        super().__init__(coordinator, device_id, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return True if the alarm or boolean setting is active."""
        data = self.device_data
        if data is None:
            return None
        desc = self.entity_description
        if desc.coordinator_fn is not None:
            return desc.coordinator_fn(self.coordinator, self._device_id)
        if desc.value_fn is not None:
            return desc.value_fn(data)
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """List what needs attention on the summary sensor."""
        if self.entity_description.key != ATTENTION_DESCRIPTION.key:
            return None
        return {"reasons": attention_reasons(self.coordinator, self._device_id)}
