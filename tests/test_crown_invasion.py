"""The Crown's invasion of the Far Shore: war chest, army, landing, beachhead, its effects and saving."""
from __future__ import annotations

import json
import math
import unittest

from core import crown_invasion as ci
from core.currency import Currency
from core.frontier_outposts import FrontierOutpostsSim
from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, charter_world_pos, local_to_world
from core.war_table import GARRISON, RAIDERS, WarTableAI
from world import farshore_data as far

PORT = ci.PORT_ID
OTHER = "fen_causeway"


def _sim(troops: dict[str, int] | None = None) -> FrontierOutpostsSim:
    """Two chartered tier 5 forts with full barracks, and a player who knows the Host."""
    fo = FrontierOutpostsSim(seed=5)
    fo.host.charted = True
    for i, sid in enumerate((PORT, OTHER)):
        st = fo.states[sid]
        st.stage, st.tier, st.control, st.skirmish = "thriving_post", 5, 80.0, None
        h = fo.holdings.add_charter(sid, i + 1)
        for unit, n in (troops or {"shieldwall": 3, "crossbowman": 2, "ballista": 1}).items():
            h.set_strengths(unit, [10] * n)
    return fo


def _ready(fo: FrontierOutpostsSim, n: int = 8) -> ci.Invasion:
    iv = fo.host.invasion
    iv.chest = 8000.0
    for i in range(n):
        ok, why = iv.muster(fo, (PORT, OTHER)[i % 2])
        assert ok, why
    return iv


def _finish(battle, winner: str) -> None:
    battle.winner, battle.reason = winner, "test"


def _land(fo: FrontierOutpostsSim) -> ci.Invasion:
    iv = _ready(fo)
    battle = iv.build_landing(fo)
    assert iv.begin(fo, battle)
    _finish(battle, GARRISON)
    assert iv.settle(fo).won
    return iv


def _regiments(fo: FrontierOutpostsSim) -> int:
    return sum(h.total_troops for h in fo.holdings.forts.values())


class TestGround(unittest.TestCase):
    def test_beachhead_is_level_dry_and_clear_of_everything(self) -> None:
        b = ci.BEACHHEAD
        self.assertNotIn(b.site_id, OUTPOST_SITE_BY_ID)
        heights = [far.ground_fast(b.x + dx, b.z + dz)[0] for dx in (-9, 0, 9) for dz in (-9, 0, 9)]
        self.assertLess(max(heights) - min(heights), 0.15)
        self.assertGreater(min(heights), far.SEA_LEVEL + 0.5)
        animals = [(x, z) for _s, x, z, _f in far.WILDLIFE_SPAWNS] + [d[:2] for d in far.DRAGON_SPAWNS]
        self.assertGreater(min(math.dist((b.x, b.z), p) for p in animals), 28.0)
        self.assertGreater(far.stronghold_distance(b.x, b.z), 100.0)
        self.assertGreater(math.dist((b.x, b.z), far.LANDING[:2]), 35.0)
        for _k, x, z, _s, _y in far.SCENERY:
            self.assertGreater(math.dist((b.x, b.z), (x, z)), far.STRONGHOLD_PAD_RADIUS)

    def test_posts_and_banner_are_walkable_at_every_tier(self) -> None:
        from world.overworld_data import WorldData

        world, fo = WorldData(), _sim()
        iv = fo.host.invasion
        for tier in range(2, 6):
            iv.tier = tier
            world.set_host_strongholds(fo.host.visual_snapshot())
            for p in [local_to_world(ci.BEACHHEAD, x, z) for x, z, _f in ci.POSTS] + [charter_world_pos(ci.BEACHHEAD)]:
                self.assertLess(math.dist(p, world.resolve_collisions(*p, player_radius=0.35)), 0.02, (tier, p))
        iv.tier = 0
        world.set_host_strongholds(fo.host.visual_snapshot())
        x, z = local_to_world(ci.BEACHHEAD, -0.6, 0.8)
        self.assertEqual(world.resolve_collisions(x, z, player_radius=0.35), (x, z))


