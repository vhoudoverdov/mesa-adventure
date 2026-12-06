"""Ursina 3D dynamic room renderer for the 25-room roguelike Sunken Sun Tomb.

Renders only ONE room at a time, batching all static sandstone architecture (floor tiles,
carved walls, doorways, columns, ceiling beams, and room centerpieces) into 2 GPU draw calls
so every chamber runs at a locked 60 FPS with moody Indiana Jones torchlight.
"""
from __future__ import annotations

import math

import numpy as np
from ursina import Entity, Vec3, color, destroy, scene
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.mining import MiningSession
from assets.professions.mining_visuals import OreDepositNodeVisual
from world.tomb_dungeon import OVERWORLD_EXIT_ID, TombDungeon, TombRoomSpec, TombRoomWorldData


def _batch_room_bucket(bucket: Entity, emissive: bool = False) -> None:
    """Combine static room geometry into 1 GPU draw call with NaN-safe flat face normals."""
    if not bucket.children:
        return
    mesh = bucket.combine(auto_destroy=True)
    if mesh is None or not mesh.vertices:
        return
    if not emissive:
        verts = np.array([(v[0], v[1], v[2]) for v in mesh.vertices], dtype=np.float32)
        n_tris = len(verts) // 3
        tris = verts[: n_tris * 3].reshape(n_tris, 3, 3)
        n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.maximum(lens, 1e-6)
        norms = np.repeat(n, 3, axis=0)
        mesh.normals = [Vec3(float(nv[0]), float(nv[1]), float(nv[2])) for nv in norms]
        mesh.generate()
        bucket.shader = lit_with_shadows_shader
    else:
        bucket.shader = unlit_shader
        bucket.unlit = True
    bucket.double_sided = True


