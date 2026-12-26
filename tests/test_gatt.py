"""Unit tests for ARROW GATT discovery helpers."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "arrow_toilet"
PACKAGE = "arrow_toilet_gatt_test"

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
gatt = _load("gatt")


def _char(uuid: str, *properties: str) -> SimpleNamespace:
    return SimpleNamespace(uuid=uuid, properties=list(properties))


def _service(uuid: str, *chars: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(uuid=uuid, characteristics=list(chars))


def test_normalize_short_and_compact_uuids() -> None:
    assert gatt.normalize_uuid("FFC3") == "0000ffc3-0000-1000-8000-00805f9b34fb"
    assert gatt.normalize_uuid("0000FFC7") == "0000ffc7-0000-1000-8000-00805f9b34fb"
    assert (
        gatt.normalize_uuid("0000ffc800001000800000805f9b34fb")
        == "0000ffc8-0000-1000-8000-00805f9b34fb"
    )
    assert gatt.uuid_matches("FFC8", gatt.NOTIFY_UUID)


def test_resolve_primary_profile_from_short_uuids() -> None:
    services = [
        _service(
            "FFC3",
            _char("FFC7", "write"),
            _char("FFC8", "notify"),
        )
    ]
    resolved = gatt.resolve_arrow_characteristics(services)
    assert resolved is not None
    write, notifies, fallback = resolved
    assert write.uuid == "FFC7"
    assert notifies[0].uuid == "FFC8"
    assert fallback is False


def test_resolve_alternate_profile() -> None:
    services = [
        _service(
            "15F1E600-A277-43FC-A484-DD39EF8A9100",
            _char("15F1E602-A277-43FC-A484-DD39EF8A9100", "write-without-response"),
            _char("15F1E601-A277-43FC-A484-DD39EF8A9100", "notify"),
        )
    ]
    resolved = gatt.resolve_arrow_characteristics(services)
    assert resolved is not None
    write, notifies, fallback = resolved
    assert "15F1E602" in write.uuid.upper()
    assert "15F1E601" in notifies[0].uuid.upper()
    assert fallback is False


def test_missing_profile_returns_none() -> None:
    services = [_service("1800", _char("2A00", "read"))]
    assert gatt.resolve_arrow_characteristics(services) is None
    assert gatt.describe_gatt(services) != "<none>"
