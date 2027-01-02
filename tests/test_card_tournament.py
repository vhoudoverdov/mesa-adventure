"""Unit tests for the seasonal Pinecrest Inn Card Tournament (`core/card_tournament.py`)."""
from __future__ import annotations

import copy
import unittest

from core.card_catalog import CARD_CATALOG
from core.card_tournament import (
    BRACKET_SIZE,
    CHAMPION_PRIZE_COPPER,
    COOLDOWN_HOURS,
    ENTRY_FEE_COPPER,
    PLAYER_ROUND_WINDOW_HOURS,
    PLAYER_TOKEN,
    ROUND_DURATION_HOURS,
    TOURNAMENT_DAYS,
    WITHDRAW_REFUND_COPPER,
    edition_label,
    edition_reg_open_hours,
    edition_start_hours,
)
from core.currency import Currency
from core.emergence import EmergenceManager
from core.festivals import FESTIVAL_SPECS
from core.history import WorldHistory
from world.tavern_data import TavernWorldData


_PRE_REG_SEED = 99
_PRE_REG_SNAPSHOT: tuple[WorldHistory, EmergenceManager] | None = None


def _advance_to(hist: WorldHistory, em: EmergenceManager, target_hours: float, step: float = 1.0) -> None:
    while hist.calendar.total_hours < target_hours - 1e-6:
        dt = min(step, target_hours - hist.calendar.total_hours)
        hist.advance_hours(dt)
        em.tick_game_hours(dt)


def _make_pre_reg_world() -> tuple[WorldHistory, EmergenceManager]:
    """Return an isolated `(WorldHistory, EmergenceManager)` cloned just before Edition 1 registration opens.

    Avoids repeating a ~420-hour full-world EmergenceManager warmup across every tournament test.
    """
    global _PRE_REG_SNAPSHOT
    if _PRE_REG_SNAPSHOT is None:
        hist = WorldHistory()
        em = EmergenceManager(seed=_PRE_REG_SEED)
        em.history = hist
        _advance_to(hist, em, edition_reg_open_hours(1) - 1.0, step=12.0)
        _PRE_REG_SNAPSHOT = (hist, em)
    return copy.deepcopy(_PRE_REG_SNAPSHOT)


