"""Cinder-Bell Flagellant monster definition (frenzied comet-touched Cinderstead Humanoid)."""
from __future__ import annotations

from assets.monsters.base import Humanoid


class CinderFlagellant(Humanoid):
    """Tattered, ash-daubed Cinderstead zealot driven mad by the green comet, swinging a heavy
    wyrdstone-crusted bell-censer through the crater ruins.
    """

    native_biomes: tuple[str, ...] = ("cinderstead",)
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
        return "cinder_flagellant"

    @property
    def name(self) -> str:
        return "Cinder-Bell Flagellant"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        return 2.75 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.15

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 2.55

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.30

    @property
    def collision_radius(self) -> float:
        return 0.44
