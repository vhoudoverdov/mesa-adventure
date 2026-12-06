"""Mummy monster definition (slow shambling bandaged Undead corpse with glowing red eyes)."""
from __future__ import annotations

from assets.monsters.base import Undead


class Mummy(Undead):
    """Slow, shambling linen-wrapped corpse with glowing red eyes haunting the Sunken Tomb.
    Casts no spells, relying on relentless durability and heavy crushing swings.
    """

    native_biomes: tuple[str, ...] = ("mesa",)
    can_cast_magic: bool = False

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )

    @property
    def species_id(self) -> str:
        return "mummy"

    @property
    def name(self) -> str:
        return "Mummy"

    @property
    def max_hp(self) -> int:
        return 14

    @property
    def move_speed(self) -> float:
        base = 1.45
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.65

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 1.95

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.55

    @property
    def collision_radius(self) -> float:
        return 0.46
