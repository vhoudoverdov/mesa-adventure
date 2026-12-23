"""Seaweed monster definition (passive semi-translucent green coastal Ooze with starfish & shells inside)."""
from __future__ import annotations

import math

from assets.magic import ApprenticeRegen, ApprenticeTidalBolt, ApprenticeWardWater, MagicAttack, SpellSlot
from assets.monsters.base import Monster, Ooze


class Seaweed(Ooze):
    """Semi-translucent sea-green jelly Ooze with a bright starfish and colorful shells suspended inside.
    Peaceful and passive along Coral Cove's beach and inside Smuggler's Grotto; if provoked, it fires
    Apprentice's Tidal Bolt at the player (never at other monsters), casts Apprentice's Ward: Water
    on itself or allied monsters, and mends wounds with Apprentice's Regen.
    """

    native_biomes: tuple[str, ...] = ("coast",)
    indoor_allowed: bool = True
    can_cast_magic: bool = True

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
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="passive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.spell_slot: SpellSlot = SpellSlot(ApprenticeTidalBolt(), max_uses=6, recharge_seconds=None)
        self.ward_spell: ApprenticeWardWater = ApprenticeWardWater()
        self.ward_slot: SpellSlot = SpellSlot(self.ward_spell, max_uses=4, recharge_seconds=None)
        self.regen_spell: ApprenticeRegen = ApprenticeRegen()
        self._regen_cd: float = 0.0
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "seaweed"

    @property
    def name(self) -> str:
        return "Seaweed"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        base = 1.45
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.70

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 1.90

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.55

    @property
    def collision_radius(self) -> float:
        return 0.48

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        self.spell_slot.tick(dt_c)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt_c)

        dmg = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if not self.alive or not player_alive or not self.engaged:
            return dmg

        # Fire Apprentice's Tidal Bolt at the player (never at other monsters)
        dist_p = math.hypot(px - self.x, pz - self.z)
        if self.spell_slot.can_cast and 2.2 <= dist_p <= float(self.spell_slot.attack.cast_range):
            py_g, _ = world.sample_ground(px, pz)
            spawned = self.spell_slot.try_cast(
                owner_id=self.id,
                owner_name=self.name,
                origin=(self.x, self.y + 0.58, self.z),
                target=(px, py_g + 1.0, pz),
                rng=self._rng,
            )
            if spawned:
                self._pending_projectiles.extend(spawned)
                self.cast_anim_timer = 0.44
        return dmg

    def try_cast_ward(self, dt: float, monsters: list[Monster]) -> list[tuple[MagicAttack, Monster]]:
        """Cast Apprentice's Ward: Water on self or a nearby allied monster when combat is active (4 casts)."""
        dt = min(dt, 0.05)
        self.ward_slot.tick(dt)
        if not self.alive or not self.ward_slot.can_cast:
            return []

        cast_r = float(self.ward_spell.cast_range)
        candidates: list[Monster] = [
            m
            for m in monsters
            if m.alive
            and not m.removed
            and not m.never_engages
            and m.is_spell_targetable
            and self.is_friendly_monster(m)
            and math.hypot(m.x - self.x, m.z - self.z) <= cast_r
        ]
        if self not in candidates:
            candidates.insert(0, self)
        else:
            candidates.remove(self)
            candidates.insert(0, self)

        if not any(m.engaged or m.hp < m.max_hp for m in candidates):
            return []

        target = next((m for m in candidates if not getattr(m, "is_water_warded", False)), None)
        if target is None:
            return []

        self.ward_slot.uses_remaining = max(0, self.ward_slot.uses_remaining - 1)
        self.ward_slot.cooldown_timer = float(self.ward_spell.cooldown)
        target.apply_water_ward(float(self.ward_spell.buff_duration))
        self.cast_anim_timer = 0.48
        return [(self.ward_spell, target)]

    def try_cast_restorative(
        self,
        dt: float,
        monsters: list[Monster],
    ) -> list[tuple[MagicAttack, Monster, int]]:
        """Cast Apprentice's Regen on self or an injured allied monster during combat."""
        dt = min(dt, 0.05)
        if self._regen_cd > 0.0:
            self._regen_cd = max(0.0, self._regen_cd - dt)
        if not self.alive or self.is_silenced or self._regen_cd > 0.0:
            return []

        cast_r = float(self.regen_spell.cast_range)
        candidates: list[Monster] = [
            m
            for m in monsters
            if m.alive
            and not m.removed
            and not m.never_engages
            and m.is_spell_targetable
            and self.is_friendly_monster(m)
            and math.hypot(m.x - self.x, m.z - self.z) <= cast_r
        ]
        if self not in candidates:
            candidates.insert(0, self)

        if not any(m.engaged or m.hp < m.max_hp for m in candidates):
            return []

        injured = [m for m in candidates if m.hp < m.max_hp and not m.is_regenerating]
        if not injured:
            return []

        target = min(injured, key=lambda m: m.hp / max(1, m.max_hp))
        target.apply_regen(
            duration=self.regen_spell.buff_duration,
            tick_hp=self.regen_spell.regen_tick_hp,
            tick_interval=self.regen_spell.regen_tick_interval,
        )
        self._regen_cd = float(self.regen_spell.cooldown)
        self.cast_anim_timer = 0.48
        return [(self.regen_spell, target, 0)]
