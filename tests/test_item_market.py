"""Item-level economy: taste drift, virtual collector trades, the Treasure Ledger, persistence and vendor hooks."""
from __future__ import annotations

import functools
import random
import unittest

from assets.items.catalog import make_inventory_item
from core import economy
from core.emergence import EmergenceManager
from core.item_market import (
    ITEM_FACTOR_MAX,
    ITEM_FACTOR_MIN,
    LOT_MAX_MULT,
    LOT_MIN_MULT,
    LOT_POOL,
    TOP_N,
    ItemMarket,
    mod_count,
)


def _im(seed: int = 5) -> tuple[EmergenceManager, ItemMarket]:
    em = EmergenceManager(seed=seed)
    return em, em.item_market


def _sacred(rng_seed: int = 1):
    return make_inventory_item("sunfall_greatsword", rng=random.Random(rng_seed))


@functools.lru_cache(maxsize=1)
def _shared_item_market_runs():
    """Run two 60-day seeded ItemMarket horizons once and share across drift & patron-cap invariants."""
    runs = []
    for seed in (1, 7):
        em, im = _im(seed)
        first = {l.uid for l in im.top_lots()}
        start = {l.uid: l.value for l in im.lots}
        bounds_err: str | None = None
        for _ in range(24 * 60):
            em.item_market.tick_hours(1.0, season="winter")
            for lot in im.lots:
                if lot.value < lot.fair * LOT_MIN_MULT - 1e-6 or lot.value > lot.fair * LOT_MAX_MULT + 1e-6:
                    bounds_err = f"lot {lot.uid} value {lot.value} outside [{lot.fair * LOT_MIN_MULT}, {lot.fair * LOT_MAX_MULT}]"
                    break
            if bounds_err is not None:
                break
            if not (-0.12 <= im.mod_appetite <= 0.42):
                bounds_err = f"mod_appetite out of bounds: {im.mod_appetite}"
                break
        runs.append((im, first, start, bounds_err))
    return runs


