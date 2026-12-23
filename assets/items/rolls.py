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
    """Appraise a rolled item in copper (see `core/economy.py` for the scale).

    `base_copper` is the item's RAW catalog base; `extra_copper` the legacy-scale worth of rolled stat points,
    charges and damage. Rarity multiplies the whole value (Magic x2.5, Renowned x4, Sacred x7) and roll quality
    raises it along a convex curve, so strong rolls on rarer tiers are priced far above plain gear.
    """
    from core.economy import rolled_item_value

    return rolled_item_value(base_copper, rarity, quality_01, extra_copper)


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


# ---------------------------------------------------------------------------
# Diablo II-Style Doubly-Random Tattooed Affixes & Non-Weapon Spell Charges
# ---------------------------------------------------------------------------

# Primary 4-stat affix pool (every Magic item rolls 1 from here; Renowned/Sacred roll 3-5 / 4-7)
_CORE_STAT_POOL: tuple[tuple[str, str], ...] = (
    ("strength", "Strength"),
    ("dexterity", "Dexterity"),
    ("magic", "Magic"),
    ("vitality", "Vitality"),
)

# Extra secondary affix pool available to Renowned (3-5) and Sacred (4-7) items so all affixes stay distinct
_EXTRA_AFFIX_POOL: tuple[tuple[str, str, int, int, str, int], ...] = (
    ("fire_ward", "Fire Resistance", 1, 3, "+{v} Fire Resistance", 14),
    ("water_ward", "Water Resistance", 1, 3, "+{v} Water Resistance", 14),
    ("shadow_ward", "Shadow Resistance", 1, 3, "+{v} Shadow Resistance", 14),
    ("coin_find", "Coin Find", 3, 10, "+{v}% Coin Find", 9),
    ("charge_refresh", "Charge Refresh", 4, 12, "+{v}% Charge Refresh", 10),
)

_AFFIX_SHORT_NAMES: dict[str, tuple[str, str]] = {
    "strength": ("Strength", ""),
    "dexterity": ("Dexterity", ""),
    "magic": ("Magic", ""),
    "vitality": ("Vitality", ""),
    "max_hp": ("Max HP", ""),
    "fire_ward": ("Fire Resistance", ""),
    "water_ward": ("Water Resistance", ""),
    "shadow_ward": ("Shadow Resistance", ""),
    "coin_find": ("Coin Find", "%"),
    "charge_refresh": ("Charge Refresh", "%"),
}


def format_affix_label(afx: dict) -> str:
    """Render an affix dict as concise `+<val> <Stat>` text (also normalizes older saved verbose labels)."""
    if not isinstance(afx, dict):
        return ""
    stat_k = str(afx.get("stat", "") or "").strip().lower()
    if stat_k in _AFFIX_SHORT_NAMES and "value" in afx:
        name, suffix = _AFFIX_SHORT_NAMES[stat_k]
        val = int(afx["value"])
        sign = "+" if val >= 0 else ""
        return f"{sign}{val}{suffix} {name}"
    lbl = str(afx.get("label", "") or "").strip()
    if not lbl:
        return ""
    return lbl if lbl.startswith(("+", "-")) else f"+ {lbl}"

# Beneficial spells from SPELL_CATALOG that rare non-weapon items (armor/trinkets) can carry as right-click charges
NON_WEAPON_CHARGE_SPELL_POOL: tuple[SpellPoolEntry, ...] = (
    SpellPoolEntry("apprentice_heal", 10.0, 24),
    SpellPoolEntry("apprentice_bless", 9.0, 26),
    SpellPoolEntry("apprentice_regen", 8.0, 28),
    SpellPoolEntry("apprentice_haste", 7.0, 30),
    SpellPoolEntry("adept_ward_fire", 5.0, 42),
    SpellPoolEntry("adept_ward_water", 5.0, 42),
    SpellPoolEntry("adept_ward_shadow", 5.0, 46),
    SpellPoolEntry("adept_fervor", 4.0, 48),
    SpellPoolEntry("archmage_ward_fire", 1.2, 88),
    SpellPoolEntry("archmage_ward_water", 1.2, 88),
    SpellPoolEntry("archmage_ward_shadow", 1.2, 95),
    SpellPoolEntry("apprentice_dispel", 6.0, 30),
    SpellPoolEntry("wizard_unwind", 0.6, 135),
)

