"""The wood and the ore field beside every frontier fort: the reason somebody built a fort there in the first place.

Both are tokens of what the land holds, not a forest and a quarry: a small grove, and a mine with a few outcrops.
The wood lies West (local -X) and the ore field East (+X) of all eight sites, whoever holds them and whether or not a
crew works there. `field_layout` is pure and deterministic; `WorldData.fort_fields` keeps one result per site, which the
colliders, the 3D model (`field_boxes`) and the visible crew (`work_spots`) all share.
"""
from __future__ import annotations

import math
import random
import zlib
from dataclasses import dataclass
from typing import Callable

from core.frontier_outposts_site import FIELD_X, FIELD_Z, OutpostSiteSpec, local_to_world
from world.frontier_outposts_visuals import (
    AMETHYST_ORE, BRASS_GOLD, COPPER_ORE, IRON_DARK, IRON_MID, LANTERN_GLOW, SOOT_BLACK, TIMBER_DARK, TIMBER_MID,
    TIMBER_WARM, BoxSpec, GroundFn, _clamp_rgb, _spec, _tower_ground, placed,
)

RGB = tuple[int, int, int]
ClearFn = Callable[[float, float, float], bool]      # world (x, z, radius) -> dry, level and free of everything else

_COLS, _ROWS = 5, 8                                  # places to try in each field, taken from the middle of the near edge outwards
_TREES, _OUTCROPS = 10, 4                            # how many of them are filled; the crew needs about 4 of each to work at
_CUT_WOOD: RGB = (222, 188, 132)
_SNOW: RGB = (232, 238, 246)
_IRON_ORE: RGB = (188, 122, 96)
_ORES: tuple[RGB, ...] = (COPPER_ORE, BRASS_GOLD, AMETHYST_ORE, _IRON_ORE)

# biome -> (tree shape, bark, leaf tones from the bottom tier up, rock)
_LOOKS: dict[str, tuple[str, RGB, tuple[RGB, RGB, RGB], RGB]] = {
    "badlands": ("flat", (120, 82, 56), ((112, 118, 58), (132, 136, 66), (150, 152, 78)), (150, 92, 68)),
    "dark_forest": ("broad", (72, 54, 42), ((38, 74, 50), (48, 90, 58), (60, 106, 66)), (92, 98, 94)),
    "taiga": ("pine", (88, 62, 44), ((40, 82, 70), (50, 98, 80), (62, 114, 90)), (112, 122, 138)),
    "dwarven": ("pine", (92, 64, 44), ((54, 92, 56), (66, 108, 62), (80, 124, 70)), (102, 104, 114)),
    "coast": ("broad", (124, 92, 60), ((78, 130, 70), (96, 150, 78), (118, 170, 90)), (152, 142, 122)),
    "hollow": ("broad", (84, 66, 88), ((62, 94, 112), (78, 116, 128), (102, 142, 144)), (104, 92, 118)),
    "savannah": ("flat", (126, 90, 58), ((122, 128, 56), (142, 146, 64), (162, 164, 78)), (164, 118, 80)),
}


@dataclass(frozen=True)
class FieldItem:
    """One tree, stump, rock or fixture, in the fort's local frame."""

    kind: str           # tree | stump | logs | outcrop | mine | cart
    x: float
    z: float
    size: float
    yaw: float
    radius: float       # solid circle; 0 = walk through


def _open_side(item: FieldItem) -> float:
    return item.x - math.copysign(item.radius + 0.75, item.x)


