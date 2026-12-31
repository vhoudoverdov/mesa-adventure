"""The hunters of the Drowning Flats: Reef Lobster, Mud Crayfish, Sea Scorpion, Trapjaw Worm and the Old Tidemother.

All five are quick in water and clumsy on mud, so the tide decides who is chasing whom. Water walkers are fair game.
Every special attack is announced, and coming up to strike leaves the hunter exposed for a moment.
"""
from __future__ import annotations

import math

from assets.monsters.base import Aquatic
from world import farshore_data as farshore
from world import flats_data as flats


class _TideHunter(Aquatic):
    """Shared tide sense, submersion, wind-ups and dashes. `move_speed` is the speed in water."""

    native_biomes: tuple[str, ...] = ("flats",)
    aquatic: bool = False              # they can leave the water, just not quickly
    MUD_SPEED: float = 0.43
    EXPOSED_S: float = 2.2             # after coming up to strike
    SUBMERGED_DAMAGE: float = 0.45     # what gets through to one that is still under
    WINDUP_S: float = 0.7
    SPECIAL_COOLDOWN: float = 7.0

    def __init__(self, monster_id: str, x: float, z: float, y: float = 0.0, temperament: str = "aggressive",
                 facing_deg: float = 0.0, seed: int = 0) -> None:
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.depth: float = 0.0            # tide standing over it
        self.exposed_timer: float = 0.0
        self.windup_timer: float = 0.0
        self.special_cooldown_timer: float = 1.5
        self._aim_yaw: float = 0.0
        self._control: tuple | None = None

    @property
    def is_submerged(self) -> bool:
        return self.alive and self.depth >= flats.DEEP and self.exposed_timer <= 0.0 and self.windup_timer <= 0.0

    @property
    def is_lurking(self) -> bool:
        """Out of sight: no nameplate and no shadow, only a wake."""
        return self.is_submerged and not self.engaged

    @property
    def is_winding_up(self) -> bool:
        return self.windup_timer > 0.0

    def is_water_blocked(self, world, gy: float, in_water: bool) -> bool:
        return False

    def water_speed_multiplier(self, world, x: float, z: float) -> float:
        return self.slow_factor * (1.0 if world.sample_ground(x, z)[1] else self.MUD_SPEED)

    def take_damage(self, amount: int, from_x: float, from_z: float, knockback: float = 3.0) -> tuple[int, bool]:
        scale = self.damage_scale
        if scale < 1.0:
            amount = max(1, int(round(amount * scale)))
        return super().take_damage(amount, from_x, from_z, knockback=knockback)

    @property
    def damage_scale(self) -> float:
        return self.SUBMERGED_DAMAGE if self.is_submerged else 1.0

    def pop_player_control(self) -> tuple | None:
        """What the blow just returned by `update_ai` does besides damage: `("hold", s)` or `("shove", vx, vz)`."""
        control, self._control = self._control, None
        return control

    # -- steps shared by the specials
    def _sense(self, dt: float) -> None:
        self.depth = farshore.flats_depth(self.x, self.z)
        self.exposed_timer = max(0.0, self.exposed_timer - dt)
        self.special_cooldown_timer = max(0.0, self.special_cooldown_timer - dt)
        self._control = None

    def _can_act(self, player_alive: bool) -> bool:
        return self.alive and player_alive and self.engaged and not self.is_stopped and self.flee_timer <= 0.0

    def _start_windup(self, px: float, pz: float) -> None:
        self.windup_timer = self.WINDUP_S
        self.special_cooldown_timer = self.SPECIAL_COOLDOWN
        self._aim_yaw = math.degrees(math.atan2(px - self.x, pz - self.z))

    def _hold_still(self, dt: float) -> None:
        self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        self.vx = self.vz = 0.0
        self.speed_ratio = 0.0

    def _step_windup(self, dt: float, world) -> bool:
        """Hold the pose; True on the frame it is let go."""
        self._hold_still(dt)
        self.facing_deg = self._aim_yaw
        self.y = world.sample_ground(self.x, self.z)[0]
        self.windup_timer = max(0.0, self.windup_timer - dt)
        if self.windup_timer > 0.0:
            return False
        self.attack_swing_timer = 0.30
        self.exposed_timer = self.EXPOSED_S
        return True

    def _in_front(self, px: float, pz: float, reach: float, half_deg: float) -> bool:
        if math.hypot(px - self.x, pz - self.z) > reach:
            return False
        off = math.degrees(math.atan2(px - self.x, pz - self.z)) - self._aim_yaw
        return abs((off + 180.0) % 360.0 - 180.0) <= half_deg

    def _dash(self, dt: float, yaw_deg: float, speed: float, world) -> bool:
        """Slide along `yaw_deg`; False when something solid is in the way."""
        yaw, step = math.radians(yaw_deg), speed * dt
        nx, nz = world.resolve_collisions(
            self.x + math.sin(yaw) * step, self.z + math.cos(yaw) * step, player_radius=self.collision_radius
        )
        gy = world.sample_ground(nx, nz)[0]
        if math.hypot(nx - self.x, nz - self.z) < step * 0.45 or abs(gy - self.y) > 0.95:
            return False
        self.x, self.y, self.z = nx, gy, nz
        self.speed_ratio = 1.0
        return True


