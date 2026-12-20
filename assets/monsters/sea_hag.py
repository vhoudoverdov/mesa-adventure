"""Sea Hag monster definition (kelp-draped brine witch casting Tidal Bolt & Adept's Slow in Smuggler's Grotto)."""
from __future__ import annotations

import math

from assets.magic import AdeptSlow, ApprenticeTidalBolt, MagicAttack, MagicProjectile, SpellSlot
from assets.monsters.base import Humanoid, _wrap_deg


class SeaHag(Humanoid):
    """Hunched, kelp-cloaked brine witch bearing a glowing tide-lantern stave.
    Hurls Apprentice's Tidal Bolts and curses intruders with Adept's Slow.
    """

    native_biomes: tuple[str, ...] = ("coast",)
    can_cast_magic: bool = True
    has_melee_fallback_weapon: bool = True
    melee_fallback_range: float = 2.35
    melee_fallback_damage: int = 3
    melee_fallback_cooldown: float = 1.35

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
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.spell_slot: SpellSlot = SpellSlot(spell or ApprenticeTidalBolt())
        self.debuff_slot: SpellSlot = SpellSlot(AdeptSlow())
        from assets.magic import SPELL_CATALOG as _SC
        self.status_slots = [SpellSlot(_SC["adept_hex_of_frailty"], max_uses=4, recharge_seconds=None)]
        self.cast_anim_timer: float = 0.0
        self._proj_seq: int = 0

    @property
    def species_id(self) -> str:
        return "sea_hag"

    @property
    def name(self) -> str:
        return "Sea Hag"

    @property
    def max_hp(self) -> int:
        return 13

    @property
    def move_speed(self) -> float:
        base = 2.45
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.95

    @property
    def sight_range(self) -> float:
        return 14.5

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 8.5

    @property
    def retreat_range(self) -> float:
        return 4.2

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    @property
    def collision_radius(self) -> float:
        return 0.44

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt = min(dt, 0.05)
        self.spell_slot.tick(dt)
        self.debuff_slot.tick(dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        if not self.alive or self.should_engage_melee_fallback():
            return super().update_ai(dt, px, pz, world, player_alive=player_alive)

        dx = px - self.x
        dz = pz - self.z
        dist_p = math.hypot(dx, dz)
        if player_alive and dist_p <= self.sight_range:
            self.engaged = True

        # Keep casting range when engaged (kite back if too close, close in if beyond preferred range)
        if self.engaged and player_alive and dist_p <= self.leash_range:
            self.tick_restorative_effects(dt)
            if self.hit_flash_timer > 0.0:
                self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
            if self.attack_cooldown_timer > 0.0:
                self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
            self.walk_phase += dt * 4.5
            target_yaw = math.degrees(math.atan2(dx, dz))
            diff = _wrap_deg(target_yaw - self.facing_deg)
            self.facing_deg = _wrap_deg(self.facing_deg + diff * min(1.0, 9.0 * dt))

            move_dir = 0.0
            if dist_p < self.retreat_range:
                move_dir = -1.0
            elif dist_p > self.preferred_range:
                move_dir = 1.0
            if move_dir != 0.0 and dist_p > 1e-4:
                spd = self.move_speed * self.water_speed_multiplier(world, self.x, self.z)
                nx = self.x + (dx / dist_p) * move_dir * spd * dt
                nz = self.z + (dz / dist_p) * move_dir * spd * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                self.x, self.z = nx, nz
                self.y = world.sample_ground(self.x, self.z)[0]
            return 0
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)

    def try_cast_spell(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        if not self.alive or not player_alive or not self.engaged:
            return []
        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p > self.spell_slot.attack.cast_range or not self.spell_slot.can_cast:
            return []
        self.cast_anim_timer = 0.45
        self.attack_swing_timer = 0.35
        return self.spell_slot.try_cast(
            owner_id=self.id,
            owner_name=self.name,
            origin=(self.x, self.y + 1.35, self.z),
            target=(px, py + 1.05, pz),
            rng=self._rng,
        )

    def try_cast_debuff(
        self,
        dt: float,
        px: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicAttack]:
        if not self.alive or not player_alive or not self.engaged:
            return []
        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p > self.debuff_slot.attack.cast_range or not self.debuff_slot.can_cast:
            return []
        self.debuff_slot.uses_remaining -= 1
        self.debuff_slot.cooldown_timer = self.debuff_slot.attack.cooldown
        self.cast_anim_timer = 0.55
        return [self.debuff_slot.attack]
