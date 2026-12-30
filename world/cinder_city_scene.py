"""Chunked, batched 3D Ursina outdoor scene for Old Cinderstead — The Cursed Ward.

Built lazily by `ZoneSpec.scene_factory` when the player steps into Malachi & Silas's occult ritual
circle, and destroyed cleanly on exit (`unload_on_exit=True`). Static streets, stairs, canal banks,
staggered-textured see-inside Mordheim ruins (with broken doorways, framed shuttered windows,
interior stairsets, smoldering ember beds, leaning brick chimneys, and exposed charred rafters),
the ruined Gothic Belfry, and the Comet Basilica are spatially bucketed into 44u chunks and merged
into lit + emissive GPU meshes so offscreen districts frustum-cull cleanly.
"""
from __future__ import annotations

import math
import random

from ursina import Entity, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.candle_props import FlameSpec, animate_candle_flames, spawn_candle_flames
from world.cinder_city_data import (
    BASILICA_Y,
    BRIDGE_Y,
    BUILDING_SPECS,
    CANAL_WATER_Y,
    CITY_NORTH_RITUAL_POS,
    CITY_SOUTH_RITUAL_POS,
    COMMONS_Y,
    LOFT_HEIGHT,
    SOUTH_GATE_HALF_X,
    SOUTH_GATE_Z,
    STREET_LANTERN_SPOTS,
    STREET_Y,
    CinderCityWorldData,
)
from world.cinder_city_dressing import CityLife, build_static
from world.mesh_utils import batch_static_bucket

RGB = tuple[int, int, int]

# --- Authentic Cinderstead / Mordheim Palette (matched to overworld_scene._build_cinderstead_town) --------
COBBLE_DARK: RGB = (54, 52, 50)
COBBLE_MID: RGB = (74, 68, 64)
COBBLE_LIGHT: RGB = (92, 84, 78)
PLINTH_CORE: RGB = (56, 46, 38)
PLINTH_STONE: RGB = (88, 72, 58)
RUIN_CORE: RGB = (60, 42, 30)
RUIN_BROWN: RGB = (112, 80, 54)
RUIN_INTERIOR: RGB = (96, 68, 46)
RUIN_UPPER: RGB = (102, 74, 48)
RUIN_FLOOR: RGB = (72, 52, 36)
CHIMNEY_CORE: RGB = (58, 44, 34)
CHIMNEY_BRICK: RGB = (110, 74, 50)
CATHEDRAL_CORE: RGB = (50, 48, 54)
CATHEDRAL_STONE: RGB = (84, 80, 86)
CATHEDRAL_DARK: RGB = (56, 54, 60)
CHAR_TIMBER: RGB = (48, 32, 22)
ROOF_SLATE: RGB = (54, 52, 60)
IRON_DARK: RGB = (38, 40, 46)
BRONZE_BELL: RGB = (144, 118, 66)
EMBER_GLOW: RGB = (232, 74, 22)
WYRD_CORE: RGB = (86, 224, 78)
WYRD_BRIGHT: RGB = (142, 255, 104)
WYRD_WATER: RGB = (28, 92, 52)
WYRD_FOAM: RGB = (92, 224, 108)
RITUAL_CHALK: RGB = (186, 246, 168)

CHUNK_SIZE: float = 44.0


def _jitter(rgb: RGB, rng: random.Random, amt: int = 8) -> RGB:
    d = rng.randint(-amt, amt)
    return (max(0, min(255, rgb[0] + d)), max(0, min(255, rgb[1] + d)), max(0, min(255, rgb[2] + d)))


def _rot_y_xz(lx: float, lz: float, yaw_deg: float) -> tuple[float, float]:
    """Transform local (lx, lz) into world offset for Ursina `rotation_y = yaw_deg`."""
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    return (lx * c + lz * s, -lx * s + lz * c)


