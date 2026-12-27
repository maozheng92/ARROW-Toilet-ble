"""ARROW toilet BLE protocol recovered from the 箭牌智联 mini-program.

The transport is a framed AES-CBC session on top of GATT notifications.
This module is independent of Home Assistant so the codec can be unit tested.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7

from .const import PAIRING_SALT

FRAME_HEAD = 0xAA
INNER_TX_HEAD = 0x3A
INNER_RX_HEAD = 0x3B
SUBCONTRACT_START = 0x01
SUBCONTRACT_END = 0x00

CMD_PAIR = 0x00
CMD_SESSION = 0x04
CMD_CONTROL = 0x05
DEVICE_BUSY = 8

INNER_QUERY_TYPE = 0x03
INNER_QUERY_CMD = 0x01
INNER_SET_TYPE = 0x02


def crc16_ccitt_false(data: bytes) -> int:
    """CRC-16/CCITT-FALSE used by the mini-program."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def twos_complement_checksum(data: bytes) -> int:
    """Inner 0x3A/0x3B frame checksum: two's complement of the byte sum."""
    return ((~sum(data) + 1) & 0xFF)


def pairing_key_material(local_name: str | None, product_code: str | None = None) -> str:
    """Return the UTF-8 AES key/IV used for the first handshake packet."""
    if local_name:
        seed = f"{local_name}{PAIRING_SALT}"
    elif product_code:
        seed = f"ARROW_{product_code}{PAIRING_SALT}"
    else:
        raise ValueError("local_name or product_code is required for pairing")
    return hashlib.md5(seed.encode("utf-8")).hexdigest()[:16]


def _aes_key_bytes(key: str | bytes) -> bytes:
    if isinstance(key, bytes):
        return key
    if len(key) > 16:
        return bytes.fromhex(key)
    return key.encode("utf-8")


def aes_encrypt(plaintext: bytes, key: str | bytes, iv: str | bytes) -> bytes:
    """AES-CBC with PKCS7 padding."""
    padder = PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()
    encryptor = Cipher(algorithms.AES(_aes_key_bytes(key)), modes.CBC(_aes_key_bytes(iv))).encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def aes_decrypt(ciphertext: bytes, key: str | bytes, iv: str | bytes) -> bytes:
    """AES-CBC with PKCS7 unpadding."""
    decryptor = Cipher(algorithms.AES(_aes_key_bytes(key)), modes.CBC(_aes_key_bytes(iv))).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def xor_hex_bytes(left: bytes, right: bytes) -> bytes:
    """Byte-wise XOR matching the mini-program handshake."""
    length = max(len(left), len(right))
    left = left.rjust(length, b"\x00")
    right = right.rjust(length, b"\x00")
    return bytes(a ^ b for a, b in zip(left, right, strict=True))


def build_inner_query() -> bytes:
    """Build the 0x3A status query frame."""
    body = bytes([0x04, INNER_QUERY_TYPE, INNER_QUERY_CMD])
    return bytes([INNER_TX_HEAD, *body, twos_complement_checksum(body)])


def build_inner_set(pairs: list[tuple[int, int]]) -> bytes:
    """Build a 0x3A set frame from (hexType, order) pairs."""
    payload = bytearray()
    for hex_type, order in pairs:
        payload.extend((hex_type & 0xFF, order & 0xFF))
    length = 6 + 2 * (len(pairs) - 1)
    body = bytes([length, INNER_SET_TYPE, len(pairs), *payload])
    return bytes([INNER_TX_HEAD, *body, twos_complement_checksum(body)])


def wrap_ble_frame(cmd: int, plaintext: bytes, key: str | bytes, iv: str | bytes) -> bytes:
    """Encrypt plaintext and wrap it in the BLE subcontract frame."""
    ciphertext = aes_encrypt(plaintext, key, iv)
    crc = crc16_ccitt_false(plaintext)
    packet = bytes([FRAME_HEAD, cmd, *ciphertext, crc & 0xFF, (crc >> 8) & 0xFF])
    return bytes([SUBCONTRACT_START, len(packet), SUBCONTRACT_END, *packet])


@dataclass
class BleFrame:
    """Parsed BLE notification."""

    cmd: int
    error: int
    ciphertext: bytes
    crc_bytes: bytes
    raw: bytes


