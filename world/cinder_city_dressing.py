"""How the Ward War, the comet's tide and the sky show themselves in Old Cinderstead.

`CinderCityScene` calls `build_static` while its chunks are still open, so faction props, tide works and street litter
are merged with the streets; `CityLife` holds what moves (ash, smoke, crows, the bell, wyrd_gideon, vein beacons).
Prop recipes are plain boxes with local +Z facing the street, so tests can check them for coplanar faces.
"""
from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Any

from core.cinder_wards import CULTISTS, FLAGELLANTS, HALDRIN, SCAVENGERS
from world.cinder_city_data import (
    GRATE_SPOTS,
    BELL_POS,
    CANAL_BED_Y,
    COMMONS_Y,
    DRESS_LINES,
    WARD_CENTRES,
)

if TYPE_CHECKING:
    from world.cinder_city_scene import CinderCityScene

RGB = tuple[int, int, int]
Box = tuple[tuple[float, float, float], tuple[float, float, float], RGB, tuple[float, float, float], bool]
_NO = (0.0, 0.0, 0.0)

TIMBER: RGB = (62, 44, 32)
CHAR: RGB = (40, 32, 28)
IRON: RGB = (44, 46, 52)
BRONZE: RGB = (152, 122, 66)
ASH_CLOTH: RGB = (168, 158, 146)
BLOOD: RGB = (150, 52, 36)
EMBER: RGB = (244, 112, 40)
PATCH: RGB = (146, 122, 74)
PATCH_DARK: RGB = (104, 92, 66)
OCHRE: RGB = (206, 170, 82)
PLANK: RGB = (118, 86, 56)
ROPE: RGB = (170, 148, 108)
ROBE: RGB = (74, 48, 104)
CHALK: RGB = (214, 206, 236)
RIFT: RGB = (178, 104, 246)
RIFT_CORE: RGB = (226, 186, 255)
WYRD: RGB = (134, 250, 98)
STONE: RGB = (92, 88, 90)
SEWER_BRICK: RGB = (78, 74, 62)
MUD: RGB = (52, 50, 38)

# How each faction's overhead line looks: (cloth colours, what hangs between them)
LINE_LOOKS: dict[str, tuple[RGB, RGB]] = {
    FLAGELLANTS: (ASH_CLOTH, BLOOD), SCAVENGERS: (PATCH, OCHRE), CULTISTS: (ROBE, RIFT), HALDRIN: ((52, 72, 58), WYRD),
}


