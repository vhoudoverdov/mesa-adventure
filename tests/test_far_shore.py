"""The Far Shore: the lost chart that gates the voyage, old-save delivery, and the region's separation."""
from __future__ import annotations

import unittest

from core import far_shore
from core.far_shore import FarShoreState
from core.inventory import Inventory
from world import farshore_data as farshore
from world.overworld_data import START_SPOTS, VOYAGE_SPOTS, WorldData, sample_water_level


def _fill(inventory: Inventory) -> None:
    for bag in inventory.bags:
        for idx in range(len(bag.slots)):
            if bag.slots[idx] is None:
                bag.slots[idx] = _Filler()


class _Filler:
    item_id = "filler"
    stackable = False
    equipped = False


class TestSeaChart(unittest.TestCase):
    def test_old_save_is_owed_the_chart_and_receives_it_once(self) -> None:
        state, inv = FarShoreState.from_save(None), Inventory()
        self.assertTrue(state.chart_owed)
        self.assertTrue(far_shore.deliver_chart(state, inv))
        self.assertTrue(far_shore.has_chart(inv))
        self.assertFalse(far_shore.deliver_chart(state, inv))
        self.assertFalse(far_shore.award_chart(state, inv))

    def test_full_pack_keeps_the_chart_owed_across_a_reload(self) -> None:
        state, inv = FarShoreState(chart_owed=True), Inventory()
        _fill(inv)
        self.assertFalse(far_shore.deliver_chart(state, inv))
        self.assertTrue(FarShoreState.from_save(state.to_dict()).chart_owed)

    def test_new_player_earns_it_then_orlan_takes_it(self) -> None:
        state, inv = FarShoreState(), Inventory()
        self.assertFalse(far_shore.hand_over_chart(state, inv))
        self.assertTrue(far_shore.award_chart(state, inv))
        self.assertTrue(far_shore.hand_over_chart(state, inv))
        self.assertTrue(state.unlocked)
        self.assertFalse(far_shore.has_chart(inv))
        self.assertFalse(far_shore.award_chart(state, inv))


class TestFarRegion(unittest.TestCase):
    def test_landing_is_dry_and_sea_lies_south(self) -> None:
        world = WorldData(seed=7)
        spot = VOYAGE_SPOTS["farshore"]
        self.assertTrue(farshore.is_far(spot.x))
        self.assertEqual(START_SPOTS["farshore"], spot)
        ground = world.sample_ground(spot.x, spot.z)[0]
        self.assertGreater(ground, sample_water_level(spot.x, spot.z))
        self.assertEqual(world.resolve_collisions(spot.x, spot.z), (spot.x, spot.z))

    def test_three_dragons_stand_in_the_savannah(self) -> None:
        dragons = [m for m in WorldData(seed=7).monsters if m.species_id == "green_dragon"]
        self.assertEqual(len(dragons), 3)
        for m in dragons:
            self.assertEqual(farshore.biome_at(m.x, m.z), "savannah")
            self.assertGreaterEqual(m.level, 60)


if __name__ == "__main__":
    unittest.main()
