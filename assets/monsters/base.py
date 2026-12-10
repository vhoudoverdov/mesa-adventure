"""Abstract `Monster` base class for mesa-adventure."""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from collections.abc import Sequence

from assets.magic import MagicProjectile

SUMMON_MATERIALIZE_DURATION: float = 0.50
SUMMON_DISSIPATE_DURATION: float = 0.50


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


class Monster(ABC):
    """Abstract base class for non-playable monsters (passive or aggressive)."""

    family: str = "generic"
    indoor_allowed: bool = True
    aquatic: bool = False
    floats: bool = False
    WATER_WADE_SPEED_MULTIPLIER: float = 0.65
    can_cast_magic: bool = False
    has_melee_fallback_weapon: bool = False
    melee_fallback_range: float = 2.25
    melee_fallback_damage: int = 2
    melee_fallback_cooldown: float = 1.35
    never_engages: bool = False
    native_biomes: tuple[str, ...] = ()
    overhead_fx_height: float = 2.34
    # Generalized combat-flee criteria (opt-in per monster species or via overriding `should_flee_combat`):
    # - `flee_hp_ratio`: if set (e.g. 0.25), flee when `hp / max_hp <= flee_hp_ratio` while player is in sight.
    # - `flee_when_alone`: if True, flee when no other living combat allies remain within sight range.
    flee_hp_ratio: float | None = None
    flee_when_alone: bool = False
    flee_speed_multiplier: float = 1.15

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
        if temperament not in ("passive", "aggressive"):
            raise ValueError(f"Unsupported monster temperament: {temperament!r}")

        self.id: str = monster_id
        self.temperament: str = temperament
        self.home_x: float = x
        self.home_z: float = z
        self.x: float = x
        self.y: float = y
        self.z: float = z
        self.vx: float = 0.0
        self.vz: float = 0.0
        self.facing_deg: float = facing_deg
        self._initial_facing_deg: float = facing_deg
        self._spawn_seed: int = seed

        self.hp: int = self.max_hp
        self.engaged: bool = False
        self.walk_phase: float = 0.0
        self.speed_ratio: float = 0.0

        self.hit_flash_timer: float = 0.0
        self.attack_cooldown_timer: float = 0.0
        self.attack_swing_timer: float = 0.0
        self.flee_timer: float = 0.0
        self.is_fleeing_combat: bool = False
        self._flee_from_x: float = 0.0
        self._flee_from_z: float = 0.0
        self._wall_pin_timer: float = 0.0
        self._flee_lock_dir: tuple[float, float] | None = None
        self.death_timer: float = 0.0
        self.removed: bool = False
        self._pending_projectiles: list[MagicProjectile] = []

        # Companion / Summon / Mercenary faction state (inverted targeting when is_player_ally=True)
        self.is_player_ally: bool = False
        self.is_summoned: bool = False
        self.is_mercenary: bool = False
        self.summon_lifetime: float | None = None
        self.summon_materialize_timer: float = 0.0
        self.summon_dissipate_timer: float = 0.0
        self.is_dissipating: bool = False
        self.last_hit_phased: bool = False

        # Restorative & blessing status effects (Heal cast bars, Bless 10m, Regen 2m)
        self.heal_fx_timer: float = 0.0
        self.bless_timer: float = 0.0
        self.bless_damage_bonus: int = 0
        self.bless_speed_multiplier: float = 1.0
        self.regen_timer: float = 0.0
        self.regen_tick_hp: int = 0
        self.regen_tick_interval: float = 4.0
        self._regen_accum: float = 0.0
        self.shadow_ward_timer: float = 0.0
        self.water_ward_timer: float = 0.0
        self.fervor_timer: float = 0.0
        self.enrage_timer: float = 0.0
        self.enrage_damage_bonus: int = 0
        self.enrage_speed_multiplier: float = 1.0
        self.haste_timer: float = 0.0
        self.haste_speed_multiplier: float = 1.0
        self.stop_timer: float = 0.0

        self._rng = random.Random(seed ^ hash(monster_id))
        self._wander_x: float = x
        self._wander_z: float = z
        self._wander_wait: float = self._rng.uniform(0.8, 2.6)

    @property
    @abstractmethod
    def species_id(self) -> str:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def max_hp(self) -> int:
        ...

    @property
    def move_speed(self) -> float:
        return 2.75

    @property
    def wander_speed(self) -> float:
        return 1.25

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def leash_range(self) -> float:
        return 20.0

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 1

    @property
    def attack_cooldown(self) -> float:
        return 1.35

    @property
    def collision_radius(self) -> float:
        return 0.42

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def is_heal_flashing(self) -> bool:
        return self.heal_fx_timer > 0.0

    @property
    def is_spell_targetable(self) -> bool:
        """Destructibles (e.g. Metal Loot Chests) and dissipating summons are excluded from spell targeting."""
        return self.family != "destructible" and not self.is_dissipating

    @property
    def is_blessed(self) -> bool:
        return self.bless_timer > 0.0

    @property
    def is_regenerating(self) -> bool:
        return self.regen_timer > 0.0

    @property
    def is_shadow_warded(self) -> bool:
        return self.shadow_ward_timer > 0.0

    @property
    def is_water_warded(self) -> bool:
        return self.water_ward_timer > 0.0

    def apply_water_ward(self, duration: float = 300.0) -> None:
        """Apply Apprentice's Ward: Water (rising azure ring) to this monster."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.water_ward_timer = max(self.water_ward_timer, float(duration))

    @property
    def is_fervor_inspired(self) -> bool:
        return self.fervor_timer > 0.0

    def apply_shadow_ward(self, duration: float = 600.0) -> None:
        """Apply Adept's Ward: Shadow (deep-violet rising rings) to this monster."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.shadow_ward_timer = max(self.shadow_ward_timer, float(duration))

    @property
    def is_enraged(self) -> bool:
        return self.alive and self.enrage_timer > 0.0

    @property
    def is_hasted(self) -> bool:
        return self.alive and self.haste_timer > 0.0

    @property
    def is_stopped(self) -> bool:
        """True while completely immobilized in time by Archmage's Stop."""
        return self.alive and self.stop_timer > 0.0

    def apply_stop(self, duration: float = 10.0) -> bool:
        """Freeze this monster/companion in place in its current state for `duration` seconds."""
        if not self.alive or not self.is_spell_targetable:
            return False
        self.stop_timer = max(self.stop_timer, float(duration))
        self.vx = 0.0
        self.vz = 0.0
        if hasattr(self, "channel_timer"):
            self.channel_timer = 0.0
        if not self.never_engages and not self.is_player_ally:
            self.engaged = True
        return True

    def clear_stop(self, *, caster_id: str = "") -> bool:
        """Counter active time-stop ONLY when cast by a separate entity (never self)."""
        if not self.is_stopped:
            return False
        cid = (caster_id or "").strip()
        if not cid or cid == self.id or cid.lower() == "self":
            return False
        self.stop_timer = 0.0
        return True

    def apply_haste(
        self,
        duration: float = 8.0,
        speed_multiplier: float = 1.45,
    ) -> None:
        """Apply Apprentice's Haste (upward cyan arrows, boosting movement speed)."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.haste_timer = max(self.haste_timer, float(duration))
        self.haste_speed_multiplier = max(self.haste_speed_multiplier, float(speed_multiplier))

    def apply_enrage(
        self,
        duration: float = 7.0,
        damage_bonus: int = 3,
        speed_multiplier: float = 1.35,
    ) -> None:
        """Enrage this monster via Adept's Enrage (boosting melee damage & speed)."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.enrage_timer = max(self.enrage_timer, float(duration))
        self.enrage_damage_bonus = max(self.enrage_damage_bonus, int(damage_bonus))
        self.enrage_speed_multiplier = max(self.enrage_speed_multiplier, float(speed_multiplier))

    def apply_fervor(self, duration: float = 60.0) -> None:
        """Inspire this monster with Adept's Fervor (60s courage boost & overhead red cross)."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.fervor_timer = max(self.fervor_timer, float(duration))
        self.flee_timer = 0.0
        self.is_fleeing_combat = False

    def is_friendly_monster(self, other: Monster) -> bool:
        """True if `other` fights on the same side as `self` (enemies never treat player allies/mercenaries as allies)."""
        return bool(getattr(other, "is_player_ally", False)) == bool(getattr(self, "is_player_ally", False))

    def tick_summon_materialize(self, dt: float) -> None:
        """Advance the reverse-Tesseract summon materialization timer (`0.05 -> 1.0` scale)."""
        if self.summon_materialize_timer > 0.0:
            self.summon_materialize_timer = max(0.0, self.summon_materialize_timer - max(0.0, float(dt)))

    @property
    def summon_materialize_scale(self) -> float:
        """Uniform 3D scale during summon materialization (reverse of Tesseract KO shrink: `0.05 -> 1.0`)."""
        if self.summon_materialize_timer <= 0.0:
            return 1.0
        progress = 1.0 - min(1.0, max(0.0, self.summon_materialize_timer / SUMMON_MATERIALIZE_DURATION))
        return max(0.05, 0.05 + 0.95 * progress)

    def begin_summon_dissipate(self) -> None:
        """Begin Tesseract-style shrink-out dissipation (`1.0 -> 0.05` scale) when a summon ages out."""
        self.is_dissipating = True
        self.summon_dissipate_timer = SUMMON_DISSIPATE_DURATION
        self.summon_lifetime = 0.0
        self.vx = 0.0
        self.vz = 0.0
        if hasattr(self, "channel_timer"):
            self.channel_timer = 0.0

    def tick_summon_dissipate(self, dt: float) -> bool:
        """Advance the summon dissipation timer; returns `True` once shrink-out completes."""
        if not self.is_dissipating:
            return False
        rem = self.summon_dissipate_timer - max(0.0, float(dt))
        self.summon_dissipate_timer = 0.0 if rem <= 1e-6 else rem
        return self.summon_dissipate_timer <= 0.0

    @property
    def summon_dissipate_scale(self) -> float:
        """Uniform 3D scale during summon dissipation (`1.0 -> 0.05`, reverse of materialization)."""
        if not self.is_dissipating:
            return 1.0
        progress = 1.0 - min(1.0, max(0.0, self.summon_dissipate_timer / SUMMON_DISSIPATE_DURATION))
        return max(0.05, 1.0 - 0.95 * progress)

    @property
    def summon_transition_scale(self) -> float:
        """Combined uniform 3D scale for summon materialization (`0.05 -> 1.0`) and dissipation (`1.0 -> 0.05`)."""
        return min(self.summon_materialize_scale, self.summon_dissipate_scale)

    def has_living_combat_allies(
        self,
        monsters: list[Monster] | tuple[Monster, ...] | None,
        radius: float | None = None,
    ) -> bool:
        """True if at least one other alive, combat-capable allied monster is within `radius` (defaults to `sight_range`)."""
        if not monsters:
            return False
        r = float(self.sight_range if radius is None else radius)
        r2 = r * r
        for m in monsters:
            if (
                m is self
                or not m.alive
                or m.removed
                or m.never_engages
                or getattr(m, "family", "") in ("critter", "destructible")
                or not m.is_spell_targetable
                or not self.is_friendly_monster(m)
            ):
                continue
            dx = m.x - self.x
            dz = m.z - self.z
            if dx * dx + dz * dz <= r2:
                return True
        return False

    def should_flee_combat(
        self,
        px: float,
        pz: float,
        monsters: list[Monster] | tuple[Monster, ...] | None = None,
        player_alive: bool = True,
    ) -> bool:
        """General overridable criterion for whether this monster should flee from combat.

        Supports declarative `flee_hp_ratio` and `flee_when_alone` attributes on any Monster
        subclass, and automatically respects `Adept's Fervor` courage immunity.
        """
        if not self.alive or not player_alive or self.never_engages or self.is_fervor_inspired:
            return False
        if self.flee_hp_ratio is None and not self.flee_when_alone:
            return False
        if math.hypot(px - self.x, pz - self.z) > self.sight_range:
            return False
        if self.flee_hp_ratio is not None and (self.hp / max(1, self.max_hp)) <= float(self.flee_hp_ratio):
            return True
        if self.flee_when_alone and not self.has_living_combat_allies(monsters):
            return True
        return False

    def evaluate_combat_flee(
        self,
        px: float,
        pz: float,
        monsters: list[Monster] | tuple[Monster, ...] | None = None,
        player_alive: bool = True,
    ) -> bool:
        """Update combat-flee state from `should_flee_combat`; returns True only when newly fleeing."""
        if self.should_flee_combat(px, pz, monsters=monsters, player_alive=player_alive):
            self.engaged = False
            self._flee_from_x = px
            self._flee_from_z = pz
            self.flee_timer = max(self.flee_timer, 1.5)
            if not self.is_fleeing_combat:
                self.is_fleeing_combat = True
                return True
            return False
        if self.flee_timer <= 0.0:
            self.is_fleeing_combat = False
        return False

    def apply_heal(self, amount: int, fx_duration: float = 1.6) -> int:
        """Restore HP (up to `max_hp`) and activate blue cast-time restoration bars."""
        if not self.alive or not self.is_spell_targetable:
            return 0
        heal = max(0, int(amount))
        before = self.hp
        self.hp = min(self.max_hp, self.hp + heal)
        self.heal_fx_timer = max(self.heal_fx_timer, float(fx_duration))
        return self.hp - before

    def apply_bless(
        self,
        duration: float = 600.0,
        damage_bonus: int = 1,
        speed_multiplier: float = 1.15,
    ) -> None:
        """Apply a persistent Bless aura (light blue bars, default 10 minutes)."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.bless_timer = max(self.bless_timer, float(duration))
        self.bless_damage_bonus = max(self.bless_damage_bonus, int(damage_bonus))
        self.bless_speed_multiplier = max(self.bless_speed_multiplier, float(speed_multiplier))

    def apply_regen(
        self,
        duration: float = 120.0,
        tick_hp: int = 1,
        tick_interval: float = 4.0,
    ) -> None:
        """Apply a persistent Regen aura (green bars, default 2 minutes)."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.regen_timer = max(self.regen_timer, float(duration))
        self.regen_tick_hp = max(self.regen_tick_hp, int(tick_hp))
        self.regen_tick_interval = max(0.5, float(tick_interval))

    def tick_restorative_effects(self, dt: float) -> int:
        """Tick Heal FX, Bless, and Regen timers; returns HP restored by Regen ticks this frame."""
        dt = max(0.0, min(dt, 0.05))
        if self.heal_fx_timer > 0.0:
            self.heal_fx_timer = max(0.0, self.heal_fx_timer - dt)
        if not self.alive:
            self.bless_timer = 0.0
            self.regen_timer = 0.0
            self.stop_timer = 0.0
            self._regen_accum = 0.0
            return 0
        if self.stop_timer > 0.0:
            self.stop_timer = max(0.0, self.stop_timer - dt)
        if self.bless_timer > 0.0:
            self.bless_timer = max(0.0, self.bless_timer - dt)
        if self.shadow_ward_timer > 0.0:
            self.shadow_ward_timer = max(0.0, self.shadow_ward_timer - dt)
        if self.water_ward_timer > 0.0:
            self.water_ward_timer = max(0.0, self.water_ward_timer - dt)
        if self.fervor_timer > 0.0:
            self.fervor_timer = max(0.0, self.fervor_timer - dt)
        if self.enrage_timer > 0.0:
            self.enrage_timer = max(0.0, self.enrage_timer - dt)
            if self.enrage_timer <= 0.0:
                self.enrage_damage_bonus = 0
                self.enrage_speed_multiplier = 1.0
        if self.haste_timer > 0.0:
            self.haste_timer = max(0.0, self.haste_timer - dt)
            if self.haste_timer <= 0.0:
                self.haste_speed_multiplier = 1.0
        if self.bless_timer <= 0.0:
            self.bless_damage_bonus = 0
            self.bless_speed_multiplier = 1.0
        healed = 0
        if self.regen_timer > 0.0:
            self.regen_timer = max(0.0, self.regen_timer - dt)
            self._regen_accum += dt
            while self._regen_accum >= self.regen_tick_interval and self.regen_timer >= 0.0:
                self._regen_accum -= self.regen_tick_interval
                if self.hp < self.max_hp and self.regen_tick_hp > 0:
                    before = self.hp
                    self.hp = min(self.max_hp, self.hp + self.regen_tick_hp)
                    healed += self.hp - before
            if self.regen_timer <= 0.0:
                self._regen_accum = 0.0
                self.regen_tick_hp = 0
        return healed

    def pop_projectiles(self) -> list[MagicProjectile]:
        """Drain any newly fired projectiles queued by this monster during its AI tick."""
        if not self._pending_projectiles:
            return []
        out = list(self._pending_projectiles)
        self._pending_projectiles.clear()
        return out

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """Apply damage, provoke passive monsters into combat, and return `(damage_dealt, killed)`."""
        if not self.alive:
            return 0, False

        dmg = max(1, int(amount))
        actual = min(self.hp, dmg)
        self.hp -= actual
        self.engaged = True
        self.hit_flash_timer = 0.24

        dx = self.x - from_x
        dz = self.z - from_z
        dist = math.hypot(dx, dz)
        killed = self.hp <= 0
        if killed:
            self.stop_timer = 0.0
            self.death_timer = 0.0
            self.speed_ratio = 0.0
        if self.is_stopped:
            self.vx = 0.0
            self.vz = 0.0
        elif dist > 1e-4:
            self.vx = (dx / dist) * knockback
            self.vz = (dz / dist) * knockback
        return actual, killed

    def trigger_flee(self, from_x: float, from_z: float, duration: float = 4.5) -> None:
        """Cause this monster to bolt away from `(from_x, from_z)` for `duration` seconds."""
        if not self.alive:
            return
        self.engaged = False
        self.flee_timer = max(self.flee_timer, float(duration))
        self._flee_from_x = float(from_x)
        self._flee_from_z = float(from_z)

    def is_magic_exhausted(self) -> bool:
        """True if this caster has one or more `SpellSlot`s and every one of them is depleted (0 uses left)."""
        found_slot = False
        for val in self.__dict__.values():
            if hasattr(val, "is_depleted") and hasattr(val, "uses_remaining"):
                found_slot = True
                if not val.is_depleted:
                    return False
        return found_slot

    def should_engage_melee_fallback(self) -> bool:
        """True if a weapon-bearing caster (staff/wand/etc.) has exhausted its spells and should switch to melee."""
        return bool(self.has_melee_fallback_weapon and self.is_magic_exhausted())

    def step_flee_with_corner_guard(
        self,
        dt: float,
        wish_x: float,
        wish_z: float,
        speed: float,
        world,
    ) -> tuple[bool, float, float, float, float]:
        """Advance a fleeing/running step while cheaply detecting wall/corner pinning.

        Returns `(halt_run, new_x, new_z, used_dir_x, used_dir_z)`.
        If pinned against a wall or corner, randomly chooses (50/50) between:
          1. Halting the run/flee so the cornered monster stands its ground instead of stuttering.
          2. Committing to a single unobstructed tangent escape direction (locked, never oscillating).
        """
        if self._flee_lock_dir is not None:
            dir_x, dir_z = self._flee_lock_dir
        else:
            dir_x, dir_z = wish_x, wish_z
        step_d = max(1e-4, speed * dt)
        nx = self.x + dir_x * step_d
        nz = self.z + dir_z * step_d
        rx, rz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
        actual_d = math.hypot(rx - self.x, rz - self.z)

        if actual_d >= step_d * 0.35:
            self._wall_pin_timer = max(0.0, self._wall_pin_timer - dt * 2.0)
            return False, rx, rz, dir_x, dir_z

        # Blocked/pinned against a wall or corner
        self._wall_pin_timer += dt
        if self._wall_pin_timer < 0.12:
            return False, rx, rz, dir_x, dir_z

        self._wall_pin_timer = 0.0
        # 50% chance to halt the run immediately (backed into a wall/corner);
        # 50% chance to pick one clear escape direction and commit to it without oscillating.
        if self._rng.random() < 0.50:
            self._flee_lock_dir = None
            return True, self.x, self.z, dir_x, dir_z

        # Probe unobstructed wall-slide tangents (left, right, and slight forward-tangents)
        probe_d = max(0.75, speed * 0.35)
        cands = (
            (-wish_z, wish_x),
            (wish_z, -wish_x),
            (-wish_z * 0.8 + wish_x * 0.6, wish_x * 0.8 + wish_z * 0.6),
            (wish_z * 0.8 + wish_x * 0.6, -wish_x * 0.8 + wish_z * 0.6),
        )
        best_dir: tuple[float, float] | None = None
        best_clear = 0.0
        for cx, cz in cands:
            clen = max(1e-4, math.hypot(cx, cz))
            ux, uz = cx / clen, cz / clen
            px_t, pz_t = world.resolve_collisions(
                self.x + ux * probe_d,
                self.z + uz * probe_d,
                player_radius=self.collision_radius,
            )
            clear = math.hypot(px_t - self.x, pz_t - self.z)
            if clear > best_clear:
                best_clear = clear
                best_dir = (ux, uz)

        if best_dir is not None and best_clear >= probe_d * 0.45:
            self._flee_lock_dir = best_dir
            bx, bz = best_dir
            tx, tz = world.resolve_collisions(
                self.x + bx * step_d,
                self.z + bz * step_d,
                player_radius=self.collision_radius,
            )
            return False, tx, tz, bx, bz

        # Deeply cornered with no open escape tangent -> halt cleanly
        self._flee_lock_dir = None
        return True, self.x, self.z, dir_x, dir_z

    def water_speed_multiplier(self, world, x: float, z: float) -> float:
        """Return 0.65 when wading in water (matching player physics); 1.0 for floating or aquatic monsters."""
        if self.floats or self.aquatic:
            return 1.0
        _, in_w = world.sample_ground(x, z)
        return self.WATER_WADE_SPEED_MULTIPLIER if in_w else 1.0

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Advance monster AI, movement, collisions, and melee strikes. Returns damage dealt to player."""
        dt = min(dt, 0.05)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.is_stopped:
            self.vx = 0.0
            self.vz = 0.0
            return 0
        if self.attack_cooldown_timer > 0.0:
            self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        if self.flee_timer > 0.0:
            self.flee_timer = max(0.0, self.flee_timer - dt)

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

        if self.never_engages:
            self.engaged = False
        elif self.is_fleeing_combat and self.flee_timer > 0.0:
            self.engaged = False
        elif player_alive and self.temperament == "aggressive" and dist_p <= self.sight_range:
            self.engaged = True
        elif not player_alive or dist_p > self.leash_range or dist_home > self.leash_range * 1.4:
            self.engaged = False

        damage_to_player = 0
        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0

        if self.flee_timer > 0.0 and not self.engaged:
            fx = self.x - self._flee_from_x
            fz = self.z - self._flee_from_z
            fdist = math.hypot(fx, fz)
            if fdist < 1e-4:
                fx, fz, fdist = 1.0, 0.0, 1.0
            wish_x = fx / fdist
            wish_z = fz / fdist
            flee_spd = self.move_speed * self.flee_speed_multiplier * self.water_speed_multiplier(world, self.x, self.z)
            halt, rx, rz, ux, uz = self.step_flee_with_corner_guard(dt, wish_x, wish_z, flee_spd, world)
            if halt:
                self.flee_timer = 0.0
                self.is_fleeing_combat = False
                self._flee_lock_dir = None
                self.vx = self.vz = 0.0
                if not self.never_engages and player_alive and dist_p <= self.leash_range:
                    self.engaged = True
            else:
                wish_x, wish_z = ux, uz
                target_speed = self.move_speed * self.flee_speed_multiplier
                self.facing_deg = math.degrees(math.atan2(wish_x, wish_z))
        elif self.engaged and player_alive:
            self._flee_lock_dir = None
            self._wall_pin_timer = 0.0
            use_melee_fb = self.should_engage_melee_fallback()
            eff_range = self.melee_fallback_range if use_melee_fb else self.attack_range
            eff_cd = self.melee_fallback_cooldown if use_melee_fb else self.attack_cooldown
            eff_dmg = self.melee_fallback_damage if use_melee_fb else self.attack_damage
            if dist_p > 1e-4:
                self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
            if dist_p > eff_range * 0.86:
                wish_x = dx_p / max(1e-4, dist_p)
                wish_z = dz_p / max(1e-4, dist_p)
                target_speed = self.move_speed * (self.haste_speed_multiplier if self.is_hasted else 1.0)
            if dist_p <= eff_range and self.attack_cooldown_timer <= 0.0:
                self.attack_cooldown_timer = eff_cd
                self.attack_swing_timer = 0.30
                damage_to_player = eff_dmg + (self.enrage_damage_bonus if self.is_enraged else 0) + (self.bless_damage_bonus if self.is_blessed else 0)
        else:
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.65:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    ang = self._rng.uniform(0.0, 2.0 * math.pi)
                    rad = self._rng.uniform(1.2, 4.2)
                    self._wander_x = self.home_x + math.cos(ang) * rad
                    self._wander_z = self.home_z + math.sin(ang) * rad
                    self._wander_wait = self._rng.uniform(1.8, 4.5)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                diff = _wrap_deg(tgt_deg - self.facing_deg)
                self.facing_deg = _wrap_deg(self.facing_deg + diff * (1.0 - math.exp(-7.0 * dt)))

        target_speed *= self.water_speed_multiplier(world, self.x, self.z)

        blend = 1.0 - math.exp(-7.5 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
        gy, in_water = world.sample_ground(nx, nz)
        is_shallow_water = bool(getattr(world, "is_high_tide", False)) or (in_water and gy >= -0.35)
        if self.floats:
            blocked_by_water = False
        elif self.aquatic:
            blocked_by_water = not in_water
        else:
            blocked_by_water = in_water and not is_shallow_water
        if blocked_by_water or abs(gy - self.y) > 0.95:
            nx, nz = self.x, self.z
            self.vx *= -0.25
            self.vz *= -0.25
            gy = world.sample_ground(nx, nz)[0]
            if not self.engaged:
                self._wander_x, self._wander_z = self.home_x, self.home_z

        self.x, self.y, self.z = nx, gy, nz
        h_spd = math.hypot(self.vx, self.vz)
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.2:
            self.walk_phase += dt * (4.5 + h_spd * 1.65)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)

        return damage_to_player


