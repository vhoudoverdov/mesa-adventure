"""Zombie monster definition."""
from __future__ import annotations

from assets.monsters.base import Undead


class Zombie(Undead):
    """Shambling, ghoulish undead brute—slower than a skeleton, but far tougher to bring down."""

    @property
    def species_id(self) -> str:
        return "zombie"

    @property
    def name(self) -> str:
        return "Zombie"

    @property
    def max_hp(self) -> int:
        return 10

    @property
    def move_speed(self) -> float:
        return 1.75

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
