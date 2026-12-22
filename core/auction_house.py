"""The Crownwatch Auction House: the Treasure Ledger's collector trades, held in the open.

Zero-GPU and hourly, owned by `ItemMarket` (`item_market.auction`) so it shares one source of price truth with the
ledger. Two kinds of listing share one board:

* **Lot listings** - the ~1 collector trade/hour of `ItemMarket._trade` now (mostly) puts a ledger `Lot` on the
  block instead of settling privately. The lot is re-appraised from a freshly rolled item of its kind (so what the
  player sees is the exact piece they receive), bidders arrive hour by hour, and when the auction closes
  `ItemMarket.record_sale` moves the lot's value, tastes and buzz exactly like a private trade did.
* **Player listings** - the player lists a gear piece (deposit up front, a cut of the final price on a sale).
  Patrons and virtual explorers bid on it with the same demand model (`ItemMarket.price_multiplier_for_item`).

Bidders: the named `PATRONS` (estate-capped) and the virtual explorers, who spend their own `savings_copper`:
a top bid is debited at once and refunded when outbid, listing fees come out of it, and sale proceeds go back in
(a fallback pool built from the named wanderer handles, with no balances, is used when no sim is bound). Each listing has a hidden `ceiling` (what the piece is
worth to the room right now); a bidder's own ceiling is that times noise, so overpriced pieces sit and good ones
bubble. Late bidders ("snipers") show up in the last two hours. Everything is seeded per listing and hour with
`crc32`, so reloading a save cannot re-roll an outcome.

The player's side is a pure API (no currency or inventory access here): `place_bid` / `buyout` / `list_item`
return the copper to charge, and everything the player is owed - won pieces, sale proceeds, refunds, returned
pieces - waits in `claims` until collected at the auctioneer (`collect`). `events` is a queue the UI drains
(`pop_events`): `won`, `lost` and `sold` are toasted; `outbid` and `expired` stay quiet.
"""
from __future__ import annotations

import math
import random
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable

from assets.items.pet_catalog import DROP_ONLY_PET_CATALOG
from core.item_market import (
    LOT_MAX_MULT,
    LOT_MIN_MULT,
    PATRONS,
    _LOT_CATEGORIES,
    _PATRON_BY_ID,
    _RARITY_ORDER,
    _clamp,
    _rarity_id,
)

# --- Pace & limits -----------------------------------------------------------------------------------------
DURATIONS: tuple[int, ...] = (12, 24, 48)       # in-game hours a listing may run
MAX_NPC_LISTINGS = 10
MAX_PLAYER_LISTINGS = 8
BID_CHANCE = 0.35                               # per listing per hour a bidder looks in
SNIPE_CHANCE = 0.60                             # ... in the last `SNIPE_HOURS`
SNIPE_HOURS = 2
BUYOUT_SNAP_CHANCE = 0.15                       # a bidder whose ceiling covers the buyout may just take it
INCREMENT = 0.05                                # minimum raise: 5% of the standing bid (at least 1 copper)
DEPOSIT_RATE = 0.04                             # non-refundable listing fee per DURATIONS[0] hours, share of the piece's appraisal
DEPOSIT_MIN = 5
COURIER_ROBBERY_PERMILLE = 15                   # chance (per 1000) a sold NPC lot never reaches its buyer (-> the fence)
SALE_CUT = 0.08                                 # the House keeps this share of a player's sale
NPC_START_FRAC = 0.55                           # an NPC seller opens at this share of the lot's value
NPC_START_FLOOR_FAIR = 0.6                      # ...but never below this share of fair value (no flip-for-free)
BIDDER_CEILING_CAP = 1.15                       # noise may never lift a bidder past this x the hidden ceiling
CHRONICLE_MIN_RANK = 2                          # renowned and above are worth a Chronicle line
CHRONICLE_KEEP = 12
NPC_BUYOUT_FRAC = 1.5
NPC_BUYOUT_CHANCE = 0.4
EXPLORER_PURSE_SHARE = 0.9                      # an explorer will commit at most this share of their savings
FALLBACK_EXPLORER_PURSE = 9_000
HISTORY_KEEP = 14
EVENT_KEEP = 40
BID_LOG_KEEP = 6
FAMILIAR_LIST_ODDS = 400                        # hourly 1-in-N a patron puts up a drop-only familiar
FAMILIAR_START_FRAC = 0.6
FAMILIAR_BUYOUT_FRAC = 1.5
PLAYER = "player"
TOASTED_EVENTS = frozenset({"won", "lost", "sold"})


def _vendor_ids() -> frozenset[str]:
    from assets.npcs.vendors import VENDOR_PROFILES

    return frozenset(VENDOR_PROFILES)


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def min_raise(current: int) -> int:
    return max(1, int(math.ceil(max(0, current) * INCREMENT)))


def deposit_for(fair_copper: int, hours: int = DURATIONS[0]) -> int:
    base = max(DEPOSIT_MIN, int(round(max(0, int(fair_copper)) * DEPOSIT_RATE)))
    return int(round(base * int(hours) / DURATIONS[0]))   # proportional to the time on the block


CONSIGNABLE_CATEGORIES: frozenset[str] = frozenset({"consumable", "ammo", "ingredient", "gem"})
MAX_SUPPLY_LOTS: int = 12
SUPPLY_SALE_CUT: float = 0.05           # 5% House cut on consigned delve supplies
SUPPLY_PRICE_CAP_MULT: float = 1.05     # <= 1.05x fair value, scaled down while the market index is below 1.0


def hot_goods_hours(item: Any) -> float:
    """Hours left on a black-market item's cooldown (`core.black_market`); 0 when it is clean."""
    try:
        if float(getattr(item, "hot_until", 0.0) or 0.0) <= 0.0:
            return 0.0
        from core.black_market import hot_hours_left

        return hot_hours_left(item)
    except Exception:
        return 0.0


def _hot_message(item: Any) -> str:
    return f"That's hot goods from the Greenwood Fence. The House won't touch it for another {int(math.ceil(hot_goods_hours(item)))}h."