def prop_boxes(kind: str) -> tuple[Box, ...]:
    """One street prop, standing on y=0."""
    if kind == "bell_frame":
        out: list[Box] = []
        for sx in (-0.62, 0.62):
            out.append(((sx, 1.15, 0.0), (0.16, 2.34, 0.16), TIMBER, _NO, False))
            out.append(((sx, 0.09, 0.0), (0.24, 0.18, 1.10), CHAR, _NO, False))
        out.append(((0.0, 2.38, 0.0), (1.64, 0.18, 0.22), TIMBER, _NO, False))
        out.append(((0.0, 2.18, 0.0), (0.10, 0.26, 0.10), IRON, _NO, False))
        out.append(((0.0, 1.90, 0.0), (0.44, 0.34, 0.44), BRONZE, _NO, False))
        out.append(((0.0, 1.60, 0.0), (0.62, 0.30, 0.62), (128, 100, 56), _NO, False))
        out.append(((0.0, 1.43, 0.0), (0.72, 0.09, 0.72), BRONZE, _NO, False))
        out.append(((0.0, 1.30, 0.0), (0.12, 0.22, 0.12), IRON, _NO, False))
        out.append(((-0.62, 1.55, 0.12), (0.34, 0.90, 0.05), BLOOD, _NO, False))
        return tuple(out)
    if kind == "pyre":
        out = [((0.0, 0.05, 0.0), (1.50, 0.10, 1.40), CHAR, _NO, False)]
        for i in range(3):
            out.append(((-0.36 + 0.36 * i, 0.22, 0.0), (0.22, 0.22, 1.34), TIMBER, _NO, False))
            out.append(((0.0, 0.43, -0.36 + 0.36 * i), (1.26, 0.20, 0.20), (78, 54, 38), _NO, False))
        out.append(((0.0, 0.60, 0.0), (0.66, 0.16, 0.60), EMBER, (0.0, 18.0, 0.0), True))
        out.append(((0.0, 1.30, -0.30), (0.14, 2.30, 0.14), CHAR, (0.0, 0.0, 4.0), False))
        return tuple(out)
    if kind == "ash_banner":
        return (
            ((0.0, 0.12, 0.0), (0.46, 0.24, 0.46), STONE, _NO, False),
            ((0.0, 1.75, 0.0), (0.12, 3.30, 0.12), TIMBER, _NO, False),
            ((0.0, 3.16, 0.08), (0.98, 0.10, 0.10), TIMBER, _NO, False),
            ((0.0, 2.22, 0.10), (0.82, 1.80, 0.05), ASH_CLOTH, _NO, False),
            ((0.0, 2.44, 0.14), (0.16, 1.00, 0.05), BLOOD, _NO, False),
            ((0.0, 2.62, 0.15), (0.56, 0.16, 0.05), BLOOD, _NO, False),
            ((-0.22, 1.26, 0.10), (0.24, 0.26, 0.03), ASH_CLOTH, _NO, False),
            ((0.24, 1.22, 0.10), (0.20, 0.34, 0.03), (142, 132, 122), _NO, False),
        )
    if kind == "salvage_heap":
        return (
            ((0.0, 0.26, 0.0), (1.56, 0.52, 1.30), PLANK, (0.0, 8.0, 0.0), False),
            ((-0.24, 0.74, -0.12), (0.92, 0.50, 0.80), PATCH_DARK, (0.0, -18.0, 0.0), False),
            ((0.40, 0.68, 0.24), (0.52, 0.42, 0.52), (132, 96, 60), (0.0, 34.0, 12.0), False),
            ((-0.62, 0.70, 0.52), (0.14, 1.06, 1.02), IRON, (18.0, 22.0, 0.0), False),
            ((0.16, 1.16, -0.18), (0.26, 0.62, 0.26), OCHRE, (22.0, 10.0, 30.0), False),
            ((0.66, 1.02, 0.30), (0.20, 0.34, 0.20), WYRD, (16.0, 24.0, -10.0), True),
        )
    if kind == "tarp_leanto":
        return (
            ((-0.76, 1.05, -0.66), (0.12, 2.10, 0.12), TIMBER, _NO, False),
            ((0.76, 1.05, -0.66), (0.12, 2.10, 0.12), TIMBER, _NO, False),
            ((-0.76, 0.68, 0.66), (0.12, 1.36, 0.12), TIMBER, _NO, False),
            ((0.76, 0.68, 0.66), (0.12, 1.36, 0.12), TIMBER, _NO, False),
            ((-0.42, 1.76, 0.0), (0.86, 0.07, 1.74), PATCH, (28.0, 0.0, 0.0), False),
            ((0.44, 1.78, 0.0), (0.88, 0.07, 1.70), PATCH_DARK, (28.0, 0.0, 0.0), False),
            ((0.10, 1.84, 0.02), (0.36, 0.06, 0.44), OCHRE, (28.0, 0.0, 0.0), False),
            ((0.20, 0.22, -0.30), (0.96, 0.44, 0.56), PLANK, (0.0, 6.0, 0.0), False),
            ((-0.42, 0.18, 0.18), (0.34, 0.36, 0.34), IRON, (0.0, 20.0, 0.0), False),
        )
    if kind == "crate_stack":
        return (
            ((-0.20, 0.32, 0.0), (0.64, 0.64, 0.64), PLANK, (0.0, 6.0, 0.0), False),
            ((0.38, 0.26, 0.24), (0.50, 0.52, 0.50), (136, 100, 64), (0.0, -20.0, 0.0), False),
            ((-0.10, 0.92, 0.04), (0.52, 0.52, 0.52), (102, 76, 50), (0.0, 28.0, 0.0), False),
            ((-0.10, 1.21, 0.04), (0.60, 0.07, 0.60), PATCH, (0.0, 28.0, 0.0), False),
            ((0.40, 0.62, 0.24), (0.20, 0.22, 0.20), WYRD, (12.0, 30.0, 0.0), True),
        )
    if kind == "rift":
        out = [((0.0, 0.035, 0.0), (1.70, 0.04, 1.70), CHALK, (0.0, 45.0, 0.0), True),
               ((0.0, 0.06, 0.0), (1.30, 0.05, 1.30), CHAR, (0.0, 45.0, 0.0), False)]
        out.append(((0.0, 1.55, 0.0), (0.22, 2.30, 0.16), RIFT_CORE, (0.0, 0.0, 7.0), True))
        for i, (x, y, h, tilt) in enumerate(((-0.24, 1.30, 1.50, 16.0), (0.25, 1.78, 1.36, -12.0), (0.02, 2.62, 0.72, -24.0))):
            out.append(((x, y, 0.05 - 0.05 * i), (0.15, h, 0.12), RIFT, (0.0, 14.0 * i, tilt), True))
        for i in range(4):
            a = math.tau * i / 4.0 + 0.4
            out.append(((math.cos(a) * 0.46, 0.50 + 0.52 * i, math.sin(a) * 0.40), (0.18, 0.14, 0.16), STONE, (20.0 * i, 40.0 * i, 12.0), False))
        return tuple(out)
    if kind == "censer_stand":
        return (
            ((0.0, 0.08, 0.0), (0.62, 0.16, 0.62), STONE, _NO, False),
            ((0.0, 1.30, 0.0), (0.10, 2.40, 0.10), IRON, _NO, False),
            ((0.24, 2.44, 0.0), (0.62, 0.09, 0.09), IRON, _NO, False),
            ((0.46, 2.14, 0.0), (0.05, 0.56, 0.05), BRONZE, _NO, False),
            ((0.46, 1.74, 0.0), (0.34, 0.30, 0.34), BRONZE, (0.0, 45.0, 0.0), False),
            ((0.46, 1.92, 0.0), (0.22, 0.10, 0.22), RIFT, (0.0, 45.0, 0.0), True),
            ((0.0, 2.02, 0.09), (0.42, 0.80, 0.04), ROBE, _NO, False),
        )
    if kind == "cellar_grate":
        return (
            ((0.0, 0.036, 0.0), (1.10, 0.02, 0.90), (24, 24, 28), _NO, False),
            ((0.0, 0.046, 0.0), (0.86, 0.02, 0.66), (196, 84, 34), _NO, True),
            *(((-0.36 + 0.18 * i, 0.060, 0.0), (0.07, 0.03, 0.86), (44, 44, 50), _NO, False) for i in range(5)),
        )
    if kind == "candle_vigil":  # stubs burnt down in their own wax
        return (
            ((0.0, 0.036, 0.0), (0.70, 0.02, 0.52), ASH_CLOTH, (0.0, 24.0, 0.0), False),
            *(((x, 0.04 + h / 2.0, z), (0.11, h, 0.11), (214, 200, 168), _NO, False) for x, z, h in ((-0.20, 0.06, 0.26), (0.04, -0.12, 0.18), (0.20, 0.10, 0.32))),
            *(((x, 0.09 + h, z), (0.05, 0.10, 0.05), EMBER, _NO, True) for x, z, h in ((-0.20, 0.06, 0.26), (0.20, 0.10, 0.32))),
        )
    if kind == "penitent_tracks":  # a line of ashen footprints, and the blood that went with them
        return (
            *(((0.16 if i % 2 else -0.16, 0.036, -1.30 + 0.52 * i), (0.15, 0.02, 0.32), ASH_CLOTH, (0.0, 8.0 if i % 2 else -8.0, 0.0), False) for i in range(6)),
            *(((x, 0.044, z), (0.10, 0.02, 0.13), BLOOD, (0.0, 40.0 * z, 0.0), False) for x, z in ((0.40, -0.9), (0.34, 0.1), (-0.42, 0.8))),
        )
    if kind == "cart_ruts":  # wheel ruts, and a wheel that came off
        return (
            ((-0.52, 0.036, 0.0), (0.15, 0.02, 3.00), MUD, (0.0, 2.0, 0.0), False),
            ((0.52, 0.036, 0.1), (0.15, 0.02, 2.70), MUD, (0.0, -2.0, 0.0), False),
            *(((1.10, 0.07 + 0.012 * i, 0.60), (0.90, 0.05, 0.09), PLANK, (0.0, 45.0 * i, 0.0), False) for i in range(4)),
        )
    if kind == "spilled_sack":
        return (
            ((0.0, 0.15, 0.0), (0.52, 0.24, 0.38), PATCH, (0.0, 20.0, 0.0), False),
            ((0.40, 0.040, 0.14), (0.50, 0.02, 0.30), PATCH_DARK, (0.0, -14.0, 0.0), False),
            *(((x, 0.08, z), (0.10, 0.09, 0.10), rgb, (0.0, 70.0 * x, 0.0), False) for x, z, rgb in ((0.74, 0.02, BRONZE), (0.92, 0.36, IRON), (0.58, 0.46, OCHRE))),
        )
    if kind == "salvage_mat":  # patched canvas and duckboards laid over the cobbles
        return (
            ((0.0, 0.036, 0.0), (1.50, 0.02, 1.10), PATCH, _NO, False),
            ((0.32, 0.046, 0.16), (0.60, 0.02, 0.70), OCHRE, (0.0, 12.0, 0.0), False),
            ((-0.40, 0.046, -0.12), (0.48, 0.02, 0.56), PATCH_DARK, (0.0, -8.0, 0.0), False),
            *(((-0.64 + 0.42 * i, 0.064, -0.86), (0.34, 0.03, 0.60), PLANK if i % 2 else (100, 74, 50), (0.0, 3.0 * (i % 3 - 1), 0.0), False) for i in range(4)),
        )
    if kind == "shard_banner":
        return (
            ((0.0, 0.14, 0.0), (0.52, 0.28, 0.52), STONE, _NO, False),
            ((0.0, 2.10, 0.0), (0.13, 3.90, 0.13), IRON, _NO, False),
            ((0.0, 3.78, 0.08), (1.10, 0.10, 0.10), IRON, _NO, False),
            ((0.0, 2.66, 0.10), (0.94, 2.10, 0.05), (52, 72, 58), _NO, False),
            ((0.0, 2.78, 0.14), (0.24, 0.96, 0.05), WYRD, (0.0, 0.0, 14.0), True),
            ((0.18, 2.58, 0.15), (0.14, 0.52, 0.05), WYRD, (0.0, 0.0, -18.0), True),
        )
    raise KeyError(kind)


