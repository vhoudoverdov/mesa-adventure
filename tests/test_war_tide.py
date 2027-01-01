"""The tide of the war: what moves the front, the march on the Hollow Throne, the peace, the next warlord, and saving."""
from __future__ import annotations

import json
import math
import unittest

from core import crown_invasion as ci
from core import war_tide as wt
from core.frontier_outposts import FrontierOutpostsSim
from core.host_strongholds import STRONGHOLD_BY_ID
from core.host_war import HostWar
from core.war_table import GARRISON, RAIDERS, SPECIES_CLASS, WarTableAI
from tests.test_crown_invasion import _finish, _land, _sim
from world import farshore_data as far


def _ready_to_march(fo: FrontierOutpostsSim) -> ci.Invasion:
    iv = _land(fo)
    iv.tier, iv.chest, iv.attack = 5, 9000.0, None
    fo.host.tide.front = 70.0
    return iv


def _conquer(fo: FrontierOutpostsSim) -> ci.Invasion:
    iv = _ready_to_march(fo)
    battle = iv.build_march(fo)
    assert iv.begin_march(fo, battle)
    _finish(battle, GARRISON)
    assert iv.settle(fo).won
    return iv


class TestFront(unittest.TestCase):
    def test_drifts_to_the_middle_and_stays_in_bounds(self) -> None:
        t = wt.WarTide()
        t.move(500.0)
        self.assertEqual(t.front, 100.0)
        t.move(-500.0)
        self.assertEqual(t.front, -100.0)
        t.front = 1.0
        for _ in range(60):
            t.step_hour(1, known=True)
        self.assertEqual(t.front, 0.0)

    def test_phases_are_told_once_and_do_not_flicker(self) -> None:
        t = wt.WarTide()
        t.front = 31.0
        t.step_hour(1, known=True)
        self.assertEqual((t.phase, len(t.news)), (2, 1))
        for front in (29.0, 31.0, 28.0, 30.5):
            t.front = front
            t.step_hour(1, known=True)
        self.assertEqual((t.phase, len(t.news)), (2, 1))
        t.front = 20.0
        t.step_hour(1, known=True)
        self.assertEqual(t.phase, 1)
        for front, phase in ((-31.0, 0), (-27.0, 0), (-10.0, 1), (90.0, 3), (-90.0, 0)):
            t.front = front
            t.step_hour(1, known=True)
            self.assertEqual(t.phase, phase, front)
        t = wt.WarTide()
        t.front = 80.0
        t.step_hour(1, known=False)
        self.assertEqual(t.news, [])

    def test_deeds_on_the_far_shore_move_it(self) -> None:
        h = HostWar()
        h.strongholds.sabotage("hs_pens")
        self.assertEqual(h.tide.front, wt.SABOTAGED)
        for sid, gain in (("hs_pens", wt.RAZED), ("hs_seat", wt.RAZED_SEAT)):
            before = h.tide.front
            h.strongholds.states[sid].down = set(range(8))
            self.assertTrue(h.strongholds.raze(sid))
            self.assertAlmostEqual(h.tide.front - before, gain)
        before = h.tide.front
        h.strongholds.states["hs_pens"].razed_h = 0.5
        h.strongholds.step_hour()
        self.assertAlmostEqual(h.tide.front - before, wt.REBUILT)
        again = HostWar.from_dict(json.loads(json.dumps(h.to_dict())))
        before = again.tide.front
        again.strongholds.sabotage("hs_harbour")
        self.assertAlmostEqual(again.tide.front - before, wt.SABOTAGED)      # still wired after loading

    def test_raids_and_landings_move_it(self) -> None:
        fo = _sim()
        fo.host.launch("fen_causeway", 9.0)
        f = fo.host.fleet
        f.sea_done = f.sea_total
        fo.beat_host_wave()
        self.assertEqual(fo.host.tide.front, 0.0)
        fo.beat_host_wave()
        self.assertEqual(fo.host.tide.front, wt.FORCE_TURNED)
        fo = _sim()
        _land(fo)
        self.assertEqual(fo.host.tide.front, wt.LANDED)

    def test_it_never_makes_a_raid_harder_and_waits_for_the_player(self) -> None:
        for front, stirred, want in ((-100.0, True, 1.0), (0.0, True, 1.0), (90.0, False, 1.0), (40.0, True, 0.95), (90.0, True, 0.90)):
            h = HostWar()
            h.tide.front, h.invasion.landings = front, int(stirred)
            h.launch("fen_causeway", 9.0)
            self.assertAlmostEqual(h.fleet.muster, want, msg=str((front, stirred)))

    def test_the_king_pays_more_when_it_goes_badly(self) -> None:
        fo = _sim()
        normal = fo.host.invasion.income(fo)
        fo.host.tide.front = -50.0
        self.assertAlmostEqual(fo.host.invasion.income(fo), normal * wt.LEVY)


