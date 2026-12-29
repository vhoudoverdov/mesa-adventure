"""Offscreen smoke test: Fort Command window, garrison hiring, live troop rigs and the Ledger of Holdings.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_fort_holdings_smoke.py
"""
from __future__ import annotations

import unittest


class TestFortHoldingsSmoke(unittest.TestCase):
    def test_fort_command_and_ledger_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch

        from ursina import mouse

        from core.frontier_outposts_site import FRIENDLY_OUTPOST_STAGES, OUTPOST_SITES
        from core.frontier_skirmish import troop_staging_positions
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            fo = game.profile.emergence.frontier_outposts
            site = next(s for s in OUTPOST_SITES if fo.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES)
            st = fo.states[site.site_id]
            st.skirmish = None
            st.tier = max(st.tier, 3)
            st.player_contrib = 90.0
            game.profile.currency.add(60_000)

            game._handle_frontier_outpost_prop(site.site_id)
            self.assertTrue(game.fort_command_ui.is_open)
            game._on_fort_action("charter", "")
            self.assertTrue(fo.holdings.is_chartered(site.site_id))
            game._on_fort_action("deposit", "1000")
            game._on_fort_action("hire", "militia")
            game._on_fort_action("hire", "crossbowman")
            self.assertEqual(fo.holdings.get(site.site_id).total_troops, 2)
            ui = game.fort_command_ui
            ui._b_tab_workers._clicked()
            self.assertEqual(ui._card_units, ["woodcutter", "miner", "herbalist"] + [""] * 5)
            ui._cards[1]["hire"]._clicked()
            ui._cards[2]["hire"]._clicked()
            ui._cards[2]["dismiss"]._clicked()
            self.assertEqual(fo.holdings.get(site.site_id).workers, {"miner": 1})
            self.assertEqual(fo.holdings.get(site.site_id).total_troops, 2)
            ui._b_tab_garrison._clicked()
            self.assertEqual(ui._card_units[0], "militia")
            game.update()
            game.fort_command_ui.handle_input("escape")
            self.assertFalse(game.fort_command_ui.is_open)

            # Live troop rigs spawn, stream into visuals and are released cleanly
            roster = fo.holdings.live_roster(site.site_id)
            troops = game.mmo.spawn_outpost_troops(site.site_id, roster, troop_staging_positions(site, len(roster)))
            self.assertEqual(len(troops), 2)
            game.mmo_vis._stream_wanderer_visuals(troops[0].x, troops[0].z, force=True)
            game.mmo_vis.update(0.0, True, player_pos=(troops[0].x, troops[0].z))
            game.mmo.release_outpost_troops(site.site_id)
            game.mmo_vis._stream_wanderer_visuals(troops[0].x, troops[0].z, force=True)
            self.assertEqual(game.mmo.troops, [])

            for tab, editable in (("bank", ("bank", "guild", "sponsor")), ("trade", ("trade",)), ("kitchen", ("kitchen",))):
                game._open_holdings_ledger(tab, editable)
                self.assertTrue(game.holdings_ui.is_open)
                game.update()
            # Kitchen rows name the bed and the pond once each (the ledger adds the label, the view only the state)
            garden, pond = game.profile.garden, game.profile.pond
            for unlocked, state in ((False, "not rented"), (True, "empty")):
                with patch.object(garden, "unlocked", unlocked), patch.object(pond, "unlocked", unlocked):
                    game._refresh_holdings_ledger()
                for row, label in ((1, "Garden bed: "), (2, "Inn pond: ")):
                    self.assertTrue(game.holdings_ui._rows[row]["solo"].text.startswith(label + state))
            game._open_holdings_ledger("bank", ("bank", "guild", "sponsor"))
            game._on_holdings_action("deposit", "1000")
            self.assertEqual(game.profile.emergence.holdings.deposit, 1000)
            game._on_holdings_action("buy_share", "dwarven_ore")  # not editable here: refused
            self.assertEqual(game.profile.emergence.holdings.trade_shares, {})
            game._on_holdings_action("claim", "all")
            game.holdings_ui.handle_input("escape")
            self.assertFalse(game.holdings_ui.is_open)


if __name__ == "__main__":
    unittest.main()
