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

from world import flats_data as flats

CENTER_X = 2000.0
CENTER_Z = 75.0
HALF = 225.0
SPLIT_X = 1000.0  # anything east of this is the Far Shore
WEST_EXTRA = 150.0  # the Drowning Flats lie beyond the western ridge, so the region reaches further that way
X_MIN, X_MAX = CENTER_X - HALF - WEST_EXTRA, CENTER_X + HALF
Z_MIN, Z_MAX = CENTER_Z - HALF, CENTER_Z + HALF
MAP_X, MAP_HALF_X = 0.5 * (X_MIN + X_MAX), 0.5 * (X_MAX - X_MIN)
EDGE_MARGIN = 6.0

SEA_LEVEL = 0.0
SHORE_Z = -56.0
BIOME_IDS: tuple[str, ...] = ("farshore", "savannah", "jungle", "flats")
BIOME_DISPLAY_NAMES: dict[str, str] = {
    "farshore": "WYRMFALL STRAND",
    "savannah": "EMBER SAVANNAH",
    "jungle": "PRIMEVAL JUNGLE",
    "flats": "DROWNING FLATS",
}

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
# Lush mist-shrouded lagoons in the Primeval Jungle.
JUNGLE_PONDS: tuple[tuple[float, float, float], ...] = (
    (CENTER_X - 78.0, 186.0, 7.5),   # Western Fern Lagoon
    (CENTER_X + 18.0, 214.0, 8.5),   # Central Mist Lagoon
    (CENTER_X + 104.0, 192.0, 7.0),  # Eastern Amber Pool
)
ALL_PONDS: tuple[tuple[float, float, float], ...] = PONDS + JUNGLE_PONDS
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

# Level ground for the Host's strongholds (`core/host_strongholds.py`): (x, z, height, rotation of the fort).
STRONGHOLD_PADS: dict[str, tuple[float, float, float, float]] = {
    "hs_harbour": (CENTER_X - 212.0, -2.0, 0.95, 270.0),   # an islet of its own at the south end of the Drowning Flats
    "hs_foundry": (CENTER_X + 108.0, 4.0, 1.75, 0.0),
    "hs_pens": (CENTER_X - 16.0, 142.0, 1.50, 0.0),
    "hs_seat": (CENTER_X - 72.0, 234.0, 1.60, 0.0),
}
STRONGHOLD_PAD_RADIUS, STRONGHOLD_PAD_FALL = 14.5, 6.0
# The Crown's beachhead (`core/crown_invasion.py`), just west of the landing. Its gate looks out to sea.
BEACHHEAD_PAD: tuple[float, float, float, float] = (CENTER_X - 46.0, -32.0, 1.25, 0.0)
CAIRN_POS: tuple[float, float] = (CENTER_X - 9.0, -42.0)     # captured warlords' banners (`core/war_tide.py`), by the landing

