"""Ink Blot monster definition (jet-black squat Ooze with stark white melted eyes casting Adept's Void)."""
from __future__ import annotations

import math

from assets.magic import AdeptVoid, GroundHazard, SpellSlot
from assets.monsters.base import Ooze


class InkBlot(Ooze):
    """Jet-black gelatinous Ooze with stark white melted eyes that slides slowly across metallic decks.
    Attacks by scooping upward with a dark inky maw and tears open nebulous black-hole void zones
    (`Adept's Void`, 5 casts) beneath slowed or stationary explorers.
    """

    native_biomes: tuple[str, ...] = ("hollow",)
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
        self.hazard_spell: AdeptVoid = AdeptVoid()
        self.hazard_slot: SpellSlot = SpellSlot(self.hazard_spell, max_uses=5, recharge_seconds=None)
        self.cast_anim_timer: float = 0.0
        self._hazard_seq: int = 0

    @property
    def species_id(self) -> str:
        return "ink_blot"

    @property
    def name(self) -> str:
        return "Ink Blot"

    @property
    def max_hp(self) -> int:
        return 9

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
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.50

    @property
    def collision_radius(self) -> float:
        return 0.44

    def try_cast_ground_hazard(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[GroundHazard]:
        """Cast Adept's Void beneath the player up to 5 times while engaged within range."""
        dt = min(dt, 0.05)
        self.hazard_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive or not player_alive or not self.engaged or not self.hazard_slot.can_cast:
            return []

        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p > float(self.hazard_spell.cast_range):
            return []

        self.hazard_slot.uses_remaining = max(0, self.hazard_slot.uses_remaining - 1)
        self.hazard_slot.cooldown_timer = float(self.hazard_spell.cooldown)
        self.cast_anim_timer = 0.52
        self._hazard_seq += 1
        return [
            self.hazard_spell.spawn_hazard(
                owner_id=self.id,
                owner_name=self.name,
                target=(px, py, pz),
                seq=self._hazard_seq,
            )
        ]
