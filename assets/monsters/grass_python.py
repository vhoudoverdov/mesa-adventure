"""Grass Python: the ambush snake of the Ember Savannah's tall grass.

It lies still and unmarked until prey comes close, then strikes and throws a coil round it, slowing it.
"""
from __future__ import annotations

import math

from assets.magic import SPELL_CATALOG
from assets.monsters.base import Beast


class GrassPython(Beast):
    """Lurking giant constrictor. Stats come from the level budget for its taxonomy entry (`core.leveling`)."""

    native_biomes: tuple[str, ...] = ("savannah",)
    overhead_fx_height: float = 2.6
    COIL_COOLDOWN: float = 11.0
    debuff_line: str = "The Grass Python throws a coil round you (-50% move speed)!"

    def __init__(self, monster_id: str, x: float, z: float, y: float = 0.0, temperament: str = "aggressive",
                 facing_deg: float = 0.0, seed: int = 0) -> None:
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.coil_cooldown_timer: float = 0.0
        self._coil_ready: bool = False

    @property
    def species_id(self) -> str:
        return "grass_python"

    @property
    def name(self) -> str:
        return "Grass Python"

    @property
    def is_lurking(self) -> bool:
        return self.alive and not self.engaged

    @property
    def move_speed(self) -> float:
        return 3.6 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.0  # it waits

    @property
    def sight_range(self) -> float:
        return 6.5

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 4.0  # the head reaches well ahead of the coils

    @property
    def attack_cooldown(self) -> float:
        return 2.0

    @property
    def collision_radius(self) -> float:
        return 1.1

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        self.coil_cooldown_timer = max(0.0, self.coil_cooldown_timer - min(dt, 0.05))
        damage = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if damage > 0 and self.coil_cooldown_timer <= 0.0:
            self._coil_ready = True
        return damage

    def try_cast_debuff(self, dt: float, px: float, pz: float, player_alive: bool = True) -> list:
        """The coil that follows a landed strike, as a slow on whoever it just caught."""
        if not self._coil_ready:
            return []
        self._coil_ready = False
        if not self.alive or not player_alive or math.hypot(px - self.x, pz - self.z) > self.attack_range + 0.6:
            return []
        self.coil_cooldown_timer = self.COIL_COOLDOWN
        return [SPELL_CATALOG["adept_slow"]]
