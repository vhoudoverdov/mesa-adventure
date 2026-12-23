"""Gallowmere Cemetery: layout shared by terrain, colliders and props (western Lantern Fen).

A raised plot of cold grave-earth ringed by a wrought-iron fence, home to a few exiled necromancers
(`assets/npcs/townsfolk.py`). Flavor only for now: no quests, vendors or spells hang off it.
This module must not import `world.overworld_data` (which imports it).
"""
from __future__ import annotations

import math

import numpy as np

CEMETERY_NAME: str = "Gallowmere Cemetery"
CEMETERY_CENTER: tuple[float, float] = (-178.0, 90.0)
CEMETERY_GROUND_Y: float = 0.55  # dry plot above the fen water line

FENCE_HALF_X: float = 9.0
FENCE_HALF_Z: float = 7.5
GATE_POST_Z: float = 1.8  # gate pillars sit at (+FENCE_HALF_X, +/-GATE_POST_Z); the gate faces east
GATE_HINGE_Z: float = 1.48  # leaf hinges, just inside the pillars
GATE_LEAF_LEN: float = 1.46
GATE_LEAF_SWING_DEG: float = 68.0  # swung inward from closed when open
GATE_REACH: float = 2.6  # `[F]` range from the middle of the gateway

MAUSOLEUM_LOCAL: tuple[float, float] = (-6.7, 0.0)
RITUAL_LOCAL: tuple[float, float] = (-1.4, 4.4)
OPEN_GRAVE_LOCAL: tuple[float, float] = (3.2, -5.1)
DEAD_TREE_LOCALS: tuple[tuple[float, float], ...] = ((-7.4, 5.8), (7.3, -5.9))
# (local_x, local_z, size). Bare trees outside the fence: thick around the plot, thinning east until the fen's
# living cypresses (which stop about 26u east of the centre) take over. The gate approach stays clear.
DEAD_GROVE: tuple[tuple[float, float, float], ...] = (
    # Around the fence
    (-12.4, -6.5, 1.15), (-11.2, 10.4, 1.25), (3.8, 10.8, 1.10), (12.2, -9.0, 1.10), (-2.4, -11.0, 1.20),
    (-18.0, -2.0, 0.80),
    # Toward the living fen
    (13.6, 4.6, 0.95), (14.4, -4.8, 1.15), (17.8, 11.6, 1.05), (19.8, 5.8, 1.20), (21.4, -6.6, 0.90),
    (26.4, 7.4, 0.80),
)

# (local_x, local_z, condition). Stones face east (+X); mounds run out in front of them.
GRAVES: tuple[tuple[float, float, str], ...] = (
    (5.6, -5.2, "mossy"),
    (5.6, -2.7, "intact"),
    (5.6, 2.7, "leaning"),
    (5.6, 5.2, "cross"),
    (2.6, -2.7, "cracked"),
    (2.6, 2.7, "obelisk"),
    (2.6, 5.2, "toppled"),
    (-0.4, -5.2, "broken"),
    (-0.4, -2.7, "cross"),
    (0.2, 2.4, "mossy"),
    (-3.4, -5.2, "obelisk"),
    (-3.4, -2.7, "leaning"),
    (-6.2, -4.8, "toppled"),
    (-4.6, 5.6, "cracked"),
)


def fence_runs() -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Straight iron-fence runs as local (start, end) pillar positions."""
    hx, hz, g = FENCE_HALF_X, FENCE_HALF_Z, GATE_POST_Z
    return [
        ((-hx, -hz), (0.0, -hz)),
        ((0.0, -hz), (hx, -hz)),
        ((-hx, hz), (0.0, hz)),
        ((0.0, hz), (hx, hz)),
        ((-hx, -hz), (-hx, 0.0)),
        ((-hx, 0.0), (-hx, hz)),
        ((hx, -hz), (hx, -g)),
        ((hx, g), (hx, hz)),
    ]


def cemetery_blend(x, z, inner: float = 1.24, outer: float = 1.85):
    """1 on the plot, smoothly 0 outside it (rounded-rectangle falloff). Scalars or arrays."""
    cx, cz = CEMETERY_CENTER
    r = (((x - cx) / FENCE_HALF_X) ** 4 + ((z - cz) / FENCE_HALF_Z) ** 4) ** 0.25
    t = np.clip((outer - r) / (outer - inner), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gate_leaf_yaw(side: float, is_open: bool) -> float:
    """`rotation_y` of the leaf hinged at z = `side` * GATE_HINGE_Z (its bars run along local -X)."""
    return -side * (90.0 - (GATE_LEAF_SWING_DEG if is_open else 0.0))


def gate_collider_boxes(is_open: bool) -> list[tuple[float, float, float, float, float]]:
    """World-space `(x, z, half_x, half_z, rot_deg)` footprints of the gate in either state."""
    cx, cz = CEMETERY_CENTER
    if not is_open:
        return [(cx + FENCE_HALF_X, cz, 0.10, GATE_HINGE_Z + 0.05, 0.0)]
    boxes = []
    for side in (-1.0, 1.0):
        yaw = gate_leaf_yaw(side, True)
        half = GATE_LEAF_LEN * 0.5
        x = cx + FENCE_HALF_X - math.cos(math.radians(yaw)) * half
        z = cz + side * GATE_HINGE_Z + math.sin(math.radians(yaw)) * half
        boxes.append((x, z, half, 0.08, yaw))
    return boxes


def near_gate(px: float, pz: float) -> bool:
    cx, cz = CEMETERY_CENTER
    return math.hypot(px - (cx + FENCE_HALF_X), pz - cz) <= GATE_REACH


def in_gate_sweep(px: float, pz: float) -> bool:
    """True where closing the leaves would catch whoever is standing there."""
    cx, cz = CEMETERY_CENTER
    lx, lz = px - cx - FENCE_HALF_X, pz - cz
    return -GATE_LEAF_LEN - 0.25 < lx < 0.45 and abs(lz) < GATE_HINGE_Z


def add_cemetery_colliders(world) -> None:
    """Solid fence runs, pillars, stones, mausoleum, altar and trees (`WorldData` registration)."""
    cx, cz = CEMETERY_CENTER
    for (ax, az), (bx, bz) in fence_runs():
        world.add_box_collider(
            cx + (ax + bx) * 0.5, cz + (az + bz) * 0.5,
            max(0.14, abs(bx - ax) * 0.5), max(0.14, abs(bz - az) * 0.5),
        )
    world.set_cemetery_gate(True)
    for sz in (-1.0, 1.0):
        world.colliders.append(_circle(cx + FENCE_HALF_X, cz + sz * GATE_POST_Z, 0.36))
    for lx, lz, kind in GRAVES:
        if kind != "toppled":
            world.colliders.append(_circle(cx + lx, cz + lz, 0.34))
    mx, mz = MAUSOLEUM_LOCAL
    world.add_box_collider(cx + mx, cz + mz, 1.45, 1.95)
    world.add_box_collider(cx + RITUAL_LOCAL[0], cz + RITUAL_LOCAL[1], 0.80, 0.50)
    for lx, lz in DEAD_TREE_LOCALS:
        world.colliders.append(_circle(cx + lx, cz + lz, 0.34))
    for lx, lz, size in DEAD_GROVE:
        world.colliders.append(_circle(cx + lx, cz + lz, 0.34 * size))


def _circle(x: float, z: float, radius: float):
    from world.overworld_data import CircleCollider

    return CircleCollider(x, z, radius)
