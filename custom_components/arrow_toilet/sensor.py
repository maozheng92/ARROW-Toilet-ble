"""Sensor entities for ARROW toilets."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import ArrowToiletCoordinator
from .entity import ArrowToiletEntity


@dataclass(frozen=True, kw_only=True)
class ArrowSensorDescription(SensorEntityDescription):
    """Sensor mapped to a coordinator data key."""

    status_key: str


SENSORS: tuple[ArrowSensorDescription, ...] = (
    ArrowSensorDescription(
        key="water_temp_gear",
        translation_key="water_temp_gear",
        status_key="water_temp",
    ),
    ArrowSensorDescription(
        key="seat_temp_gear",
        translation_key="seat_temp_gear",
        status_key="seat_temp",
    ),
    ArrowSensorDescription(
        key="wind_temp_gear",
        translation_key="wind_temp_gear",
        status_key="wind_temp",
    ),
    ArrowSensorDescription(
        key="mcu_version",
        translation_key="mcu_version",
        status_key="mcu_version",
    ),
    ArrowSensorDescription(
        key="foam_level",
        translation_key="foam_level",
        status_key="foam_level",
    ),
    ArrowSensorDescription(
        key="error_code",
        translation_key="error_code",
        status_key="error_code",
    ),
    ArrowSensorDescription(
        key="model",
        translation_key="model",
        status_key="model",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ARROW sensors."""
    coordinator: ArrowToiletCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(ArrowToiletSensor(coordinator, description) for description in SENSORS)


class ArrowToiletSensor(ArrowToiletEntity, SensorEntity):
    """A read-only toilet value."""

    entity_description: ArrowSensorDescription

    def __init__(
        self, coordinator: ArrowToiletCoordinator, description: ArrowSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | int | None:
        """Return the last reported value."""
        return (self.coordinator.data or {}).get(self.entity_description.status_key)
