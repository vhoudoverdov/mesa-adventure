"""Pirate monster definition (always-aggressive Humanoid buccaneer with peg leg, varied shoulder parrot, and Cutlass)."""
from __future__ import annotations

from assets.monsters.base import Humanoid
from assets.weapons import Cutlass, Weapon


# Vibrant shoulder-parrot color palettes: (name, body_rgb, wing_rgb)
PARROT_PALETTES: tuple[tuple[str, tuple[int, int, int], tuple[int, int, int]], ...] = (
    ("Scarlet", (232, 48, 44), (246, 204, 52)),
    ("Emerald", (48, 196, 86), (244, 214, 62)),
    ("Cobalt", (48, 128, 242), (82, 224, 242)),
    ("Gold", (248, 196, 42), (242, 102, 42)),
    ("Violet", (184, 78, 236), (68, 226, 204)),
)


class Pirate(Humanoid):
    """Always-aggressive buccaneer haunting Smuggler's Grotto with a wooden peg leg,
    a colorful shoulder parrot, a tricorn hat, and a curved Cutlass.
    """

    native_biomes: tuple[str, ...] = ("coast",)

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
        # Pirates are always aggressive raiders regardless of caller argument
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.weapon: Weapon = weapon or Cutlass()
        pal = PARROT_PALETTES[abs(seed) % len(PARROT_PALETTES)]
        self.bird_color_name: str = pal[0]
        self.bird_body_rgb: tuple[int, int, int] = pal[1]
        self.bird_wing_rgb: tuple[int, int, int] = pal[2]

    @property
    def species_id(self) -> str:
        return "pirate"

    @property
    def name(self) -> str:
        return "Pirate"

    @property
    def max_hp(self) -> int:
        return 11

    @property
    def move_speed(self) -> float:
        return 2.95 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.25

    @property
    def sight_range(self) -> float:
        return 12.0

    @property
    def attack_range(self) -> float:
        return 2.35

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng)

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.44
