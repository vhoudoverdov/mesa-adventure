"""Headless tests for the Ward War of Old Cinderstead: the simulation and the city built from its snapshots."""
from __future__ import annotations

import itertools
import math
import random
import unittest

from core import cinder_wards as cw
from world import cinder_city_data as ccd


def _snap(**kw) -> cw.WardSnapshot:
    return cw.WardSnapshot(**kw)


class TestWardSim(unittest.TestCase):
    def test_wards_change_hands_and_no_side_stays_on_top_forever(self) -> None:
        flips, lost_all, leaders = 0, 0, set()
        for seed in range(12):
            sim = cw.CinderWardsSim(random.Random(seed))
            for hour in range(24 * 60):
                sim.tick_hours(1.0, lunar_phase=(hour / 24.0 / 14.0) % 1.0)
                for f in cw.FACTIONS:
                    self.assertTrue(0.0 < sim.strength[f] <= 1.0)
                leaders.add(sim.strongest())
                lost_all += any(not sim.held_by(f) for f in cw.FACTIONS)
            flips += sum(sim.flips.values())
        self.assertEqual(leaders, set(cw.FACTIONS))
        self.assertTrue(12 * 15 < flips < 12 * 90, flips)  # every two days or so, per city
        self.assertLess(lost_all / (12 * 24 * 60), 0.35)

    def test_an_omen_comes_before_every_flip(self) -> None:
        sim = cw.CinderWardsSim(random.Random(4))
        warned = None
        for _ in range(600):
            before = dict(sim.holders)
            sim.tick_hours(1.0)
            for w in cw.WARDS:
                if sim.holders[w] != before[w]:
                    self.assertEqual(warned, (w, sim.holders[w]))
            if sim.omen_ward:
                warned = (sim.omen_ward, sim.omen_by)
        self.assertGreater(sum(sim.flips.values()), 0)

    def test_player_kills_tip_the_ward(self) -> None:
        def losses(kills: int) -> int:
            n = 0
            for seed in range(120):
                sim = cw.CinderWardsSim(random.Random(seed))
                sim.omen_ward, sim.omen_by, sim.omen_hours = "bell_commons", cw.CULTISTS, 1.0
                for _ in range(kills):
                    sim.note_kill("bell_commons", cw.SCAVENGERS)
                if kills:
                    sim.note_kill("bell_commons", cw.SCAVENGERS, "champion")
                sim.tick_hours(1.0)
                n += sim.holders["bell_commons"] == cw.CULTISTS
            return n

        self.assertGreater(losses(6), losses(0) + 40)

    def test_champions_leave_and_return(self) -> None:
        sim = cw.CinderWardsSim(random.Random(1))
        self.assertEqual(sim.snapshot().champions[cw.FLAGELLANTS], "weeping_square")
        sim.note_kill("weeping_square", cw.FLAGELLANTS, "champion")
        self.assertNotIn(cw.FLAGELLANTS, sim.snapshot().champions)
        sim.tick_hours(cw.CHAMPION_AWAY_HOURS + 1.0)
        if sim.held_by(cw.FLAGELLANTS):
            self.assertIn(cw.FLAGELLANTS, sim.snapshot().champions)

    def test_succession(self) -> None:
        sim = cw.CinderWardsSim(random.Random(1))
        sim.strength.update({cw.FLAGELLANTS: 0.3, cw.SCAVENGERS: 0.9, cw.CULTISTS: 0.4})
        self.assertTrue(sim.note_kill("cathedral_plaza", cw.HALDRIN, "lord"))
        self.assertEqual(sim.lord, "")
        self.assertEqual(sim.note_kill("cathedral_plaza", cw.HALDRIN, "lord"), [])
        news = sim.tick_hours(cw.INTERREGNUM_HOURS + 1.0)
        self.assertEqual(sim.lord, cw.SCAVENGERS)
        self.assertEqual(sim.reign, 1)
        self.assertTrue(any("Salvage-King Drosk" in line and imp == 2 for line, imp in news))
        sim.note_kill("cathedral_plaza", cw.SCAVENGERS, "lord")
        sim.strength = {f: 0.1 for f in cw.FACTIONS}
        sim.tick_hours(cw.INTERREGNUM_HOURS + 1.0)
        self.assertEqual(sim.lord, cw.HALDRIN)

    def test_tide_follows_the_moon(self) -> None:
        self.assertEqual([cw.tide_phase(cw.tide_at(p)) for p in (0.0, 0.125, 0.25, 0.5, 0.75)],
                         ["high", "slack", "low", "high", "low"])
        sim = cw.CinderWardsSim(random.Random(1))
        news = sim.tick_hours(1.0, lunar_phase=0.25)
        self.assertTrue(any("run dry" in line for line, _ in news))

    def test_camp_grows_starves_and_is_raided(self) -> None:
        sim = cw.CinderWardsSim(random.Random(2))
        self.assertEqual(sim.camp_tier, 0)
        sim.note_trade("min_raw_wyrdstone", 14)
        self.assertEqual(sim.camp_tier, 1)
        sim.note_trade("min_raw_wyrdstone", 90)
        self.assertEqual(sim.camp_tier, 3)
        self.assertEqual(sim.stock_size_for("cinderstead_fence", 18), 24)
        self.assertEqual(sim.stock_size_for("mesa_general", 18), 18)
        raided = False
        for _ in range(24 * 21):
            sim.tick_hours(1.0)
            raided = raided or sim.raid_hours > 0.0
            if raided:
                break
        self.assertTrue(raided)
        self.assertLess(sim.stock_size_for("cinderstead_apothecary", 12), 12)
        self.assertFalse(sim.note_raider_slain(2))
        self.assertTrue(sim.note_raider_slain(0))
        self.assertEqual(sim.raid_hours, 0.0)

    def test_exposure_builds_scents_and_packs(self) -> None:
        sim = cw.CinderWardsSim(random.Random(2))
        seen = [sim.update_exposure(1.0, 6, True) for _ in range(120)]
        self.assertLess(seen.index("scent"), seen.index("pack"))
        sim.apply_salve()
        self.assertEqual({sim.update_exposure(1.0, 12, True) for _ in range(200)}, {""})
        sim.salve_hours = 0.0
        self.assertEqual({sim.update_exposure(1.0, 2, True) for _ in range(600)}, {""})

    def test_bell_and_infirmary_cooldowns(self) -> None:
        sim = cw.CinderWardsSim(random.Random(2))
        self.assertFalse(sim.ring_bell())
        sim.repair_bell()
        self.assertTrue(sim.ring_bell())
        self.assertFalse(sim.ring_bell())
        sim.tick_hours(cw.BELL_COOLDOWN_HOURS)
        self.assertTrue(sim.ring_bell())
        self.assertFalse(sim.rest_at_infirmary())
        sim.camp_points = 130.0
        self.assertTrue(sim.rest_at_infirmary())
        self.assertFalse(sim.rest_at_infirmary())

    def test_save_round_trip_and_bad_saves(self) -> None:
        import json

        sim = cw.CinderWardsSim(random.Random(9))
        sim.note_kill("weeping_square", cw.FLAGELLANTS, "champion")
        sim.repair_bell()
        sim.note_trade("min_comet_glass", 20)
        for h in range(300):
            sim.tick_hours(1.0, lunar_phase=(h / 336.0) % 1.0)
        data = json.loads(json.dumps(sim.to_dict()))
        other = cw.CinderWardsSim(random.Random(1))
        other.load_dict(data)
        self.assertEqual(other.to_dict(), data)
        self.assertEqual(other.snapshot().holders, sim.snapshot().holders)
        for bad in (None, 7, {"holders": 3, "grip": {"tanners_row": "x"}, "lord": 5, "omen": [1], "gideon": "z",
                              "stores": float("nan"), "strength": {"cultists": None}}):
            other.load_dict(bad)
            self.assertEqual(other.holders, cw.START_HOLDERS)
            self.assertEqual(other.lord, cw.HALDRIN)
            other.tick_hours(30.0)

    def test_every_line_is_plain_text(self) -> None:
        sim = cw.CinderWardsSim(random.Random(3))
        for h in range(900):
            for line, _imp in sim.tick_hours(1.0, lunar_phase=(h / 336.0) % 1.0):
                self.assertFalse(line.endswith("."))
            for text in (sim.malachi_report(), sim.sample_rumor()):
                self.assertNotIn("{", text)
                self.assertNotIn("  ", text)


