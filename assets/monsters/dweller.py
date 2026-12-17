"""Dweller monster definition (end-game undead brute of the Crownwatch Catacombs)."""
from __future__ import annotations

from assets.monsters.base import Undead


class Dweller(Undead):
    """A hulking, red-eyed zombie variant: far slower, meaner and sturdier than a `Zombie`.

    Balance intent (level 90+ end-game mob): a single blow one-shots a fresh explorer and badly hurts a
    geared low-level one. It trades speed for staying power (very slow gait, long wind-up between blows).
    Always aggressive. Future hook: other mobs may "enrage" Dwellers via the base `is_enraged` /
    `enrage_speed_multiplier` mechanics to offset the slow walk (not wired yet).
    """

    def __init__(self, *args, **kwargs) -> None:
        kwargs["temperament"] = "aggressive"
        super().__init__(*args, **kwargs)

    @property
    def species_id(self) -> str:
        return "dweller"

    @property
    def name(self) -> str:
        return "Dweller"

    @property
    def max_hp(self) -> int:
        return 260

    @property
    def move_speed(self) -> float:
        base = 1.05
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.55

    @property
    def sight_range(self) -> float:
        return 12.0

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def attack_range(self) -> float:
        return 2.2

    @property
    def attack_damage(self) -> int:
        return 48

    @property
    def attack_cooldown(self) -> float:
        return 2.4

    @property
    def collision_radius(self) -> float:
        return 0.58