def is_listable(item: Any) -> bool:
    """Only rolled, unequipped, single-piece gear goes on the block (and nothing still hot from the black market)."""
    try:
        if hot_goods_hours(item) > 0.0:
            return False
        if bool(getattr(item, "stackable", False)) or bool(getattr(item, "equipped", False)):
            return False
        if int(getattr(item, "quantity", 1) or 1) != 1 or int(getattr(item, "value_copper", 0) or 0) <= 0:
            return False
        return str(getattr(item, "category", "") or "").lower() in _LOT_CATEGORIES
    except (TypeError, ValueError):
        return False


def is_consignable(item: Any) -> bool:
    """True when an `InventoryItem` may be consigned to the Delve Supply Board."""
    try:
        if item is None or hot_goods_hours(item) > 0.0:
            return False
        if bool(getattr(item, "equipped", False)) or not bool(getattr(item, "stackable", False)):
            return False
        if int(getattr(item, "quantity", 0) or 0) < 1 or int(getattr(item, "value_copper", 0) or 0) <= 0:
            return False
        return str(getattr(item, "category", "") or "").lower() in CONSIGNABLE_CATEGORIES
    except (TypeError, ValueError):
        return False


def supply_price_cap(item_or_fair: Any, index: float = 1.0) -> int:
    """Max allowed unit price for consigned supplies (keeps vendor commodities non-flippable)."""
    fair = int(item_or_fair) if isinstance(item_or_fair, (int, float)) else max(1, int(getattr(item_or_fair, "value_copper", 1)))
    # A vendor charges 1.10x fair * index, so a cap that ignored a cheap index would allow buy-and-consign flips.
    return max(1, int(fair * SUPPLY_PRICE_CAP_MULT * min(1.0, float(index))))


@dataclass
class SupplyLot:
    """A player-consigned stack of crafted consumables, ammo, materials, or gems for virtual delve crews."""

    uid: int
    item: dict[str, Any]
    item_id: str
    name: str
    category: str
    subtype: str
    rarity: str
    qty: int
    unit_price: int
    fair_unit: int
    hours_left: int
    sold_qty: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "item": self.item,
            "item_id": self.item_id,
            "name": self.name,
            "category": self.category,
            "subtype": self.subtype,
            "rarity": self.rarity,
            "qty": self.qty,
            "unit_price": self.unit_price,
            "fair_unit": self.fair_unit,
            "hours_left": self.hours_left,
            "sold_qty": self.sold_qty,
        }

    @classmethod
    def from_dict(cls, d: Any) -> SupplyLot | None:
        if not isinstance(d, dict) or not isinstance(d.get("item"), dict):
            return None
        try:
            qty = max(0, int(d["qty"]))
            if qty <= 0:
                return None
            return cls(
                uid=int(d["uid"]),
                item=dict(d["item"]),
                item_id=str(d["item_id"]),
                name=str(d["name"]),
                category=str(d.get("category", "consumable")),
                subtype=str(d.get("subtype", "")),
                rarity=str(d.get("rarity", "common")),
                qty=qty,
                unit_price=max(1, int(d["unit_price"])),
                fair_unit=max(1, int(d.get("fair_unit", d["unit_price"]))),
                hours_left=max(1, int(d["hours_left"])),
                sold_qty=max(0, int(d.get("sold_qty", 0))),
            )
        except (KeyError, TypeError, ValueError):
            return None


@dataclass
class Listing:
    uid: int
    seller: str                       # "player" or the holding patron / explorer id
    item: dict[str, Any]              # serialized `InventoryItem` (the exact piece)
    name: str
    rarity: str
    category: str
    subtype: str
    fair: int                         # the piece's appraisal
    start_bid: int
    buyout: int = 0                   # 0 = no buyout
    hours_left: int = 24
    duration: int = 24
    ceiling: float = 0.0              # hidden: what the room will pay for it right now
    lot_uid: int = 0                  # ledger lot this listing settles into (0 for player listings)
    current_bid: int = 0
    bidder_id: str = ""
    bidder: str = ""
    bids: int = 0
    escrow: int = 0                   # copper the player has locked in this listing's top bid
    held: int = 0                     # copper debited from the explorer holding the top bid
    player_bid: bool = False          # the player has bid here (so a loss is toasted)
    log: list[list[Any]] = field(default_factory=list)   # [[name, amount], ...] newest last

    def min_next_bid(self) -> int:
        return self.start_bid if self.current_bid <= 0 else self.current_bid + min_raise(self.current_bid)

    @property
    def is_player_listing(self) -> bool:
        return self.seller == PLAYER

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid, "seller": self.seller, "item": self.item, "name": self.name, "rarity": self.rarity,
            "category": self.category, "subtype": self.subtype, "fair": self.fair, "start": self.start_bid,
            "buyout": self.buyout, "left": self.hours_left, "dur": self.duration, "ceil": round(self.ceiling, 1),
            "lot": self.lot_uid, "bid": self.current_bid, "bidder_id": self.bidder_id, "bidder": self.bidder,
            "bids": self.bids, "escrow": self.escrow, "held": self.held, "pb": 1 if self.player_bid else 0, "log": self.log[-BID_LOG_KEEP:],
        }

    @staticmethod
    def from_dict(d: Any) -> "Listing | None":
        try:
            if not isinstance(d, dict) or not isinstance(d.get("item"), dict):
                return None
            return Listing(
                uid=int(d["uid"]), seller=str(d.get("seller", ""))[:40], item=dict(d["item"]),
                name=str(d.get("name", "")), rarity=str(d.get("rarity", "common")),
                category=str(d.get("category", "")), subtype=str(d.get("subtype", "")),
                fair=max(1, int(d.get("fair", 1))), start_bid=max(1, int(d.get("start", 1))),
                buyout=max(0, int(d.get("buyout", 0))), hours_left=max(1, int(d.get("left", 1))),
                duration=max(1, int(d.get("dur", 24))), ceiling=max(0.0, float(d.get("ceil", 0.0))),
                lot_uid=max(0, int(d.get("lot", 0))), current_bid=max(0, int(d.get("bid", 0))),
                bidder_id=str(d.get("bidder_id", ""))[:40], bidder=str(d.get("bidder", ""))[:40],
                bids=max(0, int(d.get("bids", 0))), escrow=max(0, int(d.get("escrow", 0))),
                held=max(0, int(d.get("held", 0))),
                player_bid=bool(d.get("pb", 0)),
                log=[[str(r[0])[:40], int(r[1])] for r in (d.get("log") or [])[-BID_LOG_KEEP:]
                     if isinstance(r, (list, tuple)) and len(r) == 2],
            )
        except (KeyError, TypeError, ValueError):
            return None


