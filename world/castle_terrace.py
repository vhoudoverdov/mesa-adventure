"""The terrace of The Crown & Tankard: a small stone patio outside the castle tavern, one floor up on the south wall.

The masons build it together with the first level of outer walls (`core/crown_seat.py`), in place of a parapet on that
side. It is a real place in the overworld, reached only through the door in the tavern: the player stands there at the
terrace's own height and sees the village around it. To anyone on the ground it is a solid block of masonry; to anyone
whose height puts them on top it is a railed floor (`resolve_on_terrace`, used by `WorldData.resolve_collisions_3d`).
Walls block arrows and spells both ways, so nobody can fight from it or be shot on it.

Boxes are in the castle's own frame, like those of `world/castle_growth.py`: local +X is world +Z and local +Z is world
-X, with the origin at `CASTLE_EXTERIOR_CENTER`. The tavern lies east inside, which is south outside.
"""
from __future__ import annotations

import math
from typing import Any

RGB = tuple[int, int, int]

X0, X1, Z0, Z1 = -8.80, -5.00, -3.00, 2.20                   # outer faces; X1 is the castle's wall, Z0 meets the garden's
DECK_Y = 4.36                                                # top of the planks
RAIL_T = 0.30
RAIL_H = 0.52                                                # wall between the merlons: low enough to look over
WALK = (X0 + RAIL_T, -5.50, Z0 + RAIL_T, Z1 - RAIL_T)        # floor between the rails (the corner towers reach x = -5.49)
DOOR_Z = -0.22                                               # middle of the timbered hall, between its two windows
HALL_X = -5.28                                               # outer face of the hall's posts
ON_TOP = 0.6                                                 # this close below the planks still counts as standing on them
TABLES: tuple[tuple[float, float], ...] = ((-7.55, 1.02), (-7.55, -1.82))
FURNITURE: tuple[tuple[float, float, float, float], ...] = (  # (x0, x1, z0, z1), solid up here
    *((x - 0.36, x + 0.36, z - 0.36, z + 0.36) for x, z in TABLES),
    (-6.05, -5.50, -2.45, -1.65),                            # keg rack
    (-5.95, -5.50, 1.35, 1.85),                              # potted tree
)

CORE: RGB = (98, 104, 114)
STONE_LIGHT: RGB = (194, 200, 208)
STONE_MID: RGB = (134, 140, 150)
STONE_MAIN: RGB = (166, 172, 180)
DARK: RGB = (44, 46, 54)
TIMBER: RGB = (66, 46, 30)
OAK: RGB = (112, 74, 44)
PLANKS: tuple[RGB, ...] = ((140, 102, 64), (150, 112, 70), (130, 94, 58))
IRON: RGB = (40, 42, 48)
GOLD: RGB = (228, 188, 72)
CRIMSON: RGB = (172, 34, 44)
LEAF: RGB = (46, 116, 48)
LEAF_LIGHT: RGB = (70, 146, 64)
POT: RGB = (168, 96, 64)
ALE: RGB = (236, 176, 74)
FOAM: RGB = (240, 232, 212)
LAMP: RGB = (255, 206, 112)


def to_world(lx: float, lz: float, cx: float, cz: float) -> tuple[float, float]:
    return cx - lz, cz + lx


def to_local(x: float, z: float, cx: float, cz: float) -> tuple[float, float]:
    return z - cz, cx - x


def terrace_collider(cx: float, cz: float, castle_half_z: float = 5.6) -> tuple[float, float, float, float]:
    """Solid box `(x, z, half_x, half_z)` for everyone on the ground. It runs on through the whole castle, so that the
    nearest way out of it is never back into the castle's own box."""
    return cx - 0.5 * (Z0 + Z1), cz + 0.5 * (X0 + castle_half_z), 0.5 * (Z1 - Z0), 0.5 * (castle_half_z - X0)


def terrace_deck(cx: float, cz: float) -> tuple[float, float, float, float]:
    """Walkable floor `(x, z, half_x, half_z)`. It stops short of the outer faces, so nobody beside the wall is lifted."""
    x0, x1, z0, z1 = X0 + 0.28, X1, Z0 + 0.28, Z1 - 0.28
    return cx - 0.5 * (z0 + z1), cz + 0.5 * (x0 + x1), 0.5 * (z1 - z0), 0.5 * (x1 - x0)


