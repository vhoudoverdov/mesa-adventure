"""Frog critter definition (Critter, harmless Lantern Fen marsh wildlife that never engages)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Frog(Critter):
    """Emerald-green Lantern Fen marsh frog hopping among mossy hummocks and lily pads."""

    native_biomes: tuple[str, ...] = ("fen",)

    @property
    def species_id(self) -> str:
        return "frog"

    @property
    def name(self) -> str:
        return "Marsh Frog"

    @property
    def max_hp(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        return 1.9 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.15

    @property
    def collision_radius(self) -> float:
        return 0.20
