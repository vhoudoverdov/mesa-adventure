"""3D models for the buildings raised on a fort's plots (`core/fort_works.py`): Fort Works, Great Works, raider works.

Pure `BoxSpec` tuples like `world/frontier_outposts_visuals.py`, which batches them into the fort's own mesh. Every
building is staked out first and then rises, course by course, out of its own finished model (`_built_up_to`) inside
scaffolding. Models are laid out round `(0, 0)` with the front to the South (-Z); `works_boxes` scales, turns and moves
them to their plot against the fort's walls.
"""
from __future__ import annotations

import math
from typing import Callable

from core.fort_works import HERB_BED, PHASES, PlotView, plot_place, plot_pose
from world.frontier_outposts_visuals import (
    AMETHYST_ORE, BONE_AGED, BONE_PALE, BRASS, BRASS_GOLD, CANVAS_CREAM, COPPER_ORE, FLAME_CORE, FLAME_OUTER, IRON_DARK,
    IRON_MID, LANTERN_GLOW, LEATHER_BROWN, RAIDER_CRIMSON, RAIDER_TATTER, ROPE_HEMP, SHINGLE_BASE, SHINGLE_SUB,
    SOOT_BLACK, STEEL_BRIGHT, STONE_BASE, STONE_CHAR, STONE_CURB, STONE_QUOIN, TIMBER_DARK,
    TIMBER_MID, TIMBER_PALE, TIMBER_WARM, WICKER, BoxSpec, GroundFn, _clamp_rgb, _emit_battlements, _emit_masonry_block,
    _emit_shingled_gable_roof, _spec, _tower_ground, placed,
)

RGB = tuple[int, int, int]

_PLASTER: RGB = (222, 212, 188)
_LEAF: RGB = (86, 142, 78)
_CROSS: RGB = (70, 148, 88)
_AWNING: RGB = (182, 58, 52)
_SAND: RGB = (188, 164, 118)
_ROYAL: RGB = (56, 78, 148)
_HIDE: RGB = (176, 140, 98)


def _pad(b: list[BoxSpec], hx: float, hz: float, rgb: RGB = STONE_BASE) -> None:
    """Sunk foundation slab with a lighter kerb; its top is at y = 0.16."""
    b.append(_spec((0.0, -0.32, 0.0), (hx * 2, 0.80, hz * 2), rgb))
    b.append(_spec((0.0, 0.12, 0.0), (hx * 2 - 0.12, 0.08, hz * 2 - 0.12), _clamp_rgb(rgb, 18)))


def _plank_wall(b: list[BoxSpec], cx: float, cz: float, w: float, h: float, y0: float, rgb: RGB, *, side: bool = False,
                boards: int = 5) -> None:
    """Upright boards in two tones, every other one a touch prouder. `side` runs the wall along Z."""
    bw = w / boards
    if side:                                    # side walls end just inside the front and back ones
        y0, h = y0 + 0.015, h - 0.03
    for i in range(boards):
        along = -w * 0.5 + bw * (i + 0.5)
        thick = 0.10 if i % 2 else 0.13
        size = (thick, h, bw) if side else (bw, h, thick)
        pos = (cx, y0 + h * 0.5, cz + along) if side else (cx + along, y0 + h * 0.5, cz)
        b.append(_spec(pos, size, _clamp_rgb(rgb, -10 if i % 2 else 6)))


def _hut(b: list[BoxSpec], cx: float, cz: float, w: float, d: float, h: float, wall: RGB, tag: str, *,
         roof: tuple[RGB, RGB] = (SHINGLE_SUB, SHINGLE_BASE), door: float = 0.36) -> None:
    """Boarded hut on the slab (y = 0.16) with corner posts, a door in the South wall and a shingled gable roof."""
    y0, ix, iz = 0.15, w * 0.5 - 0.08, d * 0.5 - 0.08
    _plank_wall(b, cx, cz - iz, w - 0.26, h, y0, wall)
    _plank_wall(b, cx, cz + iz, w - 0.26, h, y0, wall)
    _plank_wall(b, cx - ix, cz, d - 0.26, h, y0, wall, side=True, boards=4)
    _plank_wall(b, cx + ix, cz, d - 0.26, h, y0, wall, side=True, boards=4)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            b.append(_spec((cx + sx * ix, y0 + h * 0.5 + 0.02, cz + sz * iz), (0.18, h + 0.06, 0.18), TIMBER_DARK))
    front = cz - iz - 0.065
    b.append(_spec((cx, y0 + 0.36, front - 0.012), (door + 0.14, 0.78, 0.05), TIMBER_DARK))
    b.append(_spec((cx, y0 + 0.33, front - 0.036), (door, 0.68, 0.04), TIMBER_WARM))
    b.append(_spec((cx + door * 0.32, y0 + 0.33, front - 0.066), (0.05, 0.05, 0.03), BRASS))
    _emit_shingled_gable_roof(b, cx=cx, cz=cz, eave_y=y0 + h - 0.02, span_x=w + 0.18, half_span_z=d * 0.5 + 0.12,
                              pitch_deg=34.0, sub_rgb=roof[0], tile_rgb=roof[1], courses=2, cols=3, seed_tag=tag)


