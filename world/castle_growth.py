"""What the frontier adds to the outside of Crownwatch Castle (`core/crown_seat.py`): a banner for every friendly fort
along the causeway, the beacon, scaffolding, higher walls by level, and a raider camp while a warhost stands at the gates.

Boxes are in the castle's own frame (`_add_crownwatch_castle_exterior`): origin at `CASTLE_EXTERIOR_CENTER`, local +Z to
the West (the gatehouse side) and local +X to world +Z. `growth_boxes` is pure; `CastleGrowthVisual` batches it into one
lit and one glowing mesh and rebuilds only when its key changes. `growth_colliders` are in world space.
"""
from __future__ import annotations

import math
from typing import Any

from world import castle_terrace as terrace

RGB = tuple[int, int, int]
Vec3 = tuple[float, float, float]
BoxSpec = tuple[Vec3, Vec3, RGB, float, bool, str]            # (centre, size, colour, rot_y, glows, flame tag)
# (wall level, walls under way, ((site_id, colour), ...), beacon lit, raiders at the gates)
GrowthKey = tuple[int, bool, tuple[tuple[str, RGB], ...], bool, bool]

CORE: RGB = (98, 104, 114)
ASHLAR: tuple[RGB, ...] = ((166, 172, 180), (176, 182, 190), (152, 158, 168), (142, 148, 158))
STONE_LIGHT: RGB = (194, 200, 208)
STONE_MID: RGB = (134, 140, 150)
STONE_MAIN: RGB = (166, 172, 180)
SLIT: RGB = (52, 56, 64)
TIMBER: RGB = (66, 46, 30)
PLANK: RGB = (150, 112, 70)
ROPE: RGB = (188, 164, 116)
IRON: RGB = (40, 42, 48)
GOLD: RGB = (228, 188, 72)
HIDE: RGB = (122, 84, 56)
HIDE_DARK: RGB = (92, 62, 44)
RAIDER_RED: RGB = (150, 34, 30)
BONE: RGB = (222, 212, 188)
FLAME: RGB = (255, 150, 46)
FLAME_CORE: RGB = (255, 226, 140)

GROUND = -1.0                                                # footings end well below the lawn
BASTION_X, BASTION_Z, BASTION_HALF = 6.9, 5.7, 1.05
OUTER_T = 0.62                                               # thickness of the outer curtain wall
OUTER_H = 2.05
GATE_GAP_X = 1.74                                            # the outer wall leaves the causeway open
GARDEN_JOIN_Z = -3.02                                        # where it meets the garden's west wall
SITE_ORDER: tuple[str, ...] = ("badlands_pass", "fen_causeway", "taiga_ridge", "dwarven_approach", "cove_waypost", "hollow_glade")
CAMP_TENTS: tuple[tuple[float, float, float], ...] = ((6.2, 13.6, 20.0), (-6.4, 14.0, -24.0), (9.4, 11.2, 48.0), (-9.6, 11.4, -52.0))
CAMP_FIRES: tuple[tuple[float, float], ...] = ((4.0, 11.6), (-4.2, 11.8))


