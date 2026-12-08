"""Drowned Deckhand monster definition (waterlogged undead pirate sailor for Smuggler's Grotto)."""
from __future__ import annotations

from assets.monsters.base import Undead
from assets.weapons import Cutlass, Weapon


class DrownedDeckhand(Undead):
    """Waterlogged undead buccaneer in salt-bleached rags swinging a rusted boarding cutlass in Smuggler's Grotto."""

    native_biomes: tuple[str, ...] = ("coast",)

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
        weapon: Weapon | None = None,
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
        self.weapon: Weapon = weapon or Cutlass()

    @property
    def species_id(self) -> str:
        return "drowned_deckhand"

    @property
    def name(self) -> str:
        return "Drowned Deckhand"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        base = 1.85
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.72

    @property
    def sight_range(self) -> float:
        return 12.0

    @property
    def attack_range(self) -> float:
        return 2.30

    @property
    def attack_damage(self) -> int:
        return max(4, self.weapon.roll_damage(self._rng) + 2)

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.44
