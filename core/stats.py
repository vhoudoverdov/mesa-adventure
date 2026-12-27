"""Diablo-inspired 4-stat character state (`Strength`, `Dexterity`, `Magic`, `Vitality`).

Stats start at a flat baseline (10 each) and are dynamically
shaped by equipped item affixes and active buffs/debuffs (`PlayerEffectManager`), directly
governing melee damage, swing/movement crispness, spell/charge power, and Max HP.
"""
from __future__ import annotations

import math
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

# --- Level-up point scaling -------------------------------------------------------------
# Spent stat points (max 98 by level 99) follow concave "1 - exp(-n/k)" curves: early points
# count for a little more, later ones for less, and every effect has a hard ceiling that
# stays well below what gear and buffs can add. Gear/buff stat points keep their own flat
# per-point formulas below, so items always stack on top of level-up points.
ALLOC_MAX_HP = (120.0, 100.0)            # (ceiling, k): ~+11 @10, +31 @30, +75 @98
ALLOC_DAMAGE = (12.0, 60.0)              # melee / ranged / spell flat damage: +2 @10, +5 @30, +10 @98
# Movement speed is a late-game reward: Vitality is for Max HP. Spent VIT only starts adding speed
# past `MOVE_SPEED_VIT_THRESHOLD` points (~level 40), reaching ~+3.7% at 98 points.
ALLOC_MOVE_SPEED = (0.06, 60.0)
MOVE_SPEED_VIT_THRESHOLD = 40
# Speed grows very slowly: gear/buff DEX gives +0.1% movement and -0.25% cooldown per point, "Stride" and
# "Swiftness" rolls are tiny, and both totals are capped.
DEX_MOVE_SPEED_PER_POINT = 0.001
MOVE_SPEED_CAP = 1.20
DEX_COOLDOWN_PER_POINT = 0.0025
COOLDOWN_FLOOR = 0.75                    # fastest possible: attacks every 75% of the weapon's cooldown
ALLOC_ATTACK_SPEED = (0.06, 55.0)        # cooldown -1% @10, -3% @30, -5% @98
ALLOC_CHARGE_REFRESH = (0.20, 55.0)      # staff recharge +3% @10, +9% @30, +17% @98

# --- Utility bonuses ----------------------------------------------------------------------------
# Totals from all gear, gems, sets and buffs are capped so stacking them can't run away. Listed
# Charge Refresh / Coin Find percentages apply in full; Spell Focus is a rating, not a percentage.
SPELL_FOCUS_PCT_PER_DAMAGE: int = 15     # +1 spell damage per full 15 Spell Focus
SPELL_FOCUS_DAMAGE_CAP: int = 8
CHARGE_REFRESH_BONUS_CAP: float = 0.60
COIN_FIND_BONUS_CAP: float = 0.60


