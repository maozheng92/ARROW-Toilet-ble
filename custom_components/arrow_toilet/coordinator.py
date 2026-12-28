"""Coordinator for one ARROW toilet."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.components.bluetooth import async_last_service_info
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .ble_client import ArrowBleClient, ArrowConnectionError
from .const import (
    ALT_LOCAL_NAMES,
    CONF_ADDRESS,
    CONF_IDLE_DISCONNECT,
    CONF_LOCAL_NAME,
    DEFAULT_IDLE_DISCONNECT,
    DOMAIN,
    KEEPALIVE_INTERVAL,
    LOCAL_NAME_PREFIX,
)
from .protocol import (
    ArrowSession,
    build_inner_query,
    build_inner_set,
    take_complete_packet,
)

_LOGGER = logging.getLogger(__name__)

PAIR_TIMEOUT = 4.0
PAIR_ATTEMPTS = 2


class ArrowToiletCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Keep toilet state and serialize BLE commands."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=None)
        self.entry = entry
        self.address: str = entry.data[CONF_ADDRESS]
        self.local_name: str | None = entry.data.get(CONF_LOCAL_NAME)
        self.session = ArrowSession(self.local_name)
        self.client = ArrowBleClient(
            hass,
            self.address,
            self._handle_notification,
            self._handle_disconnect,
        )
        self._command_lock = asyncio.Lock()
        self._rx_buffer = bytearray()
        self._pair_event = asyncio.Event()
        self._session_event = asyncio.Event()
        self._status_event = asyncio.Event()
        self._idle_handle: asyncio.TimerHandle | None = None
        self._keepalive_handle: asyncio.TimerHandle | None = None
        self._pairing = False
        self._rx_chunks = 0
        self._last_rx = b""
        self._last_decode: dict[str, Any] | None = None
        self.available = False
        self.data = self.session.state.as_dict()

    @property
    def idle_disconnect(self) -> int:
        """Seconds of inactivity before the BLE link is released."""
        return int(self.entry.options.get(CONF_IDLE_DISCONNECT, DEFAULT_IDLE_DISCONNECT))

    async def async_shutdown(self) -> None:
        """Disconnect and cancel timers."""
        self._cancel_idle()
        self._cancel_keepalive()
        await self.client.async_disconnect()

    async def async_connect_and_sync(self) -> None:
        """Connect, complete the handshake and query status."""
        try:
            async with self._command_lock:
                await self._async_ensure_ready()
                await self._async_query_status()
                self._arm_idle()
        except ArrowConnectionError as err:
            raise HomeAssistantError(f"ARROW toilet: {err}") from err

    async def async_send_pairs(self, pairs: list[tuple[int, int]]) -> None:
        """Send one or more set commands and refresh status."""
        try:
            async with self._command_lock:
                await self._async_ensure_ready()
                frame = self.session.build_control_frame(build_inner_set(pairs))
                await self.client.async_write(frame)
                await asyncio.sleep(0.4)
                await self._async_query_status()
                self._arm_idle()
        except ArrowConnectionError as err:
            raise HomeAssistantError(f"ARROW toilet: {err}") from err

    async def async_refresh(self) -> None:
        """Query the latest status."""
        await self.async_connect_and_sync()

    async def async_disconnect(self) -> None:
        """Release the BLE link so the mini-program can connect."""
        self._cancel_idle()
        self._cancel_keepalive()
        await self.client.async_disconnect()
        self.available = False
        self.async_set_updated_data(self.session.state.as_dict())

    async def _async_ensure_ready(self) -> None:
        if self.client.connected and self.session.session_key:
            return
        names = self._pairing_names()
        last_error: Exception | None = None
        for attempt in range(PAIR_ATTEMPTS):
            name = names[attempt % len(names)] if names else self.local_name
            try:
                await self._async_handshake(name)
                self.available = True
                return
            except ArrowConnectionError as err:
                last_error = err
                _LOGGER.warning(
                    "Handshake attempt %s/%s for %s using name %s failed: %s",
                    attempt + 1,
                    PAIR_ATTEMPTS,
                    self.address,
                    name,
                    err,
                )
                await self.client.async_disconnect()
                await asyncio.sleep(0.5)
        raise ArrowConnectionError(str(last_error) if last_error else "pairing timed out")

    async def _async_handshake(self, local_name: str | None) -> None:
        if not local_name:
            raise ArrowConnectionError("missing advertised local name for pairing")
        self._rx_buffer.clear()
        self._pair_event.clear()
        self._session_event.clear()
        self._rx_chunks = 0
        self._last_rx = b""
        self._last_decode = None
        self._pairing = True
        names: list[str] = []
        for value in (local_name, *self._pairing_names()):
            for candidate in self._expand_pairing_name(value):
                if candidate not in names:
                    names.append(candidate)
        strategies = (
            (True, False),
            (False, False),
            (True, True),
            (False, True),
        )
        try:
            await self.client.async_connect()
            await asyncio.sleep(0.8)
            paired_name: str | None = None
            for index, name in enumerate(names):
                name_strategies = strategies if index == 0 else ((True, False),)
                for with_response, chunked in name_strategies:
                    self.session.reset()
                    self.session.set_local_name(name)
                    self._pair_event.clear()
                    self._rx_buffer.clear()
                    self.client.set_write_options(
                        with_response=with_response, chunked=chunked
                    )
                    _LOGGER.warning(
                        "Pairing %s with name %s write_response=%s chunked=%s mtu=%s",
                        self.address,
                        name,
                        with_response,
                        chunked,
                        self.client.mtu_size,
                    )
                    await self.client.async_write(self.session.build_pair_frame())
                    try:
                        await asyncio.wait_for(self._pair_event.wait(), PAIR_TIMEOUT)
                    except TimeoutError:
                        if self._rx_chunks == 0:
                            continue
                        break
                    paired_name = name
                    break
                if paired_name:
                    break
            if not paired_name:
                raise ArrowConnectionError(self._pairing_timeout_detail(local_name))
            if paired_name != self.local_name:
                self.local_name = paired_name
            await self.client.async_write(self.session.build_session_frame())
            try:
                await asyncio.wait_for(self._session_event.wait(), 8)
            except TimeoutError:
                _LOGGER.debug("Session confirmation timed out for %s", self.address)
        finally:
            self._pairing = False
            self.client.set_write_options(chunked=False)

    def _pairing_timeout_detail(self, local_name: str) -> str:
        last = self._last_decode or {}
        rx = self._last_rx.hex(" ") if self._last_rx else "none"
        return (
            "pairing timed out"
            f" (name={local_name}, rx_chunks={self._rx_chunks},"
            f" last_decode={last.get('reason', 'none')},"
            f" last_rx={rx})"
        )

    def _pairing_names(self) -> list[str]:
        names: list[str] = []
        for value in (self._advertised_name(), self.local_name, self.entry.title):
            if not value:
                continue
            text = str(value).strip()
            if not text or text == self.address or text in names:
                continue
            if text.startswith(LOCAL_NAME_PREFIX) or text in ALT_LOCAL_NAMES or self.local_name == text:
                names.append(text)
        if self.local_name and self.local_name not in names:
            names.append(self.local_name)
        return names

    def _expand_pairing_name(self, local_name: str) -> list[str]:
        names: list[str] = []
        for value in (local_name, local_name.replace(" ", "_"), local_name.replace(" ", "")):
            if value and value not in names:
                names.append(value)
            if value and not value.startswith(LOCAL_NAME_PREFIX):
                prefixed = f"{LOCAL_NAME_PREFIX}{value}"
                if prefixed not in names:
                    names.append(prefixed)
        if "AKB1132-P" in local_name:
            for suffix in ("", "L", "M"):
                candidate = f"{LOCAL_NAME_PREFIX}AKB1132-P{suffix}"
                if candidate not in names:
                    names.append(candidate)
        return names

    def _advertised_name(self) -> str | None:
        try:
            info = async_last_service_info(self.hass, self.address, connectable=True)
        except Exception:  # noqa: BLE001 - older HA builds may not expose this helper
            info = None
        if info is None:
            return None
        advertisement = getattr(info, "advertisement", None)
        local_name = (
            getattr(advertisement, "local_name", None)
            or getattr(info, "local_name", None)
            or getattr(info, "name", None)
        )
        if local_name == "ARROW_F26":
            return "ARROW_FST0819S"
        return local_name

    async def _async_query_status(self) -> None:
        self._status_event.clear()
        await self.client.async_write(
            self.session.build_control_frame(build_inner_query())
        )
        try:
            await asyncio.wait_for(self._status_event.wait(), 5)
        except TimeoutError:
            _LOGGER.debug("Status query timed out for %s", self.address)
        self.async_set_updated_data(self.session.state.as_dict())

    def _handle_notification(self, data: bytes) -> None:
        self.hass.loop.call_soon_threadsafe(self._consume_notification, data)

    def _consume_notification(self, data: bytes) -> None:
        self._rx_chunks += 1
        self._last_rx = data
        if self._pairing:
            _LOGGER.warning("RX chunk from %s: %s", self.address, data.hex(" "))
        self._rx_buffer.extend(data)
        while True:
            packet = take_complete_packet(self._rx_buffer)
            if packet is None:
                break
            try:
                result = self.session.handle_notification(packet)
            except Exception:  # noqa: BLE001 - keep the notify path alive
                _LOGGER.exception("Failed to decode notification from %s", self.address)
                continue
            self._last_decode = result
            if not result.get("ok"):
                log = _LOGGER.warning if self._pairing else _LOGGER.debug
                log("Ignored notification from %s: %s packet=%s", self.address, result, packet.hex(" "))
                continue
            event = result.get("event")
            if event == "paired":
                self._pair_event.set()
            elif event == "session":
                self._session_event.set()
            elif event == "status":
                self.available = True
                self._status_event.set()
                self.async_set_updated_data(self.session.state.as_dict())

    @callback
    def _handle_disconnect(self) -> None:
        self._cancel_idle()
        self._cancel_keepalive()
        self.available = False
        self.session.reset()
        self.async_set_updated_data(self.session.state.as_dict())

    def _arm_idle(self) -> None:
        self._cancel_idle()
        self._cancel_keepalive()
        timeout = self.idle_disconnect
        if timeout <= 0:
            if self.client.connected:
                self._schedule_keepalive()
            return
        self._idle_handle = self.hass.loop.call_later(
            timeout, lambda: self.hass.async_create_task(self.async_disconnect())
        )

    def _schedule_keepalive(self) -> None:
        self._cancel_keepalive()
        self._keepalive_handle = self.hass.loop.call_later(
            KEEPALIVE_INTERVAL,
            lambda: self.hass.async_create_task(self._async_keepalive()),
        )

    async def _async_keepalive(self) -> None:
        """Query status so a held BLE link stays active and state stays current."""
        self._keepalive_handle = None
        if self.idle_disconnect > 0 or not self.client.connected:
            return
        try:
            async with self._command_lock:
                if (
                    self.idle_disconnect <= 0
                    and self.client.connected
                    and self.session.session_key
                ):
                    await self._async_query_status()
        except Exception:  # noqa: BLE001 - a dropped link is handled by disconnect
            _LOGGER.debug("Keepalive query failed for %s", self.address, exc_info=True)
        if self.idle_disconnect <= 0 and self.client.connected:
            self._schedule_keepalive()

    def _cancel_idle(self) -> None:
        if self._idle_handle is not None:
            self._idle_handle.cancel()
            self._idle_handle = None

    def _cancel_keepalive(self) -> None:
        if self._keepalive_handle is not None:
            self._keepalive_handle.cancel()
            self._keepalive_handle = None
