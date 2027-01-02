"""Engine-agnostic roguelike 25-room dungeon graph & room data for the Sunken Sun Tomb.

Generates a guaranteed-connected graph of 25 Indiana Jones-styled tomb rooms:
  - Each room has 1 to 4 cardinal doors (`N`, `S`, `E`, `W`) connected bidirectionally
    to other rooms in the dungeon (so walking North enters the next room from the South).
  - Room 0 is always the Sunlit Entry Vestibule whose South (`S`) doorway exits back
    to Red-Rock Mesa.
  - The deepest room from the entrance is always the Grand Sanctum of the Sun Idol.
  - Includes clean architectural hooks (`archetype`, `center_feature`, `puzzle_slot`,
    `ore_deposits`) so room-specific puzzles, traps, and encounters plug straight in later.
"""
from __future__ import annotations

import math
import random
import zlib
from dataclasses import dataclass, field

from assets.monsters import DEFAULT_LOCKED_CHEST_TRAP, Monster, spawn_monster
from assets.monsters.tomb_bosses import TOMB_BOSS_BY_THEME
from assets.professions.mining import OreDeposit
from core.living_dungeons import INFESTATION_SUFFIX
from world.indoor_cutaway import CUTAWAY_MARGIN
from world.overworld_data import CircleCollider
from world.tomb_layouts import (
    HIGH_LEDGE_Y,
    FloorZoneSpec,
    FocalFeatureSpec,
    GrateBarrierSpec,
    PillarSpec,
    RoomInteractiveSpec,
    WallFeatureSpec,
    WallSconceSpec,
    build_mobility_feature,
    choose_room_shape,
    collect_layout_colliders,
    generate_room_layout,
    sample_floor_zones,
)


OVERWORLD_EXIT_ID = -1
LOCKED_CHEST_ROOM_CHANCE: float = 0.08
CARDINAL_DIRS: tuple[str, ...] = ("N", "S", "E", "W")
# Extra headroom added to every generated dungeon room's ceiling so the isometric-only camera can orbit inside.
INDOOR_CEIL_RAISE: float = 10.0

DIR_OPPOSITE: dict[str, str] = {"N": "S", "S": "N", "E": "W", "W": "E"}
DIR_LABELS: dict[str, str] = {"N": "North", "S": "South", "E": "East", "W": "West"}
DIR_OFFSETS: dict[str, tuple[int, int]] = {
    "N": (0, 1),
    "S": (0, -1),
    "E": (1, 0),
    "W": (-1, 0),
}
DIR_FACING_INWARD_DEG: dict[str, float] = {
    # Facing direction when ENTERING a room through its `entry_dir` doorway
    "S": 0.0,     # entered from South wall -> face North (+Z)
    "N": 180.0,   # entered from North wall -> face South (-Z)
    "W": 90.0,    # entered from West wall  -> face East (+X)
    "E": -90.0,   # entered from East wall  -> face West (-X)
}

# Subtle warm sandstone palette variants (dark, mid, warm) keeping a cohesive Indiana Jones theme
_TOMB_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((104, 76, 54), (138, 102, 70), (164, 122, 82)),  # classic golden sandstone
    ((112, 72, 56), (148, 96, 70), (176, 118, 84)),   # terracotta mesa stone
    ((96, 78, 58),  (128, 106, 78), (156, 130, 94)),  # weathered desert limestone
    ((94, 70, 54),  (124, 92, 66),  (150, 112, 78)),  # deep bronze crypt sandstone
)

# Cool subterranean slate, forged bronze-basalt, and mithril-shale palettes for Echoing Caverns
_CAVERN_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((46, 54, 68),  (70, 82, 100),  (98, 112, 134)),   # deep iron-slate runeforge hall
    ((44, 58, 66),  (66, 88, 98),   (92, 118, 130)),   # mithril-veined glacial shale
    ((54, 52, 64),  (80, 78, 96),   (110, 106, 126)),  # soot-warmed smelter granite
    ((48, 58, 58),  (72, 88, 86),   (100, 118, 114)),  # bronze-patina cavern basalt
)

# The Ossuary palettes (sun-bleached fossil sandstone, petrified wood-slate, warm bone limestone)
_OSSUARY_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((94, 80, 66),  (136, 118, 96), (178, 162, 138)),  # petrified sandstone & bone
    ((84, 74, 66),  (122, 108, 94), (166, 152, 134)),  # fossilized timber-slate
    ((102, 86, 68), (146, 126, 102), (188, 170, 142)), # sun-bleached ochre crypt
    ((88, 78, 68),  (128, 114, 98), (172, 158, 136)),  # amber-veined bone stone
)

# Ruined castle-in-disrepair palettes (weathered ashlar grey, mossy keep slate, cracked fortress stone)
_KEEP_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((64, 62, 60),  (92, 88, 84),   (122, 116, 108)),  # weathered castle ashlar
    ((58, 62, 58),  (84, 90, 82),   (112, 118, 106)),  # mossy ruined keep stone
    ((68, 60, 56),  (98, 86, 78),   (128, 114, 102)),  # sun-bleached badlands fortress
    ((56, 56, 62),  (82, 82, 90),   (110, 110, 118)),  # darkened dungeon slate
)

# Coastal sea-cavern palettes for Smuggler's Grotto (wet coral limestone, sea-moss slate, sandy tidal rock)
_GROTTO_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((54, 72, 76),  (78, 102, 106), (108, 134, 136)),  # tidal limestone & sea-mist
    ((62, 74, 66),  (88, 106, 94),  (118, 138, 122)),  # sea-moss coastal rock
    ((74, 70, 62),  (108, 100, 86), (138, 128, 108)),  # damp sandstone sea-cave
    ((48, 66, 78),  (70, 96, 112),  (96, 126, 144)),   # deep cove slate
)

# Metallic space-technology palettes for Astral Realm (crisp neutral steel, brushed silver-gray, orbital titanium)
_ASTRAL_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((78, 84, 92),  (116, 122, 130), (154, 160, 168)),  # brushed titanium gray
    ((70, 76, 84),  (108, 114, 122), (146, 152, 160)),  # starship hull steel
    ((84, 88, 96),  (124, 128, 136), (162, 166, 174)),  # orbital chrome alloy
    ((74, 80, 88),  (112, 118, 126), (150, 156, 164)),  # deckplate gunmetal
)

# Forsaken Chapel palettes: pale Crownwatch white-limestone aesthetic muted by creeping shadow
_CHAPEL_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((134, 138, 152), (188, 192, 204), (218, 220, 228)),  # weathered pale limestone
    ((124, 128, 144), (178, 182, 196), (210, 212, 222)),  # ash-dusted marble
    ((130, 134, 146), (184, 188, 198), (216, 218, 226)),  # moonlit nave stone
    ((120, 126, 142), (174, 180, 194), (206, 210, 222)),  # cold slate-white cloister
)

# Desecrated Fane palettes: dark waterlogged belfry granite, moldering swamp-slate & uncanny obsidian gloom
_FANE_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((28, 34, 34),  (44, 52, 50),  (64, 72, 68)),   # waterlogged belfry granite
    ((26, 30, 38),  (42, 46, 56),  (62, 66, 78)),   # astral-touched crypt slate
    ((32, 36, 30),  (48, 54, 44),  (68, 74, 60)),   # moldering marsh monument stone
    ((24, 32, 34),  (38, 48, 50),  (58, 68, 70)),   # drowned cloister basalt
)

_FANE_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Drowned Narthex",),
    "sun_sanctum": ("Sanctum of the Drowned Star",),
    "pillared_hall": (
        "Cloister of Inverted Bells",
        "Flooded Nave of Stone",
        "Gallery of Silent Chimes",
        "Belfry of the False Star",
        "Mire-Choked Colonnade",
        "Aisle of Weeping Chains",
    ),
    "sunken_mosaic": (
        "Sunken Handbell Rotunda",
        "Resonance Crossing",
        "Flooded Choir Floor",
        "Drowned Sigil Court",
        "Stagnant Bell-Ring Crossing",
        "Astral-Rift Rotunda",
    ),
    "obelisk_chamber": (
        "Monolith Belfry Base",
        "Cracked Spire Crossing",
        "Obsidian Chime Chamber",
        "Tower of the Fallen Shard",
        "Hushed Belfry Vault",
        "Drowned Resonance Spire",
    ),
    "catacomb_vault": (
        "Bell-Keepers' Reliquary",
        "Submerged Vestry",
        "Root-Bound Chime Crypt",
        "Altar of Rusted Iron",
        "Sunken Censer Vault",
        "Desecrated Cloister Niche",
    ),
    "oasis_grotto": (
        "Stagnant Resonance Basin",
        "Black-Water Cistern",
        "Flooded Bell-Pit",
        "Mire-Choked Baptistery",
        "Drowned Reflection Pool",
        "Abyssal Swamp Well",
    ),
}

# Crownwatch Catacombs palettes: cold soot-black royal crypt masonry with a faint verdigris sickness
_CATACOMB_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((30, 32, 34), (48, 52, 54), (70, 76, 76)),   # soot-blackened royal ashlar
    ((26, 30, 32), (44, 50, 52), (66, 74, 74)),   # damp verdigris-streaked granite
    ((34, 34, 36), (52, 54, 58), (76, 78, 82)),   # cold ossuary slate
    ((28, 34, 30), (44, 54, 48), (64, 76, 68)),   # moss-choked burial stone
)

# Valor palettes: immaculate sun-gilded ivory limestone, warm cream marble & alabaster
_VALOR_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((168, 152, 126), (214, 198, 168), (238, 224, 194)),   # warm golden-hour limestone
    ((176, 158, 130), (222, 206, 176), (244, 230, 200)),   # sunlit ivory marble
    ((162, 148, 128), (206, 192, 166), (234, 220, 192)),   # pale cathedral travertine
    ((174, 154, 122), (218, 200, 164), (242, 226, 188)),   # gilded amber alabaster
)

_VALOR_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Grand Foyer of Valor",),
    "sun_sanctum": ("Sovereign Sanctum",),
    "pillared_hall": (
        "Gilded Banqueting Hall",
        "Colonnade of Sentinels",
        "Sunbeam Gallery",
        "Grand Dining Hall",
        "Hall of Trophies",
        "Ivory Processional",
    ),
    "sunken_mosaic": (
        "Sunlit Rotunda",
        "Heraldic Salon",
        "Marble Reception Hall",
        "The Quiet Parlor",
        "Court of Golden Light",
        "High Lord's Drawing Room",
    ),
    "obelisk_chamber": (
        "Gallery of the Spire",
        "Sunward Nave",
        "Chandelier Salon",
        "High Terrace Parlor",
        "Estate Conservatory",
        "Chamber of Stillness",
    ),
    "catacomb_vault": (
        "Gilded Wine & Silver Hall",
        "Lord's Trophy Salon",
        "Velvet Gallery",
        "Quiet Hearth Room",
        "Tapestry Chamber",
        "Solarium Antechamber",
    ),
    "oasis_grotto": (
        "Alabaster Court",
        "Golden Hour Gallery",
        "The Silent Banquet Room",
        "Sun-Drenched Vestibule",
        "Marble Hearth Salon",
        "Hall of Silent Watch",
    ),
}

_CATACOMB_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Gate of the Sealed Dead",),
    "sun_sanctum": ("Throne of the Last Dweller",),
    "pillared_hall": (
        "Hall of Forgotten Kings",
        "Gallery of Black Banners",
        "Colonnade of Dust",
        "Procession of the Unburied",
        "Vigil of Broken Crowns",
        "Nave of Hollow Heirs",
    ),
    "sunken_mosaic": (
        "Mourners' Rotunda",
        "Crossing of Ashen Seals",
        "Court of the Fallen Line",
        "Rotunda of Lost Vows",
        "Sigil Floor of the Crown",
        "Pit of Unquiet Lineage",
    ),
    "obelisk_chamber": (
        "Chamber of the Grey Obelisk",
        "Spire of Royal Ash",
        "Monolith of Names",
        "Vault of the Cold Sceptre",
        "Pillar of Last Rites",
        "Tower of Entombed Oaths",
    ),
    "catacomb_vault": (
        "Royal Sarcophagus Vault",
        "Reliquary of Silent Guards",
        "Crypt of the Crownless",
        "Burial Niche of Tyrants",
        "Hollow Heir Crypt",
        "Bone-Laden Ossuary Cell",
    ),
    "oasis_grotto": (
        "Black Cistern of the Dead",
        "Weeping Well of Kings",
        "Stagnant Funeral Basin",
        "Drowned Offering Pool",
        "Pool of Grey Reflections",
        "Seeping Catacomb Sump",
    ),
}

_CHAPEL_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Forsaken Narthex",),
    "sun_sanctum": ("Desecrated High Altar",),
    "pillared_hall": (
        "Shattered Nave",
        "Cloister of Fallen Candles",
        "Aisle of Cracked Glass",
        "Silent Choir Gallery",
        "Ashen Colonnade",
        "Shadowed Transept",
    ),
    "sunken_mosaic": (
        "Frayed Sanctuary Crossing",
        "Stained-Glass Rotunda",
        "Tarnished Reliquary Court",
        "Worn Marble Choir",
        "Broken Censer Floor",
        "Dimmed Rose Crossing",
    ),
    "obelisk_chamber": (
        "Cracked Bell-Spire Base",
        "Tilted Lectern Hall",
        "Shadowed Font Chamber",
        "Pillar of Cold Wax",
        "Silent Vestry Crossing",
        "Hushed Apse",
    ),
    "catacomb_vault": (
        "Abandoned Vestry",
        "Forgotten Candle Vault",
        "Dusted Hymn Archive",
        "Quiet Ossuary Alcove",
        "Crumbling Sacristy",
        "Sealed Reliquary",
    ),
    "oasis_grotto": (
        "Cracked Baptismal Basin",
        "Still Rainwater Cloister",
        "Flooded Nave Cistern",
        "Weeping Limestone Font",
        "Cold Sanctuary Pool",
        "Sunken Courtyard Font",
    ),
}