class TestMarch(unittest.TestCase):
    def test_every_need_is_checked(self) -> None:
        fo = _sim()
        iv = _ready_to_march(fo)
        self.assertTrue(iv.can_march(fo))
        tide = fo.host.tide
        for obj, name, bad in ((tide, "front", 59.0), (iv, "tier", 3), (iv, "chest", 100.0), (iv, "cooldown_h", 2.0),
                               (iv, "attack", ci.Attack(1)), (iv, "army", iv.army[:5]), (tide, "peace_h", 5.0), (fo.host, "charted", False)):
            good = getattr(obj, name)
            setattr(obj, name, bad)
            self.assertFalse(iv.can_march(fo), name)
            self.assertFalse(iv.begin_march(fo, object()), name)
            setattr(obj, name, good)
        self.assertTrue(iv.can_march(fo))

    def test_the_stronghold_a_warlord_leans_on_counts_double(self) -> None:
        fo = _sim()
        iv = _ready_to_march(fo)

        def foes() -> int:
            return sum(u.cls.points for u in iv.build_march(fo).units if u.side == RAIDERS)

        full = foes()
        self.assertTrue(any(u.name == "Gorrak Tidebreaker" for u in iv.build_march(fo).units))
        states = fo.host.strongholds.states
        states["hs_foundry"].razed_h = 50.0
        other = foes()
        states["hs_foundry"].razed_h, states["hs_harbour"].razed_h = 0.0, 50.0
        self.assertLess(foes(), other)
        self.assertLess(other, full)
        states["hs_seat"].razed_h = 50.0
        self.assertFalse(iv.build_march(fo).altar_aura)

    def test_victory_scatters_the_host(self) -> None:
        fo = _sim()
        fo.host.launch("fen_causeway", 9.0)
        iv = _conquer(fo)
        host = fo.host
        self.assertTrue(host.tide.peace)
        self.assertEqual(host.tide.fallen, ["gorrak"])
        self.assertIsNone(host.fleet)
        self.assertTrue(iv.held)
        self.assertTrue(all(st.status == "ruins" for st in host.strongholds.states.values()))
        self.assertTrue(all(row[1] == "Abandoned" for row in host.strongholds.map_rows()))
        self.assertIn(wt.CAIRN_ID, host.visual_snapshot())
        self.assertFalse(iv.can_march(fo))

    def test_defeat_keeps_the_beachhead(self) -> None:
        fo = _sim()
        iv = _ready_to_march(fo)
        battle = iv.build_march(fo)
        iv.begin_march(fo, battle)
        next(u for u in battle.units if u.source == "troop").strength = 0
        n = len(iv.army)
        _finish(battle, RAIDERS)
        self.assertFalse(iv.settle(fo).won)
        self.assertEqual((iv.tier, len(iv.army), iv.cooldown_h), (5, n - 1, ci.RETRY_HOURS))
        self.assertEqual(fo.host.tide.front, 70.0 + wt.THRONE_LOST)
        self.assertFalse(fo.host.tide.peace)
        self.assertIsNone(iv.settle(fo))

    def test_a_march_cut_short_is_finished_from_the_save(self) -> None:
        fo = _sim()
        iv = _ready_to_march(fo)
        iv.begin_march(fo, iv.build_march(fo))
        again = FrontierOutpostsSim(seed=5)
        again.load_dict(json.loads(json.dumps(fo.to_dict())))
        iv = again.host.invasion
        self.assertTrue(iv.marching)
        iv.step_hour(again)
        self.assertEqual((iv.battle, iv.marching, iv.tier), (None, False, 5))
        self.assertTrue(again.host.tide.peace or iv.cooldown_h > 0.0)


