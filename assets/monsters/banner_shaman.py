"""Banner Shaman monster definition (war-banner shaman casting multi-target Archmage's Haste & Archmage's Enrage in Shattered Keep)."""
from __future__ import annotations

import math

from assets.magic import (
    AdeptMagicBolt,
    ArchmageEnrage,
    ArchmageHaste,
    MagicAttack,
    MagicProjectile,
    SpellSlot,
)
from assets.monsters.base import Humanoid, Monster, _wrap_deg


class BannerShaman(Humanoid):
    """Scarred siege-shaman bearing a towering crimson-and-bone war-banner totem staff in Shattered Keep.
    Casts single-instance multi-target `Archmage's Haste` and `Archmage's Enrage` to empower all nearby
    allied monsters at once, and fires `Adept's Magic Bolt` at intruders between chants.
    """

    native_biomes: tuple[str, ...] = ("badlands",)
    can_cast_magic: bool = True
    has_melee_fallback_weapon: bool = True
    melee_fallback_range: float = 2.50
    melee_fallback_damage: int = 4
    melee_fallback_cooldown: float = 1.35
    CHANT_RANGE: float = 16.0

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
        self.haste_slot: SpellSlot = SpellSlot(ArchmageHaste())
        self.enrage_slot: SpellSlot = SpellSlot(ArchmageEnrage())
        self.buff_cast_anim_timer: float = 0.0
        self._next_chant_enrage: bool = bool(seed % 2 == 0)
        self._proj_seq: int = 0

    @property
    def species_id(self) -> str:
        return "banner_shaman"

    @property
    def name(self) -> str:
        return "Banner Shaman"

    @property
    def max_hp(self) -> int:
        return 20

    @property
    def move_speed(self) -> float:
        base = 2.40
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
        return 15.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 9.0

    @property
    def retreat_range(self) -> float:
        return 4.6

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    @property
    def collision_radius(self) -> float:
        return 0.62

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt = min(dt, 0.05)
        self.spell_slot.tick(dt)
        self.haste_slot.tick(dt)
        self.enrage_slot.tick(dt)
        if self.buff_cast_anim_timer > 0.0:
            self.buff_cast_anim_timer = max(0.0, self.buff_cast_anim_timer - dt)
        if not self.alive or self.should_engage_melee_fallback():
            return super().update_ai(dt, px, pz, world, player_alive=player_alive)

        dx = px - self.x
        dz = pz - self.z
        dist_p = math.hypot(dx, dz)
        if player_alive and dist_p <= self.sight_range:
            self.engaged = True

        if self.engaged and player_alive and dist_p <= self.leash_range:
            self.tick_restorative_effects(dt)
            if self.hit_flash_timer > 0.0:
                self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
            if self.attack_cooldown_timer > 0.0:
                self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
            self.walk_phase += dt * 4.2
            target_yaw = math.degrees(math.atan2(dx, dz))
            diff = _wrap_deg(target_yaw - self.facing_deg)
            self.facing_deg = _wrap_deg(self.facing_deg + diff * min(1.0, 8.5 * dt))

            move_dir = 0.0
            if dist_p < self.retreat_range:
                move_dir = -1.0
            elif dist_p > self.preferred_range:
                move_dir = 1.0
            if move_dir != 0.0 and dist_p > 1e-4:
                spd = self.move_speed * self.water_speed_multiplier(world, self.x, self.z)
                nx = self.x + (dx / dist_p) * move_dir * spd * dt
                nz = self.z + (dz / dist_p) * move_dir * spd * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                self.x, self.z = nx, nz
                self.y = world.sample_ground(self.x, self.z)[0]
            return 0
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)

    def try_cast_archmage_war_chant(
        self,
        dt: float,
        monsters: list[Monster],
    ) -> list[tuple[MagicAttack, list[Monster]]]:
        """Single-cast multi-target Archmage's Haste or Archmage's Enrage targeting all nearby allied monsters."""
        if not self.alive or not self.engaged:
            return []
        allies = [
            m
            for m in monsters
            if m is not self
            and m.alive
            and not m.removed
            and getattr(m, "is_spell_targetable", True)
            and self.is_friendly_monster(m)
            and getattr(m, "family", "") != "critter"
            and getattr(m, "species_id", "") != "loot_chest"
            and math.hypot(m.x - self.x, m.z - self.z) <= self.CHANT_RANGE
        ]
        if not allies:
            return []

        # Alternate / pick whichever Archmage multi-target chant is ready and needed
        order = (
            ("enrage", "haste") if self._next_chant_enrage else ("haste", "enrage")
        )
        for kind in order:
            if kind == "enrage" and self.enrage_slot.can_cast:
                sp = self.enrage_slot.attack
                need = [a for a in allies if not a.is_enraged]
                if not need:
                    continue
                self.enrage_slot.uses_remaining -= 1
                self.enrage_slot.cooldown_timer = sp.cooldown
                for ally in allies:
                    ally.apply_enrage(
                        duration=sp.buff_duration,
                        damage_bonus=sp.damage_bonus,
                        speed_multiplier=sp.speed_multiplier,
                    )
                self._next_chant_enrage = False
                self.buff_cast_anim_timer = 0.75
                return [(sp, allies)]
            if kind == "haste" and self.haste_slot.can_cast:
                sp = self.haste_slot.attack
                need = [a for a in allies if not a.is_hasted]
                if not need:
                    continue
                self.haste_slot.uses_remaining -= 1
                self.haste_slot.cooldown_timer = sp.cooldown
                for ally in allies:
                    ally.apply_haste(
                        duration=sp.buff_duration,
                        speed_multiplier=sp.speed_multiplier,
                    )
                self._next_chant_enrage = True
                self.buff_cast_anim_timer = 0.75
                return [(sp, allies)]
        return []

    def try_cast_spell(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        if not self.alive or not player_alive or not self.engaged or self.buff_cast_anim_timer > 0.0:
            return []
        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p > self.spell_slot.attack.cast_range or not self.spell_slot.can_cast:
            return []
        self.attack_swing_timer = 0.35
        return self.spell_slot.try_cast(
            owner_id=self.id,
            owner_name=self.name,
            origin=(self.x, self.y + 1.65, self.z),
            target=(px, py + 1.05, pz),
            rng=self._rng,
        )
