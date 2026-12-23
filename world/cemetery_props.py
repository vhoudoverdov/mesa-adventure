"""Static chunk-batched geometry for Gallowmere Cemetery (fence, headstones, mausoleum, altar)."""
from __future__ import annotations

import math

from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader

from world.cemetery_data import (
    CEMETERY_CENTER,
    CEMETERY_GROUND_Y,
    DEAD_GROVE,
    DEAD_TREE_LOCALS,
    FENCE_HALF_X,
    GATE_HINGE_Z,
    GATE_LEAF_LEN,
    GATE_POST_Z,
    GRAVES,
    MAUSOLEUM_LOCAL,
    OPEN_GRAVE_LOCAL,
    RITUAL_LOCAL,
    fence_runs,
    gate_leaf_yaw,
)
from world.overworld_data import sample_terrain_height

IRON = (38, 40, 50)
IRON_LT = (62, 62, 76)
PILLAR = (92, 90, 98)
PILLAR_CAP = (64, 62, 72)
STONE = (134, 136, 142)
STONE_DK = (100, 102, 110)
STONE_PALE = (164, 160, 152)
MOSS = (84, 112, 66)
ENGRAVE = (52, 52, 62)
SOIL = (68, 52, 50)
SOIL_DK = (46, 36, 38)
BONE = (214, 208, 188)
BARK = (60, 50, 52)
DRY_GRASS = (128, 116, 84)
SOUL_GREEN = (128, 244, 164)
SOUL_VIOLET = (176, 112, 236)
# One half of the gate arch in (|z| from the gate centre, height) pairs, pillar cap to crown bar
ARCH_SEGMENTS = (((1.55, 2.40), (1.12, 2.88)), ((1.12, 2.88), (0.55, 3.08)))


class CemeteryGateVisual:
    """The two swinging gate leaves: live entities (not chunk-baked) that ease open and shut."""

    SWING_DEG_PER_S = 120.0

    def __init__(self, parent, is_open: bool) -> None:
        cx, cz = CEMETERY_CENTER
        self.root = Entity(parent=parent, position=(cx + FENCE_HALF_X, CEMETERY_GROUND_Y, cz))
        self.leaves: list[tuple[float, Entity]] = []
        for side in (-1.0, 1.0):
            leaf = Entity(parent=self.root, position=(0.0, 0.0, side * GATE_HINGE_Z),
                          rotation_y=gate_leaf_yaw(side, is_open))
            self.leaves.append((side, leaf))

            def part(pos, scale, rgb, rot_z: float = 0.0, par=leaf) -> None:
                Entity(parent=par, model="cube", position=pos, scale=scale, rotation_z=rot_z,
                       color=color.rgb32(*rgb), shader=lit_with_shadows_shader)

            # Bars run from the hinge along local -X, tallest where the leaves meet
            for ry in (0.30, 1.14):
                part((-GATE_LEAF_LEN * 0.5, ry, 0.0), (GATE_LEAF_LEN, 0.085, 0.085), IRON_LT)
            for i in range(5):
                h = 1.70 - 0.10 * i
                px = -GATE_LEAF_LEN + 0.10 + 0.29 * i
                part((px, h * 0.5 + 0.04, 0.0), (0.055, h, 0.055), IRON)
                part((px, h + 0.09, 0.0), (0.11, 0.11, 0.034), IRON_LT, 45.0)

    def update(self, dt: float, is_open: bool) -> None:
        step = self.SWING_DEG_PER_S * dt
        for side, leaf in self.leaves:
            delta = gate_leaf_yaw(side, is_open) - leaf.rotation_y
            if abs(delta) > 0.01:
                leaf.rotation_y += max(-step, min(step, delta))


