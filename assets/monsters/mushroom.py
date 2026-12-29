"""Mushroom monster definition (passive Mushroom Hollow creature casting yellow ranged magic bolts)."""
from __future__ import annotations

import math

from assets.magic import MagicAttack, SpellSlot, SporeBolt
from assets.monsters.base import Beast, _wrap_deg
from core.steering import nav_of


class Mushroom(Beast):
    """Short, slowly roaming Mushroom Hollow toadstool surrounded by drifting golden sparkles. Peaceful until provoked, when it fires glowing yellow spore bolts."""

    can_cast_magic: bool = True
    native_biomes: tuple[str, ...] = ("hollow",)

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        spell: MagicAttack | None = None,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )
        self.spell_slot: SpellSlot = SpellSlot(spell or SporeBolt())
        from assets.magic import SPELL_CATALOG as _SC
        self.status_slots = [SpellSlot(_SC["apprentice_envenom"], max_uses=4, recharge_seconds=None)]

    @property
    def species_id(self) -> str:
        return "mushroom"

    @property
    def name(self) -> str:
        return "Mushroom"

    @property
    def max_hp(self) -> int:
        return 7

    @property
    def move_speed(self) -> float:
        return 1.65 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.72

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 7.5

    @property
    def retreat_range(self) -> float:
        return 3.8

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    @property
    def collision_radius(self) -> float:
        return 0.36

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Slowly roam when passive; when provoked, cast yellow ranged `SporeBolt` projectiles."""
        dt = min(dt, 0.05)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        self.spell_slot.tick(dt)
        self.attack_cooldown_timer = self.spell_slot.cooldown_timer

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

        if player_alive and self.temperament == "aggressive" and dist_p <= self.sight_range:
            self.engaged = True
        elif not player_alive or dist_p > self.leash_range or dist_home > self.leash_range * 1.4:
            self.engaged = False

        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0

        if self.engaged and player_alive:
            if dist_p > 1e-4:
                self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
            inv_d = 1.0 / max(1e-4, dist_p)
            dir_x = dx_p * inv_d
            dir_z = dz_p * inv_d

            if dist_p > self.preferred_range and not self.spell_slot.is_depleted:
                wish_x, wish_z = dir_x, dir_z
                target_speed = self.move_speed
            elif dist_p < self.retreat_range or (self.spell_slot.is_depleted and dist_p < self.preferred_range):
                wish_x, wish_z = -dir_x, -dir_z
                target_speed = self.move_speed * 0.72

            if dist_p <= self.attack_range and self.spell_slot.can_cast:
                origin = (self.x + dir_x * 0.45, self.y + 0.78, self.z + dir_z * 0.45)
                target = (px, world.sample_ground(px, pz)[0] + 0.95, pz)
                spawned = self.spell_slot.try_cast(
                    owner_id=self.id,
                    owner_name=self.name,
                    origin=origin,
                    target=target,
                    rng=self._rng,
                )
                if spawned:
                    self.attack_swing_timer = 0.38
                    self.attack_cooldown_timer = self.spell_slot.cooldown_timer
                    self._pending_projectiles.extend(spawned)
        else:
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.65:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    ang = self._rng.uniform(0.0, 2.0 * math.pi)
                    rad = self._rng.uniform(1.0, 3.8)
                    self._wander_x = self.home_x + math.cos(ang) * rad
                    self._wander_z = self.home_z + math.sin(ang) * rad
                    self._wander_wait = self._rng.uniform(2.2, 5.0)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                diff = _wrap_deg(tgt_deg - self.facing_deg)
                self.facing_deg = _wrap_deg(self.facing_deg + diff * (1.0 - math.exp(-6.0 * dt)))

        target_speed *= self.water_speed_multiplier(world, self.x, self.z)
        blend = 1.0 - math.exp(-7.0 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        nx, nz = self.steer(world, nx, nz, dt)
        gy, in_water = world.sample_ground(nx, nz)
        gy = self.water_surface_y(world, nx, nz, gy, in_water)
        if self.is_water_blocked(world, gy, in_water) or abs(gy - self.y) > 0.95:
            nx, nz = self.x, self.z
            self.vx *= -0.25
            self.vz *= -0.25
            gy = self.water_surface_y(world, nx, nz, *world.sample_ground(nx, nz))
            if not self.engaged:
                self._wander_x, self._wander_z = self.home_x, self.home_z

        self.x, self.y, self.z = nx, gy, nz
        h_spd = math.hypot(self.vx, self.vz) * nav_of(self).pace
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.12:
            self.walk_phase += dt * (4.0 + h_spd * 1.8)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)

        return 0
