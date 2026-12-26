"""Config flow for ARROW toilet BLE."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback

from .const import (
    ALT_LOCAL_NAMES,
    CONF_IDLE_DISCONNECT,
    CONF_LOCAL_NAME,
    DEFAULT_IDLE_DISCONNECT,
    DOMAIN,
    LOCAL_NAME_PREFIX,
)


def _advertised_name(info: BluetoothServiceInfoBleak) -> str | None:
    """Return the pairing name advertised by the toilet."""
    advertisement = getattr(info, "advertisement", None)
    local_name = (
        getattr(advertisement, "local_name", None)
        or getattr(info, "local_name", None)
        or info.name
    )
    if local_name == "ARROW_F26":
        return "ARROW_FST0819S"
    return local_name


def _is_arrow_device(info: BluetoothServiceInfoBleak) -> bool:
    name = info.name or ""
    local_name = _advertised_name(info) or name
    if local_name.startswith(LOCAL_NAME_PREFIX) or name.startswith(LOCAL_NAME_PREFIX):
        return True
    return local_name in ALT_LOCAL_NAMES or name in ALT_LOCAL_NAMES


class ArrowToiletConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for ARROW toilets."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovery: BluetoothServiceInfoBleak | None = None
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle bluetooth discovery."""
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovery = discovery_info
        self.context["title_placeholders"] = {
            "name": discovery_info.name or discovery_info.address
        }
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered device."""
        assert self._discovery is not None
        if user_input is not None:
            return self._async_create_from_discovery(self._discovery)
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={
                "name": self._discovery.name or self._discovery.address
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a discovered toilet or enter an address."""
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            discovery = self._discovered.get(address)
            local_name = None
            title = address
            if discovery is not None:
                local_name = _advertised_name(discovery)
                title = local_name or discovery.name or address
            elif user_input.get(CONF_LOCAL_NAME):
                local_name = user_input[CONF_LOCAL_NAME]
                title = local_name
            return self.async_create_entry(
                title=title,
                data={CONF_ADDRESS: address, CONF_LOCAL_NAME: local_name},
            )

        current = self._async_current_ids()
        self._discovered = {
            info.address: info
            for info in async_discovered_service_info(self.hass, connectable=True)
            if info.address not in current and _is_arrow_device(info)
        }
        if self._discovered:
            choices = {
                address: f"{info.name or 'ARROW'} ({address})"
                for address, info in self._discovered.items()
            }
            schema: dict[Any, Any] = {vol.Required(CONF_ADDRESS): vol.In(choices)}
        else:
            schema = {
                vol.Required(CONF_ADDRESS): str,
                vol.Required(CONF_LOCAL_NAME): str,
            }
        return self.async_show_form(step_id="user", data_schema=vol.Schema(schema))

    def _async_create_from_discovery(
        self, discovery: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        return self.async_create_entry(
            title=_advertised_name(discovery) or discovery.name or discovery.address,
            data={
                CONF_ADDRESS: discovery.address,
                CONF_LOCAL_NAME: _advertised_name(discovery),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):  # type: ignore[no-untyped-def]
        """Return the options flow."""
        return ArrowToiletOptionsFlow()


class ArrowToiletOptionsFlow(OptionsFlow):
    """Handle options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage idle disconnect."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_IDLE_DISCONNECT,
                        default=self.config_entry.options.get(
                            CONF_IDLE_DISCONNECT, DEFAULT_IDLE_DISCONNECT
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=0, max=600)),
                }
            ),
        )
