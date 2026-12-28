"""Dread Skull — oversized floating Ossuary skull that conjures Archmage's Entropic Decay."""
from __future__ import annotations

import math

from assets.magic import SPELL_CATALOG, MagicProjectile, SpellSlot
from assets.monsters.base import Undead


class DreadSkull(Undead):
    """Massive disembodied floating skull (skeleton-sized) haunting The Ossuary.
    Casts Archmage's Entropic Decay up to 2 times — a slow, pulsing nebulous orb of
    shadow magic that relentlessly pursues the player for 20s and halves current HP on hit."""

    native_biomes: tuple[str, ...] = ("badlands",)
    floats: bool = True
    preferred_range: float = 10.0
    flee_range: float = 5.5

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
        self.spell_slots: list[SpellSlot] = [
            SpellSlot(SPELL_CATALOG["archmage_entropic_decay"], max_uses=2),
        ]
        self.cast_flash_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "dread_skull"

    @property
    def name(self) -> str:
        return "Dread Skull"

    @property
    def max_hp(self) -> int:
        return 16

    @property
    def move_speed(self) -> float:
        base = 2.0
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.85

    @property
    def sight_range(self) -> float:
        return 15.0

    @property
    def attack_range(self) -> float:
        return 1.9

    @property
    def attack_damage(self) -> int:
        return 3 + self.enrage_damage_bonus

    @property
    def attack_cooldown(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.65

    def try_cast_spell(
        self,
        dt: float,
        player_x: float,
        player_y: float,
        player_z: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        if not self.alive or not player_alive or not self.engaged or not self.spell_slots:
            return []
        slot = self.spell_slots[0]
        if not slot.can_cast:
            return []
        dist = math.hypot(player_x - self.x, player_z - self.z)
        if dist > slot.attack.cast_range:
            return []
        self.facing_deg = math.degrees(math.atan2(player_x - self.x, player_z - self.z))
        projs = slot.try_cast(
            owner_id=self.id,
            owner_name=self.name,
            origin=(self.x, self.y + 1.25, self.z),
            target=(player_x, player_y + 1.0, player_z),
            rng=self._rng,
        )
        if projs:
            self.cast_flash_timer = 0.55
            self.attack_swing_timer = 0.45
        return projs

    def update_ai(
        self,
        dt: float,
        player_x: float,
        player_z: float,
        world,
        player_alive: bool = True,
    ) -> bool:
        if self.cast_flash_timer > 0.0:
            self.cast_flash_timer = max(0.0, self.cast_flash_timer - dt)

        # Once both Entropic Decay casts are spent, drift in to chomp at close range
        if self.is_magic_exhausted():
            return super().update_ai(dt, player_x, player_z, world, player_alive=player_alive)

        for slot in self.spell_slots:
            slot.tick(dt)
        if not self.alive:
            return super().update_ai(dt, player_x, player_z, world, player_alive=player_alive)

        self.tick_restorative_effects(dt)
        dx = player_x - self.x
        dz = player_z - self.z
        dist = math.hypot(dx, dz)
        if player_alive and not self.engaged and self.temperament == "aggressive" and dist <= self.sight_range:
            self.engaged = True
        elif not player_alive or dist > self.leash_range or math.hypot(self.x - self.home_x, self.z - self.home_z) > self.leash_range * 1.4:
            self.engaged = False
        if not self.engaged:
            # Idle: the shared drift around home (`player_alive=False` keeps it from picking the fight itself)
            return super().update_ai(dt, player_x, player_z, world, player_alive=False)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        if self.attack_cooldown_timer > 0.0:
            self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
        self.vx = self.vz = self.speed_ratio = 0.0  # leftovers from drifting
        self.facing_deg = math.degrees(math.atan2(dx, dz))
        spd = self.move_speed
        if dist < self.flee_range and dist > 0.1:
            halt, rx, rz, _ux, _uz = self.step_flee_with_corner_guard(dt, -dx / dist, -dz / dist, spd * 0.90, world)
            if not halt:
                ny, _ = world.sample_ground(rx, rz)
                self.x, self.y, self.z = rx, ny, rz
                self.walk_phase += dt * 4.0
        elif dist > self.preferred_range + 2.5:
            ux, uz = dx / dist, dz / dist
            nx, nz = world.resolve_collisions(
                self.x + ux * spd * dt,
                self.z + uz * spd * dt,
                player_radius=self.collision_radius,
            )
            ny, _ = world.sample_ground(nx, nz)
            self.x, self.y, self.z = nx, ny, nz
            self.walk_phase += dt * 4.0
        return False
