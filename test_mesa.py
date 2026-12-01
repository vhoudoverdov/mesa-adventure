"""Automated tests and headless smoke verification for mesa-adventure."""
from __future__ import annotations

import math
import random
import tempfile
import unittest
from pathlib import Path

import numpy as np

from catalog import CatalogViewer
from fishing import FISH_CATALOG, FishingSession, find_cast_target, fishing_stats_for_level, roll_fish_catch
from main import MesaAdventureGame, build_parser, main
from player import Player
from professions import PlayerProfile, ProfessionProgress
from rasterizer import Rasterizer, compute_atmosphere
from renderer import compose_terminal_frame, solve_quadrant_cells
from save_data import load_profile, save_profile
from world import FAST_TRAVEL_SPOTS, World, biome_weights, dominant_biome


class TestMesaAdventure(unittest.TestCase):
    def setUp(self) -> None:
        self.world = World()

    def test_biome_regions_and_blending(self) -> None:
        self.assertEqual(dominant_biome(0.0, 0.0), "mesa")
        self.assertEqual(dominant_biome(-2.0, -28.0), "valley")
        self.assertEqual(dominant_biome(28.0, -22.0), "alpine")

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

        p.update(0.03, 0.0, 0.0, spot.cam_yaw, False, True, self.world)
        self.assertFalse(p.grounded)
        self.assertGreater(p.y, start_y)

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
                args = build_parser().parse_args(
                    ["--biome", biome, "--camera", cam_mode, "--time", "17.5", "--no-save"]
                )
                game = MesaAdventureGame(args)
                rgb = game.render_rgb(80, 24)
                self.assertEqual(rgb.shape, (48, 160, 3))
                self.assertEqual(rgb.dtype, np.uint8)
                self.assertGreater(game.rasterizer.last_drawn_tris, 0)

    def test_quadrant_solver_and_ansi_composer(self) -> None:
        args = build_parser().parse_args(["--biome", "mesa", "--time", "22.0", "--no-save"])
        game = MesaAdventureGame(args)
        rgb = game.render_rgb(60, 20)
        chars, fg, bg = solve_quadrant_cells(rgb)
        self.assertEqual(chars.shape, (20, 60))
        self.assertEqual(fg.shape, (20, 60, 3))
        self.assertEqual(bg.shape, (20, 60, 3))

        ansi = compose_terminal_frame(rgb, quadrant_mode=True)
        self.assertIn("\x1b[38;2;", ansi)
        self.assertIn("\x1b[48;2;", ansi)

    def test_professions_xp_leveling_and_json_save_roundtrip(self) -> None:
        prof = PlayerProfile()
        fish = prof.get_profession("fishing")
        self.assertEqual(fish.level, 1)
        leveled = fish.add_xp(500)
        self.assertTrue(leveled)
        self.assertGreaterEqual(fish.level, 3)

        rec = prof.get_record("mirage_koi")
        is_new, is_pb = rec.record_catch(64.5, True, "mesa")
        self.assertTrue(is_new)
        self.assertFalse(is_pb)
        self.assertTrue(rec.has_shiny)

        prof.discovered_landmarks.add("arch")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "save.json"
            self.assertTrue(save_profile(prof, p))
            loaded = load_profile(p)
            self.assertEqual(loaded.get_profession("fishing").level, fish.level)
            self.assertEqual(loaded.get_record("mirage_koi").best_cm, 64.5)
            self.assertTrue(loaded.get_record("mirage_koi").has_shiny)
            self.assertIn("arch", loaded.discovered_landmarks)

    def test_fishing_skill_scaling_and_catch_flow(self) -> None:
        s1 = fishing_stats_for_level(1)
        s8 = fishing_stats_for_level(8)
        self.assertLess(s8["wait_mult"], s1["wait_mult"])
        self.assertGreater(s8["window_bonus_s"], s1["window_bonus_s"])
        self.assertGreater(s8["shiny_chance"], s1["shiny_chance"])

        # Zone-specific fish rolls stay within biome
        rng = random.Random(42)
        for biome in ("mesa", "valley", "alpine"):
            sp, sz, _ = roll_fish_catch(biome, "SUNSET", 3, rng=rng)
            self.assertEqual(sp.biome, biome)
            self.assertGreaterEqual(sz, sp.min_cm)
            self.assertLessEqual(sz, sp.max_cm)

        # Full cast -> bite -> catch flow near Mesa river
        spot = FAST_TRAVEL_SPOTS["mesa"]
        target = find_cast_target(spot.x, spot.z, spot.facing_yaw, self.world)
        self.assertIsNotNone(target)

        profile = PlayerProfile()
        session = FishingSession()
        ok, _ = session.try_cast(spot.x, spot.z, spot.facing_yaw, self.world, "SUNSET", profile, rng=rng)
        self.assertTrue(ok)
        self.assertEqual(session.state, FishingSession.WAITING)

        # Fast-forward past wait duration to trigger bite
        bite_msg = session.update(session.wait_duration + 0.1)
        self.assertIsNotNone(bite_msg)
        self.assertEqual(session.state, FishingSession.BITE)

        # Build 3D fishing mesh during bite
        fv, fc, fe = session.build_3d_mesh(spot.x, 0.5, spot.z, 1.2)
        self.assertGreater(len(fv), 20)

        # Reel in fish!
        catch_msg, res = session.attempt_reel(profile)
        self.assertIsNotNone(res)
        self.assertIn("Caught", catch_msg)
        self.assertEqual(session.state, FishingSession.CAUGHT)
        self.assertEqual(profile.get_profession("fishing").total_catches, 1)
        self.assertTrue(profile.get_record(res.species.id).discovered)

    def test_catalog_virtual_taxidermy_renders_all_states(self) -> None:
        profile = PlayerProfile()
        profile.get_record(FISH_CATALOG[0].id).record_catch(24.2, False, "mesa")
        profile.get_record(FISH_CATALOG[3].id).record_catch(76.4, True, "mesa")

        viewer = CatalogViewer()
        rast = Rasterizer()
        for idx in (0, 1, 3):  # normal caught, undiscovered silhouette, shiny caught
            viewer.selected_idx = idx
            rgb = viewer.render_rgb(rast, profile, 80, 24, True, 2.5)
            self.assertEqual(rgb.shape, (48, 160, 3))
            self.assertGreater(rast.last_drawn_tris, 10)
            hud = viewer.format_overlay(profile, 120, 36)
            self.assertIn("FIELD CATALOG", hud)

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
