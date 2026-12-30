"""Lightweight Tracery-style recursive context-free grammar (CFG) engine for fresh NPC dialogue.

Expands nested `#slot#` templates on the fly using live game-world vocabularies pulled
directly from `FISH_CATALOG`, `MINERAL_CATALOG`, `HERB_CATALOG`, `BIOME_DISPLAY_NAMES`,
and `core.currency.format_copper` — producing thousands of lore-accurate, never-stale
lines for both Tavern NPCs and Overworld Explorers with zero external dependencies.

Supported token modifiers:
  - `#slot#`      -> recursively expand `slot`
  - `#a:slot#`    -> prepend grammatical `"a "` or `"an "` to the expanded `slot`
  - `#cap:slot#`  -> capitalize the first character of the expanded `slot`
  - `#price#`     -> dynamic copper/silver price (e.g. `14c`, `48c`, `1s 25c`)
  - `#big_price#` -> larger silver/gold trade price (e.g. `2s 40c`, `6s 15c`)
"""
from __future__ import annotations

import random
import re
from typing import Mapping, Sequence

from core.currency import format_copper


_TOKEN_RE = re.compile(r"#([a-zA-Z0-9_:]+)#")

_BIOME_PRETTY: dict[str, str] = {
    "mesa": "Red-Rock Mesa",
    "prairie": "Golden Prairie",
    "valley": "Emerald Valley",
    "alpine": "Alpine Peaks",
    "taiga": "Boreal Taiga",
    "dwarven": "Dwarven Mountains",
    "fen": "Lantern Fen",
    "badlands": "Petrified Badlands",
    "coast": "Coral Cove",
    "hollow": "Mushroom Hollow",
    "caldera": "Obsidian Caldera",
    "dark_forest": "Dark Forest",
    "crownwatch": "Crownwatch Village",
    "cinderstead": "Cinderstead",
    "farshore": "Wyrmfall Strand",
    "savannah": "Ember Savannah",
}

_WORLD_VOCAB_CACHE: dict[str, tuple[str, ...]] | None = None
_BIOME_FISH_CACHE: dict[str, tuple[str, ...]] | None = None
_BIOME_MINERAL_CACHE: dict[str, tuple[str, ...]] | None = None
_BIOME_HERB_CACHE: dict[str, tuple[str, ...]] | None = None


def _ensure_world_vocab() -> None:
    """Lazy-load live fish, mineral, and herb names once from the game catalogs."""
    global _WORLD_VOCAB_CACHE, _BIOME_FISH_CACHE, _BIOME_MINERAL_CACHE, _BIOME_HERB_CACHE
    if _WORLD_VOCAB_CACHE is not None:
        return

    from assets.professions.fishing import FISH_CATALOG
    from assets.professions.herbalism import HERB_CATALOG
    from assets.professions.mining import MINERAL_CATALOG

    all_fish = tuple(sp.name for sp in FISH_CATALOG)
    all_minerals = tuple(m.name for m in MINERAL_CATALOG)
    all_herbs = tuple(h.name for h in HERB_CATALOG)

    by_fish: dict[str, list[str]] = {}
    for sp in FISH_CATALOG:
        by_fish.setdefault(sp.biome, []).append(sp.name)
    by_min: dict[str, list[str]] = {}
    for m in MINERAL_CATALOG:
        by_min.setdefault(m.biome, []).append(m.name)
    by_herb: dict[str, list[str]] = {}
    for h in HERB_CATALOG:
        by_herb.setdefault(h.biome, []).append(h.name)

    _BIOME_FISH_CACHE = {k: tuple(v) for k, v in by_fish.items()}
    _BIOME_MINERAL_CACHE = {k: tuple(v) for k, v in by_min.items()}
    _BIOME_HERB_CACHE = {k: tuple(v) for k, v in by_herb.items()}
    _WORLD_VOCAB_CACHE = {
        "fish": all_fish,
        "mineral": all_minerals,
        "herb": all_herbs,
        "biome": tuple(_BIOME_PRETTY.values()),
    }


# Who really lives in each dungeon (checked against the generated rosters by `tests/test_silent_couplings.py`).
DUNGEON_DENIZENS: dict[str, dict[str, str]] = {
    "Sunken Sun Tomb": {
        "ghost": "phasing Ghosts", "skeleton": "rattle-boned Skeletons", "zombie": "shambling Zombies",
        "mummy": "linen-wrapped Mummies", "undead_cleric": "armored Undead Clerics",
    },
    "Echoing Caverns": {"zombie_dwarf": "Zombie Dwarves", "cobalt_demon": "Cobalt Demons", "runeforge_sentinel": "Runeforge Sentinels"},
    "Smuggler's Grotto": {
        "drowned_deckhand": "Drowned Deckhands", "sea_hag": "staff-wielding Sea Hags",
        "barnacled_hulk": "Barnacled Hulks", "pirate": "cutlass-wielding Pirates",
    },
    "The Ossuary": {
        "dread_skull": "floating Dread Skulls", "petrified_golem": "Petrified Golems", "ogre_mage": "Ogre Mages",
        "ogre": "towering Ogres",
    },
    "Forsaken Chapel": {
        "sconce_crawler": "iron-legged Sconce Crawlers", "candelabra_wraith": "hovering Candelabra Wraiths",
        "hierophant": "staff-bearing Hierophants", "censer_bearer": "incense-swinging Censer Bearers",
        "brimstone_imp": "Brimstone Imps", "soot_imp": "Soot Imps", "acolyte": "robed Acolytes",
        "chapel_guardian": "armored Chapel Guardians",
    },
    "Shattered Keep": {
        "orc": "armored Orcs", "keep_sapper": "bomb-lobbing Keep Sappers", "banner_shaman": "Banner Shamans",
        "goblin": "packs of Goblins",
    },
    "Desecrated Fane": {"machine_elf": "Machine Elves", "cobalt_demon": "Cobalt Demons", "revenant": "Revenants"},
    "Astral Realm": {
        "quicksilver": "metallic Quicksilver oozes", "cosmic_tear": "shimmering Cosmic Tears",
        "echo_shade": "phasing Echo Shades", "tesseract": "geometric Tesseracts", "overseer": "floating Overseers",
    },
    "Old Cinderstead": {
        "cinder_flagellant": "raving Burghers", "plague_scavenger": "plague-masked Scavengers",
        "wyrd_hound": "packs of Wyrd-Hounds", "cultist": "chanting Cultists",
    },
}

