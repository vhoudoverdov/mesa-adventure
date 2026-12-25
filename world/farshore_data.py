"""The Far Shore: the expansion region Navigator Orlan sails to (engine-independent).

It is part of the same world as the realm, but sits far off along +X with nothing in between and no way to walk
across. It owns its heightfield, water and ground colours; `world.overworld_data` hands terrain queries to this
module for any point past `SPLIT_X`, so callers elsewhere need no special cases. A query array must not straddle
the split.
"""
from __future__ import annotations

import math
import random

import numpy as np

CENTER_X = 2000.0
HALF = 150.0
SPLIT_X = 1000.0  # anything east of this is the Far Shore
X_MIN, X_MAX = CENTER_X - HALF, CENTER_X + HALF
Z_MIN, Z_MAX = -HALF, HALF
EDGE_MARGIN = 6.0

SEA_LEVEL = 0.0
SHORE_Z = -56.0
BIOME_IDS: tuple[str, ...] = ("farshore", "savannah")
BIOME_DISPLAY_NAMES: dict[str, str] = {"farshore": "WYRMFALL STRAND", "savannah": "EMBER SAVANNAH"}

LANDING = (CENTER_X, -49.0, 0.0)  # (x, z, facing_deg): the beach at the head of the jetty, looking inland
ORLAN_POS = (CENTER_X + 4.2, -50.5)
JETTY_X, JETTY_Z, JETTY_HALF_X, JETTY_HALF_Z = CENTER_X - 3.0, -63.0, 1.5, 9.0
JETTY_Y = 0.55
# Orlan's sailboat at each post: (x, z, yaw). The cove one rides the realm's sea, off Orlan's headland.
FAR_BOAT = (CENTER_X - 6.6, -66.0, 0.0)
COVE_BOAT = (45.0, -171.0, 70.0)
COVE_WATER_Y = -0.22

DRAGON_SPAWNS: tuple[tuple[float, float, float], ...] = (  # (x, z, facing_deg)
    (CENTER_X - 18.0, -10.0, 160.0),
    (CENTER_X + 3.0, -3.0, 190.0),
    (CENTER_X + 21.0, -13.0, 220.0),
)

# The rest of the savannah's wildlife, further inland: (species, x, z, facing_deg).
WILDLIFE_SPAWNS: tuple[tuple[str, float, float, float], ...] = (
    ("ember_cobra", CENTER_X - 30.0, 24.0, 150.0),
    ("ember_cobra", CENTER_X + 8.0, 34.0, 185.0),
    ("ember_cobra", CENTER_X + 34.0, 20.0, 210.0),
    ("scavenger", CENTER_X - 58.0, 30.0, 120.0),
    ("scavenger", CENTER_X - 55.0, 33.0, 135.0),
    ("scavenger", CENTER_X - 60.0, 35.0, 150.0),
    ("scavenger", CENTER_X - 54.0, 28.0, 105.0),
    ("scavenger", CENTER_X + 57.0, 38.0, 230.0),
    ("scavenger", CENTER_X + 61.0, 41.0, 245.0),
    ("scavenger", CENTER_X + 54.0, 42.0, 215.0),
    ("ironhorn", CENTER_X - 24.0, 56.0, 80.0),
    ("ironhorn", CENTER_X + 6.0, 62.0, 200.0),
    ("ironhorn", CENTER_X + 34.0, 54.0, 300.0),
    ("grass_python", CENTER_X - 34.0, 88.0, 160.0),
    ("grass_python", CENTER_X - 4.0, 100.0, 190.0),
    ("grass_python", CENTER_X + 26.0, 84.0, 220.0),
    ("grass_python", CENTER_X + 40.0, 104.0, 200.0),
)
TALL_GRASS_Z = (72.0, 116.0)  # the deep meadow where the pythons lie
TALL_GRASS_HALF_X = 62.0


def is_far(x) -> bool:
    """True when `x` (scalar or array) lies on the Far Shore."""
    if isinstance(x, (int, float)):
        return x > SPLIT_X
    return float(np.min(x)) > SPLIT_X


def _shore_z(x):
    lx = x - CENTER_X
    return SHORE_Z + 3.5 * np.sin(lx * 0.047) + 1.6 * np.sin(lx * 0.131)


def biome_at(x: float, z: float) -> str:
    return "farshore" if z < float(_shore_z(x)) + 17.0 else "savannah"


def terrain_height(x, z):
    """Sea floor, beach, a low dune crest, rolling savannah and the rim bluffs that close the region."""
    d = z - _shore_z(x)  # distance inland of the waterline
    lx = x - CENTER_X
    beach = np.clip(d * 0.055, -1.8, 0.75)
    dune = 0.85 * np.exp(-(((d - 18.0) / 5.0) ** 2))
    inland = np.clip((d - 12.0) / 22.0, 0.0, 1.0)
    swell = 0.55 + 0.42 * np.sin(lx * 0.061 + 0.8) * np.cos(z * 0.053) + 0.26 * np.sin(lx * 0.023 - z * 0.037)
    h = beach + dune + inland * swell
    edge = np.maximum(np.clip((np.abs(lx) - 118.0) / 24.0, 0.0, 1.0), np.clip((z - 118.0) / 24.0, 0.0, 1.0))
    edge = edge * np.clip(d / 20.0, 0.0, 1.0)  # no bluffs out at sea
    return (h + 7.5 * edge * edge * (3.0 - 2.0 * edge))[()]