class TestCityFromSnapshot(unittest.TestCase):
    def _assert_sound(self, city: ccd.CinderCityWorldData, note: str) -> None:
        ids = [m.id for m in city.monsters]
        self.assertEqual(len(ids), len(set(ids)), note)
        npcs = [city.gideon_npc] if city.gideon_npc else []
        for m in city.monsters + npcs:
            r = getattr(m, "collision_radius", 0.36)
            who = getattr(m, "id", "gideon")
            self.assertIsNotNone(city.walk_rect_at(m.x, m.z), f"{note}: {who}")
            rx, rz = city.resolve_collisions(m.x, m.z, player_radius=r, y=m.y)
            self.assertLess(math.hypot(rx - m.x, rz - m.z), 0.25, f"{note}: {who} ({m.x},{m.z}) overlaps")
            self.assertAlmostEqual(m.y, city.sample_ground(m.x, m.z)[0], places=3, msg=f"{note}: {who}")
        for d in city.ore_deposits:
            self.assertIsNotNone(city.walk_rect_at(d.x, d.z), f"{note}: {d.id}")

    def test_every_holder_tide_omen_and_guest_fits(self) -> None:
        for fac, tide in itertools.product(cw.FACTIONS, ("low", "slack", "high")):
            holders = {w: fac for w in cw.WARDS}
            for i, ward in enumerate(cw.WARDS):
                foe = next(f for f in cw.FACTIONS if f != fac)
                city = ccd.CinderCityWorldData()
                city.configure(_snap(
                    holders=holders, tide=tide, tide_serial=1, champions={fac: ward}, lord=(fac, "", cw.HALDRIN)[i % 3],
                    infestation=2, omen=(ward, foe), omen_serial=1, gideon=(ward, ("camp", "trouble")[i % 2]), gideon_serial=1, reign=1,
                ))
                self._assert_sound(city, f"{fac}/{tide}/{ward}")

    def test_infestation_crowds_the_wards_and_leaves_again(self) -> None:
        city = ccd.CinderCityWorldData()

        def extra() -> list:
            return [m for m in city.monsters if m.id.endswith("~inf")]

        base = len(city.monsters)
        city.configure(_snap(infestation=1))
        self.assertEqual(len(extra()), 2)
        for fac in cw.FACTIONS:
            city.configure(_snap(holders={w: fac for w in cw.WARDS}, infestation=2))
            self.assertEqual(len(extra()), 2 * len(cw.WARDS), fac)
            for m in extra():
                self.assertEqual(m.ward_faction, fac)
                near = min(math.dist((m.x, m.z), (o.x, o.z)) for o in city.monsters if o is not m)
                self.assertGreater(near, 0.9, m.id)
        extra()[0].hp = 0
        self.assertFalse(city.configure(city.snapshot))  # the slain stay slain while nothing changes
        self.assertFalse(extra()[0].alive)
        city.configure(_snap())
        self.assertEqual((len(extra()), len(city.monsters)), (0, base))

    def test_patrols_stand_on_contested_borders(self) -> None:
        city = ccd.CinderCityWorldData()
        patrols = [m for m in city.monsters if m.id.startswith("cc_patrol_")]
        self.assertEqual(len(patrols), 2 * ccd.MAX_PATROLS)
        for m in patrols:
            self.assertNotEqual(m.ward_faction, city.snapshot.holders[city.district_at(m.x, m.z)])
        city.configure(_snap(holders={w: cw.CULTISTS for w in cw.WARDS}))
        self.assertFalse([m for m in city.monsters if m.id.startswith("cc_patrol_")])

    def test_only_changed_wards_are_rebuilt(self) -> None:
        city = ccd.CinderCityWorldData()
        for m in city.monsters:
            if m.id.startswith(("cc_weeping_square", "cc_shambles_alley")):
                m.hp = 0
        kept = next(m for m in city.monsters if m.id.startswith("cc_tanners_row"))
        self.assertFalse(city.configure(city.snapshot))
        holders = dict(cw.START_HOLDERS, shambles_alley=cw.CULTISTS)
        self.assertTrue(city.configure(_snap(holders=holders, flips={"shambles_alley": 1})))
        self.assertIn(kept, city.monsters)
        square = [m for m in city.monsters if m.id.startswith("cc_weeping_square")]
        shambles = [m for m in city.monsters if m.id.startswith("cc_shambles_alley")]
        self.assertTrue(square and not any(m.alive for m in square))
        self.assertTrue(shambles and all(m.alive and m.ward_faction == cw.CULTISTS for m in shambles))
        self.assertTrue(city.configure(_snap(holders=holders, reign=1, lord=cw.CULTISTS)))
        self.assertTrue(all(m.alive for m in city.monsters))
        self.assertTrue(city.is_boss_alive("cc_boss_vicar"))
        self.assertFalse(city.is_boss_alive("cc_boss_haldrin"))

    def _walk(self, city, x, z, tx, tz, max_step=0.72, step=0.06):
        """Straight-line walk under the player's own rules; returns where it ends."""
        y = city.sample_ground(x, z)[0]
        for _ in range(int(math.dist((x, z), (tx, tz)) / step) * 2 + 40):
            d = math.dist((x, z), (tx, tz))
            if d < 0.1:
                break
            nx, nz = city.resolve_collisions(x + (tx - x) / d * step, z + (tz - z) / d * step, 0.36, y=y)
            ny = city.sample_ground(nx, nz)[0]
            if abs(ny - y) > max_step:
                break
            x, z, y = nx, nz, ny
        return x, z, y

    def test_low_tide_opens_the_sewer(self) -> None:
        city = ccd.CinderCityWorldData()
        self.assertNotEqual(city.district_at(52.0, 34.0), ccd.SEWER)
        city.configure(_snap(tide="low", tide_serial=1))
        x, z = 48.5, 68.0
        for tx, tz in ((48.5, 57.0), (52.3, 54.0), (52.3, 45.0), (52.3, 37.0), (52.5, 30.5)):
            x, z, y = self._walk(city, x, z, tx, tz)
            self.assertLess(math.dist((x, z), (tx, tz)), 0.2, (x, z, tx, tz))
        self.assertAlmostEqual(y, ccd.CANAL_BED_Y)
        self.assertEqual(city.district_label(x, z), "The Old Sewer")
        self.assertEqual(len(city.active_chests()), 9)

    def test_no_tide_opens_a_way_up_to_the_lofts(self) -> None:
        climbs = (((-5.0, 0.2), (-13.0, 0.2)), ((-39.2, 25.0), (-39.2, 33.0)), ((38.4, 79.0), (38.4, 87.0)))
        for i, tide in enumerate(("low", "slack", "high")):
            city = ccd.CinderCityWorldData()
            city.configure(_snap(tide=tide, tide_serial=i + 1))
            for (x, z), (tx, tz) in climbs:
                self.assertLess(self._walk(city, x, z, tx, tz)[2], 0.1, f"{tide}: {(x, z)}")

    def test_street_markings_are_few_and_varied(self) -> None:
        self.assertLessEqual(sum(map(len, ccd.DECAL_SPOTS.values())), 10)
        for fac in cw.FACTIONS:
            city = ccd.CinderCityWorldData()
            city.configure(_snap(holders={w: fac for w in cw.WARDS}, lord=fac, reign=1))
            for ward, spots in ccd.DECAL_SPOTS.items():
                kinds = [p.kind for p in city.dressing if p.half == 0.0 and (p.x, p.z) in {s[:2] for s in spots}]
                self.assertEqual(len(set(kinds)), len(spots) if fac in ccd.DECALS else 0, f"{fac}/{ward}: {kinds}")

    def test_no_glowing_symbols_on_the_ground(self) -> None:
        from world.cinder_city_dressing import prop_boxes

        for kind in {k for kinds in ccd.DECALS.values() for k in kinds}:
            for pos, size, _rgb, _rot, glow in prop_boxes(kind):
                self.assertFalse(glow and pos[1] < 0.1 and size[1] < 0.05, kind)

    def test_routes_are_walkable_under_every_dressing(self) -> None:
        for fac in cw.FACTIONS:
            city = ccd.CinderCityWorldData()
            city.configure(_snap(holders={w: fac for w in cw.WARDS}, tide="high", tide_serial=1))
            for a, b in ccd.ROUTE_LINKS:
                (x, z), goal = ccd.ROUTE_NODES[a], ccd.ROUTE_NODES[b]
                ex, ez, _ = self._walk(city, x, z, *goal, max_step=0.95)
                self.assertLess(math.dist((ex, ez), goal), 0.2, f"{fac}: {a}->{b} stopped at {(ex, ez)}")
            for ward in cw.WARDS:
                path = city.route(*ccd.WARD_CENTRES[ward], *ccd.BELL_POS)
                self.assertEqual(path[-1], ccd.BELL_POS)

    def test_dressing_follows_the_holder(self) -> None:
        city = ccd.CinderCityWorldData()
        kinds = {p.kind for p in city.dressing if city.district_at(p.x, p.z) == "tanners_row"}
        self.assertIn("bell_frame", kinds)
        city.configure(_snap(holders=dict(cw.START_HOLDERS, tanners_row=cw.CULTISTS), flips={"tanners_row": 1}))
        kinds = {p.kind for p in city.dressing if city.district_at(p.x, p.z) == "tanners_row"}
        self.assertIn("rift", kinds)
        self.assertNotIn("bell_frame", kinds)

    def test_ground_markings_lie_on_open_street(self) -> None:
        city = ccd.CinderCityWorldData()
        for ward, spots in ccd.DECAL_SPOTS.items():
            for x, z, _yaw in spots:
                self.assertEqual(city.district_at(x, z), ward, (x, z))
                self.assertLess(math.dist(city.resolve_collisions(x, z, player_radius=0.9), (x, z)), 0.01, (x, z))

    def test_cellar_grates_lie_on_street_clear_of_markings(self) -> None:
        marks = [(x, z) for spots in ccd.DECAL_SPOTS.values() for x, z, _yaw in spots]
        for fac in cw.FACTIONS:
            city = ccd.CinderCityWorldData()
            city.configure(_snap(holders={w: fac for w in cw.WARDS}, lord=fac, reign=1))
            for x, z in ccd.GRATE_SPOTS:
                self.assertIsNotNone(city.walk_rect_at(x, z), (x, z))
                self.assertLess(math.dist(city.resolve_collisions(x, z, player_radius=0.55), (x, z)), 0.01, (fac, x, z))
                self.assertGreater(min(math.dist((x, z), m) for m in marks), 2.2, (x, z))

    def test_props_have_no_coplanar_overlaps(self) -> None:
        """Unrotated boxes of one prop may not share a face plane where they overlap (it flickers)."""
        from world import cinder_marks_data as cmd
        from world.cinder_city_dressing import prop_boxes

        kinds = {k for kit in ccd.DRESS_KITS.values() for k, _h in kit} | {k for ks in ccd.DECALS.values() for k in ks} | {"cellar_grate"}
        props = {k: prop_boxes(k) for k in kinds} | {p[1]: p[5] for p in cmd.CAMP_PROPS}
        for name, boxes in props.items():
            flat = [b for b in boxes if b[3] == (0.0, 0.0, 0.0)]
            for (p, s, *_a), (q, t, *_b) in itertools.combinations(flat, 2):
                for ax in range(3):
                    others = [o for o in range(3) if o != ax]
                    if any(abs(p[o] - q[o]) >= (s[o] + t[o]) / 2.0 - 1e-6 for o in others):
                        continue
                    for side in (-1.0, 1.0):
                        gap = abs((p[ax] + side * s[ax] / 2.0) - (q[ax] + side * t[ax] / 2.0))
                        self.assertGreater(gap, 0.004, f"{name}: {p} / {q} axis {ax}")


