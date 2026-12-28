"""Candelabra Wraith — floating tarnished-brass candelabra whose 5 candles snuff out as it casts."""
from __future__ import annotations

import math

from assets.magic import AdeptMagicBolt, ArchmageFlameField, GroundHazard, MagicAttack, MagicProjectile, SpellSlot
from assets.monsters.base import Undead


class CandelabraWraith(Undead):
    """Disembodied, hovering tarnished-brass candelabra topped with 5 crooked melted tapers
    burning with spectral pale-teal/violet flames. Each Adept's Magic Bolt cast visibly
    snuffs one of its 5 candles; once all 5 are extinguished it drifts in for melee strikes."""

    native_biomes: tuple[str, ...] = ("dark_forest",)
    floats: bool = True
    can_cast_magic: bool = True
    preferred_range: float = 9.5
    flee_range: float = 5.0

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
        # 5 spectral candles = 5 casts of Adept's Magic Bolt
        self.spell_slots: list[SpellSlot] = [
            SpellSlot(spell or AdeptMagicBolt(), max_uses=5),
        ]
        self.hazard_spell = ArchmageFlameField()
        self.hazard_slot: SpellSlot = SpellSlot(self.hazard_spell, max_uses=1)
        self._hazard_seq: int = 0
        self.cast_flash_timer: float = 0.0
        self._strafe_sign: float = 1.0 if (seed % 2 == 0) else -1.0

    @property
    def species_id(self) -> str:
        return "candelabra_wraith"

    @property
    def name(self) -> str:
        return "Candelabra Wraith"

    @property
    def max_hp(self) -> int:
        return 13

    @property
    def lit_candle_count(self) -> int:
        """Number of remaining lit spectral candles (5 down to 0 as spells are cast)."""
        if not self.alive:
            return 0
        return self.spell_slots[0].uses_remaining if self.spell_slots else 0

    @property
    def move_speed(self) -> float:
        base = 2.15
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.90

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 3 + self.enrage_damage_bonus

    @property
    def attack_cooldown(self) -> float:
        return 1.40

    @property
    def collision_radius(self) -> float:
        return 0.62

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
            origin=(self.x, self.y + 1.55, self.z),
            target=(player_x, player_y + 1.0, player_z),
            rng=self._rng,
        )
        if projs:
            self.cast_flash_timer = 0.50
            self.attack_swing_timer = 0.42
        return projs

    def try_cast_ground_hazard(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[GroundHazard]:
        """Once per fight, set the ground under the target ablaze."""
        self.hazard_slot.tick(min(dt, 0.05))
        if not self.alive or not player_alive or not self.engaged or self.is_silenced or not self.hazard_slot.can_cast:
            return []
        if math.hypot(px - self.x, pz - self.z) > self.hazard_spell.cast_range:
            return []
        self.hazard_slot.uses_remaining -= 1
        self.hazard_slot.cooldown_timer = float(self.hazard_spell.cooldown)
        self.cast_flash_timer = 0.50
        self._hazard_seq += 1
        return [
            self.hazard_spell.spawn_hazard(
                owner_id=self.id, owner_name=self.name, target=(px, py, pz), seq=self._hazard_seq, rng=self._rng
            )
        ]

    def update_ai(
        self,
        dt: float,
        player_x: float,
        player_z: float,
        world,
        player_alive: bool = True,
    ) -> bool:
        """Hover-strafe and cast while candles remain, then close in and bash with the frame. Returns melee damage dealt."""
        if self.cast_flash_timer > 0.0:
            self.cast_flash_timer = max(0.0, self.cast_flash_timer - dt)

        # Once all 5 candles have snuffed out, close in to bash with the tarnished brass frame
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
        elif dist > self.preferred_range:
            ux, uz = dx / dist, dz / dist
            nx, nz = world.resolve_collisions(
                self.x + ux * spd * 0.85 * dt,
                self.z + uz * spd * 0.85 * dt,
                player_radius=self.collision_radius,
            )
            ny, _ = world.sample_ground(nx, nz)
            self.x, self.y, self.z = nx, ny, nz
            self.walk_phase += dt * 4.0
        else:
            # Slow eerie circular hover strafe while firing spectral bolts
            side = self._strafe_sign
            sx = (-dz / max(dist, 0.1)) * side
            sz = (dx / max(dist, 0.1)) * side
            nx, nz = world.resolve_collisions(
                self.x + sx * spd * 0.45 * dt,
                self.z + sz * spd * 0.45 * dt,
                player_radius=self.collision_radius,
            )
            ny, _ = world.sample_ground(nx, nz)
            self.x, self.y, self.z = nx, ny, nz
            self.walk_phase += dt * 3.0
        return False
