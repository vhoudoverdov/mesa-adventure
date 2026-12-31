"""Where the Far Shore sim meets the savannah the player walks on (engine-independent).

`core/far_shore_sim.py` decides where the herds graze, how restless the dragons are and what each side of the sea pays
for the other's goods; this module applies that to live monsters, item prices and the Hearthwind clans' barter.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Any, Callable, Iterable

from core.economy import vendor_sell_unit_price
from world import farshore_data as farshore

HERD_ID_PREFIX = "farshore_ironhorn_"
MIGRATE_UNSEEN_RANGE = 70.0   # beyond this a herd animal is simply at its new pasture; nearer, it walks there
_FAR_BIOMES = frozenset({"savannah", "farshore", "jungle", "flats"})
_STAPLE_SUBTYPES = frozenset({"fish", "herb", "ore", "mineral", "gem"})


def sync_wildlife(
    monsters: Iterable[Any], sim: Any, px: float, pz: float, ground_y: Callable[[float, float], float],
) -> int:
    """Graze the Ironhorns in `sim.herd_sector` and set the dragons' restlessness. Returns animals re-homed."""
    homes = farshore.HERD_HOMES[sim.herd_sector]
    moved = 0
    for m in monsters:
        if not farshore.is_far(m.x):
            continue
        if m.species_id == "green_dragon":
            m.restlessness = float(sim.dragon_restlessness)
            continue
        base_id = m.id.split("~", 1)[0]
        if not base_id.startswith(HERD_ID_PREFIX) or not m.alive or m.engaged:
            continue
        slot = int(base_id[len(HERD_ID_PREFIX):])
        x, z = homes[slot % len(homes)]
        if (m.home_x, m.home_z) == (x, z):
            continue
        m.home_x, m.home_z = x, z
        m.drink_spot = farshore.drink_spot(x, z)
        m._wander_x, m._wander_z, m._wander_wait = x, z, 0.0
        if math.hypot(m.x - px, m.z - pz) > MIGRATE_UNSEEN_RANGE and math.hypot(x - px, z - pz) > MIGRATE_UNSEEN_RANGE:
            m.x, m.z, m.y = x, z, float(ground_y(x, z))
            m.vx = m.vz = 0.0
        moved += 1
    return moved


@lru_cache(maxsize=1)
def _far_good_ids() -> frozenset[str]:
    from assets.professions.fishing import FISH_CATALOG
    from assets.professions.herbalism import HERB_CATALOG
    from assets.professions.mining import MINERAL_CATALOG

    gathered = [f"ing_{s.id}" for s in (*FISH_CATALOG, *HERB_CATALOG) if s.biome in _FAR_BIOMES]
    return frozenset(gathered + [f"min_{m.id}" for m in MINERAL_CATALOG if m.biome in _FAR_BIOMES])


def is_far_good(item: Any) -> bool:
    """True for a fish, herb or mineral that is only found across the sea."""
    iid = str(getattr(item, "item_id", "") or getattr(item, "id", "") or "")
    return iid.removesuffix("_shiny") in _far_good_ids()


def staple_offer(inventory: Any, sim: Any) -> tuple[int, Any, int] | None:
    """`(slot, item, copper each)` for the realm staple the clans would pay most for, or None if the pack has none."""
    best: tuple[int, Any, int] | None = None
    for idx, item in enumerate(inventory.active_bag.slots):
        if item is None or item.quantity <= 0 or is_far_good(item):
            continue
        if not item.item_id.startswith(("ing_", "min_")) or item.subtype not in _STAPLE_SUBTYPES:
            continue
        pay = int(round(vendor_sell_unit_price(item) * sim.hearthwind_staple_demand))
        if pay > 0 and (best is None or pay > best[2]):
            best = (idx, item, pay)
    return best


def barter_staple(inventory: Any, currency: Any, sim: Any) -> tuple[Any, int] | None:
    """Hand one unit of the best staple to the clans for copper. Each sale eases what they pay for the next."""
    offer = staple_offer(inventory, sim)
    if offer is None:
        return None
    idx, item, pay = offer
    if item.quantity > 1:
        item.quantity -= 1
    else:
        inventory.remove_slot(idx)
    currency.add(pay)
    sim.note_staple_delivered()
    return item, pay
