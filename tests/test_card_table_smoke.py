"""Offscreen smoke test: leaving the card table, Card Cup results shown while seated, and trail games pausing combat.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_card_table_smoke.py
"""
from __future__ import annotations

import unittest
from unittest import mock

from core.card_game import BestiaryMatch
from core.card_tournament import PLAYER_TOKEN, CardTournamentSim, edition_start_hours


class TestCardTableSmoke(unittest.TestCase):
    def setUp(self) -> None:
        from tests.test_smoke import get_shared_offscreen_game

        _app, self.game = get_shared_offscreen_game()
        self.game.modals.close_all()

    def tearDown(self) -> None:
        self.game.modals.close_all()
        if self.game.current_zone == "tavern":
            self.game.exit_interior("tavern")

    def _start_cup(self) -> CardTournamentSim:
        game = self.game
        previous = game.profile.emergence.card_tournament
        self.addCleanup(setattr, game.profile.emergence, "card_tournament", previous)
        cup = CardTournamentSim()
        cup.edition, cup.phase, cup.player_registered = 1, "registering", True
        cup._begin_tournament(game.profile.emergence, edition_start_hours(1))
        cup.round_deadline_hours = 10.0**9
        game.profile.emergence.card_tournament = cup
        game.enter_interior("tavern")
        game._start_tournament_match()
        return cup

    def _win(self, match: BestiaryMatch) -> None:
        match.finished, match.winner = True, "player"
        self.game.tavern_cards_vis._after_turn()

    def test_escape_mid_cup_match_warns_then_concedes(self) -> None:
        cup = self._start_cup()
        vis = self.game.tavern_cards_vis
        self.game.handle_input("escape")  # nothing played yet: leaving is free
        self.assertFalse(vis.is_active)
        self.assertIsNotNone(cup.player_pending_match())
        self.assertFalse(cup.player_seated)

        self.game._start_tournament_match()
        self.assertTrue(cup.player_seated)
        self.assertFalse(cup.player_match_started)
        vis._place_player_card(1, 1)
        self.assertTrue(cup.player_match_started)
        self.game.handle_input("escape")
        self.assertTrue(vis.is_active)
        self.assertIn("forfeits", vis._hint_text.text)
        self.game.handle_input("escape")
        self.assertFalse(vis.is_active)
        self.assertEqual(cup.player_status, "eliminated")
        self.assertFalse(cup.player_seated or cup.player_match_started)
        self.game.update()
        self.assertTrue(self.game.banner_text.enabled)
        self.assertIn("Defeated", self.game.banner_text.text)

    def test_cup_result_is_shown_at_the_table_and_prize_is_kept(self) -> None:
        game = self.game
        cup = self._start_cup()
        vis, cards = game.tavern_cards_vis, game.profile.card_collection
        match = vis.match
        sid, holo = match.opponent_initial_hand[match.best_prize_index()]
        before = cards.count(sid, holo)
        self._win(match)
        self.assertEqual(cup.current_round, 1)
        self.assertIn("Victory over", vis._hint_text.text)
        self.assertLess(vis._hint_bg.scale_x, 1.3)
        for _ in range(3):
            game.update()
        game.handle_input("escape")
        self.assertEqual(cards.count(sid, holo), before + 1)

        # The champion's longest message still fits on screen.
        for _ in range(2):
            game._start_tournament_match()
            self._win(vis.match)
        self.assertEqual(cup.champion, PLAYER_TOKEN)
        note = vis._hint_text.text.replace("\n", " ")
        self.assertIn("Champion!", note)
        self.assertIn("Holographic", note)
        self.assertLess(vis._hint_bg.scale_x, 1.3)

    def test_trail_game_pauses_combat(self) -> None:
        from assets.monsters import spawn_monster

        game = self.game
        p = game.player
        foe = spawn_monster("skeleton", "card_smoke_foe", p.x + 1.0, p.z, y=p.y)
        foe.engaged = True
        game.world_data.monsters.append(foe)
        self.addCleanup(game.world_data.monsters.remove, foe)
        game._start_card_match("explorer:Nobody", "Nobody")
        self.assertTrue(game._is_tavern_cards_active())
        hp, spot = game.combat.hp, (foe.x, foe.z)
        for _ in range(120):
            game.update()
        self.assertGreaterEqual(game.combat.hp, hp)
        self.assertEqual((foe.x, foe.z), spot)

    def test_trail_table_moves_off_a_wall_or_falls_back_to_the_card_window(self) -> None:
        game = self.game
        p, world = game.player, game.world_data
        wall = world.add_box_collider(p.x - 0.8, p.z + 1.15, 0.3, 3.0)
        self.addCleanup(lambda: wall in world.box_colliders and world.remove_box_collider(wall))
        game._start_card_match("explorer:Nobody", "Nobody")
        vis = game.tavern_cards_vis
        self.assertTrue(vis.is_active)
        self.assertGreaterEqual(vis.table_x - 0.8, wall.x + wall.half_x)
        game.stop_tavern_cards()

        with mock.patch("core.card_table_spot.find_card_table_spot", return_value=None):
            game._start_card_match("explorer:Nobody", "Nobody")
        self.assertFalse(vis.is_active)
        self.assertTrue(game.card_game_ui.is_open)


if __name__ == "__main__":
    unittest.main()
