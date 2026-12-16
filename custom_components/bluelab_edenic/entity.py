"""Base entity for Bluelab Edenic."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import EdenicDataUpdateCoordinator, EdenicDeviceData


class EdenicEntity(CoordinatorEntity[EdenicDataUpdateCoordinator]):
    """Base entity linked to a Bluelab Edenic device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EdenicDataUpdateCoordinator,
        device_id: str,
        key: str,
    ) -> None:
        """Initialize the Edenic entity."""
        super().__init__(coordinator)
        self._device_id = device_id
        self._attr_unique_id = f"{device_id}_{key}"

    @property
    def device_data(self) -> EdenicDeviceData | None:
        """Return the latest snapshot for this entity's device."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device_id)

    @property
    def available(self) -> bool:
        """Return True if coordinator succeeded and device data exists."""
        return super().available and self.device_data is not None

    @property
    def device_info(self) -> DeviceInfo:
        """Return Home Assistant DeviceInfo for this Bluelab device."""
        data = self.device_data
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            manufacturer=MANUFACTURER,
            name=data.name if data else f"Bluelab {self._device_id[:8]}",
            model=data.model if data else "Bluelab Edenic Device",
            sw_version=data.sw_version if data else None,
            configuration_url="https://app.edenic.io",
        )
