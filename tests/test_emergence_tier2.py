"""Tier 2 emergence refinements: per-capita Moots, guild loyalty, delve crews, daily rhythm."""
import random
import unittest

from core.guilds import GUILD_SPECS, GuildSim, LEAD_CHANGE_MIN_HOURS, STREAK_HANDICAP
from core.living_dungeons import DUNGEON_SPECS, LivingDungeonsSim
from core.virtual_explorers import VirtualExplorerSim, rhythm_factor


def _bound() -> tuple[VirtualExplorerSim, GuildSim]:
    ve = VirtualExplorerSim(seed=11)
    g = GuildSim(rng=random.Random(1))
    g.bind(ve)
    return ve, g


class TestRhythm(unittest.TestCase):
    def test_rhythm_averages_one_and_night_is_quiet(self) -> None:
        for slot in (0, 3, 8):
            mean = sum(rhythm_factor(h / 4.0, slot) for h in range(96)) / 96.0
            self.assertAlmostEqual(mean, 1.0, delta=0.06)
        self.assertLess(rhythm_factor(2.0, 4), rhythm_factor(12.0, 4))


class TestGuildFairness(unittest.TestCase):
    def test_moot_ranks_per_capita(self) -> None:
        _, g = _bound()
        sizes = {s.guild_id: g.member_count(s.guild_id) for s in GUILD_SPECS}
        small = min(sizes, key=sizes.get)
        big = max(sizes, key=sizes.get)
        self.assertLess(sizes[small], sizes[big])
        for st in g.states.values():
            st.period_points = 100.0
        g.states[small].period_points = 100.0 * sizes[small] / sizes[big] * 1.2  # lower raw, higher per head
        g.states[big].period_points = 100.0
        order = [spec.guild_id for spec, _ in g.ranked_guilds()]
        self.assertLess(order.index(small), order.index(big) if sizes[big] > 0 else 99)

    def test_loyalty_hook_returns_guild_focus(self) -> None:
        ve, g = _bound()
        ex = ve.explorers[0]
        self.assertEqual(ve.loyalty_focus(ex), g.guild_of(ex.handle).focus)

    def test_early_lead_changes_are_silent_and_streak_persists(self) -> None:
        ve, g = _bound()
        g.hours_in_moot = LEAD_CHANGE_MIN_HOURS - 5
        g.states[GUILD_SPECS[0].guild_id].period_points = 500.0
        self.assertEqual(g._check_lead_change(), [])
        g.last_winner, g.win_streak = GUILD_SPECS[0].guild_id, 2
        g2 = GuildSim(rng=random.Random(2))
        g2.bind(ve)
        g2.load_dict(g.to_dict())
        self.assertEqual(g2.win_streak, 2)
        g2.states[g2.last_winner].period_points = 100.0
        raw = 100.0 / g2.member_count(g2.last_winner)
        self.assertAlmostEqual(g2.standing_score(g2.last_winner), raw * (1 - 2 * STREAK_HANDICAP))


class TestDelveCrews(unittest.TestCase):
    def test_crew_leaves_pool_and_banks_deeds(self) -> None:
        ve, g = _bound()
        ld = LivingDungeonsSim(rng=random.Random(5))
        ld._apply_crew(ve.explorers[:3], DUNGEON_SPECS[2], "cleared")
        self.assertTrue(all(ex.away_hours > 0 and ex.bonus_deeds > 0 for ex in ve.explorers[:3]))
        crew = ld._pick_crew(ve, DUNGEON_SPECS[0])
        self.assertTrue(2 <= len(crew) <= 4)
        self.assertTrue(all(ex.away_hours <= 0 for ex in crew))
        gid = g.guild_of(ve.explorers[0].handle).guild_id
        before = g.states[gid].period_points
        g._score_hour()
        self.assertGreater(g.states[gid].period_points, before)
        self.assertEqual(ve.explorers[0].bonus_deeds, 0.0)

    def test_away_explorer_does_not_gather(self) -> None:
        ve, _ = _bound()
        ex = next(e for e in ve.explorers if e.activity in ("mine", "fish", "herb"))
        ex.away_hours = 3.0
        purse = ex.purse_copper

        class Boom:
            def receive_virtual_gather(self, *a, **k):
                raise AssertionError("away explorer gathered")

            def index(self, good):
                return 1.0

        from core.virtual_explorers import VirtualTickResult

        ve._step_explorer(ex, 1.0, Boom(), None, None, random.Random(1), VirtualTickResult(), 12.0)
        self.assertEqual(ex.away_hours, 2.0)
        self.assertEqual(ex.purse_copper, purse)


if __name__ == "__main__":
    unittest.main()
