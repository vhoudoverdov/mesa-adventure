"""Crownwatch Escort Guard monster definition (royal-blue armored wagon guard in Dark Forest)."""
from __future__ import annotations

from assets.monsters.base import Humanoid
from assets.weapons import Shield, ShortSword, Weapon


class CrownwatchGuard(Humanoid):
    """Armored royal-blue Crownwatch Escort stationed by the Royal Forest Road wagon.
    Peaceful toward travelers unless provoked or the Royal Wagon's Brown Horses are attacked.
    """

    native_biomes: tuple[str, ...] = ("dark_forest", "crownwatch")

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
        self.shield: Shield = shield or Shield(id="crownwatch_kite_shield", name="Crownwatch Kite Shield", block_reduction=1)

    @property
    def species_id(self) -> str:
        return "crownwatch_guard"

    @property
    def name(self) -> str:
        return "Crownwatch Escort"

    @property
    def max_hp(self) -> int:
        return 15

    @property
    def move_speed(self) -> float:
        return 2.85 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.05

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def attack_range(self) -> float:
        return 2.35

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng) + 1

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.46

    @property
    def has_shield_equipped(self) -> bool:
        return self.shield is not None and self.shield.block_reduction > 0

    @property
    def block_dexterity(self) -> int:
        return 11

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """A raised kite shield may block a frontal blow (Dexterity roll) and soften it (minimum 1 damage)."""
        effective_dmg = max(1, int(amount))
        self.last_blocked = False
        if self.shield.block_reduction > 0 and self.try_block(from_x, from_z):
            effective_dmg = max(1, effective_dmg - self.shield.block_reduction)
            self.last_blocked = True
            knockback *= 0.80
        return super().take_damage(effective_dmg, from_x, from_z, knockback=knockback)
