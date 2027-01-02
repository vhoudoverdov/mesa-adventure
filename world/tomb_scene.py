"""Ursina 3D dynamic room renderer for the 25-room roguelike Sunken Sun Tomb.

Renders only ONE room at a time, batching all static sandstone architecture (floor tiles,
carved walls, doorways, columns, ceiling beams, and room centerpieces) into 2 GPU draw calls
so every chamber runs at a locked 60 FPS with moody Indiana Jones torchlight.
"""
from __future__ import annotations

import math

from ursina import Entity, Texture, Vec3, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.mining import MiningSession
from assets.professions.mining_visuals import OreDepositNodeVisual
from world.terrain_shader import terrain_detail_shader
from world.candle_props import (
    FlameSpec,
    add_votive_candle_cluster,
    add_waxen_monolith,
    animate_candle_flames,
    spawn_candle_flames,
)
from world.statue_props import add_orthodox_statue
from world.fog_gate import get_monolith_glyph_texture, get_swirling_fog_texture, swirling_fog_uv_offset
from world.indoor_cutaway import WALL_KEYS, WALL_LOW_SCALE, classify_box, hidden_walls, occluding_pillars
from world.mesh_utils import batch_static_bucket
from world.tomb_dungeon import OVERWORLD_EXIT_ID, TombDungeon, TombRoomSpec, TombRoomWorldData
from world.tomb_layouts import sample_floor_zones


def _batch_room_bucket(bucket: Entity, emissive: bool = False, lit_shader=None) -> None:
    """Combine static room geometry into 1 GPU draw call with NaN-safe flat face normals."""
    batch_static_bucket(bucket, emissive=emissive, lit_shader=lit_shader, name="tomb_room_batch")


def _get_fog_gate_texture(size: int = 64) -> Texture:
    """Build and cache a seamless domain-warped smoky-gray fog-gate texture for sealed tomb doorways."""
    return get_swirling_fog_texture(
        "tomb_gray",
        trough_rgb=(54.0, 58.0, 70.0),
        body_rgb=(136.0, 138.0, 148.0),
        crest_rgb=(232.0, 228.0, 220.0),
        alpha_min=192.0,
        alpha_span=60.0,
        size=size,
    )


