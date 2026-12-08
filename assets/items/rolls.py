"""Diablo II-inspired randomized item stat/spell rolling and rarity-weighted vendor appraisal.

Common items always use deterministic base stats and fixed value.
Magic, Renowned, and Sacred items roll numerical stats within rarity-scaled ranges,
may roll active spells from weighted `SPELL_CATALOG` pools (with Archmage spells
exceedingly rare on items), and compute dynamic `value_copper` reflecting both:
  1. Exact rolled numerical stats / spell rarity (better rolls fetch higher prices), and
  2. Inherent rarity floor premium (Renowned/Sacred items command high prices even on modest rolls).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from assets.items.base import ItemRarity


@dataclass(frozen=True)
class StatRollSpec:
    """Single numeric stat range rolled onto a Magic/Renowned/Sacred `InventoryItem`."""

    label: str
    min_val: int
    max_val: int
    fmt: str = "+{v}"
    unit_copper: int = 8


@dataclass(frozen=True)
class SpellPoolEntry:
    """Weighted candidate spell from `assets.magic.SPELL_CATALOG` for a magic staff."""

    spell_id: str
    weight: float = 1.0
    value_bonus_copper: int = 0


def pick_weighted_spell(
    pool: tuple[SpellPoolEntry, ...],
    rng: random.Random | None = None,
) -> SpellPoolEntry:
    """Select one `SpellPoolEntry` by relative weight."""
    r = rng or random
    total_w = sum(max(0.0, e.weight) for e in pool)
    if total_w <= 0.0:
        return pool[0]
    pick = r.uniform(0.0, total_w)
    acc = 0.0
    for entry in pool:
        acc += max(0.0, entry.weight)
        if pick <= acc:
            return entry
    return pool[-1]


def compute_rolled_value_copper(
    base_copper: int,
    rarity: ItemRarity,
    quality_01: float,
    extra_copper: int = 0,
) -> int:
    """Compute vendor trade value in copper from base value, rarity tier, and normalized roll quality (0..1).

    - COMMON: fixed `base_copper`.
    - MAGIC: 0.85x .. 1.45x base + extra_copper (strongly rewards good rolls).
    - RENOWNED: 1.15x .. 1.85x base + extra_copper (rarity floor premium even on modest rolls).
    - SACRED: 1.40x .. 2.30x base + extra_copper.
    """
    q = max(0.0, min(1.0, float(quality_01)))
    if rarity == ItemRarity.COMMON:
        return max(1, int(base_copper))
    if rarity == ItemRarity.MAGIC:
        lo, hi = 0.85, 1.45
    elif rarity == ItemRarity.RENOWNED:
        lo, hi = 1.15, 1.85
    else:
        lo, hi = 1.40, 2.30
    mult = lo + (hi - lo) * q
    return max(1, int(round(base_copper * mult)) + int(extra_copper))


def roll_stat_specs(
    specs: tuple[StatRollSpec, ...],
    rng: random.Random | None = None,
) -> tuple[dict[str, str], float, int]:
    """Roll every `StatRollSpec` in `specs`.

    Returns `(rolled_stats_dict, avg_quality_01, extra_copper)`.
    """
    if not specs:
        return {}, 0.5, 0
    r = rng or random
    out: dict[str, str] = {}
    q_sum = 0.0
    extra_c = 0
    for sp in specs:
        lo = int(sp.min_val)
        hi = max(lo, int(sp.max_val))
        val = r.randint(lo, hi)
        out[sp.label] = sp.fmt.format(v=val)
        q_sum += 1.0 if hi == lo else (val - lo) / float(hi - lo)
        extra_c += (val - lo) * int(sp.unit_copper)
    return out, q_sum / float(len(specs)), extra_c
