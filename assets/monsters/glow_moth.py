"""Glow-Moth critter definition (Critter, bioluminescent Mushroom Hollow wildlife)."""
from __future__ import annotations

from assets.monsters.base import Critter


class GlowMoth(Critter):
    """Luminous floating orb drifting softly between the giant bioluminescent toadstools of Mushroom Hollow."""

    native_biomes: tuple[str, ...] = ("hollow",)
    floats: bool = True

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
        self.hover_height: float = 1.25 + (abs(int(seed * 5)) % 4) * 0.18
        self.is_violet: bool = (abs(int(seed)) % 2) == 1

    @property
    def species_id(self) -> str:
        return "glow_moth"

    @property
    def name(self) -> str:
        return "Will-o'-Wisp"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 1.95 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.35

    @property
    def collision_radius(self) -> float:
        return 0.18
