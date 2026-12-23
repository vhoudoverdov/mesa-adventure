"""Wyrd-Rat critter definition (1 HP passive glowing-eyed Cinderstead sewer rat)."""
from __future__ import annotations

from assets.monsters.base import Critter, Monster


class WyrdRat(Critter):
    """Skittish 1 HP comet-touched sewer rat with eerie green eyes scurrying among Cinderstead rubble."""

    native_biomes: tuple[str, ...] = ("cinderstead",)
    indoor_allowed: bool = True
    never_engages: bool = True
    can_cast_magic: bool = False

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
        self._sense_timer: float = self._rng.uniform(0.05, 0.45)

    @property
    def species_id(self) -> str:
        return "wyrd_rat"

    @property
    def name(self) -> str:
        return "Wyrd-Rat"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 2.85 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.35

    @property
    def collision_radius(self) -> float:
        return 0.18

    def sense_activity(self, dt: float, px: float, pz: float, monsters: list[Monster]) -> bool:
        """Low-tick (~2 Hz) emergence check: dart away from nearby players or active combat."""
        if not self.alive or self.removed:
            return False
        self._sense_timer -= min(dt, 0.05)
        if self._sense_timer > 0.0:
            return False
        self._sense_timer = 0.48
        dp2 = (px - self.x) ** 2 + (pz - self.z) ** 2
        if dp2 < 4.5 * 4.5:
            self._flee_from_x = px
            self._flee_from_z = pz
            self.flee_timer = max(self.flee_timer, 1.30)
            return True
        return False
