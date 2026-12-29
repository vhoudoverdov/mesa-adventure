"""Engine-agnostic proximity lookup and peer-to-peer trading logic for overworld explorers.

Zero Ursina imports so all offer evaluation, refusal, purse, and atomic swap logic can
be unit-tested headlessly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
import random
from types import SimpleNamespace
from typing import Any, Sequence

from assets.items.quest_items import is_quest_item
from core.card_catalog import note_card_trade
from core.currency import Currency, format_copper
from core.economy import catalog_display_value
from core.inventory import Inventory, InventoryItem, is_paper_doll_item
from core.diagnostics import note_swallowed

EXPLORER_INTERACT_RADIUS: float = 4.2
TRADE_GRID_COLS: int = 5
TRADE_GRID_ROWS: int = 2
TRADE_GRID_SLOTS: int = TRADE_GRID_COLS * TRADE_GRID_ROWS

# Base chance an explorer agrees to open a trade when asked.
TRADE_INIT_ACCEPT_CHANCE: float = 0.72
# Chance an explorer waits for the player to offer something first before putting up their own offer.
EXPLORER_WAIT_FIRST_CHANCE: float = 0.40
# Very rare chance an explorer puts a piece of their currently equipped gear on the table.
EQUIPPED_GEAR_OFFER_CHANCE: float = 0.08
# Chance an explorer who holds a Holographic card shows it off as part of their offer.
HOLO_SHOW_CHANCE: float = 0.25
EQUIPPED_SLOTS: tuple[str, ...] = ("weapon", "offhand", "head", "chest", "legs", "hands", "feet")

TRADE_GEAR_REPLACEMENT_DECLINE_LINES: tuple[str, ...] = (
    "I'm wearing that! I'd need a comparable replacement for the same slot.",
    "Can't part with gear I'm using unless you offer something similar to swap in.",
)

TRADE_GEAR_REQS_DECLINE_LINES: tuple[str, ...] = (
    "I don't have the stats to equip that replacement — I'll keep what I'm wearing.",
    "That piece is a bit beyond my requirements, sorry! I can't swap my equipped gear for it.",
)

TRADE_REFUSAL_LINES: tuple[str, ...] = (
    "Sorry, I'm not looking to trade right now.",
    "Maybe another time — I'm hanging onto my pack for now.",
    "I'd rather keep my gear as-is today, friend.",
    "Not trading at the moment, safe travels out there!",
    "Thanks, but I'm saving these supplies for my next trek.",
)

# After an explorer refuses to open a trade they will not reconsider for 10-15 real minutes (sim seconds), and
# pestering them again while it runs adds more time (capped), so camping an explorer for a lucky roll is pointless.
TRADE_REFUSAL_COOLDOWN_RANGE: tuple[float, float] = (600.0, 900.0)
TRADE_PESTER_EXTENSION: float = 60.0
TRADE_COOLDOWN_MAX: float = 1200.0

TRADE_COOLDOWN_LINES: tuple[str, ...] = (
    "I told you, I'm not trading. Give me some space.",
    "Still no. Ask me again later, friend.",
    "Not now. Stop pestering me about it!",
    "My answer hasn't changed. Maybe come back much later.",
)

TRADE_DECLINE_LINES: tuple[str, ...] = (
    "That's a bit light for what I'm putting up. Got anything else to add?",
    "I'd be taking a loss on that deal — care to sweeten the pot?",
    "Hmm, that doesn't quite match the value of my offer.",
    "Can't agree to that trade as it stands, friend.",
    "I'll have to pass on that balance. Try adding more coin or goods?",
)

TRADE_ACCEPT_LINES: tuple[str, ...] = (
    "Looks fair to me! Pleasure trading with you.",
    "Deal! May those serve you well out on the trails.",
    "I'll gladly take that trade. Good doing business!",
    "Fair exchange — thank you, friend!",
)


def _stable_seed(key: str) -> int:
    return int.from_bytes(hashlib.blake2b(key.encode("utf-8"), digest_size=4).digest(), "little")


def explorer_level(sp: Any, default: int = 1) -> int:
    """Character level of an explorer (`ExplorerGear.char_level`), or `default` when it has no gear."""
    return int(getattr(getattr(sp, "gear", None), "char_level", default) or default)


def ensure_explorer_coin_purse(sp: Any) -> Currency:
    """Ensure `sp.coin_purse` is a `Currency` instance seeded like a vendor purse."""
    purse = getattr(sp, "coin_purse", None)
    if isinstance(purse, Currency):
        return purse
    handle = str(getattr(getattr(sp, "profile", None), "handle", "explorer"))
    lvl = explorer_level(sp)
    rng = random.Random(_stable_seed(f"explorer_purse:{handle}"))
    # Scaled similarly to traveling vendors: modest at low level, healthy at high level.
    base_copper = 350 + lvl * 120 + rng.randint(0, 600)
    purse = Currency(total_copper=base_copper)
    sp.coin_purse = purse
    return purse


def ensure_explorer_resources(sp: Any) -> dict[str, int]:
    """Ensure `sp.resources` is a persistent `item_id -> qty` dict of herbs, fish, alchemy reagents, and hides.

    Weighted toward the explorer's gatherer role in `core.market.GATHERERS` when present.
    """
    existing = getattr(sp, "resources", None)
    if isinstance(existing, dict):
        return existing

    from assets.items.alchemy_items import alchemy_item_catalog
    from assets.items.cooking_items import cooking_item_catalog
    from assets.items.hide_items import HIDE_SPECS
    from assets.items.wood_items import WOOD_SPECS
    from assets.professions.fishing import FISH_CATALOG
    from assets.professions.herbalism import HERB_CATALOG
    from core.market import GATHERERS

    handle = str(getattr(getattr(sp, "profile", None), "handle", "explorer"))
    rng = random.Random(_stable_seed(f"explorer_resources:{handle}"))
    role = GATHERERS.get(handle, ("", 0.0))[0]

    cook_cat = cooking_item_catalog()
    alch_cat = alchemy_item_catalog()

    herb_ids = [f"ing_{h.id}" for h in HERB_CATALOG if f"ing_{h.id}" in cook_cat]
    fish_ids = [f"ing_{f.id}" for f in FISH_CATALOG if f"ing_{f.id}" in cook_cat]
    reagent_ids = [k for k in alch_cat if k.startswith("rg_")]

    stash: dict[str, int] = {}

    def _seed_pool(ids: list[str], picks: int, lo: int, hi: int) -> None:
        if not ids:
            return
        for item_id in rng.sample(ids, k=min(picks, len(ids))):
            stash[item_id] = stash.get(item_id, 0) + rng.randint(lo, hi)

    _seed_pool(herb_ids, 4 if role == "herbs" else 2, 3 if role == "herbs" else 1, 7 if role == "herbs" else 4)
    _seed_pool(fish_ids, 4 if role == "fish" else 2, 3 if role == "fish" else 1, 6 if role == "fish" else 4)
    _seed_pool(reagent_ids, 3 if role == "ore" else 2, 2, 5)
    if role == "hides":  # seeded last, so every other explorer's pack is unchanged
        _seed_pool([s.id for s in HIDE_SPECS], 2, 2, 5)
    if role == "wood":
        _seed_pool([s.id for s in WOOD_SPECS], 2, 2, 5)

    for cid in starting_cards(handle, explorer_level(sp)):
        stash[cid] = stash.get(cid, 0) + 1

    sp.resources = stash
    return stash


def starting_cards(handle: str, level: int) -> list[str]:
    """The 2-4 plain Bestiary Cards an explorer starts with (`core/explorer_cards.py` restocks them, Holos included)."""
    from assets.items.card_items import card_item_id
    from core.explorer_cards import tradeable_species

    card_rng = random.Random(_stable_seed(f"explorer_cards:{handle}"))  # isolated, so resource rolls never shift
    species = tradeable_species(level)
    return [card_item_id(sid) for sid in card_rng.sample(species, k=min(card_rng.randint(2, 4), len(species)))]


def find_nearby_explorer(
    px: float,
    pz: float,
    players: Sequence[Any],
    radius: float = EXPLORER_INTERACT_RADIUS,
) -> Any | None:
    """Return the nearest visible (non-tavern) explorer within `radius`, or `None`."""
    best = None
    best_dist = float(radius)
    for sp in players or ():
        if getattr(sp, "in_tavern", False):
            continue
        dist = math.hypot(float(sp.x) - float(px), float(sp.z) - float(pz))
        if dist <= best_dist:
            best_dist = dist
            best = sp
    return best


def item_trade_value_copper(item: InventoryItem) -> int:
    """Fair trade value of an `InventoryItem` stack in copper.

    Hidden metric: only used to judge offers behind the scenes. It is distinct from the sale price shown on item
    tooltips and must never be displayed to the player.
    """
    qty = max(1, int(getattr(item, "quantity", 1) or 1))
    unit_val = max(0, int(catalog_display_value(item)))
    if unit_val <= 0:
        unit_val = max(0, int(getattr(item, "value_copper", 0) or 0))
    # Apply live emergent CardMarket supply/demand multiplier for Bestiary Cards
    from assets.items.card_items import parse_card_item_id
    from core.card_catalog import card_market_multiplier

    parsed = parse_card_item_id(str(getattr(item, "item_id", "") or ""))
    if parsed is not None:
        unit_val = max(1, int(round(unit_val * card_market_multiplier(parsed[0], holo=parsed[1]))))
    return unit_val * qty


@dataclass
class TradeOffer:
    """One side's offered items and coin in a peer-to-peer trade window."""

    # Player side stores `(source_slot_idx, item)`; explorer side stores `(None, item)`.
    items: list[tuple[int | None, InventoryItem]] = field(default_factory=list)
    copper: int = 0

    def has_offer(self) -> bool:
        return bool(self.items) or int(self.copper) > 0

    def has_item(self) -> bool:
        return bool(self.items)

    def total_value_copper(self) -> int:
        return sum(item_trade_value_copper(it) for _, it in self.items) + max(0, int(self.copper))

    def has_source_slot(self, slot_idx: int) -> bool:
        return any(idx == slot_idx for idx, _ in self.items)

    def clear(self) -> None:
        self.items.clear()
        self.copper = 0


