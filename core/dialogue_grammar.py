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
        "Ancient Tech Vault",
        "Shattered Keep",
        "Smuggler's Grotto",
        "Sporecap Sanctum",
    ),
    "monster": (
        "Ogres",
        "Ogre Mages",
        "armored Orcs",
        "packs of Goblins",
        "sword-wielding Pirates",
        "shambling Zombies",
        "rattle-boned Skeletons",
        "armored Undead Clerics",
        "Red Salamanders",
        "trident-toting Badgers",
        "spore-slinging Mushroom Folk",
    ),
    "spell_lore": (
        "Apprentice's Magic Bolt",
        "Adept's Magic Bolt",
        "Adept's Enrage",
        "Apprentice's Heal",
        "Apprentice's Bless",
        "Apprentice's Regen",
        "clerical warding magic",
        "ember-charged bolts",
    ),
    "landmark": (
        "Crownwatch Library",
        "The Pinecrest Inn",
        "Crownwatch Market Square",
        "the Grand Chronicle Lectern",
        "Pinewood Cabin",
        "Frozen Lake Dock",
        "the Coral Cove fishing pier",
        "the Dark Forest wagon trail",
    ),
    "wildlife": (
        "the brown horses in Dark Forest",
        "waddling penguins on Alpine Peaks",
        "bushy-tailed squirrels in the outer valley",
        "white stoats in Boreal Taiga",
        "marsh frogs in Lantern Fen",
        "will-o'-wisps drifting over Mushroom Hollow",
        "beach crabs down at Coral Cove",
    ),
    "weather_mood": (
        "crisp mountain air",
        "warm canyon updrafts",
        "a cool pine breeze",
        "golden afternoon light",
        "lantern-lit dusk",
        "clear starlight overhead",
        "a gentle mist off the water",
    ),
    "gear_note": (
        "freshly oiled boots",
        "a waxed travel cloak",
        "a sturdy mining pick",
        "a lucky fishing bobber",
        "a pocket field journal",
        "a bundle of dry tinder",
        "a spare lantern wick",
    ),
    "town_folk": (
        "Innkeeper Bramwell",
        "Archivist Aldous",
        "Lorekeeper Mirabel",
        "Scribe Corvus",
        "Curator Isolde",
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
    ),
    "rumor_action": (
        "prowling the entrance",
        "guarding the old stonework",
        "ambushing careless scouts",
        "hoarding piles of copper",
        "stirring up trouble",
        "channeling #spell_lore#",
        "patrolling the outer ruins",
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
    ),
    "home_biome": (
        "Coral Cove",
        "Dwarven Mountains",
        "Lantern Fen",
        "Emerald Valley",
        "Red-Rock Mesa",
    ),
    "room_praise": (
        "best feather mattress north of Red-Rock Mesa",
        "the hearth downstairs warms the whole second floor",
        "quietest sleep I've had all week",
        "bigger on the inside than it looks from the road",
        "Bramwell keeps these rooms spotless",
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
        "Need a dry bed? Ask me about rooms—or buy a permanent room with a stash chest for 10g!",
        "Just traded #price# for #a:trade_item# from a caravan passing through #biome#.",
        "Leave your boots by the fire, friend—no #monster# ever cross this threshold.",
    ),
    "tavern_scout": (
        "Hiked all the way back from #biome# #time_phrase#—this hearth feels like heaven.",
        "Spotted #monster# #rumor_action# outside #dungeon#!",
        "If you're heading toward #biome#, pack #a:trade_item# and watch the ridgeline.",
        "Nothing beats #tavern_drink# after scouting #biome# all day.",
        "Paid #price# for #a:trade_item# before the trail got steep.",
        "Always down for #tavern_game# once my boots dry out.",
    ),
    "tavern_tinker": (
        "Traded #price# for #a:trade_item# out in #biome#!",
        "Found a gleaming vein of #mineral# near #biome# #time_phrase#.",
        "If you delve into #dungeon#, bring a sharp blade and spare #mineral# rivets.",
        "Solid timber work in this inn—bet a dwarf from #biome# helped lay these beams.",
        "One more mug of #tavern_drink# and I'm heading back to #biome#.",
        "Sold #a:trade_item# for #big_price#—drinks are almost on me!",
    ),
    "tavern_bard": (
        "I'm composing a ballad about #monster# haunting #dungeon#!",
        "Have you ever seen #biome# #time_phrase#? Pure magic.",
        "Every traveler who walks in from #biome# brings a brand-new verse.",
        "Someone wagered #price# at #tavern_game# and nearly brought the house down!",
        "A mug of #tavern_drink# keeps the voice warm for the midnight chorus.",
        "Wrote a whole stanza about someone catching #a:fish# #time_phrase#.",
    ),
    "tavern_angler": (
        "Swear I hooked #a:fish# near #biome# #time_phrase#!",
        "Nearly landed a shiny #fish#, but it thrashed free right at the bank!",
        "Nothing beats drying your waders by the fire with #tavern_drink#.",
        "Traded #a:fish# for #price# on my way up from #biome#.",
        "If you're patient out in #biome#, #a:fish# is worth every minute of the wait.",
        "Clearing #monster# away from the water earned me enough copper for #tavern_food#.",
    ),
    "tavern_forager": (
        "Gathered fresh #herb# along the ridge in #biome# #time_phrase#!",
        "Bramwell paid me #price# for a fresh bundle of #herb# for his #tavern_drink#.",
        "You won't find finer #herb# anywhere outside #biome#.",
        "A quiet tavern corner with #tavern_food# is the best place to sort a full satchel.",
        "Saw #monster# near #dungeon# while searching for rare #herb#—turned right around!",
        "Swapped #a:trade_item# for some dried #herb# from #biome#.",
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
    ),
    "overworld_idle": (
        "#cap:travel_vibe# here in #biome_name#!",
        "heard #local_fish# loves biting #time_phrase# around #biome_name#",
        "spotted a rich vein of #local_mineral# not far from here!",
        "looking for fresh #local_herb# along the trails in #biome_name#",
        "traded #price# for #a:trade_item# back at #landmark#",
        "might head over to #biome# #time_phrase# to explore",
        "watch out—heard #monster# are #rumor_action# near #dungeon#",
        "nothing beats #tavern_drink# at The Pinecrest Inn after roaming #biome_name#",
        "anyone caught a shiny #local_fish# yet?",
        "almost tripped over #a:local_mineral# seam earlier!",
        "stopped by #landmark# #time_phrase#—#town_folk# had great stories",
        "spotted #wildlife# while passing through #biome#!",
        "glad I brought #gear_note# for #weather_mood# out here",
        "scholars at Crownwatch Library were studying #spell_lore# earlier",
        "if you find #a:local_herb# out here, #town_folk# will know its lore",
    ),
    "townsfolk_librarian": (
        "We just cataloged new field notes on #spell_lore# from #dungeon#.",
        "Explorers coming in from #biome# keep bringing tales of #wildlife#.",
        "If you're researching #herb# or #mineral#, check the east shelves.",
        "Every trade and journey logged at #landmark# eventually reaches our Chronicle.",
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


def build_biome_context(biome_id: str) -> dict[str, str | tuple[str, ...]]:
    """Build live biome-local vocabulary slots (`biome_name`, `local_fish`, `local_mineral`, `local_herb`)."""
    _ensure_world_vocab()
    assert _WORLD_VOCAB_CACHE is not None
    assert _BIOME_FISH_CACHE is not None
    assert _BIOME_MINERAL_CACHE is not None
    assert _BIOME_HERB_CACHE is not None
    return {
        "biome_name": _BIOME_PRETTY.get(biome_id, biome_id.title()),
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
    """Extract live rumor, tuple-based pair stories, biome conditions, pantry status, & NPC mood/memory."""
    if emergence is None:
        return {}, []

    ctx: dict[str, str] = {}
    reactive: list[str] = []

    pantry = getattr(emergence, "pantry", None)
    if pantry is not None:
        ctx["daily_special"] = pantry.daily_special
        reactive.append("Bramwell's serving #daily_special# tonight—smells incredible!")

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

    cond_fn = getattr(emergence, "sample_biome_condition", None)
    if callable(cond_fn):
        b_cond = cond_fn(biome_id=biome_id, rng=rng)
        if b_cond:
            ctx["biome_condition"] = b_cond
            reactive.append("Scout report says #biome_condition#.")

    vis_handle = getattr(emergence, "visiting_explorer_handle", None)
    if vis_handle:
        ctx["visiting_explorer"] = str(vis_handle)
        reactive.append("Spotted #visiting_explorer# warming up at The Pinecrest Inn earlier!")

    records = getattr(emergence, "records", None)
    if records is not None:
        ctx["darts_champ"] = f"{records.darts_holder} ({records.darts_best_score} pts)"
        ctx["dice_champ"] = f"{records.dice_holder} ({records.dice_best_streak}-win streak)"
        reactive.append("Heard #darts_champ# holds the Pinecrest Darts record right now!")
        reactive.append("Think you can beat #dice_champ# at the Poker Dice table?")

    sample_fn = getattr(emergence, "sample_rumor", None)
    if callable(sample_fn):
        rumor = sample_fn(rng=rng)
        if rumor:
            ctx["recent_rumor"] = rumor
            reactive.append("Did you hear? #recent_rumor#!")
            reactive.append("Word going around is that #recent_rumor#.")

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
