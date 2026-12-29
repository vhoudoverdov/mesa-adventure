"""The Greenwood Fence: a small night-only black market hidden in the Hollow Tree Fortress (Dark Forest).

Zero-GPU and engine-agnostic. Owned by `EmergenceManager` (`em.black_market`, saved under ``"black_market"``).

* **Who / where:** three thieves (`THIEVES`) work the middle of the fortress floor, between the door and the chest. They are present only at night
  (`is_night`: the same 18:00-06:00 window as the Forestmen's Toll of the Greenwood). The first approach each night
  costs a door fee (`FENCE_FEE_COPPER`); paying grants a pass until dawn (`pass_until`).
  With Vex at the player's side the thieves charge half (`knows_the_crew`, `VEX_FEE_LINES`).
* **What:** a *small* shelf (4 to `SHELF_SIZE` pieces) whose random fill turns over every `SHELF_HOURS` in-game
  hours. Every piece carries a provenance tag (`SOURCES`) shown on its tooltip and quoted in the thieves' remarks.
  Fill pieces are rolled with ``crc32`` (never ``hash()``) per epoch and tagged `lifted` / `contraband`.
* **Real goods:** the other tags are earned. `collect_from_world` (called hourly by `EmergenceManager`) takes
  ``hijacked`` cargo seized when a Trade Caravan is ambushed (`CaravanSim.pop_seized`), ``estate`` lots that closed
  unsold at the Auction House (`AuctionHouse.pop_unsold`) and ``scouted`` relics left lying in a dungeon after a wipe
  (`ItemMarket.lost_lots`), plus ``estate`` pieces whose courier was robbed on the way to the winning bidder
  (`AuctionHouse.pop_robbed`, ~1.5% of NPC sales). Each is *removed* from its origin, so nothing is duplicated.
  Pieces taken from the patron ledger come home: if nobody buys one before it "moves on" it is reinstated
  (`ItemMarket.reinstate_item`), so the ledger (fixed at ~60 pieces, never refilled) does not drain. Real goods sit at the head
  of the shelf for `REAL_KEEP_H` hours, then "move on". A thin world means a thin shelf (scarcity); the random
  fill guarantees at least `LIFTED_MIN` pieces so the corner is never bare.
* **How:** the same two-sided barter table as the explorer trade (`FenceTradeSession` subclasses
  `ExplorerTradeSession`): offer items, coin or both. The fence asks a discount on what it sells but also pays only
  `FENCE_BUY_RATE` of fair value for what you hand over, and never haggles (no lucky rolls).
* **Hot goods:** everything bought here is stamped `InventoryItem.hot_until` = now + `hot_hours_for(item)`. While
  hot, the Crownwatch Auction House refuses to list or consign it (`core.auction_house.is_listable`), so the
  fence can never be used as a free flip. The cooldown is pegged to the House's longest listing window
  (`DURATIONS[-1]`) and rises with rarity.
* **Flavor only:** no notoriety. The market is felt through Chronicle lines, NPC remarks and the explorer board; it
  never toasts (emergence silence rule). The thieves mention Quill Marrowmere, the jester, as a satellite partner.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass
from typing import Any, Callable

from core.currency import Currency, format_copper
from core.economy import FOREST_TOLL_COPPER
from core.explorer_trade import TRADE_GRID_SLOTS, ExplorerTradeSession, item_trade_value_copper
from core.diagnostics import note_swallowed

# --- Tunables ----------------------------------------------------------------------------------------------------
FENCE_FEE_COPPER: int = FOREST_TOLL_COPPER + 30   # door fee: a little dearer than the Forestmen's toll
SHELF_SIZE: int = 6                               # hard cap (real goods + fill)
LIFTED_BASE: int = 4                              # fill pieces when no real goods are in
LIFTED_MIN: int = 2                               # fill never drops below this
REAL_MAX: int = 4                                 # most real goods held at once
REAL_KEEP_H: float = 96.0                         # real goods "move on" (via Quill) after four days
SCOUT_MIN_HOURS: float = 48.0                     # a relic lies lost this long (player + NPC crews get first go) before thieves reach it
SCOUT_CHANCE_PER_HOUR: float = 0.012
UNSOLD_TAKE_PCT: int = 35                         # chance an unsold, non-sacred auction lot is fenced
INTAKE_PER_TICK: int = 2                          # real goods accepted per hourly tick (anti-flood)
REAL_ASK: dict[str, float] = {"hijacked": 0.62, "estate": 0.80, "scouted": 0.78}
SHELF_HOURS: float = 48.0                         # a new shelf every two in-game days
FENCE_BUY_RATE: float = 0.55                      # share of fair value the fence credits for the player's goods
PURSE_START: int = 1_400
PURSE_CAP: int = 2_400
PURSE_REFILL_PER_HOUR: float = 18.0
NIGHT_START: float = 18.0
NIGHT_END: float = 6.0
HOT_BASE_HOURS: float = 48.0                      # == longest Auction House listing (`auction_house.DURATIONS[-1]`)
HOT_RARITY_EXTRA: dict[str, float] = {"common": 0.0, "magic": 0.0, "renowned": 24.0, "sacred": 48.0}
RUMOR_KEEP: int = 4

VEX_FEE_SHARE: float = 0.5                        # share of the door fee charged while Vex is with the player
VEX_SPECIES_ID: str = "merc_rogue"

FENCE_NAME: str = "The Greenwood Fence"
QUILL_NAME: str = "Quill Marrowmere"


def is_night(time_of_day: float) -> bool:
    """Same dusk/night window the Toll of the Greenwood uses."""
    t = float(time_of_day) % 24.0
    return t >= NIGHT_START or t < NIGHT_END


def hours_until_dawn(time_of_day: float) -> float:
    return (NIGHT_END - float(time_of_day)) % 24.0


def _rarity_id(rarity: Any) -> str:
    """`"common"|"magic"|"renowned"|"sacred"` from a str or a catalog `ItemRarity` enum."""
    val = getattr(rarity, "value", rarity)
    if isinstance(val, tuple) and val:
        val = val[0]
    return str(val or "common").lower()


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


# --- Cast --------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Thief:
    thief_id: str
    name: str
    epithet: str
    specialty: str
    categories: tuple[str, ...]            # catalog `Item.category` values
    subtypes: tuple[str, ...] = ()         # catalog `Item.subtype` values (empty = any)
    subtype_prefix: tuple[str, ...] = ()   # catalog `Item.subtype` prefixes (leather_ ...)
    lazy_prefix: tuple[str, ...] = ()      # lazy (non-catalog) item id prefixes, e.g. alchemy `pot_`
    slots: int = 2
    discount: tuple[float, float] = (0.58, 0.80)   # asking price as a share of fair value
    blurb: str = ""


THIEVES: tuple[Thief, ...] = (
    Thief(
        "wren", "Sallow Wren", "the cutpurse", "blades & light leathers",
        categories=("weapon", "armor"), subtypes=("dagger", "bow", "crossbow"), subtype_prefix=("leather_",),
        blurb="daggers and leather kit that walked off somebody else's belt",
    ),
    Thief(
        "bristle", "Bristle Tamsin", "the magpie", "trinkets & gems",
        categories=("trinket", "gem"), subtypes=("necklace", "charm", "gem"),
        blurb="shiny things with the old owner's name filed off",
    ),
    Thief(
        "hush", "Hush", "the quiet one", "oddments & reagents",
        categories=("consumable", "ingredient", "trinket"), lazy_prefix=("pot_", "rg_"), subtypes=("charm",),
        discount=(0.62, 0.84),
        blurb="unlabeled bottles and reagents nobody is asking about",
    ),
)
THIEF_BY_ID: dict[str, Thief] = {t.thief_id: t for t in THIEVES}

# provenance tag -> (tooltip label, remark fragment)
SOURCES: dict[str, tuple[str, str]] = {
    "hijacked": ("Hijacked caravan stock", "fell off a caravan that never reached the Faire"),
    "estate": ("Estate piece", "came out of an estate sale that found no bidders"),
    "lifted": ("Lifted from a vendor", "left a shop shelf without a receipt"),
    "contraband": ("Contraband", "is not the sort of thing the Faire will admit to selling"),
    "scouted": ("Scouted loot", "was lifted out of a tomb before its owner could go back for it"),
}
# Random fill is only ever lifted or contraband; hijacked / estate / scouted are earned from real world events.
_SOURCE_BY_THIEF: dict[str, tuple[str, ...]] = {
    "wren": ("lifted", "lifted", "contraband"),
    "bristle": ("lifted", "contraband"),
    "hush": ("contraband", "lifted"),
}

OPEN_LINES: tuple[str, ...] = (
    "Keep your voice down. Look, but don't look long.",
    "Door fee's paid, so we're friends until sunrise.",
    "Nothing here has a name on it. That's the charm.",
    "Buy, barter, or leave. Wren doesn't care which.",
)
DECLINE_LINES: tuple[str, ...] = (
    "That's not enough to hide a thing like this. Add something.",
    "We take a risk moving this. Sweeten the pot.",
    "Your offer's thin. A thief has to eat too.",
    "No haggling. The number is the number.",
)
ACCEPT_LINES: tuple[str, ...] = (
    "Done. You were never here.",
    "A pleasure. Don't flash it in town for a few days.",
    "Pocket it quick. It's still warm.",
    "Good doing business. Go out the back way.",
)
# The door prompt while Vex is along: (thief_id, line), one per thief. `{fee}` / `{full}` are copper amounts.
VEX_FEE_LINES: tuple[tuple[str, str], ...] = (
    ("wren", "Is that Vex with you? Put the knives away, we know this one."),
    ("bristle", "The door is {full}c, and we never bend on it. For Vex, we make an exception."),
    ("hush", "Half. {fee}c. Tell no one."),
)
CLOSED_LINES: tuple[str, ...] = (
    "Just woodsmen and a map table here by day. Come back after dark.",
)
HOT_LINES: tuple[str, ...] = (
    "Hot goods, friend. The Auction House won't touch it for {hours}h.",
)


# --- Clock & hot goods -------------------------------------------------------------------------------------------
_CLOCK: Callable[[], float] | None = None


def set_clock_provider(provider: Callable[[], float] | None) -> None:
    """Register the in-game-hour clock (`BlackMarketSim.clock_h`) used to age hot goods."""
    global _CLOCK
    _CLOCK = provider


def now_hours() -> float:
    return float(_CLOCK()) if _CLOCK is not None else 0.0


def hot_hours_for(item: Any) -> float:
    """Cooldown an item carries after leaving the fence, relative to the Auction House's longest listing."""
    try:
        from core.auction_house import DURATIONS

        base = float(DURATIONS[-1])
    except Exception:  # pragma: no cover - import guard for headless tooling
        base = HOT_BASE_HOURS
    rarity = _rarity_id(getattr(item, "rarity", "common"))
    return base + HOT_RARITY_EXTRA.get(rarity, 0.0)


