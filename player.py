"""Explorer character physics, animation mesh, and smooth damped 3D camera."""
from __future__ import annotations

import math

import numpy as np

from world import FAST_TRAVEL_SPOTS, MeshBuilder, World, dominant_biome


def _wrap_angle(a: float) -> float:
    while a > math.pi:
        a -= 2.0 * math.pi
    while a < -math.pi:
        a += 2.0 * math.pi
    return a


class Player:
    """Roaming blocky explorer with walking, sprinting, jumping, slope/bridge physics, and stride animation."""

    def __init__(self, start_biome: str = "mesa") -> None:
        spot = FAST_TRAVEL_SPOTS.get(start_biome, FAST_TRAVEL_SPOTS["mesa"])
        self.x: float = spot.x
        self.y: float = 0.0
        self.z: float = spot.z
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.vz: float = 0.0
        self.facing_yaw: float = spot.facing_yaw
        self.grounded: bool = True
        self.in_water: bool = False
        self.walk_phase: float = 0.0
        self.speed_ratio: float = 0.0
        self.ground_y: float = 0.0

    def teleport(self, x: float, z: float, facing_yaw: float, world: World) -> None:
        self.x = x
        self.z = z
        gy, in_w = world.sample_ground(x, z)
        self.y = gy
        self.ground_y = gy
        self.vx = self.vy = self.vz = 0.0
        self.grounded = True
        self.in_water = in_w
        self.facing_yaw = facing_yaw

    def update(
        self,
        dt: float,
        move_fwd: float,
        move_right: float,
        cam_yaw: float,
        sprint: bool,
        jump: bool,
        world: World,
    ) -> None:
        dt = min(dt, 0.06)

        # Compute horizontal wish direction relative to camera heading
        # Camera sits at (+sin(cam_yaw), +cos(cam_yaw)) behind player, looking toward (-sin(cam_yaw), -cos(cam_yaw))
        fwd_x = -math.sin(cam_yaw)
        fwd_z = -math.cos(cam_yaw)
        right_x = math.cos(cam_yaw)
        right_z = -math.sin(cam_yaw)

        wish_x = fwd_x * move_fwd + right_x * move_right
        wish_z = fwd_z * move_fwd + right_z * move_right
        wish_len = math.hypot(wish_x, wish_z)
        if wish_len > 1e-4:
            wish_x /= wish_len
            wish_z /= wish_len

        base_speed = 6.8 if sprint else 4.3
        if self.in_water:
            base_speed *= 0.65

        target_vx = wish_x * base_speed
        target_vz = wish_z * base_speed

        # Snappy acceleration on ground, gentler air control while jumping
        accel = 16.0 if self.grounded else 6.5
        blend = 1.0 - math.exp(-accel * dt)
        self.vx += (target_vx - self.vx) * blend
        self.vz += (target_vz - self.vz) * blend

        # Jump impulse (with slight forgiveness if grounded)
        if jump and self.grounded:
            self.vy = 6.6
            self.grounded = False

        # Gravity
        self.vy -= 17.5 * dt

        # Propose horizontal move & resolve solid prop collisions
        next_x = self.x + self.vx * dt
        next_z = self.z + self.vz * dt
        next_x, next_z = world.resolve_collisions(next_x, next_z)

        # Steep cliff blocking when walking (allow stepping up terraces <= 0.72 units, higher requires jump!)
        next_gy, next_water = world.sample_ground(next_x, next_z)
        if next_gy > self.y + 0.72:
            # Try sliding along X or Z independently so player glides smoothly along cliff faces
            gx_only, _ = world.sample_ground(next_x, self.z)
            gz_only, _ = world.sample_ground(self.x, next_z)
            if gx_only <= self.y + 0.72:
                next_z = self.z
                self.vz = 0.0
                next_gy, next_water = world.sample_ground(next_x, next_z)
            elif gz_only <= self.y + 0.72:
                next_x = self.x
                self.vx = 0.0
                next_gy, next_water = world.sample_ground(next_x, next_z)
            else:
                next_x, next_z = self.x, self.z
                self.vx = self.vz = 0.0
                next_gy, next_water = world.sample_ground(next_x, next_z)

        self.x = next_x
        self.z = next_z
        self.ground_y = next_gy
        self.in_water = next_water

        # Vertical integration & landing
        self.y += self.vy * dt
        if self.y <= next_gy:
            self.y = next_gy
            if self.vy < 0.0:
                self.vy = 0.0
            self.grounded = True
        else:
            # Keep grounded when stepping down gentle slopes
            if self.grounded and self.vy <= 0.0 and (self.y - next_gy) < 0.45:
                self.y = next_gy
            else:
                self.grounded = False

        # Smoothly turn character toward movement direction
        horiz_speed = math.hypot(self.vx, self.vz)
        self.speed_ratio = min(1.0, horiz_speed / 6.5)
        if horiz_speed > 0.25:
            target_yaw = math.atan2(self.vx, self.vz)
            diff = _wrap_angle(target_yaw - self.facing_yaw)
            self.facing_yaw = _wrap_angle(self.facing_yaw + diff * (1.0 - math.exp(-13.0 * dt)))
            if self.grounded:
                self.walk_phase += dt * (4.5 + horiz_speed * 1.45)
        else:
            # Gently settle stride back to rest
            self.walk_phase *= math.exp(-6.0 * dt)

    def build_mesh(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Build animated chunky low-poly explorer mesh + terrain-projected ground shadow."""
        mb = MeshBuilder()
        px, py, pz = self.x, self.y, self.z
        yaw = self.facing_yaw
        c, s = math.cos(yaw), math.sin(yaw)

        # Ground contact shadow shrinks slightly as player jumps higher!
        jump_h = max(0.0, py - self.ground_y)
        sh_scale = max(0.42, 1.0 - jump_h * 0.22)
        biome = dominant_biome(px, pz)
        shadow_col = {
            "mesa": (102, 50, 34),
            "valley": (20, 44, 30),
            "alpine": (112, 130, 160),
        }[biome]
        mb.add_box(px, self.ground_y + 0.04, pz, 0.92 * sh_scale, 0.05, 0.92 * sh_scale, shadow_col, yaw=yaw)

        # Subtle walking bounce & leg swing
        stride = math.sin(self.walk_phase) * 0.16 * self.speed_ratio if self.grounded else 0.12
        bob = abs(math.sin(self.walk_phase)) * 0.06 * self.speed_ratio if self.grounded else 0.0

        def loc(lx: float, ly: float, lz: float):
            return (px + lx * c + lz * s, py + ly + bob, pz - lx * s + lz * c)

        # Legs (animated stride)
        mb.add_box(*loc(-0.14, 0.26, stride), 0.20, 0.50, 0.22, (52, 60, 86), yaw=yaw)
        mb.add_box(*loc(0.14, 0.26, -stride), 0.20, 0.50, 0.22, (52, 60, 86), yaw=yaw)

        # Teal cloak / torso (contrasts sharply against mesa, valley, and snow!)
        mb.add_box(*loc(0.0, 0.78, 0.0), 0.56, 0.58, 0.36, (38, 198, 218), yaw=yaw)

        # Swinging arms
        mb.add_box(*loc(-0.36, 0.76, -stride * 0.8), 0.15, 0.44, 0.18, (32, 168, 192), yaw=yaw)
        mb.add_box(*loc(0.36, 0.76, stride * 0.8), 0.15, 0.44, 0.18, (32, 168, 192), yaw=yaw)

        # Warm amber adventurer backpack (mounted on back = -z in facing frame)
        mb.add_box(*loc(0.0, 0.82, -0.25), 0.40, 0.46, 0.24, (244, 174, 54), yaw=yaw)

        # Coral scarf
        mb.add_box(*loc(0.0, 1.09, 0.0), 0.48, 0.14, 0.40, (246, 86, 86), yaw=yaw)

        # Head + western mesa wide-brim explorer hat
        mb.add_box(*loc(0.0, 1.32, 0.0), 0.38, 0.36, 0.38, (246, 208, 174), yaw=yaw)
        mb.add_box(*loc(0.0, 1.54, 0.0), 0.66, 0.10, 0.66, (162, 102, 54), yaw=yaw)
        mb.add_box(*loc(0.0, 1.65, 0.0), 0.36, 0.18, 0.36, (146, 90, 48), yaw=yaw)

        return mb.build()


class Camera:
    """Smooth damped 3D camera supporting Third-Person Follow-Cam, First-Person, and Isometric Diorama."""

    MODES = ("third_person", "first_person", "isometric")
    MODE_LABELS = {
        "third_person": "3RD-PERSON",
        "first_person": "1ST-PERSON",
        "isometric": "ISOMETRIC",
    }

    def __init__(self, yaw: float = 0.28, mode: str = "third_person") -> None:
        self.mode_idx: int = self.MODES.index(mode) if mode in self.MODES else 0
        self.yaw: float = yaw
        self.target_yaw: float = yaw
        self.pitch: float = self._default_pitch()
        self.target_pitch: float = self.pitch
        self.zoom: float = 1.0
        self.target_zoom: float = 1.0

        # Smooth follow anchor
        self.focus_x: float = 0.0
        self.focus_y: float = 0.0
        self.focus_z: float = 0.0
        self._initialized: bool = False

    @property
    def mode(self) -> str:
        return self.MODES[self.mode_idx]

    @property
    def mode_label(self) -> str:
        return self.MODE_LABELS[self.mode]

    def _default_pitch(self) -> float:
        if self.mode == "first_person":
            return 0.08
        if self.mode == "isometric":
            return 0.56
        return 0.26

    def cycle_mode(self) -> str:
        self.mode_idx = (self.mode_idx + 1) % len(self.MODES)
        self.target_pitch = self._default_pitch()
        return self.mode_label

    def snap_to(self, player: Player, yaw: float | None = None) -> None:
        if yaw is not None:
            self.yaw = self.target_yaw = yaw
        self.pitch = self.target_pitch = self._default_pitch()
        self.zoom = self.target_zoom
        self.focus_x = player.x
        self.focus_y = player.y
        self.focus_z = player.z
        self._initialized = True

    def orbit(self, dyaw: float, dpitch: float = 0.0) -> None:
        self.target_yaw += dyaw
        min_p = -0.25 if self.mode == "first_person" else 0.08
        max_p = 0.55 if self.mode == "first_person" else 1.05
        self.target_pitch = max(min_p, min(max_p, self.target_pitch + dpitch))

    def adjust_zoom(self, factor: float) -> None:
        self.target_zoom = max(0.65, min(1.85, self.target_zoom * factor))

    def update(self, dt: float, player: Player) -> None:
        dt = min(dt, 0.06)
        if not self._initialized:
            self.snap_to(player)
            return

        k_ang = 1.0 - math.exp(-12.0 * dt)
        k_pos = 1.0 - math.exp(-10.0 * dt)
        self.yaw += (self.target_yaw - self.yaw) * k_ang
        self.pitch += (self.target_pitch - self.pitch) * k_ang
        self.zoom += (self.target_zoom - self.zoom) * k_ang
        self.focus_x += (player.x - self.focus_x) * k_pos
        self.focus_y += (player.y - self.focus_y) * k_pos
        self.focus_z += (player.z - self.focus_z) * k_pos

    def get_view(self, world: World) -> tuple[np.ndarray, np.ndarray, float]:
        """Return (cam_pos, look_at, fov_scale) for the active camera mode."""
        if self.mode == "first_person":
            eye = np.array([self.focus_x, self.focus_y + 1.48, self.focus_z], dtype=np.float32)
            fwd = np.array(
                [
                    -math.sin(self.yaw) * math.cos(self.pitch),
                    -math.sin(self.pitch),
                    -math.cos(self.yaw) * math.cos(self.pitch),
                ],
                dtype=np.float32,
            )
            return eye, eye + fwd * 10.0, 0.72

        if self.mode == "isometric":
            dist = 18.5 / self.zoom
            pos = np.array(
                [
                    self.focus_x + dist * math.cos(self.pitch) * math.sin(self.yaw),
                    self.focus_y + 0.6 + dist * math.sin(self.pitch),
                    self.focus_z + dist * math.cos(self.pitch) * math.cos(self.yaw),
                ],
                dtype=np.float32,
            )
            look = np.array([self.focus_x, self.focus_y + 0.5, self.focus_z], dtype=np.float32)
            return pos, look, 0.96

        # Closer third-person follow-cam (matching tp_canyon_sunset.png!)
        dist = 5.6 / self.zoom
        pos_x = self.focus_x + dist * math.cos(self.pitch) * math.sin(self.yaw)
        pos_z = self.focus_z + dist * math.cos(self.pitch) * math.cos(self.yaw)
        pos_y = self.focus_y + 1.45 + dist * math.sin(self.pitch)

        # Keep camera cleanly above ground so terrain never blocks the lens
        cam_ground, _ = world.sample_ground(pos_x, pos_z)
        pos_y = max(pos_y, cam_ground + 0.95)

        look_x = self.focus_x - math.sin(self.yaw) * 4.5
        look_z = self.focus_z - math.cos(self.yaw) * 4.5
        look_y = self.focus_y + 0.95 - math.sin(self.pitch) * 1.4
        return (
            np.array([pos_x, pos_y, pos_z], dtype=np.float32),
            np.array([look_x, look_y, look_z], dtype=np.float32),
            0.72,
        )
