"""Season recolouring of the baked overworld (pure NumPy)."""
from __future__ import annotations

import unittest

import numpy as np

from types import SimpleNamespace

from world.season_palette import (
    SNOW_CATCH_ALPHA,
    Foliage,
    ground_snow,
    recolour_ground,
    recolour_props,
    seasonless_weight,
    shelter_for_season,
)

LEAF, PINE, PINE_TOP, LIMB, FLOWER, WALL = (200, 100, 40), (20, 80, 50), (40, 120, 80), (111, 73, 47), (250, 210, 80), (90, 90, 90)
FOLIAGE = Foliage((LEAF,), (PINE, PINE_TOP), (PINE_TOP,), (LIMB,), (FLOWER,))


def _buffer(*colours) -> np.ndarray:
    buf = np.zeros((3 * len(colours), 10), dtype=np.float32)
    for i, rgb in enumerate(colours):
        buf[3 * i : 3 * i + 3, 6:9] = np.array(rgb, dtype=np.float32) / 255.0
    return buf


class TestSeasonPalette(unittest.TestCase):
    def test_spring_hides_winter_limbs_and_blossoms(self) -> None:
        out = recolour_props(_buffer(LEAF, LIMB, WALL), "spring", FOLIAGE)
        self.assertEqual(len(out), 6)
        self.assertFalse(np.allclose(out[0, 6:9], np.array(LEAF) / 255.0))
        np.testing.assert_allclose(out[3, 6:9], np.array(WALL) / 255.0, atol=1e-6)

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

    def test_winter_drifts_need_mesa_or_mountain(self) -> None:
        here, none = np.array([0.0, 1.0]), np.zeros(2)
        light, heavy = ground_snow("winter", here, none), ground_snow("winter", none, here)
        self.assertEqual((float(light[0]), float(heavy[0])), (0.0, 0.0))
        self.assertGreater(float(heavy[1]), float(light[1]))
        for season in ("spring", "summer", "autumn"):
            self.assertFalse(ground_snow(season, here, here).any())

    def test_held_ground_never_turns(self) -> None:
        moss = np.array([[58, 116, 76]], dtype=np.float32) / 255.0
        for season in ("autumn", "winter"):
            np.testing.assert_allclose(recolour_ground(moss, season, seasonless_weight(np.ones(1), np.zeros(1))), moss, atol=1e-6)

    def test_winter_snow_settles_on_tagged_tops_only(self) -> None:
        buf = np.repeat(_buffer(WALL), 200, axis=0)
        buf[:, 0] = np.repeat(np.linspace(0.0, 40.0, 200), 3)
        buf[:, 4], buf[:, 9] = 1.0, SNOW_CATCH_ALPHA / 255.0
        side, plain = buf.copy(), buf.copy()
        side[:, 4], plain[:, 9] = 0.0, 1.0
        self.assertGreater(float(recolour_props(buf, "winter", FOLIAGE)[:, 6].max()), 0.8)
        for untouched in (side, plain):
            np.testing.assert_array_equal(recolour_props(untouched, "winter", FOLIAGE), untouched)
        np.testing.assert_array_equal(recolour_props(buf, "autumn", FOLIAGE), buf)

    def test_woodland_turns_in_autumn_and_flowers_thin_whole(self) -> None:
        foliage = FOLIAGE._replace(woodland=(PINE,))
        out = recolour_props(_buffer(PINE), "autumn", foliage)
        self.assertGreater(float(out[0, 6]), float(out[0, 7]))
        flowers = np.repeat(_buffer(FLOWER), 12 * 60, axis=0)
        flowers[:, 0] = np.repeat(np.linspace(-30.0, 30.0, 60), 36)
        left = len(recolour_props(flowers, "autumn", foliage))
        self.assertEqual(left % 36, 0)
        self.assertTrue(0 < left < len(flowers) // 2)

    def test_cactus_snow_shows_only_in_winter(self) -> None:
        from world.overworld_scene import _CACTUS_SNOW, _SEASON_FOLIAGE

        buf = _buffer(_CACTUS_SNOW, WALL)
        self.assertEqual(len(recolour_props(buf, "winter", _SEASON_FOLIAGE)), 6)
        for season in ("spring", "summer", "autumn"):
            self.assertEqual(len(recolour_props(buf, season, _SEASON_FOLIAGE)), 3)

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
