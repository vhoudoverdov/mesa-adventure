"""3D Ursina interior scene for the Sunken Bell-Shrine (Upper Belfry, Animated Shaft Elevator & Sunken Undercroft)."""
from __future__ import annotations

import math

from ursina import AmbientLight, DirectionalLight, Entity, Vec4, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.bell_shrine_data import (
    BELL_SHRINE_CEIL_Y,
    BELL_SHRINE_HALF_X,
    BELL_SHRINE_HALF_Z,
    BellShrineWorldData,
)
from world.candle_props import (
    add_single_votive_candle,
    animate_candle_flames,
    spawn_candle_flames,
)
from world.mesh_utils import batch_static_bucket, destroy_scene_light


class BellShrineScene:
    """Two-tier moldering ruined bell-tower interior connected by a bare stone shaft elevator:
    - Upper Belfry (`_upper_root`): waterlogged ruined bell tower with colossal swinging bronze bell & rope.
    - Animated Vertical Shaft (`_shaft_root`): scrolling mossy stone rib-rings, rusted chains, and streaking
      mist motes that convey a deep subterranean plunge without heavy deep-world geometry.
    - Sunken Undercroft (`_lower_root`): dark root-choked flooded crypt beneath the marsh with glowing
      marsh-lichen, half-buried sunken bronze bells, and an upward counterweight chain."""

    _SHAFT_RING_COUNT: int = 12
    _SHAFT_RING_SPACING: float = 2.8

    def __init__(self, data: BellShrineWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)

        self._amb = AmbientLight(parent=self.root, color=Vec4(0.18, 0.22, 0.19, 1.0))
        self._dir = DirectionalLight(parent=self.root, shadows=False, color=Vec4(0.34, 0.40, 0.35, 1.0))
        self._dir.look_at((0.25, -1.0, 0.30))

        # 1. Bare stone elevator platform (always present at center, no side rails/guards!)
        self._elev_platform = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self._build_elevator_platform()

        # 2. Upper Belfry container (static batched + dynamic bell/motes)
        self._upper_root = Entity(parent=self.root)
        self._upper_lit = Entity(parent=self._upper_root)
        self._upper_unlit = Entity(parent=self._upper_root)
        self._bell_pivot: Entity | None = None
        self._bell_swing_amp: float = 0.0
        self._bell_phase: float = 0.0
        self._motes: list[tuple[Entity, float, float, float, float]] = []
        self._candle_flame_specs: list[tuple[float, float, float, float, float]] = []
        self._candle_flames: list[tuple[Entity, float, float]] = []
        self._candle_halo: Entity | None = None
        self._build_upper_belfry()
        batch_static_bucket(self._upper_lit, emissive=False, apply_shader=False, double_sided=False, name="belfry_lit")
        batch_static_bucket(self._upper_unlit, emissive=True, apply_shader=False, double_sided=False, name="belfry_unlit")
        self._build_dynamic_bell_and_motes()

        # 3. Lower Sunken Undercroft container (static batched + dynamic lichen/chain motes)
        self._lower_root = Entity(parent=self.root, enabled=False)
        self._lower_lit = Entity(parent=self._lower_root)
        self._lower_unlit = Entity(parent=self._lower_root)
        self._lower_motes: list[tuple[Entity, float, float, float, float]] = []
        self._build_lower_undercroft()
        batch_static_bucket(self._lower_lit, emissive=False, apply_shader=False, double_sided=False, name="undercroft_lit")
        batch_static_bucket(self._lower_unlit, emissive=True, apply_shader=False, double_sided=False, name="undercroft_unlit")
        self._build_lower_motes()

        # 4. Animated Vertical Shaft Sleeve (lightweight scrolling rings + streaking mist)
        self._shaft_root = Entity(parent=self.root, enabled=False)
        self._shaft_rings: list[Entity] = []
        self._shaft_streaks: list[tuple[Entity, float, float, float]] = []
        self._shaft_scroll: float = 0.0
        self._build_shaft_sleeve()

    def _box(
        self,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        *,
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
        alpha: int | None = None,
        parent: Entity,
    ) -> Entity:
        col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
        return Entity(
            parent=parent,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=col,
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    def _build_elevator_platform(self) -> None:
        """Rudimentary bare granite stone elevator slab directly under the bell rope — zero side guards."""
        granite_slab = (74, 78, 74)
        granite_rim = (46, 50, 48)
        iron = (34, 38, 42)
        # Heavy chiseled granite slab + recessed seam rim + corner iron counterweight bolts
        self._box((0.0, -0.08, 0.0), (4.2, 0.28, 4.2), granite_slab, parent=self._elev_platform)
        self._box((0.0, -0.18, 0.0), (4.48, 0.20, 4.48), granite_rim, parent=self._elev_platform)
        self._box((0.0, 0.068, 0.0), (2.4, 0.02, 2.4), (56, 60, 56), rot=(0.0, 45.0, 0.0), parent=self._elev_platform)
        for sx in (-1.85, 1.85):
            for sz in (-1.85, 1.85):
                self._box((sx, 0.07, sz), (0.24, 0.08, 0.24), iron, parent=self._elev_platform)

    def _build_upper_belfry(self) -> None:
        """Build the flooded belfry level: walkways, elevator pit, altar and walls."""
        hx, hz, cy = BELL_SHRINE_HALF_X, BELL_SHRINE_HALF_Z, BELL_SHRINE_CEIL_Y
        lit, unlit = self._upper_lit, self._upper_unlit
        stone_dk = (30, 36, 32)
        stone_mid = (44, 50, 44)
        stone_lt = (60, 66, 56)
        sludge_band = (26, 38, 22)
        moss_dk = (28, 52, 30)
        moss_lt = (42, 68, 38)
        timber_dk = (38, 28, 20)
        timber_mid = (52, 38, 26)
        water_col = (28, 42, 24)
        lantern_warm = (224, 158, 62)
        mist_dim = (62, 82, 72)
        iron = (30, 34, 36)

        # Shallow stagnant swamp floor + cardinal walkways (framing the central elevator pit!)
        self._box((0.0, -0.32, 0.0), (hx * 2.0 + 0.8, 0.34, hz * 2.0 + 0.8), stone_dk, parent=lit)
        self._box((0.0, -0.11, 0.0), (hx * 2.0, 0.04, hz * 2.0), water_col, emissive=True, parent=unlit)
        # Split walkways around the 4.5x4.5 central elevator shaft pit so the platform drops cleanly!
        self._box((0.0, -0.04, -5.85), (4.4, 0.12, 7.1), stone_mid, parent=lit)
        self._box((0.0, -0.04, 5.85), (4.4, 0.12, 7.1), stone_mid, parent=lit)
        self._box((-5.85, -0.04, 0.0), (7.1, 0.12, 4.4), stone_mid, parent=lit)
        self._box((5.85, -0.04, 0.0), (7.1, 0.12, 4.4), stone_mid, parent=lit)
        # Dark recessed pit collar framing the bare elevator stone slab
        self._box((0.0, -0.22, 0.0), (4.7, 0.08, 4.7), (12, 16, 14), emissive=True, parent=unlit)

        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                self._box((sx * 4.4, -0.07, sz * 4.4), (1.05, 0.04, 0.95), moss_dk, rot=(0.0, 28.0 * sx, 0.0), parent=lit)
                self._box((sx * 5.2, -0.04, sz * 3.6), (0.34, 0.10, 1.35), timber_dk, rot=(0.0, 42.0 * sz, 6.0), parent=lit)

        wall_t = 0.55
        self._box((0.0, cy * 0.5, hz + wall_t * 0.5), (hx * 2.0 + 1.2, cy, wall_t), stone_dk, parent=lit)
        self._box((0.0, cy * 0.5, -hz - wall_t * 0.5), (hx * 2.0 + 1.2, cy, wall_t), stone_dk, parent=lit)
        self._box((-hx - wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.2), stone_dk, parent=lit)
        self._box((hx + wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.2), stone_dk, parent=lit)
        self._box((0.0, 0.95, hz - 0.04), (hx * 2.0, 2.0, 0.12), sludge_band, parent=lit)
        self._box((0.0, 0.95, -hz + 0.04), (hx * 2.0, 2.0, 0.12), sludge_band, parent=lit)
        self._box((-hx + 0.04, 0.95, 0.0), (0.12, 2.0, hz * 2.0), sludge_band, parent=lit)
        self._box((hx - 0.04, 0.95, 0.0), (0.12, 2.0, hz * 2.0), sludge_band, parent=lit)
        self._box((0.0, cy + 0.22, 0.0), (hx * 2.0 + 1.2, 0.44, hz * 2.0 + 1.2), (20, 24, 22), parent=lit)
        for bz in (-6.0, -2.0, 2.0, 6.0):
            self._box((0.0, cy - 0.55, bz), (hx * 2.0, 0.48, 0.52), timber_dk, parent=lit)
        for bx in (-6.0, 6.0):
            self._box((bx, cy - 0.95, 0.0), (0.48, 0.44, hz * 2.0), timber_dk, parent=lit)

        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                px, pz = sx * 7.5, sz * 7.5
                self._box((px, cy * 0.5, pz), (2.4, cy, 2.4), stone_mid, parent=lit)
                self._box((px - sx * 0.65, 1.15, pz - sz * 0.65), (1.35, 2.3, 1.35), sludge_band, parent=lit)
                self._box((px - sx * 1.15, cy * 0.62, pz - sz * 0.4), (0.18, 3.8, 0.55), moss_lt, parent=lit)
                self._box((px - sx * 0.4, cy * 0.48, pz - sz * 1.15), (0.55, 3.1, 0.18), moss_dk, parent=lit)

        for wy in (4.8, 8.8):
            for wx in (-4.0, 4.0):
                self._box((wx, wy, hz - 0.06), (1.05, 2.6, 0.14), mist_dim, emissive=True, parent=unlit)
                self._box((wx, wy, hz - 0.12), (0.14, 2.6, 0.16), iron, parent=lit)
            for wz in (-4.0, 4.0):
                self._box((-hx + 0.06, wy, wz), (0.14, 2.6, 1.05), mist_dim, emissive=True, parent=unlit)
                self._box((hx - 0.06, wy, wz), (0.14, 2.6, 1.05), mist_dim, emissive=True, parent=unlit)

        for tier_y, side in ((4.2, -1.0), (7.0, 1.0), (9.6, -1.0)):
            self._box((side * (hx - 1.35), tier_y, 0.0), (2.3, 0.24, 11.4), timber_mid, parent=lit)
            self._box((side * (hx - 2.35), tier_y + 0.62, 0.0), (0.14, 0.14, 11.2), timber_dk, parent=lit)
            for pz in (-4.8, -1.6, 1.6, 4.8):
                self._box((side * (hx - 2.35), tier_y - 1.2, pz), (0.26, 2.4, 0.26), timber_dk, parent=lit)

        # North altar pedestal — covered in an eerie, freshly lit cluster of thin melty votive tapers
        # (foreshadowing that this ostensibly abandoned bell-shrine is still tended from below).
        self._box((0.0, 0.65, 7.8), (3.6, 1.30, 1.8), stone_lt, parent=lit)
        self._box((0.0, 1.36, 7.8), (3.9, 0.18, 2.0), moss_dk, parent=lit)
        self._build_votive_candle_cluster(lit, unlit)

        self._box((-1.65, 2.1, -hz + 0.15), (0.65, 4.2, 0.75), stone_lt, parent=lit)
        self._box((1.65, 2.1, -hz + 0.15), (0.65, 4.2, 0.75), stone_lt, parent=lit)
        self._box((0.0, 4.35, -hz + 0.15), (4.0, 0.65, 0.85), stone_lt, parent=lit)
        self._box((0.0, 2.0, -hz + 0.06), (2.6, 3.8, 0.16), (34, 58, 48), emissive=True, parent=unlit)
        for sx in (-2.4, 2.4):
            self._box((sx, 1.5, -hz + 1.2), (0.16, 3.0, 0.16), iron, parent=lit)
            self._box((sx, 2.85, -hz + 1.55), (0.30, 0.40, 0.30), lantern_warm, emissive=True, parent=unlit)

        self._box((0.0, 10.6, 0.0), (hx * 1.9, 0.72, 0.85), timber_dk, parent=lit)
        self._box((0.0, 10.6, 0.0), (0.85, 0.72, hz * 1.9), timber_dk, parent=lit)

    def _build_votive_candle_cluster(self, lit: Entity, unlit: Entity) -> None:
        """Build a dense, eerie cluster of thin, melty, organically tilted votive taper candles
        on the Upper Belfry pedestal (y = 1.45), complete with tarnished brass votive tray,
        wax cups, pooled & dripping melted beeswax, subsurface glowing tips, and charred wicks."""
        brass_dk = (86, 70, 36)
        brass_mid = (128, 104, 52)
        brass_cup = (146, 118, 56)
        wax_palettes = (
            (236, 218, 168),  # pale ivory beeswax
            (230, 202, 132),  # warm honey beeswax
            (242, 226, 182),  # bleached church taper
            (222, 190, 118),  # aged amber tallow
        )
        wax_drip_col = (224, 198, 138)
        wax_pool_col = (214, 188, 132)
        wax_tip_glow = (248, 204, 112)
        wick_col = (24, 20, 18)

        # Tarnished brass votive tray & raised rim resting on the mossy stone pedestal top (y = 1.45)
        tray_y = 1.485
        self._box((0.0, tray_y, 7.78), (3.18, 0.07, 1.38), brass_dk, parent=lit)
        self._box((0.0, tray_y + 0.02, 7.78), (3.02, 0.05, 1.24), brass_mid, parent=lit)
        # Small central tarnished brass offering chalice/bowl amidst the tapers
        self._box((0.0, tray_y + 0.14, 7.72), (0.28, 0.22, 0.28), brass_cup, parent=lit)
        self._box((0.0, tray_y + 0.25, 7.72), (0.34, 0.06, 0.34), brass_mid, parent=lit)

        # Irregular melted wax puddles pooled across the tray and dripping over the front stone lip
        for px, pz, sx, sz, ry in (
            (-1.12, 7.55, 0.56, 0.42, 18.0),
            (-0.54, 7.82, 0.72, 0.52, -12.0),
            (0.18, 7.48, 0.64, 0.44, 24.0),
            (0.78, 7.86, 0.68, 0.48, -22.0),
            (1.18, 7.58, 0.48, 0.38, 14.0),
            (-0.22, 8.05, 0.58, 0.36, 8.0),
        ):
            self._box((px, tray_y + 0.048, pz), (sx, 0.022, sz), wax_pool_col, rot=(0.0, ry, 0.0), parent=lit)
        # Melted wax rivulets spilling over the front edge of the stone pedestal
        for dx, dh, dw in ((-0.88, 0.36, 0.055), (-0.42, 0.24, 0.042), (0.34, 0.42, 0.06), (0.96, 0.28, 0.048)):
            self._box((dx, 1.45 - dh * 0.5, 6.80), (dw, dh, 0.04), wax_drip_col, parent=lit)
            self._box((dx, 1.45 - dh - 0.015, 6.79), (dw * 1.35, 0.045, 0.055), wax_pool_col, parent=lit)

        # 28 thin, melty taper candles: (x, z, height, width, tilt_x, tilt_z, rot_y, lit_flag, palette_idx)
        # Varied heights & organic off-vertical leans inspired by crowded church votive stands.
        candle_specs: tuple[tuple[float, float, float, float, float, float, float, bool, int], ...] = (
            # Back / taller row (creating a jagged, glowing silhouette against the dark stone wall)
            (-1.32, 8.18, 0.84, 0.046, 3.5, -5.5, 12.0, True, 0),
            (-1.08, 8.06, 0.96, 0.048, -2.5, 4.0, 28.0, True, 2),
            (-0.84, 8.22, 0.68, 0.044, 5.5, -8.5, 44.0, True, 1),
            (-0.56, 8.12, 0.92, 0.050, -4.0, -3.0, 15.0, True, 0),
            (-0.28, 8.20, 0.78, 0.046, 6.5, 9.0, 32.0, True, 3),
            (0.06, 8.16, 1.02, 0.052, -2.0, 2.5, 8.0, True, 2),
            (0.36, 8.22, 0.82, 0.046, 4.5, -7.5, 52.0, True, 1),
            (0.64, 8.10, 0.94, 0.048, -5.5, 6.0, 19.0, True, 0),
            (0.92, 8.18, 0.72, 0.045, 3.0, 10.5, 37.0, True, 2),
            (1.20, 8.08, 0.88, 0.048, -4.5, -6.5, 24.0, True, 1),
            # Mid cluster (dense, jostling tapers with noticeable melted leans)
            (-1.24, 7.78, 0.62, 0.044, -6.0, 8.0, 41.0, True, 1),
            (-0.96, 7.72, 0.76, 0.046, 4.0, -4.5, 16.0, True, 0),
            (-0.68, 7.82, 0.54, 0.048, 8.5, 11.0, 62.0, True, 3),
            (-0.42, 7.66, 0.84, 0.044, -3.5, -9.5, 22.0, True, 2),
            (-0.18, 7.86, 0.44, 0.050, 7.0, -5.0, 33.0, True, 1),
            (0.24, 7.84, 0.66, 0.046, -7.5, 8.5, 48.0, True, 0),
            (0.48, 7.68, 0.86, 0.044, 3.5, -3.5, 11.0, True, 2),
            (0.76, 7.76, 0.58, 0.048, -9.0, -10.5, 55.0, True, 3),
            (1.04, 7.72, 0.74, 0.045, 5.0, 7.0, 29.0, True, 1),
            (1.32, 7.82, 0.52, 0.044, -4.5, 12.0, 14.0, True, 0),
            # Front / shorter melted stubs & leaning tapers (including 2 burned-down unlit stubs)
            (-1.14, 7.42, 0.36, 0.046, 6.5, -11.5, 25.0, True, 2),
            (-0.82, 7.36, 0.48, 0.044, -5.0, 6.5, 39.0, True, 1),
            (-0.50, 7.44, 0.24, 0.052, 4.0, 3.5, 17.0, False, 3),   # guttered stub
            (-0.16, 7.38, 0.56, 0.044, -8.5, -7.0, 46.0, True, 0),
            (0.18, 7.34, 0.40, 0.048, 9.5, 8.0, 21.0, True, 1),
            (0.54, 7.42, 0.52, 0.045, -6.5, 10.0, 58.0, True, 2),
            (0.88, 7.36, 0.22, 0.054, -3.0, -4.5, 31.0, False, 3),  # guttered stub
            (1.16, 7.44, 0.44, 0.044, 7.5, -9.5, 13.0, True, 0),
        )

        cup_y = tray_y + 0.033
        for idx, (cx, cz, ch, cw, rx, rz, ry, is_lit, pal_i) in enumerate(candle_specs):
            add_single_votive_candle(
                lit,
                unlit,
                (cx, cup_y, cz),
                height=ch,
                width=cw,
                tilt_x=rx,
                tilt_z=rz,
                rot_y=ry,
                is_lit=is_lit,
                palette_idx=pal_i,
                drip_seed=idx,
                include_cup=True,
                cup_rgb=brass_cup,
                flame_specs_out=self._candle_flame_specs,
                phase=idx * 1.37,
                flame_scale=0.86 + (idx % 5) * 0.08,
            )

    def _build_dynamic_bell_and_motes(self) -> None:
        bronze_dk = (42, 56, 46)
        bronze_mid = (58, 76, 62)
        bronze_rim = (84, 78, 52)
        iron = (30, 34, 36)
        rope = (108, 96, 72)
        mote_gold = (212, 178, 86)
        mote_teal = (86, 152, 132)

        self._bell_pivot = Entity(parent=self._upper_root, position=(0.0, 10.2, 0.0))
        for sx in (-0.95, 0.95):
            self._box((sx, -1.25, 0.0), (0.18, 2.5, 0.18), iron, parent=self._bell_pivot)
        for by, bw, bh, bcol in (
            (-2.35, 1.4, 0.65, bronze_dk),
            (-3.05, 2.15, 0.95, bronze_mid),
            (-4.05, 2.95, 1.15, bronze_dk),
            (-4.95, 3.65, 0.78, bronze_rim),
        ):
            self._box((0.0, by, 0.0), (bw, bh, bw), bcol, parent=self._bell_pivot)
        self._box((0.0, -5.45, 0.0), (0.56, 0.72, 0.56), iron, parent=self._bell_pivot)
        self._box((0.0, -4.05, 0.0), (3.05, 0.16, 3.05), (104, 182, 162), emissive=True, parent=self._bell_pivot)
        self._box((0.0, -7.25, 0.0), (0.11, 4.2, 0.11), rope, parent=self._bell_pivot)

        for i in range(12):
            ang = i * (math.tau / 12.0)
            rad = 2.6 + (i % 3) * 1.9
            base_y = 1.4 + (i % 5) * 1.85
            mcol = mote_gold if i % 2 == 0 else mote_teal
            mote = self._box((math.cos(ang) * rad, base_y, math.sin(ang) * rad), (0.12, 0.12, 0.12), mcol, emissive=True, parent=self._upper_root)
            self._motes.append((mote, ang, rad, base_y, 0.65 + (i % 4) * 0.25))

        # Dynamic upright teardrop flames for each lit votive taper on the north pedestal
        self._candle_flames = spawn_candle_flames(self._upper_root, self._candle_flame_specs)

        # Soft warm ambient candlelight haze hovering over the votive cluster
        self._candle_halo = self._box(
            (0.0, 2.22, 7.78),
            (3.4, 1.35, 1.65),
            (255, 184, 68),
            emissive=True,
            alpha=22,
            parent=self._upper_root,
        )

    def _build_lower_undercroft(self) -> None:
        """Subterranean Sunken Undercroft chamber deep beneath the bell tower: gnarled cypress roots
        bursting through the dark stone vault, flooded cistern floor, half-buried sunken bronze bells,
        glowing pale-teal marsh lichen, and a heavy counterweight chain rising into the shaft above."""
        hx, hz, cy = BELL_SHRINE_HALF_X, BELL_SHRINE_HALF_Z, BELL_SHRINE_CEIL_Y
        lit, unlit = self._lower_lit, self._lower_unlit
        crypt_dk = (22, 28, 28)
        crypt_mid = (34, 42, 40)
        crypt_lt = (48, 56, 52)
        sludge = (18, 30, 24)
        water_deep = (18, 32, 28)
        root_dk = (44, 34, 24)
        root_mid = (62, 48, 34)
        lichen_glow = (78, 196, 174)
        candle_glow = (212, 168, 78)
        bronze_sunk = (44, 62, 52)
        iron = (30, 34, 38)

        # Flooded subterranean cistern floor + north-south damp flagstone causeway
        self._box((0.0, -0.32, 0.0), (hx * 2.0 + 0.8, 0.34, hz * 2.0 + 0.8), crypt_dk, parent=lit)
        self._box((0.0, -0.11, 0.0), (hx * 2.0, 0.04, hz * 2.0), water_deep, emissive=True, parent=unlit)
        self._box((0.0, -0.04, -5.85), (4.0, 0.12, 7.1), crypt_mid, parent=lit)
        self._box((0.0, -0.04, 5.85), (4.0, 0.12, 7.1), crypt_mid, parent=lit)

        # Dark perimeter crypt walls + algae waterline + vaulted ceiling with central elevator shaft opening!
        wall_t = 0.55
        self._box((0.0, cy * 0.5, hz + wall_t * 0.5), (hx * 2.0 + 1.2, cy, wall_t), crypt_dk, parent=lit)
        self._box((0.0, cy * 0.5, -hz - wall_t * 0.5), (hx * 2.0 + 1.2, cy, wall_t), crypt_dk, parent=lit)
        self._box((-hx - wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.2), crypt_dk, parent=lit)
        self._box((hx + wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.2), crypt_dk, parent=lit)
        for wz in (hz - 0.05, -hz + 0.05):
            self._box((0.0, 1.0, wz), (hx * 2.0, 2.1, 0.12), sludge, parent=lit)
        for wx in (-hx + 0.05, hx - 0.05):
            self._box((wx, 1.0, 0.0), (0.12, 2.1, hz * 2.0), sludge, parent=lit)

        # Ceiling slabs framing the dark open vertical shaft directly overhead!
        self._box((0.0, cy + 0.18, 6.2), (hx * 2.0 + 1.0, 0.44, 7.6), crypt_dk, parent=lit)
        self._box((0.0, cy + 0.18, -6.2), (hx * 2.0 + 1.0, 0.44, 7.6), crypt_dk, parent=lit)
        self._box((-6.2, cy + 0.18, 0.0), (7.6, 0.44, 5.0), crypt_dk, parent=lit)
        self._box((6.2, cy + 0.18, 0.0), (7.6, 0.44, 5.0), crypt_dk, parent=lit)
        # Pitch-black vertical shaft throat rising above the ceiling opening + heavy counterweight chain!
        self._box((0.0, cy + 2.8, 0.0), (4.8, 5.2, 4.8), (8, 12, 12), emissive=True, parent=unlit)
        self._box((0.0, cy * 0.5 + 1.4, 0.0), (0.14, cy + 1.0, 0.14), iron, parent=lit)  # Counterweight chain
        self._box((0.0, 1.55, 0.0), (0.28, 0.36, 0.28), (74, 96, 86), parent=lit)        # Pull-ring handle

        # 4 massive corner cistern piers tangled in gnarled descending cypress roots & glowing lichen
        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                px, pz = sx * 7.2, sz * 7.2
                self._box((px, cy * 0.5, pz), (2.6, cy, 2.6), crypt_mid, parent=lit)
                # Gnarled giant swamp roots bursting down through the ceiling and wrapping the piers
                self._box((px - sx * 1.15, cy * 0.68, pz - sz * 0.5), (0.62, 6.8, 0.62), root_dk, rot=(12 * sz, 0, -14 * sx), parent=lit)
                self._box((px - sx * 0.5, cy * 0.42, pz - sz * 1.15), (0.48, 5.4, 0.48), root_mid, rot=(-10 * sz, 0, 10 * sx), parent=lit)
                # Glowing pale-teal marsh-lichen veins clinging to the wet piers
                self._box((px - sx * 1.32, 2.2, pz - sz * 0.4), (0.12, 1.4, 0.48), lichen_glow, emissive=True, parent=unlit)
                self._box((px - sx * 0.4, 4.6, pz - sz * 1.32), (0.48, 1.1, 0.12), lichen_glow, emissive=True, parent=unlit)

        # Two ancient half-buried sunken bronze bells tilted sideways in the flooded E/W alcoves!
        for side in (-1.0, 1.0):
            bx = side * 5.5
            self._box((bx, 0.85, 0.0), (2.0, 1.8, 2.0), bronze_sunk, rot=(14.0, 18.0 * side, 26.0 * side), parent=lit)
            self._box((bx + side * 0.15, 0.45, 0.0), (2.4, 0.65, 2.4), (62, 74, 54), rot=(14.0, 18.0 * side, 26.0 * side), parent=lit)
            self._box((bx - side * 0.9, 1.25, 0.4), (0.28, 0.55, 0.28), lichen_glow, emissive=True, parent=unlit)

        # North Desecrated Fane Portal Archway (weathered stone monument gate + black-obsidian shards + inverted bells!)
        self._box((-2.15, 2.65, hz - 0.35), (1.05, 5.3, 1.15), crypt_lt, parent=lit)
        self._box((2.15, 2.65, hz - 0.35), (1.05, 5.3, 1.15), crypt_lt, parent=lit)
        self._box((0.0, 5.45, hz - 0.35), (5.5, 0.95, 1.30), crypt_lt, parent=lit)
        self._box((0.0, 6.25, hz - 0.35), (3.4, 0.72, 1.05), crypt_mid, parent=lit)
        # Shadowed eerie Astral-violet & swamp-teal portal threshold
        self._box((0.0, 2.45, hz - 0.08), (3.2, 4.9, 0.22), (24, 16, 42), emissive=True, parent=unlit)
        self._box((0.0, 2.45, hz - 0.16), (2.2, 3.8, 0.14), (92, 46, 148), emissive=True, parent=unlit)
        self._box((0.0, 2.45, hz - 0.22), (1.2, 2.6, 0.08), (64, 158, 144), emissive=True, parent=unlit)
        # Jagged black-obsidian Astral shards & flanking inverted bronze bells framing the portal
        for side in (-1.0, 1.0):
            self._box((side * 2.55, 3.4, hz - 0.95), (0.32, 1.65, 0.32), (18, 16, 26), rot=(12.0, 0.0, side * -18.0), parent=lit)
            self._box((side * 2.55, 3.4, hz - 0.95), (0.12, 1.25, 0.36), (146, 72, 224), rot=(12.0, 0.0, side * -18.0), emissive=True, parent=unlit)
            # Upside-down bronze bell hovering beside each portal jamb
            self._box((side * 3.25, 2.35, hz - 1.35), (0.72, 0.42, 0.72), bronze_sunk, parent=lit)
            self._box((side * 3.25, 2.72, hz - 1.35), (0.98, 0.34, 0.98), (74, 88, 66), parent=lit)
            self._box((side * 3.25, 3.05, hz - 1.35), (0.24, 0.24, 0.24), (156, 86, 232), emissive=True, parent=unlit)

    def _build_lower_motes(self) -> None:
        for i in range(12):
            ang = i * (math.tau / 12.0)
            rad = 2.8 + (i % 3) * 2.0
            base_y = 1.2 + (i % 5) * 1.9
            mcol = (84, 212, 188) if i % 2 == 0 else (142, 224, 156)
            mote = self._box((math.cos(ang) * rad, base_y, math.sin(ang) * rad), (0.12, 0.12, 0.12), mcol, emissive=True, parent=self._lower_root)
            self._lower_motes.append((mote, ang, rad, base_y, 0.55 + (i % 4) * 0.22))

    def _build_shaft_sleeve(self) -> None:
        """Deep vertical granite shaft + 12 scrolling rib-rings + mist streaks conveying immense depth."""
        wall_col = (22, 28, 25)
        ring_col = (42, 48, 44)
        moss_col = (32, 54, 34)
        sconce_col = (206, 154, 58)
        lichen_col = (72, 182, 160)
        iron = (32, 36, 40)

        # 4 tall vertical granite shaft walls stretching deep above & below the bare elevator slab
        for sx in (-3.25, 3.25):
            self._box((sx, 4.0, 0.0), (0.45, 44.0, 7.0), wall_col, parent=self._shaft_root)
        for sz in (-3.25, 3.25):
            self._box((0.0, 4.0, sz), (7.0, 44.0, 0.45), wall_col, parent=self._shaft_root)
        # Distant pitch-black abyss caps far below & above
        self._box((0.0, -17.8, 0.0), (7.0, 0.4, 7.0), (6, 10, 8), emissive=True, parent=self._shaft_root)
        self._box((0.0, 25.8, 0.0), (7.0, 0.4, 7.0), (6, 10, 8), emissive=True, parent=self._shaft_root)
        # Vertical rusted iron counterweight chains running the full depth of the shaft corners
        for sx in (-2.55, 2.55):
            for sz in (-2.55, 2.55):
                self._box((sx, 4.0, sz), (0.12, 44.0, 0.12), iron, parent=self._shaft_root)

        # 12 repeating granite rib-rings + damp moss & sparse dim sconces stretching into the depths
        for i in range(self._SHAFT_RING_COUNT):
            r_piv = Entity(parent=self._shaft_root, position=(0.0, -12.0 + i * self._SHAFT_RING_SPACING, 0.0))
            self._box((0.0, 0.0, 2.95), (6.2, 0.44, 0.46), ring_col, parent=r_piv)
            self._box((0.0, 0.0, -2.95), (6.2, 0.44, 0.46), ring_col, parent=r_piv)
            self._box((2.95, 0.0, 0.0), (0.46, 0.44, 6.2), ring_col, parent=r_piv)
            self._box((-2.95, 0.0, 0.0), (0.46, 0.44, 6.2), ring_col, parent=r_piv)
            self._box((-2.85, -0.58, 0.8 if i % 2 == 0 else -0.8), (0.18, 1.25, 0.85), moss_col, parent=r_piv)
            self._box((2.85, 0.48, -0.7 if i % 2 == 0 else 0.7), (0.18, 1.05, 0.75), moss_col, parent=r_piv)
            if i % 3 == 0:
                scol = sconce_col if i % 6 == 0 else lichen_col
                self._box((0.0, 0.36, 2.86), (0.32, 0.42, 0.16), scol, emissive=True, parent=r_piv)
                self._box((0.0, 0.36, -2.86), (0.32, 0.42, 0.16), scol, emissive=True, parent=r_piv)
            self._shaft_rings.append(r_piv)

        # 12 slow dripping-water / subterranean mist streaks drifting past the granite slab edges
        for i in range(12):
            ang = i * (math.tau / 12.0) + 0.25
            rad = 2.25 + (i % 2) * 0.35
            st = self._box(
                (math.cos(ang) * rad, -8.0 + i * 2.1, math.sin(ang) * rad),
                (0.055, 0.75, 0.055),
                (108, 142, 128),
                emissive=True,
                alpha=105,
                parent=self._shaft_root,
            )
            self._shaft_streaks.append((st, math.cos(ang) * rad, math.sin(ang) * rad, i * 2.1))

    def ring_bell(self) -> None:
        """Start a dramatic resonant bell swing inside the upper belfry."""
        self._bell_swing_amp = 14.0

    def sync_level_visibility(self) -> None:
        """Show the active chamber (upper belfry or lower undercroft) when elevator is idle."""
        is_upper = self.data.level == "upper"
        self._upper_root.enabled = is_upper
        self._lower_root.enabled = not is_upper
        self._upper_root.y = 0.0
        self._lower_root.y = 0.0
        self._shaft_root.enabled = False
        self._elev_platform.position = (0.0, 0.0, 0.0)

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        if active:
            self.sync_level_visibility()

    def destroy(self) -> None:
        """Detach interior lights and destroy the bell-shrine 3D root."""
        destroy_scene_light(getattr(self, "_amb", None))
        destroy_scene_light(getattr(self, "_dir", None))
        self._motes.clear()
        self._candle_flames.clear()
        self._lower_motes.clear()
        self._shaft_rings.clear()
        self._shaft_streaks.clear()
        if self.root is not None:
            destroy(self.root)
            self.root = None

    def update(self, dt: float, elapsed: float) -> None:
        """Animate the elevator ride and the shrine's ambient effects."""
        if not self.root.enabled:
            return

        # 1. Animate vertical shaft elevator ride when descending or ascending!
        if self.data.is_riding_elevator:
            prog = self.data.elevator_progress
            descending = self.data.elevator_state == "descending"
            sign = 1.0 if descending else -1.0  # +1 scrolls shaft UP (feeling of going DOWN)

            # Slow, weighty granite stone shudder on the bare elevator platform
            shudder = math.sin(elapsed * 26.0) * 0.014 * math.sin(math.pi * prog)
            self._elev_platform.position = (shudder, 0.0, math.cos(elapsed * 21.0) * 0.011 * math.sin(math.pi * prog))

            if prog < 0.07:
                # Phase 1 (~1.4s): Slow heavy granite detach as departure chamber rises/sinks away
                t = prog / 0.07
                ease = t * t
                if descending:
                    self._upper_root.enabled = True
                    self._lower_root.enabled = False
                    self._upper_root.y = ease * 9.5
                else:
                    self._lower_root.enabled = True
                    self._upper_root.enabled = False
                    self._lower_root.y = -ease * 9.5
                self._shaft_root.enabled = t > 0.35
            elif prog < 0.93:
                # Phase 2 (~17.2s): Long, steady descent/ascent down the deep granite shaft!
                self._upper_root.enabled = False
                self._lower_root.enabled = False
                self._shaft_root.enabled = True
            else:
                # Phase 3 (~1.4s): Shaft opens & destination chamber settles slowly flush with the granite slab
                t = (prog - 0.93) / 0.07
                rem = (1.0 - t) ** 2
                self._shaft_root.enabled = t < 0.55
                if descending:
                    self._upper_root.enabled = False
                    self._lower_root.enabled = True
                    self._lower_root.y = -rem * 9.5
                else:
                    self._lower_root.enabled = False
                    self._upper_root.enabled = True
                    self._upper_root.y = rem * 9.5

            # Steady heavy granite counterweight scroll speed (~20s total trip)
            speed = (1.55 + 2.45 * min(1.0, math.sin(math.pi * prog) * 1.45)) * sign
            span = self._SHAFT_RING_COUNT * self._SHAFT_RING_SPACING
            self._shaft_scroll = (self._shaft_scroll + speed * dt) % span
            for i, ring in enumerate(self._shaft_rings):
                ry = ((i * self._SHAFT_RING_SPACING + self._shaft_scroll) % span) - 13.5
                ring.y = ry
            for st, sx, sz, phase_y in self._shaft_streaks:
                sy = ((phase_y + self._shaft_scroll * 1.15) % 24.0) - 9.0
                st.position = (sx, sy, sz)
        else:
            # Ensure settled idle chamber visibility
            is_upper = self.data.level == "upper"
            if self._shaft_root.enabled or self._upper_root.enabled != is_upper or self._lower_root.enabled == is_upper:
                self.sync_level_visibility()

        # 2. Animate upper belfry bell & motes
        if self._upper_root.enabled and self._bell_pivot is not None:
            if self._bell_swing_amp > 0.05:
                self._bell_phase += dt * 3.8
                self._bell_swing_amp *= max(0.0, 1.0 - dt * 0.35)
                self._bell_pivot.rotation_z = math.sin(self._bell_phase) * self._bell_swing_amp
            else:
                self._bell_pivot.rotation_z = math.sin(elapsed * 0.75) * 1.1
            for mote, ang, rad, base_y, spd in self._motes:
                cur_ang = ang + elapsed * 0.22 * spd
                mote.position = (
                    math.cos(cur_ang) * rad,
                    base_y + math.sin(elapsed * 1.4 * spd + ang) * 0.45,
                    math.sin(cur_ang) * rad,
                )
                p = 0.85 + 0.35 * math.sin(elapsed * 4.5 + ang * 2.0)
                mote.scale = (0.12 * p, 0.12 * p, 0.12 * p)

            # Organic multi-harmonic flicker & damp-draft sway for the pedestal votive candles
            animate_candle_flames(self._candle_flames, elapsed)
            if self._candle_halo is not None:
                hp = 1.0 + 0.045 * math.sin(elapsed * 7.8) + 0.025 * math.sin(elapsed * 13.7)
                self._candle_halo.scale = (3.4 * hp, 1.35 * hp, 1.65 * hp)

        # 3. Animate lower undercroft bioluminescent motes
        if self._lower_root.enabled:
            for mote, ang, rad, base_y, spd in self._lower_motes:
                cur_ang = ang - elapsed * 0.18 * spd
                mote.position = (
                    math.cos(cur_ang) * rad,
                    base_y + math.sin(elapsed * 1.2 * spd + ang) * 0.38,
                    math.sin(cur_ang) * rad,
                )
                p = 0.85 + 0.32 * math.sin(elapsed * 3.6 + ang * 2.0)
                mote.scale = (0.12 * p, 0.12 * p, 0.12 * p)
