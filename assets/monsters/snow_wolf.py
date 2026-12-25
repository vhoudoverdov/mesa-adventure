"""Snow Wolf monster definition (swift Alpine Peaks pack-hunting Beast)."""
from __future__ import annotations

from assets.monsters.base import Beast


class SnowWolf(Beast):
    """Swift white-and-silver Alpine wolf that hunts in a tight-knit pack along outer snow ridges."""

    native_biomes: tuple[str, ...] = ("alpine",)
    indoor_allowed: bool = False
    can_cast_magic: bool = False

    @property
    def species_id(self) -> str:
        return "snow_wolf"

    @property
    def name(self) -> str:
        return "Snow Wolf"

    @property
    def max_hp(self) -> int:
        return 9

    @property
    def move_speed(self) -> float:
        return 3.55 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.55

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.05

    @property
    def collision_radius(self) -> float:
        return 0.40
