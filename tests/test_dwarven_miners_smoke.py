"""Offscreen smoke test: the miners outside the Echoing Caverns talk, trade and sit down to cards.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_dwarven_miners_smoke.py
"""
from __future__ import annotations

import unittest
from unittest import mock

from core.ecology import SpawnTicket


class TestDwarvenMinersSmoke(unittest.TestCase):
    def setUp(self) -> None:
        from tests.test_smoke import get_shared_offscreen_game, stub_offscreen_mouse

        _app, self.game = get_shared_offscreen_game()
        self.game.modals.close_all()
        self.enterContext(stub_offscreen_mouse())
        p = self.game.player
        self.addCleanup(lambda pos=(p.x, p.y, p.z): (setattr(p, "x", pos[0]), setattr(p, "y", pos[1]), setattr(p, "z", pos[2])))
        self.addCleanup(self.game.modals.close_all)
        self.miner = next(n for n in self.game.world_data.overworld_npcs if n.role == "dwarf_miner")
        p.x, p.y, p.z = self.miner.x + 1.6, self.miner.y, self.miner.z
        self.game.world_scene._update_overworld_npc_visuals(p.x, p.z, force=True)

    def _menu(self) -> dict:
        with mock.patch.object(self.game.npc_menu_ui, "open_menu") as opened:
            self.game.handle_input("f")
        name, options = opened.call_args.args
        self.assertEqual(name, self.miner.name)
        return {o.label: o.callback for o in options}

    def test_f_opens_talk_trade_and_cards(self) -> None:
        menu = self._menu()
        self.assertEqual(list(menu), ["Talk", "Trade", "Play Cards"])
        menu["Talk"]()
        self.assertTrue(self.miner.chat_text)

    def test_trade_opens_the_window_or_refuses_with_a_cooldown(self) -> None:
        game = self.game
        with mock.patch("main.roll_trade_initiation", return_value=(True, "")):
            self._menu()["Trade"]()
        self.assertTrue(game.explorer_trade_ui.is_open)
        session = game.explorer_trade_ui.session
        self.assertEqual(session.explorer_name, self.miner.name)
        self.assertGreater(session.explorer_purse.total_copper, 0)
        self.assertTrue(session.explorer_resources)
        game.update()
        game._on_explorer_trade_outcome(session.explorer, "declined", "No deal.")
        self.assertEqual(self.miner.chat_text, "No deal.")
        game.explorer_trade_ui.close()

        with mock.patch("main.roll_trade_initiation", return_value=(False, "Not today.")):
            self._menu()["Trade"]()
        self.assertFalse(game.explorer_trade_ui.is_open)
        self.assertEqual(self.miner.chat_text, "Not today.")
        with mock.patch("main.roll_trade_initiation", return_value=(True, "")):
            self._menu()["Trade"]()  # still cooling off
        self.assertFalse(game.explorer_trade_ui.is_open)
        game._townsfolk_traders.clear()

    def test_miner_sits_at_the_card_table_and_goes_home_after(self) -> None:
        game, miner = self.game, self.miner
        home = (miner.x, miner.y, miner.z, miner.facing_deg)
        self._menu()["Play Cards"]()
        self.assertTrue(game._is_tavern_cards_active())
        self.assertTrue(miner.seated)
        vis = game.tavern_cards_vis
        self.assertAlmostEqual(miner.x, vis.table_x)
        self.assertLess(abs(miner.z - vis.table_z), 1.5)
        for _ in range(3):
            game.update()
        rig = game.world_scene._ow_npc_by_id[miner.npc_id]
        self.assertTrue(rig.root.enabled)
        self.assertAlmostEqual(rig.root.x, miner.x, places=3)
        game.stop_tavern_cards()
        self.assertFalse(miner.seated)
        self.assertEqual((miner.x, miner.y, miner.z, miner.facing_deg), home)

    def test_old_save_respawn_ticket_for_a_miner_is_ignored(self) -> None:
        ticket = SpawnTicket("dwarven_miner", "dwarven_miner_1", -77.5, -69.0, "passive", 140.0, 601, 0.0, 1)
        self.assertIsNone(self.game._ecology_respawn(ticket))


if __name__ == "__main__":
    unittest.main()
