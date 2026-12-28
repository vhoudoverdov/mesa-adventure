"""Offscreen smoke test: [M] cycles minimap -> full map -> zone & time pill -> off in every kind of area.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_map_modes_smoke.py
"""
from __future__ import annotations

import unittest


class TestMapModesSmoke(unittest.TestCase):
    def test_m_cycles_the_map_modes(self) -> None:
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        game.modals.close_all()

        def shown() -> str:
            game.update()
            panels = {
                "minimap": any(
                    p.root.enabled for p in (game.overworld_minimap, game.tomb_minimap, game.cinder_city_minimap)
                ),
                "full": game.full_map.is_open,
                "clock": game.indoor_clock.root.enabled,
            }
            on = [k for k, v in panels.items() if v]
            self.assertLessEqual(len(on), 1)
            return on[0] if on else "off"

        def press(n: int) -> list[str]:
            out = []
            for _ in range(n):
                game.handle_input("m")
                out.append(shown())
            return out

        previous = game.overworld_map_mode
        try:
            game.overworld_map_mode = "off"
            self.assertEqual(press(5), ["minimap", "full", "clock", "off", "minimap"])
            press(2)
            self.assertEqual(game.indoor_clock._last_header, game._map_location_name().upper()[:22])
            game.indoor_clock._handle_close_click()
            self.assertEqual((shown(), game.overworld_map_mode), ("off", "off"))

            # Buildings open on the pill and have no minimap; Esc on the full map returns to the panel under it.
            game.enter_interior("temple")
            self.assertEqual(shown(), "clock")
            self.assertEqual(press(4), ["off", "full", "clock", "off"])
            press(2)
            game.handle_input("m")
            game.handle_input("m")
            game.handle_input("escape")
            self.assertEqual(shown(), "off")
            game.exit_interior("temple")

            game.enter_interior("cinder_city")
            self.assertEqual(shown(), "minimap")
            self.assertEqual(press(4), ["full", "clock", "off", "minimap"])
            game.exit_interior("cinder_city")

            game.enter_tomb(theme="sun_tomb")
            self.assertEqual(shown(), "minimap")
            self.assertEqual(press(4), ["full", "clock", "off", "minimap"])
            game.handle_input("m")
            game.handle_input("escape")
            self.assertEqual(shown(), "minimap")
            game.exit_tomb()
        finally:
            game.modals.close_all()
            game.overworld_map_mode = previous


if __name__ == "__main__":
    unittest.main()