class TestStreetFights(unittest.TestCase):
    def setUp(self) -> None:
        from core.cinder_life import StreetFights

        self.city = ccd.CinderCityWorldData()
        self.fights = StreetFights(random.Random(3))

    def _run(self, seconds: float, px: float, pz: float, **kw) -> None:
        for _ in range(int(seconds * 30)):
            self.fights.update(self.city, self.city.monsters, 1 / 30, px, pz, **kw)

    def _duel(self) -> list:
        self.city.configure(_snap(omen=("weeping_square", cw.CULTISTS), omen_serial=1))
        return [m for m in self.city.monsters if getattr(m, "ward_faction", "") in cw.FACTIONS
                and self.city.district_at(m.x, m.z) == "weeping_square" and not getattr(m, "ward_rank", "")]

    def test_rivals_fight_to_the_death_when_nobody_interferes(self) -> None:
        crowd = self._duel()
        self._run(60.0, 9.0, 61.0, hidden=True)
        dead = [m for m in crowd if not m.alive]
        self.assertTrue(dead)
        self.assertEqual({m.id for m in dead}, {m.id for m in self.fights.fallen if m in crowd})
        self.assertTrue(all(m.brawl_death for m in dead))
        self.assertTrue(all(m.alive for m in self.city.active_bosses()))

    def test_fights_stop_for_the_player_and_need_an_audience(self) -> None:
        crowd = self._duel()
        self._run(10.0, 200.0, 200.0)
        self.assertTrue(all(m.hp == m.max_hp for m in crowd))
        cx, cz = ccd.WARD_CENTRES["weeping_square"]
        self.fights._match(self.city.monsters, cx, cz, [(cx, cz)])
        near = [m for m in crowd if math.dist((m.x, m.z), (cx, cz)) < 5.0]
        self.assertTrue(near)
        self.assertFalse(set(self.fights._pairs) & {m.id for m in near})

    def test_the_controller_leaves_a_brawler_alone(self) -> None:
        from assets.combat.controller import CombatController

        m = next(m for m in self.city.monsters if m.id.startswith("cc_tanners_row"))
        ctl = CombatController()
        m.brawl_timer = 0.12
        ctl.update(1 / 30, m.x + 3.0, m.y, m.z, [m], self.city)
        self.assertFalse(m.engaged)
        for _ in range(10):
            ctl.update(1 / 30, m.x + 3.0, m.y, m.z, [m], self.city)
        self.assertTrue(m.engaged)

    def test_the_bell_empties_the_square_and_everyone_goes_home(self) -> None:
        self.city.configure(_snap(holders={w: cw.FLAGELLANTS for w in cw.WARDS}))
        square = [m for m in self.city.monsters if m.id.startswith("cc_weeping_square")]
        homes = {m.id: (m.x, m.z) for m in square}
        self.assertGreaterEqual(self.fights.ring(self.city, self.city.monsters), 5)
        self.assertTrue(all(self.fights.is_called(m) for m in square))
        self._run(45.0, 0.0, -8.0)
        for m in square:
            self.assertLess(math.dist((m.x, m.z), ccd.BELL_POS), 9.0, m.id)
        self._run(70.0, 0.0, -8.0)
        for m in square:
            self.assertLess(math.dist((m.x, m.z), homes[m.id]), 2.0, m.id)


