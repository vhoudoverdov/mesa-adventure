"""Tests for fort tower upgrades, Arrow/Ballista Bastions, ambush/raid suppression, and perched archers."""
from __future__ import annotations

import math
import unittest
from types import SimpleNamespace

from core.fort_garrison import (
    LIVE_TROOP_SLOTS,
    TOWER_UPGRADES,
    FortHolding,
    FortHoldings,
)
from core.fort_works import WORK_BY_ID
from core.frontier_outposts import FrontierOutpostsSim
from core.frontier_outposts_site import OUTPOST_SITES, OUTPOST_SITE_BY_ID
from core.frontier_skirmish import FrontierSkirmishSession, troop_perch_positions
from core.war_table import GARRISON, RAIDERS, WarTableAI, WarTableBattle, raid_battle
from world.fort_works_visuals import works_boxes


class _DummyWorld:
    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        return 0.0, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
        return x, z


class _DummyRaider:
    def __init__(self, rid: str, x: float, z: float, hp: int = 80, dmg: int = 8) -> None:
        self.id = rid
        self.x = x
        self.y = 0.0
        self.z = z
        self.hp = hp
        self.max_hp = hp
        self.attack_damage = dmg
        self.attack_range = 2.0
        self.attack_cooldown = 1.5
        self.move_speed = 3.2
        self.collision_radius = 0.55
        self.alive = True
        self.removed = False
        self.engaged = False
        self.facing_deg = 0.0
        self.walk_phase = 0.0
        self.hit_flash_timer = 0.0
        self.since_hit = 0.0
        self.attack_swing_timer = 0.0

    def take_damage(self, dmg: int, from_x: float, from_z: float) -> None:
        self.hp = max(0, self.hp - int(dmg))
        if self.hp <= 0:
            self.alive = False


class _DummySP:
    def __init__(self, handle: str, x: float, y: float, z: float, unit_id: str, role: str, perched: bool) -> None:
        self.profile = SimpleNamespace(handle=handle)
        self.gear = None
        self.x = x
        self.y = y
        self.z = z
        self.ground_y = y
        self.facing_deg = 0.0
        self.speed_ratio = 0.0
        self.walk_phase = 0.0
        self.fight_swing = False
        self.chat_text = ""
        self.chat_until = 0.0
        self.skirmish_hp = 0
        self.skirmish_max_hp = 0
        self.skirmish_hit_flash = 0.0
        self.skirmish_heal_flash = 0.0
        self.troop_unit = unit_id
        self.troop_power = 1.0
        self.troop_role = role
        self.troop_perched = perched


