"""Horse base class & Brown Horse (Dark Forest bay mare) Beast definitions.

Designed for easy future variants (e.g. WhiteHorse, BlackStallion, Palomino) by
subclassing `Horse` and overriding `species_id`, `name`, `native_biomes`, and coat
colors in `assets.monsters.visuals`.
"""
from __future__ import annotations

from assets.monsters.base import Beast


# Natural equine coat & mane/tail visual variance palettes (no separate Monster subclasses needed!).
# Each entry maps variant_id -> (coat_main, coat_dark, coat_light, stocking, mane_tail, muzzle).
HORSE_COAT_PALETTES: dict[
    str,
    tuple[
        tuple[int, int, int],
        tuple[int, int, int],
        tuple[int, int, int],
        tuple[int, int, int],
        tuple[int, int, int],
        tuple[int, int, int],
    ],
] = {
    "bay":         ((118, 68, 38),   (82, 44, 24),   (142, 86, 48),  (28, 24, 22),   (22, 18, 18),   (62, 38, 28)),
    "light":       ((174, 128, 82),  (134, 92, 54),  (198, 154, 104), (38, 30, 24),  (30, 22, 18),   (96, 68, 48)),
    "palomino":    ((164, 114, 68),  (126, 82, 46),  (190, 140, 88), (118, 84, 54),  (236, 224, 198), (112, 78, 52)),
    "chestnut":    ((154, 72, 40),   (116, 50, 26),  (182, 94, 54),  (110, 52, 30),  (192, 124, 68), (94, 48, 32)),
    "dapple_gray": ((178, 184, 194), (138, 144, 156), (206, 212, 220), (102, 108, 120), (64, 68, 78), (112, 116, 126)),
    "black":       ((36, 34, 40),    (22, 20, 26),   (56, 54, 62),   (20, 18, 22),   (16, 16, 20),   (44, 42, 48)),
    "cream":       ((232, 226, 214), (198, 190, 176), (246, 242, 234), (186, 178, 166), (210, 202, 188), (162, 150, 140)),
}
HORSE_COAT_VARIANTS: tuple[str, ...] = tuple(HORSE_COAT_PALETTES.keys())


class Horse(Beast):
    """Graceful quadruped Beast that grazes peacefully near trails and camps unless provoked."""

    native_biomes: tuple[str, ...] = ("dark_forest",)

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        coat_variant: str | None = None,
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
        if coat_variant and coat_variant in HORSE_COAT_PALETTES:
            self.coat_variant: str = coat_variant
        else:
            self.coat_variant = HORSE_COAT_VARIANTS[abs(int(seed)) % len(HORSE_COAT_VARIANTS)]

    @property
    def species_id(self) -> str:
        return "horse"

    @property
    def name(self) -> str:
        return "Horse"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        return 3.15 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.10

    @property
    def sight_range(self) -> float:
        return 9.5

    @property
    def attack_range(self) -> float:
        return 2.05

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.56


class BrownHorse(Horse):
    """Warm bay-brown mare with dark black mane, tail, lower stockings, and black eyes patrolling near the Royal Forest Road wagon in Dark Forest."""

    native_biomes: tuple[str, ...] = ("dark_forest",)

    @property
    def species_id(self) -> str:
        return "brown_horse"

    @property
    def name(self) -> str:
        return "Brown Horse"
