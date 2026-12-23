"""One-time story quest chain "The Letter That Never Arrived" (15 quests, five acts). Engine-agnostic.

Design: `docs/story_quest_plan.md`. Invariants:

- One story quest is active at a time; chain progress is read from `QuestLog.completed_counts` (never the
  trimmed `completed_ids`).
- Item objectives count only what is in the **pack**. An item left in the Inn stash does not count.
- A pickup stays available while its item is in neither the pack nor the stash, so the chain cannot strand and
  stashing cannot duplicate an item.
- A step that is not an item (ask someone, ring the bell) is recorded with `record_step`.
- Story quests are turned in through `turn_in` here (never the notice board or the mercenary errand).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NamedTuple

from assets.items.quest_items import REWARD_CHARM_ID, quest_item_catalog
from core.currency import Currency, format_copper
from core.economy import scale_income
from core.quests import Quest, QuestLog, QuestObjective

INNKEEPER_ID = "tavern_innkeeper"
HALVAR_ID = "hermit_halvar"
ASTRID_ID = "stargazer_astrid"
YSOLDE_ID = "taiga_trapper_ysolde"
BROKK_ID = "dwarven_forgemaster_brokk"
ORLAN_ID = "coral_navigator_orlan"
WICK_ID = "lamplighter_wick"
MAREN_ID = "bog_witch_maren"
MORROW_ID = "necromancer_morrow"
TAMSIN_ID = "necromancer_tamsin"
ALDOUS_ID = "lib_aldous"
CLERIC_ID = "cleric_aldric"
MALACHI_ID = "watchman_malachi"
CAPTAIN_ID = "castle_captain_aldric"
TABLE_ID = "fortress_table"  # the explorer notes in the Hollow Tree Fortress, read like a person

BELL_STEP = "bell"
WICK_STEP = f"talk:{WICK_ID}"

SATCHEL_SITE = "satchel"
CHART_EAST_SITE = "chart_east"
JOURNAL_SITE = "journal"
CHART_WEST_SITE = "chart_west"


@dataclass(frozen=True)
class Site:
    """A pickup in the world. `zone` is "overworld" (at `pos`), "tavern" or "sanctum" (of dungeon `theme`)."""

    label: str
    zone: str
    prop: str
    rgb: tuple[int, int, int] = (226, 208, 164)
    pos: tuple[float, float] = (0.0, 0.0)
    theme: str = ""


def _sanctum(label: str, prop: str, theme: str, rgb: tuple[int, int, int]) -> Site:
    return Site(label, "sanctum", prop, rgb, theme=theme)


SITES: dict[str, Site] = {
    SATCHEL_SITE: Site("[F] Pick Up the Weathered Satchel", "overworld", "satchel", pos=(-9.0, 127.0)),
    CHART_EAST_SITE: Site("[F] Take the Torn Chart", "tavern", "chart"),
    JOURNAL_SITE: Site("[F] Read the Weathered Journal", "overworld", "journal", pos=(15.6, 6.8)),
    CHART_WEST_SITE: _sanctum("[F] Take the Torn Chart", "chart", "sun_tomb", (226, 208, 164)),
    "anvil_glass": _sanctum("[F] Take the Anvil-Fused Glass", "shard", "echoing_caverns", (168, 226, 232)),
    "tide_shard": _sanctum("[F] Take the Tide-Worn Shard", "shard", "smugglers_grotto", (96, 196, 210)),
    "bone_page": _sanctum("[F] Take the Bone-Bound Page", "page", "the_ossuary", (222, 214, 190)),
    "cinder_shard": Site("[F] Take the Cinder Shard", "overworld", "shard", (232, 110, 62), pos=(-186.0, -60.0)),
    "reliquary": _sanctum("[F] Take the Reliquary", "reliquary", "forsaken_chapel", (190, 160, 92)),
    "keep_shard": _sanctum("[F] Take the Keep Shard", "shard", "shattered_keep", (244, 152, 72)),
    "drowned_shard": _sanctum("[F] Take the Drowned Shard", "shard", "desecrated_fane", (92, 148, 224)),
    "starless_shard": _sanctum("[F] Take the Starless Shard", "shard", "astral_realm", (168, 116, 236)),
    "cold_heart": _sanctum("[F] Take the Cold Heart", "heart", "crownwatch_catacombs", (150, 214, 255)),
}

# Which pickup supplies each item. Items not listed are gathered (fish, pelts, herbs) or handed over by an NPC.
ITEM_SITES: dict[str, str] = {
    "quest_satchel": SATCHEL_SITE,
    "quest_chart_east": CHART_EAST_SITE,
    "quest_chart_west": CHART_WEST_SITE,
    **{f"quest_{s}": s for s in (
        "anvil_glass", "tide_shard", "bone_page", "cinder_shard", "reliquary",
        "keep_shard", "drowned_shard", "starless_shard", "cold_heart",
    )},
}


class Goal(NamedTuple):
    """One journal line: either `count` of an `item` in the pack, or a `step` done in the world."""

    text: str
    item: str = ""
    count: int = 1
    step: str = ""


class Trade(NamedTuple):
    """An NPC who swaps one quest item for another part way through a quest."""

    npc: str
    give: str
    get: str
    line: str


@dataclass(frozen=True)
class StoryQuestSpec:
    quest_id: str
    title: str
    flavor: str
    giver: str
    giver_npc: str  # NPC who offers it ("" when a found object starts it)
    turn_in_npc: str
    turn_in_label: str
    objectives: tuple[Goal, ...]
    closing: str
    consumes: tuple[str, ...] = ()
    grants: tuple[str, ...] = ()
    xp: int = 0
    copper: int = 0
    trade: Trade | None = None
    hints: tuple[tuple[str, str], ...] = ()  # (step, what the person says)
    summary: str = ""  # plain-language goal shown under the flavor text when the quest is offered


_BRAMWELL = "Bramwell at The Pinecrest Inn"
_ASTRID = "Astrid at the Star Sanctum"

STORY_QUESTS: tuple[StoryQuestSpec, ...] = (
    # --- Act I: The Satchel
    StoryQuestSpec(
        "story_01_satchel", "Something Left Behind",
        "The strap is broken, not cut. Whoever carried this meant to come back for it. "
        "The flap bears an inn's ring of spilled cider.",
        "A Found Satchel", "", INNKEEPER_ID, _BRAMWELL,
        (Goal("Bring the satchel to Bramwell", "quest_satchel"),),
        "That ring is from my own mugs. Here, the letter isn't mine to open. You found it, you carry it.",
        consumes=("quest_satchel",), grants=("quest_sealed_letter",), xp=40, copper=20,
        summary=(
            "Take the satchel to Bramwell, the innkeeper at The Pinecrest Inn. The cider ring on the flap looks "
            "like it came from there."
        ),
    ),
    StoryQuestSpec(
        "story_02_room", "The Room at the Top of the Stairs",
        "\"Paid for two nights, slept one. Left before the kettle boiled. I don't go prying... but you might.\"",
        "Bramwell", INNKEEPER_ID, INNKEEPER_ID, _BRAMWELL,
        (Goal("Search the empty rooms upstairs", "quest_chart_east"),),
        "Red sands, is it? That's the old tomb on the mesa. Keep the chart. It's no use to me.",
        xp=60, copper=30,
        summary=(
            "Search the empty guest rooms upstairs at The Pinecrest Inn for anything the courier left behind, "
            "then show Bramwell what you find."
        ),
    ),
    StoryQuestSpec(
        "story_03_red_sands", "Red Sands",
        "\"Took the low road to spare my knees. Something under the sand is awake. If I don't come out, "
        "the chart goes to the one who watches from the top of the world.\"",
        "A Courier's Journal", "", HALVAR_ID, "Old Halvar in the Alpine Peaks",
        (Goal("Search the Sun Tomb sanctum", "quest_chart_west"),
         Goal("Show Halvar both halves", "quest_chart_east")),
        "Top of the world, eh? Not me. But I know who you mean. Hold on to those.",
        xp=150, copper=80,
        summary=(
            "Search the Sun Tomb sanctum for the other half of the courier's star chart, then take both halves to "
            "Old Halvar in the Alpine Peaks."
        ),
    ),
    # --- Act II: The Astronomer
    StoryQuestSpec(
        "story_04_climb", "Never Climb Empty-Handed",
        "\"She forgets to eat when the sky's doing something. It's been doing something for weeks.\"",
        "Old Halvar", HALVAR_ID, ASTRID_ID, _ASTRID,
        (Goal("Catch a Glacial Char", "ing_glacial_char"),
         Goal("Carry the east half", "quest_chart_east"),
         Goal("Carry the west half", "quest_chart_west")),
        "Fish. Oh, you wonderful thing. Now give me those halves... yes. Yes, that is the night I mean.",
        consumes=("ing_glacial_char", "quest_chart_east", "quest_chart_west"), xp=180, copper=90,
        summary=(
            "Fish up a Glacial Char in the Alpine Peaks, then bring it and both chart halves to Astrid at the "
            "Star Sanctum."
        ),
    ),
    StoryQuestSpec(
        "story_05_cracked_eye", "A Cracked Eye",
        "\"I counted one light falling. Then I counted again. I need a better eye before I say the number "
        "out loud.\"",
        "Astrid", ASTRID_ID, YSOLDE_ID, "Ysolde Kask at the Boreal Lodge",
        (Goal("Bring Ysolde a Wolf Pelt", "hide_wolf_pelt"),),
        "For glass, is it? Wrap it in this. As for the glass itself, ask the dwarf under the mountain.",
        consumes=("hide_wolf_pelt",), grants=("quest_lens_wrapping",), xp=200, copper=100,
        summary=(
            "Astrid needs a new lens. Get a Wolf Pelt from the snow wolves and take it to Ysolde Kask at the "
            "Boreal Lodge."
        ),
    ),
    StoryQuestSpec(
        "story_06_deep_glass", "Glass from the Deep",
        "\"Sand goes to glass in a hot enough forge. Ours has been cold an age. So why is there glass in it?\"",
        "Ysolde Kask", YSOLDE_ID, BROKK_ID, "Brokk Ironvein at the Deepforge",
        (Goal("Search the Echoing Caverns", "quest_anvil_glass"),
         Goal("Bring the wrapping to Brokk", "quest_lens_wrapping")),
        "Don't breathe on it. There. Best thing I've ground in forty years, and it's going to a stargazer.",
        consumes=("quest_anvil_glass", "quest_lens_wrapping"), grants=("quest_astrid_lens",), xp=350, copper=180,
        summary=(
            "Recover the fused glass from the Echoing Caverns sanctum, then take it and the lens wrapping to "
            "Brokk Ironvein at the Deepforge to be ground."
        ),
    ),
    StoryQuestSpec(
        "story_07_number", "The Number",
        "\"Carry it like an egg. And if she goes quiet when she looks through it, don't ask. Just wait.\"",
        "Brokk Ironvein", BROKK_ID, ASTRID_ID, _ASTRID,
        (Goal("Carry the lens to Astrid", "quest_astrid_lens"),),
        "...Seven. There were seven. Give me a moment before I tell you where.",
        consumes=("quest_astrid_lens",), xp=220, copper=100,
        summary=(
            "Deliver the finished lens to Astrid at the Star Sanctum so they can count the falling lights "
            "properly."
        ),
    ),
    # --- Act III: What the Dead Know
    StoryQuestSpec(
        "story_08_second_light", "The Second Light",
        "\"One went south. The sailor on the cove watches the water more than is healthy. Ask what the tide "
        "brought.\"",
        "Astrid", ASTRID_ID, ORLAN_ID, "Navigator Orlan at Coral Cove",
        (Goal("Search the Smuggler's Grotto", "quest_tide_shard"),),
        "That's what I've been hearing against the hull at night. Take no offence if I'm glad to see it gone.",
        consumes=("quest_tide_shard",), xp=400, copper=200,
        summary=(
            "Track the second fallen light: recover its shard from the Smuggler's Grotto sanctum and bring it to "
            "Navigator Orlan at Coral Cove."
        ),
    ),
    StoryQuestSpec(
        "story_09_ferry", "Ring for the Ferry",
        "\"Nobody's rung it in years. Lately it doesn't wait to be rung. Old Wick knows the way of it, and the "
        "witch knows what it costs.\"",
        "Navigator Orlan", ORLAN_ID, MAREN_ID, "Bog-Witch Maren in Lantern Fen",
        (Goal("Ask Old Wick the way", step=WICK_STEP),
         Goal("Gather Redcap Toadstools", "ing_redcap_toadstool", 3),
         Goal("Pull the Bell-Shrine rope", step=BELL_STEP)),
        "It answered you, then. It answers Morrow too, up at the Gallowmere graves. Go and ask why.",
        consumes=("ing_redcap_toadstool",), xp=300, copper=150,
        hints=((WICK_STEP, "Three red caps in your pocket before you touch that rope. The fen likes to be "
                           "paid. Maren will tell you the rest, if you come back."),),
        summary=(
            "Ask Old Wick in Lantern Fen how to call the ferry. Gather 3 Redcap Toadstools, ring the Bell-Shrine "
            "while carrying them, then see Bog-Witch Maren."
        ),
    ),
    StoryQuestSpec(
        "story_10_page", "A Page for a Page",
        "\"You want to know why they're getting up. We want something the Ossuary has been keeping. Neither of "
        "us need say please.\"",
        "Morrow Ashgrave", MORROW_ID, TAMSIN_ID, "Tamsin Rook at Gallowmere Cemetery",
        (Goal("Search the Ossuary sanctum", "quest_bone_page"),),
        "Our half of the bargain: a shelf number. Someone tried to warn you all, once. Politely, in writing.",
        consumes=("quest_bone_page",), grants=("quest_shelf_mark",), xp=450, copper=240,
        summary=(
            "Learn why the dead are rising: recover the Bone-Bound Page from the Ossuary sanctum and trade it to "
            "Tamsin Rook at Gallowmere Cemetery."
        ),
    ),
    # --- Act IV: The Sealed Warning
    StoryQuestSpec(
        "story_11_shelves", "Restricted Shelves",
        "\"Third case from the cold wall. Ask the old man nicely. He will not like that you know to ask.\"",
        "Tamsin Rook", TAMSIN_ID, CLERIC_ID, "Brother Aldric at Crownwatch Temple",
        (Goal("Take Aldous's copy to the Temple", "quest_unopened_copy"),),
        "Unread. All this time. Sit a moment... there is one more thing to deliver.",
        consumes=("quest_unopened_copy",), xp=250, copper=120,
        trade=Trade(ALDOUS_ID, "quest_shelf_mark", "quest_unopened_copy",
                    "\"Where did you get that number? ...No. Don't tell me. Take it to the Temple, and don't "
                    "read it on the way.\""),
        summary=(
            "Show the shelf number to Archivist Aldous at Crownwatch Library, then take the copy they give you, "
            "unread, to Brother Aldric at Crownwatch Temple."
        ),
    ),
    StoryQuestSpec(
        "story_12_return", "Return to Sender",
        "The letter is addressed to a house on a street that is no longer there. \"Find the watchman. Bring "
        "him something from where the street was.\"",
        "Brother Aldric", CLERIC_ID, MALACHI_ID, "Watchman Malachi at Cinderstead",
        (Goal("Carry the Sealed Letter", "quest_sealed_letter"),
         Goal("Search the Cinderstead crater", "quest_cinder_shard")),
        "That was my sister's door. Thank you. The Greenwood lot have been mapping the graves; look at their table.",
        consumes=("quest_sealed_letter", "quest_cinder_shard"), xp=350, copper=180,
        summary=(
            "Deliver the letter at last: recover a Cinder Shard from the Cinderstead crater and bring both to "
            "Watchman Malachi."
        ),
    ),
    StoryQuestSpec(
        "story_13_table", "Notes on a Planning Table",
        "\"They aren't robbing graves. They're putting things back in them. Count the green ones.\"",
        "A Planning Table", TABLE_ID, TABLE_ID, "the planning table in the Hollow Tree",
        (Goal("Search the Forsaken Chapel", "quest_reliquary"),),
        "You set the reliquary on the map. Under it, in fresh ink: \"The stargazer should hear this.\"",
        consumes=("quest_reliquary",), xp=550, copper=300,
        summary=(
            "Find out what is being put back in the graves: recover the reliquary from the Forsaken Chapel "
            "sanctum and bring it to this table."
        ),
    ),
    # --- Act V: The Falling Stars
    StoryQuestSpec(
        "story_14_remains", "What Remains",
        "\"Three left. One in fire, one under a bell, one somewhere my lens insists is not a place.\"",
        "Astrid", ASTRID_ID, ASTRID_ID, _ASTRID,
        (Goal("Search the Shattered Keep", "quest_keep_shard"),
         Goal("Search the Desecrated Fane", "quest_drowned_shard"),
         Goal("Search the Astral Realm", "quest_starless_shard")),
        "Six accounted for. The seventh fell first, and someone built a castle on it. Ask the captain.",
        consumes=("quest_keep_shard", "quest_drowned_shard", "quest_starless_shard"), xp=900, copper=500,
        summary=(
            "Recover three star shards from the sanctums of the Shattered Keep, Desecrated Fane and Astral Realm, "
            "in any order, then return to Astrid."
        ),
    ),
    StoryQuestSpec(
        "story_15_crown", "Under the Crown",
        "\"We keep that door shut for a reason. I was never told the reason. I'd like to hear it, if you come "
        "back up.\"",
        "Captain Aldric", CAPTAIN_ID, ASTRID_ID, _ASTRID,
        (Goal("Search the Crownwatch Catacombs", "quest_cold_heart"),),
        "It's quiet. For the first time in weeks the whole sky is quiet. Here. This one stayed warm.",
        consumes=("quest_cold_heart",), grants=(REWARD_CHARM_ID,), xp=1500, copper=900,
        summary=(
            "Go through the sealed door to the Crownwatch Catacombs, recover what lies in the sanctum, and take "
            "it to Astrid."
        ),
    ),
)
STORY_BY_ID: dict[str, StoryQuestSpec] = {s.quest_id: s for s in STORY_QUESTS}


@dataclass(frozen=True)
class StoryNote:
    """What a story window shows. `action` is "accept", "turn_in", "trade", "step" or "" (nothing to do but read)."""

    title: str
    body: str
    action: str = ""
    quest_id: str = ""
    summary: str = ""


def offer_note(spec: StoryQuestSpec, action: str = "accept") -> StoryNote:
    """The window that introduces `spec`: its flavor text plus the plain-language goal."""
    return StoryNote(spec.title, spec.flavor, action, spec.quest_id, spec.summary)


def _count(quest_log: QuestLog, inventory: Any, item_id: str) -> int:
    return quest_log.count_items(inventory, item_id)


def item_name(item_id: str) -> str:
    if item_id.startswith("quest_") or item_id == REWARD_CHARM_ID:
        return quest_item_catalog()[item_id].name
    from assets.items.catalog import get_item

    return get_item(item_id).name


def active_story(quest_log: QuestLog) -> Quest | None:
    return next((q for q in quest_log.active() if q.template_id in STORY_BY_ID), None)


def next_spec(quest_log: QuestLog) -> StoryQuestSpec | None:
    """The quest that can be started now (None while one is active or once the chain is finished)."""
    if active_story(quest_log) is not None:
        return None
    return next((s for s in STORY_QUESTS if not quest_log.is_template_completed(s.quest_id)), None)


def turn_in_verb(quest_log: QuestLog | None, quest: Quest) -> str:
    """"Return to" for someone the player has already dealt with, "Seek out" for a first visit.

    Notice-board and other side quests are turned in where they were taken, so they always return.
    """
    spec = STORY_BY_ID.get(quest.template_id)
    if spec is None:
        return "Return to"
    visited = {spec.giver_npc}
    for past in STORY_QUESTS:
        if quest_log is not None and quest_log.is_template_completed(past.quest_id):
            visited |= {past.giver_npc, past.turn_in_npc}
            visited |= {step.removeprefix("talk:") for step, _line in past.hints}
            if past.trade is not None:
                visited.add(past.trade.npc)
    return "Return to" if spec.turn_in_npc in visited else "Seek out"


def build_quest(spec: StoryQuestSpec) -> Quest:
    return Quest(
        quest_id=spec.quest_id,
        title=spec.title,
        description=spec.flavor,
        category="exploration",
        giver=spec.giver,
        objectives=[
            QuestObjective(text=g.text, kind="have_item", target_id=g.item, target=g.count) if g.item
            else QuestObjective(text=g.text, kind="story_step", target_id=g.step)
            for g in spec.objectives
        ],
        xp_reward=spec.xp,
        reward_copper=scale_income(spec.copper),
        term="story",
        source_type="npc" if spec.giver_npc else "world",
        source_id=spec.turn_in_npc,
        turn_in_label=spec.turn_in_label,
        repeatable=False,
    )


def accept(quest_log: QuestLog, quest_id: str) -> bool:
    spec = next_spec(quest_log)
    if spec is None or spec.quest_id != quest_id or not quest_log.accept(build_quest(spec)):
        return False
    quest_log.sync_items()
    return True


def _give(inventory: Any, item_id: str) -> bool:
    return inventory.add_item(quest_item_catalog()[item_id].to_inventory_item()) is not None


def _takes(inventory: Any, item_id: str, amount: int) -> list[tuple[Any, int, int]]:
    """Plan removing `amount` of `item_id` as `(bag, slot, quantity)`, plain ingredients before shiny ones."""
    ids = (item_id, f"{item_id}_shiny") if item_id.startswith("ing_") else (item_id,)
    plan: list[tuple[Any, int, int]] = []
    for wanted in ids:
        for bag in inventory.bags:
            for idx, item in enumerate(bag.slots):
                if amount > 0 and item is not None and item.item_id == wanted:
                    used = min(amount, item.quantity)
                    plan.append((bag, idx, used))
                    amount -= used
    return plan


def _apply(plan: list[tuple[Any, int, int]]) -> None:
    for bag, idx, used in plan:
        if bag.slots[idx].quantity <= used:
            bag.remove(idx)
        else:
            bag.slots[idx].quantity -= used


def pick_guest_room(rooms: Any, doors: Any, player_rooms: tuple) -> Any:
    """The upstairs room that holds the chart: never the player's own, then vacant, then one whose guest is out."""
    locked = {d.room_number: d.is_locked for d in doors}
    return min(
        rooms,
        key=lambda r: (r.room_number in player_rooms, r.occupied, r.guest_present,
                       locked.get(r.room_number, False), r.room_number),
    )