def _is_persistent_resource_id(item_id: str) -> bool:
    return item_id.startswith(("ing_", "rg_", "hide_", "wood_", "card_"))


def _slot_key_for_item(item: Any) -> str | None:
    """Return canonical explorer gear slot (`weapon`/`offhand`/`head`/`chest`/`legs`/`hands`/`feet`) or None."""
    if item is None:
        return None
    cat = str(getattr(item, "category", "") or "").strip().lower()
    sub = str(getattr(item, "subtype", "") or "").strip().lower()
    if cat == "weapon":
        return "weapon"
    if cat == "offhand" or sub == "shield":
        return "offhand"
    if cat == "armor" and sub in ("head", "chest", "legs", "hands", "feet"):
        return sub
    return None


def _roll_equipped_gear_offer(sp: Any, rng: random.Random) -> tuple[str, InventoryItem] | None:
    """Rarely return `(slot_key, equipped_item)` from `sp.gear`."""
    gear = getattr(sp, "gear", None)
    if gear is None or rng.random() >= EQUIPPED_GEAR_OFFER_CHANCE:
        return None
    equipped: list[tuple[str, InventoryItem]] = []
    for slot in EQUIPPED_SLOTS:
        it = gear.equipped(slot)
        if it is not None:
            equipped.append((slot, it))
    if not equipped:
        return None
    return rng.choice(equipped)


