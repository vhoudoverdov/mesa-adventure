"""Bestiary Cards catalog: one Style C2 Tavern Woodblock card per monster species (100 total).

Pure-Python, zero Ursina/Panda3D imports. Every species in `assets.monsters.MONSTER_TYPES`
(excluding the interactive `loot_chest` container) has a deterministic `CardSpec` with:
  - Power (1..9) scaled from the monster's real progression tier (`core.leveling`)
  - Element (`core.elements.Element`) aligned with its affinities / signature attacks
  - Trade value in copper (`base_value_copper`), with Holographic editions worth `12x`
  - Drop rate and ultra-rare Holographic chance (`HOLO_CHANCE = 0.004`, i.e. 1 in 250)
"""
from __future__ import annotations

from dataclasses import dataclass
import random

from core.elements import Element

HOLO_VALUE_MULTIPLIER: int = 25
HOLO_CHANCE: float = 0.004  # 1 in 250 card drops (~15-35x rarer than profession shinies)
EXPLORER_HOLO_CHANCE: float = 0.012  # 1.2% per card explorers restock (`core/explorer_cards.py`) or a master duelist holds

# Monster drops are rare treasures rather than a grindable faucet; trading & tavern matches are the primary avenue.
RARITY_BASE_DROP_CHANCE: dict[str, float] = {
    "common": 0.015,
    "uncommon": 0.022,
    "rare": 0.035,
    "mythic": 0.080,
}

# Live CardMarket multiplier hook (installed by main.py from EmergenceManager.card_market)
_CARD_MARKET_PROVIDER = None


def set_card_market_provider(fn) -> None:
    global _CARD_MARKET_PROVIDER
    _CARD_MARKET_PROVIDER = fn


def card_market_multiplier(species_id: str, holo: bool = False) -> float:
    if _CARD_MARKET_PROVIDER is None:
        return 1.0
    try:
        return max(0.25, float(_CARD_MARKET_PROVIDER(species_id, bool(holo))))
    except Exception:
        return 1.0


# Trade feedback hook (`CardMarket.note_card_trade`), so player trades and prizes move the prices they are quoted.
_CARD_TRADE_LISTENER = None


def set_card_trade_listener(fn) -> None:
    global _CARD_TRADE_LISTENER
    _CARD_TRADE_LISTENER = fn


def note_card_trade(species_id: str, *, sold_by_player: bool, quantity: int = 1) -> None:
    if _CARD_TRADE_LISTENER is not None:
        _CARD_TRADE_LISTENER(species_id, sold_by_player=sold_by_player, quantity=quantity)


# Element badge enamel colors (used by ui/card_art.py and UI tooltips)
ELEMENT_BADGE_RGB: dict[Element, tuple[int, int, int]] = {
    Element.FIRE: (217, 72, 15),
    Element.WATER: (29, 114, 184),
    Element.SHADOW: (126, 34, 206),
    Element.LIGHTNING: (202, 138, 4),
    Element.HOLY: (212, 160, 23),
    Element.NATURE: (46, 125, 50),
    Element.TIME: (67, 56, 202),
    Element.ARCANE: (13, 148, 136),
    Element.FROST: (14, 165, 233),
    Element.EARTH: (133, 77, 14),
}


@dataclass(frozen=True)
class CardSpec:
    """Immutable specification for a single monster's Bestiary Card."""

    species_id: str
    name: str
    short_name: str
    family: str
    element: Element
    power: int  # 1..9
    rarity: str  # "common" | "uncommon" | "rare" | "mythic"
    base_value_copper: int
    region_hint: str

    @property
    def holo_value_copper(self) -> int:
        return self.base_value_copper * HOLO_VALUE_MULTIPLIER


