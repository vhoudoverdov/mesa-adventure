"""Fencing-style lunge pose for thrusting weapons (Estoc): pure math, no engine imports.

`compute_thrust_pose(progress)` maps a swing progress (0..1) to a `ThrustPose`: a brief draw-back, a fast lunge
(right foot forward, left leg extended behind, sword arm and blade straight out, off-hand arm flung back and
outward for balance), a short hold, then a recovery to the idle stance.

Rig conventions (see `core/player.py`): positive `rotation_x` swings a hanging limb's tip *backward*, so the
front leg and the reaching arm use negative pitch. `CombatVisualManager` publishes the swing progress on
`player.thrust_t`; `ExplorerController._sync_transforms` applies the pose and the sword visual tracks the hand.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

ARM_LEN = 0.44          # shoulder -> hand distance of the explorer rig's arm
SHOULDER_Y = 0.96
HIP_Y = 0.50
LUNGE_DIST = 0.32       # how far the whole body steps forward at full extension
LUNGE_DROP = 0.12       # how far the hips sink into the lunge
FRONT_LEG_DEG = 44.0
BACK_LEG_DEG = 36.0


@dataclass(frozen=True)
class ThrustPose:
    extension: float      # -0.25 (draw-back) .. 1.0 (fully extended)
    body_fwd: float       # body offset along facing (units)
    body_drop: float      # body vertical drop (units, >= 0)
    body_pitch: float     # forward lean of the torso (deg)
    leg_front_x: float    # right (front) leg pitch (deg, negative = foot forward)
    leg_back_x: float     # left (rear) leg pitch (deg, positive = foot backward)
    arm_sword_x: float    # right arm pitch (deg, -90 = horizontal forward)
    arm_off: tuple[float, float, float]  # left arm rotation (x, y, z) in deg
    sword_pitch: float    # held-blade pitch (deg, 0 = level, positive = tip down)


def _smooth(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def thrust_extension(progress: float) -> float:
    """Arm/lunge extension envelope: draw back, strike, hold, recover."""
    p = max(0.0, min(1.0, progress))
    if p < 0.22:
        return -0.25 * _smooth(p / 0.22)
    if p < 0.50:
        return -0.25 + 1.25 * _smooth((p - 0.22) / 0.28)
    if p < 0.68:
        return 1.0
    return 1.0 - _smooth((p - 0.68) / 0.32)


def compute_thrust_pose(progress: float) -> ThrustPose:
    e = thrust_extension(progress)
    lunge = max(0.0, e)
    return ThrustPose(
        extension=e,
        body_fwd=LUNGE_DIST * e,
        body_drop=LUNGE_DROP * lunge,
        body_pitch=7.0 * lunge,
        leg_front_x=-FRONT_LEG_DEG * lunge,
        leg_back_x=BACK_LEG_DEG * lunge,
        arm_sword_x=-40.0 - 50.0 * e,
        arm_off=(14.0 * lunge, 0.0, 58.0 * lunge),
        sword_pitch=34.0 * (1.0 - e) - 2.0 * e if e < 1.0 else -2.0,
    )


def thrust_hand_offset(pose: ThrustPose, *, two_handed: bool = False) -> tuple[float, float, float]:
    """Hand position relative to the player root: `(right, up, forward)`, used to place the sword visual."""
    a = math.radians(-pose.arm_sword_x)  # 0 = hanging, 90 = horizontal forward
    lean = math.radians(pose.body_pitch)
    fwd = pose.body_fwd - HIP_Y * math.sin(lean) + ARM_LEN * math.sin(a)
    up = SHOULDER_Y - pose.body_drop - ARM_LEN * math.cos(a)
    return (0.0 if two_handed else 0.385, up, fwd)
