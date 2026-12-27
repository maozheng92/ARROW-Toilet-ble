"""Binary sensor entities for ARROW toilets."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capabilities import unsupported_entity_keys
from .const import DOMAIN
from .coordinator import ArrowToiletCoordinator
from .entity import ArrowToiletEntity


@dataclass(frozen=True, kw_only=True)
class ArrowBinaryDescription(BinarySensorEntityDescription):
    """Binary sensor mapped to a coordinator data key."""

    status_key: str


BINARY_SENSORS: tuple[ArrowBinaryDescription, ...] = (
    ArrowBinaryDescription(
        key="seated",
        translation_key="seated",
        status_key="seated",
        device_class=BinarySensorDeviceClass.OCCUPANCY,
    ),
    ArrowBinaryDescription(
        key="cover_open",
        translation_key="cover_open",
        status_key="cover_open",
        device_class=BinarySensorDeviceClass.OPENING,
    ),
    ArrowBinaryDescription(
        key="seat_open",
        translation_key="seat_open",
        status_key="seat_open",
        device_class=BinarySensorDeviceClass.OPENING,
    ),
    ArrowBinaryDescription(
        key="hip_wash",
        translation_key="hip_wash_active",
        status_key="hip_wash",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    ArrowBinaryDescription(
        key="woman_wash",
        translation_key="woman_wash_active",
        status_key="woman_wash",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    ArrowBinaryDescription(
        key="one_key_hip",
        translation_key="one_key_hip_active",
        status_key="one_key_hip",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    ArrowBinaryDescription(
        key="one_key_woman",
        translation_key="one_key_woman_active",
        status_key="one_key_woman",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    ArrowBinaryDescription(
        key="pulse_clean",
        translation_key="pulse_clean_active",
        status_key="pulse_active",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    ArrowBinaryDescription(
        key="drying",
        translation_key="drying",
        status_key="drying",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    ArrowBinaryDescription(
        key="foam",
        translation_key="foam_active",
        status_key="foam",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    ArrowBinaryDescription(
        key="problem",
        translation_key="problem",
        status_key="has_error",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
    ArrowBinaryDescription(
        key="connected",
        translation_key="connected",
        status_key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ARROW binary sensors."""
    coordinator: ArrowToiletCoordinator = hass.data[DOMAIN][entry.entry_id]
    hidden = unsupported_entity_keys(coordinator.local_name)
    async_add_entities(
        ArrowToiletBinarySensor(coordinator, description)
        for description in BINARY_SENSORS
        if description.key not in hidden
    )


class ArrowToiletBinarySensor(ArrowToiletEntity, BinarySensorEntity):
    """A boolean toilet state."""

    entity_description: ArrowBinaryDescription

    def __init__(
        self, coordinator: ArrowToiletCoordinator, description: ArrowBinaryDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the last reported flag."""
        if self.entity_description.status_key == "connected":
            return self.coordinator.client.connected
        value = (self.coordinator.data or {}).get(self.entity_description.status_key)
        if value is None:
            return None
        return bool(value)
