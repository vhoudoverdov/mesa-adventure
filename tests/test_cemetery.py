"""Gallowmere Cemetery: dry level plot, walkable through its gate, and three exiled necromancers."""
from __future__ import annotations

import unittest

from core.interactions import resolve_contextual_interaction
from world.cemetery_data import (
    CEMETERY_CENTER,
    CEMETERY_GROUND_Y,
    DEAD_GROVE,
    FENCE_HALF_X,
    FENCE_HALF_Z,
    GRAVES,
)
from world.overworld_data import WorldData, sample_terrain_height, sample_water_level


class TestGallowmereCemetery(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.world = WorldData()
        cls.npcs = [n for n in cls.world.overworld_npcs if n.role == "necromancer"]

    def _blocked(self, x: float, z: float) -> bool:
        return any(b.push_out(x, z, 0.05) != (x, z) for b in self.world.box_colliders) or any(
            (x - c.x) ** 2 + (z - c.z) ** 2 < c.radius ** 2 for c in self.world.colliders
        )

    def test_plot_is_level_and_above_water(self) -> None:
        cx, cz = CEMETERY_CENTER
        for dx in (-FENCE_HALF_X, -4.0, 0.0, 4.0, FENCE_HALF_X):
            for dz in (-FENCE_HALF_Z, 0.0, FENCE_HALF_Z):
                y = float(sample_terrain_height(cx + dx, cz + dz))
                self.assertAlmostEqual(y, CEMETERY_GROUND_Y, places=2)
                self.assertGreater(y, float(sample_water_level(cx + dx, cz + dz)) + 0.5)

    def test_gate_path_is_open_and_fence_is_solid(self) -> None:
        cx, cz = CEMETERY_CENTER
        x = FENCE_HALF_X + 1.5
        while x > -4.4:  # gate to mausoleum steps
            self.assertFalse(self._blocked(cx + x, cz), x)
            x -= 0.2
        for lx, lz in ((-FENCE_HALF_X, 3.0), (4.0, -FENCE_HALF_Z), (4.0, FENCE_HALF_Z), (FENCE_HALF_X, 4.0)):
            self.assertTrue(self._blocked(cx + lx, cz + lz), (lx, lz))

    def test_gate_closes_the_gateway_and_reopens(self) -> None:
        cx, cz = CEMETERY_CENTER
        gate = (cx + FENCE_HALF_X, cz)

        def interaction():
            return resolve_contextual_interaction(
                zone="overworld", px=gate[0] + 1.0, py=0.0, pz=gate[1], facing_deg=270.0, world_data=self.world,
            )

        boxes = len(self.world.box_colliders)
        self.assertEqual((interaction().kind, interaction().label), ("cemetery_gate", "[F] Close the Cemetery Gate"))
        try:
            self.world.set_cemetery_gate(False)
            for dz in (-1.2, -0.5, 0.0, 0.5, 1.2):
                self.assertTrue(self._blocked(gate[0], gate[1] + dz), dz)
                self.assertNotEqual(self.world.resolve_collisions(gate[0], gate[1] + dz), (gate[0], gate[1] + dz))
            self.assertIn("Open", interaction().label)
        finally:
            self.world.set_cemetery_gate(True)
        self.assertFalse(self._blocked(*gate))
        self.assertEqual(self.world.resolve_collisions(*gate), gate)
        self.assertEqual(len(self.world.box_colliders), boxes)

    def test_dead_grove_rings_the_fence_and_leaves_the_gate_approach_clear(self) -> None:
        for lx, lz, _size in DEAD_GROVE:
            self.assertTrue(abs(lx) > FENCE_HALF_X + 1.0 or abs(lz) > FENCE_HALF_Z + 1.0, (lx, lz))
            self.assertFalse(lx > FENCE_HALF_X and abs(lz) < 3.0, (lx, lz))

    def test_landmark_and_varied_headstones(self) -> None:
        self.assertIn("fen_cemetery", {lm.id for lm in self.world.landmarks})
        self.assertGreaterEqual(len({kind for _, _, kind in GRAVES}), 6)

    def test_necromancers_stand_inside_and_are_not_merchants(self) -> None:
        cx, cz = CEMETERY_CENTER
        self.assertEqual(len(self.npcs), 3)
        for npc in self.npcs:
            self.assertLess(abs(npc.x - cx), FENCE_HALF_X)
            self.assertLess(abs(npc.z - cz), FENCE_HALF_Z)
            self.assertEqual(npc.shop_id, "")
            self.assertGreaterEqual(len(npc.dialogue_lines), 4)
            self.assertIs(self.world.find_nearby_overworld_npc(npc.x, npc.z), npc)


if __name__ == "__main__":
    unittest.main()
