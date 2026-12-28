"""Bestiary Cards between explorers who meet in the overworld (`core/card_meets.py`, `MMOSimulator`)."""
from __future__ import annotations

import math
import unittest

from assets.npcs import mmo_sim
from assets.npcs.mmo_sim import CARD_STATES, MMOSimulator
from core.card_meets import CardMeetSim
from core.emergence import EmergenceManager
from core.explorer_roster import WANDERER_HANDLES, WANDERER_HOMES
from world.overworld_data import WorldData

A, B = "mesa_milo", "canyon_yara"


class TestCardMeetSim(unittest.TestCase):
    def test_a_game_moves_coin_and_credits_the_winner(self) -> None:
        em = EmergenceManager(seed=3)
        em.get_npc_state(A).purse_copper = em.get_npc_state(B).purse_copper = 200
        for _ in range(30):
            before = {h: em.get_npc_state(h).purse_copper for h in (A, B)}
            res = em.card_meets.play(em, A, B)
            self.assertEqual({res.winner, res.loser}, {A, B})
            self.assertEqual(em.get_npc_state(res.winner).purse_copper, before[res.winner] + res.stake)
            self.assertEqual(em.get_npc_state(res.loser).purse_copper, before[res.loser] - res.stake)
        self.assertEqual(em.careers.get(A).card_wins + em.careers.get(B).card_wins, 30)
        self.assertEqual(em.card_meets.total_games, 30)

    def test_broke_explorers_play_for_fun(self) -> None:
        em = EmergenceManager(seed=3)
        em.get_npc_state(A).purse_copper, em.get_npc_state(B).purse_copper = 0, 500
        self.assertEqual(em.card_meets.play(em, A, B).stake, 0)
        self.assertEqual((em.get_npc_state(A).purse_copper, em.get_npc_state(B).purse_copper), (0, 500))

    def test_hourly_meetings_stay_local_modest_and_skip_the_busy(self) -> None:
        em = EmergenceManager(seed=8)
        busy = {h for h, b in WANDERER_HOMES.items() if b == "taiga"} | {"iron_bram"}
        games = []
        for _ in range(24 * 200):
            games += em.card_meets.tick_hours(em, 1.0, busy=busy)
        self.assertTrue(0.8 < len(games) / 200 < 2.2, len(games))
        players = {h for g in games for h in (g.winner, g.loser)}
        self.assertTrue(all(WANDERER_HOMES[g.winner] == WANDERER_HOMES[g.loser] for g in games))
        self.assertFalse(players & (busy | {"copper_dagna"}))  # Dagna's only neighbour is busy
        self.assertEqual(players, set(WANDERER_HANDLES) - busy - {"copper_dagna"})

    def test_explorers_on_screen_are_left_to_the_live_game(self) -> None:
        em = EmergenceManager(seed=8)
        for _ in range(2000):
            em.card_meets.note_onscreen(WANDERER_HANDLES)
            self.assertEqual(em.card_meets.tick_hours(em, 1.0), [])
        self.assertTrue(any(em.card_meets.tick_hours(em, 1.0) for _ in range(2000)))  # lapses when not refreshed

    def test_world_tick_plays_games_and_saves(self) -> None:
        em = EmergenceManager(seed=4)
        for _ in range(24 * 10):
            em.tick_game_hours(1.0)
        self.assertGreater(em.card_meets.total_games, 0)
        again = EmergenceManager(seed=4)
        again.load_dict(em.to_dict())
        self.assertEqual(again.card_meets.total_games, em.card_meets.total_games)
        old = CardMeetSim()
        old.load_dict(None)  # saves from before the feature
        self.assertEqual(old.total_games, 0)


class TestLiveCardMeetings(unittest.TestCase):
    def _meeting(self):
        sim = MMOSimulator(WorldData(), seed=5)
        sim.emergence = EmergenceManager(seed=5)
        sim.emergence.visiting_explorer_handle = None
        a, b = (next(p for p in sim.players if p.profile.handle == h) for h in (A, B))
        sim.players = [a, b]
        for sp, dx in ((a, -3.0), (b, 3.0)):
            sp.x, sp.z = -30.0 + dx, 0.0
            sp.y, _ = sim.world.sample_ground(sp.x, sp.z)
            sp.state, sp.state_timer, sp.state_duration, sp.active_emote = "idle", 0.0, 9.0, None
        self.assertTrue(sim._start_card_meeting(a, b))
        return sim, a, b

    def _run(self, sim, seconds: float, until) -> bool:
        for _ in range(int(seconds / 0.05)):
            sim.update(0.05, -30.0, 9.0, "DAY")
            if until():
                return True
        return False

    def test_two_explorers_sit_play_and_part(self) -> None:
        sim, a, b = self._meeting()
        self.assertTrue(self._run(sim, 15, lambda: a.state == b.state == "card_game"))
        self.assertEqual((a.active_emote, b.active_emote), ("sit", "sit"))
        self.assertAlmostEqual(math.hypot(a.x - b.x, a.z - b.z), 2 * mmo_sim.CARD_SEAT_OFFSET, delta=0.5)
        self.assertNotEqual(a.card_host, b.card_host)
        self.assertTrue(self._run(sim, 40, lambda: a.state not in CARD_STATES and b.state not in CARD_STATES))
        self.assertEqual(sim.emergence.card_meets.total_games, 1)
        self.assertEqual((a.card_partner, b.card_partner), (None, None))
        self.assertGreater(a.card_cooldown_until, sim.elapsed + 200.0)

    def test_a_wave_pauses_the_pose_but_not_the_game(self) -> None:
        sim, a, b = self._meeting()
        self.assertTrue(self._run(sim, 15, lambda: a.state == "card_game"))
        sim.notify_local_player_emote("wave", a.x, a.z, reciprocate_chance=1.0)
        self.assertTrue(self._run(sim, 45, lambda: sim.emergence.card_meets.total_games == 1))

    def test_losing_a_player_frees_the_other(self) -> None:
        for away in ("event_away", "outpost_hold", "state"):
            sim, a, b = self._meeting()
            self.assertTrue(self._run(sim, 15, lambda: a.state == "card_game"))
            setattr(b, away, "idle" if away == "state" else True)
            self.assertTrue(self._run(sim, 3, lambda: a.state not in CARD_STATES), away)
            self.assertTrue(self._run(sim, 3, lambda: a.card_partner is None), away)
            self.assertEqual(sim.emergence.card_meets.total_games, 0)
            if away != "state":
                setattr(b, away, False)
            self.assertTrue(self._run(sim, 3, lambda: b.card_partner is None and b.state not in CARD_STATES), away)

    def test_explorers_meet_by_themselves_near_the_player(self) -> None:
        sim = MMOSimulator(WorldData(), seed=2)
        sim.emergence = EmergenceManager(seed=2)
        for _ in range(20 * 60 * 15):  # 15 minutes in the prairie, home of three explorers
            sim.update(0.05, 42.0, 52.0, "DAY")
        self.assertTrue(1 <= sim.emergence.card_meets.total_games <= 12, sim.emergence.card_meets.total_games)


if __name__ == "__main__":
    unittest.main()
