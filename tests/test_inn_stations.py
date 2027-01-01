"""Unit tests for Pinecrest Inn Passive Refining Stations & backyard world props."""
from __future__ import annotations

import math
import unittest

from assets.items import make_inventory_item
from assets.items.cooking_items import add_ingredient_to_inventory
from assets.items.forgecraft_items import add_mineral_to_inventory
from assets.professions.herbalism import HERB_CATALOG
from assets.professions.mining import MINERAL_CATALOG
from core.currency import Currency
from core.emergence import EmergenceManager
from core.inn_stations import INN_STATIONS
from core.inn_stations_site import SITE_BY_ID, STATION_SITES, in_clearing
from core.interactions import resolve_contextual_interaction
from core.inventory import Inventory
from world.inn_stations_visuals import STATION_BOX_BUILDERS
from world.overworld_data import TAVERN_EXTERIOR_CENTER, WorldData, sample_terrain_height


class TestInnStations(unittest.TestCase):
    def test_unlock_and_refine_all_three_stations(self) -> None:
        em = EmergenceManager(seed=77)
        pack = Inventory()
        stash = Inventory()
        cur = Currency(20000)

        # Gather unlock inputs into pack (5 herbs for rack + 5 herbs for cask + 5 ores for crucible + 4 wood for hive)
        add_ingredient_to_inventory(pack, HERB_CATALOG[0].id, 10)
        add_mineral_to_inventory(pack, MINERAL_CATALOG[0].id, 5)
        pack.add_item(make_inventory_item("wood_pine", quantity=4))

        for sid in ("herb_rack", "aging_cask", "smelting_crucible", "apiary_hive"):
            ok, msg = em.inn_stations.unlock_station(sid, pack, cur)
            self.assertTrue(ok, msg)
        self.assertIsNone(em.inn_stations.next_locked())

        # Populate inn_stash with raw herbs, a Draught potion, and raw ores
        add_ingredient_to_inventory(stash, HERB_CATALOG[0].id, 4)  # 2 for the rack, 2 for the cask
        stash.add_item(make_inventory_item("pot_minor_healing_d", quantity=1))
        add_mineral_to_inventory(stash, MINERAL_CATALOG[0].id, 3)

        # Tick 18h -> first 3 stations fire once; apiary needs 36h (or ~28h with bloom)
        notices = em.inn_stations.tick_hours(18.0, stash)
        self.assertEqual(len(notices), 3)
        self.assertEqual(em.inn_stations.total_refined, 3)

        # Tick another 18h -> apiary produces Wild Honeycomb
        hive_notices = em.inn_stations.tick_hours(18.0, stash)
        self.assertEqual(len(hive_notices), 1)
        self.assertIn("Honeycomb", hive_notices[0])

        ids_in_stash = {it.item_id for it in stash.active_bag.slots if it is not None}
        self.assertIn(f"ing_{HERB_CATALOG[0].id}_shiny", ids_in_stash)
        self.assertIn("pot_minor_healing_t", ids_in_stash)
        self.assertIn(f"min_{MINERAL_CATALOG[0].id}_shiny", ids_in_stash)
        self.assertIn("rg_honeycomb", ids_in_stash)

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
        add_ingredient_to_inventory(pack, HERB_CATALOG[0].id, 5)
        add_mineral_to_inventory(pack, MINERAL_CATALOG[0].id, 5)
        ok_r, _ = em.inn_stations.unlock_station("herb_rack", pack, cur)
        ok_c, _ = em.inn_stations.unlock_station("smelting_crucible", pack, cur)
        self.assertTrue(ok_r and ok_c)

        blob = em.to_dict()
        em2 = EmergenceManager(seed=88)
        em2.load_dict(blob)
        self.assertTrue(em2.inn_stations.is_unlocked("herb_rack"))
        self.assertTrue(em2.inn_stations.is_unlocked("smelting_crucible"))
        self.assertFalse(em2.inn_stations.is_unlocked("aging_cask"))

    def test_backyard_sites_terrace_colliders_and_interactions(self) -> None:
        world = WorldData()
        em = EmergenceManager(seed=91)
        tvx, tvz = TAVERN_EXTERIOR_CENTER
        tvy = float(sample_terrain_height(tvx, tvz))

        # All 3 stations have matching sites behind the inn on the leveled backyard terrace
        self.assertEqual({s.station_id for s in INN_STATIONS}, set(SITE_BY_ID.keys()))
        for site in STATION_SITES:
            self.assertGreater(site.z - site.half_z, tvz + 3.8, f"{site.station_id} too close to inn back wall")
            self.assertTrue(in_clearing(site.x, site.z, margin=0.0))
            sy = float(sample_terrain_height(site.x, site.z))
            self.assertAlmostEqual(sy, tvy, delta=0.20, msg=f"{site.station_id} backyard terrace not level")

        # Stations do not overlap each other
        for i, a in enumerate(STATION_SITES):
            for b in STATION_SITES[i + 1 :]:
                gap_x = abs(a.x - b.x) - (a.half_x + b.half_x)
                gap_z = abs(a.z - b.z) - (a.half_z + b.half_z)
                self.assertGreater(max(gap_x, gap_z), 0.9, f"{a.station_id} and {b.station_id} too crowded")

        # When locked: no collider and no [F] prompt
        crucible = SITE_BY_ID["smelting_crucible"]
        rx, rz = world.resolve_collisions(crucible.x, crucible.z, 0.35)
        self.assertEqual((rx, rz), (crucible.x, crucible.z))
        self.assertIsNone(
            resolve_contextual_interaction(
                zone="overworld",
                px=crucible.x,
                py=tvy,
                pz=crucible.z - crucible.half_z - 0.6,
                facing_deg=0.0,
                world_data=world,
                inn_stations=em.inn_stations,
                include_professions=False,
            )
        )

        # Unlock crucible + herb rack -> solid colliders appear for unlocked only, [F] prompt works
        em.inn_stations.unlocked.update({"herb_rack", "smelting_crucible"})
        world.set_inn_stations(em.inn_stations.unlocked)

        rx, rz = world.resolve_collisions(crucible.x, crucible.z, 0.35)
        self.assertGreater(math.hypot(rx - crucible.x, rz - crucible.z), 0.5)

        cask = SITE_BY_ID["aging_cask"]
        self.assertEqual(world.resolve_collisions(cask.x, cask.z, 0.35), (cask.x, cask.z))

        ix = resolve_contextual_interaction(
            zone="overworld",
            px=crucible.x,
            py=tvy,
            pz=crucible.z - crucible.half_z - 0.6,
            facing_deg=0.0,
            world_data=world,
            inn_stations=em.inn_stations,
            include_professions=False,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "inn_station")
        self.assertEqual(ix.target, "smelting_crucible")

    def test_station_3d_props_have_no_coplanar_faces(self) -> None:
        eps = 0.0059
        ov_min = 0.004
        for sid, builder in STATION_BOX_BUILDERS.items():
            specs = builder()
            self.assertGreater(len(specs), 8, sid)
            # Verify any pitched roof slab slopes downward away from the ridge (construct-buildings rule)
            for (cx, cy, cz), (sx, sy, sz), _rgb, (rx, ry, rz), _em, _tag in specs:
                if abs(rx) > 1.0 and abs(cz) > 0.05:
                    z_inner = -sz * 0.5 if cz > 0 else sz * 0.5
                    z_outer = -z_inner
                    y_inner = cy - z_inner * math.sin(math.radians(rx))
                    y_outer = cy - z_outer * math.sin(math.radians(rx))
                    self.assertGreater(y_inner, y_outer, f"{sid}: pitched slab slopes upward at eave")

            # Axis-aligned same-normal coplanar face check across all non-rotated boxes
            aabb = [
                (
                    (cx - sx * 0.5, cx + sx * 0.5),
                    (cy - sy * 0.5, cy + sy * 0.5),
                    (cz - sz * 0.5, cz + sz * 0.5),
                    rgb,
                )
                for (cx, cy, cz), (sx, sy, sz), rgb, (rx, ry, rz), _em, _tag in specs
                if abs(rx) < 0.1 and abs(ry) < 0.1 and abs(rz) < 0.1
            ]
            for i in range(len(aabb)):
                ax, ay, az, rgb_a = aabb[i]
                for j in range(i + 1, len(aabb)):
                    bx, by, bz, rgb_b = aabb[j]
                    if rgb_a == rgb_b:
                        continue
                    ov_x = min(ax[1], bx[1]) - max(ax[0], bx[0])
                    ov_y = min(ay[1], by[1]) - max(ay[0], by[0])
                    ov_z = min(az[1], bz[1]) - max(az[0], bz[0])
                    for axis, (a_rng, b_rng, o1, o2) in enumerate(
                        ((ax, bx, ov_y, ov_z), (ay, by, ov_x, ov_z), (az, bz, ov_x, ov_y))
                    ):
                        if o1 > ov_min and o2 > ov_min:
                            for side in (0, 1):
                                self.assertGreaterEqual(
                                    abs(a_rng[side] - b_rng[side]),
                                    eps,
                                    f"{sid}: coplanar faces between box {i} and box {j} on axis {axis} side {side}",
                                )


if __name__ == "__main__":
    unittest.main()