# Trinkets alone can also carry the light spell (armor keeps the pool above)
CANDLELIGHT_POOL_ENTRY = SpellPoolEntry("apprentice_candlelight", 8.0, 24)
ILLUMINATE_POOL_ENTRY = SpellPoolEntry("adept_illuminate", 3.0, 48)
TRINKET_LIGHT_SPELL_POOL: tuple[SpellPoolEntry, ...] = (CANDLELIGHT_POOL_ENTRY, ILLUMINATE_POOL_ENTRY)
TRINKET_CHARGE_SPELL_POOL: tuple[SpellPoolEntry, ...] = (*NON_WEAPON_CHARGE_SPELL_POOL, *TRINKET_LIGHT_SPELL_POOL)
MAGIC_TRINKET_LIGHT_CHANCE = 0.15

# Holy offense spells that ONLY Magic+ maces can roll (never staves, wands, armor or trinkets); Ctrl + click to cast
MACE_ONLY_SPELL_IDS: frozenset[str] = frozenset({"apprentice_holy_bolt", "adept_holy_bolt", "archmage_smite"})

# Clerical spells (heal, regen, bless, wards, haste, fervor + holy bolts & smite) that Magic+ maces can roll
MACE_BENEFICIAL_CHARGE_SPELL_POOL: tuple[SpellPoolEntry, ...] = (
    SpellPoolEntry("apprentice_heal", 11.0, 24),
    SpellPoolEntry("apprentice_bless", 10.0, 26),
    SpellPoolEntry("apprentice_regen", 9.0, 28),
    SpellPoolEntry("apprentice_haste", 6.0, 30),
    SpellPoolEntry("apprentice_ward_fire", 6.0, 26),
    SpellPoolEntry("apprentice_ward_water", 6.0, 26),
    SpellPoolEntry("apprentice_ward_shadow", 7.0, 28),
    SpellPoolEntry("adept_ward_fire", 4.5, 42),
    SpellPoolEntry("adept_ward_water", 4.5, 42),
    SpellPoolEntry("adept_ward_shadow", 5.5, 46),
    SpellPoolEntry("adept_fervor", 4.0, 48),
    SpellPoolEntry("archmage_ward_fire", 1.2, 88),
    SpellPoolEntry("archmage_ward_water", 1.2, 88),
    SpellPoolEntry("archmage_ward_shadow", 1.4, 95),
    SpellPoolEntry("archmage_haste", 1.0, 92),
    # Holy offense: bolts fly straight at the foe; Smite KOs small undead 50% of the time
    SpellPoolEntry("adept_heal", 3.0, 48),
    SpellPoolEntry("adept_healing_circle", 2.0, 52),
    SpellPoolEntry("archmage_heal", 0.8, 95),
    SpellPoolEntry("archmage_chain_heal", 0.8, 98),
    SpellPoolEntry("apprentice_ward_holy", 4.0, 28),
    SpellPoolEntry("adept_ward_holy", 2.0, 44),
    SpellPoolEntry("adept_barrier", 3.0, 46),
    SpellPoolEntry("archmage_barrier", 0.8, 92),
    SpellPoolEntry("adept_stoneskin", 3.0, 44),
    SpellPoolEntry("apprentice_holy_bolt", 7.0, 28),
    SpellPoolEntry("adept_holy_bolt", 4.0, 46),
    SpellPoolEntry("archmage_smite", 1.2, 96),
)


