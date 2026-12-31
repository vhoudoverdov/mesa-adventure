"""The Drowning Flats: the Far Shore's tidal basin, west of both the savannah and the jungle (engine-independent).

A long north-south strip of mud, coral and wrecks behind the western ridge. The tide keeps to the clock: the flats lie
dry from `LOW_FROM` to `LOW_TO` and are under water most of the rest of the day. High tide stands level with the open
sea and low tide falls below it, so nothing outside the basin ever floods.

`world.farshore_data` owns the region; it hands this module local coordinates, `lx` (west is negative) and `z`.
"""
from __future__ import annotations

import math
import random
from typing import Callable

import numpy as np

HIGH_TIDE = 0.0
LOW_TIDE = -1.15
LOW_FROM, LOW_TO = 10.0, 14.0      # the flats are bare
HIGH_FROM, HIGH_TO = 17.0, 7.0     # the flats are drowned (over midnight)
DEEP = 0.45                        # water this deep hides the things that live here
WARN_TOAST_HOURS = 1.0             # how long before the turn the player is warned

RIDGE_CREST = 34.0                 # the ridge starts to fall this far past the savannah's western rim
RIDGE_FALL = 22.0
BASIN_FROM = 40.0                  # ground further west than this belongs to the flats
OUTER_CLIFF = 338.0
NORTH_END = 262.0
SOUTH_DUNES = 17.0                 # the strand's dunes hold the sea out of the basin

# Low ways through the ridge, as z: two from the savannah, two from the jungle.
PASSES: tuple[float, ...] = (22.0, 104.0, 178.0, 234.0)
PASS_HALF_WIDTH = 8.0
# Rock islands that stay dry at high tide: (lx, z, radius, height).
ISLANDS: tuple[tuple[float, float, float, float], ...] = (
    (-226.0, 18.0, 6.0, 1.05),
    (-300.0, 52.0, 7.0, 1.25),
    (-232.0, 92.0, 5.5, 1.00),
    (-306.0, 128.0, 6.5, 1.20),
    (-262.0, 168.0, 6.0, 1.10),
    (-318.0, 196.0, 6.0, 1.15),
    (-266.0, 240.0, 6.5, 1.20),
)
# Pools that hold water even at low tide: (lx, z, radius).
POOLS: tuple[tuple[float, float, float], ...] = (
    (-252.0, 44.0, 9.0),
    (-318.0, 88.0, 10.0),
    (-256.0, 124.0, 8.5),
    (-326.0, 158.0, 9.0),
)
PIT = (-296.0, 222.0, 15.0)        # the Old Tidemother's
ALL_POOLS = (*POOLS, PIT)
# Wrecks: (lx, z, yaw). Their decks ride just above high water, out of reach of anyone standing in the mud.
WRECKS: tuple[tuple[float, float, float], ...] = (
    (-280.0, 12.0, 0.0),
    (-222.0, 62.0, 90.0),
    (-290.0, 184.0, 0.0),
)
DECK_Y = 0.62
DECK_HALF = (1.9, 5.0)             # half-width, half-length before yaw

SPAWNS: tuple[tuple[str, float, float, float], ...] = (
    ("reef_lobster", -246.0, 2.0, 90.0),
    ("reef_lobster", -268.0, 70.0, 60.0),
    ("reef_lobster", -278.0, 74.0, 100.0),
    ("reef_lobster", -300.0, 110.0, 40.0),
    ("reef_lobster", -282.0, 146.0, 120.0),
    ("reef_lobster", -304.0, 176.0, 80.0),
    ("reef_lobster", -268.0, 202.0, 200.0),
    ("mud_crayfish", -212.0, 30.0, 90.0),
    ("mud_crayfish", -236.0, 32.0, 90.0),
    ("mud_crayfish", -264.0, 26.0, 90.0),
    ("mud_crayfish", -240.0, 74.0, 90.0),
    ("mud_crayfish", -214.0, 104.0, 90.0),
    ("mud_crayfish", -286.0, 92.0, 90.0),
    ("mud_crayfish", -274.0, 186.0, 90.0),
    ("mud_crayfish", -256.0, 222.0, 90.0),
    ("sea_scorpion", POOLS[0][0], POOLS[0][1], 90.0),
    ("sea_scorpion", POOLS[1][0], POOLS[1][1], 60.0),
    ("sea_scorpion", POOLS[2][0], POOLS[2][1], 140.0),
    ("sea_scorpion", POOLS[3][0], POOLS[3][1], 100.0),
    ("trapjaw_worm", -224.0, 42.0, 90.0),
    ("trapjaw_worm", -292.0, 28.0, 90.0),
    ("trapjaw_worm", -248.0, 100.0, 90.0),
    ("trapjaw_worm", -334.0, 118.0, 90.0),
    ("trapjaw_worm", -280.0, 122.0, 90.0),
    ("trapjaw_worm", -306.0, 156.0, 90.0),
    ("trapjaw_worm", -254.0, 188.0, 90.0),
    ("tidemother", PIT[0], PIT[1], 90.0),
)
# Seams bared by the ebb: (node id, deposit, lx, z, scale, yaw).
ORE_NODES: tuple[tuple[str, str, float, float, float, float], ...] = (
    ("flats_pearl_1", "amethyst", -240.0, 14.0, 1.10, 20.0),
    ("flats_pearl_2", "amethyst", -330.0, 66.0, 1.14, -40.0),
    ("flats_pearl_3", "amethyst", -308.0, 206.0, 1.16, 75.0),
    ("flats_silver_1", "silver", -290.0, 100.0, 1.12, 10.0),
    ("flats_silver_2", "silver", -268.0, 156.0, 1.10, -65.0),
    ("flats_gold_1", "gold", -326.0, 26.0, 1.14, 130.0),
    ("flats_gold_2", "gold", -286.0, 248.0, 1.16, 50.0),
)


