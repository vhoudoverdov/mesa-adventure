"""Ozone monster definition (squat flan-colored creeping pudding Humanoid casting Adept's Slow x5)."""
from __future__ import annotations

import math

from assets.magic import AdeptSlow, MagicAttack, SpellSlot
from assets.monsters.base import Ooze


class Ozone(Ooze):
    """Small, squat yellow-and-brown flan-like Ooze with melted eyes that slowly slides along the floor
    on its custard-gold body. Attacks by scooping upward with a makeshift mouth and casts Adept's Slow
    (50% speed reduction for 5s, 5 casts) on any target other than itself.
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
        self.debuff_spell: MagicAttack = AdeptSlow()
        self.debuff_slot: SpellSlot = SpellSlot(self.debuff_spell, max_uses=5, recharge_seconds=None)
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "ozone"

    @property
    def name(self) -> str:
        return "Ozone"

    @property
    def max_hp(self) -> int:
        return 10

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
        return 12.0

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.55

    @property
    def collision_radius(self) -> float:
        return 0.44

    def try_cast_debuff(
        self,
        dt: float,
        px: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicAttack]:
        """Cast Adept's Slow on the player (never self) up to 5 times while engaged within range."""
        dt = min(dt, 0.05)
        self.debuff_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive or not player_alive or not self.engaged or not self.debuff_slot.can_cast:
            return []

        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p > float(self.debuff_spell.cast_range):
            return []

        self.debuff_slot.uses_remaining = max(0, self.debuff_slot.uses_remaining - 1)
        self.debuff_slot.cooldown_timer = float(self.debuff_spell.cooldown)
        self.cast_anim_timer = 0.48
        return [self.debuff_spell]
