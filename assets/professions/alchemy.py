"""Engine-agnostic Alchemy profession for mesa-adventure.

Alchemy is a *secondary* profession (like Cooking): nothing is gathered for it from the world directly.
At a campfire the player combines **herbs** (Herbalism) with sold **reagents** (catalysts, solvents and
empty vials from the apothecary, plus a few monster drops) into **potions** that heal, ward, hasten,
sharpen the mind, hide the drinker or push luck.

Hybrid loop
-----------
* Every herb and catalyst carries 1-3 **aspects** (`ember`, `tide`, `calm`, ...). The placed ingredients
  add up to an aspect pool.
* Each of the ~43 named potions in `POTION_CATALOG` asks for a few aspect points. `match_potion` picks the
  most specific recipe whose requirements the pool meets, as long as the stray ("contaminating") aspects
  stay under its tolerance. So players can experiment, but the catalog stays finite for the Catch Book,
  wiki, tests and the market.
* A **solvent** picks the tier: none = Draught (short), Spring Water = Tincture (x4 duration), Distilled
  Spirit = Elixir (x12 duration). One Empty Vial per potion is drawn automatically from the pack.
* Every potion rolls for success (skill-scaled). A success may be a **Quintessence** (the shiny
  equivalent: x1.5 potency and duration), more likely when a shiny herb went into the brew.
* Potions never cause sickness, but each group (`heal`, `brew`) has a shared use cooldown.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from assets.professions.core import RARITY_ORDER, RARITY_XP, PlayerProfile
from assets.professions.herbalism import HERB_BY_ID

MAX_BREW_SLOTS: int = 5
MAX_BATCH: int = 5
REAGENT_ITEM_PREFIX: str = "rg_"
POTION_ITEM_PREFIX: str = "pot_"
VIAL_ID: str = "rg_empty_vial"
SLUDGE_ID: str = "rg_murky_sludge"

ASPECTS: tuple[str, ...] = (
    "ember", "tide", "umbra", "spark", "radiance", "verdure", "chrono", "arcane",   # the 8 elements
    "vigor", "clarity", "calm", "venom", "fortune", "thorn",                        # the 6 qualities
)
ASPECT_ELEMENT: dict[str, str] = {
    "ember": "fire", "tide": "water", "umbra": "shadow", "spark": "lightning",
    "radiance": "holy", "verdure": "nature", "chrono": "time", "arcane": "arcane",
}
ASPECT_LABEL: dict[str, str] = {a: a.title() for a in ASPECTS}

TIER_NAMES: dict[int, str] = {1: "Draught", 2: "Tincture", 3: "Elixir"}
TIER_SUFFIX: dict[int, str] = {1: "d", 2: "t", 3: "e"}
TIER_DURATION_MULT: dict[int, float] = {1: 1.0, 2: 4.0, 3: 12.0}
TIER_POWER_MULT: dict[int, float] = {1: 1.0, 2: 1.15, 3: 1.3}
QUINT_POWER_MULT: float = 1.5
QUINT_DURATION_MULT: float = 1.5
MAX_RESIST: float = 0.75

COOLDOWNS: dict[str, float] = {"heal": 15.0, "brew": 10.0}
OVERHEAL_WARD_SECONDS: float = 10.0
OVERHEAL_WARD_CONVERSION: float = 0.50
OVERHEAL_WARD_CAP_FRAC: float = 0.50

# ---------------------------------------------------------------------------------------------------
# Aspects
# ---------------------------------------------------------------------------------------------------
HERB_ASPECTS: dict[str, dict[str, int]] = {
    "orange_milkweed": {"ember": 2, "vigor": 1},
    "desert_rosemary": {"clarity": 2, "ember": 1},
    "canyon_poppy": {"calm": 2, "umbra": 1},
    "black_eyed_susan": {"vigor": 2, "radiance": 1},
    "wild_clover": {"fortune": 2, "verdure": 1},
    "prairie_sunflower": {"radiance": 2, "vigor": 1},
    "western_sword_fern": {"verdure": 2, "thorn": 1},
    "wild_blackberry": {"vigor": 1, "thorn": 1, "verdure": 1},
    "woodland_feverfew": {"vigor": 2, "calm": 1, "clarity": 1},
    "alpine_bearberry": {"vigor": 1, "tide": 1, "thorn": 1},
    "blue_of_the_heavens": {"spark": 2, "clarity": 1},
    "extinguisher_moss": {"tide": 2, "calm": 1},
    "wild_blueberry": {"clarity": 1, "vigor": 1, "fortune": 1},
    "boreal_juniper": {"thorn": 1, "tide": 1, "radiance": 1},
    "rock_fern": {"thorn": 2, "verdure": 1},
    "common_lavender": {"calm": 2, "clarity": 1},
    "swamp_milkweed": {"tide": 1, "verdure": 1, "venom": 1},
    "water_fern": {"tide": 2, "verdure": 1},
    "deadly_nightshade": {"umbra": 2, "venom": 2},
    "western_thistle": {"thorn": 2, "spark": 1},
    "scurvy_cress": {"vigor": 1, "tide": 1, "clarity": 1},
    "trailing_violet_nightshade": {"umbra": 2, "venom": 1},
    "fern_leaf_corydalis": {"chrono": 2, "arcane": 2},
    "bitter_nightshade": {"umbra": 1, "venom": 2, "ember": 1},
    "woodland_foxglove": {"vigor": 2, "venom": 1},
    "crownwatch_sage": {"radiance": 1, "chrono": 1, "clarity": 1},
    "ashen_bloom": {"calm": 1, "ember": 1, "arcane": 1},
    "star_blighted_nightshade": {"arcane": 2, "venom": 2},
    "redcap_toadstool": {"vigor": 2, "venom": 1, "umbra": 1},
    "giant_silver_fern": {"verdure": 2, "vigor": 1, "thorn": 1},
    "bloodleaf_ginger": {"ember": 1, "vigor": 2, "thorn": 1},
    "amber_orchid": {"radiance": 2, "fortune": 2},
    "crimson_pitcher": {"venom": 2, "verdure": 2},
    "moonvine_blossom": {"chrono": 2, "umbra": 2, "clarity": 1},
}


@dataclass(frozen=True)
class ReagentSpec:
    """A non-herb alchemy input sold by apothecaries (or dropped by a few monsters)."""

    id: str                                # `rg_<slug>`
    name: str
    kind: str                              # "vial" | "solvent" | "catalyst" | "drop" | "sludge"
    aspects: tuple[tuple[str, int], ...] = ()
    solvent_tier: int = 1                  # solvents only: 2 = Tincture, 3 = Elixir
    price_copper: int = 10
    vendor: bool = True                    # sold by the apothecary
    rgb: tuple[int, int, int] = (200, 200, 200)
    lore: str = ""


REAGENT_CATALOG: tuple[ReagentSpec, ...] = (
    ReagentSpec(VIAL_ID, "Empty Vial", "vial", price_copper=12, rgb=(206, 226, 240),
                lore="A corked glass vial. Every potion you brew uses one, drawn from your pack automatically."),
    ReagentSpec("rg_spring_water", "Spring Water", "solvent", solvent_tier=2, price_copper=18, rgb=(150, 205, 245),
                lore="Cold, clean mountain water. Brew with it to turn a Draught into a longer-lasting Tincture."),
    ReagentSpec("rg_distilled_spirit", "Distilled Spirit", "solvent", solvent_tier=3, price_copper=60, rgb=(236, 224, 176),
                lore="A fiery, twice-distilled spirit that carries a potion's virtue for ages: the Elixir solvent."),
    ReagentSpec("rg_honeycomb", "Honeycomb", "catalyst", (("vigor", 2),), price_copper=24, rgb=(244, 196, 60),
                lore="Golden wild honeycomb, pure vigor with nothing stray in it."),
    ReagentSpec("rg_copper_filings", "Copper Filings", "catalyst", (("spark", 2),), price_copper=30, rgb=(214, 128, 76),
                lore="Bright filings that crackle faintly when stirred."),
    ReagentSpec("rg_cinnabar_dust", "Cinnabar Dust", "catalyst", (("ember", 2),), price_copper=34, rgb=(210, 62, 52),
                lore="Blood-red mineral dust, warm to the touch."),
    ReagentSpec("rg_brine_salt", "Brine Salt", "catalyst", (("tide", 2),), price_copper=20, rgb=(214, 232, 240),
                lore="Coarse grey salt scraped from tide pools."),
    ReagentSpec("rg_silver_filings", "Silver Filings", "catalyst", (("radiance", 2),), price_copper=56, rgb=(226, 232, 244),
                lore="Silver shavings that glow softly at dawn."),
    ReagentSpec("rg_moonstone_dust", "Moonstone Dust", "catalyst", (("arcane", 2),), price_copper=70, rgb=(190, 170, 240),
                lore="Pale powder from ground moonstone; it hums if you hold it near a staff."),
    ReagentSpec("rg_verdigris_powder", "Verdigris Powder", "catalyst", (("verdure", 2),), price_copper=26, rgb=(96, 190, 150),
                lore="Green crust scraped from old copper roofs, still strangely alive."),
    ReagentSpec("rg_amber_resin", "Amber Resin", "catalyst", (("chrono", 1), ("verdure", 1)), price_copper=90, rgb=(236, 164, 40),
                lore="Fossil resin with a motionless leaf inside. Time moves slowly in it."),
    ReagentSpec("rg_spider_venom", "Spider Venom Sac", "drop", (("venom", 2),), price_copper=40, vendor=False, rgb=(120, 200, 80),
                lore="A swollen gland harvested from a giant spider."),
    ReagentSpec("rg_ectoplasm", "Ectoplasm Wisp", "drop", (("umbra", 1), ("chrono", 1)), price_copper=64, vendor=False, rgb=(170, 220, 210),
                lore="A cold, clinging wisp left behind by the restless dead."),
    ReagentSpec("rg_dweller_ichor", "Dweller Ichor", "drop", (("umbra", 2), ("venom", 1), ("arcane", 1)), price_copper=140, vendor=False, rgb=(86, 40, 120),
                lore="Black ichor from the end-game horrors of the Crownwatch Catacombs."),
    ReagentSpec("rg_wyrd_dust", "Wyrdstone Dust", "catalyst", (("arcane", 2), ("venom", 1)), price_copper=52, vendor=False, rgb=(126, 238, 96),
                lore="Glowing green powder scraped from Cinderstead's comet spire; sold exclusively by the Outskirts apothecary."),
    ReagentSpec("rg_fen_dew", "Fen-Dew", "catalyst", (("tide", 1), ("calm", 1)), price_copper=38, vendor=False, rgb=(150, 226, 196),
                lore="Cold dew skimmed from fen lily pads at dawn; sold only by Bog-Witch Maren."),
    # Magic essences: recovered only by disenchanting Magic-or-better gear at the Forge (never sold or dropped).
    ReagentSpec("rg_faded_mote", "Faded Mote", "catalyst", (("arcane", 2),), price_copper=24, vendor=False, rgb=(96, 178, 255),
                lore="A dim spark drawn out of a Magic item as it comes apart."),
    ReagentSpec("rg_storied_shard", "Storied Shard", "catalyst", (("arcane", 2), ("clarity", 2)), price_copper=70, vendor=False, rgb=(186, 112, 255),
                lore="A violet sliver that still remembers the deeds of the Renowned item it came from."),
    ReagentSpec("rg_hallowed_ember", "Hallowed Ember", "catalyst", (("radiance", 2), ("arcane", 2)), price_copper=180, vendor=False, rgb=(255, 204, 72),
                lore="The warm golden heart of a Sacred relic. It never quite goes out."),
    ReagentSpec(SLUDGE_ID, "Murky Sludge", "sludge", price_copper=2, vendor=False, rgb=(86, 80, 60),
                lore="What a failed brew leaves behind. Worthless, but you could throw it at something."),
)
REAGENT_BY_ID: dict[str, ReagentSpec] = {r.id: r for r in REAGENT_CATALOG}
VENDOR_REAGENT_IDS: tuple[str, ...] = tuple(r.id for r in REAGENT_CATALOG if r.vendor)


# species id -> (reagent id, drop chance): fallen venomous and restless monsters sometimes leave alchemy reagents behind.
MONSTER_REAGENT_DROPS: dict[str, tuple[str, float]] = {
    "spider": ("rg_spider_venom", 0.30), "giant_spider": ("rg_spider_venom", 0.30), "snake": ("rg_spider_venom", 0.18), "rattlesnake": ("rg_spider_venom", 0.18),
    "mushroom": ("rg_spider_venom", 0.22), "embalmed": ("rg_spider_venom", 0.22), "gravestepper": ("rg_spider_venom", 0.25),
    "ghost": ("rg_ectoplasm", 0.25), "echo_shade": ("rg_ectoplasm", 0.25), "candelabra_wraith": ("rg_ectoplasm", 0.30),
    "zombie": ("rg_ectoplasm", 0.10), "rotten": ("rg_ectoplasm", 0.15), "lich": ("rg_ectoplasm", 0.50), "revenant": ("rg_ectoplasm", 0.35), "zombie_dwarf": ("rg_ectoplasm", 0.10), "dread_skull": ("rg_ectoplasm", 0.15),
    "dweller": ("rg_dweller_ichor", 0.35),
    "wyrd_hound": ("rg_wyrd_dust", 0.25),
    "cinder_flagellant": ("rg_wyrd_dust", 0.30),
    "plague_scavenger": ("rg_wyrd_dust", 0.40),
}


def ingredient_aspects(key: str) -> dict[str, int]:
    """Aspect points per unit of a herb species id or catalyst reagent id."""
    if key in HERB_ASPECTS:
        return HERB_ASPECTS[key]
    spec = REAGENT_BY_ID.get(key)
    return dict(spec.aspects) if spec is not None else {}


def alchemy_key_from_item_id(item_id: str) -> str | None:
    """Return the herb id / catalyst reagent id behind a pack item id, or None when it is not a mix ingredient."""
    if item_id.startswith("ing_"):
        sid = item_id[len("ing_"):]
        if sid.endswith("_shiny"):
            sid = sid[: -len("_shiny")]
        return sid if sid in HERB_ASPECTS else None
    spec = REAGENT_BY_ID.get(item_id)
    if spec is not None and spec.kind in ("catalyst", "drop"):
        return spec.id
    return None


def is_shiny_herb_item(item_id: str) -> bool:
    return item_id.startswith("ing_") and item_id.endswith("_shiny") and item_id[4:-6] in HERB_ASPECTS


# ---------------------------------------------------------------------------------------------------
# Potions
# ---------------------------------------------------------------------------------------------------
_EL_RGB: dict[str, tuple[int, int, int]] = {
    "fire": (232, 92, 44), "water": (64, 148, 232), "shadow": (96, 62, 150), "lightning": (244, 224, 72),
    "holy": (252, 240, 176), "nature": (92, 204, 96), "time": (176, 136, 236), "arcane": (206, 112, 242),
}
_FAMILY_RGB: dict[str, tuple[int, int, int]] = {
    "restorative": (214, 48, 60), "resist": (80, 150, 220), "arcane": (170, 110, 240),
    "stealth": (72, 60, 110), "vigor": (232, 150, 60), "luck": (96, 214, 120),
}


@dataclass(frozen=True)
class PotionSpec:
    id: str                                     # catch-book species id (`pot_<slug>`), globally unique
    name: str
    family: str                                 # restorative | resist | arcane | stealth | vigor | luck
    reqs: tuple[tuple[str, int], ...]           # (aspect, min points) all required
    min_level: int
    rarity: str
    base_seconds: float = 0.0                   # Draught duration; 0 for instant restoratives
    tolerance: int = 2                          # stray aspect points allowed per potion in the batch
    heal_hp: int = 0
    regen_hp: int = 0                           # HP per 2 s while active
    cleanse: bool = False
    stat_deltas: tuple[tuple[str, int], ...] = ()
    resist: tuple[tuple[str, float], ...] = ()  # (element, +/- fraction of damage)
    spell_cd_mult: float = 1.0                  # <1 = faster recharge, >1 = slower
    charge_refresh_pct: float = 0.0
    spell_focus_pct: float = 0.0
    speed_mult: float = 1.0
    damage_bonus: int = 0
    invisible: bool = False
    drain_hp: int = 0                           # HP lost per 2 s while active
    shiny_bonus: float = 0.0
    color_rgb: tuple[int, int, int] = (200, 60, 60)
    lore: str = ""

    @property
    def biome(self) -> str:
        return self.family

    @property
    def cooldown_group(self) -> str:
        return "heal" if self.family == "restorative" else "brew"

    @property
    def cooldown_s(self) -> float:
        return COOLDOWNS[self.cooldown_group]

    @property
    def is_instant(self) -> bool:
        return self.base_seconds <= 0.0

    @property
    def req_total(self) -> int:
        return sum(n for _, n in self.reqs)

    def item_id(self, tier: int = 1, quintessence: bool = False) -> str:
        return f"{self.id}_{TIER_SUFFIX[tier]}{'_q' if quintessence else ''}"

    def display_name(self, tier: int = 1, quintessence: bool = False) -> str:
        base = f"{self.name} Quintessence" if quintessence else self.name
        return base if tier == 1 else f"{base} ({TIER_NAMES[tier]})"

    def recipe_hint(self) -> str:
        return " + ".join(f"{n} {ASPECT_LABEL[a]}" for a, n in self.reqs)


def _rarity_for(level: int) -> str:
    return "common" if level < 3 else "uncommon" if level < 5 else "rare" if level < 8 else "mythic"


def _p(slug: str, name: str, family: str, reqs: dict[str, int], lv: int, secs: float, rgb, lore: str, **fx) -> PotionSpec:
    for k in ("stat_deltas", "resist"):
        if k in fx and isinstance(fx[k], dict):
            fx[k] = tuple(fx[k].items())
    return PotionSpec(
        id=f"{POTION_ITEM_PREFIX}{slug}", name=name, family=family, reqs=tuple(reqs.items()), min_level=lv,
        rarity=_rarity_for(lv), base_seconds=float(secs), color_rgb=rgb, lore=lore, **fx,
    )


def _ward(slug: str, name: str, aspect: str, lv: int, lore: str, tol: int = 2) -> PotionSpec:
    el = ASPECT_ELEMENT[aspect]
    return _p(slug, name, "resist", {aspect: 2, "calm": 2}, lv, 60, _EL_RGB[el], lore, resist={el: 0.5}, tolerance=tol)


def _tradeoff(slug: str, name: str, aspect: str, hurt: str, lore: str) -> PotionSpec:
    el = ASPECT_ELEMENT[aspect]
    return _p(slug, name, "resist", {aspect: 3, "thorn": 1}, 3, 60, _EL_RGB[el], lore, resist={el: 0.6, hurt: -0.4})


POTION_CATALOG: tuple[PotionSpec, ...] = (
    # --- Restoratives (instant unless noted; shared "heal" cooldown) ---
    _p("minor_healing", "Minor Healing Draught", "restorative", {"vigor": 2}, 1, 0, _FAMILY_RGB["restorative"],
       "A thin, sweet red tonic that closes shallow cuts.", heal_hp=35),
    _p("healing_draught", "Healing Draught", "restorative", {"vigor": 4}, 2, 0, _FAMILY_RGB["restorative"],
       "A sturdy ruby draught every adventurer keeps in a belt loop.", heal_hp=52),
    _p("rejuvenating_brew", "Rejuvenating Brew", "restorative", {"vigor": 2, "verdure": 2}, 2, 30, (96, 214, 120),
       "Green and loamy; wounds knit slowly but steadily.", regen_hp=6),
    _p("sunmend_philter", "Sunmend Philter", "restorative", {"vigor": 3, "radiance": 2}, 3, 0, (255, 220, 120),
       "Sunflower-gold and warm as a hearth.", heal_hp=76),
    _p("cleansing_panacea", "Cleansing Panacea", "restorative", {"vigor": 2, "clarity": 2, "calm": 1}, 4, 0, (170, 236, 226),
       "Clears the blood of curses, poisons and dizzying hexes.", heal_hp=35, cleanse=True),
    _p("greater_healing", "Greater Healing Elixir", "restorative", {"vigor": 5, "radiance": 2}, 5, 0, (255, 80, 96),
       "A deep crimson draught that mends even grievous wounds.", heal_hp=100),
    _p("lifebloom_tonic", "Lifebloom Tonic", "restorative", {"vigor": 3, "verdure": 3}, 6, 45, (120, 232, 120),
       "Blossoms of green light unfurl in the vial.", regen_hp=11),
    # --- Wards (element 2 + calm 2: 50% resist) ---
    _ward("emberward", "Emberward Draught", "ember", 2, "Cool as river stone; flames bend around the drinker."),
    _ward("tideward", "Tideward Draught", "tide", 2, "Drinkers shrug off the crash of cold water."),
    _ward("umbraward", "Umbraward Draught", "umbra", 2, "Inky and bitter; shadows slide off."),
    _ward("sparkward", "Sparkward Draught", "spark", 2, "Prickles the tongue; lightning finds no purchase."),
    _ward("radiantward", "Radiantward Draught", "radiance", 2, "A sip of dawn that dulls holy fire."),
    _ward("verdantward", "Verdantward Draught", "verdure", 2, "Earthy and mild; thorns and spores turn aside."),
    _ward("arcaneward", "Arcaneward Draught", "arcane", 4, "Faintly violet; raw magic washes past."),
    _ward("chronoward", "Chronoward Draught", "chrono", 5, "Tastes of nothing at all, which is the point.", tol=3),
    _p("four_winds_ward", "Four-Winds Ward", "resist", {"ember": 1, "tide": 1, "spark": 1, "verdure": 1, "calm": 1}, 5, 60, (250, 250, 250),
       "A swirling potion that mutes fire, water, lightning and nature alike.",
       resist={"fire": 0.3, "water": 0.3, "lightning": 0.3, "nature": 0.3}, tolerance=3),
    # --- Trade-off wards (strong resist, matching weakness) ---
    _tradeoff("salamander_brew", "Salamander Brew", "ember", "water", "Fireproof skin, but water bites twice as hard."),
    _tradeoff("tidecaller_draught", "Tidecaller's Draught", "tide", "lightning", "Slip through water; lightning loves a wet drinker."),
    _tradeoff("stormblood_tonic", "Stormblood Tonic", "spark", "nature", "Lightning-proof, brittle against the green."),
    _tradeoff("thornbark_brew", "Thornbark Brew", "verdure", "fire", "Bark-tough against nature, kindling to flame."),
    _tradeoff("duskblood_philter", "Duskblood Philter", "umbra", "holy", "At home in the dark, scorched by the light."),
    _tradeoff("sunblood_philter", "Sunblood Philter", "radiance", "shadow", "Blessed against the light, bare to the dark."),
    # --- Arcane (magic skill and recharge) ---
    _p("clear_mind_draught", "Clear-Mind Draught", "arcane", {"clarity": 3}, 1, 90, _FAMILY_RGB["arcane"],
       "Thoughts line up like beads on a string.", stat_deltas={"magic": 3}, spell_focus_pct=0.1),
    _p("quickcast_tonic", "Quickcast Tonic", "arcane", {"clarity": 2, "spark": 2}, 3, 60, (244, 230, 90),
       "Spells snap back to the fingertips faster.", spell_cd_mult=0.75),
    _p("wellspring_draught", "Wellspring Draught", "arcane", {"tide": 2, "arcane": 1, "clarity": 1}, 3, 90, (90, 180, 240),
       "Staff charges refill in a cool rush.", charge_refresh_pct=0.4),
    _p("dreamers_draught", "Dreamer's Draught", "arcane", {"calm": 3, "arcane": 1}, 3, 90, (170, 160, 230),
       "Visions sharpen the mind but leave the feet clumsy.", stat_deltas={"magic": 4, "dexterity": -3}),
    _p("sorcerers_spirit", "Sorcerer's Spirit", "arcane", {"clarity": 2, "arcane": 2}, 4, 75, (200, 120, 250),
       "Violet and sharp; spells hit harder and return sooner.", stat_deltas={"magic": 4}, spell_cd_mult=0.85),
    _p("siphon_tonic", "Siphon Tonic", "arcane", {"arcane": 2, "umbra": 1, "calm": 1}, 4, 60, (120, 70, 170),
       "Hoard the power, fire it slowly, hit like a falling tower.", spell_focus_pct=0.4, spell_cd_mult=1.3),
    _p("glass_spark_draught", "Glass-Spark Draught", "arcane", {"spark": 2, "arcane": 2, "venom": 1}, 5, 45, (220, 220, 255),
       "Devastating spells at the price of a thinner body.", spell_focus_pct=0.5, stat_deltas={"vitality": -3}),
    _p("tempo_philter", "Tempo Philter", "arcane", {"chrono": 2, "clarity": 1}, 5, 45, _EL_RGB["time"],
       "The staff's recharge speeds up while the world seems to slow.", spell_cd_mult=0.65, charge_refresh_pct=0.27),
    _p("archmages_elixir", "Archmage's Elixir", "arcane", {"arcane": 3, "chrono": 2, "clarity": 2}, 8, 60, (255, 170, 255),
       "A brewer's masterpiece: power, haste and focus in one vial.",
       stat_deltas={"magic": 6}, spell_cd_mult=0.7, spell_focus_pct=0.3, charge_refresh_pct=0.2),
    # --- Stealth ---
    _p("hush_draught", "Hush Draught", "stealth", {"umbra": 2, "fortune": 1, "calm": 1}, 3, 30, _FAMILY_RGB["stealth"],
       "Quiet as a held breath. Attacking or casting breaks the veil.", invisible=True),
    _p("nightshade_cloak", "Nightshade Cloak", "stealth", {"umbra": 2, "venom": 2}, 5, 20, (60, 30, 90),
       "Deep invisibility, but the poison gnaws at you while it lasts.", invisible=True, drain_hp=3),
    _p("wraiths_veil", "Wraith's Veil", "stealth", {"umbra": 3, "chrono": 2, "calm": 1}, 8, 60, (190, 220, 230),
       "The drinker slips between moments. Few notice.", invisible=True),
    # --- Vigor and movement ---
    _p("hares_draught", "Hare's Draught", "vigor", {"spark": 1, "vigor": 2}, 1, 60, (244, 200, 120),
       "Light feet and a quick step.", speed_mult=1.1, stat_deltas={"dexterity": 3}),
    _p("oxs_tonic", "Ox's Tonic", "vigor", {"vigor": 2, "thorn": 2}, 2, 90, (200, 130, 70),
       "Thick, brown and filling.", stat_deltas={"vitality": 5, "strength": 2}),
    _p("bears_might", "Bear's Might", "vigor", {"thorn": 2, "ember": 1, "vigor": 1}, 3, 75, (190, 100, 56),
       "Hits land harder and fall heavier.", stat_deltas={"strength": 4}, damage_bonus=2),
    _p("ironbark_brew", "Ironbark Brew", "vigor", {"verdure": 2, "thorn": 2}, 4, 90, (120, 90, 56),
       "Tough as bark, stiff as bark.", stat_deltas={"vitality": 6, "dexterity": -2}),
    _p("berserkers_brew", "Berserker's Brew", "vigor", {"ember": 2, "thorn": 2, "venom": 1}, 5, 45, (210, 40, 40),
       "Rage in a bottle: more damage, less sense, less hide.", stat_deltas={"strength": 6, "vitality": -4}, damage_bonus=3),
    _p("windstep_draught", "Windstep Draught", "vigor", {"chrono": 2, "spark": 1, "vigor": 1}, 6, 30, (190, 240, 250),
       "The ground streaks past.", speed_mult=1.15, stat_deltas={"dexterity": 5}),
    # --- Luck (gathering shiny chance) ---
    _p("foragers_tonic", "Forager's Tonic", "luck", {"fortune": 1, "verdure": 1, "clarity": 1}, 1, 120, _FAMILY_RGB["luck"],
       "Your eye catches the glint of rare things.", shiny_bonus=0.04),
    _p("fortune_draught", "Fortune's Draught", "luck", {"fortune": 3}, 2, 120, (120, 232, 140),
       "Four-leaf green. Rare finds come easier.", shiny_bonus=0.08),
    _p("cloverleaf_elixir", "Cloverleaf Elixir", "luck", {"fortune": 2, "radiance": 1, "clarity": 1}, 5, 90, (150, 250, 170),
       "The world conspires, gently, in your favor.", shiny_bonus=0.14),
    # --- Crafting Catalyst (feeds Forgecraft gem faceting) ---
    _p("lapidary_flux", "Lapidary Flux", "arcane", {"clarity": 2, "ember": 1, "radiance": 1}, 2, 60, (132, 234, 242),
       "Clear alchemical binding solvent used at the Forge to facet socketable gemstones.", spell_focus_pct=0.05),
    # --- Lantern Fen Regional Brews (sold by Bog-Witch Maren & brewable with fen herbs) ---
    _p("redcap_broth", "Redcap Broth", "restorative", {"vigor": 2, "tide": 1, "calm": 1}, 2, 45, (196, 60, 52),
       "Maren's steaming toadstool broth: thick, earthy and faintly numbing, it knits wounds slowly but surely.",
       regen_hp=8),
    # --- Cinderstead Regional Brews (sold exclusively by Apothecary Morwen Grim & brewable with crater herbs) ---
    _p("wyrd_tincture", "Wyrd-Tincture", "arcane", {"arcane": 2, "venom": 2, "ember": 1}, 4, 60, (112, 242, 92),
       "Volatile green comet-brew distilled in Cinderstead; sharpens magic and strikes at a small cost to vitality.",
       stat_deltas={"magic": 5, "vitality": -2}, spell_focus_pct=0.25, damage_bonus=2),
    _p("ash_salve", "Ash-Salve", "heal", {"calm": 2, "ember": 1, "verdure": 1}, 3, 90, (156, 178, 148),
       "Cool grey poultice mixed with Cinderstead crater ash; mends wounds and wards off fire and shadow.",
       heal_hp=10, resist={"fire": 0.25, "shadow": 0.25}),
    _p("comet_elixir", "Comet-Dust Tonic", "vigor", {"arcane": 2, "spark": 1, "vigor": 2}, 5, 75, (162, 255, 128),
       "Fizzy emerald tonic steeped in starfall grit; quickens the stride and hastens spell recovery.",
       speed_mult=1.08, spell_cd_mult=0.80, charge_refresh_pct=0.17),
)
POTION_BY_ID: dict[str, PotionSpec] = {p.id: p for p in POTION_CATALOG}


def parse_potion_item_id(item_id: str) -> tuple[PotionSpec, int, bool] | None:
    """`pot_<slug>_<d|t|e>[_q]` -> (spec, tier, quintessence); None when it is not a brewed potion id."""
    if not item_id.startswith(POTION_ITEM_PREFIX):
        return None
    body = item_id
    quint = body.endswith("_q")
    if quint:
        body = body[:-2]
    base, _, suf = body.rpartition("_")
    tier = next((t for t, s in TIER_SUFFIX.items() if s == suf), 0)
    spec = POTION_BY_ID.get(base)
    if spec is None or not tier:
        return None
    return spec, tier, quint


def potion_power_mult(tier: int, quintessence: bool) -> float:
    return TIER_POWER_MULT[tier] * (QUINT_POWER_MULT if quintessence else 1.0)


def potion_duration(spec: PotionSpec, tier: int, quintessence: bool) -> float:
    if spec.is_instant:
        return 0.0
    return spec.base_seconds * TIER_DURATION_MULT[tier] * (QUINT_DURATION_MULT if quintessence else 1.0)


def potion_heal(spec: PotionSpec, tier: int, quintessence: bool) -> int:
    return int(round(spec.heal_hp * potion_power_mult(tier, quintessence)))


def apply_restorative_heal(
    current_hp: int,
    max_hp: int,
    heal_amt: int,
    *,
    tier: int = 1,
    quintessence: bool = False,
    potion_name: str = "Elixir Ward",
    color_rgb: tuple[int, int, int] = (255, 190, 120),
    player_effects=None,
) -> tuple[int, int, int]:
    """Heal up to `max_hp`, converting excess Tier 3 / Quintessence healing into a 10s temporary ward.

    Returns `(new_hp, gained_hp, ward_hp_granted)`.
    """
    from core.player_effects import ActiveSpellEffect

    cap_hp = max(1, int(max_hp))
    cur = max(0, min(cap_hp, int(current_hp)))
    raw = max(0, int(heal_amt))
    new_hp = min(cap_hp, cur + raw)
    gained = new_hp - cur
    excess = max(0, (cur + raw) - cap_hp)
    ward_hp = 0
    if excess > 0 and (int(tier) >= 3 or bool(quintessence)):
        ward_cap = max(1, int(round(cap_hp * OVERHEAL_WARD_CAP_FRAC)))
        ward_hp = min(ward_cap, int(round(excess * OVERHEAL_WARD_CONVERSION)))
        if ward_hp > 0 and player_effects is not None and hasattr(player_effects, "apply_potion"):
            player_effects.apply_potion(
                ActiveSpellEffect(
                    spell_id="potion_overheal_ward",
                    name=f"{potion_name} Ward",
                    effect_type="buff",
                    remaining_s=OVERHEAL_WARD_SECONDS,
                    duration_s=OVERHEAL_WARD_SECONDS,
                    dispellable=True,
                    is_debuff=False,
                    color_rgb=color_rgb,
                    core_rgb=tuple(min(255, c + 70) for c in color_rgb),
                    icon_style="blue_cross",
                    is_potion=True,
                    stack_group="overheal_ward",
                    ward_shield_hp=ward_hp,
                    caster_name="Potion",
                )
            )
    return new_hp, gained, ward_hp


def potion_value_copper(spec: PotionSpec, tier: int, quintessence: bool) -> int:
    base = {"common": 30, "uncommon": 70, "rare": 160, "mythic": 400}[spec.rarity]
    return int(base * {1: 1.0, 2: 1.6, 3: 2.6}[tier] * (4 if quintessence else 1))


# Shops will not pay for a potion what would turn its shop-bought ingredients into a profit: expected copper to
# brew one (vial and solvent included) for every recipe and tier that could. `tools/qa/audit_money.py` checks it.
_SHOP_BREW_COST: dict[str, dict[int, int]] = {
    "pot_ash_salve": {3: 539},
    "pot_comet_elixir": {1: 296, 2: 346, 3: 460},
    "pot_four_winds_ward": {1: 268, 2: 318, 3: 434},
    "pot_glass_spark_draught": {1: 271, 2: 321, 3: 436},
    "pot_greater_healing": {1: 352, 2: 402, 3: 517},
    "pot_lifebloom_tonic": {1: 240, 2: 290, 3: 405},
    "pot_minor_healing": {2: 149},
    "pot_sunmend_philter": {3: 484},
    "pot_windstep_draught": {2: 654, 3: 768},
    "pot_wyrd_tincture": {3: 555},
}


def potion_sell_cap(item_id: str) -> int | None:
    """Most a vendor pays for the potion `item_id`, or None when it needs no cap. Quintessence keeps a premium:
    at the best shop-reagent odds (half fine, half plain) the two caps average out to the brewing cost."""
    quintessence = item_id.endswith("_q")
    stem = item_id[:-2] if quintessence else item_id
    for tier, suffix in TIER_SUFFIX.items():
        if stem.endswith(f"_{suffix}"):
            cost = _SHOP_BREW_COST.get(stem[:-len(suffix) - 1], {}).get(tier)
            return None if cost is None else int(cost * (1.2 if quintessence else 0.8))
    return None


def potion_resists(spec: PotionSpec, tier: int, quintessence: bool) -> dict[str, float]:
    """Element -> signed damage fraction (+ = resists, - = takes extra) after tier/quintessence scaling.

    Only the beneficial side scales with power; the drawback stays fixed so stronger brews are strictly better.
    """
    mult = potion_power_mult(tier, quintessence)
    out: dict[str, float] = {}
    for el, frac in spec.resist:
        out[el] = min(MAX_RESIST, frac * mult) if frac > 0 else frac
    return out


def make_effect(spec: PotionSpec, tier: int = 1, quintessence: bool = False):
    """Build the `ActiveSpellEffect` a drunk potion applies (None for purely instant potions)."""
    from core.player_effects import ActiveSpellEffect

    dur = potion_duration(spec, tier, quintessence)
    if dur <= 0.0:
        return None
    mult = potion_power_mult(tier, quintessence)
    stats = {k: (int(round(v * mult)) if v > 0 else v) for k, v in spec.stat_deltas}
    speed = 1.0 + (spec.speed_mult - 1.0) * mult if spec.speed_mult != 1.0 else 1.0
    cd = 1.0 - (1.0 - spec.spell_cd_mult) * mult if spec.spell_cd_mult < 1.0 else spec.spell_cd_mult
    cd = max(0.4, cd)
    return ActiveSpellEffect(
        spell_id=f"potion_{spec.id[len(POTION_ITEM_PREFIX):]}",
        name=spec.display_name(tier, quintessence),
        effect_type="regen" if spec.regen_hp else "buff",
        remaining_s=dur,
        duration_s=dur,
        dispellable=True,
        is_debuff=False,
        damage_bonus=int(round(spec.damage_bonus * mult)),
        speed_multiplier=speed,
        regen_tick_hp=int(round(spec.regen_hp * mult)),
        regen_tick_interval=2.0,
        color_rgb=spec.color_rgb,
        core_rgb=tuple(min(255, c + 70) for c in spec.color_rgb),
        icon_style="green_cross" if spec.regen_hp else ("blue_cross" if spec.family in ("arcane", "resist") else "red_orb"),
        is_potion=True,
        stack_group=spec.family if spec.family != "restorative" else "regen",
        stat_deltas=stats,
        resist_mods=potion_resists(spec, tier, quintessence),
        spell_cd_mult=cd,
        charge_refresh_pct=spec.charge_refresh_pct * mult,
        spell_focus_pct=spec.spell_focus_pct * mult,
        invisible=spec.invisible,
        drain_hp=spec.drain_hp,
        shiny_bonus=spec.shiny_bonus * mult,
        caster_name="Potion",
    )


# ---------------------------------------------------------------------------------------------------
# Matching and brewing
# ---------------------------------------------------------------------------------------------------
def aspect_pool(contents: dict[str, int]) -> dict[str, int]:
    """Sum aspect points for `{herb id | catalyst id: count}`."""
    pool: dict[str, int] = {}
    for key, n in contents.items():
        n = int(n)
        if n <= 0:
            continue
        for a, pts in ingredient_aspects(key).items():
            pool[a] = pool.get(a, 0) + pts * n
    return pool


def _contamination(pool: dict[str, int], spec: PotionSpec) -> int:
    wanted = {a for a, _ in spec.reqs}
    return sum(p for a, p in pool.items() if a not in wanted)


def match_potion(contents: dict[str, int]) -> tuple[PotionSpec, int, int] | None:
    """Pick the most specific recipe the mix satisfies: returns `(spec, max_batch, contamination)` or None.

    A recipe needs every required aspect met `k` times over, with stray aspects <= `tolerance * k`.
    Ties go to the lower contamination, then the larger batch.
    """
    pool = aspect_pool(contents)
    if not pool:
        return None
    best: tuple[tuple[int, int, int], PotionSpec, int, int] | None = None
    for spec in POTION_CATALOG:
        contam = _contamination(pool, spec)
        k = 0
        for cand in range(MAX_BATCH, 0, -1):
            if all(pool.get(a, 0) >= n * cand for a, n in spec.reqs) and contam <= spec.tolerance * cand:
                k = cand
                break
        if k <= 0:
            continue
        key = (spec.req_total, -contam, k)
        if best is None or key > best[0]:
            best = (key, spec, k, contam)
    if best is None:
        return None
    return best[1], best[2], best[3]


def brew_success_chance(level: int, spec: PotionSpec, contamination_per_potion: float = 0.0) -> float:
    base = 0.70 + 0.04 * (int(level) - spec.min_level) - 0.02 * max(0.0, contamination_per_potion)
    return max(0.45, min(0.97, base))


def quintessence_chance(level: int, spec: PotionSpec, shiny_herb: bool = False) -> float:
    """Skill-scaled shiny-equivalent chance: 0 below the potion's level; a shiny herb in the mix adds +35%."""
    if int(level) < spec.min_level:
        return 0.0
    base = min(0.5, 0.04 * (int(level) - spec.min_level + 1))
    return min(0.9, base + (0.35 if shiny_herb else 0.0))


