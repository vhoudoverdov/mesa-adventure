"""Collision shared by the rectangular walk-in halls (library, temple, auction hall, shop halls).

A hall is an axis-aligned room centred on the origin, holding box furniture and stationary townsfolk.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

NPC_RADIUS = 0.36


def resolve_hall_collisions(
    x: float,
    z: float,
    radius: float,
    half_x: float,
    half_z: float,
    aabbs: Sequence[tuple[float, float, float, float]],
    npcs: Sequence[Any],
) -> tuple[float, float]:
    """Push a circle at `(x, z)` out of the walls, the `(min_x, max_x, min_z, max_z)` boxes and the NPC bodies."""
    r = radius
    x = max(-half_x + r, min(half_x - r, x))
    z = max(-half_z + r, min(half_z - r, z))
    for min_x, max_x, min_z, max_z in aabbs:
        dx = x - max(min_x, min(max_x, x))
        dz = z - max(min_z, min(max_z, z))
        d2 = dx * dx + dz * dz
        if d2 >= r * r:
            continue
        if d2 > 1e-8:
            d = math.sqrt(d2)
            x += (dx / d) * (r - d)
            z += (dz / d) * (r - d)
            continue
        # Centre inside the box: leave by the nearest face.
        pens = (abs(x - min_x), abs(max_x - x), abs(z - min_z), abs(max_z - z))
        nearest = min(pens)
        if nearest == pens[0]:
            x = min_x - r
        elif nearest == pens[1]:
            x = max_x + r
        elif nearest == pens[2]:
            z = min_z - r
        else:
            z = max_z + r
    min_d = r + NPC_RADIUS
    for npc in npcs:
        dx = x - npc.x
        dz = z - npc.z
        d2 = dx * dx + dz * dz
        if d2 < min_d * min_d:
            if d2 > 1e-8:
                d = math.sqrt(d2)
                x += (dx / d) * (min_d - d)
                z += (dz / d) * (min_d - d)
            else:
                z -= min_d
    x = max(-half_x + r, min(half_x - r, x))
    z = max(-half_z + r, min(half_z - r, z))
    return x, z
