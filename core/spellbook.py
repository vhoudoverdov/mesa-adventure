"""The player's spellbook: spells learned from Spell Pages and cast without any gear.

Invariants:
  * A learned spell is held as a synthetic `InventoryItem` (category `spell`, never placed in a bag), so it
    spends charges exactly like a staff and `CombatController.cast_learned_spell` can reuse the staff path.
  * Monster-only spells are never learnable and never drop pages; of the Wizard rank only the five walls are.
    Bard songs are neither: only a Bard holding an instrument can sustain one.
  * Pages come only from disenchanting gear that carries the spell. Bad-luck protection is per spell:
    every miss raises that spell's next page chance until it reaches 100%.
  * `roll_pages` never mutates the book; `commit_page_rolls` does (the Forge dry-runs with the same seed first).
"""
from __future__ import annotations

import random
from typing import Any

from assets.magic import SPELL_CATALOG
from assets.magic.spells import MONSTER_ONLY_SPELL_IDS, SpellRank
from core.inventory import InventoryItem

PAGE_PREFIX: str = "page_"
HIGH_QUALITY_ROLL: float = 0.75  # gear rolled this well adds two miss steps instead of one

# Keyed by `SpellRank.tier` (1 Apprentice, 2 Adept, 3 Archmage, 4 Wizard).
MAX_CHARGES_BY_TIER: dict[int, int] = {1: 6, 2: 4, 3: 3, 4: 2}
MAGIC_REQUIRED_BY_TIER: dict[int, int] = {1: 12, 2: 18, 3: 26, 4: 34}
REFILL_SECONDS_BY_TIER: dict[int, float] = {1: 60.0, 2: 90.0, 3: 150.0, 4: 240.0}
PAGE_ODDS_BY_TIER: dict[int, tuple[float, float]] = {1: (0.35, 0.25), 2: (0.20, 0.20), 3: (0.10, 0.15), 4: (0.07, 0.10)}

LEARNABLE_WIZARD_SPELL_IDS: frozenset[str] = frozenset(
    {"wizard_flame_wall", "wizard_ice_wall", "wizard_spike_wall", "wizard_shadow_wall", "wizard_arcane_wall"}
)
LEARNABLE_SPELL_IDS: tuple[str, ...] = tuple(
    sid
    for sid, spell in SPELL_CATALOG.items()
    if sid not in MONSTER_ONLY_SPELL_IDS
    and not getattr(spell, "is_song", False)
    and (spell.rank is not SpellRank.WIZARD or sid in LEARNABLE_WIZARD_SPELL_IDS)
)
_LEARNABLE: frozenset[str] = frozenset(LEARNABLE_SPELL_IDS)


def is_learnable(spell_id: str) -> bool:
    return spell_id in _LEARNABLE


def spell_tier(spell_id: str) -> int:
    return SPELL_CATALOG[spell_id].rank.tier


def page_item_id(spell_id: str) -> str:
    return f"{PAGE_PREFIX}{spell_id}"


def spell_id_from_page(item_id: str) -> str | None:
    """The learnable spell taught by `item_id`, or None if it is not a Spell Page."""
    if not isinstance(item_id, str) or not item_id.startswith(PAGE_PREFIX):
        return None
    sid = item_id[len(PAGE_PREFIX):]
    return sid if sid in _LEARNABLE else None


def magic_required(spell_id: str) -> int:
    return MAGIC_REQUIRED_BY_TIER[spell_tier(spell_id)]


def page_chance(spell_id: str, misses: int) -> float:
    base, step = PAGE_ODDS_BY_TIER[spell_tier(spell_id)]
    return min(1.0, round(base + step * max(0, int(misses)), 4))


def _make_entry(spell_id: str, charges: int | None = None) -> InventoryItem:
    spell = SPELL_CATALOG[spell_id]
    max_c = MAX_CHARGES_BY_TIER[spell.rank.tier]
    entry = InventoryItem(
        item_id=f"learned_{spell_id}",
        name=spell.name,
        category="spell",
        subtype="learned_spell",
        spell_id=spell_id,
        max_charges=max_c,
        charges=max_c if charges is None else max(0, min(max_c, int(charges))),
    )
    entry.sync_charge_stat()
    return entry


class Spellbook:
    """Learned spells, their charges and page miss counters."""

    def __init__(self) -> None:
        self.entries: dict[str, InventoryItem] = {}
        self.page_misses: dict[str, int] = {}

    def knows(self, spell_id: str) -> bool:
        return spell_id in self.entries

    def entry(self, spell_id: str) -> InventoryItem | None:
        return self.entries.get(spell_id)

    def known_ids(self) -> list[str]:
        """Learned spells ordered by rank, then name (the spellbook's page order)."""
        return sorted(self.entries, key=lambda s: (spell_tier(s), SPELL_CATALOG[s].name))

    def learn(self, spell_id: str) -> tuple[bool, str]:
        if not is_learnable(spell_id):
            return False, "That spell cannot be learned."
        name = SPELL_CATALOG[spell_id].name
        if self.knows(spell_id):
            return False, f"You already know {name}."
        self.entries[spell_id] = _make_entry(spell_id)
        self.page_misses.pop(spell_id, None)
        return True, f"You learned {name}!"

    def tick(self, dt: float) -> bool:
        """Slowly refill spent charges. Returns True when any charge came back."""
        gained = False
        for sid, entry in self.entries.items():
            gained = entry.tick_charge_regen(dt, REFILL_SECONDS_BY_TIER[spell_tier(sid)]) or gained
        return gained

    def restore_all(self) -> int:
        return sum(entry.recharge_full() for entry in self.entries.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "known": {sid: int(e.charges) for sid, e in self.entries.items()},
            "page_misses": {s: int(n) for s, n in self.page_misses.items() if n > 0},
        }

    def load_dict(self, data: Any) -> None:
        self.entries, self.page_misses = {}, {}
        if not isinstance(data, dict):
            return
        known = data.get("known")
        if isinstance(known, dict):
            for sid, charges in known.items():
                if is_learnable(sid) and isinstance(charges, (int, float)):
                    self.entries[sid] = _make_entry(sid, int(charges))
        misses = data.get("page_misses")
        if isinstance(misses, dict):
            for sid, n in misses.items():
                if is_learnable(sid) and isinstance(n, (int, float)):
                    self.page_misses[sid] = max(0, int(n))


def eligible_page_spells(items: list[object], book: Spellbook) -> list[str]:
    """Spells that breaking down `items` could drop a page for (one entry per spell)."""
    out: list[str] = []
    for it in items:
        sid = str(getattr(it, "spell_id", "") or "")
        if is_learnable(sid) and not book.knows(sid) and sid not in out:
            out.append(sid)
    return out


def roll_pages(items: list[object], book: Spellbook, rng: random.Random) -> tuple[list[str], dict[str, int]]:
    """Roll each spell-bearing item in turn. Returns `(spells dropped, new miss counters)` without mutating `book`."""
    dropped: list[str] = []
    misses = dict(book.page_misses)
    for it in items:
        sid = str(getattr(it, "spell_id", "") or "")
        if not is_learnable(sid) or book.knows(sid) or sid in dropped:
            continue
        if rng.random() < page_chance(sid, misses.get(sid, 0)):
            dropped.append(sid)
            misses.pop(sid, None)
        else:
            high = float(getattr(it, "roll_quality", -1.0)) >= HIGH_QUALITY_ROLL
            misses[sid] = misses.get(sid, 0) + (2 if high else 1)
    return dropped, misses
