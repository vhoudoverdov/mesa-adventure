"""Crownwatch Castle as the seat of the frontier (`core/crown_seat.py`) and what it looks like inside and out."""
from __future__ import annotations

import json
import unittest
from unittest import mock

from core import crown_seat as cs
from core.crown_view import court_view
from core.currency import Currency
from core.frontier_outposts import FrontierOutpostsSim
from core.frontier_outposts_site import OUTPOST_SITES
from core.market import MarketSim
from core.supply_wagons import CASTLE_ID, MARKET_ID, can_link
from core.war_table import GARRISON, RAIDERS, WarTableAI

ALL = [s.site_id for s in OUTPOST_SITES]


def make(friendly: list[str] | None = None, seed: int = 5) -> tuple[FrontierOutpostsSim, cs.CrownSeat]:
    """Six settled forts: the named ones friendly, the rest raider strongholds."""
    fo = FrontierOutpostsSim(seed=seed)
    for sid in ALL:
        st = fo.states[sid]
        ours = friendly is None or sid in friendly
        st.stage, st.tier, st.skirmish, st.control = ("waystation", 3, None, 60.0) if ours else ("raider_camp", 3, None, -60.0)
        st.sync_prosperity()
    return fo, fo.crown


def charter(fo: FrontierOutpostsSim, sid: str, **troops: int):
    h = fo.holdings.add_charter(sid, fo.states[sid].occupation_serial)
    h.treasury = 50_000
    for unit, n in troops.items():
        h.set_strengths(unit, [10] * n)
    return h


def steps(fo: FrontierOutpostsSim, hours: int) -> None:
    for _ in range(hours):
        fo.crown.step_hour(fo)


