"""Chapel Guardian monster definition (Forsaken Chapel winged stone gargoyle Beast wielding a Great Axe)."""
from __future__ import annotations

from assets.monsters.base import Beast
from assets.weapons import GreatAxe, Weapon


class ChapelGuardian(Beast):
    """Towering gray-stone winged gargoyle guarding the Forsaken Chapel with a massive battle axe.
    Always aggressive, casts no spells, and can fight alongside other Chapel denizens but never
    spawns with another gargoyle in the same room.
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
    indoor_allowed: bool = True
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
        self.weapon: Weapon = GreatAxe()

    @property
    def species_id(self) -> str:
        return "chapel_guardian"

    @property
    def name(self) -> str:
        return "Chapel Guardian"

    @property
    def max_hp(self) -> int:
        return 20

    @property
    def move_speed(self) -> float:
        base = 2.05
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.85

    @property
    def sight_range(self) -> float:
        return 13.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 2.35

    @property
    def attack_damage(self) -> int:
        return 4

    @property
    def attack_cooldown(self) -> float:
        return 1.65

    @property
    def collision_radius(self) -> float:
        return 0.62
