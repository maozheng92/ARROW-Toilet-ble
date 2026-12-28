"""Tests for the default BLE connection policy."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

CONST_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "arrow_toilet" / "const.py"

spec = importlib.util.spec_from_file_location("arrow_toilet_const_test", CONST_PATH)
assert spec is not None and spec.loader is not None
const = importlib.util.module_from_spec(spec)
sys.modules["arrow_toilet_const_test"] = const
spec.loader.exec_module(const)


def test_default_keeps_the_ble_connection() -> None:
    assert const.DEFAULT_IDLE_DISCONNECT == 0
    assert const.KEEPALIVE_INTERVAL == 30
