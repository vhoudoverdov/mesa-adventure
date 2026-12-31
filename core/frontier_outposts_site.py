"""Engine-free Frontier Outpost coordinates, clearings, colliders, and interaction reach.

Single source of truth shared by `world/overworld_data.py`, `world/overworld_scene.py`,
`world/frontier_outposts_visuals.py`, `core/frontier_outposts.py`, `core/interactions.py`,
`ui/map_ui.py`, and headless unit tests — zero Ursina/Panda3D imports.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from typing import Any

from core.fort_works import PlotView, plot_rects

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

MAX_FORT_TIER: int = 5

# Cumulative construction/occupation hours required to reach each tier (T1..T5).
# Players can accelerate Explorer tiers by donating supplies (+48h per delivery).
TIER_BUILD_HOURS: tuple[float, ...] = (0.0, 72.0, 192.0, 360.0, 600.0)

EXPLORER_TIER_NAMES: dict[int, str] = {
    1: "Surveyor's Bivouac",
    2: "Archer Watchpost",
    3: "Twin-Tower Waystation",
    4: "Frontier Barracks & Forge",
    5: "Regional Citadel",
}

EXPLORER_TIER_BUILDINGS: dict[int, str] = {
    1: "Canvas Tent & Hearth",
    2: "1st Archer Watchtower",
    3: "2nd Watchtower & Stables",
    4: "Barracks & Field Forge",
    5: "Stone Walls & Great Keep",
}

EXPLORER_TIER_SHORT: dict[int, str] = {
    1: "CAMP T1",
    2: "WATCH T2",
    3: "WAY T3",
    4: "FORT T4",
    5: "KEEP T5",
}

MONSTER_TIER_NAMES: dict[int, str] = {
    1: "Raider Encampment",
    2: "Totem Outpost",
    3: "Warcamp & Beast Pen",
    4: "Blood-Forge Stronghold",
    5: "Warlord's Bastion",
}

MONSTER_TIER_BUILDINGS: dict[int, str] = {
    1: "Spiked Barricades",
    2: "1st Lookout Perch & Totem",
    3: "2nd Horn Tower & Beast Pen",
    4: "Blood Forge & Shaman Altar",
    5: "Jagged Dread Bastion",
}

MONSTER_TIER_SHORT: dict[int, str] = {
    1: "RAID T1",
    2: "TOTEM T2",
    3: "WAR T3",
    4: "ALTAR T4",
    5: "BASTION T5",
}

# Biome-specific flavor for Monster T4 altar / T5 bastion architecture & Chronicle text.
BIOME_MONSTER_FLAVOR: dict[str, tuple[str, str]] = {
    "badlands": ("Sun-Scorched Totem Forge", "Canyon Warlord's Bastion"),
    "dark_forest": ("Briar Hex-Altar", "Bramble Dread-Hold"),
    "taiga": ("Frost-Bone Cairn", "Glacier Warlord's Bastion"),
    "dwarven": ("Obsidian Slag-Forge", "Ash-Iron Dread Citadel"),
    "coast": ("Wreckwood Corsair Crow's Nest", "Bilge-King's Bastion"),
    "hollow": ("Fungal Spore-Spire", "Mycelial Dread-Hold"),
    "savannah": ("Sun-Scorched Bone Altar", "Wyrm-Lord's Bastion"),
}

# Road-network adjacency graph: each outpost projects Tier 4-5 pressure onto its neighbors.
OUTPOST_ADJACENCY: dict[str, tuple[str, ...]] = {
    "badlands_pass": ("fen_causeway", "dwarven_approach"),
    "fen_causeway": ("badlands_pass", "taiga_ridge"),
    "taiga_ridge": ("fen_causeway", "hollow_glade"),
    "dwarven_approach": ("badlands_pass", "cove_waypost"),
    "cove_waypost": ("dwarven_approach", "hollow_glade"),
    "hollow_glade": ("cove_waypost", "taiga_ridge"),
    "wyrmfall_beachhead": ("ember_redoubt",),
    "ember_redoubt": ("wyrmfall_beachhead",),
}

# Maritime supply link between the near-side coast and the Far Shore beachhead.
SEA_LANE_PORT: str = "cove_waypost"
FAR_SHORE_ENTRY_SITE: str = "wyrmfall_beachhead"


def tier_for_build_hours(build_hours: float) -> int:
    """Map cumulative `build_hours` to a fort tier in `1..MAX_FORT_TIER`."""
    bh = max(0.0, float(build_hours))
    tier = 1
    for idx, req_h in enumerate(TIER_BUILD_HOURS, start=1):
        if bh >= req_h:
            tier = idx
    return min(MAX_FORT_TIER, max(1, tier))


def next_tier_progress(tier: int, build_hours: float) -> tuple[int | None, float]:
    """Return `(next_tier, progress_0_to_1)` or `(None, 1.0)` when already at max tier."""
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    if t >= MAX_FORT_TIER:
        return None, 1.0
    cur_req = TIER_BUILD_HOURS[t - 1]
    nxt_req = TIER_BUILD_HOURS[t]
    span = max(1.0, nxt_req - cur_req)
    frac = max(0.0, min(1.0, (float(build_hours) - cur_req) / span))
    return t + 1, round(frac, 3)


def outpost_tier_title(stage: str, tier: int, biome: str = "") -> str:
    """Human-readable building tier title for a fort, incorporating biome flavor at Monster T4-T5."""
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    if stage == "sacked":
        return "Smoldering Sacked Ruins"
    if stage in HOSTILE_OUTPOST_STAGES:
        if biome in BIOME_MONSTER_FLAVOR and t in (4, 5):
            return BIOME_MONSTER_FLAVOR[biome][0 if t == 4 else 1]
        return MONSTER_TIER_NAMES.get(t, "Raider Encampment")
    return EXPLORER_TIER_NAMES.get(t, "Surveyor's Bivouac")


def outpost_tier_short_tag(stage: str, tier: int) -> str:
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    if stage == "sacked":
        return "SACKED"
    if stage in HOSTILE_OUTPOST_STAGES:
        return MONSTER_TIER_SHORT.get(t, "RAID T1")
    return EXPLORER_TIER_SHORT.get(t, "CAMP T1")


def next_building_label(stage: str, tier: int, biome: str = "") -> str:
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    if t >= MAX_FORT_TIER:
        return ""
    nxt = t + 1
    if stage in HOSTILE_OUTPOST_STAGES:
        if biome in BIOME_MONSTER_FLAVOR and nxt in (4, 5):
            return BIOME_MONSTER_FLAVOR[biome][0 if nxt == 4 else 1]
        return MONSTER_TIER_BUILDINGS.get(nxt, "")
    return EXPLORER_TIER_BUILDINGS.get(nxt, "")


def is_outpost_monster(m: Any) -> bool:
    """True when `m` is an ephemeral raider garrison monster spawned for an overrun/sacked outpost."""
    return str(getattr(m, "id", "")).startswith(OUTPOST_SPAWN_ID_PREFIX)


@dataclass(frozen=True)
class GarrisonBand:
    """One regional occupying warband / pack archetype for a Frontier Outpost."""

    label: str
    species: tuple[str, ...]
    stages: tuple[str, ...] = ("sacked", "raider_camp")
    skirmish_ok: bool = True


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
    garrison_bands: tuple[GarrisonBand, ...] = ()
    default_stage: str = "bivouac"
    default_guild: str = ""
    region: str = "near"                   # "near" (x < SPLIT_X) | "far" (Far Shore, x > SPLIT_X)
    clear_half_x: float = 8.9              # covers the curtain wall and corner towers at any `rot_deg`
    clear_half_z: float = 8.9
    # Local offsets relative to `(x, z)` rotated by `rot_deg` (Ursina `rotation_y` convention):
    # South (-Z) apron stays completely open for player walking, gathering, and charter interaction.
    gather_local: tuple[float, float] = (-1.65, -1.95)
    charter_local: tuple[float, float] = (1.65, -1.85)
    raider_locals: tuple[tuple[float, float], ...] = (
        (-1.25, -2.15),
        (1.35, -2.10),
        (0.05, -2.75),
        (0.05, -1.45),
    )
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
        garrison_bands=(
            GarrisonBand("a lone Ogre Mage", ("ogre_mage",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a towering Badlands Ogre", ("ogre",), ("sacked",), skirmish_ok=False),
            GarrisonBand("an awakened Petrified Golem", ("petrified_golem",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a Goblin & Orc pair", ("goblin", "orc"), ("sacked", "raider_camp")),
            GarrisonBand("an Orc & Banner Shaman", ("orc", "banner_shaman"), ("sacked", "raider_camp")),
            GarrisonBand("an Ogre & Goblin scout", ("ogre", "goblin"), ("sacked", "raider_camp")),
            GarrisonBand("a pair of Red Salamanders", ("red_salamander", "red_salamander"), ("sacked",)),
            GarrisonBand("Ossuary Mummies & Skeletons", ("mummy", "skeleton"), ("sacked", "raider_camp")),
            GarrisonBand("a Goblin & Orc raiding party", ("goblin", "goblin", "orc"), ("sacked", "raider_camp")),
            GarrisonBand("a Goblin Sapper squad", ("goblin", "goblin", "keep_sapper"), ("sacked", "raider_camp")),
            GarrisonBand("an Orc & Banner Shaman warband", ("goblin", "orc", "banner_shaman"), ("raider_camp",)),
            GarrisonBand("a Goblin war-pack", ("goblin", "goblin", "goblin", "banner_shaman"), ("raider_camp",)),
            GarrisonBand("a full Badlands raiding crew", ("goblin", "goblin", "orc", "keep_sapper"), ("sacked", "raider_camp")),
        ),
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
        garrison_bands=(
            GarrisonBand("a territorial Brown Bear", ("brown_bear",), ("sacked",), skirmish_ok=False),
            GarrisonBand("a wandering Candelabra Wraith", ("candelabra_wraith",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a pair of Forestmen outlaws", ("forestman", "forestman"), ("sacked", "raider_camp")),
            GarrisonBand("a Forestman & Brown Bear", ("forestman", "brown_bear"), ("sacked", "raider_camp")),
            GarrisonBand("a Cultist & Acolyte", ("cultist", "acolyte"), ("sacked", "raider_camp")),
            GarrisonBand("a Plague-Mask Scavenger & Wyrd-Hound", ("plague_scavenger", "wyrd_hound"), ("sacked", "raider_camp")),
            GarrisonBand("a Fen Salamander & Rotten stalker", ("red_salamander", "rotten"), ("sacked",)),
            GarrisonBand("a Forestman bandit trio", ("forestman", "forestman", "forestman"), ("sacked", "raider_camp")),
            GarrisonBand("Forestmen & a woodland Badger", ("forestman", "forestman", "badger"), ("sacked", "raider_camp")),
            GarrisonBand("a Chapel Cultist coven", ("cultist", "acolyte", "censer_bearer"), ("raider_camp",)),
            GarrisonBand("a Cinderstead hound pack", ("wyrd_hound", "wyrd_hound", "plague_scavenger"), ("sacked", "raider_camp")),
            GarrisonBand("a Briarwatch outlaw band", ("forestman", "forestman", "forestman", "goblin"), ("raider_camp",)),
            GarrisonBand("a Fen undead horde", ("zombie", "rotten", "ghost", "cultist"), ("sacked", "raider_camp")),
        ),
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
        garrison_bands=(
            GarrisonBand("a lone Alpine Yeti Stalker", ("yeti",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a ferocious Boreal Bear", ("bear",), ("sacked",), skirmish_ok=False),
            GarrisonBand("a Forestman & Goblin pair", ("forestman", "goblin"), ("sacked", "raider_camp")),
            GarrisonBand("a prowling Snow Wolf pair", ("snow_wolf", "snow_wolf"), ("sacked", "raider_camp")),
            GarrisonBand("a Boreal Bear & Snow Wolf", ("bear", "snow_wolf"), ("sacked", "raider_camp")),
            GarrisonBand("an Orc & Banner Shaman", ("orc", "banner_shaman"), ("raider_camp",)),
            GarrisonBand("a Snow Wolf pack", ("snow_wolf", "snow_wolf", "snow_wolf"), ("sacked", "raider_camp")),
            GarrisonBand("a Forestman & Goblin skirmish band", ("forestman", "goblin", "goblin"), ("sacked", "raider_camp")),
            GarrisonBand("a Yeti & Snow Wolf pack", ("yeti", "snow_wolf", "snow_wolf"), ("raider_camp",)),
            GarrisonBand("Alpine raiders & a Snow Wolf", ("goblin", "orc", "snow_wolf"), ("sacked", "raider_camp")),
            GarrisonBand("a large Snow Wolf hunting pack", ("snow_wolf", "snow_wolf", "snow_wolf", "forestman"), ("sacked", "raider_camp")),
            GarrisonBand("a Taiga raider warband", ("goblin", "goblin", "forestman", "banner_shaman"), ("raider_camp",)),
        ),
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
        garrison_bands=(
            GarrisonBand("a rogue Runeforge Sentinel", ("runeforge_sentinel",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a solitary Cobalt Demon", ("cobalt_demon",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a Goblin & Orc pair", ("goblin", "orc"), ("sacked", "raider_camp")),
            GarrisonBand("an Orc & Goblin Sapper", ("orc", "keep_sapper"), ("sacked", "raider_camp")),
            GarrisonBand("a pair of Zombie Dwarves", ("zombie_dwarf", "zombie_dwarf"), ("sacked", "raider_camp")),
            GarrisonBand("a Magma ooze & Soot Imp", ("magma", "soot_imp"), ("sacked",)),
            GarrisonBand("an Orc & Banner Shaman", ("orc", "banner_shaman"), ("sacked", "raider_camp")),
            GarrisonBand("a Caldera Goblin & Orc trio", ("goblin", "goblin", "orc"), ("sacked", "raider_camp")),
            GarrisonBand("a Sapper & Banner Shaman crew", ("goblin", "keep_sapper", "banner_shaman"), ("raider_camp",)),
            GarrisonBand("Zombie Dwarves & a Soot Imp", ("zombie_dwarf", "zombie_dwarf", "soot_imp"), ("sacked", "raider_camp")),
            GarrisonBand("Caldera Imps & a Magma ooze", ("soot_imp", "brimstone_imp", "magma"), ("sacked", "raider_camp")),
            GarrisonBand("a Goblin Sapper warband", ("goblin", "goblin", "goblin", "keep_sapper"), ("sacked", "raider_camp")),
            GarrisonBand("an Ashgate siege party", ("goblin", "orc", "zombie_dwarf", "banner_shaman"), ("raider_camp",)),
        ),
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
        garrison_bands=(
            GarrisonBand("a hulking Barnacled Hulk", ("barnacled_hulk",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a solitary Sea Hag", ("sea_hag",), ("sacked",), skirmish_ok=False),
            GarrisonBand("a pair of Cove Pirates", ("pirate", "pirate"), ("sacked", "raider_camp")),
            GarrisonBand("a Pirate & Sea Hag", ("pirate", "sea_hag"), ("sacked", "raider_camp")),
            GarrisonBand("a pair of Drowned Deckhands", ("drowned_deckhand", "drowned_deckhand"), ("sacked", "raider_camp")),
            GarrisonBand("a Barnacled Hulk & Seaweed ooze", ("barnacled_hulk", "seaweed"), ("sacked", "raider_camp")),
            GarrisonBand("a Pirate boarding crew", ("pirate", "pirate", "pirate"), ("sacked", "raider_camp")),
            GarrisonBand("Pirates & a Sea Hag", ("pirate", "pirate", "sea_hag"), ("sacked", "raider_camp")),
            GarrisonBand("Drowned Deckhands & a Pirate", ("drowned_deckhand", "drowned_deckhand", "pirate"), ("sacked", "raider_camp")),
            GarrisonBand("a smuggler raiding party", ("pirate", "goblin", "seaweed"), ("sacked",)),
            GarrisonBand("a full Pirate & Sea Hag crew", ("pirate", "pirate", "pirate", "sea_hag"), ("raider_camp",)),
            GarrisonBand("a ghost-ship boarding party", ("drowned_deckhand", "drowned_deckhand", "pirate", "pirate"), ("sacked", "raider_camp")),
        ),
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
        garrison_bands=(
            GarrisonBand("a haunting Echo Shade", ("echo_shade",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a lone Undead Cleric", ("undead_cleric",), ("sacked",), skirmish_ok=False),
            GarrisonBand("a Goblin & Skeleton pair", ("goblin", "skeleton"), ("sacked", "raider_camp")),
            GarrisonBand("a pair of aggressive Mushrooms", ("mushroom", "mushroom"), ("sacked", "raider_camp")),
            GarrisonBand("a Skeleton & Undead Mage", ("skeleton", "mage"), ("sacked", "raider_camp")),
            GarrisonBand("an Ectoplasm & Ghost", ("ectoplasm", "ghost"), ("sacked", "raider_camp")),
            GarrisonBand("a Pirate & Sea Hag", ("pirate", "sea_hag"), ("sacked", "raider_camp")),
            GarrisonBand("Goblins & a Skeleton", ("goblin", "goblin", "skeleton"), ("sacked", "raider_camp")),
            GarrisonBand("Skeletons & an Undead Cleric", ("skeleton", "skeleton", "undead_cleric"), ("raider_camp",)),
            GarrisonBand("Hollow Mushrooms & Ectoplasm", ("mushroom", "mushroom", "ectoplasm"), ("sacked", "raider_camp")),
            GarrisonBand("a Hollow haunting pack", ("goblin", "pirate", "ghost"), ("sacked", "raider_camp")),
            GarrisonBand("a Goblin & Skeleton warband", ("goblin", "goblin", "skeleton", "mage"), ("raider_camp",)),
            GarrisonBand("a Sporelight swarm", ("mushroom", "mushroom", "goblin", "ectoplasm"), ("sacked", "raider_camp")),
        ),
        default_stage="bivouac",
    ),
)

# Two verified flat, dry, unobstructed Far Shore (`x > farshore_data.SPLIT_X`) frontier footholds (level 60+).
FAR_SHORE_OUTPOST_SITES: tuple[OutpostSiteSpec, ...] = (
    OutpostSiteSpec(
        site_id="wyrmfall_beachhead",
        name="Wyrmfall Beachhead",
        x=1954.0,
        z=-22.0,
        rot_deg=0.0,
        primary_biome="savannah",
        linked_biomes=("savannah", "farshore"),
        caravan_route_ids=(),
        raider_species=("scavenger", "ember_cobra"),
        garrison_bands=(
            GarrisonBand("a charging Ironhorn bull", ("ironhorn",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a Scavenger pack", ("scavenger", "scavenger"), ("sacked", "raider_camp")),
            GarrisonBand("an Ember Cobra pair", ("ember_cobra", "ember_cobra"), ("sacked", "raider_camp")),
            GarrisonBand("Scavengers & an Ember Cobra", ("scavenger", "scavenger", "ember_cobra"), ("sacked", "raider_camp")),
            GarrisonBand("a Grass Python & Scavenger pack", ("grass_python", "scavenger", "scavenger"), ("sacked", "raider_camp")),
            GarrisonBand("an Ironhorn & Ember Cobra warband", ("ironhorn", "ember_cobra", "scavenger"), ("raider_camp",)),
            GarrisonBand("a full Wyrmfall predatory pack", ("ironhorn", "ember_cobra", "scavenger", "grass_python"), ("raider_camp",)),
        ),
        default_stage="raider_camp",
        region="far",
    ),
    OutpostSiteSpec(
        site_id="ember_redoubt",
        name="Ember Redoubt",
        x=2068.0,
        z=28.0,
        rot_deg=180.0,
        primary_biome="savannah",
        linked_biomes=("savannah", "farshore"),
        caravan_route_ids=(),
        raider_species=("ironhorn", "grass_python"),
        garrison_bands=(
            GarrisonBand("a brooding Grass Python", ("grass_python",), ("sacked", "raider_camp"), skirmish_ok=False),
            GarrisonBand("a pair of Scavengers", ("scavenger", "scavenger"), ("sacked", "raider_camp")),
            GarrisonBand("an Ember Cobra & Grass Python", ("ember_cobra", "grass_python"), ("sacked", "raider_camp")),
            GarrisonBand("a Savannah raiding pack", ("scavenger", "scavenger", "grass_python"), ("sacked", "raider_camp")),
            GarrisonBand("an Ironhorn & Ember Cobra pair", ("ironhorn", "ember_cobra", "ember_cobra"), ("raider_camp",)),
            GarrisonBand("an Ember Savannah war-pack", ("ironhorn", "ironhorn", "ember_cobra", "scavenger"), ("raider_camp",)),
        ),
        default_stage="raider_camp",
        region="far",
    ),
)

ALL_OUTPOST_SITES: tuple[OutpostSiteSpec, ...] = OUTPOST_SITES + FAR_SHORE_OUTPOST_SITES
OUTPOST_SITE_BY_ID: dict[str, OutpostSiteSpec] = {s.site_id: s for s in ALL_OUTPOST_SITES}


def is_far_site(site_id: str) -> bool:
    """True when `site_id` is a Far Shore foothold (`region == 'far'`)."""
    spec = OUTPOST_SITE_BY_ID.get(str(site_id))
    return spec is not None and spec.region == "far"


def local_to_world(site: OutpostSiteSpec, lx: float, lz: float) -> tuple[float, float]:
    """Transform local `(lx, lz)` around `site` matching Ursina `rotation_y = site.rot_deg`."""
    if not site.rot_deg:
        return site.x + lx, site.z + lz
    r = math.radians(site.rot_deg)
    sr = math.sin(r)
    cr = math.cos(r)
    return site.x + lx * cr + lz * sr, site.z - lx * sr + lz * cr


def gather_world_pos(site: OutpostSiteSpec) -> tuple[float, float]:
    """World `(x, z)` of the open front-apron spot where visiting explorers gather."""
    return local_to_world(site, site.gather_local[0], site.gather_local[1])


def charter_world_pos(site: OutpostSiteSpec) -> tuple[float, float]:
    """World `(x, z)` of the outpost's charter notice post / war-totem."""
    return local_to_world(site, site.charter_local[0], site.charter_local[1])