_FAR_BIOMES = frozenset({"farshore", "savannah"})  # a ship's voyage away: nobody just hiked in from there


def _bind_facts(
    template: str, r: random.Random, context: Mapping[str, str | Sequence[str]] | None,
) -> dict[str, str | Sequence[str]] | None:
    """Tie slots that make one claim together: monsters to their own dungeon, a catch or a find to its own biome.

    Returns extra context for the whole line, or None when nothing true can fill it (that biome has no fish, say).
    """
    ctx = context or {}
    keys = {raw.split(":", 1)[-1] for raw in _TOKEN_RE.findall(template)}
    if any(k.startswith("local_") and k not in ctx for k in keys):
        return None
    bound: dict[str, str | Sequence[str]] = {}
    if keys & {"dungeon", "monster"} and "dungeon" not in ctx and "monster" not in ctx:
        name = r.choice(tuple(DUNGEON_DENIZENS))
        bound["dungeon"], bound["monster"] = name, tuple(DUNGEON_DENIZENS[name].values())
    place = "home_biome" if "home_biome" in keys else ("biome" if "biome" in keys else "")
    if place:
        caches = {"fish": _BIOME_FISH_CACHE, "mineral": _BIOME_MINERAL_CACHE, "herb": _BIOME_HERB_CACHE}
        needs = {k: c for k, c in caches.items() if k in keys and c is not None}
        fixed = ctx.get(place)
        fits = [
            b for b, pretty in _BIOME_PRETTY.items()
            if (pretty == fixed if isinstance(fixed, str) else b not in _FAR_BIOMES) and all(b in c for c in needs.values())
        ]
        if not fits:
            return None if needs else bound
        biome = r.choice(fits)
        bound[place] = _BIOME_PRETTY[biome]
        for k, c in needs.items():
            bound[k] = c[biome]
    return bound


def _with_indefinite_article(phrase: str) -> str:
    s = phrase.strip()
    if not s:
        return s
    first = s[0].lower()
    article = "an" if first in "aeiou" else "a"
    return f"{article} {s}"


# ---------------------------------------------------------------------------
# Shared Lore & Tavern Vocabulary Rules
# ---------------------------------------------------------------------------