class TombScene:
    """Manages the 25-room TombDungeon and dynamically builds/renders the active room at 60 FPS."""

    def __init__(self, dungeon: TombDungeon, *, load_initial: bool = True) -> None:
        self.dungeon = dungeon
        self.root = Entity(enabled=False)

        self.current_room_id: int = 0
        self.active_spec: TombRoomSpec = dungeon.get_room(0)
        self.active_world: TombRoomWorldData = TombRoomWorldData(self.active_spec)

        self._room_root: Entity | None = None
        self._torch_flames: list[tuple[Entity, Entity, float]] = []
        self._wall_sconce_flames: dict[str, list[Entity]] = {}
        self._ore_visuals: list[OreDepositNodeVisual] = []
        self._idol_entity: Entity | None = None
        self._portal_rings: list[Entity] = []
        self._portal_sparks: list[tuple[Entity, float, float, float]] = []
        self._door_barriers: dict[str, dict] = {}
        self._grate_barrier_ents: dict[str, Entity] = {}
        self._astral_blinkers: list[list] = []
        self._astral_blink_accum: float = 0.0
        self._grotto_tide_plane: Entity | None = None
        self._grotto_tide_foam: Entity | None = None
        self._fane_bells: list[tuple[Entity, Entity, float, float]] = []
        self._candle_flame_specs: list[FlameSpec] = []
        self._candle_flames: list[tuple[Entity, float, float]] = []
        self._last_time_s: float = 0.0
        # Cutaway shells: tag -> batched entities (ceiling "C", walls "N/S/E/W", pillars "P<i>").
        self._shells: dict[str, list[Entity]] = {}
        self._shell_lit: dict[str, Entity] = {}
        self._shell_unlit: dict[str, Entity] = {}
        self._route_roots: tuple[Entity, Entity] | None = None
        self._cutaway_hidden: frozenset[str] = frozenset()
        self._wall_scale: dict[str, float] = {}
        self._saved_window_color = None

        if load_initial:
            self.load_room(0)

    def unload_room(self) -> None:
        """Destroy the currently built 3D room geometry while keeping `TombDungeon` progress intact."""
        if self._room_root is not None:
            destroy(self._room_root)
            self._room_root = None
        self._torch_flames.clear()
        self._wall_sconce_flames.clear()
        self._ore_visuals.clear()
        self._idol_entity = None
        self._portal_rings.clear()
        self._portal_sparks.clear()
        self._door_barriers.clear()
        self._grate_barrier_ents.clear()
        self._astral_blinkers.clear()
        self._astral_blink_accum = 0.0
        self._grotto_tide_plane = None
        self._grotto_tide_foam = None
        self._fane_bells.clear()
        self._candle_flame_specs.clear()
        self._candle_flames.clear()
        self._shells.clear()
        self._shell_lit.clear()
        self._shell_unlit.clear()
        self._route_roots = None
        self._cutaway_hidden = frozenset()
        self._wall_scale.clear()

    def open_grate_barriers(self, barrier_ids: list[str]) -> None:
        """Hide/raise iron grate portcullises once unbarred from the inside."""
        for bid in barrier_ids:
            ent = self._grate_barrier_ents.get(bid)
            if ent is not None:
                ent.enabled = False

    def destroy(self) -> None:
        """Tear down the active room and root entity."""
        self.unload_room()
        if self.root is not None:
            destroy(self.root)
            self.root = None

    def load_room(self, room_id: int) -> TombRoomWorldData:
        """Unload previous room geometry and build the batched 3D scene for `room_id`."""
        self.unload_room()

        self.current_room_id = room_id
        self.active_spec = self.dungeon.get_room(room_id)
        self.active_spec.visited = True
        self.active_world = TombRoomWorldData(self.active_spec)

        self._room_root = Entity(parent=self.root)
        lit_b = Entity(parent=self._room_root)
        unlit_b = Entity(parent=self._room_root)
        # Floor slab + flagstones batch separately with the soft-tonal ground detail shader
        self._ground_b = Entity(parent=self._room_root)

        self._route_roots = (lit_b, unlit_b)
        self._build_room_geometry(self.active_spec, lit_b, unlit_b)
        _batch_room_bucket(lit_b, emissive=False)
        _batch_room_bucket(unlit_b, emissive=True)
        for tag, bucket in self._shell_lit.items():
            _batch_room_bucket(bucket, emissive=False)
        for tag, bucket in self._shell_unlit.items():
            _batch_room_bucket(bucket, emissive=True)
        self._route_roots = None
        self._shells = {
            tag: [e for e in (self._shell_lit.get(tag), self._shell_unlit.get(tag)) if e is not None]
            for tag in set(self._shell_lit) | set(self._shell_unlit)
        }
        self._cutaway_hidden = frozenset()
        self._wall_scale.clear()
        self.update_cutaway(0.0, None, None, dt=10.0)
        _batch_room_bucket(self._ground_b, emissive=False, lit_shader=terrain_detail_shader)
        if self._candle_flame_specs:
            self._candle_flames = spawn_candle_flames(self._room_root, self._candle_flame_specs)

        # Build batched ore deposit nodes for this room
        for dep in self.active_spec.ore_deposits:
            self._ore_visuals.append(OreDepositNodeVisual(dep, parent=self._room_root))

        return self.active_world

    def _box(
        self,
        parent: Entity,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
    ) -> Entity:
        if self._route_roots is not None and (parent is self._route_roots[0] or parent is self._route_roots[1]):
            sp = self.active_spec
            tag = classify_box(pos, scale, sp.half_x, sp.half_z, sp.ceil_y, sp.pillar_coords)
            if tag is not None:
                lit_parent = parent is self._route_roots[0]
                table = self._shell_lit if lit_parent else self._shell_unlit
                bucket = table.get(tag)
                if bucket is None:
                    bucket = Entity(parent=self._room_root)
                    table[tag] = bucket
                parent = bucket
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

    def _build_room_geometry(self, spec: TombRoomSpec, lit_b: Entity, unlit_b: Entity) -> None:
        """Build one dungeon room: floor, elevation and water zones, walls, doors and theme dressing."""
        hx, hz, cy = spec.half_x, spec.half_z, spec.ceil_y
        is_cavern = spec.theme == "echoing_caverns"
        is_ossuary = spec.theme == "the_ossuary"
        is_keep = spec.theme == "shattered_keep"
        is_grotto = spec.theme == "smugglers_grotto"
        is_astral = spec.theme == "astral_realm"
        is_chapel = spec.theme == "forsaken_chapel"
        is_fane = spec.theme == "desecrated_fane"
        is_catacombs = spec.theme == "crownwatch_catacombs"
        is_valor = spec.theme == "valor"
        sand_dark, sand_mid, sand_warm = spec.palette
        sand_trim = (
            min(255, sand_warm[0] + (14 if is_keep else (26 if is_ossuary else (16 if is_cavern else 24)))),
            min(255, sand_warm[1] + (14 if is_keep else (24 if is_ossuary else (20 if is_cavern else 22)))),
            min(255, sand_warm[2] + (14 if is_keep else (18 if is_ossuary else (28 if is_cavern else 14)))),
        )
        gold_inlay = (
            (196, 46, 44)
            if is_keep
            else (
                (76, 232, 255)
                if is_astral
                else (
                    (244, 198, 68)
                    if is_grotto
                    else ((146, 78, 224) if is_fane else ((248, 176, 52) if is_ossuary else ((88, 224, 244) if is_cavern else (228, 178, 62))))
                )
            )
        )
        cap_orange = (232, 108, 36)
        stalk_cream = (224, 214, 192)
        keep_iron = (52, 54, 60)
        keep_banner = (168, 34, 36)
        keep_banner_dark = (118, 24, 28)
        bone_ivory = (224, 214, 190)
        bone_shade = (182, 170, 146)
        ossuary_amber = (248, 176, 52)
        timber_dark = (88, 62, 42)
        timber_mid = (114, 78, 50)

        # 1. Floor slab + tiled decking (cracked flagstones for Keep, bone-sandstone for Ossuary, slate for Caverns, sandstone for Tomb)
        floor_base = (
            (224, 212, 188)
            if is_valor
            else (
                (58, 60, 72)
                if is_chapel
                else (
                    (96, 102, 110)
                    if is_astral
                    else (
                        (40, 38, 38)
                        if is_keep
                        else (
                            (44, 62, 66)
                            if is_grotto
                            else ((18, 28, 24) if is_fane else ((66, 54, 44) if is_ossuary else ((34, 40, 50) if is_cavern else (82, 60, 44))))
                        )
                    )
                )
            )
        )
        has_recessed_floor = any(zn.kind in ("sunken_pit", "water_channel") for zn in spec.floor_zones)
        subfloor_y = -0.68 if has_recessed_floor else -0.30
        self._box(self._ground_b, (0.0, subfloor_y, 0.0), (hx * 2.0 + 1.6, 0.60, hz * 2.0 + 1.6), floor_base)
        if not is_astral:
            nx = int(math.floor(hx / 2.1))
            nz = int(math.floor(hz / 2.1))
            for ix in range(-nx, nx + 1):
                for iz in range(-nz, nz + 1):
                    fx, fz = ix * 2.1, iz * 2.1
                    if any(
                        ff.kind == "oasis_pool" and (fx - ff.x) ** 2 + (fz - ff.z) ** 2 < (2.2 * ff.scale) ** 2
                        for ff in spec.focal_features
                    ):
                        continue
                    if any(
                        zn.kind in ("water_channel", "sunken_pit", "terrace")
                        and zn.min_x - 0.6 <= fx <= zn.max_x + 0.6
                        and zn.min_z - 0.6 <= fz <= zn.max_z + 0.6
                        for zn in spec.floor_zones
                    ):
                        continue
                    if (is_keep or is_chapel or is_fane) and (ix * 7 + iz * 11 + spec.room_id) % (5 if is_fane else 9) == 0:
                        # Missing/cracked flagstone revealing dark broken subfloor or stagnant swamp water!
                        continue
                    tcol = sand_mid if (ix + iz) % 2 == 0 else (
                        max(20, sand_mid[0] - 16),
                        max(20, sand_mid[1] - 12),
                        max(20, sand_mid[2] - 8),
                    )
                    self._box(self._ground_b, (fx, 0.01, fz), (1.98, 0.04, 1.98), tcol)
        else:
            # Smooth seamless brushed metallic deckplate surface (no square tiles!)
            if not has_recessed_floor:
                self._box(lit_b, (0.0, 0.01, 0.0), (hx * 2.0 - 0.1, 0.03, hz * 2.0 - 0.1), (112, 118, 126))
                self._box(lit_b, (0.0, 0.025, 0.0), (hx * 1.92, 0.012, hz * 1.92), (124, 130, 138))

        # 1b. Elevation & Water-Channel Floor Zones (batched into static meshes — 0 extra draw calls)
        if spec.floor_zones:
            water_col = (
                (44, 186, 224)
                if (is_cavern or is_grotto)
                else ((48, 96, 78) if is_fane else ((34, 148, 178) if is_chapel else (42, 168, 196)))
            )
            curb_col = (44, 48, 62) if is_astral else sand_trim
            deck_col = (74, 82, 98) if is_astral else (timber_mid if (is_cavern or is_grotto) else sand_warm)
            pit_floor_col = (
                (52, 58, 72)
                if is_astral
                else (max(18, sand_dark[0] - 10), max(18, sand_dark[1] - 8), max(18, sand_dark[2] - 6))
            )
            for zn in spec.floor_zones:
                cx = 0.5 * (zn.min_x + zn.max_x)
                cz = 0.5 * (zn.min_z + zn.max_z)
                zw = max(0.2, zn.max_x - zn.min_x)
                zd = max(0.2, zn.max_z - zn.min_z)
                if zn.kind == "water_channel":
                    # Recessed canal bed & glowing water (or cyan circuitry conduit in Astral Realm)
                    if is_astral:
                        self._box(lit_b, (cx, -0.26, cz), (zw, 0.08, zd), (20, 22, 34))
                        if zw >= zd:
                            self._box(unlit_b, (cx, -0.20, cz), (zw - 0.4, 0.04, 0.34), (76, 224, 255), emissive=True)
                        else:
                            self._box(unlit_b, (cx, -0.20, cz), (0.34, 0.04, zd - 0.4), (76, 224, 255), emissive=True)
                    else:
                        self._box(unlit_b, (cx, -0.14, cz), (zw, 0.06, zd), water_col, emissive=True)
                    # Stone embankment curbs along the two long banks
                    if zw >= zd:
                        self._box(lit_b, (cx, 0.06, zn.min_z - 0.16), (zw, 0.18, 0.32), curb_col)
                        self._box(lit_b, (cx, 0.06, zn.max_z + 0.16), (zw, 0.18, 0.32), curb_col)
                    else:
                        self._box(lit_b, (zn.min_x - 0.16, 0.06, cz), (0.32, 0.18, zd), curb_col)
                        self._box(lit_b, (zn.max_x + 0.16, 0.06, cz), (0.32, 0.18, zd), curb_col)
                elif zn.kind == "bridge":
                    self._box(lit_b, (cx, 0.02, cz), (zw, 0.10, zd), deck_col)
                    # Low bridge side curbs along the span
                    if zd >= zw:
                        self._box(lit_b, (zn.min_x + 0.14, 0.14, cz), (0.22, 0.16, zd - 0.1), curb_col)
                        self._box(lit_b, (zn.max_x - 0.14, 0.14, cz), (0.22, 0.16, zd - 0.1), curb_col)
                    else:
                        self._box(lit_b, (cx, 0.14, zn.min_z + 0.14), (zw - 0.1, 0.16, 0.22), curb_col)
                        self._box(lit_b, (cx, 0.14, zn.max_z - 0.14), (zw - 0.1, 0.16, 0.22), curb_col)
                elif zn.kind == "terrace":
                    th = max(0.16, float(zn.y))
                    self._box(lit_b, (cx, th * 0.5, cz), (zw, th, zd), sand_dark)
                    self._box(lit_b, (cx, th - 0.02, cz), (zw - 0.14, 0.06, zd - 0.14), sand_mid)
                elif zn.kind == "high_ledge":
                    th = max(0.50, float(zn.y))
                    body_h = th - 0.16
                    # Stepped masonry plinth + proud cornice band + inset top deck (zero coplanar faces)
                    self._box(lit_b, (cx, body_h * 0.5, cz), (zw, body_h, zd), sand_dark)
                    self._box(lit_b, (cx, body_h + 0.07, cz), (zw + 0.08, 0.14, zd + 0.08), sand_trim)
                    self._box(lit_b, (cx, th - 0.01, cz), (zw - 0.14, 0.02, zd - 0.14), sand_mid)
                elif zn.kind == "sunken_pit":
                    self._box(self._ground_b, (cx, -0.44, cz), (zw, 0.06, zd), pit_floor_col)
                    # Retaining rim walls around the pit perimeter (flush with outer walkway at y=0.0)
                    rim_h = 0.44
                    rim_y = -0.21
                    self._box(lit_b, (cx, rim_y, zn.min_z - 0.16), (zw + 0.64, rim_h, 0.32), curb_col)
                    self._box(lit_b, (cx, rim_y, zn.max_z + 0.16), (zw + 0.64, rim_h, 0.32), curb_col)
                    self._box(lit_b, (zn.min_x - 0.16, rim_y, cz), (0.32, rim_h, zd), curb_col)
                    self._box(lit_b, (zn.max_x + 0.16, rim_y, cz), (0.32, rim_h, zd), curb_col)
                elif zn.kind == "stairs":
                    n_steps = 4
                    # The zone overlaps its terrace by 0.1 at the high end. Stop the treads at the
                    # terrace edge so the top step (same height as the platform) never shares a
                    # coplanar top face with the terrace slab (Z-fighting at the stair/platform border).
                    trim = 0.1 if zn.y_high > 0.2 else 0.0
                    s_lo = zn.min_x if zn.ramp_axis in ("E", "W") else zn.min_z
                    s_hi = zn.max_x if zn.ramp_axis in ("E", "W") else zn.max_z
                    if zn.ramp_axis in ("N", "E"):
                        s_hi -= trim  # high end is the max side
                    else:
                        s_lo += trim  # high end is the min side
                    run = s_hi - s_lo
                    for si in range(n_steps):
                        t0 = si / n_steps
                        t1 = (si + 1) / n_steps
                        tm = 0.5 * (t0 + t1)
                        sy_top = zn.y_low + (zn.y_high - zn.y_low) * t1
                        sy_bot = min(zn.y_low, sy_top - 0.14)
                        sh = max(0.08, sy_top - sy_bot)
                        sy_c = sy_bot + sh * 0.5
                        # Overlap deeper steps into the lower neighbour only; the last step ends flush.
                        pad = 0.02 if si < n_steps - 1 else 0.0
                        step_len = run / n_steps + pad
                        if zn.ramp_axis in ("N", "E"):
                            c = s_lo + run * tm + pad * 0.5
                        else:
                            c = s_hi - run * tm - pad * 0.5
                        if zn.ramp_axis in ("N", "S"):
                            self._box(lit_b, (cx, sy_c, c), (zw, sh, step_len), curb_col)
                        else:
                            self._box(lit_b, (c, sy_c, cz), (step_len, sh, zd), curb_col)
        # 1c. Layout-Driven Floor Runners & Surface Bleed (batched into static meshes — 0 extra draw calls)
        runner_col = (
            (132, 34, 38)
            if (is_keep or is_catacombs)
            else (
                (96, 44, 134)
                if (is_chapel or is_fane)
                else (
                    (156, 108, 42)
                    if is_ossuary
                    else (
                        (54, 104, 124)
                        if (is_cavern or is_grotto)
                        else ((58, 92, 118) if is_astral else (142, 48, 36))
                    )
                )
            )
        )
        runner_trim = (84, 242, 255) if is_astral else (ossuary_amber if is_ossuary else gold_inlay)
        if spec.layout_id == "colonnade_nave" and not spec.floor_zones and not is_valor:
            ew_runner = (("E" in spec.doors or "W" in spec.doors) and not ("N" in spec.doors and "S" in spec.doors)) or (hx > hz + 1.2)
            if ew_runner:
                rlen = max(4.0, hx * 1.65)
                self._box(self._ground_b, (0.0, 0.032, 0.0), (rlen, 0.018, 2.35), runner_col)
                self._box(self._ground_b, (0.0, 0.044, -1.04), (rlen - 0.1, 0.014, 0.14), runner_trim)
                self._box(self._ground_b, (0.0, 0.044, 1.04), (rlen - 0.1, 0.014, 0.14), runner_trim)
            else:
                rlen = max(4.0, hz * 1.65)
                self._box(self._ground_b, (0.0, 0.032, 0.0), (2.35, 0.018, rlen), runner_col)
                self._box(self._ground_b, (-1.04, 0.044, 0.0), (0.14, 0.014, rlen - 0.1), runner_trim)
                self._box(self._ground_b, (1.04, 0.044, 0.0), (0.14, 0.014, rlen - 0.1), runner_trim)
        elif spec.layout_id == "split_terrace":
            stair_zn = next((z for z in spec.floor_zones if z.kind == "stairs"), None)
            if stair_zn is not None:
                if stair_zn.ramp_axis == "N":
                    rlen = max(2.0, stair_zn.min_z - (-hz + 1.4))
                    rcz = -hz + 1.4 + rlen * 0.5
                    self._box(self._ground_b, (0.0, 0.032, rcz), (2.2, 0.018, rlen), runner_col)
                    self._box(self._ground_b, (-0.98, 0.044, rcz), (0.14, 0.014, rlen - 0.1), runner_trim)
                    self._box(self._ground_b, (0.98, 0.044, rcz), (0.14, 0.014, rlen - 0.1), runner_trim)
                elif stair_zn.ramp_axis == "S":
                    rlen = max(2.0, (hz - 1.4) - stair_zn.max_z)
                    rcz = stair_zn.max_z + rlen * 0.5
                    self._box(self._ground_b, (0.0, 0.032, rcz), (2.2, 0.018, rlen), runner_col)
                    self._box(self._ground_b, (-0.98, 0.044, rcz), (0.14, 0.014, rlen - 0.1), runner_trim)
                    self._box(self._ground_b, (0.98, 0.044, rcz), (0.14, 0.014, rlen - 0.1), runner_trim)
                elif stair_zn.ramp_axis == "E":
                    rlen = max(2.0, stair_zn.min_x - (-hx + 1.4))
                    rcx = -hx + 1.4 + rlen * 0.5
                    self._box(self._ground_b, (rcx, 0.032, 0.0), (rlen, 0.018, 2.2), runner_col)
                    self._box(self._ground_b, (rcx, 0.036, -0.98), (rlen - 0.1, 0.014, 0.14), runner_trim)
                    self._box(self._ground_b, (rcx, 0.036, 0.98), (rlen - 0.1, 0.014, 0.14), runner_trim)
                elif stair_zn.ramp_axis == "W":
                    rlen = max(2.0, (hx - 1.4) - stair_zn.max_x)
                    rcx = stair_zn.max_x + rlen * 0.5
                    self._box(self._ground_b, (rcx, 0.032, 0.0), (rlen, 0.018, 2.2), runner_col)
                    self._box(self._ground_b, (rcx, 0.036, -0.98), (rlen - 0.1, 0.014, 0.14), runner_trim)
                    self._box(self._ground_b, (rcx, 0.036, 0.98), (rlen - 0.1, 0.014, 0.14), runner_trim)

        bleed_col = (
            (36, 54, 48)
            if (is_fane or is_grotto or is_chapel)
            else ((38, 48, 58) if is_cavern else (max(20, sand_dark[0] - 12), max(20, sand_dark[1] - 10), max(20, sand_dark[2] - 8)))
        )
        for wf in spec.wall_features:
            if wf.kind == "wall_breach":
                if wf.wall_dir == "N":
                    self._box(self._ground_b, (0.0, 0.028, hz - 1.15), (2.6, 0.016, 1.4), bleed_col)
                elif wf.wall_dir == "S":
                    self._box(self._ground_b, (0.0, 0.028, -hz + 1.15), (2.6, 0.016, 1.4), bleed_col)
                elif wf.wall_dir == "E":
                    self._box(self._ground_b, (hx - 1.15, 0.028, 0.0), (1.4, 0.016, 2.6), bleed_col)
                else:
                    self._box(self._ground_b, (-hx + 1.15, 0.028, 0.0), (1.4, 0.016, 2.6), bleed_col)

        if is_ossuary:
            # Recessed glowing amber fossil-resin veins inlaid along the cardinal stone walkways
            self._box(unlit_b, (0.0, 0.035, 0.0), (0.18, 0.02, hz * 1.85), ossuary_amber, emissive=True)
            self._box(unlit_b, (0.0, 0.035, 0.0), (hx * 1.85, 0.02, 0.18), ossuary_amber, emissive=True)
        elif is_chapel:
            self._build_chapel_details(spec, lit_b, unlit_b)
        elif is_fane:
            self._build_fane_details(spec, lit_b, unlit_b)
        elif is_astral:
            self._build_astral_details(spec, lit_b, unlit_b)
        elif is_cavern:
            self._build_caverns_details(spec, lit_b, unlit_b)
        elif is_valor:
            from world.valor_interior import build_valor_room_details

            build_valor_room_details(spec, self._box, self._ground_b, lit_b, unlit_b)

        # 2. Four perimeter walls with carved doorways ONLY for active exits in `spec.doors`
        wall_h = cy + 0.6
        door_w = 3.0
        door_h = 3.8
        top_h = max(0.8, wall_h - door_h)

        def build_wall(direction: str) -> None:
            """Build one side of the room, split around its doorway when it has one."""
            has_door = direction in spec.doors
            target_id = spec.doors.get(direction)
            is_ns = direction in ("N", "S")
            span = hx if is_ns else hz
            sign = 1.0 if direction in ("N", "E") else -1.0
            wall_coord = sign * (hz + 0.5) if is_ns else sign * (hx + 0.5)

            if not has_door:
                if is_ns:
                    self._box(lit_b, (0.0, wall_h * 0.5, wall_coord), (hx * 2.0 + 1.8, wall_h, 1.0), sand_mid)
                else:
                    self._box(lit_b, (wall_coord, wall_h * 0.5, 0.0), (1.0, wall_h, hz * 2.0 + 1.8), sand_mid)
                return

            # Split wall around the carved archway
            side_w = max(1.0, span - door_w * 0.5 + 0.9)
            side_c = door_w * 0.5 + side_w * 0.5
            if is_ns:
                self._box(lit_b, (-side_c, wall_h * 0.5, wall_coord), (side_w, wall_h, 1.0), sand_mid)
                self._box(lit_b, (side_c, wall_h * 0.5, wall_coord), (side_w, wall_h, 1.0), sand_mid)
                self._box(lit_b, (0.0, door_h + top_h * 0.5, wall_coord), (door_w + 0.4, top_h, 1.0), sand_mid)
            else:
                self._box(lit_b, (wall_coord, wall_h * 0.5, -side_c), (1.0, wall_h, side_w), sand_mid)
                self._box(lit_b, (wall_coord, wall_h * 0.5, side_c), (1.0, wall_h, side_w), sand_mid)
                self._box(lit_b, (wall_coord, door_h + top_h * 0.5, 0.0), (1.0, top_h, door_w + 0.4), sand_mid)

            # Carved sandstone jambs, lintel, portal backdrop, and glowing destination glyph
            is_exit = target_id == OVERWORLD_EXIT_ID
            is_sanctum = (
                target_id is not None
                and target_id >= 0
                and self.dungeon.get_room(target_id).archetype == "sun_sanctum"
            )
            portal_rgb = (
                ((255, 198, 96) if is_ossuary else ((168, 218, 246) if is_cavern else (255, 208, 132)))
                if is_exit
                else (
                    ((164, 96, 28) if is_ossuary else ((52, 96, 128) if is_cavern else (112, 74, 28)))
                    if is_sanctum
                    else ((12, 16, 22) if is_cavern else (24, 18, 22))
                )
            )
            glyph_rgb = (
                ((255, 224, 114) if (is_exit or is_sanctum) else ossuary_amber)
                if is_ossuary
                else ((118, 242, 255) if is_cavern else ((255, 224, 108) if (is_exit or is_sanctum) else (106, 226, 198)))
            )
            frame_rgb = bone_ivory if is_ossuary else (timber_mid if (is_cavern or is_grotto) else sand_trim)

            inward = -sign
            frame_c = sign * (hz - 0.12) if is_ns else sign * (hx - 0.12)
            portal_c = sign * (hz + 0.82) if is_ns else sign * (hx + 0.82)
            if is_ns:
                self._box(unlit_b, (0.0, door_h * 0.5, portal_c), (door_w, door_h, 0.24), portal_rgb, emissive=True)
                self._box(lit_b, (-1.68, door_h * 0.5, frame_c), (0.58, door_h, 0.84), frame_rgb)
                self._box(lit_b, (1.68, door_h * 0.5, frame_c), (0.58, door_h, 0.84), frame_rgb)
                self._box(lit_b, (0.0, door_h + 0.30, frame_c), (4.1, 0.62, 0.96), frame_rgb)
                self._box(unlit_b, (0.0, door_h + 0.86, frame_c + inward * 0.12), (0.86, 0.42, 0.24), glyph_rgb, emissive=True)
                if is_sanctum:
                    # Grand Boss-Threshold Archway framing the entrance to the deepest Sanctum
                    self._box(lit_b, (-2.18, door_h * 0.54, frame_c + inward * 0.06), (0.42, door_h + 0.45, 0.96), sand_dark)
                    self._box(lit_b, (2.18, door_h * 0.54, frame_c + inward * 0.06), (0.42, door_h + 0.45, 0.96), sand_dark)
                    self._box(lit_b, (0.0, door_h + 0.72, frame_c + inward * 0.06), (4.85, 0.34, 1.06), gold_inlay if not is_astral else (44, 48, 66))
                    self._box(unlit_b, (-2.18, door_h * 0.52, frame_c + inward * 0.52), (0.14, door_h * 0.68, 0.08), glyph_rgb, emissive=True)
                    self._box(unlit_b, (2.18, door_h * 0.52, frame_c + inward * 0.52), (0.14, door_h * 0.68, 0.08), glyph_rgb, emissive=True)
                elif is_keep or ((is_catacombs or is_fane) and spec.layout_id in ("split_lane_ruin", "shattered_stumps")):
                    # Rusted half-raised iron portcullis teeth under the ruined arch lintel
                    for tx in (-1.0, -0.35, 0.35, 1.0):
                        self._box(lit_b, (tx, door_h - 0.32, frame_c), (0.12, 0.68, 0.14), keep_iron)
                    self._box(lit_b, (0.0, door_h - 0.18, frame_c), (2.75, 0.12, 0.16), keep_iron)
                elif spec.layout_id in ("split_lane_ruin", "shattered_stumps") and not is_exit and not is_astral:
                    # Tilted cracked keystone on ruined room archways
                    self._box(lit_b, (0.0, door_h + 0.38, frame_c + inward * 0.10), (0.72, 0.78, 1.04), sand_dark, rot=(0, 0, 9))
            else:
                self._box(unlit_b, (portal_c, door_h * 0.5, 0.0), (0.24, door_h, door_w), portal_rgb, emissive=True)
                self._box(lit_b, (frame_c, door_h * 0.5, -1.68), (0.84, door_h, 0.58), frame_rgb)
                self._box(lit_b, (frame_c, door_h * 0.5, 1.68), (0.84, door_h, 0.58), frame_rgb)
                self._box(lit_b, (frame_c, door_h + 0.30, 0.0), (0.96, 0.62, 4.1), frame_rgb)
                self._box(unlit_b, (frame_c + inward * 0.12, door_h + 0.86, 0.0), (0.24, 0.42, 0.86), glyph_rgb, emissive=True)
                if is_sanctum:
                    self._box(lit_b, (frame_c + inward * 0.06, door_h * 0.54, -2.18), (0.96, door_h + 0.45, 0.42), sand_dark)
                    self._box(lit_b, (frame_c + inward * 0.06, door_h * 0.54, 2.18), (0.96, door_h + 0.45, 0.42), sand_dark)
                    self._box(lit_b, (frame_c + inward * 0.06, door_h + 0.72, 0.0), (1.06, 0.34, 4.85), gold_inlay if not is_astral else (44, 48, 66))
                    self._box(unlit_b, (frame_c + inward * 0.52, door_h * 0.52, -2.18), (0.08, door_h * 0.68, 0.14), glyph_rgb, emissive=True)
                    self._box(unlit_b, (frame_c + inward * 0.52, door_h * 0.52, 2.18), (0.08, door_h * 0.68, 0.14), glyph_rgb, emissive=True)
                elif is_keep or ((is_catacombs or is_fane) and spec.layout_id in ("split_lane_ruin", "shattered_stumps")):
                    for tz in (-1.0, -0.35, 0.35, 1.0):
                        self._box(lit_b, (frame_c, door_h - 0.32, tz), (0.14, 0.68, 0.12), keep_iron)
                    self._box(lit_b, (frame_c, door_h - 0.18, 0.0), (0.16, 0.12, 2.75), keep_iron)
                elif spec.layout_id in ("split_lane_ruin", "shattered_stumps") and not is_exit and not is_astral:
                    self._box(lit_b, (frame_c + inward * 0.10, door_h + 0.38, 0.0), (1.04, 0.78, 0.72), sand_dark, rot=(9, 0, 0))

            # Exaggerated swirling smoky-gray fog-gate sealing doorways to unexplored rooms until solved!
            if self.dungeon.is_door_blocked(spec.room_id, direction):
                b_root = Entity(parent=self._room_root)
                fog_tex = _get_fog_gate_texture()
                rot_y = 0.0 if is_ns else 90.0
                # Three counter-shifting mist veils with varied UV tiling & cool-slate / silver-ash / warm-smoke tints
                layer_specs = (
                    (0.05, (148, 152, 164, 232), (1.25, 1.45), (0.21, 0.16, 0.12, 0.09, 1.45, 1.15, False)),
                    (0.14, (206, 204, 198, 168), (1.55, 1.20), (-0.26, -0.15, 0.14, 0.10, 1.75, 1.35, True)),
                    (0.22, (176, 182, 196, 118), (1.40, 1.35), (0.18, -0.20, -0.13, 0.11, 1.60, 1.25, False)),
                )
                layers: list[tuple[Entity, tuple[int, int, int, int], tuple[float, float, float, float, float, float, bool]]] = []
                for depth_off, col_rgba, uv_sc, anim_p in layer_specs:
                    b_pos = frame_c + inward * depth_off
                    pos = (0.0, door_h * 0.5, b_pos) if is_ns else (b_pos, door_h * 0.5, 0.0)
                    ent = Entity(
                        parent=b_root,
                        model="quad",
                        texture=fog_tex,
                        texture_scale=uv_sc,
                        position=pos,
                        rotation_y=rot_y,
                        scale=(door_w + 0.16, door_h + 0.10),
                        color=color.rgba32(*col_rgba),
                        shader=unlit_shader,
                        unlit=True,
                        double_sided=True,
                    )
                    layers.append((ent, col_rgba, anim_p))
                # Subtle floating ash & silver-smoke motes drifting across the fog gate
                b_mote = frame_c + inward * 0.25
                motes: list[tuple[Entity, tuple[float, float, float], float, tuple[int, int, int, int]]] = []
                for m_idx, (m_lat, m_y, m_ph) in enumerate((
                    (-0.62, 2.65, 0.4),
                    (0.68, 2.25, 2.1),
                    (0.06, 1.65, 3.8),
                    (-0.36, 1.10, 5.0),
                    (0.42, 2.95, 1.3),
                )):
                    mp = (m_lat, m_y, b_mote) if is_ns else (b_mote, m_y, m_lat)
                    mc = (224, 228, 238, 198) if m_idx % 2 == 0 else (238, 222, 198, 188)
                    me = Entity(
                        parent=b_root,
                        model="cube",
                        position=mp,
                        scale=0.055,
                        color=color.rgba32(*mc),
                        shader=unlit_shader,
                        unlit=True,
                    )
                    motes.append((me, mp, m_ph, mc))
                self._door_barriers[direction] = {
                    "root": b_root,
                    "is_ns": is_ns,
                    "layers": layers,
                    "motes": motes,
                    "dissolve_t": 0.0,
                }

        for d in ("N", "S", "E", "W"):
            build_wall(d)

        # Horizontal frieze / bone-rib bands along ceiling & upper walls
        band_pair = ((cy - 0.72, bone_shade), (cy - 1.55, sand_dark)) if is_ossuary else ((cy - 0.72, sand_dark), (cy - 1.55, sand_trim))
        for band_y, col in band_pair:
            self._box(lit_b, (-hx + 0.08, band_y, 0.0), (0.24, 0.32, hz * 2.0), col)
            self._box(lit_b, (hx - 0.08, band_y, 0.0), (0.24, 0.32, hz * 2.0), col)
            self._box(lit_b, (0.0, band_y, hz - 0.08), (hx * 2.0, 0.32, 0.24), col)
            self._box(lit_b, (0.0, band_y, -hz + 0.08), (hx * 2.0, 0.32, 0.24), col)

        # Ceiling slab & massive transverse beams (Shattered Keep leaves a jagged open-sky roof showing live sky!)
        ceil_rgb = (
            (84, 90, 98)
            if is_astral
            else (
                (44, 46, 50)
                if is_keep
                else ((30, 46, 52) if is_grotto else ((52, 42, 34) if is_ossuary else ((28, 34, 44) if is_cavern else (58, 44, 34))))
            )
        )
        beam_rgb = (
            (108, 114, 124)
            if is_astral
            else (timber_dark if (is_keep or is_cavern or is_grotto) else (bone_ivory if is_ossuary else sand_dark))
        )
        if is_keep:
            # Shattered Keep: collapsed open-sky ruin roof!
            # Narrow jagged stone overhangs along outer walls + crenellated battlements + broken timber rafters
            ledge_w = 2.0
            self._box(lit_b, (0.0, cy + 0.35, hz - ledge_w * 0.45), (hx * 2.0 + 1.6, 0.55, ledge_w), ceil_rgb)
            self._box(lit_b, (0.0, cy + 0.35, -hz + ledge_w * 0.45), (hx * 2.0 + 1.6, 0.55, ledge_w), ceil_rgb)
            self._box(lit_b, (hx - ledge_w * 0.45, cy + 0.35, 0.0), (ledge_w, 0.55, hz * 2.0 + 1.6), ceil_rgb)
            self._box(lit_b, (-hx + ledge_w * 0.45, cy + 0.35, 0.0), (ledge_w, 0.55, hz * 2.0 + 1.6), ceil_rgb)
            # Crenellated merlon battlements along the upper walls framing the open sky
            merlon_step = 2.6
            for mi in range(int(-hx + 1.5), int(hx - 0.5), 3):
                if (mi + spec.room_id) % 5 != 0:
                    self._box(lit_b, (float(mi), cy + 1.05, hz + 0.35), (1.35, 0.95, 0.72), sand_mid)
                if (mi + spec.room_id + 2) % 5 != 0:
                    self._box(lit_b, (float(mi), cy + 1.05, -hz - 0.35), (1.35, 0.95, 0.72), sand_mid)
            for mi in range(int(-hz + 1.5), int(hz - 0.5), 3):
                if (mi + spec.room_id + 1) % 5 != 0:
                    self._box(lit_b, (hx + 0.35, cy + 1.05, float(mi)), (0.72, 0.95, 1.35), sand_mid)
                if (mi + spec.room_id + 3) % 5 != 0:
                    self._box(lit_b, (-hx - 0.35, cy + 1.05, float(mi)), (0.72, 0.95, 1.35), sand_mid)
            # Broken timber rafters jutting partway into the open sky void
            for bi, bz in enumerate((-hz * 0.52, 0.0, hz * 0.52)):
                stub_l = 2.6 + ((spec.room_id + bi) % 3) * 0.95
                stub_r = 2.4 + ((spec.room_id + bi + 1) % 3) * 0.95
                self._box(lit_b, (-hx + stub_l * 0.5, cy - 0.18, bz), (stub_l, 0.44, 0.52), timber_dark, rot=(0, 0, -4.0))
                self._box(lit_b, (hx - stub_r * 0.5, cy - 0.22, bz), (stub_r, 0.44, 0.52), timber_dark, rot=(0, 0, 5.0))
            # Tattered crimson siege banners draped along upper interior walls
            for b_x in (-hx * 0.45, hx * 0.45):
                self._box(lit_b, (b_x, cy - 1.9, hz - 0.08), (0.82, 2.2, 0.06), keep_banner)
                self._box(lit_b, (b_x, cy - 2.9, hz - 0.08), (0.64, 0.55, 0.06), keep_banner_dark)
                self._box(lit_b, (b_x, cy - 1.9, -hz + 0.08), (0.82, 2.2, 0.06), keep_banner)
        else:
            self._box(lit_b, (0.0, cy + 0.45, 0.0), (hx * 2.0 + 2.0, 0.9, hz * 2.0 + 2.0), ceil_rgb)
            if is_ossuary:
                # Colossal curving fossilized rib-arches spanning the chamber overhead + central dorsal spine beam
                self._box(lit_b, (0.0, cy - 0.34, 0.0), (0.95, 0.68, hz * 2.0 - 0.4), bone_shade)
                for bz in (-hz * 0.56, 0.0, hz * 0.56):
                    self._box(lit_b, (0.0, cy - 0.42, bz), (1.28, 0.86, 0.92), bone_ivory)
                    for sgn in (-1.0, 1.0):
                        # Sweeping rib curving down from the ceiling spine toward the side wall
                        self._box(lit_b, (sgn * hx * 0.32, cy - 0.72, bz), (hx * 0.66, 0.44, 0.56), bone_ivory, rot=(0, 0, sgn * -14.0))
                        self._box(lit_b, (sgn * hx * 0.78, cy - 1.92, bz), (hx * 0.48, 0.46, 0.58), bone_shade, rot=(0, 0, sgn * -46.0))
                        self._box(lit_b, (sgn * (hx - 0.38), cy - 3.65, bz), (0.50, 2.35, 0.56), bone_shade, rot=(0, 0, sgn * 8.0))
            else:
                for bz in (-hz * 0.55, 0.0, hz * 0.55):
                    self._box(lit_b, (0.0, cy - 0.28, bz), (hx * 2.0 + 0.4, 0.62, 0.88), beam_rgb)

        if is_grotto:
            # Smuggler's Grotto rising/ebbing translucent tidewater plane (animated every frame in TombScene.update)
            self._grotto_tide_plane = Entity(
                parent=self._room_root,
                model="cube",
                position=(0.0, -0.32, 0.0),
                scale=(hx * 2.0 - 0.12, 0.05, hz * 2.0 - 0.12),
                color=color.rgba32(26, 128, 146, 152),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            self._grotto_tide_foam = Entity(
                parent=self._room_root,
                model="cube",
                position=(0.0, -0.30, 0.0),
                scale=(hx * 1.96, 0.02, hz * 1.96),
                color=color.rgba32(148, 224, 232, 48),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )

        # 3. Pillars (Bone-and-Amber Totems in Ossuary, Belfry Monument Piers in Fane, Timber in Caverns, Fluted Sandstone in Tomb)
        flame_outer_rgb = (
            (132, 62, 212)
            if is_fane
            else ((255, 174, 44) if is_ossuary else ((78, 212, 248) if is_cavern else (255, 144, 42)))
        )
        flame_inner_rgb = (
            (98, 224, 194)
            if is_fane
            else ((255, 236, 134) if is_ossuary else ((196, 250, 255) if is_cavern else (255, 236, 134)))
        )
        for idx, pillar in enumerate(spec.pillars):
            px, pz = pillar.x, pillar.z
            if pillar.state != "intact":
                # Broken stump base (shared theme palette) + optional fallen horizontal shaft barrier
                base_col = (
                    (24, 20, 36)
                    if is_astral
                    else ((24, 34, 24) if is_fane else ((48, 54, 66) if is_cavern else sand_dark))
                )
                shaft_col = (
                    (32, 28, 48)
                    if is_astral
                    else (
                        timber_mid
                        if (is_cavern or is_grotto)
                        else (sand_mid if is_fane else sand_warm)
                    )
                )
                trim_col = (
                    (188, 102, 255)
                    if is_astral
                    else (
                        bone_ivory
                        if is_ossuary
                        else (
                            keep_iron
                            if is_keep
                            else ((72, 78, 92) if is_cavern else ((34, 38, 42) if is_fane else sand_trim))
                        )
                    )
                )
                # Fractured plinth & jagged snapped stump (<= 1.45u tall, always visible in cutaway)
                self._box(lit_b, (px, 0.34, pz), (1.64, 0.68, 1.64), base_col)
                self._box(lit_b, (px, 0.86, pz), (1.16, 0.42, 1.16), shaft_col)
                self._box(lit_b, (px - 0.22, 1.18, pz + 0.14), (0.58, 0.34, 0.62), shaft_col, rot=(8, 14, -10))
                self._box(lit_b, (px + 0.24, 1.08, pz - 0.18), (0.48, 0.24, 0.52), trim_col, rot=(-9, -18, 12))

                if pillar.state == "toppled":
                    rad = math.radians(pillar.fall_deg)
                    dx = math.sin(rad)
                    dz = math.cos(rad)
                    flen = float(pillar.fall_len)
                    # Horizontal fallen shaft lying along `fall_deg` (local +Z aligns with (sin, cos))
                    mid_dist = 1.25 + flen * 0.50
                    mx = px + dx * mid_dist
                    mz = pz + dz * mid_dist
                    self._box(lit_b, (mx, 0.52, mz), (1.02, 0.96, flen), shaft_col, rot=(0, pillar.fall_deg, 0))
                    # Collar ring near mid-shaft & snapped capital block resting near the far tip
                    ring_dist = 1.25 + flen * 0.34
                    self._box(
                        lit_b,
                        (px + dx * ring_dist, 0.54, pz + dz * ring_dist),
                        (1.14, 1.06, 0.26),
                        trim_col,
                        rot=(0, pillar.fall_deg, 0),
                    )
                    if is_astral:
                        self._box(
                            unlit_b,
                            (px + dx * (1.25 + flen * 0.68), 0.54, pz + dz * (1.25 + flen * 0.68)),
                            (1.08, 0.16, 0.36),
                            (188, 102, 255) if idx % 2 == 0 else (250, 206, 78),
                            rot=(0, pillar.fall_deg, 0),
                            emissive=True,
                        )
                    elif is_ossuary:
                        self._box(
                            unlit_b,
                            (mx, 0.56, mz),
                            (1.08, 0.14, flen * 0.68),
                            ossuary_amber,
                            rot=(0, pillar.fall_deg, 0),
                            emissive=True,
                        )
                    cap_dist = 1.25 + flen + 0.38
                    self._box(
                        lit_b,
                        (px + dx * cap_dist, 0.44, pz + dz * cap_dist),
                        (1.38, 0.78, 0.56),
                        base_col,
                        rot=(10, pillar.fall_deg + 12, -8),
                    )
                    # Extinguished/fallen iron sconce resting beside the toppled shaft
                    if not is_astral:
                        side_x = mx - dz * 0.68
                        side_z = mz + dx * 0.68
                        self._box(lit_b, (side_x, 0.12, side_z), (0.14, 0.12, 0.62), (48, 50, 56), rot=(0, pillar.fall_deg + 32, 0))
                        self._box(lit_b, (side_x + dx * 0.22, 0.14, side_z + dz * 0.22), (0.20, 0.16, 0.20), (34, 32, 34))

                # Theme-specific ruin dressing around broken stumps & toppled columns (batched — 0 extra draw calls)
                dress_x = px + (0.88 if px < 0 else -0.88)
                dress_z = pz + (0.58 if pz < 0 else -0.58)
                if is_ossuary:
                    self._box(lit_b, (dress_x, 0.14, dress_z), (0.16, 0.14, 0.78), bone_ivory, rot=(8, idx * 37, -14))
                    self._box(unlit_b, (dress_x + 0.28, 0.24, dress_z - 0.18), (0.20, 0.44, 0.20), ossuary_amber, rot=(12, 22, -10), emissive=True)
                elif is_keep:
                    # Tattered crimson castle banner cloth draped near the ruined stone & iron strap
                    self._box(lit_b, (dress_x, 0.08, dress_z), (0.72, 0.06, 0.96), keep_banner, rot=(0, idx * 29 + 18, 0))
                    self._box(lit_b, (dress_x - 0.18, 0.14, dress_z + 0.12), (0.38, 0.08, 0.14), keep_iron, rot=(0, idx * 29, 0))
                elif is_grotto:
                    # Spilled driftwood barrel & iron hoop beside snapped cave prop
                    self._box(lit_b, (dress_x, 0.30, dress_z), (0.56, 0.56, 0.72), timber_mid, rot=(0, idx * 41, 12))
                    self._box(lit_b, (dress_x, 0.30, dress_z), (0.60, 0.60, 0.10), keep_iron, rot=(0, idx * 41, 12))
                elif is_chapel:
                    # Shattered pale marble chunk + glinting violet stained-glass shard
                    self._box(lit_b, (dress_x, 0.20, dress_z), (0.52, 0.36, 0.46), (204, 206, 214), rot=(12, idx * 33, -8))
                    self._box(unlit_b, (dress_x + 0.32, 0.07, dress_z - 0.24), (0.28, 0.04, 0.22), (148, 86, 224), rot=(0, 38, 0), emissive=True)
                elif is_fane:
                    # Cracked verdigris bronze shard + violet astral splinter
                    self._box(lit_b, (dress_x, 0.18, dress_z), (0.54, 0.32, 0.48), (54, 78, 64), rot=(16, idx * 43, -12))
                    self._box(unlit_b, (dress_x - 0.26, 0.32, dress_z + 0.22), (0.14, 0.62, 0.14), (156, 74, 242), rot=(14, 20, 18), emissive=True)
                elif is_cavern:
                    # Teal crystal cluster sprouting from the snapped mine support
                    self._box(unlit_b, (dress_x, 0.34, dress_z), (0.24, 0.64, 0.24), (82, 216, 246), rot=(16, idx * 31, -14), emissive=True)
                    self._box(unlit_b, (dress_x + 0.22, 0.24, dress_z + 0.16), (0.18, 0.42, 0.18), (156, 244, 255), rot=(-12, 18, 16), emissive=True)
                elif is_astral:
                    # Fractured glowing cyan/gold conduit strips scattered beside the downed obsidian pylon
                    self._box(unlit_b, (dress_x, 0.07, dress_z), (0.16, 0.06, 0.84), (84, 242, 255), rot=(0, idx * 35 + 15, 0), emissive=True)
                    self._box(unlit_b, (dress_x + 0.24, 0.07, dress_z - 0.20), (0.14, 0.06, 0.56), (250, 206, 78), rot=(0, idx * 35 - 24, 0), emissive=True)
                else:
                    # Chipped fluted masonry & weathered gold/iron relief fragment
                    self._box(lit_b, (dress_x, 0.18, dress_z), (0.56, 0.34, 0.48), sand_dark, rot=(8, idx * 27, -10))
                    self._box(lit_b, (dress_x + 0.30, 0.10, dress_z - 0.22), (0.34, 0.16, 0.28), gold_inlay, rot=(0, idx * 27 + 22, 0))
                continue

            if is_ossuary:
                # Petrified sandstone & bone totem column inlaid with glowing amber veins and skull collar
                self._box(lit_b, (px, 0.36, pz), (1.68, 0.72, 1.68), sand_dark)
                self._box(lit_b, (px, 0.82, pz), (1.36, 0.24, 1.36), bone_shade)
                self._box(lit_b, (px, cy * 0.52, pz), (1.02, cy - 1.35, 1.02), sand_warm)
                # Vertical glowing amber resin fissures inlaid down the petrified column
                self._box(unlit_b, (px, cy * 0.50, pz), (1.08, cy - 2.6, 0.18), ossuary_amber, emissive=True)
                self._box(unlit_b, (px, cy * 0.50, pz), (0.18, cy - 2.6, 1.08), ossuary_amber, emissive=True)
                # Carved ivory bone-rib rings & capital skull relief
                self._box(lit_b, (px, cy * 0.34, pz), (1.22, 0.24, 1.22), bone_ivory)
                self._box(lit_b, (px, cy - 1.12, pz), (1.28, 0.32, 1.28), bone_ivory)
                self._box(lit_b, (px, cy - 0.45, pz), (1.62, 0.58, 1.62), sand_dark)
            elif is_cavern:
                self._box(lit_b, (px, 0.34, pz), (1.56, 0.68, 1.56), (48, 54, 66))
                self._box(lit_b, (px, cy * 0.52, pz), (0.96, cy - 1.25, 0.96), timber_mid)
                self._box(lit_b, (px, cy * 0.38, pz), (1.14, 0.24, 1.14), (72, 78, 92))
                self._box(lit_b, (px, cy - 1.05, pz), (1.18, 0.24, 1.18), (72, 78, 92))
                self._box(lit_b, (px, cy - 0.45, pz), (1.52, 0.58, 1.52), timber_dark)
                # Glowing crystal cluster jutting from base of mine support
                self._box(unlit_b, (px + (0.68 if px < 0 else -0.68), 0.78, pz + 0.34), (0.28, 0.66, 0.28), (82, 216, 246), rot=(14, 24, -12), emissive=True)
            elif is_keep:
                # Weathered castle stone column with cracked base, iron collar, & tattered crimson banner!
                self._box(lit_b, (px, 0.38, pz), (1.70, 0.76, 1.70), sand_dark)
                self._box(lit_b, (px, cy * 0.52, pz), (1.14, cy - 1.35, 1.14), sand_warm)
                self._box(lit_b, (px, cy - 1.10, pz), (1.30, 0.24, 1.30), keep_iron)
                self._box(lit_b, (px, cy - 0.45, pz), (1.66, 0.60, 1.66), sand_dark)
                if idx % 2 == 0:
                    # Tattered crimson castle banner hanging from an iron crossbar on the column
                    bsign = 1.0 if px < 0 else -1.0
                    self._box(lit_b, (px + bsign * 0.62, cy - 1.65, pz), (0.12, 0.14, 0.96), keep_iron)
                    self._box(lit_b, (px + bsign * 0.64, cy - 2.65, pz), (0.06, 1.85, 0.78), keep_banner)
                    self._box(lit_b, (px + bsign * 0.65, cy - 3.72, pz - 0.18), (0.06, 0.48, 0.34), keep_banner_dark, rot=(0, 0, 5))
            elif is_grotto:
                # Weathered driftwood sea-cave timber prop + rope lashing + barnacle base
                self._box(lit_b, (px, 0.34, pz), (1.56, 0.68, 1.56), sand_dark)
                self._box(lit_b, (px, cy * 0.52, pz), (0.94, cy - 1.25, 0.94), timber_mid)
                self._box(lit_b, (px, cy * 0.42, pz), (1.10, 0.24, 1.10), (168, 142, 92))
                self._box(lit_b, (px, cy - 0.45, pz), (1.48, 0.56, 1.48), timber_dark)
            elif is_fane:
                # Waterlogged stone belfry monument pier with algae base, iron chain collar & Astral-violet fissure
                self._box(lit_b, (px, 0.55, pz), (1.72, 1.10, 1.72), (24, 34, 24))
                self._box(lit_b, (px, cy * 0.52, pz), (1.16, cy - 1.45, 1.16), sand_mid)
                self._box(lit_b, (px, cy * 0.36, pz), (1.30, 0.22, 1.30), (34, 38, 42))
                self._box(lit_b, (px, cy - 1.15, pz), (1.36, 0.26, 1.36), (34, 38, 42))
                self._box(lit_b, (px, cy - 0.45, pz), (1.68, 0.62, 1.68), sand_dark)
                self._box(unlit_b, (px, cy * 0.48, pz), (1.20, 2.2, 0.08), (138, 66, 218), emissive=True)
            elif is_astral:
                # Standing black-obsidian architectural column etched with thin white ancient hieroglyphs
                self._box(lit_b, (px, 0.34, pz), (1.54, 0.68, 1.54), (24, 20, 36))
                Entity(
                    parent=self._room_root,
                    model="cube",
                    texture=get_monolith_glyph_texture(),
                    texture_scale=(1.0, 2.4),
                    position=(px, cy * 0.50, pz),
                    scale=(1.02, cy - 1.22, 1.02),
                    color=color.white,
                    shader=unlit_shader,
                    unlit=True,
                )
                vein_c = (188, 102, 255) if idx % 2 == 0 else (250, 206, 78)
                self._box(unlit_b, (px, cy * 0.34, pz), (1.08, 0.14, 1.08), vein_c, emissive=True)
                self._box(unlit_b, (px, cy * 0.66, pz), (1.08, 0.10, 1.08), (250, 206, 78), emissive=True)
                self._box(lit_b, (px, cy - 0.45, pz), (1.54, 0.58, 1.54), (24, 20, 36))
            else:
                self._box(lit_b, (px, 0.34, pz), (1.64, 0.68, 1.64), sand_dark)
                self._box(lit_b, (px, 0.78, pz), (1.38, 0.24, 1.38), sand_trim)
                self._box(lit_b, (px, cy * 0.52, pz), (1.08, cy - 1.35, 1.08), sand_warm)
                self._box(lit_b, (px, cy - 1.05, pz), (1.24, 0.22, 1.24), gold_inlay)
                self._box(lit_b, (px, cy - 0.45, pz), (1.60, 0.58, 1.60), sand_dark)

            # Wall-mounted sconce / beacon lamp facing inward toward room center (NONE in Astral Realm — circuitry-lit!)
            if not is_astral and pillar.has_torch:
                inward = 0.70 if px < 0 else -0.70
                tx = px + inward
                ty = 2.65
                self._box(lit_b, (px + inward * 0.58, ty - 0.14, pz), (0.44, 0.12, 0.14), bone_shade if is_ossuary else (62, 66, 74))
                self._box(lit_b, (tx, ty - 0.10, pz), (0.14, 0.58, 0.14), bone_ivory if is_ossuary else ((86, 94, 108) if is_cavern else (112, 72, 42)))
                outer = self._box(self._room_root, (tx, ty + 0.34, pz), (0.26, 0.42, 0.26), flame_outer_rgb, emissive=True)
                inner = self._box(self._room_root, (tx, ty + 0.38, pz), (0.14, 0.28, 0.14), flame_inner_rgb, emissive=True)
                self._torch_flames.append((outer, inner, idx * 1.45))

        # 4. Floor Braziers & Wall-Mounted Sconces (skipped in Astral Realm — no torches/candles/flames!)
        if not is_astral:
            ember_rgb = ossuary_amber if is_ossuary else ((54, 186, 224) if is_cavern else (218, 84, 34))
            for idx, (bx, bz) in enumerate(spec.brazier_coords):
                by = sample_floor_zones(bx, bz, spec.floor_zones)[0]
                self._box(lit_b, (bx, by + 0.54, bz), (0.82, 1.08, 0.82), sand_dark if is_ossuary else ((56, 62, 74) if is_cavern else sand_dark))
                self._box(lit_b, (bx, by + 1.16, bz), (1.02, 0.24, 1.02), bone_ivory if is_ossuary else ((72, 78, 92) if is_cavern else (76, 62, 52)))
                self._box(unlit_b, (bx, by + 1.30, bz), (0.62, 0.12, 0.62), ember_rgb, emissive=True)
                outer = self._box(self._room_root, (bx, by + 1.56, bz), (0.40, 0.54, 0.40), flame_outer_rgb, emissive=True)
                inner = self._box(self._room_root, (bx, by + 1.64, bz), (0.22, 0.36, 0.22), flame_inner_rgb, emissive=True)
                self._torch_flames.append((outer, inner, 8.0 + idx * 1.7))

            inward_map = {"N": (0.0, -1.0), "S": (0.0, 1.0), "E": (-1.0, 0.0), "W": (1.0, 0.0)}
            for idx, sc in enumerate(spec.wall_sconces):
                inx, inz = inward_map[sc.wall_dir]
                ty = 2.55
                bx = sc.x + inx * 0.28
                bz = sc.z + inz * 0.28
                self._box(lit_b, (sc.x + inx * 0.08, ty - 0.12, sc.z + inz * 0.08), (0.34 if inx != 0 else 0.14, 0.14, 0.34 if inz != 0 else 0.14), bone_shade if is_ossuary else (58, 62, 70))
                self._box(lit_b, (bx, ty - 0.08, bz), (0.14, 0.52, 0.14), bone_ivory if is_ossuary else ((86, 94, 108) if is_cavern else (112, 72, 42)))
                if sc.lit:
                    outer = self._box(self._room_root, (bx, ty + 0.32, bz), (0.24, 0.38, 0.24), flame_outer_rgb, emissive=True)
                    inner = self._box(self._room_root, (bx, ty + 0.36, bz), (0.13, 0.26, 0.13), flame_inner_rgb, emissive=True)
                    self._torch_flames.append((outer, inner, 14.0 + idx * 1.35))
                    self._wall_sconce_flames.setdefault(sc.wall_dir, []).extend([outer, inner])

            if spec.lighting_style == "oculus_shaft":
                # Subtle pale shaft of skylight/oculus light pooled on the center floor
                pool_rgb = (118, 148, 168) if (is_cavern or is_fane or is_chapel) else (186, 162, 118)
                self._box(unlit_b, (0.0, 0.032, 0.0), (3.6, 0.014, 3.6), pool_rgb, rot=(0, 45, 0), emissive=True)
                self._box(unlit_b, (0.0, 0.046, 0.0), (2.0, 0.012, 2.0), (218, 204, 164), emissive=True)

        # 4b. Doorless-Wall Architectural Features (batched into cutaway wall tags — 0 extra draw calls)
        if spec.wall_features:
            wf_dark = (14, 14, 22) if is_astral else (18, 16, 18)
            wf_iron = (56, 62, 74) if is_astral else (44, 48, 56)
            wf_accent = (
                (84, 242, 255)
                if is_astral
                else (
                    (146, 76, 228)
                    if (is_chapel or is_fane)
                    else (ossuary_amber if is_ossuary else gold_inlay)
                )
            )
            for wf in spec.wall_features:
                wd = wf.wall_dir
                is_ns = wd in ("N", "S")
                # Place flush against the inner wall face (within WALL_BAND=0.9 so cutaway tags it cleanly!)
                sign = 1.0 if wd in ("N", "E") else -1.0
                wall_plane = (hz if is_ns else hx) - 0.14

                def _wpos(along: float, y: float, inset: float = 0.0) -> tuple[float, float, float]:
                    depth_c = sign * (wall_plane - inset)
                    return (along, y, depth_c) if is_ns else (depth_c, y, along)

                def _wsize(w_along: float, h: float, thick: float) -> tuple[float, float, float]:
                    return (w_along, h, thick) if is_ns else (thick, h, w_along)

                if wf.kind == "burial_niches":
                    # 3 recessed burial alcoves framed by stone pilasters & lintel, with urn/bone silhouettes
                    self._box(lit_b, _wpos(0.0, 2.52, 0.08), _wsize(4.2, 0.24, 0.30), sand_trim)
                    self._box(lit_b, _wpos(0.0, 0.84, 0.08), _wsize(4.2, 0.20, 0.30), sand_trim)
                    for ox in (-1.35, 0.0, 1.35):
                        self._box(lit_b, _wpos(ox, 1.68, 0.02), _wsize(0.96, 1.48, 0.12), wf_dark)
                        # Small urn or bone reliquary resting on the niche sill
                        self._box(lit_b, _wpos(ox, 1.18, 0.08), _wsize(0.32, 0.44, 0.24), bone_ivory if is_ossuary else sand_warm)
                    for px_div in (-2.0, -0.68, 0.68, 2.0):
                        self._box(lit_b, _wpos(px_div, 1.68, 0.08), _wsize(0.24, 1.56, 0.28), sand_dark)
                elif wf.kind == "wall_breach":
                    # Cracked jagged masonry fissure + low rubble spill at wall base
                    self._box(lit_b, _wpos(0.0, 1.55, 0.02), _wsize(2.2, 2.1, 0.12), wf_dark)
                    self._box(lit_b, _wpos(-1.22, 1.45, 0.10), _wsize(0.46, 1.9, 0.32), sand_dark, rot=(0, 0, 8 if is_ns else 0))
                    self._box(lit_b, _wpos(1.22, 1.35, 0.10), _wsize(0.48, 1.7, 0.32), sand_dark, rot=(0, 0, -9 if is_ns else 0))
                    self._box(lit_b, _wpos(0.0, 2.66, 0.10), _wsize(2.5, 0.34, 0.32), sand_trim)
                    # Low rubble spill onto the room floor (stays visible when wall lowers)
                    self._box(lit_b, _wpos(-0.42, 0.22, 0.48), _wsize(0.86, 0.44, 0.68), sand_dark, rot=(6, 18, -8))
                    self._box(lit_b, _wpos(0.54, 0.18, 0.56), _wsize(0.64, 0.36, 0.52), sand_warm, rot=(-8, -22, 6))
                elif wf.kind == "crypt_grate":
                    # Dark recessed archway with 5 vertical iron portcullis bars & stone jambs
                    self._box(lit_b, _wpos(0.0, 1.45, 0.02), _wsize(2.5, 2.5, 0.12), wf_dark)
                    self._box(lit_b, _wpos(-1.38, 1.45, 0.10), _wsize(0.32, 2.7, 0.32), sand_trim)
                    self._box(lit_b, _wpos(1.38, 1.45, 0.10), _wsize(0.32, 2.7, 0.32), sand_trim)
                    self._box(lit_b, _wpos(0.0, 2.86, 0.10), _wsize(3.1, 0.32, 0.34), sand_trim)
                    for bx_bar in (-0.96, -0.48, 0.0, 0.48, 0.96):
                        self._box(lit_b, _wpos(bx_bar, 1.45, 0.10), _wsize(0.10, 2.48, 0.10), wf_iron)
                    self._box(lit_b, _wpos(0.0, 1.45, 0.12), _wsize(2.44, 0.12, 0.12), wf_iron)
                    self._box(lit_b, _wpos(0.0, 2.25, 0.12), _wsize(2.44, 0.12, 0.12), wf_iron)
                elif wf.kind == "blind_arcade":
                    # 3 tall Gothic/classical arched pilasters with recessed colored relief/glass panels
                    self._box(lit_b, _wpos(0.0, 3.22, 0.10), _wsize(4.5, 0.26, 0.32), sand_trim)
                    for ox in (-1.40, 0.0, 1.40):
                        self._box(lit_b, _wpos(ox, 1.72, 0.03), _wsize(0.98, 2.72, 0.10), wf_dark)
                        self._box(unlit_b, _wpos(ox, 1.95, 0.09), _wsize(0.22, 1.65, 0.06), wf_accent, emissive=True)
                    for px_div in (-2.12, -0.70, 0.70, 2.12):
                        self._box(lit_b, _wpos(px_div, 1.65, 0.10), _wsize(0.24, 3.05, 0.30), sand_dark)

        # 5. Archetype-Specific Centerpiece Architecture + Return Portal (in final Sanctum!)
        self._build_centerpiece(spec, lit_b, unlit_b, sand_dark, sand_warm, sand_trim, gold_inlay)
        if spec.return_portal_pos is not None:
            self._build_return_portal(spec.return_portal_pos, lit_b, unlit_b, sand_dark, sand_trim, gold_inlay)

        # 5b. Event-driven interactive room props (cold_shrine / alcove_lever — batched static meshes)
        for ix_spec in spec.interactives:
            iy = sample_floor_zones(ix_spec.x, ix_spec.z, spec.floor_zones)[0]
            if ix_spec.kind == "cold_shrine":
                self._box(lit_b, (ix_spec.x, iy + 0.34, ix_spec.z), (0.92, 0.68, 0.92), sand_dark)
                self._box(lit_b, (ix_spec.x, iy + 0.78, ix_spec.z), (1.12, 0.22, 1.12), sand_trim)
                core_col = (248, 178, 56) if ix_spec.activated else (48, 44, 48)
                self._box(unlit_b if ix_spec.activated else lit_b, (ix_spec.x, iy + 0.94, ix_spec.z), (0.58, 0.14, 0.58), core_col, emissive=ix_spec.activated)
            elif ix_spec.kind in ("alcove_lever", "grate_latch"):
                self._box(lit_b, (ix_spec.x, iy + 0.32, ix_spec.z), (0.64, 0.64, 0.64), sand_dark)
                self._box(lit_b, (ix_spec.x, iy + 0.68, ix_spec.z), (0.74, 0.12, 0.74), sand_trim)
                arm_tilt = -28 if ix_spec.activated else 28
                self._box(lit_b, (ix_spec.x, iy + 0.96, ix_spec.z), (0.10, 0.62, 0.10), keep_iron, rot=(arm_tilt, 0, 0))
                self._box(unlit_b, (ix_spec.x, iy + 1.24, ix_spec.z + (-0.14 if ix_spec.activated else 0.14)), (0.18, 0.18, 0.18), gold_inlay, emissive=True)

        # 5c. Blink Iron-Grate Alcoves (solid stone flank walls + toggleable iron portcullis bars)
        for gb in spec.grate_barriers:
            gh = float(gb.height)
            for smin_x, smax_x, smin_z, smax_z in gb.side_aabbs:
                scx = 0.5 * (smin_x + smax_x)
                scz = 0.5 * (smin_z + smax_z)
                sw = max(0.2, smax_x - smin_x)
                sd = max(0.2, smax_z - smin_z)
                self._box(lit_b, (scx, gh * 0.5, scz), (sw, gh, sd), sand_dark)
                self._box(lit_b, (scx, gh + 0.08, scz), (sw + 0.06, 0.16, sd + 0.06), sand_trim)

            grate_ent = Entity(parent=self._room_root, enabled=(gb.barrier_id not in spec.opened_grates))
            self._grate_barrier_ents[gb.barrier_id] = grate_ent
            gcx = 0.5 * (gb.min_x + gb.max_x)
            gcz = 0.5 * (gb.min_z + gb.max_z)
            gw = max(0.2, gb.max_x - gb.min_x)
            gd = max(0.2, gb.max_z - gb.min_z)
            iron_col = (56, 62, 74) if is_astral else (44, 46, 52)
            bar_h = gh - 0.22
            if gw >= gd:
                # Grate spans along X
                n_bars = max(4, int(round(gw / 0.55)))
                for bi in range(n_bars):
                    bx = gb.min_x + 0.22 + (gw - 0.44) * (bi / max(1, n_bars - 1))
                    self._box(grate_ent, (bx, bar_h * 0.5, gcz), (0.09, bar_h, 0.09), iron_col)
                # Horizontal crossbars stepped proud of vertical bars (zero Z-fighting)
                for hy in (1.15, 2.55):
                    self._box(grate_ent, (gcx, hy, gcz), (gw - 0.06, 0.12, 0.15), iron_col)
                self._box(grate_ent, (gcx, gh - 0.11, gcz), (gw + 0.04, 0.22, 0.24), sand_trim)
            else:
                # Grate spans along Z
                n_bars = max(4, int(round(gd / 0.55)))
                for bi in range(n_bars):
                    bz = gb.min_z + 0.22 + (gd - 0.44) * (bi / max(1, n_bars - 1))
                    self._box(grate_ent, (gcx, bar_h * 0.5, bz), (0.09, bar_h, 0.09), iron_col)
                for hy in (1.15, 2.55):
                    self._box(grate_ent, (gcx, hy, gcz), (0.15, 0.12, gd - 0.06), iron_col)
                self._box(grate_ent, (gcx, gh - 0.11, gcz), (0.24, 0.22, gd + 0.04), sand_trim)
            _batch_room_bucket(grate_ent, emissive=False)

        # 6. Weathered corner debris & hanging vines/tendrils
        for rx, rz, rsc, rrot in spec.rubble_coords:
            if is_ossuary:
                # Sun-bleached bone cairn, tilted fossil rib fragment & glowing amber shard
                self._box(lit_b, (rx, 0.30 * rsc, rz), (1.12 * rsc, 0.60 * rsc, 0.92 * rsc), sand_dark, rot=(6, rrot, -8))
                self._box(lit_b, (rx + 0.18, 0.66 * rsc, rz), (0.44 * rsc, 0.42 * rsc, 0.48 * rsc), bone_ivory, rot=(0, rrot + 22, 0))
                self._box(lit_b, (rx - 0.36, 0.52 * rsc, rz + 0.24), (0.20 * rsc, 0.96 * rsc, 0.20 * rsc), bone_shade, rot=(18, rrot, -26))
                self._box(unlit_b, (rx + 0.42, 0.40 * rsc, rz - 0.22), (0.22 * rsc, 0.58 * rsc, 0.22 * rsc), ossuary_amber, rot=(0, rrot, 14), emissive=True)
            elif is_keep:
                # Fallen cracked castle masonry blocks & shattered battlement chunks
                self._box(lit_b, (rx, 0.36 * rsc, rz), (1.25 * rsc, 0.72 * rsc, 0.96 * rsc), sand_dark, rot=(8, rrot, -11))
                self._box(lit_b, (rx + 0.55 * rsc, 0.22 * rsc, rz - 0.35 * rsc), (0.68 * rsc, 0.44 * rsc, 0.62 * rsc), sand_warm, rot=(-12, rrot + 35, 9))
            elif is_grotto:
                # Stacked smuggler rum barrels & weathered timber cargo crates!
                self._box(lit_b, (rx, 0.48 * rsc, rz), (0.78 * rsc, 0.96 * rsc, 0.78 * rsc), timber_mid, rot=(0, rrot, 0))
                self._box(lit_b, (rx, 0.30 * rsc, rz), (0.84 * rsc, 0.12 * rsc, 0.84 * rsc), keep_iron, rot=(0, rrot, 0))
                self._box(lit_b, (rx, 0.68 * rsc, rz), (0.84 * rsc, 0.12 * rsc, 0.84 * rsc), keep_iron, rot=(0, rrot, 0))
                self._box(lit_b, (rx + 0.72 * rsc, 0.36 * rsc, rz - 0.32 * rsc), (0.74 * rsc, 0.72 * rsc, 0.74 * rsc), timber_dark, rot=(0, rrot + 24, 0))
            elif is_fane:
                # Toppled cracked bronze bell half-submerged in mire + jutting black-obsidian Astral shard
                self._box(lit_b, (rx, 0.42 * rsc, rz), (0.95 * rsc, 0.85 * rsc, 0.95 * rsc), (48, 66, 56), rot=(22, rrot, -18))
                self._box(lit_b, (rx + 0.45 * rsc, 0.55 * rsc, rz - 0.25 * rsc), (0.28 * rsc, 1.15 * rsc, 0.28 * rsc), (18, 16, 28), rot=(12, rrot + 30, 16))
                self._box(unlit_b, (rx + 0.45 * rsc, 0.55 * rsc, rz - 0.25 * rsc), (0.10 * rsc, 0.88 * rsc, 0.32 * rsc), (148, 74, 228), rot=(12, rrot + 30, 16), emissive=True)
            elif is_astral:
                # Metallic starship cargo pod & glowing status beacon
                self._box(lit_b, (rx, 0.38 * rsc, rz), (0.92 * rsc, 0.76 * rsc, 0.82 * rsc), (64, 74, 92), rot=(0, rrot, 0))
                self._box(lit_b, (rx, 0.78 * rsc, rz), (0.98 * rsc, 0.10 * rsc, 0.88 * rsc), (118, 130, 150), rot=(0, rrot, 0))
                self._box(unlit_b, (rx, 0.52 * rsc, rz), (0.34 * rsc, 0.12 * rsc, 0.88 * rsc), (84, 242, 255), rot=(0, rrot, 0), emissive=True)
            elif is_cavern:
                # Dwarven Iron-Ribbed Ore Minecart heaped with glowing mithril/gold ore, or stacked bronze ingots!
                if int(round(abs(rx * 3 + rz * 5))) % 2 == 0:
                    self._box(lit_b, (rx, 0.14 * rsc, rz), (0.96 * rsc, 0.10 * rsc, 0.72 * rsc), (36, 40, 48), rot=(0, rrot, 0))
                    self._box(lit_b, (rx, 0.44 * rsc, rz), (1.04 * rsc, 0.50 * rsc, 0.78 * rsc), (54, 60, 72), rot=(0, rrot, 0))
                    self._box(lit_b, (rx, 0.72 * rsc, rz), (1.12 * rsc, 0.08 * rsc, 0.86 * rsc), (168, 122, 54), rot=(0, rrot, 0))
                    self._box(unlit_b, (rx - 0.14 * rsc, 0.82 * rsc, rz), (0.34 * rsc, 0.22 * rsc, 0.34 * rsc), (76, 228, 248), rot=(14, rrot + 25, -12), emissive=True)
                    self._box(unlit_b, (rx + 0.22 * rsc, 0.80 * rsc, rz + 0.08 * rsc), (0.28 * rsc, 0.18 * rsc, 0.28 * rsc), (244, 188, 62), rot=(-10, rrot - 18, 16), emissive=True)
                else:
                    # Pallet of hammered Dwarven bronze ingots & timber shoring prop
                    self._box(lit_b, (rx, 0.08 * rsc, rz), (1.10 * rsc, 0.14 * rsc, 0.86 * rsc), timber_dark, rot=(0, rrot, 0))
                    for ig_o in (-0.28 * rsc, 0.0, 0.28 * rsc):
                        self._box(lit_b, (rx + ig_o, 0.24 * rsc, rz), (0.22 * rsc, 0.16 * rsc, 0.68 * rsc), (176, 128, 56), rot=(0, rrot, 0))
                    for ig_top in (-0.14 * rsc, 0.14 * rsc):
                        self._box(lit_b, (rx + ig_top, 0.40 * rsc, rz), (0.22 * rsc, 0.16 * rsc, 0.64 * rsc), (212, 164, 76), rot=(0, rrot, 0))
            else:
                self._box(lit_b, (rx, 0.32 * rsc, rz), (1.1 * rsc, 0.64 * rsc, 0.9 * rsc), sand_dark, rot=(6, rrot, -8))
        if not is_valor:
            cable_rgb = bone_shade if is_ossuary else (58, 92, 54)
            for vx, vz, vh in ((-hx + 3.0, -hz + 3.2, 2.2), (hx - 3.0, hz - 3.2, 2.0)):
                self._box(lit_b, (vx, cy - vh * 0.5, vz), (0.14, vh, 0.14), cable_rgb)

    def _build_centerpiece(
        self,
        spec: TombRoomSpec,
        lit_b: Entity,
        unlit_b: Entity,
        sand_dark: tuple[int, int, int],
        sand_warm: tuple[int, int, int],
        sand_trim: tuple[int, int, int],
        gold_inlay: tuple[int, int, int],
    ) -> None:
        """Build the room's focal features according to each feature's kind."""
        for ff_idx, ff in enumerate(spec.focal_features):
            feat = ff.kind
            fx, fz = float(ff.x), float(ff.z)
            fy = sample_floor_zones(fx, fz, spec.floor_zones)[0]
            sc = float(ff.scale)
            swap_xz = abs(ff.rot_deg % 180.0 - 90.0) < 25.0
            if feat == "mosaic":
                if spec.theme == "echoing_caverns":
                    # Inlaid Dwarven Bronze Cog-Wheel & Glowing Runic Forge Medallion
                    bronze_dk = (142, 100, 44)
                    bronze_hi = (206, 158, 72)
                    basalt_in = (34, 38, 48)
                    self._box(lit_b, (fx, fy + 0.036, fz), (4.8 * sc, 0.032, 4.8 * sc), basalt_in, rot=(0, 45, 0))
                    self._box(lit_b, (fx, fy + 0.056, fz), (3.8 * sc, 0.030, 3.8 * sc), bronze_dk)
                    self._box(lit_b, (fx, fy + 0.074, fz), (3.8 * sc, 0.026, 3.8 * sc), bronze_hi, rot=(0, 45, 0))
                    self._box(lit_b, (fx, fy + 0.092, fz), (2.5 * sc, 0.026, 2.5 * sc), basalt_in)
                    self._box(unlit_b, (fx, fy + 0.110, fz), (2.3 * sc, 0.020, 0.22 * sc), (76, 228, 248), emissive=True)
                    self._box(unlit_b, (fx, fy + 0.122, fz), (0.22 * sc, 0.020, 2.3 * sc), (76, 228, 248), emissive=True)
                    self._box(unlit_b, (fx, fy + 0.136, fz), (0.92 * sc, 0.026, 0.92 * sc), (255, 178, 54), rot=(0, 45, 0), emissive=True)
                else:
                    self._box(lit_b, (fx, fy + 0.04, fz), (4.6 * sc, 0.05, 4.6 * sc), sand_dark, rot=(0, 45, 0))
                    self._box(lit_b, (fx, fy + 0.06, fz), (3.4 * sc, 0.05, 3.4 * sc), gold_inlay)
                    self._box(lit_b, (fx, fy + 0.08, fz), (2.4 * sc, 0.05, 2.4 * sc), sand_warm, rot=(0, 45, 0))
                    self._box(unlit_b, (fx, fy + 0.10, fz), (1.1 * sc, 0.05, 1.1 * sc), (248, 204, 82), emissive=True)
            elif feat == "obelisk":
                if spec.theme in ("forsaken_chapel", "desecrated_fane"):
                    # The Waxen Monolith (Great Vigil Pillar): fused beeswax mountain crowned with 24 burning tapers!
                    add_waxen_monolith(
                        lit_b,
                        unlit_b,
                        (fx, fy, fz),
                        flame_specs_out=self._candle_flame_specs,
                        phase_seed=spec.room_id * 3.7 + ff_idx * 1.9,
                    )
                elif spec.theme == "echoing_caverns":
                    # Dwarven Runic Seam-Monolith: stepped basalt plinth, bronze collar bands, vertical rune conduits & azure spire
                    bronze_bd = (176, 128, 56)
                    self._box(lit_b, (fx, fy + 0.32 * sc, fz), (2.5 * sc, 0.64 * sc, 2.5 * sc), (42, 48, 58))
                    self._box(lit_b, (fx, fy + 0.80 * sc, fz), (1.92 * sc, 0.32 * sc, 1.92 * sc), bronze_bd)
                    self._box(lit_b, (fx, fy + 2.86 * sc, fz), (1.24 * sc, 3.80 * sc, 1.24 * sc), sand_dark)
                    for cb_y in (1.75 * sc, 3.85 * sc):
                        self._box(lit_b, (fx, fy + cb_y, fz), (1.36 * sc, 0.24 * sc, 1.36 * sc), bronze_bd)
                    self._box(unlit_b, (fx, fy + 2.80 * sc, fz), (1.32 * sc, 1.65 * sc, 0.22 * sc), (76, 228, 248), emissive=True)
                    self._box(unlit_b, (fx, fy + 2.80 * sc, fz), (0.22 * sc, 1.65 * sc, 1.32 * sc), (76, 228, 248), emissive=True)
                    self._box(unlit_b, (fx, fy + 5.18 * sc, fz), (0.78 * sc, 1.08 * sc, 0.78 * sc), (96, 236, 255), rot=(18, 45, 18), emissive=True)
                else:
                    self._box(lit_b, (fx, fy + 0.35 * sc, fz), (2.4 * sc, 0.70 * sc, 2.4 * sc), sand_dark)
                    self._box(lit_b, (fx, fy + 0.85 * sc, fz), (1.8 * sc, 0.35 * sc, 1.8 * sc), sand_trim)
                    self._box(lit_b, (fx, fy + 2.95 * sc, fz), (1.15 * sc, 3.9 * sc, 1.15 * sc), sand_warm)
                    self._box(unlit_b, (fx, fy + 2.95 * sc, fz), (1.22 * sc, 0.36 * sc, 1.22 * sc), gold_inlay, emissive=True)
                    self._box(unlit_b, (fx, fy + 5.20 * sc, fz), (0.84 * sc, 0.84 * sc, 0.84 * sc), (255, 218, 86), rot=(0, 45, 0), emissive=True)
            elif feat == "sarcophagus":
                sx0, sz0 = (3.8 * sc, 2.8 * sc) if swap_xz else (2.8 * sc, 3.8 * sc)
                sx1, sz1 = (2.75 * sc, 1.75 * sc) if swap_xz else (1.75 * sc, 2.75 * sc)
                sx2, sz2 = (2.92 * sc, 1.92 * sc) if swap_xz else (1.92 * sc, 2.92 * sc)
                sx3, sz3 = (1.75 * sc, 0.72 * sc) if swap_xz else (0.72 * sc, 1.75 * sc)
                if spec.theme == "echoing_caverns":
                    # Dwarven Thane's Tomb-Bier with hammered bronze cornice, warhammer effigy & 4 corner posts
                    bronze_c = (176, 128, 56)
                    bronze_lt = (216, 168, 80)
                    self._box(lit_b, (fx, fy + 0.16, fz), (sx0, 0.32, sz0), (40, 46, 56))
                    self._box(lit_b, (fx, fy + 0.68, fz), (sx1, 0.72, sz1), sand_dark)
                    self._box(lit_b, (fx, fy + 1.15, fz), (sx2, 0.22, sz2), bronze_c)
                    # Sculpted Warhammer & Shield relief on lid
                    wh_haft = (1.65 * sc, 0.08, 0.14 * sc) if swap_xz else (0.14 * sc, 0.08, 1.65 * sc)
                    wh_head = (0.34 * sc, 0.12, 0.68 * sc) if swap_xz else (0.68 * sc, 0.12, 0.34 * sc)
                    head_off_x = 0.56 * sc if swap_xz else 0.0
                    head_off_z = 0.0 if swap_xz else 0.56 * sc
                    self._box(lit_b, (fx, fy + 1.30, fz), wh_haft, bronze_lt)
                    self._box(lit_b, (fx + head_off_x, fy + 1.32, fz + head_off_z), wh_head, bronze_lt)
                    self._box(unlit_b, (fx - head_off_x * 0.5, fy + 1.31, fz - head_off_z * 0.5), (0.38 * sc, 0.09, 0.38 * sc), (76, 228, 248), rot=(0, 45, 0), emissive=True)
                else:
                    self._box(lit_b, (fx, fy + 0.16, fz), (sx0, 0.32, sz0), sand_dark)
                    self._box(lit_b, (fx, fy + 0.68, fz), (sx1, 0.78, sz1), sand_warm)
                    self._box(lit_b, (fx, fy + 1.16, fz), (sx2, 0.22, sz2), sand_trim)
                    self._box(unlit_b, (fx, fy + 1.30, fz), (sx3, 0.10, sz3), gold_inlay, emissive=True)
            elif feat == "oasis_pool":
                # Sunken glowing turquoise cavern cistern with carved stone rim (riveted bronze sluice in Echoing Caverns)
                rim_off = 2.65 * sc
                rim_col = (168, 122, 54) if spec.theme == "echoing_caverns" else sand_trim
                self._box(lit_b, (fx, 0.12, fz - rim_off), (5.6 * sc, 0.28, 0.60 * sc), rim_col)
                self._box(lit_b, (fx, 0.12, fz + rim_off), (5.6 * sc, 0.28, 0.60 * sc), rim_col)
                self._box(lit_b, (fx - rim_off, 0.12, fz), (0.60 * sc, 0.28, 4.4 * sc), rim_col)
                self._box(lit_b, (fx + rim_off, 0.12, fz), (0.60 * sc, 0.28, 4.4 * sc), rim_col)
                self._box(unlit_b, (fx, 0.03, fz), (4.7 * sc, 0.06, 4.7 * sc), (44, 198, 224), emissive=True)
                self._box(unlit_b, (fx, 0.07, fz), (2.2 * sc, 0.04, 2.2 * sc), (108, 236, 248), rot=(0, 45, 0), emissive=True)
                if spec.theme == "echoing_caverns":
                    for sx_c, sz_c in ((-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0), (1.0, 1.0)):
                        self._box(lit_b, (fx + sx_c * rim_off, 0.38, fz + sz_c * rim_off), (0.48 * sc, 0.24, 0.48 * sc), (46, 52, 62))
                        self._box(unlit_b, (fx + sx_c * rim_off, 0.64, fz + sz_c * rim_off), (0.24 * sc, 0.34, 0.24 * sc), (84, 232, 255), rot=(0, 45, 0), emissive=True)
            elif feat == "fallen_statue":
                # Half-buried weathered stone colossus bust & broken shoulder slab
                rot_y = float(ff.rot_deg)
                self._box(lit_b, (fx, fy + 0.28 * sc, fz), (2.2 * sc, 0.56 * sc, 1.5 * sc), sand_dark, rot=(6, rot_y, -8))
                self._box(lit_b, (fx + 0.35 * sc, fy + 0.72 * sc, fz + 0.12 * sc), (1.05 * sc, 0.92 * sc, 1.05 * sc), sand_warm, rot=(14, rot_y + 12, -16))
                # Brow & crown band across the fallen head
                self._box(lit_b, (fx + 0.35 * sc, fy + 1.18 * sc, fz + 0.12 * sc), (1.14 * sc, 0.18 * sc, 1.12 * sc), gold_inlay, rot=(14, rot_y + 12, -16))
                self._box(lit_b, (fx - 0.85 * sc, fy + 0.22 * sc, fz - 0.35 * sc), (0.76 * sc, 0.44 * sc, 0.68 * sc), sand_trim, rot=(-10, rot_y - 24, 12))
            elif feat == "explorer_camp":
                # Abandoned adventurer's bedroll, leather pack, wooden crate & cold brass lantern (0 animated flames)
                rot_y = float(ff.rot_deg)
                self._box(lit_b, (fx, fy + 0.10 * sc, fz), (1.55 * sc, 0.16 * sc, 0.78 * sc), (124, 48, 42), rot=(0, rot_y, 0))
                self._box(lit_b, (fx - 0.62 * sc, fy + 0.20 * sc, fz), (0.34 * sc, 0.32 * sc, 0.78 * sc), (158, 128, 86), rot=(0, rot_y, 0))
                self._box(lit_b, (fx + 0.68 * sc, fy + 0.34 * sc, fz + 0.52 * sc), (0.64 * sc, 0.64 * sc, 0.64 * sc), (108, 76, 46), rot=(0, rot_y + 18, 0))
                self._box(lit_b, (fx - 0.35 * sc, fy + 0.24 * sc, fz + 0.64 * sc), (0.46 * sc, 0.42 * sc, 0.34 * sc), (92, 62, 38), rot=(0, rot_y - 22, 0))
                self._box(lit_b, (fx + 0.68 * sc, fy + 0.78 * sc, fz + 0.52 * sc), (0.20 * sc, 0.28 * sc, 0.20 * sc), (178, 146, 68))
            elif feat == "ritual_sigil":
                # Flat inlaid geometric ritual circle (walkable, theme-tinted glow, zero collider)
                sig_col = (
                    (152, 82, 232)
                    if spec.theme in ("forsaken_chapel", "desecrated_fane")
                    else (
                        (246, 174, 48)
                        if spec.theme == "the_ossuary"
                        else ((84, 224, 255) if spec.theme in ("echoing_caverns", "astral_realm") else gold_inlay)
                    )
                )
                self._box(lit_b, (fx, fy + 0.032, fz), (4.2 * sc, 0.025, 4.2 * sc), sand_dark, rot=(0, 45, 0))
                self._box(unlit_b, (fx, fy + 0.044, fz), (3.4 * sc, 0.018, 0.14 * sc), sig_col, emissive=True)
                self._box(unlit_b, (fx, fy + 0.044, fz), (0.14 * sc, 0.018, 3.4 * sc), sig_col, emissive=True)
                self._box(unlit_b, (fx, fy + 0.046, fz), (2.2 * sc, 0.018, 2.2 * sc), sig_col, rot=(0, 45, 0), emissive=True)
                self._box(lit_b, (fx, fy + 0.052, fz), (1.75 * sc, 0.018, 1.75 * sc), sand_dark, rot=(0, 45, 0))
                self._box(unlit_b, (fx, fy + 0.058, fz), (0.58 * sc, 0.016, 0.58 * sc), sig_col, emissive=True)
            elif feat == "floor_grate":
                # Recessed dark iron drainage grate with crisscrossed bars (walkable, zero collider)
                self._box(lit_b, (fx, fy + 0.020, fz), (3.2 * sc, 0.03, 3.2 * sc), (16, 18, 22))
                for edge_o in (-1.52 * sc, 1.52 * sc):
                    self._box(lit_b, (fx, fy + 0.042, fz + edge_o), (3.2 * sc, 0.04, 0.18 * sc), (52, 56, 64))
                    self._box(lit_b, (fx + edge_o, fy + 0.042, fz), (0.18 * sc, 0.04, 3.2 * sc), (52, 56, 64))
                for bar_o in (-0.90 * sc, -0.30 * sc, 0.30 * sc, 0.90 * sc):
                    self._box(lit_b, (fx + bar_o, fy + 0.042, fz), (0.11 * sc, 0.035, 3.0 * sc), (46, 50, 58))
                self._box(lit_b, (fx, fy + 0.044, fz), (3.0 * sc, 0.035, 0.12 * sc), (46, 50, 58))
            elif feat == "idol_altar":
                # Grand central stepped dais + hovering artifact (Ancient Gyro-Core in Vault, Golden Sun Idol elsewhere)
                self._box(lit_b, (fx, 0.14, fz), (6.6 * sc, 0.28, 6.6 * sc), sand_dark)
                self._box(lit_b, (fx, 0.42, fz), (4.6 * sc, 0.28, 4.6 * sc), sand_trim)
                self._box(lit_b, (fx, 0.94, fz), (1.75 * sc, 0.78, 1.75 * sc), sand_dark)
                self._box(lit_b, (fx, 1.48, fz), (1.22 * sc, 0.34, 1.22 * sc), sand_trim)

                self._idol_entity = Entity(parent=self._room_root, position=(fx, 2.08, fz))
                if spec.theme == "the_ossuary":
                    # Hovering Petrified Titan's Heart: curved ivory rib-claws cradling a radiant golden-amber crystal
                    for sgn in (-1.0, 1.0):
                        self._box(self._idol_entity, (sgn * 0.48, 0.16, 0.0), (0.16, 0.86, 0.18), (224, 214, 190), rot=(0, 0, sgn * 24))
                        self._box(self._idol_entity, (0.0, 0.16, sgn * 0.48), (0.18, 0.86, 0.16), (224, 214, 190), rot=(sgn * -24, 0, 0))
                    self._box(self._idol_entity, (0.0, 0.22, 0.0), (0.56, 0.72, 0.56), (248, 168, 42), rot=(45, 45, 0), emissive=True)
                    self._box(self._idol_entity, (0.0, 0.22, 0.0), (0.30, 0.36, 0.30), (255, 236, 134), emissive=True)
                elif spec.theme == "shattered_keep":
                    # Hovering Shattered War-Crown above the ruined castle dais
                    self._box(self._idol_entity, (0.0, 0.08, 0.0), (0.92, 0.26, 0.92), (226, 178, 54))
                    self._box(self._idol_entity, (0.0, 0.36, -0.38), (0.20, 0.38, 0.14), (246, 206, 78))
                    self._box(self._idol_entity, (-0.36, 0.34, 0.0), (0.14, 0.34, 0.20), (246, 206, 78))
                    self._box(self._idol_entity, (0.36, 0.28, 0.0), (0.14, 0.22, 0.20), (196, 148, 44))  # chipped crown tine
                    self._box(self._idol_entity, (0.0, 0.14, 0.48), (0.22, 0.22, 0.10), (236, 46, 48), emissive=True)
                elif spec.theme == "forsaken_chapel":
                    # Cracked, shadow-touched sanctuary cross hovering over the desecrated marble altar
                    self._box(self._idol_entity, (0.0, 0.24, 0.0), (0.24, 1.35, 0.24), (218, 222, 234), rot=(0, 0, -10))
                    self._box(self._idol_entity, (0.04, 0.50, 0.0), (0.92, 0.22, 0.24), (218, 222, 234), rot=(0, 0, -10))
                    self._box(self._idol_entity, (0.0, 0.24, 0.0), (0.34, 0.34, 0.34), (146, 76, 228), rot=(45, 45, 0), emissive=True)
                elif spec.theme == "echoing_caverns":
                    # The Eternal Runeforge Anvil & Levitating Mithril Gyro-Hammer!
                    bronze_lt = (214, 166, 78)
                    iron_anv = (42, 46, 56)
                    # Master Runesmith's Horned Anvil crowning the static forge dais beneath the floating relic
                    self._box(lit_b, (fx, 1.78, fz), (1.06 * sc, 0.26, 0.62 * sc), iron_anv)
                    self._box(lit_b, (fx, 2.02, fz), (1.42 * sc, 0.24, 0.56 * sc), (64, 70, 84))
                    self._box(lit_b, (fx + 0.84 * sc, 2.04, fz), (0.42 * sc, 0.16, 0.30 * sc), bronze_lt)
                    self._box(unlit_b, (fx, 2.03, fz), (0.86 * sc, 0.06, 0.60 * sc), (255, 172, 48), emissive=True)
                    # Hovering Mithril Gyro-Rings & Runic Forge-Hammer (rotates & bobs via self._idol_entity!)
                    self._idol_entity.y = 2.68
                    self._box(self._idol_entity, (0.0, 0.18, 0.0), (1.18, 0.10, 1.18), bronze_lt, rot=(24, 45, 0))
                    self._box(self._idol_entity, (0.0, 0.18, 0.0), (0.10, 1.18, 1.18), (156, 174, 198), rot=(0, 35, 24))
                    self._box(self._idol_entity, (0.0, 0.10, 0.0), (0.12, 0.92, 0.12), iron_anv)
                    self._box(self._idol_entity, (0.0, 0.44, 0.0), (0.68, 0.32, 0.34), (72, 80, 96))
                    self._box(self._idol_entity, (0.0, 0.44, 0.0), (0.74, 0.14, 0.16), (76, 232, 255), emissive=True)
                    self._box(self._idol_entity, (0.0, -0.18, 0.0), (0.30, 0.30, 0.30), (255, 184, 58), rot=(45, 45, 0), emissive=True)
                elif spec.theme == "desecrated_fane":
                    # The Drowned Star: colossal cracked inverted bronze bell wrapped around a levitating violet Astral core!
                    self._box(self._idol_entity, (0.0, 0.05, 0.0), (0.95, 0.55, 0.95), (44, 62, 52))
                    self._box(self._idol_entity, (0.0, 0.48, 0.0), (1.35, 0.52, 1.35), (62, 82, 68))
                    self._box(self._idol_entity, (0.0, 0.85, 0.0), (1.58, 0.28, 1.58), (88, 86, 62))
                    self._box(self._idol_entity, (0.0, 1.18, 0.0), (0.96, 0.14, 0.96), (18, 16, 28), rot=(25, 45, 0))
                    self._box(self._idol_entity, (0.0, 1.18, 0.0), (0.14, 0.96, 0.96), (18, 16, 28), rot=(0, 35, 25))
                    self._box(self._idol_entity, (0.0, 1.18, 0.0), (0.48, 0.48, 0.48), (156, 74, 242), rot=(45, 45, 0), emissive=True)
                    self._box(self._idol_entity, (0.0, 1.18, 0.0), (0.24, 0.24, 0.24), (112, 242, 218), emissive=True)
                else:
                    self._box(self._idol_entity, (0.0, 0.0, 0.0), (0.58, 0.76, 0.48), (248, 198, 56))
                    self._box(self._idol_entity, (0.0, 0.52, 0.0), (0.48, 0.46, 0.44), (255, 232, 118))
                    self._box(self._idol_entity, (0.0, 0.82, 0.0), (0.82, 0.18, 0.18), (255, 232, 118), emissive=True)
                    self._box(self._idol_entity, (-0.12, 0.54, -0.23), (0.10, 0.10, 0.06), (76, 246, 168), emissive=True)
                    self._box(self._idol_entity, (0.12, 0.54, -0.23), (0.10, 0.10, 0.06), (76, 246, 168), emissive=True)

    def _build_caverns_details(self, spec: TombRoomSpec, lit_b: Entity, unlit_b: Entity) -> None:
        """Build monumental Dwarven Runeforge Hold details for Echoing Caverns:
        narrow-gauge iron minecart haulage rails & oak sleepers, hammered-bronze Dwarven
        wall friezes with glowing cyan/amber runic chevrons, recessed smelter forge-hearths
        with horned iron anvils on doorless walls, and bioluminescent mithril-crystal geodes."""
        hx, hz, cy = spec.half_x, spec.half_z, spec.ceil_y
        rid = spec.room_id
        basalt_dk = (36, 40, 50)
        iron_steel = (128, 138, 154)
        oak_tie = (82, 54, 34)
        bronze_dk = (138, 96, 42)
        bronze_lt = (204, 156, 70)
        rune_cyan = (76, 228, 248)
        ember_glow = (255, 152, 42)
        amethyst_glow = (168, 96, 244)

        # 1. Narrow-gauge iron minecart haulage tracks along active N-S / E-W corridors
        #    (skip cleanly over central focal footprints & recessed floor zones so zero clipping!)
        def _rail_clear(px: float, pz: float) -> bool:
            for zn in spec.floor_zones:
                if zn.min_x - 0.8 <= px <= zn.max_x + 0.8 and zn.min_z - 0.8 <= pz <= zn.max_z + 0.8:
                    return False
            for ff in spec.focal_features:
                rad = 4.05 * float(ff.scale)
                if (px - ff.x) ** 2 + (pz - ff.z) ** 2 < rad * rad:
                    return False
            return True

        if "N" in spec.doors or "S" in spec.doors or rid == 0:
            z_cur = -hz + 1.55
            while z_cur <= hz - 1.55:
                if _rail_clear(0.0, z_cur):
                    self._box(self._ground_b, (0.0, 0.036, z_cur), (1.32, 0.016, 0.22), oak_tie)
                    for rx_o in (-0.44, 0.44):
                        self._box(self._ground_b, (rx_o, 0.056, z_cur), (0.09, 0.024, 1.06), iron_steel)
                z_cur += 1.08
        elif "E" in spec.doors or "W" in spec.doors:
            x_cur = -hx + 1.55
            while x_cur <= hx - 1.55:
                if _rail_clear(x_cur, 0.0):
                    self._box(self._ground_b, (x_cur, 0.036, 0.0), (0.22, 0.016, 1.32), oak_tie)
                    for rz_o in (-0.44, 0.44):
                        self._box(self._ground_b, (x_cur, 0.056, rz_o), (1.06, 0.024, 0.09), iron_steel)
                x_cur += 1.08

        # 2. Hammered-bronze Dwarven runic frieze band & basalt dado along perimeter walls
        #    (kept strictly within WALL_BAND so indoor cutaway lowers them with occluding walls)
        frieze_y = min(cy - 1.35, 4.35)
        for sgn, dkey in ((-1.0, "S"), (1.0, "N")):
            wz = sgn * (hz - 0.06)
            wz_proud = sgn * (hz - 0.11)
            if dkey not in spec.doors:
                self._box(lit_b, (0.0, frieze_y, wz), (hx * 1.88, 0.34, 0.10), bronze_dk)
                for ux in (-hx * 0.62, -hx * 0.22, hx * 0.22, hx * 0.62):
                    self._box(unlit_b, (ux, frieze_y, wz_proud), (0.42, 0.12, 0.04), rune_cyan, emissive=True)
            else:
                seg_w = max(1.6, hx - 2.3)
                for sx_seg in (-1.0, 1.0):
                    cx_seg = sx_seg * (2.0 + seg_w * 0.5)
                    self._box(lit_b, (cx_seg, frieze_y, wz), (seg_w, 0.34, 0.10), bronze_dk)
                    self._box(unlit_b, (cx_seg, frieze_y, wz_proud), (0.42, 0.12, 0.04), rune_cyan, emissive=True)

        for sgn, dkey in ((-1.0, "W"), (1.0, "E")):
            wx = sgn * (hx - 0.06)
            wx_proud = sgn * (hx - 0.11)
            if dkey not in spec.doors:
                self._box(lit_b, (wx, frieze_y, 0.0), (0.10, 0.34, hz * 1.88), bronze_dk)
                for uz in (-hz * 0.62, -hz * 0.22, hz * 0.22, hz * 0.62):
                    self._box(unlit_b, (wx_proud, frieze_y, uz), (0.04, 0.12, 0.42), rune_cyan, emissive=True)
            else:
                seg_d = max(1.6, hz - 2.3)
                for sz_seg in (-1.0, 1.0):
                    cz_seg = sz_seg * (2.0 + seg_d * 0.5)
                    self._box(lit_b, (wx, frieze_y, cz_seg), (0.10, 0.34, seg_d), bronze_dk)
                    self._box(unlit_b, (wx_proud, frieze_y, cz_seg), (0.04, 0.12, 0.42), rune_cyan, emissive=True)

        # 3. Recessed Dwarven Smelter Forge-Hearth & Horned Anvil on a doorless E/W or N wall
        #    (skip if wall already carries a centered wall_feature to keep wall clear)
        occupied_walls = {wf.wall_dir for wf in spec.wall_features}
        hearth_wall = next(
            (d for d in ("W", "E", "N") if d not in spec.doors and d not in occupied_walls),
            None,
        )
        if hearth_wall in ("W", "E"):
            sgn = -1.0 if hearth_wall == "W" else 1.0
            wx_b = sgn * (hx - 0.22)
            self._box(lit_b, (wx_b, 1.15, 0.0), (0.42, 2.30, 2.90), basalt_dk)
            self._box(lit_b, (wx_b - sgn * 0.06, 2.38, 0.0), (0.54, 0.24, 3.16), bronze_lt)
            self._box(lit_b, (wx_b, 0.52 + (cy - 2.50) * 0.5 + 1.98, 0.0), (0.34, max(1.0, cy - 2.52), 1.42), basalt_dk)
            self._box(unlit_b, (wx_b - sgn * 0.24, 0.72, 0.0), (0.08, 0.78, 1.72), ember_glow, emissive=True)
            # Adjacent Dwarven Horned Anvil on iron-banded oak stump (inset slightly along wall)
            ax_a = sgn * (hx - 1.18)
            az_a = 2.35
            self._box(lit_b, (ax_a, 0.24, az_a), (0.56, 0.48, 0.56), oak_tie)
            self._box(lit_b, (ax_a, 0.58, az_a), (0.48, 0.20, 0.76), basalt_dk)
            self._box(lit_b, (ax_a, 0.78, az_a), (0.52, 0.20, 1.06), iron_steel)
            self._box(lit_b, (ax_a, 0.80, az_a + 0.66), (0.28, 0.14, 0.30), bronze_lt)
        elif hearth_wall == "N":
            wz_b = hz - 0.22
            self._box(lit_b, (0.0, 1.15, wz_b), (2.90, 2.30, 0.42), basalt_dk)
            self._box(lit_b, (0.0, 2.38, wz_b - 0.06), (3.16, 0.24, 0.54), bronze_lt)
            self._box(lit_b, (0.0, 0.52 + (cy - 2.50) * 0.5 + 1.98, wz_b), (1.42, max(1.0, cy - 2.52), 0.34), basalt_dk)
            self._box(unlit_b, (0.0, 0.72, wz_b - 0.24), (1.72, 0.78, 0.08), ember_glow, emissive=True)

        # 4. Bioluminescent Mithril-Azure & Amethyst Crystal Geode Clusters in diagonal cavern corners
        geode_col_a = rune_cyan if rid % 2 == 0 else amethyst_glow
        geode_col_b = amethyst_glow if rid % 2 == 0 else rune_cyan
        for (gx, gz), gcol, sgn_x in (
            ((-hx + 1.35, hz - 1.35), geode_col_a, 1.0),
            ((hx - 1.35, -hz + 1.35), geode_col_b, -1.0),
        ):
            self._box(lit_b, (gx, 0.18, gz), (0.92, 0.36, 0.92), basalt_dk, rot=(0, 28, 0))
            self._box(unlit_b, (gx, 0.82, gz), (0.28, 1.24, 0.28), gcol, rot=(12, 20, sgn_x * 16), emissive=True)
            self._box(unlit_b, (gx + sgn_x * 0.26, 0.56, gz - sgn_x * 0.18), (0.20, 0.78, 0.20), gcol, rot=(-16, 42, sgn_x * 26), emissive=True)

    def _build_fane_details(self, spec: TombRoomSpec, lit_b: Entity, unlit_b: Entity) -> None:
        """Build creepy, monumental Desecrated Fane belfry details: flooded dark swamp sheen,
        waterlogged algae wall stains, blind iron-grated stone belfry arches (no stained glass),
        dangling rusted chains, jagged black-obsidian Astral shards, ritual circles of sunken
        handbells around levitating prisms, and animated floating inverted bronze bells."""
        hx, hz, cy = spec.half_x, spec.half_z, spec.ceil_y
        rid = spec.room_id
        sludge = (22, 34, 22)
        water_mire = (16, 26, 24)
        iron = (30, 34, 38)
        obsid = (16, 14, 24)
        astral_violet = (146, 68, 224)
        astral_teal = (72, 188, 168)
        bronze_dk = (44, 62, 52)
        bronze_rim = (82, 80, 58)
        moss_dk = (28, 48, 30)

        # 1. Shallow stagnant dark swamp-water sheen across subfloor + faint submerged Astral resonance grooves
        self._box(unlit_b, (0.0, -0.005, 0.0), (hx * 2.0 - 0.1, 0.02, hz * 2.0 - 0.1), water_mire, emissive=True)
        self._box(unlit_b, (0.0, 0.032, 0.0), (0.10, 0.015, hz * 1.65), (72, 40, 118), emissive=True)
        self._box(unlit_b, (0.0, 0.032, 0.0), (hx * 1.65, 0.015, 0.10), (72, 40, 118), emissive=True)

        # 2. Dark waterlogged algae stain wrapping the bottom 1.9u of all walls
        self._box(lit_b, (0.0, 0.95, hz - 0.04), (hx * 2.0, 1.9, 0.12), sludge)
        self._box(lit_b, (0.0, 0.95, -hz + 0.04), (hx * 2.0, 1.9, 0.12), sludge)
        self._box(lit_b, (-hx + 0.04, 0.95, 0.0), (0.12, 1.9, hz * 2.0), sludge)
        self._box(lit_b, (hx - 0.04, 0.95, 0.0), (0.12, 1.9, hz * 2.0), sludge)

        # 3. Tall recessed blind stone belfry arches with heavy rusted iron grates (NO stained glass!)
        for side in (-1.0, 1.0):
            wx = side * (hx - 0.06)
            for az in (-hz * 0.48, hz * 0.48):
                self._box(lit_b, (wx, cy * 0.56, az), (0.16, 4.4, 1.75), (12, 14, 18))
                for bar_z in (-0.52, 0.0, 0.52):
                    self._box(lit_b, (wx - side * 0.06, cy * 0.56, az + bar_z), (0.08, 4.3, 0.08), iron)
                self._box(lit_b, (wx - side * 0.08, cy * 0.56 - 2.35, az), (0.12, 1.15, 1.45), moss_dk)

        # 4. Dangling rusted belfry chains dropping from the soaring ceiling into the mire
        for cx, cz, ch in (
            (-hx + 2.8, -hz + 2.8, cy - 0.6),
            (hx - 2.8, hz - 2.8, cy - 1.8),
            (-hx + 2.6, hz - 3.2, cy * 0.55),
            (hx - 2.6, -hz + 3.2, cy * 0.65),
        ):
            self._box(lit_b, (cx, cy - ch * 0.5, cz), (0.11, ch, 0.11), iron)

        # 5. Jagged black-obsidian Astral shards piercing through cracked walls & ritual handbell circle
        shard_side = 1.0 if rid % 2 == 0 else -1.0
        sx_s = shard_side * (hx - 1.15)
        sz_s = -hz * 0.22 if rid % 3 == 0 else hz * 0.22
        self._box(lit_b, (sx_s, 2.4, sz_s), (0.72, 3.6, 0.72), obsid, rot=(14, 22, shard_side * 24))
        self._box(unlit_b, (sx_s, 2.4, sz_s), (0.16, 2.9, 0.78), astral_violet, rot=(14, 22, shard_side * 24), emissive=True)

        # Ritual circle of 6 sunken tarnished bronze handbells around a tiny hovering obsidian prism
        rc_x = -shard_side * (hx - 3.4)
        rc_z = -sz_s
        self._box(lit_b, (rc_x, 0.75, rc_z), (0.28, 0.42, 0.28), obsid, rot=(35, 45, 25))
        self._box(unlit_b, (rc_x, 0.75, rc_z), (0.14, 0.46, 0.14), astral_teal, rot=(35, 45, 25), emissive=True)
        for bi in range(6):
            ang = bi * (math.tau / 6.0)
            bx = rc_x + math.cos(ang) * 1.15
            bz = rc_z + math.sin(ang) * 1.15
            self._box(lit_b, (bx, 0.18, bz), (0.22, 0.28, 0.22), bronze_dk, rot=(0, bi * 40, 10))
            self._box(lit_b, (bx, 0.34, bz), (0.07, 0.16, 0.07), bronze_rim)

        # 6. Animated Floating Inverted Bronze Bells suspended eerily over glowing resonance rings!
        bell_spots = [(-hx * 0.34, -hz * 0.26), (hx * 0.34, hz * 0.26)] if rid % 2 == 0 else [(hx * 0.32, -hz * 0.28)]
        for bi, (bx, bz) in enumerate(bell_spots):
            base_y = 3.25 + (bi % 2) * 0.55
            bell_piv = Entity(parent=self._room_root, position=(bx, base_y, bz))
            self._box(bell_piv, (0.0, -0.38, 0.0), (0.58, 0.42, 0.58), bronze_dk)
            self._box(bell_piv, (0.0, 0.02, 0.0), (0.94, 0.52, 0.94), (54, 74, 62))
            self._box(bell_piv, (0.0, 0.42, 0.0), (1.26, 0.32, 1.26), bronze_rim)
            self._box(bell_piv, (0.0, 0.52, 0.0), (0.26, 0.44, 0.26), iron)  # Clapper pointing skyward!
            self._box(bell_piv, (0.0, 0.68, 0.0), (0.34, 0.22, 0.34), astral_violet, emissive=True)
            ring = Entity(
                parent=self._room_root,
                model="cube",
                position=(bx, 0.04, bz),
                scale=(1.85, 0.02, 1.85),
                rotation=(0, 45, 0),
                color=color.rgba32(126, 68, 212, 145),
                shader=unlit_shader,
                unlit=True,
            )
            self._fane_bells.append((bell_piv, ring, base_y, bi * 1.9 + rid * 0.7))

    def _build_chapel_details(self, spec: TombRoomSpec, lit_b: Entity, unlit_b: Entity) -> None:
        """Build Crownwatch-church aesthetics touched by dark forces: frayed rugs, cracked stained glass & toppled candles."""
        hx, hz, cy = spec.half_x, spec.half_z, spec.ceil_y
        rid = spec.room_id
        rug_blue = (38, 62, 126)
        rug_trim = (176, 146, 68)
        soot = (34, 32, 42)
        lead = (24, 26, 34)
        void_dark = (14, 14, 22)
        stone_trim = (156, 160, 174)
        brass = (158, 130, 64)
        wax = (232, 224, 204)
        candle_flame = (255, 206, 112)
        pew_oak = (84, 54, 34)
        glass_palette = (
            (46, 108, 212),   # sapphire
            (138, 62, 206),   # shadow violet
            (188, 48, 66),    # deep ruby
            (218, 152, 54),   # dim gold
            (54, 158, 102),   # muted emerald
        )

        # 1. Frayed royal-blue sanctuary runner rug(s) down the chamber aisles
        if "N" in spec.doors or "S" in spec.doors or rid == 0:
            self._box(lit_b, (0.0, 0.032, 0.0), (2.45, 0.025, hz * 1.72), rug_blue)
            self._box(lit_b, (0.0, 0.038, 0.0), (2.05, 0.015, hz * 1.66), (48, 76, 148))
            self._box(lit_b, (-1.15, 0.042, 0.0), (0.10, 0.012, hz * 1.68), rug_trim)
            self._box(lit_b, (1.15, 0.042, 0.0), (0.10, 0.012, hz * 1.68), rug_trim)
            # Dark scorch/fray marks on the rug
            self._box(lit_b, (0.35, 0.046, ((rid * 3) % 5) - 2.0), (0.95, 0.012, 0.65), soot, rot=(0, 22, 0))
        if "E" in spec.doors or "W" in spec.doors:
            self._box(lit_b, (0.0, 0.030, 0.0), (hx * 1.72, 0.024, 2.35), rug_blue)

        # 2. Cracked Stained-Glass Windows on walls without doorways
        def _add_cracked_window(wx: float, wy: float, wz: float, is_ns: bool, in_sign: float, seed_off: int) -> None:
            if is_ns:
                self._box(lit_b, (wx, wy, wz), (1.85, 2.75, 0.16), stone_trim)
                self._box(lit_b, (wx, wy, wz + in_sign * 0.06), (1.52, 2.42, 0.08), lead)
            else:
                self._box(lit_b, (wx, wy, wz), (0.16, 2.75, 1.85), stone_trim)
                self._box(lit_b, (wx + in_sign * 0.06, wy, wz), (0.08, 2.42, 1.52), lead)
            for r_i in range(4):
                py = wy + 0.84 - r_i * 0.56
                for c_i in range(3):
                    pu = -0.46 + c_i * 0.46
                    h_val = (rid * 13 + seed_off * 7 + r_i * 5 + c_i * 3) % 11
                    is_shattered = h_val in (0, 3, 6, 9)
                    col = void_dark if is_shattered else glass_palette[h_val % len(glass_palette)]
                    if is_ns:
                        pos = (wx + pu, py, wz + in_sign * 0.10)
                        scl = (0.38, 0.46, 0.05)
                    else:
                        pos = (wx + in_sign * 0.10, py, wz + pu)
                        scl = (0.05, 0.46, 0.38)
                    self._box(lit_b if is_shattered else unlit_b, pos, scl, col, emissive=(not is_shattered))

        win_y = min(3.35, cy - 2.15)
        if "N" not in spec.doors:
            _add_cracked_window(0.0, win_y, hz - 0.04, True, -1.0, 1)
        if "S" not in spec.doors:
            _add_cracked_window(0.0, win_y, -hz + 0.04, True, 1.0, 2)
        if "E" not in spec.doors:
            _add_cracked_window(hx - 0.04, win_y, 0.0, False, -1.0, 3)
        if "W" not in spec.doors:
            _add_cracked_window(-hx + 0.04, win_y, 0.0, False, 1.0, 4)

        # 3. Knocked-down candelabras, fallen wax candles, & occasional tilted sanctuary pew near walls
        corners = (
            (-hx + 1.85, -hz + 1.85),
            (hx - 1.85, -hz + 1.85),
            (-hx + 1.85, hz - 1.85),
            (hx - 1.85, hz - 1.85),
        )
        for ci, (cx_p, cz_p) in enumerate(corners):
            if (rid + ci) % 2 == 0:
                # Knocked-down candelabra lying sideways on the floor with fallen wax tapers & spilled wax!
                ang_y = (rid * 37 + ci * 73) % 360
                self._box(lit_b, (cx_p, 0.12, cz_p), (0.14, 0.14, 1.35), brass, rot=(0, ang_y, 8))
                self._box(lit_b, (cx_p + 0.28, 0.08, cz_p - 0.18), (0.10, 0.10, 0.42), wax, rot=(0, ang_y + 35, 0))
                self._box(lit_b, (cx_p - 0.24, 0.06, cz_p + 0.22), (0.34, 0.04, 0.28), wax, rot=(0, ang_y, 0))
            else:
                # Standing tarnished brass candle stand topped with a melty votive taper cluster
                self._box(lit_b, (cx_p, 0.56, cz_p), (0.16, 1.12, 0.16), brass)
                self._box(lit_b, (cx_p, 0.06, cz_p), (0.48, 0.12, 0.48), brass)
                add_votive_candle_cluster(
                    lit_b,
                    unlit_b,
                    (cx_p, 1.12, cz_p),
                    variant=("trio_stub", "quartet_altar", "trio_huddle", "duo_tall")[(rid + ci) % 4],
                    scale=1.02,
                    yaw_deg=(rid * 41 + ci * 67) % 360,
                    dish_rgb=brass,
                    flame_specs_out=self._candle_flame_specs,
                    phase_seed=rid * 3.1 + ci * 1.9,
                )

        # Subtle knocked-askew oak pew tucked along one side wall clear of doorways
        if "E" not in spec.doors:
            self._box(lit_b, (hx - 1.55, 0.32, 2.4), (0.72, 0.58, 2.2), pew_oak, rot=(0, 14, 12 if rid % 2 == 0 else 0))

        # 4. Polychrome Orthodox Religious Statues (~1.5u tall, stained-glass red/blue/green/yellow palettes)
        #    Placed in wall niches beneath stained-glass windows (facing inward) & flanking the High Altar.
        statue_spots: list[tuple[float, float, float]] = []
        if "N" not in spec.doors:
            statue_spots.append((0.0, hz - 0.88, 180.0))
        if "S" not in spec.doors:
            statue_spots.append((0.0, -hz + 0.88, 0.0))
        if "W" not in spec.doors:
            statue_spots.append((-hx + 0.88, 0.0, 90.0))
        if "E" not in spec.doors:
            # Offset South of the tilted pew at z=2.4 so it stands cleanly in its own wall niche
            statue_spots.append((hx - 0.88, -2.0, -90.0))
        if spec.archetype == "sun_sanctum" or len(statue_spots) < 2:
            # Ensure even multi-doorway rooms & the High Altar feature flanking Orthodox sanctuary statues
            for sx_st in (-3.0, 3.0):
                if abs(sx_st) < hx - 1.6:
                    statue_spots.append((sx_st, hz - 0.88, 180.0))
        for si, (st_x, st_z, st_yaw) in enumerate(statue_spots):
            add_orthodox_statue(
                lit_b,
                unlit_b,
                (st_x, 0.0, st_z),
                variant=(rid * 3 + si) % 5,
                palette=(rid + si) % 4,
                scale=0.98 + (si % 2) * 0.04,
                yaw_deg=st_yaw,
                weathered=True,
            )

    def _build_astral_details(self, spec: TombRoomSpec, lit_b: Entity, unlit_b: Entity) -> None:
        """Outer-space Astral Realm details: elaborate ceiling/wall circuitry lighting, spaceport star-viewports,
        telemetry screens, and dense clustered banks of red/green/yellow/white/blue indicator lights."""
        hx, hz, cy = spec.half_x, spec.half_z, spec.ceil_y
        rid = spec.room_id
        frame_chrome = (156, 162, 170)
        panel_steel = (96, 102, 112)
        panel_dark = (46, 52, 62)
        space_black = (4, 5, 11)
        circuit_white = (224, 240, 255)
        circuit_blue = (118, 206, 255)
        # Vintage sci-fi clustered bulb bank colors: red, green, yellow, white, blue (+ dim unlit lenses)
        led_lit_palette = (
            (242, 56, 56),    # red
            (66, 232, 104),   # green
            (255, 232, 82),   # yellow
            (244, 248, 255),  # white
            (68, 164, 255),   # blue
        )
        led_dim_palette = (
            (46, 62, 56),     # dim green glass
            (64, 68, 76),     # dim silver/white lens
            (72, 42, 44),     # dim red lens
        )
        star_palette = (
            (255, 255, 255),
            (184, 236, 255),
            (255, 242, 188),
            (218, 192, 255),
        )

        # 1. Elaborate Ceiling & Wall Circuitry Light-Lines (replaces all torches/candles!)
        # Main ceiling circuitry bus lines + cross-traces + junction nodes
        for oz in (-hz * 0.55, 0.0, hz * 0.55):
            self._box(unlit_b, (0.0, cy - 0.61, oz), (hx * 1.88, 0.07, 0.14), circuit_white, emissive=True)
            self._box(unlit_b, (0.0, cy - 0.62, oz + 0.24), (hx * 1.60, 0.04, 0.05), circuit_blue, emissive=True)
            self._box(unlit_b, (0.0, cy - 0.62, oz - 0.24), (hx * 1.60, 0.04, 0.05), circuit_blue, emissive=True)
        for ox in (-hx * 0.52, 0.0, hx * 0.52):
            self._box(unlit_b, (ox, cy - 0.04, 0.0), (0.10, 0.05, hz * 1.86), circuit_blue, emissive=True)
            # Glowing square circuit nodes at intersections
            for oz in (-hz * 0.55, 0.0, hz * 0.55):
                self._box(unlit_b, (ox, cy - 0.59, oz), (0.28, 0.09, 0.28), circuit_white, emissive=True)

        # Upper & lower wall horizontal circuit traces + vertical drop traces running down from ceiling
        for wy in (cy - 1.05, 0.35):
            self._box(unlit_b, (0.0, wy, hz - 0.04), (hx * 1.92, 0.06, 0.04), circuit_blue, emissive=True)
            self._box(unlit_b, (0.0, wy, -hz + 0.04), (hx * 1.92, 0.06, 0.04), circuit_blue, emissive=True)
            self._box(unlit_b, (hx - 0.04, wy, 0.0), (0.04, 0.06, hz * 1.92), circuit_blue, emissive=True)
            self._box(unlit_b, (-hx + 0.04, wy, 0.0), (0.04, 0.06, hz * 1.92), circuit_blue, emissive=True)
        for v_off in (-hx * 0.62, hx * 0.62):
            self._box(unlit_b, (v_off, cy * 0.52, hz - 0.04), (0.06, cy - 1.2, 0.04), circuit_white, emissive=True)
            self._box(unlit_b, (v_off, cy * 0.52, -hz + 0.04), (0.06, cy - 1.2, 0.04), circuit_white, emissive=True)
        for v_off in (-hz * 0.62, hz * 0.62):
            self._box(unlit_b, (hx - 0.04, cy * 0.52, v_off), (0.04, cy - 1.2, 0.06), circuit_white, emissive=True)
            self._box(unlit_b, (-hx + 0.04, cy * 0.52, v_off), (0.04, cy - 1.2, 0.06), circuit_white, emissive=True)

        # Subtle metallic floor circuit line border (keeps floor smooth metallic, no tile squares!)
        self._box(unlit_b, (0.0, 0.034, hz - 1.05), (hx * 1.72, 0.015, 0.08), circuit_blue, emissive=True)
        self._box(unlit_b, (0.0, 0.034, -hz + 1.05), (hx * 1.72, 0.015, 0.08), circuit_blue, emissive=True)
        self._box(unlit_b, (hx - 1.05, 0.034, 0.0), (0.08, 0.015, hz * 1.72), circuit_blue, emissive=True)
        self._box(unlit_b, (-hx + 1.05, 0.034, 0.0), (0.08, 0.015, hz * 1.72), circuit_blue, emissive=True)

        # 2. Varied Spaceport Windows looking out onto pitch-black outer space (stars, ringed planets, nebulae, comets, binary moons!)
        def _add_spaceport_window(
            wx: float,
            wy: float,
            wz: float,
            is_ns: bool,
            in_sign: float,
            seed_off: int,
            win_w: float = 4.6,
            win_h: float = 2.25,
        ) -> None:
            """Set a framed window onto space into an astral wall, layering the vista without z-fighting."""
            if is_ns:
                self._box(lit_b, (wx, wy, wz), (win_w + 0.38, win_h + 0.36, 0.22), frame_chrome)
                self._box(unlit_b, (wx, wy, wz + in_sign * 0.09), (win_w, win_h, 0.06), space_black, emissive=True)
                self._box(unlit_b, (wx, wy + win_h * 0.5 + 0.05, wz + in_sign * 0.11), (win_w, 0.05, 0.05), circuit_white, emissive=True)
                self._box(unlit_b, (wx, wy - win_h * 0.5 - 0.05, wz + in_sign * 0.11), (win_w, 0.05, 0.05), circuit_blue, emissive=True)
            else:
                self._box(lit_b, (wx, wy, wz), (0.22, win_h + 0.36, win_w + 0.38), frame_chrome)
                self._box(unlit_b, (wx + in_sign * 0.09, wy, wz), (0.06, win_h, win_w), space_black, emissive=True)
                self._box(unlit_b, (wx + in_sign * 0.11, wy + win_h * 0.5 + 0.05, wz), (0.05, 0.05, win_w), circuit_white, emissive=True)
                self._box(unlit_b, (wx + in_sign * 0.11, wy - win_h * 0.5 - 0.05, wz), (0.05, 0.05, win_w), circuit_blue, emissive=True)

            def _win_dot(
                u: float,
                v: float,
                su: float,
                sv: float,
                col: tuple[int, int, int],
                depth_off: float = 0.13,
                rot_ang: float = 0.0,
                parent_ent: Entity | None = None,
            ) -> Entity:
                # Window-vista decals are paper-thin (0.006u) and every overlapping layer sits on its own depth
                # tier (front faces >= 0.012u apart, all in front of the space-black pane at 0.12u) so stars,
                # planets, bands, rings and nebula clouds never share a coplanar face (no Z-fighting).
                par = unlit_b if parent_ent is None else parent_ent
                if is_ns:
                    return self._box(par, (wx + u, wy + v, wz + in_sign * depth_off), (su, sv, 0.006), col, rot=(0, 0, rot_ang), emissive=True)
                return self._box(par, (wx + in_sign * depth_off, wy + v, wz + u), (0.006, sv, su), col, rot=(rot_ang, 0, 0), emissive=True)

            vista = (rid + seed_off) % 5
            # Stars sit behind every vista object except the nebula (which is a backdrop behind the stars)
            star_base = 0.162 if vista == 1 else 0.128
            glint_depth = star_base + 0.034
            vista_base = 0.176

            # Rich starfield with varied sizes + 4-point cross-flares on the brightest stars;
            # a lightweight subset periodically twinkles/flickers at ~4.5 Hz!
            n_stars = max(12, int(win_w * 4.5))
            for si in range(n_stars):
                h = (rid * 31 + seed_off * 17 + si * 13) % 97
                u = ((h / 97.0) - 0.5) * (win_w - 0.36)
                v = ((((h * 7 + si * 19) % 83) / 83.0) - 0.5) * (win_h - 0.30)
                sz = 0.085 if si % 5 == 0 else 0.045
                scol = star_palette[(si + rid + seed_off) % len(star_palette)]
                star_depth = star_base + (si % 3) * 0.007  # overlapping stars land on different tiers
                if si % 6 == 0 and len(self._astral_blinkers) < 28:
                    star_ent = _win_dot(u, v, sz, sz, scol, depth_off=star_depth, parent_ent=self._room_root)
                    lit_c = color.rgb32(*scol)
                    dim_c = color.rgb32(max(10, scol[0] // 6), max(10, scol[1] // 6), max(16, scol[2] // 5))
                    period = 1.2 + ((h % 9) * 0.22)
                    phase = (h * 0.37 + si * 0.71) % period
                    self._astral_blinkers.append([star_ent, lit_c, dim_c, period, phase, 0.72, True])
                else:
                    _win_dot(u, v, sz, sz, scol, depth_off=star_depth)
                if si % 7 == 0:
                    # Bright star cross-glint
                    _win_dot(u, v, sz * 2.4, 0.025, scol, depth_off=glint_depth)
                    _win_dot(u, v, 0.025, sz * 2.4, scol, depth_off=glint_depth)

            # Distinct cosmic vista feature per window (each layer on its own 0.014u depth tier)
            if vista == 0:
                # Ringed gas giant (banded planet + tilted glowing ring!)
                pu = (0.22 if seed_off % 2 == 0 else -0.22) * win_w
                pv = 0.12 * win_h
                p_body = (218, 166, 98) if rid % 2 == 0 else (112, 178, 246)
                p_band = (178, 122, 68) if rid % 2 == 0 else (76, 132, 204)
                p_ring = (242, 224, 176) if rid % 2 == 0 else (188, 232, 255)
                _win_dot(pu, pv, 0.52, 0.52, p_body, depth_off=vista_base)
                _win_dot(pu, pv + 0.06, 0.50, 0.10, p_band, depth_off=vista_base + 0.014)
                _win_dot(pu, pv, 1.08, 0.11, p_ring, depth_off=vista_base + 0.028, rot_ang=22.0)
            elif vista == 1:
                # Glowing deep-space nebula ribbon (layered violet/magenta or teal/blue cosmic clouds)
                neb_a, neb_b = ((126, 48, 176), (212, 86, 198)) if rid % 2 == 0 else ((32, 118, 148), (78, 212, 224))
                for ni, (nu, nv, nw, nh) in enumerate(((-0.24, -0.10, 1.35, 0.42), (0.04, 0.06, 1.50, 0.48), (0.26, 0.18, 1.10, 0.34))):
                    _win_dot(nu * win_w * 0.7, nv * win_h, nw, nh, neb_a if ni % 2 == 0 else neb_b, depth_off=0.126 + ni * 0.014, rot_ang=16.0)
            elif vista == 2:
                # Binary planets (large crimson/terracotta world + small pale-silver moon)
                pu = -0.20 * win_w
                pv = 0.10 * win_h
                _win_dot(pu, pv, 0.62, 0.62, (206, 92, 74), depth_off=vista_base)
                _win_dot(pu - 0.10, pv + 0.12, 0.24, 0.18, (238, 146, 112), depth_off=vista_base + 0.014)
                _win_dot(pu + 0.68, pv + 0.26, 0.22, 0.22, (214, 224, 240), depth_off=vista_base + 0.007)
            elif vista == 3:
                # Bright cyan-white comet streaking diagonally across the starfield
                cu = 0.18 * win_w
                cv = 0.20 * win_h
                _win_dot(cu, cv, 0.16, 0.16, (236, 252, 255), depth_off=vista_base + 0.028)
                _win_dot(cu - 0.38, cv - 0.20, 0.72, 0.09, (124, 226, 255), depth_off=vista_base + 0.014, rot_ang=28.0)
                _win_dot(cu - 0.72, cv - 0.38, 0.56, 0.05, (76, 162, 232), depth_off=vista_base, rot_ang=28.0)
            else:
                # Distant emerald/azure ocean exoplanet with polar ice cap + tiny orbiting satellite glint
                pu = 0.16 * win_w
                pv = -0.06 * win_h
                _win_dot(pu, pv, 0.58, 0.58, (54, 152, 218), depth_off=vista_base)
                _win_dot(pu + 0.06, pv - 0.04, 0.26, 0.22, (72, 192, 134), depth_off=vista_base + 0.014)
                _win_dot(pu, pv + 0.24, 0.30, 0.09, (236, 248, 255), depth_off=vista_base + 0.028)

        # 3. Dense Clustered Indicator-Light Banks (heavily covering walls in red/green/yellow/white/blue blocks!)
        def _add_led_bank(wx: float, wy: float, wz: float, is_ns: bool, in_sign: float, seed_off: int, cols: int = 8) -> None:
            bank_w = cols * 0.22 + 0.26
            bank_h = 0.84
            if is_ns:
                self._box(lit_b, (wx, wy, wz), (bank_w, bank_h, 0.16), panel_steel)
                self._box(lit_b, (wx, wy, wz + in_sign * 0.08), (bank_w - 0.12, bank_h - 0.12, 0.04), panel_dark)
            else:
                self._box(lit_b, (wx, wy, wz), (0.16, bank_h, bank_w), panel_steel)
                self._box(lit_b, (wx + in_sign * 0.08, wy, wz), (0.04, bank_h - 0.12, bank_w - 0.12), panel_dark)
            u_start = -((cols - 1) * 0.22) * 0.5
            for row_i in range(2):
                ly = wy + (0.17 if row_i == 0 else -0.17)
                for col_i in range(cols):
                    lu = u_start + col_i * 0.22
                    hv = (rid * 19 + seed_off * 11 + row_i * 7 + col_i * 5) % 13
                    is_lit = hv < 9  # dense mix of glowing red/green/yellow/white/blue bulbs & dim glass lenses
                    lcol = led_lit_palette[(hv + col_i + row_i) % len(led_lit_palette)] if is_lit else led_dim_palette[hv % len(led_dim_palette)]
                    b_parent = unlit_b if is_lit else lit_b
                    if is_ns:
                        pos = (wx + lu, ly, wz + in_sign * 0.12)
                        scl = (0.11, 0.11, 0.06)
                    else:
                        pos = (wx + in_sign * 0.12, ly, wz + lu)
                        scl = (0.06, 0.11, 0.11)
                    if is_lit and (hv + col_i + row_i) % 7 == 0 and len(self._astral_blinkers) < 46:
                        led_ent = self._box(self._room_root, pos, scl, lcol, emissive=True)
                        lit_c = color.rgb32(*lcol)
                        dim_c = color.rgb32(max(24, lcol[0] // 4), max(24, lcol[1] // 4), max(28, lcol[2] // 4))
                        period = 1.0 + (((hv + col_i) % 8) * 0.25)
                        phase = (seed_off * 0.43 + col_i * 0.61 + row_i * 1.1) % period
                        self._astral_blinkers.append([led_ent, lit_c, dim_c, period, phase, 0.52, True])
                    else:
                        self._box(b_parent, pos, scl, lcol, emissive=is_lit)

        def _add_telemetry_screen(wx: float, wy: float, wz: float, is_ns: bool, in_sign: float) -> None:
            if is_ns:
                self._box(lit_b, (wx, wy, wz), (1.45, 0.96, 0.18), panel_dark)
                self._box(unlit_b, (wx, wy, wz + in_sign * 0.10), (1.22, 0.74, 0.04), (24, 72, 112), emissive=True)
                self._box(unlit_b, (wx - 0.12, wy + 0.16, wz + in_sign * 0.12), (0.82, 0.07, 0.03), (118, 224, 255), emissive=True)
                self._box(unlit_b, (wx - 0.20, wy, wz + in_sign * 0.12), (0.64, 0.06, 0.03), (88, 242, 132), emissive=True)
                self._box(unlit_b, (wx - 0.06, wy - 0.16, wz + in_sign * 0.12), (0.90, 0.06, 0.03), (255, 232, 92), emissive=True)
            else:
                self._box(lit_b, (wx, wy, wz), (0.18, 0.96, 1.45), panel_dark)
                self._box(unlit_b, (wx + in_sign * 0.10, wy, wz), (0.04, 0.74, 1.22), (24, 72, 112), emissive=True)
                self._box(unlit_b, (wx + in_sign * 0.12, wy + 0.16, wz - 0.12), (0.03, 0.07, 0.82), (118, 224, 255), emissive=True)
                self._box(unlit_b, (wx + in_sign * 0.12, wy, wz - 0.20), (0.03, 0.06, 0.64), (88, 242, 132), emissive=True)
                self._box(unlit_b, (wx + in_sign * 0.12, wy - 0.16, wz - 0.06), (0.03, 0.06, 0.90), (255, 232, 92), emissive=True)

        # Populate ALL 4 walls heavily with spaceport windows, telemetry screens & stacked clustered light banks!
        win_y = min(3.75, cy - 2.05)

        def _populate_wall(direction: str, seed_base: int) -> None:
            is_ns = direction in ("N", "S")
            has_door = direction in spec.doors
            span = hx if is_ns else hz
            in_sign = -1.0 if direction in ("N", "E") else 1.0
            wall_c = (hz - 0.05) if direction == "N" else ((-hz + 0.05) if direction == "S" else ((hx - 0.05) if direction == "E" else (-hx + 0.05)))

            def _at(u: float, y: float) -> tuple[float, float, float]:
                return (u, y, wall_c) if is_ns else (wall_c, y, u)

            if not has_door:
                # Two wide side-by-side spaceport windows across the wall!
                if span >= 8.2:
                    _add_spaceport_window(*_at(-span * 0.34, win_y), is_ns, in_sign, seed_base + 1, win_w=4.4, win_h=2.25)
                    _add_spaceport_window(*_at(span * 0.34, win_y), is_ns, in_sign, seed_base + 2, win_w=4.4, win_h=2.25)
                else:
                    _add_spaceport_window(*_at(0.0, win_y), is_ns, in_sign, seed_base + 1, win_w=5.2, win_h=2.25)
                # Heavy row of clustered LED light banks along the lower wall + center screen!
                for bi, bu in enumerate((-span + 1.85, -span * 0.34, span * 0.34, span - 1.85)):
                    _add_led_bank(*_at(bu, 1.15), is_ns, in_sign, seed_base + 10 + bi, cols=8)
                    _add_led_bank(*_at(bu, 2.05), is_ns, in_sign, seed_base + 20 + bi, cols=8)
                _add_telemetry_screen(*_at(0.0, 1.55), is_ns, in_sign)
            else:
                # Doorway wall: flank left & right bays with outer-space viewports AND stacked clustered LED banks!
                bay_u = max(3.6, span * 0.56)
                bay_w = max(2.2, min(3.4, (span - 2.3) * 0.72))
                for side_i, sgn in enumerate((-1.0, 1.0)):
                    bu = sgn * bay_u
                    _add_spaceport_window(*_at(bu, win_y), is_ns, in_sign, seed_base + 40 + side_i, win_w=bay_w, win_h=2.05)
                    _add_led_bank(*_at(bu, 1.15), is_ns, in_sign, seed_base + 50 + side_i, cols=8)
                    _add_led_bank(*_at(bu, 2.05), is_ns, in_sign, seed_base + 60 + side_i, cols=8)

        _populate_wall("N", 100)
        _populate_wall("S", 200)
        _populate_wall("E", 300)
        _populate_wall("W", 400)

    def _build_return_portal(
        self,
        portal_pos: tuple[float, float],
        lit_b: Entity,
        unlit_b: Entity,
        sand_dark: tuple[int, int, int],
        sand_trim: tuple[int, int, int],
        gold_inlay: tuple[int, int, int],
    ) -> None:
        """Build an Indiana Jones ancient sandstone Return Portal with a swirling cyan-sapphire vortex."""
        px, pz = portal_pos
        yaw = math.degrees(math.atan2(-px, -pz))
        piv_lit = Entity(parent=lit_b, position=(px, 0.0, pz), rotation_y=yaw)
        piv_unlit = Entity(parent=unlit_b, position=(px, 0.0, pz), rotation_y=yaw)
        piv_anim = Entity(parent=self._room_root, position=(px, 0.0, pz), rotation_y=yaw)

        # Stepped sandstone portal base & carved twin obelisk pillars + lintel
        self._box(piv_lit, (0.0, 0.12, 0.0), (2.7, 0.24, 1.4), sand_dark)
        self._box(piv_lit, (-1.10, 1.55, 0.0), (0.48, 2.9, 0.56), sand_trim)
        self._box(piv_lit, (1.10, 1.55, 0.0), (0.48, 2.9, 0.56), sand_trim)
        self._box(piv_lit, (0.0, 3.12, 0.0), (2.85, 0.46, 0.68), sand_dark)
        self._box(piv_unlit, (0.0, 3.16, 0.36), (0.72, 0.28, 0.12), gold_inlay, emissive=True)
        self._box(piv_unlit, (0.0, 3.16, -0.36), (0.72, 0.28, 0.12), gold_inlay, emissive=True)

        # Swirling animated cyan/sapphire arcane energy core
        outer_v = Entity(
            parent=piv_anim,
            model="cube",
            position=(0.0, 1.58, 0.0),
            scale=(1.55, 2.35, 0.12),
            color=color.rgba32(46, 198, 248, 175),
            shader=unlit_shader,
            unlit=True,
        )
        mid_ring = Entity(
            parent=piv_anim,
            model="cube",
            position=(0.0, 1.58, 0.0),
            scale=(1.05, 1.05, 0.18),
            rotation=(0, 0, 45),
            color=color.rgba32(132, 244, 255, 220),
            shader=unlit_shader,
            unlit=True,
        )
        inner_core = Entity(
            parent=piv_anim,
            model="cube",
            position=(0.0, 1.58, 0.0),
            scale=(0.54, 0.54, 0.24),
            color=color.rgb32(236, 252, 255),
            shader=unlit_shader,
            unlit=True,
        )
        self._portal_rings.extend([outer_v, mid_ring, inner_core])

        for i in range(6):
            sp = Entity(
                parent=piv_anim,
                model="cube",
                scale=0.11,
                color=color.rgb32(142, 248, 255) if i % 2 == 0 else color.rgb32(255, 232, 118),
                shader=unlit_shader,
                unlit=True,
            )
            self._portal_sparks.append((sp, i * (math.pi / 3.0), 0.72 + (i % 2) * 0.24, 0.55 + i * 0.35))

    def set_active(self, active: bool) -> None:
        if self.root.enabled != active:
            self.root.enabled = active
        if not active and self._saved_window_color is not None:
            window.color = self._saved_window_color
            self._saved_window_color = None

    def update_cutaway(
        self,
        cam_yaw_deg: float,
        cam_xz: tuple[float, float] | None,
        player_xz: tuple[float, float] | None,
        dt: float = 1.0 / 60.0,
    ) -> None:
        """Cut the ceiling, drop camera-facing walls to a low rim, and hide pillars between camera and player.

        Walls are *lowered* (eased `scale_y`) rather than hidden so the room boundary and every doorway gap stay
        readable. The ceiling and pillars toggle `hide()/show()`. Early-outs when nothing is changing.
        """
        if not self._shells and not self._door_barriers:
            return
        hidden: set[str] = {"C"}
        walls_down = hidden_walls(cam_yaw_deg)
        hidden |= walls_down
        if cam_xz is not None and player_xz is not None:
            hidden |= {f"P{i}" for i in occluding_pillars(cam_xz, player_xz, self.active_spec.pillar_coords)}
        new_hidden = frozenset(hidden)

        if new_hidden != self._cutaway_hidden:
            for tag, ents in self._shells.items():
                if tag in WALL_KEYS:
                    continue
                for e in ents:
                    if tag in new_hidden:
                        e.hide()
                    else:
                        e.show()
            for wall, flames in self._wall_sconce_flames.items():
                show_wall = wall not in walls_down
                for fl in flames:
                    if show_wall:
                        fl.show()
                    else:
                        fl.hide()
            self._cutaway_hidden = new_hidden

        k = 1.0 - math.exp(-9.0 * max(0.0, dt))
        for wall in WALL_KEYS:
            target = WALL_LOW_SCALE if wall in walls_down else 1.0
            cur = self._wall_scale.get(wall, 1.0)
            if abs(cur - target) < 0.004:
                if cur == target:
                    continue
                cur = target
            else:
                cur += (target - cur) * k
            self._wall_scale[wall] = cur
            for e in self._shells.get(wall, ()):
                e.scale_y = cur
            info = self._door_barriers.get(wall)
            if info is not None:
                info["root"].scale_y = cur

    def update(self, time_s: float, sun_light, ambient_light, mining_session: MiningSession | None = None) -> None:
        """Set the room's mood lighting and animate flames, water, doors and deposits."""
        if not self.root.enabled:
            return

        # Moody subterranean lighting (cool crystal-teal for Echoing Caverns, warm torchlight for Sunken Sun Tomb)
        room_lm = float(getattr(self.active_spec, "light_mult", 1.0)) if self.active_spec is not None else 1.0
        torch_pulse = (0.93 + 0.07 * math.sin(time_s * 9.2) + 0.04 * math.cos(time_s * 14.5)) * room_lm
        sun_light.position = Vec3(2.5, 6.2, 4.5)
        sun_light.look_at(Vec3(0.0, 0.0, 0.0))
        if self.dungeon.theme == "the_ossuary":
            sun_light.color = color.rgb32(
                min(255, int(236 * torch_pulse)),
                min(255, int(186 * torch_pulse)),
                min(255, int(112 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(72, 58, 44)
            scene.fog_color = color.rgb32(22, 16, 12)
        elif self.dungeon.theme == "echoing_caverns":
            sun_light.color = color.rgb32(
                min(255, int(146 * torch_pulse)),
                min(255, int(202 * torch_pulse)),
                min(255, int(238 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(52, 66, 86)
            scene.fog_color = color.rgb32(10, 14, 22)
        elif self.dungeon.theme == "forsaken_chapel":
            sun_light.color = color.rgb32(
                min(255, int(172 * torch_pulse)),
                min(255, int(184 * torch_pulse)),
                min(255, int(218 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(66, 70, 92)
            scene.fog_color = color.rgb32(14, 14, 24)
        elif self.dungeon.theme == "astral_realm":
            # Crisp neutral-cool metallic starship circuitry illumination (no warm/brown torchlight!)
            sun_light.color = color.rgb32(214, 224, 238)
            ambient_light.color = color.rgb32(82, 88, 98)
            scene.fog_color = color.rgb32(10, 12, 18)
        elif self.dungeon.theme == "shattered_keep":
            # Open-sky ruined keep: preserve live outdoor sky sun/ambient lighting pouring through the broken roof!
            scene.fog_density = (24.0, 68.0)
        elif self.dungeon.theme == "smugglers_grotto":
            sun_light.color = color.rgb32(
                min(255, int(152 * torch_pulse)),
                min(255, int(198 * torch_pulse)),
                min(255, int(206 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(54, 78, 86)
            scene.fog_color = color.rgb32(12, 22, 28)
        elif self.dungeon.theme == "desecrated_fane":
            sun_light.color = color.rgb32(
                min(255, int(108 * torch_pulse)),
                min(255, int(102 * torch_pulse)),
                min(255, int(142 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(36, 38, 48)
            scene.fog_color = color.rgb32(10, 12, 18)
        elif self.dungeon.theme == "valor":
            # Magical perpetual golden-hour sunlight bathing Valor's immaculate ivory halls
            sun_light.color = color.rgb32(255, 224, 154)
            ambient_light.color = color.rgb32(126, 110, 88)
            scene.fog_color = color.rgb32(46, 36, 26)
        else:
            sun_light.color = color.rgb32(
                min(255, int(232 * torch_pulse)),
                min(255, int(162 * torch_pulse)),
                min(255, int(98 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(72, 54, 42)
            scene.fog_color = color.rgb32(18, 12, 12)
        if self.dungeon.theme != "shattered_keep":
            scene.fog_density = (16.0, 44.0)
        # The cutaway camera sees past the room edge: paint the void with the theme's fog color so the
        # chamber floats in darkness instead of a flat gray backdrop (restored in `set_active(False)`).
        if self._saved_window_color is None:
            self._saved_window_color = window.color
        window.color = scene.fog_color

        # Animate Smuggler's Grotto rising/ebbing tidewater plane & sync active_world.tide_level
        if self.dungeon.theme == "smugglers_grotto":
            tide_y = self.active_world.update_tide(time_s)
            if self._grotto_tide_plane is not None:
                vis = tide_y > -0.04
                self._grotto_tide_plane.enabled = vis
                if vis:
                    ripple = math.sin(time_s * 2.8) * 0.014
                    self._grotto_tide_plane.y = tide_y + ripple
                    alpha = int(max(95, min(172, 115 + tide_y * 145)))
                    self._grotto_tide_plane.color = color.rgba32(24, 132, 152, alpha)
            if self._grotto_tide_foam is not None:
                vis_f = tide_y > 0.02
                self._grotto_tide_foam.enabled = vis_f
                if vis_f:
                    self._grotto_tide_foam.y = tide_y + 0.03 + math.cos(time_s * 3.4) * 0.010

        for bell_piv, ring, base_y, ph in self._fane_bells:
            bell_piv.y = base_y + math.sin(time_s * 1.45 + ph) * 0.22
            bell_piv.rotation_z = math.sin(time_s * 0.95 + ph) * 7.5
            bell_piv.rotation_y = time_s * 14.0 + ph * 30.0
            rp = 1.0 + 0.14 * math.sin(time_s * 2.6 + ph)
            ring.scale = (1.85 * rp, 0.02, 1.85 * rp)
            ring.rotation_y = -time_s * 22.0

        for outer, inner, ph in self._torch_flames:
            f1 = 0.86 + 0.22 * math.sin(time_s * 10.5 + ph)
            f2 = 0.84 + 0.24 * math.cos(time_s * 13.2 + ph)
            outer.scale_y = 0.44 * f1
            outer.rotation_y = time_s * 55.0 + ph * 20.0
            inner.scale_y = 0.30 * f2
            inner.rotation_y = -time_s * 75.0

        if self._idol_entity is not None:
            self._idol_entity.y = 2.08 + math.sin(time_s * 2.2) * 0.05
            self._idol_entity.rotation_y = time_s * 28.0

        if len(self._portal_rings) == 3:
            outer_v, mid_ring, inner_core = self._portal_rings
            pulse = 1.0 + 0.07 * math.sin(time_s * 4.2)
            outer_v.scale_x = 1.55 * pulse
            mid_ring.rotation_z = time_s * 85.0
            inner_core.rotation_z = -time_s * 130.0
            for sp, ph, rad_s, y_off in self._portal_sparks:
                ang = time_s * 2.4 + ph
                sp.position = (
                    math.cos(ang) * rad_s,
                    1.55 + math.sin(ang * 1.5 + y_off) * 0.85,
                    math.sin(ang) * 0.32,
                )

        strike_dep = (
            mining_session.target_deposit
            if (mining_session is not None and mining_session.state == MiningSession.STRIKE)
            else None
        )
        for vis in self._ore_visuals:
            vis.sync(time_s, is_striking_target=(vis.deposit is strike_dep))

        # Animate & silently dissolve smooth cloudy gray fog-gate barriers once the room is solved!
        dt = max(0.0, min(0.05, time_s - self._last_time_s)) if self._last_time_s > 0.0 else 0.016
        self._last_time_s = time_s

        if self._candle_flames:
            animate_candle_flames(self._candle_flames, time_s)

        # Low-frequency (~4.5 Hz) twinkle/blink for a subset of Astral window stars & wall LEDs
        if self._astral_blinkers:
            self._astral_blink_accum += dt
            if self._astral_blink_accum >= 0.22:
                self._astral_blink_accum = 0.0
                for rec in self._astral_blinkers:
                    ent, lit_c, dim_c, period, phase, duty, was_on = rec
                    is_on = ((time_s + phase) % period) < (period * duty)
                    if is_on != was_on:
                        rec[6] = is_on
                        ent.color = lit_c if is_on else dim_c
        for d_key, b_info in self._door_barriers.items():
            b_root = b_info["root"]
            if not b_root.enabled:
                continue
            still_blocked = self.dungeon.is_door_blocked(self.current_room_id, d_key)
            is_ns = b_info["is_ns"]
            if still_blocked:
                for l_idx, (ent, (r, g, b, a), (su, sv, wu, wv, fu, fv, use_cos)) in enumerate(b_info["layers"]):
                    ent.texture_offset = swirling_fog_uv_offset(
                        time_s,
                        speed_u=su,
                        speed_v=sv,
                        wave_u=wu,
                        wave_v=wv,
                        freq_u=fu,
                        freq_v=fv,
                        use_cos_u=use_cos,
                    )
                    ent.color = color.rgba32(r, g, b, int(a * (0.91 + 0.09 * math.sin(time_s * 1.9 + l_idx * 1.7))))
                for me, (mx_p, my_p, mz_p), m_ph, _mc in b_info["motes"]:
                    drift_l = math.sin(time_s * 1.35 + m_ph) * 0.22
                    drift_y = math.cos(time_s * 1.05 + m_ph) * 0.18
                    me.position = (mx_p + drift_l, my_p + drift_y, mz_p) if is_ns else (mx_p, my_p + drift_y, mz_p + drift_l)
                    me.rotation = (time_s * 110.0, time_s * 85.0, 0.0)
            else:
                b_info["dissolve_t"] = min(1.0, b_info["dissolve_t"] + dt / 0.85)
                t = b_info["dissolve_t"]
                fade = max(0.0, 1.0 - t)
                for ent, (r, g, b, a), (su, sv, wu, wv, fu, fv, use_cos) in b_info["layers"]:
                    ent.texture_offset = swirling_fog_uv_offset(
                        time_s,
                        speed_u=su,
                        speed_v=sv,
                        wave_u=wu,
                        wave_v=wv,
                        freq_u=fu,
                        freq_v=fv,
                        use_cos_u=use_cos,
                        extra_v=t * 0.42,
                    )
                    ent.color = color.rgba32(r, g, b, int(a * fade))
                for me, (mx_p, my_p, mz_p), m_ph, (mr, mg, mb, ma) in b_info["motes"]:
                    me.color = color.rgba32(mr, mg, mb, int(ma * fade))
                if t >= 1.0:
                    b_root.enabled = False
