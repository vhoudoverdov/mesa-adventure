"""Forestman monster definition (classic Sherwood-inspired green-hooded Dark Forest outlaw/scout)."""
from __future__ import annotations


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
    def has_shield_equipped(self) -> bool:
        return self.shield is not None and self.shield.block_reduction > 0

    @property
    def block_dexterity(self) -> int:
        return 12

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
        return 3.10 * self.enrage_factor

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
        """While the shield is raised, it may block a frontal blow (Dexterity roll) and soften it (min 1 damage)."""
        effective_dmg = max(1, int(amount))
        if self.shield.block_reduction > 0 and self.try_block(from_x, from_z):
            effective_dmg = max(1, effective_dmg - self.shield.block_reduction)
            self.last_blocked = True
        else:
            self.last_blocked = False
        return super().take_damage(effective_dmg, from_x, from_z, knockback=knockback * 0.80)
