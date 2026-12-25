"""Blood Moon: calendar clock, spawn rolls, level band, red sky blend, persistence and explorer skirmishes."""
from __future__ import annotations

import math
import random
import unittest

from core import blood_moon as bm
from core.blood_moon import BloodMoonSim, SpawnRequest


def _sim(seed: int = 5, nights: int = 1) -> BloodMoonSim:
    sim = BloodMoonSim(rng=random.Random(seed))
    sim.nights_until = nights
    return sim


def _into_night(sim: BloodMoonSim) -> None:
    """A full day, then dusk: the moon (if due) rises."""
    sim.update(12.0, 0.0)
    sim.update(18.1, 0.1)


class FakeMonster:
    def __init__(self, mid: str, x: float, z: float, level: int, family: str = "undead", alive: bool = True) -> None:
        self.id, self.x, self.z, self.level = mid, x, z, level
        self.family, self.alive, self.removed = family, alive, False
        self.is_player_ally = self.is_summoned = False
        self.species_id = "skeleton"
        self.temperament, self._initial_facing_deg, self._spawn_seed = "aggressive", 0.0, 0


class TestClock(unittest.TestCase):
    def test_intensity_ramps_and_zero_by_day(self) -> None:
        self.assertEqual(bm.moon_intensity(12.0), 0.0)
        self.assertEqual(bm.moon_intensity(6.0), 0.0)
        self.assertLess(bm.moon_intensity(18.2), 0.2)
        self.assertEqual(bm.moon_intensity(22.0), 1.0)
        self.assertEqual(bm.moon_intensity(2.0), 1.0)
        self.assertGreater(bm.moon_intensity(5.0), 0.0)
        self.assertLess(bm.moon_intensity(5.0), 1.0)

    def test_moon_rises_only_when_due_and_only_at_night(self) -> None:
        sim = _sim(nights=2)
        _into_night(sim)
        self.assertFalse(sim.active)           # first night: not yet
        sim.update(12.0, 0.0)                   # day passes
        sim.update(18.1, 0.1)
        self.assertTrue(sim.active)
        self.assertEqual(sim.intensity, bm.moon_intensity(18.1))
        sim.update(7.0, 0.0)                    # dawn ends it
        self.assertFalse(sim.active)
        self.assertEqual(sim.intensity, 0.0)
        self.assertGreaterEqual(sim.nights_until, bm.MIN_GAP_NIGHTS)
        self.assertLessEqual(sim.nights_until, bm.MAX_GAP_NIGHTS)

    def test_starting_the_game_at_night_does_not_trigger_until_a_day_was_seen(self) -> None:
        sim = _sim(nights=1)
        sim.update(23.0, 0.1)
        self.assertFalse(sim.active)

    def test_dusk_and_dawn_notices_queue_chat_and_chronicle(self) -> None:
        sim = _sim()
        _into_night(sim)
        chat = sim.pop_chat()
        self.assertEqual(chat[0][0], "system")
        self.assertTrue(any(k == "say" and h in bm.WANDERER_HANDLES for k, h, _ in chat))
        self.assertEqual(len(sim.pop_chronicle()), 1)
        sim.update(7.0, 0.0)
        self.assertTrue(any(k == "system" for k, _, _ in sim.pop_chat()))

    def test_spawn_rolls_are_gentle_seeded_and_reload_stable(self) -> None:
        def night(sim: BloodMoonSim) -> list[SpawnRequest]:
            out: list[SpawnRequest] = []
            sim.update(12.0, 0.0)
            sim.update(18.1, 0.0)
            tod = 19.6
            while tod < 29.5:                   # 10 game hours of full moon, in 0.1h frames
                out += sim.update(tod % 24.0, 0.1)
                tod += 0.1
            return out

        a, b = night(_sim(seed=1)), night(_sim(seed=999))
        self.assertEqual(a, b)                  # seeded by serial + attempt, not by the RNG instance
        packs = len(a)
        self.assertGreater(packs, 2)
        self.assertLess(packs, 26)              # steady trickle (~50 attempts at 30%), never a flood
        self.assertTrue(all(1 <= len(r.species) <= 3 for r in a))
        self.assertTrue(all(s in dict(bm.SPECIES_WEIGHTS) for r in a for s in r.species))
        ids = {r.monster_id(i) for r in a for i in range(len(r.species))}
        self.assertEqual(len(ids), sum(len(r.species) for r in a))   # unique, prefixed ids
        self.assertTrue(all(i.startswith(bm.SPAWN_ID_PREFIX) for i in ids))

    def test_no_spawns_while_the_red_is_still_fading_in_or_when_inactive(self) -> None:
        sim = _sim(nights=5)
        self.assertEqual(sim.update(23.0, 5.0), [])
        sim = _sim()
        _into_night(sim)
        self.assertEqual(sim.update(18.1, 8.0), [])   # intensity < 0.5

    def test_persistence_round_trip(self) -> None:
        sim = _sim()
        _into_night(sim)
        sim.note_spawned(3)
        data = sim.to_dict()
        other = BloodMoonSim(rng=random.Random(1))
        other.load_dict(data)
        self.assertEqual(other.to_dict(), data)
        other.load_dict("garbage")
        other.load_dict({"serial": "x"})
        self.assertEqual(other.to_dict(), data)