def _barrel(b: list[BoxSpec], x: float, z: float, y: float = 0.0, h: float = 0.42) -> None:
    b.append(_spec((x, y + h * 0.5, z), (0.28, h, 0.28), TIMBER_WARM))
    b.append(_spec((x, y + h * 0.24, z), (0.31, 0.05, 0.31), IRON_DARK))
    b.append(_spec((x, y + h * 0.78, z), (0.31, 0.05, 0.31), IRON_DARK))


def _crate(b: list[BoxSpec], x: float, z: float, y: float = 0.0, s: float = 0.34) -> None:
    b.append(_spec((x, y + s * 0.5, z), (s, s, s), TIMBER_PALE))
    b.append(_spec((x, y + s * 0.5, z), (s + 0.03, 0.07, s + 0.03), TIMBER_MID))


def _logs(b: list[BoxSpec], x: float, z: float, y: float = 0.0, length: float = 0.9) -> None:
    for i, (ox, oy) in enumerate(((-0.17, 0.09), (0.0, 0.095), (0.17, 0.09), (-0.085, 0.24), (0.085, 0.245))):
        b.append(_spec((x + ox, y + oy, z), (0.16, 0.16, length - 0.03 * i), _clamp_rgb(TIMBER_WARM, -12 * (i % 3))))


# --- Building sites -------------------------------------------------------------------------------------------
def _staked_out(b: list[BoxSpec], hx: float, hz: float, hostile: bool) -> None:
    """Phase 0: stakes, rope and the first load of timber."""
    wood = TIMBER_DARK if hostile else TIMBER_MID
    x, z = hx - 0.08, hz - 0.08
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            b.append(_spec((sx * x, 0.16, sz * z), (0.09, 0.72, 0.09), wood))
        b.append(_spec((sx * x, 0.36, 0.0), (0.035, 0.035, z * 2 - 0.10), ROPE_HEMP))
    for sz in (-1.0, 1.0):
        b.append(_spec((0.0, 0.36, sz * z), (x * 2 - 0.10, 0.035, 0.035), ROPE_HEMP))
    b.append(_spec((0.0, -0.05, 0.0), (x * 1.6, 0.16, z * 1.6), (112, 88, 62)))
    _logs(b, -0.24, 0.05, 0.03, length=z * 1.1)
    _crate(b, 0.34, 0.18, 0.03, 0.28)


def _half_height(box: BoxSpec) -> float:
    """Half the vertical extent of a box, however it is tilted."""
    _p, (sx, sy, sz), _rgb, (rx, _ry, rz), _em, _tag = box
    crx, srx = abs(math.cos(math.radians(rx))), abs(math.sin(math.radians(rx)))
    crz, srz = abs(math.cos(math.radians(rz))), abs(math.sin(math.radians(rz)))
    return 0.5 * (sx * srz * crx + sy * crz * crx + sz * srx)


def _built_up_to(model: list[BoxSpec], cut: float) -> list[BoxSpec]:
    """The part of a finished model below `cut`: upright boxes are cut off there, tilted ones wait until they fit."""
    out: list[BoxSpec] = []
    tops: list[tuple[float, float, float, float, float]] = []       # (top, x, z, half_x, half_z)

    def reach(box: BoxSpec) -> tuple[float, float, float, float]:
        (x, _y, z), (sx, _sy, sz), _rgb, rot, _em, _tag = box
        if any(rot):
            sx = sz = math.hypot(sx, sz)
        return x, z, sx * 0.5, sz * 0.5

    rising: list[BoxSpec] = []
    for box in model:
        pos, _size, _rgb, rot, emissive, _tag = box
        if emissive:                                                # fires and lamps are lit on the last day
            continue
        half = _half_height(box)
        if pos[1] + half <= cut:
            out.append(box)
            tops.append((pos[1] + half, *reach(box)))
        elif pos[1] - half < cut - 0.08 and not (rot[0] or rot[2]):
            rising.append(box)
    for box in rising:                                              # uneven tops, so no two that touch are flush
        (x, y, z), (sx, sy, sz), rgb, rot, em, tag = box
        bx, bz, hx, hz = reach(box)
        near = [t for t, ox, oz, ohx, ohz in tops if abs(ox - bx) < ohx + hx and abs(oz - bz) < ohz + hz]
        top = cut
        while any(abs(top - t) < 0.013 for t in near):
            top -= 0.014
        base = y - sy * 0.5
        if top - base < 0.05:
            continue
        out.append(_spec((x, (base + top) * 0.5, z), (sx, top - base, sz), rgb, rot, em, tag))
        tops.append((top, bx, bz, hx, hz))
    return out


