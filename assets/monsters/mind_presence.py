"""Mind Presence monster definition (blue-gray Cthulhu-like eldritch Humanoid casting Adept's Enrage on other monsters)."""
from __future__ import annotations

import math

from assets.magic import AdeptEnrage, MagicAttack, SpellSlot
from assets.monsters.base import Humanoid, Monster


class MindPresence(Humanoid):
    """Blue-gray eldritch humanoid with writhing facial tendrils and a pendant-topped cosmic staff.
    Casts Adept's Enrage on nearby monsters other than itself (including Invaders and Ozones).
    """

    native_biomes: tuple[str, ...] = ("hollow",)
    can_cast_magic: bool = True
    BUFF_RANGE: float = 16.0
    BUFF_DURATION: float = 7.0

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
        self.buff_spell: MagicAttack = AdeptEnrage()
        self.buff_slot: SpellSlot = SpellSlot(self.buff_spell, max_uses=8)
        self.buff_cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "mind_presence"

    @property
    def name(self) -> str:
        return "Mind Presence"

    @property
    def max_hp(self) -> int:
        return 15

    @property
    def move_speed(self) -> float:
        return 2.15

    @property
    def wander_speed(self) -> float:
        return 0.95

    @property
    def sight_range(self) -> float:
        return 14.5

    @property
    def leash_range(self) -> float:
        return 25.0

    @property
    def attack_range(self) -> float:
        return 2.10

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.65

    @property
    def collision_radius(self) -> float:
        return 0.48

    def try_cast_ally_buff(self, dt: float, monsters: list[Monster]) -> list[Monster]:
        """Cast Adept's Enrage on nearby living monsters other than itself (never self)."""
        dt = min(dt, 0.05)
        self.buff_slot.tick(dt)
        if self.buff_cast_anim_timer > 0.0:
            self.buff_cast_anim_timer = max(0.0, self.buff_cast_anim_timer - dt)
        if not self.alive or not self.buff_slot.can_cast:
            return []

        allies = [
            m
            for m in monsters
            if m is not self
            and m.alive
            and not m.removed
            and not m.never_engages
            and m.species_id != "loot_chest"
            and math.hypot(m.x - self.x, m.z - self.z) <= self.BUFF_RANGE
        ]
        if not allies:
            return []

        if not (self.engaged or any(a.engaged or a.hp < a.max_hp for a in allies)):
            return []

        target = next((a for a in allies if not a.is_enraged), None)
        if target is None:
            return []

        self.buff_slot.uses_remaining = max(0, self.buff_slot.uses_remaining - 1)
        self.buff_slot.cooldown_timer = float(self.buff_spell.cooldown)
        target.apply_enrage(
            duration=float(self.buff_spell.buff_duration or self.BUFF_DURATION),
            damage_bonus=int(self.buff_spell.damage_bonus or 3),
            speed_multiplier=float(self.buff_spell.speed_multiplier or 1.35),
        )
        self.buff_cast_anim_timer = 0.55
        return [target]
