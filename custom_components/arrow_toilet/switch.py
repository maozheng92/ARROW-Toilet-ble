"""Switch entities for ARROW toilets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capabilities import unsupported_entity_keys
from .const import (
    CMD_ATMOSPHERE_LIGHT,
    CMD_AUTO_CLEAN,
    CMD_AUTO_FOAM,
    CMD_COOL_HOT,
    CMD_FOAM,
    CMD_MASSAGE,
    CMD_MOVE_CLEAN,
    CMD_NIGHT_LIGHT,
    CMD_PULSE,
    CMD_SEAT_SMART_TEMP,
    CMD_STERILIZE_WATER,
    CMD_WATER_SMART_TEMP,
    DOMAIN,
    ORDER_OFF,
    ORDER_ON,
)
from .coordinator import ArrowToiletCoordinator
from .entity import ArrowToiletEntity


@dataclass(frozen=True, kw_only=True)
class ArrowSwitchDescription(SwitchEntityDescription):
    """Switch mapped to a status flag and command byte."""

    status_key: str
    command: int


SWITCHES: tuple[ArrowSwitchDescription, ...] = (
    ArrowSwitchDescription(
        key="night_light",
        translation_key="night_light",
        status_key="night_light",
        command=CMD_NIGHT_LIGHT,
    ),
    ArrowSwitchDescription(
        key="atmosphere_light",
        translation_key="atmosphere_light",
        status_key="atmosphere_light",
        command=CMD_ATMOSPHERE_LIGHT,
    ),
    ArrowSwitchDescription(
        key="auto_clean",
        translation_key="auto_clean",
        status_key="auto_clean",
        command=CMD_AUTO_CLEAN,
    ),
    ArrowSwitchDescription(
        key="sterilized_water",
        translation_key="sterilized_water",
        status_key="sterilized_water",
        command=CMD_STERILIZE_WATER,
    ),
    ArrowSwitchDescription(
        key="foam",
        translation_key="foam",
        status_key="foam",
        command=CMD_FOAM,
    ),
    ArrowSwitchDescription(
        key="auto_foam",
        translation_key="auto_foam",
        status_key="auto_foam",
        command=CMD_AUTO_FOAM,
    ),
    ArrowSwitchDescription(
        key="water_smart_temp",
        translation_key="water_smart_temp",
        status_key="water_smart_temp",
        command=CMD_WATER_SMART_TEMP,
    ),
    ArrowSwitchDescription(
        key="seat_smart_temp",
        translation_key="seat_smart_temp",
        status_key="seat_smart_temp",
        command=CMD_SEAT_SMART_TEMP,
    ),
    ArrowSwitchDescription(
        key="move_clean",
        translation_key="move_clean",
        status_key="move_clean",
        command=CMD_MOVE_CLEAN,
    ),
    ArrowSwitchDescription(
        key="cool_hot_clean",
        translation_key="cool_hot_clean",
        status_key="cool_hot_clean",
        command=CMD_COOL_HOT,
    ),
    ArrowSwitchDescription(
        key="pulse_clean",
        translation_key="pulse_clean",
        status_key="pulse_active",
        command=CMD_PULSE,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ARROW switches."""
    coordinator: ArrowToiletCoordinator = hass.data[DOMAIN][entry.entry_id]
    hidden = unsupported_entity_keys(coordinator.local_name)
    async_add_entities(
        ArrowToiletSwitch(coordinator, description)
        for description in SWITCHES
        if description.key not in hidden
    )


class ArrowToiletSwitch(ArrowToiletEntity, SwitchEntity):
    """A boolean toilet setting."""

    entity_description: ArrowSwitchDescription

    def __init__(
        self, coordinator: ArrowToiletCoordinator, description: ArrowSwitchDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the last reported flag."""
        value = (self.coordinator.data or {}).get(self.entity_description.status_key)
        if value is None:
            return None
        return bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the function on."""
        pairs = [(self.entity_description.command, ORDER_ON)]
        if self.entity_description.key == "pulse_clean":
            massage = (self.coordinator.data or {}).get("massage_class")
            if not massage:
                pairs.append((CMD_MASSAGE, ORDER_ON))
        await self.coordinator.async_send_pairs(pairs)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the function off."""
        pairs = [(self.entity_description.command, ORDER_OFF)]
        if self.entity_description.key == "pulse_clean":
            pairs.append((CMD_MASSAGE, ORDER_OFF))
        await self.coordinator.async_send_pairs(pairs)