def _roll_explorer_resource_offers(
    sp: Any,
    rng: random.Random,
    *,
    max_items: int = 2,
) -> list[InventoryItem]:
    """Pull 1..max_items subsets of persistent resources (herbs, fish, reagents, hides) from `sp.resources`."""
    from assets.items.catalog import get_item

    stash = ensure_explorer_resources(sp)
    available = [(item_id, qty) for item_id, qty in stash.items() if qty > 0]
    if not available:
        return []
    count = rng.randint(1, max(1, min(max_items, len(available))))
    picked: list[InventoryItem] = []
    for item_id, owned_qty in rng.sample(available, k=count):
        spec = get_item(item_id)
        if spec is None or not hasattr(spec, "to_inventory_item"):
            continue
        offer_qty = rng.randint(1, max(1, min(owned_qty, 3)))
        try:
            it = spec.to_inventory_item(quantity=offer_qty, rng=rng)
        except Exception:
            note_swallowed()
            continue
        if it is not None:
            it.quantity = offer_qty
            picked.append(it)
    return picked


def _roll_explorer_ephemeral_items(
    sp: Any,
    rng: random.Random,
    *,
    max_items: int = 1,
) -> list[InventoryItem]:
    """Roll ephemeral non-resource items (potions, weapons, armor, trinkets, etc.) at trade time."""
    from assets.items.alchemy_items import alchemy_item_catalog
    from assets.items.catalog import ITEM_CATALOG
    from core.economy import _rarity_id

    gear_candidates = [
        spec
        for spec in ITEM_CATALOG.values()
        if getattr(spec, "vendor_sold", True) is not False
        and _rarity_id(getattr(spec, "rarity", "common")) in ("common", "magic")
        and str(getattr(spec, "category", "")) in ("consumable", "weapon", "armor", "trinket", "shield", "material", "tool")
        and hasattr(spec, "to_inventory_item")
    ]
    potion_candidates = [
        spec
        for key, spec in alchemy_item_catalog().items()
        if key.startswith("pot_") and not key.endswith("_q") and hasattr(spec, "to_inventory_item")
    ]

    picked: list[InventoryItem] = []
    for _ in range(max_items * 3):
        if len(picked) >= max_items:
            break
        use_potion = bool(potion_candidates) and (not gear_candidates or rng.random() < 0.45)
        pool = potion_candidates if use_potion else gear_candidates
        if not pool:
            break
        spec = rng.choice(pool)
        try:
            it = spec.to_inventory_item(quantity=1, rng=rng)
        except Exception:
            note_swallowed()
            continue
        if it is None:
            continue
        if getattr(it, "stackable", False):
            it.quantity = rng.randint(1, 2)
        picked.append(it)
    return picked


