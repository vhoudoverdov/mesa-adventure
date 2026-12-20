"""Unit tests for Gear Salvage & Smelting in Forgecraft."""
from __future__ import annotations

import random
import unittest

from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.professions import forgecraft as fc
from assets.professions.core import PlayerProfile
from core.economy import vendor_buy_unit_price


class TestGearSalvage(unittest.TestCase):
    def test_salvage_fighter_caster_and_leather_gear(self) -> None:
        profile = PlayerProfile()
        fighter_id = next(
            k for k, v in ITEM_CATALOG.items()
            if getattr(v, "category", "") == "armor" and getattr(v, "armor_class", "") == "fighter"
        )
        caster_id = next(
            k for k, v in ITEM_CATALOG.items()
            if getattr(v, "category", "") == "armor" and getattr(v, "armor_class", "") == "caster"
        )
        leather_id = next(
            k for k, v in ITEM_CATALOG.items()
            if getattr(v, "category", "") == "armor" and getattr(v, "armor_class", "") == "leather"
        )
        items = [make_inventory_item(iid) for iid in (fighter_id, caster_id, leather_id)]
        for it in items:
            self.assertTrue(fc.is_salvageable(it))

        res = fc.salvage_gear(profile, items, rng=random.Random(7))
        self.assertEqual(res.items_salvaged, 3)
        self.assertGreater(res.xp_gained, 0)
        self.assertGreaterEqual(len(res.outputs), 2)
        for out_id, qty in res.outputs:
            self.assertIsNotNone(get_item(out_id))
            self.assertGreater(qty, 0)

    def test_salvage_is_never_vendor_flippable(self) -> None:
        profile = PlayerProfile()
        profile.get_profession("mining").level = 10
        rng = random.Random(19)
        for item_id, spec in list(ITEM_CATALOG.items())[:80]:
            inv_it = make_inventory_item(item_id, rng=rng)
            if not fc.is_salvageable(inv_it):
                continue
            buy_cost = vendor_buy_unit_price(inv_it)
            res = fc.salvage_gear(profile, [inv_it], rng=rng)
            yield_val = sum(get_item(oid).value_copper * qty for oid, qty in res.outputs)
            self.assertLess(yield_val, buy_cost, f"Salvaging {item_id} yielded {yield_val}c >= buy {buy_cost}c")


if __name__ == "__main__":
    unittest.main()
