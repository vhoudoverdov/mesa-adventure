"""Headless tests for Guilds, Moots and the Realm Leaders (`core/guilds.py`)."""
from __future__ import annotations

import random
import unittest

from core.dialogue_grammar import build_emergence_context
from core.emergence import EmergenceManager
from core.guilds import GUILD_SPECS, MOOT_HOURS, GuildSim
from core.history import WorldHistory
from core.quests import QuestLog


class TestGuilds(unittest.TestCase):
    def _em(self) -> EmergenceManager:
        return EmergenceManager(seed=11)

    def test_membership_is_stable_and_covers_every_guild(self) -> None:
        em = self._em()
        g = em.guilds
        counts = {s.guild_id: g.member_count(s.guild_id) for s in GUILD_SPECS}
        self.assertEqual(sum(counts.values()), len(em.virtual_explorers.explorers))
        self.assertTrue(all(c > 0 for c in counts.values()))
        h = em.virtual_explorers.explorers[0].handle
        self.assertEqual(g.guild_of(h), g.guild_of(h))

    def test_hourly_scoring_feeds_guilds_and_leaders(self) -> None:
        em = self._em()
        em.guilds.tick_hours(3.0)
        self.assertGreater(sum(s.period_points for s in em.guilds.states.values()), 0.0)
        leaders = em.guilds.leaders()
        self.assertEqual(len(leaders), 10)
        self.assertEqual([r.rank for r in leaders], list(range(1, 11)))
        self.assertGreaterEqual(leaders[0].deeds, leaders[-1].deeds)

    def test_moot_closes_awards_renown_and_resets(self) -> None:
        em = self._em()
        hist = WorldHistory()
        lines = em.guilds.tick_hours(MOOT_HOURS + 1.0)
        for cat, text in lines:
            hist.record(text, category=cat)
        self.assertEqual(em.guilds.moot_no, 1)
        self.assertEqual(sum(s.titles for s in em.guilds.states.values()), 1)
        self.assertEqual(sum(s.renown for s in em.guilds.states.values()), 6)
        self.assertTrue(any("Moot" in text for _, text in lines))
        self.assertLess(em.guilds.hours_in_moot, 5.0)

    def test_player_deeds_rank_and_quest_hook(self) -> None:
        em = self._em()
        em.guilds.tick_hours(10.0)
        self.assertIsNone(em.guilds.player_rank())
        log = QuestLog()
        log.deed_hook = lambda kind, n: em.guilds.note_player_deed(2.0 * n)
        log.record_gather("herb", item_name="x", amount=3)
        log.record_monster_defeat("slime", species_name="Slime")
        self.assertEqual(em.guilds.player_deeds, 8.0)
        em.guilds.note_player_deed(1_000_000)
        self.assertEqual(em.guilds.player_rank(), 1)
        self.assertTrue(em.guilds.leaders()[0].is_player)

    def test_persistence_round_trip(self) -> None:
        em = self._em()
        em.guilds.tick_hours(130.0)
        em.guilds.note_player_deed(42)
        data = em.to_dict()
        em2 = EmergenceManager(seed=99)
        em2.load_dict(data)
        a, b = em.guilds, em2.guilds
        self.assertEqual(a.moot_no, b.moot_no)
        self.assertEqual(int(a.player_deeds), int(b.player_deeds))
        self.assertEqual([r.handle for r in a.leaders()], [r.handle for r in b.leaders()])
        self.assertEqual(
            {k: (v.renown, v.titles) for k, v in a.states.items()},
            {k: (v.renown, v.titles) for k, v in b.states.items()},
        )

    def test_rumor_excluded_from_dialogue_context(self) -> None:
        em = self._em()
        em.guilds.tick_hours(60.0)
        self.assertIsNotNone(em.guilds.sample_rumor(random.Random(1)))
        ctx = build_emergence_context(em, npc_id="x")[0]
        self.assertNotIn("guild_rumor", ctx)

    def test_load_dict_tolerates_garbage(self) -> None:
        g = GuildSim()
        g.load_dict({"st": {"deepdelvers": ["a"]}, "d": ["x", 3], "moot": "?", "lead": "nope"})
        g.load_dict(None)
        self.assertEqual(g.lead_guild, "")


if __name__ == "__main__":
    unittest.main()
