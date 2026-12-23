"""White Stoat critter definition (Critter, harmless Boreal Taiga wildlife that never engages)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Stoat(Critter):
    """Sleek winter-white Boreal Taiga stoat with a black-tipped tail, weaving through snowy pines."""

    native_biomes: tuple[str, ...] = ("taiga",)

    @property
    def species_id(self) -> str:
        return "stoat"

    @property
    def name(self) -> str:
        return "White Stoat"

    @property
    def max_hp(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        return 2.55 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.55

    @property
    def collision_radius(self) -> float:
        return 0.22
