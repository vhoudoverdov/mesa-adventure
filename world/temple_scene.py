"""Batched 3D Ursina interior scene for Crownwatch Temple (2 draw calls total, locked 60 FPS)."""
from __future__ import annotations

import math

from ursina import Entity, camera, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world.candle_props import (
    FlameSpec,
    add_votive_candle_cluster,
    animate_candle_flames,
    spawn_candle_flames,
)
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
    bucket.combine(auto_destroy=True)
    bucket.shader = unlit_shader if emissive else lit_with_shadows_shader
    bucket.unlit = emissive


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

        # Tall Arched Grand Stained-Glass Window on North Wall behind the Altar (ruby, amber, sapphire & amethyst mosaic)
        self._add_stained_glass_window(
            lit_b, unlit_b, (0.0, 3.25, hz - 0.08), facing="S", width=3.5, height=4.0, style="grand_mosaic"
        )

        # Six Tall Gothic Stained-Glass Lancet Windows along West & East Nave Walls (alternating emerald & jewel rose!)
        for idx, wz in enumerate((-6.3, -2.1, 2.1)):
            st_w = "emerald_lancet" if idx % 2 == 0 else "jewel_rose"
            st_e = "jewel_rose" if idx % 2 == 0 else "emerald_lancet"
            self._add_stained_glass_window(
                lit_b, unlit_b, (-hx + 0.08, 3.20, wz), facing="E", width=1.85, height=3.35, style=st_w
            )
            self._add_stained_glass_window(
                lit_b, unlit_b, (hx - 0.08, 3.20, wz), facing="W", width=1.85, height=3.35, style=st_e
            )

        # Two Flanking Stained-Glass Lancets on South Wall beside the Entrance Door
        self._add_stained_glass_window(
            lit_b, unlit_b, (-4.4, 3.10, -hz + 0.08), facing="N", width=1.75, height=3.10, style="jewel_rose"
        )
        self._add_stained_glass_window(
            lit_b, unlit_b, (4.4, 3.10, -hz + 0.08), facing="N", width=1.75, height=3.10, style="emerald_lancet"
        )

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
                (sx, 0.02, sz),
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

        # Prominent dark wrought-iron cross mullions framing the glass mosaic
        _wbox(lit_b, 0.0, 0.0, 0.07, 0.06, height, 0.04, lead_dark)
        _wbox(lit_b, 0.0, height * 0.14, 0.07, width, 0.06, 0.04, lead_dark)
        _wbox(lit_b, 0.0, -height * 0.22, 0.07, width, 0.06, 0.04, lead_dark)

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