def parse_ble_frame(data: bytes) -> BleFrame | None:
    """Parse one complete device notification.

    Phone writes are ``AA cmd ciphertext crc``. Device notifications insert an
    extra error byte: ``AA cmd error ciphertext crc``. Some stacks omit the
    3-byte subcontract header, so both layouts are accepted.
    """
    frames = list(iter_ble_frames(data))
    return frames[0] if frames else None


def iter_ble_frames(data: bytes) -> list[BleFrame]:
    """Return every plausible interpretation of one notification buffer."""
    if len(data) < 6:
        return []
    views: list[tuple[bytes, bytes]] = []
    if data[0] == SUBCONTRACT_START and len(data) >= 3:
        size = headered_frame_size(data)
        if size is None:
            return []
        views.append((data[3:size], data[:size]))
    if data[0] == FRAME_HEAD:
        views.append((data, data))
    elif FRAME_HEAD in data[:4]:
        start = data.index(FRAME_HEAD)
        views.append((data[start:], data))

    frames: list[BleFrame] = []
    seen: set[tuple[int, int, bytes]] = set()
    for data_view, raw in views:
        if len(data_view) < 6 or data_view[0] != FRAME_HEAD:
            continue
        candidates = (
            (data_view[1], data_view[2], data_view[3:-2], data_view[-2:]),
            (data_view[1], 0, data_view[2:-2], data_view[-2:]),
        )
        for cmd, error, ciphertext, crc_bytes in candidates:
            if len(ciphertext) < 16 or len(ciphertext) % 16:
                continue
            key = (cmd, error, ciphertext)
            if key in seen:
                continue
            seen.add(key)
            frames.append(
                BleFrame(
                    cmd=cmd,
                    error=error,
                    ciphertext=ciphertext,
                    crc_bytes=crc_bytes,
                    raw=raw,
                )
            )
    return frames


def wrap_device_frame(
    cmd: int,
    plaintext: bytes,
    key: str | bytes,
    iv: str | bytes,
    error: int = 0,
) -> bytes:
    """Build a device-style notification for tests and simulators."""
    ciphertext = aes_encrypt(plaintext, key, iv)
    crc = crc16_ccitt_false(plaintext)
    packet = bytes([FRAME_HEAD, cmd, error, *ciphertext, crc & 0xFF, (crc >> 8) & 0xFF])
    return bytes([SUBCONTRACT_START, len(packet), SUBCONTRACT_END, *packet])


MAX_PACKET_LENGTH = 512


def take_complete_packet(buffer: bytearray) -> bytes | None:
    """Pop one complete notification packet from a reassembly buffer."""
    while buffer and buffer[0] not in (SUBCONTRACT_START, FRAME_HEAD):
        del buffer[0]
    if not buffer:
        return None
    if buffer[0] == SUBCONTRACT_START:
        if len(buffer) < 3:
            return None
        declared = buffer[1]
        if declared < 6 or declared > MAX_PACKET_LENGTH:
            del buffer[0]
            return take_complete_packet(buffer)
        size = headered_frame_size(buffer)
        if size is not None and size > MAX_PACKET_LENGTH:
            size = None
        if size is None:
            # Some toilets put the whole notification length in byte 1.
            # Others put only the AA payload length, so wait for either size.
            needed = declared if len(buffer) < declared else declared + 3
            if needed > MAX_PACKET_LENGTH:
                del buffer[0]
                return take_complete_packet(buffer)
            if len(buffer) < needed:
                return None
            del buffer[0]
            return take_complete_packet(buffer)
        packet = bytes(buffer[:size])
        del buffer[:size]
        return packet

    size = _headerless_frame_size(buffer)
    if size is None:
        if len(buffer) > MAX_PACKET_LENGTH:
            del buffer[0]
            return take_complete_packet(buffer)
        return None
    packet = bytes(buffer[:size])
    del buffer[:size]
    return packet


def headered_frame_size(data: bytes | bytearray) -> int | None:
    """Return the complete size of a subcontracted notification.

    The mini-program writes the AA payload length in byte 1. AKB1132-P replies
    with the full notification length, including the 3-byte header.
    """
    if len(data) < 6 or data[0] != SUBCONTRACT_START:
        return None
    declared = data[1]
    if declared < 6:
        return None
    candidates = []
    if len(data) >= declared + 3:
        candidates.append(declared + 3)
    if len(data) >= declared:
        candidates.append(declared)
    for size in candidates:
        if size > len(data) or size > MAX_PACKET_LENGTH or data[3] != FRAME_HEAD:
            continue
        if _valid_inner_frame(bytes(data[3:size])):
            return size
    return None