def spell_focus_damage(total_fraction: float) -> int:
    """Flat spell damage granted by summed Spell Focus, stored as points / 100 (0.30 = 30 Spell Focus)."""
    pct = int(round(total_fraction * 100.0))
    return max(0, min(SPELL_FOCUS_DAMAGE_CAP, pct // SPELL_FOCUS_PCT_PER_DAMAGE))


def effective_utility_bonus(total_fraction: float, cap: float) -> float:
    """A summed Charge Refresh / Coin Find fraction, held between zero and `cap`."""
    return max(0.0, min(cap, total_fraction))


def alloc_curve(points: int, params: tuple[float, float]) -> float:
    """Diminishing-returns value of `points` spent in one stat for a `(ceiling, k)` curve."""
    n = max(0, int(points))
    ceiling, k = params
    return ceiling * (1.0 - math.exp(-n / k))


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
    bonus_resist_all: int = 0       # vs every non-physical hit
    fire_resist: int = 0            # vs that damage type only
    water_resist: int = 0
    shadow_resist: int = 0
    shield_block_reduction: int = 0
    shield_armor_bonus: int = 0
    armor_rating: int = 0
    spell_cooldown_mult: float = 1.0   # Alchemy potions: < 1 shortens staff/wand spell cooldowns
    coin_find_pct: float = 0.0         # Bonus gold/coin find fraction (0.25 = +25% coins dropped)
    active_sets: tuple[tuple[str, int], ...] = ()  # ((set_id, equipped_piece_count), ...)

    def _non_alloc_delta(self, key: str) -> int:
        """Stat offset from baseline caused by gear and buffs only (spent level-up points excluded)."""
        return getattr(self, key) - BASE_STAT_VALUE - int(self.allocated_bonuses.get(key, 0))

    def _alloc(self, key: str, params: tuple[float, float]) -> float:
        return alloc_curve(self.allocated_bonuses.get(key, 0), params)

    @property
    def max_hp(self) -> int:
        """Gear/buff Vitality shifts Max HP 1:1; spent Vitality points follow `ALLOC_MAX_HP`; plus innate/affix Max HP (minimum 10)."""
        hp = BASE_MAX_HP + self._non_alloc_delta("vitality") + int(round(self._alloc("vitality", ALLOC_MAX_HP)))
        return max(10, hp + self.bonus_max_hp)

    @property
    def melee_damage_bonus(self) -> int:
        """Gear/buff STR: +1 per +3 (or -1 per -4 below). Spent STR points follow `ALLOC_DAMAGE`."""
        delta = self._non_alloc_delta("strength")
        legacy = delta // 3 if delta >= 0 else -((-delta) // 4)
        return legacy + int(round(self._alloc("strength", ALLOC_DAMAGE)))

    @property
    def ranged_damage_bonus(self) -> int:
        """Gear/buff DEX: +1 per +3 (or -1 per -4 below). Spent DEX points follow `ALLOC_DAMAGE`."""
        delta = self._non_alloc_delta("dexterity")
        legacy = delta // 3 if delta >= 0 else -((-delta) // 4)
        return legacy + int(round(self._alloc("dexterity", ALLOC_DAMAGE)))

    @property
    def finesse_damage_bonus(self) -> int:
        """Light/dual-wield/thrusting melee blades scale off whichever of STR or DEX yields the stronger edge."""
        return max(self.melee_damage_bonus, self.ranged_damage_bonus)

    def physical_armor_mitigation(self, dmg_in: int) -> int:
        """Diminishing physical damage shaved by total equipped Armor rating (caps at 35% of hit, never reduces to 0)."""
        if self.armor_rating <= 0 or dmg_in <= 1:
            return 0
        frac = (self.armor_rating / (self.armor_rating + 40.0)) * 0.35
        return max(0, min(dmg_in - 1, int(round(dmg_in * frac))))

    def glancing_dodge_reduction(self, dmg_in: int) -> int:
        """Damage shaved on a successful Glancing Dodge: 1 HP on light hits, scaling to ~30% + DEX tier on heavy end-game blows."""
        if dmg_in <= 1:
            return 0
        dex_bonus = max(0, self._non_alloc_delta("dexterity") // 12)
        scaled = max(1, int(round(dmg_in * 0.30)) + dex_bonus)
        return min(dmg_in - 1, scaled)

    @property
    def knockback_multiplier(self) -> float:
        delta = self._non_alloc_delta("strength")
        return max(0.75, min(1.45, 1.0 + delta * 0.03))

    @property
    def move_speed_multiplier(self) -> float:
        delta = self._non_alloc_delta("dexterity")  # haste buffs / DEX gear
        vit_pts = max(0, int(self.allocated_bonuses.get("vitality", 0)) - MOVE_SPEED_VIT_THRESHOLD)
        vit = alloc_curve(vit_pts, ALLOC_MOVE_SPEED)
        return max(0.75, min(MOVE_SPEED_CAP, 1.0 + delta * DEX_MOVE_SPEED_PER_POINT + vit + self.bonus_move_speed_pct))

    @property
    def attack_cooldown_multiplier(self) -> float:
        delta = self._non_alloc_delta("dexterity")
        dex = self._alloc("dexterity", ALLOC_ATTACK_SPEED)
        return max(COOLDOWN_FLOOR, min(1.25, 1.0 - delta * DEX_COOLDOWN_PER_POINT - dex - self.bonus_attack_speed_pct))

    @property
    def glancing_dodge_chance(self) -> float:
        delta = self._non_alloc_delta("dexterity")
        return max(0.0, min(0.25, delta * 0.012))

    @property
    def spell_damage_bonus(self) -> int:
        """Gear/buff MAG: +1 per +3; spent MAG points follow `ALLOC_DAMAGE`; plus innate Spell Focus / Ward Potency."""
        delta = self._non_alloc_delta("magic")
        legacy = delta // 3 + spell_focus_damage(self.bonus_spell_focus_pct)
        return max(0, legacy + int(round(self._alloc("magic", ALLOC_DAMAGE))))

    @property
    def charge_regen_multiplier(self) -> float:
        """Higher Magic, innate Charge Refresh, and Astral Tides speed up passive staff charge refresh."""
        from core.astral import active_astral

        delta = self._non_alloc_delta("magic")
        mag = self._alloc("magic", ALLOC_CHARGE_REFRESH)
        ast = active_astral()
        astral_mult = ast.charge_refresh_mult() if ast is not None else 1.0
        return max(0.70, min(2.20, (1.0 + delta * 0.03 + mag + effective_utility_bonus(self.bonus_charge_refresh_pct, CHARGE_REFRESH_BONUS_CAP)) * astral_mult))

    @property
    def magic_resist_flat(self) -> int:
        delta = self._non_alloc_delta("magic")
        return max(0, delta // 6 + self.bonus_resist_all)

    def resist_against(self, damage_type: str) -> int:
        """Flat damage removed from a non-physical hit: the general resist plus this type's own resistance."""
        own = {"fire": self.fire_resist, "water": self.water_resist, "shadow": self.shadow_resist}
        return self.magic_resist_flat + own.get(str(damage_type or "").strip().lower(), 0)

    @property
    def regen_speed_multiplier(self) -> float:
        delta = self._non_alloc_delta("vitality")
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
        elif k == "all resistances":
            extras["bonus_resist_all"] += val
        elif k == "coin find":
            extras["coin_find_pct"] += val / 100.0
        elif k in ("fire resistance", "water resistance", "shadow resistance"):
            extras[f"{k.split()[0]}_resist"] += val
        elif k == "block":
            extras["shield_block_reduction"] += abs(val)
        elif k == "armor":
            cat_l = str(getattr(item, "category", "") or "").lower()
            if cat_l in ("armor", "shield", "offhand", "weapon"):  # guard-heavy maces roll `Armor` too
                extras["armor_rating"] += abs(val)
            if cat_l in ("shield", "offhand"):
                extras["shield_armor_bonus"] += abs(val)


def _effect_stat_deltas(effect) -> dict[str, int]:
    """Map an `ActiveSpellEffect` (buff or debuff) onto the 4 core character stats."""
    sid = str(getattr(effect, "spell_id", "") or "").lower()
    deltas: dict[str, int] = {}
    if getattr(effect, "is_potion", False) or getattr(effect, "stat_deltas", None):
        return {k: int(v) for k, v in (getattr(effect, "stat_deltas", None) or {}).items()}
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
        "bonus_resist_all": 0.0,
        "fire_resist": 0.0,
        "water_resist": 0.0,
        "shadow_resist": 0.0,
        "shield_block_reduction": 0.0,
        "shield_armor_bonus": 0.0,
        "armor_rating": 0.0,
        "coin_find_pct": 0.0,
    }

    active_sets_list: list[tuple[str, int]] = []
    if inventory is not None:
        from assets.items.gem_catalog import GEM_CATALOG
        from core.item_sets import active_set_bonuses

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
                            extras[f"{stat_k.split('_')[0]}_resist"] += val
                        elif stat_k == "coin_find":
                            extras["coin_find_pct"] += val / 100.0
                        elif stat_k == "charge_refresh":
                            extras["bonus_charge_refresh_pct"] += val / 100.0
                for gid in getattr(item, "socketed_gems", ()) or ():
                    gem = GEM_CATALOG.get(str(gid))
                    if gem is None:
                        continue
                    bonuses = gem.gem_bonuses
                    for sk in STAT_KEYS:
                        if sk in bonuses:
                            gear[sk] += int(bonuses[sk])
                    if "max_hp" in bonuses:
                        extras["bonus_max_hp"] += int(bonuses["max_hp"])
                    if "armor" in bonuses:
                        extras["armor_rating"] += int(bonuses["armor"])
                    if "resist_all" in bonuses:
                        extras["bonus_resist_all"] += int(bonuses["resist_all"])
                    if "attack_speed_pct" in bonuses:
                        extras["bonus_attack_speed_pct"] += float(bonuses["attack_speed_pct"])
                    if "spell_focus_pct" in bonuses:
                        extras["bonus_spell_focus_pct"] += float(bonuses["spell_focus_pct"])
                    if "charge_refresh_pct" in bonuses:
                        extras["bonus_charge_refresh_pct"] += float(bonuses["charge_refresh_pct"])
                    if "regen_pct" in bonuses:
                        extras["bonus_regen_pct"] += float(bonuses["regen_pct"])
                    if "coin_find_pct" in bonuses:
                        extras["coin_find_pct"] += float(bonuses["coin_find_pct"])

        for set_spec, piece_count, unlocked_tiers in active_set_bonuses(inventory):
            active_sets_list.append((set_spec.id, piece_count))
            for tier in unlocked_tiers:
                gear["strength"] += tier.strength
                gear["dexterity"] += tier.dexterity
                gear["magic"] += tier.magic
                gear["vitality"] += tier.vitality
                extras["bonus_max_hp"] += tier.max_hp
                extras["armor_rating"] += tier.armor
                extras["bonus_resist_all"] += tier.resist_all
                extras["bonus_move_speed_pct"] += tier.move_speed_pct
                extras["bonus_attack_speed_pct"] += tier.attack_speed_pct
                extras["bonus_regen_pct"] += tier.regen_pct
                extras["coin_find_pct"] += tier.coin_find_pct

    spell_cd_mult = 1.0
    if player_effects is not None:
        for active_eff in player_effects.active_list():
            for stat_k, delta in _effect_stat_deltas(active_eff).items():
                if stat_k in eff:
                    eff[stat_k] += delta
            if getattr(active_eff, "is_potion", False):
                extras["bonus_spell_focus_pct"] += float(getattr(active_eff, "spell_focus_pct", 0.0))
                extras["bonus_charge_refresh_pct"] += float(getattr(active_eff, "charge_refresh_pct", 0.0))
                spell_cd_mult *= float(getattr(active_eff, "spell_cd_mult", 1.0))
        if getattr(player_effects, "is_morphed", False):
            # Morphed forms wield no weapons or shields; Werebear uses forearm blocking instead.
            extras["shield_block_reduction"] = float(getattr(player_effects, "morph_block_reduction", 0))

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
        bonus_resist_all=int(extras["bonus_resist_all"]),
        fire_resist=int(extras["fire_resist"]),
        water_resist=int(extras["water_resist"]),
        shadow_resist=int(extras["shadow_resist"]),
        shield_block_reduction=int(extras["shield_block_reduction"]),
        shield_armor_bonus=int(extras["shield_armor_bonus"]),
        armor_rating=int(extras["armor_rating"]),
        spell_cooldown_mult=max(0.4, min(1.6, spell_cd_mult)),
        coin_find_pct=effective_utility_bonus(float(extras["coin_find_pct"]), COIN_FIND_BONUS_CAP),
        active_sets=tuple(active_sets_list),
    )
