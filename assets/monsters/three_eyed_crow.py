"""Three-Eyed Crow critter definition (1 HP passive comet-touched Cinderstead scavenger bird)."""
from __future__ import annotations

from assets.monsters.base import Critter


class ThreeEyedCrow(Critter):
    """Soot-black Cinderstead crow bearing a faintly glowing green third eye on its brow."""

    native_biomes: tuple[str, ...] = ("cinderstead",)
    indoor_allowed: bool = False
    never_engages: bool = True
    can_cast_magic: bool = False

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
            temperament="passive",
            facing_deg=facing_deg,
            seed=seed,
        )

    @property
    def species_id(self) -> str:
        return "three_eyed_crow"

    @property
    def name(self) -> str:
        return "Three-Eyed Crow"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 2.60 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.20

    @property
    def collision_radius(self) -> float:
        return 0.20
