"""Headless unit tests for Old Cinderstead — The Cursed Ward (continuous outdoor city dungeon)."""
from __future__ import annotations

import math
import unittest

from core.interactions import INTERIOR_EXIT_KINDS, resolve_contextual_interaction
from world.cinder_city_data import (
    BASILICA_Y,
    BRIDGE_Y,
    CITY_ENTRY_SPAWN,
    CITY_NORTH_RITUAL_POS,
    CITY_SOUTH_RITUAL_POS,
    COMMONS_Y,
    DISTRICTS,
    OBSTACLES,
    STREET_Y,
    CinderCityWorldData,
)
from world.overworld_data import CINDER_RITUAL_POS, WorldData


class TestCinderCityDungeon(unittest.TestCase):
    def setUp(self) -> None:
        self.city = CinderCityWorldData()
        self.world = WorldData()

    def test_overworld_ritual_entrance_and_dialogue(self) -> None:
        rx, rz = CINDER_RITUAL_POS
        self.assertTrue(self.world.is_near_cinder_ritual(rx, rz))
        self.assertFalse(self.world.is_near_cinder_ritual(rx + 10.0, rz))

        ix = resolve_contextual_interaction(
            zone="overworld",
            px=rx,
            py=self.world.sample_ground(rx, rz)[0],
            pz=rz,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "enter_zone")
        self.assertEqual(ix.target, "cinder_city")
        self.assertIn("Ritual", ix.label)

        # Malachi & Silas both reference the occult ritual in their dialogue
        by_id = {n.npc_id: n for n in self.world.overworld_npcs}
        self.assertTrue(any("ritual" in line.lower() or "circle" in line.lower() for line in by_id["watchman_malachi"].dialogue_lines))
        self.assertTrue(any("ring" in line.lower() or "old cinderstead" in line.lower() for line in by_id["cinderstead_fence_silas"].dialogue_lines))

    def test_both_return_ritual_circles_trigger_exit(self) -> None:
        self.assertIn("cinder_city_exit", INTERIOR_EXIT_KINDS)
        for rx, rz in (CITY_SOUTH_RITUAL_POS, CITY_NORTH_RITUAL_POS):
            self.assertTrue(self.city.is_near_exit(rx, rz))
            ix = resolve_contextual_interaction(
                zone="cinder_city",
                px=rx,
                py=self.city.sample_ground(rx, rz)[0],
                pz=rz,
                facing_deg=0.0,
                world_data=self.world,
                cinder_city_data=self.city,
            )
            self.assertIsNotNone(ix)
            self.assertEqual(ix.kind, "cinder_city_exit")

    def test_elevations_and_continuous_ramps(self) -> None:
        self.assertAlmostEqual(self.city.sample_ground(0.0, -5.0)[0], STREET_Y)
        self.assertAlmostEqual(self.city.sample_ground(38.0, 56.0)[0], BRIDGE_Y)
        self.assertAlmostEqual(self.city.sample_ground(-18.0, 80.0)[0], COMMONS_Y)
        self.assertAlmostEqual(self.city.sample_ground(0.0, 108.0)[0], BASILICA_Y)
        # Mid-ramp on grand west stair (z in [61, 69] -> STREET_Y to COMMONS_Y)
        mid_y = self.city.sample_ground(-8.0, 65.0)[0]
        self.assertGreater(mid_y, STREET_Y + 0.5)
        self.assertLess(mid_y, COMMONS_Y - 0.5)

    def test_spawns_are_walkable_and_clear_of_obstacles(self) -> None:
        self.assertEqual(len(self.city.active_bosses()), 4)  # one champion per faction, and Haldrin
        self.assertEqual(len(self.city.active_chests()), 8)
        self.assertEqual(len(self.city.ore_deposits), 2)
        alcove_ids = {m.id for m in self.city.monsters if m.id.startswith("cc_alcove_")}
        self.assertEqual(len(alcove_ids), 5)

        for m in self.city.monsters:
            rect = self.city.walk_rect_at(m.x, m.z)
            self.assertIsNotNone(rect, f"{m.id} at ({m.x}, {m.z}) is outside walkable city rects")
            rx, rz = self.city.resolve_collisions(m.x, m.z, player_radius=m.collision_radius, y=m.y)
            self.assertLess(math.hypot(rx - m.x, rz - m.z), 0.25, f"{m.id} overlaps wall/obstacle")

    def test_obstacle_collision_pushes_out(self) -> None:
        # Center of Weeping Square fountain (x in [-1.8, 5.8], z in [45.2, 52.8])
        rx, rz = self.city.resolve_collisions(2.0, 49.0, player_radius=0.36, y=STREET_Y)
        mnx, mxx, mnz, mxz, _ = OBSTACLES[4]
        inside = (mnx < rx < mxx) and (mnz < rz < mxz)
        self.assertFalse(inside, f"Player was not pushed out of fountain obstacle: ({rx}, {rz})")

    def test_fog_of_war_and_district_discovery(self) -> None:
        self.assertIn("south_gate", self.city.discovered_districts)
        self.assertNotIn("cathedral_plaza", self.city.discovered_districts)
        self.assertTrue(self.city.is_cell_explored(*CITY_ENTRY_SPAWN[:2]))
        self.assertFalse(self.city.is_cell_explored(0.0, 108.0))

        changed = self.city.reveal_around(0.0, 108.0)
        self.assertTrue(changed)
        self.assertIn("cathedral_plaza", self.city.discovered_districts)
        self.assertTrue(self.city.is_cell_explored(0.0, 108.0))

    def test_boss_second_phase_enrage_and_repopulate(self) -> None:
        haldrin = next(m for m in self.city.monsters if m.id == "cc_boss_haldrin")
        self.assertEqual(haldrin.monster_rank, "boss")
        self.assertFalse(haldrin.second_phase)
        haldrin.hp = haldrin.max_hp // 2
        haldrin.update_ai(0.1, 0.0, 104.0, self.city, player_alive=True)
        self.assertTrue(haldrin.second_phase)
        self.assertTrue(haldrin.is_enraged)

        # Killing final boss triggers clean repopulation on populate()
        haldrin.hp = 0
        self.assertFalse(self.city.is_boss_alive("cc_boss_haldrin"))
        self.city.populate()
        self.assertTrue(self.city.is_boss_alive("cc_boss_haldrin"))
        self.assertEqual(len(DISTRICTS), 8)

    def test_cultist_registration_and_demon_summoning(self) -> None:
        from assets.monsters import MONSTER_TYPES, Cultist
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS

        self.assertIn("cultist", MONSTER_TYPES)
        self.assertIn("cultist", MONSTER_VISUAL_BUILDERS)

        cultists = [m for m in self.city.monsters if isinstance(m, Cultist)]
        self.assertGreaterEqual(len(cultists), 4)

        cultist = cultists[0]
        cultist.engaged = True
        # Fast-forward past initial delay
        cultist.summon_slot.cooldown_timer = 0.0
        raised = cultist.try_cast_summon(0.05, self.city, list(self.city.monsters))
        self.assertEqual(len(raised), 1)
        _spell, demon = raised[0]
        self.assertIn(demon.species_id, ("brimstone_imp", "cobalt_demon"))
        self.assertFalse(demon.is_player_ally)
        self.assertEqual(demon.summoner_id, cultist.id)
        self.assertGreater(cultist.cast_anim_timer, 0.0)
        self.assertGreater(cultist.summon_slot.cooldown_timer, 5.0)

        # Respects active demon cap (MAX_ACTIVE_DEMONS = 2)
        cultist.summon_slot.cooldown_timer = 0.0
        raised2 = cultist.try_cast_summon(0.05, self.city, list(self.city.monsters) + [demon])
        self.assertEqual(len(raised2), 1)
        _sp2, demon2 = raised2[0]
        cultist.summon_slot.cooldown_timer = 0.0
        raised3 = cultist.try_cast_summon(0.05, self.city, list(self.city.monsters) + [demon, demon2])
        self.assertEqual(len(raised3), 0)

    def test_second_story_leap_loft_chests(self) -> None:
        from assets.combat.controller import CombatController
        from world.cinder_city_data import LOFT_HEIGHT, STREET_Y

        loft_cases = (
            # (chest_id, street_start_x, street_start_z, facing_deg_toward_loft)
            ("cc_chest_loft_south", -10.0, -1.5, -90.0),
            ("cc_chest_loft_shambles", -37.0, 30.0, 0.0),
            ("cc_chest_loft_apothecary", 42.0, 84.0, 0.0),
        )
        for cid, sx, sz, yaw in loft_cases:
            chest = next(m for m in self.city.monsters if m.id == cid)
            self.assertAlmostEqual(chest.y, STREET_Y + LOFT_HEIGHT, places=2, msg=cid)
            self.assertTrue(
                self.city.is_isolated_location(chest.x, chest.z, chest.y, sx, sz, STREET_Y),
                f"{cid} should be isolated from street level",
            )
            # Blink (leap=False) must NOT climb up onto the second story
            bx, bz = CombatController._travel_destination(self.city, sx, STREET_Y, sz, yaw, reach=8.0, leap=False)
            by, _ = self.city.sample_ground(bx, bz)
            self.assertLessEqual(by, STREET_Y + 0.72, f"Blink unexpectedly climbed onto {cid} loft")
            # Leap (leap=True) MUST cleanly land on the second-story loft
            lx, lz = CombatController._travel_destination(self.city, sx, STREET_Y, sz, yaw, reach=8.0, leap=True)
            ly, _ = self.city.sample_ground(lx, lz)
            self.assertAlmostEqual(ly, STREET_Y + LOFT_HEIGHT, places=2, msg=f"Leap failed to reach {cid} loft")

    def test_south_quarantine_gate_blocking_and_toggle(self) -> None:
        from world.cinder_city_data import SOUTH_GATE_Z

        # Starts closed and blocks passage through the central opening at (0, 9.5)
        self.assertFalse(self.city.south_gate_open)
        rx, rz = self.city.resolve_collisions(0.0, SOUTH_GATE_Z, player_radius=0.36)
        self.assertNotAlmostEqual(rz, SOUTH_GATE_Z, places=1)

        # Contextual [F] prompt offers to Open the Quarantine Gate when nearby
        ix = resolve_contextual_interaction(
            zone="cinder_city",
            px=0.0,
            py=0.0,
            pz=SOUTH_GATE_Z - 1.6,
            facing_deg=0.0,
            world_data=None,
            cinder_city_data=self.city,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "cinder_city_gate")
        self.assertIn("Open", ix.label)

        # Opening clears the passage and switches prompt to Close
        self.city.set_south_gate(True)
        rx2, rz2 = self.city.resolve_collisions(0.0, SOUTH_GATE_Z, player_radius=0.36)
        self.assertAlmostEqual(rx2, 0.0, places=2)
        self.assertAlmostEqual(rz2, SOUTH_GATE_Z, places=2)
        self.assertTrue(self.city.in_south_gate_sweep(0.0, SOUTH_GATE_Z))
        ix2 = resolve_contextual_interaction(
            zone="cinder_city",
            px=0.0,
            py=0.0,
            pz=SOUTH_GATE_Z - 1.6,
            facing_deg=0.0,
            world_data=None,
            cinder_city_data=self.city,
        )
        self.assertIsNotNone(ix2)
        self.assertEqual(ix2.kind, "cinder_city_gate")
        self.assertIn("Close", ix2.label)

    def test_prop_and_bridge_collision_boundaries(self) -> None:
        from world.cinder_city_data import STREET_LANTERN_SPOTS

        # 1. Every street lantern plinth has solid collision
        for lx, lz, ly in STREET_LANTERN_SPOTS:
            rx, rz = self.city.resolve_collisions(lx, lz, player_radius=0.36, y=ly)
            self.assertGreater(
                ((rx - lx) ** 2 + (rz - lz) ** 2) ** 0.5,
                0.25,
                f"Lantern at ({lx}, {lz}) missing collision",
            )

        # 2. Wyrdstone ore vein bases have solid collision
        for dep in self.city.ore_deposits:
            rx, rz = self.city.resolve_collisions(dep.x, dep.z, player_radius=0.36, y=dep.y)
            self.assertGreater(
                ((rx - dep.x) ** 2 + (rz - dep.z) ** 2) ** 0.5,
                0.4,
                f"Ore deposit {dep.id} missing collision",
            )

        # 3. Canal bridge clamps cleanly inside parapets [33.36, 42.64] and East Street stays south of canal (z <= 51)
        bx_l, _ = self.city.resolve_collisions(32.8, 56.0, player_radius=0.36)
        bx_r, _ = self.city.resolve_collisions(43.2, 56.0, player_radius=0.36)
        self.assertGreaterEqual(bx_l, 33.35)
        self.assertLessEqual(bx_r, 42.65)
        _, ez = self.city.resolve_collisions(28.0, 53.0, player_radius=0.36)
        self.assertLessEqual(ez, 50.65)

        # 4. Alcove front wall stub blocks walking through the wall while doorway stays passable
        # East Tanner's Row alcove at (13.6, 21.0), front wall at x = 9.5, doorway z in [18.95, 23.05]
        wx, wz = self.city.resolve_collisions(9.65, 17.5, player_radius=0.36)
        self.assertGreater(abs(wx - 9.65) + abs(wz - 17.5), 0.15)
        dx, dz = self.city.resolve_collisions(9.65, 21.0, player_radius=0.36)
        self.assertAlmostEqual(dx, 9.65, places=2)
        self.assertAlmostEqual(dz, 21.0, places=2)


if __name__ == "__main__":
    unittest.main()
