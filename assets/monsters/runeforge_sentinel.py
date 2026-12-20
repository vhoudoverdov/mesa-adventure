"""Runeforge Sentinel monster definition (Dwarven bronze-and-basalt automaton guarding Echoing Caverns)."""
from __future__ import annotations

from assets.monsters.base import Humanoid


class RuneforgeSentinel(Humanoid):
    """Ancient Dwarven bronze-and-basalt automaton awakened in the Sunken Runeforge Hold
    beneath Ironpeak. Wields an integral Runic War-Hammer and ignites a surging Runic
    Furnace Overdrive (self-enrage) when battered to half health.
    """

    native_biomes: tuple[str, ...] = ("dwarven",)
    OVERDRIVE_DAMAGE_BONUS: int = 2
    OVERDRIVE_SPEED_MULT: float = 1.30
    OVERDRIVE_DURATION: float = 10.0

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
        self._overdrive_triggered: bool = False

    @property
    def species_id(self) -> str:
        return "runeforge_sentinel"

    @property
    def name(self) -> str:
        return "Runeforge Sentinel"

    @property
    def max_hp(self) -> int:
        return 20

    @property
    def move_speed(self) -> float:
        base = 2.05
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.75

    @property
    def sight_range(self) -> float:
        return 13.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 2.45

    @property
    def attack_damage(self) -> int:
        return 4

    @property
    def attack_cooldown(self) -> float:
        return 1.22 if self.is_enraged else 1.55

    @property
    def collision_radius(self) -> float:
        return 0.68

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        if (
            self.alive
            and not self._overdrive_triggered
            and self.hp <= max(1, self.max_hp // 2)
        ):
            self._overdrive_triggered = True
            self.apply_enrage(
                duration=self.OVERDRIVE_DURATION,
                damage_bonus=self.OVERDRIVE_DAMAGE_BONUS,
                speed_multiplier=self.OVERDRIVE_SPEED_MULT,
            )
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
