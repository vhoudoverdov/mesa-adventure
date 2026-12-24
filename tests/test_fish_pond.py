"""Unit tests for the Pinecrest Inn fish pond (`core/fish_pond.py`)."""
from __future__ import annotations

import unittest

from assets.items.cooking_items import add_ingredient_to_inventory
from assets.professions.core import PlayerProfile
from assets.professions.fishing import FISH_BY_ID, FISH_CATALOG, POND_CATALOG, FishingSession, roll_fish_catch
from core.fish_pond import (
    HYBRID_HINTS,
    HYBRID_RECIPES,
    MAX_BATCH,
    FishPond,
    breed_batch,
    stockable_fish,
)
from core.inventory import Inventory
from core.pond_site import POND_CENTER, in_clearing
from core.season_lease import SEASON_HOURS
from world.overworld_data import WorldData

PAIR = ["mesa_sunfish", "copper_catfish"]


def _pack(*ids: str) -> Inventory:
    pack = Inventory()
    for fid in ids:
        add_ingredient_to_inventory(pack, fid, 1)
    return pack


class TestFishPond(unittest.TestCase):
    def test_hybrids_are_pond_only(self) -> None:
        self.assertEqual({f.id for f in POND_CATALOG}, set(HYBRID_RECIPES))
        self.assertEqual(set(HYBRID_HINTS), set(HYBRID_RECIPES))
        self.assertFalse({f.id for f in FISH_CATALOG} & set(HYBRID_RECIPES))
        self.assertTrue(all(set(parents) <= {f.id for f in FISH_CATALOG} for parents, _ in HYBRID_RECIPES.values()))
        for biome in ("mesa", "pond"):
            sp, _size, _shiny = roll_fish_catch(biome, "DAY", 10)
            self.assertNotIn(sp.id, HYBRID_RECIPES)

    def test_stock_wait_and_fish_out(self) -> None:
        pond, pack = FishPond(), _pack(*PAIR)
        self.assertFalse(pond.stock(PAIR, pack, 1, 0.0)[0])  # Bramwell not asked yet
        pond.agree(0.0)
        self.assertFalse(pond.stock(PAIR[:1], pack, 1, 0.0)[0])
        ok, msg = pond.stock(PAIR, pack, 1, 10.0)
        self.assertTrue(ok, msg)
        self.assertEqual(stockable_fish(pack), [])
        self.assertEqual(len(pond.batch), 3)
        self.assertFalse(pond.ripe(10.0 + 47.0))
        self.assertTrue(pond.ripe(10.0 + 48.0))
        while not pond.empty:
            pond.take(pond.next_catch(4)[0])
        self.assertFalse(pond.ripe(100.0))

    def test_batch_is_fixed_and_hybrids_need_every_parent(self) -> None:
        self.assertEqual(breed_batch(PAIR, 5.0, 3), breed_batch(PAIR[::-1], 5.0, 3))
        self.assertEqual(len(breed_batch([*PAIR, "sunburst_gar", "brook_trout"], 5.0, 1)), MAX_BATCH)
        seen = {row[0] for hour in range(600) for row in breed_batch(PAIR, float(hour), 1)}
        self.assertEqual(seen, {*PAIR, "emberwhisker"})

    def test_hybrid_odds(self) -> None:
        rows = [row[0] for hour in range(3000) for row in breed_batch(PAIR, float(hour), 1)]
        self.assertAlmostEqual(rows.count("emberwhisker") / len(rows), 0.12, delta=0.015)

    def test_weak_rod_leaves_rare_fish(self) -> None:
        pond = FishPond()
        pond.batch = [("mesa_sovereign", 90.0, False), ("mesa_sunfish", 20.0, False)]
        self.assertEqual(pond.next_catch(1)[0], 1)
        pond.batch = pond.batch[:1]
        self.assertIsNone(pond.next_catch(1))

    def test_pond_catch_records_and_persists(self) -> None:
        profile = PlayerProfile()
        session = FishingSession()
        session.cast_pond(0.0, 0.0, (1.0, 0.0, 1.0), (FISH_BY_ID["emberwhisker"], 30.0, False), profile)
        session.state = FishingSession.BITE
        _msg, res = session.attempt_reel(profile, allow_failure=False)
        self.assertEqual(res.species.id, "emberwhisker")
        self.assertEqual(profile.get_record("emberwhisker").first_biome, "pond")
        self.assertTrue(add_ingredient_to_inventory(profile.inventory, "emberwhisker", 1))

        profile.pond.agree(0.0)
        profile.pond.stock(PAIR, _pack(*PAIR), 1, 3.0)
        loaded = PlayerProfile.from_dict(profile.to_dict())
        self.assertEqual(loaded.pond.to_dict(), profile.pond.to_dict())

    def test_rent_blocks_stocking_only(self) -> None:
        pond = FishPond()
        pond.agree(0.0)
        pond.stock(PAIR, _pack(*PAIR), 1, 0.0)
        later = SEASON_HOURS * 2 + 1.0
        self.assertTrue(pond.rent_due(later))
        self.assertIsNotNone(pond.next_catch(4))
        pond.batch = []
        self.assertFalse(pond.stock(PAIR, _pack(*PAIR), 1, later)[0])

    def test_pond_is_solid_and_reachable(self) -> None:
        cx, cz = POND_CENTER
        self.assertTrue(in_clearing(cx, cz))
        self.assertTrue(FishPond().near(cx + 3.8, cz))
        self.assertFalse(FishPond().near(cx + 6.0, cz))
        self.assertTrue(any(b.x == cx and b.z == cz for b in WorldData().box_colliders))


if __name__ == "__main__":
    unittest.main()
