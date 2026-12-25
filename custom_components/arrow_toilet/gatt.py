"""GATT UUID helpers for ARROW toilets.

This module stays independent of Home Assistant so discovery can be unit tested.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from .const import (
    ALT_NOTIFY_UUID,
    ALT_SERVICE_UUID,
    ALT_WRITE_UUID,
    NOTIFY_UUID,
    SERVICE_UUID,
    WRITE_UUID,
)

KNOWN_PROFILES = (
    (SERVICE_UUID, WRITE_UUID, NOTIFY_UUID),
    (ALT_SERVICE_UUID, ALT_WRITE_UUID, ALT_NOTIFY_UUID),
)

WRITE_PROPERTIES = {"write", "write-without-response"}
NOTIFY_PROPERTIES = {"notify", "indicate"}


def normalize_uuid(value: object) -> str:
    """Return a lowercase 128-bit UUID."""
    text = str(value).strip().lower().replace("{", "").replace("}", "")
    if text.startswith("0x"):
        text = text[2:]
    compact = text.replace("-", "")
    if len(compact) == 4:
        return f"0000{compact}-0000-1000-8000-00805f9b34fb"
    if len(compact) == 8:
        return f"{compact}-0000-1000-8000-00805f9b34fb"
    if len(compact) == 32:
        return (
            f"{compact[0:8]}-{compact[8:12]}-{compact[12:16]}-"
            f"{compact[16:20]}-{compact[20:32]}"
        )
    return text


def uuid_matches(value: object, expected: str) -> bool:
    """Compare UUIDs after expanding 16-bit and 32-bit forms."""
    return normalize_uuid(value) == normalize_uuid(expected)


def describe_gatt(services: Iterable) -> str:
    """Return a compact GATT map for logs."""
    parts: list[str] = []
    for service in services:
        chars = ",".join(
            f"{normalize_uuid(char.uuid)}[{'|'.join(char.properties)}]"
            for char in service.characteristics
        )
        parts.append(f"{normalize_uuid(service.uuid)}({chars})")
    return "; ".join(parts) or "<none>"


def resolve_arrow_characteristics(services: Sequence) -> tuple[object, list[object], bool] | None:
    """Pick the write characteristic and notify characteristics for an ARROW toilet.

    Returns ``(write_char, notify_chars, used_fallback)`` or ``None``.
    """
    service_list = list(services)
    for service_uuid, write_uuid, notify_uuid in KNOWN_PROFILES:
        matched_service = next(
            (item for item in service_list if uuid_matches(item.uuid, service_uuid)),
            None,
        )
        search_spaces = []
        if matched_service is not None:
            search_spaces.append(list(matched_service.characteristics))
        search_spaces.append(
            [char for item in service_list for char in item.characteristics]
        )
        for chars in search_spaces:
            write = next((char for char in chars if uuid_matches(char.uuid, write_uuid)), None)
            notify = next(
                (char for char in chars if uuid_matches(char.uuid, notify_uuid)),
                None,
            )
            if write is not None and notify is not None:
                return write, [notify], False

    for service in service_list:
        service_uuid = normalize_uuid(service.uuid)
        if not (
            uuid_matches(service_uuid, SERVICE_UUID)
            or uuid_matches(service_uuid, ALT_SERVICE_UUID)
            or service_uuid.endswith("ffc3-0000-1000-8000-00805f9b34fb")
            or "15f1e600" in service_uuid
        ):
            continue
        chars = list(service.characteristics)
        writers = [char for char in chars if WRITE_PROPERTIES.intersection(char.properties)]
        notifies = [char for char in chars if NOTIFY_PROPERTIES.intersection(char.properties)]
        if writers and notifies:
            preferred = next(
                (char for char in writers if "write" in char.properties),
                writers[0],
            )
            return preferred, notifies, True
    return None
