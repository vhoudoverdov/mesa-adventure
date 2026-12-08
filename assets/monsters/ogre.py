"""Ogre monster definition (towering Humanoid brute in Petrified Badlands wielding a Huge Club)."""
from __future__ import annotations

from assets.monsters.base import Humanoid
from assets.weapons import HugeClub, Weapon


class Ogre(Humanoid):
    """Towering, beige-skinned Petrified Badlands brute (~2x Orc height) with half-closed white eyes,
    forged armor, a crimson mohawk, and a Huge Club. Can be enraged by an Ogre Mage's Strength Buff.
    """

    native_biomes: tuple[str, ...] = ("badlands",)
    ENRAGED_DAMAGE_BONUS: int = 3
    ENRAGED_SPEED_MULT: float = 1.40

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
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.weapon: Weapon = weapon or HugeClub()
        self.enraged_timer: float = 0.0

    @property
    def is_enraged(self) -> bool:
        return self.enraged_timer > 0.0

    def apply_enrage(
        self,
        duration: float = 9.0,
        damage_bonus: int = 2,
        speed_multiplier: float = 1.35,
    ) -> None:
        """Apply Adept's/Archmage's Enrage, increasing damage and movement speed."""
        self.enraged_timer = max(self.enraged_timer, float(duration))
        super().apply_enrage(
            duration=duration,
            damage_bonus=damage_bonus,
            speed_multiplier=speed_multiplier,
        )

    @property
    def species_id(self) -> str:
        return "ogre"

    @property
    def name(self) -> str:
        return "Ogre"

    @property
    def max_hp(self) -> int:
        return 28

    @property
    def move_speed(self) -> float:
        base = 2.45
        return base * self.ENRAGED_SPEED_MULT if self.is_enraged else base

    @property
    def wander_speed(self) -> float:
        return 1.05

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def attack_range(self) -> float:
        return 3.35

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng) + (self.ENRAGED_DAMAGE_BONUS if self.is_enraged else 0)

    @property
    def attack_cooldown(self) -> float:
        return 1.35 if self.is_enraged else 1.75

    @property
    def collision_radius(self) -> float:
        return 0.92

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        if self.enraged_timer > 0.0:
            self.enraged_timer = max(0.0, self.enraged_timer - min(dt, 0.05))
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