BASE_RULES: dict[str, tuple[str, ...]] = {
    "dungeon": (
        "Sunken Sun Tomb",
        "Echoing Caverns",
        "The Ossuary",
        "Shattered Keep",
        "Smuggler's Grotto",
        "Astral Realm",
        "Forsaken Chapel",
        "Desecrated Fane",
        "Old Cinderstead",
    ),
    "monster": (
        "towering Ogres",
        "Ogre Mages",
        "armored Orcs",
        "packs of Goblins",
        "bomb-lobbing Keep Sappers",
        "Banner Shamans",
        "cutlass-wielding Pirates",
        "Barnacled Hulks",
        "staff-wielding Sea Hags",
        "Drowned Deckhands",
        "shambling Zombies",
        "rattle-boned Skeletons",
        "linen-wrapped Mummies",
        "phasing Ghosts",
        "armored Undead Clerics",
        "Zombie Dwarves",
        "Petrified Golems",
        "floating Dread Skulls",
        "Red Salamanders",
        "shield-bearing Badgers",
        "pike-toting Hedgehogs",
        "spore-slinging Mushroom Folk",
        "Snow Wolves",
        "a stalking Yeti",
        "Dark Forest Brown Bears",
        "green-cloaked Forestmen",
        "robed Acolytes",
        "staff-bearing Hierophants",
        "incense-swinging Censer Bearers",
        "hovering Candelabra Wraiths",
        "iron-legged Sconce Crawlers",
        "armored Chapel Guardians",
        "Brimstone Imps",
        "Soot Imps",
        "sky-striking Seers",
        "geometric Tesseracts",
        "phasing Echo Shades",
        "floating Overseers",
        "metallic Quicksilver oozes",
        "shimmering Cosmic Tears",
    ),
    "spell_lore": (
        "Apprentice's Magic Bolt",
        "Adept's Magic Bolt",
        "Adept's Enrage",
        "Adept's Fervor",
        "Adept's Ward: Shadow",
        "Apprentice's Heal",
        "Apprentice's Bless",
        "Apprentice's Regen",
        "Entropic Decay",
        "yellow Spore Bolts",
        "downward Seer sky-strikes",
        "clerical warding magic",
        "ember-charged bolts",
    ),
    "landmark": (
        "Crownwatch Library",
        "Crownwatch Temple",
        "Grand Merchant Faire",
        "The Pinecrest Inn",
        "Crownwatch Market Square",
        "the Grand Chronicle Lectern",
        "Hollow Tree Fortress",
        "Sunken Bell-Shrine",
        "Lamplighter's Stilt-House",
        "Bog-Witch's Clearing",
        "The Star Sanctum",
        "Halvar's Ice-Fishing Cabin",
        "Pinewood Cabin",
        "Frozen Lake Dock",
        "Ironpeak Minehead",
        "Pioneer's Rest",
        "the Coral Cove fishing pier",
        "the Coral Cove lighthouse",
        "the Dark Forest wagon trail",
    ),
    "wildlife": (
        "the brown horses grazing in Dark Forest",
        "waddling penguins on Alpine Peaks",
        "bushy-tailed squirrels in Emerald Valley",
        "white stoats darting across Boreal Taiga",
        "marsh frogs hopping through Lantern Fen",
        "Lantern Turtles dozing on the lily pads in Lantern Fen",
        "glowing moths drifting over Mushroom Hollow",
        "fireflies blinking along the Lantern Fen boardwalk",
        "beach crabs scuttling down at Coral Cove",
        "sun-basking lizards on the ledges of Red-Rock Mesa",
        "colorful butterflies dancing over Golden Prairie",
        "tiny Church Mice peeking out in Forsaken Chapel",
        "Sara curled up purring inside The Pinecrest Inn",
    ),
    "dungeon_sighting": (
        "Candelabra Wraiths snuffing out their own floating tapers with every bolt inside Forsaken Chapel",
        "Sconce Crawlers sitting disguised as ordinary three-candle dishes on the flagstones of Forsaken Chapel",
        "a lone Hierophant dropping to both knees and begging for mercy inside Forsaken Chapel",
        "Acolytes weaving shadow wards around Censer Bearers beneath the cracked stained glass of Forsaken Chapel",
        "Keep Sappers hurling lit-fuse bombs and ducking around corners in Shattered Keep",
        "Banner Shamans rallying armored Orcs under tattered siege standards in Shattered Keep",
        "Barnacled Hulks and Sea Hags wading through the sloshing tidewater caves of Smuggler's Grotto",
        "Drowned Deckhands emerging beside tangled Seaweed in Smuggler's Grotto",
        "Petrified Golems marching past glowing amber-resin columns inside The Ossuary",
        "Dread Skulls channeling Entropic Decay near the Petrified Titan's Heart in The Ossuary",
        "Ogre Mages casting Adept's Enrage on towering Ogres in the halls of The Ossuary",
        "geometric Tesseracts and Overseers patrolling the starship-circuitry halls of the Astral Realm",
        "The Arch-Tesseract humming behind ancient glyph monoliths deep in the Astral Realm",
        "Echo Shades and metallic Quicksilver oozes drifting past spaceport viewports in the Astral Realm",
        "floating inverted bronze bells hanging silent inside the flooded Desecrated Fane",
        "obsidian Astral shards glowing around the Sanctum of the Drowned Star in Desecrated Fane",
        "armored Undead Clerics blessing Mummies and Skeletons in the sandstone vaults of Sunken Sun Tomb",
        "Zombie Dwarves still haunting the turquoise-lit crystal cisterns of Echoing Caverns",
    ),
    "monster_quirk": (
        "Forestmen step out at dusk along the Dark Forest road to demand the Toll of the Greenwood",
        "fighting one Snow Wolf on Alpine Peaks brings the whole howling pack down the ridge",
        "the Mushroom folk in Mushroom Hollow turn fierce if anyone bothers the glowing moths",
        "curious Taiga Bears sometimes wander right up to sniff a warm player campfire",
        "Crownwatch Escorts draw steel immediately if anyone messes with the Royal Wagon's bay horses",
        "those trident-toting Badgers block frontal swings with their iron-rimmed shields unless you flank them",
        "Ghosts and Echo Shades phase right through physical steel seventy percent of the time—bring a magic staff",
        "marsh frogs in Lantern Fen bolt for cover the moment a Red Salamander slithers near",
        "Old Halvar spotted massive Yeti tracks up by the northwest timberline on Alpine Peaks",
        "depleted Sea Hags and Dread Skulls start swinging their staves in melee once their spell charges run dry",
        "fighting one Brown Bear under the Dark Forest oaks can pull a second bear straight into the fray",
        "friendly Dwarven Miners outside Echoing Caverns are always up for a trade or a hand of cards",
        "Lantern Turtles dozing on the Fen lily pads never bother a soul—Old Wick says they bring calm water",
    ),
    "faire_chatter": (
        "Captain Vane at the Grand Merchant Faire is brokering contracts for Barbarians, Shadow-Rogues, and Mages",
        "Cantor Orin can recharge a depleted magic staff right at his sapphire pavilion at the Faire",
        "Madame Sybil's crystal ball inside her indigo Faire tent practically glows in the dark",
        "Vespera's pavilion at the Grand Merchant Faire is stocked with Renowned amulets, scarabs, and pocket charms",
        "Mireille is selling freshly brewed Minor Healing Draughts and vials along the Crownwatch trade road",
        "Master Garrick racks up balanced Estocs, curved Tulwars, and two-handed Zweihanders at the Faire",
        "Toren the Armorer has everything from stitched cloth hoods to full steel plate cuirasses on display",
        "travelers have been comparing Magic and Renowned gear rolls side-by-side at the Grand Merchant Faire all afternoon",
    ),
    "interior_note": (
        "that granite shaft elevator inside Sunken Bell-Shrine descends deep into the Sunken Undercroft",
        "twenty-eight melted votive candles burn night and day in the tilted upper belfry of Sunken Bell-Shrine",
        "rangers keep pinning fresh trail dispatches to the board inside Hollow Tree Fortress",
        "Brother Aldric at Crownwatch Temple gladly grants a ten-minute Apprentice's Bless for the road",
        "Astrid up at The Star Sanctum swears the purple fog gate in Mushroom Hollow aligns with her brass telescope",
        "Bog-Witch Maren's redcap toadstool cauldron in Lantern Fen smells way better than she lets on",
        "Old Wick strings fresh oil-lanterns every evening so travelers don't wander off the Lantern Fen planks",
        "Old Halvar's cabin stove on Alpine Peaks warms your frostbitten fingers in seconds",
        "the World History Chronicle lectern in Crownwatch Library has pages and pages of explorer deeds",
        "the six cross-stitch country samplers on the walls of The Pinecrest Inn make it feel right like home",
        "Bramwell has twenty-six colorful stoppered bottles lined up on the three-tier shelf behind the inn bar",
    ),
    "gear_note": (
        "freshly oiled boots",
        "a waxed travel cloak",
        "a sturdy mining pick",
        "a lucky fishing bobber",
        "a pocket field journal",
        "a bundle of dry tinder",
        "a spare lantern wick",
        "a couple of Minor Healing Draughts",
        "a charged magic staff",
        "a lucky pocket charm from Vespera",
    ),
    "town_folk": (
        "Innkeeper Bramwell",
        "Archivist Aldous",
        "Lorekeeper Mirabel",
        "Scribe Corvus",
        "Curator Isolde",
        "Brother Aldric",
        "Master Garrick",
        "Mireille the Apothecary",
        "Madame Sybil",
        "Toren the Armorer",
        "Vespera",
        "Cantor Orin",
        "Captain Vane",
        "Old Halvar",
        "Astrid at the Star Sanctum",
        "Old Wick",
        "Bog-Witch Maren",
    ),
    "tavern_drink": (
        "pine-spiced cider",
        "hot spiced mead",
        "dark dwarven stout",
        "honey-ginger ale",
        "steaming herbal tea",
        "roasted barley brew",
        "blackberry mulled wine",
        "amber mountain lager",
        "glowing twilight spore-tea",
    ),
    "tavern_food": (
        "hot venison stew",
        "a crusty sourdough loaf",
        "aged valley cheese",
        "smoked trout jerky",
        "hearth-baked meat pie",
        "buttered root vegetables",
        "herb-roasted pheasant",
        "warm oatcakes with honey",
        "Baker Marta's sage tart",
    ),
    "trade_item": (
        "wheel of valley cheese",
        "bundle of #herb#",
        "chunk of #mineral#",
        "freshly salted #fish#",
        "iron storm lantern",
        "coil of climbing rope",
        "brass pocket compass",
        "wool-lined travel cloak",
        "waxed map scroll",
        "hand-carved dice cup",
        "leather-bound field ledger",
        "pewter travel flask",
        "polished #mineral# charm",
        "stoppered Minor Healing Draught",
        "carved hag-stone amulet",
        "beeswax votive taper bundle",
    ),
    "time_phrase": (
        "at golden dawn",
        "just before sunset",
        "under starlight",
        "around high noon",
        "at twilight",
        "earlier today",
        "before the morning mist lifted",
        "just past dusk",
        "when the lanterns first lit up",
    ),
    "rumor_action": (
        "prowling the entrance",
        "guarding the old stonework",
        "ambushing careless scouts",
        "hoarding piles of copper",
        "stirring up trouble",
        "channeling #spell_lore#",
        "patrolling the outer ruins",
        "clustering around the lower chambers",
        "driving travelers back toward the road",
    ),
    "tavern_game": (
        "Poker Dice by the hearth",
        "a round of darts under the stairs",
        "friendly copper wagers",
        "a lively dartboard match",
    ),
    "home_biome": (
        "Coral Cove",
        "Dwarven Mountains",
        "Lantern Fen",
        "Emerald Valley",
        "Red-Rock Mesa",
        "Golden Prairie",
        "Alpine Peaks",
        "Boreal Taiga",
        "Petrified Badlands",
        "Mushroom Hollow",
        "Obsidian Caldera",
        "Dark Forest",
        "Crownwatch Village",
    ),
    "other_biome": tuple(_BIOME_PRETTY.values()),
}

