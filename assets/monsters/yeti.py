"""Yeti Stalker monster definition (rare, gargoyle-sized woolly Alpine Peaks melee brute)."""
from __future__ import annotations

from assets.monsters.base import Beast


class Yeti(Beast):
    """Rare, towering woolly white-and-slate Alpine brute roughly the size of a Chapel Guardian.
    Always aggressive and wields no weapon: crushing melee strikes, plus a couple of Frost Bursts from
    `assets/monsters/loadouts.py`.
    """

    native_biomes: tuple[str, ...] = ("alpine",)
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
        # The Yeti Stalker is always aggressive regardless of caller argument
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
        return "yeti"

    @property
    def name(self) -> str:
        return "Yeti Stalker"

    @property
    def max_hp(self) -> int:
        return 24

    @property
    def move_speed(self) -> float:
        return 2.45 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.90

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def leash_range(self) -> float:
        return 25.0

    @property
    def attack_range(self) -> float:
        return 2.35

    @property
    def attack_damage(self) -> int:
        return 5

    @property
    def attack_cooldown(self) -> float:
        return 1.60

    @property
    def collision_radius(self) -> float:
        return 0.62
