"""Weapons & shields package with 1-level taxonomy (`MeleeWeapon`, `RangedWeapon`, `MagicWeapon`)."""
from assets.weapons.base import (
    WEAPON_CATALOG,
    GreatSword,
    MagicWeapon,
    MeleeWeapon,
    Pickaxe,
    RangedWeapon,
    Shield,
    ShortSword,
    SmallClub,
    Trident,
    Weapon,
)

__all__ = [
    "Weapon",
    "MeleeWeapon",
    "RangedWeapon",
    "MagicWeapon",
    "ShortSword",
    "Trident",
    "Pickaxe",
    "SmallClub",
    "GreatSword",
    "Shield",
    "WEAPON_CATALOG",
]