# Flames on a prop: kind -> (local offset, size)
PROP_FLAMES: dict[str, tuple[tuple[float, float, float], float]] = {
    "pyre": ((0.0, 0.84, 0.0), 1.9),
}


def _turn(lx: float, lz: float, yaw_deg: float) -> tuple[float, float]:
    a = math.radians(yaw_deg)
    return lx * math.cos(a) + lz * math.sin(a), -lx * math.sin(a) + lz * math.cos(a)


def _place(sc: "CinderCityScene", boxes: tuple[Box, ...], x: float, y: float, z: float, yaw: float) -> None:
    from ursina import Entity

    pivots: dict[bool, Any] = {}
    for pos, scale, rgb, rot, glow in boxes:
        piv = pivots.get(glow)
        if piv is None:
            piv = pivots[glow] = Entity(parent=sc._bucket(x, z, emissive=glow), position=(x, y, z), rotation_y=yaw)
        sc._box(pos, scale, rgb, rot=rot, emissive=glow, parent=piv)


def build_static(sc: "CinderCityScene") -> None:
    data = sc.data
    snap = data.snapshot
    for i, p in enumerate(data.dressing):
        _place(sc, prop_boxes(p.kind), p.x, p.y, p.z, p.yaw)
        fl = PROP_FLAMES.get(p.kind)
        if fl is not None:
            (lx, ly, lz), size = fl
            dx, dz = _turn(lx, lz, p.yaw)
            sc._flame_specs.append((p.x + dx, p.y + ly, p.z + dz, size, 0.7 * i))
    for ward, line in DRESS_LINES.items():
        _hang_line(sc, snap.holders[ward], *line)
    _hang_line(sc, snap.lord, -23.4, 119.4, 23.4, 119.4, 5.6)
    if snap.tide == "low":
        _low_tide(sc)
    _comet_shard(sc)
    if snap.gideon is not None:
        _gideon_camp(sc)