def _valid_inner_frame(inner: bytes) -> bool:
    if len(inner) < 6 or inner[0] != FRAME_HEAD:
        return False
    rx_payload = len(inner) - 5
    tx_payload = len(inner) - 4
    return (rx_payload >= 16 and rx_payload % 16 == 0) or (
        tx_payload >= 16 and tx_payload % 16 == 0
    )


def _headerless_frame_size(buffer: bytearray) -> int | None:
    """Return the size of a complete AA frame that has no subcontract header."""
    if len(buffer) < 8 or buffer[0] != FRAME_HEAD:
        return None
    candidates = []
    for size in range(21, min(len(buffer), MAX_PACKET_LENGTH) + 1):
        payload = size - 5  # AA cmd error crc_lo crc_hi, RX layout
        if payload >= 16 and payload % 16 == 0:
            candidates.append(size)
    for size in candidates:
        if size == len(buffer):
            return size
        if size < len(buffer) and buffer[size] in (SUBCONTRACT_START, FRAME_HEAD):
            return size
    return None


def crc_matches(plaintext: bytes, crc_bytes: bytes) -> bool:
    """Compare device CRC (little-endian) with CRC of decrypted plaintext."""
    if len(crc_bytes) != 2:
        return False
    expected = crc16_ccitt_false(plaintext)
    received = crc_bytes[0] | (crc_bytes[1] << 8)
    return expected == received


def _bit(value: int, mask: int) -> bool:
    return bool(value & mask)


@dataclass
class ToiletState:
    """Decoded toilet status."""

    raw: bytes = b""
    water_temp: int | None = None
    seat_temp: int | None = None
    water_pressure: int | None = None
    nozzle_position: int | None = None
    wind_temp: int | None = None
    wind_speed: int | None = None
    hip_wash: bool = False
    woman_wash: bool = False
    one_key_hip: bool = False
    one_key_woman: bool = False
    woman_spa: bool = False
    hip_massage: bool = False
    hip_help: bool = False
    move_clean: bool = False
    cool_hot_clean: bool = False
    pulse_clean: bool = False
    massage_class: int | None = None
    swing_width: int | None = None
    hip_wash_time: int | None = None
    woman_wash_time: int | None = None
    drying: bool = False
    big_flush: bool = False
    small_flush: bool = False
    cover_open: bool = False
    seat_open: bool = False
    night_light: bool = False
    atmosphere_light: bool = False
    foam: bool = False
    auto_foam: bool = False
    foam_mode: int | None = None
    foam_concentration: int | None = None
    seated: bool = False
    auto_clean: bool = False
    nozzle_clean: bool = False
    sterilized_water: bool = False
    water_smart_temp: bool = False
    seat_smart_temp: bool = False
    save_power: bool = False
    error_code: int | None = None
    has_error: bool = False
    mcu_version: str | None = None
    foam_level: int | None = None
    model: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """Return a serialisable snapshot."""
        return {
            "water_temp": self.water_temp,
            "seat_temp": self.seat_temp,
            "water_pressure": self.water_pressure,
            "nozzle_position": self.nozzle_position,
            "wind_temp": self.wind_temp,
            "wind_speed": self.wind_speed,
            "hip_wash": self.hip_wash,
            "woman_wash": self.woman_wash,
            "one_key_hip": self.one_key_hip,
            "one_key_woman": self.one_key_woman,
            "woman_spa": self.woman_spa,
            "hip_massage": self.hip_massage,
            "hip_help": self.hip_help,
            "move_clean": self.move_clean,
            "cool_hot_clean": self.cool_hot_clean,
            "pulse_clean": self.pulse_clean,
            "pulse_active": self.pulse_clean or bool(self.massage_class),
            "massage_class": self.massage_class,
            "swing_width": self.swing_width,
            "hip_wash_time": self.hip_wash_time,
            "woman_wash_time": self.woman_wash_time,
            "drying": self.drying,
            "big_flush": self.big_flush,
            "small_flush": self.small_flush,
            "cover_open": self.cover_open,
            "seat_open": self.seat_open,
            "night_light": self.night_light,
            "atmosphere_light": self.atmosphere_light,
            "foam": self.foam,
            "auto_foam": self.auto_foam,
            "foam_mode": self.foam_mode,
            "foam_concentration": self.foam_concentration,
            "seated": self.seated,
            "auto_clean": self.auto_clean,
            "nozzle_clean": self.nozzle_clean,
            "sterilized_water": self.sterilized_water,
            "water_smart_temp": self.water_smart_temp,
            "seat_smart_temp": self.seat_smart_temp,
            "save_power": self.save_power,
            "error_code": self.error_code,
            "has_error": self.has_error,
            "mcu_version": self.mcu_version,
            "foam_level": self.foam_level,
            "model": self.model,
        }