class AuctionHouse:
    """The single Crownwatch auction house. See the module docstring."""

    def __init__(self, market: Any) -> None:
        self.market = market                                   # owning `ItemMarket`
        self.listings: list[Listing] = []
        self.claims: list[dict[str, Any]] = []                 # {"kind": "item"|"copper", ...} waiting at the desk
        self.events: list[dict[str, Any]] = []
        self._unsold: list[dict[str, Any]] = []                  # closed-unsold NPC lots awaiting `pop_unsold`
        self._robbed: list[dict[str, Any]] = []                  # lots a courier lost on the road (`pop_robbed`)
        self.history: list[dict[str, Any]] = []                # recent closed auctions, newest last
        self.explorer_source: Callable[[], Any] | None = None  # -> `VirtualExplorerSim` (or None)
        self._next_uid: int = 1
        self.watched: set[int] = set()                         # listing uids the player is watching
        self.record_price: int = 0                             # dearest piece the House has sold
        self.chronicle: list[str] = []                         # lines for the realm's Chronicle (drained by emergence)
        self.hours: int = 0                                    # whole in-game hours the house has run
        self.vendor_finds: dict[str, list[str]] = {}           # vendor_id -> catalog ids won for their shelf (max 3)
        self.supply_lots: list[SupplyLot] = []                 # player-consigned stacks bought by virtual delve crews

    # --- queries --------------------------------------------------------------------------------------------
    def lot_uids(self) -> set[int]:
        return {l.lot_uid for l in self.listings if l.lot_uid}

    def open_npc_slots(self) -> int:
        return MAX_NPC_LISTINGS - sum(1 for l in self.listings if not l.is_player_listing)

    def player_listings(self) -> list[Listing]:
        return [l for l in self.listings if l.is_player_listing]

    def get(self, uid: int) -> Listing | None:
        for l in self.listings:
            if l.uid == uid:
                return l
        return None

    def browse(self, text: str = "", category: str = "", sort: str = "ending") -> list[Listing]:
        """Live listings, filtered by name substring / category, sorted by `ending`, `price` or `rarity`."""
        needle = (text or "").strip().lower()
        out = [
            l for l in self.listings
            if (not needle or needle in l.name.lower() or needle in l.subtype.lower())
            and (not category or l.category == category)
        ]
        if sort == "price":
            out.sort(key=lambda l: (l.current_bid or l.start_bid, l.uid))
        elif sort == "rarity":
            out.sort(key=lambda l: (-_RARITY_ORDER.get(l.rarity, 0), l.hours_left, l.uid))
        else:
            out.sort(key=lambda l: (l.hours_left, l.uid))
        return out

    def player_bids(self) -> list[Listing]:
        return [l for l in self.listings if l.player_bid and not l.is_player_listing]

    def pending_claims(self) -> int:
        return len(self.claims)

    def get_supply(self, uid: int) -> SupplyLot | None:
        for s in self.supply_lots:
            if s.uid == uid:
                return s
        return None

    def consign_supply(self, item: Any, qty: int, unit_price: int, hours: int = 48) -> tuple[SupplyLot | None, str]:
        """Consign a stackable supply (`dish`, `alchemy_potion`, `forgecraft`, `ammo`, etc.) for delve crews."""
        if hot_goods_hours(item) > 0.0:
            return None, _hot_message(item)
        if not is_consignable(item):
            return None, "Only unequipped stackable consumables, ammo, materials, or gems can be consigned."
        if len(self.supply_lots) >= MAX_SUPPLY_LOTS:
            return None, f"You already have {MAX_SUPPLY_LOTS} supply lots on the board."
        qty = max(1, min(int(qty), int(getattr(item, "quantity", 1))))
        if hours not in DURATIONS:
            return None, "Choose a 12, 24 or 48 hour consignment."
        fair = max(1, int(getattr(item, "value_copper", 1)))
        cap = supply_price_cap(fair, self.market.price_multiplier_for_item(item))
        unit_price = max(1, min(int(unit_price), cap))
        item_dict = item.to_dict()
        item_dict["quantity"] = qty
        uid = self._next_uid
        self._next_uid += 1
        lot = SupplyLot(
            uid=uid,
            item=item_dict,
            item_id=str(item.item_id),
            name=str(item.name),
            category=str(getattr(item, "category", "consumable")),
            subtype=str(getattr(item, "subtype", "")),
            rarity=str(getattr(item, "rarity", "common")),
            qty=qty,
            unit_price=unit_price,
            fair_unit=fair,
            hours_left=int(hours),
        )
        self.supply_lots.append(lot)
        return lot, f"Consigned {qty}x {lot.name} at {unit_price}c each for {hours}h."

    def cancel_supply(self, uid: int) -> tuple[bool, str]:
        """Withdraw an active supply consignment and return unsold units via `claims`."""
        lot = self.get_supply(uid)
        if lot is None:
            return False, "That supply lot is no longer on the board."
        self.supply_lots.remove(lot)
        if lot.qty > 0:
            rem = dict(lot.item)
            rem["quantity"] = lot.qty
            self._claim_item(rem, f"Withdrawn: {lot.qty}x {lot.name}")
        return True, f"Withdrew {lot.qty}x {lot.name}."

    def purchase_delve_supplies(
        self,
        crew: list[Any],
        dungeon_spec: Any,
        rng: random.Random,
    ) -> tuple[int, float, list[str]]:
        """Let an off-screen delving crew buy player-consigned supplies before descending.

        Returns `(units_bought, survival_bonus, item_names)`. Proceeds land in `claims` after `SUPPLY_SALE_CUT`.
        """
        if not self.supply_lots:
            return 0, 0.0, []
        tier = max(1, int(getattr(dungeon_spec, "tier", 1)))
        dname = str(getattr(dungeon_spec, "name", "the dungeon"))
        leader = str(getattr(crew[0], "handle", "Delvers")) if crew else "Delvers"
        budget_units = min(4, max(1, len(crew) + 1))
        scored: list[tuple[float, SupplyLot]] = []
        for lot in self.supply_lots:
            if lot.qty <= 0:
                continue
            fair_cap = supply_price_cap(lot.fair_unit)
            if lot.unit_price > fair_cap:
                continue
            pref = 1.0 if lot.category in ("consumable", "ammo") else 0.45
            if lot.subtype in ("alchemy_potion", "forgecraft", "dish"):
                pref += 0.35
            ratio = lot.unit_price / max(1.0, float(lot.fair_unit))
            score = pref * (1.25 - 0.35 * ratio) + 0.05 * tier + rng.random() * 0.25
            scored.append((score, lot))
        scored.sort(key=lambda kv: -kv[0])

        total_bought = 0
        bought_names: list[str] = []
        for _, lot in scored:
            if total_bought >= budget_units:
                break
            want = min(lot.qty, max(1, budget_units - total_bought))
            if lot.category == "ammo":
                want = min(lot.qty, max(1, min(10, lot.qty)))
            gross = want * lot.unit_price
            if crew and hasattr(crew[0], "purse_copper"):
                purse = int(getattr(crew[0], "purse_copper", 0))
                savings = int(getattr(crew[0], "savings_copper", 0))
                want = min(want, (purse + savings) // lot.unit_price)
                if want <= 0:
                    continue                                  # the leader cannot cover even one
                gross = want * lot.unit_price
                crew[0].purse_copper = max(0, purse - gross)   # pocket coin first, then savings
                if gross > purse:
                    crew[0].savings_copper = savings - (gross - purse)
            cut = int(gross * SUPPLY_SALE_CUT)
            net = max(1, gross - cut)
            lot.qty -= want
            lot.sold_qty += want
            total_bought += 1 if lot.category == "ammo" else want
            bought_names.append(lot.name)
            self._claim_copper(net, f"Delve supply sold: {want}x {lot.name} to {leader} ({dname})")
            self.events.append({
                "kind": "sold",
                "name": f"{want}x {lot.name}",
                "price": gross,
                "net": net,
                "to": leader,
            })
            self.history.append({
                "name": f"{want}x {lot.name}",
                "rarity": lot.rarity,
                "price": net,
                "to": leader,
                "mine": True,
            })
            if len(self.history) > HISTORY_KEEP:
                del self.history[:-HISTORY_KEEP]
            if lot.qty <= 0 and lot in self.supply_lots:
                self.supply_lots.remove(lot)

        survival_bonus = min(0.14, 0.04 * total_bought)
        return total_bought, survival_bonus, bought_names

    def toggle_watch(self, uid: int) -> bool:
        """Watch / unwatch a listing; True when it is now watched."""
        if self.get(uid) is None:
            self.watched.discard(uid)
            return False
        if uid in self.watched:
            self.watched.discard(uid)
            return False
        self.watched.add(uid)
        return True

    def watching(self) -> list[Listing]:
        return sorted((l for l in self.listings if l.uid in self.watched and not l.is_player_listing),
                      key=lambda l: (l.hours_left, l.uid))

    def pop_chronicle(self) -> list[str]:
        out, self.chronicle = self.chronicle, []
        return out

    def pop_events(self) -> list[dict[str, Any]]:
        ev, self.events = self.events, []
        return ev

    def remark(self, rng: Any) -> str | None:
        """A line from the auctioneer about the block (names a lot or the hour's mood; never exact numbers)."""
        if not self.listings:
            return "The block is bare this hour. Bring me something worth a gavel, friend."
        soon = min(self.listings, key=lambda l: (l.hours_left, l.uid))
        hot = max(self.listings, key=lambda l: (l.bids, l.uid))
        choices = [
            f"The {soon.name} closes in {soon.hours_left} hour{'s' if soon.hours_left != 1 else ''}; last chance to bid!",
            f"There are {len(self.listings)} lots on the block today.",
        ]
        if hot.bids >= 3:
            choices.append(f"Bidders are fighting over the {hot.name}; {hot.bids} bids and counting.")
        dear = max(self.listings, key=lambda l: (_RARITY_ORDER.get(l.rarity, 0), l.fair, l.uid))
        if _RARITY_ORDER.get(dear.rarity, 0) >= CHRONICLE_MIN_RANK:
            choices.append(f"Mind the {dear.name} on the block today. Collectors have been asking after it.")
        sales = [h for h in self.history if h.get("price")]
        if sales:
            last = sales[-1]
            choices.append(f"The {last['name']} went to {last['to']} not long ago. A fine sale.")
        if self.record_price:
            from core.currency import format_copper

            choices.append(f"The House record stands at {format_copper(self.record_price)}. Think you can beat it?")
        if self.claims:
            choices.append("You have winnings waiting at my desk, mind. Collect them whenever you like.")
        return rng.choice(choices)

    # --- explorers ------------------------------------------------------------------------------------------
    def _explorer(self, handle: str) -> Any:
        """The live explorer behind `handle` (None for patrons, vendors, the player or when no sim is bound)."""
        sim = self.explorer_source() if self.explorer_source is not None else None
        for e in getattr(sim, "explorers", None) or ():
            if e.handle == handle:
                return e
        return None

    def pay_explorer(self, handle: str, amount: int) -> None:
        """Credit sale proceeds or a refund to an explorer's savings (no-op for anyone else)."""
        ex = self._explorer(handle)
        if ex is not None:
            ex.savings_copper += max(0, int(amount))

    def _release_held(self, L: Listing) -> None:
        """Return the top bidder's debited coin (they were outbid, or the lot was withdrawn)."""
        if L.held:
            self.pay_explorer(L.bidder_id, L.held)
            L.held = 0

    def _explorer_pool(self) -> list[tuple[str, int]]:
        sim = self.explorer_source() if self.explorer_source is not None else None
        exs = getattr(sim, "explorers", None) if sim is not None else None
        if exs:
            return [(str(e.handle), int(getattr(e, "savings_copper", 0))) for e in exs]
        try:
            from core.explorer_roster import WANDERER_HANDLES

            return [(h, FALLBACK_EXPLORER_PURSE * (1 + _crc(h) % 5)) for h in WANDERER_HANDLES]
        except Exception:  # pragma: no cover
            return []

    def _pick_bidder(self, L: Listing, need: int, rng: random.Random) -> tuple[str, str, float] | None:
        patrons = [p for p in PATRONS if p.patron_id != L.seller and p.wealth >= need]
        # The current top explorer may raise: the coin already locked here counts toward their new bid.
        funds = ((h, p + (L.held if h == L.bidder_id else 0)) for h, p in self._explorer_pool())
        pool = [(h, p) for h, p in funds if h != L.seller and p * EXPLORER_PURSE_SHARE >= need]
        if not patrons and not pool:
            return None
        if patrons and (not pool or rng.random() < 0.4):
            w = [3.0 if (not p.taste or L.category in p.taste) else 1.0 for p in patrons]
            p = rng.choices(patrons, w)[0]
            return p.patron_id, p.name, float(p.wealth)
        h, purse = rng.choice(pool)
        return h, h, purse * EXPLORER_PURSE_SHARE

    # --- listing creation -----------------------------------------------------------------------------------
    def list_lot(self, lot: Any, rng: random.Random) -> bool:
        """Put a ledger lot on the block (re-appraised from a fresh roll of its kind). False if it cannot."""
        try:
            from assets.items.catalog import make_inventory_item

            inv = make_inventory_item(
                lot.item_id, rng=random.Random(_crc(f"ah-lot:{lot.uid}:{self.market.total_trades}:{self.hours}"))
            )
        except Exception:
            return False
        if not is_listable(inv):
            return False
        akeys, tags, fair, q = self.market.lot_fields(inv)
        lot.fair, lot.affix_keys, lot.tags, lot.quality = fair, akeys, tags, q
        from core.item_market import mod_count

        lot.mods = mod_count(inv)
        lot.value = _clamp(lot.value, fair * LOT_MIN_MULT, fair * LOT_MAX_MULT)
        value = lot.value
        buyout = int(round(value * NPC_BUYOUT_FRAC)) if rng.random() < NPC_BUYOUT_CHANCE else 0
        hours = rng.choice(DURATIONS)
        seller = self._explorer(lot.holder)
        if seller is not None:                    # an explorer pays the listing fee like the player does
            fee = deposit_for(fair, hours)
            if seller.savings_copper < fee:
                return False
            seller.savings_copper -= fee
        self.listings.append(Listing(
            uid=self._take_uid(), seller=lot.holder, item=inv.to_dict(), name=lot.name, rarity=lot.rarity,
            category=lot.category, subtype=lot.subtype, fair=fair,
            start_bid=max(1, int(round(max(value * NPC_START_FRAC, fair * NPC_START_FLOOR_FAIR)))), buyout=buyout,
            hours_left=hours, duration=hours, ceiling=value, lot_uid=lot.uid,
        ))
        return True

    def _maybe_list_familiar(self) -> None:
        """Now and then a patron parts with a drop-only familiar: the only way to buy one anywhere.

        Not a ledger lot (`lot_uid=0`), so it can never be lost in a dungeon, robbed, fenced or shelved by a vendor.
        """
        for item_id, charm in DROP_ONLY_PET_CATALOG.items():
            if any(str(l.item.get("item_id", "")) == item_id for l in self.listings):
                continue
            seed = _crc(f"ah-familiar:{item_id}:{self.hours}:{self.market.total_trades}:{self._next_uid}")
            if seed % FAMILIAR_LIST_ODDS:
                continue
            rng = random.Random(seed)
            inv = charm.to_inventory_item()
            fair = int(inv.value_copper)
            hours = DURATIONS[-1]
            self.listings.append(Listing(
                uid=self._take_uid(), seller=rng.choice(PATRONS).patron_id, item=inv.to_dict(), name=inv.name,
                rarity=str(inv.rarity), category=inv.category, subtype=inv.subtype, fair=fair,
                start_bid=int(fair * FAMILIAR_START_FRAC), buyout=int(fair * FAMILIAR_BUYOUT_FRAC),
                hours_left=hours, duration=hours, ceiling=fair * rng.uniform(0.9, 1.3),
            ))

    def _take_uid(self) -> int:
        uid = self._next_uid
        self._next_uid += 1
        return uid

    def list_item(self, item: Any, start_bid: int, buyout: int, hours: int) -> tuple[Listing | None, str, int]:
        """Validate and create a player listing. Returns `(listing, message, deposit)`; the caller charges the
        deposit and removes the item from the pack only when `listing` is not None."""
        if hot_goods_hours(item) > 0.0:
            return None, _hot_message(item), 0
        if not is_listable(item):
            return None, "That cannot be sold at auction.", 0
        if len(self.player_listings()) >= MAX_PLAYER_LISTINGS:
            return None, f"You may have only {MAX_PLAYER_LISTINGS} auctions at once.", 0
        hours = int(hours) if int(hours) in DURATIONS else DURATIONS[1]
        start_bid, buyout = max(1, int(start_bid)), max(0, int(buyout))
        if buyout and buyout <= start_bid:
            return None, "The buyout must be above the starting bid.", 0
        fair = max(1, int(getattr(item, "value_copper", 1)))
        ceiling = fair * self.market.price_multiplier_for_item(item)
        L = Listing(
            uid=self._take_uid(), seller=PLAYER, item=item.to_dict(), name=str(item.name), rarity=_rarity_id(item),
            category=str(item.category).lower(), subtype=str(getattr(item, "subtype", "") or "").lower(),
            fair=fair, start_bid=start_bid, buyout=buyout, hours_left=hours, duration=hours, ceiling=ceiling,
        )
        L.item["equipped"] = False
        self.listings.append(L)
        return L, "Listed.", deposit_for(fair, hours)

    # --- player actions -------------------------------------------------------------------------------------
    def bid_limit(self, L: Listing, wallet: int) -> int:
        """The most the player can bid on `L`: coin in hand plus what is already locked in their top bid."""
        return max(0, int(wallet)) + (L.escrow if L.bidder_id == PLAYER else 0)

    def place_bid(self, uid: int, amount: int, wallet: int) -> tuple[bool, str, int]:
        """Bid `amount` copper. Returns `(ok, message, copper_to_charge)`."""
        L = self.get(uid)
        if L is None:
            return False, "That auction has ended.", 0
        if L.is_player_listing:
            return False, "You cannot bid on your own auction.", 0
        amount = int(amount)
        if L.buyout and amount >= L.buyout:
            return self.buyout(uid, wallet)
        if L.bidder_id == PLAYER:
            if amount <= L.current_bid:
                return False, "You already hold the top bid; raise it.", 0
        elif amount < L.min_next_bid():
            return False, f"The minimum bid is {L.min_next_bid()} copper.", 0
        held = L.escrow if L.bidder_id == PLAYER else 0
        delta = amount - held
        if amount > self.bid_limit(L, wallet):
            return False, "You cannot afford that bid.", 0
        self._release_held(L)
        L.current_bid, L.bidder_id, L.bidder, L.escrow = amount, PLAYER, "You", amount
        L.bids += 1
        L.player_bid = True
        L.log = (L.log + [["You", amount]])[-BID_LOG_KEEP:]
        return True, "Bid placed.", delta

    def buyout(self, uid: int, wallet: int) -> tuple[bool, str, int]:
        L = self.get(uid)
        if L is None:
            return False, "That auction has ended.", 0
        if L.is_player_listing:
            return False, "You cannot buy your own auction.", 0
        if L.buyout <= 0:
            return False, "This auction has no buyout.", 0
        held = L.escrow if L.bidder_id == PLAYER else 0
        delta = L.buyout - held
        if delta > int(wallet):
            return False, "You cannot afford the buyout.", 0
        L.player_bid = True
        self._release_held(L)
        L.current_bid, L.bidder_id, L.bidder, L.escrow = L.buyout, PLAYER, "You", L.buyout
        self._close(L)
        return True, "Bought.", delta

    def cancel(self, uid: int) -> tuple[bool, str]:
        """Withdraw one of the player's auctions while it has no bids (the deposit is forfeit)."""
        L = self.get(uid)
        if L is None or not L.is_player_listing:
            return False, "No such auction."
        if L.bids > 0:
            return False, "You cannot cancel an auction that has bids."
        self.listings.remove(L)
        self._claim_item(L.item, f"{L.name} (withdrawn)")
        return True, "Withdrawn; the deposit is forfeit."

    # --- claims ---------------------------------------------------------------------------------------------
    CLAIM_KEEP: int = 64

    def _compact_claims(self) -> None:
        """Keep `self.claims` bounded to `CLAIM_KEEP` entries without losing player wealth.

        Only triggers when uncollected claims exceed `CLAIM_KEEP`: folds all pending copper
        claims into one summary entry and liquidates oldest overflow item claims (at vendor
        floor 35% of `value_copper`) into that copper entry so `save.json` cannot grow without bound.
        """
        if len(self.claims) <= self.CLAIM_KEEP:
            return
        total_copper = 0
        items: list[dict[str, Any]] = []
        for c in self.claims:
            if not isinstance(c, dict):
                continue
            if c.get("kind") == "copper":
                total_copper += max(0, int(c.get("amount", 0) or 0))
            elif c.get("kind") == "item" and isinstance(c.get("item"), dict):
                items.append(c)
        max_items = self.CLAIM_KEEP - 1
        if len(items) > max_items:
            overflow = items[:-max_items]
            items = items[-max_items:]
            for oc in overflow:
                raw_val = int(oc["item"].get("value_copper", 0) or 0)
                total_copper += max(1, int(round(raw_val * 0.35)))
        compacted: list[dict[str, Any]] = list(items)
        if total_copper > 0:
            compacted.append({"kind": "copper", "amount": total_copper, "label": "Consolidated desk proceeds & refunds"})
        self.claims = compacted

    def _claim_item(self, item: dict[str, Any], label: str) -> None:
        self.claims.append({"kind": "item", "item": item, "label": label})
        if len(self.claims) > self.CLAIM_KEEP:
            self._compact_claims()

    def _claim_copper(self, amount: int, label: str) -> None:
        if amount > 0:
            self.claims.append({"kind": "copper", "amount": int(amount), "label": label})
            if len(self.claims) > self.CLAIM_KEEP:
                self._compact_claims()

    def collect(self, add_item: Callable[[Any], bool]) -> tuple[int, list[str]]:
        """Hand over everything owed. `add_item(InventoryItem) -> bool` places a piece in the pack; claims it
        cannot place stay. Returns `(copper_total, [item names collected])`."""
        from core.inventory import InventoryItem

        copper, names, keep = 0, [], []
        for c in self.claims:
            if c.get("kind") == "copper":
                copper += int(c.get("amount", 0))
                continue
            try:
                inv = InventoryItem.from_dict(c["item"])
            except (KeyError, TypeError, ValueError):
                continue                                  # a corrupt claim is dropped, never a crash
            if add_item(inv):
                names.append(inv.name)
            else:
                keep.append(c)
        self.claims = keep
        return copper, names

    # --- simulation -----------------------------------------------------------------------------------------
    def step_hour(self) -> None:
        self.hours += 1
        for L in list(self.listings):
            if L not in self.listings:
                continue
            lot = self._lot_of(L)
            if L.lot_uid and (lot is None or lot.lost_in):
                self.listings.remove(L)                    # the lot vanished (trimmed) or was lost in a dungeon
                if L.bidder_id == PLAYER:                  # never keep the player's locked bid
                    self._claim_copper(L.escrow, f"Refund: {L.name} was withdrawn")
                self._release_held(L)
                continue
            rng = random.Random(_crc(f"ah:{L.uid}:{L.hours_left}:{self.hours}"))
            sniping = L.hours_left <= SNIPE_HOURS
            if rng.random() < (SNIPE_CHANCE if sniping else BID_CHANCE):
                if self._npc_bid(L, rng):
                    continue                               # snapped up at its buyout: already closed
            L.hours_left -= 1
            if L.hours_left == SNIPE_HOURS and L.uid in self.watched:
                self.events.append({"kind": "watching", "name": L.name, "hours": L.hours_left})
            if L.hours_left <= 0:
                self._close(L)
        for s in list(self.supply_lots):
            s.hours_left -= 1
            if s.hours_left <= 0:
                self.supply_lots.remove(s)
                if s.qty > 0:
                    rem = dict(s.item)
                    rem["quantity"] = s.qty
                    self._claim_item(rem, f"Expired consignment: {s.qty}x {s.name}")
                    self.events.append({"kind": "expired", "name": f"{s.qty}x {s.name}"})
        self._maybe_list_familiar()

    def _lot_of(self, L: Listing) -> Any:
        if not L.lot_uid:
            return None
        for lot in self.market.lots:
            if lot.uid == L.lot_uid:
                return lot
        return None

    def _npc_bid(self, L: Listing, rng: random.Random) -> bool:
        """One bidder looks in. True when the listing closed on a buyout."""
        need = L.min_next_bid()
        picked = self._pick_bidder(L, need, rng)
        if picked is None:
            return False
        who_id, who_name, cap = picked
        ceiling = min(L.ceiling * min(rng.lognormvariate(0.0, 0.10), BIDDER_CEILING_CAP), cap)
        if ceiling < need:
            return False
        if L.buyout and ceiling >= L.buyout and rng.random() < BUYOUT_SNAP_CHANCE:
            self._take_top(L, who_id, who_name, L.buyout)
            self._close(L)
            return True
        amount = max(need, int(min(ceiling, need * (1.0 + rng.uniform(0.0, 0.06)))))
        if L.buyout and amount >= L.buyout:
            self._take_top(L, who_id, who_name, L.buyout)
            self._close(L)
            return True
        self._take_top(L, who_id, who_name, amount)
        return False

    def _take_top(self, L: Listing, who_id: str, who_name: str, amount: int) -> None:
        if L.bidder_id == PLAYER:                          # the player is outbid: their escrow comes back
            self._claim_copper(L.escrow, f"Refund: outbid on {L.name}")
            self.events.append({"kind": "outbid", "name": L.name, "price": int(amount), "by": who_name})
            L.escrow = 0
        self._release_held(L)
        buyer = self._explorer(who_id)
        if buyer is not None:
            L.held = min(int(amount), buyer.savings_copper)
            buyer.savings_copper -= L.held
        L.current_bid, L.bidder_id, L.bidder = int(amount), who_id, who_name
        L.bids += 1
        L.log = (L.log + [[who_name, int(amount)]])[-BID_LOG_KEEP:]
        del self.events[:-EVENT_KEEP]

    # --- settlement -----------------------------------------------------------------------------------------
    def _close(self, L: Listing) -> None:
        if L in self.listings:
            self.listings.remove(L)
        self.watched.discard(L.uid)
        sold = L.current_bid > 0 and bool(L.bidder_id)
        price = int(L.current_bid)
        lot = self._lot_of(L)
        L.held = 0                                         # the winner's coin is now spent
        if sold:
            if not L.is_player_listing:                    # an explorer seller is paid, less the House cut
                self.pay_explorer(L.seller, price - int(round(price * SALE_CUT)))
            if L.bidder_id == PLAYER:
                self._claim_item(L.item, L.name)
                self.events.append({"kind": "won", "name": L.name, "price": price})
                if lot is not None:                       # the piece leaves the ledger for the player's pack
                    self.market.lots.remove(lot)
                    self.market.kind_heat[lot.item_id] = _clamp(self.market.kind_heat.get(lot.item_id, 1.0) + 0.03, 0.70, 1.65)
                    self.market.total_trades += 1
            else:
                if lot is not None:
                    self.market.record_sale(lot, L.bidder_id, float(price))
                    self._maybe_rob_courier(L, lot)
                if L.is_player_listing:
                    net = price - int(round(price * SALE_CUT))
                    self._claim_copper(net, f"Sold: {L.name}")
                    self.events.append({"kind": "sold", "name": L.name, "price": price, "net": net, "to": L.bidder})
                    self._adopt_player_sale(L)
                if L.player_bid:
                    self.events.append({"kind": "lost", "name": L.name, "price": price, "to": L.bidder})
        else:
            if L.is_player_listing:
                self._claim_item(L.item, f"{L.name} (unsold)")
                self.events.append({"kind": "expired", "name": L.name})
            elif lot is not None:
                lot.buzz = max(-0.3, lot.buzz - 0.03)     # nobody wanted it at the asking price
            if (not L.is_player_listing and isinstance(L.item, dict)
                    and L.item.get("item_id") not in DROP_ONLY_PET_CATALOG):    # never reaches the Fence
                self._unsold.append({"uid": L.uid, "lot_uid": lot.uid if lot is not None else None, "name": L.name,
                                     "rarity": L.rarity, "item": dict(L.item)})
                del self._unsold[:-4]
        if sold:
            self._chronicle_sale(L, price)
            self._vendor_consign(L)
        self.history.append({
            "name": L.name, "rarity": L.rarity, "price": price if sold else 0, "to": L.bidder if sold else "",
            "mine": L.is_player_listing,
        })
        del self.history[:-HISTORY_KEEP]
        del self.events[:-EVENT_KEEP]

    def _maybe_rob_courier(self, L: Listing, lot: Any) -> None:
        """Rarely, the buyer's courier is robbed on the road (deterministic `crc32`; one piece in flight at a time)."""
        if L.is_player_listing or self._robbed or not isinstance(L.item, dict) or str(L.rarity).lower() == "sacred":
            return
        if zlib.crc32(f"courier|{L.uid}".encode("utf-8")) % 1000 >= COURIER_ROBBERY_PERMILLE:
            return
        self._robbed.append({"uid": L.uid, "lot_uid": lot.uid, "name": L.name, "rarity": L.rarity,
                             "buyer": L.bidder, "item": dict(L.item)})

    def pop_robbed(self) -> list[dict[str, Any]]:
        """Pieces whose courier was robbed since the last call (the Greenwood Fence takes them; never saved)."""
        out, self._robbed = self._robbed, []
        return out

    def pop_unsold(self) -> list[dict[str, Any]]:
        """NPC lots that closed unsold since the last call (the Greenwood Fence may pick them up; never saved)."""
        out, self._unsold = self._unsold, []
        return out

    def _vendor_consign(self, L: Listing) -> None:
        """A specialty vendor who wins a lot puts the piece on their shelf as a one-off (see `assets/npcs/vendors.py`)."""
        try:
            from assets.npcs.vendors import VENDOR_PROFILES, vendor_item_ids
        except ImportError:  # pragma: no cover
            return
        vid = str(L.bidder_id or "")
        prof = VENDOR_PROFILES.get(vid)
        iid = str((L.item or {}).get("item_id", "")) if isinstance(L.item, dict) else ""
        if prof is None or not iid or iid in vendor_item_ids(prof) or iid in DROP_ONLY_PET_CATALOG:
            return
        finds = self.vendor_finds.setdefault(vid, [])
        if iid not in finds:
            finds.append(iid)
        del finds[:-3]

    def vendor_sold(self, vendor_id: str, item_id: str) -> None:
        """The player bought a consigned piece off a vendor's shelf: it is no longer there."""
        finds = self.vendor_finds.get(vendor_id)
        if finds and item_id in finds:
            finds.remove(item_id)

    def _chronicle_sale(self, L: Listing, price: int) -> None:
        """Renowned+ sales, and any new House record, earn a line in the realm's Chronicle."""
        from core.currency import format_copper

        who = "You" if L.bidder_id == PLAYER else str(L.bidder)
        record = price > self.record_price and price >= 500
        if record:
            self.record_price = price
        if not (record or _RARITY_ORDER.get(L.rarity, 0) >= CHRONICLE_MIN_RANK):
            return
        verb = "claimed"
        who_txt = "the player" if who == "You" else who
        seller = " from the player" if L.is_player_listing else ""
        if str(L.bidder_id or "") in _vendor_ids():
            seller += " for their shelves"
        line = (f"A new House record at the Crownwatch auction: {who_txt} {verb} the {L.name}{seller} for {format_copper(price)}."
                if record else f"At the Crownwatch auction, {who_txt} {verb} the {L.name}{seller} for {format_copper(price)}.")
        self.chronicle.append(line)
        del self.chronicle[:-CHRONICLE_KEEP]

    def _adopt_player_sale(self, L: Listing) -> None:
        """A piece the player sold at auction pushes its kind down and may join the ledger under its buyer."""
        try:
            from core.inventory import InventoryItem

            inv = InventoryItem.from_dict(L.item)
        except (KeyError, TypeError, ValueError):
            return
        holder = L.bidder_id if L.bidder_id in _PATRON_BY_ID else None
        self.market.note_player_trade(inv, 1, sold_by_player=True, holder=holder)

    # --- persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        if len(self.claims) > self.CLAIM_KEEP:
            self._compact_claims()
        return {
            "listings": [l.to_dict() for l in self.listings],
            "claims": self.claims,
            "events": self.events[-EVENT_KEEP:],
            "history": self.history[-HISTORY_KEEP:],
            "next_uid": self._next_uid,
            "record_price": self.record_price,
            "watched": sorted(self.watched),
            "chronicle": self.chronicle[-CHRONICLE_KEEP:],
            "hours": self.hours,
            "vendor_finds": {k: list(v)[-3:] for k, v in self.vendor_finds.items() if v},
            "supply_lots": [s.to_dict() for s in self.supply_lots],
        }

    def load_dict(self, data: Any) -> None:
        self.watched = set()
        self.listings, self.claims, self.events, self.history = [], [], [], []
        if not isinstance(data, dict):
            return
        try:
            rows = [Listing.from_dict(r) for r in (data.get("listings") or [])[: MAX_NPC_LISTINGS + MAX_PLAYER_LISTINGS + 4]]
            self.listings = [l for l in rows if l is not None]
            self.claims = [dict(c) for c in (data.get("claims") or []) if isinstance(c, dict) and c.get("kind") in ("item", "copper")]
            if len(self.claims) > self.CLAIM_KEEP:
                self._compact_claims()
            self.events = [dict(e) for e in (data.get("events") or []) if isinstance(e, dict)][-EVENT_KEEP:]
            self.history = [dict(h) for h in (data.get("history") or []) if isinstance(h, dict)][-HISTORY_KEEP:]
            self.hours = max(0, int(data.get("hours", 0)))
            self.record_price = max(0, int(data.get("record_price", 0)))
            live = {l.uid for l in self.listings}
            self.watched = {int(u) for u in (data.get("watched") or []) if int(u) in live}
            self.chronicle = [str(c)[:200] for c in (data.get("chronicle") or [])][-CHRONICLE_KEEP:]
            self._next_uid = max([int(data.get("next_uid", 1))] + [l.uid + 1 for l in self.listings])
            vf = data.get("vendor_finds") or {}
            self.vendor_finds = {str(k): [str(i) for i in v][-3:] for k, v in vf.items() if isinstance(v, list)} if isinstance(vf, dict) else {}
            s_rows = [SupplyLot.from_dict(r) for r in (data.get("supply_lots") or [])[: MAX_SUPPLY_LOTS + 4]]
            self.supply_lots = [s for s in s_rows if s is not None]
            if self.supply_lots:
                self._next_uid = max(self._next_uid, max(s.uid + 1 for s in self.supply_lots))
        except (TypeError, ValueError, AttributeError):
            self.listings, self.claims, self.events, self.history, self.supply_lots = [], [], [], [], []