class TestWings(unittest.TestCase):
    def test_no_wing_is_a_prison_and_every_fort_has_one(self) -> None:
        self.assertEqual({w.site_id for w in cs.WING_SPECS}, set(ALL))
        for w in cs.WING_SPECS:
            self.assertNotRegex(f"{w.name} {w.blurb} {w.room}".lower(), r"\b(cell|prison|jail|captive|dungeon)")

    def test_wagons_build_a_wing_and_barter_what_it_cannot_use(self) -> None:
        fo, c = make()
        self.assertTrue(can_link(ALL[0], CASTLE_ID))
        self.assertFalse(c.set_project(fo, "garden")[0])            # the infirmary comes first
        self.assertFalse(c.set_project(fo, cs.WALLS)[0])            # no masons yet
        self.assertTrue(c.set_project(fo, "campaign")[0])           # 8 timber, 6 ore
        c.receive(fo, {"herbs": 12.0})
        self.assertAlmostEqual(sum(c.missing(fo, "campaign").values()), 8.0)
        self.assertEqual(c.state_of(fo, "campaign"), "site")
        c.receive(fo, {"wood": 14.0})
        self.assertEqual(c.state_of(fo, "campaign"), "working")
        self.assertEqual(c.project, "")

    def test_goods_are_never_created(self) -> None:
        fo, c = make()
        for _ in range(60):
            before = sum(c.stores.values()) + sum(sum(v.values()) for v in c.sites.values())
            c.receive(fo, {"ore": 5.0})
            after = sum(c.stores.values()) + sum(sum(v.values()) for v in c.sites.values())
            self.assertLessEqual(after, before + 5.0 + 1e-6)
            self.assertLessEqual(sum(c.stores.values()), cs.STORE_CAP + 1e-6)

    def test_a_wing_stands_empty_while_its_fort_is_lost(self) -> None:
        fo, c = make()
        c.built.add("rangers")
        self.assertTrue(c.working(fo, "rangers"))
        self.assertLess(c.raid_points_mult(fo), 1.0)
        fo.states["fen_causeway"].stage = "raider_camp"
        self.assertEqual(c.state_of(fo, "rangers"), "dark")
        self.assertEqual(c.raid_points_mult(fo), 1.0)
        fo.states["fen_causeway"].stage = "waystation"
        self.assertEqual(c.state_of(fo, "rangers"), "working")

    def test_friendly_forts_build_the_castle_without_the_player(self) -> None:
        fo, c = make()
        for _ in range(40 * 24):
            c.petition_wait_h = 99.0
            c.step_hour(fo)
        self.assertGreaterEqual(len(c.built), 3)
        fo2, c2 = make([])
        steps(fo2, 20 * 24)
        self.assertEqual((c2.built, c2.stores), (set(), {}))

    def test_campaign_table_scouts_every_stronghold(self) -> None:
        fo, c = make(["badlands_pass"])
        c.built.add("campaign")
        fo.tick_hours(2.0)
        camps = [st for st in fo.states.values() if st.stage == "raider_camp" and st.raiders is not None]
        self.assertTrue(camps)
        steps(fo, 1)
        self.assertTrue(all(st.raiders.scouted_h > 0.0 for st in camps))

    def test_feast_guest_joins_the_next_assault(self) -> None:
        fo, c = make(["taiga_ridge", "fen_causeway"])
        h = charter(fo, "fen_causeway", militia=6)
        fo.states["fen_causeway"].tier = 5
        c.built.add("feast")
        target = next((t for t in ALL if fo.can_assault("fen_causeway", t)[0]), "")
        self.assertTrue(target)
        before = fo.build_assault_battle("fen_causeway", target)
        squad = {u.name for u in before.units if u.source == "hero"}
        from core.explorer_roster import WANDERER_HANDLES

        guest = next(w for w in WANDERER_HANDLES if w not in squad)
        c.note_defence((guest,))
        after = fo.build_assault_battle("fen_causeway", target)
        self.assertEqual({u.name for u in after.units if u.source == "hero"}, squad | {guest})
        self.assertEqual(h.total_troops, 6)

    def test_stall_sells_the_last_load_and_never_at_a_profit(self) -> None:
        fo, c = make()
        h = charter(fo, "cove_waypost", militia=1)
        c.built.add("stall")
        market = MarketSim()
        c.stock_stall(fo, {"ore": 8.0})
        for idx in (0.6, 1.0, 1.9):
            for st in market.goods.values():
                st.index = idx
            self.assertGreater(c.stall_price(market), 8 * cs.MARKET_COPPER_PER_GOOD * 1.9)
        poor, rich = Currency(total_copper=1), Currency(total_copper=100_000)
        self.assertFalse(c.buy_stall(fo, "cove_waypost", poor, market)[0])
        self.assertFalse(c.buy_stall(fo, "fen_causeway", rich, market)[0])      # no charter there
        self.assertEqual(rich.total_copper, 100_000)
        self.assertTrue(c.buy_stall(fo, "cove_waypost", rich, market)[0])
        self.assertAlmostEqual(sum(h.stores.values()), 8.0)
        self.assertFalse(c.buy_stall(fo, "cove_waypost", rich, market)[0])

    def test_infirmary_heals_and_returns_a_regiment(self) -> None:
        fo, c = make()
        h = charter(fo, "hollow_glade", militia=2)
        h.set_strengths("militia", [10, 3], [0, 4])
        c.built.add("infirmary")
        self.assertEqual(c.bed_candidates(fo), [("hollow_glade", "militia", 3)])
        self.assertTrue(c.admit(fo, "hollow_glade", "militia")[0])
        self.assertEqual(h.strengths("militia"), [10])
        self.assertFalse(c.admit(fo, "hollow_glade", "militia")[0])             # the other one is fit
        steps(fo, int(cs.INFIRMARY_HOURS) + 1)
        self.assertEqual(h.strengths("militia"), [10, 10])
        self.assertEqual(c.beds, [])


