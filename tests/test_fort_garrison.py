"""Warden's Charters, fort treasuries and garrison troops (`core/fort_garrison.py` + `core/frontier_outposts.py`)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from core.currency import Currency
from core.emergence import EmergenceManager
from core.fort_garrison import (
    BARRACKS_CAPACITY,
    CHARTER_MIN_CONTRIB,
    MAX_DEFENSE_BONUS,
    MAX_PUSH_PER_HOUR,
    TROOP_BY_ID,
    TROOP_SPECS,
    WAGE_PERIOD_HOURS,
    WORKER_BY_ID,
    WORKER_CAPACITY,
    WORKER_LOAD_QTY,
    WORKER_STORE_CAP,
    FortHoldings,
    charter_cap,
    charter_fee,
    toll_per_hour,
)
from core.frontier_outposts import FrontierOutpostsSim
from core.frontier_outposts_site import FRIENDLY_OUTPOST_STAGES, OUTPOST_ADJACENCY, OUTPOST_SITES


def _friendly_sim(tier: int = 3) -> tuple[FrontierOutpostsSim, str]:
    fo = FrontierOutpostsSim(seed=7)
    sid = OUTPOST_SITES[0].site_id
    st = fo.states[sid]
    st.stage = "waystation" if tier < 4 else "thriving_post"
    st.tier = tier
    st.skirmish = None
    st.control = 60.0
    st.player_contrib = CHARTER_MIN_CONTRIB + 5.0
    st.sync_prosperity()
    return fo, sid


class TestFortGarrison(unittest.TestCase):
    def test_troop_specs_are_well_formed_and_kits_equip(self) -> None:
        from assets.npcs.explorer_gear import build_troop_gear

        self.assertEqual(len(TROOP_SPECS), 8)
        self.assertEqual(len({t.unit_id for t in TROOP_SPECS}), 8)
        bucket = {"fighter": "fighter", "ranger": "leather", "rogue": "leather", "caster": "caster"}
        for spec in TROOP_SPECS:
            self.assertIn(spec.min_tier, range(1, 6))
            self.assertGreater(spec.hire_copper, spec.wage_copper)
            gear = build_troop_gear(spec.unit_id, bucket[spec.role], spec.loadout)
            self.assertIsNotNone(gear, spec.unit_id)
            self.assertEqual(str(getattr(gear.equipped("weapon"), "item_id", "")), dict(spec.loadout)["weapon"])

    def test_charter_requires_support_cap_and_fee(self) -> None:
        fo, sid = _friendly_sim(tier=2)
        st = fo.states[sid]
        st.player_contrib = 5.0
        ok, why = fo.can_charter(sid)
        self.assertFalse(ok)
        self.assertIn("support", why)
        st.player_contrib = CHARTER_MIN_CONTRIB
        poor = Currency(10)
        ok, msg, _ = fo.buy_charter(sid, poor)
        self.assertFalse(ok)
        purse = Currency(50_000)
        ok, msg, line = fo.buy_charter(sid, purse)
        self.assertTrue(ok, msg)
        self.assertEqual(purse.total_copper, 50_000 - charter_fee(2))
        self.assertTrue(fo.holdings.is_chartered(sid))
        self.assertIsNotNone(line)
        # Base cap: 3 charters without a Marshal's Commission, 6 with one
        self.assertEqual(charter_cap(), 3)
        self.assertEqual(charter_cap(marshal_commission=True), 6)
        for site in OUTPOST_SITES[1:3]:
            ost = fo.states[site.site_id]
            ost.stage, ost.skirmish, ost.player_contrib = "bivouac", None, 99.0
            self.assertTrue(fo.buy_charter(site.site_id, purse)[0])
        fourth = OUTPOST_SITES[3].site_id
        fst = fo.states[fourth]
        fst.stage, fst.skirmish, fst.player_contrib = "bivouac", None, 99.0
        ok, why = fo.can_charter(fourth)
        self.assertFalse(ok)
        self.assertIn("Marshal's Commission", why)
        # Hostile forts can never be chartered
        fst.stage = "raider_camp"
        self.assertFalse(fo.can_charter(fourth)[0])

    def test_player_support_from_bolster_and_reclaim(self) -> None:
        from assets.items import make_inventory_item
        from assets.professions.mining import MINERAL_CATALOG
        from core.frontier_outposts import BOLSTER_QTY
        from core.inventory import Inventory

        fo, sid = _friendly_sim(tier=1)
        st = fo.states[sid]
        st.stage, st.player_contrib = "bivouac", 0.0
        inv = Inventory()
        inv.add_item(make_inventory_item(f"min_{MINERAL_CATALOG[0].id}", quantity=BOLSTER_QTY * 2))
        ok, _m, _c = fo.bolster_from_inventory(sid, inv)
        self.assertTrue(ok)
        self.assertGreater(st.player_contrib, 20.0)
        # Contribution decays slowly with the hourly clock and survives a save
        data = fo.to_dict()
        fo2 = FrontierOutpostsSim(seed=7)
        fo2.load_dict(data)
        self.assertAlmostEqual(fo2.states[sid].player_contrib, st.player_contrib, places=1)
        hostile = next(s.site_id for s in OUTPOST_SITES if fo.states[s.site_id].stage == "raider_camp")
        fo.note_player_reclaimed(hostile)
        self.assertGreaterEqual(fo.states[hostile].player_contrib, 30.0)

    def test_treasury_hire_capacity_and_withdraw_reserve(self) -> None:
        fo, sid = _friendly_sim(tier=3)
        purse = Currency(50_000)
        self.assertTrue(fo.buy_charter(sid, purse)[0])
        h = fo.holdings
        ok, why = fo.hire_troop(sid, "militia")
        self.assertFalse(ok)
        self.assertIn("treasury", why)
        self.assertTrue(h.deposit(sid, 5_000, purse)[0])
        # Tier lock and per-unit caps
        self.assertFalse(fo.hire_troop(sid, "shieldwall")[0])
        self.assertTrue(fo.hire_troop(sid, "medic")[0])
        self.assertFalse(fo.hire_troop(sid, "medic")[0])
        for _ in range(BARRACKS_CAPACITY[2] - 1):
            self.assertTrue(fo.hire_troop(sid, "militia")[0])
        ok, why = fo.hire_troop(sid, "crossbowman")
        self.assertFalse(ok)
        self.assertIn("barracks", why)
        hold = h.get(sid)
        self.assertEqual(hold.total_troops, BARRACKS_CAPACITY[2])
        spent = TROOP_BY_ID["medic"].hire_copper + TROOP_BY_ID["militia"].hire_copper * (BARRACKS_CAPACITY[2] - 1)
        self.assertEqual(hold.treasury, 5_000 - spent)
        # Withdraw keeps one week of wages in reserve
        before = purse.total_copper
        self.assertTrue(h.withdraw(sid, 10**9, purse)[0])
        self.assertEqual(hold.treasury, hold.wage_bill())
        self.assertGreater(purse.total_copper, before)
        self.assertFalse(h.withdraw(sid, 1, purse)[0])
        self.assertTrue(h.dismiss(sid, "militia")[0])

    def test_tolls_wages_and_desertion(self) -> None:
        fo, sid = _friendly_sim(tier=3)
        purse = Currency(50_000)
        fo.buy_charter(sid, purse)
        h = fo.holdings
        hold = h.get(sid)
        hold.treasury = 2_000
        for _ in range(4):
            fo.hire_troop(sid, "crossbowman")
        self.assertEqual(hold.total_troops, 4)
        # A week of tolls + one payday, with enough coin: everyone stays
        for _ in range(int(WAGE_PERIOD_HOURS)):
            h.tick_hour(sid, tier=3, prosperity=80.0, frontline_tier="stalemate", site_name="Test Fort")
        self.assertEqual(hold.total_troops, 4)
        self.assertGreater(hold.lifetime_tolls, 0)
        self.assertEqual(hold.lifetime_wages, 4 * TROOP_BY_ID["crossbowman"].wage_copper)
        self.assertTrue(any("weekly pay" in line for line in h.pop_chronicle()))
        # Empty treasury on payday: troops desert until the bill fits, owner event raised
        hold.treasury = 0
        hold.toll_accum = 0.0
        hold.wage_hours_left = 1.0
        h.tick_hour(sid, tier=3, prosperity=0.0, frontline_tier="frontier_crisis", site_name="Test Fort")
        self.assertLess(hold.total_troops, 4)
        self.assertLessEqual(hold.wage_bill(), 1)
        evs = h.pop_events()
        self.assertTrue(any(ev["kind"] == "deserted" for ev in evs))

    def test_toll_formula_scales_with_tier_frontline_and_forge(self) -> None:
        low = toll_per_hour(1, 50.0, "stalemate")
        high = toll_per_hour(5, 100.0, "realm_secured", outriders=4)
        self.assertLess(low, 1.0)
        self.assertGreater(high, 8.0)
        self.assertGreater(toll_per_hour(4, 50.0, "stalemate"), toll_per_hour(3, 50.0, "stalemate") + 1.0)
        self.assertLess(toll_per_hour(3, 50.0, "frontier_crisis"), toll_per_hour(3, 50.0, "realm_secured"))

    def test_garrison_effects_are_capped_and_escort_lowers_caravan_risk(self) -> None:
        fo, sid = _friendly_sim(tier=5)
        fo.buy_charter(sid, Currency(100_000))
        hold = fo.holdings.get(sid)
        site = OUTPOST_SITES[0]
        route = site.caravan_route_ids[0] if site.caravan_route_ids else None
        base_risk = fo.caravan_risk_multiplier(route) if route else 1.0
        hold.troops = {"captain": 1, "shieldwall": 6, "outrider": 4, "ballista": 1}
        self.assertLessEqual(fo.holdings.push_bonus(sid), MAX_PUSH_PER_HOUR)
        self.assertLessEqual(fo.holdings.defense_bonus(sid), MAX_DEFENSE_BONUS)
        self.assertGreater(fo.holdings.defense_bonus(sid), 0.2)
        if route:
            self.assertLess(fo.caravan_risk_multiplier(route), base_risk)
        roster = fo.holdings.live_roster(sid)
        self.assertEqual(len(roster), 4)
        self.assertEqual(roster[0][0], "captain")

    def test_charter_is_forfeit_when_the_fort_falls(self) -> None:
        fo, sid = _friendly_sim(tier=3)
        fo.buy_charter(sid, Currency(10_000))
        hold = fo.holdings.get(sid)
        hold.treasury = 900
        hold.troops = {"militia": 2}
        st = fo.states[sid]
        st.stage = "sacked"
        st.occupation_serial += 1
        fo._sync_holdings()
        self.assertFalse(fo.holdings.is_chartered(sid))
        evs = fo.holdings.pop_events()
        self.assertEqual(evs[0]["kind"], "lost")
        self.assertIn("900c", evs[0]["text"])

    def test_hourly_sim_with_charter_keeps_running_and_round_trips(self) -> None:
        em = EmergenceManager(seed=11)
        fo = em.frontier_outposts
        sid = next(s.site_id for s in OUTPOST_SITES if fo.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES)
        fo.states[sid].player_contrib = 80.0
        self.assertTrue(fo.buy_charter(sid, Currency(20_000))[0])
        fo.holdings.get(sid).treasury = 3_000
        fo.hire_troop(sid, "militia")
        for _ in range(30):
            em.tick_game_hours(10.0)
        data = em.to_dict()
        em2 = EmergenceManager(seed=11)
        em2.load_dict(data)
        self.assertEqual(
            em2.frontier_outposts.holdings.is_chartered(sid), em.frontier_outposts.holdings.is_chartered(sid)
        )
        if em.frontier_outposts.holdings.is_chartered(sid):
            a = em.frontier_outposts.holdings.get(sid)
            b = em2.frontier_outposts.holdings.get(sid)
            self.assertEqual((a.treasury, a.troops), (b.treasury, b.troops))

    def test_sappers_wreck_an_adjacent_raider_stronghold(self) -> None:
        fo, sid = _friendly_sim(tier=4)
        adj = OUTPOST_ADJACENCY.get(sid, ())
        if not adj:
            self.skipTest("first site has no neighbours")
        target = fo.states[adj[0]]
        target.stage, target.tier, target.sabotaged, target.skirmish = "raider_camp", 4, False, None
        target.build_hours = 400.0
        fo.buy_charter(sid, Currency(20_000))
        fo.holdings.get(sid).troops = {"sapper": 2}
        hits = 0
        for k in range(12):
            target.sabotaged = False
            target.build_hours = 400.0 + k * 3.1
            if fo._sapper_raid(OUTPOST_SITES[0], 2):
                hits += 1
                self.assertTrue(target.sabotaged)
        self.assertGreater(hits, 0)

    def test_interaction_label_shows_command_and_ownership(self) -> None:
        from core.frontier_outposts_site import charter_world_pos
        from core.interactions import resolve_contextual_interaction
        from world.overworld_data import WorldData, sample_terrain_height

        fo, sid = _friendly_sim(tier=3)
        site = OUTPOST_SITES[0]
        wd = WorldData(seed=7)
        cx, cz = charter_world_pos(site)
        kw = dict(zone="overworld", px=cx, py=float(sample_terrain_height(cx, cz)), pz=cz, facing_deg=0.0,
                  world_data=wd, frontier_outposts=fo)
        ix = resolve_contextual_interaction(**kw)
        self.assertIsNotNone(ix)
        self.assertIn("Command", ix.label)
        self.assertNotIn("Your Charter", ix.label)
        fo.buy_charter(sid, Currency(20_000))
        self.assertIn("Your Charter", resolve_contextual_interaction(**kw).label)

    def test_live_skirmish_scales_troops_by_power(self) -> None:
        from core.frontier_skirmish import FrontierSkirmishSession, troop_staging_positions

        site = OUTPOST_SITES[0]
        raider = SimpleNamespace(id="r1", max_hp=100, attack_damage=10, alive=True, removed=False, x=site.x, y=0.0, z=site.z)

        def _troop(unit: str):
            spec = TROOP_BY_ID[unit]
            return SimpleNamespace(
                gear=None, profile=SimpleNamespace(handle=f"{spec.name} X"), x=site.x, y=0.0, z=site.z,
                troop_unit=unit, troop_power=spec.power, troop_role=spec.role,
            )

        sess = FrontierSkirmishSession(site, 1, [_troop("militia"), _troop("captain")], [raider], fort_tier=5)
        militia, captain = sess.combatants
        self.assertEqual(militia.unit_id, "militia")
        self.assertGreater(captain.max_hp, militia.max_hp)
        self.assertGreater(captain.base_damage, militia.base_damage)
        self.assertEqual(len(troop_staging_positions(site, 4)), 4)

    def _workers_sim(self, tier: int, crew: tuple[str, ...], treasury: int = 50_000):
        fo, sid = _friendly_sim(tier=tier)
        hold = fo.holdings.add_charter(sid, fo.states[sid].occupation_serial)
        hold.treasury = treasury
        for unit in crew:
            ok, msg = fo.hire_worker(sid, unit)
            self.assertTrue(ok, msg)
        return fo, sid, hold

    def test_worker_hiring_tiers_quarters_and_rising_fees(self) -> None:
        fo, sid = _friendly_sim(tier=1)
        self.assertFalse(fo.hire_worker(sid, "miner")[0])            # no charter yet
        fo, sid, hold = self._workers_sim(1, ("miner",))
        spec = WORKER_BY_ID["miner"]
        self.assertEqual(hold.treasury, 50_000 - spec.hire_copper)
        self.assertGreater(hold.worker_hire_cost("miner"), spec.hire_copper)
        self.assertIn("Tier 2", fo.hire_worker(sid, "herbalist")[1])
        self.assertTrue(fo.hire_worker(sid, "woodcutter")[0])
        self.assertIn("full", fo.hire_worker(sid, "miner")[1])
        self.assertEqual(hold.total_workers, WORKER_CAPACITY[0])
        self.assertEqual(hold.total_troops, 0)                       # workers leave the barracks free
        self.assertTrue(fo.hire_troop(sid, "militia")[0])
        self.assertEqual(hold.wage_bill(), spec.wage_copper + WORKER_BY_ID["woodcutter"].wage_copper
                         + TROOP_BY_ID["militia"].wage_copper)
        self.assertTrue(fo.holdings.dismiss_worker(sid, "miner")[0])
        self.assertFalse(fo.holdings.dismiss_worker(sid, "miner")[0])
        hold.treasury = 10
        self.assertIn("treasury needs", fo.hire_worker(sid, "miner")[1])

    def test_more_workers_build_the_fort_faster(self) -> None:
        gained = []
        for crew in ((), ("miner",), ("miner", "woodcutter", "herbalist")):
            fo, sid, hold = self._workers_sim(2, crew)
            hold.foreman = False                                     # every good goes to the next tier
            st = fo.states[sid]
            start = st.build_hours
            for _ in range(120):
                fo.next_flashpoint_h = 99.0                          # no raids: compare pure building work
                fo.tick_hours(1.0)
            self.assertTrue(fo.holdings.is_chartered(sid))
            gained.append(st.build_hours - start)
        self.assertGreaterEqual(gained[1], gained[0] + 47.0)
        self.assertGreaterEqual(gained[2], gained[1] + 95.0)

    def test_goods_wait_in_store_until_the_fort_needs_them(self) -> None:
        fo, sid, hold = self._workers_sim(2, ("miner", "woodcutter", "herbalist"))
        for _ in range(500):
            self.assertEqual(fo.holdings.work_hour(sid, "badlands", needs_supplies=False), 0)
        self.assertAlmostEqual(sum(hold.stores.values()), WORKER_STORE_CAP)
        self.assertEqual(fo.holdings.work_hour(sid, "badlands", needs_supplies=True), WORKER_STORE_CAP // WORKER_LOAD_QTY)
        self.assertAlmostEqual(sum(hold.stores.values()), 0.0)

    def test_workers_stop_during_a_raid(self) -> None:
        from core.frontier_outposts import ActiveSkirmish

        fo, sid, hold = self._workers_sim(2, ("miner",))
        fo.states[sid].skirmish = ActiveSkirmish("raid_assault", (), hours_left=3.0)
        fo.tick_hours(1.0)
        self.assertEqual(sum(hold.stores.values()), 0.0)

    def test_unpaid_workers_leave_before_soldiers(self) -> None:
        fo, sid, hold = self._workers_sim(2, ("miner", "woodcutter"))
        self.assertTrue(fo.hire_troop(sid, "crossbowman")[0])
        hold.treasury = TROOP_BY_ID["crossbowman"].wage_copper
        hold.wage_hours_left = 1.0
        fo.holdings.tick_hour(sid, tier=2, prosperity=0.0, frontline_tier="stalemate", site_name="Test Fort")
        self.assertEqual((hold.total_workers, hold.total_troops), (0, 1))
        self.assertGreaterEqual(hold.treasury, 0)
        self.assertIn("walked out", fo.holdings.pop_events()[0]["text"])

    def test_workers_round_trip_and_old_saves_load(self) -> None:
        fo, sid, hold = self._workers_sim(3, ("miner", "miner", "herbalist"))
        hold.stores = {"ore": 1.25}
        data = fo.holdings.to_dict()
        back = FortHoldings()
        back.load_dict(data)
        self.assertEqual((back.get(sid).workers, back.get(sid).stores), (hold.workers, hold.stores))
        for key in ("wk", "st"):
            del data["f"][sid][key]
        back.load_dict(data)
        self.assertEqual((back.get(sid).workers, back.get(sid).stores), ({}, {}))

    def test_holdings_load_ignores_garbage(self) -> None:
        h = FortHoldings()
        h.load_dict({"f": {"nowhere": {"s": 1}, OUTPOST_SITES[0].site_id: {"s": "x"}}, "n": "bad"},
                    valid_sites=frozenset(s.site_id for s in OUTPOST_SITES))
        self.assertEqual(h.forts, {})

    def test_t5_defense_cap_cheapest_desertion_and_worker_refit_synergy(self) -> None:
        from core.fort_garrison import MAX_DEFENSE_BY_TIER, refit_cost

        fo, sid = _friendly_sim(tier=5)
        fo.buy_charter(sid, Currency(100_000))
        hold = fo.holdings.get(sid)
        hold.troops = {"captain": 1, "shieldwall": 6, "ballista": 2, "crossbowman": 3}
        # Tier 5 scales defense cap up to 0.45 while default/T3 stays at 0.25
        self.assertLessEqual(fo.holdings.defense_bonus(sid, tier=3), MAX_DEFENSE_BY_TIER[2])
        self.assertGreater(fo.holdings.defense_bonus(sid, tier=5), MAX_DEFENSE_BY_TIER[2])
        self.assertLessEqual(fo.holdings.defense_bonus(sid, tier=5), MAX_DEFENSE_BY_TIER[4])

        # Worker refit discount & faster refit speed
        self.assertLess(refit_cost("shieldwall", workers=True), refit_cost("shieldwall", workers=False))

        # Cheapest-first desertion protects Knight-Captain on a small shortfall
        hold.troops = {"captain": 1, "militia": 2}
        hold.treasury = TROOP_BY_ID["captain"].wage_copper + TROOP_BY_ID["militia"].wage_copper
        hold.toll_accum = 0.0
        hold.wage_hours_left = 1.0
        fo.holdings.tick_hour(sid, tier=5, prosperity=0.0, frontline_tier="stalemate", site_name="Test Citadel")
        self.assertEqual(hold.count("captain"), 1)
        self.assertEqual(hold.count("militia"), 1)

    def test_chartered_t5_breach_before_fall_and_repair(self) -> None:
        from core.frontier_outposts import ActiveSkirmish, SKIRMISH_OFFSCREEN_HOURS

        fo, sid = _friendly_sim(tier=5)
        fo.buy_charter(sid, Currency(100_000))
        hold = fo.holdings.get(sid)
        hold.treasury = 4_000
        hold.troops = {"captain": 1, "shieldwall": 3}
        st = fo.states[sid]
        self.assertGreater(fo.skirmish_window_hours(sid), SKIRMISH_OFFSCREEN_HOURS)

        # First lost raid breaches T5 -> T4 instead of sacking, keeping the charter
        st.skirmish = ActiveSkirmish("raid_assault", ("cactus_jack", "mesa_milo"), serial=1)
        fo.resolve_live_skirmish(sid, explorers_won=False, player_helped=False)
        self.assertTrue(fo.holdings.is_chartered(sid))
        self.assertTrue(st.breached)
        self.assertEqual(st.tier, 4)
        self.assertEqual(hold.treasury, 3_000)  # 25% outer ward loot

        # Breached flag round-trips through save/load
        fo2 = FrontierOutpostsSim(seed=7)
        fo2.load_dict(fo.to_dict())
        self.assertTrue(fo2.states[sid].breached)

        # Winning a defense clears the breach
        st.skirmish = ActiveSkirmish("raid_assault", ("cactus_jack", "mesa_milo"), serial=2)
        fo.resolve_live_skirmish(sid, explorers_won=True, player_helped=True)
        self.assertFalse(st.breached)

        # Two consecutive losses (breach, then un-repaired loss) sack the fort and void the charter
        st.skirmish = ActiveSkirmish("raid_assault", ("cactus_jack",), serial=3)
        fo.resolve_live_skirmish(sid, explorers_won=False, player_helped=False)
        self.assertTrue(st.breached)
        self.assertTrue(fo.holdings.is_chartered(sid))
        st.skirmish = ActiveSkirmish("raid_assault", ("cactus_jack",), serial=4)
        fo.resolve_live_skirmish(sid, explorers_won=False, player_helped=False)
        self.assertFalse(fo.holdings.is_chartered(sid))
        self.assertEqual(st.stage, "sacked")

    def test_t5_war_table_fields_10_and_reserves_top_up_wounded(self) -> None:
        from core.war_table import FIELD_CAP_T5, raid_battle

        fo, sid = _friendly_sim(tier=5)
        fo.buy_charter(sid, Currency(100_000))
        hold = fo.holdings.get(sid)
        hold.troops = {"shieldwall": 12}
        b = raid_battle(
            sid, tier=5, troops=dict(hold.troops), strengths={"shieldwall": [10] * 12},
            heroes=("cactus_jack", "mesa_milo"), band_label="raiders", species=("orc", "goblin"), seed=42,
        )
        fielded = [u for u in b.units if u.source == "troop"]
        self.assertEqual(len(fielded), FIELD_CAP_T5)

        # Unfielded reserves top up wounded fielded peers of the same unit type
        fo.holdings.apply_battle(sid, "Test Citadel", {"shieldwall": [4] + [10] * (FIELD_CAP_T5 - 1)}, "k1")
        self.assertEqual(min(hold.strengths("shieldwall")), 10)


if __name__ == "__main__":
    unittest.main()
