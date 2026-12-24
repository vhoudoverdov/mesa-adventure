"""Tesseract monster definition (Astral Realm Fiend: counter-rotating hypercube that phase-blinks & casts Wards/Bolts)."""
from __future__ import annotations

import math

from assets.magic import AdeptMagicBolt, ArchmageWardShadow, SpellSlot
from assets.monsters.base import Fiend, Monster


class Tesseract(Fiend):
    """Floating 4D hypercube anomaly haunting the Astral Realm with nested counter-rotating
    geometric frames and blinking vintage LED nodes. Phase-blinks around rooms every few seconds,
    projects Archmage's Ward: Shadow onto allies (or itself), and fires Adept's Magic Bolts.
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
        self.spell_slot: SpellSlot = SpellSlot(AdeptMagicBolt(), max_uses=6, recharge_seconds=None)
        self.ward_spell: ArchmageWardShadow = ArchmageWardShadow()
        self.ward_slot: SpellSlot = SpellSlot(self.ward_spell, max_uses=3, recharge_seconds=None)
        self.blink_cooldown: float = 4.2
        self.blink_flash_timer: float = 0.0
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "tesseract"

    @property
    def name(self) -> str:
        return "Tesseract"

    @property
    def max_hp(self) -> int:
        return 24

    @property
    def move_speed(self) -> float:
        return 1.85 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.85

    @property
    def sight_range(self) -> float:
        return 15.0

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def attack_range(self) -> float:
        return 2.0

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.55

    @property
    def collision_radius(self) -> float:
        return 0.62

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        self.spell_slot.tick(dt_c)
        if self.blink_flash_timer > 0.0:
            self.blink_flash_timer = max(0.0, self.blink_flash_timer - dt_c)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt_c)

        dmg = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if not self.alive or not player_alive or not self.engaged:
            return dmg

        # Periodic Phase-Blink across the room to keep positioning dynamic
        self.blink_cooldown -= dt_c
        if self.blink_cooldown <= 0.0:
            self.blink_cooldown = 5.5
            for _ in range(8):
                ang = self._rng.uniform(0.0, math.tau)
                rad = self._rng.uniform(4.2, 7.2)
                tx = px + math.cos(ang) * rad
                tz = pz + math.sin(ang) * rad
                rx, rz = world.resolve_collisions(tx, tz, player_radius=self.collision_radius + 0.1)
                if math.hypot(rx - tx, rz - tz) <= 0.15:
                    gy, in_water = world.sample_ground(rx, rz)
                    if not in_water:
                        self.x, self.y, self.z = rx, gy, rz
                        self.blink_flash_timer = 0.45
                        break

        # Fire Adept's Magic Bolt at mid-to-long range
        dist_p = math.hypot(px - self.x, pz - self.z)
        if self.spell_slot.can_cast and 2.8 <= dist_p <= float(self.spell_slot.attack.cast_range):
            py_g, _ = world.sample_ground(px, pz)
            spawned = self.spell_slot.try_cast(
                owner_id=self.id,
                owner_name=self.name,
                origin=(self.x, self.y + 1.45, self.z),
                target=(px, py_g + 1.05, pz),
                rng=self._rng,
            )
            if spawned:
                self._pending_projectiles.extend(spawned)
                self.cast_anim_timer = 0.42
        return dmg

    def try_cast_ward(self, dt: float, monsters: list[Monster]) -> list[tuple[ArchmageWardShadow, Monster]]:
        """Project Archmage's Ward: Shadow onto an unwarded nearby Astral ally (or self), 3 casts."""
        dt = min(dt, 0.05)
        self.ward_slot.tick(dt)
        if not self.alive or not self.engaged or not self.ward_slot.can_cast:
            return []

        target: Monster | None = None
        best_d = float(self.ward_spell.cast_range)
        for m in monsters:
            if not m.alive or m.removed or m.never_engages or not m.is_spell_targetable or not self.is_friendly_monster(m):
                continue
            if getattr(m, "is_shadow_warded", False):
                continue
            d = math.hypot(m.x - self.x, m.z - self.z)
            if d <= best_d:
                best_d = d
                target = m
        if target is None:
            return []

        self.ward_slot.uses_remaining = max(0, self.ward_slot.uses_remaining - 1)
        self.ward_slot.cooldown_timer = float(self.ward_spell.cooldown)
        self.cast_anim_timer = 0.48
        target.apply_shadow_ward(duration=self.ward_spell.buff_duration)
        return [(self.ward_spell, target)]