def build_cemetery(scene) -> None:
    """Emit every static cemetery prop through `scene` (`WorldScene._box` / `_static_parent`)."""
    cx, cz = CEMETERY_CENTER
    gy = CEMETERY_GROUND_Y
    box = scene._box

    def glow(pos, scale, rgb, rot_y: float = 0.0) -> None:
        box(pos, scale, rgb, rot_y=rot_y, emissive=True)

    def pivot(lx: float, lz: float, yaw: float = 0.0, *, y: float = 0.0, tilt_x: float = 0.0, tilt_z: float = 0.0):
        x, z = cx + lx, cz + lz
        return Entity(parent=scene._static_parent(x, z), position=(x, gy + y, z), rotation=(tilt_x, yaw, tilt_z))

    _build_fence(box, pivot, cx, cz, gy)
    for i, (lx, lz, kind) in enumerate(GRAVES):
        _build_grave(box, pivot, lx, lz, kind, i)
    _build_mausoleum(box, glow, cx + MAUSOLEUM_LOCAL[0], gy, cz + MAUSOLEUM_LOCAL[1])
    _build_altar(box, glow, cx + RITUAL_LOCAL[0], gy, cz + RITUAL_LOCAL[1])
    _build_open_grave(box, pivot, OPEN_GRAVE_LOCAL[0], OPEN_GRAVE_LOCAL[1])
    for k, (lx, lz) in enumerate(DEAD_TREE_LOCALS):
        _build_dead_tree(box, pivot, lx, lz, k)
    for k, (lx, lz, size) in enumerate(DEAD_GROVE):
        # Rooted on the open fen's own ground (slightly sunk), each listing a little differently
        root_y = float(sample_terrain_height(cx + lx, cz + lz)) - gy - 0.06
        _build_dead_tree(box, pivot, lx, lz, k + 2, size=size, y=root_y, lean=float((k * 29) % 13 - 6))

    # Worn flagstone path from the gate to the mausoleum steps
    x_l, k = 9.6, 0
    while x_l > -4.4:
        box((cx + x_l, gy + 0.015, cz + (0.14 if k % 2 else -0.12)), (0.82, 0.07, 1.30 - 0.16 * (k % 3)),
            STONE_DK if k % 3 else PILLAR, rot_y=float((k * 37) % 9 - 4))
        x_l -= 0.98
        k += 1

    # Dead grass, scattered bones and grave candles
    for i, (lx, lz) in enumerate(
        ((7.6, 3.9), (7.9, -3.6), (4.1, 6.4), (1.2, -6.4), (-2.0, -1.5), (-5.0, 3.0), (-7.8, -6.4), (4.0, -1.4),
         (1.3, 6.6), (-7.9, 2.9), (6.9, 6.4), (-1.9, -6.5))
    ):
        for j, (dx, dz, h) in enumerate(((0.0, 0.0, 0.34), (0.13, 0.07, 0.24), (-0.10, 0.10, 0.19))):
            box((cx + lx + dx, gy + h * 0.5, cz + lz + dz), (0.05, h, 0.05), DRY_GRASS,
                rot_z=float((i * 7 + j * 19) % 30 - 15))
    for bx_l, bz_l, yaw in ((4.3, 1.4, 25.0), (-2.2, -4.0, -60.0), (7.0, -1.5, 70.0)):
        box((cx + bx_l, gy + 0.05, cz + bz_l), (0.46, 0.07, 0.08), BONE, rot_y=yaw)
        box((cx + bx_l + 0.30, gy + 0.07, cz + bz_l + 0.18), (0.17, 0.14, 0.16), BONE, rot_y=yaw)
    for lx, lz in ((6.2, -2.2), (3.1, 3.4), (0.2, -3.3), (-4.7, -1.2), (-4.7, 1.2)):
        for dx, h in ((0.0, 0.22), (0.14, 0.14)):
            box((cx + lx + dx, gy + h * 0.5, cz + lz), (0.08, h, 0.08), BONE)
            glow((cx + lx + dx, gy + h + 0.05, cz + lz), (0.055, 0.09, 0.055), SOUL_GREEN)


