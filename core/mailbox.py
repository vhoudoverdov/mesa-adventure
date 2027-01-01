"""Multi-Location Realm Mailboxes (`core/mailbox.py`, zero-GPU, engine-agnostic).

Physical postboxes at four settlements (Pinecrest Inn, Crownwatch Village, Grand Merchant Faire,
and Hearthwind Camp on the Far Shore) share one player inbox. Letters arrive quietly on calendar
beats (zero toast spam per the emergence silence rule) — the physical red flag flips UP whenever
unread mail is waiting.

Each letter is readable via `LetterUI` and may carry a small gift (copper or 1-2 gathered goods)
claimed automatically when first opened at a physical mailbox.

Persisted by `EmergenceManager` under `"mailbox"`.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from typing import Any

from assets.items import get_item, make_inventory_item
from core.explorer_roster import WANDERER_HANDLES

MAILBOX_REACH: float = 2.2
MAX_INBOX: int = 12
MAX_UNREAD: int = 6
POSTAGE_COPPER: int = 5
REPLY_CHANCE: float = 0.65
REPLY_COOLDOWN_HOURS: float = 24.0
MAX_PENDING_REPLIES: int = 6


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


# (sender, subject, body, gift_copper, gift_item_id)
_TOWNSFOLK_NOTES: tuple[tuple[str, str, str, int, str], ...] = (
    (
        "Bramwell (Pinecrest Inn)",
        "Garden & Pond Check-In",
        "Hope the roads are treating you kindly.\n\n"
        "Don't forget you can water your herb bed once a day (unless the valley rain "
        "beats you to it) and toss scraps into the compost bin beside the fence. "
        "The pond fish perk up nicely when you feed them a common herb too.",
        25,
        "",
    ),
    (
        "Lyra the Bard",
        "New Verse from the Taproom",
        "I finished a new stanza about your travels and the whole taproom toasted to it!\n\n"
        "Drop by the Inn whenever you want a warm cider — I tucked a spare sprig from "
        "the valley edge inside this envelope.",
        0,
        "ing_wild_mint",
    ),
    (
        "Bog-Witch Maren",
        "Stillroom Reminder",
        "The Fen mists have been thick this week.\n\n"
        "Remember: murky sludge from a botched brew isn't useless anymore — Bramwell's "
        "compost bin takes it happily. Keep a bottle of Spring Water handy for Tinctures.",
        0,
        "rg_empty_vial",
    ),
    (
        "Banker Maud Sterling",
        "Crownwatch Ledger Note",
        "Greetings from the Crownwatch Vaults.\n\n"
        "Press [H] anytime to review your Realm Almanac — season bonuses, weather fronts, "
        "your garden, pond, beehive, and active side jobs are all tallied there in one place.",
        35,
        "",
    ),
    (
        "Navigator Orlan",
        "Tides & Shoreline Drift",
        "Fair winds to you!\n\n"
        "Every morning the surf washes driftwood, salt, and the odd corked bottle onto "
        "Coral Cove's sand. Over on the Far Shore, the Drowning Flats uncover their own "
        "finds whenever the tide drops low.",
        20,
        "",
    ),
    (
        "Hearthmother Tavra",
        "Smoke on the Savannah",
        "The wind carries news even across the southern sea.\n\n"
        "Our signal post at Hearthwind Camp shares the same pouch as the mainland posts, "
        "so your letters will always find you whichever shore you walk.",
        30,
        "",
    ),
)

_SEASON_GREETINGS: dict[str, tuple[str, str, int, str]] = {
    "spring": (
        "Spring Almanac Bulletin",
        "Spring has arrived across the realm!\n\n"
        "Wild herbs are returning to full bloom and rain fronts are rolling through the "
        "valleys. Watch for the Spring Planting Faire on Days 10–11 at The Pinecrest Inn.",
        30,
        "",
    ),
    "summer": (
        "Summer Almanac Bulletin",
        "Summer sun warms the waters and trails!\n\n"
        "Anglers are already polishing their rods for the Midsummer Angler's Moot on "
        "Days 35–36. Bring your biggest catch of the day to Bramwell's weigh-in board.",
        30,
        "",
    ),
    "autumn": (
        "Autumn Almanac Bulletin",
        "Golden leaves are drifting into Pinecrest.\n\n"
        "The Autumn Harvest Faire runs Days 60–61 — bring a dish or fresh herbs to "
        "Bramwell's tasting table for a long Harvest Feast blessing.",
        30,
        "",
    ),
    "winter": (
        "Winter Almanac Bulletin",
        "Frost has settled on the highlands.\n\n"
        "Warm-weather critters hibernate until spring, so stock up on timber and brews. "
        "Midwinter Hearth Night arrives Days 85–86 — toss a log on the inn fire for luck!",
        35,
        "",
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
    from core.explorer_roster import WANDERER_HOMES

    for h in WANDERER_HANDLES:
        if h.lower() == needle:
            return h, str(WANDERER_HOMES.get(h, "valley")), "roaming"
    return None


_REPLY_OPENERS: tuple[str, ...] = (
    "Got your letter at the postbox — always good to hear from a fellow traveler!",
    "Picked up your note after coming off the trail. Appreciate you writing!",
    "Was just sorting my pack when the courier handed me your letter.",
    "Thanks for the note! Nice to swap word with someone else working these roads.",
)

_REPLY_GIFTS_ITEM: tuple[str, ...] = (
    "ing_wild_mint",
    "ing_sun_sage",
    "rg_empty_vial",
    "rg_brine_salt",
)


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


class MailboxSim:
    """Shared multi-location player mailbox simulation (zero-GPU, silent)."""

    def __init__(self) -> None:
        self.letters: list[MailLetter] = []
        self.pending_replies: list[PendingReply] = []
        self.sent_cooldowns: dict[str, float] = {}  # lower(handle) -> last sent total_hours
        self.total_sent: int = 0
        self.last_checked_day: int = -1
        self.last_season_sent: str = ""
        self._seq: int = 0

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
            delay_h = 6.0 + float((h >> 6) % 15)  # 6..20 in-game hours
            opener = _REPLY_OPENERS[(h >> 10) % len(_REPLY_OPENERS)]
            biome_pretty = biome.replace("_", " ").title()
            act_line = (
                f"I've been busy {activity} around {biome_pretty} lately."
                if activity and activity != "idle"
                else f"Taking a breather around {biome_pretty} for now."
            )
            gift_copper = 0
            gift_item = ""
            gift_roll = (h >> 14) % 100
            if gift_roll < 35:
                gift_copper = 12 + ((h >> 20) % 21)  # 12..32c
                ps = "Tucked a few spare coppers into the envelope for your next mug at Pinecrest."
            elif gift_roll < 55:
                cand = _REPLY_GIFTS_ITEM[(h >> 20) % len(_REPLY_GIFTS_ITEM)]
                if get_item(cand) is not None:
                    gift_item = cand
                ps = "Enclosed a little something extra from my pack."
            else:
                ps = "Safe roads out there — write again sometime!"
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
                )
            )
        return True, f"Posted your letter to {handle} ({POSTAGE_COPPER}c postage)."

    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        calendar: Any | None = None,
        festivals: Any | None = None,
    ) -> None:
        """Quietly deliver periodic letters and scheduled explorer replies."""
        if dt_game_hours <= 0.0 or calendar is None:
            return
        now_h = float(getattr(calendar, "total_hours", 0.0))
        total_day = int(getattr(calendar, "year", 0)) * 100 + int(getattr(calendar, "day", 0))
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
                    )
                else:
                    still_waiting.append(rep)
            self.pending_replies = still_waiting

        # Ensure a welcome note arrives on day 0 for fresh/upgraded saves
        if self.last_checked_day < 0:
            self.last_checked_day = total_day
            self.last_season_sent = season_key
            if not self.letters:
                sender, subj, body, gc, gi = _TOWNSFOLK_NOTES[0]
                self.send_letter(sender, subj, body, total_day, gift_copper=gc, gift_item_id=gi)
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

        if (h >> 4) % 2 == 0:
            sender, subj, body, gc, gi = _TOWNSFOLK_NOTES[(h >> 8) % len(_TOWNSFOLK_NOTES)]
            self.send_letter(sender, subj, body, total_day, gift_copper=gc, gift_item_id=gi)
        else:
            handle = WANDERER_HANDLES[(h >> 8) % len(WANDERER_HANDLES)]
            coin = 15 + ((h >> 12) % 31)
            body = (
                f"Met a quiet stretch of road today and thought I'd drop a card in the post.\n\n"
                f"Picked up a few spare coppers on the trail — buy yourself a warm mug at Pinecrest!\n\n"
                f"-- {handle}"
            )
            self.send_letter(handle, f"Postcard from {handle}", body, total_day, gift_copper=coin)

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
        except (TypeError, ValueError):
            self.__init__()
