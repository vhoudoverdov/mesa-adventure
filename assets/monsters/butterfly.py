"""Butterfly critter definition (Critter, colorful Golden Prairie wildlife that never engages)."""
from __future__ import annotations

from assets.monsters.base import Critter

# Vibrant multi-color wing palettes: (primary_rgb, accent_rgb)
BUTTERFLY_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((248, 138, 36), (255, 224, 96)),   # Monarch Orange
    ((74, 186, 255), (178, 236, 255)),  # Sky-Blue Morpho
    ((248, 214, 58), (255, 246, 176)),  # Golden Swallowtail
    ((204, 118, 246), (244, 196, 255)), # Lavender Painted Lady
    ((246, 104, 146), (255, 206, 218)), # Prairie Rose
)


class Butterfly(Critter):
    """Colorful fluttering Golden Prairie butterfly drifting lazily over sunlit wildflowers."""

    native_biomes: tuple[str, ...] = ("prairie",)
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
        self.color_index: int = abs(int(seed)) % len(BUTTERFLY_PALETTES)
        self.hover_height: float = 0.92 + (abs(int(seed * 7)) % 5) * 0.14

    @property
    def wing_colors(self) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
        return BUTTERFLY_PALETTES[self.color_index]

    @property
    def species_id(self) -> str:
        return "butterfly"

    @property
    def name(self) -> str:
        return "Butterfly"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 2.0 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.16