# Curated per-species (element, power, rarity, base_value_copper, short_name, region_hint).
# Kept explicit so every single card's identity, balance tier, and trade value is crystal-clear.
_SPECIES_DATA: dict[str, tuple[Element, int, str, int, str, str]] = {
    # --- Undead (17 + 4 Undead Tomb Bosses) -----------------------------------
    "skeleton": (Element.SHADOW, 3, "common", 60, "Skeleton", "Ancient Ruins"),
    "zombie": (Element.SHADOW, 3, "common", 65, "Zombie", "Graveyards"),
    "mummy": (Element.EARTH, 3, "common", 70, "Mummy", "Desert Tombs"),
    "ghost": (Element.SHADOW, 3, "common", 75, "Ghost", "Gallowmere"),
    "mage": (Element.ARCANE, 4, "uncommon", 95, "Tomb Mage", "Ancient Tombs"),
    "lich": (Element.SHADOW, 5, "uncommon", 240, "Lich", "Deep Crypts"),
    "undead_cleric": (Element.SHADOW, 5, "uncommon", 250, "Und. Cleric", "Desecrated Fane"),
    "zombie_dwarf": (Element.EARTH, 4, "uncommon", 110, "Zmb. Dwarf", "Sunken Mines"),
    "drowned_deckhand": (Element.WATER, 5, "uncommon", 230, "Deckhand", "Flooded Grotto"),
    "candelabra_wraith": (Element.FIRE, 5, "uncommon", 260, "Cand. Wraith", "Candle Crypts"),
    "dread_skull": (Element.SHADOW, 6, "rare", 380, "Dread Skull", "Ossuary"),
    "rotten": (Element.NATURE, 6, "rare", 410, "Rotten", "Cursed Ward"),
    "revenant": (Element.SHADOW, 6, "rare", 440, "Revenant", "Cursed Ward"),
    "gravestepper": (Element.NATURE, 7, "rare", 950, "Gravestepper", "Catacombs"),
    "embalmed": (Element.SHADOW, 7, "rare", 980, "Embalmed", "Catacombs"),
    "dweller": (Element.SHADOW, 8, "rare", 1450, "Dweller", "Deep Catacombs"),
    # Undead Tomb Bosses
    "sun_pharaoh": (Element.FIRE, 8, "mythic", 2600, "Sun Pharaoh", "Sun Tomb Boss"),
    "drowned_captain": (Element.WATER, 8, "mythic", 2800, "Drwn. Capt.", "Grotto Boss"),
    "drowned_abbot": (Element.SHADOW, 9, "mythic", 3400, "Drwn. Abbot", "Bell-Shrine Boss"),
    "last_dweller": (Element.SHADOW, 9, "mythic", 4000, "Last Dweller", "Catacombs Boss"),

    # --- Fiends (10) ----------------------------------------------------------
    "soot_imp": (Element.FIRE, 2, "common", 35, "Soot Imp", "Dark Forest"),
    "brimstone_imp": (Element.FIRE, 4, "uncommon", 120, "Brim. Imp", "Dark Forest"),
    "sconce_crawler": (Element.FIRE, 4, "uncommon", 115, "Sconce Crwl.", "Ruined Keeps"),
    "machine_elf": (Element.LIGHTNING, 4, "uncommon", 130, "Machine Elf", "Astral Rifts"),
    "echo_shade": (Element.TIME, 4, "uncommon", 130, "Echo Shade", "Astral Rifts"),
    "cobalt_demon": (Element.ARCANE, 6, "rare", 420, "Cobalt Demon", "Cinderstead"),
    "seer": (Element.ARCANE, 5, "uncommon", 270, "Seer", "Astral Sanctum"),
    "overseer": (Element.ARCANE, 6, "rare", 450, "Overseer", "Astral Sanctum"),
    "tesseract": (Element.TIME, 7, "rare", 920, "Tesseract", "Astral Sanctum"),
    "arch_tesseract": (Element.TIME, 9, "mythic", 3200, "Arch-Tess.", "Sanctum Boss"),

    # --- Oozes & Aquatic (8) --------------------------------------------------
    "ink_blot": (Element.SHADOW, 3, "common", 70, "Ink Blot", "Library Cellars"),
    "ozone": (Element.LIGHTNING, 4, "uncommon", 105, "Ozone", "Storm Ridges"),
    "seaweed": (Element.NATURE, 4, "uncommon", 110, "Seaweed", "Coastal Shoals"),
    "magma": (Element.FIRE, 5, "uncommon", 255, "Magma", "Cinder Caverns"),
    "quicksilver": (Element.ARCANE, 6, "rare", 430, "Quicksilver", "Deep Forge"),
    "cosmic_tear": (Element.TIME, 7, "rare", 880, "Cosmic Tear", "Astral Rifts"),
    "ectoplasm": (Element.ARCANE, 7, "rare", 1050, "Ectoplasm", "Catacombs"),
    "barnacled_hulk": (Element.WATER, 7, "rare", 900, "Barn. Hulk", "Sunken Shoals"),

    # --- Beasts & Beast Bosses (21) -------------------------------------------
    "mushroom": (Element.NATURE, 2, "common", 32, "Mushroom", "Mushroom Hollow"),
    "goblin": (Element.EARTH, 3, "common", 58, "Goblin", "Border Woods"),
    "badger": (Element.EARTH, 3, "common", 62, "Badger", "Golden Prairie"),
    "hedgehog": (Element.EARTH, 3, "common", 68, "Hedgehog", "Woodland Trails"),
    "red_salamander": (Element.FIRE, 3, "common", 75, "Salamander", "Ember Crags"),
    "snow_wolf": (Element.FROST, 4, "uncommon", 100, "Snow Wolf", "Boreal Taiga"),
    "brown_horse": (Element.EARTH, 4, "uncommon", 95, "Wild Horse", "Golden Prairie"),
    "wyrd_hound": (Element.ARCANE, 5, "uncommon", 240, "Wyrd-Hound", "Cinderstead"),
    "bear": (Element.EARTH, 5, "uncommon", 230, "Bear", "Timberlands"),
    "orc": (Element.EARTH, 5, "uncommon", 260, "Orc", "Badlands"),
    "brown_bear": (Element.EARTH, 6, "rare", 360, "Brown Bear", "Deep Woods"),
    "chapel_guardian": (Element.HOLY, 6, "rare", 440, "Chapel Grd.", "Desecrated Fane"),
    "yeti": (Element.FROST, 7, "rare", 860, "Yeti Stalker", "Boreal Peaks"),
    "yeti_patriarch": (Element.FROST, 9, "mythic", 3600, "Yeti Patr.", "World Boss"),
    "shattered_sentinel": (Element.EARTH, 8, "mythic", 2700, "Shatt. Sent.", "Keep Boss"),
    "profaned_seraph": (Element.HOLY, 8, "mythic", 2900, "Prof. Seraph", "Fane Boss"),
    # Far Shore Savannah Beasts
    "scavenger": (Element.EARTH, 7, "rare", 1100, "Scavenger", "Far Shore"),
    "ember_cobra": (Element.FIRE, 7, "rare", 1250, "Ember Cobra", "Ember Savannah"),
    "grass_python": (Element.NATURE, 7, "rare", 1250, "Grass Python", "Ember Savannah"),
    "ironhorn": (Element.EARTH, 8, "rare", 1500, "Ironhorn", "Ember Savannah"),
    "green_dragon": (Element.FIRE, 8, "rare", 1600, "Grn. Dragon", "Ember Savannah"),
    # Far Shore Primeval Jungle Dinosaurs
    "raptor": (Element.NATURE, 7, "rare", 1350, "Jungle Raptor", "Primeval Jungle"),
    "spitter": (Element.NATURE, 8, "rare", 1500, "Frill. Spitter", "Primeval Jungle"),
    "thornback": (Element.EARTH, 8, "rare", 1650, "Thornback", "Primeval Jungle"),
    "tyrant_rex": (Element.EARTH, 9, "mythic", 2800, "Tyrant Rex", "Primeval Jungle"),
    # Far Shore Drowning Flats
    "mud_crayfish": (Element.EARTH, 6, "rare", 1200, "Mud Crayfish", "Drowning Flats"),
    "trapjaw_worm": (Element.NATURE, 7, "rare", 1400, "Trapjaw Worm", "Drowning Flats"),
    "reef_lobster": (Element.WATER, 8, "rare", 1550, "Reef Lobster", "Drowning Flats"),
    "sea_scorpion": (Element.WATER, 8, "rare", 1700, "Sea Scorpion", "Drowning Flats"),
    "tidemother": (Element.WATER, 9, "mythic", 3000, "Tidemother", "Drowning Flats"),

    # --- Humanoids, Constructs & Mercenaries (25) -----------------------------
    "pirate": (Element.WATER, 4, "uncommon", 115, "Pirate", "Salt Coast"),
    "acolyte": (Element.HOLY, 4, "uncommon", 110, "Acolyte", "Chapel Grounds"),
    "dwarven_miner": (Element.EARTH, 4, "uncommon", 120, "Dwarf Miner", "Deep Mines"),
    "forestman": (Element.NATURE, 5, "uncommon", 225, "Forestman", "Greenwood"),
    "runeforge_sentinel": (Element.LIGHTNING, 6, "rare", 420, "Runeforge", "Deepforge"),
    "censer_bearer": (Element.HOLY, 5, "uncommon", 265, "Censer-Br.", "Desecrated Fane"),
    "cinder_flagellant": (Element.FIRE, 5, "uncommon", 260, "Flagellant", "Cinderstead"),
    "hierophant": (Element.HOLY, 6, "rare", 390, "Hierophant", "Desecrated Fane"),
    "sea_hag": (Element.WATER, 5, "uncommon", 270, "Sea Hag", "Tide Caves"),
    "cultist": (Element.SHADOW, 6, "rare", 380, "Cultist", "Cinderstead"),
    "keep_sapper": (Element.FIRE, 5, "uncommon", 250, "Gob. Sapper", "Ruined Keep"),
    "plague_scavenger": (Element.NATURE, 6, "rare", 370, "Plague Scav.", "Cinderstead"),
    "crownwatch_guard": (Element.HOLY, 6, "rare", 380, "Crownwatch", "Crownwatch"),
    "banner_shaman": (Element.LIGHTNING, 6, "rare", 410, "Banner Shm.", "War Camps"),
    "ogre": (Element.EARTH, 6, "rare", 430, "Ogre", "Craglands"),
    "ogre_mage": (Element.ARCANE, 7, "rare", 840, "Ogre Mage", "Craglands"),
    "petrified_golem": (Element.EARTH, 7, "rare", 920, "Petr. Golem", "Stone Crypts"),
    "flame_totem": (Element.FIRE, 6, "rare", 840, "Flame Totem", "Archwizard Summon"),
    "congregation": (Element.HOLY, 8, "rare", 1550, "Congregation", "Deep Catacombs"),
    # Humanoid / Construct Bosses
    "anvil_warden": (Element.FIRE, 8, "mythic", 2650, "Anvil Warden", "Forge Boss"),
    "petrified_titan": (Element.EARTH, 9, "mythic", 3100, "Petr. Titan", "Stone Boss"),
    "ogre_warlord": (Element.EARTH, 9, "mythic", 3800, "Ogre Warlord", "World Boss"),
    # Hireable Mercenaries (Legendary / Mythic companion cards)
    "merc_barbarian": (Element.EARTH, 8, "mythic", 2500, "Torvald", "Tavern Merc"),
    "merc_rogue": (Element.SHADOW, 8, "mythic", 2500, "Vex", "Tavern Merc"),
    "merc_hedge_mage": (Element.ARCANE, 8, "mythic", 2500, "Fennick", "Tavern Merc"),
    "merc_bard": (Element.HOLY, 8, "mythic", 2500, "Lirael", "Tavern Merc"),

    # --- Critters (16) --------------------------------------------------------
    "penguin": (Element.FROST, 1, "common", 22, "Penguin", "Frozen Coast"),
    "butterfly": (Element.NATURE, 1, "common", 18, "Butterfly", "Meadows"),
    "squirrel": (Element.NATURE, 1, "common", 18, "Squirrel", "Woodlands"),
    "stoat": (Element.FROST, 2, "common", 28, "White Stoat", "Boreal Taiga"),
    "frog": (Element.WATER, 1, "common", 20, "Marsh Frog", "Lantern Fen"),
    "lantern_turtle": (Element.WATER, 2, "common", 34, "Lant. Turtle", "Lantern Fen"),
    "lizard": (Element.EARTH, 1, "common", 20, "Lizard", "Badlands"),
    "rattlesnake": (Element.EARTH, 2, "common", 30, "Rattlesnake", "Mesa Sands"),
    "crab": (Element.WATER, 2, "common", 28, "Beach Crab", "Salt Coast"),
    "glow_moth": (Element.ARCANE, 2, "common", 35, "Will-o-Wisp", "Lantern Fen"),
    "firefly": (Element.FIRE, 1, "common", 24, "Firefly", "Night Woods"),
    "snake": (Element.NATURE, 2, "common", 28, "Marsh Snake", "Lantern Fen"),
    "sara": (Element.NATURE, 2, "uncommon", 80, "Sara", "Crownwatch"),
    "church_mouse": (Element.HOLY, 1, "common", 25, "Church Mouse", "Town Chapel"),
    "wyrd_rat": (Element.SHADOW, 2, "common", 32, "Wyrd-Rat", "Cinderstead"),
    "three_eyed_crow": (Element.SHADOW, 2, "uncommon", 75, "3-Eyed Crow", "Cinderstead"),
}


