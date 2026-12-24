"""Unit tests for Pinecrest Inn Passive Refining Stations."""
from __future__ import annotations

import unittest

from assets.items import make_inventory_item
from assets.items.cooking_items import add_ingredient_to_inventory
from assets.items.forgecraft_items import add_mineral_to_inventory
from assets.professions.herbalism import HERB_CATALOG
from assets.professions.mining import MINERAL_CATALOG
from core.currency import Currency
from core.emergence import EmergenceManager
from core.inventory import Inventory


class TestInnStations(unittest.TestCase):
    def test_unlock_and_refine_all_stations(self) -> None:
        em = EmergenceManager(seed=77)
        pack = Inventory()
        stash = Inventory()
        cur = Currency(20000)

        # Gather unlock inputs into pack
        add_ingredient_to_inventory(pack, HERB_CATALOG[0].id, 10)
        add_mineral_to_inventory(pack, MINERAL_CATALOG[0].id, 5)

        for sid in ("aging_cask", "smelting_crucible"):
            ok, msg = em.inn_stations.unlock_station(sid, pack, cur)
            self.assertTrue(ok, msg)
        self.assertIsNone(em.inn_stations.next_locked())

        # Populate inn_stash with raw herbs, a Draught potion, and raw ores
        add_ingredient_to_inventory(stash, HERB_CATALOG[0].id, 2)  # 2 for the cask
        stash.add_item(make_inventory_item("pot_minor_healing_d", quantity=1))
        add_mineral_to_inventory(stash, MINERAL_CATALOG[0].id, 3)

        # Tick 18h -> both stations fire once
        notices = em.inn_stations.tick_hours(18.0, stash)
        self.assertEqual(len(notices), 2)
        self.assertEqual(em.inn_stations.total_refined, 2)

        ids_in_stash = {it.item_id for it in stash.active_bag.slots if it is not None}
        self.assertIn("pot_minor_healing_t", ids_in_stash)
        self.assertIn(f"min_{MINERAL_CATALOG[0].id}_shiny", ids_in_stash)

    def test_cask_needs_ingredients_and_uses_them_up(self) -> None:
        em = EmergenceManager(seed=79)
        stations = em.inn_stations
        stations.unlocked.add("aging_cask")
        stash = Inventory()
        stash.add_item(make_inventory_item("pot_minor_healing_t", quantity=1))
        add_ingredient_to_inventory(stash, HERB_CATALOG[0].id, 4)
        self.assertEqual(stations.tick_hours(18.0, stash), [])  # Elixir step also needs Fen Dew

        stash.add_item(make_inventory_item("rg_fen_dew", quantity=1))
        self.assertEqual(len(stations.tick_hours(18.0, stash)), 1)
        ids = [it.item_id for it in stash.active_bag.slots if it is not None]
        self.assertEqual(ids, ["pot_minor_healing_e"])

    def test_persistence_roundtrip(self) -> None:
        em = EmergenceManager(seed=88)
        pack = Inventory()
        cur = Currency(5000)
        add_mineral_to_inventory(pack, MINERAL_CATALOG[0].id, 5)
        ok, _ = em.inn_stations.unlock_station("smelting_crucible", pack, cur)
        self.assertTrue(ok)

        blob = em.to_dict()
        em2 = EmergenceManager(seed=88)
        em2.load_dict(blob)
        self.assertTrue(em2.inn_stations.is_unlocked("smelting_crucible"))
        self.assertFalse(em2.inn_stations.is_unlocked("aging_cask"))

    def test_retired_herb_rack_is_dropped_from_old_saves(self) -> None:
        em = EmergenceManager(seed=89)
        em.inn_stations.load_dict({"unlocked": ["herb_rack", "aging_cask"], "accums": {"herb_rack": 3.0}})
        self.assertEqual(em.inn_stations.unlocked, {"aging_cask"})
        self.assertNotIn("herb_rack", em.inn_stations.accums)


if __name__ == "__main__":
    unittest.main()
