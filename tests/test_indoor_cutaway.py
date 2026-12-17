"""Indoor cutaway camera: box classification, wall/pillar hiding, widened camera clamp, and tomb scene batching."""
from __future__ import annotations

import unittest

from core.player import CameraRig, indoor_isometric_pose
from world.indoor_cutaway import (
    CUTAWAY_DIST,
    CUTAWAY_FOV,
    WALL_LOW_SCALE,
    classify_box,
    hidden_walls,
    occluding_pillars,
)
from world.tomb_dungeon import TombDungeon, TombRoomWorldData


class CutawayHelpersTest(unittest.TestCase):
    def test_classify_walls_ceiling_pillars_floor(self) -> None:
        hx, hz, cy = 10.0, 8.0, 14.0
        pillars = ((4.0, 3.0),)
        self.assertEqual(classify_box((0, 7, hz + 0.5), (hx * 2 + 1.8, 14.6, 1.0), hx, hz, cy), "N")
        self.assertEqual(classify_box((0, 7, -hz - 0.5), (hx * 2 + 1.8, 14.6, 1.0), hx, hz, cy), "S")
        self.assertEqual(classify_box((hx + 0.5, 7, 0), (1.0, 14.6, hz * 2 + 1.8), hx, hz, cy), "E")
        self.assertEqual(classify_box((-hx - 0.5, 7, 0), (1.0, 14.6, hz * 2 + 1.8), hx, hz, cy), "W")
        self.assertEqual(classify_box((0, cy + 0.45, 0), (hx * 2 + 2, 0.9, hz * 2 + 2), hx, hz, cy), "C")
        self.assertEqual(classify_box((4.0, 6.0, 3.0), (1.0, 11.0, 1.0), hx, hz, cy, pillars), "P0")
        # pillar capital hugging the shaft stays with the pillar, not the ceiling
        self.assertEqual(classify_box((4.0, cy - 0.45, 3.0), (1.6, 0.58, 1.6), hx, hz, cy, pillars), "P0")
        # floor decking and mid-room boxes are always visible
        self.assertIsNone(classify_box((2.1, 0.01, 2.1), (1.98, 0.04, 1.98), hx, hz, cy))
        self.assertIsNone(classify_box((0.0, 1.0, 0.0), (1.0, 1.0, 1.0), hx, hz, cy, pillars))

    def test_hidden_walls_follow_camera_side(self) -> None:
        # yaw 0: camera sits at -z looking +z -> the south wall faces the camera
        self.assertEqual(hidden_walls(0.0), frozenset({"S"}))
        self.assertEqual(hidden_walls(180.0), frozenset({"N"}))
        self.assertEqual(hidden_walls(90.0), frozenset({"W"}))
        self.assertEqual(hidden_walls(-90.0), frozenset({"E"}))
        self.assertEqual(hidden_walls(45.0), frozenset({"S", "W"}))
        for yaw in range(-180, 180, 5):
            self.assertIn(len(hidden_walls(float(yaw))), (1, 2))

    def test_occluding_pillars_only_between_camera_and_player(self) -> None:
        pillars = ((0.0, 5.0), (0.0, -5.0), (6.0, 5.0), (0.0, 12.0))
        got = occluding_pillars((0.0, 0.0), (0.0, 10.0), pillars)
        self.assertEqual(got, frozenset({0}))  # (0,-5) is behind camera, (0,12) beyond player, (6,5) off to the side


class CutawayCameraTest(unittest.TestCase):
    def test_world_exposes_wider_camera_box_but_keeps_tight_framing_box(self) -> None:
        rw = TombRoomWorldData(TombDungeon.generate(num_rooms=25, seed=11).get_room(0))
        self.assertTrue(rw.camera_cutaway)
        t, w = rw.camera_bounds, rw.camera_cutaway_bounds
        self.assertLess(w[0], t[0])
        self.assertGreater(w[1], t[1])
        self.assertLess(w[2], t[2])
        self.assertGreater(w[3], t[3])
        self.assertEqual(w[4], t[4])

    def test_cutaway_pose_sits_farther_out_and_stays_inside_wide_box(self) -> None:
        rw = TombRoomWorldData(TombDungeon.generate(num_rooms=25, seed=11).get_room(0))
        tight = indoor_isometric_pose((0.0, 0.0, 0.0), 30.0, 34.0, 1.0, rw.camera_bounds)[0]
        wide, look_p, _ = indoor_isometric_pose(
            (0.0, 0.0, 0.0), 30.0, 34.0, 1.0, rw.camera_cutaway_bounds, base_dist=CUTAWAY_DIST
        )
        d_tight = (tight[0] ** 2 + tight[2] ** 2) ** 0.5
        d_wide = (wide[0] ** 2 + wide[2] ** 2) ** 0.5
        self.assertGreaterEqual(d_wide, d_tight)
        mnx, mxx, mnz, mxz, my = rw.camera_cutaway_bounds
        self.assertTrue(mnx <= wide[0] <= mxx and mnz <= wide[2] <= mxz and wide[1] <= my)
        self.assertGreater(look_p, 5.0)
        self.assertLess(look_p, 70.0)
        self.assertLess(CUTAWAY_FOV, CameraRig.ISO_FOV)


class TombSceneCutawayTest(unittest.TestCase):
    def test_scene_builds_shell_batches_and_toggles_visibility(self) -> None:
        from world.tomb_scene import TombScene

        scene = TombScene(TombDungeon.generate(num_rooms=25, seed=11), load_initial=True)
        try:
            self.assertIn("C", scene._shells)
            self.assertTrue(any(k in scene._shells for k in ("N", "S", "E", "W")))
            # Entity.hide() is inert without a running Ursina app, so assert the scene's hidden set
            # (real visibility is exercised by the offscreen smoke test).
            scene.update_cutaway(0.0, None, None)
            self.assertEqual(scene._cutaway_hidden, frozenset({"C", "S"}))
            # camera-facing wall is lowered to a rim (not hidden) so doorway gaps stay visible
            scene.update_cutaway(0.0, None, None, dt=10.0)
            self.assertAlmostEqual(scene._wall_scale.get("S", 1.0), WALL_LOW_SCALE, places=2)
            self.assertEqual(scene._wall_scale.get("N", 1.0), 1.0)
            scene.update_cutaway(180.0, None, None, dt=10.0)
            self.assertEqual(scene._cutaway_hidden, frozenset({"C", "N"}))
            self.assertAlmostEqual(scene._wall_scale.get("N", 1.0), WALL_LOW_SCALE, places=2)
            self.assertAlmostEqual(scene._wall_scale.get("S", 1.0), 1.0, places=2)
            pillars = scene.active_spec.pillar_coords
            if pillars:
                px, pz = pillars[0]
                scene.update_cutaway(0.0, (px, pz - 6.0), (px, pz + 6.0))
                self.assertIn("P0", scene._cutaway_hidden)
        finally:
            scene.destroy()


if __name__ == "__main__":
    unittest.main()
