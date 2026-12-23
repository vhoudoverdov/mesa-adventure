"""Beach Crab critter definition (Critter, harmless Coral Cove shoreline wildlife)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Crab(Critter):
    """Coral-red beach crab scuttling sideways across the warm sands of Coral Cove."""

    native_biomes: tuple[str, ...] = ("coast",)

    @property
    def species_id(self) -> str:
        return "crab"

    @property
    def name(self) -> str:
        return "Beach Crab"

    @property
    def max_hp(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        return 1.75 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.10

    @property
    def collision_radius(self) -> float:
        return 0.22
