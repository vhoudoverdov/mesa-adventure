"""Where The Pinecrest Inn's purchasable refining stations stand behind the inn.

Dependency-free (no Ursina) so `world/overworld_data.py`, `world/overworld_scene.py`,
`world/inn_stations_visuals.py`, `core/interactions.py`, and headless tests can all share
one single source of truth for station coordinates, collider footprints, and the backyard
clearing around `TAVERN_EXTERIOR_CENTER = (-1.8, 139.0)`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Collection


@dataclass(frozen=True)
class StationSite:
    station_id: str
    x: float
    z: float
    half_x: float
    half_z: float
    rot_deg: float = 0.0
    reach: float = 1.35


# Centered behind The Pinecrest Inn's North wall (z = 142.12, back stoop ends at z = 142.76).
BACKYARD_CENTER: tuple[float, float] = (-1.8, 145.6)
BACKYARD_CLEAR_HALF_X: float = 7.8
BACKYARD_CLEAR_HALF_Z: float = 4.6

# Four well-spaced sites behind the inn:
# - West: Herb Drying Rack
# - Center-back: Elixir Aging Cask (leaves a ~2.7u courtyard gap north of the back stoop)
# - East-center: Smelting Crucible
# - Far-east: Apiary Beehive (tucked toward Bramwell's herb garden)
STATION_SITES: tuple[StationSite, ...] = (
    StationSite("herb_rack", x=-5.4, z=145.0, half_x=1.22, half_z=0.62),
    StationSite("aging_cask", x=-1.8, z=146.2, half_x=1.08, half_z=0.72),
    StationSite("smelting_crucible", x=1.8, z=145.0, half_x=1.12, half_z=0.88),
    StationSite("apiary_hive", x=4.8, z=145.8, half_x=0.75, half_z=0.65),
)

SITE_BY_ID: dict[str, StationSite] = {s.station_id: s for s in STATION_SITES}


def in_clearing(x: float, z: float, margin: float = 1.8) -> bool:
    """True over the inn's backyard clearing (grown by `margin` for canopies); scattered trees stay out."""
    cx, cz = BACKYARD_CENTER
    return abs(x - cx) < BACKYARD_CLEAR_HALF_X + margin and abs(z - cz) < BACKYARD_CLEAR_HALF_Z + margin


def nearest_unlocked_station(px: float, pz: float, unlocked: Collection[str]) -> str | None:
    """Station id of the closest unlocked backyard station within interaction reach, or None."""
    best_id: str | None = None
    best_d2 = float("inf")
    for site in STATION_SITES:
        if site.station_id not in unlocked:
            continue
        dx = max(0.0, abs(px - site.x) - site.half_x)
        dz = max(0.0, abs(pz - site.z) - site.half_z)
        d2 = dx * dx + dz * dz
        if d2 <= site.reach * site.reach and d2 < best_d2:
            best_d2 = d2
            best_id = site.station_id
    return best_id
