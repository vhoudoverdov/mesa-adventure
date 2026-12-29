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
# Waterholes: (x, z, radius of open water). Each is a sunken bowl whose surface sits at sea level.
PONDS: tuple[tuple[float, float, float], ...] = (
    (CENTER_X - 72.0, 10.0, 5.0),
    (CENTER_X - 44.0, 58.0, 4.5),
    (CENTER_X + 20.0, 42.0, 5.0),
    (CENTER_X + 62.0, 4.0, 4.5),
    (CENTER_X - 88.0, 84.0, 5.5),
    (CENTER_X + 62.0, 66.0, 4.5),  # the camp's own water
)
POND_BANK = 6.0  # width of the slope from the plain down to the water's edge
POND_DEPTH = 0.75
FAR_SHORE_TOOL_TIER = 4  # everything gathered over here takes masterwork tools

# The Hearthwind Camp, on the north-east edge of the savannah.
CAMP_CENTER = (CENTER_X + 88.0, 92.0)
CAMP_RADIUS = 20.0
CAMP_GROUND_Y = 1.25
CAMP_FIRE = (CAMP_CENTER[0], CAMP_CENTER[1])
# (x, z, radius, yaw of the door) - round felt yurts, doors turned to the fire.
YURTS: tuple[tuple[float, float, float, float], ...] = tuple(
    (CAMP_CENTER[0] + dx, CAMP_CENTER[1] + dz, r, round(math.degrees(math.atan2(-dx, -dz)), 1))
    for dx, dz, r in ((0.0, 12.5, 3.0), (11.5, 5.0, 2.4), (-11.0, 6.5, 2.2), (11.0, -8.0, 2.1), (-3.5, -13.0, 1.9))
)
# The tusk gate looks down the way in from the landing.
CAMP_GATE_TOWARD = (CENTER_X + 69.0, 76.0)

# Ore and herbs of the savannah: (node id, mineral deposit or herb id, x, z, scale, yaw).
ORE_NODES: tuple[tuple[str, str, float, float, float, float], ...] = (
    ("savannah_copper_1", "copper", CENTER_X - 92.0, 36.0, 1.14, 20.0),
    ("savannah_silver_1", "silver", CENTER_X + 98.0, 30.0, 1.12, -35.0),
    ("savannah_gold_1", "gold", CENTER_X - 100.0, 108.0, 1.16, 55.0),
    ("savannah_sunstone_1", "sunstone", CENTER_X + 16.0, 126.0, 1.20, -10.0),
)
HERB_NODES: tuple[tuple[str, str, float, float, float, float], ...] = (
    ("savannah_herb_1", "deadly_nightshade", CENTER_X - 76.0, 18.0, 1.10, 15.0),
    ("savannah_herb_2", "canyon_poppy", CENTER_X + 27.0, 46.0, 1.08, -40.0),
    ("savannah_herb_3", "fern_leaf_corydalis", CENTER_X - 50.0, 66.0, 1.10, 70.0),
    ("savannah_herb_4", "extinguisher_moss", CENTER_X - 96.0, 90.0, 1.06, -5.0),
    ("savannah_herb_5", "woodland_feverfew", CENTER_X + 70.0, 62.0, 1.08, 30.0),
)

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