_ARCHETYPES: tuple[str, ...] = (
    "pillared_hall",
    "sunken_mosaic",
    "obelisk_chamber",
    "catacomb_vault",
    "oasis_grotto",
)

_PUZZLE_SLOTS: tuple[str, ...] = (
    "none",
    "pressure_plates",
    "mirror_beam",
    "glyph_lock",
    "rolling_boulder",
    "treasure_chest",
)

_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Sunlit Vestibule",),
    "sun_sanctum": ("Sanctum of the Sun Idol",),
    "pillared_hall": (
        "Hall of Whispering Pillars",
        "Colonnade of the Scarab",
        "Gallery of Ancient Kings",
        "Walk of Fallen Columns",
        "Corridor of Golden Rays",
        "Chamber of Sandstone Pillars",
    ),
    "sunken_mosaic": (
        "Sun-Disk Mosaic Court",
        "Chamber of the Solar Wheel",
        "Mosaic Hall of Ra",
        "Amber Tile Rotunda",
        "Sunken Compass Chamber",
        "Court of the Desert Sun",
    ),
    "obelisk_chamber": (
        "Vault of the Golden Obelisk",
        "Spire of the Sun-Priest",
        "Obelisk Crossing",
        "Monolith Antechamber",
        "Pillar of Lost Glyphs",
        "Sun-Needle Sanctuary",
    ),
    "catacomb_vault": (
        "Pharaoh's Crypt",
        "Dusty Sarcophagus Vault",
        "Relic Keeper's Tomb",
        "Silent Catacomb",
        "Sealed Treasure Crypt",
        "Hall of Sealed Urns",
    ),
    "oasis_grotto": (
        "Subterranean Oasis",
        "Whispering Cistern",
        "Crystal Spring Chamber",
        "Sunken Basin Grotto",
        "Emerald Water Shrine",
        "Mirage Pool Chamber",
    ),
}

_CAVERN_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Ironpeak Haulage Gate",),
    "sun_sanctum": ("Vault of the Eternal Anvil",),
    "pillared_hall": (
        "Great Smelter Nave",
        "Hall of Iron Props",
        "Runeforge Pillar Gallery",
        "Deep Shaft Colonnade",
        "Sunken Haulage Tunnel",
        "Bronze-Braced Passage",
    ),
    "sunken_mosaic": (
        "Runed Forge Floor",
        "Mithril Rail Crossing",
        "Cog-Wheel Medallion Court",
        "Sunken Anvil Court",
        "Deep Seam Intersection",
        "Iron-Flagged Rotunda",
    ),
    "obelisk_chamber": (
        "Runic Seam Monolith",
        "Blue-Crystal Cavern",
        "Glowing Geode Chamber",
        "Echoing Quartz Monolith",
        "Mithril Spire Hollow",
        "Azure Seam Sanctuary",
    ),
    "catacomb_vault": (
        "Thane's Tomb Reliquary",
        "Forgotten Miners' Crypt",
        "Deep Ore-Cart Chamber",
        "Silent Smelter Vault",
        "Sealed Ingot Treasury",
        "Runesmith's Bier Vault",
    ),
    "oasis_grotto": (
        "Mithril-Quench Cistern",
        "Subterranean Crystal Pool",
        "Echoing Underground Spring",
        "Cold Sump Cistern",
        "Dripping Basalt Basin",
        "Deep Aquifer Hollow",
    ),
}

_OSSUARY_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Rib-Arch Vestibule",),
    "sun_sanctum": ("Sanctum of the Petrified Titan",),
    "pillared_hall": (
        "Gallery of Giant Ribs",
        "Spine-Vault Colonnade",
        "Hall of Petrified Tusks",
        "Ivory Marrow Corridor",
        "Titan's Ribcage Walk",
        "Hall of Ancient Femurs",
    ),
    "sunken_mosaic": (
        "Amber Resin Crossing",
        "Fossil-Ring Rotunda",
        "Sunken Vertebrae Court",
        "Ochre Skull Mosaic",
        "Petrified Amber Floor",
        "Bone-Inlaid Crossing",
    ),
    "obelisk_chamber": (
        "Bone-Spire Chamber",
        "Amber-Heart Monolith",
        "Titan Horn Crossing",
        "Fossil Obelisk Hall",
        "Petrified Totem Vault",
        "Resin-Vein Spire",
    ),
    "catacomb_vault": (
        "Fossilized Crypt",
        "Bone-Cairn Alcove",
        "Ogre-Trophy Vault",
        "Sealed Marrow Niche",
        "Skull-Stacked Reliquary",
        "Petrified Boneyard",
    ),
    "oasis_grotto": (
        "Mineral Geyser Basin",
        "Calcified Spring Hollow",
        "Steaming Fossil Pool",
        "Amber-Seep Cistern",
        "Petrified Wellspring",
        "Bone-Rimmed Basin",
    ),
}

_KEEP_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Shattered Gatehouse",),
    "sun_sanctum": ("Ruined Throne Hall",),
    "pillared_hall": (
        "Crumbled Great Hall",
        "Collapsed Guardroom",
        "Shattered Cloister",
        "Broken Battlement Gallery",
        "Ruinous Barracks",
        "Weathered War Corridor",
    ),
    "sunken_mosaic": (
        "Cracked Heraldic Court",
        "Faded Crest Rotunda",
        "Shattered Courtyard",
        "Ashlar Keep Crossing",
        "Crumbling Audience Floor",
        "Tattered Banner Court",
    ),
    "obelisk_chamber": (
        "Collapsed Belfry",
        "Broken Watchtower Base",
        "Shattered Spire Shaft",
        "Cracked Bell Chamber",
        "Ruined Keep Turret",
        "Fallen Pillar Tower",
    ),
    "catacomb_vault": (
        "Ransacked Armory",
        "Collapsed Dungeon Vault",
        "Crumbling Treasury",
        "Shattered Siege Store",
        "Ruined Crypt of Knights",
        "Iron-Barred Cellblock",
    ),
    "oasis_grotto": (
        "Flooded Keep Cistern",
        "Mossy Well Chamber",
        "Sunken Castle Cellar",
        "Dripping Moat Vault",
        "Ruined Bathhouse",
        "Collapsed Rain Basin",
    ),
}

_GROTTO_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Tide-Carved Cave Mouth",),
    "sun_sanctum": ("Captain's Hoard Cavern",),
    "pillared_hall": (
        "Smuggler's Hallway",
        "Driftwood-Braced Passage",
        "Echoing Sea Corridor",
        "Barnacle Tunnel",
        "Lantern-Lit Cove Drift",
        "Winding Grotto Hall",
    ),
    "sunken_mosaic": (
        "Tidal Crossing",
        "Compass-Rose Grotto",
        "Sunken Rum Court",
        "Coral-Flagged Junction",
        "Sea-Cave Crossroads",
        "Buccaneer's Landing",
    ),
    "obelisk_chamber": (
        "Sea-Stack Spire",
        "Dripstone Pillar Cave",
        "Coral Monolith Hollow",
        "Tide-Column Gallery",
        "Limestone Needle Vault",
        "Grotto Beacon Chamber",
    ),
    "catacomb_vault": (
        "Contraband Barrel Vault",
        "Powder-Keg Alcove",
        "Sunken Cargo Hold",
        "Hidden Rum Cellar",
        "Cutlass Locker Cave",
        "Smuggler's Stash Room",
    ),
    "oasis_grotto": (
        "Tidal Lagoon Grotto",
        "Turquoise Sea Pool",
        "Submerged Cove Basin",
        "Crab-Shell Tidepool",
        "Saltwater Spring Cave",
        "Moonlit Reef Cistern",
    ),
}

_ASTRAL_TITLE_PARTS: dict[str, tuple[str, ...]] = {
    "entry_vestibule": ("Astral Airlock",),
    "sun_sanctum": ("Orbital Command Core",),
    "pillared_hall": (
        "Starport Bulkhead Deck",
        "Titanium Telemetry Corridor",
        "Orbital Conduit Bay",
        "Void-Window Gallery",
        "Zero-G Sensor Hall",
        "Alloy Relay Deck",
    ),
    "sunken_mosaic": (
        "Astrogation Rotunda",
        "Star-Chart Junction",
        "Telemetry Array Deck",
        "Subspace Transit Hub",
        "Chromium Control Court",
        "Cosmic Sensor Nexus",
    ),
    "obelisk_chamber": (
        "Reactor Pylon Chamber",
        "Hologram Beacon Bay",
        "Warp-Core Monolith",
        "Astral Antenna Deck",
        "Deep-Space Relay Core",
        "Ion Spire Room",
    ),
    "catacomb_vault": (
        "Specimen Containment Bay",
        "Cryo-Pod Archive",
        "Sealed Telemetry Vault",
        "Cargo Lock Sector",
        "Data-Core Storage",
        "Orbital Armory Bay",
    ),
    "oasis_grotto": (
        "Coolant Reservoir Deck",
        "Hydroponic Containment Bay",
        "Liquid-Neon Basin",
        "Starlight Observation Pool",
        "Biolab Coolant Chamber",
        "Cryo-Condenser Room",
    ),
}


NON_REQUIRED_ROOM_FAMILIES: frozenset[str] = frozenset({"destructible", "critter"})


@dataclass
class RoomPuzzle:
    """Extensible placeholder for future tomb room puzzles (levers, runes, pressure plates, riddles)."""

    puzzle_id: str
    solved: bool = False
    label: str = ""


@dataclass(frozen=True)
class UnwindResult:
    """Outcome of casting Wizard's Unwind inside a dungeon chamber."""

    from_room_id: int
    to_room_id: int
    entry_dir: str
    player_spawn: tuple[float, float, float]
    moved_allies: tuple[Monster, ...]


@dataclass
class TombRoomSpec:
    """Complete architectural blueprint for one room in a 25-room dungeon."""

    room_id: int
    grid_x: int
    grid_z: int
    name: str
    archetype: str
    depth: int
    half_x: float
    half_z: float
    ceil_y: float
    doors: dict[str, int]  # "N"|"S"|"E"|"W" -> target room_id (or OVERWORLD_EXIT_ID)
    palette: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]
    pillar_coords: tuple[tuple[float, float], ...]
    brazier_coords: tuple[tuple[float, float], ...]
    rubble_coords: tuple[tuple[float, float, float, float], ...]  # (x, z, scale, rot_deg)
    center_feature: str  # "none" | "mosaic" | "obelisk" | "idol_altar" | "oasis_pool" | "sarcophagus"
    puzzle_slot: str
    ore_deposits: list[OreDeposit] = field(default_factory=list)
    monsters: list[Monster] = field(default_factory=list)
    puzzles: list[RoomPuzzle] = field(default_factory=list)
    return_portal_pos: tuple[float, float] | None = None
    visited: bool = False
    theme: str = "sun_tomb"
    layout_id: str = "classic_vault"
    pillars: tuple[PillarSpec, ...] = ()
    wall_sconces: tuple[WallSconceSpec, ...] = ()
    focal_features: tuple[FocalFeatureSpec, ...] = ()
    floor_zones: tuple[FloorZoneSpec, ...] = ()
    grate_barriers: tuple[GrateBarrierSpec, ...] = ()
    opened_grates: set[str] = field(default_factory=set)
    is_side_room: bool = False
    mobility_feature_kind: str = ""  # "" | "leap_vault" | "blink_vault" | "leap_perch" | "blink_perch"
    wall_features: tuple[WallFeatureSpec, ...] = ()
    shape_profile: str = "square"
    interactives: list[RoomInteractiveSpec] = field(default_factory=list)
    lighting_style: str = "standard"
    light_mult: float = 1.0
    _initial_monster_spawns: list[tuple[str, str, float, float, float, str, float, int, dict]] = field(
        default_factory=list,
        repr=False,
    )

    def _snapshot_initial_spawns(self) -> None:
        self._initial_monster_spawns = []
        for m in self.monsters:
            if m.is_player_ally:
                continue
            extra: dict = {}
            if getattr(m, "was_locked", False):
                extra["is_locked"] = True
                extra["trap"] = getattr(m, "trap", DEFAULT_LOCKED_CHEST_TRAP)
            if getattr(m, "perched_on_ledge", False):
                extra["_perched_on_ledge"] = True
            self._initial_monster_spawns.append(
                (
                    m.species_id,
                    m.id,
                    float(m.home_x),
                    float(m.home_z),
                    float(m.y),
                    m.temperament,
                    float(m._initial_facing_deg),
                    int(m._spawn_seed),
                    extra,
                )
            )

    def __post_init__(self) -> None:
        if not self.pillars and self.pillar_coords:
            self.pillars = tuple(
                PillarSpec(px, pz, "intact", has_torch=(self.theme != "astral_realm"))
                for px, pz in self.pillar_coords
            )
        if not self.focal_features and self.center_feature != "none" and self.layout_id == "classic_vault":
            self.focal_features = (FocalFeatureSpec(self.center_feature, 0.0, 0.0),)
        if not self._initial_monster_spawns:
            self._snapshot_initial_spawns()

    def reset_room(self) -> list[Monster]:
        """Reset monster presence, monster health, puzzles, deposits, and door seals to initial state.

        Extracts and returns any living `is_player_ally` companions (mercenaries & friendly summons)
        so they move back with the player rather than remaining in or being wiped with the reset room.
        """
        preserved_allies = [
            m
            for m in self.monsters
            if m.is_player_ally and m.alive and not m.removed
        ]
        respawned: list[Monster] = []
        for (sp_id, mid, hx, hz, hy, temp, fdeg, s_seed, extra_kw) in self._initial_monster_spawns:
            kw = dict(extra_kw)
            perched = bool(kw.pop("_perched_on_ledge", False))
            m = spawn_monster(
                species_id=sp_id,
                monster_id=mid,
                x=hx,
                z=hz,
                y=hy,
                temperament=temp,
                facing_deg=fdeg,
                seed=s_seed,
                **kw,
            )
            if perched:
                m.perched_on_ledge = True
            respawned.append(m)
        self.monsters = respawned
        self.opened_grates.clear()
        for p in self.puzzles:
            p.solved = False
        for ix in self.interactives:
            ix.activated = False
        for dep in self.ore_deposits:
            dep.depleted = False
            if hasattr(dep, "respawn_timer"):
                dep.respawn_timer = 0.0
        self.visited = self.room_id == 0
        return preserved_allies

    @property
    def remaining_combat_monsters(self) -> int:
        """Count alive combat monsters required to clear this room (excludes destructible chests, passive critters & player allies)."""
        return sum(
            1
            for m in self.monsters
            if m.alive
            and not m.is_player_ally
            and m.family not in NON_REQUIRED_ROOM_FAMILIES
        )

    @property
    def combat_cleared(self) -> bool:
        """True when all required combat monsters in this room have been KO'd (or none spawned)."""
        return self.remaining_combat_monsters == 0

    @property
    def puzzles_solved(self) -> bool:
        """True when all puzzles in this room are solved (or no puzzles exist)."""
        return all(p.solved for p in self.puzzles)

    @property
    def is_solved(self) -> bool:
        """True when both combat monsters and room puzzles are cleared."""
        return self.combat_cleared and self.puzzles_solved

    def door_world_pos(self, direction: str) -> tuple[float, float]:
        """Return the floor center (x, z) directly in front of the requested wall doorway."""
        if direction == "N":
            return (0.0, self.half_z - 0.7)
        if direction == "S":
            return (0.0, -self.half_z + 0.7)
        if direction == "E":
            return (self.half_x - 0.7, 0.0)
        return (-self.half_x + 0.7, 0.0)

    def spawn_for_entry(self, entry_dir: str) -> tuple[float, float, float]:
        """Return (x, z, facing_deg) safely inside the room just in front of `entry_dir`."""
        inset = 2.15
        facing = DIR_FACING_INWARD_DEG[entry_dir]
        if entry_dir == "S":
            return (0.0, -self.half_z + inset, facing)
        if entry_dir == "N":
            return (0.0, self.half_z - inset, facing)
        if entry_dir == "W":
            return (-self.half_x + inset, 0.0, facing)
        return (self.half_x - inset, 0.0, facing)


