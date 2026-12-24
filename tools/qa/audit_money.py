"""Money-loop audit: nothing bought with coin can be turned back into more coin without gathering or waiting on a market.

Checked with a neutral market (no price index) and every vendor's own markup/taste:
  * flip       buy any shelf item from one vendor, sell it to another.
  * brew       buy only shop-sold reagents, brew at max skill, sell the potions (expected value).
  * free-input every recipe, work order or bounty input that a vendor sells (a craft loop could start there).
"""
from __future__ import annotations

import itertools
import random
import sys

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import Finding, main_for

from assets.items import get_item
from assets.npcs import vendors
from assets.professions import alchemy, forgecraft
from assets.professions.cooking import DISH_CATALOG
from core import economy
from core.work_orders import WORK_ORDER_SPECS

AUDIT = "money"
MAX_SKILL = 99


def _shelves() -> dict[str, list]:
    """Everything each vendor can ever stock (the whole rotating pool, not just today's shelf)."""
    return {vid: vendors._pool(p) for vid, p in vendors.VENDOR_PROFILES.items()}


def _price(fn, vendor_id: str, item) -> int:
    economy.set_vendor_factor_provider(vendors.price_factors)
    economy.set_active_vendor(vendor_id)
    try:
        return fn(item)
    finally:
        economy.set_active_vendor(None)


def _price_book() -> tuple[dict[str, int], dict[str, object]]:
    """Cheapest price each shelf item can be bought for, and the item definitions."""
    cheapest: dict[str, int] = {}
    items: dict[str, object] = {}
    for vid, shelf in _shelves().items():
        for item in shelf:
            # Shops price the instanced slot item, whose value differs from the raw catalog definition.
            cost = _price(economy.vendor_buy_unit_price, vid, _slot(item))
            if cost <= 0:
                continue
            iid = str(item.id)
            items[iid] = item
            cheapest[iid] = min(cost, cheapest.get(iid, cost))
    return cheapest, items


def _slot(item):
    return item.to_inventory_item(rng=random.Random(0))


def _best_sale(item) -> int:
    return max(_price(economy.vendor_sell_unit_price, vid, item) for vid in vendors.VENDOR_PROFILES)


def check_flips(cheapest, items) -> list[Finding]:
    out = []
    for iid, cost in cheapest.items():
        sale = _best_sale(_slot(items[iid]))
        if sale > cost:
            out.append(Finding(AUDIT, "flip", iid, f"buy {cost}c, sell {sale}c"))
    return out


def _catalyst_mixes(catalysts: list[str], max_units: int):
    """`(spec_id, contents, batch)` for every mix of shop-sold catalysts that matches a recipe."""
    for n in range(1, max_units + 1):
        for combo in itertools.combinations_with_replacement(catalysts, n):
            contents = {c: combo.count(c) for c in combo}
            match = alchemy.match_potion(contents)
            if match is not None:
                yield match[0].id, contents, match[1]


def check_brews(cheapest, max_units: int = 8) -> list[Finding]:
    catalysts = sorted(r.id for r in alchemy.REAGENT_CATALOG if r.aspects and r.id in cheapest)
    solvents = {1: None}
    for r in alchemy.REAGENT_CATALOG:
        if r.kind == "solvent" and r.id in cheapest:
            solvents[r.solvent_tier] = r.id
    vial = cheapest.get(alchemy.VIAL_ID)
    if vial is None:
        return []
    cost_of: dict[str, tuple[float, dict[str, int]]] = {}
    for spec_id, contents, batch in _catalyst_mixes(catalysts, max_units):
        per_potion = sum(cheapest[c] * n for c, n in contents.items()) / batch + vial
        if spec_id not in cost_of or per_potion < cost_of[spec_id][0]:
            cost_of[spec_id] = (per_potion, contents)

    out = []
    for spec in alchemy.POTION_CATALOG:
        if spec.id not in cost_of:
            continue
        base_cost, contents = cost_of[spec.id]
        success = alchemy.brew_success_chance(MAX_SKILL, spec, 0.0)
        quint = alchemy.quintessence_chance(MAX_SKILL, spec)
        for tier, solvent in sorted(solvents.items()):
            cost = base_cost + (cheapest[solvent] if solvent else 0)
            normal = _best_sale(_slot(get_item(spec.item_id(tier, False))))
            fine = _best_sale(_slot(get_item(spec.item_id(tier, True))))
            revenue = success * ((1.0 - quint) * normal + quint * fine)
            if revenue > cost:
                mix = ", ".join(f"{n}x {c}" for c, n in contents.items())
                out.append(Finding(AUDIT, "brew-profit", f"{spec.id}_t{tier}",
                                   f"costs {cost:.0f}c ({mix}), sells {revenue:.0f}c on average"))
    return out


def check_free_inputs(cheapest) -> list[Finding]:
    """Cooking, forging, work orders and bounties must only take things that have to be gathered."""
    out = []
    for dish in DISH_CATALOG:
        ids = [f"ing_{species}" for species, _ in dish.ingredients]
        if all(i in cheapest for i in ids):
            out.append(Finding(AUDIT, "free-input", dish.id, "every ingredient is shop-sold"))
    for recipe in forgecraft.FORGE_RECIPES:
        ids = [f"min_{kind}" for kind, _ in recipe.deposits]
        if all(i in cheapest for i in ids):
            out.append(Finding(AUDIT, "free-input", recipe.id, "every deposit is shop-sold"))
    prefixes = {"ore": "min_", "herbs": "ing_", "fish": "ing_", "hides": "hide_"}
    goods = sorted({good for spec in WORK_ORDER_SPECS.values() for good, _ in spec.inputs})
    for good in goods:
        sold = sorted(i for i in cheapest if i.startswith(prefixes.get(good, f"{good}_")))
        if sold:
            out.append(Finding(AUDIT, "free-input", f"work-order-{good}", f"shop sells {', '.join(sold[:4])}"))
    return out


def run(quick: bool = False) -> list[Finding]:
    previous = economy._VENDOR_FACTOR_PROVIDER, economy._PRICE_INDEX_PROVIDER
    economy.set_price_index_provider(None)
    try:
        cheapest, items = _price_book()
        return check_flips(cheapest, items) + check_brews(cheapest, 7 if quick else 9) + check_free_inputs(cheapest)
    finally:
        economy.set_vendor_factor_provider(previous[0])
        economy.set_price_index_provider(previous[1])


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
