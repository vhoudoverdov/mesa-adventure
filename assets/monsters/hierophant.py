"""Hierophant monster definition (upright black-and-gold Humanoid support caster carrying a yellow tome)."""
from __future__ import annotations

import math

from assets.magic import AdeptFervor, MagicAttack, SpellSlot
from assets.monsters.base import Humanoid, Monster
from core.steering import nav_of


class Hierophant(Humanoid):
    """Upright, shadow-faced Humanoid cult leader in black and gold robes carrying a yellow book.
    Has no offensive spells or weapons; inspires other nearby monsters (never itself) with
    Adept's Fervor (10 casts, 60s courage boost).
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
    can_cast_magic: bool = True
    flee_when_alone: bool = True
    kneels_for_mercy: bool = True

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
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )
        self.fervor_spell: MagicAttack = AdeptFervor()
        self.fervor_slot: SpellSlot = SpellSlot(self.fervor_spell, max_uses=10, recharge_seconds=None)
        from assets.magic import SPELL_CATALOG as _SC
        self.status_slots = [SpellSlot(_SC["apprentice_dispel"], max_uses=6, recharge_seconds=None)]
        self.cast_anim_timer: float = 0.0
        self._has_allies: bool = False
        self.kneel_progress: float = 0.0  # 0.0 = standing upright, 1.0 = kneeling & begging for mercy

    @property
    def species_id(self) -> str:
        return "hierophant"

    @property
    def name(self) -> str:
        return "Hierophant"

    @property
    def max_hp(self) -> int:
        return 14

    @property
    def move_speed(self) -> float:
        return 2.25 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        # Pure support caster: no weapons and no offensive attacks
        return 0

    @property
    def attack_cooldown(self) -> float:
        return 2.0

    def evaluate_combat_flee(
        self,
        px: float,
        pz: float,
        monsters: list[Monster] | tuple[Monster, ...] | None = None,
        player_alive: bool = True,
    ) -> bool:
        """Refresh friendly-ally awareness (excluding mercenaries/player summons) before AI ticks."""
        ally_r = max(self.sight_range, float(self.fervor_spell.cast_range))
        self._has_allies = self.has_living_combat_allies(monsters, radius=ally_r)
        return super().evaluate_combat_flee(px, pz, monsters=monsters, player_alive=player_alive)

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        """Pure support AI: stands back to buff allies, and flees from the player when alone."""
        dt = min(dt, 0.05)
        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        if self.attack_cooldown_timer > 0.0:
            self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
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

        # Hierophant does not readily engage in melee combat
        self.engaged = False
        dx_p = px - self.x
        dz_p = pz - self.z
        dist_p = math.hypot(dx_p, dz_p)
        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0

        if not self._has_allies or self.is_fleeing_combat:
            # No allies left to buff (or fleeing initiated): instead of running away,
            # drop to both knees facing the player with hands outstretched asking for mercy!
            if player_alive and dist_p <= self.sight_range:
                self._flee_from_x = px
                self._flee_from_z = pz
                self.flee_timer = max(self.flee_timer, 1.0)
            if self.flee_timer > 0.0:
                if dist_p > 1e-4:
                    self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
                self.kneel_progress = min(1.0, self.kneel_progress + dt / 0.40)
            else:
                self.kneel_progress = max(0.0, self.kneel_progress - dt / 0.35)
        else:
            # Allies are present: stand upright and cast buffs (backpedal if player gets too close)
            self.kneel_progress = max(0.0, self.kneel_progress - dt / 0.35)
            if player_alive and dist_p > 1e-4:
                self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
                if dist_p < 5.5:
                    wish_x = -dx_p / dist_p
                    wish_z = -dz_p / dist_p
                    target_speed = self.move_speed * 0.85

        blend = min(1.0, 9.0 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend
        nx, nz = self.steer(world, self.x + self.vx * dt, self.z + self.vz * dt, dt)
        self.x, self.z = nx, nz
        self.y = world.sample_ground(self.x, self.z)[0]
        horiz_spd = math.hypot(self.vx, self.vz) * nav_of(self).pace
        self.speed_ratio = min(1.0, horiz_spd / max(0.1, self.move_speed))
        if horiz_spd > 0.12:
            self.walk_phase += dt * (4.2 + horiz_spd * 1.8)
        return 0

    def try_cast_fervor(self, dt: float, monsters: list[Monster]) -> list[tuple[MagicAttack, Monster]]:
        """Cast Adept's Fervor on another living monster in the same room (never on self, up to 10 casts)."""
        dt = min(dt, 0.05)
        self.fervor_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive:
            self._has_allies = False
            return []

        cast_r = float(self.fervor_spell.cast_range)
        others: list[Monster] = [
            m
            for m in monsters
            if m is not self
            and m.alive
            and not m.removed
            and not m.never_engages
            and m.is_spell_targetable
            and self.is_friendly_monster(m)
            and math.hypot(m.x - self.x, m.z - self.z) <= cast_r
        ]
        self._has_allies = bool(others)
        if not others or not self.fervor_slot.can_cast:
            return []

        # Only inspire un-inspired allies in the room
        target = next((m for m in others if not m.is_fervor_inspired), None)
        if target is None:
            return []

        self.fervor_slot.uses_remaining = max(0, self.fervor_slot.uses_remaining - 1)
        self.fervor_slot.cooldown_timer = float(self.fervor_spell.cooldown)
        target.apply_fervor(float(self.fervor_spell.buff_duration))
        self.cast_anim_timer = 0.55
        # Turn toward the inspired ally while channeling
        dx = target.x - self.x
        dz = target.z - self.z
        if abs(dx) > 1e-4 or abs(dz) > 1e-4:
            self.facing_deg = math.degrees(math.atan2(dx, dz))
        return [(self.fervor_spell, target)]

    def try_cast_status(self, dt: float, tx: float, tz: float, player_alive: bool = True, *, wanted=None) -> list:
        """Cast Apprentice's Dispel while standing with allies; stays quiet while kneeling for mercy."""
        if not self._has_allies or self.is_fleeing_combat:
            return []
        was_engaged = self.engaged
        self.engaged = True
        try:
            return super().try_cast_status(dt, tx, tz, player_alive=player_alive, wanted=wanted)
        finally:
            self.engaged = was_engaged
