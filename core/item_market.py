"""Item-level economy: drifting item prices, virtual collector trades and the realm's Most Valuable Treasures.

`core/market.py` prices whole *goods* (arms, armor, charms...). This module prices individual *items* on top of it:
the same stat-mod count, roll quality and item identity that make one sword worth more than another also make the
market pay more or less for them as tastes shift. Zero GPU / entity cost, hourly tick, a few hundred floats.

Three layers, all virtual (nothing is rendered, logged or toasted):

1. **Tastes** (`ItemMarket.item_factor`): the live multiplier any item gets on top of its fair value and its good's
   index. It is the product of
     * `kind_heat[item_id]` / `family_heat[subtype]` - this exact piece / this weapon family is in vogue or a drag;
     * `mod_appetite` - how much collectors currently pay *per magic mod* (affix, elemental edge, spell charge);
     * `roll_appetite` - how much they pay for top stat rolls (and dock for weak ones);
     * `affix_heat[stat]` - fashions for a specific affix (Fire Resistance is hot this winter, Coin Find is a fad...).
   Heats mean-revert hourly toward a seasonal baseline, so they drift instead of jumping. Rare *fads* (24-72 h)
   push one taste far from baseline. `main.py` multiplies this into the vendor price index, so the player's own
   gear is bought and sold at it, and the player's trades push back (selling floods a kind, buying thins it).

2. **Virtual trades** (`ItemMarket._trade`): ~1 per in-game hour, a roster of named patrons (merchants, the
   garrison, the Royal Treasury...) bids on one of ~60 virtual *lots* (rolled gear pieces that exist only in the
   ledger). A bid is the lot's fair value times the current taste, the lot's *buzz* (momentum from its last sales)
   and noise, capped by the patron's estate. Each completed sale moves the lot's market value toward the bid, hands
   it to the buyer, heats the item's kind/family/affixes when the bid beat the old price, and feeds buzz back into
   the lot - so a piece can *bubble* up the ledger and later cool off. Values are bounded to `LOT_MIN_MULT`..
   `LOT_MAX_MULT` x fair and by what any patron can afford, so nothing runs away.

3. **The Treasure Ledger** (`top_lots`): the 20 most valuable lots, read in the Crownwatch Library (Chronicle book,
   "Treasures" tab). Renowned/Sacred pieces the player sells to a vendor are *adopted* as lots, so a sword you sold
   can resurface in the ledger under a patron's name. Librarians and Faire merchants mention it in passing
   (`remark`), never as an announcement.

Persisted by `EmergenceManager` under `"item_market"`. Old saves simply seed a fresh ledger on the first tick.
"""
from __future__ import annotations

from core.inventory import modernize_resist_text
import math
import random
from dataclasses import dataclass
from typing import Any
from core.diagnostics import note_swallowed

# --- Bounds ------------------------------------------------------------------------------------------------
ITEM_FACTOR_MIN = 0.55           # the taste multiplier never takes more than ~45% off ...
ITEM_FACTOR_MAX = 2.6            # ... or more than 2.6x on (the good's own index is applied separately)
LOT_MIN_MULT = 0.55              # a lot's market value stays within these multiples of its fair appraisal
LOT_MAX_MULT = 4.0
HEAT_MIN, HEAT_MAX = 0.70, 1.65
FAMILY_MIN, FAMILY_MAX = 0.82, 1.35
AFFIX_MIN, AFFIX_MAX = 0.80, 1.55
MOD_APPETITE_RANGE = (-0.12, 0.42)
ROLL_APPETITE_RANGE = (-0.10, 0.40)
BASE_MOD_APPETITE = 0.0
BASE_ROLL_APPETITE = 0.0

# --- Pace --------------------------------------------------------------------------------------------------
LOT_POOL = 60                    # virtual pieces in circulation (adopted player pieces included)
TOP_N = 20
TRADES_PER_HOUR = 1.1
MAX_STEPS_PER_TICK = 72
HEAT_REVERT = 0.03               # fraction of the gap to baseline closed per in-game hour
APPETITE_REVERT = 0.035
LOT_REVERT = 0.012               # an unsold lot follows its fundamentals this fast per hour
BUZZ_DECAY = 0.965
BIDDING_WAR_CHANCE = 0.04       # a sale may turn into a bidding war that sparks a bubble
RESERVE = 0.88                   # a seller refuses bids below this fraction of the lot's current value
TREND_HOURS = 24.0               # `trend` compares the value against the ledger one in-game day ago
AUCTION_LIST_SHARE = 0.65        # share of hourly collector trades that go through the Crownwatch auction block

AFFIX_KEYS: tuple[str, ...] = (
    "strength", "dexterity", "magic", "vitality",
    "fire_ward", "water_ward", "shadow_ward", "coin_find", "charge_refresh", "charges",
)
AFFIX_LABEL: dict[str, str] = {
    "strength": "Strength", "dexterity": "Dexterity", "magic": "Magic", "vitality": "Vitality",
    "fire_ward": "Fire Resistance", "water_ward": "Water Resistance", "shadow_ward": "Shadow Resistance",
    "coin_find": "Coin Find", "charge_refresh": "Charge Refresh", "charges": "spell charges",
}
# Season -> affix whose fashion rises (winter wants fire, summer wants water, autumn wants shadow, spring renewal).
SEASON_AFFIX: dict[str, str] = {
    "winter": "fire_ward", "summer": "water_ward", "autumn": "shadow_ward", "spring": "charge_refresh",
}
SEASON_AFFIX_BONUS = 0.10

