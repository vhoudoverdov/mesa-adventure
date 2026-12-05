"""Horse base class & Brown Horse (Dark Forest bay mare) Beast definitions.

Designed for easy future variants (e.g. WhiteHorse, BlackStallion, Palomino) by
subclassing `Horse` and overriding `species_id`, `name`, `native_biomes`, and coat
colors in `assets.monsters.visuals`.
"""
from __future__ import annotations

from assets.monsters.base import Beast


class Horse(Beast):
    """Graceful quadruped Beast that grazes peacefully near trails and camps unless provoked."""

    native_biomes: tuple[str, ...] = ("dark_forest",)

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        coat_variant: str = "bay",
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )
        self.coat_variant: str = coat_variant

    @property
    def species_id(self) -> str:
        return "horse"

    @property
    def name(self) -> str:
        return "Horse"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        return 3.15

    @property
    def wander_speed(self) -> float:
        return 1.10

    @property
    def sight_range(self) -> float:
        return 9.5

    @property
    def attack_range(self) -> float:
        return 2.05

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.56


class BrownHorse(Horse):
    """Warm bay-brown mare with dark black mane, tail, lower stockings, and black eyes patrolling near the Royal Forest Road wagon in Dark Forest."""

    native_biomes: tuple[str, ...] = ("dark_forest",)

    @property
    def species_id(self) -> str:
        return "brown_horse"

    @property
    def name(self) -> str:
        return "Brown Horse"
