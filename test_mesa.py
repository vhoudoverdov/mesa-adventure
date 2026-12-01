"""Automated tests and headless smoke verification for mesa-adventure."""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from main import MesaAdventureGame, build_parser, main
from player import Camera, Player
from rasterizer import Rasterizer, compute_atmosphere
from renderer import compose_terminal_frame, save_png, solve_quadrant_cells
from world import FAST_TRAVEL_SPOTS, World, biome_weights, dominant_biome


class TestMesaAdventure(unittest.TestCase):
    def setUp(self) -> None:
        self.world = World()

    def test_biome_regions_and_blending(self) -> None:
        self.assertEqual(dominant_biome(0.0, 0.0), "mesa")
        self.assertEqual(dominant_biome(-2.0, -28.0), "valley")
        self.assertEqual(dominant_biome(28.0, -22.0), "alpine")

        # Weights sum to 1 everywhere
        for x, z in [(0.0, 0.0), (12.0, -14.0), (-5.0, -25.0), (26.0, -20.0)]:
            wm, wv, wa = biome_weights(x, z)
            self.assertAlmostEqual(float(wm + wv + wa), 1.0, places=5)

    def test_bridge_decks_support_player_above_water(self) -> None:
        self.assertGreaterEqual(len(self.world.bridges), 3)
        for br in self.world.bridges:
            gy, in_water = self.world.sample_ground(br.cx, br.cz)
            self.assertFalse(in_water, f"Bridge at ({br.cx}, {br.cz}) should keep player dry")
            self.assertGreater(gy, -0.8)

    def test_player_walk_jump_and_landing(self) -> None:
        p = Player("mesa")
        spot = FAST_TRAVEL_SPOTS["mesa"]
        p.teleport(spot.x, spot.z, spot.facing_yaw, self.world)
        start_y = p.y
        self.assertTrue(p.grounded)

        # Jump upward
        p.update(0.03, 0.0, 0.0, spot.cam_yaw, False, True, self.world)
        self.assertFalse(p.grounded)
        self.assertGreater(p.y, start_y)

        # Simulate gravity until landing
        for _ in range(80):
            p.update(0.02, 1.0, 0.0, spot.cam_yaw, False, False, self.world)
        self.assertTrue(p.grounded)
        self.assertGreater(math.hypot(p.x - spot.x, p.z - spot.z), 0.5)

    def test_day_night_atmosphere_extremes(self) -> None:
        night = compute_atmosphere(22.5)
        noon = compute_atmosphere(12.0)
        sunset = compute_atmosphere(17.5)
        self.assertGreater(night.star_alpha, 0.8)
        self.assertEqual(noon.star_alpha, 0.0)
        self.assertEqual(sunset.phase_name, "SUNSET")
        self.assertGreater(night.night_amount, noon.night_amount)

    def test_rasterizer_all_cameras_and_biomes(self) -> None:
        for biome in ("mesa", "valley", "alpine"):
            for cam_mode in ("third_person", "first_person", "isometric"):
                args = build_parser().parse_args(["--biome", biome, "--camera", cam_mode, "--time", "17.5"])
                game = MesaAdventureGame(args)
                rgb = game.render_rgb(80, 24)
                self.assertEqual(rgb.shape, (48, 160, 3))
                self.assertEqual(rgb.dtype, np.uint8)
                self.assertGreater(game.rasterizer.last_drawn_tris, 0)

    def test_quadrant_solver_and_ansi_composer(self) -> None:
        args = build_parser().parse_args(["--biome", "mesa", "--time", "22.0"])
        game = MesaAdventureGame(args)
        rgb = game.render_rgb(60, 20)
        chars, fg, bg = solve_quadrant_cells(rgb)
        self.assertEqual(chars.shape, (20, 60))
        self.assertEqual(fg.shape, (20, 60, 3))
        self.assertEqual(bg.shape, (20, 60, 3))

        ansi = compose_terminal_frame(rgb, quadrant_mode=True)
        self.assertIn("\x1b[38;2;", ansi)
        self.assertIn("\x1b[48;2;", ansi)

    def test_headless_png_snapshot_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "test_snap.png"
            rc = main(["--headless", "--snapshot", str(out_png), "--cols", "80", "--rows", "24"])
            self.assertEqual(rc, 0)
            self.assertTrue(out_png.exists())
            data = out_png.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(data), 1000)


if __name__ == "__main__":
    unittest.main()
