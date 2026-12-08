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

    @property
    def two_handed(self) -> bool:
        """True if this weapon requires both hands and cannot be used together with a shield."""
        return False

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


class InventorySwordWeapon(MeleeWeapon):
    """Runtime `MeleeWeapon` adapter constructed from an equipped sword `InventoryItem`.

    Two-handed swords automatically inherit a heavier, slower attack cadence (both
    `cooldown` and `swing_duration`) unless explicitly overridden via
    `heavy_two_handed_cadence=False` or a custom `swing_duration`.
    """

    TWO_HANDED_SWORD_COOLDOWN_MULT: float = 1.25
    TWO_HANDED_SWORD_SWING_MULT: float = 1.40

    def __init__(
        self,
        item_id: str,
        name: str,
        min_dmg: int,
        max_dmg: int,
        reach: float = 2.6,
        cooldown: float = 0.45,
        knockback: float = 3.2,
        two_handed: bool = False,
        *,
        swing_duration: float | None = None,
        heavy_two_handed_cadence: bool = True,
    ) -> None:
        self._id = item_id
        self._name = name
        self._min_dmg = max(1, int(min_dmg))
        self._max_dmg = max(self._min_dmg, int(max_dmg))
        self._reach = float(reach)
        self._two_handed = bool(two_handed)
        apply_heavy = self._two_handed and bool(heavy_two_handed_cadence)
        self._cooldown = round(
            float(cooldown) * (self.TWO_HANDED_SWORD_COOLDOWN_MULT if apply_heavy else 1.0),
            3,
        )
        base_swing = super().swing_duration if swing_duration is None else float(swing_duration)
        self._swing_duration = round(
            base_swing * (self.TWO_HANDED_SWORD_SWING_MULT if (apply_heavy and swing_duration is None) else 1.0),
            3,
        )
        self._knockback = float(knockback)

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def min_damage(self) -> int:
        return self._min_dmg

    @property
    def max_damage(self) -> int:
        return self._max_dmg

    @property
    def reach(self) -> float:
        return self._reach

    @property
    def swing_duration(self) -> float:
        return self._swing_duration

    @property
    def cooldown(self) -> float:
        return self._cooldown

    @property
    def knockback(self) -> float:
        return self._knockback

    @property
    def two_handed(self) -> bool:
        return self._two_handed


_SWORD_COMBAT_SPECS: dict[str, tuple[int, int, float, float, float, bool]] = {
    "short_sword": (1, 5, 2.40, 0.42, 3.0, False),
    "estoc":       (3, 6, 2.70, 0.44, 3.0, False),
    "falchion":    (3, 7, 2.50, 0.48, 3.5, False),
    "tulwar":      (4, 7, 2.60, 0.46, 3.3, False),
    "shamshir":    (4, 8, 2.65, 0.46, 3.3, False),
    "longsword":   (5, 9, 2.90, 0.54, 3.8, False),
    "claymore":    (6, 11, 3.15, 0.62, 4.4, False),
    "zweihander":  (8, 14, 3.45, 0.72, 5.0, True),
}


def weapon_from_inventory_item(item) -> Weapon:
    """Resolve an equipped `InventoryItem` into a `Weapon` instance for `CombatController`."""
    if item is None:
        return ShortSword()
    item_id = str(getattr(item, "item_id", "") or "")
    if item_id == "short_sword":
        return ShortSword()
    spec = _SWORD_COMBAT_SPECS.get(item_id)
    if spec is not None:
        mn, mx, rch, cd, kb, two_h = spec
        return InventorySwordWeapon(item_id, str(getattr(item, "name", item_id)), mn, mx, rch, cd, kb, two_handed=two_h)
    if item_id in WEAPON_CATALOG:
        return WEAPON_CATALOG[item_id]
    return ShortSword()
