"""Shared knocked-out (KO) collapse poses for blocky humanoid rigs (player explorer + hired mercenaries).

Two smooth, purely procedural variations are available (no keyframes, so they work on any rig that exposes a
`body_pivot` plus `leg_l/leg_r` and `arm_l/arm_r` pivots):

* `"kneel"`   - the character slowly sinks onto their knees, slumps, then topples onto their stomach.
* `"fallback"` - the character is knocked off balance and falls backwards onto their back, arms flung wide.

Rotation conventions (Ursina, character faces +Z): positive `rotation_x` on `body_pivot` pitches the head
forward, positive `rotation_x` on a leg swings it backwards, negative `rotation_x` on an arm raises it forward,
and `rotation_z` is negative for the left limb when moving it outward.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

KO_STYLE_KNEEL = "kneel"
KO_STYLE_FALLBACK = "fallback"
KO_STYLES: tuple[str, ...] = (KO_STYLE_KNEEL, KO_STYLE_FALLBACK)

# Seconds the collapse takes (the respawn prompt appears only after this plus `KO_RESPAWN_PAUSE`).
KO_DURATIONS: dict[str, float] = {KO_STYLE_KNEEL: 2.4, KO_STYLE_FALLBACK: 1.5}
KO_RESPAWN_PAUSE = 0.6
# Seconds a fallen mercenary lingers on the ground after its collapse completes.
MERC_CORPSE_LINGER = 2.5

_KNEEL_LEG_DEG = 65.0
_KNEEL_LEAN_DEG = 10.0
_BACK_PROP = 0.10


@dataclass(frozen=True)
class KoPose:
    """Resolved transforms for one instant of a KO collapse (all in the rig's local `body_pivot` space)."""

    body_y: float
    body_z: float
    body_rot_x: float
    leg_l: tuple[float, float, float]
    leg_r: tuple[float, float, float]
    arm_l: tuple[float, float, float]
    arm_r: tuple[float, float, float]
    progress: float


def pick_ko_style(rng: random.Random | None = None) -> str:
    """Randomly choose one of the two KO collapse variations."""
    return (rng or random).choice(KO_STYLES)


def ko_duration(style: str) -> float:
    """Seconds the collapse animation for `style` takes."""
    return KO_DURATIONS.get(style, KO_DURATIONS[KO_STYLE_KNEEL])


def _clamp01(v: float) -> float:
    return 0.0 if v <= 0.0 else 1.0 if v >= 1.0 else v


def _smooth(v: float) -> float:
    v = _clamp01(v)
    return v * v * (3.0 - 2.0 * v)


def _hinge(theta_deg: float, hip_h: float, drop: float) -> tuple[float, float]:
    """`body_pivot` (y, z) so the body pitches by `theta_deg` about its hips, then sinks by `drop`."""
    rad = math.radians(theta_deg)
    return hip_h * (1.0 - math.cos(rad)) - drop, -hip_h * math.sin(rad)


def compute_ko_pose(style: str, elapsed: float, hip_h: float = 0.50, prone_hip_h: float = 0.20) -> KoPose:
    """Pose `elapsed` seconds into a KO collapse.

    `hip_h` is the rig's hip pivot height standing; `prone_hip_h` is how high the hips sit once lying flat.
    """
    dur = ko_duration(style)
    u = _clamp01(elapsed / dur)
    final_drop = max(0.0, hip_h - prone_hip_h)

    if style == KO_STYLE_FALLBACK:
        # Lying on the back, packs/capes/hair behind the torso prop the hips up a little.
        final_drop = max(0.0, hip_h - prone_hip_h - _BACK_PROP)
        g = _smooth(u)
        theta = -90.0 * g
        by, bz = _hinge(theta, hip_h, final_drop * g)
        bz -= 0.30 * g  # the stumble carries the hips backwards
        return KoPose(
            body_y=by,
            body_z=bz,
            body_rot_x=theta,
            leg_l=(-12.0 * g, 0.0, -7.0 * g),
            leg_r=(10.0 * g, 0.0, 7.0 * g),
            arm_l=(-22.0 * g, 0.0, -52.0 * g),
            arm_r=(-14.0 * g, 0.0, 52.0 * g),
            progress=u,
        )

    # Kneel, slump, then topple forward onto the stomach.
    k = _smooth(u / 0.5)
    f = _smooth((u - 0.5) / 0.5)
    kneel_hip = hip_h * math.cos(math.radians(_KNEEL_LEG_DEG)) + 0.03
    kneel_drop = max(0.0, hip_h - kneel_hip)
    drop = kneel_drop * k + (final_drop - kneel_drop) * f
    theta = _KNEEL_LEAN_DEG * k + (90.0 - _KNEEL_LEAN_DEG) * f
    by, bz = _hinge(theta, hip_h, drop)
    leg_x = _KNEEL_LEG_DEG * k * (1.0 - f)
    arm_x = -12.0 * k - 153.0 * f
    arm_z = 6.0 * k + 19.0 * f
    return KoPose(
        body_y=by,
        body_z=bz,
        body_rot_x=theta,
        leg_l=(leg_x, -4.0 * k * (1.0 - f), 0.0),
        leg_r=(leg_x, 4.0 * k * (1.0 - f), 0.0),
        arm_l=(arm_x, 0.0, -arm_z),
        arm_r=(arm_x, 0.0, arm_z),
        progress=u,
    )


def rest_on_ground(root, pivot, clearance: float = 0.015, max_lift: float = 0.6) -> float:
    """Lift `pivot` so nothing under it sinks below `root`'s local ground plane (y = 0); returns the lift applied.

    Fallen bodies are posed by rotating a rig about its origin, which often leaves the torso/head/limbs partly
    below the terrain. Call this AFTER the frame's death/KO pose has been written (pose code assigns `pivot.y`
    absolutely each frame, so the lift never accumulates). It only ever raises, never lowers, so bodies that
    already sit above the ground (or float/flip) are unchanged.
    """
    try:
        bounds = pivot.getTightBounds(root)
    except Exception:
        return 0.0
    if not bounds:
        return 0.0
    low = float(bounds[0].getY())
    lift = clearance - low
    if lift <= 0.0:
        return 0.0
    lift = min(lift, max_lift)
    pivot.y = pivot.y + lift
    return lift


def apply_ko_pose(pose: KoPose, body_pivot, leg_l, leg_r, arm_l, arm_r) -> None:
    """Write `pose` onto a rig's pivots."""
    body_pivot.position = (0.0, pose.body_y, pose.body_z)
    body_pivot.rotation = (pose.body_rot_x, 0.0, 0.0)
    leg_l.rotation = pose.leg_l
    leg_r.rotation = pose.leg_r
    arm_l.rotation = pose.arm_l
    arm_r.rotation = pose.arm_r
