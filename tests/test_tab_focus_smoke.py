"""Offscreen smoke test: [Tab] cycles the tabs of the real windows and no longer toggles the map.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_tab_focus_smoke.py
"""
from __future__ import annotations

import unittest


class TestTabFocusSmoke(unittest.TestCase):
    def test_tab_cycles_the_last_used_window(self) -> None:
        from unittest.mock import PropertyMock, patch

        from ursina import Vec3, mouse

        from assets.monsters.mercenary import create_mercenary
        from tests.test_smoke import get_shared_offscreen_game
        from ui.history_book_ui import BOOK_TABS

        _app, game = get_shared_offscreen_game()
        inv, merc_ui = game.inventory_ui, game.mercenary_inv_ui
        game.modals.close_all()
        previous_merc = game.active_mercenary
        merc = create_mercenary("merc_barbarian", game.player.x - 1.4, game.player.y, game.player.z - 1.2)
        game.active_mercenary = merc
        cursor = [0.0, 0.0]
        pointer = [
            patch.object(type(mouse), "x", new_callable=PropertyMock, side_effect=lambda: cursor[0]),
            patch.object(type(mouse), "y", new_callable=PropertyMock, side_effect=lambda: cursor[1]),
            patch.object(type(mouse), "position", new_callable=PropertyMock, side_effect=lambda: Vec3(cursor[0], cursor[1], 0)),
        ]
        for p in pointer:
            p.start()
        try:
            # Nothing tabbed open: Tab does nothing (the map stays as it was).
            mode, map_open = game.overworld_map_mode, game.full_map.is_open
            game.handle_input("tab")
            self.assertEqual((game.overworld_map_mode, game.full_map.is_open), (mode, map_open))

            game.handle_input("i")
            inv.set_tab("inventory")
            for expected in ("equipment", "stats", "quests", "inventory"):
                game.handle_input("tab")
                self.assertEqual(inv.current_tab, expected)

            # Opening the mercenary window leaves the player's as the default until it is used.
            game.handle_input("o")
            game.handle_input("tab")
            self.assertEqual((inv.current_tab, merc_ui.tab), ("equipment", "inventory"))
            cursor[:] = [float(merc_ui._root.x), float(merc_ui._root.y)]
            game.handle_input("left mouse down")
            game.handle_input("tab")
            self.assertEqual((inv.current_tab, merc_ui.tab), ("equipment", "equipment"))
            game.handle_input("o")

            game.handle_input("i")
            game.handle_input("c")
            game.catch_book.set_tab("fishing")
            game.handle_input("tab")
            self.assertEqual(game.catch_book.active_tab, "mining")
            shiny = game.catch_book.show_shiny_variant
            game.handle_input("v")
            self.assertNotEqual(game.catch_book.show_shiny_variant, shiny)
            game.handle_input("v")
            game.handle_input("escape")

            game.history_book_ui.open(game.world_history, game.profile.emergence.item_market, game.profile.emergence.guilds)
            game.history_book_ui.set_category(BOOK_TABS[-1])
            game.handle_input("tab")
            self.assertEqual(game.history_book_ui._category, BOOK_TABS[0])
            game.history_book_ui.close()
        finally:
            for p in pointer:
                p.stop()
            game.modals.close_all()
            inv.close()
            inv.set_tab("inventory")
            merc_ui.hide()
            game.active_mercenary = previous_merc


if __name__ == "__main__":
    unittest.main()