class TestChestAndArmy(unittest.TestCase):
    def test_nothing_happens_until_the_host_is_known(self) -> None:
        fo = _sim()
        fo.host.charted = False
        iv = fo.host.invasion
        iv.step_hour(fo)
        self.assertEqual((iv.chest, iv.to_dict()), (0.0, {}))
        self.assertEqual(len(iv.rows(fo)), 1)
        fo.host.charted = True
        iv.step_hour(fo)
        self.assertAlmostEqual(iv.chest, iv.income(fo))
        self.assertGreater(iv.chest, 0.0)

    def test_gifts_are_taken_from_the_purse(self) -> None:
        iv, purse = ci.Invasion(), Currency(ci.GIFT + 1)
        self.assertTrue(iv.give(purse)[0])
        self.assertEqual((purse.total_copper, iv.chest), (1, ci.GIFT))
        self.assertFalse(iv.give(purse)[0])
        self.assertEqual((purse.total_copper, iv.chest), (1, ci.GIFT))

    def test_mustered_regiments_leave_their_fort_and_come_back(self) -> None:
        fo = _sim()
        iv, before = fo.host.invasion, _regiments(fo)
        defence = fo.holdings.defense_bonus(PORT, 5)
        iv.muster(fo, PORT)
        iv.muster(fo, PORT)
        self.assertEqual(_regiments(fo), before - 2)
        self.assertLess(fo.holdings.defense_bonus(PORT, 5), defence)
        self.assertTrue(iv.dismiss(fo, 0)[0])
        self.assertEqual((_regiments(fo), len(iv.army)), (before - 1, 1))
        self.assertFalse(iv.dismiss(fo, 7)[0])

    def test_one_regiment_always_stays_and_the_ships_fill_up(self) -> None:
        fo = _sim({"militia": 2})
        iv = fo.host.invasion
        self.assertTrue(iv.muster(fo, PORT)[0])
        self.assertFalse(iv.muster(fo, PORT)[0])
        fo = _sim()
        iv = _ready(fo, ci.ARMY_CAP)
        self.assertFalse(iv.muster(fo, PORT)[0])

    def test_unpaid_regiments_go_home_and_none_vanish(self) -> None:
        fo = _sim()
        iv = _ready(fo, 4)
        before = _regiments(fo) + len(iv.army)
        iv.chest, iv.income = 0.0, lambda _fo: 0.0
        for _ in range(int(ci.UNPAID_HOURS)):
            iv.step_hour(fo)
        self.assertEqual(len(iv.army), 3)
        self.assertEqual(_regiments(fo) + len(iv.army), before)