def parse_status_payload(inner: bytes, previous: ToiletState | None = None) -> ToiletState | None:
    """Parse a decrypted 0x3B status frame."""
    if len(inner) < 6 or inner[0] != INNER_RX_HEAD:
        return None
    if twos_complement_checksum(inner[1:-1]) != inner[-1]:
        return None
    msg_type = inner[2]
    msg_cmd = inner[3]
    frame_ctrl = inner[4]
    if not ((msg_type in (3, 4)) and msg_cmd == 1 and frame_ctrl == 0):
        return None
    data = inner[5:-1]
    state = previous or ToiletState()
    state.raw = inner

    def get(index: int) -> int:
        return data[index] if index < len(data) else 0

    state.water_temp = get(0)
    state.seat_temp = get(1)
    state.water_pressure = get(2)
    state.nozzle_position = get(3)
    state.wind_temp = get(4)
    state.wind_speed = get(5)
    state.massage_class = get(6)
    flags10 = get(10)
    flags12 = get(12)
    flags14 = get(14)
    flags16 = get(16)
    flags18 = get(18)
    flags20 = get(20)
    flags25 = get(25)
    flags26 = get(26)
    flags29 = get(29)
    flags42 = get(42)
    state.hip_wash = _bit(flags10, 0x80)
    state.woman_wash = _bit(flags10, 0x40)
    state.one_key_hip = _bit(flags10, 0x10)
    state.one_key_woman = _bit(flags10, 0x08)
    state.small_flush = _bit(flags10, 0x02)
    state.woman_spa = _bit(flags10, 0x01)
    state.drying = _bit(flags12, 0x80)
    state.cool_hot_clean = _bit(flags12, 0x20)
    state.move_clean = _bit(flags12, 0x10)
    state.pulse_clean = _bit(flags12, 0x08)
    state.nozzle_clean = _bit(flags12, 0x04)
    state.big_flush = _bit(flags12, 0x02)
    state.cover_open = _bit(flags14, 0x80)
    state.seat_open = _bit(flags14, 0x40)
    state.night_light = _bit(flags14, 0x20)
    state.atmosphere_light = _bit(flags14, 0x10)
    state.foam = _bit(flags14, 0x04)
    state.sterilized_water = _bit(flags14, 0x02)
    state.water_smart_temp = _bit(flags29, 0x80)
    state.seat_smart_temp = _bit(flags29, 0x20)
    state.auto_foam = _bit(flags18, 0x20)
    state.seated = _bit(flags16, 0x08)
    state.save_power = _bit(flags20, 0x80)
    state.error_code = get(24)
    state.has_error = bool(state.error_code or flags25 or flags26)
    state.auto_clean = _bit(flags42, 0x80)
    if len(data) > 57:
        state.hip_help = _bit(get(57), 0x20)
    if len(data) > 59:
        state.hip_wash_time = get(59) * 10
    if len(data) > 60:
        state.woman_wash_time = get(60) * 10
    if len(data) > 65:
        state.swing_width = get(65)
    if len(data) > 78:
        state.hip_massage = _bit(get(78), 0x02)
    if len(data) > 32:
        state.foam_mode = get(32)
    if len(data) > 33:
        state.foam_concentration = get(33)
    if len(data) > 34:
        state.foam_level = get(34)
    if len(data) > 77:
        state.mcu_version = f"{get(75)}.{get(76)}.{get(77)}"
    return state