# Lots seeded per rarity (sums to `LOT_POOL`): the realm holds a few sacred pieces, a fair spread of renowned
# ones and plenty of lesser magic gear that only reaches the ledger's top on a bubble.
_RARITY_QUOTA: dict[str, int] = {"sacred": 12, "renowned": 26, "magic": 22}
_LOT_CATEGORIES = ("weapon", "armor", "shield", "trinket")
_RARITY_ORDER = {"common": 0, "magic": 1, "renowned": 2, "sacred": 3}

# Named patrons. `wealth` is the estate a patron can commit to a single piece (copper); it is NOT a merchant's
# stall purse. `taste` lists the item categories they favour (empty = anything).
@dataclass(frozen=True)
class Patron:
    patron_id: str
    name: str
    wealth: int
    taste: tuple[str, ...] = ()


PATRONS: tuple[Patron, ...] = (
    Patron("crown_treasury", "the Royal Treasury", 900_000),
    Patron("guild_hall", "the Crownwatch Guildhall", 450_000),
    Patron("merchant_garrick", "Master Garrick", 260_000, ("weapon",)),
    Patron("merchant_toren", "Toren", 240_000, ("armor", "shield")),
    Patron("merchant_vespera", "Vespera", 220_000, ("trinket",)),
    Patron("merchant_sybil", "Sybil", 200_000, ("trinket", "armor")),
    Patron("merchant_orin", "Orin", 170_000, ("weapon",)),
    Patron("merchant_vane", "Vane", 150_000),
    Patron("castle_captain_aldric", "Captain Aldric", 120_000, ("weapon", "shield")),
    Patron("scribe_elara", "Elara the scribe", 90_000, ("trinket",)),
    Patron("iron_bram", "Iron Bram", 70_000, ("weapon", "armor")),
    Patron("copper_dagna", "Copper Dagna", 65_000, ("shield", "armor")),
    Patron("glimmer_odette", "Odette of the Hollow", 60_000, ("trinket",)),
    Patron("pinecrest_inn", "the Pinecrest Inn", 60_000),
)


def _vendor_patrons() -> tuple[Patron, ...]:
    """Specialty vendors (`assets/npcs/vendors.py`) with an estate collect for their trade as well as sell it."""
    from assets.npcs.vendors import iter_profiles

    out = []
    for vp in iter_profiles():
        if vp.estate > 0:
            taste = vp.collects or tuple(c for c in vp.categories if c in ("weapon", "armor", "shield", "trinket"))
            out.append(Patron(vp.vendor_id, vp.display_name or vp.vendor_id, vp.estate, taste))
    return tuple(out)


PATRONS = PATRONS + _vendor_patrons()
_PATRON_BY_ID: dict[str, Patron] = {p.patron_id: p for p in PATRONS}


@dataclass
class Lot:
    """One virtual piece in circulation."""

    uid: int
    item_id: str
    name: str
    rarity: str
    category: str
    subtype: str
    fair: int                       # appraisal at the roll it was made with (`core.economy` fair value)
    value: float                    # current market value
    mods: int
    quality: float
    affix_keys: tuple[str, ...]
    tags: tuple[str, ...]           # up to 3 short mod labels shown in the ledger
    holder: str                     # patron_id
    buzz: float = 0.0               # trading momentum: >0 bubbling, <0 cooling
    trades: int = 0
    peak: float = 0.0
    ref_value: float = 0.0          # value one in-game day ago (for the trend arrow)
    player_origin: bool = False     # adopted from a piece the player sold
    lost_in: str = ""               # dungeon_id when lost in a dungeon; "" when in patron hands
    lost_hours: float = 0.0         # in-game hours spent lost in a dungeon
    lost_item: dict[str, Any] | None = None  # serialized InventoryItem snapshot for exact chest recovery

    @property
    def trend(self) -> int:
        """+1 / 0 / -1 against the ledger a day ago (dead-band of 1.5%)."""
        if self.ref_value <= 0.0:
            return 0
        r = self.value / self.ref_value
        return 1 if r > 1.015 else (-1 if r < 0.985 else 0)

    def to_list(self) -> list[Any]:
        row: list[Any] = [
            self.uid, self.item_id, self.name, self.rarity, self.category, self.subtype, int(self.fair),
            round(self.value, 1), self.mods, round(self.quality, 3), list(self.affix_keys), list(self.tags),
            self.holder, round(self.buzz, 3), self.trades, round(self.peak, 1), round(self.ref_value, 1),
            1 if self.player_origin else 0,
        ]
        if self.lost_in:
            row.extend([self.lost_in, round(self.lost_hours, 2), self.lost_item])
        return row

    @staticmethod
    def from_list(row: Any) -> "Lot | None":
        try:
            if not isinstance(row, (list, tuple)) or len(row) < 18:
                return None
            (uid, item_id, name, rarity, category, subtype, fair, value, mods, quality, akeys, tags, holder,
             buzz, trades, peak, ref, origin) = row[:18]
            lost_in = str(row[18]) if len(row) > 18 and row[18] else ""
            lost_hours = max(0.0, float(row[19])) if len(row) > 19 and row[19] is not None else 0.0
            lost_item = dict(row[20]) if len(row) > 20 and isinstance(row[20], dict) else None
            fair_i = max(1, int(fair))
            return Lot(
                uid=int(uid), item_id=str(item_id), name=str(name), rarity=str(rarity), category=str(category),
                subtype=str(subtype), fair=fair_i,
                value=max(fair_i * LOT_MIN_MULT, min(fair_i * LOT_MAX_MULT, float(value))),
                mods=max(0, int(mods)), quality=max(0.0, min(1.0, float(quality))),
                affix_keys=tuple(str(k) for k in akeys if str(k) in AFFIX_KEYS),
                tags=tuple(modernize_resist_text(str(t)) for t in tags)[:3],
                holder=str(holder)[:40] if str(holder) in _PATRON_BY_ID or str(holder).strip() else PATRONS[0].patron_id,
                buzz=max(-0.3, min(0.9, float(buzz))), trades=max(0, int(trades)),
                peak=max(0.0, float(peak)), ref_value=max(0.0, float(ref)), player_origin=bool(origin),
                lost_in=lost_in, lost_hours=lost_hours, lost_item=lost_item,
            )
        except (TypeError, ValueError):
            return None


