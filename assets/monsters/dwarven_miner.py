"""Dwarven Miner monster definition (Humanoid, passive mountain miner wielding a Pickaxe)."""
from __future__ import annotations

from assets.monsters.base import Humanoid
from assets.weapons import Pickaxe, Weapon


class DwarvenMiner(Humanoid):
    """Stout, bearded dwarven miner inhabiting the southwest mountain range, carrying a Pickaxe.

    Passive by default unless provoked; inherits `Humanoid` taxonomy defaults.
    """

    native_biomes: tuple[str, ...] = ("dwarven",)

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        weapon: Weapon | None = None,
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
        self.weapon: Weapon = weapon or Pickaxe()

    @property
    def species_id(self) -> str:
        return "dwarven_miner"

    @property
    def name(self) -> str:
        return "Dwarven Miner"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        return 2.45

    @property
    def wander_speed(self) -> float:
        return 1.05

    @property
    def sight_range(self) -> float:
        return 10.0

    @property
    def attack_range(self) -> float:
        return 2.2

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng)

    @property
    def attack_cooldown(self) -> float:
        return 1.35

    @property
    def collision_radius(self) -> float:
        return 0.46