# ---------------------------------------------------------------------------
# Role-Specific Dialogue Grammars (Tavern + Overworld)
# ---------------------------------------------------------------------------

ROLE_GRAMMARS: dict[str, tuple[str, ...]] = {
    "tavern_innkeeper": (
        "Welcome to The Pinecrest Inn! Pull up a stool for #tavern_drink# and #tavern_food#.",
        "There's #tavern_food# on the hearth and #tavern_drink# on tap tonight!",
        "Try #tavern_game# if you've got a few spare copper jingling in your purse.",
        "Folks trek all the way from #biome# just for #tavern_drink# and a warm bed.",
        "Heard #monster# are #rumor_action# near #dungeon#—stay sharp out there.",
        "Need a dry bed? Ask me about rooms—or buy a permanent room with a stash chest for 2g 50s!",
        "Leave your boots by the fire, friend—no #monster# ever cross this threshold.",
        "Word from the road: #faire_chatter#.",
        "Check the Notice Board by the wall if you're looking to earn extra copper between delves!",
    ),
    "tavern_scout": (
        "Hiked all the way back from #biome# #time_phrase#—this hearth feels like heaven.",
        "Spotted #monster# #rumor_action# at #dungeon#!",
        "If you're heading toward #biome#, pack #a:trade_item# and watch the ridgeline.",
        "Nothing beats #tavern_drink# after scouting #biome# all day.",
        "Always down for #tavern_game# once my boots dry out.",
        "Careful delves out there—scouts reported #dungeon_sighting#!",
        "Tip from the road: #monster_quirk#.",
        "Stopped by the crossroads earlier—#faire_chatter#.",
    ),
    "tavern_tinker": (
        "Found a gleaming vein of #mineral# near #biome# #time_phrase#.",
        "If you delve into #dungeon#, bring a sharp blade and spare #mineral# rivets.",
        "Solid timber work in this inn—bet a dwarf from #biome# helped lay these beams.",
        "One more mug of #tavern_drink# and I'm heading back to #biome#.",
        "Did you know #interior_note#? Remarkable craftsmanship.",
        "Swung past the Faire pavilions—#faire_chatter#.",
        "Even #monster# think twice when you show up with well-forged steel and #gear_note#.",
    ),
    "tavern_bard": (
        "I'm composing a ballad about #monster# haunting #dungeon#!",
        "Have you ever seen #biome# #time_phrase#? Pure magic.",
        "Every traveler who walks in from #biome# brings a brand-new verse.",
        "Someone wagered #price# at #tavern_game# and nearly brought the house down!",
        "A mug of #tavern_drink# keeps the voice warm for the midnight chorus.",
        "Wrote a whole stanza about someone catching #a:fish# #time_phrase#.",
        "My newest verse tells of #dungeon_sighting#!",
        "Met #town_folk# #time_phrase# and traded a song for stories of #biome#.",
    ),
    "tavern_angler": (
        "Swear I hooked #a:fish# near #biome# #time_phrase#!",
        "Nearly landed a shiny #fish#, but it thrashed free right at the bank!",
        "Nothing beats drying your waders by the fire with #tavern_drink#.",
        "If you're patient out in #biome#, #a:fish# is worth every minute of the wait.",
        "Clearing #monster# away from the water earned me enough copper for #tavern_food#.",
        "Watched #wildlife# while waiting on a bite #time_phrase#.",
    ),
    "tavern_forager": (
        "Gathered fresh #herb# along the ridge in #biome# #time_phrase#!",
        "You won't find finer #herb# anywhere outside #biome#.",
        "A quiet tavern corner with #tavern_food# is the best place to sort a full satchel.",
        "Saw #monster# near #dungeon# while searching for rare #herb#—turned right around!",
        "Swapped #a:trade_item# for some dried #herb# from #biome#.",
        "Always remember when foraging: #monster_quirk#.",
    ),
    "tavern_guest": (
        "Oh! Thought you were Bramwell bringing #tavern_drink#!",
        "Come in, come in—just unpacking #a:trade_item# I picked up in #biome#.",
        "Heading out toward #biome# #time_phrase#—needed a real roof tonight.",
        "The laughter from #tavern_game# downstairs drifts right up through the floorboards!",
        "Careful shutting the door behind you—keeps the draft out while I sort my #herb#.",
        "Been jotting down rumors about #dungeon_sighting# before turning in.",
    ),
    "tavern_visitor": (
        "Just hiked in from #home_biome# for #tavern_drink# and a warm fire!",
        "Heading back out toward #home_biome# once I finish this mug of #tavern_drink#.",
        "Brought back a few stories from #home_biome#—check the Notice Board if you want work!",
        "You should see #home_biome# #time_phrase#—spotted #a:fish# and fresh #herb# along the way!",
        "Thought I'd try my hand at #tavern_game# before heading back to #home_biome#.",
        "Bramwell poured me #tavern_drink# the moment I walked in from #home_biome#.",
        "Passed through the crossroads on my hike from #home_biome#—#faire_chatter#.",
    ),
    "overworld_idle": (
        "watch out—heard #monster# are #rumor_action# near #dungeon#",
        "delvers coming out of the ruins talked about #dungeon_sighting#",
        "word to the wise: #monster_quirk#",
        "#monster_quirk#",
        "if you're heading toward Crownwatch road, #faire_chatter#",
        "been saving up copper because #faire_chatter#",
        "thinking about hiring a mercenary from Captain Vane before tackling #dungeon#",
        "Brother Aldric's blessing saved my hide on the last tomb delve",
        "anyone brave enough to ride the Sunken Bell-Shrine shaft down toward Desecrated Fane?",
        "if your staff runs out of charges fighting #monster#, Cantor Orin at the Faire can top it off",
    ),
    "townsfolk_librarian": (
        "We just cataloged new field notes on #spell_lore# from #dungeon#.",
        "Explorers coming in from #biome# keep bringing tales of #wildlife#.",
        "If you're researching #herb# or #mineral#, check the east shelves.",
        "Every trade and journey logged at #landmark# eventually reaches our Chronicle.",
        "A courier just brought word of #dungeon_sighting#—Scribe Corvus is indexing it now.",
    ),
}


