"""Skeleton monster definition."""
from __future__ import annotations

from assets.monsters.base import Monster


class Skeleton(Monster):
    """Cartoony bony skeleton monster with 5 HP (can be passive or aggressive)."""

    @property
    def species_id(self) -> str:
        return "skeleton"

    @property
    def name(self) -> str:
        return "Skeleton"

    @property
    def max_hp(self) -> int:
        return 5

    @property
    def move_speed(self) -> float:
        return 2.9

    @property
    def sight_range(self) -> float:
        return 11.0

    @property
    def attack_damage(self) -> int:
        return 1
