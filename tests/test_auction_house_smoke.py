"""Offscreen smoke test: the Crownwatch auctioneer, the auction window, listing / bidding / collecting and toasts.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_auction_house_smoke.py
"""
from __future__ import annotations

import unittest


class TestAuctionHouseSmoke(unittest.TestCase):
    def test_auctioneer_window_and_toasts_in_the_real_game(self) -> None:
        from panda3d.core import loadPrcFileData

        loadPrcFileData("", "window-type offscreen")
        loadPrcFileData("", "audio-library-name null")

        from unittest.mock import PropertyMock, patch
        from ursina import Ursina, mouse
        import main
        from assets.items import make_inventory_item
        from assets.npcs.townsfolk import AUCTIONEER_ID
        from core.auction_house import PLAYER

        _app = Ursina(window_type="offscreen")
        args = main.build_parser().parse_args(["--biome", "crownwatch", "--no-save"])
        game = main.MesaUrsinaApp(args)

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            game.update()
            # The townhouse is now a hall: its door is an `[F] Enter` and Perrin works the rostrum inside.
            from core.interactions import resolve_contextual_interaction

            wd = game.world_data
            self.assertFalse(any(n.npc_id == AUCTIONEER_ID for n in wd.overworld_npcs))
            dx, dz = wd._auction_house_door(3.0)
            self.assertTrue(wd.is_near_auction_house_entrance(dx, dz))
            ix = resolve_contextual_interaction(zone="overworld", px=dx, py=0.0, pz=dz, facing_deg=0.0, world_data=wd)
            self.assertEqual((ix.kind, ix.target), ("enter_zone", "auction_hall"))
            game.enter_interior("auction_hall")
            game.update()
            self.assertEqual(game.current_zone, "auction_hall")
            hall = game.auction_hall_data
            npc = hall.auctioneer
            self.assertEqual(npc.npc_id, AUCTIONEER_ID)
            ix = resolve_contextual_interaction(
                zone="auction_hall", px=npc.x, py=0.0, pz=npc.z - 2.0, facing_deg=0.0, world_data=wd, auction_hall_data=hall,
            )
            self.assertEqual((ix.kind, ix.target), ("auction_hall_npc", npc))
            ex = resolve_contextual_interaction(
                zone="auction_hall", px=hall.exit_pos[0], py=0.0, pz=hall.exit_pos[1], facing_deg=0.0, world_data=wd,
                auction_hall_data=hall,
            )
            self.assertEqual(ex.kind, "auction_hall_exit")

            em = game.profile.emergence
            ah = em.item_market.auction
            for _ in range(60):
                em.item_market.tick_hours(1.0)
            self.assertTrue(ah.listings)

            # The auctioneer's menu opens (Talk / Auctions) and the window paints every tab cleanly.
            game._open_auctioneer_menu(npc)
            self.assertTrue(game.npc_menu_ui.is_open)
            game.npc_menu_ui.close()
            game.profile.currency.add(10_000_000)
            game._open_auction_house()
            ui = game.auction_ui
            self.assertTrue(ui.is_open)
            for tab in ("browse", "bids", "mine", "sell", "history"):
                ui.set_tab(tab)
                game.update()
            ui.set_tab("browse")

            # Bid on the first listing through the window: purse is charged, bid is held.
            before = game.profile.currency.total_copper
            ui._click_row(0)
            listing = ui._selected()
            ui._do_bid()
            self.assertEqual(listing.bidder_id, PLAYER)
            self.assertEqual(before - game.profile.currency.total_copper, listing.escrow)

            # List a sword from the pack: deposit charged, item leaves the pack, shows under My Auctions.
            sword = make_inventory_item("sunfall_greatsword")
            game.profile.inventory.add_item(sword)
            ui.set_tab("sell")
            idx = next(i for i, r in enumerate(ui._rows) if r[2] is sword)
            ui._click_row(idx - ui._scroll)
            ui._do_list()
            self.assertEqual(len(ah.player_listings()), 1)
            self.assertFalse(any(it is sword for _b, _i, it in ui._sellables()))
            ui.set_tab("mine")
            self.assertEqual(len(ui._rows), 1)

            # Own results are toasted: force a win and a loss, then let the HUD drain the queue.
            ah._close(listing)
            ah.events.append({"kind": "lost", "name": "Test Blade", "price": 123, "to": "Vane"})
            game._auction_event_timer = 5.0
            game._update_auction_events(0.1)
            self.assertEqual(ah.events, [])
            ui.set_tab("browse")
            ui._collect()
            self.assertEqual(ah.pending_claims(), 0)
            ui.close()
            self.assertFalse(ui.is_open)
            game.update()

            # The hall's lot board reflects the block, then the door leads back to the village.
            sc = game.auction_hall_scene
            sc.refresh_listings(ah)
            self.assertEqual(sum(1 for c in sc._cards if c.enabled), min(len(ah.listings), len(sc._cards)))
            game.exit_interior("auction_hall")
            game.update()
            self.assertEqual(game.current_zone, "overworld")


if __name__ == "__main__":
    unittest.main()
