"""Indiana Jones-styled Desert Mesa Dungeon: Sunken Sun Tomb interior zone.

Rendered separately from the overworld for crisp performance and moody underground torchlight:
- Engine-agnostic `TombWorldData` implements the exact `sample_ground()` / `resolve_collisions()`
  contract as `WorldData`, plus indoor `camera_bounds` so 3rd-person camera never clips outside walls.
- `TombScene` constructs a carved sandstone central sanctum with a sunken golden sun mosaic floor,
  fluted columns, flickering torch sconces & braziers with live Panda3D PointLights, a stepped
  golden idol altar, and rich Gold, Silver, Quartz, and Ancient Sunstone ore deposits.
"""
from __future__ import annotations

import math

from ursina import Entity, PointLight, Vec3, color, scene
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from mining import MiningSession, OreDeposit
from mining_visuals import OreDepositNodeVisual
from world_data import CircleCollider


TOMB_HALF_X = 11.2
TOMB_MIN_Z = -11.2
TOMB_MAX_Z = 13.2
TOMB_CEIL_Y = 7.2

# Interior coordinates where the player spawns upon entering and can exit back to Red-Rock Mesa
TOMB_ENTRY_SPAWN = (0.0, -8.8, 0.0)       # (x, z, facing_deg facing +Z North into chamber)
TOMB_EXIT_PORTAL = (0.0, -10.5, 2.4)      # (x, z, trigger_radius)


class TombWorldData:
    """Engine-agnostic collision, floor elevation, and ore deposit database for the Sunken Sun Tomb."""

    def __init__(self) -> None:
        self.colliders: list[CircleCollider] = []
        self.ore_deposits: list[OreDeposit] = []
        self.torch_positions: list[tuple[float, float, float]] = []
        self.camera_bounds: tuple[float, float, float, float, float] = (
            -TOMB_HALF_X + 0.65,
            TOMB_HALF_X - 0.65,
            TOMB_MIN_Z + 0.65,
            TOMB_MAX_Z - 0.65,
            TOMB_CEIL_Y - 0.65,
        )
        self._register_layout()

    def _register_layout(self) -> None:
        # 6 towering fluted sandstone columns framing the central hall
        self.pillar_coords: list[tuple[float, float]] = [
            (-5.4, -4.0),
            (5.4, -4.0),
            (-5.4, 1.8),
            (5.4, 1.8),
            (-5.4, 7.2),
            (5.4, 7.2),
        ]
        for px, pz in self.pillar_coords:
            self.colliders.append(CircleCollider(px, pz, 0.92))

        # Central Golden Sun Idol pedestal at the North raised dais
        self.colliders.append(CircleCollider(0.0, 11.4, 1.05))
        # Twin flanking altar braziers
        self.colliders.append(CircleCollider(-2.6, 10.6, 0.55))
        self.colliders.append(CircleCollider(2.6, 10.6, 0.55))

        # Torch / brazier light coordinates (central hall pillars + altar braziers + entry sconces)
        self.torch_positions = [
            (-4.55, 2.9, -4.0),
            (4.55, 2.9, -4.0),
            (-4.55, 2.9, 1.8),
            (4.55, 2.9, 1.8),
            (-4.55, 2.9, 7.2),
            (4.55, 2.9, 7.2),
            (-2.6, 1.85, 10.6),
            (2.6, 1.85, 10.6),
            (0.0, 2.35, 11.4),  # warm golden shimmer above the Sun Idol
        ]

        # Rich mineral & relic ore deposits nestled along the tomb walls & alcoves!
        raw_deposits = [
            ("tomb_gold_w1", "gold", -8.8, -1.6, 1.08, 22.0),
            ("tomb_sunstone_w2", "sunstone", -8.8, 4.6, 1.12, -18.0),
            ("tomb_silver_e1", "silver", 8.8, -1.6, 1.05, -28.0),
            ("tomb_gold_e2", "gold", 8.8, 4.6, 1.10, 35.0),
            ("tomb_quartz_nw", "quartz", -8.2, 9.8, 1.04, 14.0),
            ("tomb_sunstone_ne", "sunstone", 8.2, 9.8, 1.14, -40.0),
        ]
        for dep_id, dep_type, dx, dz, sc, rot in raw_deposits:
            dy, _ = self.sample_ground(dx, dz)
            self.ore_deposits.append(
                OreDeposit(
                    id=dep_id,
                    deposit_type=dep_type,
                    biome="tomb",
                    x=dx,
                    y=dy,
                    z=dz,
                    scale=sc,
                    rot_deg=rot,
                )
            )
            self.colliders.append(CircleCollider(dx, dz, 0.82 * sc))

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        """Return (floor_y, is_in_water) inside the Sunken Sun Tomb (stepped dais at north end)."""
        if abs(x) <= 4.4 and z >= 9.6:
            return 0.64, False
        if abs(x) <= 5.2 and z >= 8.8:
            return 0.32, False
        return 0.0, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
        """Clamp explorer inside stone walls and push smoothly out of columns, altar, and ore nodes."""
        x = max(-TOMB_HALF_X + player_radius + 0.2, min(TOMB_HALF_X - player_radius - 0.2, x))
        z = max(TOMB_MIN_Z + player_radius + 0.2, min(TOMB_MAX_Z - player_radius - 0.2, z))
        for col in self.colliders:
            dx = x - col.x
            dz = z - col.z
            min_d = col.radius + player_radius
            d2 = dx * dx + dz * dz
            if d2 < min_d * min_d:
                d = math.sqrt(d2) if d2 > 1e-8 else 1e-4
                push = min_d - d
                x += (dx / d) * push
                z += (dz / d) * push
        return x, z

    def is_near_exit(self, px: float, pz: float) -> bool:
        ex, ez, er = TOMB_EXIT_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)