def solvent_tier_of(solvent_id: str | None) -> int:
    spec = REAGENT_BY_ID.get(solvent_id or "")
    return spec.solvent_tier if spec is not None and spec.kind == "solvent" else 1


@dataclass
class BrewResult:
    spec: PotionSpec | None              # None => unrecognised mix (ruined)
    tier: int = 1
    portions: int = 0
    normal: int = 0
    quintessence: int = 0
    failed: int = 0
    xp_gained: int = 0
    leveled_up: bool = False
    new_level: int = 1
    is_new_recipe: bool = False
    no_vials: bool = False
    contamination: int = 0
    produced: list[tuple[str, int]] = field(default_factory=list)   # (item id, quantity)

    @property
    def succeeded(self) -> int:
        return self.normal + self.quintessence


def brew(
    profile: PlayerProfile,
    contents: dict[str, int],
    solvent_id: str | None = None,
    solvent_qty: int = 0,
    vials: int = 0,
    shiny_herb: bool = False,
    rng: random.Random | None = None,
    quint_bonus: float = 0.0,
) -> BrewResult:
    """Resolve a brew. The caller consumes the placed ingredients, `portions` vials and solvent units, and grants `produced`."""
    r = rng or random
    prof = profile.get_profession("alchemy")
    tier = solvent_tier_of(solvent_id)
    matched = match_potion(contents)
    if matched is None:
        xp = 3
        leveled = prof.add_xp(xp)
        return BrewResult(spec=None, portions=1, failed=1, xp_gained=xp, leveled_up=leveled, new_level=prof.level,
                          produced=[(SLUDGE_ID, 1)])
    spec, kmax, contam = matched
    k = min(kmax, int(vials))
    if tier > 1:
        k = min(k, int(solvent_qty))
    if int(vials) <= 0:
        return BrewResult(spec=spec, tier=tier, no_vials=True, new_level=prof.level, contamination=contam)
    k = max(1, k)
    lv = prof.level
    res = BrewResult(spec=spec, tier=tier, portions=k, contamination=contam)
    s_chance = brew_success_chance(lv, spec, contam / k)
    q_chance = min(0.95, quintessence_chance(lv, spec, shiny_herb) + (max(0.0, quint_bonus) if lv >= spec.min_level else 0.0))
    base_xp = RARITY_XP.get(spec.rarity, 12) + 4 * (tier - 1)
    rec = profile.get_record(spec.id)
    xp = 0
    for _ in range(k):
        if r.random() >= s_chance:
            res.failed += 1
            xp += 4
            continue
        is_q = r.random() < q_chance
        potency = round(100.0 * potion_power_mult(tier, is_q), 1)
        new, _pb = rec.record_catch(potency, is_q, "campfire")
        if new:
            res.is_new_recipe = True
            xp += 10
        if is_q:
            res.quintessence += 1
            xp += base_xp + base_xp // 2
        else:
            res.normal += 1
            xp += base_xp
    if res.normal:
        res.produced.append((spec.item_id(tier, False), res.normal))
    if res.quintessence:
        res.produced.append((spec.item_id(tier, True), res.quintessence))
    if res.failed:
        res.produced.append((SLUDGE_ID, res.failed))
    res.xp_gained = xp
    res.leveled_up = prof.add_xp(xp)
    res.new_level = prof.level
    return res