class TestLanding(unittest.TestCase):
    def test_every_need_is_checked(self) -> None:
        fo = _sim()
        iv = _ready(fo)
        self.assertTrue(iv.can_land(fo))
        for change, undo in (
            (lambda: setattr(iv, "chest", 10.0), lambda: setattr(iv, "chest", 8000.0)),
            (lambda: setattr(fo.states[PORT], "tier", 4), lambda: setattr(fo.states[PORT], "tier", 5)),
            (lambda: setattr(iv, "cooldown_h", 3.0), lambda: setattr(iv, "cooldown_h", 0.0)),
            (lambda: setattr(fo.states[PORT], "stage", "raider_camp"), lambda: setattr(fo.states[PORT], "stage", "thriving_post")),
        ):
            change()
            self.assertFalse(iv.can_land(fo))
            self.assertFalse(iv.begin(fo, object()))
            undo()
        iv.army = iv.army[: ci.MIN_ARMY - 1]
        self.assertFalse(iv.can_land(fo))

    def test_razed_strongholds_make_it_easier(self) -> None:
        fo = _sim()
        iv = _ready(fo)

        def foes() -> int:
            return sum(u.cls.points for u in iv.build_landing(fo).units if u.side == RAIDERS)

        full = foes()
        self.assertTrue(iv.build_landing(fo).altar_aura)
        for st in fo.host.strongholds.states.values():
            st.razed_h = 50.0
        self.assertLess(foes(), full * 0.7)
        self.assertFalse(iv.build_landing(fo).altar_aura)

    def test_victory_raises_the_beachhead_and_keeps_survivors(self) -> None:
        fo = _sim()
        iv = _ready(fo)
        battle = iv.build_landing(fo)
        self.assertEqual([u.kind for u in battle.units if u.source == "troop"], [r.unit_id for r in iv.army])
        self.assertTrue(iv.begin(fo, battle))
        self.assertEqual(iv.chest, 8000.0 - ci.LANDING_COST)
        ours = [u for u in battle.units if u.source == "troop"]
        ours[0].strength, ours[1].strength = 0, 4
        unit, n = iv.army[1].unit_id, len(iv.army)
        _finish(battle, GARRISON)
        report = iv.settle(fo)
        self.assertTrue(report.won)
        self.assertEqual((iv.tier, len(iv.army), iv.army[0].unit_id, iv.army[0].strength, iv.army[0].wins), (2, n - 1, unit, 4, 1))
        self.assertIsNone(iv.settle(fo))
        self.assertIn(ci.BEACHHEAD_ID, fo.host.visual_snapshot())

    def test_defeat_sends_survivors_home_and_costs_time(self) -> None:
        fo = _sim()
        total = _regiments(fo)
        iv = _ready(fo)
        battle = iv.build_landing(fo)
        iv.begin(fo, battle)
        [u for u in battle.units if u.source == "troop"][0].strength = 0
        _finish(battle, RAIDERS)
        self.assertFalse(iv.settle(fo).won)
        self.assertEqual((_regiments(fo), iv.army, iv.tier), (total - 1, [], 0))
        self.assertFalse(iv.can_land(fo))
        self.assertNotIn(ci.BEACHHEAD_ID, fo.host.visual_snapshot())

    def test_a_battle_cut_short_is_finished_from_the_save(self) -> None:
        fo = _sim()
        iv = _ready(fo)
        iv.begin(fo, iv.build_landing(fo))
        again = FrontierOutpostsSim(seed=5)
        again.load_dict(json.loads(json.dumps(fo.to_dict())))
        iv = again.host.invasion
        self.assertIsNotNone(iv.battle)
        iv.step_hour(again)
        self.assertIsNone(iv.battle)
        self.assertTrue(iv.held or iv.cooldown_h > 0.0)