class TombScene:
    """Dedicated Ursina 3D scene for the Indiana Jones-inspired Sunken Sun Tomb interior."""

    def __init__(self, data: TombWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self._torch_flames: list[tuple[Entity, Entity, float]] = []
        self._torch_lights: list[tuple[PointLight, tuple[float, float, float], float]] = []
        self._ore_visuals: list[OreDepositNodeVisual] = []
        self._idol_entity: Entity | None = None

        self._build_chamber()
        self._build_altar_and_idol()
        self._build_torches()
        self._build_ore_deposits()

    def _box(
        self,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        parent: Entity | None = None,
        emissive: bool = False,
    ) -> Entity:
        return Entity(
            parent=parent or self.root,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    def _build_chamber(self) -> None:
        sand_dark = (104, 76, 54)
        sand_mid = (138, 102, 70)
        sand_warm = (164, 122, 82)
        sand_trim = (188, 146, 94)
        gold_inlay = (224, 176, 62)

        # Stone floor slab + carved checkerboard flagstone tiles
        self._box((0.0, -0.30, 1.0), (24.0, 0.60, 26.0), (88, 66, 48))
        for ix in range(-5, 6):
            for iz in range(-5, 7):
                tile_col = sand_mid if (ix + iz) % 2 == 0 else (122, 90, 62)
                self._box((ix * 2.1, 0.01, iz * 2.1), (1.98, 0.04, 1.98), tile_col)

        # Central sunken Golden Sun-Disk Floor Mosaic
        self._box((0.0, 0.04, 1.8), (4.6, 0.05, 4.6), sand_dark, rot=(0, 45, 0))
        self._box((0.0, 0.06, 1.8), (3.4, 0.05, 3.4), gold_inlay, rot=(0, 0, 0))
        self._box((0.0, 0.08, 1.8), (2.4, 0.05, 2.4), sand_warm, rot=(0, 45, 0))
        self._box((0.0, 0.10, 1.8), (1.1, 0.05, 1.1), (248, 204, 82), emissive=True)

        # Perimeter carved sandstone walls + decorative stepped frieze bands
        wall_h = TOMB_CEIL_Y + 0.6
        self._box((-TOMB_HALF_X - 0.5, wall_h * 0.5, 1.0), (1.0, wall_h, 25.8), sand_mid)
        self._box((TOMB_HALF_X + 0.5, wall_h * 0.5, 1.0), (1.0, wall_h, 25.8), sand_mid)
        self._box((0.0, wall_h * 0.5, TOMB_MAX_Z + 0.5), (23.8, wall_h, 1.0), sand_mid)
        # South wall split around the sunlit Exit Archway
        self._box((-6.7, wall_h * 0.5, TOMB_MIN_Z - 0.5), (10.2, wall_h, 1.0), sand_mid)
        self._box((6.7, wall_h * 0.5, TOMB_MIN_Z - 0.5), (10.2, wall_h, 1.0), sand_mid)
        self._box((0.0, 5.65, TOMB_MIN_Z - 0.5), (3.8, 3.5, 1.0), sand_mid)

        # Sunlit desert glow through the South Exit Archway so the player immediately sees the way out!
        self._box((0.0, 1.95, TOMB_MIN_Z - 0.85), (2.8, 3.9, 0.25), (255, 208, 132), emissive=True)
        self._box((-1.65, 2.0, TOMB_MIN_Z + 0.15), (0.65, 4.0, 0.9), sand_trim)
        self._box((1.65, 2.0, TOMB_MIN_Z + 0.15), (0.65, 4.0, 0.9), sand_trim)
        self._box((0.0, 4.15, TOMB_MIN_Z + 0.2), (4.2, 0.65, 1.05), sand_trim)
        # Carved golden sun glyph above exit doorway
        self._box((0.0, 4.78, TOMB_MIN_Z + 0.24), (0.85, 0.42, 0.28), gold_inlay, emissive=True)

        # Horizontal temple frieze bands along West, East, and North walls
        for band_y, col in ((1.15, sand_dark), (4.4, sand_trim), (6.45, sand_dark)):
            self._box((-TOMB_HALF_X + 0.08, band_y, 1.0), (0.28, 0.36, 24.4), col)
            self._box((TOMB_HALF_X - 0.08, band_y, 1.0), (0.28, 0.36, 24.4), col)
            self._box((0.0, band_y, TOMB_MAX_Z - 0.08), (22.4, 0.36, 0.28), col)

        # Ceiling slab & massive carved transverse stone beams
        self._box((0.0, TOMB_CEIL_Y + 0.45, 1.0), (24.4, 0.9, 26.4), (58, 44, 34))
        for bz in (-7.2, -4.0, 1.8, 7.2, 10.6):
            self._box((0.0, TOMB_CEIL_Y - 0.28, bz), (22.6, 0.65, 0.95), sand_dark)

        # 6 Towering Fluted Sandstone Pillars with stepped plinths & capitals
        for px, pz in self.data.pillar_coords:
            self._box((px, 0.35, pz), (1.72, 0.70, 1.72), sand_dark)
            self._box((px, 0.82, pz), (1.44, 0.28, 1.44), sand_trim)
            self._box((px, 3.75, pz), (1.14, 5.65, 1.14), sand_warm)
            # Decorative golden collar ring near top
            self._box((px, 6.05, pz), (1.30, 0.24, 1.30), gold_inlay)
            self._box((px, 6.68, pz), (1.68, 0.62, 1.68), sand_dark)

        # Weathered temple rubble & hanging cavern vines for Indiana Jones atmosphere
        for rx, rz, sc, rot in (
            (-9.6, -7.2, 0.72, 24),
            (9.4, -7.6, 0.85, -18),
            (-9.8, 1.4, 0.60, 40),
            (9.7, 1.6, 0.66, -32),
        ):
            self._box((rx, 0.32 * sc, rz), (1.1 * sc, 0.64 * sc, 0.9 * sc), sand_dark, rot=(6, rot, -8))

        for vx, vz, vh in ((-7.2, -5.8, 2.3), (7.6, -3.2, 1.9), (-6.8, 5.4, 2.6), (7.2, 6.4, 2.1)):
            self._box((vx, TOMB_CEIL_Y - vh * 0.5, vz), (0.14, vh, 0.14), (58, 92, 54))
            self._box((vx + 0.18, TOMB_CEIL_Y - vh * 0.38, vz), (0.12, vh * 0.72, 0.12), (48, 82, 46))

    def _build_altar_and_idol(self) -> None:
        sand_trim = (186, 142, 92)
        sand_dark = (108, 78, 54)
        gold_rich = (248, 198, 56)
        gold_bright = (255, 232, 118)

        # Two-step sandstone altar dais at the north end
        self._box((0.0, 0.16, 10.9), (10.4, 0.32, 4.3), sand_dark)
        self._box((0.0, 0.48, 11.3), (8.8, 0.32, 3.5), sand_trim)

        # Carved sun-glyph backdrop tablet behind the altar
        self._box((0.0, 3.35, 12.85), (5.8, 5.2, 0.48), sand_dark)
        self._box((0.0, 3.65, 12.58), (2.2, 2.2, 0.20), gold_rich, rot=(0, 0, 45), emissive=True)
        self._box((0.0, 3.65, 12.48), (1.2, 1.2, 0.22), sand_dark)
        self._box((0.0, 3.65, 12.42), (0.58, 0.58, 0.24), gold_bright, emissive=True)

        # Stepped pedestal for the Golden Sun Idol
        self._box((0.0, 1.02, 11.4), (1.7, 0.76, 1.7), sand_dark)
        self._box((0.0, 1.56, 11.4), (1.18, 0.36, 1.18), sand_trim)

        # Gleaming blocky Indiana Jones-style Golden Sun Idol hovering gently on the pedestal!
        self._idol_entity = Entity(parent=self.root, position=(0.0, 2.15, 11.4))
        self._box((0.0, 0.0, 0.0), (0.56, 0.74, 0.46), gold_rich, parent=self._idol_entity)
        self._box((0.0, 0.50, 0.0), (0.46, 0.44, 0.42), gold_bright, parent=self._idol_entity)
        # Crown sun-rays + glowing emerald eyes
        self._box((0.0, 0.80, 0.0), (0.78, 0.18, 0.18), gold_bright, parent=self._idol_entity, emissive=True)
        self._box((-0.12, 0.52, -0.22), (0.10, 0.10, 0.06), (76, 246, 168), parent=self._idol_entity, emissive=True)
        self._box((0.12, 0.52, -0.22), (0.10, 0.10, 0.06), (76, 246, 168), parent=self._idol_entity, emissive=True)

        # Twin stone fire braziers flanking the altar
        for bx in (-2.6, 2.6):
            self._box((bx, 1.02, 10.6), (0.82, 0.76, 0.82), sand_dark)
            self._box((bx, 1.48, 10.6), (1.02, 0.24, 1.02), (76, 62, 52))
            self._box((bx, 1.62, 10.6), (0.64, 0.14, 0.64), (218, 84, 34), emissive=True)

    def _build_torches(self) -> None:
        # 6 wall-mounted pillar torch sconces facing inward toward the center aisle
        for idx, (px, pz) in enumerate(self.data.pillar_coords):
            inward = 0.74 if px < 0 else -0.74
            tx = px + inward
            ty = 2.65
            # Iron wall bracket + wooden torch shaft
            self._box((px + inward * 0.62, ty - 0.15, pz), (0.48, 0.12, 0.14), (62, 66, 74))
            self._box((tx, ty - 0.12, pz), (0.14, 0.62, 0.14), (112, 72, 42))
            outer = self._box((tx, ty + 0.34, pz), (0.26, 0.42, 0.26), (255, 144, 42), emissive=True)
            inner = self._box((tx, ty + 0.38, pz), (0.14, 0.28, 0.14), (255, 236, 134), emissive=True)
            self._torch_flames.append((outer, inner, idx * 1.45))

        # Flames for the twin altar braziers
        for idx, bx in enumerate((-2.6, 2.6)):
            outer = self._box((bx, 1.88, 10.6), (0.42, 0.56, 0.42), (255, 136, 38), emissive=True)
            inner = self._box((bx, 1.96, 10.6), (0.24, 0.38, 0.24), (255, 234, 128), emissive=True)
            self._torch_flames.append((outer, inner, 6.0 + idx * 1.7))

        # Live warm flickering PointLights (disabled while outdoors!)
        light_specs = [
            ((-4.3, 3.2, -4.0), (255, 168, 72), 0.3),
            ((4.3, 3.2, -4.0), (255, 168, 72), 1.4),
            ((-4.3, 3.2, 1.8), (255, 174, 82), 2.5),
            ((4.3, 3.2, 1.8), (255, 174, 82), 3.6),
            ((0.0, 3.0, 10.8), (255, 198, 96), 7.1),
        ]
        for pos, rgb, ph in light_specs:
            pl = PointLight(parent=self.root, position=pos, color=color.rgb32(0, 0, 0))
            pl.attenuation = (1.0, 0.08, 0.02)
            self._torch_lights.append((pl, (rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0), ph))

    def _build_ore_deposits(self) -> None:
        for dep in self.data.ore_deposits:
            self._ore_visuals.append(OreDepositNodeVisual(dep, parent=self.root))

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        if not active:
            for pl, _, _ in self._torch_lights:
                pl.color = color.rgb32(0, 0, 0)

    def update(self, time_s: float, sun_light, ambient_light, mining_session: MiningSession | None = None) -> None:
        if not self.root.enabled:
            return

        # Moody Indiana Jones flickering warm torch key light (keeps all lit_with_shadows_shader
        # entities—player, pickaxe, ore boulders, pillars, floor—warmly lit with zero black silhouettes!)
        torch_pulse = 0.93 + 0.07 * math.sin(time_s * 9.2) + 0.04 * math.cos(time_s * 14.5)
        sun_light.position = Vec3(2.5, 6.2, 4.5)
        sun_light.look_at(Vec3(0.0, 0.0, 1.5))
        sun_light.color = color.rgb32(
            min(255, int(232 * torch_pulse)),
            min(255, int(162 * torch_pulse)),
            min(255, int(98 * torch_pulse)),
        )
        ambient_light.color = color.rgb32(72, 54, 42)
        scene.fog_color = color.rgb32(18, 12, 12)
        scene.fog_density = (16.0, 44.0)

        # Animate torch flames
        for outer, inner, ph in self._torch_flames:
            f1 = 0.86 + 0.22 * math.sin(time_s * 10.5 + ph)
            f2 = 0.84 + 0.24 * math.cos(time_s * 13.2 + ph)
            outer.scale_y = 0.44 * f1
            outer.rotation_y = time_s * 55.0 + ph * 20.0
            inner.scale_y = 0.30 * f2
            inner.rotation_y = -time_s * 75.0

        # Flicker tomb torch PointLights warmly
        for pl, (lr, lg, lb), ph in self._torch_lights:
            flk = 0.92 + 0.14 * math.sin(time_s * 9.8 + ph) + 0.06 * math.cos(time_s * 15.1 + ph * 1.3)
            pl.color = color.rgb32(
                min(255, int(lr * 255 * flk)),
                min(255, int(lg * 255 * flk)),
                min(255, int(lb * 255 * flk)),
            )

        # Subtle mystical hover/glint on the Golden Sun Idol
        if self._idol_entity is not None:
            self._idol_entity.y = 2.18 + math.sin(time_s * 2.2) * 0.05
            self._idol_entity.rotation_y = math.sin(time_s * 0.9) * 8.0

        # Sync tomb ore deposit visuals (pulse if currently in strike window!)
        strike_dep = (
            mining_session.target_deposit
            if (mining_session is not None and mining_session.state == MiningSession.STRIKE)
            else None
        )
        for vis in self._ore_visuals:
            vis.sync(time_s, is_striking_target=(vis.deposit is strike_dep))
