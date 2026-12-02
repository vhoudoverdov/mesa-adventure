"""Engine-agnostic physical Weapons system for mesa-adventure.

Add new physical weapons (Mace, Bow, Whip, SunBlade) by subclassing `Weapon`
and registering an instance in `WEAPON_CATALOG`.
"""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


class Weapon(ABC):
    """Abstract base class for all physical player weapons."""

    @property
    @abstractmethod
    def id(self) -> str:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def min_damage(self) -> int:
        ...

    @property
    @abstractmethod
    def max_damage(self) -> int:
        ...

    @property
    def damage_type(self) -> str:
        return "physical"

    @property
    def reach(self) -> float:
        return 2.6

    @property
    def arc_half_deg(self) -> float:
        return 75.0

    @property
    def swing_duration(self) -> float:
        return 0.26

    @property
    def first_person_swing_scale(self) -> float:
        """Visual-only stretch of the swing animation in first person so the weapon stays readable."""
        return 1.5

    @property
    def cooldown(self) -> float:
        return 0.38

    @property
    def knockback(self) -> float:
        return 3.2

    def roll_damage(self, rng: random.Random | None = None) -> int:
        r = rng or random
        return r.randint(self.min_damage, self.max_damage)

    def can_hit(
        self,
        px: float,
        pz: float,
        facing_deg: float,
        tx: float,
        tz: float,
        target_radius: float = 0.42,
    ) -> bool:
        """Return True if a target at (tx, tz) is contacted by this weapon's swing arc."""
        dx = tx - px
        dz = tz - pz
        dist = math.hypot(dx, dz)
        if dist > self.reach + target_radius:
            return False
        if dist < 0.55:
            # Point-blank contact always connects
            return True
        target_deg = math.degrees(math.atan2(dx, dz))
        diff = abs(_wrap_deg(target_deg - facing_deg))
        return diff <= self.arc_half_deg


class ShortSword(Weapon):
    """Classic explorer's short sword: brisk swing dealing 1 to 5 damage per hit."""

    @property
    def id(self) -> str:
        return "short_sword"

    @property
    def name(self) -> str:
        return "Short Sword"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 5

    @property
    def reach(self) -> float:
        return 2.75

    @property
    def arc_half_deg(self) -> float:
        return 78.0

    @property
    def swing_duration(self) -> float:
        return 0.26

    @property
    def cooldown(self) -> float:
        return 0.38

    @property
    def knockback(self) -> float:
        return 3.4


WEAPON_CATALOG: dict[str, Weapon] = {
    "short_sword": ShortSword(),
}
