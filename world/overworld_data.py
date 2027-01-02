"""Engine-agnostic continuous multi-biome world math, colliders, bridges, and landmarks.

Expansive world layout ([-130, 130] x [-130, 130]) with generous scenic borderlands
separating the three distinct biomes:
  - Red-Rock Mesa Canyon (South-Central): centered around (0, 2)
  - Emerald Pine Valley  (Far North):     centered around (-6, 82)
  - Alpine Snow Peaks    (Far East-NE):   centered around (82, 54)

Coordinate system matches Ursina / Panda3D conventions:
  +X = East, +Y = Up, +Z = North
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from assets.monsters import DEFAULT_LOCKED_CHEST_TRAP, Monster, spawn_monster
from assets.professions.herbalism import HerbNode
from assets.professions.mining import OreDeposit
from core.fort_paths import fort_paths_for
from core.crown_invasion import BEACHHEAD, BEACHHEAD_ID
from core.war_tide import CAIRN, CAIRN_ID
from core.host_strongholds import PIER, STRONGHOLD_BY_ID, STRONGHOLDS, works_rects
from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, OUTPOST_SITES, local_to_world, stage_collider_boxes
from core.inn_stations_site import STATION_SITES
from core.pond_site import POND_CENTER, POND_HALF_X, POND_HALF_Z
from world import farshore_data as farshore
from world.garden_fence import add_fence_colliders
from world.garden_fence import gate_collider_boxes as garden_gate_boxes
from world.garden_fence import near_gate as near_garden_gate
from world.castle_garden import (
    GARDEN_ENTRY, GARDEN_HALF_V, GARDEN_HERB_BEDS, GARDEN_U0, GARDEN_U1, garden_axis, garden_collider, garden_core_collider,
    garden_floor_height, garden_open_colliders, near_postern,
)
from world import castle_terrace
from world.castle_growth import GrowthKey, growth_colliders
from world.cemetery_data import (
    CEMETERY_CENTER,
    CEMETERY_GROUND_Y,
    CEMETERY_NAME,
    add_cemetery_colliders,
    cemetery_blend,
    gate_collider_boxes,
    near_gate,
)


WORLD_BOUND = 230.0
WATER_LEVEL_MESA = -0.88
WATER_LEVEL_PRAIRIE = -0.52
WATER_LEVEL_VALLEY = -0.38
WATER_LEVEL_ALPINE = -0.35
WATER_LEVEL_TAIGA = -0.36
WATER_LEVEL_DWARVEN = -1.15
WATER_LEVEL_FEN = -0.18
WATER_LEVEL_BADLANDS = -0.95
WATER_LEVEL_COAST = -0.22
WATER_LEVEL_HOLLOW = -0.58
WATER_LEVEL_CALDERA = -1.25
WATER_LEVEL_DARK_FOREST = -0.34
WATER_LEVEL_CROWNWATCH = -0.65
WATER_LEVEL_CINDERSTEAD = 6.05

# 14 Connected Overworld Biome Anchor Centers:
MESA_CENTER = (0.0, 2.0)
PRAIRIE_CENTER = (42.0, 52.0)
VALLEY_CENTER = (-8.0, 124.0)
ALPINE_CENTER = (118.0, 108.0)
HERMIT_CABIN_CENTER = (ALPINE_CENTER[0] - 11.2, ALPINE_CENTER[1] - 4.2)
STAR_SANCTUM_CENTER = (ALPINE_CENTER[0] + 26.0, ALPINE_CENTER[1] + 24.0)
YETI_LAIR_CENTER = (ALPINE_CENTER[0] - 22.0, ALPINE_CENTER[1] + 26.5)
TAIGA_CENTER = (126.0, 18.0)
DWARVEN_CENTER = (-76.0, -72.0)
FEN_CENTER = (-118.0, 114.0)
BADLANDS_CENTER = (-126.0, 8.0)
COAST_CENTER = (12.0, -118.0)
HOLLOW_CENTER = (122.0, -104.0)
CALDERA_CENTER = (-164.0, -158.0)
CINDERSTEAD_CENTER = (-188.0, -60.0)
CINDERSTEAD_CISTERN_CENTER = (CINDERSTEAD_CENTER[0] - 18.0, CINDERSTEAD_CENTER[1] + 15.0)
CINDERSTEAD_OUTSKIRTS_CENTER = (CINDERSTEAD_CENTER[0] + 32.0, CINDERSTEAD_CENTER[1] + 8.0)
# Occult Wyrdstone ritual circle centered between Malachi, Silas & Morwen -> Old Cinderstead
CINDER_RITUAL_POS = (CINDERSTEAD_OUTSKIRTS_CENTER[0] + 0.2, CINDERSTEAD_OUTSKIRTS_CENTER[1])
CINDER_RITUAL_RETURN_SPAWN = (CINDER_RITUAL_POS[0] + 1.8, CINDER_RITUAL_POS[1] - 1.4, -90.0)
# Blast-tilted ruined houses, unevenly scattered around the crater (shared by colliders and 3D build):
# (x offset, z offset, yaw_deg, width, depth, variant, burning)
CINDERSTEAD_RUIN_SPECS: tuple[tuple[float, float, float, float, float, int, bool], ...] = (
    (-17.0, -11.0, 42.0, 4.8, 4.0, 0, True),
    (19.0, -15.0, -58.0, 5.0, 4.2, 1, True),
    (-25.0, 0.0, 112.0, 4.6, 3.8, 2, False),
    (13.0, 15.0, -128.0, 5.0, 4.0, 3, True),
    (-1.0, -24.0, 17.0, 5.2, 4.2, 4, False),
    (-1.0, 24.0, 158.0, 4.8, 4.0, 5, True),
)
# Small fishing ponds so zones with catch-book fish always have visible, castable water.
PRAIRIE_POND_CENTER = (PRAIRIE_CENTER[0] - 25.0, PRAIRIE_CENTER[1] + 3.0)
HOLLOW_POND_CENTER = (HOLLOW_CENTER[0] - 16.0, HOLLOW_CENTER[1] + 12.0)
DARK_FOREST_CENTER = (-64.0, 194.0)
FORTRESS_EXTERIOR_CENTER = DARK_FOREST_CENTER
CHAPEL_EXTERIOR_CENTER = (DARK_FOREST_CENTER[0] - 72.0, DARK_FOREST_CENTER[1] - 12.0)
CHAPEL_RETURN_SPAWN = (CHAPEL_EXTERIOR_CENTER[0] + 5.6, CHAPEL_EXTERIOR_CENTER[1], 90.0)
# Valor — lone sun-gilded Gothic spire nestled in the high eastern Alpine Peaks crevice (overlooks SW)
VALOR_EXTERIOR_CENTER = (204.5, 116.0)
VALOR_EXTERIOR_ROT = -45.0
_VALOR_RAD = math.radians(VALOR_EXTERIOR_ROT)
VALOR_RETURN_SPAWN = (
    round(VALOR_EXTERIOR_CENTER[0] - 6.2 * math.cos(_VALOR_RAD), 2),
    round(VALOR_EXTERIOR_CENTER[1] + 6.2 * math.sin(_VALOR_RAD), 2),
    -90.0 + VALOR_EXTERIOR_ROT,
)
CROWNWATCH_CENTER = (128.0, 194.0)
FAIRE_CENTER = (62.0, 195.0)
CROWNWATCH_CAMPFIRE = (157.0, 179.0)  # among the trees south-east of the village
LIBRARY_EXTERIOR_CENTER = (CROWNWATCH_CENTER[0], CROWNWATCH_CENTER[1] + 15.5)
TEMPLE_EXTERIOR_CENTER = (CROWNWATCH_CENTER[0] - 9.2, CROWNWATCH_CENTER[1] + 0.5)
CASTLE_EXTERIOR_CENTER = (158.0, 200.0)
CASTLE_EXTERIOR_PORTAL = (CASTLE_EXTERIOR_CENTER[0] - 5.8, CASTLE_EXTERIOR_CENTER[1], 3.4)
CASTLE_RETURN_SPAWN = (CASTLE_EXTERIOR_CENTER[0] - 7.4, CASTLE_EXTERIOR_CENTER[1], -90.0)

BIOME_IDS: tuple[str, ...] = (
    "mesa",
    "valley",
    "alpine",
    "taiga",
    "prairie",
    "dwarven",
    "fen",
    "badlands",
    "coast",
    "hollow",
    "caldera",
    "dark_forest",
    "crownwatch",
    "cinderstead",
)


@dataclass(frozen=True)
class BridgeDeck:
    cx: float
    cz: float
    half_x: float
    half_z: float
    base_y: float
    curve_amp: float  # positive = arch, negative = suspension sag
    axis: str = "x"
    rot_deg: float = 0.0
    _sin_r: float = field(init=False, repr=False, compare=False)
    _cos_r: float = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.rot_deg:
            r = math.radians(self.rot_deg)
            object.__setattr__(self, "_sin_r", math.sin(r))
            object.__setattr__(self, "_cos_r", math.cos(r))
        else:
            object.__setattr__(self, "_sin_r", 0.0)
            object.__setattr__(self, "_cos_r", 1.0)

    def height_at(self, x: float, z: float) -> float | None:
        dx = x - self.cx
        dz = z - self.cz
        if self.rot_deg:
            s, c = self._sin_r, self._cos_r
            lx = dx * c - dz * s
            lz = dx * s + dz * c
        else:
            lx, lz = dx, dz
        if abs(lx) <= self.half_x and abs(lz) <= self.half_z:
            if self.curve_amp == 0.0:
                return self.base_y
            t = lx / max(1e-4, self.half_x) if self.axis == "x" else lz / max(1e-4, self.half_z)
            return self.base_y + self.curve_amp * max(0.0, 1.0 - t * t)
        return None


@dataclass(frozen=True)
class CircleCollider:
    x: float
    z: float
    radius: float


@dataclass(frozen=True)
class BoxCollider:
    """Solid rotated rectangular footprint (building walls, fences). `rot_deg` matches Ursina `rotation_y`
    (local +Z points toward world (sin r, cos r); local +X toward (cos r, -sin r))."""

    x: float
    z: float
    half_x: float
    half_z: float
    rot_deg: float = 0.0
    _sin_r: float = field(init=False, repr=False, compare=False)
    _cos_r: float = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.rot_deg:
            r = math.radians(self.rot_deg)
            object.__setattr__(self, "_sin_r", math.sin(r))
            object.__setattr__(self, "_cos_r", math.cos(r))
        else:
            object.__setattr__(self, "_sin_r", 0.0)
            object.__setattr__(self, "_cos_r", 1.0)

    def push_out(self, px: float, pz: float, radius: float) -> tuple[float, float]:
        """Return (px, pz) pushed out of this box so a circle of `radius` no longer overlaps it."""
        s, c = self._sin_r, self._cos_r
        dx, dz = px - self.x, pz - self.z
        lx = dx * c - dz * s
        lz = dx * s + dz * c
        cx = max(-self.half_x, min(self.half_x, lx))
        cz = max(-self.half_z, min(self.half_z, lz))
        ox, oz = lx - cx, lz - cz
        d2 = ox * ox + oz * oz
        if d2 >= radius * radius:
            return px, pz
        if d2 > 1e-10:
            d = math.sqrt(d2)
            nlx = cx + ox / d * radius
            nlz = cz + oz / d * radius
        else:
            # Centre is inside the box: exit through the nearest face.
            gaps = (
                (self.half_x - lx, 1.0, 0.0),
                (lx + self.half_x, -1.0, 0.0),
                (self.half_z - lz, 0.0, 1.0),
                (lz + self.half_z, 0.0, -1.0),
            )
            gap, ax, az = min(gaps, key=lambda g: g[0])
            nlx = lx + ax * (gap + radius)
            nlz = lz + az * (gap + radius)
        return (
            self.x + nlx * c + nlz * s,
            self.z - nlx * s + nlz * c,
        )


@dataclass(frozen=True)
class Landmark:
    """Enterable tomb/dungeon or enterable building shown as a map & wiki landmark."""

    id: str
    name: str
    biome: str
    x: float
    z: float
    radius: float
    kind: str = "building"  # "tomb" | "building"


@dataclass(frozen=True)
class FastTravelSpot:
    key: str
    biome_id: str
    label: str
    x: float
    z: float
    facing_deg: float  # Ursina Y rotation in degrees (0 = facing +Z North)
    cam_yaw_deg: float


FAST_TRAVEL_SPOTS: dict[str, FastTravelSpot] = {
    "mesa": FastTravelSpot(
        key="1",
        biome_id="mesa",
        label="Red-Rock Mesa",
        x=2.3,
        z=-1.2,
        facing_deg=-16.0,
        cam_yaw_deg=-14.0,
    ),
    "valley": FastTravelSpot(
        key="2",
        biome_id="valley",
        label="Emerald Valley",
        x=-10.5,
        z=113.0,
        facing_deg=18.5,
        cam_yaw_deg=18.5,
    ),
    "alpine": FastTravelSpot(
        key="3",
        biome_id="alpine",
        label="Alpine Peaks",
        x=ALPINE_CENTER[0] - 3.8,
        z=ALPINE_CENTER[1] - 7.0,
        facing_deg=18.0,
        cam_yaw_deg=16.0,
    ),
    "taiga": FastTravelSpot(
        key="4",
        biome_id="taiga",
        label="Boreal Taiga",
        x=TAIGA_CENTER[0] - 3.5,
        z=TAIGA_CENTER[1] + 6.0,
        facing_deg=165.0,
        cam_yaw_deg=165.0,
    ),
    "prairie": FastTravelSpot(
        key="5",
        biome_id="prairie",
        label="Golden Prairie",
        x=PRAIRIE_CENTER[0] - 4.0,
        z=PRAIRIE_CENTER[1] - 6.0,
        facing_deg=20.0,
        cam_yaw_deg=20.0,
    ),
    "dwarven": FastTravelSpot(
        key="6",
        biome_id="dwarven",
        label="Dwarven Mountains",
        x=DWARVEN_CENTER[0] + 6.5,
        z=DWARVEN_CENTER[1] + 9.0,
        facing_deg=-145.0,
        cam_yaw_deg=-145.0,
    ),
    "fen": FastTravelSpot(
        key="7",
        biome_id="fen",
        label="Lantern Fen",
        x=FEN_CENTER[0] - 4.0,
        z=FEN_CENTER[1] - 2.0,
        facing_deg=70.0,
        cam_yaw_deg=70.0,
    ),
    "badlands": FastTravelSpot(
        key="8",
        biome_id="badlands",
        label="Petrified Badlands",
        x=BADLANDS_CENTER[0] - 35.0,  # -161.0 (safe outer arrival ridge away from Ogres)
        z=BADLANDS_CENTER[1] + 23.0,  # +31.0
        facing_deg=125.0,
        cam_yaw_deg=125.0,
    ),
    "coast": FastTravelSpot(
        key="9",
        biome_id="coast",
        label="Coral Cove",
        x=COAST_CENTER[0] - 5.0,
        z=COAST_CENTER[1] + 10.0,
        facing_deg=155.0,
        cam_yaw_deg=155.0,
    ),
    "hollow": FastTravelSpot(
        key="0",
        biome_id="hollow",
        label="Mushroom Hollow",
        x=130.0,
        z=-83.0,
        facing_deg=140.0,
        cam_yaw_deg=140.0,
    ),
    "caldera": FastTravelSpot(
        key="o",
        biome_id="caldera",
        label="Obsidian Caldera",
        x=-140.0,
        z=-122.0,
        facing_deg=-135.0,
        cam_yaw_deg=-135.0,
    ),
    "dark_forest": FastTravelSpot(
        key="d",
        biome_id="dark_forest",
        label="Dark Forest",
        x=DARK_FOREST_CENTER[0],
        z=DARK_FOREST_CENTER[1] - 16.5,
        facing_deg=0.0,
        cam_yaw_deg=0.0,
    ),
    "crownwatch": FastTravelSpot(
        key="w",
        biome_id="crownwatch",
        label="Crownwatch Village",
        x=CROWNWATCH_CENTER[0],
        z=CROWNWATCH_CENTER[1] - 20.0,
        facing_deg=0.0,
        cam_yaw_deg=0.0,
    ),
    "cinderstead": FastTravelSpot(
        key="c",
        biome_id="cinderstead",
        label="Cinderstead",
        x=CINDERSTEAD_OUTSKIRTS_CENTER[0] + 6.0,
        z=CINDERSTEAD_OUTSKIRTS_CENTER[1],
        facing_deg=-90.0,
        cam_yaw_deg=-90.0,
    ),
}

# Arrival points reached only by ship (never offered by fast travel, but usable as a launch `--biome`).
VOYAGE_SPOTS: dict[str, FastTravelSpot] = {
    "farshore": FastTravelSpot(
        key="", biome_id="farshore", label="Wyrmfall Strand", x=farshore.LANDING[0], z=farshore.LANDING[1],
        facing_deg=farshore.LANDING[2], cam_yaw_deg=farshore.LANDING[2],
    ),
    "coral_cove": FastTravelSpot(
        key="", biome_id="coast", label="Coral Cove", x=40.5, z=-155.0, facing_deg=165.0, cam_yaw_deg=165.0
    ),
}
START_SPOTS: dict[str, FastTravelSpot] = {**FAST_TRAVEL_SPOTS, "farshore": VOYAGE_SPOTS["farshore"]}
START_SPOTS["flats"] = FastTravelSpot(  # for development: the top of the southern way through the ridge
    key="", biome_id="flats", label="The Drowning Flats", x=farshore.CENTER_X - 160.0, z=farshore.flats.PASSES[0],
    facing_deg=-90.0, cam_yaw_deg=-90.0,
)

BIOME_DISPLAY_NAMES: dict[str, str] = {
    "mesa": "RED-ROCK MESA",
    "prairie": "GOLDEN PRAIRIE",
    "valley": "EMERALD VALLEY",
    "alpine": "ALPINE PEAKS",
    "taiga": "BOREAL TAIGA",
    "dwarven": "DWARVEN MOUNTAINS",
    "fen": "LANTERN FEN",
    "badlands": "PETRIFIED BADLANDS",
    "coast": "CORAL COVE",
    "hollow": "MUSHROOM HOLLOW",
    "caldera": "OBSIDIAN CALDERA",
    "dark_forest": "DARK FOREST",
    "crownwatch": "CROWNWATCH VILLAGE",
    "cinderstead": "CINDERSTEAD",
    **farshore.BIOME_DISPLAY_NAMES,
    "tomb": "SUNKEN SUN TOMB",
    "echoing_caverns": "ECHOING CAVERNS",
    "the_ossuary": "THE OSSUARY",
    "shattered_keep": "SHATTERED KEEP",
    "smugglers_grotto": "SMUGGLER'S GROTTO",
    "astral_realm": "ASTRAL REALM",
    "tavern": "THE PINECREST INN",
    "bell_shrine": "SUNKEN BELL-SHRINE",
    "desecrated_fane": "DESECRATED FANE",
    "valor": "VALOR",
    "castle": "CROWNWATCH CASTLE",
}

# Sunken Sun Tomb exterior facade in Red-Rock Mesa (carved sandstone temple facing South toward Mesa trail)
# Giant Sandstone Arch: centred on the canyon river (z = 12) with its two piers on dry banks either side,
# so riverboats pass beneath the span. Axis is rotated to sit square across the river's flow.
ARCH_RIVER_Z = 12.0
ARCH_CENTER = (-1.2 - 2.3 * math.sin(ARCH_RIVER_Z * 0.19) - 0.06 * ARCH_RIVER_Z, ARCH_RIVER_Z)
ARCH_ROT_Y = 12.0
ARCH_PIER_OFFSET = 5.0  # local +/-x of each pier centre from the arch centre


def arch_pier_world_positions() -> tuple[tuple[float, float], tuple[float, float]]:
    r = math.radians(ARCH_ROT_Y)
    ax, az = ARCH_CENTER
    dx, dz = ARCH_PIER_OFFSET * math.cos(r), -ARCH_PIER_OFFSET * math.sin(r)
    return (ax - dx, az - dz), (ax + dx, az + dz)


TOMB_EXTERIOR_CENTER = (12.5, 11.8)       # center of carved temple facade
TOMB_EXTERIOR_PORTAL = (12.5, 9.2, 2.75)  # (x, z, trigger_radius) right in front of doorway steps
TOMB_RETURN_SPAWN = (12.5, 7.6, 180.0)    # (x, z, facing_deg facing South out of the temple)

# Echoing Caverns exterior minehead portal in Dwarven Mountains (Ironpeak Minehead facing NE)
CAVERNS_EXTERIOR_CENTER = (DWARVEN_CENTER[0] - 8.5, DWARVEN_CENTER[1] - 3.5)
CAVERNS_EXTERIOR_ROT = 36.0  # minehead pivot rotation_y (scene + collider footprints)
# Extra solid margin around doorframes/door panels so the player's mesh stops just short of the
# threshold (never visibly inside it); every entrance trigger reaches well past this stop point.
DOORWAY_STANDOFF = 0.10
CAVERNS_EXTERIOR_PORTAL = (DWARVEN_CENTER[0] - 6.8, DWARVEN_CENTER[1] - 1.5, 3.2)
CAVERNS_RETURN_SPAWN = (DWARVEN_CENTER[0] - 5.2, DWARVEN_CENTER[1] + 0.5, 36.0)

# The Ossuary fossil-rib sanctum portal in Petrified Badlands (colossal rib-arch crypt facing North)
OSSUARY_EXTERIOR_CENTER = (BADLANDS_CENTER[0] - 12.0, BADLANDS_CENTER[1] - 14.0)
OSSUARY_EXTERIOR_PORTAL = (OSSUARY_EXTERIOR_CENTER[0], OSSUARY_EXTERIOR_CENTER[1] + 3.4, 3.2)
OSSUARY_RETURN_SPAWN = (OSSUARY_EXTERIOR_CENTER[0], OSSUARY_EXTERIOR_CENTER[1] + 5.6, 0.0)

# Shattered Keep ruined fortress portal in Obsidian Caldera (volcanic orc/goblin stronghold facing North)
KEEP_EXTERIOR_CENTER = (CALDERA_CENTER[0] + 14.0, CALDERA_CENTER[1] - 12.0)
KEEP_EXTERIOR_PORTAL = (KEEP_EXTERIOR_CENTER[0], KEEP_EXTERIOR_CENTER[1] + 3.4, 3.2)
KEEP_RETURN_SPAWN = (KEEP_EXTERIOR_CENTER[0], KEEP_EXTERIOR_CENTER[1] + 5.6, 0.0)

# Smuggler's Grotto beach-side sea-cave embedded into the coastal hillside west of Coral Cove (facing East toward beach)
GROTTO_EXTERIOR_CENTER = (-50.5, -204.0)
GROTTO_EXTERIOR_ROT = 90.0  # sea-cave pivot rotation_y (scene + collider footprints)
GROTTO_EXTERIOR_PORTAL = (-47.2, -204.0, 3.2)
GROTTO_RETURN_SPAWN = (-45.0, -204.0, 90.0)

# Astral Realm swirling cosmic vortex portal on a stone pedestal in Mushroom Hollow
ASTRAL_PORTAL_CENTER = (HOLLOW_CENTER[0] + 14.0, HOLLOW_CENTER[1] - 12.0)
ASTRAL_PORTAL_TRIGGER = (ASTRAL_PORTAL_CENTER[0], ASTRAL_PORTAL_CENTER[1], 3.8)
ASTRAL_RETURN_SPAWN = (ASTRAL_PORTAL_CENTER[0], ASTRAL_PORTAL_CENTER[1] + 4.4, 0.0)

# The Pinecrest Inn — two-story traveler's tavern in Emerald/Alpine Valley (facing South toward the glade)
TAVERN_EXTERIOR_CENTER = (-1.8, 139.0)
TAVERN_EXTERIOR_PORTAL = (TAVERN_EXTERIOR_CENTER[0], TAVERN_EXTERIOR_CENTER[1] - 3.6, 2.6)
TAVERN_RETURN_SPAWN = (TAVERN_EXTERIOR_CENTER[0], TAVERN_EXTERIOR_CENTER[1] - 5.0, 180.0)

# Lantern Fen landmarks: Lamplighter's Stilt-House, enterable half-submerged Sunken Bell-Shrine, and Bog-Witch's Clearing
FEN_STILT_HOUSE_CENTER = (FEN_CENTER[0] + 14.0, FEN_CENTER[1] - 4.2)
BELL_SHRINE_EXTERIOR_CENTER = (FEN_CENTER[0] - 14.0, FEN_CENTER[1] + 14.0)
BELL_SHRINE_EXTERIOR_PORTAL = (BELL_SHRINE_EXTERIOR_CENTER[0], BELL_SHRINE_EXTERIOR_CENTER[1] - 3.0, 3.1)
BELL_SHRINE_RETURN_SPAWN = (BELL_SHRINE_EXTERIOR_CENTER[0], BELL_SHRINE_EXTERIOR_CENTER[1] - 3.8, 180.0)
FEN_WITCH_CLEARING_CENTER = (-155.0, 143.0)


_BIOME_WEIGHT_SPECS: tuple[tuple[float, float, float, float, float], ...] = (
    (MESA_CENTER[0], MESA_CENTER[1], 1.0 / 42.0, 1.0 / 42.0, 2.15),
    (VALLEY_CENTER[0], VALLEY_CENTER[1], 1.0 / 52.0, 1.0 / 50.0, 2.15),
    (ALPINE_CENTER[0], ALPINE_CENTER[1], 1.0 / 50.0, 1.0 / 50.0, 2.15),
    (TAIGA_CENTER[0], TAIGA_CENTER[1], 1.0 / 52.0, 1.0 / 52.0, 2.15),
    (PRAIRIE_CENTER[0], PRAIRIE_CENTER[1], 1.0 / 56.0, 1.0 / 54.0, 2.00),
    (DWARVEN_CENTER[0], DWARVEN_CENTER[1], 1.0 / 62.0, 1.0 / 60.0, 1.95),
    (FEN_CENTER[0], FEN_CENTER[1], 1.0 / 52.0, 1.0 / 52.0, 2.05),
    (BADLANDS_CENTER[0], BADLANDS_CENTER[1], 1.0 / 52.0, 1.0 / 52.0, 2.05),
    (COAST_CENTER[0], COAST_CENTER[1], 1.0 / 54.0, 1.0 / 52.0, 2.05),
    (HOLLOW_CENTER[0], HOLLOW_CENTER[1], 1.0 / 54.0, 1.0 / 52.0, 2.05),
    (CALDERA_CENTER[0], CALDERA_CENTER[1], 1.0 / 54.0, 1.0 / 54.0, 2.05),
    (DARK_FOREST_CENTER[0], DARK_FOREST_CENTER[1], 1.0 / 96.0, 1.0 / 34.0, 2.05),
    (CROWNWATCH_CENTER[0], CROWNWATCH_CENTER[1], 1.0 / 56.0, 1.0 / 34.0, 2.05),
    (CINDERSTEAD_CENTER[0], CINDERSTEAD_CENTER[1], 1.0 / 38.0, 1.0 / 34.0, 2.15),
)


def biome_weights(x: np.ndarray | float, z: np.ndarray | float):
    """Smooth, wide-radius continuous biome weights across all 14 connected overworld biomes summing to 1."""
    if isinstance(x, (int, float)) and isinstance(z, (int, float)):
        fx, fz = float(x), float(z)
        _exp = math.exp
        exps = [
            _exp(-decay * (((fx - cx) * inv_rx) ** 2 + ((fz - cz) * inv_rz) ** 2))
            for cx, cz, inv_rx, inv_rz, decay in _BIOME_WEIGHT_SPECS
        ]
        tot = sum(exps) + 1e-8
        inv_tot = 1.0 / tot
        return tuple(e * inv_tot for e in exps)
    exps = [
        np.exp(-decay * (((x - cx) * inv_rx) ** 2 + ((z - cz) * inv_rz) ** 2))
        for cx, cz, inv_rx, inv_rz, decay in _BIOME_WEIGHT_SPECS
    ]
    tot = sum(exps) + 1e-8
    return tuple(e / tot for e in exps)


def biome_weight_map(x: np.ndarray | float, z: np.ndarray | float) -> dict[str, np.ndarray | float]:
    """Return a dict mapping each biome_id in `BIOME_IDS` to its smooth weight at `(x, z)`."""
    ws = biome_weights(x, z)
    return dict(zip(BIOME_IDS, ws))


def dominant_biome(x: float, z: float) -> str:
    if farshore.is_far(x):
        return farshore.biome_at(float(x), float(z))
    ws = biome_weights(x, z)
    best_i = max(range(len(BIOME_IDS)), key=lambda i: float(ws[i]))
    return BIOME_IDS[best_i]


def _smooth_terrace(raw, step: float):
    """Smooth differentiable terrace profile replacing discontinuous `np.round(raw / step) * step`."""
    u = raw / step
    fl = np.floor(u)
    fr = u - fl
    t = np.clip((fr - 0.35) / 0.30, 0.0, 1.0)
    return (fl + t * t * (3.0 - 2.0 * t)) * step


def _stylized_hill(
    lx,
    lz,
    cx: float,
    cz: float,
    height: float,
    rx: float,
    rz: float | None = None,
    *,
    angle_deg: float = 0.0,
    power: float = 2.2,
):
    """Stylized OSRS-inspired rounded hill or walkable mountain dome.

    `power > 2.0` broadens the walkable hilltop slightly while giving the flanks a crisp,
    cliff-catching silhouette. Works on both scalars and NumPy arrays.
    """
    rz_val = rx if rz is None else rz
    dx = lx - cx
    dz = lz - cz
    if angle_deg:
        rad = math.radians(angle_deg)
        c, s = math.cos(rad), math.sin(rad)
        u = dx * c + dz * s
        v = -dx * s + dz * c
    else:
        u, v = dx, dz
    r2 = (u / rx) ** 2 + (v / rz_val) ** 2
    if power == 2.0:
        return height * np.exp(-r2)
    return height * np.exp(-np.power(r2, 0.5 * power))


def _clearing_mask(lx, lz, cx: float, cz: float, inner_r: float, outer_r: float):
    """0 inside `inner_r` of `(cx, cz)`, smoothly rising to 1 at `outer_r`, to keep structures/forts level."""
    d = np.hypot(lx - cx, lz - cz)
    t = np.clip((d - inner_r) / max(0.5, outer_r - inner_r), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mesa_height(x, z):
    # Meandering canyon river flowing north through Mesa toward Emerald Valley
    river_cx = -1.2 - 2.3 * np.sin(z * 0.19) - 0.06 * np.clip(z, 0.0, 80.0)
    dist = np.abs(x - river_cx)
    gorge = -1.65 * np.exp(-((dist / 2.3) ** 2.6))
    shelf = (
        0.95 * np.tanh((dist - 3.4) * 0.65)
        + 0.42 * np.sin(x * 0.16) * np.cos(z * 0.15)
        + 0.28 * np.sin(x * 0.07 + 0.6) * np.sin(z * 0.08)
    )
    raw = gorge + shelf
    return _smooth_terrace(raw, 0.42)


def _valley_height(x, z):
    vx, vz = VALLEY_CENTER
    lx = x - vx
    lz = z - vz
    river_cx = -1.0 - 2.4 * np.sin((lz + 2.0) * 0.20)
    dist = np.abs(lx - river_cx)
    river = -1.05 * np.exp(-((dist / 1.95) ** 2.2))
    # Damp hills inside the river channel so dry grass land-bridges never chop the river
    chan_mask = 1.0 - np.exp(-((dist / 2.75) ** 2.4))
    # Keep Pinewood Cabin (-5.4, -0.5), Bramwell's herb garden & compost (+27.5, -2.0),
    # and the inn's stone fish pond (-13.0, 0.0) on gentle, level clearings
    clear_mask = (
        _clearing_mask(lx, lz, -5.4, -0.5, 4.0, 9.0)
        * _clearing_mask(lx, lz, 27.5, -2.0, 6.5, 14.0)
        * _clearing_mask(lx, lz, -13.0, 0.0, 5.5, 11.5)
    )
    swells = (
        1.15 * np.sin(lx * 0.16 + 0.3) * np.cos(lz * 0.15)
        + 0.52 * np.sin(lx * 0.34 + 1.1) * np.sin(-lz * 0.30 - 0.5)
    ) * _clearing_mask(lx, lz, 27.5, -2.0, 5.0, 11.0)
    knolls = (
        _stylized_hill(lx, lz, -26.0, 10.0, 3.6, 11.0, 9.5, angle_deg=18.0, power=2.3)
        + _stylized_hill(lx, lz, -20.0, -20.0, 3.2, 10.5, 9.0, angle_deg=-15.0, power=2.2)
        + _stylized_hill(lx, lz, 10.0, -24.0, 4.1, 10.5, 11.5, angle_deg=12.0, power=2.3)
        + _stylized_hill(lx, lz, 32.0, -24.0, 3.4, 11.0, 9.5, angle_deg=-22.0, power=2.2)
        + _stylized_hill(lx, lz, -28.0, 26.0, 4.4, 13.0, 10.0, angle_deg=25.0, power=2.3)
        + _stylized_hill(lx, lz, 26.0, 22.0, 3.8, 11.0, 10.5, angle_deg=-10.0, power=2.2)
    ) * clear_mask
    hills = (swells + knolls) * chan_mask
    north_ridge = np.maximum(0.0, (lz - 12.0) * 0.26) * (0.65 + 0.55 * np.sin(lx * 0.22) ** 2)
    h = hills + river + north_ridge + 0.30
    # Prevent stray puddles in dry Valley woods far from the river channel
    dry_mask = np.clip((dist - 3.6) / 2.2, 0.0, 1.0)
    return h * (1.0 - dry_mask) + np.maximum(h, WATER_LEVEL_VALLEY + 0.08) * dry_mask


def _alpine_height(x, z):
    ax, az = ALPINE_CENTER
    lx = x - ax
    lz = z - az
    # Frozen glacial basin centered near local (-1.5, -1.5)
    lake_d2 = ((lx + 1.5) / 4.8) ** 2 + ((lz + 1.5) / 4.2) ** 2
    lake = -1.78 * np.exp(-lake_d2)
    # Keep glacial lake, dock, Frostglow Shrine, Halvar's cabin, and Star Sanctum terrace unobstructed
    clear_mask = (
        _clearing_mask(lx, lz, -1.5, -1.5, 6.2, 12.5)
        * _clearing_mask(lx, lz, -11.2, -4.2, 4.5, 10.0)
        * _clearing_mask(lx, lz, 3.2, 4.5, 3.2, 7.5)
        * _clearing_mask(lx, lz, 26.0, 24.0, 6.5, 14.0)
    )
    mounts = (
        _stylized_hill(lx, lz, -24.0, -14.0, 5.8, 11.5, 10.0, angle_deg=20.0, power=2.3)
        + _stylized_hill(lx, lz, -32.0, 14.0, 6.6, 11.5, 12.5, angle_deg=-18.0, power=2.3)
        + _stylized_hill(lx, lz, -4.0, 26.0, 6.2, 12.0, 10.0, angle_deg=12.0, power=2.4)
        + _stylized_hill(lx, lz, 6.0, -22.0, 4.8, 11.0, 9.5, angle_deg=-25.0, power=2.3)
        + _stylized_hill(lx, lz, 26.0, -6.0, 6.4, 11.5, 12.5, angle_deg=15.0, power=2.3)
        + _stylized_hill(lx, lz, 14.0, 8.0, 4.2, 8.5, 8.0, angle_deg=30.0, power=2.3)
    ) * clear_mask
    peaks = (
        (0.85 + 0.20 * clear_mask) * np.sin(lx * 0.19 - 0.4) * np.cos(lz * 0.18 - 0.5)
        + mounts
        + np.maximum(0.0, (lx - 5.0) * 0.24)
        + np.maximum(0.0, (lz - 5.0) * 0.22)
    )
    raw = peaks + lake + 0.68
    # Level a gentle alpine ridge terrace anchored just forward of Valor so the spire sits flush
    # while the rising northeastern snow ridge hugs its rear crevice tightly
    vx_l = x - 202.0
    vz_l = z - 113.5
    v_dist = np.sqrt(vx_l * vx_l + vz_l * vz_l)
    v_pad = np.clip((13.8 - v_dist) / 5.8, 0.0, 1.0)
    v_pad = v_pad * v_pad * (3.0 - 2.0 * v_pad)
    raw = raw * (1.0 - v_pad) + 19.90 * v_pad
    return _smooth_terrace(raw, 0.38)


def _taiga_height(x, z):
    """Snow-dusted boreal forest hills & walkable highland bluffs with a winding chilly creek."""
    tx, tz = TAIGA_CENTER
    lx = x - tx
    lz = z - tz
    creek_cx = 1.8 + 2.6 * np.sin((lz - 1.5) * 0.16)
    dist = np.abs(lx - creek_cx)
    creek = -1.18 * np.exp(-((dist / 1.85) ** 2.3))
    chan_mask = 1.0 - np.exp(-((dist / 2.65) ** 2.4))
    # Keep Kask Trapper's Lodge and Frostpine Watch (`taiga_ridge` at local +58, +2) level
    fort_mask = _clearing_mask(lx, lz, 58.0, 2.0, 15.0, 27.0)
    clear_mask = _clearing_mask(lx, lz, -7.5, -5.5, 4.5, 10.0) * fort_mask
    swells = (
        1.05 * np.sin(lx * 0.13 - 0.5) * np.cos(lz * 0.14 + 0.3)
        + 0.48 * np.cos(lx * 0.27 + 0.8) * np.sin(lz * 0.25 - 0.4)
    ) * fort_mask
    bluffs = (
        _stylized_hill(lx, lz, -24.0, 10.0, 4.4, 11.5, 10.5, angle_deg=18.0, power=2.3)
        + _stylized_hill(lx, lz, -22.0, -22.0, 4.2, 12.0, 10.0, angle_deg=-20.0, power=2.3)
        + _stylized_hill(lx, lz, 18.0, 6.0, 4.6, 10.5, 11.5, angle_deg=-12.0, power=2.3)
        + _stylized_hill(lx, lz, 20.0, -20.0, 4.0, 11.0, 10.0, angle_deg=24.0, power=2.2)
        + _stylized_hill(lx, lz, 24.0, 28.0, 5.2, 12.5, 11.0, angle_deg=10.0, power=2.3)
        + _stylized_hill(lx, lz, -16.0, 32.0, 4.5, 11.0, 9.5, angle_deg=-15.0, power=2.2)
    ) * clear_mask
    hills = (swells + bluffs) * chan_mask
    # Gentle northward rise toward Alpine Peaks
    alpine_slope = np.maximum(0.0, (lz - 14.0) * 0.08)
    h = hills + creek + alpine_slope + 0.42
    dry_mask = np.clip((dist - 3.4) / 2.2, 0.0, 1.0)
    return h * (1.0 - dry_mask) + np.maximum(h, WATER_LEVEL_TAIGA + 0.08) * dry_mask


def _prairie_height(x, z):
    """Wide, gently rolling Oregon-Trail golden grassland hills separating Mesa from the cooler biomes."""
    px, pz = PRAIRIE_CENTER
    lx = x - px
    lz = z - pz
    swells = (
        0.58 * np.sin(lx * 0.09 + 0.4) * np.cos(lz * 0.08 - 0.2)
        + 0.26 * np.sin(lx * 0.20 - 0.7) * np.sin(lz * 0.18 + 0.5)
    )
    px2, pz2 = PRAIRIE_POND_CENTER
    pond_d2 = ((x - px2) / 6.2) ** 2 + ((z - pz2) / 5.0) ** 2
    return swells + 0.24 - 1.65 * np.exp(-pond_d2)


def _dwarven_height(x, z):
    """Rugged granite mountain range SW of Red-Rock Mesa with walkable terraced peaks & mining spurs."""
    dx, dz = DWARVEN_CENTER
    lx = x - dx
    lz = z - dz
    r = np.hypot(lx, lz)
    # Cozy terraced mining hollow around the Minehead (-8.5, -3.5) and Deepforge (+9, +4),
    # framed closely by walkable granite mountain domes & spurs
    basin_flatten = 1.0 - 0.68 * np.exp(-((r / 12.5) ** 2))
    clear_mask = (
        _clearing_mask(lx, lz, -8.5, -3.5, 5.0, 11.0)
        * _clearing_mask(lx, lz, 9.0, 4.0, 4.5, 10.0)
    )
    ridges = (
        1.25 * np.sin(lx * 0.11 + 0.5) * np.cos(lz * 0.10 - 0.3)
        + 0.68 * np.cos(lx * 0.22 - 0.9) * np.sin(lz * 0.20 + 0.7)
    ) * basin_flatten
    mounts = (
        _stylized_hill(lx, lz, -2.0, 24.0, 6.4, 12.0, 10.5, angle_deg=15.0, power=2.4)
        + _stylized_hill(lx, lz, -26.0, 6.0, 6.8, 11.5, 12.5, angle_deg=-20.0, power=2.4)
        + _stylized_hill(lx, lz, 24.0, -8.0, 5.6, 11.0, 11.5, angle_deg=22.0, power=2.3)
        + _stylized_hill(lx, lz, 14.0, -26.0, 5.4, 11.0, 10.0, angle_deg=-14.0, power=2.3)
        + _stylized_hill(lx, lz, -12.0, -24.0, 4.6, 9.5, 9.5, angle_deg=10.0, power=2.3)
        + _stylized_hill(lx, lz, 24.0, 20.0, 5.8, 11.5, 10.5, angle_deg=-25.0, power=2.3)
    ) * clear_mask
    outer_crags = np.maximum(0.0, (r - 28.0) * 0.14) * (0.65 + 0.45 * np.sin(lx * 0.14 + lz * 0.12) ** 2)
    raw = ridges + mounts + outer_crags + 0.78
    return _smooth_terrace(raw, 0.44)


def _fen_height(x, z):
    """Flooded cypress swamp (Lantern Fen) with expansive dark bog pools, a deep submerged
    bell-shrine lagoon, and mossy cypress hummocks."""
    fx, fz = FEN_CENTER
    lx = x - fx
    lz = z - fz
    # Wide meandering central marsh lagoon + flooded Bell-Shrine basin (NW) + NW swamp arm to (-147, 159) + east/south pools
    chan = -1.12 * np.exp(-(((lx - 1.8 * np.sin(lz * 0.12)) / 5.8) ** 2))
    shrine_lagoon = -1.55 * np.exp(-(((lx + 14.0) / 11.0) ** 2 + ((lz - 14.0) / 10.0) ** 2))
    nw_swamp_arm = -1.45 * np.exp(-(((lx + 26.0) / 15.0) ** 2 + ((lz - 39.0) / 17.0) ** 2))
    east_pool = -0.95 * np.exp(-(((lx - 13.5) / 7.5) ** 2 + ((lz + 4.0) / 6.5) ** 2))
    south_pool = -0.85 * np.exp(-(((lx - 1.5) / 6.8) ** 2 + ((lz + 9.5) / 6.2) ** 2))
    # Gentle dry hummock lift near the fast-travel landing & Bog-Witch clearing (-155, 143)
    landing_lift = 0.62 * np.exp(-(((lx + 5.2) / 5.2) ** 2 + ((lz + 4.2) / 4.8) ** 2))
    witch_lift = 1.15 * np.exp(-(((lx + 37.0) / 6.4) ** 2 + ((lz - 29.0) / 6.4) ** 2))
    hummocks = (
        0.46 * np.sin(lx * 0.16 + 0.3) * np.cos(lz * 0.15 - 0.5)
        + 0.22 * np.cos(lx * 0.32 - lz * 0.27)
    )
    return chan + shrine_lagoon + nw_swamp_arm + east_pool + south_pool + landing_lift + witch_lift + hummocks + 0.20


def _badlands_height(x, z):
    """Arid fossilized badlands with stepped pale-stone mesas and steaming geyser basins."""
    bx, bz = BADLANDS_CENTER
    lx = x - bx
    lz = z - bz
    geyser_d2 = ((lx + 3.0) / 4.2) ** 2 + ((lz - 2.0) / 3.8) ** 2
    pool = -1.35 * np.exp(-geyser_d2)
    steppes = (
        0.95 * np.sin(lx * 0.13 - 0.4) * np.cos(lz * 0.12 + 0.6)
        + 0.42 * np.cos(lx * 0.28 + 0.3) * np.sin(lz * 0.26 - 0.2)
    )
    raw = steppes + pool + 0.62
    return _smooth_terrace(raw, 0.40)


def _coast_height(x, z):
    """Coral Cove: rolling sandy dunes & coastal headland hills sloping south into a turquoise bay."""
    cx, cz = COAST_CENTER
    lx = x - cx
    lz = z - cz
    # North side (+lz) is warm sandy beach; south side (-lz) slopes smoothly into the coastal bay!
    beach_slope = 0.88 * np.tanh((lz + 4.0) * 0.11)
    # Softly mask higher hills onto the dry back-beach & east/west headlands so the bay & lighthouse stay clear
    land_mask = 0.5 + 0.5 * np.tanh((lz + 0.5) * 0.18)
    headland_mask = np.clip((np.abs(lx) - 10.0) / 18.0, 0.0, 1.0)
    dunes = (
        0.58 * np.sin(lx * 0.11 + 0.5) * np.cos(lz * 0.10)
        + 0.34 * np.sin(lx * 0.23 - lz * 0.19)
        + 0.22 * np.cos(lx * 0.065 + lz * 0.08)
    )
    coastal_hills = (
        land_mask
        * (0.85 + 1.25 * headland_mask)
        * (0.55 + 0.45 * np.sin(lx * 0.085 - 0.6) * np.cos(lz * 0.09 + 0.3))
        * np.maximum(0.0, np.sin(lx * 0.13 + 0.9) * 0.65 + 0.55)
    )
    return beach_slope + dunes + coastal_hills + 0.18


def _hollow_height(x, z):
    """Mushroom Hollow: undulating twilight moorland hills dotted with giant glowing toadstools."""
    hx, hz = HOLLOW_CENTER
    lx = x - hx
    lz = z - hz
    swells = (
        0.82 * np.sin(lx * 0.12 - 0.2) * np.cos(lz * 0.12 + 0.4)
        + 0.38 * np.cos(lx * 0.24 + 0.9) * np.sin(lz * 0.22 - 0.6)
    )
    hx2, hz2 = HOLLOW_POND_CENTER
    pond_d2 = ((x - hx2) / 6.4) ** 2 + ((z - hz2) / 5.2) ** 2
    h = swells + 0.42 - 1.95 * np.exp(-pond_d2)
    dry_mask = np.clip((np.sqrt(pond_d2) - 1.45) / 0.55, 0.0, 1.0)
    return h * (1.0 - dry_mask) + np.maximum(h, WATER_LEVEL_HOLLOW + 0.08) * dry_mask


def _caldera_height(x, z):
    """Obsidian Caldera: stepped volcanic basalt buttes, walkable cinder mounds, and outer crater rim."""
    cx, cz = CALDERA_CENTER
    lx = x - cx
    lz = z - cz
    r = np.hypot(lx, lz)
    # Keep Shattered Keep (+14, -12) and the Emberforge (-4, -4) sitting cleanly on level basalt shelves
    clear_mask = (
        _clearing_mask(lx, lz, 14.0, -12.0, 8.5, 15.0)
        * _clearing_mask(lx, lz, -4.0, -4.0, 4.0, 9.0)
    )
    rim = np.maximum(0.0, (r - 22.0) * 0.18) * (0.72 + 0.38 * np.cos(lx * 0.16 - lz * 0.14) ** 2)
    basalt = (
        1.10 * np.sin(lx * 0.13 + 0.7) * np.cos(lz * 0.13 - 0.4)
        + 0.52 * np.cos(lx * 0.27 - 0.3) * np.sin(lz * 0.25 + 0.5)
    )
    buttes = (
        _stylized_hill(lx, lz, -20.0, 4.0, 6.0, 10.5, 11.0, angle_deg=18.0, power=2.5)
        + _stylized_hill(lx, lz, -4.0, 20.0, 5.8, 11.0, 10.0, angle_deg=-16.0, power=2.4)
        + _stylized_hill(lx, lz, 22.0, 14.0, 5.4, 11.5, 9.5, angle_deg=26.0, power=2.4)
        + _stylized_hill(lx, lz, -16.0, -20.0, 5.6, 10.5, 11.0, angle_deg=-22.0, power=2.5)
        + _stylized_hill(lx, lz, 0.0, -18.0, 3.8, 8.0, 7.5, angle_deg=12.0, power=2.3)
    ) * clear_mask
    raw = basalt + buttes + rim + 0.82
    return _smooth_terrace(raw, 0.46)


def _dark_forest_height(x, z):
    """Dark Forest: cozy rolling medieval woodland hills, mossy ridges & raised hideout knolls."""
    fx, fz = DARK_FOREST_CENTER
    lx = x - fx
    lz = z - fz
    # Keep Hideout (-46, 2), Royal Wagon Camp (+42, -4), Forsaken Chapel (-72, -12),
    # and Briarwatch Gate (`fen_causeway` at local -94, -20) clear and level
    clear_mask = (
        _clearing_mask(lx, lz, -46.0, 2.0, 5.0, 10.5)
        * _clearing_mask(lx, lz, 42.0, -4.0, 5.5, 11.0)
        * _clearing_mask(lx, lz, -72.0, -12.0, 6.5, 13.0)
        * _clearing_mask(lx, lz, -94.0, -20.0, 15.0, 27.0)
    )
    swells = (
        0.95 * np.sin(lx * 0.085 + 0.4) * np.cos(lz * 0.11 - 0.3)
        + 0.46 * np.cos(lx * 0.17 - lz * 0.13)
    ) * _clearing_mask(lx, lz, -94.0, -20.0, 11.0, 22.0) + 0.52
    woodland_hills = (
        _stylized_hill(lx, lz, -24.0, -8.0, 3.6, 11.0, 9.5, angle_deg=15.0, power=2.3)
        + _stylized_hill(lx, lz, -28.0, 16.0, 4.0, 12.5, 9.5, angle_deg=-18.0, power=2.3)
        + _stylized_hill(lx, lz, -68.0, 12.0, 4.2, 12.0, 9.5, angle_deg=12.0, power=2.3)
        + _stylized_hill(lx, lz, 22.0, 10.0, 3.8, 11.5, 9.5, angle_deg=-14.0, power=2.3)
        + _stylized_hill(lx, lz, 24.0, -14.0, 3.4, 10.5, 9.0, angle_deg=20.0, power=2.2)
        + _stylized_hill(lx, lz, 60.0, 8.0, 3.6, 11.5, 9.5, angle_deg=-10.0, power=2.2)
    ) * clear_mask
    # Prominent, flat-topped cozy hilltop perch for the Great Hollow Tree Fortress
    knoll = _stylized_hill(lx, lz, 0.0, 0.0, 1.35, 14.0, 11.5, power=2.6)
    return np.maximum(swells + woodland_hills + knoll, WATER_LEVEL_VALLEY + 0.10)


def _crownwatch_height(x, z):
    """Crownwatch Village: gently terraced cobbled medieval town plateau with soft highland hills around the edges."""
    cx, cz = CROWNWATCH_CENTER
    lx = x - cx
    lz = z - cz
    r = np.hypot(lx / 26.0, lz / 22.0)
    # Flat-ish village core so half-timbered houses & cobbled street sit cleanly, rising softly into perimeter hills
    outer = np.clip(r - 0.85, 0.0, 2.0)
    hills = 0.48 * outer * (0.65 + 0.35 * np.sin(lx * 0.10) * np.cos(lz * 0.11))
    return 0.55 + hills + 0.08 * np.sin(lx * 0.07 + lz * 0.06)


def _cinderstead_height(x, z):
    """Cinderstead: comet-struck ruined frontier town plateau with a central impact crater & sunken cistern."""
    cx, cz = CINDERSTEAD_CENTER
    lx = x - cx
    lz = z - cz
    r = np.hypot(lx, lz)
    # Elevated frontier town shelf (~7.8u) with subtle rubble undulation
    base = 7.80 + 0.12 * np.sin(lx * 0.11 + 0.3) * np.cos(lz * 0.13 - 0.4)
    # Central comet impact crater (dry bowl ~1.45u deep, upturned blast rim around r=9.5u)
    crater_bowl = -1.45 * np.exp(-((r / 7.2) ** 2))
    crater_rim = 0.42 * np.exp(-(((r - 9.6) / 2.6) ** 2))
    # Cracked Town Cistern / Millpond on the NW edge (dips below WATER_LEVEL_CINDERSTEAD = 6.05)
    cis_x, cis_z = CINDERSTEAD_CISTERN_CENTER
    cis_d2 = ((x - cis_x) / 6.9) ** 2 + ((z - cis_z) / 6.1) ** 2
    cistern = -2.65 * np.exp(-cis_d2)
    return base + crater_bowl + crater_rim + cistern


def _landform_height(x: np.ndarray | float, z: np.ndarray | float):
    """Raw biome landforms, before stray puddles are filled in."""
    wm, wv, wa, wt, wp, wd, wfen, wbad, wcoa, whol, wcal, wdf, wcw, wcin = biome_weights(x, z)
    raw = (
        wm * _mesa_height(x, z)
        + wv * _valley_height(x, z)
        + wa * _alpine_height(x, z)
        + wt * _taiga_height(x, z)
        + wp * _prairie_height(x, z)
        + wd * _dwarven_height(x, z)
        + wfen * _fen_height(x, z)
        + wbad * _badlands_height(x, z)
        + wcoa * _coast_height(x, z)
        + whol * _hollow_height(x, z)
        + wcal * _caldera_height(x, z)
        + wdf * _dark_forest_height(x, z)
        + wcw * _crownwatch_height(x, z)
        + wcin * _cinderstead_height(x, z)
    )
    # Cozy highland foothills filling out the open Prairie / Emerald Valley / Alpine Peaks borderland around (56, 106)
    raw = raw + (
        _stylized_hill(x, z, 46.0, 104.0, 4.2, 11.0, 10.0, angle_deg=18.0, power=2.3)
        + _stylized_hill(x, z, 68.0, 112.0, 5.0, 11.5, 10.5, angle_deg=-16.0, power=2.3)
        + _stylized_hill(x, z, 56.0, 126.0, 4.4, 12.0, 9.5, angle_deg=10.0, power=2.3)
        + _stylized_hill(x, z, 58.0, 90.0, 3.6, 11.5, 9.5, angle_deg=-22.0, power=2.2)
    )
    # Gently level a verdant meadow clearing for the Grand Merchant Faire between Crownwatch & Dark Forest
    fx, fz = FAIRE_CENTER
    fr = np.hypot((x - fx) / 22.0, (z - fz) / 16.0)
    f_blend = np.exp(-np.clip(fr, 0.0, 4.0) ** 3.2)
    leveled = raw * (1.0 - f_blend) + 0.62 * f_blend
    # Gently level the wooded clearing behind Crownwatch Village for Crownwatch Castle
    cas_x, cas_z = CASTLE_EXTERIOR_CENTER
    cas_r = np.hypot((x - cas_x) / 11.5, (z - cas_z) / 10.5)
    cas_blend = np.exp(-np.clip(cas_r, 0.0, 4.0) ** 3.2)
    leveled = leveled * (1.0 - cas_blend) + 0.74 * cas_blend
    # Smooth local mountain bench leveling pad for The Pinecrest Inn and its backyard station terrace
    tvx, tvz = TAVERN_EXTERIOR_CENTER
    tv_r = np.hypot((x - tvx) / 7.5, (z - tvz) / 6.5)
    tv_blend = np.exp(-np.clip(tv_r, 0.0, 4.0) ** 3.2)
    tv_back_r = np.hypot((x - tvx) / 10.5, (z - (tvz + 6.2)) / 6.2)
    tv_blend = np.maximum(tv_blend, np.exp(-np.clip(tv_back_r, 0.0, 4.0) ** 3.2))
    leveled = leveled * (1.0 - tv_blend) + 2.55 * tv_blend
    # Cut a level shelf into the mountainside for the dwarven frontier fort: flat under the walls and drawbridge,
    # then an even slope back up to the old ground
    fort = OUTPOST_SITE_BY_ID["dwarven_approach"]
    out = np.hypot(np.maximum(np.abs(x - fort.x) - 9.5, 0.0), np.maximum(np.abs(z - fort.z) - 11.5, 0.0))
    t = np.clip(out / 11.0, 0.0, 1.0)
    shelf = 1.0 - t * t * (3.0 - 2.0 * t)
    leveled = leveled * (1.0 - shelf) + 3.55 * shelf
    # Raise a dry, level plot out of the western fen for Gallowmere Cemetery
    grave_blend = cemetery_blend(x, z)
    return leveled * (1.0 - grave_blend) + CEMETERY_GROUND_Y * grave_blend


# Ground that dips just under the water table leaves tiny "seeping" puddles that look like
# glitches. Any body of water smaller than this is filled in; intended pools are 40+ sq units.
PUDDLE_MAX_AREA: float = 25.0
_WET_DEPTH: float = 0.03  # matches the water mesh's wet-cell test
_PUDDLE_FILL_FREEBOARD: float = 0.06
_PUDDLE_STEP: float = 0.5
_PUDDLE_MIN: float = -234.0
_PUDDLE_N: int = 937  # covers -234..234 at _PUDDLE_STEP
_PUDDLE_MARGIN: int = 2  # cells of shore filled around each puddle
_PUDDLE_MASK_CACHE: np.ndarray | None = None


def _get_puddle_mask() -> np.ndarray:
    """Lazily flood-fill the world's water once and mark the bodies too small to be intentional."""
    global _PUDDLE_MASK_CACHE
    if _PUDDLE_MASK_CACHE is None:
        axis = _PUDDLE_MIN + np.arange(_PUDDLE_N, dtype=np.float32) * _PUDDLE_STEP
        X, Z = np.meshgrid(axis, axis)
        wet = (sample_water_level(X, Z) - _landform_height(X, Z)) > _WET_DEPTH
        unseen = set(np.flatnonzero(wet).tolist())
        max_cells = PUDDLE_MAX_AREA / (_PUDDLE_STEP * _PUDDLE_STEP)
        n = _PUDDLE_N
        neighbours = (-n - 1, -n, -n + 1, -1, 1, n - 1, n, n + 1)
        small: list[int] = []
        while unseen:
            body = [unseen.pop()]
            for cell in body:  # grows while iterating (breadth-first)
                for off in neighbours:
                    nxt = cell + off
                    if nxt in unseen:
                        unseen.remove(nxt)
                        body.append(nxt)
            if len(body) < max_cells:
                small.extend(body)
        mask = np.zeros((n, n), dtype=bool)
        m = _PUDDLE_MARGIN
        for cell in small:
            j, i = divmod(cell, n)
            mask[max(0, j - m) : j + m + 1, max(0, i - m) : i + m + 1] = True
        # Never let a puddle's margin nibble the shore of a real body of water beside it
        real_water = wet.copy()
        real_water.flat[small] = False
        _PUDDLE_MASK_CACHE = mask & ~real_water
    return _PUDDLE_MASK_CACHE