class TestCourt(unittest.TestCase):
    def test_one_fort_is_backed_and_the_other_remembers(self) -> None:
        fo, c = make()
        c._open_petition(fo)
        p = c.petition
        self.assertEqual(len(set(p.sites)), 2)
        self.assertEqual(len(set(p.asks)), 2)
        yes, no = p.sites
        control = fo.states[no].control
        self.assertTrue(c.grant(fo, yes)[0])
        self.assertEqual((c.favor[yes], c.favor[no]), (1, -1))
        self.assertLess(fo.states[no].control, control)
        self.assertFalse(c.grant(fo, no)[0])

    def test_twice_refused_an_envoy_leaves_until_backed(self) -> None:
        fo, c = make()
        c.built.add("masons")
        for _ in range(2):
            c.petition = cs.Petition(1, ("fen_causeway", "dwarven_approach"), ("masons", "guards"))
            c.grant(fo, "fen_causeway")
        self.assertEqual(c.state_of(fo, "masons"), "dark")
        c._open_petition(fo)
        self.assertIn("dwarven_approach", c.petition.sites)         # the aggrieved are heard first
        c.grant(fo, "dwarven_approach")
        self.assertEqual(c.state_of(fo, "masons"), "working")

    def test_the_king_decides_when_nobody_does(self) -> None:
        fo, c = make()
        c._open_petition(fo)
        steps(fo, int(cs.PETITION_HOURS))
        self.assertIsNone(c.petition)
        self.assertEqual(sorted(c.favor.values()), [-1, 1])
        self.assertIn("The King", c.log[-1])

    def test_every_ask_helps(self) -> None:
        for ask in cs.ASKS:
            fo, c = make(["fen_causeway", "badlands_pass"])
            st = fo.states["fen_causeway"]
            st.raid_pressure, before = 40.0, (st.control, st.build_hours, 40.0)
            c._apply_ask(fo, "fen_causeway", ask)
            wrecked = any(s.sabotaged for s in fo.states.values())
            self.assertTrue(wrecked or (st.control, st.build_hours, st.raid_pressure) != before, ask)


class TestMarchAndSiege(unittest.TestCase):
    def march(self, friendly: list[str] | None = None) -> tuple[FrontierOutpostsSim, cs.CrownSeat]:
        fo, c = make(friendly if friendly is not None else ["hollow_glade", "taiga_ridge"])
        c.built |= {"infirmary", "feast", "campaign"}
        for _ in range(int(cs.MENACE_HOURS) + 1):
            c.petition_wait_h = 99.0
            c.step_hour(fo)
            if c.march is not None:
                break
        self.assertIsNotNone(c.march)
        return fo, c

    def to_gates(self, fo: FrontierOutpostsSim, c: cs.CrownSeat) -> None:
        for _ in range(200):
            if c.march.at_gates:
                return
            c.step_hour(fo)
        self.fail("the warhost never arrived")

    def test_raiders_march_only_on_a_neglected_frontier(self) -> None:
        for friendly, built in ((ALL[:4], {"feast"}), ([], set())):
            fo, c = make(friendly)
            c.built |= built
            for _ in range(1000):
                c.petition_wait_h, c.idle_h = 99.0, 0.0
                c.step_hour(fo)
            self.assertIsNone(c.march)
        self.march()

    def test_forts_and_the_player_weaken_the_warhost(self) -> None:
        fo, c = self.march()
        m = c.march
        s0 = m.strength
        self.assertTrue(c.beat_vanguard(fo))
        self.assertEqual(c.beat_vanguard(fo), "")                   # once only
        self.assertAlmostEqual(m.strength, s0 - cs.VANGUARD_LOSS)
        fo.states[m.origin].stage = "waystation"
        steps(fo, 1)
        self.assertAlmostEqual(m.strength, s0 - cs.VANGUARD_LOSS - cs.ORIGIN_LOSS)
        for site in OUTPOST_SITES:
            self.assertTrue(cs.harriers(site.site_id))

    def test_a_lost_siege_burns_wings_and_ends_nothing(self) -> None:
        fo, c = self.march()
        c.walls = 1
        h = charter(fo, "hollow_glade", militia=3)
        self.assertTrue(c.send_relief(fo, "hollow_glade")[0])
        self.to_gates(fo, c)
        self.assertTrue(any(e["kind"] == "siege" for e in fo.holdings.pop_events()))
        b = c.build_battle(fo)
        self.assertEqual(sum(u.source == "relief" for u in b.units), 1)
        self.assertTrue(c.begin_command(b))
        steps(fo, 20)
        self.assertIsNotNone(c.march)                               # waits for the player
        b.winner = RAIDERS
        report = c.settle(fo)
        self.assertFalse(report.won)
        self.assertEqual(len(c.burned), cs.WINGS_BURNED)
        self.assertEqual((c.walls, c.march, c.relief, h.total_troops), (0, None, [], 3))
        self.assertIsNone(c.settle(fo))
        wing = sorted(c.burned)[0]
        self.assertEqual(c.state_of(fo, wing), "burned")
        full = sum(n for _g, n in cs.WING_BY_ID[wing].cost)
        self.assertAlmostEqual(sum(c.cost_of(fo, wing).values()), full * cs.REPAIR_SHARE)

    def test_a_won_siege_weakens_the_stronghold(self) -> None:
        fo, c = self.march()
        origin = c.march.origin
        self.to_gates(fo, c)
        b = c.build_battle(fo)
        c.begin_command(b)
        b.winner = GARRISON
        self.assertTrue(c.settle(fo).won)
        self.assertEqual(c.burned, set())
        self.assertTrue(fo.states[origin].sabotaged)

    def test_an_unattended_siege_is_fought_once(self) -> None:
        fo, c = self.march()
        self.to_gates(fo, c)
        steps(fo, int(cs.SIEGE_HOURS) + 1)
        self.assertIsNone(c.march)
        self.assertGreater(c.cooldown_h, 0.0)

    def test_walls_and_relief_decide_it(self) -> None:
        def wins(walls: int, relief: list, strength: float) -> int:
            from core.war_table import castle_battle

            c = cs.CrownSeat()
            c.walls = walls
            n = 0
            for i, site in enumerate(OUTPOST_SITES):
                b = castle_battle(tier=2 + walls, guard=c.guard(), heroes=("Kestrel", "Bram"), relief=relief, species=site.raider_species,
                                  band_label="x", budget=cs.SIEGE_POINTS * strength, seed=i * 31, site_name="x")
                WarTableAI.play_out(b)
                n += b.winner == GARRISON
            return n

        help_ = [("shieldwall", 10, 0), ("crossbowman", 10, 0)]
        self.assertLess(wins(0, [], 1.15), 4)
        self.assertGreater(wins(3, help_, 1.15), 4)

    def test_a_broken_off_battle_survives_a_save_and_is_settled_by_the_captains(self) -> None:
        fo, c = self.march()
        self.to_gates(fo, c)
        c.begin_command(c.build_battle(fo))
        again = FrontierOutpostsSim(seed=5)
        again.load_dict(json.loads(json.dumps(fo.to_dict())))
        self.assertIsNotNone(again.crown.march.battle)
        steps(again, 1)
        self.assertIsNone(again.crown.march)


