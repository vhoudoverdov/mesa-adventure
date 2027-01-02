"""Fort Works, Great Works, raider works and supply wagons (`core/fort_works.py`, `core/supply_wagons.py`)."""
from __future__ import annotations

import math
import unittest

from core.emergence import EmergenceManager
from core.fort_garrison import WORKER_STORE_CAP, FortHolding, FortHoldings
from core.fort_works import (
    DRILL_PERIOD_HOURS, FOREMAN_WAIT_HOURS, GREAT_SPECS, PHASES, PLOT_LOCALS, PLOTS_BY_TIER,
    RAIDER_BUILD_HOURS, RAIDER_SPECS, SPLIT_STEPS, STOREHOUSE_CAP, WORK_BY_ID, WORK_SPECS, RaiderWorks, phase_for,
    plot_rects, plot_stand, plots_for_tier, work_cost, work_name,
)
from core.frontier_outposts import ActiveSkirmish, FrontierOutpostsSim
from core.frontier_outposts_site import (
    OUTPOST_ADJACENCY, OUTPOST_SITES, WALL_HALF_X, WALL_SOUTH_Z, local_to_world, stage_collider_boxes,
)
from core.supply_wagons import AMBUSH_HOURS, CASTLE_ID, MARKET_ID, WAGON_LOAD, SupplyWagons, ambush_risk, can_link, trip_hours

SID = OUTPOST_SITES[0].site_id
CREW = ("woodcutter", "miner", "herbalist")


def fort(tier: int = 3, crew: tuple[str, ...] = CREW, sid: str = SID,
         fo: FrontierOutpostsSim | None = None) -> tuple[FrontierOutpostsSim, FortHolding]:
    fo = fo or FrontierOutpostsSim(seed=7)
    st = fo.states[sid]
    st.stage, st.tier, st.skirmish, st.control = "waystation" if tier < 4 else "thriving_post", tier, None, 60.0
    st.sync_prosperity()
    h = fo.holdings.add_charter(sid, st.occupation_serial)
    h.treasury = 100_000
    for unit in crew:
        h.workers[unit] = h.worker_count(unit) + 1
    return fo, h


def run(fo: FrontierOutpostsSim, hours: int) -> None:
    for _ in range(hours):
        fo.next_flashpoint_h = 99.0          # no raids
        for s in fo.states.values():
            s.control = max(s.control, 40.0) if s.stage in ("waystation", "thriving_post", "bivouac") else s.control
        fo.tick_hours(1.0)