def expand_grammar(
    template: str,
    rng: random.Random | None = None,
    context: Mapping[str, str | Sequence[str]] | None = None,
    extra_rules: Mapping[str, Sequence[str]] | None = None,
    _depth: int = 0,
) -> str:
    """Recursively expand `#slot#`, `#a:slot#`, `#cap:slot#`, and `#price#` tokens."""
    if _depth > 8:
        return template

    _ensure_world_vocab()
    r = rng or random
    if _depth == 0:
        context = {**(context or {}), **(_bind_facts(template, r, context) or {})}

    def _replace(match: re.Match[str]) -> str:
        raw_key = match.group(1)
        modifier = ""
        key = raw_key
        if ":" in raw_key:
            modifier, key = raw_key.split(":", 1)

        val: str
        if key == "price":
            val = format_copper(r.randint(8, 165))
        elif key == "big_price":
            val = format_copper(r.randint(180, 680))
        elif context and key in context:
            cval = context[key]
            val = cval if isinstance(cval, str) else r.choice(list(cval))
        elif extra_rules and key in extra_rules:
            val = r.choice(list(extra_rules[key]))
        elif key in BASE_RULES:
            val = r.choice(BASE_RULES[key])
        elif _WORLD_VOCAB_CACHE and key in _WORLD_VOCAB_CACHE:
            val = r.choice(_WORLD_VOCAB_CACHE[key])
        else:
            return match.group(0)

        # Recursively expand any nested `#...#` tokens inside the chosen production
        if "#" in val:
            val = expand_grammar(val, rng=r, context=context, extra_rules=extra_rules, _depth=_depth + 1)

        if modifier == "a":
            val = _with_indefinite_article(val)
        elif modifier == "cap" and val:
            val = val[0].upper() + val[1:]
        return val

    return _TOKEN_RE.sub(_replace, template)


