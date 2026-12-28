"""Gravestepper monster definition (end-game undead ninja that snipes with poison-tipped throwing stars)."""
from __future__ import annotations

import math

from assets.magic import MagicProjectile
from assets.monsters.base import Undead


class Gravestepper(Undead):
    """A decaying blue-green ninja that never fights up close: it hangs back and snipes.

    Balance intent (level 90+ end-game mob, same tier as the `Dweller` and `Embalmed`): a *sniper*. Between
    ``STAR_MIN_RANGE`` and ``STAR_MAX_RANGE`` it plants itself and flings a poison-tipped throwing star at its
    target (the player, a companion or a mercenary - whoever the combat loop picked) every ``STAR_COOLDOWN``
    seconds. The supply is infinite; nothing is dropped or consumed. Stars are too awkward to throw at close
    quarters, so a target that closes inside ``STAR_MIN_RANGE`` makes it back-pedal into the dark at a brisk
    pace; only when it is cornered against a wall does it fall back on a weak knife-hand strike.

    There is no poison status effect yet: the poison is modelled as plain ``damage_type="nature"`` damage.
    Always aggressive.
    """
    # Threat personality: a sniper that hunts squishy support/caster targets and rarely commits to one.
    threat_bias = {"support": 1.6, "caster": 1.4, "ranged": 1.1, "melee": 0.9, "tank": 0.8}
    threat_fickleness = 0.2


    native_biomes: tuple[str, ...] = ()
    can_cast_magic: bool = False
    STAR_MIN_RANGE: float = 6.0
    STAR_MAX_RANGE: float = 14.0
    STAR_COOLDOWN: float = 2.0
    STAR_DAMAGE: int = 44
    STAR_SPEED: float = 17.0
    RETREAT_SPEED: float = 2.7
    _holding: bool = False  # class default: move_speed is read during base __init__

    def __init__(self, *args, **kwargs) -> None:
        kwargs["temperament"] = "aggressive"
        super().__init__(*args, **kwargs)
        # Staggered so a group of Gravesteppers does not volley in lockstep.
        self.star_cooldown_timer: float = self._rng.uniform(0.6, 2.0)
        self.throw_anim_timer: float = 0.0
        self.star_seq: int = 0
        self._holding: bool = False
        self._los_ok: bool = True
        self._los_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "gravestepper"

    @property
    def name(self) -> str:
        return "Gravestepper"

    @property
    def max_hp(self) -> int:
        return 215

    @property
    def move_speed(self) -> float:
        if self._holding:
            return 0.0  # planted while it has a clear throw (or while backing away under its own power)
        base = 2.3
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.8

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 28.0

    @property
    def attack_range(self) -> float:
        return 1.6

    @property
    def attack_damage(self) -> int:
        return 14  # cornered knife-hand strike; the stars are the real threat

    @property
    def attack_cooldown(self) -> float:
        return 1.5

    @property
    def collision_radius(self) -> float:
        return 0.42

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        if self.star_cooldown_timer > 0.0:
            self.star_cooldown_timer = max(0.0, self.star_cooldown_timer - dt_c)
        if self.throw_anim_timer > 0.0:
            self.throw_anim_timer = max(0.0, self.throw_anim_timer - dt_c)
        dist = math.hypot(px - self.x, pz - self.z)
        if self.alive and player_alive:
            self._los_timer -= dt_c
            if self._los_timer <= 0.0:
                self._los_timer = 0.25
                from assets.combat.controller import has_line_of_sight  # lazy: controller imports monsters

                self._los_ok = has_line_of_sight(world, self.x, self.z, px, pz, probe_radius=0.35)  # star-wide
        active = bool(self.alive and player_alive and self.engaged and not self.is_stopped)
        too_close = active and dist < self.STAR_MIN_RANGE
        # Planted (no approach) while it has a clear throw, or while it is backing away.
        self._holding = bool(
            active and (too_close or (self._los_ok and self.STAR_MIN_RANGE <= dist <= self.STAR_MAX_RANGE))
        )
        dmg = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if too_close and self.alive and dist > 1e-4:
            self._back_away(dt_c, px, pz, world, dist)
        return dmg

    def _back_away(self, dt: float, px: float, pz: float, world, dist: float) -> None:
        """Retreat directly away from the target; when pinned against geometry it stands and fights instead."""
        away_x = (self.x - px) / dist
        away_z = (self.z - pz) / dist
        speed = self.RETREAT_SPEED * (self.haste_speed_multiplier if self.is_hasted else 1.0)
        speed *= self.water_speed_multiplier(world, self.x, self.z)
        halt, nx, nz, ux, uz = self.step_flee_with_corner_guard(dt, away_x, away_z, speed, world)
        if halt or math.hypot(nx - self.x, nz - self.z) < 1e-5:
            return
        gy, in_water = world.sample_ground(nx, nz)
        gy = self.water_surface_y(world, nx, nz, gy, in_water)
        if self.is_water_blocked(world, gy, in_water) or abs(gy - self.y) > 0.95:
            return
        self.vx, self.vz = ux * speed, uz * speed
        self.x, self.y, self.z = nx, gy, nz
        self.speed_ratio = 1.0
        self.walk_phase = (self.walk_phase + dt * (4.5 + speed * 1.65)) % math.tau

    def try_ranged_attack(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        """Non-spell ranged attack: a straight, fast poison-tipped throwing star (infinite supply, ~2 s apart)."""
        if (
            not self.alive
            or not player_alive
            or not self.engaged
            or self.is_stopped
            or not self._los_ok
            or self.star_cooldown_timer > 0.0
        ):
            return []
        dist = math.hypot(px - self.x, pz - self.z)
        if dist < self.STAR_MIN_RANGE or dist > self.STAR_MAX_RANGE:
            return []

        self.star_cooldown_timer = self.STAR_COOLDOWN / (self.haste_speed_multiplier if self.is_hasted else 1.0)
        self.throw_anim_timer = 0.4
        self.attack_swing_timer = 0.0  # the throw has its own arm animation
        self.facing_deg = math.degrees(math.atan2(px - self.x, pz - self.z))
        self.star_seq += 1

        ox, oy, oz = self.x, self.y + 1.25, self.z
        tx, ty, tz = px, py + 0.95, pz
        d3 = max(1e-4, math.sqrt((tx - ox) ** 2 + (ty - oy) ** 2 + (tz - oz) ** 2))
        k = self.STAR_SPEED / d3
        dmg = self.STAR_DAMAGE + (self.enrage_damage_bonus if self.is_enraged else 0)
        return [
            MagicProjectile(
                projectile_id=f"{self.id}_star_{self.star_seq}",
                spell_id="gravestepper_star",
                owner_id=self.id,
                owner_name=self.name,
                x=ox,
                y=oy,
                z=oz,
                vx=(tx - ox) * k,
                vy=(ty - oy) * k,
                vz=(tz - oz) * k,
                damage=dmg,
                damage_type="nature",  # poison stand-in: no poison status mechanic exists yet
                radius=0.22,
                max_age=1.6,
                is_magical=False,
            )
        ]