def sample_terrain_height(x: np.ndarray | float, z: np.ndarray | float):
    """Vectorized continuous terrain elevation across all 14 connected biomes and borderlands."""
    if farshore.is_far(x):
        return farshore.terrain_height(x, z)
    h = _landform_height(x, z)
    mask = _get_puddle_mask()
    ix = np.clip(np.rint((np.asarray(x) - _PUDDLE_MIN) / _PUDDLE_STEP), 0, _PUDDLE_N - 1).astype(np.intp)
    iz = np.clip(np.rint((np.asarray(z) - _PUDDLE_MIN) / _PUDDLE_STEP), 0, _PUDDLE_N - 1).astype(np.intp)
    fill = mask[iz, ix]
    if not np.any(fill):
        return h
    return np.where(fill, np.maximum(h, sample_water_level(x, z) + _PUDDLE_FILL_FREEBOARD), h)[()]


def sample_water_level(x: np.ndarray | float, z: np.ndarray | float):
    if farshore.is_far(x):
        return farshore.water_level(x, z)
    wm, wv, wa, wt, wp, wd, wfen, wbad, wcoa, whol, wcal, wdf, wcw, wcin = biome_weights(x, z)
    return (
        wm * WATER_LEVEL_MESA
        + wv * WATER_LEVEL_VALLEY
        + wa * WATER_LEVEL_ALPINE
        + wt * WATER_LEVEL_TAIGA
        + wp * WATER_LEVEL_PRAIRIE
        + wd * WATER_LEVEL_DWARVEN
        + wfen * WATER_LEVEL_FEN
        + wbad * WATER_LEVEL_BADLANDS
        + wcoa * WATER_LEVEL_COAST
        + whol * WATER_LEVEL_HOLLOW
        + wcal * WATER_LEVEL_CALDERA
        + wdf * WATER_LEVEL_DARK_FOREST
        + wcw * WATER_LEVEL_CROWNWATCH
        + wcin * WATER_LEVEL_CINDERSTEAD
    )