def _scaffold(b: list[BoxSpec], hx: float, hz: float, top: float, left: float) -> None:
    """Poles, walkways and a ladder round the rising building, with the goods still to be used (`left`, 0..1) in front."""
    x, z = hx + 0.03, hz + 0.03
    back = hz - 0.07                                                # the fort wall is right behind: stay clear of it
    for sx in (-1.0, 1.0):
        for pz in (-z, back):
            b.append(_spec((sx * x, top * 0.5 + 0.13, pz), (0.075, top + 0.58, 0.075), TIMBER_PALE))
    y = 0.79
    while y < top + 0.20:
        for pz, wide in ((-z - 0.02, 0.19), (back, 0.12)):
            b.append(_spec((0.0, y, pz), (x * 2 + 0.20, 0.045, wide), _clamp_rgb(TIMBER_PALE, -14)))
        for sx in (-1.0, 1.0):
            b.append(_spec((sx * x, y - 0.07, (back - z) * 0.5), (0.05, 0.05, z + back - 0.10), TIMBER_PALE))
        y += 0.72
    b.append(_spec((x - 0.42, top * 0.5 + 0.10, -z - 0.17), (0.045, top + 0.42, 0.05), TIMBER_WARM, rot=(5.0, 0.0, 0.0)))
    b.append(_spec((x - 0.20, top * 0.5 + 0.10, -z - 0.17), (0.045, top + 0.42, 0.05), TIMBER_WARM, rot=(5.0, 0.0, 0.0)))
    rung = 0.22
    while rung < top + 0.1:
        b.append(_spec((x - 0.31, rung, -z - 0.17 + (rung - top * 0.5) * -0.087), (0.20, 0.035, 0.022), TIMBER_MID))
        rung += 0.24
    for i in range(round(left * 4)):                                # planks waiting on the ground
        b.append(_spec((-0.30 + 0.02 * i, 0.03 + i * 0.066, -z - 0.20), (0.74 - 0.05 * i, 0.06, 0.20 - 0.02 * i), TIMBER_WARM))


# --- Fort Works -----------------------------------------------------------------------------------------------
def _storehouse(b: list[BoxSpec]) -> None:
    _pad(b, 0.78, 0.72)
    _hut(b, 0.0, 0.14, 1.34, 1.00, 1.18, TIMBER_WARM, "store", door=0.52)
    _barrel(b, -0.55, -0.55, 0.14)
    _barrel(b, 0.60, -0.50, 0.13, 0.36)
    _crate(b, 0.29, -0.56, 0.15, 0.24)
    b.append(_spec((0.0, 1.62, -0.62), (0.09, 0.09, 0.52), TIMBER_DARK))        # hoist beam and hook
    b.append(_spec((0.0, 1.36, -0.80), (0.03, 0.46, 0.03), ROPE_HEMP))
    b.append(_spec((0.0, 1.10, -0.80), (0.09, 0.09, 0.07), IRON_MID))


def _cottages(b: list[BoxSpec]) -> None:
    _pad(b, 0.79, 0.74, (128, 116, 96))
    _hut(b, -0.38, 0.22, 0.70, 0.80, 0.86, _PLASTER, "cot_a", roof=((118, 84, 44), (176, 132, 70)), door=0.24)
    _hut(b, 0.40, -0.10, 0.66, 0.78, 0.80, (204, 186, 152), "cot_b", roof=((104, 48, 38), (158, 74, 54)), door=0.24)
    for x, z, h in ((-0.56, 0.42, 1.78), (0.58, 0.14, 1.66)):
        b.append(_spec((x, h * 0.5 + 0.2, z), (0.17, h, 0.17), STONE_BASE))
        b.append(_spec((x, h + 0.22, z), (0.23, 0.08, 0.23), STONE_CURB))
    for x in (-0.62, -0.44, -0.26):                                              # vegetable patch
        b.append(_spec((x, 0.22, -0.56), (0.10, 0.15, 0.17), _LEAF))


def _market(b: list[BoxSpec]) -> None:
    _pad(b, 0.79, 0.74, (138, 124, 104))
    for x in (-0.66, 0.66):
        b.append(_spec((x, 0.86, -0.46), (0.09, 1.46, 0.09), TIMBER_DARK))
        b.append(_spec((x, 1.06, 0.46), (0.09, 1.86, 0.09), TIMBER_DARK))
    for i in range(7):                                                           # striped awning, lower in front
        b.append(_spec((-0.63 + i * 0.21, 1.80, -0.04), (0.21, 0.05, 1.32), _AWNING if i % 2 == 0 else CANVAS_CREAM,
                       rot=(-21.0, 0.0, 0.0)))
        b.append(_spec((-0.63 + i * 0.21, 1.46, -0.665), (0.20, 0.17, 0.035), CANVAS_CREAM if i % 2 == 0 else _AWNING))
    b.append(_spec((0.0, 0.42, -0.28), (1.18, 0.52, 0.36), TIMBER_WARM))
    b.append(_spec((0.0, 0.71, -0.28), (1.30, 0.07, 0.42), TIMBER_PALE))
    for x, rgb in ((-0.45, (206, 74, 52)), (-0.15, (222, 180, 70)), (0.15, _LEAF), (0.45, AMETHYST_ORE)):
        b.append(_spec((x, 0.79, -0.28), (0.24, 0.10, 0.32), WICKER))
        b.append(_spec((x, 0.86, -0.28), (0.19, 0.10, 0.26), rgb))
    _crate(b, -0.38, 0.34, 0.15)
    _crate(b, -0.35, 0.33, 0.49, 0.26)
    _barrel(b, 0.40, 0.34, 0.14)