class TestItemMarket(unittest.TestCase):
    def tearDown(self) -> None:
        economy.set_price_index_provider(None)

    def test_seeds_a_full_ledger_with_a_sorted_top_twenty(self) -> None:
        _, im = _im()
        top = im.top_lots()
        self.assertEqual(len(im.lots), LOT_POOL)
        self.assertEqual(len(top), TOP_N)
        self.assertEqual([l.value for l in top], sorted((l.value for l in top), reverse=True))
        self.assertTrue(all(l.rarity in ("magic", "renowned", "sacred") for l in im.lots))

    def test_values_drift_but_stay_bounded_and_the_ledger_reshuffles(self) -> None:
        reshuffled = False
        for im, first, start, bounds_err in _shared_item_market_runs():
            if bounds_err is not None:
                self.fail(bounds_err)
            moved = any(abs(l.value / start[l.uid] - 1.0) > 0.10 for l in im.lots if l.uid in start)
            self.assertTrue(moved, "lot values should actually move")
            self.assertGreater(im.total_trades, 24 * 40)
            if {l.uid for l in im.top_lots()} != first:
                reshuffled = True
            for k, h in im.kind_heat.items():
                self.assertTrue(0.7 <= h <= 1.65)
        self.assertTrue(reshuffled, "a month of trades should bubble some piece into (or out of) the top twenty")

    def test_nothing_exceeds_what_a_patron_can_afford(self) -> None:
        from core.item_market import PATRONS

        richest = max(p.wealth for p in PATRONS)
        for im, _first, _start, _err in _shared_item_market_runs():
            for lot in im.lots:
                if lot.trades:
                    self.assertLessEqual(lot.value, richest * 1.0 + 1.0)

    def test_deterministic_for_a_seed(self) -> None:
        _, a = _im(11)
        _, b = _im(11)
        for _ in range(120):
            a.tick_hours(1.0)
            b.tick_hours(1.0)
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_mod_appetite_pays_more_for_modded_gear_and_roll_appetite_for_rolls(self) -> None:
        _, im = _im()
        item = _sacred()
        self.assertGreater(mod_count(item), 3)
        im.mod_appetite = 0.0
        im.roll_appetite = 0.0
        flat = im.item_factor(item)
        im.mod_appetite = 0.4
        self.assertGreater(im.item_factor(item), flat)
        plain = make_inventory_item("short_sword") if _has("short_sword") else None
        if plain is not None:
            self.assertAlmostEqual(im.item_factor(plain), 1.0, places=2)   # no mods / no rolls: tastes don't apply
        im.mod_appetite = 0.0
        im.roll_appetite = 0.4
        item.roll_quality = 0.95
        hi = im.item_factor(item)
        item.roll_quality = 0.05
        lo = im.item_factor(item)
        self.assertGreater(hi, lo)

    def test_item_factor_is_always_bounded(self) -> None:
        _, im = _im()
        item = _sacred()
        im.mod_appetite, im.roll_appetite = 0.42, 0.40
        im.kind_heat[item.item_id] = 1.65
        for k in im.affix_heat:
            im.affix_heat[k] = 1.55
        self.assertLessEqual(im.item_factor(item), ITEM_FACTOR_MAX)
        im.mod_appetite, im.roll_appetite = -0.12, -0.10
        im.kind_heat[item.item_id] = 0.7
        for k in im.affix_heat:
            im.affix_heat[k] = 0.8
        self.assertGreaterEqual(im.item_factor(item), ITEM_FACTOR_MIN)

    def test_stackables_and_tools_are_untouched(self) -> None:
        _, im = _im()
        im.mod_appetite = 0.4
        for iid in ("pot_minor_healing_d", "bronze_pickaxe", "iron_arrow"):
            if _has(iid):
                it = make_inventory_item(iid)
                self.assertEqual(im.item_factor(it), 1.0, iid)

    def test_player_selling_floods_a_kind_and_buying_thins_it(self) -> None:
        _, im = _im()
        item = make_inventory_item("steel_longsword") if _has("steel_longsword") else _sacred()
        im.note_player_trade(item, 1, sold_by_player=True)
        down = im.kind_heat[item.item_id]
        self.assertLess(down, 1.0)
        im.note_player_trade(item, 1, sold_by_player=False)
        im.note_player_trade(item, 1, sold_by_player=False)
        self.assertGreater(im.kind_heat[item.item_id], down)

    def test_renowned_pieces_the_player_sells_join_the_ledger(self) -> None:
        _, im = _im()
        im.ensure_seeded()
        n = len(im.lots)
        sacred = _sacred()
        im.note_player_trade(sacred, 1, sold_by_player=True, holder="merchant_garrick")
        self.assertLessEqual(len(im.lots), LOT_POOL)
        self.assertEqual(len(im.lots), min(LOT_POOL, n + 1))
        mine = [l for l in im.lots if l.player_origin]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0].holder, "merchant_garrick")
        self.assertGreater(im.rank_of(mine[0].uid), 0)
        # A common or magic piece is not worth a ledger line.
        lots_before = len(im.lots)
        if _has("short_sword"):
            im.note_player_trade(make_inventory_item("short_sword"), 1, sold_by_player=True)
        self.assertEqual(len(im.lots), lots_before)

    def test_vendor_price_follows_good_index_times_item_taste(self) -> None:
        em, im = _im()
        economy.set_price_index_provider(im.price_multiplier_for_item)
        item = _sacred()
        base = economy.vendor_buy_unit_price(item)
        im.kind_heat[item.item_id] = 1.4
        dearer = economy.vendor_buy_unit_price(item)
        self.assertGreater(dearer, base)
        sell_before = economy.vendor_sell_unit_price(item)
        im.kind_heat[item.item_id] = 0.8
        self.assertLess(economy.vendor_sell_unit_price(item), sell_before)
        self.assertLessEqual(economy.vendor_sell_unit_price(item), economy.vendor_buy_unit_price(item))

    def test_persistence_round_trip_and_garbage_tolerance(self) -> None:
        em, im = _im(3)
        for _ in range(24 * 10):
            im.tick_hours(1.0, season="autumn")
        snap = im.to_dict()
        em2 = EmergenceManager(seed=99)
        em2.load_dict({"item_market": snap})
        self.assertEqual(em2.item_market.to_dict()["lots"], snap["lots"])
        self.assertEqual(em2.item_market.to_dict()["kind_heat"], snap["kind_heat"])
        self.assertEqual(em2.item_market.to_dict()["fads"], snap["fads"])
        # The whole emergence blob survives too.
        em3 = EmergenceManager(seed=100)
        em3.load_dict(em.to_dict())
        self.assertEqual(em3.item_market.to_dict()["lots"], snap["lots"])
        # Old save with no block / junk blocks never raise and leave a working (lazily seeded) ledger.
        for junk in (None, 5, {"lots": [[1, 2]], "kind_heat": {"x": "nan?"}}, {"lots": "oops"}):
            other = ItemMarket(random.Random(1))
            other.load_dict(junk)
            other.tick_hours(3.0)
            self.assertGreaterEqual(len(other.top_lots()), 1)

    def test_old_save_without_item_market_seeds_fresh(self) -> None:
        em = EmergenceManager(seed=4)
        blob = em.to_dict()
        blob.pop("item_market")
        em2 = EmergenceManager(seed=4)
        em2.load_dict(blob)
        em2.tick_game_hours(2.0) if hasattr(em2, "tick_game_hours") else None
        self.assertEqual(len(em2.item_market.top_lots()), TOP_N)

    def test_talk_lines_never_announce_numbers_for_the_player_to_miss(self) -> None:
        _, im = _im()
        line = im.remark("lib_corvus", random.Random(2))
        self.assertIsNotNone(line)
        self.assertIn(im.top_lots(1)[0].name, line)
        self.assertIsNone(im.remark("watch_garrick"))

    def test_emergence_tick_drives_the_item_market_silently(self) -> None:
        em = EmergenceManager(seed=8)
        before = em.item_market.total_trades
        for _ in range(48):
            em.tick_game_hours(1.0)
        self.assertGreater(em.item_market.total_trades, before)


def _has(item_id: str) -> bool:
    from assets.items import ITEM_CATALOG

    return item_id in ITEM_CATALOG


if __name__ == "__main__":
    unittest.main()