def _build_fence(box, pivot, cx: float, cz: float, gy: float) -> None:
    posts: set[tuple[float, float]] = set()
    for (ax, az), (bx, bz) in fence_runs():
        posts.update(((ax, az), (bx, bz)))
        along_x = abs(bx - ax) > abs(bz - az)
        length = math.hypot(bx - ax, bz - az)
        mid_x, mid_z = cx + (ax + bx) * 0.5, cz + (az + bz) * 0.5
        for ry in (0.30, 1.02):
            box((mid_x, gy + ry, mid_z), (length, 0.08, 0.085) if along_x else (0.085, 0.08, length), IRON_LT)
        n = int(length / 0.36)
        for i in range(1, n):
            t = i / n
            px, pz = cx + ax + (bx - ax) * t, cz + az + (bz - az) * t
            tall = i % 2 == 0
            h = 1.34 if tall else 1.18
            box((px, gy + h * 0.5, pz), (0.055, h, 0.055), IRON)
            # Spear finial (diamond) on every bar
            sz_f = 0.115 if tall else 0.09
            yaw = 0.0 if along_x else 90.0
            fin = pivot(px - cx, pz - cz, yaw, y=h + 0.04)
            box((0.0, 0.0, 0.0), (sz_f, sz_f, 0.034), IRON_LT, parent=fin, rot_z=45.0)
    gate_posts = {(FENCE_HALF_X, -GATE_POST_Z), (FENCE_HALF_X, GATE_POST_Z)}
    for lx, lz in sorted(posts - gate_posts):
        x, z = cx + lx, cz + lz
        box((x, gy + 0.10, z), (0.66, 0.24, 0.66), PILLAR_CAP)
        box((x, gy + 0.82, z), (0.48, 1.40, 0.48), PILLAR)
        box((x, gy + 1.57, z), (0.64, 0.14, 0.64), PILLAR_CAP)
        box((x, gy + 1.73, z), (0.30, 0.20, 0.30), PILLAR)
        box((x, gy + 1.90, z), (0.17, 0.17, 0.17), PILLAR_CAP, rot_y=45.0)

    # Gate: tall pillars and a stepped iron arch crowned with a skull (the leaves are `CemeteryGateVisual`)
    gx = cx + FENCE_HALF_X
    for sgn in (-1.0, 1.0):
        z = cz + sgn * GATE_POST_Z
        box((gx, gy + 0.14, z), (0.85, 0.32, 0.85), PILLAR_CAP)
        box((gx, gy + 1.20, z), (0.60, 2.10, 0.60), PILLAR)
        box((gx, gy + 2.33, z), (0.80, 0.18, 0.80), PILLAR_CAP)
        box((gx, gy + 2.55, z), (0.34, 0.26, 0.34), BONE)
        for ez in (-0.08, 0.08):
            box((gx + 0.175, gy + 2.57, z + ez), (0.03, 0.08, 0.08), ENGRAVE)
        # Arch half: joined segments rising from the pillar cap to the crown bar
        for (z0, y0), (z1, y1) in ARCH_SEGMENTS:
            dz, dy = sgn * (z1 - z0), y1 - y0
            box((gx, gy + (y0 + y1) * 0.5, cz + sgn * (z0 + z1) * 0.5), (0.09, 0.09, math.hypot(dz, dy)), IRON,
                rot_x=-math.degrees(math.atan(dy / dz)))
            box((gx, gy + y1, cz + sgn * z1), (0.12, 0.12, 0.12), IRON_LT)
    box((gx, gy + 3.08, cz), (0.10, 0.10, 1.10), IRON)
    box((gx, gy + 3.30, cz), (0.30, 0.30, 0.30), BONE)
    box((gx, gy + 3.12, cz), (0.22, 0.09, 0.22), BONE)
    for ez in (-0.075, 0.075):
        box((gx + 0.155, gy + 3.32, cz + ez), (0.03, 0.085, 0.085), ENGRAVE)


