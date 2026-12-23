"""Rattlesnake critter definition (Critter, harmless Red-Rock Mesa wildlife)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Rattlesnake(Critter):
    """Diamond-backed Red-Rock Mesa snake that shakes its rattle when an explorer comes close."""

    native_biomes: tuple[str, ...] = ("mesa",)

    @property
    def species_id(self) -> str:
        return "rattlesnake"

    @property
    def name(self) -> str:
        return "Rattlesnake"

    @property
    def max_hp(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        return 1.9 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.0

    @property
    def collision_radius(self) -> float:
        return 0.24
