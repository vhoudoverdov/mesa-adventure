"""The Drowning Flats: the daily tide, what it covers, and the hunters that depend on it."""
from __future__ import annotations

import math
import unittest

import numpy as np

from assets.magic import SPELL_CATALOG
from assets.monsters import spawn_monster
from assets.professions.core import PlayerProfile
from assets.professions.fishing import FishingSession, find_cast_target
from assets.professions.mining import MiningSession
from core.player import ExplorerController
from core.player_effects import PlayerEffectManager
from world import farshore_data as farshore
from world import flats_data as flats
from world.overworld_data import WorldData, dominant_biome, sample_water_level

C = farshore.CENTER_X
SPRINT, WADE = 7.2, 0.65
DT = 0.05


class _FlatsCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.world = WorldData(seed=7)

    def setUp(self) -> None:
        self.addCleanup(flats.set_hour, 0.0)

    def hunter(self, species: str, lx: float, z: float):
        x = C + lx
        m = spawn_monster(species_id=species, monster_id=f"t_{species}", x=x, z=z, y=self.world.sample_ground(x, z)[0], seed=5)
        m.special_cooldown_timer = 0.0
        return m


class TestTide(_FlatsCase):
    def test_the_tide_keeps_the_same_hours_and_never_jumps(self) -> None:
        self.assertEqual({flats.tide_at(h) for h in (10.0, 12.0, 14.0)}, {flats.LOW_TIDE})
        self.assertEqual({flats.tide_at(h) for h in (17.0, 22.0, 0.0, 7.0)}, {flats.HIGH_TIDE})
        levels = [flats.tide_at(i * 0.05) for i in range(481)]
        self.assertLess(max(abs(a - b) for a, b in zip(levels, levels[1:])), 0.05)
        self.assertEqual([flats.tide_phase(h) for h in (8.0, 12.0, 15.0, 23.0)], ["falling", "low", "rising", "high"])

    def test_the_basin_runs_beside_both_the_savannah_and_the_jungle(self) -> None:
        self.assertEqual(farshore.biome_at(C - 260.0, 40.0), "flats")
        self.assertEqual(farshore.biome_at(C - 290.0, 230.0), "flats")
        self.assertEqual(farshore.biome_at(C - 60.0, 40.0), "savannah")
        self.assertEqual(farshore.biome_at(C - 60.0, 230.0), "jungle")

    def test_only_the_basin_floods_and_its_border_stays_dry(self) -> None:
        xs, zs = np.meshgrid(np.linspace(farshore.X_MIN, farshore.X_MAX, 401), np.linspace(farshore.Z_MIN, farshore.Z_MAX, 301))
        inside, h = farshore.in_flats(xs, zs), farshore.terrain_height(xs, zs)
        edge = np.zeros_like(inside)
        edge[:, 1:] |= inside[:, 1:] != inside[:, :-1]
        edge[1:, :] |= inside[1:, :] != inside[:-1, :]
        self.assertGreater(float(h[edge].min()), 0.3)
        flats.set_hour(12.0)
        self.assertEqual(float(farshore.water_level(C, -100.0)), farshore.SEA_LEVEL)
        self.assertEqual(float(farshore.water_level(*farshore.PONDS[0][:2])), farshore.SEA_LEVEL)
        self.assertEqual(float(farshore.water_level(C - 260.0, 40.0)), flats.LOW_TIDE)
        self.assertFalse(farshore.in_flats(-40.0, 40.0))  # nor anywhere across the sea
        self.assertNotEqual(dominant_biome(-40.0, 40.0), "flats")

    def test_low_tide_is_walkable_and_the_channels_flood_before_the_mud(self) -> None:
        mud, channel = (C - 236.0, 32.0), (C + float(flats.trunk_lx(20.0)), 20.0)
        for hour, wet in ((12.0, (False, False)), (15.1, (False, True)), (20.0, (True, True))):
            flats.set_hour(hour)
            self.assertEqual(tuple(self.world.sample_ground(*p)[1] for p in (mud, channel)), wet, hour)
        for lx, z, _r, _top in flats.ISLANDS:
            self.assertFalse(self.world.sample_ground(C + lx, z)[1])
        flats.set_hour(12.0)
        for lx, z, _r in flats.ALL_POOLS:
            self.assertTrue(self.world.sample_ground(C + lx, z)[1])

    def test_wreck_decks_are_reached_from_high_water_only_by_water_walkers(self) -> None:
        lx, z, _yaw = flats.WRECKS[0]
        for hour, walking, reaches in ((12.0, False, False), (20.0, False, False), (20.0, True, True)):
            flats.set_hour(hour)
            player = ExplorerController(self.world)
            player.teleport(C + lx - 4.0, z, 90.0)
            player.water_walking = walking
            on_deck = False
            for _ in range(60):
                player.update_physics(DT, 1.0, 0.0, 90.0, sprint=False, jump=False)
                on_deck = on_deck or abs(player.y - flats.DECK_Y) < 0.05
            self.assertEqual(on_deck, reaches, (hour, walking, player.x - C, player.y))

    def test_ore_is_bared_by_the_ebb_and_pools_can_be_fished(self) -> None:
        dep = next(d for d in self.world.ore_deposits if d.id == "flats_pearl_1")
        flats.set_hour(20.0)
        ok, why = MiningSession().try_start(dep.x, dep.z, [dep], PlayerProfile(), tool_tier=4)
        self.assertFalse(ok)
        self.assertIn("under water", why)
        flats.set_hour(12.0)
        mining = MiningSession()
        self.assertTrue(mining.try_start(dep.x, dep.z, [dep], PlayerProfile(), tool_tier=4)[0])
        self.assertEqual(mining.pending_mineral.biome, "flats")
        lx, z, r = flats.POOLS[0]
        spot = (C + lx, z - r)
        self.assertIsNotNone(find_cast_target(*spot, 0.0, self.world))
        fishing = FishingSession()
        self.assertFalse(fishing.try_cast(*spot, 0.0, self.world, "DAY", PlayerProfile(), tool_tier=3)[0])
        self.assertTrue(fishing.try_cast(*spot, 0.0, self.world, "DAY", PlayerProfile(), tool_tier=4)[0])
        self.assertEqual(fishing.pending_species.biome, "flats")

    def test_no_camp_below_the_high_water_line(self) -> None:
        flats.set_hour(12.0)
        ok, why, _y = self.world.validate_camp_spot(C - 236.0, 32.0)
        self.assertFalse(ok)
        self.assertIn("tide", why)


