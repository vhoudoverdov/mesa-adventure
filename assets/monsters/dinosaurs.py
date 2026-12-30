"""Primeval Jungle dinosaurs: Jungle Raptor, Frilled Spitter, Thornback, and Tyrant Rex.

All four are `Lv 64-68` `Beast` species native to the Far Shore's Primeval Jungle (`biome="jungle"`).
"""
from __future__ import annotations

import math

from assets.magic.spells import MagicProjectile
from assets.monsters.base import Beast, Monster


class JungleRaptor(Beast):
    """Swift bipedal pack-hunting theropod. Calls nearby packmates, flanks, and leaps in with a sickle-claw pounce."""

    native_biomes: tuple[str, ...] = ("jungle",)
    overhead_fx_height: float = 2.8
    PACK_CALL_RANGE: float = 18.0
    PACK_JOIN_RANGE: float = 26.0
    FLANK_RADIUS: float = 3.4
    FLANK_FROM: float = 6.5
    POUNCE_MIN_RANGE: float = 4.5
    POUNCE_MAX_RANGE: float = 9.5
    POUNCE_DURATION: float = 0.50
    POUNCE_SPEED: float = 11.5
    POUNCE_COOLDOWN: float = 4.8
    POUNCE_HIT_RADIUS: float = 1.9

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
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self._flank_angle: float = self._rng.uniform(0.0, math.tau)
        self._prey_alive: bool = True
        self.pounce_timer: float = 0.0
        self.pounce_cooldown_timer: float = 1.5
        self._pounce_yaw: float = 0.0
        self._pounce_landed: bool = False

    @property
    def species_id(self) -> str:
        return "raptor"

    @property
    def name(self) -> str:
        return "Jungle Raptor"

    @property
    def is_pouncing(self) -> bool:
        return self.pounce_timer > 0.0

    @property
    def move_speed(self) -> float:
        return 4.9 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.6

    @property
    def sight_range(self) -> float:
        return 15.5

    @property
    def leash_range(self) -> float:
        return 38.0

    @property
    def attack_range(self) -> float:
        return 2.4

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.72

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        self._prey_alive = player_alive
        dt_c = min(dt, 0.05)
        if not self.alive or not player_alive or not self.engaged or self.is_stopped:
            self.pounce_timer = 0.0
        if self.is_pouncing:
            return self._step_pounce(dt_c, px, pz, world)
        self.pounce_cooldown_timer = max(0.0, self.pounce_cooldown_timer - dt_c)
        dist = math.hypot(px - self.x, pz - self.z)
        if (
            self.alive
            and player_alive
            and self.engaged
            and not self.is_stopped
            and self.pounce_cooldown_timer <= 0.0
            and self.POUNCE_MIN_RANGE <= dist <= self.POUNCE_MAX_RANGE
            and self._has_sight(world, px, pz)
        ):
            self.pounce_timer = self.POUNCE_DURATION
            self.pounce_cooldown_timer = self.POUNCE_COOLDOWN
            self._pounce_yaw = math.degrees(math.atan2(px - self.x, pz - self.z))
            self._pounce_landed = False
            return self._step_pounce(dt_c, px, pz, world)
        if self.engaged and player_alive and dist > self.FLANK_FROM:
            px += math.sin(self._flank_angle) * self.FLANK_RADIUS
            pz += math.cos(self._flank_angle) * self.FLANK_RADIUS
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)

    def _step_pounce(self, dt: float, px: float, pz: float, world) -> int:
        self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        self.facing_deg = self._pounce_yaw
        self.vx = self.vz = 0.0
        self.pounce_timer = max(0.0, self.pounce_timer - dt)
        yaw = math.radians(self._pounce_yaw)
        step = self.POUNCE_SPEED * self.water_speed_multiplier(world, self.x, self.z) * dt
        nx, nz = world.resolve_collisions(
            self.x + math.sin(yaw) * step, self.z + math.cos(yaw) * step, player_radius=self.collision_radius
        )
        gy = world.sample_ground(nx, nz)[0]
        if math.hypot(nx - self.x, nz - self.z) < step * 0.45 or abs(gy - self.y) > 1.1:
            self.pounce_timer = 0.0
            self.speed_ratio = 0.0
            return 0
        self.x, self.y, self.z = nx, gy, nz
        self.speed_ratio = 1.0
        if not self._pounce_landed and math.hypot(px - self.x, pz - self.z) <= self.POUNCE_HIT_RADIUS:
            self._pounce_landed = True
            self.attack_swing_timer = 0.30
            self.pounce_timer = 0.0
            return max(1, int(round(self.attack_damage * 1.4)))
        return 0

    def sense_activity(self, dt: float, px: float, pz: float, monsters: list[Monster]) -> None:
        """Answer the cry of an engaged packmate."""
        if self.engaged or not self.alive or not self._prey_alive or self.flee_timer > 0.0 or self.is_stopped:
            return
        if math.hypot(px - self.x, pz - self.z) > self.PACK_JOIN_RANGE:
            return
        self.engaged = any(
            m is not self
            and m.species_id == self.species_id
            and m.alive
            and m.engaged
            and m.is_player_ally == self.is_player_ally
            and math.hypot(m.x - self.x, m.z - self.z) <= self.PACK_CALL_RANGE
            for m in monsters
        )