# =============================================================================
# THIN 1-LEVEL MONSTER TAXONOMY (Monster -> Undead / Beast / Humanoid / Aquatic)
# =============================================================================

class Undead(Monster):
    """Risen undead creatures (`Skeleton`, `Zombie`, `Mage`): thrive indoors and outdoors."""

    family: str = "undead"
    indoor_allowed: bool = True


class Beast(Monster):
    """Wild outdoor fauna (`Badger`, future wolves/boars): outdoors-only, non-magical by default."""

    family: str = "beast"
    indoor_allowed: bool = False
    can_cast_magic: bool = False


class Humanoid(Monster):
    """Intelligent humanoid foes (future bandits, cultists, goblins)."""

    family: str = "humanoid"
    indoor_allowed: bool = True


class Fiend(Monster):
    """Summoned infernal & abyssal creatures (`BrimstoneImp`, `SootImp`, `Seer`): thrive in desecrated sanctuaries and dark rituals."""

    family: str = "fiend"
    indoor_allowed: bool = True


class Ooze(Monster):
    """Gelatinous, legless sliding creatures (`Ozone`, `InkBlot`): categorically slower than other monsters."""

    family: str = "ooze"
    indoor_allowed: bool = True

    @property
    def move_speed(self) -> float:
        base = 1.45
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.70


