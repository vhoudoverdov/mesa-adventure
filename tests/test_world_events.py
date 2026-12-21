"""World events: the weekly Ogre Warlord boss (headless sim, monster registration, rig sync)."""
from __future__ import annotations

import math
import random
import unittest
from dataclasses import replace

from assets.npcs.mmo_sim import EVENT_LINGER_SECONDS
from core.explorer_roster import WANDERER_HANDLES
from core.world_events import (
    EVENT_SPECS,
    LIVE_FIGHT_SECONDS,
    OGRE_WARLORD_SPEC,
    UNDERPOWERED_GO_CHANCE,
    WIPE_BOSS_FLOOR,
    YETI_PATRIARCH_SPEC,
    WorldEventSim,
    explorer_skill,
)

_SPEC = OGRE_WARLORD_SPEC


def _sim(spec=_SPEC, seed: int = 7, **overrides) -> WorldEventSim:
    if overrides:
        spec = replace(spec, **overrides)
    sim = WorldEventSim(rng=random.Random(seed), specs={spec.event_id: spec})
    sim.state.spawn_countdown = 1.0
    return sim


def _run(sim: WorldEventSim, hours: int) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for _ in range(hours):
        out += sim.tick_hours(1.0)
    return out


def _join_everyone(**overrides) -> WorldEventSim:
    """A spec on which the first recruiting hour already produces a full party."""
    return _sim(lead_interest=5.0, join_interest=5.0, **overrides)


class TestOgreWarlordMonster(unittest.TestCase):
    def test_registered_with_level_visual_and_no_ecology_respawn(self) -> None:
        from assets.monsters import MONSTER_TYPES, Ogre, OgreWarlord, spawn_monster
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from core.ecology import EcologySim
        from core.leveling import MONSTER_LEVEL_XP

        self.assertIs(MONSTER_TYPES["ogre_warlord"], OgreWarlord)
        self.assertTrue(issubclass(OgreWarlord, Ogre))
        self.assertIn("ogre_warlord", MONSTER_LEVEL_XP)
        self.assertIn("ogre_warlord", MONSTER_VISUAL_BUILDERS)
        self.assertIsNone(EcologySim.pool_key("monster", "ogre_warlord"))  # a killed boss never respawns by ticket

        boss = spawn_monster("ogre_warlord", "w", 0.0, 0.0, seed=1)
        ogre = spawn_monster("ogre", "o", 0.0, 0.0, seed=1)
        self.assertEqual(boss.name, "Ogre Warlord")
        self.assertGreater(boss.max_hp, ogre.max_hp * 4)
        self.assertGreater(boss.attack_damage, ogre.attack_damage)
        self.assertGreater(boss.level, ogre.level)
        self.assertGreater(boss.collision_radius, ogre.collision_radius)

    def test_warlord_bone_extras_add_no_z_fighting_faces(self) -> None:
        """The Warlord rig reuses the Ogre rig (which carries 10 inherited coplanar faces at this scale); its bone,
        skull, spike and war-paint extras must not add any."""
        import json
        from pathlib import Path

        from tests.test_monsters_companions import _coplanar_violations

        root = Path(__file__).resolve().parent.parent
        data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        by_id = {m["id"]: m for m in data["monsters"]}
        self.assertIn("ogre_warlord", by_id)
        self.assertEqual(by_id["ogre_warlord"]["family"], "humanoid")
        self.assertGreater(by_id["ogre_warlord"]["part_count"], by_id["ogre"]["part_count"] + 30)
        violations = _coplanar_violations("ogre_warlord", by_id["ogre_warlord"]["model"])
        self.assertLessEqual(len(violations), 10, violations)

    def test_spec_places_meet_at_the_two_badlands_chests(self) -> None:
        from world.overworld_data import BADLANDS_CENTER, WorldData

        bx, bz = BADLANDS_CENTER
        self.assertEqual((bx, bz), (-126.0, 8.0))  # core.world_events mirrors this constant
        world = WorldData()
        chests = [m for m in world.monsters if m.id in ("badlands_test_loot_chest", "badlands_test_locked_chest")]
        self.assertEqual(len(chests), 2)
        mx, mz = _SPEC.meet
        for c in chests:
            self.assertLess(math.hypot(c.x - mx, c.z - mz), 6.0)
        self.assertGreater(math.hypot(_SPEC.boss_pos[0] - mx, _SPEC.boss_pos[1] - mz), 8.0)


