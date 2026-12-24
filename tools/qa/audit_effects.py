"""Promise-vs-effect audit: what an item, affix, gem, set, potion or dish advertises must actually be read by the game.

  * stat-line    every stat line on every equippable item changes character or weapon stats, or is listed below as
                 purely descriptive. A new stat name therefore fails until someone wires it up or lists it.
  * affix / gem  every rollable affix and every gem bonus moves a character stat.
  * set          every set member exists and every bonus field is applied.
  * dead-stat    every `CharacterStats` value and every potion / dish / set field is used by some other module.
"""
from __future__ import annotations

import dataclasses
import random
import re
import sys
from types import SimpleNamespace

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import REPO_ROOT, Finding, main_for

from assets.items.catalog import ITEM_CATALOG, all_items_catalog
from assets.items.gem_catalog import GEM_CATALOG
from assets.items.rolls import _CORE_STAT_POOL, _EXTRA_AFFIX_POOL
from assets.professions.alchemy import PotionSpec
from assets.professions.cooking import DishSpec
from assets.weapons.base import weapon_from_inventory_item
from core import stats as S
from core.item_sets import ITEM_SET_CATALOG, SetBonusTier

AUDIT = "effects"
EQUIPPABLE = ("weapon", "armor", "shield", "offhand", "trinket", "tool")

# Stat lines that describe an item rather than grant it a number. Weapon figures (damage, reach, speed) are read by
# the weapon adapters from catalog fields, and spell / song lines by the charge and Bard systems.
DESCRIPTIVE = {
    "Ammo", "Attack Speed", "Aura", "Base Weapon", "Cast Speed", "Charges", "Class", "Damage", "Hands",
    "Melee Fallback", "Origin", "Range", "Reach", "Right-Click Spell", "Scaling", "Slot", "Sockets", "Song",
    "Speed", "Spell", "Style", "Use", "Weight",
}
# `(stat line, value)` pairs that explicitly say "no bonus".
EMPTY_VALUES = {("Magic", "None (Physical)")}


def _items():
    return {**all_items_catalog(), **ITEM_CATALOG}


def _moves_stats(category: str, key: str, value: str) -> bool:
    gear = {k: 0 for k in S.STAT_KEYS}
    extras: dict[str, float] = {}

    class Extras(dict):
        def __missing__(self, _key):
            return 0.0

    extras = Extras()
    S._apply_innate_item_stats(SimpleNamespace(stats={key: value}, category=category), gear, extras)
    return any(gear.values()) or any(extras.values())


def check_stat_lines() -> list[Finding]:
    out: dict[str, Finding] = {}
    for item_id, item in sorted(_items().items()):
        if getattr(item, "category", "") not in EQUIPPABLE:
            continue
        entry = item.to_inventory_item(rng=random.Random(0))
        for key, value in (entry.stats or {}).items():
            if key in DESCRIPTIVE or (key, str(value)) in EMPTY_VALUES or _moves_stats(item.category, key, value):
                continue
            if key.endswith(" Damage") and weapon_from_inventory_item(entry).elemental_edges:
                continue
            subject = f"{item.category}:{key}"
            out.setdefault(subject, Finding(AUDIT, "stat-line", subject, f"e.g. {item_id} '{key}: {value}' does nothing"))
    return list(out.values())


class _Bag:
    def __init__(self, *slots):
        self.bags = (SimpleNamespace(slots=list(slots)),)


def _wearing(**extra) -> S.CharacterStats:
    fields = dict(equipped=True, stats={}, affixes=[], socketed_gems=[], category="armor", item_id="probe", id="probe")
    fields.update(extra)
    return S.compute_character_stats(_Bag(SimpleNamespace(**fields)))


def check_affixes_and_gems() -> list[Finding]:
    bare = _wearing()
    out = []
    for stat in [s for s, _ in _CORE_STAT_POOL] + [row[0] for row in _EXTRA_AFFIX_POOL]:
        if _wearing(affixes=[{"stat": stat, "value": 5}]) == bare:
            out.append(Finding(AUDIT, "affix", stat, "rolling it changes no character stat"))
    for gem_id, gem in sorted(GEM_CATALOG.items()):
        for key, value in gem.gem_bonuses.items():
            fake = SimpleNamespace(gem_bonuses={key: value})
            GEM_CATALOG["_probe"] = fake
            try:
                if _wearing(socketed_gems=["_probe"]) == bare:
                    out.append(Finding(AUDIT, "gem", f"{gem_id}:{key}", "socketing it changes no character stat"))
            finally:
                del GEM_CATALOG["_probe"]
    return out


def _source(*, exclude: tuple[str, ...]) -> str:
    text = []
    for folder in ("core", "assets", "ui", "world"):
        for path in (REPO_ROOT / folder).rglob("*.py"):
            if path.relative_to(REPO_ROOT).as_posix() not in exclude:
                text.append(path.read_text(encoding="utf-8"))
    text.append((REPO_ROOT / "main.py").read_text(encoding="utf-8"))
    return "\n".join(text)


def _used(name: str, source: str) -> bool:
    return re.search(rf"(\.{name}\b|[\"']{name}[\"'])", source) is not None


def check_sets() -> list[Finding]:
    out = []
    items = _items()
    applied = (REPO_ROOT / "core" / "stats.py").read_text(encoding="utf-8")
    for set_id, spec in ITEM_SET_CATALOG.items():
        for item_id in spec.item_ids:
            if item_id not in items:
                out.append(Finding(AUDIT, "set", f"{set_id}:{item_id}", "set member does not exist"))
        for tier in spec.bonuses:
            for f in dataclasses.fields(SetBonusTier):
                if f.name in ("pieces", "label") or not getattr(tier, f.name):
                    continue
                if f"tier.{f.name}" not in applied:
                    out.append(Finding(AUDIT, "set", f"{set_id}:{f.name}", "bonus is never applied"))
    return out


def check_dead_stats() -> list[Finding]:
    out = []
    names = [f.name for f in dataclasses.fields(S.CharacterStats)]
    names += [n for n, v in vars(S.CharacterStats).items() if isinstance(v, property)]
    # Bookkeeping read only inside `core/stats.py`; the derived properties built on them are checked instead.
    internal = {"allocated_bonuses", "gear_bonuses", "effect_bonuses", "shield_armor_bonus",
                "active_sets"}  # the set summary kept for inspection; tooltips ask `core.item_sets` directly
    stats_source = (REPO_ROOT / "core" / "stats.py").read_text(encoding="utf-8")
    elsewhere = _source(exclude=("core/stats.py",))
    for name in names:
        if name in internal or _used(name, elsewhere):
            continue
        if len(re.findall(rf"self\.{name}\b", stats_source)):
            continue  # feeds a derived value, which is checked on its own
        out.append(Finding(AUDIT, "dead-stat", f"CharacterStats.{name}", "computed but never read"))
    for cls, module, skip in (
        (PotionSpec, "assets/professions/alchemy.py", {"tolerance", "base_seconds", "lore"}),
        (DishSpec, "assets/professions/cooking.py", {"lore"}),
    ):
        source = _source(exclude=())
        for f in dataclasses.fields(cls):
            if f.name not in skip and len(re.findall(rf"\.{f.name}\b|[\"']{f.name}[\"']", source)) == 0:
                out.append(Finding(AUDIT, "dead-stat", f"{cls.__name__}.{f.name}", "declared but never read"))
    return out


def run(quick: bool = False) -> list[Finding]:
    return check_stat_lines() + check_affixes_and_gems() + check_sets() + check_dead_stats()


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