# ---------------------------------------------------------------- tide
def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def tide_at(hour: float) -> float:
    """Height of the water in the basin at a time of day."""
    h = float(hour) % 24.0
    if LOW_FROM <= h <= LOW_TO:
        return LOW_TIDE
    if LOW_TO < h < HIGH_FROM:
        t = float(_smooth((h - LOW_TO) / (HIGH_FROM - LOW_TO)))
    elif HIGH_TO < h < LOW_FROM:
        t = 1.0 - float(_smooth((h - HIGH_TO) / (LOW_FROM - HIGH_TO)))
    else:
        return HIGH_TIDE
    return LOW_TIDE + (HIGH_TIDE - LOW_TIDE) * t


def tide_phase(hour: float) -> str:
    """`low`, `rising`, `high` or `falling`."""
    h = float(hour) % 24.0
    if LOW_FROM <= h < LOW_TO:
        return "low"
    if LOW_TO <= h < HIGH_FROM:
        return "rising"
    if HIGH_TO <= h < LOW_FROM:
        return "falling"
    return "high"


TIDE_LABELS = {"low": "LOW TIDE", "rising": "TIDE RISING", "high": "HIGH TIDE", "falling": "TIDE FALLING"}


def tide_notice(hour: float) -> str:
    """What the water is about to do, for a player standing in the flats."""
    h = float(hour) % 24.0
    if LOW_TO - WARN_TOAST_HOURS <= h < LOW_TO:
        return "The mud is starting to weep. The tide turns within the hour!"
    return {
        "low": f"The Drowning Flats lie bare until {int(LOW_TO)}:00.",
        "rising": "The tide is coming in! The channels behind you fill first.",
        "high": f"The Flats are drowned. They bare again at {int(LOW_FROM)}:00.",
        "falling": f"The tide is going out. The Flats are bare by {int(LOW_FROM)}:00.",
    }[tide_phase(h)]


class _Tide:
    """The live water level. It starts high, level with the open sea, until the world clock sets it."""

    hour: float = 0.0
    level: float = HIGH_TIDE


TIDE = _Tide()


def set_hour(hour: float) -> float:
    """Move the water to where it stands at `hour`; returns the new level."""
    TIDE.hour = float(hour) % 24.0
    TIDE.level = tide_at(TIDE.hour)
    return TIDE.level


# ---------------------------------------------------------------- ground
def in_basin(lx, z, x_rim, inland):
    """True on ground whose water is the basin's tide. The border runs along dry ridge, dune and cliff."""
    return (-lx > x_rim + BASIN_FROM) & (inland > SOUTH_DUNES) & (z < NORTH_END)


def pass_weight(z):
    """1 in the middle of a way through the ridge, 0 away from them."""
    return np.maximum.reduce([np.exp(-(((z - pz) / PASS_HALF_WIDTH) ** 2)) for pz in PASSES])


def ridge(lx, z, x_rim):
    """0..1 height of the ridge between the green land and the flats, cut by the passes."""
    ax = -lx - x_rim
    return _smooth(ax / 24.0) * (1.0 - _smooth((ax - RIDGE_CREST) / RIDGE_FALL)) * (1.0 - 0.96 * pass_weight(z))


def cliff(lx):
    """0..1 height of the outer western cliff."""
    return _smooth((-lx - OUTER_CLIFF) / 20.0)


def basin_weight(lx, z, x_rim, inland):
    """0..1 blend from the land's own height to the basin floor."""
    return _smooth((-lx - x_rim - 44.0) / 20.0) * _smooth((inland - 20.0) / 16.0) * (1.0 - _smooth((z - 248.0) / 13.0))


def trunk_lx(z):
    """The main channel, winding the length of the basin."""
    return -(284.0 + 20.0 * np.sin(z * 0.034 + 0.4) + 7.0 * np.sin(z * 0.083))


