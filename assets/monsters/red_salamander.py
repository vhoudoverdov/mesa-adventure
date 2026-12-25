"""Red Salamander monster definition (aggressive Lantern Fen Beast)."""
from __future__ import annotations

from assets.monsters.base import Beast


class RedSalamander(Beast):
    """Solitary, aggressive red-and-black Lantern Fen salamander that slithers near cypress trees and marsh water."""

    native_biomes: tuple[str, ...] = ("fen",)

    @property
    def species_id(self) -> str:
        return "red_salamander"

    @property
    def name(self) -> str:
        return "Red Salamander"

    @property
    def max_hp(self) -> int:
        return 9

    @property
    def move_speed(self) -> float:
        return 2.65 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.15

    @property
    def sight_range(self) -> float:
        return 9.5

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.15

    @property
    def collision_radius(self) -> float:
        return 0.48
