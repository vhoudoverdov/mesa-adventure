"""3D Ursina interior scene for the Sunken Bell-Shrine (oversized ruined bell tower in Lantern Fen)."""
from __future__ import annotations

import math

from ursina import AmbientLight, DirectionalLight, Entity, Vec4, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.bell_shrine_data import (
    BELL_SHRINE_CEIL_Y,
    BELL_SHRINE_HALF_X,
    BELL_SHRINE_HALF_Z,
    BellShrineWorldData,
)


class BellShrineScene:
    """Soaring, vine-draped ruined bell-tower interior: shallow flooded floor basins, raised mossy
    flagstone walkways, tiered timber belfry scaffolding, a colossal swinging verdigris-bronze bell
    suspended overhead on rusted chains, warm marsh lanterns, and drifting firefly motes."""

    def __init__(self, data: BellShrineWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self._lit_root = Entity(parent=self.root)
        self._unlit_root = Entity(parent=self.root)

        self._amb = AmbientLight(parent=self.root, color=Vec4(0.18, 0.22, 0.19, 1.0))
        self._dir = DirectionalLight(parent=self.root, shadows=False, color=Vec4(0.34, 0.40, 0.35, 1.0))
        self._dir.look_at((0.25, -1.0, 0.30))

        self._bell_pivot: Entity | None = None
        self._bell_swing_amp: float = 0.0
        self._bell_phase: float = 0.0
        self._motes: list[tuple[Entity, float, float, float, float]] = []

        self._build_architecture()
        self._lit_root.combine(auto_destroy=True)
        self._unlit_root.combine(auto_destroy=True)
        self._build_dynamic_bell_and_motes()

    def _box(
        self,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        *,
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
        alpha: int | None = None,
        parent: Entity | None = None,
    ) -> Entity:
        par = parent if parent is not None else (self._unlit_root if emissive else self._lit_root)
        col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
        return Entity(
            parent=par,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=col,
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    def _build_architecture(self) -> None:
        hx, hz, cy = BELL_SHRINE_HALF_X, BELL_SHRINE_HALF_Z, BELL_SHRINE_CEIL_Y
        stone_dk = (30, 36, 32)       # Damp, moldering charcoal-olive masonry
        stone_mid = (44, 50, 44)      # Waterlogged stone
        stone_lt = (60, 66, 56)       # Weathered lichen-stained stone
        sludge_band = (26, 38, 22)    # Dark algae/water-line stain along lower walls
        moss_dk = (28, 52, 30)        # Dark stagnant mildew & wet swamp moss
        moss_lt = (42, 68, 38)
        timber_dk = (38, 28, 20)      # Rotting waterlogged belfry timber
        timber_mid = (52, 38, 26)
        water_col = (28, 42, 24)      # Dark murky green-brown stagnant swamp water
        lantern_warm = (224, 158, 62) # Dim warm oil-lantern glow in the gloom
        mist_dim = (62, 82, 72)       # Overcast dim swamp light through narrow lancets
        iron = (30, 34, 36)

        # Shallow stagnant dark green-brown swamp floor + damp sunken flagstone walkways & central dais
        self._box((0.0, -0.32, 0.0), (hx * 2.0 + 0.8, 0.34, hz * 2.0 + 0.8), stone_dk)
        self._box((0.0, -0.11, 0.0), (hx * 2.0, 0.04, hz * 2.0), water_col, emissive=True)
        # Waterlogged mossy flagstone walkways & central dais
        self._box((0.0, -0.04, 0.0), (4.4, 0.12, hz * 2.0 - 0.6), stone_mid)
        self._box((0.0, -0.04, 0.0), (hx * 2.0 - 0.6, 0.12, 4.4), stone_mid)
        self._box((0.0, 0.02, 0.0), (6.6, 0.14, 6.6), stone_lt)
        self._box((0.0, 0.06, 0.0), (4.6, 0.10, 4.6), stone_mid, rot=(0.0, 45.0, 0.0))
        # Dark stagnant duckweed / mossy pads & rotting driftwood floating in the flooded corner basins
        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                self._box((sx * 4.4, -0.07, sz * 4.4), (1.05, 0.04, 0.95), moss_dk, rot=(0.0, 28.0 * sx, 0.0))
                self._box((sx * 5.2, -0.04, sz * 3.6), (0.34, 0.10, 1.35), timber_dk, rot=(0.0, 42.0 * sz, 6.0))

        # Soaring damp ruined bell-tower perimeter stone walls + dark water-stained algae band around the base
        wall_t = 0.55
        self._box((0.0, cy * 0.5, hz + wall_t * 0.5), (hx * 2.0 + 1.2, cy, wall_t), stone_dk)
        self._box((0.0, cy * 0.5, -hz - wall_t * 0.5), (hx * 2.0 + 1.2, cy, wall_t), stone_dk)
        self._box((-hx - wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.2), stone_dk)
        self._box((hx + wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.2), stone_dk)
        # Waterlogged dark-green algae stain band wrapping the bottom 2.0u of all walls
        self._box((0.0, 0.95, hz - 0.04), (hx * 2.0, 2.0, 0.12), sludge_band)
        self._box((0.0, 0.95, -hz + 0.04), (hx * 2.0, 2.0, 0.12), sludge_band)
        self._box((-hx + 0.04, 0.95, 0.0), (0.12, 2.0, hz * 2.0), sludge_band)
        self._box((hx - 0.04, 0.95, 0.0), (0.12, 2.0, hz * 2.0), sludge_band)
        # Overhead rotting timber roof vaulting & dark belfry rafters
        self._box((0.0, cy + 0.22, 0.0), (hx * 2.0 + 1.2, 0.44, hz * 2.0 + 1.2), (20, 24, 22))
        for bz in (-6.0, -2.0, 2.0, 6.0):
            self._box((0.0, cy - 0.55, bz), (hx * 2.0, 0.48, 0.52), timber_dk)
        for bx in (-6.0, 6.0):
            self._box((bx, cy - 0.95, 0.0), (0.48, 0.44, hz * 2.0), timber_dk)

        # 4 massive corner stone buttress piers draped in dark hanging mildew & damp swamp vines
        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                px, pz = sx * 7.5, sz * 7.5
                self._box((px, cy * 0.5, pz), (2.4, cy, 2.4), stone_mid)
                self._box((px - sx * 0.65, 1.15, pz - sz * 0.65), (1.35, 2.3, 1.35), sludge_band)
                self._box((px - sx * 1.15, cy * 0.62, pz - sz * 0.4), (0.18, 3.8, 0.55), moss_lt)
                self._box((px - sx * 0.4, cy * 0.48, pz - sz * 1.15), (0.55, 3.1, 0.18), moss_dk)

        # Tall narrow gothic lancet window slits letting dim overcast swamp gloom filter in
        for wy in (4.8, 8.8):
            for wx in (-4.0, 4.0):
                self._box((wx, wy, hz - 0.06), (1.05, 2.6, 0.14), mist_dim, emissive=True)
                self._box((wx, wy, hz - 0.12), (0.14, 2.6, 0.16), iron)
            for wz in (-4.0, 4.0):
                self._box((-hx + 0.06, wy, wz), (0.14, 2.6, 1.05), mist_dim, emissive=True)
                self._box((hx - 0.06, wy, wz), (0.14, 2.6, 1.05), mist_dim, emissive=True)

        # Multi-tiered rotting timber belfry scaffolding balconies climbing the upper walls
        for tier_y, side in ((4.2, -1.0), (7.0, 1.0), (9.6, -1.0)):
            self._box((side * (hx - 1.35), tier_y, 0.0), (2.3, 0.24, 11.4), timber_mid)
            self._box((side * (hx - 2.35), tier_y + 0.62, 0.0), (0.14, 0.14, 11.2), timber_dk)
            for pz in (-4.8, -1.6, 1.6, 4.8):
                self._box((side * (hx - 2.35), tier_y - 1.2, pz), (0.26, 2.4, 0.26), timber_dk)

        # North moldering stone altar with dim iron marsh-lanterns
        self._box((0.0, 0.65, 7.8), (3.6, 1.30, 1.8), stone_lt)
        self._box((0.0, 1.36, 7.8), (3.9, 0.18, 2.0), moss_dk)
        for lx in (-1.35, 0.0, 1.35):
            self._box((lx, 1.82, 7.75), (0.42, 0.72, 0.42), iron)
            self._box((lx, 1.82, 7.75), (0.26, 0.42, 0.26), lantern_warm, emissive=True)

        # South exit archway leading back out to the flooded boardwalk in Lantern Fen
        self._box((-1.65, 2.1, -hz + 0.15), (0.65, 4.2, 0.75), stone_lt)
        self._box((1.65, 2.1, -hz + 0.15), (0.65, 4.2, 0.75), stone_lt)
        self._box((0.0, 4.35, -hz + 0.15), (4.0, 0.65, 0.85), stone_lt)
        self._box((0.0, 2.0, -hz + 0.06), (2.6, 3.8, 0.16), (34, 58, 48), emissive=True)
        for sx in (-2.4, 2.4):
            self._box((sx, 1.5, -hz + 1.2), (0.16, 3.0, 0.16), iron)
            self._box((sx, 2.85, -hz + 1.55), (0.30, 0.40, 0.30), lantern_warm, emissive=True)

        # Heavy overhead belfry yoke beam supporting the colossal bell
        self._box((0.0, 10.6, 0.0), (hx * 1.9, 0.72, 0.85), timber_dk)
        self._box((0.0, 10.6, 0.0), (0.85, 0.72, hz * 1.9), timber_dk)

    def _build_dynamic_bell_and_motes(self) -> None:
        bronze_dk = (42, 56, 46)      # Dark oxidized verdigris-patina bronze
        bronze_mid = (58, 76, 62)
        bronze_rim = (84, 78, 52)     # Tarnished damp bronze lip
        iron = (30, 34, 36)
        rope = (108, 96, 72)
        mote_gold = (212, 178, 86)
        mote_teal = (86, 152, 132)

        self._bell_pivot = Entity(parent=self.root, position=(0.0, 10.2, 0.0))
        # Twin rusted iron chains suspending the colossal bell
        for sx in (-0.95, 0.95):
            Entity(
                parent=self._bell_pivot,
                model="cube",
                position=(sx, -1.25, 0.0),
                scale=(0.18, 2.5, 0.18),
                color=color.rgb32(*iron),
                shader=lit_with_shadows_shader,
            )
        # Colossal tiered verdigris-bronze Sunken Bell (~3.4u tall, 3.8u wide!)
        for by, bw, bh, bcol in (
            (-2.35, 1.4, 0.65, bronze_dk),
            (-3.05, 2.15, 0.95, bronze_mid),
            (-4.05, 2.95, 1.15, bronze_dk),
            (-4.95, 3.65, 0.78, bronze_rim),
        ):
            Entity(
                parent=self._bell_pivot,
                model="cube",
                position=(0.0, by, 0.0),
                scale=(bw, bh, bw),
                color=color.rgb32(*bcol),
                shader=lit_with_shadows_shader,
            )
        # Heavy iron clapper + glowing cyan-gold rune band etched around bell waist
        Entity(
            parent=self._bell_pivot,
            model="cube",
            position=(0.0, -5.45, 0.0),
            scale=(0.56, 0.72, 0.56),
            color=color.rgb32(*iron),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self._bell_pivot,
            model="cube",
            position=(0.0, -4.05, 0.0),
            scale=(3.05, 0.16, 3.05),
            color=color.rgb32(138, 226, 206),
            shader=unlit_shader,
            unlit=True,
        )
        # Weathered hemp bell-rope hanging down to the central dais
        Entity(
            parent=self._bell_pivot,
            model="cube",
            position=(0.0, -7.25, 0.0),
            scale=(0.11, 4.2, 0.11),
            color=color.rgb32(*rope),
            shader=lit_with_shadows_shader,
        )

        # Floating golden-teal firefly / lantern motes drifting softly upward inside the tower
        for i in range(12):
            ang = i * (math.tau / 12.0)
            rad = 2.6 + (i % 3) * 1.9
            base_y = 1.4 + (i % 5) * 1.85
            mcol = mote_gold if i % 2 == 0 else mote_teal
            mote = Entity(
                parent=self.root,
                model="cube",
                position=(math.cos(ang) * rad, base_y, math.sin(ang) * rad),
                scale=(0.12, 0.12, 0.12),
                color=color.rgb32(*mcol),
                shader=unlit_shader,
                unlit=True,
            )
            self._motes.append((mote, ang, rad, base_y, 0.65 + (i % 4) * 0.25))

    def ring_bell(self) -> None:
        """Start a dramatic resonant bell swing inside the ruined tower."""
        self._bell_swing_amp = 14.0

    def set_active(self, active: bool) -> None:
        self.root.enabled = active

    def update(self, dt: float, elapsed: float) -> None:
        if not self.root.enabled:
            return
        if self._bell_pivot is not None:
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
