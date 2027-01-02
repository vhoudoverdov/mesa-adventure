"""Tests for live Frontier Outpost skirmish staging window, multi-wave assaults, and combat pacing."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from core.fort_garrison import TROOP_BY_ID
from core.frontier_outposts_site import OUTPOST_SITES, WALL_SOUTH_Z, world_to_local
from core.frontier_skirmish import (
    CHARTERED_RAID_STAGING_SECONDS,
    FrontierSkirmishSession,
    skirmish_raider_positions,
    skirmish_staging_positions,
    skirmish_wave_plan,
    troop_perch_positions,
)
from world.overworld_data import WorldData


class _DummyWorld:
    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        return 0.0, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
        return x, z

    def fort_waypoint(self, x: float, z: float, tx: float, tz: float) -> tuple[float, float]:
        return tx, tz


class _DummyRaider:
    def __init__(self, rid: str, x: float, z: float, hp: int = 120, dmg: int = 14, temperament: str = "aggressive") -> None:
        self.id = rid
        self.x = x
        self.y = 0.0
        self.z = z
        self.hp = hp
        self.max_hp = hp
        self.attack_damage = dmg
        self.attack_range = 2.0
        self.attack_cooldown = 1.55
        self.move_speed = 3.15
        self.collision_radius = 0.55
        self.alive = True
        self.removed = False
        self.engaged = False
        self.facing_deg = 0.0
        self.walk_phase = 0.0
        self.hit_flash_timer = 0.0
        self.since_hit = 0.0
        self.attack_swing_timer = 0.0
        self.temperament = temperament

    def take_damage(self, dmg: int, from_x: float, from_z: float) -> None:
        self.hp = max(0, self.hp - int(dmg))
        if self.hp <= 0:
            self.alive = False


def _dummy_sp(handle: str, x: float, y: float, z: float, *, unit_id: str = "", role: str = "fighter",
              power: float = 1.0, perched: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        profile=SimpleNamespace(handle=handle),
        gear=None,
        x=x,
        y=y,
        z=z,
        ground_y=0.0,
        facing_deg=0.0,
        speed_ratio=0.0,
        walk_phase=0.0,
        fight_swing=False,
        chat_text="",
        chat_until=0.0,
        skirmish_hp=0,
        skirmish_max_hp=0,
        skirmish_hit_flash=0.0,
        skirmish_heal_flash=0.0,
        troop_unit=unit_id,
        troop_power=power,
        troop_role=role,
        troop_perched=perched,
    )


class FrontierSkirmishPacingTests(unittest.TestCase):
    def test_approach_positions_are_dry_and_outside_south_gate(self) -> None:
        wd = WorldData(seed=19)
        for site in OUTPOST_SITES:
            pts = skirmish_raider_positions(site, count=5)
            self.assertEqual(len(pts), 5)
            for wx, wz in pts:
                _gy, in_water = wd.sample_ground(wx, wz)
                self.assertFalse(in_water, f"{site.site_id} approach point in water")
                _lx, lz = world_to_local(site, wx, wz)
                self.assertLess(lz, WALL_SOUTH_Z - 2.0, f"{site.site_id} raider spawned inside South gate")

    def test_wave_plan_scales_with_fort_defenses_grand_siege_and_strength(self) -> None:
        base = ("goblin", "goblin", "orc", "keep_sapper")
        w_t1 = skirmish_wave_plan(base[:2], fort_tier=1, troop_count=0, tower_count=0)
        self.assertEqual(len(w_t1), 1)

        w_t3 = skirmish_wave_plan(base[:3], fort_tier=3, troop_count=2, tower_count=2)
        self.assertEqual(len(w_t3), 2)

        w_t5 = skirmish_wave_plan(base, fort_tier=5, troop_count=4, tower_count=4)
        self.assertEqual(len(w_t5), 3)
        self.assertEqual(sum(len(w) for w in w_t5), 12)

        w_gs = skirmish_wave_plan(base, fort_tier=5, troop_count=4, tower_count=4, grand_siege=True)
        self.assertEqual(len(w_gs), 4)
        self.assertEqual(sum(len(w) for w in w_gs), 16)

        w_weak = skirmish_wave_plan(base, fort_tier=5, troop_count=4, tower_count=4, strength=0.5)
        self.assertLess(sum(len(w) for w in w_weak), sum(len(w) for w in w_t5))
        self.assertGreaterEqual(sum(len(w) for w in w_weak), 4)

        w_push = skirmish_wave_plan(base, fort_tier=5, troop_count=4, tower_count=4, kind="explorer_push")
        self.assertEqual(len(w_push), 1)

    def test_chartered_staging_holds_combat_until_timer_or_player_attack(self) -> None:
        site = OUTPOST_SITES[0]
        wd = _DummyWorld()
        exp_pos = skirmish_staging_positions(site, 2)
        explorers = [_dummy_sp(f"exp{i}", x, 0.0, z) for i, (x, z, _f) in enumerate(exp_pos)]
        r_pos = skirmish_raider_positions(site, 3)
        raiders = [_DummyRaider(f"r{i}", x, z, temperament="passive") for i, (x, z) in enumerate(r_pos)]
        sess = FrontierSkirmishSession(
            site, 1, explorers, raiders, fort_tier=5, fort_faction="explorers",
            tower_level=3, fort_works=("archer_tower", "ballista_bastion"),
            staging_seconds=CHARTERED_RAID_STAGING_SECONDS,
        )
        # Step 4 seconds (halfway through staging): no damage, still passive, no projectiles
        for _ in range(80):
            outcome, _ = sess.step(0.05, world_data=wd)
            self.assertIsNone(outcome)
        self.assertGreater(sess.staging_left, 3.5)
        self.assertTrue(all(r.hp == r.max_hp and r.temperament == "passive" for r in raiders))
        self.assertEqual(sess.projectiles, [])

        # Player strikes a raider early -> staging breaks immediately and raiders turn aggressive
        raiders[0].take_damage(10, site.x, site.z)
        sess.step(0.05, world_data=wd)
        self.assertEqual(sess.staging_left, 0.0)
        self.assertTrue(sess.player_helped)
        self.assertTrue(all(r.temperament == "aggressive" for r in raiders))

    def test_chartered_t5_multi_wave_skirmish_lasts_beyond_opening_volley(self) -> None:
        site = OUTPOST_SITES[0]
        wd = _DummyWorld()
        exp_pos = skirmish_staging_positions(site, 3)
        explorers = [_dummy_sp(f"exp{i}", x, 0.0, z) for i, (x, z, _f) in enumerate(exp_pos)]
        roster = [("ballista", 0), ("ballista", 1), ("captain", 0), ("shieldwall", 0)]
        t_pos = troop_perch_positions(site, roster, fort_tier=5, tower_level=3, fort_works=("archer_tower", "ballista_bastion"))
        troops = [
            _dummy_sp(f"{u}_{idx}", x, dy, z, unit_id=u, role=TROOP_BY_ID[u].role,
                      power=TROOP_BY_ID[u].power, perched=dy > 0.0)
            for (u, idx), (x, z, _f, dy) in zip(roster, t_pos)
        ]
        waves = skirmish_wave_plan(("goblin", "goblin", "orc", "keep_sapper"), fort_tier=5, troop_count=4, tower_count=4)
        self.assertEqual(len(waves), 3)

        def _spawn_wave(sp_list: tuple[str, ...], w_i: int) -> list[_DummyRaider]:
            return [_DummyRaider(f"w{w_i}_{i}", x, z) for i, (x, z) in enumerate(skirmish_raider_positions(site, len(sp_list)))]

        sess = FrontierSkirmishSession(
            site, 1, [*explorers, *troops], _spawn_wave(waves[0], 0),
            fort_tier=5, fort_faction="explorers", tower_level=3,
            fort_works=("archer_tower", "ballista_bastion"),
            staging_seconds=CHARTERED_RAID_STAGING_SECONDS,
            pending_waves=waves[1:],
        )
        t = 0.0
        outcome = None
        waves_spawned = 1
        while outcome is None and t < 90.0:
            outcome, _ = sess.step(0.05, world_data=wd)
            if sess.needs_next_wave():
                nxt = sess.pop_next_wave()
                assert nxt is not None
                sess.add_wave_raiders(_spawn_wave(nxt, waves_spawned))
                waves_spawned += 1
            t += 0.05

        self.assertEqual(waves_spawned, 3)
        self.assertIsNotNone(outcome)
        # Total duration includes 8s staging + meaningful multi-wave combat (never a 1s curbstomp)
        self.assertGreater(t, CHARTERED_RAID_STAGING_SECONDS + 10.0)


if __name__ == "__main__":
    unittest.main()
