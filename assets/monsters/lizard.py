"""Desert Lizard critter definition (Critter, harmless Petrified Badlands wildlife)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Lizard(Critter):
    """Zippy Petrified Badlands lizard basking on sun-baked sandstone and fossilized logs."""

    native_biomes: tuple[str, ...] = ("badlands",)

    @property
    def species_id(self) -> str:
        return "lizard"

    @property
    def name(self) -> str:
        return "Badlands Lizard"

    @property
    def max_hp(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        return 2.6 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.6

    @property
    def collision_radius(self) -> float:
        return 0.20