def available_sites(quest_log: QuestLog, pack: Any, stash: Any) -> list[str]:
    """Pickup sites that should exist in the world right now."""
    sites: list[str] = []
    quest = active_story(quest_log)
    if quest is not None:
        for obj in quest.objectives:
            site = ITEM_SITES.get(obj.target_id or "")
            if site and not _count(quest_log, pack, obj.target_id) and not _count(quest_log, stash, obj.target_id):
                sites.append(site)
        return sites
    spec = next_spec(quest_log)
    if spec is not None and not spec.giver_npc:
        sites.append(SATCHEL_SITE if spec is STORY_QUESTS[0] else JOURNAL_SITE)
    return sites


def use_site(site: str, quest_log: QuestLog, pack: Any, stash: Any) -> tuple[bool, str, StoryNote | None]:
    """`[F]` on a pickup. Returns `(ok, message, note to show)`; a full pack leaves the pickup in place."""
    if site not in available_sites(quest_log, pack, stash):
        return False, "", None
    spec = next_spec(quest_log)
    if site == JOURNAL_SITE:
        return True, "", offer_note(spec)
    item_id = next(i for i, s in ITEM_SITES.items() if s == site)
    if not _give(pack, item_id):
        return False, "Your pack is full.", None
    note = None
    if site == SATCHEL_SITE and spec is not None:
        accept(quest_log, spec.quest_id)
        note = offer_note(spec, "")  # already accepted: the window only closes
    quest_log.sync_items()
    return True, f"You picked up: {item_name(item_id)}.", note