class TestSaving(unittest.TestCase):
    def test_round_trip_old_saves_and_garbage(self) -> None:
        fo, c = make(["hollow_glade", "taiga_ridge"])
        charter(fo, "hollow_glade", militia=3)
        c.built |= {"feast", "infirmary"}
        c.burned.add("feast")
        c.walls, c.favor, c.stall, c.guests = 2, {"hollow_glade": -1}, {"ore": 4.0}, ["Kestrel"]
        c._open_petition(fo)
        c._start_march(fo, 4)
        c.send_relief(fo, "hollow_glade")
        data = json.loads(json.dumps(c.to_dict()))
        self.assertEqual(cs.CrownSeat.from_dict(data, 5).to_dict(), data)
        self.assertEqual(cs.CrownSeat.from_dict(None).to_dict(), cs.CrownSeat().to_dict())
        for key in data:
            for junk in (None, -5, "x", [1, 2], {"a": "b"}, float("nan")):
                other = cs.CrownSeat.from_dict({**data, key: junk}, 5)
                other.to_dict()
                other.step_hour(fo)
        old = fo.to_dict()
        old.pop("crown")
        fresh = FrontierOutpostsSim(seed=5)
        fresh.crown.built.add("feast")
        fresh.load_dict(old)
        self.assertEqual(fresh.crown.built, set())

    def test_wagons_for_the_castle_arrive_there(self) -> None:
        fo, c = make()
        h = charter(fo, "fen_causeway", militia=1)
        h.stores = {"wood": 20.0}
        self.assertIn(CASTLE_ID, fo.line_options("fen_causeway"))
        h.line = CASTLE_ID
        for _ in range(80):
            fo.next_flashpoint_h = 99.0
            fo.tick_hours(1.0)
            for w in fo.wagons.wagons:
                w.ambush_at = -1.0
        self.assertGreater(len(c.built) + len(c.sites) + sum(c.stores.values()), 0)
        self.assertTrue(any("castle" in line for line in h.log))

    def test_castle_supply_line_survives_save_load(self) -> None:
        fo, _ = make()
        h_castle = charter(fo, "fen_causeway", militia=1)
        h_market = charter(fo, "hollow_glade", militia=1)
        h_castle.line = CASTLE_ID
        h_market.line = MARKET_ID
        saved = fo.to_dict()
        reloaded = FrontierOutpostsSim(seed=5)
        reloaded.load_dict(saved)
        self.assertEqual(reloaded.holdings.forts["fen_causeway"].line, CASTLE_ID)
        self.assertEqual(reloaded.holdings.forts["hollow_glade"].line, MARKET_ID)

    def test_every_tab_has_rows_in_every_situation(self) -> None:
        for friendly in (ALL, ["hollow_glade"], []):
            fo, c = make(friendly)
            for built in (set(), set(cs.WING_BY_ID)):
                c.built = built
                if friendly:
                    charter(fo, friendly[0], militia=2).set_strengths("militia", [10, 2])
                c.stall = {"ore": 8.0}
                view = court_view(fo, purse=10_000, market=MarketSim(), hour=22.0)
                for tab in view["tabs"].values():
                    self.assertTrue(tab["rows"])
                    for name, detail, buttons in tab["rows"]:
                        self.assertTrue(name and detail)
                        self.assertLessEqual(len(buttons), 1)
                fo.holdings.forts.clear()