class FrilledSpitter(Beast):
    """Crested bipedal dilophosaur that flares its neck frill wide before spitting venomous globs."""

    native_biomes: tuple[str, ...] = ("jungle",)
    overhead_fx_height: float = 3.0
    VENOM_SPELL_ID: str = "archmage_venom_mist"
    HOLD_MIN_RANGE: float = 4.2
    SPIT_RANGE: float = 12.8
    SPIT_WINDUP: float = 0.65
    SPIT_COOLDOWN: float = 3.2
    SPIT_SPEED: float = 13.5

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
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.spit_timer: float = 0.0
        self.spit_cooldown_timer: float = 1.0
        self._holding: bool = False
        self._venom_seq: int = 0

    @property
    def species_id(self) -> str:
        return "spitter"

    @property
    def name(self) -> str:
        return "Frilled Spitter"

    @property
    def is_flaring(self) -> bool:
        return self.spit_timer > 0.0

    @property
    def move_speed(self) -> float:
        return 0.0 if self._holding or self.is_flaring else 3.8 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.2

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 34.0

    @property
    def attack_range(self) -> float:
        return 2.5

    @property
    def attack_cooldown(self) -> float:
        return 1.65

    @property
    def collision_radius(self) -> float:
        return 0.78

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dist = math.hypot(px - self.x, pz - self.z)
        self._holding = (
            self.engaged
            and player_alive
            and self.HOLD_MIN_RANGE <= dist <= self.SPIT_RANGE - 1.0
            and self._has_clear_shot(world, px, pz)
        )
        swing_before = self.attack_swing_timer
        damage = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if self.alive and self.attack_swing_timer > swing_before:
            self._pending_projectiles.append(self._venom(px, world.sample_ground(px, pz)[0], pz, damage=1))
        return damage

    def _has_clear_shot(self, world, px: float, pz: float) -> bool:
        if not self._has_sight(world, px, pz):
            return False
        dx, dz = px - self.x, pz - self.z
        dist = math.hypot(dx, dz)
        for i in range(2, int(dist / 0.6)):
            x, z = self.x + dx * i * 0.6 / dist, self.z + dz * i * 0.6 / dist
            if world.resolve_collisions(x, z, player_radius=0.5) != (x, z):
                return False
        return True

    def try_ranged_attack(
        self, dt: float, px: float, py: float, pz: float, player_alive: bool = True
    ) -> list[MagicProjectile]:
        if not self.alive or self.is_stopped or not player_alive or not self.engaged:
            self.spit_timer = 0.0
            return []
        dt = min(dt, 0.05)
        if not self.is_flaring:
            self.spit_cooldown_timer = max(0.0, self.spit_cooldown_timer - dt)
            dist = math.hypot(px - self.x, pz - self.z)
            if self.spit_cooldown_timer <= 0.0 and self.attack_range < dist <= self.SPIT_RANGE:
                self.spit_timer = self.SPIT_WINDUP
                self.spit_cooldown_timer = self.SPIT_COOLDOWN
            return []
        self.spit_timer = max(0.0, self.spit_timer - dt)
        if self.is_flaring:
            return []
        self.attack_swing_timer = 0.30
        return [self._venom(px, py, pz, damage=max(1, self.attack_damage * 3 // 2))]

    def _venom(self, px: float, py: float, pz: float, damage: int) -> MagicProjectile:
        self._venom_seq += 1
        yaw = math.atan2(px - self.x, pz - self.z)
        ox, oy, oz = self.x + math.sin(yaw) * 1.1, self.y + 1.8, self.z + math.cos(yaw) * 1.1
        flight = max(0.08, math.hypot(px - ox, pz - oz) / self.SPIT_SPEED)
        return MagicProjectile(
            projectile_id=f"{self.id}_spit_{self._venom_seq}",
            spell_id=self.VENOM_SPELL_ID,
            owner_id=self.id,
            owner_name=self.name,
            x=ox,
            y=oy,
            z=oz,
            vx=math.sin(yaw) * self.SPIT_SPEED,
            vy=(py + 0.85 - oy) / flight,
            vz=math.cos(yaw) * self.SPIT_SPEED,
            damage=damage,
            damage_type="nature",
            radius=0.5,
            max_age=1.4,
        )


class Thornback(Beast):
    """Armored four-legged stegosaurid grazer. Passive until provoked, then unleashes sweeping tail slams."""

    native_biomes: tuple[str, ...] = ("jungle",)
    overhead_fx_height: float = 4.2
    SLAM_RANGE: float = 4.4
    SLAM_WINDUP: float = 0.75
    SLAM_COOLDOWN: float = 5.2
    SLAM_DAMAGE_MULTIPLIER: int = 2

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.slam_timer: float = 0.0
        self.slam_cooldown_timer: float = 1.5

    @property
    def species_id(self) -> str:
        return "thornback"

    @property
    def name(self) -> str:
        return "Thornback"

    @property
    def is_coiling(self) -> bool:
        return self.slam_timer > 0.0

    @property
    def move_speed(self) -> float:
        return 0.0 if self.is_coiling else 2.5 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.75

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 36.0

    @property
    def attack_range(self) -> float:
        return 3.4

    @property
    def attack_cooldown(self) -> float:
        return 2.3

    @property
    def collision_radius(self) -> float:
        return 1.65

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        if not self.alive or not player_alive or not self.engaged or self.is_stopped:
            self.slam_timer = 0.0
        if self.is_coiling:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt_c)
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt_c)
            self.slam_timer = max(0.0, self.slam_timer - dt_c)
            self.speed_ratio = 0.0
            if self.slam_timer <= 0.0:
                self.attack_swing_timer = 0.35
                if math.hypot(px - self.x, pz - self.z) <= self.SLAM_RANGE:
                    return self.attack_damage * self.SLAM_DAMAGE_MULTIPLIER
            return 0
        self.slam_cooldown_timer = max(0.0, self.slam_cooldown_timer - dt_c)
        dist = math.hypot(px - self.x, pz - self.z)
        if (
            self.alive
            and player_alive
            and self.engaged
            and not self.is_stopped
            and self.slam_cooldown_timer <= 0.0
            and dist <= self.SLAM_RANGE
        ):
            self.slam_timer = self.SLAM_WINDUP
            self.slam_cooldown_timer = self.SLAM_COOLDOWN
            return 0
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)


