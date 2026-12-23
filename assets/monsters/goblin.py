"""Goblin monster definition (Obsidian Caldera pack-hunting Beast wielding a Small Club)."""
from __future__ import annotations

from assets.monsters.base import Beast
from assets.weapons import SmallClub, Weapon


class Goblin(Beast):
    """Scrappy, green-skinned Caldera raider with long pointed ears, red eyes, shabby cloth rags, and a small club.

    Always aggressive and typically hunts in packs of three across the Obsidian Caldera.
    """

    native_biomes: tuple[str, ...] = ("caldera",)

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
        weapon: Weapon | None = None,
    ) -> None:
        # Goblins are always aggressive raiders regardless of caller argument
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.weapon: Weapon = weapon or SmallClub()

    @property
    def species_id(self) -> str:
        return "goblin"

    @property
    def name(self) -> str:
        return "Goblin"

    @property
    def max_hp(self) -> int:
        return 6

    @property
    def move_speed(self) -> float:
        return 3.25 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.45

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def attack_range(self) -> float:
        return 1.95

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng)

    @property
    def attack_cooldown(self) -> float:
        return 1.15

    @property
    def collision_radius(self) -> float:
        return 0.38
