"""Petrified Golem monster definition (towering sandstone-and-amber colossus guarding The Ossuary)."""
from __future__ import annotations

from assets.monsters.base import Humanoid


class PetrifiedGolem(Humanoid):
    """Towering, slow, heavily armored colossus fused from petrified badlands sandstone,
    ancient fossilized wood, and glowing golden-amber resin veins inside The Ossuary.
    """

    native_biomes: tuple[str, ...] = ("badlands",)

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
        return "petrified_golem"

    @property
    def name(self) -> str:
        return "Petrified Golem"

    @property
    def max_hp(self) -> int:
        return 28

    @property
    def move_speed(self) -> float:
        base = 1.75
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.65

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def attack_range(self) -> float:
        return 2.75

    @property
    def attack_damage(self) -> int:
        return 6

    @property
    def attack_cooldown(self) -> float:
        return 1.75

    @property
    def collision_radius(self) -> float:
        return 0.78
