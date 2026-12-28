"""Offscreen smoke test: the Crownwatch Bank interior, the banker's menu and the auctioneer without bank business.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_bank_smoke.py
"""
from __future__ import annotations

import unittest


class TestBankSmoke(unittest.TestCase):
    def test_bank_holds_the_ledger_and_the_auction_house_does_not(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse, scene
        from core.interactions import resolve_contextual_interaction
        from tests.test_smoke import get_shared_offscreen_game
        from world.shop_sites import SITE_BY_KEY

        _app, game = get_shared_offscreen_game()
        wd, site, ph = game.world_data, SITE_BY_KEY["bank"], game.profile.emergence.holdings
        menus: list[dict] = []
        open_menu = game.npc_menu_ui.open_menu

        def _spy(name, options, **kw):
            menus.append({o.label: o for o in options})
            return open_menu(name, options, **kw)

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
            patch.object(game.npc_menu_ui, "open_menu", _spy),
            patch.dict(ph.pending, {"bank": 250}),
            patch.object(ph, "deposit", 0),
        ):
            game.update()
            dx, dz = site.door_point(site.entry_out)
            ix = resolve_contextual_interaction(zone="overworld", px=dx, py=0.0, pz=dz, facing_deg=0.0, world_data=wd)
            self.assertEqual((ix.kind, ix.target), ("enter_zone", "shop_bank"))
            game.enter_interior("shop_bank")
            game.update()
            self.assertEqual(game.current_zone, "shop_bank")

            hall = game.shop_hall_data["shop_bank"]
            maud = hall.keeper
            game.player.teleport(maud.x, maud.z - 2.4, 0.0)
            ix = resolve_contextual_interaction(
                zone="shop_bank", px=maud.x, py=0.0, pz=maud.z - 2.4, facing_deg=0.0, world_data=wd, shop_hall_data=hall,
            )
            self.assertEqual((ix.kind, ix.target), ("bank_teller", maud))
            ex = resolve_contextual_interaction(
                zone="shop_bank", px=hall.exit_pos[0], py=0.0, pz=hall.exit_pos[1], facing_deg=0.0, world_data=wd,
                shop_hall_data=hall,
            )
            self.assertEqual((ex.kind, ex.label), ("shop_hall_exit", "[F] Leave the Bank"))

            # Every ledger row of the menu opens its own tab, and all of them can be managed here.
            game._open_banker_menu(maud)
            menu = menus[-1]
            self.assertEqual(list(menu)[:4], ["Talk", "Deposits", "Guild Stakes", "Sponsorships"])
            self.assertTrue(any(label.startswith("Collect (") for label in menu))
            game.npc_menu_ui.close()
            for label, tab in (("Guild Stakes", "guild"), ("Sponsorships", "sponsor"), ("Deposits", "bank")):
                menu[label].callback()
                game.update()
                self.assertTrue(game.holdings_ui.is_open)
                self.assertEqual((game.holdings_ui.tab, game.holdings_ui._manage.text), (tab, ""))
            game.profile.currency.add(1000)
            before = game.profile.currency.total_copper
            game._on_holdings_action("deposit", "1000")
            self.assertEqual((ph.deposit, before - game.profile.currency.total_copper), (1000, 1000))
            game._on_holdings_action("withdraw", "all")
            self.assertEqual((ph.deposit, game.profile.currency.total_copper), (0, before))
            game.holdings_ui.close()

            game.exit_interior("shop_bank")
            game.update()
            self.assertEqual(game.current_zone, "overworld")
            leaked = [
                c.text for e in scene.children if e.enabled for c in e.children
                if isinstance(getattr(c, "text", None), str) and c.text == maud.name
            ]
            self.assertEqual(leaked, [])

            # The auctioneer only deals in auctions now, even with holdings income waiting.
            game._open_auctioneer_menu(game.auction_hall_data.auctioneer)
            game.npc_menu_ui.close()
            self.assertEqual([label for label in menus[-1] if not label.startswith("Collect (")], ["Talk", "Auctions", "Play Cards"])


if __name__ == "__main__":
    unittest.main()