class TestCastleLooks(unittest.TestCase):
    STATES = ("working", "dark", "site", "burned")

    def _no_coplanar(self, boxes: list[tuple], start: int = 0, tol: float = 0.0115) -> None:
        """No two visible faces of different colours share a plane, unless another box hides the spot."""
        for ax in range(3):
            others = [i for i in range(3) if i != ax]
            for sign in (0, 1):
                if (ax, sign) == (1, 0):
                    continue
                order = sorted(range(len(boxes)), key=lambda i: boxes[i][ax * 2 + sign])
                for k, i in enumerate(order):
                    for j in order[k + 1:]:
                        p, q = boxes[i], boxes[j]
                        if q[ax * 2 + sign] - p[ax * 2 + sign] >= tol:
                            break
                        if max(i, j) < start or p[6] == q[6]:
                            continue
                        lo = [max(p[o * 2], q[o * 2]) for o in others]
                        hi = [min(p[o * 2 + 1], q[o * 2 + 1]) for o in others]
                        if any(b - a <= 1e-3 for a, b in zip(lo, hi)):
                            continue
                        at = [0.0] * 3
                        at[ax] = (q if sign else p)[ax * 2 + sign] + (0.004 if sign else -0.004)
                        for o, a, b in zip(others, lo, hi):
                            at[o] = 0.5 * (a + b)
                        hidden = any(n not in (i, j) and all(r[o * 2] < at[o] < r[o * 2 + 1] for o in range(3)) for n, r in enumerate(boxes))
                        self.assertTrue(hidden, (ax, sign, p, q))

    def test_wings_have_no_z_fighting_and_sensible_boxes(self) -> None:
        from world.castle_wings import ENVOY_SPOTS, PATCHES, build_wings

        for state in self.STATES:
            boxes: list[tuple] = []

            def span(x0, x1, y0, y1, z0, z1, rgb, emissive=False):
                self.assertTrue(x0 < x1 and y0 < y1 and z0 < z1)
                boxes.append((x0, x1, y0, y1, z0, z1, rgb))

            build_wings(span, lambda *_a: None, {w: state for w in (*PATCHES, "garden")}, {s: (30, 90, 160) for s in ENVOY_SPOTS})
            self._no_coplanar(boxes)

    def test_castle_growth_has_no_z_fighting(self) -> None:
        import world.overworld_scene as ows
        from world.castle_growth import SITE_ORDER, growth_boxes
        from world.overworld_data import CASTLE_EXTERIOR_CENTER

        def flat(pos, size, rgb):
            return tuple(v for p, s in zip(pos, size) for v in (p - s / 2, p + s / 2)) + (tuple(rgb),)

        castle: list[tuple] = []

        class _Recorder:
            _add_staggered_gable_roof = ows.WorldScene._add_staggered_gable_roof
            _add_stepped_roof_chimney = ows.WorldScene._add_stepped_roof_chimney

            def _static_parent(self, *_a, **_k):
                return None

            def _box(self, pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **_k):
                if not (rot_x or rot_y or rot_z):
                    castle.append(flat(pos, scale, rgb))

        with mock.patch.object(ows, "Entity", side_effect=lambda **_k: object()):
            ows.WorldScene._add_crownwatch_castle_exterior(_Recorder(), *CASTLE_EXTERIOR_CENTER)
        flags = tuple((sid, (20 * i, 90, 160)) for i, sid in enumerate(SITE_ORDER))
        for key in ((1, True, flags, True, True), (2, True, flags, True, False), (3, False, flags, False, True)):
            grown = [flat(pos, size, rgb) for pos, size, rgb, rot, _glow, _tag in growth_boxes(key) if rot == 0.0]
            self._no_coplanar(castle + grown, start=len(castle))

    def test_interior_residents_are_reachable_in_every_state(self) -> None:
        from core.interactions import resolve_contextual_interaction
        from world.castle_data import CASTLE_ENTRY_SPAWN, CastleWorldData
        from world.castle_wings import ENVOY_SPOTS, GARDEN_DOOR, GARDEN_RETURN, PATCHES

        routes = ((0.0, -8.0), (16.0, -8.0), (16.0, 0.5), (35.0, 0.5), (39.0, 3.0)), ((0.0, -8.0), (-17.5, -8.0), (-17.5, 20.0), (-29.0, 24.3)), \
            ((0.0, -8.0), (-16.0, -8.0), (-16.0, 0.5), (-34.0, 0.5), (-37.0, 3.4)), ((0.0, -8.0), (0.0, 11.0)), ((0.0, -8.0), (12.2, -8.0), (12.2, 6.2))
        for state in ("none", *self.STATES):
            castle = CastleWorldData()
            castle.apply_seat({w: state for w in (*PATCHES, "garden")}, {s: (s, (1, 2, 3)) for s in ENVOY_SPOTS}, "castle_jeweler_ysolde")
            self.assertEqual(len(castle.merchants), 4)
            self.assertEqual(castle.light_profile(-37.0, 3.4), "stone" if state == "working" else "dark")
            self.assertEqual(castle.light_profile(-44.8, -2.0), "dark")
            self.assertNotIn("castle_jeweler_ysolde", [n.npc_id for n in castle.npcs])
            self.assertEqual(sum(n.npc_id.startswith("castle_keeper_") for n in castle.npcs), 6 if state == "working" else 0)
            for route in routes:
                x, z = CASTLE_ENTRY_SPAWN[:2]
                for tx, tz in route:
                    for _ in range(900):
                        d = ((tx - x) ** 2 + (tz - z) ** 2) ** 0.5
                        if d < 0.1:
                            break
                        x, z = castle.resolve_collisions_3d(x + (tx - x) / d * 0.1, z + (tz - z) / d * 0.1, castle.sample_ground(x, z)[0])
                    self.assertLess(d, 0.3, (state, route, x, z))
            for npc in castle.npcs:
                self.assertAlmostEqual(castle.sample_ground(npc.x, npc.z)[0], npc.y, places=3, msg=npc.name)
                spots = [castle.resolve_collisions_3d(npc.x + dx, npc.z + dz, npc.y) for dx, dz in ((-1.8, 0), (1.8, 0), (0, -2.3), (0, 2.3))]
                self.assertTrue(any(castle.find_nearby_npc(px, pz, npc.y) is npc for px, pz in spots), npc.name)
            at = castle.resolve_collisions_3d(*GARDEN_DOOR, 0.0)
            ix = resolve_contextual_interaction(zone="castle", px=at[0], py=0.0, pz=at[1], facing_deg=0.0, world_data=None, castle_data=castle)
            self.assertEqual(ix is not None and ix.kind == "castle_garden_out", state in ("working", "dark"))
            self.assertEqual(castle.resolve_collisions_3d(*GARDEN_RETURN[:2], 0.0), GARDEN_RETURN[:2])

    def test_tavern_terrace_is_a_floor_up_there_and_a_wall_below(self) -> None:
        import math
        from core.interactions import resolve_contextual_interaction
        from world import castle_terrace as ct
        from world.castle_data import TERRACE_DOOR, TERRACE_RETURN, CastleWorldData
        from world.overworld_data import CASTLE_EXTERIOR_CENTER, WorldData

        world = WorldData()
        cx, cz = CASTLE_EXTERIOR_CENTER
        x, z, _f = world.castle_terrace_entry()
        n_boxes, n_decks, lawn = len(world.box_colliders), len(world.bridges), world.sample_ground(x, z)[0]
        self.assertFalse(world.on_castle_terrace(x, z, 99.0))
        for walls in (1, 2, 3):
            world.set_castle((walls, True, (), False, False), False)
            deck = world.sample_ground(x, z)[0]
            self.assertGreater(deck, lawn + 3.5)
            self.assertEqual(world.resolve_collisions_3d(x, z, deck), (x, z))
            ix = resolve_contextual_interaction(zone="overworld", px=x, py=deck, pz=z, facing_deg=180.0, world_data=world)
            self.assertEqual(ix.kind, "castle_terrace_in")
            for step in (0.05, 0.4):                         # walked and sprinted into every rail, table and corner
                for i in range(24):
                    px, pz = x, z
                    for _ in range(int(6.0 / step)):
                        a = math.radians(15.0 * i)
                        px, pz = world.resolve_collisions_3d(px + step * math.sin(a), pz + step * math.cos(a), deck)
                        self.assertTrue(world.on_castle_terrace(px, pz, deck))
                        self.assertEqual(world.sample_ground(px, pz)[0], deck)
                    lx, lz = ct.to_local(px, pz, cx, cz)
                    for x0, x1, z0, z1 in ct.FURNITURE:
                        self.assertFalse(x0 < lx < x1 and z0 < lz < z1)
            # from the lawn it is solid on every side, and nobody is lifted onto it
            for i in range(40):
                gx, gz = cx + 0.4 + 9.0 * math.sin(0.1 * i - 2.0), cz - 7.0 - 7.0 * abs(math.cos(0.1 * i - 2.0))
                gx, gz = world.resolve_collisions(gx, gz)
                for _ in range(120):
                    d = max(1e-6, math.hypot(x - gx, z - gz))
                    gx, gz = world.resolve_collisions_3d(gx + (x - gx) / d * 0.1, gz + (z - gz) / d * 0.1, lawn)
                    self.assertLess(world.sample_ground(gx, gz)[0], deck - 2.0)
        world.set_castle((0, False, (), False, False), False)
        self.assertEqual((len(world.box_colliders), len(world.bridges)), (n_boxes, n_decks))

        castle = CastleWorldData()
        for built in (False, True):
            castle.apply_seat({}, {}, terrace=built)
            at = castle.resolve_collisions_3d(*TERRACE_DOOR, 4.0)
            ix = resolve_contextual_interaction(zone="castle", px=at[0], py=4.0, pz=at[1], facing_deg=90.0, world_data=None, castle_data=castle)
            self.assertEqual(ix is not None and ix.kind == "castle_terrace_out", built)
        self.assertEqual(castle.resolve_collisions_3d(*TERRACE_RETURN[:2], 4.0), TERRACE_RETURN[:2])

    def test_companions_stay_up_on_the_terrace(self) -> None:
        from assets.monsters.base import sync_player_allies_to_zone
        from assets.monsters.mercenary import create_mercenary
        from world.overworld_data import WorldData

        world = WorldData()
        world.set_castle((1, False, (), False, False), False)
        x, z, facing = world.castle_terrace_entry()
        deck = world.sample_ground(x, z)[0]
        merc = create_mercenary("merc_rogue", 0.0, 0.0, 0.0)
        pack = [merc]
        sync_player_allies_to_zone(player_x=x, player_z=z, player_y=deck, player_facing_deg=facing, dest_world=world,
                                   dest_monsters=pack, source_monster_lists=[], explicit_allies=(merc,))
        self.assertEqual(merc.y, deck)
        for i in range(240):
            merc.vx = 3.0 if i % 60 == 0 else merc.vx        # knocked about now and then
            merc.update_follower_follow(0.05, x, z - 1.5 * (i % 80 > 40), pack, world)
            self.assertTrue(world.on_castle_terrace(merc.x, merc.z, merc.y), i)

    def test_royal_garden_opens_and_seals_again(self) -> None:
        from core.interactions import resolve_contextual_interaction
        from world.castle_garden import GARDEN_HERB_BEDS, garden_axis, in_garden_footprint
        from world.overworld_data import CASTLE_EXTERIOR_CENTER, WorldData

        world = WorldData()
        cx, cz = CASTLE_EXTERIOR_CENTER
        az = garden_axis(cx, cz)
        n_boxes, n_decks = len(world.box_colliders), len(world.bridges)
        none = (0, False, (), False, False)
        x, z, _f = world.royal_garden_entry()
        self.assertNotEqual(world.resolve_collisions(x, z), (x, z))
        world.set_castle(none, True)
        self.assertEqual(world.resolve_collisions(x, z), (x, z))
        ix = resolve_contextual_interaction(zone="overworld", px=x, py=0.0, pz=z, facing_deg=0.0, world_data=world)
        self.assertEqual(ix.kind, "castle_garden_in")
        for u, v in ((8.6, 0.0), (8.6, 4.4), (11.0, 4.4), (8.6, 0.0), (8.6, -4.4), (13.4, -4.4)):      # round the fountain
            for _ in range(400):
                d = ((cx + u - x) ** 2 + (az + v - z) ** 2) ** 0.5
                if d < 0.1:
                    break
                x, z = world.resolve_collisions(x + (cx + u - x) / d * 0.1, z + (az + v - z) / d * 0.1)
            self.assertLess(d, 0.3, (u, v))
        beds = [h for h in world.herb_nodes if h.id.startswith("royal_garden")]
        self.assertEqual(len(beds), len(GARDEN_HERB_BEDS))
        self.assertAlmostEqual(world.sample_ground(beds[0].x, beds[0].z)[0], beds[0].y, delta=0.05)
        for tx, tz in ((cx + 11, az + 15), (cx + 11, az - 15), (cx + 24, az)):                         # no way out but the door
            px, pz = cx + 9.2, az
            for _ in range(300):
                d = ((tx - px) ** 2 + (tz - pz) ** 2) ** 0.5
                px, pz = world.resolve_collisions(px + (tx - px) / d * 0.1, pz + (tz - pz) / d * 0.1)
            self.assertTrue(in_garden_footprint(px, pz, cx, cz))
        world.set_castle(none, False)
        self.assertEqual((len(world.box_colliders), len(world.bridges)), (n_boxes, n_decks))
        self.assertFalse(in_garden_footprint(*world.resolve_collisions(cx + 11.0, az), cx, cz))

    def test_roads_and_gatehouse_stay_open(self) -> None:
        from core.wagon_routes import route
        from world.castle_growth import growth_colliders
        from world.overworld_data import CASTLE_EXTERIOR_CENTER, WorldData

        world = WorldData()
        base = len(world.box_colliders)
        for walls in range(4):
            key = (walls, walls < 3, (), True, True)
            world.set_castle(key, False)
            self.assertEqual(len(world.box_colliders), base + len(growth_colliders(key, *CASTLE_EXTERIOR_CENTER)))
            x, z = 140.0, 200.0
            for _ in range(200):
                x, z = world.resolve_collisions(x + 0.1, z)
                if world.is_near_castle_entrance(x, z):
                    break
            self.assertTrue(world.is_near_castle_entrance(x, z))
            ex, ez, _f = world.castle_exit_pos()
            self.assertEqual(world.resolve_collisions(ex, ez), (ex, ez))
        for sid in ALL:
            road, market = route(world, sid, CASTLE_ID)[0], route(world, sid, MARKET_ID)[0]
            self.assertEqual(road[:len(market)], market)
            self.assertTrue(world.is_clear(*road[-1], 1.0))


if __name__ == "__main__":
    unittest.main()