def build_biome_context(
    biome_id: str,
    phase_name: str | None = None,
) -> dict[str, str | tuple[str, ...]]:
    """Build live biome-local vocabulary slots (`biome_name`, `other_biome`, `local_*`)."""
    _ensure_world_vocab()
    assert _WORLD_VOCAB_CACHE is not None
    assert _BIOME_FISH_CACHE is not None
    assert _BIOME_MINERAL_CACHE is not None
    assert _BIOME_HERB_CACHE is not None
    other_biomes = tuple(v for k, v in _BIOME_PRETTY.items() if k != biome_id) or _WORLD_VOCAB_CACHE["biome"]
    ctx: dict[str, str | tuple[str, ...]] = {
        "biome_name": _BIOME_PRETTY.get(biome_id, biome_id.title()),
        "other_biome": other_biomes,
    }
    # Only what really grows, swims or lies here: a line needing a missing `local_*` slot is never picked.
    for slot, cache in (
        ("local_fish", _BIOME_FISH_CACHE), ("local_mineral", _BIOME_MINERAL_CACHE), ("local_herb", _BIOME_HERB_CACHE),
    ):
        if biome_id in cache:
            ctx[slot] = cache[biome_id]
    return ctx


def build_emergence_context(
    emergence: object | None,
    npc_id: str | None = None,
    rng: random.Random | None = None,
    biome_id: str | None = None,
    in_tavern: bool = False,
) -> tuple[dict[str, str], list[str]]:
    """Extract live rumor, cross-zone weather, pantry status, & NPC mood/memory."""
    if emergence is None:
        return {}, []

    is_tavern = in_tavern or (bool(npc_id) and npc_id.startswith("tavern_"))
    ctx: dict[str, str] = {}
    reactive: list[str] = []

    pantry = getattr(emergence, "pantry", None)
    if pantry is not None and is_tavern:
        ctx["daily_special"] = pantry.daily_special
        reactive.append("Bramwell's serving #daily_special# tonight—smells incredible!")

    pantry_tuple_fn = getattr(emergence, "pantry_status_tuple", None)
    if callable(pantry_tuple_fn):
        _ptag, p_phrase = pantry_tuple_fn()
        if _ptag in ("low_fish", "low_herbs"):
            ctx["pantry_status"] = p_phrase
            reactive.append("Word from the kitchen: #pantry_status#.")

    records = getattr(emergence, "records", None)
    if records is not None and is_tavern:
        ctx["darts_champ"] = f"{records.darts_holder} ({records.darts_best_score} pts)"
        ctx["dice_champ"] = f"{records.dice_holder} ({records.dice_best_streak}-win streak)"
        reactive.append("Heard #darts_champ# holds the Pinecrest Darts record right now!")
        reactive.append("Think you can beat #dice_champ# at the Poker Dice table?")

    notice_fn = getattr(emergence, "sample_notice_rumor", None)
    if callable(notice_fn):
        n_rumor = notice_fn(rng=rng)
        if n_rumor:
            ctx["notice_rumor"] = n_rumor
            reactive.append("Checked the Pinecrest Notice Board earlier—#notice_rumor#.")
            reactive.append("Easy copper if you want work: #notice_rumor#!")

    fish_rec_fn = getattr(emergence, "sample_fish_record_rumor", None)
    if callable(fish_rec_fn):
        f_rumor = fish_rec_fn(rng=rng)
        if f_rumor:
            ctx["fish_record_rumor"] = f_rumor
            reactive.append("Anglers along the creek are saying #fish_record_rumor#!")

    # Background NPC market: prices are only ever mentioned in passing (never announced), and only when notable.
    market = getattr(emergence, "market", None)
    if market is not None:
        m_rumor = market.sample_market_rumor(rng=rng)
        if m_rumor:
            ctx["market_rumor"] = m_rumor
            reactive.append("Word at the stalls: #market_rumor#.")
            reactive.append("Worth knowing before your next sale—#market_rumor#.")
            reactive.append("Between us, #market_rumor#.")
        if npc_id:
            own_remark = market.remark_for(npc_id, rng=rng)
            if own_remark:
                ctx["market_remark"] = own_remark
                reactive.extend([own_remark, own_remark])

    # Greenwood Fence (night-only black market): a whispered rumor, never an announcement.
    fence = getattr(emergence, "black_market", None)
    if fence is not None and (rng or random).random() < 0.35:
        f_rumor = fence.rumor(rng=rng)
        if f_rumor:
            ctx["fence_rumor"] = f_rumor
            reactive.append("Keep this quiet, but #fence_rumor#")

    # Item market / Treasure Ledger: collector fashions and top lots mentioned in passing.
    item_market = getattr(emergence, "item_market", None)
    if item_market is not None:
        fashion_fn = getattr(item_market, "current_fashion", None)
        if callable(fashion_fn):
            fashion = fashion_fn()
            if fashion:
                ctx["item_fashion"] = fashion
                reactive.append("Collectors are chasing #item_fashion# lately—good time to sell if you've got any.")
        top_fn = getattr(item_market, "top_lots", None)
        holder_fn = getattr(item_market, "holder_name", None)
        if callable(top_fn) and callable(holder_fn):
            top = top_fn(1)
            if top:
                lot = top[0]
                ctx["top_treasure"] = f"{lot.name} (held by {holder_fn(lot)})"
                reactive.append("Word from the Treasure Ledger: #top_treasure# is fetching the highest bid in the realm.")

    # Alchemy: explorers pass along which herbs carry which aspects (recipe tips), never announced.
    if (rng or random).random() < 0.5:
        from assets.professions.alchemy import sample_alchemy_rumor

        a_rumor = sample_alchemy_rumor(rng=rng)
        ctx["alchemy_rumor"] = a_rumor
        reactive.append("Trade secret from the stillroom: #alchemy_rumor#.")
        reactive.append("Brewers will tell you #alchemy_rumor#.")

    # Ecology: scarcity and seasons are mentioned in passing, never announced.
    eco = getattr(emergence, "ecology", None)
    if eco is not None:
        e_rumor = eco.sample_rumor(rng=rng)
        if e_rumor:
            ctx["ecology_rumor"] = e_rumor
            reactive.append("The foragers say #ecology_rumor#.")
            reactive.append("Out on the trails, #ecology_rumor#.")

    # Living Dungeons: off-screen delves, brimming tombs, and lost Treasure Ledger relics.
    ld = getattr(emergence, "living_dungeons", None)
    if ld is not None:
        d_rumor = ld.sample_rumor(item_market=getattr(emergence, "item_market", None), rng=rng)
        if d_rumor:
            ctx["delve_rumor"] = d_rumor
            reactive.append("Word from the delves: #delve_rumor#.")
            reactive.append("Delvers at the hearth say #delve_rumor#.")

    # Astral Tides & Leylines: lunar phases and elemental tides.
    ast = getattr(emergence, "astral", None)
    if ast is not None:
        as_rumor = ast.sample_rumor(rng=rng)
        if as_rumor:
            ctx["astral_rumor"] = as_rumor
            reactive.append("Casters are saying #astral_rumor#.")

    # Traveling Weather Fronts: upwind warnings and post-rain herb flushes.
    wf = getattr(emergence, "weather_fronts", None)
    if wf is not None:
        w_rumor = wf.sample_rumor(rng=rng)
        if w_rumor:
            ctx["weather_rumor"] = w_rumor
            reactive.append("Keep an eye on the sky—#weather_rumor#.")
            reactive.append("Travelers coming off the road say #weather_rumor#.")

    sample_fn = getattr(emergence, "sample_rumor", None)
    if callable(sample_fn):
        try:
            rumor = sample_fn(rng=rng, biome_id=biome_id)
        except TypeError:
            rumor = sample_fn(rng=rng)
        if rumor:
            ctx["recent_rumor"] = rumor
            reactive.append("Did you hear? #recent_rumor#")

    # Regional Faction Standing, Seasonal Festivals, Far Shore Savannah, Named Explorer Careers, & Guild Champion
    factions = getattr(emergence, "factions", None)
    if factions is not None and hasattr(factions, "sample_rumor"):
        fac_r = factions.sample_rumor(rng=rng)
        if fac_r:
            ctx["faction_rumor"] = fac_r
            reactive.append("Word going around: #faction_rumor#.")

    festivals = getattr(emergence, "festivals", None)
    if festivals is not None and hasattr(festivals, "sample_rumor"):
        cal = getattr(getattr(emergence, "history", None), "calendar", None)
        fest_r = festivals.sample_rumor(rng=rng, calendar=cal)
        if fest_r:
            ctx["festival_rumor"] = fest_r
            reactive.append("Have you seen? #festival_rumor#!")

    wards = getattr(emergence, "cinder_wards", None)
    if wards is not None and (biome_id == "cinderstead" or (rng or random).random() < 0.2):
        ctx["cinder_rumor"] = wards.sample_rumor(rng=rng)
        reactive.append("Word from past the quarantine gate: #cinder_rumor#.")
        reactive.append("Watchman Malachi says #cinder_rumor#.")

    card_tourney = getattr(emergence, "card_tournament", None)
    if card_tourney is not None and hasattr(card_tourney, "sample_rumor"):
        cal = getattr(getattr(emergence, "history", None), "calendar", None)
        ct_r = card_tourney.sample_rumor(rng=rng, calendar=cal)
        if ct_r:
            ctx["card_tourney_rumor"] = ct_r
            reactive.append("Word from Pinecrest Inn: #card_tourney_rumor#.")

    fs_sim = getattr(emergence, "far_shore_sim", None)
    if fs_sim is not None and hasattr(fs_sim, "sample_rumor") and (biome_id in ("coast", "far_shore") or (rng or random).random() < 0.25):
        fs_r = fs_sim.sample_rumor(rng=rng)
        if fs_r:
            ctx["far_shore_rumor"] = fs_r
            reactive.append("Word off Orlan's boat: #far_shore_rumor#.")

    careers = getattr(emergence, "careers", None)
    if careers is not None and hasattr(careers, "sample_rumor"):
        car_r = careers.sample_rumor(rng=rng)
        if car_r:
            ctx["career_rumor"] = car_r
            reactive.append("People at the inn are talking—#career_rumor#.")

    guilds = getattr(emergence, "guilds", None)
    events = getattr(emergence, "world_event_sim", None)
    if events is not None:
        b_rumor = events.sample_rumor(rng=rng)
        if b_rumor:
            ctx["boss_rumor"] = b_rumor
            reactive.append("Careful on the roads—#boss_rumor#.")
            reactive.append("Have you heard? #cap:boss_rumor#!")

    if guilds is not None and hasattr(guilds, "champion_perk_summary"):
        champ_s = guilds.champion_perk_summary()
        if champ_s:
            ctx["guild_champion"] = champ_s
            reactive.append("Since the last Moot, #guild_champion#.")

    outposts = getattr(emergence, "frontier_outposts", None)
    if outposts is not None and hasattr(outposts, "sample_rumor"):
        out_r = outposts.sample_rumor(rng=rng, biome_id=biome_id)
        if out_r:
            ctx["outpost_rumor"] = out_r
            reactive.append("Out on the crossroads, #outpost_rumor#.")
            reactive.append("Roadside word: #outpost_rumor#.")

    # 1. NPC-to-NPC social gossip (friendships, rivalries, partnerships — tavern-only)
    if is_tavern:
        gossip_fn = getattr(emergence, "sample_relationship_gossip", None)
        if callable(gossip_fn):
            gossip = gossip_fn(rng=rng)
            if gossip:
                ctx["social_gossip"] = gossip
                reactive.append("Between us, #social_gossip#.")

    # 2. Active Regional World Pulse conditions (actionable tips!)
    pulse_fn = getattr(emergence, "sample_world_pulse_rumor", None)
    if callable(pulse_fn):
        pulse_r = pulse_fn(rng=rng)
        if pulse_r:
            ctx["world_pulse"] = pulse_r
            reactive.append("Word on the trail: #world_pulse#.")
            reactive.append("Heads up if you're heading out—#world_pulse#!")

    if npc_id:
        # 3. NPC Personal Mini-Arc current stage
        mini_arcs = getattr(emergence, "mini_arcs", None)
        if isinstance(mini_arcs, dict):
            # Match exact npc_id or prefix (for upstairs guests like tavern_guest_vesper_102)
            arc = mini_arcs.get(npc_id)
            if arc is None:
                for ak, av in mini_arcs.items():
                    if npc_id.startswith(ak):
                        arc = av
                        break
            if arc is not None:
                ctx["mini_arc"] = arc.current_line
                reactive.append("#mini_arc#")
                reactive.append("#mini_arc#")

        get_st = getattr(emergence, "get_npc_state", None)
        if callable(get_st):
            st = get_st(npc_id)
            ctx["npc_mood"] = st.mood_label
            mem = st.latest_memory()
            if mem:
                ctx["npc_memory"] = mem
            if st.purse_copper < 5:
                reactive.append("My coin purse is bone dry—only Friendly (0c) dice for me tonight!")

    return ctx, reactive


