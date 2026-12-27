"""Unit tests for the ARROW BLE protocol codec."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "arrow_toilet"
PACKAGE = "arrow_toilet_protocol_test"

package = types.ModuleType(PACKAGE)
package.__path__ = [str(PKG_DIR)]
sys.modules[PACKAGE] = package


def _load(module_name: str):
    spec = importlib.util.spec_from_file_location(
        f"{PACKAGE}.{module_name}", PKG_DIR / f"{module_name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"{PACKAGE}.{module_name}"] = module
    spec.loader.exec_module(module)
    return module


_load("const")
protocol = _load("protocol")

CMD_CONTROL = protocol.CMD_CONTROL
CMD_PAIR = protocol.CMD_PAIR
ArrowSession = protocol.ArrowSession
aes_decrypt = protocol.aes_decrypt
aes_encrypt = protocol.aes_encrypt
build_inner_query = protocol.build_inner_query
build_inner_set = protocol.build_inner_set
crc16_ccitt_false = protocol.crc16_ccitt_false
crc_matches = protocol.crc_matches
pairing_key_material = protocol.pairing_key_material
headered_frame_size = protocol.headered_frame_size
parse_ble_frame = protocol.parse_ble_frame
parse_status_payload = protocol.parse_status_payload
take_complete_packet = protocol.take_complete_packet
twos_complement_checksum = protocol.twos_complement_checksum
wrap_ble_frame = protocol.wrap_ble_frame
wrap_device_frame = protocol.wrap_device_frame
xor_hex_bytes = protocol.xor_hex_bytes


def test_crc16_known_vector() -> None:
    assert crc16_ccitt_false(b"123456789") == 0x29B1


def test_inner_query_checksum() -> None:
    frame = build_inner_query()
    assert frame[0] == 0x3A
    assert twos_complement_checksum(frame[1:-1]) == frame[-1]


def test_inner_set_flush() -> None:
    frame = build_inner_set([(24, 1)])
    assert frame[0] == 0x3A
    assert frame[2] == 0x02
    assert frame[3] == 1
    assert frame[4] == 24
    assert frame[5] == 1
    assert twos_complement_checksum(frame[1:-1]) == frame[-1]


def test_inner_set_foam_shield() -> None:
    start = build_inner_set([(31, 1)])
    stop = build_inner_set([(31, 0)])
    assert start[4:6] == bytes([31, 1])
    assert stop[4:6] == bytes([31, 0])
    assert twos_complement_checksum(start[1:-1]) == start[-1]
    concentration = build_inner_set([(90, 2)])
    assert concentration[4:6] == bytes([90, 2])
    mode = build_inner_set([(89, 3)])
    assert mode[4:6] == bytes([89, 3])
    auto = build_inner_set([(66, 1)])
    assert auto[4:6] == bytes([66, 1])
    seat_smart = build_inner_set([(91, 1)])
    water_smart = build_inner_set([(108, 0)])
    assert seat_smart[4:6] == bytes([91, 1])
    assert water_smart[4:6] == bytes([108, 0])
    hip_time = build_inner_set([(7, 9)])
    woman_time = build_inner_set([(8, 12)])
    swing = build_inner_set([(9, 4)])
    cool_hot = build_inner_set([(20, 1)])
    move = build_inner_set([(21, 0)])
    pulse = build_inner_set([(27, 1)])
    frequency = build_inner_set([(22, 2)])
    one_key = build_inner_set([(6, 4)])
    assert hip_time[4:6] == bytes([7, 9])
    assert woman_time[4:6] == bytes([8, 12])
    assert swing[4:6] == bytes([9, 4])
    assert cool_hot[4:6] == bytes([20, 1])
    assert move[4:6] == bytes([21, 0])
    assert pulse[4:6] == bytes([27, 1])
    assert frequency[4:6] == bytes([22, 2])
    assert one_key[4:6] == bytes([6, 4])


def test_pairing_key_uses_local_name() -> None:
    key = pairing_key_material("ARROW_AD817Q-1")
    assert len(key) == 16
    assert key == pairing_key_material("ARROW_AD817Q-1")
    assert key != pairing_key_material("ARROW_OTHER")


def test_aes_roundtrip_utf8_and_hex_keys() -> None:
    plain = bytes([0, 1, 2, 3, 4])
    utf_key = "0123456789abcdef"
    assert aes_decrypt(aes_encrypt(plain, utf_key, utf_key), utf_key, utf_key) == plain
    hex_key = "00112233445566778899AABBCCDDEEFF"
    hex_iv = "FFEEDDCCBBAA99887766554433221100"
    assert aes_decrypt(aes_encrypt(plain, hex_key, hex_iv), hex_key, hex_iv) == plain


def test_wrap_and_parse_frame() -> None:
    key = pairing_key_material("ARROW_TEST")
    plain = bytes([0, *range(10)])
    packet = wrap_device_frame(CMD_PAIR, plain, key, key)
    parsed = parse_ble_frame(packet)
    assert parsed is not None
    assert parsed.cmd == CMD_PAIR
    decrypted = aes_decrypt(parsed.ciphertext, key, key)
    assert decrypted == plain
    assert crc_matches(decrypted, parsed.crc_bytes)
    tx = wrap_ble_frame(CMD_PAIR, plain, key, key)
    assert tx[3] == 0xAA
    assert tx[4] == CMD_PAIR


def test_handshake_derives_session_keys() -> None:
    client = ArrowSession("ARROW_AD817Q-1")
    device = ArrowSession("ARROW_AD817Q-1")
    pair = client.build_pair_frame()
    plain = aes_decrypt(pair[5:-2], client.pair_key, client.pair_key)
    r1 = plain[1:]
    r2 = bytes((value + 3) % 10 for value in r1)
    response_plain = bytes([0, *r2])
    response = wrap_device_frame(CMD_PAIR, response_plain, client.pair_key, client.pair_key)
    result = client.handle_notification(response)
    assert result["ok"] is True
    mixed = xor_hex_bytes(r1, r2)
    assert client.session_iv == mixed[:16].hex().upper()
    assert client.session_key == mixed[16:].hex().upper()

    noted = ArrowSession("ARROW_AD817Q-1")
    noted.r1 = r1
    noted_response = wrap_device_frame(
        CMD_PAIR, response_plain, noted.pair_key, noted.pair_key, error=2
    )
    noted_result = noted.handle_notification(noted_response)
    assert noted_result["ok"] is True
    busy = wrap_device_frame(
        CMD_PAIR, response_plain, noted.pair_key, noted.pair_key, error=8
    )
    busy_result = ArrowSession("ARROW_AD817Q-1").handle_notification(busy)
    assert busy_result["ok"] is False
    assert busy_result["reason"] == "device_busy"
    # Device-side object is unused except to keep the helper imported symmetrically.
    assert device.pair_key == client.pair_key


def test_status_payload_flags() -> None:
    data = bytearray(80)
    data[0] = 2  # water temp
    data[1] = 3  # seat temp
    data[4] = 1  # wind temp
    data[6] = 2  # pulse frequency
    data[10] = 0x80 | 0x10 | 0x01  # hip wash + one-key hip + spa
    data[12] = 0x02 | 0x20 | 0x10 | 0x08  # big flush + cool/hot + move + pulse
    data[14] = 0x80 | 0x20 | 0x04  # cover + night light + foam
    data[16] = 0x08  # seated
    data[18] = 0x20  # auto foam
    data[29] = 0x80 | 0x20  # water and seat smart temperature
    data[32] = 3  # foam on seat and male urination
    data[33] = 2  # medium concentration
    data[34] = 4  # foam level
    data[57] = 0x20  # assist wash
    data[59] = 9  # rear wash 90 seconds
    data[60] = 12  # front wash 120 seconds
    data[65] = 4  # swing width
    data[78] = 0x02  # massage rear wash
    body = bytes([0x20, 0x03, 0x01, 0x00, *data])
    frame = bytes([0x3B, *body, twos_complement_checksum(body)])
    state = parse_status_payload(frame)
    assert state is not None
    assert state.water_temp == 2
    assert state.seat_temp == 3
    assert state.wind_temp == 1
    assert state.hip_wash is True
    assert state.one_key_hip is True
    assert state.woman_spa is True
    assert state.hip_help is True
    assert state.hip_massage is True
    assert state.move_clean is True
    assert state.cool_hot_clean is True
    assert state.pulse_clean is True
    assert state.massage_class == 2
    assert state.hip_wash_time == 90
    assert state.woman_wash_time == 120
    assert state.swing_width == 4
    assert state.big_flush is True
    assert state.cover_open is True
    assert state.night_light is True
    assert state.seated is True
    assert state.foam is True
    assert state.auto_foam is True
    assert state.foam_mode == 3
    assert state.foam_concentration == 2
    assert state.foam_level == 4
    assert state.water_smart_temp is True
    assert state.seat_smart_temp is True


def test_control_roundtrip_after_session() -> None:
    session = ArrowSession("ARROW_AD817Q-1")
    session.session_key = "00112233445566778899AABBCCDDEEFF"
    session.session_iv = "FFEEDDCCBBAA99887766554433221100"
    packet = session.build_control_frame(build_inner_query())
    assert packet[3] == 0xAA
    assert packet[4] == CMD_CONTROL
    plain = aes_decrypt(packet[5:-2], session.session_key, session.session_iv)
    assert plain[1:] == build_inner_query()


def test_reassemble_fragmented_notification() -> None:
    key = pairing_key_material("ARROW_TEST")
    plain = bytes([0, *range(32)])
    packet = wrap_device_frame(CMD_PAIR, plain, key, key)
    buffer = bytearray()
    buffer.extend(packet[:20])
    assert take_complete_packet(buffer) is None
    buffer.extend(packet[20:40])
    assert take_complete_packet(buffer) is None
    buffer.extend(packet[40:])
    assembled = take_complete_packet(buffer)
    assert assembled == packet
    parsed = parse_ble_frame(assembled)
    assert parsed is not None
    assert aes_decrypt(parsed.ciphertext, key, key) == plain


def test_akb1132_pair_reply_uses_total_length() -> None:
    packet = bytes.fromhex(
        "01 38 00 aa 00 00 c2 8a 65 98 a3 1a c1 44 85 01 8f 29 b3 ab "
        "a3 a1 60 59 8d cf 9b ce d8 36 96 ec 9b 84 15 56 83 60 00 ad "
        "28 e3 37 78 f4 c4 88 f4 43 c2 a3 44 78 82 1c 83"
    )
    assert len(packet) == 56
    assert packet[1] == 0x38
    assert headered_frame_size(packet) == 56
    buffer = bytearray(packet[:20])
    assert take_complete_packet(buffer) is None
    buffer.extend(packet[20:])
    assembled = take_complete_packet(buffer)
    assert assembled == packet
    parsed = parse_ble_frame(assembled)
    assert parsed is not None
    assert parsed.cmd == CMD_PAIR
    assert parsed.error == 0
    key = pairing_key_material("ARROW_AKB1132-P")
    plain = aes_decrypt(parsed.ciphertext, key, key)
    assert len(plain) == 33
    assert crc_matches(plain, parsed.crc_bytes)


def test_handshake_accepts_updated_local_name() -> None:
    client = ArrowSession("ARROW_OLD")
    client.set_local_name("ARROW_AD817Q-1")
    pair = client.build_pair_frame()
    plain = aes_decrypt(pair[5:-2], client.pair_key, client.pair_key)
    r1 = plain[1:]
    r2 = bytes((value + 1) % 10 for value in r1)
    response = wrap_device_frame(
        CMD_PAIR, bytes([0, *r2]), client.pair_key, client.pair_key
    )
    result = client.handle_notification(response)
    assert result["ok"] is True
    mixed = xor_hex_bytes(r1, r2)
    assert client.session_key == mixed[16:].hex().upper()
