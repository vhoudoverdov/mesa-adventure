"""Diablo-inspired 4-stat character state (`Strength`, `Dexterity`, `Magic`, `Vitality`).

No XP/leveling required: stats start at a flat baseline (10 each) and are dynamically
shaped by equipped item affixes and active buffs/debuffs (`PlayerEffectManager`), directly
governing melee damage, swing/movement crispness, spell/charge power, and Max HP.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


STAT_KEYS: tuple[str, ...] = ("strength", "dexterity", "magic", "vitality")
STAT_LABELS: dict[str, str] = {
    "strength": "Strength",
    "dexterity": "Dexterity",
    "magic": "Magic",
    "vitality": "Vitality",
}
STAT_SHORT: dict[str, str] = {
    "strength": "STR",
    "dexterity": "DEX",
    "magic": "MAG",
    "vitality": "VIT",
}

BASE_STAT_VALUE: int = 10
BASE_MAX_HP: int = 20

_NAMED_STAT_RE = re.compile(r"([+-]?\d+)\s+(strength|dexterity|magic|vitality)\b", re.IGNORECASE)
_LEADING_INT_RE = re.compile(r"([+-]?\d+)")


@dataclass(frozen=True)
class CharacterStats:
    """Computed live 4-stat snapshot for the player from baseline + equipped gear + buffs/debuffs."""

    strength: int = BASE_STAT_VALUE
    dexterity: int = BASE_STAT_VALUE
    magic: int = BASE_STAT_VALUE
    vitality: int = BASE_STAT_VALUE
    allocated_bonuses: dict[str, int] = field(default_factory=lambda: {k: 0 for k in STAT_KEYS})
    gear_bonuses: dict[str, int] = field(default_factory=lambda: {k: 0 for k in STAT_KEYS})
    effect_bonuses: dict[str, int] = field(default_factory=lambda: {k: 0 for k in STAT_KEYS})
    bonus_max_hp: int = 0
    bonus_move_speed_pct: float = 0.0
    bonus_attack_speed_pct: float = 0.0
    bonus_spell_focus_pct: float = 0.0
    bonus_charge_refresh_pct: float = 0.0
    bonus_regen_pct: float = 0.0
    bonus_ward_flat: int = 0
    shield_block_reduction: int = 0
    shield_armor_bonus: int = 0

    @property
    def max_hp(self) -> int:
        """Each point of Vitality above/below 10 shifts Max HP by 1, plus any innate/affix Max HP bonuses (minimum 10)."""
        return max(10, BASE_MAX_HP + (self.vitality - BASE_STAT_VALUE) + self.bonus_max_hp)

    @property
    def melee_damage_bonus(self) -> int:
        """+1 melee damage per +3 Strength above baseline (or -1 per -4 below)."""
        delta = self.strength - BASE_STAT_VALUE
        if delta >= 0:
            return delta // 3
        return -((-delta) // 4)

    @property
    def ranged_damage_bonus(self) -> int:
        """+1 physical ranged damage per +3 Dexterity above baseline (or -1 per -4 below)."""
        delta = self.dexterity - BASE_STAT_VALUE
        if delta >= 0:
            return delta // 3
        return -((-delta) // 4)

    @property
    def knockback_multiplier(self) -> float:
        delta = self.strength - BASE_STAT_VALUE
        return max(0.75, min(1.45, 1.0 + delta * 0.03))

    @property
    def move_speed_multiplier(self) -> float:
        delta = self.dexterity - BASE_STAT_VALUE
        return max(0.75, min(1.50, 1.0 + delta * 0.015 + self.bonus_move_speed_pct))

    @property
    def attack_cooldown_multiplier(self) -> float:
        delta = self.dexterity - BASE_STAT_VALUE
        return max(0.65, min(1.25, 1.0 - delta * 0.015 - self.bonus_attack_speed_pct))

    @property
    def glancing_dodge_chance(self) -> float:
        delta = self.dexterity - BASE_STAT_VALUE
        return max(0.0, min(0.25, delta * 0.012))

    @property
    def spell_damage_bonus(self) -> int:
        """+1 staff spell damage per +3 Magic above baseline, plus innate Spell Focus / Ward Potency."""
        delta = self.magic - BASE_STAT_VALUE
        return max(0, delta // 3 + int(round(self.bonus_spell_focus_pct * 10.0)))

    @property
    def charge_regen_multiplier(self) -> float:
        """Higher Magic and innate Charge Refresh/Efficiency speed up passive staff charge refresh."""
        delta = self.magic - BASE_STAT_VALUE
        return max(0.70, min(2.20, 1.0 + delta * 0.03 + self.bonus_charge_refresh_pct))

    @property
    def magic_resist_flat(self) -> int:
        delta = self.magic - BASE_STAT_VALUE
        return max(0, delta // 6 + self.bonus_ward_flat)

    @property
    def regen_speed_multiplier(self) -> float:
        delta = self.vitality - BASE_STAT_VALUE
        return max(0.75, min(2.00, 1.0 + delta * 0.025 + self.bonus_regen_pct))

    def as_dict(self) -> dict[str, int]:
        return {
            "strength": self.strength,
            "dexterity": self.dexterity,
            "magic": self.magic,
            "vitality": self.vitality,
        }


def _apply_innate_item_stats(
    item,
    gear: dict[str, int],
    extras: dict[str, float],
) -> None:
    """Fold an equipped item's innate signature `stats` (e.g. `Starlight Edge: +2 Magic`, `Max HP: +6`, `Stride: +8%`) into live character stats."""
    stats_map = getattr(item, "stats", None)
    if not isinstance(stats_map, dict):
        return
    for raw_k, raw_v in stats_map.items():
        k = str(raw_k).strip().lower()
        v = str(raw_v).strip()
        if not v:
            continue
        # 1. Explicit core-stat mention inside the value (e.g., "Starlight Edge": "+2 Magic", "Arcane Edge": "+3 Magic")
        named_match = _NAMED_STAT_RE.search(v)
        if named_match:
            stat_k = named_match.group(2).lower()
            if stat_k in gear:
                gear[stat_k] += int(named_match.group(1))
            continue
        # 2. Numeric innate perks keyed by stat name
        num_match = _LEADING_INT_RE.search(v)
        if not num_match:
            continue
        val = int(num_match.group(1))
        if k in gear:
            gear[k] += val
        elif k == "max hp":
            extras["bonus_max_hp"] += val
        elif k == "stride":
            extras["bonus_move_speed_pct"] += val / 100.0
        elif k in ("swiftness", "quick-cast"):
            extras["bonus_attack_speed_pct"] += val / 100.0
        elif k in ("spell focus", "ward potency"):
            extras["bonus_spell_focus_pct"] += val / 100.0
        elif k in ("charge refresh", "charge efficiency"):
            extras["bonus_charge_refresh_pct"] += val / 100.0
        elif k in ("restorative grace", "sanctuary grace"):
            extras["bonus_regen_pct"] += val / 100.0
        elif k == "all wards":
            extras["bonus_ward_flat"] += val
        elif k in ("fire ward", "water ward", "shadow ward"):
            extras["elemental_ward_sum"] += val
        elif k == "block":
            extras["shield_block_reduction"] += abs(val)
        elif k == "armor" and str(getattr(item, "category", "") or "").lower() in ("shield", "offhand"):
            extras["shield_armor_bonus"] += abs(val)


