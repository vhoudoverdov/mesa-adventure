"""Wyrd-Hound monster definition (gaunt comet-mutated Cinderstead pack Beast)."""
from __future__ import annotations

from assets.monsters.base import Beast


class WyrdHound(Beast):
    """Gaunt, ash-pelted stray hound with glowing green Wyrdstone spines erupting along its ridge.
    Hunts in restless pairs through the shattered lanes of Cinderstead.
    """

    native_biomes: tuple[str, ...] = ("cinderstead",)
    indoor_allowed: bool = False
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
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )

    @property
    def species_id(self) -> str:
        return "wyrd_hound"

    @property
    def name(self) -> str:
        return "Wyrd-Hound"

    @property
    def max_hp(self) -> int:
        return 10

    @property
    def move_speed(self) -> float:
        return 3.45 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.50

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 1.90

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.05

    @property
    def collision_radius(self) -> float:
        return 0.42
