"""Beneficial spell target selection and ally-application helpers.

Used when the player right-clicks a charged item (in Inventory or Equipment) or a spell on the
action bar whose beneficial spell can target others (e.g. Bless, Heal, Regen,
Haste, Enrage, Fervor, Elemental Wards). Keeps targeting validation, screen-space candidate
picking, and Monster/Companion effect application pure and headless-testable.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass(slots=True)
class GroundTarget:
    """World-space ground point clicked for ground-targeted spells (e.g. Totems)."""

    x: float
    y: float
    z: float


@dataclass(slots=True)
class PendingSpellTarget:
    """State representing a beneficial spell awaiting the player's target click."""

    source_kind: str          # "inventory_slot" | "action_bar"
    slot_idx: int | None      # Inventory bag slot index when source_kind == "inventory_slot"
    spell_id: str
    spell_name: str
    item_name: str
    cast_range: float = 16.0


def spell_requires_target_selection(spell) -> bool:
    """Return True if invoking `spell` should enter target-selection cursor mode.

    Beneficial spells with `target_type` in `('self_or_allies', 'allies', 'any')` let the player
    choose a target (themselves, their hired mercenary or a summoned companion; Dispel alone may
    also pick a foe). Self-only (`self`), party-wide (`all_allies`), summon, unwind, and offensive
    spells do not enter single-target beneficial selection mode.
    """
    if spell is None:
        return False
    eff = str(getattr(spell, "effect_type", "damage") or "damage").lower()
    if eff == "dispel":  # Apprentice's Dispel: pick a foe to strip or a friend (or yourself) to cleanse
        return True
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
    caster: object = "player",
) -> tuple[bool, str]:
    """Validate whether `target` (`"player"` or a `Monster`) is a legal target for `spell`.

    `caster` defaults to `"player"`, but may also be a `Monster` (companion/merc/summon or a
    hostile monster). Friendly casters can target `"player"` or any `is_player_ally` companion;
    hostile casters can target themselves or other non-ally, combat-capable monsters (hostile
    targets with reference to the player), never `"player"` or player allies.
    """
    if spell is None or target is None:
        return False, "No valid target selected."

    tgt_type = str(getattr(spell, "target_type", "self") or "self").lower()
    is_dispel = str(getattr(spell, "effect_type", "") or "").lower() == "dispel"
    caster_is_party = (caster == "player") or bool(getattr(caster, "is_player_ally", False))
    origin_pos = player_pos
    if origin_pos is None and caster != "player" and hasattr(caster, "x"):
        origin_pos = (
            float(getattr(caster, "x", 0.0)),
            float(getattr(caster, "y", 0.0)),
            float(getattr(caster, "z", 0.0)),
        )

    if target == "player":
        if not caster_is_party and not is_dispel:
            return False, f"{spell.name} can only be cast on yourself or an allied companion."
        if tgt_type == "self" and caster != "player":
            return False, f"{spell.name} can only be cast on yourself."
        if caster != "player" and player_pos is not None and hasattr(caster, "x"):
            limit = float(max_range) if max_range is not None else max(16.0, float(getattr(spell, "cast_range", 16.0) or 16.0))
            dx = float(player_pos[0]) - float(getattr(caster, "x", 0.0))
            dy = float(player_pos[1]) - float(getattr(caster, "y", 0.0))
            dz = float(player_pos[2]) - float(getattr(caster, "z", 0.0))
            if math.sqrt(dx * dx + dy * dy + dz * dz) > limit:
                return False, f"Target is out of range for {spell.name}."
        return True, ""

    if not bool(getattr(target, "alive", False)) or bool(getattr(target, "removed", False)):
        return False, f"{getattr(target, 'name', 'Target')} is no longer alive."
    if not bool(getattr(target, "is_spell_targetable", True)):
        return False, f"{getattr(target, 'name', 'Target')} cannot be targeted by spells."

    if tgt_type == "self":
        if target is not caster:
            return False, f"{spell.name} can only be cast on yourself."
    else:
        target_is_party = bool(getattr(target, "is_player_ally", False))
        if caster_is_party:
            same_side = target_is_party
        else:
            same_side = (target is caster) or (not target_is_party and not bool(getattr(target, "never_engages", False)))
        # "any" covers wards and Dispel: only Dispel may be aimed at a foe, a ward never strengthens one.
        if (tgt_type in ("self_or_allies", "allies") or (tgt_type == "any" and not is_dispel)) and not same_side:
            return False, f"{spell.name} can only be cast on yourself or an allied companion."

    if origin_pos is not None:
        limit = float(max_range) if max_range is not None else max(16.0, float(getattr(spell, "cast_range", 16.0) or 16.0))
        dx = float(getattr(target, "x", 0.0)) - float(origin_pos[0])
        dy = float(getattr(target, "y", 0.0)) - float(origin_pos[1])
        dz = float(getattr(target, "z", 0.0)) - float(origin_pos[2])
        if math.sqrt(dx * dx + dy * dy + dz * dz) > limit:
            return False, f"{getattr(target, 'name', 'Target')} is out of range for {spell.name}."
    return True, ""