def _build_grave(box, pivot, lx: float, lz: float, kind: str, idx: int) -> None:
    """One headstone in the given condition; local +Z is the engraved face."""
    yaw = 90.0 + float((idx * 53) % 11 - 5)
    stone = (STONE, STONE_DK, STONE_PALE)[idx % 3]
    piv = pivot(lx, lz, yaw)

    def part(pos, scale, rgb, **kw) -> None:
        box(pos, scale, rgb, parent=kw.pop("par", piv), **kw)

    def rounded(par) -> None:
        part((0.0, 0.47, 0.0), (0.70, 0.66, 0.18), stone, par=par)
        part((0.0, 0.87, 0.0), (0.54, 0.14, 0.158), stone, par=par)
        part((0.0, 0.99, 0.0), (0.32, 0.10, 0.136), stone, par=par)
        for y, w in ((0.66, 0.42), (0.54, 0.32), (0.42, 0.38)):
            part((0.0, y, 0.095), (w, 0.045, 0.022), ENGRAVE, par=par)

    plinth = (0.88, 0.14, 0.36)
    if kind == "intact":
        part((0.0, 0.07, 0.0), plinth, PILLAR_CAP)
        rounded(piv)
    elif kind == "mossy":
        part((0.0, 0.07, 0.0), plinth, PILLAR_CAP)
        rounded(piv)
        part((-0.18, 0.28, 0.101), (0.28, 0.22, 0.022), MOSS)
        part((0.21, 0.19, 0.114), (0.18, 0.12, 0.022), MOSS)
        part((0.04, 1.055, 0.0), (0.36, 0.05, 0.17), MOSS)
        part((-0.30, 0.165, 0.07), (0.24, 0.07, 0.30), MOSS)
    elif kind == "leaning":
        lean = pivot(lx, lz, yaw, y=-0.06, tilt_x=-7.0, tilt_z=16.0 if idx % 2 else -14.0)
        rounded(lean)
        part((0.30, 0.04, 0.10), (0.34, 0.10, 0.30), SOIL_DK)
    elif kind == "cross":
        part((0.0, 0.07, 0.0), plinth, PILLAR_CAP)
        part((0.0, 0.69, 0.0), (0.18, 1.12, 0.16), stone)
        part((0.0, 0.92, 0.0), (0.68, 0.18, 0.132), stone)
        part((0.0, 0.92, 0.078), (0.10, 0.10, 0.022), ENGRAVE, rot_z=45.0)
    elif kind == "obelisk":
        part((0.0, 0.11, 0.0), (0.68, 0.22, 0.68), PILLAR_CAP)
        part((0.0, 0.72, 0.0), (0.42, 1.0, 0.42), stone)
        part((0.0, 1.30, 0.0), (0.28, 0.18, 0.28), stone)
        part((0.0, 1.45, 0.0), (0.15, 0.15, 0.15), STONE_DK, rot_y=45.0)
        part((0.0, 0.80, 0.215), (0.08, 0.46, 0.022), ENGRAVE)
    elif kind == "cracked":
        part((0.0, 0.07, 0.0), plinth, PILLAR_CAP)
        part((-0.195, 0.55, 0.0), (0.33, 0.82, 0.18), stone)
        part((-0.20, 1.02, 0.0), (0.20, 0.12, 0.158), stone)
        part((0.215, 0.40, 0.0), (0.31, 0.54, 0.18), stone, rot_z=9.0)
        part((0.30, 0.09, 0.46), (0.30, 0.15, 0.22), stone, rot_y=28.0)
        part((0.05, 0.06, 0.38), (0.12, 0.10, 0.12), STONE_DK, rot_y=50.0)
    elif kind == "broken":
        part((0.0, 0.07, 0.0), plinth, PILLAR_CAP)
        part((0.0, 0.30, 0.0), (0.70, 0.34, 0.18), stone)
        part((-0.22, 0.52, 0.0), (0.22, 0.14, 0.158), stone)
        part((0.14, 0.49, 0.0), (0.16, 0.08, 0.136), stone)
        part((0.20, 0.10, 0.48), (0.50, 0.14, 0.34), stone, rot_y=-22.0)
    elif kind == "toppled":
        part((0.0, 0.07, 0.0), plinth, PILLAR_CAP)
        part((0.0, 0.20, 0.0), (0.62, 0.14, 0.18), STONE_DK)
        part((0.05, 0.09, 0.76), (0.70, 0.17, 0.94), stone, rot_y=9.0)
        for z, w in ((0.60, 0.40), (0.78, 0.30), (0.96, 0.36)):
            part((0.05, 0.182, z), (w, 0.022, 0.05), ENGRAVE, rot_y=9.0)
        return  # the fallen slab covers its own mound

    # Grave mound in front of the stone
    part((0.0, 0.035, 0.94), (0.74, 0.12, 1.14), SOIL)
    part((0.0, 0.105, 0.92), (0.50, 0.08, 0.92), SOIL_DK)


def _build_mausoleum(box, glow, x: float, gy: float, z: float) -> None:
    """Squat family vault at the west end, its door (east face) leaking violet light."""
    wall = (104, 102, 112)
    box((x, gy + 0.11, z), (2.80, 0.26, 3.80), PILLAR_CAP)
    box((x, gy + 1.19, z), (2.40, 1.90, 3.30), wall)
    box((x, gy + 2.24, z), (2.72, 0.20, 3.62), PILLAR_CAP)
    box((x, gy + 2.46, z), (2.30, 0.24, 3.00), STONE_DK)
    box((x, gy + 2.70, z), (1.70, 0.24, 2.10), PILLAR_CAP)
    box((x, gy + 2.93, z), (0.90, 0.22, 1.20), STONE_DK)
    box((x, gy + 3.19, z), (0.32, 0.30, 0.32), BONE)
    for ez in (-0.075, 0.075):
        box((x + 0.165, gy + 3.21, z + ez), (0.03, 0.085, 0.085), ENGRAVE)
    # Corner pilasters
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            box((x + sx * 1.14, gy + 1.19, z + sz * 1.59), (0.30, 1.88, 0.30), STONE)
    box((x + 1.215, gy + 0.905, z), (0.06, 1.35, 0.95), (30, 24, 38))
    for sz in (-1.0, 1.0):
        box((x + 1.27, gy + 1.03, z + sz * 0.68), (0.24, 1.62, 0.22), STONE_PALE)
    box((x + 1.27, gy + 1.95, z), (0.30, 0.22, 1.74), STONE_PALE)
    glow((x + 1.25, gy + 0.90, z), (0.022, 1.20, 0.05), SOUL_VIOLET)
    glow((x + 1.43, gy + 1.95, z), (0.03, 0.10, 0.10), SOUL_GREEN)
    box((x + 1.65, gy + 0.05, z), (0.50, 0.14, 1.60), STONE_DK)