class TestHunters(_FlatsCase):
    def _chase(self, species: str, hour: float) -> float:
        """How fast it closes on prey fleeing down the open flats."""
        flats.set_hour(hour)
        m = self.hunter(species, -236.0, 32.0)
        m.special_cooldown_timer = 99.0
        start = m.z
        for _ in range(40):
            m.update_ai(DT, m.x, m.z + 9.0, self.world)
        return (m.z - start) / (40 * DT)

    def test_lobsters_outpace_a_wader_but_nobody_on_dry_mud_or_sprinting_on_water(self) -> None:
        wet, dry = self._chase("reef_lobster", 20.0), self._chase("reef_lobster", 12.0)
        self.assertGreater(wet, SPRINT * WADE)
        self.assertLess(wet, SPRINT)
        self.assertLess(dry, 4.5)

    def test_every_special_can_be_walked_away_from_and_lands_if_it_is_not(self) -> None:
        flats.set_hour(20.0)
        for species, gap, control in (("reef_lobster", 2.6, "hold"), ("mud_crayfish", 5.0, "shove"),
                                      ("sea_scorpion", 3.6, None), ("trapjaw_worm", 4.0, None), ("tidemother", 9.0, "shove")):
            for flees in (False, True):
                m = self.hunter(species, -236.0, 32.0)
                px, pz, y0 = m.x, m.z + gap, flats.HIGH_TIDE  # a water walker, standing on the surface
                m.engaged = True
                m.is_burrowed = False  # a crayfish already out of its hole
                dealt, got, wound = 0, None, False
                for _ in range(70):
                    dmg = m.update_ai(DT, px, pz, self.world)
                    wound = wound or m.is_winding_up
                    if wound and flees:
                        px += SPRINT * DT
                    if dmg and wound:
                        dealt, got = dmg, m.pop_player_control()
                        self.assertLess(abs(m.y - y0), 1.5, species)  # the combat loop's reach
                        break
                    if wound and not m.is_winding_up and getattr(m, "ram_timer", 0.0) <= 0.0:
                        break
                self.assertTrue(wound, species)
                self.assertEqual(dealt > 0, not flees, (species, flees))
                if not flees:
                    self.assertEqual(got and got[0], control, species)

    def test_submerged_hunters_shrug_off_blows_until_they_come_up(self) -> None:
        flats.set_hour(20.0)
        m = self.hunter("reef_lobster", -236.0, 32.0)
        m.temperament = "passive"
        m.update_ai(DT, m.x + 30.0, m.z, self.world)
        self.assertTrue(m.is_submerged)
        hidden = m.take_damage(20, m.x + 1.0, m.z, knockback=0.0)[0]
        m.exposed_timer = 1.0
        self.assertGreater(m.take_damage(20, m.x + 1.0, m.z, knockback=0.0)[0], hidden * 2)

    def test_crayfish_heaves_its_mound_then_leaps_out_and_later_digs_back_in(self) -> None:
        flats.set_hour(12.0)
        m = self.hunter("mud_crayfish", -236.0, 32.0)
        home, px, pz = (m.x, m.z), m.x, m.z + 6.0
        m.update_ai(DT, m.x + 60.0, m.z, self.world)
        self.assertTrue(m.is_burrowed and m.is_lurking)
        stirred = 0
        for _ in range(40):
            self.assertEqual(m.update_ai(DT, px, pz, self.world), 0)  # nothing hurts before it is out in the open
            if m.is_burrowed:
                stirred += 1
                self.assertEqual((m.x, m.z), home)
            elif m.leap_timer <= 0.0:
                break
        self.assertGreaterEqual(stirred * DT, 0.4)
        self.assertGreater(m.z - home[1], 1.5)
        self.assertFalse(m.is_lurking)
        for _ in range(400):
            m.update_ai(DT, m.x, m.z, self.world, player_alive=False)
        self.assertTrue(m.is_burrowed)

    def test_crayfish_struck_in_its_burrow_comes_out_fighting(self) -> None:
        flats.set_hour(12.0)
        m = self.hunter("mud_crayfish", -236.0, 32.0)
        m.take_damage(3, m.x, m.z + 14.0)
        for _ in range(30):
            m.update_ai(DT, m.x, m.home_z + 14.0, self.world)
        self.assertFalse(m.is_burrowed)

    def test_crayfish_flicks_away_from_what_struck_it(self) -> None:
        flats.set_hour(12.0)
        m = self.hunter("mud_crayfish", -236.0, 32.0)
        m.is_burrowed = False
        px, pz = m.x, m.z - 1.4
        m.take_damage(3, px, pz)
        for _ in range(8):
            m.update_ai(DT, px, pz, self.world)
        self.assertGreater(math.hypot(m.x - px, m.z - pz), 4.5)

    def test_scorpion_left_by_the_ebb_makes_for_its_pool(self) -> None:
        lx, z, r = flats.POOLS[0]
        m = self.hunter("sea_scorpion", lx, z)
        flats.set_hour(12.0)
        m.x, m.z = C + lx, z + r + 6.0
        m.y = self.world.sample_ground(m.x, m.z)[0]
        for _ in range(600):
            m.update_ai(DT, m.x + 3.0, m.z, self.world)
        self.assertTrue(self.world.sample_ground(m.x, m.z)[1], math.hypot(m.x - C - lx, m.z - z))

    def test_worm_cannot_bite_through_rock(self) -> None:
        flats.set_hour(20.0)
        lx, z, r, _top = flats.ISLANDS[0]
        m = self.hunter("trapjaw_worm", lx, z + r + 5.0)
        for _ in range(60):
            self.assertEqual(m.update_ai(DT, C + lx, z, self.world), 0)
        self.assertFalse(m.is_out)

    def test_the_tidemothers_wave_breaks_on_an_island(self) -> None:
        flats.set_hour(20.0)
        lx, z, r, _top = flats.ISLANDS[0]
        m = self.hunter("tidemother", lx, z + r + 4.0)
        m.engaged = True
        wound = False
        for _ in range(45):
            dealt = m.update_ai(DT, C + lx, z, self.world)
            wound = wound or m.is_winding_up
            if wound and not m.is_winding_up:
                break
        self.assertTrue(wound)
        self.assertEqual((dealt, m.pop_player_control()), (0, None))

    def test_low_water_pens_the_tidemother_and_high_water_frees_her(self) -> None:
        for hour, follows in ((12.0, False), (20.0, True)):
            flats.set_hour(hour)
            m = self.hunter("tidemother", flats.PIT[0], flats.PIT[1])
            self.assertEqual(m.damage_scale < 1.0, not follows)
            m.special_cooldown_timer = 99.0
            m.engaged = True
            home = (m.x, m.z)
            for i in range(200):
                m.update_ai(DT, m.x, home[1] - 26.0, self.world)
            self.assertEqual(math.hypot(m.x - home[0], m.z - home[1]) > m.PEN_R, follows, hour)


class TestHold(unittest.TestCase):
    def test_a_grab_spares_water_walking_and_cannot_be_chained(self) -> None:
        fx = PlayerEffectManager()
        fx.apply_spell(SPELL_CATALOG["apprentice_water_walking"])
        self.assertTrue(fx.hold(1.5))
        self.assertTrue(fx.is_held and fx.is_water_walking)
        self.assertFalse(fx.hold(1.5))
        for _ in range(16):
            fx.tick(0.1)
        self.assertFalse(fx.is_held)
        self.assertFalse(fx.hold(1.5))
        for _ in range(40):
            fx.tick(0.1)
        self.assertTrue(fx.hold(1.5))


if __name__ == "__main__":
    unittest.main()
