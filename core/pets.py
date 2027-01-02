"""Cosmetic Familiar follow AI (engine-agnostic, zero combat coupling).

A pet is deliberately *not* a `Monster`: it is never placed in any monster list, so threat/targeting, AoE, afflictions,
Bardic Song auras, ecology, XP and `WorldData` saves can never see it. It has exactly one behaviour: trail the player
at a back-and-to-the-side offset without ever standing in the way.

* **Follow** — chase an anchor behind/beside the player (anchored on the player's smoothed travel direction so it does
  not jitter when the player turns), speeding up to catch up and idling once close.
* **Stay out of the way** — no collision with the player; if the player walks into its personal space it sidesteps.
* **Ground pets** stay on terrain (`sample_ground`), never enter water and never climb steps taller than the player can.
* **Hover pets** float `hover_base ± hover_amp` above the ground, hard-capped at `HOVER_MAX_ABOVE_GROUND` (shoulder level).
* **Catch-up** — a zone change, teleport (e.g. Wizard's Portal) or a gap over `SNAP_DISTANCE` snaps it next to the player.

`PetManager` owns the single active pet (one at a time) and is the only thing the app loop talks to. The only persisted
state lives on `PlayerProfile` (`active_pet`, `pets_discovered`).
"""
from __future__ import annotations

import math
import random
from typing import Any, Callable

from assets.items.pet_catalog import PET_SPEC_BY_ID, PET_SPECS, PetSpec

HOVER_MAX_ABOVE_GROUND: float = 1.25   # hover pets never rise above (about) the player's shoulder
HOVER_MIN_ABOVE_GROUND: float = 0.55
SNAP_DISTANCE: float = 14.0            # farther than this from the player -> teleport beside them
PERSONAL_SPACE: float = 0.95           # the player walking inside this radius makes the pet step aside
ARRIVE_RADIUS: float = 0.35            # close enough to the anchor to stand idle
STEP_UP_LIMIT: float = 0.72            # same ledge limit the player uses
SPRINT_MULT_MAX: float = 2.1
IDLE_SIT_AFTER_S: float = 3.0
FAMILIAR_DROP_ODDS: int = 2000        # a drop-only familiar falls from about 1 hostile kill in this many

# (ground_y, in_water) at a point; `ref_y` lets multi-floor interiors pick the right floor.
GroundFn = Callable[[float, float, float], "tuple[float, bool]"]
# Collision push-out for a candidate (x, z) with the current height.
CollideFn = Callable[[float, float, float], "tuple[float, float]"]


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def _slide(x: float, z: float, tx: float, tz: float, y: float, collide: CollideFn) -> tuple[float, float]:
    """Move from `(x, z)` toward `(tx, tz)` in steps too short to come out on the far side of a wall."""
    n = max(1, math.ceil(math.hypot(tx - x, tz - z) / 0.2))
    sx, sz = (tx - x) / n, (tz - z) / n
    for _ in range(n):
        x, z = collide(x + sx, z + sz, y)
    return x, z