def water_level(x, z):
    return (np.zeros(np.broadcast(x, z).shape) + SEA_LEVEL)[()]


_GRID_N = 384
_GRID_STEP = 2.0 * HALF / (_GRID_N - 1)
_grid: np.ndarray | None = None


def ground_fast(x: float, z: float) -> tuple[float, float]:
    """Bilinear (terrain_y, water_y) lookup from a lazily built grid covering only this region."""
    global _grid
    if not (X_MIN < x < X_MAX and Z_MIN < z < Z_MAX):
        return float(terrain_height(x, z)), SEA_LEVEL
    if _grid is None:
        xs, zs = np.meshgrid(np.linspace(X_MIN, X_MAX, _GRID_N), np.linspace(Z_MIN, Z_MAX, _GRID_N))
        _grid = np.asarray(terrain_height(xs, zs), dtype=np.float32)
    fx, fz = (x - X_MIN) / _GRID_STEP, (z - Z_MIN) / _GRID_STEP
    ix, iz = min(int(fx), _GRID_N - 2), min(int(fz), _GRID_N - 2)
    tx, tz = fx - ix, fz - iz
    g = _grid
    near = float(g[iz, ix]) * (1.0 - tx) + float(g[iz, ix + 1]) * tx
    far = float(g[iz + 1, ix]) * (1.0 - tx) + float(g[iz + 1, ix + 1]) * tx
    return near * (1.0 - tz) + far * tz, SEA_LEVEL


def clamp(x: float, z: float) -> tuple[float, float]:
    return (
        max(X_MIN + EDGE_MARGIN, min(X_MAX - EDGE_MARGIN, x)),
        max(Z_MIN + EDGE_MARGIN, min(Z_MAX - EDGE_MARGIN, z)),
    )


def ground_rgb(x: np.ndarray, z: np.ndarray, y: np.ndarray, par: np.ndarray, steep: np.ndarray) -> np.ndarray:
    """Per-vertex 0-255 ground colours; `par` (light/dark noise) and `steep` carry a trailing length-1 axis."""

    def shade(light, dark):
        return np.array(light) * par + np.array(dark) * (1.0 - par)

    def blend(base, rgb, w):
        return base * (1.0 - w) + np.asarray(rgb) * w

    d = (z - _shore_z(x))[..., None]
    sand = shade((232.0, 214.0, 168.0), (216.0, 196.0, 150.0))
    grass = shade((208.0, 170.0, 78.0), (188.0, 148.0, 64.0))
    patch = (0.5 + 0.5 * np.sin(x * 0.093) * np.sin(z * 0.117 + 1.9))[..., None]
    grass = blend(grass, shade((178.0, 112.0, 62.0), (160.0, 98.0, 54.0)), np.clip((patch - 0.62) / 0.2, 0.0, 1.0))
    rgb = blend(sand, grass, np.clip((d - 17.0) / 7.0, 0.0, 1.0))
    rock = shade((168.0, 90.0, 62.0), (138.0, 72.0, 52.0))
    return blend(rgb, rock, np.maximum(steep, np.clip((y[..., None] - 2.6) / 1.4, 0.0, 1.0)))


def _layout() -> tuple[tuple[str, float, float, float, float], ...]:
    """Deterministic scenery as (kind, x, z, scale, yaw), for the scene builder. None of it is solid."""
    rng = random.Random(20261224)
    out: list[tuple[str, float, float, float, float]] = []

    def scatter(kind: str, count: int, z_lo: float, z_hi: float, gap: float, scale: tuple[float, float]) -> None:
        placed = 0
        for _ in range(count * 12):
            if placed >= count:
                return
            x = rng.uniform(X_MIN + 14.0, X_MAX - 14.0)
            z = rng.uniform(z_lo, z_hi)
            d = z - float(_shore_z(x))
            if d < 3.0 or math.hypot(x - LANDING[0], z - LANDING[1]) < 9.0:
                continue
            if any(math.hypot(x - dx, z - dz) < 9.0 for dx, dz, _ in DRAGON_SPAWNS):
                continue
            if any(math.hypot(x - ox, z - oz) < gap for _, ox, oz, _, _ in out):
                continue
            out.append((kind, round(x, 2), round(z, 2), round(rng.uniform(*scale), 2), round(rng.uniform(0.0, 360.0), 1)))
            placed += 1

    scatter("bones", 14, -52.0, 40.0, 8.0, (0.8, 1.4))
    scatter("tuft", 900, -36.0, 128.0, 1.6, (0.7, 1.4))
    for _ in range(2600):  # the tall meadow: thick, with no spacing rule and nothing cleared for what hides in it
        x = rng.uniform(CENTER_X - TALL_GRASS_HALF_X, CENTER_X + TALL_GRASS_HALF_X)
        z = rng.uniform(*TALL_GRASS_Z)
        ellipse = ((x - CENTER_X) / TALL_GRASS_HALF_X) ** 2 + ((z - sum(TALL_GRASS_Z) / 2) / (TALL_GRASS_Z[1] - TALL_GRASS_Z[0]) * 2) ** 2
        if ellipse <= 1.0:
            out.append(("tallgrass", round(x, 2), round(z, 2), round(rng.uniform(0.8, 1.25), 2), round(rng.uniform(0.0, 360.0), 1)))
    return tuple(out)


SCENERY = _layout()