def field_layout(site: OutpostSiteSpec, clear: ClearFn) -> tuple[FieldItem, ...]:
    """Everything growing or lying in both fields of `site`, on spots that `clear` allows."""
    rng = random.Random(zlib.crc32(f"field|{site.site_id}".encode("utf-8")))
    out: list[FieldItem] = []

    def add(kind: str, x: float, z: float, size: float, yaw: float, radius: float, berth: float) -> bool:
        if not clear(*local_to_world(site, x, z), berth):
            return False
        out.append(FieldItem(kind, round(x, 3), round(z, 3), round(size, 3), round(yaw, 1), radius))
        return True

    x_step = (FIELD_X[1] - FIELD_X[0] - 1.6) / (_COLS - 1)
    z_step = (FIELD_Z[1] - FIELD_Z[0] - 1.6) / (_ROWS - 1)
    # The mine goes in first, at the back of the ore field, so that the outcrops leave room for it and its rails
    mine_z = next((z for z in (-1.4, 2.6, -5.2) if add("mine", 18.6, z, 1.0, 90.0, 2.3, 1.9)), None)
    if mine_z is not None:
        add("cart", 13.9, mine_z, 1.0, 90.0, 0.55, 0.8)
    cells = []
    for col in range(_COLS):
        for row in range(_ROWS):
            x = FIELD_X[0] + 0.8 + col * x_step + rng.uniform(-0.4, 0.4)
            z = FIELD_Z[0] + 0.8 + row * z_step + rng.uniform(-0.45, 0.45)
            cells.append((col, row, x, z, rng.uniform(0.82, 1.28), rng.uniform(-40.0, 40.0)))
    trees = outcrops = 0
    mid_z = (FIELD_Z[0] + FIELD_Z[1]) * 0.5
    for col, row, x, z, size, yaw in sorted(cells, key=lambda c: math.hypot(c[2] - FIELD_X[0], c[3] - mid_z)):
        if col == 0 and row == _ROWS // 2:                   # the felled edge of the wood
            add("stump", -x, z, size, yaw, 0.30, 0.7)
            add("logs", -x - 0.1, z + 1.0, size, 90.0 + yaw * 0.3, 0.0, 0.7)
        elif trees < _TREES:
            trees += add("tree", -x, z, size * (0.92 if col == 0 else 1.08), yaw, 0.32, 0.9)
    ore_z = mid_z if mine_z is None else mine_z
    for col, row, x, z, size, yaw in sorted(cells, key=lambda c: math.hypot(c[2] - FIELD_X[0], c[3] - ore_z)):
        if outcrops < _OUTCROPS and (col + row) % 2 == 0 and (
                mine_z is None or abs(z - mine_z) > (1.5 if x < 14.8 else 3.3)):
            outcrops += add("outcrop", x, z, size, yaw * 2.0, round(0.72 * size, 3), 1.0)
    return tuple(out)


