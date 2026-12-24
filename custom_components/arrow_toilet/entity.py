"""Base entity for ARROW toilet devices."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import ArrowToiletCoordinator


class ArrowToiletEntity(CoordinatorEntity[ArrowToiletCoordinator]):
    """Common device info for all ARROW entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ArrowToiletCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_{key}"
        model = coordinator.session.state.model or coordinator.local_name
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            identifiers={(DOMAIN, coordinator.address)},
            manufacturer=MANUFACTURER,
            model=model,
            name=coordinator.local_name or "ARROW Toilet",
        )

    @property
    def available(self) -> bool:
        """Entities stay available so commands can wake the BLE link."""
        return True