def _roll_holo_offer(sp: Any, rng: random.Random) -> InventoryItem | None:
    """Sometimes an explorer puts the Holographic card they are carrying on the table, on its own."""
    from assets.items.card_items import parse_card_item_id
    from assets.items.catalog import get_item

    holos = [k for k, n in ensure_explorer_resources(sp).items() if n > 0 and (parse_card_item_id(k) or ("", False))[1]]
    if not holos or rng.random() >= HOLO_SHOW_CHANCE:
        return None
    return get_item(rng.choice(holos)).to_inventory_item(quantity=1, rng=rng)


def _roll_explorer_offer_items(
    sp: Any,
    rng: random.Random,
    *,
    max_items: int = 2,
) -> list[InventoryItem]:
    """Roll a natural mix of persistent explorer resources (herbs, fish, reagents) and ephemeral gear/potions."""
    holo = _roll_holo_offer(sp, rng)
    if holo is not None:
        return [holo]
    picked: list[InventoryItem] = []
    # Prefer offering persistent resources (herbs, fish, reagents) most of the time.
    if rng.random() < 0.75:
        res_count = rng.randint(1, max_items)
        picked.extend(_roll_explorer_resource_offers(sp, rng, max_items=res_count))
    remaining = max(0, max_items - len(picked))
    if remaining > 0:
        picked.extend(_roll_explorer_ephemeral_items(sp, rng, max_items=remaining))
    if not picked:
        picked.extend(_roll_explorer_resource_offers(sp, rng, max_items=max_items))
    return picked[:TRADE_GRID_SLOTS]


def roll_trade_initiation(
    sp: Any,
    rng: random.Random | None = None,
    *,
    accept_chance: float = TRADE_INIT_ACCEPT_CHANCE,
) -> tuple[bool, str]:
    """Decide whether an explorer agrees to open a trade dialog; returns `(accepted, line)`."""
    r = rng if rng is not None else random.Random()
    if r.random() < float(accept_chance):
        return True, ""
    return False, r.choice(TRADE_REFUSAL_LINES)


