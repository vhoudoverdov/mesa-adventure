"""Zombie Dwarf monster definition (Undead, always-aggressive undead miner wielding a Pickaxe)."""
from __future__ import annotations

from assets.monsters.base import Undead
from assets.weapons import Pickaxe, Weapon


class ZombieDwarf(Undead):
    """Decayed, blue-skinned undead dwarven miner haunting the depths of the Echoing Caverns, relentlessly swinging a rusted Pickaxe."""

    native_biomes: tuple[str, ...] = ("echoing_caverns",)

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
        # Always aggressive regardless of caller argument
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.weapon: Weapon = weapon or Pickaxe()

    @property
    def species_id(self) -> str:
        return "zombie_dwarf"

    @property
    def name(self) -> str:
        return "Zombie Dwarf"

    @property
    def max_hp(self) -> int:
        return 11

    @property
    def move_speed(self) -> float:
        return 2.65 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.15

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def attack_range(self) -> float:
        return 2.25

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng)

    @property
    def attack_cooldown(self) -> float:
        return 1.30

    @property
    def collision_radius(self) -> float:
        return 0.46