def sample_alchemy_rumor(rng: random.Random | None = None) -> str:
    """A passing tip an explorer or townsperson might share: which herb is rich in an aspect a potion wants."""
    r = rng or random
    spec = r.choice(POTION_CATALOG)
    aspect = r.choice([a for a, _ in spec.reqs])
    herbs = sorted((h for h, asp in HERB_ASPECTS.items() if aspect in asp), key=lambda h: -HERB_ASPECTS[h][aspect])
    if not herbs:
        return f"a {spec.name} wants {spec.recipe_hint()}"
    herb = HERB_BY_ID[r.choice(herbs[:3])]
    return f"{herb.name} is rich in {ASPECT_LABEL[aspect]}, which a {spec.name} wants"


def _validate_catalog() -> None:
    ids: set[str] = set()
    for p in POTION_CATALOG:
        if p.id in ids:
            raise ValueError(f"duplicate potion id {p.id}")
        ids.add(p.id)
        if p.rarity not in RARITY_ORDER:
            raise ValueError(p.rarity)
        for a, _ in p.reqs:
            if a not in ASPECTS:
                raise ValueError(f"{p.id}: unknown aspect {a}")
    for hid in HERB_ASPECTS:
        if hid not in HERB_BY_ID:
            raise ValueError(f"aspect table names unknown herb {hid}")


_validate_catalog()
