"""Penguin critter definition (Critter, harmless Alpine Peaks wildlife that never engages the player)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Penguin(Critter):
    """Small, waddling Alpine Peaks penguin that toddles peacefully along icy lakeshores."""

    native_biomes: tuple[str, ...] = ("alpine",)

    @property
    def species_id(self) -> str:
        return "penguin"

    @property
    def name(self) -> str:
        return "Penguin"

    @property
    def max_hp(self) -> int:
        return 3

    @property
    def move_speed(self) -> float:
        return 1.35 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.85

    @property
    def collision_radius(self) -> float:
        return 0.26
