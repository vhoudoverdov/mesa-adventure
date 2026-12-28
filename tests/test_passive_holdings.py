"""Passive income: trade charters, guild stakes, deposits, sponsorships and the kitchen contract."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from core.caravans import CARAVAN_ROUTES
from core.currency import Currency
from core.emergence import EmergenceManager, InnPantry
from core.explorer_roster import WANDERER_HANDLES
from core.guilds import GUILD_SPECS
from core.passive_holdings import (
    DEPOSIT_MAX,
    GUILD_STAKE_MAX,
    GUILD_STAKE_PRICE,
    KITCHEN_FEE,
    PAYOUT_PERIOD_HOURS,
    SELLBACK_FRACTION,
    SPONSOR_FEE,
    SPONSOR_MAX,
    SPONSOR_WEEKS,
    TRADE_SHARE_MAX_PER_ROUTE,
    TRADE_SHARE_PRICE,
    PassiveHoldingsSim,
    sponsor_base_cut,
)
from core.season_lease import SEASON_HOURS


class _FakeFrontier:
    """Just enough of `FrontierOutpostsSim` for the holdings maths."""

    def __init__(self, risk: float = 1.0, tier: str = "stalemate") -> None:
        self.risk = risk
        self.tier = tier
        self.states: dict = {}
        self.holdings = SimpleNamespace(forts={})

    def caravan_risk_multiplier(self, _route_id: str) -> float:
        return self.risk

    def frontline_effects(self):
        return SimpleNamespace(tier=self.tier, label=self.tier)


def _week(ph: PassiveHoldingsSim, **kw) -> list[str]:
    return ph.tick_hours(PAYOUT_PERIOD_HOURS, **kw)


class TestPassiveHoldings(unittest.TestCase):
    def test_trade_shares_buy_sell_cap_and_risk(self) -> None:
        ph = PassiveHoldingsSim()
        purse = Currency(100_000)
        rid = CARAVAN_ROUTES[0].route_id
        for _ in range(TRADE_SHARE_MAX_PER_ROUTE):
            self.assertTrue(ph.buy_trade_share(rid, purse)[0])
        self.assertFalse(ph.buy_trade_share(rid, purse)[0])
        self.assertEqual(purse.total_copper, 100_000 - TRADE_SHARE_PRICE * TRADE_SHARE_MAX_PER_ROUTE)
        ok, _ = ph.sell_trade_share(rid, purse)
        self.assertTrue(ok)
        self.assertEqual(ph.trade_shares[rid], TRADE_SHARE_MAX_PER_ROUTE - 1)
        self.assertEqual(
            purse.total_copper,
            100_000 - TRADE_SHARE_PRICE * TRADE_SHARE_MAX_PER_ROUTE + int(TRADE_SHARE_PRICE * SELLBACK_FRACTION),
        )
        safe = ph.trade_dividend_per_share(rid, _FakeFrontier(0.5))
        risky = ph.trade_dividend_per_share(rid, _FakeFrontier(1.45))
        self.assertGreater(safe, risky)
        self.assertGreater(ph.convoy_ambush_chance(rid, _FakeFrontier(1.45)), ph.convoy_ambush_chance(rid, _FakeFrontier(0.5)))

    def test_weekly_payday_credits_ledger_and_claim(self) -> None:
        ph = PassiveHoldingsSim()
        purse = Currency(50_000)
        for r in CARAVAN_ROUTES:
            ph.buy_trade_share(r.route_id, purse)
        fo = _FakeFrontier(0.8)
        self.assertEqual(ph.tick_hours(PAYOUT_PERIOD_HOURS - 1.0, frontier_outposts=fo), [])
        self.assertEqual(ph.total_pending(), 0)
        lines = ph.tick_hours(1.0, frontier_outposts=fo)
        self.assertTrue(lines and lines[0].startswith("Payday"))
        owed = ph.pending["trade"]
        self.assertGreater(owed, 0)
        before = purse.total_copper
        self.assertEqual(ph.claim(purse, ("trade",)), owed)
        self.assertEqual(purse.total_copper, before + owed)
        self.assertEqual(ph.total_pending(), 0)

    def test_returns_stay_modest(self) -> None:
        """No investment should pay back in under ~8 weeks on an average road (money-loop guard)."""
        ph = PassiveHoldingsSim()
        for r in CARAVAN_ROUTES:
            self.assertLess(ph.trade_dividend_per_share(r.route_id, _FakeFrontier(0.45)) * 8, TRADE_SHARE_PRICE * 1.2)
        em = EmergenceManager(seed=3)
        best = max(ph.guild_dividend_per_stake(g.guild_id, em.guilds, None) for g in GUILD_SPECS)
        self.assertLess(best * 10, GUILD_STAKE_PRICE * 1.5)

    def test_guild_stakes_follow_rank(self) -> None:
        em = EmergenceManager(seed=5)
        ph = PassiveHoldingsSim()
        purse = Currency(100_000)
        ranked = [spec.guild_id for spec, _st in em.guilds.ranked_guilds()]
        top, bottom = ranked[0], ranked[-1]
        self.assertGreater(ph.guild_dividend_per_stake(top, em.guilds), ph.guild_dividend_per_stake(bottom, em.guilds))
        for _ in range(GUILD_STAKE_MAX):
            self.assertTrue(ph.buy_guild_stake(top, purse)[0])
        self.assertFalse(ph.buy_guild_stake(top, purse)[0])
        _week(ph, guilds=em.guilds)
        self.assertGreater(ph.pending["guild"], 0)
        self.assertTrue(ph.sell_guild_stake(top, purse)[0])

    def test_deposit_interest_follows_frontline(self) -> None:
        ph = PassiveHoldingsSim()
        purse = Currency(DEPOSIT_MAX + 5_000)
        self.assertTrue(ph.deposit_coin(DEPOSIT_MAX + 5_000, purse)[0])
        self.assertEqual(ph.deposit, DEPOSIT_MAX)
        self.assertEqual(purse.total_copper, 5_000)
        _week(ph, frontier_outposts=_FakeFrontier(tier="realm_secured"))
        good = ph.pending["bank"]
        ph.pending["bank"] = 0
        _week(ph, frontier_outposts=_FakeFrontier(tier="frontier_crisis"))
        self.assertGreater(good, ph.pending["bank"])
        self.assertTrue(ph.withdraw_coin(10**9, purse)[0])
        self.assertEqual(ph.deposit, 0)
        self.assertEqual(purse.total_copper, 5_000 + DEPOSIT_MAX)

    def test_sponsorship_bonuses_and_expiry(self) -> None:
        em = EmergenceManager(seed=9)
        ph = PassiveHoldingsSim()
        purse = Currency(10_000)
        a, b, c = WANDERER_HANDLES[:3]
        self.assertTrue(ph.sponsor(a, purse, careers=em.careers, guilds=em.guilds)[0])
        self.assertTrue(ph.sponsor(b, purse, careers=em.careers, guilds=em.guilds)[0])
        self.assertFalse(ph.sponsor(c, purse)[0])
        self.assertEqual(len(ph.sponsorships), SPONSOR_MAX)
        self.assertEqual(purse.total_copper, 10_000 - 2 * SPONSOR_FEE)
        em.careers.note_delve_clear(a, "a test crypt")
        _week(ph, careers=em.careers, guilds=em.guilds)
        self.assertGreater(ph.pending["sponsor"], sponsor_base_cut(a) + sponsor_base_cut(b))
        for _ in range(SPONSOR_WEEKS):
            _week(ph, careers=em.careers, guilds=em.guilds)
        self.assertEqual(ph.sponsorships, {})

    def test_kitchen_contract_harvests_replants_and_nets_pond(self) -> None:
        from assets.professions.fishing import FISH_CATALOG
        from assets.professions.herbalism import HERB_CATALOG
        from core.fish_pond import HYBRID_RECIPES, FishPond
        from core.garden_plot import GROW_HOURS, GardenBed, GardenPlot

        now = 10.0
        ph = PassiveHoldingsSim()
        garden, pond, pantry = GardenPlot(), FishPond(), InnPantry()
        garden.agree(now)
        pond.agree(now)
        herb = next(h for h in HERB_CATALOG if h.rarity in GROW_HOURS)
        garden.beds[0] = GardenBed(herb.id, now)
        normal = [f.id for f in FISH_CATALOG if f.rarity != "mythic"][:2]
        hybrid = next(iter(HYBRID_RECIPES))
        pond.stocked_at, pond.hatch_hours = now, 1.0
        pond.batch = [(normal[0], 30.0, False), (normal[1], 30.0, True), (hybrid, 40.0, False)]
        ripe_at = now + GROW_HOURS[herb.rarity] + 1.0
        # No contract: nothing happens
        self.assertEqual(ph.settle_kitchen(garden, pond, ripe_at, pantry), [])
        self.assertFalse(ph.sign_kitchen(ripe_at, Currency(10))[0])
        purse = Currency(1_000)
        self.assertTrue(ph.sign_kitchen(ripe_at, purse)[0])
        self.assertEqual(purse.total_copper, 1_000 - KITCHEN_FEE)
        lines = ph.settle_kitchen(garden, pond, ripe_at, pantry)
        self.assertEqual(len(lines), 2)
        self.assertGreater(ph.pending["kitchen"], 0)
        self.assertEqual(garden.beds[0].herb_id, herb.id)       # replanted
        self.assertEqual(garden.beds[0].planted_at, ripe_at)
        kept = {fid for fid, _s, _sh in pond.batch}
        self.assertEqual(kept, {normal[1], hybrid})              # shiny + hybrid stay for the player
        # Contract lapses with the season
        self.assertFalse(ph.kitchen_active(ripe_at + SEASON_HOURS))

    def test_round_trip_and_emergence_wiring(self) -> None:
        em = EmergenceManager(seed=21)
        ph = em.holdings
        purse = Currency(50_000)
        ph.buy_trade_share(CARAVAN_ROUTES[1].route_id, purse)
        ph.buy_guild_stake(GUILD_SPECS[0].guild_id, purse)
        ph.deposit_coin(3_000, purse)
        ph.sponsor(WANDERER_HANDLES[0], purse, careers=em.careers, guilds=em.guilds)
        for _ in range(20):
            em.tick_game_hours(10.0)
        self.assertGreater(ph.total_pending(), 0)
        data = em.to_dict()
        em2 = EmergenceManager(seed=21)
        em2.load_dict(data)
        self.assertEqual(em2.holdings.to_dict(), ph.to_dict())
        junk = PassiveHoldingsSim()
        junk.load_dict({"ts": {"nope": 3}, "dp": "x"})
        self.assertFalse(junk.has_any())


if __name__ == "__main__":
    unittest.main()
