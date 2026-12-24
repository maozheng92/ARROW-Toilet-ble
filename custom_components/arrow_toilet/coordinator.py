"""Coordinator for one ARROW toilet."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .ble_client import ArrowBleClient, ArrowConnectionError
from .const import (
    CONF_ADDRESS,
    CONF_IDLE_DISCONNECT,
    CONF_LOCAL_NAME,
    DEFAULT_IDLE_DISCONNECT,
    DOMAIN,
)
from .protocol import (
    ArrowSession,
    build_inner_query,
    build_inner_set,
    parse_ble_frame,
)

_LOGGER = logging.getLogger(__name__)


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
        self.available = False
        self.data = self.session.state.as_dict()

    @property
    def idle_disconnect(self) -> int:
        """Seconds of inactivity before the BLE link is released."""
        return int(self.entry.options.get(CONF_IDLE_DISCONNECT, DEFAULT_IDLE_DISCONNECT))

    async def async_shutdown(self) -> None:
        """Disconnect and cancel timers."""
        self._cancel_idle()
        await self.client.async_disconnect()

    async def async_connect_and_sync(self) -> None:
        """Connect, complete the handshake and query status."""
        async with self._command_lock:
            await self._async_ensure_ready()
            await self._async_query_status()
            self._arm_idle()

    async def async_send_pairs(self, pairs: list[tuple[int, int]]) -> None:
        """Send one or more set commands and refresh status."""
        async with self._command_lock:
            await self._async_ensure_ready()
            frame = self.session.build_control_frame(build_inner_set(pairs))
            await self.client.async_write(frame)
            await asyncio.sleep(0.4)
            await self._async_query_status()
            self._arm_idle()

    async def async_refresh(self) -> None:
        """Query the latest status."""
        await self.async_connect_and_sync()

    async def async_disconnect(self) -> None:
        """Release the BLE link so the mini-program can connect."""
        self._cancel_idle()
        await self.client.async_disconnect()
        self.available = False
        self.async_set_updated_data(self.session.state.as_dict())

    async def _async_ensure_ready(self) -> None:
        if self.client.connected and self.session.session_key:
            return
        self.session.reset()
        self._rx_buffer.clear()
        self._pair_event.clear()
        self._session_event.clear()
        await self.client.async_connect()
        await asyncio.sleep(0.3)
        await self.client.async_write(self.session.build_pair_frame())
        try:
            await asyncio.wait_for(self._pair_event.wait(), 8)
        except TimeoutError as err:
            await self.client.async_disconnect()
            raise ArrowConnectionError("pairing timed out") from err
        await self.client.async_write(self.session.build_session_frame())
        try:
            await asyncio.wait_for(self._session_event.wait(), 8)
        except TimeoutError:
            _LOGGER.debug("Session confirmation timed out for %s", self.address)
        self.available = True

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
        self._rx_buffer.extend(data)
        while True:
            frame = parse_ble_frame(bytes(self._rx_buffer))
            if frame is None:
                if self._rx_buffer and self._rx_buffer[0] not in (0x01, 0xAA):
                    self._rx_buffer.clear()
                break
            consumed = len(frame.raw) if frame.raw == bytes(self._rx_buffer[: len(frame.raw)]) else len(self._rx_buffer)
            # parse_ble_frame uses the whole buffer when complete; drop consumed bytes.
            if self._rx_buffer[0] == 0x01 and len(self._rx_buffer) >= 3:
                consumed = self._rx_buffer[1] + 3
            else:
                consumed = len(self._rx_buffer)
            packet = bytes(self._rx_buffer[:consumed])
            del self._rx_buffer[:consumed]
            try:
                result = self.session.handle_notification(packet)
            except Exception:  # noqa: BLE001 - keep the notify path alive
                _LOGGER.exception("Failed to decode notification from %s", self.address)
                continue
            if not result.get("ok"):
                _LOGGER.debug("Ignored notification from %s: %s", self.address, result)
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
        self.available = False
        self.session.reset()
        self.async_set_updated_data(self.session.state.as_dict())

    def _arm_idle(self) -> None:
        self._cancel_idle()
        timeout = self.idle_disconnect
        if timeout <= 0:
            return
        self._idle_handle = self.hass.loop.call_later(
            timeout, lambda: self.hass.async_create_task(self.async_disconnect())
        )

    def _cancel_idle(self) -> None:
        if self._idle_handle is not None:
            self._idle_handle.cancel()
            self._idle_handle = None