class CosmeticPet:
    """One follower. Pure state + steering; rendering reads `x/y/z/facing_deg/moving/phase`."""

    def __init__(self, spec: PetSpec) -> None:
        self.spec = spec
        self.x = 0.0
        self.z = 0.0
        self.y = 0.0                 # render height (ground for walkers; ground + hover for floaters)
        self.ground_y = 0.0
        self.facing_deg = 0.0
        self.moving = False
        self.speed_now = 0.0
        self.idle_time = 0.0
        self.phase = 0.0             # animation clock (walk cycle / bob / wing flap)
        self._heading_x = 0.0        # smoothed player travel direction (unit); (0,0) until the player has moved
        self._heading_z = -1.0
        self._last_px: float | None = None
        self._last_pz: float | None = None

    @property
    def is_hover(self) -> bool:
        return self.spec.locomotion == "hover"

    # ------------------------------------------------------------------ placement
    def place_near(
        self,
        px: float,
        py: float,
        pz: float,
        player_facing_deg: float,
        ground: GroundFn,
        collide: CollideFn | None = None,
    ) -> None:
        """Snap beside the player (behind-and-aside), settling on the ground."""
        rad = math.radians(player_facing_deg)
        fx, fz = math.sin(rad), math.cos(rad)
        self._heading_x, self._heading_z = fx, fz
        ax, az = self._anchor(px, pz)
        if collide is not None:
            ax, az = _slide(px, pz, ax, az, py, collide)
        self.x, self.z = ax, az
        gy, _w = ground(self.x, self.z, py)
        if abs(gy - py) > 1.5:  # anchor landed on a cliff/wall: just use the player's own footing
            self.x, self.z, gy = px, pz, py
        self.ground_y = gy
        self._apply_height(0.0)
        self.facing_deg = player_facing_deg
        self._last_px, self._last_pz = px, pz
        self.moving = False
        self.speed_now = 0.0
        self.idle_time = 0.0

    # ------------------------------------------------------------------ steering
    def _anchor(self, px: float, pz: float) -> tuple[float, float]:
        """Point behind the player's travel direction, shifted to the side (so it trails and stays out of the way)."""
        hx, hz = self._heading_x, self._heading_z
        rx, rz = hz, -hx  # right-hand vector of the heading (matches camera yaw convention)
        d = self.spec.follow_dist
        s = self.spec.side_offset
        return px - hx * d + rx * s, pz - hz * d + rz * s

    def update(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        ground: GroundFn,
        collide: CollideFn | None = None,
        player_facing_deg: float | None = None,
    ) -> None:
        """Follow the player with easing, sidestepping when crowded, and animate the idle and moving poses."""
        dt = max(0.0, min(0.1, float(dt)))
        if dt <= 0.0:
            return
        self.phase += dt

        dist_player = math.hypot(self.x - px, self.z - pz)
        if dist_player > SNAP_DISTANCE:
            facing = (
                player_facing_deg
                if player_facing_deg is not None
                else math.degrees(math.atan2(self._heading_x, self._heading_z))
            )
            self.place_near(px, py, pz, facing, ground, collide)
            return

        # Track the player's smoothed travel direction (only while they are actually moving, not teleporting).
        if self._last_px is not None and self._last_pz is not None:
            mx, mz = px - self._last_px, pz - self._last_pz
            mlen = math.hypot(mx, mz)
            if 1e-3 < mlen <= SNAP_DISTANCE and mlen / dt > 0.4:
                blend = 1.0 - math.exp(-3.2 * dt)
                nx, nz = mx / mlen, mz / mlen
                hx = self._heading_x + (nx - self._heading_x) * blend
                hz = self._heading_z + (nz - self._heading_z) * blend
                hl = math.hypot(hx, hz)
                if hl > 1e-4:
                    self._heading_x, self._heading_z = hx / hl, hz / hl
        self._last_px, self._last_pz = px, pz

        ax, az = self._anchor(px, pz)
        to_ax, to_az = ax - self.x, az - self.z
        dist_anchor = math.hypot(to_ax, to_az)

        vx = vz = 0.0
        speed = 0.0
        if dist_player < PERSONAL_SPACE:
            # Player is crowding the pet: slide out along the line away from them (never block their path).
            ox, oz = self.x - px, self.z - pz
            ol = math.hypot(ox, oz)
            if ol < 1e-4:
                ox, oz, ol = -self._heading_x, -self._heading_z, 1.0
            speed = self.spec.walk_speed * 1.35
            vx, vz = ox / ol * speed, oz / ol * speed
        elif dist_anchor > ARRIVE_RADIUS:
            catch_up = 1.0 + min(SPRINT_MULT_MAX - 1.0, max(0.0, (dist_anchor - 1.2) * 0.45))
            speed = self.spec.walk_speed * catch_up
            # Ease in near the anchor so it does not overshoot and wobble.
            speed *= min(1.0, 0.35 + dist_anchor / 1.6)
            vx, vz = to_ax / dist_anchor * speed, to_az / dist_anchor * speed

        if speed > 0.0:
            self._advance(dt, vx, vz, py, ground, collide)
        else:
            self.moving = False
            self.speed_now = 0.0

        if self.moving:
            self.idle_time = 0.0
        else:
            self.idle_time += dt
        self._settle_height(dt, py, ground)

    def _advance(self, dt: float, vx: float, vz: float, py: float, ground: GroundFn, collide: CollideFn | None) -> None:
        nx, nz = self.x + vx * dt, self.z + vz * dt
        if collide is not None:
            nx, nz = _slide(self.x, self.z, nx, nz, self.ground_y, collide)
        gy, in_water = ground(nx, nz, self.ground_y)
        blocked = (not self.is_hover and in_water) or (gy > self.ground_y + STEP_UP_LIMIT)
        if blocked:
            # Try sliding along each axis before giving up.
            for cx, cz in ((nx, self.z), (self.x, nz)):
                gy2, w2 = ground(cx, cz, self.ground_y)
                if not ((not self.is_hover and w2) or gy2 > self.ground_y + STEP_UP_LIMIT):
                    nx, nz, gy, blocked = cx, cz, gy2, False
                    break
        if blocked:
            self.moving = False
            self.speed_now = 0.0
            return
        moved = math.hypot(nx - self.x, nz - self.z)
        if moved > 1e-5:
            target_face = math.degrees(math.atan2(nx - self.x, nz - self.z))
            turn = _wrap_deg(target_face - self.facing_deg)
            self.facing_deg = _wrap_deg(self.facing_deg + turn * min(1.0, 12.0 * dt))
        self.x, self.z = nx, nz
        self.ground_y = gy
        self.moving = moved / dt > 0.25
        self.speed_now = moved / dt

    def _settle_height(self, dt: float, py: float, ground: GroundFn) -> None:
        gy, _w = ground(self.x, self.z, self.ground_y)
        if abs(gy - self.ground_y) > 2.0:  # fell off an edge / floor changed: trust the player's floor
            gy = py
        self.ground_y = gy
        self._apply_height(dt)

    def _apply_height(self, _dt: float) -> None:
        if self.is_hover:
            bob = math.sin(self.phase * 2.6) * self.spec.hover_amp
            h = self.spec.hover_base + bob
            h = max(HOVER_MIN_ABOVE_GROUND, min(HOVER_MAX_ABOVE_GROUND, h))
            self.y = self.ground_y + h
        else:
            self.y = self.ground_y

    @property
    def is_sitting(self) -> bool:
        """Ground pets settle down after the player has stood still for a few seconds (render hint only)."""
        return (not self.is_hover) and (not self.moving) and self.idle_time >= IDLE_SIT_AFTER_S