class FortTowersTests(unittest.TestCase):
    def _chartered_sim(self, tier: int = 4) -> tuple[FrontierOutpostsSim, str]:
        sim = FrontierOutpostsSim(seed=42)
        sid = OUTPOST_SITES[0].site_id
        st = sim.states[sid]
        st.stage = "thriving_post"
        st.tier = tier
        st.control = 80.0
        st.player_contrib = 60.0
        h = FortHolding(site_id=sid, serial=st.occupation_serial, treasury=10_000)
        sim.holdings.forts[sid] = h
        return sim, sid

    def test_tower_upgrades_persist_and_boost_passive_effects(self) -> None:
        sim, sid = self._chartered_sim(tier=4)
        h = sim.holdings.get(sid)
        assert h is not None
        base_def = sim.holdings.defense_bonus(sid, tier=4)
        base_ambush = sim.holdings.escort_multiplier(sid)
        base_relief = sim.holdings.raid_relief(sid)
        base_push = sim.holdings.push_bonus(sid)
        base_toll = h.toll_bonus
        base_loss = sim.holdings.loss_mult(sid)

        # Must upgrade sequentially
        ok, _ = sim.upgrade_tower(sid, 2)
        self.assertFalse(ok)
        for lvl in (1, 2, 3):
            ok, msg = sim.upgrade_tower(sid, lvl)
            self.assertTrue(ok, msg)
            self.assertEqual(h.tower_level, lvl)

        self.assertGreater(sim.holdings.defense_bonus(sid, tier=4), base_def)
        self.assertLess(sim.holdings.escort_multiplier(sid), base_ambush)
        self.assertGreater(sim.holdings.raid_relief(sid), base_relief)
        self.assertGreater(sim.holdings.push_bonus(sid), base_push)
        self.assertGreater(h.toll_bonus, base_toll)
        self.assertLess(sim.holdings.loss_mult(sid), base_loss)

        # Round-trip persistence
        rebuilt_h = FortHolding.from_dict(sid, h.to_dict())
        assert rebuilt_h is not None
        self.assertEqual(rebuilt_h.tower_level, 3)

    def test_defensive_works_suppress_ambushes_and_build_3d_meshes(self) -> None:
        sim, sid = self._chartered_sim(tier=4)
        h = sim.holdings.get(sid)
        assert h is not None
        self.assertIn("archer_tower", WORK_BY_ID)
        self.assertIn("ballista_bastion", WORK_BY_ID)
        base_wagon_risk = sim.wagon_risk(sid, "market")
        h.works.extend(["archer_tower", "ballista_bastion"])
        self.assertLess(sim.wagon_risk(sid, "market"), base_wagon_risk)
        self.assertGreater(h.toll_bonus, 0.0)

        # 3D BoxSpec models build cleanly at both scaffolding and finished phases
        boxes = works_boxes(((0, "archer_tower", 3), (1, "archer_tower", 8), (2, "ballista_bastion", 8)), lambda _x, _z: 0.0)
        self.assertGreater(len(boxes), 40)

    def test_live_roster_reuses_rig_budget_for_perched_ranged_troops(self) -> None:
        sim, sid = self._chartered_sim(tier=4)
        h = sim.holdings.get(sid)
        assert h is not None
        h.troops = {"captain": 1, "shieldwall": 3, "crossbowman": 2, "ballista": 1}
        roster = sim.holdings.live_roster(sid, tier=4)
        self.assertEqual(len(roster), LIVE_TROOP_SLOTS)
        unit_ids = [u for u, _i in roster]
        self.assertIn("ballista", unit_ids)
        self.assertIn("crossbowman", unit_ids)
        self.assertIn("captain", unit_ids)

        site = OUTPOST_SITE_BY_ID[sid]
        positions = troop_perch_positions(site, roster, fort_tier=4, tower_level=2, fort_works=("archer_tower",))
        perched_count = sum(1 for _x, _z, _f, dy in positions if dy > 0.0)
        ground_count = sum(1 for _x, _z, _f, dy in positions if dy == 0.0)
        self.assertEqual(perched_count, 2)
        self.assertEqual(ground_count, 2)

    def test_perched_archers_and_bastions_fire_in_live_skirmish(self) -> None:
        site = OUTPOST_SITES[0]
        world = _DummyWorld()
        sp_archer = _DummySP("Crossbowman Bren", site.x - 0.55, 2.55, site.z + 0.78, "crossbowman", "ranger", True)
        sp_ballista = _DummySP("Ballista Crew Ivo", site.x + 2.35, 2.65, site.z + 2.55, "ballista", "ranger", True)
        sp_guard = _DummySP("Shieldwall Hale", site.x, 0.0, site.z - 2.0, "shieldwall", "fighter", False)
        raider_small = _DummyRaider("r1", site.x, site.z - 8.0, hp=60)
        raider_brute = _DummyRaider("r2", site.x + 2.0, site.z - 10.0, hp=180)
        sess = FrontierSkirmishSession(
            site, 1, [sp_guard, sp_archer, sp_ballista], [raider_small, raider_brute],
            fort_tier=4, fort_faction="explorers", tower_level=3, fort_works=("archer_tower", "ballista_bastion"),
        )
        start_ax, start_az = sp_archer.x, sp_archer.z
        fired_any = False
        for _ in range(90):
            sess.step(0.05, world_data=world)
            if sess.projectiles:
                fired_any = True
        self.assertTrue(fired_any)
        # Perched archer stayed on the tower platform
        self.assertAlmostEqual(sp_archer.x, start_ax, places=4)
        self.assertAlmostEqual(sp_archer.z, start_az, places=4)
        self.assertGreater(sp_archer.y, 2.0)

    def test_war_table_tower_upgrades_and_bastions(self) -> None:
        sid = OUTPOST_SITES[0].site_id
        b = raid_battle(
            sid, tier=2, troops={"militia": 2, "crossbowman": 2},
            strengths={"militia": [10, 10], "crossbowman": [10, 10]},
            heroes=("cactus_jack",), band_label="Raiders", species=("orc", "goblin", "ogre"),
            seed=99, tower_level=3, fort_works=("archer_tower", "ballista_bastion"),
        )
        # T2 fort normally has 1 tower, but Arrow Bastion / Lv2+ gives both wall towers
        self.assertEqual(len(b.towers), 2)
        # Persistence round-trip
        rt = WarTableBattle.from_dict(b.to_dict())
        assert rt is not None
        self.assertEqual(rt.tower_level, 3)
        self.assertEqual(rt.fort_works, ("archer_tower", "ballista_bastion"))
        WarTableAI.play_out(b)
        self.assertTrue(b.finished)
        self.assertTrue(any(ev.kind == "tower" and "Ballista Bastion" in ev.text for ev in b.events))


if __name__ == "__main__":
    unittest.main()
