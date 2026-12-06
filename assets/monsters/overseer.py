"""Overseer monster definition (Astral Realm Fiend: triad of 3 smaller floating eyes sharing one health pool)."""
from __future__ import annotations

from assets.monsters.base import Fiend


class Overseer(Fiend):
    """Floating triad of three smaller eldritch eyeballs haunting the Astral Realm.
    All three eyes share a single health pool and hover tightly together: when the Overseer
    loses 1/3 of its HP one eye dies and the remaining two grow larger, and at 2/3 HP lost
    a second eye dies while the final eye swells larger still.
    """

    native_biomes: tuple[str, ...] = ("hollow",)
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
        return "overseer"

    @property
    def name(self) -> str:
        return "Overseer"

    @property
    def max_hp(self) -> int:
        return 15

    @property
    def move_speed(self) -> float:
        return 2.15

    @property
    def wander_speed(self) -> float:
        return 0.95

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 25.0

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
        return 0.72

    @property
    def active_eye_count(self) -> int:
        """Number of living eyes in the triad based on shared HP thresholds (3 -> 2 -> 1 -> 0)."""
        if not self.alive or self.hp <= 0:
            return 0
        if self.hp > (self.max_hp * 2) / 3.0:
            return 3
        if self.hp > self.max_hp / 3.0:
            return 2
        return 1

    @property
    def eye_scale(self) -> float:
        """Remaining eyes swell dramatically as companion eyes die (1.0 -> 1.42 -> 1.95)."""
        n = self.active_eye_count
        if n >= 3:
            return 1.0
        if n == 2:
            return 1.42
        if n == 1:
            return 1.95
        return 1.0
