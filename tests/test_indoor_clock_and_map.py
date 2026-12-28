"""Tests for indoor overworld-map coordinate resolution and indoor clock phase styling."""
from __future__ import annotations

import unittest

from core.zone_manager import ZoneSpec, resolve_overworld_map_coords


class TestResolveOverworldMapCoords(unittest.TestCase):
    def test_overworld_returns_live_player_pose(self) -> None:
        spec = ZoneSpec("overworld", data=None, is_safe_zone=False)
        x, y, z, facing, label = resolve_overworld_map_coords(
            "overworld", spec, 12.5, 4.0, -33.2, 135.0, terrain_height_fn=lambda _x, _z: 99.0
        )
        self.assertEqual((x, y, z, facing, label), (12.5, 4.0, -33.2, 135.0, None))

    def test_interior_resolves_to_exit_coords_and_display_name(self) -> None:
        spec = ZoneSpec(
            "temple",
            data=None,
            exit_pos_fn=lambda: (42.0, -18.5, 180.0),
            display_name="Crownwatch Temple",
        )
        x, y, z, facing, label = resolve_overworld_map_coords(
            "temple", spec, 0.2, 0.0, 1.5, 10.0, terrain_height_fn=lambda ox, oz: ox * 0.1 + abs(oz) * 0.1
        )
        self.assertAlmostEqual(x, 42.0)
        self.assertAlmostEqual(y, 6.05)
        self.assertAlmostEqual(z, -18.5)
        self.assertAlmostEqual(facing, 180.0)
        self.assertEqual(label, "Crownwatch Temple")

    def test_interior_without_display_name_title_cases_zone_id(self) -> None:
        spec = ZoneSpec(
            "bell_shrine",
            data=None,
            exit_pos_fn=lambda: (-60.0, 75.0, 90.0),
        )
        x, y, z, facing, label = resolve_overworld_map_coords(
            "bell_shrine", spec, 0.0, 0.0, 0.0, 0.0
        )
        self.assertEqual((x, y, z, facing, label), (-60.0, 0.0, 75.0, 90.0, "Bell Shrine"))

    def test_zone_without_exit_fn_falls_back_to_player(self) -> None:
        spec = ZoneSpec("tomb", data=None, is_safe_zone=False)
        res = resolve_overworld_map_coords("tomb", spec, 3.0, 1.0, 4.0, 45.0)
        self.assertEqual(res, (3.0, 1.0, 4.0, 45.0, None))


class TestIndoorClockPhaseStyle(unittest.TestCase):
    def test_phase_labels_and_blood_moon_override(self) -> None:
        from ui.map_ui import indoor_clock_phase_style

        self.assertEqual(indoor_clock_phase_style("DAWN")[0], "Dawn")
        self.assertEqual(indoor_clock_phase_style("DAY")[0], "Day")
        self.assertEqual(indoor_clock_phase_style("SUNSET")[0], "Dusk")
        self.assertEqual(indoor_clock_phase_style("NIGHT")[0], "Night")

        bm_lbl, bm_rgb = indoor_clock_phase_style("NIGHT", blood_moon=True)
        self.assertEqual(bm_lbl, "Night · Blood Moon")
        self.assertGreater(bm_rgb[0], bm_rgb[1])
        self.assertGreater(bm_rgb[0], bm_rgb[2])


if __name__ == "__main__":
    unittest.main()
