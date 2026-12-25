"""Scavenger: the hyena-like pack hunter of the Ember Savannah.

One that spots prey brings the rest of its pack, and they come in from different sides.
"""
from __future__ import annotations

import math

from assets.monsters.base import Beast, Monster


class Scavenger(Beast):
    """Pack-hunting giant hyena. Stats come from the level budget for its taxonomy entry (`core.leveling`)."""

    native_biomes: tuple[str, ...] = ("savannah",)
    overhead_fx_height: float = 2.8
    PACK_CALL_RANGE: float = 16.0
    PACK_JOIN_RANGE: float = 24.0  # how close the prey must be for a called packmate to answer
    FLANK_RADIUS: float = 3.2
    FLANK_FROM: float = 6.0  # further out than this it runs for its flank, closer it rushes in

    def __init__(self, monster_id: str, x: float, z: float, y: float = 0.0, temperament: str = "aggressive",
                 facing_deg: float = 0.0, seed: int = 0) -> None:
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self._flank_angle: float = self._rng.uniform(0.0, math.tau)
        self._prey_alive: bool = True

    @property
    def species_id(self) -> str:
        return "scavenger"

    @property
    def name(self) -> str:
        return "Scavenger"

    @property
    def move_speed(self) -> float:
        return 4.3 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.5

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 36.0

    @property
    def attack_range(self) -> float:
        return 2.4

    @property
    def attack_cooldown(self) -> float:
        return 1.4

    @property
    def collision_radius(self) -> float:
        return 0.75

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        self._prey_alive = player_alive
        if self.engaged and player_alive and math.hypot(px - self.x, pz - self.z) > self.FLANK_FROM:
            px += math.sin(self._flank_angle) * self.FLANK_RADIUS
            pz += math.cos(self._flank_angle) * self.FLANK_RADIUS
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)

    def sense_activity(self, dt: float, px: float, pz: float, monsters: list[Monster]) -> None:
        """Answer the call of an engaged packmate."""
        if self.engaged or not self.alive or not self._prey_alive or self.flee_timer > 0.0 or self.is_stopped:
            return
        if math.hypot(px - self.x, pz - self.z) > self.PACK_JOIN_RANGE:
            return
        self.engaged = any(
            m is not self and m.species_id == self.species_id and m.alive and m.engaged
            and m.is_player_ally == self.is_player_ally
            and math.hypot(m.x - self.x, m.z - self.z) <= self.PACK_CALL_RANGE
            for m in monsters
        )
