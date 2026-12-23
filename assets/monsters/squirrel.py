"""Squirrel critter definition (Critter, harmless Emerald Valley wildlife that never engages)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Squirrel(Critter):
    """Nimble, bushy-tailed Emerald Valley squirrel darting between towering pine trunks."""

    native_biomes: tuple[str, ...] = ("valley",)

    @property
    def species_id(self) -> str:
        return "squirrel"

    @property
    def name(self) -> str:
        return "Squirrel"

    @property
    def max_hp(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        return 2.4 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.22