class TestWorldEventLifecycle(unittest.TestCase):
    def test_dormant_until_countdown_then_announces_and_spawns(self) -> None:
        sim = _sim()
        sim.state.spawn_countdown = 5.0
        _run(sim, 4)
        self.assertEqual(sim.phase, "dormant")
        self.assertFalse(sim.boss_alive)
        lines = _run(sim, 1)
        self.assertEqual(sim.phase, "recruiting")
        self.assertTrue(sim.boss_alive)
        self.assertTrue(any("Ogre Warlord" in text for _, text in lines))
        kinds = [k for k, _, _ in sim.pop_chat()]
        self.assertIn("system", kinds)

    def test_no_second_event_while_boss_is_up(self) -> None:
        sim = _sim(lead_interest=0.0, join_interest=0.0)
        _run(sim, 1)
        self.assertEqual(sim.state.serial, 1)
        sim.state.spawn_countdown = 0.0
        _run(sim, 5)
        self.assertEqual(sim.state.serial, 1)

    def test_unanswered_call_releases_everyone_and_boss_eventually_withdraws(self) -> None:
        sim = _sim(lead_interest=0.0, join_interest=0.0, recruit_hours=3, linger_hours=4)
        lines = _run(sim, 1 + 3)
        self.assertEqual(sim.phase, "dormant")
        self.assertEqual(sim.party_handles(), [])
        self.assertTrue(any("answered" in t or "raise a party" in t for _, t in lines))
        self.assertTrue(sim.boss_alive)
        lines = _run(sim, 6)
        self.assertFalse(sim.boss_alive)
        self.assertTrue(any("withdrew" in t for _, t in lines))
        self.assertGreater(sim.state.spawn_countdown, 0.0)

    def test_party_limits_and_away_flags(self) -> None:
        sim = _join_everyone(max_party=4)
        _run(sim, 2)  # spawn + first recruiting hour
        self.assertEqual(sim.phase, "mustering")
        self.assertEqual(len(sim.party_handles()), 4)
        self.assertEqual(len(set(sim.party_handles())), 4)
        self.assertTrue(set(sim.party_handles()) <= set(WANDERER_HANDLES))
        self.assertEqual(sim.away_handles(), set(sim.party_handles()))
        self.assertEqual(sim.present_handles(), [])

    def test_lone_volunteer_below_min_party_fails(self) -> None:
        sim = _sim(lead_interest=5.0, join_interest=0.0, recruit_hours=2)
        _run(sim, 1 + 2)
        self.assertEqual(sim.phase, "dormant")
        self.assertEqual(sim.party_handles(), [])

    def test_underpowered_party_is_a_coin_flip_between_going_and_reconsidering(self) -> None:
        go = 0
        trials = 240
        for serial in range(1, trials + 1):
            sim = _sim(power_needed=99.0)
            sim.state.phase = "recruiting"
            sim.state.boss_alive = True
            sim.state.serial = serial
            sim.state.party = list(WANDERER_HANDLES[:3])
            sim.state.leader = sim.state.party[0]
            sim._close_recruiting(sim.spec)
            self.assertIn(sim.phase, ("mustering", "dormant"))
            if sim.phase == "mustering":
                go += 1
                self.assertLess(sim.state.ratio, 1.0)
        self.assertAlmostEqual(UNDERPOWERED_GO_CHANCE, 0.5)
        self.assertGreater(go / trials, 0.40)
        self.assertLess(go / trials, 0.60)

    def test_strong_party_always_goes(self) -> None:
        for serial in range(1, 40):
            sim = _sim(power_needed=0.5)
            sim.state.phase = "recruiting"
            sim.state.boss_alive = True
            sim.state.serial = serial
            sim.state.party = list(WANDERER_HANDLES[: _SPEC.min_party])
            sim.state.leader = sim.state.party[0]
            sim._close_recruiting(sim.spec)
            self.assertEqual(sim.phase, "mustering")

    def test_win_chance_grows_with_party_strength(self) -> None:
        sim = _sim()
        chances = []
        for ratio in (0.2, 0.6, 1.0, 1.5, 3.0):
            sim.state.ratio = ratio
            chances.append(sim.win_chance())
        self.assertEqual(chances, sorted(chances))
        self.assertLessEqual(max(chances), 0.92)
        self.assertGreaterEqual(min(chances), 0.03)

    def test_offscreen_fight_resolves_after_muster_and_chronicles_outcome(self) -> None:
        wins = wipes = 0
        for seed in range(1, 31):
            sim = _join_everyone(power_needed=1.0)
            sim.state.serial = seed * 3  # vary the seeded fight roll
            lines = _run(sim, 1 + 1 + _SPEC.muster_hours + _SPEC.fight_hours + 1)
            self.assertEqual(sim.phase, "dormant", seed)
            text = " | ".join(t for _, t in lines)
            if sim.total_victories:
                wins += 1
                self.assertIn("felled the Ogre Warlord", text)
                self.assertFalse(sim.boss_alive)
                self.assertEqual(len(sim.pop_victors()), _SPEC.max_party)
            else:
                wipes += 1
                self.assertIn("routed by the Ogre Warlord", text)
                self.assertTrue(sim.boss_alive)  # unbeaten, lingering
                self.assertEqual(sim.pop_victors(), [])
            self.assertEqual(sim.party_handles(), [])
            self.assertEqual(sim.away_handles(), set())
        self.assertGreater(wins, 0)
        self.assertGreater(wipes, 0)

    def test_fight_outcome_is_seeded_not_rerolled_by_reload(self) -> None:
        sim = _join_everyone()
        _run(sim, 1 + 1 + _SPEC.muster_hours)
        self.assertEqual(sim.phase, "engaged")
        first = sim.state.outcome
        restored = _sim(seed=999)
        restored.load_dict(sim.to_dict())
        self.assertEqual(restored.state.outcome, first)
        restored._engage(restored.spec)
        self.assertEqual(restored.state.outcome, first)

    def test_live_fight_scripts_boss_hp_and_resolves(self) -> None:
        for seed, want in ((1, "win"), (2, "wipe")):
            sim = _join_everyone()
            _run(sim, 1 + 1 + _SPEC.muster_hours)
            self.assertEqual(sim.phase, "engaged")
            sim.state.outcome = want
            self.assertTrue(sim.begin_live_fight())
            self.assertFalse(sim.begin_live_fight())
            self.assertEqual(set(sim.present_handles()), set(sim.party_handles()))
            self.assertEqual(sim.away_handles(), set())
            self.assertEqual(set(sim.party_stand_positions()), set(sim.party_handles()))
            # a live fight must not also resolve off-screen
            _run(sim, 3)
            self.assertEqual(sim.phase, "engaged")
            prev = 1.0
            dur = sim.live_duration
            self.assertGreaterEqual(dur, 25.0)
            self.assertLessEqual(dur, 75.0)
            wipe_floor = sim.live_wipe_floor
            steps = int(dur / 0.5)
            for _ in range(steps - 1):
                frac = sim.advance_live_fight(0.5)
                self.assertIsNotNone(frac)
                self.assertLessEqual(frac, prev + 1e-9)
                prev = frac
            if want == "wipe":
                self.assertGreaterEqual(prev, wipe_floor - 1e-9)
            self.assertIsNone(sim.advance_live_fight(2.0))
            self.assertEqual(sim.phase, "dormant")
            self.assertEqual(sim.boss_alive, want == "wipe")
            self.assertFalse(sim.live)

    def test_live_fight_varies_across_attempts_and_party_strength(self) -> None:
        win_durs: set[float] = set()
        wipe_floors: set[float] = set()
        mid_fracs: set[float] = set()
        for serial in range(1, 9):
            sim = _join_everyone()
            _run(sim, 1 + 1 + _SPEC.muster_hours)
            sim.state.serial = serial
            sim.state.outcome = "win"
            sim.begin_live_fight()
            win_durs.add(round(sim.live_duration, 2))
            sim.live_elapsed = sim.live_duration * 0.5
            mid_fracs.add(round(sim.live_boss_hp_frac(), 3))
            # Deterministic on same serial:
            again = _join_everyone()
            _run(again, 1 + 1 + _SPEC.muster_hours)
            again.state.serial = serial
            again.state.outcome = "win"
            again.begin_live_fight()
            self.assertAlmostEqual(sim.live_duration, again.live_duration, places=6)

            sim.state.outcome = "wipe"
            wipe_floors.add(round(sim.live_wipe_floor, 3))
            sim.live_elapsed = 0.0
            self.assertEqual(sim.retreated_handles(), set())
            sim.live_elapsed = sim.live_duration * 0.95
            self.assertEqual(sim.retreated_handles(), set(sim.party_handles()))
        self.assertGreaterEqual(len(win_durs), 5)
        self.assertGreaterEqual(len(wipe_floors), 5)
        self.assertGreaterEqual(len(mid_fracs), 5)

    def test_abort_live_fight_falls_back_to_offscreen_resolution(self) -> None:
        sim = _join_everyone()
        _run(sim, 1 + 1 + _SPEC.muster_hours)
        sim.begin_live_fight()
        sim.abort_live_fight()
        self.assertEqual(sim.away_handles(), set(sim.party_handles()))
        _run(sim, _SPEC.fight_hours)
        self.assertEqual(sim.phase, "dormant")

    def test_player_killing_the_boss_early_ends_the_event(self) -> None:
        sim = _join_everyone()
        _run(sim, 2)
        self.assertEqual(sim.phase, "mustering")
        sim.note_boss_slain(by_player=True)
        lines = sim.pop_chronicle()
        self.assertFalse(sim.boss_alive)
        self.assertEqual(sim.phase, "dormant")
        self.assertEqual(sim.party_handles(), [])
        self.assertTrue(any("You slew" in t for _, t in lines))
        self.assertTrue(any("already dead" in t for k, _, t in sim.pop_chat()))

    def test_player_joining_a_live_fight_shares_the_victory(self) -> None:
        sim = _join_everyone()
        _run(sim, 1 + 1 + _SPEC.muster_hours)
        sim.begin_live_fight()
        sim.note_boss_slain(by_player=True)
        text = " ".join(t for _, t in sim.pop_chronicle())
        self.assertIn("You and", text)
        self.assertEqual(len(sim.pop_victors()), _SPEC.max_party)

    def test_skill_is_stable_and_bounded(self) -> None:
        for h in WANDERER_HANDLES:
            s = explorer_skill(h)
            self.assertGreaterEqual(s, 0.70)
            self.assertLessEqual(s, 1.40)
            self.assertEqual(s, explorer_skill(h))

    def test_persistence_round_trip_mid_recruiting_and_mustering(self) -> None:
        sim = _join_everyone()
        _run(sim, 2)
        data = sim.to_dict()
        again = _sim(seed=3)
        again.load_dict(data)
        self.assertEqual(again.to_dict(), data)
        self.assertEqual(again.phase, "mustering")
        self.assertEqual(again.party_handles(), sim.party_handles())
        self.assertFalse(again.live)
        again.load_dict({"phase": "engaged", "boss_alive": False, "party": ["cactus_jack"]})
        self.assertEqual(again.phase, "dormant")  # a stale phase with no boss is discarded
        self.assertEqual(again.party_handles(), [])
        again.load_dict("garbage")  # tolerated

    def test_emergence_manager_owns_and_saves_the_sim(self) -> None:
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=5)
        sim = em.world_event_sim
        self.assertIn(sim.spec.event_id, EVENT_SPECS)
        sim.state.spawn_countdown = 0.5
        em.tick_game_hours(1.0)
        self.assertTrue(sim.boss_alive)
        blob = em.to_dict()
        self.assertIn("world_event_director", blob)
        self.assertIsInstance(blob["world_events"], list)  # the older rumor ring keeps its own key
        em2 = EmergenceManager(seed=5)
        em2.load_dict(blob)
        self.assertTrue(em2.world_event_sim.boss_alive)
        self.assertEqual(em2.world_event_sim.phase, "recruiting")

    def test_rumor_only_while_event_is_live(self) -> None:
        sim = _sim(lead_interest=0.0, join_interest=0.0)
        self.assertIsNone(sim.sample_rumor())
        _run(sim, 1)
        self.assertIn("Ogre Warlord", sim.sample_rumor())

    def test_long_run_cadence_is_roughly_weekly(self) -> None:
        sim = WorldEventSim(rng=random.Random(11))
        _run(sim, 24 * 7 * 20)
        self.assertGreaterEqual(sim.total_events, 12)
        self.assertLessEqual(sim.total_events, 22)


