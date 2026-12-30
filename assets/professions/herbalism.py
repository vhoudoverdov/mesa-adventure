"""Engine-agnostic Herbalism Profession logic & wild herb gathering for mesa-adventure.

Includes 24 real-world botanical species (drawn from dariusk/corpora plants.json)
matched across all 11 overworld biomes, sporadic regenerating world nodes,
Shiny luminous variants, and skill-scaled gathering progression.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from assets.professions.core import RARITY_XP, PlayerProfile, shiny_bonus_now
from core.ecology import active_ecology
from world import farshore_data as farshore


@dataclass(frozen=True)
class HerbSpec:
    id: str
    name: str
    species: str                         # botanical Latin name
    biome: str                           # native biome id
    rarity: str                          # "common" | "uncommon" | "rare" | "mythic"
    min_g: float                         # specimen weight in grams
    max_g: float
    shape: str                           # "bloom" | "fern" | "herb" | "berry" | "lotus"
    stem_rgb: tuple[int, int, int]
    petal_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    shiny_petal_rgb: tuple[int, int, int]
    shiny_accent_rgb: tuple[int, int, int]
    lore: str

    @property
    def required_tool_tier(self) -> int:
        return {"common": 1, "uncommon": 2, "rare": 3, "mythic": 4}.get(self.rarity, 1)


HERB_CATALOG: tuple[HerbSpec, ...] = (
    # --- Red-Rock Mesa ---
    HerbSpec(
        id="orange_milkweed",
        name="Orange Milkweed",
        species="Asclepias tuberosa",
        biome="mesa",
        rarity="common",
        min_g=14.0,
        max_g=34.0,
        shape="bloom",
        stem_rgb=(66, 128, 64),
        petal_rgb=(246, 124, 38),
        accent_rgb=(252, 206, 68),
        shiny_petal_rgb=(255, 212, 76),
        shiny_accent_rgb=(88, 242, 238),
        lore="Fiery tangerine flower clusters thriving along sun-baked sandstone trails.",
    ),
    HerbSpec(
        id="desert_rosemary",
        name="Rosemary",
        species="Rosmarinus officinalis",
        biome="mesa",
        rarity="uncommon",
        min_g=12.0,
        max_g=28.0,
        shape="herb",
        stem_rgb=(78, 118, 86),
        petal_rgb=(112, 136, 208),
        accent_rgb=(152, 178, 138),
        shiny_petal_rgb=(134, 232, 252),
        shiny_accent_rgb=(252, 218, 96),
        lore="Aromatic woody needles dotted with tiny pale-blue canyon blossoms.",
    ),
    HerbSpec(
        id="canyon_poppy",
        name="Poppy",
        species="Papaveraceae",
        biome="mesa",
        rarity="rare",
        min_g=10.0,
        max_g=24.0,
        shape="bloom",
        stem_rgb=(62, 134, 68),
        petal_rgb=(224, 58, 48),
        accent_rgb=(36, 32, 38),
        shiny_petal_rgb=(255, 118, 182),
        shiny_accent_rgb=(255, 224, 86),
        lore="Papery scarlet cups that sway lightly beside red-rock mesas at dusk.",
    ),
    # --- Golden Prairie ---
    HerbSpec(
        id="black_eyed_susan",
        name="Black-eyed Susan",
        species="Rudbeckia hirta",
        biome="prairie",
        rarity="common",
        min_g=15.0,
        max_g=36.0,
        shape="bloom",
        stem_rgb=(68, 138, 62),
        petal_rgb=(248, 198, 46),
        accent_rgb=(54, 34, 24),
        shiny_petal_rgb=(255, 242, 118),
        shiny_accent_rgb=(188, 96, 248),
        lore="Cheerful golden-rayed prairie daisy with a dark velvet-brown center.",
    ),
    HerbSpec(
        id="wild_clover",
        name="Clover",
        species="Trifolium spp.",
        biome="prairie",
        rarity="common",
        min_g=8.0,
        max_g=22.0,
        shape="herb",
        stem_rgb=(58, 152, 76),
        petal_rgb=(238, 162, 188),
        accent_rgb=(84, 184, 96),
        shiny_petal_rgb=(252, 224, 96),
        shiny_accent_rgb=(112, 246, 178),
        lore="Soft three-leaved meadow tufts prized by travelers seeking four-leaf luck.",
    ),
    HerbSpec(
        id="prairie_sunflower",
        name="Sunflower",
        species="Helianthus annuus",
        biome="prairie",
        rarity="uncommon",
        min_g=32.0,
        max_g=78.0,
        shape="bloom",
        stem_rgb=(72, 138, 56),
        petal_rgb=(252, 212, 46),
        accent_rgb=(96, 58, 30),
        shiny_petal_rgb=(255, 244, 146),
        shiny_accent_rgb=(248, 112, 54),
        lore="Towering golden-crowned bloom that tracks the sun across the prairie sky.",
    ),
    # --- Emerald Valley ---
    HerbSpec(
        id="western_sword_fern",
        name="Western Sword Fern",
        species="Polystichum munitum",
        biome="valley",
        rarity="common",
        min_g=20.0,
        max_g=52.0,
        shape="fern",
        stem_rgb=(42, 118, 62),
        petal_rgb=(68, 168, 86),
        accent_rgb=(96, 198, 96),
        shiny_petal_rgb=(96, 246, 188),
        shiny_accent_rgb=(246, 232, 118),
        lore="Arching emerald fronds carpeting the cool, shaded floor of pine groves.",
    ),
    HerbSpec(
        id="wild_blackberry",
        name="Blackberry",
        species="Rubus spp.",
        biome="valley",
        rarity="uncommon",
        min_g=18.0,
        max_g=44.0,
        shape="berry",
        stem_rgb=(48, 126, 68),
        petal_rgb=(48, 36, 66),
        accent_rgb=(96, 62, 128),
        shiny_petal_rgb=(176, 92, 248),
        shiny_accent_rgb=(112, 246, 232),
        lore="Thorny woodland bramble heavy with sweet, glossy dark-violet berries.",
    ),
    HerbSpec(
        id="woodland_feverfew",
        name="Feverfew",
        species="Tanacetum parthenium",
        biome="valley",
        rarity="rare",
        min_g=12.0,
        max_g=30.0,
        shape="bloom",
        stem_rgb=(64, 144, 76),
        petal_rgb=(244, 246, 250),
        accent_rgb=(248, 206, 56),
        shiny_petal_rgb=(222, 255, 252),
        shiny_accent_rgb=(246, 124, 186),
        lore="Crisp white apothecary blossoms brewed by herbalists into soothing teas.",
    ),
    # --- Alpine Peaks ---
    HerbSpec(
        id="alpine_bearberry",
        name="Bearberry",
        species="Ilex decidua",
        biome="alpine",
        rarity="common",
        min_g=14.0,
        max_g=34.0,
        shape="berry",
        stem_rgb=(46, 108, 82),
        petal_rgb=(218, 52, 52),
        accent_rgb=(234, 244, 255),
        shiny_petal_rgb=(255, 116, 148),
        shiny_accent_rgb=(118, 242, 255),
        lore="Frost-hardy evergreen mat studded with bright crimson alpine berries.",
    ),
    HerbSpec(
        id="blue_of_the_heavens",
        name="Blue-of-the-Heavens",
        species="Allium caeruleum",
        biome="alpine",
        rarity="uncommon",
        min_g=11.0,
        max_g=28.0,
        shape="bloom",
        stem_rgb=(64, 126, 106),
        petal_rgb=(88, 178, 246),
        accent_rgb=(214, 242, 255),
        shiny_petal_rgb=(118, 246, 255),
        shiny_accent_rgb=(255, 232, 118),
        lore="Spherical starburst of glacial-blue petals blooming near snowmelt ledges.",
    ),
    HerbSpec(
        id="extinguisher_moss",
        name="Extinguisher Moss",
        species="Encalypta",
        biome="alpine",
        rarity="rare",
        min_g=9.0,
        max_g=24.0,
        shape="herb",
        stem_rgb=(68, 134, 108),
        petal_rgb=(172, 224, 148),
        accent_rgb=(238, 202, 92),
        shiny_petal_rgb=(128, 252, 228),
        shiny_accent_rgb=(255, 238, 128),
        lore="Velvety mountain cushion moss tipped with tiny candle-snuffer spore caps.",
    ),
    # --- Boreal Taiga ---
    HerbSpec(
        id="wild_blueberry",
        name="Blueberry",
        species="Vaccinium spp.",
        biome="taiga",
        rarity="common",
        min_g=16.0,
        max_g=40.0,
        shape="berry",
        stem_rgb=(44, 106, 74),
        petal_rgb=(78, 124, 228),
        accent_rgb=(142, 186, 248),
        shiny_petal_rgb=(98, 232, 252),
        shiny_accent_rgb=(252, 218, 96),
        lore="Low boreal bush laden with sweet powder-blue berries beloved by bears.",
    ),
    HerbSpec(
        id="boreal_juniper",
        name="Juniper",
        species="Juniperus",
        biome="taiga",
        rarity="uncommon",
        min_g=18.0,
        max_g=46.0,
        shape="berry",
        stem_rgb=(38, 98, 78),
        petal_rgb=(72, 96, 152),
        accent_rgb=(132, 168, 184),
        shiny_petal_rgb=(112, 228, 242),
        shiny_accent_rgb=(224, 252, 255),
        lore="Resinous blue-green conifer sprigs bearing fragrant dusty-indigo cones.",
    ),
    # --- Dwarven Mountains ---
    HerbSpec(
        id="rock_fern",
        name="Rock Fern",
        species="Polystichum tsus-simense",
        biome="dwarven",
        rarity="common",
        min_g=14.0,
        max_g=36.0,
        shape="fern",
        stem_rgb=(46, 86, 68),
        petal_rgb=(64, 122, 88),
        accent_rgb=(112, 134, 146),
        shiny_petal_rgb=(92, 236, 198),
        shiny_accent_rgb=(248, 206, 86),
        lore="Tough dark-slate fern wedged tightly inside iron-rich granite crevices.",
    ),
    HerbSpec(
        id="common_lavender",
        name="Lavender",
        species="Lavandula",
        biome="dwarven",
        rarity="uncommon",
        min_g=14.0,
        max_g=34.0,
        shape="herb",
        stem_rgb=(84, 118, 94),
        petal_rgb=(156, 102, 224),
        accent_rgb=(206, 162, 248),
        shiny_petal_rgb=(218, 132, 255),
        shiny_accent_rgb=(112, 246, 242),
        lore="Fragrant violet spikes swaying along sun-warmed mountain stone terraces.",
    ),
    # --- Lantern Fen ---
    HerbSpec(
        id="swamp_milkweed",
        name="Swamp Milkweed",
        species="Asclepias incarnata",
        biome="fen",
        rarity="common",
        min_g=16.0,
        max_g=38.0,
        shape="bloom",
        stem_rgb=(54, 116, 68),
        petal_rgb=(234, 112, 164),
        accent_rgb=(252, 204, 224),
        shiny_petal_rgb=(255, 146, 222),
        shiny_accent_rgb=(255, 228, 96),
        lore="Rosy marsh blossoms clustering beside cypress knees and glowing lanterns.",
    ),
    HerbSpec(
        id="water_fern",
        name="Water Fern",
        species="Azolla caroliniana",
        biome="fen",
        rarity="uncommon",
        min_g=10.0,
        max_g=28.0,
        shape="lotus",
        stem_rgb=(48, 126, 72),
        petal_rgb=(76, 168, 96),
        accent_rgb=(196, 78, 86),
        shiny_petal_rgb=(88, 242, 212),
        shiny_accent_rgb=(255, 214, 86),
        lore="Delicate floating marsh rosette tinted emerald and crimson along bog pools.",
    ),
    HerbSpec(
        id="deadly_nightshade",
        name="Deadly Nightshade",
        species="Solanum nigrum",
        biome="fen",
        rarity="mythic",
        min_g=12.0,
        max_g=32.0,
        shape="berry",
        stem_rgb=(46, 78, 56),
        petal_rgb=(36, 28, 48),
        accent_rgb=(162, 86, 224),
        shiny_petal_rgb=(196, 112, 255),
        shiny_accent_rgb=(82, 246, 238),
        lore="Shadowy marsh herb bearing star-shaped violet blooms and jet-black berries.",
    ),
    HerbSpec(
        id="redcap_toadstool",
        name="Redcap Toadstool",
        species="Amanita muscaria",
        biome="fen",
        rarity="uncommon",
        min_g=18.0,
        max_g=46.0,
        shape="herb",
        stem_rgb=(222, 214, 190),
        petal_rgb=(190, 44, 40),
        accent_rgb=(246, 240, 224),
        shiny_petal_rgb=(255, 96, 118),
        shiny_accent_rgb=(120, 255, 230),
        lore="Spotted crimson caps scattered through the fen, and now and then in the Dark Forest; Bog-Witch Maren swears by them in every broth.",
    ),
    # --- Petrified Badlands ---
    HerbSpec(
        id="western_thistle",
        name="Western Thistle",
        species="Cirsium arvense",
        biome="badlands",
        rarity="common",
        min_g=14.0,
        max_g=34.0,
        shape="bloom",
        stem_rgb=(104, 128, 98),
        petal_rgb=(188, 102, 214),
        accent_rgb=(224, 178, 238),
        shiny_petal_rgb=(246, 126, 255),
        shiny_accent_rgb=(255, 224, 96),
        lore="Spiky silver-green badlands herb crowned with resilient purple plumes.",
    ),
    # --- Coral Cove ---
    HerbSpec(
        id="scurvy_cress",
        name="Scurvy Cress",
        species="Barbarea verna",
        biome="coast",
        rarity="common",
        min_g=12.0,
        max_g=30.0,
        shape="herb",
        stem_rgb=(64, 152, 92),
        petal_rgb=(246, 218, 72),
        accent_rgb=(126, 208, 134),
        shiny_petal_rgb=(255, 242, 132),
        shiny_accent_rgb=(76, 236, 232),
        lore="Crisp salt-sprayed coastal greens once prized by sailors on long voyages.",
    ),
    # --- Mushroom Hollow ---
    HerbSpec(
        id="trailing_violet_nightshade",
        name="Trailing Violet Nightshade",
        species="Solanum dulcamara",
        biome="hollow",
        rarity="rare",
        min_g=14.0,
        max_g=36.0,
        shape="bloom",
        stem_rgb=(58, 92, 102),
        petal_rgb=(156, 86, 236),
        accent_rgb=(252, 214, 64),
        shiny_petal_rgb=(102, 242, 248),
        shiny_accent_rgb=(255, 226, 98),
        lore="Twining bioluminescent violet blossoms with bright golden pollen centers.",
    ),
    HerbSpec(
        id="fern_leaf_corydalis",
        name="Fern-leaf Corydalis",
        species="Corydalis chelidoniifolia",
        biome="hollow",
        rarity="mythic",
        min_g=16.0,
        max_g=42.0,
        shape="fern",
        stem_rgb=(54, 124, 128),
        petal_rgb=(82, 228, 224),
        accent_rgb=(246, 212, 86),
        shiny_petal_rgb=(218, 138, 255),
        shiny_accent_rgb=(255, 242, 138),
        lore="Feathery hollow-mist foliage tipped with luminous cyan-and-gold spurs.",
    ),
    # --- Obsidian Caldera ---
    HerbSpec(
        id="bitter_nightshade",
        name="Bitter Nightshade",
        species="Solanum dulcamara",
        biome="caldera",
        rarity="rare",
        min_g=15.0,
        max_g=38.0,
        shape="berry",
        stem_rgb=(58, 54, 62),
        petal_rgb=(242, 74, 38),
        accent_rgb=(255, 198, 68),
        shiny_petal_rgb=(255, 216, 78),
        shiny_accent_rgb=(88, 242, 248),
        lore="Heat-forged volcanic vine rooting in basalt ash and bearing ember-red berries.",
    ),
    # --- Dark Forest ---
    HerbSpec(
        id="woodland_foxglove",
        name="Woodland Foxglove",
        species="Digitalis purpurea",
        biome="dark_forest",
        rarity="uncommon",
        min_g=16.0,
        max_g=40.0,
        shape="bloom",
        stem_rgb=(36, 98, 46),
        petal_rgb=(196, 56, 134),
        accent_rgb=(248, 214, 152),
        shiny_petal_rgb=(238, 112, 255),
        shiny_accent_rgb=(126, 248, 224),
        lore="Tall bell-blossomed foxglove thriving in the dappled shade beneath giant brown trees.",
    ),
    # --- Crownwatch Village ---
    HerbSpec(
        id="crownwatch_sage",
        name="Crownwatch Sage",
        species="Salvia officinalis",
        biome="crownwatch",
        rarity="common",
        min_g=14.0,
        max_g=32.0,
        shape="herb",
        stem_rgb=(96, 128, 102),
        petal_rgb=(122, 146, 214),
        accent_rgb=(218, 226, 242),
        shiny_petal_rgb=(132, 224, 255),
        shiny_accent_rgb=(255, 226, 118),
        lore="Silvery culinary sage cultivated along the cobblestone garden fences of Crownwatch Village.",
    ),
    # --- Cinderstead ---
    HerbSpec(
        id="ashen_bloom",
        name="Ashen-Bloom",
        species="Cineraria stellata",
        biome="cinderstead",
        rarity="uncommon",
        min_g=16.0,
        max_g=36.0,
        shape="bloom",
        stem_rgb=(76, 84, 74),
        petal_rgb=(176, 186, 168),
        accent_rgb=(124, 242, 96),
        shiny_petal_rgb=(162, 255, 134),
        shiny_accent_rgb=(242, 255, 178),
        lore="Pale ash-petalled blossom sprouting in Cinderstead's scorched gardens, its core pulsing faint green.",
    ),
    HerbSpec(
        id="star_blighted_nightshade",
        name="Star-Blighted Nightshade",
        species="Solanum wyrdensis",
        biome="cinderstead",
        rarity="rare",
        min_g=18.0,
        max_g=40.0,
        shape="herb",
        stem_rgb=(54, 74, 52),
        petal_rgb=(92, 198, 82),
        accent_rgb=(164, 255, 118),
        shiny_petal_rgb=(196, 255, 138),
        shiny_accent_rgb=(255, 232, 116),
        lore="Twisted nightshade steeped in Cinderstead crater soil, prized by Outskirts apothecaries for volatile brews.",
    ),
    # --- Primeval Jungle (Far Shore, Tier 4 Masterwork Sickle) ---
    HerbSpec(
        id="giant_silver_fern",
        name="Giant Silver Fern",
        species="Cyathea dealbata",
        biome="jungle",
        rarity="uncommon",
        min_g=26.0,
        max_g=64.0,
        shape="fern",
        stem_rgb=(36, 108, 54),
        petal_rgb=(68, 174, 92),
        accent_rgb=(204, 232, 218),
        shiny_petal_rgb=(112, 252, 212),
        shiny_accent_rgb=(255, 240, 132),
        lore="Towering prehistoric fronds whose undersides gleam bright silver beneath the jungle canopy.",
    ),
    HerbSpec(
        id="bloodleaf_ginger",
        name="Bloodleaf Ginger",
        species="Alpinia purpurata",
        biome="jungle",
        rarity="uncommon",
        min_g=20.0,
        max_g=48.0,
        shape="herb",
        stem_rgb=(42, 116, 52),
        petal_rgb=(208, 44, 54),
        accent_rgb=(248, 144, 74),
        shiny_petal_rgb=(255, 96, 132),
        shiny_accent_rgb=(255, 224, 92),
        lore="Spicy jungle root topped with blazing crimson bracts; prized by Hearthwind scouts for warming broths.",
    ),
    HerbSpec(
        id="amber_orchid",
        name="Amber Orchid",
        species="Cattleya aurea",
        biome="jungle",
        rarity="rare",
        min_g=14.0,
        max_g=34.0,
        shape="bloom",
        stem_rgb=(48, 128, 62),
        petal_rgb=(246, 184, 48),
        accent_rgb=(198, 48, 146),
        shiny_petal_rgb=(255, 232, 112),
        shiny_accent_rgb=(118, 242, 252),
        lore="Resinous golden-and-magenta orchid blooming along sun-shafted boughs of the Primeval Jungle.",
    ),
    HerbSpec(
        id="crimson_pitcher",
        name="Crimson Pitcher",
        species="Nepenthes rajah",
        biome="jungle",
        rarity="rare",
        min_g=24.0,
        max_g=58.0,
        shape="lotus",
        stem_rgb=(46, 112, 54),
        petal_rgb=(186, 42, 58),
        accent_rgb=(162, 218, 72),
        shiny_petal_rgb=(248, 92, 178),
        shiny_accent_rgb=(108, 252, 214),
        lore="Carnivorous jungle pitcher plant rimmed in bright chartreuse, thriving beside mist-shrouded lagoons.",
    ),
    HerbSpec(
        id="moonvine_blossom",
        name="Moonvine Blossom",
        species="Ipomoea noctiflora",
        biome="jungle",
        rarity="mythic",
        min_g=16.0,
        max_g=40.0,
        shape="bloom",
        stem_rgb=(34, 92, 86),
        petal_rgb=(96, 224, 236),
        accent_rgb=(176, 102, 248),
        shiny_petal_rgb=(218, 255, 252),
        shiny_accent_rgb=(255, 218, 96),
        lore="Luminous teal-and-violet trumpet bloom unfurling deep in the ancient shade where Tyrant Rexes tread.",
    ),
)

HERB_BY_ID: dict[str, HerbSpec] = {h.id: h for h in HERB_CATALOG}


@dataclass
class HerbNode:
    """Sporadic overworld wild herb node that players can gather and that regrows over time."""

    id: str
    herb_id: str
    biome: str
    x: float
    z: float
    y: float
    scale: float = 1.0
    rot_deg: float = 0.0
    depleted: bool = False
    respawn_timer: float = 0.0
    respawn_duration: float = 35.0

    @property
    def spec(self) -> HerbSpec:
        return HERB_BY_ID[self.herb_id]

    @property
    def label(self) -> str:
        return self.spec.name


@dataclass
class GatherResult:
    spec: HerbSpec
    weight_g: float
    is_shiny: bool
    xp_gained: int
    leveled_up: bool
    new_level: int
    is_new_species: bool
    is_new_record: bool


def herbalism_stats_for_level(level: int) -> dict[str, float]:
    lv = max(1, level)
    return {
        "shiny_chance": min(0.26, 0.06 + (lv - 1) * 0.015),
        "weight_bias": min(0.32, (lv - 1) * 0.03),
    }


def find_nearby_herb(
    px: float,
    pz: float,
    nodes: list[HerbNode],
    max_dist: float = 1.75,
    include_depleted: bool = False,
) -> HerbNode | None:
    best: HerbNode | None = None
    best_d2 = max_dist * max_dist
    for node in nodes:
        if node.depleted and not include_depleted:
            continue
        d2 = (node.x - px) ** 2 + (node.z - pz) ** 2
        if d2 <= best_d2:
            best_d2 = d2
            best = node
    return best


def tick_herbs(nodes: list[HerbNode], dt: float) -> None:
    for node in nodes:
        if node.depleted:
            node.respawn_timer -= dt
            if node.respawn_timer <= 0.0:
                node.depleted = False
                node.respawn_timer = 0.0


def can_gather_herb(node: HerbNode, tool_tier: int) -> tuple[bool, str]:
    """Return `(ok, message)` checking whether `tool_tier` (0 = barehanded, 1..4 = sickle) can harvest `node`.

    Common (Tier 1) herbs can always be gathered barehanded or with any sickle; Uncommon/Rare/Mythic
    herbs require a Tier 2 / 3 / 4 Herbalism Sickle equipped.
    """
    req = int(getattr(node.spec, "required_tool_tier", 1) or 1)
    if farshore.is_far(float(getattr(node, "x", 0.0))):
        req = max(req, farshore.FAR_SHORE_TOOL_TIER)
    effective_tier = max(1, int(tool_tier))
    if effective_tier < req:
        from assets.items.tool_catalog import TOOL_TIER_NAMES

        req_name = TOOL_TIER_NAMES["sickle"].get(req, f"Tier {req} Sickle")
        return False, f"{node.spec.name} requires a Tier {req} Sickle ({req_name} or better)!"
    return True, ""


def gather_herb_node(
    node: HerbNode,
    profile: PlayerProfile,
    rng: random.Random | None = None,
    shiny_bonus: float = 0.0,
) -> GatherResult:
    """Harvest `node`, award Herbalism XP, update Catch Book record, and start regrowth timer."""
    r = rng or random
    spec = node.spec
    prof = profile.get_profession("herbalism")
    stats = herbalism_stats_for_level(prof.level)

    t = min(1.0, max(0.0, r.random() + stats["weight_bias"] * 0.45))
    weight_g = round(spec.min_g + (spec.max_g - spec.min_g) * t, 1)
    is_shiny = r.random() < min(0.65, stats["shiny_chance"] + max(0.0, shiny_bonus) + shiny_bonus_now())

    rec = profile.get_record(spec.id)
    is_new_species, is_new_record = rec.record_catch(weight_g, is_shiny, node.biome)

    base_xp = RARITY_XP.get(spec.rarity, 12)
    xp_gain = base_xp + (base_xp // 2 if is_shiny else 0) + (8 if is_new_species else 0)
    leveled_up = prof.add_xp(xp_gain)

    node.depleted = True
    node.respawn_timer = node.respawn_duration
    eco = active_ecology()
    if eco is not None:
        # Wild herbs depend on their biome's shared pool: picking it thin (or winter) slows every node's regrowth.
        eco.note_harvest("herb", node.biome, 1.0, spec.rarity)
        node.respawn_timer = node.respawn_duration * min(5.0, eco.regrowth_mult("herb", node.biome))

    return GatherResult(
        spec=spec,
        weight_g=weight_g,
        is_shiny=is_shiny,
        xp_gained=xp_gain,
        leveled_up=leveled_up,
        new_level=prof.level,
        is_new_species=is_new_species,
        is_new_record=is_new_record,
    )
