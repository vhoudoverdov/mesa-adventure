"""Orc monster definition (Obsidian Caldera solitary armored Beast wielding a Large Sword)."""
from __future__ import annotations

from assets.monsters.base import Beast
from assets.weapons import GreatSword, Weapon


class Orc(Beast):
    """Tall, broad-shouldered dark-green Caldera warrior clad in forged iron armor with glowing red eyes and a large sword.

    Always aggressive and patrols the Obsidian Caldera alone.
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
        # Orcs are always aggressive solitary warriors regardless of caller argument
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.weapon: Weapon = weapon or GreatSword()

    @property
    def species_id(self) -> str:
        return "orc"

    @property
    def name(self) -> str:
        return "Orc"

    @property
    def max_hp(self) -> int:
        return 15

    @property
    def move_speed(self) -> float:
        return 2.65 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.10

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def attack_range(self) -> float:
        return 2.65

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng)

    @property
    def attack_cooldown(self) -> float:
        return 1.55

    @property
    def collision_radius(self) -> float:
        return 0.56
