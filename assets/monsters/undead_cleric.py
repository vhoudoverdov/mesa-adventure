"""Undead Cleric monster definition (armored skeletal cleric casting Heal, Bless, and Regen)."""
from __future__ import annotations

import math

from assets.magic import ApprenticeBless, ApprenticeHeal, ApprenticeRegen, MagicAttack
from assets.monsters.base import Monster, Undead


class UndeadCleric(Undead):
    """Armored skeletal cleric wearing a weathered cleric helmet and plate mail. Channels Heal, Bless, and Regen onto itself and nearby undead allies."""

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
        # Undead Clerics are always aggressive regardless of caller argument
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.heal_spell: MagicAttack = ApprenticeHeal()
        self.bless_spell: MagicAttack = ApprenticeBless()
        self.regen_spell: MagicAttack = ApprenticeRegen()
        self.spells: tuple[MagicAttack, ...] = (
            self.heal_spell,
            self.bless_spell,
            self.regen_spell,
        )
        self._heal_cd: float = 0.0
        self._bless_cd: float = 0.0
        self._regen_cd: float = 0.0
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "undead_cleric"

    @property
    def name(self) -> str:
        return "Undead Cleric"

    @property
    def max_hp(self) -> int:
        return 10

    @property
    def move_speed(self) -> float:
        base = 2.55
        return (base * self.bless_speed_multiplier if self.is_blessed else base) * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 13.5

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 1.95

    @property
    def attack_damage(self) -> int:
        return 2 + (self.bless_damage_bonus if self.is_blessed else 0)

    @property
    def attack_cooldown(self) -> float:
        return 1.50

    def try_cast_restorative(
        self,
        dt: float,
        monsters: list[Monster],
    ) -> list[tuple[MagicAttack, Monster, int]]:
        """Cast Heal, Regen, or Bless on self or nearby living allied monsters (never on explorers)."""
        dt = min(dt, 0.05)
        if self._heal_cd > 0.0:
            self._heal_cd = max(0.0, self._heal_cd - dt)
        if self._bless_cd > 0.0:
            self._bless_cd = max(0.0, self._bless_cd - dt)
        if self._regen_cd > 0.0:
            self._regen_cd = max(0.0, self._regen_cd - dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)

        if not self.alive or self.is_silenced:
            return []

        cast_r = max(self.heal_spell.cast_range, self.bless_spell.cast_range, self.regen_spell.cast_range)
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
            candidates.append(self)

        # Only cast when engaged or when an allied monster is engaged/injured
        any_active = self.engaged or any(m.engaged or m.hp < m.max_hp for m in candidates)
        if not any_active:
            return []

        # 1. Heal: prioritize most-injured monster (self or ally)
        if self._heal_cd <= 0.0 and self.heal_spell.can_cast_on("monster", "monster"):
            injured = [m for m in candidates if m.hp < m.max_hp and (m.max_hp - m.hp >= 2 or m.hp <= m.max_hp * 0.7)]
            if injured:
                target = min(injured, key=lambda m: (m.hp / max(1, m.max_hp), math.hypot(m.x - self.x, m.z - self.z)))
                amt = self.heal_spell.roll_healing(self._rng)
                actual = target.apply_heal(amt, fx_duration=self.heal_spell.cast_fx_duration)
                # Blue cast bars animate around BOTH caster and target for the duration of the cast
                self.heal_fx_timer = max(self.heal_fx_timer, self.heal_spell.cast_fx_duration)
                self._heal_cd = self.heal_spell.cooldown
                self.cast_anim_timer = 0.65
                self.attack_swing_timer = 0.40
                return [(self.heal_spell, target, actual)]

        # 2. Regen: apply persistent 2-minute green HoT to injured monster without Regen
        if self._regen_cd <= 0.0 and self.regen_spell.can_cast_on("monster", "monster"):
            need_regen = [m for m in candidates if m.hp < m.max_hp and not m.is_regenerating]
            if need_regen:
                target = min(need_regen, key=lambda m: m.hp / max(1, m.max_hp))
                target.apply_regen(
                    duration=self.regen_spell.buff_duration,
                    tick_hp=self.regen_spell.regen_tick_hp,
                    tick_interval=self.regen_spell.regen_tick_interval,
                )
                self._regen_cd = self.regen_spell.cooldown
                self.cast_anim_timer = 0.60
                self.attack_swing_timer = 0.38
                return [(self.regen_spell, target, 0)]

        # 3. Bless: apply persistent 10-minute light-blue buff to unblessed ally or self
        if self._bless_cd <= 0.0 and self.bless_spell.can_cast_on("monster", "monster"):
            need_bless = [m for m in candidates if not m.is_blessed]
            if need_bless:
                # Prefer blessing an engaged ally first, otherwise self
                target = min(need_bless, key=lambda m: (0 if (m is not self and m.engaged) else 1, math.hypot(m.x - self.x, m.z - self.z)))
                target.apply_bless(
                    duration=self.bless_spell.buff_duration,
                    damage_bonus=self.bless_spell.damage_bonus,
                    speed_multiplier=self.bless_spell.speed_multiplier,
                )
                self._bless_cd = self.bless_spell.cooldown
                self.cast_anim_timer = 0.60
                self.attack_swing_timer = 0.38
                return [(self.bless_spell, target, 0)]

        return []
