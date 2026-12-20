"""Unit tests for Mercenary Supply Runs & Regional Trade Caravans."""
from __future__ import annotations

import unittest

from core.caravans import CARAVAN_HOURS, CARAVAN_STAKE, SUPPLY_RUN_FEE, SUPPLY_RUN_HOURS
from core.currency import Currency
from core.emergence import EmergenceManager
from core.inventory import Inventory


class TestCaravansAndSupplyRuns(unittest.TestCase):
    def test_supply_run_gathers_items_and_collects(self) -> None:
        em = EmergenceManager(seed=404)
        inv = Inventory()
        cur = Currency(1000)

        ok, msg = em.caravans.dispatch_supply_run(cur, ecology=em.ecology, has_escort=True)
        self.assertTrue(ok, msg)
        self.assertEqual(cur.total_copper, 1000 - SUPPLY_RUN_FEE)

        notices = em.caravans.tick_hours(SUPPLY_RUN_HOURS, ecology=em.ecology)
        self.assertEqual(len(notices), 1)
        self.assertEqual(em.caravans.supply_run.status, "ready")

        before_slots = inv.used_slots
        ok_c, msg_c = em.caravans.collect("supply", inv, cur)
        self.assertTrue(ok_c, msg_c)
        self.assertGreater(inv.used_slots, before_slots)
        self.assertEqual(em.caravans.completed_runs, 1)

    def test_trade_caravan_pays_copper_and_persists(self) -> None:
        em = EmergenceManager(seed=505)
        inv = Inventory()
        cur = Currency(1000)

        ok, msg = em.caravans.dispatch_caravan(cur, market=em.market, has_escort=True)
        self.assertTrue(ok, msg)
        self.assertEqual(cur.total_copper, 1000 - CARAVAN_STAKE)

        # Persistence roundtrip mid-caravan
        blob = em.to_dict()
        em2 = EmergenceManager(seed=505)
        em2.load_dict(blob)
        self.assertIsNotNone(em2.caravans.caravan)

        notices = em2.caravans.tick_hours(
            CARAVAN_HOURS,
            market=em2.market,
            ecology=em2.ecology,
            weather_fronts=em2.weather_fronts,
        )
        self.assertEqual(len(notices), 1)
        before_c = cur.total_copper
        ok_c, msg_c = em2.caravans.collect("caravan", inv, cur)
        self.assertTrue(ok_c, msg_c)
        self.assertGreater(cur.total_copper, before_c)
        self.assertEqual(em2.caravans.completed_caravans, 1)


if __name__ == "__main__":
    unittest.main()