class TestFortWorks(unittest.TestCase):
    def test_catalogue_leaves_a_choice_at_every_tier(self) -> None:
        self.assertEqual(len(WORK_BY_ID), len(WORK_SPECS) + len(GREAT_SPECS))
        self.assertEqual(len(PLOT_LOCALS), max(PLOTS_BY_TIER))
        for tier in range(2, 6):
            open_ = [w for w in WORK_SPECS if w.min_tier <= tier]
            self.assertGreater(len(open_), plots_for_tier(tier))
        self.assertEqual(work_name("workshop", "ore"), "Deep Mine")
        self.assertEqual(work_name("workshop", "wood"), "Sawmill")

    def test_queue_respects_tier_plots_and_duplicates(self) -> None:
        fo, h = fort(tier=2)
        self.assertIn("Tier 3", fo.queue_work(SID, "mast")[1])
        self.assertTrue(fo.queue_work(SID, "storehouse")[0])
        self.assertIn("already", fo.queue_work(SID, "storehouse")[1])
        self.assertIn("No free plot", fo.queue_work(SID, "market")[1])
        self.assertTrue(fo.holdings.cancel_work(SID, "storehouse")[0])
        self.assertTrue(fo.queue_work(SID, "market")[0])
        self.assertIn("Tier 5", fo.queue_work(SID, "beacon")[1])

    def test_crew_builds_passively_and_cancelled_goods_are_kept(self) -> None:
        fo, h = fort(tier=3)
        fo.queue_work(SID, "storehouse")
        run(fo, 20)
        part = h.work_progress("storehouse")
        self.assertGreater(part, 0.0)
        self.assertLess(part, 1.0)
        fo.holdings.cancel_work(SID, "storehouse")
        fo.queue_work(SID, "storehouse")
        self.assertAlmostEqual(h.work_progress("storehouse"), part)
        run(fo, 120)
        self.assertIn("storehouse", h.works)
        self.assertEqual(h.store_cap, STOREHOUSE_CAP)
        self.assertIn("built", {e["kind"] for e in fo.holdings.pop_events()})

    def test_split_trades_fort_tier_against_works(self) -> None:
        got = {}
        for split in (0, 100):
            fo, h = fort(tier=2)
            h.split = split
            fo.queue_work(SID, "market")
            start = fo.states[SID].build_hours
            run(fo, 60)
            got[split] = (fo.states[SID].build_hours - start, h.work_progress("market"))
        self.assertGreater(got[0][0], got[100][0] + 40)
        self.assertEqual(got[0][1], 0.0)
        self.assertGreater(got[100][1], 0.0)

    def test_one_trade_crew_still_finishes_by_barter_but_slower(self) -> None:
        hours = {}
        for crew in (("woodcutter",) * 3, ("miner",) * 3):
            h = FortHoldings()
            hold = h.add_charter(SID, 1)
            hold.workers = {crew[0]: 3}
            hold.queue = ["storehouse"]
            hold.assign_plots()
            n = 0
            while "storehouse" not in hold.works:
                h.work_hour(SID, "valley", needs_supplies=False, tier=3, site_name="X")
                n += 1
                self.assertLess(n, 1000)
            hours[crew[0]] = n
        self.assertGreater(hours["miner"], hours["woodcutter"] * 1.8)

    def test_goods_are_conserved(self) -> None:
        h = FortHoldings()
        hold = h.add_charter(SID, 1)
        hold.workers = {"woodcutter": 2, "miner": 1}
        hold.queue = ["storehouse"]
        hold.assign_plots()
        made = sum(hold.goods_per_hour("valley").values()) * 60
        loads = sum(h.work_hour(SID, "valley", needs_supplies=True, tier=3) for _ in range(60))
        on_site = sum(hold.work_goods.get("storehouse", {}).values()) or 4.0
        self.assertLessEqual(loads * 6 + sum(hold.stores.values()) + on_site, made + 1e-6)

    def test_foreman_waits_a_day_then_picks_and_can_be_told_to_stop(self) -> None:
        fo, h = fort(tier=2, crew=("woodcutter", "woodcutter"))
        run(fo, int(FOREMAN_WAIT_HOURS) - 1)
        self.assertEqual(h.queue, [])
        run(fo, 1)
        self.assertEqual(h.queue, ["storehouse"])
        fo, h = fort(tier=2)
        fo.holdings.toggle_foreman(SID)
        run(fo, 60)
        self.assertEqual(h.queue, [])
        fo, h = fort(tier=2, crew=())        # nobody to build
        run(fo, 60)
        self.assertEqual(h.queue, [])

    def test_foreman_starts_a_great_work_once_the_plots_are_full(self) -> None:
        fo, h = fort(tier=5)
        h.works = ["storehouse", "cottages", "market", "mast"]
        h.assign_plots()
        run(fo, int(FOREMAN_WAIT_HOURS) + 1)
        self.assertTrue(WORK_BY_ID[h.project].great)

    def test_building_effects(self) -> None:
        fo, h = fort(tier=5)
        hd = fo.holdings
        toll = hd.toll_estimate(SID, 5, 80, "stalemate")
        room, goods, guard = h.worker_room(5), sum(h.goods_per_hour("mesa").values()), hd.defense_bonus(SID)
        h.works = ["cottages", "market", "mast", "workshop", "infirmary"]
        self.assertGreater(hd.toll_estimate(SID, 5, 80, "stalemate"), toll)
        self.assertEqual(h.worker_room(5), room + 2)
        self.assertAlmostEqual(sum(h.goods_per_hour("mesa").values()), goods * 1.3)
        self.assertAlmostEqual(hd.defense_bonus(SID), guard + 0.05)
        self.assertLess(hd.loss_mult(SID), 1.0)

    def test_drill_yard_trains_only_with_room_and_pay(self) -> None:
        fo, h = fort(tier=3, crew=())
        h.works = ["drill_yard"]
        h.assign_plots()
        run(fo, int(DRILL_PERIOD_HOURS))
        self.assertEqual(h.count("militia"), 1)
        h.treasury = 0
        h.wage_hours_left = 9999.0
        h.drill_hours = DRILL_PERIOD_HOURS
        h.toll_accum = 0.0
        fo.holdings._drill(h, 3, "X")
        self.assertEqual(h.count("militia"), 1)
        h.treasury = 5000
        h.set_strengths("militia", [10] * 6)
        fo.holdings._drill(h, 3, "X")
        self.assertEqual(h.count("militia"), 6)

    def test_great_works_are_unique_and_reach_the_whole_realm(self) -> None:
        fo, h = fort(tier=5)
        other = OUTPOST_SITES[2].site_id
        fo, h2 = fort(tier=5, sid=other, fo=fo)
        self.assertTrue(fo.queue_work(SID, "war_college")[0])
        self.assertIn("One Great Work", fo.queue_work(SID, "beacon")[1])
        self.assertIn("Another", fo.queue_work(other, "war_college")[1])
        self.assertTrue(fo.hire_troop(other, "militia")[0])
        self.assertEqual(h2.vet_ranks("militia"), [0])
        h.queue, h.works = [], ["war_college"]
        self.assertTrue(fo.hire_troop(other, "militia")[0])
        self.assertEqual(sorted(h2.vet_ranks("militia")), [0, 1])
        risk, toll = fo.wagon_risk(SID, other), fo.holdings.toll_estimate(other, 5, 80, "stalemate")
        h.works = ["royal_road"]
        self.assertLess(fo.wagon_risk(SID, other), risk)
        self.assertGreater(fo.holdings.toll_estimate(other, 5, 80, "stalemate"), toll)

    def test_fallen_fort_can_be_rebuilt_at_half_cost(self) -> None:
        fo, h = fort(tier=4)
        h.works = ["market", "mast"]
        fo.holdings.forfeit(SID, "X")
        back = FortHoldings()
        back.load_dict(fo.holdings.to_dict())
        h2 = back.add_charter(SID, 9)
        self.assertEqual(h2.works, [])
        self.assertEqual(h2.cost_of("market"), {g: n / 2 for g, n in work_cost("market").items()})
        self.assertEqual(h2.cost_of("drill_yard"), work_cost("drill_yard"))
        self.assertEqual(back.ruins, {})

    def test_save_round_trip_and_garbage(self) -> None:
        fo, h = fort(tier=5)
        h.works, h.queue = ["market", "storehouse"], ["infirmary", "beacon"]
        h.assign_plots()
        h.split, h.foreman, h.line, h.salvage = 75, False, MARKET_ID, ["mast"]
        h.work_goods = {"infirmary": {"wood": 1.5}}
        h.stores = {"wood": 12.0}
        back = FrontierOutpostsSim(seed=7)
        back.load_dict(fo.to_dict())
        self.assertEqual(back.holdings.get(SID), h)
        self.assertEqual(back.visual_snapshot(), fo.visual_snapshot())
        d = h.to_dict()
        d.update(wb=["market", "nope", "market", "mast", "cottages", "storehouse", "infirmary"], wq=["beacon", "royal_road"],
                 wp={"market": 99, "mast": 0}, wg={"beacon": {"wood": 1e9, "gold": 3}}, sl=33, ln="nowhere")
        bad = FortHoldings()
        bad.load_dict({"f": {SID: d}, "ru": {"x": 3, SID: ["mast"]}}, valid_sites={SID})
        got = bad.get(SID)
        self.assertEqual(len(got.works), 4)
        self.assertEqual(got.queue, ["beacon"])
        self.assertEqual(sorted(got.plot_of.values()), [0, 1, 2, 3])
        self.assertEqual(got.work_goods["beacon"], {"wood": 18.0})
        self.assertIn(got.split, SPLIT_STEPS)
        self.assertEqual(got.line, "")
        self.assertIsNone(FortHolding.from_dict(SID, {"wp": {"market": "x"}}))

    def test_plots_stay_clear_of_buildings_and_walls(self) -> None:
        site = next(s for s in OUTPOST_SITES if s.rot_deg == 0.0)
        everything = tuple((i, "market", PHASES) for i in range(4)) + ((-1, "beacon", PHASES),)
        rects = plot_rects(everything)
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                self.assertTrue(abs(a[0] - b[0]) >= a[2] + b[2] or abs(a[1] - b[1]) >= a[3] + b[3], (a, b))
        for stage, tier, n in (("waystation", 2, 1), ("waystation", 3, 2), ("thriving_post", 4, 3), ("thriving_post", 5, 5),
                               ("raider_camp", 2, 1), ("raider_camp", 3, 2), ("raider_camp", 5, 3)):
            for wx, wz, hx, hz, _rot in stage_collider_boxes(site, stage, tier):
                for px, pz, qx, qz in rects[:n]:
                    clear = abs(wx - site.x - px) >= hx + qx - 0.02 or abs(wz - site.z - pz) >= hz + qz - 0.02
                    self.assertTrue(clear, (stage, tier, (px, pz), (wx - site.x, wz - site.z, hx, hz)))
        for x, z, _hx, _hz in rects:                    # annexes: outside the walls, where they can be seen
            self.assertTrue(abs(x) > WALL_HALF_X or z < WALL_SOUTH_Z, (x, z))

    def test_buildings_rise_a_little_with_every_phase(self) -> None:
        from world.fort_works_visuals import _MODELS, _built_up_to, works_boxes

        self.assertEqual([phase_for(i / 100) for i in (0, 12, 13, 99, 100)], [0, 0, 1, PHASES - 1, PHASES - 1])
        for wid in ("storehouse", "cottages", "war_college", "siege_yard"):
            whole: list = []
            _MODELS[wid][0](whole)
            top = max(p[1] + s[1] * 0.5 for p, s, *_ in whole)
            volumes = [sum(s[0] * s[2] * max(0.0, p[1] + s[1] * 0.5 - max(0.11, p[1] - s[1] * 0.5)) for p, s, *_ in _built_up_to(whole, 0.1 + (top - 0.1) * k / PHASES))
                       for k in range(1, PHASES)]
            self.assertEqual(volumes, sorted(volumes), wid)
            self.assertLess(volumes[0], volumes[-1] * 0.8, wid)
            stages = {tuple(works_boxes(((0, wid, k),), lambda _x, _z: 0.0)) for k in range(PHASES + 1)}
            self.assertEqual(len(stages), PHASES + 1, wid)

    def test_every_fort_has_a_wood_and_an_ore_field(self) -> None:
        from tests.test_frontier_outposts import _obb_coplanar_violations
        from world.fort_fields import field_boxes, work_spots
        from world.overworld_data import WorldData, sample_terrain_height

        wd = WorldData(seed=42)
        for site in OUTPOST_SITES:
            items = wd.fort_fields[site.site_id]
            kinds = [i.kind for i in items]
            self.assertIn(kinds.count("tree"), range(8, 13), site.site_id)         # a token grove, not a forest
            self.assertIn(kinds.count("outcrop"), range(3, 6), site.site_id)
            self.assertEqual(kinds.count("mine"), 1, site.site_id)
            self.assertTrue(all((i.x < 0) == (i.kind in ("tree", "stump", "logs")) for i in items))
            for kind in ("tree", "outcrop"):
                spots = work_spots(items, kind)
                self.assertGreaterEqual(len(spots), 3, (site.site_id, kind))
                for stand, _face in spots:
                    x, z = local_to_world(site, *stand)
                    self.assertTrue(wd.is_clear(x, z, 0.35), (site.site_id, kind, stand))
                    self.assertFalse(wd.sample_ground(x, z)[1], (site.site_id, kind, stand))
            floor = float(sample_terrain_height(site.x, site.z))
            boxes = field_boxes(site, items, lambda lx, lz: float(sample_terrain_height(*local_to_world(site, lx, lz))) - floor)
            self.assertEqual(_obb_coplanar_violations(boxes), [], site.site_id)
            # Wood half still builds stump & log pile boxes, while trees are built by biome-native builders
            wood_half = tuple(i for i in items if i.x < 0.0)
            self.assertGreater(len(field_boxes(site, wood_half, lambda lx, lz: 0.0)), 0, site.site_id)
            trees_only = tuple(i for i in items if i.kind == "tree")
            self.assertEqual(field_boxes(site, trees_only, lambda lx, lz: 0.0), [], site.site_id)

    def test_fort_groves_match_biome_trees(self) -> None:
        from world.fort_fields import BIOME_GROVE_KIND
        from world.overworld_data import WATER_LEVEL_COAST, WorldData, sample_terrain_height, sample_water_level

        wd = WorldData(seed=42)
        expected = {
            "badlands_pass": "dead_tree",
            "fen_causeway": "dark_forest_tree",
            "taiga_ridge": "taiga_pine",
            "dwarven_approach": "evergreen_pine",
            "cove_waypost": "coastal_palm",
            "hollow_glade": "giant_toadstool",
        }
        for site in OUTPOST_SITES:
            kind = BIOME_GROVE_KIND[site.primary_biome]
            self.assertEqual(kind, expected[site.site_id], site.site_id)
            trees = [i for i in wd.fort_fields[site.site_id] if i.kind == "tree"]
            self.assertGreaterEqual(len(trees), 8, site.site_id)
            for item in trees:
                wx, wz = local_to_world(site, item.x, item.z)
                y = float(sample_terrain_height(wx, wz))
                self.assertGreater(y, float(sample_water_level(wx, wz)) + 0.14, (site.site_id, wx, wz))
                if kind == "coastal_palm":
                    self.assertGreater(y, WATER_LEVEL_COAST + 0.28, (site.site_id, wx, wz))

    def test_walkers_get_round_the_annexes(self) -> None:
        from types import SimpleNamespace

        from core.steering import steer_step
        from world.overworld_data import WorldData

        wd = WorldData(seed=42)
        plots = tuple((i, "market", PHASES) for i in range(4)) + ((-1, "beacon", PHASES), (-2, "herb_bed", PHASES))
        wd.set_frontier_outposts({s.site_id: ("thriving_post", "ironvein", 5, plots) for s in OUTPOST_SITES})
        for site in OUTPOST_SITES:
            yard = (0.0, -1.6)
            for goal in [plot_stand(i) for i in (-2, -1, 0, 1, 2, 3)]:
                for a, b in ((yard, goal), (goal, yard)):
                    (x, z), end = local_to_world(site, *a), local_to_world(site, *b)
                    w = SimpleNamespace(x=x, z=z, y=wd.sample_ground(x, z)[0])
                    for _ in range(400):
                        vx, vz = wd.fort_waypoint(w.x, w.z, *end)
                        d = max(1e-3, math.dist((vx, vz), (w.x, w.z)))
                        k = min(d, 0.15) / d
                        w.x, w.z = steer_step(w, wd, w.x + (vx - w.x) * k, w.z + (vz - w.z) * k, 0.05, 0.35)
                        if math.dist((w.x, w.z), end) < 0.6:
                            break
                    self.assertLess(math.dist((w.x, w.z), end), 0.6, (site.site_id, a, b))

    def test_models_have_no_coplanar_faces(self) -> None:
        from tests.test_frontier_outposts import _obb_coplanar_violations
        from world.fort_works_visuals import _MODELS, works_boxes
        from world.frontier_outposts_visuals import outpost_stage_boxes
        from world.supply_wagon_visuals import wagon_boxes

        special = {"beacon": -1, "royal_road": -1, "war_college": -1, "herb_bed": -2}
        for wid in _MODELS:
            idx = special.get(wid, 0)
            for phase in range(PHASES + 1) if idx >= -1 else (PHASES,):      # the herb bed has no building site
                boxes = works_boxes(((idx, wid, phase),), lambda _x, _z: 0.0)
                self.assertEqual(_obb_coplanar_violations(boxes), [], (wid, phase))
        self.assertEqual(_obb_coplanar_violations(wagon_boxes({"wood": 4.0, "herbs": 4.0})), [])
        full = ((0, "storehouse", PHASES), (1, "market", PHASES), (2, "workshop", 5), (3, "mast", PHASES), (-1, "beacon", PHASES),
                (-2, "herb_bed", PHASES))
        self.assertEqual(_obb_coplanar_violations(outpost_stage_boxes("thriving_post", "wayfarers", 5, plots=full)), [])

    def test_every_buildable_work_has_a_model_an_emblem_and_short_text(self) -> None:
        from world.fort_works_visuals import _MODELS

        for wid in [*WORK_BY_ID, "deep_mine", *(r.work_id for r in RAIDER_SPECS)]:
            self.assertIn(wid, _MODELS)
        try:
            from ui.troop_icons import _EMBLEMS
        except ImportError:
            return
        self.assertLessEqual(set(WORK_BY_ID), set(_EMBLEMS))

    def test_a_herbalist_plants_a_bed(self) -> None:
        fo, h = fort(tier=3, crew=("miner", "herbalist"))
        self.assertEqual([p[1] for p in fo.plots_at(SID)], ["herb_bed"])
        h.workers = {}
        self.assertEqual(fo.plots_at(SID), ())


