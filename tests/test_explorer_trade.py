"""Unit tests for explorer proximity interaction, coin purse, and peer-to-peer trading."""
from __future__ import annotations

import pathlib
import random
import sys
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assets.items.catalog import ITEM_CATALOG
from core.currency import Currency
from core.explorer_trade import (
    EXPLORER_INTERACT_RADIUS,
    TRADE_DECLINE_LINES,
    TRADE_GEAR_REPLACEMENT_DECLINE_LINES,
    TRADE_GEAR_REQS_DECLINE_LINES,
    TRADE_REFUSAL_LINES,
    ExplorerTradeSession,
    ensure_explorer_coin_purse,
    ensure_explorer_resources,
    explorer_level,
    find_nearby_explorer,
    item_trade_value_copper,
    TRADE_COOLDOWN_MAX,
    TRADE_REFUSAL_COOLDOWN_RANGE,
    pester_during_cooldown,
    roll_trade_initiation,
    start_trade_cooldown,
    trade_cooldown_remaining,
)
from core.inventory import Inventory, InventoryItem


class _DummyProfile:
    def __init__(self, handle: str = "smith_toren") -> None:
        self.handle = handle


class _DummyExplorer:
    def __init__(self, handle: str = "smith_toren", x: float = 0.0, z: float = 0.0, in_tavern: bool = False) -> None:
        self.profile = _DummyProfile(handle)
        self.x = x
        self.z = z
        self.in_tavern = in_tavern
        self.gear = None
        self.coin_purse = None


def _make_item(value_copper: int = 100, name: str = "Test Token", item_id: str | None = None) -> InventoryItem:
    if item_id is not None and item_id in ITEM_CATALOG:
        return InventoryItem.from_catalog(ITEM_CATALOG[item_id])
    return InventoryItem(
        item_id=item_id or f"test_{name.lower().replace(' ', '_')}",
        name=name,
        category="material",
        icon_key="generic",
        rarity="common",
        quantity=1,
        stackable=True,
        value_copper=value_copper,
    )