def _mast(b: list[BoxSpec]) -> None:
    _pad(b, 0.66, 0.66)
    b.append(_spec((0.0, 0.42, 0.0), (0.82, 0.54, 0.82), STONE_CURB))
    b.append(_spec((0.0, 0.72, 0.0), (0.94, 0.10, 0.94), STONE_QUOIN))
    b.append(_spec((0.0, 3.40, 0.0), (0.17, 5.40, 0.17), TIMBER_WARM))
    for y in (1.3, 2.5, 3.7):
        b.append(_spec((0.0, y, 0.0), (0.22, 0.10, 0.22), IRON_DARK))
    b.append(_spec((0.0, 4.36, 0.0), (0.84, 0.09, 0.84), TIMBER_DARK))           # crow's nest
    for s in (-1.0, 1.0):
        b.append(_spec((s * 0.38, 4.62, 0.0), (0.05, 0.42, 0.72), TIMBER_MID))
        b.append(_spec((0.0, 4.62, s * 0.38), (0.70, 0.42, 0.05), TIMBER_MID))
    b.append(_spec((0.0, 5.42, 0.0), (1.50, 0.09, 0.10), TIMBER_DARK))           # signal yard and flags
    for x, rgb in ((-0.58, _AWNING), (-0.27, BRASS_GOLD), (0.27, _ROYAL), (0.58, CANVAS_CREAM)):
        b.append(_spec((x, 5.16, 0.0), (0.25, 0.40, 0.035), rgb))
    b.append(_spec((0.0, 6.16, 0.0), (0.30, 0.10, 0.30), IRON_DARK))
    b.append(_spec((0.0, 6.35, 0.0), (0.22, 0.28, 0.22), LANTERN_GLOW, emissive=True))
    b.append(_spec((0.0, 6.54, 0.0), (0.32, 0.08, 0.32), IRON_MID))


def _infirmary(b: list[BoxSpec]) -> None:
    _pad(b, 0.79, 0.74)
    _hut(b, 0.0, 0.14, 1.36, 1.02, 1.14, _PLASTER, "infirm", roof=((44, 82, 62), (72, 122, 90)), door=0.34)
    b.append(_spec((0.0, 1.17, -0.40), (0.40, 0.36, 0.05), CANVAS_CREAM))        # healers' sign
    b.append(_spec((0.0, 1.17, -0.44), (0.09, 0.28, 0.04), _CROSS))
    b.append(_spec((0.0, 1.17, -0.436), (0.28, 0.09, 0.02), _CROSS))
    for x in (-0.55, 0.55):                                                      # herb boxes
        b.append(_spec((x, 0.24, -0.54), (0.32, 0.20, 0.24), TIMBER_MID))
        for i, rgb in enumerate((_LEAF, (150, 96, 176), (118, 172, 92))):
            b.append(_spec((x - 0.11 + i * 0.11, 0.42, -0.56), (0.08, 0.20 + 0.03 * i, 0.14), rgb))


def _drill_yard(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.32, 0.0), (1.56, 0.80, 1.52), (120, 100, 72)))
    b.append(_spec((0.0, 0.10, 0.0), (1.42, 0.07, 1.38), _SAND))
    for x in (-0.72, 0.72):                                                      # low fence, open to the front
        for z in (-0.68, 0.0, 0.68):
            b.append(_spec((x, 0.38, z), (0.09, 0.68, 0.09), TIMBER_DARK))
        b.append(_spec((x, 0.55, 0.0), (0.05, 0.07, 1.30), TIMBER_WARM))
    b.append(_spec((0.0, 0.55, 0.68), (1.36, 0.07, 0.05), TIMBER_WARM))
    for x, z in ((-0.38, 0.30), (0.10, 0.36)):                                   # straw dummies
        b.append(_spec((x, 0.62, z), (0.08, 1.00, 0.08), TIMBER_DARK))
        b.append(_spec((x, 0.88, z), (0.32, 0.44, 0.22), ROPE_HEMP))
        b.append(_spec((x, 0.95, z), (0.46, 0.09, 0.10), TIMBER_MID))
        b.append(_spec((x, 1.22, z), (0.22, 0.22, 0.20), WICKER))
        b.append(_spec((x, 0.80, z), (0.35, 0.07, 0.25), LEATHER_BROWN))
    b.append(_spec((0.50, 0.70, 0.40), (0.46, 0.46, 0.09), CANVAS_CREAM))        # target
    b.append(_spec((0.50, 0.70, 0.345), (0.30, 0.30, 0.04), _AWNING))
    b.append(_spec((0.50, 0.70, 0.315), (0.13, 0.13, 0.04), BRASS_GOLD))
    b.append(_spec((0.50, 0.30, 0.44), (0.08, 0.42, 0.06), TIMBER_DARK))
    b.append(_spec((-0.46, 0.46, -0.44), (0.46, 0.07, 0.09), TIMBER_DARK))       # weapon rack
    for x in (-0.64, -0.28):
        b.append(_spec((x, 0.32, -0.44), (0.07, 0.42, 0.13), TIMBER_DARK))
    for x in (-0.55, -0.46, -0.37):
        b.append(_spec((x, 0.58, -0.50), (0.035, 0.90, 0.035), TIMBER_PALE))
        b.append(_spec((x, 1.08, -0.50), (0.07, 0.16, 0.05), STEEL_BRIGHT))


