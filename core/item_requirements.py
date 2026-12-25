"""Diablo II-style level and stat requirements for equippable gear.

Requirements are *derived* from an `InventoryItem` (category, subtype, rarity, catalog stats, rolled spell)
instead of being stored on it, so every existing item, save file, vendor and loot roll picks them up
without a migration. A few signature items pin exact values in `EXPLICIT_REQUIREMENTS`.

Design (points: one per level, so a level-`L` character has at most `L - 1` allocated points on top of
the flat baseline of 10 per stat; gear and buffs may add more):
  * Rarity sets the level floor: Common 1-5, Magic 5+, Renowned 10+, Sacred 20+.
  * Within a rarity, raw power (weapon max damage / armor value / staff spell rank) raises the level.
  * The stat requirement is `BASE_STAT_VALUE + excess`, where the excess grows with level
    (`~0.85 x level` for a single-stat weapon, `~0.8 x level` for armor). Items that need two stats
    split that excess between them (Maces: Strength + Magic).
  * Which stat is needed follows the item's nature: heavy blades/axes/shields/plate need Strength,
    light blades, ranged weapons and leather need Dexterity, staves/wands/cloth need Magic.
  * Profession tools, trinkets and consumables never require a stat (trinkets only require a level).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from core.stats import BASE_STAT_VALUE, STAT_KEYS, STAT_LABELS
from core.diagnostics import note_swallowed

RARITY_LEVEL_FLOOR: dict[str, int] = {"common": 1, "magic": 5, "renowned": 10, "sacred": 20}
MAX_ITEM_LEVEL: int = 99

_INT_RE = re.compile(r"\d+")


@dataclass(frozen=True)
class ItemRequirements:
    """Minimum character level and core stat totals needed to wield or wear an item."""

    level: int = 1
    strength: int = 0
    dexterity: int = 0
    magic: int = 0
    vitality: int = 0

    def stat_requirements(self) -> dict[str, int]:
        """Return only the non-zero stat requirements keyed by `STAT_KEYS` name."""
        return {k: int(getattr(self, k)) for k in STAT_KEYS if int(getattr(self, k)) > 0}

    @property
    def is_trivial(self) -> bool:
        """True when the item can be used by anyone (level 1 and no stat requirement)."""
        return self.level <= 1 and not self.stat_requirements()


# Pinned values for signature items. (level, {stat: required total})
EXPLICIT_REQUIREMENTS: dict[str, tuple[int, dict[str, int]]] = {
    "short_sword": (1, {}),
    "simple_wooden_staff": (1, {}),
    "estoc": (3, {"dexterity": 13}),
    "zweihander": (5, {"strength": 15}),
    "tundra_gothic_axe": (4, {"strength": 12}),
    "twin_daggers": (2, {"dexterity": 12}),
    "crossbow": (2, {"dexterity": 12}),
    "slingshot": (1, {}),  # light caster's fallback: no stat gate
    "falchion": (2, {"strength": 11}),
    "tulwar": (2, {"strength": 11}),
    "shamshir": (3, {"dexterity": 12}),
    "longsword": (3, {"strength": 12}),
    "claymore": (4, {"strength": 13}),
}

_LIGHT_BLADE_TOKENS = ("dagger", "dirk", "estoc", "rapier", "shamshir", "seax", "crossbow", "arbalest", "bow", "sling")
_MAX_ARMOR_STAT_EXCESS = 56


def _max_int(text: str) -> int:
    nums = [int(n) for n in _INT_RE.findall(str(text or ""))]
    return max(nums) if nums else 0


def _avg_damage(text: str) -> float:
    nums = [int(n) for n in _INT_RE.findall(str(text or ""))]
    if len(nums) >= 2:
        return (nums[0] + nums[1]) / 2.0
    return float(nums[0]) if nums else 0.0


def _excess(level: int, factor: float) -> int:
    return max(0, min(_MAX_ARMOR_STAT_EXCESS, int(level * factor + 0.5)))


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, v))


def _catalog_stats(item) -> Mapping[str, str]:
    """Static base stats of the catalog entry (stable across rolls), falling back to the slot's own stats."""
    try:
        from assets.items import get_item

        cat = get_item(item.item_id)
        if cat is not None:
            return cat.stats
    except Exception:
        note_swallowed()
    return getattr(item, "stats", {}) or {}


