"""Unit tests for Delve Supply Consignment (AuctionHouse <-> LivingDungeonsSim)."""
from __future__ import annotations

import unittest

from assets.items import make_inventory_item
from core.auction_house import (
    SUPPLY_PRICE_CAP_MULT,
    SUPPLY_SALE_CUT,
    is_consignable,
    supply_price_cap,
)
from core.economy import vendor_buy_unit_price
from core.emergence import EmergenceManager
from core.inventory import Inventory


class TestDelveConsignment(unittest.TestCase):
    def test_consign_anti_flip_and_roundtrip(self) -> None:
        em = EmergenceManager(seed=11)
        ah = em.item_market.auction
        whet = make_inventory_item("forge_copper_whetstone", quantity=4)
        self.assertTrue(is_consignable(whet))
        # Anti-flip: consignment net payout is always strictly below vendor commodity buy price
        hp_pot = make_inventory_item("bolts", quantity=5)
        buy_p = vendor_buy_unit_price(hp_pot)
        cap = supply_price_cap(hp_pot)
        net_at_cap = cap - int(cap * SUPPLY_SALE_CUT)
        self.assertLess(net_at_cap, buy_p)
        self.assertLessEqual(SUPPLY_PRICE_CAP_MULT, 1.05)

        lot, msg = ah.consign_supply(whet, 4, cap * 10, hours=24)
        self.assertIsNotNone(lot, msg)
        self.assertLessEqual(lot.unit_price, supply_price_cap(whet))

        # Persistence roundtrip
        saved = ah.to_dict()
        em2 = EmergenceManager(seed=11)
        em2.item_market.auction.load_dict(saved)
        self.assertEqual(len(em2.item_market.auction.supply_lots), 1)
        self.assertEqual(em2.item_market.auction.supply_lots[0].qty, 4)

    def test_cheap_index_lowers_supply_cap_below_vendor_price(self) -> None:
        bolts = make_inventory_item("bolts", quantity=5)
        for index in (0.6, 0.8, 0.95, 1.0, 1.5):
            cap = supply_price_cap(bolts, index)
            net = cap - int(cap * SUPPLY_SALE_CUT)
            self.assertLess(net, vendor_buy_unit_price(bolts) * index, index)
        self.assertEqual(supply_price_cap(bolts, 1.5), supply_price_cap(bolts))

    def test_delve_crew_buys_consigned_supplies_and_pays_claims(self) -> None:
        em = EmergenceManager(seed=21)
        ah = em.item_market.auction
        whet = make_inventory_item("forge_silver_whetstone", quantity=6)
        lot, _ = ah.consign_supply(whet, 6, whet.value_copper, hours=48)
        self.assertIsNotNone(lot)

        before_claims = ah.pending_claims()
        em.living_dungeons._run_offscreen_delve(
            item_market=em.item_market,
            virtual_explorers=em.virtual_explorers,
        )
        self.assertGreater(em.living_dungeons.total_supplied_delves, 0)
        self.assertGreater(ah.pending_claims(), before_claims)
        # The sale toast (`main._update_auction_events`) reads both the gross price and the net payout.
        sold = [e for e in ah.pop_events() if e["kind"] == "sold"]
        self.assertTrue(sold)
        for event in sold:
            self.assertEqual(event["net"], event["price"] - int(event["price"] * SUPPLY_SALE_CUT))

        inv = Inventory()
        copper, _names = ah.collect(lambda it: inv.add_item(it) is not None)
        self.assertGreater(copper, 0)

    def test_delve_crew_buys_consigned_gem_as_prep(self) -> None:
        em = EmergenceManager(seed=21)
        ah = em.item_market.auction
        garnet = make_inventory_item("gem_blood_garnet", quantity=2)
        self.assertTrue(is_consignable(garnet))
        lot, msg = ah.consign_supply(garnet, 2, garnet.value_copper, hours=48)
        self.assertIsNotNone(lot, msg)

        for explorer in em.virtual_explorers.explorers:
            explorer.savings_copper = 50_000     # gems are dear: a broke leader would pass
        em.living_dungeons._run_offscreen_delve(
            item_market=em.item_market,
            virtual_explorers=em.virtual_explorers,
        )
        self.assertGreater(em.living_dungeons.total_supplied_delves, 0)
        self.assertGreater(ah.pending_claims(), 0)

    def test_expiry_and_cancel_return_unsold_items_via_claims(self) -> None:
        em = EmergenceManager(seed=31)
        ah = em.item_market.auction
        prism = make_inventory_item("forge_quartz_prism", quantity=3)
        lot1, _ = ah.consign_supply(prism, 3, prism.value_copper, hours=12)
        self.assertIsNotNone(lot1)
        ok, _ = ah.cancel_supply(lot1.uid)
        self.assertTrue(ok)
        inv = Inventory()
        _, names = ah.collect(lambda it: inv.add_item(it) is not None)
        self.assertIn("Quartz Focusing Prism", names)

        lot2, _ = ah.consign_supply(prism, 2, prism.value_copper, hours=12)
        self.assertIsNotNone(lot2)
        for _ in range(12):
            ah.step_hour()
        self.assertEqual(len(ah.supply_lots), 0)
        inv2 = Inventory()
        _, names2 = ah.collect(lambda it: inv2.add_item(it) is not None)
        self.assertIn("Quartz Focusing Prism", names2)


if __name__ == "__main__":
    unittest.main()
