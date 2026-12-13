"""Active shield blocking: raise-pose blending and Dexterity-scaled block chance.

Shared by the player (hold right mouse with a shield equipped), hired mercenaries and shield-bearing
enemies (e.g. Forestman). A shield only mitigates damage while it is *raised*, and each frontal blow
then has a Dexterity-scaled chance to be blocked (applying the shield's block reduction).
"""

from __future__ import annotations

import math
import random

from core.stats import BASE_STAT_VALUE

# Seconds for the shield to swing fully up (and back down).
SHIELD_RAISE_TIME: float = 0.20
# Frontal arc (degrees either side of facing) in which a raised shield can intercept a blow.
BLOCK_ARC_DEG: float = 75.0
# Left-arm euler pose (degrees): yawed so the outward-facing shield faces forward, with no pitch/roll tilt.
SHIELD_RAISED_ARM_POSE: tuple[float, float, float] = (0.0, 90.0, 0.0)
# Guard position of the shield arm pivot: lateral x (toward the chest centerline), forward and up offsets.
SHIELD_GUARD_X: float = -0.12
SHIELD_GUARD_FORWARD: float = 0.20
SHIELD_GUARD_LIFT: float = 0.18

# Shield-bearing monsters/mercenaries raise their shield this often while fighting (re-rolled every few seconds).
SHIELD_RAISE_CHANCE: float = 0.75
SHIELD_DECISION_INTERVAL: tuple[float, float] = (1.5, 3.0)

BLOCK_CHANCE_BASE: float = 0.25
BLOCK_CHANCE_PER_DEX: float = 0.03
BLOCK_CHANCE_MIN: float = 0.10
BLOCK_CHANCE_MAX: float = 0.85


def block_chance(dexterity: int | float) -> float:
    """Chance (0.10-0.85) that a raised shield blocks a blow; 25% at baseline Dexterity, +3% per point."""
    chance = BLOCK_CHANCE_BASE + (float(dexterity) - BASE_STAT_VALUE) * BLOCK_CHANCE_PER_DEX
    return max(BLOCK_CHANCE_MIN, min(BLOCK_CHANCE_MAX, chance))


def roll_block(dexterity: int | float, rng: random.Random | None = None) -> bool:
    """Roll whether a raised shield blocks this blow."""
    r = rng.random() if rng is not None else random.random()
    return r < block_chance(dexterity)


def is_in_block_arc(defender_x: float, defender_z: float, facing_deg: float, from_x: float, from_z: float) -> bool:
    """True when the attacker lies inside the defender's frontal shield arc."""
    dx = from_x - defender_x
    dz = from_z - defender_z
    if math.hypot(dx, dz) <= 1e-4:
        return True
    diff = ((math.degrees(math.atan2(dx, dz)) - facing_deg + 180.0) % 360.0) - 180.0
    return abs(diff) <= BLOCK_ARC_DEG


def step_raise(amount: float, raising: bool, dt: float) -> float:
    """Advance a 0..1 raise amount toward its target over `SHIELD_RAISE_TIME`."""
    step = dt / SHIELD_RAISE_TIME
    return min(1.0, amount + step) if raising else max(0.0, amount - step)


def smooth(amount: float) -> float:
    """Smoothstep easing for the gentle raise animation."""
    a = max(0.0, min(1.0, amount))
    return a * a * (3.0 - 2.0 * a)


def apply_raised_arm_pose(arm, amount: float) -> None:
    """Slide the shield arm across the chest while keeping the shield upright.

    Held shields face outward (-X). Rather than tilting the arm, the arm is yawed 90 degrees so the
    shield faces forward, and its pivot slides inward/forward/up in front of the chest. Pitch and roll
    are blended to zero so the shield never goes diagonal.
    """
    base = getattr(arm, "_guard_base_pos", None)
    if base is None:
        base = (float(arm.x), float(arm.y), float(arm.z))
        arm._guard_base_pos = base
    k = smooth(amount)
    if amount <= 1e-3:
        if (arm.x, arm.y, arm.z) != base:
            arm.position = base
        return
    cur = arm.rotation
    tx, ty, tz = SHIELD_RAISED_ARM_POSE
    arm.rotation = (cur[0] * (1.0 - k) + tx * k, cur[1] * (1.0 - k) + ty * k, cur[2] * (1.0 - k) + tz * k)
    arm.position = (
        base[0] + (SHIELD_GUARD_X - base[0]) * k,
        base[1] + SHIELD_GUARD_LIFT * k,
        base[2] + SHIELD_GUARD_FORWARD * k,
    )