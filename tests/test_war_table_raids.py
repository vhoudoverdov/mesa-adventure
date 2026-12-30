"""Headless tests for real raids commanded on the War Table: strength, refits, retreat, saving and settlement."""
from __future__ import annotations

import json
import unittest

from core.currency import Currency
from core.fort_garrison import (
    CADRE_STRENGTH,
    CHARTER_MIN_CONTRIB,
    FULL_STRENGTH,
    REFIT_PERIOD_HOURS,
    REFIT_WAGE_RESERVE_SHARE,
    FortHolding,
    refit_cost,
)
from core.frontier_outposts import ActiveSkirmish, FrontierOutpostsSim
from core.frontier_outposts_site import OUTPOST_SITES
from core.war_table import GARRISON, RAIDERS, WarTableAI, WarTableBattle

SID, OTHER = OUTPOST_SITES[0].site_id, OUTPOST_SITES[1].site_id


def _raid(troops: dict[str, int], *, tier: int = 3, second: bool = False) -> FrontierOutpostsSim:
    """A sim whose first fort is chartered, garrisoned and under attack (optionally with a second charter)."""
    fo = FrontierOutpostsSim(seed=7)
    for sid in (SID, OTHER)[:2 if second else 1]:
        st = fo.states[sid]
        st.stage, st.tier, st.skirmish = ("waystation" if tier < 4 else "thriving_post"), tier, None
        st.control, st.player_contrib = 60.0, CHARTER_MIN_CONTRIB
        assert fo.buy_charter(sid, Currency(50_000), 500.0)[0]
    fo.holdings.get(SID).troops = dict(troops)
    fo.holdings.get(SID).treasury = 5_000
    fo.states[SID].skirmish = ActiveSkirmish("raid_assault", ("cactus_jack", "mesa_milo"), serial=3)
    return fo


def _finish(b: WarTableBattle, winner: str) -> None:
    b._end(winner, "test")


class TestRegimentStrength(unittest.TestCase):
    def test_weakest_goes_first_and_strength_scales_effects(self) -> None:
        fo = _raid({"militia": 3})
        h, full = fo.holdings.get(SID), fo.holdings.push_bonus(SID)
        h.set_strengths("militia", [10, 4, 7])
        self.assertEqual(h.strengths("militia"), [10, 7, 4])
        self.assertAlmostEqual(fo.holdings.push_bonus(SID), full * 21 / 30)
        fo.holdings.dismiss(SID, "militia")
        self.assertEqual(h.strengths("militia"), [10, 7])
        again = FortHolding.from_dict(SID, json.loads(json.dumps(h.to_dict())))
        self.assertEqual(again.strengths("militia"), [10, 7])
        old = h.to_dict()
        del old["wn"], old["rf"]                        # a save from before strengths existed
        self.assertEqual(FortHolding.from_dict(SID, old).strengths("militia"), [10, 10])

    def test_refit_spends_only_surplus_and_medics_halve_it(self) -> None:
        self.assertLess(refit_cost("captain", medic=True), refit_cost("captain"))
        fo = _raid({"shieldwall": 1})
        h = fo.holdings.get(SID)
        h.set_strengths("shieldwall", [8])
        kw = dict(tier=1, prosperity=0.0, frontline_tier="stalemate", site_name="Fort")

        def _period(**extra) -> None:
            for _ in range(int(REFIT_PERIOD_HOURS)):
                h.toll_accum = -10.0
                fo.holdings.tick_hour(SID, **kw, **extra)

        _period(under_attack=True)
        self.assertEqual(h.strengths("shieldwall"), [8])
        floor = int(h.wage_bill() * REFIT_WAGE_RESERVE_SHARE)
        h.treasury = floor                              # nothing above the refit reserve floor
        _period()
        self.assertEqual((h.strengths("shieldwall"), h.treasury), ([8], floor))
        self.assertTrue(any("Refits stalled" in line for line in h.log))
        h.treasury = 5_000
        _period()
        _period()
        self.assertEqual((h.strengths("shieldwall"), h.wounds), ([FULL_STRENGTH], {}))
        self.assertEqual(h.treasury, 5_000 - 2 * refit_cost("shieldwall"))