# Where the three Ironhorns graze for each `core.far_shore_sim` herd sector (checked dry, level and clear of props).
HERD_HOMES: dict[str, tuple[tuple[float, float], ...]] = {
    "waterholes": tuple((x, z) for species, x, z, _yaw in WILDLIFE_SPAWNS if species == "ironhorn"),
    "north_bluffs": ((CENTER_X - 36.0, 114.0), (CENTER_X - 12.0, 112.0), (CENTER_X + 12.0, 114.0)),
    "east_grass": ((CENTER_X + 86.0, 42.0), (CENTER_X + 98.0, 54.0), (CENTER_X + 110.0, 38.0)),
    "hearthwind": ((CENTER_X + 52.0, 92.0), (CENTER_X + 58.0, 104.0), (CENTER_X + 66.0, 86.0)),
}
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
    h = h + 7.5 * edge * edge * (3.0 - 2.0 * edge)
    return _carve(x, z, h)[()]


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _carve(x, z, h):
    """Level the camp ground and sink each waterhole into the plain."""
    camp = _smooth((CAMP_RADIUS + 8.0 - np.hypot(x - CAMP_CENTER[0], z - CAMP_CENTER[1])) / 8.0)
    h = h * (1.0 - camp) + CAMP_GROUND_Y * camp
    for px, pz, r in PONDS:
        d = np.hypot(x - px, z - pz)
        bowl = -POND_DEPTH * np.clip(1.0 - (d / r) ** 2, 0.0, 1.0)
        h = np.where(d < r, bowl, h * _smooth((d - r) / POND_BANK))
    return np.asarray(h)


def pond_distance(x, z):
    """Distance from `(x, z)` to the nearest waterhole's edge (negative over the water)."""
    return np.minimum.reduce([np.hypot(x - px, z - pz) - r for px, pz, r in PONDS])[()]


def drink_spot(x: float, z: float, reach: float = 34.0) -> tuple[float, float, float, float] | None:
    """Where an animal living at `(x, z)` drinks: `(edge_x, edge_z, pond_x, pond_z)`, or None if too far."""
    px, pz, r = min(PONDS, key=lambda p: math.hypot(x - p[0], z - p[1]) - p[2])
    d = math.hypot(x - px, z - pz)
    if d - r > reach or d < 1e-3:
        return None
    k = (r + 0.4) / d
    return px + (x - px) * k, pz + (z - pz) * k, px, pz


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
    edge_d = np.asarray(pond_distance(x, z))[..., None]
    rgb = blend(rgb, shade((112.0, 138.0, 66.0), (94.0, 120.0, 56.0)), np.clip((4.0 - edge_d) / 2.0, 0.0, 1.0))
    rgb = blend(rgb, shade((128.0, 96.0, 68.0), (110.0, 82.0, 58.0)), np.clip((1.4 - edge_d) / 0.8, 0.0, 1.0))
    trodden = np.clip((CAMP_RADIUS - 3.0 - np.hypot(x - CAMP_CENTER[0], z - CAMP_CENTER[1])) / 4.0, 0.0, 1.0)
    rgb = blend(rgb, shade((182.0, 146.0, 100.0), (166.0, 130.0, 88.0)), trodden[..., None])
    rock = shade((168.0, 90.0, 62.0), (138.0, 72.0, 52.0))
    return blend(rgb, rock, np.maximum(steep, np.clip((y[..., None] - 2.6) / 1.4, 0.0, 1.0)))


def _layout() -> tuple[tuple[str, float, float, float, float], ...]:
    """Deterministic scenery as (kind, x, z, scale, yaw), for the scene builder. None of it is solid."""
    from core.frontier_outposts_site import in_outpost_clearing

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
            if d < 3.0 or math.hypot(x - LANDING[0], z - LANDING[1]) < 9.0 or in_outpost_clearing(x, z):
                continue
            if any(math.hypot(x - dx, z - dz) < 9.0 for dx, dz, _ in DRAGON_SPAWNS):
                continue
            if pond_distance(x, z) < 1.5 or math.hypot(x - CAMP_CENTER[0], z - CAMP_CENTER[1]) < CAMP_RADIUS:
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
    for px, pz, r in PONDS:  # reed beds round each waterhole, left open on the south side for anglers
        for _ in range(int(r * 6)):
            a = rng.uniform(math.radians(-30.0), math.radians(210.0))
            d = r + rng.uniform(-0.3, 1.1)
            out.append(("reeds", round(px + math.cos(a) * d, 2), round(pz + math.sin(a) * d, 2),
                        round(rng.uniform(0.7, 1.2), 2), round(rng.uniform(0.0, 360.0), 1)))
    return tuple(out)


SCENERY = _layout()
