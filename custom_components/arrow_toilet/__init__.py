"""The ARROW toilet BLE integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .capabilities import unsupported_entity_keys
from .const import DOMAIN
from .coordinator import ArrowToiletCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up ARROW toilet from a config entry."""
    coordinator = ArrowToiletCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _remove_unsupported_entities(hass, entry, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    coordinator: ArrowToiletCoordinator | None = hass.data.get(DOMAIN, {}).pop(
        entry.entry_id, None
    )
    if coordinator is not None:
        await coordinator.async_shutdown()
    return unload_ok


def _remove_unsupported_entities(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: ArrowToiletCoordinator
) -> None:
    """Drop entities this model does not have, including ones created earlier."""
    unsupported = unsupported_entity_keys(coordinator.local_name)
    if not unsupported:
        return
    registry = er.async_get(hass)
    prefix = f"{coordinator.address}_"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = entity.unique_id[len(prefix) :] if entity.unique_id.startswith(prefix) else ""
        if key in unsupported:
            registry.async_remove(entity.entity_id)


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
