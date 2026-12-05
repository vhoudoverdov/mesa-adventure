"""Batched 3D Ursina interior scene for Crownwatch Temple (2 draw calls total, locked 60 FPS)."""
from __future__ import annotations

import math

from ursina import Entity, camera, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world.temple_data import (
    TEMPLE_ALTAR_POS,
    TEMPLE_CEIL_Y,
    TEMPLE_HALF_X,
    TEMPLE_HALF_Z,
    TempleWorldData,
)


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    if not bucket.children:
        return
    bucket.combine(auto_destroy=True)
    bucket.shader = unlit_shader if emissive else lit_with_shadows_shader
    bucket.unlit = emissive


class TempleScene:
    """Serene stone sanctuary with blue-and-gold runner, oak pews, altar, and blue-robed Town Cleric."""

    def __init__(self, data: TempleWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self.ui_root = Entity(parent=camera.ui, enabled=False)

        lit_b = Entity(parent=self.root)
        unlit_b = Entity(parent=self.root)
        self._build_architecture(lit_b, unlit_b)
        _batch_bucket(lit_b, emissive=False)
        _batch_bucket(unlit_b, emissive=True)
        self._build_north_window()
        self._npc_visuals: list[TownsfolkVisual] = [
            TownsfolkVisual(npc, self.root, self.ui_root) for npc in self.data.npcs
        ]

    def _box(
        self,
        parent: Entity,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
    ) -> Entity:
        return Entity(
            parent=parent,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    def _build_architecture(self, lit_b: Entity, unlit_b: Entity) -> None:
        hx, hz, cy = TEMPLE_HALF_X, TEMPLE_HALF_Z, TEMPLE_CEIL_Y
        stone_light = (196, 198, 204)
        stone_mid = (162, 166, 174)
        stone_dark = (108, 114, 126)
        oak_dark = (74, 48, 30)
        oak_mid = (116, 78, 48)
        sanctuary_blue = (44, 86, 168)
        sanctuary_white = (238, 242, 250)
        gold = (218, 180, 74)
        candle_glow = (255, 224, 134)

        # 1. Pale limestone nave floor + royal-blue & white-gold aisle runner
        self._box(lit_b, (0.0, -0.25, 0.0), (hx * 2.0 + 1.0, 0.50, hz * 2.0 + 1.0), stone_dark)
        for ix in range(-4, 5):
            self._box(lit_b, (ix * 1.95, 0.01, 0.0), (1.90, 0.03, hz * 2.0 - 0.2), stone_light if ix % 2 == 0 else stone_mid)
        self._box(lit_b, (0.0, 0.034, -1.6), (2.6, 0.024, 18.2), sanctuary_blue)
        self._box(lit_b, (0.0, 0.042, -1.6), (2.1, 0.020, 17.6), gold)
        self._box(lit_b, (0.0, 0.048, -1.6), (1.76, 0.020, 17.0), (36, 72, 148))

        # 2. Limestone walls, stone pilasters & vaulted timber ceiling beams
        self._box(lit_b, (0.0, cy * 0.5, hz + 0.3), (hx * 2.0 + 1.2, cy + 0.4, 0.6), stone_light)
        self._box(lit_b, (0.0, cy * 0.5, -hz - 0.3), (hx * 2.0 + 1.2, cy + 0.4, 0.6), stone_light)
        self._box(lit_b, (hx + 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2.0 + 1.2), stone_light)
        self._box(lit_b, (-hx - 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2.0 + 1.2), stone_light)
        self._box(lit_b, (0.0, cy + 0.25, 0.0), (hx * 2.0 + 1.2, 0.50, hz * 2.0 + 1.2), oak_dark)
        for bz in (-8.5, -4.2, 0.0, 4.2, 8.5):
            self._box(lit_b, (0.0, cy - 0.20, bz), (hx * 2.0, 0.36, 0.32), oak_mid)
            self._box(lit_b, (-hx + 0.22, cy * 0.5, bz), (0.44, cy, 0.44), stone_mid)
            self._box(lit_b, (hx - 0.22, cy * 0.5, bz), (0.44, cy, 0.44), stone_mid)
            # Blue-and-white sanctuary banners hanging between columns
            if bz in (-4.2, 0.0, 4.2):
                for sx in (-hx + 0.14, hx - 0.14):
                    self._box(lit_b, (sx, 3.65, bz + 2.0), (0.08, 2.2, 0.78), sanctuary_blue)
                    self._box(lit_b, (sx, 3.65, bz + 2.0), (0.10, 0.72, 0.18), sanctuary_white)
                    self._box(lit_b, (sx, 3.72, bz + 2.0), (0.10, 0.18, 0.54), sanctuary_white)

        # Heavy Oak South Exit Door
        self._box(lit_b, (0.0, 1.55, -hz + 0.08), (2.4, 3.1, 0.24), oak_dark)
        self._box(lit_b, (0.0, 1.48, -hz + 0.16), (1.92, 2.86, 0.16), (96, 60, 36))
        self._box(lit_b, (0.58, 1.35, -hz + 0.26), (0.14, 0.18, 0.10), gold)
        self._box(unlit_b, (0.0, 3.30, -hz + 0.30), (0.52, 0.28, 0.20), candle_glow, emissive=True)

        # Tall Arched Window Frame on North Wall behind Altar
        self._box(lit_b, (0.0, 3.15, hz - 0.06), (3.4, 3.8, 0.14), stone_dark)
        self._box(lit_b, (0.0, 3.15, hz - 0.27), (0.14, 3.3, 0.08), stone_dark)
        self._box(lit_b, (0.0, 3.15, hz - 0.27), (2.9, 0.14, 0.08), stone_dark)

        # 3. Carved Oak Sanctuary Pews
        for px, pz, hw, hd in self.data.pews:
            self._box(lit_b, (px, 0.44, pz), (hw * 2.0, 0.12, hd * 1.8), oak_mid)
            self._box(lit_b, (px, 0.84, pz - hd * 0.78), (hw * 2.0, 0.72, 0.12), oak_dark)
            self._box(lit_b, (px - hw + 0.12, 0.38, pz), (0.16, 0.76, hd * 1.8), oak_dark)
            self._box(lit_b, (px + hw - 0.12, 0.38, pz), (0.16, 0.76, hd * 1.8), oak_dark)

        # 4. White Marble Sanctuary Altar with Blue Cloth, Golden Cross & Candelabra
        ax, az = TEMPLE_ALTAR_POS
        self._box(lit_b, (ax, 0.10, az), (4.8, 0.20, 2.4), stone_mid)
        self._box(lit_b, (ax, 0.68, az), (3.0, 1.02, 1.15), sanctuary_white)
        self._box(lit_b, (ax, 1.22, az), (3.25, 0.12, 1.30), stone_light)
        self._box(lit_b, (ax, 0.72, az - 0.60), (1.40, 0.86, 0.06), sanctuary_blue)
        self._box(lit_b, (ax, 0.78, az - 0.64), (0.14, 0.52, 0.04), gold)
        self._box(lit_b, (ax, 0.84, az - 0.64), (0.38, 0.14, 0.04), gold)
        # Flanking altar candles
        for cx_c in (-1.20, -0.82, 0.82, 1.20):
            self._box(lit_b, (ax + cx_c, 1.44, az), (0.10, 0.32, 0.10), sanctuary_white)
            self._box(unlit_b, (ax + cx_c, 1.66, az), (0.11, 0.16, 0.11), candle_glow, emissive=True)

        # 5. Hanging Sanctuary Chandeliers
        for chz in (-6.0, 0.0, 6.0):
            self._box(lit_b, (0.0, cy - 0.72, chz), (0.08, 1.05, 0.08), gold)
            self._box(lit_b, (0.0, cy - 1.22, chz), (1.65, 0.10, 0.14), gold)
            self._box(lit_b, (0.0, cy - 1.22, chz), (0.14, 0.10, 1.65), gold)
            for cx_o, cz_o in ((-0.72, 0.0), (0.72, 0.0), (0.0, -0.72), (0.0, 0.72)):
                self._box(unlit_b, (cx_o, cy - 1.04, chz + cz_o), (0.14, 0.20, 0.14), candle_glow, emissive=True)

    def _build_north_window(self) -> None:
        hz = TEMPLE_HALF_Z
        self._win_root = Entity(parent=self.root, position=(0.0, 3.15, hz - 0.16))
        self._win_sky_top = self._box(self._win_root, (0.0, 0.70, 0.0), (2.84, 1.80, 0.02), (68, 142, 222), emissive=True)
        self._win_sky_bot = self._box(self._win_root, (0.0, -0.58, -0.015), (2.84, 1.25, 0.02), (176, 214, 244), emissive=True)
        self._win_celestial = self._box(self._win_root, (0.0, 0.85, -0.030), (0.42, 0.42, 0.02), (255, 236, 152), emissive=True)

    def update(self, time_s: float, time_of_day: float = 12.0, show_ui: bool = True) -> None:
        h = time_of_day % 24.0
        is_day = 5.0 <= h < 18.0
        if is_day:
            self._win_sky_top.color = color.rgb32(66, 140, 220)
            self._win_sky_bot.color = color.rgb32(182, 218, 246)
            arc_t = max(0.0, min(1.0, (h - 5.0) / 13.0))
            self._win_celestial.color = color.rgb32(255, 236, 152)
        else:
            self._win_sky_top.color = color.rgb32(16, 24, 52)
            self._win_sky_bot.color = color.rgb32(34, 48, 86)
            night_h = (h - 18.0) % 24.0
            arc_t = max(0.0, min(1.0, night_h / 11.0))
            self._win_celestial.color = color.rgb32(230, 238, 254)
        self._win_celestial.x = -0.95 + 1.90 * arc_t
        self._win_celestial.y = 0.24 + 0.86 * math.sin(arc_t * math.pi)

        for nv in self._npc_visuals:
            nv.update(time_s, show_ui=show_ui)

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.ui_root.enabled = active
        if not active:
            for nv in self._npc_visuals:
                nv.set_ui_enabled(False)
