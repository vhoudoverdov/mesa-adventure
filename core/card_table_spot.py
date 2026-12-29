"""Where to set up the makeshift camp table for a Bestiary Cards game outdoors (engine-independent).

The table, both benches and the seated camera need open ground: `find_card_table_spot` returns the nearest place
to the wanted one that is clear of walls and props, dry, level enough, and not on the far side of a wall.
"""
from __future__ import annotations

import math

# Table and benches fill 1.6 x 2.8 (long side along Z); three discs in a row cover that rectangle.
_DISC_OFFSETS: tuple[float, ...] = (-0.93, 0.0, 0.93)
_DISC_RADIUS: float = 0.93
_GROUND_SAMPLES: tuple[tuple[float, float], ...] = tuple((x, z) for x in (-0.8, 0.0, 0.8) for z in (-1.4, 0.0, 1.4))
_MAX_RISE: float = 0.35  # the tabletop is 0.52 above the ground at its centre
# (gap to the nearest obstacle, deepest dip under the table); the wide gap also clears roof eaves and branches
_PASSES: tuple[tuple[float, float], ...] = ((0.6, 0.27), (0.15, 0.27), (0.15, 0.7))
_SEARCH_RADIUS: float = 9.0
_RING_STEP: float = 0.6
_WALK_RADIUS: float = 0.2


def _spot_ok(world, x: float, z: float, gap: float, max_dip: float) -> bool:
    if not all(world.is_clear(x, z + oz, _DISC_RADIUS + gap) for oz in _DISC_OFFSETS):
        return False
    gy, wet = world.sample_ground(x, z)
    if wet:
        return False
    for ox, oz in _GROUND_SAMPLES:
        y, wet = world.sample_ground(x + ox, z + oz)
        if wet or not -max_dip <= y - gy <= _MAX_RISE:
            return False
    return True


def _path_open(world, x0: float, z0: float, x1: float, z1: float) -> bool:
    """No wall or prop on the straight line, so the table never lands behind a house or fence."""
    steps = max(1, math.ceil(math.hypot(x1 - x0, z1 - z0) / 0.2))
    return all(
        world.is_clear(x0 + (x1 - x0) * i / steps, z0 + (z1 - z0) * i / steps, _WALK_RADIUS)
        for i in range(1, steps + 1)
    )


def find_card_table_spot(world, px: float, pz: float, x: float, z: float) -> tuple[float, float] | None:
    """Nearest clear table centre to `(x, z)` for a player at `(px, pz)`, or None when there is no room nearby."""
    for gap, max_dip in _PASSES:
        for ring in range(int(_SEARCH_RADIUS / _RING_STEP) + 1):
            r = ring * _RING_STEP
            count = max(1, 8 * min(ring, 4))
            for k in range(count):
                a = k * math.tau / count
                cx, cz = x + math.sin(a) * r, z + math.cos(a) * r
                if _spot_ok(world, cx, cz, gap, max_dip) and _path_open(world, px, pz, cx, cz):
                    return cx, cz
    return None
