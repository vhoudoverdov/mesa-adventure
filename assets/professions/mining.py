"""Engine-agnostic Mining Profession logic & Ore Deposit system for mesa-adventure.

Parallels `fishing.py` on the shared `professions.py` RPG framework:
- 12 zone-specific minerals & gemstones across Red-Rock Mesa, Emerald Valley,
  Alpine Peaks, and the Sunken Sun Tomb.
- Distinct deposit types (`copper`, `silver`, `gold`, `quartz`, `amethyst`, `sunstone`)
  with cooldown regeneration so nodes can be revisited.
- Cozy rhythmic pickaxe strike state machine (`IDLE` -> `CHIPPING` -> `STRIKE` -> `EXTRACTED`).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from assets.professions.core import RARITY_XP, PlayerProfile, shiny_bonus_now
from core.ecology import active_ecology
from world import farshore_data as farshore


@dataclass(frozen=True)
class DepositTypeInfo:
    key: str
    label: str
    rock_rgb: tuple[int, int, int]
    vein_rgb: tuple[int, int, int]
    glow_rgb: tuple[int, int, int]
    crystal_style: str  # "nugget" | "spire" | "geode" | "relic"
    emissive_vein: bool = False
    required_tool_tier: int = 1


DEPOSIT_TYPES: dict[str, DepositTypeInfo] = {
    "copper": DepositTypeInfo(
        key="copper",
        label="Copper Vein",
        rock_rgb=(122, 92, 74),
        vein_rgb=(218, 122, 66),
        glow_rgb=(98, 188, 152),
        crystal_style="nugget",
    ),
    "silver": DepositTypeInfo(
        key="silver",
        label="Silver Seam",
        rock_rgb=(88, 96, 112),
        vein_rgb=(216, 228, 244),
        glow_rgb=(162, 194, 232),
        crystal_style="nugget",
        required_tool_tier=2,
    ),
    "gold": DepositTypeInfo(
        key="gold",
        label="Gold Lode",
        rock_rgb=(118, 86, 62),
        vein_rgb=(252, 202, 58),
        glow_rgb=(255, 232, 128),
        crystal_style="nugget",
        emissive_vein=True,
        required_tool_tier=3,
    ),
    "quartz": DepositTypeInfo(
        key="quartz",
        label="Quartz Cluster",
        rock_rgb=(112, 108, 118),
        vein_rgb=(236, 242, 252),
        glow_rgb=(188, 224, 255),
        crystal_style="spire",
        emissive_vein=True,
        required_tool_tier=2,
    ),
    "amethyst": DepositTypeInfo(
        key="amethyst",
        label="Amethyst Geode",
        rock_rgb=(78, 84, 106),
        vein_rgb=(188, 96, 246),
        glow_rgb=(228, 162, 255),
        crystal_style="geode",
        emissive_vein=True,
        required_tool_tier=3,
    ),
    "sunstone": DepositTypeInfo(
        key="sunstone",
        label="Ancient Sunstone Vein",
        rock_rgb=(126, 90, 56),
        vein_rgb=(255, 166, 48),
        glow_rgb=(255, 228, 118),
        crystal_style="relic",
        emissive_vein=True,
        required_tool_tier=4,
    ),
    "wyrdstone": DepositTypeInfo(
        key="wyrdstone",
        label="Wyrdstone Vein",
        rock_rgb=(58, 62, 60),
        vein_rgb=(112, 242, 92),
        glow_rgb=(156, 255, 118),
        crystal_style="spire",
        emissive_vein=True,
        required_tool_tier=2,
    ),
}


@dataclass(frozen=True)
class MineralSpec:
    id: str
    name: str
    biome: str                        # "mesa" | "valley" | "alpine" | "tomb"
    deposit_type: str                 # key in DEPOSIT_TYPES
    rarity: str                       # "common" | "uncommon" | "rare" | "mythic"
    min_ct: float                     # specimen weight in carats (stored in SpecimenRecord.best_cm)
    max_ct: float
    shape: str                        # "chunk" | "crystal" | "nugget" | "geode" | "prism"
    base_rgb: tuple[int, int, int]
    vein_rgb: tuple[int, int, int]
    shiny_rgb: tuple[int, int, int]
    shiny_accent_rgb: tuple[int, int, int]
    lore: str

    @property
    def required_tool_tier(self) -> int:
        info = DEPOSIT_TYPES.get(self.deposit_type)
        return info.required_tool_tier if info is not None else 1


MINERAL_CATALOG: tuple[MineralSpec, ...] = (
    # --- Red-Rock Mesa Canyon ---
    MineralSpec(
        id="raw_copper",
        name="Raw Canyon Copper",
        biome="mesa",
        deposit_type="copper",
        rarity="common",
        min_ct=12.0,
        max_ct=34.0,
        shape="chunk",
        base_rgb=(132, 92, 68),
        vein_rgb=(218, 118, 62),
        shiny_rgb=(255, 166, 86),
        shiny_accent_rgb=(88, 236, 198),
        lore="Warm reddish-bronze ore streaked with desert verdigris along canyon shelves.",
    ),
    MineralSpec(
        id="desert_quartz",
        name="Desert Quartz",
        biome="mesa",
        deposit_type="quartz",
        rarity="uncommon",
        min_ct=16.0,
        max_ct=44.0,
        shape="crystal",
        base_rgb=(196, 184, 174),
        vein_rgb=(246, 244, 250),
        shiny_rgb=(255, 244, 212),
        shiny_accent_rgb=(128, 232, 255),
        lore="Sun-clear hexagonal spires formed inside ancient red-rock fissures.",
    ),
    MineralSpec(
        id="canyon_silver",
        name="Canyon Silver",
        biome="mesa",
        deposit_type="silver",
        rarity="rare",
        min_ct=20.0,
        max_ct=56.0,
        shape="nugget",
        base_rgb=(98, 108, 126),
        vein_rgb=(218, 230, 246),
        shiny_rgb=(236, 248, 255),
        shiny_accent_rgb=(136, 206, 255),
        lore="Gleaming metallic ribbons prized by desert prospectors since the old trail days.",
    ),
    MineralSpec(
        id="redrock_gold",
        name="Red-Rock Gold",
        biome="mesa",
        deposit_type="gold",
        rarity="mythic",
        min_ct=28.0,
        max_ct=76.0,
        shape="nugget",
        base_rgb=(156, 108, 42),
        vein_rgb=(252, 206, 56),
        shiny_rgb=(255, 234, 98),
        shiny_accent_rgb=(255, 146, 86),
        lore="Heavy natural gold nuggets glinting beneath sandstone arches at sunset.",
    ),
    # --- Emerald Pine Valley ---
    MineralSpec(
        id="mossy_copper",
        name="Mossy Copper",
        biome="valley",
        deposit_type="copper",
        rarity="common",
        min_ct=14.0,
        max_ct=38.0,
        shape="chunk",
        base_rgb=(88, 114, 92),
        vein_rgb=(198, 124, 72),
        shiny_rgb=(112, 236, 176),
        shiny_accent_rgb=(255, 184, 92),
        lore="Oxidized copper ore kissed with bright turquoise patina along pine hills.",
    ),
    MineralSpec(
        id="smoky_quartz",
        name="Smoky Quartz",
        biome="valley",
        deposit_type="quartz",
        rarity="uncommon",
        min_ct=18.0,
        max_ct=48.0,
        shape="crystal",
        base_rgb=(104, 96, 112),
        vein_rgb=(196, 186, 208),
        shiny_rgb=(238, 224, 255),
        shiny_accent_rgb=(255, 214, 122),
        lore="Translucent charcoal-tinted crystal clusters found near Pine Watchtower.",
    ),
    MineralSpec(
        id="pinewood_silver",
        name="Pinewood Silver",
        biome="valley",
        deposit_type="silver",
        rarity="rare",
        min_ct=22.0,
        max_ct=60.0,
        shape="nugget",
        base_rgb=(92, 112, 124),
        vein_rgb=(210, 234, 244),
        shiny_rgb=(224, 252, 255),
        shiny_accent_rgb=(128, 244, 192),
        lore="Pure river-washed silver veins tucked beneath emerald hillside boulders.",
    ),
    # --- Alpine Snow Peaks ---
    MineralSpec(
        id="glacial_quartz",
        name="Glacial Quartz",
        biome="alpine",
        deposit_type="quartz",
        rarity="common",
        min_ct=18.0,
        max_ct=46.0,
        shape="crystal",
        base_rgb=(142, 182, 216),
        vein_rgb=(226, 246, 255),
        shiny_rgb=(176, 248, 255),
        shiny_accent_rgb=(255, 246, 168),
        lore="Ice-bright crystal points humming softly in the cold mountain air.",
    ),
    MineralSpec(
        id="frostbite_silver",
        name="Frostbite Silver",
        biome="alpine",
        deposit_type="silver",
        rarity="uncommon",
        min_ct=24.0,
        max_ct=64.0,
        shape="nugget",
        base_rgb=(106, 134, 174),
        vein_rgb=(226, 240, 255),
        shiny_rgb=(204, 244, 255),
        shiny_accent_rgb=(188, 146, 255),
        lore="Mirror-bright alpine silver forged under centuries of shifting glaciers.",
    ),
    MineralSpec(
        id="alpine_amethyst",
        name="Alpine Amethyst",
        biome="alpine",
        deposit_type="amethyst",
        rarity="rare",
        min_ct=22.0,
        max_ct=58.0,
        shape="geode",
        base_rgb=(78, 76, 108),
        vein_rgb=(194, 96, 248),
        shiny_rgb=(236, 134, 255),
        shiny_accent_rgb=(112, 246, 255),
        lore="Hollow mountain geodes lined with vivid violet spires near the Frostglow Shrine.",
    ),
    # --- Sunken Sun Tomb (Desert Mesa Dungeon) ---
    MineralSpec(
        id="pharaoh_gold",
        name="Sun-Temple Gold",
        biome="tomb",
        deposit_type="gold",
        rarity="rare",
        min_ct=34.0,
        max_ct=86.0,
        shape="nugget",
        base_rgb=(162, 112, 46),
        vein_rgb=(255, 212, 62),
        shiny_rgb=(255, 242, 118),
        shiny_accent_rgb=(255, 168, 56),
        lore="Ancient temple-grade gold veins sealed inside the Sunken Sun Tomb for millennia.",
    ),
    MineralSpec(
        id="sun_relic_stone",
        name="Sun-God Relic Stone",
        biome="tomb",
        deposit_type="sunstone",
        rarity="mythic",
        min_ct=42.0,
        max_ct=108.0,
        shape="prism",
        base_rgb=(176, 98, 44),
        vein_rgb=(255, 178, 52),
        shiny_rgb=(255, 232, 104),
        shiny_accent_rgb=(255, 98, 128),
        lore="A legendary fire-lit relic prism pulsing with the warmth of the desert sun.",
    ),
    # --- Drowning Flats (Far Shore, bared at low tide) ---
    MineralSpec(
        id="black_tide_pearl",
        name="Black Tide Pearl",
        biome="flats",
        deposit_type="amethyst",
        rarity="rare",
        min_ct=14.0,
        max_ct=46.0,
        shape="prism",
        base_rgb=(74, 82, 92),
        vein_rgb=(96, 88, 128),
        shiny_rgb=(196, 172, 255),
        shiny_accent_rgb=(120, 246, 226),
        lore="Found in clusters where the ebb bares the reef. The clans say each one remembers a drowned sailor.",
    ),
    MineralSpec(
        id="saltglass_silver",
        name="Saltglass Silver",
        biome="flats",
        deposit_type="silver",
        rarity="uncommon",
        min_ct=20.0,
        max_ct=62.0,
        shape="nugget",
        base_rgb=(112, 132, 138),
        vein_rgb=(214, 240, 242),
        shiny_rgb=(232, 255, 252),
        shiny_accent_rgb=(126, 214, 255),
        lore="Silver scoured to a mirror by two centuries of tides.",
    ),
    # --- Extended Geological Minerals & Gemstones ---
    MineralSpec(
        id="banded_malachite",
        name="Banded Malachite",
        biome="valley",
        deposit_type="copper",
        rarity="uncommon",
        min_ct=18.0,
        max_ct=52.0,
        shape="chunk",
        base_rgb=(32, 96, 68),
        vein_rgb=(72, 188, 112),
        shiny_rgb=(82, 242, 218),
        shiny_accent_rgb=(182, 236, 134),
        lore="Swirled emerald-and-forest copper carbonate prized for ornate carvings.",
    ),
    MineralSpec(
        id="fools_pyrite",
        name="Iron Pyrite",
        biome="dwarven",
        deposit_type="gold",
        rarity="common",
        min_ct=16.0,
        max_ct=48.0,
        shape="nugget",
        base_rgb=(86, 94, 108),
        vein_rgb=(204, 186, 92),
        shiny_rgb=(252, 224, 88),
        shiny_accent_rgb=(224, 248, 255),
        lore="Brassy cubic 'Fool's Gold' crystals packed tightly in dwarven slate seams.",
    ),
    MineralSpec(
        id="deep_cobalt",
        name="Cobaltite Ore",
        biome="dwarven",
        deposit_type="silver",
        rarity="uncommon",
        min_ct=22.0,
        max_ct=62.0,
        shape="chunk",
        base_rgb=(48, 54, 68),
        vein_rgb=(68, 114, 184),
        shiny_rgb=(96, 212, 246),
        shiny_accent_rgb=(188, 244, 255),
        lore="Dense metallic-blue dwarven ore smelted into high-temper alloy tools.",
    ),
    MineralSpec(
        id="lapis_lazuli",
        name="Lapis Lazuli",
        biome="dwarven",
        deposit_type="amethyst",
        rarity="rare",
        min_ct=24.0,
        max_ct=68.0,
        shape="chunk",
        base_rgb=(44, 64, 138),
        vein_rgb=(76, 128, 224),
        shiny_rgb=(88, 228, 246),
        shiny_accent_rgb=(252, 208, 72),
        lore="Deep royal-blue stone speckled with shimmering golden pyrite flecks.",
    ),
    MineralSpec(
        id="rose_quartz",
        name="Rose Quartz",
        biome="prairie",
        deposit_type="quartz",
        rarity="common",
        min_ct=16.0,
        max_ct=46.0,
        shape="crystal",
        base_rgb=(176, 158, 154),
        vein_rgb=(244, 148, 168),
        shiny_rgb=(255, 178, 208),
        shiny_accent_rgb=(255, 244, 172),
        lore="Soft blush-pink quartz spires warmed by endless golden prairie sun.",
    ),
    MineralSpec(
        id="imperial_topaz",
        name="Imperial Topaz",
        biome="badlands",
        deposit_type="quartz",
        rarity="uncommon",
        min_ct=20.0,
        max_ct=58.0,
        shape="crystal",
        base_rgb=(162, 126, 94),
        vein_rgb=(246, 154, 46),
        shiny_rgb=(255, 214, 72),
        shiny_accent_rgb=(248, 102, 42),
        lore="Amber-honey crystal points weathered out of petrified badlands spires.",
    ),
    MineralSpec(
        id="desert_turquoise",
        name="Desert Turquoise",
        biome="badlands",
        deposit_type="copper",
        rarity="rare",
        min_ct=18.0,
        max_ct=54.0,
        shape="chunk",
        base_rgb=(156, 86, 58),
        vein_rgb=(62, 198, 214),
        shiny_rgb=(84, 246, 236),
        shiny_accent_rgb=(252, 206, 72),
        lore="Sky-blue hydrous phosphate veins webbing through rust-red badlands stone.",
    ),
    MineralSpec(
        id="blood_garnet",
        name="Almandine Garnet",
        biome="caldera",
        deposit_type="amethyst",
        rarity="uncommon",
        min_ct=24.0,
        max_ct=66.0,
        shape="geode",
        base_rgb=(42, 34, 44),
        vein_rgb=(206, 44, 48),
        shiny_rgb=(246, 88, 66),
        shiny_accent_rgb=(255, 188, 62),
        lore="Deep wine-red volcanic garnets crystallized inside dark caldera basalt.",
    ),
    MineralSpec(
        id="volcanic_obsidian",
        name="Dragonglass Obsidian",
        biome="caldera",
        deposit_type="amethyst",
        rarity="common",
        min_ct=20.0,
        max_ct=56.0,
        shape="crystal",
        base_rgb=(28, 24, 34),
        vein_rgb=(88, 68, 126),
        shiny_rgb=(196, 112, 255),
        shiny_accent_rgb=(248, 108, 42),
        lore="Razor-sharp volcanic glass fractured with a faint twilight-violet sheen.",
    ),
    MineralSpec(
        id="fire_opal",
        name="Caldera Fire Opal",
        biome="caldera",
        deposit_type="sunstone",
        rarity="mythic",
        min_ct=36.0,
        max_ct=96.0,
        shape="geode",
        base_rgb=(44, 36, 48),
        vein_rgb=(248, 96, 34),
        shiny_rgb=(255, 222, 82),
        shiny_accent_rgb=(76, 242, 232),
        lore="A luminous volcanic opal flashing molten orange, gold, and electric teal.",
    ),
    MineralSpec(
        id="boreal_jadeite",
        name="Boreal Jadeite",
        biome="taiga",
        deposit_type="copper",
        rarity="rare",
        min_ct=22.0,
        max_ct=64.0,
        shape="nugget",
        base_rgb=(42, 98, 64),
        vein_rgb=(78, 188, 114),
        shiny_rgb=(148, 242, 152),
        shiny_accent_rgb=(222, 255, 252),
        lore="Smooth imperial-green jade cobbles unearthed along frostbound taiga streams.",
    ),
    MineralSpec(
        id="bismuth_hopper",
        name="Rainbow Bismuth",
        biome="caldera",
        deposit_type="sunstone",
        rarity="rare",
        min_ct=28.0,
        max_ct=78.0,
        shape="prism",
        base_rgb=(74, 82, 102),
        vein_rgb=(176, 114, 242),
        shiny_rgb=(78, 242, 236),
        shiny_accent_rgb=(246, 118, 146),
        lore="Geometric stepped hopper crystals gleaming with iridescent oxide hues.",
    ),
    # --- Cinderstead ---
    MineralSpec(
        id="raw_wyrdstone",
        name="Raw Wyrdstone",
        biome="cinderstead",
        deposit_type="wyrdstone",
        rarity="uncommon",
        min_ct=18.0,
        max_ct=56.0,
        shape="prism",
        base_rgb=(46, 54, 48),
        vein_rgb=(112, 242, 92),
        shiny_rgb=(176, 255, 134),
        shiny_accent_rgb=(232, 255, 186),
        lore="Warm, softly humming emerald-green meteoric crystal pried from Cinderstead's crater seams.",
    ),
    MineralSpec(
        id="comet_glass",
        name="Comet-Glass Shard",
        biome="cinderstead",
        deposit_type="wyrdstone",
        rarity="rare",
        min_ct=24.0,
        max_ct=68.0,
        shape="prism",
        base_rgb=(64, 76, 66),
        vein_rgb=(146, 255, 116),
        shiny_rgb=(196, 255, 162),
        shiny_accent_rgb=(255, 244, 168),
        lore="Fused slag-glass vitrified on the night the green star split Cinderstead's market square.",
    ),
)

MINERAL_BY_ID: dict[str, MineralSpec] = {m.id: m for m in MINERAL_CATALOG}


@dataclass
class OreDeposit:
    """World or dungeon mineral deposit node that players can mine and that regenerates over time."""

    id: str
    deposit_type: str          # key in DEPOSIT_TYPES
    biome: str                 # "mesa" | "valley" | "alpine" | "tomb"
    x: float
    y: float
    z: float
    scale: float = 1.0
    rot_deg: float = 0.0
    depleted_remaining: float = 0.0

    @property
    def is_depleted(self) -> bool:
        return self.depleted_remaining > 0.0

    @property
    def label(self) -> str:
        return DEPOSIT_TYPES[self.deposit_type].label


@dataclass
class MiningResult:
    mineral: MineralSpec
    deposit_type: str
    carats: float
    is_shiny: bool
    xp_gained: int
    leveled_up: bool
    new_level: int
    is_new_species: bool
    is_new_record: bool


def mining_stats_for_level(level: int) -> dict[str, float]:
    """Return skill-derived gameplay modifiers for a given Mining level."""
    lv = max(1, level)
    return {
        "chip_mult": max(0.48, 1.0 - (lv - 1) * 0.055),
        "window_bonus_s": min(0.75, (lv - 1) * 0.075),
        "shiny_chance": min(0.26, 0.07 + (lv - 1) * 0.015),
        "size_bias": min(0.32, (lv - 1) * 0.03),
    }


def roll_mineral_yield(
    deposit_type: str,
    biome: str,
    level: int,
    rng: random.Random | None = None,
) -> tuple[MineralSpec, float, bool]:
    """Roll an authentic mineral from a deposit (matching deposit_type & zone), carats, and pristine/shiny status."""
    r = rng or random
    exact = [m for m in MINERAL_CATALOG if m.deposit_type == deposit_type and m.biome == biome]
    by_type = [m for m in MINERAL_CATALOG if m.deposit_type == deposit_type]
    by_biome = [m for m in MINERAL_CATALOG if m.biome == biome]

    pool: list[MineralSpec] = []
    weights: list[float] = []
    lv = max(1, level)
    rarity_w = {
        "common": 52.0,
        "uncommon": 30.0 + (lv - 1) * 1.4,
        "rare": 15.0 + (lv - 1) * 1.6,
        "mythic": 6.0 + (lv - 1) * 1.1,
    }

    # Strongly prioritize minerals matching the exact deposit type in this biome,
    # with a small chance for bonus discoveries from the same biome.
    candidates = exact or by_type or by_biome or list(MINERAL_CATALOG)
    seen: set[str] = set()
    eco = active_ecology()
    for m in candidates:
        seen.add(m.id)
        pool.append(m)
        weights.append(rarity_w[m.rarity] * 4.5 * (eco.rarity_weight("mineral", m.deposit_type, m.rarity) if eco else 1.0))

    for m in by_biome:
        if m.id not in seen:
            seen.add(m.id)
            pool.append(m)
            weights.append(rarity_w[m.rarity] * 0.35)

    mineral = r.choices(pool, weights=weights, k=1)[0]
    stats = mining_stats_for_level(lv)
    is_shiny = r.random() < min(0.65, stats["shiny_chance"] + shiny_bonus_now())

    t_roll = min(1.0, max(0.0, r.triangular(0.0, 1.0, 0.36 + stats["size_bias"] + (0.14 if is_shiny else 0.0))))
    carats = round(mineral.min_ct + (mineral.max_ct - mineral.min_ct) * t_roll, 1)
    return mineral, carats, is_shiny


def find_nearby_deposit(
    px: float,
    pz: float,
    deposits: list[OreDeposit],
    max_dist: float = 2.0,
    include_depleted: bool = False,
) -> OreDeposit | None:
    """Return the closest interactable ore deposit within `max_dist` of the explorer."""
    best: OreDeposit | None = None
    best_d2 = max_dist * max_dist
    for dep in deposits:
        if dep.is_depleted and not include_depleted:
            continue
        dx = dep.x - px
        dz = dep.z - pz
        d2 = dx * dx + dz * dz
        if d2 <= best_d2:
            best_d2 = d2
            best = dep
    return best


def tick_deposits(deposits: list[OreDeposit], dt: float) -> None:
    """Tick deposit regeneration cooldowns cleanly."""
    for dep in deposits:
        if dep.depleted_remaining > 0.0:
            dep.depleted_remaining = max(0.0, dep.depleted_remaining - dt)


class MiningSession:
    """Rhythmic pickaxe mining state machine matching the cozy tactile feel of FishingSession."""

    IDLE = "idle"
    CHIPPING = "chipping"
    STRIKE = "strike"
    EXTRACTED = "extracted"

    RESPAWN_SECONDS = 28.0

    def __init__(self) -> None:
        self.state: str = self.IDLE
        self.target_deposit: OreDeposit | None = None
        self.mine_deg: float = 0.0

        self.timer: float = 0.0
        self.chip_duration: float = 1.6
        self.strike_window: float = 1.7

        self.pending_mineral: MineralSpec | None = None
        self.pending_carats: float = 0.0
        self.pending_shiny: bool = False
        self.last_result: MiningResult | None = None

    @property
    def is_active(self) -> bool:
        return self.state != self.IDLE

    def cancel(self) -> None:
        self.state = self.IDLE
        self.target_deposit = None
        self.pending_mineral = None

    def try_start(
        self,
        px: float,
        pz: float,
        deposits: list[OreDeposit],
        profile: PlayerProfile,
        rng: random.Random | None = None,
        world_chip_mult: float = 1.0,
        tool_tier: int | None = None,
    ) -> tuple[bool, str]:
        dep = find_nearby_deposit(px, pz, deposits, max_dist=2.0, include_depleted=False)
        if dep is None:
            depleted_near = find_nearby_deposit(px, pz, deposits, max_dist=2.0, include_depleted=True)
            if depleted_near is not None:
                rem = int(math.ceil(depleted_near.depleted_remaining))
                return False, f"{depleted_near.label} is reforming ({rem}s remaining)..."
            return False, "Walk next to an ore deposit (copper, silver, gold, quartz) to mine [F]"

        req_tier = DEPOSIT_TYPES.get(dep.deposit_type, DEPOSIT_TYPES["copper"]).required_tool_tier
        if farshore.is_far(float(dep.x)):
            req_tier = max(req_tier, farshore.FAR_SHORE_TOOL_TIER)
        if farshore.is_far(float(dep.x)) and farshore.flats_depth(float(dep.x), float(dep.z)) > 0.15:
            low = farshore.flats
            return False, f"The {dep.label} is under water. Low tide is {int(low.LOW_FROM)}:00 to {int(low.LOW_TO)}:00."
        if tool_tier is not None and int(tool_tier) < req_tier:
            from assets.items.tool_catalog import TOOL_TIER_NAMES

            req_name = TOOL_TIER_NAMES["pickaxe"].get(req_tier, f"Tier {req_tier} Pickaxe")
            return False, f"{dep.label} requires a Tier {req_tier} Pickaxe ({req_name} or better)!"

        r = rng or random
        self.target_deposit = dep
        self.mine_deg = math.degrees(math.atan2(dep.x - px, dep.z - pz))

        prof = profile.get_profession("mining")
        stats = mining_stats_for_level(prof.level)
        mineral, carats, shiny = roll_mineral_yield(dep.deposit_type, dep.biome, prof.level, rng=r)

        self.pending_mineral = mineral
        self.pending_carats = carats
        self.pending_shiny = shiny

        # 3-bucket strike variability mirroring fishing (quick fracture / steady chipping / stubborn seam)
        roll_bucket = r.random()
        if roll_bucket < 0.30:
            base_chip = r.uniform(1.4, 4.2)
        elif roll_bucket < 0.75:
            base_chip = r.uniform(4.2, 11.5)
        else:
            base_chip = r.uniform(11.5, 22.0)
        rarity_chip_mult = {"common": 1.0, "uncommon": 1.15, "rare": 1.40, "mythic": 1.60}[mineral.rarity]
        shiny_chip_mult = 1.25 if shiny else 1.0
        self.chip_duration = base_chip * rarity_chip_mult * shiny_chip_mult * stats["chip_mult"] * max(0.4, float(world_chip_mult))
        base_win = {"common": 1.85, "uncommon": 1.65, "rare": 1.45, "mythic": 1.25}[mineral.rarity]
        window_jitter = r.uniform(0.65, 1.55)
        self.strike_window = max(0.80, (base_win + stats["window_bonus_s"]) * window_jitter)
        self.timer = 0.0
        self.state = self.CHIPPING
        return True, f"Chipping at {dep.label}... wait for the vein to glow!"

    def attempt_strike(
        self,
        profile: PlayerProfile,
        rng: random.Random | None = None,
        allow_failure: bool = True,
    ) -> tuple[str, MiningResult | None]:
        """Swing at the vein: collect ore on a well-timed strike, else spoil it. Returns `(message, result or None)`."""
        if self.state == self.CHIPPING:
            self.cancel()
            return "Swung too early—the rock didn't fracture cleanly.", None

        if self.state == self.STRIKE and self.pending_mineral is not None and self.target_deposit is not None:
            prof = profile.get_profession("mining")
            if allow_failure:
                r = rng or random
                fail_chance = max(0.08, 0.22 - (prof.level - 1) * 0.014)
                if r.random() < fail_chance:
                    self.cancel()
                    return "Your pickaxe glanced off the vein—the ore crumbled!", None

            m = self.pending_mineral
            ct = self.pending_carats
            shiny = self.pending_shiny
            dep = self.target_deposit

            prof.total_catches += 1
            if shiny:
                prof.shiny_catches += 1
            xp = RARITY_XP[m.rarity] * (2 if shiny else 1)
            leveled = prof.add_xp(xp)

            rec = profile.get_record(m.id)
            is_new, is_pb = rec.record_catch(ct, shiny, dep.biome)

            eco = active_ecology()
            if eco is not None:
                # A thin (or winter-poor) vein takes longer to reform, and each extraction draws the shared pool down.
                dep.depleted_remaining = self.RESPAWN_SECONDS * min(4.0, eco.regrowth_mult("mineral", dep.deposit_type))
                eco.note_harvest("mineral", dep.deposit_type, 1.0, m.rarity)
            else:
                dep.depleted_remaining = self.RESPAWN_SECONDS

            res = MiningResult(
                mineral=m,
                deposit_type=dep.deposit_type,
                carats=ct,
                is_shiny=shiny,
                xp_gained=xp,
                leveled_up=leveled,
                new_level=prof.level,
                is_new_species=is_new,
                is_new_record=is_pb,
            )
            self.last_result = res
            self.state = self.EXTRACTED
            self.timer = 0.0

            tags: list[str] = []
            if shiny:
                tags.append("*PRISTINE*")
            if is_new:
                tags.append("NEW!")
            elif is_pb:
                tags.append("PB!")
            if leveled:
                tags.append(f"MINING LV.{prof.level}!")
            tag_s = f" [{' | '.join(tags)}]" if tags else ""
            msg = f"Mined {m.name} ({ct:.1f} ct) +{xp} XP{tag_s}"
            return msg, res

        return "", None

    def update(self, dt: float) -> str | None:
        if self.state == self.IDLE:
            return None
        self.timer += dt

        if self.state == self.CHIPPING:
            if self.timer >= self.chip_duration:
                self.state = self.STRIKE
                self.timer = 0.0
                return "! VEIN CRACKING ! Press [Space] or [F] to strike!"
        elif self.state == self.STRIKE:
            if self.timer >= self.strike_window:
                self.cancel()
                return "Missed the fracture window... press [F] to mine again."
        elif self.state == self.EXTRACTED:
            if self.timer >= 2.2:
                self.cancel()
        return None
