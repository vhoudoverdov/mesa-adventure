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

    def test_full_map_click_fast_travels_to_biome_or_fort(self) -> None:
        from core.frontier_outposts_site import OUTPOST_SITES
        from tests.test_smoke import get_shared_offscreen_game
        from ui import map_ui, pixel_map as pm
        from world.overworld_data import FAST_TRAVEL_SPOTS

        _app, game = get_shared_offscreen_game()
        game.modals.close_all()
        if game.current_zone != "overworld":
            game.fast_travel("mesa")

        frame = pm.overworld_frame()
        cell = map_ui.MAP_W / pm.ART_W

        def world_to_screen(wx: float, wz: float) -> tuple[float, float]:
            ax, ay = frame.to_art(wx, wz)
            return (
                float(game.full_map.root.x) + map_ui.MAP_X - map_ui.MAP_W * 0.5 + ax * cell,
                float(game.full_map.root.y) + map_ui.MAP_Y + map_ui.MAP_H * 0.5 - ay * cell,
            )

        try:
            # Pressing U no longer opens a fast-travel picker
            game.handle_input("u")
            self.assertFalse(game.full_map.is_open)

            # Open the full-screen overworld map
            game.toggle_full_map()
            self.assertTrue(game.full_map.is_open)

            # Outer sea click does nothing and keeps the map open
            sea_x = float(game.full_map.root.x) + map_ui.MAP_X - map_ui.MAP_W * 0.5 + 1.0 * cell
            sea_y = float(game.full_map.root.y) + map_ui.MAP_Y + map_ui.MAP_H * 0.5 - 1.0 * cell
            self.assertFalse(game.full_map.handle_click(sea_x, sea_y))
            self.assertTrue(game.full_map.is_open)

            # Clicking a fort resolves to the fort (priority over the underlying biome)
            site = OUTPOST_SITES[0]
            fx, fy = world_to_screen(site.x, site.z)
            self.assertEqual(game.full_map.travel_target_at(fx, fy), ("outpost", site.site_id, site.name))

            # Clicking a non-travelable fort shows an in-map callout near the click instead of a hidden toast
            fo = game.profile.emergence.frontier_outposts
            blocked_site = next((s for s in OUTPOST_SITES if not fo.can_travel_to(s.site_id)[0]), None)
            if blocked_site is not None:
                bx, by = world_to_screen(blocked_site.x, blocked_site.z)
                prev_toast_until = game.toast_until
                self.assertTrue(game.full_map.handle_click(bx, by))
                self.assertTrue(game.full_map.is_open)
                self.assertTrue(game.full_map._notice_root.enabled)
                self.assertIn(blocked_site.name, game.full_map._notice_text_str)
                self.assertEqual(game.toast_until, prev_toast_until)
                nx, ny = float(game.full_map._notice_root.x), float(game.full_map._notice_root.y)
                lx = bx - float(game.full_map.root.x)
                ly = by - float(game.full_map.root.y)
                self.assertLess(abs(nx - lx), 0.30)
                self.assertLess(abs(ny - ly), 0.20)

            # Clicking in a biome (e.g. Boreal Taiga label) while unlocked does not fast travel
            _lbl, tx, tz = pm.OVERWORLD_LABELS["taiga"]
            sx, sy = world_to_screen(tx, tz)
            game.full_map.toggle_lock()
            self.assertFalse(game.full_map.handle_click(sx, sy))
            self.assertTrue(game.full_map.is_open)
            game.full_map.toggle_lock()

            # Clicking while locked fast-travels to Boreal Taiga and closes the full map
            self.assertEqual(game.full_map.travel_target_at(sx, sy), ("biome", "taiga", FAST_TRAVEL_SPOTS["taiga"].label))
            self.assertTrue(game.full_map.handle_click(sx, sy))
            self.assertFalse(game.full_map.is_open)
            spot = FAST_TRAVEL_SPOTS["taiga"]
            self.assertAlmostEqual(game.player.x, spot.x, delta=1.5)
            self.assertAlmostEqual(game.player.z, spot.z, delta=1.5)
        finally:
            if not game.full_map.locked:
                game.full_map.toggle_lock()
            if game.full_map.is_open:
                game.toggle_full_map()
            game.modals.close_all()


if __name__ == "__main__":
    unittest.main()
