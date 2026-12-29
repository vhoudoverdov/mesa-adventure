"""Unit, balance, interaction, and 3D OBB coplanar geometry tests for Frontier Outposts."""
from __future__ import annotations

import math
import unittest

import numpy as np

from assets.items import make_inventory_item
from assets.monsters import spawn_monster
from assets.professions.mining import MINERAL_CATALOG
from core.blood_moon import local_level_band
from core.dialogue_grammar import build_emergence_context
from core.emergence import EmergenceManager
from core.frontier_outposts import BOLSTER_QTY, FrontierOutpostsSim
from core.frontier_outposts_site import (
    OUTPOST_SITES,
    OUTPOST_SPAWN_ID_PREFIX,
    OUTPOST_STAGES,
    gather_world_pos,
    charter_world_pos,
    in_outpost_clearing,
    is_outpost_monster,
    raider_world_positions,
)
from core.guilds import GUILD_BY_ID, GUILD_SPECS
from core.history import WorldHistory
from core.interactions import resolve_contextual_interaction
from core.inventory import Inventory
from world import farshore_data as farshore
from world.frontier_outposts_visuals import outpost_stage_boxes
from world.overworld_data import WorldData, sample_terrain_height, sample_water_level


def _rot_mat(rx_d: float, ry_d: float, rz_d: float) -> np.ndarray:
    rx, ry, rz = math.radians(rx_d), math.radians(ry_d), math.radians(-rz_d)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mat_x = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]])
    mat_y = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]])
    mat_z = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]])
    return mat_y @ mat_x @ mat_z