def trade_cooldown_remaining(sp: Any, now: float) -> float:
    """Seconds left before `sp` will consider a trade again (0 when free to ask)."""
    return max(0.0, float(getattr(sp, "trade_cooldown_until", 0.0) or 0.0) - float(now))


def start_trade_cooldown(sp: Any, now: float, rng: random.Random | None = None) -> float:
    """Start the post-refusal cooloff on `sp`; returns its length in seconds."""
    r = rng if rng is not None else random.Random()
    length = r.uniform(*TRADE_REFUSAL_COOLDOWN_RANGE)
    sp.trade_cooldown_until = float(now) + length
    return length


def pester_during_cooldown(sp: Any, now: float, rng: random.Random | None = None) -> str:
    """Player asked again mid-cooloff: extend it (capped) and return the explorer's irritated line."""
    r = rng if rng is not None else random.Random()
    until = float(now) + min(TRADE_COOLDOWN_MAX, trade_cooldown_remaining(sp, now) + TRADE_PESTER_EXTENSION)
    sp.trade_cooldown_until = until
    return r.choice(TRADE_COOLDOWN_LINES)


class TownsfolkTrader:
    """Duck-typed stand-in for an explorer, so a townsperson can barter from their own pack in the trade window.

    Keep one per NPC for the session: it holds their purse, pack and refusal cooldown.
    """

    gear = None
    in_tavern = False

    def __init__(self, npc: Any) -> None:
        self.npc = npc
        self.profile = SimpleNamespace(handle=npc.name)
        self.interact_hold_until: float = 0.0

    @property
    def x(self) -> float:
        return self.npc.x

    @property
    def z(self) -> float:
        return self.npc.z


