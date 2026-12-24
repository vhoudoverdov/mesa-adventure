"""Central economy model: one coherent scale for item value, vendor trade margins, income and services.

Everything is denominated in copper (100c = 1s, 100s = 1g; see `core/currency.py`).

Reference ladder (what the player should feel):
  * A typical hostile drops ~25c (`INCOME_SCALE`); a night's rest costs `ROOM_RENT_NIGHT_COPPER`.
  * COMMON gear is raw catalog value * `GEAR_VALUE_SCALE` (a plate chest ~1.5k, a cloth cap ~100c).
  * MAGIC / RENOWNED / SACRED gear multiplies that by a rarity premium and by roll quality, with stat
    points priced on top (`compute_rolled_value_copper` in `assets/items/rolls.py`).
  * A permanent inn room, a sworn mercenary and top-tier magic gear sit in the same band, so each is a goal
    worth saving for rather than an incidental purchase.

`InventoryItem.value_copper` is the item's FAIR appraised worth. Vendors never trade at exactly that:
they sell at `vendor_buy_price` (markup) and buy at `vendor_sell_price` (a fraction), so flipping gear is a
loss and the spread is wider for hand-crafted gear than for commodities (potions, ammo, ingredients).
Renowned / historic pieces that are valuable without big stat rolls simply carry a high raw `base_copper`.

On top of that, `core/market.py` runs a background NPC trade simulation whose per-good price index (0.6x-1.9x)
multiplies both vendor prices via `set_price_index_provider`; with no provider installed prices are exactly as above.
"""
from __future__ import annotations

import math
from typing import Any

# --- Item value scale -------------------------------------------------------------------------------------
GEAR_VALUE_SCALE = 6          # raw catalog value -> appraised value for non-stackable gear and tools
COMMODITY_VALUE_SCALE = 2.5   # raw catalog value -> appraised value for stackables (potions, ammo, ingredients)
EXTRA_POINT_SCALE = GEAR_VALUE_SCALE  # stat/charge/damage "extra copper" scales the same as base value
QUALITY_EXPONENT = 1.5        # high rolls are worth disproportionately more than average ones

# Multiplier applied to a rolled item's whole value (base band + stat points) by rarity id.
RARITY_PREMIUM: dict[str, float] = {"common": 1.0, "magic": 2.5, "renowned": 4.0, "sacred": 7.0}

# Roll-quality band (low, high) multiplier on the item's raw base by rarity id.
RARITY_BAND: dict[str, tuple[float, float]] = {
    "common": (1.0, 1.0),
    "magic": (0.85, 1.45),
    "renowned": (1.15, 1.85),
    "sacred": (1.40, 2.30),
}

# --- Vendor margins ---------------------------------------------------------------------------------------
GEAR_BUY_MARKUP = 1.25        # player pays 125% of appraised value for gear
GEAR_SELL_RATIO = 0.35        # player receives 35% of appraised value for gear
COMMODITY_BUY_MARKUP = 1.10
COMMODITY_SELL_RATIO = 0.50

# --- Income -----------------------------------------------------------------------------------------------
INCOME_SCALE = 4              # monster coin, quest rewards, supply payouts, wagers (relative to the legacy scale)
NPC_PURSE_SCALE = 4           # merchants must be able to afford the player's loot at the new prices

# --- Services ---------------------------------------------------------------------------------------------
ROOM_RENT_NIGHT_COPPER = 60
ROOM_BUY_PERMANENT_COPPER = 25_000
FOREST_TOLL_COPPER = 60
MERCENARY_COST_SCALE = 10     # legacy 250c/300c hires -> 2.5k/3k
STAFF_RECHARGE_FRACTION = 0.05  # a full staff refill costs 5% of the stave's appraised value
STAFF_RECHARGE_MIN_PER_CHARGE = 4

ECONOMY_VERSION = 2           # bump when the scale changes; `PlayerProfile` reprices older saves once


def _rarity_id(rarity: Any) -> str:
    rid = getattr(rarity, "id", rarity)
    return str(rid or "common").lower()