class ReefLobster(_TideHunter):
    """Runs its prey down in the water and holds it in one claw while the others close in."""

    overhead_fx_height: float = 2.4
    GRAB_FROM: float = 3.0
    GRAB_REACH: float = 3.7
    HOLD_S: float = 1.5

    @property
    def species_id(self) -> str:
        return "reef_lobster"

    @property
    def name(self) -> str:
        return "Reef Lobster"

    @property
    def move_speed(self) -> float:
        return 5.6 * self.enrage_factor  # faster than a wading sprint, slower than a dry one

    @property
    def wander_speed(self) -> float:
        return 1.5

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 40.0

    @property
    def attack_range(self) -> float:
        return 2.7

    @property
    def attack_cooldown(self) -> float:
        return 1.7

    @property
    def collision_radius(self) -> float:
        return 0.95

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        self._sense(dt_c)
        if not self._can_act(player_alive):
            self.windup_timer = 0.0
        if self.is_winding_up:
            if self._step_windup(dt_c, world) and self._in_front(px, pz, self.GRAB_REACH, 60.0):
                self._control = ("hold", self.HOLD_S)
                return self.attack_damage
            return 0
        if (
            self._can_act(player_alive)
            and self.special_cooldown_timer <= 0.0
            and math.hypot(px - self.x, pz - self.z) <= self.GRAB_FROM
        ):
            self._start_windup(px, pz)
            return 0
        damage = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if damage > 0:
            self.exposed_timer = self.EXPOSED_S
        return damage


