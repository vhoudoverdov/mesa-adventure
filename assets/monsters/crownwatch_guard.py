"""Crownwatch Escort Guard monster definition (royal-blue armored wagon guard in Dark Forest)."""
from __future__ import annotations

from assets.monsters.base import Humanoid
from assets.weapons import ShortSword, Weapon


class CrownwatchGuard(Humanoid):
    """Armored royal-blue Crownwatch Escort stationed by the Royal Forest Road wagon.
    Peaceful toward travelers unless provoked or the Royal Wagon's Brown Horses are attacked.
    """

    native_biomes: tuple[str, ...] = ("dark_forest", "crownwatch")

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        weapon: Weapon | None = None,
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
        self.weapon: Weapon = weapon or ShortSword()

    @property
    def species_id(self) -> str:
        return "crownwatch_guard"

    @property
    def name(self) -> str:
        return "Crownwatch Escort"

    @property
    def max_hp(self) -> int:
        return 15

    @property
    def move_speed(self) -> float:
        return 2.85

    @property
    def wander_speed(self) -> float:
        return 1.05

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def attack_range(self) -> float:
        return 2.35

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng) + 1

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.46
