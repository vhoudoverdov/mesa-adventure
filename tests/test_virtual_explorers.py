"""Unit tests for the unified LOD 2+ virtual explorer pool, phase-wheel ticks, equilibrium, and chat."""
from __future__ import annotations

import json
import random
import unittest

from assets.npcs.mmo_sim import MMOSimulator, WANDERER_ROSTER
from core.dialogue_grammar import build_biome_context, build_emergence_context, generate_dialogue
from core.emergence import EmergenceManager
from core.history import WorldHistory
from core.market import GOODS, INDEX_MAX, INDEX_MIN
from core.quests import QuestLog
from core.virtual_explorers import (
    DEFAULT_CHAT_ELIGIBLE,
    DEFAULT_POOL_SIZE,
    SLOTS_PER_HOUR,
    STALE_NOTICE_HOURS,
    VirtualChatCandidate,
    VirtualExplorerSim,
)
from world.overworld_data import WorldData


class TestVirtualExplorers(unittest.TestCase):
    def test_roster_uniqueness_no_lod1_collision_and_no_npc_state_bloat(self) -> None:
        em = EmergenceManager(seed=101)
        ve = em.virtual_explorers
        self.assertEqual(len(ve.explorers), DEFAULT_POOL_SIZE)
        self.assertEqual(sum(1 for e in ve.explorers if e.chat_eligible), DEFAULT_CHAT_ELIGIBLE)

        handles = [e.handle for e in ve.explorers]
        self.assertEqual(len(handles), len(set(handles)), "virtual handles must be unique")

        lod1_handles = {p.handle for p in WANDERER_ROSTER}
        self.assertTrue(lod1_handles.isdisjoint(handles), "virtual handles must not collide with LOD 1")

        # Ticking virtual explorers must NOT populate EmergenceManager.npc_states
        before_states = set(em.npc_states.keys())
        ve.tick_hours(4.0, market=em.market, ecology=em.ecology, emergence=em)
        after_states = set(em.npc_states.keys())
        self.assertEqual(before_states, after_states)

    def test_staggered_phase_wheel_processes_bounded_slice_per_minute(self) -> None:
        em = EmergenceManager(seed=77)
        ve = em.virtual_explorers
        per_minute_counts: list[int] = []
        for _ in range(SLOTS_PER_HOUR):
            res = ve.tick_hours(1.0 / SLOTS_PER_HOUR, market=em.market, ecology=em.ecology, emergence=em)
            self.assertEqual(res.slots_processed, 1)
            per_minute_counts.append(res.explorers_processed)
            # No burst: every 1-minute slice should process a small bounded fraction of the 300-explorer pool
            self.assertLessEqual(res.explorers_processed, 25)
        self.assertEqual(sum(per_minute_counts), DEFAULT_POOL_SIZE)

    def test_long_horizon_equilibrium_stays_bounded_near_one(self) -> None:
        em = EmergenceManager(seed=19)
        em.history = WorldHistory()
        # 45 in-game days of continuous emergence ticks (1080 hours)
        samples: dict[str, list[float]] = {g: [] for g in GOODS}
        for _ in range(45 * 24):
            em.tick_game_hours(1.0)
            for g in GOODS:
                idx = em.market.index(g)
                self.assertGreaterEqual(idx, INDEX_MIN)
                self.assertLessEqual(idx, INDEX_MAX)
                samples[g].append(idx)

        # Every good's long-run mean should stay reasonably centered near 1.0 (not pinned at floor/ceiling)
        for g in GOODS:
            mean_idx = sum(samples[g]) / len(samples[g])
            self.assertGreater(mean_idx, 0.72, f"{g} mean index drifted too low: {mean_idx:.3f}")
            self.assertLess(mean_idx, 1.38, f"{g} mean index drifted too high: {mean_idx:.3f}")

    def test_stale_notice_turnover_leaves_player_accepted_quests_untouched(self) -> None:
        em = EmergenceManager(seed=33)
        em.history = WorldHistory()
        qlog = QuestLog()
        em.ensure_notices(qlog)
        self.assertEqual(len(em.notices), 3)

        # Player accepts slot 0 into their QuestLog
        ok, _, accepted_q = em.accept_notice(0, qlog)
        self.assertTrue(ok)
        self.assertIsNotNone(accepted_q)
        assert accepted_q is not None
        accepted_id = accepted_q.quest_id

        # Snapshot remaining unaccepted board notice IDs and advance past STALE_NOTICE_HOURS
        board_ids_before = {q.quest_id for q in em.notices}
        self.assertNotIn(accepted_id, board_ids_before)

        # Advance 76 in-game hours so stale notices get claimed and refreshed
        for _ in range(int(STALE_NOTICE_HOURS) + 4):
            em.tick_game_hours(1.0)

        # Player's accepted quest must still be active and untouched in QuestLog
        active_ids = {q.quest_id for q in qlog.active()}
        self.assertIn(accepted_id, active_ids)

        # At least one stale unaccepted notice should have turned over cleanly
        board_ids_after = {q.quest_id for q in em.notices}
        self.assertEqual(len(em.notices), 3)
        self.assertNotEqual(board_ids_before, board_ids_after)
        self.assertTrue(
            any("claimed the Pinecrest notice" in ev for ev in em.world_events),
            "claimed notice should be logged in world_events",
        )

    def test_persistence_roundtrip_is_compact_and_preserves_state(self) -> None:
        em = EmergenceManager(seed=55)
        em.ensure_notices()
        for _ in range(12):
            em.tick_game_hours(0.5)

        blob = em.to_dict()
        ve_json = json.dumps(blob["virtual_explorers"], separators=(",", ":"))
        self.assertLess(len(ve_json), 20_000, f"virtual_explorers JSON too large: {len(ve_json)} bytes")

        em2 = EmergenceManager(seed=999)
        em2.load_dict(blob)
        self.assertEqual(em2.virtual_explorers.seed, em.virtual_explorers.seed)
        self.assertEqual(len(em2.virtual_explorers.explorers), len(em.virtual_explorers.explorers))
        for a, b in zip(em.virtual_explorers.explorers, em2.virtual_explorers.explorers):
            self.assertEqual(a.handle, b.handle)
            self.assertEqual(a.current_biome, b.current_biome)
            self.assertEqual(a.activity, b.activity)
            self.assertEqual(a.purse_copper, b.purse_copper)
        self.assertEqual(em2.notice_ages, em.notice_ages)

    def test_crowd_rumor_grammar_and_rate_limited_virtual_chat(self) -> None:
        em = EmergenceManager(seed=88)
        em_ctx, tpls = build_emergence_context(em, "prairie_wren", rng=random.Random(2))
        self.assertIn("crowd_rumor", em_ctx)
        self.assertTrue(any("#crowd_rumor#" in t for t in tpls))
        ctx = {**build_biome_context("prairie", phase_name="DAY"), **em_ctx}
        for s in range(25):
            line = generate_dialogue("overworld_idle", rng=random.Random(s), context=ctx, extra_templates=tpls)
            self.assertNotIn("#", line)

        # Verify MMOSimulator emits rate-limited virtual chat and respects suppression
        world = WorldData()
        mmo = MMOSimulator(world, seed=12)
        mmo.emergence = em
        em.virtual_explorers.pending_chats.append(
            VirtualChatCandidate(
                handle="amber_reed",
                biome="coast",
                biome_pretty="Coral Cove",
                text="Coral Cove feels fished out today, heading up to Boreal Taiga",
                trigger="ecology",
                reply_hint="same here, moving zones",
            )
        )
        mmo._virtual_chat_cooldown = 0.0
        before_len = len(mmo.chat_log)

        # Suppressed during combat/dialogue -> must NOT emit
        mmo.update(0.05, 0.0, 0.0, "DAY", suppress_virtual_chat=True)
        self.assertEqual(len(mmo.chat_log), before_len)

        # Unsuppressed -> emits muted general chat message and resets cooldown to 60-150s
        mmo.update(0.05, 0.0, 0.0, "DAY", suppress_virtual_chat=False)
        self.assertTrue(any(m.sender == "amber_reed" and m.channel == "general" for m in mmo.chat_log))
        self.assertGreaterEqual(mmo._virtual_chat_cooldown, 59.0)

    def test_economy_chat_color_and_tab_filtering(self) -> None:
        from assets.npcs.mmo_sim import ECONOMY_CHAT_RGB
        from core.dialogue_grammar import is_economy_dialogue

        em = EmergenceManager(seed=73)
        # Push ore price well above notable threshold so both in-game & virtual remarks fire
        em.market.goods["ore"].index = 1.32
        world = WorldData()
        mmo = MMOSimulator(world, seed=21)
        mmo.emergence = em

        # 1. Non-economy dialogue, system notice, and combat log
        mmo.push_dialogue("cactus_jack", "Mesa", "nice breeze today!")
        mmo.push_combat("You struck Skeleton for 6 DMG.")
        mmo.push_system("System notice: Faire opens at dawn.")

        # 2. In-game LOD 1 explorer trade remark (_work_line_tagged -> _say)
        # Pick an ore gatherer handle from GATHERERS for deterministic trade remark
        from core.market import GATHERERS
        ore_handles = {h for h, (g, *_) in GATHERERS.items() if g == "ore"}
        ore_sp = next(sp for sp in mmo.players if sp.profile.handle in ore_handles)
        work_line, work_is_econ = mmo._work_line_tagged(ore_sp, ("swinging away",), p_market=1.0)
        self.assertTrue(work_is_econ)
        mmo._say(ore_sp, work_line, to_log=True, is_economy=work_is_econ)

        # 3. Grammar-level economy detection
        em_ctx, _ = build_emergence_context(em, ore_sp.profile.handle, rng=random.Random(3), biome_id="mesa")
        self.assertIn("market_rumor", em_ctx)
        self.assertTrue(is_economy_dialogue(f"Word at the stalls: {em_ctx['market_rumor']}.", em_ctx))
        self.assertFalse(is_economy_dialogue("Just enjoying the canyon breeze.", em_ctx))

        # 4. Virtual LOD 2+ explorer market chat vs non-market chat
        em.virtual_explorers.pending_chats.clear()
        em.virtual_explorers.pending_chats.append(
            VirtualChatCandidate(
                handle="flint_vale",
                biome="mesa",
                biome_pretty="Red-Rock Mesa",
                text="raw ore is up ~32% at the Faire, good time to haul",
                trigger="market",
                reply_hint="omw to faire",
            )
        )
        mmo._virtual_chat_cooldown = 0.0
        mmo.update(0.05, 0.0, 0.0, "DAY", suppress_virtual_chat=False)

        em.virtual_explorers.pending_chats.append(
            VirtualChatCandidate(
                handle="sage_brook",
                biome="coast",
                biome_pretty="Coral Cove",
                text="woah just hooked a shiny lunker out in Coral Cove!",
                trigger="rare",
                reply_hint="nice catch!",
            )
        )
        mmo._virtual_chat_cooldown = 0.0
        mmo._pending_virtual_reply = None
        mmo.update(0.05, 0.0, 0.0, "DAY", suppress_virtual_chat=False)

        # Verify tab filtering and dark-green color
        econ_msgs = mmo.all_messages(tab="economy")
        dlg_msgs = mmo.all_messages(tab="dialogue")
        cbt_msgs = mmo.all_messages(tab="combat")
        all_msgs = mmo.all_messages(tab="all")

        econ_texts = [m.text for m in econ_msgs]
        dlg_texts = [m.text for m in dlg_msgs]

        self.assertIn(work_line, econ_texts)
        self.assertIn("raw ore is up ~32% at the Faire, good time to haul", econ_texts)
        self.assertNotIn("nice breeze today!", econ_texts)
        self.assertNotIn("woah just hooked a shiny lunker out in Coral Cove!", econ_texts)
        self.assertNotIn("You struck Skeleton for 6 DMG.", econ_texts)
        self.assertNotIn("System notice: Faire opens at dawn.", econ_texts)

        # Economy messages are still spoken Dialogue (subset of Dialogue and All, excluded from Combat)
        for m in econ_msgs:
            self.assertTrue(m.is_economy)
            self.assertEqual(m.rgb, ECONOMY_CHAT_RGB)
            self.assertIn(m.text, dlg_texts)
            self.assertIn(m, all_msgs)
            self.assertNotIn(m, cbt_msgs)


if __name__ == "__main__":
    unittest.main()
