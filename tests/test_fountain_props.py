"""Reusable fountain prop: static masonry clearance + animated water rig."""
from __future__ import annotations

import unittest

from world.fountain_props import FountainWater, animate_fountain_water, emit_fountain_stone


def _collect(tiers: int):
    boxes = []

    def box(pos, scl, rgb, rot_y=0.0):
        boxes.append((pos, scl, rgb, rot_y))

    emit_fountain_stone(box, 10.0, 2.0, -5.0, scale=1.0, tiers=tiers)
    return boxes


class TestFountainProps(unittest.TestCase):
    def test_static_masonry_has_no_coplanar_distinct_color_faces(self) -> None:
        for tiers in (1, 2):
            boxes = [b for b in _collect(tiers) if not b[3]]
            ext = [
                (
                    tuple(p[i] - s[i] / 2 for i in range(3)),
                    tuple(p[i] + s[i] / 2 for i in range(3)),
                    rgb,
                )
                for p, s, rgb, _ in boxes
            ]
            for i, (a0, a1, ca) in enumerate(ext):
                for b0, b1, cb in ext[i + 1 :]:
                    if ca == cb:
                        continue
                    for ax in range(3):
                        o1, o2 = (ax + 1) % 3, (ax + 2) % 3
                        if all(min(a1[o], b1[o]) - max(a0[o], b0[o]) > 0.004 for o in (o1, o2)):
                            for fa, fb in ((a0[ax], b0[ax]), (a1[ax], b1[ax])):
                                self.assertGreaterEqual(abs(fa - fb), 0.006, (tiers, a0, a1, b0, b1))

    def test_two_tier_is_taller_and_richer_than_one_tier(self) -> None:
        one, two = _collect(1), _collect(2)
        self.assertGreater(len(two), len(one))
        self.assertGreater(max(p[1] + s[1] / 2 for p, s, *_ in two), max(p[1] + s[1] / 2 for p, s, *_ in one))

    def test_water_animation_moves_and_stays_in_bounds(self) -> None:
        from ursina import Entity
        from world.fountain_props import spawn_fountain_water

        for tiers in (1, 2):
            fw = spawn_fountain_water(Entity(), 0.0, 0.0, 0.0, tiers=tiers)
            self.assertIsInstance(fw, FountainWater)
            self.assertEqual(len(fw.droplets), 8)
            self.assertEqual(bool(fw.sheets), tiers == 2)
            animate_fountain_water(fw, 0.0)
            before = [tuple(e.position) for e, *_ in fw.droplets]
            animate_fountain_water(fw, 0.37)
            after = [tuple(e.position) for e, *_ in fw.droplets]
            self.assertNotEqual(before, after)
            for e, *_ in fw.droplets:
                self.assertLessEqual(abs(e.x), 1.0)
                self.assertLessEqual(abs(e.z), 1.0)
                self.assertGreater(e.y, 0.5)


if __name__ == "__main__":
    unittest.main()
