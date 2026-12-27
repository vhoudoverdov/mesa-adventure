"""Zero-GPU Crafter Work Orders & Market Shortage Bounties (`core/work_orders.py`).

Owned by `EmergenceManager.work_orders` and ticked hourly alongside `MarketSim`:
- **Work Orders:** Players supply raw gathered resources (`min_*` ore/gems, `ing_*` herbs/fish, `hide_*` hides) plus
  a modest crafting fee to specialty vendors (`Garrick`, `Toren`, `Vespera`, `Odalys`, `Hobb`,
  `Ysolde`, `Brokk`, `Mireille`). Over 8-16 in-game hours the crafter finishes a bespoke rolled
  item (Magic+ bias; Shiny materials raise Renowned odds) or elixir batch waiting for pickup, while
  the raw inputs feed `core.market.MarketSim` stock.
- **Shortage Bounties:** Whenever `MarketSim.price_index(good) >= SHORTAGE_THRESHOLD` (1.18x) for a
  raw good (`ore`, `herbs`, `fish`, `hides`) that a crafter uses, that vendor offers a live Shortage Bounty
  paying `BOUNTY_REWARD_MULT` (0.85x fair * index, strictly below vendor buy markup so it is never
  flippable) + Guild Deeds in exchange for 4 raw units, physically relieving the market shortage.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from assets.items import ITEM_CATALOG, get_item
from assets.items.base import ItemRarity
from assets.npcs.vendors import PROFILE_BY_SHOP
from core.inventory import InventoryItem

MAX_ACTIVE_ORDERS: int = 4
SHORTAGE_THRESHOLD: float = 1.18          # market price index >= 1.18 triggers a vendor Shortage Bounty
BOUNTY_QTY: int = 4                       # raw units required per Shortage Bounty turn-in
BOUNTY_REWARD_MULT: float = 0.85          # strictly < 1.10x commodity buy markup, well above 0.50x sell ratio
BOUNTY_COOLDOWN_HOURS: float = 12.0       # per-vendor cooldown between bounty turn-ins
BOUNTY_DEED_POINTS: float = 2.0


@dataclass(frozen=True)
class WorkOrderSpec:
    shop_id: str
    vendor_name: str
    inputs: tuple[tuple[str, int], ...]   # (("ore"|"herbs"|"fish", qty), ...)
    fee_copper: int
    hours: int
    output_kind: str                      # "gear" | "elixirs"
    renowned_chance: float = 0.10         # base chance to roll Renowned when eligible
    shiny_renowned_bonus: float = 0.25    # extra Renowned chance when any Shiny material is supplied
    output_pool: tuple[str, ...] = ()     # "elixirs" orders: potion ids to draw from (empty = the Faire apothecary pool)
    home_biome: str = ""                  # herb-pool biome that sets the crafter's pace (thin pool = slower, lush = quicker)


WORK_ORDER_SPECS: dict[str, WorkOrderSpec] = {
    "faire_weapons": WorkOrderSpec(
        "faire_weapons", "Master Garrick", (("ore", 3), ("wood", 2)), fee_copper=450, hours=12, output_kind="gear",
    ),
    "faire_armor": WorkOrderSpec(
        "faire_armor", "Toren", (("ore", 4),), fee_copper=450, hours=14, output_kind="gear",
    ),
    "faire_trinkets": WorkOrderSpec(
        "faire_trinkets", "Vespera", (("ore", 3), ("herbs", 2)), fee_copper=500, hours=14, output_kind="gear",
    ),
    "crown_tailor": WorkOrderSpec(
        "crown_tailor", "Odalys", (("herbs", 5),), fee_copper=450, hours=12, output_kind="gear",
    ),
    "crown_tanner": WorkOrderSpec(
        "crown_tanner", "Hobb", (("hides", 4), ("ore", 2)), fee_copper=450, hours=12, output_kind="gear",
    ),
    "taiga_lodge": WorkOrderSpec(
        "taiga_lodge", "Ysolde Kask", (("hides", 4),), fee_copper=400, hours=10, output_kind="gear",
    ),
    "dwarven_forge": WorkOrderSpec(
        "dwarven_forge", "Brokk Ironvein", (("ore", 5),), fee_copper=650, hours=16, output_kind="gear",
        renowned_chance=0.22,
    ),
    "faire_apothecary": WorkOrderSpec(
        "faire_apothecary", "Mireille", (("herbs", 4),), fee_copper=300, hours=8, output_kind="elixirs",
    ),
    "fen_witch": WorkOrderSpec(
        "fen_witch", "Bog-Witch Maren", (("herbs", 4),), fee_copper=350, hours=10, output_kind="elixirs",
        output_pool=(
            "pot_redcap_broth_e", "pot_umbraward_t", "pot_verdantward_t", "pot_nightshade_cloak_t",
            "pot_hush_draught_t", "pot_thornbark_brew_t",
        ),
        home_biome="fen",
    ),
}

_ELIXIR_ORDER_POOL: tuple[str, ...] = (
    "pot_minor_healing_e",
    "pot_hearth_regen_e",
    "pot_swiftfoot_e",
    "pot_arcane_clarity_e",
    "pot_lucky_draught_e",
)


def order_hours(spec: WorkOrderSpec) -> int:
    """Commission time: crafters tied to a `home_biome` work faster from a lush herb pool and slower from a thin one.
    When the Ironvein Compact holds the Guild Moot, ore-based work orders run 10% quicker."""
    hrs = float(spec.hours)
    if spec.home_biome:
        try:
            from core.ecology import active_ecology

            eco = active_ecology()
            ab = 1.0 if eco is None else float(eco.abundance("herb", spec.home_biome))
        except Exception:
            ab = 1.0
        hrs *= max(0.85, min(1.6, 1.0 / max(0.01, ab)))
    if any(g == "ore" for g, _ in spec.inputs):
        try:
            from core.guilds import active_guilds

            g = active_guilds()
            if g is not None and g.active_champion_guild() == "ironvein":
                hrs *= 0.90
        except Exception:
            pass
    return max(1, int(round(hrs)))


def raw_good_of_item(item: Any) -> str | None:
    """Return `'ore'`, `'herbs'`, `'fish'`, `'hides'`, or `'wood'` if `item` is a gathered raw resource, else None."""
    if item is None or bool(getattr(item, "equipped", False)):
        return None
    cat = str(getattr(item, "category", "") or "").lower()
    sub = str(getattr(item, "subtype", "") or "").lower()
    iid = str(getattr(item, "item_id", "") or "")
    if sub == "mineral" or iid.startswith("min_"):
        return "ore"
    if cat == "ingredient" and sub == "herb":
        return "herbs"
    if cat == "ingredient" and sub == "fish":
        return "fish"
    if sub == "hide":
        return "hides"
    if sub == "wood":
        return "wood"
    return None


def _count_raw_in_inventory(inventory: Any) -> dict[str, int]:
    counts = {"ore": 0, "herbs": 0, "fish": 0, "hides": 0, "wood": 0}
    for bag in getattr(inventory, "bags", ()):
        for it in bag.slots:
            g = raw_good_of_item(it)
            if g is not None:
                counts[g] += int(getattr(it, "quantity", 0))
    return counts


def _consume_raw_from_inventory(inventory: Any, good: str, qty: int) -> tuple[bool, int, bool]:
    """Remove `qty` units of `good` from `inventory`, preferring non-shiny first.

    Returns `(ok, total_fair_copper, used_shiny)`.
    """
    needed = int(qty)
    candidates: list[tuple[int, Any, int, Any]] = []
    for bag in getattr(inventory, "bags", ()):
        for idx, it in enumerate(bag.slots):
            if raw_good_of_item(it) == good and int(getattr(it, "quantity", 0)) > 0:
                is_shiny = 1 if str(getattr(it, "item_id", "")).endswith("_shiny") else 0
                candidates.append((is_shiny, bag, idx, it))
    avail = sum(int(it.quantity) for _, _, _, it in candidates)
    if avail < needed:
        return False, 0, False
    candidates.sort(key=lambda row: row[0])
    total_fair = 0
    used_shiny = False
    for is_shiny, bag, idx, it in candidates:
        if needed <= 0:
            break
        take = min(needed, int(it.quantity))
        total_fair += take * max(1, int(getattr(it, "value_copper", 1)))
        if is_shiny:
            used_shiny = True
        it.quantity -= take
        needed -= take
        if it.quantity <= 0:
            bag.remove(idx)
    return True, total_fair, used_shiny


@dataclass
class WorkOrder:
    order_id: int
    shop_id: str
    vendor_name: str
    hours_left: float
    total_hours: float
    used_shiny: bool
    status: str = "in_progress"           # "in_progress" | "ready"
    item_dict: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "shop_id": self.shop_id,
            "vendor_name": self.vendor_name,
            "hours_left": round(max(0.0, float(self.hours_left)), 2),
            "total_hours": round(max(1.0, float(self.total_hours)), 2),
            "used_shiny": bool(self.used_shiny),
            "status": self.status,
            "item_dict": self.item_dict,
        }

    @classmethod
    def from_dict(cls, d: Any) -> WorkOrder | None:
        if not isinstance(d, dict):
            return None
        try:
            return cls(
                order_id=int(d["order_id"]),
                shop_id=str(d["shop_id"]),
                vendor_name=str(d.get("vendor_name", "Crafter")),
                hours_left=max(0.0, float(d.get("hours_left", 0.0))),
                total_hours=max(1.0, float(d.get("total_hours", 12.0))),
                used_shiny=bool(d.get("used_shiny", False)),
                status=str(d.get("status", "in_progress")),
                item_dict=dict(d["item_dict"]) if isinstance(d.get("item_dict"), dict) else None,
            )
        except (KeyError, TypeError, ValueError):
            return None


class WorkOrderSim:
    """Hourly work-order and shortage-bounty manager owned by `EmergenceManager`."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.orders: list[WorkOrder] = []
        self._next_id: int = 1
        self.bounty_cooldowns: dict[str, float] = {}   # shop_id -> hours remaining
        self.completed_orders: int = 0
        self.completed_bounties: int = 0

    def spec_for(self, shop_id: str) -> WorkOrderSpec | None:
        return WORK_ORDER_SPECS.get(str(shop_id or ""))

    def order_for_shop(self, shop_id: str) -> WorkOrder | None:
        for o in self.orders:
            if o.shop_id == shop_id:
                return o
        return None

    def place_order(
        self,
        shop_id: str,
        inventory: Any,
        currency: Any,
        *,
        market: Any | None = None,
    ) -> tuple[WorkOrder | None, str]:
        """Start a crafter work order, consuming raw materials + fee and feeding `market` stock."""
        spec = self.spec_for(shop_id)
        if spec is None:
            return None, "This merchant does not take crafting commissions."
        if self.order_for_shop(shop_id) is not None:
            return None, f"{spec.vendor_name} is already working on an order for you."
        if len(self.orders) >= MAX_ACTIVE_ORDERS:
            return None, f"You already have {MAX_ACTIVE_ORDERS} active commissions."
        if not currency.can_afford(spec.fee_copper):
            return None, f"Commission requires {spec.fee_copper}c crafting fee."

        have = _count_raw_in_inventory(inventory)
        missing = [f"{qty}x {g}" for g, qty in spec.inputs if have.get(g, 0) < qty]
        if missing:
            return None, f"Need {', '.join(missing)} in your pack to commission {spec.vendor_name}."

        used_shiny = False
        for g, qty in spec.inputs:
            ok, _fair, sh = _consume_raw_from_inventory(inventory, g, qty)
            if not ok:
                return None, f"Missing required {g}."
            used_shiny = used_shiny or sh
            if market is not None and hasattr(market, "goods") and g in market.goods:
                market.goods[g].stock += float(qty) * 1.5
        currency.spend(spec.fee_copper)

        hours = order_hours(spec)
        order = WorkOrder(
            order_id=self._next_id,
            shop_id=shop_id,
            vendor_name=spec.vendor_name,
            hours_left=float(hours),
            total_hours=float(hours),
            used_shiny=used_shiny,
        )
        self._next_id += 1
        self.orders.append(order)
        return order, f"Commissioned {spec.vendor_name} ({hours}h) — return later to collect."

    def collect_order(self, shop_id: str, inventory: Any) -> tuple[bool, str, InventoryItem | None]:
        """Collect a finished work order from `shop_id` into `inventory`."""
        order = self.order_for_shop(shop_id)
        if order is None:
            return False, "No active commission with this crafter.", None
        if order.status != "ready" or order.item_dict is None:
            hrs = max(1, int(round(order.hours_left)))
            return False, f"Your order at {order.vendor_name} will be ready in ~{hrs}h.", None
        item = InventoryItem.from_dict(order.item_dict)
        if inventory.add_item(item) is None:
            return False, "Your pack is full — make room to collect your commission.", None
        self.orders.remove(order)
        self.completed_orders += 1
        qty_tag = f"{item.quantity}x " if item.quantity > 1 else ""
        return True, f"Collected {qty_tag}{item.name} from {order.vendor_name}!", item

    def _finish_order(self, order: WorkOrder) -> str:
        spec = self.spec_for(order.shop_id)
        order.status = "ready"
        order.hours_left = 0.0
        inv_item = self._roll_order_item(spec, order.used_shiny) if spec is not None else None
        if inv_item is None:
            fallback = get_item("bolts")
            inv_item = fallback.to_inventory_item(quantity=25, rng=self.rng)
        order.item_dict = inv_item.to_dict()
        return f"{order.vendor_name} finished your commission: {inv_item.name} is ready for pickup."

    def _roll_order_item(self, spec: WorkOrderSpec, used_shiny: bool) -> InventoryItem | None:
        if spec.output_kind == "elixirs":
            choices = [get_item(iid) for iid in (spec.output_pool or _ELIXIR_ORDER_POOL)]
            choices = [c for c in choices if c is not None]
            if choices:
                picked = self.rng.choice(choices)
                return picked.to_inventory_item(quantity=(4 if used_shiny else 3), rng=self.rng)
            return None

        profile = PROFILE_BY_SHOP.get(spec.shop_id)
        if profile is None:
            return None
        eligible = []
        for it in ITEM_CATALOG.values():
            if getattr(it, "stackable", False) or getattr(it, "category", "") not in profile.categories:
                continue
            if profile.armor_classes and getattr(it, "armor_class", "") not in profile.armor_classes:
                continue
            if profile.subtypes and getattr(it, "subtype", "") not in profile.subtypes:
                continue
            if profile.slots and getattr(it, "armor_slot", "") not in profile.slots:
                continue
            eligible.append(it)
        if not eligible:
            return None

        ren_p = spec.renowned_chance + (spec.shiny_renowned_bonus if used_shiny else 0.0)
        renowned = [it for it in eligible if getattr(it, "rarity", None) == ItemRarity.RENOWNED]
        magic = [it for it in eligible if getattr(it, "rarity", None) == ItemRarity.MAGIC]
        if renowned and self.rng.random() < ren_p:
            pool = renowned
        elif magic:
            pool = magic
        else:
            pool = eligible
        picked = self.rng.choice(pool)
        return picked.to_inventory_item(quantity=1, rng=self.rng)

    # --- Shortage Bounties ----------------------------------------------------------------------------------
    def active_bounty(self, shop_id: str, market: Any | None) -> tuple[str, float] | None:
        """If `shop_id` has a raw input currently in shortage (`index >= 1.18`), return `(good, index)`."""
        if market is None or self.bounty_cooldowns.get(shop_id, 0.0) > 0.0:
            return None
        spec = self.spec_for(shop_id)
        if spec is None:
            return None
        best: tuple[str, float] | None = None
        goods = getattr(market, "goods", None)
        if not isinstance(goods, dict):
            return None
        for g, _ in spec.inputs:
            st = goods.get(g)
            idx = float(getattr(st, "index", 1.0)) if st is not None else 1.0
            if idx >= SHORTAGE_THRESHOLD and (best is None or idx > best[1]):
                best = (g, idx)
        return best

    def fulfill_bounty(
        self,
        shop_id: str,
        inventory: Any,
        currency: Any,
        market: Any | None,
        *,
        guilds: Any | None = None,
    ) -> tuple[bool, str, int]:
        """Turn in `BOUNTY_QTY` raw units for a Shortage Bounty, relieving market stock and paying copper."""
        bounty = self.active_bounty(shop_id, market)
        if bounty is None:
            return False, "No active shortage bounty at this shop right now.", 0
        good, idx = bounty
        ok, total_fair, _ = _consume_raw_from_inventory(inventory, good, BOUNTY_QTY)
        if not ok:
            return False, f"You need {BOUNTY_QTY}x {good} in your pack to fill this shortage bounty.", 0
        reward = max(BOUNTY_QTY * 4, int(round(total_fair * idx * BOUNTY_REWARD_MULT)))
        currency.add(reward)
        if market is not None and hasattr(market, "goods") and good in market.goods:
            market.goods[good].stock += float(BOUNTY_QTY) * 2.0
        if guilds is not None and hasattr(guilds, "note_player_deed"):
            guilds.note_player_deed(BOUNTY_DEED_POINTS)
        self.bounty_cooldowns[shop_id] = BOUNTY_COOLDOWN_HOURS
        self.completed_bounties += 1
        spec = self.spec_for(shop_id)
        vname = spec.vendor_name if spec else "Merchant"
        return True, f"Delivered {BOUNTY_QTY}x {good} to {vname} for {reward}c (shortage eased)!", reward

    # --- Hourly tick & persistence --------------------------------------------------------------------------
    def tick_hours(self, dt_game_hours: float) -> list[str]:
        """Advance active work orders and bounty cooldowns; returns completion notices."""
        dt = max(0.0, float(dt_game_hours))
        if dt <= 0.0:
            return []
        notices: list[str] = []
        for order in self.orders:
            if order.status == "in_progress":
                order.hours_left = max(0.0, order.hours_left - dt)
                if order.hours_left <= 0.0:
                    notices.append(self._finish_order(order))
        for sid in list(self.bounty_cooldowns.keys()):
            rem = self.bounty_cooldowns[sid] - dt
            if rem <= 0.0:
                del self.bounty_cooldowns[sid]
            else:
                self.bounty_cooldowns[sid] = rem
        return notices

    def to_dict(self) -> dict[str, Any]:
        return {
            "orders": [o.to_dict() for o in self.orders],
            "next_id": self._next_id,
            "bounty_cooldowns": {str(k): round(float(v), 2) for k, v in self.bounty_cooldowns.items() if v > 0.0},
            "completed_orders": self.completed_orders,
            "completed_bounties": self.completed_bounties,
        }

    def load_dict(self, data: Any) -> None:
        self.orders = []
        self.bounty_cooldowns = {}
        if not isinstance(data, dict):
            return
        try:
            parsed = [WorkOrder.from_dict(r) for r in (data.get("orders") or [])[: MAX_ACTIVE_ORDERS + 2]]
            self.orders = [o for o in parsed if o is not None]
            self._next_id = max([int(data.get("next_id", 1))] + [o.order_id + 1 for o in self.orders])
            raw_cd = data.get("bounty_cooldowns") or {}
            if isinstance(raw_cd, dict):
                self.bounty_cooldowns = {str(k): max(0.0, float(v)) for k, v in raw_cd.items() if float(v) > 0.0}
            self.completed_orders = max(0, int(data.get("completed_orders", 0)))
            self.completed_bounties = max(0, int(data.get("completed_bounties", 0)))
        except (TypeError, ValueError):
            self.orders = []
            self.bounty_cooldowns = {}