class TestCommandedRaid(unittest.TestCase):
    def test_only_raids_on_chartered_forts_can_be_commanded(self) -> None:
        fo = _raid({})
        self.assertTrue(fo.can_command(SID))
        self.assertFalse(fo.can_command(OTHER))
        fo.states[SID].skirmish.kind = "explorer_push"
        self.assertFalse(fo.can_command(SID))

    def test_battle_uses_real_strengths_conditions_and_earlier_losses(self) -> None:
        fo = _raid({"militia": 2, "crossbowman": 1})
        fo.holdings.get(SID).set_strengths("militia", [9, 6])
        b = fo.raid_battle(SID, explorer_strengths=(3, 10), troop_strengths={"militia": [2]})
        self.assertEqual(b.fielded_troops(), {"militia": [2, 6], "crossbowman": [10]})
        self.assertEqual([u.strength for u in b.units if u.source == "hero"], [3, 10])

        def size(**kw) -> int:
            return sum(u.cls.points for u in fo.raid_battle(SID, **kw).alive(RAIDERS))

        night = fo.raid_conditions(SID, hour=23.0, blood_moon_active=True)
        self.assertEqual(len(night), 2)
        self.assertEqual(fo.raid_conditions(SID, hour=12.0), [])
        self.assertLess(size(raiders_left=0.4), size())
        self.assertLess(size(), size(conditions=night))

    def test_win_keeps_the_fort_and_writes_strengths_back(self) -> None:
        fo = _raid({"militia": 2, "shieldwall": 1})
        b = fo.raid_battle(SID)
        self.assertTrue(fo.begin_command(SID, b))
        self.assertFalse(fo.begin_command(SID, b))
        foot = [u for u in b.units if u.kind == "militia" and u.source == "troop"]
        foot[0].strength, foot[1].strength = 7, 4
        _finish(b, GARRISON)
        contrib = fo.states[SID].player_contrib
        rep = fo.settle_command(SID)
        self.assertTrue(rep.won)
        self.assertEqual(fo.holdings.get(SID).strengths("militia"), [7, 4])
        self.assertEqual(fo.holdings.get(SID).strengths("shieldwall"), [10])
        self.assertIsNone(fo.states[SID].skirmish)
        self.assertGreater(fo.states[SID].player_contrib, contrib)
        self.assertIsNone(fo.settle_command(SID))       # never twice

    def test_destroyed_regiments_regroup_or_are_lost(self) -> None:
        seen = set()
        for serial in range(40):
            fo = _raid({"militia": 1})
            h = fo.holdings
            h.apply_battle(SID, "Fort", {"militia": [0]}, str(serial))
            seen.add(tuple(h.get(SID).strengths("militia")))
        self.assertEqual(seen, {(), (CADRE_STRENGTH,)})

    def test_loss_voids_the_charter(self) -> None:
        fo = _raid({"militia": 2}, second=True)
        b = fo.raid_battle(SID)
        fo.begin_command(SID, b)
        _finish(b, RAIDERS)
        self.assertFalse(fo.settle_command(SID).won)
        self.assertFalse(fo.holdings.is_chartered(SID))
        self.assertEqual(fo.holdings.get(OTHER).total_troops, 0)

    def test_retreat_moves_survivors_while_there_is_room(self) -> None:
        fo = _raid({"captain": 1, "militia": 4}, second=True)
        fo.holdings.get(OTHER).troops = {"militia": 3}  # tier 3 barracks hold 6
        self.assertEqual(len(fo.refuge_names(SID)), 1)
        b = fo.raid_battle(SID)
        fo.begin_command(SID, b)
        next(u for u in b.units if u.kind == "captain").strength = 5
        self.assertTrue(b.retreat())
        self.assertFalse(b.retreat())
        rep = fo.settle_command(SID)
        self.assertTrue(rep.retreated and not rep.won)
        self.assertFalse(fo.holdings.is_chartered(SID))
        to = fo.holdings.get(OTHER)
        self.assertEqual((to.strengths("captain"), to.count("militia")), ([5], 5))
        self.assertIn("2 garrison troops", fo.holdings.pop_events()[0]["text"])

    def test_quitting_mid_battle_is_finished_by_the_ai_from_the_same_position(self) -> None:
        fo = _raid({"militia": 3, "crossbowman": 2, "medic": 1})
        b = fo.raid_battle(SID)
        fo.begin_command(SID, b)
        for _ in range(9):
            WarTableAI.step(b)
        data = json.loads(json.dumps(fo.to_dict()))
        back = FrontierOutpostsSim(seed=7)
        back.load_dict(data)
        b2 = back.states[SID].skirmish.battle
        self.assertEqual(b2.to_dict(), b.to_dict())
        self.assertFalse(back.can_command(SID))         # no second try
        back.tick_hours(1.0)
        self.assertIsNone(back.states[SID].skirmish)
        self.assertEqual(back.holdings.is_chartered(SID), b2.winner == GARRISON)

    def test_a_raid_being_commanded_is_not_resolved_by_the_clock(self) -> None:
        fo = _raid({"militia": 2})
        fo.begin_command(SID, fo.raid_battle(SID))
        fo.tick_hours(20.0)
        self.assertIsNotNone(fo.states[SID].skirmish)

    def test_warden_is_alerted_and_may_travel_to_the_raid(self) -> None:
        fo = _raid({"militia": 1})
        self.assertEqual(fo.can_travel_to(SID), (True, ""))
        fo.states[OTHER].stage, fo.states[OTHER].tier = "waystation", 3
        fo.states[OTHER].skirmish = ActiveSkirmish("raid_assault", ("cactus_jack",), serial=1)
        self.assertFalse(fo.can_travel_to(OTHER)[0])    # someone else's fort: ride there
        back = FrontierOutpostsSim(seed=7)
        back.load_dict(json.loads(json.dumps(fo.to_dict())))
        self.assertEqual([(e["kind"], e["site_id"]) for e in back.holdings.pop_events()], [("raid", SID)])
        fo.begin_command(SID, fo.raid_battle(SID))
        self.assertFalse(fo.can_travel_to(SID)[0])
        # A raid starting in the simulation alerts once, and only for a chartered fort
        for chartered in (True, False):
            fo = _raid({})
            for sid, st in fo.states.items():
                st.skirmish, st.skirmish_cooldown_h = None, 0.0 if sid == SID else 99.0
            if not chartered:
                fo.holdings.forts.clear()
            fo._maybe_start_flashpoint(is_night=True, friendly_count=3, site_push={}, site_infest={}, site_storm={},
                                       busy_handles=frozenset())
            self.assertIsNotNone(fo.states[SID].skirmish)
            self.assertEqual([e["kind"] for e in fo.holdings.pop_events()], ["raid"] if chartered else [])

    def test_damaged_battle_data_is_ignored(self) -> None:
        good = _raid({"militia": 1}).raid_battle(SID).to_dict()
        self.assertIsNotNone(WarTableBattle.from_dict(good))
        for bad in (None, 3, {}, {**good, "u": []}, {**good, "u": good["u"][:1]}, {**good, "a": 99}, {**good, "w": "me"},
                    {**good, "s": "nobody"}, {**good, "wl": 5}):
            self.assertIsNone(WarTableBattle.from_dict(bad))


if __name__ == "__main__":
    unittest.main()