class TestCardTournament(unittest.TestCase):
    def test_schedule_offset_from_festivals(self) -> None:
        festival_days: set[int] = set()
        for spec in FESTIVAL_SPECS:
            for d in range(spec.start_day, spec.start_day + spec.duration_days):
                festival_days.add(d)
        for td in TOURNAMENT_DAYS:
            self.assertNotIn(td, festival_days)

    def test_unregistered_tournament_resolves_silently_over_hours(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament

        # Advance into registration window (Day 17, 14:00)
        _advance_to(hist, em, edition_reg_open_hours(1) + 0.5, step=6.0)
        self.assertEqual(t.phase, "registering")
        self.assertEqual(t.edition, 1)
        self.assertFalse(t.is_inn_active())
        self.assertEqual(t.drain_player_notices(), [])

        # Advance to start time (Day 20, 14:00)
        _advance_to(hist, em, edition_start_hours(1) + 0.1, step=2.0)
        self.assertEqual(t.phase, "active")
        self.assertTrue(t.is_inn_active())
        self.assertEqual(len(t.entrants), BRACKET_SIZE)
        self.assertEqual(len(t.active_explorer_handles()), BRACKET_SIZE)
        self.assertNotIn(PLAYER_TOKEN, t.entrants)
        self.assertEqual(t.drain_player_notices(), [])  # silence rule

        # Advance through all 3 rounds naturally (~6h)
        _advance_to(hist, em, edition_start_hours(1) + 3 * ROUND_DURATION_HOURS + 0.5, step=1.0)
        self.assertEqual(t.phase, "cooldown")
        self.assertTrue(t.champion)
        self.assertIn(t.champion, t.entrants)
        self.assertEqual(len(t.history), 1)
        self.assertEqual(t.drain_player_notices(), [])

        # Advance past cooldown -> idle & explorers dispersed
        _advance_to(
            hist,
            em,
            edition_start_hours(1) + 3 * ROUND_DURATION_HOURS + COOLDOWN_HOURS + 1.0,
            step=1.0,
        )
        self.assertEqual(t.phase, "idle")
        self.assertFalse(t.is_inn_active())
        self.assertEqual(len(t.active_explorer_handles()), 0)

    def test_registered_player_wins_cup_and_gets_reward(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament
        cur = Currency(500)

        _advance_to(hist, em, edition_reg_open_hours(1) + 1.0, step=12.0)
        ok, _ = t.register_player(cur, hist.calendar)
        self.assertTrue(ok)
        self.assertEqual(cur.total_copper, 500 - ENTRY_FEE_COPPER)

        # Withdraw refunds partial fee, then re-register
        ok_w, _ = t.withdraw_player(cur)
        self.assertTrue(ok_w)
        self.assertEqual(cur.total_copper, 500 - ENTRY_FEE_COPPER + WITHDRAW_REFUND_COPPER)
        ok2, _ = t.register_player(cur, hist.calendar)
        self.assertTrue(ok2)

        # Start tournament
        _advance_to(hist, em, edition_start_hours(1) + 0.1, step=2.0)
        self.assertEqual(t.phase, "active")
        self.assertIn(PLAYER_TOKEN, t.entrants)
        self.assertEqual(len(t.active_explorer_handles()), BRACKET_SIZE - 1)
        self.assertEqual(len(t.drain_player_notices()), 1)

        # Win Quarterfinal, Semifinal, and Final
        for expected_round in (0, 1, 2):
            self.assertEqual(t.current_round, expected_round)
            self.assertIsNotNone(t.player_pending_match())
            _msg, reward = t.report_player_match(em, won=True, calendar=hist.calendar)
            if expected_round < 2:
                self.assertIsNone(reward)
            else:
                self.assertIsNotNone(reward)
                assert reward is not None
                self.assertEqual(reward.copper, CHAMPION_PRIZE_COPPER)
                self.assertTrue(reward.card_holo)
                self.assertIn(reward.card_species_id, CARD_CATALOG)

        self.assertEqual(t.phase, "cooldown")
        self.assertEqual(t.champion, PLAYER_TOKEN)
        self.assertEqual(t.player_status, "champion")
        inn_texts = [e.text for e in hist.filtered("inn")]
        self.assertTrue(any("Registration opened" in txt for txt in inn_texts))
        self.assertTrue(any("began at The Pinecrest Inn" in txt for txt in inn_texts))
        self.assertTrue(any("defeated" in txt for txt in inn_texts))

    def test_registered_player_loss_disqualifies_and_bracket_finishes(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament
        cur = Currency(300)

        _advance_to(hist, em, edition_reg_open_hours(1) + 1.0, step=12.0)
        self.assertTrue(t.register_player(cur, hist.calendar)[0])
        _advance_to(hist, em, edition_start_hours(1) + 0.1, step=2.0)

        _msg, reward = t.report_player_match(em, won=False, calendar=hist.calendar)
        self.assertIsNone(reward)
        self.assertEqual(t.player_status, "eliminated")
        self.assertIsNone(t.player_pending_match())

        # Remaining rounds finish naturally over in-game hours
        _advance_to(hist, em, edition_start_hours(1) + 12.0, step=1.0)
        self.assertEqual(t.phase, "idle")
        self.assertEqual(len(t.history), 1)
        self.assertNotEqual(t.history[0].champion, PLAYER_TOKEN)

    def test_cup_names_read_naturally(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament
        self.assertEqual(edition_label(1), "Spring Pinecrest Card Cup (Year 1, Day 21)")
        lines = [
            EmergenceManager(seed=_PRE_REG_SEED).card_tournament.status_summary(WorldHistory().calendar),
            t.status_summary(hist.calendar),
        ]
        _advance_to(hist, em, edition_reg_open_hours(1) + 1.0, step=12.0)
        lines.append(t.status_summary(hist.calendar))
        _advance_to(hist, em, edition_start_hours(1) + 0.1, step=2.0)
        td = TavernWorldData(seed=5)
        td.emergence = em
        td.sync_visiting_explorer()
        lines += [e.text for e in hist.filtered("inn")]
        lines += [ln for n in td.npcs if n.role == "tournament" for ln in n.dialogue_lines]
        for line in lines:
            self.assertNotRegex(line, r"(?i)\bthe the\b|\b(next|spring|summer|autumn|winter) the\b")

    def test_drawn_match_is_replayed(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament
        _advance_to(hist, em, edition_reg_open_hours(1) + 1.0, step=12.0)
        t.register_player(Currency(300), hist.calendar)
        _advance_to(hist, em, edition_start_hours(1) + PLAYER_ROUND_WINDOW_HOURS - 0.1, step=1.0)
        opp = t.player_current_opponent()
        msg, reward = t.report_player_match(em, won=False, drawn=True, calendar=hist.calendar)
        self.assertIsNone(reward)
        self.assertIn("replayed", msg)
        _advance_to(hist, em, hist.calendar.total_hours + 0.5, step=0.25)
        self.assertEqual((t.player_status, t.player_current_opponent()), ("active", opp))

    def test_round_clock_waits_at_the_table_and_quitting_concedes(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament
        _advance_to(hist, em, edition_reg_open_hours(1) + 1.0, step=12.0)
        t.register_player(Currency(300), hist.calendar)
        _advance_to(hist, em, edition_start_hours(1) + 0.1, step=2.0)
        opp = t.player_current_opponent()
        t.player_seated = True
        _advance_to(hist, em, hist.calendar.total_hours + 3 * PLAYER_ROUND_WINDOW_HOURS, step=1.0)
        self.assertEqual(t.player_current_opponent(), opp)

        def reload() -> EmergenceManager:
            em2 = EmergenceManager(seed=99)
            em2.history = hist
            em2.load_dict(em.to_dict())
            return em2

        self.assertEqual(reload().card_tournament.player_current_opponent(), opp)  # no card down yet
        t.drain_player_notices()
        t.player_match_started = True
        t2 = reload().card_tournament
        self.assertIsNone(t2.player_current_opponent())
        self.assertEqual((t2.player_status, t2.player_seated), ("forfeited", False))
        self.assertTrue(any("unfinished" in n for n in t2.drain_player_notices()))

        # Standing up starts the clock again; finishing the match clears the mark
        t.report_player_match(em, won=True, calendar=hist.calendar)
        self.assertFalse(t.player_match_started)
        t.player_seated = False
        _advance_to(hist, em, hist.calendar.total_hours + PLAYER_ROUND_WINDOW_HOURS + 1.0, step=0.5)
        self.assertEqual(t.player_status, "forfeited")

    def test_registered_player_forfeit_on_missed_deadline(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament
        cur = Currency(200)

        _advance_to(hist, em, edition_reg_open_hours(1) + 1.0, step=12.0)
        self.assertTrue(t.register_player(cur, hist.calendar)[0])
        _advance_to(hist, em, edition_start_hours(1) + 0.1, step=2.0)
        t.drain_player_notices()  # clear start notice

        # Miss the Round 1 window completely
        _advance_to(hist, em, edition_start_hours(1) + PLAYER_ROUND_WINDOW_HOURS + 0.5, step=0.5)
        self.assertEqual(t.player_status, "forfeited")
        self.assertTrue(any(m.involves_player() and m.forfeit for m in t.rounds[0]))
        notices = t.drain_player_notices()
        self.assertTrue(any("forfeit" in n.lower() for n in notices))

    def test_persistence_and_tavern_sync(self) -> None:
        hist, em = _make_pre_reg_world()
        t = em.card_tournament
        cur = Currency(300)

        _advance_to(hist, em, edition_reg_open_hours(1) + 1.0, step=12.0)
        self.assertTrue(t.register_player(cur, hist.calendar)[0])
        _advance_to(hist, em, edition_start_hours(1) + 0.1, step=2.0)

        # Round-trip save/load
        saved = em.to_dict()
        em2 = EmergenceManager(seed=_PRE_REG_SEED)
        em2.history = hist
        em2.load_dict(saved)
        self.assertEqual(em2.card_tournament.phase, "active")
        self.assertEqual(em2.card_tournament.entrants, t.entrants)
        self.assertEqual(em2.card_tournament.player_current_opponent(), t.player_current_opponent())

        # TavernData spawns the 7 NPC entrants and marks player's opponent
        td = TavernWorldData(seed=5)
        td.emergence = em2
        td.sync_visiting_explorer()
        self.assertTrue(td.tournament_active)
        t_npcs = [n for n in td.npcs if n.role == "tournament"]
        self.assertEqual(len(t_npcs), BRACKET_SIZE - 1)
        opp_name = em2.card_tournament.player_current_opponent()
        opp_npc = next((n for n in t_npcs if n.name == opp_name), None)
        self.assertIsNotNone(opp_npc)
        assert opp_npc is not None
        self.assertIn("Opponent", opp_npc.title)

        # Ensure no two ground-floor NPCs (including visitor & tournament entrants) spawn on top of each other
        f1 = [n for n in td.npcs if n.floor == 1]
        for i in range(len(f1)):
            for j in range(i + 1, len(f1)):
                dist = ((f1[i].x - f1[j].x) ** 2 + (f1[i].z - f1[j].z) ** 2) ** 0.5
                self.assertGreater(
                    dist,
                    0.9,
                    f"Overlapping Pinecrest NPCs: {f1[i].name} ({f1[i].role}) and {f1[j].name} ({f1[j].role})",
                )

    def test_tabletop_card_world_to_board_cell_both_sides(self) -> None:
        from world.tavern_cards_visuals import world_to_board_cell

        tx, tz = -3.6, 1.8
        sx, sz = 0.28, 0.34
        # South bench (player_side = -1): +Z is far row (row 0), +X is right col (col 2)
        self.assertEqual(
            world_to_board_cell(tx, tz, table_x=tx, table_z=tz, player_side=-1, board_size=3, cell_step_x=sx, cell_step_z=sz),
            (1, 1),
        )
        self.assertEqual(
            world_to_board_cell(tx - sx, tz + sz, table_x=tx, table_z=tz, player_side=-1, board_size=3, cell_step_x=sx, cell_step_z=sz),
            (0, 0),
        )
        self.assertEqual(
            world_to_board_cell(tx + sx, tz - sz, table_x=tx, table_z=tz, player_side=-1, board_size=3, cell_step_x=sx, cell_step_z=sz),
            (2, 2),
        )
        # North bench (player_side = +1): rotated 180 deg, so -Z is far row (row 0), -X is right col (col 2)
        self.assertEqual(
            world_to_board_cell(tx + sx, tz - sz, table_x=tx, table_z=tz, player_side=1, board_size=3, cell_step_x=sx, cell_step_z=sz),
            (0, 0),
        )
        self.assertIsNone(
            world_to_board_cell(tx + 5.0, tz, table_x=tx, table_z=tz, player_side=-1, board_size=3, cell_step_x=sx, cell_step_z=sz)
        )


if __name__ == "__main__":
    unittest.main()
