"""Quicksilver monster definition (liquid-chrome Ooze that splits at 50% HP and casts Apprentice's Haste x3)."""
from __future__ import annotations

import math

from assets.magic import ApprenticeHaste, SpellSlot
from assets.monsters.base import Monster, Ooze


class Quicksilver(Ooze):
    """Gleaming liquid-chrome Ooze haunting the Astral Realm.
    When reduced to 50% HP or below, it undergoes mitosis—splitting into two smaller, faster
    Quicksilver oozes—and unlocks 3 charges of Apprentice's Haste, which it casts on itself
    or allied monsters.
    """

    native_biomes: tuple[str, ...] = ("hollow",)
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
        is_split_clone: bool = False,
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
        self.is_split_clone: bool = bool(is_split_clone)
        self.has_split: bool = bool(is_split_clone)
        self.haste_spell: ApprenticeHaste = ApprenticeHaste()
        self.haste_slot: SpellSlot = SpellSlot(self.haste_spell, max_uses=3, recharge_seconds=None)
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "quicksilver"

    @property
    def name(self) -> str:
        return "Quicksilver"

    @property
    def max_hp(self) -> int:
        return 18

    @property
    def body_scale(self) -> float:
        """Shrinks slightly after splitting into two nimble mercury blobs."""
        return 0.72 if self.has_split else 1.0

    @property
    def move_speed(self) -> float:
        base = 2.25 if self.has_split else 1.65
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.95 if self.has_split else 0.75

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.35 if self.has_split else 1.50

    @property
    def collision_radius(self) -> float:
        return 0.36 if self.has_split else 0.48

    def try_split(self, world) -> list[Quicksilver]:
        """Split into two smaller Quicksilvers once HP reaches <= 50% (9 HP)."""
        if not self.alive or self.has_split or self.is_split_clone:
            return []
        if self.hp > (self.max_hp // 2):
            return []

        self.has_split = True
        ang = self._rng.uniform(0.0, math.tau)
        off_x = math.cos(ang) * 0.95
        off_z = math.sin(ang) * 0.95
        cx, cz = world.resolve_collisions(self.x + off_x, self.z + off_z, player_radius=0.38)
        cy, _ = world.sample_ground(cx, cz)
        clone = Quicksilver(
            monster_id=f"{self.id}_split",
            x=cx,
            z=cz,
            y=cy,
            temperament="aggressive",
            facing_deg=self.facing_deg,
            seed=self._rng.randint(1, 99999),
            is_split_clone=True,
        )
        clone.hp = max(1, self.hp)
        clone.engaged = self.engaged
        # Split twins share the 3-charge Haste pool behavior (twin gets 0 extra casts to keep total = 3 charges)
        clone.haste_slot.uses_remaining = 0
        return [clone]

    def try_cast_haste(self, dt: float, monsters: list[Monster]) -> list[tuple[ApprenticeHaste, Monster]]:
        """Only after splitting at 50% HP, cast Apprentice's Haste (3 charges) on self or an allied monster."""
        dt = min(dt, 0.05)
        self.haste_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive or not self.has_split or not self.engaged or not self.haste_slot.can_cast:
            return []

        # Prioritize hasting self first if not yet hasted, otherwise haste a nearby allied monster
        target: Monster | None = None
        if not self.is_hasted:
            target = self
        else:
            best_d = float(self.haste_spell.cast_range)
            for m in monsters:
                if m is self or not m.alive or m.removed or m.never_engages or not m.is_spell_targetable or not self.is_friendly_monster(m):
                    continue
                if m.is_hasted:
                    continue
                d = math.hypot(m.x - self.x, m.z - self.z)
                if d <= best_d:
                    best_d = d
                    target = m
        if target is None:
            return []

        self.haste_slot.uses_remaining = max(0, self.haste_slot.uses_remaining - 1)
        self.haste_slot.cooldown_timer = float(self.haste_spell.cooldown)
        self.cast_anim_timer = 0.48
        target.apply_haste(
            duration=self.haste_spell.buff_duration,
            speed_multiplier=self.haste_spell.speed_multiplier,
        )
        return [(self.haste_spell, target)]
