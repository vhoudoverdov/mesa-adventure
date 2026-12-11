"""Forestman monster definition (classic Sherwood-inspired green-hooded Dark Forest outlaw/scout)."""
from __future__ import annotations

import math

from assets.monsters.base import Humanoid, _wrap_deg
from assets.weapons import Shield, ShortSword, Weapon


class Forestman(Humanoid):
    """Nimble green-tunicked Dark Forest outlaw wearing a feathered woodland cap and quiver.
    Neutral by default unless provoked or a dusk Toll of the Greenwood is refused.
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)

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
        shield: Shield | None = None,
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
        self.weapon: Weapon = weapon or ShortSword()
        self.shield: Shield = shield or Shield(
            id="forestmans_shield",
            name="Forestman's Shield",
            block_reduction=1,
        )

    @property
    def species_id(self) -> str:
        return "forestman"

    @property
    def name(self) -> str:
        return "Forestman"

    @property
    def max_hp(self) -> int:
        return 12

    @property
    def move_speed(self) -> float:
        return 3.10

    @property
    def wander_speed(self) -> float:
        return 1.30

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def leash_range(self) -> float:
        return 28.0

    @property
    def attack_range(self) -> float:
        return 2.30

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng)

    @property
    def attack_cooldown(self) -> float:
        return 1.15

    @property
    def collision_radius(self) -> float:
        return 0.44

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """Use the Forestman's Shield to soften frontal blows (minimum 1 damage)."""
        effective_dmg = max(1, int(amount))
        if self.shield.block_reduction > 0:
            dx = from_x - self.x
            dz = from_z - self.z
            if math.hypot(dx, dz) > 1e-4:
                attacker_deg = math.degrees(math.atan2(dx, dz))
                if abs(_wrap_deg(attacker_deg - self.facing_deg)) <= 75.0:
                    effective_dmg = max(1, effective_dmg - self.shield.block_reduction)
        return super().take_damage(effective_dmg, from_x, from_z, knockback=knockback * 0.80)
