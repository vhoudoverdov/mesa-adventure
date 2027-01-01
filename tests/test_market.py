"""Background NPC market: bounded drifting prices, purse flows, shocks, persistence, dialogue, vendor hooks."""
from __future__ import annotations

import random
import unittest

from core import economy
from core.currency import Currency
from core.emergence import EmergenceManager
from core.inventory import InventoryItem
from core.market import (
    EVENT_CATALOG,
    GOODS,
    INDEX_MAX,
    INDEX_MIN,
    MarketSim,
    good_for_item,
)


def _sim(seed: int = 5) -> tuple[EmergenceManager, MarketSim]:
    em = EmergenceManager(seed=seed)
    return em, em.market


class TestMarket(unittest.TestCase):
    def tearDown(self) -> None:
        economy.set_price_index_provider(None)

    def test_prices_drift_but_stay_bounded_over_months(self) -> None:
        for seed in (1, 2):
            _, m = _sim(seed)
            lo = {g: 9.0 for g in GOODS}
            hi = {g: 0.0 for g in GOODS}
            for _ in range(24 * 60):
                m.tick_hours(1.0)
                for g in GOODS:
                    lo[g] = min(lo[g], m.index(g))
                    hi[g] = max(hi[g], m.index(g))
            for g in GOODS:
                self.assertGreaterEqual(lo[g], INDEX_MIN)
                self.assertLessEqual(hi[g], INDEX_MAX)
            self.assertTrue(any(hi[g] - lo[g] > 0.2 for g in GOODS), "prices should actually move")

    def test_shock_moves_the_good_it_targets(self) -> None:
        _, m = _sim()
        m.events.clear()
        from core.market import ActiveEvent

        m.events.append(ActiveEvent("ore_rockslide", 18.0))
        before = m.index("ore")
        for _ in range(16):
            m.tick_hours(1.0)
        self.assertGreater(m.index("ore"), before + 0.1)

    def test_sub_hour_ticks_accumulate_and_big_sleep_is_capped(self) -> None:
        _, m = _sim()
        snap = m.to_dict()["goods"]
        m.tick_hours(0.4)
        self.assertEqual(m.to_dict()["goods"], snap)
        m.tick_hours(0.7)  # crosses one whole hour
        self.assertNotEqual(m.to_dict()["goods"], snap)
        m.tick_hours(10_000.0)  # must not hang or blow bounds
        for g in GOODS:
            self.assertTrue(INDEX_MIN <= m.index(g) <= INDEX_MAX)

    def test_purses_move_and_broke_crafters_buy_less(self) -> None:
        _, m = _sim()
        garrick = Currency(total_copper=40_000)
        m.bind_purse("merchant_garrick", garrick)
        for _ in range(48):
            m.tick_hours(1.0)
        self.assertNotEqual(garrick.total_copper, 40_000)
        self.assertLessEqual(garrick.total_copper, int(40_000 * 2.5))

        _, m2 = _sim()
        broke = Currency(total_copper=0)
        m2.bind_purse("merchant_garrick", broke, baseline=0)
        steel_before = m2.goods["steel"].stock
        arms_before = m2.goods["arms"].stock
        m2.tick_hours(1.0)
        self.assertEqual(broke.total_copper, 0)
        self.assertLessEqual(m2.goods["arms"].stock, arms_before)  # population consumed, nothing crafted
        self.assertGreaterEqual(m2.goods["steel"].stock, steel_before - 0.01 - 2.0)

    def test_drained_merchant_purse_recovers_toward_baseline(self) -> None:
        _, m = _sim()
        cur = Currency(total_copper=500)
        m.bind_purse("merchant_toren", cur, baseline=60_000)
        for _ in range(24 * 5):
            m.tick_hours(1.0)
        self.assertGreater(cur.total_copper, 5_000)

    def test_player_trades_move_stock_and_price_direction(self) -> None:
        _, m = _sim()
        sword = InventoryItem(item_id="short_sword", name="Short Sword", category="weapon", subtype="sword", value_copper=100)
        self.assertEqual(good_for_item(sword), "arms")
        start = m.goods["arms"].stock
        m.note_player_trade(sword, 6, sold_by_player=True)
        self.assertEqual(m.goods["arms"].stock, start + 6)
        m.note_player_trade(sword, 20, sold_by_player=False)
        self.assertLess(m.goods["arms"].stock, start)
        self.assertEqual(m.goods["arms"].stock, max(0.0, start - 14))

    def test_item_to_good_mapping(self) -> None:
        mk = lambda c, s="": InventoryItem(item_id="x", name="x", category=c, subtype=s)
        self.assertEqual(good_for_item(mk("armor")), "armor")
        self.assertEqual(good_for_item(mk("shield")), "armor")
        self.assertEqual(good_for_item(mk("trinket")), "charms")
        self.assertEqual(good_for_item(mk("consumable", "dish")), "meals")
        self.assertEqual(good_for_item(mk("consumable", "potion")), "tonics")
        self.assertEqual(good_for_item(mk("ingredient", "fish")), "fish")
        self.assertEqual(good_for_item(mk("ingredient", "herb")), "herbs")
        self.assertIsNone(good_for_item(mk("profession", "pickaxe")))

    def test_vendor_prices_follow_index_and_preserve_spread(self) -> None:
        _, m = _sim()
        sword = InventoryItem(item_id="short_sword", name="Short Sword", category="weapon", subtype="sword", value_copper=1000)
        base_buy = economy.vendor_buy_unit_price(sword)
        base_sell = economy.vendor_sell_unit_price(sword)
        economy.set_price_index_provider(m.price_multiplier_for_item)
        m.goods["arms"].index = 1.5
        self.assertGreater(economy.vendor_buy_unit_price(sword), base_buy * 1.4)
        self.assertGreater(economy.vendor_sell_unit_price(sword), base_sell * 1.4)
        self.assertGreater(economy.vendor_buy_unit_price(sword), economy.vendor_sell_unit_price(sword))
        m.goods["arms"].index = 0.6
        self.assertLess(economy.vendor_buy_unit_price(sword), base_buy)
        economy.set_price_index_provider(None)
        self.assertEqual(economy.vendor_buy_unit_price(sword), base_buy)

    def test_dialogue_only_when_prices_are_notable(self) -> None:
        _, m = _sim()
        for g in GOODS:
            m.goods[g].index = 1.0
        self.assertIsNone(m.sample_market_rumor())
        self.assertIsNone(m.npc_aside("merchant_garrick"))
        self.assertIsNone(m.remark_for("iron_bram"))
        m.goods["ore"].index = 1.4
        self.assertIn("40%", m.sample_market_rumor(random.Random(1)))
        m.goods["arms"].index = 0.8
        self.assertIn("20%", m.npc_aside("merchant_garrick"))
        self.assertIn("ore", m.remark_for("iron_bram", random.Random(3)))
        self.assertIn("ledgers", m.npc_aside("lib_aldous"))

    def test_grammar_context_exposes_market_rumor_without_stray_tokens(self) -> None:
        from core.dialogue_grammar import build_biome_context, build_emergence_context, generate_dialogue

        em, m = _sim()
        m.goods["herbs"].index = 1.5
        em_ctx, tpls = build_emergence_context(em, "prairie_wren", rng=random.Random(4))
        ctx = {**build_biome_context("prairie", phase_name="DAY"), **em_ctx}
        self.assertIn("market_rumor", ctx)
        self.assertTrue(any("#market_rumor#" in t for t in tpls))
        for seed in range(30):
            line = generate_dialogue("overworld_idle", rng=random.Random(seed), context=ctx, extra_templates=tpls)
            self.assertNotIn("#", line)

    def test_persistence_roundtrip_and_old_saves(self) -> None:
        em, m = _sim()
        for _ in range(60):
            em.tick_game_hours(1.0)
        data = em.to_dict()
        em2 = EmergenceManager(seed=99)
        em2.load_dict(data)
        for g in GOODS:
            self.assertAlmostEqual(em2.market.index(g), m.index(g), places=3)
        legacy = dict(data)
        legacy.pop("market")
        EmergenceManager(seed=1).load_dict(legacy)  # pre-market saves load cleanly
        MarketSim().load_dict({"goods": {"ore": ["x", "y"], "nope": [1, 2]}, "events": [["bogus", 3]]})

    def test_shock_text_never_enters_rumor_ring(self) -> None:
        from tests._mesa_base import get_shared_emergence_year_run

        em, _hist, _samples = get_shared_emergence_year_run()
        self.assertTrue(all("Trade shock" not in e for e in em.world_events))
        self.assertTrue(all(isinstance(e.cause, str) and e.good in GOODS for e in EVENT_CATALOG))

    def test_named_gatherers_share_a_fixed_raw_supply(self) -> None:
        """New explorers split each good's supply; adding to it would sink prices realm-wide."""
        from core.market import GATHERERS

        totals: dict[str, float] = {}
        for good, rate in GATHERERS.values():
            totals[good] = totals.get(good, 0.0) + rate
        for good, want in {"ore": 4.30, "herbs": 6.65, "fish": 3.60, "hides": 0.74, "wood": 0.70}.items():
            self.assertAlmostEqual(totals[good], want, places=6, msg=good)

    def test_pointless_fishing_lines_removed(self) -> None:
        from assets.npcs.mmo_sim import _FISH_WAIT_LINES, _HERB_DONE_LINES, _MINE_DONE_LINES

        blob = " ".join(_FISH_WAIT_LINES + _HERB_DONE_LINES + _MINE_DONE_LINES).lower()
        self.assertNotIn("bobber moved", blob)
        self.assertNotIn("vibing", blob)

    def test_economy_chronicle_tab_and_price_histogram(self) -> None:
        from core.history import MAX_PRICE_SAMPLES, PRICE_GROUPS, WorldHistory
        from tests._mesa_base import get_shared_emergence_year_run

        _em, shared_hist, _samples = get_shared_emergence_year_run()
        self.assertEqual(set(shared_hist.price_series), set(PRICE_GROUPS))
        for series in shared_hist.price_series.values():
            self.assertGreaterEqual(len(series), 2)
            self.assertLessEqual(len(series), MAX_PRICE_SAMPLES)
            self.assertTrue(all(INDEX_MIN <= v <= INDEX_MAX for v in series))
        # Economy entries (trade shocks) land in their own Chronicle tab and not under World.
        hist = WorldHistory()
        hist.record("Trade shock: test", category="economy")
        self.assertTrue(any("Trade shock" in e.text for e in hist.filtered("economy")))
        self.assertFalse(any(e.category == "trade" for e in hist.entries))

    def test_good_label_subject_verb_agreement(self) -> None:
        _, m = _sim()
        for g in GOODS:
            m.goods[g].index = 1.0
        m.goods["herbs"].index = 1.35
        rumor = m.sample_market_rumor(random.Random(1))
        self.assertIsNotNone(rumor)
        self.assertIn("wild herbs are", rumor)
        self.assertNotIn("wild herbs is", rumor)
        aside = m.npc_aside("lib_aldous")
        self.assertIsNotNone(aside)
        self.assertIn("wild herbs have climbed", aside)

        m.goods["herbs"].index = 1.0
        m.goods["ore"].index = 1.35
        ore_rumor = m.sample_market_rumor(random.Random(1))
        self.assertIsNotNone(ore_rumor)
        self.assertIn("ore is", ore_rumor)


if __name__ == "__main__":
    unittest.main()