def _hang_line(sc: "CinderCityScene", faction: str, x0: float, z0: float, x1: float, z1: float, height: float) -> None:
    """Something strung over the street: ash banners and bells, a rope bridge, or censers and star cloths."""
    look = LINE_LOOKS.get(faction)
    if look is None:
        return
    cloth, accent = look
    mx, mz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
    length = math.hypot(x1 - x0, z1 - z0)
    gy = sc.data.sample_ground(mx, mz)[0]
    yaw = math.degrees(math.atan2(-(z1 - z0), x1 - x0))  # local +X runs along the line
    boxes: list[Box] = []
    half = length / 2.0
    for sx in (-1.0, 1.0):
        boxes.append(((sx * half, height / 2.0 - 0.4, 0.0), (0.22, height + 1.0, 0.22), TIMBER, _NO, False))
    n = max(5, int(length / 2.2))
    prev: tuple[float, float] | None = None
    sag = min(1.0, 0.05 * length)
    for i in range(n + 1):
        u = i / n
        x, y = -half + length * u, height - sag * 4.0 * u * (1.0 - u)
        if prev is not None:
            cx, cy = (prev[0] + x) / 2.0, (prev[1] + y) / 2.0
            seg = math.hypot(x - prev[0], y - prev[1])
            tilt = -math.degrees(math.atan2(y - prev[1], x - prev[0]))
            if faction == SCAVENGERS:  # a plank bridge from roof to roof
                for sz in (-0.52, 0.52):
                    boxes.append(((cx, cy + 0.62, sz), (seg, 0.06, 0.06), ROPE, (0.0, 0.0, tilt), False))
                    boxes.append(((x, y + 0.30, sz), (0.06, 0.66, 0.05), ROPE, _NO, False))
                for k in (-0.25, 0.25):
                    boxes.append(((cx + k * seg, cy + 0.01 * (i % 2), 0.0), (seg * 0.40, 0.08, 1.0), PLANK if (i + (k > 0)) % 3 else PATCH_DARK, (0.0, 0.0, tilt), False))
                if i % 3 == 1:
                    boxes.append(((cx, cy - 0.46, 0.56), (0.92, 0.82, 0.05), cloth if i % 2 else accent, _NO, False))
            else:
                boxes.append(((cx, cy, 0.0), (seg, 0.05, 0.05), ROPE, (0.0, 0.0, tilt), False))
                if i % 3 == 0:
                    if faction == FLAGELLANTS:  # hand bells
                        boxes.append(((cx, cy - 0.26, 0.0), (0.26, 0.30, 0.26), BRONZE, _NO, False))
                        boxes.append(((cx, cy - 0.44, 0.0), (0.36, 0.09, 0.36), (128, 100, 56), _NO, False))
                    else:  # censers, or Haldrin's shards
                        boxes.append(((cx, cy - 0.34, 0.0), (0.05, 0.60, 0.05), IRON, _NO, False))
                        boxes.append(((cx, cy - 0.78, 0.0), (0.26, 0.34, 0.26), accent, (0.0, 45.0, 0.0), True))
                else:
                    drop = 0.90 if i % 3 == 1 else 1.20
                    boxes.append(((cx, cy - drop / 2.0 - 0.04, 0.0), (0.62, drop, 0.04), cloth, _NO, False))
                    boxes.append(((cx, cy - drop * 0.55, 0.0), (0.18, drop * 0.55, 0.07), accent, _NO, False))
        prev = (x, y)
    _place(sc, tuple(boxes), mx, gy, mz, yaw)