@dataclass(frozen=True)
class Fad:
    fad_id: str
    kind: str                       # "mods" | "rolls" | "plain" | "affix"
    target: str = ""                # affix key for kind == "affix"
    label: str = ""                 # lowercase clause for the ledger / small talk


FAD_CATALOG: tuple[Fad, ...] = (
    Fad("mod_craze", "mods", label="heavily enchanted pieces"),
    Fad("roll_craze", "rolls", label="flawless, top-rolled pieces"),
    Fad("plain_taste", "plain", label="plain, honest craftsmanship"),
    *(Fad(f"fashion_{k}", "affix", k, f"pieces with {AFFIX_LABEL[k]}") for k in AFFIX_KEYS),
)
_FAD_BY_ID: dict[str, Fad] = {f.fad_id: f for f in FAD_CATALOG}


@dataclass
class ActiveFad:
    fad_id: str
    hours_left: float


def mod_count(item: Any) -> int:
    """Magic mods on an `InventoryItem`: affixes, a spell-charge grant and rare elemental edges."""
    n = len(getattr(item, "affixes", None) or ())
    if int(getattr(item, "max_charges", 0) or 0) > 0 and str(getattr(item, "spell_id", "") or ""):
        n += 1
    stats = getattr(item, "stats", None) or {}
    for key in stats:
        k = str(key)
        if k.endswith(" Damage") and k != "Damage":     # rare elemental edge ("Fire Damage" ...)
            n += 1
    return n


def affix_keys_of(item: Any) -> tuple[str, ...]:
    keys: list[str] = []
    for a in getattr(item, "affixes", None) or ():
        k = str(a.get("stat", "")) if isinstance(a, dict) else ""
        if k in AFFIX_KEYS and k not in keys:
            keys.append(k)
    if int(getattr(item, "max_charges", 0) or 0) > 0 and str(getattr(item, "spell_id", "") or ""):
        keys.append("charges")
    return tuple(keys)


def _rarity_id(item: Any) -> str:
    r = getattr(item, "rarity", "common")
    return str(getattr(r, "id", r) or "common").lower()


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


