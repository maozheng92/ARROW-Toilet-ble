"""BLE transport for ARROW toilets."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    close_stale_connections_by_address,
    establish_connection,
)
from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.core import HomeAssistant, callback

from .const import (
    ALT_NOTIFY_UUID,
    ALT_SERVICE_UUID,
    ALT_WRITE_UUID,
    NOTIFY_UUID,
    SERVICE_UUID,
    WRITE_UUID,
)

_LOGGER = logging.getLogger(__name__)

WRITE_TIMEOUT = 10.0
MAX_WRITE_ATTEMPTS = 3


class ArrowConnectionError(Exception):
    """Raised when the toilet cannot be reached."""


class ArrowBleClient:
    """Manage the GATT link to one ARROW toilet."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        on_notification: Callable[[bytes], None],
        on_disconnect: Callable[[], None],
        connect_timeout: float = 20.0,
    ) -> None:
        self.hass = hass
        self.address = address
        self._on_notification = on_notification
        self._on_disconnect = on_disconnect
        self._connect_timeout = connect_timeout
        self._client: BleakClientWithServiceCache | None = None
        self._write_lock = asyncio.Lock()
        self._connect_lock = asyncio.Lock()
        self._closing = False
        self._notify_uuid = NOTIFY_UUID
        self._write_uuid = WRITE_UUID

    @property
    def connected(self) -> bool:
        """Return True when the GATT link is up."""
        return self._client is not None and self._client.is_connected

    async def async_connect(self) -> None:
        """Connect, discover the ARROW GATT profile and subscribe to notifications."""
        async with self._connect_lock:
            if self.connected:
                return
            device = async_ble_device_from_address(self.hass, self.address, connectable=True)
            if device is None:
                raise ArrowConnectionError(f"{self.address} is not in range")
            await close_stale_connections_by_address(self.address)
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    self.address,
                    disconnected_callback=self._handle_disconnect,
                    timeout=self._connect_timeout,
                )
            except (BleakError, TimeoutError) as err:
                raise ArrowConnectionError(str(err)) from err
            self._client = client
            try:
                self._resolve_characteristics(client)
                await client.start_notify(self._notify_uuid, self._handle_notify)
            except (BleakError, EOFError, ArrowConnectionError) as err:
                await self.async_disconnect()
                raise ArrowConnectionError(f"notify failed: {err}") from err
            _LOGGER.debug("Connected to %s", self.address)

    def _resolve_characteristics(self, client: BleakClientWithServiceCache) -> None:
        services = {service.uuid.lower(): service for service in client.services}
        if SERVICE_UUID in services:
            self._write_uuid = WRITE_UUID
            self._notify_uuid = NOTIFY_UUID
            return
        if ALT_SERVICE_UUID in services:
            self._write_uuid = ALT_WRITE_UUID
            self._notify_uuid = ALT_NOTIFY_UUID
            return
        # Fall back to characteristic lookup in case the service UUID is abbreviated.
        chars = {
            char.uuid.lower()
            for service in client.services
            for char in service.characteristics
        }
        if WRITE_UUID in chars and NOTIFY_UUID in chars:
            self._write_uuid = WRITE_UUID
            self._notify_uuid = NOTIFY_UUID
            return
        if ALT_WRITE_UUID in chars and ALT_NOTIFY_UUID in chars:
            self._write_uuid = ALT_WRITE_UUID
            self._notify_uuid = ALT_NOTIFY_UUID
            return
        raise ArrowConnectionError("ARROW GATT service was not found")

    async def async_disconnect(self) -> None:
        """Tear the link down."""
        self._closing = True
        client, self._client = self._client, None
        if client is None:
            self._closing = False
            return
        try:
            if client.is_connected:
                try:
                    await client.stop_notify(self._notify_uuid)
                except (BleakError, EOFError):
                    pass
                await client.disconnect()
        except (TimeoutError, BleakError, EOFError):
            _LOGGER.debug("Ignoring error while disconnecting %s", self.address)
        finally:
            self._closing = False

    async def async_write(self, frame: bytes) -> None:
        """Write one framed packet."""
        if not self.connected:
            await self.async_connect()
        client = self._client
        if client is None:
            raise ArrowConnectionError("not connected")
        async with self._write_lock:
            last_error: Exception | None = None
            for attempt in range(MAX_WRITE_ATTEMPTS):
                try:
                    await asyncio.wait_for(
                        client.write_gatt_char(self._write_uuid, frame, response=True),
                        WRITE_TIMEOUT,
                    )
                    _LOGGER.debug("TX %s: %s", self.address, frame.hex(" "))
                    return
                except (TimeoutError, BleakError, EOFError) as err:
                    last_error = err
                    _LOGGER.debug(
                        "Write attempt %s/%s failed: %s",
                        attempt + 1,
                        MAX_WRITE_ATTEMPTS,
                        err,
                    )
                    await asyncio.sleep(0.3 * (attempt + 1))
            raise ArrowConnectionError(f"write failed: {last_error}")

    @callback
    def _handle_notify(self, _sender: object, data: bytearray) -> None:
        _LOGGER.debug("RX %s: %s", self.address, bytes(data).hex(" "))
        self._on_notification(bytes(data))

    @callback
    def _handle_disconnect(self, _client: BleakClientWithServiceCache) -> None:
        if self._closing:
            return
        _LOGGER.debug("Disconnected from %s", self.address)
        self._client = None
        self._on_disconnect()