class PetManager:
    """Owns the single active cosmetic pet. Never touches monsters, combat, buffs or saves."""

    def __init__(self) -> None:
        self.pet: CosmeticPet | None = None
        self._zone_key: str | None = None

    @property
    def active_pet_id(self) -> str:
        return self.pet.spec.pet_id if self.pet is not None else ""

    def summon(self, pet_id: str, px: float, py: float, pz: float, player_facing_deg: float, ground: GroundFn,
               zone_key: str | None = None, collide: CollideFn | None = None) -> bool:
        spec = PET_SPEC_BY_ID.get(str(pet_id))
        if spec is None:
            return False
        self.pet = CosmeticPet(spec)
        self.pet.place_near(px, py, pz, player_facing_deg, ground, collide)
        self._zone_key = zone_key
        return True

    def dismiss(self) -> None:
        self.pet = None
        self._zone_key = None

    def snap(self, px: float, py: float, pz: float, player_facing_deg: float, ground: GroundFn,
             collide: CollideFn | None = None, zone_key: str | None = None) -> None:
        """Immediately place the active pet beside the player (room/zone transition or teleport)."""
        if self.pet is None:
            return
        if zone_key is not None:
            self._zone_key = zone_key
        self.pet.place_near(px, py, pz, player_facing_deg, ground, collide)

    def toggle(self, pet_id: str, px: float, py: float, pz: float, player_facing_deg: float, ground: GroundFn,
               zone_key: str | None = None, collide: CollideFn | None = None) -> bool:
        """Summon `pet_id`, or dismiss it if it is already the active pet. Returns True when a pet is now active."""
        if self.pet is not None and self.pet.spec.pet_id == pet_id:
            self.dismiss()
            return False
        return self.summon(pet_id, px, py, pz, player_facing_deg, ground, zone_key, collide)

    def update(self, dt: float, px: float, py: float, pz: float, player_facing_deg: float, ground: GroundFn,
               collide: CollideFn | None = None, zone_key: str | None = None) -> None:
        pet = self.pet
        if pet is None:
            return
        if zone_key != self._zone_key:
            # Zone/room change: no walking across rooms or worlds, just reappear beside the player.
            self._zone_key = zone_key
            pet.place_near(px, py, pz, player_facing_deg, ground, collide)
            return
        pet.update(dt, px, py, pz, ground, collide, player_facing_deg=player_facing_deg)


def roll_familiar_drop(species_id: str | None, xp_reward: int, rng: random.Random | None = None) -> str | None:
    """Item id of a drop-only familiar charm left by a kill, or None (nearly always).

    Only real foes count: critters and allies award no XP, and chests are not monsters.
    """
    if int(xp_reward or 0) <= 0 or str(species_id or "") == "loot_chest":
        return None
    r = rng or random
    for spec in PET_SPECS:
        if spec.drop_only and r.randrange(FAMILIAR_DROP_ODDS) == 0:
            return spec.item_id
    return None


def owns_pet_item(inventory: Any, pet_id: str) -> bool:
    """True if any bag slot holds the charm that summons `pet_id` (used to auto-dismiss a sold/dropped pet)."""
    spec = PET_SPEC_BY_ID.get(str(pet_id))
    if spec is None or inventory is None:
        return False
    for bag in getattr(inventory, "bags", ()) or ():
        for it in getattr(bag, "slots", ()) or ():
            if it is not None and str(getattr(it, "item_id", "")) == spec.item_id:
                return True
    return False