def _sawmill(b: list[BoxSpec]) -> None:
    _pad(b, 0.79, 0.74)
    for x in (-0.64, 0.64):
        for z in (-0.52, 0.56):
            b.append(_spec((x, 0.80, z), (0.13, 1.32, 0.13), TIMBER_DARK))
    _emit_shingled_gable_roof(b, cx=0.0, cz=0.03, eave_y=1.42, span_x=1.52, half_span_z=0.72, pitch_deg=26.0,
                              sub_rgb=SHINGLE_SUB, tile_rgb=SHINGLE_BASE, courses=2, cols=3, seed_tag="saw")
    b.append(_spec((0.0, 0.40, 0.00), (1.08, 0.10, 0.40), TIMBER_MID))           # saw bench, log and blade
    for x in (-0.42, 0.42):
        b.append(_spec((x, 0.26, 0.00), (0.10, 0.22, 0.34), TIMBER_DARK))
    b.append(_spec((-0.06, 0.55, 0.00), (0.94, 0.21, 0.23), TIMBER_WARM))
    b.append(_spec((0.12, 0.62, 0.00), (0.026, 0.62, 0.60), STEEL_BRIGHT))
    b.append(_spec((0.12, 0.62, 0.00), (0.054, 0.44, 0.76), STEEL_BRIGHT))
    b.append(_spec((0.12, 0.62, 0.00), (0.10, 0.14, 0.14), IRON_DARK))
    b.append(_spec((-0.44, 0.24, -0.52), (0.40, 0.10, 0.26), (214, 180, 124)))   # sawdust and planks
    for i in range(3):
        b.append(_spec((0.30, 0.20 + i * 0.075, -0.54), (0.60 - 0.05 * i, 0.055, 0.22 - 0.03 * i), TIMBER_PALE))


def _deep_mine(b: list[BoxSpec]) -> None:
    _pad(b, 0.79, 0.74, STONE_CHAR)
    b.append(_spec((0.0, 0.20, 0.18), (0.66, 0.07, 0.66), SOOT_BLACK))           # shaft and its kerb
    for s in (-1.0, 1.0):
        b.append(_spec((s * 0.39, 0.26, 0.18), (0.13, 0.22, 0.90), STONE_CURB))
        b.append(_spec((0.0, 0.245, 0.18 + s * 0.39), (0.64, 0.19, 0.13), STONE_CURB))
        for sz in (-1.0, 1.0):                                                   # headframe
            b.append(_spec((s * 0.42, 1.26, 0.18 + sz * 0.33), (0.11, 2.20, 0.11), TIMBER_WARM, rot=(sz * -7.0, 0.0, 0.0)))
        b.append(_spec((s * 0.42, 1.30, 0.18), (0.07, 0.09, 0.60), TIMBER_DARK))
    b.append(_spec((0.0, 2.34, 0.18), (1.04, 0.13, 0.42), TIMBER_DARK))
    b.append(_spec((0.0, 2.02, 0.18), (0.10, 0.44, 0.44), IRON_MID))             # winch wheel and rope
    b.append(_spec((0.0, 2.02, 0.18), (0.13, 0.15, 0.15), BRASS))
    b.append(_spec((0.0, 1.02, 0.18), (0.035, 1.60, 0.035), ROPE_HEMP))
    b.append(_spec((-0.34, 0.42, -0.50), (0.48, 0.30, 0.34), IRON_MID))          # ore cart
    b.append(_spec((-0.34, 0.60, -0.50), (0.38, 0.12, 0.25), COPPER_ORE))
    for x in (-0.50, -0.18):
        b.append(_spec((x, 0.23, -0.50), (0.14, 0.14, 0.40), IRON_DARK))
    for x, y, z, rgb in ((0.40, 0.26, -0.48, COPPER_ORE), (0.60, 0.23, -0.55, STONE_BASE), (0.47, 0.22, -0.62, AMETHYST_ORE)):
        b.append(_spec((x, y, z), (0.24, 0.20, 0.20), rgb, rot=(0.0, 24.0, 0.0)))


# --- Great Works ----------------------------------------------------------------------------------------------
def _beacon(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.22, 0.0), (1.88, 0.96, 1.58), STONE_BASE))
    _emit_masonry_block(b, cx=0.0, cz=0.0, width=1.44, depth=1.24, y0=0.28, y1=4.60, bottom_y=0.10, rows=8, cols_x=3,
                        cols_z=2, seed_tag="beacon")
    _emit_battlements(b, cx=0.0, cz=0.0, width=1.44, depth=1.24, y=4.60, per_x=3, per_z=3, merlon_h=0.36)
    for y in (1.6, 3.1):
        b.append(_spec((0.0, y, -0.68), (0.30, 0.62, 0.05), STONE_QUOIN))
        b.append(_spec((0.0, y, -0.72), (0.16, 0.44, 0.04), LANTERN_GLOW, emissive=True))
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            b.append(_spec((sx * 0.38, 5.32, sz * 0.32), (0.12, 1.02, 0.12), IRON_DARK))
    b.append(_spec((0.0, 5.72, 0.0), (1.14, 0.20, 1.00), IRON_MID))              # fire basket
    b.append(_spec((0.0, 5.90, 0.0), (0.94, 0.20, 0.80), STONE_CHAR))
    b.append(_spec((0.0, 6.42, 0.0), (0.74, 0.92, 0.62), FLAME_OUTER, emissive=True, fx_tag="flame_outer"))
    b.append(_spec((0.0, 6.50, 0.0), (0.42, 1.24, 0.34), FLAME_CORE, emissive=True, fx_tag="flame_core"))