class TestExplorerTrade(unittest.TestCase):
    def test_find_nearby_explorer_skips_tavern_and_out_of_range(self) -> None:
        far = _DummyExplorer("far", x=20.0, z=0.0)
        tavern = _DummyExplorer("tav", x=1.0, z=0.0, in_tavern=True)
        near = _DummyExplorer("smith_toren", x=EXPLORER_INTERACT_RADIUS - 0.5, z=0.0)
        found = find_nearby_explorer(0.0, 0.0, [far, tavern, near])
        self.assertIs(found, near)
        self.assertIsNone(find_nearby_explorer(0.0, 0.0, [far, tavern]))

    def test_ensure_explorer_coin_purse_is_stable_currency(self) -> None:
        sp = _DummyExplorer("smith_toren")
        p1 = ensure_explorer_coin_purse(sp)
        self.assertIsInstance(p1, Currency)
        self.assertGreater(p1.total_copper, 0)
        p2 = ensure_explorer_coin_purse(sp)
        self.assertIs(p1, p2)

    def test_purse_and_cards_follow_the_real_explorer_level(self) -> None:
        from assets.npcs.explorer_gear import gear_for_handle

        def explorer(handle: str, geared: bool) -> SimpleNamespace:
            return SimpleNamespace(
                profile=SimpleNamespace(handle=handle), gear=gear_for_handle(handle) if geared else None
            )

        for handle in ("watch_garrick", "trout_wizard", "mesa_milo"):
            geared, bare = explorer(handle, True), explorer(handle, False)
            level = geared.gear.char_level
            self.assertGreater(level, 1)
            self.assertEqual((explorer_level(geared), explorer_level(bare, default=10)), (level, 10))
            extra = ensure_explorer_coin_purse(geared).total_copper - ensure_explorer_coin_purse(bare).total_copper
            self.assertEqual(extra, (level - 1) * 120)
        garrick = explorer("watch_garrick", True), explorer("watch_garrick", False)
        self.assertNotEqual(ensure_explorer_resources(garrick[0]), ensure_explorer_resources(garrick[1]))

    def test_roll_trade_initiation_can_accept_or_refuse(self) -> None:
        sp = _DummyExplorer("smith_toren")
        ok, msg = roll_trade_initiation(sp, rng=random.Random(1), accept_chance=1.0)
        self.assertTrue(ok)
        self.assertEqual(msg, "")
        ok_no, ref = roll_trade_initiation(sp, rng=random.Random(1), accept_chance=0.0)
        self.assertFalse(ok_no)
        self.assertIn(ref, TRADE_REFUSAL_LINES)

    def test_refusal_cooldown_blocks_and_pestering_extends_it(self) -> None:
        sp = _DummyExplorer("smith_toren")
        self.assertEqual(trade_cooldown_remaining(sp, 100.0), 0.0)
        length = start_trade_cooldown(sp, 100.0, rng=random.Random(3))
        lo, hi = TRADE_REFUSAL_COOLDOWN_RANGE
        self.assertTrue(lo <= length <= hi)
        self.assertAlmostEqual(trade_cooldown_remaining(sp, 100.0), length)
        before = trade_cooldown_remaining(sp, 200.0)
        pester_during_cooldown(sp, 200.0, rng=random.Random(3))
        self.assertGreater(trade_cooldown_remaining(sp, 200.0), before)
        for _ in range(100):
            pester_during_cooldown(sp, 200.0, rng=random.Random(3))
        self.assertLessEqual(trade_cooldown_remaining(sp, 200.0), TRADE_COOLDOWN_MAX)
        self.assertEqual(trade_cooldown_remaining(sp, 100.0 + length + TRADE_COOLDOWN_MAX + 1), 0.0)

    def test_trade_requires_both_sides_to_offer_before_confirm(self) -> None:
        sp = _DummyExplorer("smith_toren")
        inv = Inventory()
        cur = Currency(total_copper=500)
        exp_item = _make_item(value_copper=120, name="Ore Sample")
        sess = ExplorerTradeSession(sp, inv, cur, explorer_items=[exp_item], explorer_copper=0)
        self.assertFalse(sess.can_confirm())
        outcome, _ = sess.player_press_confirm()
        self.assertEqual(outcome, "blocked")

    def test_trade_declines_unfair_offer_and_accepts_fair_offer(self) -> None:
        sp = _DummyExplorer("smith_toren")
        inv = Inventory()
        cur = Currency(total_copper=2000)
        cheap = _make_item(value_copper=10, name="Pebble")
        fair = _make_item(value_copper=200, name="Fine Ingot")
        exp_item = _make_item(value_copper=180, name="Shield Strap")
        inv.add_item(cheap)
        inv.add_item(fair)

        sess = ExplorerTradeSession(sp, inv, cur, explorer_items=[exp_item], explorer_copper=0, rng=random.Random(42))
        ok, _ = sess.add_player_slot(0)
        self.assertTrue(ok)
        outcome, msg = sess.player_press_confirm(rng=random.Random(42))
        self.assertEqual(outcome, "declined")
        self.assertIn(msg, TRADE_DECLINE_LINES)
        self.assertFalse(sess.completed)

        # Replace with fair item and confirm -> completes atomically
        sess.remove_player_offer(0)
        ok, _ = sess.add_player_slot(1)
        self.assertTrue(ok)
        self.assertGreaterEqual(item_trade_value_copper(fair), item_trade_value_copper(exp_item))
        outcome, _ = sess.player_press_confirm(rng=random.Random(42))
        self.assertEqual(outcome, "completed")
        self.assertTrue(sess.completed)
        bag_names = [it.name for it in inv.active_bag.slots if it is not None]
        self.assertIn("Shield Strap", bag_names)
        self.assertNotIn("Fine Ingot", bag_names)

    def test_trade_swaps_coin_with_explorer_purse(self) -> None:
        sp = _DummyExplorer("smith_toren")
        purse = ensure_explorer_coin_purse(sp)
        start_exp_c = purse.total_copper
        inv = Inventory()
        cur = Currency(total_copper=1000)
        exp_item = _make_item(value_copper=100, name="Lantern Oil")
        sess = ExplorerTradeSession(sp, inv, cur, explorer_items=[exp_item], explorer_copper=50, rng=random.Random(7))
        fair_offer = sess.explorer_offer.total_value_copper()
        sess.set_player_copper(fair_offer)
        outcome, _ = sess.player_press_confirm(rng=random.Random(7))
        self.assertEqual(outcome, "completed")
        self.assertEqual(cur.total_copper, 1000 - fair_offer + 50)
        self.assertEqual(purse.total_copper, start_exp_c + fair_offer - 50)

    def test_explorer_sometimes_waits_for_player_offer_first(self) -> None:
        sp = _DummyExplorer("smith_toren")
        inv = Inventory()
        inv.add_item(_make_item(value_copper=80, name="Travel Ration"))
        cur = Currency(total_copper=500)
        # Find a seed that triggers wait-first vs immediate offer
        wait_sess = None
        imm_sess = None
        for seed in range(50):
            s = ExplorerTradeSession(sp, inv, cur, rng=random.Random(seed))
            if s.explorer_waiting and wait_sess is None:
                wait_sess = s
            elif not s.explorer_waiting and imm_sess is None:
                imm_sess = s
            if wait_sess is not None and imm_sess is not None:
                break
        self.assertIsNotNone(wait_sess)
        self.assertIsNotNone(imm_sess)
        assert wait_sess is not None
        self.assertFalse(wait_sess.explorer_offer.has_offer())
        self.assertIn("waiting", wait_sess.status_message.lower())
        # Adding player's first item reveals the explorer's offer immediately
        wait_sess.add_player_slot(0)
        self.assertFalse(wait_sess.explorer_waiting)
        self.assertTrue(wait_sess.explorer_offer.has_offer())

    def test_default_session_rolls_non_empty_explorer_offer(self) -> None:
        sp = _DummyExplorer("smith_toren")
        inv = Inventory()
        cur = Currency(total_copper=500)
        sess = ExplorerTradeSession(sp, inv, cur, rng=random.Random(123))
        if sess.explorer_waiting:
            sess.set_player_copper(50)
        self.assertTrue(sess.explorer_offer.has_offer())
        self.assertGreaterEqual(len(sess.explorer_offer.items), 1)
        self.assertFalse(sess.can_confirm() and not sess.player_offer.has_offer())

    def test_persistent_resources_deduct_and_absorb_on_trade(self) -> None:
        sp = _DummyExplorer("fen_fiona")
        stash = ensure_explorer_resources(sp)
        self.assertGreater(len(stash), 0)
        res_id, start_qty = next(iter(stash.items()))
        from assets.items import make_inventory_item

        offer_qty = min(2, start_qty)
        exp_item = make_inventory_item(res_id, quantity=offer_qty)
        player_res_id = next(k for k in stash if k != res_id)
        player_start_in_stash = stash[player_res_id]
        player_item = make_inventory_item(player_res_id, quantity=1)

        inv = Inventory()
        inv.add_item(player_item)
        cur = Currency(total_copper=2000)
        sess = ExplorerTradeSession(sp, inv, cur, explorer_items=[exp_item], explorer_copper=0, rng=random.Random(9))
        sess.add_player_slot(0)
        shortfall = max(0, sess.explorer_offer.total_value_copper() - sess.player_offer.total_value_copper())
        if shortfall > 0:
            sess.set_player_copper(shortfall)
        outcome, _ = sess.player_press_confirm(rng=random.Random(9))
        self.assertEqual(outcome, "completed")
        self.assertEqual(stash.get(res_id, 0), start_qty - offer_qty)
        self.assertEqual(stash.get(player_res_id, 0), player_start_in_stash + 1)

    def test_equipped_gear_swap_checks_slot_and_requirements(self) -> None:
        from assets.npcs.explorer_gear import build_explorer_gear
        from assets.items import make_inventory_item

        sp = _DummyExplorer("smith_toren")
        gear = build_explorer_gear("smith_toren")
        self.assertIsNotNone(gear)
        sp.gear = gear
        old_wpn = gear.equipped("weapon")
        self.assertIsNotNone(old_wpn)
        start_rev = gear.revision

        # 1. Coin-only offer for equipped weapon -> declined (needs comparable same-slot replacement)
        inv = Inventory()
        cur = Currency(total_copper=50000)
        sess = ExplorerTradeSession(sp, inv, cur, explorer_items=[old_wpn], explorer_copper=0, rng=random.Random(1))
        sess.set_player_copper(item_trade_value_copper(old_wpn) + 100)
        outcome, msg = sess.player_press_confirm(rng=random.Random(1))
        self.assertEqual(outcome, "declined")
        self.assertIn(msg, TRADE_GEAR_REPLACEMENT_DECLINE_LINES)
        self.assertIs(gear.equipped("weapon"), old_wpn)

        # 2. Comparable weapon that explorer meets requirements for -> swaps, equips replacement, bumps revision
        repl = make_inventory_item(old_wpn.item_id)
        inv2 = Inventory()
        inv2.add_item(repl)
        sess2 = ExplorerTradeSession(sp, inv2, cur, explorer_items=[old_wpn], explorer_copper=0, rng=random.Random(1))
        sess2.add_player_slot(0)
        outcome2, _ = sess2.player_press_confirm(rng=random.Random(1))
        self.assertEqual(outcome2, "completed")
        self.assertIs(gear.equipped("weapon"), repl)
        self.assertFalse(old_wpn.equipped)
        self.assertIn(old_wpn, inv2.active_bag.slots)
        self.assertGreater(gear.revision, start_rev)

        # 3. Replacement with unmet requirements (high-level caster staff / low level explorer) -> declined
        gear.set_char_level(1)
        high_wpn = make_inventory_item("starforged_claymore")
        cur_wpn = gear.equipped("weapon")
        inv3 = Inventory()
        inv3.add_item(high_wpn)
        sess3 = ExplorerTradeSession(sp, inv3, cur, explorer_items=[cur_wpn], explorer_copper=0, rng=random.Random(1))
        sess3.add_player_slot(0)
        outcome3, msg3 = sess3.player_press_confirm(rng=random.Random(1))
        self.assertEqual(outcome3, "declined")
        self.assertIn(msg3, TRADE_GEAR_REQS_DECLINE_LINES)
        self.assertIs(gear.equipped("weapon"), cur_wpn)

    def test_main_has_no_y_wave_hotkey(self) -> None:
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertNotIn('elif key == "y":', src)
        self.assertNotIn('Y / G', src)


if __name__ == "__main__":
    unittest.main()
