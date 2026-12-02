"""Weapons & shields package with 1-level taxonomy (`MeleeWeapon`, `RangedWeapon`, `MagicWeapon`)."""
from assets.weapons.base import (
    WEAPON_CATALOG,
    MagicWeapon,
    MeleeWeapon,
    Pickaxe,
    RangedWeapon,
    Shield,
    ShortSword,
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
    "Shield",
    "WEAPON_CATALOG",
]