def entry(cx: float, cz: float) -> tuple[float, float, float]:
    """Where the player comes out of the tavern, looking south over the rail: `(x, z, facing)`."""
    return (*to_world(-6.15, DOOR_Z, cx, cz), 180.0)


def over_terrace(x: float, z: float, cx: float, cz: float, margin: float = 0.0) -> bool:
    lx, lz = to_local(x, z, cx, cz)
    return X0 - margin <= lx <= X1 + margin and Z0 - margin <= lz <= Z1 + margin


def near_door(x: float, z: float, cx: float, cz: float, radius: float = 1.35) -> bool:
    lx, lz = to_local(x, z, cx, cz)
    return math.hypot(lx - HALL_X, lz - DOOR_Z) <= radius


def resolve_on_terrace(x: float, z: float, cx: float, cz: float, radius: float) -> tuple[float, float]:
    """Keep a walker on the floor: inside the rails and out of the furniture."""
    lx, lz = to_local(x, z, cx, cz)
    x0, x1, z0, z1 = WALK
    r = min(radius, 0.5)                                     # a big companion still fits

    def railed(ax: float, az: float) -> tuple[float, float]:
        return max(x0 + r, min(x1 - r, ax)), max(z0 + r, min(z1 - r, az))

    lx, lz = railed(lx, lz)
    for fx0, fx1, fz0, fz1 in FURNITURE:
        nx, nz = max(fx0, min(fx1, lx)), max(fz0, min(fz1, lz))
        dx, dz = lx - nx, lz - nz
        d = math.hypot(dx, dz)
        if d >= r:
            continue
        if d > 1e-6:
            lx, lz = nx + dx / d * r, nz + dz / d * r
        else:                                                # right inside: leave by the nearest side that has floor
            ways = ((fx0 - r, lz), (fx1 + r, lz), (lx, fz0 - r), (lx, fz1 + r))
            ok = [w for w in ways if math.dist(railed(*w), w) < 1e-6] or list(ways)
            lx, lz = min(ok, key=lambda w: math.dist(w, (lx, lz)))
    return to_world(*railed(lx, lz), cx, cz)


def _mug(b: Any, x: float, z: float, y: float) -> None:
    b.span(x - 0.05, x + 0.05, y, y + 0.12, z - 0.05, z + 0.05, ALE)
    b.span(x - 0.057, x + 0.057, y + 0.12, y + 0.155, z - 0.057, z + 0.057, FOAM)


def _table(b: Any, x: float, z: float) -> None:
    y = DECK_Y
    b.span(x - 0.20, x + 0.20, y, y + 0.05, z - 0.20, z + 0.20, TIMBER)
    b.span(x - 0.06, x + 0.06, y + 0.05, y + 0.66, z - 0.06, z + 0.06, TIMBER)
    b.span(x - 0.36, x + 0.36, y + 0.66, y + 0.73, z - 0.27, z + 0.27, OAK)
    b.span(x - 0.27, x + 0.27, y + 0.664, y + 0.726, z - 0.36, z + 0.36, OAK)
    b.span(x - 0.045, x + 0.045, y + 0.73, y + 0.86, z - 0.045, z + 0.045, LAMP, glow=True, tag="core")
    _mug(b, x + 0.20, z - 0.16, y + 0.73)
    _mug(b, x - 0.18, z + 0.17, y + 0.73)
    for dx, dz in ((0.56, 0.0), (0.0, 0.56 if z < 0 else -0.56)):
        b.span(x + dx - 0.15, x + dx + 0.15, y + 0.38, y + 0.44, z + dz - 0.15, z + dz + 0.15, OAK)
        b.span(x + dx - 0.05, x + dx + 0.05, y, y + 0.38, z + dz - 0.05, z + dz + 0.05, TIMBER)


