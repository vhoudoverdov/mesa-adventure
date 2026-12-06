"""Cosmic Tear monster definition (translucent star-filled apex Ooze erupting with Archmage's Nova)."""
from __future__ import annotations

import math

from assets.magic import ArchmageNova, SpellSlot
from assets.monsters.base import Ooze


class CosmicTear(Ooze):
    """Larger, translucent midnight-indigo Ooze that looks like a living tear in the fabric of space,
    filled with drifting stars, nebula wisps, and a miniature ringed planet. Periodically erupts
    with Archmage's Nova (radial shockwave around itself, 4 casts).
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
        self.nova_spell: ArchmageNova = ArchmageNova()
        self.nova_slot: SpellSlot = SpellSlot(self.nova_spell, max_uses=4, recharge_seconds=None)
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "cosmic_tear"

    @property
    def name(self) -> str:
        return "Cosmic Tear"

    @property
    def max_hp(self) -> int:
        return 22

    @property
    def move_speed(self) -> float:
        base = 1.35
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.62

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 2.05

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.60

    @property
    def collision_radius(self) -> float:
        return 0.58

    def try_cast_nova(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[tuple[ArchmageNova, int]]:
        """Erupt with Archmage's Nova when the player is within blast range (4 casts)."""
        dt = min(dt, 0.05)
        self.nova_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive or not player_alive or not self.engaged or not self.nova_slot.can_cast:
            return []

        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p > float(self.nova_spell.cast_range):
            return []

        self.nova_slot.uses_remaining = max(0, self.nova_slot.uses_remaining - 1)
        self.nova_slot.cooldown_timer = float(self.nova_spell.cooldown)
        self.cast_anim_timer = 0.65
        dmg = self.nova_spell.roll_damage(rng=self._rng) if dist_p <= float(self.nova_spell.zone_radius) else 0
        return [(self.nova_spell, dmg)]