class TestCityAsADelve(unittest.TestCase):
    """Old Cinderstead is a target of the living-dungeon sim like any tomb."""

    def _life(self):
        from types import SimpleNamespace

        from core.cinder_life import CinderLife
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=3)
        said: list[str] = []
        game = SimpleNamespace(
            profile=SimpleNamespace(emergence=em), cinder_city_data=ccd.CinderCityWorldData(),
            current_zone="cinder_city", mmo=SimpleNamespace(push_system=lambda text, **_kw: said.append(text)),
        )
        return CinderLife(game, random.Random(1)), em, said

    def test_crews_delve_it_and_lose_relics_there(self) -> None:
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=5)
        outcomes, told = set(), False
        for _ in range(24 * 40):
            em.tick_game_hours(1.0)
            outcomes.add(em.living_dungeons.state("cinder_city").last_outcome)
            told = told or any("Old Cinderstead" in t for t in em.living_dungeons.recent_rumors)
        self.assertIn("cleared", outcomes)
        self.assertTrue(told)

    def test_a_relic_lost_there_comes_back_from_a_city_chest(self) -> None:
        from assets.combat.controller import CombatController
        from core import living_dungeons

        life, em, _said = self._life()
        self.addCleanup(living_dungeons.set_active_living_dungeons, living_dungeons.active_living_dungeons())
        living_dungeons.set_active_living_dungeons(em.living_dungeons)
        lot = em.item_market.mark_lot_lost("cinder_city", rng=random.Random(7))
        life.prepare_city()
        combat = CombatController()
        combat.emergence = em
        combat.active_dungeon_theme = "cinder_city"
        for _ in range(2):
            combat.spawn_tomb_chest_items(0.0, 0.0, 0.0, rng=random.Random(2))
        self.assertIsNotNone(lot)
        self.assertEqual(em.item_market.lost_lots("cinder_city"), [])

    def test_a_purge_bounty_counts_kills_in_the_city(self) -> None:
        from core.quests import QuestObjective

        obj = QuestObjective(text="", target=5, kind="defeat_monster", target_biome="cinder_city")
        self.assertTrue(obj.matches("defeat_monster", biome_id="cinder_city"))
        self.assertFalse(obj.matches("defeat_monster", biome_id="cinderstead"))
        _life, em, _said = self._life()
        st = em.living_dungeons.state("cinder_city")
        st.infestation = 1.4
        em.living_dungeons.note_purge("cinder_city", 5, by="You")
        self.assertAlmostEqual(st.infestation, 1.25)

    def test_entering_finds_it_crowded_and_clearing_a_ward_calms_it(self) -> None:
        life, em, said = self._life()
        st = em.living_dungeons.state("cinder_city")
        st.infestation = 1.45
        life.prepare_city()
        self.assertEqual(life.city.snapshot.infestation, 2)
        self.assertEqual(len(said), 1)
        ward = [m for m in life.city.monsters if life.city.stretch_of(m) == "canal_bridge" and m.species_id != "loot_chest"]
        self.assertGreaterEqual(len([m for m in ward if m.id.endswith("~inf")]), 2)
        for m in ward[:-1]:
            m.hp = 0
        life._count_fallen()
        self.assertAlmostEqual(st.infestation, 1.45)
        ward[-1].hp = 0
        life._count_fallen()
        self.assertAlmostEqual(st.infestation, 1.24)
        life._count_fallen()
        self.assertAlmostEqual(st.infestation, 1.24)
        self.assertEqual(st.last_outcome, "player")

    def test_a_ward_that_killed_itself_is_not_the_players_clear(self) -> None:
        life, em, _said = self._life()
        life.prepare_city()
        before = em.living_dungeons.state("cinder_city").infestation
        for m in life.city.monsters:
            if life.city.stretch_of(m) == "canal_bridge":
                m.hp, m.brawl_death = 0, True
        life._count_fallen()
        self.assertEqual(em.living_dungeons.state("cinder_city").infestation, before)


