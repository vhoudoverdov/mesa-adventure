"""Batched 3D Ursina interior for Crownwatch Castle (split-level throne hall, barracks, tavern, market, cellar).

All static masonry, furniture, and dressing is merged into two meshes (lit + emissive) at build time;
only torch flames and the stationary NPC rigs stay as live entities. The scene is created lazily by
`ZoneSpec.scene_factory` when the player enters the castle and destroyed again on exit, so it costs
nothing while exploring the overworld.

Layout and walkable heights come from `world/castle_data.py`; every wall's inner face sits exactly on a
room edge there, and all proud dressing steps outward by >= 0.006u to avoid Z-fighting.
"""
from __future__ import annotations

import math
import random

from ui.world_plate import PlateGroup
from ursina import AmbientLight, DirectionalLight, Entity, Vec4, camera, color, destroy

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world.candle_props import FlameSpec, animate_candle_flames, spawn_candle_flames
from world.castle_data import (
    BAR_TAPS,
    GALLERY_Y,
    LOWER_Y,
    MAIN_Y,
    SEALED_DOOR_POS,
    TERRACE_DOOR,
    UPPER_Y,
    CastleWorldData,
)
from world.castle_royals import build_throne_room
from world.castle_wings import build_wings
from world.door_props import emit_planked_door
from world.mesh_utils import batch_static_bucket, destroy_scene_light

RGB = tuple[int, int, int]

# --- Palettes ---------------------------------------------------------------------------------------------
HALL_STONE: RGB = (118, 118, 124)
HALL_STONE_DARK: RGB = (84, 84, 92)
HALL_FLOOR: RGB = (92, 88, 90)
TRIM: RGB = (150, 146, 140)
CARPET: RGB = (128, 24, 52)
CARPET_GOLD: RGB = (214, 170, 66)
BANNER_RED: RGB = (150, 26, 40)
BANNER_BLUE: RGB = (36, 52, 120)
GOLD: RGB = (226, 184, 72)
IRON: RGB = (40, 42, 48)
OAK: RGB = (98, 64, 38)
OAK_DARK: RGB = (66, 42, 26)
TORCH_GLOW: RGB = (255, 196, 96)
CELLAR_STONE: RGB = (58, 56, 60)
CELLAR_FLOOR: RGB = (46, 44, 46)
MARKET_BRICK: RGB = (128, 84, 64)
MARKET_FLOOR: RGB = (104, 92, 80)
TAVERN_PLANK: RGB = (120, 80, 48)
TAVERN_WALL: RGB = (150, 118, 84)
BARRACKS_STONE: RGB = (104, 108, 118)
BARRACKS_FLOOR: RGB = (96, 98, 102)


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    batch_static_bucket(bucket, emissive=emissive, name="castle_batch")


def _jitter(rgb: RGB, rng: random.Random, amt: int = 8) -> RGB:
    d = rng.randint(-amt, amt)
    return (max(0, min(255, rgb[0] + d)), max(0, min(255, rgb[1] + d)), max(0, min(255, rgb[2] + d)))


def _shade(rgb: RGB, f: float) -> RGB:
    return (max(0, min(255, int(rgb[0] * f))), max(0, min(255, int(rgb[1] * f))), max(0, min(255, int(rgb[2] * f))))


