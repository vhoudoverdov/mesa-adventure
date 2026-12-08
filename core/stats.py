"""Diablo-inspired 4-stat character state (`Strength`, `Dexterity`, `Magic`, `Vitality`).

No XP/leveling required: stats start at a flat baseline (10 each) and are dynamically
shaped by equipped item affixes and active buffs/debuffs (`PlayerEffectManager`), directly
governing melee damage, swing/movement crispness, spell/charge power, and Max HP.
"""
from __future__ import annotations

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


@dataclass(frozen=True)
class CharacterStats:
    """Computed live 4-stat snapshot for the player from baseline + equipped gear + buffs/debuffs."""

    strength: int = BASE_STAT_VALUE
    dexterity: int = BASE_STAT_VALUE
    magic: int = BASE_STAT_VALUE
    vitality: int = BASE_STAT_VALUE
    gear_bonuses: dict[str, int] = field(default_factory=lambda: {k: 0 for k in STAT_KEYS})
    effect_bonuses: dict[str, int] = field(default_factory=lambda: {k: 0 for k in STAT_KEYS})

    @property
    def max_hp(self) -> int:
        """Each point of Vitality above/below 10 shifts Max HP by 1 (minimum 10)."""
        return max(10, BASE_MAX_HP + (self.vitality - BASE_STAT_VALUE))

    @property
    def melee_damage_bonus(self) -> int:
        """+1 melee damage per +3 Strength above baseline (or -1 per -4 below)."""
        delta = self.strength - BASE_STAT_VALUE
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
        return max(0.75, min(1.35, 1.0 + delta * 0.015))

    @property
    def attack_cooldown_multiplier(self) -> float:
        delta = self.dexterity - BASE_STAT_VALUE
        return max(0.72, min(1.25, 1.0 - delta * 0.015))

    @property
    def glancing_dodge_chance(self) -> float:
        delta = self.dexterity - BASE_STAT_VALUE
        return max(0.0, min(0.25, delta * 0.012))

    @property
    def spell_damage_bonus(self) -> int:
        """+1 staff spell damage per +3 Magic above baseline."""
        delta = self.magic - BASE_STAT_VALUE
        return max(0, delta // 3)

    @property
    def charge_regen_multiplier(self) -> float:
        """Higher Magic speeds up passive staff charge refresh."""
        delta = self.magic - BASE_STAT_VALUE
        return max(0.70, min(1.80, 1.0 + delta * 0.03))

    @property
    def magic_resist_flat(self) -> int:
        delta = self.magic - BASE_STAT_VALUE
        return max(0, delta // 6)

    @property
    def regen_speed_multiplier(self) -> float:
        delta = self.vitality - BASE_STAT_VALUE
        return max(0.75, min(1.60, 1.0 + delta * 0.025))

    def as_dict(self) -> dict[str, int]:
        return {
            "strength": self.strength,
            "dexterity": self.dexterity,
            "magic": self.magic,
            "vitality": self.vitality,
        }


def _effect_stat_deltas(effect) -> dict[str, int]:
    """Map an `ActiveSpellEffect` (buff or debuff) onto the 4 core character stats."""
    sid = str(getattr(effect, "spell_id", "") or "").lower()
    deltas: dict[str, int] = {}
    if "enrage" in sid:
        deltas["strength"] = 3
        deltas["dexterity"] = 1
    elif "fervor" in sid:
        deltas["strength"] = 2
        deltas["magic"] = 2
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


def compute_character_stats(inventory=None, player_effects=None) -> CharacterStats:
    """Compute live 4-stat snapshot from equipped `InventoryItem.affixes` and active `PlayerEffectManager` spells."""
    gear = {k: 0 for k in STAT_KEYS}
    eff = {k: 0 for k in STAT_KEYS}

    if inventory is not None:
        for bag in getattr(inventory, "bags", ()):
            for item in getattr(bag, "slots", ()):
                if item is None or not getattr(item, "equipped", False):
                    continue
                for afx in getattr(item, "affixes", ()) or ():
                    if isinstance(afx, dict):
                        stat_k = str(afx.get("stat", "")).lower().strip()
                        val = int(afx.get("value", 0))
                        if stat_k in gear:
                            gear[stat_k] += val

    if player_effects is not None:
        for active_eff in player_effects.active_list():
            for stat_k, delta in _effect_stat_deltas(active_eff).items():
                if stat_k in eff:
                    eff[stat_k] += delta

    return CharacterStats(
        strength=max(1, BASE_STAT_VALUE + gear["strength"] + eff["strength"]),
        dexterity=max(1, BASE_STAT_VALUE + gear["dexterity"] + eff["dexterity"]),
        magic=max(1, BASE_STAT_VALUE + gear["magic"] + eff["magic"]),
        vitality=max(1, BASE_STAT_VALUE + gear["vitality"] + eff["vitality"]),
        gear_bonuses=gear,
        effect_bonuses=eff,
    )
