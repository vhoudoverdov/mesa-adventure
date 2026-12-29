"""Seer monster definition (uncommon floating bulbous veiny eldritch eyeball Fiend casting Adept's Bolt x15)."""
from __future__ import annotations

import math

from assets.magic import AdeptBolt, MagicAttack, SpellSlot
from assets.monsters.base import Fiend, _wrap_deg
from core.steering import nav_of


class Seer(Fiend):
    """Uncommon floating, bulbous, veiny eldritch eyeball that haunts the Forsaken Chapel.
    Calls down up to 15 casts of Adept's Bolt—single yellow strikes from above that briefly illuminate targets.
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
    floats: bool = True
    can_cast_magic: bool = True

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
        spell: MagicAttack | None = None,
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
        self.spell_slot: SpellSlot = SpellSlot(spell or AdeptBolt(), max_uses=15, recharge_seconds=None)
        from assets.magic import SPELL_CATALOG as _SC
        self.status_slots = [SpellSlot(_SC["adept_lullaby"], max_uses=3, recharge_seconds=None)]

    @property
    def species_id(self) -> str:
        return "seer"

    @property
    def name(self) -> str:
        return "Seer"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        return 1.95 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.90

    @property
    def sight_range(self) -> float:
        return 14.5

    @property
    def leash_range(self) -> float:
        return 25.0

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 8.8

    @property
    def retreat_range(self) -> float:
        return 4.2

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    @property
    def collision_radius(self) -> float:
        return 0.50

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Hover eerily at mid-long range and call down Adept's Bolt onto the player (never self)."""
        dt = min(dt, 0.05)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        self.spell_slot.tick(dt)
        self.attack_cooldown_timer = self.spell_slot.cooldown_timer

        if not self.alive:
            self.death_timer += dt
            if self.death_timer < 0.35:
                nx = self.x + self.vx * dt
                nz = self.z + self.vz * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                self.x, self.z = nx, nz
                self.y = world.sample_ground(self.x, self.z)[0]
                damp = math.exp(-7.0 * dt)
                self.vx *= damp
                self.vz *= damp
            if self.death_timer >= 1.35:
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
                target_speed = self.move_speed * 0.78

            if dist_p <= self.attack_range and self.spell_slot.can_cast:
                origin = (self.x, self.y + 1.55, self.z)
                target = (px, world.sample_ground(px, pz)[0], pz)
                spawned = self.spell_slot.try_cast(
                    owner_id=self.id,
                    owner_name=self.name,
                    origin=origin,
                    target=target,
                    rng=self._rng,
                )
                if spawned:
                    self._pending_projectiles.extend(spawned)
                    self.attack_swing_timer = 0.45
                    self.attack_cooldown_timer = self.spell_slot.cooldown_timer
        else:
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.70:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    ang = self._rng.uniform(0.0, 2.0 * math.pi)
                    rad = self._rng.uniform(1.2, 3.8)
                    self._wander_x = self.home_x + math.cos(ang) * rad
                    self._wander_z = self.home_z + math.sin(ang) * rad
                    self._wander_wait = self._rng.uniform(1.6, 4.0)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                self.facing_deg = _wrap_deg(self.facing_deg + _wrap_deg(tgt_deg - self.facing_deg) * min(1.0, 6.0 * dt))

        if self.engaged and self.is_hasted:
            target_speed *= self.haste_speed_multiplier
        target_speed *= self.water_speed_multiplier(world, self.x, self.z)  # wading and Adept's Slow

        blend = 1.0 - math.exp(-6.0 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        nx, nz = self.steer(world, nx, nz, dt)
        gy, _in_water = world.sample_ground(nx, nz)
        self.x, self.z = nx, nz
        self.y = gy

        h_spd = math.hypot(self.vx, self.vz) * nav_of(self).pace
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.12:
            self.walk_phase += dt * (3.2 + h_spd * 1.2)
        else:
            self.walk_phase *= math.exp(-5.0 * dt)
        return 0
