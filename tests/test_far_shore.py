"""The Far Shore: the lost chart that gates the voyage, old-save delivery, and the region's separation."""
from __future__ import annotations

import random
import unittest

from core import far_shore
from core.far_shore import FarShoreState
from assets.professions.core import PlayerProfile
from assets.professions.cooking import DISH_BY_ID, match_recipe
from assets.professions.fishing import FISH_CATALOG, FishingSession, find_cast_target, roll_fish_catch
from assets.professions.herbalism import HERB_BY_ID, can_gather_herb
from assets.professions.mining import MiningSession
from core.far_shore_life import is_far_good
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

    def test_savannah_wildlife_stands_clear_and_pythons_hide_in_tall_grass(self) -> None:
        world = WorldData(seed=7)
        counts = {"ember_cobra": 3, "scavenger": 7, "ironhorn": 3, "grass_python": 4}
        for species, count in counts.items():
            found = [m for m in world.monsters if m.species_id == species]
            self.assertEqual(len(found), count, species)
            for m in found:
                self.assertEqual(farshore.biome_at(m.x, m.z), "savannah")
                self.assertGreaterEqual(m.level, 58)
        tall = [(x, z) for kind, x, z, _k, _yaw in farshore.SCENERY if kind == "tallgrass"]
        for species, x, z, _facing in farshore.WILDLIFE_SPAWNS:
            if species == "grass_python":
                self.assertGreater(sum((x - gx) ** 2 + (z - gz) ** 2 < 16.0 for gx, gz in tall), 3)

    def test_scavengers_answer_their_pack_and_ironhorns_wait_to_be_struck(self) -> None:
        world = WorldData(seed=7)
        pack = [m for m in world.monsters if m.species_id == "scavenger"][:4]
        lead = pack[0]
        lead.engaged = True
        for m in pack[1:]:
            m.sense_activity(0.05, lead.x, lead.z - 8.0, world.monsters)
            self.assertTrue(m.engaged)
        horn = next(m for m in world.monsters if m.species_id == "ironhorn")
        horn.update_ai(0.05, horn.x, horn.z - 9.0, world)
        self.assertFalse(horn.is_charging)
        horn.take_damage(1, horn.x, horn.z - 9.0, knockback=0.0)
        start = (horn.x, horn.z)
        dealt = sum(horn.update_ai(0.05, start[0], start[1] - 9.0, world) for _ in range(60))
        self.assertEqual(dealt, horn.attack_damage * horn.CHARGE_DAMAGE_MULTIPLIER)

    def test_one_dragon_flame_is_a_serious_hit_through_resistance(self) -> None:
        dragon = next(m for m in WorldData(seed=7).monsters if m.species_id == "green_dragon")
        flame = dragon._flame(dragon.x, dragon.y, dragon.z + 8.0)
        self.assertGreaterEqual(flame.damage, dragon.attack_damage)


class TestHearthwind(unittest.TestCase):
    def setUp(self) -> None:
        self.world = WorldData(seed=7)

    def test_waterholes_hold_castable_water_and_stand_clear(self) -> None:
        for px, pz, r in farshore.PONDS:
            self.assertEqual(farshore.biome_at(px, pz), "savannah")
            self.assertLess(float(farshore.terrain_height(px, pz)), -0.5)
            south = (px, pz - r - 1.0)
            self.assertIsNotNone(find_cast_target(*south, 0.0, self.world), (px, pz))
        for _species, x, z, _face in farshore.WILDLIFE_SPAWNS:
            self.assertGreater(farshore.pond_distance(x, z), 1.0)

    def test_savannah_water_takes_the_masterwork_rod(self) -> None:
        px, pz, r = farshore.PONDS[0]
        session, profile = FishingSession(), PlayerProfile()
        ok, msg = session.try_cast(px, pz - r - 1.0, 0.0, self.world, "DAY", profile, tool_tier=3)
        self.assertFalse(ok)
        self.assertIn("Starweave", msg)
        self.assertTrue(session.try_cast(px, pz - r - 1.0, 0.0, self.world, "DAY", profile, tool_tier=4)[0])
        self.assertEqual(session.pending_species.biome, "savannah")
        local = [f for f in FISH_CATALOG if f.biome == "savannah"]
        self.assertEqual([f.required_tool_tier for f in local], [4, 4, 4])

    def test_strand_casts_never_land_a_waterhole_fish(self) -> None:
        for seed in range(200):
            self.assertNotEqual(roll_fish_catch("farshore", "DAY", 20, rng=random.Random(seed))[0].biome, "savannah")

    def test_savannah_herbs_and_ore_take_masterwork_tools(self) -> None:
        herbs = [n for n in self.world.herb_nodes if farshore.is_far(n.x)]
        veins = [d for d in self.world.ore_deposits if farshore.is_far(d.x)]
        self.assertEqual((len(herbs), len(veins)), (len(farshore.HERB_NODES), len(farshore.ORE_NODES)))
        for node in herbs:
            self.assertFalse(can_gather_herb(node, 3)[0])
            self.assertTrue(can_gather_herb(node, 4)[0])
        farshore.flats.set_hour(12.0)  # the Drowning Flats' seams are under water at any other time
        self.addCleanup(farshore.flats.set_hour, 0.0)
        for dep in veins:
            self.assertFalse(MiningSession().try_start(dep.x, dep.z, [dep], PlayerProfile(), tool_tier=3)[0])
            self.assertTrue(MiningSession().try_start(dep.x, dep.z, [dep], PlayerProfile(), tool_tier=4)[0])

    def test_camp_is_level_dry_and_peopled(self) -> None:
        cx, cz = farshore.CAMP_CENTER
        for dx, dz in ((0.0, 0.0), (14.0, 0.0), (0.0, -14.0), (-14.0, 8.0)):
            self.assertAlmostEqual(float(farshore.terrain_height(cx + dx, cz + dz)), farshore.CAMP_GROUND_Y, places=2)
        clan = [n for n in self.world.overworld_npcs if n.role == "clanfolk"]
        self.assertEqual(len(clan), 4)
        for npc in clan:
            self.assertGreater(npc.y, sample_water_level(npc.x, npc.z))
        self.assertTrue(any(m.x > farshore.SPLIT_X and m.drink_spot for m in self.world.monsters))