class _Boxes:
    def __init__(self) -> None:
        self.out: list[BoxSpec] = []

    def span(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, rgb: RGB, *, glow: bool = False, tag: str = "") -> None:
        self.out.append(((0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)), (x1 - x0, y1 - y0, z1 - z0), rgb, 0.0, glow, tag))

    def turned(self, cx: float, cz: float, rot: float, dx: float, y: float, dz: float, size: Vec3, rgb: RGB) -> None:
        """A box of a prop that stands at `(cx, cz)` turned by `rot` degrees about the vertical."""
        r = math.radians(rot)
        self.out.append(((cx + dx * math.cos(r) + dz * math.sin(r), y, cz - dx * math.sin(r) + dz * math.cos(r)), size, rgb, rot, False, ""))

    def ashlar(self, axis: str, plane: float, out: float, a0: float, a1: float, y0: float, y1: float, seed: int) -> None:
        """Running-bond blocks proud of one wall face (`axis` is the face's normal)."""
        rows = max(2, round((y1 - y0) / 0.42))
        n = max(1, round((a1 - a0) / 0.86))
        ph, pw = (y1 - y0) / rows, (a1 - a0) / n
        for r in range(rows):
            weights = [0.5] + [1.0] * (n - 1) + [0.5] if r % 2 and n > 1 else [1.0] * n
            a = a0
            for i, w in enumerate(weights):
                b = a + w * pw
                proud = 0.038 if (seed + r * 3 + i * 5) % 4 == 1 else 0.026
                d0, d1 = sorted((plane - out * 0.03, plane + out * proud))
                u0, u1, v0, v1 = a + 0.016, b - 0.016, y0 + r * ph + 0.016, y0 + (r + 1) * ph - 0.016
                rgb = ASHLAR[(seed * 13 + r * 7 + i * 11) % 4]
                if axis == "x":
                    self.span(d0, d1, v0, v1, u0, u1, rgb)
                else:
                    self.span(u0, u1, v0, v1, d0, d1, rgb)
                a = b