def _effect_stat_deltas(effect) -> dict[str, int]:
    """Map an `ActiveSpellEffect` (buff or debuff) onto the 4 core character stats."""
    sid = str(getattr(effect, "spell_id", "") or "").lower()
    deltas: dict[str, int] = {}
    if "archmage_enrage" in sid:
        deltas["strength"] = 5
        deltas["dexterity"] = 2
    elif "enrage" in sid:
        deltas["strength"] = 3
        deltas["dexterity"] = 1
    elif "fervor" in sid:
        deltas["strength"] = 2
        deltas["magic"] = 2
    elif "archmage_haste" in sid:
        deltas["dexterity"] = 5
    elif "haste" in sid:
        deltas["dexterity"] = 3
    elif "slow" in sid:
        deltas["dexterity"] = -3
    elif "bless" in sid:
        deltas["magic"] = 2
        deltas["vitality"] = 2
    elif "regen" in sid:
        deltas["vitality"] = 2
    elif getattr(effect, "ward_element", ""):
        tier = max(1, int(getattr(effect, "ward_tier", 1)))
        deltas["magic"] = tier
    elif getattr(effect, "is_debuff", False):
        deltas["strength"] = -1
        deltas["dexterity"] = -1
    return deltas


def compute_character_stats(inventory=None, player_effects=None, allocated_stats=None) -> CharacterStats:
    """Compute live 4-stat snapshot from baseline + spent level-up points + equipped gear + active spells."""
    alloc = {k: 0 for k in STAT_KEYS}
    if isinstance(allocated_stats, dict):
        for k in STAT_KEYS:
            val = allocated_stats.get(k, 0)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                alloc[k] = max(0, int(val))
    gear = {k: 0 for k in STAT_KEYS}
    eff = {k: 0 for k in STAT_KEYS}
    extras: dict[str, float] = {
        "bonus_max_hp": 0.0,
        "bonus_move_speed_pct": 0.0,
        "bonus_attack_speed_pct": 0.0,
        "bonus_spell_focus_pct": 0.0,
        "bonus_charge_refresh_pct": 0.0,
        "bonus_regen_pct": 0.0,
        "bonus_ward_flat": 0.0,
        "elemental_ward_sum": 0.0,
        "shield_block_reduction": 0.0,
        "shield_armor_bonus": 0.0,
    }

    if inventory is not None:
        for bag in getattr(inventory, "bags", ()):
            for item in getattr(bag, "slots", ()):
                if item is None or not getattr(item, "equipped", False):
                    continue
                _apply_innate_item_stats(item, gear, extras)
                for afx in getattr(item, "affixes", ()) or ():
                    if isinstance(afx, dict):
                        stat_k = str(afx.get("stat", "")).lower().strip()
                        val = int(afx.get("value", 0))
                        if stat_k in gear:
                            gear[stat_k] += val
                        elif stat_k == "max_hp":
                            extras["bonus_max_hp"] += val
                        elif stat_k in ("fire_ward", "water_ward", "shadow_ward"):
                            extras["elemental_ward_sum"] += val

    if player_effects is not None:
        for active_eff in player_effects.active_list():
            for stat_k, delta in _effect_stat_deltas(active_eff).items():
                if stat_k in eff:
                    eff[stat_k] += delta

    elem_sum = int(extras["elemental_ward_sum"])
    total_ward_flat = int(extras["bonus_ward_flat"]) + (max(1, elem_sum // 2) if elem_sum > 0 else 0)

    return CharacterStats(
        strength=max(1, BASE_STAT_VALUE + alloc["strength"] + gear["strength"] + eff["strength"]),
        dexterity=max(1, BASE_STAT_VALUE + alloc["dexterity"] + gear["dexterity"] + eff["dexterity"]),
        magic=max(1, BASE_STAT_VALUE + alloc["magic"] + gear["magic"] + eff["magic"]),
        vitality=max(1, BASE_STAT_VALUE + alloc["vitality"] + gear["vitality"] + eff["vitality"]),
        allocated_bonuses=alloc,
        gear_bonuses=gear,
        effect_bonuses=eff,
        bonus_max_hp=int(extras["bonus_max_hp"]),
        bonus_move_speed_pct=float(extras["bonus_move_speed_pct"]),
        bonus_attack_speed_pct=float(extras["bonus_attack_speed_pct"]),
        bonus_spell_focus_pct=float(extras["bonus_spell_focus_pct"]),
        bonus_charge_refresh_pct=float(extras["bonus_charge_refresh_pct"]),
        bonus_regen_pct=float(extras["bonus_regen_pct"]),
        bonus_ward_flat=total_ward_flat,
        shield_block_reduction=int(extras["shield_block_reduction"]),
        shield_armor_bonus=int(extras["shield_armor_bonus"]),
    )
