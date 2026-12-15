"""Pure helpers for 2D item-icon variants (no Ursina imports).

Families that are shared by many items (armor class/slot, staves, necklaces, charms) get
`ICON_VARIANT_COUNT` visual variants. A variant is encoded in the icon key as `<base>@<n>`
(`n` in 0..19; 0 / no suffix = the original legacy art). Items pick a stable variant from a
hash of their item id so the same item always looks the same.
"""
from __future__ import annotations

import zlib

ICON_VARIANT_COUNT: int = 20
_SEP = "@"
_UNIQUE_STAFF_KEYS = frozenset({"simple_wooden_staff"})


def split_icon_variant(icon_key: str) -> tuple[str, int]:
    """`"armor_caster_head@7"` -> `("armor_caster_head", 7)`; keys without a suffix return variant 0."""
    base, sep, tail = str(icon_key).partition(_SEP)
    if sep and tail.isdigit():
        return base, int(tail) % ICON_VARIANT_COUNT
    return base, 0


def variant_family(base_key: str) -> str | None:
    """Return the variant family of a base icon key, or None for single-item (unique) icons."""
    if base_key.startswith("armor_") and len(base_key.split("_")) == 3:
        return base_key
    if base_key in ("trinket_necklace", "trinket_charm"):
        return base_key
    if base_key.endswith(("_staff", "_stave")) and base_key not in _UNIQUE_STAFF_KEYS:
        return "staff"
    if base_key == "mace" or base_key.startswith("mace_"):
        return "mace"
    return None


def pick_icon_variant(item_id: str) -> int:
    """Stable pseudo-random variant (0..19) for an item id."""
    return zlib.crc32(str(item_id).encode("utf-8")) % ICON_VARIANT_COUNT


def with_icon_variant(icon_key: str, item_id: str) -> str:
    """Attach a stable per-item variant suffix to icon keys of shared families (unique icons unchanged)."""
    base, _ = split_icon_variant(icon_key)
    if variant_family(base) is None:
        return base if _SEP in icon_key else icon_key
    return f"{base}{_SEP}{pick_icon_variant(item_id)}"