def npc_note(quest_log: QuestLog, pack: Any, stash: Any, npc_id: str) -> StoryNote | None:
    """The story business `npc_id` has with the player right now, if any."""
    quest = active_story(quest_log)
    if quest is None:
        spec = next_spec(quest_log)
        if spec is not None and spec.giver_npc == npc_id:
            return offer_note(spec)
        return None
    spec = STORY_BY_ID[quest.template_id]
    quest_log.sync_items()
    trade = spec.trade
    if trade is not None and trade.npc == npc_id and not _count(quest_log, pack, trade.get):
        if _count(quest_log, pack, trade.give):
            return StoryNote(spec.title, trade.line, "trade", spec.quest_id)
        if _count(quest_log, stash, trade.give):
            return StoryNote(spec.title, f"You left the {item_name(trade.give)} in your stash. Bring it with you.")
        return None
    for step, line in spec.hints:
        if step == f"talk:{npc_id}" and any(o.target_id == step and not o.done for o in quest.objectives):
            return StoryNote(spec.title, line, "step", spec.quest_id)
    if spec.turn_in_npc != npc_id:
        return None
    if quest.check_completed():
        return StoryNote(spec.title, spec.closing, "turn_in", spec.quest_id)
    stashed = [
        item_name(o.target_id) for o in quest.objectives
        if o.kind == "have_item" and not o.done and _count(quest_log, stash, o.target_id)
    ]
    if stashed:
        return StoryNote(spec.title, f"You left the {' and the '.join(stashed)} in your stash. Bring it with you.")
    return None