def scale_income(legacy_copper: int | float) -> int:
    """Convert a legacy-scale income amount (coin drop, quest reward, payout, wager) to the current scale."""
    return int(round(float(legacy_copper) * INCOME_SCALE)) if legacy_copper > 0 else 0


def common_item_value(raw_copper: int, *, stackable: bool = False) -> int:
    """Appraise a COMMON catalog item from its raw base value."""
    scale = COMMODITY_VALUE_SCALE if stackable else GEAR_VALUE_SCALE
    return max(1, int(round(max(1, int(raw_copper)) * scale)))


def rolled_item_value(base_copper: int, rarity: Any, quality_01: float, extra_copper: int = 0) -> int:
    """Appraise a rolled item: `(base * band(quality) + stat-point extras) * scale * rarity premium`.

    `extra_copper` is the legacy-scale worth of rolled stat points/charges/damage; it is scaled the same as
    the base so each extra point is worth more on better rarities and better rolls.
    """
    rid = _rarity_id(rarity)
    q = max(0.0, min(1.0, float(quality_01)))
    base = max(1, int(base_copper))
    if rid == "common":
        return common_item_value(base)
    lo, hi = RARITY_BAND.get(rid, RARITY_BAND["sacred"])
    mult = lo + (hi - lo) * (q ** QUALITY_EXPONENT)
    premium = RARITY_PREMIUM.get(rid, RARITY_PREMIUM["sacred"])
    raw = base * mult + max(0, int(extra_copper))
    return max(1, int(round(raw * GEAR_VALUE_SCALE * premium)))


def catalog_display_value(item: Any) -> int:
    """Appraised value of a catalog `Item` for display: COMMON exact, rolled tiers at median roll quality."""
    raw = max(0, int(getattr(item, "value_copper", 0)))
    if raw <= 0:
        return 0
    if _rarity_id(getattr(item, "rarity", "common")) == "common":
        return common_item_value(raw, stackable=bool(getattr(item, "stackable", False)))
    return rolled_item_value(raw, item.rarity, 0.5)


# --- Live market index (see `core/market.py`) --------------------------------------------------------------
_PRICE_INDEX_PROVIDER: Any = None


def set_price_index_provider(provider: Any) -> None:
    """Install (or clear with None) `provider(item) -> float`, the background NPC market's price multiplier."""
    global _PRICE_INDEX_PROVIDER
    _PRICE_INDEX_PROVIDER = provider


def market_price_multiplier(item: Any) -> float:
    """Live market multiplier for `item` (1.0 when no market is installed). Applied to vendor buy AND sell
    prices alike so the buy/sell spread is preserved while absolute prices drift with supply and demand."""
    if _PRICE_INDEX_PROVIDER is None:
        return 1.0
    try:
        return max(0.1, float(_PRICE_INDEX_PROVIDER(item)))
    except Exception:
        return 1.0


# --- Per-vendor price habits (see `assets/npcs/vendors.py`) ------------------------------------------------------
_ACTIVE_VENDOR: str | None = None
_VENDOR_FACTOR_PROVIDER: Any = None


def set_vendor_factor_provider(provider: Any) -> None:
    """Install (or clear with None) `provider(vendor_id, item) -> (buy_factor, sell_factor)`."""
    global _VENDOR_FACTOR_PROVIDER
    _VENDOR_FACTOR_PROVIDER = provider


def set_active_vendor(vendor_id: str | None) -> None:
    """Mark whose shop window is open so buy/sell prices pick up that vendor's markup and taste (None = neutral)."""
    global _ACTIVE_VENDOR
    _ACTIVE_VENDOR = vendor_id


def vendor_price_factors(item: Any) -> tuple[float, float]:
    """(buy, sell) multipliers of the open shop's vendor for `item`; (1, 1) with no vendor/provider installed."""
    if _ACTIVE_VENDOR is None or _VENDOR_FACTOR_PROVIDER is None:
        return 1.0, 1.0
    try:
        b, s = _VENDOR_FACTOR_PROVIDER(_ACTIVE_VENDOR, item)
        return max(0.3, float(b)), max(0.3, float(s))
    except Exception:
        return 1.0, 1.0


