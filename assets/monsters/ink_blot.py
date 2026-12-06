"""Ink Blot monster definition (jet-black squat Ooze with stark white melted eyes sliding across the Astral Realm)."""
from __future__ import annotations

from assets.monsters.base import Ooze


class InkBlot(Ooze):
    """Jet-black gelatinous Ooze with stark white melted eyes that slides slowly across metallic decks.
    Attacks by scooping upward with a dark inky maw; spellcasting reserved for a future update.
    """

    native_biomes: tuple[str, ...] = ("hollow",)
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

    @property
    def species_id(self) -> str:
        return "ink_blot"

    @property
    def name(self) -> str:
        return "Ink Blot"

    @property
    def max_hp(self) -> int:
        return 9

    @property
    def move_speed(self) -> float:
        base = 1.40
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.65

    @property
    def sight_range(self) -> float:
        return 12.0

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.50

    @property
    def collision_radius(self) -> float:
        return 0.44