def _low_tide(sc: "CinderCityScene") -> None:
    """The drained canal: mud under the bridge, brick retaining walls, the sewer mouth and the cistern beyond."""
    y = CANAL_BED_Y
    sc._box((34.2, -1.74, 56.0), (20.6, 0.52, 10.6), MUD)
    for px, pz, w, d in ((29.0, 54.2, 3.4, 1.4), (39.0, 58.4, 2.6, 1.6)):
        sc._box((px, -1.465, pz), (w, 0.03, d), (40, 96, 62), emissive=True)
    for px, pz, w, d in ((56.0, 58.4, 2.8, 1.3), (47.2, 53.4, 2.0, 1.1), (52.2, 47.0, 1.1, 2.4), (56.0, 31.0, 3.2, 1.9), (48.4, 37.6, 2.0, 1.4)):
        for k, (ox, oz, sx, sz, yaw) in enumerate(((0.0, 0.0, 0.72, 0.62, 12.0), (0.34, 0.22, 0.52, 0.56, -31.0), (-0.36, -0.18, 0.46, 0.44, 48.0))):
            sc._box((px + ox * w, y + 0.034 + 0.008 * k, pz + oz * d), (sx * w, 0.03, sz * d), (40 + 5 * k, 104 + 9 * k, 64), rot=(0.0, yaw, 0.0), emissive=True)
    walls = (  # x0, x1, z0, z1
        (44.2, 45.94, 60.52, 60.92), (51.06, 61.4, 60.52, 60.92), (44.2, 49.9, 51.18, 51.58), (54.7, 61.4, 51.18, 51.58),
        (49.56, 49.96, 41.1, 51.1), (54.64, 55.04, 41.1, 51.1),
        (44.56, 44.96, 25.6, 41.4), (60.04, 60.44, 25.6, 41.4), (45.0, 60.0, 25.56, 25.96),
        (45.0, 49.5, 41.04, 41.44), (55.1, 60.0, 41.04, 41.44),
    )
    for i, (x0, x1, z0, z1) in enumerate(walls):
        cx, cz, w, d = (x0 + x1) / 2.0, (z0 + z1) / 2.0, x1 - x0, z1 - z0
        sc._box((cx, -0.92, cz), (w, 2.16, d), SEWER_BRICK)
        sc._box((cx, 0.21, cz), (w + 0.14, 0.12, d + 0.14), (104, 98, 84))
        along_x = w > d
        n = max(2, int(max(w, d) / 1.6))
        for k in range(n):  # proud bricks on both faces
            u = (k + 0.5) / n
            for row in range(2):
                off = 0.22 if row else -0.10
                for s in (-1.0, 1.0):
                    bx = x0 + w * u + off if along_x else cx + s * (d and w / 2.0 + 0.015)
                    bz = cz + s * (d / 2.0 + 0.015) if along_x else z0 + d * u + off
                    lo, hi, c = (x0, x1, bx) if along_x else (z0, z1, bz)
                    if c - 0.45 < lo or c + 0.45 > hi:
                        continue
                    size = (0.88, 0.40, 0.03) if along_x else (0.03, 0.40, 0.88)
                    sc._box((bx, -0.86 + 0.60 * row, bz), size, (92 + 6 * ((i + k) % 3), 86, 70))
    # The sewer mouth: a low arch with bars bent aside
    for x in (49.98, 54.62):
        sc._box((x, -0.10, 51.38), (0.62, 2.60, 0.72), STONE)
    sc._box((52.3, 1.34, 51.38), (5.4, 0.46, 0.80), STONE)
    sc._box((52.3, 1.66, 51.38), (1.1, 0.30, 0.92), (112, 106, 104))
    for x, tilt in ((50.62, -14.0), (53.98, 16.0)):
        sc._box((x, 0.06, 51.38), (0.10, 2.30, 0.10), IRON, rot=(0.0, 0.0, tilt))
    # Cistern pillars, rubble banks and glowing slime
    for x, z in ((45.7, 26.7), (59.3, 26.7), (45.7, 40.3), (59.3, 40.3)):
        sc._box((x, -0.30, z), (0.90, 1.90, 0.90), STONE)
        sc._box((x, 0.70, z), (1.08, 0.16, 1.08), (112, 106, 104))
        sc._flame_specs.append((x, 0.96, z, 1.1, x + z))