def _rail(b: Any, along: str, a0: float, a1: float, lo: float, hi: float, n: int) -> None:
    """Low wall with a coping and `n` merlons, over `lo..hi` across its run."""
    def put(u0: float, u1: float, y0: float, y1: float, grow: float, rgb: RGB) -> None:
        if along == "z":
            b.span(lo - grow, hi + grow, y0, y1, u0, u1, rgb)
        else:
            b.span(u0, u1, y0, y1, lo - grow, hi + grow, rgb)

    top = DECK_Y + RAIL_H
    put(a0, a1, 4.30, top, 0.0, STONE_MID)
    put(a0, a1, top, top + 0.08, 0.05, STONE_LIGHT)
    for i in range(n):
        c = a0 + (i + 0.5) * (a1 - a0) / n
        put(c - 0.24, c + 0.24, top + 0.08, top + 0.36, -0.02, STONE_MAIN)
        put(c - 0.27, c + 0.27, top + 0.36, top + 0.43, 0.02, STONE_LIGHT)


def emit_terrace(b: Any, ground: float) -> None:
    """Every box of the terrace, through the `span` and `ashlar` of `castle_growth._Boxes`."""
    # The block it stands on, down into the lawn
    b.span(X0, X1, ground, 4.04, Z0, Z1, CORE)
    b.span(X0 - 0.13, X1 - 0.05, ground, 0.40, Z0 - 0.13, Z1 + 0.13, STONE_MID)
    b.ashlar("x", X0, -1.0, Z0, Z1, 0.42, 3.88, 101)
    b.ashlar("z", Z1, 1.0, X0, -5.50, 0.42, 3.88, 104)
    b.ashlar("z", Z0, -1.0, X0, -5.50, 0.42, 3.88, 107)
    for zc in (-1.70, 0.90):                                 # blind arches with iron grilles
        for half, y0, y1, out, rgb in ((0.74, 0.40, 2.30, 0.07, STONE_LIGHT), (0.54, 2.30, 2.62, 0.07, STONE_LIGHT),
                                       (0.54, 0.42, 2.10, 0.10, DARK), (0.34, 2.10, 2.40, 0.10, DARK)):
            b.span(X0 - out, X0 + 0.02, y0, y1, zc - half, zc + half, rgb)
        for dz in (-0.36, -0.12, 0.12, 0.36):
            b.span(X0 - 0.14, X0 - 0.10, 0.44, 2.08, zc + dz - 0.025, zc + dz + 0.025, IRON)
        for y in (0.95, 1.65):
            b.span(X0 - 0.155, X0 - 0.14, y, y + 0.06, zc - 0.50, zc + 0.50, IRON)
    zc = -0.40                                               # the tavern's banner between them
    b.span(X0 - 0.13, X0 - 0.06, 3.50, 3.56, zc - 0.44, zc + 0.44, IRON)
    b.span(X0 - 0.11, X0 - 0.065, 1.95, 3.50, zc - 0.33, zc + 0.33, CRIMSON)
    b.span(X0 - 0.14, X0 - 0.11, 2.52, 3.02, zc - 0.14, zc + 0.10, GOLD)          # a tankard
    b.span(X0 - 0.135, X0 - 0.11, 2.64, 2.90, zc + 0.10, zc + 0.19, GOLD)
    b.span(X0 - 0.15, X0 - 0.11, 3.02, 3.12, zc - 0.16, zc + 0.12, FOAM)
    # Corbels and the slab
    for i in range(7):
        z = Z0 + 0.20 + i * (Z1 - Z0 - 0.40) / 6
        b.span(X0 - 0.14, X0 + 0.02, 3.88, 4.10, z - 0.12, z + 0.12, STONE_MID)
    for z, s in ((Z1, 1.0), (Z0, -1.0)):
        for i in range(4):
            x = X0 + 0.20 + i * 0.95
            za, zb = sorted((z - s * 0.02, z + s * 0.14))
            b.span(x - 0.12, x + 0.12, 3.88, 4.10, za, zb, STONE_MID)
    b.span(X0 - 0.18, X1 - 0.12, 4.10, 4.30, Z0 - 0.18, Z1 + 0.18, STONE_LIGHT)
    n = 10
    for i in range(n):                                       # planks run out from the hall
        z = Z0 + RAIL_T + i * (Z1 - Z0 - 2 * RAIL_T) / n
        w = (Z1 - Z0 - 2 * RAIL_T) / n
        b.span(X0 + RAIL_T, -5.24, 4.29, DECK_Y - 0.005 * (i % 2), z + 0.012, z + w - 0.012, PLANKS[i * 7 % 3])
    # Rails: the outer one between two corner posts that carry lanterns
    _rail(b, "z", Z0 + 0.36, Z1 - 0.36, X0, X0 + RAIL_T, 5)
    _rail(b, "x", X0 + 0.36, -5.50, Z1 - RAIL_T, Z1, 3)
    _rail(b, "x", X0 + 0.36, -5.50, Z0, Z0 + RAIL_T, 3)
    for z in (Z0 + 0.15, Z1 - 0.15):
        x, y = X0 + 0.15, DECK_Y
        b.span(x - 0.21, x + 0.21, 4.30, y + 1.00, z - 0.21, z + 0.21, STONE_MAIN)
        b.span(x - 0.26, x + 0.26, y + 1.00, y + 1.09, z - 0.26, z + 0.26, STONE_LIGHT)
        b.span(x - 0.12, x + 0.12, y + 1.09, y + 1.14, z - 0.12, z + 0.12, IRON)
        b.span(x - 0.09, x + 0.09, y + 1.14, y + 1.36, z - 0.09, z + 0.09, LAMP, glow=True, tag="core")
        b.span(x - 0.13, x + 0.13, y + 1.40, y + 1.46, z - 0.13, z + 0.13, IRON)
        for sx, sz in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
            b.span(x + sx * 0.105 - 0.015, x + sx * 0.105 + 0.015, y + 1.14, y + 1.40,
                   z + sz * 0.105 - 0.015, z + sz * 0.105 + 0.015, IRON)
    # The door back into the tavern
    x, z, y = HALL_X, DOOR_Z, DECK_Y
    b.span(x - 0.07, x + 0.02, y, y + 1.52, z - 0.42, z + 0.42, TIMBER)
    b.span(x - 0.10, x - 0.07, y + 0.02, y + 1.42, z - 0.33, z + 0.33, OAK)
    for dz in (-0.11, 0.11):
        b.span(x - 0.114, x - 0.09, y + 0.04, y + 1.40, z + dz - 0.012, z + dz + 0.012, TIMBER)
    for dy in (0.28, 1.08):
        b.span(x - 0.130, x - 0.09, y + dy, y + dy + 0.07, z - 0.31, z + 0.31, IRON)
    b.span(x - 0.16, x - 0.10, y + 0.68, y + 0.75, z + 0.20, z + 0.27, GOLD)
    b.span(x - 0.42, x - 0.07, y, y + 0.05, z - 0.40, z + 0.40, STONE_MID)
    # Keg rack, potted tree, tables
    for zk in (-2.24, -1.86):
        b.span(-6.02, -5.54, y + 0.10, y + 0.46, zk - 0.18, zk + 0.18, OAK)
        for xb in (-5.94, -5.68):
            b.span(xb, xb + 0.05, y + 0.085, y + 0.475, zk - 0.196, zk + 0.196, IRON)
        b.span(-6.09, -6.02, y + 0.20, y + 0.25, zk - 0.025, zk + 0.025, GOLD)
    b.span(-6.02, -5.54, y + 0.48, y + 0.84, -2.23, -1.87, OAK)
    for xb in (-5.94, -5.68):
        b.span(xb, xb + 0.05, y + 0.465, y + 0.855, -2.246, -1.854, IRON)
    b.span(-5.98, -5.58, y, y + 0.10, -2.40, -1.70, TIMBER)
    b.span(-5.93, -5.53, y, y + 0.36, 1.40, 1.80, POT)
    b.span(-5.97, -5.51, y + 0.36, y + 0.42, 1.37, 1.84, POT)
    b.span(-5.77, -5.69, y + 0.42, y + 0.66, 1.56, 1.64, TIMBER)
    b.span(-5.97, -5.53, y + 0.66, y + 1.06, 1.39, 1.81, LEAF)
    b.span(-5.88, -5.60, y + 1.06, y + 1.34, 1.46, 1.74, LEAF_LIGHT)
    for tx, tz in TABLES:
        _table(b, tx, tz)