class TestLevelBand(unittest.TestCase):
    def test_band_follows_nearby_wild_monsters_only(self) -> None:
        ms = [
            FakeMonster("a", 10, 10, 12),
            FakeMonster("b", 20, 5, 18),
            FakeMonster("far", 900, 900, 60),
            FakeMonster("crit", 12, 12, 1, family="critter"),
            FakeMonster("world_boss_ogre", 14, 14, 70),
            FakeMonster("bloodmoon~1_1_0", 11, 11, 3),
            FakeMonster("dead", 11, 9, 40, alive=False),
        ]
        self.assertEqual(bm.local_level_band(ms, 12.0, 10.0), (12, 18))
        self.assertIsNone(bm.local_level_band([], 0.0, 0.0))

    def test_pick_level_stays_inside_the_band(self) -> None:
        for roll in (0.0, 0.3, 0.999, 1.0):
            lvl = bm.pick_level((12, 18), roll)
            self.assertTrue(12 <= lvl <= 18)
        self.assertIsNone(bm.pick_level(None, 0.5))


class TestSkyBlend(unittest.TestCase):
    def test_red_blend_is_neutral_at_zero_and_red_at_one(self) -> None:
        from world.atmosphere import apply_blood_moon, sample_sky_state

        st = sample_sky_state(23.0)
        self.assertIs(apply_blood_moon(st, 0.0), st)
        red = apply_blood_moon(st, 1.0)
        self.assertGreater(red.horizon[0], red.horizon[2] * 3)
        self.assertGreater(red.fog_rgb[0], red.fog_rgb[2])
        self.assertGreater(red.sun_rgb[0], st.sun_rgb[0])
        mid = apply_blood_moon(st, 0.5)
        self.assertTrue(st.horizon[0] < mid.horizon[0] < red.horizon[0])
        self.assertLessEqual(max(red.zenith + red.mid_sky + red.horizon + red.fog_rgb), 255.0)


class TestEcologyAndEmergence(unittest.TestCase):
    def test_blood_moon_kills_never_earn_respawn_tickets(self) -> None:
        from core.ecology import MONSTER_POOL, EcologySim

        species = next(iter(MONSTER_POOL))        # any ecological species: the id prefix alone must exempt it

        def kill(mid: str) -> int:
            eco = EcologySim()
            dead = FakeMonster(mid, 5.0, 5.0, 3, alive=False)
            dead.species_id = species
            dead.home_x, dead.home_z = 5.0, 5.0
            eco.sync_kills([dead])
            return len(eco.tickets)

        self.assertGreater(kill("wild_1"), 0)      # control: a normal wild kill queues a respawn
        self.assertEqual(kill("bloodmoon~1_1_0"), 0)

    def test_emergence_owns_and_persists_the_sim(self) -> None:
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=11)
        em.blood_moon.serial = 4
        em.blood_moon.nights_until = 9
        data = em.to_dict()
        self.assertEqual(data["blood_moon"]["serial"], 4)
        em2 = EmergenceManager(seed=11)
        em2.load_dict(data)
        self.assertEqual(em2.blood_moon.serial, 4)
        self.assertEqual(em2.blood_moon.nights_until, 9)


class TestExplorerSkirmish(unittest.TestCase):
    def setUp(self) -> None:
        from assets.monsters import spawn_monster
        from assets.npcs.mmo_sim import MMOSimulator
        from world.overworld_data import WorldData

        self.world = WorldData()
        self.mmo = MMOSimulator(self.world, seed=3)
        self.sp = self.mmo.players[0]
        self.sp.state, self.sp.state_timer, self.sp.state_duration = "idle", 0.0, 99.0
        self.px, self.pz = self.sp.x + 20.0, self.sp.z
        gy, _ = self.world.sample_ground(self.sp.x + 6.0, self.sp.z)
        self.foe = spawn_monster("skeleton", "bloodmoon~1_1_0", self.sp.x + 6.0, self.sp.z, y=gy, level=8)
        self.foe.engaged = False

    def test_explorer_walks_up_swings_and_fells_the_undead(self) -> None:
        start = math.hypot(self.foe.x - self.sp.x, self.foe.z - self.sp.z)
        saw_swing = False
        for _ in range(900):                       # 45 s of 20 Hz frames
            self.mmo.update(0.05, self.px, self.pz, "night")
            self.mmo.update_skirmishes([self.foe], 0.05, self.px, self.pz)
            saw_swing |= self.sp.fight_swing
            if not self.foe.alive:
                break
        self.assertTrue(saw_swing)
        self.assertFalse(self.foe.alive)
        self.assertLess(math.hypot(self.foe.x - self.sp.x, self.foe.z - self.sp.z), start)

    def test_ordinary_monsters_and_far_explorers_are_ignored(self) -> None:
        from assets.monsters import spawn_monster

        gy, _ = self.world.sample_ground(self.sp.x + 4.0, self.sp.z)
        wild = spawn_monster("skeleton", "wild_skeleton", self.sp.x + 4.0, self.sp.z, y=gy)
        self.mmo.update_skirmishes([wild], 0.05, self.px, self.pz)
        self.assertEqual(self.sp.skirmish_timer, 0.0)
        self.mmo.update_skirmishes([self.foe], 0.05, self.sp.x + 500.0, self.sp.z)   # player far away
        self.assertEqual(self.sp.skirmish_timer, 0.0)

    def test_skirmish_releases_the_explorer_when_the_foe_is_gone(self) -> None:
        self.mmo.update_skirmishes([self.foe], 0.05, self.px, self.pz)
        self.assertGreater(self.sp.skirmish_timer, 0.0)
        self.foe.removed = True
        for _ in range(30):
            self.mmo.update(0.05, self.px, self.pz, "night")
            self.mmo.update_skirmishes([self.foe], 0.05, self.px, self.pz)
        self.assertEqual(self.sp.skirmish_timer, 0.0)
        self.assertFalse(self.sp.fight_swing)


if __name__ == "__main__":
    unittest.main()
