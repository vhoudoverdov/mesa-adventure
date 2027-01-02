"""Tests for the unmarked Taiga <-> Hollow transitional sub-biome (`world/transitional_props.py`)."""
from __future__ import annotations

import math
import unittest
from unittest.mock import patch

from core.frontier_outposts_site import in_outpost_clearing
from core.pond_site import in_clearing as in_pond_clearing
from world import overworld_data as ow
from world import overworld_scene as ow_scene
from world import transitional_props as tp
from world.garden_fence import in_clearing as in_garden_clearing


class _DummyEntity:
    def __init__(self, **kw):
        self.kw = kw


class _FakeScene:
    def __init__(self, data: ow.WorldData):
        self.data = data
        self.boxes = 0
        self.pines = 0
        self.giants = 0
        self.smalls = 0

    def _static_parent(self, x: float, z: float, emissive: bool = False, ground: bool = False):
        return _DummyEntity(x=x, z=z, emissive=emissive)

    def _box(self, *args, **kwargs):
        self.boxes += 1
        return _DummyEntity()

    def _add_pine(self, tx: float, tz: float, sc: float = 1.0, **kwargs):
        self.pines += 1
        self.data.add_collider(tx, tz, 0.36 * sc)


class TransitionalSubBiomesTests(unittest.TestCase):
    def test_transitional_props_in_prop_cache_sources(self) -> None:
        self.assertIn("transitional_props.py", ow_scene._PROP_CACHE_SOURCES)

    def test_taiga_hollow_glade_populates_safely(self) -> None:
        wd = ow.WorldData()
        cols_before = len(wd.colliders)
        sc = _FakeScene(wd)
        with (
            patch.object(tp, "Entity", _DummyEntity),
            patch.object(tp, "emit_giant_toadstool", lambda *a, **k: setattr(sc, "giants", sc.giants + 1)),
            patch.object(tp, "emit_small_mushroom", lambda *a, **k: setattr(sc, "smalls", sc.smalls + 1)),
        ):
            tp.populate_transitional_sub_biomes(sc)

        added = wd.colliders[cols_before:]
        self.assertGreaterEqual(len(added), 45)
        self.assertGreater(sc.pines, 10)
        self.assertGreater(sc.smalls, 50)

        # Every added collider stays within the Taiga <-> Hollow belt and outside the (60, -39) clearing
        for c in added:
            self.assertTrue(52.0 <= c.x <= 200.0 and -58.0 <= c.z <= -2.0, f"collider outside glade: ({c.x}, {c.z})")
            self.assertGreaterEqual(math.hypot(c.x - 60.0, c.z + 39.0), 7.0, f"tree/prop left near (60, -39): ({c.x}, {c.z})")
            self.assertFalse(in_outpost_clearing(c.x, c.z), f"collider in outpost clearing at ({c.x}, {c.z})")
            self.assertFalse(in_garden_clearing(c.x, c.z), f"collider in garden clearing at ({c.x}, {c.z})")
            self.assertFalse(in_pond_clearing(c.x, c.z), f"collider in pond clearing at ({c.x}, {c.z})")
            for spot in ow.FAST_TRAVEL_SPOTS.values():
                self.assertGreater(math.hypot(c.x - spot.x, c.z - spot.z), 4.5)
            self.assertGreater(
                ow.sample_terrain_height(c.x, c.z),
                ow.sample_water_level(c.x, c.z) + 0.05,
            )


if __name__ == "__main__":
    unittest.main()
