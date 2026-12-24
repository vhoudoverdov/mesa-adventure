"""Season recolouring of the baked overworld (pure NumPy)."""
from __future__ import annotations

import unittest

import numpy as np

from types import SimpleNamespace

from world.season_palette import Foliage, recolour_ground, recolour_props, shelter_for_season

LEAF, PINE, PINE_TOP, LIMB, FLOWER, WALL = (200, 100, 40), (20, 80, 50), (40, 120, 80), (111, 73, 47), (250, 210, 80), (90, 90, 90)
FOLIAGE = Foliage((LEAF,), (PINE, PINE_TOP), (PINE_TOP,), (LIMB,), (FLOWER,))


def _buffer(*colours) -> np.ndarray:
    buf = np.zeros((3 * len(colours), 10), dtype=np.float32)
    for i, rgb in enumerate(colours):
        buf[3 * i : 3 * i + 3, 6:9] = np.array(rgb, dtype=np.float32) / 255.0
    return buf


class TestSeasonPalette(unittest.TestCase):
    def test_spring_only_hides_winter_limbs(self) -> None:
        buf = _buffer(LEAF, LIMB, WALL)
        np.testing.assert_array_equal(recolour_props(buf, "spring", FOLIAGE), buf[[0, 1, 2, 6, 7, 8]])

    def test_winter_drops_leaves_and_flowers_and_keeps_limbs(self) -> None:
        out = recolour_props(_buffer(LEAF, FLOWER, LIMB, PINE_TOP, WALL), "winter", FOLIAGE)
        self.assertEqual(len(out), 9)
        self.assertGreater(float(out[3, 6]), 0.85)  # snowy upper bough

    def test_source_buffer_is_left_alone(self) -> None:
        buf = _buffer(LEAF, PINE)
        before = buf.copy()
        for season in ("summer", "autumn", "winter"):
            recolour_props(buf, season, FOLIAGE)
        np.testing.assert_array_equal(buf, before)

    def test_snow_lands_on_grass_and_wheat_but_not_rock(self) -> None:
        ground = np.array([[72, 184, 108], [196, 184, 86], [224, 134, 78], [114, 132, 160]], dtype=np.float32) / 255.0
        out = recolour_ground(ground, "winter")
        self.assertGreater(float(out[0, 2]), 0.75)  # green turns white
        self.assertTrue(0.55 < float(out[1, 2]) < float(out[0, 2]))  # wheat stays warmer under thinner snow
        np.testing.assert_allclose(out[2:], ground[2:], atol=1e-6)

    def test_butterflies_shelter_for_winter_and_return(self) -> None:
        fly, bear = SimpleNamespace(species_id="butterfly"), SimpleNamespace(species_id="bear")
        roster, sheltered = [fly, bear], []
        for _ in range(2):
            shelter_for_season(roster, sheltered, "winter")
        self.assertEqual((roster, sheltered), ([bear], [fly]))
        shelter_for_season(roster, sheltered, "spring")
        self.assertEqual((roster, sheltered), ([bear, fly], []))


if __name__ == "__main__":
    unittest.main()