class TestBeachhead(unittest.TestCase):
    def _march(self, fo, iv) -> None:
        iv.next_attack_h = 1.0
        iv.step_hour(fo)
        self.assertIsNotNone(iv.attack)
        for _ in range(int(ci.MARCH_HOURS)):
            self.assertFalse(iv.can_command())
            iv.step_hour(fo)
        self.assertTrue(iv.can_command())

    def test_attack_warns_arrives_and_is_fought_without_the_player(self) -> None:
        fo = _sim()
        iv = _land(fo)
        fo.holdings.pop_events()
        self._march(fo, iv)
        self.assertEqual([e["kind"] for e in fo.holdings.pop_events()].count("beachhead"), 2)
        for _ in range(int(ci.SIEGE_HOURS)):
            iv.step_hour(fo)
        self.assertIsNone(iv.attack)
        self.assertTrue(iv.held_off == 1 or not iv.held)

    def test_the_host_waits_while_the_player_decides(self) -> None:
        fo = _sim()
        iv = _land(fo)
        self._march(fo, iv)
        iv.live, left = True, iv.attack.siege_left
        for _ in range(20):
            iv.step_hour(fo)
        self.assertEqual(iv.attack.siege_left, left)

    def test_defeat_loses_the_fort_but_not_the_survivors(self) -> None:
        fo = _sim()
        iv = _land(fo)
        total = _regiments(fo) + len(iv.army)
        self._march(fo, iv)
        battle = iv.build_defence(fo)
        self.assertTrue(iv.begin(fo, battle))
        _finish(battle, RAIDERS)
        self.assertFalse(iv.settle(fo).won)
        self.assertEqual((iv.tier, iv.attack, iv.army, _regiments(fo)), (0, None, [], total))
        self.assertEqual(iv.visual()[0], "sacked")

    def test_regiments_at_sea_do_not_fight_and_are_not_lost_in_a_victory(self) -> None:
        fo = _sim()
        iv = _land(fo)
        iv.army = iv.army[:5]
        self.assertTrue(iv.muster(fo, PORT)[0])
        self.assertEqual((len(iv.ashore), len(iv.army)), (5, 6))
        iv.attack = ci.Attack(9, 0.0, 4.0)
        battle = iv.build_defence(fo)
        self.assertEqual(sum(u.source == "troop" for u in battle.units), 5)
        iv.begin(fo, battle)
        _finish(battle, GARRISON)
        iv.settle(fo)
        self.assertEqual((len(iv.army), iv.army[-1].wins), (6, 0))

    def test_vanguard_weakens_the_attack_once(self) -> None:
        fo = _sim()
        iv = _land(fo)
        iv.attack = ci.Attack(3)
        full = iv.attack_points(fo)
        self.assertTrue(iv.beat_vanguard())
        self.assertEqual(iv.beat_vanguard(), "")
        self.assertAlmostEqual(iv.attack_points(fo), full * (1.0 - ci.VANGUARD_LOSS))

    def test_walls_are_raised_from_the_chest(self) -> None:
        fo = _sim()
        iv = _land(fo)
        iv.chest = 2000.0
        self.assertTrue(iv.fortify()[0])
        self.assertEqual(iv.chest, 2000.0 - ci.WALL_COSTS[3])
        self.assertFalse(iv.fortify()[0])
        for _ in range(int(ci.BUILD_HOURS)):
            iv.step_hour(fo)
        self.assertEqual(iv.tier, 3)

    def test_mainland_war_is_untouched_without_a_beachhead(self) -> None:
        fo = _sim()
        iv = fo.host.invasion
        self.assertFalse(any(iv.draws_off(str(i)) for i in range(200)))
        iv.step_hour(fo)
        self.assertEqual(fo.host.strongholds.pace, 1.0)
        iv = _land(fo)
        iv.step_hour(fo)
        self.assertAlmostEqual(sum(iv.draws_off(str(i)) for i in range(2000)) / 2000.0, ci.DRAW_OFF, delta=0.04)
        holds = fo.host.strongholds
        st = holds.states["hs_pens"]
        st.razed_h = 60.0
        hours = holds.hours_to_rebuild("hs_pens")
        for _ in range(hours - 1):
            holds.step_hour()
        self.assertFalse(st.standing)
        holds.step_hour()
        self.assertTrue(st.standing)

    def test_save_round_trip_and_bad_data(self) -> None:
        fo = _sim()
        iv = _land(fo)
        iv.attack = ci.Attack(4, 3.0, 0.0, 0.8, True)
        again = ci.Invasion.from_dict(json.loads(json.dumps(iv.to_dict())))
        self.assertEqual(again.to_dict(), iv.to_dict())
        for bad in (None, [], {"c": "x", "t": 99, "a": [1, ["?"]], "at": 3, "bt": {}}, {"t": float("nan"), "at": {}}):
            ci.Invasion.from_dict(bad).to_dict()
        self.assertEqual(ci.Invasion.from_dict({"bt": {"u": 1}}).battle, None)


class TestBattlesAndRows(unittest.TestCase):
    def test_battles_play_out_to_a_result(self) -> None:
        fo = _sim()
        iv = _ready(fo)
        b = iv.build_landing(fo)
        self.assertIn(WarTableAI.play_out(b), (GARRISON, RAIDERS))
        iv.tier, iv.attack = 5, ci.Attack(1, 0.0, 5.0)
        b = iv.build_defence(fo)
        self.assertEqual(b.tower_level, 3)
        self.assertIn(WarTableAI.play_out(b), (GARRISON, RAIDERS))
        iv.army = []
        self.assertGreaterEqual(sum(u.source == "volunteer" for u in iv.build_defence(fo).units), 3)

    def test_rows_offer_the_landing_only_with_orlan(self) -> None:
        from core.crown_view import court_view

        fo = _sim()
        iv = _ready(fo)

        def kinds(**kw) -> list[str]:
            return [b[1] for row in court_view(fo, purse=10_000, **kw)["tabs"]["invasion"]["rows"] for b in row[2]]

        self.assertNotIn("land", kinds())
        self.assertIn("land", kinds(at_port=True))
        iv.chest = 0.0
        self.assertNotIn("land", kinds(at_port=True))
        self.assertEqual(kinds().count("recall"), len(iv.army))

    def test_banner_interaction(self) -> None:
        from core.crown_invasion import near_beachhead_banner

        self.assertTrue(near_beachhead_banner(*charter_world_pos(ci.BEACHHEAD)))
        self.assertFalse(near_beachhead_banner(*far.LANDING[:2]))


if __name__ == "__main__":
    unittest.main()