class MudCrayfish(_TideHunter):
    """Waits in a burrow, bursts out of the ground at whatever passes, rams it, and flicks out of reach when struck."""

    overhead_fx_height: float = 1.7
    WINDUP_S = 0.65
    SPECIAL_COOLDOWN = 5.5
    RAM_FROM: tuple[float, float] = (2.6, 8.5)
    RAM_S: float = 0.55
    RAM_SPEED: float = 14.0
    STIR_S: float = 0.5     # the mound heaves before it breaks
    LEAP_S: float = 0.6     # and then it is in the air
    LEAP_SPEED: float = 4.0
    FLICK_S: float = 0.32
    FLICK_SPEED: float = 15.0
    FLICK_COOLDOWN: float = 5.0

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.is_burrowed: bool = True
        self.stir_timer: float = 0.0
        self.leap_timer: float = 0.0
        self.ram_timer: float = 0.0
        self.flick_timer: float = 0.0
        self.flick_cooldown_timer: float = 0.0
        self._flick_yaw: float = 0.0

    @property
    def species_id(self) -> str:
        return "mud_crayfish"

    @property
    def name(self) -> str:
        return "Mud Crayfish"

    @property
    def is_lurking(self) -> bool:
        return self.alive and (self.is_burrowed or super().is_lurking)

    @property
    def damage_scale(self) -> float:
        return self.SUBMERGED_DAMAGE if self.is_burrowed else super().damage_scale

    @property
    def move_speed(self) -> float:
        return 5.0 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.6

    @property
    def wander_reach(self) -> float:
        return 1.3  # it never strays from the hole

    @property
    def sight_range(self) -> float:
        return 9.0

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def attack_range(self) -> float:
        return 2.0

    @property
    def attack_cooldown(self) -> float:
        return 1.3

    @property
    def collision_radius(self) -> float:
        return 0.6

    def take_damage(self, amount: int, from_x: float, from_z: float, knockback: float = 3.0) -> tuple[int, bool]:
        dealt = super().take_damage(amount, from_x, from_z, knockback=knockback)
        busy = self.is_burrowed or self.leap_timer > 0.0
        if self.alive and self.flick_cooldown_timer <= 0.0 and not self.is_stopped and not busy:
            self.flick_cooldown_timer = self.FLICK_COOLDOWN
            self.flick_timer = self.FLICK_S
            self.windup_timer = self.ram_timer = 0.0
            self._flick_yaw = math.degrees(math.atan2(self.x - from_x, self.z - from_z))
        return dealt

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        self._sense(dt_c)
        self.flick_cooldown_timer = max(0.0, self.flick_cooldown_timer - dt_c)
        if self.is_burrowed and self.alive:
            return self._wait_in_burrow(dt, px, pz, world, player_alive)
        if self.leap_timer > 0.0 and self.alive and not self.is_stopped:
            self._hold_still(dt_c)
            self.leap_timer = max(0.0, self.leap_timer - dt_c)
            self.facing_deg = self._aim_yaw
            if math.hypot(px - self.x, pz - self.z) > 1.8:
                self._dash(dt_c, self._aim_yaw, self.LEAP_SPEED, world)
            return 0
        if not self._can_act(player_alive):
            self.windup_timer = self.ram_timer = self.flick_timer = 0.0
        if self.flick_timer > 0.0:  # backwards, still facing what hurt it
            self._hold_still(dt_c)
            self.facing_deg = self._flick_yaw + 180.0
            self.flick_timer = max(0.0, self.flick_timer - dt_c)
            if not self._dash(dt_c, self._flick_yaw, self.FLICK_SPEED, world):
                self.flick_timer = 0.0
            return 0
        if self.is_winding_up:
            if self._step_windup(dt_c, world):
                self.ram_timer = self.RAM_S
            return 0
        if self.ram_timer > 0.0:
            self._hold_still(dt_c)
            self.facing_deg = self._aim_yaw
            self.ram_timer = max(0.0, self.ram_timer - dt_c)
            if not self._dash(dt_c, self._aim_yaw, self.RAM_SPEED, world):
                self.ram_timer = 0.0
            elif math.hypot(px - self.x, pz - self.z) <= 1.5:
                self.ram_timer = 0.0
                yaw = math.radians(self._aim_yaw)
                self._control = ("shove", math.sin(yaw) * 11.0, math.cos(yaw) * 11.0)
                return max(1, int(round(self.attack_damage * 1.3)))
            return 0
        dist = math.hypot(px - self.x, pz - self.z)
        if (
            self._can_act(player_alive)
            and self.special_cooldown_timer <= 0.0
            and self.RAM_FROM[0] <= dist <= self.RAM_FROM[1]
            and self._has_sight(world, px, pz)
        ):
            self._start_windup(px, pz)
            return 0
        damage = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if damage > 0:
            self.exposed_timer = self.EXPOSED_S
        if self.alive and not self.engaged and math.hypot(self.x - self.home_x, self.z - self.home_z) < 1.2:
            self.is_burrowed = True  # home again: it digs itself back in
            self.stir_timer = 0.0
        return damage

    def _wait_in_burrow(self, dt: float, px: float, pz: float, world, player_alive: bool) -> int:
        """Lie still until something comes near, heave the mound, then burst out of it."""
        if self.stir_timer <= 0.0:
            super().update_ai(dt, px, pz, world, player_alive=player_alive)
            self.x, self.z = self.home_x, self.home_z
            self.y = world.sample_ground(self.x, self.z)[0]
            self.vx = self.vz = self.speed_ratio = 0.0
            self.attack_swing_timer = 0.0
            if self._can_act(player_alive):
                self.stir_timer = self.STIR_S
            return 0
        if self.is_stopped:
            return 0
        self._hold_still(min(dt, 0.05))
        self.stir_timer = max(0.0, self.stir_timer - min(dt, 0.05))
        if self.stir_timer <= 0.0:
            self.is_burrowed = False
            self.leap_timer = self.LEAP_S
            self.exposed_timer = self.EXPOSED_S
            self.special_cooldown_timer = self.LEAP_S + 0.6
            self._aim_yaw = self.facing_deg = math.degrees(math.atan2(px - self.x, pz - self.z))
        return 0


