"""Multi-Location Realm Mailboxes (`core/mailbox.py`, zero-GPU, engine-agnostic).

Physical postboxes at four settlements (Pinecrest Inn, Crownwatch Village, Grand Merchant Faire,
and Hearthwind Camp on the Far Shore) share one player inbox. Letters arrive quietly on calendar
beats (zero toast spam per the emergence silence rule) — the physical red flag flips UP whenever
unread mail is waiting.

Each letter is readable via `LetterUI` and may carry a small gift (common herbs, flowers,
small reagents, or a few spare coppers) claimed automatically when first opened at a physical
mailbox. Some letters arrive with no gift at all — just a warm note, local gossip, or word
that finally caught up with the sender about something the player did days earlier.

Persisted by `EmergenceManager` under `"mailbox"`.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from typing import Any

from assets.items import get_item, make_inventory_item
from core.explorer_roster import WANDERER_HANDLES, WANDERER_HOMES

MAILBOX_REACH: float = 2.2
MAX_INBOX: int = 12
MAX_UNREAD: int = 6
POSTAGE_COPPER: int = 5
REPLY_CHANCE: float = 0.65
REPLY_COOLDOWN_HOURS: float = 24.0
MAX_PENDING_REPLIES: int = 6

# Postal-lag pacing for emergent letters that reflect recent player deeds:
# news has to travel by road (or ship from the Far Shore) before someone writes and posts a letter.
DEED_MIN_AGE_DAYS: int = 2
DEED_MIN_AGE_HOURS: float = 36.0
DEED_FAR_SHORE_MIN_DAYS: int = 3
DEED_FAR_SHORE_MIN_HOURS: float = 60.0
DEED_MAX_AGE_DAYS: int = 14
DEED_MAIL_COOLDOWN_DAYS: int = 5
MAX_RECENT_DEEDS: int = 16
RUMOR_MIN_AGE_HOURS: float = 24.0
_RECENT_NOTE_MEMORY: int = 8

_FAR_SHORE_BIOMES: frozenset[str] = frozenset({"far_shore", "farshore", "savannah", "jungle", "flats"})

_BIOME_LABELS: dict[str, str] = {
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
    "crownwatch": "Crownwatch",
    "cinderstead": "Cinderstead",
    "far_shore": "the Far Shore",
    "farshore": "Wyrmfall Strand",
    "savannah": "Ember Savannah",
    "jungle": "Primeval Jungle",
    "flats": "Drowning Flats",
}

# Verified small botanical & trail gifts (all resolve via `assets.items.get_item`).
COMMON_HERB_FLOWER_GIFTS: tuple[str, ...] = (
    "ing_orange_milkweed",
    "ing_black_eyed_susan",
    "ing_wild_clover",
    "ing_western_sword_fern",
    "ing_alpine_bearberry",
    "ing_wild_blueberry",
    "ing_rock_fern",
    "ing_swamp_milkweed",
    "ing_western_thistle",
    "ing_scurvy_cress",
    "ing_crownwatch_sage",
)

UNCOMMON_HERB_FLOWER_GIFTS: tuple[str, ...] = (
    "ing_prairie_sunflower",
    "ing_common_lavender",
    "ing_desert_rosemary",
    "ing_wild_blackberry",
    "ing_blue_of_the_heavens",
    "ing_boreal_juniper",
)

SMALL_UTILITY_GIFTS: tuple[str, ...] = (
    "rg_empty_vial",
    "rg_spring_water",
    "rg_brine_salt",
    "rg_honeycomb",
    "rg_verdigris_powder",
    "wood_pine",
)

BIOME_MAIL_GIFTS: dict[str, tuple[str, ...]] = {
    "mesa": ("ing_orange_milkweed", "ing_desert_rosemary"),
    "prairie": ("ing_black_eyed_susan", "ing_wild_clover", "ing_prairie_sunflower"),
    "valley": ("ing_western_sword_fern", "ing_wild_blackberry", "rg_honeycomb"),
    "alpine": ("ing_alpine_bearberry", "ing_blue_of_the_heavens", "rg_spring_water"),
    "taiga": ("ing_wild_blueberry", "ing_boreal_juniper", "wood_pine"),
    "dwarven": ("ing_rock_fern", "ing_common_lavender", "rg_verdigris_powder"),
    "fen": ("ing_swamp_milkweed", "rg_empty_vial"),
    "badlands": ("ing_western_thistle", "ing_orange_milkweed"),
    "coast": ("ing_scurvy_cress", "rg_brine_salt"),
    "hollow": ("ing_western_sword_fern", "rg_empty_vial"),
    "dark_forest": ("ing_western_sword_fern", "ing_wild_blackberry"),
    "crownwatch": ("ing_crownwatch_sage", "ing_wild_clover", "rg_honeycomb"),
    "cinderstead": ("ing_western_thistle", "rg_empty_vial"),
    "far_shore": ("ing_scurvy_cress", "rg_brine_salt"),
    "farshore": ("ing_scurvy_cress", "rg_brine_salt"),
    "savannah": ("ing_orange_milkweed", "ing_western_thistle"),
    "jungle": ("ing_western_sword_fern", "rg_spring_water"),
    "flats": ("ing_scurvy_cress", "rg_brine_salt"),
}


@dataclass(frozen=True)
class MailboxSite:
    box_id: str
    name: str
    biome: str
    x: float
    z: float
    rot_deg: float = 0.0


MAILBOX_SITES: tuple[MailboxSite, ...] = (
    MailboxSite("pinecrest", "Pinecrest Inn Postbox", "valley", -5.2, 135.0, 0.0),
    MailboxSite("crownwatch", "Crownwatch Town Post", "crownwatch", 124.2, 184.0, 0.0),
    MailboxSite("faire", "Grand Faire Courier Post", "prairie", 58.0, 190.5, 0.0),
    MailboxSite("hearthwind", "Hearthwind Signal Post", "savannah", 2082.0, 88.0, 180.0),
)
MAILBOX_BY_ID: dict[str, MailboxSite] = {m.box_id: m for m in MAILBOX_SITES}


def nearest_mailbox(px: float, pz: float) -> MailboxSite | None:
    best: MailboxSite | None = None
    best_d2 = MAILBOX_REACH * MAILBOX_REACH
    for site in MAILBOX_SITES:
        d2 = (px - site.x) ** 2 + (pz - site.z) ** 2
        if d2 <= best_d2:
            best_d2 = d2
            best = site
    return best


def _pretty_biome(biome: str) -> str:
    b = str(biome or "").strip().lower()
    if b in _BIOME_LABELS:
        return _BIOME_LABELS[b]
    return b.replace("_", " ").title() if b else "the road"


def _item_display_name(item_id: str) -> str:
    it = get_item(item_id) if item_id else None
    return str(it.name) if it is not None else ""


@dataclass
class MailLetter:
    letter_id: str
    sender: str
    subject: str
    body: str
    day_sent: int
    gift_copper: int = 0
    gift_item_id: str = ""
    gift_qty: int = 1
    read: bool = False
    claimed: bool = False

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.letter_id,
            "fr": self.sender,
            "sb": self.subject,
            "bd": self.body,
            "dy": self.day_sent,
        }
        if self.gift_copper:
            d["gc"] = self.gift_copper
        if self.gift_item_id:
            d["gi"] = self.gift_item_id
            if self.gift_qty != 1:
                d["gq"] = self.gift_qty
        if self.read:
            d["rd"] = True
        if self.claimed:
            d["cl"] = True
        return d

    @classmethod
    def from_dict(cls, data: Any) -> MailLetter | None:
        if not isinstance(data, dict) or not data.get("id"):
            return None
        try:
            return cls(
                letter_id=str(data["id"]),
                sender=str(data.get("fr", "Realm Post")),
                subject=str(data.get("sb", "A Short Note")),
                body=str(data.get("bd", "")),
                day_sent=max(0, int(data.get("dy", 0))),
                gift_copper=max(0, int(data.get("gc", 0))),
                gift_item_id=str(data.get("gi", "")),
                gift_qty=max(1, int(data.get("gq", 1))),
                read=bool(data.get("rd", False)),
                claimed=bool(data.get("cl", False)),
            )
        except (TypeError, ValueError):
            return None


@dataclass
class PlayerDeed:
    """A notable player action recorded so mail can occasionally reference it days later."""

    deed_id: str
    kind: str
    subject: str
    biome: str
    day_happened: int
    hour_happened: float
    referenced: bool = False

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.deed_id,
            "k": self.kind,
            "s": self.subject,
            "b": self.biome,
            "d": self.day_happened,
            "h": round(self.hour_happened, 2),
        }
        if self.referenced:
            d["r"] = True
        return d

    @classmethod
    def from_dict(cls, data: Any) -> PlayerDeed | None:
        if not isinstance(data, dict) or not data.get("k"):
            return None
        try:
            return cls(
                deed_id=str(data.get("id") or f"{data['k']}:{data.get('d', 0)}"),
                kind=str(data["k"]),
                subject=str(data.get("s", "")),
                biome=str(data.get("b", "valley")),
                day_happened=max(0, int(data.get("d", 0))),
                hour_happened=max(0.0, float(data.get("h", 0.0))),
                referenced=bool(data.get("r", False)),
            )
        except (TypeError, ValueError):
            return None


# (sender, subject, body, gift_copper, gift_item_id, gift_qty)
# Index 0 is always Bramwell's Day-0 welcome note (carries 25c).
_TOWNSFOLK_NOTES: tuple[tuple[str, str, str, int, str, int], ...] = (
    (
        "Bramwell (Pinecrest Inn)",
        "Garden & Pond Check-In",
        "Hope the roads are treating you kindly.\n\n"
        "Don't forget you can water your herb bed once a day (unless the valley rain "
        "beats you to it) and toss scraps into the compost bin beside the fence. "
        "The pond fish perk up nicely when you feed them a common herb too.",
        25,
        "",
        1,
    ),
    (
        "Lyra the Bard",
        "New Verse from the Taproom",
        "I finished a new stanza about your travels and the whole taproom toasted to it!\n\n"
        "Drop by the Inn whenever you want a warm cider — I pressed a fresh clover sprig "
        "from the valley edge inside this envelope for luck.",
        0,
        "ing_wild_clover",
        2,
    ),
    (
        "Bog-Witch Maren",
        "Stillroom Reminder",
        "The Fen mists have been thick this week.\n\n"
        "Remember: murky sludge from a botched brew isn't useless anymore — Bramwell's "
        "compost bin takes it happily. Keep a bottle of Spring Water handy for Tinctures.",
        0,
        "rg_empty_vial",
        1,
    ),
    (
        "Banker Maud Sterling",
        "Crownwatch Ledger Note",
        "Greetings from the Crownwatch Vaults.\n\n"
        "Press [H] anytime to review your Realm Almanac — season bonuses, weather fronts, "
        "your garden, pond, beehive, and active side jobs are all tallied there in one place.",
        30,
        "",
        1,
    ),
    (
        "Navigator Orlan",
        "Tides & Shoreline Drift",
        "Fair winds to you!\n\n"
        "Every morning the surf washes driftwood, salt, and the odd corked bottle onto "
        "Coral Cove's sand. Over on the Far Shore, the Drowning Flats uncover their own "
        "finds whenever the tide drops low.",
        0,
        "rg_brine_salt",
        1,
    ),
    (
        "Hearthmother Tavra",
        "Smoke on the Savannah",
        "The wind carries news even across the southern sea.\n\n"
        "Our signal post at Hearthwind Camp shares the same pouch as the mainland posts, "
        "so your letters will always find you whichever shore you walk.",
        20,
        "",
        1,
    ),
    (
        "Archivist Aldous",
        "Pressed Between the Folios",
        "While re-shelving the regional herbals in Crownwatch Library, I found a neat sprig "
        "of sage that had slipped between two ledgers.\n\n"
        "Far too fragrant to leave in dusty parchment — take it with the Library's compliments, "
        "and do stop by the Chronicle lectern whenever you wish to read how the realm is turning.",
        0,
        "ing_crownwatch_sage",
        1,
    ),
    (
        "Lorekeeper Mirabel",
        "A Footnote on Weather Fronts",
        "A quick margin note from the reading desk: whenever a steady rain rolls over "
        "Emerald Valley or the Dark Forest, keep an eye on the mossy clearings afterward.\n\n"
        "Wild fungi and fresh shoots spring up overnight where the soil stays soaked. "
        "No gift in this one — just ink and curiosity!",
        0,
        "",
        1,
    ),
    (
        "Odalys Thimblewick",
        "Dye-Vat Surplus",
        "I had a bundle of golden prairie blooms left over after steeping a batch of "
        "cloak-dye this morning.\n\n"
        "These Black-eyed Susans are still bright as noon — tucked a couple into waxed paper "
        "before the courier left Crownwatch.",
        0,
        "ing_black_eyed_susan",
        2,
    ),
    (
        "Hobb Tallowhide",
        "Trail Boots & Salt",
        "If you've been slogging through Fen mud or Coral Cove surf, rub a pinch of salt "
        "and dry fern over your boot seams before they stiffen.\n\n"
        "Nothing fancy — just an old tanner's habit. Enclosed a frond from the valley edge.",
        0,
        "ing_western_sword_fern",
        1,
    ),
    (
        "Brother Aldric",
        "Quiet Candles at the Temple",
        "Peace to your pack and your steps, traveler.\n\n"
        "The Temple garden has been generous this week, and I set aside a fresh flask of "
        "Spring Water for the road. Remember our doors stand open whenever you or a companion "
        "need a blessing or rest.",
        0,
        "rg_spring_water",
        1,
    ),
    (
        "Master Garrick",
        "Keep Your Guard Up",
        "Short note from the yard: watch the frontier roads when the weather turns sour.\n\n"
        "Caravans slow down in heavy fronts, and raiders know it. Drop by Crownwatch if you "
        "want to check the board or swap notes on the outposts.",
        20,
        "",
        1,
    ),
    (
        "Mireille",
        "Morning Bakery Smell",
        "The wind blew straight from the meadow past my shutters today — reminded me to "
        "send along a bit of honeycomb from the last jar.\n\n"
        "Sweetens tea, steadies a stew, or makes a fine catalyst if you dabble in alchemy. "
        "Don't let it melt in your pack!",
        0,
        "rg_honeycomb",
        1,
    ),
    (
        "Ysolde Kask",
        "Boreal Berry Harvest",
        "The taiga bushes are heavy right now if you don't mind cold fingers.\n\n"
        "I had more wild blueberries than my saddlebags would shut over, so the courier "
        "agreed to carry a handful south in a waxed pouch. Good trail eating.",
        0,
        "ing_wild_blueberry",
        2,
    ),
    (
        "Brokk Ironvein",
        "Stone & Fern from the Deepforge",
        "Don't laugh — even a forge-master picks a flower now and again when it grows right "
        "outside the kiln door.\n\n"
        "Lavender keeps the soot-smell out of a cloak chest, and Rock Fern grows stubborn "
        "where nothing else will. Take a sprig of the mountain fern.",
        0,
        "ing_rock_fern",
        1,
    ),
    (
        "Apothecary Morwen Grim",
        "A Word on Bitter Roots",
        "Most travelers step right over Western Thistle and call it a weed.\n\n"
        "Their loss. Dry it properly and it pulls its weight in the stillroom. I dropped "
        "a spare head in this envelope — mind the prickles when you open it.",
        0,
        "ing_western_thistle",
        1,
    ),
    (
        "Quill Marrowmere",
        "Three Riddles & One Flower",
        "What has roots nobody sees, wears orange without a flame, and rides in a courier's "
        "satchel without paying fare?\n\n"
        "Answer: the Orange Milkweed I just stuffed in your envelope! Spend your day well, "
        "and if you see a solemn merchant, tell them Quill sends his regards.",
        0,
        "ing_orange_milkweed",
        1,
    ),
    (
        "Auctioneer Perrin Vale",
        "Notes from the Auction Floor",
        "Lively bidding in the Hall this week — collectors have been restless, and odd lots "
        "keep turning up from caravans and delving parties.\n\n"
        "If your pack gets heavy with spare gear or curiosities, bring them by before the "
        "next gavel falls. Enclosed a few coppers for the ferry or a warm drink.",
        18,
        "",
        1,
    ),
    (
        "Old Halvar",
        "Ice on the High Trail",
        "If you head up into the Alpine ridges, tuck some bearberries in your pocket.\n\n"
        "Tart enough to wake you up in a headwind. Sending a few down with the mail runner "
        "while the pass is still clear.",
        0,
        "ing_alpine_bearberry",
        2,
    ),
    (
        "Doran (Pinecrest Taproom)",
        "Tinker's Bench Update",
        "Sparks all over my sleeves again, and Bramwell says if I singe one more coaster "
        "I'm drinking outside.\n\n"
        "Had a pinch of verdigris powder left over from polishing lantern fittings — figured "
        "an adventurer might find a cleverer use for it than I will.",
        0,
        "rg_verdigris_powder",
        1,
    ),
    (
        "Bramwell (Pinecrest Inn)",
        "Quiet Evening at the Hearth",
        "No chores to remind you about today — just wanted to say the taproom's been lively "
        "lately and folks keep asking when you'll next be through.\n\n"
        "Sara the cat claimed the warmest chair by the fire as usual. There's a mug waiting "
        "whenever you swing back into the valley.",
        0,
        "",
        1,
    ),
)

_SEASON_GREETINGS: dict[str, tuple[str, str, int, str]] = {
    "spring": (
        "Spring Almanac Bulletin",
        "Spring has arrived across the realm!\n\n"
        "Wild herbs are returning to full bloom and rain fronts are rolling through the "
        "valleys. Watch for the Spring Planting Faire on Days 10–11 at The Pinecrest Inn.",
        30,
        "ing_wild_clover",
    ),
    "summer": (
        "Summer Almanac Bulletin",
        "Summer sun warms the waters and trails!\n\n"
        "Anglers are already polishing their rods for the Midsummer Angler's Moot on "
        "Days 35–36. Bring your biggest catch of the day to Bramwell's weigh-in board.",
        30,
        "ing_black_eyed_susan",
    ),
    "autumn": (
        "Autumn Almanac Bulletin",
        "Golden leaves are drifting into Pinecrest.\n\n"
        "The Autumn Harvest Faire runs Days 60–61 — bring a dish or fresh herbs to "
        "Bramwell's tasting table for a long Harvest Feast blessing.",
        30,
        "ing_orange_milkweed",
    ),
    "winter": (
        "Winter Almanac Bulletin",
        "Frost has settled on the highlands.\n\n"
        "Warm-weather critters hibernate until spring, so stock up on timber and brews. "
        "Midwinter Hearth Night arrives Days 85–86 — toss a log on the inn fire for luck!",
        35,
        "wood_pine",
    ),
}


@dataclass
class PendingReply:
    sender: str
    subject: str
    body: str
    deliver_at_hour: float
    day_sent: int
    gift_copper: int = 0
    gift_item_id: str = ""
    gift_qty: int = 1

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "fr": self.sender,
            "sb": self.subject,
            "bd": self.body,
            "at": round(self.deliver_at_hour, 2),
            "dy": self.day_sent,
        }
        if self.gift_copper:
            d["gc"] = self.gift_copper
        if self.gift_item_id:
            d["gi"] = self.gift_item_id
            if self.gift_qty != 1:
                d["gq"] = self.gift_qty
        return d

    @classmethod
    def from_dict(cls, data: Any) -> PendingReply | None:
        if not isinstance(data, dict) or not data.get("fr"):
            return None
        try:
            return cls(
                sender=str(data["fr"]),
                subject=str(data.get("sb", "Reply")),
                body=str(data.get("bd", "")),
                deliver_at_hour=float(data.get("at", 0.0)),
                day_sent=max(0, int(data.get("dy", 0))),
                gift_copper=max(0, int(data.get("gc", 0))),
                gift_item_id=str(data.get("gi", "")),
                gift_qty=max(1, int(data.get("gq", 1))),
            )
        except (TypeError, ValueError):
            return None


def find_explorer_recipient(
    raw_handle: str,
    virtual_explorers: Any | None = None,
) -> tuple[str, str, str] | None:
    """Resolve `raw_handle` (case-insensitive) against the 300 virtual explorers (and named wanderers).

    Returns `(canonical_handle, biome_id, activity)` or None if not a valid explorer handle.
    """
    needle = str(raw_handle or "").strip().lower()
    if not needle:
        return None
    if virtual_explorers is not None:
        for ex in getattr(virtual_explorers, "explorers", ()):
            h = str(getattr(ex, "handle", ""))
            if h.lower() == needle:
                return h, str(getattr(ex, "biome", "valley")), str(getattr(ex, "activity", "idle"))
    for h in WANDERER_HANDLES:
        if h.lower() == needle:
            return h, str(WANDERER_HOMES.get(h, "valley")), "roaming"
    return None


_REPLY_OPENERS: tuple[str, ...] = (
    "Got your letter at the postbox — always good to hear from a fellow traveler!",
    "Picked up your note after coming off the trail. Appreciate you writing!",
    "Was just sorting my pack when the courier handed me your letter.",
    "Thanks for the note! Nice to swap word with someone else working these roads.",
    "Opened your letter by the campfire last night — gave me a good grin after a long walk.",
    "The courier finally caught up with me at the postbox! Glad to get your message.",
    "Always a welcome sight seeing an envelope with my handle on it.",
    "Read your letter over a mug of cider — good to know you're still out there exploring.",
)

_REPLY_SIGNOFFS: tuple[str, ...] = (
    "Safe roads out there — write again sometime!",
    "May your pack stay light and your luck stay warm.",
    "Hope our trails cross near Pinecrest one of these evenings.",
    "Keep your lantern dry and your boots mended!",
    "Catch you on the road — or over a round of cards at the Inn.",
)

_REPLY_GIFTS_ITEM: tuple[str, ...] = (
    "ing_wild_clover",
    "ing_black_eyed_susan",
    "ing_orange_milkweed",
    "ing_western_sword_fern",
    "ing_crownwatch_sage",
    "ing_alpine_bearberry",
    "ing_wild_blueberry",
    "ing_scurvy_cress",
    "rg_empty_vial",
    "rg_brine_salt",
    "rg_spring_water",
    "rg_honeycomb",
)

_POSTCARD_SUBJECTS: tuple[str, ...] = (
    "Postcard from {handle}",
    "Trail Note from {biome}",
    "Word from the Road ({handle})",
    "Pressed Flower from {biome}",
    "Campfire Scribble from {handle}",
    "Passing Through {biome}",
)


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _pick_biome_gift(biome: str, h: int) -> tuple[str, int]:
    """Choose a verified small herb/flower/utility item suited to `biome` (qty 1-2)."""
    pool = BIOME_MAIL_GIFTS.get(str(biome or "").lower()) or COMMON_HERB_FLOWER_GIFTS
    # Occasional uncommon bloom/herb (~18%)
    if (h % 100) < 18:
        cand = UNCOMMON_HERB_FLOWER_GIFTS[(h >> 7) % len(UNCOMMON_HERB_FLOWER_GIFTS)]
        qty = 1
    else:
        cand = pool[(h >> 7) % len(pool)]
        qty = 2 if (cand in COMMON_HERB_FLOWER_GIFTS and ((h >> 13) % 3 == 0)) else 1
    if get_item(cand) is None:
        return "ing_wild_clover", 1
    return cand, qty


def all_mail_gift_ids() -> set[str]:
    """Return every item ID referenced by mail tables & gift pools (used by unit tests)."""
    ids: set[str] = set()
    ids.update(COMMON_HERB_FLOWER_GIFTS)
    ids.update(UNCOMMON_HERB_FLOWER_GIFTS)
    ids.update(SMALL_UTILITY_GIFTS)
    ids.update(_REPLY_GIFTS_ITEM)
    for pool in BIOME_MAIL_GIFTS.values():
        ids.update(pool)
    for _s, _sb, _bd, _gc, gi, _gq in _TOWNSFOLK_NOTES:
        if gi:
            ids.add(gi)
    for _sb, _bd, _gc, gi in _SEASON_GREETINGS.values():
        if gi:
            ids.add(gi)
    return ids


def _build_deed_letter(deed: PlayerDeed, h: int) -> tuple[str, str, str, int, str, int]:
    """Craft a delayed, conversational letter reacting to a recent player deed.

    Returns `(sender, subject, body, gift_copper, gift_item_id, gift_qty)`.
    """
    subj_txt = deed.subject or "that affair on the road"
    where = _pretty_biome(deed.biome)
    kind = deed.kind
    item_id, item_qty = _pick_biome_gift(deed.biome, h ^ 0x5A3C)
    item_name = _item_display_name(item_id) or "wild herb"
    small_coin = 14 + ((h >> 9) % 22)

    if kind == "world_boss":
        variants = (
            (
                "Master Garrick",
                f"Word Reached Crownwatch: {subj_txt}",
                f"A caravan runner came through the gate yesterday talking about how you stood "
                f"against the {subj_txt} out in {where}.\n\n"
                f"Takes steady nerves to wade into a fight like that. Thought I'd send a quick "
                f"salute by post — and a sprig of {item_name} tucked inside for the road.",
                0,
                item_id,
                item_qty,
            ),
            (
                "Lyra the Bard",
                f"Heard About the {subj_txt}!",
                f"Half the Pinecrest taproom was trading stories last night about the {subj_txt} "
                f"falling in {where}, and your name came up more than twice!\n\n"
                f"I'm already jotting down a chorus for it. Buy yourself a warm mug next time "
                f"you're back in the valley.",
                small_coin,
                "",
                1,
            ),
            (
                "Archivist Aldous",
                f"Entry Logged: {subj_txt}",
                f"Word finally made its way to Crownwatch Library regarding your part against "
                f"the {subj_txt} in {where}.\n\n"
                f"We inked a neat note into the Chronicle. No grand parcel from a dusty scholar, "
                f"just a pressed bit of {item_name} from the courtyard wall and our thanks.",
                0,
                item_id,
                1,
            ),
        )
        return variants[h % len(variants)]

    if kind == "fort_reclaim":
        variants = (
            (
                "Master Garrick",
                f"News from {subj_txt}",
                f"Dispatches finally caught up with us here — heard you helped hold the line "
                f"at {subj_txt}!\n\n"
                f"Every post that stays standing keeps the caravans moving a little easier. "
                f"The watch chipped in a few coppers for your next round.",
                small_coin,
                "",
                1,
            ),
            (
                "Bramwell (Pinecrest Inn)",
                f"Caravans Talking About {subj_txt}",
                f"A merchant wagon rolled past the inn a couple days after the dust settled "
                f"at {subj_txt}, and the driver wouldn't stop praising your work out there.\n\n"
                f"Set aside a bit of {item_name} for you — drop by the hearth when you've got "
                f"a quiet evening.",
                0,
                item_id,
                item_qty,
            ),
        )
        return variants[h % len(variants)]

    if kind == "fort_charter":
        variants = (
            (
                "Banker Maud Sterling",
                f"Charter Seals for {subj_txt}",
                f"The ink has barely dried on the Crownwatch registry, and word is already "
                f"making the rounds that you chartered {subj_txt}.\n\n"
                f"May your ledgers stay tidy and your garrison well-fed. Enclosed a small "
                f"sprig of Crownwatch Sage for good fortune in the new venture.",
                0,
                "ing_crownwatch_sage",
                1,
            ),
            (
                "Auctioneer Perrin Vale",
                f"Heard You Took On {subj_txt}",
                f"Folks in the Hall were murmuring about a new banner flying over {subj_txt} — "
                f"took two days for the courier to confirm it was yours!\n\n"
                f"Here's hoping the frontier roads stay kind to your wagons. Just a short note "
                f"to wish you fair returns.",
                0,
                "",
                1,
            ),
        )
        return variants[h % len(variants)]

    if kind == "dungeon_boss":
        variants = (
            (
                "Lorekeeper Mirabel",
                f"Echoes from {where}",
                f"A delving party stopped by the Library a few days ago and mentioned someone "
                f"had finally brought down {subj_txt}.\n\n"
                f"Took a little asking around before I realized it was you! I pressed a bit of "
                f"{item_name} into this note — glad you walked back out in one piece.",
                0,
                item_id,
                1,
            ),
            (
                "Bog-Witch Maren",
                f"Rumors of {subj_txt}",
                f"Even out here in the mist, word travels eventually. Heard you settled an old "
                f"score with {subj_txt}.\n\n"
                f"Good riddance, I say. Kept an extra vial on my shelf — figured you'd put it "
                f"to better use than cobwebs.",
                0,
                "rg_empty_vial",
                1,
            ),
        )
        return variants[h % len(variants)]

    if kind == "big_fish":
        handle = WANDERER_HANDLES[(h >> 5) % len(WANDERER_HANDLES)]
        variants = (
            (
                handle,
                f"Heard About That {subj_txt}!",
                f"Was swapping stories with a couple anglers on the trail and someone brought "
                f"up the {subj_txt} you landed over in {where}!\n\n"
                f"Word travels slow out here, so I'm a few days late — still had to drop a "
                f"card in the box and tip my hat. Tucked some {item_name} in for the cookpot.",
                0,
                item_id,
                1,
            ),
            (
                "Bramwell (Pinecrest Inn)",
                f"Taproom Talk: {subj_txt}",
                f"Half the fishers at the bar are still arguing about how big that {subj_txt} "
                f"you hauled in really was!\n\n"
                f"Bring the next trophy by the kitchen if you're hungry — meantime, here's "
                f"a pinch of Brine Salt for the pot.",
                0,
                "rg_brine_salt",
                1,
            ),
        )
        return variants[h % len(variants)]

    if kind == "far_shore":
        variants = (
            (
                "Navigator Orlan",
                "Word From Across the Water",
                f"The mail packet finally made the crossing back from {subj_txt} with word "
                f"that you'd set foot on the Far Shore!\n\n"
                f"Not many mainlanders keep their sea legs long enough to see those cliffs. "
                f"Tucked a sprig of Scurvy Cress into the pouch — an old sailor's habit.",
                0,
                "ing_scurvy_cress",
                1,
            ),
            (
                "Hearthmother Tavra",
                "Footprints on the Southern Sand",
                f"Our scouts mentioned a mainland traveler arriving at {subj_txt} a few days "
                f"back — took until today's runner to match the name to your postbox.\n\n"
                f"May the savannah winds treat you gently. No heavy gift this time, just a "
                f"warm welcome from the hearth.",
                0,
                "",
                1,
            ),
        )
        return variants[h % len(variants)]

    if kind == "festival":
        variants = (
            (
                "Bramwell (Pinecrest Inn)",
                f"After the {subj_txt}",
                f"Finally finished sweeping up after the {subj_txt} — wanted to send a late "
                f"thank-you for turning up and lending a hand.\n\n"
                f"Found a spare bit of Honeycomb left over from the tasting table and figured "
                f"it belonged in your pack.",
                0,
                "rg_honeycomb",
                1,
            ),
            (
                "Mireille",
                f"Still Smiling Over {subj_txt}",
                f"Days later and folks in the valley are still humming tunes from the {subj_txt}!\n\n"
                f"Pressed a bright prairie bloom into this letter while the weather's still fine. "
                f"Hope to see you at the next gathering too.",
                0,
                "ing_black_eyed_susan",
                1,
            ),
        )
        return variants[h % len(variants)]

    if kind == "card_cup":
        handle = WANDERER_HANDLES[(h >> 5) % len(WANDERER_HANDLES)]
        variants = (
            (
                handle,
                f"Late Congrats on {subj_txt}!",
                f"Just heard down the road that you took the table at {subj_txt}!\n\n"
                f"Would've loved to watch the final hand. Sending a few spare coppers — "
                f"next time we cross paths at Pinecrest, I'm challenging you to a friendly match.",
                small_coin,
                "",
                1,
            ),
            (
                "Lyra the Bard",
                f"Champion of {subj_txt}",
                f"Everyone at the Inn is still talking about your run in {subj_txt}!\n\n"
                f"I tucked a lucky sprig of Clover into this note so your next draw stays just "
                f"as sharp.",
                0,
                "ing_wild_clover",
                1,
            ),
        )
        return variants[h % len(variants)]

    if kind == "hollow_raid":
        return (
            "Quill Marrowmere",
            "Whispers from the Canopy",
            f"A little bird — or possibly a very grumpy Forestman — let slip that someone "
            f"lightened the hidden chest inside {subj_txt} a few days back.\n\n"
            f"Your secret's safe with a jester! Enclosed a modest flower to celebrate bold "
            f"footwork.",
            0,
            item_id,
            1,
        )

    # Generic fallback for any other deed kind
    handle = WANDERER_HANDLES[(h >> 5) % len(WANDERER_HANDLES)]
    return (
        handle,
        f"Heard Word from {where}",
        f"Caught up with a caravan runner a couple days out from {where} and heard "
        f"about {subj_txt}.\n\n"
        f"Figured I'd send a quick note by post — tucked a bit of {item_name} inside "
        f"while the envelope still had room.",
        0,
        item_id,
        1,
    )


def _pick_aged_rumor(emergence: Any | None, h: int) -> str | None:
    """Return an aged, traveled rumor (>= 24h old, >= 1 hop) from `emergence.rumors`, or None."""
    rumors = getattr(emergence, "rumors", None) if emergence is not None else None
    packets = getattr(rumors, "packets", None) if rumors is not None else None
    if not packets:
        return None
    aged = [
        p
        for p in packets
        if float(getattr(p, "age_hours", 0.0)) >= RUMOR_MIN_AGE_HOURS
        and int(getattr(p, "hops", 0)) >= 1
        and str(getattr(p, "text", "")).strip()
    ]
    if not aged:
        return None
    pkt = aged[h % len(aged)]
    txt = str(pkt.text).strip()
    return txt[0].lower() + txt[1:] if len(txt) > 1 else txt


def _build_explorer_postcard(
    h: int,
    *,
    emergence: Any | None = None,
) -> tuple[str, str, str, int, str, int]:
    """Build a varied postcard from a wanderer or virtual explorer, with small herb/flower/coin/no-gift."""
    handle = WANDERER_HANDLES[(h >> 8) % len(WANDERER_HANDLES)]
    biome = WANDERER_HOMES.get(handle, "valley")
    activity = "roaming"

    ve = getattr(emergence, "virtual_explorers", None) if emergence is not None else None
    ve_list = getattr(ve, "explorers", None) if ve is not None else None
    if ve_list and ((h >> 5) % 2 == 1):
        ex = ve_list[(h >> 8) % len(ve_list)]
        handle = str(getattr(ex, "handle", handle))
        biome = str(getattr(ex, "biome", biome))
        activity = str(getattr(ex, "activity", activity))

    biome_pretty = _pretty_biome(biome)
    subj_tpl = _POSTCARD_SUBJECTS[(h >> 11) % len(_POSTCARD_SUBJECTS)]
    subject = subj_tpl.format(handle=handle, biome=biome_pretty)

    # Gift roll: ~45% common herb/flower/small good, ~28% small copper, ~27% no gift (just a note)
    gift_roll = (h >> 15) % 100
    gift_copper = 0
    gift_item = ""
    gift_qty = 1
    if gift_roll < 45:
        gift_item, gift_qty = _pick_biome_gift(biome, h ^ 0x2B71)
    elif gift_roll < 73:
        gift_copper = 12 + ((h >> 20) % 24)  # 12..35c

    item_name = _item_display_name(gift_item) if gift_item else ""

    # Archetype selection (5 distinct styles, including optional aged world-rumor gossip)
    archetype = (h >> 18) % 5
    aged_rumor = _pick_aged_rumor(emergence, h >> 3) if archetype == 4 else None

    if archetype == 0:
        lead = (
            f"Met a quiet stretch of trail through {biome_pretty} and thought I'd drop a card "
            f"in the next postbox."
        )
    elif archetype == 1:
        act_phrase = (
            f"spending the week {activity} around {biome_pretty}"
            if activity and activity != "idle"
            else f"taking a slow breather around {biome_pretty}"
        )
        lead = f"Writing by the campfire after {act_phrase}. The evenings have been peaceful out here."
    elif archetype == 2:
        lead = (
            f"Stopped at the inn after a dusty loop out by {biome_pretty} — figured I'd scribble "
            f"a quick hello before heading back on the road."
        )
    elif archetype == 3:
        lead = (
            f"Spotted a sunny patch along the edge of {biome_pretty} today and had a spare "
            f"envelope sitting in my satchel."
        )
    else:
        if aged_rumor:
            lead = (
                f"Passing through {biome_pretty} — word finally reached our camp that {aged_rumor}. "
                f"Always something stirring in this realm!"
            )
        else:
            lead = (
                f"Crossed paths with a friendly caravan outside {biome_pretty} and swapped a few "
                f"stories over tea."
            )

    if gift_item and item_name:
        if gift_qty > 1:
            gift_line = (
                f"Picked a couple fresh {item_name} along the way and pressed them into the "
                f"envelope for you."
            )
        else:
            gift_line = (
                f"Tucked a bit of {item_name} inside — figured it might come in handy at camp "
                f"or in the stillroom."
            )
    elif gift_copper > 0:
        gift_line = "Found a few spare coppers rattling in my pouch — buy yourself a warm mug at Pinecrest!"
    else:
        gift_line = "Nothing fancy to send this time — just wishing you clear skies and easy miles."

    signoff = _REPLY_SIGNOFFS[(h >> 22) % len(_REPLY_SIGNOFFS)]
    body = f"{lead}\n\n{gift_line}\n\n{signoff}\n-- {handle}"
    return handle, subject, body, gift_copper, gift_item, gift_qty


class MailboxSim:
    """Shared multi-location player mailbox simulation (zero-GPU, silent)."""

    def __init__(self) -> None:
        self.letters: list[MailLetter] = []
        self.pending_replies: list[PendingReply] = []
        self.sent_cooldowns: dict[str, float] = {}  # lower(handle) -> last sent total_hours
        self.recent_deeds: list[PlayerDeed] = []
        self.recent_note_ids: list[int] = []
        self.total_sent: int = 0
        self.last_checked_day: int = -1
        self.last_deed_mail_day: int = -999
        self.last_season_sent: str = ""
        self._seq: int = 0
        self._deed_seq: int = 0

    @property
    def unread_count(self) -> int:
        return sum(1 for m in self.letters if not m.read)

    @property
    def unclaimed_count(self) -> int:
        return sum(1 for m in self.letters if not m.claimed and (m.gift_copper > 0 or bool(m.gift_item_id)))

    def next_unread(self) -> MailLetter | None:
        for m in self.letters:
            if not m.read:
                return m
        return None

    def _deliver(self, letter: MailLetter) -> None:
        self.letters.insert(0, letter)
        if len(self.letters) > MAX_INBOX:
            # Prefer trimming oldest already-read & claimed letters first
            self.letters = self.letters[:MAX_INBOX]

    def send_letter(
        self,
        sender: str,
        subject: str,
        body: str,
        day: int,
        *,
        gift_copper: int = 0,
        gift_item_id: str = "",
        gift_qty: int = 1,
    ) -> MailLetter:
        self._seq += 1
        letter = MailLetter(
            letter_id=f"m{self._seq}",
            sender=sender,
            subject=subject,
            body=body,
            day_sent=max(0, int(day)),
            gift_copper=max(0, int(gift_copper)),
            gift_item_id=str(gift_item_id),
            gift_qty=max(1, int(gift_qty)),
        )
        self._deliver(letter)
        return letter

    def note_player_deed(
        self,
        kind: str,
        subject: str,
        biome: str = "valley",
        *,
        calendar: Any | None = None,
        day: int | None = None,
        hour: float | None = None,
    ) -> PlayerDeed | None:
        """Record a notable player action so mail may reference it days later after word travels."""
        clean_kind = str(kind or "").strip().lower()
        clean_subj = str(subject or "").strip()
        if not clean_kind or not clean_subj:
            return None
        if day is not None:
            total_day = max(0, int(day))
        elif calendar is not None:
            total_day = int(getattr(calendar, "year", 0)) * 100 + int(getattr(calendar, "day", 0))
        else:
            total_day = max(0, self.last_checked_day)
        if hour is not None:
            now_h = max(0.0, float(hour))
        elif calendar is not None and hasattr(calendar, "total_hours"):
            now_h = max(0.0, float(getattr(calendar, "total_hours", 0.0)))
        else:
            now_h = float(total_day) * 24.0

        # Avoid duplicate entries for the same deed on the same day
        for existing in self.recent_deeds:
            if existing.kind == clean_kind and existing.subject == clean_subj and existing.day_happened == total_day:
                return existing

        self._deed_seq += 1
        deed = PlayerDeed(
            deed_id=f"d{self._deed_seq}",
            kind=clean_kind,
            subject=clean_subj[:64],
            biome=str(biome or "valley").strip().lower() or "valley",
            day_happened=total_day,
            hour_happened=now_h,
        )
        self.recent_deeds.append(deed)
        if len(self.recent_deeds) > MAX_RECENT_DEEDS:
            self.recent_deeds = self.recent_deeds[-MAX_RECENT_DEEDS:]
        return deed

    def _eligible_deeds(self, total_day: int, now_h: float) -> list[PlayerDeed]:
        """Return unreferenced deeds old enough for mail to have realistically traveled, pruning stale ones."""
        kept: list[PlayerDeed] = []
        eligible: list[PlayerDeed] = []
        for deed in self.recent_deeds:
            age_days = total_day - deed.day_happened
            if age_days > DEED_MAX_AGE_DAYS:
                continue
            kept.append(deed)
            if deed.referenced:
                continue
            is_far = deed.biome in _FAR_SHORE_BIOMES
            min_days = DEED_FAR_SHORE_MIN_DAYS if is_far else DEED_MIN_AGE_DAYS
            min_hours = DEED_FAR_SHORE_MIN_HOURS if is_far else DEED_MIN_AGE_HOURS
            if age_days >= min_days and (now_h - deed.hour_happened) >= min_hours:
                eligible.append(deed)
        self.recent_deeds = kept
        return eligible

    def send_player_mail(
        self,
        raw_handle: str,
        note_text: str,
        *,
        virtual_explorers: Any | None = None,
        currency: Any | None = None,
        calendar: Any | None = None,
    ) -> tuple[bool, str]:
        """Post a letter to a valid explorer handle (5c postage). May schedule a delayed reply."""
        found = find_explorer_recipient(raw_handle, virtual_explorers)
        if found is None:
            return False, f"No explorer named '{str(raw_handle).strip()}' is registered in the realm."
        handle, biome, activity = found
        now_h = float(getattr(calendar, "total_hours", 0.0)) if calendar is not None else 0.0
        total_day = (
            int(getattr(calendar, "year", 0)) * 100 + int(getattr(calendar, "day", 0))
            if calendar is not None
            else int(now_h // 24.0)
        )
        key = handle.lower()
        last_sent = self.sent_cooldowns.get(key)
        if last_sent is not None and (now_h - last_sent) < REPLY_COOLDOWN_HOURS:
            rem = max(1, int(round(REPLY_COOLDOWN_HOURS - (now_h - last_sent))))
            return False, f"You already wrote to {handle} recently — give them ~{rem}h to catch up."
        if currency is not None and POSTAGE_COPPER > 0:
            if not currency.can_afford(POSTAGE_COPPER):
                return False, f"Postage costs {POSTAGE_COPPER}c."
            currency.spend(POSTAGE_COPPER)

        self.total_sent += 1
        self.sent_cooldowns[key] = now_h
        # Prune stale cooldowns so the dict stays tiny
        self.sent_cooldowns = {k: t for k, t in self.sent_cooldowns.items() if (now_h - t) < REPLY_COOLDOWN_HOURS * 2}

        h = _crc(f"pmail:{key}:{total_day}:{self.total_sent}")
        will_reply = (len(self.pending_replies) < MAX_PENDING_REPLIES) and ((h % 1000) / 1000.0 < REPLY_CHANCE)
        if will_reply:
            # Realistic postal round-trip: 12..28 in-game hours (longer from the Far Shore)
            extra_far = 12.0 if biome in _FAR_SHORE_BIOMES else 0.0
            delay_h = 12.0 + extra_far + float((h >> 6) % 17)
            opener = _REPLY_OPENERS[(h >> 10) % len(_REPLY_OPENERS)]
            biome_pretty = _pretty_biome(biome)
            act_line = (
                f"I've been busy {activity} around {biome_pretty} lately."
                if activity and activity != "idle"
                else f"Taking a breather around {biome_pretty} for now."
            )
            gift_copper = 0
            gift_item = ""
            gift_qty = 1
            gift_roll = (h >> 14) % 100
            if gift_roll < 28:
                gift_copper = 12 + ((h >> 20) % 21)  # 12..32c
                ps = "Tucked a few spare coppers into the envelope for your next mug at Pinecrest."
            elif gift_roll < 64:
                gift_item, gift_qty = _pick_biome_gift(biome, h >> 12)
                gname = _item_display_name(gift_item) or "a little something"
                ps = f"Pressed a bit of {gname} from the trail inside this envelope for you."
            else:
                ps = _REPLY_SIGNOFFS[(h >> 20) % len(_REPLY_SIGNOFFS)]
            snippet = str(note_text or "").strip()[:80]
            quote = f'\n\n(Re: "{snippet}")' if snippet else ""
            body = f"{opener}\n\n{act_line} {ps}{quote}\n\n-- {handle}"
            self.pending_replies.append(
                PendingReply(
                    sender=handle,
                    subject=f"Reply from {handle}",
                    body=body,
                    deliver_at_hour=now_h + delay_h,
                    day_sent=total_day,
                    gift_copper=gift_copper,
                    gift_item_id=gift_item,
                    gift_qty=gift_qty,
                )
            )
        return True, f"Posted your letter to {handle} ({POSTAGE_COPPER}c postage)."

    def _pick_townsfolk_note(self, h: int) -> tuple[str, str, str, int, str, int]:
        """Select a townsfolk note while avoiding recently sent ones."""
        n = len(_TOWNSFOLK_NOTES)
        recent = set(self.recent_note_ids[-_RECENT_NOTE_MEMORY:])
        pool = [i for i in range(n) if i not in recent]
        if not pool:
            pool = list(range(n))
        idx = pool[(h >> 8) % len(pool)]
        self.recent_note_ids.append(idx)
        if len(self.recent_note_ids) > _RECENT_NOTE_MEMORY:
            self.recent_note_ids = self.recent_note_ids[-_RECENT_NOTE_MEMORY:]
        return _TOWNSFOLK_NOTES[idx]

    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        calendar: Any | None = None,
        festivals: Any | None = None,
        emergence: Any | None = None,
    ) -> None:
        """Quietly deliver periodic letters, delayed deed-reflective mail, and scheduled replies."""
        if dt_game_hours <= 0.0 or calendar is None:
            return
        total_day = int(getattr(calendar, "year", 0)) * 100 + int(getattr(calendar, "day", 0))
        now_h = (
            float(getattr(calendar, "total_hours"))
            if hasattr(calendar, "total_hours")
            else float(total_day) * 24.0
        )
        season = str(getattr(calendar, "season", "spring")).lower()
        season_key = f"{int(getattr(calendar, 'year', 0))}:{season}"

        # Deliver any explorer replies whose travel time has elapsed
        if self.pending_replies:
            still_waiting: list[PendingReply] = []
            for rep in self.pending_replies:
                if now_h >= rep.deliver_at_hour:
                    self.send_letter(
                        rep.sender,
                        rep.subject,
                        rep.body,
                        total_day,
                        gift_copper=rep.gift_copper,
                        gift_item_id=rep.gift_item_id,
                        gift_qty=rep.gift_qty,
                    )
                else:
                    still_waiting.append(rep)
            self.pending_replies = still_waiting

        # Ensure a welcome note arrives on day 0 for fresh/upgraded saves
        if self.last_checked_day < 0:
            self.last_checked_day = total_day
            self.last_season_sent = season_key
            if not self.letters:
                sender, subj, body, gc, gi, gq = _TOWNSFOLK_NOTES[0]
                self.recent_note_ids.append(0)
                self.send_letter(sender, subj, body, total_day, gift_copper=gc, gift_item_id=gi, gift_qty=gq)
            return

        if season_key != self.last_season_sent and season in _SEASON_GREETINGS:
            self.last_season_sent = season_key
            if self.unread_count < MAX_UNREAD:
                subj, body, gc, gi = _SEASON_GREETINGS[season]
                self.send_letter("Crownwatch Almanac Office", subj, body, total_day, gift_copper=gc, gift_item_id=gi)

        if total_day <= self.last_checked_day:
            return
        self.last_checked_day = total_day
        if self.unread_count >= MAX_UNREAD:
            return

        # Deliver an ambient letter roughly every 3rd calendar day
        h = _crc(f"mailday:{total_day}")
        if h % 3 != 0:
            return

        # Occasionally (not always, and never quickly or too often) reflect a recent player deed
        eligible_deeds = self._eligible_deeds(total_day, now_h)
        deed_ready = bool(eligible_deeds) and (total_day - self.last_deed_mail_day) >= DEED_MAIL_COOLDOWN_DAYS
        if deed_ready and ((h >> 3) % 100) < 42:
            deed = eligible_deeds[(h >> 11) % len(eligible_deeds)]
            deed.referenced = True
            self.last_deed_mail_day = total_day
            sender, subj, body, gc, gi, gq = _build_deed_letter(deed, h)
            self.send_letter(sender, subj, body, total_day, gift_copper=gc, gift_item_id=gi, gift_qty=gq)
            return

        if (h >> 4) % 2 == 0:
            sender, subj, body, gc, gi, gq = self._pick_townsfolk_note(h)
            self.send_letter(sender, subj, body, total_day, gift_copper=gc, gift_item_id=gi, gift_qty=gq)
        else:
            sender, subj, body, gc, gi, gq = _build_explorer_postcard(h, emergence=emergence)
            self.send_letter(sender, subj, body, total_day, gift_copper=gc, gift_item_id=gi, gift_qty=gq)

    def open_letter(
        self,
        letter_id: str,
        inventory: Any | None = None,
        currency: Any | None = None,
        *,
        allow_claim: bool = True,
    ) -> tuple[MailLetter | None, str]:
        """Mark `letter_id` read and (at a physical mailbox) claim any attached gift."""
        target = next((m for m in self.letters if m.letter_id == letter_id), None)
        if target is None:
            return None, "That letter is no longer in the box."
        target.read = True
        claim_note = ""
        if allow_claim and not target.claimed:
            claimed_parts: list[str] = []
            item_ok = True
            if target.gift_item_id:
                if inventory is not None and get_item(target.gift_item_id) is not None:
                    it = make_inventory_item(target.gift_item_id, quantity=target.gift_qty)
                    if inventory.add_item(it) is not None:
                        claimed_parts.append(f"{target.gift_qty}x {it.name}")
                    else:
                        item_ok = False
                else:
                    item_ok = False
            if target.gift_copper > 0 and currency is not None:
                currency.add(target.gift_copper)
                claimed_parts.append(f"{target.gift_copper}c")
            if item_ok:
                target.claimed = True
                if claimed_parts:
                    claim_note = f"Claimed {', '.join(claimed_parts)} from {target.sender}."
            else:
                claim_note = "Pack full — free a slot and reopen this letter at a mailbox to claim its gift."
        return target, claim_note

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "d": self.last_checked_day,
            "s": self.last_season_sent,
            "q": self._seq,
            "l": [m.to_dict() for m in self.letters[:MAX_INBOX]],
        }
        if self.pending_replies:
            out["pr"] = [r.to_dict() for r in self.pending_replies[:MAX_PENDING_REPLIES]]
        if self.sent_cooldowns:
            out["cd"] = {k: round(float(v), 2) for k, v in self.sent_cooldowns.items()}
        if self.total_sent:
            out["ts"] = self.total_sent
        if self.recent_deeds:
            out["rd"] = [d.to_dict() for d in self.recent_deeds[-MAX_RECENT_DEEDS:]]
        if self.last_deed_mail_day > -999:
            out["ld"] = self.last_deed_mail_day
        if self._deed_seq:
            out["dq"] = self._deed_seq
        if self.recent_note_ids:
            out["rn"] = list(self.recent_note_ids[-_RECENT_NOTE_MEMORY:])
        return out

    def load_dict(self, data: Any) -> None:
        self.__init__()
        if not isinstance(data, dict):
            return
        try:
            self.last_checked_day = int(data.get("d", -1))
            self.last_season_sent = str(data.get("s", ""))
            self._seq = max(0, int(data.get("q", 0)))
            self.total_sent = max(0, int(data.get("ts", 0)))
            self.last_deed_mail_day = int(data.get("ld", -999))
            self._deed_seq = max(0, int(data.get("dq", 0)))
            loaded: list[MailLetter] = []
            for raw in list(data.get("l") or [])[:MAX_INBOX]:
                m = MailLetter.from_dict(raw)
                if m is not None:
                    loaded.append(m)
            self.letters = loaded
            reps: list[PendingReply] = []
            for raw in list(data.get("pr") or [])[:MAX_PENDING_REPLIES]:
                r = PendingReply.from_dict(raw)
                if r is not None:
                    reps.append(r)
            self.pending_replies = reps
            raw_cd = data.get("cd") or {}
            if isinstance(raw_cd, dict):
                self.sent_cooldowns = {str(k): float(v) for k, v in raw_cd.items()}
            deeds: list[PlayerDeed] = []
            for raw in list(data.get("rd") or [])[-MAX_RECENT_DEEDS:]:
                d = PlayerDeed.from_dict(raw)
                if d is not None:
                    deeds.append(d)
            self.recent_deeds = deeds
            raw_rn = data.get("rn") or []
            if isinstance(raw_rn, list):
                self.recent_note_ids = [
                    int(i) for i in raw_rn[-_RECENT_NOTE_MEMORY:] if 0 <= int(i) < len(_TOWNSFOLK_NOTES)
                ]
        except (TypeError, ValueError):
            self.__init__()
