"""Bear monster definition (passive Taiga forest Beast)."""
from __future__ import annotations

from assets.monsters.base import Beast


class Bear(Beast):
    """Large, sturdy Boreal Taiga bear—peaceful as it roams the pines, but fierce with heavy paw swipes if provoked."""

    native_biomes: tuple[str, ...] = ("taiga",)

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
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
        return "bear"

    @property
    def name(self) -> str:
        return "Bear"

    @property
    def max_hp(self) -> int:
        return 14

    @property
    def move_speed(self) -> float:
        return 2.45 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.05

    @property
    def sight_range(self) -> float:
        return 10.0

    @property
    def attack_range(self) -> float:
        return 2.15

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.60

    @property
    def collision_radius(self) -> float:
        return 0.62
