"""Beneficial spell target selection and ally-application helpers.

Used when the player right-clicks a charged item (in Inventory or Equipment) or taps RMB with
an equipped charged mace whose beneficial spell can target others (e.g. Bless, Heal, Regen,
Haste, Enrage, Fervor, Elemental Wards). Keeps targeting validation, screen-space candidate
picking, and Monster/Companion effect application pure and headless-testable.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass(slots=True)
class PendingSpellTarget:
    """State representing a beneficial spell awaiting the player's target click."""

    source_kind: str          # "inventory_slot" | "equipped_mace"
    slot_idx: int | None      # Inventory bag slot index when source_kind == "inventory_slot"
    spell_id: str
    spell_name: str
    item_name: str
    cast_range: float = 16.0


def spell_requires_target_selection(spell) -> bool:
    """Return True if invoking `spell` should enter target-selection cursor mode.

    Beneficial spells with `target_type` in `('self_or_allies', 'allies', 'any')` let the player
    choose a target (themselves, their hired mercenary, a summoned companion, or—for `any` wards—
    any valid target). Self-only (`self`), party-wide (`all_allies`), summon, unwind, and offensive
    spells do not enter single-target beneficial selection mode.
    """
    if spell is None:
        return False
    eff = str(getattr(spell, "effect_type", "damage") or "damage").lower()
    if eff not in ("healing", "buff", "regen"):
        return False
    if not bool(getattr(spell, "is_restorative", False)):
        return False
    tgt = str(getattr(spell, "target_type", "self") or "self").lower()
    return tgt in ("self_or_allies", "allies", "any")


def is_valid_beneficial_target(
    spell,
    target,
    *,
    player_pos: tuple[float, float, float] | None = None,
    max_range: float | None = None,
) -> tuple[bool, str]:
    """Validate whether `target` (`"player"` or a `Monster`) is a legal target for `spell`."""
    if spell is None or target is None:
        return False, "No valid target selected."
    if target == "player":
        return True, ""

    if not bool(getattr(target, "alive", False)) or bool(getattr(target, "removed", False)):
        return False, f"{getattr(target, 'name', 'Target')} is no longer alive."
    if not bool(getattr(target, "is_spell_targetable", True)):
        return False, f"{getattr(target, 'name', 'Target')} cannot be targeted by spells."

    tgt_type = str(getattr(spell, "target_type", "self") or "self").lower()
    is_ally = bool(getattr(target, "is_player_ally", False))
    if tgt_type in ("self_or_allies", "allies") and not is_ally:
        return False, f"{spell.name} can only be cast on yourself or an allied companion."
    if tgt_type == "self":
        return False, f"{spell.name} can only be cast on yourself."

    if player_pos is not None:
        limit = float(max_range) if max_range is not None else max(16.0, float(getattr(spell, "cast_range", 16.0) or 16.0))
        dx = float(getattr(target, "x", 0.0)) - float(player_pos[0])
        dy = float(getattr(target, "y", 0.0)) - float(player_pos[1])
        dz = float(getattr(target, "z", 0.0)) - float(player_pos[2])
        if math.sqrt(dx * dx + dy * dy + dz * dz) > limit:
            return False, f"{getattr(target, 'name', 'Target')} is out of range for {spell.name}."
    return True, ""


