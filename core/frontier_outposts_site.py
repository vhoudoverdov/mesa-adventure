"""Engine-free Frontier Outpost coordinates, clearings, colliders, and interaction reach.

Single source of truth shared by `world/overworld_data.py`, `world/overworld_scene.py`,
`world/frontier_outposts_visuals.py`, `core/frontier_outposts.py`, `core/interactions.py`,
`ui/map_ui.py`, and headless unit tests — zero Ursina/Panda3D imports.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

OUTPOST_SPAWN_ID_PREFIX: str = "outpost~"

OUTPOST_STAGES: tuple[str, ...] = (
    "raider_camp",
    "bivouac",
    "waystation",
    "thriving_post",
    "sacked",
)
FRIENDLY_OUTPOST_STAGES: frozenset[str] = frozenset({"bivouac", "waystation", "thriving_post"})
ESTABLISHED_OUTPOST_STAGES: frozenset[str] = frozenset({"waystation", "thriving_post"})
HOSTILE_OUTPOST_STAGES: frozenset[str] = frozenset({"raider_camp", "sacked"})

STAGE_PRETTY: dict[str, str] = {
    "raider_camp": "Raider Encampment",
    "bivouac": "Surveyor's Bivouac",
    "waystation": "Guild Waystation",
    "thriving_post": "Thriving Frontier Post",
    "sacked": "Smoldering Sacked Post",
}


def is_outpost_monster(m: Any) -> bool:
    """True when `m` is an ephemeral raider garrison monster spawned for an overrun/sacked outpost."""
    return str(getattr(m, "id", "")).startswith(OUTPOST_SPAWN_ID_PREFIX)


@dataclass(frozen=True)
class OutpostSiteSpec:
    site_id: str
    name: str
    x: float
    z: float
    rot_deg: float
    primary_biome: str
    linked_biomes: tuple[str, ...]
    caravan_route_ids: tuple[str, ...]
    raider_species: tuple[str, str]
    default_stage: str = "bivouac"
    default_guild: str = ""
    clear_half_x: float = 4.6
    clear_half_z: float = 4.2
    # Local offsets relative to `(x, z)` rotated by `rot_deg` (Ursina `rotation_y` convention):
    # South (-Z) apron stays completely open for player walking, campfire sitting, and charter interaction.
    campfire_local: tuple[float, float] = (-1.65, -1.95)
    charter_local: tuple[float, float] = (1.65, -1.85)
    raider_locals: tuple[tuple[float, float], tuple[float, float]] = ((-1.25, -2.15), (1.35, -2.10))
    reach: float = 2.05


# Six verified flat, dry, unobstructed near-side (`x < farshore_data.SPLIT_X`) frontier sites:
# 4 spread toward the outer edges of the realm (NW, W, E, SE) + 2 along mid/inner trade corridors (SW, S-Central).
OUTPOST_SITES: tuple[OutpostSiteSpec, ...] = (
    OutpostSiteSpec(
        site_id="badlands_pass",
        name="Sunscorch Pass",
        x=-184.0,
        z=44.0,
        rot_deg=90.0,
        primary_biome="badlands",
        linked_biomes=("badlands", "fen", "mesa"),
        caravan_route_ids=("mesa_ore",),
        raider_species=("goblin", "orc"),
        default_stage="raider_camp",
    ),
    OutpostSiteSpec(
        site_id="fen_causeway",
        name="Briarwatch Gate",
        x=-158.0,
        z=174.0,
        rot_deg=0.0,
        primary_biome="dark_forest",
        linked_biomes=("dark_forest", "fen", "valley"),
        caravan_route_ids=(),
        raider_species=("forestman", "forestman"),
        default_stage="bivouac",
    ),
    OutpostSiteSpec(
        site_id="taiga_ridge",
        name="Frostpine Watch",
        x=184.0,
        z=20.0,
        rot_deg=-90.0,
        primary_biome="taiga",
        linked_biomes=("taiga", "alpine", "prairie"),
        caravan_route_ids=("taiga_hides", "alpine_herbs"),
        raider_species=("forestman", "goblin"),
        default_stage="waystation",
        default_guild="greenhand",
    ),
    OutpostSiteSpec(
        site_id="dwarven_approach",
        name="Ashgate Redoubt",
        x=-104.0,
        z=-108.0,
        rot_deg=0.0,
        primary_biome="dwarven",
        linked_biomes=("dwarven", "caldera", "mesa"),
        caravan_route_ids=("dwarven_ore",),
        raider_species=("goblin", "orc"),
        default_stage="waystation",
        default_guild="ironvein",
    ),
    OutpostSiteSpec(
        site_id="cove_waypost",
        name="Saltwind Waypost",
        x=16.0,
        z=-78.0,
        rot_deg=0.0,
        primary_biome="coast",
        linked_biomes=("coast", "mesa"),
        caravan_route_ids=("coast_fish",),
        raider_species=("pirate", "pirate"),
        default_stage="raider_camp",
    ),
    OutpostSiteSpec(
        site_id="hollow_glade",
        name="Sporelight Reach",
        x=154.0,
        z=-174.0,
        rot_deg=180.0,
        primary_biome="hollow",
        linked_biomes=("hollow", "coast"),
        caravan_route_ids=(),
        raider_species=("goblin", "skeleton"),
        default_stage="bivouac",
    ),
)

OUTPOST_SITE_BY_ID: dict[str, OutpostSiteSpec] = {s.site_id: s for s in OUTPOST_SITES}


def local_to_world(site: OutpostSiteSpec, lx: float, lz: float) -> tuple[float, float]:
    """Transform local `(lx, lz)` around `site` matching Ursina `rotation_y = site.rot_deg`."""
    if not site.rot_deg:
        return site.x + lx, site.z + lz
    r = math.radians(site.rot_deg)
    sr = math.sin(r)
    cr = math.cos(r)
    return site.x + lx * cr + lz * sr, site.z - lx * sr + lz * cr


def campfire_world_pos(site: OutpostSiteSpec) -> tuple[float, float]:
    """World `(x, z)` of the outpost's friendly hearth campfire."""
    return local_to_world(site, site.campfire_local[0], site.campfire_local[1])