class SeaScorpion(_TideHunter):
    """Circles its prey, then raises its tail clear of the water and stabs. It cannot hunt out of the water."""

    overhead_fx_height: float = 2.8
    WINDUP_S = 0.8
    SPECIAL_COOLDOWN = 3.4
    MUD_SPEED = 0.25
    ORBIT_R: float = 3.8
    STAB_REACH: float = 5.0

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._orbit: float = self._rng.uniform(0.0, math.tau)
        self._orbit_dir: float = self._rng.choice((-1.0, 1.0))

    @property
    def species_id(self) -> str:
        return "sea_scorpion"

    @property
    def name(self) -> str:
        return "Sea Scorpion"

    @property
    def is_stranded(self) -> bool:
        return self.alive and self.depth <= 0.04

    def is_water_blocked(self, world, gy: float, in_water: bool) -> bool:
        return not in_water and not self.is_stranded

    @property
    def move_speed(self) -> float:
        return 6.1 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.8

    @property
    def sight_range(self) -> float:
        return 17.0

    @property
    def leash_range(self) -> float:
        return 44.0

    @property
    def attack_range(self) -> float:
        return 2.6

    @property
    def attack_cooldown(self) -> float:
        return 2.0

    @property
    def collision_radius(self) -> float:
        return 0.9

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        self._sense(dt_c)
        if self.is_stranded:  # the ebb caught it: crawl for the pool it came from
            self.windup_timer = 0.0
            self.engaged = False
            self._wander_x, self._wander_z = self.home_x, self.home_z
            return super().update_ai(dt, px, pz, world, player_alive=False)
        if not self._can_act(player_alive):
            self.windup_timer = 0.0
            return super().update_ai(dt, px, pz, world, player_alive=player_alive) * 0
        if self.is_winding_up:
            if self._step_windup(dt_c, world) and self._in_front(px, pz, self.STAB_REACH, 32.0):
                return max(1, int(round(self.attack_damage * 1.6)))
            return 0
        if self.special_cooldown_timer <= 0.0 and math.hypot(px - self.x, pz - self.z) <= self.STAB_REACH - 0.4:
            self._start_windup(px, pz)
            return 0
        self._orbit += self._orbit_dir * dt_c * 1.25
        ox = px + math.sin(self._orbit) * self.ORBIT_R
        oz = pz + math.cos(self._orbit) * self.ORBIT_R
        super().update_ai(dt, ox, oz, world, player_alive=player_alive)  # only ever swims: the stab is its attack
        self.attack_swing_timer = 0.0
        return 0


