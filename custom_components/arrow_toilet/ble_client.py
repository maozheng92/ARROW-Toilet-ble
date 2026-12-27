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

from .const import NOTIFY_UUID, WRITE_UUID
from .gatt import describe_gatt, resolve_arrow_characteristics

_LOGGER = logging.getLogger(__name__)

WRITE_TIMEOUT = 10.0
MAX_WRITE_ATTEMPTS = 3
CONNECT_ATTEMPTS = 3
DEFAULT_WRITE_CHUNK = 20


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
        self._notify_uuids: list[str] = [NOTIFY_UUID]
        self._write_uuid = WRITE_UUID
        self._write_with_response = True
        self._chunk_writes = False
        self.mtu_size = 23
        self.last_write_mode = "response"

    @property
    def connected(self) -> bool:
        """Return True when the GATT link is up."""
        return self._client is not None and self._client.is_connected

    async def async_connect(self) -> None:
        """Connect, discover the ARROW GATT profile and subscribe to notifications."""
        async with self._connect_lock:
            if self.connected:
                return
            last_error: Exception | None = None
            for attempt in range(CONNECT_ATTEMPTS):
                try:
                    await self._async_connect_once()
                    return
                except (ArrowConnectionError, BleakError, TimeoutError, EOFError) as err:
                    last_error = err
                    _LOGGER.debug(
                        "Connect attempt %s/%s to %s failed: %s",
                        attempt + 1,
                        CONNECT_ATTEMPTS,
                        self.address,
                        err,
                    )
                    await self.async_disconnect()
                    await asyncio.sleep(0.6 * (attempt + 1))
            raise ArrowConnectionError(str(last_error) if last_error else "connect failed")

    async def _async_connect_once(self) -> None:
        device = async_ble_device_from_address(self.hass, self.address, connectable=True)
        if device is None:
            raise ArrowConnectionError(f"{self.address} is not in range")
        await close_stale_connections_by_address(self.address)
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.address,
            disconnected_callback=self._handle_disconnect,
            timeout=self._connect_timeout,
        )
        self._client = client
        await self._async_ensure_services(client)
        self._resolve_characteristics(client)
        await self._async_prepare_mtu(client)
        await self._async_start_notify(client)
        _LOGGER.info(
            "Connected to %s write=%s notify=%s mtu=%s",
            self.address,
            self._write_uuid,
            self._notify_uuids,
            self.mtu_size,
        )

    async def _async_prepare_mtu(self, client: BleakClientWithServiceCache) -> None:
        """Ask BlueZ for the negotiated MTU when the backend supports it."""
        backend = getattr(client, "_backend", None)
        acquire = getattr(backend, "_acquire_mtu", None)
        if acquire is not None:
            try:
                await acquire()
            except Exception:  # noqa: BLE001 - proxy backends may not expose MTU
                _LOGGER.debug("MTU acquire failed for %s", self.address)
        self.mtu_size = int(getattr(client, "mtu_size", 23) or 23)

    async def _async_ensure_services(self, client: BleakClientWithServiceCache) -> None:
        """Wait until GATT services and characteristics are populated."""
        for _ in range(6):
            services = list(client.services)
            if services and any(list(service.characteristics) for service in services):
                if resolve_arrow_characteristics(services) is not None:
                    return
            getter = getattr(client, "get_services", None)
            if getter is not None:
                try:
                    await getter()
                except Exception:  # noqa: BLE001 - discovery APIs differ by backend
                    _LOGGER.debug("Service discovery retry failed for %s", self.address)
            await asyncio.sleep(0.4)
        services = list(client.services)
        if not services:
            raise ArrowConnectionError("GATT services were empty after connect")
        if resolve_arrow_characteristics(services) is None:
            raise ArrowConnectionError(
                f"ARROW GATT service was not found: {describe_gatt(services)}"
            )

    def _resolve_characteristics(self, client: BleakClientWithServiceCache) -> None:
        services = list(client.services)
        resolved = resolve_arrow_characteristics(services)
        if resolved is None:
            raise ArrowConnectionError(
                f"ARROW GATT service was not found: {describe_gatt(services)}"
            )
        write, notifies, used_fallback = resolved
        self._write_uuid = str(write.uuid)
        self._notify_uuids = [str(char.uuid) for char in notifies]
        self._write_with_response = "write" in write.properties
        if used_fallback:
            _LOGGER.warning(
                "Using fallback GATT characteristics for %s: write=%s notify=%s; map=%s",
                self.address,
                self._write_uuid,
                self._notify_uuids,
                describe_gatt(services),
            )

    async def _async_start_notify(self, client: BleakClientWithServiceCache) -> None:
        started = 0
        last_error: Exception | None = None
        for uuid in self._notify_uuids:
            try:
                await client.start_notify(uuid, self._handle_notify)
                started += 1
            except (BleakError, EOFError, ValueError) as err:
                last_error = err
                _LOGGER.debug("Notify subscribe failed for %s %s: %s", self.address, uuid, err)
        if started == 0:
            raise ArrowConnectionError(f"notify failed: {last_error}")

    async def async_disconnect(self) -> None:
        """Tear the link down."""
        self._closing = True
        client, self._client = self._client, None
        if client is None:
            self._closing = False
            return
        try:
            if client.is_connected:
                for uuid in self._notify_uuids:
                    try:
                        await client.stop_notify(uuid)
                    except (BleakError, EOFError, ValueError):
                        pass
                await client.disconnect()
        except (TimeoutError, BleakError, EOFError):
            _LOGGER.debug("Ignoring error while disconnecting %s", self.address)
        finally:
            self._closing = False

    def set_write_options(self, *, with_response: bool | None = None, chunked: bool | None = None) -> None:
        """Override the next write mode used by handshake retries."""
        if with_response is not None:
            self._write_with_response = with_response
        if chunked is not None:
            self._chunk_writes = chunked

    async def async_write(self, frame: bytes) -> None:
        """Write one framed packet."""
        if not self.connected:
            await self.async_connect()
        client = self._client
        if client is None:
            raise ArrowConnectionError("not connected")
        chunks = self._write_chunks(frame)
        async with self._write_lock:
            last_error: Exception | None = None
            modes = [self._write_with_response, not self._write_with_response]
            for attempt in range(MAX_WRITE_ATTEMPTS):
                for response in modes:
                    try:
                        for chunk in chunks:
                            await asyncio.wait_for(
                                client.write_gatt_char(
                                    self._write_uuid, chunk, response=response
                                ),
                                WRITE_TIMEOUT,
                            )
                            if len(chunks) > 1:
                                await asyncio.sleep(0.04)
                        self._write_with_response = response
                        self.last_write_mode = (
                            f"{'chunked-' if len(chunks) > 1 else ''}"
                            f"{'response' if response else 'no-response'}"
                        )
                        _LOGGER.debug(
                            "TX %s (%s): %s",
                            self.address,
                            self.last_write_mode,
                            frame.hex(" "),
                        )
                        return
                    except (TimeoutError, BleakError, EOFError) as err:
                        last_error = err
                        _LOGGER.debug(
                            "Write attempt %s/%s response=%s failed: %s",
                            attempt + 1,
                            MAX_WRITE_ATTEMPTS,
                            response,
                            err,
                        )
                await asyncio.sleep(0.3 * (attempt + 1))
            raise ArrowConnectionError(f"write failed: {last_error}")

    def _write_chunks(self, frame: bytes) -> list[bytes]:
        if not self._chunk_writes:
            return [frame]
        size = DEFAULT_WRITE_CHUNK
        if self.mtu_size > 23:
            size = max(DEFAULT_WRITE_CHUNK, self.mtu_size - 3)
        return [frame[index : index + size] for index in range(0, len(frame), size)]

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
