"""Echo Shade monster definition (uncanny space-doppelganger Fiend haunting the Astral Realm)."""
from __future__ import annotations

from assets.monsters.base import Fiend


class EchoShade(Fiend):
    """Double-bodied semi-translucent void doppelganger haunting the Astral Realm.
    Stalks explorers in eerie silence with an out-of-phase afterimage and has a very high
    chance (70%) to phase right through physical weapon strikes.
    """

    native_biomes: tuple[str, ...] = ("hollow",)
    can_cast_magic: bool = False
    physical_phase_chance: float = 0.70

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

    @property
    def species_id(self) -> str:
        return "echo_shade"

    @property
    def name(self) -> str:
        return "Echo Shade"

    @property
    def max_hp(self) -> int:
        return 4

    @property
    def move_speed(self) -> float:
        return 2.85 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.15

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 25.0

    @property
    def attack_range(self) -> float:
        return 2.05

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.42
