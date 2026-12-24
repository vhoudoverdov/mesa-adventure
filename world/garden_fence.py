"""Split-rail fence and swinging gate around Bramwell's herb bed (pure layout, no Ursina).

Posts and rails match the lane fences outside Crownwatch Village. The gate works like Gallowmere
Cemetery's: two leaves that `[F]` swings open or shut. It faces west, toward the inn.
"""
from __future__ import annotations

import math

from core.garden_plot import BED_SITES
from world.cemetery_data import gate_leaf_yaw

FENCE_HALF_X: float = 2.6
FENCE_HALF_Z: float = 2.1
POST: float = 0.18
GATE_HINGE_Z: float = 0.80  # gate posts sit at (-FENCE_HALF_X, +/-GATE_HINGE_Z)
GATE_LEAF_LEN: float = 0.70
GATE_REACH: float = 1.15
CENTER: tuple[float, float] = BED_SITES[0]
GATE_X: float = CENTER[0] - FENCE_HALF_X

_Run = tuple[tuple[float, float], tuple[float, float]]


def post_positions() -> list[tuple[float, float]]:
    """Local (x, z) of every post."""
    hx, hz, g = FENCE_HALF_X, FENCE_HALF_Z, GATE_HINGE_Z
    xs = (-hx, 0.0, hx)
    return (
        [(x, z) for z in (-hz, hz) for x in xs]
        + [(hx, 0.0), (-hx, -g), (-hx, g)]
    )


def fence_runs() -> list[_Run]:
    """Local post-to-post rail runs; the west side leaves the gate opening."""
    hx, hz, g = FENCE_HALF_X, FENCE_HALF_Z, GATE_HINGE_Z
    return [
        ((-hx, -hz), (0.0, -hz)), ((0.0, -hz), (hx, -hz)),
        ((-hx, hz), (0.0, hz)), ((0.0, hz), (hx, hz)),
        ((hx, -hz), (hx, 0.0)), ((hx, 0.0), (hx, hz)),
        ((-hx, -hz), (-hx, -g)), ((-hx, g), (-hx, hz)),
    ]


def gate_collider_boxes(is_open: bool) -> list[tuple[float, float, float, float, float]]:
    """World-space `(x, z, half_x, half_z, rot_deg)` footprints of the gate in either state."""
    cz = CENTER[1]
    if not is_open:
        return [(GATE_X, cz, 0.08, GATE_HINGE_Z, 0.0)]
    boxes = []
    for side in (-1.0, 1.0):
        yaw = gate_leaf_yaw(side, True)
        half = GATE_LEAF_LEN * 0.5
        # The cemetery's gate frame turned 180 degrees, so the leaves swing in toward the bed (+X).
        x = GATE_X + math.cos(math.radians(yaw)) * half
        z = cz - side * GATE_HINGE_Z - math.sin(math.radians(yaw)) * half
        boxes.append((x, z, half, 0.06, yaw))
    return boxes


def near_gate(px: float, pz: float) -> bool:
    return math.hypot(px - GATE_X, pz - CENTER[1]) <= GATE_REACH


def in_gate_sweep(px: float, pz: float) -> bool:
    """True where closing the leaves would catch whoever is standing there."""
    lx, lz = px - GATE_X, pz - CENTER[1]
    return -0.45 < lx < GATE_LEAF_LEN + 0.25 and abs(lz) < GATE_HINGE_Z


def in_clearing(x: float, z: float, margin: float = 1.6) -> bool:
    """True inside the fenced plot (grown by `margin` for canopies); scattered trees stay out of it."""
    return abs(x - CENTER[0]) < FENCE_HALF_X + margin and abs(z - CENTER[1]) < FENCE_HALF_Z + margin


def add_fence_colliders(world) -> None:
    """Solid rail runs, posts and a shut gate (`WorldData` registration)."""
    cx, cz = CENTER
    for (ax, az), (bx, bz) in fence_runs():
        world.add_box_collider(
            cx + (ax + bx) * 0.5, cz + (az + bz) * 0.5,
            max(0.09, abs(bx - ax) * 0.5), max(0.09, abs(bz - az) * 0.5),
        )
    world.set_garden_gate(False)
