"""Wiki World Atlas: the committed voxel map covers every biome and matches its renderer."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tools.render_world_map import BIOME_CENTERS, ELEVATION, GROUND, LANDMARKS, OUT_H, OUT_W
from wiki.export import _BIOME_META

WIKI = Path(__file__).resolve().parents[1] / "wiki"


class TestWikiWorldMap(unittest.TestCase):
    def test_renderer_covers_every_biome(self):
        for table in (BIOME_CENTERS, GROUND, ELEVATION, LANDMARKS):
            self.assertEqual(set(table), set(_BIOME_META))

    def test_committed_regions_are_clickable_for_every_biome(self):
        text = (WIKI / "world-map-regions.js").read_text(encoding="utf-8")
        data = json.loads(text.split("export const WORLD_MAP = ", 1)[1].rstrip().rstrip(";"))
        self.assertEqual((data["width"], data["height"]), (OUT_W, OUT_H))
        self.assertEqual(set(data["regions"]), set(_BIOME_META))
        for biome, region in data["regions"].items():
            self.assertTrue(region["path"].startswith("M"), biome)
            self.assertTrue(0 < region["x"] < 100 and 0 < region["y"] < 100, biome)


if __name__ == "__main__":
    unittest.main()
