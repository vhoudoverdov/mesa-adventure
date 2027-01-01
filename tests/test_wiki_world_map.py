"""Wiki World Atlas: the committed picture and hotspots cover every biome and match the live world."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tools.render_world_map import OUT_H, OUT_W, regions
from wiki.export import _BIOME_META

WIKI = Path(__file__).resolve().parents[1] / "wiki"


class TestWikiWorldMap(unittest.TestCase):
    def setUp(self) -> None:
        text = (WIKI / "world-map-regions.js").read_text(encoding="utf-8")
        self.data = json.loads(text.split("export const WORLD_MAP = ", 1)[1].rstrip().rstrip(";"))

    def test_committed_regions_are_clickable_for_every_biome(self) -> None:
        self.assertEqual((self.data["width"], self.data["height"]), (OUT_W, OUT_H))
        self.assertEqual(set(self.data["regions"]), set(_BIOME_META))
        for biome, region in self.data["regions"].items():
            self.assertTrue(region["path"].startswith("M"), biome)
            self.assertTrue(0 < region["x"] - region["w"] / 2 and region["x"] + region["w"] / 2 < 100, biome)
            self.assertTrue(0 < region["y"] - region["h"] / 2 and region["y"] + region["h"] / 2 < 100, biome)

    def test_committed_map_is_up_to_date(self) -> None:
        """If this fails, run tools/render_world_map.py: a biome, name or coast has moved."""
        fresh = regions()
        for biome, region in self.data["regions"].items():
            self.assertEqual({k: region[k] for k in "xywh"}, {k: fresh[biome][k] for k in "xywh"}, biome)
            # Outlines may differ by a cell or so between numpy and Pillow versions
            old, new = len(region["path"]), len(fresh[biome]["path"])
            self.assertLess(abs(old - new), 0.1 * max(old, new) + 60, biome)

    def test_page_uses_the_committed_picture(self) -> None:
        self.assertTrue((WIKI / "world-map.webp").exists())
        self.assertIn("world-map.webp", (WIKI / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
