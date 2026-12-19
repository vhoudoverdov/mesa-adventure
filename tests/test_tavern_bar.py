"""Tests for Pinecrest Inn bar seating, multi-sip cider, and Bramwell's pacing AI."""
from __future__ import annotations

import unittest

from assets.items.cooking_items import IngredientItem
from assets.tavern_bar import CIDER_COST_COPPER, CIDER_MAX_SIPS, TavernBarSession
from core.currency import Currency
from core.emergence import InnPantry
from core.interactions import resolve_contextual_interaction
from core.inventory import Inventory
from world.tavern_data import BAR_STOOL_X, BAR_STOOL_ZS, TavernWorldData


class TestTavernBar(unittest.TestCase):
    def test_bramwell_has_gentle_bar_pacing_ai(self) -> None:
        td = TavernWorldData(seed=42)
        inn = next(n for n in td.npcs if n.role == "innkeeper")
        self.assertGreaterEqual(len(inn.waypoints), 4)
        self.assertTrue(all(abs(wx - 9.1) < 0.05 and -3.6 <= wz <= 3.6 for wx, wz in inn.waypoints))

        zs_seen = []
        # Tick long enough for Bramwell to pace across the full bar (going off-camera from center seat)
        for _ in range(1200):
            td.update(0.05, 0.0, 0.0, 0.0, 0.0)
            zs_seen.append(inn.z)
        self.assertGreater(max(abs(z) for z in zs_seen), 2.5)
        self.assertTrue(8.8 <= inn.x <= 9.4)
        self.assertTrue(-3.6 <= inn.z <= 3.6)

    def test_closest_bar_seat_picks_nearest_stool(self) -> None:
        td = TavernWorldData(seed=7)
        for sz in BAR_STOOL_ZS:
            sx, chosen_z = td.closest_bar_seat(BAR_STOOL_X - 0.5, sz + 0.15)
            self.assertEqual(sx, BAR_STOOL_X)
            self.assertEqual(chosen_z, sz)

    def test_bar_interaction_prompt_offers_sit_at_bar(self) -> None:
        td = TavernWorldData(seed=1)
        inn = next(n for n in td.npcs if n.role == "innkeeper")
        ix = resolve_contextual_interaction(
            zone="tavern",
            px=BAR_STOOL_X,
            py=0.0,
            pz=inn.z,
            facing_deg=90.0,
            world_data=None,
            tavern_data=td,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "tavern_npc")
        self.assertEqual(ix.label, f"[F] Talk to {inn.name}")

    def test_cider_order_multi_sip_and_refill(self) -> None:
        sess = TavernBarSession()
        cur = Currency(total_copper=12)

        # Cannot order before sitting
        ok, _ = sess.order_cider(cur)
        self.assertFalse(ok)

        sess.sit(1.6)
        self.assertTrue(sess.is_active)
        self.assertTrue(sess.is_open)
        self.assertEqual(sess.seat_z, 1.6)
        self.assertEqual(sess.fill_ratio, 0.0)

        # Order first cider (5c)
        ok, msg = sess.order_cider(cur)
        self.assertTrue(ok)
        self.assertIn("cider", msg.lower())
        self.assertEqual(cur.total_copper, 12 - CIDER_COST_COPPER)
        self.assertTrue(sess.has_cider)
        self.assertEqual(sess.sips_remaining, CIDER_MAX_SIPS)
        self.assertAlmostEqual(sess.fill_ratio, 1.0)

        # Ordering again while the glass is completely full has no effect
        ok_full, msg_full = sess.order_cider(cur)
        self.assertFalse(ok_full)
        self.assertEqual(msg_full, "")
        self.assertEqual(cur.total_copper, 12 - CIDER_COST_COPPER)

        # Advance past short pour cooldown
        for _ in range(10):
            sess.update(0.05)

        # Drink all sips, verifying fill ratio decreases monotonically
        prev_ratio = sess.fill_ratio
        for expected_left in range(CIDER_MAX_SIPS - 1, -1, -1):
            did_sip, sip_msg = sess.take_sip()
            self.assertTrue(did_sip)
            self.assertTrue(sip_msg)
            self.assertEqual(sess.sips_remaining, expected_left)
            self.assertLess(sess.fill_ratio, prev_ratio)
            prev_ratio = sess.fill_ratio
            # Cooldown prevents instant double-sip
            did_spam, _ = sess.take_sip()
            self.assertFalse(did_spam)
            for _ in range(20):
                sess.update(0.05)

        # Empty glass prompt
        did_sip, empty_msg = sess.take_sip()
        self.assertFalse(did_sip)
        self.assertIn("empty", empty_msg.lower())

        # Refill succeeds (5c -> 2c left)
        ok, _ = sess.order_cider(cur)
        self.assertTrue(ok)
        self.assertEqual(cur.total_copper, 2)
        self.assertEqual(sess.sips_remaining, CIDER_MAX_SIPS)

        # Take a sip so the glass is no longer full, then third order is refused (only 2c left)
        for _ in range(10):
            sess.update(0.05)
        sess.take_sip()
        ok, broke_msg = sess.order_cider(cur)
        self.assertFalse(ok)
        self.assertIn("cider", broke_msg.lower())

        # Standing resets state
        sess.stand()
        self.assertFalse(sess.is_active)
        self.assertFalse(sess.has_cider)
        self.assertEqual(sess.sips_remaining, 0)

    def test_pantry_delivery_requires_and_consumes_inventory_item(self) -> None:
        pantry = InnPantry(fish=20.0, herbs=70.0)
        inv = Inventory()
        cur = Currency(total_copper=0)

        # Empty pack cannot deliver for infinite credit
        ok, _, _, pay, _ = pantry.deliver_from_inventory(inv, cur)
        self.assertFalse(ok)
        self.assertEqual(pay, 0)
        self.assertEqual(cur.total_copper, 0)

        # Add a stack of 2 fish
        trout = IngredientItem("brook_trout", "Brook Trout", "fish", "common", "Fresh trout.")
        self.assertIsNotNone(inv.add_item(trout.to_inventory_item(quantity=2)))

        # Delivery 1 consumes 1 from stack (1 remains)
        ok, kind, name, pay1, _ = pantry.deliver_from_inventory(inv, cur)
        self.assertTrue(ok)
        self.assertEqual(kind, "fish")
        self.assertEqual(name, "Brook Trout")
        self.assertGreater(pay1, 0)
        self.assertEqual(cur.total_copper, pay1)
        remaining = [s for s in inv.active_bag.slots if s is not None]
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].quantity, 1)

        # Delivery 2 consumes the last fish (pack now empty)
        ok, _, _, pay2, _ = pantry.deliver_from_inventory(inv, cur)
        self.assertTrue(ok)
        self.assertEqual(cur.total_copper, pay1 + pay2)
        self.assertEqual([s for s in inv.active_bag.slots if s is not None], [])

        # Delivery 3 fails cleanly with no extra credit
        ok, _, _, pay3, _ = pantry.deliver_from_inventory(inv, cur)
        self.assertFalse(ok)
        self.assertEqual(pay3, 0)
        self.assertEqual(cur.total_copper, pay1 + pay2)


if __name__ == "__main__":
    unittest.main()
