"""Acolyte monster definition (hunched crimson-and-gold Humanoid caster in the Forsaken Chapel)."""
from __future__ import annotations

import math

from assets.magic import AdeptMagicBolt, AdeptWardShadow, MagicAttack, SpellSlot
from assets.monsters.base import Humanoid, Monster
from assets.monsters.mage import Mage


class Acolyte(Humanoid):
    """Hunched, shadow-faced Humanoid cultist in crimson-red and gold robes haunting the Forsaken Chapel.
    Wields no weapon; casts Adept's Magic Bolt (12 charges) and Adept's Ward: Shadow (4 charges).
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
        spell: MagicAttack | None = None,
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
        # Primary offensive spell slot: 12 casts of Adept's Magic Bolt
        self.spell_slot: SpellSlot = SpellSlot(spell or AdeptMagicBolt(), max_uses=12)
        # Defensive ward spell slot: 4 fixed casts of Adept's Ward: Shadow
        self.ward_spell: MagicAttack = AdeptWardShadow()
        self.ward_slot: SpellSlot = SpellSlot(self.ward_spell, max_uses=4, recharge_seconds=None)
        from assets.magic import SPELL_CATALOG as _SC
        self.status_slots = [SpellSlot(_SC["adept_dread"], max_uses=3, recharge_seconds=None)]
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "acolyte"

    @property
    def name(self) -> str:
        return "Acolyte"

    @property
    def max_hp(self) -> int:
        return 11

    @property
    def move_speed(self) -> float:
        return 2.35 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 13.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 8.0

    @property
    def retreat_range(self) -> float:
        return 4.2

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        return Mage.update_ai(self, dt, px, pz, world, player_alive=player_alive)

    def try_cast_ward(self, dt: float, monsters: list[Monster]) -> list[tuple[MagicAttack, Monster]]:
        """Cast Adept's Ward: Shadow on self or a nearby unwarded ally when combat is active (up to 4 casts)."""
        dt = min(dt, 0.05)
        self.ward_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive or not self.ward_slot.can_cast:
            return []

        cast_r = float(self.ward_spell.cast_range)
        candidates: list[Monster] = [
            m
            for m in monsters
            if m.alive
            and not m.removed
            and not m.never_engages
            and m.is_spell_targetable
            and self.is_friendly_monster(m)
            and math.hypot(m.x - self.x, m.z - self.z) <= cast_r
        ]
        if self not in candidates:
            candidates.insert(0, self)
        else:
            # Prefer warding self first
            candidates.remove(self)
            candidates.insert(0, self)

        if not any(m.engaged or m.hp < m.max_hp for m in candidates):
            return []

        target = next((m for m in candidates if not getattr(m, "is_shadow_warded", False)), None)
        if target is None:
            return []

        self.ward_slot.uses_remaining = max(0, self.ward_slot.uses_remaining - 1)
        self.ward_slot.cooldown_timer = float(self.ward_spell.cooldown)
        target.apply_shadow_ward(float(self.ward_spell.buff_duration))
        self.cast_anim_timer = 0.48
        return [(self.ward_spell, target)]