class TestCamp(unittest.TestCase):
    def test_camp_props_keep_clear_of_people_and_the_landing(self) -> None:
        from world import cinder_marks_data as cmd
        from world.overworld_data import CINDER_RITUAL_POS, CINDERSTEAD_OUTSKIRTS_CENTER, WorldData

        world = WorldData()
        for x, z, r in cmd.camp_colliders(3):
            for npc in world.overworld_npcs:
                self.assertGreater(math.dist((x, z), (npc.x, npc.z)), r + 1.0, npc.npc_id)
            self.assertGreater(math.dist((x, z), CINDER_RITUAL_POS), r + 3.0)
            world.add_collider(x, z, r)
        ox, oz = CINDERSTEAD_OUTSKIRTS_CENTER
        for step in range(40):  # the strip east of the ring stays open
            p = (ox + 6.0 + 0.3 * step, oz + 0.6)
            self.assertLess(math.dist(world.resolve_collisions(*p), p), 0.05, p)

    def test_wyrdstone_is_counted_and_spent(self) -> None:
        from assets.items import make_inventory_item
        from core.inventory import Inventory

        inv = Inventory()
        inv.add_item(make_inventory_item("min_raw_wyrdstone", quantity=5, rng=random.Random(1)))
        self.assertEqual(cw.carried_wyrdstone(inv), 5)
        self.assertFalse(cw.spend_wyrdstone(inv, 6))
        self.assertTrue(cw.spend_wyrdstone(inv, 3))
        self.assertEqual(cw.carried_wyrdstone(inv), 2)


if __name__ == "__main__":
    unittest.main()
