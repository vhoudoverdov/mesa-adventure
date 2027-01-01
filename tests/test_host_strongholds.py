"""The Host's strongholds on the Far Shore: ground, rules, effects on the mainland war and saving."""
from __future__ import annotations

import json
import math
import unittest

from core import host_strongholds as hs
from core.frontier_outposts import FrontierOutpostsSim
from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, charter_world_pos
from core.host_war import HostWar
from core.war_table import SPECIES_CLASS
from world import farshore_data as far
from world import flats_data as flats

ALL = tuple(hs.STRONGHOLD_BY_ID)


def _wipe(holds: hs.Strongholds, sid: str) -> None:
    for slot, *_ in holds.roster(sid):
        holds.note_down(sid, slot)


def _raze(holds: hs.Strongholds, sid: str) -> None:
    _wipe(holds, sid)
    assert holds.raze(sid)


class TestStrongholdGround(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from world.overworld_data import WorldData

        cls.world = WorldData()
        cls.world.set_host_strongholds(hs.Strongholds().visual_snapshot())

    def test_forts_stand_level_dry_and_away_from_camp_landing_and_wildlife(self) -> None:
        flats.set_hour(0.0)                                  # high water
        animals = [(x, z) for _s, x, z, _f in (*far.WILDLIFE_SPAWNS, *far.JUNGLE_SPAWNS, *far.FLATS_SPAWNS)]
        herds = [p for homes in far.HERD_HOMES.values() for p in homes]
        nodes = [(x, z) for _i, _k, x, z, _s, _y in (*far.ORE_NODES, *far.HERB_NODES)]
        for spec in hs.STRONGHOLDS:
            x, z = spec.site.x, spec.site.z
            self.assertNotIn(spec.sid, OUTPOST_SITE_BY_ID)
            heights = [far.ground_fast(x + dx, z + dz) for dx in (-9, 0, 9) for dz in (-9, 0, 9)]
            self.assertLess(max(h for h, _w in heights) - min(h for h, _w in heights), 0.15, spec.sid)
            self.assertTrue(all(h > w + 0.3 for h, w in heights), spec.sid)
            self.assertGreater(math.dist((x, z), far.CAMP_CENTER), 60.0)
            self.assertGreater(math.dist((x, z), far.LANDING[:2]), 75.0)
            self.assertGreater(min(math.dist((x, z), (dx, dz)) for dx, dz, _f in far.DRAGON_SPAWNS), 45.0)
            self.assertGreater(min(math.dist((x, z), p) for p in (*animals, *herds)), 17.0, spec.sid)
            self.assertGreater(min(math.dist((x, z), p) for p in nodes), 15.0, spec.sid)

    def test_garrison_posts_patrols_and_totem_are_walkable(self) -> None:
        holds = hs.Strongholds()
        for spec in hs.STRONGHOLDS:
            spots = [p for _i, _s, p, _l in holds.roster(spec.sid)] + [hs.patrol_post(spec, 6, k) for k in range(6)]
            for p in spots:
                self.assertLess(math.dist(p, self.world.resolve_collisions(*p, player_radius=0.65)), 0.02, (spec.sid, p))
            self.assertIs(hs.nearest_stronghold(*charter_world_pos(spec.site)), spec)

    def test_walls_and_works_rise_and_fall_with_the_fort(self) -> None:
        holds = hs.Strongholds()
        full = len(self.world._stronghold_boxes)
        _raze(holds, "hs_pens")
        self.world.set_host_strongholds(holds.visual_snapshot())
        self.assertLess(len(self.world._stronghold_boxes), full)
        self.assertEqual(len(self.world._stronghold_paths), 3)
        self.world.set_host_strongholds(hs.Strongholds().visual_snapshot())
        self.assertEqual(len(self.world._stronghold_boxes), full)

    def test_the_pier_is_walked_dry_at_high_tide(self) -> None:
        flats.set_hour(0.0)
        site = hs.STRONGHOLD_BY_ID["hs_harbour"].site
        y, wet = self.world.sample_ground(*hs.local_to_world(site, 0.0, 20.0))
        self.assertFalse(wet)
        self.assertAlmostEqual(y, far.STRONGHOLD_PADS["hs_harbour"][2], places=3)


class TestStrongholdRules(unittest.TestCase):
    def test_neutral_while_all_four_stand(self) -> None:
        holds = hs.Strongholds()
        self.assertEqual((holds.muster(), holds.muster(grand=True)), (1.0, 1.0))
        self.assertFalse(any(holds.raid_lapses(str(i)) for i in range(500)))
        self.assertEqual(holds.to_dict(), {})
        self.assertNotIn("sh", HostWar().to_dict())

    def test_each_loss_eases_its_own_part_of_the_war(self) -> None:
        holds = hs.Strongholds()
        self.assertTrue(holds.sabotage("hs_harbour"))
        half = sum(holds.raid_lapses(str(i)) for i in range(2000)) / 2000
        _raze(holds, "hs_harbour")
        whole = sum(holds.raid_lapses(str(i)) for i in range(2000)) / 2000
        self.assertAlmostEqual(half, hs.RAID_LAPSE / 2, delta=0.04)
        self.assertAlmostEqual(whole, hs.RAID_LAPSE, delta=0.04)
        self.assertEqual(holds.muster(), 1.0)
        _raze(holds, "hs_foundry")
        self.assertAlmostEqual(holds.muster(), 0.80)
        self.assertAlmostEqual(holds.muster(grand=True), 0.75)
        _raze(holds, "hs_pens")
        self.assertAlmostEqual(holds.muster(), 0.70)
        self.assertFalse(holds.beasts)

    def test_razing_needs_a_dead_garrison_and_the_fort_comes_back(self) -> None:
        holds = hs.Strongholds()
        self.assertEqual(holds.raze("hs_pens"), "")
        _raze(holds, "hs_pens")
        st = holds.states["hs_pens"]
        self.assertEqual((st.status, holds.roster("hs_pens")), ("ruins", ()))
        self.assertEqual(holds.raze("hs_pens"), "")
        self.assertEqual(holds.hours_to_rebuild("hs_pens"), hs.REBUILD_HOURS)
        lines: list[str] = []
        while st.status == "ruins":
            lines += holds.step_hour()
        self.assertEqual(st.status, "camp")
        self.assertEqual(len(holds.roster("hs_pens")), 3)
        _wipe(holds, "hs_pens")
        self.assertIn("start again", holds.set_back("hs_pens"))
        self.assertEqual(st.status, "ruins")
        for _ in range(int(hs.REBUILD_HOURS)):
            lines += holds.step_hour()
        self.assertTrue(st.standing)
        self.assertEqual(len(lines), 1)
        self.assertEqual(len(holds.roster("hs_pens")), 8)

    def test_without_the_seat_the_others_rebuild_slowly_and_the_estimate_is_right(self) -> None:
        holds = hs.Strongholds()
        _raze(holds, "hs_harbour")
        for _ in range(30):
            holds.step_hour()
        _raze(holds, "hs_seat")
        want, hours = holds.hours_to_rebuild("hs_harbour"), 0
        self.assertGreater(want, 90)
        while not holds.states["hs_harbour"].standing:
            holds.step_hour()
            hours += 1
        self.assertAlmostEqual(hours, want, delta=1)

    def test_garrison_wears_down_then_musters_again(self) -> None:
        holds = hs.Strongholds()
        self.assertFalse(holds.note_down("hs_seat", 3))
        self.assertFalse(holds.note_down("hs_seat", 3))
        self.assertEqual(holds.defenders("hs_seat"), 7)
        for _ in range(int(hs.REMUSTER_HOURS)):
            holds.step_hour()
        self.assertEqual(holds.defenders("hs_seat"), 8)

    def test_sabotage_weakens_the_garrison_and_wears_off(self) -> None:
        holds = hs.Strongholds()
        before = [r[3] for r in holds.roster("hs_foundry")]
        self.assertTrue(all(lv >= 60 for lv in before))
        self.assertTrue(holds.sabotage("hs_foundry"))
        self.assertFalse(holds.sabotage("hs_foundry"))
        self.assertEqual([r[3] for r in holds.roster("hs_foundry")], [lv - hs.SABOTAGED_LEVELS for lv in before])
        self.assertAlmostEqual(holds.muster(), 0.90)
        for _ in range(int(hs.SABOTAGE_HOURS)):
            holds.step_hour()
        self.assertEqual(holds.states["hs_foundry"].status, "standing")

    def test_war_beasts_keep_the_size_of_the_band_and_are_known_to_the_war_table(self) -> None:
        for band in (("goblin", "orc", "orc"), ("ogre", "mage"), ("snow_wolf", "orc"), ("ghost", "ghost")):
            out = hs.war_beasts(band)
            self.assertEqual(len(out), len(band))
            self.assertTrue(all(sp in SPECIES_CLASS for sp in out))
        self.assertEqual(hs.war_beasts(("orc", "ogre", "orc")), ("orc", "thornback", "orc"))
        self.assertEqual(hs.war_beasts(("ghost",)), ("ghost",))

    def test_save_round_trip_and_bad_data(self) -> None:
        host = HostWar()
        holds = host.strongholds
        holds.sabotage("hs_foundry")
        holds.note_down("hs_seat", 2)
        _raze(holds, "hs_harbour")
        host.launch("cove_waypost", 9.0)
        back = HostWar.from_dict(json.loads(json.dumps(host.to_dict())))
        self.assertEqual(back.to_dict(), host.to_dict())
        self.assertEqual(back.fleet.strength, host.fleet.strength)
        self.assertLess(back.fleet.strength, 1.0)
        self.assertEqual(back.strongholds.states["hs_seat"].down, {2})
        for junk in (None, [], {"hs_pens": 3}, {"hs_pens": {"r": "x", "d": ["a", 99], "m": float("nan")}}):
            self.assertTrue(hs.Strongholds.from_dict(junk).states["hs_pens"].standing)


class TestStrongholdsInTheSim(unittest.TestCase):
    def _raids(self, razed: tuple[str, ...], seed: int) -> tuple[int, list[float]]:
        fo = FrontierOutpostsSim(seed=seed)
        holds = fo.host.strongholds
        strengths: list[float] = []
        last = 0
        for _hour in range(24 * 25):
            for sid in razed:
                holds.states[sid].razed_h = hs.REBUILD_HOURS
            fo.tick_hours(1.0)
            if fo.host.sent != last:
                last = fo.host.sent
                if fo.host.fleet is not None:
                    strengths.append(fo.host.fleet.strength)
        return fo.host.sent, strengths

    def test_razed_forts_mean_fewer_and_weaker_raids(self) -> None:
        calm = [self._raids(("hs_harbour", "hs_foundry"), s) for s in range(1, 5)]
        full = [self._raids((), s) for s in range(1, 5)]
        self.assertLess(sum(n for n, _ in calm), 0.85 * sum(n for n, _ in full))
        self.assertTrue(all(x == 1.0 for _n, xs in full for x in xs))
        self.assertTrue(all(x < 0.9 for _n, xs in calm for x in xs))

    def test_beasts_march_only_while_the_pens_stand(self) -> None:
        fo = FrontierOutpostsSim(seed=3)
        fo.host.launch("dwarven_approach", 9.0)
        self.assertTrue(fo.host.fleet.beasts)
        _raze(fo.host.strongholds, "hs_pens")
        fo.host.launch("dwarven_approach", 9.0)
        self.assertFalse(fo.host.fleet.beasts)

    def test_map_lists_only_what_was_found(self) -> None:
        from core.host_strongholds import Strongholds

        holds = Strongholds()
        self.assertEqual(holds.map_rows(), [])
        for sid in ("hs_harbour", "hs_foundry", "hs_pens"):
            holds.states[sid].scouted = True
        holds.states["hs_foundry"].sab_h, holds.states["hs_pens"].razed_h = 19.5, 90.0
        rows = holds.map_rows()
        self.assertEqual([(r[0], r[1], r[3]) for r in rows], [
            ("Blackwater Harbour", "Standing", "standing"), ("Cinderjaw Foundry", "Sabotaged, 20h", "sabotaged"),
            ("Thornmaw Pens", "Razed", "ruins")])
        self.assertIn(f"{holds.hours_to_rebuild('hs_pens')}h", rows[2][2])

    def test_castle_lists_only_what_was_found(self) -> None:
        holds = hs.Strongholds()
        self.assertEqual(len(holds.rows()), 1)
        spec = hs.STRONGHOLDS[1]
        self.assertIs(holds.sight(spec.site.x + 30.0, spec.site.z), spec)
        self.assertIsNone(holds.sight(spec.site.x + 30.0, spec.site.z))
        self.assertIn(spec.site.name, holds.rows()[0][0])


if __name__ == "__main__":
    unittest.main()