class ArrowSession:
    """Stateful encoder/decoder for one BLE connection."""

    def __init__(self, local_name: str | None, product_code: str | None = None) -> None:
        self.local_name = local_name
        self.product_code = product_code
        self.seq = 0
        self.pair_key = pairing_key_material(local_name, product_code)
        self.session_key: str | None = None
        self.session_iv: str | None = None
        self.r1 = bytes(secrets.randbelow(10) for _ in range(32))
        self.model: str | None = None
        self.state = ToiletState()

    def _next_seq(self) -> int:
        current = self.seq
        self.seq = 0 if self.seq == 255 else self.seq + 1
        return current

    def reset(self) -> None:
        """Reset sequence and session keys for a new connection."""
        self.seq = 0
        self.session_key = None
        self.session_iv = None
        self.r1 = bytes(secrets.randbelow(10) for _ in range(32))
        self.model = None

    def build_pair_frame(self) -> bytes:
        """Build the CMD 0x00 handshake packet."""
        seq = self._next_seq()
        plaintext = bytes([seq, *self.r1])
        return wrap_ble_frame(CMD_PAIR, plaintext, self.pair_key, self.pair_key)

    def build_session_frame(self) -> bytes:
        """Build the empty CMD 0x04 session confirmation."""
        if not self.session_key or not self.session_iv:
            raise RuntimeError("session keys are not ready")
        seq = self._next_seq()
        return wrap_ble_frame(CMD_SESSION, bytes([seq]), self.session_key, self.session_iv)

    def build_control_frame(self, inner: bytes) -> bytes:
        """Encrypt an inner 0x3A command."""
        if not self.session_key or not self.session_iv:
            raise RuntimeError("session keys are not ready")
        seq = self._next_seq()
        plaintext = bytes([seq, *inner])
        return wrap_ble_frame(CMD_CONTROL, plaintext, self.session_key, self.session_iv)

    def set_local_name(self, local_name: str | None, product_code: str | None = None) -> None:
        """Update the pairing identity used by the next handshake."""
        self.local_name = local_name
        if product_code is not None:
            self.product_code = product_code
        self.pair_key = pairing_key_material(self.local_name, self.product_code)

    def handle_notification(self, data: bytes) -> dict[str, Any]:
        """Decrypt and interpret one notification."""
        frames = iter_ble_frames(data)
        if not frames:
            parsed = parse_ble_frame(data)
            if parsed is None:
                return {"ok": False, "reason": "incomplete"}
            frames = [parsed]
        last_error: dict[str, Any] = {"ok": False, "reason": "unparsed"}
        for frame in frames:
            result = self._handle_frame(frame)
            if result.get("ok"):
                return result
            last_error = result
        return last_error

    def _handle_frame(self, frame: BleFrame) -> dict[str, Any]:
        # The mini-program only aborts on error 8 (device already connected).
        # Other status bytes are logged and the payload is still decrypted.
        if frame.error == DEVICE_BUSY:
            return {"ok": False, "reason": "device_busy", "error": frame.error, "cmd": frame.cmd}

        try:
            if frame.cmd == CMD_PAIR:
                plaintext = aes_decrypt(frame.ciphertext, self.pair_key, self.pair_key)
                if not crc_matches(plaintext, frame.crc_bytes):
                    reason = "device_error" if frame.error else "crc"
                    return {
                        "ok": False,
                        "reason": reason,
                        "error": frame.error,
                        "cmd": frame.cmd,
                    }
                r2 = plaintext[1:]
                mixed = xor_hex_bytes(self.r1, r2)
                self.session_iv = mixed[:16].hex().upper()
                self.session_key = mixed[16:].hex().upper()
                return {"ok": True, "cmd": frame.cmd, "event": "paired"}

            if not self.session_key or not self.session_iv:
                return {"ok": False, "reason": "no_session", "cmd": frame.cmd}

            plaintext = aes_decrypt(frame.ciphertext, self.session_key, self.session_iv)
        except Exception as err:  # noqa: BLE001 - bad keys or truncated frames
            reason = "device_error" if frame.error else "decrypt"
            return {
                "ok": False,
                "reason": reason,
                "error": frame.error or str(err),
                "cmd": frame.cmd,
            }

        if not crc_matches(plaintext, frame.crc_bytes):
            reason = "device_error" if frame.error else "crc"
            return {"ok": False, "reason": reason, "error": frame.error, "cmd": frame.cmd}

        if frame.cmd == CMD_SESSION:
            model_bytes = plaintext[2:] if len(plaintext) > 2 else b""
            model = "".join(chr(b) for b in model_bytes if 32 <= b < 127).strip()
            self.model = model or self.model
            self.state.model = self.model
            return {"ok": True, "cmd": frame.cmd, "event": "session", "model": self.model}

        if frame.cmd == CMD_CONTROL:
            inner = plaintext[1:]
            parsed = parse_status_payload(inner, self.state)
            if parsed is not None:
                parsed.model = self.model
                self.state = parsed
                return {"ok": True, "cmd": frame.cmd, "event": "status", "state": parsed}
            return {"ok": True, "cmd": frame.cmd, "event": "control", "inner": inner}

        return {"ok": True, "cmd": frame.cmd, "event": "other", "plaintext": plaintext}