def _spell_rank(spell_id: str) -> int:
    if not spell_id:
        return 0
    try:
        from assets.magic import SPELL_CATALOG

        sp = SPELL_CATALOG.get(spell_id)
        if sp is not None:
            return int(sp.rank.value[2])
    except Exception:
        note_swallowed()
    return 0


def _rarity_level(rarity: str, power_bump: int) -> int:
    floor = RARITY_LEVEL_FLOOR.get(str(rarity or "common").lower(), 1)
    return _clamp(floor + max(0, power_bump), 1, MAX_ITEM_LEVEL)


def _reqs(level: int, **stats: int) -> ItemRequirements:
    return ItemRequirements(
        level=_clamp(int(level), 1, MAX_ITEM_LEVEL),
        **{k: int(v) for k, v in stats.items() if k in STAT_KEYS and int(v) > 0},
    )


def _is_light_weapon(item) -> bool:
    sub = (item.subtype or "").lower()
    iid = (item.item_id or "").lower()
    return any(tok in sub or tok in iid for tok in _LIGHT_BLADE_TOKENS)


def _weapon_requirements(item) -> ItemRequirements:
    sub = (item.subtype or "").lower()
    rarity = (item.rarity or "common").lower()
    stats = _catalog_stats(item)
    hi = _max_int(stats.get("Damage", ""))
    avg = _avg_damage(stats.get("Damage", "")) if rarity == "common" else 0.0
    two_handed = "two-handed" in str(stats.get("Hands", "")).lower()
    try:
        from core.inventory import is_two_handed_item

        two_handed = two_handed or is_two_handed_item(item)
    except Exception:
        note_swallowed()
    rank = _spell_rank(item.spell_id)

    if sub == "staff":
        if not item.spell_id and rarity == "common":
            return _reqs(1)
        level = _rarity_level(rarity, max(0, rank - 1) * 2)
        return _reqs(level, magic=BASE_STAT_VALUE + _excess(level, 0.85))

    if sub == "mace":
        if rarity == "common":
            level = _clamp(int(avg - 2), 1, 5)
        elif rarity == "magic":
            level = _rarity_level(rarity, _clamp((hi - 10) // 2, 0, 4) + max(0, rank - 1))
        elif rarity == "renowned":
            level = _rarity_level(rarity, _clamp((hi - 17) // 2, 0, 18) + max(0, rank - 1))
        else:
            level = _rarity_level(rarity, _clamp((hi - 18) * 2, 0, 58) + max(0, rank - 1) * 3)
        # Maces need both brawn and arcane focus; heavy two-handers demand a little more Strength.
        return _reqs(
            level,
            strength=BASE_STAT_VALUE + _excess(level, 0.55) + (1 if two_handed else 0),
            magic=BASE_STAT_VALUE + _excess(level, 0.40),
        )

    if rarity == "common":
        level = _clamp(int(avg - 2), 1, 5)
    elif rarity == "magic":
        level = _rarity_level(rarity, _clamp((hi - 10) // 2, 0, 4))
    elif rarity == "renowned":
        level = _rarity_level(rarity, _clamp((hi - 17) // 2, 0, 18))
    else:
        level = _rarity_level(rarity, _clamp((hi - 18) * 2, 0, 58))
    if level <= 1 and rarity == "common":
        return _reqs(1)
    excess = _excess(level, 0.85)
    if _is_light_weapon(item):
        return _reqs(level, dexterity=BASE_STAT_VALUE + excess)
    if rarity != "common" and "arcane" in str(stats.get("Damage", "")).lower():
        # Arcane Edge blades blend swordsmanship with a little spellcraft.
        return _reqs(
            level,
            strength=BASE_STAT_VALUE + _excess(level, 0.6),
            magic=BASE_STAT_VALUE + _excess(level, 0.3),
        )
    return _reqs(level, strength=BASE_STAT_VALUE + excess + (1 if two_handed else 0))


def _armor_value(item) -> int:
    stats = _catalog_stats(item)
    return _max_int(stats.get("Armor", ""))


def _armor_requirements(item) -> ItemRequirements:
    sub = (item.subtype or "").lower()
    rarity = (item.rarity or "common").lower()
    armor = _armor_value(item)
    if rarity == "common":
        level = _clamp(1 + armor // 4, 1, 5)
    elif rarity == "magic":
        level = _rarity_level(rarity, _clamp(armor // 5, 0, 4))
    elif rarity == "renowned":
        level = _rarity_level(rarity, _clamp(armor // 8, 0, 18))
    else:
        level = _rarity_level(rarity, _clamp(max(0, armor - 10) * 2, 0, 58))
    excess = _excess(level, 0.8)
    if "fighter" in sub:
        return _reqs(level, strength=BASE_STAT_VALUE + excess)
    if "leather" in sub:
        return _reqs(level, dexterity=BASE_STAT_VALUE + excess)
    if "caster" in sub:
        return _reqs(level, magic=BASE_STAT_VALUE + excess)
    return _reqs(level, strength=BASE_STAT_VALUE + excess)


def _shield_requirements(item) -> ItemRequirements:
    rarity = (item.rarity or "common").lower()
    armor = _armor_value(item)
    if rarity == "common":
        level = _clamp(1 + armor // 2, 1, 5)
    elif rarity == "magic":
        level = _rarity_level(rarity, _clamp(armor // 4, 0, 3))
    elif rarity == "renowned":
        level = _rarity_level(rarity, _clamp(armor // 4, 0, 18))
    else:
        level = _rarity_level(rarity, _clamp(max(0, armor - 8) * 2, 0, 58))
    return _reqs(level, strength=BASE_STAT_VALUE + _excess(level, 0.8))


def _catalog_pinned_requirements(item) -> ItemRequirements | None:
    """Requirements pinned on a spec-driven catalog item (`CatalogSwordItem.requirements`), if it declares any."""
    try:
        from assets.items import get_item

        cat = get_item(str(item.item_id or ""))
    except Exception:
        return None
    pinned = getattr(cat, "requirements", None)
    if not pinned:
        return None
    level, stats = pinned
    return _reqs(level, **stats)


def get_item_requirements(item) -> ItemRequirements:
    """Return the level/stat requirements to equip `item` (trivial for non-gear and profession tools)."""
    if item is None:
        return ItemRequirements()
    explicit = EXPLICIT_REQUIREMENTS.get(str(item.item_id or ""))
    if explicit is not None:
        return _reqs(explicit[0], **explicit[1])
    pinned = _catalog_pinned_requirements(item)
    if pinned is not None:
        return pinned
    cat = (item.category or "").strip().lower()
    sub = (item.subtype or "").strip().lower()
    if cat == "weapon":
        return _weapon_requirements(item)
    if cat == "armor":
        return _armor_requirements(item)
    if cat in ("shield", "offhand") or sub == "shield":
        return _shield_requirements(item)
    if cat == "trinket":
        return _reqs(_rarity_level((item.rarity or "common"), 0))
    return ItemRequirements()


def unmet_requirements(req: ItemRequirements, level: int, stats: Mapping[str, Any]) -> list[str]:
    """Return human-readable shortfalls (e.g. `Level 5 (you: 3)`, `Strength 15 (you: 12)`); empty if usable."""
    missing: list[str] = []
    if int(level) < req.level:
        missing.append(f"Level {req.level} (have {int(level)})")
    for key, need in req.stat_requirements().items():
        have = int(stats.get(key, BASE_STAT_VALUE))
        if have < need:
            missing.append(f"{STAT_LABELS[key]} {need} (have {have})")
    return missing


def format_requirements(req: ItemRequirements) -> str:
    """Compact one-line summary, e.g. `Level 5, 15 Strength`."""
    parts = [f"Level {req.level}"]
    parts.extend(f"{need} {STAT_LABELS[key]}" for key, need in req.stat_requirements().items())
    return ", ".join(parts)


def requirement_tooltip_lines(
    item,
    level: int | None = None,
    stats: Mapping[str, Any] | None = None,
) -> list[str]:
    """Tooltip lines for `item`'s requirements; unmet ones are flagged when `level`/`stats` are supplied."""
    req = get_item_requirements(item)
    if req.is_trivial:
        return []
    lines: list[str] = []
    checking = level is not None and stats is not None
    if req.level > 1:
        flag = " (!)" if checking and int(level) < req.level else ""
        lines.append(f"Requires Level {req.level}{flag}")
    for key, need in req.stat_requirements().items():
        flag = " (!)" if checking and int(stats.get(key, BASE_STAT_VALUE)) < need else ""
        lines.append(f"Requires {need} {STAT_LABELS[key]}{flag}")
    return lines
