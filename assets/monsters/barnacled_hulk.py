"""Barnacled Hulk monster definition (giant barnacle-encrusted hulking crab with crushing melee claws in Smuggler's Grotto)."""
from __future__ import annotations

from assets.monsters.base import Aquatic


class BarnacledHulk(Aquatic):
    """Giant, hulking barnacle-and-coral-encrusted crab prowling Smuggler's Grotto and attacking with massive melee claw swings."""

    native_biomes: tuple[str, ...] = ("coast",)
    aquatic: bool = False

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

    @property
    def species_id(self) -> str:
        return "barnacled_hulk"

    @property
    def name(self) -> str:
        return "Barnacled Hulk"

    @property
    def max_hp(self) -> int:
        return 24

    @property
    def move_speed(self) -> float:
        base = 1.95
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.75

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def attack_range(self) -> float:
        return 2.65

    @property
    def attack_damage(self) -> int:
        return 5

    @property
    def attack_cooldown(self) -> float:
        return 1.65

    @property
    def collision_radius(self) -> float:
        return 0.72