def _comet_shard(sc: "CinderCityScene") -> None:
    """The rest of the comet, hanging tilted behind the Basilica."""
    for (x, y, z), size, rgb, rot in (
        ((3.0, 21.0, 131.0), (6.4, 26.0, 5.6), (70, 196, 74), (10.0, 24.0, -17.0)),
        ((-2.6, 14.0, 130.0), (3.4, 15.0, 3.2), WYRD, (-8.0, 40.0, 16.0)),
        ((8.6, 15.5, 132.0), (3.0, 13.0, 3.0), (98, 226, 86), (14.0, -12.0, -31.0)),
        ((5.8, 32.0, 130.5), (2.4, 9.0, 2.4), (176, 255, 140), (4.0, 52.0, -22.0)),
    ):
        sc._box((x, y, z), size, rgb, rot=rot, emissive=True)
    for i in range(9):
        a = i * 2.4
        s = 0.9 + 0.35 * (i % 3)
        sc._box((3.0 + math.cos(a) * (7.0 + i * 0.5), 10.0 + 2.6 * i, 131.0 + math.sin(a) * 4.0), (s, s * 0.8, s), STONE, rot=(20.0 * i, 31.0 * i, 9.0 * i))


def _gideon_camp(sc: "CinderCityScene") -> None:
    """The bedroll and pack wyrd_gideon unpacked wherever he stopped."""
    npc = sc.data.gideon_npc
    if npc is None:
        return
    _place(sc, (
        ((0.95, 0.08, 0.30), (0.62, 0.12, 1.50), (92, 104, 84), (0.0, 12.0, 0.0), False),
        ((1.02, 0.19, 0.86), (0.44, 0.14, 0.28), (190, 178, 150), (0.0, 12.0, 0.0), False),
        ((-0.92, 0.22, 0.42), (0.46, 0.44, 0.34), (112, 80, 52), (0.0, -20.0, 0.0), False),
        ((-0.92, 0.50, 0.42), (0.22, 0.18, 0.20), WYRD, (10.0, 30.0, 0.0), True),
    ), npc.x, npc.y, npc.z, 0.0)


ASH_FLECKS = 130
ASH_RADIUS = 19.0
ASH_HEIGHT = 7.0
SMOKE_PUFFS = 6
SMOKE_RADIUS = 42.0
CROWS = 7