def apply_beneficial_spell_to_monster(
    spell,
    target,
    *,
    rng: random.Random | None = None,
) -> tuple[str, str]:
    """Apply a beneficial spell (`healing`, `regen`, `buff`, `ward`) to a Monster/Companion.

    Returns `(event_kind, detail_note)` where `event_kind` is `"heal"` or `"buff"`.
    """
    eff = str(getattr(spell, "effect_type", "buff") or "buff").lower()
    sp_id = str(getattr(spell, "id", "") or "").lower()
    dur = float(getattr(spell, "buff_duration", 60.0) or 60.0)

    if eff == "healing":
        heal_amt = (
            spell.roll_healing(rng=rng)
            if hasattr(spell, "roll_healing")
            else max(1, int(getattr(spell, "healing_max", 6)))
        )
        gained = target.apply_heal(heal_amt) if hasattr(target, "apply_heal") else 0
        return "heal", f"+{gained} HP"

    if eff == "regen" or "regen" in sp_id:
        tick_hp = max(1, int(getattr(spell, "regen_tick_hp", 1) or 1))
        tick_int = max(0.5, float(getattr(spell, "regen_tick_interval", 4.0) or 4.0))
        if hasattr(target, "apply_regen"):
            target.apply_regen(duration=dur, tick_hp=tick_hp, tick_interval=tick_int)
        return "buff", ""

    if "bless" in sp_id:
        dmg_b = max(1, int(getattr(spell, "damage_bonus", 1) or 1))
        spd_m = max(1.0, float(getattr(spell, "speed_multiplier", 1.15) or 1.15))
        if hasattr(target, "apply_bless"):
            target.apply_bless(duration=dur, damage_bonus=dmg_b, speed_multiplier=spd_m)
        return "buff", ""

    if "haste" in sp_id:
        spd_m = max(1.0, float(getattr(spell, "speed_multiplier", 1.45) or 1.45))
        if hasattr(target, "apply_haste"):
            target.apply_haste(duration=dur, speed_multiplier=spd_m)
        return "buff", ""

    if "enrage" in sp_id:
        dmg_b = max(1, int(getattr(spell, "damage_bonus", 2) or 2))
        spd_m = max(1.0, float(getattr(spell, "speed_multiplier", 1.35) or 1.35))
        if hasattr(target, "apply_enrage"):
            target.apply_enrage(duration=dur, damage_bonus=dmg_b, speed_multiplier=spd_m)
        return "buff", ""

    if "fervor" in sp_id:
        if hasattr(target, "apply_fervor"):
            target.apply_fervor(duration=dur)
        return "buff", ""

    ward_el = str(getattr(spell, "ward_element", "") or "").lower()
    if ward_el == "fire" or "ward_fire" in sp_id:
        if hasattr(target, "apply_fire_ward"):
            target.apply_fire_ward(duration=dur)
        return "buff", ""
    if ward_el == "water" or "ward_water" in sp_id:
        if hasattr(target, "apply_water_ward"):
            target.apply_water_ward(duration=dur)
        return "buff", ""
    if ward_el == "shadow" or "ward_shadow" in sp_id:
        if hasattr(target, "apply_shadow_ward"):
            target.apply_shadow_ward(duration=dur)
        return "buff", ""

    # Fallback: treat unknown beneficial buff as a bless-style buff
    if hasattr(target, "apply_bless"):
        target.apply_bless(duration=dur)
    return "buff", ""


def apply_slow_to_monster(spell, target) -> bool:
    """Apply a slowing hex (Adept's Slow) to a Monster/Companion; returns False if it can't be slowed."""
    if target is None or not hasattr(target, "apply_slow"):
        return False
    return bool(
        target.apply_slow(
            duration=float(getattr(spell, "buff_duration", 5.0) or 5.0),
            speed_multiplier=float(getattr(spell, "speed_multiplier", 0.5) or 0.5),
        )
    )


def pick_screen_target(
    candidates: list[tuple[object, float, float, float, float, float]],
    mx: float,
    my: float,
) -> object | None:
    """Pick the closest-to-camera candidate whose projected screen box contains `(mx, my)`.

    Each candidate is `(target_obj, cx, bot_y, top_y, half_w, depth)` in Ursina `camera.ui`
    coordinates (where `depth > 0` is distance from camera).
    """
    best_target = None
    best_depth = float("inf")
    for target_obj, cx, bot_y, top_y, half_w, depth in candidates:
        y0 = min(bot_y, top_y) - 0.015
        y1 = max(bot_y, top_y) + 0.025
        hw = max(0.032, float(half_w))
        if (cx - hw) <= mx <= (cx + hw) and y0 <= my <= y1:
            if depth < best_depth:
                best_depth = depth
                best_target = target_obj
    return best_target
