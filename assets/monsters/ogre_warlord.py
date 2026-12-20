"""Ogre Warlord: the weekly Petrified Badlands world boss (see `core/world_events.py`).

A far bigger, bone-garbed cousin of the Ogre ("evil Flintstones"): bone necklace, skull pauldrons, a
bone-spiked war club and a mane of bone-white hair. It is never placed by `WorldData`; the world-event sim
spawns it on announcement and removes it when it is slain or its lingering timer runs out.
"""
from __future__ import annotations

from assets.monsters.ogre import Ogre
from assets.weapons import HugeClub, Weapon


class OgreWarlord(Ogre):
    """Level ~37 boss-rank Ogre. Inherits Ogre's enrage hooks; hits far harder and has a much deeper HP pool."""

    native_biomes: tuple[str, ...] = ("badlands",)
    ENRAGED_DAMAGE_BONUS: int = 6
    ENRAGED_SPEED_MULT: float = 1.25
    WORLD_BOSS: bool = True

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
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
            weapon=weapon or HugeClub(),
        )

    @property
    def species_id(self) -> str:
        return "ogre_warlord"

    @property
    def name(self) -> str:
        return "Ogre Warlord"

    @property
    def max_hp(self) -> int:
        return 220

    @property
    def move_speed(self) -> float:
        base = 2.6
        return base * self.ENRAGED_SPEED_MULT if self.is_enraged else base

    @property
    def wander_speed(self) -> float:
        return 0.9

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 30.0

    @property
    def attack_range(self) -> float:
        return 3.3

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng) + 8 + (self.ENRAGED_DAMAGE_BONUS if self.is_enraged else 0)

    @property
    def attack_cooldown(self) -> float:
        return 1.5 if self.is_enraged else 1.9

    @property
    def collision_radius(self) -> float:
        return 0.86
