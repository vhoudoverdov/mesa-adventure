"""Clear ground for the outdoor Bestiary Cards table (`core/card_table_spot.py`)."""
from __future__ import annotations

import math
import unittest

from core.card_table_spot import find_card_table_spot
from world.overworld_data import CROWNWATCH_CENTER, WorldData


def _overlaps(world: WorldData, tx: float, tz: float) -> bool:
    """Any collider reaching into the table-and-benches rectangle, sampled on a fine grid."""
    return any(
        not world.is_clear(tx + ix * 0.1, tz + iz * 0.1, 0.01) for ix in range(-8, 9) for iz in range(-14, 15)
    )


class TestCardTableSpot(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.world = WorldData()

    def test_open_ground_keeps_the_wanted_spot(self) -> None:
        x, z = next(
            (float(x), float(z)) for x in range(-60, 60, 5) for z in range(-60, 60, 5)
            if find_card_table_spot(self.world, x, z - 1.15, x, z) == (x, z)
        )
        self.assertFalse(_overlaps(self.world, x, z))

    def test_table_beside_every_town_house_is_clear_and_on_the_players_side(self) -> None:
        w = self.world
        cx, cz = CROWNWATCH_CENTER
        houses = [b for b in w.box_colliders if math.hypot(b.x - cx, b.z - cz) < 20.0 and min(b.half_x, b.half_z) > 2]
        self.assertGreaterEqual(len(houses), 5)
        found = tried = 0
        for box in houses:
            for k in range(16):
                a = k * math.tau / 16
                px, pz = w.resolve_collisions(box.x + math.sin(a) * 3.2, box.z + math.cos(a) * 3.2)
                if not w.is_clear(px, pz, 0.3):
                    continue
                tried += 1
                spot = find_card_table_spot(w, px, pz, px, pz + 1.15)
                if spot is None:
                    continue
                found += 1
                self.assertFalse(_overlaps(w, *spot), (px, pz, spot))
                for i in range(21):
                    t = i / 20
                    self.assertTrue(w.is_clear(px + (spot[0] - px) * t, pz + (spot[1] - pz) * t, 0.1))
        self.assertGreater(tried, 40)
        self.assertGreater(found / tried, 0.9)

    def test_walled_in_player_gets_no_table(self) -> None:
        w = self.world
        x, z = -30.0, 0.0
        walls = [w.add_box_collider(x + dx, z + dz, hx, hz) for dx, dz, hx, hz in (
            (1.0, 0.0, 0.1, 1.1), (-1.0, 0.0, 0.1, 1.1), (0.0, 1.0, 1.1, 0.1), (0.0, -1.0, 1.1, 0.1),
        )]
        try:
            self.assertIsNone(find_card_table_spot(w, x, z, x, z + 1.15))
        finally:
            for b in walls:
                w.remove_box_collider(b)


if __name__ == "__main__":
    unittest.main()
