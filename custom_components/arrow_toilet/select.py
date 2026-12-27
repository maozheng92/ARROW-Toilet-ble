"""Select entities for ARROW toilet gears."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capabilities import unsupported_entity_keys
from .const import (
    CMD_FOAM_CONCENTRATION,
    CMD_FOAM_MODE,
    CMD_HIP_WASH_TIME,
    CMD_MASSAGE,
    CMD_NOZZLE_POSITION,
    CMD_SEAT_TEMP,
    CMD_SWING_WIDTH,
    CMD_WATER_PRESSURE,
    CMD_WATER_TEMP,
    CMD_WIND_SPEED,
    CMD_WIND_TEMP,
    CMD_WOMAN_WASH_TIME,
    DOMAIN,
    FOAM_CONCENTRATION_OPTIONS,
    FOAM_MODE_OPTIONS,
    GEAR_OPTIONS,
    PULSE_FREQUENCY_OPTIONS,
    SWING_OPTIONS,
    WASH_TIME_OPTIONS,
)
from .coordinator import ArrowToiletCoordinator
from .entity import ArrowToiletEntity


@dataclass(frozen=True, kw_only=True)
class ArrowSelectDescription(SelectEntityDescription):
    """Select mapped to a status field and command byte."""

    status_key: str
    command: int
    orders: dict[str, int] | None = None


SELECTS: tuple[ArrowSelectDescription, ...] = (
    ArrowSelectDescription(
        key="water_temp",
        translation_key="water_temp",
        status_key="water_temp",
        command=CMD_WATER_TEMP,
        options=GEAR_OPTIONS,
    ),
    ArrowSelectDescription(
        key="seat_temp",
        translation_key="seat_temp",
        status_key="seat_temp",
        command=CMD_SEAT_TEMP,
        options=GEAR_OPTIONS,
    ),
    ArrowSelectDescription(
        key="wind_temp",
        translation_key="wind_temp",
        status_key="wind_temp",
        command=CMD_WIND_TEMP,
        options=GEAR_OPTIONS,
    ),
    ArrowSelectDescription(
        key="water_pressure",
        translation_key="water_pressure",
        status_key="water_pressure",
        command=CMD_WATER_PRESSURE,
        options=GEAR_OPTIONS,
    ),
    ArrowSelectDescription(
        key="nozzle_position",
        translation_key="nozzle_position",
        status_key="nozzle_position",
        command=CMD_NOZZLE_POSITION,
        options=GEAR_OPTIONS,
    ),
    ArrowSelectDescription(
        key="wind_speed",
        translation_key="wind_speed",
        status_key="wind_speed",
        command=CMD_WIND_SPEED,
        options=GEAR_OPTIONS,
    ),
    ArrowSelectDescription(
        key="foam_concentration",
        translation_key="foam_concentration",
        status_key="foam_concentration",
        command=CMD_FOAM_CONCENTRATION,
        options=list(FOAM_CONCENTRATION_OPTIONS),
        orders=FOAM_CONCENTRATION_OPTIONS,
    ),
    ArrowSelectDescription(
        key="foam_mode",
        translation_key="foam_mode",
        status_key="foam_mode",
        command=CMD_FOAM_MODE,
        options=list(FOAM_MODE_OPTIONS),
        orders=FOAM_MODE_OPTIONS,
    ),
    ArrowSelectDescription(
        key="hip_wash_time",
        translation_key="hip_wash_time",
        status_key="hip_wash_time",
        command=CMD_HIP_WASH_TIME,
        options=list(WASH_TIME_OPTIONS),
        orders=WASH_TIME_OPTIONS,
    ),
    ArrowSelectDescription(
        key="woman_wash_time",
        translation_key="woman_wash_time",
        status_key="woman_wash_time",
        command=CMD_WOMAN_WASH_TIME,
        options=list(WASH_TIME_OPTIONS),
        orders=WASH_TIME_OPTIONS,
    ),
    ArrowSelectDescription(
        key="swing_width",
        translation_key="swing_width",
        status_key="swing_width",
        command=CMD_SWING_WIDTH,
        options=SWING_OPTIONS,
    ),
    ArrowSelectDescription(
        key="pulse_frequency",
        translation_key="pulse_frequency",
        status_key="massage_class",
        command=CMD_MASSAGE,
        options=list(PULSE_FREQUENCY_OPTIONS),
        orders=PULSE_FREQUENCY_OPTIONS,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ARROW selects."""
    coordinator: ArrowToiletCoordinator = hass.data[DOMAIN][entry.entry_id]
    hidden = unsupported_entity_keys(coordinator.local_name)
    async_add_entities(
        ArrowToiletSelect(coordinator, description)
        for description in SELECTS
        if description.key not in hidden
    )


class ArrowToiletSelect(ArrowToiletEntity, SelectEntity):
    """A gear selector."""

    entity_description: ArrowSelectDescription

    def __init__(
        self, coordinator: ArrowToiletCoordinator, description: ArrowSelectDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_options = list(description.options or GEAR_OPTIONS)

    @property
    def current_option(self) -> str | None:
        """Return the last reported gear."""
        value = (self.coordinator.data or {}).get(self.entity_description.status_key)
        if value is None:
            return None
        orders = self.entity_description.orders
        if orders:
            for label, order in orders.items():
                if order == int(value):
                    return label
            if self.entity_description.status_key in {"hip_wash_time", "woman_wash_time"}:
                label = f"{int(value)}秒"
                if label not in self._attr_options:
                    self._attr_options = [*self._attr_options, label]
                return label
            option = str(int(value))
            if option not in self._attr_options:
                self._attr_options = [*self._attr_options, option]
            return option
        option = str(int(value))
        if option not in self._attr_options:
            self._attr_options = [*self._attr_options, option]
        return option

    async def async_select_option(self, option: str) -> None:
        """Write the selected gear."""
        orders = self.entity_description.orders
        if orders and option in orders:
            order = orders[option]
        elif option.endswith("秒"):
            order = int(option[:-1])
        else:
            order = int(option)
        if self.entity_description.command in (CMD_HIP_WASH_TIME, CMD_WOMAN_WASH_TIME):
            order //= 10
        await self.coordinator.async_send_pairs(
            [(self.entity_description.command, order)]
        )