class ExplorerTradeSession:
    """Two-sided peer-to-peer trade session between the player and a roaming explorer."""

    def __init__(
        self,
        explorer: Any,
        player_inventory: Inventory,
        player_currency: Currency,
        *,
        rng: random.Random | None = None,
        explorer_items: Sequence[InventoryItem] | None = None,
        explorer_copper: int | None = None,
        card_stock: Any = None,
    ) -> None:
        self.explorer = explorer
        self.explorer_name = str(getattr(getattr(explorer, "profile", None), "handle", "Explorer"))
        self.explorer_purse: Currency = ensure_explorer_coin_purse(explorer)
        self.explorer_resources: dict[str, int] = ensure_explorer_resources(explorer)
        self.card_stock = card_stock  # `emergence.explorer_cards`: restocks the cards and remembers trades
        if card_stock is not None:
            level = explorer_level(explorer)
            card_stock.sync(self.explorer_name, level, self.explorer_resources, starting_cards(self.explorer_name, level))
        self.player_inventory = player_inventory
        self.player_currency = player_currency
        self.rng = rng if rng is not None else random.Random()

        self.player_offer = TradeOffer()
        self.explorer_offer = TradeOffer()
        self._offered_equipped_slots: dict[str, InventoryItem] = {}
        self.player_confirmed: bool = False
        self.explorer_confirmed: bool = False
        self.completed: bool = False
        self.explorer_waiting: bool = False
        self._explicit_explorer_copper: int | None = explorer_copper
        self.status_message: str = "Add items or coin, then confirm when ready."

        gear = getattr(explorer, "gear", None)
        if explorer_items is not None:
            for it in list(explorer_items)[:TRADE_GRID_SLOTS]:
                self.explorer_offer.items.append((None, it))
                if gear is not None:
                    for slot in EQUIPPED_SLOTS:
                        if gear.equipped(slot) is it:
                            self._offered_equipped_slots[slot] = it
                            break
            self._populate_explorer_copper(explorer_copper)
        elif self.rng.random() < EXPLORER_WAIT_FIRST_CHANCE:
            self.explorer_waiting = True
            self.status_message = f"{self.explorer_name} is waiting to see what you offer first..."
        else:
            self._populate_explorer_offer()

    def _populate_explorer_copper(self, explorer_copper: int | None = None) -> None:
        if explorer_copper is not None:
            self.explorer_offer.copper = max(0, min(int(explorer_copper), self.explorer_purse.total_copper))
        elif not self.explorer_offer.items and self.explorer_purse.total_copper > 0:
            self.explorer_offer.copper = min(
                self.explorer_purse.total_copper,
                max(10, self.explorer_purse.total_copper // 4),
            )
        elif self.explorer_purse.total_copper >= 50 and self.rng.random() < 0.35:
            cap = min(200, max(20, self.explorer_purse.total_copper // 5))
            self.explorer_offer.copper = self.rng.randint(10, cap)

    def _populate_explorer_offer(self) -> None:
        eq_pick = _roll_equipped_gear_offer(self.explorer, self.rng)
        if eq_pick is not None:
            eq_slot, eq_item = eq_pick
            self._offered_equipped_slots[eq_slot] = eq_item
            self.explorer_offer.items.append((None, eq_item))
        remaining_items = max(1 if not self.explorer_offer.items else 0, 2 - len(self.explorer_offer.items))
        if remaining_items > 0:
            rolled = _roll_explorer_offer_items(self.explorer, self.rng, max_items=remaining_items)
            for it in rolled:
                self.explorer_offer.items.append((None, it))
        self._populate_explorer_copper(self._explicit_explorer_copper)

    def _maybe_reveal_explorer_offer(self) -> bool:
        """If the explorer was waiting for the player to go first, put up their offer now."""
        if self.explorer_waiting and self.player_offer.has_offer():
            self.explorer_waiting = False
            self._populate_explorer_offer()
            self.status_message = f"{self.explorer_name} puts up an offer."
            return True
        return False

    def _reset_confirmations(self) -> None:
        self.player_confirmed = False
        self.explorer_confirmed = False

    def add_player_slot(self, slot_idx: int) -> tuple[bool, str]:
        """Add an unequipped item from the player's active bag to the player's offer."""
        if self.completed:
            return False, "Trade already completed."
        if len(self.player_offer.items) >= TRADE_GRID_SLOTS:
            return False, "Your offer grid is full."
        if self.player_offer.has_source_slot(slot_idx):
            return False, "That item is already in your offer."
        slots = self.player_inventory.active_bag.slots
        if slot_idx < 0 or slot_idx >= len(slots):
            return False, "Invalid inventory slot."
        item = slots[slot_idx]
        if item is None:
            return False, "No item in that slot."
        if getattr(item, "equipped", False):
            return False, "Unequip that item before offering it."
        if is_quest_item(item):
            return False, f"{item.name} is not something you can trade."
        self.player_offer.items.append((slot_idx, item))
        self._reset_confirmations()
        if not self._maybe_reveal_explorer_offer():
            self.status_message = f"Added {item.name} to your offer."
        return True, self.status_message

    def remove_player_offer(self, offer_idx: int) -> tuple[bool, str]:
        """Remove an item from the player's offer by index."""
        if self.completed:
            return False, "Trade already completed."
        if offer_idx < 0 or offer_idx >= len(self.player_offer.items):
            return False, "Invalid offer slot."
        _, item = self.player_offer.items.pop(offer_idx)
        self._reset_confirmations()
        self.status_message = f"Removed {item.name} from your offer."
        return True, self.status_message

    def set_player_copper(self, copper_amount: int) -> tuple[bool, str]:
        """Set the player's offered coin (clamped to `[0, player_currency.total_copper]`)."""
        if self.completed:
            return False, "Trade already completed."
        amt = max(0, min(int(copper_amount), self.player_currency.total_copper))
        self.player_offer.copper = amt
        self._reset_confirmations()
        if not self._maybe_reveal_explorer_offer():
            self.status_message = f"Offering {format_copper(amt)}." if amt > 0 else "Cleared coin offer."
        return True, self.status_message

    def adjust_player_copper(self, delta_copper: int) -> tuple[bool, str]:
        return self.set_player_copper(self.player_offer.copper + int(delta_copper))

    def can_confirm(self) -> bool:
        """True when both sides have at least one item or coin offered."""
        return (
            not self.completed
            and self.player_offer.has_offer()
            and self.explorer_offer.has_offer()
        )

    def _find_equipped_replacements(self) -> tuple[dict[str, InventoryItem] | None, str]:
        """Match each offered equipped piece with a comparable, equippable replacement from `player_offer`."""
        if not self._offered_equipped_slots:
            return {}, ""
        from core.item_requirements import get_item_requirements, unmet_requirements

        gear = getattr(self.explorer, "gear", None)
        lvl = int(gear.char_level() if callable(getattr(gear, "char_level", None)) else getattr(gear, "char_level", 99)) if gear is not None else 99
        stats = (gear.stat_totals() if callable(getattr(gear, "stat_totals", None)) else getattr(gear, "stat_totals", {})) if gear is not None else {}
        used_indices: set[int] = set()
        matches: dict[str, InventoryItem] = {}

        for eq_slot, eq_item in self._offered_equipped_slots.items():
            eq_val = item_trade_value_copper(eq_item)
            min_val = int(eq_val * 0.70)
            found_same_slot = False
            best_idx: int | None = None
            best_item: InventoryItem | None = None
            unmet_found = False

            for i, (_, p_item) in enumerate(self.player_offer.items):
                if i in used_indices:
                    continue
                if _slot_key_for_item(p_item) != eq_slot:
                    continue
                found_same_slot = True
                if gear is not None:
                    req = get_item_requirements(p_item)
                    if unmet_requirements(req, lvl, stats):
                        unmet_found = True
                        continue
                if item_trade_value_copper(p_item) >= min_val:
                    best_idx = i
                    best_item = p_item
                    break

            if best_item is None or best_idx is None:
                if found_same_slot and unmet_found:
                    return None, self.rng.choice(TRADE_GEAR_REQS_DECLINE_LINES)
                return None, self.rng.choice(TRADE_GEAR_REPLACEMENT_DECLINE_LINES)
            used_indices.add(best_idx)
            matches[eq_slot] = best_item

        return matches, ""

    def evaluate_explorer_acceptance(self, rng: random.Random | None = None) -> tuple[bool, str]:
        """Compare offer values (and equipped-gear replacement/stat requirements); may politely decline."""
        r = rng if rng is not None else self.rng
        matches, gear_err = self._find_equipped_replacements()
        if matches is None:
            return False, gear_err
        p_val = self.player_offer.total_value_copper()
        e_val = self.explorer_offer.total_value_copper()
        if e_val <= 0:
            return True, r.choice(TRADE_ACCEPT_LINES)
        ratio = p_val / float(e_val)
        if ratio >= 0.95:
            return True, r.choice(TRADE_ACCEPT_LINES)
        if ratio >= 0.78 and r.random() < 0.35:
            return True, r.choice(TRADE_ACCEPT_LINES)
        return False, r.choice(TRADE_DECLINE_LINES)

    def _can_player_fit_explorer_items(self) -> bool:
        """Simulate whether the player's active bag can hold the incoming items after removing offered ones."""
        bag = self.player_inventory.active_bag
        slots = bag.slots[: bag.base_capacity]
        offered_indices = {idx for idx, _ in self.player_offer.items if idx is not None}
        empty_after = sum(
            1
            for i, it in enumerate(slots)
            if it is None or i in offered_indices or (bag.paper_doll and is_paper_doll_item(it))
        )
        return empty_after >= len(self.explorer_offer.items)

    def execute_trade(self) -> tuple[bool, str]:
        """Atomically transfer offered items and coin between player and explorer."""
        if self.completed:
            return False, "Trade already completed."
        if not self.can_confirm():
            return False, "Both sides must offer something before trading."
        if not self.player_currency.can_afford(self.player_offer.copper):
            return False, "You don't have enough coin for that offer."
        if not self.explorer_purse.can_afford(self.explorer_offer.copper):
            return False, f"{self.explorer_name} no longer has enough coin."
        slots = self.player_inventory.active_bag.slots
        for idx, expected_item in self.player_offer.items:
            if idx is None or idx < 0 or idx >= len(slots) or slots[idx] is not expected_item:
                return False, "Your offered items changed — please re-add them."
            if getattr(expected_item, "equipped", False):
                return False, "Unequip offered items before confirming."
        if not self._can_player_fit_explorer_items():
            return False, "Not enough space in your pack for that trade."

        # Validate equipped-gear replacements if any offered explorer item is currently equipped.
        eq_matches, gear_err = self._find_equipped_replacements()
        if eq_matches is None:
            return False, gear_err

        # Remove player's offered items first, then place explorer's items.
        for idx, _ in self.player_offer.items:
            if idx is not None:
                self.player_inventory.remove_slot(idx)
        for _, it in self.explorer_offer.items:
            if any(it is eq_it for eq_it in self._offered_equipped_slots.values()):
                it.equipped = False
            self.player_inventory.add_item(it)

        # Unequip traded-away gear from the explorer and equip the replacement piece(s).
        gear = getattr(self.explorer, "gear", None)
        if gear is not None and eq_matches:
            for eq_slot, eq_item in self._offered_equipped_slots.items():
                eq_slots = gear.inventory.active_bag.slots
                for gi, slot_it in enumerate(eq_slots):
                    if slot_it is eq_item:
                        gear.inventory.remove_slot(gi)
                        break
                replacement = eq_matches.get(eq_slot)
                if replacement is not None:
                    replacement.equipped = False
                    add_idx = gear.inventory.add_item(replacement)
                    if add_idx is not None:
                        gear.inventory.equip_slot(add_idx)
            gear.sync()

        # Deduct traded persistent resources from the explorer's stash and absorb any the player gave.
        for _, it in self.explorer_offer.items:
            if _is_persistent_resource_id(it.item_id) and it.item_id in self.explorer_resources:
                rem = max(0, int(self.explorer_resources[it.item_id]) - max(1, int(it.quantity or 1)))
                if rem > 0:
                    self.explorer_resources[it.item_id] = rem
                else:
                    self.explorer_resources.pop(it.item_id, None)
        for _, it in self.player_offer.items:
            if _is_persistent_resource_id(it.item_id):
                self.explorer_resources[it.item_id] = (
                    int(self.explorer_resources.get(it.item_id, 0)) + max(1, int(it.quantity or 1))
                )

        if self.card_stock is not None:
            self.card_stock.capture(self.explorer_name, self.explorer_resources)

        if self.player_offer.copper > 0:
            self.player_currency.spend(self.player_offer.copper)
            self.explorer_purse.add(self.player_offer.copper)
        if self.explorer_offer.copper > 0:
            self.explorer_purse.spend(self.explorer_offer.copper)
            self.player_currency.add(self.explorer_offer.copper)

        from assets.items.card_items import parse_card_item_id

        for offer, sold in ((self.player_offer, True), (self.explorer_offer, False)):
            for _, it in offer.items:
                card = parse_card_item_id(it.item_id)
                if card is not None:
                    note_card_trade(card[0], sold_by_player=sold, quantity=max(1, int(it.quantity or 1)))

        self.completed = True
        self.status_message = f"Trade with {self.explorer_name} complete!"
        return True, self.status_message

    def player_press_confirm(self, rng: random.Random | None = None) -> tuple[str, str]:
        """Handle player clicking Confirm. Returns `(outcome, message)`.

        Outcomes:
        - `"blocked"`: cannot confirm yet (empty side) or bag/coin check failed
        - `"declined"`: explorer refused the current offer balance
        - `"completed"`: both sides confirmed and items/coin swapped
        """
        if not self.can_confirm():
            msg = "Both sides need to offer at least one item or coin."
            self.status_message = msg
            return "blocked", msg

        self.player_confirmed = True
        if not self.explorer_confirmed:
            ok, line = self.evaluate_explorer_acceptance(rng=rng)
            if not ok:
                self.explorer_confirmed = False
                self.player_confirmed = False
                self.status_message = line
                return "declined", line
            self.explorer_confirmed = True

        swapped, swap_msg = self.execute_trade()
        if not swapped:
            self.player_confirmed = False
            self.explorer_confirmed = False
            self.status_message = swap_msg
            return "blocked", swap_msg
        return "completed", swap_msg