def roll_rarity_affixes(
    rarity: ItemRarity,
    category: str = "",
    rng: random.Random | None = None,
    *,
    subtype: str = "",
    allow_non_weapon_charges: bool = True,
) -> tuple[list[dict[str, object]], float, int, tuple[str, int, int] | None]:
    """Roll Diablo II-style doubly-random tattooed affixes based on `rarity`.

    - COMMON: 0 affixes.
    - MAGIC: exactly 1 random core stat affix (`Strength`/`Dexterity`/`Magic`/`Vitality`, +1..+4),
      plus a chance for maces to roll beneficial clerical spell charges (heal, regen, bless, wards).
    - RENOWNED: 3-5 distinct random affixes (+2..+6 core stats & resistances), plus rare chance of non-weapon or mace beneficial spell charges.
    - SACRED: 4-7 distinct random affixes (+3..+8 core stats & resistances), plus high chance of non-weapon or mace beneficial spell charges.

    Returns `(affixes, avg_quality_01, extra_copper, optional_charge_tuple)` where
    `optional_charge_tuple` is `(spell_id, max_charges, value_bonus)` or `None`.
    """
    if rarity == ItemRarity.COMMON:
        return [], 0.5, 0, None

    r = rng or random
    affixes: list[dict[str, object]] = []
    q_terms: list[float] = []
    extra_c = 0
    cat_l = (category or "").strip().lower()
    sub_l = (subtype or "").strip().lower()

    if rarity == ItemRarity.MAGIC:
        stat_k, stat_lbl = r.choice(_CORE_STAT_POOL)
        lo, hi = 1, 4
        val = r.randint(lo, hi)
        affixes.append({"stat": stat_k, "value": val, "label": f"+{val} {stat_lbl}"})
        q_terms.append((val - lo) / float(hi - lo))
        extra_c += val * 10
        mace_charge: tuple[str, int, int] | None = None
        if allow_non_weapon_charges and cat_l == "weapon" and sub_l == "mace" and r.random() < 0.25:
            picked = pick_weighted_spell(MACE_BENEFICIAL_CHARGE_SPELL_POOL, rng=r)
            max_c = r.randint(3, 6)
            mace_charge = (picked.spell_id, max_c, int(picked.value_bonus_copper) + max_c * 4)
        if allow_non_weapon_charges and cat_l == "trinket" and r.random() < MAGIC_TRINKET_LIGHT_CHANCE:
            picked = pick_weighted_spell(TRINKET_LIGHT_SPELL_POOL, rng=r)
            max_c = r.randint(3, 6)
            return affixes, q_terms[0], extra_c, (picked.spell_id, max_c, int(picked.value_bonus_copper) + max_c * 4)
        return affixes, q_terms[0], extra_c, mace_charge

    if rarity == ItemRarity.RENOWNED:
        target_n = r.randint(3, 5)
        core_lo, core_hi = 2, 6
        charge_prob = 0.35
        mace_charge_prob = 0.45
        chg_lo, chg_hi = 4, 8
    else:
        # SACRED
        target_n = r.randint(4, 7)
        core_lo, core_hi = 3, 8
        charge_prob = 0.65
        mace_charge_prob = 0.70
        chg_lo, chg_hi = 6, 12

    # Build combined candidate pool (4 core stats + 5 secondary affixes = 9 distinct candidates)
    candidates: list[tuple[str, str, int, int, str, int]] = [
        (sk, sl, core_lo, core_hi, f"+{{v}} {sl}", 14) for sk, sl in _CORE_STAT_POOL
    ] + list(_EXTRA_AFFIX_POOL)
    r.shuffle(candidates)
    # Guarantee at least 2 core character stats on Renowned/Sacred items so they always shape the 4-stat build
    core_cands = [c for c in candidates if c[0] in ("strength", "dexterity", "magic", "vitality")]
    extra_cands = [c for c in candidates if c[0] not in ("strength", "dexterity", "magic", "vitality")]
    chosen = core_cands[:2] + (core_cands[2:] + extra_cands)[: max(0, target_n - 2)]
    chosen = chosen[:target_n]

    for sk, _sl, lo, hi, fmt, unit_c in chosen:
        val = r.randint(lo, hi)
        affixes.append({"stat": sk, "value": val, "label": fmt.format(v=val)})
        q_terms.append(1.0 if hi <= lo else (val - lo) / float(hi - lo))
        extra_c += (val - lo) * unit_c

    charge_grant: tuple[str, int, int] | None = None
    if allow_non_weapon_charges and cat_l in ("armor", "trinket") and r.random() < charge_prob:
        pool = TRINKET_CHARGE_SPELL_POOL if cat_l == "trinket" else NON_WEAPON_CHARGE_SPELL_POOL
        picked = pick_weighted_spell(pool, rng=r)
        max_c = r.randint(chg_lo, chg_hi)
        charge_grant = (picked.spell_id, max_c, int(picked.value_bonus_copper) + max_c * 4)
    elif allow_non_weapon_charges and cat_l == "weapon" and sub_l == "mace" and r.random() < mace_charge_prob:
        picked = pick_weighted_spell(MACE_BENEFICIAL_CHARGE_SPELL_POOL, rng=r)
        max_c = r.randint(chg_lo, chg_hi)
        charge_grant = (picked.spell_id, max_c, int(picked.value_bonus_copper) + max_c * 4)

    avg_q = sum(q_terms) / float(max(1, len(q_terms)))
    return affixes, avg_q, extra_c, charge_grant