def hot_hours_left(item: Any) -> float:
    """Remaining in-game hours before `item` may be auctioned (0 when cool or never hot)."""
    until = float(getattr(item, "hot_until", 0.0) or 0.0)
    if until <= 0.0:
        return 0.0
    return max(0.0, until - now_hours())


def mark_hot(item: Any) -> float:
    """Stamp `item` hot; returns the hours of cooldown applied."""
    hrs = hot_hours_for(item)
    item.hot_until = max(float(getattr(item, "hot_until", 0.0) or 0.0), now_hours() + hrs)
    return hrs


# --- Shelf generation --------------------------------------------------------------------------------------------
def _thief_pool(t: Thief) -> list[tuple[str, int, str]]:
    """`(item_id, fair_value, rarity)` for items this thief deals in (catalog + lazy alchemy ids)."""
    from assets.items import ITEM_CATALOG

    out: list[tuple[str, int, str]] = []
    for iid in sorted(ITEM_CATALOG):
        it = ITEM_CATALOG[iid]
        cat = str(it.category).lower()
        sub = str(it.subtype).lower()
        if cat not in t.categories:
            continue
        ok = (sub in t.subtypes) or any(sub.startswith(p) for p in t.subtype_prefix)
        if not ok:
            continue
        if bool(getattr(it, "stackable", False)):
            continue
        out.append((iid, int(it.value_copper), _rarity_id(it.rarity)))
    if t.lazy_prefix:
        try:
            from assets.items.alchemy_items import alchemy_item_catalog

            cat_map = alchemy_item_catalog()
            for iid in sorted(cat_map):
                if iid.startswith(t.lazy_prefix):
                    it = cat_map[iid]
                    out.append((iid, int(getattr(it, "value_copper", 0) or 0), _rarity_id(getattr(it, "rarity", "common"))))
        except Exception:  # pragma: no cover
            note_swallowed()
    # Sacred pieces never turn up on a back-corner shelf.
    return [r for r in out if r[1] > 0 and r[2] != "sacred"]


