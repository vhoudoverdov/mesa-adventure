"""Lantern Turtle — peaceful moss-shelled marsh turtle carrying a glowing lantern crest in Lantern Fen."""
from __future__ import annotations

from assets.monsters.base import Critter


class LanternTurtle(Critter):
    """Rare, passive marsh turtle inhabiting Lantern Fen's lily-pad hummocks.
    Its mossy domed shell bears a warm bioluminescent lantern-fungus crest."""

    native_biomes: tuple[str, ...] = ("fen",)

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
        return "lantern_turtle"

    @property
    def name(self) -> str:
        return "Lantern Turtle"

    @property
    def max_hp(self) -> int:
        return 6

    @property
    def move_speed(self) -> float:
        return 0.85 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.45

    @property
    def collision_radius(self) -> float:
        return 0.42