def _royal_road(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.30, 0.0), (1.88, 0.84, 1.58), STONE_BASE))
    for i in range(5):                                                           # paving that runs through the arch
        b.append(_spec((0.0, 0.14, -0.62 + i * 0.31), (0.62 - 0.03 * (i % 2), 0.06, 0.28),
                       _clamp_rgb(STONE_QUOIN, -14 * (i % 2))))
    for x in (-0.62, 0.62):
        _emit_masonry_block(b, cx=x, cz=0.0, width=0.60, depth=0.72, y0=0.14, y1=2.70, bottom_y=0.06, rows=6, cols_x=2,
                            cols_z=2, seed_tag=f"road{int(x * 10)}")
        b.append(_spec((x, 2.79, 0.0), (0.72, 0.16, 0.90), STONE_QUOIN))
    b.append(_spec((0.0, 3.07, 0.0), (2.00, 0.40, 0.78), STONE_CURB))
    b.append(_spec((0.0, 3.36, 0.0), (1.56, 0.20, 0.64), STONE_QUOIN))
    b.append(_spec((0.0, 2.58, -0.02), (0.50, 0.62, 0.05), _ROYAL))              # hanging royal banner
    b.append(_spec((0.0, 2.58, -0.055), (0.22, 0.24, 0.03), BRASS_GOLD))
    for ry in (0.0, 45.0):                                                       # gilded waywheel on top
        b.append(_spec((0.0, 4.04, 0.0), (0.92, 0.12, 0.10 + ry * 0.0006), BRASS_GOLD, rot=(0.0, 0.0, ry)))
        b.append(_spec((0.0, 4.04, 0.0), (0.12, 0.92, 0.14 + ry * 0.0006), BRASS_GOLD, rot=(0.0, 0.0, ry)))
    b.append(_spec((0.0, 4.04, 0.0), (0.32, 0.32, 0.24), BRASS))
    b.append(_spec((0.0, 3.54, 0.0), (0.24, 0.20, 0.28), IRON_DARK))


def _war_college(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.22, 0.0), (1.88, 0.96, 1.58), STONE_BASE))
    _emit_masonry_block(b, cx=0.0, cz=0.10, width=1.66, depth=1.18, y0=0.28, y1=3.10, bottom_y=0.10, rows=6, cols_x=4,
                        cols_z=3, seed_tag="college")
    _emit_shingled_gable_roof(b, cx=0.0, cz=0.10, eave_y=3.12, span_x=1.92, half_span_z=0.80, pitch_deg=38.0,
                              sub_rgb=(38, 52, 96), tile_rgb=_ROYAL, courses=3, cols=4, seed_tag="college")
    front = 0.10 - 0.59
    b.append(_spec((0.0, 0.86, front - 0.06), (0.62, 1.16, 0.06), STONE_QUOIN))
    b.append(_spec((0.0, 0.80, front - 0.10), (0.44, 1.00, 0.05), TIMBER_DARK))
    b.append(_spec((0.12, 0.80, front - 0.14), (0.06, 0.10, 0.04), BRASS_GOLD))
    for x in (-0.58, 0.58):
        b.append(_spec((x, 1.92, front - 0.07), (0.32, 1.30, 0.05), _ROYAL))
        b.append(_spec((x, 2.60, front - 0.09), (0.42, 0.08, 0.11), TIMBER_DARK))
        b.append(_spec((x, 2.05, front - 0.11), (0.17, 0.17, 0.04), BRASS_GOLD, rot=(0.0, 0.0, 45.0)))
    for sgn in (-1.0, 1.0):                                                      # crossed swords over the door
        b.append(_spec((0.0, 2.10, front - 0.075 - 0.02 * sgn), (0.09, 0.92, 0.03), STEEL_BRIGHT, rot=(0.0, 0.0, sgn * 42.0)))
    b.append(_spec((0.0, 2.08, front - 0.135), (0.30, 0.34, 0.04), _AWNING))


def _archer_tower(b: list[BoxSpec]) -> None:
    """Tall timber-and-stone Arrow Bastion with arrow slits, elevated battlement deck, quiver rack & lantern."""
    _pad(b, 0.72, 0.72, STONE_BASE)
    _emit_masonry_block(b, cx=0.0, cz=0.0, width=1.18, depth=1.18, y0=0.16, y1=1.68, bottom_y=0.04, rows=4, cols_x=3,
                        cols_z=3, seed_tag="archer_tower")
    # Recessed arrow slits on front & sides (proud of the masonry face)
    for y in (0.72, 1.24):
        b.append(_spec((0.0, y, -0.62), (0.10, 0.34, 0.04), SOOT_BLACK))
        b.append(_spec((-0.62, y, 0.0), (0.04, 0.34, 0.10), SOOT_BLACK))
        b.append(_spec((0.62, y, 0.0), (0.04, 0.34, 0.10), SOOT_BLACK))
    # Overhanging cornice deck (`y=1.68..1.90`) & battlements (`1.90..2.24`)
    _emit_battlements(b, cx=0.0, cz=0.0, width=1.18, depth=1.18, y=1.68, per_x=3, per_z=3, merlon_h=0.34)
    # Four interior roof posts (sunk 0.02 into cornice to avoid coplanar bottom faces) + roof + lantern
    for sx in (-0.42, 0.42):
        for sz in (-0.42, 0.42):
            b.append(_spec((sx, 2.41, sz), (0.11, 1.06, 0.11), TIMBER_DARK))
    _emit_shingled_gable_roof(b, cx=0.0, cz=0.0, eave_y=2.94, span_x=1.56, half_span_z=0.78, pitch_deg=36.0,
                              sub_rgb=SHINGLE_SUB, tile_rgb=SHINGLE_BASE, courses=2, cols=3, seed_tag="archer_tower")
    b.append(_spec((0.0, 2.66, -0.66), (0.14, 0.22, 0.14), LANTERN_GLOW, emissive=True))
    # Quiver & arrow bundle on deck (sunk 0.02 into cornice)
    b.append(_spec((0.20, 2.06, -0.18), (0.16, 0.36, 0.16), LEATHER_BROWN))
    b.append(_spec((0.20, 2.30, -0.18), (0.12, 0.14, 0.12), BRASS_GOLD))