class CinderCityScene:
    """Outdoor Cursed City dungeon: 6 interconnected Mordheim districts, open ruins, canal, belfry, and Basilica."""

    def __init__(self, data: CinderCityWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self._rng = random.Random(7331)
        self._flame_specs: list[FlameSpec] = []
        self._chunk_lit: dict[tuple[int, int], Entity] = {}
        self._chunk_glow: dict[tuple[int, int], Entity] = {}
        self._floaters: list[tuple[Entity, float, float, float]] = []  # (ent, base_y, amp, phase)
        self._ore_entities: dict[str, Entity] = {}
        self._gate_leaves: list[tuple[float, Entity]] = []

        self._build_ground_and_stairs()
        self._build_wyrd_canal()
        self._build_buildings()
        self._build_district_obstacles_and_props()
        self._build_street_lanterns()
        self._build_ritual_circles()
        self._build_floating_comet_debris()
        self._build_ore_deposits()
        build_static(self)

        for bucket in self._chunk_lit.values():
            batch_static_bucket(bucket, emissive=False, name="cinder_city_lit")
        for bucket in self._chunk_glow.values():
            batch_static_bucket(bucket, emissive=True, name="cinder_city_glow")

        self._flames = spawn_candle_flames(self.root, self._flame_specs)
        self.life = CityLife(self)

    # ---- spatial chunk bucket & staggered surface texture helpers ------------------------------------------
    def _bucket(self, x: float, z: float, *, emissive: bool = False) -> Entity:
        key = (int(math.floor(x / CHUNK_SIZE)), int(math.floor(z / CHUNK_SIZE)))
        table = self._chunk_glow if emissive else self._chunk_lit
        ent = table.get(key)
        if ent is None:
            ent = Entity(parent=self.root)
            table[key] = ent
        return ent

    def _box(
        self,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: RGB,
        *,
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
        parent: Entity | None = None,
    ) -> Entity:
        p = parent if parent is not None else self._bucket(pos[0], pos[2], emissive=emissive)
        return Entity(
            parent=p,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
        )

    def _add_staggered_wall_panel(
        self,
        piv: Entity,
        *,
        axis: str,
        wall_plane: float,
        out_s: float,
        u0: float,
        u1: float,
        y0: float,
        y1: float,
        n_rows: int,
        n_cols: int,
        base_rgb: RGB,
        seed_tag: int = 0,
        gap_u: float = 0.026,
        gap_y: float = 0.024,
        d_out_std: float = 0.022,
        d_out_boss: float = 0.034,
        tone_spread: int = 12,
    ) -> None:
        """Emit running-bond half-tile staggered masonry, brickwork, or timber planking with zero Z-fighting."""
        if n_rows <= 0 or n_cols <= 0 or (y1 - y0) <= gap_y or (u1 - u0) <= 0.14:
            return

        def _shift(d: int) -> RGB:
            return (
                max(16, min(248, base_rgb[0] + d)),
                max(16, min(248, base_rgb[1] + int(round(d * 0.92)))),
                max(16, min(248, base_rgb[2] + int(round(d * 0.84)))),
            )

        shades = (base_rgb, _shift(tone_spread), _shift(-tone_spread), _shift(max(4, tone_spread // 2)))
        row_pitch = (y1 - y0) / float(n_rows)
        blk_h = max(0.06, row_pitch - gap_y)
        span_u = u1 - u0
        eff_cols = max(1, min(n_cols, int(max(1.0, round(span_u / 0.30)))))
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            is_odd = (r % 2 == 1)
            weights = ([0.5] + [1.0] * (eff_cols - 1) + [0.5]) if (is_odd and eff_cols > 1) else ([1.0] * eff_cols)
            pitch_u = span_u / float(eff_cols)
            u_cur = u0
            prev_sh = -1
            for c_idx, w_col in enumerate(weights):
                seg_w = w_col * pitch_u
                blk_u = max(0.065, seg_w - gap_u)
                uc = u_cur + 0.5 * seg_w
                u_cur += seg_w
                sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
                if c_idx > 0 and sh_idx == prev_sh:
                    sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                prev_sh = sh_idx
                bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 2)
                d_in = 0.018 if bossed else 0.012
                d_out = d_out_boss if bossed else d_out_std
                thick = d_in + d_out
                nc = wall_plane + out_s * (0.5 * (d_out - d_in))
                if axis == "z":
                    self._box((uc, yc, nc), (blk_u, blk_h, thick), shades[sh_idx], parent=piv)
                else:
                    self._box((nc, yc, uc), (thick, blk_h, blk_u), shades[sh_idx], parent=piv)

    def _add_ashlar_block(
        self,
        cx: float,
        cy: float,
        cz: float,
        wx: float,
        wy: float,
        dz: float,
        *,
        core_rgb: RGB,
        face_rgb: RGB,
        n_rows: int = 3,
        n_cols_x: int = 3,
        n_cols_z: int = 3,
        seed_tag: int = 100,
        parent: Entity | None = None,
    ) -> None:
        """Emit a stone block with a recessed mortar core and staggered running-bond ashlar on all 4 vertical faces."""
        piv = parent if parent is not None else self._bucket(cx, cz, emissive=False)
        self._box((cx, cy, cz), (wx, wy, dz), core_rgb, parent=piv)
        y0 = cy - wy * 0.5 + 0.04
        y1 = cy + wy * 0.5 - 0.04
        for s in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=cz + s * (dz * 0.5), out_s=s,
                u0=cx - wx * 0.5 + 0.04, u1=cx + wx * 0.5 - 0.04, y0=y0, y1=y1,
                n_rows=n_rows, n_cols=n_cols_x, base_rgb=face_rgb, seed_tag=seed_tag + (0 if s < 0 else 1),
            )
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=cx + s * (wx * 0.5), out_s=s,
                u0=cz - dz * 0.5 + 0.04, u1=cz + dz * 0.5 - 0.04, y0=y0, y1=y1,
                n_rows=n_rows, n_cols=n_cols_z, base_rgb=face_rgb, seed_tag=seed_tag + (2 if s < 0 else 3),
            )

    def _add_window_frame(
        self,
        piv: Entity,
        piv_g: Entity,
        *,
        axis: str,
        wall_plane: float,
        out_s: float,
        u: float,
        y: float,
        w: float = 0.96,
        h: float = 1.12,
        broken_shutter: bool = True,
        wyrd_glint: bool = False,
    ) -> None:
        """Emit a framed, weathered wooden window with sill, muntin cross, and crooked hanging shutter."""
        # Dark recessed interior opening sits +0.036u proud of wall_plane (clears staggered panels cleanly)
        d_open = wall_plane + out_s * 0.044
        d_frame = wall_plane + out_s * 0.068
        d_shutter = wall_plane + out_s * 0.088
        if axis == "z":
            self._box((u, y, d_open), (w, h, 0.022), (24, 20, 18), parent=piv)
            if wyrd_glint:
                self._box((u, y - 0.10, d_open + out_s * 0.016), (w * 0.56, h * 0.48, 0.014), WYRD_CORE, emissive=True, parent=piv_g)
            # Sill & lintel + side jambs + muntin cross
            self._box((u, y - h * 0.5 - 0.06, d_frame), (w + 0.24, 0.12, 0.056), CHAR_TIMBER, parent=piv)
            self._box((u, y + h * 0.5 + 0.05, d_frame), (w + 0.20, 0.10, 0.048), CHAR_TIMBER, parent=piv)
            for s in (-1.0, 1.0):
                self._box((u + s * (w * 0.5 + 0.05), y, d_frame), (0.10, h, 0.046), CHAR_TIMBER, parent=piv)
            self._box((u, y, d_frame), (0.06, h - 0.04, 0.030), CHAR_TIMBER, parent=piv)
            self._box((u, y + 0.06, d_frame), (w - 0.04, 0.06, 0.030), CHAR_TIMBER, parent=piv)
            # Crooked hanging wooden shutter on one side
            if broken_shutter:
                self._box((u + w * 0.5 + 0.28, y - 0.06, d_shutter), (0.38, h * 0.92, 0.032), (82, 56, 36), rot=(0.0, 0.0, -11.0), parent=piv)
        else:
            self._box((d_open, y, u), (0.022, h, w), (24, 20, 18), parent=piv)
            if wyrd_glint:
                self._box((d_open + out_s * 0.016, y - 0.10, u), (0.014, h * 0.48, w * 0.56), WYRD_CORE, emissive=True, parent=piv_g)
            self._box((d_frame, y - h * 0.5 - 0.06, u), (0.056, 0.12, w + 0.24), CHAR_TIMBER, parent=piv)
            self._box((d_frame, y + h * 0.5 + 0.05, u), (0.048, 0.10, w + 0.20), CHAR_TIMBER, parent=piv)
            for s in (-1.0, 1.0):
                self._box((d_frame, y, u + s * (w * 0.5 + 0.05)), (0.046, h, 0.10), CHAR_TIMBER, parent=piv)
            self._box((d_frame, y, u), (0.030, h - 0.04, 0.06), CHAR_TIMBER, parent=piv)
            self._box((d_frame, y + 0.06, u), (0.030, 0.06, w - 0.04), CHAR_TIMBER, parent=piv)
            if broken_shutter:
                self._box((d_shutter, y - 0.06, u + w * 0.5 + 0.28), (0.032, h * 0.92, 0.38), (82, 56, 36), rot=(11.0, 0.0, 0.0), parent=piv)

    # ---- 1. Streets, plazas, stairs & surrounding ash-ground skirt -----------------------------------------
    def _build_ground_and_stairs(self) -> None:
        # Deep dark ash-earth apron beneath the entire city so no void ever peeks between buildings
        self._box((4.0, -2.6, 54.0), (168.0, 1.2, 188.0), (34, 30, 28))

        for r_idx, rect in enumerate(self.data.walk_rects):
            if rect.is_leap_loft:
                # Second-story Leap lofts have their own timber plank decks & joists inside `_build_mordheim_house`
                continue
            cx = 0.5 * (rect.min_x + rect.max_x)
            cz = 0.5 * (rect.min_z + rect.max_z)
            w = rect.max_x - rect.min_x
            d = rect.max_z - rect.min_z

            if not rect.ramp_axis or rect.y1 is None:
                top_y = rect.y0
                base_y = -2.0
                if rect.district == "canal_bridge":
                    # Bridge span (`x in [33, 43]`) gets parapets & bollards OUTSIDE walkable bounds so players never clip them!
                    if abs(rect.y0 - BRIDGE_Y) < 0.05:
                        self._box((cx, top_y - 0.28, cz), (w + 1.04, 0.56, d), COBBLE_DARK)
                        n_bz = max(2, int(d // 1.9))
                        n_bx = max(2, int(w // 2.2))
                        bx0, bx1 = rect.min_x + 0.15, rect.max_x - 0.15
                        cw_b = (bx1 - bx0) / n_bx
                        cd_b = (d - 0.20) / n_bz
                        for iz in range(n_bz):
                            stag = 0.22 * cw_b if (iz % 2 == 1) else -0.10 * cw_b
                            for ix in range(n_bx):
                                px = bx0 + (ix + 0.5) * cw_b + stag
                                pz = rect.min_z + 0.10 + (iz + 0.5) * cd_b
                                pw = min(cw_b - 0.08, 1.95)
                                if px - pw * 0.5 < bx0 or px + pw * 0.5 > bx1:
                                    continue
                                proud = 0.026 if ((ix + iz) % 3 == 0) else 0.018
                                self._box((px, top_y + proud * 0.5, pz), (pw, proud, cd_b - 0.08), _jitter(COBBLE_MID, self._rng, 8))
                        for p_side, sx in enumerate((rect.min_x - 0.26, rect.max_x + 0.26)):
                            self._add_ashlar_block(
                                sx, top_y + 0.50, cz, 0.48, 1.00, d - 0.20,
                                core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_STONE,
                                n_rows=2, n_cols_x=1, n_cols_z=max(3, int(d // 1.8)),
                                seed_tag=310 + r_idx * 10 + p_side * 4,
                            )
                            self._box((sx, top_y + 1.06, cz), (0.62, 0.12, d - 0.10), COBBLE_LIGHT)
                            for ez in (rect.min_z + 0.24, rect.max_z - 0.24):
                                self._box((sx, top_y + 0.68, ez), (0.66, 1.36, 0.66), CATHEDRAL_DARK)
                                self._box((sx, top_y + 1.42, ez), (0.76, 0.12, 0.76), COBBLE_LIGHT)
                        continue
                h = top_y - base_y
                slab_rgb = CATHEDRAL_CORE if rect.district == "cathedral_plaza" else COBBLE_DARK
                self._box((cx, base_y + h * 0.5, cz), (w, h, d), slab_rgb)

                # Dense running-bond staggered flagstone / cobblestone pavers (+0.016u / +0.026u proud)
                step_u = 3.2
                nx = max(1, int(w // step_u))
                nz = max(1, int(d // step_u))
                cell_x = w / nx
                cell_z = d / nz
                base_paver = (96, 92, 98) if rect.district == "cathedral_plaza" else COBBLE_MID
                for iz in range(nz):
                    stagger = 0.30 * cell_x if (iz % 2 == 1) else -0.14 * cell_x
                    for ix in range(nx):
                        if ((ix * 7 + iz * 5 + r_idx) % 6) == 0:
                            continue
                        px = rect.min_x + (ix + 0.5) * cell_x + stagger
                        pz = rect.min_z + (iz + 0.5) * cell_z
                        pw = min(2.85, cell_x * 0.84)
                        pd = min(2.85, cell_z * 0.84)
                        if px - pw * 0.5 < rect.min_x + 0.10 or px + pw * 0.5 > rect.max_x - 0.10:
                            continue
                        proud = 0.026 if ((ix + iz) % 4 == 0) else 0.016
                        self._box(
                            (px, top_y + proud * 0.5, pz),
                            (pw, proud, pd),
                            _jitter(base_paver, self._rng, 9),
                        )
            else:
                # Textured stone stair treads with proud cut-stone nosings & low flanking curb rails
                n_steps = 8
                for i in range(n_steps):
                    t0 = i / n_steps
                    t1 = (i + 1) / n_steps
                    tm = 0.5 * (t0 + t1)
                    step_y = rect.y0 + (rect.y1 - rect.y0) * tm
                    h = step_y - (-2.0)
                    if rect.ramp_axis == "z":
                        sz_c = rect.a0 + (rect.a1 - rect.a0) * tm
                        sd = abs(rect.a1 - rect.a0) / n_steps + 0.04
                        self._box((cx, -2.0 + h * 0.5, sz_c), (w - 0.12, h, sd), _jitter(COBBLE_MID, self._rng, 6))
                        # Proud lighter stone tread nosing lip
                        self._box((cx, step_y + 0.016, sz_c), (w - 0.36, 0.032, sd * 0.86), _jitter(COBBLE_LIGHT, self._rng, 7))
                    else:
                        sx_c = rect.a0 + (rect.a1 - rect.a0) * tm
                        sw = abs(rect.a1 - rect.a0) / n_steps + 0.04
                        self._box((sx_c, -2.0 + h * 0.5, cz), (sw, h, d - 0.12), _jitter(COBBLE_MID, self._rng, 6))
                        self._box((sx_c, step_y + 0.016, cz), (sw * 0.86, 0.032, d - 0.36), _jitter(COBBLE_LIGHT, self._rng, 7))
                # Flanking stone curbs placed cleanly OUTSIDE walkable edges (never clipping into the path)
                mid_y = 0.5 * (rect.y0 + rect.y1)
                if rect.ramp_axis == "z":
                    # Leave west edge open on the south bridge ramp where East Street meets it
                    curb_xs = (rect.max_x + 0.22,) if (rect.district == "canal_bridge" and rect.min_z < 50.0) else (rect.min_x - 0.22, rect.max_x + 0.22)
                    for sx_c in curb_xs:
                        self._box((sx_c, mid_y + 0.22, cz), (0.40, 0.65, d), CATHEDRAL_DARK)
                else:
                    for sz_c in (rect.min_z - 0.22, rect.max_z + 0.22):
                        self._box((cx, mid_y + 0.22, sz_c), (w, 0.65, 0.40), CATHEDRAL_DARK)

    # ---- 2. Sunken Wyrd-Canal under the east causeway bridge -----------------------------------------------
    def _build_wyrd_canal(self) -> None:
        tide = self.data.snapshot.tide
        if tide != "low":  # at low tide `cinder_city_dressing` shows the bed instead
            water_y = CANAL_WATER_Y + (0.75 if tide == "high" else 0.0)
            self._box((43.0, water_y, 56.0), (38.0, 0.16, 10.6), WYRD_CORE if tide == "high" else WYRD_WATER, emissive=True)
        for rx, rz, rw in ((28.0, 54.5, 4.2), (35.5, 58.0, 3.6), (48.0, 57.2, 5.5), (55.0, 53.8, 3.8)):
            if tide != "low":
                self._box((rx, water_y + 0.09, rz), (rw, 0.04, 1.1), WYRD_FOAM, emissive=True)
        # Textured ashlar canal quay walls & coping caps
        for q_i, qx in enumerate((23.6, 62.2)):
            self._add_ashlar_block(
                qx, -0.7, 56.0, 0.80, 2.2, 11.4,
                core_rgb=PLINTH_CORE, face_rgb=PLINTH_STONE,
                n_rows=3, n_cols_x=1, n_cols_z=8, seed_tag=350 + q_i * 4,
            )
            self._box((qx, 0.46, 56.0), (0.96, 0.12, 11.6), COBBLE_LIGHT)

    # ---- 3. Authentic Cinderstead See-Inside Ruined Houses, Belfry & Comet Basilica ------------------------
    def _build_buildings(self) -> None:
        for idx, (cx, cz, wx, dz, by, yaw, tiers, variant, burning, is_alcove, has_loft) in enumerate(BUILDING_SPECS):
            if variant == 4:
                self._build_belfry_tower(cx, cz, wx, dz, by)
            elif variant == 5:
                self._build_cathedral_ruin(cx, cz, wx, dz, by, idx, burning=burning)
            else:
                self._build_mordheim_house(
                    cx, cz, wx, dz, by, yaw, tiers, variant, idx,
                    burning=burning, is_alcove=is_alcove, has_loft=has_loft,
                )

    def _build_mordheim_house(
        self,
        cx: float,
        cz: float,
        hw: float,
        hd: float,
        by: float,
        yaw: float,
        tiers: int,
        variant: int,
        idx: int,
        *,
        burning: bool = False,
        is_alcove: bool = False,
        has_loft: bool = False,
    ) -> None:
        """Build an open, see-inside Cinderstead Mordheim ruined house matching overworld_scene's texture style.

        Features staggered ashlar stone plinths, recessed-core weathered-brown planked walls (exterior & interior),
        broken street-facing doorway stubs, framed shuttered windows, collapsed interior wooden stairsets,
        exposed charred rafters, leaning staggered russet-brick chimneys, smoldering ember beds, and optional
        second-story timber Leap lofts (`has_loft=True`), their deck LOFT_HEIGHT above the street on
        a full ground floor: taller walls, a framed door, belt beams and no doorstep.
        """
        rng = random.Random(5200 + idx * 31)
        raised = LOFT_HEIGHT - 2.25 if has_loft else 0.0  # extra wall height under a loft deck
        # Non-alcove outer ruins lean gently from the comet blast; walkable alcove & Leap-loft ruins stay level
        tilt_x = 0.0 if (is_alcove or has_loft) else rng.uniform(-2.6, 2.6)
        tilt_z = 0.0 if (is_alcove or has_loft) else rng.uniform(-2.6, 2.6)
        piv = Entity(parent=self._bucket(cx, cz, emissive=False), position=(cx, by, cz), rotation=(tilt_x, yaw, tilt_z))
        piv_g = Entity(parent=self._bucket(cx, cz, emissive=True), position=(cx, by, cz), rotation=(tilt_x, yaw, tilt_z))

        seed_b = 700 + idx * 29
        wall_t = 0.34
        # Ground-floor base height (walkable alcoves sit flush at y=0; non-alcove ruins sit on a raised 0.85u plinth)
        floor_y = 0.02 if is_alcove else 0.85

        # 1. Foundation plinth (non-alcoves get a full staggered ashlar stone plinth + exterior stone entry steps)
        if not is_alcove:
            self._box((0.0, floor_y * 0.5 - 0.30, 0.0), (hw + 0.16, floor_y + 0.60, hd + 0.16), PLINTH_CORE, parent=piv)
            for p_s in (-1.0, 1.0):
                self._add_staggered_wall_panel(
                    piv, axis="z", wall_plane=p_s * (hd * 0.5 + 0.08), out_s=p_s,
                    u0=-(hw * 0.5 + 0.02), u1=(hw * 0.5 + 0.02), y0=0.06, y1=floor_y - 0.05,
                    n_rows=2, n_cols=6, base_rgb=PLINTH_STONE, seed_tag=seed_b + (0 if p_s < 0 else 1),
                )
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=p_s * (hw * 0.5 + 0.08), out_s=p_s,
                    u0=-(hd * 0.5 + 0.02), u1=(hd * 0.5 + 0.02), y0=0.06, y1=floor_y - 0.05,
                    n_rows=2, n_cols=5, base_rgb=PLINTH_STONE, seed_tag=seed_b + (2 if p_s < 0 else 3),
                )
            # Exterior stone stoop stairset leading up to the front (+Z) broken doorway
            for st in range(0 if has_loft else 3):
                sy = 0.14 + st * 0.24
                sz = hd * 0.5 + 0.92 - st * 0.30
                self._box((0.0, sy * 0.5, sz), (2.4 - st * 0.12, sy, 0.34), PLINTH_STONE, parent=piv)
        else:
            # Walkable alcove: weathered dark timber floorboards stepped slightly above street
            for p_i in range(4):
                pz = -hd * 0.34 + p_i * (hd * 0.22)
                self._box((0.0, 0.025, pz), (hw - 0.85, 0.03, hd * 0.18), _jitter(RUIN_FLOOR, rng, 6), parent=piv)

        # 2. Hollow perimeter walls with staggered weathered-brown timber/daub panels (exterior + visible interior)
        h_wall = 2.65 + raised
        wy_c = floor_y + h_wall * 0.5

        # 2a. Back wall (-Z, full width)
        self._box((0.0, wy_c, -hd * 0.5 + wall_t * 0.5), (hw, h_wall, wall_t), RUIN_CORE, parent=piv)
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hd * 0.5, out_s=-1.0,
            u0=-hw * 0.5 + 0.16, u1=hw * 0.5 - 0.16, y0=floor_y + 0.06, y1=floor_y + h_wall - 0.08,
            n_rows=5, n_cols=6, base_rgb=RUIN_BROWN, seed_tag=seed_b + 4,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hd * 0.5 + wall_t, out_s=1.0,
            u0=-hw * 0.5 + 0.42, u1=hw * 0.5 - 0.42, y0=floor_y + 0.06, y1=floor_y + h_wall - 0.08,
            n_rows=5, n_cols=5, base_rgb=RUIN_INTERIOR, seed_tag=seed_b + 5,
        )

        # 2b. Left wall (-X, full depth)
        self._box((-hw * 0.5 + wall_t * 0.5, wy_c, 0.0), (wall_t, h_wall, hd - wall_t * 2.0), RUIN_CORE, parent=piv)
        self._add_staggered_wall_panel(
            piv, axis="x", wall_plane=-hw * 0.5, out_s=-1.0,
            u0=-(hd * 0.5 - 0.40), u1=(hd * 0.5 - 0.40), y0=floor_y + 0.06, y1=floor_y + h_wall - 0.08,
            n_rows=5, n_cols=5, base_rgb=RUIN_BROWN, seed_tag=seed_b + 6,
        )
        self._add_staggered_wall_panel(
            piv, axis="x", wall_plane=-hw * 0.5 + wall_t, out_s=1.0,
            u0=-(hd * 0.5 - 0.44), u1=(hd * 0.5 - 0.44), y0=floor_y + 0.06, y1=floor_y + h_wall - 0.08,
            n_rows=5, n_cols=5, base_rgb=RUIN_INTERIOR, seed_tag=seed_b + 7,
        )
        # Framed shuttered window on the -X exterior wall
        self._add_window_frame(
            piv, piv_g, axis="x", wall_plane=-hw * 0.5, out_s=-1.0,
            u=0.0, y=floor_y + 1.48, broken_shutter=True, wyrd_glint=(variant % 2 == 0),
        )

        # 2c. Right wall (+X, partially blown out toward the front so you can peer straight inside)
        r_len = hd * 0.72
        r_z_c = -hd * 0.5 + wall_t + r_len * 0.5
        r_h = h_wall * 0.78
        self._box((hw * 0.5 - wall_t * 0.5, floor_y + r_h * 0.5, r_z_c), (wall_t, r_h, r_len), RUIN_CORE, parent=piv)
        self._add_staggered_wall_panel(
            piv, axis="x", wall_plane=hw * 0.5, out_s=1.0,
            u0=r_z_c - r_len * 0.46, u1=r_z_c + r_len * 0.46, y0=floor_y + 0.06, y1=floor_y + r_h - 0.08,
            n_rows=4, n_cols=4, base_rgb=RUIN_BROWN, seed_tag=seed_b + 8,
        )
        self._add_staggered_wall_panel(
            piv, axis="x", wall_plane=hw * 0.5 - wall_t, out_s=-1.0,
            u0=r_z_c - r_len * 0.44, u1=r_z_c + r_len * 0.44, y0=floor_y + 0.06, y1=floor_y + r_h - 0.08,
            n_rows=4, n_cols=4, base_rgb=RUIN_INTERIOR, seed_tag=seed_b + 9,
        )
        self._add_window_frame(
            piv, piv_g, axis="x", wall_plane=hw * 0.5, out_s=1.0,
            u=r_z_c, y=floor_y + 1.24, w=0.84, h=0.92, broken_shutter=False, wyrd_glint=(variant == 1),
        )

        # 2d. Street-facing Front wall (+Z): broken into two flanking stubs around a framed open doorway!
        # On `has_loft` houses, keep the front wall below the deck so the 2nd-story deck & chest are wide open.
        door_half = 2.05 if is_alcove else 1.25
        left_w = max(0.9, hw * 0.5 - door_half)
        right_w = max(0.9, hw * 0.5 - door_half)
        # Left front stub
        lx_c = -hw * 0.5 + left_w * 0.5
        lh = (LOFT_HEIGHT - floor_y - 0.14) if has_loft else (h_wall * 0.88)
        self._box((lx_c, floor_y + lh * 0.5, hd * 0.5 - wall_t * 0.5), (left_w, lh, wall_t), RUIN_CORE, parent=piv)
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hd * 0.5, out_s=1.0,
            u0=lx_c - left_w * 0.44, u1=lx_c + left_w * 0.44, y0=floor_y + 0.06, y1=floor_y + lh - 0.08,
            n_rows=3 if has_loft else 4, n_cols=3, base_rgb=RUIN_BROWN, seed_tag=seed_b + 10,
        )
        if left_w >= 2.0 and not has_loft:
            self._add_window_frame(
                piv, piv_g, axis="z", wall_plane=hd * 0.5, out_s=1.0,
                u=lx_c, y=floor_y + 1.38, w=0.88, h=0.96, broken_shutter=True,
            )
        # Right front stub (lower, jagged blast break)
        rx_c = hw * 0.5 - right_w * 0.5
        rh = (LOFT_HEIGHT - floor_y - 0.24) if has_loft else (h_wall * 0.58)
        self._box((rx_c, floor_y + rh * 0.5, hd * 0.5 - wall_t * 0.5), (right_w, rh, wall_t), RUIN_CORE, parent=piv)
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hd * 0.5, out_s=1.0,
            u0=rx_c - right_w * 0.44, u1=rx_c + right_w * 0.44, y0=floor_y + 0.06, y1=floor_y + rh - 0.08,
            n_rows=2 if has_loft else 3, n_cols=3, base_rgb=RUIN_BROWN, seed_tag=seed_b + 11,
        )
        # Timber doorway jambs, crooked lintel beam & half-hinged planked door ajar
        door_h = 2.25
        for ds in (-1.0, 1.0):
            self._box((ds * door_half, floor_y + door_h * 0.5, hd * 0.5 - 0.14), (0.20, door_h, 0.36), CHAR_TIMBER, parent=piv)
        self._box((0.0, floor_y + door_h + 0.12, hd * 0.5 - 0.14), (door_half * 2.0 + 0.52, 0.22, 0.38), CHAR_TIMBER, rot=(0.0, 0.0, -3.5), parent=piv)
        if not is_alcove:
            # Crooked wooden door hanging ajar inward
            self._box((-door_half + 0.46, floor_y + 1.02, hd * 0.5 - 0.62), (0.96, 1.98, 0.10), (88, 60, 38), rot=(0.0, 48.0, -4.0), parent=piv)
        if has_loft:
            # Second-story timber Leap loft floor (top surface exactly at y = LOFT_HEIGHT)
            deck_w = hw - wall_t * 2.0 - 0.12
            deck_d = hd - wall_t * 1.1
            deck_zc = 0.22
            # Supporting charred cross-joists directly beneath the loft planks
            for j_i in range(4):
                jz = -hd * 0.34 + j_i * (hd * 0.26)
                self._box((0.0, LOFT_HEIGHT - 0.22, jz), (deck_w + 0.16, 0.18, 0.20), CHAR_TIMBER, parent=piv)
            # Weathered timber plank deck (staggered planks with slight color jitter, top flush at LOFT_HEIGHT)
            n_planks = 6
            plank_d = (deck_d - 0.12) / n_planks
            for p_i in range(n_planks):
                pz = deck_zc - deck_d * 0.5 + (p_i + 0.5) * plank_d
                # Frontmost plank has a jagged overhanging lip facing the street
                p_w = deck_w - (0.35 if p_i == n_planks - 1 else 0.0)
                self._box((0.0, LOFT_HEIGHT - 0.06, pz), (p_w, 0.12, plank_d - 0.04), _jitter(RUIN_INTERIOR, rng, 10), parent=piv)
            # Broken low side railing stubs framing the exposed 2nd-story balcony
            self._box((-deck_w * 0.5 + 0.10, LOFT_HEIGHT + 0.36, 0.0), (0.14, 0.72, deck_d * 0.68), CHAR_TIMBER, parent=piv)
            self._box((deck_w * 0.5 - 0.10, LOFT_HEIGHT + 0.30, -hd * 0.14), (0.14, 0.60, deck_d * 0.44), CHAR_TIMBER, parent=piv)
            # Belt beams and jutting joist ends mark the upper floor from outside
            self._box((0.0, LOFT_HEIGHT - 0.18, hd * 0.5 + 0.06), (hw + 0.40, 0.26, 0.28), CHAR_TIMBER, parent=piv)
            self._box((hw * 0.5 + 0.06, LOFT_HEIGHT - 0.17, 0.0), (0.28, 0.24, hd + 0.02), CHAR_TIMBER, parent=piv)
            for j_i in range(5):
                self._box((hw * 0.5 + 0.28, LOFT_HEIGHT - 0.16, -hd * 0.40 + j_i * hd * 0.19), (0.34, 0.16, 0.18), (84, 58, 38), parent=piv)

        # 3. Charred oak corner timber posts & belt beams (proud of staggered panels)
        for cx_s in (-1.0, 1.0):
            for cz_s in (-1.0, 1.0):
                post_h = h_wall + 1.25 if (cz_s < 0 or (cx_s < 0 and variant % 2 == 0)) else h_wall * 0.85
                self._box((cx_s * (hw * 0.5 + 0.04), floor_y + post_h * 0.5, cz_s * (hd * 0.5 + 0.04)), (0.24, post_h, 0.24), CHAR_TIMBER, parent=piv)
        self._box((0.0, floor_y + h_wall + 0.08, -hd * 0.5 - 0.04), (hw + 0.32, 0.20, 0.22), CHAR_TIMBER, parent=piv)

        # 4. Half-collapsed upper story gable wall + exposed charred roof rafters (lets isometric camera see inside!)
        if tiers >= 2:
            up_w = hw * 0.64
            up_h = 1.65
            up_x = -hw * 0.16
            self._box((up_x, floor_y + h_wall + 0.20 + up_h * 0.5, -hd * 0.5 + wall_t * 0.5), (up_w, up_h, wall_t), RUIN_CORE, parent=piv)
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=-hd * 0.5, out_s=-1.0,
                u0=up_x - up_w * 0.46, u1=up_x + up_w * 0.46, y0=floor_y + h_wall + 0.24, y1=floor_y + h_wall + 0.18 + up_h - 0.06,
                n_rows=3, n_cols=4, base_rgb=RUIN_UPPER, seed_tag=seed_b + 12,
            )
            self._add_window_frame(
                piv, piv_g, axis="z", wall_plane=-hd * 0.5 + wall_t, out_s=1.0,
                u=up_x, y=floor_y + h_wall + 0.98, w=0.82, h=0.88, broken_shutter=True, wyrd_glint=True,
            )
            # Exposed charred roof rafters spanning partway across the open interior
            for r_i in range(4):
                rx_beam = -hw * 0.38 + r_i * (hw * 0.25)
                rafter_len = hd * (0.86 if r_i < 2 else 0.54)
                self._box((rx_beam, floor_y + h_wall + 1.15, -hd * 0.5 + rafter_len * 0.46), (0.16, 0.18, rafter_len), CHAR_TIMBER, rot=(14.0, 0.0, 0.0), parent=piv)
            # Broken slate roof fragment clinging to the back-left corner
            self._box((-hw * 0.24, floor_y + h_wall + 1.55, -hd * 0.22), (hw * 0.46, 0.16, hd * 0.48), ROOF_SLATE, rot=(14.0, 0.0, -4.0), parent=piv)

        # 5. Interior Details (visible through the open roof & broken doorway!):
        # 5a. Collapsed wooden interior stairset climbing along the back-left wall (on loft houses, stops short!)
        if not has_loft:
            st_x = -hw * 0.34
            for s_i in range(5):
                st_z = -hd * 0.36 + s_i * 0.52
                st_y = floor_y + 0.28 + s_i * 0.40
                self._box((st_x, st_y, st_z), (1.35, 0.12, 0.44), _jitter(RUIN_INTERIOR, rng, 8), parent=piv)
            # Side stair stringer beam
            self._box((st_x + 0.68, floor_y + 1.10, -hd * 0.36 + 1.05), (0.12, 0.24, 2.85), CHAR_TIMBER, rot=(-36.0, 0.0, 0.0), parent=piv)

        # 5b. Leaning staggered russet-brown brick chimney stack + interior stone hearth
        ch_side = -1.0 if variant % 2 == 0 else 1.0
        ch_x = ch_side * (hw * 0.5 + 0.48)
        ch_z = -hd * 0.18
        ch_h = 5.4 + raised
        self._box((ch_x, floor_y + ch_h * 0.5 - 0.4, ch_z), (0.82, ch_h + 0.8, 0.82), CHIMNEY_CORE, parent=piv)
        self._add_staggered_wall_panel(
            piv, axis="x", wall_plane=ch_x + ch_side * 0.41, out_s=ch_side,
            u0=ch_z - 0.36, u1=ch_z + 0.36, y0=floor_y + 0.06, y1=floor_y + ch_h - 0.10,
            n_rows=8, n_cols=2, base_rgb=CHIMNEY_BRICK, seed_tag=seed_b + 14,
        )
        for cz_o in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=ch_z + cz_o * 0.41, out_s=cz_o,
                u0=ch_x - 0.36, u1=ch_x + 0.36, y0=floor_y + 0.06, y1=floor_y + ch_h - 0.10,
                n_rows=8, n_cols=2, base_rgb=CHIMNEY_BRICK, seed_tag=seed_b + (15 if cz_o < 0 else 16),
            )
        self._box((ch_x, floor_y + ch_h + 0.08, ch_z), (0.98, 0.22, 0.98), (48, 38, 32), parent=piv)

        # 5c. Smoldering interior hearth / ember bed & live flickering flames (when burning=True)
        if burning and not has_loft:
            # Place hearth near the back-right corner (keeps center clear for alcove ambushers!)
            ex_l, ez_l = hw * 0.22, -hd * 0.22
            self._box((ex_l, floor_y + 0.06, ez_l), (1.45, 0.12, 1.35), (34, 26, 22), rot=(0.0, 18.0, 0.0), parent=piv)
            self._box((ex_l + 0.16, floor_y + 0.14, ez_l - 0.10), (0.95, 0.12, 0.16), CHAR_TIMBER, rot=(0.0, 28.0, 0.0), parent=piv)
            self._box((ex_l - 0.14, floor_y + 0.14, ez_l + 0.12), (0.86, 0.12, 0.15), (38, 28, 22), rot=(0.0, -34.0, 0.0), parent=piv)
            self._box((ex_l, floor_y + 0.15, ez_l), (0.72, 0.08, 0.64), EMBER_GLOW, rot=(0.0, 12.0, 0.0), emissive=True, parent=piv_g)
            # Transform local ember position to world space for live animated flame
            wx_f, wz_f = _rot_y_xz(ex_l, ez_l, yaw)
            self._flame_specs.append((cx + wx_f, by + floor_y + 0.34, cz + wz_f, 1.35, idx * 1.1))

        # 5d. Scattered fallen brick/timber rubble & glowing Wyrdstone crystal spur erupting from corner
        if not has_loft:
            self._box((hw * 0.32, floor_y + 0.22, hd * 0.24), (0.95, 0.44, 0.72), (62, 50, 42), rot=(0.0, 24.0, 0.0), parent=piv)
            self._box((-ch_side * (hw * 0.40), floor_y + 0.78, hd * 0.34), (0.36, 1.05, 0.36), WYRD_CORE, rot=(12.0, 18.0, -18.0), emissive=True, parent=piv_g)

    def _build_belfry_tower(self, cx: float, cz: float, wx: float, dz: float, by: float) -> None:
        """Iconic half-collapsed Gothic Clocktower / Belfry with staggered ashlar masonry."""
        piv = Entity(parent=self._bucket(cx, cz, emissive=False), position=(cx, by, cz))
        piv_g = Entity(parent=self._bucket(cx, cz, emissive=True), position=(cx, by, cz))
        # Recessed mortar core + staggered ashlar stone courses on all 4 sides
        self._box((0.0, 5.0, 0.0), (wx, 12.0, dz), CATHEDRAL_CORE, parent=piv)
        for s in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=s * (wx * 0.5), out_s=s,
                u0=-(dz * 0.5 - 0.65), u1=(dz * 0.5 - 0.65), y0=0.10, y1=10.8,
                n_rows=10, n_cols=4, base_rgb=CATHEDRAL_STONE, seed_tag=900 + (0 if s < 0 else 1),
            )
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=s * (dz * 0.5), out_s=s,
                u0=-(wx * 0.5 - 0.65), u1=(wx * 0.5 - 0.65), y0=0.10, y1=10.8,
                n_rows=10, n_cols=4, base_rgb=CATHEDRAL_STONE, seed_tag=902 + (0 if s < 0 else 1),
            )
        # Corner buttresses (proud by 0.45u)
        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                self._box((sx * (wx * 0.5 + 0.12), 4.0, sz * (dz * 0.5 + 0.12)), (1.1, 10.0, 1.1), CATHEDRAL_DARK, parent=piv)
        # Open belfry chamber pillars at top (y = 11..15.5)
        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                self._box((sx * (wx * 0.36), 13.2, sz * (dz * 0.36)), (1.1, 4.4, 1.1), CATHEDRAL_STONE, parent=piv)
        # Crooked cracked bronze city bell suspended in the belfry
        self._box((0.0, 13.5, 0.0), (2.2, 2.4, 2.2), BRONZE_BELL, rot=(0.0, 12.0, 14.0), parent=piv)
        # Shattered spire roof cap
        self._box((0.0, 16.0, 0.0), (wx + 0.8, 0.8, dz + 0.8), ROOF_SLATE, rot=(0.0, 0.0, -6.0), parent=piv)
        # Glowing green clockface on the east side facing the Commons
        self._box((wx * 0.5 + 0.10, 9.2, 0.0), (0.12, 2.8, 2.8), WYRD_BRIGHT, emissive=True, parent=piv_g)
        self._box((wx * 0.5 + 0.18, 9.2, 0.0), (0.08, 1.2, 0.18), IRON_DARK, parent=piv)
        self._box((wx * 0.5 + 0.18, 9.6, 0.4), (0.08, 0.18, 0.9), IRON_DARK, parent=piv)

    def _build_cathedral_ruin(
        self, cx: float, cz: float, wx: float, dz: float, by: float, idx: int, *, burning: bool = False
    ) -> None:
        """Broken Gothic cathedral nave walls & buttresses with staggered ashlar stonework."""
        piv = Entity(parent=self._bucket(cx, cz, emissive=False), position=(cx, by, cz))
        piv_g = Entity(parent=self._bucket(cx, cz, emissive=True), position=(cx, by, cz))
        wall_h = 9.5 if idx % 2 == 0 else 8.2
        self._box((0.0, wall_h * 0.5 - 1.0, 0.0), (wx, wall_h + 2.0, dz), CATHEDRAL_CORE, parent=piv)
        if dz > wx:
            for s in (-1.0, 1.0):
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=s * (wx * 0.5), out_s=s,
                    u0=-(dz * 0.5 - 0.5), u1=(dz * 0.5 - 0.5), y0=0.10, y1=wall_h - 0.20,
                    n_rows=8, n_cols=8, base_rgb=CATHEDRAL_STONE, seed_tag=950 + idx * 4 + (0 if s < 0 else 1),
                )
        else:
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=-dz * 0.5, out_s=-1.0,
                u0=-(wx * 0.5 - 0.6), u1=(wx * 0.5 - 0.6), y0=0.10, y1=wall_h - 0.20,
                n_rows=8, n_cols=10, base_rgb=CATHEDRAL_STONE, seed_tag=960 + idx,
            )
        n_ribs = max(2, int(max(wx, dz) // 6.0))
        for i in range(n_ribs):
            t = -0.38 + 0.76 * (i / max(1, n_ribs - 1))
            if dz > wx:
                self._box((0.0, wall_h * 0.5, t * dz), (wx + 0.75, wall_h + 0.6, 1.15), CATHEDRAL_DARK, parent=piv)
                self._box((wx * 0.5 + 0.08, 4.4, t * dz), (0.10, 3.2, 0.72), WYRD_CORE, emissive=True, parent=piv_g)
                self._box((-wx * 0.5 - 0.08, 4.4, t * dz), (0.10, 3.2, 0.72), WYRD_CORE, emissive=True, parent=piv_g)
            else:
                self._box((t * wx, wall_h * 0.5, 0.0), (1.35, wall_h + 0.8, dz + 0.75), CATHEDRAL_DARK, parent=piv)
                self._box((t * wx, 5.2, -dz * 0.5 - 0.08), (1.1, 4.2, 0.10), WYRD_BRIGHT, emissive=True, parent=piv_g)
        if burning:
            self._flame_specs.append((cx, by + wall_h + 0.15, cz, 1.6, idx * 1.4))

    # ---- 4. District obstacles & hero set-pieces -----------------------------------------------------------
    def _build_district_obstacles_and_props(self) -> None:
        # South Gate shattered quarantine barricade (planked timber rampart, spiked braces & ashlar gate piers)
        for b_idx, (mnx, mxx) in enumerate(((-11.5, -3.4), (3.4, 11.5))):
            cx = 0.5 * (mnx + mxx)
            w = mxx - mnx
            # Recessed dark backing core + staggered horizontal charred timber planks on front & back
            self._box((cx, STREET_Y + 0.90, 9.5), (w - 0.16, 1.80, 1.36), RUIN_CORE)
            piv_b = self._bucket(cx, 9.5, emissive=False)
            for s in (-1.0, 1.0):
                self._add_staggered_wall_panel(
                    piv_b, axis="z", wall_plane=9.5 + s * 0.68, out_s=s,
                    u0=mnx + 0.18, u1=mxx - 0.18, y0=STREET_Y + 0.08, y1=STREET_Y + 1.74,
                    n_rows=4, n_cols=5, base_rgb=RUIN_BROWN, seed_tag=410 + b_idx * 4 + (0 if s < 0 else 1),
                )
            # Proud vertical iron-strapped timber stakes & angled defensive spikes
            n_stakes = 4
            for st_i in range(n_stakes):
                sx = mnx + 0.8 + st_i * ((w - 1.6) / max(1, n_stakes - 1))
                self._box((sx, STREET_Y + 1.05, 9.5), (0.24, 2.15, 1.56), CHAR_TIMBER)
                self._box((sx, STREET_Y + 1.42, 8.64), (0.16, 1.25, 0.16), CHAR_TIMBER, rot=(-32.0, 0.0, 0.0))
            self._box((cx, STREET_Y + 1.84, 9.5), (w, 0.12, 1.52), CHAR_TIMBER)
            # Textured ashlar stone gate pier + stepped cap + iron brazier bowl
            post_x = mxx - 0.35 if mnx < 0 else mnx + 0.35
            self._add_ashlar_block(
                post_x, STREET_Y + 2.05, 9.5, 0.72, 4.10, 0.72,
                core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_STONE,
                n_rows=6, n_cols_x=2, n_cols_z=2, seed_tag=420 + b_idx * 4,
            )
            self._box((post_x, STREET_Y + 4.18, 9.5), (0.94, 0.16, 0.94), COBBLE_LIGHT)
            self._box((post_x, STREET_Y + 4.42, 9.5), (0.78, 0.32, 0.78), IRON_DARK)
            self._flame_specs.append((post_x, STREET_Y + 4.68, 9.5, 1.45, post_x))
        # Overhead wrought-iron quarantine arch beam spanning the two stone gate piers
        self._box((0.0, STREET_Y + 3.85, SOUTH_GATE_Z), (SOUTH_GATE_HALF_X * 2.0 + 0.9, 0.24, 0.30), IRON_DARK)
        self._box((0.0, STREET_Y + 4.12, SOUTH_GATE_Z), (2.4, 0.28, 0.22), (76, 74, 84))
        # Live swinging double-leaf wrought-iron quarantine gate (not chunk-baked so it animates smoothly)
        self._build_south_quarantine_gate()

        # Tanner's Row: overturned planked merchant wagon with spoked wheels & spilled crates
        wag = Entity(
            parent=self._bucket(-16.1, 21.0, emissive=False),
            position=(-16.1, STREET_Y + 0.72, 21.0),
            rotation=(0.0, 12.0, 16.0),
        )
        self._box((0.0, 0.0, 0.0), (2.7, 0.24, 3.3), CHAR_TIMBER, parent=wag)
        for p_i in range(5):
            px = -1.10 + p_i * 0.55
            self._box((px, 0.18, 0.0), (0.48, 0.10, 3.22), _jitter(RUIN_INTERIOR, self._rng, 10), parent=wag)
        # Side wooden bed rails + slats
        for sx in (-1.28, 1.28):
            self._box((sx, 0.52, 0.0), (0.14, 0.72, 3.26), RUIN_BROWN, parent=wag)
            for sz in (-1.40, 0.0, 1.40):
                self._box((sx, 0.56, sz), (0.20, 0.84, 0.16), CHAR_TIMBER, parent=wag)
        # Iron axle + two chunky wooden spoked wheels sticking up
        for wz in (-1.05, 1.05):
            self._box((0.0, -0.22, wz), (3.1, 0.14, 0.14), IRON_DARK, parent=wag)
            for wx_s in (-1.52, 1.52):
                self._box((wx_s, -0.22, wz), (0.16, 1.15, 0.18), CHAR_TIMBER, parent=wag)
                self._box((wx_s, -0.22, wz), (0.16, 0.18, 1.15), CHAR_TIMBER, parent=wag)
                self._box((wx_s, -0.22, wz), (0.22, 0.30, 0.30), IRON_DARK, parent=wag)
        # Spilled crate next to wagon
        self._box((-14.6, STREET_Y + 0.36, 22.3), (0.76, 0.72, 0.76), RUIN_BROWN, rot=(0.0, 26.0, 0.0))
        self._box((-14.6, STREET_Y + 0.36, 22.3), (0.82, 0.12, 0.82), CHAR_TIMBER, rot=(0.0, 26.0, 0.0))

        # Tanner's Row: planked gallows dais with corner posts, steps, crossbeam, knee brace & hanging rope
        self._box((-1.0, STREET_Y + 0.40, 26.9), (3.24, 0.80, 2.64), RUIN_CORE)
        piv_g = self._bucket(-1.0, 26.9, emissive=False)
        for p_i in range(5):
            pz = 25.75 + p_i * 0.56
            self._box((-1.0, STREET_Y + 0.86, pz), (3.40, 0.10, 0.48), _jitter(RUIN_INTERIOR, self._rng, 9), parent=piv_g)
        for sx in (-2.55, 0.55):
            for sz in (25.62, 28.18):
                self._box((sx, STREET_Y + 0.48, sz), (0.24, 0.96, 0.24), CHAR_TIMBER, parent=piv_g)
        # Short timber steps on south side of gallows dais
        self._box((-1.0, STREET_Y + 0.22, 25.32), (1.35, 0.44, 0.38), RUIN_BROWN, parent=piv_g)
        self._box((-1.0, STREET_Y + 0.54, 25.56), (1.35, 0.12, 0.36), RUIN_INTERIOR, parent=piv_g)
        # Upright gallows post, angled knee-brace, top crossbeam & hemp noose
        self._box((-2.2, STREET_Y + 2.45, 26.9), (0.30, 3.9, 0.30), CHAR_TIMBER, parent=piv_g)
        self._box((-1.0, STREET_Y + 4.25, 26.9), (2.75, 0.28, 0.28), CHAR_TIMBER, parent=piv_g)
        self._box((-1.65, STREET_Y + 3.68, 26.9), (1.15, 0.18, 0.18), CHAR_TIMBER, rot=(0.0, 0.0, 42.0), parent=piv_g)
        self._box((-0.45, STREET_Y + 3.45, 26.9), (0.08, 1.35, 0.08), (168, 148, 108), parent=piv_g)

        # Weeping Square: shattered Wyrdstone-choked central fountain (ashlar basin, rim coping & carved pedestal)
        fx, fz = 2.0, 49.0
        self._add_ashlar_block(
            fx, STREET_Y + 0.44, fz, 7.2, 0.88, 7.2,
            core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_STONE,
            n_rows=2, n_cols_x=6, n_cols_z=6, seed_tag=440,
        )
        # Proud cut-stone coping rim around all 4 edges of the fountain basin
        for s in (-1.0, 1.0):
            self._box((fx, STREET_Y + 0.96, fz + s * 3.35), (7.55, 0.16, 0.68), COBBLE_LIGHT)
            self._box((fx + s * 3.35, STREET_Y + 0.96, fz), (0.68, 0.16, 6.02), COBBLE_LIGHT)
        self._box((fx, STREET_Y + 0.90, fz), (6.0, 0.14, 6.0), WYRD_WATER, emissive=True)
        # Textured ashlar central fountain spire + stepped collar + glowing Wyrdstone shard cluster
        self._add_ashlar_block(
            fx, STREET_Y + 1.80, fz, 1.76, 2.50, 1.76,
            core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_DARK,
            n_rows=4, n_cols_x=2, n_cols_z=2, seed_tag=450,
        )
        self._box((fx, STREET_Y + 3.12, fz), (2.15, 0.22, 2.15), COBBLE_LIGHT)
        self._box((fx, STREET_Y + 3.85, fz), (0.95, 2.2, 0.95), WYRD_CORE, rot=(14.0, 22.0, -18.0), emissive=True)
        self._box((fx + 0.55, STREET_Y + 3.45, fz - 0.35), (0.48, 1.25, 0.48), WYRD_BRIGHT, rot=(-16.0, 35.0, 22.0), emissive=True)

        # Apothecary's Yard: ruined alembic stone table (ashlar masonry base, beveled tabletop & glowing glassware)
        ax_t, az_t = 43.5, 76.0
        self._add_ashlar_block(
            ax_t, STREET_Y + 0.52, az_t, 3.6, 1.04, 3.0,
            core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_STONE,
            n_rows=2, n_cols_x=4, n_cols_z=3, seed_tag=460,
        )
        self._box((ax_t, STREET_Y + 1.12, az_t), (4.15, 0.16, 3.55), COBBLE_LIGHT)
        # Multi-part glowing alchemical flasks + iron retort stand
        for ox, oz, col in ((-1.15, -0.55, WYRD_BRIGHT), (0.0, 0.45, WYRD_CORE), (1.15, -0.35, (232, 188, 72))):
            self._box((ax_t + ox, STREET_Y + 1.38, az_t + oz), (0.40, 0.36, 0.40), col, emissive=True)
            self._box((ax_t + ox, STREET_Y + 1.66, az_t + oz), (0.16, 0.22, 0.16), IRON_DARK)
            self._box((ax_t + ox, STREET_Y + 1.80, az_t + oz), (0.22, 0.06, 0.22), BRONZE_BELL)
        self._box((ax_t - 0.4, STREET_Y + 1.56, az_t - 0.1), (0.08, 0.72, 0.08), IRON_DARK)
        self._box((ax_t - 0.1, STREET_Y + 1.88, az_t - 0.1), (0.68, 0.08, 0.08), BRONZE_BELL)

        # Bell-Tower Commons: stepped ashlar bell-monument plinth + sculpted cracked bronze city bell
        bx_m, bz_m = -26.2, 79.8
        self._add_ashlar_block(
            bx_m, COMMONS_Y + 0.42, bz_m, 4.3, 0.84, 4.3,
            core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_STONE,
            n_rows=2, n_cols_x=4, n_cols_z=4, seed_tag=470,
        )
        self._box((bx_m, COMMONS_Y + 0.90, bz_m), (4.55, 0.14, 4.55), COBBLE_LIGHT)
        self._add_ashlar_block(
            bx_m, COMMONS_Y + 1.24, bz_m, 3.2, 0.56, 3.2,
            core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_DARK,
            n_rows=2, n_cols_x=3, n_cols_z=3, seed_tag=475,
        )
        # The bell itself swings, so it lives in `cinder_city_dressing.CityLife`

        # Comet Basilica Plaza: 4 broken Gothic nave pillars (stepped plinth, ashlar shaft, molding & brazier)
        for p_i, (px, pz) in enumerate(((-10.0, 103.4), (10.0, 103.4), (-10.0, 111.4), (10.0, 111.4))):
            self._box((px, BASILICA_Y + 0.28, pz), (2.56, 0.56, 2.56), CATHEDRAL_DARK)
            self._add_ashlar_block(
                px, BASILICA_Y + 2.86, pz, 2.08, 4.60, 2.08,
                core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_STONE,
                n_rows=7, n_cols_x=2, n_cols_z=2, seed_tag=480 + p_i * 4,
            )
            # Mid-shaft stone collar + corbelled capital + iron brazier bowl
            self._box((px, BASILICA_Y + 2.60, pz), (2.34, 0.22, 2.34), COBBLE_LIGHT)
            self._box((px, BASILICA_Y + 5.30, pz), (2.58, 0.30, 2.58), CATHEDRAL_DARK)
            self._box((px, BASILICA_Y + 5.56, pz), (1.42, 0.26, 1.42), IRON_DARK)
            self._flame_specs.append((px, BASILICA_Y + 5.82, pz, 1.4, px + pz))

        # Comet Basilica Plaza: stepped ashlar altar dais + MASSIVE jagged emerald Wyrdstone Comet-Spire!
        ax, az = 0.0, 112.5
        self._add_ashlar_block(
            ax, BASILICA_Y + 0.44, az, 4.3, 0.88, 3.3,
            core_rgb=CATHEDRAL_CORE, face_rgb=CATHEDRAL_DARK,
            n_rows=2, n_cols_x=4, n_cols_z=3, seed_tag=500,
        )
        self._box((ax, BASILICA_Y + 0.96, az), (4.65, 0.16, 3.65), COBBLE_LIGHT)
        self._box((ax, BASILICA_Y + 4.4, az), (1.7, 7.6, 1.7), WYRD_CORE, rot=(10.0, 18.0, -12.0), emissive=True)
        self._box((ax - 1.1, BASILICA_Y + 2.7, az + 0.5), (0.95, 4.2, 0.95), WYRD_BRIGHT, rot=(-16.0, 32.0, 20.0), emissive=True)
        self._box((ax + 1.2, BASILICA_Y + 2.4, az - 0.4), (0.85, 3.6, 0.85), WYRD_BRIGHT, rot=(18.0, -24.0, -22.0), emissive=True)

    # ---- 4b. Swinging South Gate Wrought-Iron Quarantine Gate ----------------------------------------------
    def _build_south_quarantine_gate(self) -> None:
        """Build the two live swinging wrought-iron gate leaves between the South Gate piers."""
        iron_lt = (82, 80, 92)
        leaf_len = SOUTH_GATE_HALF_X - 0.08
        is_open = bool(getattr(self.data, "south_gate_open", False))
        for side in (-1.0, 1.0):
            # side=-1 hinges at -X and extends toward +X; side=+1 hinges at +X and extends toward -X
            dir_x = -side
            target_yaw = (side * 88.0) if is_open else 0.0
            leaf = Entity(
                parent=self.root,
                position=(side * SOUTH_GATE_HALF_X, STREET_Y, SOUTH_GATE_Z),
                rotation_y=target_yaw,
            )
            self._gate_leaves.append((side, leaf))
            # Horizontal wrought-iron rails (stepped proud in Z so zero Z-fighting with vertical pickets)
            for ry in (0.34, 1.48, 2.52):
                Entity(
                    parent=leaf, model="cube",
                    position=(dir_x * (leaf_len * 0.5), ry, 0.0),
                    scale=(leaf_len, 0.11, 0.11),
                    color=color.rgb32(*iron_lt), shader=lit_with_shadows_shader,
                )
            # 8 arched spear-tipped vertical iron pickets (tallest at the center where the two leaves meet)
            n_bars = 8
            for i in range(n_bars):
                frac = (i + 0.5) / n_bars  # 0 near hinge -> 1 near center meeting edge
                h = 2.45 + 0.78 * frac
                px = dir_x * (frac * leaf_len)
                Entity(
                    parent=leaf, model="cube",
                    position=(px, h * 0.5 + 0.06, 0.0),
                    scale=(0.072, h, 0.072),
                    color=color.rgb32(*IRON_DARK), shader=lit_with_shadows_shader,
                )
                Entity(
                    parent=leaf, model="cube",
                    position=(px, h + 0.12, 0.0),
                    scale=(0.14, 0.14, 0.044),
                    rotation_z=45.0,
                    color=color.rgb32(*iron_lt), shader=lit_with_shadows_shader,
                )

    # ---- 5. Crooked wrought-iron green street lanterns -----------------------------------------------------
    def _build_street_lanterns(self) -> None:
        for lx, lz, ly in STREET_LANTERN_SPOTS:
            # Stepped stone lamp plinth + wrought-iron post + scroll brace + framed lantern housing
            self._box((lx, ly + 0.22, lz), (0.52, 0.44, 0.52), CATHEDRAL_STONE)
            self._box((lx, ly + 0.48, lz), (0.36, 0.10, 0.36), CATHEDRAL_DARK)
            self._box((lx, ly + 1.85, lz), (0.16, 2.9, 0.16), IRON_DARK, rot=(3.0, 0.0, -4.0))
            self._box((lx + 0.34, ly + 3.16, lz), (0.76, 0.12, 0.12), IRON_DARK)
            self._box((lx + 0.20, ly + 2.94, lz), (0.38, 0.08, 0.08), IRON_DARK, rot=(0.0, 0.0, 40.0))
            self._box((lx + 0.58, ly + 3.04, lz), (0.38, 0.08, 0.38), IRON_DARK)
            self._box((lx + 0.58, ly + 2.80, lz), (0.28, 0.36, 0.28), WYRD_BRIGHT, emissive=True)
            self._box((lx + 0.58, ly + 2.58, lz), (0.36, 0.07, 0.36), IRON_DARK)

    # ---- 6. Occult Return Ritual Circles (South Landing + North Sanctum) -----------------------------------
    def _build_ritual_circles(self) -> None:
        for idx, (rx, rz, ry) in enumerate((
            (CITY_SOUTH_RITUAL_POS[0], CITY_SOUTH_RITUAL_POS[1], STREET_Y),
            (CITY_NORTH_RITUAL_POS[0], CITY_NORTH_RITUAL_POS[1], BASILICA_Y),
        )):
            self._box((rx, ry + 0.04, rz), (4.6, 0.08, 4.6), CATHEDRAL_DARK)
            self._box((rx, ry + 0.095, rz), (3.8, 0.03, 3.8), RITUAL_CHALK, rot=(0.0, 45.0, 0.0), emissive=True)
            self._box((rx, ry + 0.115, rz), (2.7, 0.03, 2.7), WYRD_CORE, emissive=True)
            for k in range(8):
                ang = k * (math.pi / 4.0)
                cx = rx + math.cos(ang) * 2.05
                cz = rz + math.sin(ang) * 2.05
                self._box((cx, ry + 0.24, cz), (0.16, 0.32, 0.16), (220, 214, 198))
                self._flame_specs.append((cx, ry + 0.48, cz, 0.85, k * 0.9 + idx * 2.0))
            focus = Entity(
                parent=self.root,
                model="cube",
                position=(rx, ry + 1.45, rz),
                scale=(0.34, 0.72, 0.34),
                rotation=(24.0, 35.0, 18.0),
                color=color.rgb32(*WYRD_BRIGHT),
                shader=unlit_shader,
            )
            self._floaters.append((focus, ry + 1.45, 0.18, idx * 1.7))

    # ---- 7. Floating comet-touched masonry debris ----------------------------------------------------------
    def _build_floating_comet_debris(self) -> None:
        debris = (
            (-6.0, STREET_Y + 3.4, 48.0, 0.55),
            (8.5, STREET_Y + 4.1, 52.0, 0.48),
            (-18.0, COMMONS_Y + 3.8, 82.0, 0.62),
            (-5.0, BASILICA_Y + 4.6, 109.0, 0.72),
            (5.5, BASILICA_Y + 5.2, 111.0, 0.58),
        )
        for i, (dx, dy, dz, sc) in enumerate(debris):
            ent = Entity(
                parent=self.root,
                model="cube",
                position=(dx, dy, dz),
                scale=(sc, sc * 0.85, sc * 1.1),
                rotation=(18.0 * i, 27.0 * i, -14.0 * i),
                color=color.rgb32(*CATHEDRAL_STONE),
                shader=lit_with_shadows_shader,
            )
            self._floaters.append((ent, dy, 0.24, i * 1.3))

    # ---- 8. Wyrdstone Ore Deposit visuals ------------------------------------------------------------------
    def _build_ore_deposits(self) -> None:
        for dep in self.data.ore_deposits:
            piv = Entity(parent=self.root, position=(dep.x, dep.y, dep.z), rotation_y=dep.rot_deg)
            sc = dep.scale
            Entity(
                parent=piv, model="cube", position=(0.0, 0.36 * sc, 0.0),
                scale=(1.25 * sc, 0.72 * sc, 1.15 * sc), color=color.rgb32(*PLINTH_STONE),
                shader=lit_with_shadows_shader,
            )
            Entity(
                parent=piv, model="cube", position=(0.12 * sc, 0.88 * sc, -0.08 * sc),
                scale=(0.36 * sc, 0.96 * sc, 0.36 * sc), rotation=(12.0, 20.0, -16.0),
                color=color.rgb32(*WYRD_BRIGHT), shader=unlit_shader,
            )
            Entity(
                parent=piv, model="cube", position=(-0.26 * sc, 0.72 * sc, 0.18 * sc),
                scale=(0.28 * sc, 0.68 * sc, 0.28 * sc), rotation=(-14.0, -18.0, 18.0),
                color=color.rgb32(*WYRD_CORE), shader=unlit_shader,
            )
            self._ore_entities[dep.id] = piv

    # ---- Frame update & lifecycle --------------------------------------------------------------------------
    def ring_bell(self) -> None:
        self.life.ring_bell()

    def update(
        self, dt: float, time_s: float, px: float = 0.0, py: float = 0.0, pz: float = 0.0, *, show_ui: bool = True,
    ) -> None:
        self.life.update(dt, time_s, px, py, pz, show_ui=show_ui)
        animate_candle_flames(self._flames, time_s)
        # Smoothly swing the South Gate wrought-iron quarantine gate leaves open / shut
        gate_step = 120.0 * min(dt, 0.05)
        is_open = bool(getattr(self.data, "south_gate_open", False))
        for side, leaf in self._gate_leaves:
            target_yaw = (side * 88.0) if is_open else 0.0
            delta = target_yaw - leaf.rotation_y
            if abs(delta) > 0.01:
                leaf.rotation_y += max(-gate_step, min(gate_step, delta))
        for ent, base_y, amp, phase in self._floaters:
            ent.y = base_y + math.sin(time_s * 1.8 + phase) * amp
            ent.rotation_y = (time_s * 32.0 + phase * 40.0) % 360.0
        for dep in self.data.ore_deposits:
            ent = self._ore_entities.get(dep.id)
            if ent is not None:
                ent.enabled = not dep.is_depleted

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.life.set_active(active)

    def destroy(self) -> None:
        if self.root is not None:
            self.life.destroy()
            destroy(self.root)
            self.root = None
        self._chunk_lit.clear()
        self._chunk_glow.clear()
        self._flames.clear()
        self._floaters.clear()
        self._ore_entities.clear()