class TrapjawWorm(_TideHunter):
    """Lies buried and strikes straight up at the spot where its prey was standing, water or no water."""

    overhead_fx_height: float = 3.4
    WINDUP_S = 0.9
    SPECIAL_COOLDOWN = 3.0
    REACH: float = 7.5
    BITE_RADIUS: float = 1.7
    OUT_S: float = 2.4
    BURIED_DAMAGE: float = 0.2

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.mark: tuple[float, float] = (self.x, self.z)
        self.out_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "trapjaw_worm"

    @property
    def name(self) -> str:
        return "Trapjaw Worm"

    @property
    def is_out(self) -> bool:
        return self.out_timer > 0.0

    @property
    def is_lurking(self) -> bool:
        return self.alive and not self.is_out

    @property
    def damage_scale(self) -> float:
        return 1.0 if self.is_out else self.BURIED_DAMAGE

    @property
    def move_speed(self) -> float:
        return 0.0

    @property
    def wander_speed(self) -> float:
        return 0.0

    @property
    def sight_range(self) -> float:
        return self.REACH

    @property
    def leash_range(self) -> float:
        return self.REACH + 4.0

    @property
    def attack_range(self) -> float:
        return self.BITE_RADIUS

    @property
    def collision_radius(self) -> float:
        return 0.7

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        self._sense(dt_c)
        if not self.alive or self.is_stopped:
            self.windup_timer = 0.0
            return super().update_ai(dt, px, pz, world, player_alive=False)
        self._hold_still(dt_c)
        self.y = world.sample_ground(self.x, self.z)[0]
        if self.is_winding_up:
            self.windup_timer = max(0.0, self.windup_timer - dt_c)
            if self.windup_timer > 0.0:
                return 0
            self.x, self.z = self.mark
            self.y = world.sample_ground(self.x, self.z)[0]
            self.out_timer = self.OUT_S
            self.attack_swing_timer = 0.30
            self.engaged = True
            self.facing_deg = math.degrees(math.atan2(px - self.x, pz - self.z))
            if player_alive and math.hypot(px - self.x, pz - self.z) <= self.BITE_RADIUS:
                return max(1, int(round(self.attack_damage * 1.8)))
            return 0
        if self.is_out:
            self.out_timer = max(0.0, self.out_timer - dt_c)
            if not self.is_out:
                self.engaged = False
                self.x, self.z = self.home_x, self.home_z
                self.special_cooldown_timer = self.SPECIAL_COOLDOWN
            return 0
        self.engaged = False
        if (
            player_alive
            and self.temperament == "aggressive"
            and self.special_cooldown_timer <= 0.0
            and math.hypot(px - self.home_x, pz - self.home_z) <= self.REACH
            and world.sample_ground(px, pz)[0] < flats.HIGH_TIDE + 0.1  # it cannot come up through rock or decking
        ):
            self.mark = (px, pz)
            self.windup_timer = self.WINDUP_S
        return 0


class OldTidemother(_TideHunter):
    """The lobster the others came from. The ebb pens her in her pit behind her armour; the flood lets her out."""

    overhead_fx_height: float = 5.0
    WINDUP_S = 1.5
    SPECIAL_COOLDOWN = 9.0
    ARMOUR: float = 0.4
    WAVE_FROM: tuple[float, float] = (5.0, 13.0)
    WAVE_REACH: float = 14.0
    PEN_R: float = flats.PIT[2] + 5.0

    @property
    def species_id(self) -> str:
        return "tidemother"

    @property
    def name(self) -> str:
        return "Old Tidemother"

    @property
    def is_penned(self) -> bool:
        return flats.TIDE.level < -0.6

    @property
    def is_submerged(self) -> bool:
        return False  # there is no water here deep enough

    @property
    def damage_scale(self) -> float:
        return self.ARMOUR if self.is_penned and not self.is_winding_up and self.exposed_timer <= 0.0 else 1.0

    @property
    def move_speed(self) -> float:
        return (2.6 if self.is_penned else 5.2) * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.2

    @property
    def sight_range(self) -> float:
        return 19.0

    @property
    def leash_range(self) -> float:
        return 60.0

    @property
    def attack_range(self) -> float:
        return 4.6

    @property
    def attack_cooldown(self) -> float:
        return 2.1

    @property
    def collision_radius(self) -> float:
        return 1.9

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        self._sense(dt_c)
        if self.is_penned and math.hypot(px - self.home_x, pz - self.home_z) > self.PEN_R:
            self.engaged = False
            self.windup_timer = 0.0
            if math.hypot(self.x - self.home_x, self.z - self.home_z) > self.PEN_R:
                self._wander_x, self._wander_z = self.home_x, self.home_z
            return super().update_ai(dt, px, pz, world, player_alive=False)
        if not self._can_act(player_alive):
            self.windup_timer = 0.0
        if self.is_winding_up:
            reached = self._step_windup(dt_c, world) and self._in_front(px, pz, self.WAVE_REACH, 50.0)
            if reached and world.sample_ground(px, pz)[0] < flats.HIGH_TIDE + 0.1:  # it breaks on islands and wrecks
                d = max(0.5, math.hypot(px - self.x, pz - self.z))
                pull = min(15.0, d * 2.0)
                self._control = ("shove", (self.x - px) / d * pull, (self.z - pz) / d * pull)
                return self.attack_damage
            return 0
        dist = math.hypot(px - self.x, pz - self.z)
        if (
            self._can_act(player_alive)
            and self.special_cooldown_timer <= 0.0
            and self.WAVE_FROM[0] <= dist <= self.WAVE_FROM[1]
            and self.depth >= flats.DEEP
        ):
            self._start_windup(px, pz)
            return 0
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
