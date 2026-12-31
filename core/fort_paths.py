"""Way-finding round and through fort walls, for walkers whose local steering only sees a metre ahead.

`FortPaths.waypoint` answers "which point should I head for first?": the target itself in open country, or the next
corner or gate when a fort's wall stands in between. Annexes against the walls (`core/fort_works.py`)
count as wall; buildings inside the walls stay the job of local steering.
"""
from __future__ import annotations

import math

from core.fort_works import PlotView, plot_rects
from core.frontier_outposts_site import (
    WALL_HALF_X,
    WALL_NORTH_Z,
    WALL_SOUTH_Z,
    OutpostSiteSpec,
    fort_enclosure,
    local_to_world,
    world_to_local,
)

Point = tuple[float, float]

CLEARANCE = 0.45      # how far a planned line keeps from the walls
# Corner points stand this far outside the side, front and back walls, clear of the annexes.
_OUT_SIDE, _OUT_FRONT, _OUT_BACK = 3.75, 4.6, 2.0
_REACHED = 0.45


def _crosses(p: Point, q: Point, rect: tuple[float, float, float, float]) -> bool:
    """True when segment `p`-`q` touches the axis-aligned `(cx, cz, half_x, half_z)`."""
    t0, t1 = 0.0, 1.0
    for a, b, c, h in ((p[0], q[0], rect[0], rect[2]), (p[1], q[1], rect[1], rect[3])):
        d = b - a
        if abs(d) < 1e-9:
            if abs(a - c) >= h:
                return False
            continue
        lo, hi = (c - h - a) / d, (c + h - a) / d
        if lo > hi:
            lo, hi = hi, lo
        t0, t1 = max(t0, lo), min(t1, hi)
        if t0 >= t1:
            return False
    return True


class FortPaths:
    """Gate and corner routes for one walled fort."""

    def __init__(self, site: OutpostSiteSpec, rects: list[tuple[float, float, float, float]]) -> None:
        self.site = site
        self._rects = [(x, z, hx + CLEARANCE, hz + CLEARANCE) for x, z, hx, hz in rects]
        self._reach = math.hypot(WALL_HALF_X + _OUT_SIDE, WALL_SOUTH_Z - _OUT_FRONT)
        w, s, n = WALL_HALF_X, WALL_SOUTH_Z, WALL_NORTH_Z
        self._nodes: list[Point] = [
            *((sx * (w + _OUT_SIDE), z) for sx in (-1.0, 1.0) for z in (s - _OUT_FRONT, n + _OUT_BACK)),
            (0.0, s - _OUT_FRONT), (0.0, s - 1.8), (0.0, s + 1.8),
        ]
        # Shortest distance and first step between every pair of nodes (Floyd-Warshall, once per rebuild).
        k = len(self._nodes)
        self._dist = [
            [math.dist(a, b) if self._clear(a, b) else math.inf for b in self._nodes] for a in self._nodes
        ]
        self._next = [list(range(k)) for _ in range(k)]
        for m in range(k):
            for i in range(k):
                for j in range(k):
                    d = self._dist[i][m] + self._dist[m][j]
                    if d < self._dist[i][j] - 1e-9:
                        self._dist[i][j] = d
                        self._next[i][j] = self._next[i][m]

    def _clear(self, p: Point, q: Point) -> bool:
        return not any(_crosses(p, q, r) for r in self._rects)

    def _to_local(self, x: float, z: float) -> Point:
        return world_to_local(self.site, x, z)

    def _misses(self, x: float, z: float, tx: float, tz: float) -> bool:
        """Cheap test: the straight walk never comes near this fort."""
        dx, dz = tx - x, tz - z
        d2 = dx * dx + dz * dz
        t = 0.0 if d2 < 1e-9 else max(0.0, min(1.0, ((self.site.x - x) * dx + (self.site.z - z) * dz) / d2))
        return math.hypot(x + dx * t - self.site.x, z + dz * t - self.site.z) > self._reach

    def waypoint(self, x: float, z: float, tx: float, tz: float) -> Point | None:
        """First point to walk to on the way to `(tx, tz)`, or None when no wall is in the way (or no route exists)."""
        if self._misses(x, z, tx, tz):
            return None
        p, q = self._to_local(x, z), self._to_local(tx, tz)
        if self._clear(p, q):
            return None
        nodes = self._nodes
        ends = [(j, math.dist(n, q)) for j, n in enumerate(nodes) if self._clear(n, q)]
        best, first = math.inf, None
        for i, n in enumerate(nodes):
            here = math.dist(p, n)
            if not self._clear(p, n):
                continue
            for j, tail in ends:
                total = here + self._dist[i][j] + tail
                if total >= best:
                    continue
                step: Point | None = n
                if here < _REACHED:     # already standing on it: aim for the one after
                    step = q if i == j else nodes[self._next[i][j]]
                best, first = total, step
        return None if first is None else local_to_world(self.site, *first)


def fort_paths_for(site: OutpostSiteSpec, stage: str, tier: int, plots: tuple[PlotView, ...] = ()) -> FortPaths | None:
    """Routes for `site`, or None while it has no closed wall."""
    enclosure = fort_enclosure(stage, tier)
    if enclosure is None or enclosure.level < 2:
        return None
    return FortPaths(site, enclosure.collider_rects() + plot_rects(plots))
