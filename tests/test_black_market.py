"""Unit tests for the Greenwood Fence (night-only black market, hot goods, barter)."""
from __future__ import annotations

import random
import unittest
import zlib
from types import SimpleNamespace

from assets.items import make_inventory_item
from core import black_market as bm
from core.caravans import CARAVAN_HOURS, CaravanSim
from core.auction_house import COURIER_ROBBERY_PERMILLE, AuctionHouse, hot_goods_hours, is_consignable, is_listable
from core.currency import Currency
from core.emergence import EmergenceManager
from core.inventory import Inventory, InventoryItem
from core.interactions import resolve_contextual_interaction
from world.fortress_data import FortressWorldData


class TestFenceAccess(unittest.TestCase):
    def test_night_window_matches_forestmen_toll(self) -> None:
        for t in (18.0, 21.5, 23.9, 0.0, 3.0, 5.99):
            self.assertTrue(bm.is_night(t), t)
        for t in (6.0, 9.0, 12.0, 17.99):
            self.assertFalse(bm.is_night(t), t)

    def test_vex_halves_the_door_fee(self) -> None:
        from assets.monsters.mercenary import create_mercenary

        vex = create_mercenary("merc_rogue", "vex", 0.0, 0.0)
        self.assertTrue(bm.knows_the_crew(vex))
        self.assertFalse(bm.knows_the_crew(None))  # nobody hired, or away on an errand
        self.assertFalse(bm.knows_the_crew(create_mercenary("merc_barbarian", "torvald", 0.0, 0.0)))
        vex.hp = 0
        self.assertFalse(bm.knows_the_crew(vex))

        self.assertEqual(bm.door_fee_copper(), bm.FENCE_FEE_COPPER)
        self.assertEqual(bm.door_fee_copper(with_vex=True), bm.FENCE_FEE_COPPER // 2)
        trusted = SimpleNamespace(fence_fee_multiplier=lambda: 0.5)  # stacks with Greenwood standing
        self.assertEqual(bm.door_fee_copper(trusted, with_vex=True), bm.door_fee_copper(trusted) // 2)

        text = bm.vex_fee_text(45, 90)
        for thief in bm.THIEVES:
            self.assertIn(thief.name, text)
        for bit in ("Vex", "exception", "Half", "45c", "90c"):
            self.assertIn(bit, text)

    def test_fee_pass_lasts_until_dawn(self) -> None:
        sim = bm.BlackMarketSim()
        self.assertFalse(sim.has_pass())
        sim.pay_fee(20.0)  # 10h to dawn
        sim.tick_hours(9.0)
        self.assertTrue(sim.has_pass())
        sim.tick_hours(1.5)
        self.assertFalse(sim.has_pass())

    def test_interaction_only_when_open_and_near(self) -> None:
        data = FortressWorldData()
        fx, fz = data.fence_pos
        data.fence_open = False
        ix = resolve_contextual_interaction(
            zone="fortress", px=fx, py=0.0, pz=fz - 0.5, facing_deg=0.0, world_data=None, fortress_data=data
        )
        self.assertTrue(ix is None or ix.kind != "fortress_fence")
        data.fence_open = True
        ix = resolve_contextual_interaction(
            zone="fortress", px=fx, py=0.0, pz=fz - 0.5, facing_deg=0.0, world_data=None, fortress_data=data
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "fortress_fence")


class TestShelf(unittest.TestCase):
    def test_shelf_is_small_deterministic_and_tagged(self) -> None:
        a, b = bm.roll_shelf(3), bm.roll_shelf(3)
        self.assertEqual([e["uid"] for e in a], [e["uid"] for e in b])
        self.assertEqual([e["item"]["item_id"] for e in a], [e["item"]["item_id"] for e in b])
        self.assertLessEqual(len(a), bm.SHELF_SIZE)
        self.assertGreaterEqual(len(a), 3)
        for e in a:
            self.assertIn(e["source"], bm.SOURCES)
            self.assertEqual(e["item"]["stats"]["Provenance"], bm.SOURCES[e["source"]][0])
            self.assertTrue(0.5 <= e["ask"] <= 0.9)

    def test_shelf_turns_over_and_chronicles_quietly(self) -> None:
        sim = bm.BlackMarketSim()
        first = [e["uid"] for e in sim.shelf]
        lines = sim.tick_hours(bm.SHELF_HOURS + 1.0)
        self.assertNotEqual(first, [e["uid"] for e in sim.shelf])
        self.assertEqual(len(lines), 1)
        self.assertIn("Greenwood Fence", lines[0])

    def test_save_roundtrip(self) -> None:
        sim = bm.BlackMarketSim()
        sim.tick_hours(60.0)
        sim.pay_fee(19.0)
        sim.purse.spend(100)
        data = sim.to_dict()
        other = bm.BlackMarketSim()
        other.load_dict(data)
        self.assertEqual(other.clock_h, sim.clock_h)
        self.assertEqual([e["uid"] for e in other.shelf], [e["uid"] for e in sim.shelf])
        self.assertEqual(other.purse.total_copper, sim.purse.total_copper)
        self.assertEqual(other.pass_until, sim.pass_until)

    def test_emergence_persists_and_feeds_chronicle_without_toast(self) -> None:
        em = EmergenceManager(seed=7)
        em.tick_game_hours(bm.SHELF_HOURS + 2.0)
        data = em.to_dict()
        self.assertIn("black_market", data)
        em2 = EmergenceManager(seed=7)
        em2.load_dict(data)
        self.assertEqual(em2.black_market.epoch, em.black_market.epoch)
        self.assertTrue(any("Greenwood Fence" in e for e in em.world_events))

    def test_quill_is_a_satellite_member(self) -> None:
        sim = bm.BlackMarketSim()
        self.assertIn("Quill Marrowmere", sim.quill_line("the Pinecrest road"))
        seen = {sim.remark(__import__("random").Random(i)) for i in range(60)}
        self.assertTrue(any("Quill" in s for s in seen))


class TestHotGoods(unittest.TestCase):
    def setUp(self) -> None:
        self.sim = bm.BlackMarketSim()
        bm.set_clock_provider(lambda: self.sim.clock_h)

    def _buy_first(self) -> tuple[Inventory, Currency, InventoryItem]:
        inv, cur = Inventory(), Currency(total_copper=50_000)
        s = bm.FenceTradeSession(self.sim, inv, cur)
        self.assertTrue(s.explorer_slot_clicked(s.cheapest_idx()))
        s.set_player_copper(s.ask_total())
        outcome, _ = s.player_press_confirm()
        self.assertEqual(outcome, "completed")
        bought = next(it for b in inv.bags for it in b.slots if it is not None and it.hot_until > 0.0)
        return inv, cur, bought

    def test_purchase_is_hot_and_auction_house_refuses_until_it_cools(self) -> None:
        _, _, item = self._buy_first()
        self.assertGreater(hot_goods_hours(item), 0.0)
        self.assertFalse(is_listable(item))
        self.assertFalse(is_consignable(item))
        # Cooldown is pegged to the House's longest listing (48h) plus rarity.
        self.assertGreaterEqual(item.hot_until - self.sim.clock_h, 48.0)
        self.sim.tick_hours(200.0)
        self.assertEqual(hot_goods_hours(item), 0.0)

    def test_hot_stamp_survives_inventory_roundtrip(self) -> None:
        item = make_inventory_item("short_sword")
        item.hot_until = 123.4
        again = InventoryItem.from_dict(item.to_dict())
        self.assertAlmostEqual(again.hot_until, 123.4, places=1)
        self.assertNotIn("hot_until", make_inventory_item("short_sword").to_dict())

    def test_rarer_goods_run_hotter(self) -> None:
        common = SimpleNamespace(rarity="common")
        sacred = SimpleNamespace(rarity="sacred")
        self.assertGreater(bm.hot_hours_for(sacred), bm.hot_hours_for(common))


class TestBarter(unittest.TestCase):
    def setUp(self) -> None:
        self.sim = bm.BlackMarketSim()
        bm.set_clock_provider(lambda: self.sim.clock_h)

    def test_fixed_price_no_lucky_rolls(self) -> None:
        inv, cur = Inventory(), Currency(total_copper=50_000)
        s = bm.FenceTradeSession(self.sim, inv, cur)
        s.explorer_slot_clicked(s.cheapest_idx())
        s.set_player_copper(max(1, s.ask_total() - 1))
        for _ in range(25):
            outcome, _ = s.player_press_confirm()
            self.assertEqual(outcome, "declined")
        self.assertEqual(cur.total_copper, 50_000)

    def test_barter_goods_are_credited_below_fair_value(self) -> None:
        inv, cur = Inventory(), Currency(total_copper=0)
        gift = make_inventory_item("short_sword")
        idx = inv.add_item(gift)
        s = bm.FenceTradeSession(self.sim, inv, cur)
        s.explorer_slot_clicked(s.cheapest_idx())
        ok, _ = s.add_player_slot(idx)
        self.assertTrue(ok)
        credit = s.player_credit()
        self.assertLess(credit, bm.item_trade_value_copper(gift))
        self.assertEqual(credit, int(bm.item_trade_value_copper(gift) * bm.FENCE_BUY_RATE))

    def test_mixed_goods_and_copper_complete_and_clear_the_slot(self) -> None:
        inv, cur = Inventory(), Currency(total_copper=100_000)
        idx = inv.add_item(make_inventory_item("short_sword"))
        s = bm.FenceTradeSession(self.sim, inv, cur)
        s.explorer_slot_clicked(s.cheapest_idx())
        s.add_player_slot(idx)
        shortfall = max(0, s.ask_total() - s.player_credit())
        s.set_player_copper(shortfall)
        before_shelf = len(self.sim.shelf)
        purse_before = self.sim.purse.total_copper
        outcome, _ = s.player_press_confirm()
        self.assertEqual(outcome, "completed")
        self.assertEqual(len(self.sim.shelf), before_shelf - 1)
        self.assertEqual(self.sim.purse.total_copper, purse_before + shortfall)
        self.assertEqual(cur.total_copper, 100_000 - shortfall)

    def test_nothing_to_buy_blocks_confirm(self) -> None:
        inv, cur = Inventory(), Currency(total_copper=500)
        s = bm.FenceTradeSession(self.sim, inv, cur)
        s.set_player_copper(100)
        self.assertEqual(s.player_press_confirm()[0], "blocked")


class _Always(random.Random):
    """RNG whose `random()` always returns `v` (forces ambushes / scouting rolls)."""

    def __init__(self, v: float = 0.0) -> None:
        super().__init__(1)
        self._v = v

    def random(self) -> float:  # type: ignore[override]
        return self._v


def _lot(uid: int = 1, lost_in: str = "", rarity: str = "magic", item: dict | None = None, hours: float = 0.0):
    return SimpleNamespace(uid=uid, lost_in=lost_in, rarity=rarity, name="Test Relic", lost_item=item, lost_hours=hours)


class TestRealGoods(unittest.TestCase):
    def setUp(self) -> None:
        self.sim = bm.BlackMarketSim(rng=_Always(0.0))
        bm.set_clock_provider(lambda: self.sim.clock_h)

    def _sword(self) -> dict:
        return make_inventory_item("short_sword").to_dict()

    def test_ambushed_caravan_cargo_reaches_the_shelf_and_leaves_the_caravan(self) -> None:
        cs = CaravanSim(rng=_Always(0.0))  # random() == 0.0 -> always ambushed
        cur = Currency(total_copper=1_000)
        self.assertTrue(cs.dispatch_caravan(cur)[0])
        cs.tick_hours(CARAVAN_HOURS + 1.0)
        self.assertEqual(len(cs.seized), 1)
        taken = self.sim.collect_from_world(1.0, caravans=cs)
        self.assertEqual(taken, 1)
        self.assertEqual(cs.seized, [])  # drained: the cargo exists in exactly one place
        e = self.sim.shelf[0]
        self.assertTrue(e["real"])
        self.assertEqual(e["source"], "hijacked")
        self.assertEqual(InventoryItem.from_dict(e["item"]).stats["Provenance"], bm.SOURCES["hijacked"][0])
        self.assertGreaterEqual(InventoryItem.from_dict(e["item"]).quantity, 2)
        self.assertIn("Raiders hit", self.sim.rumors[0])

    def test_safe_caravan_seizes_nothing(self) -> None:
        cs = CaravanSim(rng=_Always(0.99))
        cs.dispatch_caravan(Currency(total_copper=1_000))
        cs.tick_hours(CARAVAN_HOURS + 1.0)
        self.assertEqual(cs.seized, [])

    def test_unsold_auction_lot_is_fenced_and_leaves_the_ledger(self) -> None:
        uid = next(u for u in range(500) if bm._crc(f"fence-unsold|{u}|0") % 100 < bm.UNSOLD_TAKE_PCT)
        lots = [_lot(uid=77)]
        ah = SimpleNamespace(pop_unsold=lambda: [
            {"uid": uid, "lot_uid": 77, "name": "Test Relic", "rarity": "magic", "item": self._sword()}
        ])
        im = SimpleNamespace(auction=ah, lots=lots)
        self.assertEqual(self.sim.collect_from_world(1.0, item_market=im), 1)
        self.assertEqual(lots, [])
        self.assertEqual(self.sim.shelf[0]["source"], "estate")

    def test_sacred_and_unlucky_lots_are_not_fenced(self) -> None:
        uid = next(u for u in range(500) if bm._crc(f"fence-unsold|{u}|0") % 100 < bm.UNSOLD_TAKE_PCT)
        bad = next(u for u in range(500) if bm._crc(f"fence-unsold|{u}|0") % 100 >= bm.UNSOLD_TAKE_PCT)
        rows = [
            {"uid": uid, "lot_uid": 1, "name": "Holy", "rarity": "sacred", "item": self._sword()},
            {"uid": bad, "lot_uid": 2, "name": "Meh", "rarity": "common", "item": self._sword()},
        ]
        lots = [_lot(uid=1), _lot(uid=2)]
        im = SimpleNamespace(auction=SimpleNamespace(pop_unsold=lambda: rows), lots=lots)
        self.assertEqual(self.sim.collect_from_world(1.0, item_market=im), 0)
        self.assertEqual(len(lots), 2)

    def test_abandoned_relic_is_scouted_out_of_the_dungeon(self) -> None:
        em = EmergenceManager(seed=11)
        im = em.item_market
        lot = im.mark_lot_lost("crownwatch_catacombs", rng=random.Random(3))
        self.assertIsNotNone(lot)
        lot.rarity, lot.lost_hours = "magic", bm.SCOUT_MIN_HOURS + 2.0
        sim = bm.BlackMarketSim(rng=_Always(0.0))
        self.assertEqual(sim.collect_from_world(1.0, item_market=im), 1)
        self.assertEqual(im.lost_lots("crownwatch_catacombs"), [])
        self.assertEqual(sim.shelf[0]["source"], "scouted")
        self.assertTrue(sim.shelf[0]["real"])

    def test_fresh_relics_are_left_for_the_player(self) -> None:
        em = EmergenceManager(seed=11)
        lot = em.item_market.mark_lot_lost("crownwatch_catacombs", rng=random.Random(3))
        lot.rarity, lot.lost_hours = "magic", 2.0
        self.assertEqual(bm.BlackMarketSim(rng=_Always(0.0)).collect_from_world(1.0, item_market=em.item_market), 0)
        self.assertEqual(len(em.item_market.lost_lots("crownwatch_catacombs")), 1)

    def test_scarcity_thin_shelf_grows_with_real_goods_and_never_goes_bare(self) -> None:
        self.assertEqual([bm.BlackMarketSim.lifted_target(n) for n in range(5)], [4, 3, 2, 2, 2])
        sizes = []
        for n in range(6):
            sim = bm.BlackMarketSim(rng=_Always(0.0))
            for i in range(n):
                sim._taken_this_tick = 0
                sim.accept_goods(self._sword(), "estate", note="x")
            sim.epoch = -1
            sim.ensure_shelf()
            sizes.append(len(sim.shelf))
            self.assertLessEqual(len(sim.shelf), bm.SHELF_SIZE)
            self.assertGreaterEqual(len([e for e in sim.shelf if not e.get("real")]), bm.LIFTED_MIN)
        self.assertEqual(sizes[0], 4)           # nothing happening in the world: thin shelf
        self.assertEqual(sizes[bm.REAL_MAX], bm.SHELF_SIZE)  # a busy world fills it

    def test_fill_is_only_lifted_or_contraband(self) -> None:
        for ep in range(6):
            for e in bm.roll_shelf(ep):
                self.assertIn(e["source"], ("lifted", "contraband"))

    def test_real_goods_move_on_after_four_days_and_the_oldest_makes_room(self) -> None:
        sim = self.sim
        sim.accept_goods(self._sword(), "estate", note="x")
        sim.tick_hours(bm.REAL_KEEP_H - 1.0)
        self.assertEqual(len(sim.real_entries()), 1)
        sim.tick_hours(2.0)
        self.assertEqual(len(sim.real_entries()), 0)
        for _ in range(bm.REAL_MAX + 2):
            sim._taken_this_tick = 0
            sim.accept_goods(self._sword(), "estate", note="x")
        self.assertEqual(len(sim.real_entries()), bm.REAL_MAX)
        self.assertLessEqual(len(sim.shelf), bm.SHELF_SIZE)

    def test_intake_is_throttled_per_tick(self) -> None:
        sim = self.sim
        for _ in range(5):
            if sim.real_room():
                sim.accept_goods(self._sword(), "estate", note="x")
        self.assertEqual(len(sim.real_entries()), bm.INTAKE_PER_TICK)

    def test_real_goods_persist_and_are_quoted_in_remarks(self) -> None:
        self.sim.accept_goods(self._sword(), "hijacked", note="came off the Dwarven Ore Train")
        other = bm.BlackMarketSim()
        other.load_dict(self.sim.to_dict())
        self.assertEqual([e["uid"] for e in other.shelf], [e["uid"] for e in self.sim.shelf])
        self.assertTrue(other.shelf[0]["real"])
        self.assertEqual(other.intake_seq, self.sim.intake_seq)
        self.sim.shelf = [self.sim.shelf[0]]
        self.assertIn("Dwarven Ore Train", self.sim.remark(_Always(0.4)))

    def test_cargo_stack_can_be_bought_and_runs_hot(self) -> None:
        cs = CaravanSim(rng=_Always(0.0))
        cs.dispatch_caravan(Currency(total_copper=1_000))
        cs.tick_hours(CARAVAN_HOURS + 1.0)
        self.sim.collect_from_world(1.0, caravans=cs)
        inv, cur = Inventory(), Currency(total_copper=10_000_000)
        s = bm.FenceTradeSession(self.sim, inv, cur)
        s.explorer_slot_clicked(0)
        s.set_player_copper(s.ask_total())
        self.assertEqual(s.player_press_confirm()[0], "completed")
        got = [i for i in inv.active_bag.slots if i is not None and i.hot_until > 0]
        self.assertEqual(len(got), 1)
        self.assertFalse(is_listable(got[0]))


class TestCourierRobbery(unittest.TestCase):
    def setUp(self) -> None:
        self.sim = bm.BlackMarketSim(rng=_Always(0.0))
        bm.set_clock_provider(lambda: self.sim.clock_h)

    @staticmethod
    def _house() -> AuctionHouse:
        ah = AuctionHouse.__new__(AuctionHouse)
        ah._robbed, ah._unsold = [], []
        return ah

    @staticmethod
    def _listing(uid: int, rarity: str = "magic", mine: bool = False):
        return SimpleNamespace(
            uid=uid, is_player_listing=mine, rarity=rarity, name="Test Blade", bidder="Lord Corvane",
            item=make_inventory_item("short_sword").to_dict(),
        )

    def _hit_uid(self, start: int = 0) -> int:
        return next(u for u in range(start, 20000) if zlib.crc32(f"courier|{u}".encode()) % 1000 < COURIER_ROBBERY_PERMILLE)

    def test_robbery_is_rare_deterministic_and_one_in_flight(self) -> None:
        hits = sum(1 for u in range(4000) if zlib.crc32(f"courier|{u}".encode()) % 1000 < COURIER_ROBBERY_PERMILLE)
        self.assertTrue(30 < hits < 100, hits)  # ~1.5% of 4000
        ah, lot = self._house(), SimpleNamespace(uid=5)
        ah._maybe_rob_courier(self._listing(self._hit_uid()), lot)
        ah._maybe_rob_courier(self._listing(self._hit_uid(self._hit_uid() + 1)), lot)
        self.assertEqual(len(ah.pop_robbed()), 1)
        self.assertEqual(ah.pop_robbed(), [])

    def test_player_listings_and_sacred_pieces_are_never_robbed(self) -> None:
        ah, lot, uid = self._house(), SimpleNamespace(uid=5), self._hit_uid()
        ah._maybe_rob_courier(self._listing(uid, mine=True), lot)
        ah._maybe_rob_courier(self._listing(uid, rarity="sacred"), lot)
        self.assertEqual(ah.pop_robbed(), [])

    def test_fence_takes_a_robbed_lot_off_the_ledger_as_an_estate_piece(self) -> None:
        lots = [_lot(uid=9)]
        row = {"uid": 1, "lot_uid": 9, "name": "Test Blade", "rarity": "magic", "buyer": "Lord Corvane",
               "item": make_inventory_item("short_sword").to_dict()}
        im = SimpleNamespace(auction=SimpleNamespace(pop_robbed=lambda: [row]), lots=lots)
        self.assertEqual(self.sim.collect_from_world(1.0, item_market=im), 1)
        self.assertEqual(lots, [])
        e = self.sim.shelf[0]
        self.assertEqual((e["source"], e["ledger"]), ("estate", True))
        self.assertIn("never reached Lord Corvane", self.sim.rumors[0])

    def test_ledger_is_conserved_when_nobody_buys_the_piece(self) -> None:
        im = EmergenceManager(seed=4).item_market
        im.ensure_seeded()
        n0 = len(im.lots)
        lot = next(l for l in im.lots if not l.lost_in)
        row = {"uid": 1, "lot_uid": lot.uid, "name": lot.name, "rarity": lot.rarity, "buyer": "X",
               "item": make_inventory_item(lot.item_id).to_dict()}
        im.auction.pop_robbed = lambda: [row]
        self.sim.collect_from_world(1.0, item_market=im)
        self.assertEqual(len(im.lots), n0 - 1)            # genuinely out of circulation while on the shelf
        self.sim.tick_hours(bm.REAL_KEEP_H + 1.0)          # moves on unsold ...
        self.sim.collect_from_world(1.0, item_market=im)   # ... and a collector takes it
        self.assertEqual(len(im.lots), n0)
        self.assertFalse(im.lots[-1].player_origin)

    def test_a_piece_the_player_buys_does_not_come_back(self) -> None:
        im = SimpleNamespace(lots=[], reinstate_item=lambda *a, **k: self.fail("must not return a bought piece"))
        self.sim.accept_goods(make_inventory_item("short_sword").to_dict(), "estate", note="x", ledger=True)
        self.sim.shelf.remove(self.sim.shelf[0])           # what a purchase does
        self.sim.tick_hours(bm.REAL_KEEP_H + 1.0)
        self.sim.collect_from_world(1.0, item_market=im)
        self.assertEqual(self.sim._returns, [])

    def test_displaced_ledger_pieces_and_saved_returns_survive(self) -> None:
        for _ in range(bm.REAL_MAX + 1):
            self.sim._taken_this_tick = 0
            self.sim.accept_goods(make_inventory_item("short_sword").to_dict(), "scouted", note="x", ledger=True)
        self.assertEqual(len(self.sim._returns), 1)        # the oldest was pushed out and is on its way home
        other = bm.BlackMarketSim()
        other.load_dict(self.sim.to_dict())
        self.assertEqual(len(other._returns), 1)

    def test_commodity_cargo_is_not_a_ledger_piece(self) -> None:
        cs = CaravanSim(rng=_Always(0.0))
        cs.dispatch_caravan(Currency(total_copper=1_000))
        cs.tick_hours(CARAVAN_HOURS + 1.0)
        self.sim.collect_from_world(1.0, caravans=cs)
        self.assertFalse(self.sim.shelf[0]["ledger"])


if __name__ == "__main__":
    unittest.main()