def channel_depth(lx, z, x_rim):
    """0..1 how deep in a channel a point lies: the trunk, the moat under the ridge, and the cuts that join them."""
    trunk = 1.0 - np.abs(lx - trunk_lx(z)) / 6.5
    moat = 1.0 - np.abs(-lx - x_rim - 74.0 - 3.0 * np.sin(z * 0.11)) / 4.5
    cuts = np.maximum.reduce([
        np.where((lx > trunk_lx(z)) & (-lx > x_rim + 70.0), 1.0 - np.abs(z - cz - 5.0 * np.sin(lx * 0.06)) / 4.0, 0.0)
        for cz in (-2.0, 58.0, 114.0, 160.0, 208.0)
    ])
    return _smooth(np.maximum.reduce([trunk, moat, cuts]))


def floor_height(lx, z, x_rim):
    """The basin floor: ribbed mud, channels, standing pools and rock islands."""
    h = -0.60 + 0.12 * np.sin(lx * 0.083 + 0.6) * np.cos(z * 0.071) + 0.05 * np.sin(lx * 0.31 + z * 0.23)
    h = h - 0.42 * channel_depth(lx, z, x_rim)
    for px, pz, r in ALL_POOLS:
        d = np.hypot(lx - px, z - pz) / r
        h = np.where(d < 1.0, h + (-2.0 - h) * _smooth((1.0 - d) / 0.45), h)
    for px, pz, r, top in ISLANDS:
        h = h + (top - h) * _smooth((r + 3.5 - np.hypot(lx - px, z - pz)) / 3.5)
    return h


def island_distance(lx, z):
    """Distance to the nearest island's edge, negative on top of it."""
    return np.minimum.reduce([np.hypot(lx - px, z - pz) - r for px, pz, r, _t in ISLANDS])


def ground_rgb(rgb, lx, z, y, par, weight, x_rim):
    """Lay the flats' mud, weed and reef colours over `rgb` (0-255) by `weight`."""

    def shade(light, dark):
        return np.array(light) * par + np.array(dark) * (1.0 - par)

    def blend(base, over, w):
        return base * (1.0 - w) + np.asarray(over) * w

    mud = shade((142.0, 126.0, 104.0), (120.0, 106.0, 90.0))
    ripple = (0.5 + 0.5 * np.sin(lx * 0.9 + 2.2 * np.sin(z * 0.17)))[..., None]
    mud = blend(mud, shade((166.0, 150.0, 122.0), (150.0, 134.0, 110.0)), ripple * 0.45)
    weed = (0.5 + 0.5 * np.sin(lx * 0.061 + 1.2) * np.cos(z * 0.079 - 0.5))[..., None]
    mud = blend(mud, shade((92.0, 116.0, 74.0), (74.0, 98.0, 66.0)), np.clip((weed - 0.64) / 0.18, 0.0, 0.8))
    mud = blend(mud, shade((86.0, 82.0, 78.0), (70.0, 68.0, 68.0)), np.asarray(channel_depth(lx, z, x_rim))[..., None] * 0.8)
    mud = blend(mud, shade((58.0, 76.0, 82.0), (44.0, 60.0, 68.0)), np.clip((-1.05 - y[..., None]) / 0.5, 0.0, 1.0))
    isle = np.clip((1.5 - np.asarray(island_distance(lx, z)))[..., None] / 2.5, 0.0, 1.0)
    mud = blend(mud, shade((132.0, 126.0, 122.0), (104.0, 100.0, 100.0)), isle)
    return blend(rgb, mud, np.asarray(weight)[..., None])


# ---------------------------------------------------------------- scenery
def layout(weight_at: Callable[[float, float], float]):
    """Deterministic scenery as `(kind, lx, z, scale, yaw)`; none of it blocks the way."""
    rng = random.Random(20261231)
    out: list[tuple[str, float, float, float, float]] = []
    keep = [(x, z, 2.8) for _s, x, z, _f in SPAWNS] + [(x, z, 2.2) for _i, _d, x, z, _k, _y in ORE_NODES]
    keep += [(x, z, 4.4) for x, z, _yaw in WRECKS] + [(x, z, 0.55 * (r + 1.5)) for x, z, r in ALL_POOLS]

    def scatter(kind: str, count: int, scale: tuple[float, float]) -> None:
        placed = 0
        for _ in range(count * 14):
            if placed >= count:
                return
            lx, z = rng.uniform(-336.0, -176.0), rng.uniform(-14.0, 246.0)
            if weight_at(lx, z) < 0.95 or float(island_distance(lx, z)) < 2.0:
                continue
            if any(math.hypot(lx - x, z - kz) < r for x, kz, r in keep):
                continue
            out.append((kind, round(lx, 2), round(z, 2), round(rng.uniform(*scale), 2), round(rng.uniform(0.0, 360.0), 1)))
            placed += 1

    scatter("coral", 170, (0.7, 1.3))
    scatter("kelp", 260, (0.8, 1.4))
    scatter("shells", 90, (0.7, 1.3))
    scatter("drowned_bones", 9, (0.9, 1.5))
    return tuple(out)