class ItemMarket:
    """Hourly virtual item economy. Owned by `EmergenceManager` (`emergence.item_market`)."""

    def __init__(self, rng: random.Random | None = None, market: Any = None) -> None:
        self.rng = rng or random.Random()
        self.market: Any = market                      # `core.market.MarketSim` (good index feeds lot demand)
        self.kind_heat: dict[str, float] = {}
        self.family_heat: dict[str, float] = {}
        self.affix_heat: dict[str, float] = {k: 1.0 for k in AFFIX_KEYS}
        self.mod_appetite: float = BASE_MOD_APPETITE
        self.roll_appetite: float = BASE_ROLL_APPETITE
        self.fads: list[ActiveFad] = []
        self.lots: list[Lot] = []
        self.season: str = "spring"
        self._next_uid: int = 1
        self._seeded: bool = False
        self._hour_accum: float = 0.0
        self._trade_accum: float = 0.0
        self._ref_accum: float = 0.0
        self._fad_accum: float = 0.0
        self._kind_pool: list[str] | None = None       # tradable (non-stackable) catalog ids for ambient drift
        self.total_trades: int = 0
        from core.auction_house import AuctionHouse  # local import: auction_house imports this module's constants

        self.auction: AuctionHouse = AuctionHouse(self)

    # --- tastes ---------------------------------------------------------------------------------------------
    def _factor(self, item_id: str, subtype: str, rarity: str, mods: int, quality: float,
                affix_keys: tuple[str, ...]) -> float:
        f = self.kind_heat.get(item_id, 1.0) * self.family_heat.get(subtype, 1.0)
        premium = 0.0
        if mods > 0:
            premium += self.mod_appetite * min(mods, 7) / 5.0
        if rarity != "common" and quality >= 0.0:
            premium += self.roll_appetite * (quality - 0.5) * 2.0
        if affix_keys:
            premium += 0.6 * sum(self.affix_heat.get(k, 1.0) - 1.0 for k in affix_keys) / max(2, len(affix_keys))
        return _clamp(f * (1.0 + premium), ITEM_FACTOR_MIN, ITEM_FACTOR_MAX)

    def item_factor(self, item: Any) -> float:
        """Live taste multiplier for an `Item` / `InventoryItem` (1.0 for untraded kinds like tools and food)."""
        if bool(getattr(item, "stackable", False)):
            return 1.0
        if str(getattr(item, "category", "") or "").lower() not in _LOT_CATEGORIES:
            return 1.0
        rid = _rarity_id(item)
        q = float(getattr(item, "roll_quality", -1.0) or 0.0) if getattr(item, "roll_quality", None) is not None else -1.0
        return self._factor(
            str(getattr(item, "item_id", "") or ""), str(getattr(item, "subtype", "") or "").lower(), rid,
            mod_count(item), q, affix_keys_of(item),
        )

    def price_multiplier_for_item(self, item: Any) -> float:
        """Whole-price multiplier for vendors: the good's index (`MarketSim`) times this item's taste factor."""
        from assets.items.card_items import parse_card_item_id
        from core.card_catalog import card_market_multiplier

        iid = str(getattr(item, "item_id", "") or getattr(item, "id", "") or "")
        parsed = parse_card_item_id(iid)
        if parsed is not None:
            return card_market_multiplier(parsed[0], holo=parsed[1])
        base = self.market.price_multiplier_for_item(item) if self.market is not None else 1.0
        return base * self.item_factor(item)

    def note_player_trade(self, item: Any, quantity: int, sold_by_player: bool, holder: str | None = None) -> None:
        """The player's trades push back: selling floods a kind (cheaper), buying thins it (dearer)."""
        iid = str(getattr(item, "item_id", "") or "")
        if not iid or bool(getattr(item, "stackable", False)):
            return
        step = 0.012 * min(5, max(1, int(quantity)))
        cur = self.kind_heat.get(iid, 1.0)
        self.kind_heat[iid] = _clamp(cur - step if sold_by_player else cur + step, HEAT_MIN, HEAT_MAX)
        if sold_by_player and _RARITY_ORDER.get(_rarity_id(item), 0) >= 2:
            self.adopt_item(item, holder=holder)

    # --- lots -----------------------------------------------------------------------------------------------
    def _demand(self, lot: Lot) -> float:
        """Fundamental market worth of `lot` as a multiple of its fair value (before buzz)."""
        d = self._factor(lot.item_id, lot.subtype, lot.rarity, lot.mods, lot.quality, lot.affix_keys)
        if self.market is not None and lot.category in _LOT_CATEGORIES:
            good = {"weapon": "arms", "armor": "armor", "shield": "armor", "trinket": "charms"}[lot.category]
            d *= self.market.index(good) ** 0.5
        return d

    @staticmethod
    def lot_fields(inv: Any) -> tuple[tuple[str, ...], tuple[str, ...], int, float]:
        """`(affix_keys, tags, fair, quality)` read off a rolled `InventoryItem` (shared with the auction house)."""
        akeys = affix_keys_of(inv)
        from assets.items.rolls import format_affix_label

        tags: list[str] = []
        for a in getattr(inv, "affixes", None) or ():
            lbl = format_affix_label(a)
            if lbl:
                tags.append(lbl)
        for key in (getattr(inv, "stats", None) or {}):
            if str(key).endswith(" Damage") and str(key) != "Damage":
                tags.append(str(key))
        if int(getattr(inv, "max_charges", 0) or 0) > 0 and str(getattr(inv, "spell_id", "") or ""):
            tags.append("spell charges")
        fair = max(1, int(getattr(inv, "value_copper", 1)))
        q = float(getattr(inv, "roll_quality", 0.5))
        return akeys, tuple(tags[:3]), fair, (q if q >= 0.0 else 0.5)

    def _make_lot(self, inv: Any, holder: str, *, player_origin: bool = False) -> Lot:
        akeys, tags_t, fair, q = self.lot_fields(inv)
        tags = list(tags_t)
        lot = Lot(
            uid=self._next_uid, item_id=str(inv.item_id), name=str(inv.name), rarity=_rarity_id(inv),
            category=str(getattr(inv, "category", "") or "").lower(),
            subtype=str(getattr(inv, "subtype", "") or "").lower(), fair=fair, value=float(fair),
            mods=mod_count(inv), quality=q, affix_keys=akeys, tags=tuple(tags[:3]),
            holder=holder, player_origin=player_origin,
        )
        self._next_uid += 1
        lot.value = _clamp(fair * self._demand(lot), fair * LOT_MIN_MULT, fair * LOT_MAX_MULT)
        lot.peak = lot.ref_value = lot.value
        return lot

    def adopt_item(self, item: Any, holder: str | None) -> Lot | None:
        """Bring a rolled piece the player sold into the ledger (renowned+ only; the lowest lot makes room)."""
        if _RARITY_ORDER.get(_rarity_id(item), 0) < 2 or int(getattr(item, "value_copper", 0)) <= 0:
            return None
        if str(getattr(item, "subtype", "") or "") == "pet":
            return None  # familiar charms are never ledger treasures (drop-only ones must not recirculate)
        self.ensure_seeded()
        pid = holder if holder in _PATRON_BY_ID else self.rng.choice(PATRONS).patron_id
        lot = self._make_lot(item, pid, player_origin=True)
        self.lots.append(lot)
        self._trim()
        return lot if lot in self.lots else None

    def reinstate_item(self, item: Any, holder: str | None = None) -> Lot | None:
        """Return a piece that briefly left circulation (fenced, then carted off) to a collector.

        Unlike `adopt_item` (renowned+ pieces the player sold) this accepts any ledger rarity (magic and up) and is
        not flagged `player_origin`: it is the ledger's own piece coming home, so the pool never drains.
        """
        if _RARITY_ORDER.get(_rarity_id(item), 0) < 1 or int(getattr(item, "value_copper", 0)) <= 0:
            return None
        self.ensure_seeded()
        pid = holder if holder in _PATRON_BY_ID else self.rng.choice(PATRONS).patron_id
        lot = self._make_lot(item, pid)
        self.lots.append(lot)
        self._trim()
        return lot if lot in self.lots else None

    def _trim(self) -> None:
        while len(self.lots) > LOT_POOL:
            evictable = [l for l in self.lots if not l.lost_in]
            if not evictable:
                break
            worst = min(evictable, key=lambda l: l.value)
            self.lots.remove(worst)

    def lost_lots(self, dungeon_id: str | None = None) -> list[Lot]:
        """Return all lots currently lost in dungeons (or in a specific `dungeon_id`)."""
        self.ensure_seeded()
        if dungeon_id is None:
            return [l for l in self.lots if l.lost_in]
        return [l for l in self.lots if l.lost_in == dungeon_id]

    def mark_lot_lost(
        self,
        dungeon_id: str,
        *,
        lot_uid: int | None = None,
        item: Any | None = None,
        rng: random.Random | None = None,
    ) -> Lot | None:
        """Mark an existing patron lot (or a freshly rolled item) as lost inside `dungeon_id`."""
        self.ensure_seeded()
        r = rng or self.rng
        target: Lot | None = None
        if item is not None:
            pid = r.choice(PATRONS).patron_id
            target = self._make_lot(item, pid, player_origin=False)
            if hasattr(item, "to_dict"):
                target.lost_item = item.to_dict()
            self.lots.append(target)
            self._trim()
        elif lot_uid is not None:
            for l in self.lots:
                if l.uid == lot_uid and not l.lost_in:
                    target = l
                    break
        else:
            candidates = [l for l in self.lots if not l.lost_in and _RARITY_ORDER.get(l.rarity, 0) >= 2]
            if not candidates:
                candidates = [l for l in self.lots if not l.lost_in]
            if candidates:
                target = r.choice(candidates)
        if target is None:
            return None
        target.lost_in = str(dungeon_id)
        target.lost_hours = 0.0
        target.buzz = _clamp(target.buzz + 0.14, -0.3, 0.9)
        if target.lost_item is None:
            try:
                from assets.items.catalog import make_inventory_item

                inv = make_inventory_item(target.item_id, rng=r)
                target.lost_item = inv.to_dict()
            except Exception:
                target.lost_item = None
        # Losing a piece from circulation slightly warms its kind & family
        self.kind_heat[target.item_id] = _clamp(self.kind_heat.get(target.item_id, 1.0) + 0.04, HEAT_MIN, HEAT_MAX)
        if target.subtype:
            self.family_heat[target.subtype] = _clamp(
                self.family_heat.get(target.subtype, 1.0) + 0.02, FAMILY_MIN, FAMILY_MAX
            )
        return target

    def recover_lost_lot(
        self,
        lot_uid: int,
        *,
        by: str = "player",
        new_holder: str | None = None,
        rng: random.Random | None = None,
    ) -> Lot | None:
        """Clear a lost lot when recovered by the player or an NPC delving squad."""
        r = rng or self.rng
        for lot in list(self.lots):
            if lot.uid == lot_uid and lot.lost_in:
                lot.lost_in = ""
                lot.lost_hours = 0.0
                lot.lost_item = None
                if by == "player":
                    # Player now physically owns the piece; remove from virtual patron ledger
                    # (if they later sell it to a vendor, `adopt_item` re-enters it with `player_origin=True`).
                    self.lots.remove(lot)
                    self.kind_heat[lot.item_id] = _clamp(
                        self.kind_heat.get(lot.item_id, 1.0) + 0.05, HEAT_MIN, HEAT_MAX
                    )
                    return lot
                pid = new_holder if new_holder in _PATRON_BY_ID else r.choice(PATRONS).patron_id
                lot.holder = pid
                lot.trades += 1
                self.total_trades += 1
                lot.buzz = _clamp(lot.buzz + 0.18, -0.3, 0.9)
                lot.value = _clamp(lot.value * 1.08, lot.fair * LOT_MIN_MULT, lot.fair * LOT_MAX_MULT)
                lot.peak = max(lot.peak, lot.value)
                return lot
        return None

    def nudge_affix_heat(self, affix_key: str, delta: float) -> None:
        """Gently nudge collector fashion for an affix (used by Astral Tides)."""
        if affix_key in self.affix_heat:
            self.affix_heat[affix_key] = _clamp(self.affix_heat[affix_key] + float(delta), AFFIX_MIN, AFFIX_MAX)

    def ensure_seeded(self) -> None:
        """Seed the ledger lazily on first use (cheap: ~60 rolled catalog pieces, once)."""
        if self._seeded:
            return
        self._seeded = True
        if self.lots:
            return
        try:
            from assets.items import ITEM_CATALOG
            from assets.items.catalog import make_inventory_item
        except Exception:  # pragma: no cover - catalog always importable in game
            return
        by_rarity: dict[str, list[str]] = {r: [] for r in _RARITY_QUOTA}
        for iid, it in ITEM_CATALOG.items():
            rid = _rarity_id(it)
            if rid in by_rarity and str(getattr(it, "category", "")).lower() in _LOT_CATEGORIES:
                by_rarity[rid].append(iid)
        for rid, quota in _RARITY_QUOTA.items():
            ids = list(by_rarity[rid])
            self.rng.shuffle(ids)
            # One piece per catalog kind while kinds last, so the ledger is not four Voidcleavers.
            for i in range(quota if ids else 0):
                try:
                    inv = make_inventory_item(ids[i % len(ids)], rng=self.rng)
                except Exception:
                    note_swallowed()
                    continue
                self.lots.append(self._make_lot(inv, self.rng.choice(PATRONS).patron_id))
        self.lots.sort(key=lambda l: -l.value)

    def top_lots(self, n: int = TOP_N) -> list[Lot]:
        """The `n` most valuable pieces in the realm, dearest first."""
        self.ensure_seeded()
        return sorted(self.lots, key=lambda l: (-l.value, l.uid))[: max(0, int(n))]

    def rank_of(self, uid: int) -> int:
        for i, lot in enumerate(self.top_lots(len(self.lots)), 1):
            if lot.uid == uid:
                return i
        return 0

    def holder_name(self, lot: Lot) -> str:
        p = _PATRON_BY_ID.get(lot.holder)
        if p is not None:
            return p.name
        return lot.holder if lot.holder else "an unknown collector"   # an explorer who won it at auction

    def status_clause(self, lot: Lot) -> str:
        """Ledger provenance clause: either `lost in <Dungeon>` or `held by <Patron>`."""
        if lot.lost_in:
            from core.living_dungeons import dungeon_display_name

            return f"lost in {dungeon_display_name(lot.lost_in)}"
        return f"held by {self.holder_name(lot)}"

    # --- simulation -----------------------------------------------------------------------------------------
    def tick_hours(self, dt_game_hours: float, season: str | None = None) -> None:
        """Advance the item economy (silent: nothing here is ever toasted or chronicled)."""
        if dt_game_hours <= 0.0:
            return
        if season in SEASON_AFFIX:
            self.season = str(season)
        self._hour_accum += dt_game_hours
        steps = min(MAX_STEPS_PER_TICK, int(self._hour_accum))
        if steps <= 0:
            return
        self._hour_accum = 0.0 if steps >= MAX_STEPS_PER_TICK else self._hour_accum - steps
        self.ensure_seeded()
        for _ in range(steps):
            self._step_hour()

    def _fad_targets(self) -> tuple[float, float, dict[str, float]]:
        mod_t, roll_t = BASE_MOD_APPETITE, BASE_ROLL_APPETITE
        aff: dict[str, float] = {k: 1.0 for k in AFFIX_KEYS}
        sk = SEASON_AFFIX.get(self.season)
        if sk:
            aff[sk] += SEASON_AFFIX_BONUS
        for ad in self.fads:
            spec = _FAD_BY_ID.get(ad.fad_id)
            if spec is None:
                continue
            if spec.kind == "mods":
                mod_t = 0.38
            elif spec.kind == "plain":
                mod_t = -0.10
            elif spec.kind == "rolls":
                roll_t = 0.36
            elif spec.kind == "affix":
                aff[spec.target] = 1.42
        return mod_t, roll_t, aff

    def _step_hour(self) -> None:
        """One market hour: age fads, drift collector tastes, make virtual trades and cool listed lots."""
        rng = self.rng
        # 1. Fads age out; a new one occasionally starts (at most two at once).
        for ad in self.fads:
            ad.hours_left -= 1.0
        self.fads = [ad for ad in self.fads if ad.hours_left > 0.0]
        self._fad_accum += 1.0
        if self._fad_accum >= 8.0:
            self._fad_accum = 0.0
            if len(self.fads) < 2 and rng.random() < 0.30:
                live = {a.fad_id for a in self.fads}
                pool = [f for f in FAD_CATALOG if f.fad_id not in live]
                self.fads.append(ActiveFad(rng.choice(pool).fad_id, rng.uniform(24.0, 72.0)))

        # 2. Tastes chase their baseline / fad targets.
        mod_t, roll_t, aff_t = self._fad_targets()
        self.mod_appetite = _clamp(
            self.mod_appetite + (mod_t - self.mod_appetite) * APPETITE_REVERT + rng.uniform(-0.01, 0.01),
            *MOD_APPETITE_RANGE,
        )
        self.roll_appetite = _clamp(
            self.roll_appetite + (roll_t - self.roll_appetite) * APPETITE_REVERT + rng.uniform(-0.01, 0.01),
            *ROLL_APPETITE_RANGE,
        )
        for k in AFFIX_KEYS:
            h = self.affix_heat[k]
            self.affix_heat[k] = _clamp(h + (aff_t[k] - h) * HEAT_REVERT + rng.uniform(-0.004, 0.004), AFFIX_MIN, AFFIX_MAX)
        for table, lo, hi in ((self.kind_heat, HEAT_MIN, HEAT_MAX), (self.family_heat, FAMILY_MIN, FAMILY_MAX)):
            for key in list(table):
                v = table[key] + (1.0 - table[key]) * HEAT_REVERT
                if abs(v - 1.0) < 0.008:
                    del table[key]
                else:
                    table[key] = _clamp(v, lo, hi)
        self._ambient_drift()

        # 3. Virtual trades (Poisson-ish: whole trades plus a fractional chance).
        self._trade_accum += TRADES_PER_HOUR
        while self._trade_accum >= 1.0:
            self._trade_accum -= 1.0
            self._trade()
        self.auction.step_hour()

        # 4. Lots follow fundamentals and cool off; lost lots age and accrue quiet notoriety.
        for lot in self.lots:
            if lot.lost_in:
                lot.lost_hours += 1.0
                lot.buzz = _clamp(lot.buzz + 0.006, -0.3, 0.85)
                target = _clamp(
                    lot.fair * self._demand(lot) * (1.0 + lot.buzz),
                    lot.fair * LOT_MIN_MULT,
                    lot.fair * LOT_MAX_MULT,
                )
                if target > lot.value:
                    lot.value += (target - lot.value) * (LOT_REVERT * 0.75)
                lot.peak = max(lot.peak, lot.value)
                continue
            target = _clamp(lot.fair * self._demand(lot) * (1.0 + lot.buzz), lot.fair * LOT_MIN_MULT, lot.fair * LOT_MAX_MULT)
            lot.value += (target - lot.value) * LOT_REVERT
            lot.buzz *= BUZZ_DECAY
        self._ref_accum += 1.0
        if self._ref_accum >= TREND_HOURS:
            self._ref_accum = 0.0
            for lot in self.lots:
                lot.ref_value = lot.value

    def _ambient_drift(self) -> None:
        """A random piece or weapon family drifts in or out of vogue, so even plain catalog gear wanders a little."""
        rng = self.rng
        if self._kind_pool is None:
            try:
                from assets.items import ITEM_CATALOG

                self._kind_pool = [
                    iid for iid, it in ITEM_CATALOG.items()
                    if str(getattr(it, "category", "")).lower() in _LOT_CATEGORIES and not getattr(it, "stackable", False)
                ]
            except Exception:  # pragma: no cover
                self._kind_pool = []
        if self._kind_pool and rng.random() < 0.6:
            iid = rng.choice(self._kind_pool)
            self.kind_heat[iid] = _clamp(self.kind_heat.get(iid, 1.0) + rng.uniform(-0.07, 0.07), HEAT_MIN, HEAT_MAX)
        if self.lots and rng.random() < 0.25:
            sub = rng.choice(self.lots).subtype
            if sub:
                self.family_heat[sub] = _clamp(self.family_heat.get(sub, 1.0) + rng.uniform(-0.04, 0.04), FAMILY_MIN, FAMILY_MAX)

    def _trade(self) -> None:
        """One virtual sale attempt: a patron bids on a lot; the price (and the tastes) move on the outcome."""
        on_block = self.auction.lot_uids()
        tradable = [l for l in self.lots if not l.lost_in and l.uid not in on_block]
        if not tradable:
            return
        rng = self.rng
        # Hot pieces trade more; cheaper pieces are more liquid.
        # Prestige warm-up: early in a world's history, top-tier renowned/sacred lots enter the block more
        # gradually so Auction House records climb across all four seasons rather than peaking in week 1.
        renowned_ramp = _clamp(0.22 + 0.78 * (self.total_trades / 260.0), 0.22, 1.0)
        sacred_ramp = _clamp(0.02 + 0.98 * (self.total_trades / 650.0), 0.02, 1.0)
        high_val_ramp = _clamp(0.06 + 0.94 * (self.total_trades / 420.0), 0.06, 1.0)
        weights = []
        for lot in tradable:
            w = max(0.05, 1.0 + lot.buzz * 2.0) / math.sqrt(max(1.0, lot.value / 20_000.0))
            if lot.rarity == "sacred":
                w *= sacred_ramp
            elif lot.rarity == "renowned":
                w *= renowned_ramp
            if lot.fair > 45_000:
                w *= high_val_ramp
            weights.append(max(0.005, w))
        lot = rng.choices(tradable, weights)[0]
        # Most sales now happen in the open: the holder puts the piece on the Crownwatch auction block and the
        # sale settles (through `record_sale`) when the auction closes. Full block or a failed roll sells privately.
        if self.auction.open_npc_slots() > 0 and rng.random() < AUCTION_LIST_SHARE and self.auction.list_lot(lot, rng):
            return
        buyers = [p for p in PATRONS if p.patron_id != lot.holder and p.wealth >= lot.value * 0.8]
        if not buyers:
            lot.buzz = max(-0.3, lot.buzz - 0.02)
            return
        bw = [3.0 if (not p.taste or lot.category in p.taste) else 1.0 for p in buyers]
        buyer = rng.choices(buyers, bw)[0]
        bid = lot.fair * self._demand(lot) * (1.0 + lot.buzz) * rng.lognormvariate(0.0, 0.13) * rng.uniform(0.92, 1.10)
        if rng.random() < BIDDING_WAR_CHANCE:
            bid *= 1.0 + rng.uniform(0.15, 0.35)           # two patrons want it: the price (and the buzz) jump
            lot.buzz = min(0.9, lot.buzz + 0.2)
        bid = _clamp(bid, lot.fair * LOT_MIN_MULT, lot.fair * LOT_MAX_MULT)
        bid = min(bid, float(buyer.wealth))
        if bid < lot.value * RESERVE:
            lot.buzz = max(-0.3, lot.buzz - 0.03)          # no takers at the asking price
            return
        self.auction.pay_explorer(lot.holder, int(bid))
        self.record_sale(lot, buyer.patron_id, bid)

    def record_sale(self, lot: Lot, buyer_id: str, bid: float) -> None:
        """A lot changed hands at `bid`: move its value, hand it over and warm/cool its kind, family and affixes."""
        prev = lot.value
        lot.value = _clamp(prev + (bid - prev) * 0.5, lot.fair * LOT_MIN_MULT, lot.fair * LOT_MAX_MULT)
        lot.holder = str(buyer_id)
        lot.trades += 1
        self.total_trades += 1
        lot.peak = max(lot.peak, lot.value)
        move = _clamp(bid / max(1.0, prev) - 1.0, -0.2, 0.25)
        lot.buzz = _clamp(lot.buzz + move * 1.4, -0.3, 0.9)
        # A sale that beat the old price warms the piece's kind, family and affixes; a soft one cools them.
        nudge = _clamp(move * 0.25, -0.03, 0.04)
        self.kind_heat[lot.item_id] = _clamp(self.kind_heat.get(lot.item_id, 1.0) + nudge, HEAT_MIN, HEAT_MAX)
        if lot.subtype:
            self.family_heat[lot.subtype] = _clamp(self.family_heat.get(lot.subtype, 1.0) + nudge * 0.5, FAMILY_MIN, FAMILY_MAX)
        for k in lot.affix_keys:
            self.affix_heat[k] = _clamp(self.affix_heat[k] + nudge * 0.4, AFFIX_MIN, AFFIX_MAX)

    # --- talk -----------------------------------------------------------------------------------------------
    def current_fashion(self) -> str | None:
        """Lowercase clause for what collectors currently chase (None while tastes are ordinary)."""
        for ad in self.fads:
            spec = _FAD_BY_ID.get(ad.fad_id)
            if spec is not None:
                return spec.label
        if self.mod_appetite > 0.26:
            return "heavily enchanted pieces"
        if self.roll_appetite > 0.24:
            return "flawless, top-rolled pieces"
        return None

    def remark(self, npc_id: str, rng: random.Random | None = None) -> str | None:
        """A passing remark from a librarian or Faire merchant about the treasure ledger or collectors' tastes."""
        r = rng or self.rng
        self.ensure_seeded()
        fashion = self.current_fashion()
        if npc_id.startswith("lib_"):
            lost = self.lost_lots()
            if lost and r.random() < 0.45:
                ll = r.choice(lost)
                return (
                    f"The treasure ledger marks the {ll.name} as {self.status_clause(ll)}—"
                    f"last backed by {self.holder_name(ll)}."
                )
            top = self.top_lots(1)
            if not top:
                return None
            lot = top[0]
            line = (f"The treasure ledger ranks the {lot.name} first in the realm just now, "
                    f"{self.status_clause(lot)}.")
            if fashion and r.random() < 0.5:
                line += f" Collectors are chasing {fashion} of late."
            return line
        if npc_id.startswith("merchant_") or npc_id in _PATRON_BY_ID:
            lost = self.lost_lots()
            if lost and r.random() < 0.25:
                ll = r.choice(lost)
                return f"Word is the {ll.name} is still {self.status_clause(ll)}; a fortune if anyone hauls it out."
            if fashion:
                return r.choice((
                    f"Collectors are paying over the odds for {fashion} lately.",
                    f"If you've {fashion} to sell, now is the time; the buyers are keen.",
                ))
            if self.mod_appetite < -0.04:
                return "Buyers have gone off fancy enchantments this month; plain steel sells better."
        return None

    # --- persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "lots": [lot.to_list() for lot in self.lots],
            "kind_heat": {k: round(v, 3) for k, v in self.kind_heat.items()},
            "family_heat": {k: round(v, 3) for k, v in self.family_heat.items()},
            "affix_heat": {k: round(v, 3) for k, v in self.affix_heat.items()},
            "mod_appetite": round(self.mod_appetite, 3),
            "roll_appetite": round(self.roll_appetite, 3),
            "fads": [[a.fad_id, round(a.hours_left, 2)] for a in self.fads],
            "season": self.season,
            "next_uid": self._next_uid,
            "seeded": self._seeded,
            "hour_accum": round(self._hour_accum, 3),
            "trade_accum": round(self._trade_accum, 3),
            "ref_accum": round(self._ref_accum, 3),
            "fad_accum": round(self._fad_accum, 3),
            "total_trades": self.total_trades,
            "auction": self.auction.to_dict(),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            lots = [Lot.from_list(row) for row in (data.get("lots") or [])[: LOT_POOL + 8]]
            self.lots = [l for l in lots if l is not None]
            self._seeded = bool(data.get("seeded", bool(self.lots)))
            self._next_uid = max([int(data.get("next_uid", 1))] + [l.uid + 1 for l in self.lots])
            self.kind_heat = {
                str(k): _clamp(float(v), HEAT_MIN, HEAT_MAX) for k, v in (data.get("kind_heat") or {}).items()
            }
            self.family_heat = {
                str(k): _clamp(float(v), FAMILY_MIN, FAMILY_MAX) for k, v in (data.get("family_heat") or {}).items()
            }
            raw_aff = data.get("affix_heat") or {}
            self.affix_heat = {k: _clamp(float(raw_aff.get(k, 1.0)), AFFIX_MIN, AFFIX_MAX) for k in AFFIX_KEYS}
            self.mod_appetite = _clamp(float(data.get("mod_appetite", BASE_MOD_APPETITE)), *MOD_APPETITE_RANGE)
            self.roll_appetite = _clamp(float(data.get("roll_appetite", BASE_ROLL_APPETITE)), *ROLL_APPETITE_RANGE)
            self.fads = [
                ActiveFad(str(p[0]), max(0.0, float(p[1])))
                for p in (data.get("fads") or [])[:2]
                if isinstance(p, (list, tuple)) and len(p) == 2 and str(p[0]) in _FAD_BY_ID
            ]
            s = str(data.get("season", "spring"))
            self.season = s if s in SEASON_AFFIX else "spring"
            self._hour_accum = max(0.0, float(data.get("hour_accum", 0.0)))
            self._trade_accum = max(0.0, float(data.get("trade_accum", 0.0)))
            self._ref_accum = max(0.0, float(data.get("ref_accum", 0.0)))
            self._fad_accum = max(0.0, float(data.get("fad_accum", 0.0)))
            self.total_trades = max(0, int(data.get("total_trades", 0)))
            self.auction.load_dict(data.get("auction"))
        except (TypeError, ValueError, AttributeError):
            # A corrupt block must never break loading: start with a fresh ledger.
            self.lots = []
            self._seeded = False
            self.kind_heat, self.family_heat = {}, {}
            self.affix_heat = {k: 1.0 for k in AFFIX_KEYS}
            self.fads = []