def _ballista_bastion(b: list[BoxSpec]) -> None:
    """Heavy masonry Ballista Bastion with crenellated parapet & outward-aimed timber-and-iron torsion ballista."""
    _pad(b, 0.74, 0.74, STONE_CURB)
    _emit_masonry_block(b, cx=0.0, cz=0.0, width=1.24, depth=1.24, y0=0.16, y1=1.48, bottom_y=0.04, rows=4, cols_x=3,
                        cols_z=3, seed_tag="ballista_bastion")
    # Overhanging cornice deck (`y=1.48..1.70`) & battlements (`1.70..2.02`)
    _emit_battlements(b, cx=0.0, cz=0.0, width=1.24, depth=1.24, y=1.48, per_x=3, per_z=3, merlon_h=0.32)
    # Mounted ballista frame on deck (pointing South / -Z outward from the fort wall)
    b.append(_spec((0.0, 1.87, 0.08), (0.32, 0.38, 0.32), IRON_DARK))                 # swivel pedestal
    b.append(_spec((0.0, 2.13, -0.04), (0.18, 0.14, 1.14), TIMBER_WARM))             # main grooved stock
    b.append(_spec((0.0, 2.17, -0.42), (0.92, 0.12, 0.18), TIMBER_DARK))             # torsion box crossbar
    for sx in (-1.0, 1.0):
        b.append(_spec((sx * 0.42, 2.17, -0.42), (0.14, 0.28, 0.22), IRON_MID))      # torsion spring drums
        b.append(_spec((sx * 0.54, 2.17, -0.24), (0.40, 0.08, 0.08), TIMBER_PALE,
                       rot=(0.0, sx * 24.0, 0.0)))                                   # bow arms
    b.append(_spec((0.0, 2.21, -0.12), (1.02, 0.035, 0.035), ROPE_HEMP))             # taut bowstring
    b.append(_spec((0.0, 2.25, -0.22), (0.06, 0.06, 1.02), STEEL_BRIGHT))            # loaded iron bolt
    b.append(_spec((0.0, 2.25, -0.76), (0.11, 0.11, 0.14), IRON_MID, rot=(0.0, 45.0, 0.0)))  # heavy bolt head
    _crate(b, 0.32, 0.34, 1.68, s=0.26)                                              # spare bolt crate


# --- Raider works ---------------------------------------------------------------------------------------------
def _drums(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.30, 0.0), (1.50, 0.80, 1.40), (84, 70, 54)))
    for x, z, s in ((-0.34, 0.12, 0.72), (0.40, 0.22, 0.54)):
        b.append(_spec((x, 0.12 + s * 0.5, z), (s, s, s), RAIDER_TATTER))
        for y in (0.20, 0.80):
            b.append(_spec((x, 0.12 + s * y, z), (s + 0.06, 0.07, s + 0.06), TIMBER_DARK))
        b.append(_spec((x, 0.15 + s, z), (s - 0.06, 0.06, s - 0.06), BONE_PALE))
    for x in (-0.67, 0.67):
        b.append(_spec((x, 1.10, 0.58), (0.11, 2.10, 0.11), TIMBER_DARK))
        b.append(_spec((x, 2.22, 0.58), (0.24, 0.24, 0.22), BONE_AGED))
    b.append(_spec((0.0, 1.86, 0.58), (1.34, 0.09, 0.08), TIMBER_DARK))
    b.append(_spec((0.0, 1.46, 0.58), (0.84, 0.70, 0.04), RAIDER_CRIMSON))
    b.append(_spec((0.0, 1.50, 0.545), (0.26, 0.26, 0.04), BONE_PALE))


def _kennels(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.30, 0.0), (1.52, 0.80, 1.44), (90, 74, 54)))
    for x in (-0.38, 0.38):
        b.append(_spec((x, 0.44, 0.20), (0.64, 0.70, 0.84), SOOT_BLACK))
        b.append(_spec((x, 0.85, 0.18), (0.74, 0.13, 1.00), _HIDE))
        for i in range(4):
            b.append(_spec((x - 0.24 + i * 0.16, 0.44, -0.25), (0.05, 0.72, 0.05), IRON_MID))
        b.append(_spec((x - 0.11, 0.46, -0.225), (0.05, 0.05, 0.03), FLAME_OUTER, emissive=True))    # eyes in the dark
        b.append(_spec((x + 0.05, 0.46, -0.225), (0.05, 0.05, 0.03), FLAME_OUTER, emissive=True))
    for x, z, ry in ((-0.44, -0.52, 30.0), (0.08, -0.58, -20.0), (0.50, -0.48, 65.0)):
        b.append(_spec((x, 0.14, z), (0.32, 0.07, 0.08), BONE_PALE, rot=(0.0, ry, 0.0)))


