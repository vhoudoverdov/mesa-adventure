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
    "weather_mood": (
        "crisp mountain air",
        "warm canyon updrafts",
        "a cool pine breeze",
        "golden afternoon light",
        "lantern-lit dusk",
        "clear starlight overhead",
        "a gentle mist off the water",
        "silver hoarfrost on the needles",
        "salt-tanged ocean gusts",
        "velvety twilight shadows",
        "sun-warmed sandstone air",
        "drifting amber marsh-fog",
    ),
    "zone_weather_report": (
        "thick woodland mist is curling beneath the giant oaks in Dark Forest",
        "ash-flecked updrafts are shimmering over the lava vents in Obsidian Caldera",
        "warm amber bog-fog is drifting low across the boardwalk in Lantern Fen",
        "crisp snow flurries are sweeping past Halvar's cabin up on Alpine Peaks",
        "warm turquoise sea-breezes are rolling past the lighthouse at Coral Cove",
        "violet bioluminescent spore-haze is glowing bright across Mushroom Hollow",
        "dry desert gusts are whistling through the bone-sandstone arches of Petrified Badlands",
        "sun-baked canyon thermals are rising off the red cliffs of Red-Rock Mesa",
        "fresh hoarfrost is sparkling along Frostpine Creek out in Boreal Taiga",
        "warm wildflower breezes are rippling across the sunny meadows of Golden Prairie",
        "cool subterranean drafts are echoing out of the rail tunnels in Dwarven Mountains",
        "clear blue skies have all the red-and-blue pennants snapping in Crownwatch Village",
        "cool pine-scented mist is lifting right off the river in Emerald Valley",
        "starlight is crystal clear above The Star Sanctum on Alpine Peaks",
        "humid sea-mist is rolling into the tidewater mouth of Smuggler's Grotto at Coral Cove",
        "smoky volcanic haze is hanging low around the broken walls of Shattered Keep",
        "dappled sunbeams are finally breaking through the canopy road toward Grand Merchant Faire",
        "chill swamp drizzle is pattering off the tilted roof of Sunken Bell-Shrine in Lantern Fen",
    ),
    "dungeon_sighting": (
        "Candelabra Wraiths snuffing out their own floating tapers with every bolt inside Forsaken Chapel",
        "Sconce Crawlers sitting disguised as ordinary three-candle dishes on the flagstones of Forsaken Chapel",
        "a lone Hierophant dropping to both knees and begging for mercy inside Forsaken Chapel",
        "Acolytes weaving shadow wards around Censer Bearers beneath the cracked stained glass of Forsaken Chapel",
        "the towering eight-hue Waxen Monolith dripping melted wax deep inside Forsaken Chapel",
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
        "friendly Dwarven Miners in Dwarven Mountains don't mind company unless someone picks a fight",
        "Lantern Turtles dozing on the Fen lily pads never bother a soul—Old Wick says they bring calm water",
    ),
    "faire_chatter": (
        "Captain Vane at the Grand Merchant Faire is brokering contracts for Barbarians and Shadow-Rogues",
        "Cantor Orin can recharge a depleted magic staff right at his sapphire pavilion at the Faire",
        "Madame Sybil's crystal ball inside her indigo Faire tent practically glows in the dark",
        "Vespera's pavilion at the Grand Merchant Faire is stocked with Renowned amulets, scarabs, and pocket charms",
        "Mireille is selling freshly stoppered Healing Potions for fifty copper along the Crownwatch trade road",
        "Master Garrick just racked up balanced Estocs, curved Tulwars, and two-handed Zweihanders at the Faire",
        "Toren the Armorer has everything from stitched cloth hoods to full steel plate cuirasses on display",
        "travelers have been comparing Magic and Renowned gear rolls side-by-side at the Grand Merchant Faire all afternoon",
    ),
    "interior_note": (
        "that twenty-second granite shaft elevator inside Sunken Bell-Shrine descends deep into the Sunken Undercroft",
        "twenty-eight melted votive candles burn night and day in the tilted upper belfry of Sunken Bell-Shrine",
        "rangers keep pinning fresh trail dispatches to the board inside Hollow Tree Fortress",
        "Brother Aldric at Crownwatch Temple gladly grants a ten-minute Apprentice's Bless for the road",
        "Astrid up at The Star Sanctum swears the purple fog gate in Mushroom Hollow aligns with her brass telescope",
        "Bog-Witch Maren's redcap toadstool cauldron in Lantern Fen smells way better than she lets on",
        "Old Wick strings fresh oil-lanterns every evening so travelers don't wander off the Lantern Fen planks",
        "Old Halvar's cabin stove on Alpine Peaks warms your frostbitten fingers in seconds",
        "the World History Chronicle lectern in Crownwatch Library has pages of explorer deeds from today alone",
        "the six cross-stitch country samplers on the walls of The Pinecrest Inn make it feel right like home",
        "Bramwell has twenty-six colorful stoppered bottles lined up on the three-tier shelf behind the inn bar",
    ),
    "trail_snack": (
        "honeyed oatcakes",
        "smoked canyon jerky",
        "roasted pine nuts",
        "spiced apple rings",
        "a wedge of valley cheese",
        "crusty Crownwatchway bread",
        "candied frostberries",
        "salted river trout strips",
    ),
    "gear_note": (
        "freshly oiled boots",
        "a waxed travel cloak",
        "a sturdy mining pick",
        "a lucky fishing bobber",
        "a pocket field journal",
        "a bundle of dry tinder",
        "a spare lantern wick",
        "a couple of fifty-copper Healing Potions",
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
        "baker_marta's sage tart",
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
        "stoppered Healing Potion",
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
    "travel_vibe": (
        "the view is unbeatable",
        "the breeze feels amazing",
        "it's peaceful out here",
        "there's always something hidden nearby",
        "it beats sitting indoors",
        "you can't beat #weather_mood#",
        "glad I packed #gear_note#",
        "nothing tops snacking on #trail_snack# along the trail",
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
    "room_praise": (
        "best feather mattress north of Red-Rock Mesa",
        "the hearth downstairs warms the whole second floor",
        "quietest sleep I've had all week",
        "bigger on the inside than it looks from the road",
        "Bramwell keeps these rooms spotless",
        "having a heavy oak door and thick window curtains makes all the difference",
    ),
    "other_biome": tuple(_BIOME_PRETTY.values()),
    "phase_vibe": (
        "the sky looks incredible right now",
        "the light across the horizon is pure magic",
        "the air feels so crisp at this hour",
        "this is my favorite time of day to be out on the trail",
    ),
}

# ---------------------------------------------------------------------------
# Role-Specific Dialogue Grammars (Tavern + Overworld)
# ---------------------------------------------------------------------------

ROLE_GRAMMARS: dict[str, tuple[str, ...]] = {
    "tavern_innkeeper": (
        "Welcome to The Pinecrest Inn! Pull up a stool for #tavern_drink# and #tavern_food#.",
        "Fresh #tavern_food# on the hearth and #tavern_drink# on tap tonight!",
        "Try #tavern_game# if you've got a few spare copper jingling in your purse.",
        "Folks trek all the way from #biome# just for #tavern_drink# and a warm bed.",
        "Heard #monster# are #rumor_action# near #dungeon#—stay sharp out there.",
        "Need a dry bed? Ask me about rooms—or buy a permanent room with a stash chest for 2g 50s!",
        "Just traded #price# for #a:trade_item# from a caravan passing through #biome#.",
        "Leave your boots by the fire, friend—no #monster# ever cross this threshold.",
        "Travelers coming in say #zone_weather_report#.",
        "Word from the road: #faire_chatter#.",
        "Check the Notice Board by the wall if you're looking to earn extra copper between delves!",
    ),
    "tavern_scout": (
        "Hiked all the way back from #biome# #time_phrase#—this hearth feels like heaven.",
        "Spotted #monster# #rumor_action# outside #dungeon#!",
        "If you're heading toward #biome#, pack #a:trade_item# and watch the ridgeline.",
        "Nothing beats #tavern_drink# after scouting #biome# all day.",
        "Paid #price# for #a:trade_item# before the trail got steep.",
        "Always down for #tavern_game# once my boots dry out.",
        "Out on the trail today I heard #zone_weather_report#.",
        "Careful delves out there—scouts reported #dungeon_sighting#!",
        "Tip from the road: #monster_quirk#.",
        "Stopped by the crossroads earlier—#faire_chatter#.",
    ),
    "tavern_tinker": (
        "Traded #price# for #a:trade_item# out in #biome#!",
        "Found a gleaming vein of #mineral# near #biome# #time_phrase#.",
        "If you delve into #dungeon#, bring a sharp blade and spare #mineral# rivets.",
        "Solid timber work in this inn—bet a dwarf from #biome# helped lay these beams.",
        "One more mug of #tavern_drink# and I'm heading back to #biome#.",
        "Sold #a:trade_item# for #big_price#—drinks are almost on me!",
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
        "Listen close—travelers say #zone_weather_report#. Doesn't that sound like a chorus?",
        "Met #town_folk# #time_phrase# and traded a song for stories of #biome#.",
    ),
    "tavern_angler": (
        "Swear I hooked #a:fish# near #biome# #time_phrase#!",
        "Nearly landed a shiny #fish#, but it thrashed free right at the bank!",
        "Nothing beats drying your waders by the fire with #tavern_drink#.",
        "Traded #a:fish# for #price# on my way up from #biome#.",
        "If you're patient out in #biome#, #a:fish# is worth every minute of the wait.",
        "Clearing #monster# away from the water earned me enough copper for #tavern_food#.",
        "Fellow angler told me #zone_weather_report#—bet the fish are loving it.",
        "Watched #wildlife# while waiting on a bite #time_phrase#.",
    ),
    "tavern_forager": (
        "Gathered fresh #herb# along the ridge in #biome# #time_phrase#!",
        "Bramwell paid me #price# for a fresh bundle of #herb# for his #tavern_drink#.",
        "You won't find finer #herb# anywhere outside #biome#.",
        "A quiet tavern corner with #tavern_food# is the best place to sort a full satchel.",
        "Saw #monster# near #dungeon# while searching for rare #herb#—turned right around!",
        "Swapped #a:trade_item# for some dried #herb# from #biome#.",
        "Heard #zone_weather_report#—perfect weather for wild herbs to open up.",
        "Always remember when foraging: #monster_quirk#.",
    ),
    "tavern_guest": (
        "Oh! Thought you were Bramwell bringing #tavern_drink#!",
        "Come in, come in—just unpacking #a:trade_item# I picked up in #biome#.",
        "Honestly, #room_praise#.",
        "Heading out toward #biome# #time_phrase#—needed a real roof tonight.",
        "Don't mind my trunk—just notes on #dungeon# and #price# in loose coin.",
        "The laughter from #tavern_game# downstairs drifts right up through the floorboards!",
        "Careful shutting the door behind you—keeps the draft out while I sort my #herb#.",
        "Spent #price# on #a:trade_item# in #biome# and still had coin for a room!",
        "Glad I booked a room before dark—heard #zone_weather_report#.",
        "Been jotting down rumors about #dungeon_sighting# before turning in.",
    ),
    "tavern_visitor": (
        "Just hiked in from #home_biome# for #tavern_drink# and a warm fire!",
        "Nice to take a break from #home_biome# and see everyone at The Pinecrest Inn.",
        "Heading back out toward #home_biome# once I finish this mug of #tavern_drink#.",
        "Brought back a few stories from #home_biome#—check the Notice Board if you want work!",
        "Traded #a:trade_item# from #home_biome# for #price# and #tavern_food#!",
        "You should see #home_biome# #time_phrase#—spotted #a:fish# and fresh #herb# along the way!",
        "Thought I'd try my hand at #tavern_game# before heading back to #home_biome#.",
        "Bramwell poured me #tavern_drink# the moment I walked in from #home_biome#.",
        "Passed through the crossroads on my hike from #home_biome#—#faire_chatter#.",
        "Along the trail from #home_biome#, folks were saying #zone_weather_report#.",
    ),
    "overworld_idle": (
        "#cap:travel_vibe# here in #biome_name#!",
        "heard #local_fish# loves biting #time_phrase# around #biome_name#",
        "spotted a rich vein of #local_mineral# not far from here!",
        "looking for fresh #local_herb# along the trails in #biome_name#",
        "traded #price# for #a:trade_item# back at #landmark#",
        "might head over to #other_biome# #time_phrase# to explore",
        "watch out—heard #monster# are #rumor_action# near #dungeon#",
        "nothing beats #tavern_drink# at The Pinecrest Inn after roaming #biome_name#",
        "anyone caught a shiny #local_fish# yet?",
        "almost tripped over #a:local_mineral# seam earlier!",
        "stopped by #landmark# #time_phrase#—#town_folk# had great stories",
        "spotted #wildlife# while passing through #other_biome#!",
        "glad I brought #gear_note# for #weather_mood# out here",
        "scholars at Crownwatch Library were studying #spell_lore# earlier",
        "if you find #a:local_herb# out here, #town_folk# will know its lore",
        "passerby from #other_biome# mentioned #zone_weather_report#",
        "wild how different the weather is—#zone_weather_report#",
        "thinking of hiking to #other_biome# next, heard #weather_mood# is lovely there #time_phrase#",
        "delvers coming out of the ruins talked about #dungeon_sighting#",
        "stay sharp if you're dungeon-crawling today—heard stories of #dungeon_sighting#",
        "word to the wise: #monster_quirk#",
        "funny thing you learn on the trail—#monster_quirk#",
        "if you're heading toward Crownwatch road, #faire_chatter#",
        "been saving up copper because #faire_chatter#",
        "ever check out the interiors? #interior_note#",
        "still thinking about how #interior_note#",
        "packed #trail_snack# and #gear_note# before setting out across #biome_name#",
        "#phase_vibe#—hard to beat roaming #biome_name# right now",
        "met a traveler bound for #other_biome# who traded #price# for #a:trade_item#",
        "thinking about hiring a mercenary from Captain Vane before tackling #dungeon#",
        "Brother Aldric's blessing saved my hide last time I ran into #monster# near #dungeon#",
        "bet #local_herb# from #biome_name# would fetch good copper at The Pinecrest Inn",
        "anyone brave enough to ride the Sunken Bell-Shrine shaft down toward Desecrated Fane?",
        "heard #town_folk# was asking travelers about #mineral# and #herb# from #other_biome#",
        "if your staff runs out of charges fighting #monster#, Cantor Orin at the Faire can top it off",
        "love watching #wildlife# whenever the road quiets down #time_phrase#",
    ),
    "townsfolk_librarian": (
        "We just cataloged new field notes on #spell_lore# from #dungeon#.",
        "Explorers coming in from #biome# keep bringing tales of #wildlife#.",
        "If you're researching #herb# or #mineral#, check the east shelves.",
        "Every trade and journey logged at #landmark# eventually reaches our Chronicle.",
        "A courier just brought word of #dungeon_sighting#—Scribe Corvus is indexing it now.",
        "Weather dispatches from the frontier note that #zone_weather_report#.",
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


_PHASE_VIBES: dict[str, tuple[str, ...]] = {
    "DAWN": (
        "first light is catching the ridges",
        "nothing beats a quiet dawn hike before the roads fill up",
        "morning dew is still fresh along the trail",
        "love how the horizon glows at daybreak",
    ),
    "DAY": (
        "clear daylight makes spotting ore seams and wild herbs so easy",
        "bright midday skies stretch all the way to the horizon",
        "plenty of daylight left for one more trail loop",
        "the afternoon breeze is keeping the trail comfortable",
    ),
    "SUNSET": (
        "these golden sunset shadows hit different",
        "twilight lanterns are starting to warm up across the realm",
        "better keep an eye out as dusk settles over the trails",
        "sunset colors across the sky are unreal right now",
    ),
    "NIGHT": (
        "the stars are out in full force tonight",
        "campfire glow under a starry sky is peak cozy",
        "night critters and glowing lanterns make the dark trails magical",
        "quiet night air carries campfire smoke for miles",
    ),
}


def build_biome_context(
    biome_id: str,
    phase_name: str | None = None,
) -> dict[str, str | tuple[str, ...]]:
    """Build live biome-local vocabulary slots (`biome_name`, `other_biome`, `phase_vibe`, `local_*`)."""
    _ensure_world_vocab()
    assert _WORLD_VOCAB_CACHE is not None
    assert _BIOME_FISH_CACHE is not None
    assert _BIOME_MINERAL_CACHE is not None
    assert _BIOME_HERB_CACHE is not None
    other_biomes = tuple(v for k, v in _BIOME_PRETTY.items() if k != biome_id) or _WORLD_VOCAB_CACHE["biome"]
    phase_key = (phase_name or "").strip().upper()
    return {
        "biome_name": _BIOME_PRETTY.get(biome_id, biome_id.title()),
        "other_biome": other_biomes,
        "phase_vibe": _PHASE_VIBES.get(phase_key, BASE_RULES["phase_vibe"]),
        "local_fish": _BIOME_FISH_CACHE.get(biome_id) or _WORLD_VOCAB_CACHE["fish"],
        "local_mineral": _BIOME_MINERAL_CACHE.get(biome_id) or _WORLD_VOCAB_CACHE["mineral"],
        "local_herb": _BIOME_HERB_CACHE.get(biome_id) or _WORLD_VOCAB_CACHE["herb"],
    }


def build_emergence_context(
    emergence: object | None,
    npc_id: str | None = None,
    rng: random.Random | None = None,
    biome_id: str | None = None,
) -> tuple[dict[str, str], list[str]]:
    """Extract live rumor, tuple-based pair stories, cross-zone weather, pantry status, & NPC mood/memory."""
    if emergence is None:
        return {}, []

    ctx: dict[str, str] = {}
    reactive: list[str] = []

    pantry = getattr(emergence, "pantry", None)
    if pantry is not None:
        ctx["daily_special"] = pantry.daily_special
        reactive.append("Bramwell's serving #daily_special# tonight—smells incredible!")
        reactive.append("Might hike to The Pinecrest Inn later—heard #daily_special# is on the menu.")

    pantry_tuple_fn = getattr(emergence, "pantry_status_tuple", None)
    if callable(pantry_tuple_fn):
        _ptag, p_phrase = pantry_tuple_fn()
        ctx["pantry_status"] = p_phrase
        reactive.append("Word from the kitchen: #pantry_status#.")

    pair_fn = getattr(emergence, "sample_pair_tuple", None)
    if callable(pair_fn):
        pair_story = pair_fn(rng=rng)
        if pair_story:
            ctx["pair_story"] = pair_story
            reactive.append("Saw #pair_story# earlier—good to see travelers looking out for each other.")
            reactive.append("Heard #pair_story# #time_phrase#!")
            reactive.append("Small world—someone mentioned #pair_story#.")

    cond_fn = getattr(emergence, "sample_biome_condition", None)
    if callable(cond_fn):
        b_cond = cond_fn(biome_id=biome_id, rng=rng)
        if b_cond:
            ctx["biome_condition"] = b_cond
            reactive.append("Scout report says #biome_condition#.")
            reactive.append("Out on the trails right now, #biome_condition#.")

    other_weather_fn = getattr(emergence, "sample_other_biome_weather", None)
    if callable(other_weather_fn):
        ow = other_weather_fn(exclude_biome=biome_id, rng=rng)
        if ow:
            ctx["other_biome_weather"] = ow
            reactive.append("Traveler passing through said #other_biome_weather#.")
            reactive.append("Funny how fast the weather shifts—heard #other_biome_weather#!")
            reactive.append("If you're heading out that way, word is #other_biome_weather#.")

    vis_handle = getattr(emergence, "visiting_explorer_handle", None)
    if vis_handle:
        ctx["visiting_explorer"] = str(vis_handle)
        reactive.append("Spotted #visiting_explorer# warming up at The Pinecrest Inn earlier!")
        reactive.append("Looks like #visiting_explorer# took a break from the trails to grab a mug at The Pinecrest Inn.")

    records = getattr(emergence, "records", None)
    if records is not None:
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

    # Unified virtual explorer pool (LOD 2+): subtle crowd-movement rumor.
    ve = getattr(emergence, "virtual_explorers", None)
    if ve is not None:
        c_rumor = ve.sample_crowd_rumor(rng=rng)
        if c_rumor:
            ctx["crowd_rumor"] = c_rumor
            reactive.append("Heard from the trails—#crowd_rumor#.")
            reactive.append("Must be good coin out there; #crowd_rumor#.")

    sample_fn = getattr(emergence, "sample_rumor", None)
    if callable(sample_fn):
        rumor = sample_fn(rng=rng)
        if rumor:
            ctx["recent_rumor"] = rumor
            reactive.append("Did you hear? #recent_rumor#!")
            reactive.append("Word going around is that #recent_rumor#.")
            reactive.append("Everyone on the road is talking about how #recent_rumor#.")

    # 1. NPC-to-NPC social gossip (friendships, rivalries, partnerships)
    gossip_fn = getattr(emergence, "sample_relationship_gossip", None)
    if callable(gossip_fn):
        gossip = gossip_fn(rng=rng)
        if gossip:
            ctx["social_gossip"] = gossip
            reactive.append("Between us, #social_gossip#.")
            reactive.append("Ha—heard #social_gossip#!")

    # 2. Active Regional World Pulse conditions (actionable tips!)
    pulse_fn = getattr(emergence, "sample_world_pulse_rumor", None)
    if callable(pulse_fn):
        pulse_r = pulse_fn(rng=rng)
        if pulse_r:
            ctx["world_pulse"] = pulse_r
            reactive.append("Heads up—travelers say #world_pulse#!")
            reactive.append("If you're heading out soon, #world_pulse#.")
            reactive.append("Worth knowing before you pack up camp: #world_pulse#.")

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
                reactive.append("Feeling #npc_mood# after I #npc_memory#.")
                reactive.append("Still thinking about how I #npc_memory#!")
            if st.purse_copper < 5:
                reactive.append("My coin purse is bone dry—only Friendly (0c) dice for me tonight!")

    return ctx, reactive


def is_economy_dialogue(line: str, emergence_ctx: Mapping[str, object] | None = None) -> bool:
    """Return True if `line` was expanded from a live market rumor or trade price remark."""
    if not line or not emergence_ctx:
        return False
    m_rumor = emergence_ctx.get("market_rumor")
    if isinstance(m_rumor, str) and m_rumor and m_rumor in line:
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
        cand = expand_grammar(tpl, rng=r, context=context)
        best = cand
        if cand not in recent_set:
            return cand
    return best