def raider_world_positions(
    site: OutpostSiteSpec,
    count: int | None = None,
) -> tuple[tuple[float, float], ...]:
    """World `(x, z)` home coordinates for occupying raiders on the open South apron.

    - `count is None`: returns every configured apron slot for `site` (useful for walkability checks).
    - `count == 1`: centers the lone guardian squarely in front of the camp/ruins.
    - `count >= 2`: uses the first `count` apron slots in `site.raider_locals`.
    """
    if count is None:
        return tuple(local_to_world(site, lx, lz) for lx, lz in site.raider_locals)
    n = max(1, int(count))
    if n == 1:
        return (local_to_world(site, 0.05, -2.15),)
    out: list[tuple[float, float]] = []
    base = site.raider_locals
    for i in range(n):
        lx, lz = base[i % len(base)]
        if i >= len(base):
            ring = (i // len(base))
            lx += (0.55 if i % 2 == 0 else -0.55) * ring
            lz -= 0.45 * ring
        out.append(local_to_world(site, lx, lz))
    return tuple(out)


def _site_crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def pick_garrison_band(
    site: OutpostSiteSpec,
    *,
    stage: str = "raider_camp",
    serial: int = 1,
    seed: int = 0,
    tier: int = 1,
) -> GarrisonBand:
    """Deterministically select a regional occupying warband (1..4 enemies) for `site`.

    Varies across `occupation_serial`, `stage` (`sacked` vs `raider_camp`), `tier` (1..5),
    and world `seed` using `zlib.crc32` (never `hash()`). Higher Monster tiers prefer
    larger regional warbands (`tier >= 3` -> 3..4 foes, `tier >= 5` -> 4-foe Warlord bands).
    """
    pool = [b for b in site.garrison_bands if stage in b.stages]
    if not pool:
        pool = list(site.garrison_bands)
    if not pool:
        return GarrisonBand("local raiders", tuple(site.raider_species))
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    if stage == "raider_camp" and t >= 5:
        heavy = [b for b in pool if len(b.species) >= 4]
        if heavy:
            pool = heavy
    elif stage == "raider_camp" and t >= 3:
        mid = [b for b in pool if len(b.species) >= 3]
        if mid:
            pool = mid
    idx = _site_crc(f"gar|{int(seed)}|{site.site_id}|{int(serial)}|{stage}|{t}") % len(pool)
    return pool[idx]


def pick_skirmish_raiders(
    site: OutpostSiteSpec,
    *,
    serial: int = 1,
    n_explorers: int = 2,
    seed: int = 0,
    tier: int = 1,
) -> GarrisonBand:
    """Deterministically select a regional raiding party (2..4 enemies) for a live skirmish."""
    pool = [b for b in site.garrison_bands if b.skirmish_ok and len(b.species) >= 2]
    if not pool:
        pool = [b for b in site.garrison_bands if len(b.species) >= 2]
    if not pool:
        return GarrisonBand("local raiders", tuple(site.raider_species))
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    # Bias toward larger bands when 3 explorers rally or fort is Tier 3+, while keeping variety
    if n_explorers >= 3 or t >= 3:
        preferred = [b for b in pool if len(b.species) >= 3]
        if preferred and (_site_crc(f"sksz|{int(seed)}|{site.site_id}|{int(serial)}|{t}") % 4 != 0):
            pool = preferred
    idx = _site_crc(f"skband|{int(seed)}|{site.site_id}|{int(serial)}|{t}") % len(pool)
    return pool[idx]


def garrison_level_fractions(
    count: int,
    *,
    tier: int = 1,
    sabotaged: bool = False,
) -> tuple[float, ...]:
    """Return local level-band fractions `[0..1]` scaled by pack size and Monster fort tier."""
    n = max(1, int(count))
    if n == 1:
        base: tuple[float, ...] = (0.76,)
    elif n == 2:
        base = (0.35, 0.60)
    elif n == 3:
        base = (0.22, 0.44, 0.64)
    elif n == 4:
        base = (0.14, 0.30, 0.46, 0.60)
    else:
        step = 0.45 / max(1, n - 1)
        base = tuple(round(0.12 + step * i, 3) for i in range(n))
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    bonus = max(0, t - 2) * (0.03 if sabotaged else 0.07)
    if bonus <= 0.0:
        return base
    return tuple(round(min(0.98, f + bonus), 3) for f in base)


# --- Fort enclosure (walls, gate and towers ringing the courtyard) ----------------------------------------
# Local footprint. The South gate faces the approach; the smaller East and West gates are barred shut.
WALL_HALF_X: float = 6.6
WALL_SOUTH_Z: float = -7.6   # far enough out that the gate never hides the yard from a camera behind it
WALL_NORTH_Z: float = 5.75
GATE_HALF_W: float = 1.9
SIDE_GATE_Z: float = -2.2
SIDE_GATE_HALF_W: float = 1.3


@dataclass(frozen=True)
class WallRun:
    """One straight stretch of wall from `a` to `b` along `axis` ("x" or "z"), centred on `at` across it."""

    axis: str
    at: float
    a: float
    b: float
    outward: float   # -1 / +1: which way along the other axis is outside


@dataclass(frozen=True)
class FortEnclosure:
    """Walls and towers for one fort; the 3D model and the colliders are both built from this."""

    level: int                                       # 1 corner stakes, 2 palisade, 3 timber fort, 4 stone fort
    hostile: bool
    half_thick: float
    runs: tuple[WallRun, ...]
    corner_towers: tuple[tuple[float, float], ...]
    corner_half: float
    gate_towers: tuple[tuple[float, float], ...]
    gate_half: float
    side_gates: tuple[tuple[float, float], ...]      # barred gates in the side walls: `(x, outward)` at `SIDE_GATE_Z`

    def collider_rects(self) -> list[tuple[float, float, float, float]]:
        rects: list[tuple[float, float, float, float]] = []
        for r in self.runs:
            mid, half = (r.a + r.b) * 0.5, (r.b - r.a) * 0.5
            rects.append((mid, r.at, half, self.half_thick) if r.axis == "x" else (r.at, mid, self.half_thick, half))
        rects.extend((x, z, self.corner_half, self.corner_half) for x, z in self.corner_towers)
        rects.extend((x, z, self.gate_half, self.gate_half) for x, z in self.gate_towers)
        # Overlaps the wall ends a little so no gap is left beside the posts
        rects.extend((x, SIDE_GATE_Z, self.half_thick, SIDE_GATE_HALF_W + 0.3) for x, _o in self.side_gates)
        return rects


def fort_enclosure(stage: str, tier: int) -> FortEnclosure | None:
    """Walls for `(stage, tier)`: corner stakes at T2, a palisade at T3, a towered timber fort at T4, stone at T5."""
    level = max(1, min(MAX_FORT_TIER, int(tier))) - 1
    if level == 0 or stage not in ("waystation", "thriving_post", "raider_camp"):
        return None
    w, s, n = WALL_HALF_X, WALL_SOUTH_Z, WALL_NORTH_Z
    if level == 1:
        arm = 2.2
        runs = [WallRun("x", z, x0, x0 + arm, o) for z, o in ((s, -1.0), (n, 1.0)) for x0 in (-w, w - arm)]
        runs += [WallRun("z", x, z0, z0 + arm, o) for x, o in ((-w, -1.0), (w, 1.0)) for z0 in (s, n - arm)]
    else:
        runs = [
            WallRun("x", s, -w, -GATE_HALF_W, -1.0),
            WallRun("x", s, GATE_HALF_W, w, -1.0),
            WallRun("x", n, -w, w, 1.0),
        ]
        for x, o in ((-w, -1.0), (w, 1.0)):
            runs.append(WallRun("z", x, s, SIDE_GATE_Z - SIDE_GATE_HALF_W, o))
            runs.append(WallRun("z", x, SIDE_GATE_Z + SIDE_GATE_HALF_W, n, o))
    corner_half = {3: 0.75, 4: 1.15}.get(level, 0.0)
    gate_half = {2: 0.22, 3: 0.40, 4: 0.95}.get(level, 0.0)
    corners = tuple((x, z) for x in (-w, w) for z in (s, n)) if corner_half else ()
    gates = tuple((sx * (GATE_HALF_W + gate_half), s) for sx in (-1.0, 1.0)) if gate_half else ()
    return FortEnclosure(
        level=level,
        hostile=stage == "raider_camp",
        half_thick=0.36 if level == 4 else 0.17,
        runs=tuple(runs),
        corner_towers=corners,
        corner_half=corner_half,
        gate_towers=gates,
        gate_half=gate_half,
        side_gates=((-w, -1.0), (w, 1.0)) if level >= 2 else (),
    )


def stage_collider_boxes(
    site: OutpostSiteSpec,
    stage: str,
    tier: int = 1,
    plots: tuple[PlotView, ...] = (),
) -> list[tuple[float, float, float, float, float]]:
    """Return `[(wx, wz, half_x, half_z, rot_deg), ...]` solid footprints for `site` at `(stage, tier)`.

    Keeps the South (`lz < -1.1`) apron — including `gather_local` and `charter_local` — walkable.
    """
    st = stage if stage in OUTPOST_STAGES else "bivouac"
    t = max(1, min(MAX_FORT_TIER, int(tier)))
    local_rects: list[tuple[float, float, float, float]]
    if st == "raider_camp":
        local_rects = [
            (-0.45, 0.70, 1.55, 1.20),   # spiked barricade ring & bone totem
            (1.90, 0.55, 0.86, 0.74),    # overturned looted wagon
        ]
        if t >= 2:
            local_rects.append((-2.65, 1.45, 0.72, 0.72))   # T2 lookout perch & hex totem
        if t >= 3:
            local_rects.append((2.45, 2.05, 0.86, 0.78))    # T3 war-horn tower & beast pen
        if t >= 4:
            local_rects.append((-2.85, -0.20, 0.68, 0.62))  # T4 blood forge / shaman altar
        if t >= 5:
            local_rects.append((-0.45, 4.15, 1.80, 1.20))   # T5 warlord's dread bastion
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
        if t >= 3:
            local_rects.append((2.25, 2.45, 0.92, 0.82))    # T3 2nd watchtower & stables
    elif st == "thriving_post":
        local_rects = [
            (-0.62, 0.82, 1.88, 1.48),   # ashlar masonry pavilion & watch turret
            (2.22, 0.62, 0.94, 1.10),    # guild-signature trade fixture (rack / anvil / wagon)
        ]
        if t >= 4:
            local_rects.append((-3.25, 2.05, 0.96, 0.96))   # T4 frontier barracks & field forge
        if t >= 5:
            local_rects.append((-0.62, 4.15, 1.76, 1.16))   # T5 great keep
    else:  # "sacked"
        local_rects = [
            (-0.52, 0.78, 1.70, 1.40),   # smoldering collapsed rafters & charred plinth
            (1.95, 0.58, 0.80, 0.82),    # planted raider standard & wrecked crates
        ]

    enclosure = fort_enclosure(st, t)
    if enclosure is not None:
        local_rects.extend(enclosure.collider_rects())
    local_rects.extend(plot_rects(plots))

    out: list[tuple[float, float, float, float, float]] = []
    for lx, lz, hx, hz in local_rects:
        wx, wz = local_to_world(site, lx, lz)
        out.append((wx, wz, hx, hz, site.rot_deg))
    return out


# The wood (West, -X) and the ore field (East, +X) every fort was placed between: local `|x|` and `z` extents.
FIELD_X: tuple[float, float] = (11.2, 21.4)
FIELD_Z: tuple[float, float] = (-9.4, 6.8)


def world_to_local(site: OutpostSiteSpec, x: float, z: float) -> tuple[float, float]:
    """Inverse of `local_to_world`."""
    r = math.radians(site.rot_deg)
    dx, dz = x - site.x, z - site.z
    return dx * math.cos(r) - dz * math.sin(r), dx * math.sin(r) + dz * math.cos(r)


def in_outpost_clearing(x: float, z: float, margin: float = 1.8) -> bool:
    """True inside any frontier outpost clearing or its wood and ore field (grown by `margin` for tree canopies)."""
    for s in ALL_OUTPOST_SITES:
        dx, dz = abs(x - s.x), abs(z - s.z)
        if dx < s.clear_half_x + margin and dz < s.clear_half_z + margin:
            return True
        if max(dx, dz) < FIELD_X[1] + margin:
            lx, lz = world_to_local(s, x, z)
            if abs(lx) < FIELD_X[1] + margin and FIELD_Z[0] - margin < lz < FIELD_Z[1] + margin:
                return True
    return False


def nearest_outpost_site(px: float, pz: float, reach: float | None = None) -> OutpostSiteSpec | None:
    """Return the closest `OutpostSiteSpec` when the player is within interaction reach of its charter post
    (`reach` overrides the site's own)."""
    best: OutpostSiteSpec | None = None
    best_d2 = float("inf")
    for site in ALL_OUTPOST_SITES:
        cx, cz = charter_world_pos(site)
        d2 = (px - cx) ** 2 + (pz - cz) ** 2
        if d2 <= (reach or site.reach) ** 2 and d2 < best_d2:
            best_d2 = d2
            best = site
    return best