# Ore and herbs of the Far Shore (savannah + Primeval Jungle): (node id, mineral deposit or herb id, x, z, scale, yaw).
ORE_NODES: tuple[tuple[str, str, float, float, float, float], ...] = (
    ("savannah_copper_1", "copper", CENTER_X - 92.0, 36.0, 1.14, 20.0),
    ("savannah_silver_1", "silver", CENTER_X + 98.0, 30.0, 1.12, -35.0),
    ("savannah_gold_1", "gold", CENTER_X - 100.0, 108.0, 1.16, 55.0),
    ("savannah_sunstone_1", "sunstone", CENTER_X + 16.0, 126.0, 1.20, -10.0),
    ("jungle_sunstone_1", "sunstone", CENTER_X - 122.0, 224.0, 1.22, 35.0),
    ("jungle_gold_1", "gold", CENTER_X + 128.0, 232.0, 1.18, -45.0),
    *((node_id, kind, CENTER_X + lx, z, k, yaw) for node_id, kind, lx, z, k, yaw in flats.ORE_NODES),
)
HERB_NODES: tuple[tuple[str, str, float, float, float, float], ...] = (
    ("savannah_herb_1", "deadly_nightshade", CENTER_X - 76.0, 18.0, 1.10, 15.0),
    ("savannah_herb_2", "canyon_poppy", CENTER_X + 27.0, 46.0, 1.08, -40.0),
    ("savannah_herb_3", "fern_leaf_corydalis", CENTER_X - 50.0, 66.0, 1.10, 70.0),
    ("savannah_herb_4", "extinguisher_moss", CENTER_X - 96.0, 90.0, 1.06, -5.0),
    ("savannah_herb_5", "woodland_feverfew", CENTER_X + 70.0, 62.0, 1.08, 30.0),
    # Primeval Jungle botanicals: dense, lush prehistoric flora across the canopy and lagoon banks.
    ("jungle_herb_1", "giant_silver_fern", CENTER_X - 88.0, 156.0, 1.18, 25.0),
    ("jungle_herb_2", "giant_silver_fern", CENTER_X - 18.0, 162.0, 1.15, -35.0),
    ("jungle_herb_3", "giant_silver_fern", CENTER_X + 54.0, 158.0, 1.20, 80.0),
    ("jungle_herb_4", "giant_silver_fern", CENTER_X + 114.0, 168.0, 1.16, 145.0),
    ("jungle_herb_5", "bloodleaf_ginger", CENTER_X - 112.0, 178.0, 1.12, 10.0),
    ("jungle_herb_6", "bloodleaf_ginger", CENTER_X - 38.0, 184.0, 1.14, -60.0),
    ("jungle_herb_7", "bloodleaf_ginger", CENTER_X + 38.0, 176.0, 1.10, 45.0),
    ("jungle_herb_8", "bloodleaf_ginger", CENTER_X + 124.0, 206.0, 1.15, 110.0),
    ("jungle_herb_9", "amber_orchid", CENTER_X - 64.0, 206.0, 1.16, 20.0),
    ("jungle_herb_10", "amber_orchid", CENTER_X + 4.0, 188.0, 1.14, -25.0),
    ("jungle_herb_11", "amber_orchid", CENTER_X + 86.0, 198.0, 1.18, 95.0),
    ("jungle_herb_12", "amber_orchid", CENTER_X - 128.0, 212.0, 1.15, 170.0),
    ("jungle_herb_13", "crimson_pitcher", CENTER_X - 68.0, 184.0, 1.18, 30.0),
    ("jungle_herb_14", "crimson_pitcher", CENTER_X + 8.0, 222.0, 1.20, -50.0),
    ("jungle_herb_15", "crimson_pitcher", CENTER_X + 94.0, 190.0, 1.16, 65.0),
    ("jungle_herb_16", "moonvine_blossom", CENTER_X - 48.0, 242.0, 1.20, 15.0),
    ("jungle_herb_17", "moonvine_blossom", CENTER_X + 32.0, 246.0, 1.22, -70.0),
    ("jungle_herb_18", "moonvine_blossom", CENTER_X + 110.0, 240.0, 1.18, 125.0),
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

# Dinosaurs of the Primeval Jungle, north of the savannah: (species, x, z, facing_deg).
JUNGLE_SPAWNS: tuple[tuple[str, float, float, float], ...] = (
    # Western raptor pack near the jungle edge
    ("raptor", CENTER_X - 58.0, 166.0, 170.0),
    ("raptor", CENTER_X - 54.0, 170.0, 185.0),
    ("raptor", CENTER_X - 62.0, 172.0, 155.0),
    ("raptor", CENTER_X - 55.0, 163.0, 140.0),
    # Eastern raptor pack
    ("raptor", CENTER_X + 68.0, 176.0, 210.0),
    ("raptor", CENTER_X + 73.0, 180.0, 225.0),
    ("raptor", CENTER_X + 65.0, 182.0, 195.0),
    # Frilled Spitters lurking near the lagoons and shaded hollows
    ("spitter", CENTER_X - 96.0, 196.0, 130.0),
    ("spitter", CENTER_X - 12.0, 198.0, 175.0),
    ("spitter", CENTER_X + 42.0, 204.0, 205.0),
    ("spitter", CENTER_X + 90.0, 216.0, 240.0),
    # Thornback stegosaurs grazing in fern clearings (passive until provoked)
    ("thornback", CENTER_X - 36.0, 212.0, 95.0),
    ("thornback", CENTER_X + 54.0, 234.0, 260.0),
    ("thornback", CENTER_X - 102.0, 236.0, 60.0),
    # Apex Tyrant Rexes patrolling the deep northern basin
    ("tyrant_rex", CENTER_X - 18.0, 244.0, 180.0),
    ("tyrant_rex", CENTER_X + 82.0, 248.0, 210.0),
)

# The Drowning Flats: (species, x, z, facing_deg), the wrecks as (x, z, yaw), and the pit the zone is named by.
FLATS_SPAWNS: tuple[tuple[str, float, float, float], ...] = tuple(
    (species, CENTER_X + lx, z, facing) for species, lx, z, facing in flats.SPAWNS
)
WRECKS: tuple[tuple[float, float, float], ...] = tuple((CENTER_X + lx, z, yaw) for lx, z, yaw in flats.WRECKS)
FLATS_LANDMARK_POS = (CENTER_X + flats.PIT[0], flats.PIT[1])

JUNGLE_LANDMARK_POS = (CENTER_X + 18.0, 214.0)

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


def _jungle_z(x):
    """Curving northern border where the Ember Savannah gives way to the Primeval Jungle."""
    lx = x - CENTER_X
    return 136.0 + 9.0 * np.sin(lx * 0.031 + 0.5) + 4.5 * np.sin(lx * 0.077 - 0.7)


def jungle_weight(x, z):
    """Smooth 0..1 transition weight from Ember Savannah (0) across a 36u ecotone into Primeval Jungle (1)."""
    return _smooth((z - (_jungle_z(x) - 18.0)) / 36.0)[()]


def _x_rim(x, z):
    """How far from the centre line the rim bluffs begin: 118 beside the savannah, 180 in the jungle basin."""
    return 118.0 + 62.0 * jungle_weight(x, z)


def in_flats(x, z):
    """True where the water is the Drowning Flats' tide rather than the sea or a waterhole."""
    if isinstance(x, (int, float)) and not X_MIN <= x <= CENTER_X - 118.0 - flats.BASIN_FROM:
        return False  # the realm across the sea, or this region's own green land: the usual case, and cheap
    return (x >= X_MIN) & flats.in_basin(x - CENTER_X, z, _x_rim(x, z), z - _shore_z(x))


def flats_weight(x, z):
    """Smooth 0..1 transition weight into the Drowning Flats, over the ridge."""
    lx = x - CENTER_X
    return (_smooth((-lx - _x_rim(x, z) - 24.0) / 26.0) * _smooth((z - _shore_z(x) - 12.0) / 10.0))[()]


def flats_depth(x: float, z: float) -> float:
    """How much tide stands over a point of the Drowning Flats; 0 when it is dry or outside them."""
    if not in_flats(x, z):
        return 0.0
    return max(0.0, flats.TIDE.level - ground_fast(x, z)[0])


def biome_at(x: float, z: float) -> str:
    if in_flats(x, z):
        return "flats"
    if z < float(_shore_z(x)) + 17.0:
        return "farshore"
    if z >= float(_jungle_z(x)):
        return "jungle"
    return "savannah"


def terrain_height(x, z):
    """Sea floor, beach, dune crest, rolling savannah, lush Primeval Jungle basin, and rim bluffs."""
    d = z - _shore_z(x)  # distance inland of the waterline
    lx = x - CENTER_X
    jw = jungle_weight(x, z)
    beach = np.clip(d * 0.055, -1.8, 0.75)
    dune = 0.85 * np.exp(-(((d - 18.0) / 5.0) ** 2))
    inland = np.clip((d - 12.0) / 22.0, 0.0, 1.0)
    swell = 0.55 + 0.42 * np.sin(lx * 0.061 + 0.8) * np.cos(z * 0.053) + 0.26 * np.sin(lx * 0.023 - z * 0.037)
    jungle_hills = 0.65 + 0.68 * np.sin(lx * 0.041 + 0.3) * np.cos(z * 0.039 - 0.4) + 0.34 * np.sin(lx * 0.083 + z * 0.067)
    h = beach + dune + inland * (swell * (1.0 - jw) + jungle_hills * jw)
    # Rim bluffs hug the savannah at |lx| > 118 and widen smoothly to 180 in the jungle basin. The eastern one is
    # the edge of the region; the western one is a ridge, with the Drowning Flats and an outer cliff beyond it.
    x_rim = _x_rim(x, z)
    basin = flats.basin_weight(lx, z, x_rim, d)
    h = h * (1.0 - basin) + flats.floor_height(lx, z, x_rim) * basin
    edge = np.maximum(np.clip((lx - x_rim) / 24.0, 0.0, 1.0), np.clip((z - 262.0) / 26.0, 0.0, 1.0))
    rim = np.maximum(np.maximum(_smooth(edge), flats.ridge(lx, z, x_rim)), 1.2 * flats.cliff(lx))
    h = h + 7.5 * rim * _smooth(np.clip(d / 20.0, 0.0, 1.0))  # no bluffs out at sea
    return _carve(x, z, h)[()]


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _carve(x, z, h):
    """Level the camp and stronghold grounds and sink each waterhole and jungle lagoon into the terrain."""
    camp = _smooth((CAMP_RADIUS + 8.0 - np.hypot(x - CAMP_CENTER[0], z - CAMP_CENTER[1])) / 8.0)
    h = h * (1.0 - camp) + CAMP_GROUND_Y * camp
    for px, pz, r in ALL_PONDS:
        d = np.hypot(x - px, z - pz)
        bowl = -POND_DEPTH * np.clip(1.0 - (d / r) ** 2, 0.0, 1.0)
        h = np.where(d < r, bowl, h * _smooth((d - r) / POND_BANK))
    for px, pz, top, _rot in (*STRONGHOLD_PADS.values(), BEACHHEAD_PAD):
        pad = _smooth((STRONGHOLD_PAD_RADIUS + STRONGHOLD_PAD_FALL - np.hypot(x - px, z - pz)) / STRONGHOLD_PAD_FALL)
        h = h * (1.0 - pad) + top * pad
    return np.asarray(h)


def stronghold_distance(x, z):
    """Distance from `(x, z)` to the middle of the nearest of the Host's strongholds."""
    return np.minimum.reduce([np.hypot(x - px, z - pz) for px, pz, _y, _r in STRONGHOLD_PADS.values()])[()]


def _off_forts(x: float, z: float, gap: float) -> bool:
    """True where scenery may stand: `gap` outside the level ground of every stronghold and of the beachhead."""
    return min(float(stronghold_distance(x, z)), math.hypot(x - BEACHHEAD_PAD[0], z - BEACHHEAD_PAD[1])) > STRONGHOLD_PAD_RADIUS + gap


def pond_distance(x, z):
    """Distance from `(x, z)` to the nearest waterhole or jungle lagoon's edge (negative over the water)."""
    return np.minimum.reduce([np.hypot(x - px, z - pz) - r for px, pz, r in ALL_PONDS])[()]


def drink_spot(x: float, z: float, reach: float = 34.0) -> tuple[float, float, float, float] | None:
    """Where an animal living at `(x, z)` drinks: `(edge_x, edge_z, pond_x, pond_z)`, or None if too far."""
    px, pz, r = min(ALL_PONDS, key=lambda p: math.hypot(x - p[0], z - p[1]) - p[2])
    d = math.hypot(x - px, z - pz)
    if d - r > reach or d < 1e-3:
        return None
    k = (r + 0.4) / d
    return px + (x - px) * k, pz + (z - pz) * k, px, pz


def water_level(x, z):
    return np.where(in_flats(x, z), flats.TIDE.level, SEA_LEVEL)[()]


def _water_at(x: float, z: float) -> float:
    """`water_level` for one point."""
    return flats.TIDE.level if in_flats(x, z) else SEA_LEVEL


_GRID_NZ = 512
_GRID_NX = 683
_GRID_STEP_X = (X_MAX - X_MIN) / (_GRID_NX - 1)
_GRID_STEP_Z = (Z_MAX - Z_MIN) / (_GRID_NZ - 1)
_grid: np.ndarray | None = None


def ground_fast(x: float, z: float) -> tuple[float, float]:
    """Bilinear (terrain_y, water_y) lookup from a lazily built grid covering only this region."""
    global _grid
    if not (X_MIN < x < X_MAX and Z_MIN < z < Z_MAX):
        return float(terrain_height(x, z)), _water_at(x, z)
    if _grid is None:
        xs, zs = np.meshgrid(np.linspace(X_MIN, X_MAX, _GRID_NX), np.linspace(Z_MIN, Z_MAX, _GRID_NZ))
        _grid = np.asarray(terrain_height(xs, zs), dtype=np.float32)
    fx, fz = (x - X_MIN) / _GRID_STEP_X, (z - Z_MIN) / _GRID_STEP_Z
    ix, iz = min(int(fx), _GRID_NX - 2), min(int(fz), _GRID_NZ - 2)
    tx, tz = fx - ix, fz - iz
    g = _grid
    near = float(g[iz, ix]) * (1.0 - tx) + float(g[iz, ix + 1]) * tx
    far = float(g[iz + 1, ix]) * (1.0 - tx) + float(g[iz + 1, ix + 1]) * tx
    return near * (1.0 - tz) + far * tz, _water_at(x, z)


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
    jw = np.asarray(jungle_weight(x, z))[..., None]
    sand = shade((232.0, 214.0, 168.0), (216.0, 196.0, 150.0))
    grass = shade((208.0, 170.0, 78.0), (188.0, 148.0, 64.0))
    patch = (0.5 + 0.5 * np.sin(x * 0.093) * np.sin(z * 0.117 + 1.9))[..., None]
    grass = blend(grass, shade((178.0, 112.0, 62.0), (160.0, 98.0, 54.0)), np.clip((patch - 0.62) / 0.2, 0.0, 1.0))
    # Gradual ecotone: dry gold savannah -> warm olive scrub -> deep mossy emerald jungle floor
    olive = shade((126.0, 148.0, 64.0), (104.0, 126.0, 52.0))
    jungle_moss = shade((52.0, 112.0, 48.0), (38.0, 86.0, 38.0))
    loam_patch = (0.5 + 0.5 * np.sin(x * 0.071 - 0.6) * np.cos(z * 0.089 + 1.1))[..., None]
    jungle_floor = blend(
        jungle_moss,
        shade((72.0, 66.0, 44.0), (54.0, 48.0, 34.0)),
        np.clip((loam_patch - 0.58) / 0.24, 0.0, 1.0),
    )
    ecotone = np.clip(jw * 2.0, 0.0, 1.0)
    deep_j = np.clip((jw - 0.35) / 0.65, 0.0, 1.0)
    land = blend(blend(grass, olive, ecotone), jungle_floor, deep_j)
    rgb = blend(sand, land, np.clip((d - 17.0) / 7.0, 0.0, 1.0))
    edge_d = np.asarray(pond_distance(x, z))[..., None]
    bank_green = blend(shade((112.0, 138.0, 66.0), (94.0, 120.0, 56.0)), shade((44.0, 124.0, 58.0), (34.0, 96.0, 46.0)), jw)
    rgb = blend(rgb, bank_green, np.clip((4.0 - edge_d) / 2.0, 0.0, 1.0))
    rgb = blend(rgb, shade((128.0, 96.0, 68.0), (110.0, 82.0, 58.0)), np.clip((1.4 - edge_d) / 0.8, 0.0, 1.0))
    trodden = np.clip((CAMP_RADIUS - 3.0 - np.hypot(x - CAMP_CENTER[0], z - CAMP_CENTER[1])) / 4.0, 0.0, 1.0)
    rgb = blend(rgb, shade((182.0, 146.0, 100.0), (166.0, 130.0, 88.0)), trodden[..., None])
    sav_rock = shade((168.0, 90.0, 62.0), (138.0, 72.0, 52.0))
    jng_rock = shade((76.0, 86.0, 70.0), (56.0, 66.0, 54.0))
    rock = blend(sav_rock, jng_rock, jw)
    rgb = blend(rgb, rock, np.maximum(steep, np.clip((y[..., None] - 2.6) / 1.4, 0.0, 1.0)))
    lx, x_rim = x - CENTER_X, _x_rim(x, z)
    basin = flats.basin_weight(lx, z, x_rim, z - _shore_z(x)) * (1.0 - _smooth((y - 2.0) / 1.5))
    rgb = flats.ground_rgb(rgb, lx, z, y, par, basin, x_rim)
    # Bare, scorched earth under the Host's strongholds
    scorched = np.clip((STRONGHOLD_PAD_RADIUS + 1.5 - np.asarray(stronghold_distance(x, z))) / 4.0, 0.0, 0.85)
    return blend(rgb, shade((104.0, 84.0, 72.0), (84.0, 66.0, 58.0)), scorched[..., None])


def _layout() -> tuple[tuple[tuple[str, float, float, float, float], ...], tuple[tuple[float, float, float, float], ...]]:
    """Deterministic scenery as `(SCENERY, JUNGLE_TREES)`. Only `JUNGLE_TREES` trunks get solid colliders."""
    from core.frontier_outposts_site import in_outpost_clearing

    rng = random.Random(20261224)
    out: list[tuple[str, float, float, float, float]] = []
    trees: list[tuple[float, float, float, float]] = []

    def scatter(kind: str, count: int, z_lo: float, z_hi: float, gap: float, scale: tuple[float, float]) -> None:
        placed = 0
        for _ in range(count * 12):
            if placed >= count:
                return
            x = rng.uniform(CENTER_X - 136.0, CENTER_X + 136.0)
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
    for px, pz, r in ALL_PONDS:  # reed beds round each waterhole/lagoon, left open on the south side for anglers
        for _ in range(int(r * 6)):
            a = rng.uniform(math.radians(-30.0), math.radians(210.0))
            d = r + rng.uniform(-0.3, 1.1)
            out.append(("reeds", round(px + math.cos(a) * d, 2), round(pz + math.sin(a) * d, 2),
                        round(rng.uniform(0.7, 1.2), 2), round(rng.uniform(0.0, 360.0), 1)))

    # --- Primeval Jungle flora (seeded separately so existing savannah placements never shift) ---
    jrng = random.Random(20261230)
    keep_clear = (
        [(x, z, 4.5) for _, x, z, _ in JUNGLE_SPAWNS]
        + [(x, z, 3.0) for _, _, x, z, _, _ in HERB_NODES if z > 120.0]
        + [(x, z, 3.5) for _, _, x, z, _, _ in ORE_NODES if z > 120.0]
    )

    def _clear_for_tree(x: float, z: float) -> bool:
        if pond_distance(x, z) < 3.6 or math.hypot(x - CAMP_CENTER[0], z - CAMP_CENTER[1]) < CAMP_RADIUS + 6.0:
            return False
        if any(math.hypot(x - cx, z - cz) < rad for cx, cz, rad in keep_clear):
            return False
        if any(math.hypot(x - tx, z - tz) < 11.5 for tx, tz, _, _ in trees):
            return False
        return True

    # Towering emergent jungle canopy trees (solid trunks) in the deep jungle
    for _ in range(1800):
        if len(trees) >= 74:
            break
        x = jrng.uniform(CENTER_X - 168.0, CENTER_X + 168.0)
        z = jrng.uniform(140.0, 260.0)
        jw = float(jungle_weight(x, z))
        if jw < 0.55 or not _clear_for_tree(x, z):
            continue
        trees.append((round(x, 2), round(z, 2), round(jrng.uniform(0.95, 1.45), 2), round(jrng.uniform(0.0, 360.0), 1)))

    # Transition-belt palms, cycads, tree ferns, mossy logs, and dense ground ferns
    def jscatter(
        kind: str, count: int, z_lo: float, z_hi: float, min_jw: float, gap: float, scale: tuple[float, float],
        *, solid: bool = False,
    ) -> None:
        placed = 0
        local_pts: list[tuple[float, float]] = []
        for _ in range(count * 10):
            if placed >= count:
                return
            x = jrng.uniform(CENTER_X - 168.0, CENTER_X + 168.0)
            z = jrng.uniform(z_lo, z_hi)
            jw = float(jungle_weight(x, z))
            if jw < min_jw or pond_distance(x, z) < (2.4 if solid else 1.6):
                continue
            if math.hypot(x - CAMP_CENTER[0], z - CAMP_CENTER[1]) < CAMP_RADIUS + 2.0:
                continue
            if solid and any(math.hypot(x - cx, z - cz) < rad for cx, cz, rad in keep_clear):
                continue
            if any(math.hypot(x - tx, z - tz) < 2.2 for tx, tz, _, _ in trees):
                continue
            if gap > 0.0 and any(math.hypot(x - ox, z - oz) < gap for ox, oz in local_pts):
                continue
            k = round(jrng.uniform(*scale), 2)
            yaw = round(jrng.uniform(0.0, 360.0), 1)
            out.append((kind, round(x, 2), round(z, 2), k, yaw))
            if gap > 0.0:
                local_pts.append((x, z))
            placed += 1

    jscatter("jungle_palm", 68, 120.0, 256.0, 0.16, 7.0, (0.85, 1.35), solid=True)
    jscatter("tree_fern", 150, 124.0, 260.0, 0.24, 4.5, (0.80, 1.35), solid=True)
    jscatter("cycad", 180, 118.0, 258.0, 0.14, 3.6, (0.75, 1.30))
    jscatter("mossy_log", 26, 146.0, 256.0, 0.60, 14.0, (0.90, 1.35), solid=True)
    jscatter("jungle_bones", 10, 154.0, 254.0, 0.65, 20.0, (1.0, 1.5))
    jscatter("jungle_fern", 1100, 122.0, 262.0, 0.18, 0.0, (0.75, 1.35))
    return tuple(out), tuple(trees)


SCENERY, JUNGLE_TREES = _layout()
# Cleared after the scatter, so that nothing outside the strongholds moves when one is added
SCENERY = tuple(s for s in SCENERY if _off_forts(s[1], s[2], 1.0))
JUNGLE_TREES = tuple(t for t in JUNGLE_TREES if stronghold_distance(t[0], t[1]) > STRONGHOLD_PAD_RADIUS + 2.5)
FLATS_SCENERY: tuple[tuple[str, float, float, float, float], ...] = tuple(
    (kind, CENTER_X + lx, z, k, yaw)
    for kind, lx, z, k, yaw in flats.layout(
        lambda lx, z: float(flats.basin_weight(lx, z, _x_rim(CENTER_X + lx, z), z - _shore_z(CENTER_X + lx))),
    )
    if stronghold_distance(CENTER_X + lx, z) > STRONGHOLD_PAD_RADIUS + STRONGHOLD_PAD_FALL
)