class CityLife:
    """Everything in the city's dressing that moves."""

    def __init__(self, sc: "CinderCityScene") -> None:
        from ui.world_plate import PlateGroup
        from ursina import Entity, camera, color
        from ursina.shaders import lit_with_shadows_shader, unlit_shader

        self.data = sc.data
        self.root = Entity(parent=sc.root)
        self._ash = self._make_ash()
        self._smoke: list[tuple[float, float, float, list[Any]]] = []
        for x, z in GRATE_SPOTS:
            puffs = [
                Entity(parent=self.root, model="cube", color=color.rgba32(92, 88, 86, 105), shader=unlit_shader, unlit=True, enabled=False)
                for _ in range(SMOKE_PUFFS)
            ]
            self._smoke.append((x, self.data.sample_ground(x, z)[0], z, puffs))
        self._crows: list[tuple[Any, Any, Any]] = []
        omen = self.data.snapshot.omen
        if omen is not None:
            cx, cz = WARD_CENTRES[omen[0]]
            self._crow_at = (cx, self.data.sample_ground(cx, cz)[0], cz)
            for _ in range(CROWS):
                body = Entity(parent=self.root, model="cube", scale=(0.16, 0.14, 0.52), color=color.rgb32(26, 24, 32), shader=lit_with_shadows_shader)
                wings = [
                    Entity(parent=self.root, model="cube", scale=(0.62, 0.04, 0.26), color=color.rgb32(36, 32, 44), shader=lit_with_shadows_shader)
                    for _ in range(2)
                ]
                self._crows.append((body, *wings))
        self._beams = {
            d.id: Entity(
                parent=self.root, model="cube", position=(d.x, d.y + 5.0, d.z), scale=(0.15, 7.6, 0.15),
                color=color.rgba32(150, 255, 118, 110), shader=unlit_shader, unlit=True, enabled=False,
            )
            for d in self.data.ore_deposits
        }
        self._build_bell()
        self.ui_root = PlateGroup(parent=camera.ui)
        self._gideon = None
        if self.data.gideon_npc is not None:
            from assets.npcs.townsfolk_visual import TownsfolkVisual

            self._gideon = TownsfolkVisual(self.data.gideon_npc, self.root, self.ui_root)

    def _make_ash(self) -> Any:
        """Two heights of drifting flecks in one mesh, so it can be scrolled down and wrapped without a seam."""
        from ursina import Entity, Mesh, Vec3, color
        from ursina.shaders import unlit_shader

        rng = random.Random(88)
        verts: list[Any] = []
        for _ in range(ASH_FLECKS):
            x, z = rng.uniform(-ASH_RADIUS, ASH_RADIUS), rng.uniform(-ASH_RADIUS, ASH_RADIUS)
            y, s, a = rng.uniform(0.0, ASH_HEIGHT), rng.uniform(0.018, 0.042), rng.uniform(0.0, math.pi)
            dx, dz = math.cos(a) * s, math.sin(a) * s
            for lift in (0.0, ASH_HEIGHT):
                p = [Vec3(x - dx, y + lift - s, z - dz), Vec3(x + dx, y + lift - s, z + dz),
                     Vec3(x + dx, y + lift + s, z + dz), Vec3(x - dx, y + lift + s, z - dz)]
                verts += [p[0], p[1], p[2], p[0], p[2], p[3]]
        return Entity(
            parent=self.root, model=Mesh(vertices=verts), color=color.rgba32(186, 180, 172, 170), shader=unlit_shader,
            unlit=True, double_sided=True, enabled=False,
        )

    def _build_bell(self) -> None:
        """The great bell hangs free of the merged plinth so that it can swing once it is mended."""
        from ursina import Entity, color
        from ursina.shaders import lit_with_shadows_shader, unlit_shader

        self.bell = Entity(parent=self.root, position=(BELL_POS[0], COMMONS_Y + 2.15, BELL_POS[1]))
        for pos, scale, rgb in (
            ((0.0, -0.45, 0.0), (2.15, 0.42, 2.15), (144, 118, 66)),
            ((0.0, 0.08, 0.0), (1.72, 0.76, 1.72), (118, 96, 62)),
            ((0.0, 0.62, 0.0), (1.28, 0.36, 1.28), (144, 118, 66)),
            ((0.0, 0.92, 0.0), (0.56, 0.32, 0.32), (38, 40, 46)),
        ):
            Entity(parent=self.bell, model="cube", position=pos, scale=scale, color=color.rgb32(*rgb), shader=lit_with_shadows_shader)
        self._cracks, self._seams = [], []
        for pos, scale, tilt in (((0.36, 0.06, -0.87), (0.11, 0.66, 0.05), 14.0), ((0.24, -0.45, -1.085), (0.10, 0.42, 0.05), -12.0)):
            for bucket, rgb, sh in ((self._cracks, (22, 18, 16), lit_with_shadows_shader), (self._seams, (150, 255, 112), unlit_shader)):
                bucket.append(Entity(
                    parent=self.bell, model="cube", position=pos, scale=scale, rotation_z=tilt, color=color.rgb32(*rgb),
                    shader=sh, enabled=False,
                ))
        self._bell_look = ""
        self._swing = 0.0

    def ring_bell(self) -> None:
        self._swing = 7.0

    def _update_bell(self, dt: float, time_s: float) -> None:
        look = "broken" if self.data.bell_state == "broken" else "mended"
        if look != self._bell_look:
            self._bell_look = look
            for ent in self._cracks:
                ent.enabled = look == "broken"
            for ent in self._seams:
                ent.enabled = look == "mended"
            self.bell.rotation = (16.0, 25.0, -14.0) if look == "broken" else (0.0, 25.0, 0.0)
            self.bell.y = COMMONS_Y + (2.15 if look == "broken" else 2.40)
        if self._swing > 0.0:
            self._swing = max(0.0, self._swing - dt)
            self.bell.rotation_z = math.sin(time_s * 5.2) * 20.0 * min(1.0, self._swing / 3.0)

    def update(self, dt: float, time_s: float, px: float, py: float, pz: float, *, show_ui: bool) -> None:
        self._ash.enabled = True
        self._ash.position = (
            px + math.sin(time_s * 0.23) * 1.2, py - 1.0 - (time_s * 0.55) % ASH_HEIGHT, pz + math.cos(time_s * 0.17) * 1.0,
        )
        for i, (x, y, z, puffs) in enumerate(self._smoke):
            near = math.hypot(x - px, z - pz) < SMOKE_RADIUS
            for k, ent in enumerate(puffs):
                if ent.enabled != near:
                    ent.enabled = near
                if not near:
                    continue
                u = (time_s * 0.075 + k / SMOKE_PUFFS + 0.13 * i) % 1.0
                size = 0.24 + 0.62 * u
                if u > 0.85:
                    size *= (1.0 - u) / 0.15
                ent.position = (x + 1.3 * u * u + math.sin(u * 9.0 + i) * 0.28, y + 0.25 + 4.2 * u, z + math.sin(u * 6.0 + 2.0 * i) * 0.24)
                ent.scale = max(0.02, size)
                ent.rotation_y = 40.0 * k + time_s * 12.0
        for i, (body, left, right) in enumerate(self._crows):
            cx, cy, cz = self._crow_at
            a = time_s * (0.75 + 0.04 * i) + math.tau * i / CROWS
            r = 3.4 + 0.9 * (i % 3)
            x, y, z = cx + math.sin(a) * r, cy + 5.2 + 0.5 * (i % 4) + 0.25 * math.sin(time_s * 1.3 + i), cz + math.cos(a) * r
            yaw = math.degrees(a) + 90.0
            body.position, body.rotation_y = (x, y, z), yaw
            flap = 24.0 * math.sin(time_s * 9.0 + 1.7 * i)
            for ent, s in ((left, -1.0), (right, 1.0)):
                ox, oz = _turn(s * 0.36, 0.0, yaw)
                ent.position = (x + ox, y + 0.05 + 0.31 * math.sin(math.radians(flap)), z + oz)
                ent.rotation = (0.0, yaw, -s * flap)
        for d in self.data.ore_deposits:
            beam = self._beams.get(d.id)
            if beam is not None:
                show = self.data.wyrd_sight and not d.is_depleted
                if beam.enabled != show:
                    beam.enabled = show
        self._update_bell(dt, time_s)
        if self._gideon is not None:
            self._gideon.update(time_s, show_ui=show_ui)

    def set_active(self, active: bool) -> None:
        self.ui_root.enabled = active
        if not active and self._gideon is not None:
            self._gideon.set_ui_enabled(False)

    def destroy(self) -> None:
        from ursina import destroy

        if self._gideon is not None:
            self._gideon.destroy_all()  # its plate is not a child of ui_root
            self._gideon = None
        destroy(self.ui_root)
        self._smoke.clear()
        self._crows.clear()
        self._beams.clear()
