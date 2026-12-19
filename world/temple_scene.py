"""Batched 3D Ursina interior scene for Crownwatch Temple (2 draw calls total, locked 60 FPS)."""
from __future__ import annotations

import math

from ursina import Entity, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world.candle_props import (
    FlameSpec,
    add_votive_candle_cluster,
    animate_candle_flames,
    spawn_candle_flames,
)
from world.door_props import emit_planked_door
from world.mesh_utils import release_static_mesh_buffers
from world.statue_props import add_orthodox_statue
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
    mesh = bucket.combine(auto_destroy=True)
    bucket.shader = unlit_shader if emissive else lit_with_shadows_shader
    bucket.unlit = emissive
    release_static_mesh_buffers(mesh)


class TempleScene:
    """Serene stone sanctuary with blue-and-gold runner, oak pews, altar, and blue-robed Town Cleric."""

    def __init__(self, data: TempleWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self.ui_root = Entity(parent=camera.ui, enabled=False)
        self._candle_flame_specs: list[FlameSpec] = []

        lit_b = Entity(parent=self.root)
        unlit_b = Entity(parent=self.root)
        self._build_architecture(lit_b, unlit_b)
        _batch_bucket(lit_b, emissive=False)
        _batch_bucket(unlit_b, emissive=True)
        self._candle_flames = spawn_candle_flames(self.root, self._candle_flame_specs)
        self._build_stained_glass_sun_pools()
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
        stone_mortar = (128, 134, 146)
        stone_dark = (108, 114, 126)
        ashlar_shades = (
            stone_light,
            (208, 210, 216),
            (182, 186, 194),
            (172, 176, 186),
        )
        oak_dark = (74, 48, 30)
        oak_mid = (116, 78, 48)
        sanctuary_blue = (44, 86, 168)
        sanctuary_white = (238, 242, 250)
        gold = (218, 180, 74)
        candle_glow = (255, 224, 134)

        def _add_interior_ashlar(
            axis: str,
            wall_plane: float,
            in_s: float,
            u0: float,
            u1: float,
            y0: float,
            y1: float,
            n_rows: int,
            n_cols: int,
            seed_tag: int,
        ) -> None:
            gap_y = 0.040
            gap_u = 0.040
            row_pitch = (y1 - y0) / float(n_rows)
            blk_h = max(0.10, row_pitch - gap_y)
            span_u = u1 - u0
            for r in range(n_rows):
                yc = y0 + (r + 0.5) * row_pitch
                is_odd = (r % 2 == 1)
                weights = ([0.5] + [1.0] * (n_cols - 1) + [0.5]) if (is_odd and n_cols > 1) else ([1.0] * n_cols)
                pitch_u = span_u / float(n_cols)
                u_cur = u0
                prev_sh = -1
                for c_idx, w_col in enumerate(weights):
                    seg_w = w_col * pitch_u
                    blk_u = max(0.10, seg_w - gap_u)
                    uc = u_cur + 0.5 * seg_w
                    u_cur += seg_w
                    sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
                    if c_idx > 0 and sh_idx == prev_sh:
                        sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                    prev_sh = sh_idx
                    bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 1)
                    d_in = 0.020 if bossed else 0.012
                    d_out = 0.036 if bossed else 0.024
                    thick = d_in + d_out
                    nc = wall_plane + in_s * (0.5 * (d_out - d_in))
                    if axis == "z":
                        self._box(lit_b, (uc, yc, nc), (blk_u, blk_h, thick), ashlar_shades[sh_idx])
                    else:
                        self._box(lit_b, (nc, yc, uc), (thick, blk_h, blk_u), ashlar_shades[sh_idx])

        # 1. Staggered running-bond pale-limestone flagstone nave floor + royal-blue & white-gold aisle runner
        self._box(lit_b, (0.0, -0.25, 0.0), (hx * 2.0 + 1.0, 0.50, hz * 2.0 + 1.0), stone_dark)
        fl_z0, fl_z1 = -hz + 0.08, hz - 0.08
        fl_x0, fl_x1 = -hx + 0.08, hx - 0.08
        n_fz, n_fx, gap_f = 12, 8, 0.045
        fz_pitch = (fl_z1 - fl_z0) / float(n_fz)
        fx_span = fl_x1 - fl_x0
        for rz in range(n_fz):
            zc = fl_z0 + (rz + 0.5) * fz_pitch
            is_odd_f = (rz % 2 == 1)
            f_weights = ([0.5] + [1.0] * (n_fx - 1) + [0.5]) if is_odd_f else ([1.0] * n_fx)
            fx_pitch = fx_span / float(n_fx)
            x_cur = fl_x0
            prev_fsh = -1
            for cx_i, fw in enumerate(f_weights):
                seg_x = fw * fx_pitch
                paver_x = max(0.12, seg_x - gap_f)
                xc = x_cur + 0.5 * seg_x
                x_cur += seg_x
                f_sh = (rz * 7 + cx_i * 11 + 3) % 4
                if cx_i > 0 and f_sh == prev_fsh:
                    f_sh = (f_sh + 1 + ((rz + cx_i) % 2)) % 4
                prev_fsh = f_sh
                honed = ((rz * 5 + cx_i * 3) % 5 == 2)
                y_bot_f = -0.014 if honed else -0.010
                y_top_f = 0.025 if honed else 0.018
                self._box(
                    lit_b,
                    (xc, 0.5 * (y_bot_f + y_top_f), zc),
                    (paver_x, y_top_f - y_bot_f, fz_pitch - gap_f),
                    ashlar_shades[f_sh],
                )
        self._box(lit_b, (0.0, 0.038, -1.6), (2.6, 0.018, 18.2), sanctuary_blue)
        self._box(lit_b, (0.0, 0.046, -1.6), (2.1, 0.018, 17.6), gold)
        self._box(lit_b, (0.0, 0.054, -1.6), (1.76, 0.018, 17.0), (36, 72, 148))

        # 2. Recessed mortar-core sanctuary walls + staggered pale-limestone ashlar courses, pilasters & timber beams
        self._box(lit_b, (0.0, cy * 0.5, hz + 0.3), (hx * 2.0 + 1.2, cy + 0.4, 0.6), stone_mortar)
        self._box(lit_b, (0.0, cy * 0.5, -hz - 0.3), (hx * 2.0 + 1.2, cy + 0.4, 0.6), stone_mortar)
        self._box(lit_b, (hx + 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2.0 + 1.2), stone_mortar)
        self._box(lit_b, (-hx - 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2.0 + 1.2), stone_mortar)
        _add_interior_ashlar("z", hz, -1.0, -hx + 0.12, hx - 0.12, 0.08, cy - 0.42, n_rows=8, n_cols=10, seed_tag=1)
        _add_interior_ashlar("z", -hz, 1.0, -hx + 0.12, hx - 0.12, 0.08, cy - 0.42, n_rows=8, n_cols=10, seed_tag=2)
        nave_bays = (
            (-hz + 0.12, -8.76),
            (-8.24, -4.46),
            (-3.94, -0.26),
            (0.26, 3.94),
            (4.46, 8.24),
            (8.76, hz - 0.12),
        )
        for b_idx, (bz0, bz1) in enumerate(nave_bays):
            _add_interior_ashlar("x", -hx, 1.0, bz0, bz1, 0.08, cy - 0.42, n_rows=8, n_cols=3, seed_tag=10 + b_idx)
            _add_interior_ashlar("x", hx, -1.0, bz0, bz1, 0.08, cy - 0.42, n_rows=8, n_cols=3, seed_tag=20 + b_idx)
        self._box(lit_b, (0.0, cy + 0.25, 0.0), (hx * 2.0 + 1.36, 0.50, hz * 2.0 + 1.36), oak_dark)
        for bz in (-8.5, -4.2, 0.0, 4.2, 8.5):
            self._box(lit_b, (0.0, cy - 0.20, bz), (hx * 2.0 - 0.88, 0.36, 0.32), oak_mid)
            self._box(lit_b, (-hx + 0.22, cy * 0.5, bz), (0.44, cy, 0.44), stone_mid)
            self._box(lit_b, (hx - 0.22, cy * 0.5, bz), (0.44, cy, 0.44), stone_mid)
            # Blue-and-white sanctuary banners mounted cleanly on the inward faces of the central stone pilasters
            if bz in (-4.2, 0.0, 4.2):
                for s_dir in (-1.0, 1.0):
                    self._box(lit_b, (s_dir * (hx - 0.475), 3.65, bz), (0.05, 2.2, 0.40), sanctuary_blue)
                    self._box(lit_b, (s_dir * (hx - 0.512), 3.65, bz), (0.03, 0.68, 0.12), sanctuary_white)
                    self._box(lit_b, (s_dir * (hx - 0.512), 3.72, bz), (0.03, 0.12, 0.30), sanctuary_white)

        # Heavy Oak South Exit Door (proud of staggered interior limestone blocks)
        self._box(lit_b, (0.0, 1.55, -hz + 0.14), (2.4, 3.1, 0.22), oak_dark)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(lit_b, pos, sc, rgb),
            axis="z", u_c=0.0, y_c=1.45, n_ref=-hz + 0.25, out_s=1.0,
            door_w=1.92, door_h=2.86, wood_rgb=(96, 60, 36), batten_rgb=(62, 38, 22),
            iron_rgb=(44, 46, 54), hardware_rgb=gold, double_door=True,
            center_astragal_rgb=gold, seed_tag=73,
        )
        self._box(unlit_b, (0.0, 3.30, -hz + 0.36), (0.52, 0.28, 0.20), candle_glow, emissive=True)

        # Tall Arched Grand Stained-Glass Window on North Wall behind the Altar (stepped cleanly proud of ashlar blocks)
        self._add_stained_glass_window(
            lit_b, unlit_b, (0.0, 3.25, hz - 0.11), facing="S", width=3.5, height=4.0, style="grand_mosaic"
        )

        # Six Tall Gothic Stained-Glass Lancet Windows along West & East Nave Walls (alternating emerald & jewel rose!)
        for idx, wz in enumerate((-6.3, -2.1, 2.1)):
            st_w = "emerald_lancet" if idx % 2 == 0 else "jewel_rose"
            st_e = "jewel_rose" if idx % 2 == 0 else "emerald_lancet"
            self._add_stained_glass_window(
                lit_b, unlit_b, (-hx + 0.11, 3.20, wz), facing="E", width=1.85, height=3.35, style=st_w
            )
            self._add_stained_glass_window(
                lit_b, unlit_b, (hx - 0.11, 3.20, wz), facing="W", width=1.85, height=3.35, style=st_e
            )

        # Two Flanking Stained-Glass Lancets on South Wall beside the Entrance Door
        self._add_stained_glass_window(
            lit_b, unlit_b, (-4.4, 3.10, -hz + 0.11), facing="N", width=1.75, height=3.10, style="jewel_rose"
        )
        self._add_stained_glass_window(
            lit_b, unlit_b, (4.4, 3.10, -hz + 0.11), facing="N", width=1.75, height=3.10, style="emerald_lancet"
        )

        # 3. Carved Oak Sanctuary Pews
        for px, pz, hw, hd in self.data.pews:
            self._box(lit_b, (px, 0.44, pz), (hw * 2.0 + 0.06, 0.12, hd * 1.8 + 0.04), oak_mid)
            self._box(lit_b, (px, 0.84, pz - hd * 0.78), (hw * 2.0, 0.66, 0.12), oak_dark)
            self._box(lit_b, (px - hw + 0.12, 0.38, pz), (0.16, 0.76, hd * 1.8), oak_dark)
            self._box(lit_b, (px + hw - 0.12, 0.38, pz), (0.16, 0.76, hd * 1.8), oak_dark)

        # 4. White Marble Sanctuary Altar with Blue Cloth, Golden Cross & Candelabra
        ax, az = TEMPLE_ALTAR_POS
        self._box(lit_b, (ax, 0.11, az), (4.8, 0.22, 2.4), stone_mid)
        self._box(lit_b, (ax, 0.68, az), (3.0, 1.02, 1.15), sanctuary_white)
        self._box(lit_b, (ax, 1.22, az), (3.25, 0.12, 1.30), stone_light)
        self._box(lit_b, (ax, 0.72, az - 0.60), (1.40, 0.86, 0.06), sanctuary_blue)
        self._box(lit_b, (ax, 0.78, az - 0.64), (0.14, 0.52, 0.04), gold)
        self._box(lit_b, (ax, 0.84, az - 0.64), (0.38, 0.14, 0.04), gold)
        # Flanking altar votive candle clusters (varied 2-to-4 melty tapers on golden dishes)
        for idx, (cx_c, var_name, yaw_c) in enumerate(
            (
                (-1.28, "duo_tall", 18.0),
                (-0.84, "quartet_altar", -12.0),
                (0.84, "quartet_altar", 142.0),
                (1.28, "duo_tall", -24.0),
            )
        ):
            add_votive_candle_cluster(
                lit_b,
                unlit_b,
                (ax + cx_c, 1.28, az),
                variant=var_name,
                scale=1.08,
                yaw_deg=yaw_c,
                dish_rgb=(176, 144, 62),
                cup_rgb=(204, 168, 72),
                flame_specs_out=self._candle_flame_specs,
                phase_seed=idx * 2.1,
            )

        # 4b. Polychrome Orthodox Sanctuary Statues along the North Back Wall behind & flanking the Altar/Lectern
        for sx, sz, v_name, p_name, syaw in self.data.statues:
            add_orthodox_statue(
                lit_b,
                unlit_b,
                (sx, 0.026, sz),
                variant=v_name,
                palette=p_name,
                scale=1.02,
                yaw_deg=syaw,
                weathered=False,
            )

        # 5. Hanging Sanctuary Chandeliers
        for chz in (-6.0, 0.0, 6.0):
            self._box(lit_b, (0.0, cy - 0.72, chz), (0.08, 1.05, 0.08), gold)
            self._box(lit_b, (0.0, cy - 1.22, chz), (1.65, 0.10, 0.14), gold)
            self._box(lit_b, (0.0, cy - 1.22, chz), (0.14, 0.10, 1.65), gold)
            for cx_o, cz_o in ((-0.72, 0.0), (0.72, 0.0), (0.0, -0.72), (0.0, 0.72)):
                self._box(unlit_b, (cx_o, cy - 1.04, chz + cz_o), (0.14, 0.20, 0.14), candle_glow, emissive=True)

    def _add_stained_glass_window(
        self,
        lit_b: Entity,
        unlit_b: Entity,
        pos: tuple[float, float, float],
        facing: str,
        width: float,
        height: float,
        style: str = "grand_mosaic",
    ) -> None:
        """Build a leaded arched stained-glass window batched into lit_b & unlit_b (0 extra draw calls)."""
        cx, cy, cz = pos
        if facing == "S":
            ux, uz, nx, nz = 1.0, 0.0, 0.0, -1.0
        elif facing == "N":
            ux, uz, nx, nz = -1.0, 0.0, 0.0, 1.0
        elif facing == "E":
            ux, uz, nx, nz = 0.0, -1.0, 1.0, 0.0
        else:  # "W"
            ux, uz, nx, nz = 0.0, 1.0, -1.0, 0.0

        def _wbox(bucket: Entity, u: float, y: float, d: float, su: float, sy: float, sd: float, rgb: tuple[int, int, int], emissive: bool = False) -> None:
            wx = cx + u * ux + d * nx
            wz = cz + u * uz + d * nz
            sx = su if abs(ux) > 0.5 else sd
            sz = su if abs(uz) > 0.5 else sd
            self._box(bucket, (wx, cy + y, wz), (sx, sy, sz), rgb, emissive=emissive)

        stone_frame = (98, 104, 118)
        lead_dark = (28, 30, 38)

        # Outer stone lancet frame + stepped Gothic arch cap + sill
        _wbox(lit_b, 0.0, -height * 0.5 - 0.08, 0.06, width + 0.36, 0.18, 0.24, stone_frame)
        _wbox(lit_b, -width * 0.5 - 0.09, 0.0, 0.04, 0.18, height + 0.12, 0.20, stone_frame)
        _wbox(lit_b, width * 0.5 + 0.09, 0.0, 0.04, 0.18, height + 0.12, 0.20, stone_frame)
        _wbox(lit_b, 0.0, height * 0.5 + 0.08, 0.04, width + 0.28, 0.18, 0.20, stone_frame)
        _wbox(lit_b, 0.0, height * 0.5 + 0.26, 0.04, width * 0.72, 0.20, 0.20, stone_frame)
        _wbox(lit_b, 0.0, height * 0.5 + 0.42, 0.04, width * 0.38, 0.16, 0.20, stone_frame)

        # Dark lead backing pane behind all glowing glass tiles
        _wbox(lit_b, 0.0, 0.0, 0.01, width + 0.02, height + 0.02, 0.04, lead_dark)

        # Color palettes per stained-glass style
        if style == "grand_mosaic":
            cols, rows = 7, 9
            border_c = ((38, 92, 206), (48, 152, 218), (34, 134, 174))
            inner_top = ((248, 194, 62), (236, 98, 42), (218, 48, 58), (252, 224, 118))
            inner_bot = ((156, 52, 168), (196, 44, 96), (56, 178, 224), (242, 154, 54))
        elif style == "emerald_lancet":
            cols, rows = 5, 8
            border_c = ((236, 188, 74), (238, 226, 194), (214, 154, 58))
            inner_top = ((76, 198, 72), (118, 224, 88), (52, 168, 62), (156, 236, 114))
            inner_bot = ((196, 48, 74), (58, 192, 92), (228, 168, 56), (178, 58, 86))
        else:  # "jewel_rose"
            cols, rows = 5, 8
            border_c = ((42, 84, 196), (218, 52, 64), (246, 192, 62))
            inner_top = ((228, 54, 66), (250, 198, 68), (52, 174, 234), (72, 204, 108))
            inner_bot = ((56, 118, 224), (218, 62, 128), (244, 172, 58), (64, 196, 124))

        tile_w = width / cols
        tile_h = height / rows
        gap = 0.036
        mid_c = cols // 2
        mid_r = rows // 2

        for r in range(rows):
            for c in range(cols):
                u = -width * 0.5 + (c + 0.5) * tile_w
                y = -height * 0.5 + (r + 0.5) * tile_h
                is_border = (c == 0 or c == cols - 1 or r == 0 or r == rows - 1)
                if style == "grand_mosaic" and (c == mid_c and 2 <= r <= 6 or r == mid_r + 1 and 2 <= c <= cols - 3):
                    # Radiant white-gold sanctuary cross motif at the center of the grand altar window
                    rgb = (255, 242, 196) if (c == mid_c and r == mid_r + 1) else (252, 214, 106)
                elif is_border:
                    rgb = border_c[(r + c) % len(border_c)]
                elif style == "emerald_lancet" and r <= 1:
                    rgb = inner_bot[(r * 3 + c) % len(inner_bot)]
                elif r >= rows // 2:
                    rgb = inner_top[(r * 2 + c * 3) % len(inner_top)]
                else:
                    rgb = inner_bot[(r * 3 + c * 2) % len(inner_bot)]
                _wbox(unlit_b, u, y, 0.045, max(0.06, tile_w - gap), max(0.06, tile_h - gap), 0.03, rgb, emissive=True)

        # Prominent dark wrought-iron cross mullions framing the glass mosaic (proud in front of glass panes)
        _wbox(lit_b, 0.0, 0.0, 0.088, 0.06, height, 0.03, lead_dark)
        _wbox(lit_b, 0.0, height * 0.14, 0.088, width, 0.06, 0.03, lead_dark)
        _wbox(lit_b, 0.0, -height * 0.22, 0.088, width, 0.06, 0.03, lead_dark)

    def _build_stained_glass_sun_pools(self) -> None:
        """Translucent rainbow stained-glass light pools cast across the nave floor during daytime (05:00-18:00)."""
        self._sun_pools_root = Entity(parent=self.root)
        pools = (
            # Soft jewel-toned rays cast inward from West & East stained-glass lancets
            (-4.2, -6.3, 3.8, 1.5, (86, 214, 96)),
            (-4.2, -2.1, 3.8, 1.5, (238, 118, 92)),
            (-4.2, 2.1, 3.8, 1.5, (92, 178, 248)),
            (4.2, -6.3, 3.8, 1.5, (244, 174, 72)),
            (4.2, -2.1, 3.8, 1.5, (92, 212, 108)),
            (4.2, 2.1, 3.8, 1.5, (198, 96, 214)),
            # Warm golden-ruby glow in front of the Grand North Altar window
            (0.0, 5.2, 3.4, 2.2, (252, 198, 92)),
        )
        for px, pz, sw, sd, rgb in pools:
            Entity(
                parent=self._sun_pools_root,
                model="cube",
                position=(px, 0.056, pz),
                scale=(sw, 0.008, sd),
                color=color.rgba32(rgb[0], rgb[1], rgb[2], 52),
                shader=unlit_shader,
                unlit=True,
            )

    def update(self, time_s: float, time_of_day: float = 12.0, show_ui: bool = True) -> None:
        h = time_of_day % 24.0
        is_day = 5.0 <= h < 18.0
        self._sun_pools_root.enabled = is_day

        animate_candle_flames(self._candle_flames, time_s)
        for nv in self._npc_visuals:
            nv.update(time_s, show_ui=show_ui)

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.ui_root.enabled = active
        if not active:
            for nv in self._npc_visuals:
                nv.set_ui_enabled(False)

    def destroy(self) -> None:
        """Destroy the temple 3D root and NPC plates on camera.ui."""
        for nv in self._npc_visuals:  # plates are world-space entities, not children of ui_root: free them explicitly
            nv.destroy_all()
        self._npc_visuals.clear()
        self._candle_flames.clear()
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.root is not None:
            destroy(self.root)
            self.root = None