def is_valid_hostile_spell_target(
    spell,
    target,
    *,
    caster: object = "player",
) -> tuple[bool, str]:
    """Validate whether `target` (`"player"` or a `Monster`) is a legal target for an offensive or dispel `spell`.

    Mirrors `is_valid_beneficial_target` for hostile casting in both directions:
    - Party casters (`"player"` or an `is_player_ally` companion/mercenary/charmed monster) may target
      living, spell-targetable non-allies (never `"player"`, another party ally, or a door).
    - Hostile casters (non-ally monsters) may target `"player"` (except with Charm) or living,
      spell-targetable party allies (never other hostiles or neutral critters).
    Also enforces `archmage_stop`/`adept_slow` non-combatant exclusions, status immunities, Charm
    restrictions (hostile casters can only charm summoned allies), and `archmage_smite`'s undead filter.
    """
    if spell is None:
        return False, "no spell bound to weapon."
    if target is None:
        return False, "no valid target selected."

    tgt_type = str(getattr(spell, "target_type", "enemy") or "enemy").lower()
    eff_type = str(getattr(spell, "effect_type", "") or "").lower()
    sp_id = str(getattr(spell, "id", "") or "").lower()
    is_dispel = eff_type == "dispel"
    if tgt_type != "enemy" and not is_dispel:
        return False, f"{spell.name} is not an offensive spell."

    caster_is_party = (caster == "player") or bool(getattr(caster, "is_player_ally", False))

    from core.status_effects import charm_block_reason, is_status_immune, status_kind

    sk = status_kind(spell)

    if target == "player":
        if caster_is_party:
            return False, f"{spell.name} cannot target yourself."
        if sk == "charm":
            return False, f"{spell.name} cannot charm the player."
        return True, ""

    if hasattr(target, "is_open") and hasattr(target, "is_locked"):
        return False, f"{spell.name} cannot target a door."
    if not bool(getattr(target, "alive", False)) or bool(getattr(target, "removed", False)):
        return False, f"{getattr(target, 'name', 'Target')} is no longer alive."
    target_is_party = bool(getattr(target, "is_player_ally", False))
    if caster_is_party:
        if target_is_party:
            return False, f"{spell.name} cannot target an allied companion."
    else:
        if not target_is_party:
            return False, f"{spell.name} can only target the player or an allied companion."
    if not bool(getattr(target, "is_spell_targetable", True)):
        return False, f"{getattr(target, 'name', 'Target')} cannot be targeted by spells."
    if sp_id in ("archmage_stop", "adept_slow") and bool(getattr(target, "never_engages", False)):
        return False, f"{getattr(target, 'name', 'Target')} cannot be targeted by {spell.name}."

    if sk in ("poison", "frailty", "silence", "sleep", "dread", "charm"):
        if is_status_immune(target, sk):
            return False, f"{getattr(target, 'name', 'Target')} is immune to {spell.name}."
        if sk == "charm":
            if not caster_is_party and not bool(getattr(target, "is_summoned", False)):
                return False, f"{getattr(target, 'name', 'Target')} cannot be charmed by foes."
            why = charm_block_reason(target)
            if why:
                return False, f"{getattr(target, 'name', 'Target')} {why}."
    if sp_id == "archmage_smite" and hasattr(spell, "is_valid_target") and not spell.is_valid_target(target):
        return False, f"{spell.name} only works on small undead targets."
    return True, ""


