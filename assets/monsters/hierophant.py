"""Hierophant monster definition (upright black-and-gold Humanoid support caster carrying a yellow tome)."""
from __future__ import annotations

import math

from assets.magic import AdeptFervor, MagicAttack, SpellSlot
from assets.monsters.base import Humanoid, Monster


class Hierophant(Humanoid):
    """Upright, shadow-faced Humanoid cult leader in black and gold robes carrying a yellow book.
    Has no offensive spells or weapons; inspires other nearby monsters (never itself) with
    Adept's Fervor (10 casts, 60s courage boost).
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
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
        self.fervor_spell: MagicAttack = AdeptFervor()
        self.fervor_slot: SpellSlot = SpellSlot(self.fervor_spell, max_uses=10, recharge_seconds=None)
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "hierophant"

    @property
    def name(self) -> str:
        return "Hierophant"

    @property
    def max_hp(self) -> int:
        return 14

    @property
    def move_speed(self) -> float:
        return 2.25

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        # Pure support caster: no weapons and no offensive attacks
        return 0

    @property
    def attack_cooldown(self) -> float:
        return 2.0

    def try_cast_fervor(self, dt: float, monsters: list[Monster]) -> list[tuple[MagicAttack, Monster]]:
        """Cast Adept's Fervor on another living monster in the same room (never on self, up to 10 casts)."""
        dt = min(dt, 0.05)
        self.fervor_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive or not self.fervor_slot.can_cast:
            return []

        cast_r = float(self.fervor_spell.cast_range)
        others: list[Monster] = [
            m
            for m in monsters
            if m is not self
            and m.alive
            and not m.removed
            and not m.never_engages
            and m.is_spell_targetable
            and math.hypot(m.x - self.x, m.z - self.z) <= cast_r
        ]
        if not others:
            return []

        # Only inspire un-inspired allies in the room
        target = next((m for m in others if not getattr(m, "is_fervor_inspired", False)), None)
        if target is None:
            return []

        self.fervor_slot.uses_remaining = max(0, self.fervor_slot.uses_remaining - 1)
        self.fervor_slot.cooldown_timer = float(self.fervor_spell.cooldown)
        target.apply_fervor(float(self.fervor_spell.buff_duration))
        self.cast_anim_timer = 0.55
        # Turn toward the inspired ally while channeling
        dx = target.x - self.x
        dz = target.z - self.z
        if abs(dx) > 1e-4 or abs(dz) > 1e-4:
            self.facing_deg = math.degrees(math.atan2(dx, dz))
        return [(self.fervor_spell, target)]