class TestWarlordBalance(unittest.TestCase):
    """The Warlord is a party boss: huge HP, brutal hits, flat hide, no knockback, recovery when left alone."""

    def _boss(self):
        from assets.monsters import spawn_monster

        return spawn_monster("ogre_warlord", "w", 0.0, 0.0, seed=3)

    def test_stats_are_party_scale(self) -> None:
        from assets.monsters.ogre_warlord import WARLORD_MAX_HP

        boss = self._boss()
        self.assertEqual(boss.max_hp, WARLORD_MAX_HP)
        self.assertEqual(boss.max_hp, _SPEC.boss_hp_ref)  # rewards measure a damage share against this
        self.assertGreaterEqual(boss.max_hp, 4000)
        hits = [boss.attack_damage for _ in range(30)]
        self.assertGreaterEqual(min(hits), 55)  # three blows drop a geared 150-HP character
        self.assertLessEqual(max(hits), 70)

    def test_enrages_below_threshold_and_hits_harder(self) -> None:
        boss = self._boss()
        calm = max(boss.attack_damage for _ in range(30))
        calm_speed = boss.move_speed
        boss.hp = int(boss.max_hp * 0.30)
        self.assertTrue(boss.is_enraged)
        self.assertGreater(boss.move_speed, calm_speed)
        self.assertGreater(min(boss.attack_damage for _ in range(30)), calm - 4)
        self.assertLess(boss.attack_cooldown, 1.9)

    def test_flat_hide_blunts_weak_weapons_and_knockback_is_tiny(self) -> None:
        boss = self._boss()
        weak, _ = boss.take_damage(4, 5.0, 0.0, knockback=5.0)
        self.assertEqual(weak, 1)
        big, _ = boss.take_damage(30, 5.0, 0.0, knockback=5.0)
        self.assertEqual(big, 27)
        self.assertEqual(boss.player_damage, 28)
        self.assertLess(abs(boss.vx), 1.5)  # a knockback of 5 barely moves it

    def test_one_geared_player_cannot_win_a_war_of_attrition(self) -> None:
        """Best catalog weapon ~25 avg x ~1.4 blows/s ~ 35 dps. Even then it needs minutes and the boss one-shots in 3."""
        boss = self._boss()
        best_dps = 25.0 * 1.4
        self.assertGreater(boss.max_hp / best_dps, 120.0)  # > 2 min of uninterrupted perfect hits
        self.assertLessEqual(150 / min(boss.attack_damage for _ in range(30)), 3)  # a 150 HP player lasts 3 hits

    def test_recovers_when_left_alone_but_not_mid_fight(self) -> None:
        from assets.monsters.ogre_warlord import WARLORD_REGEN_DELAY

        boss = self._boss()
        boss.hp = boss.max_hp // 2
        world = _FlatWorld()
        for _ in range(int((WARLORD_REGEN_DELAY - 1) / 0.1)):
            boss.update_ai(0.1, 400.0, 400.0, world)
        self.assertEqual(boss.hp, boss.max_hp // 2)  # still inside the no-regen window
        for _ in range(int(60 / 0.1)):
            boss.update_ai(0.1, 400.0, 400.0, world)
        self.assertGreater(boss.hp, boss.max_hp // 2 + 400)
        hurt = boss.hp
        boss.take_damage(40, 5.0, 0.0)
        for _ in range(50):
            boss.update_ai(0.1, 400.0, 400.0, world)
        self.assertLessEqual(boss.hp, hurt)  # hit again: the regen timer restarted


class _FlatWorld:
    """Minimal stand-in for `WorldData` for monster AI ticks."""

    def resolve_collisions(self, x, z, player_radius=0.0, **kw):
        return x, z

    def sample_ground(self, x, z):
        return 0.0, None

    def __getattr__(self, name):
        raise AttributeError(name)


class TestWorldEventRewards(unittest.TestCase):
    def test_party_deeds_flow_to_the_guild_board_for_a_win_and_less_for_a_wipe(self) -> None:
        from core.guilds import GuildSim

        g = GuildSim(rng=random.Random(1))
        sim = _join_everyone(power_needed=1.0)
        sim.deed_sink = g.note_named_deed
        _run(sim, 1 + 1 + _SPEC.muster_hours)
        party = sim.party_handles()
        sim.state.outcome = "win"
        sim._engage(sim.spec)
        sim.state.outcome = "win"
        _run(sim, _SPEC.fight_hours)
        self.assertEqual(sim.phase, "dormant")
        for h in party:
            self.assertGreater(g.named_deeds[h], 0.0)
        leader_pts = max(g.named_deeds.values())
        self.assertGreaterEqual(leader_pts, _SPEC.party_deed_points * 0.7)
        rows = g.leaders(10)
        self.assertTrue({r.handle for r in rows} & set(party))  # they show on the Realm Leaders board
        self.assertGreater(sum(s.period_points for s in g.states.values()), 0.0)
        self.assertAlmostEqual(sim.total_party_deeds, sum(g.named_deeds.values()), places=3)

        g2 = GuildSim(rng=random.Random(1))
        lose = _join_everyone(power_needed=1.0)
        lose.deed_sink = g2.note_named_deed
        _run(lose, 1 + 1 + _SPEC.muster_hours)
        lose.state.outcome = "wipe"
        _run(lose, _SPEC.fight_hours)
        self.assertLess(sum(g2.named_deeds.values()), sum(g.named_deeds.values()) * (_SPEC.wipe_deed_fraction + 0.05))
        self.assertGreater(sum(g2.named_deeds.values()), 0.0)

    def test_guild_named_deeds_persist_and_rank_the_player(self) -> None:
        from core.guilds import GuildSim

        g = GuildSim(rng=random.Random(2))
        g.note_named_deed("cactus_jack", 80.0)
        g.note_named_deed("cactus_jack", 0.0)
        g.note_named_deed("", 50.0)
        g.note_player_deed(40.0)
        self.assertEqual(g.player_rank(), 2)  # one named wanderer is ahead of the player
        blob = g.to_dict()
        g2 = GuildSim(rng=random.Random(3))
        g2.load_dict(blob)
        self.assertEqual(g2.named_deeds, {"cactus_jack": 80.0})
        self.assertEqual(g2.leaders(1)[0].handle, "cactus_jack")

    def test_reward_table_is_contribution_gated(self) -> None:
        from core.world_events import compute_player_reward, contribution_share

        self.assertEqual(contribution_share(_SPEC, 0), 0.0)
        self.assertEqual(contribution_share(_SPEC, 10**9), 1.0)
        self.assertIsNone(compute_player_reward(_SPEC, 1, 0.0, True))
        self.assertIsNone(compute_player_reward(_SPEC, 1, _SPEC.qualify_share * 0.9, True))
        token = compute_player_reward(_SPEC, 1, _SPEC.qualify_share, True)
        top = compute_player_reward(_SPEC, 1, 0.5, True)
        self.assertIsNotNone(token)
        self.assertIsNotNone(top)
        self.assertLess(token.xp_factor, top.xp_factor)
        self.assertLess(token.copper_legacy, top.copper_legacy)
        self.assertLess(token.deed_points, top.deed_points)
        self.assertEqual(len(token.items) - (1 if len(token.items) > _SPEC.hoard_renowned else 0), _SPEC.hoard_renowned)
        self.assertGreaterEqual(len(top.items), _SPEC.hoard_renowned + 1)  # a top contribution earns an extra piece
        wipe = compute_player_reward(_SPEC, 1, 0.5, False)
        self.assertEqual((wipe.items, wipe.copper_legacy, wipe.xp_factor), ((), 0, 0.0))
        self.assertGreater(wipe.deed_points, 0.0)
        self.assertLess(wipe.deed_points, top.deed_points * 0.3)

    def test_hoard_is_renowned_seeded_and_sacred_is_rare(self) -> None:
        from assets.items import ITEM_CATALOG
        from assets.items.base import ItemRarity
        from core.world_events import hoard_item_ids

        a = hoard_item_ids(_SPEC, 7, 0.4)
        self.assertEqual(a, hoard_item_ids(_SPEC, 7, 0.4))  # reload-stable
        self.assertEqual(len(set(a[: _SPEC.hoard_renowned])), _SPEC.hoard_renowned)  # no duplicates among renowned
        for iid in a:
            self.assertIn(ITEM_CATALOG[iid].rarity, (ItemRarity.RENOWNED, ItemRarity.SACRED))
        sacred = sum(
            any(ITEM_CATALOG[i].rarity == ItemRarity.SACRED for i in hoard_item_ids(_SPEC, s, 0.05)) for s in range(400)
        )
        self.assertGreater(sacred, 0)
        self.assertLess(sacred / 400, 0.25)
        sacred_top = sum(
            any(ITEM_CATALOG[i].rarity == ItemRarity.SACRED for i in hoard_item_ids(_SPEC, s, 1.0)) for s in range(400)
        )
        self.assertGreater(sacred_top, sacred)  # more contribution, better odds

    def test_claims_are_queued_with_context_and_off_screen_results_pay_nothing(self) -> None:
        sim = _join_everyone(power_needed=1.0)
        sim.state.serial = 12
        _run(sim, 1 + 1 + _SPEC.muster_hours)
        sim.state.player_damage = 700
        sim.boss_xy = (-150.0, 30.0)
        _run(sim, _SPEC.fight_hours)  # off-screen resolution
        claim = sim.pop_player_claim()
        self.assertIsNotNone(claim)
        self.assertEqual((claim.player_damage, claim.boss_xy, claim.live, claim.by_player), (700, (-150.0, 30.0), False, False))
        self.assertIsNone(sim.pop_player_claim())

        live = _join_everyone(power_needed=1.0)
        _run(live, 1 + 1 + _SPEC.muster_hours)
        live.begin_live_fight()
        live.state.outcome = "win"
        live.advance_live_fight(1e6)
        c2 = live.pop_player_claim()
        self.assertTrue(c2.live and c2.win and not c2.by_player)

        solo = _sim(lead_interest=0.0, join_interest=0.0)
        _run(solo, 1)
        solo.note_boss_slain(by_player=True)
        c3 = solo.pop_player_claim()
        self.assertTrue(c3.by_player and c3.live and c3.win)
        self.assertEqual(solo.party_handles(), [])

    def test_player_damage_persists_with_the_event(self) -> None:
        sim = _sim(lead_interest=0.0, join_interest=0.0)
        _run(sim, 1)
        sim.state.player_damage = 321
        again = _sim(seed=9)
        again.load_dict(sim.to_dict())
        self.assertEqual(again.state.player_damage, 321)
        again.state.spawn_countdown = 0.2
        again.state.boss_alive = False
        again.state.phase = "dormant"
        _run(again, 1)
        self.assertEqual(again.state.player_damage, 0)  # a new event starts a fresh tally

    def test_emergence_manager_wires_deeds_into_the_guild_board(self) -> None:
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=11)
        self.assertEqual(em.world_event_sim.deed_sink, em.guilds.note_named_deed)
        em.world_event_sim.deed_sink("cactus_jack", 33.0)
        blob = em.to_dict()
        em2 = EmergenceManager(seed=11)
        em2.load_dict(blob)
        self.assertAlmostEqual(em2.guilds.named_deeds["cactus_jack"], 33.0)


class TestWorldEventSlashCommand(unittest.TestCase):
    def test_parse_routes_worldevent_and_alias(self) -> None:
        from core.chat_commands import parse_chat_input

        sub = parse_chat_input("/worldevent party")
        self.assertEqual((sub.kind, sub.text), ("worldevent", "party"))
        self.assertEqual(parse_chat_input("/WE").kind, "worldevent")
        self.assertEqual(parse_chat_input("/we").text, "")
        self.assertEqual(parse_chat_input("/sit").kind, "emote")

    def test_debug_command_drives_the_whole_lifecycle(self) -> None:
        sim = _sim()
        sim.state.spawn_countdown = 999.0
        self.assertIn("Usage", sim.debug_command("bogus"))
        self.assertIn("phase=dormant", sim.debug_command("status"))
        self.assertIn("Triggered", sim.debug_command(""))
        self.assertEqual(sim.phase, "recruiting")
        self.assertTrue(sim.boss_alive)
        self.assertIn("already under way", sim.debug_command("spawn"))
        self.assertIn("Filled the party", sim.debug_command("party"))
        self.assertIn(sim.phase, ("mustering", "dormant"))
        if sim.phase == "dormant":  # an under-strength 50/50 reconsidered; go again with a guaranteed strong party
            sim.debug_command("clear")
            sim.specs[_SPEC.event_id] = replace(_SPEC, power_needed=0.5)
            sim.debug_command("spawn")
            sim.debug_command("party")
        self.assertEqual(sim.phase, "mustering")
        self.assertIn("mustering -> engaged", sim.debug_command("skip"))
        self.assertIn("will end in a wipe", sim.debug_command("wipe"))
        self.assertIn("engaged -> dormant", sim.debug_command("skip"))
        self.assertTrue(sim.boss_alive)  # a wipe leaves the boss up
        self.assertIn("Cleared", sim.debug_command("clear"))
        self.assertFalse(sim.boss_alive)
        self.assertIn("Only an engaged", sim.debug_command("win"))


class TestEventPartyRigs(unittest.TestCase):
    def setUp(self) -> None:
        from world.overworld_data import WorldData

        self.world = WorldData()

    def test_apply_event_party_hides_places_and_releases(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator

        mmo = MMOSimulator(self.world, seed=3)
        by_handle = {sp.profile.handle: sp for sp in mmo.players}
        a, b, c = list(by_handle)[:3]
        mmo.apply_event_party({a, b}, {})
        self.assertTrue(by_handle[a].event_away and by_handle[b].event_away)
        self.assertFalse(by_handle[c].event_away)
        mx, mz = _SPEC.meet
        mmo.apply_event_party(set(), {a: (mx, mz, 90.0), b: (mx + 2.0, mz, 90.0)})
        self.assertTrue(by_handle[a].event_hold)
        self.assertFalse(by_handle[a].event_away)
        self.assertLess(math.hypot(by_handle[a].x - mx, by_handle[a].z - mz), 3.0)
        self.assertAlmostEqual(by_handle[a].facing_deg, 90.0)
        x_before = by_handle[a].x
        for _ in range(40):
            mmo.update(0.05, mx + 12.0, mz, "day")
        self.assertEqual(by_handle[a].x, x_before)  # frozen while holding
        self.assertEqual(by_handle[a].speed_ratio, 0.0)
        home_a = by_handle[a].event_home
        self.assertIsNotNone(home_a)
        # Dismissed: they cheer at the meet for a few seconds, then simply reappear back home (no cross-map walk).
        mmo.apply_event_party(set(), {})
        self.assertTrue(by_handle[a].event_hold)
        self.assertGreater(by_handle[a].event_linger, 0.0)
        mmo.update(0.05, mx + 12.0, mz, "day")
        self.assertLess(math.hypot(by_handle[a].x - mx, by_handle[a].z - mz), 3.0)
        for _ in range(int(EVENT_LINGER_SECONDS / 0.05) + 4):
            mmo.update(0.05, mx + 12.0, mz, "day")
        for h in (a, b):
            self.assertFalse(by_handle[h].event_hold)
            self.assertIsNone(by_handle[h].event_home)
        self.assertLess(math.hypot(by_handle[a].x - home_a[0], by_handle[a].z - home_a[1]), 3.0)

    def test_hidden_party_members_go_home_without_lingering(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator

        mmo = MMOSimulator(self.world, seed=5)
        sp = mmo.players[0]
        h = sp.profile.handle
        start = (sp.x, sp.z)
        mx, mz = _SPEC.meet
        mmo.apply_event_party(set(), {h: (mx, mz, 0.0)})
        self.assertTrue(sp.event_hold)
        mmo.apply_event_party({h}, {})  # live fight aborted: they are hidden again
        self.assertFalse(sp.event_hold)
        self.assertLess(math.hypot(sp.x - start[0], sp.z - start[1]), 3.0)

    def test_away_explorers_are_skipped_by_the_sim_step(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator

        mmo = MMOSimulator(self.world, seed=4)
        sp = mmo.players[0]
        mmo.apply_event_party({sp.profile.handle}, {})
        pos = (sp.x, sp.z)
        for _ in range(60):
            mmo.update(0.05, sp.x, sp.z, "day")
        self.assertEqual((sp.x, sp.z), pos)
        self.assertTrue(sp.in_tavern)  # the shared "hidden" flag the rig renderer already honors

    def test_world_event_combat_charges_swings_and_retreats_for_any_boss(self) -> None:
        from assets.monsters import spawn_monster
        from assets.npcs.mmo_sim import MMOSimulator

        for spec in (OGRE_WARLORD_SPEC, YETI_PATRIARCH_SPEC):
            mmo = MMOSimulator(self.world, seed=7)
            party = [sp.profile.handle for sp in mmo.players[:4]]
            by_handle = {sp.profile.handle: sp for sp in mmo.players}
            mx, mz = spec.meet
            bx, bz = spec.boss_pos
            boss = spawn_monster(spec.boss_species, spec.boss_id, bx, bz, seed=3)
            boss.since_hit = 15.0
            boss.attack_cooldown_timer = 0.0
            present = {h: (mx, mz, 90.0) for h in party}
            mmo.apply_event_party(set(), present)

            # Party rushes from meet point into melee range and swings at the boss.
            saw_hit_flash = False
            saw_boss_swing = False
            for _ in range(140):  # ~7s of sim
                mmo.update_world_event_combat(boss, 0.05, spec.meet, party)
                mmo.update(0.05, mx, mz, "day")
                if boss.hit_flash_timer > 0.0:
                    saw_hit_flash = True
                if boss.attack_swing_timer > 0.0:
                    saw_boss_swing = True
                boss.hit_flash_timer = max(0.0, boss.hit_flash_timer - 0.05)
                boss.attack_swing_timer = max(0.0, boss.attack_swing_timer - 0.05)
                boss.attack_cooldown_timer = max(0.0, boss.attack_cooldown_timer - 0.05)

            for h in party:
                sp = by_handle[h]
                self.assertLess(math.hypot(sp.x - bx, sp.z - bz), boss.collision_radius + 4.0, spec.event_id)
                self.assertTrue(sp.fight_swing, (spec.event_id, h))
                self.assertGreater(sp.skirmish_timer, 0.0, (spec.event_id, h))
            self.assertTrue(saw_hit_flash, spec.event_id)
            self.assertTrue(saw_boss_swing, spec.event_id)
            self.assertLess(boss.since_hit, 1.0, spec.event_id)

            # A retreating member stops swinging and pulls back toward the meet point.
            retreat_h = party[0]
            dist_before = math.hypot(by_handle[retreat_h].x - mx, by_handle[retreat_h].z - mz)
            for _ in range(40):
                mmo.update_world_event_combat(boss, 0.05, spec.meet, party, retreated={retreat_h})
                mmo.update(0.05, mx, mz, "day")
            self.assertFalse(by_handle[retreat_h].fight_swing)
            self.assertLess(math.hypot(by_handle[retreat_h].x - mx, by_handle[retreat_h].z - mz), dist_before)

            # Dismissal clears combat flags cleanly.
            mmo.apply_event_party(set(), {})
            for h in party:
                self.assertFalse(by_handle[h].fight_swing)
                self.assertEqual(by_handle[h].skirmish_timer, 0.0)


class TestYetiPatriarchWorldBoss(unittest.TestCase):
    """Second world boss (Alpine Snow Peaks Yeti Patriarch): registration, zero Z-fighting, balance, and rotation."""

    def test_registered_with_level_visual_and_no_ecology_respawn(self) -> None:
        from assets.monsters import MONSTER_TYPES, Yeti, YetiPatriarch, spawn_monster
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from core.ecology import EcologySim
        from core.leveling import MONSTER_LEVEL_XP

        self.assertIn("yeti_patriarch", EVENT_SPECS)
        self.assertIs(EVENT_SPECS["yeti_patriarch"], YETI_PATRIARCH_SPEC)
        self.assertIs(MONSTER_TYPES["yeti_patriarch"], YetiPatriarch)
        self.assertTrue(issubclass(YetiPatriarch, Yeti))
        self.assertTrue(YetiPatriarch.WORLD_BOSS)
        self.assertIn("yeti_patriarch", MONSTER_LEVEL_XP)
        self.assertIn("yeti_patriarch", MONSTER_VISUAL_BUILDERS)
        self.assertIsNone(EcologySim.pool_key("monster", "yeti_patriarch"))

        boss = spawn_monster("yeti_patriarch", "w_yeti", 0.0, 0.0, seed=1)
        yeti = spawn_monster("yeti", "y", 0.0, 0.0, seed=1)
        self.assertEqual(boss.name, "Yeti Patriarch")
        self.assertEqual(boss.max_hp, YETI_PATRIARCH_SPEC.boss_hp_ref)
        self.assertGreater(boss.max_hp, yeti.max_hp * 100)
        self.assertGreater(boss.attack_damage, yeti.attack_damage * 8)
        self.assertGreater(boss.level, yeti.level)
        self.assertGreater(boss.collision_radius, yeti.collision_radius)

    def test_patriarch_visual_has_zero_coplanar_faces(self) -> None:
        import json
        from pathlib import Path

        from tests.test_monsters_companions import _coplanar_violations

        root = Path(__file__).resolve().parent.parent
        data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        by_id = {m["id"]: m for m in data["monsters"]}
        self.assertIn("yeti_patriarch", by_id)
        self.assertEqual(by_id["yeti_patriarch"]["family"], "beast")
        self.assertGreater(by_id["yeti_patriarch"]["part_count"], by_id["yeti"]["part_count"] + 30)
        violations = _coplanar_violations("yeti_patriarch", by_id["yeti_patriarch"]["model"])
        self.assertEqual(violations, [])

    def test_spec_places_meet_and_boss_on_dry_alpine_ridge(self) -> None:
        from world.overworld_data import ALPINE_CENTER, WATER_LEVEL_ALPINE, WorldData, sample_terrain_height

        self.assertEqual(ALPINE_CENTER, (118.0, 108.0))  # core.world_events mirrors this constant
        world = WorldData()
        mx, mz = YETI_PATRIARCH_SPEC.meet
        bx, bz = YETI_PATRIARCH_SPEC.boss_pos
        self.assertGreater(float(sample_terrain_height(mx, mz)), WATER_LEVEL_ALPINE + 1.0)
        self.assertGreater(float(sample_terrain_height(bx, bz)), WATER_LEVEL_ALPINE + 1.0)
        self.assertEqual(world.resolve_collisions(mx, mz, player_radius=1.0), (mx, mz))
        self.assertEqual(world.resolve_collisions(bx, bz, player_radius=1.0), (bx, bz))
        self.assertGreater(math.hypot(bx - mx, bz - mz), 10.0)

    def test_patriarch_hide_enrage_and_regen(self) -> None:
        from assets.monsters import spawn_monster
        from assets.monsters.yeti_patriarch import PATRIARCH_REGEN_DELAY

        boss = spawn_monster("yeti_patriarch", "w_yeti", 0.0, 0.0, seed=5)
        weak, _ = boss.take_damage(5, 5.0, 0.0, knockback=5.0)
        self.assertEqual(weak, 1)
        big, _ = boss.take_damage(30, 5.0, 0.0, knockback=5.0)
        self.assertEqual(big, 26)
        self.assertEqual(boss.player_damage, 27)
        self.assertLess(abs(boss.vx), 1.5)

        calm_speed = boss.move_speed
        calm_cd = boss.attack_cooldown
        boss.hp = int(boss.max_hp * 0.30)
        self.assertTrue(boss.is_enraged)
        self.assertGreater(boss.move_speed, calm_speed)
        self.assertLess(boss.attack_cooldown, calm_cd)

        world = _FlatWorld()
        hurt = boss.hp
        for _ in range(int((PATRIARCH_REGEN_DELAY + 30) / 0.1)):
            boss.update_ai(0.1, 400.0, 400.0, world)
        self.assertGreater(boss.hp, hurt + 200)

    def test_rotation_between_bosses_and_claim_preserves_slain_spec(self) -> None:
        sim = WorldEventSim(rng=random.Random(9))
        self.assertEqual(sim.spec.event_id, "ogre_warlord")

        # Spawn Warlord and slay it -> rotates to Yeti Patriarch, while claim keeps ogre_warlord.
        self.assertIn("Ogre Warlord", sim.debug_command("spawn"))
        sim.state.player_damage = 1200
        sim.note_boss_slain(by_player=True)
        claim = sim.pop_player_claim()
        self.assertIsNotNone(claim)
        self.assertEqual(claim.spec_id, "ogre_warlord")
        self.assertEqual(sim.spec.event_id, "yeti_patriarch")

        # Spawn Yeti Patriarch -> unanswered call -> lingers as yeti_patriarch until withdrawal, then rotates back.
        sim.specs["yeti_patriarch"] = replace(YETI_PATRIARCH_SPEC, lead_interest=0.0, join_interest=0.0, recruit_hours=2, linger_hours=3)
        self.assertIn("Yeti Patriarch", sim.debug_command("spawn"))
        _run(sim, 2)
        self.assertTrue(sim.boss_alive)
        self.assertEqual(sim.spec.event_id, "yeti_patriarch")  # still Yeti Patriarch while lingering
        self.assertIn("Yeti Patriarch", sim.sample_rumor())
        _run(sim, 4)
        self.assertFalse(sim.boss_alive)
        self.assertEqual(sim.spec.event_id, "ogre_warlord")  # rotated back after withdrawal

    def test_debug_command_list_and_targeted_spawn(self) -> None:
        sim = WorldEventSim(rng=random.Random(4))
        listing = sim.debug_command("list")
        self.assertIn("ogre_warlord", listing)
        self.assertIn("yeti_patriarch", listing)

        err = sim.debug_command("spawn bogus_boss")
        self.assertIn("Unknown world event", err)
        self.assertEqual(sim.phase, "dormant")

        out = sim.debug_command("spawn yeti_patriarch")
        self.assertIn("Yeti Patriarch", out)
        self.assertEqual(sim.spec.event_id, "yeti_patriarch")
        self.assertEqual(sim.phase, "recruiting")
        self.assertTrue(sim.boss_alive)


if __name__ == "__main__":
    unittest.main()
