"""Offscreen smoke test: the Greenwood Fence in the Hollow Tree Fortress (night gate, door fee, barter window).

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_black_market_smoke.py
"""
from __future__ import annotations

import unittest


class TestBlackMarketSmoke(unittest.TestCase):
    def test_fence_at_night_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from core import black_market as bm
        from core.interactions import resolve_contextual_interaction
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            game.update()
            em = game.profile.emergence
            fort = game.fortress_data
            wd = game.world_data

            # By day the thieves are not there.
            game.time_of_day = 12.0
            game.enter_interior("fortress")
            game.update()
            self.assertFalse(fort.fence_open)
            self.assertFalse(game.fortress_scene._fence_root.enabled)

            # At night they are, and the corner is interactable.
            game.time_of_day = 22.0
            game.update()
            self.assertTrue(fort.fence_open)
            self.assertTrue(game.fortress_scene._fence_root.enabled)
            fx, fz = fort.fence_pos
            ix = resolve_contextual_interaction(
                zone="fortress", px=fx, py=0.0, pz=fz - 1.0, facing_deg=0.0, world_data=wd, fortress_data=fort,
            )
            self.assertEqual(ix.kind, "fortress_fence")

            # First approach asks the fee; paying opens the barter window and grants a pass until dawn.
            game.profile.currency.add(5_000)
            em.black_market.pass_until = -1.0  # the shared game may have paid in an earlier run
            self.assertFalse(em.black_market.has_pass())
            game._approach_fence()
            self.assertTrue(game.fence_fee_ui.is_open)
            before = game.profile.currency.total_copper
            game.fence_fee_ui.handle_input("1")
            self.assertEqual(game.profile.currency.total_copper, before - bm.FENCE_FEE_COPPER)
            self.assertTrue(em.black_market.has_pass())
            self.assertTrue(game.explorer_trade_ui.is_open)
            sess = game.explorer_trade_ui.session
            self.assertIsInstance(sess, bm.FenceTradeSession)
            sess.explorer_slot_clicked(sess.cheapest_idx())
            game.explorer_trade_ui.refresh()
            game.update()
            game.explorer_trade_ui.close()

            # A second approach the same night does not ask again.
            game._approach_fence()
            self.assertFalse(game.fence_fee_ui.is_open)
            self.assertTrue(game.explorer_trade_ui.is_open)
            game.explorer_trade_ui.close()

            # On another night Vex is along: the thieves say so, and charge half.
            from assets.monsters.mercenary import create_mercenary

            em.black_market.pass_until = -1.0
            with patch.object(game, "active_mercenary", create_mercenary("merc_rogue", "vex_fence", fx, fz - 1.5)):
                half = bm.door_fee_copper(em.factions, with_vex=True)
                self.assertEqual(half, bm.door_fee_copper(em.factions) // 2)
                game._approach_fence()
                self.assertIn("Vex", game.fence_fee_ui._prompt.text)
                self.assertIn(f"Pay {half}c", game.fence_fee_ui._pay_label.text)
                before = game.profile.currency.total_copper
                game.fence_fee_ui.handle_input("1")
                self.assertEqual(game.profile.currency.total_copper, before - half)
                self.assertTrue(em.black_market.has_pass())
                game.explorer_trade_ui.close()

            # Without Vex the prompt goes back to the full fee.
            em.black_market.pass_until = -1.0
            game._approach_fence()
            self.assertNotIn("Vex", game.fence_fee_ui._prompt.text)
            self.assertEqual(game.fence_fee_ui.fee_copper, bm.door_fee_copper(em.factions))
            game.fence_fee_ui.close()
            game.exit_interior("fortress")
            game.update()


if __name__ == "__main__":
    unittest.main()
