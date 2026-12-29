"""Ogre Mage monster definition (bald, red-caped Humanoid caster in Petrified Badlands that enrages allied Ogres)."""
from __future__ import annotations

import math

from assets.magic import AdeptEnrage, AdeptMagicBolt, MagicAttack, SpellSlot
from assets.monsters.base import Humanoid, Monster, _wrap_deg
from assets.monsters.ogre import Ogre


class OgreMage(Humanoid):
    """Towering, bald beige-skinned Ogre shaman draped in a crimson cape. Casts a Strength Buff
    that enrages nearby Ogres (boosting their damage and speed) and hurls arcane bolts at intruders.
    """

    native_biomes: tuple[str, ...] = ("badlands",)
    can_cast_magic: bool = True
    has_melee_fallback_weapon: bool = True
    melee_fallback_range: float = 2.25
    melee_fallback_damage: int = 4
    melee_fallback_cooldown: float = 1.45
    BUFF_RANGE: float = 16.0
    BUFF_COOLDOWN: float = 7.5
    BUFF_DURATION: float = 9.0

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
        self.spell_slot: SpellSlot = SpellSlot(spell or AdeptMagicBolt())
        self.buff_spell: MagicAttack = AdeptEnrage()
        self.buff_cooldown_timer: float = 0.0
        self.buff_cast_anim_timer: float = 0.0
        self._wander_timer: float = 0.0
        self._wander_goal: tuple[float, float] | None = None

    @property
    def species_id(self) -> str:
        return "ogre_mage"

    @property
    def name(self) -> str:
        return "Ogre Mage"

    @property
    def max_hp(self) -> int:
        return 22

    @property
    def move_speed(self) -> float:
        return 2.35 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.95

    @property
    def sight_range(self) -> float:
        return 15.5

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 9.0

    @property
    def retreat_range(self) -> float:
        return 4.8

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    @property
    def collision_radius(self) -> float:
        return 0.60

    def try_cast_ally_buff(self, dt: float, monsters: list[Monster]) -> list[Ogre]:
        """Cast Strength Buff on nearby non-mage Ogres when combat is active, making them Enraged."""
        dt = min(dt, 0.05)
        if self.buff_cooldown_timer > 0.0:
            self.buff_cooldown_timer = max(0.0, self.buff_cooldown_timer - dt)
        if self.buff_cast_anim_timer > 0.0:
            self.buff_cast_anim_timer = max(0.0, self.buff_cast_anim_timer - dt)
        if not self.alive or self.is_silenced or self.buff_cooldown_timer > 0.0:
            return []

        nearby_ogres = [
            m
            for m in monsters
            if isinstance(m, Ogre)
            and m.alive
            and not m.removed
            and self.is_friendly_monster(m)
            and math.hypot(m.x - self.x, m.z - self.z) <= self.BUFF_RANGE
        ]
        if not nearby_ogres:
            return []

        # Cast when the Ogre Mage or any nearby allied Ogre is engaged in combat
        if not self.engaged and not any(o.engaged for o in nearby_ogres):
            return []

        buffed: list[Ogre] = []
        for ogre in nearby_ogres:
            ogre.apply_enrage(self.BUFF_DURATION)
            buffed.append(ogre)

        self.buff_cooldown_timer = self.BUFF_COOLDOWN
        self.buff_cast_anim_timer = 0.60
        self.attack_swing_timer = 0.42
        return buffed

    def reroute_wander(self, world, near: float = 1.2) -> None:
        if self._wander_goal is not None:
            self._wander_x, self._wander_z = self._wander_goal
        super().reroute_wander(world, near)
        self._wander_goal = (self._wander_x, self._wander_z)

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Ranged caster AI: keeps casting distance and hurls arcane bolts while supporting Ogres."""
        dt = min(dt, 0.05)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        self.spell_slot.tick(dt)
        if self.alive and self.should_engage_melee_fallback():
            return super().update_ai(dt, px, pz, world, player_alive=player_alive)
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
        if not player_alive or dist_home > self.leash_range or dist_p > self.leash_range * 1.15:
            self.engaged = False

        desired_vx = 0.0
        desired_vz = 0.0

        if self.engaged and player_alive:
            if dist_p > 1e-4:
                nx_p = dx_p / dist_p
                nz_p = dz_p / dist_p
                target_deg = math.degrees(math.atan2(dx_p, dz_p))
                self.facing_deg = (self.facing_deg + _wrap_deg(target_deg - self.facing_deg) * min(1.0, dt * 8.0)) % 360.0
                if dist_p > self.preferred_range:
                    desired_vx = nx_p * self.move_speed
                    desired_vz = nz_p * self.move_speed
                elif dist_p < self.retreat_range:
                    desired_vx = -nx_p * (self.move_speed * 0.72)
                    desired_vz = -nz_p * (self.move_speed * 0.72)

            if dist_p <= self.attack_range and self.spell_slot.can_cast:
                dir_x = dx_p / max(1e-4, dist_p)
                dir_z = dz_p / max(1e-4, dist_p)
                origin = (self.x + dir_x * 0.95, self.y + 2.55, self.z + dir_z * 0.95)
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
                    self.attack_swing_timer = 0.36
                    self.attack_cooldown_timer = self.spell_slot.cooldown_timer
        else:
            self._wander_timer -= dt
            if self._wander_timer <= 0.0:
                if self._rng.random() < 0.45:
                    self._wander_goal = None
                    self._wander_timer = self._rng.uniform(1.6, 3.2)
                else:
                    self._wander_goal = self.pick_wander_spot(world, 1.5, 4.2)
                    self._wander_timer = self._rng.uniform(2.5, 4.8)
            if self._wander_goal is not None:
                gx, gz = self._wander_goal
                dx_g = gx - self.x
                dz_g = gz - self.z
                dg = math.hypot(dx_g, dz_g)
                if dg > 0.35:
                    desired_vx = (dx_g / dg) * self.wander_speed
                    desired_vz = (dz_g / dg) * self.wander_speed
                    target_deg = math.degrees(math.atan2(dx_g, dz_g))
                    self.facing_deg = (self.facing_deg + _wrap_deg(target_deg - self.facing_deg) * min(1.0, dt * 5.0)) % 360.0
                else:
                    self._wander_goal = None

        wade = self.water_speed_multiplier(world, self.x, self.z)
        desired_vx *= wade
        desired_vz *= wade
        blend = min(1.0, dt * 7.0)
        self.vx += (desired_vx - self.vx) * blend
        self.vz += (desired_vz - self.vz) * blend

        cand_x = self.x + self.vx * dt
        cand_z = self.z + self.vz * dt
        cand_x, cand_z = self.steer(world, cand_x, cand_z, dt)
        gy, in_water = world.sample_ground(cand_x, cand_z)
        gy = self.water_surface_y(world, cand_x, cand_z, gy, in_water)
        if self.is_water_blocked(world, gy, in_water):
            self._wander_goal = None
            self.vx *= -0.25
            self.vz *= -0.25
        else:
            self.x = cand_x
            self.z = cand_z
            self.y = gy

        return 0
