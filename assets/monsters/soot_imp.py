"""Soot Imp monster definition (tiny jet-black playful Fiend that nips and darts away in zig-zags)."""
from __future__ import annotations

import math

from assets.monsters.base import Fiend, _wrap_deg
from core.steering import nav_of


class SootImp(Fiend):
    """Tiny jet-black devil with glowing cyan eyes, bat wings, and a twitching forked tail.
    Casts no spells; plays mischievous hit-and-run tag by darting in for a quick melee nip
    and immediately bolting away in a playful zig-zag loop.
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
    can_cast_magic: bool = False

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self._dart_timer: float = 0.0
        self._zigzag_sign: float = 1.0 if (seed % 2 == 0) else -1.0

    @property
    def species_id(self) -> str:
        return "soot_imp"

    @property
    def name(self) -> str:
        return "Soot Imp"

    @property
    def max_hp(self) -> int:
        return 6

    @property
    def move_speed(self) -> float:
        return 3.60 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.80

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 1.65

    @property
    def attack_damage(self) -> int:
        return 1

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.28

    @property
    def is_darting_away(self) -> bool:
        return self._dart_timer > 0.0

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Mischievous tag AI: scamper in to nip, then bolt away in a zig-zag arc to bait pursuit."""
        dt = min(dt, 0.05)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_cooldown_timer > 0.0:
            self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        if self._dart_timer > 0.0:
            self._dart_timer = max(0.0, self._dart_timer - dt)
        if self.flee_timer > 0.0:
            self.flee_timer = max(0.0, self.flee_timer - dt)

        if not self.alive:
            self.death_timer += dt
            if self.death_timer < 0.30:
                nx = self.x + self.vx * dt
                nz = self.z + self.vz * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                self.x, self.z = nx, nz
                self.y = world.sample_ground(self.x, self.z)[0]
                damp = math.exp(-8.0 * dt)
                self.vx *= damp
                self.vz *= damp
            if self.death_timer >= 1.25:
                self.removed = True
            return 0

        dx_p = px - self.x
        dz_p = pz - self.z
        dist_p = math.hypot(dx_p, dz_p)
        dist_home = math.hypot(self.x - self.home_x, self.z - self.home_z)

        if player_alive and dist_p <= self.sight_range:
            self.engaged = True
        elif not player_alive or dist_p > self.leash_range or dist_home > self.leash_range * 1.4:
            self.engaged = False
            self._dart_timer = 0.0

        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0
        dealt_damage = 0

        if self.engaged and player_alive:
            inv_d = 1.0 / max(1e-4, dist_p)
            dir_x = dx_p * inv_d
            dir_z = dz_p * inv_d

            if self._dart_timer > 0.0:
                # Playful zig-zag escape away from the player after a nip
                perp_x = -dir_z * self._zigzag_sign
                perp_z = dir_x * self._zigzag_sign
                swerve = 0.58 * math.sin(self._dart_timer * 5.2)
                raw_x = -dir_x + perp_x * (0.48 + swerve)
                raw_z = -dir_z + perp_z * (0.48 + swerve)
                rn = math.hypot(raw_x, raw_z)
                if rn > 1e-4:
                    wish_x, wish_z = raw_x / rn, raw_z / rn
                target_speed = self.move_speed * 1.08
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                self.facing_deg = _wrap_deg(self.facing_deg + _wrap_deg(tgt_deg - self.facing_deg) * min(1.0, 12.0 * dt))
            else:
                # Charge straight in to nip!
                if dist_p > 1e-4:
                    self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
                if dist_p > self.attack_range * 0.88:
                    wish_x, wish_z = dir_x, dir_z
                    target_speed = self.move_speed
                if dist_p <= self.attack_range and self.attack_cooldown_timer <= 0.0:
                    self.attack_cooldown_timer = self.attack_cooldown
                    self.attack_swing_timer = 0.30
                    dealt_damage = self.attack_damage
                    # Immediately dart away in a playful zig-zag!
                    self._dart_timer = self._rng.uniform(1.65, 2.35)
                    self._zigzag_sign = -self._zigzag_sign if self._rng.random() < 0.7 else self._zigzag_sign
        else:
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.65:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    self._wander_x, self._wander_z = self.pick_wander_spot(world, 1.4, 4.4)
                    self._wander_wait = self._rng.uniform(0.6, 1.8)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                self.facing_deg = _wrap_deg(self.facing_deg + _wrap_deg(tgt_deg - self.facing_deg) * min(1.0, 9.5 * dt))

        target_speed *= self.water_speed_multiplier(world, self.x, self.z)
        accel = 12.0 if target_speed > 0.0 else 9.0
        blend = 1.0 - math.exp(-accel * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        nx, nz = self.steer(world, nx, nz, dt)
        gy, in_water = world.sample_ground(nx, nz)
        gy = self.water_surface_y(world, nx, nz, gy, in_water)
        if not self.is_water_blocked(world, gy, in_water):
            self.x, self.z = nx, nz
            self.y = gy
        else:
            self.vx *= -0.35
            self.vz *= -0.35
            if not self.engaged:
                self._wander_x, self._wander_z = self.x, self.z  # give up on that spot and pick another

        h_spd = math.hypot(self.vx, self.vz) * nav_of(self).pace
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.15:
            self.walk_phase += dt * (6.8 + h_spd * 2.2)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)

        return dealt_damage