class TestPrimevalJungle(unittest.TestCase):
    def setUp(self) -> None:
        self.world = WorldData(seed=7)

    def test_smooth_transition_from_savannah_to_jungle(self) -> None:
        self.assertEqual(farshore.biome_at(farshore.CENTER_X, 60.0), "savannah")
        self.assertEqual(farshore.biome_at(farshore.CENTER_X, 200.0), "jungle")
        self.assertAlmostEqual(float(farshore.jungle_weight(farshore.CENTER_X, 60.0)), 0.0, places=3)
        mid = float(farshore.jungle_weight(farshore.CENTER_X, float(farshore._jungle_z(farshore.CENTER_X))))
        self.assertGreater(mid, 0.3)
        self.assertLess(mid, 0.7)
        self.assertAlmostEqual(float(farshore.jungle_weight(farshore.CENTER_X, 220.0)), 1.0, places=3)

    def test_dinosaurs_spawn_in_jungle_with_expected_behaviors(self) -> None:
        counts = {"raptor": 7, "spitter": 4, "thornback": 3, "tyrant_rex": 2}
        for species, count in counts.items():
            found = [m for m in self.world.monsters if m.species_id == species]
            self.assertEqual(len(found), count, species)
            for m in found:
                self.assertEqual(farshore.biome_at(m.x, m.z), "jungle")
                self.assertGreaterEqual(m.level, 62)
                self.assertGreater(farshore.pond_distance(m.x, m.z), 1.0)
        # Raptors call packmates
        pack = [m for m in self.world.monsters if m.species_id == "raptor"][:4]
        pack[0].engaged = True
        for m in pack[1:]:
            m.sense_activity(0.05, pack[0].x, pack[0].z - 6.0, self.world.monsters)
            self.assertTrue(m.engaged)
        # Thornback is passive until struck
        tb = next(m for m in self.world.monsters if m.species_id == "thornback")
        self.assertEqual(tb.temperament, "passive")
        # Frilled Spitter spits venom at medium range
        spitter = next(m for m in self.world.monsters if m.species_id == "spitter")
        spitter.engaged = True
        spitter.spit_cooldown_timer = 0.0
        projs = []
        for _ in range(30):
            projs.extend(spitter.try_ranged_attack(0.05, spitter.x, spitter.y, spitter.z + 8.0))
        self.assertTrue(projs)

    def test_jungle_lagoons_herbs_fish_and_dishes(self) -> None:
        for px, pz, r in farshore.JUNGLE_PONDS:
            self.assertEqual(farshore.biome_at(px, pz), "jungle")
            self.assertLess(float(farshore.terrain_height(px, pz)), -0.5)
            south = (px, pz - r - 1.0)
            self.assertIsNotNone(find_cast_target(*south, 0.0, self.world), (px, pz))
            session, profile = FishingSession(), PlayerProfile()
            self.assertFalse(session.try_cast(*south, 0.0, self.world, "DAY", profile, tool_tier=3)[0])
            self.assertTrue(session.try_cast(*south, 0.0, self.world, "DAY", profile, tool_tier=4)[0])
            self.assertEqual(session.pending_species.biome, "jungle")
        j_herbs = [n for n in self.world.herb_nodes if n.biome == "jungle"]
        self.assertGreaterEqual(len(j_herbs), 18)
        for hid in ("giant_silver_fern", "bloodleaf_ginger", "amber_orchid", "crimson_pitcher", "moonvine_blossom"):
            self.assertIn(hid, HERB_BY_ID)
            self.assertTrue(is_far_good(type("I", (), {"item_id": f"ing_{hid}"})()))
        self.assertIn("dish_primeval_dunkle_feast", DISH_BY_ID)
        matched = match_recipe({"amber_alligator_gar": 1, "giant_silver_fern": 2})
        self.assertIsNotNone(matched)
        self.assertEqual(matched[0].id, "dish_amber_gar_fern_stew")

    def test_jungle_trees_palms_ferns_and_logs_are_solid(self) -> None:
        tx, tz, _tk, _ty = farshore.JUNGLE_TREES[0]
        self.assertNotEqual(self.world.resolve_collisions(tx + 0.1, tz), (tx + 0.1, tz))
        for kind in ("jungle_palm", "tree_fern", "mossy_log"):
            _, sx, sz, _sk, _sy = next(row for row in farshore.SCENERY if row[0] == kind)
            self.assertNotEqual(self.world.resolve_collisions(sx + 0.1, sz), (sx + 0.1, sz), kind)


if __name__ == "__main__":
    unittest.main()
