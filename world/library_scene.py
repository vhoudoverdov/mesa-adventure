"""Batched 3D Ursina interior scene for Crownwatch Library (2 draw calls total, locked 60 FPS)."""
from __future__ import annotations

import math

from ui.world_plate import PlateGroup
from ursina import Entity, camera, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual

from world.candle_props import (
    FlameSpec,
    add_votive_candle_cluster,
    animate_candle_flames,
    spawn_candle_flames,
)
from world.library_data import (
    LIBRARY_CEIL_Y,
    LIBRARY_HALF_X,
    LIBRARY_HALF_Z,
    LIBRARY_LECTERN_POS,
    LibraryWorldData,
)


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    if not bucket.children:
        return
    bucket.combine(auto_destroy=True)
    bucket.shader = unlit_shader if emissive else lit_with_shadows_shader
    bucket.unlit = emissive


class LibraryScene:
    """Cozy candlelit medieval library with floor-to-ceiling bookshelves and the World History lectern."""

    def __init__(self, data: LibraryWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self.ui_root = PlateGroup(parent=camera.ui, enabled=False)
        self._candle_flame_specs: list[FlameSpec] = []

        lit_b = Entity(parent=self.root)
        unlit_b = Entity(parent=self.root)
        self._build_architecture(lit_b, unlit_b)
        _batch_bucket(lit_b, emissive=False)
        _batch_bucket(unlit_b, emissive=True)
        self._candle_flames = spawn_candle_flames(self.root, self._candle_flame_specs)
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

    def _add_bookshelf(
        self,
        lit_b: Entity,
        cx: float,
        cz: float,
        width: float,
        facing: str,
        seed_idx: int,
    ) -> None:
        """Build a tall oak bookshelf packed with colorful blocky book spines."""
        oak_dark = (72, 46, 28)
        oak_mid = (104, 68, 40)
        book_palette = (
            (156, 44, 42),
            (46, 84, 152),
            (54, 118, 72),
            (182, 134, 52),
            (118, 62, 132),
            (168, 86, 46),
            (196, 182, 146),
        )
        # Orientation: u along width, n outward into room
        if facing == "E":
            ux, uz, nx, nz = 0.0, 1.0, 1.0, 0.0
        elif facing == "W":
            ux, uz, nx, nz = 0.0, -1.0, -1.0, 0.0
        else:  # "S"
            ux, uz, nx, nz = 1.0, 0.0, 0.0, -1.0

        def _sbox(u: float, y: float, d: float, su: float, sy: float, sd: float, rgb: tuple[int, int, int]) -> None:
            wx = cx + u * ux + d * nx
            wz = cz + u * uz + d * nz
            sx = su if abs(ux) > 0.5 else sd
            sz = su if abs(uz) > 0.5 else sd
            self._box(lit_b, (wx, y, wz), (sx, sy, sz), rgb)

        h = 3.85
        # Back panel, side uprights, top cornice
        _sbox(0.0, h * 0.5, -0.22, width, h, 0.14, oak_dark)
        _sbox(-width * 0.5 + 0.08, h * 0.5, 0.0, 0.16, h, 0.58, oak_dark)
        _sbox(width * 0.5 - 0.08, h * 0.5, 0.0, 0.16, h, 0.58, oak_dark)
        _sbox(0.0, h + 0.08, 0.04, width + 0.12, 0.16, 0.68, oak_dark)

        # 5 shelves + colorful book rows
        shelf_ys = (0.12, 0.86, 1.60, 2.34, 3.08)
        for s_i, sy in enumerate(shelf_ys):
            _sbox(0.0, sy, 0.0, width - 0.12, 0.09, 0.54, oak_mid)
            # Pack 5-6 book clusters along each shelf
            n_books = max(4, int((width - 0.34) / 0.42))
            step = (width - 0.38) / n_books
            for b_i in range(n_books):
                u_pos = -((width - 0.38) * 0.5) + (b_i + 0.5) * step
                bh = 0.42 + ((seed_idx * 7 + s_i * 5 + b_i * 3) % 4) * 0.055
                bcol = book_palette[(seed_idx + s_i * 3 + b_i * 2) % len(book_palette)]
                _sbox(u_pos, sy + 0.045 + bh * 0.5, 0.04, step * 0.86, bh, 0.36, bcol)

    def _build_architecture(self, lit_b: Entity, unlit_b: Entity) -> None:
        hx, hz, cy = LIBRARY_HALF_X, LIBRARY_HALF_Z, LIBRARY_CEIL_Y
        stone_a = (116, 114, 110)
        stone_b = (104, 102, 98)
        plaster = (218, 206, 182)
        oak_dark = (68, 44, 28)
        oak_mid = (114, 76, 46)
        oak_warm = (144, 96, 56)
        rug_red = (138, 42, 46)
        rug_gold = (202, 160, 72)
        iron = (44, 46, 54)
        candle_glow = (255, 214, 108)
        win_blue = (118, 178, 232)
        win_gold = (248, 206, 106)

        # 1. Floor slab & warm stone tile strips
        self._box(lit_b, (0.0, -0.25, 0.0), (hx * 2.0 + 1.0, 0.50, hz * 2.0 + 1.0), oak_dark)
        for ix in range(-5, 6):
            self._box(lit_b, (ix * 1.95, 0.01, 0.0), (1.90, 0.03, hz * 2.0 - 0.2), stone_a if ix % 2 == 0 else stone_b)

        # Grand central carpet runner from South entrance down the full hall to the Chronicle Lectern
        self._box(lit_b, (0.0, 0.035, -2.4), (2.8, 0.025, 25.0), rug_red)
        self._box(lit_b, (0.0, 0.042, -2.4), (2.2, 0.02, 24.2), rug_gold)
        self._box(lit_b, (0.0, 0.048, -2.4), (1.80, 0.02, 23.6), (118, 36, 42))

        # 2. Perimeter walls, wainscoting & ceiling trusses
        self._box(lit_b, (0.0, cy * 0.5, hz + 0.3), (hx * 2.0 + 1.2, cy + 0.4, 0.6), plaster)
        self._box(lit_b, (0.0, cy * 0.5, -hz - 0.3), (hx * 2.0 + 1.2, cy + 0.4, 0.6), plaster)
        self._box(lit_b, (hx + 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2.0 + 1.2), plaster)
        self._box(lit_b, (-hx - 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2.0 + 1.2), plaster)
        # Ceiling & timber roof beams
        self._box(lit_b, (0.0, cy + 0.25, 0.0), (hx * 2.0 + 1.2, 0.5, hz * 2.0 + 1.2), oak_dark)
        for bz in (-12.5, -8.5, -4.5, -0.5, 3.5, 7.5, 11.5):
            self._box(lit_b, (0.0, cy - 0.22, bz), (hx * 2.0, 0.38, 0.34), oak_mid)

        # Heavy Oak South Exit Door (z = -hz)
        self._box(lit_b, (0.0, 1.55, -hz + 0.08), (2.4, 3.1, 0.24), oak_dark)
        self._box(lit_b, (0.0, 1.48, -hz + 0.16), (1.92, 2.86, 0.16), (96, 60, 36))
        self._box(lit_b, (0.58, 1.35, -hz + 0.26), (0.14, 0.18, 0.10), (222, 182, 74))
        self._box(unlit_b, (0.0, 3.30, -hz + 0.30), (0.52, 0.28, 0.20), candle_glow, emissive=True)

        # Tall Gothic-style Window Frame & Mullions on North Wall behind the Chronicle Lectern
        # (Dynamic Daytime 05:00-18:00 / Nighttime 18:00-05:00 sky & stars built in _build_north_window)
        self._box(lit_b, (0.0, 2.75, hz - 0.06), (3.4, 3.6, 0.14), oak_dark)
        self._box(lit_b, (0.0, 2.75, hz - 0.27), (0.14, 3.1, 0.08), oak_dark)
        self._box(lit_b, (0.0, 2.75, hz - 0.27), (2.9, 0.14, 0.08), oak_dark)

        # 3. Floor-to-ceiling Bookshelves along West, East & North Walls (full 32u archive hall!)
        for idx, sz in enumerate((-13.2, -9.4, -5.6, -1.8, 2.0, 5.8, 9.6, 13.4)):
            self._add_bookshelf(lit_b, -hx + 0.42, sz, 3.4, "E", seed_idx=idx)
            self._add_bookshelf(lit_b, hx - 0.42, sz, 3.4, "W", seed_idx=idx + 9)
        self._add_bookshelf(lit_b, -5.6, hz - 0.42, 4.8, "S", seed_idx=19)
        self._add_bookshelf(lit_b, 5.6, hz - 0.42, 4.8, "S", seed_idx=23)

        # 4. Four Cozy Reading Tables with Melty Votive Candle Clusters & Stacked Tomes
        for t_idx, (tx, tz, hw, hd) in enumerate(self.data.tables):
            self._box(lit_b, (tx, 0.84, tz), (hw * 2.0, 0.12, hd * 2.0), oak_warm)
            for lx in (-hw + 0.22, hw - 0.22):
                for lz in (-hd + 0.20, hd - 0.20):
                    self._box(lit_b, (tx + lx, 0.40, tz + lz), (0.14, 0.80, 0.14), oak_dark)
            # Study bench on South side
            self._box(lit_b, (tx, 0.44, tz - hd - 0.38), (hw * 1.65, 0.09, 0.34), oak_mid)
            # Book stack & votive reading candle cluster
            self._box(lit_b, (tx - 0.48, 0.96, tz + 0.10), (0.44, 0.12, 0.34), (156, 48, 44))
            self._box(lit_b, (tx - 0.46, 1.07, tz + 0.08), (0.38, 0.10, 0.28), (48, 88, 154))
            add_votive_candle_cluster(
                lit_b,
                unlit_b,
                (tx + 0.56, 0.90, tz - 0.12),
                variant=("trio_huddle", "duo_lean", "trio_stub", "quartet_altar")[t_idx % 4],
                scale=0.92,
                yaw_deg=t_idx * 47.0,
                flame_specs_out=self._candle_flame_specs,
                phase_seed=t_idx * 2.3,
            )

        # 5. Central Carved Oak Chronicle Lectern & Open Book of World History
        lx, lz = LIBRARY_LECTERN_POS
        # Stepped stone dais
        self._box(lit_b, (lx, 0.08, lz), (2.4, 0.16, 2.0), (96, 98, 106))
        # Carved pedestal & slanted book desk
        self._box(lit_b, (lx, 0.56, lz), (0.72, 0.88, 0.58), oak_dark)
        self._box(lit_b, (lx, 1.06, lz), (1.16, 0.12, 0.78), oak_mid, rot=(16, 0, 0))
        # Open leather-bound Chronicle of World History (crimson cover + cream parchment pages + gold bookmark)
        self._box(lit_b, (lx, 1.14, lz), (0.92, 0.07, 0.62), (134, 34, 38), rot=(16, 0, 0))
        self._box(lit_b, (lx - 0.21, 1.19, lz), (0.40, 0.06, 0.54), (244, 234, 206), rot=(16, 0, 0))
        self._box(lit_b, (lx + 0.21, 1.19, lz), (0.40, 0.06, 0.54), (244, 234, 206), rot=(16, 0, 0))
        self._box(lit_b, (lx + 0.02, 1.22, lz - 0.12), (0.05, 0.03, 0.36), (218, 174, 62), rot=(16, 0, 0))
        # Two brass lectern candle stands with slender votive tapers
        for l_idx, cx_l in enumerate((-0.72, 0.72)):
            self._box(lit_b, (lx + cx_l, 0.72, lz + 0.18), (0.10, 1.16, 0.10), (192, 152, 62))
            add_votive_candle_cluster(
                lit_b,
                unlit_b,
                (lx + cx_l, 1.30, lz + 0.18),
                variant="duo_tall",
                scale=0.95,
                yaw_deg=16.0 if l_idx == 0 else -164.0,
                dish_rgb=(176, 140, 56),
                cup_rgb=(202, 162, 68),
                flame_specs_out=self._candle_flame_specs,
                phase_seed=11.0 + l_idx * 3.1,
            )

        # 6. Four Hanging Wrought-Iron Chandeliers along the vaulted aisle
        for chz in (-10.0, -3.5, 3.0, 9.5):
            self._box(lit_b, (0.0, cy - 0.72, chz), (0.08, 1.05, 0.08), iron)
            self._box(lit_b, (0.0, cy - 1.22, chz), (1.75, 0.10, 0.14), iron)
            self._box(lit_b, (0.0, cy - 1.22, chz), (0.14, 0.10, 1.75), iron)
            for cx_o, cz_o in ((-0.78, 0.0), (0.78, 0.0), (0.0, -0.78), (0.0, 0.78)):
                self._box(unlit_b, (cx_o, cy - 1.04, chz + cz_o), (0.14, 0.20, 0.14), candle_glow, emissive=True)

    def _build_north_window(self) -> None:
        """Dynamic exterior vista behind the Chronicle lectern switching cleanly between Day (05:00-18:00) and Night."""
        hz = LIBRARY_HALF_Z
        self._win_root = Entity(parent=self.root, position=(0.0, 2.75, hz - 0.16))
        self._win_sky_top = self._box(self._win_root, (0.0, 0.65, 0.0), (2.84, 1.72, 0.02), (68, 142, 222), emissive=True)
        self._win_sky_bot = self._box(self._win_root, (0.0, -0.52, -0.015), (2.84, 1.20, 0.02), (176, 214, 244), emissive=True)
        self._win_hills = self._box(self._win_root, (0.0, -1.16, -0.035), (2.84, 0.66, 0.02), (72, 134, 72), emissive=True)
        self._win_celestial = self._box(self._win_root, (0.0, 0.85, -0.030), (0.42, 0.42, 0.02), (255, 236, 152), emissive=True)

        self._win_clouds: list[tuple[Entity, float, float, float]] = []
        for cy_c, spd, off, cw in ((0.76, 0.16, 0.2, 0.66), (0.28, 0.11, 1.4, 0.54)):
            cl = self._box(self._win_root, (0.0, cy_c, -0.05), (cw, 0.18, 0.03), (246, 250, 255), emissive=True)
            self._win_clouds.append((cl, spd, off, cy_c))

        self._win_stars: list[tuple[Entity, float]] = []
        for idx, (sx, sy) in enumerate(((-0.95, 1.05), (-0.42, 0.68), (0.18, 1.12), (0.72, 0.82), (1.05, 0.36))):
            st = self._box(self._win_root, (sx, sy, -0.04), (0.07, 0.07, 0.03), (236, 244, 255), emissive=True)
            st.enabled = False
            self._win_stars.append((st, idx * 1.3))

    def update(self, time_s: float, time_of_day: float = 12.0, show_ui: bool = True) -> None:
        """Switch the Library's North window cleanly between Daytime (05:00-18:00) and Nighttime (18:00-05:00)."""
        h = time_of_day % 24.0
        is_day = 5.0 <= h < 18.0
        is_night = not is_day

        if is_day:
            self._win_sky_top.color = color.rgb32(66, 140, 220)
            self._win_sky_bot.color = color.rgb32(182, 218, 246)
            self._win_hills.color = color.rgb32(74, 136, 74)
            arc_t = max(0.0, min(1.0, (h - 5.0) / 13.0))
            self._win_celestial.color = color.rgb32(255, 236, 152)
            cloud_col = color.rgb32(248, 250, 254)
        else:
            self._win_sky_top.color = color.rgb32(16, 24, 52)
            self._win_sky_bot.color = color.rgb32(34, 48, 86)
            self._win_hills.color = color.rgb32(26, 46, 48)
            night_h = (h - 18.0) % 24.0
            arc_t = max(0.0, min(1.0, night_h / 11.0))
            self._win_celestial.color = color.rgb32(230, 238, 254)
            cloud_col = color.rgb32(70, 84, 120)

        self._win_celestial.x = -0.95 + 1.90 * arc_t
        self._win_celestial.y = 0.24 + 0.86 * math.sin(arc_t * math.pi)

        for cl, spd, off, cy_c in self._win_clouds:
            cl.x = ((time_s * spd + off) % 2.10) - 1.05
            cl.y = cy_c + math.sin(time_s * 0.6 + off) * 0.03
            cl.color = cloud_col

        animate_candle_flames(self._candle_flames, time_s)
        for st, sph in self._win_stars:
            st.enabled = is_night
            if is_night:
                tw = 0.65 + 0.35 * math.sin(time_s * 3.2 + sph)
                v = max(60, min(255, int(248 * tw)))
                st.color = color.rgb32(v, v, min(255, v + 12))

        for nv in self._npc_visuals:
            nv.update(time_s, show_ui=show_ui)

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.ui_root.enabled = active
        if not active:
            for nv in self._npc_visuals:
                nv.set_ui_enabled(False)
