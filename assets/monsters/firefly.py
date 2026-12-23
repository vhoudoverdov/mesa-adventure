"""Firefly critter definition (tiny blinking Lantern Fen marsh critter)."""
from __future__ import annotations

from assets.monsters.base import Critter


class Firefly(Critter):
    """Tiny glowing yellow Lantern Fen firefly that drifts above the marsh and blinks its light on and off."""

    native_biomes: tuple[str, ...] = ("fen",)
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
        self.hover_height: float = 0.95 + (abs(int(seed * 7)) % 5) * 0.22
        self.blink_period: float = 2.2 + (abs(int(seed * 11)) % 5) * 0.45
        self.blink_phase: float = (abs(int(seed * 19)) % 360) * 0.01745

    @property
    def species_id(self) -> str:
        return "firefly"

    @property
    def name(self) -> str:
        return "Firefly"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 1.25 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.85

    @property
    def collision_radius(self) -> float:
        return 0.14
