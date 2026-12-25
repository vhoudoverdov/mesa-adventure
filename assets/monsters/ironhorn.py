"""Ironhorn: a huge horned grazer of the Ember Savannah.

It minds its own business until struck. Then it paws the ground and charges in a straight line: the direction is
fixed when the pawing starts, so stepping aside is the answer to it.
"""
from __future__ import annotations

import math

from assets.monsters.base import Beast


class Ironhorn(Beast):
    """Charging giant grazer. Stats come from the level budget for its taxonomy entry (`core.leveling`)."""

    native_biomes: tuple[str, ...] = ("savannah",)
    overhead_fx_height: float = 4.2
    CHARGE_MIN_RANGE: float = 5.0
    CHARGE_MAX_RANGE: float = 18.0
    CHARGE_WINDUP: float = 0.9
    CHARGE_DURATION: float = 1.4
    CHARGE_SPEED: float = 14.0
    CHARGE_COOLDOWN: float = 6.0
    CHARGE_HIT_RADIUS: float = 2.2
    CHARGE_DAMAGE_MULTIPLIER: int = 2

    def __init__(self, monster_id: str, x: float, z: float, y: float = 0.0, temperament: str = "passive",
                 facing_deg: float = 0.0, seed: int = 0) -> None:
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.charge_timer: float = 0.0  # counts down through pawing then running
        self.charge_cooldown_timer: float = 1.0
        self._charge_yaw: float = 0.0
        self._charge_landed: bool = False

    @property
    def species_id(self) -> str:
        return "ironhorn"

    @property
    def name(self) -> str:
        return "Ironhorn"

    @property
    def is_charging(self) -> bool:
        return self.charge_timer > 0.0

    @property
    def is_pawing(self) -> bool:
        return self.charge_timer > self.CHARGE_DURATION

    @property
    def move_speed(self) -> float:
        return 2.8 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.8

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 40.0

    @property
    def attack_range(self) -> float:
        return 3.2

    @property
    def attack_cooldown(self) -> float:
        return 2.2

    @property
    def collision_radius(self) -> float:
        return 1.6

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt = min(dt, 0.05)
        if not self.alive or not player_alive or not self.engaged or self.is_stopped:
            self.charge_timer = 0.0
        if not self.is_charging:
            self.charge_cooldown_timer = max(0.0, self.charge_cooldown_timer - dt)
            dist = math.hypot(px - self.x, pz - self.z)
            if not (
                self.alive and player_alive and self.engaged and not self.is_stopped
                and self.charge_cooldown_timer <= 0.0
                and self.CHARGE_MIN_RANGE <= dist <= self.CHARGE_MAX_RANGE
                and self._has_sight(world, px, pz)
            ):
                return super().update_ai(dt, px, pz, world, player_alive=player_alive)
            self.charge_timer = self.CHARGE_WINDUP + self.CHARGE_DURATION
            self.charge_cooldown_timer = self.CHARGE_COOLDOWN
            self._charge_yaw = math.degrees(math.atan2(px - self.x, pz - self.z))
            self._charge_landed = False
        return self._step_charge(dt, px, pz, world)

    def _step_charge(self, dt: float, px: float, pz: float, world) -> int:
        """One frame of pawing or running; returns the gore damage on the frame the target is run down."""
        self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        self.facing_deg = self._charge_yaw
        self.vx = self.vz = 0.0
        self.charge_timer = max(0.0, self.charge_timer - dt)
        if self.is_pawing:
            self.speed_ratio = 0.0
            return 0
        yaw = math.radians(self._charge_yaw)
        step = self.CHARGE_SPEED * self.water_speed_multiplier(world, self.x, self.z) * dt
        nx, nz = world.resolve_collisions(
            self.x + math.sin(yaw) * step, self.z + math.cos(yaw) * step, player_radius=self.collision_radius
        )
        gy = world.sample_ground(nx, nz)[0]
        if math.hypot(nx - self.x, nz - self.z) < step * 0.5 or abs(gy - self.y) > 0.95:
            self.charge_timer = 0.0  # ran into something solid
            self.speed_ratio = 0.0
            return 0
        self.x, self.y, self.z = nx, gy, nz
        self.speed_ratio = 1.0
        self.walk_phase = (self.walk_phase + dt * 18.0) % math.tau
        if self._charge_landed or math.hypot(px - self.x, pz - self.z) > self.CHARGE_HIT_RADIUS:
            return 0
        self._charge_landed = True
        self.attack_swing_timer = 0.30
        self.attack_cooldown_timer = self.attack_cooldown
        return self.attack_damage * self.CHARGE_DAMAGE_MULTIPLIER