def charter_world_pos(site: OutpostSiteSpec) -> tuple[float, float]:
    """World `(x, z)` of the outpost's charter notice post / war-totem."""
    return local_to_world(site, site.charter_local[0], site.charter_local[1])


def raider_world_positions(site: OutpostSiteSpec) -> tuple[tuple[float, float], tuple[float, float]]:
    """World `(x, z)` home coordinates for the 2 occupying raiders when overrun or sacked."""
    a = local_to_world(site, site.raider_locals[0][0], site.raider_locals[0][1])
    b = local_to_world(site, site.raider_locals[1][0], site.raider_locals[1][1])
    return a, b


def stage_collider_boxes(
    site: OutpostSiteSpec,
    stage: str,
) -> list[tuple[float, float, float, float, float]]:
    """Return `[(wx, wz, half_x, half_z, rot_deg), ...]` solid footprints for `site` at `stage`.

    Keeps the South (`lz < -1.1`) apron — including `campfire_local` and `charter_local` — walkable.
    """
    st = stage if stage in OUTPOST_STAGES else "bivouac"
    local_rects: list[tuple[float, float, float, float]]
    if st == "raider_camp":
        local_rects = [
            (-0.45, 0.70, 1.55, 1.20),   # spiked barricade ring & bone totem
            (1.90, 0.55, 0.86, 0.74),    # overturned looted wagon
        ]
    elif st == "bivouac":
        local_rects = [
            (-0.35, 0.78, 1.46, 1.18),   # surveyor A-frame canvas tent
            (1.85, 0.55, 0.68, 0.60),    # survey crate & pack stack
        ]
    elif st == "waystation":
        local_rects = [
            (-0.55, 0.78, 1.72, 1.42),   # timber-and-stone watchtower & palisade wing
            (2.05, 0.62, 0.82, 0.96),    # parked supply handcart & barrel rack
        ]
    elif st == "thriving_post":
        local_rects = [
            (-0.62, 0.82, 1.88, 1.48),   # ashlar masonry pavilion & watch turret
            (2.22, 0.62, 0.94, 1.10),    # guild-signature trade fixture (rack / anvil / wagon)
        ]
    else:  # "sacked"
        local_rects = [
            (-0.52, 0.78, 1.70, 1.40),   # smoldering collapsed rafters & charred plinth
            (1.95, 0.58, 0.80, 0.82),    # planted raider standard & wrecked crates
        ]

    out: list[tuple[float, float, float, float, float]] = []
    for lx, lz, hx, hz in local_rects:
        wx, wz = local_to_world(site, lx, lz)
        out.append((wx, wz, hx, hz, site.rot_deg))
    return out


def in_outpost_clearing(x: float, z: float, margin: float = 1.8) -> bool:
    """True inside any frontier outpost clearing (grown by `margin` for tree canopies)."""
    for s in OUTPOST_SITES:
        if abs(x - s.x) < s.clear_half_x + margin and abs(z - s.z) < s.clear_half_z + margin:
            return True
    return False


def nearest_outpost_site(px: float, pz: float) -> OutpostSiteSpec | None:
    """Return the closest `OutpostSiteSpec` when the player is within interaction reach of its charter post."""
    best: OutpostSiteSpec | None = None
    best_d2 = float("inf")
    for site in OUTPOST_SITES:
        cx, cz = charter_world_pos(site)
        d2 = (px - cx) ** 2 + (pz - cz) ** 2
        if d2 <= site.reach * site.reach and d2 < best_d2:
            best_d2 = d2
            best = site
    return best