def work_spots(items: tuple[FieldItem, ...], kind: str) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Local `(where to stand, what to face)` at the items of `kind` along the edge nearest the fort."""
    edge = sorted((i for i in items if i.kind == kind), key=lambda i: abs(i.x))[:8]
    solid = [i for i in items if i.radius > 0.0]
    out = []
    for item in sorted(edge, key=lambda i: i.z):
        x, z = _open_side(item), item.z
        if all(math.hypot(o.x - x, o.z - z) > o.radius + 0.55 for o in solid):
            out.append(((x, z), (item.x, z)))
    return out


# --- Models, round (0, 0) with the front to the South (-Z) -------------------------------------------------------
def _tree(b: list[BoxSpec], shape: str, bark: RGB, leaves: tuple[RGB, RGB, RGB], snowy: bool) -> None:
    lo, mid, hi = leaves
    if shape == "pine":
        b.append(_spec((0.0, 0.55, 0.0), (0.30, 2.10, 0.30), bark))
        for y, w, h, rgb in ((1.18, 1.62, 0.62, lo), (1.76, 1.28, 0.60, mid), (2.32, 0.94, 0.58, lo), (2.86, 0.60, 0.56, hi)):
            b.append(_spec((0.0, y, 0.0), (w, h, w), rgb))
            if snowy:
                b.append(_spec((0.0, y + h * 0.5 + 0.02, 0.0), (w - 0.16, 0.08, w - 0.16), _SNOW))
        b.append(_spec((0.0, 3.26, 0.0), (0.28, 0.42, 0.28), _SNOW if snowy else hi))
        return
    if shape == "flat":                                      # umbrella thorn of the dry country
        b.append(_spec((0.0, 0.62, 0.0), (0.27, 2.24, 0.27), bark))
        b.append(_spec((0.26, 1.66, 0.04), (0.15, 0.96, 0.15), bark, rot=(0.0, 0.0, 34.0)))
        b.append(_spec((-0.24, 1.70, -0.05), (0.15, 0.90, 0.15), bark, rot=(0.0, 0.0, -34.0)))
        b.append(_spec((0.0, 2.10, 0.0), (2.06, 0.32, 1.86), lo))
        b.append(_spec((0.14, 2.36, 0.08), (1.52, 0.30, 1.42), mid))
        b.append(_spec((-0.10, 2.58, -0.06), (0.92, 0.26, 0.88), hi))
        return
    b.append(_spec((0.0, 0.50, 0.0), (0.34, 2.00, 0.34), bark))
    b.append(_spec((0.0, 0.05, 0.0), (0.50, 0.40, 0.50), _clamp_rgb(bark, -10)))
    b.append(_spec((0.0, 1.70, 0.0), (1.62, 0.86, 1.56), lo))
    b.append(_spec((0.30, 1.96, -0.24), (1.18, 0.78, 1.20), _clamp_rgb(lo, 8)))
    b.append(_spec((-0.10, 2.34, 0.08), (1.20, 0.72, 1.16), mid))
    b.append(_spec((0.05, 2.82, 0.0), (0.72, 0.52, 0.70), hi))


def _stump(b: list[BoxSpec], bark: RGB) -> None:
    b.append(_spec((0.0, 0.02, 0.0), (0.46, 0.66, 0.46), bark))
    b.append(_spec((0.0, 0.345, 0.0), (0.38, 0.05, 0.38), _CUT_WOOD))
    b.append(_spec((0.0, 0.36, 0.0), (0.20, 0.05, 0.20), _clamp_rgb(_CUT_WOOD, -26)))
    for x, z, ry in ((0.42, -0.30, 25.0), (-0.36, -0.40, -50.0), (0.16, -0.50, 80.0)):       # chips
        b.append(_spec((x, 0.02, z), (0.16, 0.08, 0.10), _CUT_WOOD, rot=(0.0, ry, 0.0)))


def _log_pile(b: list[BoxSpec], bark: RGB) -> None:
    for i, (ox, oy) in enumerate(((-0.28, 0.10), (0.0, 0.11), (0.28, 0.10), (-0.14, 0.33), (0.14, 0.335), (0.0, 0.56))):
        length = 1.46 - 0.05 * i
        b.append(_spec((ox, oy, 0.0), (0.25, 0.25, length), _clamp_rgb(bark, 7 * (i % 3))))
        b.append(_spec((ox, oy, 0.0), (0.17, 0.17, length + 0.04), _CUT_WOOD))


def _boulder(b: list[BoxSpec], x: float, z: float, w: float, h: float, d: float, yaw: float, rgb: RGB,
             ore: RGB | None, lumps: tuple[tuple[float, float, float], ...] = ()) -> None:
    """A sunk rock, with ore bulging out of its South, East and top faces at `lumps` (`(face, along, up)`, 0..1)."""
    sunk = 0.34 + 0.13 * w                                   # no two undersides at the same depth
    part = [_spec((0.0, (h - sunk) * 0.5, 0.0), (w, h + sunk, d), rgb)]
    for face, along, up in lumps:
        s = 0.24 + 0.05 * along
        if face == 0:                                        # front
            pos, size = ((along - 0.5) * (w - s), h * up, -d * 0.5), (s, s * 0.9, 0.15)
        elif face == 1:                                      # side
            pos, size = (w * 0.5, h * up, (along - 0.5) * (d - s)), (0.15, s * 0.9, s)
        else:                                                # top
            pos, size = ((along - 0.5) * (w - s), h, (up - 0.5) * (d - s)), (s, 0.17, s * 0.9)
        part.append(_spec(pos, size, ore or rgb))
        if face == 2:
            part.append(_spec((pos[0], h + 0.10, pos[2]), (s * 0.55, 0.14, s * 0.5), _clamp_rgb(ore or rgb, 34)))
    b.extend(placed(part, x, 0.0, z, yaw=yaw))


def _outcrop(b: list[BoxSpec], rock: RGB, ore: RGB) -> None:
    dark, pale = _clamp_rgb(rock, -20), _clamp_rgb(rock, 16)
    _boulder(b, -0.12, 0.14, 1.06, 0.98, 0.96, 12.0, rock, ore,
             ((0, 0.20, 0.66), (0, 0.74, 0.42), (1, 0.40, 0.62), (2, 0.30, 0.35)))
    _boulder(b, 0.52, -0.20, 0.72, 0.56, 0.70, -21.0, dark, ore, ((0, 0.42, 0.56), (1, 0.55, 0.50), (2, 0.55, 0.52)))
    _boulder(b, -0.56, -0.34, 0.56, 0.38, 0.52, 34.0, pale, ore, ((2, 0.48, 0.44),))
    for x, z, s, ry in ((0.10, -0.74, 0.20, 18.0), (0.78, 0.44, 0.24, 52.0), (-0.84, 0.22, 0.18, -30.0)):
        b.append(_spec((x, s * 0.3, z), (s, s, s), pale, rot=(0.0, ry, 0.0)))
    b.append(_spec((-0.18, 0.06, -0.80), (0.19, 0.17, 0.18), ore, rot=(0.0, 40.0, 0.0)))


def _mine(b: list[BoxSpec], rock: RGB) -> None:
    """A rocky knoll with a timbered adit in its South face, a spoil heap and rails running out of it."""
    dark, pale = _clamp_rgb(rock, -16), _clamp_rgb(rock, 14)
    _boulder(b, 0.0, 0.95, 3.90, 2.16, 2.50, 3.0, rock, COPPER_ORE, ((2, 0.16, 0.40), (1, 0.62, 0.66)))
    _boulder(b, -1.42, -0.04, 1.36, 1.72, 1.60, -10.0, dark, BRASS_GOLD, ((0, 0.24, 0.72), (0, 0.66, 0.40), (2, 0.40, 0.50)))
    _boulder(b, 1.46, 0.02, 1.30, 1.50, 1.52, 13.0, dark, AMETHYST_ORE, ((0, 0.62, 0.70), (0, 0.24, 0.46), (2, 0.58, 0.40)))
    _boulder(b, 0.34, 1.10, 2.36, 3.02, 1.74, -8.0, pale, AMETHYST_ORE, ((0, 0.72, 0.86), (2, 0.34, 0.50)))
    _boulder(b, -0.92, 1.50, 1.20, 2.62, 1.20, 21.0, rock, _IRON_ORE, ((0, 0.42, 0.90),))
    b.append(_spec((0.0, 0.66, -0.34), (1.06, 1.36, 0.36), SOOT_BLACK))                    # the dark way in
    for s in (-1.0, 1.0):
        b.append(_spec((s * 0.62, 0.62, -0.56), (0.20, 1.64, 0.22), TIMBER_DARK))
    b.append(_spec((0.0, 1.54, -0.58), (1.72, 0.24, 0.28), TIMBER_WARM))
    b.append(_spec((0.0, 1.80, -0.44), (1.50, 0.12, 0.50), TIMBER_MID))
    b.append(_spec((0.42, 1.28, -0.70), (0.04, 0.22, 0.04), IRON_DARK))
    b.append(_spec((0.42, 1.10, -0.70), (0.15, 0.19, 0.15), LANTERN_GLOW, emissive=True))
    for x, z, s, ry in ((-1.10, -1.24, 0.38, 24.0), (-1.46, -1.06, 0.30, -12.0), (-0.88, -1.02, 0.25, 50.0), (1.24, -1.16, 0.34, 33.0)):
        b.append(_spec((x, s * 0.36, z), (s, s, s), pale, rot=(0.0, ry, 0.0)))


def _rail_piece(b: list[BoxSpec]) -> None:
    """Half a unit of track; pieces are laid one by one so that the line follows the ground."""
    b.append(_spec((0.0, 0.02, 0.0), (0.80, 0.14, 0.15), TIMBER_DARK))
    for s in (-1.0, 1.0):
        b.append(_spec((s * 0.24, 0.12, 0.0), (0.06, 0.08, 0.50), IRON_MID))


def _cart(b: list[BoxSpec]) -> None:
    for sx in (-1.0, 1.0):
        for z in (-0.27, 0.27):
            b.append(_spec((sx * 0.245, 0.25, z), (0.09, 0.24, 0.24), IRON_DARK))
    b.append(_spec((0.0, 0.40, 0.0), (0.44, 0.10, 0.86), TIMBER_DARK))
    b.append(_spec((0.0, 0.64, 0.0), (0.62, 0.42, 0.94), IRON_MID))
    b.append(_spec((0.0, 0.83, 0.0), (0.69, 0.07, 1.01), IRON_DARK))
    for x, y, z, rgb, ry in ((-0.12, 0.90, -0.24, COPPER_ORE, 20.0), (0.12, 0.925, 0.02, BRASS_GOLD, 48.0),
                             (-0.10, 0.88, 0.24, AMETHYST_ORE, -18.0)):
        b.append(_spec((x, y, z), (0.26, 0.24, 0.25), rgb, rot=(0.0, ry, 0.0)))


def field_boxes(site: OutpostSiteSpec, items: tuple[FieldItem, ...], ground: GroundFn) -> list[BoxSpec]:
    """The 3D model of both fields, every piece on its own ground."""
    shape, bark, leaves, rock = _LOOKS.get(site.primary_biome, _LOOKS["coast"])
    out: list[BoxSpec] = []
    planes: list[tuple[float, float, float, float, float]] = []      # (side, height, x, z, reach) of every level face so far
    for n, item in enumerate(items):
        part: list[BoxSpec] = []
        lift = 0.0
        if item.kind == "tree":
            _tree(part, shape, bark, tuple(_clamp_rgb(c, (n % 4) * 5 - 8) for c in leaves), site.primary_biome == "taiga")
        elif item.kind == "stump":
            _stump(part, bark)
        elif item.kind == "logs":
            _log_pile(part, bark)
        elif item.kind == "outcrop":
            _outcrop(part, _clamp_rgb(rock, (n % 3) * 7 - 7), _ORES[(n * 7 + zlib.crc32(site.site_id.encode())) % len(_ORES)])
        elif item.kind == "mine":
            _mine(part, rock)
            _lay_rails(out, item, ground)
        elif item.kind == "cart":
            _cart(part)
            lift = 0.10
        g = ground(item.x, item.z) if item.radius < 1.0 else _tower_ground(ground, item.x, item.z, 1.2, min) + 0.12
        out.extend(_unflush(placed(part, item.x, g + lift, item.z, item.size, item.yaw), planes))
    return out


def _unflush(part: list[BoxSpec], planes: list[tuple[float, float, float, float, float]]) -> list[BoxSpec]:
    """Sink `part` a little until none of its level faces lies flush with a neighbour's: crowns grow into each other."""
    faces = [
        (side, p[1] + side * sc[1] * 0.5, p[0], p[2], math.hypot(sc[0], sc[2]) * 0.5)
        for p, sc, _rgb, rot, _em, _tag in part if not (rot[0] or rot[2]) for side in (-1.0, 1.0)
    ]
    near = [y - oy for side, y, x, z, r in faces for oside, oy, ox, oz, oreach in planes
            if side == oside and abs(y - oy) < 0.30 and math.hypot(x - ox, z - oz) < r + oreach]
    drop = next((k * 0.012 for k in range(24) if all(abs(gap - k * 0.012) >= 0.0061 for gap in near)), 0.0)
    planes.extend((side, y - drop, x, z, r) for side, y, x, z, r in faces)
    return [((p[0], p[1] - drop, p[2]), *rest) for p, *rest in part]


def _lay_rails(out: list[BoxSpec], mine: FieldItem, ground: GroundFn) -> None:
    x = mine.x - 0.9
    while x > FIELD_X[0] + 1.6:
        piece: list[BoxSpec] = []
        _rail_piece(piece)
        slope = math.degrees(math.atan2(ground(x + 0.25, mine.z) - ground(x - 0.25, mine.z), 0.5))
        laid = [_spec(p, sc, rgb, rot=(slope, 0.0, 0.0)) for p, sc, rgb, *_ in piece]
        out.extend(placed(laid, x, ground(x, mine.z) + 0.03, mine.z, yaw=-90.0))
        x -= 0.5
