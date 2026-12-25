"""Overseer monster definition (Astral Realm Fiend: triad of 3 smaller floating eyes channeling Archmage's Chain Lightning)."""
from __future__ import annotations

import math
from collections.abc import Callable

from assets.magic import ArchmageChainLightning, ChanneledBeam, SpellSlot
from assets.monsters.base import Fiend


class Overseer(Fiend):
    """Floating triad of three smaller eldritch eyeballs haunting the Astral Realm.
    All three eyes share a single health pool and hover tightly together: when the Overseer
    loses 1/3 of its HP one eye dies and the remaining two grow larger, and at 2/3 HP lost
    a second eye dies while the final eye swells larger still. Channels Archmage's Chain Lightning
    (5 casts, 5s channel) while rooted in place.
    """

    native_biomes: tuple[str, ...] = ("hollow",)
    floats: bool = True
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
        self.channel_spell: ArchmageChainLightning = ArchmageChainLightning()
        self.channel_slot: SpellSlot = SpellSlot(self.channel_spell, max_uses=5, recharge_seconds=None)
        self.channel_timer: float = 0.0
        self._channel_seq: int = 0

    @property
    def is_channeling(self) -> bool:
        return self.alive and self.channel_timer > 0.0

    @property
    def species_id(self) -> str:
        return "overseer"

    @property
    def name(self) -> str:
        return "Overseer"

    @property
    def max_hp(self) -> int:
        return 15

    @property
    def move_speed(self) -> float:
        return 2.15 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.95

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 25.0

    @property
    def attack_range(self) -> float:
        return 2.05

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.72

    @property
    def active_eye_count(self) -> int:
        """Number of living eyes in the triad based on shared HP thresholds (3 -> 2 -> 1 -> 0)."""
        if not self.alive or self.hp <= 0:
            return 0
        if self.hp > (self.max_hp * 2) / 3.0:
            return 3
        if self.hp > self.max_hp / 3.0:
            return 2
        return 1

    @property
    def eye_scale(self) -> float:
        """Remaining eyes swell dramatically as companion eyes die (1.0 -> 1.42 -> 1.95)."""
        n = self.active_eye_count
        if n >= 3:
            return 1.0
        if n == 2:
            return 1.42
        if n == 1:
            return 1.95
        return 1.0

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        """Root the Overseer completely in place while channeling Archmage's Chain Lightning."""
        if self.is_channeling:
            dt_c = min(dt, 0.05)
            if self.hit_flash_timer > 0.0:
                self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt_c)
            if self.attack_cooldown_timer > 0.0:
                self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt_c)
            self.vx = 0.0
            self.vz = 0.0
            self.speed_ratio = 0.0
            if player_alive:
                dx = px - self.x
                dz = pz - self.z
                if dx * dx + dz * dz > 1e-4:
                    self.facing_deg = math.degrees(math.atan2(dx, dz))
            return 0
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)

    def try_cast_channel(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
        has_sight: Callable[[], bool] | None = None,
    ) -> list[ChanneledBeam]:
        """Begin channeling Archmage's Chain Lightning (5 casts, 5s duration) while engaged within range."""
        dt = min(dt, 0.05)
        self.channel_slot.tick(dt)
        if self.channel_timer > 0.0:
            self.channel_timer = max(0.0, self.channel_timer - dt)
        if not self.alive or not player_alive:
            self.channel_timer = 0.0
            return []
        if self.channel_timer > 0.0 or not self.engaged or not self.channel_slot.can_cast:
            return []

        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p > float(self.channel_spell.cast_range):
            return []
        if has_sight is not None and not has_sight():  # asked last: a trace costs far more than the checks above
            return []

        self.channel_slot.uses_remaining = max(0, self.channel_slot.uses_remaining - 1)
        self.channel_slot.cooldown_timer = float(self.channel_spell.cooldown)
        self.channel_timer = float(self.channel_spell.buff_duration)
        self._channel_seq += 1
        return [
            self.channel_spell.spawn_beam(
                owner_id=self.id,
                owner_name=self.name,
                origin=(self.x, self.y + 1.38, self.z),
                target=(px, py + 1.05, pz),
                seq=self._channel_seq,
            )
        ]