def _weighted_pick(pool: list[tuple[str, int, str]], rng: random.Random, taken: set[str]) -> tuple[str, int, str] | None:
    cand = [p for p in pool if p[0] not in taken]
    if not cand:
        return None
    # Mostly everyday and magic pieces; a renowned find is rare.
    weights = [{"common": 1.0, "magic": 0.7, "renowned": 0.12}.get(p[2], 0.5) for p in cand]
    return rng.choices(cand, weights=weights, k=1)[0]


def roll_shelf(epoch: int, thieves: tuple[Thief, ...] = THIEVES, size: int = SHELF_SIZE) -> list[dict[str, Any]]:
    """Deterministic shelf for `epoch`: list of entries ``{uid, item, thief, source, ask}``."""
    from assets.items import get_item

    shelf: list[dict[str, Any]] = []
    taken: set[str] = set()
    n = max(1, len(thieves))
    counts = [size // n + (1 if i < size % n else 0) for i in range(n)]
    for ti, t in enumerate(thieves):
        pool = _thief_pool(t)
        rng = random.Random(_crc(f"fence|{epoch}|{t.thief_id}"))
        for si in range(counts[ti]):
            pick = _weighted_pick(pool, rng, taken)
            if pick is None:
                break
            iid = pick[0]
            taken.add(iid)
            cat = get_item(iid)
            if cat is None:
                continue
            try:
                inv = cat.to_inventory_item(rng=random.Random(_crc(f"fence-roll|{epoch}|{iid}|{si}")))
            except TypeError:
                inv = cat.to_inventory_item()
            lo, hi = t.discount
            disc = lo + (hi - lo) * (_crc(f"fence-disc|{epoch}|{iid}") % 1000) / 999.0
            src = _SOURCE_BY_THIEF[t.thief_id][_crc(f"fence-src|{epoch}|{iid}") % len(_SOURCE_BY_THIEF[t.thief_id])]
            label = SOURCES[src][0]
            inv.stats["Provenance"] = label
            shelf.append(
                {
                    "uid": f"{epoch}:{t.thief_id}:{si}",
                    "item": inv.to_dict(),
                    "thief": t.thief_id,
                    "source": src,
                    "ask": round(disc, 3),
                }
            )
    return shelf[:size]


# --- The simulation ----------------------------------------------------------------------------------------------
class BlackMarketSim:
    """Hourly state of the Greenwood Fence (shelf epoch, purse, door pass and recent rumors)."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.clock_h: float = 0.0
        self.epoch: int = -1
        self.shelf: list[dict[str, Any]] = []
        self.purse: Currency = Currency(total_copper=PURSE_START)
        self.pass_until: float = -1.0
        self.sales: int = 0
        self.intake_seq: int = 0
        self._returns: list[dict[str, Any]] = []   # ledger pieces that moved on unsold, awaiting reinstatement
        self.rumors: list[str] = []
        self._pending_chronicle: list[str] = []
        self._purse_frac: float = 0.0
        self._taken_this_tick: int = 0
        self.ensure_shelf()

    # --- clock -----------------------------------------------------------------------------------------------
    def tick_hours(self, dt_game_hours: float) -> list[str]:
        """Advance the clock, refill the purse, turn the shelf over; returns Chronicle lines (rare)."""
        dt = max(0.0, float(dt_game_hours))
        if dt <= 0.0:
            return self._drain()
        self.clock_h += dt
        self._taken_this_tick = 0
        self._expire_real()
        self._purse_frac += PURSE_REFILL_PER_HOUR * dt
        add = int(self._purse_frac)
        if add > 0 and self.purse.total_copper < PURSE_CAP:
            self.purse.add(min(add, PURSE_CAP - self.purse.total_copper))
        self._purse_frac -= add
        self.ensure_shelf()
        return self._drain()

    def _drain(self) -> list[str]:
        out, self._pending_chronicle = self._pending_chronicle, []
        return out

    def ensure_shelf(self) -> None:
        ep = int(self.clock_h // SHELF_HOURS)
        if ep == self.epoch and self.shelf is not None:
            return
        first = self.epoch < 0
        self.epoch = ep
        self._expire_real()
        real = self.real_entries()
        self.shelf = real + roll_shelf(ep, size=self.lifted_target(len(real)))
        if not first and self.shelf:
            first_entry = self.shelf[0]
            name = str(first_entry["item"].get("name", "something shiny"))
            src = SOURCES.get(first_entry["source"], ("", ""))[1]
            line = f"Word in the Dark Forest is the Greenwood Fence has fresh goods: {name} {src}."
            self.rumors = ([line] + self.rumors)[:RUMOR_KEEP]
            self._pending_chronicle.append(line)

    # --- real goods ------------------------------------------------------------------------------------------
    @staticmethod
    def lifted_target(n_real: int) -> int:
        """Random-fill pieces for a shelf holding `n_real` real goods: thin when the world gives little."""
        return max(LIFTED_MIN, min(SHELF_SIZE - n_real, LIFTED_BASE - n_real))

    def real_entries(self) -> list[dict[str, Any]]:
        return [e for e in self.shelf if e.get("real")]

    def real_room(self) -> bool:
        """True when another real piece can be taken without displacing an older one."""
        return len(self.real_entries()) < REAL_MAX and self._taken_this_tick < INTAKE_PER_TICK

    def _expire_real(self) -> None:
        keep = [e for e in self.shelf if not e.get("real") or self.clock_h - float(e.get("born", 0.0)) < REAL_KEEP_H]
        if len(keep) != len(self.shelf):
            for e in self.shelf:
                if e not in keep:
                    self._send_home(e)
            self.shelf = keep

    def _send_home(self, entry: dict[str, Any]) -> None:
        """A real piece leaves the shelf unsold: a ledger piece goes back to a collector (see `collect_from_world`)."""
        if entry.get("ledger") and isinstance(entry.get("item"), dict):
            self._returns.append(dict(entry["item"]))
            del self._returns[:-8]

    @staticmethod
    def _thief_for(item: Any, salt: str) -> str:
        cat, sub = str(getattr(item, "category", "")).lower(), str(getattr(item, "subtype", "")).lower()
        fits = [
            t for t in THIEVES
            if cat in t.categories and (not t.subtypes or sub in t.subtypes or any(sub.startswith(p) for p in t.subtype_prefix))
        ]
        pool = fits or list(THIEVES)
        return pool[_crc(f"fence-who|{salt}") % len(pool)].thief_id

    def accept_goods(self, raw_item: Any, source: str, note: str = "", chronicle: str = "", *, ledger: bool = False) -> bool:
        """Put one *real* piece (already removed from its origin) at the head of the shelf."""
        from core.inventory import InventoryItem

        if source not in REAL_ASK or not isinstance(raw_item, dict):
            return False
        try:
            it = InventoryItem.from_dict(dict(raw_item))
        except Exception:
            return False
        if it is None:
            return False
        if not isinstance(getattr(it, "stats", None), dict):
            it.stats = {}
        it.stats["Provenance"] = SOURCES[source][0]
        self.intake_seq += 1
        key = f"{self.intake_seq}|{it.item_id}"
        real = self.real_entries()
        if len(real) >= REAL_MAX:  # the oldest piece moves on to make room
            oldest = min(real, key=lambda e: float(e.get("born", 0.0)))
            self.shelf.remove(oldest)
            self._send_home(oldest)
        entry = {
            "uid": f"r{self.intake_seq}",
            "item": it.to_dict(),
            "thief": self._thief_for(it, key),
            "source": source,
            "ask": round(REAL_ASK[source] + ((_crc(f"fence-ask|{key}") % 9) - 4) / 100.0, 3),
            "real": True,
            "ledger": bool(ledger),
            "born": round(self.clock_h, 3),
            "note": note,
        }
        self.shelf.insert(0, entry)
        while len(self.shelf) > SHELF_SIZE:  # fill gives way to real goods
            for i in range(len(self.shelf) - 1, -1, -1):
                if not self.shelf[i].get("real"):
                    del self.shelf[i]
                    break
            else:
                break
        self._taken_this_tick += 1
        line = chronicle or f"Word in the Dark Forest: the Greenwood Fence is holding {it.name}."
        self.rumors = ([line] + self.rumors)[:RUMOR_KEEP]
        self._pending_chronicle.append(line)
        return True

    def collect_from_world(self, dt_game_hours: float, *, caravans: Any = None, item_market: Any = None) -> int:
        """Pull real goods out of the other sims (hourly, called before `tick_hours`); returns how many were taken."""
        before = self.intake_seq
        dt = max(0.0, float(dt_game_hours))
        if item_market is not None and self._returns and hasattr(item_market, "reinstate_item"):
            from core.inventory import InventoryItem

            for raw in self._returns:
                try:
                    item_market.reinstate_item(InventoryItem.from_dict(dict(raw)), None)
                except Exception:  # pragma: no cover - a bad row must not wedge the sim
                    note_swallowed()
            self._returns = []
        if caravans is not None and hasattr(caravans, "pop_seized"):
            for c in caravans.pop_seized():
                route = str(c.get("route", "a caravan"))
                self.accept_goods(
                    c.get("item"), "hijacked", note=f"came off the {route}",
                    chronicle=f"Raiders hit the {route}; part of the cargo has gone to ground with the Greenwood Fence.",
                )
        ah = getattr(item_market, "auction", None) if item_market is not None else None
        if ah is not None and hasattr(ah, "pop_robbed"):
            for c in ah.pop_robbed():
                if not self.real_room():
                    continue  # nothing taken: the courier got through
                uid, lots = c.get("lot_uid"), getattr(item_market, "lots", None)
                if uid is not None and isinstance(lots, list):
                    for lot in list(lots):
                        if lot.uid == uid and not lot.lost_in:
                            lots.remove(lot)
                name, buyer = str(c.get("name", "a piece")), str(c.get("buyer") or "its buyer")
                self.accept_goods(
                    c.get("item"), "estate", note=f"never reached {buyer}; the courier was found in a ditch", ledger=True,
                    chronicle=f"The {name} won at the Crownwatch Auction House never reached {buyer}; the Greenwood Fence has it now.",
                )
        if ah is not None and hasattr(ah, "pop_unsold"):
            for c in ah.pop_unsold():
                if str(c.get("rarity", "")).lower() == "sacred" or not self.real_room():
                    continue
                if _crc(f"fence-unsold|{c.get('uid')}|{int(self.clock_h)}") % 100 >= UNSOLD_TAKE_PCT:
                    continue
                uid, lots = c.get("lot_uid"), getattr(item_market, "lots", None)
                if uid is not None and isinstance(lots, list):
                    for lot in list(lots):
                        if lot.uid == uid and not lot.lost_in:
                            lots.remove(lot)
                name = str(c.get("name", "a piece"))
                self.accept_goods(
                    c.get("item"), "estate", note="went unsold at the Crownwatch Auction House", ledger=True,
                    chronicle=f"Nobody bid on the {name} at the Crownwatch Auction House; it turned up in the Dark Forest instead.",
                )
        if item_market is not None and dt > 0.0 and hasattr(item_market, "lost_lots") and self.real_room():
            lost = [
                l for l in item_market.lost_lots()
                if l.lost_hours >= SCOUT_MIN_HOURS and l.lost_item and str(l.rarity).lower() != "sacred"
            ]
            lost.sort(key=lambda l: -l.lost_hours)
            if lost and self.rng.random() < min(1.0, SCOUT_CHANCE_PER_HOUR * dt):
                lot = lost[0]
                payload, name = dict(lot.lost_item), str(lot.name)
                try:
                    from core.living_dungeons import dungeon_display_name

                    where = dungeon_display_name(lot.lost_in)
                except Exception:  # pragma: no cover
                    where = "the dark"
                # Physical custody leaves the patron ledger (same path as a player recovery).
                if item_market.recover_lost_lot(lot.uid, by="player") is not None:
                    self.accept_goods(
                        payload, "scouted", note=f"was lifted out of {where} before anyone went back for it", ledger=True,
                        chronicle=f"The {name} lost in {where} never made it back to its owner; the Greenwood Fence has it now.",
                    )
        return self.intake_seq - before

    # --- access ----------------------------------------------------------------------------------------------
    def is_open(self, time_of_day: float) -> bool:
        return is_night(time_of_day)

    def has_pass(self) -> bool:
        return self.clock_h < self.pass_until

    def pay_fee(self, time_of_day: float) -> None:
        self.pass_until = self.clock_h + hours_until_dawn(time_of_day)

    # --- shelf -----------------------------------------------------------------------------------------------

    def thief_name(self, entry: dict[str, Any]) -> str:
        t = THIEF_BY_ID.get(str(entry.get("thief", "")))
        return t.name if t else "A thief"

    # --- flavor ----------------------------------------------------------------------------------------------
    def quill_line(self, stop_label: str = "") -> str:
        where = f" Last I heard he's pitched up at {stop_label}." if stop_label else ""
        return (
            f"{QUILL_NAME}? Our man with the bells. He moves what we can't carry through the Faire towns.{where}"
        )

    def rumor(self, rng: random.Random | None = None) -> str | None:
        """A line explorers or tavern folk may pass along (never a toast)."""
        r = rng or self.rng
        if self.rumors and r.random() < 0.7:
            return self.rumors[0]
        if self.shelf:
            e = r.choice(self.shelf)
            return f"They say the Fence has a {e['item'].get('name', 'trinket')} going cheap, if you know where to knock."
        return None

    def remark(self, rng: random.Random | None = None, stop_label: str = "") -> str:
        r = rng or self.rng
        roll = r.random()
        if roll < 0.28:
            return self.quill_line(stop_label)
        if roll < 0.6 and self.shelf:
            e = r.choice(self.shelf)
            frag = e.get("note") or SOURCES.get(e["source"], ("", "came from somewhere"))[1]
            return f"That {e['item'].get('name', 'piece')} {frag}. Do not ask me which."
        return r.choice(OPEN_LINES)

    # --- save ------------------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "clock_h": round(self.clock_h, 3),
            "epoch": int(self.epoch),
            "shelf": [dict(e) for e in self.shelf],
            "purse": int(self.purse.total_copper),
            "pass_until": round(self.pass_until, 3),
            "sales": int(self.sales),
            "intake_seq": int(self.intake_seq),
            "returns": [dict(r) for r in self._returns],
            "rumors": list(self.rumors[:RUMOR_KEEP]),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        self.clock_h = max(0.0, float(data.get("clock_h", 0.0) or 0.0))
        ep = int(data.get("epoch", -1))
        raw = data.get("shelf")
        shelf = [dict(e) for e in raw if isinstance(e, dict) and "uid" in e and "item" in e] if isinstance(raw, list) else []
        if ep == int(self.clock_h // SHELF_HOURS) and (shelf or ep >= 0):
            self.epoch, self.shelf = ep, shelf
        else:
            self.epoch = -1
            self.ensure_shelf()
        self.purse = Currency(total_copper=max(0, min(PURSE_CAP * 2, int(data.get("purse", PURSE_START) or 0))))
        self.pass_until = float(data.get("pass_until", -1.0) or -1.0)
        self.sales = max(0, int(data.get("sales", 0) or 0))
        self.intake_seq = max(0, int(data.get("intake_seq", 0) or 0))
        self._returns = [dict(r) for r in (data.get("returns") or []) if isinstance(r, dict)][:8]
        self.rumors = [str(s) for s in (data.get("rumors") or []) if s][:RUMOR_KEEP]
        self._pending_chronicle = []


# --- Barter ------------------------------------------------------------------------------------------------------
class FenceStall:
    """Duck-typed stand-in for an explorer so the existing trade window can show the fence."""

    def __init__(self, sim: BlackMarketSim) -> None:
        self.sim = sim
        self.profile = type("FenceProfile", (), {"handle": FENCE_NAME})()
        self.coin_purse: Currency = sim.purse
        self.resources: dict[str, int] = {}
        self.gear = None
        self.x = 0.0
        self.z = 0.0
        self.interact_hold_until = 0.0
        self.in_tavern = False


def knows_the_crew(merc: Any | None) -> bool:
    """True when `merc` is Vex, hired and standing beside the player (not fallen, dismissed or away on an errand)."""
    return (
        merc is not None
        and getattr(merc, "species_id", "") == VEX_SPECIES_ID
        and bool(merc.alive)
        and not merc.removed
    )


def door_fee_copper(factions: Any | None = None, *, with_vex: bool = False) -> int:
    """Return nightly Fence door fee adjusted by Greenwood faction standing, then halved if Vex is along."""
    mult = float(factions.fence_fee_multiplier()) if (factions is not None and hasattr(factions, "fence_fee_multiplier")) else 1.0
    fee = max(10, int(round(FENCE_FEE_COPPER * mult)))
    return max(1, int(fee * VEX_FEE_SHARE)) if with_vex else fee


def vex_fee_text(fee: int, full: int) -> str:
    """The three thieves' remarks on letting Vex's companion in for half, one named line each."""
    return "\n".join(f'{THIEF_BY_ID[tid].name}: "{line.format(fee=fee, full=full)}"' for tid, line in VEX_FEE_LINES)


class FenceTradeSession(ExplorerTradeSession):
    """Two-sided barter with the fence: copper, goods or both; fixed asking prices, no luck.

    The fence's side of the table shows the whole shelf; clicking a piece (`explorer_slot_clicked`) marks it for
    purchase. The player then offers coin, goods (credited at `FENCE_BUY_RATE`) or both until the ask is covered.
    """

    title_text: str = "The Greenwood Fence"
    explorer_label_text: str = "Hot Goods"

    def __init__(
        self,
        sim: BlackMarketSim,
        player_inventory: Any,
        player_currency: Currency,
        *,
        rng: random.Random | None = None,
        factions: Any | None = None,
    ) -> None:
        self.sim = sim
        self.factions = factions
        stall = FenceStall(sim)
        super().__init__(stall, player_inventory, player_currency, rng=rng, explorer_items=[])
        from core.inventory import InventoryItem

        self.selected: set[int] = set()
        self._entries: list[dict[str, Any]] = []
        self.explorer_offer.items.clear()
        self.explorer_offer.copper = 0
        self.explorer_waiting = False
        for e in self.sim.shelf[:TRADE_GRID_SLOTS]:
            self._entries.append(e)
            self.explorer_offer.items.append((None, InventoryItem.from_dict(e["item"])))
        self.status_message = "Click a piece to pick it, then offer coin, goods, or both."

    # --- UI hooks --------------------------------------------------------------------------------------------
    def cheapest_idx(self) -> int:
        return min(range(len(self._entries)), key=self.ask_copper)

    def ask_copper(self, idx: int) -> int:
        item = self.explorer_offer.items[idx][1]
        return max(1, int(round(item_trade_value_copper(item) * float(self._entries[idx].get("ask", 0.7)))))

    def slot_caption(self, idx: int) -> str:
        if idx < 0 or idx >= len(self._entries):
            return ""
        return f"[{self.ask_copper(idx)}c]" if idx in self.selected else f"{self.ask_copper(idx)}c"

    def explorer_slot_clicked(self, idx: int) -> bool:
        if self.completed or idx < 0 or idx >= len(self._entries):
            return False
        item = self.explorer_offer.items[idx][1]
        entry = self._entries[idx]
        if idx in self.selected:
            self.selected.discard(idx)
            self.status_message = f"Put {item.name} back."
        else:
            self.selected.add(idx)
            src = SOURCES.get(str(entry.get("source", "")), ("", ""))[0]
            self.status_message = f"{self.sim.thief_name(entry)}: {item.name} ({src}). {self.ask_copper(idx)}c, or the equal in goods."
        self._reset_confirmations()
        return True

    # --- pricing ---------------------------------------------------------------------------------------------
    def ask_total(self) -> int:
        return sum(self.ask_copper(i) for i in sorted(self.selected))

    def player_credit(self) -> int:
        bonus = (
            float(self.factions.fence_buy_rate_bonus())
            if (self.factions is not None and hasattr(self.factions, "fence_buy_rate_bonus"))
            else 0.0
        )
        rate = min(0.65, FENCE_BUY_RATE + bonus)
        goods = sum(int(item_trade_value_copper(it) * rate) for _, it in self.player_offer.items)
        return goods + max(0, int(self.player_offer.copper))

    def can_confirm(self) -> bool:
        return not self.completed and bool(self.selected) and self.player_offer.has_offer()

    def evaluate_explorer_acceptance(self, rng: random.Random | None = None) -> tuple[bool, str]:
        r = rng if rng is not None else self.rng
        if self.player_credit() >= self.ask_total():
            return True, r.choice(ACCEPT_LINES)
        return False, r.choice(DECLINE_LINES)

    def _can_player_fit_explorer_items(self) -> bool:
        from core.inventory import is_paper_doll_item

        bag = self.player_inventory.active_bag
        slots = bag.slots[: bag.base_capacity]
        offered = {idx for idx, _ in self.player_offer.items if idx is not None}
        empty_after = sum(
            1
            for i, it in enumerate(slots)
            if it is None or i in offered or (bag.paper_doll and is_paper_doll_item(it))
        )
        return empty_after >= len(self.selected)

    def execute_trade(self) -> tuple[bool, str]:
        if self.completed:
            return False, "Trade already completed."
        if not self.can_confirm():
            return False, "Pick something from the shelf and offer something for it."
        if not self.player_currency.can_afford(self.player_offer.copper):
            return False, "You don't have enough coin for that offer."
        slots = self.player_inventory.active_bag.slots
        for idx, expected in self.player_offer.items:
            if idx is None or idx < 0 or idx >= len(slots) or slots[idx] is not expected:
                return False, "Your offered items changed - please re-add them."
            if getattr(expected, "equipped", False):
                return False, "Unequip offered items before confirming."
        if not self._can_player_fit_explorer_items():
            return False, "Not enough space in your pack for that."

        for idx, _ in self.player_offer.items:
            if idx is not None:
                self.player_inventory.remove_slot(idx)
        bought: list[Any] = []
        for i in sorted(self.selected):
            it = self.explorer_offer.items[i][1]
            mark_hot(it)
            self.player_inventory.add_item(it)
            bought.append(it)
            ent = self._entries[i]
            if ent in self.sim.shelf:
                self.sim.shelf.remove(ent)
        # Stackables that merged into an existing stack carry the hot stamp for the whole stack.
        for it in bought:
            if getattr(it, "stackable", False):
                for bag in self.player_inventory.bags:
                    for s in bag.slots:
                        if s is not None and s.item_id == it.item_id:
                            s.hot_until = max(float(s.hot_until or 0.0), float(it.hot_until))
        if self.player_offer.copper > 0:
            self.player_currency.spend(self.player_offer.copper)
            self.sim.purse.add(self.player_offer.copper)
        self.sim.sales += len(bought)
        self.completed = True
        self.status_message = "Done. Those are hot: the Auction House will not take them for a while."
        return True, self.status_message
