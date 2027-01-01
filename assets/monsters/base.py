"""Abstract `Monster` base class for mesa-adventure."""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence

from assets.magic import MagicProjectile
from core.status_effects import FRAILTY_DAMAGE_BONUS, SLEEP_WAKE_BONUS
from core.steering import clear_distance, face_detour, nav_of, steer_step
from world import farshore_data as farshore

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
    # Magic (non-physical) damage that would hit this monster is reflected onto its caster instead (see Cobalt Demon).
    reflects_magic: bool = False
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
    # Level taxonomy metadata (optional per-species overrides; defaults come from `core.leveling.MONSTER_TAXONOMY`).
    # Subclasses that omit `max_hp` / `attack_damage` inherit formula-driven stats from `monster_stat_budget(...)`.
    # Existing subclasses keep their hand-tuned stats as the canonical anchor at `base_level` and scale smoothly
    # via `level_scale_factors(base_level, self.level)` whenever spawned/scaled to another level.
    base_level: int | None = None
    level_range: tuple[int, int] | None = None
    combat_role: str = "standard"
    monster_rank: str = "standard"
    uses_character_progression: bool = False

    def __init_subclass__(cls, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
        if getattr(cls, "uses_character_progression", False):
            return
        if "max_hp" in cls.__dict__:
            raw_hp = cls.__dict__["max_hp"]
            if isinstance(raw_hp, property) and raw_hp.fget is not None and not getattr(raw_hp.fget, "_level_scaled", False):
                orig_fget = raw_hp.fget

                def _scaled_max_hp(self, _orig=orig_fget) -> int:
                    base = _orig(self)
                    scale = getattr(self, "_hp_scale", 1.0)
                    if scale == 1.0:
                        return base
                    return max(1, int(round(base * scale)))

                _scaled_max_hp._level_scaled = True  # type: ignore[attr-defined]
                cls.max_hp = property(_scaled_max_hp, raw_hp.fset, raw_hp.fdel, raw_hp.__doc__)
        if "attack_damage" in cls.__dict__:
            raw_dmg = cls.__dict__["attack_damage"]
            if isinstance(raw_dmg, property) and raw_dmg.fget is not None and not getattr(raw_dmg.fget, "_level_scaled", False):
                orig_dmg_fget = raw_dmg.fget

                def _scaled_attack_damage(self, _orig=orig_dmg_fget) -> int:
                    base = _orig(self)
                    if base <= 0:
                        return 0
                    scale = getattr(self, "_dmg_scale", 1.0)
                    if scale == 1.0:
                        return base
                    return max(1, int(round(base * scale)))

                _scaled_attack_damage._level_scaled = True  # type: ignore[attr-defined]
                cls.attack_damage = property(_scaled_attack_damage, raw_dmg.fset, raw_dmg.fdel, raw_dmg.__doc__)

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
        """Set up position, level taxonomy, combat timers and status effects. `temperament` must be passive or aggressive."""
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

        # Resolve species level taxonomy once at spawn (zero per-frame overhead).
        from core.leveling import MONSTER_TAXONOMY, monster_taxonomy_for

        self._hp_scale: float = 1.0
        self._dmg_scale: float = 1.0
        if self.species_id in MONSTER_TAXONOMY or self.base_level is not None or self.never_engages:
            self._level_spec = monster_taxonomy_for(
                self.species_id,
                never_engages=self.never_engages,
                base_level=self.base_level,
                level_range=self.level_range,
                role=self.combat_role,
                rank=self.monster_rank,
            )
        else:
            # Custom unregistered subclass without `base_level`: infer from its own baseline stats.
            self._level = 1
            self._level_spec = monster_taxonomy_for(
                self.species_id,
                max_hp=self.max_hp,
                attack_damage=self.attack_damage,
                never_engages=self.never_engages,
                role=self.combat_role,
                rank=self.monster_rank,
            )
        self._level: int = self._level_spec.base_level
        self._xp_reward: int = self._level_spec.base_xp

        self.hp: int = self.max_hp
        self.engaged: bool = False
        self.walk_phase: float = 0.0
        self.speed_ratio: float = 0.0

        self.hit_flash_timer: float = 0.0
        self.attack_cooldown_timer: float = 0.0
        self.attack_swing_timer: float = 0.0
        self.brawl_timer: float = 0.0  # above zero while `core/cinder_life.py` moves this monster (street fights, bell)
        # Active shield blocking (only meaningful for subclasses that carry a shield).
        self.shield_raise: float = 0.0  # 0 = lowered, 1 = fully raised (animation + block eligibility)
        self.guard_hold_timer: float = 0.0  # keeps the guard up briefly after fighting/being hit
        self.last_blocked: bool = False
        self.guard_wants_up: bool = True  # periodic raise/skip decision (see tick_shield_guard)
        self.guard_decide_timer: float = 0.0
        self.flee_timer: float = 0.0
        self.is_fleeing_combat: bool = False
        self._flee_from_x: float = 0.0
        self._flee_from_z: float = 0.0
        self._wall_pin_timer: float = 0.0
        self._flee_lock_dir: tuple[float, float] | None = None
        self.death_timer: float = 0.0
        # Fallen player-ally KO collapse (`core/ko_pose.py`): style "" means no collapse animation.
        self.ko_style: str = ""
        self.ko_timer: float = 0.0
        self.removed: bool = False
        self._pending_projectiles: list[MagicProjectile] = []

        # Companion / Summon / Mercenary faction state (inverted targeting when is_player_ally=True)
        self.is_player_ally: bool = False
        self.is_summoned: bool = False
        self.is_mercenary: bool = False
        self.summoner_id: str | None = None
        self._follow_catching_up: bool = False
        self._follow_vx: float = 0.0
        self._follow_vz: float = 0.0
        self._combat_nudge_v: float = 0.0
        self.summon_lifetime: float | None = None
        self.summon_materialize_timer: float = 0.0
        self.summon_dissipate_timer: float = 0.0
        self.is_dissipating: bool = False
        self.errand_fade: float = 1.0  # mercenary errand visibility (1.0 = visible, 0.0 = invisible); see core/merc_errand.py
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
        self.fire_ward_timer: float = 0.0
        self.element_wards: dict[str, list] = {}  # element -> [seconds left, rank tier]
        self.barrier_timer: float = 0.0
        self.barrier_hp: int = 0
        self.stoneskin_timer: float = 0.0
        self.stoneskin_reduction: int = 0
        self.water_walk_timer: float = 0.0
        self._loadout: list | None = None  # extra SpellSlots, built on first use (assets/monsters/loadouts.py)
        self.fervor_timer: float = 0.0
        self.enrage_timer: float = 0.0
        self.enrage_damage_bonus: int = 0
        self.enrage_speed_multiplier: float = 1.0
        self.haste_timer: float = 0.0
        self.haste_speed_multiplier: float = 1.0
        self.stop_timer: float = 0.0
        self.slow_timer: float = 0.0
        self.slow_speed_multiplier: float = 1.0
        # Affliction spells (core/status_effects.py): one timer per status.
        self.poison_timer: float = 0.0
        self.poison_damage: float = 0.0
        self.poison_interval: float = 1.0
        self.poison_owner_id: str = ""
        self._poison_accum: float = 0.0
        self.frailty_timer: float = 0.0
        self.silence_timer: float = 0.0
        self.sleep_timer: float = 0.0
        # Persistent Bardic Song aura fields (refreshed by an active living Bard mercenary)
        self.active_song_id: str = ""
        self.song_resist_bonus: float = 0.0
        self.song_damage_bonus: int = 0
        self.song_immunities: frozenset[str] = frozenset()
        self.song_stat_deltas: dict[str, int] = {}
        self.dread_timer: float = 0.0
        self.dread_from: tuple[float, float] = (0.0, 0.0)
        self.turn_timer: float = 0.0  # Turn Undead: holy light drives it off (`apply_turn`)
        self.turn_from: tuple[float, float] = (0.0, 0.0)
        self.charm_timer: float = 0.0
        self._charm_was_ally: bool = False
        self.status_slots: list = []  # SpellSlots of affliction spells this monster casts (see `try_cast_status`)
        self.status_killed: bool = False  # set when a poison tick killed this monster (the controller pays out once)

        import zlib

        self._rng = random.Random(int(seed) ^ zlib.crc32(str(monster_id).encode("utf-8")))
        self._wander_x: float = x
        self._wander_z: float = z
        self._wander_wait: float = self._rng.uniform(0.8, 2.6)
        # `(edge_x, edge_z, pond_x, pond_z)` of the water this animal walks down to, if it has one.
        self.drink_spot: tuple[float, float, float, float] | None = None
        self.is_drinking: bool = False

    @property
    @abstractmethod
    def species_id(self) -> str:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    def max_hp(self) -> int:
        from core.leveling import monster_stat_budget

        spec = getattr(self, "_level_spec", None)
        lvl = getattr(self, "_level", self.base_level or 1)
        role = spec.role if spec is not None else self.combat_role
        rank = spec.rank if spec is not None else self.monster_rank
        return monster_stat_budget(lvl, role=role, rank=rank)[0]

    @property
    def move_speed(self) -> float:
        return 2.75 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.25

    @property
    def wander_reach(self) -> float:
        """Farthest an idle creature strolls from its home."""
        return 4.2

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
        from core.leveling import monster_stat_budget

        spec = getattr(self, "_level_spec", None)
        lvl = getattr(self, "_level", self.base_level or 1)
        role = spec.role if spec is not None else self.combat_role
        rank = spec.rank if spec is not None else self.monster_rank
        return monster_stat_budget(lvl, role=role, rank=rank)[1]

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
    def level(self) -> int:
        return self._level

    @property
    def level_spec(self):
        return self._level_spec

    @property
    def level_tier(self):
        from core.leveling import tier_for_level

        return tier_for_level(self._level, ambient=self._level_spec.is_ambient)

    @property
    def xp_reward(self) -> int:
        return self._xp_reward

    def set_level(self, level: int, *, heal_to_full: bool = True) -> None:
        """Scale this monster instance to `level` relative to its species' `base_level` anchor.

        Setting `level == base_level` restores exact `(1.0, 1.0)` unscaled anchor stats.
        """
        if self.uses_character_progression:
            return
        from core.leveling import MAX_LEVEL, MIN_LEVEL, level_scale_factors, monster_xp_for_level

        new_lvl = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
        self._level = new_lvl
        self._hp_scale, self._dmg_scale = level_scale_factors(self._level_spec.base_level, new_lvl)
        self._xp_reward = monster_xp_for_level(new_lvl, self._level_spec.rank)
        if heal_to_full:
            self.hp = self.max_hp
        else:
            self.hp = min(self.hp, self.max_hp)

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

    @property
    def is_fire_warded(self) -> bool:
        return self.fire_ward_timer > 0.0

    def apply_fire_ward(self, duration: float = 300.0) -> None:
        """Apply Ward: Fire (rising crimson/amber ring) to this monster."""
        if not self.alive or not self.is_spell_targetable:
            return
        self.fire_ward_timer = max(self.fire_ward_timer, float(duration))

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
    def enrage_factor(self) -> float:
        """Movement-speed factor from Enrage (1.0 when not enraged)."""
        return self.enrage_speed_multiplier if self.is_enraged else 1.0

    @property
    def is_hasted(self) -> bool:
        return self.alive and self.haste_timer > 0.0

    @property
    def is_slowed(self) -> bool:
        """True while Adept's Slow weighs this monster down."""
        return self.alive and self.slow_timer > 0.0

    @property
    def slow_factor(self) -> float:
        """Movement-speed factor from Adept's Slow (1.0 when not slowed; 0.5 = half speed)."""
        return self.slow_speed_multiplier if self.is_slowed else 1.0

    @property
    def time_affinity(self) -> float:
        """Elemental multiplier for Time magic (>1 = weak: Stop/Slow last longer and Slow bites harder; <1 = resists)."""
        from core.elements import elemental_multiplier

        return elemental_multiplier(self, "time")

    def apply_slow(self, duration: float = 5.0, speed_multiplier: float = 0.5) -> bool:
        """Apply Adept's Slow: scale movement speed by `speed_multiplier` for `duration` seconds.

        Re-casting refreshes the duration and keeps the stronger (lower) multiplier. Returns False
        for dead or non-targetable monsters.
        """
        if not self.alive or not self.is_spell_targetable:
            return False
        t_aff = self.time_affinity
        duration = float(duration) * t_aff
        mult = max(0.05, min(1.0, 1.0 - (1.0 - float(speed_multiplier)) * t_aff))
        if self.is_slowed:
            mult = min(mult, self.slow_speed_multiplier)
        self.slow_timer = max(self.slow_timer, float(duration))
        self.slow_speed_multiplier = mult
        return True

    @property
    def is_stopped(self) -> bool:
        """True while completely immobilized: frozen by Archmage's Stop or put to sleep by Adept's Lullaby."""
        return self.alive and (self.stop_timer > 0.0 or self.sleep_timer > 0.0)

    # ---- affliction spells -------------------------------------------------
    @property
    def is_poisoned(self) -> bool:
        return self.alive and self.poison_timer > 0.0

    @property
    def is_frail(self) -> bool:
        return self.alive and self.frailty_timer > 0.0

    @property
    def is_silenced(self) -> bool:
        return self.alive and self.silence_timer > 0.0

    @property
    def is_asleep(self) -> bool:
        return self.alive and self.sleep_timer > 0.0

    @property
    def is_dreading(self) -> bool:
        return self.alive and self.dread_timer > 0.0

    @property
    def is_turned(self) -> bool:
        return self.alive and self.turn_timer > 0.0

    @property
    def is_charmed(self) -> bool:
        return self.alive and self.charm_timer > 0.0

    def apply_poison(self, duration: float, damage: float = 2.0, interval: float = 1.0, owner_id: str = "") -> bool:
        """Venom: `damage` nature HP every `interval` seconds for `duration` (refresh, never stack)."""
        if not self.alive or not self.is_spell_targetable:
            return False
        self.poison_timer = max(self.poison_timer, float(duration))
        self.poison_damage = max(self.poison_damage, float(damage))
        self.poison_interval = max(0.25, float(interval))
        self.poison_owner_id = owner_id or self.poison_owner_id
        return True

    def apply_frailty(self, duration: float) -> bool:
        if not self.alive or not self.is_spell_targetable:
            return False
        self.frailty_timer = max(self.frailty_timer, float(duration))
        return True

    def apply_silence(self, duration: float) -> bool:
        if not self.alive or not self.is_spell_targetable:
            return False
        self.silence_timer = max(self.silence_timer, float(duration))
        if hasattr(self, "channel_timer"):
            self.channel_timer = 0.0
        self._bind_silence()
        return True

    def _bind_silence(self) -> None:
        """Point every `SpellSlot` this monster owns back at it, so Silence blocks spells (never thrown/physical attacks)."""
        for val in list(self.__dict__.values()):
            if isinstance(val, dict):
                items = val.values()
            else:
                items = val if isinstance(val, (list, tuple)) else (val,)
            for slot in items:
                if hasattr(slot, "silence_owner"):
                    slot.silence_owner = self

    def apply_sleep(self, duration: float) -> bool:
        """Lullaby: freeze like Stop, but the next hit wakes (and is amplified). Never provokes the target."""
        if not self.alive or not self.is_spell_targetable:
            return False
        self.sleep_timer = max(self.sleep_timer, float(duration))
        self.vx = 0.0
        self.vz = 0.0
        if hasattr(self, "channel_timer"):
            self.channel_timer = 0.0
        return True

    def apply_dread(self, duration: float, from_x: float | None = None, from_z: float | None = None) -> bool:
        """Dread: bolt away from the caster for the whole duration (refreshes the flee each tick)."""
        if not self.alive or not self.is_spell_targetable:
            return False
        self.dread_timer = max(self.dread_timer, float(duration))
        if from_x is not None and from_z is not None:
            self.dread_from = (float(from_x), float(from_z))
        fx, fz = self.dread_from
        self.trigger_flee(fx, fz, duration=float(duration))
        return True

    def apply_turn(self, duration: float, from_x: float, from_z: float) -> bool:
        """Turn Undead: bolt from the holy light. Kept apart from Dread, which undead are immune to."""
        if not self.alive or not self.is_spell_targetable:
            return False
        self.turn_timer = max(self.turn_timer, float(duration))
        self.turn_from = (float(from_x), float(from_z))
        self.trigger_flee(from_x, from_z, duration=float(duration))
        return True

    def apply_charm(self, duration: float) -> bool:
        """Charm: switch sides until the timer ends (a hostile fights for the player; a player summon turns on them)."""
        if not self.alive or not self.is_spell_targetable:
            return False
        if self.charm_timer <= 0.0:
            self._charm_was_ally = bool(self.is_player_ally)
            self._charm_was_engaged = bool(self.engaged)
            self.is_player_ally = not self._charm_was_ally
            self.engaged = not self.is_player_ally  # a fresh enemy immediately goes for the player
        self.charm_timer = max(self.charm_timer, float(duration))
        return True

    def break_charm(self) -> None:
        """End Charm now: the monster returns to its original side."""
        if self.charm_timer <= 0.0:
            return
        self.charm_timer = 0.0
        self.is_player_ally = self._charm_was_ally
        self.engaged = not self.is_player_ally and self._charm_was_engaged

    def tick_status_effects(self, dt: float) -> int:
        """Advance affliction timers; returns poison HP lost this frame. Sets `status_killed` on a lethal tick."""
        dt = max(0.0, min(dt, 0.05))
        if not self.alive:
            return 0
        lost = 0
        if self.frailty_timer > 0.0:
            self.frailty_timer = max(0.0, self.frailty_timer - dt)
        if self.silence_timer > 0.0:
            self.silence_timer = max(0.0, self.silence_timer - dt)
            if hasattr(self, "cast_gcd"):
                self.cast_gcd = max(float(self.cast_gcd), 0.2)  # SpellSlot.can_cast honours the shared cast GCD
            self._bind_silence()  # slots created mid-silence are muted too
        if self.sleep_timer > 0.0:
            self.sleep_timer = max(0.0, self.sleep_timer - dt)
        if self.dread_timer > 0.0:
            self.dread_timer = max(0.0, self.dread_timer - dt)
            if self.flee_timer < 0.5 and self.dread_timer > 0.0:
                self.trigger_flee(self.dread_from[0], self.dread_from[1], duration=min(1.5, self.dread_timer))
        if self.turn_timer > 0.0:
            self.turn_timer = max(0.0, self.turn_timer - dt)
        if self.charm_timer > 0.0:
            self.charm_timer = max(0.0, self.charm_timer - dt)
            if self.charm_timer <= 0.0:
                self.charm_timer = 1e-6
                self.break_charm()
        if self.poison_timer > 0.0:
            self.poison_timer = max(0.0, self.poison_timer - dt)
            self._poison_accum += dt
            while self._poison_accum >= self.poison_interval and self.hp > 0:
                self._poison_accum -= self.poison_interval
                tick = min(self.hp, max(1, int(round(self.poison_damage))))
                self.hp -= tick
                lost += tick
                self.hit_flash_timer = max(self.hit_flash_timer, 0.18)
            if self.hp <= 0:
                self.hp = 0
                self.status_killed = True
                self.death_timer = 0.0
                self.speed_ratio = 0.0
                self.poison_timer = 0.0
            if self.poison_timer <= 0.0:
                self._poison_accum = 0.0
                self.poison_damage = 0.0
        return lost

    def try_cast_status(self, dt: float, tx: float, tz: float, player_alive: bool = True, *, wanted=None) -> list:
        """Pick one ready affliction spell in `status_slots` (within range, `wanted(spell)` true) and spend a charge."""
        slots = self.status_slots
        if not slots:
            return []
        dt = min(dt, 0.05)
        for sl in slots:
            if sl.gcd_owner is None:
                sl.gcd_owner = self
            sl.tick(dt)
        if not self.alive or not player_alive or not self.engaged or self.is_stopped or self.is_silenced:
            return []
        dist = math.hypot(tx - self.x, tz - self.z)
        for sl in slots:
            if not sl.can_cast or dist > float(sl.attack.cast_range):
                continue
            if wanted is not None and not wanted(sl.attack):
                continue
            sl.uses_remaining = max(0, sl.uses_remaining - 1)
            sl.cooldown_timer = float(sl.attack.cooldown)
            if hasattr(self, "cast_anim_timer"):
                self.cast_anim_timer = 0.5
            return [sl.attack]
        return []

    def apply_stop(self, duration: float = 5.0) -> bool:
        """Freeze this monster/companion in place in its current state for `duration` seconds."""
        if not self.alive or not self.is_spell_targetable:
            return False
        self.stop_timer = max(self.stop_timer, float(duration) * self.time_affinity)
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
        return bool(other.is_player_ally) == bool(getattr(self, "is_player_ally", False))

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
                or m.family in ("critter", "destructible")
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
            self.sleep_timer = 0.0
            self.poison_timer = 0.0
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
        if self.fire_ward_timer > 0.0:
            self.fire_ward_timer = max(0.0, self.fire_ward_timer - dt)
        for ward in self.element_wards.values():
            ward[0] = max(0.0, ward[0] - dt)
        self.barrier_timer = max(0.0, self.barrier_timer - dt)
        self.stoneskin_timer = max(0.0, self.stoneskin_timer - dt)
        if self.water_walk_timer > 0.0:
            self.water_walk_timer = max(0.0, self.water_walk_timer - dt)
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
        if self.slow_timer > 0.0:
            self.slow_timer = max(0.0, self.slow_timer - dt)
            if self.slow_timer <= 0.0:
                self.slow_speed_multiplier = 1.0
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

    def apply_song_aura(self, spell) -> None:
        """Apply a persistent Bardic Song aura to this friendly companion."""
        if spell is None:
            self.clear_song_aura()
            return
        self.active_song_id = str(getattr(spell, "id", "") or "")
        self.song_resist_bonus = max(0.0, float(getattr(spell, "song_resist_bonus", 0.0) or 0.0))
        self.song_damage_bonus = int(getattr(spell, "song_damage_bonus", 0) or 0)
        imm = frozenset(str(k).lower() for k in (getattr(spell, "song_immunities", ()) or ()))
        self.song_immunities = imm
        self.song_stat_deltas = {
            str(k).lower(): int(v) for k, v in (getattr(spell, "song_stat_deltas", {}) or {}).items()
        }
        # Cleanse any active affliction the Song grants immunity to
        if "poison" in imm:
            self.poison_timer = 0.0
        if "sleep" in imm:
            self.sleep_timer = 0.0
        if "dread" in imm:
            self.dread_timer = 0.0
        if "charm" in imm and getattr(self, "charm_timer", 0.0) > 0.0:
            if hasattr(self, "break_charm"):
                self.break_charm()
            else:
                self.charm_timer = 0.0

    def clear_song_aura(self) -> None:
        """Clear any persistent Bardic Song aura on this companion."""
        self.active_song_id = ""
        self.song_resist_bonus = 0.0
        self.song_damage_bonus = 0
        self.song_immunities = frozenset()
        self.song_stat_deltas = {}

    def song_damage_for(self, kind: str = "melee") -> int:
        """Bardic Song damage bonus for an attack of `kind` ("melee" / "ranged" / "spell").

        Mirrors the player's treatment: the Song's flat damage bonus plus +1 per +3 of the matching stat
        (STR melee, DEX ranged, MAG spell; see `CharacterStats.melee_damage_bonus`).
        """
        if not self.active_song_id:
            return 0
        key = {"melee": "strength", "ranged": "dexterity", "spell": "magic"}.get(kind, "strength")
        delta = int(self.song_stat_deltas.get(key, 0))
        return int(self.song_damage_bonus) + (delta // 3 if delta >= 0 else -((-delta) // 4))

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
        if self.frailty_timer > 0.0:
            dmg = max(dmg + 1, int(round(dmg * (1.0 + FRAILTY_DAMAGE_BONUS))))
        woke = self.sleep_timer > 0.0
        if woke:  # rude awakening: the first blow lands harder and ends the nap
            self.sleep_timer = 0.0
            dmg = max(dmg + 1, int(round(dmg * (1.0 + SLEEP_WAKE_BONUS))))
        if self.barrier_timer > 0.0 and self.barrier_hp > 0:
            soaked = min(dmg, self.barrier_hp)
            self.barrier_hp -= soaked
            dmg -= soaked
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

    @property
    def is_barriered(self) -> bool:
        return self.barrier_timer > 0.0

    @property
    def is_stoneskinned(self) -> bool:
        return self.stoneskin_timer > 0.0

    @property
    def is_water_walking(self) -> bool:
        return self.water_walk_timer > 0.0

    def apply_element_ward(self, element: str, tier: int, duration: float) -> None:
        old = self.element_wards.get(element, [0.0, 0])
        self.element_wards[element] = [max(old[0], float(duration)), max(old[1] if old[0] > 0.0 else 0, int(tier))]

    def apply_barrier(self, hp: int = 10, duration: float = 60.0) -> None:
        self.barrier_hp = max(self.barrier_hp if self.barrier_timer > 0.0 else 0, int(hp))
        self.barrier_timer = max(self.barrier_timer, float(duration))

    def apply_stoneskin(self, reduction: int = 2, duration: float = 120.0) -> None:
        self.stoneskin_reduction = int(reduction)
        self.stoneskin_timer = max(self.stoneskin_timer, float(duration))

    def apply_water_walk(self, duration: float = 180.0) -> None:
        if not self.alive or not self.is_spell_targetable:
            return
        self.water_walk_timer = max(self.water_walk_timer, float(duration))

    def water_surface_y(self, world, x: float, z: float, gy: float, in_water: bool) -> float:
        """Lift ground height to the water surface when Water Walking over overworld water."""
        if not in_water or not self.is_water_walking:
            return gy
        from world.overworld_data import WorldData, sample_water_level

        if isinstance(world, WorldData):
            return max(gy, float(sample_water_level(x, z)))
        return gy

    @property
    def loadout_slots(self) -> list:
        if self._loadout is None:
            from assets.magic import SPELL_CATALOG, SpellSlot
            from assets.monsters.loadouts import LOADOUTS

            self._loadout = []
            for spell_id, charges in LOADOUTS.get(self.species_id, ()):
                slot = SpellSlot(SPELL_CATALOG[spell_id], max_uses=charges, recharge_seconds=None)
                slot.silence_owner = self
                self._loadout.append(slot)
        return self._loadout

    def try_cast_loadout(
        self,
        dt: float,
        tx: float,
        ty: float,
        tz: float,
        player_alive: bool = True,
        has_sight: Callable[[], bool] | None = None,
    ) -> tuple[list, list]:
        """Cast at most one ready loadout spell; returns `(projectiles, hazards)`.

        `has_sight` is asked only when a spell is ready and in range, because a line-of-sight trace is far
        costlier than every other check here. Cooldowns tick either way.
        """
        slots = self.loadout_slots
        for slot in slots:
            slot.tick(dt)
        if not slots or not self.alive or not player_alive or not self.engaged or self.is_stopped:
            return [], []
        dist = math.hypot(tx - self.x, tz - self.z)
        for slot in slots:
            spell = slot.attack
            if not slot.can_cast or dist > spell.cast_range or dist < 2.0:
                continue
            if has_sight is not None and not has_sight():
                return [], []
            slot.uses_remaining -= 1
            for other in slots:
                other.cooldown_timer = max(other.cooldown_timer, 4.0)
            self.facing_deg = math.degrees(math.atan2(tx - self.x, tz - self.z))
            self.attack_swing_timer = 0.40
            if spell.school == "hazard":
                return [], [spell.spawn_hazard(self.id, self.name, (tx, ty, tz), slot.uses_remaining + 1)]
            origin = (self.x, self.y + 1.3, self.z)
            return spell.cast(self.id, self.name, origin, (tx, ty + 1.0, tz), slot.uses_remaining + 1), []
        return [], []

    def soften_melee(self, amount: int) -> int:
        """Damage a physical melee blow is reduced to before `take_damage` (ranged and spell hits skip this)."""
        return amount

    def trigger_flee(self, from_x: float, from_z: float, duration: float = 4.5) -> None:
        """Cause this monster to bolt away from `(from_x, from_z)` for `duration` seconds."""
        if not self.alive:
            return
        self.engaged = False
        self.flee_timer = max(self.flee_timer, float(duration))
        self._flee_from_x = float(from_x)
        self._flee_from_z = float(from_z)

    def step_terror(self, dt: float, world) -> None:
        """One frame of bolting from Dread or Turn Undead; replaces the species AI so nothing re-engages mid-terror."""
        self.engaged = False
        self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        self.flee_timer = max(0.0, self.flee_timer - dt)
        from_x, from_z = self.dread_from if self.dread_timer > 0.0 else self.turn_from
        fx, fz = self.x - from_x, self.z - from_z
        dist = math.hypot(fx, fz)
        if dist < 1e-4:
            fx, fz, dist = 1.0, 0.0, 1.0
        speed = self.move_speed * self.flee_speed_multiplier * self.water_speed_multiplier(world, self.x, self.z)
        halt, nx, nz, ux, uz = self.step_flee_with_corner_guard(dt, fx / dist, fz / dist, speed, world)
        self.vx = self.vz = 0.0
        self.speed_ratio = 0.0
        if halt:
            return
        if hasattr(type(world), "sample_ground_3d"):
            gy, in_water = world.sample_ground_3d(nx, nz, self.y)
        else:
            gy, in_water = world.sample_ground(nx, nz)
        gy = self.water_surface_y(world, nx, nz, gy, in_water)
        if self.is_water_blocked(world, gy, in_water) or abs(gy - self.y) > 0.95:
            return  # cornered at deep water or a drop
        self.x, self.y, self.z = nx, gy, nz
        self.facing_deg = math.degrees(math.atan2(ux, uz))
        self.speed_ratio = 1.0
        self.walk_phase = (self.walk_phase + dt * (4.5 + speed * 1.65)) % math.tau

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

    def _cast_allied_war_chant(
        self,
        monsters: list[Monster],
        *,
        chant_range: float,
        anim_seconds: float = 0.75,
        require_self_engaged: bool = True,
        exclude_never_engages: bool = False,
        extra_ready: bool = True,
    ) -> list[tuple[Any, list[Monster]]]:
        """Shared alternating Archmage's Enrage / Archmage's Haste AoE war chant across allied monsters."""
        if not self.alive or (require_self_engaged and not self.engaged):
            return []
        allies = [
            m
            for m in monsters
            if m is not self
            and m.alive
            and not m.removed
            and m.is_spell_targetable
            and (not exclude_never_engages or not m.never_engages)
            and self.is_friendly_monster(m)
            and m.family != "critter"
            and m.species_id != "loot_chest"
            and math.hypot(m.x - self.x, m.z - self.z) <= chant_range
        ]
        if not allies:
            return []
        if not require_self_engaged and not (extra_ready or any(a.engaged for a in allies)):
            return []

        enrage_slot = getattr(self, "enrage_slot", None)
        haste_slot = getattr(self, "haste_slot", None)
        next_enrage = bool(getattr(self, "_next_chant_enrage", True))
        order = ("enrage", "haste") if next_enrage else ("haste", "enrage")
        for kind in order:
            if kind == "enrage" and enrage_slot is not None and enrage_slot.can_cast:
                sp = enrage_slot.attack
                if all(a.is_enraged for a in allies):
                    continue
                enrage_slot.uses_remaining -= 1
                enrage_slot.cooldown_timer = sp.cooldown
                for ally in allies:
                    ally.apply_enrage(
                        duration=sp.buff_duration,
                        damage_bonus=sp.damage_bonus,
                        speed_multiplier=sp.speed_multiplier,
                    )
                self._next_chant_enrage = False
                self.buff_cast_anim_timer = anim_seconds
                return [(sp, allies)]
            if kind == "haste" and haste_slot is not None and haste_slot.can_cast:
                sp = haste_slot.attack
                if all(a.is_hasted for a in allies):
                    continue
                haste_slot.uses_remaining -= 1
                haste_slot.cooldown_timer = sp.cooldown
                for ally in allies:
                    ally.apply_haste(duration=sp.buff_duration, speed_multiplier=sp.speed_multiplier)
                self._next_chant_enrage = True
                self.buff_cast_anim_timer = anim_seconds
                return [(sp, allies)]
        return []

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

    def is_water_blocked(self, world, gy: float, in_water: bool) -> bool:
        """True if this monster cannot stand on ground sampled as `(gy, in_water)`: shallows can be waded, deep water not."""
        if self.floats or self.is_water_walking:
            return False
        if self.aquatic:
            return not in_water
        if not in_water or gy >= -0.35 or getattr(world, "is_high_tide", False):
            return False
        return not farshore.in_flats(self.x, self.z)  # no tide in the Drowning Flats is too deep to wade

    def pick_wander_spot(self, world, min_r: float, max_r: float) -> tuple[float, float]:
        """Random stroll target around home whose straight path stays out of deep water (else stay put)."""
        for _ in range(5):
            ang = self._rng.uniform(0.0, 2.0 * math.pi)
            rad = self._rng.uniform(min_r, max_r)
            tx = self.home_x + math.cos(ang) * rad
            tz = self.home_z + math.sin(ang) * rad
            steps = max(1, math.ceil(math.hypot(tx - self.x, tz - self.z) / 0.8))
            if not any(
                self.is_water_blocked(
                    world, *world.sample_ground(self.x + (tx - self.x) * i / steps, self.z + (tz - self.z) * i / steps)
                )
                for i in range(1, steps + 1)
            ):
                return tx, tz
        return self.x, self.z

    def steer(self, world, nx: float, nz: float, dt: float) -> tuple[float, float]:
        """Collision-resolved step toward `(nx, nz)` that never keeps pushing at an obstacle (`core/steering.py`).

        A fighter is led round whatever is in its way; a stroller gives up on that spot and goes somewhere else.
        Use this instead of `world.resolve_collisions` for every walking step in `update_ai`.
        """
        nav = nav_of(self)
        if self.flee_timer > 0.0 and not self.engaged:  # `step_flee_with_corner_guard` handles walls while bolting
            nav.pace = 1.0
            if hasattr(type(world), "resolve_collisions_3d"):
                return world.resolve_collisions_3d(nx, nz, self.y, player_radius=self.collision_radius)
            return world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
        x, z = steer_step(self, world, nx, nz, dt, self.collision_radius, detour=self.engaged)
        if self.engaged:
            if math.cos(math.radians(nav.wish_deg - self.facing_deg)) > 0.3:  # not while backing away
                face_detour(self)
        elif nav.stuck:
            self.reroute_wander(world)
        return x, z

    def reroute_wander(self, world, near: float = 1.2) -> None:
        """Give up on an unreachable stroll target: turn back or aside along open ground, staying near home."""
        back = math.atan2(self.x - self._wander_x, self.z - self._wander_z)
        best, best_home = None, 1e9
        for _ in range(12):
            ang = back + math.radians(self._rng.uniform(-115.0, 115.0))
            ux, uz = math.sin(ang), math.cos(ang)
            room = clear_distance(self, world, ux, uz, self._rng.uniform(near, max(near, 3.6)), self.collision_radius)
            if room < near * 0.6:
                continue
            tx, tz = self.x + ux * room, self.z + uz * room
            home_d = math.hypot(tx - self.home_x, tz - self.home_z)
            if home_d < best_home:
                best, best_home = (tx, tz), home_d
            if home_d <= self.wander_reach:
                break
        if best is None:  # boxed in: stand still a while before trying again
            best = (self.x, self.z)
            self._wander_wait = max(self._wander_wait, self._rng.uniform(2.0, 4.0))
        self._wander_x, self._wander_z = best

    def water_speed_multiplier(self, world, x: float, z: float) -> float:
        """Ground-speed factor applied to every monster movement step.

        Wading in water gives 0.65 (matching player physics; floating/aquatic monsters ignore it).
        Adept's Slow (`slow_factor`) is folded in here too, so it throttles every movement path
        (chase, flee, wander, caster kiting, follower follow) without per-species edits.
        """
        slow = self.slow_factor
        if self.floats or self.aquatic or self.is_water_walking:
            return slow
        _, in_w = world.sample_ground(x, z)
        return (self.WATER_WADE_SPEED_MULTIPLIER if in_w else 1.0) * slow

    @property
    def has_shield_equipped(self) -> bool:
        """Whether this monster carries a shield it can raise to block (override in shield bearers)."""
        return False

    @property
    def block_dexterity(self) -> int:
        """Dexterity used for this monster's shield block chance."""
        from core.stats import BASE_STAT_VALUE

        return BASE_STAT_VALUE

    @property
    def shield_is_raised(self) -> bool:
        return self.shield_raise >= 0.6

    def tick_shield_guard(self, dt: float) -> None:
        """Decide (cheaply, every few seconds) whether to guard, then raise/lower the shield accordingly.

        Shield bearers only raise their shield `SHIELD_RAISE_CHANCE` of the time while fighting; the decision is
        re-rolled on a slow timer so it is a near-free tick operation. The shield lowers mid-swing.
        """
        from core.blocking import SHIELD_RAISE_CHANCE, SHIELD_DECISION_INTERVAL, step_raise

        if not self.has_shield_equipped:
            if self.shield_raise > 0.0:
                self.shield_raise = step_raise(self.shield_raise, False, dt)
            return
        if self.guard_hold_timer > 0.0:
            self.guard_hold_timer = max(0.0, self.guard_hold_timer - dt)
        fighting = self.alive and (
            self.engaged
            or self.guard_hold_timer > 0.0
            or (getattr(self, "is_player_ally", False) and self.attack_cooldown_timer > 0.0)
        )
        if fighting:
            self.guard_decide_timer -= dt
            if self.guard_decide_timer <= 0.0:
                rng = getattr(self, "_rng", None) or random
                self.guard_wants_up = rng.random() < SHIELD_RAISE_CHANCE
                self.guard_decide_timer = rng.uniform(*SHIELD_DECISION_INTERVAL)
        else:
            self.guard_decide_timer = 0.0  # re-decide immediately when the next fight starts
        want = fighting and self.guard_wants_up and self.attack_swing_timer <= 0.0
        self.shield_raise = step_raise(self.shield_raise, want, dt)

    def try_block(self, from_x: float, from_z: float, rng=None) -> bool:
        """True when a raised shield intercepts a blow from (from_x, from_z) (frontal arc + Dexterity roll)."""
        from core.blocking import is_in_block_arc, roll_block

        if not self.shield_is_raised or not self.has_shield_equipped:
            return False
        if not is_in_block_arc(self.x, self.z, self.facing_deg, from_x, from_z):
            return False
        return roll_block(self.block_dexterity, rng if rng is not None else getattr(self, "_rng", None))

    def _has_sight(self, world, x: float, z: float) -> bool:
        from assets.combat.controller import has_line_of_sight  # lazy: controller imports monsters

        return has_line_of_sight(world, self.x, self.z, x, z)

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
                gy_d = world.sample_ground(nx, nz)[0]
                if getattr(self, "perched_on_ledge", False) and abs(gy_d - self.y) > 0.72:
                    nx, nz, gy_d = self.x, self.z, self.y
                self.x, self.z = nx, nz
                self.y = gy_d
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
            walled_off = dist_p <= eff_range and not self._has_sight(world, px, pz)
            if dist_p > eff_range * 0.86 or walled_off:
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
            spot = self.drink_spot
            self.is_drinking = bool(spot) and wdist < 0.65 and (self._wander_x, self._wander_z) == spot[:2]
            if self.is_drinking:
                self.facing_deg = math.degrees(math.atan2(spot[2] - self.x, spot[3] - self.z))
            if wdist < 0.65:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0 and spot and not self.is_drinking and self._rng.random() < 0.35:
                    self._wander_x, self._wander_z = spot[0], spot[1]
                    self._wander_wait = self._rng.uniform(5.0, 9.0)
                elif self._wander_wait <= 0.0:
                    ang = self._rng.uniform(0.0, 2.0 * math.pi)
                    rad = self._rng.uniform(1.2, self.wander_reach)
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
        nx, nz = self.steer(world, nx, nz, dt)
        if hasattr(type(world), "sample_ground_3d"):
            gy, in_water = world.sample_ground_3d(nx, nz, self.y)
        else:
            gy, in_water = world.sample_ground(nx, nz)
        gy = self.water_surface_y(world, nx, nz, gy, in_water)
        if self.is_water_blocked(world, gy, in_water) or abs(gy - self.y) > 0.95:
            nx, nz = self.x, self.z
            self.vx *= -0.25
            self.vz *= -0.25
            if hasattr(type(world), "sample_ground_3d"):
                gy, in_w_cur = world.sample_ground_3d(nx, nz, self.y)
            else:
                gy, in_w_cur = world.sample_ground(nx, nz)
            gy = self.water_surface_y(world, nx, nz, gy, in_w_cur)
            if not self.engaged:
                self._wander_x, self._wander_z = self.home_x, self.home_z

        self.x, self.y, self.z = nx, gy, nz
        h_spd = math.hypot(self.vx, self.vz) * nav_of(self).pace
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.2:
            self.walk_phase = (self.walk_phase + dt * (4.5 + h_spd * 1.65)) % math.tau
        else:
            wrapped_ph = ((self.walk_phase + math.pi) % math.tau) - math.pi
            self.walk_phase = wrapped_ph * math.exp(-6.0 * dt)

        return damage_to_player

    def update_follower_follow(
        self,
        dt: float,
        leader_x: float,
        leader_z: float,
        peers: Sequence[Monster],
        world,
    ) -> None:
        """Follow a summoner/leader while maintaining comfortable emergent spacing from sibling `peers`."""
        dt = min(dt, 0.05)
        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.is_stopped or not self.alive:
            self.vx = 0.0
            self.vz = 0.0
            return
        if self.attack_cooldown_timer > 0.0:
            self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)

        if abs(self.vx) > 0.02 or abs(self.vz) > 0.02:
            kx, kz = world.resolve_collisions(
                self.x + self.vx * dt,
                self.z + self.vz * dt,
                player_radius=self.collision_radius,
            )
            self.x, self.z = kx, kz
            decay = max(0.0, 1.0 - 6.5 * dt)
            self.vx *= decay
            self.vz *= decay

        leash = float(getattr(self, "follow_leash", 4.8))
        dp = math.hypot(leader_x - self.x, leader_z - self.z)
        moved = False
        actual_step = 0.0
        leader_y = world.sample_ground(leader_x, leader_z)[0]
        iso_fn = world.is_isolated_location if hasattr(type(world), "is_isolated_location") else None
        leader_isolated = (
            bool(iso_fn(leader_x, leader_z, leader_y, self.x, self.z, self.y))
            if iso_fn is not None
            else (abs(leader_y - self.y) > 0.72)
        )
        if dp > 22.0 and not leader_isolated:
            self._follow_catching_up = False
            self._follow_vx = 0.0
            self._follow_vz = 0.0
            slot_idx = 0
            for idx, cand in enumerate(peers):
                if cand is self:
                    slot_idx = idx
                    break
            fwd_off, right_off = COMPANION_FORMATION_OFFSETS[slot_idx % len(COMPANION_FORMATION_OFFSETS)]
            nx, nz = world.resolve_collisions(
                leader_x + right_off,
                leader_z + fwd_off,
                player_radius=self.collision_radius,
            )
            self.x, self.z = nx, nz
        else:
            step_x, step_z, new_facing = compute_follower_follow_step(
                self,
                leader_x,
                leader_z,
                peers,
                dt,
                follow_leash=leash,
            )
            if new_facing is not None:
                self.facing_deg = new_facing
            if abs(step_x) > 1e-5 or abs(step_z) > 1e-5:
                w_mult = self.water_speed_multiplier(world, self.x, self.z)
                nx = self.x + step_x * w_mult
                nz = self.z + step_z * w_mult
                if self._follow_catching_up:
                    nx, nz = steer_step(self, world, nx, nz, dt, self.collision_radius)
                    face_detour(self)
                else:
                    nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                gy, in_water = world.sample_ground(nx, nz)
                gy = self.water_surface_y(world, nx, nz, gy, in_water)
                if not self.is_water_blocked(world, gy, in_water) and abs(gy - self.y) <= 0.95:
                    actual_step = math.hypot(nx - self.x, nz - self.z)
                    self.x, self.z = nx, nz
                else:
                    self._follow_vx *= 0.25
                    self._follow_vz *= 0.25

        gy_now, in_w_now = world.sample_ground(self.x, self.z)
        self.y = self.water_surface_y(world, self.x, self.z, gy_now, in_w_now)
        self.home_x, self.home_z = self.x, self.z
        actual_spd = actual_step / max(1e-3, dt)
        if actual_spd > 0.16:
            spd = max(0.5, float(getattr(self, "move_speed", 2.75)))
            target_sr = min(1.0, actual_spd / spd)
            self.speed_ratio += (target_sr - self.speed_ratio) * (1.0 - math.exp(-10.0 * dt))
            self.walk_phase = (self.walk_phase + dt * (4.0 + actual_spd * 1.55)) % math.tau
        else:
            self.speed_ratio = max(0.0, self.speed_ratio - dt * 6.5)
            wrapped_ph = ((self.walk_phase + math.pi) % math.tau) - math.pi
            self.walk_phase = wrapped_ph * math.exp(-6.5 * dt)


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


COMPANION_FORMATION_OFFSETS: tuple[tuple[float, float], ...] = (
    (1.35, -1.35),
    (1.35, 1.35),
    (-1.35, -1.45),
    (-1.35, 1.45),
    (0.05, -2.35),
    (0.05, 2.35),
    (-2.35, -0.05),
    (2.35, 0.05),
)


def pick_companion_spawn_pos(
    leader_x: float,
    leader_z: float,
    facing_deg: float,
    existing_monsters: Sequence[Monster],
    world=None,
    *,
    base_dist: float = 2.4,
    collision_radius: float = 0.45,
) -> tuple[float, float]:
    """Pick an unobstructed spawn position near `(leader_x, leader_z)` that avoids stacking onto existing companions."""
    base_yaw = math.radians(facing_deg)
    angle_offsets_deg = (0.0, 38.0, -38.0, 74.0, -74.0, 110.0, -110.0, 146.0, -146.0, 180.0)
    radii = (base_dist, base_dist + 0.90)
    active_others = [
        m for m in existing_monsters
        if m is not None and m.alive and not m.removed and not m.is_dissipating
    ]

    best_pos = (
        leader_x + math.sin(base_yaw) * base_dist,
        leader_z + math.cos(base_yaw) * base_dist,
    )
    if world is not None:
        best_pos = world.resolve_collisions(best_pos[0], best_pos[1], player_radius=collision_radius)
    if not active_others:
        return best_pos

    best_clearance = -1.0
    for dist_r in radii:
        for ang_off in angle_offsets_deg:
            ang = base_yaw + math.radians(ang_off)
            cx = leader_x + math.sin(ang) * dist_r
            cz = leader_z + math.cos(ang) * dist_r
            if world is not None:
                cx, cz = world.resolve_collisions(cx, cz, player_radius=collision_radius)
            if math.hypot(cx - leader_x, cz - leader_z) < 0.85:
                continue
            min_peer_gap = 1e9
            clear_enough = True
            for other in active_others:
                other_r = float(other.collision_radius)
                req = 1.05 + collision_radius + other_r
                gap = math.hypot(cx - other.x, cz - other.z)
                if gap < min_peer_gap:
                    min_peer_gap = gap
                if gap < req:
                    clear_enough = False
            if clear_enough:
                return cx, cz
            if min_peer_gap > best_clearance:
                best_clearance = min_peer_gap
                best_pos = (cx, cz)
    return best_pos


def _follower_slot_bias(slot_idx: int, group_size: int) -> tuple[float, float]:
    """Return `(lateral_offset, extra_stop_dist)` for `slot_idx` in a follower group of `group_size`."""
    if group_size <= 1:
        return 0.0, 0.0
    if group_size % 2 == 1:
        if slot_idx == 0:
            return 0.0, 0.42
        pair_idx = (slot_idx - 1) // 2
        side = -1.0 if (slot_idx % 2 == 1) else 1.0
        lat = side * min(2.45, 1.50 + pair_idx * 0.85)
        extra = pair_idx * 0.52
        return lat, extra
    pair_idx = slot_idx // 2
    side = -1.0 if (slot_idx % 2 == 0) else 1.0
    lat = side * min(2.45, 1.35 + (pair_idx % 2) * 0.85)
    extra = pair_idx * 0.52
    return lat, extra


def compute_follower_follow_step(
    follower: Monster,
    leader_x: float,
    leader_z: float,
    peers: Sequence[Monster],
    dt: float,
    *,
    follow_leash: float = 5.5,
) -> tuple[float, float, float | None]:
    """Compute a cheap, damped `(step_x, step_z, facing_deg)` for a follower trailing `(leader_x, leader_z)`.

    Uses hysteresis around `stop_dist`, finite-time cushioned deceleration (`sqrt` ramp), and
    exponential velocity + yaw smoothing so multiple companions glide softly into spread-out
    positions without left/right jitter or boundary chatter.
    """
    dt = max(1e-4, min(float(dt), 0.05))
    dxp = leader_x - follower.x
    dzp = leader_z - follower.z
    dp = math.hypot(dxp, dzp)
    base_spd = float(getattr(follower, "move_speed", 3.0))
    cur_fvx = float(getattr(follower, "_follow_vx", 0.0))
    cur_fvz = float(getattr(follower, "_follow_vz", 0.0))

    # Fast single-companion path with smooth deceleration & yaw turning
    if len(peers) <= 1:
        stop_dist = max(2.05, follow_leash * 0.44)
        resume_dist = max(2.65, follow_leash * 0.56)
        catching_up = bool(getattr(follower, "_follow_catching_up", False))
        if dp > resume_dist:
            catching_up = True
        elif dp <= stop_dist:
            catching_up = False
        follower._follow_catching_up = catching_up

        wish_vx, wish_vz = 0.0, 0.0
        if catching_up and dp > stop_dist:
            rem = dp - stop_dist
            cruise = base_spd * (1.25 if dp > follow_leash else 0.92)
            t_fol = min(1.0, rem / 1.15)
            spd = cruise * (t_fol * (2.0 - t_fol))
            wish_vx = (dxp / dp) * spd
            wish_vz = (dzp / dp) * spd

        rate = 6.5 if (abs(wish_vx) > 1e-3 or abs(wish_vz) > 1e-3) else 10.0
        blend = 1.0 - math.exp(-rate * dt)
        cur_fvx += (wish_vx - cur_fvx) * blend
        cur_fvz += (wish_vz - cur_fvz) * blend
        f_spd = math.hypot(cur_fvx, cur_fvz)
        if f_spd < 0.05 and math.hypot(wish_vx, wish_vz) < 0.04:
            follower._follow_vx = 0.0
            follower._follow_vz = 0.0
            return 0.0, 0.0, None
        follower._follow_vx = cur_fvx
        follower._follow_vz = cur_fvz
        cur_deg = float(getattr(follower, "facing_deg", 0.0))
        tgt_deg = math.degrees(math.atan2(dxp, dzp)) if dp > 1e-3 else cur_deg
        diff_single = _wrap_deg(tgt_deg - cur_deg)
        facing = _wrap_deg(cur_deg + diff_single * (1.0 - math.exp(-6.0 * dt))) if abs(diff_single) > 1.5 else cur_deg
        return cur_fvx * dt, cur_fvz * dt, facing

    slot_idx = 0
    for idx, cand in enumerate(peers):
        if cand is follower:
            slot_idx = idx
            break
    group_size = len(peers)
    lat_off, ring_extra = _follower_slot_bias(slot_idx, group_size)
    # Hysteresis comfort band: catch up down to `stop_dist`, and don't re-trigger inward pull until
    # `resume_dist` (+0.95u wider), eliminating tug-of-war chatter against peer separation!
    stop_dist = min(follow_leash * 0.72, max(2.35, follow_leash * 0.45) + ring_extra * 0.75)
    resume_dist = min(follow_leash * 0.88, stop_dist + 0.95)
    catching_up = bool(getattr(follower, "_follow_catching_up", False))
    if dp > resume_dist:
        catching_up = True
    elif dp <= stop_dist:
        catching_up = False
    follower._follow_catching_up = catching_up

    if dp > 1e-3:
        ux, uz = dxp / dp, dzp / dp
    else:
        ang0 = (2.0 * math.pi * slot_idx) / max(2, group_size)
        ux, uz = -math.cos(ang0), -math.sin(ang0)
    rx, rz = uz, -ux

    # 1. Cohesion / follow velocity toward this follower's distinct flank lane around the leader
    wish_vx = 0.0
    wish_vz = 0.0
    aim_tx, aim_tz = dxp, dzp
    if catching_up and dp > stop_dist:
        rem_f = dp - stop_dist
        # Taper lateral offset smoothly to 0 as follower glides into `stop_dist`
        lat_scale = min(1.0, rem_f / 1.10) * min(1.0, max(0.45, 5.0 / max(1.0, dp)))
        aim_tx = dxp + rx * (lat_off * lat_scale)
        aim_tz = dzp + rz * (lat_off * lat_scale)
        td = max(1e-4, math.hypot(aim_tx, aim_tz))
        cruise_spd = base_spd * (1.25 if dp > follow_leash else 0.92)
        t_fol = min(1.0, rem_f / 1.25)
        fol_spd = cruise_spd * (t_fol * (2.0 - t_fol))
        wish_vx = (aim_tx / td) * fol_spd
        wish_vz = (aim_tz / td) * fol_spd

    # 2. Gentle peer separation velocity (finite-slope proportional ramp near zero -> critically damped!)
    r_self = float(getattr(follower, "collision_radius", 0.45))
    sep_x = 0.0
    sep_z = 0.0
    max_eff_gap = 0.0
    deadzone = 0.20
    for peer_idx, peer in enumerate(peers):
        if peer is follower or not peer.alive or peer.removed:
            continue
        pdx = follower.x - peer.x
        pdz = follower.z - peer.z
        pdist = math.hypot(pdx, pdz)
        r_peer = float(getattr(peer, "collision_radius", 0.45))
        desired_sep = 1.48 + r_self + r_peer
        eff_gap = (desired_sep - deadzone) - pdist
        if eff_gap <= 0.0:
            continue
        if eff_gap > max_eff_gap:
            max_eff_gap = eff_gap
        if pdist < 1e-3:
            sign = -1.0 if slot_idx < peer_idx else 1.0
            rad_stagger = 0.22 if (slot_idx % 2 == 0) else -0.14
            bx = rx * sign - ux * rad_stagger
            bz = rz * sign - uz * rad_stagger
            blen = max(1e-4, math.hypot(bx, bz))
            dir_x, dir_z = bx / blen, bz / blen
        else:
            dir_x, dir_z = pdx / pdist, pdz / pdist
        weight = eff_gap / max(0.5, desired_sep - deadzone)
        sep_x += dir_x * weight
        sep_z += dir_z * weight

    # Keep comfortable clearance around the leader so separating peers slide around rather than into them
    min_leader_clear = 1.52 + r_self * 0.5
    if dp < min_leader_clear - 0.08:
        eff_l = (min_leader_clear - 0.08) - dp
        if eff_l > max_eff_gap:
            max_eff_gap = eff_l
        if dp > 1e-3:
            l_ratio = eff_l / min_leader_clear
            sep_x += (-dxp / dp) * (l_ratio * 1.15)
            sep_z += (-dzp / dp) * (l_ratio * 1.15)
        else:
            ang_out = (2.0 * math.pi * slot_idx) / max(2, group_size)
            sep_x += math.cos(ang_out)
            sep_z += math.sin(ang_out)
    elif dp < 1.95 and (sep_x * ux + sep_z * uz) > 0.0:
        inward = sep_x * ux + sep_z * uz
        sep_x -= ux * inward
        sep_z -= uz * inward

    # Outer co-location guard: don't push peers outward past the follow leash
    if dp > follow_leash * 0.86 and (sep_x * ux + sep_z * uz) < 0.0:
        outward = sep_x * ux + sep_z * uz
        sep_x -= ux * outward
        sep_z -= uz * outward

    sep_mag = math.hypot(sep_x, sep_z)
    if sep_mag > 1e-3 and max_eff_gap > 0.0:
        # Linear velocity gain near eff_gap -> 0 prevents high-gain ringing/jitter as peers converge
        t_sep = min(1.0, max_eff_gap / 0.85)
        sep_spd = base_spd * 0.68 * t_sep
        wish_vx += (sep_x / sep_mag) * sep_spd
        wish_vz += (sep_z / sep_mag) * sep_spd

    wish_spd = math.hypot(wish_vx, wish_vz)
    max_spd = base_spd * (1.25 if dp > follow_leash else 0.96)
    if wish_spd > max_spd > 0.0:
        scale = max_spd / wish_spd
        wish_vx *= scale
        wish_vz *= scale
        wish_spd = max_spd

    # 3. Heavy exponential inertia filter on follower velocity for cushioned, jitter-free settling
    accel_rate = 5.5 if wish_spd > 0.04 else 9.0
    v_blend = 1.0 - math.exp(-accel_rate * dt)
    cur_fvx += (wish_vx - cur_fvx) * v_blend
    cur_fvz += (wish_vz - cur_fvz) * v_blend
    cur_spd = math.hypot(cur_fvx, cur_fvz)
    if cur_spd < 0.045 and wish_spd < 0.035:
        follower._follow_vx = 0.0
        follower._follow_vz = 0.0
        return 0.0, 0.0, None

    follower._follow_vx = cur_fvx
    follower._follow_vz = cur_fvz

    step_x = cur_fvx * dt
    step_z = cur_fvz * dt
    if not catching_up and max_eff_gap > 0.0:
        step_len = math.hypot(step_x, step_z)
        cap_len = max(0.001, max_eff_gap * 0.45)
        if step_len > cap_len:
            s_cap = cap_len / step_len
            step_x *= s_cap
            step_z *= s_cap

    # 4. Calm, gaze-stabilized yaw: face the smooth flank path while catching up, and calmly face the
    # leader while sidestepping locally (never whipping sideways toward peer-repulsion nudges!)
    cur_deg = float(getattr(follower, "facing_deg", 0.0))
    if catching_up and math.hypot(aim_tx, aim_tz) > 1e-3:
        tgt_deg = math.degrees(math.atan2(aim_tx, aim_tz))
        turn_rate = 5.2
    elif dp > 1e-3 and cur_spd > 0.12:
        tgt_deg = math.degrees(math.atan2(dxp, dzp))
        turn_rate = 4.0
    else:
        tgt_deg = cur_deg
        turn_rate = 0.0

    yaw_diff = _wrap_deg(tgt_deg - cur_deg)
    if turn_rate > 0.0 and abs(yaw_diff) > 2.0:
        facing = _wrap_deg(cur_deg + yaw_diff * (1.0 - math.exp(-turn_rate * dt)))
    else:
        facing = cur_deg
    return step_x, step_z, facing


def compute_combat_peer_nudge(
    fighter: Monster,
    target_x: float,
    target_z: float,
    max_target_dist: float,
    peers: Sequence[Monster],
    dt: float,
) -> tuple[float, float]:
    """Compute a smooth, damped tangential peer-spacing nudge around `(target_x, target_z)` during melee combat.

    Keeps multiple companions or summoned attackers from stacking onto a single point while ensuring
    a fighter already within `max_target_dist` never steps out of melee strike reach.
    """
    if len(peers) <= 1:
        fighter._combat_nudge_v = 0.0
        return 0.0, 0.0
    dt = max(1e-4, min(float(dt), 0.05))
    slot_idx = 0
    for idx, cand in enumerate(peers):
        if cand is fighter:
            slot_idx = idx
            break
    dx_t = target_x - fighter.x
    dz_t = target_z - fighter.z
    dist_t = math.hypot(dx_t, dz_t)
    if dist_t > 1e-3:
        ux, uz = dx_t / dist_t, dz_t / dist_t
    else:
        ux, uz = 0.0, 1.0
    rx, rz = uz, -ux

    r_self = float(getattr(fighter, "collision_radius", 0.45))
    lat_push = 0.0
    for peer_idx, peer in enumerate(peers):
        if peer is fighter or not peer.alive or peer.removed:
            continue
        pdx = fighter.x - peer.x
        pdz = fighter.z - peer.z
        pdist = math.hypot(pdx, pdz)
        r_peer = float(getattr(peer, "collision_radius", 0.45))
        min_sep = 0.62 + r_self + r_peer
        eff_gap = (min_sep - 0.12) - pdist
        if eff_gap <= 0.0:
            continue
        if pdist < 1e-3:
            dir_lat = -1.0 if slot_idx < peer_idx else 1.0
        else:
            proj = (pdx * rx + pdz * rz) / pdist
            if abs(proj) > 0.06:
                dir_lat = 1.0 if proj > 0.0 else -1.0
            else:
                dir_lat = -1.0 if slot_idx < peer_idx else 1.0
        lat_push += dir_lat * (eff_gap / max(0.4, min_sep - 0.12))

    base_spd = float(getattr(fighter, "move_speed", 3.0))
    wish_lat_v = 0.0
    if abs(lat_push) > 0.03:
        sign_dir = 1.0 if lat_push > 0.0 else -1.0
        wish_lat_v = sign_dir * base_spd * 0.58 * min(1.0, abs(lat_push))

    cur_lat_v = float(getattr(fighter, "_combat_nudge_v", 0.0))
    rate = 6.0 if abs(wish_lat_v) > 0.02 else 10.0
    cur_lat_v += (wish_lat_v - cur_lat_v) * (1.0 - math.exp(-rate * dt))
    if abs(cur_lat_v) < 0.04 and abs(wish_lat_v) < 0.02:
        fighter._combat_nudge_v = 0.0
        return 0.0, 0.0
    fighter._combat_nudge_v = cur_lat_v

    step = cur_lat_v * dt
    nx = fighter.x + rx * step
    nz = fighter.z + rz * step
    # Clamp onto the melee ring if fighter was already within max_target_dist so melee reach is preserved
    new_dt = math.hypot(target_x - nx, target_z - nz)
    clamp_r = min(max_target_dist, max(dist_t, 0.65))
    if dist_t <= max_target_dist and new_dt > clamp_r > 1e-3:
        nx = target_x - ((target_x - nx) / new_dt) * clamp_r
        nz = target_z - ((target_z - nz) / new_dt) * clamp_r
    return nx - fighter.x, nz - fighter.z


def sync_player_allies_to_zone(
    *,
    player_x: float,
    player_z: float,
    player_facing_deg: float,
    dest_world,
    dest_monsters: list[Monster],
    source_monster_lists: Sequence[list[Monster]],
    explicit_allies: Sequence[Monster | None] = (),
    player_y: float | None = None,
) -> list[Monster]:
    """Gather all living player allies (mercenaries & friendly summons) across zones/rooms and place them in `dest_monsters`.

    Pass `player_y` so multi-storey zones put them on the player's floor: an ally's own height belongs to the zone it left.
    """
    seen_ids: set[str] = set()
    allies: list[Monster] = []

    def _collect(m: Monster | None) -> None:
        if m is not None and m.is_dissipating:
            m.hp = 0
            m.removed = True
            return
        if (
            m is None
            or not m.alive
            or m.removed
            or not m.is_player_ally
            or getattr(m, "is_stationary_summon", False)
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
    formation_offsets = COMPANION_FORMATION_OFFSETS

    for idx, ally in enumerate(allies):
        fwd_off, right_off = formation_offsets[idx % len(formation_offsets)]
        ref_y = float(ally.y if player_y is None else player_y)
        if hasattr(type(dest_world), "resolve_collisions_3d"):
            mx, mz = dest_world.resolve_collisions_3d(
                player_x + fx * fwd_off + rx * right_off,
                player_z + fz * fwd_off + rz * right_off,
                ref_y,
                player_radius=ally.collision_radius,
            )
            if math.hypot(mx - player_x, mz - player_z) < 0.55:
                mx, mz = dest_world.resolve_collisions_3d(
                    player_x + fx * fwd_off - rx * right_off,
                    player_z + fz * fwd_off - rz * right_off,
                    ref_y,
                    player_radius=ally.collision_radius,
                )
        else:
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
        if hasattr(type(dest_world), "sample_ground_3d"):
            my, _ = dest_world.sample_ground_3d(mx, mz, ref_y)
        else:
            my, _ = dest_world.sample_ground(mx, mz)
        ally._follow_catching_up = False
        ally._follow_vx = 0.0
        ally._follow_vz = 0.0
        ally.x, ally.y, ally.z = mx, my, mz
        ally.facing_deg = player_facing_deg
        ally.vx = 0.0
        ally.vz = 0.0
        ally.engaged = False
        dest_monsters.append(ally)

    return allies
