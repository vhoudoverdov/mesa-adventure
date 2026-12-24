"""Rounded Mushroom Hollow geometry (pure maths, no window)."""
from __future__ import annotations

import unittest

from world.mushroom_props import CAP_PROFILES, GIANT_SHAPES, giant_shape, has_young, revolve


class TestMushroomGeometry(unittest.TestCase):
    def test_cap_faces_point_outward(self) -> None:
        for kind, profile in CAP_PROFILES.items():
            verts, normals = revolve(profile, 11)
            self.assertEqual(len(verts), len(normals))
            for i in range(0, len(verts), 3):
                centre = (verts[i] + verts[i + 1] + verts[i + 2]) / 3.0
                self.assertGreater(normals[i].x * centre.x + normals[i].z * centre.z + normals[i].y, 0.0, kind)

    def test_collapsed_apex_triangles_are_dropped(self) -> None:
        verts, _ = revolve(CAP_PROFILES["dome"], 6)
        self.assertEqual(len(verts) // 3, 3 * 12 + 6)

    def test_every_shape_is_used_and_young_grow_on_some_giants(self) -> None:
        self.assertEqual({giant_shape(k) for k in range(8)}, set(GIANT_SHAPES))
        young = sum(has_young(k) for k in range(58))
        self.assertTrue(10 < young < 24)


if __name__ == "__main__":
    unittest.main()