class Aquatic(Monster):
    """Water-dwelling creatures (future river/lake monsters): swim in water, never indoors."""

    family: str = "aquatic"
    indoor_allowed: bool = False
    aquatic: bool = True


class Critter(Monster):
    """Harmless ambient critters (`Penguin`, `Butterfly`): always passive and never engage the player."""

    family: str = "critter"
    indoor_allowed: bool = False
    can_cast_magic: bool = False
    never_engages: bool = True

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        # Critters are always passive regardless of caller argument
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="passive",
            facing_deg=facing_deg,
            seed=seed,
        )

    @property
    def attack_damage(self) -> int:
        return 0

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """Critters never turn hostile or retaliate even when bumped or hit."""
        actual, killed = super().take_damage(amount, from_x, from_z, knockback=knockback)
        self.engaged = False
        return actual, killed


def sync_player_allies_to_zone(
    *,
    player_x: float,
    player_z: float,
    player_facing_deg: float,
    dest_world,
    dest_monsters: list[Monster],
    source_monster_lists: Sequence[list[Monster]],
    explicit_allies: Sequence[Monster | None] = (),
) -> list[Monster]:
    """Gather all living player allies (mercenaries & friendly summons) across zones/rooms and place them in `dest_monsters`."""
    seen_ids: set[str] = set()
    allies: list[Monster] = []

    def _collect(m: Monster | None) -> None:
        if m is not None and getattr(m, "is_dissipating", False):
            m.hp = 0
            m.removed = True
            return
        if (
            m is None
            or not m.alive
            or m.removed
            or not getattr(m, "is_player_ally", False)
            or m.id in seen_ids
        ):
            return
        seen_ids.add(m.id)
        allies.append(m)

    for ea in explicit_allies:
        _collect(ea)
    for mlist in source_monster_lists:
        for m in mlist:
            _collect(m)
    for m in dest_monsters:
        _collect(m)

    # Remove gathered allies (and any dead/removed summons left in indoor companion lists) from all lists to avoid duplicates
    for mlist in (*source_monster_lists, dest_monsters):
        if not mlist:
            continue
        for idx in range(len(mlist) - 1, -1, -1):
            cand = mlist[idx]
            if cand.id in seen_ids:
                mlist.pop(idx)

    if not allies:
        return []

    yaw_rad = math.radians(player_facing_deg)
    fx, fz = math.sin(yaw_rad), math.cos(yaw_rad)
    rx, rz = math.cos(yaw_rad), -math.sin(yaw_rad)
    formation_offsets: tuple[tuple[float, float], ...] = (
        (1.15, -1.10),
        (1.15, 1.10),
        (-1.10, -1.15),
        (-1.10, 1.15),
        (0.20, -1.60),
        (0.20, 1.60),
    )

    for idx, ally in enumerate(allies):
        fwd_off, right_off = formation_offsets[idx % len(formation_offsets)]
        mx, mz = dest_world.resolve_collisions(
            player_x + fx * fwd_off + rx * right_off,
            player_z + fz * fwd_off + rz * right_off,
            player_radius=ally.collision_radius,
        )
        if math.hypot(mx - player_x, mz - player_z) < 0.55:
            mx, mz = dest_world.resolve_collisions(
                player_x + fx * fwd_off - rx * right_off,
                player_z + fz * fwd_off - rz * right_off,
                player_radius=ally.collision_radius,
            )
        my, _ = dest_world.sample_ground(mx, mz)
        ally.x, ally.y, ally.z = mx, my, mz
        ally.facing_deg = player_facing_deg
        ally.vx = 0.0
        ally.vz = 0.0
        ally.engaged = False
        dest_monsters.append(ally)

    return allies