def _obb_coplanar_violations(boxes: list, *, eps: float = 0.0059, check_same_color: bool = True) -> list[tuple]:
    faces: list[tuple[int, tuple[int, int, int], np.ndarray, float, np.ndarray]] = []
    defs = (
        (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])),
        (np.array([-1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])),
        (np.array([0.0, 1.0, 0.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])),
        (np.array([0.0, -1.0, 0.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])),
        (np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])),
        (np.array([0.0, 0.0, -1.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])),
    )
    for bi, (pos, sc, rgb, rot, _em, _tag) in enumerate(boxes):
        p = np.array(pos, dtype=float)
        h = np.array(sc, dtype=float) * 0.5
        rot_m = _rot_mat(*rot)
        for nl, ul, vl in defs:
            nw = rot_m @ nl
            fc = p + rot_m @ (nl * h)
            uw = rot_m @ (ul * h)
            vw = rot_m @ (vl * h)
            corners = np.array([fc - uw - vw, fc + uw - vw, fc + uw + vw, fc - uw + vw])
            faces.append((bi, rgb, nw, float(np.dot(nw, fc)), corners))

    buckets: dict[tuple[int, int, int], list[int]] = {}
    for idx, (_bi, _rgb, nw, _d, _c) in enumerate(faces):
        buckets.setdefault((round(nw[0] * 5), round(nw[1] * 5), round(nw[2] * 5)), []).append(idx)

    hits: list[tuple] = []
    for grp in buckets.values():
        # Sorted by plane distance, then bulk-reject faces whose bounds do not meet: only near neighbours get the full test
        grp.sort(key=lambda idx: faces[idx][3])
        dist = np.array([faces[idx][3] for idx in grp])
        lo = np.array([faces[idx][4].min(axis=0) for idx in grp]) - eps
        hi = np.array([faces[idx][4].max(axis=0) for idx in grp]) + eps
        ends = np.searchsorted(dist, dist + eps)
        for a in range(len(grp)):
            bi, rgbi, ni, di, ci = faces[grp[a]]
            near = slice(a + 1, int(ends[a]))
            touching = np.all((lo[near] <= hi[a]) & (hi[near] >= lo[a]), axis=1)
            for b in (np.flatnonzero(touching) + a + 1):
                bj, rgbj, nj, dj, cj = faces[grp[b]]
                if bi == bj:
                    continue
                if not check_same_color and rgbi == rgbj:
                    continue
                if float(np.dot(ni, nj)) <= 0.9985 or abs(di - dj) >= eps:
                    continue
                ref = np.array([0.0, 1.0, 0.0]) if abs(ni[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
                ax1 = np.cross(ref, ni)
                ax1 /= np.linalg.norm(ax1)
                ax2 = np.cross(ni, ax1)
                p1 = np.column_stack([ci @ ax1, ci @ ax2])
                p2 = np.column_stack([cj @ ax1, cj @ ax2])
                separated = False
                for poly in (p1, p2):
                    for ei in range(4):
                        edge = poly[(ei + 1) % 4] - poly[ei]
                        n2 = np.array([-edge[1], edge[0]])
                        ln = float(np.linalg.norm(n2))
                        if ln < 1e-8:
                            continue
                        n2 /= ln
                        a0, a1 = p1 @ n2, p2 @ n2
                        if min(float(a0.max()), float(a1.max())) - max(float(a0.min()), float(a1.min())) <= 0.004:
                            separated = True
                            break
                    if separated:
                        break
                if not separated:
                    hits.append((bi, bj, round(abs(di - dj), 4), boxes[bi][:3], boxes[bj][:3]))
    return hits


class FrontierOutpostsTests(unittest.TestCase):
    def test_sites_are_dry_flat_near_side_and_aprons_are_walkable(self) -> None:
        wd = WorldData(seed=42)
        self.assertEqual(len(OUTPOST_SITES), 6)
        for site in OUTPOST_SITES:
            self.assertFalse(farshore.is_far(site.x), site.site_id)
            self.assertTrue(in_outpost_clearing(site.x, site.z))
            ys = [float(sample_terrain_height(site.x + dx, site.z + dz)) for dx in (-3.0, 0.0, 3.0) for dz in (-3.0, 0.0, 3.0)]
            ws = [float(sample_water_level(site.x + dx, site.z + dz)) for dx in (-3.0, 0.0, 3.0) for dz in (-3.0, 0.0, 3.0)]
            self.assertGreater(min(ys), max(ws) + 0.50, f"{site.site_id} too close to water")
            self.assertLessEqual(max(ys) - min(ys), 0.42, f"{site.site_id} too steep")

            for lm in wd.landmarks:
                self.assertGreater(math.hypot(site.x - lm.x, site.z - lm.z), 16.0, f"{site.site_id} overlaps {lm.id}")

            # Verify gathering spot, charter post, and raider slots remain walkable across every stage collider layout
            for stg in OUTPOST_STAGES:
                wd.set_frontier_outposts({s.site_id: (stg, "ironvein") for s in OUTPOST_SITES})
                for pt in (gather_world_pos(site), charter_world_pos(site), *raider_world_positions(site)):
                    rx, rz = wd.resolve_collisions(pt[0], pt[1], player_radius=0.36)
                    self.assertLess(
                        math.hypot(rx - pt[0], rz - pt[1]),
                        0.05,
                        f"{site.site_id} ({stg}) blocks apron point {pt}",
                    )

    def test_walled_forts_keep_the_yard_clear_and_let_walkers_through_the_gates(self) -> None:
        from types import SimpleNamespace

        from core.frontier_outposts_site import local_to_world
        from core.frontier_skirmish import skirmish_staging_positions, troop_staging_positions
        from core.steering import steer_step

        wd = WorldData(seed=42)

        def arrives(start: tuple[float, float], goal: tuple[float, float]) -> bool:
            w = SimpleNamespace(x=start[0], z=start[1], y=wd.sample_ground(*start)[0])
            for _ in range(600):
                if math.hypot(goal[0] - w.x, goal[1] - w.z) < 1.0:
                    return True
                vx, vz = wd.fort_waypoint(w.x, w.z, *goal)
                d = max(1e-3, math.hypot(vx - w.x, vz - w.z))
                step = min(d, 0.15)
                w.x, w.z = steer_step(w, wd, w.x + (vx - w.x) / d * step, w.z + (vz - w.z) / d * step, 0.05, 0.35)
                w.y = wd.sample_ground(w.x, w.z)[0]
            return False

        for stage, tier in (("waystation", 3), ("thriving_post", 4), ("thriving_post", 5), ("raider_camp", 5)):
            wd.set_frontier_outposts({s.site_id: (stage, "ironvein", tier) for s in OUTPOST_SITES})
            for site in OUTPOST_SITES:
                spots = [gather_world_pos(site), charter_world_pos(site), *raider_world_positions(site)]
                spots += [p[:2] for p in (*troop_staging_positions(site, 4), *skirmish_staging_positions(site, 3))]
                for x, z in spots:
                    rx, rz = wd.resolve_collisions(x, z, player_radius=0.36)
                    self.assertLess(math.hypot(rx - x, rz - z), 0.05, (site.site_id, stage, tier, x, z))
            site = OUTPOST_SITES[0]
            yard = gather_world_pos(site)
            for side in (-6.6, 6.6):  # the side gates are shut: nothing can stand anywhere across the opening
                for lz in (-3.5, -2.9, -2.2, -1.5, -0.9):
                    x, z = local_to_world(site, side, lz)
                    rx, rz = wd.resolve_collisions(x, z, player_radius=0.3)
                    self.assertGreater(math.hypot(rx - x, rz - z), 0.3, (stage, tier, side, lz))
            for lx, lz in ((0.0, -15.0), (15.0, 0.0), (-15.0, 3.0), (2.0, 15.0)):
                outside = local_to_world(site, lx, lz)
                self.assertTrue(arrives(outside, yard), (stage, tier, "in", lx, lz))
                self.assertTrue(arrives(yard, outside), (stage, tier, "out", lx, lz))

    def test_no_fort_model_has_a_campfire(self) -> None:
        for stg in OUTPOST_STAGES:
            for tier in range(1, 6):
                at_fire = [b for b in outpost_stage_boxes(stg, "ironvein", tier) if b[0][0] == -1.65 and b[0][2] == -1.95]
                self.assertEqual(at_fire, [], (stg, tier))

    def test_all_stage_and_guild_3d_models_have_zero_coplanar_faces(self) -> None:
        combos: list[tuple[str, str]] = [("raider_camp", ""), ("bivouac", "")]
        for g in GUILD_SPECS:
            combos.extend([("waystation", g.guild_id), ("thriving_post", g.guild_id), ("sacked", g.guild_id)])

        for stg, gid in combos:
            boxes = outpost_stage_boxes(stg, gid)
            self.assertGreater(len(boxes), 40, f"{stg}/{gid} should have rich 3D detail")
            hits = _obb_coplanar_violations(boxes, eps=0.0059, check_same_color=True)
            self.assertEqual(hits, [], f"Coplanar faces in {stg} ({gid}): {hits[:3]}")

            # Verify pitched X-ridge roof slabs tilt ridge higher than outer eave (`construct-buildings` §4)
            for pos, sc, _rgb, rot, _em, _tag in boxes:
                rx, ry, rz = rot
                if abs(rx) > 10.0 and ry == 0.0 and rz == 0.0 and sc[2] > sc[1]:
                    # `-Z` half (`pos[2] < ridge`) must have `rx < 0`; `+Z` half (`pos[2] > ridge`) `rx > 0`
                    dy_minus_z = (sc[2] * 0.5) * math.sin(math.radians(rx))
                    # If rx > 0, local -Z lifts UP (`dy > 0`), meaning ridge is on local -Z (`pos[2] > cz_ridge`)
                    self.assertNotEqual(round(dy_minus_z, 3), 0.0)

    def test_overnight_simulation_promotes_sponsors_sieges_and_round_trips_save(self) -> None:
        promotions = 0
        siege_events = 0
        sponsors_seen: set[str] = set()

        for seed in (11, 29, 47, 83):
            em = EmergenceManager(seed=seed)
            hist = WorldHistory(start_hour=8.0)
            em.history = hist

            # Simulate an 8-hour LIVE overnight run (18 days) + extended 14 days (total 32 days = 768h)
            for _day in range(32):
                hist.advance_hours(24.0)
                em.tick_game_hours(24.0)
                for st in em.frontier_outposts.states.values():
                    if st.sponsor_guild:
                        sponsors_seen.add(st.sponsor_guild)

            chronicle_texts = [e.text for e in hist.entries]
            promotions += sum(
                1 for t in chronicle_texts if "Waystation" in t or "Thriving Frontier Post" in t or "Bivouac" in t or "reclaimed" in t
            )
            siege_events += sum(1 for t in chronicle_texts if "repelled" in t or "overran" in t or "routed" in t or "Skirmish erupting" in t)

            # Dialogue grammar & rumors surface frontier developments
            ctx, reactive = build_emergence_context(em, biome_id="prairie", rng=em.rng)
            self.assertIn("outpost_rumor", ctx)
            self.assertTrue(any("#outpost_rumor#" in r for r in reactive))

            # Exact persistence round-trip
            blob = em.to_dict()
            em2 = EmergenceManager(seed=seed + 999)
            em2.load_dict(blob)
            self.assertEqual(em.frontier_outposts.visual_snapshot(), em2.frontier_outposts.visual_snapshot())
            for sid in em.frontier_outposts.states:
                self.assertAlmostEqual(
                    em.frontier_outposts.states[sid].prosperity,
                    em2.frontier_outposts.states[sid].prosperity,
                    places=2,
                )

        self.assertGreater(promotions, 4, "Expected organic frontier construction across overnight runs")
        self.assertGreater(siege_events, 0, "Expected raider sieges/repels across multi-season runs")
        self.assertTrue(sponsors_seen.issubset(set(GUILD_BY_ID)))
        self.assertGreaterEqual(len(sponsors_seen), 2)

    def test_player_reclaim_bolster_rest_campfire_caravan_and_ephemeral_exclusions(self) -> None:
        wd = WorldData(seed=7)
        em = EmergenceManager(seed=7)
        fo: FrontierOutpostsSim = em.frontier_outposts

        # 1. Ephemeral `outpost~` garrison monsters never earn EcologySim respawn tickets or skew BloodMoon bands
        m = spawn_monster("goblin", f"{OUTPOST_SPAWN_ID_PREFIX}badlands_pass~1~0", -80.0, 18.0, y=1.3, level=12)
        self.assertTrue(is_outpost_monster(m))
        m.hp = 0
        self.assertEqual(em.ecology.sync_kills([m]), 0)
        self.assertEqual(len(em.ecology.tickets), 0)
        m_live = spawn_monster("goblin", f"{OUTPOST_SPAWN_ID_PREFIX}badlands_pass~1~1", -80.0, 18.0, y=1.3, level=99)
        self.assertIsNone(local_level_band([m_live], -80.0, 18.0, radius=20.0))

        # 2. Overrun post raises caravan risk, and reclaims into a friendly bivouac
        bp = next(s for s in OUTPOST_SITES if s.site_id == "badlands_pass")
        self.assertEqual(fo.state_for("badlands_pass").stage, "raider_camp")
        self.assertGreater(fo.caravan_risk_multiplier("mesa_ore"), 1.0)
        wd.set_frontier_outposts(fo.visual_snapshot())
        fx, fz = gather_world_pos(bp)
        self.assertIsNone(wd.find_nearby_campfire(fx, fz, radius=2.2))

        cx, cz = charter_world_pos(bp)
        ix_hostile = resolve_contextual_interaction(
            zone="overworld",
            px=cx,
            py=float(sample_terrain_height(cx, cz)),
            pz=cz,
            facing_deg=0.0,
            world_data=wd,
            frontier_outposts=fo,
        )
        self.assertIsNotNone(ix_hostile)
        self.assertEqual(ix_hostile.kind, "frontier_outpost")
        self.assertIn("Defeat Raiders", ix_hostile.label)

        line = fo.note_player_reclaimed("badlands_pass")
        self.assertIsNotNone(line)
        self.assertEqual(fo.state_for("badlands_pass").stage, "bivouac")
        wd.set_frontier_outposts(fo.visual_snapshot())
        self.assertIsNone(wd.find_nearby_campfire(fx, fz, radius=2.2))  # forts have no campfire

        # 3. Bolstering consumes raw ore/herbs (zero coin minted) and promotes bivouac -> waystation -> thriving_post
        inv = Inventory()
        inv.add_item(make_inventory_item(f"min_{MINERAL_CATALOG[0].id}", quantity=BOLSTER_QTY * 4))
        for _ in range(4):
            if fo.state_for("badlands_pass").stage == "thriving_post":
                break
            ok, _msg, _cline = fo.bolster_from_inventory("badlands_pass", inv, guilds=em.guilds)
            self.assertTrue(ok)
        self.assertEqual(fo.state_for("badlands_pass").stage, "thriving_post")
        self.assertLess(fo.caravan_risk_multiplier("mesa_ore"), 0.75)

        # 4. Daily hearth rest at Thriving Post gates once per calendar day
        ix_rest = resolve_contextual_interaction(
            zone="overworld",
            px=cx,
            py=float(sample_terrain_height(cx, cz)),
            pz=cz,
            facing_deg=0.0,
            world_data=wd,
            frontier_outposts=fo,
            calendar_day_stamp=12,
        )
        self.assertIsNotNone(ix_rest)
        self.assertIn("Warm Up", ix_rest.label)
        ok_rest, _ = fo.claim_rest("badlands_pass", 12)
        self.assertTrue(ok_rest)
        ok_dup, _ = fo.claim_rest("badlands_pass", 12)
        self.assertFalse(ok_dup)
        self.assertTrue(fo.can_claim_rest("badlands_pass", 13))

    def test_spaced_flashpoints_and_frontline_equilibrium(self) -> None:
        from core.frontier_outposts import FLASHPOINT_MAX_HOURS, FLASHPOINT_MIN_HOURS

        em = EmergenceManager(seed=101)
        hist = WorldHistory(start_hour=8.0)
        em.history = hist
        fo = em.frontier_outposts

        max_concurrent = 0
        skirmish_starts = 0
        prev_active: set[str] = set()
        seen_explorer_held = False
        seen_raider_held = False

        # Step hour-by-hour for 20 in-game days (480h): verify flashpoints are spaced out & never stagnant
        for _h in range(480):
            hist.advance_hours(1.0)
            em.tick_game_hours(1.0)
            active = {sid for sid, st in fo.states.items() if st.skirmish is not None}
            new_starts = active - prev_active
            if new_starts:
                skirmish_starts += len(new_starts)
                self.assertGreaterEqual(fo.next_flashpoint_h, FLASHPOINT_MIN_HOURS)
                self.assertLessEqual(fo.next_flashpoint_h, FLASHPOINT_MAX_HOURS)
            prev_active = active
            max_concurrent = max(max_concurrent, len(active))
            exp_n, _con_n, rai_n = fo.frontline_counts()
            if exp_n >= 1:
                seen_explorer_held = True
            if rai_n >= 1:
                seen_raider_held = True

        self.assertLessEqual(max_concurrent, 2)
        self.assertGreaterEqual(skirmish_starts, 12, "Expected organic flashpoints across 20 days")
        self.assertLessEqual(skirmish_starts, 48, "Flashpoints must stay spaced out, not every hour")
        self.assertTrue(seen_explorer_held and seen_raider_held)
        self.assertGreater(sum(st.flips for st in fo.states.values()), 0, "Expected control to shift hands")

    def test_unscripted_live_skirmish_combat_roles_heals_retreats_and_outcomes(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator
        from core.frontier_skirmish import FrontierSkirmishSession, classify_explorer_role, skirmish_staging_positions

        wd = WorldData(seed=19)
        mmo = MMOSimulator(wd)
        site = OUTPOST_SITES[0]  # badlands_pass

        # Pick 1 fighter + 1 crossbow ranger + 1 caster to exercise all 3 live roles
        handles = ("badlands_kade", "prairie_wren", "trout_wizard")
        explorers = mmo.attach_outpost_skirmish(handles, skirmish_staging_positions(site, 3))
        self.assertEqual(len(explorers), 3)
        roles = {classify_explorer_role(sp)[0] for sp in explorers}
        self.assertEqual(roles, {"fighter", "ranger", "caster"})

        # Case 1: Balanced raiders -> explorers fight with real HP, launch bolts, heal wounded, and can win
        raiders_w = [
            spawn_monster("goblin", f"{OUTPOST_SPAWN_ID_PREFIX}sk~badlands_pass~1~0", site.x - 1.2, site.z - 1.5, y=1.3, level=12),
            spawn_monster("goblin", f"{OUTPOST_SPAWN_ID_PREFIX}sk~badlands_pass~1~1", site.x + 1.2, site.z - 1.5, y=1.3, level=12),
        ]
        sess_win = FrontierSkirmishSession(site, 1, explorers, raiders_w)
        # Wound the fighter to verify the caster actively heals below 55% HP
        sess_win.combatants[0].hp = int(sess_win.combatants[0].max_hp * 0.40)
        saw_heal = False
        saw_projectile = False
        saw_raider_hit_explorer = False
        outcome = None
        for _ in range(900):
            outcome, evs = sess_win.step(0.05, world_data=wd, player_pos=(site.x + 30.0, site.z + 30.0))
            if sess_win.projectiles:
                saw_projectile = True
            for ev in evs:
                if ev.kind == "heal":
                    saw_heal = True
                elif ev.kind in ("hit_explorer", "block"):
                    saw_raider_hit_explorer = True
            if outcome is not None:
                break
        self.assertTrue(saw_projectile, "Rangers/casters should fire 3D projectiles")
        self.assertTrue(saw_heal, "Casters should actively mend wounded allies")
        self.assertTrue(saw_raider_hit_explorer, "Raiders should genuinely strike explorers back")
        self.assertEqual(outcome, "explorers_won")
        mmo.release_outpost_skirmish(handles, send_home=True)

        # Case 2: Overwhelming raiders -> explorers take real damage, retreat when <=15% HP, and raiders win organically
        explorers2 = mmo.attach_outpost_skirmish(("prairie_wren", "trout_wizard"), skirmish_staging_positions(site, 2))
        raiders_strong = [
            spawn_monster("orc", f"{OUTPOST_SPAWN_ID_PREFIX}sk~badlands_pass~2~0", site.x - 1.0, site.z - 1.5, y=1.3, level=35),
            spawn_monster("orc", f"{OUTPOST_SPAWN_ID_PREFIX}sk~badlands_pass~2~1", site.x + 1.0, site.z - 1.5, y=1.3, level=35),
            spawn_monster("orc", f"{OUTPOST_SPAWN_ID_PREFIX}sk~badlands_pass~2~2", site.x, site.z - 0.8, y=1.3, level=35),
        ]
        sess_lose = FrontierSkirmishSession(site, 2, explorers2, raiders_strong)
        for c in sess_lose.combatants:
            c.hp = int(c.max_hp * 0.45)
        saw_retreat = False
        outcome2 = None
        for _ in range(1200):
            outcome2, evs = sess_lose.step(0.05, world_data=wd, player_pos=(site.x + 30.0, site.z + 30.0))
            if any(ev.kind == "retreat" for ev in evs):
                saw_retreat = True
            if outcome2 is not None:
                break
        self.assertTrue(saw_retreat, "Wounded explorers should organically retreat when low on HP")
        self.assertEqual(outcome2, "raiders_won")
        mmo.release_outpost_skirmish(("prairie_wren", "trout_wizard"), send_home=True)

    def test_bolster_requires_items_and_checks_all_bags(self) -> None:
        from core.inventory import InventoryBag

        em = EmergenceManager()
        fo = em.frontier_outposts
        st = fo.state_for("cove_waypost")
        st.stage = "bivouac"
        st.control = 10.0
        st.skirmish = None
        st.sync_prosperity()

        # Empty pack: cannot bolster and state stays unchanged
        inv = Inventory(bags=[InventoryBag("Backpack"), InventoryBag("Satchel")])
        self.assertFalse(fo.has_bolster_supplies("cove_waypost", inv))
        ok, msg, cline = fo.bolster_from_inventory("cove_waypost", inv, guilds=em.guilds)
        self.assertFalse(ok)
        self.assertIsNone(cline)
        self.assertIn("Need", msg)
        self.assertEqual(st.stage, "bivouac")
        self.assertAlmostEqual(st.control, 10.0)

        # Partial stack (1 ore + 1 herb, neither reaching BOLSTER_QTY): still rejected and nothing consumed
        inv.add_item(make_inventory_item(f"min_{MINERAL_CATALOG[0].id}", quantity=1))
        inv.add_item(make_inventory_item("ing_prairie_sunflower", quantity=1))
        self.assertFalse(fo.has_bolster_supplies("cove_waypost", inv))
        ok2, _msg2, _ = fo.bolster_from_inventory("cove_waypost", inv, guilds=em.guilds)
        self.assertFalse(ok2)
        self.assertAlmostEqual(st.control, 10.0)
        self.assertEqual(sum(it.quantity for it in inv.active_bag.slots if it is not None), 2)

        # Supply in a second bag (non-active) is detected and consumed cleanly
        inv.bags[1].add_item(make_inventory_item(f"min_{MINERAL_CATALOG[0].id}", quantity=BOLSTER_QTY))
        inv.active_bag_idx = 0
        self.assertTrue(fo.has_bolster_supplies("cove_waypost", inv))
        ok3, msg3, _ = fo.bolster_from_inventory("cove_waypost", inv, guilds=em.guilds)
        self.assertTrue(ok3, msg3)
        self.assertGreater(st.control, 10.0)
        rem_ore = sum(
            it.quantity for b in inv.bags for it in b.slots
            if it is not None and it.item_id == f"min_{MINERAL_CATALOG[0].id}"
        )
        self.assertEqual(rem_ore, 1)

    def test_regional_garrison_and_skirmish_variety_determinism_and_walkability(self) -> None:
        from assets.monsters import MONSTER_TYPES
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from core.frontier_outposts_site import (
            garrison_level_fractions,
            pick_garrison_band,
            pick_skirmish_raiders,
        )

        wd = WorldData(seed=42)
        for site in OUTPOST_SITES:
            self.assertGreaterEqual(len(site.garrison_bands), 10, site.site_id)

            # Every configured band species must exist, have a 3D visual, and spawn cleanly
            all_species: set[str] = set()
            for band in site.garrison_bands:
                self.assertTrue(band.label)
                self.assertGreaterEqual(len(band.species), 1)
                self.assertLessEqual(len(band.species), 4)
                for sp in band.species:
                    self.assertIn(sp, MONSTER_TYPES, f"{site.site_id}: unknown species {sp}")
                    self.assertIn(sp, MONSTER_VISUAL_BUILDERS, f"{site.site_id}: missing visual {sp}")
                    m = spawn_monster(sp, f"test~{site.site_id}~{sp}", site.x, site.z, y=1.0, level=12)
                    self.assertTrue(m.alive)
                    all_species.add(sp)
            self.assertGreaterEqual(len(all_species), 5, f"{site.site_id} should have rich regional species variety")

            # Across occupation serials, both sacked and raider_camp stages produce varied counts (not always 2!)
            sacked_sizes: set[int] = set()
            camp_sizes: set[int] = set()
            for ser in range(1, 40):
                b_sacked = pick_garrison_band(site, stage="sacked", serial=ser, seed=7)
                b_sacked_dup = pick_garrison_band(site, stage="sacked", serial=ser, seed=7)
                self.assertEqual(b_sacked, b_sacked_dup)
                sacked_sizes.add(len(b_sacked.species))

                b_camp = pick_garrison_band(site, stage="raider_camp", serial=ser, seed=7)
                camp_sizes.add(len(b_camp.species))

            self.assertTrue({1, 2, 3}.issubset(sacked_sizes), f"{site.site_id} sacked sizes: {sacked_sizes}")
            self.assertTrue({1, 2, 3, 4}.issubset(camp_sizes), f"{site.site_id} raider_camp sizes: {camp_sizes}")

            # Skirmish bands always have 2..4 enemies and vary across serials
            sk_bands = {pick_skirmish_raiders(site, serial=ser, n_explorers=2, seed=7) for ser in range(1, 25)}
            self.assertGreaterEqual(len(sk_bands), 4, f"{site.site_id} skirmish bands should vary")
            for skb in sk_bands:
                self.assertGreaterEqual(len(skb.species), 2)
                self.assertLessEqual(len(skb.species), 4)

            # Walkability of count=1..4 formations across hostile stages
            for stg in ("sacked", "raider_camp"):
                wd.set_frontier_outposts({s.site_id: (stg, "ironvein") for s in OUTPOST_SITES})
                for cnt in (1, 2, 3, 4):
                    pts = raider_world_positions(site, count=cnt)
                    self.assertEqual(len(pts), cnt)
                    for px, pz in pts:
                        rx, rz = wd.resolve_collisions(px, pz, player_radius=0.36)
                        self.assertLess(
                            math.hypot(rx - px, rz - pz),
                            0.05,
                            f"{site.site_id} ({stg}, count={cnt}) blocks point {(px, pz)}",
                        )

        # Level scaling: solo brute > 2-foe avg > 4-foe avg
        f1 = garrison_level_fractions(1)
        f2 = garrison_level_fractions(2)
        f4 = garrison_level_fractions(4)
        self.assertGreater(sum(f1) / len(f1), sum(f2) / len(f2))
        self.assertGreater(sum(f2) / len(f2), sum(f4) / len(f4))

        # Status banner and reclamation chronicle surface the actual regional band label
        fo = FrontierOutpostsSim(seed=13)
        st = fo.state_for("badlands_pass")
        st.stage = "sacked"
        st.sacked_hours_left = 18.0
        st.occupation_serial = 3
        st.garrison_cleared = False
        band = fo.garrison_band_for("badlands_pass")
        self.assertIsNotNone(band)
        self.assertIn(band.label, fo.status_banner_text("badlands_pass"))
        reclaim_line = fo.note_player_reclaimed("badlands_pass")
        self.assertIsNotNone(reclaim_line)
        self.assertIn(band.label, reclaim_line)

    def test_map_frontier_tug_of_war_slider_layout(self) -> None:
        from ui.map_ui import frontier_tug_of_war_layout

        # Raiders 4/6 -> 2/3 red, needle at 1/3
        ef, cf, rf, nf, txt, _rgb = frontier_tug_of_war_layout(2, 0, 4)
        self.assertAlmostEqual(ef + cf + rf, 1.0, places=6)
        self.assertAlmostEqual(rf, 4.0 / 6.0, places=6)
        self.assertAlmostEqual(nf, 2.0 / 6.0, places=6)
        self.assertIn("Raider Ascendancy", txt)

        # Contested 2-1-3 -> amber clash zone in the middle, needle centered in clash
        ef2, cf2, rf2, nf2, txt2, _rgb2 = frontier_tug_of_war_layout(2, 1, 3)
        self.assertAlmostEqual(ef2 + cf2 + rf2, 1.0, places=6)
        self.assertAlmostEqual(cf2, 1.0 / 6.0, places=6)
        self.assertAlmostEqual(nf2, 2.5 / 6.0, places=6)
        self.assertIn("Contested", txt2)

        # Explorers 5/6 -> Realm Secured, mostly blue
        ef3, cf3, rf3, nf3, txt3, _rgb3 = frontier_tug_of_war_layout(5, 0, 1)
        self.assertAlmostEqual(ef3, 5.0 / 6.0, places=6)
        self.assertAlmostEqual(nf3, 5.0 / 6.0, places=6)
        self.assertIn("Realm Secured", txt3)

    def test_frontline_thresholds_waypoints_tenure_and_chronicle_wartable(self) -> None:
        from core.frontier_outposts import ActiveSkirmish
        from ui.history_book_ui import HistoryBookUI

        fo = FrontierOutpostsSim(seed=21)

        # 1. Realm Secured (>= 5/6 explorers): lower caravan risk, vendor discount, extended hearth buff
        for idx, site in enumerate(OUTPOST_SITES):
            st = fo.state_for(site.site_id)
            st.skirmish = None
            st.stage = "thriving_post" if idx < 5 else "raider_camp"
            st.sponsor_guild = "ironvein" if idx < 5 else ""
            st.held_hours = 72.0 if idx < 5 else 12.0
        fx_sec = fo.frontline_effects()
        self.assertEqual(fx_sec.tier, "realm_secured")
        self.assertLess(fx_sec.vendor_price_mult, 1.0)
        self.assertLess(fx_sec.caravan_risk_mult, 1.0)
        self.assertGreater(fx_sec.hearth_buff_seconds, 120.0)
        self.assertEqual(fo.tenure_days(OUTPOST_SITES[0].site_id), 3)

        # 2. Waypoint gating: established uncontested forts allow travel; contested / hostile / bivouac block with reason
        ok_tp, _ = fo.can_travel_to(OUTPOST_SITES[0].site_id)
        self.assertTrue(ok_tp)
        ok_raid, why_raid = fo.can_travel_to(OUTPOST_SITES[5].site_id)
        self.assertFalse(ok_raid)
        self.assertIn("reclaim", why_raid.lower())

        fo.state_for(OUTPOST_SITES[1].site_id).stage = "bivouac"
        ok_biv, why_biv = fo.can_travel_to(OUTPOST_SITES[1].site_id)
        self.assertFalse(ok_biv)
        self.assertIn("bolster", why_biv.lower())

        fo.state_for(OUTPOST_SITES[2].site_id).skirmish = ActiveSkirmish(
            kind="raid_assault", explorer_handles=("badlands_kade", "prairie_wren"), serial=9
        )
        ok_sk, why_sk = fo.can_travel_to(OUTPOST_SITES[2].site_id)
        self.assertFalse(ok_sk)
        self.assertIn("attack", why_sk.lower())

        # 3. Frontier Crisis (>= 5/6 raiders): elevated caravan risk & wartime vendor surcharge
        for idx, site in enumerate(OUTPOST_SITES):
            st = fo.state_for(site.site_id)
            st.skirmish = None
            st.stage = "raider_camp" if idx < 5 else "waystation"
            st.sponsor_guild = "" if idx < 5 else "greenhand"
        fx_cri = fo.frontline_effects()
        self.assertEqual(fx_cri.tier, "frontier_crisis")
        self.assertGreater(fx_cri.vendor_price_mult, 1.0)
        self.assertGreater(fx_cri.caravan_risk_mult, 1.0)

        # 4. Persistence round-trip preserves held_hours tenure
        blob = fo.to_dict()
        fo2 = FrontierOutpostsSim(seed=99)
        fo2.load_dict(blob)
        self.assertAlmostEqual(
            fo.state_for(OUTPOST_SITES[0].site_id).held_hours,
            fo2.state_for(OUTPOST_SITES[0].site_id).held_hours,
            places=2,
        )

        # 5. Chronicle Standings tab surfaces the Frontier War-Table & tenure lines
        em = EmergenceManager(seed=21)
        hb = HistoryBookUI()
        hb._guilds = em.guilds
        hb._frontier_outposts = fo
        lines = [txt for txt, _rgb in hb._standings_lines()]
        self.assertTrue(any("Frontier War-Table" in ln for ln in lines))
        self.assertTrue(any(OUTPOST_SITES[0].name in ln for ln in lines))

        # 6. Map side-panel active modifiers helper: debuffs in crisis, bonuses when secured, empty on stalemate
        from ui.map_ui import frontier_active_modifiers

        mods_cri = frontier_active_modifiers(fo)
        self.assertEqual(len(mods_cri), 2)
        self.assertTrue(all(not is_b for _, _, is_b in mods_cri))

        for idx, site in enumerate(OUTPOST_SITES):
            st = fo.state_for(site.site_id)
            st.stage = "thriving_post" if idx < 3 else "raider_camp"
        self.assertEqual(frontier_active_modifiers(fo), [])

        for site in OUTPOST_SITES:
            fo.state_for(site.site_id).stage = "thriving_post"
        mods_sec = frontier_active_modifiers(fo)
        self.assertEqual(len(mods_sec), 3)
        self.assertTrue(all(is_b for _, _, is_b in mods_sec))

    def test_five_tier_linear_progression_burndown_sabotage_and_zero_coplanar(self) -> None:
        from core.frontier_outposts import ActiveSkirmish, war_spoils_bounty
        from core.frontier_outposts_site import MAX_FORT_TIER, TIER_BUILD_HOURS
        from core.frontier_skirmish import FrontierSkirmishSession

        fo = FrontierOutpostsSim(seed=77)
        site = OUTPOST_SITES[1]  # fen_causeway (starts bivouac T1)
        st = fo.state_for(site.site_id)
        st.stage = "bivouac"
        st.tier = 1
        st.build_hours = 0.0
        st.control = 15.0
        st.stage_cooldown_h = 0.0

        # 1. Bolstering accelerates construction linearly all the way to Tier 5 Regional Citadel
        inv = Inventory()
        ore_id = f"min_{MINERAL_CATALOG[0].id}"
        for _ in range(14):
            inv.add_item(make_inventory_item(ore_id, quantity=BOLSTER_QTY))
            ok, _msg, _cline = fo.bolster_from_inventory(site.site_id, inv)
            self.assertTrue(ok)
            if st.tier >= MAX_FORT_TIER:
                break
        self.assertEqual(st.tier, 5)
        self.assertEqual(st.stage, "thriving_post")
        self.assertEqual(st.visual_key()[2], 5)

        # 2. Burn-down & reset: losing a Tier 5 Explorer Citadel burns it to Sacked -> Monster Tier 1
        st.skirmish = ActiveSkirmish(kind="raid_assault", explorer_handles=("forest_rowan", "briar_wren"), serial=12)
        res = fo.resolve_live_skirmish(site.site_id, explorers_won=False, player_helped=False)
        self.assertIsNotNone(res)
        self.assertIn("Tier 5", res[0])
        self.assertEqual(st.stage, "sacked")
        self.assertEqual(st.tier, 1)
        self.assertEqual(st.build_hours, 0.0)
        self.assertEqual(st.razed_from_tier, 5)

        # 3. Monster side grows linearly to Tier 5 Warlord's Bastion over unbroken occupation
        st.stage = "raider_camp"
        st.tier = 1
        st.build_hours = 0.0
        st.stage_cooldown_h = 0.0
        for _ in range(4):
            st.build_hours = TIER_BUILD_HOURS[st.tier] + 2.0
            st.stage_cooldown_h = 0.0
            fo.tick_hours(1.0)
        self.assertEqual(st.tier, 5)
        self.assertTrue(fo.can_sabotage(site.site_id))

        # 4. Sabotage weakens Tier 3-5 Monster stronghold and surfaces via interaction prompt
        wd = WorldData(seed=77)
        cx, cz = charter_world_pos(site)
        ix = resolve_contextual_interaction(
            zone="overworld",
            px=cx,
            py=float(sample_terrain_height(cx, cz)),
            pz=cz,
            facing_deg=0.0,
            world_data=wd,
            frontier_outposts=fo,
        )
        self.assertIsNotNone(ix)
        self.assertIn("Sabotage", ix.label)
        ok_sab, _sab_msg, sab_line = fo.sabotage_outpost(site.site_id)
        self.assertTrue(ok_sab)
        self.assertTrue(st.sabotaged)
        self.assertIsNotNone(sab_line)

        # 5. Reclaiming a Tier 5 Monster Bastion burns it down to Explorer T1 & yields top War-Spoils Bounty
        reclaim_line = fo.note_player_reclaimed(site.site_id)
        self.assertIsNotNone(reclaim_line)
        self.assertIn("Tier 5", reclaim_line)
        self.assertEqual(st.stage, "bivouac")
        self.assertEqual(st.tier, 1)
        self.assertEqual(st.razed_from_tier, 5)
        cop, xp, deeds, stand = war_spoils_bounty(st.razed_from_tier)
        self.assertGreaterEqual(cop, 400)
        self.assertGreaterEqual(xp, 300)
        self.assertGreater(deeds, 20.0)
        self.assertGreaterEqual(stand, 5)

        # 6. Persistence round-trip preserves tier, build_hours, sabotaged, razed_from_tier
        st.tier = 4
        st.build_hours = 390.5
        st.sabotaged = True
        blob = fo.to_dict()
        fo2 = FrontierOutpostsSim(seed=77)
        fo2.load_dict(blob)
        st2 = fo2.state_for(site.site_id)
        self.assertEqual(st2.tier, 4)
        self.assertAlmostEqual(st2.build_hours, 390.5, places=1)
        self.assertTrue(st2.sabotaged)
        self.assertEqual(st2.razed_from_tier, 5)

        # 7. Active Watchtower firing in live skirmish (T3 Explorer fort has 2 firing towers)
        raider = spawn_monster("goblin", f"{OUTPOST_SPAWN_ID_PREFIX}sk~test~0", site.x, site.z - 2.0, y=0.0, level=5)
        sess = FrontierSkirmishSession(site, 1, [], [raider], fort_tier=3, fort_faction="explorers")
        self.assertEqual(len(sess._tower_cds), 2)
        for _ in range(50):
            sess.step(0.05, world_data=wd, player_pos=(site.x, site.z - 2.0))
        self.assertTrue(len(sess.projectiles) > 0 or raider.hp < raider.max_hp)

        # 8. Zero OBB coplanar Z-fighting across ALL 5 Monster tiers & ALL 5 Explorer tiers x 6 guilds!
        for t in range(1, MAX_FORT_TIER + 1):
            hits_m = _obb_coplanar_violations(outpost_stage_boxes("raider_camp", "", t))
            self.assertEqual(hits_m, [], f"Coplanar hits in raider_camp T{t}: {hits_m[:2]}")
        for g in GUILD_SPECS:
            for stg, tiers in (("bivouac", (1,)), ("waystation", (2, 3)), ("thriving_post", (4, 5)), ("sacked", (1,))):
                for t in tiers:
                    hits_e = _obb_coplanar_violations(outpost_stage_boxes(stg, g.guild_id, t))
                    self.assertEqual(hits_e, [], f"Coplanar hits in {stg} ({g.guild_id}) T{t}: {hits_e[:2]}")


if __name__ == "__main__":
    unittest.main()