class TestRaiderWorks(unittest.TestCase):
    def _camp(self, tier: int = 4):
        fo, h = fort(tier=5)
        nid = OUTPOST_ADJACENCY[SID][0]
        st = fo.states[nid]
        st.stage, st.tier, st.control, st.sabotaged = "raider_camp", tier, -80.0, False
        st.raider_works = RaiderWorks(st.occupation_serial)
        return fo, h, nid, st

    def test_raiders_build_and_stop_at_their_plot_limit(self) -> None:
        rw, done = RaiderWorks(1), []
        for _ in range(int(RAIDER_BUILD_HOURS) * 6):
            got = rw.step(5, 1.0, "k")
            if got:
                done.append(got)
        self.assertEqual(len(done), 3)
        self.assertEqual(len(set(done)), 3)
        self.assertEqual(RaiderWorks(1).step(1, 1.0, "k"), None)

    def test_scouting_and_wrecking(self) -> None:
        fo, h, nid, st = self._camp()
        h.workers = {}
        run(fo, 5)
        rw = st.raiders
        self.assertTrue(rw.project)
        self.assertEqual(fo.raider_report(nid), "")
        self.assertIn("Building", fo.scout(nid))
        self.assertTrue(fo.wreck_works(nid)[0])
        self.assertFalse(fo.wreck_works(nid)[0])
        h.works = ["mast"]
        rw.scouted_h = 0.0
        run(fo, 1)
        self.assertIn("Building", fo.raider_report(nid))
        self.assertIn("scout", {e["kind"] for e in fo.holdings.pop_events()})
        lost = rw.project
        ok, _msg, line = fo.sabotage_outpost(nid)
        self.assertTrue(ok)
        self.assertEqual(rw.project, "")
        self.assertTrue(lost and "burned" in line)

    def test_effects_apply_until_sabotaged_and_die_with_the_camp(self) -> None:
        fo, h, nid, st = self._camp()
        st.raider_works.built = ["siege_yard", "kennels", "drums"]
        other = next(s.site_id for s in OUTPOST_SITES if s.site_id not in (SID, nid))
        self.assertTrue(fo.siege_yard_near(SID))
        risky = fo.wagon_risk(SID, other)
        st.sabotaged = True
        self.assertFalse(fo.siege_yard_near(SID))
        self.assertLess(fo.wagon_risk(SID, other), risky)
        st.sabotaged = False
        st.occupation_serial += 1
        self.assertIsNone(st.raiders)
        self.assertNotIn("rw", st.to_dict())

    def test_round_trip(self) -> None:
        fo, h, nid, st = self._camp()
        run(fo, 70)
        back = FrontierOutpostsSim(seed=7)
        back.load_dict(fo.to_dict())
        self.assertEqual(back.states[nid].raiders.built, st.raiders.built)
        self.assertEqual(back.states[nid].raiders.project, st.raiders.project)
        self.assertIsNone(RaiderWorks.from_dict({"s": "x"}))
        self.assertEqual(RaiderWorks.from_dict({"b": ["nope", "drums"], "p": "drums"}).project, "")