_GRID_N: int = 512
_GRID_MIN: float = -234.0
_GRID_MAX: float = 234.0
_GRID_SPAN: float = _GRID_MAX - _GRID_MIN
_GRID_INV_STEP: float = (_GRID_N - 1) / _GRID_SPAN
_GROUND_GRID_CACHE: tuple[np.ndarray, np.ndarray] | None = None


def _get_ground_grids() -> tuple[np.ndarray, np.ndarray]:
    """Lazily precompute a 512x512 float32 (terrain_y, water_y) grid once for O(1) bilinear lookups."""
    global _GROUND_GRID_CACHE
    if _GROUND_GRID_CACHE is None:
        xs = np.linspace(_GRID_MIN, _GRID_MAX, _GRID_N, dtype=np.float32)
        zs = np.linspace(_GRID_MIN, _GRID_MAX, _GRID_N, dtype=np.float32)
        X, Z = np.meshgrid(xs, zs)
        ty_grid = np.asarray(sample_terrain_height(X, Z), dtype=np.float32)
        wy_grid = np.asarray(sample_water_level(X, Z), dtype=np.float32)
        _GROUND_GRID_CACHE = (ty_grid, wy_grid)
    return _GROUND_GRID_CACHE


def sample_ground_fast(x: float, z: float) -> tuple[float, float]:
    """O(1) bilinear lookup of (terrain_y, water_y) from the cached 512x512 heightfield grid."""
    if x > farshore.SPLIT_X:
        return farshore.ground_fast(x, z)
    if x <= _GRID_MIN or x >= _GRID_MAX or z <= _GRID_MIN or z >= _GRID_MAX:
        return float(sample_terrain_height(x, z)), float(sample_water_level(x, z))
    ty_g, wy_g = _get_ground_grids()
    fx = (x - _GRID_MIN) * _GRID_INV_STEP
    fz = (z - _GRID_MIN) * _GRID_INV_STEP
    ix = int(fx)
    iz = int(fz)
    tx = fx - ix
    tz = fz - iz
    ix1 = ix + 1
    iz1 = iz + 1
    omx = 1.0 - tx
    omz = 1.0 - tz
    ty = (
        float(ty_g[iz, ix]) * omx * omz
        + float(ty_g[iz, ix1]) * tx * omz
        + float(ty_g[iz1, ix]) * omx * tz
        + float(ty_g[iz1, ix1]) * tx * tz
    )
    wy = (
        float(wy_g[iz, ix]) * omx * omz
        + float(wy_g[iz, ix1]) * tx * omz
        + float(wy_g[iz1, ix]) * omx * tz
        + float(wy_g[iz1, ix1]) * tx * tz
    )
    return ty, wy


OVERWORLD_LOCKED_CHEST_CHANCE: float = 0.18
OVERWORLD_LOCKED_CHEST_SPOTS: tuple[tuple[str, float, float, float], ...] = (
    ("mesa_overlook", MESA_CENTER[0] - 24.0, MESA_CENTER[1] + 18.5, 135.0),
    ("prairie_ridge", PRAIRIE_CENTER[0] + 19.5, PRAIRIE_CENTER[1] - 16.0, -45.0),
    ("valley_glade", VALLEY_CENTER[0] + 24.0, VALLEY_CENTER[1] - 18.0, -120.0),
    ("alpine_ledge", ALPINE_CENTER[0] - 26.0, ALPINE_CENTER[1] - 19.0, 40.0),
    ("taiga_clearing", TAIGA_CENTER[0] - 22.0, TAIGA_CENTER[1] + 21.0, 155.0),
    ("dwarven_spur", DWARVEN_CENTER[0] + 23.0, DWARVEN_CENTER[1] + 19.0, -135.0),
    ("fen_knoll", FEN_CENTER[0] + 24.0, FEN_CENTER[1] - 22.0, -35.0),
    ("badlands_wash", BADLANDS_CENTER[0] + 22.0, BADLANDS_CENTER[1] - 18.0, 65.0),
    ("coast_bluff", COAST_CENTER[0] - 24.0, COAST_CENTER[1] + 22.0, 145.0),
    ("hollow_nook", HOLLOW_CENTER[0] - 21.0, HOLLOW_CENTER[1] + 19.5, 125.0),
    ("caldera_shelf", CALDERA_CENTER[0] + 25.0, CALDERA_CENTER[1] + 21.0, -140.0),
    ("woodland_hollow", DARK_FOREST_CENTER[0] + 22.0, DARK_FOREST_CENTER[1] - 24.0, 20.0),
)