# Cards of people who are townsfolk rather than monsters: (full name, family). Never dropped, only traded and won.
_NPC_CARDS: dict[str, tuple[str, str]] = {
    "dwarven_miner": ("Dwarven Miner", "Humanoid"),
}


def _build_catalog() -> dict[str, CardSpec]:
    from assets.monsters import MONSTER_TYPES

    out: dict[str, CardSpec] = {}
    # Scale base values higher with clear rarity separation (Common critters -> Mythic bosses)
    _RARITY_VALUE_SCALE: dict[str, float] = {
        "common": 2.0,
        "uncommon": 2.4,
        "rare": 2.8,
        "mythic": 3.2,
    }
    for sid, cls in MONSTER_TYPES.items():
        if sid == "loot_chest":
            continue
        m = cls(monster_id="card_spec", x=0.0, z=0.0)
        family = "Monster"
        for base in type(m).__mro__:
            if base.__name__ in ("Undead", "Beast", "Humanoid", "Fiend", "Ooze", "Aquatic", "Critter"):
                family = base.__name__
                break
        if sid in _SPECIES_DATA:
            elem, power, rarity, base_val, short_name, region = _SPECIES_DATA[sid]
            base_val = int(round(base_val * _RARITY_VALUE_SCALE.get(rarity, 2.0)))
        else:
            # Safe fallback if a new monster is added before updating _SPECIES_DATA
            elem, power, rarity, base_val = Element.EARTH, 3, "common", 120
            short_name = m.name[:12]
            region = "Wilds"
        out[sid] = CardSpec(
            species_id=sid,
            name=m.name,
            short_name=short_name,
            family=family,
            element=elem,
            power=power,
            rarity=rarity,
            base_value_copper=base_val,
            region_hint=region,
        )
    for sid, (name, family) in _NPC_CARDS.items():
        elem, power, rarity, base_val, short_name, region = _SPECIES_DATA[sid]
        out[sid] = CardSpec(
            species_id=sid,
            name=name,
            short_name=short_name,
            family=family,
            element=elem,
            power=power,
            rarity=rarity,
            base_value_copper=int(round(base_val * _RARITY_VALUE_SCALE[rarity])),
            region_hint=region,
        )
    return out