def _banners(b: _Boxes, banners: tuple[tuple[str, RGB], ...]) -> None:
    """One pole per friendly fort beside the causeway, always in the same place."""
    for sid, rgb in banners:
        i = SITE_ORDER.index(sid)
        side, z = (1.0 if i % 2 else -1.0), 5.20 + 0.58 * (i // 2)
        x = side * 1.50
        b.span(x - 0.045, x + 0.045, GROUND, 4.02, z - 0.045, z + 0.045, TIMBER)
        b.span(x - 0.085, x + 0.085, 4.02, 4.18, z - 0.085, z + 0.085, GOLD)
        xa, xb = sorted((x + side * 0.045, x + side * 0.72))
        b.span(xa, xb, 3.84, 3.90, z - 0.03, z + 0.03, IRON)
        xa, xb = sorted((x + side * 0.10, x + side * 0.68))
        b.span(xa, xb, 2.86, 3.84, z - 0.02, z + 0.02, rgb)
        xc = x + side * 0.39
        for dx in (-0.19, 0.19):                             # swallow tail
            b.span(xc + dx - 0.10, xc + dx + 0.10, 2.62, 2.86, z - 0.02, z + 0.02, rgb)
        b.span(xc - 0.11, xc + 0.11, 3.22, 3.48, z - 0.035, z + 0.035, GOLD)


def _beacon(b: _Boxes, lit: bool) -> None:
    """Iron fire basket on the rear-left tower. It burns while a fort is under attack or a warhost marches."""
    x, z, y = -4.46, -3.25, 6.32
    b.span(x - 0.34, x + 0.34, y, y + 0.16, z - 0.34, z + 0.34, STONE_MID)
    b.span(x - 0.08, x + 0.08, y + 0.16, y + 0.66, z - 0.08, z + 0.08, IRON)
    b.span(x - 0.40, x + 0.40, y + 0.66, y + 0.74, z - 0.40, z + 0.40, IRON)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            b.span(x + sx * 0.36 - 0.035, x + sx * 0.36 + 0.035, y + 0.74, y + 1.06, z + sz * 0.36 - 0.035, z + sz * 0.36 + 0.035, IRON)
    for dz in (-0.17, 0.0, 0.17):
        b.span(x - 0.28, x + 0.28, y + 0.74, y + 0.87, z + dz - 0.07, z + dz + 0.07, TIMBER)
    if lit:
        b.span(x - 0.26, x + 0.26, y + 0.88, y + 1.62, z - 0.26, z + 0.26, FLAME, glow=True, tag="outer")
        b.span(x - 0.14, x + 0.14, y + 0.90, y + 1.96, z - 0.14, z + 0.14, FLAME_CORE, glow=True, tag="core")


def _parapets(b: _Boxes) -> None:
    """Level 1: an overhanging stone parapet with arrow slits along the north wall, and the tavern's terrace on the south."""
    terrace.emit_terrace(b, GROUND)
    for side, x0 in ((1.0, 5.20),):
        xa, xb = sorted((side * x0, side * (x0 + 0.26)))
        b.span(xa, xb, 4.32, 5.16, -1.90, 1.46, CORE)
        b.ashlar("x", side * (x0 + 0.26), side, -1.90, 1.46, 4.34, 5.14, 61)
        b.span(xa - 0.05, xb + 0.05, 5.16, 5.26, -1.94, 1.50, STONE_LIGHT)
        for i in range(4):
            z = -1.66 + i * 0.96
            b.span(xa - 0.03, xb + 0.03, 5.26, 5.62, z - 0.26, z + 0.26, STONE_MAIN)
            b.span(xa - 0.06, xb + 0.06, 5.62, 5.69, z - 0.29, z + 0.29, STONE_LIGHT)
        face = side * (x0 + 0.26)
        for z in (-1.18, -0.22, 0.74):
            xs = sorted((face, face + side * 0.055))
            b.span(*xs, 4.52, 4.98, z - 0.05, z + 0.05, SLIT)
        for z in (-1.70, -0.60, 0.50, 1.26):                 # corbels carrying the overhang down to the wall
            xs = sorted((side * 4.98, side * (x0 + 0.20)))
            b.span(*xs, 3.80, 4.05, z - 0.11, z + 0.11, STONE_MID)
            xs = sorted((side * 5.15, side * (x0 + 0.23)))
            b.span(*xs, 4.05, 4.32, z - 0.14, z + 0.14, STONE_MID)


def _bastions(b: _Boxes, sides: tuple[float, ...] = (-1.0, 1.0)) -> None:
    """Level 2: square towers in front of both corners, each with a mounted ballista."""
    h, half = 3.05, BASTION_HALF
    for side in sides:
        x, z = side * BASTION_X, BASTION_Z
        b.span(x - half, x + half, GROUND, h, z - half, z + half, CORE)
        b.span(x - half - 0.12, x + half + 0.12, GROUND, 0.34, z - half - 0.12, z + half + 0.12, STONE_MID)
        for axis, plane, out, c in (("x", x + half, 1.0, z), ("x", x - half, -1.0, z), ("z", z + half, 1.0, x), ("z", z - half, -1.0, x)):
            b.ashlar(axis, plane, out, c - half, c + half, 0.36, h - 0.02, int(71 + 7 * side + 3 * out + (axis == "x")))
        b.span(x - half - 0.14, x + half + 0.14, h, h + 0.18, z - half - 0.14, z + half + 0.14, STONE_LIGHT)
        t = h + 0.18
        for i in (-1, 0, 1):
            for dx, dz in ((i * 0.84, 0.98), (i * 0.84, -0.98), (0.98, i * 0.84), (-0.98, i * 0.84)):
                if i and abs(dx) < 0.9:                      # the corners belong to the x rows
                    continue
                b.span(x + dx - 0.17, x + dx + 0.17, t, t + 0.38, z + dz - 0.17, z + dz + 0.17, STONE_MAIN)
                b.span(x + dx - 0.20, x + dx + 0.20, t + 0.38, t + 0.45, z + dz - 0.20, z + dz + 0.20, STONE_LIGHT)
        b.span(x - 0.10, x + 0.10, 1.35, 2.15, z + half + 0.02, z + half + 0.065, SLIT)
        b.span(x - 0.12, x + 0.12, t, t + 0.42, z - 0.12, z + 0.12, TIMBER)      # the ballista
        b.span(x - 0.09, x + 0.09, t + 0.42, t + 0.56, z - 0.62, z + 0.66, PLANK)
        b.span(x - 0.60, x + 0.60, t + 0.44, t + 0.54, z + 0.28, z + 0.38, TIMBER)
        b.span(x - 0.025, x + 0.025, t + 0.56, t + 0.61, z - 0.30, z + 0.86, IRON)


def _crenels(b: _Boxes, x0: float, x1: float, z0: float, z1: float, y: float) -> None:
    along_x = (x1 - x0) > (z1 - z0)
    a0, a1 = (x0, x1) if along_x else (z0, z1)
    n = max(2, round((a1 - a0) / 0.84))
    for i in range(n):
        c = a0 + (i + 0.5) * (a1 - a0) / n
        for grow, lo, hi, rgb in ((0.0, 0.0, 0.32, STONE_MAIN), (0.03, 0.32, 0.38, STONE_LIGHT)):
            if along_x:
                b.span(c - 0.22 - grow, c + 0.22 + grow, y + lo, y + hi, z0 + 0.05 - grow, z1 - 0.05 + grow, rgb)
            else:
                b.span(x0 + 0.05 - grow, x1 - 0.05 + grow, y + lo, y + hi, c - 0.22 - grow, c + 0.22 + grow, rgb)


def _outer_wall(b: _Boxes) -> None:
    """Level 3: a low outer curtain wall from the causeway to the bastions and back to the Royal Garden."""
    t = OUTER_T / 2
    for side in (-1.0, 1.0):
        # front run: causeway -> bastion
        xa, xb = sorted((side * GATE_GAP_X, side * (BASTION_X - BASTION_HALF)))
        z0, z1 = BASTION_Z - t, BASTION_Z + t
        b.span(xa, xb, GROUND, OUTER_H, z0, z1, CORE)
        b.ashlar("z", z1, 1.0, xa, xb, 0.02, OUTER_H - 0.02, 83)
        b.ashlar("z", z0, -1.0, xa, xb, 0.02, OUTER_H - 0.02, 86)
        end = side * GATE_GAP_X
        b.ashlar("x", end, -side, z0, z1, 0.02, OUTER_H - 0.02, 88)
        b.span(xa - (0.06 if side > 0 else 0.0), xb + (0.06 if side < 0 else 0.0), OUTER_H, OUTER_H + 0.12, z0 - 0.07, z1 + 0.07, STONE_LIGHT)
        _crenels(b, xa, xb, z0, z1, OUTER_H + 0.12)
        # side run: bastion -> garden wall
        x = side * BASTION_X
        z0, z1 = GARDEN_JOIN_Z if side > 0 else terrace.Z1 - 0.02, BASTION_Z - BASTION_HALF      # the terrace fills the rest
        b.span(x - t, x + t, GROUND, OUTER_H, z0, z1, CORE)
        b.ashlar("x", x + t, 1.0, z0, z1, 0.02, OUTER_H - 0.02, 91)
        b.ashlar("x", x - t, -1.0, z0, z1, 0.02, OUTER_H - 0.02, 94)
        b.span(x - t - 0.07, x + t + 0.07, OUTER_H, OUTER_H + 0.12, z0, z1, STONE_LIGHT)
        _crenels(b, x - t, x + t, z0, z1, OUTER_H + 0.12)


def _scaffold_sides(walls: int) -> tuple[float, ...]:
    return (1.0,) if walls >= 1 else (-1.0, 1.0)             # no room beside the terrace once it stands


def _scaffold(b: _Boxes, sides: tuple[float, ...]) -> None:
    """Masons' scaffolding against the side walls."""
    for side in sides:
        xi, xo = side * 5.72, side * 6.36
        for z in (-1.7, -0.1, 1.5):
            for x in (xi, xo):
                b.span(x - 0.05, x + 0.05, GROUND, 4.75, z - 0.05, z + 0.05, PLANK)
            for y in (1.42, 3.12):
                xa, xb = sorted((xi, xo))
                b.span(xa - 0.12, xb + 0.12, y - 0.07, y, z + 0.05, z + 0.12, TIMBER)
            b.span(xo - 0.07, xo + 0.07, 3.02, 3.20, z - 0.07, z + 0.07, ROPE)
        xa, xb = sorted((xi, xo))
        for y in (1.42, 3.12):
            for k in range(3):
                x0 = xa + 0.055 + k * (xb - xa - 0.11) / 3
                b.span(x0 + 0.008, x0 + (xb - xa - 0.11) / 3 - 0.008, y, y + 0.05, -1.95, 1.75, PLANK if k % 2 else ROPE)
        b.span(xo - 0.035, xo + 0.035, 4.15, 4.22, -1.9, 1.7, PLANK)
        b.span(xa + 0.12, xa + 0.50, 3.17, 3.45, -1.1, -0.72, ASHLAR[1])
        b.span(xa + 0.14, xa + 0.48, 3.17, 3.43, 0.35, 0.85, ASHLAR[3])
        b.span(xa + 0.12, xa + 0.52, 1.47, 1.80, 0.5, 0.95, TIMBER)


def _siege_camp(b: _Boxes) -> None:
    """Hide tents, stakes and fires on both sides of the road to the gatehouse."""
    for i, (x, z, rot) in enumerate(CAMP_TENTS):
        for k in range(4):                                   # stepped ridge tent, open toward the castle
            w = 2.1 - 0.5 * k
            b.turned(x, z, rot, 0.0, -0.18 + 0.42 * k + 0.21, 0.0, (w, 0.42, 2.3 - 0.06 * k), HIDE if (i + k) % 2 else HIDE_DARK)
        b.turned(x, z, rot, 0.0, 0.38, -1.15, (0.56, 1.1, 0.06), (30, 24, 22))
        b.turned(x, z, rot, 0.0, 0.86, 1.28, (0.10, 2.3, 0.10), TIMBER)
        b.turned(x, z, rot, 0.0, 2.06, 1.28, (0.30, 0.22, 0.22), BONE)
    for side in (-1.0, 1.0):
        x = side * 2.5
        b.span(x - 0.06, x + 0.06, GROUND, 3.3, 10.94, 11.06, TIMBER)
        xa, xb = sorted((x + side * 0.06, x + side * 0.86))
        b.span(xa, xb, 2.15, 3.15, 10.975, 11.025, RAIDER_RED)
        xc = 0.5 * (xa + xb)
        b.span(xc - 0.16, xc + 0.16, 2.52, 2.82, 10.955, 11.045, BONE)
        for k in range(5):                                   # sharpened stakes facing the walls
            sx = side * (3.4 + 0.62 * k)
            b.out.append(((sx, 0.34, 9.6 + 0.05 * (k % 2)), (0.12, 1.3, 0.12), PLANK, 45.0, False, ""))
    for x, z in CAMP_FIRES:
        for dx, dz, sx, sz in ((0.0, 0.0, 0.84, 0.16), (0.0, 0.0, 0.17, 0.82)):
            b.span(x + dx - sx / 2, x + dx + sx / 2, -0.2, 0.10 + 0.05 * (sx < 0.5), z + dz - sz / 2, z + dz + sz / 2, TIMBER)
        b.span(x - 0.20, x + 0.20, 0.06, 0.62, z - 0.20, z + 0.20, FLAME, glow=True, tag="outer")
        b.span(x - 0.11, x + 0.11, 0.08, 0.84, z - 0.11, z + 0.11, FLAME_CORE, glow=True, tag="core")


def growth_boxes(key: GrowthKey) -> list[BoxSpec]:
    walls, building, banners, beacon, siege = key
    b = _Boxes()
    _banners(b, banners)
    _beacon(b, beacon)
    if walls >= 1:
        _parapets(b)
    if walls >= 2:
        _bastions(b)
    if walls >= 3:
        _outer_wall(b)
    if building:
        _scaffold(b, _scaffold_sides(walls))
    if siege:
        _siege_camp(b)
    return b.out


def growth_colliders(key: GrowthKey, cx: float, cz: float) -> list[tuple[float, float, float, float]]:
    """Solid boxes `(x, z, half_x, half_z)` in world space."""
    walls, building, _banners_, _beacon_, siege = key
    local: list[tuple[float, float, float, float]] = []       # (x0, x1, z0, z1)
    for side in (-1.0, 1.0):
        if walls >= 2:
            x = side * BASTION_X
            local.append((x - BASTION_HALF - 0.1, x + BASTION_HALF + 0.1, BASTION_Z - BASTION_HALF - 0.1, BASTION_Z + BASTION_HALF + 0.1))
        if walls >= 3:
            xa, xb = sorted((side * GATE_GAP_X, side * (BASTION_X - BASTION_HALF)))
            local.append((xa, xb, BASTION_Z - OUTER_T / 2, BASTION_Z + OUTER_T / 2))
            x = side * BASTION_X
            local.append((x - OUTER_T / 2, x + OUTER_T / 2, GARDEN_JOIN_Z, BASTION_Z - BASTION_HALF))
        if building and side in _scaffold_sides(walls):
            xa, xb = sorted((side * 5.5, side * 6.45))
            local.append((xa, xb, -1.8, 1.6))
    if siege:
        local += [(x - 1.0, x + 1.0, z - 1.0, z + 1.0) for x, z, _r in CAMP_TENTS]
        local += [(x - 0.4, x + 0.4, z - 0.4, z + 0.4) for x, z in CAMP_FIRES]
        local += [(min(s * 3.3, s * 6.0), max(s * 3.3, s * 6.0), 9.45, 9.85) for s in (-1.0, 1.0)]
    out = [(cx - 0.5 * (z0 + z1), cz + 0.5 * (x0 + x1), 0.5 * (z1 - z0), 0.5 * (x1 - x0)) for x0, x1, z0, z1 in local]
    return out + [terrace.terrace_collider(cx, cz)] if walls >= 1 else out


class CastleGrowthVisual:
    """The boxes above as live meshes, and the flicker of their fires."""

    def __init__(self, parent: Any, cx: float, cy: float, cz: float) -> None:
        from ursina import Entity

        self._at = (cx, cz)
        self._root = Entity(parent=parent, position=(cx, cy, cz), rotation_y=-90.0)
        self._part: Any = None
        self._key: GrowthKey | None = None
        self._flames: list[tuple[Any, str, float, float]] = []

    def sync(self, key: GrowthKey) -> None:
        if key == self._key:
            return
        from ursina import Entity, application, color
        from ursina.shaders import lit_with_shadows_shader, unlit_shader
        from world.mesh_utils import _bulk_destroy_subtree_entities, batch_static_bucket

        self._key = key
        if self._part is not None:
            self._part.enabled = False
            _bulk_destroy_subtree_entities([self._part], recursive=True)
        self._flames = []
        self._part = Entity(parent=self._root)
        lit = Entity(parent=self._part)
        for pos, scale, rgb, rot_y, glow, tag in growth_boxes(key):
            shader = unlit_shader if glow else lit_with_shadows_shader
            ent = Entity(parent=self._part if glow else lit, model="cube", position=pos, scale=scale, rotation_y=rot_y,
                         color=color.rgb32(*rgb), shader=shader, unlit=glow)
            if glow:
                self._flames.append((ent, tag, pos[1] - 0.5 * scale[1], scale[1]))
        if getattr(application, "base", None) is not None:
            batch_static_bucket(lit, emissive=False, name="castle_growth")

    def set_cull(self, px: float, pz: float, prop_r2: float) -> None:
        near = (self._at[0] - px) ** 2 + (self._at[1] - pz) ** 2 <= prop_r2
        if self._root.enabled != near:
            self._root.enabled = near

    def update(self, time_s: float) -> None:
        if not self._root.enabled:
            return
        for i, (ent, tag, y0, h) in enumerate(self._flames):
            f = 0.94 + 0.10 * math.sin(time_s * (7.2 if tag == "outer" else 9.6) + i * 1.7)
            ent.scale_y = h * f
            ent.y = y0 + 0.5 * h * f