def is_economy_dialogue(line: str, emergence_ctx: Mapping[str, object] | None = None) -> bool:
    """Return True if `line` was expanded from a live market rumor, item-market taste, or trade price remark."""
    if not line or not emergence_ctx:
        return False
    for key in ("market_rumor", "item_fashion", "top_treasure"):
        val = emergence_ctx.get(key)
        if isinstance(val, str) and val and val in line:
            return True
    m_remark = emergence_ctx.get("market_remark")
    if isinstance(m_remark, str) and m_remark and line == m_remark:
        return True
    return False


def generate_dialogue(
    grammar_key: str,
    rng: random.Random | None = None,
    context: Mapping[str, str | Sequence[str]] | None = None,
    recent: Sequence[str] | None = None,
    extra_templates: Sequence[str] | None = None,
) -> str:
    """Generate a fresh, non-repetitive line from `grammar_key` (avoiding `recent` lines)."""
    r = rng or random
    pool = list(ROLE_GRAMMARS.get(grammar_key, ()))
    if extra_templates:
        pool.extend(extra_templates)
    if not pool:
        return "Warm fire tonight, eh?"

    recent_set = set(recent or ())
    best = ""
    for _ in range(8):
        tpl = r.choice(pool)
        _ensure_world_vocab()
        if _bind_facts(tpl, random.Random(0), context) is None:
            continue
        cand = expand_grammar(tpl, rng=r, context=context)
        best = cand
        if cand not in recent_set:
            return cand
    return best or "Warm fire tonight, eh?"
