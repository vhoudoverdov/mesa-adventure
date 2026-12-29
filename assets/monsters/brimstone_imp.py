"""Brimstone Imp monster definition (tiny, always-aggressive crimson Fiend casting Apprentice's Ember Bolt x10)."""
from __future__ import annotations

import math

from assets.magic import ApprenticeEmberBolt, MagicAttack, SpellSlot
from assets.monsters.base import Fiend, _wrap_deg
from core.steering import nav_of


class BrimstoneImp(Fiend):
    """Tiny scampering crimson-red devil with curled dark horns, bat wings, and a forked tail.
    Always aggressive, solitary with respect to other imps, and hurls up to 10 Apprentice's Ember Bolts.
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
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
        # Brimstone Imps are always aggressive little devils regardless of caller argument
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.spell_slot: SpellSlot = SpellSlot(spell or ApprenticeEmberBolt(), max_uses=10)

    @property
    def species_id(self) -> str:
        return "brimstone_imp"

    @property
    def name(self) -> str:
        return "Brimstone Imp"

    @property
    def max_hp(self) -> int:
        return 6

    @property
    def move_speed(self) -> float:
        return 3.25 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.65

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 6.8

    @property
    def retreat_range(self) -> float:
        return 3.4

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    @property
    def collision_radius(self) -> float:
        return 0.28

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Scamper briskly around chambers; when engaged, kite at mid-range and fire Apprentice's Ember Bolts."""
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

            if not self.spell_slot.is_depleted:
                if dist_p > self.preferred_range:
                    wish_x, wish_z = dir_x, dir_z
                    target_speed = self.move_speed
                elif dist_p < self.retreat_range:
                    wish_x, wish_z = -dir_x, -dir_z
                    target_speed = self.move_speed * 0.85
                if dist_p <= self.attack_range and self.spell_slot.can_cast:
                    origin = (self.x + dir_x * 0.35, self.y + 0.72, self.z + dir_z * 0.35)
                    target = (px, world.sample_ground(px, pz)[0] + 0.95, pz)
                    spawned = self.spell_slot.try_cast(
                        owner_id=self.id,
                        owner_name=self.name,
                        origin=origin,
                        target=target,
                        rng=self._rng,
                    )
                    if spawned:
                        self._pending_projectiles.extend(spawned)
                        self.attack_swing_timer = 0.32
                        self.attack_cooldown_timer = self.spell_slot.cooldown_timer
            else:
                # Out of bolts: scamper in to nip at close quarters
                if dist_p > 1.45:
                    wish_x, wish_z = dir_x, dir_z
                    target_speed = self.move_speed
                elif self.attack_cooldown_timer <= 0.0:
                    self.attack_cooldown_timer = 1.15
                    self.attack_swing_timer = 0.28
                    return 1
        else:
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.65:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    self._wander_x, self._wander_z = self.pick_wander_spot(world, 1.4, 4.4)
                    self._wander_wait = self._rng.uniform(0.8, 2.2)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                target_yaw = math.degrees(math.atan2(wish_x, wish_z))
                self.facing_deg += _wrap_deg(target_yaw - self.facing_deg) * min(1.0, 8.5 * dt)

        target_speed *= self.water_speed_multiplier(world, self.x, self.z)
        accel = 11.0 if target_speed > 0.0 else 9.0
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
            self.walk_phase += dt * (6.2 + h_spd * 2.1)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)
        return 0