class TombScene:
    """Manages the 25-room TombDungeon and dynamically builds/renders the active room at 60 FPS."""

    def __init__(self, dungeon: TombDungeon) -> None:
        self.dungeon = dungeon
        self.root = Entity(enabled=False)

        self.current_room_id: int = 0
        self.active_spec: TombRoomSpec = dungeon.get_room(0)
        self.active_world: TombRoomWorldData = TombRoomWorldData(self.active_spec)

        self._room_root: Entity | None = None
        self._torch_flames: list[tuple[Entity, Entity, float]] = []
        self._ore_visuals: list[OreDepositNodeVisual] = []
        self._idol_entity: Entity | None = None
        self._portal_rings: list[Entity] = []
        self._portal_sparks: list[tuple[Entity, float, float, float]] = []

        self.load_room(0)

    def set_dungeon(self, dungeon: TombDungeon) -> None:
        """Swap the active 25-room dungeon instance (e.g., Sunken Sun Tomb vs. Echoing Caverns)."""
        self.dungeon = dungeon
        self.load_room(0)

    def load_room(self, room_id: int) -> TombRoomWorldData:
        """Unload previous room geometry and build the batched 3D scene for `room_id`."""
        if self._room_root is not None:
            destroy(self._room_root)
            self._room_root = None
        self._torch_flames.clear()
        self._ore_visuals.clear()
        self._idol_entity = None
        self._portal_rings.clear()
        self._portal_sparks.clear()

        self.current_room_id = room_id
        self.active_spec = self.dungeon.get_room(room_id)
        self.active_spec.visited = True
        self.active_world = TombRoomWorldData(self.active_spec)

        self._room_root = Entity(parent=self.root)
        lit_b = Entity(parent=self._room_root)
        unlit_b = Entity(parent=self._room_root)

        self._build_room_geometry(self.active_spec, lit_b, unlit_b)
        _batch_room_bucket(lit_b, emissive=False)
        _batch_room_bucket(unlit_b, emissive=True)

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
        hx, hz, cy = spec.half_x, spec.half_z, spec.ceil_y
        is_cavern = spec.theme == "echoing_caverns"
        is_vault = spec.theme == "ancient_vault"
        is_keep = spec.theme == "shattered_keep"
        is_grotto = spec.theme == "smugglers_grotto"
        is_sanctum = spec.theme == "sporecap_sanctum"
        is_chapel = spec.theme == "forsaken_chapel"
        sand_dark, sand_mid, sand_warm = spec.palette
        sand_trim = (
            min(255, sand_warm[0] + (14 if is_keep else (18 if is_vault else (16 if is_cavern else 24)))),
            min(255, sand_warm[1] + (14 if is_keep else (20 if is_vault else (20 if is_cavern else 22)))),
            min(255, sand_warm[2] + (14 if is_keep else (24 if is_vault else (28 if is_cavern else 14)))),
        )
        gold_inlay = (
            (196, 46, 44)
            if is_keep
            else (
                (244, 134, 42)
                if is_sanctum
                else (
                    (244, 198, 68)
                    if is_grotto
                    else ((64, 232, 242) if is_vault else ((88, 224, 244) if is_cavern else (228, 178, 62)))
                )
            )
        )
        cap_orange = (232, 108, 36)
        stalk_cream = (224, 214, 192)
        keep_iron = (52, 54, 60)
        keep_banner = (168, 34, 36)
        keep_banner_dark = (118, 24, 28)
        vault_brass = (146, 112, 66)
        vault_brass_dark = (96, 74, 46)
        vault_amber = (248, 168, 52)
        timber_dark = (88, 62, 42)
        timber_mid = (114, 78, 50)

        # 1. Floor slab + tiled decking (cracked flagstones for Keep, steel-basalt for Vault, slate for Caverns, sandstone for Tomb)
        floor_base = (
            (58, 60, 72)
            if is_chapel
            else (
                (40, 38, 38)
                if is_keep
                else (
                    (44, 62, 66)
                    if is_grotto
                    else ((24, 28, 36) if is_vault else ((34, 40, 50) if is_cavern else (82, 60, 44)))
                )
            )
        )
        self._box(lit_b, (0.0, -0.30, 0.0), (hx * 2.0 + 1.6, 0.60, hz * 2.0 + 1.6), floor_base)
        nx = int(math.floor(hx / 2.1))
        nz = int(math.floor(hz / 2.1))
        for ix in range(-nx, nx + 1):
            for iz in range(-nz, nz + 1):
                fx, fz = ix * 2.1, iz * 2.1
                if spec.center_feature == "oasis_pool" and fx * fx + fz * fz < 2.2 * 2.2:
                    continue
                if (is_keep or is_chapel) and (ix * 7 + iz * 11 + spec.room_id) % 9 == 0:
                    # Missing/cracked flagstone revealing dark broken subfloor!
                    continue
                tcol = sand_mid if (ix + iz) % 2 == 0 else (
                    max(20, sand_mid[0] - 16),
                    max(20, sand_mid[1] - 12),
                    max(20, sand_mid[2] - 8),
                )
                self._box(lit_b, (fx, 0.01, fz), (1.98, 0.04, 1.98), tcol)
        if is_vault:
            # Recessed glowing cyan power conduits inlaid along the cardinal floor walkways
            self._box(unlit_b, (0.0, 0.035, 0.0), (0.16, 0.02, hz * 1.85), (46, 186, 204), emissive=True)
            self._box(unlit_b, (0.0, 0.035, 0.0), (hx * 1.85, 0.02, 0.16), (46, 186, 204), emissive=True)
        elif is_chapel:
            self._build_chapel_details(spec, lit_b, unlit_b)

        # 2. Four perimeter walls with carved doorways ONLY for active exits in `spec.doors`
        wall_h = cy + 0.6
        door_w = 3.0
        door_h = 3.8
        top_h = max(0.8, wall_h - door_h)

        def build_wall(direction: str) -> None:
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
                ((255, 134, 62) if is_vault else ((168, 218, 246) if is_cavern else (255, 208, 132)))
                if is_exit
                else (
                    ((42, 118, 138) if is_vault else ((52, 96, 128) if is_cavern else (112, 74, 28)))
                    if is_sanctum
                    else ((12, 16, 22) if (is_vault or is_cavern) else (24, 18, 22))
                )
            )
            glyph_rgb = (
                (vault_amber if (is_exit or is_sanctum) else (64, 232, 242))
                if is_vault
                else ((118, 242, 255) if is_cavern else ((255, 224, 108) if (is_exit or is_sanctum) else (106, 226, 198)))
            )
            frame_rgb = vault_brass if is_vault else (timber_mid if (is_cavern or is_grotto) else sand_trim)

            inward = -sign
            frame_c = sign * (hz - 0.12) if is_ns else sign * (hx - 0.12)
            portal_c = sign * (hz + 0.82) if is_ns else sign * (hx + 0.82)
            if is_ns:
                self._box(unlit_b, (0.0, door_h * 0.5, portal_c), (door_w, door_h, 0.24), portal_rgb, emissive=True)
                self._box(lit_b, (-1.68, door_h * 0.5, frame_c), (0.58, door_h, 0.84), frame_rgb)
                self._box(lit_b, (1.68, door_h * 0.5, frame_c), (0.58, door_h, 0.84), frame_rgb)
                self._box(lit_b, (0.0, door_h + 0.30, frame_c), (4.1, 0.62, 0.96), frame_rgb)
                self._box(unlit_b, (0.0, door_h + 0.86, frame_c + inward * 0.12), (0.86, 0.42, 0.24), glyph_rgb, emissive=True)
                if is_keep:
                    # Rusted half-raised iron portcullis teeth under the castle arch lintel
                    for tx in (-1.0, -0.35, 0.35, 1.0):
                        self._box(lit_b, (tx, door_h - 0.32, frame_c), (0.12, 0.68, 0.14), keep_iron)
                    self._box(lit_b, (0.0, door_h - 0.18, frame_c), (2.75, 0.12, 0.16), keep_iron)
            else:
                self._box(unlit_b, (portal_c, door_h * 0.5, 0.0), (0.24, door_h, door_w), portal_rgb, emissive=True)
                self._box(lit_b, (frame_c, door_h * 0.5, -1.68), (0.84, door_h, 0.58), frame_rgb)
                self._box(lit_b, (frame_c, door_h * 0.5, 1.68), (0.84, door_h, 0.58), frame_rgb)
                self._box(lit_b, (frame_c, door_h + 0.30, 0.0), (0.96, 0.62, 4.1), frame_rgb)
                self._box(unlit_b, (frame_c + inward * 0.12, door_h + 0.86, 0.0), (0.24, 0.42, 0.86), glyph_rgb, emissive=True)
                if is_keep:
                    for tz in (-1.0, -0.35, 0.35, 1.0):
                        self._box(lit_b, (frame_c, door_h - 0.32, tz), (0.14, 0.68, 0.12), keep_iron)
                    self._box(lit_b, (frame_c, door_h - 0.18, 0.0), (0.16, 0.12, 2.75), keep_iron)

        for d in ("N", "S", "E", "W"):
            build_wall(d)

        # Horizontal frieze / conduit bands along ceiling & upper walls
        band_pair = ((cy - 0.72, vault_brass_dark), (cy - 1.55, sand_dark)) if is_vault else ((cy - 0.72, sand_dark), (cy - 1.55, sand_trim))
        for band_y, col in band_pair:
            self._box(lit_b, (-hx + 0.08, band_y, 0.0), (0.24, 0.32, hz * 2.0), col)
            self._box(lit_b, (hx - 0.08, band_y, 0.0), (0.24, 0.32, hz * 2.0), col)
            self._box(lit_b, (0.0, band_y, hz - 0.08), (hx * 2.0, 0.32, 0.24), col)
            self._box(lit_b, (0.0, band_y, -hz + 0.08), (hx * 2.0, 0.32, 0.24), col)

        # Ceiling slab & massive transverse beams (dark oak rafters in Keep, girders in Vault, timber in Caverns, stone in Tomb)
        ceil_rgb = (
            (32, 32, 36)
            if is_keep
            else ((30, 46, 52) if is_grotto else ((22, 26, 34) if is_vault else ((28, 34, 44) if is_cavern else (58, 44, 34))))
        )
        beam_rgb = timber_dark if (is_keep or is_cavern or is_grotto) else ((44, 48, 58) if is_vault else sand_dark)
        self._box(lit_b, (0.0, cy + 0.45, 0.0), (hx * 2.0 + 2.0, 0.9, hz * 2.0 + 2.0), ceil_rgb)
        for bz in (-hz * 0.55, 0.0, hz * 0.55):
            self._box(lit_b, (0.0, cy - 0.28, bz), (hx * 2.0 + 0.4, 0.62, 0.88), beam_rgb)
            if is_vault:
                self._box(unlit_b, (0.0, cy - 0.62, bz), (hx * 1.75, 0.10, 0.16), (56, 212, 228), emissive=True)

        # 3. Pillars (Ancient Power Pylons in Vault, Timber-Braced Supports in Caverns, Fluted Sandstone in Tomb)
        flame_outer_rgb = (64, 226, 242) if is_vault else ((78, 212, 248) if is_cavern else (255, 144, 42))
        flame_inner_rgb = (255, 206, 98) if is_vault else ((196, 250, 255) if is_cavern else (255, 236, 134))
        for idx, (px, pz) in enumerate(spec.pillar_coords):
            if is_vault:
                self._box(lit_b, (px, 0.34, pz), (1.64, 0.68, 1.64), (36, 40, 48))
                self._box(lit_b, (px, 0.78, pz), (1.36, 0.22, 1.36), vault_brass)
                self._box(lit_b, (px, cy * 0.52, pz), (0.98, cy - 1.35, 0.98), (52, 58, 70))
                # Glowing vertical ancient energy glass-tube inlaid into the pylon shaft
                self._box(unlit_b, (px, cy * 0.50, pz), (1.06, cy - 2.4, 0.22), (56, 222, 238), emissive=True)
                self._box(unlit_b, (px, cy * 0.50, pz), (0.22, cy - 2.4, 1.06), (56, 222, 238), emissive=True)
                self._box(lit_b, (px, cy * 0.36, pz), (1.18, 0.24, 1.18), vault_brass_dark)
                self._box(lit_b, (px, cy - 1.08, pz), (1.22, 0.24, 1.22), vault_brass)
                self._box(lit_b, (px, cy - 0.45, pz), (1.58, 0.58, 1.58), (36, 40, 48))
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
            elif is_sanctum:
                # Giant interior mushroom-stalk column topped with a glowing orange cap capital!
                self._box(lit_b, (px, 0.34, pz), (1.56, 0.68, 1.56), sand_dark)
                self._box(lit_b, (px, cy * 0.50, pz), (0.98, cy - 1.35, 0.98), stalk_cream)
                self._box(lit_b, (px, cy - 1.05, pz), (1.85, 0.48, 1.85), cap_orange)
                self._box(unlit_b, (px, cy - 0.72, pz), (1.42, 0.24, 1.42), (252, 224, 128), emissive=True)
            else:
                self._box(lit_b, (px, 0.34, pz), (1.64, 0.68, 1.64), sand_dark)
                self._box(lit_b, (px, 0.78, pz), (1.38, 0.24, 1.38), sand_trim)
                self._box(lit_b, (px, cy * 0.52, pz), (1.08, cy - 1.35, 1.08), sand_warm)
                self._box(lit_b, (px, cy - 1.05, pz), (1.24, 0.22, 1.24), gold_inlay)
                self._box(lit_b, (px, cy - 0.45, pz), (1.60, 0.58, 1.60), sand_dark)

            # Wall-mounted sconce / beacon lamp facing inward toward room center
            inward = 0.70 if px < 0 else -0.70
            tx = px + inward
            ty = 2.65
            self._box(lit_b, (px + inward * 0.58, ty - 0.14, pz), (0.44, 0.12, 0.14), vault_brass_dark if is_vault else (62, 66, 74))
            self._box(lit_b, (tx, ty - 0.10, pz), (0.14, 0.58, 0.14), vault_brass if is_vault else ((86, 94, 108) if is_cavern else (112, 72, 42)))
            outer = self._box(self._room_root, (tx, ty + 0.34, pz), (0.26, 0.42, 0.26), flame_outer_rgb, emissive=True)
            inner = self._box(self._room_root, (tx, ty + 0.38, pz), (0.14, 0.28, 0.14), flame_inner_rgb, emissive=True)
            self._torch_flames.append((outer, inner, idx * 1.45))

        # 4. Floor Relays / Braziers (Ancient Power Capacitors in Vault, Iron Braziers in Caverns, Sandstone in Tomb)
        ember_rgb = (248, 168, 52) if is_vault else ((54, 186, 224) if is_cavern else (218, 84, 34))
        for idx, (bx, bz) in enumerate(spec.brazier_coords):
            self._box(lit_b, (bx, 0.54, bz), (0.82, 1.08, 0.82), (44, 48, 58) if is_vault else ((56, 62, 74) if is_cavern else sand_dark))
            self._box(lit_b, (bx, 1.16, bz), (1.02, 0.24, 1.02), vault_brass if is_vault else ((72, 78, 92) if is_cavern else (76, 62, 52)))
            self._box(unlit_b, (bx, 1.30, bz), (0.62, 0.12, 0.62), ember_rgb, emissive=True)
            outer = self._box(self._room_root, (bx, 1.56, bz), (0.40, 0.54, 0.40), flame_outer_rgb, emissive=True)
            inner = self._box(self._room_root, (bx, 1.64, bz), (0.22, 0.36, 0.22), flame_inner_rgb, emissive=True)
            self._torch_flames.append((outer, inner, 8.0 + idx * 1.7))

        # 5. Archetype-Specific Centerpiece Architecture + Return Portal (in final Sanctum!)
        self._build_centerpiece(spec, lit_b, unlit_b, sand_dark, sand_warm, sand_trim, gold_inlay)
        if spec.return_portal_pos is not None:
            self._build_return_portal(spec.return_portal_pos, lit_b, unlit_b, sand_dark, sand_trim, gold_inlay)

        # 6. Weathered corner debris & hanging cables/vines
        for rx, rz, rsc, rrot in spec.rubble_coords:
            if is_vault:
                # Fallen rusted alloy plating & broken brass relay box
                self._box(lit_b, (rx, 0.28 * rsc, rz), (1.15 * rsc, 0.56 * rsc, 0.92 * rsc), (44, 48, 58), rot=(8, rrot, -10))
                self._box(lit_b, (rx + 0.15, 0.58 * rsc, rz), (0.48 * rsc, 0.18 * rsc, 0.48 * rsc), vault_brass_dark, rot=(0, rrot + 22, 0))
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
            elif is_sanctum:
                # Glowing orange toadstool cluster growing in the corner
                self._box(lit_b, (rx, 0.38 * rsc, rz), (0.42 * rsc, 0.76 * rsc, 0.42 * rsc), stalk_cream)
                self._box(lit_b, (rx, 0.86 * rsc, rz), (1.12 * rsc, 0.38 * rsc, 1.12 * rsc), cap_orange, rot=(0, rrot, 0))
                self._box(unlit_b, (rx, 1.08 * rsc, rz), (0.34 * rsc, 0.14 * rsc, 0.34 * rsc), (252, 228, 134), emissive=True)
            else:
                self._box(lit_b, (rx, 0.32 * rsc, rz), (1.1 * rsc, 0.64 * rsc, 0.9 * rsc), sand_dark, rot=(6, rrot, -8))
        cable_rgb = (54, 60, 72) if is_vault else (58, 92, 54)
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
        feat = spec.center_feature
        if feat == "mosaic":
            self._box(lit_b, (0.0, 0.04, 0.0), (4.6, 0.05, 4.6), sand_dark, rot=(0, 45, 0))
            self._box(lit_b, (0.0, 0.06, 0.0), (3.4, 0.05, 3.4), gold_inlay)
            self._box(lit_b, (0.0, 0.08, 0.0), (2.4, 0.05, 2.4), sand_warm, rot=(0, 45, 0))
            self._box(unlit_b, (0.0, 0.10, 0.0), (1.1, 0.05, 1.1), (248, 204, 82), emissive=True)
        elif feat == "obelisk":
            self._box(lit_b, (0.0, 0.35, 0.0), (2.4, 0.70, 2.4), sand_dark)
            self._box(lit_b, (0.0, 0.85, 0.0), (1.8, 0.35, 1.8), sand_trim)
            self._box(lit_b, (0.0, 2.95, 0.0), (1.15, 3.9, 1.15), sand_warm)
            self._box(unlit_b, (0.0, 2.95, 0.0), (1.22, 0.36, 1.22), gold_inlay, emissive=True)
            self._box(unlit_b, (0.0, 5.20, 0.0), (0.84, 0.84, 0.84), (255, 218, 86), rot=(0, 45, 0), emissive=True)
        elif feat == "sarcophagus":
            self._box(lit_b, (0.0, 0.16, 0.0), (2.8, 0.32, 3.8), sand_dark)
            self._box(lit_b, (0.0, 0.68, 0.0), (1.75, 0.78, 2.75), sand_warm)
            self._box(lit_b, (0.0, 1.16, 0.0), (1.92, 0.22, 2.92), sand_trim)
            self._box(unlit_b, (0.0, 1.30, 0.0), (0.72, 0.10, 1.75), gold_inlay, emissive=True)
        elif feat == "oasis_pool":
            # Sunken glowing turquoise cavern cistern with carved stone rim
            self._box(lit_b, (0.0, 0.12, -2.65), (5.6, 0.28, 0.60), sand_trim)
            self._box(lit_b, (0.0, 0.12, 2.65), (5.6, 0.28, 0.60), sand_trim)
            self._box(lit_b, (-2.65, 0.12, 0.0), (0.60, 0.28, 4.8), sand_trim)
            self._box(lit_b, (2.65, 0.12, 0.0), (0.60, 0.28, 4.8), sand_trim)
            self._box(unlit_b, (0.0, 0.03, 0.0), (4.8, 0.06, 4.8), (44, 198, 224), emissive=True)
            self._box(unlit_b, (0.0, 0.07, 0.0), (2.2, 0.04, 2.2), (108, 236, 248), rot=(0, 45, 0), emissive=True)
        elif feat == "idol_altar":
            # Grand central stepped dais + hovering artifact (Ancient Gyro-Core in Vault, Golden Sun Idol elsewhere)
            self._box(lit_b, (0.0, 0.14, 0.0), (6.6, 0.28, 6.6), sand_dark)
            self._box(lit_b, (0.0, 0.42, 0.0), (4.6, 0.28, 4.6), sand_trim)
            self._box(lit_b, (0.0, 0.94, 0.0), (1.75, 0.78, 1.75), sand_dark)
            self._box(lit_b, (0.0, 1.48, 0.0), (1.22, 0.34, 1.22), sand_trim)

            self._idol_entity = Entity(parent=self._room_root, position=(0.0, 2.08, 0.0))
            if spec.theme == "ancient_vault":
                # Hovering Ancient Gyro-Core (brass gimbal rings + glowing cyan-amber reactor crystal)
                self._box(self._idol_entity, (0.0, 0.20, 0.0), (0.98, 0.14, 0.98), (156, 120, 68), rot=(0, 45, 0))
                self._box(self._idol_entity, (0.0, 0.20, 0.0), (0.14, 0.98, 0.98), (146, 112, 66), rot=(45, 0, 0))
                self._box(self._idol_entity, (0.0, 0.20, 0.0), (0.56, 0.56, 0.56), (64, 236, 248), rot=(45, 45, 0), emissive=True)
                self._box(self._idol_entity, (0.0, 0.20, 0.0), (0.30, 0.30, 0.30), (255, 224, 118), emissive=True)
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
            else:
                self._box(self._idol_entity, (0.0, 0.0, 0.0), (0.58, 0.76, 0.48), (248, 198, 56))
                self._box(self._idol_entity, (0.0, 0.52, 0.0), (0.48, 0.46, 0.44), (255, 232, 118))
                self._box(self._idol_entity, (0.0, 0.82, 0.0), (0.82, 0.18, 0.18), (255, 232, 118), emissive=True)
                self._box(self._idol_entity, (-0.12, 0.54, -0.23), (0.10, 0.10, 0.06), (76, 246, 168), emissive=True)
                self._box(self._idol_entity, (0.12, 0.54, -0.23), (0.10, 0.10, 0.06), (76, 246, 168), emissive=True)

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
                # Standing tarnished brass candle stand with one still-lit candle & one snuffed stub
                self._box(lit_b, (cx_p, 0.56, cz_p), (0.16, 1.12, 0.16), brass)
                self._box(lit_b, (cx_p, 0.06, cz_p), (0.48, 0.12, 0.48), brass)
                self._box(lit_b, (cx_p, 1.28, cz_p), (0.12, 0.34, 0.12), wax)
                self._box(unlit_b, (cx_p, 1.52, cz_p), (0.10, 0.16, 0.10), candle_flame, emissive=True)

        # Subtle knocked-askew oak pew tucked along one side wall clear of doorways
        if "E" not in spec.doors:
            self._box(lit_b, (hx - 1.55, 0.32, 2.4), (0.72, 0.58, 2.2), pew_oak, rot=(0, 14, 12 if rid % 2 == 0 else 0))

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

    def update(self, time_s: float, sun_light, ambient_light, mining_session: MiningSession | None = None) -> None:
        if not self.root.enabled:
            return

        # Moody subterranean lighting (cool crystal-teal for Echoing Caverns, warm torchlight for Sunken Sun Tomb)
        torch_pulse = 0.93 + 0.07 * math.sin(time_s * 9.2) + 0.04 * math.cos(time_s * 14.5)
        sun_light.position = Vec3(2.5, 6.2, 4.5)
        sun_light.look_at(Vec3(0.0, 0.0, 0.0))
        if self.dungeon.theme == "ancient_vault":
            sun_light.color = color.rgb32(
                min(255, int(134 * torch_pulse)),
                min(255, int(208 * torch_pulse)),
                min(255, int(226 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(44, 56, 70)
            scene.fog_color = color.rgb32(8, 12, 18)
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
        else:
            sun_light.color = color.rgb32(
                min(255, int(232 * torch_pulse)),
                min(255, int(162 * torch_pulse)),
                min(255, int(98 * torch_pulse)),
            )
            ambient_light.color = color.rgb32(72, 54, 42)
            scene.fog_color = color.rgb32(18, 12, 12)
        scene.fog_density = (16.0, 44.0)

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
