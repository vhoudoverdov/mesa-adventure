"""Magma monster definition (lava-red Ooze with yellow-orange eyes casting Adept's Fireball x5)."""
from __future__ import annotations

import math

from assets.magic import AdeptFireball, MagicProjectile, SpellSlot
from assets.monsters.base import Ooze


class Magma(Ooze):
    """Squat molten Ooze of the Obsidian Caldera: a red lava body veined with orange light under a
    half-cooled cap. Hurls Adept's Fireball (5 casts) from range and scalds with its maw up close.
    """

    native_biomes: tuple[str, ...] = ("caldera",)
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
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.fireball_slot: SpellSlot = SpellSlot(AdeptFireball(), max_uses=5, recharge_seconds=None)

    def try_cast_spell(
        self,
        dt: float,
        player_x: float,
        player_y: float,
        player_z: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        slot = self.fireball_slot
        slot.tick(min(dt, 0.05))
        if not self.alive or not player_alive or not self.engaged or not slot.can_cast:
            return []
        dist = math.hypot(player_x - self.x, player_z - self.z)
        # Only lobbed from a distance: up close the maw does the work (and the burst would catch the ooze).
        if dist <= self.attack_range + 1.0 or dist > slot.attack.cast_range:
            return []
        projs = slot.try_cast(
            owner_id=self.id,
            owner_name=self.name,
            origin=(self.x, self.y + 0.7, self.z),
            target=(player_x, player_y + 1.0, player_z),
            rng=self._rng,
        )
        if projs:
            self.attack_swing_timer = 0.30
        return projs

    @property
    def species_id(self) -> str:
        return "magma"

    @property
    def name(self) -> str:
        return "Magma"

    @property
    def max_hp(self) -> int:
        return 14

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
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.55

    @property
    def collision_radius(self) -> float:
        return 0.44