def _is_clear_of_doors(x: float, z: float, spec_hx: float, spec_hz: float, doors: dict[str, int], clearance: float = 3.2) -> bool:
    """Ensure no pillar, brazier, or ore deposit blocks any doorway walkway."""
    for d in doors:
        if d == "N":
            dx, dz = 0.0, spec_hz - 1.2
        elif d == "S":
            dx, dz = 0.0, -spec_hz + 1.2
        elif d == "E":
            dx, dz = spec_hx - 1.2, 0.0
        else:
            dx, dz = -spec_hx + 1.2, 0.0
        if (x - dx) ** 2 + (z - dz) ** 2 < clearance * clearance:
            return False
    return True


class TombDungeon:
    """Connected roguelike dungeon of 25 themed rooms (Sunken Sun Tomb or Echoing Caverns)."""

    def __init__(
        self,
        rooms: list[TombRoomSpec],
        seed: int,
        compass_room_id: int | None = None,
        theme: str = "sun_tomb",
    ) -> None:
        self.rooms: list[TombRoomSpec] = rooms
        self.seed: int = seed
        self.theme: str = theme
        self.compass_room_id: int | None = compass_room_id
        self.has_compass: bool = True
        self.cleared_rooms: set[int] = set()  # rooms already reported to the living-dungeon sim this delve
        self._by_grid: dict[tuple[int, int], TombRoomSpec] = {(r.grid_x, r.grid_z): r for r in rooms}
        self.room_history: list[tuple[int, str]] = []
        self.infestation_band: int = 0

    def apply_infestation(self, band: int) -> int:
        """Crowd the rooms to match the living-dungeon sim's `infestation_band` (0 as built, 1 stirring, 2 infested).

        Extra guardians copy a creature already living in the room and stand on clear floor near it; their ids end in
        `~inf`. A room the player had cleared fills up again only when the dungeon is fully infested. The entrance room
        is left alone. Returns the number of guardians added.
        """
        band = max(0, min(2, int(band)))
        if self.theme == "valor":
            return 0
        if band == self.infestation_band:
            return 0
        self.infestation_band = band
        added = 0
        for rm in self.rooms:
            rm.monsters = [m for m in rm.monsters if not m.id.endswith(INFESTATION_SUFFIX)]
            rm._initial_monster_spawns = [s for s in rm._initial_monster_spawns if not s[1].endswith(INFESTATION_SUFFIX)]
            if band == 0 or rm.room_id == 0 or (rm.room_id in self.cleared_rooms and band < 2):
                continue
            roll = zlib.crc32(f"infest|{self.seed}|{self.theme}|{rm.room_id}".encode()) % 100
            if roll >= (35 if band == 1 else 80):
                continue
            for m in _infestation_guardians(rm, 1 if band == 1 or roll >= 30 else 2, self.seed):
                rm.monsters.append(m)
                rm._initial_monster_spawns.append(
                    (m.species_id, m.id, m.home_x, m.home_z, m.y, m.temperament, m._initial_facing_deg, m._spawn_seed, {})
                )
                added += 1
                self.cleared_rooms.discard(rm.room_id)
        return added

    def record_room_transition(self, from_room_id: int, direction: str, to_room_id: int) -> None:
        """Record stepping from `from_room_id` through `direction` into `to_room_id` (for Wizard's Unwind)."""
        if 0 <= from_room_id < len(self.rooms) and 0 <= to_room_id < len(self.rooms) and from_room_id != to_room_id:
            self.room_history.append((int(from_room_id), str(direction)))

    def can_unwind(self, current_room_id: int | None = None) -> bool:
        """True when there is a previous room in `room_history` to unwind back into."""
        if not self.room_history:
            return False
        if current_room_id is not None and not (0 <= int(current_room_id) < len(self.rooms)):
            return False
        return True

    def unwind_room(
        self,
        current_room_id: int,
        extra_allies: list[Monster] | None = None,
    ) -> UnwindResult | None:
        """Move player + all living mercs/summons back to the previous room and reset `current_room_id`."""
        if not self.can_unwind(current_room_id):
            return None
        prev_room_id, door_in_prev = self.room_history.pop()
        cur_room = self.get_room(current_room_id)
        prev_room = self.get_room(prev_room_id)

        extracted_allies = cur_room.reset_room()
        seen_ids: set[str] = set()
        all_allies: list[Monster] = []
        for ally in list(extracted_allies) + list(extra_allies or ()):
            if ally is None or not ally.alive or ally.removed or not ally.is_player_ally:
                continue
            if ally.id in seen_ids:
                continue
            seen_ids.add(ally.id)
            all_allies.append(ally)

        # Ensure moved allies are removed from any other room list before placing in `prev_room`
        for rm in self.rooms:
            if all_allies:
                rm.monsters = [m for m in rm.monsters if m.id not in seen_ids]

        prev_room.visited = True
        prev_world = TombRoomWorldData(prev_room)
        sx, sz, sf = prev_room.spawn_for_entry(door_in_prev)
        offsets = ((-1.2, -1.0), (1.2, -1.0), (-1.6, 0.4), (1.6, 0.4))
        for idx, ally in enumerate(all_allies):
            ox, oz = offsets[idx % len(offsets)]
            ax, az = prev_world.resolve_collisions(sx + ox, sz + oz, player_radius=ally.collision_radius)
            ay, _ = prev_world.sample_ground(ax, az)
            ally.x, ally.y, ally.z = ax, ay, az
            ally.vx = 0.0
            ally.vz = 0.0
            ally.engaged = False
            prev_room.monsters.append(ally)

        return UnwindResult(
            from_room_id=int(current_room_id),
            to_room_id=int(prev_room_id),
            entry_dir=door_in_prev,
            player_spawn=(sx, sz, sf),
            moved_allies=tuple(all_allies),
        )

    @property
    def display_name(self) -> str:
        if self.theme == "echoing_caverns":
            return "Echoing Caverns"
        if self.theme == "the_ossuary":
            return "The Ossuary"
        if self.theme == "shattered_keep":
            return "Shattered Keep"
        if self.theme == "smugglers_grotto":
            return "Smuggler's Grotto"
        if self.theme == "astral_realm":
            return "Astral Realm"
        if self.theme == "forsaken_chapel":
            return "Forsaken Chapel"
        if self.theme == "desecrated_fane":
            return "Desecrated Fane"
        if self.theme == "crownwatch_catacombs":
            return "Crownwatch Catacombs"
        if self.theme == "valor":
            return "Valor"
        return "Sunken Sun Tomb"

    def get_room(self, room_id: int) -> TombRoomSpec:
        return self.rooms[room_id]

    def is_door_blocked(self, room_id: int, direction: str) -> bool:
        """Option B door-sealing rule: while `room_id` is unsolved, block doors leading to unexplored rooms.

        Overworld exits and doors leading to already-visited rooms remain open.
        """
        room = self.get_room(room_id)
        target_id = room.doors.get(direction)
        if target_id is None or target_id == OVERWORLD_EXIT_ID:
            return False
        if room.is_solved:
            return False
        tgt = self.get_room(target_id)
        if tgt.visited:
            return False
        return True

    def explored_rooms(self) -> list[TombRoomSpec]:
        return [r for r in self.rooms if r.visited]

    @property
    def all_deposits(self) -> list[OreDeposit]:
        out: list[OreDeposit] = []
        for rm in self.rooms:
            out.extend(rm.ore_deposits)
        return out

    @property
    def visited_count(self) -> int:
        return sum(1 for rm in self.rooms if rm.visited)

    @classmethod
    def generate(cls, num_rooms: int = 25, seed: int | None = None, theme: str = "sun_tomb") -> TombDungeon:
        """Procedurally generate a 2D grid-embedded connected dungeon of `num_rooms` (default 25) rooms.

        Every doorway strictly connects two spatially adjacent grid blocks `(gx, gz) + DIR_OFFSETS[d]`,
        so walking N/S/E/W maps 1-to-1 onto a coherent roguelike block map with honest backtracking!
        """
        if seed is None:
            seed = random.SystemRandom().randint(1, 999_999)
        rng = random.Random(seed)
        n = max(2, int(num_rooms))

        # 1. Embed Room 0 at grid (0, 0) with South (0, -1) reserved as the Overworld Exit
        coords: list[tuple[int, int]] = [(0, 0)]
        coord_to_id: dict[tuple[int, int], int] = {(0, 0): 0}
        doors_map: list[dict[str, int]] = [{} for _ in range(n)]
        doors_map[0]["S"] = OVERWORLD_EXIT_ID
        reserved_outside = (0, -1)

        cls._grow_room_grid(coord_to_id, coords, doors_map, n, reserved_outside, rng)

        # 3. Add extra loop doors between spatially adjacent grid blocks (~40% of remaining pairs)
        adj_pairs: list[tuple[int, str, int]] = []
        for u, (ux, uz) in enumerate(coords):
            for d in ("N", "E"):  # check each undirected adjacent pair once
                ox, oz = DIR_OFFSETS[d]
                v = coord_to_id.get((ux + ox, uz + oz))
                if v is not None and d not in doors_map[u]:
                    adj_pairs.append((u, d, v))
        rng.shuffle(adj_pairs)
        for u, d, v in adj_pairs:
            if len(doors_map[u]) < 4 and len(doors_map[v]) < 4 and rng.random() < 0.42:
                doors_map[u][d] = v
                doors_map[v][DIR_OPPOSITE[d]] = u

        # 4. Compute BFS depth from Room 0 to pick the deepest chamber as the Grand Sun Sanctum
        depths = [-1] * n
        parents = [-1] * n
        depths[0] = 0
        queue = [0]
        head = 0
        while head < len(queue):
            cur = queue[head]
            head += 1
            for nxt in doors_map[cur].values():
                if nxt >= 0 and depths[nxt] == -1:
                    depths[nxt] = depths[cur] + 1
                    parents[nxt] = cur
                    queue.append(nxt)

        deepest_id = max(range(1, n), key=lambda rid: (depths[rid], -len(doors_map[rid])))
        max_depth = max(1, max(depths))

        # Reconstruct shortest path from Room 0 to Grand Sanctum so perched-enemy rooms
        # are strictly placed in optional side branches (never hard-blocking main progression).
        main_path_ids: set[int] = set()
        cur_p = deepest_id
        while cur_p >= 0:
            main_path_ids.add(cur_p)
            cur_p = parents[cur_p]

        # 5. Construct rich themed RoomSpecs for all 25 rooms
        rooms: list[TombRoomSpec] = []
        name_counts: dict[str, int] = {}

        for rid in range(n):
            rm_doors = doors_map[rid]
            depth = depths[rid]

            if rid == 0:
                archetype = "entry_vestibule"
                hx, hz, cy = 10.6, 10.6, 7.2
                center_feat = "mosaic"
                puzzle_slot = "none"
            elif rid == deepest_id:
                archetype = "sun_sanctum"
                hx, hz, cy = 11.4, 11.8, 7.6
                center_feat = "idol_altar"
                puzzle_slot = "treasure_chest"
            else:
                archetype = _ARCHETYPES[(rid + rng.randrange(len(_ARCHETYPES))) % len(_ARCHETYPES)]
                hx = round(rng.uniform(9.4, 11.8), 1)
                hz = round(rng.uniform(9.4, 11.8), 1)
                cy = round(rng.uniform(6.8, 7.6), 1)
                center_map = {
                    "pillared_hall": "mosaic",
                    "sunken_mosaic": "mosaic",
                    "obelisk_chamber": "obelisk",
                    "catacomb_vault": "sarcophagus",
                    "oasis_grotto": "oasis_pool",
                }
                center_feat = center_map[archetype]
                puzzle_slot = rng.choice(_PUZZLE_SLOTS)

            if theme == "echoing_caverns":
                title_table = _CAVERN_TITLE_PARTS
                palette_table = _CAVERN_PALETTES
                cy = max(cy, 8.4 if archetype == "sun_sanctum" else 7.8)
            elif theme == "the_ossuary":
                title_table = _OSSUARY_TITLE_PARTS
                palette_table = _OSSUARY_PALETTES
                cy = max(cy, 7.6)
            elif theme == "shattered_keep":
                title_table = _KEEP_TITLE_PARTS
                palette_table = _KEEP_PALETTES
                cy = max(cy, 7.8)
            elif theme == "smugglers_grotto":
                title_table = _GROTTO_TITLE_PARTS
                palette_table = _GROTTO_PALETTES
                # Favor hallway-like elongated cavern passages (alternating N-S and E-W corridors)
                if rid != 0 and archetype != "sun_sanctum":
                    if rid % 2 == 0:
                        hx = round(rng.uniform(7.2, 8.6), 1)
                        hz = round(rng.uniform(11.4, 13.2), 1)
                    else:
                        hx = round(rng.uniform(11.4, 13.2), 1)
                        hz = round(rng.uniform(7.2, 8.6), 1)
            elif theme == "astral_realm":
                title_table = _ASTRAL_TITLE_PARTS
                palette_table = _ASTRAL_PALETTES
                cy = max(cy, 7.2)
            elif theme == "forsaken_chapel":
                title_table = _CHAPEL_TITLE_PARTS
                palette_table = _CHAPEL_PALETTES
                cy = max(cy, 7.6)
            elif theme == "desecrated_fane":
                title_table = _FANE_TITLE_PARTS
                palette_table = _FANE_PALETTES
                cy = max(cy, 9.2)
            elif theme == "crownwatch_catacombs":
                title_table = _CATACOMB_TITLE_PARTS
                palette_table = _CATACOMB_PALETTES
                cy = max(cy, 8.0)
            elif theme == "valor":
                title_table = _VALOR_TITLE_PARTS
                palette_table = _VALOR_PALETTES
                cy = max(cy, 9.0)
            else:
                title_table = _TITLE_PARTS
                palette_table = _TOMB_PALETTES
            base_name = rng.choice(title_table[archetype])
            name_counts[base_name] = name_counts.get(base_name, 0) + 1
            title = base_name if name_counts[base_name] == 1 else f"{base_name} {name_counts[base_name]}"
            palette = palette_table[rid % len(palette_table)]

            # Varied room proportions across all tombs (#1: corridors, wide halls, cramped crypts)
            hx, hz, shape_profile = choose_room_shape(
                room_id=rid,
                archetype=archetype,
                theme=theme,
                depth=depth,
                max_depth=max_depth,
                doors=rm_doors,
                base_hx=hx,
                base_hz=hz,
                seed=seed,
            )

            # Extensible per-room architectural layout (pillars, toppled barriers, focal placement, lighting, depth pacing)
            layout = generate_room_layout(
                room_id=rid,
                archetype=archetype,
                theme=theme,
                hx=hx,
                hz=hz,
                doors=rm_doors,
                default_center_feature=center_feat,
                seed=seed,
                depth=depth,
                max_depth=max_depth,
                shape_profile=shape_profile,
            )
            # Standing ("intact") pillar coords are kept in `pillar_coords` for camera cutaway & legacy callers
            pillars: list[tuple[float, float]] = [
                (p.x, p.z) for p in layout.pillars if p.state == "intact"
            ]
            braziers: list[tuple[float, float]] = list(layout.braziers)
            center_feat = layout.focal_features[0].kind if layout.focal_features else "none"
            layout_colliders = collect_layout_colliders(layout.pillars, braziers, layout.focal_features)

            # No ore deposits inside the Sunken Sun Tomb (mining veins live in rocky overworld biomes!)
            corner_slots = [
                (-hx + 2.2, -hz + 2.2),
                (hx - 2.2, -hz + 2.2),
                (-hx + 2.2, hz - 2.2),
                (hx - 2.2, hz - 2.2),
            ]
            rng.shuffle(corner_slots)
            ore_list: list[OreDeposit] = []

            # Decorative weathered stone rubble in 2 room corners (3 in ruined Shattered Keep, 0 in immaculate Valor!)
            rubble: list[tuple[float, float, float, float]] = []
            rubble_n = 0 if theme == "valor" else (3 if theme == "shattered_keep" else 2)
            for ox, oz in corner_slots[:rubble_n]:
                if _is_clear_of_doors(ox, oz, hx, hz, rm_doors, clearance=3.0):
                    rubble.append((round(ox, 2), round(oz, 2), round(rng.uniform(0.62, 0.96), 2), round(rng.uniform(-40, 40), 1)))

            # Valor is an immaculate, sunbeam-lit estate with no burning braziers/torches or crumbling focal altars
            room_pillars = layout.pillars
            room_sconces = layout.wall_sconces
            room_focals = layout.focal_features
            if theme == "valor":
                braziers = []
                room_sconces = ()
                pillars = []
                room_pillars = ()
                room_focals = ()
                center_feat = "none"
                layout_colliders = []

            # Spawn room Monsters (Room 0 is a safe entry vestibule)
            rm_monsters: list[Monster] = []
            if rid != 0:
                if layout.spawn_slots:
                    spawn_slots = list(layout.spawn_slots)
                else:
                    spawn_slots = [
                        (-hx * 0.42, hz * 0.36),
                        (hx * 0.42, -hz * 0.36),
                        (hx * 0.36, hz * 0.40),
                        (-hx * 0.36, -hz * 0.40),
                    ]
                rng.shuffle(spawn_slots)
                if theme == "shattered_keep":
                    cls._spawn_shattered_keep(seed, theme, archetype, depth, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "the_ossuary":
                    cls._spawn_the_ossuary(seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "smugglers_grotto":
                    cls._spawn_smugglers_grotto(seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "astral_realm":
                    cls._spawn_astral_realm(seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "forsaken_chapel":
                    cls._spawn_forsaken_chapel(seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "crownwatch_catacombs":
                    cls._spawn_crownwatch_catacombs(seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "desecrated_fane":
                    cls._spawn_desecrated_fane(seed, theme, archetype, depth, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "echoing_caverns":
                    cls._spawn_echoing_caverns(seed, theme, archetype, depth, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)
                elif theme == "valor":
                    pass  # Enemies intentionally deferred while fleshing out Valor's architecture & atmosphere
                else:
                    cls._spawn_sun_tomb(seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots)

            # Sunken Sun Tomb density: usually one more dead in each ordinary chamber, again with their own
            # RNG so the base roster and room layouts above stay as they were.
            if theme == "sun_tomb" and rid > 0 and archetype != "sun_sanctum":
                crowd_rng = random.Random(seed * 197 + rid)
                wanted = len(rm_monsters) + (1 if crowd_rng.random() < 0.90 else 0)
                candidates = [
                    *spawn_slots,
                    (-4.6, 3.6), (4.6, 3.6), (-4.6, -3.6), (4.6, -3.6),
                    (0.0, 3.4), (0.0, -3.4), (-3.4, 0.0), (3.4, 0.0),
                ]
                for mx, mz in candidates:
                    if len(rm_monsters) >= wanted:
                        break
                    if not _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0):
                        continue
                    if any(math.hypot(mx - m.x, mz - m.z) < 2.2 for m in rm_monsters):
                        continue
                    if any(math.hypot(mx - px, mz - pz) < 1.6 for px, pz in pillars):
                        continue
                    sp_id = crowd_rng.choices(
                        ["mummy", "ghost", "skeleton", "zombie", "mage"],
                        weights=[0.23, 0.18, 0.28, 0.21, 0.10],
                        k=1,
                    )[0]
                    slot_i = len(rm_monsters)
                    rm_monsters.append(
                        spawn_monster(
                            species_id=sp_id,
                            monster_id=f"{theme}_r{rid:02d}_{sp_id}_x{slot_i}",
                            x=round(mx, 2),
                            z=round(mz, 2),
                            y=0.0,
                            temperament="aggressive",
                            facing_deg=round(crowd_rng.uniform(-180.0, 180.0), 1),
                            seed=seed + rid * 71 + slot_i,
                        )
                    )

            # Lich-kin spawns are placed after the theme roster with their own RNG, so no layout roll shifts.
            # Sunken Sun Tomb: Liches rarely wander ordinary chambers (the Sun Pharaoh holds the Sanctum).
            # Desecrated Fane: Revenants drift through ordinary rooms, and one always attends the Sanctum.
            lich_species, lich_count = "", 0
            if theme == "sun_tomb" and rid > 0 and archetype != "sun_sanctum":
                if random.Random(seed * 131 + rid).random() < 0.12:
                    lich_species, lich_count = "lich", 1
            elif theme == "desecrated_fane" and rid > 0:
                if archetype == "sun_sanctum" or random.Random(seed * 131 + rid).random() < 0.30:
                    lich_species, lich_count = "revenant", 1
            if lich_count:
                candidates = [
                    *spawn_slots,
                    (-4.6, 3.6), (4.6, 3.6), (-4.6, -3.6), (4.6, -3.6),
                    (0.0, 3.4), (0.0, -3.4), (-3.4, 0.0), (3.4, 0.0),
                ]
                placed = 0
                for mx, mz in candidates:
                    if placed >= lich_count:
                        break
                    if not _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0):
                        continue
                    if any(math.hypot(mx - m.x, mz - m.z) < 2.4 for m in rm_monsters):
                        continue
                    if any(math.hypot(mx - px, mz - pz) < 1.6 for px, pz in pillars):
                        continue
                    rm_monsters.append(
                        spawn_monster(
                            species_id=lich_species,
                            monster_id=f"{theme}_r{rid:02d}_{lich_species}_{placed}",
                            x=round(mx, 2),
                            z=round(mz, 2),
                            y=0.0,
                            temperament="aggressive",
                            facing_deg=0.0,
                            seed=seed + rid * 67 + placed,
                        )
                    )
                    placed += 1

            # Final Room (Sanctum of the Sun Idol): spawn a breakable Metal Loot Chest + Return Portal to Room 0!
            return_portal_pos: tuple[float, float] | None = None
            if archetype == "sun_sanctum":
                return_portal_pos = cls._furnish_sanctum(seed, theme, braziers, hx, hz, pillars, rid, rm_doors, rm_monsters, return_portal_pos)
                cls._spawn_sanctum_boss(seed, theme, hx, hz, pillars, rid, rm_doors, rm_monsters, return_portal_pos)
            elif rid > 0:
                # Sporadic locked & trapped chest (low chance in non-entry, non-final tomb rooms;
                # dedicated per-room RNG keeps all existing room/monster seeds unchanged).
                theme_salt = sum(ord(ch) * (i + 1) for i, ch in enumerate(theme))
                locked_rng = random.Random(((seed & 0xFFFFFFFF) ^ 0x4C434853) + rid * 137 + theme_salt)
                if locked_rng.random() < LOCKED_CHEST_ROOM_CHANCE:
                    cand_spots: list[tuple[float, float]] = [
                        (-hx + 2.6, -hz + 2.6),
                        (hx - 2.6, -hz + 2.6),
                        (-hx + 2.6, hz - 2.6),
                        (hx - 2.6, hz - 2.6),
                        (0.0, hz - 2.5),
                        (0.0, -hz + 2.5),
                        (hx - 2.5, 0.0),
                        (-hx + 2.5, 0.0),
                    ]
                    locked_rng.shuffle(cand_spots)
                    if layout.support_slot is not None:
                        cand_spots.insert(0, layout.support_slot)
                    for sx, sz in cand_spots:
                        if not _is_clear_of_doors(sx, sz, hx, hz, rm_doors, clearance=3.2):
                            continue
                        if center_feat != "none" and math.hypot(sx, sz) < 3.2:
                            continue
                        if any((sx - px) ** 2 + (sz - pz) ** 2 < 2.5 ** 2 for px, pz in pillars):
                            continue
                        if any((sx - bx) ** 2 + (sz - bz) ** 2 < 2.1 ** 2 for bx, bz in braziers):
                            continue
                        if any((sx - od.x) ** 2 + (sz - od.z) ** 2 < 2.0 ** 2 for od in ore_list):
                            continue
                        if any((sx - mm.x) ** 2 + (sz - mm.z) ** 2 < 1.9 ** 2 for mm in rm_monsters):
                            continue
                        lc_yaw = math.degrees(math.atan2(-sx, -sz))
                        rm_monsters.append(
                            spawn_monster(
                                species_id="loot_chest",
                                monster_id=f"{theme}_r{rid:02d}_locked_chest",
                                x=round(sx, 2),
                                z=round(sz, 2),
                                y=0.0,
                                temperament="passive",
                                facing_deg=round(lc_yaw, 1),
                                seed=seed + rid * 113,
                                is_locked=True,
                                trap=DEFAULT_LOCKED_CHEST_TRAP,
                            )
                        )
                        break

            # Gently push any monster spawn clear of toppled pillars or off-center focal colliders
            for m in rm_monsters:
                mx, mz = float(m.x), float(m.z)
                mrad = float(m.collision_radius) + 0.15
                for _ in range(2):
                    for ox, oz, orad in layout_colliders:
                        dx = mx - ox
                        dz = mz - oz
                        min_d = orad + mrad
                        d2 = dx * dx + dz * dz
                        if d2 < min_d * min_d:
                            d = math.sqrt(d2) if d2 > 1e-6 else 1e-4
                            push = min_d - d
                            mx += (dx / d) * push
                            mz += (dz / d) * push
                    mx = max(-hx + mrad + 0.35, min(hx - mrad - 0.35, mx))
                    mz = max(-hz + mrad + 0.35, min(hz - mrad - 0.35, mz))
                m.x = round(mx, 2)
                m.z = round(mz, 2)
                m.y = round(sample_floor_zones(m.x, m.z, layout.floor_zones)[0], 3)
                m.home_x = m.x
                m.home_z = m.z

            gx, gz = coords[rid]
            rooms.append(
                TombRoomSpec(
                    room_id=rid,
                    grid_x=gx,
                    grid_z=gz,
                    name=title,
                    archetype=archetype,
                    theme=theme,
                    depth=depth,
                    half_x=hx,
                    half_z=hz,
                    ceil_y=cy + INDOOR_CEIL_RAISE,
                    doors=rm_doors,
                    palette=palette,
                    pillar_coords=tuple(pillars),
                    brazier_coords=tuple(braziers),
                    rubble_coords=tuple(rubble),
                    center_feature=center_feat,
                    puzzle_slot=puzzle_slot,
                    ore_deposits=ore_list,
                    monsters=rm_monsters,
                    return_portal_pos=return_portal_pos,
                    visited=(rid == 0),
                    layout_id=layout.layout_id,
                    pillars=room_pillars,
                    wall_sconces=room_sconces,
                    focal_features=room_focals,
                    floor_zones=layout.floor_zones,
                    wall_features=layout.wall_features,
                    shape_profile=layout.shape_profile,
                    interactives=[
                        RoomInteractiveSpec(ix.kind, ix.x, ix.z, ix.label, activated=False)
                        for ix in layout.interactives
                    ],
                    lighting_style=layout.lighting_style,
                    light_mult=layout.light_mult,
                    is_side_room=(rid != 0 and rid != deepest_id and rid not in main_path_ids),
                )
            )

        if theme != "valor":
            cls._apply_mobility_features(rooms, main_path_ids, seed=seed, theme=theme)

        # The dungeon compass is always active as a persistent HUD feature (never looted from chests).
        return cls(rooms=rooms, seed=seed, compass_room_id=None, theme=theme)

    @classmethod
    def _apply_mobility_features(
        cls,
        rooms: list[TombRoomSpec],
        main_path_ids: set[int],
        *,
        seed: int,
        theme: str,
    ) -> None:
        """Install Leap high-ledge & Blink iron-grate treasure vaults, plus side-room perched enemies.

        Uses a dedicated RNG so all existing room/monster seeds stay deterministic and unchanged.
        Perched-enemy rooms are strictly limited to side rooms (`rid not in main_path_ids`).
        """
        theme_salt = sum(ord(ch) * (i + 1) for i, ch in enumerate(theme))
        mrng = random.Random(((seed & 0xFFFFFFFF) ^ 0x4D4F4249) + theme_salt * 31)

        def _eligible_walls(rm: TombRoomSpec) -> list[str]:
            if rm.room_id == 0 or rm.archetype == "sun_sanctum":
                return []
            if rm.half_x < 8.6 or rm.half_z < 8.6:
                return []
            if rm.layout_id in ("split_terrace", "canal_bridge", "sunken_arena"):
                return []
            return [w for w in CARDINAL_DIRS if w not in rm.doors]

        def _install(rm: TombRoomSpec, wall_dir: str, geom_kind: str, mode: str) -> None:
            feat = build_mobility_feature(
                wall_dir=wall_dir,
                kind=geom_kind,
                hx=rm.half_x,
                hz=rm.half_z,
                barrier_id=f"{theme}_r{rm.room_id:02d}_grate",
            )
            fp_min_x, fp_max_x, fp_min_z, fp_max_z = feat["footprint"]

            def _in_fp(x: float, z: float) -> bool:
                return fp_min_x <= x <= fp_max_x and fp_min_z <= z <= fp_max_z

            # Clear overlapping pillars, braziers, rubble, and ore veins from the alcove/ledge footprint
            rm.pillars = tuple(p for p in rm.pillars if not _in_fp(p.x, p.z))
            rm.pillar_coords = tuple((p.x, p.z) for p in rm.pillars if p.state == "intact")
            rm.brazier_coords = tuple((bx, bz) for (bx, bz) in rm.brazier_coords if not _in_fp(bx, bz))
            rm.rubble_coords = tuple(r for r in rm.rubble_coords if not _in_fp(float(r[0]), float(r[1])))
            rm.ore_deposits = [od for od in rm.ore_deposits if not _in_fp(od.x, od.z)]
            # Push any existing ground monsters out of the newly installed footprint
            for m in rm.monsters:
                if _in_fp(m.x, m.z):
                    if wall_dir == "N":
                        m.z = round(fp_min_z - 0.8, 2)
                    elif wall_dir == "S":
                        m.z = round(fp_max_z + 0.8, 2)
                    elif wall_dir == "E":
                        m.x = round(fp_min_x - 0.8, 2)
                    else:
                        m.x = round(fp_max_x + 0.8, 2)
                    m.home_x, m.home_z = m.x, m.z

            if feat["floor_zone"] is not None:
                rm.floor_zones = (*rm.floor_zones, feat["floor_zone"])
            if feat["grate_barrier"] is not None:
                rm.grate_barriers = (*rm.grate_barriers, feat["grate_barrier"])
            if feat["interactive"] is not None:
                rm.interactives.append(feat["interactive"])

            ax, az, ay, afacing = feat["anchor"]
            has_locked_chest = any(getattr(m, "is_locked", False) for m in rm.monsters)
            if mode == "vault":
                rm.mobility_feature_kind = "leap_vault" if geom_kind == "leap_ledge" else "blink_vault"
                is_locked = (not has_locked_chest) and (mrng.random() < 0.55)
                chest_kw = {"is_locked": True, "trap": DEFAULT_LOCKED_CHEST_TRAP} if is_locked else {}
                rm.monsters.append(
                    spawn_monster(
                        species_id="loot_chest",
                        monster_id=f"{theme}_r{rm.room_id:02d}_mobility_chest",
                        x=ax,
                        z=az,
                        y=ay,
                        temperament="passive",
                        facing_deg=afacing,
                        seed=seed + rm.room_id * 193 + 7,
                        **chest_kw,
                    )
                )
            else:
                rm.mobility_feature_kind = "leap_perch" if geom_kind == "leap_ledge" else "blink_perch"
                # Prefer relocating an existing ranged/caster combat monster in this room onto the perch
                # (keeps theme rosters and per-room species caps intact).
                combat_in_room = [
                    m
                    for m in rm.monsters
                    if m.family not in NON_REQUIRED_ROOM_FAMILIES and not m.is_player_ally
                ]
                perch_mob = next(
                    (
                        m
                        for m in combat_in_room
                        if hasattr(m, "try_ranged_attack") or hasattr(m, "try_cast_spell")
                    ),
                    combat_in_room[0] if combat_in_room else None,
                )
                if perch_mob is not None:
                    perch_mob.x = ax
                    perch_mob.z = az
                    perch_mob.y = ay
                    perch_mob.home_x = ax
                    perch_mob.home_z = az
                    perch_mob.facing_deg = afacing
                    perch_mob._initial_facing_deg = afacing
                else:
                    fallback_sp = next(
                        (
                            m.species_id
                            for other_rm in rooms
                            for m in other_rm.monsters
                            if m.family not in NON_REQUIRED_ROOM_FAMILIES and not m.is_player_ally
                        ),
                        "mage",
                    )
                    perch_mob = spawn_monster(
                        species_id=fallback_sp,
                        monster_id=f"{theme}_r{rm.room_id:02d}_perched_0",
                        x=ax,
                        z=az,
                        y=ay,
                        temperament="aggressive",
                        facing_deg=afacing,
                        seed=seed + rm.room_id * 211 + 13,
                    )
                    rm.monsters.append(perch_mob)
                if geom_kind == "leap_ledge":
                    perch_mob.perched_on_ledge = True
                # Bonus reward chest beside the perched enemy (50% locked & trapped if room has no other locked chest)
                if mrng.random() < 0.65 and feat["extra_slots"]:
                    cx, cz, cy_c = feat["extra_slots"][0]
                    is_locked = (not has_locked_chest) and (mrng.random() < 0.50)
                    chest_kw = {"is_locked": True, "trap": DEFAULT_LOCKED_CHEST_TRAP} if is_locked else {}
                    rm.monsters.append(
                        spawn_monster(
                            species_id="loot_chest",
                            monster_id=f"{theme}_r{rm.room_id:02d}_perch_chest",
                            x=cx,
                            z=cz,
                            y=cy_c,
                            temperament="passive",
                            facing_deg=afacing,
                            seed=seed + rm.room_id * 223 + 17,
                            **chest_kw,
                        )
                    )

            rm._snapshot_initial_spawns()

        eligible_side = [rm for rm in rooms if rm.is_side_room and _eligible_walls(rm)]
        eligible_any = [rm for rm in rooms if _eligible_walls(rm)]
        used_ids: set[int] = set()

        # 1. Perched-enemy rooms strictly in side rooms (1 to 3 per tomb, alternating Leap ledge / Blink grate)
        mrng.shuffle(eligible_side)
        perch_target = min(len(eligible_side), max(1, len(eligible_side) // 4)) if eligible_side else 0
        for idx, rm in enumerate(eligible_side[:perch_target]):
            walls = _eligible_walls(rm)
            geom_kind = "leap_ledge" if (idx % 2 == 0) else "blink_grate"
            _install(rm, mrng.choice(walls), geom_kind, "perch")
            used_ids.add(rm.room_id)

        # 2. Optional Leap & Blink treasure vaults (at least 1 of each when rooms are available)
        vault_cands = [rm for rm in eligible_any if rm.room_id not in used_ids]
        mrng.shuffle(vault_cands)
        vault_target = min(len(vault_cands), max(2, len(vault_cands) // 5)) if vault_cands else 0
        for idx, rm in enumerate(vault_cands[:vault_target]):
            walls = _eligible_walls(rm)
            geom_kind = "leap_ledge" if (idx % 2 == 0) else "blink_grate"
            _install(rm, mrng.choice(walls), geom_kind, "vault")
            used_ids.add(rm.room_id)

    @classmethod
    def _grow_room_grid(cls, coord_to_id, coords, doors_map, n, reserved_outside, rng):
        """Grow the connected polyomino of rooms by randomized branching."""
        # 2. Grow a connected N-block 2D dungeon polyomino via randomized branching frontier
        for rid in range(1, n):
            candidates: list[tuple[int, str, int, int]] = []
            weights: list[float] = []
            for u, (ux, uz) in enumerate(coords):
                if len(doors_map[u]) >= 4:
                    continue
                for d in CARDINAL_DIRS:
                    if d in doors_map[u]:
                        continue
                    ox, oz = DIR_OFFSETS[d]
                    nx, nz = ux + ox, uz + oz
                    if (nx, nz) == reserved_outside or (nx, nz) in coord_to_id:
                        continue
                    # Count already-occupied neighbors (favor branching corridors over one solid blob)
                    adj_n = sum(
                        1 for ad in CARDINAL_DIRS
                        if (nx + DIR_OFFSETS[ad][0], nz + DIR_OFFSETS[ad][1]) in coord_to_id
                    )
                    w = 3.2 if adj_n == 1 else (1.4 if adj_n == 2 else 0.45)
                    # Gently encourage north/sideways growth while keeping the map compact
                    if abs(nx) <= 4 and -1 <= nz <= 7:
                        w *= 1.6
                    candidates.append((u, d, nx, nz))
                    weights.append(w)

            u, d, nx, nz = rng.choices(candidates, weights=weights, k=1)[0]
            coords.append((nx, nz))
            coord_to_id[(nx, nz)] = rid
            doors_map[u][d] = rid
            doors_map[rid][DIR_OPPOSITE[d]] = u

    @classmethod
    def _furnish_sanctum(cls, seed, theme, braziers, hx, hz, pillars, rid, rm_doors, rm_monsters, return_portal_pos):
        """Place the guardian and hoard of the final sanctum room."""
        # Pick two prominent clear spotlight spots on non-door axes first (with clean diagonal fallbacks)
        preferred_spots: list[tuple[float, float]] = []
        for d_key, pt in (
            ("N", (0.0, 5.4)),
            ("S", (0.0, -5.4)),
            ("E", (5.4, 0.0)),
            ("W", (-5.4, 0.0)),
        ):
            if d_key not in rm_doors:
                preferred_spots.append(pt)
        preferred_spots.extend([(-7.4, 0.0), (7.4, 0.0), (0.0, 5.8), (0.0, -5.8)])

        chosen_spots: list[tuple[float, float]] = []
        for sx, sz in preferred_spots:
            if not _is_clear_of_doors(sx, sz, hx, hz, rm_doors, clearance=3.2):
                continue
            if any((sx - px) ** 2 + (sz - pz) ** 2 < 2.6 ** 2 for px, pz in pillars):
                continue
            if any((sx - bx) ** 2 + (sz - bz) ** 2 < 2.2 ** 2 for bx, bz in braziers):
                continue
            if any((sx - cx) ** 2 + (sz - cz) ** 2 < 4.0 ** 2 for cx, cz in chosen_spots):
                continue
            chosen_spots.append((sx, sz))
            if len(chosen_spots) == 2:
                break

        chest_x, chest_z = chosen_spots[0] if len(chosen_spots) >= 1 else (0.0, 5.4)
        portal_x, portal_z = chosen_spots[1] if len(chosen_spots) >= 2 else (-5.6, 0.0)
        return_portal_pos = (round(portal_x, 2), round(portal_z, 2))

        # Face the chest toward the Golden Sun Idol / room center
        chest_yaw = math.degrees(math.atan2(-chest_x, -chest_z))
        rm_monsters.append(
            spawn_monster(
                species_id="loot_chest",
                monster_id=f"{theme}_r{rid:02d}_loot_chest",
                x=round(chest_x, 2),
                z=round(chest_z, 2),
                y=0.0,
                temperament="passive",
                facing_deg=round(chest_yaw, 1),
                seed=seed + rid * 97,
            )
        )
        return return_portal_pos

    @classmethod
    def _spawn_sanctum_boss(cls, seed, theme, hx, hz, pillars, rid, rm_doors, rm_monsters, return_portal_pos):
        """Add the tomb's boss (if its theme has one) on the clearest spot around the sanctum centrepiece.

        Runs after the roster and hoard are placed and draws no random numbers, so layouts do not shift.
        """
        species = TOMB_BOSS_BY_THEME.get(theme)
        if species is None:
            return
        taken = [(m.x, m.z) for m in rm_monsters]
        if return_portal_pos is not None:
            taken.append(return_portal_pos)
        candidates = [
            (0.0, 4.6), (0.0, -4.6), (4.6, 0.0), (-4.6, 0.0),
            (4.4, 4.4), (-4.4, 4.4), (4.4, -4.4), (-4.4, -4.4),
        ]

        def room_at(spot: tuple[float, float]) -> float:
            x, z = spot
            if not _is_clear_of_doors(x, z, hx, hz, rm_doors, clearance=3.6):
                return -1.0
            return min(
                [math.hypot(x - ox, z - oz) for ox, oz in (*taken, *pillars)],
                default=99.0,
            )

        bx, bz = max(candidates, key=room_at)
        rm_monsters.append(
            spawn_monster(
                species_id=species,
                monster_id=f"{theme}_r{rid:02d}_{species}",
                x=bx,
                z=bz,
                y=0.0,
                temperament="aggressive",
                facing_deg=round(math.degrees(math.atan2(-bx, -bz)), 1),
                seed=seed + rid * 89,
            )
        )

    @classmethod
    def _spawn_shattered_keep(cls, seed, theme, archetype, depth, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one shattered keep room with its monsters."""
        # Volcanic Shattered Keep holds cohesive Orc & Goblin warbands: Banner Shamans, Sappers, Orcs & Goblins!
        if archetype == "sun_sanctum":
            keep_roster = ["banner_shaman", "keep_sapper", "orc", "goblin"]
        elif depth >= 4 and rid % 3 == 0:
            keep_roster = ["banner_shaman", "orc", "keep_sapper"]
        elif rid % 5 == 1:
            keep_roster = ["banner_shaman", "orc", "goblin"]
        elif rid % 5 == 2:
            keep_roster = ["keep_sapper", "orc", "orc"]
        elif rid % 5 == 3:
            keep_roster = ["banner_shaman", "keep_sapper", "goblin"]
        elif rid % 5 == 4:
            keep_roster = ["keep_sapper", "goblin", "goblin"]
        elif rng.random() < 0.85:
            keep_roster = [rng.choice(["banner_shaman", "keep_sapper", "orc"]), rng.choice(["keep_sapper", "orc", "goblin"])]
        else:
            keep_roster = []

        # Now and then a Magma ooze creeps in alongside the warband (own RNG so layouts don't shift)
        if archetype != "sun_sanctum" and random.Random(seed * 1009 + rid).random() < 0.22:
            keep_roster.append("magma")

        for m_i, sp_id in enumerate(keep_roster[: len(spawn_slots)]):
            mx, mz = spawn_slots[m_i]
            if not _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0):
                continue
            rm_monsters.append(
                spawn_monster(
                    species_id=sp_id,
                    monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                    x=round(mx, 2),
                    z=round(mz, 2),
                    y=0.0,
                    temperament="aggressive",
                    facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                    seed=seed + rid * 31 + m_i,
                )
            )

    @classmethod
    def _spawn_the_ossuary(cls, seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one the ossuary room with its monsters."""
        # The Ossuary holds Petrified Badlands guardians: Petrified Golems, Dread Skulls, Ogres & Ogre Mages!
        if archetype == "sun_sanctum":
            ossuary_roster = ["petrified_golem", "ogre_mage", "dread_skull"]
        elif rid % 5 == 1:
            ossuary_roster = ["petrified_golem", "dread_skull"]
        elif rid % 5 == 2:
            ossuary_roster = ["ogre_mage", "ogre", "dread_skull"]
        elif rid % 5 == 3:
            ossuary_roster = ["dread_skull", "dread_skull", "ogre"]
        elif rid % 5 == 4:
            ossuary_roster = ["petrified_golem", "ogre_mage"]
        elif rng.random() < 0.88:
            ossuary_roster = [
                rng.choice(["petrified_golem", "ogre", "ogre_mage"]),
                rng.choice(["dread_skull", "ogre", "dread_skull"]),
            ]
        else:
            ossuary_roster = []

        for m_i, sp_id in enumerate(ossuary_roster[: len(spawn_slots)]):
            mx, mz = spawn_slots[m_i]
            if not _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0):
                continue
            rm_monsters.append(
                spawn_monster(
                    species_id=sp_id,
                    monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                    x=round(mx, 2),
                    z=round(mz, 2),
                    y=0.0,
                    temperament="aggressive",
                    facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                    seed=seed + rid * 37 + m_i,
                )
            )

    @classmethod
    def _spawn_smugglers_grotto(cls, seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one smugglers grotto room with its monsters."""
        # Tidal sea-cavern filled with Barnacled Hulks, Sea Hags, Drowned Deckhands, Pirates, Seaweed & Crabs!
        if archetype == "sun_sanctum":
            grotto_roster = ["barnacled_hulk", "sea_hag", "drowned_deckhand", "seaweed"]
        elif rid % 4 == 0:
            grotto_roster = ["barnacled_hulk", "sea_hag", "seaweed"]
        elif rid % 4 == 1:
            grotto_roster = ["drowned_deckhand", "sea_hag", "seaweed"]
        elif rid % 4 == 2:
            grotto_roster = ["pirate", "drowned_deckhand", "seaweed", "crab"]
        else:
            grotto_roster = (
                ["barnacled_hulk", "pirate", "crab"]
                if rng.random() < 0.65
                else ["sea_hag", "drowned_deckhand", "seaweed"]
            )

        hostile_grotto = {"pirate", "barnacled_hulk", "sea_hag", "drowned_deckhand"}
        for m_i, sp_id in enumerate(grotto_roster[: len(spawn_slots)]):
            mx, mz = spawn_slots[m_i]
            if not _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=2.6):
                continue
            rm_monsters.append(
                spawn_monster(
                    species_id=sp_id,
                    monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                    x=round(mx, 2),
                    z=round(mz, 2),
                    y=0.0,
                    temperament="aggressive" if sp_id in hostile_grotto else "passive",
                    facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                    seed=seed + rid * 37 + m_i,
                )
            )

    @classmethod
    def _spawn_astral_realm(cls, seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one astral realm room with its monsters."""
        # Astral Realm: Overseer & Tesseract (Fiend) + Ozone, Ink Blot, Quicksilver & Cosmic Tear (Ooze)
        clear_slots = [
            (mx, mz)
            for mx, mz in spawn_slots
            if _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=2.8)
        ]
        if clear_slots:
            room_species: list[str] = []
            if archetype == "sun_sanctum":
                room_species = ["arch_tesseract", "cosmic_tear", "overseer"][: len(clear_slots)]
            elif rid in (4, 8):
                room_species = ["quicksilver", "ozone", "ink_blot"][: len(clear_slots)]
            elif rid in (6, 15):
                room_species = ["echo_shade", "ozone", "ink_blot"][: len(clear_slots)]
            elif rid in (12, 18):
                room_species = ["cosmic_tear", "quicksilver", "tesseract"][: len(clear_slots)]
            elif rng.random() < 0.88:
                deep_room = rid >= 9
                fiend_pool = ["overseer", "tesseract", "echo_shade"] if deep_room else ["overseer", "echo_shade"]
                ooze_pool = (
                    ["ozone", "ink_blot", "quicksilver", "cosmic_tear"]
                    if deep_room
                    else ["ozone", "ink_blot", "quicksilver"]
                )
                if len(clear_slots) >= 2 and rng.random() < 0.56:
                    room_species.append(rng.choice(fiend_pool))
                    n_oz = 2 if (len(clear_slots) >= 3 and rng.random() < 0.55) else 1
                    for _ in range(n_oz):
                        room_species.append(rng.choice(ooze_pool))
                else:
                    n_oz = 2 if (len(clear_slots) >= 2 and rng.random() < 0.58) else 1
                    for _ in range(n_oz):
                        room_species.append(rng.choice(ooze_pool))
            if (
                archetype != "sun_sanctum"
                and room_species
                and len(room_species) < len(clear_slots)
                and "machine_elf" not in room_species
                and (rid in (3, 10) or rid % 5 == 2)
            ):
                room_species.append("machine_elf")
            for m_i, ((mx, mz), sp_id) in enumerate(zip(clear_slots, room_species)):
                rm_monsters.append(
                    spawn_monster(
                        species_id=sp_id,
                        monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                        x=round(mx, 2),
                        z=round(mz, 2),
                        y=0.0,
                        temperament="aggressive",
                        facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                        seed=seed + rid * 41 + m_i,
                    )
                )

    @classmethod
    def _spawn_forsaken_chapel(cls, seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one forsaken chapel room with its monsters."""
        # Populated with Forsaken Chapel denizens:
        # Acolytes, Hierophants, Censer-Bearers, Candelabra Wraiths, Sconce-Crawlers,
        # Brimstone Imps (<= 1/room), Soot Imps, Seers, and Chapel Guardians.
        n_mobs = 4 if archetype == "sun_sanctum" else (3 if rng.random() < 0.56 else (2 if rng.random() < 0.85 else 1))
        clear_slots: list[tuple[float, float]] = [
            (mx, mz)
            for mx, mz in spawn_slots[: max(n_mobs, 1)]
            if _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=2.8)
        ]
        if n_mobs > 0 and clear_slots:
            if archetype == "sun_sanctum":
                # High Altar: Censer-Bearer vanguard, Candelabra Wraith, Hierophant, plus Sconce-Crawler ambush!
                room_species = ["censer_bearer", "candelabra_wraith", "hierophant", "sconce_crawler"][: len(clear_slots)]
            else:
                room_species = []
                # Candelabra Wraith: floating tarnished-brass candelabra whose 5 candles snuff as it casts
                if rng.random() < 0.36:
                    room_species.append("candelabra_wraith")
                # Sconce-Crawler: disguised 3-candle votive dish that unfolds iron spider legs on approach
                if len(room_species) < len(clear_slots) and rng.random() < 0.42:
                    room_species.append("sconce_crawler")
                # Brimstone Imps show up somewhat commonly (~34% of rooms), always solitary w.r.t. other Brimstone Imps
                has_brimstone = False
                if len(room_species) < len(clear_slots) and rng.random() < 0.34:
                    room_species.append("brimstone_imp")
                    has_brimstone = True
                # Soot Imps: playful black imps that can pair with a Brimstone Imp for hijinx OR spawn independently
                if len(room_species) < len(clear_slots):
                    soot_chance = 0.40 if has_brimstone else 0.22
                    if rng.random() < soot_chance:
                        room_species.append("soot_imp")
                # Seer: uncommon floating eldritch eyeball (at most 1 per room)
                if len(room_species) < len(clear_slots) and rng.random() < 0.16:
                    room_species.append("seer")
                # Chapel Guardian: winged stone gargoyle (can spawn with other monsters, NEVER with another gargoyle!)
                if len(room_species) < len(clear_slots) and rng.random() < 0.24:
                    room_species.append("chapel_guardian")
                # Fill remaining slots with Acolytes, Censer-Bearers, Sconce-Crawlers, and Hierophants
                while len(room_species) < len(clear_slots):
                    is_last = len(room_species) == len(clear_slots) - 1
                    if is_last and len(clear_slots) >= 2 and "hierophant" not in room_species and rng.random() < 0.45:
                        room_species.append("hierophant")
                    else:
                        room_species.append(
                            rng.choices(
                                ["acolyte", "censer_bearer", "sconce_crawler", "candelabra_wraith"],
                                weights=[0.38, 0.32, 0.16, 0.14],
                                k=1,
                            )[0]
                        )
                rng.shuffle(room_species)

            for m_i, ((mx, mz), sp_id) in enumerate(zip(clear_slots, room_species)):
                rm_monsters.append(
                    spawn_monster(
                        species_id=sp_id,
                        monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                        x=round(mx, 2),
                        z=round(mz, 2),
                        y=0.0,
                        temperament="aggressive",
                        facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                        seed=seed + rid * 43 + m_i,
                    )
                )
        # Ambient Church Mice: random groups of 1-3 skittering around Forsaken Chapel rooms
        if rid > 0 and rng.random() < 0.56:
            n_mice = rng.randint(1, 3)
            base_mx = rng.uniform(-hx + 2.4, hx - 2.4)
            base_mz = rng.uniform(-hz + 2.4, hz - 2.4)
            if _is_clear_of_doors(base_mx, base_mz, hx, hz, rm_doors, clearance=2.2):
                for mi in range(n_mice):
                    mx_m = max(-hx + 1.6, min(hx - 1.6, base_mx + rng.uniform(-0.85, 0.85)))
                    mz_m = max(-hz + 1.6, min(hz - 1.6, base_mz + rng.uniform(-0.85, 0.85)))
                    rm_monsters.append(
                        spawn_monster(
                            species_id="church_mouse",
                            monster_id=f"{theme}_r{rid:02d}_church_mouse_{mi}",
                            x=round(mx_m, 2),
                            z=round(mz_m, 2),
                            y=0.0,
                            temperament="passive",
                            facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                            seed=seed + rid * 71 + mi * 13,
                        )
                    )

    @classmethod
    def _spawn_crownwatch_catacombs(cls, seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one crownwatch catacombs room with its monsters."""
        # Crownwatch Catacombs: end-game Dwellers, acid-vial-throwing Embalmed, star-sniping Gravesteppers
        # and form-shifting Ectoplasm oozes are the common enemies, in mixed groups of 1-5; a stationary
        # Crimson Congregation (five tiny pleading acolytes buffing the room) sporadically joins, max one per room.
        if archetype == "sun_sanctum":
            n_dwellers = rng.randint(3, 5)
        else:
            n_dwellers = rng.choices([1, 2, 3, 4, 5], weights=[0.30, 0.28, 0.22, 0.12, 0.08], k=1)[0]
        dweller_slots = list(spawn_slots) + [
            (-hx * 0.64, -hz * 0.04),
            (hx * 0.64, hz * 0.04),
            (hx * 0.04, hz * 0.64),
            (-hx * 0.04, -hz * 0.64),
        ]
        # Sporadic Crimson Congregation: at most ONE per room (never the entry room), on its own RNG.
        cong_rng = random.Random(seed * 104729 + rid * 211)
        want_congregation = bool(rid > 0 and cong_rng.random() < (0.5 if archetype == "sun_sanctum" else 0.20))
        if want_congregation:
            n_dwellers = min(n_dwellers, 4)  # keep the room at <= 5 monsters in total
        placed = 0
        used_slots: list[tuple[float, float]] = []
        # Separate RNG so the Dweller/Embalmed split never perturbs the dungeon layout rolls.
        mix_rng = random.Random(seed * 7919 + rid * 131)
        # Rooms hold one end-game species or a mix: the three mobs spawn independently.
        room_mix = mix_rng.choices(
            ["dweller", "embalmed", "gravestepper", "ectoplasm", "mixed"],
            weights=[0.22, 0.16, 0.16, 0.16, 0.30],
            k=1,
        )[0]
        for mx, mz in dweller_slots:
            if placed >= n_dwellers:
                break
            if not _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0):
                continue
            if room_mix != "mixed":
                species = room_mix
            else:
                species = mix_rng.choice(("dweller", "embalmed", "gravestepper", "ectoplasm"))
            rm_monsters.append(
                spawn_monster(
                    species_id=species,
                    monster_id=f"{theme}_r{rid:02d}_{species}_{placed}",
                    x=round(mx, 2),
                    z=round(mz, 2),
                    y=0.0,
                    temperament="aggressive",
                    facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                    seed=seed + rid * 47 + placed,
                )
            )
            used_slots.append((mx, mz))
            placed += 1
        if want_congregation:
            free = [
                (mx, mz)
                for mx, mz in reversed(dweller_slots)
                if (mx, mz) not in used_slots and _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0)
            ]
            if free:
                cx, cz = free[0]
                rm_monsters.append(
                    spawn_monster(
                        species_id="congregation",
                        monster_id=f"{theme}_r{rid:02d}_congregation_0",
                        x=round(cx, 2),
                        z=round(cz, 2),
                        y=0.0,
                        temperament="aggressive",
                        facing_deg=round(cong_rng.uniform(-180.0, 180.0), 1),
                        seed=seed + rid * 61,
                    )
                )

    @classmethod
    def _spawn_desecrated_fane(cls, seed, theme, archetype, depth, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one desecrated fane room with its monsters."""
        # Desecrated Fane: eerie drowned belfry haunted by elusive geometric Machine Elves
        clear_slots = [
            (mx, mz)
            for mx, mz in spawn_slots
            if _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=2.8)
        ]
        if clear_slots:
            if archetype == "sun_sanctum":
                n_elves = min(2, len(clear_slots))
            elif rid in (2, 7, 13) or rng.random() < 0.45:
                n_elves = 2 if (len(clear_slots) >= 2 and depth >= 4 and rng.random() < 0.35) else 1
            else:
                n_elves = 0
            for m_i, (mx, mz) in enumerate(clear_slots[:n_elves]):
                rm_monsters.append(
                    spawn_monster(
                        species_id="machine_elf",
                        monster_id=f"{theme}_r{rid:02d}_machine_elf_{m_i}",
                        x=round(mx, 2),
                        z=round(mz, 2),
                        y=0.0,
                        temperament="aggressive",
                        facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                        seed=seed + rid * 53 + m_i,
                    )
                )
            # Cobalt Demons: pudgy magic-reflecting fiends lurk in the remaining free spots
            # (never in the entry narthex; the Sanctum is always guarded by one).
            demon_slots = clear_slots[n_elves:]
            if rid > 0 and demon_slots:
                if archetype == "sun_sanctum":
                    n_demons = 1
                elif rng.random() < 0.42:
                    n_demons = 2 if (len(demon_slots) >= 2 and depth >= 4 and rng.random() < 0.30) else 1
                else:
                    n_demons = 0
                for d_i, (mx, mz) in enumerate(demon_slots[:n_demons]):
                    rm_monsters.append(
                        spawn_monster(
                            species_id="cobalt_demon",
                            monster_id=f"{theme}_r{rid:02d}_cobalt_demon_{d_i}",
                            x=round(mx, 2),
                            z=round(mz, 2),
                            y=0.0,
                            temperament="aggressive",
                            facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                            seed=seed + rid * 59 + d_i,
                        )
                    )

    @classmethod
    def _spawn_echoing_caverns(cls, seed, theme, archetype, depth, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one echoing caverns room with its monsters."""
        # Echoing Caverns (Sunken Runeforge Hold of Ironpeak):
        # Depth-paced Dwarven ecosystem led by Zombie Dwarves (>=14 across the 25 rooms),
        # Sconce Crawlers, Keep Sappers, Cobalt Demons, and
        # awakened Runeforge Sentinels guarding the deep smelter vaults & Eternal Anvil!
        clear_slots = [
            (mx, mz)
            for mx, mz in spawn_slots
            if _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0)
        ]
        if archetype == "sun_sanctum":
            sanctum_roster = ["runeforge_sentinel", "zombie_dwarf", "zombie_dwarf"]
            for m_i, (mx, mz) in enumerate(clear_slots[: len(sanctum_roster)]):
                sp_id = sanctum_roster[m_i]
                rm_monsters.append(
                    spawn_monster(
                        species_id=sp_id,
                        monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                        x=round(mx, 2),
                        z=round(mz, 2),
                        y=0.0,
                        temperament="aggressive",
                        facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                        seed=seed + rid * 31 + m_i,
                    )
                )
        elif rid > 0 and clear_slots:
            r_dens = rng.random()
            if depth >= 4:
                n_mon = 3 if r_dens < 0.34 else (2 if r_dens < 0.84 else 1)
            elif depth >= 2:
                n_mon = 2 if r_dens < 0.62 else (1 if r_dens < 0.92 else 0)
            else:
                n_mon = 2 if r_dens < 0.35 else (1 if r_dens < 0.88 else 0)
            has_sentinel_in_room = False
            for m_i, (mx, mz) in enumerate(clear_slots[:n_mon]):
                if m_i == 0:
                    # Guarantee strong Zombie Dwarf backbone across the hold
                    sp_id = (
                        "zombie_dwarf"
                        if rng.random() < 0.72
                        else ("sconce_crawler" if depth <= 3 else "cobalt_demon")
                    )
                else:
                    if depth >= 4:
                        pool = ["zombie_dwarf", "keep_sapper", "cobalt_demon"]
                        wts = [0.58, 0.20, 0.22]
                        if not has_sentinel_in_room:
                            pool.append("runeforge_sentinel")
                            wts.append(0.24)
                        sp_id = rng.choices(pool, weights=wts, k=1)[0]
                    elif depth >= 2:
                        sp_id = rng.choices(
                            ["zombie_dwarf", "sconce_crawler", "cobalt_demon"],
                            weights=[0.70, 0.18, 0.12],
                            k=1,
                        )[0]
                    else:
                        sp_id = rng.choices(
                            ["zombie_dwarf", "sconce_crawler"],
                            weights=[0.78, 0.22],
                            k=1,
                        )[0]
                if sp_id == "runeforge_sentinel":
                    has_sentinel_in_room = True
                rm_monsters.append(
                    spawn_monster(
                        species_id=sp_id,
                        monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                        x=round(mx, 2),
                        z=round(mz, 2),
                        y=0.0,
                        temperament="aggressive",
                        facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                        seed=seed + rid * 31 + m_i,
                    )
                )

    @classmethod
    def _spawn_sun_tomb(cls, seed, theme, archetype, hx, hz, rid, rm_doors, rm_monsters, rng, spawn_slots):
        """Populate one sun tomb room with its monsters."""
        r_dens = rng.random()
        if archetype == "sun_sanctum":
            n_mon = 4
        else:
            n_mon = 3 if r_dens < 0.38 else (2 if r_dens < 0.86 else (1 if r_dens < 0.96 else 0))

        valid_slots = [
            (mx, mz)
            for mx, mz in spawn_slots[:n_mon]
            if _is_clear_of_doors(mx, mz, hx, hz, rm_doors, clearance=3.0)
        ]
        has_cleric_in_room = False
        for m_i, (mx, mz) in enumerate(valid_slots):
            if True:
                # Sunken Tomb (Red-Rock Mesa): Mummy, Ghost, Skeleton, and Zombie common; Skeleton Mage uncommon;
                # Undead Clerics can spawn alone occasionally but strongly prefer multi-monster rooms to buff/heal allies.
                temp = "aggressive" if (archetype == "sun_sanctum" or rng.random() < 0.70) else "passive"
                cleric_w = 0.0 if has_cleric_in_room else (0.12 if len(valid_slots) >= 2 else 0.03)
                if archetype == "sun_sanctum":
                    sp_id = ("skeleton", "zombie", "skeleton", "zombie")[min(m_i, 3)]
                elif archetype in ("obelisk_chamber", "sunken_mosaic"):
                    sp_id = rng.choices(
                        ["mummy", "ghost", "skeleton", "zombie", "mage", "undead_cleric"],
                        weights=[0.22, 0.23, 0.19, 0.17, 0.09, cleric_w],
                        k=1,
                    )[0]
                elif archetype in ("catacomb_vault", "oasis_grotto"):
                    sp_id = rng.choices(
                        ["mummy", "ghost", "skeleton", "zombie", "mage", "undead_cleric"],
                        weights=[0.25, 0.21, 0.18, 0.21, 0.07, cleric_w],
                        k=1,
                    )[0]
                else:
                    sp_id = rng.choices(
                        ["mummy", "ghost", "skeleton", "zombie", "mage", "undead_cleric"],
                        weights=[0.21, 0.21, 0.21, 0.19, 0.08, cleric_w],
                        k=1,
                    )[0]
                if sp_id == "undead_cleric":
                    has_cleric_in_room = True
            rm_monsters.append(
                spawn_monster(
                    species_id=sp_id,
                    monster_id=f"{theme}_r{rid:02d}_{sp_id}_{m_i}",
                    x=round(mx, 2),
                    z=round(mz, 2),
                    y=0.0,
                    temperament=temp,
                    facing_deg=round(rng.uniform(-180.0, 180.0), 1),
                    seed=seed + rid * 31 + m_i,
                )
            )

    def sanctum_direction_hint(self, from_room_id: int) -> str:
        """Return a readable compass & distance hint from `from_room_id` toward the deepest Sanctum."""
        cur = self.get_room(from_room_id)
        sanctum = next((r for r in self.rooms if r.archetype == "sun_sanctum"), None)
        if sanctum is None or sanctum.room_id == cur.room_id:
            return "The journal's final entry reads: 'We have reached the Sanctum.'"
        dx = sanctum.grid_x - cur.grid_x
        dz = sanctum.grid_z - cur.grid_z
        ns = "North" if dz > 0 else ("South" if dz < 0 else "")
        ew = "East" if dx > 0 else ("West" if dx < 0 else "")
        cardinal = f"{ns}{ew.lower()}" if (ns and ew) else (ns or ew or "nearby")
        dist_map: dict[int, int] = {cur.room_id: 0}
        q = [cur.room_id]
        qi = 0
        while qi < len(q):
            u = q[qi]
            qi += 1
            if u == sanctum.room_id:
                break
            for nxt in self.get_room(u).doors.values():
                if nxt >= 0 and nxt not in dist_map:
                    dist_map[nxt] = dist_map[u] + 1
                    q.append(nxt)
        hops = dist_map.get(sanctum.room_id, abs(dx) + abs(dz))
        unit = "chamber" if hops == 1 else "chambers"
        return f"Explorer's Journal: 'The Sanctum lies to the {cardinal} — {hops} {unit} away.'"

    def activate_room_interactive(
        self,
        room_id: int,
        ix: RoomInteractiveSpec,
        *,
        player_max_hp: int = 100,
    ) -> dict:
        """Trigger a room's `[F]` interactive prop (journal hint, cold shrine heal/light, or alcove lever)."""
        rm = self.get_room(room_id)
        if ix.kind == "camp_journal":
            ix.activated = True
            return {"kind": "camp_journal", "message": self.sanctum_direction_hint(room_id)}

        if ix.activated:
            return {"kind": ix.kind, "already_used": True, "message": "Already activated."}

        ix.activated = True
        if ix.kind == "cold_shrine":
            rm.light_mult = max(float(rm.light_mult), 1.04)
            heal_amt = max(10, int(round(player_max_hp * 0.15)))
            return {
                "kind": "cold_shrine",
                "heal": heal_amt,
                "message": f"Cold Shrine kindled — warm light fills the room (+{heal_amt} HP)!",
            }

        if ix.kind == "grate_latch":
            opened: list[str] = []
            for gb in rm.grate_barriers:
                if gb.barrier_id not in rm.opened_grates:
                    rm.opened_grates.add(gb.barrier_id)
                    opened.append(gb.barrier_id)
            return {
                "kind": "grate_latch",
                "opened_grates": opened,
                "message": "Unbarred the iron grate from the inside — the portcullis lifts!",
            }

        if ix.kind == "alcove_lever":
            locked = next(
                (m for m in rm.monsters if m.alive and not m.removed and getattr(m, "is_locked", False)),
                None,
            )
            if locked is not None:
                locked.is_locked = False
                locked.was_locked = False
                return {
                    "kind": "alcove_lever",
                    "unlocked_chest": locked,
                    "message": "Stone Lever pulled — hidden bolts release the locked chest!",
                }
            cx = round(max(-rm.half_x + 2.0, min(rm.half_x - 2.0, ix.x * 0.72)), 2)
            cz = round(max(-rm.half_z + 2.0, min(rm.half_z - 2.0, ix.z * 0.72)), 2)
            cy_f = round(sample_floor_zones(cx, cz, rm.floor_zones)[0], 3)
            bonus = spawn_monster(
                species_id="loot_chest",
                monster_id=f"{rm.theme}_r{rm.room_id:02d}_lever_chest",
                x=cx,
                z=cz,
                y=cy_f,
                temperament="passive",
                facing_deg=round(math.degrees(math.atan2(-cx, -cz)), 1),
                seed=self.seed + rm.room_id * 173,
            )
            rm.monsters.append(bonus)
            return {
                "kind": "alcove_lever",
                "spawned_chest": bonus,
                "message": "Stone Lever pulled — a hidden treasure cache rises from the stone!",
            }

        return {"kind": ix.kind, "message": "Nothing happens."}


def _infestation_guardians(spec: TombRoomSpec, count: int, seed: int) -> list[Monster]:
    """Up to `count` extra guardians for `spec`, copied from its ordinary (non-boss) residents."""
    residents = [
        m for m in spec.monsters
        if m.family not in NON_REQUIRED_ROOM_FAMILIES
        and m.temperament == "aggressive"
        and not m.is_player_ally
        and m.monster_rank != "boss"
        and m.species_id not in TOMB_BOSS_BY_THEME.values()
        and not getattr(m, "perched_on_ledge", False)
        and abs(m.y) < 0.1
    ]
    if not residents:
        return []
    world = TombRoomWorldData(spec)
    taken = [(m.home_x, m.home_z) for m in spec.monsters]
    out: list[Monster] = []
    for i in range(count):
        base = residents[zlib.crc32(f"{seed}|{spec.room_id}|{i}".encode()) % len(residents)]
        turn = zlib.crc32(f"{base.id}|{i}".encode()) % 12
        for step in range(24):
            ang = math.tau * ((turn + step) % 12) / 12.0
            rad = 2.0 if step < 12 else 3.2
            x, z = base.home_x + math.cos(ang) * rad, base.home_z + math.sin(ang) * rad
            cx, cz = world.resolve_collisions(x, z, player_radius=max(0.5, base.collision_radius + 0.15))
            floor_y, wet = world.sample_ground(x, z)
            if (
                math.hypot(cx - x, cz - z) < 1e-3
                and not wet
                and abs(floor_y) < 0.05
                and _is_clear_of_doors(x, z, spec.half_x, spec.half_z, spec.doors, clearance=3.0)
                and all(math.hypot(x - ox, z - oz) >= 1.2 for ox, oz in taken)
            ):
                out.append(spawn_monster(
                    species_id=base.species_id, monster_id=f"{spec.theme}_r{spec.room_id:02d}_{i}{INFESTATION_SUFFIX}",
                    x=round(x, 2), z=round(z, 2), y=0.0, temperament="aggressive",
                    facing_deg=round(math.degrees(ang), 1), seed=seed + spec.room_id * 41 + i,
                ))
                taken.append((x, z))
                break
    return out


class TombRoomWorldData:
    """Engine-agnostic ground, collision, doorway trigger, and camera-bounds adapter for one active TombRoomSpec."""

    TIDE_PERIOD_S: float = 28.0
    is_dungeon_world: bool = True
    TIDE_LOW_Y: float = -0.32
    TIDE_HIGH_Y: float = 0.36
    TIDE_WADE_THRESHOLD: float = 0.06

    def __init__(self, spec: TombRoomSpec) -> None:
        self.spec = spec
        self.colliders: list[CircleCollider] = []
        self.ore_deposits: list[OreDeposit] = spec.ore_deposits
        self.tide_level: float = self.TIDE_LOW_Y
        self.camera_bounds: tuple[float, float, float, float, float] = (
            -spec.half_x + 0.65,
            spec.half_x - 0.65,
            -spec.half_z + 0.65,
            spec.half_z - 0.65,
            spec.ceil_y - 0.65,
        )
        # Cutaway camera: ceiling/near walls/occluding pillars are hidden, so the camera may sit outside the room.
        # `camera_bounds` stays the tight room box (used for room-entry framing); the rig clamps to this wider box.
        self.camera_cutaway: bool = True
        m = CUTAWAY_MARGIN
        b = self.camera_bounds
        self.camera_cutaway_bounds: tuple[float, float, float, float, float] = (
            b[0] - m, b[1] + m, b[2] - m, b[3] + m, b[4]
        )
        self._build_colliders()

    def update_tide(self, time_s: float) -> float:
        """Advance Smuggler's Grotto rising/ebbing tidewater level and return current water Y."""
        if self.spec.theme != "smugglers_grotto":
            self.tide_level = self.TIDE_LOW_Y
            return self.tide_level
        phase = (float(time_s) * (2.0 * math.pi / self.TIDE_PERIOD_S)) + (self.spec.room_id * 0.55)
        u = 0.5 - 0.5 * math.cos(phase)  # smooth 0..1..0 tidal cycle
        self.tide_level = self.TIDE_LOW_Y + (self.TIDE_HIGH_Y - self.TIDE_LOW_Y) * u
        return self.tide_level

    @property
    def is_high_tide(self) -> bool:
        return self.spec.theme == "smugglers_grotto" and self.tide_level > self.TIDE_WADE_THRESHOLD

    def _build_colliders(self) -> None:
        s = self.spec
        for ox, oz, orad in collect_layout_colliders(s.pillars, s.brazier_coords, s.focal_features):
            self.colliders.append(CircleCollider(ox, oz, orad))
        if s.theme == "valor":
            from world.valor_interior import valor_room_colliders

            for ox, oz, orad in valor_room_colliders(s):
                self.colliders.append(CircleCollider(ox, oz, orad))
        for dep in s.ore_deposits:
            self.colliders.append(CircleCollider(dep.x, dep.z, 0.82 * dep.scale))
        # Doorway arch jambs flanking each open door so players pass cleanly through the arch
        hx, hz = s.half_x, s.half_z
        for d in s.doors:
            if d == "N":
                self.colliders.append(CircleCollider(-1.72, hz - 0.35, 0.34))
                self.colliders.append(CircleCollider(1.72, hz - 0.35, 0.34))
            elif d == "S":
                self.colliders.append(CircleCollider(-1.72, -hz + 0.35, 0.34))
                self.colliders.append(CircleCollider(1.72, -hz + 0.35, 0.34))
            elif d == "E":
                self.colliders.append(CircleCollider(hx - 0.35, -1.72, 0.34))
                self.colliders.append(CircleCollider(hx - 0.35, 1.72, 0.34))
            elif d == "W":
                self.colliders.append(CircleCollider(-hx + 0.35, -1.72, 0.34))
                self.colliders.append(CircleCollider(-hx + 0.35, 1.72, 0.34))
        # Sanctum return-portal twin pillars
        if s.return_portal_pos is not None:
            rx, rz = s.return_portal_pos
            self.colliders.append(CircleCollider(rx - 1.10, rz, 0.36))
            self.colliders.append(CircleCollider(rx + 1.10, rz, 0.36))
        # Interactive shrine / lever pedestals
        for ix in s.interactives:
            if ix.kind in ("cold_shrine", "alcove_lever"):
                self.colliders.append(CircleCollider(ix.x, ix.z, 0.44))
        # Rubble / barrel / minecart / pod props
        for rub in getattr(s, "rubble_coords", ()):
            self.colliders.append(CircleCollider(float(rub[0]), float(rub[1]), 0.46))
        # Extended 2-circle coverage for oriented sarcophagus focal features
        for feat in s.focal_features:
            if feat.kind == "sarcophagus":
                rad = math.radians(float(getattr(feat, "rot_y", 0.0)))
                off = 0.65 * float(feat.scale)
                for sgn in (-1.0, 1.0):
                    self.colliders.append(
                        CircleCollider(
                            feat.x + math.sin(rad) * off * sgn,
                            feat.z + math.cos(rad) * off * sgn,
                            0.62 * float(feat.scale),
                        )
                    )

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        """Return (floor_y, is_in_water) inside the active room (including Smuggler's Grotto rising tidewater)."""
        floor_y, in_water = sample_floor_zones(x, z, self.spec.floor_zones)
        for feat in self.spec.focal_features:
            dx = x - feat.x
            dz = z - feat.z
            sc = float(feat.scale)
            if feat.kind == "idol_altar":
                if abs(dx) <= 2.3 * sc and abs(dz) <= 2.3 * sc:
                    floor_y = max(floor_y, 0.56)
                elif abs(dx) <= 3.3 * sc and abs(dz) <= 3.3 * sc:
                    floor_y = max(floor_y, 0.28)
            elif feat.kind == "oasis_pool":
                r = 2.4 * sc
                if dx * dx + dz * dz <= r * r:
                    floor_y = min(floor_y, -0.22)
                    in_water = True
        if self.spec.theme == "smugglers_grotto" and self.tide_level > floor_y + self.TIDE_WADE_THRESHOLD:
            in_water = True
        return floor_y, in_water

    @staticmethod
    def _push_out_aabb(
        x: float,
        z: float,
        radius: float,
        min_x: float,
        max_x: float,
        min_z: float,
        max_z: float,
    ) -> tuple[float, float]:
        """Push a circle `(x, z, radius)` cleanly out of an axis-aligned rectangle."""
        cx = max(min_x, min(max_x, x))
        cz = max(min_z, min(max_z, z))
        dx = x - cx
        dz = z - cz
        d2 = dx * dx + dz * dz
        if d2 >= radius * radius:
            return x, z
        if d2 > 1e-8:
            d = math.sqrt(d2)
            push = radius - d
            return x + (dx / d) * push, z + (dz / d) * push
        # Center is inside the box: push out along the shortest axis
        pen_l = abs(x - min_x) + radius
        pen_r = abs(max_x - x) + radius
        pen_b = abs(z - min_z) + radius
        pen_t = abs(max_z - z) + radius
        m = min(pen_l, pen_r, pen_b, pen_t)
        if m == pen_l:
            return min_x - radius, z
        if m == pen_r:
            return max_x + radius, z
        if m == pen_b:
            return x, min_z - radius
        return x, max_z + radius

    def resolve_collisions(
        self,
        x: float,
        z: float,
        player_radius: float = 0.35,
        *,
        ignore_grates: bool = False,
    ) -> tuple[float, float]:
        """Clamp explorer inside room walls and push cleanly out of pillars, centerpieces, ore veins, and grates."""
        hx, hz = self.spec.half_x, self.spec.half_z
        x = max(-hx + player_radius + 0.25, min(hx - player_radius - 0.25, x))
        z = max(-hz + player_radius + 0.25, min(hz - player_radius - 0.25, z))
        for col in self.colliders:
            dx = x - col.x
            dz = z - col.z
            min_d = col.radius + player_radius
            d2 = dx * dx + dz * dz
            if d2 < min_d * min_d:
                d = math.sqrt(d2) if d2 > 1e-8 else 1e-4
                push = min_d - d
                x += (dx / d) * push
                z += (dz / d) * push
        for gb in self.spec.grate_barriers:
            # Stone side-flank walls are always solid (block walking, Leap, and Blink)
            for smin_x, smax_x, smin_z, smax_z in gb.side_aabbs:
                x, z = self._push_out_aabb(x, z, player_radius, smin_x, smax_x, smin_z, smax_z)
            # Front iron portcullis blocks walking/Leap/melee unless opened or phased through by Blink
            if not ignore_grates and gb.barrier_id not in self.spec.opened_grates:
                x, z = self._push_out_aabb(x, z, player_radius, gb.min_x, gb.max_x, gb.min_z, gb.max_z)
        # Re-clamp inside room walls after collider push-outs
        x = max(-hx + player_radius + 0.25, min(hx - player_radius - 0.25, x))
        z = max(-hz + player_radius + 0.25, min(hz - player_radius - 0.25, z))
        return x, z

    def resolve_blink_collisions(self, x: float, z: float, player_radius: float = 0.45) -> tuple[float, float]:
        """Collision check for Adept's Blink: phases through iron grates while stopping at solid walls."""
        return self.resolve_collisions(x, z, player_radius=player_radius, ignore_grates=True)

    def is_isolated_location(
        self,
        tx: float,
        tz: float,
        ty: float,
        fx: float,
        fz: float,
        fy: float,
    ) -> bool:
        """Return True if `(tx, tz, ty)` cannot be walked to from `(fx, fz, fy)` (requires Leap or Blink)."""
        if abs(ty - fy) > 0.72:
            return True
        for gb in self.spec.grate_barriers:
            if gb.barrier_id in self.spec.opened_grates:
                continue
            if gb.contains_cell(tx, tz) != gb.contains_cell(fx, fz):
                return True
        return False

    def find_nearby_door(self, px: float, pz: float, trigger_radius: float = 2.45) -> tuple[str, int] | None:
        """Return `(direction, target_room_id)` if explorer is standing near one of this room's doors."""
        best: tuple[str, int] | None = None
        best_d2 = trigger_radius * trigger_radius
        for direction, target_id in self.spec.doors.items():
            dx_w, dz_w = self.spec.door_world_pos(direction)
            d2 = (px - dx_w) ** 2 + (pz - dz_w) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = (direction, target_id)
        return best

    def find_nearby_interactive(
        self,
        px: float,
        pz: float,
        trigger_radius: float = 2.4,
    ) -> RoomInteractiveSpec | None:
        """Return the nearest available `[F]` interactive prop inside this room."""
        best: RoomInteractiveSpec | None = None
        best_d2 = trigger_radius * trigger_radius
        for ix in self.spec.interactives:
            if ix.activated and ix.kind != "camp_journal":
                continue
            if ix.kind == "grate_latch":
                # Inside-only latch: explorer must be inside the barred alcove to unbar it
                inside_any = any(
                    gb.barrier_id not in self.spec.opened_grates and gb.contains_cell(px, pz, margin=0.35)
                    for gb in self.spec.grate_barriers
                )
                if not inside_any:
                    continue
            d2 = (px - ix.x) ** 2 + (pz - ix.z) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = ix
        return best

    def is_near_return_portal(self, px: float, pz: float, trigger_radius: float = 2.4) -> bool:
        """Return True if this room has a Return Portal and the explorer is standing within activation range."""
        if self.spec.return_portal_pos is None:
            return False
        rx, rz = self.spec.return_portal_pos
        return ((px - rx) ** 2 + (pz - rz) ** 2) <= (trigger_radius * trigger_radius)
