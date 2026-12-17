"""Merchant dialogue and read-only 5x5 grid Shop UI for the Grand Merchant Faire."""
from __future__ import annotations

import math
import random
from typing import Callable

from core.currency import Currency, format_copper
from core.economy import staff_recharge_cost_per_charge, vendor_buy_unit_price, vendor_sell_unit_price
from core.inventory import MAX_STACK_SIZE, Inventory, InventoryItem, SplitStackInput

MERCHANT_PAGE_SIZE: int = 25


def vendor_bundle_size(item: InventoryItem | None) -> int:
    """Return the fixed bundle quantity sold per merchant purchase (`50` for ammo bundles, `1` otherwise)."""
    if item is None:
        return 1
    if (item.category or "").strip().lower() == "ammo":
        if int(getattr(item, "quantity", 1)) > 1:
            return int(item.quantity)
        try:
            from assets.items import get_item

            cat = get_item(item.item_id)
            if cat is not None:
                return max(1, int(getattr(cat, "vendor_bundle_size", 50)))
        except Exception:
            pass
        return 50
    return 1


def vendor_offer_price_copper(item: InventoryItem | None) -> int:
    """Return the copper price of a single merchant shelf offer (vendor buy price * `vendor_bundle_size`)."""
    if item is None:
        return 0
    return vendor_buy_unit_price(item) * vendor_bundle_size(item)


def get_weapon_merchant_stock(rng: random.Random | None = None) -> list[InventoryItem]:
    """Return the Weapons Merchant's stock: physical blades/ranged/ammo plus 5 lower-rarity maces at a time."""
    from assets.items import ITEM_CATALOG, VENDOR_MACE_STOCK_COUNT, ItemRarity

    r = rng or random
    stock: list[InventoryItem] = []
    mace_pool = []
    for item in ITEM_CATALOG.values():
        if item.category == "weapon" and item.subtype in ("sword", "dagger", "axe", "crossbow", "bow", "slingshot"):
            if not getattr(item, "vendor_sold", True):
                continue  # Renowned / Sacred catalog swords are drop-only
            stock.append(item.to_inventory_item(rng=r))
        elif item.category == "weapon" and item.subtype == "mace" and bool(getattr(item, "vendor_sold", False)):
            mace_pool.append(item)
        elif item.category == "ammo":
            bundle_sz = max(1, int(getattr(item, "vendor_bundle_size", 50)))
            stock.append(item.to_inventory_item(quantity=bundle_sz, rng=r))

    # Weighted sample without replacement of up to 5 lower-rarity maces (heavily favoring Common over Magic)
    remaining = list(mace_pool)
    picked_maces = []
    for _ in range(min(VENDOR_MACE_STOCK_COUNT, len(remaining))):
        weights = [3.5 if it.rarity == ItemRarity.COMMON else 1.0 for it in remaining]
        tot = sum(weights)
        pick = r.uniform(0.0, tot)
        acc = 0.0
        idx = len(remaining) - 1
        for i, w in enumerate(weights):
            acc += w
            if pick <= acc:
                idx = i
                break
        picked_maces.append(remaining.pop(idx))
    for m_it in picked_maces:
        stock.append(m_it.to_inventory_item(rng=r))
    return stock


def get_armor_merchant_stock() -> list[InventoryItem]:
    """Return the Armor Merchant's stock: all defined Armor pieces plus the 5 vendor-stocked Shields."""
    from assets.items import ITEM_CATALOG

    return [
        item.to_inventory_item()
        for item in ITEM_CATALOG.values()
        if item.category == "armor" or (item.category == "shield" and bool(getattr(item, "vendor_sold", False)))
    ]


def get_trinket_merchant_stock() -> list[InventoryItem]:
    """Return the Trinket Merchant's stock: all Faire Trinkets (Common, Magic & Renowned; excluding boss-only relics)."""
    from assets.items import ITEM_CATALOG

    return [
        item.to_inventory_item()
        for item in ITEM_CATALOG.values()
        if item.category == "trinket" and item.id != "fragment_of_a_dead_star"
    ]


def get_apothecary_merchant_stock() -> list[InventoryItem]:
    """Return the Apothecary's stock: all defined Consumable items (potions, salves, balms) in `ITEM_CATALOG` plus the Alchemy reagents (vials, solvents, catalysts)."""
    from assets.items import ITEM_CATALOG

    from assets.items.alchemy_items import alchemy_item_catalog
    from assets.professions.alchemy import VENDOR_REAGENT_IDS

    stock = [
        item.to_inventory_item()
        for item in ITEM_CATALOG.values()
        if item.category == "consumable"
    ]
    # Alchemy coin sinks: empty vials, solvents and catalysts (monster-drop reagents are never sold).
    reagents = alchemy_item_catalog()
    stock.extend(reagents[rid].to_inventory_item() for rid in VENDOR_REAGENT_IDS)
    return stock


def get_magic_weapon_merchant_stock() -> list[InventoryItem]:
    """Return the Magic Weapons Merchant's stock: all defined Staves in `ITEM_CATALOG`."""
    from assets.items import ITEM_CATALOG

    return [
        item.to_inventory_item()
        for item in ITEM_CATALOG.values()
        if item.category == "weapon" and item.subtype == "staff"
    ]


def get_merchant_stock(shop_id: str, rng: random.Random | None = None) -> list[InventoryItem]:
    """Resolve a merchant's full stock list by `shop_id`."""
    if shop_id == "faire_armor":
        return get_armor_merchant_stock()
    if shop_id == "faire_trinkets":
        return get_trinket_merchant_stock()
    if shop_id in ("faire_apothecary", "alpine_hermit"):
        return get_apothecary_merchant_stock()
    if shop_id == "faire_magic_weapons":
        return get_magic_weapon_merchant_stock()
    return get_weapon_merchant_stock(rng=rng)


def recharge_player_staves(
    inventory: Inventory,
    currency: Currency,
    merchant_purse: Currency | None = None,
    copper_per_charge: int | None = None,
) -> tuple[bool, str, int]:
    """Recharge all depleted magic staves in `inventory`.

    By default each stave refills at `staff_recharge_cost_per_charge` (a full refill is ~5% of its value);
    pass `copper_per_charge` to force a flat per-charge price.

    Engine-agnostic and unit-testable. Returns `(ok, message, total_charges_restored)`.
    """
    depleted = inventory.get_depleted_charged_items()
    if not depleted:
        return False, "All of your magic staves are already fully charged!", 0

    missing_total = sum(max(0, int(it.max_charges) - int(it.charges)) for it in depleted)
    if copper_per_charge is not None:
        cost = max(0, missing_total * max(0, int(copper_per_charge)))
    else:
        cost = sum(
            max(0, int(it.max_charges) - int(it.charges))
            * staff_recharge_cost_per_charge(int(it.value_copper), int(it.max_charges))
            for it in depleted
        )
    if cost > 0 and not currency.can_afford(cost):
        return (
            False,
            f"Not enough coin! Recharging {missing_total} charge(s) costs {format_copper(cost)} (you have {currency.format_short()}).",
            0,
        )

    if cost > 0:
        currency.spend(cost)
        if merchant_purse is not None:
            merchant_purse.add(cost)

    restored_total = 0
    for it in depleted:
        restored_total += it.recharge_full()

    stave_word = "stave" if len(depleted) == 1 else "staves"
    cost_str = f" for {format_copper(cost)}" if cost > 0 else ""
    return (
        True,
        f"Recharged {len(depleted)} {stave_word} (+{restored_total} charges){cost_str}!",
        restored_total,
    )


def paginate_merchant_stock(
    stock: list[InventoryItem],
    page: int,
    page_size: int = MERCHANT_PAGE_SIZE,
) -> tuple[list[InventoryItem], int, int]:
    """Slice a vendor's stock into a 0-indexed page of at most `page_size` items.

    Returns `(page_items, clamped_page, total_pages)`.
    """
    sz = max(1, int(page_size))
    total_pages = max(1, int(math.ceil(len(stock) / float(sz))))
    clamped = max(0, min(total_pages - 1, int(page)))
    start = clamped * sz
    return stock[start : start + sz], clamped, total_pages


