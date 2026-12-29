"""MachineElf monster definition (diminutive spinning geometric trickster Fiend casting Archmage's Stop x5)."""
from __future__ import annotations

import math
import random

from assets.magic import ArchmageStop, MagicAttack, SpellSlot
from assets.monsters.base import Fiend, Monster, _wrap_deg
from core.steering import nav_of


class MachineElf(Fiend):
    """Diminutive (~half Goblin size) self-transforming geometric Fiend composed of multiple
    independently spinning polyhedral parts. Fragile and averse to direct combat: hangs back,
    evades melee pursuit, and casts Archmage's Stop up to 5 times to freeze explorers or companions.
    """

    native_biomes: tuple[str, ...] = ("hollow", "fen")
    can_cast_magic: bool = True
    floats: bool = True
    has_melee_fallback_weapon: bool = False
    overhead_fx_height: float = 0.96

    # Behavioral pacing for Archmage's Stop (separate from the spell's own cooldown):
    # Machine Elves hesitate after engaging, check only periodically, cast reluctantly,
    # and wait a long behavioral interval after casting so Stop stays a rare disruption.
    STOP_INITIAL_DELAY_RANGE: tuple[float, float] = (5.0, 9.0)
    STOP_DECISION_INTERVAL_RANGE: tuple[float, float] = (4.0, 7.0)
    STOP_POST_CAST_RESTRAINT_RANGE: tuple[float, float] = (12.0, 20.0)
    STOP_CAST_CHANCE: float = 0.25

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
        self.stop_spell: MagicAttack = ArchmageStop()
        self.stop_slot: SpellSlot = SpellSlot(self.stop_spell, max_uses=5, recharge_seconds=None)
        self.stop_decision_timer: float = self._rng.uniform(*self.STOP_INITIAL_DELAY_RANGE)
        self.cast_anim_timer: float = 0.0
        self._strafe_sign: float = 1.0 if (seed % 2 == 0) else -1.0

    @property
    def species_id(self) -> str:
        return "machine_elf"

    @property
    def name(self) -> str:
        return "Machine Elf"

    @property
    def max_hp(self) -> int:
        return 4

    @property
    def move_speed(self) -> float:
        base = 3.10
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 1.25

    @property
    def sight_range(self) -> float:
        return 14.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def preferred_range(self) -> float:
        return 8.8

    @property
    def retreat_range(self) -> float:
        return 6.0

    @property
    def attack_range(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        # Pure evasive time-caster: avoids direct melee combat completely
        return 0

    @property
    def attack_cooldown(self) -> float:
        return self.stop_spell.cooldown

    @property
    def collision_radius(self) -> float:
        # Very tiny — roughly half the size of a Goblin (0.38)
        return 0.22

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Evasive backline AI: avoids direct combat, retreats from approaching foes, and hangs back to cast Stop."""
        dt = min(dt, 0.05)
        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.is_stopped:
            self.vx = 0.0
            self.vz = 0.0
            return 0
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)

        if not self.alive:
            self.death_timer += dt
            if self.death_timer < 0.30:
                nx = self.x + self.vx * dt
                nz = self.z + self.vz * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                self.x, self.z = nx, nz
                self.y = world.sample_ground(self.x, self.z)[0]
                damp = math.exp(-8.0 * dt)
                self.vx *= damp
                self.vz *= damp
            if self.death_timer >= 1.25:
                self.removed = True
            return 0

        dx_p = px - self.x
        dz_p = pz - self.z
        dist_p = math.hypot(dx_p, dz_p)
        dist_home = math.hypot(self.x - self.home_x, self.z - self.home_z)

        was_engaged = self.engaged
        if player_alive and self.temperament == "aggressive" and dist_p <= self.sight_range:
            self.engaged = True
        elif not player_alive or dist_p > self.leash_range or dist_home > self.leash_range * 1.4:
            self.engaged = False
        if self.engaged and not was_engaged:
            self.stop_decision_timer = max(
                self.stop_decision_timer,
                self._rng.uniform(*self.STOP_INITIAL_DELAY_RANGE),
            )

        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0

        if self.engaged and player_alive:
            if dist_p > 1e-4:
                self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
            inv_d = 1.0 / max(1e-4, dist_p)
            dir_x = dx_p * inv_d
            dir_z = dz_p * inv_d

            # Actively evade direct combat: back away briskly when approached (or even further once spells are spent)
            safe_band = self.preferred_range if self.stop_slot.is_depleted else self.retreat_range
            if dist_p < safe_band:
                halt, _rx, _rz, ux, uz = self.step_flee_with_corner_guard(
                    dt,
                    -dir_x,
                    -dir_z,
                    self.move_speed,
                    world,
                )
                if halt:
                    # Cornered: dart laterally along tangent to slip out of melee reach
                    self._strafe_sign *= -1.0
                    wish_x = -dir_z * self._strafe_sign
                    wish_z = dir_x * self._strafe_sign
                    target_speed = self.move_speed * 0.90
                else:
                    wish_x, wish_z = ux, uz
                    target_speed = self.move_speed
            elif dist_p > self.preferred_range + 2.2 and not self.stop_slot.is_depleted:
                # Drift just close enough to keep target within Archmage's Stop range, never into melee
                wish_x, wish_z = dir_x, dir_z
                target_speed = self.move_speed * 0.72
            else:
                # Hang back at safe casting range with a gentle elusive lateral weave
                self._flee_lock_dir = None
                wish_x = -dir_z * self._strafe_sign
                wish_z = dir_x * self._strafe_sign
                target_speed = self.move_speed * 0.42
        else:
            self._flee_lock_dir = None
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.55:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    ang = self._rng.uniform(0.0, 2.0 * math.pi)
                    rad = self._rng.uniform(1.0, 3.4)
                    self._wander_x = self.home_x + math.cos(ang) * rad
                    self._wander_z = self.home_z + math.sin(ang) * rad
                    self._wander_wait = self._rng.uniform(1.4, 3.6)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                diff = _wrap_deg(tgt_deg - self.facing_deg)
                self.facing_deg = _wrap_deg(self.facing_deg + diff * (1.0 - math.exp(-7.0 * dt)))

        blend = 1.0 - math.exp(-8.5 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        rx, rz = self.steer(world, nx, nz, dt)
        if self.engaged and not nav_of(self).is_detouring and math.hypot(rx - nx, rz - nz) > 0.03:
            self._strafe_sign *= -1.0
        gy, _ = world.sample_ground(rx, rz)
        if abs(gy - self.y) > 0.95:
            rx, rz = self.x, self.z
            self.vx *= -0.25
            self.vz *= -0.25
            gy = world.sample_ground(rx, rz)[0]

        self.x, self.y, self.z = rx, gy, rz
        h_spd = math.hypot(self.vx, self.vz) * nav_of(self).pace
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.15:
            self.walk_phase += dt * (5.5 + h_spd * 1.8)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)
        return 0

    def try_cast_stop(
        self,
        dt: float,
        px: float,
        pz: float,
        allies: list[Monster] | tuple[Monster, ...] = (),
        *,
        player_alive: bool = True,
        player_is_stopped: bool = False,
        rng: random.Random | None = None,
    ) -> tuple[MagicAttack, str, Monster | None] | None:
        """Reluctantly cast Archmage's Stop (up to 5 times) on one un-stopped enemy within range."""
        dt = min(dt, 0.05)
        self.stop_slot.tick(dt)
        if not self.alive or self.is_stopped or not self.engaged:
            return None
        if self.stop_decision_timer > 0.0:
            self.stop_decision_timer = max(0.0, self.stop_decision_timer - dt)
        if not self.stop_slot.can_cast or self.stop_decision_timer > 0.0:
            return None

        cast_r = float(self.stop_spell.cast_range)
        candidates: list[tuple[float, str, Monster | None]] = []
        if player_alive and not player_is_stopped:
            dp = math.hypot(px - self.x, pz - self.z)
            if dp <= cast_r:
                candidates.append((dp, "player", None))
        for am in allies:
            if not am.alive or am.removed or not getattr(am, "is_player_ally", False):
                continue
            if getattr(am, "is_stopped", False):
                continue
            da = math.hypot(am.x - self.x, am.z - self.z)
            if da <= cast_r:
                candidates.append((da, "ally", am))

        if not candidates:
            return None

        r = rng or self._rng
        if r.random() >= self.STOP_CAST_CHANCE:
            self.stop_decision_timer = r.uniform(*self.STOP_DECISION_INTERVAL_RANGE)
            return None

        # Pick the closest un-stopped enemy target (respecting proximity aggression schema)
        candidates.sort(key=lambda item: item[0])
        _best_d, tgt_kind, tgt_ally = candidates[0]

        self.stop_slot.uses_remaining = max(0, self.stop_slot.uses_remaining - 1)
        self.stop_slot.cooldown_timer = float(self.stop_spell.cooldown)
        self.stop_decision_timer = r.uniform(*self.STOP_POST_CAST_RESTRAINT_RANGE)
        self.cast_anim_timer = 0.55
        self.attack_swing_timer = 0.42
        tx = tgt_ally.x if (tgt_kind == "ally" and tgt_ally is not None) else px
        tz = tgt_ally.z if (tgt_kind == "ally" and tgt_ally is not None) else pz
        if abs(tx - self.x) > 1e-4 or abs(tz - self.z) > 1e-4:
            self.facing_deg = math.degrees(math.atan2(tx - self.x, tz - self.z))
        return (self.stop_spell, tgt_kind, tgt_ally)
