"""Zombie monster definition."""
from __future__ import annotations

from assets.monsters.base import Undead


class Zombie(Undead):
    """Shambling, ghoulish undead brute—always aggressive, slower than a skeleton, tougher to bring down."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs["temperament"] = "aggressive"
        super().__init__(*args, **kwargs)

    @property
    def species_id(self) -> str:
        return "zombie"

    @property
    def name(self) -> str:
        return "Zombie"

    @property
    def max_hp(self) -> int:
        return 18

    @property
    def move_speed(self) -> float:
        return 1.75 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.78

    @property
    def sight_range(self) -> float:
        return 10.5

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.65
