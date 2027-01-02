"""Shared "am I walking into something?" steering for monsters, party allies and fighting explorers.

Walkers head straight for their target and let the zone's collision push them back out of solid things, so a rock,
cart or fence squarely in the way used to hold them there, legs still going. `steer_step` replaces that raw
collision call: it returns the same position in open ground, notices when a walker has stopped getting anywhere, and
then walks it round the obstacle for a moment (longer, and to the other side, each time that fails).

Design invariants (keep when editing):
- State is one lazy `WalkerNav` per entity (`nav_of`); nothing is persisted.
- Progress is judged from where the entity really stood at each call, so a step the caller vetoes afterwards (deep
  water, a cliff) counts as blocked too.
- Open ground costs no extra collision queries; feelers run only at the moment a walker is found stuck.
- No random numbers here: seeded monster behaviour is unchanged until something actually gets stuck.
- Strollers with no fixed goal pass `detour=False` and pick somewhere else to go when `nav.stuck` is set.
- Explorers' everyday walking has its own richer version (`MMOSimulator._step_toward`).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
import math

CHECK_SECONDS = 0.45      # how long a walker may press on something before it counts as stuck
MIN_PROGRESS = 0.30       # fraction of the attempted distance that still counts as getting somewhere
MIN_SPEED = 0.05          # u/s; slower than this is standing, not walking
DETOUR_SECONDS = (0.8, 1.3, 2.0, 3.0, 4.0)
REST_SECONDS = 2.0        # catch breath after every detour length has failed, then try again
FORGET_SECONDS = 3.0      # unhindered walking after which earlier failures are forgotten
MAX_STEP_UP = 0.72
_SIDE_ANGLES = (55.0, 90.0, 125.0)
_BACK_OUT_FAILS = 3       # from this failure on, retreat diagonally first: the walker is in a pocket
_FEELER_STEP = 0.35


@dataclass
class WalkerNav:
    anchor_x: float = 0.0
    anchor_z: float = 0.0
    last_x: float = 0.0
    last_z: float = 0.0
    dir_x: float = 0.0        # direction and length of the previous attempted step
    dir_z: float = 0.0
    last_step: float = 0.0
    tried: float = 0.0        # distance attempted since the anchor was set
    elapsed: float = 0.0
    blocked_s: float = 0.0    # part of `elapsed` spent pressed against something
    angle_deg: float = 0.0    # current detour, relative to the way the walker wants to go
    detour_s: float = 0.0
    detour_age: float = 0.0
    rest_s: float = 0.0
    side: int = 0
    fails: int = 0
    free_s: float = 0.0
    pace: float = 1.0         # eased 0..1 share of the attempted speed really achieved (scale walk animation by it)
    stuck: bool = False       # set on the call that found the walker stuck
    stepped: bool = False     # set by every real step; tells a caller whether the AI already moved this frame
    wish_deg: float = 0.0     # heading the walker wants
    lean_deg: float = 0.0     # eased turn away from it while detouring

    @property
    def is_detouring(self) -> bool:
        return self.detour_s > 0.0 or self.rest_s > 0.0


def nav_of(owner) -> WalkerNav:
    nav = getattr(owner, "_nav", None)
    if nav is None:
        nav = owner._nav = WalkerNav()
    return nav


def _resolve(world, x: float, z: float, y: float, radius: float) -> tuple[float, float]:
    if hasattr(type(world), "resolve_collisions_3d"):
        return world.resolve_collisions_3d(x, z, y, player_radius=radius)
    return world.resolve_collisions(x, z, player_radius=radius)


def _ground(world, x: float, z: float, y: float) -> tuple[float, bool]:
    if hasattr(type(world), "sample_ground_3d"):
        return world.sample_ground_3d(x, z, y)
    return world.sample_ground(x, z)


ResolveFn = Callable[[float, float, float], "tuple[float, float]"]      # (x, z, radius) -> pushed-out (x, z)
_PROBE_RADIUS = 0.12


def resolver(world, y: float | None = None) -> ResolveFn:
    """Collision push-out of `world` as a plain `(x, z, radius)` function; pass `y` to pick the floor in multi-storey zones."""
    if y is not None and hasattr(type(world), "resolve_collisions_3d"):
        return lambda x, z, r: world.resolve_collisions_3d(x, z, y, player_radius=r)
    return lambda x, z, r: world.resolve_collisions(x, z, player_radius=r)


def clear_walk(resolve: ResolveFn, x0: float, z0: float, x1: float, z1: float, step: float = 0.12) -> bool:
    """True when nothing solid stands on the straight line between two points (endpoints included)."""
    n = max(1, math.ceil(math.hypot(x1 - x0, z1 - z0) / step))
    for i in range(n + 1):
        x, z = x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n
        rx, rz = resolve(x, z, _PROBE_RADIUS)
        if math.hypot(rx - x, rz - z) > 0.02:
            return False
    return True


def place_beside(
    resolve: ResolveFn, lx: float, lz: float, spots: Iterable[tuple[float, float]], radius: float,
    taken: Sequence[tuple[float, float]] = (),
) -> tuple[float, float]:
    """First of `spots` (best first) a companion can be put down on beside a leader standing at `(lx, lz)`.

    Collision push-out leaves a wall by its nearest face, so a spot inside a wall may come out on the far side of it:
    every place a companion is *put* (not walked to) must go through here. The leader's own footing is the last resort.
    """
    spots = list(spots)
    rx, rz = resolve(lx, lz, _PROBE_RADIUS)
    if spots and math.hypot(rx - lx, rz - lz) > 0.02:       # the leader is inside something: no line can be judged
        return resolve(*spots[0], radius)
    crowded = None
    for scale in (1.0, 0.55):
        for sx, sz in spots:
            x, z = resolve(lx + (sx - lx) * scale, lz + (sz - lz) * scale, radius)
            if math.hypot(x - lx, z - lz) < 0.55 or not clear_walk(resolve, lx, lz, x, z):
                continue
            if all(math.hypot(x - tx, z - tz) >= 0.6 for tx, tz in taken):
                return x, z
            crowded = crowded or (x, z)
    return crowded or (lx, lz)


def clear_distance(owner, world, ux: float, uz: float, reach: float, radius: float) -> float:
    """How far `owner` could walk in a straight line along `(ux, uz)`, up to `reach`: no walls, deep water or cliffs."""
    y = float(owner.y)
    # Heights are compared with the ground underfoot rather than `owner.y`: floaters hover above it.
    level, wet_now = _ground(world, owner.x, owner.z, y)
    water_blocked = getattr(owner, "is_water_blocked", None)
    n = max(1, math.ceil(reach / _FEELER_STEP))
    for i in range(1, n + 1):
        d = reach * i / n
        x, z = owner.x + ux * d, owner.z + uz * d
        rx, rz = _resolve(world, x, z, y, radius)
        gy, wet = _ground(world, x, z, level)
        barred = water_blocked(world, gy, wet) if water_blocked is not None else (wet and not wet_now)
        if math.hypot(rx - x, rz - z) > 0.05 or barred or abs(gy - level) > MAX_STEP_UP:
            return reach * (i - 1) / n
        level = gy
    return reach


def _turn(ux: float, uz: float, deg: float) -> tuple[float, float]:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return ux * c + uz * s, uz * c - ux * s


def _choose_detour(nav: WalkerNav, owner, world, ux: float, uz: float, radius: float) -> None:
    """Commit to a side (the roomier one first, the other one next time) or rest when boxed in or out of ideas."""
    if nav.fails >= len(DETOUR_SECONDS):
        nav.fails = 2
        nav.detour_s = 0.0
        nav.rest_s = REST_SECONDS
        return
    if nav.side == 0:
        left, right = (max(clear_distance(owner, world, *_turn(ux, uz, a * s), 3.0, radius) for a in _SIDE_ANGLES[:2])
                       for s in (-1, 1))
        nav.side = -1 if left > right else 1
    else:
        nav.side = -nav.side
    need = max(0.7, radius)
    angles = _SIDE_ANGLES[::-1] if nav.fails >= _BACK_OUT_FAILS else _SIDE_ANGLES
    for deg in (*(a * nav.side for a in angles), *(-a * nav.side for a in angles), 180.0):
        if clear_distance(owner, world, *_turn(ux, uz, deg), need, radius) >= need:
            nav.angle_deg = deg
            nav.detour_s = DETOUR_SECONDS[nav.fails]
            nav.detour_age = 0.0
            if deg != 180.0:
                nav.side = 1 if deg > 0.0 else -1
            nav.fails += 1
            return
    nav.detour_s = 0.0
    nav.rest_s = REST_SECONDS


def face_detour(owner) -> None:
    """Turn a detouring walker the way it is really going (its AI has just faced it at the target)."""
    nav = nav_of(owner)
    if abs(nav.lean_deg) > 1.0:
        owner.facing_deg = (nav.wish_deg + nav.lean_deg + 180.0) % 360.0 - 180.0


def steer_step(
    owner, world, nx: float, nz: float, dt: float, radius: float, *, detour: bool = True, nav: WalkerNav | None = None
) -> tuple[float, float]:
    """Where `owner` ends up when it tries to step to `(nx, nz)`: collision-resolved, and steered round obstacles.

    The caller still applies its own water and height checks to the result, as it would after `resolve_collisions`.
    Pass `nav` when a second system also moves this entity, so that neither one disturbs the other's bookkeeping.
    """
    nav = nav_of(owner) if nav is None else nav
    nav.stuck = False
    x, z, y = owner.x, owner.z, owner.y
    wish_x, wish_z = nx - x, nz - z
    step = math.hypot(wish_x, wish_z)
    if dt <= 0.0 or step < MIN_SPEED * dt:
        nav.pace = 1.0
        nav.lean_deg = 0.0
        return _resolve(world, nx, nz, y, radius)
    nav.stepped = True
    ux, uz = wish_x / step, wish_z / step
    nav.wish_deg = math.degrees(math.atan2(ux, uz))

    # 1. Did the previous step get anywhere? (A jump bigger than any step is a teleport or a shove: start afresh.)
    mx, mz = x - nav.last_x, z - nav.last_z
    if nav.last_step > 0.0 and math.hypot(mx, mz) <= nav.last_step * 3.0 + 0.05:
        forward = (mx * nav.dir_x + mz * nav.dir_z) / nav.last_step
        nav.tried += nav.last_step
        nav.elapsed += dt
        if forward < MIN_PROGRESS:
            nav.blocked_s += dt
        share = max(0.0, min(1.0, math.hypot(mx, mz) / nav.last_step))
        nav.pace += (share - nav.pace) * (1.0 - math.exp(-10.0 * dt))
    else:
        nav.tried = nav.elapsed = nav.blocked_s = 0.0
    if nav.elapsed == 0.0:
        nav.anchor_x, nav.anchor_z = x, z

    # 2. Verdict once per window
    if nav.elapsed >= CHECK_SECONDS:
        net = math.hypot(x - nav.anchor_x, z - nav.anchor_z)
        nav.stuck = net < nav.tried * MIN_PROGRESS and nav.blocked_s >= nav.elapsed * 0.5
        nav.tried = nav.elapsed = nav.blocked_s = 0.0
        nav.anchor_x, nav.anchor_z = x, z

    if not detour:
        nav.detour_s = nav.rest_s = 0.0
    elif nav.stuck and nav.rest_s <= 0.0:
        nav.free_s = 0.0
        _choose_detour(nav, owner, world, ux, uz, radius)
    elif not nav.is_detouring and nav.fails:
        nav.free_s += dt
        if nav.free_s >= FORGET_SECONDS:
            nav.fails = nav.side = 0

    # 3. Take the step: straight on, along the detour, or not at all while resting
    nav.last_x, nav.last_z = x, z
    if nav.rest_s > 0.0:
        nav.rest_s = max(0.0, nav.rest_s - dt)
        nav.last_step = 0.0
        nav.pace *= math.exp(-10.0 * dt)
        return x, z
    if nav.detour_s > 0.0:
        before = nav.detour_age
        nav.detour_s = max(0.0, nav.detour_s - dt)
        nav.detour_age += dt
        # Every quarter second, see whether the way ahead has opened up (looking further after each failure).
        ahead = 1.4 if nav.fails < _BACK_OUT_FAILS else 1.2 * nav.fails
        if int(nav.detour_age * 4.0) > int(before * 4.0) and clear_distance(owner, world, ux, uz, ahead, radius) >= ahead:
            nav.detour_s = 0.0
        else:
            ux, uz = _turn(ux, uz, nav.angle_deg)
    nav.lean_deg += ((nav.angle_deg if nav.detour_s > 0.0 else 0.0) - nav.lean_deg) * (1.0 - math.exp(-9.0 * dt))
    nav.dir_x, nav.dir_z, nav.last_step = ux, uz, step
    return _resolve(world, x + ux * step, z + uz * step, y, radius)