class CastleScene:
    """Crownwatch Castle interior: grand stair & throne gallery, wings, barracks, tavern, market, undercroft."""

    def __init__(self, data: CastleWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self.ui_root = PlateGroup(parent=camera.ui, enabled=False)
        self._rng = random.Random(4417)
        self._flame_specs: list[FlameSpec] = []

        self._amb = AmbientLight(parent=self.root, color=Vec4(0.46, 0.46, 0.50, 1.0))
        self._dir = DirectionalLight(parent=self.root, shadows=False, color=Vec4(0.70, 0.66, 0.60, 1.0))
        self._dir.look_at((0.30, -1.0, 0.25))

        self._lit = Entity(parent=self.root)
        self._glow = Entity(parent=self.root)
        self._build_great_hall()
        self._build_gallery()
        self._build_stairs()
        self._build_barracks()
        self._build_tavern()
        self._build_undercroft()
        self._build_market()
        build_wings(
            self._span, lambda x, y, z, size: self._flame_specs.append((x, y, z, size, self._rng.uniform(0.0, 6.28))),
            self.data.wings, self.data.envoys,
        )
        _batch_bucket(self._lit, emissive=False)
        _batch_bucket(self._glow, emissive=True)

        self._flames = spawn_candle_flames(self.root, self._flame_specs)
        self._npc_visuals: list[TownsfolkVisual] = [
            TownsfolkVisual(npc, self.root, self.ui_root) for npc in self.data.npcs
        ]

    # ------------------------------------------------------------------------------------------------------
    # Primitive emitters
    # ------------------------------------------------------------------------------------------------------
    def _box(
        self,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: RGB,
        *,
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
    ) -> Entity:
        return Entity(
            parent=self._glow if emissive else self._lit,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=color.rgb32(*rgb),
        )

    def _span(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, rgb: RGB, emissive: bool = False) -> None:
        """Axis-aligned box from min/max corners."""
        self._box(((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5), (x1 - x0, y1 - y0, z1 - z0), rgb, emissive=emissive)

    def _wbox(
        self,
        ax: float,
        az: float,
        n: tuple[float, float],
        u: float,
        y: float,
        d: float,
        su: float,
        sy: float,
        sd: float,
        rgb: RGB,
        emissive: bool = False,
    ) -> None:
        """Box mounted on a wall at anchor (ax, az) whose inward normal is `n` (one of the 4 axes).

        `u` slides along the wall, `d` is the box-center depth out from the wall face, `su/sy/sd` are its
        width along the wall, height, and depth out of the wall.
        """
        nx, nz = n
        if nx != 0.0:
            self._box((ax + nx * d, y, az + u), (sd, sy, su), rgb, emissive=emissive)
        else:
            self._box((ax + u, y, az + nz * d), (su, sy, sd), rgb, emissive=emissive)

    # ------------------------------------------------------------------------------------------------------
    # Shared architecture
    # ------------------------------------------------------------------------------------------------------
    def _floor(self, x0: float, x1: float, z0: float, z1: float, fy: float, rgb: RGB, tile: float = 2.0, plank: bool = False) -> None:
        """Flagstone (or plank) floor: dark mortar slab with proud tiles (tile tops exactly at `fy`)."""
        self._span(x0, x1, fy - 0.42, fy - 0.02, z0, z1, _shade(rgb, 0.55))
        if plank:
            w = 0.62
            z = z0
            row = 0
            while z < z1 - 1e-3:
                zz = min(z1, z + w)
                x = x0 - (row % 3) * 1.1
                while x < x1 - 1e-3:
                    seg = self._rng.uniform(2.4, 4.2)
                    xa, xb = max(x0, x), min(x1, x + seg)
                    if xb - xa > 0.2:
                        self._span(xa + 0.025, xb - 0.025, fy - 0.1, fy, z + 0.025, zz - 0.025, _jitter(rgb, self._rng, 10))
                    x += seg
                z += w
                row += 1
            return
        nx = max(1, int(round((x1 - x0) / tile)))
        nz = max(1, int(round((z1 - z0) / tile)))
        tx, tz = (x1 - x0) / nx, (z1 - z0) / nz
        for i in range(nx):
            for j in range(nz):
                ax, az = x0 + i * tx, z0 + j * tz
                self._span(ax + 0.04, ax + tx - 0.04, fy - 0.1, fy, az + 0.04, az + tz - 0.04, _jitter(rgb, self._rng, 9))

    def _wall(
        self,
        axis: str,
        line: float,
        a0: float,
        a1: float,
        y0: float,
        y1: float,
        inward: float,
        rgb: RGB,
        gaps: tuple[tuple[float, float, float], ...] = (),
        thick: float = 1.0,
        bands: bool = True,
    ) -> None:
        """Wall whose inner face lies on `line` (x = line for axis 'x', z = line for axis 'z').

        It runs from a0..a1 along the other axis and is `thick` deep *outside* the room (opposite
        `inward`). `gaps` = ((g0, g1, lintel_height_above_y0), ...) leave walk-through doorways.
        """
        outer = line - inward * thick
        lo_n, hi_n = min(line, outer), max(line, outer)

        def emit(b0: float, b1: float, c0: float, c1: float, col: RGB) -> None:
            if b1 - b0 < 1e-3 or c1 - c0 < 1e-3:
                return
            if axis == "x":
                self._span(lo_n, hi_n, c0, c1, b0, b1, col)
            else:
                self._span(b0, b1, c0, c1, lo_n, hi_n, col)

        cuts = sorted(gaps)
        cursor = a0
        for g0, g1, lintel in cuts:
            emit(cursor, g0, y0, y1, rgb)
            emit(g0, g1, y0 + lintel, y1, rgb)
            cursor = g1
        emit(cursor, a1, y0, y1, rgb)

        if not bands:
            return
        # Proud plinth and coursing bands on the inner face (skip doorway spans)
        n = (inward, 0.0) if axis == "x" else (0.0, inward)
        dark = _shade(rgb, 0.72)
        segs: list[tuple[float, float]] = []
        cursor = a0
        for g0, g1, _l in cuts:
            segs.append((cursor, g0))
            cursor = g1
        segs.append((cursor, a1))
        for s0, s1 in segs:
            if s1 - s0 < 0.05:
                continue
            mid = 0.5 * (s0 + s1)
            ax, az = (line, mid) if axis == "x" else (mid, line)
            self._wbox(ax, az, n, 0.0, y0 + 0.30, 0.06, s1 - s0, 0.60, 0.12, dark)
            yb = y0 + 1.6
            while yb < y1 - 0.8:
                self._wbox(ax, az, n, 0.0, yb, 0.015, s1 - s0, 0.05, 0.03, dark)
                yb += 1.6

    def _ceiling(self, x0: float, x1: float, z0: float, z1: float, y: float, rgb: RGB) -> None:
        self._span(x0, x1, y, y + 0.4, z0, z1, rgb)

    def _torch(self, ax: float, az: float, n: tuple[float, float], u: float, y: float, base_d: float = 0.0) -> None:
        """Iron wall sconce with a burning torch; registers an animated flame."""
        self._wbox(ax, az, n, u, y, base_d + 0.05, 0.22, 0.30, 0.10, IRON)
        self._wbox(ax, az, n, u, y + 0.05, base_d + 0.22, 0.07, 0.07, 0.26, IRON)
        self._wbox(ax, az, n, u, y + 0.20, base_d + 0.36, 0.11, 0.42, 0.11, OAK_DARK)
        self._wbox(ax, az, n, u, y + 0.46, base_d + 0.36, 0.16, 0.12, 0.16, TORCH_GLOW, emissive=True)
        nx, nz = n
        d = base_d + 0.36
        fx, fz = (ax + nx * d, az + u) if nx != 0.0 else (ax + u, az + nz * d)
        self._flame_specs.append((fx, y + 0.53, fz, 4.2, self._rng.uniform(0.0, 6.28)))

    def _banner(self, ax: float, az: float, n: tuple[float, float], u: float, top_y: float, cloth: RGB, h: float = 3.4) -> None:
        """Hanging heraldic banner: rod, cloth, gold crown crest and trim, tasselled hem."""
        self._wbox(ax, az, n, u, top_y + 0.06, 0.10, 1.70, 0.08, 0.08, IRON)
        self._wbox(ax, az, n, u, top_y - h * 0.5, 0.06, 1.40, h, 0.04, cloth)
        self._wbox(ax, az, n, u, top_y - 0.12, 0.09, 1.40, 0.10, 0.02, CARPET_GOLD)
        # Crown crest
        cy = top_y - h * 0.42
        self._wbox(ax, az, n, u, cy, 0.095, 0.70, 0.26, 0.02, GOLD)
        for k in (-0.28, 0.0, 0.28):
            self._wbox(ax, az, n, u + k, cy + 0.22, 0.095, 0.12, 0.20, 0.02, GOLD)
        self._wbox(ax, az, n, u, cy - 0.40, 0.095, 0.16, 0.42, 0.02, GOLD)
        # Swallow-tail hem
        for k in (-0.45, 0.45):
            self._wbox(ax, az, n, u + k, top_y - h - 0.22, 0.06, 0.46, 0.44, 0.04, cloth)
            self._wbox(ax, az, n, u + k, top_y - h - 0.50, 0.09, 0.08, 0.14, 0.02, CARPET_GOLD)

    def _pilaster(self, ax: float, az: float, n: tuple[float, float], u: float, y0: float, y1: float, rgb: RGB) -> None:
        self._wbox(ax, az, n, u, 0.5 * (y0 + y1), 0.05, 0.9, y1 - y0, 0.5, rgb)
        self._wbox(ax, az, n, u, y0 + 0.36, 0.10, 1.10, 0.70, 0.60, _shade(rgb, 0.8))
        self._wbox(ax, az, n, u, y1 - 0.24, 0.10, 1.10, 0.50, 0.60, _shade(rgb, 0.8))

    def _arched_window(self, ax: float, az: float, n: tuple[float, float], u: float, y: float, w: float = 1.3, h: float = 2.6) -> None:
        """Deep dark lancet recess with a stepped stone arch head (reads as a window/alcove)."""
        self._wbox(ax, az, n, u, y, 0.045, w, h, 0.02, (20, 20, 28))
        self._wbox(ax, az, n, u, y + h * 0.5 + 0.12, 0.05, w * 0.7, 0.24, 0.02, (20, 20, 28))
        for side in (-1.0, 1.0):
            self._wbox(ax, az, n, u + side * (w * 0.5 + 0.12), y, 0.06, 0.24, h, 0.10, TRIM)
        self._wbox(ax, az, n, u, y + h * 0.5 + 0.30, 0.06, w + 0.48, 0.24, 0.10, TRIM)
        self._wbox(ax, az, n, u, y - h * 0.5 - 0.10, 0.07, w + 0.6, 0.20, 0.14, TRIM)

    def _stair_steps(self, x0: float, x1: float, z0: float, z1: float, axis: str, a0: float, a1: float, y0: float, y1: float, rgb: RGB) -> None:
        """Visual stepped flight matching the walkable ramp from (a0, y0) to (a1, y1)."""
        n = max(2, int(round(abs(y1 - y0) / 0.25)))
        base = min(y0, y1) - 0.4
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            aa, ab = a0 + (a1 - a0) * t0, a0 + (a1 - a0) * t1
            top = y0 + (y1 - y0) * (t0 + t1) * 0.5 + (y1 - y0) / n * 0.5
            lo, hi = min(aa, ab), max(aa, ab)
            col = _jitter(rgb, self._rng, 6)
            if axis == "z":
                self._span(x0 + 0.02, x1 - 0.02, base, top, lo, hi, col)
            else:
                self._span(lo, hi, base, top, z0 + 0.02, z1 - 0.02, col)

    # ------------------------------------------------------------------------------------------------------
    # Ground floor: entry hall + wings
    # ------------------------------------------------------------------------------------------------------
    def _build_great_hall(self) -> None:
        """Build the great hall and its wings: floors, carpet, stairs and walls."""
        y0, top = MAIN_Y - 0.3, GALLERY_Y + 14.0
        # Floors (hall + wings, non-overlapping patches)
        self._floor(-22.0, 22.0, -20.0, -6.0, MAIN_Y, HALL_FLOOR)
        self._floor(-22.0, -10.0, -6.0, 8.0, MAIN_Y, HALL_FLOOR)
        self._floor(10.0, 22.0, -6.0, 8.0, MAIN_Y, HALL_FLOOR)

        # Red carpet runner from the doors to the grand stair, and the broad carpet before it
        self._span(-1.6, 1.6, MAIN_Y, MAIN_Y + 0.03, -19.7, -14.0, CARPET)
        self._span(-8.0, 8.0, MAIN_Y, MAIN_Y + 0.03, -14.0, -7.4, CARPET)
        for x0, x1, z0, z1 in ((-1.6, -1.45, -19.7, -14.0), (1.45, 1.6, -19.7, -14.0)):
            self._span(x0, x1, MAIN_Y + 0.03, MAIN_Y + 0.04, z0, z1, CARPET_GOLD)
        for x0, x1, z0, z1 in (
            (-8.0, 8.0, -14.0, -13.85), (-8.0, 8.0, -7.55, -7.4),
            (-8.0, -7.85, -13.85, -7.55), (7.85, 8.0, -13.85, -7.55),
        ):
            self._span(x0, x1, MAIN_Y + 0.03, MAIN_Y + 0.04, z0, z1, CARPET_GOLD)

        # Outer walls
        door_gap = 4.6
        self._wall("z", -20.0, -23.0, 23.0, y0, top, +1.0, HALL_STONE)
        self._wall("x", -22.0, -20.0, 9.0, y0, top, +1.0, HALL_STONE, gaps=((-2.0, 3.0, door_gap),))
        self._wall("x", 22.0, -20.0, 9.0, y0, top, -1.0, HALL_STONE, gaps=((-2.0, 3.0, door_gap),))
        self._wall("z", 8.0, -22.0, -10.0, y0, top, -1.0, HALL_STONE, gaps=((-20.0, -15.0, door_gap),))
        self._wall("z", 8.0, 10.0, 22.0, y0, top, -1.0, HALL_STONE, gaps=((15.0, 20.0, door_gap),))
        # Gallery side walls double as the wings' inner walls
        self._wall("x", -10.0, -6.0, 8.0, y0, top, -1.0, HALL_STONE, thick=2.0)
        self._wall("x", 10.0, -6.0, 8.0, y0, top, +1.0, HALL_STONE, thick=2.0)
        self._wall("x", -10.0, 8.0, 17.0, y0, top, -1.0, HALL_STONE, thick=2.0, bands=False)
        self._wall("x", 10.0, 8.0, 17.0, y0, top, +1.0, HALL_STONE, thick=2.0, bands=False)
        # Ceiling over hall & wings, plus the gallery strip; it must not reach over the upper rooms (z >= 16).
        self._ceiling(-23.0, 23.0, -21.0, 9.0, top, (52, 50, 56))
        self._ceiling(-10.0, 10.0, 9.0, 17.0, top, (52, 50, 56))

        # Exit double doors (South wall) with flanking torches
        self._span(-1.45, 1.45, 0.0, 3.6, -20.0, -19.8, TRIM)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb),
            axis="z", u_c=0.0, y_c=1.62, n_ref=-19.8, out_s=1.0,
            door_w=2.20, door_h=3.18, wood_rgb=OAK, batten_rgb=OAK_DARK,
            iron_rgb=IRON, hardware_rgb=GOLD, double_door=True, seed_tag=71,
        )
        self._torch(0.0, -20.0, (0.0, 1.0), -2.2, 2.4)
        self._torch(0.0, -20.0, (0.0, 1.0), 2.2, 2.4)

        # South wall: pilasters, banners & arched windows along both halves
        for u in (-19.0, -13.0, -7.0, 7.0, 13.0, 19.0):
            self._pilaster(u, -20.0, (0.0, 1.0), 0.0, MAIN_Y, top - 1.0, TRIM)
        for u in (-16.0, -10.0, 10.0, 16.0):
            self._arched_window(u, -20.0, (0.0, 1.0), 0.0, 6.6)
            self._banner(u, -20.0, (0.0, 1.0), 0.0, 4.4, BANNER_RED, h=2.6)
        for u in (-4.6, 4.6):
            self._banner(u, -20.0, (0.0, 1.0), 0.0, 7.2, BANNER_BLUE, h=4.2)

        # Side walls of the wings: torches & arches, archways to the down stairs
        for side, line in ((-1.0, -22.0), (1.0, 22.0)):
            n = (-side, 0.0)
            for z in (-17.0, -11.0, -6.0, 6.0):
                self._pilaster(line, 0.0, n, z, MAIN_Y, top - 1.0, TRIM)
                self._torch(line, 0.0, n, z, 2.6, base_d=0.30)
            for z in (-14.0, -8.5):
                self._arched_window(line, 0.0, n, z, 6.6)
            # Archway trim around the stair passage
            for z in (-2.35, 3.35):
                self._wbox(line, 0.0, n, z, 2.3, 0.10, 0.74, 4.6, 0.36, TRIM)
            self._wbox(line, 0.0, n, 0.5, 4.85, 0.10, 6.0, 0.50, 0.36, TRIM)
            self._wbox(line, 0.0, n, 0.5, 5.35, 0.08, 1.2, 0.5, 0.06, CARPET_GOLD)
            # Inner (gallery-side) walls of the wings: banners and torches
            in_line = -10.0 if side < 0 else 10.0
            n_in = (side, 0.0)
            for z in (-3.0, 5.0):
                self._torch(in_line, 0.0, n_in, z, 2.6)
            self._banner(in_line, 0.0, n_in, 1.0, 6.4, BANNER_RED, h=3.4)
            # Wing North walls: archway into the up-stairs
            x_gap = -17.5 if side < 0 else 17.5
            for dx in (-2.85, 2.85):
                self._wbox(x_gap, 8.0, (0.0, -1.0), dx, 2.3, 0.10, 0.74, 4.6, 0.36, TRIM)
            self._wbox(x_gap, 8.0, (0.0, -1.0), 0.0, 4.85, 0.10, 6.4, 0.50, 0.36, TRIM)
            self._torch(x_gap, 8.0, (0.0, -1.0), -4.0 * side * -1.0, 2.6)
            # Weapon stands in the wings (purely decorative, against the walls)
            for z in (-15.5, -12.5):
                wx = line - side * 0.55
                self._span(wx - 0.25, wx + 0.25, 0.0, 0.2, z - 0.6, z + 0.6, OAK_DARK)
                for k in (-0.4, 0.0, 0.4):
                    self._span(wx - 0.03, wx + 0.03, 0.2, 2.2, z + k - 0.03, z + k + 0.03, OAK)
                    self._span(wx - 0.05, wx + 0.05, 2.2, 2.55, z + k - 0.05, z + k + 0.05, (180, 184, 192))

        # Great pillars along the carpet (match OBSTACLES)
        for px in (-8.5, 8.5):
            for pz in (-16.5, -10.5):
                self._span(px - 0.6, px + 0.6, MAIN_Y, MAIN_Y + 0.5, pz - 0.6, pz + 0.6, HALL_STONE_DARK)
                self._span(px - 0.48, px + 0.48, MAIN_Y + 0.5, top - 0.6, pz - 0.48, pz + 0.48, TRIM)
                self._span(px - 0.6, px + 0.6, top - 0.6, top, pz - 0.6, pz + 0.6, HALL_STONE_DARK)
                for k in (-1.0, 1.0):
                    self._torch(px + k * 0.48, pz, (k, 0.0), 0.0, 2.6)

        # Arcaded facade under the terraces flanking the grand stair (front face just proud of z = -6)
        for side in (-1.0, 1.0):
            x0, x1 = (-8.0, -4.0) if side < 0 else (4.0, 8.0)
            self._span(x0, x1, MAIN_Y - 0.3, GALLERY_Y - 0.42, -6.05, 0.0, HALL_STONE)
            mid = 0.5 * (x0 + x1)
            self._arched_window(mid, -6.05, (0.0, -1.0), 0.0, 0.95, w=1.6, h=1.5)
            # Balustrades (front & stair-well edges) on the terrace
            self._balustrade(x0, x1, -6.0, -5.75, GALLERY_Y)
            bx0, bx1 = (-4.25, -4.0) if side < 0 else (4.0, 4.25)
            self._balustrade(bx0, bx1, -5.75, 0.0, GALLERY_Y)
            # Newel posts with lamps at the foot of the stair
            nx = -4.15 if side < 0 else 4.15
            self._span(nx - 0.2, nx + 0.2, MAIN_Y, GALLERY_Y + 1.2, -6.4, -6.0, TRIM)
            self._span(nx - 0.12, nx + 0.12, GALLERY_Y + 1.2, GALLERY_Y + 1.5, -6.32, -6.08, TORCH_GLOW, emissive=True)

    def _balustrade(self, x0: float, x1: float, z0: float, z1: float, fy: float) -> None:
        """Stone balustrade: plinth, turned balusters, and top rail."""
        self._span(x0, x1, fy, fy + 0.18, z0, z1, TRIM)
        self._span(x0 - 0.02, x1 + 0.02, fy + 0.95, fy + 1.12, z0 - 0.03, z1 + 0.03, TRIM)
        along_x = (x1 - x0) >= (z1 - z0)
        length = (x1 - x0) if along_x else (z1 - z0)
        count = max(2, int(length / 0.42))
        cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        for i in range(count + 1):
            t = i / count
            if along_x:
                px = x0 + 0.1 + (x1 - x0 - 0.2) * t
                self._span(px - 0.07, px + 0.07, fy + 0.18, fy + 0.95, cz - 0.07, cz + 0.07, _shade(TRIM, 0.9))
            else:
                pz = z0 + 0.1 + (z1 - z0 - 0.2) * t
                self._span(cx - 0.07, cx + 0.07, fy + 0.18, fy + 0.95, pz - 0.07, pz + 0.07, _shade(TRIM, 0.9))

    # ------------------------------------------------------------------------------------------------------
    # Throne gallery (raised, overlooking the hall)
    # ------------------------------------------------------------------------------------------------------
    def _build_gallery(self) -> None:
        fy, top = GALLERY_Y, GALLERY_Y + 14.0
        self._floor(-8.0, 8.0, 0.0, 16.0, fy, HALL_FLOOR)
        self._floor(-8.0, -4.0, -6.0, 0.0, fy, HALL_FLOOR)
        self._floor(4.0, 8.0, -6.0, 0.0, fy, HALL_FLOOR)
        # Gallery side walls are the 2u-thick wing walls (inside faces at x = +-8); dress them here.
        for side, line in ((-1.0, -8.0), (1.0, 8.0)):
            n = (-side, 0.0)
            self._wbox(line, 0.0, n, 5.0, fy + 0.30, 0.06, 22.0, 0.60, 0.12, HALL_STONE_DARK)
            for z in (-4.0, 2.0, 8.0, 14.0):
                self._pilaster(line, 0.0, n, z, fy, top - 1.0, TRIM)
                self._torch(line, 0.0, n, z, fy + 2.6, base_d=0.30)
            for z in (5.0, 11.0):
                self._banner(line, 0.0, n, z, fy + 5.0, BANNER_RED, h=3.6)
            self._arched_window(line, 0.0, n, -1.0, fy + 3.4, w=1.2, h=2.0)
        self._wall("z", 16.0, -10.0, 10.0, fy - 2.3, top, -1.0, HALL_STONE)

        # Grand sealed North doors behind the throne, flanked by heraldry
        self._span(-1.9, 1.9, fy, fy + 5.0, 15.78, 16.0, TRIM)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb),
            axis="z", u_c=0.0, y_c=fy + 2.25, n_ref=15.78, out_s=-1.0,
            door_w=3.0, door_h=4.4, wood_rgb=(90, 56, 34), batten_rgb=OAK_DARK,
            iron_rgb=IRON, hardware_rgb=GOLD, double_door=True, seed_tag=72,
        )
        for u in (-5.0, 5.0):
            self._banner(0.0, 16.0, (0.0, -1.0), u, fy + 6.2, BANNER_BLUE, h=4.2)
            self._torch(0.0, 16.0, (0.0, -1.0), u * 0.56, fy + 2.8)

        # Carpet up the stair head to the throne
        self._span(-1.6, 1.6, fy, fy + 0.03, 0.0, 12.8, CARPET)
        for x0, x1 in ((-1.6, -1.45), (1.45, 1.6)):
            self._span(x0, x1, fy + 0.03, fy + 0.04, 0.0, 12.8, CARPET_GOLD)

        # Throne dais: King & Queen on their thrones, two guards, flanking braziers (match OBSTACLES)
        build_throne_room(
            lambda *a, emissive=False: self._span(*a, emissive=emissive),
            fy,
            lambda x, y, z, size: self._flame_specs.append((x, y, z, size, self._rng.uniform(0, 6.28))),
        )

        # Candelabra pair out by the pilasters
        for x in (-6.8, 6.8):
            self._span(x - 0.3, x + 0.3, fy, fy + 0.12, 11.7, 12.3, IRON)
            self._span(x - 0.05, x + 0.05, fy + 0.12, fy + 1.9, 11.95, 12.05, IRON)
            self._span(x - 0.45, x + 0.45, fy + 1.9, fy + 1.98, 11.96, 12.04, IRON)
            for dx in (-0.4, 0.0, 0.4):
                self._span(x + dx - 0.04, x + dx + 0.04, fy + 1.98, fy + 2.22, 11.96, 12.04, (236, 226, 200))
                self._flame_specs.append((x + dx, fy + 2.22, 12.0, 1.6, self._rng.uniform(0, 6.28)))

    # ------------------------------------------------------------------------------------------------------
    # Stair flights and their corridors
    # ------------------------------------------------------------------------------------------------------
    def _build_stairs(self) -> None:
        # Grand stair: hall -> gallery
        self._stair_steps(-4.0, 4.0, -6.0, 0.0, "z", -6.0, 0.0, MAIN_Y, GALLERY_Y, TRIM)
        self._span(-1.6, 1.6, MAIN_Y + 0.03, MAIN_Y + 0.04, -7.4, -6.0, CARPET)

        # West & East up-stairs (z 8 -> 16, y 0 -> 4) inside walled corridors
        for x0, x1 in ((-20.0, -15.0), (15.0, 20.0)):
            self._stair_steps(x0, x1, 8.0, 16.0, "z", 8.0, 16.0, MAIN_Y, UPPER_Y, HALL_STONE)
            self._wall("x", x0, 9.0, 15.0, MAIN_Y - 0.3, UPPER_Y + 14.0, +1.0, HALL_STONE)
            self._wall("x", x1, 9.0, 15.0, MAIN_Y - 0.3, UPPER_Y + 14.0, -1.0, HALL_STONE)
            self._ceiling(x0 - 1.0, x1 + 1.0, 8.0, 16.0, UPPER_Y + 14.0, (52, 50, 56))
            self._torch(x0, 12.0, (1.0, 0.0), 0.0, 4.6)
            self._torch(x1, 12.0, (-1.0, 0.0), 0.0, 4.6)

        # West & East down-stairs (x +-22 -> +-30, y 0 -> -4)
        for sgn in (-1.0, 1.0):
            a0, a1 = 22.0 * sgn, 30.0 * sgn
            lo, hi = min(a0, a1), max(a0, a1)
            stone = CELLAR_STONE if sgn < 0 else MARKET_BRICK
            self._stair_steps(lo, hi, -2.0, 3.0, "x", a0, a1, MAIN_Y, LOWER_Y, _shade(stone, 1.2))
            # Side walls/ceiling run only between the hall wall's outer face (|x| = 23) and the lower
            # room's end-wall slab (|x| = 29): overlapping either slab co-planed jambs and ceiling faces.
            wlo, whi = (-28.97, -23.03) if sgn < 0 else (23.03, 28.97)
            self._wall("z", -2.0, wlo, whi, LOWER_Y - 0.3, MAIN_Y + 10.0, +1.0, stone)
            self._wall("z", 3.0, wlo, whi, LOWER_Y - 0.3, MAIN_Y + 10.0, -1.0, stone)
            self._ceiling(wlo, whi, -3.0, 4.0, MAIN_Y + 10.0, _shade(stone, 0.6))
            self._torch(26.0 * sgn, -2.0, (0.0, 1.0), 0.0, -0.4)

    # ------------------------------------------------------------------------------------------------------
    # West up: Barracks & Training Yard
    # ------------------------------------------------------------------------------------------------------
    def _build_barracks(self) -> None:
        """Build the upper barracks: bunks, footlockers, beams and weapon rack."""
        fy, top = UPPER_Y, UPPER_Y + 14.0
        x0, x1, z0, z1 = -36.0, -10.0, 16.0, 34.0
        self._floor(x0, x1, z0, 25.0, fy, BARRACKS_FLOOR)
        self._floor(x0, x1, 25.0, z1, fy, OAK, plank=True)  # timber floor under the bunks
        self._wall("z", z0, x0 - 1.0, x1 + 1.0, fy - 4.3, top, +1.0, BARRACKS_STONE, gaps=((-20.0, -15.0, 4.6 + 4.0),))
        self._wall("z", z1, x0 - 1.0, x1 + 1.0, fy - 0.3, top, -1.0, BARRACKS_STONE)
        self._wall("x", x0, z0, z1, fy - 0.3, top, +1.0, BARRACKS_STONE)
        self._wall("x", x1, z0, z1, fy - 0.3, top, -1.0, BARRACKS_STONE)
        self._ceiling(x0 - 1.0, x1 + 1.0, z0 - 1.0, z1 + 1.0, top, (48, 50, 56))

        # Timber roof beams (purely overhead dressing)
        for bx in range(-34, -10, 4):
            self._span(bx - 0.2, bx + 0.2, top - 0.6, top, z0, z1, OAK_DARK)

        # Bunk beds along the North half (match OBSTACLES: 4 rows of 2-high bunks)
        for cx in (-34.0, -30.0, -26.0, -22.0):
            for cz in (28.0, 31.6):
                for level in (0.0, 1.4):
                    by = fy + 0.45 + level
                    self._span(cx - 0.95, cx + 0.95, by - 0.12, by, cz - 1.6, cz + 1.6, OAK_DARK)
                    self._span(cx - 0.85, cx + 0.85, by, by + 0.2, cz - 1.5, cz + 1.5, (206, 198, 176))
                    self._span(cx - 0.87, cx + 0.87, by + 0.2, by + 0.28, cz - 0.6, cz + 1.52, BANNER_BLUE)
                    self._span(cx - 0.6, cx + 0.6, by + 0.2, by + 0.36, cz - 1.45, cz - 0.9, (236, 232, 220))
                for px in (-1.0, 0.92):
                    for pz in (-1.65, 1.55):
                        self._span(cx + px, cx + px + 0.1, fy, fy + 2.4, cz + pz, cz + pz + 0.1, OAK)
            # Footlocker at the foot of each bunk row
            self._span(cx - 0.6, cx + 0.6, fy, fy + 0.6, 25.3, 25.9, OAK)
            self._span(cx - 0.62, cx + 0.62, fy + 0.6, fy + 0.66, 25.28, 25.92, IRON)

        # Weapon rack of spears & shields on the West wall (match OBSTACLES)
        self._span(-35.6, -35.0, fy, fy + 0.25, 17.0, 23.0, OAK_DARK)
        self._span(-35.95, -35.85, fy + 1.9, fy + 2.05, 17.0, 23.0, OAK)
        for i in range(8):
            z = 17.4 + i * 0.75
            self._span(-35.4, -35.3, fy + 0.25, fy + 3.0, z - 0.04, z + 0.04, OAK)
            self._span(-35.42, -35.28, fy + 3.0, fy + 3.35, z - 0.07, z + 0.07, (190, 194, 202))
        for z in (18.4, 21.4):
            self._wbox(-36.0, z, (1.0, 0.0), 0.0, fy + 4.0, 0.06, 1.1, 1.3, 0.10, BANNER_RED)
            self._wbox(-36.0, z, (1.0, 0.0), 0.0, fy + 4.0, 0.125, 0.3, 0.3, 0.03, GOLD)

        # Training yard: straw practice dummies (match OBSTACLES) & sand-ring
        self._span(-30.0, -18.0, fy, fy + 0.02, 18.4, 23.6, (170, 150, 110))
        for dx in (-28.0, -24.0, -20.0):
            self._span(dx - 0.3, dx + 0.3, fy, fy + 0.12, 19.7, 20.3, OAK_DARK)
            self._span(dx - 0.07, dx + 0.07, fy + 0.12, fy + 1.9, 19.93, 20.07, OAK)
            self._span(dx - 0.32, dx + 0.32, fy + 0.9, fy + 1.7, 19.8, 20.2, (210, 184, 112))
            self._span(dx - 0.8, dx + 0.8, fy + 1.5, fy + 1.62, 19.94, 20.06, OAK)
            self._span(dx - 0.2, dx + 0.2, fy + 1.9, fy + 2.3, 19.84, 20.16, (224, 198, 128))
            self._span(dx - 0.34, dx + 0.34, fy + 1.0, fy + 1.08, 19.79, 20.21, (120, 92, 60))

        # Archery butts on the East wall
        for z in (19.0, 23.0):
            self._wbox(-10.0, z, (-1.0, 0.0), 0.0, fy + 1.6, 0.25, 1.6, 1.6, 0.5, (196, 172, 110))
            for r, col in ((1.2, (236, 232, 220)), (0.8, BANNER_RED), (0.4, (236, 232, 220)), (0.16, GOLD)):
                self._wbox(-10.0, z, (-1.0, 0.0), 0.0, fy + 1.6, 0.51 + 0.01 * (1.2 - r) * 10, r, r, 0.01, col)

        # Captain's desk with map & candle (match OBSTACLES), roster board behind
        self._span(-14.6, -11.4, fy + 0.85, fy + 1.0, 30.6, 32.0, OAK)
        for px in (-14.5, -11.6):
            for pz in (30.7, 31.8):
                self._span(px, px + 0.1, fy, fy + 0.85, pz, pz + 0.1, OAK_DARK)
        self._span(-13.8, -12.2, fy + 1.0, fy + 1.01, 30.9, 31.7, (222, 204, 160))
        self._span(-12.0, -11.9, fy + 1.0, fy + 1.2, 31.3, 31.4, (236, 226, 200))
        self._flame_specs.append((-11.95, fy + 1.2, 31.35, 1.4, 0.4))
        self._wbox(-13.0, 34.0, (0.0, -1.0), 0.0, fy + 2.6, 0.05, 2.4, 1.6, 0.08, OAK_DARK)
        for i in range(6):
            self._wbox(-13.0, 34.0, (0.0, -1.0), -0.9 + 0.36 * i, fy + 2.6 + (0.3 if i % 2 else -0.2), 0.1, 0.28, 0.36, 0.02, (226, 218, 196))

        # Torches & banners
        for x in (-32.0, -24.0, -16.0):
            self._torch(x, z0, (0.0, 1.0), 0.0, fy + 2.6)
            self._torch(x, z1, (0.0, -1.0), 0.0, fy + 2.8)
        self._torch(-10.0, 0.0, (-1.0, 0.0), 27.0, fy + 2.6)
        self._torch(-36.0, 0.0, (1.0, 0.0), 28.0, fy + 2.6)
        self._banner(-28.0, z1, (0.0, -1.0), 0.0, fy + 7.0, BANNER_BLUE, h=3.6)
        self._banner(-20.0, z1, (0.0, -1.0), 0.0, fy + 7.0, BANNER_RED, h=3.6)

    # ------------------------------------------------------------------------------------------------------
    # East up: The Crown & Tankard (drinks only)
    # ------------------------------------------------------------------------------------------------------
    def _build_tavern(self) -> None:
        """Build the castle tavern: walls, bar, kegs, tables and stools."""
        fy, top = UPPER_Y, UPPER_Y + 14.0
        x0, x1, z0, z1 = 10.0, 30.0, 16.0, 30.0
        self._floor(x0, x1, z0, z1, fy, TAVERN_PLANK, plank=True)
        self._wall("z", z0, x0 - 1.0, x1 + 1.0, fy - 4.3, top, +1.0, TAVERN_WALL, gaps=((15.0, 20.0, 4.6 + 4.0),))
        self._wall("z", z1, x0 - 1.0, x1 + 1.0, fy - 0.3, top, -1.0, TAVERN_WALL)
        self._wall("x", x0, z0, z1, fy - 0.3, top, +1.0, TAVERN_WALL)
        self._wall("x", x1, z0, z1, fy - 0.3, top, -1.0, TAVERN_WALL)
        self._ceiling(x0 - 1.0, x1 + 1.0, z0 - 1.0, z1 + 1.0, top, (58, 40, 28))
        # Wainscot panelling around the room
        for line, axis, inward, a0, a1 in (
            (z0, "z", 1.0, x0, 15.0), (z0, "z", 1.0, 20.0, x1), (z1, "z", -1.0, x0, x1),
            (x0, "x", 1.0, z0, z1), (x1, "x", -1.0, z0, z1),
        ):
            mid = 0.5 * (a0 + a1)
            ax, az = (line, mid) if axis == "x" else (mid, line)
            n = (inward, 0.0) if axis == "x" else (0.0, inward)
            self._wbox(ax, az, n, 0.0, fy + 0.8, 0.14, a1 - a0, 1.6, 0.04, OAK)
            self._wbox(ax, az, n, 0.0, fy + 1.62, 0.17, a1 - a0, 0.08, 0.08, OAK_DARK)
        for bx in range(12, 30, 3):
            self._span(bx - 0.18, bx + 0.18, top - 0.7, top, z0, z1, OAK_DARK)

        # Bar counter (match OBSTACLES), back shelves with bottles, and the three drink taps
        self._span(11.0, 27.0, fy, fy + 1.05, 28.0, 29.0, OAK_DARK)
        self._span(10.9, 27.1, fy + 1.05, fy + 1.17, 27.85, 29.1, OAK)
        self._span(11.0, 27.0, fy + 0.1, fy + 0.2, 27.7, 27.85, IRON)
        for shelf_y in (fy + 1.6, fy + 2.4, fy + 3.2):
            self._wbox(19.0, z1, (0.0, -1.0), 0.0, shelf_y, 0.2, 14.0, 0.08, 0.36, OAK)
            for i in range(26):
                if self._rng.random() < 0.25:
                    continue
                bx = 12.4 + i * 0.52
                col = self._rng.choice(((54, 110, 64), (120, 40, 36), (160, 120, 60), (60, 70, 120)))
                h = self._rng.uniform(0.28, 0.42)
                self._span(bx - 0.08, bx + 0.08, shelf_y + 0.04, shelf_y + 0.04 + h, z1 - 0.3, z1 - 0.14, col)
        for drink_id, tx, tz in BAR_TAPS:
            brass = {"pale_ale": (232, 196, 96), "honey_mead": (226, 160, 62), "black_stout": (70, 52, 40)}[drink_id]
            self._span(tx - 0.07, tx + 0.07, fy + 1.17, fy + 1.75, 28.3, 28.44, (214, 176, 84))
            self._span(tx - 0.06, tx + 0.06, fy + 1.55, fy + 1.65, 28.0, 28.3, (214, 176, 84))
            self._span(tx - 0.1, tx + 0.1, fy + 1.75, fy + 2.15, 28.28, 28.46, brass)
            self._span(tx - 0.3, tx + 0.3, fy + 2.2, fy + 2.5, 28.34, 28.4, OAK)
            self._span(tx - 0.12, tx + 0.12, fy + 1.17, fy + 1.37, 27.96, 28.2, (230, 230, 226))
        # Kegs (match OBSTACLES)
        for kz in (26.8, 28.6):
            for ky in (fy, fy + 1.05):
                self._span(27.9, 29.5, ky + 0.02, ky + 1.0, kz - 0.5, kz + 0.5, (112, 72, 42))
                for band in (0.18, 0.78):
                    self._span(27.88, 29.52, ky + band, ky + band + 0.06, kz - 0.52, kz + 0.52, IRON)
                self._wbox(29.5 - 1.6, kz, (-1.0, 0.0), 0.0, ky + 0.5, 0.01, 0.4, 0.4, 0.02, (150, 104, 64))

        # Round-ish tables with stools (match OBSTACLES)
        for tx, tz in ((13.6, 20.8), (19.0, 22.0), (24.4, 20.8)):
            self._span(tx - 0.8, tx + 0.8, fy + 0.85, fy + 0.97, tz - 0.8, tz + 0.8, OAK)
            self._span(tx - 0.12, tx + 0.12, fy, fy + 0.85, tz - 0.12, tz + 0.12, OAK_DARK)
            self._span(tx - 0.45, tx + 0.45, fy, fy + 0.06, tz - 0.45, tz + 0.45, OAK_DARK)
            for ang in (20.0, 140.0, 260.0):
                sx = tx + 1.35 * math.cos(math.radians(ang))
                sz = tz + 1.35 * math.sin(math.radians(ang))
                self._span(sx - 0.25, sx + 0.25, fy + 0.5, fy + 0.6, sz - 0.25, sz + 0.25, OAK)
                self._span(sx - 0.06, sx + 0.06, fy, fy + 0.5, sz - 0.06, sz + 0.06, OAK_DARK)
            self._span(tx - 0.1, tx + 0.1, fy + 0.97, fy + 1.25, tz - 0.3, tz - 0.1, (200, 196, 186))
            self._span(tx + 0.2, tx + 0.36, fy + 0.97, fy + 1.15, tz + 0.1, tz + 0.26, (236, 226, 200))
            self._flame_specs.append((tx + 0.28, fy + 1.15, tz + 0.18, 1.3, self._rng.uniform(0, 6.28)))

        # Hearth on the West wall
        self._wbox(x0, 23.0, (1.0, 0.0), 0.0, fy + 1.6, 0.4, 3.6, 3.2, 0.8, (110, 100, 96))
        self._wbox(x0, 23.0, (1.0, 0.0), 0.0, fy + 1.0, 0.81, 2.2, 1.6, 0.02, (28, 20, 18))
        self._wbox(x0, 23.0, (1.0, 0.0), 0.0, fy + 0.45, 0.65, 1.6, 0.3, 0.3, (255, 120, 40), emissive=True)
        self._wbox(x0, 23.0, (1.0, 0.0), 0.0, fy + 3.3, 0.5, 4.0, 0.25, 1.0, OAK_DARK)
        for k in (-0.5, 0.0, 0.5):
            self._flame_specs.append((x0 + 0.62, fy + 0.6, 23.0 + k, 7.0, self._rng.uniform(0, 6.28)))

        if self.data.terrace:
            self._build_terrace_door(x1, TERRACE_DOOR[1], fy)

        # Hanging sign over the stair head, lanterns
        self._span(17.0, 18.0, fy + 3.6, fy + 3.7, 16.3, 16.36, IRON)
        self._wbox(17.5, z0, (0.0, 1.0), 0.0, fy + 3.0, 0.45, 2.2, 0.9, 0.06, OAK)
        self._wbox(17.5, z0, (0.0, 1.0), 0.0, fy + 3.0, 0.49, 0.6, 0.5, 0.02, GOLD)
        for x in (13.0, 25.0):
            self._torch(x, z0, (0.0, 1.0), 0.0, fy + 2.4)
        self._torch(x1, 20.0, (-1.0, 0.0), 0.0, fy + 2.4)

    def _build_terrace_door(self, x: float, z: float, fy: float) -> None:
        """Glazed oak double door in the tavern's East wall, out to the terrace (`world/castle_terrace.py`)."""
        n = (-1.0, 0.0)
        self._wbox(x, z, n, 0.0, fy + 1.55, 0.11, 2.60, 3.10, 0.22, OAK_DARK)
        self._wbox(x, z, n, 0.0, fy + 3.18, 0.15, 2.90, 0.20, 0.30, OAK)
        for s in (-1.0, 1.0):
            self._wbox(x, z, n, s * 0.56, fy + 1.44, 0.24, 1.06, 2.80, 0.06, OAK)
            self._wbox(x, z, n, s * 0.56, fy + 2.05, 0.275, 0.74, 1.10, 0.02, (150, 196, 226), emissive=True)
            self._wbox(x, z, n, s * 0.56, fy + 2.05, 0.295, 0.06, 1.10, 0.03, OAK_DARK)
            self._wbox(x, z, n, s * 0.56, fy + 2.05, 0.300, 0.74, 0.06, 0.03, OAK_DARK)
            self._wbox(x, z, n, s * 0.56, fy + 0.70, 0.28, 0.74, 0.80, 0.03, OAK_DARK)
            self._wbox(x, z, n, s * 0.14, fy + 1.30, 0.30, 0.09, 0.24, 0.07, GOLD)
        self._span(x - 1.7, x - 0.25, fy, fy + 0.03, z - 1.1, z + 1.1, CARPET)

    # ------------------------------------------------------------------------------------------------------
    # West down: the dark Undercroft (future tomb behind the sealed door)
    # ------------------------------------------------------------------------------------------------------
    def _build_undercroft(self) -> None:
        """Build the undercroft: vault piers, the Catacombs gate and the sealed tomb door."""
        fy, top = LOWER_Y, LOWER_Y + 14.0
        x0, x1, z0, z1 = -48.0, -30.0, -14.0, 10.0
        self._floor(x0, x1, z0, z1, fy, CELLAR_FLOOR, tile=1.5)
        self._wall("x", x1, z0, z1, fy - 0.3, top, -1.0, CELLAR_STONE, gaps=((-2.0, 3.0, 4.6),))
        self._wall("x", x0, z0, z1, fy - 0.3, top, +1.0, CELLAR_STONE)
        self._wall("z", z0, x0 - 1.0, x1 + 1.0, fy - 0.3, top, +1.0, CELLAR_STONE)
        self._wall("z", z1, x0 - 1.0, x1 + 1.0, fy - 0.3, top, -1.0, CELLAR_STONE)
        self._ceiling(x0 - 1.0, x1 + 1.0, z0 - 1.0, z1 + 1.0, top, (24, 24, 28))

        # Squat vault piers (decorative, along the walls)
        for z in (-10.0, -4.0, 4.0):
            for line, n in ((x0, (1.0, 0.0)), (x1, (-1.0, 0.0))):
                if line == x1 and -2.5 < z < 3.5:
                    continue
                # The Catacombs gate (slab + jamb pillars span ~SEALED_DOOR_POS z +/- 2.7) owns this wall stretch:
                # a pilaster here overlapped the gate's left jamb and z-fought with it.
                if line == x0 and abs(z - SEALED_DOOR_POS[1]) < 3.6:
                    continue
                self._pilaster(line, 0.0, n, z, fy, top - 1.0, _shade(CELLAR_STONE, 1.15))

        # The sealed tomb door on the far West wall: rune-carved slab, iron chains, skull boss
        dx, dz = SEALED_DOOR_POS
        n = (1.0, 0.0)
        self._wbox(x0, dz, n, 0.0, fy + 2.4, 0.15, 4.4, 4.8, 0.30, (40, 38, 44))
        self._wbox(x0, dz, n, 0.0, fy + 2.2, 0.32, 3.2, 4.2, 0.06, (72, 68, 78))
        self._wbox(x0, dz, n, 0.0, fy + 4.95, 0.20, 5.2, 0.5, 0.40, (52, 50, 56))
        for k in (-1.0, 1.0):
            self._wbox(x0, dz, n, k * 2.46, fy + 2.4, 0.22, 0.5, 4.8, 0.44, (52, 50, 56))
        for i in range(6):
            yy = fy + 0.8 + i * 0.6
            for k in (-1.0, 1.0):
                self._wbox(x0, dz, n, k * 1.2, yy, 0.36, 0.22, 0.10, 0.02, (126, 74, 210), emissive=True)
        self._wbox(x0, dz, n, 0.0, fy + 3.6, 0.38, 0.6, 0.6, 0.06, (200, 196, 180))
        self._wbox(x0, dz, n, -0.14, fy + 3.64, 0.42, 0.14, 0.12, 0.02, (16, 14, 18))
        self._wbox(x0, dz, n, 0.14, fy + 3.64, 0.42, 0.14, 0.12, 0.02, (16, 14, 18))
        # The gate stands open: a black archway into the Crownwatch Catacombs (chains snapped, padlock gone)
        self._wbox(x0, dz, n, 0.0, fy + 1.7, 0.36, 1.8, 3.0, 0.02, (6, 5, 8))
        for k in (-1.0, 1.0):  # snapped chain stubs hanging from the skull boss
            self._wbox(x0, dz, n, k * 1.0, fy + 3.1, 0.43, 0.16, 0.5, 0.04, IRON)
        self._flame_specs.append((x0 + 1.1, fy + 0.02, dz - 2.6, 3.2, 1.1))  # one guttering candle stub
        self._span(x0 + 1.0, x0 + 1.2, fy, fy + 0.02, dz - 2.7, dz - 2.5, (200, 190, 160))

        # Barrels, crates, wine racks, a lidded sarcophagus slab (match OBSTACLES)
        for bx, bz in ((-45.2, 7.0), (-43.8, 7.0), (-44.5, 8.6), (-45.2, 8.6)):
            self._span(bx - 0.6, bx + 0.6, fy, fy + 1.2, bz - 0.6, bz + 0.6, (82, 56, 36))
            self._span(bx - 0.62, bx + 0.62, fy + 0.3, fy + 0.36, bz - 0.62, bz + 0.62, IRON)
            self._span(bx - 0.62, bx + 0.62, fy + 0.86, fy + 0.92, bz - 0.62, bz + 0.62, IRON)
        for cx, cz, s in ((-34.0, -12.4, 1.4), (-32.6, -11.0, 1.1), (-33.6, -11.6, 0.9)):
            yb = fy if s > 1.0 else fy + 1.4
            self._span(cx - s * 0.5, cx + s * 0.5, yb, yb + s, cz - s * 0.5, cz + s * 0.5, (96, 74, 48))
            self._span(cx - s * 0.52, cx + s * 0.52, yb + s * 0.45, yb + s * 0.55, cz - s * 0.52, cz + s * 0.52, OAK_DARK)
        self._span(-46.6, -44.6, fy, fy + 2.6, -13.4, -8.6, OAK_DARK)
        for r in range(4):
            for c in range(7):
                self._span(-44.64, -44.56, fy + 0.35 + r * 0.6, fy + 0.6 + r * 0.6, -13.1 + c * 0.66, -12.85 + c * 0.66,
                           (60, 24, 32) if (r + c) % 3 else (40, 70, 44))
        self._span(-39.4, -36.6, fy, fy + 0.9, -1.2, 1.2, (66, 64, 70))
        self._span(-39.5, -36.5, fy + 0.9, fy + 1.1, -1.3, 1.3, (80, 78, 84))
        self._span(-38.6, -37.4, fy + 1.1, fy + 1.16, -0.9, 0.9, (96, 92, 100))

        # Cobwebs in the corners and a few dim torches
        for cx, cz in ((x0 + 0.3, z0 + 0.3), (x0 + 0.3, z1 - 0.3), (x1 - 0.3, z1 - 0.3), (x1 - 0.3, z0 + 0.3)):
            for k in range(3):
                self._span(cx - 0.6 + 0.2 * k, cx + 0.6 - 0.2 * k, top - 0.93 - 0.5 * k, top - 0.91 - 0.5 * k, cz - 0.6, cz + 0.6, (150, 150, 150))
        self._torch(x1, 0.0, (-1.0, 0.0), -3.4, fy + 2.4)
        self._torch(x1, 0.0, (-1.0, 0.0), 4.4, fy + 2.4)
        self._torch(-38.0, z1, (0.0, -1.0), 0.0, fy + 2.4)

    # ------------------------------------------------------------------------------------------------------
    # East down: the Undercroft Market
    # ------------------------------------------------------------------------------------------------------
    def _build_market(self) -> None:
        """Build the lower market: runner, merchant counters and canopies."""
        fy, top = LOWER_Y, LOWER_Y + 14.0
        x0, x1, z0, z1 = 30.0, 48.0, -14.0, 10.0
        self._floor(x0, x1, z0, z1, fy, MARKET_FLOOR, tile=1.5)
        self._wall("x", x0, z0, z1, fy - 0.3, top, +1.0, MARKET_BRICK, gaps=((-2.0, 3.0, 4.6),))
        self._wall("x", x1, z0, z1, fy - 0.3, top, -1.0, MARKET_BRICK)
        self._wall("z", z0, x0 - 1.0, x1 + 1.0, fy - 0.3, top, +1.0, MARKET_BRICK)
        self._wall("z", z1, x0 - 1.0, x1 + 1.0, fy - 0.3, top, -1.0, MARKET_BRICK)
        self._ceiling(x0 - 1.0, x1 + 1.0, z0 - 1.0, z1 + 1.0, top, (52, 36, 30))
        # Woven runner down the middle aisle
        self._span(31.0, 47.0, fy, fy + 0.03, -0.6, 1.6, (150, 110, 60))
        self._span(31.0, 47.0, fy + 0.03, fy + 0.04, -0.45, -0.3, (196, 64, 48))
        self._span(31.0, 47.0, fy + 0.03, fy + 0.04, 1.3, 1.45, (196, 64, 48))

        stalls = (
            # (cx, counter z0, z1, back side (+1 north / -1 south), awning rgb, goods kind)
            (35.0, 5.0, 6.0, 1.0, (120, 124, 136), "armor"),
            (43.0, 5.0, 6.0, 1.0, (120, 46, 140), "gems"),
            (35.0, -11.0, -10.0, -1.0, (56, 120, 76), "potions"),
            (43.0, -11.0, -10.0, -1.0, (150, 44, 40), "arms"),
        )
        for cx, cz0, cz1, back, awning, kind in stalls:
            # Counter (match OBSTACLES)
            self._span(cx - 2.0, cx + 2.0, fy, fy + 1.0, cz0, cz1, OAK_DARK)
            self._span(cx - 2.06, cx + 2.06, fy + 1.0, fy + 1.1, cz0 - 0.06, cz1 + 0.06, OAK)
            # Posts and a flat striped canopy behind the merchant
            post_z = cz1 + 2.2 if back > 0 else cz0 - 2.2
            front_z = cz0 - 0.2 if back > 0 else cz1 + 0.2
            for px in (cx - 2.1, cx + 1.98):
                for pz in (front_z, post_z):
                    self._span(px, px + 0.12, fy, fy + 3.2, pz - 0.06, pz + 0.06, OAK_DARK)
            za, zb = min(front_z, post_z), max(front_z, post_z)
            for i in range(8):
                xa = cx - 2.2 + i * 0.55
                col = awning if i % 2 == 0 else (230, 222, 200)
                self._span(xa, xa + 0.55, fy + 3.2, fy + 3.3, za - 0.3, zb + 0.06, col)
            # Wares on the counter
            top_y = fy + 1.1
            if kind == "armor":
                for k in (-1.2, 0.0, 1.2):
                    self._span(cx + k - 0.25, cx + k + 0.25, top_y, top_y + 0.45, cz0 + 0.25, cz1 - 0.25, (170, 174, 184))
                    self._span(cx + k - 0.28, cx + k + 0.28, top_y + 0.12, top_y + 0.2, cz0 + 0.22, cz1 - 0.22, (110, 112, 120))
            elif kind == "gems":
                for i in range(7):
                    gx = cx - 1.5 + i * 0.5
                    gc = ((210, 40, 60), (60, 160, 220), (60, 200, 120), (230, 200, 60))[i % 4]
                    self._span(gx - 0.08, gx + 0.08, top_y, top_y + 0.16, 0.5 * (cz0 + cz1) - 0.08, 0.5 * (cz0 + cz1) + 0.08, gc, emissive=True)
                self._span(cx - 1.8, cx + 1.8, top_y, top_y + 0.02, cz0 + 0.1, cz1 - 0.1, (60, 30, 70))
            elif kind == "potions":
                for i in range(9):
                    gx = cx - 1.7 + i * 0.42
                    pc = ((200, 40, 50), (60, 90, 210), (70, 190, 90))[i % 3]
                    self._span(gx - 0.08, gx + 0.08, top_y, top_y + 0.24, 0.5 * (cz0 + cz1) - 0.08, 0.5 * (cz0 + cz1) + 0.08, pc)
                    self._span(gx - 0.03, gx + 0.03, top_y + 0.24, top_y + 0.34, 0.5 * (cz0 + cz1) - 0.03, 0.5 * (cz0 + cz1) + 0.03, (200, 180, 140))
            else:
                for i in range(5):
                    gx = cx - 1.4 + i * 0.7
                    self._span(gx - 0.04, gx + 0.04, top_y, top_y + 0.04, cz0 + 0.1, cz1 - 0.1, (196, 200, 210))
                    self._span(gx - 0.14, gx + 0.14, top_y, top_y + 0.05, 0.5 * (cz0 + cz1) + 0.25, 0.5 * (cz0 + cz1) + 0.31, GOLD)
            # Lantern hanging from the canopy
            lz = 0.5 * (za + zb)
            self._span(cx - 0.02, cx + 0.02, fy + 2.6, fy + 3.2, lz - 0.02, lz + 0.02, IRON)
            self._span(cx - 0.16, cx + 0.16, fy + 2.3, fy + 2.62, lz - 0.16, lz + 0.16, (255, 214, 130), emissive=True)

        # Central crate well (match OBSTACLES)
        self._span(38.2, 39.8, fy, fy + 1.0, -2.4, -0.6, (110, 82, 52))
        self._span(38.4, 39.4, fy + 1.0, fy + 1.6, -2.2, -1.0, (126, 94, 60))
        # Torches along the side walls
        for z in (-8.0, 6.0):
            self._torch(x0, 0.0, (1.0, 0.0), z, fy + 2.6)
            self._torch(x1, 0.0, (-1.0, 0.0), z, fy + 2.6)
        self._torch(x1, 0.0, (-1.0, 0.0), -1.0, fy + 2.6)
        self._banner(x1, 0.0, (-1.0, 0.0), 2.6, fy + 6.4, BANNER_RED, h=3.0)
        self._banner(x1, 0.0, (-1.0, 0.0), -4.6, fy + 6.4, BANNER_BLUE, h=3.0)

    # ------------------------------------------------------------------------------------------------------
    # Runtime
    # ------------------------------------------------------------------------------------------------------
    def update(self, time_s: float, show_ui: bool = True) -> None:
        animate_candle_flames(self._flames, time_s)
        for nv in self._npc_visuals:
            nv.update(time_s, show_ui=show_ui)

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.ui_root.enabled = active
        if not active:
            for nv in self._npc_visuals:
                nv.set_ui_enabled(False)

    def destroy(self) -> None:
        """Detach interior lights and destroy the castle 3D root, flames, NPC rigs and name plates."""
        destroy_scene_light(self._amb)
        destroy_scene_light(self._dir)
        self._amb = None
        self._dir = None
        for nv in self._npc_visuals:  # plates are world-space entities, not children of ui_root: free them explicitly
            nv.destroy_all()
        self._npc_visuals.clear()
        self._flames.clear()
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.root is not None:
            destroy(self.root)
            self.root = None