class WorldData:
    """Engine-independent collision, bridge, and landmark database for the expansive world."""

    def __init__(self, seed: int | None = None) -> None:
        self.seed: int | None = seed
        self._locked_chest_rng = random.Random(seed)
        self.bridges: list[BridgeDeck] = []
        self._bridge_grid: dict[tuple[int, int], list[BridgeDeck]] = {}
        self._bridge_grid_len: int = 0
        self.colliders: list[CircleCollider] = []
        self._col_grid: dict[tuple[int, int], list[CircleCollider]] = {}
        self.cinder_infirmary: Callable[[float, float], bool] | None = None
        self.box_colliders: list[BoxCollider] = []
        self._box_grid: dict[tuple[int, int], list[BoxCollider]] = {}
        self.landmarks: list[Landmark] = []
        self.campfires: list[tuple[float, float, float]] = []
        self.explorer_campfires: list[tuple[float, float, float]] = []
        self.shrine_lights: list[tuple[float, float, float, tuple[float, float, float]]] = []
        self.ore_deposits: list[OreDeposit] = []
        self.herb_nodes: list[HerbNode] = []
        self.monsters: list[Monster] = []
        self._register_layout()
        self._register_farshore()
        self._register_dungeon_exterior_footprints()
        self._rebuild_collider_grid()
        self._populate_sporadic_locked_chests()
        self._register_fort_fields()

    def _register_fort_fields(self) -> None:
        """The wood and the ore field either side of every frontier fort, with solid trunks and rocks."""
        from world.fort_fields import field_layout

        def level(x: float, z: float) -> bool:
            ys = [self.sample_ground(x + dx, z + dz) for dx, dz in ((0.0, 0.0), (0.9, 0.0), (-0.9, 0.0), (0.0, 0.9), (0.0, -0.9))]
            return not any(wet for _y, wet in ys) and max(y for y, _w in ys) - min(y for y, _w in ys) < 1.1

        # Everything is placed before any of it turns solid, so the fields only avoid what was already there
        self.fort_fields = {
            s.site_id: field_layout(s, lambda x, z, r: self.is_clear(x, z, r) and level(x, z)) for s in OUTPOST_SITES
        }
        for site in OUTPOST_SITES:
            for item in self.fort_fields[site.site_id]:
                if item.radius > 0.0:
                    self.add_collider(*local_to_world(site, item.x, item.z), item.radius)

    def _register_farshore(self) -> None:
        """The jetty, the boats, Orlan and the dragons of the expansion region."""
        from assets.npcs.townsfolk import make_farshore_residents, make_hearthwind_residents

        self.bridges.append(
            BridgeDeck(
                farshore.JETTY_X, farshore.JETTY_Z, half_x=farshore.JETTY_HALF_X, half_z=farshore.JETTY_HALF_Z,
                base_y=farshore.JETTY_Y, curve_amp=0.0,
            )
        )
        pier_x, pier_z = local_to_world(STRONGHOLD_BY_ID["hs_harbour"].site, PIER[0], PIER[1])
        self.bridges.append(
            BridgeDeck(pier_x, pier_z, half_x=PIER[3], half_z=PIER[2], base_y=farshore.STRONGHOLD_PADS["hs_harbour"][2], curve_amp=0.0)
        )
        for npc in (*make_farshore_residents(sample_terrain_height), *make_hearthwind_residents(sample_terrain_height)):
            self.overworld_npcs.append(npc)
            self.colliders.append(CircleCollider(npc.x, npc.z, 0.38))
        for x, z, _yaw in (farshore.FAR_BOAT, farshore.COVE_BOAT):
            self.colliders.append(CircleCollider(x, z, 1.5))
        self._register_hearthwind_camp()
        for idx, (x, z, facing) in enumerate(farshore.DRAGON_SPAWNS):
            self.monsters.append(
                spawn_monster(
                    species_id="green_dragon",
                    monster_id=f"farshore_green_dragon_{idx + 1}",
                    x=x,
                    z=z,
                    y=float(sample_terrain_height(x, z)),
                    facing_deg=facing,
                    seed=6100 + idx * 17,
                )
            )
        for idx, (species, x, z, facing) in enumerate(farshore.WILDLIFE_SPAWNS):
            self.monsters.append(
                spawn_monster(
                    species_id=species,
                    monster_id=f"farshore_{species}_{idx + 1}",
                    x=x,
                    z=z,
                    y=float(sample_terrain_height(x, z)),
                    temperament="passive" if species == "ironhorn" else "aggressive",
                    facing_deg=facing,
                    seed=6300 + idx * 17,
                )
            )
        for idx, (species, x, z, facing) in enumerate(farshore.JUNGLE_SPAWNS):
            self.monsters.append(
                spawn_monster(
                    species_id=species,
                    monster_id=f"farshore_{species}_{idx + 1}",
                    x=x,
                    z=z,
                    y=float(sample_terrain_height(x, z)),
                    temperament="passive" if species == "thornback" else "aggressive",
                    facing_deg=facing,
                    seed=6600 + idx * 17,
                )
            )
        self._register_drowning_flats()
        for tx, tz, tscale, _tyaw in farshore.JUNGLE_TREES:
            self.colliders.append(CircleCollider(tx, tz, 0.72 * tscale))
        for kind, sx, sz, sk, syaw in farshore.SCENERY:
            if kind == "jungle_palm":
                self.colliders.append(CircleCollider(sx, sz, 0.34 * sk))
            elif kind == "tree_fern":
                self.colliders.append(CircleCollider(sx, sz, 0.28 * sk))
            elif kind == "mossy_log":
                self.box_colliders.append(BoxCollider(sx, sz, 0.42 * sk, 2.15 * sk, rot_deg=syaw))
        for mon in self.monsters:
            if farshore.is_far(mon.x):
                mon.drink_spot = farshore.drink_spot(mon.x, mon.z)

    def _register_drowning_flats(self) -> None:
        """The tidal basin's hunters, and the wrecks whose decks can only be stepped onto from high water."""
        flats = farshore.flats
        for idx, (species, x, z, facing) in enumerate(farshore.FLATS_SPAWNS):
            self.monsters.append(
                spawn_monster(
                    species_id=species,
                    monster_id=f"farshore_{species}_{idx + 1}",
                    x=x,
                    z=z,
                    y=float(sample_terrain_height(x, z)),
                    facing_deg=facing,
                    seed=6900 + idx * 17,
                )
            )
        half_w, half_l = flats.DECK_HALF
        for idx, (x, z, yaw) in enumerate(farshore.WRECKS):
            self.bridges.append(
                BridgeDeck(x, z, half_x=half_w, half_z=half_l, base_y=flats.DECK_Y, curve_amp=0.0, rot_deg=yaw)
            )
            aft = math.radians(yaw)
            self.monsters.append(
                spawn_monster(
                    species_id="loot_chest",
                    monster_id=f"farshore_wreck_chest_{idx + 1}",
                    x=x - math.sin(aft) * (half_l - 1.3),
                    z=z - math.cos(aft) * (half_l - 1.3),
                    y=flats.DECK_Y,
                    temperament="passive",
                    facing_deg=yaw,
                    seed=7400 + idx * 31,
                    is_locked=True,
                    trap=DEFAULT_LOCKED_CHEST_TRAP,
                )
            )
        px, pz = farshore.FLATS_LANDMARK_POS
        self.landmarks.append(Landmark("tidemothers_pit", "The Tidemother's Pit", "flats", px, pz, flats.PIT[2] + 3.0))

    def _register_hearthwind_camp(self) -> None:
        """The clans' yurts, fire, landmarks, and the Far Shore's ore and herb nodes."""
        cx, cz = farshore.CAMP_CENTER
        for x, z, r, _yaw in farshore.YURTS:
            self.colliders.append(CircleCollider(x, z, r + 0.1))
        fx, fz = farshore.CAMP_FIRE
        self.campfires.append((fx, float(sample_terrain_height(fx, fz)), fz))
        self.colliders.append(CircleCollider(fx, fz, 0.9))
        self.landmarks.append(Landmark("hearthwind_camp", "Hearthwind Camp", "savannah", cx, cz, farshore.CAMP_RADIUS))
        jx, jz = farshore.JUNGLE_LANDMARK_POS
        self.landmarks.append(Landmark("primeval_jungle", "Mist Lagoon", "jungle", jx, jz, 18.0))
        for dep_id, dep_type, x, z, scale, rot in farshore.ORE_NODES:
            y = float(sample_terrain_height(x, z))
            self.ore_deposits.append(
                OreDeposit(id=dep_id, deposit_type=dep_type, biome=farshore.biome_at(x, z), x=x, y=y, z=z, scale=scale, rot_deg=rot)
            )
            self.colliders.append(CircleCollider(x, z, 0.82 * scale))
        for node_id, herb_id, x, z, scale, rot in farshore.HERB_NODES:
            y = float(sample_terrain_height(x, z))
            self.herb_nodes.append(
                HerbNode(id=node_id, herb_id=herb_id, biome=farshore.biome_at(x, z), x=x, y=y, z=z, scale=scale, rot_deg=rot)
            )

    def _register_dungeon_exterior_footprints(self) -> None:
        """Make every shared tomb/dungeon exterior's doorframe, pillars & flanking masonry solid,
        and register its low approach stairs/aprons/boardwalks as walkable decks.

        Footprints and walkable decks come straight from the `world.tomb_exteriors` builders (the
        same ones the overworld scene and wiki render), placed with the scene's pivot `(x, y, z, rot_y)`.
        """
        from world.tomb_exteriors import (
            emit_astral_realm_exterior,
            emit_echoing_caverns_exterior,
            emit_forsaken_chapel_exterior,
            emit_ossuary_exterior,
            emit_shattered_keep_exterior,
            emit_smugglers_grotto_exterior,
            emit_sun_tomb_exterior,
            emit_valor_exterior,
            exterior_solid_footprints,
            exterior_walkable_surfaces,
        )

        # (emit, kwargs, center, rot_y, (sample_dx, sample_dz, y_offset)) matching `overworld_scene.py` pivots
        specs = (
            (emit_sun_tomb_exterior, {"include_flames": False}, TOMB_EXTERIOR_CENTER, 0.0, (0.0, -1.8, -0.12)),
            (emit_echoing_caverns_exterior, {}, CAVERNS_EXTERIOR_CENTER, CAVERNS_EXTERIOR_ROT, (0.0, 0.0, 0.0)),
            (emit_ossuary_exterior, {}, OSSUARY_EXTERIOR_CENTER, 0.0, (0.0, 2.0, -0.15)),
            (emit_shattered_keep_exterior, {}, KEEP_EXTERIOR_CENTER, 0.0, (0.0, 2.0, -0.15)),
            (emit_smugglers_grotto_exterior, {}, GROTTO_EXTERIOR_CENTER, GROTTO_EXTERIOR_ROT, (3.2, 0.0, -0.10)),
            (emit_astral_realm_exterior, {"include_dynamic": False}, ASTRAL_PORTAL_CENTER, 0.0, (0.0, 0.0, -0.08)),
            (emit_forsaken_chapel_exterior, {}, CHAPEL_EXTERIOR_CENTER, 0.0, (0.0, 0.0, 0.0)),
            (emit_valor_exterior, {}, VALOR_EXTERIOR_CENTER, VALOR_EXTERIOR_ROT, (0.0, 0.0, 0.0)),
        )
        for emit, kwargs, (px, pz), piv_rot, (sdx, sdz, y_off) in specs:
            r = math.radians(piv_rot)
            s, c = math.sin(r), math.cos(r)
            for lx, lz, hx, hz, rot in exterior_solid_footprints(emit, **kwargs):
                self.add_box_collider(
                    px + lx * c + lz * s,
                    pz - lx * s + lz * c,
                    hx + DOORWAY_STANDOFF,
                    hz + DOORWAY_STANDOFF,
                    piv_rot + rot,
                )
            piv_y = float(sample_terrain_height(px + sdx, pz + sdz)) + y_off
            for lx, lz, hx, hz, y_top, rot in exterior_walkable_surfaces(emit, **kwargs):
                self.bridges.append(
                    BridgeDeck(
                        px + lx * c + lz * s,
                        pz - lx * s + lz * c,
                        half_x=hx,
                        half_z=hz,
                        base_y=piv_y + y_top,
                        curve_amp=0.0,
                        rot_deg=piv_rot + rot,
                    )
                )

    def _populate_sporadic_locked_chests(self) -> None:
        """Uncommonly spawn locked, trapped chests at secluded dry-land spots in the overworld."""
        rng = self._locked_chest_rng
        for idx, (tag, base_x, base_z, base_yaw) in enumerate(OVERWORLD_LOCKED_CHEST_SPOTS):
            if rng.random() >= OVERWORLD_LOCKED_CHEST_CHANCE:
                continue
            placed = False
            for attempt in range(8):
                jx = 0.0 if attempt == 0 else rng.uniform(-4.5, 4.5)
                jz = 0.0 if attempt == 0 else rng.uniform(-4.5, 4.5)
                cx = round(base_x + jx, 2)
                cz = round(base_z + jz, 2)
                gy, in_water = self.sample_ground(cx, cz)
                if in_water:
                    continue
                rx, rz = self.resolve_collisions(cx, cz, player_radius=0.95)
                if math.hypot(rx - cx, rz - cz) > 0.03:
                    continue
                if any((cx - m.x) ** 2 + (cz - m.z) ** 2 < 3.0 ** 2 for m in self.monsters):
                    continue
                if any((cx - fx) ** 2 + (cz - fz) ** 2 < 3.2 ** 2 for fx, _, fz in self.campfires):
                    continue
                yaw = round(base_yaw + rng.uniform(-25.0, 25.0), 1)
                self.monsters.append(
                    spawn_monster(
                        species_id="loot_chest",
                        monster_id=f"overworld_locked_chest_{tag}",
                        x=cx,
                        z=cz,
                        y=float(gy),
                        temperament="passive",
                        facing_deg=yaw,
                        seed=2700 + idx * 31,
                        is_locked=True,
                        trap=DEFAULT_LOCKED_CHEST_TRAP,
                    )
                )
                placed = True
                break
            _ = placed

    def _register_layout(self) -> None:
        """Declare each biome's landmarks, campfires, bridges, colliders and gathering sites."""
        # 1. RED-ROCK MESA CANYON (South-Central: around (0, 2))
        bz = 3.6
        bx = -1.2 - 2.3 * math.sin(bz * 0.19) - 0.06 * bz
        bridge_y = WATER_LEVEL_MESA + 0.54
        self.bridges.append(BridgeDeck(bx, bz, half_x=2.4, half_z=0.78, base_y=bridge_y + 0.06, curve_amp=-0.16))

        # Giant Sandstone Arch (z = 12.0)
        for pier_x, pier_z in arch_pier_world_positions():
            self.colliders.append(CircleCollider(pier_x, pier_z, 0.78))

        # Mesa Outpost Campfire
        fy = float(sample_terrain_height(6.4, 2.0))
        self.campfires.append((6.4, fy, 2.0))
        self.colliders.append(CircleCollider(6.4, 2.0, 0.55))

        # Sunken Sun Tomb (Indiana Jones-styled carved sandstone temple in Red-Rock Mesa!)
        tx, tz = TOMB_EXTERIOR_CENTER
        ty = float(sample_terrain_height(tx, tz))
        self.colliders.append(CircleCollider(tx - 2.6, tz - 1.2, 1.15))
        self.colliders.append(CircleCollider(tx + 2.6, tz - 1.2, 1.15))
        self.colliders.append(CircleCollider(tx, tz + 1.8, 3.2))
        # Solid carved-cliff body behind the facade so the doorway frame can't be walked into/around
        self.add_box_collider(tx, tz + 1.795, 5.5, 3.06, 0.0)
        self.shrine_lights.append((tx - 2.2, ty + 2.4, tz - 2.2, (1.0, 0.62, 0.20)))
        self.shrine_lights.append((tx + 2.2, ty + 2.4, tz - 2.2, (1.0, 0.62, 0.20)))
        self.landmarks.append(Landmark("sun_tomb", "Sunken Sun Tomb", "mesa", tx, tz - 2.2, 4.8, kind="tomb"))

        # Borderland Waypost 1: Red-Rock Foothills Pass (midway Mesa -> Emerald Valley!)
        c1y = float(sample_terrain_height(-3.0, 42.0))
        self.campfires.append((-3.0, c1y, 42.0))
        self.colliders.append(CircleCollider(-3.0, 42.0, 0.55))

        # Borderland Waypost 2: Timberline Overlook (midway Mesa -> Alpine Peaks!)
        c2y = float(sample_terrain_height(42.0, 28.0))
        self.campfires.append((42.0, c2y, 28.0))
        self.colliders.append(CircleCollider(42.0, 28.0, 0.55))

        # 2. EMERALD PINE VALLEY (Far North: around (-6, 82))
        vx, vz = VALLEY_CENTER
        vbz = vz - 1.5  # 80.5
        vbx = vx - 1.0 - 2.4 * math.sin(((vbz - vz) + 2.0) * 0.20)
        vby = WATER_LEVEL_VALLEY + 0.36
        self.bridges.append(BridgeDeck(vbx, vbz, half_x=2.0, half_z=0.78, base_y=vby + 0.06, curve_amp=0.24))

        # Pinewood Cabin + Glade Campfire
        self.colliders.append(CircleCollider(vx - 5.4, vz - 0.5, 1.40))
        vfy = float(sample_terrain_height(vx - 3.0, vz - 2.6))
        self.campfires.append((vx - 3.0, vfy, vz - 2.6))
        self.colliders.append(CircleCollider(vx - 3.0, vz - 2.6, 0.55))

        add_fence_colliders(self)  # Bramwell's fenced herb bed beside the inn
        self.add_box_collider(*POND_CENTER, POND_HALF_X, POND_HALF_Z)  # the inn's stone fish pond

        # The Pinecrest Inn (two-story timber-framed traveler's tavern around (-1.8, +139))
        tvx, tvz = TAVERN_EXTERIOR_CENTER
        tvy = float(sample_terrain_height(tvx, tvz))
        self.colliders.append(CircleCollider(tvx - 2.2, tvz + 0.2, 2.35))
        self.colliders.append(CircleCollider(tvx + 2.2, tvz + 0.2, 2.35))
        self.colliders.append(CircleCollider(tvx, tvz + 0.6, 2.55))
        # Full inn footprint (8.2 x 6.2 plinth) so all four corners are solid; front porch stays walkable
        self.add_box_collider(tvx, tvz, 4.15, 3.12, 0.0)
        # Walkable front porch deck (top = tvy + 0.40) and its entry step (top = tvy + 0.17), matching
        # `_add_tavern_exterior`, so the player climbs onto the porch instead of sinking knee-deep into it
        # at the door. Porch listed first so it wins where the two footprints overlap.
        self.bridges.append(BridgeDeck(tvx, tvz - 3.35, half_x=2.3, half_z=0.775, base_y=tvy + 0.40, curve_amp=0.0))
        self.bridges.append(BridgeDeck(tvx, tvz - 4.22, half_x=1.3, half_z=0.275, base_y=tvy + 0.17, curve_amp=0.0))
        # Covered-porch support posts framing the front door (0.18 square timbers at z - 3.96)
        for post_x in (-2.05, -1.05, 1.05, 2.05):
            self.colliders.append(CircleCollider(tvx + post_x, tvz - 3.96, 0.09 + DOORWAY_STANDOFF))
        self.shrine_lights.append((tvx - 1.55, tvy + 2.15, tvz - 3.35, (1.0, 0.68, 0.26)))
        self.shrine_lights.append((tvx + 1.55, tvy + 2.15, tvz - 3.35, (1.0, 0.68, 0.26)))
        self.landmarks.append(Landmark("valley_tavern", "The Pinecrest Inn", "valley", tvx, tvz - 2.6, 6.2, kind="building"))

        # 3. ALPINE SNOW PEAKS (Far East-NE: around (82, 54))
        ax, az = ALPINE_CENTER
        dock_y = WATER_LEVEL_ALPINE + 0.16
        self.bridges.append(BridgeDeck(ax - 4.4, az - 1.5, half_x=1.45, half_z=0.68, base_y=dock_y + 0.06, curve_amp=0.0))

        # Frostglow Shrine
        shx, shz = ax + 3.2, az + 4.5
        shy = float(sample_terrain_height(shx, shz))
        self.colliders.append(CircleCollider(shx, shz, 0.90))
        self.shrine_lights.append((shx, shy + 1.5, shz, (0.35, 0.95, 1.0)))

        # Hermit Ice-Fisher's Cabin (Old Halvar) + Permanent Warming Campfire
        hcx, hcz = HERMIT_CABIN_CENTER
        self.add_box_collider(hcx, hcz, 1.30, 1.14, 0.0)
        hcf_x, hcf_z = ax - 8.2, az - 3.6
        hcf_y = float(sample_terrain_height(hcf_x, hcf_z))
        self.campfires.append((hcf_x, hcf_y, hcf_z))
        self.colliders.append(CircleCollider(hcf_x, hcf_z, 0.62))
        self.colliders.append(CircleCollider(107.0, 101.0, 0.52))  # Old Halvar personal space
        self.landmarks.append(Landmark("alpine_hermit_cabin", "Halvar's Ice-Fishing Cabin", "alpine", hcx + 1.0, hcz, 5.5, kind="building"))

        # The Star Sanctum (High-Ridge Alpine Observatory Tower, rotated -35 deg)
        ssx, ssz = STAR_SANCTUM_CENTER
        ssy = float(sample_terrain_height(ssx, ssz))
        self.add_box_collider(ssx, ssz, 1.72, 1.72, -35.0)
        # Walkable front (-Z local, rotated -35 deg into SE world) granite observatory approach stairs & terrace
        ss_piv_y = ssy - 0.12
        ss_rad = math.radians(-35.0)
        self.bridges.append(BridgeDeck(ssx, ssz, half_x=2.35, half_z=2.35, base_y=ss_piv_y + 0.64, curve_amp=0.0, rot_deg=-35.0))
        for lz_s, hx_s, y_s in ((-2.54, 0.92, ss_piv_y + 0.60), (-2.88, 1.02, ss_piv_y + 0.43)):
            self.bridges.append(
                BridgeDeck(
                    ssx + lz_s * math.sin(ss_rad),
                    ssz + lz_s * math.cos(ss_rad),
                    half_x=hx_s,
                    half_z=0.24,
                    base_y=y_s,
                    curve_amp=0.0,
                    rot_deg=-35.0,
                )
            )
        self.colliders.append(CircleCollider(148.0, 131.0, 0.52))  # Astrid personal space
        self.shrine_lights.append((ssx, ssy + 5.2, ssz, (1.0, 0.86, 0.48)))
        self.landmarks.append(Landmark("star_sanctum", "The Star Sanctum", "alpine", ssx, ssz, 6.8, kind="building"))

        # 3b. BOREAL TAIGA (Far SE, extending gradually South from Alpine Peaks around (86, -34))
        tx, tz = TAIGA_CENTER
        t_creek_x = tx + 1.8 + 2.6 * math.sin(-1.5 * 0.16)
        t_bridge_y = WATER_LEVEL_TAIGA + 0.44
        self.bridges.append(BridgeDeck(t_creek_x, tz, half_x=2.3, half_z=0.72, base_y=t_bridge_y + 0.05, curve_amp=0.14))

        # Boreal Trapper's Camp (log cabin + warm campfire)
        tlx, tlz = tx - 7.5, tz - 5.5
        self.add_box_collider(tlx, tlz, 1.30, 1.14, 0.0)
        tcf_x, tcf_z = tlx + 2.8, tlz + 1.6
        tcf_y = float(sample_terrain_height(tcf_x, tcf_z))
        self.campfires.append((tcf_x, tcf_y, tcf_z))
        self.colliders.append(CircleCollider(tcf_x, tcf_z, 0.62))

        # 3c. GOLDEN PRAIRIE (Oregon-Trail wildflower grassland separating Mesa from Valley/Alpine/Taiga)
        prx, prz = PRAIRIE_CENTER
        self.colliders.append(CircleCollider(prx + 2.5, prz + 2.0, 1.55))
        pcf_x, pcf_z = prx - 1.2, prz + 0.4
        pcf_y = float(sample_terrain_height(pcf_x, pcf_z))
        self.campfires.append((pcf_x, pcf_y, pcf_z))
        self.colliders.append(CircleCollider(pcf_x, pcf_z, 0.62))
        # Split-rail trail fence framing Pioneer's Rest (posts + angled rail runs)
        for f_i in range(4):
            self.colliders.append(CircleCollider(prx - 8.5 + f_i * 2.4, prz - 9.5 + f_i * 0.6, 0.14))
            if f_i < 3:
                self.add_box_collider(prx - 8.5 + f_i * 2.4 + 1.2, prz - 9.5 + f_i * 0.6 + 0.3, 1.225, 0.07, -14.0)

        # 3d. DWARVEN MOUNTAINS (Expansive SW mountain range ~2x Mesa size, inhabited by Dwarven Miners)
        dx, dz = DWARVEN_CENTER
        # Dwarven Minehead Timber Arch & Forge Hearth (entrance to Echoing Caverns)
        self.colliders.append(CircleCollider(dx - 8.5, dz - 3.5, 2.2))
        dcf_x, dcf_z = dx - 2.4, dz - 1.2
        dcf_y = float(sample_terrain_height(dcf_x, dcf_z))
        self.campfires.append((dcf_x, dcf_y, dcf_z))
        self.colliders.append(CircleCollider(dcf_x, dcf_z, 0.65))
        self.landmarks.append(Landmark("dwarven_minehead", "Echoing Caverns", "dwarven", dx - 8.5, dz - 3.5, 5.2, kind="tomb"))

        # 3e. LANTERN FEN (NW: flooded cypress swamp with extended boardwalk network, Stilt-House, half-submerged Bell-Shrine & Bog-Witch Clearing)
        fen_x, fen_z = FEN_CENTER
        fen_deck_y = WATER_LEVEL_FEN + 0.44
        # Extended boardwalk network spanning the enlarged swamp pools:
        # 1) Long central E-W boardwalk across the main bog lagoon
        self.bridges.append(BridgeDeck(fen_x, fen_z, half_x=9.2, half_z=1.15, base_y=fen_deck_y, curve_amp=0.05))
        # 2) East porch deck connecting to Lamplighter's Stilt-House over the eastern pool
        self.bridges.append(BridgeDeck(fen_x + 10.4, fen_z - 2.6, half_x=3.4, half_z=3.0, base_y=fen_deck_y, curve_amp=0.0))
        # 3) NW boardwalk spur + west pier reaching across open swamp water right up to the half-submerged Bell-Shrine!
        self.bridges.append(BridgeDeck(fen_x - 8.4, fen_z + 5.2, half_x=1.15, half_z=6.2, base_y=fen_deck_y, curve_amp=0.04, axis="z"))
        self.bridges.append(BridgeDeck(fen_x - 11.8, fen_z + 10.2, half_x=4.4, half_z=1.25, base_y=fen_deck_y, curve_amp=0.02))
        # 4) South-central lantern & fishing jetty jutting out over the south swamp pool
        self.bridges.append(BridgeDeck(fen_x + 2.0, fen_z - 5.2, half_x=1.15, half_z=4.6, base_y=fen_deck_y, curve_amp=0.03, axis="z"))

        # Lamplighter's Stilt-House (east marsh deck) + warm porch campfire
        stx, stz = FEN_STILT_HOUSE_CENTER
        self.add_box_collider(stx, stz, 2.27, 2.17, 0.0)
        self.campfires.append((stx - 3.8, fen_deck_y + 0.05, stz - 1.2))
        self.colliders.append(CircleCollider(stx - 3.8, stz - 1.2, 0.52))
        self.landmarks.append(Landmark("fen_stilt_house", "Lamplighter's Stilt-House", "fen", stx, stz, 6.2, kind="building"))

        # Sunken Bell-Shrine (NW vine-draped ruined bell tower — enterable oversized interior!)
        bs_x, bs_z = BELL_SHRINE_EXTERIOR_CENTER
        self.colliders.append(CircleCollider(bs_x - 2.4, bs_z, 1.45))
        self.colliders.append(CircleCollider(bs_x + 2.4, bs_z, 1.45))
        self.colliders.append(CircleCollider(bs_x, bs_z + 1.8, 2.2))
        # Submerged foundation plinth (hx 1.925, heading 8deg) holding the flooded teal portal: solid, so the
        # player halts at its face instead of wading through the portal into the plinth.
        self.add_box_collider(bs_x, bs_z, 1.925 + DOORWAY_STANDOFF, 1.925 + DOORWAY_STANDOFF, 8.0)
        self.landmarks.append(Landmark("fen_bell_shrine", "Sunken Bell-Shrine", "fen", bs_x, bs_z, 6.8, kind="building"))

        # Bog-Witch's Cauldron Clearing (NE cypress alcove with bubbling emerald cauldron & toadstool ring)
        wcx, wcz = FEN_WITCH_CLEARING_CENTER
        self.colliders.append(CircleCollider(wcx, wcz, 1.15))        # Bubbling cauldron
        self.colliders.append(CircleCollider(wcx + 2.2, wcz + 1.8, 1.45))  # Crooked driftwood awning
        self.landmarks.append(Landmark("fen_witch_clearing", "Bog-Witch's Clearing", "fen", wcx, wcz, 6.0, kind="building"))

        # Gallowmere Cemetery (far-west fen): the exiled necromancers' fenced graveyard
        gcx, gcz = CEMETERY_CENTER
        add_cemetery_colliders(self)
        self.landmarks.append(Landmark("fen_cemetery", CEMETERY_NAME, "fen", gcx, gcz, 11.0, kind="building"))

        # 3f. PETRIFIED BADLANDS (West: fossilized forest, steaming geyser basin & The Ossuary)
        bad_x, bad_z = BADLANDS_CENTER
        os_x, os_z = OSSUARY_EXTERIOR_CENTER
        self.colliders.append(CircleCollider(os_x - 4.8, os_z + 0.4, 2.2))  # West fossil rib-pylon
        self.colliders.append(CircleCollider(os_x + 4.8, os_z + 0.4, 2.2))  # East fossil rib-pylon
        self.colliders.append(CircleCollider(os_x, os_z - 3.2, 4.0))        # Rear bone-sanctum crypt wall
        self.landmarks.append(Landmark("badlands_ossuary", "The Ossuary", "badlands", os_x, os_z, 7.5, kind="tomb"))

        # 3g. CORAL COVE (South: turquoise coastal bay, Wooden Lighthouse & Pier, half-buried Shipwreck)
        coa_x, coa_z = COAST_CENTER
        pier_y = WATER_LEVEL_COAST + 0.50
        self.bridges.append(BridgeDeck(coa_x + 4.0, coa_z - 11.0, half_x=1.2, half_z=5.6, base_y=pier_y, curve_amp=0.0, axis="z"))
        self.add_box_collider(coa_x + 4.0, coa_z + 2.5, 1.52, 1.52, 0.0)       # Lighthouse base
        self.add_box_collider(coa_x - 10.5, coa_z - 3.5, 1.30, 2.90, 28.0)    # 28-deg Shipwreck hull
        gr_x, gr_z = GROTTO_EXTERIOR_CENTER
        self.colliders.append(CircleCollider(gr_x + 1.2, gr_z - 3.2, 1.9))  # South rock jamb embedded in hillside
        self.colliders.append(CircleCollider(gr_x + 1.2, gr_z + 3.2, 1.9))  # North rock jamb embedded in hillside
        self.colliders.append(CircleCollider(gr_x - 1.6, gr_z, 2.8))        # Deep cave interior backing
        self.landmarks.append(Landmark("coast_grotto", "Smuggler's Grotto", "coast", gr_x + 2.0, gr_z, 6.5, kind="tomb"))

        # 3h. MUSHROOM HOLLOW (SE: bioluminescent twilight mushroom steppe, standing stone ring & Astral Realm vortex portal)
        hol_x, hol_z = HOLLOW_CENTER
        ap_x, ap_z = ASTRAL_PORTAL_CENTER
        self.colliders.append(CircleCollider(ap_x, ap_z, 1.55))  # Stone pedestal base under swirling vortex
        self.landmarks.append(Landmark("hollow_astral", "Astral Realm", "hollow", ap_x, ap_z, 7.0, kind="tomb"))

        # 3i. OBSIDIAN CALDERA (Far SW: volcanic extension beyond Dwarven Mountains with Emberforge & Shattered Keep)
        cal_x, cal_z = CALDERA_CENTER
        self.colliders.append(CircleCollider(cal_x - 4.0, cal_z - 4.0, 2.0))
        kp_x, kp_z = KEEP_EXTERIOR_CENTER
        self.colliders.append(CircleCollider(kp_x - 5.2, kp_z + 0.4, 2.5))  # West broken spire tower
        self.colliders.append(CircleCollider(kp_x + 5.2, kp_z + 0.4, 2.5))  # East collapsed spire tower
        self.colliders.append(CircleCollider(kp_x, kp_z - 3.2, 4.2))        # Rear keep curtain wall
        self.colliders.append(CircleCollider(kp_x + 8.4, kp_z + 2.6, 1.75))  # Fallen keep turret
        # Orc siege campfire along the approach to Shattered Keep
        ccf_x, ccf_z = cal_x + 5.6, cal_z - 2.6
        ccf_y = float(sample_terrain_height(ccf_x, ccf_z))
        self.campfires.append((ccf_x, ccf_y, ccf_z))
        self.colliders.append(CircleCollider(ccf_x, ccf_z, 0.65))
        self.landmarks.append(Landmark("caldera_keep", "Shattered Keep", "caldera", kp_x, kp_z, 7.5, kind="tomb"))

        # 3j. DARK FOREST (Far North rectangular woodland spanning North of both Emerald Valley & Lantern Fen!)
        df_x, df_z = DARK_FOREST_CENTER
        # Great Hollow Tree Fortress (center — enterable Forestmen stronghold!)
        self.add_box_collider(df_x + 0.1, df_z + 1.55, 2.20, 1.85, 0.0)   # Central trunk & closed front door
        self.add_box_collider(df_x - 3.6, df_z + 1.5, 1.65, 1.65, 0.0)    # West tower
        self.add_box_collider(df_x + 4.0, df_z + 1.5, 1.55, 1.55, 0.0)    # East tower
        df_fy = float(sample_terrain_height(df_x, df_z - 3.2))
        self.campfires.append((df_x, df_fy, df_z - 3.2))
        self.colliders.append(CircleCollider(df_x, df_z - 3.2, 0.55))
        self.landmarks.append(Landmark("dark_forest_fortress", "Hollow Tree Fortress", "dark_forest", df_x, df_z - 1.0, 6.2, kind="building"))
        # Dark Forest Hideout (west side, North of Lantern Fen)
        dh_x, dh_z = df_x - 46.0, df_z + 2.0
        self.add_box_collider(dh_x, dh_z + 1.2, 1.80, 1.60, 0.0)          # Hollow tree base
        self.add_box_collider(dh_x + 2.1, dh_z - 0.1, 1.30, 1.05, 0.0)    # Attached SE stone shack wing
        dh_fy = float(sample_terrain_height(dh_x + 2.6, dh_z - 2.4))
        self.campfires.append((dh_x + 2.6, dh_fy, dh_z - 2.4))
        self.colliders.append(CircleCollider(dh_x + 2.6, dh_z - 2.4, 0.55))
        # Royal Wagon Camp (east side, North of Emerald Valley)
        dw_x, dw_z = df_x + 42.0, df_z - 4.0
        self.colliders.append(CircleCollider(dw_x, dw_z, 1.9))
        dw_fy = float(sample_terrain_height(dw_x - 3.4, dw_z - 2.2))
        self.campfires.append((dw_x - 3.4, dw_fy, dw_z - 2.2))
        self.colliders.append(CircleCollider(dw_x - 3.4, dw_z - 2.2, 0.55))
        # Forsaken Chapel (far West Dark Forest — desecrated limestone cathedral-tomb!)
        ch_x, ch_z = CHAPEL_EXTERIOR_CENTER
        self.add_box_collider(ch_x - 0.6, ch_z, 2.85, 2.75, 0.0)
        self.landmarks.append(Landmark("dark_forest_chapel", "Forsaken Chapel", "dark_forest", ch_x + 2.2, ch_z, 5.5, kind="tomb"))
        # Valor (high eastern ridge of Alpine Peaks — lone sun-gilded Gothic spire!)
        val_x, val_z = VALOR_EXTERIOR_CENTER
        val_r = math.radians(VALOR_EXTERIOR_ROT)
        self.landmarks.append(
            Landmark("alpine_valor", "Valor", "alpine", val_x - 3.6 * math.cos(val_r), val_z + 3.6 * math.sin(val_r), 6.0, kind="tomb")
        )

        # 3k. CROWNWATCH VILLAGE (Far NE: medieval half-timbered border town with red & blue pennants!)
        cw_x, cw_z = CROWNWATCH_CENTER
        # Solid wall footprints (rotated boxes, so the four corners can no longer be walked into) for the five
        # half-timbered townhouses + Crownwatch Library, matching `_build_crownwatch_village` house specs,
        # plus walkable front stone stoops so players step up onto them instead of clipping through them.
        for h_idx, (hx_off, hz_off, rot, bw, bd) in enumerate((
            (-8.5, -10.0, 90.0, 5.2, 4.4),
            (8.5, -9.5, -90.0, 5.4, 4.5),
            (9.2, 1.5, -94.0, 5.6, 4.6),
            (-8.2, 10.5, 92.0, 5.2, 4.4),
            (8.4, 10.8, -88.0, 5.2, 4.4),
            (0.0, 15.5, 180.0, 6.8, 5.2),  # Crownwatch Library
        )):
            hx_w, hz_w = cw_x + hx_off, cw_z + hz_off
            self.add_box_collider(hx_w, hz_w, bw * 0.5 + 0.12, bd * 0.5 + 0.12, rot)
            door_w = 1.32 if h_idx == 5 else 1.12
            stoop_lz = bd * 0.5 + 0.07 + 0.044 + 0.36
            sr = math.radians(rot)
            hy = float(sample_terrain_height(hx_w, hz_w))
            self.bridges.append(
                BridgeDeck(
                    hx_w + stoop_lz * math.sin(sr),
                    hz_w + stoop_lz * math.cos(sr),
                    half_x=(door_w + 0.56) * 0.5,
                    half_z=0.36,
                    base_y=hy + 0.416,
                    curve_amp=0.0,
                    rot_deg=rot,
                )
            )
        # Auction House (townhouse 0) lot notice board standing in front of it (see `_add_auction_house_dressing`)
        ah_bw, ah_bd = 5.2, 4.4
        ah_r = math.radians(90.0)
        ah_lx, ah_lz = ah_bw * 0.5 - 0.70, ah_bd * 0.5 + 1.40
        ah_wx = cw_x - 8.5 + ah_lz * math.sin(ah_r) + ah_lx * math.cos(ah_r)
        ah_wz = cw_z - 10.0 + ah_lz * math.cos(ah_r) - ah_lx * math.sin(ah_r)
        self.add_box_collider(ah_wx, ah_wz, 0.70, 0.16, 90.0)
        # Library's proud planked door (front face at z - 2.805) gets a standoff so the player stops short of it
        lib_x, lib_z = LIBRARY_EXTERIOR_CENTER
        lib_door_front = lib_z - 2.805
        self.add_box_collider(lib_x, lib_door_front + 0.2 - DOORWAY_STANDOFF * 0.5, 0.95, 0.2 + DOORWAY_STANDOFF * 0.5, 0.0)
        # Crownwatch Temple sanctuary plinth + walkable East-facing portico steps (matching `_add_crownwatch_temple_exterior`)
        tmp_x, tmp_z = TEMPLE_EXTERIOR_CENTER
        tmp_y = float(sample_terrain_height(tmp_x, tmp_z))
        self.add_box_collider(tmp_x, tmp_z, 2.95, 2.75, 0.0)
        self.bridges.append(BridgeDeck(tmp_x, tmp_z, half_x=2.70, half_z=2.50, base_y=tmp_y + 0.51, curve_amp=0.0))
        self.bridges.append(BridgeDeck(tmp_x + 3.05, tmp_z, half_x=0.36, half_z=1.50, base_y=tmp_y + 0.38, curve_amp=0.0))
        self.bridges.append(BridgeDeck(tmp_x + 3.52, tmp_z, half_x=0.24, half_z=1.60, base_y=tmp_y + 0.17, curve_amp=0.0))
        self.colliders.append(CircleCollider(cw_x, cw_z + 1.0, 1.7))  # Central town fountain / well
        # South-lane split-rail fences + heraldic pennant poles
        for side_x in (-3.2, 3.2):
            self.add_box_collider(cw_x + side_x, cw_z - 12.8, 0.14, 5.5, 0.0)
        for px_o, pz_o in ((-3.8, -19.5), (3.8, -19.5), (-4.6, -2.5), (4.6, -2.5)):
            self.colliders.append(CircleCollider(cw_x + px_o, cw_z + pz_o, 0.22))
        cwf_x, cwf_z = CROWNWATCH_CAMPFIRE
        self.campfires.append((cwf_x, float(sample_terrain_height(cwf_x, cwf_z)), cwf_z))
        self.colliders.append(CircleCollider(cwf_x, cwf_z, 0.55))
        self.landmarks.append(Landmark("crownwatch_library", "Crownwatch Library", "crownwatch", cw_x, cw_z + 13.0, 5.5, kind="building"))
        self.landmarks.append(Landmark("crownwatch_temple", "Crownwatch Temple", "crownwatch", cw_x - 6.8, cw_z + 0.5, 5.0, kind="building"))

        # Crownwatch Castle in the eastern wooded clearing behind town (~2x townhouse footprint, West-facing gatehouse)
        cas_x, cas_z = CASTLE_EXTERIOR_CENTER
        for cx_off, cz_off, crad in (
            (-0.2, 0.0, 4.4),    # Central bailey & rear keep (stops player cleanly at gatehouse portcullis)
            (-2.3, 3.1, 2.55),   # NW gatehouse tower & north curtain wall
            (-2.3, -3.1, 2.55),  # SW gatehouse tower & half-timbered wing
            (2.2, 3.1, 2.45),    # NE spired watchtower & rear flank
            (2.2, -3.1, 2.45),   # SE spired watchtower & rear flank
        ):
            self.colliders.append(CircleCollider(cas_x + cx_off, cas_z + cz_off, crad))
        cas_box = self.add_box_collider(cas_x - 0.1, cas_z, 4.6, 5.6, 0.0)  # Castle curtain walls & flanking towers
        # Walkable 2-arch stone causeway bridge & sloped approach ramp in front of the West-facing gatehouse
        # (matches `_add_crownwatch_castle_exterior`, where local +Z points due West -X)
        cas_y = float(sample_terrain_height(cas_x, cas_z))
        self.bridges.append(BridgeDeck(cas_x - 5.42, cas_z, half_x=0.96, half_z=1.10, base_y=cas_y + 0.60, curve_amp=0.0))
        self.bridges.append(BridgeDeck(cas_x - 6.54, cas_z, half_x=0.20, half_z=1.12, base_y=cas_y + 0.42, curve_amp=0.0))
        self.bridges.append(BridgeDeck(cas_x - 6.92, cas_z, half_x=0.20, half_z=1.14, base_y=cas_y + 0.22, curve_amp=0.0))
        # Sealed walled Royal Garden behind the keep (core box first so castle & garden never bounce a point)
        self._garden_sealed = (
            garden_core_collider(cas_x, cas_z, (cas_box.x, cas_box.z, cas_box.half_x, cas_box.half_z)), garden_collider(cas_x, cas_z))
        self.royal_garden_open = False
        self._terrace_deck: BridgeDeck | None = None         # the castle tavern's terrace, once built (`set_castle`)
        self._royal_garden_boxes = [self.add_box_collider(*spec) for spec in self._garden_sealed]
        self.landmarks.append(
            Landmark("crownwatch_castle", "Crownwatch Castle", "crownwatch", cas_x - 2.4, cas_z, 7.5, kind="building")
        )

        # 3l. GRAND MERCHANT FAIRE (Between Crownwatch Village & Dark Forest: traveling pavilions, tents & wares!)
        fx, fz = FAIRE_CENTER
        # Open-sided merchant pavilions: front counter + rear rack + 4 corner posts
        for px_o, pz_o, facing_south in (
            (0.0, 6.2, True),      # Garrick's Grand Weapon Pavilion
            (-8.5, -6.4, False),   # Mireille's Apothecary / Curio Pavilion
            (-16.0, -6.4, False),  # Vespera's Trinket Pavilion
            (10.5, -6.4, False),   # Cantor Orin's Magic Weapons Pavilion
            (18.5, -6.4, False),   # Captain Vane's Mercenary Pavilion
        ):
            pcx, pcz = fx + px_o, fz + pz_o
            front_s = -1.0 if facing_south else 1.0
            self.add_box_collider(pcx, pcz + front_s * 1.15, 1.95, 0.42, 0.0)   # front counter
            self.add_box_collider(pcx, pcz - front_s * 1.35, 1.85, 0.38, 0.0)   # rear rack
            for sx in (-2.15, 2.15):
                for sz in (-1.55, 1.55):
                    self.colliders.append(CircleCollider(pcx + sx, pcz + sz, 0.18))
        # Toren's walled Armor Marquee (solid canvas walls)
        self.add_box_collider(fx + 11.8, fz + 6.0, 3.30, 2.10, 0.0)
        # Madame Sybil's Fortune Teller Tent (closed back & side canvas panels + crystal-ball table)
        self.add_box_collider(fx - 11.5, fz + 7.55, 2.10, 0.30, 0.0)   # north back wall
        self.add_box_collider(fx - 13.55, fz + 6.10, 0.28, 1.65, 0.0)  # west canvas wall
        self.add_box_collider(fx - 9.45, fz + 6.10, 0.28, 1.65, 0.0)   # east canvas wall
        self.colliders.append(CircleCollider(fx - 11.5, fz + 6.15, 0.58))  # crystal-ball table
        # Timber guide-rope fences lining the western faire approach (posts + rope runs)
        for side_z in (-2.5, 2.5):
            for x0, x1 in ((-29.0, -15.0),):
                self.add_box_collider(fx + 0.5 * (x0 + x1), fz + side_z, 0.5 * (x1 - x0) + 0.1, 0.1, 0.0)
        for bx_o, bz_o in ((-15.5, -3.1), (-15.5, 3.1), (15.5, -3.1), (15.5, 3.1), (-4.8, 3.4), (4.8, 3.4)):
            self.colliders.append(CircleCollider(fx + bx_o, fz + bz_o, 0.22))  # Heraldic banner poles
        faire_fy = float(sample_terrain_height(fx - 1.5, fz - 14.5))
        self.campfires.append((fx - 1.5, faire_fy, fz - 14.5))
        self.colliders.append(CircleCollider(fx - 1.5, fz - 14.5, 0.55))
        self.landmarks.append(Landmark("crownwatch_faire", "Grand Merchant Faire", "crownwatch", fx, fz, 12.0, kind="building"))

        # 3m. CINDERSTEAD (Far West elevated shelf: comet-struck Mordheim-inspired ruined frontier town)
        cin_x, cin_z = CINDERSTEAD_CENTER
        cis_x, cis_z = CINDERSTEAD_CISTERN_CENTER
        out_x, out_z = CINDERSTEAD_OUTSKIRTS_CENTER
        # Central Wyrdstone Comet Spire in the impact crater
        self.colliders.append(CircleCollider(cin_x, cin_z, 2.4))
        # Six blast-tilted half-timbered ruined buildings scattered around the crater (oriented boxes)
        for rx_o, rz_o, yaw, hw, hd, _variant, _burning in CINDERSTEAD_RUIN_SPECS:
            self.add_box_collider(cin_x + rx_o, cin_z + rz_o, hw * 0.50, hd * 0.50, yaw)
        # Town Cistern rim wall segments
        for ang_deg in range(0, 360, 45):
            ar = math.radians(ang_deg)
            self.colliders.append(CircleCollider(cis_x + math.cos(ar) * 2.55, cis_z + math.sin(ar) * 2.55, 0.55))
        # Quarantine palisade gate piers + flanking timber walls & Outskirts Camp
        self.colliders.append(CircleCollider(out_x - 4.5, out_z - 3.0, 0.75))
        self.colliders.append(CircleCollider(out_x - 4.5, out_z + 3.0, 0.75))
        self.add_box_collider(out_x - 4.5, out_z - 6.8, 0.35, 3.2, 0.0)
        self.add_box_collider(out_x - 4.5, out_z + 6.8, 0.35, 3.2, 0.0)
        self.colliders.append(CircleCollider(out_x + 1.4, out_z - 6.2, 1.45))  # Apothecary trestle
        self.colliders.append(CircleCollider(out_x + 2.4, out_z + 6.3, 1.85))  # Fence scavenger wagon
        out_fy = float(sample_terrain_height(out_x + 4.4, out_z - 0.5))
        self.campfires.append((out_x + 4.4, out_fy, out_z - 0.5))
        self.colliders.append(CircleCollider(out_x + 4.4, out_z - 0.5, 0.55))
        self.landmarks.append(Landmark("cinderstead_crater", "Cinderstead Crater", "cinderstead", cin_x, cin_z, 9.5, kind="building"))
        self.landmarks.append(Landmark("cinderstead_outskirts", "Cinderstead Outskirts", "cinderstead", out_x, out_z, 6.5, kind="building"))

        from assets.npcs.townsfolk import (
            make_alpine_residents,
            make_cemetery_necromancers,
            make_cinderstead_residents,
            make_coral_cove_residents,
            make_dwarven_miners,
            make_faire_merchants,
            make_fen_residents,
        )
        self.overworld_npcs = (
            make_faire_merchants(fx, fz, sample_terrain_height)
            + make_alpine_residents(ax, az, sample_terrain_height)
            + make_fen_residents(fen_x, fen_z, sample_terrain_height, fen_deck_y + 0.06, wcx, wcz)
            + make_cinderstead_residents(out_x, out_z, sample_terrain_height)
            + make_coral_cove_residents(sample_terrain_height)
            + make_dwarven_miners(*DWARVEN_CENTER, sample_terrain_height)
        )
        # Personal-space colliders on stationary overworld vendors/residents
        self.colliders.extend(CircleCollider(n.x, n.z, 0.38) for n in self.overworld_npcs)
        necromancers = make_cemetery_necromancers(gcx, gcz, sample_terrain_height)
        self.colliders.extend(CircleCollider(n.x, n.z, 0.4) for n in necromancers)
        self.overworld_npcs += necromancers
        # The travelling jester-peddler: one NPC whose pitch moves weekly (`set_jester_week`); no collider (he roams).
        from assets.npcs.townsfolk import make_wandering_jester

        self.jester = make_wandering_jester(0.0, 0.0, 0.0)
        self.overworld_npcs.append(self.jester)
        self.set_jester_week(0)

        # Specialty shops: the trapper's lodge (Boreal Taiga) and the Deepforge (Dwarven Mountains) are solid cabins
        # with a front door; the two Crownwatch townhouse shops reuse the village house colliders above.
        from world.shop_sites import SHOP_SITES

        for site in SHOP_SITES:
            if site.kind == "townhouse":
                continue
            if not site.existing:
                self.add_box_collider(site.x, site.z, 1.42, 1.22, site.rot_deg)
            self.landmarks.append(Landmark(site.landmark_id, site.name, "taiga" if site.kind == "lodge" else "dwarven",
                                           site.x, site.z, 5.0, kind="building"))
        for site in SHOP_SITES:
            if site.kind == "townhouse":
                self.landmarks.append(Landmark(site.landmark_id, site.name, "crownwatch", site.x, site.z, 4.5, kind="building"))

        # 4. OVERWORLD ORE DEPOSITS (No ore in Emerald Valley, Golden Prairie, or Sunken Sun Tomb!)
        # Spread across each biome's wider wilderness, well clear of spawn, tombs, dungeons, and towns.
        overworld_nodes = [
            # Red-Rock Mesa (outer canyon rims & red-rock flats away from spawn and Sunken Sun Tomb)
            ("mesa_copper_1", "copper", "mesa", 18.5, -18.5, 1.02, 18.0),
            ("mesa_quartz_1", "quartz", "mesa", -21.0, -14.5, 1.00, -24.0),
            ("mesa_copper_2", "copper", "mesa", -24.5, 10.5, 1.08, 42.0),
            ("mesa_silver_1", "silver", "mesa", -16.5, 25.5, 1.04, -15.0),
            ("mesa_gold_1", "gold", "mesa", 27.5, -6.5, 1.05, 30.0),
            ("mesa_quartz_2", "quartz", "mesa", -8.5, -24.0, 1.10, 62.0),
            # Alpine Snow Peaks (outer snow ridges around the glacial basin)
            ("alpine_quartz_1", "quartz", "alpine", ax - 20.5, az - 14.5, 1.06, 22.0),
            ("alpine_silver_1", "silver", "alpine", ax + 19.5, az - 15.0, 1.08, -26.0),
            ("alpine_amethyst_1", "amethyst", "alpine", ax + 21.0, az + 17.5, 1.12, 35.0),
            ("alpine_amethyst_2", "amethyst", "alpine", ax - 18.5, az + 20.0, 1.06, -52.0),
            # Boreal Taiga (outer spruce ridges)
            ("taiga_silver_1", "silver", "taiga", tx - 21.0, tz + 16.5, 1.06, 15.0),
            ("taiga_quartz_1", "quartz", "taiga", tx + 22.5, tz - 15.5, 1.08, -32.0),
            ("taiga_amethyst_1", "amethyst", "taiga", tx + 18.0, tz + 21.0, 1.04, 48.0),
            # Dwarven Mountains (abundant veins spread across the expansive SW mining range, clear of Caverns)
            ("dwarven_copper_1", "copper", "dwarven", dx + 14.5, dz + 14.0, 1.12, 14.0),
            ("dwarven_silver_1", "silver", "dwarven", dx - 14.0, dz + 20.5, 1.10, -28.0),
            ("dwarven_gold_1", "gold", "dwarven", dx + 22.5, dz + 4.0, 1.14, 36.0),
            ("dwarven_quartz_1", "quartz", "dwarven", dx - 28.0, dz + 11.0, 1.08, -18.0),
            ("dwarven_gold_2", "gold", "dwarven", dx + 24.0, dz - 16.5, 1.16, 48.0),
            ("dwarven_silver_2", "silver", "dwarven", dx - 26.5, dz - 20.0, 1.12, -42.0),
            ("dwarven_amethyst_1", "amethyst", "dwarven", dx - 10.5, dz - 27.5, 1.15, 22.0),
            ("dwarven_copper_2", "copper", "dwarven", dx + 26.0, dz + 22.0, 1.10, -12.0),
            ("dwarven_sunstone_1", "sunstone", "dwarven", dx - 29.0, dz - 28.5, 1.18, 64.0),
            ("dwarven_amethyst_2", "amethyst", "dwarven", dx + 12.0, dz - 29.5, 1.12, -35.0),
            # Petrified Badlands (mineralized quartz & silver outcrops clear of Shattered Keep)
            ("badlands_quartz_1", "quartz", "badlands", bad_x + 21.5, bad_z - 12.0, 1.12, 22.0),
            ("badlands_silver_1", "silver", "badlands", bad_x - 22.0, bad_z + 17.5, 1.10, -30.0),
            # Obsidian Caldera (outer volcanic gold, amethyst & sunstone veins clear of Obsidian Vault)
            ("caldera_gold_1", "gold", "caldera", cal_x + 19.5, cal_z + 14.0, 1.18, 16.0),
            ("caldera_amethyst_1", "amethyst", "caldera", cal_x - 21.5, cal_z + 13.5, 1.20, -40.0),
            ("caldera_sunstone_1", "sunstone", "caldera", cal_x + 18.0, cal_z - 22.5, 1.22, 52.0),
            ("caldera_sunstone_2", "sunstone", "caldera", cal_x - 22.0, cal_z - 21.0, 1.18, -18.0),
            # Cinderstead (crater rim & ruined yard Wyrdstone veins)
            ("cinderstead_wyrdstone_1", "wyrdstone", "cinderstead", cin_x - 7.5, cin_z - 10.5, 1.14, 28.0),
            ("cinderstead_wyrdstone_2", "wyrdstone", "cinderstead", cin_x + 9.5, cin_z - 3.5, 1.16, -42.0),
            ("cinderstead_wyrdstone_3", "wyrdstone", "cinderstead", cin_x - 10.5, cin_z + 12.0, 1.12, 65.0),
        ]
        for dep_id, dep_type, biome_id, ox, oz, sc, rot in overworld_nodes:
            oy = float(sample_terrain_height(ox, oz))
            wy = float(sample_water_level(ox, oz))
            if oy < wy + 0.08:
                oy = wy + 0.12
            self.ore_deposits.append(
                OreDeposit(
                    id=dep_id,
                    deposit_type=dep_type,
                    biome=biome_id,
                    x=ox,
                    y=oy,
                    z=oz,
                    scale=sc,
                    rot_deg=rot,
                )
            )
            self.colliders.append(CircleCollider(ox, oz, 0.82 * sc))

        # 4b. SPORADIC OVERWORLD WILD HERBS (a few per biome across all biomes; non-colliding, spread across wilderness)
        overworld_herbs = [
            # Red-Rock Mesa
            ("mesa_herb_1", "orange_milkweed", "mesa", 19.5, -12.0, 1.05, 18.0),
            ("mesa_herb_2", "desert_rosemary", "mesa", -22.5, 19.0, 1.00, -32.0),
            ("mesa_herb_3", "canyon_poppy", "mesa", 20.5, 7.5, 1.04, 46.0),
            # Golden Prairie
            ("prairie_herb_1", "black_eyed_susan", "prairie", prx - 19.5, prz - 15.0, 1.05, 24.0),
            ("prairie_herb_2", "prairie_sunflower", "prairie", prx + 22.0, prz + 16.5, 1.12, -16.0),
            ("prairie_herb_3", "wild_clover", "prairie", 52.5, 21.5, 1.02, 8.0),
            # Emerald Valley (outer woodland edges away from The Pinecrest Inn)
            ("valley_herb_1", "western_sword_fern", "valley", vx + 21.5, vz - 18.5, 1.08, 40.0),
            ("valley_herb_2", "wild_blackberry", "valley", vx - 24.5, vz - 11.0, 1.04, -22.0),
            ("valley_herb_3", "woodland_feverfew", "valley", -30.0, 89.5, 1.04, -12.0),
            # Alpine Snow Peaks
            ("alpine_herb_1", "alpine_bearberry", "alpine", ax - 22.0, az - 8.5, 1.02, 12.0),
            ("alpine_herb_2", "blue_of_the_heavens", "alpine", ax + 20.5, az + 21.0, 1.06, -44.0),
            ("alpine_herb_3", "extinguisher_moss", "alpine", 126.5, 83.0, 1.06, 36.0),
            # Boreal Taiga
            ("taiga_herb_1", "wild_blueberry", "taiga", tx - 22.5, tz + 10.0, 1.05, 28.0),
            ("taiga_herb_2", "boreal_juniper", "taiga", tx + 24.0, tz - 18.5, 1.08, -18.0),
            # Dwarven Mountains
            ("dwarven_herb_1", "rock_fern", "dwarven", dx + 18.5, dz + 19.0, 1.06, 34.0),
            ("dwarven_herb_2", "common_lavender", "dwarven", dx - 22.0, dz - 23.5, 1.04, -26.0),
            # Lantern Fen
            ("fen_herb_1", "swamp_milkweed", "fen", fen_x - 19.5, fen_z - 15.5, 1.05, 16.0),
            ("fen_herb_2", "deadly_nightshade", "fen", fen_x + 21.0, fen_z + 14.5, 1.04, -38.0),
            ("fen_herb_8", "water_fern", "fen", -107.5, 75.0, 1.05, -28.0),
            # Redcaps grow wild across the fen (never by Maren's clearing, or she would not need them fetched)
            ("fen_herb_3", "redcap_toadstool", "fen", fen_x - 12.0, fen_z - 23.5, 1.12, 24.0),
            ("fen_herb_4", "redcap_toadstool", "fen", fen_x + 10.5, fen_z - 29.0, 1.04, -52.0),
            ("fen_herb_5", "redcap_toadstool", "fen", fen_x - 30.0, fen_z + 0.5, 1.08, 71.0),
            ("fen_herb_6", "redcap_toadstool", "fen", fen_x + 8.5, fen_z + 30.5, 1.00, -14.0),
            ("fen_herb_7", "redcap_toadstool", "fen", fen_x + 32.5, fen_z - 31.0, 1.10, 40.0),
            # Petrified Badlands
            ("badlands_herb_1", "western_thistle", "badlands", bad_x + 20.0, bad_z - 16.5, 1.06, 20.0),
            # Coral Cove
            ("coast_herb_1", "scurvy_cress", "coast", coa_x - 18.5, coa_z + 18.0, 1.02, -14.0),
            # Mushroom Hollow
            ("hollow_herb_1", "trailing_violet_nightshade", "hollow", hol_x - 20.5, hol_z + 14.0, 1.08, 30.0),
            ("hollow_herb_2", "fern_leaf_corydalis", "hollow", hol_x + 18.5, hol_z + 19.5, 1.06, -24.0),
            # Obsidian Caldera
            ("caldera_herb_1", "bitter_nightshade", "caldera", cal_x + 22.0, cal_z + 18.0, 1.08, 15.0),
            # Dark Forest
            ("dark_forest_herb_1", "woodland_foxglove", "dark_forest", df_x - 23.0, df_z - 16.0, 1.12, 22.0),
            ("dark_forest_herb_2", "western_sword_fern", "dark_forest", df_x + 24.5, df_z + 15.5, 1.10, -18.0),
            ("dark_forest_herb_3", "redcap_toadstool", "dark_forest", df_x + 39.5, df_z - 8.5, 1.06, 58.0),
            ("dark_forest_herb_4", "redcap_toadstool", "dark_forest", df_x - 39.0, df_z - 15.5, 1.02, -33.0),
            # Crownwatch Village (outer village perimeter herb beds, away from Library)
            ("crownwatch_herb_1", "crownwatch_sage", "crownwatch", cw_x - 17.5, cw_z - 16.5, 1.08, 15.0),
            ("crownwatch_herb_2", "common_lavender", "crownwatch", cw_x + 18.5, cw_z - 14.0, 1.05, -24.0),
            # Cinderstead (crater gardens & cistern bank blighted herbs)
            ("cinderstead_herb_1", "ashen_bloom", "cinderstead", cin_x + 5.5, cin_z + 13.5, 1.08, 20.0),
            ("cinderstead_herb_2", "star_blighted_nightshade", "cinderstead", cin_x - 16.5, cin_z - 1.5, 1.06, -35.0),
        ]
        for node_id, herb_id, biome_id, hx, hz, sc, rot in overworld_herbs:
            hy = float(sample_terrain_height(hx, hz))
            self.herb_nodes.append(
                HerbNode(
                    id=node_id,
                    herb_id=herb_id,
                    biome=biome_id,
                    x=hx,
                    y=hy,
                    z=hz,
                    scale=sc,
                    rot_deg=rot,
                )
            )
        # The Royal Garden's beds: out of reach until the garden is opened (`set_castle`)
        lawn_y = garden_floor_height(cas_x, cas_z, lambda x, z: float(sample_terrain_height(x, z)))
        for i, (herb_id, u, v) in enumerate(GARDEN_HERB_BEDS):
            self.herb_nodes.append(HerbNode(id=f"royal_garden_herb_{i + 1}", herb_id=herb_id, biome="crownwatch", x=cas_x + u,
                                            y=lawn_y, z=garden_axis(cas_x, cas_z) + v, scale=1.0, rot_deg=40.0 * i))

        # 5. OVERWORLD MONSTERS (mix of passive wanderers & aggressive ruin guardians)
        overworld_monsters = [
            # Red-Rock Mesa: no outdoor skeletons or skeleton mages (undead remain inside the Sunken Sun Tomb)
            # Rattlesnakes (Red-Rock Mesa only), spread across the flats between the cacti
            ("rattlesnake", "mesa_rattlesnake_1", 13.5, -22.7, "passive", 40.0, 1301),
            ("rattlesnake", "mesa_rattlesnake_2", -22.8, 3.2, "passive", -95.0, 1302),
            ("rattlesnake", "mesa_rattlesnake_3", 20.9, -3.4, "passive", 165.0, 1303),
            ("rattlesnake", "mesa_rattlesnake_4", -26.4, 24.8, "passive", -20.0, 1304),
            ("rattlesnake", "mesa_rattlesnake_5", 4.5, 28.9, "passive", 110.0, 1305),
            ("rattlesnake", "mesa_rattlesnake_6", -8.0, -12.4, "passive", -150.0, 1306),
            # Grassy Emerald Valley (outdoors-only Badgers patrolling the outer woodland wilderness away from the inn)
            ("badger", "valley_badger_passive", vx - 20.0, vz - 14.0, "passive", 155.0, 404),
            ("badger", "valley_badger_guard", vx + 22.0, vz - 14.0, "aggressive", 25.0, 405),
            ("hedgehog", "valley_hedgehog_passive", vx - 23.0, vz - 11.0, "passive", 140.0, 406),
            ("hedgehog", "valley_hedgehog_guard", vx + 25.0, vz - 11.0, "aggressive", 40.0, 407),
            ("hedgehog", "prairie_hedgehog_passive", 15.0, 83.0, "passive", 200.0, 408),
            ("hedgehog", "prairie_hedgehog_guard", 19.0, 87.0, "aggressive", 250.0, 409),
            # Boreal Taiga (two passive Bears spread out in the outer pine ridges away from the fast-travel clearing)
            ("bear", "taiga_bear_1", tx - 24.5, tz - 12.0, "passive", 120.0, 501),
            ("bear", "taiga_bear_2", tx + 23.0, tz - 11.5, "passive", -60.0, 502),
            # Alpine Peaks Critters: small colony of harmless waddling Penguins (Alpine Peaks only!)
            ("penguin", "alpine_penguin_1", ax - 7.0, az - 5.0, "passive", 35.0, 701),
            ("penguin", "alpine_penguin_2", ax - 5.2, az - 6.8, "passive", -25.0, 702),
            ("penguin", "alpine_penguin_3", ax - 2.4, az - 8.2, "passive", 80.0, 703),
            ("penguin", "alpine_penguin_4", ax + 5.8, az - 3.6, "passive", -120.0, 704),
            ("penguin", "alpine_penguin_5", ax + 7.2, az - 1.8, "passive", -155.0, 705),
            # Golden Prairie Critters: small groups of different-colored Butterflies over the wildflowers!
            # Group 1 (near Pioneer's Rest wildflower patch)
            ("butterfly", "prairie_bfly_1a", prx - 2.6, prz - 2.2, "passive", 40.0, 800),
            ("butterfly", "prairie_bfly_1b", prx - 1.0, prz - 3.4, "passive", 125.0, 801),
            ("butterfly", "prairie_bfly_1c", prx + 0.6, prz - 1.8, "passive", -65.0, 802),
            # Group 2 (east wildflower meadow)
            ("butterfly", "prairie_bfly_2a", prx + 11.5, prz + 6.0, "passive", 20.0, 803),
            ("butterfly", "prairie_bfly_2b", prx + 13.2, prz + 4.8, "passive", -95.0, 804),
            ("butterfly", "prairie_bfly_2c", prx + 12.0, prz + 8.2, "passive", 150.0, 805),
            # Group 3 (north rolling golden hills)
            ("butterfly", "prairie_bfly_3a", prx - 12.5, prz + 12.0, "passive", -30.0, 806),
            ("butterfly", "prairie_bfly_3b", prx - 10.8, prz + 13.6, "passive", 75.0, 807),
            ("butterfly", "prairie_bfly_3c", prx - 14.2, prz + 10.4, "passive", 165.0, 808),
            # Group 4 (southwest sunlit prairie approach)
            ("butterfly", "prairie_bfly_4a", prx - 10.0, prz - 11.5, "passive", 55.0, 809),
            ("butterfly", "prairie_bfly_4b", prx - 8.2, prz - 13.0, "passive", -140.0, 810),
            ("butterfly", "prairie_bfly_4c", prx - 11.6, prz - 9.8, "passive", 15.0, 811),
            # Emerald Valley Critters: playful bushy-tailed Squirrels in the outer valley woodland away from the inn
            ("squirrel", "valley_squirrel_1", vx - 16.5, vz - 16.0, "passive", -40.0, 901),
            ("squirrel", "valley_squirrel_2", vx - 24.0, vz - 6.0, "passive", 65.0, 902),
            ("squirrel", "valley_squirrel_3", vx + 17.5, vz - 17.0, "passive", -115.0, 903),
            ("squirrel", "valley_squirrel_4", vx + 26.0, vz - 12.0, "passive", 25.0, 904),
            ("squirrel", "valley_squirrel_5", vx - 11.0, vz - 22.0, "passive", 160.0, 905),
            # Boreal Taiga Critters: winter-white Stoats / Ermines spread out across the snowy spruce woods
            ("stoat", "taiga_stoat_1", tx - 19.5, tz + 15.5, "passive", 145.0, 951),
            ("stoat", "taiga_stoat_2", tx - 14.0, tz + 25.0, "passive", -60.0, 952),
            ("stoat", "taiga_stoat_3", tx + 16.5, tz + 18.0, "passive", -135.0, 953),
            ("stoat", "taiga_stoat_4", tx + 19.5, tz - 4.0, "passive", 50.0, 954),
            ("stoat", "taiga_stoat_5", tx - 22.0, tz - 4.5, "passive", 95.0, 955),
            # Lantern Fen Critters: emerald Marsh Frogs & Red Marsh Snakes (spread across all quadrants of Lantern Fen!)
            ("frog", "fen_frog_1", fen_x - 18.0, fen_z - 8.0, "passive", 35.0, 1001),
            ("frog", "fen_frog_2", fen_x - 12.0, fen_z - 12.0, "passive", -55.0, 1002),
            ("frog", "fen_frog_3", fen_x + 18.0, fen_z + 6.0, "passive", 120.0, 1003),
            ("frog", "fen_frog_4", fen_x + 12.0, fen_z + 14.0, "passive", -145.0, 1004),
            ("snake", "fen_snake_1", fen_x - 24.0, fen_z - 18.0, "passive", 70.0, 1021),
            ("snake", "fen_snake_2", fen_x + 22.0, fen_z - 18.0, "passive", -110.0, 1022),
            ("snake", "fen_snake_3", fen_x + 26.0, fen_z + 4.0, "passive", 160.0, 1023),
            ("snake", "fen_snake_4", fen_x - 26.0, fen_z + 2.0, "passive", 20.0, 1024),
            # Lantern Fen Solitary Aggressive Red Salamanders (widely spaced across outer cypress banks)
            ("red_salamander", "fen_salamander_1", fen_x - 18.0, fen_z - 16.0, "aggressive", 45.0, 1031),
            ("red_salamander", "fen_salamander_2", fen_x + 26.0, fen_z - 14.0, "aggressive", -130.0, 1032),
            ("red_salamander", "fen_salamander_3", fen_x + 22.0, fen_z + 12.0, "aggressive", -155.0, 1033),
            # Lantern Fen Blinking Fireflies & peaceful Lantern Turtles (scattered across the marsh)
            ("firefly", "fen_firefly_1", fen_x - 14.0, fen_z - 22.0, "passive", 20.0, 1041),
            ("firefly", "fen_firefly_2", fen_x - 22.0, fen_z - 24.0, "passive", 110.0, 1042),
            ("lantern_turtle", "fen_lantern_turtle_1", fen_x - 6.0, fen_z - 5.0, "passive", 42.0, 1046),
            ("lantern_turtle", "fen_lantern_turtle_2", fen_x + 8.5, fen_z + 4.5, "passive", -125.0, 1047),
            ("firefly", "fen_firefly_3", fen_x + 24.0, fen_z - 8.0, "passive", -45.0, 1043),
            ("firefly", "fen_firefly_4", fen_x + 24.0, fen_z + 22.0, "passive", 160.0, 1044),
            ("firefly", "fen_firefly_5", fen_x + 10.5, fen_z + 8.5, "passive", -115.0, 1045),
            ("firefly", "fen_firefly_6", fen_x + 16.5, fen_z - 12.5, "passive", 75.0, 1046),
            ("firefly", "fen_firefly_7", fen_x - 9.0, fen_z - 4.8, "passive", -15.0, 1047),
            ("firefly", "fen_firefly_8", fen_x - 24.0, fen_z - 18.0, "passive", 135.0, 1048),
            # Petrified Badlands Critters: basking Badlands Lizards (Badlands only!)
            ("lizard", "badlands_lizard_1", bad_x + 4.0, bad_z - 4.5, "passive", -25.0, 1051),
            ("lizard", "badlands_lizard_2", bad_x + 9.5, bad_z + 3.0, "passive", 80.0, 1052),
            ("lizard", "badlands_lizard_3", bad_x - 7.5, bad_z - 5.0, "passive", 145.0, 1053),
            ("lizard", "badlands_lizard_4", bad_x + 1.5, bad_z + 9.5, "passive", -110.0, 1054),
            # Coral Cove Critters: scuttling Beach Crabs & a few passive Seaweed oozes along the shoreline
            ("crab", "coast_crab_1", coa_x - 2.5, coa_z + 6.5, "passive", 90.0, 1101),
            ("crab", "coast_crab_2", coa_x + 1.5, coa_z + 8.0, "passive", -70.0, 1102),
            ("crab", "coast_crab_3", coa_x - 7.0, coa_z + 4.5, "passive", 20.0, 1103),
            ("crab", "coast_crab_4", coa_x + 9.0, coa_z + 6.0, "passive", -135.0, 1104),
            ("seaweed", "coast_seaweed_1", coa_x - 5.5, coa_z + 7.5, "passive", 45.0, 1111),
            ("seaweed", "coast_seaweed_2", coa_x + 6.5, coa_z + 7.2, "passive", -60.0, 1112),
            ("seaweed", "coast_seaweed_3", coa_x + 14.0, coa_z + 9.0, "passive", 120.0, 1113),
            # Mushroom Hollow Critters: bioluminescent Will-o'-Wisps & passive Mushroom Monsters!
            ("glow_moth", "hollow_moth_1", hol_x - 3.5, hol_z + 3.0, "passive", 45.0, 1151),
            ("glow_moth", "hollow_moth_2", hol_x + 3.0, hol_z + 4.5, "passive", -80.0, 1152),
            ("glow_moth", "hollow_moth_3", hol_x + 6.5, hol_z - 3.5, "passive", 150.0, 1153),
            ("glow_moth", "hollow_moth_4", hol_x - 6.0, hol_z - 5.0, "passive", -25.0, 1154),
            ("glow_moth", "hollow_moth_5", hol_x + 0.5, hol_z - 7.5, "passive", 110.0, 1155),
            ("mushroom", "hollow_mushroom_1", hol_x - 3.0, hol_z + 1.5, "passive", 155.0, 1201),
            ("mushroom", "hollow_mushroom_2", hol_x + 4.8, hol_z + 2.2, "passive", -125.0, 1202),
            ("mushroom", "hollow_mushroom_3", hol_x - 8.5, hol_z - 3.5, "passive", 35.0, 1203),
            ("mushroom", "hollow_mushroom_4", hol_x + 8.0, hol_z - 7.0, "passive", -45.0, 1204),
            # Obsidian Caldera Beasts: Goblin packs of 3 (shabby cloth + small clubs) & Solitary armored Orcs (large swords)
            # Goblin Pack 1 (NE caldera ridge)
            ("goblin", "caldera_goblin_1a", cal_x + 8.5, cal_z + 7.5, "aggressive", -135.0, 1251),
            ("goblin", "caldera_goblin_1b", cal_x + 10.6, cal_z + 6.4, "aggressive", -155.0, 1252),
            ("goblin", "caldera_goblin_1c", cal_x + 9.4, cal_z + 9.6, "aggressive", -115.0, 1253),
            # Goblin Pack 2 (SW basalt flats)
            ("goblin", "caldera_goblin_2a", cal_x - 13.5, cal_z - 5.5, "aggressive", 45.0, 1254),
            ("goblin", "caldera_goblin_2b", cal_x - 11.6, cal_z - 7.0, "aggressive", 25.0, 1255),
            ("goblin", "caldera_goblin_2c", cal_x - 14.8, cal_z - 7.6, "aggressive", 65.0, 1256),
            # Solitary Armored Orcs (spaced widely across the Obsidian Caldera)
            ("orc", "caldera_orc_1", cal_x + 2.5, cal_z - 6.5, "aggressive", 15.0, 1261),
            ("orc", "caldera_orc_2", cal_x - 12.0, cal_z + 10.5, "aggressive", 145.0, 1262),
            ("orc", "caldera_orc_3", cal_x - 2.0, cal_z + 18.0, "aggressive", -155.0, 1263),
            # Shattered Keep Gatehouse Guards: two armored Orc warriors standing sentinel before the ruined stronghold
            ("orc", "caldera_keep_guard_l", kp_x - 3.2, kp_z + 5.2, "aggressive", 14.0, 1264),
            ("orc", "caldera_keep_guard_r", kp_x + 3.2, kp_z + 5.2, "aggressive", -14.0, 1265),
            # Obsidian Caldera Magma oozes (solitary, on the open basalt between the goblin packs and orcs)
            ("magma", "caldera_magma_1", cal_x + 17.0, cal_z + 2.0, "aggressive", -90.0, 1266),
            ("magma", "caldera_magma_2", cal_x - 5.0, cal_z - 17.0, "aggressive", 20.0, 1267),
            ("magma", "caldera_magma_3", cal_x - 19.0, cal_z + 3.0, "aggressive", 95.0, 1268),
            # Petrified Badlands Humanoid Ogres (2x Orc size!) & Red-Caped Ogre Mage
            ("ogre", "badlands_ogre_1", bad_x + 10.5, bad_z - 8.5, "aggressive", -35.0, 1271),
            ("ogre", "badlands_ogre_2", bad_x + 14.8, bad_z - 5.2, "aggressive", -70.0, 1272),
            ("ogre_mage", "badlands_ogre_mage_1", bad_x + 14.2, bad_z - 11.2, "aggressive", -45.0, 1273),
            ("ogre", "badlands_ogre_3", bad_x - 12.5, bad_z + 9.5, "aggressive", 125.0, 1274),
            # The Ossuary Gatehouse Guards: always guarded in front by two towering Ogre warriors!
            ("ogre", "badlands_ossuary_guard_l", os_x - 3.4, os_z + 5.4, "aggressive", 12.0, 1275),
            ("ogre", "badlands_ossuary_guard_r", os_x + 3.4, os_z + 5.4, "aggressive", -12.0, 1276),
            # Dark Forest Beasts: darker espresso-coated Brown Bears + Brown Horse grazing near the Royal Wagon!
            ("brown_bear", "dark_forest_bear_1", df_x - 16.0, df_z - 6.0, "passive", 40.0, 1301),
            ("brown_bear", "dark_forest_bear_2", df_x + 18.0, df_z + 5.0, "passive", -125.0, 1302),
            ("brown_bear", "dark_forest_bear_3", df_x - 36.0, df_z + 8.0, "passive", 155.0, 1303),
            ("brown_bear", "dark_forest_bear_4", df_x + 34.0, df_z - 6.5, "passive", -60.0, 1304),
            ("brown_horse", "dark_forest_horse_1", df_x + 38.2, df_z - 1.5, "passive", -35.0, 1310),
            ("brown_horse", "dark_forest_horse_2", df_x + 45.2, df_z + 1.8, "passive", -145.0, 1311),
            # Grand Merchant Faire: traveling merchants' horses grazing by the south paddock & campfire (~62, 1, 180)
            ("brown_horse", "faire_horse_1", fx - 1.2, fz - 16.5, "passive", 25.0, 1410),
            ("brown_horse", "faire_horse_2", fx + 2.0, fz - 17.2, "passive", -40.0, 1411),
            ("brown_horse", "faire_horse_3", fx + 4.4, fz - 15.4, "passive", 140.0, 1412),
            # Dark Forest Humanoids: Forestmen around the Hollow Tree Fortress & Hideout, plus Crownwatch Escorts by the Royal Wagon
            ("forestman", "dark_forest_forestman_1", df_x - 6.2, df_z - 4.4, "passive", 155.0, 1321),
            ("forestman", "dark_forest_forestman_2", df_x + 6.4, df_z - 3.6, "passive", -145.0, 1322),
            ("forestman", "dark_forest_forestman_3", df_x - 43.0, df_z - 1.4, "passive", 125.0, 1323),
            ("crownwatch_guard", "dark_forest_guard_1", df_x + 39.2, df_z - 6.8, "passive", 170.0, 1331),
            ("crownwatch_guard", "dark_forest_guard_2", df_x + 45.4, df_z - 6.2, "passive", -155.0, 1332),
            # Alpine Peaks: 3 tight-knit packs of 3 Snow Wolves (SE ridge, NW slope, high E ridge) + 1 rare secluded Yeti Stalker in the far NW pines
            ("snow_wolf", "alpine_snow_wolf_1", ax + 18.0, az - 16.5, "aggressive", -45.0, 1501),
            ("snow_wolf", "alpine_snow_wolf_2", ax + 21.5, az - 14.2, "aggressive", -110.0, 1502),
            ("snow_wolf", "alpine_snow_wolf_3", ax + 16.8, az - 19.2, "aggressive", 25.0, 1503),
            ("snow_wolf", "alpine_snow_wolf_4", ax - 36.0, az + 19.0, "aggressive", -55.0, 1504),
            ("snow_wolf", "alpine_snow_wolf_5", ax - 38.5, az + 20.5, "aggressive", 30.0, 1505),
            ("snow_wolf", "alpine_snow_wolf_6", ax - 33.8, az + 17.2, "aggressive", -130.0, 1506),
            ("snow_wolf", "alpine_snow_wolf_7", ax + 26.0, az - 10.0, "aggressive", -70.0, 1507),
            ("snow_wolf", "alpine_snow_wolf_8", ax + 29.0, az - 8.8, "aggressive", -145.0, 1508),
            ("snow_wolf", "alpine_snow_wolf_9", ax + 27.0, az - 7.6, "aggressive", 40.0, 1509),
            ("yeti", "alpine_yeti_stalker", YETI_LAIR_CENTER[0], YETI_LAIR_CENTER[1], "aggressive", 140.0, 1510),
            # Cinderstead: 3 signature mid-game monsters (Wyrd-Hounds, Cinder-Bell Flagellants, Plague-Mask Scavengers) + 2 critters
            ("wyrd_hound", "cinderstead_wyrd_hound_1", cin_x - 9.0, cin_z - 5.0, "aggressive", 35.0, 1621),
            ("wyrd_hound", "cinderstead_wyrd_hound_2", cin_x - 11.2, cin_z - 2.4, "aggressive", 60.0, 1622),
            ("wyrd_hound", "cinderstead_wyrd_hound_3", cin_x + 7.5, cin_z + 11.5, "aggressive", -125.0, 1623),
            ("cinder_flagellant", "cinderstead_flagellant_1", cin_x + 6.5, cin_z - 6.5, "aggressive", -45.0, 1631),
            ("cinder_flagellant", "cinderstead_flagellant_2", cin_x - 6.5, cin_z + 8.5, "aggressive", 140.0, 1632),
            ("plague_scavenger", "cinderstead_scavenger_1", cin_x + 12.0, cin_z + 2.5, "aggressive", -95.0, 1641),
            ("plague_scavenger", "cinderstead_scavenger_2", cin_x - 12.5, cin_z + 13.5, "aggressive", 115.0, 1642),
            ("wyrd_rat", "cinderstead_wyrd_rat_1", cin_x + 4.5, cin_z + 6.2, "passive", 20.0, 1651),
            ("wyrd_rat", "cinderstead_wyrd_rat_2", cin_x - 8.2, cin_z - 11.5, "passive", -80.0, 1652),
            ("wyrd_rat", "cinderstead_wyrd_rat_3", cin_x + 15.5, cin_z - 5.5, "passive", 150.0, 1653),
            ("three_eyed_crow", "cinderstead_crow_1", cin_x - 5.5, cin_z - 12.0, "passive", 45.0, 1661),
            ("three_eyed_crow", "cinderstead_crow_2", cin_x + 9.5, cin_z - 14.5, "passive", -110.0, 1662),
            ("three_eyed_crow", "cinderstead_crow_3", cis_x + 6.2, cis_z - 1.5, "passive", 130.0, 1663),
        ]
        if overworld_monsters:
            _mx_arr = np.array([m[2] for m in overworld_monsters], dtype=np.float64)
            _mz_arr = np.array([m[3] for m in overworld_monsters], dtype=np.float64)
            _my_arr = sample_terrain_height(_mx_arr, _mz_arr)
        else:
            _my_arr = ()
        for (_sp_idx, (sp_id, mid, mx, mz, temp, fdeg, mseed)) in enumerate(overworld_monsters):
            my = float(_my_arr[_sp_idx])
            m_inst = spawn_monster(
                species_id=sp_id,
                monster_id=mid,
                x=mx,
                z=mz,
                y=my,
                temperament=temp,
                facing_deg=fdeg,
                seed=mseed,
            )
            if mid == "dark_forest_horse_1":
                m_inst.coat_variant = "bay"
            elif mid == "dark_forest_horse_2":
                m_inst.coat_variant = "light"
            elif mid == "faire_horse_1":
                m_inst.coat_variant = "palomino"
            elif mid == "faire_horse_2":
                m_inst.coat_variant = "dapple_gray"
            elif mid == "faire_horse_3":
                m_inst.coat_variant = "chestnut"
            self.monsters.append(m_inst)

    def is_near_tomb_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = TOMB_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def is_near_caverns_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = CAVERNS_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def is_near_ossuary_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = OSSUARY_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def is_near_keep_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = KEEP_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def is_near_grotto_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = GROTTO_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def is_near_astral_portal(self, px: float, pz: float) -> bool:
        ex, ez, er = ASTRAL_PORTAL_TRIGGER
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def is_near_tavern_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = TAVERN_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def is_near_bell_shrine_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = BELL_SHRINE_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def bell_shrine_exit_pos(self) -> tuple[float, float, float]:
        return BELL_SHRINE_RETURN_SPAWN

    def is_near_library_entrance(self, px: float, pz: float, radius: float = 3.8) -> bool:
        lx, lz = LIBRARY_EXTERIOR_CENTER
        dx, dz = px - lx, pz - (lz - 2.9)
        return (dx * dx + dz * dz) <= (radius * radius)

    def library_exit_pos(self) -> tuple[float, float, float]:
        lx, lz = LIBRARY_EXTERIOR_CENTER
        return lx, lz - 4.0, 180.0

    def _auction_house_door(self, out: float) -> tuple[float, float]:
        """A point `out` units in front of the Auction House door (Crownwatch townhouse 0)."""
        from assets.npcs.townsfolk import AUCTION_HOUSE_OFFSET, AUCTION_HOUSE_ROT_DEG

        r = math.radians(AUCTION_HOUSE_ROT_DEG)
        hx, hz = CROWNWATCH_CENTER[0] + AUCTION_HOUSE_OFFSET[0], CROWNWATCH_CENTER[1] + AUCTION_HOUSE_OFFSET[1]
        return hx + out * math.sin(r), hz + out * math.cos(r)

    def is_near_auction_house_entrance(self, px: float, pz: float, radius: float = 1.9) -> bool:
        dx, dz = self._auction_house_door(3.0)
        return (px - dx) ** 2 + (pz - dz) ** 2 <= radius * radius

    def auction_house_exit_pos(self) -> tuple[float, float, float]:
        from assets.npcs.townsfolk import AUCTION_HOUSE_ROT_DEG

        x, z = self._auction_house_door(4.5)
        return x, z, float(AUCTION_HOUSE_ROT_DEG)

    def shop_site_at(self, px: float, pz: float, radius: float = 1.9):
        """The specialty `ShopSite` whose front door the player stands at (None when not at one)."""
        from world.shop_sites import SHOP_SITES

        for site in SHOP_SITES:
            dx, dz = site.door_point(site.entry_out)
            if (px - dx) ** 2 + (pz - dz) ** 2 <= radius * radius:
                return site
        return None

    def shop_exit_pos(self, key: str) -> tuple[float, float, float]:
        from world.shop_sites import SITE_BY_KEY

        site = SITE_BY_KEY[key]
        x, z = site.door_point(site.exit_out)
        return x, z, float(site.rot_deg)

    def set_jester_week(self, week: int) -> bool:
        """Move the jester to this realm week's stop. Returns True when his position changed."""
        from world.shop_sites import jester_stop

        label, jx, jz = jester_stop(int(week))
        j = self.jester
        moved = abs(j.x - jx) > 1e-6 or abs(j.z - jz) > 1e-6
        j.x, j.z = jx, jz
        j.y = float(sample_terrain_height(jx, jz))
        self.jester_stop_label = label
        return moved

    def is_near_temple_entrance(self, px: float, pz: float, radius: float = 3.8) -> bool:
        tx, tz = TEMPLE_EXTERIOR_CENTER
        if px < tx + 0.6 or abs(pz - tz) > 2.6:
            return False
        dx, dz = px - (tx + 2.6), pz - tz
        return (dx * dx + dz * dz) <= (radius * radius)

    def temple_exit_pos(self) -> tuple[float, float, float]:
        tx, tz = TEMPLE_EXTERIOR_CENTER
        return tx + 5.2, tz, 90.0

    def is_near_castle_entrance(self, px: float, pz: float) -> bool:
        ex, ez, er = CASTLE_EXTERIOR_PORTAL
        dx, dz = px - ex, pz - ez
        return (dx * dx + dz * dz) <= (er * er)

    def castle_exit_pos(self) -> tuple[float, float, float]:
        return CASTLE_RETURN_SPAWN

    def is_near_cinder_ritual(self, px: float, pz: float, radius: float = 2.6) -> bool:
        rx, rz = CINDER_RITUAL_POS
        dx, dz = px - rx, pz - rz
        return (dx * dx + dz * dz) <= (radius * radius)

    def cinder_ritual_exit_pos(self) -> tuple[float, float, float]:
        return CINDER_RITUAL_RETURN_SPAWN

    def is_near_fortress_entrance(self, px: float, pz: float, radius: float = 4.0) -> bool:
        fx, fz = FORTRESS_EXTERIOR_CENTER
        dx, dz = px - fx, pz - (fz - 1.2)
        return (dx * dx + dz * dz) <= (radius * radius)

    def fortress_exit_pos(self) -> tuple[float, float, float]:
        fx, fz = FORTRESS_EXTERIOR_CENTER
        return fx, fz - 5.2, 180.0

    def is_near_chapel_entrance(self, px: float, pz: float, radius: float = 4.0) -> bool:
        ch_x, ch_z = CHAPEL_EXTERIOR_CENTER
        if px < ch_x + 0.6 or abs(pz - ch_z) > 2.6:
            return False
        dx, dz = px - (ch_x + 2.8), pz - ch_z
        return (dx * dx + dz * dz) <= (radius * radius)

    def is_near_valor_entrance(self, px: float, pz: float, radius: float = 4.2) -> bool:
        vx, vz = VALOR_EXTERIOR_CENTER
        vr = math.radians(VALOR_EXTERIOR_ROT)
        c, s = math.cos(vr), math.sin(vr)
        rx, rz = px - vx, pz - vz
        # Inverse rotate into Valor's local frame (where the front portal faces local -X)
        lx = rx * c - rz * s
        lz = rx * s + rz * c
        if lx > -1.6 or abs(lz) > 2.8:
            return False
        dx, dz = lx - (-3.8), lz
        return (dx * dx + dz * dz) <= (radius * radius)

    def _rebuild_collider_grid(self) -> None:
        grid: dict[tuple[int, int], list[CircleCollider]] = {}
        for col in self.colliders:
            key = (int(math.floor(col.x / 16.0)), int(math.floor(col.z / 16.0)))
            grid.setdefault(key, []).append(col)
        self._col_grid = grid
        self._box_grid = {}
        for box in self.box_colliders:
            self._index_box(box)
        self._rebuild_bridge_grid()

    def _rebuild_bridge_grid(self) -> None:
        """Index every walkable `BridgeDeck` into 16u spatial cells so `sample_ground` stays O(1)."""
        bgrid: dict[tuple[int, int], list[BridgeDeck]] = {}
        for br in self.bridges:
            reach = math.hypot(br.half_x, br.half_z) + 0.25
            x0 = int(math.floor((br.cx - reach) / 16.0))
            x1 = int(math.floor((br.cx + reach) / 16.0))
            z0 = int(math.floor((br.cz - reach) / 16.0))
            z1 = int(math.floor((br.cz + reach) / 16.0))
            for ix in range(x0, x1 + 1):
                for iz in range(z0, z1 + 1):
                    bgrid.setdefault((ix, iz), []).append(br)
        self._bridge_grid = bgrid
        self._bridge_grid_len = len(self.bridges)

    def _index_box(self, box: BoxCollider) -> None:
        """Register `box` in every 16u grid cell its rotated bounding circle touches."""
        reach = math.hypot(box.half_x, box.half_z) + 2.0
        x0 = int(math.floor((box.x - reach) / 16.0))
        x1 = int(math.floor((box.x + reach) / 16.0))
        z0 = int(math.floor((box.z - reach) / 16.0))
        z1 = int(math.floor((box.z + reach) / 16.0))
        for ix in range(x0, x1 + 1):
            for iz in range(z0, z1 + 1):
                self._box_grid.setdefault((ix, iz), []).append(box)

    def add_box_collider(
        self, x: float, z: float, half_x: float, half_z: float, rot_deg: float = 0.0
    ) -> BoxCollider:
        """Add a solid rotated rectangle (building footprint, fence run) that blocks walking through walls."""
        box = BoxCollider(x, z, half_x, half_z, rot_deg)
        self.box_colliders.append(box)
        self._index_box(box)
        return box

    def remove_box_collider(self, box: BoxCollider) -> None:
        for bucket in (self.box_colliders, *self._box_grid.values()):
            if box in bucket:
                bucket.remove(box)

    def set_cemetery_gate(self, is_open: bool) -> None:
        """Open or shut the Gallowmere Cemetery gate (not saved: it stands open again on load)."""
        for box in getattr(self, "_cemetery_gate_boxes", ()):
            self.remove_box_collider(box)
        self.cemetery_gate_open = bool(is_open)
        self._cemetery_gate_boxes = [self.add_box_collider(*spec) for spec in gate_collider_boxes(is_open)]

    def set_garden_gate(self, is_open: bool) -> None:
        """Open or shut the herb garden gate (not saved: it stands shut again on load)."""
        for box in getattr(self, "_garden_gate_boxes", ()):
            self.remove_box_collider(box)
        self.garden_gate_open = bool(is_open)
        self._garden_gate_boxes = [self.add_box_collider(*spec) for spec in garden_gate_boxes(is_open)]

    def set_castle(self, growth: GrowthKey, garden_open: bool) -> None:
        """Colliders for what the frontier has added to Crownwatch Castle, and its Royal Garden open or sealed."""
        cx, cz = CASTLE_EXTERIOR_CENTER
        if growth != getattr(self, "_castle_growth_key", None):
            self._castle_growth_key = growth
            for box in getattr(self, "_castle_growth_boxes", ()):
                self.remove_box_collider(box)
            self._castle_growth_boxes = [self.add_box_collider(*spec) for spec in growth_colliders(growth, cx, cz)]
            self._set_terrace(growth[0] >= 1)
        if garden_open == self.royal_garden_open:
            return
        self.royal_garden_open = bool(garden_open)
        for box in self._royal_garden_boxes:
            self.remove_box_collider(box)
        specs = garden_open_colliders(cx, cz) if garden_open else self._garden_sealed
        self._royal_garden_boxes = [self.add_box_collider(*spec) for spec in specs]
        if garden_open:                                      # the lawn is level, a little above the ground under it
            floor = garden_floor_height(cx, cz, lambda x, z: float(sample_terrain_height(x, z))) + 0.03
            self._garden_deck = BridgeDeck(cx + 0.5 * (GARDEN_U0 + 1.2 + GARDEN_U1), garden_axis(cx, cz),
                                           0.5 * (GARDEN_U1 - GARDEN_U0 - 1.2), GARDEN_HALF_V, floor, 0.0)
            self.bridges.append(self._garden_deck)
        else:
            self.bridges.remove(self._garden_deck)
        self._rebuild_bridge_grid()

    def _set_terrace(self, built: bool) -> None:
        if built == (self._terrace_deck is not None):
            return
        if built:
            cx, cz = CASTLE_EXTERIOR_CENTER
            floor = float(sample_terrain_height(cx, cz)) + castle_terrace.DECK_Y
            self._terrace_deck = BridgeDeck(*castle_terrace.terrace_deck(cx, cz), floor, 0.0)
            self.bridges.append(self._terrace_deck)
        else:
            self.bridges.remove(self._terrace_deck)
            self._terrace_deck = None
        self._rebuild_bridge_grid()

    def on_castle_terrace(self, x: float, z: float, y: float, margin: float = 0.0) -> bool:
        """True up on the castle tavern's terrace (not beside or below it)."""
        deck = self._terrace_deck
        return (deck is not None and y >= deck.base_y - castle_terrace.ON_TOP
                and castle_terrace.over_terrace(x, z, *CASTLE_EXTERIOR_CENTER, margin))

    def is_near_terrace_door(self, px: float, pz: float) -> bool:
        return self._terrace_deck is not None and castle_terrace.near_door(px, pz, *CASTLE_EXTERIOR_CENTER)

    def castle_terrace_entry(self) -> tuple[float, float, float]:
        """Where the player comes out of the castle tavern onto its terrace: `(x, z, facing)`."""
        return castle_terrace.entry(*CASTLE_EXTERIOR_CENTER)

    def is_near_garden_postern(self, px: float, pz: float) -> bool:
        return self.royal_garden_open and near_postern(px, pz, *CASTLE_EXTERIOR_CENTER)

    def royal_garden_entry(self) -> tuple[float, float, float]:
        """Where the player comes out of the castle into the Royal Garden: `(x, z, facing)`."""
        cx, cz = CASTLE_EXTERIOR_CENTER
        u, v, facing = GARDEN_ENTRY
        return cx + u, garden_axis(cx, cz) + v, facing

    def set_inn_stations(self, unlocked) -> None:
        """Register solid colliders only for the backyard inn stations currently unlocked."""
        key = frozenset(str(s) for s in unlocked)
        if key == getattr(self, "_inn_station_key", None):
            return
        for box in getattr(self, "_inn_station_boxes", ()):
            self.remove_box_collider(box)
        self._inn_station_key = key
        self._inn_station_boxes = [
            self.add_box_collider(site.x, site.z, site.half_x, site.half_z, site.rot_deg)
            for site in STATION_SITES
            if site.station_id in key
        ]

    def set_frontier_outposts(
        self,
        snapshot: dict[str, tuple[str, ...]],
    ) -> None:
        """Register stage- and tier-matched solid box colliders for the frontier outposts."""
        def _plots(sid: str) -> tuple:
            v = snapshot.get(sid, ())
            return tuple((idx, wid, 0) for idx, wid, _phase in v[3]) if len(v) >= 4 else ()

        def _stg_tier(sid: str) -> tuple[str, int]:
            v = snapshot.get(sid, ("bivouac", "", 1))
            stg = str(v[0])
            tier = int(v[2]) if len(v) >= 3 else 1
            return stg, tier

        key = tuple((site.site_id, *_stg_tier(site.site_id), _plots(site.site_id)) for site in OUTPOST_SITES)
        if key == getattr(self, "_frontier_outpost_key", None):
            return
        for box in getattr(self, "_frontier_outpost_boxes", ()):
            self.remove_box_collider(box)
        self._frontier_outpost_key = key
        boxes = []
        for site in OUTPOST_SITES:
            stg, tier = _stg_tier(site.site_id)
            for bspec in stage_collider_boxes(site, stg, tier, _plots(site.site_id)):
                boxes.append(self.add_box_collider(*bspec))
        self._frontier_outpost_boxes = boxes
        routes = (fort_paths_for(site, *_stg_tier(site.site_id), _plots(site.site_id)) for site in OUTPOST_SITES)
        self._fort_paths = [r for r in routes if r is not None]

    def set_host_strongholds(self, snapshot: dict[str, tuple[str, str, int]]) -> None:
        """Register solid boxes for the forts on the Far Shore (`HostWar.visual_snapshot`)."""
        if snapshot == getattr(self, "_stronghold_key", None):
            return
        for box in getattr(self, "_stronghold_boxes", ()):
            self.remove_box_collider(box)
        self._stronghold_key = dict(snapshot)
        self._stronghold_boxes, self._stronghold_paths = [], []
        if CAIRN_ID in snapshot:
            self._stronghold_boxes.append(self.add_box_collider(CAIRN.x, CAIRN.z, 1.15, 1.15, 0.0))
        sites = [s.site for s in STRONGHOLDS] + ([BEACHHEAD] if BEACHHEAD_ID in snapshot else [])
        for site in sites:
            stage, _guild, tier = snapshot[site.site_id]
            rects = stage_collider_boxes(site, stage, tier)
            if tier >= 5 and site is not BEACHHEAD:
                rects = rects + works_rects(site.site_id)
            self._stronghold_boxes += [self.add_box_collider(*r) for r in rects]
            paths = fort_paths_for(site, stage, tier, ())
            if paths is not None:
                self._stronghold_paths.append(paths)

    def fort_waypoint(self, x: float, z: float, tx: float, tz: float) -> tuple[float, float]:
        """Where to walk first to get to `(tx, tz)`: a gate or corner when a fort's wall is in the way, else the target."""
        for paths in getattr(self, "_stronghold_paths" if farshore.is_far(x) else "_fort_paths", ()):
            wp = paths.waypoint(x, z, tx, tz)
            if wp is not None:
                return wp
        return tx, tz

    def is_near_garden_gate(self, px: float, pz: float) -> bool:
        return near_garden_gate(px, pz)

    def is_near_cemetery_gate(self, px: float, pz: float) -> bool:
        return near_gate(px, pz)

    def is_near_cinder_infirmary(self, px: float, pz: float) -> bool:
        """True by the healers' cots at the Cinderstead Outskirts, once the camp has them (`core/cinder_life.py`)."""
        return self.cinder_infirmary is not None and self.cinder_infirmary(px, pz)

    def add_collider(self, x: float, z: float, radius: float) -> CircleCollider:
        col = CircleCollider(x, z, radius)
        self.colliders.append(col)
        key = (int(math.floor(col.x / 16.0)), int(math.floor(col.z / 16.0)))
        self._col_grid.setdefault(key, []).append(col)
        return col

    def remove_collider(self, col: CircleCollider) -> None:
        try:
            self.colliders.remove(col)
        except ValueError:
            pass
        key = (int(math.floor(col.x / 16.0)), int(math.floor(col.z / 16.0)))
        bucket = self._col_grid.get(key)
        if bucket and col in bucket:
            bucket.remove(col)

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        """Return (walkable_y, is_in_water) including bridges and walkable stairs/stoops."""
        ty, wy = sample_ground_fast(x, z)
        if len(self.bridges) != self._bridge_grid_len:
            self._rebuild_bridge_grid()
        cell_bridges = self._bridge_grid.get((int(math.floor(x / 16.0)), int(math.floor(z / 16.0))))
        if cell_bridges:
            best_y: float | None = None
            for br in cell_bridges:
                by = br.height_at(x, z)
                if by is not None and by >= ty - 0.15:
                    if best_y is None or by > best_y:
                        best_y = by
            if best_y is not None:
                return best_y, False
        if ty < wy - 0.04:
            return max(ty, wy - 0.34), True
        return ty, False

    def is_clear(self, x: float, z: float, radius: float) -> bool:
        """True when a circle (`radius` <= 2) touches no solid collider and lies inside the world bounds."""
        if x > farshore.SPLIT_X:
            if farshore.clamp(x, z) != (x, z):
                return False
        elif abs(x) > WORLD_BOUND or abs(z) > WORLD_BOUND:
            return False
        cx = int(math.floor(x / 16.0))
        cz = int(math.floor(z / 16.0))
        for ix in (cx - 1, cx, cx + 1):
            for iz in (cz - 1, cz, cz + 1):
                for col in self._col_grid.get((ix, iz), ()):
                    if (x - col.x) ** 2 + (z - col.z) ** 2 < (col.radius + radius) ** 2:
                        return False
        return all(box.push_out(x, z, radius) == (x, z) for box in self._box_grid.get((cx, cz), ()))

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
        """Push entity smoothly out of nearby solid circular prop colliders & clamp to world bounds."""
        if x > farshore.SPLIT_X:
            x, z = farshore.clamp(x, z)
        else:
            x = max(-WORLD_BOUND, min(WORLD_BOUND, x))
            z = max(-WORLD_BOUND, min(WORLD_BOUND, z))
        cx = int(math.floor(x / 16.0))
        cz = int(math.floor(z / 16.0))
        grid = self._col_grid
        for ix in (cx - 1, cx, cx + 1):
            for iz in (cz - 1, cz, cz + 1):
                bucket = grid.get((ix, iz))
                if not bucket:
                    continue
                for col in bucket:
                    dx = x - col.x
                    dz = z - col.z
                    min_d = col.radius + player_radius
                    d2 = dx * dx + dz * dz
                    if d2 < min_d * min_d:
                        d = math.sqrt(d2) if d2 > 1e-8 else 1e-4
                        push = min_d - d
                        x += (dx / d) * push
                        z += (dz / d) * push
        cx = int(math.floor(x / 16.0))
        cz = int(math.floor(z / 16.0))
        box_bucket = self._box_grid.get((cx, cz))
        if box_bucket:
            # Repeat (up to 4 passes, stopping once nothing moves) so a point squeezed between adjacent or
            # overlapping boxes - e.g. a dungeon facade's mass, pillars and doorframe - settles outside all.
            for _ in range(4):
                moved = False
                for box in box_bucket:
                    nx, nz = box.push_out(x, z, player_radius)
                    if abs(nx - x) > 1e-6 or abs(nz - z) > 1e-6:
                        moved = True
                    x, z = nx, nz
                if not moved:
                    break
            else:
                # Still ping-ponging in a concave notch (e.g. pillar abutting a facade): take the nearest
                # spot that every box accepts, searched in outward rings.
                x, z = self._escape_box_cluster(x, z, player_radius, box_bucket)
        return x, z

    def resolve_collisions_3d(self, x: float, z: float, current_y: float, player_radius: float = 0.35) -> tuple[float, float]:
        """`resolve_collisions` for a walker at height `current_y`: up on the castle terrace its rails hold them in."""
        if self._terrace_deck is not None and self.on_castle_terrace(x, z, current_y, margin=1.0):
            return castle_terrace.resolve_on_terrace(x, z, *CASTLE_EXTERIOR_CENTER, player_radius)
        return self.resolve_collisions(x, z, player_radius=player_radius)

    @staticmethod
    def _escape_box_cluster(
        x: float, z: float, player_radius: float, boxes: list[BoxCollider]
    ) -> tuple[float, float]:
        def _clear(px: float, pz: float) -> bool:
            for b in boxes:
                qx, qz = b.push_out(px, pz, player_radius)
                if abs(qx - px) > 1e-6 or abs(qz - pz) > 1e-6:
                    return False
            return True

        if _clear(x, z):
            return x, z
        for ring in range(1, 61):
            r = ring * 0.1
            for k in range(24):
                a = k * (math.tau / 24.0)
                px, pz = x + math.cos(a) * r, z + math.sin(a) * r
                if _clear(px, pz):
                    return px, pz
        return x, z

    def validate_camp_spot(
        self,
        cx: float,
        cz: float,
        player_positions: list[tuple[float, float]] | None = None,
        camp_radius: float = 1.65,
    ) -> tuple[bool, str, float]:
        """Validate whether a player camp can be pitched at (cx, cz).

        Rejects water, bridge decks, steep cliffs, collisions with world objects/other camps,
        and collisions with simulated players or the local player.
        Returns `(ok, message, ground_y)`.
        """
        if farshore.is_far(cx):
            at_edge = farshore.clamp(cx, cz) != (cx, cz)
        else:
            at_edge = abs(cx) > WORLD_BOUND - 4.0 or abs(cz) > WORLD_BOUND - 4.0
        if at_edge:
            return False, "Too close to the world edge to pitch camp.", 0.0
        if farshore.is_far(cx) and farshore.in_flats(cx, cz) and sample_terrain_height(cx, cz) < farshore.flats.HIGH_TIDE + 0.2:
            return False, "The tide would take your camp here. Find ground above the high water.", 0.0

        # Check center + 4 footprint corners for dry land, no bridge decks, and non-cliff slope
        sample_pts = [
            (cx, cz),
            (cx + camp_radius, cz),
            (cx - camp_radius, cz),
            (cx, cz + camp_radius),
            (cx, cz - camp_radius),
        ]
        heights: list[float] = []
        for sx, sz in sample_pts:
            for br in self.bridges:
                if br.height_at(sx, sz) is not None:
                    return False, "Can't pitch camp on a bridge or dock!", 0.0
            ty = float(sample_terrain_height(sx, sz))
            wy = float(sample_water_level(sx, sz))
            if ty < wy + 0.08:
                return False, "Can't pitch camp on water!", 0.0
            heights.append(ty)

        center_y = heights[0]
        if (max(heights) - min(heights)) > 1.25:
            return False, "Ground is too steep here—find a flatter patch for camp!", center_y

        # Check solid world colliders (trees, cacti, boulders, cabins, existing camps, shrines)
        for col in self.colliders:
            dx = cx - col.x
            dz = cz - col.z
            min_d = col.radius + camp_radius
            if dx * dx + dz * dz < min_d * min_d:
                return False, "Too close to an object or another camp!", center_y

        # Check oriented building/wall box colliders so camps can't be pitched inside structures
        for box in self.box_colliders:
            qx, qz = box.push_out(cx, cz, camp_radius + 0.45)
            if abs(qx - cx) > 1e-4 or abs(qz - cz) > 1e-4:
                return False, "Too close to a building or wall to pitch camp!", center_y

        # Check players (both local player & simulated MMO explorers)
        if player_positions:
            for px, pz in player_positions:
                dx = cx - px
                dz = cz - pz
                if dx * dx + dz * dz < (camp_radius + 0.65) ** 2:
                    return False, "Too close to another explorer to pitch camp!", center_y

        return True, "Camp pitched!", center_y

    def register_explorer_campfire(self, fx: float, fy: float, fz: float) -> None:
        """Register an explorer-placed campfire (the only fires that grant accelerated resting HP regen)."""
        self.explorer_campfires.append((float(fx), float(fy), float(fz)))

    def unregister_explorer_campfire(self, fx: float, fz: float) -> None:
        """Remove an explorer-placed campfire when packed up or decayed."""
        self.explorer_campfires = [
            cf
            for cf in self.explorer_campfires
            if not (abs(cf[0] - float(fx)) < 0.05 and abs(cf[2] - float(fz)) < 0.05)
        ]

    def is_near_campfire(self, x: float, z: float, radius: float = 4.0) -> bool:
        """True if `(x, z)` is within `radius` units of an explorer-placed campfire (decorative world fires excluded)."""
        r2 = float(radius) * float(radius)
        for fx, _fy, fz in self.explorer_campfires:
            dx = x - fx
            dz = z - fz
            if dx * dx + dz * dz <= r2:
                return True
        return False

    def find_nearby_campfire(self, x: float, z: float, radius: float = 2.6) -> tuple[float, float, float] | None:
        """Closest outdoor campfire (world or explorer-pitched) within `radius`."""
        best = None
        best_d2 = float(radius) * float(radius)
        for fx, fy, fz in self.campfires:
            d2 = (x - fx) ** 2 + (z - fz) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = (fx, fy, fz)
        return best

    def find_nearby_overworld_npc(self, px: float, pz: float, radius: float = 3.8):
        """Return the closest stationary overworld Townsfolk/Merchant NPC within `radius`, or None."""
        best = None
        best_d2 = radius * radius
        for npc in getattr(self, "overworld_npcs", ()):
            d2 = (px - npc.x) ** 2 + (pz - npc.z) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = npc
        return best