def trade(quest_id: str, quest_log: QuestLog, pack: Any, npc_id: str) -> tuple[bool, str]:
    spec = STORY_BY_ID.get(quest_id)
    if spec is None or spec.trade is None or spec.trade.npc != npc_id or quest_log.get(quest_id) is None:
        return False, ""
    plan = _takes(pack, spec.trade.give, 1)
    if not plan:
        return False, ""
    _apply(plan)
    _give(pack, spec.trade.get)  # always fits: the item just handed over freed a slot
    quest_log.sync_items()
    return True, f"Received: {item_name(spec.trade.get)}."


def record_step(quest_log: QuestLog, step: str) -> tuple[bool, str]:
    """Mark a world step done. Returns `(progressed, message)`; the bell needs the quest's items in the pack."""
    quest = active_story(quest_log)
    if quest is None:
        return False, ""
    goal = next((o for o in quest.objectives if o.kind == "story_step" and o.target_id == step and not o.done), None)
    if goal is None:
        return False, ""
    quest_log.sync_items()
    if step == BELL_STEP and not all(o.done for o in quest.objectives if o.kind == "have_item"):
        return False, "The bell tolls, but nothing answers. You came empty-handed."
    goal.current = goal.target
    return True, f"{quest.title}: {goal.text}."


def turn_in(quest_id: str, quest_log: QuestLog, pack: Any, currency: Currency | None) -> tuple[bool, str, int]:
    """Take the items, grant the rewards. Returns `(ok, message, xp)`; nothing changes unless it succeeds."""
    quest = quest_log.get(quest_id)
    spec = STORY_BY_ID.get(quest_id)
    if quest is None or spec is None:
        return False, "That quest is not in your journal.", 0
    quest_log.sync_items()
    if not quest.check_completed() or not all(
        _count(quest_log, pack, o.target_id) >= o.target for o in quest.objectives if o.kind == "have_item"
    ):
        return False, f"You are missing something for '{spec.title}'.", 0
    plan: list[tuple[Any, int, int]] = []
    for item_id in spec.consumes:
        plan += _takes(pack, item_id, next((g.count for g in spec.objectives if g.item == item_id), 1))
    freed = sum(1 for bag, idx, used in plan if bag.slots[idx].quantity <= used)
    if len(spec.grants) > freed + (pack.visible_capacity - pack.used_slots):
        return False, "Your pack is full.", 0
    _apply(plan)
    for item_id in spec.grants:
        _give(pack, item_id)
    ok, _msg, _quest = quest_log.turn_in(quest_id, currency)
    if not ok:
        return False, "Could not turn that in.", 0
    bits = [f"+{format_copper(quest.reward_copper)}", f"+{quest.xp_reward} XP"]
    bits += [item_name(i) for i in spec.grants]
    return True, f"Completed '{spec.title}' ({', '.join(bits)})", quest.xp_reward
