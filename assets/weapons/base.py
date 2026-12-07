"""Engine-agnostic Weapons system with a thin 1-level taxonomy for mesa-adventure.

Hierarchy:
  - `Weapon` (ABC)
    - `MeleeWeapon` (`ShortSword`, `Trident`, ...)
    - `RangedWeapon` (future bows, slings, crossbows)
    - `MagicWeapon` (future wands, staves, tomes — `damage_type = "magic"`)

Add new weapons by subclassing the appropriate category and registering an instance in `WEAPON_CATALOG`.
"""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


class Weapon(ABC):
    """Abstract base class for all weapons (melee, ranged, or magic)."""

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
    def category(self) -> str:
        return "melee"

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


class MeleeWeapon(Weapon):
    """Close-quarters physical weapon (swords, tridents, maces, axes)."""

    @property
    def category(self) -> str:
        return "melee"

    @property
    def damage_type(self) -> str:
        return "physical"


class RangedWeapon(Weapon):
    """Physical ranged weapon (bows, crossbows, thrown spears)."""

    @property
    def category(self) -> str:
        return "ranged"

    @property
    def damage_type(self) -> str:
        return "physical"

    @property
    def reach(self) -> float:
        return 12.0

    @property
    def projectile_speed(self) -> float:
        return 14.0


class MagicWeapon(Weapon):
    """Arcane weapon (staves, wands, tomes) dealing magic damage."""

    @property
    def category(self) -> str:
        return "magic"

    @property
    def damage_type(self) -> str:
        return "magic"

    @property
    def reach(self) -> float:
        return 12.5


class ShortSword(MeleeWeapon):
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


class Trident(MeleeWeapon):
    """Sharp three-pronged polearm with longer reach and crisp thrusting damage."""

    @property
    def id(self) -> str:
        return "trident"

    @property
    def name(self) -> str:
        return "Trident"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 4

    @property
    def reach(self) -> float:
        return 3.15

    @property
    def arc_half_deg(self) -> float:
        return 62.0

    @property
    def swing_duration(self) -> float:
        return 0.30

    @property
    def cooldown(self) -> float:
        return 0.50

    @property
    def knockback(self) -> float:
        return 3.8


class Pickaxe(MeleeWeapon):
    """Heavy iron-headed miner's pickaxe: sturdy swing for cracking stone and self-defense."""

    @property
    def id(self) -> str:
        return "pickaxe"

    @property
    def name(self) -> str:
        return "Pickaxe"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 4

    @property
    def reach(self) -> float:
        return 2.55

    @property
    def arc_half_deg(self) -> float:
        return 72.0

    @property
    def swing_duration(self) -> float:
        return 0.32

    @property
    def cooldown(self) -> float:
        return 0.56

    @property
    def knockback(self) -> float:
        return 3.6


class SmallClub(MeleeWeapon):
    """Rough-hewn wooden club wielded by agile Caldera goblins."""

    @property
    def id(self) -> str:
        return "small_club"

    @property
    def name(self) -> str:
        return "Small Club"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 3

    @property
    def reach(self) -> float:
        return 2.0

    @property
    def cooldown(self) -> float:
        return 0.42

    @property
    def knockback(self) -> float:
        return 2.4


class GreatSword(MeleeWeapon):
    """Heavy dark-forged greatsword wielded by armored Caldera orcs."""

    @property
    def id(self) -> str:
        return "great_sword"

    @property
    def name(self) -> str:
        return "Large Sword"

    @property
    def min_damage(self) -> int:
        return 3

    @property
    def max_damage(self) -> int:
        return 6

    @property
    def reach(self) -> float:
        return 3.0

    @property
    def cooldown(self) -> float:
        return 0.65

    @property
    def knockback(self) -> float:
        return 4.4


class HugeClub(MeleeWeapon):
    """Massive iron-studded wooden war club wielded by towering Petrified Badlands Ogres."""

    @property
    def id(self) -> str:
        return "huge_club"

    @property
    def name(self) -> str:
        return "Huge Club"

    @property
    def min_damage(self) -> int:
        return 5

    @property
    def max_damage(self) -> int:
        return 9

    @property
    def reach(self) -> float:
        return 3.4

    @property
    def cooldown(self) -> float:
        return 0.85

    @property
    def knockback(self) -> float:
        return 5.2


class Cutlass(MeleeWeapon):
    """Curved steel boarding cutlass wielded by Smuggler's Grotto pirates."""

    @property
    def id(self) -> str:
        return "cutlass"

    @property
    def name(self) -> str:
        return "Cutlass"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 5

    @property
    def reach(self) -> float:
        return 2.45

    @property
    def cooldown(self) -> float:
        return 0.44

    @property
    def knockback(self) -> float:
        return 3.0


class GreatAxe(MeleeWeapon):
    """Massive iron-and-stone double-bit battle axe wielded by Forsaken Chapel stone gargoyles."""

    @property
    def id(self) -> str:
        return "great_axe"

    @property
    def name(self) -> str:
        return "Great Axe"

    @property
    def min_damage(self) -> int:
        return 3

    @property
    def max_damage(self) -> int:
        return 5

    @property
    def reach(self) -> float:
        return 2.55

    @property
    def cooldown(self) -> float:
        return 0.68

    @property
    def knockback(self) -> float:
        return 4.6


@dataclass(frozen=True)
class Shield:
    """Defensive off-hand shield that reduces incoming frontal physical damage."""

    id: str = "iron_rimmed_shield"
    name: str = "Iron-Rimmed Shield"
    block_reduction: int = 1


WEAPON_CATALOG: dict[str, Weapon] = {
    "short_sword": ShortSword(),
    "trident": Trident(),
    "pickaxe": Pickaxe(),
    "small_club": SmallClub(),
    "great_sword": GreatSword(),
    "huge_club": HugeClub(),
    "cutlass": Cutlass(),
    "great_axe": GreatAxe(),
}