CARD_CATALOG: dict[str, CardSpec] = _build_catalog()
ALL_CARD_IDS: tuple[str, ...] = tuple(CARD_CATALOG.keys())


def get_card_spec(species_id: str) -> CardSpec | None:
    return CARD_CATALOG.get(species_id)


def card_trade_value(species_id: str, holo: bool = False, *, apply_market: bool = True) -> int:
    """Appraised trade value in copper, scaled by `core.economy` and live `CardMarket` demand."""
    from core.economy import common_item_value

    spec = CARD_CATALOG.get(species_id)
    if spec is None:
        return 0
    raw = spec.holo_value_copper if holo else spec.base_value_copper
    base = common_item_value(raw, stackable=True)
    if apply_market:
        base = max(1, int(round(base * card_market_multiplier(species_id, holo=holo))))
    return base


def roll_monster_card_drop(
    species_id: str,
    rng: random.Random | None = None,
) -> tuple[str, bool] | None:
    """Roll whether a defeated monster drops its Bestiary Card (and ultra-rare Holographic status).

    Returns `(species_id, is_holo)` or `None`.
    """
    spec = CARD_CATALOG.get(species_id)
    if spec is None:
        return None
    r = rng or random
    drop_chance = RARITY_BASE_DROP_CHANCE.get(spec.rarity, 0.08)
    if r.random() >= drop_chance:
        return None
    is_holo = r.random() < HOLO_CHANCE
    return (species_id, is_holo)
