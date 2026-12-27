"""Tests for model-specific entity availability."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "arrow_toilet"
PACKAGE = "arrow_toilet_capabilities_test"

package = types.ModuleType(PACKAGE)
package.__path__ = [str(PKG_DIR)]
sys.modules[PACKAGE] = package

spec = importlib.util.spec_from_file_location(
    f"{PACKAGE}.capabilities", PKG_DIR / "capabilities.py"
)
assert spec is not None and spec.loader is not None
capabilities = importlib.util.module_from_spec(spec)
sys.modules[f"{PACKAGE}.capabilities"] = capabilities
spec.loader.exec_module(capabilities)


def test_akb1132_hides_modes_missing_from_the_old_mini_program() -> None:
    hidden = capabilities.unsupported_entity_keys("ARROW_AKB1132-P")
    assert hidden == {
        "woman_spa",
        "hip_massage",
        "hip_help",
        "pulse_clean",
        "pulse_frequency",
        "hip_wash_time",
        "woman_wash_time",
        "swing_width",
    }


def test_akb1132_module_codes_use_the_same_product() -> None:
    assert capabilities.product_code("ARROW_AKB1132-PL") == "AKB1132-P"
    assert capabilities.product_code("ARROW_AKB1132-PM") == "AKB1132-P"
    assert capabilities.unsupported_entity_keys("ARROW_AKB1132-PL") == (
        capabilities.AKB1132_UNSUPPORTED_KEYS
    )


def test_other_models_keep_the_full_control_set() -> None:
    assert capabilities.product_code("ARROW_AD817Q-1") == "AD817Q-1"
    assert capabilities.unsupported_entity_keys("ARROW_AD817Q-1") == frozenset()
    assert capabilities.unsupported_entity_keys(None) == frozenset()
