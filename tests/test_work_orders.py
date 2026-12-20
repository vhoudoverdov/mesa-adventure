"""Unit tests for Crafter Work Orders & Market Shortage Bounties."""
from __future__ import annotations

import unittest

from assets.items.cooking_items import add_ingredient_to_inventory
from assets.items.forgecraft_items import add_mineral_to_inventory
from assets.professions.fishing import FISH_CATALOG
from assets.professions.herbalism import HERB_CATALOG
from assets.professions.mining import MINERAL_CATALOG
from core.currency import Currency
from core.emergence import EmergenceManager
from core.inventory import Inventory
from core.work_orders import (
    BOUNTY_QTY,
    BOUNTY_REWARD_MULT,
    SHORTAGE_THRESHOLD,
    WORK_ORDER_SPECS,
)


class TestWorkOrdersAndBounties(unittest.TestCase):
    def test_place_tick_and_collect_gear_and_elixir_orders(self) -> None:
        em = EmergenceManager(seed=101)
        inv = Inventory()
        cur = Currency(5000)

        # Supply 5 ores for Brokk and 4 herbs for Mireille
        add_mineral_to_inventory(inv, MINERAL_CATALOG[0].id, 5, shiny=True)
        add_ingredient_to_inventory(inv, HERB_CATALOG[0].id, 4, shiny=False)

        ore_before = em.market.goods["ore"].stock
        o1, msg1 = em.work_orders.place_order("dwarven_forge", inv, cur, market=em.market)
        self.assertIsNotNone(o1, msg1)
        self.assertGreater(em.market.goods["ore"].stock, ore_before)

        o2, msg2 = em.work_orders.place_order("faire_apothecary", inv, cur, market=em.market)
        self.assertIsNotNone(o2, msg2)

        # Cannot collect before finished
        ok_early, _, _ = em.work_orders.collect_order("dwarven_forge", inv)
        self.assertFalse(ok_early)

        # Advance 16 hours -> both orders finish
        notices = em.work_orders.tick_hours(16.0)
        self.assertEqual(len(notices), 2)

        ok1, _, item1 = em.work_orders.collect_order("dwarven_forge", inv)
        self.assertTrue(ok1)
        self.assertIsNotNone(item1)

        ok2, _, item2 = em.work_orders.collect_order("faire_apothecary", inv)
        self.assertTrue(ok2)
        self.assertIsNotNone(item2)
        self.assertGreaterEqual(item2.quantity, 3)
        self.assertEqual(em.work_orders.completed_orders, 2)

    def test_shortage_bounty_triggers_relieves_market_and_respects_cooldown(self) -> None:
        em = EmergenceManager(seed=202)
        inv = Inventory()
        cur = Currency(0)

        # Force an ore shortage above SHORTAGE_THRESHOLD
        em.market.goods["ore"].index = SHORTAGE_THRESHOLD + 0.25
        bounty = em.work_orders.active_bounty("dwarven_forge", em.market)
        self.assertIsNotNone(bounty)
        self.assertEqual(bounty[0], "ore")

        add_mineral_to_inventory(inv, MINERAL_CATALOG[0].id, BOUNTY_QTY)
        stock_before = em.market.goods["ore"].stock
        ok, msg, reward = em.work_orders.fulfill_bounty(
            "dwarven_forge", inv, cur, em.market, guilds=em.guilds,
        )
        self.assertTrue(ok, msg)
        self.assertGreater(reward, 0)
        self.assertEqual(cur.total_copper, reward)
        self.assertGreater(em.market.goods["ore"].stock, stock_before)
        self.assertLess(BOUNTY_REWARD_MULT, 1.10)  # strictly non-flippable vs vendor commodity buy markup

        # Cooldown blocks immediate re-delivery at same vendor
        self.assertIsNone(em.work_orders.active_bounty("dwarven_forge", em.market))
        em.work_orders.tick_hours(13.0)
        self.assertIsNotNone(em.work_orders.active_bounty("dwarven_forge", em.market))

    def test_persistence_roundtrip_via_emergence(self) -> None:
        em = EmergenceManager(seed=303)
        inv = Inventory()
        cur = Currency(2000)
        add_ingredient_to_inventory(inv, FISH_CATALOG[0].id, 5)
        o, _ = em.work_orders.place_order("taiga_lodge", inv, cur, market=em.market)
        self.assertIsNotNone(o)

        blob = em.to_dict()
        em2 = EmergenceManager(seed=303)
        em2.load_dict(blob)
        restored = em2.work_orders.order_for_shop("taiga_lodge")
        self.assertIsNotNone(restored)
        self.assertEqual(restored.shop_id, "taiga_lodge")
        self.assertEqual(len(WORK_ORDER_SPECS), 8)


if __name__ == "__main__":
    unittest.main()
