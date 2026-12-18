"""Number platform for Bluelab Edenic: local target ranges per device."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import EntityCategory, UnitOfConductivity, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EdenicConfigEntry
from .const import DOMAIN, MEASUREMENTS
from .coordinator import EdenicDataUpdateCoordinator
from .entity import EdenicEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class EdenicTargetDescription(NumberEntityDescription):
    """Describes one end of a target range."""

    measurement: str
    bound: int  # 0 = low, 1 = high


_LIMITS: dict[str, dict] = {
    "ph": {
        "device_class": NumberDeviceClass.PH,
        "native_min_value": 0.0,
        "native_max_value": 14.0,
        "native_step": 0.05,
    },
    "electrical_conductivity": {
        "device_class": NumberDeviceClass.CONDUCTIVITY,
        "native_unit_of_measurement": UnitOfConductivity.MILLISIEMENS_PER_CM,
        "native_min_value": 0.0,
        "native_max_value": 10.0,
        "native_step": 0.05,
    },
    "temperature": {
        "device_class": NumberDeviceClass.TEMPERATURE,
        "native_unit_of_measurement": UnitOfTemperature.CELSIUS,
        "native_min_value": 0.0,
        "native_max_value": 50.0,
        "native_step": 0.5,
    },
}

TARGET_DESCRIPTIONS: tuple[EdenicTargetDescription, ...] = tuple(
    EdenicTargetDescription(
        key=f"{measurement}_target_{name}",
        translation_key=f"{measurement}_target_{name}",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
        measurement=measurement,
        bound=bound,
        **_LIMITS[measurement],
    )
    for measurement in MEASUREMENTS
    for bound, name in ((0, "low"), (1, "high"))
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdenicConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up target range numbers for every device that reports measurements."""
    coordinator = entry.runtime_data
    added: set[tuple[str, str]] = set()

    @callback
    def _async_discover_entities() -> None:
        if not coordinator.data:
            return
        new_entities: list[EdenicTargetNumber] = []
        for device_id, device in coordinator.data.items():
            for desc in TARGET_DESCRIPTIONS:
                uid = (device_id, desc.key)
                if desc.measurement in device.telemetry and uid not in added:
                    added.add(uid)
                    new_entities.append(EdenicTargetNumber(coordinator, device_id, desc))
        if new_entities:
            async_add_entities(new_entities)

    _async_discover_entities()
    entry.async_on_unload(coordinator.async_add_listener(_async_discover_entities))


class EdenicTargetNumber(EdenicEntity, RestoreNumber):
    """One end of a measurement's target range, stored in Home Assistant."""

    entity_description: EdenicTargetDescription

    def __init__(
        self,
        coordinator: EdenicDataUpdateCoordinator,
        device_id: str,
        description: EdenicTargetDescription,
    ) -> None:
        """Initialize the target number."""
        super().__init__(coordinator, device_id, description.key)
        self.entity_description = description

    @property
    def _range(self) -> list[float]:
        return self.coordinator.target(self._device_id, self.entity_description.measurement)

    async def async_added_to_hass(self) -> None:
        """Restore the last value the user set."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._range[self.entity_description.bound] = float(last.native_value)

    @property
    def native_value(self) -> float:
        """Return the current bound."""
        return self._range[self.entity_description.bound]

    async def async_set_native_value(self, value: float) -> None:
        """Update the bound, keeping low <= high."""
        low, high = self._range
        bound = self.entity_description.bound
        if (bound == 0 and value > high) or (bound == 1 and value < low):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_target_range",
                translation_placeholders={"low": str(low), "high": str(high)},
            )
        self._range[bound] = value
        self.coordinator.async_update_listeners()
        self.coordinator.async_evaluate_triggers()