class TyrantRex(Beast):
    """Colossal bipedal apex predator of the Primeval Jungle. Roars to telegraph a crushing lunge-bite."""

    native_biomes: tuple[str, ...] = ("jungle",)
    overhead_fx_height: float = 5.5
    ROAR_RANGE: float = 6.2
    ROAR_WINDUP: float = 0.85
    ROAR_COOLDOWN: float = 6.2
    CRUSH_DAMAGE_MULTIPLIER: int = 2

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
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.roar_timer: float = 0.0
        self.roar_cooldown_timer: float = 2.0
        self._roar_yaw: float = 0.0

    @property
    def species_id(self) -> str:
        return "tyrant_rex"

    @property
    def name(self) -> str:
        return "Tyrant Rex"

    @property
    def is_roaring(self) -> bool:
        return self.roar_timer > 0.0

    @property
    def move_speed(self) -> float:
        return 0.0 if self.is_roaring else 3.5 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.1

    @property
    def sight_range(self) -> float:
        return 18.0

    @property
    def leash_range(self) -> float:
        return 42.0

    @property
    def attack_range(self) -> float:
        return 3.8

    @property
    def attack_cooldown(self) -> float:
        return 2.0

    @property
    def collision_radius(self) -> float:
        return 1.65

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        if not self.alive or not player_alive or not self.engaged or self.is_stopped:
            self.roar_timer = 0.0
        if self.is_roaring:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt_c)
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt_c)
            self.facing_deg = self._roar_yaw
            self.roar_timer = max(0.0, self.roar_timer - dt_c)
            self.speed_ratio = 0.0
            if self.roar_timer <= 0.0:
                self.attack_swing_timer = 0.36
                if math.hypot(px - self.x, pz - self.z) <= self.ROAR_RANGE:
                    return self.attack_damage * self.CRUSH_DAMAGE_MULTIPLIER
            return 0
        self.roar_cooldown_timer = max(0.0, self.roar_cooldown_timer - dt_c)
        dist = math.hypot(px - self.x, pz - self.z)
        if (
            self.alive
            and player_alive
            and self.engaged
            and not self.is_stopped
            and self.roar_cooldown_timer <= 0.0
            and dist <= self.ROAR_RANGE - 0.5
        ):
            self.roar_timer = self.ROAR_WINDUP
            self.roar_cooldown_timer = self.ROAR_COOLDOWN
            self._roar_yaw = math.degrees(math.atan2(px - self.x, pz - self.z))
            return 0
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