def _build_altar(box, glow, x: float, gy: float, z: float) -> None:
    """The working slab: skull, black candles and a ring of violet/green sigils."""
    for sx in (-0.52, 0.52):
        box((x + sx, gy + 0.21, z), (0.26, 0.44, 0.66), STONE_DK)
    box((x, gy + 0.55, z), (1.56, 0.24, 0.92), PILLAR_CAP)
    box((x, gy + 0.68, z), (0.60, 0.022, 0.96), (78, 34, 86))  # runner cloth
    box((x, gy + 0.80, z), (0.24, 0.22, 0.24), BONE)
    for ex in (-0.058, 0.058):
        glow((x + ex, gy + 0.82, z - 0.125), (0.055, 0.055, 0.022), SOUL_GREEN)
    for sx in (-0.58, 0.58):
        for sz, h in ((-0.26, 0.28), (0.24, 0.18)):
            box((x + sx, gy + 0.66 + h * 0.5, z + sz), (0.09, h, 0.09), (30, 28, 34))
            glow((x + sx, gy + 0.72 + h, z + sz), (0.05, 0.10, 0.05), SOUL_VIOLET)
    for i in range(10):
        a = math.tau * i / 10.0
        glow((x + math.cos(a) * 1.38, gy + 0.025, z + math.sin(a) * 1.38), (0.22, 0.04, 0.22),
             SOUL_VIOLET if i % 2 else SOUL_GREEN, rot_y=45.0 - math.degrees(a))


def _build_open_grave(box, pivot, lx: float, lz: float) -> None:
    """A freshly dug pit: dark floor, raised soil lip, spoil heap, spade and a waiting coffin lid."""
    piv = pivot(lx, lz, 0.0)

    def part(pos, scale, rgb, **kw) -> None:
        box(pos, scale, rgb, parent=piv, **kw)

    part((0.0, 0.02, 0.0), (1.50, 0.05, 0.76), (14, 10, 16))
    for sz in (-0.47, 0.47):
        part((0.0, 0.08, sz), (1.90, 0.18, 0.20), SOIL)
    for sx in (-0.85, 0.85):
        part((sx, 0.07, 0.0), (0.22, 0.15, 0.78), SOIL_DK)
    part((1.55, 0.14, 0.05), (0.90, 0.30, 0.90), SOIL, rot_y=18.0)
    part((1.55, 0.36, 0.05), (0.54, 0.22, 0.54), SOIL_DK, rot_y=38.0)
    part((1.50, 0.82, 0.05), (0.07, 0.92, 0.07), (112, 82, 54), rot_z=12.0)
    part((1.39, 1.29, 0.05), (0.24, 0.07, 0.08), (112, 82, 54), rot_z=12.0)
    part((-0.15, 0.09, 1.05), (1.45, 0.12, 0.56), (78, 56, 42), rot_y=-8.0)
    part((-0.15, 0.165, 1.05), (0.90, 0.04, 0.08), IRON_LT, rot_y=-8.0)


def _build_dead_tree(
    box, pivot, lx: float, lz: float, k: int, *, size: float = 1.0, y: float = 0.0, lean: float = 0.0
) -> None:
    piv = pivot(lx, lz, 40.0 + 115.0 * k, y=y, tilt_z=lean)

    def part(pos, scale, rot_z: float = 0.0, rot_x: float = 0.0) -> None:
        box(tuple(v * size for v in pos), tuple(v * size for v in scale), BARK, parent=piv, rot_z=rot_z, rot_x=rot_x)

    part((0.0, 0.70, 0.0), (0.44, 1.44, 0.44))
    part((0.06, 1.85, 0.0), (0.30, 0.95, 0.30), rot_z=8.0)
    part((0.16, 2.72, 0.0), (0.17, 0.85, 0.17), rot_z=14.0)
    part((-0.50, 1.95, 0.02), (0.13, 1.20, 0.13), rot_z=-52.0)
    part((-1.00, 2.52, 0.02), (0.085, 0.60, 0.085), rot_z=-12.0)
    part((0.62, 2.35, -0.03), (0.11, 0.95, 0.11), rot_z=58.0)
    part((0.05, 2.05, 0.42), (0.09, 0.85, 0.09), rot_x=52.0)
    for sx, sz in ((0.34, 0.05), (-0.24, 0.26), (-0.14, -0.33)):
        part((sx, 0.07, sz), (0.36, 0.16, 0.18))
