"""Ember Cobra: a giant hooded snake of the Ember Savannah.

It holds its ground at middle range and rears back before each spit, which is the moment to step aside. The venom
poisons; so does its bite, up close.
"""
from __future__ import annotations

import math

from assets.magic.spells import MagicProjectile
from assets.monsters.base import Beast


class EmberCobra(Beast):
    """Venom-spitting giant cobra. Stats come from the level budget for its taxonomy entry (`core.leveling`)."""

    native_biomes: tuple[str, ...] = ("savannah",)
    overhead_fx_height: float = 4.0
    VENOM_SPELL_ID: str = "archmage_venom_mist"  # the poison that rides on spit and bite
    HOLD_MIN_RANGE: float = 4.0
    SPIT_RANGE: float = 12.0
    SPIT_WINDUP: float = 0.6
    SPIT_COOLDOWN: float = 3.4
    SPIT_SPEED: float = 13.0

    def __init__(self, monster_id: str, x: float, z: float, y: float = 0.0, temperament: str = "aggressive",
                 facing_deg: float = 0.0, seed: int = 0) -> None:
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.spit_timer: float = 0.0  # counts down while reared back
        self.spit_cooldown_timer: float = 1.2
        self._holding: bool = False
        self._venom_seq: int = 0

    @property
    def species_id(self) -> str:
        return "ember_cobra"

    @property
    def name(self) -> str:
        return "Ember Cobra"

    @property
    def is_rearing(self) -> bool:
        return self.spit_timer > 0.0

    @property
    def move_speed(self) -> float:
        return 0.0 if self._holding or self.is_rearing else 3.4 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.9

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 32.0

    @property
    def attack_range(self) -> float:
        return 3.0

    @property
    def attack_cooldown(self) -> float:
        return 1.8

    @property
    def collision_radius(self) -> float:
        return 1.1

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dist = math.hypot(px - self.x, pz - self.z)
        self._holding = (
            self.engaged and player_alive and self.HOLD_MIN_RANGE <= dist <= self.SPIT_RANGE - 1.0
            and self._has_clear_shot(world, px, pz)
        )
        swing_before = self.attack_swing_timer
        damage = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if self.alive and self.attack_swing_timer > swing_before:  # a bite just started
            self._pending_projectiles.append(self._venom(px, world.sample_ground(px, pz)[0], pz, damage=1))
        return damage

    def _has_clear_shot(self, world, px: float, pz: float) -> bool:
        """True when a gob of venom would reach (px, pz): sight alone is thinner than the gob and clips rocks."""
        if not self._has_sight(world, px, pz):
            return False
        dx, dz = px - self.x, pz - self.z
        dist = math.hypot(dx, dz)
        for i in range(2, int(dist / 0.6)):
            x, z = self.x + dx * i * 0.6 / dist, self.z + dz * i * 0.6 / dist
            if world.resolve_collisions(x, z, player_radius=0.5) != (x, z):
                return False
        return True

    def try_ranged_attack(self, dt: float, px: float, py: float, pz: float, player_alive: bool = True) -> list[MagicProjectile]:
        """Rear back when the target is in spitting range, then launch one gob of venom."""
        if not self.alive or self.is_stopped or not player_alive or not self.engaged:
            self.spit_timer = 0.0
            return []
        dt = min(dt, 0.05)
        if not self.is_rearing:
            self.spit_cooldown_timer = max(0.0, self.spit_cooldown_timer - dt)
            dist = math.hypot(px - self.x, pz - self.z)
            if self.spit_cooldown_timer <= 0.0 and self.attack_range < dist <= self.SPIT_RANGE:
                self.spit_timer = self.SPIT_WINDUP
                self.spit_cooldown_timer = self.SPIT_COOLDOWN
            return []
        self.spit_timer = max(0.0, self.spit_timer - dt)
        if self.is_rearing:
            return []
        self.attack_swing_timer = 0.30
        return [self._venom(px, py, pz, damage=max(1, self.attack_damage * 3 // 2))]

    def _venom(self, px: float, py: float, pz: float, damage: int) -> MagicProjectile:
        self._venom_seq += 1
        yaw = math.atan2(px - self.x, pz - self.z)
        ox, oy, oz = self.x + math.sin(yaw) * 1.2, self.y + 2.6, self.z + math.cos(yaw) * 1.2
        flight = max(0.08, math.hypot(px - ox, pz - oz) / self.SPIT_SPEED)
        return MagicProjectile(
            projectile_id=f"{self.id}_venom_{self._venom_seq}",
            spell_id=self.VENOM_SPELL_ID,
            owner_id=self.id,
            owner_name=self.name,
            x=ox,
            y=oy,
            z=oz,
            vx=math.sin(yaw) * self.SPIT_SPEED,
            vy=(py + 0.8 - oy) / flight,
            vz=math.cos(yaw) * self.SPIT_SPEED,
            damage=damage,
            damage_type="nature",
            radius=0.5,
            max_age=1.4,
        )
