"""Engine-agnostic Fishing Profession logic for mesa-adventure.

Includes 12 zone-specific blocky fish species across Red-Rock Mesa, Emerald Valley,
and Alpine Peaks, skill-scaled chill bite/catch mechanics, and shoreline cast scanning.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from assets.professions.core import RARITY_XP, PlayerProfile, shiny_bonus_now
from core.ecology import active_ecology
from world.farshore_data import FAR_SHORE_TOOL_TIER
from world.overworld_data import WorldData, dominant_biome, sample_terrain_height, sample_water_level


@dataclass(frozen=True)
class FishSpecies:
    id: str
    name: str
    biome: str                           # "mesa" | "valley" | "alpine"
    rarity: str                          # "common" | "uncommon" | "rare" | "mythic"
    min_cm: float
    max_cm: float
    body_shape: str                      # "plump" | "sleek" | "whisker" | "titan"
    body_rgb: tuple[int, int, int]
    belly_rgb: tuple[int, int, int]
    fin_rgb: tuple[int, int, int]
    shiny_body_rgb: tuple[int, int, int]
    shiny_fin_rgb: tuple[int, int, int]
    preferred_phases: tuple[str, ...]
    lore: str
    tool_tier: int = 0                   # overrides the rarity-based rod tier when set

    @property
    def required_tool_tier(self) -> int:
        if self.tool_tier:
            return self.tool_tier
        return {"common": 1, "uncommon": 2, "rare": 3, "mythic": 4}.get(self.rarity, 1)


FISH_CATALOG: tuple[FishSpecies, ...] = (
    # --- Red-Rock Mesa Canyon ---
    FishSpecies(
        id="mesa_sunfish",
        name="Canyon Sunfish",
        biome="mesa",
        rarity="common",
        min_cm=14.0,
        max_cm=28.0,
        body_shape="plump",
        body_rgb=(242, 152, 54),
        belly_rgb=(252, 218, 126),
        fin_rgb=(224, 96, 52),
        shiny_body_rgb=(255, 224, 78),
        shiny_fin_rgb=(92, 244, 255),
        preferred_phases=(),
        lore="Basks in warm turquoise shallows beside red-rock ledges.",
    ),
    FishSpecies(
        id="copper_catfish",
        name="Copperhead Catfish",
        biome="mesa",
        rarity="uncommon",
        min_cm=28.0,
        max_cm=58.0,
        body_shape="whisker",
        body_rgb=(176, 98, 62),
        belly_rgb=(218, 174, 136),
        fin_rgb=(132, 68, 46),
        shiny_body_rgb=(248, 178, 86),
        shiny_fin_rgb=(255, 114, 184),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="Cruises the shady canyon floor beneath wooden crossings.",
    ),
    FishSpecies(
        id="sunburst_gar",
        name="Sunburst Gar",
        biome="mesa",
        rarity="rare",
        min_cm=46.0,
        max_cm=88.0,
        body_shape="sleek",
        body_rgb=(226, 94, 64),
        belly_rgb=(248, 198, 122),
        fin_rgb=(252, 188, 64),
        shiny_body_rgb=(255, 108, 196),
        shiny_fin_rgb=(255, 238, 104),
        preferred_phases=("DAWN", "SUNSET"),
        lore="Darts like a fiery arrow through sunset reflections under the Sandstone Arch.",
    ),
    FishSpecies(
        id="mirage_koi",
        name="Mirage Koi",
        biome="mesa",
        rarity="mythic",
        min_cm=42.0,
        max_cm=80.0,
        body_shape="plump",
        body_rgb=(250, 236, 222),
        belly_rgb=(246, 112, 86),
        fin_rgb=(66, 228, 242),
        shiny_body_rgb=(112, 246, 255),
        shiny_fin_rgb=(255, 204, 72),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="A desert legend whose scales shimmer like liquid canyon sunset.",
    ),
    # --- Emerald Pine Valley ---
    FishSpecies(
        id="brook_trout",
        name="Brook Trout",
        biome="valley",
        rarity="common",
        min_cm=16.0,
        max_cm=34.0,
        body_shape="sleek",
        body_rgb=(74, 152, 106),
        belly_rgb=(236, 176, 134),
        fin_rgb=(218, 106, 76),
        shiny_body_rgb=(88, 236, 178),
        shiny_fin_rgb=(255, 212, 84),
        preferred_phases=(),
        lore="Loves crisp, brisk currents curling past emerald pine groves.",
    ),
    FishSpecies(
        id="emerald_bass",
        name="Emerald Bass",
        biome="valley",
        rarity="uncommon",
        min_cm=26.0,
        max_cm=54.0,
        body_shape="plump",
        body_rgb=(54, 168, 96),
        belly_rgb=(188, 228, 184),
        fin_rgb=(36, 118, 72),
        shiny_body_rgb=(98, 250, 146),
        shiny_fin_rgb=(124, 216, 255),
        preferred_phases=("DAY", "SUNSET"),
        lore="Lurks calmly beneath valley footbridges waiting for drifting insects.",
    ),
    FishSpecies(
        id="silver_salmon",
        name="Silver Salmon",
        biome="valley",
        rarity="rare",
        min_cm=48.0,
        max_cm=90.0,
        body_shape="sleek",
        body_rgb=(136, 178, 216),
        belly_rgb=(236, 152, 156),
        fin_rgb=(88, 128, 172),
        shiny_body_rgb=(212, 238, 255),
        shiny_fin_rgb=(255, 126, 206),
        preferred_phases=("DAWN", "DAY"),
        lore="Powerfully leaps upstream past Pinewood Cabin in the morning light.",
    ),
    FishSpecies(
        id="moonlight_carp",
        name="Moonlight Carp",
        biome="valley",
        rarity="mythic",
        min_cm=44.0,
        max_cm=84.0,
        body_shape="plump",
        body_rgb=(98, 108, 232),
        belly_rgb=(176, 188, 252),
        fin_rgb=(255, 214, 92),
        shiny_body_rgb=(224, 132, 255),
        shiny_fin_rgb=(98, 248, 255),
        preferred_phases=("NIGHT",),
        lore="Rises softly when starlight and warm cabin lanterns kiss the river.",
    ),
    # --- Alpine Snow Peaks ---
    FishSpecies(
        id="glacial_char",
        name="Glacial Char",
        biome="alpine",
        rarity="common",
        min_cm=18.0,
        max_cm=38.0,
        body_shape="sleek",
        body_rgb=(102, 148, 194),
        belly_rgb=(242, 146, 126),
        fin_rgb=(224, 116, 96),
        shiny_body_rgb=(136, 236, 255),
        shiny_fin_rgb=(255, 198, 92),
        preferred_phases=(),
        lore="Thrives in crystal snowmelt just off the frozen lake dock.",
    ),
    FishSpecies(
        id="frost_pike",
        name="Frost Pike",
        biome="alpine",
        rarity="uncommon",
        min_cm=38.0,
        max_cm=76.0,
        body_shape="sleek",
        body_rgb=(76, 182, 196),
        belly_rgb=(214, 238, 248),
        fin_rgb=(54, 134, 154),
        shiny_body_rgb=(142, 252, 236),
        shiny_fin_rgb=(188, 142, 255),
        preferred_phases=("DAY", "SUNSET"),
        lore="Patrols the pale-cyan edges of the frozen alpine basin.",
    ),
    FishSpecies(
        id="crystal_loach",
        name="Crystal Loach",
        biome="alpine",
        rarity="rare",
        min_cm=24.0,
        max_cm=50.0,
        body_shape="whisker",
        body_rgb=(134, 236, 252),
        belly_rgb=(228, 248, 255),
        fin_rgb=(92, 188, 255),
        shiny_body_rgb=(255, 242, 152),
        shiny_fin_rgb=(236, 118, 255),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="Drawn toward the luminous cyan hum of the Frostglow Shrine.",
    ),
    FishSpecies(
        id="aurora_sturgeon",
        name="Aurora Sturgeon",
        biome="alpine",
        rarity="mythic",
        min_cm=72.0,
        max_cm=138.0,
        body_shape="titan",
        body_rgb=(74, 132, 228),
        belly_rgb=(162, 228, 252),
        fin_rgb=(214, 112, 252),
        shiny_body_rgb=(112, 252, 212),
        shiny_fin_rgb=(255, 216, 88),
        preferred_phases=("NIGHT", "DAWN"),
        lore="An ancient alpine giant whose armored plates glow like northern lights.",
    ),
    # --- Golden Prairie ---
    FishSpecies(
        id="peacock_bass",
        name="Peacock Bass",
        biome="prairie",
        rarity="common",
        min_cm=24.0,
        max_cm=58.0,
        body_shape="plump",
        body_rgb=(176, 178, 62),
        belly_rgb=(242, 214, 126),
        fin_rgb=(218, 72, 54),
        shiny_body_rgb=(92, 232, 236),
        shiny_fin_rgb=(252, 206, 62),
        preferred_phases=("DAY",),
        lore="Vivid golden-green ambush predator sporting bright scarlet fins.",
    ),
    FishSpecies(
        id="channel_paddlefish",
        name="Prairie Paddlefish",
        biome="prairie",
        rarity="rare",
        min_cm=64.0,
        max_cm=128.0,
        body_shape="titan",
        body_rgb=(112, 124, 142),
        belly_rgb=(214, 222, 234),
        fin_rgb=(78, 92, 114),
        shiny_body_rgb=(136, 224, 248),
        shiny_fin_rgb=(255, 242, 146),
        preferred_phases=("DAWN", "SUNSET"),
        lore="Ancient filter-feeding river giant with a broad, paddle-shaped rostrum.",
    ),
    # --- Lantern Fen ---
    FishSpecies(
        id="swamp_bowfin",
        name="Marsh Bowfin",
        biome="fen",
        rarity="common",
        min_cm=30.0,
        max_cm=66.0,
        body_shape="sleek",
        body_rgb=(74, 96, 58),
        belly_rgb=(162, 184, 116),
        fin_rgb=(54, 128, 74),
        shiny_body_rgb=(88, 218, 124),
        shiny_fin_rgb=(255, 224, 96),
        preferred_phases=(),
        lore="Hardy living-fossil marsh fish that glides silently among cypress roots.",
    ),
    FishSpecies(
        id="red_bellied_piranha",
        name="Red-Bellied Piranha",
        biome="fen",
        rarity="uncommon",
        min_cm=16.0,
        max_cm=34.0,
        body_shape="plump",
        body_rgb=(136, 148, 166),
        belly_rgb=(214, 48, 44),
        fin_rgb=(186, 42, 42),
        shiny_body_rgb=(236, 82, 64),
        shiny_fin_rgb=(252, 212, 72),
        preferred_phases=("DAY", "SUNSET"),
        lore="Razor-toothed marsh shoaler with a blazing crimson underbelly.",
    ),
    FishSpecies(
        id="electric_knifefish",
        name="Lantern Electric Eel",
        biome="fen",
        rarity="rare",
        min_cm=58.0,
        max_cm=118.0,
        body_shape="whisker",
        body_rgb=(52, 58, 72),
        belly_rgb=(236, 144, 52),
        fin_rgb=(252, 208, 74),
        shiny_body_rgb=(72, 232, 242),
        shiny_fin_rgb=(255, 242, 128),
        preferred_phases=("NIGHT",),
        lore="Crackles with bioelectric sparks beneath the glowing boardwalk lanterns.",
    ),
    FishSpecies(
        id="arapaima_giant",
        name="Emerald Arapaima",
        biome="fen",
        rarity="mythic",
        min_cm=96.0,
        max_cm=185.0,
        body_shape="titan",
        body_rgb=(44, 118, 88),
        belly_rgb=(188, 224, 186),
        fin_rgb=(218, 56, 52),
        shiny_body_rgb=(252, 204, 68),
        shiny_fin_rgb=(196, 112, 255),
        preferred_phases=("DAWN", "NIGHT"),
        lore="Colossal armored river sovereign with flame-red tail scales.",
    ),
    # --- Coral Cove ---
    FishSpecies(
        id="coral_clownfish",
        name="Reef Clownfish",
        biome="coast",
        rarity="common",
        min_cm=10.0,
        max_cm=18.0,
        body_shape="plump",
        body_rgb=(246, 126, 38),
        belly_rgb=(244, 246, 252),
        fin_rgb=(36, 34, 42),
        shiny_body_rgb=(246, 114, 146),
        shiny_fin_rgb=(78, 238, 232),
        preferred_phases=("DAY",),
        lore="Playful orange-and-white reef dweller darting between sunlit coral heads.",
    ),
    FishSpecies(
        id="crimson_lionfish",
        name="Crimson Lionfish",
        biome="coast",
        rarity="uncommon",
        min_cm=20.0,
        max_cm=40.0,
        body_shape="plump",
        body_rgb=(206, 48, 46),
        belly_rgb=(238, 234, 220),
        fin_rgb=(162, 34, 38),
        shiny_body_rgb=(188, 102, 248),
        shiny_fin_rgb=(255, 214, 72),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="Flamboyant venomous reef hunter draped in fan-like crimson spines.",
    ),
    FishSpecies(
        id="blue_marlin",
        name="Cobalt Marlin",
        biome="coast",
        rarity="rare",
        min_cm=88.0,
        max_cm=172.0,
        body_shape="sleek",
        body_rgb=(54, 104, 186),
        belly_rgb=(224, 238, 250),
        fin_rgb=(88, 198, 242),
        shiny_body_rgb=(142, 242, 255),
        shiny_fin_rgb=(252, 222, 84),
        preferred_phases=("DAY", "SUNSET"),
        lore="Blistering-fast open-bay billfish that leaps clear of the turquoise swells.",
    ),
    FishSpecies(
        id="coelacanth_ancient",
        name="Ancient Coelacanth",
        biome="coast",
        rarity="mythic",
        min_cm=84.0,
        max_cm=165.0,
        body_shape="titan",
        body_rgb=(38, 86, 118),
        belly_rgb=(168, 188, 206),
        fin_rgb=(84, 152, 186),
        shiny_body_rgb=(74, 238, 232),
        shiny_fin_rgb=(196, 114, 255),
        preferred_phases=("NIGHT",),
        lore="A prehistoric lobe-finned legend thought extinct for millions of years.",
    ),
    # --- Boreal Taiga ---
    FishSpecies(
        id="boreal_grayling",
        name="Boreal Grayling",
        biome="taiga",
        rarity="common",
        min_cm=22.0,
        max_cm=46.0,
        body_shape="sleek",
        body_rgb=(156, 174, 196),
        belly_rgb=(232, 240, 248),
        fin_rgb=(128, 92, 178),
        shiny_body_rgb=(136, 226, 252),
        shiny_fin_rgb=(246, 126, 148),
        preferred_phases=(),
        lore="Known as the 'Lady of the Stream' for its iridescent sail-like dorsal fin.",
    ),
    # --- Mushroom Hollow ---
    FishSpecies(
        id="sporefin_axolotl",
        name="Sporefin Axolotl",
        biome="hollow",
        rarity="rare",
        min_cm=18.0,
        max_cm=34.0,
        body_shape="whisker",
        body_rgb=(188, 128, 236),
        belly_rgb=(238, 224, 250),
        fin_rgb=(76, 236, 232),
        shiny_body_rgb=(255, 222, 92),
        shiny_fin_rgb=(214, 118, 255),
        preferred_phases=("NIGHT", "DAWN"),
        lore="Smiling bioluminescent amphibian whose feathery gills glow in the hollow mist.",
    ),
    # --- Cinderstead ---
    FishSpecies(
        id="glass_eye_carp",
        name="Glass-Eye Carp",
        biome="cinderstead",
        rarity="common",
        min_cm=22.0,
        max_cm=48.0,
        body_shape="plump",
        body_rgb=(92, 108, 94),
        belly_rgb=(176, 194, 174),
        fin_rgb=(112, 226, 94),
        shiny_body_rgb=(156, 248, 124),
        shiny_fin_rgb=(236, 255, 162),
        preferred_phases=(),
        lore="Pale-scaled cistern carp whose glassy eyes reflect the eerie green shimmer of fallen comet shards.",
    ),
    FishSpecies(
        id="wyrd_fin_loach",
        name="Wyrd-Fin Loach",
        biome="cinderstead",
        rarity="rare",
        min_cm=16.0,
        max_cm=38.0,
        body_shape="whisker",
        body_rgb=(54, 72, 58),
        belly_rgb=(126, 214, 108),
        fin_rgb=(142, 255, 102),
        shiny_body_rgb=(184, 255, 142),
        shiny_fin_rgb=(255, 236, 118),
        preferred_phases=("NIGHT", "SUNSET"),
        lore="Whiskered bottom-feeder mutated by Cinderstead's cracked cistern, trailing luminous viridian fins.",
    ),
    # --- Ember Savannah waterholes (masterwork rod only) ---
    FishSpecies(
        id="dustwallow_lungfish",
        name="Dustwallow Lungfish",
        biome="savannah",
        rarity="uncommon",
        min_cm=52.0,
        max_cm=104.0,
        body_shape="whisker",
        body_rgb=(146, 112, 70),
        belly_rgb=(214, 184, 132),
        fin_rgb=(110, 78, 48),
        shiny_body_rgb=(96, 204, 170),
        shiny_fin_rgb=(255, 214, 96),
        preferred_phases=("DAY",),
        lore="Sleeps out the dry months in baked mud, and wakes hungry when the waterhole fills.",
        tool_tier=4,
    ),
    FishSpecies(
        id="redtusk_tigerfish",
        name="Redtusk Tigerfish",
        biome="savannah",
        rarity="rare",
        min_cm=68.0,
        max_cm=136.0,
        body_shape="sleek",
        body_rgb=(214, 160, 58),
        belly_rgb=(246, 226, 170),
        fin_rgb=(186, 52, 40),
        shiny_body_rgb=(92, 62, 150),
        shiny_fin_rgb=(255, 120, 90),
        preferred_phases=("DAWN", "SUNSET"),
        lore="Striped like the dry grass, with tusks that have taken lures, fingers and the occasional heron.",
        tool_tier=4,
    ),
    FishSpecies(
        id="sunwell_sovereign",
        name="Sunwell Sovereign",
        biome="savannah",
        rarity="mythic",
        min_cm=124.0,
        max_cm=238.0,
        body_shape="titan",
        body_rgb=(172, 70, 44),
        belly_rgb=(248, 196, 104),
        fin_rgb=(252, 208, 84),
        shiny_body_rgb=(255, 236, 180),
        shiny_fin_rgb=(92, 226, 255),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="The clans say one old fish keeps each waterhole from drying, and that nobody has landed it twice.",
        tool_tier=4,
    ),
    # --- Primeval Jungle lagoons (masterwork rod only) ---
    FishSpecies(
        id="amber_alligator_gar",
        name="Amber Gar",
        biome="jungle",
        rarity="uncommon",
        min_cm=78.0,
        max_cm=154.0,
        body_shape="sleek",
        body_rgb=(112, 126, 56),
        belly_rgb=(218, 198, 124),
        fin_rgb=(188, 124, 46),
        shiny_body_rgb=(246, 192, 64),
        shiny_fin_rgb=(92, 242, 204),
        preferred_phases=("DAY",),
        lore="Armored, needle-toothed ambush fish drifting motionless among the fallen logs of jungle lagoons.",
        tool_tier=4,
    ),
    FishSpecies(
        id="primeval_arowana",
        name="Primeval Arowana",
        biome="jungle",
        rarity="rare",
        min_cm=96.0,
        max_cm=188.0,
        body_shape="sleek",
        body_rgb=(54, 158, 112),
        belly_rgb=(228, 236, 182),
        fin_rgb=(236, 168, 52),
        shiny_body_rgb=(92, 232, 248),
        shiny_fin_rgb=(255, 118, 186),
        preferred_phases=("DAWN", "SUNSET"),
        lore="A gleaming jade-scaled leaper capable of plucking insects straight off low-hanging jungle fronds.",
        tool_tier=4,
    ),
    FishSpecies(
        id="fossil_dunkle",
        name="Armored Dunkle",
        biome="jungle",
        rarity="mythic",
        min_cm=145.0,
        max_cm=280.0,
        body_shape="titan",
        body_rgb=(74, 86, 98),
        belly_rgb=(176, 184, 162),
        fin_rgb=(204, 146, 62),
        shiny_body_rgb=(118, 92, 214),
        shiny_fin_rgb=(112, 248, 232),
        preferred_phases=("NIGHT", "SUNSET"),
        lore="A living relic plated in bone-thick head armor, haunting the deepest mist-shrouded pools of the Primeval Jungle.",
        tool_tier=4,
    ),
    # --- Drowning Flats (masterwork rod only) ---
    FishSpecies(
        id="mudbank_flounder",
        name="Mudbank Flounder",
        biome="flats",
        rarity="uncommon",
        min_cm=42.0,
        max_cm=96.0,
        body_shape="plump",
        body_rgb=(132, 116, 90),
        belly_rgb=(224, 214, 192),
        fin_rgb=(104, 92, 74),
        shiny_body_rgb=(236, 206, 128),
        shiny_fin_rgb=(120, 236, 220),
        preferred_phases=("DAY",),
        lore="Lies in the standing pools at low water, the exact colour of the mud, waiting for the sea to come back.",
        tool_tier=4,
    ),
    FishSpecies(
        id="ripcurrent_barracuda",
        name="Ripcurrent Barracuda",
        biome="flats",
        rarity="rare",
        min_cm=104.0,
        max_cm=196.0,
        body_shape="sleek",
        body_rgb=(96, 132, 148),
        belly_rgb=(226, 234, 236),
        fin_rgb=(58, 84, 102),
        shiny_body_rgb=(140, 236, 255),
        shiny_fin_rgb=(255, 132, 122),
        preferred_phases=("SUNSET", "DAWN"),
        lore="Rides the flood in through the channels, and is gone again before the mud shows.",
        tool_tier=4,
    ),
    FishSpecies(
        id="drowned_king_eel",
        name="Drowned King",
        biome="flats",
        rarity="mythic",
        min_cm=210.0,
        max_cm=390.0,
        body_shape="titan",
        body_rgb=(44, 58, 84),
        belly_rgb=(128, 146, 158),
        fin_rgb=(86, 158, 152),
        shiny_body_rgb=(126, 98, 226),
        shiny_fin_rgb=(255, 226, 112),
        preferred_phases=("NIGHT",),
        lore="A crested eel that lairs in the wrecks and comes out at high water, under a drowned moon.",
        tool_tier=4,
    ),
)

# Hybrids bred only in the Pinecrest Inn pond (`core.fish_pond`). Kept out of `FISH_CATALOG` so wild
# casts, caravans, NPC chatter and explorer trades never see them.
POND_CATALOG: tuple[FishSpecies, ...] = (
    FishSpecies(
        id="emberwhisker", name="Emberwhisker", biome="pond", rarity="uncommon", min_cm=22.0, max_cm=44.0, body_shape="whisker",
        body_rgb=(228, 112, 48), belly_rgb=(250, 196, 120), fin_rgb=(150, 48, 40),
        shiny_body_rgb=(255, 176, 60), shiny_fin_rgb=(255, 92, 150), preferred_phases=(),
        lore="A sunfish's glow with a catfish's whiskers, warm as a banked coal.",
    ),
    FishSpecies(
        id="dawnlance", name="Dawnlance", biome="pond", rarity="rare", min_cm=40.0, max_cm=86.0, body_shape="sleek",
        body_rgb=(250, 188, 96), belly_rgb=(255, 232, 176), fin_rgb=(232, 92, 108),
        shiny_body_rgb=(255, 236, 140), shiny_fin_rgb=(120, 220, 255), preferred_phases=(),
        lore="Long as a gar and bright as sunrise, it noses along the pond wall.",
    ),
    FishSpecies(
        id="mesa_sovereign", name="Mesa Sovereign", biome="pond", rarity="mythic", min_cm=70.0, max_cm=140.0, body_shape="titan",
        body_rgb=(190, 60, 46), belly_rgb=(244, 190, 100), fin_rgb=(250, 204, 72),
        shiny_body_rgb=(255, 210, 90), shiny_fin_rgb=(180, 120, 255), preferred_phases=(),
        lore="Three canyon bloodlines in one crowned giant. Bramwell swears it looks at him.",
    ),
    FishSpecies(
        id="pinecrest_char", name="Pinecrest Char", biome="pond", rarity="uncommon", min_cm=26.0, max_cm=52.0, body_shape="sleek",
        body_rgb=(70, 128, 112), belly_rgb=(236, 150, 128), fin_rgb=(232, 236, 240),
        shiny_body_rgb=(120, 224, 196), shiny_fin_rgb=(255, 190, 210), preferred_phases=(),
        lore="Valley trout crossed with glacier char, speckled like the inn's mossy roof.",
    ),
    FishSpecies(
        id="mossfrost_pike", name="Mossfrost Pike", biome="pond", rarity="rare", min_cm=45.0, max_cm=95.0, body_shape="sleek",
        body_rgb=(88, 144, 96), belly_rgb=(202, 230, 214), fin_rgb=(150, 214, 240),
        shiny_body_rgb=(150, 240, 170), shiny_fin_rgb=(214, 246, 255), preferred_phases=(),
        lore="Green as a bass and pale-finned as a pike that remembers the ice.",
    ),
    FishSpecies(
        id="reedreef_bowfin", name="Reedreef Bowfin", biome="pond", rarity="uncommon", min_cm=30.0, max_cm=62.0, body_shape="plump",
        body_rgb=(96, 110, 72), belly_rgb=(246, 150, 70), fin_rgb=(60, 170, 170),
        shiny_body_rgb=(180, 204, 92), shiny_fin_rgb=(90, 240, 230), preferred_phases=(),
        lore="Marsh drab wearing reef orange, happiest among the lily roots.",
    ),
)

# Catch Book / chat habitat label for species that belong to no biome.
HABITAT_NAMES: dict[str, str] = {"pond": "Pinecrest Inn Pond"}

FISH_BY_ID: dict[str, FishSpecies] = {f.id: f for f in (*FISH_CATALOG, *POND_CATALOG)}


@dataclass
class CatchResult:
    species: FishSpecies
    size_cm: float
    is_shiny: bool
    xp_gained: int
    leveled_up: bool
    new_level: int
    is_new_species: bool
    is_new_record: bool


def fishing_stats_for_level(level: int) -> dict[str, float]:
    """Return skill-derived gameplay modifiers for a given Fishing level."""
    lv = max(1, level)
    return {
        "wait_mult": max(0.48, 1.0 - (lv - 1) * 0.055),
        "window_bonus_s": min(0.75, (lv - 1) * 0.075),
        "shiny_chance": min(0.25, 0.06 + (lv - 1) * 0.015),
        "size_bias": min(0.32, (lv - 1) * 0.03),
    }


def roll_fish_catch(
    biome: str,
    phase_name: str,
    level: int,
    rng: random.Random | None = None,
    tool_tier: int | None = None,
) -> tuple[FishSpecies, float, bool]:
    """Roll a zone-appropriate fish species, specimen size (cm), and shiny status."""
    r = rng or random
    biome_map = {
        "taiga": "alpine",
        "prairie": "valley",
        "fen": "valley",
        "hollow": "valley",
        "badlands": "mesa",
        "caldera": "mesa",
        "dwarven": "mesa",
    }
    lookup_biome = biome_map.get(biome, biome)
    pool = [f for f in FISH_CATALOG if f.biome == lookup_biome]
    if not pool:
        pool = [f for f in FISH_CATALOG if not f.tool_tier]
    if tool_tier is not None:
        tier_cap = max(1, int(tool_tier))
        eligible = [f for f in pool if f.required_tool_tier <= tier_cap]
        if eligible:
            pool = eligible

    lv = max(1, level)
    base_weights = {
        "common": 54.0,
        "uncommon": 28.0 + (lv - 1) * 1.4,
        "rare": 13.0 + (lv - 1) * 1.6,
        "mythic": 4.0 + (lv - 1) * 1.0,
    }
    weights: list[float] = []
    eco = active_ecology()
    for sp in pool:
        w = base_weights[sp.rarity]
        if sp.preferred_phases and phase_name in sp.preferred_phases:
            w *= 1.55
        if eco is not None:  # a thinned water loses its rare fish first
            w *= eco.rarity_weight("fish", sp.biome, sp.rarity)
        weights.append(w)

    species = r.choices(pool, weights=weights, k=1)[0]
    stats = fishing_stats_for_level(lv)
    is_shiny = r.random() < min(0.65, stats["shiny_chance"] + shiny_bonus_now())

    t_roll = min(1.0, max(0.0, r.triangular(0.0, 1.0, 0.36 + stats["size_bias"] + (0.14 if is_shiny else 0.0))))
    size_cm = round(species.min_cm + (species.max_cm - species.min_cm) * t_roll, 1)
    return species, size_cm, is_shiny


def find_cast_target(px: float, pz: float, facing_deg: float, world: WorldData) -> tuple[float, float, float] | None:
    """Scan closely ahead of the explorer (Ursina Y rotation: 0 deg = +Z) for shoreline water to cast into."""
    base_rad = math.radians(facing_deg)
    for ang_off in (0.0, 0.24, -0.24, 0.48, -0.48):
        ang = base_rad + ang_off
        dx = math.sin(ang)
        dz = math.cos(ang)
        for dist in (1.5, 2.1, 2.7, 3.2):
            tx = px + dx * dist
            tz = pz + dz * dist
            ty = float(sample_terrain_height(tx, tz))
            wy = float(sample_water_level(tx, tz))
            if ty < wy - 0.04:
                return tx, wy, tz
    return None


class FishingSession:
    """Chill state machine for casting, waiting for a bite, catching, and celebrating."""

    IDLE = "idle"
    WAITING = "waiting"
    BITE = "bite"
    CAUGHT = "caught"

    def __init__(self) -> None:
        self.state: str = self.IDLE
        self.bobber_x: float = 0.0
        self.bobber_y: float = 0.0
        self.bobber_z: float = 0.0
        self.cast_deg: float = 0.0
        self.biome: str = "mesa"

        self.timer: float = 0.0
        self.wait_duration: float = 0.0
        self.bite_window: float = 1.6

        self.pending_species: FishSpecies | None = None
        self.pending_size: float = 0.0
        self.pending_shiny: bool = False
        self.last_result: CatchResult | None = None
        self.from_pond: bool = False  # this line is in the inn pond, not wild water

    @property
    def is_active(self) -> bool:
        return self.state != self.IDLE

    def cancel(self) -> None:
        self.state = self.IDLE
        self.pending_species = None
        self.from_pond = False

    def cast_pond(
        self,
        px: float,
        pz: float,
        target: tuple[float, float, float],
        catch: tuple[FishSpecies, float, bool],
        profile: PlayerProfile,
        rng: random.Random | None = None,
    ) -> str:
        """Cast at a fish already swimming in the pond: the pond, not the cast, decides what bites."""
        r = rng or random
        self.bobber_x, self.bobber_y, self.bobber_z = target
        self.cast_deg = math.degrees(math.atan2(target[0] - px, target[2] - pz))
        self.biome = "pond"
        self.pending_species, self.pending_size, self.pending_shiny = catch
        stats = fishing_stats_for_level(profile.get_profession("fishing").level)
        self.wait_duration = r.uniform(2.0, 9.0) * stats["wait_mult"]
        base_win = {"common": 1.65, "uncommon": 1.45, "rare": 1.25, "mythic": 1.10}[catch[0].rarity]
        self.bite_window = max(0.75, (base_win + stats["window_bonus_s"]) * r.uniform(0.65, 1.55))
        self.timer = 0.0
        self.state = self.WAITING
        self.from_pond = True
        return "Line cast into the inn pond... watch the bobber!"

    def try_cast(
        self,
        px: float,
        pz: float,
        facing_deg: float,
        world: WorldData,
        phase_name: str,
        profile: PlayerProfile,
        rng: random.Random | None = None,
        tool_tier: int | None = None,
    ) -> tuple[bool, str]:
        self.from_pond = False
        target = find_cast_target(px, pz, facing_deg, world)
        if target is None:
            return False, "Walk closer to a river, bridge, or dock to cast [F]"

        r = rng or random
        bx, by, bz = target
        self.bobber_x, self.bobber_y, self.bobber_z = bx, by, bz
        self.cast_deg = math.degrees(math.atan2(bx - px, bz - pz))
        self.biome = dominant_biome(bx, bz)
        if self.biome in ("savannah", "jungle", "flats") and tool_tier is not None and int(tool_tier) < FAR_SHORE_TOOL_TIER:
            from assets.items.tool_catalog import TOOL_TIER_NAMES

            rod = TOOL_TIER_NAMES["fishing_rod"][FAR_SHORE_TOOL_TIER]
            place = {"jungle": "Jungle lagoons", "flats": "The Drowning Flats"}.get(self.biome, "Savannah waterholes")
            return False, f"{place} take a Tier {FAR_SHORE_TOOL_TIER} rod ({rod})!"

        prof = profile.get_profession("fishing")
        stats = fishing_stats_for_level(prof.level)
        sp, sz, shiny = roll_fish_catch(self.biome, phase_name, prof.level, rng=r, tool_tier=tool_tier)

        self.pending_species = sp
        self.pending_size = sz
        self.pending_shiny = shiny

        # Wide, realistic bite wait spread: quick ~2s bites up to ~15-30+ in-game minutes (~18-34s real time),
        # with rare, mythic, and shiny fish taking significantly longer to lure!
        roll_bucket = r.random()
        if roll_bucket < 0.30:
            base_wait = r.uniform(2.0, 6.5)
        elif roll_bucket < 0.75:
            base_wait = r.uniform(6.5, 18.0)
        else:
            base_wait = r.uniform(18.0, 34.0)
        rarity_wait_mult = {"common": 1.0, "uncommon": 1.15, "rare": 1.45, "mythic": 1.65}[sp.rarity]
        shiny_wait_mult = 1.30 if shiny else 1.0
        self.wait_duration = base_wait * rarity_wait_mult * shiny_wait_mult * stats["wait_mult"]
        eco = active_ecology()
        if eco is not None:  # fished-out waters bite slower (clamped so a bite always eventually comes)
            self.wait_duration *= min(1.8, eco.bite_mult(sp.biome))
        base_win = {"common": 1.65, "uncommon": 1.45, "rare": 1.25, "mythic": 1.10}[sp.rarity]
        window_jitter = r.uniform(0.65, 1.55)
        self.bite_window = max(0.75, (base_win + stats["window_bonus_s"]) * window_jitter)
        self.timer = 0.0
        self.state = self.WAITING
        return True, f"Line cast into {self.biome.title()} waters... watch the bobber!"

    def reel_failure_chance(self, fishing_level: int, rarity: str, is_shiny: bool) -> float:
        """Compute probability a hooked fish slips free even when reeled in within the bite window."""
        base = {"common": 0.16, "uncommon": 0.24, "rare": 0.38, "mythic": 0.48}.get(rarity, 0.20)
        if is_shiny:
            base += 0.14
        reduced = base - (max(1, fishing_level) - 1) * 0.018
        return max(0.06, min(0.68, reduced))

    def attempt_reel(
        self,
        profile: PlayerProfile,
        rng: random.Random | None = None,
        allow_failure: bool = True,
    ) -> tuple[str, CatchResult | None]:
        """Reel in: land the biting fish, or end the cast if it was early or late. Returns `(message, catch or None)`."""
        if self.state == self.WAITING:
            self.cancel()
            return "Reeled in early—no bite yet.", None

        if self.state == self.BITE and self.pending_species is not None:
            prof = profile.get_profession("fishing")
            sp = self.pending_species
            shiny = self.pending_shiny
            if allow_failure:
                r = rng or random
                fail_chance = self.reel_failure_chance(prof.level, sp.rarity, shiny)
                if r.random() < fail_chance:
                    self.cancel()
                    return "Oh! The fish thrashed free and slipped off the hook!", None

            sz = self.pending_size

            prof.total_catches += 1
            if shiny:
                prof.shiny_catches += 1
            xp = RARITY_XP[sp.rarity] * (2 if shiny else 1)
            leveled = prof.add_xp(xp)

            rec = profile.get_record(sp.id)
            is_new, is_pb = rec.record_catch(sz, shiny, self.biome)
            eco = active_ecology()
            if eco is not None and not self.from_pond:  # pond fish never thin wild waters
                eco.note_harvest("fish", sp.biome, 1.0, sp.rarity)

            res = CatchResult(
                species=sp,
                size_cm=sz,
                is_shiny=shiny,
                xp_gained=xp,
                leveled_up=leveled,
                new_level=prof.level,
                is_new_species=is_new,
                is_new_record=is_pb,
            )
            self.last_result = res
            self.state = self.CAUGHT
            self.timer = 0.0

            tags: list[str] = []
            if shiny:
                tags.append("*SHINY*")
            if is_new:
                tags.append("NEW!")
            elif is_pb:
                tags.append("PB!")
            if leveled:
                tags.append(f"FISHING LV.{prof.level}!")
            tag_s = f" [{' | '.join(tags)}]" if tags else ""
            msg = f"Caught {sp.name} ({sz:.1f} cm) +{xp} XP{tag_s}"
            return msg, res

        return "", None

    def update(self, dt: float) -> str | None:
        if self.state == self.IDLE:
            return None
        self.timer += dt

        if self.state == self.WAITING:
            if self.timer >= self.wait_duration:
                self.state = self.BITE
                self.timer = 0.0
                return "! BITE ! Press [Space] or [F] to reel in!"
        elif self.state == self.BITE:
            if self.timer >= self.bite_window:
                self.cancel()
                return "The fish slipped off the hook... press [F] to cast again."
        elif self.state == self.CAUGHT:
            if self.timer >= 2.2:
                self.cancel()
        return None
