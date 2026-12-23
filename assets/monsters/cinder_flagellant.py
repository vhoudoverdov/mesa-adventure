"""Cinder-Bell Flagellant monster definition (frenzied comet-touched Cinderstead Humanoid)."""
from __future__ import annotations

import math

from assets.magic import AdeptFireball, MagicProjectile, SpellSlot
from assets.monsters.base import Humanoid


class CinderFlagellant(Humanoid):
    """Tattered, ash-daubed Cinderstead zealot driven mad by the green comet, swinging a heavy
    wyrdstone-crusted bell-censer through the crater ruins.
    """

    native_biomes: tuple[str, ...] = ("cinderstead",)
    can_cast_magic: bool = True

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
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )
        # Two Fireballs to open with, then the bell-censer
        self.fireball_slot: SpellSlot = SpellSlot(AdeptFireball(), max_uses=2, recharge_seconds=None)

    def try_cast_spell(
        self,
        dt: float,
        player_x: float,
        player_y: float,
        player_z: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        slot = self.fireball_slot
        slot.tick(dt)
        if not self.alive or not player_alive or not self.engaged or not slot.can_cast:
            return []
        dist = math.hypot(player_x - self.x, player_z - self.z)
        # Only lobbed from a distance: up close the censer does the work (and the burst would catch the zealot).
        if dist <= self.attack_range + 1.0 or dist > slot.attack.cast_range:
            return []
        projs = slot.try_cast(
            owner_id=self.id,
            owner_name=self.name,
            origin=(self.x, self.y + 1.3, self.z),
            target=(player_x, player_y + 1.0, player_z),
            rng=self._rng,
        )
        if projs:
            self.attack_swing_timer = 0.42
        return projs

    @property
    def species_id(self) -> str:
        return "cinder_flagellant"

    @property
    def name(self) -> str:
        return "Cinder-Bell Flagellant"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        return 2.75 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.15

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 2.55

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.30

    @property
    def collision_radius(self) -> float:
        return 0.44
