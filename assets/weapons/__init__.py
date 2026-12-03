"""Weapons & shields package with 1-level taxonomy (`MeleeWeapon`, `RangedWeapon`, `MagicWeapon`)."""
from assets.weapons.base import (
    WEAPON_CATALOG,
    Cutlass,
    GreatSword,
    HugeClub,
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
    "HugeClub",
    "Cutlass",
    "Shield",
    "WEAPON_CATALOG",
]