def apply_tattooed_affixes(
    inv_item,
    rarity: ItemRarity,
    rng: random.Random | None = None,
    *,
    allow_non_weapon_charges: bool = True,
) -> None:
    """Roll and permanently tattoo Diablo-style affixes (and optional non-weapon / mace spell charges) onto `inv_item`."""
    if rarity == ItemRarity.COMMON:
        return
    affixes, afx_q, afx_extra, chg_grant = roll_rarity_affixes(
        rarity,
        category=getattr(inv_item, "category", ""),
        subtype=getattr(inv_item, "subtype", ""),
        rng=rng,
        allow_non_weapon_charges=allow_non_weapon_charges,
    )
    if affixes:
        inv_item.affixes = affixes
    if chg_grant is not None and not getattr(inv_item, "spell_id", ""):
        sp_id, max_c, chg_bonus = chg_grant
        inv_item.spell_id = sp_id
        inv_item.max_charges = max_c
        inv_item.charges = max_c
        inv_item.sync_charge_stat()
        afx_extra += chg_bonus
    prev_q = float(getattr(inv_item, "roll_quality", -1.0))
    combined_q = afx_q if prev_q < 0.0 else 0.5 * (prev_q + afx_q)
    inv_item.roll_quality = combined_q
    inv_item.value_copper = compute_rolled_value_copper(
        max(1, int(inv_item.value_copper)),
        rarity,
        combined_q,
        extra_copper=afx_extra,
    )
    maybe_roll_sockets(inv_item, rarity, rng=rng)


# ---------------------------------------------------------------------------
# Rare Random Socket Modifier (chests, helmets, pants, weapons, shields ONLY)
# ---------------------------------------------------------------------------

SOCKET_ROLL_CHANCE: dict[ItemRarity, float] = {
    ItemRarity.COMMON: 0.06,
    ItemRarity.MAGIC: 0.12,
    ItemRarity.RENOWNED: 0.18,
    ItemRarity.SACRED: 0.24,
}

# Weights for 1, 2, or 3 sockets once an item rolls sockets
_SOCKET_COUNT_WEIGHTS: tuple[tuple[int, float], ...] = (
    (1, 0.55),
    (2, 0.32),
    (3, 0.13),
)

_STARTER_NO_SOCKET_IDS: frozenset[str] = frozenset({"short_sword", "pickaxe", "fishing_rod", "herbalist_sickle"})


def is_socket_eligible(inv_item) -> bool:
    """True only for chests, helmets, pants, weapons, and shields (never charms/trinkets or hands/feet)."""
    if inv_item is None or getattr(inv_item, "stackable", False):
        return False
    if str(getattr(inv_item, "item_id", "") or "") in _STARTER_NO_SOCKET_IDS:
        return False
    from core.inventory import SOCKETABLE_SLOT_KEYS, equip_slot_key

    return equip_slot_key(inv_item) in SOCKETABLE_SLOT_KEYS


def roll_socket_count(rng: random.Random | None = None) -> int:
    """Roll 1, 2, or 3 sockets once the socket modifier procs."""
    r = rng or random
    pick = r.random()
    acc = 0.0
    for count, weight in _SOCKET_COUNT_WEIGHTS:
        acc += weight
        if pick <= acc:
            return count
    return 1


def maybe_roll_sockets(
    inv_item,
    rarity: ItemRarity,
    rng: random.Random | None = None,
) -> int:
    """Rarely roll 1–3 gem sockets onto an eligible `InventoryItem` (no-op if already socketed or ineligible)."""
    if not is_socket_eligible(inv_item) or int(getattr(inv_item, "sockets", 0) or 0) > 0:
        return int(getattr(inv_item, "sockets", 0) or 0)
    r = rng or random
    prob = SOCKET_ROLL_CHANCE.get(rarity, 0.06)
    if r.random() >= prob:
        return 0
    count = roll_socket_count(r)
    inv_item.sockets = count
    if hasattr(inv_item, "sync_socket_stat"):
        inv_item.sync_socket_stat()
    # Slight value bump for Magic+ socketed gear (Common gear keeps deterministic base value)
    if rarity >= ItemRarity.MAGIC:
        inv_item.value_copper = int(inv_item.value_copper) + count * 18 * max(1, rarity.tier)
    return count