class TestPeace(unittest.TestCase):
    def test_no_fleet_sails_and_no_castle_march_gathers(self) -> None:
        from core.emergence import EmergenceManager

        em = EmergenceManager()
        fo = em.frontier_outposts
        fo.host.charted = True
        fo.host.scatter()
        fo.host.tide.peace_h = wt.PEACE_HOURS
        raids = 0
        for h in range(int(wt.PEACE_HOURS) - 2):
            em.tick_game_hours(1.0)
            self.assertIsNone(fo.host.fleet)
            self.assertIsNone(fo.crown.march)
            raids += any(st.skirmish is not None and st.skirmish.kind == "raid_assault" and st.skirmish.grand_siege
                         for st in fo.states.values())
        self.assertEqual(raids, 0)
        self.assertTrue(fo.host.tide.peace)
        self.assertTrue(all(st.status == "ruins" for st in fo.host.strongholds.states.values()))

    def test_a_new_warlord_rises_with_camps_and_a_warning(self) -> None:
        fo = _sim()
        iv = _conquer(fo)
        news: list[str] = []
        for _ in range(int(wt.PEACE_HOURS)):
            iv.step_hour(fo)
            self.assertIsNone(iv.attack)
            news += fo.host.step_tide(fo)
        tide = fo.host.tide
        self.assertEqual(len(news), 2)
        self.assertIn("Fires have been seen", news[0])
        self.assertIn(tide.warlord.full, news[1])
        self.assertNotEqual(tide.warlord_id, "gorrak")
        self.assertEqual((tide.peace, tide.front, tide.rank), (False, 0.0, 1))
        self.assertTrue(all(st.status == "camp" for st in fo.host.strongholds.states.values()))
        self.assertGreater(iv.next_attack_h, 0.0)
        for st in fo.host.strongholds.states.values():
            st.razed_h = 0.0
        plain = HostWar().strongholds
        self.assertEqual(fo.host.strongholds.roster("hs_pens")[0][3], plain.roster("hs_pens")[0][3] + 1)

    def test_every_warlord_gets_a_turn_and_none_twice_running(self) -> None:
        for seed in range(6):
            t, seen = wt.WarTide(), []
            for _ in range(9):
                seen.append(t.warlord_id)
                t.win()
                while not t.step_hour(seed, known=True):
                    pass
            self.assertEqual(set(seen[:4]), set(wt.WARLORD_BY_ID))
            self.assertTrue(all(a != b for a, b in zip(seen, seen[1:])))
            self.assertEqual(t.rank, 3)

    def test_warlords_are_well_formed(self) -> None:
        for w in wt.WARLORDS:
            self.assertIn(w.leans_on, STRONGHOLD_BY_ID)
            self.assertTrue(all(s in SPECIES_CLASS for s in w.band))
            fo = _sim()
            iv = _ready_to_march(fo)
            fo.host.tide.warlord_id = w.wid
            battle = iv.build_march(fo)
            self.assertIn(WarTableAI.play_out(battle), (GARRISON, RAIDERS))


class TestSavingAndTelling(unittest.TestCase):
    def test_round_trip_and_bad_data(self) -> None:
        self.assertEqual(wt.WarTide().to_dict(), {})
        fo = _sim()
        _conquer(fo)
        fo.host.tide.peace_h = 100.5
        again = HostWar.from_dict(json.loads(json.dumps(fo.host.to_dict())))
        self.assertEqual(again.to_dict(), fo.host.to_dict())
        self.assertTrue(again.strongholds.idle)
        self.assertEqual(again.strongholds.boost, 1)
        for bad in (None, [], {"f": "x", "p": 99, "h": float("nan"), "x": [1, "nobody"], "w": ["gorrak"], "n": 4}):
            self.assertEqual(wt.WarTide.from_dict(bad).warlord_id, "gorrak")

    def test_rows_offer_the_march_only_at_the_banner(self) -> None:
        from core.crown_view import court_view

        fo = _sim()
        iv = _ready_to_march(fo)

        def march(**kw) -> list[bool]:
            return [b[3] for row in court_view(fo, **kw)["tabs"]["invasion"]["rows"] for b in row[2] if b[1] == "march"]

        self.assertEqual((march(), march(at_banner=True)), ([], [True]))
        self.assertIn("The Host is reeling (+70)", court_view(fo)["tabs"]["invasion"]["rows"][0][0])
        iv.tier = 2
        self.assertEqual(march(at_banner=True), [False])
        iv.tier = 5
        _finish(b := iv.build_march(fo), GARRISON)
        iv.begin_march(fo, b)
        iv.settle(fo)
        self.assertEqual(march(at_banner=True), [])
        self.assertIn("Peace, day 1", court_view(fo)["tabs"]["invasion"]["rows"][0][0])

    def test_cairn_stands_on_level_ground_and_can_be_walked_round(self) -> None:
        from world.overworld_data import WorldData

        x, z = far.CAIRN_POS
        ys = [far.ground_fast(x + a, z + b)[0] for a in (-1.2, 0.0, 1.2) for b in (-1.2, 0.0, 1.2)]
        self.assertLess(max(ys) - min(ys), 0.45)
        self.assertGreater(min(math.dist((x, z), s[1:3]) for s in far.SCENERY), 3.0)
        world, host = WorldData(), HostWar()
        world.set_host_strongholds(host.visual_snapshot())
        self.assertEqual(world.resolve_collisions(x, z, player_radius=0.35), (x, z))
        host.scatter()
        world.set_host_strongholds(host.visual_snapshot())
        self.assertGreater(math.dist((x, z), world.resolve_collisions(x + 0.2, z, player_radius=0.35)), 1.2)
        self.assertEqual(world.resolve_collisions(*far.LANDING[:2], player_radius=0.35), far.LANDING[:2])


if __name__ == "__main__":
    unittest.main()