class TestSupplyWagons(unittest.TestCase):
    def _pair(self):
        fo, a = fort(tier=5)
        other = OUTPOST_SITES[2].site_id
        fo, b = fort(tier=5, crew=(), sid=other, fo=fo)
        return fo, a, b, other

    def test_lines_link_forts_the_market_and_the_castle(self) -> None:
        self.assertTrue(can_link(SID, MARKET_ID))
        self.assertFalse(can_link(SID, SID))
        self.assertTrue(can_link(SID, OUTPOST_SITES[1].site_id))
        self.assertFalse(can_link(SID, "nowhere"))
        self.assertFalse(can_link("nowhere", MARKET_ID))
        fo, a, b, other = self._pair()
        seen = []
        for _ in range(4):
            fo.cycle_line(SID)
            seen.append(a.line)
        self.assertEqual(seen, [MARKET_ID, CASTLE_ID, other, ""])

    def test_wagon_carries_goods_to_another_forts_building_site(self) -> None:
        fo, a, b, other = self._pair()
        a.line, a.foreman, b.foreman = other, False, False
        fo.queue_work(other, "storehouse")
        a.stores = {"wood": float(WAGON_LOAD)}
        a.workers = {}
        fo._load_wagon(SID)
        w = fo.wagons.wagons[0]
        w.ambush_at = -1.0
        self.assertEqual(sum(a.stores.values()), 0.0)
        run(fo, int(trip_hours(SID, other)) + 1)
        self.assertEqual(fo.wagons.wagons, [])
        self.assertIn("storehouse", b.works)

    def test_market_pays_the_treasury(self) -> None:
        em = EmergenceManager(seed=3)
        fo, a = fort(tier=5, crew=(), fo=em.frontier_outposts)
        a.line, a.stores = MARKET_ID, {"ore": 8.0}
        fo._load_wagon(SID)
        w = fo.wagons.wagons[0]
        purse, stock = a.treasury, em.market.goods["ore"].stock
        fo.wagons.wagons.remove(w)
        fo._unload_wagon(w, a, em.market)
        self.assertEqual(a.treasury - purse, int(round(8 * 7 * em.market.index("ore"))))
        self.assertGreater(em.market.goods["ore"].stock, stock)

    def test_goods_turn_back_when_the_destination_falls(self) -> None:
        fo, a, b, other = self._pair()
        a.line, a.stores, a.workers = other, {"ore": 8.0}, {}
        fo._load_wagon(SID)
        w = fo.wagons.wagons.pop()
        fo.holdings.forfeit(other, "X")
        fo._unload_wagon(w, a, None)
        self.assertEqual(a.stores["ore"], 8.0)
        a.stores = {"ore": 8.0}
        fo._load_wagon(SID)
        self.assertEqual((a.line, fo.wagons.wagons, a.stores["ore"]), ("", [], 8.0))

    def test_ambush_waits_for_the_player_then_is_decided(self) -> None:
        for held, rescued in ((False, False), (True, True)):
            ws = SupplyWagons()
            w = ws.dispatch(SID, MARKET_ID, {"wood": 4.0}, risk=1.0, escort=0, seed=1)
            what = []
            for _ in range(200):
                what += [k for k, _w in ws.step_hour(1, {w.serial} if held else set())]
                if what:
                    break
            self.assertEqual(what, ["ambush"])
            self.assertTrue(w.ambushed)
            for _ in range(int(AMBUSH_HOURS)):
                what += [k for k, _w in ws.step_hour(1, {w.serial} if held else set())]
            if held:
                self.assertTrue(w.ambushed)
                self.assertIs(ws.rescue(w.serial), w)
                self.assertFalse(w.ambushed)
            else:
                self.assertIn(what[1], ("saved", "lost"))

    def test_routes_are_dry_and_wagons_follow_them(self) -> None:
        from core.wagon_routes import live_progress, route, wagon_xz
        from world.overworld_data import WorldData

        world = WorldData()
        pts, run = route(world, "taiga_ridge", MARKET_ID)
        self.assertTrue(all(not world.sample_ground(x, z)[1] for x, z in pts))
        self.assertLess(run[-1], 260.0)
        back, _ = route(world, MARKET_ID, "taiga_ridge")
        self.assertEqual(back, pts[::-1])
        w = SupplyWagons().dispatch("taiga_ridge", MARKET_ID, {"wood": 8.0}, risk=0.0, escort=0, seed=1)
        self.assertEqual(wagon_xz(world, w)[:2], pts[0])
        w.hours_done, w.ambush_at = 1.0, 1.2
        self.assertAlmostEqual(live_progress(w, 0.9), 1.2 / w.hours_total)
        w.hours_done, w.ambush_at = w.hours_total, -1.0
        self.assertEqual(wagon_xz(world, w)[:2], pts[-1])

    def test_risk_reads_the_frontier(self) -> None:
        base = ambush_risk(1.0, 0, 0)
        self.assertGreater(ambush_risk(1.0, 2, 0), base)
        self.assertLess(ambush_risk(1.0, 0, 2), base)
        self.assertLess(ambush_risk(1.0, 0, 0, road_mult=0.75), base)

    def test_wagons_round_trip_and_ignore_garbage(self) -> None:
        ws = SupplyWagons()
        ws.dispatch(SID, MARKET_ID, {"wood": 3.0, "ore": 1.0}, risk=0.0, escort=2, seed=1)
        ws.step_hour(1)
        back = SupplyWagons()
        back.load_dict(ws.to_dict())
        self.assertEqual(back.to_dict(), ws.to_dict())
        back.load_dict({"n": "x", "w": [3, {}, {"o": "a", "d": "b"}, None]})
        self.assertEqual(back.wagons, [])

    def test_supply_line_holds_goods_back_from_the_fort(self) -> None:
        fo, h = fort(tier=2)
        h.line, h.foreman = MARKET_ID, False
        self.assertEqual(sum(fo.holdings.work_hour(SID, "mesa", needs_supplies=True) for _ in range(300)), 0)
        self.assertAlmostEqual(sum(h.stores.values()), WORKER_STORE_CAP)

    def test_raid_stops_work_and_loading(self) -> None:
        fo, h = fort(tier=3)
        fo.queue_work(SID, "market")
        h.line = MARKET_ID
        h.stores = {"ore": 8.0}
        fo.states[SID].skirmish = ActiveSkirmish("raid_assault", (), hours_left=3.0)
        fo.tick_hours(1.0)
        self.assertEqual((h.work_progress("market"), fo.wagons.wagons), (0.0, []))


if __name__ == "__main__":
    unittest.main()
