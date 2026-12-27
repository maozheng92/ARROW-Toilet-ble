"""Button entities for ARROW toilets."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capabilities import unsupported_entity_keys
from .const import (
    CMD_CLEAN_MODE,
    CMD_COVER,
    CMD_DRY,
    CMD_FLUSH,
    CMD_NOZZLE_CLEAN,
    DOMAIN,
    ORDER_BIG_FLUSH,
    ORDER_COVER_OPEN,
    ORDER_HIP_HELP,
    ORDER_HIP_MASSAGE,
    ORDER_HIP_WASH,
    ORDER_OFF,
    ORDER_ON,
    ORDER_ONE_KEY_HIP,
    ORDER_ONE_KEY_WOMAN,
    ORDER_SEAT_OPEN,
    ORDER_SILENT_FLUSH,
    ORDER_SMALL_FLUSH,
    ORDER_WOMAN_SPA,
    ORDER_WOMAN_WASH,
)
from .coordinator import ArrowToiletCoordinator
from .entity import ArrowToiletEntity


@dataclass(frozen=True, kw_only=True)
class ArrowButtonDescription(ButtonEntityDescription):
    """Button that sends one BLE command pair, or a special action."""

    pairs: tuple[tuple[int, int], ...] | None = None
    action: str | None = None


BUTTONS: tuple[ArrowButtonDescription, ...] = (
    ArrowButtonDescription(
        key="big_flush",
        translation_key="big_flush",
        pairs=((CMD_FLUSH, ORDER_BIG_FLUSH),),
    ),
    ArrowButtonDescription(
        key="small_flush",
        translation_key="small_flush",
        pairs=((CMD_FLUSH, ORDER_SMALL_FLUSH),),
    ),
    ArrowButtonDescription(
        key="silent_flush",
        translation_key="silent_flush",
        pairs=((CMD_FLUSH, ORDER_SILENT_FLUSH),),
    ),
    ArrowButtonDescription(
        key="hip_wash",
        translation_key="hip_wash",
        pairs=((CMD_CLEAN_MODE, ORDER_HIP_WASH),),
    ),
    ArrowButtonDescription(
        key="woman_wash",
        translation_key="woman_wash",
        pairs=((CMD_CLEAN_MODE, ORDER_WOMAN_WASH),),
    ),
    ArrowButtonDescription(
        key="one_key_hip_wash",
        translation_key="one_key_hip_wash",
        pairs=((CMD_CLEAN_MODE, ORDER_ONE_KEY_HIP),),
    ),
    ArrowButtonDescription(
        key="one_key_woman_wash",
        translation_key="one_key_woman_wash",
        pairs=((CMD_CLEAN_MODE, ORDER_ONE_KEY_WOMAN),),
    ),
    ArrowButtonDescription(
        key="hip_massage",
        translation_key="hip_massage",
        pairs=((CMD_CLEAN_MODE, ORDER_HIP_MASSAGE),),
    ),
    ArrowButtonDescription(
        key="woman_spa",
        translation_key="woman_spa",
        pairs=((CMD_CLEAN_MODE, ORDER_WOMAN_SPA),),
    ),
    ArrowButtonDescription(
        key="hip_help",
        translation_key="hip_help",
        pairs=((CMD_CLEAN_MODE, ORDER_HIP_HELP),),
    ),
    ArrowButtonDescription(
        key="stop",
        translation_key="stop",
        pairs=((CMD_CLEAN_MODE, ORDER_OFF), (CMD_DRY, ORDER_OFF)),
    ),
    ArrowButtonDescription(
        key="dry",
        translation_key="dry",
        pairs=((CMD_DRY, ORDER_ON),),
    ),
    ArrowButtonDescription(
        key="open_cover",
        translation_key="open_cover",
        pairs=((CMD_COVER, ORDER_COVER_OPEN),),
    ),
    ArrowButtonDescription(
        key="close_cover",
        translation_key="close_cover",
        pairs=((CMD_COVER, ORDER_OFF),),
    ),
    ArrowButtonDescription(
        key="open_seat",
        translation_key="open_seat",
        pairs=((CMD_COVER, ORDER_SEAT_OPEN),),
    ),
    ArrowButtonDescription(
        key="close_seat",
        translation_key="close_seat",
        pairs=((CMD_COVER, ORDER_COVER_OPEN),),
    ),
    ArrowButtonDescription(
        key="nozzle_clean",
        translation_key="nozzle_clean",
        pairs=((CMD_NOZZLE_CLEAN, ORDER_ON),),
    ),
    ArrowButtonDescription(
        key="refresh",
        translation_key="refresh",
        action="refresh",
    ),
    ArrowButtonDescription(
        key="disconnect",
        translation_key="disconnect",
        action="disconnect",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ARROW buttons."""
    coordinator: ArrowToiletCoordinator = hass.data[DOMAIN][entry.entry_id]
    hidden = unsupported_entity_keys(coordinator.local_name)
    async_add_entities(
        ArrowToiletButton(coordinator, description)
        for description in BUTTONS
        if description.key not in hidden
    )


class ArrowToiletButton(ArrowToiletEntity, ButtonEntity):
    """A toilet action button."""

    entity_description: ArrowButtonDescription

    def __init__(
        self, coordinator: ArrowToiletCoordinator, description: ArrowButtonDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        """Send the mapped command."""
        if self.entity_description.action == "refresh":
            await self.coordinator.async_refresh()
            return
        if self.entity_description.action == "disconnect":
            await self.coordinator.async_disconnect()
            return
        if self.entity_description.pairs:
            await self.coordinator.async_send_pairs(list(self.entity_description.pairs))
