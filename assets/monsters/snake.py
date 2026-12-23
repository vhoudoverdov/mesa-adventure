"""Red Marsh Snake critter definition (Critter, harmless Lantern Fen wildlife)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Snake(Critter):
    """Slender crimson-red marsh snake slithering quietly along the mossy banks of Lantern Fen."""

    native_biomes: tuple[str, ...] = ("fen",)

    @property
    def species_id(self) -> str:
        return "snake"

    @property
    def name(self) -> str:
        return "Red Marsh Snake"

    @property
    def max_hp(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        return 2.1 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.35

    @property
    def collision_radius(self) -> float:
        return 0.22