def is_valid_staff_spell_target(
    spell,
    target,
    *,
    player_pos: tuple[float, float, float],
    facing_deg: float,
    max_range: float | None = None,
) -> tuple[bool, str]:
    """Validate whether clicked `target` is legal for an equipped staff/wand's `spell`.

    Enforces existing spell targeting rules (`target_type`, `is_spell_targetable`,
    `archmage_smite.is_valid_target`, lock targets, range, and forward-facing directionality
    for directional/hostile/lock spells). Returns `(ok, reason)`.
    """
    if spell is None:
        return False, "no spell bound to weapon."
    if target is None:
        return False, "no valid target selected."

    px, _py, pz = float(player_pos[0]), float(player_pos[1]), float(player_pos[2])
    tgt_type = str(getattr(spell, "target_type", "enemy") or "enemy").lower()
    sp_id = str(getattr(spell, "id", "") or "").lower()

    def _check_range_and_facing(tx: float, tz: float, limit: float, *, require_facing: bool = True, label: str = "Target") -> tuple[bool, str]:
        dx = tx - px
        dz = tz - pz
        dist = math.hypot(dx, dz)
        if dist > limit:
            return False, f"{label} is out of range for {spell.name}."
        if require_facing and dist >= 0.25:
            yaw = math.radians(float(facing_deg))
            dot = (dx / dist) * math.sin(yaw) + (dz / dist) * math.cos(yaw)
            if dot < 0.25:
                return False, f"{label} is not in front of you for {spell.name}."
        return True, ""

    # 1. Self-only spells (Summons, Wizard's Unwind)
    if tgt_type == "self":
        if target == "player":
            return True, ""
        return False, f"{spell.name} can only be cast on yourself."

    # 1b. Ground-targeted spells (e.g. Archwizard's Totem: Flame)
    if tgt_type == "ground":
        if not isinstance(target, GroundTarget):
            return False, f"{spell.name} must be aimed at open space on the ground."
        limit = float(max_range) if max_range is not None else float(getattr(spell, "cast_range", 10.0) or 10.0)
        return _check_range_and_facing(
            float(target.x),
            float(target.z),
            limit,
            require_facing=False,
            label="Ground spot",
        )

    # 2. Party-wide ally buffs (Archmage's Haste, Archmage's Enrage)
    if tgt_type == "all_allies":
        if target == "player":
            return True, ""
        if not bool(getattr(target, "alive", False)) or bool(getattr(target, "removed", False)):
            return False, f"{getattr(target, 'name', 'Target')} is no longer alive."
        if not bool(getattr(target, "is_player_ally", False)):
            return False, f"{spell.name} can only target yourself or an allied companion."
        if not bool(getattr(target, "is_spell_targetable", True)):
            return False, f"{getattr(target, 'name', 'Target')} cannot be targeted by spells."
        limit = float(max_range) if max_range is not None else max(16.0, float(getattr(spell, "cast_range", 16.0) or 16.0))
        return _check_range_and_facing(
            float(getattr(target, "x", 0.0)),
            float(getattr(target, "z", 0.0)),
            limit,
            require_facing=False,
            label=str(getattr(target, "name", "Target")),
        )

    # 3. Single-target beneficial / ward spells (Heal, Bless, Regen, Haste, Enrage, Fervor, Wards)
    if tgt_type in ("self_or_allies", "allies", "any"):
        if target != "player" and hasattr(target, "is_open") and hasattr(target, "is_locked"):
            return False, f"{spell.name} cannot target a door."
        return is_valid_beneficial_target(
            spell,
            target,
            player_pos=player_pos,
            max_range=max_range,
        )

    # 4. Lock-picking spells (Adept's Fiddle, Wizard's Disengage)
    if tgt_type == "lock":
        if target == "player":
            return False, "it only works on a locked chest or door in front of you!"
        is_locked_door = (
            hasattr(target, "is_open")
            and bool(getattr(target, "is_locked", False))
            and not bool(getattr(target, "is_open", False))
        )
        is_locked_chest = (
            not hasattr(target, "is_open")
            and bool(getattr(target, "is_locked", False))
            and bool(getattr(target, "alive", False))
            and not bool(getattr(target, "removed", False))
        )
        if not is_locked_door and not is_locked_chest:
            return False, "it only works on a locked chest or door in front of you!"
        if is_locked_chest and bool(getattr(target, "trap_active", False)):
            return False, f"{getattr(target, 'name', 'Chest')}'s arcane ward trap is actively discharging!"
        limit = float(max_range) if max_range is not None else float(getattr(spell, "cast_range", 5.0) or 5.0)
        label = str(getattr(target, "label", getattr(target, "name", "Lock")))
        return _check_range_and_facing(
            float(getattr(target, "x", 0.0)),
            float(getattr(target, "z", 0.0)),
            limit,
            require_facing=True,
            label=label,
        )

    # 5. Offensive / hostile spells (`target_type == "enemy"`)
    ok, reason = is_valid_hostile_spell_target(spell, target, caster="player")
    if not ok:
        return False, reason

    if sp_id == "archmage_nova":
        base_r = max(5.5, min(9.5, float(getattr(spell, "cast_range", 7.5) or 7.5)))
        limit = base_r + float(getattr(target, "collision_radius", 0.45) or 0.45)
    else:
        limit = float(max_range) if max_range is not None else float(getattr(spell, "cast_range", 14.0) or 14.0)

    return _check_range_and_facing(
        float(getattr(target, "x", 0.0)),
        float(getattr(target, "z", 0.0)),
        limit,
        require_facing=True,
        label=str(getattr(target, "name", "Target")),
    )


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

    if eff == "dispel":
        from core.status_effects import apply_status_to_monster

        _ok, note = apply_status_to_monster(spell, target)
        return "buff", note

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

    if getattr(spell, "support", "") == "barrier":
        target.apply_barrier(spell.barrier_hp, dur)
        return "buff", ""
    if getattr(spell, "support", "") == "stoneskin":
        target.apply_stoneskin(spell.physical_reduction, dur)
        return "buff", ""
    if getattr(spell, "support", "") == "water_walk" or bool(getattr(spell, "water_walk", False)):
        if hasattr(target, "apply_water_walk"):
            target.apply_water_walk(duration=dur)
        return "buff", ""

    ward_el = str(getattr(spell, "ward_element", "") or "").lower()
    if ward_el in ("lightning", "nature", "holy"):
        target.apply_element_ward(ward_el, spell.rank.tier, dur)
        return "buff", ""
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
