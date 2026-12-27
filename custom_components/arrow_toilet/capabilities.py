"""Model-specific controls taken from the 箭牌智联 mini-program."""

from __future__ import annotations

# AKB1132-P is not in the mini-program's new-product list, so it opens the
# older control page. That page has no SPA妇洗, 按摩臀洗 or 助便畅洗. Pulse wash,
# wash duration and swing width are also absent on this model.
AKB1132_UNSUPPORTED_KEYS = frozenset(
    {
        "woman_spa",
        "hip_massage",
        "hip_help",
        "pulse_clean",
        "pulse_frequency",
        "hip_wash_time",
        "woman_wash_time",
        "swing_width",
    }
)


def product_code(local_name: str | None) -> str | None:
    """Return the product code carried by an advertised name."""
    if not local_name:
        return None
    name = local_name.strip()
    if name.upper().startswith("ARROW_"):
        name = name[6:]
    # AKB1132-PL and AKB1132-PM are the same product as AKB1132-P.
    if name.upper().startswith("AKB1132"):
        return "AKB1132-P"
    return name or None


def unsupported_entity_keys(local_name: str | None) -> frozenset[str]:
    """Return entity keys this advertised model does not expose."""
    code = product_code(local_name)
    if code == "AKB1132-P":
        return AKB1132_UNSUPPORTED_KEYS
    return frozenset()
