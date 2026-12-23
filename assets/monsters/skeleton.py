"""Skeleton monster definition."""
from __future__ import annotations

from assets.monsters.base import Undead


class Skeleton(Undead):
    """Always-aggressive rattling bony skeleton prowling ancient ruins and desert sands."""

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
        # Skeletons are always aggressive regardless of caller argument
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
        return "skeleton"

    @property
    def name(self) -> str:
        return "Skeleton"

    @property
    def max_hp(self) -> int:
        return 8

    @property
    def move_speed(self) -> float:
        return 2.9 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 11.0

    @property
    def attack_damage(self) -> int:
        return 1
