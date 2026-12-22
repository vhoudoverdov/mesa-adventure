"""Rotten monster definition (mid-level Undead brute, the step between `Zombie` and `Dweller`)."""
from __future__ import annotations

from assets.monsters.base import Undead


class Rotten(Undead):
    """Swollen, mouldering zombie: the midpoint between a `Zombie` (L5) and a `Dweller` (L92).

    Balance intent (level 48 mid-level mob): 85 HP and a 10 damage blow, sturdier and harder-hitting than a
    Zombie yet well short of a Dweller, so a handful of them at once is a real fight for a mid-level character.
    Always aggressive. Raised in packs by the Revenant's Archwizard's Shambling Wake.
    """

    def __init__(self, *args, **kwargs) -> None:
        kwargs["temperament"] = "aggressive"
        super().__init__(*args, **kwargs)

    @property
    def species_id(self) -> str:
        return "rotten"

    @property
    def name(self) -> str:
        return "Rotten"

    @property
    def max_hp(self) -> int:
        return 85

    @property
    def move_speed(self) -> float:
        base = 1.40
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.66

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def leash_range(self) -> float:
        return 23.0

    @property
    def attack_range(self) -> float:
        return 2.0

    @property
    def attack_damage(self) -> int:
        return 10

    @property
    def attack_cooldown(self) -> float:
        return 2.0

    @property
    def collision_radius(self) -> float:
        return 0.50