def _ditch(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.36, 0.0), (1.56, 0.84, 1.52), (72, 58, 44)))
    for i, z in enumerate((-0.36, 0.10, 0.56)):
        b.append(_spec((0.0, 0.13, z), (1.42, 0.16, 0.13), TIMBER_DARK))
        for k in range(5):
            x = -0.58 + k * 0.28 + 0.05 * (i % 2)
            b.append(_spec((x, 0.50, z - 0.20), (0.10, 0.92, 0.10), TIMBER_WARM, rot=(-32.0, 0.0, 0.0)))
            b.append(_spec((x, 0.92, z - 0.46), (0.06, 0.22, 0.06), BONE_PALE, rot=(-32.0, 0.0, 0.0)))


def _siege_yard(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.30, 0.0), (1.54, 0.80, 1.48), (84, 70, 54)))
    for x in (-0.40, 0.40):                                                      # catapult
        b.append(_spec((x, 0.36, 0.06), (0.14, 0.17, 1.24), TIMBER_DARK))
        b.append(_spec((x, 0.80, 0.14), (0.12, 0.88, 0.14), TIMBER_MID))
        for z in (-0.38, 0.48):
            b.append(_spec((x + (0.13 if x > 0 else -0.13), 0.28, z), (0.10, 0.38, 0.38), IRON_DARK))
    b.append(_spec((0.0, 1.22, 0.14), (1.02, 0.15, 0.18), TIMBER_DARK))
    b.append(_spec((0.0, 1.06, 0.24), (0.13, 1.72, 0.13), TIMBER_WARM, rot=(38.0, 0.0, 0.0)))
    b.append(_spec((0.0, 1.76, 0.78), (0.38, 0.15, 0.36), LEATHER_BROWN))
    b.append(_spec((0.0, 1.92, 0.78), (0.26, 0.26, 0.25), STONE_CHAR))
    for x, z, s in ((-0.54, -0.58, 0.24), (-0.28, -0.60, 0.22), (0.44, -0.60, 0.25)):
        b.append(_spec((x, 0.07 + s * 0.5, z), (s, s, s), STONE_BASE, rot=(0.0, 18.0, 0.0)))


# --- The herbalist's bed outside the walls ------------------------------------------------------------------------
def _herb_bed(b: list[BoxSpec]) -> None:
    b.append(_spec((0.0, -0.28, 0.0), (1.50, 0.76, 1.50), TIMBER_MID))
    b.append(_spec((0.0, 0.08, 0.0), (1.34, 0.08, 1.34), (84, 62, 44)))
    for row, z in enumerate((-0.44, 0.0, 0.44)):
        flower = ((150, 96, 176), (228, 196, 92), (214, 104, 110))[row]
        for k in range(4):
            x, hgt = -0.48 + k * 0.32, 0.24 + 0.05 * ((k + row) % 3)
            b.append(_spec((x, 0.10 + hgt * 0.5, z), (0.13, hgt, 0.13), _LEAF))
            b.append(_spec((x, 0.13 + hgt, z), (0.17, 0.10, 0.17), flower))


# id -> (finished model, how high its scaffolding goes)
_MODELS: dict[str, tuple[Callable[[list[BoxSpec]], None], float]] = {
    "storehouse": (_storehouse, 1.7), "cottages": (_cottages, 1.5), "market": (_market, 1.7), "mast": (_mast, 2.9),
    "infirmary": (_infirmary, 1.7), "drill_yard": (_drill_yard, 1.1), "workshop": (_sawmill, 1.8),
    "deep_mine": (_deep_mine, 2.3),
    "archer_tower": (_archer_tower, 2.8), "ballista_bastion": (_ballista_bastion, 2.3),
    "beacon": (_beacon, 5.0), "royal_road": (_royal_road, 3.2), "war_college": (_war_college, 3.6),
    "drums": (_drums, 1.6), "kennels": (_kennels, 1.1), "ditch": (_ditch, 1.0), "siege_yard": (_siege_yard, 1.7),
    HERB_BED: (_herb_bed, 0.0),
}
_RAIDER_IDS = frozenset(("drums", "kennels", "ditch", "siege_yard"))
_FLOOR = 0.10               # where building starts: the foundations are in the ground already


def _site(b: list[BoxSpec], work_id: str, phase: int, hx: float, hz: float) -> None:
    """A building going up: staked out in phase 0, then the finished model from the ground up inside its scaffolding."""
    if phase <= 0:
        _staked_out(b, hx, hz, work_id in _RAIDER_IDS)
        return
    model, scaffold = _MODELS[work_id]
    whole: list[BoxSpec] = []
    model(whole)
    height = max(p[1] + sc[1] * 0.5 for p, sc, *_ in whole)
    cut = _FLOOR + (height - _FLOOR) * phase / PHASES
    b.extend(_built_up_to(whole, cut))
    _scaffold(b, hx, hz, min(scaffold, cut + 0.35), 1.0 - phase / PHASES)


def works_boxes(plots: tuple[PlotView, ...], ground: GroundFn) -> list[BoxSpec]:
    """Every building and building site on the plots, standing on the local ground."""
    out: list[BoxSpec] = []
    for idx, work_id, phase in plots:
        if work_id not in _MODELS:
            continue
        (px, pz), (hx, hz) = plot_place(idx)
        scale, yaw = plot_pose(idx)
        part: list[BoxSpec] = []
        if phase >= PHASES:
            _MODELS[work_id][0](part)
        else:
            _site(part, work_id, phase, hx / scale, hz / scale)
        out.extend(placed(part, px, _tower_ground(ground, px, pz, max(hx, hz)), pz, scale, yaw))
    return out
