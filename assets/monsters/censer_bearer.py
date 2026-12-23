"""Censer-Bearer monster definition (hooded Forsaken Chapel Humanoid swinging a chained brass censer flail)."""
from __future__ import annotations

from assets.monsters.base import Humanoid


class CenserBearer(Humanoid):
    """Hooded charcoal-and-crimson Humanoid cultist swinging a smoking chained brass censer like a heavy flail.
    Sturdy melee guardian of the Forsaken Chapel who pairs with Hierophants and Acolytes.
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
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
        return "censer_bearer"

    @property
    def name(self) -> str:
        return "Censer-Bearer"

    @property
    def max_hp(self) -> int:
        return 13

    @property
    def move_speed(self) -> float:
        return 2.50 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.00

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 2.65

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.46
