"""Flame Totem — temporary stationary wooden tiki construct summoned by Archwizard's Totem: Flame."""
from __future__ import annotations

import math

from assets.magic import AdeptFireball, MagicProjectile, SpellSlot
from assets.monsters.base import Humanoid


class FlameTotem(Humanoid):
    """Carved wooden jungle tiki totem planted in the earth by *Archwizard's Totem: Flame*.

    Stationary (`move_speed == 0`) and brittle (`max_hp == 6`), but relentlessly lobs
    `Adept's Fireball` at hostile targets on cooldown for its full 5-minute duration
    with no spell charge cap.
    """

    native_biomes: tuple[str, ...] = ()
    can_cast_magic: bool = True
    is_totem: bool = True
    is_stationary_summon: bool = True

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
        # Unlimited casts over its 5-minute lifetime, paced solely by Adept's Fireball cooldown (2.8 s).
        self.fireball_slot: SpellSlot = SpellSlot(AdeptFireball(), max_uses=10**6, recharge_seconds=None)
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "flame_totem"

    @property
    def name(self) -> str:
        return "Flame Totem"

    @property
    def max_hp(self) -> int:
        return 6

    @property
    def move_speed(self) -> float:
        return 0.0

    @property
    def wander_speed(self) -> float:
        return 0.0

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def spot_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 14.0

    @property
    def attack_range(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        return 0

    @property
    def attack_cooldown(self) -> float:
        return 2.8

    @property
    def collision_radius(self) -> float:
        return 0.48

    def take_damage(
        self,
        amount: int,
        src_x: float,
        src_z: float,
        knockback: float = 3.2,
    ) -> tuple[int, bool]:
        """Planted firmly in the ground: never slides from knockback."""
        return super().take_damage(amount, src_x, src_z, knockback=0.0)

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        """Stationary: ticks cooldowns and rotates toward its target without moving."""
        dt = min(dt, 0.05)
        self.fireball_slot.tick(dt)
        for attr in (
            "hit_flash_timer",
            "attack_swing_timer",
            "attack_cooldown_timer",
            "flee_timer",
            "cast_anim_timer",
        ):
            v = float(getattr(self, attr, 0.0))
            if v > 0.0:
                setattr(self, attr, max(0.0, v - dt))

        if not self.alive:
            self.death_timer += dt
            if self.death_timer >= 1.25:
                self.removed = True
            return 0

        self.vx = self.vz = 0.0
        self.speed_ratio = 0.0
        dx = px - self.x
        dz = pz - self.z
        dist = math.hypot(dx, dz)
        self.engaged = bool(player_alive and dist <= self.sight_range)
        if self.engaged and dist > 1e-4:
            self.facing_deg = math.degrees(math.atan2(dx, dz))
        self.walk_phase += dt * 2.2
        return 0

    def try_cast_spell(
        self,
        dt: float,
        player_x: float,
        player_y: float,
        player_z: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        """Lob `Adept's Fireball` at the target whenever off cooldown and in range."""
        dt_c = min(dt, 0.05)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt_c)
        slot = self.fireball_slot
        slot.tick(dt_c)
        if (
            not self.alive
            or not player_alive
            or not self.engaged
            or self.is_silenced
            or self.is_stopped
            or not slot.can_cast
        ):
            return []
        dist = math.hypot(player_x - self.x, player_z - self.z)
        if dist > slot.attack.cast_range:
            return []
        projs = slot.try_cast(
            owner_id=self.id,
            owner_name=self.name,
            origin=(self.x, self.y + 1.38, self.z),
            target=(player_x, player_y + 1.0, player_z),
            rng=self._rng,
        )
        if projs:
            self.attack_swing_timer = 0.42
            self.cast_anim_timer = 0.55
        return projs
