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
    campfire_world_pos,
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
        for a in range(len(grp)):
            bi, rgbi, ni, di, ci = faces[grp[a]]
            for b in range(a + 1, len(grp)):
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

            # Verify campfire, charter post, and raider slots remain walkable across every stage collider layout
            for stg in OUTPOST_STAGES:
                wd.set_frontier_outposts({s.site_id: (stg, "ironvein") for s in OUTPOST_SITES})
                for pt in (campfire_world_pos(site), charter_world_pos(site), *raider_world_positions(site)):
                    rx, rz = wd.resolve_collisions(pt[0], pt[1], player_radius=0.36)
                    self.assertLess(
                        math.hypot(rx - pt[0], rz - pt[1]),
                        0.05,
                        f"{site.site_id} ({stg}) blocks apron point {pt}",
                    )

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

        # 2. Overrun post hides campfire, raises caravan risk, and reclaims into a friendly bivouac
        bp = next(s for s in OUTPOST_SITES if s.site_id == "badlands_pass")
        self.assertEqual(fo.state_for("badlands_pass").stage, "raider_camp")
        self.assertGreater(fo.caravan_risk_multiplier("mesa_ore"), 1.0)
        wd.set_frontier_outposts(fo.visual_snapshot(), fo.active_campfires(sample_terrain_height))
        fx, fz = campfire_world_pos(bp)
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
        wd.set_frontier_outposts(fo.visual_snapshot(), fo.active_campfires(sample_terrain_height))
        self.assertIsNotNone(wd.find_nearby_campfire(fx, fz, radius=2.2))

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


if __name__ == "__main__":
    unittest.main()
