"""Where supply wagons drive: a dry route across open ground between two stops (`core/supply_wagons.py`).

A coarse grid search over the world's cached heightfield, worked out once per pair of stops and kept. The wagon sim only
knows how far along a trip is; `wagon_xz` turns that into a place on the route for the 3D wagon, the map and ambushes.
"""
from __future__ import annotations

import heapq
import math
from typing import Any

from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, OUTPOST_SITES, WALL_SOUTH_Z, local_to_world
from core.supply_wagons import CASTLE_ID, MARKET_ID, SupplyWagon, stop_pos

Point = tuple[float, float]

CELL: float = 7.0
FORT_BERTH: float = 13.0          # wagons keep this far from forts that are not theirs
_WET, _WATER_COST, _SLOPE_COST = 1e6, 60.0, 3.0
_MAX_NODES = 6000

_ROUTES: dict[tuple[int, str, str], tuple[list[Point], list[float]]] = {}


def stop_door(stop_id: str) -> Point:
    """Where a wagon loads: outside a fort's front gate, at the market or before the castle."""
    site = OUTPOST_SITE_BY_ID.get(stop_id)
    return stop_pos(stop_id) if site is None else local_to_world(site, 0.0, WALL_SOUTH_Z - 3.4)


def _search(world: Any, a: Point, b: Point, ends: tuple[str, str]) -> list[Point]:
    """A* from `a` to `b`. Water costs a lot but is never forbidden, so there is always a way (over a ford)."""
    ox, oz = a
    others = [(s.x, s.z) for s in OUTPOST_SITES if s.site_id not in ends]
    goal = (round((b[0] - ox) / CELL), round((b[1] - oz) / CELL))
    seen: dict[tuple[int, int], tuple[float, bool, bool]] = {}

    def cell(c: tuple[int, int]) -> tuple[float, bool, bool]:
        got = seen.get(c)
        if got is None:
            x, z = ox + c[0] * CELL, oz + c[1] * CELL
            y, wet = world.sample_ground(x, z)
            tight = not world.is_clear(x, z, 1.6) or any(abs(x - sx) < FORT_BERTH and abs(z - sz) < FORT_BERTH
                                                         for sx, sz in others)
            got = seen[c] = (y, wet, tight)
        return got

    best: dict[tuple[int, int], float] = {(0, 0): 0.0}
    came: dict[tuple[int, int], tuple[int, int]] = {}
    heap: list[tuple[float, tuple[int, int]]] = [(0.0, (0, 0))]
    done: set[tuple[int, int]] = set()
    while heap and len(done) < _MAX_NODES:
        _f, cur = heapq.heappop(heap)
        if cur in done:
            continue
        done.add(cur)
        if cur == goal:
            break
        y0 = cell(cur)[0]
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if not dx and not dz:
                    continue
                nxt = (cur[0] + dx, cur[1] + dz)
                if nxt in done:
                    continue
                y, wet, tight = cell(nxt)
                run = math.hypot(dx, dz)
                cost = best[cur] + run + _SLOPE_COST * abs(y - y0) / CELL + (_WATER_COST if wet else 0.0) + (8.0 if tight else 0.0)
                if cost < best.get(nxt, math.inf):
                    best[nxt], came[nxt] = cost, cur
                    heapq.heappush(heap, (cost + math.hypot(goal[0] - nxt[0], goal[1] - nxt[1]), nxt))
    if goal not in came and goal != (0, 0):
        return [a, b]
    cells = [goal]
    while cells[-1] in came:
        cells.append(came[cells[-1]])
    pts = [(ox + c[0] * CELL, oz + c[1] * CELL) for c in reversed(cells)]
    pts = [a, *pts[1:-1], b]
    for _ in range(2):                    # round off the grid corners
        pts = [pts[0], *((pts[i - 1][0] + 2 * pts[i][0] + pts[i + 1][0], pts[i - 1][1] + 2 * pts[i][1] + pts[i + 1][1])
                         for i in range(1, len(pts) - 1)), pts[-1]]
        pts = [pts[0], *((x / 4.0, z / 4.0) for x, z in pts[1:-1]), pts[-1]]
    return pts


def route(world: Any, origin: str, dest: str) -> tuple[list[Point], list[float]]:
    """`(points, running length at each point)` from `origin` to `dest`."""
    key = (id(world), origin, dest)
    got = _ROUTES.get(key)
    if got is None:
        back = _ROUTES.get((id(world), dest, origin))
        if back:
            pts = back[0][::-1]
        elif dest == CASTLE_ID and origin != MARKET_ID:       # the castle road is the market road and a little further
            pts = route(world, origin, MARKET_ID)[0] + route(world, MARKET_ID, CASTLE_ID)[0][1:]
        else:
            pts = _search(world, stop_door(origin), stop_door(dest), (origin, dest))
        run = [0.0]
        for p, q in zip(pts, pts[1:]):
            run.append(run[-1] + math.dist(p, q))
        got = _ROUTES[key] = (pts, run)
    return got


def live_progress(w: SupplyWagon, hour_fraction: float) -> float:
    """Trip progress 0..1 between the sim's hourly steps. A stopped wagon stays put."""
    if w.ambushed:
        return w.progress
    done = w.hours_done + max(0.0, min(1.0, hour_fraction))
    if w.ambush_at >= 0.0:
        done = min(done, w.ambush_at)
    return max(0.0, min(1.0, done / max(0.01, w.hours_total)))


def wagon_xz(world: Any, w: SupplyWagon, hour_fraction: float = 0.0) -> tuple[float, float, float]:
    """`(x, z, facing_deg)` of a wagon on its route."""
    pts, run = route(world, w.origin, w.dest)
    at = live_progress(w, hour_fraction) * run[-1]
    i = 1
    while i < len(run) - 1 and run[i] < at:
        i += 1
    (ax, az), (bx, bz) = pts[i - 1], pts[i]
    t = max(0.0, min(1.0, (at - run[i - 1]) / max(1e-6, run[i] - run[i - 1])))
    return ax + (bx - ax) * t, az + (bz - az) * t, math.degrees(math.atan2(bx - ax, bz - az))
