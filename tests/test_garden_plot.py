"""Unit tests for Bramwell's herb bed (`core/garden_plot.py`) and the rent errand."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from assets.items.cooking_items import add_ingredient_to_inventory
from assets.professions.cooking import ingredient_item_id
from assets.professions.core import PlayerProfile
from assets.professions.herbalism import HERB_CATALOG
from core.currency import Currency
from core.garden_plot import (
    BED_SITES,
    GROW_HOURS,
    MAX_SHINY_BOOST,
    SEASON_HOURS,
    SEASON_RENT_COPPER,
    SHINY_SEED_BONUS,
    WATER_SHINY_BONUS,
    GardenPlot,
    plantable_herbs,
)
from core.inventory import Inventory
from core.merc_errand import MercErrand, in_combat
from world.garden_fence import FENCE_HALF_X, FENCE_HALF_Z, GATE_X
from world.overworld_data import WorldData

COMMON = next(h for h in HERB_CATALOG if h.rarity == "common")
MYTHIC = next(h for h in HERB_CATALOG if h.rarity == "mythic")


class TestGardenPlot(unittest.TestCase):
    def _pack(self) -> Inventory:
        pack = Inventory()
        add_ingredient_to_inventory(pack, COMMON.id, 1)
        add_ingredient_to_inventory(pack, MYTHIC.id, 1)
        return pack

    def test_plant_grow_and_harvest(self) -> None:
        plot, profile, pack = GardenPlot(), PlayerProfile(), self._pack()
        self.assertFalse(plot.plant(0, COMMON.id, pack, 0.0)[0])  # Bramwell not asked yet
        plot.agree(0.0)
        self.assertEqual([row[0] for row in plantable_herbs(pack)], [COMMON.id])
        self.assertFalse(plot.plant(0, MYTHIC.id, pack, 0.0)[0])
        ok, msg = plot.plant(0, COMMON.id, pack, 10.0)
        self.assertTrue(ok, msg)
        self.assertEqual(plantable_herbs(pack), [])
        need = GROW_HOURS["common"]
        self.assertEqual(plot.beds[0].stage(10.0), 1)
        self.assertEqual(plot.beds[0].stage(10.0 + need * 0.75), 2)
        self.assertFalse(plot.harvest(0, pack, profile, 0, 10.0)[0])
        ok, msg = plot.harvest(0, pack, profile, 0, 10.0 + need)
        self.assertTrue(ok, msg)
        self.assertIn(plantable_herbs(pack)[0][2], (2, 3))
        self.assertTrue(plot.beds[0].empty)

    def test_shiny_harvest_gives_one_shiny_herb(self) -> None:
        plot, profile, pack = GardenPlot(), PlayerProfile(), self._pack()
        plot.agree(0.0)
        plot.plant(0, COMMON.id, pack, 10.0)
        plot.beds[0].shiny_boost = 1.0  # certain shiny
        ok, msg = plot.harvest(0, pack, profile, 0, 10.0 + GROW_HOURS["common"])
        self.assertTrue(ok, msg)
        self.assertIn("1 Shiny", msg)
        counts = {s.item_id: s.quantity for s in pack.active_bag.slots if s is not None}
        self.assertEqual(counts[ingredient_item_id(COMMON.id, shiny=True)], 1)
        self.assertIn(counts[ingredient_item_id(COMMON.id)], (1, 2))
        self.assertTrue(plot.beds[0].empty)

    def test_planting_shiny_herb_consumes_shiny_and_only_sometimes_grows_shiny(self) -> None:
        pack = Inventory()
        add_ingredient_to_inventory(pack, COMMON.id, 1, shiny=False)
        add_ingredient_to_inventory(pack, COMMON.id, 1, shiny=True)
        add_ingredient_to_inventory(pack, MYTHIC.id, 1, shiny=True)

        listed = plantable_herbs(pack)
        self.assertEqual(
            listed,
            [
                (COMMON.id, COMMON.name, 1),
                (f"{COMMON.id}_shiny", f"Shiny {COMMON.name}", 1),
            ],
        )

        plot = GardenPlot()
        plot.agree(0.0)
        # Mythic shiny still cannot be planted
        self.assertFalse(plot.plant(0, f"{MYTHIC.id}_shiny", pack, 0.0)[0])

        # Planting shiny consumes the shiny item and leaves the normal herb untouched
        ok, msg = plot.plant(0, f"{COMMON.id}_shiny", pack, 10.0)
        self.assertTrue(ok, msg)
        self.assertIn(f"Shiny {COMMON.name}", msg)
        self.assertTrue(plot.beds[0].shiny_seed)
        self.assertAlmostEqual(plot.beds[0].shiny_boost, SHINY_SEED_BONUS, places=4)
        self.assertEqual(plantable_herbs(pack), [(COMMON.id, COMMON.name, 1)])

        # Watering a shiny-seeded bed increases shiny_boost up to MAX_SHINY_BOOST (never decreases it)
        ok, _ = plot.water(0, 10.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(plot.beds[0].shiny_boost, min(MAX_SHINY_BOOST, SHINY_SEED_BONUS + WATER_SHINY_BONUS), places=4)

        # Save/load roundtrip preserves shiny_seed and shiny_boost
        loaded = GardenPlot()
        loaded.load_dict(plot.to_dict())
        self.assertEqual(loaded.to_dict(), plot.to_dict())
        self.assertTrue(loaded.beds[0].shiny_seed)
        self.assertAlmostEqual(loaded.beds[0].shiny_boost, plot.beds[0].shiny_boost, places=4)

        # Across many planting timestamps, shiny-seeded harvests only sometimes produce a shiny herb
        shiny_hits = 0
        trials = 40
        for i in range(trials):
            p = GardenPlot()
            p.agree(0.0)
            inv = Inventory()
            add_ingredient_to_inventory(inv, COMMON.id, 1, shiny=True)
            t0 = float(i * 7 + 1)
            self.assertTrue(p.plant(0, f"{COMMON.id}_shiny", inv, t0)[0])
            ok, _ = p.harvest(0, inv, PlayerProfile(), 0, t0 + GROW_HOURS["common"])
            self.assertTrue(ok)
            counts = {s.item_id: s.quantity for s in inv.active_bag.slots if s is not None}
            shiny_qty = counts.get(ingredient_item_id(COMMON.id, shiny=True), 0)
            self.assertIn(shiny_qty, (0, 1))
            shiny_hits += shiny_qty
        self.assertGreater(shiny_hits, 0)
        self.assertLess(shiny_hits, trials)

    def test_rent_blocks_planting_but_not_harvest_and_never_stacks(self) -> None:
        plot, profile, pack = GardenPlot(), PlayerProfile(), self._pack()
        plot.agree(5.0)
        plot.plant(0, COMMON.id, pack, 5.0)
        later = SEASON_HOURS * 3 + 1.0
        self.assertFalse(plot.rent_due(SEASON_HOURS - 1.0))
        self.assertTrue(plot.rent_due(later))
        self.assertTrue(plot.harvest(0, pack, profile, 0, later)[0])
        self.assertFalse(plot.plant(0, COMMON.id, pack, later)[0])
        cur = Currency(SEASON_RENT_COPPER * 3)
        self.assertTrue(plot.pay_rent(cur, later)[0])
        self.assertEqual(cur.total_copper, SEASON_RENT_COPPER * 2)  # one season, no arrears
        self.assertFalse(plot.pay_rent(cur, later)[0])

    def test_returning_stops_rent_and_never_buys_a_free_season(self) -> None:
        plot, cur = GardenPlot(), Currency(SEASON_RENT_COPPER)
        plot.agree(0.0, cur)
        plot.plant(0, COMMON.id, self._pack(), 0.0)
        plot.surrender()
        self.assertFalse(plot.rent_due(SEASON_HOURS * 2))
        self.assertTrue(plot.beds[0].empty)
        self.assertEqual(plot.entry_fee(1.0), 0)  # this season is already covered
        self.assertEqual(plot.entry_fee(SEASON_HOURS * 2), SEASON_RENT_COPPER)
        self.assertFalse(plot.agree(SEASON_HOURS * 2, Currency(0))[0])
        self.assertTrue(plot.agree(SEASON_HOURS * 2, cur)[0])
        self.assertEqual(cur.total_copper, 0)
        self.assertFalse(plot.rent_due(SEASON_HOURS * 2))

    def test_profile_roundtrip(self) -> None:
        profile = PlayerProfile()
        profile.garden.agree(SEASON_HOURS)
        profile.garden.plant(0, COMMON.id, self._pack(), SEASON_HOURS)
        loaded = PlayerProfile.from_dict(profile.to_dict()).garden
        self.assertEqual(loaded.to_dict(), profile.garden.to_dict())
        self.assertFalse(PlayerProfile.from_dict({}).garden.unlocked)

    def test_nearest_bed(self) -> None:
        x, z = BED_SITES[0]
        plot = GardenPlot()
        self.assertEqual(plot.nearest_bed(x, z), 0)
        self.assertIsNone(plot.nearest_bed(x + 5.0, z))


class TestGardenFence(unittest.TestCase):
    def test_gate_blocks_until_opened_and_fence_stays_solid(self) -> None:
        world = WorldData()
        cx, cz = BED_SITES[0]

        def walk(start: tuple[float, float], end: tuple[float, float]) -> tuple[float, float]:
            x, z = start
            dx, dz = (end[0] - start[0]) / 100, (end[1] - start[1]) / 100  # small fixed strides
            for _ in range(100):
                x, z = world.resolve_collisions(x + dx, z + dz)
            return x, z

        outside, inside = (cx - 4.0, cz), (cx - 1.7, cz)
        self.assertLess(walk(outside, inside)[0], GATE_X)
        world.set_garden_gate(True)
        self.assertGreater(walk(outside, inside)[0], GATE_X)
        self.assertLess(walk((cx, cz), (cx, cz + 4.0))[1], cz + FENCE_HALF_Z)

    def test_nothing_else_stands_inside_the_fence(self) -> None:
        cx, cz = BED_SITES[0]
        for node in (*WorldData().herb_nodes, *WorldData().ore_deposits):
            self.assertFalse(abs(node.x - cx) < FENCE_HALF_X and abs(node.z - cz) < FENCE_HALF_Z, node)


class TestRentErrand(unittest.TestCase):
    def test_kind_survives_a_save(self) -> None:
        errand = MercErrand.start(object(), 1, 75, kind="rent")
        self.assertEqual(MercErrand.from_dict(errand.to_dict(), object()).kind, "rent")
        self.assertLess(errand.total_s, MercErrand.start(object(), 1, 0, kind="quests").total_s)

    def test_combat_check(self) -> None:
        calm = SimpleNamespace(engaged=False)
        foe = SimpleNamespace(
            alive=True, engaged=True, removed=False, is_player_ally=False, family="beast", never_engages=False)
        self.assertFalse(in_combat(calm, []))
        self.assertTrue(in_combat(calm, [foe]))
        self.assertTrue(in_combat(SimpleNamespace(engaged=True), []))


if __name__ == "__main__":
    unittest.main()
