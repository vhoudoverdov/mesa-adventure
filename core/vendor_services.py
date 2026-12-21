"""Crafter counter services (`core/vendor_services.py`): zero-GPU, engine-agnostic, data-driven by vendor profile.

A `VendorProfile.services` entry (see `assets/npcs/vendors.py`) unlocks a service at that vendor's counter, so a
service is never tied to one NPC. Today there is one: **potion aging** (`potion_aging`) -- the vendor matures a brewed
potion up a tier (Draught -> Tincture -> Elixir) for a fee, a few raw herbs and, for the final step, a rare catalyst.

* Herbs paid in are fed into `MarketSim` herb stock exactly like a Work Order's raw inputs (the market stays honest).
* The fee goes to the vendor's purse when given, so a drained merchant recovers from the player's custom.
* Output is deterministic (no RNG); Quintessence potions stay Quintessence.
* Mirrors the Pinecrest Inn's passive Elixir Aging Cask (`core/inn_stations.py`), but is instant and per-use.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from assets.items import get_item, make_inventory_item
from core.inn_stations import aged_potion_id
from core.work_orders import _consume_raw_from_inventory, _count_raw_in_inventory

POTION_AGING: str = "potion_aging"


@dataclass(frozen=True)
class AgingStep:
    tier_from: int            # 1 = Draught, 2 = Tincture
    fee_copper: int
    herbs: int
    catalyst_id: str | None = None


AGING_STEPS: dict[int, AgingStep] = {
    1: AgingStep(1, fee_copper=220, herbs=2),
    2: AgingStep(2, fee_copper=520, herbs=4, catalyst_id="rg_fen_dew"),
}


def services_for_shop(shop_id: str) -> tuple[str, ...]:
    from assets.npcs.vendors import PROFILE_BY_SHOP

    prof = PROFILE_BY_SHOP.get(str(shop_id or ""))
    return prof.services if prof is not None else ()


def _tier_of(item_id: str) -> int:
    base = item_id[:-2] if item_id.endswith("_q") else item_id
    return 1 if base.endswith("_d") else 2 if base.endswith("_t") else 0


def _find_agable(inventory: Any) -> tuple[Any, int, Any, str] | None:
    """The lowest-tier unequipped potion in the pack that can be matured (first slot wins ties)."""
    best: tuple[int, Any, int, Any, str] | None = None
    for bag in getattr(inventory, "bags", ()):
        for idx, it in enumerate(bag.slots):
            if it is None or bool(getattr(it, "equipped", False)):
                continue
            iid = str(getattr(it, "item_id", ""))
            out_id = aged_potion_id(iid)
            if out_id is None or get_item(out_id) is None:
                continue
            tier = _tier_of(iid)
            if tier in AGING_STEPS and (best is None or tier < best[0]):
                best = (tier, bag, idx, it, out_id)
    return None if best is None else best[1:]


def _catalyst_count(inventory: Any, item_id: str) -> int:
    return sum(
        int(getattr(it, "quantity", 0))
        for bag in getattr(inventory, "bags", ()) for it in bag.slots
        if it is not None and str(getattr(it, "item_id", "")) == item_id
    )


def _consume_catalyst(inventory: Any, item_id: str, qty: int) -> bool:
    if _catalyst_count(inventory, item_id) < qty:
        return False
    need = qty
    for bag in getattr(inventory, "bags", ()):
        for idx, it in enumerate(bag.slots):
            if need <= 0:
                return True
            if it is None or str(getattr(it, "item_id", "")) != item_id:
                continue
            take = min(need, int(it.quantity))
            it.quantity -= take
            need -= take
            if it.quantity <= 0:
                bag.remove(idx)
    return need <= 0


def aging_label(inventory: Any) -> str:
    """Short counter-menu label: what would be matured and for how much."""
    found = _find_agable(inventory)
    if found is None:
        return "Age Potion"
    _bag, _idx, it, _out = found
    step = AGING_STEPS[_tier_of(str(it.item_id))]
    return f"Age Potion ({step.fee_copper}c)"


def age_potion(
    inventory: Any,
    currency: Any,
    *,
    market: Any | None = None,
    merchant_purse: Any | None = None,
    vendor_name: str = "The crafter",
) -> tuple[bool, str]:
    """Mature one potion from the pack a tier; returns `(ok, message)` and mutates pack/purse/market on success."""
    found = _find_agable(inventory)
    if found is None:
        return False, f"{vendor_name} finds no Draught or Tincture in your pack to age."
    bag, idx, it, out_id = found
    step = AGING_STEPS[_tier_of(str(it.item_id))]
    if not currency.can_afford(step.fee_copper):
        return False, f"Aging {it.name} costs {step.fee_copper}c."
    have = _count_raw_in_inventory(inventory).get("herbs", 0)
    if have < step.herbs:
        return False, f"Aging {it.name} needs {step.herbs}x herbs in your pack."
    if step.catalyst_id is not None and _catalyst_count(inventory, step.catalyst_id) < 1:
        cat = get_item(step.catalyst_id)
        return False, f"Aging {it.name} also needs 1x {cat.name if cat else step.catalyst_id}."

    out_item = make_inventory_item(out_id, quantity=1)
    # Detach one potion first so the upgraded one has room even in a full pack; roll back on failure.
    removed_slot = it.quantity <= 1
    if removed_slot:
        bag.remove(idx)
    else:
        it.quantity -= 1
    if inventory.add_item(out_item) is None:
        if removed_slot:
            bag.set(idx, it)
        else:
            it.quantity += 1
        return False, "Your pack is full — make room for the matured potion."

    ok, _fair, _sh = _consume_raw_from_inventory(inventory, "herbs", step.herbs)
    if not ok:  # pragma: no cover - guarded by the count above
        return False, "Missing herbs."
    if step.catalyst_id is not None:
        _consume_catalyst(inventory, step.catalyst_id, 1)
    currency.spend(step.fee_copper)
    if merchant_purse is not None:
        merchant_purse.add(step.fee_copper)
    goods = getattr(market, "goods", None)
    if isinstance(goods, dict) and "herbs" in goods:
        goods["herbs"].stock += float(step.herbs) * 1.5
    return True, f"{vendor_name} steeps your {it.name} until it matures into {out_item.name}."