def is_bulk_purchasable_item(item: InventoryItem | None) -> bool:
    """True for variable-quantity vendor wares (e.g. potions) that use the 1..99 quantity-split purchase UI.

    Fixed-size vendor bundles (such as 50-round Bolt bundles) are purchased in whole bundles rather than arbitrary unit counts.
    """
    if item is None or vendor_bundle_size(item) > 1:
        return False
    return bool(item.stackable or (item.category or "").strip().lower() == "consumable")


def inventory_capacity_for_item(inventory: Inventory, item: InventoryItem) -> int:
    """Return how many unit instances of `item` can fit into `inventory.active_bag` without overflow."""
    slots = inventory.active_bag.slots
    empty_slots = sum(1 for s in slots if s is None)
    if item.stackable:
        partial_room = sum(
            MAX_STACK_SIZE - s.quantity
            for s in slots
            if s is not None and s.stackable and s.item_id == item.item_id and s.quantity < MAX_STACK_SIZE
        )
        return partial_room + empty_slots * MAX_STACK_SIZE
    return empty_slots


def max_purchasable_quantity(
    item: InventoryItem,
    inventory: Inventory,
    currency: Currency,
) -> int:
    """Return the max single-transaction purchase count the player can afford and fit."""
    cap = inventory_capacity_for_item(inventory, item)
    bundle_sz = vendor_bundle_size(item)
    offer_cost = vendor_offer_price_copper(item)
    if not is_bulk_purchasable_item(item):
        can_pay = True if offer_cost <= 0 else currency.can_afford(offer_cost)
        return 1 if (cap >= bundle_sz and can_pay) else 0
    unit_cost = vendor_buy_unit_price(item)
    affordable = cap if unit_cost <= 0 else (currency.total_copper // unit_cost)
    return max(0, min(MAX_STACK_SIZE, cap, affordable))


def purchase_merchant_item(
    item: InventoryItem,
    inventory: Inventory,
    currency: Currency,
    merchant_purse: Currency | None = None,
    quantity: int = 1,
) -> tuple[bool, str]:
    """Attempt to purchase `quantity` offers of `item` from a merchant into `inventory`, deducting from `currency`.

    For fixed-bundle ammo wares (e.g. Bolts sold in bundles of 50), each `quantity=1` purchase adds
    `50` units at `50 * vendor_buy_unit_price`. If `merchant_purse` is provided, the merchant's purse receives payment.
    Engine-agnostic and unit-testable. Returns `(ok, message)`.
    """
    qty = int(quantity)
    if qty <= 0:
        return False, "Purchase cancelled."

    bundle_sz = vendor_bundle_size(item)
    total_units = qty * bundle_sz
    unit_cost = vendor_buy_unit_price(item)
    total_cost = unit_cost * total_units
    if not currency.can_afford(total_cost):
        qty_lbl = f"{total_units}x {item.name}" if total_units > 1 else item.name
        return (
            False,
            f"Not enough coin! {qty_lbl} costs {format_copper(total_cost)} (you have {currency.format_short()}).",
        )

    cap = inventory_capacity_for_item(inventory, item)
    if cap <= 0:
        return False, "Your backpack is full! Free up an inventory slot first."
    if total_units > cap:
        return False, f"Your backpack only has room for {cap}x {item.name}!"

    if item.stackable:
        bought = InventoryItem.from_dict(item.to_dict())
        bought.equipped = False
        bought.quantity = total_units
        slot_idx = inventory.add_item(bought)
        if slot_idx is None:
            return False, "Your backpack is full! Free up an inventory slot first."
    else:
        for _ in range(total_units):
            bought = InventoryItem.from_dict(item.to_dict())
            bought.equipped = False
            if inventory.add_item(bought) is None:
                return False, "Your backpack is full! Free up an inventory slot first."

    currency.spend(total_cost)
    if merchant_purse is not None:
        merchant_purse.add(total_cost)
    if total_units > 1:
        return True, f"Purchased {total_units}x {item.name} for {format_copper(total_cost)}!"
    return True, f"Purchased {item.name} for {format_copper(total_cost)}!"


def sell_item_to_merchant(
    slot_idx: int,
    inventory: Inventory,
    player_currency: Currency,
    merchant_purse: Currency,
    merchant_name: str = "Merchant",
    quantity: int = 1,
) -> tuple[bool, str, InventoryItem | None]:
    """Attempt to sell `quantity` units (default 1) of the item at `slot_idx` from `inventory` to a merchant.

    Succeeds only if the item has value > 0 and `merchant_purse` can afford it.
    Engine-agnostic and unit-testable. Returns `(ok, message, sold_item)`.
    """
    item = inventory.get_slot(slot_idx)
    if item is None:
        return False, "No item in that slot to sell.", None
    unit_price = vendor_sell_unit_price(item)
    if unit_price <= 0:
        return False, f"{item.name} has no coin value.", None
    quantity = max(1, int(quantity))
    if not item.stackable:
        quantity = 1
    quantity = min(quantity, max(1, int(item.quantity)))
    sell_price = unit_price * quantity
    if not merchant_purse.can_afford(sell_price):
        return (
            False,
            f"{merchant_name} doesn't have enough coin! (Needs {format_copper(sell_price)}, has {merchant_purse.format_short()})",
            None,
        )
    if item.stackable and item.quantity > quantity:
        item.quantity -= quantity
        sold = InventoryItem.from_dict(item.to_dict())
        sold.quantity = quantity
    else:
        sold = inventory.remove_slot(slot_idx)
        if sold is None:
            return False, "Could not remove item from backpack.", None
    merchant_purse.spend(sell_price)
    player_currency.add(sell_price)
    sold_lbl = f"{quantity}x {sold.name}" if quantity > 1 else sold.name
    return True, f"Sold {sold_lbl} to {merchant_name} for {format_copper(sell_price)}!", sold


def _ui_layer(ent, order: int):
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class MerchantDialogUI:
    """Compact dialog when speaking with a Faire Merchant (Browse Wares / Speak / Farewell)."""

    def __init__(
        self,
        on_browse: Callable[[], None],
        on_talk: Callable[[], None],
        on_close: Callable[[], None] | None = None,
        on_recharge: Callable[[], None] | None = None,
    ) -> None:
        from ursina import Entity, camera, color
        from ui.theme import ThemedText as Text

        self._on_browse = on_browse
        self._on_talk = on_talk
        self._on_close = on_close
        self._on_recharge = on_recharge
        self.is_open: bool = False
        self._show_recharge: bool = False
        self.merchant_name: str = "Master Garrick"
        self.merchant_title: str = "Weapons Merchant"

        self.root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, 0.0, -0.18),
                scale=(2.2, 1.2),
                color=color.rgba32(8, 10, 16, 148),
            ),
            120,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.20),
                scale=(0.68, 0.44),
                color=color.rgba32(150, 108, 58, 245),
            ),
            122,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.21),
                scale=(0.65, 0.41),
                color=color.rgba32(107, 79, 54, 252),
            ),
            124,
        )
        self.title_text = _ui_layer(
            Text(
                parent=self.root,
                text="MASTER GARRICK  —  WEAPONS MERCHANT",
                origin=(0, 0),
                position=(0.0, 0.145, -0.25),
                scale=0.80,
                color=color.rgb32(246, 206, 108),
                use_tags=False,
            ),
            130,
        )
        self.sub_text = _ui_layer(
            Text(
                parent=self.root,
                text="Finest blades from across the realm! Care to see my wares?",
                origin=(0, 0),
                position=(0.0, 0.088, -0.25),
                scale=0.60,
                color=color.rgb32(241, 228, 196),
                use_tags=False,
            ),
            130,
        )

        # Button 1: Browse Wares
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, 0.008, -0.24),
                scale=(0.52, 0.062),
                color=color.rgba32(138, 44, 48, 246),
                on_click=self._handle_browse,
            ),
            128,
        )
        self.browse_btn_text = _ui_layer(
            Text(
                parent=self.root,
                text="[1]  Show me your wares  (Browse Swords)",
                origin=(0, 0),
                position=(0.0, 0.008, -0.26),
                scale=0.66,
                color=color.rgb32(255, 240, 204),
                use_tags=False,
            ),
            132,
        )

        # Button 2: Speak with Merchant
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, -0.070, -0.24),
                scale=(0.52, 0.056),
                color=color.rgba32(74, 53, 36, 242),
                on_click=self._handle_talk,
            ),
            128,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="[2]  Chat about the Faire",
                origin=(0, 0),
                position=(0.0, -0.070, -0.26),
                scale=0.62,
                color=color.rgb32(241, 228, 196),
                use_tags=False,
            ),
            132,
        )

        # Optional Button 3: Recharge Magic Staves (shown for Magic Weapons Merchant)
        self.recharge_btn = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, -0.132, -0.24),
                scale=(0.52, 0.052),
                color=color.rgba32(130, 92, 50, 244),
                on_click=self._handle_recharge,
                enabled=False,
            ),
            128,
        )
        self.recharge_btn_text = _ui_layer(
            Text(
                parent=self.root,
                text="[3]  Recharge magic staves  (~5% of value)",
                origin=(0, 0),
                position=(0.0, -0.132, -0.26),
                scale=0.60,
                color=color.rgb32(241, 228, 196),
                use_tags=False,
                enabled=False,
            ),
            132,
        )

        # Button 4: Leave
        self.leave_btn = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, -0.144, -0.24),
                scale=(0.30, 0.048),
                color=color.rgba32(88, 64, 44, 235),
                on_click=self.close,
            ),
            128,
        )
        self.leave_btn_text = _ui_layer(
            Text(
                parent=self.root,
                text="[Esc]  Farewell",
                origin=(0, 0),
                position=(0.0, -0.144, -0.26),
                scale=0.58,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            132,
        )

    def open(
        self,
        merchant_name: str = "Master Garrick",
        merchant_title: str = "Weapons Merchant",
        shop_id: str = "faire_weapons",
    ) -> None:
        self.merchant_name = merchant_name
        self.merchant_title = merchant_title
        self.title_text.text = f"{merchant_name.upper()}  —  {merchant_title.upper()}"
        if shop_id == "faire_armor":
            self.sub_text.text = "Cloth, leather, and forged steel plate! Care to inspect my armor?"
            self.browse_btn_text.text = "[1]  Show me your wares  (Browse Armor)"
        elif shop_id == "faire_trinkets":
            self.sub_text.text = "Amulets, scarabs, and lucky pocket charms! Care to see my trinkets?"
            self.browse_btn_text.text = "[1]  Show me your wares  (Browse Trinkets)"
        elif shop_id == "faire_apothecary":
            self.sub_text.text = "Freshly brewed potions and healing draughts! Care to see my wares?"
            self.browse_btn_text.text = "[1]  Show me your wares  (Browse Potions)"
        elif shop_id == "alpine_hermit":
            self.sub_text.text = "Warm your hands by the fire! I keep a few Healing Potions for mountain travelers."
            self.browse_btn_text.text = "[1]  Show me your supplies  (Browse Potions)"
        elif shop_id == "faire_magic_weapons":
            self.sub_text.text = "Wooden and enchanted staves, plus arcane recharging for spent foci!"
            self.browse_btn_text.text = "[1]  Show me your wares  (Browse Staves)"
        elif shop_id == "faire_mercenaries":
            self.sub_text.text = "Sworn sellswords ready to march into the tombs at your side!"
            self.browse_btn_text.text = "[1]  Browse mercenaries for hire"
        else:
            self.sub_text.text = "Finest blades from across the realm! Care to see my wares?"
            self.browse_btn_text.text = "[1]  Show me your wares  (Browse Swords)"
        self._show_recharge = shop_id == "faire_magic_weapons" and self._on_recharge is not None
        self.recharge_btn.enabled = self._show_recharge
        self.recharge_btn_text.enabled = self._show_recharge
        leave_y = -0.188 if self._show_recharge else -0.144
        self.leave_btn.y = leave_y
        self.leave_btn_text.y = leave_y
        self.is_open = True
        self.root.enabled = True

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.root.enabled = False
        if self._on_close is not None:
            self._on_close()

    def _handle_browse(self) -> None:
        self.close()
        self._on_browse()

    def _handle_talk(self) -> None:
        self.close()
        self._on_talk()

    def _handle_recharge(self) -> None:
        self.close()
        if self._on_recharge is not None:
            self._on_recharge()

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        if key in ("1", "enter", "space"):
            self._handle_browse()
            return True
        if key == "2":
            self._handle_talk()
            return True
        if key == "3" and self._show_recharge:
            self._handle_recharge()
            return True
        return True


class MerchantShopUI:
    """Read-only 5x5 merchant inventory grid modeled after `InventoryUI` with click-to-buy confirmation."""

    _COLS: int = 5
    _ROWS: int = 5
    _PANEL_POS: tuple[float, float] = (-0.34, 0.02)
    _PANEL_W: float = 0.56
    _PANEL_H: float = 0.82
    _SLOT_SZ: float = 0.088
    _SLOT_STEP: float = 0.100
    _TOOLTIP_DELAY_S: float = 0.45

    def __init__(
        self,
        player_inventory: Inventory,
        currency: Currency,
        on_purchased: Callable[[InventoryItem, str], None] | None = None,
        on_sold: Callable[[InventoryItem, str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        from ursina import Entity, camera, color
        from ui.theme import ThemedText as Text

        self.player_inventory: Inventory = player_inventory
        self.currency: Currency = currency
        self.merchant_purse: Currency = Currency()
        self.merchant_name: str = "Master Garrick"
        self._on_purchased = on_purchased
        self._on_sold = on_sold
        self._on_error = on_error
        self._on_close = on_close

        self.is_open: bool = False
        self.stock: list[InventoryItem] = []
        self.shop_id: str = "faire_weapons"
        self.page: int = 0
        self.total_pages: int = 1
        self.selected_slot: int | None = None
        self.confirm_slot: int | None = None
        self._hovered_slot: int | None = None
        self._hover_timer_slot: int | None = None
        self._hover_timer: float = 0.0
        self._was_mouse_left: bool = False
        self._last_info_str: str = ""
        self._last_tip_key: str = ""

        px, py = self._PANEL_POS
        self.root = Entity(parent=camera.ui, position=(px, py), enabled=False)

        # Subtle backdrop dim behind both side-by-side panels (InventoryUI sits at bin 48+)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(-px, -py),
                scale=(2.4, 1.4),
                color=color.rgba32(6, 8, 14, 120),
            ),
            42,
        )
        # Bronze outer border + dark RPG slate backing (matches InventoryUI!)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W + 0.014, self._PANEL_H + 0.014),
                color=color.rgba32(150, 108, 58, 245),
            ),
            82,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W, self._PANEL_H),
                color=color.rgba32(107, 79, 54, 252),
            ),
            83,
        )

        # Header + Close button
        self._title = _ui_layer(
            Text(
                parent=self.root,
                text="MASTER GARRICK'S WARES",
                position=(-self._PANEL_W * 0.5 + 0.03, self._PANEL_H * 0.5 - 0.030),
                scale=0.78,
                color=color.rgb32(246, 206, 108),
                use_tags=False,
            ),
            88,
        )
        self._close_pos: tuple[float, float] = (self._PANEL_W * 0.5 - 0.044, self._PANEL_H * 0.5 - 0.038)
        self._close_size: tuple[float, float] = (0.048, 0.032)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=self._close_pos,
                scale=self._close_size,
                color=color.rgba32(96, 36, 40, 235),
            ),
            86,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="ESC",
                origin=(0, 0),
                position=self._close_pos,
                scale=0.52,
                color=color.rgb32(246, 224, 212),
                use_tags=False,
            ),
            88,
        )

        # 5x5 read-only merchant slot grid
        self._slot_centers: list[tuple[float, float]] = []
        self._slot_borders: list[Entity] = []
        self._slot_bgs: list[Entity] = []
        self._slot_icons: list[Entity | None] = [None] * (self._COLS * self._ROWS)
        self._slot_unmet: list[bool] = [False] * (self._COLS * self._ROWS)
        self._slot_price_texts: list[Text] = []
        self._slot_qty_texts: list[Text] = []

        grid_top_y = 0.278
        grid_left_x = -((self._COLS - 1) * 0.5) * self._SLOT_STEP
        for idx in range(self._COLS * self._ROWS):
            r = idx // self._COLS
            c = idx % self._COLS
            sx = grid_left_x + c * self._SLOT_STEP
            sy = grid_top_y - r * self._SLOT_STEP
            self._slot_centers.append((sx, sy))

            border = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ + 0.008, self._SLOT_SZ + 0.008),
                    color=color.rgba32(42, 26, 16, 235),
                ),
                85,
            )
            bg = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ, self._SLOT_SZ),
                    color=color.rgba32(74, 53, 36, 245),
                ),
                86,
            )
            price_txt = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    origin=(0.5, -0.5),
                    position=(sx + self._SLOT_SZ * 0.44, sy - self._SLOT_SZ * 0.44),
                    scale=0.46,
                    color=color.rgb32(252, 216, 104),
                    use_tags=False,
                ),
                94,
            )
            qty_txt = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    origin=(-0.5, 0.5),
                    position=(sx - self._SLOT_SZ * 0.43, sy + self._SLOT_SZ * 0.43),
                    scale=0.45,
                    color=color.rgb32(241, 228, 196),
                    use_tags=False,
                ),
                94,
            )
            self._slot_borders.append(border)
            self._slot_bgs.append(bg)
            self._slot_price_texts.append(price_txt)
            self._slot_qty_texts.append(qty_txt)

        # Vendor-only Pagination Bar (shown whenever stock exceeds 25 slots, e.g., Toren's 80 armors!)
        self._page_root = Entity(parent=self.root, enabled=False)
        page_y = -0.192
        self._prev_btn_pos: tuple[float, float] = (-0.155, page_y)
        self._next_btn_pos: tuple[float, float] = (0.155, page_y)
        self._page_btn_size: tuple[float, float] = (0.115, 0.034)
        self._prev_btn_bg = _ui_layer(
            Entity(parent=self._page_root, model="quad", position=self._prev_btn_pos, scale=self._page_btn_size, color=color.rgba32(98, 72, 48, 240)),
            86,
        )
        self._prev_btn_txt = _ui_layer(
            Text(parent=self._page_root, text="< Prev", origin=(0, 0), position=self._prev_btn_pos, scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            88,
        )
        self._page_label = _ui_layer(
            Text(parent=self._page_root, text="Page 1 / 1", origin=(0, 0), position=(0.0, page_y), scale=0.58, color=color.rgb32(252, 224, 134), use_tags=False),
            88,
        )
        self._next_btn_bg = _ui_layer(
            Entity(parent=self._page_root, model="quad", position=self._next_btn_pos, scale=self._page_btn_size, color=color.rgba32(98, 72, 48, 240)),
            86,
        )
        self._next_btn_txt = _ui_layer(
            Text(parent=self._page_root, text="Next >", origin=(0, 0), position=self._next_btn_pos, scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            88,
        )

        # Item Inspector footer box
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, -0.268),
                scale=(self._PANEL_W - 0.044, 0.092),
                color=color.rgba32(88, 64, 44, 242),
            ),
            85,
        )
        self._info_title = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(-self._PANEL_W * 0.5 + 0.036, -0.236),
                scale=0.66,
                color=color.rgb32(246, 206, 108),
                use_tags=False,
            ),
            88,
        )
        self._info_desc = _ui_layer(
            Text(
                parent=self.root,
                text="Select an item to purchase. Items cannot be moved.",
                position=(-self._PANEL_W * 0.5 + 0.036, -0.266),
                scale=0.54,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            88,
        )

        # Merchant Purse bar at bottom (shows how much coin the vendor has to buy your items!)
        bar_y = -0.354
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, bar_y),
                scale=(self._PANEL_W - 0.044, 0.048),
                color=color.rgba32(88, 64, 44, 245),
            ),
            85,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="PURSE:",
                origin=(-0.5, 0.0),
                position=(-self._PANEL_W * 0.5 + 0.032, bar_y),
                scale=0.52,
                color=color.rgb32(198, 184, 146),
                use_tags=False,
            ),
            90,
        )
        self._currency_texts: dict[str, Text] = {}
        coin_specs = (
            ("platinum", -0.115, (186, 240, 255), "p"),
            ("gold",     -0.015, (252, 206, 56),  "g"),
            ("silver",    0.085, (212, 224, 238), "s"),
            ("copper",    0.185, (226, 132, 68),  "c"),
        )
        for key, cx, rgb, suffix in coin_specs:
            _ui_layer(Entity(parent=self.root, model="quad", position=(cx - 0.018, bar_y), scale=(0.015, 0.015), color=color.rgb32(*rgb)), 88)
            _ui_layer(Entity(parent=self.root, model="quad", position=(cx - 0.020, bar_y + 0.002), scale=(0.005, 0.005), color=color.rgb32(255, 255, 255)), 89)
            self._currency_texts[key] = _ui_layer(
                Text(
                    parent=self.root,
                    text=f"0{suffix}",
                    origin=(-0.5, 0.0),
                    position=(cx - 0.004, bar_y),
                    scale=0.58,
                    color=color.rgb32(*rgb),
                    use_tags=False,
                ),
                90,
            )

        # Floating RPG item tooltip pane
        self._tip_w: float = 0.36
        self._tip_h: float = 0.20
        self._tip_root = Entity(parent=camera.ui, enabled=False)
        self._tip_border = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w + 0.010, self._tip_h + 0.010), color=color.rgba32(217, 164, 65, 240)),
            104,
        )
        self._tip_bg = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w, self._tip_h), color=color.rgba32(52, 36, 24, 250)),
            105,
        )
        self._tip_title = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018), scale=0.68, color=color.rgb32(246, 206, 108), use_tags=False),
            106,
        )
        self._tip_cat = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044), scale=0.52, color=color.rgb32(201, 182, 140), use_tags=False),
            106,
        )
        self._tip_body = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072), scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            106,
        )
        from ui.inventory_ui import make_unmet_overlay

        self._tip_body_red = make_unmet_overlay(self._tip_body, 106)

        # Companion Ctrl-Compare tooltip pane (shows player's currently equipped item for the hovered slot)
        self._cmp_w: float = 0.36
        self._cmp_h: float = 0.22
        self._cmp_root = Entity(parent=camera.ui, enabled=False)
        self._cmp_border = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w + 0.010, self._cmp_h + 0.010), color=color.rgba32(150, 108, 58, 240)),
            104,
        )
        self._cmp_bg = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w, self._cmp_h), color=color.rgba32(52, 36, 24, 250)),
            105,
        )
        self._cmp_tag = _ui_layer(
            Text(parent=self._cmp_root, text="CURRENTLY EQUIPPED", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014), scale=0.46, color=color.rgb32(142, 224, 178), use_tags=False),
            106,
        )
        self._cmp_title = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036), scale=0.66, color=color.rgb32(246, 206, 108), use_tags=False),
            106,
        )
        self._cmp_cat = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062), scale=0.50, color=color.rgb32(201, 182, 140), use_tags=False),
            106,
        )
        self._cmp_body = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090), scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            106,
        )
        self._last_cmp_key: str = ""

        # Purchase Confirmation / Bulk Stack-Split Quantity Modal overlay
        self._confirm_is_bulk: bool = False
        self._confirm_max_qty: int = 1
        self._qty_selector: SplitStackInput = SplitStackInput(1, initial=1)
        self._confirm_error_msg: str = ""
        self._confirm_caret_timer: float = 0.0
        self._confirm_icon_ent = None

        self._confirm_root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(
            Entity(parent=self._confirm_root, model="quad", position=(0.0, 0.0), scale=(2.4, 1.4), color=color.rgba32(6, 8, 14, 145)),
            110,
        )
        self._confirm_outer = _ui_layer(
            Entity(parent=self._confirm_root, model="quad", position=(0.0, 0.02), scale=(0.56, 0.42), color=color.rgba32(217, 164, 65, 246)),
            112,
        )
        self._confirm_inner = _ui_layer(
            Entity(parent=self._confirm_root, model="quad", position=(0.0, 0.02), scale=(0.54, 0.40), color=color.rgba32(107, 79, 54, 252)),
            113,
        )
        self._confirm_header = _ui_layer(
            Text(parent=self._confirm_root, text="CONFIRM PURCHASE", origin=(0, 0), position=(0.0, 0.186), scale=0.78, color=color.rgb32(246, 206, 108), use_tags=False),
            116,
        )
        self._confirm_item_text = _ui_layer(
            Text(parent=self._confirm_root, text="", origin=(0, 0), position=(0.0, 0.132), scale=0.76, color=color.rgb32(241, 228, 196), use_tags=False),
            116,
        )
        self._confirm_stats_text = _ui_layer(
            Text(parent=self._confirm_root, text="", origin=(0, 0), position=(0.0, 0.090), scale=0.54, color=color.rgb32(201, 182, 140), use_tags=False),
            116,
        )

        # Stack-split style quantity selector sub-root (enabled for stackable/consumable vendor items)
        self._qty_root = Entity(parent=self._confirm_root, enabled=False)
        qty_y = 0.024
        self._qty_field_pos: tuple[float, float] = (0.0, qty_y)
        self._qty_field_size: tuple[float, float] = (0.142, 0.058)
        self._qty_down_pos: tuple[float, float] = (-0.106, qty_y)
        self._qty_up_pos: tuple[float, float] = (0.106, qty_y)
        self._qty_step_size: tuple[float, float] = (0.054, 0.054)

        self._qty_prompt_text = _ui_layer(
            Text(
                parent=self._qty_root,
                text="Select amount (0 - 1):",
                origin=(0, 0),
                position=(0.0, 0.062),
                scale=0.52,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            116,
        )
        self._qty_num_border = _ui_layer(
            Entity(parent=self._qty_root, model="quad", position=self._qty_field_pos, scale=self._qty_field_size, color=color.rgba32(217, 164, 65, 235)),
            114,
        )
        self._qty_num_bg = _ui_layer(
            Entity(parent=self._qty_root, model="quad", position=self._qty_field_pos, scale=(0.132, 0.048), color=color.rgba32(52, 36, 24, 246)),
            115,
        )
        self._qty_value_txt = _ui_layer(
            Text(parent=self._qty_root, text="1", origin=(0, 0), position=self._qty_field_pos, scale=1.02, color=color.rgb32(255, 236, 158), use_tags=False),
            117,
        )
        _ui_layer(
            Entity(parent=self._qty_root, model="quad", position=self._qty_down_pos, scale=self._qty_step_size, color=color.rgba32(150, 108, 58, 240)),
            114,
        )
        self._qty_down_btn = _ui_layer(
            Entity(parent=self._qty_root, model="quad", position=self._qty_down_pos, scale=(0.048, 0.048), color=color.rgba32(74, 53, 36, 246)),
            115,
        )
        _ui_layer(
            Text(parent=self._qty_root, text="-", origin=(0, 0), position=(self._qty_down_pos[0], qty_y + 0.002), scale=1.08, color=color.rgb32(241, 228, 196), use_tags=False),
            117,
        )
        _ui_layer(
            Entity(parent=self._qty_root, model="quad", position=self._qty_up_pos, scale=self._qty_step_size, color=color.rgba32(150, 108, 58, 240)),
            114,
        )
        self._qty_up_btn = _ui_layer(
            Entity(parent=self._qty_root, model="quad", position=self._qty_up_pos, scale=(0.048, 0.048), color=color.rgba32(74, 53, 36, 246)),
            115,
        )
        _ui_layer(
            Text(parent=self._qty_root, text="+", origin=(0, 0), position=(self._qty_up_pos[0], qty_y + 0.002), scale=1.00, color=color.rgb32(241, 228, 196), use_tags=False),
            117,
        )
        self._qty_hint_txt = _ui_layer(
            Text(
                parent=self._qty_root,
                text="Click number to type  |  Up/Down arrows  |  Buy / Cancel",
                origin=(0, 0),
                position=(0.0, -0.156),
                scale=0.45,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            116,
        )

        self._confirm_price_text = _ui_layer(
            Text(parent=self._confirm_root, text="", origin=(0, 0), position=(0.0, -0.040), scale=0.62, color=color.rgb32(252, 210, 94), use_tags=False),
            116,
        )

        # Buy & Cancel buttons inside confirmation popup
        self._buy_btn_pos: tuple[float, float] = (-0.115, -0.106)
        self._cancel_btn_pos: tuple[float, float] = (0.115, -0.106)
        self._confirm_btn_size: tuple[float, float] = (0.19, 0.054)
        self._buy_btn_bg = _ui_layer(
            Entity(parent=self._confirm_root, model="quad", position=self._buy_btn_pos, scale=self._confirm_btn_size, color=color.rgba32(42, 122, 68, 248)),
            115,
        )
        self._buy_btn_txt = _ui_layer(
            Text(parent=self._confirm_root, text="[Y] Buy", origin=(0, 0), position=self._buy_btn_pos, scale=0.66, color=color.rgb32(246, 255, 246), use_tags=False),
            117,
        )
        self._cancel_btn_bg = _ui_layer(
            Entity(parent=self._confirm_root, model="quad", position=self._cancel_btn_pos, scale=self._confirm_btn_size, color=color.rgba32(114, 42, 46, 244)),
            115,
        )
        _ui_layer(
            Text(parent=self._confirm_root, text="[N] Cancel", origin=(0, 0), position=self._cancel_btn_pos, scale=0.66, color=color.rgb32(255, 236, 236), use_tags=False),
            117,
        )

    def open(
        self,
        merchant_name: str = "Master Garrick",
        stock: list[InventoryItem] | None = None,
        merchant_purse: Currency | None = None,
        shop_id: str = "faire_weapons",
    ) -> None:
        from ursina import mouse

        self.merchant_name = merchant_name
        self.shop_id = shop_id
        self.merchant_purse = merchant_purse if merchant_purse is not None else Currency()
        self.stock = list(stock) if stock is not None else get_merchant_stock(shop_id)
        self.page = 0
        _, self.page, self.total_pages = paginate_merchant_stock(self.stock, 0, self._COLS * self._ROWS)
        noun = {
            "faire_armor": "Armors",
            "faire_trinkets": "Trinkets",
            "faire_apothecary": "Potions",
            "faire_magic_weapons": "Staves",
            "alpine_hermit": "Supplies",
        }.get(shop_id, "Swords")
        self._title.text = f"{merchant_name.upper()}'S WARES  ({len(self.stock)} {noun})"
        self.is_open = True
        self.root.enabled = True
        self.selected_slot = None
        self.confirm_slot = None
        self._confirm_root.enabled = False
        self._hovered_slot = None
        self._hover_timer = 0.0
        self._tip_root.enabled = False
        self._cmp_root.enabled = False
        self._was_mouse_left = bool(mouse.left)
        self.refresh()

    def set_page(self, new_page: int) -> None:
        """Navigate to a different page of the vendor's stock (vendor-only pagination)."""
        _, clamped, total = paginate_merchant_stock(self.stock, new_page, self._COLS * self._ROWS)
        self.total_pages = total
        if clamped == self.page:
            return
        self.page = clamped
        self.selected_slot = None
        self.confirm_slot = None
        self._confirm_root.enabled = False
        self._hovered_slot = None
        self._hover_timer = 0.0
        self._tip_root.enabled = False
        self._cmp_root.enabled = False
        self.refresh()

    def is_pointer_over(self, pos: tuple[float, float] | None = None) -> bool:
        from ursina import mouse

        if not self.is_open:
            return False
        mx, my = pos if pos is not None else (float(mouse.x), float(mouse.y))
        lx = mx - float(self.root.x)
        ly = my - float(self.root.y)
        return abs(lx) <= self._PANEL_W * 0.5 + 0.015 and abs(ly) <= self._PANEL_H * 0.5 + 0.015

    def sell_player_slot(self, slot_idx: int) -> bool:
        """Sell the player's inventory item at `slot_idx` to the active merchant."""
        held = self.player_inventory.get_slot(slot_idx)
        whole_stack = max(1, int(held.quantity)) if held is not None and held.stackable else 1
        ok, msg, sold = sell_item_to_merchant(
            slot_idx,
            self.player_inventory,
            self.currency,
            self.merchant_purse,
            merchant_name=self.merchant_name,
            quantity=whole_stack,
        )
        self.refresh()
        if ok and sold is not None:
            if self._on_sold is not None:
                self._on_sold(sold, msg)
        elif self._on_error is not None:
            self._on_error(msg)
        return ok

    def sell_inventory_slot(self, inventory: Inventory, slot_idx: int, quantity: int) -> bool:
        """Sell `quantity` units from any inventory (player or mercenary) to the active merchant."""
        ok, msg, sold = sell_item_to_merchant(
            slot_idx,
            inventory,
            self.currency,
            self.merchant_purse,
            merchant_name=self.merchant_name,
            quantity=quantity,
        )
        self.refresh()
        if ok and sold is not None:
            if self._on_sold is not None:
                self._on_sold(sold, msg)
        elif self._on_error is not None:
            self._on_error(msg)
        return ok

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.root.enabled = False
        self._confirm_root.enabled = False
        self._tip_root.enabled = False
        self._cmp_root.enabled = False
        self.selected_slot = None
        self.confirm_slot = None
        if self._on_close is not None:
            self._on_close()

    def _item_at(self, idx: int | None) -> InventoryItem | None:
        if idx is None or not (0 <= idx < self._COLS * self._ROWS):
            return None
        abs_idx = self.page * (self._COLS * self._ROWS) + idx
        if not (0 <= abs_idx < len(self.stock)):
            return None
        return self.stock[abs_idx]

    def _slot_at_cursor(self) -> int | None:
        from ursina import mouse

        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        half = self._SLOT_SZ * 0.5 + 0.004
        for idx, (sx, sy) in enumerate(self._slot_centers):
            if abs(mx - sx) <= half and abs(my - sy) <= half:
                return idx
        return None

    @staticmethod
    def _point_in_box(mx: float, my: float, center: tuple[float, float], size: tuple[float, float]) -> bool:
        return abs(mx - center[0]) <= size[0] * 0.5 and abs(my - center[1]) <= size[1] * 0.5

    def refresh(self) -> None:
        from ursina import color, destroy
        from ui.inventory_ui import _build_item_icon, item_has_unmet_requirements

        owner_state = self.player_inventory.owner_level_and_stats()
        for idx in range(self._COLS * self._ROWS):
            if self._slot_icons[idx] is not None:
                destroy(self._slot_icons[idx])
                self._slot_icons[idx] = None
            item = self._item_at(idx)
            if item is not None:
                sx, sy = self._slot_centers[idx]
                unmet = item_has_unmet_requirements(item, self.player_inventory, owner_state=owner_state)
                self._slot_unmet[idx] = unmet
                icon_ent = _build_item_icon(self.root, item.icon_key, bin_base=90, unmet=unmet)
                icon_ent.position = (sx, sy + 0.006)
                self._slot_icons[idx] = icon_ent
                bundle_sz = vendor_bundle_size(item)
                offer_cost = vendor_offer_price_copper(item)
                self._slot_price_texts[idx].text = format_copper(offer_cost)
                self._slot_qty_texts[idx].text = f"x{bundle_sz}" if bundle_sz > 1 else ""
                can_buy = self.currency.can_afford(offer_cost)
                self._slot_price_texts[idx].color = (
                    color.rgb32(252, 218, 108) if can_buy else color.rgb32(236, 118, 112)
                )
            else:
                self._slot_unmet[idx] = False
                self._slot_price_texts[idx].text = ""
                self._slot_qty_texts[idx].text = ""
        # Sync vendor-only pagination bar
        _, self.page, self.total_pages = paginate_merchant_stock(self.stock, self.page, self._COLS * self._ROWS)
        show_pages = self.total_pages > 1
        self._page_root.enabled = show_pages
        if show_pages:
            self._page_label.text = f"Page {self.page + 1} / {self.total_pages}"
            can_prev = self.page > 0
            can_next = self.page < (self.total_pages - 1)
            self._prev_btn_bg.color = color.rgba32(98, 72, 48, 244) if can_prev else color.rgba32(64, 46, 31, 190)
            self._prev_btn_txt.color = color.rgb32(241, 228, 196) if can_prev else color.rgb32(130, 112, 86)
            self._next_btn_bg.color = color.rgba32(98, 72, 48, 244) if can_next else color.rgba32(64, 46, 31, 190)
            self._next_btn_txt.color = color.rgb32(241, 228, 196) if can_next else color.rgb32(130, 112, 86)
        self.refresh_currency()
        self._refresh_highlights()

    def refresh_currency(self) -> None:
        self._currency_texts["platinum"].text = f"{self.merchant_purse.platinum}p"
        self._currency_texts["gold"].text = f"{self.merchant_purse.gold}g"
        self._currency_texts["silver"].text = f"{self.merchant_purse.silver}s"
        self._currency_texts["copper"].text = f"{self.merchant_purse.copper}c"

    def _refresh_confirm_ui(self) -> None:
        from ursina import color

        item = self._item_at(self.confirm_slot)
        if item is None:
            return
        unit_cost = vendor_buy_unit_price(item)
        if self._confirm_is_bulk:
            caret = "|" if (self._qty_selector.focused and int(self._confirm_caret_timer * 2.0) % 2 == 0) else ""
            self._qty_value_txt.text = f"{self._qty_selector.display_text}{caret}"
            try:
                preview_qty = max(0, int(self._qty_selector.text.strip()))
            except ValueError:
                preview_qty = self._qty_selector.value
            total_cost = unit_cost * preview_qty
            can_buy = (
                preview_qty > 0
                and preview_qty <= max(0, self._confirm_max_qty)
                and self.currency.can_afford(total_cost)
            )
            self._confirm_price_text.text = (
                f"Cost: {preview_qty}x = {format_copper(total_cost)}   (Your Purse: {self.currency.format_short()})"
            )
            if self._confirm_error_msg:
                self._qty_num_border.color = color.rgba32(246, 118, 108, 250)
                self._qty_num_bg.color = color.rgba32(34, 14, 18, 248)
                self._qty_hint_txt.text = self._confirm_error_msg
                self._qty_hint_txt.color = color.rgb32(246, 146, 132)
            elif self._qty_selector.focused:
                self._qty_num_border.color = color.rgba32(236, 200, 120, 255)
                self._qty_num_bg.color = color.rgba32(52, 36, 24, 250)
                self._qty_hint_txt.text = f"Typing amount (0-{self._qty_selector.max_amount})  |  Click Buy or Enter"
                self._qty_hint_txt.color = color.rgb32(236, 214, 150)
            else:
                self._qty_num_border.color = color.rgba32(217, 164, 65, 235)
                self._qty_num_bg.color = color.rgba32(52, 36, 24, 246)
                self._qty_hint_txt.text = "Click number to type  |  Up/Down arrows or -/+  |  Buy / Cancel"
                self._qty_hint_txt.color = color.rgb32(201, 182, 140)
            self._confirm_price_text.color = (
                color.rgb32(252, 214, 96) if (can_buy or preview_qty == 0) else color.rgb32(246, 122, 116)
            )
            self._buy_btn_txt.text = "Cancel (0)" if preview_qty == 0 else f"[Y] Buy ({preview_qty})"
            self._buy_btn_bg.color = color.rgba32(42, 128, 72, 248) if can_buy else color.rgba32(62, 58, 66, 220)
            self._buy_btn_txt.color = color.rgb32(246, 255, 246) if can_buy else color.rgb32(168, 166, 174)
        else:
            bundle_sz = vendor_bundle_size(item)
            offer_cost = vendor_offer_price_copper(item)
            can_buy = self.currency.can_afford(offer_cost) and inventory_capacity_for_item(self.player_inventory, item) >= bundle_sz
            self._confirm_price_text.text = f"Cost: {format_copper(offer_cost)}   (Your Purse: {self.currency.format_short()})"
            self._confirm_price_text.color = color.rgb32(252, 214, 96) if can_buy else color.rgb32(246, 122, 116)
            self._buy_btn_txt.text = f"[Y] Buy ({bundle_sz})" if bundle_sz > 1 else "[Y] Buy"
            self._buy_btn_bg.color = color.rgba32(42, 128, 72, 248) if can_buy else color.rgba32(62, 58, 66, 220)
            self._buy_btn_txt.color = color.rgb32(246, 255, 246) if can_buy else color.rgb32(168, 166, 174)

    def _open_confirm(self, idx: int) -> None:
        from ursina import color
        from assets.items import parse_item_rarity

        item = self._item_at(idx)
        if item is None:
            return
        self.selected_slot = idx
        self.confirm_slot = idx
        self._tip_root.enabled = False
        self._confirm_error_msg = ""
        self._confirm_caret_timer = 0.0
        self._confirm_is_bulk = is_bulk_purchasable_item(item)

        rar = parse_item_rarity(getattr(item, "rarity", "common"))
        self._confirm_item_text.color = color.rgb32(*rar.color_rgb)
        stat_parts = [f"{k}: {v}" for k, v in list(item.stats.items())[:2]]
        self._confirm_stats_text.text = "  ·  ".join(stat_parts)

        if self._confirm_is_bulk:
            self._confirm_max_qty = max_purchasable_quantity(item, self.player_inventory, self.currency)
            sel_max = self._confirm_max_qty if self._confirm_max_qty > 0 else 1
            self._qty_selector = SplitStackInput(max_amount=sel_max, initial=1)
            self._confirm_header.text = "BUY MULTIPLE"
            self._confirm_item_text.text = f"{item.name}  ({format_copper(vendor_buy_unit_price(item))} each)"
            self._qty_prompt_text.text = f"Select amount (0 - {sel_max}):"
            self._qty_root.enabled = True
            self._confirm_price_text.y = -0.046
        else:
            bundle_sz = vendor_bundle_size(item)
            self._confirm_max_qty = 1
            self._qty_selector = SplitStackInput(max_amount=1, initial=1)
            self._confirm_header.text = "CONFIRM BUNDLE PURCHASE" if bundle_sz > 1 else "CONFIRM PURCHASE"
            self._confirm_item_text.text = (
                f"Buy {item.name} (Bundle of {bundle_sz})?" if bundle_sz > 1 else f"Buy {item.name}?"
            )
            self._qty_root.enabled = False
            self._confirm_price_text.y = 0.012

        self._refresh_confirm_ui()
        self._confirm_root.enabled = True
        self._refresh_highlights()

    def _close_confirm(self) -> None:
        self.confirm_slot = None
        self._confirm_error_msg = ""
        self._qty_selector.blur()
        self._confirm_root.enabled = False
        self._refresh_highlights()

    def _step_confirm_qty(self, delta: int) -> None:
        if not self._confirm_is_bulk or self.confirm_slot is None:
            return
        self._qty_selector.blur()
        if delta > 0:
            self._qty_selector.step_up()
        elif delta < 0:
            self._qty_selector.step_down()
        self._confirm_error_msg = ""
        self._refresh_confirm_ui()

    def click_confirm_at(self, mx: float, my: float) -> bool:
        """Process a left-click at UI coords `(mx, my)` inside the active confirmation / quantity modal."""
        if self.confirm_slot is None:
            return False
        if self._confirm_is_bulk:
            if self._point_in_box(mx, my, self._qty_field_pos, self._qty_field_size):
                self._qty_selector.focus()
                self._confirm_caret_timer = 0.0
                self._confirm_error_msg = ""
                self._refresh_confirm_ui()
                return True
            if self._point_in_box(mx, my, self._qty_down_pos, self._qty_step_size):
                self._step_confirm_qty(-1)
                return True
            if self._point_in_box(mx, my, self._qty_up_pos, self._qty_step_size):
                self._step_confirm_qty(1)
                return True
        if self._point_in_box(mx, my, self._buy_btn_pos, self._confirm_btn_size):
            self._execute_confirm_purchase()
            return True
        if self._point_in_box(mx, my, self._cancel_btn_pos, self._confirm_btn_size):
            self._close_confirm()
            return True
        if self._confirm_is_bulk and self._qty_selector.focused:
            self._qty_selector.blur()
            self._refresh_confirm_ui()
        return False

    def _execute_confirm_purchase(self) -> None:
        item = self._item_at(self.confirm_slot)
        if item is None:
            self._close_confirm()
            return
        qty = 1
        if self._confirm_is_bulk:
            ok_q, parsed_q, err_q = self._qty_selector.try_confirm()
            if not ok_q or parsed_q is None:
                self._confirm_error_msg = err_q
                self._refresh_confirm_ui()
                return
            if parsed_q == 0:
                self._close_confirm()
                return
            qty = parsed_q

        self._close_confirm()
        ok, msg = purchase_merchant_item(
            item,
            self.player_inventory,
            self.currency,
            merchant_purse=self.merchant_purse,
            quantity=qty,
        )
        self.refresh()
        if ok:
            if self._on_purchased is not None:
                self._on_purchased(item, msg)
        else:
            if self._on_error is not None:
                self._on_error(msg)

    def _refresh_highlights(self) -> None:
        from ursina import color
        from assets.items import ItemRarity, parse_item_rarity
        from ui.inventory_ui import UNMET_SLOT_BG_HOVER_RGBA, UNMET_SLOT_BG_RGBA, UNMET_SLOT_BG_SEL_RGBA

        for idx in range(self._COLS * self._ROWS):
            is_sel = idx == self.selected_slot
            is_hov = idx == self._hovered_slot and self.confirm_slot is None
            slot_item = self._item_at(idx)
            has_item = slot_item is not None
            is_unmet = has_item and self._slot_unmet[idx]
            rar = parse_item_rarity(getattr(slot_item, "rarity", "common")) if has_item else ItemRarity.COMMON
            has_rar_outline = has_item and rar > ItemRarity.COMMON
            if is_sel and has_item:
                self._slot_borders[idx].color = color.rgba32(217, 164, 65, 255)
                self._slot_bgs[idx].color = color.rgba32(*(UNMET_SLOT_BG_SEL_RGBA if is_unmet else (120, 90, 48, 250)))
            elif is_hov and has_item:
                if has_rar_outline:
                    self._slot_borders[idx].color = color.rgba32(*rar.color_rgb, 255)
                else:
                    self._slot_borders[idx].color = color.rgba32(236, 200, 120, 245)
                self._slot_bgs[idx].color = color.rgba32(*(UNMET_SLOT_BG_HOVER_RGBA if is_unmet else (98, 72, 48, 250)))
            elif has_item:
                if has_rar_outline:
                    self._slot_borders[idx].color = color.rgba32(*rar.color_rgb, 238)
                else:
                    self._slot_borders[idx].color = color.rgba32(150, 108, 58, 240)
                self._slot_bgs[idx].color = color.rgba32(*(UNMET_SLOT_BG_RGBA if is_unmet else (74, 53, 36, 248)))
            else:
                self._slot_borders[idx].color = color.rgba32(42, 26, 16, 215)
                self._slot_bgs[idx].color = color.rgba32(64, 46, 31, 240)

        focus_idx = self._hovered_slot if (self._hovered_slot is not None and self._item_at(self._hovered_slot) is not None) else self.selected_slot
        item = self._item_at(focus_idx)
        if item is not None:
            rar = parse_item_rarity(getattr(item, "rarity", "common"))
            bundle_sz = vendor_bundle_size(item)
            offer_cost = vendor_offer_price_copper(item)
            name_lbl = f"{item.name} (x{bundle_sz})" if bundle_sz > 1 else item.name
            title_s = f"{name_lbl}  —  {format_copper(offer_cost)}"
            desc_s = item.description or "Click to buy this weapon."
            key = f"{title_s}|{desc_s}|{rar.id}"
            if self._last_info_str != key:
                self._last_info_str = key
                self._info_title.text = title_s
                self._info_title.color = color.rgb32(*rar.color_rgb)
                self._info_desc.text = desc_s[:64] + ("..." if len(desc_s) > 64 else "")
        else:
            key = f"__empty__|{self.shop_id}|{self.page}"
            if self._last_info_str != key:
                self._last_info_str = key
                self._info_title.text = f"{self.merchant_name}'s Stock"
                self._info_title.color = color.rgb32(246, 206, 108)
                self._info_desc.text = "Click an item to buy  |  Drag/double-click pack item to sell"

    def _update_hover_tooltip(self, dt: float) -> None:
        from ursina import color, mouse, window
        from assets.items import parse_item_rarity
        from ui.inventory_ui import raise_tooltip_layers_once

        raise_tooltip_layers_once(self)
        from ui.inventory_ui import _is_ctrl_held, format_item_tooltip_lines, split_unmet_lines

        show_item = self._item_at(self._hovered_slot) if (self.is_open and self.confirm_slot is None) else None
        if show_item is None:
            self._hover_timer_slot = None
            self._hover_timer = 0.0
            if self._tip_root.enabled:
                self._tip_root.enabled = False
            if self._cmp_root.enabled:
                self._cmp_root.enabled = False
            return

        if self._hover_timer_slot != self._hovered_slot:
            self._hover_timer_slot = self._hovered_slot
            self._hover_timer = 0.0
        else:
            self._hover_timer += max(0.0, dt)

        if self._hover_timer < self._TOOLTIP_DELAY_S:
            if self._tip_root.enabled:
                self._tip_root.enabled = False
            if self._cmp_root.enabled:
                self._cmp_root.enabled = False
            return

        eq_item = self.player_inventory.get_equipped_for_item(show_item)
        ctrl_held = _is_ctrl_held()
        rar = parse_item_rarity(getattr(show_item, "rarity", "common"))
        lines = format_item_tooltip_lines(
            show_item,
            price_label="Price",
            compare_hint=(eq_item is not None and not ctrl_held),
            owner_inventory=self.player_inventory,
        )

        body_s = "\n".join(lines)
        sub_raw = getattr(show_item, "subtype", "")
        sub_lbl = f" > {sub_raw.replace('_', ' ').title()}" if sub_raw else ""
        cat_s = f"{rar.label} · {show_item.category.replace('_', ' ').title()}{sub_lbl}"
        tip_key = f"{show_item.item_id}|{body_s}"
        if self._last_tip_key != tip_key:
            self._last_tip_key = tip_key
            self._tip_title.text = show_item.name
            self._tip_title.color = color.rgb32(*rar.color_rgb)
            self._tip_border.color = color.rgba32(*rar.color_rgb, 235)
            self._tip_cat.text = cat_s
            self._tip_body.text, self._tip_body_red.text = split_unmet_lines(lines)
            n_lines = max(2, len(lines))
            self._tip_h = max(0.15, 0.088 + n_lines * 0.024)
            self._tip_border.scale = (self._tip_w + 0.010, self._tip_h + 0.010)
            self._tip_bg.scale = (self._tip_w, self._tip_h)
            self._tip_title.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018)
            self._tip_cat.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044)
            self._tip_body.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072)
            self._tip_body_red.position = self._tip_body.position

        mx, my = float(mouse.x), float(mouse.y)
        half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        tx = mx + self._tip_w * 0.5 + 0.026
        if tx + self._tip_w * 0.5 > half_screen_w - 0.015:
            tx = mx - self._tip_w * 0.5 - 0.026
        ty = max(-0.5 + 0.06 + self._tip_h * 0.5, min(0.5 - 0.065 - self._tip_h * 0.5, my - 0.015))
        self._tip_root.position = (tx, ty)
        if not self._tip_root.enabled:
            self._tip_root.enabled = True

        # Optional Ctrl-Compare card showing player's currently equipped gear for this slot
        if eq_item is not None and ctrl_held:
            eq_rar = parse_item_rarity(getattr(eq_item, "rarity", "common"))
            eq_lines = format_item_tooltip_lines(eq_item, price_label="Value", compare_hint=False)
            eq_body = "\n".join(eq_lines)
            eq_sub = getattr(eq_item, "subtype", "")
            eq_sub_lbl = f" > {eq_sub.replace('_', ' ').title()}" if eq_sub else ""
            eq_cat = f"{eq_rar.label} · {eq_item.category.replace('_', ' ').title()}{eq_sub_lbl} · Equipped"
            cmp_key = f"{eq_item.item_id}|{eq_item.name}|{eq_rar.id}|{eq_cat}|{eq_body}"
            if self._last_cmp_key != cmp_key:
                self._last_cmp_key = cmp_key
                self._cmp_title.text = eq_item.name
                self._cmp_title.color = color.rgb32(*eq_rar.color_rgb)
                self._cmp_border.color = color.rgba32(*eq_rar.color_rgb, 235)
                self._cmp_cat.text = eq_cat
                self._cmp_body.text = eq_body
                n_eq = max(2, len(eq_lines))
                self._cmp_h = max(0.17, 0.106 + n_eq * 0.024)
                self._cmp_border.scale = (self._cmp_w + 0.010, self._cmp_h + 0.010)
                self._cmp_bg.scale = (self._cmp_w, self._cmp_h)
                self._cmp_tag.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014)
                self._cmp_title.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036)
                self._cmp_cat.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062)
                self._cmp_body.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090)

            # Place companion card beside primary tooltip (prefer right of primary; flip left if off-screen)
            cx = tx + self._tip_w * 0.5 + self._cmp_w * 0.5 + 0.018
            if cx + self._cmp_w * 0.5 > half_screen_w - 0.015:
                cx = tx - self._tip_w * 0.5 - self._cmp_w * 0.5 - 0.018
            cy = ty + (self._tip_h - self._cmp_h) * 0.5
            cy = max(-0.5 + 0.06 + self._cmp_h * 0.5, min(0.5 - 0.065 - self._cmp_h * 0.5, cy))
            self._cmp_root.position = (cx, cy)
            if not self._cmp_root.enabled:
                self._cmp_root.enabled = True
        elif self._cmp_root.enabled:
            self._cmp_root.enabled = False

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if self.confirm_slot is not None:
            if self._confirm_is_bulk:
                res = self._qty_selector.handle_key(key)
                if res == "confirm":
                    self._execute_confirm_purchase()
                    return True
                if res == "cancel":
                    self._close_confirm()
                    return True
                if res == "changed":
                    self._confirm_error_msg = ""
                    self._confirm_caret_timer = 0.0
                    self._refresh_confirm_ui()
                    return True
                if not self._qty_selector.focused:
                    if key == "y":
                        self._execute_confirm_purchase()
                        return True
                    if key == "n":
                        self._close_confirm()
                        return True
                return True
            if key in ("y", "enter"):
                self._execute_confirm_purchase()
                return True
            if key in ("n", "escape"):
                self._close_confirm()
                return True
            return True
        if key in ("escape", "f", "i"):
            self.close()
            return True
        if self.total_pages > 1:
            if key in ("left arrow", "page up", "[", "scroll up"):
                self.set_page(self.page - 1)
                return True
            if key in ("right arrow", "page down", "]", "scroll down"):
                self.set_page(self.page + 1)
                return True
        return True

    def update(self, dt: float = 0.0, block_buy_clicks: bool = False) -> None:
        from ursina import mouse

        if not self.is_open:
            return

        left_now = bool(mouse.left)
        just_pressed = left_now and not self._was_mouse_left
        self._was_mouse_left = left_now

        mx, my = float(mouse.x), float(mouse.y)

        # If confirmation popup is active, handle hover/caret & clicks on quantity stepper / Buy / Cancel
        if self.confirm_slot is not None:
            if self._confirm_is_bulk:
                from ursina import color

                hov_down = self._point_in_box(mx, my, self._qty_down_pos, self._qty_step_size)
                hov_up = self._point_in_box(mx, my, self._qty_up_pos, self._qty_step_size)
                self._qty_down_btn.color = color.rgba32(*(98, 72, 48, 252) if hov_down else (74, 53, 36, 246))
                self._qty_up_btn.color = color.rgba32(*(98, 72, 48, 252) if hov_up else (74, 53, 36, 246))
                if self._qty_selector.focused:
                    prev_phase = int(self._confirm_caret_timer * 2.0) % 2
                    self._confirm_caret_timer += max(0.0, dt)
                    if int(self._confirm_caret_timer * 2.0) % 2 != prev_phase:
                        self._refresh_confirm_ui()
            if just_pressed:
                self.click_confirm_at(mx, my)
            return

        # Close button & pagination buttons click
        lx = mx - float(self.root.x)
        ly = my - float(self.root.y)
        if just_pressed and self._point_in_box(lx, ly, self._close_pos, self._close_size):
            self.close()
            return
        if just_pressed and self.total_pages > 1:
            if self._point_in_box(lx, ly, self._prev_btn_pos, self._page_btn_size):
                self.set_page(self.page - 1)
                return
            if self._point_in_box(lx, ly, self._next_btn_pos, self._page_btn_size):
                self.set_page(self.page + 1)
                return

        slot = self._slot_at_cursor()
        if slot != self._hovered_slot:
            self._hovered_slot = slot
            self._refresh_highlights()

        # Selecting (clicking) an occupied slot opens the purchase confirmation popup (no dragging/moving!)
        if just_pressed and not block_buy_clicks and slot is not None and self._item_at(slot) is not None:
            self._open_confirm(slot)
            return

        self._update_hover_tooltip(dt)