def _is_commodity(item: Any) -> bool:
    return bool(getattr(item, "stackable", False))


def vendor_buy_unit_price(item: Any) -> int:
    """Copper a vendor charges for ONE unit of `item`."""
    value = max(0, int(getattr(item, "value_copper", 0)))
    if value <= 0:
        return 0
    markup = COMMODITY_BUY_MARKUP if _is_commodity(item) else GEAR_BUY_MARKUP
    return max(1, int(math.ceil(value * markup * market_price_multiplier(item) * vendor_price_factors(item)[0])))


def vendor_sell_unit_price(item: Any) -> int:
    """Copper a vendor pays for ONE unit of `item` sold by the player (never more than the buy price)."""
    value = max(0, int(getattr(item, "value_copper", 0)))
    if value <= 0:
        return 0
    ratio = COMMODITY_SELL_RATIO if _is_commodity(item) else GEAR_SELL_RATIO
    buy_f, sell_f = vendor_price_factors(item)
    sell = max(1, int(value * ratio * market_price_multiplier(item) * sell_f))
    item_id = str(getattr(item, "item_id", "") or getattr(item, "id", "") or "")
    if item_id.startswith("pot_"):
        from assets.professions.alchemy import potion_sell_cap  # lazy: assets import this module
        cap = potion_sell_cap(item_id)
        if cap is not None:
            sell = min(sell, max(1, cap))
    # Never more than the vendor charges (flip guard): the buy side is recomputed with the same factors.
    return min(sell, max(1, int(math.ceil(value * (COMMODITY_BUY_MARKUP if _is_commodity(item) else GEAR_BUY_MARKUP)
                                          * market_price_multiplier(item) * buy_f)) - 1))


def staff_recharge_cost_per_charge(staff_value_copper: int, max_charges: int) -> int:
    """Per-charge refill price: a full refill costs `STAFF_RECHARGE_FRACTION` of the stave's value."""
    from core.astral import active_astral

    charges = max(1, int(max_charges))
    ast = active_astral()
    mult = ast.recharge_cost_mult() if ast is not None else 1.0
    return max(
        STAFF_RECHARGE_MIN_PER_CHARGE,
        int(math.ceil(round(max(0, int(staff_value_copper)) * STAFF_RECHARGE_FRACTION * mult / charges, 6))),  # no float-noise +1c
    )


def migrate_legacy_inventory(inventory: Any, catalog_lookup: Any = None) -> None:
    """Reprice every item in a legacy-scale inventory (duck-typed: `inventory.bags[*].slots`)."""
    for bag in getattr(inventory, "bags", ()):
        for item in bag.slots:
            if item is not None:
                migrate_legacy_item_value(item, catalog_lookup)


def migrate_legacy_item_value(item: Any, catalog_lookup: Any = None) -> None:
    """Reprice an item saved under the pre-`ECONOMY_VERSION` 2 scale (in place).

    COMMON catalog items take their canonical new value; rolled items scale by the same base factor and rarity
    premium used by `rolled_item_value` (the extras were scaled identically, so this is exact up to roll quality).
    """
    old = max(0, int(getattr(item, "value_copper", 0)))
    if old <= 0:
        return
    rid = _rarity_id(getattr(item, "rarity", "common"))
    if rid == "common":
        canon = catalog_lookup(item.item_id) if catalog_lookup is not None else None
        if canon is not None:
            item.value_copper = common_item_value(int(canon.value_copper), stackable=bool(getattr(item, "stackable", False)))
        else:
            item.value_copper = common_item_value(old, stackable=bool(getattr(item, "stackable", False)))
        return
    premium = RARITY_PREMIUM.get(rid, RARITY_PREMIUM["sacred"])
    item.value_copper = max(1, int(round(old * GEAR_VALUE_SCALE * premium)))
