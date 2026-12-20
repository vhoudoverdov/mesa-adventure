"""Embalmed monster definition (end-game mummy variant that lobs endless acid vials)."""
from __future__ import annotations

import math

from assets.magic import MagicProjectile
from assets.monsters.base import Undead

# Vial colour -> spell id suffix (visuals.py maps `embalmed_vial_<colour>` to a palette). All vials are the same
# end-game caustic ("nature") damage; only the glass and fumes differ.
VIAL_COLORS: tuple[str, ...] = ("green", "red", "blue", "yellow", "violet", "orange")


class Embalmed(Undead):
    """A meaner, messier mummy preserved in caustic reagents instead of dry resin.

    Balance intent (level 90+ end-game mob, same tier as the `Dweller`): it is a *thrower*. From about
    ``VIAL_MIN_RANGE``..``VIAL_MAX_RANGE`` it stands its ground and hurls a bottle of acid at its target (the
    player, a companion or a mercenary - whoever the combat loop picked as its target) every ``VIAL_COOLDOWN``
    seconds. The vials are NOT alchemy potions: the Embalmed has an infinite supply, nothing is dropped or consumed.
    One vial one-shots a fresh explorer and badly hurts an under-geared one; closer than ``VIAL_MIN_RANGE`` it
    falls back to weak-ish clawing. Always aggressive.
    """

    native_biomes: tuple[str, ...] = ()
    can_cast_magic: bool = False
    VIAL_MIN_RANGE: float = 3.2
    VIAL_MAX_RANGE: float = 11.5
    VIAL_COOLDOWN: float = 3.0
    VIAL_DAMAGE: int = 52
    VIAL_SPLASH: float = 2.1
    _holding: bool = False  # class default: move_speed is read during base __init__

    def __init__(self, *args, **kwargs) -> None:
        kwargs["temperament"] = "aggressive"
        super().__init__(*args, **kwargs)
        # Staggered so a group of Embalmed does not volley in lockstep.
        self.vial_cooldown_timer: float = self._rng.uniform(0.8, 2.4)
        self.throw_anim_timer: float = 0.0
        self.vial_seq: int = 0
        self._holding: bool = False
        self._los_ok: bool = True
        self._los_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "embalmed"

    @property
    def name(self) -> str:
        return "Embalmed"

    @property
    def max_hp(self) -> int:
        return 230

    @property
    def move_speed(self) -> float:
        if self._holding:
            return 0.0  # planted while it has a clear throw
        base = 1.35
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.6

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def attack_range(self) -> float:
        return 2.0

    @property
    def attack_damage(self) -> int:
        return 16  # close-quarters claw; the vials are the real threat

    @property
    def attack_cooldown(self) -> float:
        return 1.8

    @property
    def collision_radius(self) -> float:
        return 0.52

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        if self.vial_cooldown_timer > 0.0:
            self.vial_cooldown_timer = max(0.0, self.vial_cooldown_timer - dt_c)
        if self.throw_anim_timer > 0.0:
            self.throw_anim_timer = max(0.0, self.throw_anim_timer - dt_c)
        dist = math.hypot(px - self.x, pz - self.z)
        if self.alive and player_alive:
            self._los_timer -= dt_c
            if self._los_timer <= 0.0:
                self._los_timer = 0.25
                from assets.combat.controller import has_line_of_sight  # lazy: controller imports monsters

                self._los_ok = has_line_of_sight(world, self.x, self.z, px, pz)
        self._holding = bool(
            self.alive
            and player_alive
            and self.engaged
            and self._los_ok
            and self.VIAL_MIN_RANGE <= dist <= self.VIAL_MAX_RANGE
        )
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)

    def try_ranged_attack(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        """Non-spell ranged attack: lob a ballistic vial of acid at the target (infinite supply, ~3 s apart)."""
        if (
            not self.alive
            or not player_alive
            or not self.engaged
            or self.is_stopped
            or not self._los_ok
            or self.vial_cooldown_timer > 0.0
        ):
            return []
        dist = math.hypot(px - self.x, pz - self.z)
        if dist < self.VIAL_MIN_RANGE or dist > self.VIAL_MAX_RANGE:
            return []

        self.vial_cooldown_timer = self.VIAL_COOLDOWN / (self.haste_speed_multiplier if self.is_hasted else 1.0)
        self.throw_anim_timer = 0.5
        self.attack_swing_timer = 0.0  # the throw has its own arm animation
        self.facing_deg = math.degrees(math.atan2(px - self.x, pz - self.z))
        colour = VIAL_COLORS[self._rng.randrange(len(VIAL_COLORS))]
        self.vial_seq += 1

        ox, oy, oz = self.x, self.y + 1.7, self.z
        gravity = 14.0
        horiz_spd = 10.0
        flight_t = max(0.35, min(1.4, dist / horiz_spd))
        vx = (px - ox) / flight_t
        vz = (pz - oz) / flight_t
        vy = ((py + 0.9) - oy + 0.5 * gravity * flight_t * flight_t) / flight_t
        dmg = self.VIAL_DAMAGE + (self.enrage_damage_bonus if self.is_enraged else 0)
        return [
            MagicProjectile(
                projectile_id=f"{self.id}_vial_{self.vial_seq}",
                spell_id=f"embalmed_vial_{colour}",
                owner_id=self.id,
                owner_name=self.name,
                x=ox,
                y=oy,
                z=oz,
                vx=vx,
                vy=vy,
                vz=vz,
                damage=dmg,
                damage_type="nature",
                radius=0.30,
                max_age=2.6,
                gravity=gravity,
                splash_radius=self.VIAL_SPLASH,
                is_explosive=True,
                is_magical=False,
            )
        ]
