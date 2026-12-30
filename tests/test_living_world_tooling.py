"""MMO simulator, procedural dialogue, emergence, history chronicle, chat UI, updater, and AST static checks."""
from __future__ import annotations

from tests._mesa_base import (
    MesaWorldTestCase,
    clone_world_data,
    get_wiki_data,
    BIOME_IDS,
    CombatController,
    FISH_CATALOG,
    GlowMoth,
    MMOSimulator,
    Mushroom,
    Path,
    PlayerProfile,
    random,
    spawn_monster,
    unittest,
)


class TestLivingWorldAndTooling(MesaWorldTestCase):
    def test_mmo_simulator_wandering_fishing_and_reactions(self) -> None:
        sim = MMOSimulator(self.world, seed=123)
        self.assertGreaterEqual(len(sim.players), 8)
        biomes = {p.profile.home_biome for p in sim.players}
        self.assertEqual(biomes, set(BIOME_IDS))

        # Step simulation over 15 seconds so roamers move & anglers catch fish
        init_pos = (sim.players[1].x, sim.players[1].z)
        for _ in range(300):
            sim.update(0.05, 2.3, -1.2, "SUNSET")
        moved = abs(sim.players[1].x - init_pos[0]) + abs(sim.players[1].z - init_pos[1])
        self.assertGreater(moved, 1.0)

        # Waving near a wanderer gets a wave back
        near = sim.players[1]
        near.in_tavern, near.state = False, "idle"
        reacted = sim.notify_local_player_emote("wave", near.x, near.z, reciprocate_chance=1.0)
        self.assertIn(near, reacted)
        self.assertEqual(near.active_emote, "wave")

        # Catching a non-shiny personal-best logs our catch & triggers cheers from nearby wanderers
        sim.notify_local_player_catch(2.3, -1.2, FISH_CATALOG[3], 78.4, False, is_new_pb=True)
        self.assertTrue(any("Mirage Koi" in m.text for m in sim.chat_log))

    def test_paint_color_enum_and_wiki_palettes(self) -> None:
        import json
        from pathlib import Path
        from assets.colors import PaintColor, nearest_paint, paint_swatch_dict

        # All PaintColor entries have unique display names and valid 0..255 RGB triples
        names = [p.display_name for p in PaintColor]
        self.assertEqual(len(names), len(set(names)))
        for paint in PaintColor:
            r, g, b = paint.rgb
            self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)
            self.assertEqual(nearest_paint(paint.rgb), paint)

        # Spot-check iconic model-paint colors (0..255 and 0..1 inputs)
        self.assertEqual(nearest_paint((206, 44, 42)), PaintColor.CRIMSON_RED)
        self.assertEqual(nearest_paint((54, 146, 80)), PaintColor.VIRIDIAN_GREEN)
        self.assertEqual(nearest_paint((206 / 255.0, 44 / 255.0, 42 / 255.0)), PaintColor.CRIMSON_RED)

        sw = paint_swatch_dict((54, 146, 80))
        self.assertEqual(sw["name"], "Viridian Green")
        self.assertEqual(sw["enum"], "VIRIDIAN_GREEN")
        self.assertEqual(sw["rgb"], [54, 146, 80])

        # Verify wiki/data.json exports named paint palettes for every monster and biome
        wiki_data = get_wiki_data()
        valid_enums = {p.name for p in PaintColor}
        for m in wiki_data["monsters"]:
            self.assertGreater(len(m.get("palette", [])), 0, f"Monster {m['id']} missing palette")
            for entry in m["palette"]:
                self.assertIn(entry["enum"], valid_enums)
                self.assertTrue(entry["name"])
                self.assertEqual(len(entry["rgb"]), 3)
        for b in wiki_data["biomes"]:
            self.assertGreater(len(b.get("palette", [])), 0, f"Biome {b['id']} missing palette")
            for entry in b["palette"]:
                self.assertIn(entry["enum"], valid_enums)
                self.assertTrue(entry["name"])
                self.assertEqual(len(entry["rgb"]), 3)

    def test_wiki_descriptions_are_concise_flavor_text(self) -> None:
        """Every wiki entry must use concise in-world flavor text, not docstrings or implementation notes."""
        import json
        import re
        from pathlib import Path
        from assets.monsters.lore import MONSTER_LORE

        wiki_data = get_wiki_data()
        forbidden = re.compile(
            r"`|Balance intent|Future hook|HP/s|Lv\.\d|Expends \d|Sold in bundles|"
            r"right-click|spell slots|potion rules|move_speed|\bHz\b|\b[A-Z]{2,}_[A-Z]{2,}\b|"
            r"core\.[a-z_]+|world/[a-z_]+|\(\d+ casts?\)|\(\d+%\)"
        )

        for section in ("monsters", "biomes", "professions", "spells", "items"):
            for entry in wiki_data[section]:
                desc = str(entry.get("description", "") or "").strip()
                self.assertTrue(desc, f"{section}/{entry['id']} has empty wiki description")
                self.assertNotIn("\n", desc, f"{section}/{entry['id']} has multiline docstring-style description")
                self.assertLessEqual(
                    len(desc), 280, f"{section}/{entry['id']} description is overly verbose ({len(desc)} chars)"
                )
                hit = forbidden.search(desc)
                if hit is not None:
                    self.fail(
                        f"{section}/{entry['id']} description leaks implementation detail {hit.group(0)!r}: {desc}"
                    )

        # Every exported monster species should have an explicit flavor lore entry
        monster_ids = {m["id"] for m in wiki_data["monsters"]}
        self.assertTrue(
            monster_ids.issubset(set(MONSTER_LORE)),
            f"Missing MONSTER_LORE entries: {sorted(monster_ids - set(MONSTER_LORE))}",
        )

    def test_chat_dialogue_filter_excludes_combat_and_system_status(self) -> None:
        mmo = MMOSimulator(self.world, seed=19)
        # Initial welcome system message should not mention [Y] wave
        self.assertTrue(mmo.chat_log)
        self.assertNotIn("[Y]", mmo.chat_log[0].text)

        mmo.push_combat("You struck Skeleton for 4 DMG.")
        mmo.push_dialogue("cactus_jack", "Mesa", "nice breeze today!")
        mmo.push_dialogue("Mushroom", "Hollow", "*soft spore chime*")
        mmo.notify_local_player_camp(0.0, 0.0)  # system status message
        mmo.notify_local_player_camp_packed(0.0, 0.0)  # system status message
        self.assertIn("You packed up your camp in ", mmo.chat_log[-1].text)
        self.assertTrue(mmo.chat_log[-1].is_system)

        dlg = mmo.recent_messages(tab="dialogue", limit=10)
        dlg_texts = [m.text for m in dlg]
        self.assertIn("nice breeze today!", dlg_texts)
        self.assertIn("*soft spore chime*", dlg_texts)
        for m in dlg:
            self.assertFalse(m.is_system, f"System message leaked into Dialogue tab: {m}")
            self.assertNotEqual(m.channel, "combat", f"Combat message leaked into Dialogue tab: {m}")

        cbt = mmo.recent_messages(tab="combat", limit=10)
        self.assertEqual(len(cbt), 1)
        self.assertEqual(cbt[0].channel, "combat")

    def test_manual_client_updater_paths_and_restart_command(self) -> None:
        import subprocess
        from pathlib import Path
        from core.updater import ManualUpdater, pull_latest_update, spawn_restarted_game

        repo = Path(__file__).resolve().parent.parent

        def make_cp(stdout: str = "", returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)

        # 1. Non-main branch refuses pull safely
        res_branch = pull_latest_update(
            repo,
            runner=lambda cmd, cwd, timeout: make_cp("feat/test\n"),
        )
        self.assertEqual(res_branch.status, "wrong_branch")
        self.assertFalse(res_branch.should_restart)

        # 2. Dirty working tree refuses pull safely
        def dirty_runner(cmd, cwd, timeout):
            if cmd[:2] == ["git", "rev-parse"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp(" M main.py\n")
            return make_cp()

        res_dirty = pull_latest_update(repo, runner=dirty_runner)
        self.assertEqual(res_dirty.status, "dirty")
        self.assertFalse(res_dirty.should_restart)

        # 3. Already up to date -> no pull, no restart
        def up_to_date_runner(cmd, cwd, timeout):
            if cmd == ["git", "rev-parse", "--abbrev-ref", "HEAD"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp("")
            if cmd == ["git", "rev-parse", "--short", "HEAD"]:
                return make_cp("abc1234\n")
            if cmd[:2] == ["git", "fetch"]:
                return make_cp("")
            if cmd[:2] == ["git", "rev-list"]:
                return make_cp("0\n")
            raise AssertionError(f"Unexpected command: {cmd}")

        res_uptodate = pull_latest_update(repo, boot_sha="abc1234", runner=up_to_date_runner)
        self.assertEqual(res_uptodate.status, "up_to_date")
        self.assertFalse(res_uptodate.should_restart)

        # 3b. External git pull advanced disk HEAD ahead of boot_sha (0 incoming commits, still restarts!)
        def drifted_runner(cmd, cwd, timeout):
            if cmd == ["git", "rev-parse", "--abbrev-ref", "HEAD"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp("")
            if cmd == ["git", "rev-parse", "--short", "HEAD"]:
                return make_cp("4167b98\n")
            if cmd[:2] == ["git", "fetch"]:
                return make_cp("")
            if cmd[:2] == ["git", "rev-list"]:
                return make_cp("0\n")
            if cmd[:2] == ["git", "diff"]:
                return make_cp("assets/monsters/goblin.py\n")
            raise AssertionError(f"Unexpected command: {cmd}")

        res_drifted = pull_latest_update(repo, boot_sha="c147446", runner=drifted_runner)
        self.assertEqual(res_drifted.status, "updated")
        self.assertTrue(res_drifted.should_restart)
        self.assertEqual(res_drifted.old_sha, "c147446")
        self.assertEqual(res_drifted.new_sha, "4167b98")

        # 4. Fast-forward update with requirements.txt change triggers pip & restart
        calls: list[list[str]] = []
        sha_seq = iter(["abc1234\n", "def5678\n"])

        def update_runner(cmd, cwd, timeout):
            calls.append(cmd)
            if cmd == ["git", "rev-parse", "--abbrev-ref", "HEAD"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp("")
            if cmd == ["git", "rev-parse", "--short", "HEAD"]:
                return make_cp(next(sha_seq))
            if cmd[:2] == ["git", "fetch"]:
                return make_cp("")
            if cmd[:2] == ["git", "rev-list"]:
                return make_cp("2\n")
            if cmd[:2] == ["git", "pull"]:
                return make_cp("Updating abc1234..def5678\n")
            if cmd[:2] == ["git", "diff"]:
                return make_cp("main.py\npyproject.toml\n")
            if "pip" in cmd:
                return make_cp("")
            raise AssertionError(f"Unexpected command: {cmd}")

        res_upd = pull_latest_update(repo, python_exe="python", runner=update_runner)
        self.assertEqual(res_upd.status, "updated")
        self.assertTrue(res_upd.should_restart)
        self.assertEqual(res_upd.commits_pulled, 2)
        self.assertEqual(res_upd.old_sha, "abc1234")
        self.assertEqual(res_upd.new_sha, "def5678")
        self.assertTrue(res_upd.deps_updated)
        self.assertTrue(any("pip" in c for c in calls))

        # 5. ManualUpdater never runs until start() is called and delivers result via poll_result()
        upd = ManualUpdater(repo, runner=up_to_date_runner)
        self.assertFalse(upd.is_running)
        self.assertIsNone(upd.poll_result())
        self.assertTrue(upd.start())
        import time as _time
        deadline = _time.monotonic() + 3.0
        polled = None
        while _time.monotonic() < deadline:
            polled = upd.poll_result()
            if polled is not None:
                break
            _time.sleep(0.01)
        self.assertIsNotNone(polled)
        self.assertEqual(polled.status, "up_to_date")

        # 6. spawn_restarted_game preserves CLI flags and targets main.py
        spawned: list[tuple[list[str], dict]] = []
        cmd = spawn_restarted_game(
            repo,
            argv=["main.py", "--biome", "valley", "--no-save"],
            python_exe="py.exe",
            popen_fn=lambda c, **kw: spawned.append((c, kw)),
        )
        self.assertEqual(cmd[0], "py.exe")
        self.assertTrue(cmd[1].endswith("main.py"))
        self.assertEqual(cmd[2:], ["--biome", "valley", "--no-save"])
        self.assertEqual(len(spawned), 1)

    def test_procedural_dialogue_grammar_tavern_and_overworld(self) -> None:
        from core.dialogue_grammar import (
            ROLE_GRAMMARS,
            build_biome_context,
            expand_grammar,
            generate_dialogue,
        )
        from world.tavern_data import TavernWorldData

        rng = random.Random(77)

        # 1. Grammar modifiers (#a:, #cap:, #price#, recursive nested tokens)
        s1 = expand_grammar("Traded #price# for #a:trade_item# out in #biome#!", rng=rng)
        self.assertNotIn("#", s1)
        self.assertIn("Traded ", s1)
        self.assertIn(" out in ", s1)
        self.assertEqual(expand_grammar("#a:item#", context={"item": "iron lantern"}), "an iron lantern")
        self.assertEqual(expand_grammar("#a:item#", context={"item": "wheel of cheese"}), "a wheel of cheese")

        # 2. Every role grammar expands cleanly with zero leftover '#' tokens and high variety
        for role_key in ROLE_GRAMMARS:
            ctx = build_biome_context("valley") if role_key == "overworld_idle" else None
            seen: list[str] = []
            for _ in range(18):
                line = generate_dialogue(role_key, rng=rng, context=ctx, recent=seen[-6:])
                self.assertNotIn("#", line, f"Unexpanded token in {role_key}: {line}")
                self.assertTrue(len(line) > 10)
                if seen:
                    self.assertNotEqual(line, seen[-1])
                seen.append(line)
            self.assertGreaterEqual(len(set(seen)), 10, f"Low variety for {role_key}")

        # 3. Tavern NPCs produce fresh procedural lines through talk_to_npc
        tav = TavernWorldData(seed=19)
        inn = next(n for n in tav.npcs if n.role == "innkeeper")
        inn_lines = [tav.talk_to_npc(inn, 6.5, 0.0, sim_time=float(i * 10)) for i in range(12)]
        self.assertTrue(all("#" not in ln for ln in inn_lines))
        self.assertGreaterEqual(len(set(inn_lines)), 8)

    def test_world_emergence_moods_rumors_ecosystem_pantry_and_records(self) -> None:
        from core.currency import Currency
        from core.dialogue_grammar import build_emergence_context, expand_grammar
        from core.emergence import EmergenceManager
        from world.tavern_data import TavernWorldData

        em = EmergenceManager(seed=101)

        # 1. NPC Mood, Purse, and 4-item Short-Term Memory Ring
        st = em.get_npc_state("tavern_patron_lyra")
        st.adjust_purse(-15)
        st.remember("lost 15c at Poker Dice", mood_delta=-0.35)
        self.assertEqual(st.purse_copper, 30)
        self.assertEqual(st.latest_memory(), "lost 15c at Poker Dice")
        for i in range(6):
            st.remember(f"mem_{i}")
        self.assertEqual(len(st.memories), 4)
        self.assertEqual(st.latest_memory(), "mem_5")

        # 2. World Event Log & Rumor Mill -> Dialogue Grammar injection
        em.record_event("You landed a 92 cm Aurora Sturgeon in Alpine Peaks")
        ctx, reactive = build_emergence_context(em, "tavern_patron_lyra", rng=random.Random(3))
        self.assertIn("recent_rumor", ctx)
        self.assertIn("npc_memory", ctx)
        self.assertIn("daily_special", ctx)
        self.assertIn("darts_champ", ctx)
        self.assertTrue(len(reactive) >= 4)
        for tpl in reactive:
            out = expand_grammar(tpl, rng=random.Random(5), context=ctx)
            self.assertNotIn("#", out)

        # 3. Inn Pantry decay, scarcity bonus payout, and Daily Special update
        em.pantry.fish = 18.0  # scarce!
        self.assertEqual(em.pantry.payout_copper("fish"), 28 * 4)
        cur = Currency(0)
        pay, special = em.pantry.deliver_supply("fish", "Brook Trout", cur)
        self.assertEqual(pay, 28 * 4)
        self.assertEqual(cur.total_copper, 28 * 4)
        self.assertIn("Brook Trout", special)
        self.assertGreater(em.pantry.fish, 45.0)
        self.assertLess(em.pantry.payout_copper("fish"), 28 * 4)

        # 4. Tavern Records (Darts & Dice streak)
        self.assertTrue(em.records.record_darts_score(120, holder="You"))
        self.assertEqual(em.records.darts_holder, "You")
        self.assertEqual(em.records.darts_best_score, 120)
        self.assertFalse(em.records.record_darts_score(95, holder="Doran"))
        for _ in range(3):
            em.records.record_dice_outcome("win", holder="You")
        self.assertEqual(em.records.dice_holder, "You")
        self.assertEqual(em.records.dice_best_streak, 3)

        # 5. Local 2 Hz Ecosystem (throttled + predator-prey fleeing + bear campfire curiosity, never breaks combat)
        frog = spawn_monster("frog", "eco_frog", 10.0, 10.0, seed=1)
        sal = spawn_monster("red_salamander", "eco_sal", 12.0, 10.0, seed=2)
        bear = spawn_monster("bear", "eco_bear", 20.0, 20.0, seed=3)
        # Sub-0.5s call is throttled to 0 work!
        self.assertEqual(em.tick_local_ecosystem(0.10, 11.0, 10.0, [frog, sal, bear], campfires=[(12.0, 0.0, 20.0)]), 0)
        # Crossing 0.5s triggers frog fleeing salamander & bear approaching campfire!
        nudges = em.tick_local_ecosystem(0.45, 11.0, 10.0, [frog, sal, bear], campfires=[(12.0, 0.0, 20.0)], phase_name="NIGHT")
        self.assertGreaterEqual(nudges, 2)
        self.assertLess(frog._wander_x, frog.x)  # frog flees West away from salamander!
        self.assertLess(bear._wander_x, bear.x)  # bear approaches campfire to the West!

        # 6. Persistence roundtrip inside PlayerProfile
        prof = PlayerProfile()
        prof.emergence = em
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.emergence.records.darts_best_score, 120)
        self.assertEqual(restored.emergence.records.darts_holder, "You")
        self.assertIn("Brook Trout", restored.emergence.pantry.daily_special)
        self.assertEqual(restored.emergence.get_npc_state("tavern_patron_lyra").purse_copper, 30)
        self.assertIn("You landed a 92 cm Aurora Sturgeon in Alpine Peaks", restored.emergence.world_events)

        # 7. Tavern NPCs seamlessly pull emergence context without errors
        tav = TavernWorldData(seed=5)
        tav.emergence = restored.emergence
        inn = next(n for n in tav.npcs if n.role == "innkeeper")
        for i in range(8):
            ln = tav.talk_to_npc(inn, 6.5, 0.0, sim_time=float(i * 5))
            self.assertNotIn("#", ln)

    def test_emergence_social_arcs_pulses_visitors_and_notice_board(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator
        from core.currency import Currency
        from core.dialogue_grammar import build_emergence_context, expand_grammar
        from core.emergence import EmergenceManager, VISITING_EXPLORER_POOL
        from world.tavern_data import TavernWorldData

        em = EmergenceManager(seed=77)
        rng = random.Random(13)

        # 1. Social Graph (Relationships, Rivalries & Friendships)
        gossip = em.sample_relationship_gossip(rng=rng)
        self.assertIsNotNone(gossip)
        self.assertTrue(len(gossip) > 12)

        # 2. NPC Personal Mini-Arcs advance through 3 stages and log World Events on completion
        arc = em.mini_arcs["tavern_patron_lyra"]
        self.assertEqual(arc.stage_idx, 0)
        done1, ev1 = arc.advance()
        self.assertFalse(done1)
        self.assertEqual(ev1, "")
        self.assertEqual(arc.stage_idx, 1)
        done2, ev2 = arc.advance()
        self.assertTrue(done2)
        self.assertIn("Lyra", ev2)
        self.assertEqual(arc.stage_idx, 2)
        done3, _ = arc.advance()
        self.assertFalse(done3)
        self.assertEqual(arc.stage_idx, 0)
        # World clock also advances mini-arcs every 16 in-game hours
        stages_before = sum(a.stage_idx for a in em.mini_arcs.values())
        em.tick_game_hours(17.0)
        self.assertNotEqual(sum(a.stage_idx for a in em.mini_arcs.values()), stages_before)

        # 3. Regional World Pulse Conditions (2 active, biome modifiers, rotation after 10h)
        self.assertEqual(len(em.active_pulses), 2)
        initial_ids = {p.pulse_id for p in em.active_pulses}
        # Verify at least one gameplay modifier activates on its target biome
        found_mod = False
        for p in em.active_pulses:
            if (
                em.fishing_wait_multiplier(p.biome_id) < 1.0
                or em.herb_shiny_bonus(p.biome_id) > 0.0
                or em.mining_chip_multiplier(p.biome_id) < 1.0
                or em.bonus_copper_for_biome(p.biome_id) > 0
            ):
                found_mod = True
        self.assertTrue(found_mod)
        # Advance 11h to trigger pulse rotation
        em.tick_game_hours(11.0)
        self.assertEqual(len(em.active_pulses), 2)
        self.assertNotEqual({p.pulse_id for p in em.active_pulses}, initial_ids)

        # Dialogue grammar injects social_gossip, world_pulse, and mini_arc cleanly
        ctx, reactive = build_emergence_context(em, "tavern_patron_lyra", rng=rng)
        self.assertIn("social_gossip", ctx)
        self.assertIn("world_pulse", ctx)
        self.assertIn("mini_arc", ctx)
        for tpl in reactive:
            out = expand_grammar(tpl, rng=rng, context=ctx)
            self.assertNotIn("#", out)

        # 4. Traveling Overworld Explorers Visiting The Pinecrest Inn (never in two places at once)
        em.visiting_explorer_handle = VISITING_EXPLORER_POOL[0]
        em.visitor_version += 1
        tav = TavernWorldData(seed=7)
        tav.emergence = em
        tav.sync_visiting_explorer()
        visitors = [n for n in tav.npcs if n.role == "visitor"]
        self.assertEqual(len(visitors), 1)
        self.assertEqual(visitors[0].npc_id, f"tavern_visitor_{VISITING_EXPLORER_POOL[0]}")
        self.assertLessEqual(tav.ground_floor_npc_count, 6)
        v_line = tav.talk_to_npc(visitors[0], visitors[0].x, visitors[0].z, sim_time=12.0)
        self.assertNotIn("#", v_line)

        mmo = MMOSimulator(self.world)
        mmo.emergence = em
        mmo.update(0.1, 0.0, 0.0, "DAY")
        vis_overworld = next(p for p in mmo.players if p.profile.handle == VISITING_EXPLORER_POOL[0])
        self.assertTrue(vis_overworld.in_tavern)
        others_in_tavern = [p for p in mmo.players if p.profile.handle != VISITING_EXPLORER_POOL[0] and p.in_tavern]
        self.assertEqual(len(others_in_tavern), 0)

        # 5. Dynamic Tavern Notice Board (Quest instances: accept -> track -> turn in -> rotate, persistence)
        from core.quests import Quest, QuestLog

        self.assertTrue(tav.is_near_notice_board(4.6, 0.0, 8.6))
        self.assertFalse(tav.is_near_notice_board(0.0, 0.0, 0.0))
        self.assertEqual(len(em.notices), 3)
        self.assertTrue(all(isinstance(q, Quest) for q in em.notices))
        ql = QuestLog()
        n0 = em.notices[0]
        cur = Currency(0)

        # Cannot turn in before accepting
        ok_before, _, _ = em.turn_in_notice(n0.quest_id, ql, cur)
        self.assertFalse(ok_before)

        # Accept first notice quest -> enters QuestLog and disappears from available board
        ok_acc, msg_acc, accepted = em.accept_notice(0, ql)
        self.assertTrue(ok_acc, msg_acc)
        self.assertIsNotNone(accepted)
        self.assertEqual(accepted.quest_id, n0.quest_id)
        self.assertEqual(len(ql.active()), 1)
        # Same template cannot appear as available while active
        self.assertFalse(any(q.template_id == accepted.template_id for q in em.available_notices(ql)))

        # Cannot turn in before completion condition is satisfied
        ok_early, _, _ = em.turn_in_notice(accepted.quest_id, ql, cur)
        self.assertFalse(ok_early)

        # Progress the accepted quest via QuestLog until complete
        obj = accepted.primary_objective
        self.assertIsNotNone(obj)
        prog, completed = ql.record_progress(
            obj.kind,
            target_id=obj.target_id,
            target_name=obj.target_name,
            biome_id=obj.target_biome,
            amount=obj.target,
        )
        self.assertTrue(any(q.quest_id == accepted.quest_id for q in prog))
        self.assertTrue(any(q.quest_id == accepted.quest_id for q in completed))
        self.assertTrue(accepted.check_completed())

        # Turn in -> awards copper, removes from active QuestLog, rotates board
        expected_reward = accepted.reward_copper
        ok_claim, msg_claim, turned = em.turn_in_notice(accepted.quest_id, ql, cur)
        self.assertTrue(ok_claim, msg_claim)
        self.assertIsNotNone(turned)
        self.assertEqual(cur.total_copper, expected_reward)
        self.assertEqual(len(ql.active()), 0)
        self.assertEqual(len(em.notices), 3)

        # 6. Persistence roundtrip preserves pulses, visitor, arcs, notices, and quest_log
        em.accept_notice(0, ql)
        prof = PlayerProfile()
        prof.emergence = em
        prof.quest_log = ql
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(len(restored.emergence.active_pulses), 2)
        self.assertEqual(restored.emergence.visiting_explorer_handle, em.visiting_explorer_handle)
        self.assertEqual(len(restored.emergence.notices), 3)
        self.assertEqual(len(restored.quest_log.active()), 1)
        self.assertEqual(restored.quest_log.active()[0].quest_id, ql.active()[0].quest_id)
        self.assertEqual(restored.emergence.mini_arcs["tavern_patron_lyra"].stage_idx, em.mini_arcs["tavern_patron_lyra"].stage_idx)

    def test_chat_word_wrap_and_mode_cycling(self) -> None:
        from assets.npcs.mmo_sim import (
            ChatMessage,
            cycle_chat_mode,
            format_chat_message,
            wrap_chat_messages,
        )

        # 1. Three-state chat view mode cycle matches map-style cycling
        self.assertEqual(cycle_chat_mode("compact"), "expanded")
        self.assertEqual(cycle_chat_mode("expanded"), "off")
        self.assertEqual(cycle_chat_mode("off"), "compact")
        self.assertEqual(cycle_chat_mode("unknown"), "compact")

        # 2. Long messages wrap cleanly without truncation and indent continuation lines
        long_msg = ChatMessage(
            sender="Lyra",
            biome="Tavern",
            text="Just heard Bramwell ran low on Brook Trout and offered extra copper to anyone returning from Emerald Valley with a fresh catch!",
            rgb=(255, 228, 152),
            channel="dialogue",
        )
        full = format_chat_message(long_msg)
        self.assertIn("fresh catch!", full)
        wrapped = wrap_chat_messages([long_msg], max_chars=44, max_lines=10)
        self.assertGreaterEqual(len(wrapped), 3)
        for idx, (ln, rgb) in enumerate(wrapped):
            self.assertLessEqual(len(ln), 44)
            self.assertEqual(rgb, (255, 228, 152))
            if idx > 0:
                self.assertTrue(ln.startswith("  "))
        rejoined = " ".join(ln.strip() for ln, _ in wrapped)
        self.assertIn("fresh catch!", rejoined)

        # 3. Visual line cap keeps only the most recent lines at the bottom
        many = [
            ChatMessage(sender="Bramwell", biome="Tavern", text=f"Line number {i} with enough words to wrap nicely across rows", channel="dialogue")
            for i in range(12)
        ]
        compact_lines = wrap_chat_messages(many, max_chars=40, max_lines=7)
        expanded_lines = wrap_chat_messages(many, max_chars=80, max_lines=20)
        self.assertEqual(len(compact_lines), 7)
        self.assertIn("Line number 11", " ".join(ln for ln, _ in compact_lines))
        self.assertGreater(len(expanded_lines), len(compact_lines))

    def test_world_calendar_history_chronicle_and_crownwatch_library(self) -> None:
        """Year 0 Day 0 calendar rollover, WorldHistory emergence hooks, and Crownwatch Library layout."""
        from core.emergence import EmergenceManager
        from core.history import DAYS_PER_YEAR, WorldCalendar, WorldHistory
        from world.library_data import LIBRARY_ENTRY_SPAWN, LIBRARY_LECTERN_POS, LibraryWorldData
        from world.overworld_data import LIBRARY_EXTERIOR_CENTER

        # 1. WorldCalendar starts at Year 0, Day 0, rolls over at 24h/day and 100 days/year
        cal = WorldCalendar(year=0, day=0, hour=23.0)
        cal.advance_hours(2.5)
        self.assertEqual((cal.year, cal.day), (0, 1))
        self.assertAlmostEqual(cal.hour, 1.5, places=3)
        cal.advance_hours(24.0 * (DAYS_PER_YEAR - 1))
        self.assertEqual((cal.year, cal.day), (1, 0))
        self.assertEqual(cal.format_short(), "Y1 D0 01:30")
        self.assertEqual(cal.format_full(), "Year 1, Day 0, Spring  |  01:30")
        cal.advance_hours(24.0 * 33)
        self.assertEqual(cal.format_full(), "Year 1, Day 33, Summer  |  01:30")

        # 2. WorldHistory records session chronicle entries, filters by category, and receives EmergenceManager beats
        hist = WorldHistory(start_hour=12.0)
        self.assertEqual(len(hist.entries), 1)
        em = EmergenceManager(seed=3)
        em.history = hist
        em.record_event("You purchased the permanent deed to Room 101 at The Pinecrest Inn", category="inn")
        hist.advance_hours(2.0)
        em.tick_game_hours(2.0)
        self.assertGreaterEqual(len(hist.entries), 3)
        self.assertTrue(any("Room 101" in e.text for e in hist.filtered("inn")))

        # 3. Crownwatch Library exterior trigger & interior lectern/exit/collision
        lx, lz = LIBRARY_EXTERIOR_CENTER
        self.assertTrue(self.world.is_near_library_entrance(lx, lz - 3.0))
        lib = LibraryWorldData()
        sx, sz, _ = LIBRARY_ENTRY_SPAWN
        self.assertTrue(lib.is_near_exit(sx, sz - 1.2))
        self.assertTrue(lib.is_near_chronicle_lectern(LIBRARY_LECTERN_POS[0], LIBRARY_LECTERN_POS[1] - 1.2))
        clamped_x, clamped_z = lib.resolve_collisions(99.0, 99.0)
        self.assertLess(clamped_x, 10.0)
        self.assertLess(clamped_z, 16.0)

    def test_explorers_wear_real_bucketed_gear_with_levels_and_stats(self) -> None:
        from assets.items import get_item
        from assets.npcs.explorer_gear import EXPLORER_LOADOUTS, build_explorer_gear, gear_for_handle
        from assets.npcs.mmo_sim import WANDERER_ROSTER
        from core.item_requirements import get_item_requirements
        from core.stats import compute_character_stats

        handles = {p.handle for p in WANDERER_ROSTER}
        self.assertEqual(set(EXPLORER_LOADOUTS), handles)
        buckets = [EXPLORER_LOADOUTS[h].bucket for h in sorted(handles)]
        expected_buckets = {"caster": 11, "leather": 12, "fighter": 12}
        for b, want in expected_buckets.items():
            self.assertEqual(buckets.count(b), want, b)

        weapon_ok = {
            "caster": {"staff", "slingshot"},
            "leather": {"dagger", "crossbow", "sword", "bow"},
            "fighter": {"sword", "mace"},
        }
        for handle in sorted(handles):
            lo = EXPLORER_LOADOUTS[handle]
            gear = build_explorer_gear(handle)
            self.assertIsNotNone(gear, handle)
            # Everything in the loadout is a real catalog item that is actually equipped (no silent drops)
            want = (lo.weapon, lo.offhand, lo.head, lo.chest, lo.legs, lo.hands, lo.feet)
            self.assertEqual(gear.snapshot(), want, handle)
            for slot in ("head", "chest", "legs"):
                iid = getattr(lo, slot)
                if not iid:
                    self.assertEqual(lo.bucket, "caster", f"{handle} missing {slot}")  # catalog has no Caster legs
                    continue
                cat = get_item(iid)
                self.assertIsNotNone(cat, iid)
                self.assertEqual(cat.armor_class, lo.bucket, f"{handle} {slot}")
                self.assertEqual(cat.armor_slot, slot, iid)
            wpn = get_item(lo.weapon)
            self.assertIn(wpn.subtype, weapon_ok[lo.bucket], f"{handle} {lo.weapon}")
            if lo.offhand:
                self.assertEqual(lo.bucket, "fighter")
                self.assertEqual(get_item(lo.offhand).category, "shield")
            # Level was raised just enough to wear it all; stats are mercenary-style (allocated + gear)
            totals = gear.stat_totals()
            for it in gear.inventory.active_bag.slots:
                if it is not None and it.equipped:
                    req = get_item_requirements(it)
                    self.assertGreaterEqual(gear.char_level, req.level, (handle, it.item_id))
                    for k, v in req.stat_requirements().items():
                        self.assertGreaterEqual(totals[k], v, (handle, it.item_id, k))
            expect = compute_character_stats(gear.inventory, None, allocated_stats=gear.progress.allocated_stats).as_dict()
            self.assertEqual(totals, expect)
            self.assertEqual(sum(gear.progress.allocated_stats.values()), gear.char_level - 1)
        # Deterministic, shared default + "finding gear" path: a too-weak explorer cannot wear a renowned helm,
        # but equips it after levelling and the rig revision ticks so the visual repaints.
        pip = build_explorer_gear("frost_pip")
        rev = pip.revision
        self.assertFalse(pip.equip_item_id("armet_of_unbroken_valor"))
        self.assertEqual(pip.snapshot()[2], "woolen_chaperon")
        pip.progress.focus = ("strength", "vitality")  # retrains as a fighter, then levels up
        pip.set_char_level(40)
        self.assertTrue(pip.equip_item_id("armet_of_unbroken_valor"))
        self.assertEqual(pip.snapshot()[2], "armet_of_unbroken_valor")
        self.assertGreater(pip.revision, rev)
        self.assertIs(gear_for_handle("trout_wizard"), gear_for_handle("trout_wizard"))

    def test_expanded_dialogue_grammar_relational_tuples_and_natural_features(self) -> None:
        import random
        from assets.npcs.mmo_sim import NATURAL_EYE_COLORS, NATURAL_SKIN_TONES, WANDERER_ROSTER
        from core.dialogue_grammar import (
            BASE_RULES,
            ROLE_GRAMMARS,
            build_biome_context,
            build_emergence_context,
            generate_dialogue,
        )
        from core.emergence import EmergenceManager

        # 1. Expanded grammar atom pools & zero unexpanded tokens across all role grammars
        for atom_key in ("spell_lore", "landmark", "wildlife", "gear_note", "town_folk"):
            self.assertIn(atom_key, BASE_RULES)
            self.assertGreaterEqual(len(BASE_RULES[atom_key]), 5)
        self.assertIn("townsfolk_librarian", ROLE_GRAMMARS)

        rng = random.Random(101)
        em = EmergenceManager(seed=101)

        ctx = dict(build_biome_context("valley"))
        em_ctx, em_tpls = build_emergence_context(em, npc_id="trout_wizard", rng=rng, biome_id="valley")
        self.assertNotIn("pair_story", em_ctx)
        self.assertNotIn("visiting_explorer", em_ctx)
        self.assertNotIn("daily_special", em_ctx)
        self.assertNotIn("darts_champ", em_ctx)
        self.assertNotIn("social_gossip", em_ctx)
        self.assertNotIn("pantry_status", em_ctx)  # steady pantry is silent; only low stock emits
        self.assertIn("top_treasure", em_ctx)
        ctx.update(em_ctx)

        generated: set[str] = set()
        for role_key in ROLE_GRAMMARS:
            for _ in range(12):
                line = generate_dialogue(role_key, rng=rng, context=ctx, extra_templates=em_tpls)
                self.assertNotIn("#", line, f"Unexpanded token in {role_key}: {line}")
                self.assertGreater(len(line), 8)
                generated.add(line)
        self.assertGreaterEqual(len(generated), 40)

        # 2. Pantry status tuple reacts to scarcity vs abundance & persists world state cleanly
        em.pantry.fish = 15.0
        self.assertEqual(em.pantry_status_tuple()[0], "low_fish")
        em.pantry.fish = 90.0
        em.pantry.herbs = 15.0
        self.assertEqual(em.pantry_status_tuple()[0], "low_herbs")
        em.pantry.herbs = 90.0
        self.assertEqual(em.pantry_status_tuple()[0], "abundant")

        em.tick_game_hours(10.5)
        saved = em.to_dict()
        em2 = EmergenceManager(seed=202)
        em2.load_dict(saved)
        self.assertEqual([p.pulse_id for p in em2.active_pulses], [p.pulse_id for p in em.active_pulses])

        # 3. Natural skin tones (strictly warm R > G > B, never green/blue) and natural eye colors across all explorers
        self.assertEqual(len(WANDERER_ROSTER), 35)
        skins_used = {p.skin_rgb for p in WANDERER_ROSTER}
        eyes_used = {p.eye_rgb for p in WANDERER_ROSTER}
        self.assertEqual(skins_used, set(NATURAL_SKIN_TONES))
        self.assertEqual(eyes_used, set(NATURAL_EYE_COLORS))
        for p in WANDERER_ROSTER:
            r, g, b = p.skin_rgb
            self.assertGreater(r, g, f"Unnatural skin tone on {p.handle}: {p.skin_rgb}")
            self.assertGreater(g, b, f"Unnatural skin tone on {p.handle}: {p.skin_rgb}")

    def test_monster_reaction_emergence_rules(self) -> None:
        """General MonsterReactionRule tuple schema & Mushroom Hollow Will-o'-Wisp -> Mushroom aggro rule."""
        from assets.combat import CombatController
        from assets.monsters import GlowMoth, Mushroom
        from core.emergence import (
            DEFAULT_MONSTER_REACTION_RULES,
            MonsterReactionRule,
            evaluate_monster_reactions,
        )

        # 1. Verify Mushroom Hollow rule tuple is registered in DEFAULT_MONSTER_REACTION_RULES
        self.assertTrue(
            any(
                r.as_tuple() == ("mushroom", "attacked", "glow_moth", "aggro", "sight_range", 1.0, "hollow")
                for r in DEFAULT_MONSTER_REACTION_RULES
            )
        )

        # 2. Attacking a Will-o'-Wisp aggros Mushrooms within sight_range (11.5u), not distant ones
        wisp = GlowMoth("wisp_1", 0.0, 1.4, temperament="passive", seed=1)
        near_shroom = Mushroom("mush_near", 6.0, 1.4, temperament="passive", seed=2)   # dist = 6.0 <= 11.5
        far_shroom = Mushroom("mush_far", 20.0, 1.4, temperament="passive", seed=3)    # dist = 20.0 > 11.5
        self.assertFalse(near_shroom.engaged)
        self.assertFalse(far_shroom.engaged)

        combat = CombatController()
        events = combat.try_attack(0.0, 0.0, 0.0, 0.0, [wisp, near_shroom, far_shroom], biome_id="hollow")
        self.assertFalse(wisp.alive)
        self.assertTrue(near_shroom.engaged)
        self.assertFalse(far_shroom.engaged)
        self.assertTrue(any(ev.kind == "alert" for ev in events))

        # 3. General schema also supports ongoing 'engaged_in_combat' peer triggers
        peer_rule = MonsterReactionRule(
            reactor_species="mushroom",
            trigger="engaged_in_combat",
            subject_species="mushroom",
            reaction="aggro",
            radius_mode="sight_range",
            radius_scale=1.0,
        )
        buddy = Mushroom("mush_buddy", 12.0, 1.4, temperament="passive", seed=4)  # dist to near_shroom = 6.0 <= 11.5
        self.assertFalse(buddy.engaged)
        hits = evaluate_monster_reactions(
            trigger="engaged_in_combat",
            subject=near_shroom,
            monsters=[near_shroom, buddy, far_shroom],
            rules=(peer_rule,),
        )
        self.assertEqual([r.id for r, _ in hits], ["mush_buddy"])
        self.assertTrue(buddy.engaged)
        self.assertFalse(far_shroom.engaged)

    def test_no_undefined_names_across_codebase(self) -> None:
        """Static AST check across all game modules (including Ursina 3D scenes & UI) to catch NameErrors."""
        import ast
        import builtins
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        builtin_names = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__"}
        scan_paths: list[Path] = [root / "main.py"]
        for sub in ("core", "world", "assets", "ui", "wiki", "tests"):
            sub_dir = root / sub
            if sub_dir.is_dir():
                scan_paths.extend(sorted(sub_dir.rglob("*.py")))

        def _collect_targets(node: ast.AST, out: set[str]) -> None:
            if isinstance(node, ast.Name):
                out.add(node.id)
            elif isinstance(node, (ast.Tuple, ast.List)):
                for elt in node.elts:
                    _collect_targets(elt, out)
            elif isinstance(node, ast.Starred):
                _collect_targets(node.value, out)

        def _collect_scope_bindings(stmts: list[ast.AST]) -> set[str]:
            """Collect all names bound directly in a scope (excluding nested function/class bodies)."""
            bound: set[str] = set()

            def _walk(n: ast.AST) -> None:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    bound.add(n.name)
                    return
                if isinstance(n, ast.Lambda):
                    return
                if isinstance(n, ast.Import):
                    for alias in n.names:
                        bound.add(alias.asname or alias.name.split(".")[0])
                    return
                if isinstance(n, ast.ImportFrom):
                    for alias in n.names:
                        if alias.name != "*":
                            bound.add(alias.asname or alias.name)
                    return
                if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                    if isinstance(n, ast.Assign):
                        for tgt in n.targets:
                            _collect_targets(tgt, bound)
                    else:
                        _collect_targets(n.target, bound)
                elif isinstance(n, ast.NamedExpr):
                    _collect_targets(n.target, bound)
                elif isinstance(n, (ast.For, ast.AsyncFor)):
                    _collect_targets(n.target, bound)
                elif isinstance(n, (ast.With, ast.AsyncWith)):
                    for item in n.items:
                        if item.optional_vars is not None:
                            _collect_targets(item.optional_vars, bound)
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    bound.add(n.name)
                elif isinstance(n, (ast.Global, ast.Nonlocal)):
                    bound.update(n.names)
                elif isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    return
                for ch in ast.iter_child_nodes(n):
                    _walk(ch)

            for s in stmts:
                _walk(s)
            return bound

        def _arg_names(args: ast.arguments) -> set[str]:
            out = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
            if args.vararg:
                out.add(args.vararg.arg)
            if args.kwarg:
                out.add(args.kwarg.arg)
            return out

        errors: list[str] = []

        for py_file in scan_paths:
            src = py_file.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(py_file))
            has_future_ann = any(
                isinstance(n, ast.ImportFrom)
                and n.module == "__future__"
                and any(a.name == "annotations" for a in n.names)
                for n in tree.body[:8]
            )
            rel = py_file.relative_to(root)

            def _check_node(node: ast.AST, env: set[str]) -> None:
                if isinstance(node, ast.Name):
                    if isinstance(node.ctx, ast.Load) and node.id not in env:
                        errors.append(f"{rel}:{node.lineno}: undefined name '{node.id}'")
                    return
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in node.decorator_list:
                        _check_node(dec, env)
                    for d in (*node.args.defaults, *[x for x in node.args.kw_defaults if x is not None]):
                        _check_node(d, env)
                    if not has_future_ann:
                        for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                            if a.annotation is not None:
                                _check_node(a.annotation, env)
                        if node.returns is not None:
                            _check_node(node.returns, env)
                    fn_env = env | _arg_names(node.args) | _collect_scope_bindings(node.body)
                    for st in node.body:
                        _check_node(st, fn_env)
                    return
                if isinstance(node, ast.ClassDef):
                    for dec in node.decorator_list:
                        _check_node(dec, env)
                    for b in node.bases:
                        _check_node(b, env)
                    for kw in node.keywords:
                        _check_node(kw.value, env)
                    cls_env = env | _collect_scope_bindings(node.body)
                    for st in node.body:
                        _check_node(st, cls_env)
                    return
                if isinstance(node, ast.Lambda):
                    for d in (*node.args.defaults, *[x for x in node.args.kw_defaults if x is not None]):
                        _check_node(d, env)
                    _check_node(node.body, env | _arg_names(node.args))
                    return
                if isinstance(node, ast.NamedExpr):
                    _check_node(node.value, env)
                    _collect_targets(node.target, env)
                    return
                if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                    comp_env = set(env)
                    for gen in node.generators:
                        _check_node(gen.iter, comp_env)
                        _collect_targets(gen.target, comp_env)
                        for if_clause in gen.ifs:
                            _check_node(if_clause, comp_env)
                    if isinstance(node, ast.DictComp):
                        _check_node(node.key, comp_env)
                        _check_node(node.value, comp_env)
                    else:
                        _check_node(node.elt, comp_env)
                    return
                if isinstance(node, ast.AnnAssign):
                    if not has_future_ann and node.annotation is not None:
                        _check_node(node.annotation, env)
                    if node.value is not None:
                        _check_node(node.value, env)
                    return
                if isinstance(node, ast.If):
                    # Skip `if TYPE_CHECKING:` blocks since those are type-only imports
                    if isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
                        return
                for ch in ast.iter_child_nodes(node):
                    _check_node(ch, env)

            mod_env = builtin_names | _collect_scope_bindings(tree.body)
            for st in tree.body:
                _check_node(st, mod_env)

        self.assertEqual(errors, [], "Undefined names found:\n" + "\n".join(errors[:20]))

    def test_scrollable_chat_window_slicing_and_history(self):
        from assets.npcs.mmo_sim import (
            MMOSimulator,
            slice_chat_window,
            wrap_all_chat_messages,
        )

        sim = MMOSimulator(self.world, seed=11)
        # Clear any initial greeting so message ordering is deterministic
        sim.chat_log.clear()
        for i in range(1, 31):
            sim.push_dialogue(f"Hero{i}", "General", f"Message number {i}", rgb=(220, 220, 220))

        # 1. all_messages returns full filtered history (not truncated to 8)
        all_msgs = sim.all_messages("all")
        self.assertEqual(len(all_msgs), 30)
        self.assertEqual(all_msgs[0].text, "Message number 1")
        self.assertEqual(all_msgs[-1].text, "Message number 30")

        # 2. Compact mode (7 visible lines): scroll_from_bottom=0 pins to latest 7
        wrapped_compact = wrap_all_chat_messages(all_msgs, max_chars=72)
        self.assertEqual(len(wrapped_compact), 30)
        vis_bottom, clamped_0, max_sc_c = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=0)
        self.assertEqual(clamped_0, 0)
        self.assertEqual(max_sc_c, 23)
        self.assertEqual(len(vis_bottom), 7)
        self.assertIn("Message number 24", vis_bottom[0][0])
        self.assertIn("Message number 30", vis_bottom[-1][0])

        # Scrolling up by 5 lines shifts window 5 lines earlier
        vis_mid, clamped_5, _ = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=5)
        self.assertEqual(clamped_5, 5)
        self.assertIn("Message number 19", vis_mid[0][0])
        self.assertIn("Message number 25", vis_mid[-1][0])

        # Scrolling past the top clamps cleanly to max_scroll and shows oldest lines
        vis_top, clamped_top, _ = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=999)
        self.assertEqual(clamped_top, 23)
        self.assertIn("Message number 1", vis_top[0][0])
        self.assertIn("Message number 7", vis_top[-1][0])

        # Scrolling below 0 clamps cleanly to 0
        _, clamped_neg, _ = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=-10)
        self.assertEqual(clamped_neg, 0)

        # 3. Expanded mode (20 visible lines): max_scroll = 10
        wrapped_exp = wrap_all_chat_messages(all_msgs, max_chars=108)
        vis_exp_bot, _, max_sc_e = slice_chat_window(wrapped_exp, visible_lines=20, scroll_from_bottom=0)
        self.assertEqual(max_sc_e, 10)
        self.assertEqual(len(vis_exp_bot), 20)
        self.assertIn("Message number 11", vis_exp_bot[0][0])
        self.assertIn("Message number 30", vis_exp_bot[-1][0])

        vis_exp_top, clamped_e_top, _ = slice_chat_window(wrapped_exp, visible_lines=20, scroll_from_bottom=10)
        self.assertEqual(clamped_e_top, 10)
        self.assertIn("Message number 1", vis_exp_top[0][0])
        self.assertIn("Message number 20", vis_exp_top[-1][0])

    def test_chat_slash_commands_and_sit_emote(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator
        from core.chat_commands import EMOTE_REGISTRY, list_emote_commands, parse_chat_input

        self.assertIn("sit", EMOTE_REGISTRY)
        self.assertIn("/sit", list_emote_commands())

        # Empty / whitespace input
        self.assertEqual(parse_chat_input("").kind, "empty")
        self.assertEqual(parse_chat_input("   ").kind, "empty")

        # Arbitrary chat message
        chat_sub = parse_chat_input("Hello by the bonfire!")
        self.assertEqual(chat_sub.kind, "chat")
        self.assertEqual(chat_sub.text, "Hello by the bonfire!")
        self.assertIsNone(chat_sub.emote_id)

        # /sit emote (case-insensitive)
        for raw in ("/sit", "/SIT", "  /Sit  "):
            sub = parse_chat_input(raw)
            self.assertEqual(sub.kind, "emote")
            self.assertEqual(sub.emote_id, "sit")
            self.assertEqual(sub.command, "sit")
            self.assertIn("cross-legged", sub.text)

        # Unknown slash command returns helpful error listing available emotes
        err = parse_chat_input("/backflip")
        self.assertEqual(err.kind, "error")
        self.assertIn("/sit", err.text)

        # Player chat message flows into MMOSimulator All & Dialogue tabs
        sim = MMOSimulator(self.world)
        sim.push_dialogue("You", "Emerald Valley", "Warm fire tonight!", rgb=(162, 242, 186))
        self.assertTrue(any(m.sender == "You" and m.text == "Warm fire tonight!" for m in sim.all_messages("all")))
        self.assertTrue(any(m.sender == "You" and m.text == "Warm fire tonight!" for m in sim.all_messages("dialogue")))

    def test_expanded_emergent_dialogue_cross_zone_weather_and_encounters(self) -> None:
        from assets.npcs.mmo_sim import _IDLE_LINES, _PERSONALITY_LINES, MMOSimulator
        from core.dialogue_grammar import (
            BASE_RULES,
            build_biome_context,
            build_emergence_context,
            expand_grammar,
        )
        from core.emergence import WORLD_PULSE_CATALOG, EmergenceManager

        rng = random.Random(2026)

        # 1. The delves people talk about are all real (Old Cinderstead among them) and legacy placeholder dungeon names are gone
        dungeons = set(BASE_RULES["dungeon"])
        self.assertEqual(
            dungeons,
            {
                "Sunken Sun Tomb",
                "Echoing Caverns",
                "The Ossuary",
                "Shattered Keep",
                "Smuggler's Grotto",
                "Astral Realm",
                "Forsaken Chapel",
                "Desecrated Fane",
                "Old Cinderstead",
            },
        )
        self.assertNotIn("zone_weather_report", BASE_RULES)
        for slot in ("dungeon_sighting", "monster_quirk", "faire_chatter", "interior_note"):
            self.assertIn(slot, BASE_RULES)
            self.assertGreaterEqual(len(BASE_RULES[slot]), 8)
            for entry in BASE_RULES[slot]:
                self.assertNotIn("#", expand_grammar(entry, rng=rng))

        # 2. All 13 biomes have rich idle lines, World Pulses, and clean cross-zone exclusion
        pulse_biomes = {p.biome_id for p in WORLD_PULSE_CATALOG}
        self.assertEqual(pulse_biomes, set(BIOME_IDS))
        self.assertEqual(set(_IDLE_LINES.keys()), set(BIOME_IDS))
        for bid in BIOME_IDS:
            self.assertGreaterEqual(len(_IDLE_LINES[bid]), 4, f"Sparse idle lines for {bid}")
            for phase in ("DAWN", "DAY", "SUNSET", "NIGHT"):
                b_ctx = build_biome_context(bid, phase_name=phase)
                self.assertNotIn(b_ctx["biome_name"], b_ctx["other_biome"])
                for p_tpls in _PERSONALITY_LINES.values():
                    for tpl in p_tpls:
                        out = expand_grammar(tpl, rng=rng, context=b_ctx)
                        self.assertNotIn("#", out)

        # 3. Notice Board rumors, angler PB records, world pulses, and Treasure Ledger flow cleanly into dialogue
        em = EmergenceManager(seed=314)
        em.record_fish_catch("trout_wizard", "Emerald Bass", 54.2)
        self.assertIsNotNone(em.sample_notice_rumor(rng=rng))
        self.assertIn("trout_wizard", em.sample_fish_record_rumor(rng=rng) or "")

        em_ctx, reactive = build_emergence_context(em, "forest_rowan", rng=rng, biome_id="dark_forest")
        self.assertIn("notice_rumor", em_ctx)
        self.assertIn("fish_record_rumor", em_ctx)
        self.assertIn("world_pulse", em_ctx)
        self.assertIn("top_treasure", em_ctx)
        self.assertTrue(any("#world_pulse#" in tpl for tpl in reactive))
        self.assertTrue(any("#top_treasure#" in tpl for tpl in reactive))
        for tpl in reactive:
            expanded = expand_grammar(tpl, rng=rng, context=em_ctx)
            self.assertNotIn("#", expanded)

        # 4. MMOSimulator cross-zone world chat & zone-in grace silence
        sim = MMOSimulator(self.world, seed=88)
        sim.emergence = em
        # Trigger remote cross-zone chat while local player stands in Red-Rock Mesa
        before_dlg = len(sim.all_messages("dialogue"))
        sim._remote_chat_cooldown = 0.01
        for sp in sim.players:
            sp.chat_cooldown = 99.0  # suppress local-radius chatter so remote chime-in is isolated
            sp.greet_cooldown = 99.0
        sim.update(0.05, 0.0, 0.0, "DAY")
        after_msgs = sim.all_messages("dialogue")
        self.assertEqual(len(after_msgs), before_dlg + 1)
        self.assertNotEqual(after_msgs[-1].biome, "Red-Rock")
        self.assertNotIn("#", after_msgs[-1].text)

        # Zone-in grace: newly-near explorers stay silent on arrival; only once the grace lapses may they remark.
        active_roamers = [p for p in sim.players if not p.in_tavern][:1]
        a = active_roamers[0]
        a.x, a.z = 4.0, 4.0
        a.state = "roam"
        a.speech_until = 0.0
        a.chat_cooldown = 0.0
        a.greet_cooldown = 99.0
        sim._remote_chat_cooldown = 99.0
        sim.update(0.05, 3.0, 3.0, "SUNSET")
        self.assertEqual(a.speech_text, "")
        self.assertGreater(a.quiet_until, sim.elapsed)
        a.quiet_until = 0.0
        a.chat_cooldown = 0.0
        sim._remote_chat_cooldown = 99.0
        sim.update(0.05, 3.0, 3.0, "SUNSET")
        self.assertTrue(bool(a.speech_text))

    def test_slowed_dialog_cadence_and_animated_sit_bow_wave_emotes(self) -> None:
        """Verify #152 (slowed world dialog cadence) and #161 (1.0s /sit + weapon sheath, /bow & /wave animations + ~70% explorer reciprocation)."""
        from assets.combat import CombatController
        from assets.npcs.mmo_sim import MMOSimulator
        from core.chat_commands import (
            BOW_DURATION,
            EMOTE_RECIPROCATE_CHANCE,
            EMOTE_REGISTRY,
            SIT_TRANSITION_DURATION,
            WAVE_DURATION,
            compute_bow_amount,
            compute_sit_progress,
            compute_wave_pose,
            parse_chat_input,
        )

        # 1. (#152) Slower emergent world dialog cadence (initial & post-chat cooldowns well spaced out)
        sim = MMOSimulator(self.world, seed=404)
        self.assertGreaterEqual(sim._remote_chat_cooldown, 35.0)
        self.assertTrue(all(sp.chat_cooldown >= 14.0 for sp in sim.players))

        # 2. (#161) /sit, /bow, and /wave parse cleanly and appear in unknown-command help
        for cmd in ("sit", "bow", "wave"):
            sub = parse_chat_input(f"/{cmd}")
            self.assertEqual(sub.kind, "emote")
            self.assertEqual(sub.emote_id, cmd)
            self.assertIn(cmd, EMOTE_REGISTRY)
        err = parse_chat_input("/unknownemote")
        self.assertIn("/bow", err.text)
        self.assertIn("/wave", err.text)

        # 3. /sit eases smoothly from 0.0 -> 1.0 over 1.0 second, and CombatController.sheath_weapon() sheaths immediately
        prog = 0.0
        for _ in range(10):  # 0.50s
            prog = compute_sit_progress(prog, True, 0.05)
        self.assertAlmostEqual(prog, 0.50, places=3)
        for _ in range(10):  # 1.00s total == SIT_TRANSITION_DURATION
            prog = compute_sit_progress(prog, True, 0.05)
        self.assertAlmostEqual(SIT_TRANSITION_DURATION, 1.0, places=3)
        self.assertAlmostEqual(prog, 1.0, places=3)

        cc = CombatController()
        self.assertTrue(cc.is_weapon_visibly_drawn)
        self.assertTrue(cc.sheath_weapon())
        self.assertFalse(cc.is_weapon_visibly_drawn)

        # 4. /bow starts straight (0.0), bows forward smoothly to 1.0 at midpoint, and stands straight again (0.0) at end
        self.assertAlmostEqual(compute_bow_amount(0.0, BOW_DURATION), 0.0, places=4)
        self.assertGreater(compute_bow_amount(BOW_DURATION * 0.25, BOW_DURATION), 0.3)
        self.assertAlmostEqual(compute_bow_amount(BOW_DURATION * 0.50, BOW_DURATION), 1.0, places=4)
        self.assertAlmostEqual(compute_bow_amount(BOW_DURATION, BOW_DURATION), 0.0, places=4)

        # 5. /wave raises arm smoothly, oscillates left/right while raised, and lowers back to 0.0
        env0, _ = compute_wave_pose(0.0, WAVE_DURATION)
        env_mid, osc_mid = compute_wave_pose(WAVE_DURATION * 0.38, WAVE_DURATION)
        env_end, _ = compute_wave_pose(WAVE_DURATION, WAVE_DURATION)
        self.assertAlmostEqual(env0, 0.0, places=4)
        self.assertAlmostEqual(env_mid, 1.0, places=4)
        self.assertNotAlmostEqual(osc_mid, 0.0, places=2)
        self.assertAlmostEqual(env_end, 0.0, places=4)

        # 6. Nearby explorer reciprocates /bow and /wave at ~70% probability and auto-completes back to None
        near_sp = next(sp for sp in sim.players if not sp.in_tavern)
        near_sp.x, near_sp.z = 500.0, 500.0
        near_sp.state = "idle"
        bow_backs = 0
        wave_backs = 0
        trials = 120
        for _ in range(trials):
            near_sp.active_emote = None
            if near_sp in sim.notify_local_player_emote("bow", 499.0, 499.0, reciprocate_chance=EMOTE_RECIPROCATE_CHANCE, radius=12.0):
                self.assertEqual(near_sp.active_emote, "bow")
                bow_backs += 1
            near_sp.active_emote = None
            if near_sp in sim.notify_local_player_emote("wave", 499.0, 499.0, reciprocate_chance=EMOTE_RECIPROCATE_CHANCE, radius=12.0):
                self.assertEqual(near_sp.active_emote, "wave")
                wave_backs += 1
        self.assertTrue(60 <= bow_backs <= 105, f"Expected ~70% bow reciprocation out of {trials}, got {bow_backs}")
        self.assertTrue(60 <= wave_backs <= 105, f"Expected ~70% wave reciprocation out of {trials}, got {wave_backs}")

        # Stepping MMOSimulator past BOW_DURATION returns the reciprocating explorer to active_emote=None
        near_sp.active_emote = "bow"
        near_sp.emote_timer = 0.0
        near_sp.emote_duration = BOW_DURATION
        for _ in range(int(BOW_DURATION / 0.05) + 2):
            sim.update(0.05, 499.0, 499.0, "DAY")
        self.assertIsNone(near_sp.active_emote)

    def test_wave_emote_two_handed_sheath_wave_unsheath_phases(self) -> None:
        """Verify #168 pure 2H wave phase math (`sheath` -> `wave` -> `unsheath`) and `CombatController.unsheath_weapon`."""
        from assets.combat import CombatController
        from core.chat_commands import (
            WAVE_2H_SHEATH_DURATION,
            WAVE_2H_TOTAL_DURATION,
            WAVE_2H_UNSHEATH_DURATION,
            WAVE_DURATION,
            compute_two_handed_wave_state,
        )

        self.assertAlmostEqual(
            WAVE_2H_TOTAL_DURATION,
            WAVE_2H_SHEATH_DURATION + WAVE_DURATION + WAVE_2H_UNSHEATH_DURATION,
            places=5,
        )

        # Phase 1: sheath (0.0 -> 1.0 stow progress, zero wave oscillation)
        ph0, pr0, env0, osc0 = compute_two_handed_wave_state(0.0)
        self.assertEqual(ph0, "sheath")
        self.assertAlmostEqual(pr0, 0.0, places=4)
        self.assertEqual((env0, osc0), (0.0, 0.0))

        ph_sh, pr_sh, env_sh, _ = compute_two_handed_wave_state(WAVE_2H_SHEATH_DURATION * 0.5)
        self.assertEqual(ph_sh, "sheath")
        self.assertAlmostEqual(pr_sh, 0.5, places=3)
        self.assertEqual(env_sh, 0.0)

        # Phase 2: empty-handed wave while 2H weapon is stowed
        ph_wv, _, env_wv, osc_wv = compute_two_handed_wave_state(WAVE_2H_SHEATH_DURATION + WAVE_DURATION * 0.38)
        self.assertEqual(ph_wv, "wave")
        self.assertAlmostEqual(env_wv, 1.0, places=4)
        self.assertNotAlmostEqual(osc_wv, 0.0, places=2)

        # Phase 3: unsheath back to front 2H grip (0.0 -> 1.0 draw progress)
        ph_un, pr_un, env_un, _ = compute_two_handed_wave_state(
            WAVE_2H_SHEATH_DURATION + WAVE_DURATION + WAVE_2H_UNSHEATH_DURATION * 0.5
        )
        self.assertEqual(ph_un, "unsheath")
        self.assertAlmostEqual(pr_un, 0.5, places=3)
        self.assertEqual(env_un, 0.0)

        ph_end, pr_end, _, _ = compute_two_handed_wave_state(WAVE_2H_TOTAL_DURATION)
        self.assertEqual(ph_end, "unsheath")
        self.assertAlmostEqual(pr_end, 1.0, places=4)

        # CombatController sheath / unsheath symmetry (and unarmed guard)
        cc = CombatController()
        self.assertTrue(cc.sheath_weapon())
        self.assertFalse(cc.is_weapon_visibly_drawn)
        self.assertTrue(cc.unsheath_weapon())
        self.assertTrue(cc.is_weapon_visibly_drawn)
        cc.set_equipped_weapon(None)
        self.assertFalse(cc.unsheath_weapon())
        self.assertFalse(cc.is_weapon_visibly_drawn)

    def test_rpg_quest_system_lifecycle_categories_and_repeatability(self) -> None:
        from core.currency import Currency
        from core.emergence import EmergenceManager
        from core.quests import Quest, QuestLog, QuestObjective

        ql = QuestLog()
        cur = Currency(0)

        # 1. Gathering quest: incremental progress (0/2 -> 1/2 -> 2/2) + turn-in removal
        gather_q = Quest(
            quest_id="q_herbs_1",
            template_id="tpl_herbs",
            title="Fresh Wild Herbs",
            description="Bring two fresh herbs to Bramwell.",
            category="gathering",
            term="short",
            source_type="npc",
            source_id="npc_bramwell",
            giver="Bramwell",
            turn_in_label="Innkeeper Bramwell",
            repeatable=True,
            reward_copper=45,
            xp_reward=55,
            objectives=[QuestObjective(text="Gather wild herbs", target=2, kind="gather_herb")],
        )
        self.assertTrue(ql.accept(gather_q))
        self.assertFalse(ql.can_accept(gather_q))
        # Second instance of same repeatable template is blocked while first is active
        gather_q_dup = Quest(
            quest_id="q_herbs_2",
            template_id="tpl_herbs",
            title="Fresh Wild Herbs",
            category="gathering",
            repeatable=True,
            objectives=[QuestObjective(text="Gather wild herbs", target=2, kind="gather_herb")],
        )
        self.assertFalse(ql.accept(gather_q_dup))

        prog, done = ql.record_gather("herb", amount=1)
        self.assertEqual([q.quest_id for q in prog], ["q_herbs_1"])
        self.assertEqual(done, [])
        self.assertEqual(gather_q.objectives[0].progress_label(), "1/2")
        self.assertFalse(gather_q.check_completed())

        prog, done = ql.record_gather("herb", amount=1)
        self.assertEqual([q.quest_id for q in done], ["q_herbs_1"])
        self.assertTrue(gather_q.check_completed())

        ok, _, turned = ql.turn_in("q_herbs_1", currency=cur)
        self.assertTrue(ok)
        self.assertEqual(turned.quest_id, "q_herbs_1")
        self.assertEqual(cur.total_copper, 45)
        self.assertEqual(ql.active(), [])
        # Repeatable quest can now be accepted again after turning in!
        self.assertTrue(ql.accept(gather_q_dup))

        # 2. Non-repeatable long-term dungeon quest + custom condition callback
        dungeon_q = Quest(
            quest_id="q_sun_tomb",
            template_id="tpl_sun_tomb",
            title="Cleanse the Sunken Sun Tomb",
            description="Clear the ancient tomb beneath Red-Rock Mesa.",
            category="dungeon",
            term="long",
            source_type="npc",
            source_id="cleric_aldric",
            giver="Brother Aldric",
            turn_in_label="Brother Aldric",
            repeatable=False,
            xp_reward=250,
            objectives=[QuestObjective(text="Complete Sunken Sun Tomb", target=1, kind="complete_dungeon", target_id="sun_tomb")],
        )
        self.assertTrue(ql.accept(dungeon_q))
        _, done_d = ql.record_progress("complete_dungeon", target_id="sun_tomb")
        self.assertEqual([q.quest_id for q in done_d], ["q_sun_tomb"])
        ok_d, _, _ = ql.turn_in("q_sun_tomb")
        self.assertTrue(ok_d)
        # Non-repeatable quest cannot be accepted again after turn-in
        self.assertFalse(ql.can_accept(dungeon_q))

        custom_flag = {"ready": False}
        cond_q = Quest(
            quest_id="q_custom_cond",
            title="Secret Condition",
            category="exploration",
            condition=lambda _q, _ctx: custom_flag["ready"],
        )
        self.assertTrue(ql.accept(cond_q))
        self.assertFalse(cond_q.check_completed())
        custom_flag["ready"] = True
        self.assertTrue(cond_q.check_completed())

        # 3. Notice Board: accepting hides that quest template from available board until turned in,
        #    and unaccepted postings do NOT progress when gameplay events occur.
        em = EmergenceManager(seed=77)
        ql2 = QuestLog()
        em.ensure_notices(ql2)
        initial_ids = [q.quest_id for q in em.notices]
        # Events before accepting must NOT advance unaccepted board postings
        ql2.record_gather("herb", amount=10)
        ql2.record_gather("fish", amount=10)
        ql2.record_gather("mine", amount=10)
        ql2.record_monster_defeat(amount=10)
        self.assertTrue(all(q.progress == 0 for q in em.notices))
        self.assertEqual([q.quest_id for q in em.notices], initial_ids)

        # Accept 6 distinct notice quests (exceeding 4-row Quest Log viewport) without any duplicate templates
        accepted_templates: set[str] = set()
        for _ in range(6):
            avail = em.available_notices(ql2)
            self.assertTrue(avail)
            for q in avail:
                self.assertNotIn(q.template_id, accepted_templates)
            ok_a, _, qa = em.accept_notice(0, ql2)
            self.assertTrue(ok_a)
            self.assertIsNotNone(qa)
            accepted_templates.add(qa.template_id)
        self.assertEqual(len(ql2.active()), 6)
        # None of the 6 active templates may appear on the available board
        self.assertTrue(all(q.template_id not in accepted_templates for q in em.available_notices(ql2)))

        # 4. Legacy TavernNotice dict migrates cleanly into Quest
        legacy_dict = {
            "notice_id": "notice_hunt_3_5",
            "author": "Maren",
            "title": "Trail Safety Bounty",
            "description": "Defeat 5 aggressive monsters.",
            "kind": "hunt",
            "target_biome": None,
            "goal": 5,
            "progress": 2,
            "reward_copper": 112,
            "claimed": False,
        }
        migrated = Quest.from_dict(legacy_dict)
        self.assertEqual(migrated.quest_id, "notice_hunt_3_5")
        self.assertEqual(migrated.category, "hunting")
        self.assertEqual(migrated.template_id, "notice_hunt")
        self.assertEqual(migrated.progress, 2)
        self.assertEqual(migrated.goal, 5)
        self.assertEqual(migrated.objectives[0].kind, "defeat_monster")


    def test_history_book_auto_refresh_every_20s(self) -> None:
        from ui.history_book_ui import HistoryBookUI

        book = object.__new__(HistoryBookUI)
        book.is_open = True
        book._auto_timer = 0.0
        book._dragging_scroll = False
        book._scroll_offset = 0
        book._wrapped_lines = [("x", (0, 0, 0))] * 40
        book._vis = 18
        book._category = "world"
        book.update = lambda: None  # drag handling is exercised separately
        calls: list[bool] = []
        book.refresh = lambda scroll_to_bottom=False: calls.append(scroll_to_bottom)
        book.tick(19.0)
        self.assertEqual(calls, [])
        book.tick(1.5)
        self.assertEqual(calls, [False])  # scrolled up: keeps place
        book._scroll_offset = 22
        book.tick(20.0)
        self.assertEqual(calls, [False, True])  # at bottom: follows
        book._category = "treasures"  # ranked list: never follows the bottom, keeps the reader's place
        book.tick(20.0)
        self.assertEqual(calls, [False, True, False])
        book.is_open = False
        book.tick(60.0)
        self.assertEqual(len(calls), 3)

    def test_explorer_obstacle_steering_stuck_recovery_and_outdoor_behaviors(self) -> None:
        import math
        from world.overworld_data import WorldData

        # 1. Every explorer's waypoints sit on dry, collider-free ground (no stuck spawn/patrol points)
        sim = MMOSimulator(self.world, seed=42)
        for sp in sim.players:
            for i, (wx, wz) in enumerate(sp.profile.waypoints):
                rx, rz = self.world.resolve_collisions(wx, wz, player_radius=0.35)
                _, in_water = self.world.sample_ground(wx, wz)
                self.assertLessEqual(
                    math.hypot(rx - wx, rz - wz),
                    0.05,
                    f"{sp.profile.handle} wp[{i}] overlaps a collider",
                )
                self.assertFalse(in_water, f"{sp.profile.handle} wp[{i}] is in water")

        # 2. smith_toren and watch_garrick patrol cleanly in Crownwatch without getting stuck on fences/buildings
        for handle in ("smith_toren", "watch_garrick"):
            me = next(p for p in sim.players if p.profile.handle == handle)
            start_pos = (me.x, me.z)
            frozen_frames = 0
            for _ in range(300):  # 15s
                px, pz = me.x, me.z
                sim.update(0.05, me.x + 12.0, me.z + 12.0, "DAY")
                if me.state in ("roam", "gather_walk", "fish_walk", "camp_walk") and math.hypot(me.x - px, me.z - pz) < 0.01:
                    frozen_frames += 1
                else:
                    frozen_frames = 0
                self.assertLess(frozen_frames, 50, f"{handle} got stuck in {me.state} at ({me.x:.1f}, {me.z:.1f})")
            self.assertGreater(math.hypot(me.x - start_pos[0], me.z - start_pos[1]), 0.5)

        # 3. Synthetic newly-added wooden fence directly across a walk path: explorer steers AROUND it cleanly
        isolated_world = WorldData()
        sim_fence = MMOSimulator(isolated_world, seed=17)
        sp = next(p for p in sim_fence.players if p.profile.handle == "smith_toren")
        sp.x, sp.z = 0.0, 10.0
        sp.y, _ = isolated_world.sample_ground(sp.x, sp.z)
        isolated_world.add_box_collider(0.0, 13.5, 1.6, 0.14, 0.0)
        sim_fence._reset_nav_tracking(sp, 0.0, 16.5)
        arrived = False
        for _ in range(240):  # 12s
            res = sim_fence._step_toward(sp, 0.0, 16.5, 3.3, 0.05, 0.65, 100.0, 100.0)
            if res == "arrived":
                arrived = True
                break
        self.assertTrue(arrived, f"Explorer failed to steer around wooden fence (ended at {sp.x:.2f}, {sp.z:.2f})")

        # 4. Completely walled-off unreachable target triggers stuck recovery (never runs in place forever)
        walled_world = WorldData()
        sim_wall = MMOSimulator(walled_world, seed=23)
        sp_w = sim_wall.players[1]
        sp_w.x, sp_w.z = 0.0, 10.0
        sp_w.y, _ = walled_world.sample_ground(sp_w.x, sp_w.z)
        # Box the explorer into a tiny 1.4m pen
        walled_world.add_box_collider(0.0, 10.8, 1.2, 0.14, 0.0)
        walled_world.add_box_collider(0.0, 9.2, 1.2, 0.14, 0.0)
        walled_world.add_box_collider(0.8, 10.0, 0.14, 1.2, 0.0)
        walled_world.add_box_collider(-0.8, 10.0, 0.14, 1.2, 0.0)
        sim_wall._reset_nav_tracking(sp_w, 0.0, 18.0)
        got_stuck = False
        for _ in range(120):  # 6s
            if sim_wall._step_toward(sp_w, 0.0, 18.0, 3.3, 0.05, 0.65, 100.0, 100.0) == "stuck":
                got_stuck = True
                break
        self.assertTrue(got_stuck, "Stuck watchdog should report 'stuck' when boxed in")
        self.assertEqual(sp_w.speed_ratio, 0.0)

        # 5. Anglers walk to their fishing spot ('fish_walk') instead of teleporting when away from shore
        angler = next(p for p in sim.players if p.profile.role == "angler" and p.profile.fishing_spot is not None)
        fx, fz, _ = angler.profile.fishing_spot
        angler.x, angler.z = fx + 4.0, fz
        self.assertTrue(sim._try_start_fish_walk(angler))
        self.assertEqual(angler.state, "fish_walk")
        self.assertGreater(math.hypot(angler.x - fx, angler.z - fz), 3.0)

        # 6. Campfire rest: explorer walks to a nearby campfire ('camp_walk') and sits down ('sit')
        cf_world = clone_world_data()
        cf_sim = MMOSimulator(cf_world, seed=31)
        camper = next(p for p in cf_sim.players if p.profile.handle == "smith_toren")
        camper.x, camper.z = 0.0, 10.0
        camper.y, _ = cf_world.sample_ground(camper.x, camper.z)
        cf_y, _ = cf_world.sample_ground(3.0, 10.0)
        cf_world.register_explorer_campfire(3.0, cf_y, 10.0)
        self.assertTrue(cf_sim._try_start_campfire_rest(camper, "NIGHT"))
        self.assertEqual(camper.state, "camp_walk")
        sat_down = False
        for _ in range(120):
            cf_sim.update(0.05, 10.0, 10.0, "NIGHT")
            if camper.state == "idle" and camper.active_emote == "sit":
                sat_down = True
                break
        self.assertTrue(sat_down, "Explorer should walk to nearby campfire and sit down")


def _discover_test_ids(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _discover_test_ids(item)
        else:
            yield item.id()


class TestCollection(unittest.TestCase):
    """Guard: `unittest discover` must collect each test once (the aggregator modules must not re-add others)."""

    def test_discover_collects_every_test_once(self) -> None:
        import collections

        tests_dir = Path(__file__).resolve().parent
        found = unittest.TestLoader().discover(str(tests_dir), top_level_dir=str(tests_dir.parent))
        twice = [i for i, n in collections.Counter(_discover_test_ids(found)).items() if n > 1]
        self.assertEqual(twice, [])


class TestExplorerRoster(unittest.TestCase):
    def test_roster_matches_rendered_wanderers(self) -> None:
        from assets.npcs.mmo_sim import WANDERER_ROSTER
        from core.explorer_roster import WANDERER_HANDLES, WANDERER_HOMES

        self.assertEqual(set(WANDERER_HANDLES), {p.handle for p in WANDERER_ROSTER})
        self.assertEqual(WANDERER_HOMES, {p.handle: p.home_biome for p in WANDERER_ROSTER})

    def test_sims_derive_from_roster(self) -> None:
        from core.explorer_roster import WANDERER_HANDLES
        from core.living_dungeons import _DELVER_HANDLES
        from core.market import GATHERERS
        from core.virtual_explorers import RESERVED_HANDLES

        self.assertTrue(set(GATHERERS) <= set(WANDERER_HANDLES))
        self.assertTrue(set(_DELVER_HANDLES) <= set(WANDERER_HANDLES))
        self.assertTrue(set(WANDERER_HANDLES) <= RESERVED_HANDLES)

    def test_explorers_are_spread_over_every_biome(self) -> None:
        import collections

        from assets.npcs.mmo_sim import WANDERER_ROSTER
        from world.overworld_data import BIOME_IDS, dominant_biome

        homes = collections.Counter(p.home_biome for p in WANDERER_ROSTER)
        self.assertEqual({b for b in BIOME_IDS if not 2 <= homes[b] <= 4}, set())
        for p in WANDERER_ROSTER:
            if p.handle == "scribe_elara":  # strolls the Faire's western edge, where the Dark Forest begins
                continue
            for wp in p.waypoints:
                self.assertEqual(dominant_biome(*wp), p.home_biome, f"{p.handle} patrols outside home at {wp}")

    def test_every_explorer_has_gear_a_trade_and_a_fort_to_defend(self) -> None:
        from assets.npcs.explorer_gear import EXPLORER_LOADOUTS, build_explorer_gear
        from core.explorer_roster import WANDERER_HANDLES
        from core.frontier_outposts import _BIOME_WANDERERS
        from core.market import CRAFTERS, GATHERERS

        self.assertEqual(set(EXPLORER_LOADOUTS), set(WANDERER_HANDLES))
        working = set(GATHERERS) | {c.actor for c in CRAFTERS} | {"scribe_elara"}  # the scribe keeps the library
        self.assertEqual(set(WANDERER_HANDLES) - working, set())
        defenders = {h for squad in _BIOME_WANDERERS.values() for h in squad}
        self.assertTrue(defenders <= set(WANDERER_HANDLES))
        self.assertEqual(set(WANDERER_HANDLES) - defenders, {"baker_marta"})  # the baker only fills in
        for h in WANDERER_HANDLES:
            self.assertIsNotNone(build_explorer_gear(h), h)

    def test_bow_carriers_defend_forts_at_range(self) -> None:
        from types import SimpleNamespace

        from assets.npcs.explorer_gear import build_explorer_gear
        from core.frontier_skirmish import classify_explorer_role

        for h, role in (("dusty_marisol", "ranger"), ("thornwood_maeve", "ranger"), ("prairie_wren", "ranger"),
                        ("mesa_milo", "rogue"), ("frost_pip", "caster"), ("summit_kofi", "fighter")):
            self.assertEqual(classify_explorer_role(SimpleNamespace(gear=build_explorer_gear(h)))[0], role, h)

    def test_explorers_walk_their_patrols_without_getting_stuck(self) -> None:
        import math

        from world.overworld_data import WorldData

        sim = MMOSimulator(WorldData(), seed=11)
        everyone = list(sim.players)
        for handle in ("fen_fiona", "copper_dagna", "glimmer_odette", "dusty_marisol", "ember_idris",
                       "ashen_tobias", "summit_kofi", "thornwood_maeve", "canyon_yara"):
            sp = next(p for p in everyone if p.profile.handle == handle)
            sim.players = [sp]
            for i, (wx, wz) in enumerate(sp.profile.waypoints):
                sp.x, sp.z = sp.profile.waypoints[i - 1]
                sp.y, _ = sim.world.sample_ground(sp.x, sp.z)
                sim._reset_nav_tracking(sp, wx, wz)
                result = ""
                for _ in range(500):
                    result = sim._step_toward(sp, wx, wz, 3.3, 0.05, 0.65, sp.x + 20.0, sp.z)
                    sp.y, _ = sim.world.sample_ground(sp.x, sp.z)
                    if result in ("arrived", "stuck"):
                        break
                self.assertEqual(result, "arrived", f"{handle} leg {i} ended at ({sp.x:.1f}, {sp.z:.1f})")
                self.assertLess(math.hypot(sp.x - wx, sp.z - wz), 1.0)

    def test_anglers_cast_from_their_fishing_spots(self) -> None:
        sim = MMOSimulator(self._world(), seed=3)
        for sp in sim.players:
            if sp.profile.role == "angler":
                sp.x, sp.z, sp.facing_deg = sp.profile.fishing_spot
                self.assertTrue(sim._start_fishing(sp), sp.profile.handle)

    @staticmethod
    def _world():
        from world.overworld_data import WorldData

        return WorldData()


class TestAccumPersistence(unittest.TestCase):
    def test_cadence_timers_survive_save_load(self) -> None:
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=5)
        em._pulse_hours_accum = 7.25
        em._arc_hours_accum = 3.5
        em2 = EmergenceManager(seed=5)
        em2.load_dict(em.to_dict())
        self.assertAlmostEqual(em2._pulse_hours_accum, 7.25)
        self.assertAlmostEqual(em2._arc_hours_accum, 3.5)


class TestSavedCalendar(unittest.TestCase):
    def test_date_carries_over_but_the_chronicle_does_not(self) -> None:
        import json
        from core.history import WorldHistory

        history = WorldHistory()
        history.advance_hours(24.0 * 180 + 3.0)
        history.record("A thing happened.", "inn")
        profile = PlayerProfile()
        profile.world_history = history.to_dict()
        saved = PlayerProfile.from_dict(json.loads(json.dumps(profile.to_dict()))).world_history
        restored = WorldHistory()
        self.assertTrue(restored.load_dict(saved))
        self.assertEqual(restored.calendar, history.calendar)
        self.assertEqual((restored.calendar.year, restored.calendar.season), (1, "winter"))
        self.assertEqual(set(saved), {"calendar"})
        self.assertNotIn("A thing happened.", [e.text for e in restored.entries])
        self.assertEqual([e.day for e in restored.entries], [history.calendar.day])

    def test_old_and_malformed_saves_keep_the_fresh_date(self) -> None:
        from core.history import WorldHistory

        profile = PlayerProfile.from_dict({"version": 1})
        for data in (profile.world_history, None, {"calendar": [1, 2]}, {"calendar": ["x", 0, 0]}):
            history = WorldHistory()
            self.assertFalse(history.load_dict(data))
            self.assertEqual(history.calendar.day, 0)


class TestMajorEntries(unittest.TestCase):
    def test_major_entries_outlast_routine_lines(self) -> None:
        from core.history import MAX_HISTORY_ENTRIES, WorldHistory

        history = WorldHistory()
        history.record("The boss fell.", importance=5)
        for i in range(MAX_HISTORY_ENTRIES + 50):
            history.advance_hours(0.1)
            history.record(f"Routine {i}.", "travel")
        self.assertIn("The boss fell.", [e.text for e in history.filtered("all")])


class TestCaravansAndSupplyRuns(unittest.TestCase):
    def test_supply_run_gathers_items_and_collects(self) -> None:
        from core.caravans import SUPPLY_RUN_FEE, SUPPLY_RUN_HOURS
        from core.currency import Currency
        from core.emergence import EmergenceManager
        from core.inventory import Inventory

        em = EmergenceManager(seed=404)
        inv = Inventory()
        cur = Currency(1000)
        ok, msg = em.caravans.dispatch_supply_run(cur, ecology=em.ecology, has_escort=True)
        self.assertTrue(ok, msg)
        self.assertEqual(cur.total_copper, 1000 - SUPPLY_RUN_FEE)
        notices = em.caravans.tick_hours(SUPPLY_RUN_HOURS, ecology=em.ecology)
        self.assertEqual(len(notices), 1)
        self.assertEqual(em.caravans.supply_run.status, "ready")
        before_slots = inv.used_slots
        ok_c, msg_c = em.caravans.collect("supply", inv, cur)
        self.assertTrue(ok_c, msg_c)
        self.assertGreater(inv.used_slots, before_slots)
        self.assertEqual(em.caravans.completed_runs, 1)

    def test_trade_caravan_pays_copper_and_persists(self) -> None:
        from core.caravans import CARAVAN_HOURS, CARAVAN_STAKE
        from core.currency import Currency
        from core.emergence import EmergenceManager
        from core.inventory import Inventory

        em = EmergenceManager(seed=505)
        inv = Inventory()
        cur = Currency(1000)
        ok, msg = em.caravans.dispatch_caravan(cur, market=em.market, has_escort=True)
        self.assertTrue(ok, msg)
        self.assertEqual(cur.total_copper, 1000 - CARAVAN_STAKE)
        blob = em.to_dict()
        em2 = EmergenceManager(seed=505)
        em2.load_dict(blob)
        self.assertIsNotNone(em2.caravans.caravan)
        notices = em2.caravans.tick_hours(
            CARAVAN_HOURS,
            market=em2.market,
            ecology=em2.ecology,
            weather_fronts=em2.weather_fronts,
        )
        self.assertEqual(len(notices), 1)
        before_c = cur.total_copper
        ok_c, msg_c = em2.caravans.collect("caravan", inv, cur)
        self.assertTrue(ok_c, msg_c)
        self.assertGreater(cur.total_copper, before_c)
        self.assertEqual(em2.caravans.completed_caravans, 1)


class TestOvernightAuditFixes(unittest.TestCase):
    """Lock in fixes for INV-01..INV-08 and scene teardown helpers."""

    def test_notice_seq_and_empty_notices_round_trip(self) -> None:
        import json
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=101)
        qlog = PlayerProfile().quest_log
        for _ in range(5):
            avail = em.available_notices(qlog)
            if avail:
                em.accept_notice(0, qlog)
        seq_before = em._notice_seq
        self.assertGreater(seq_before, 3)

        em_reloaded = EmergenceManager(seed=101)
        em_reloaded.load_dict(em.to_dict())
        self.assertGreaterEqual(em_reloaded._notice_seq, seq_before)

        prof = PlayerProfile()
        for _ in range(4):
            avail = prof.emergence.available_notices(prof.quest_log)
            if avail:
                prof.emergence.accept_notice(0, prof.quest_log)
        active_ids = {q.quest_id for q in prof.quest_log.active()}
        prof2 = PlayerProfile.from_dict(json.loads(json.dumps(prof.to_dict())))
        board_ids = {n.quest_id for n in prof2.emergence.notices}
        self.assertTrue(active_ids.isdisjoint(board_ids))

    def test_blood_moon_dusk_countdown_preserved_across_afternoon_save(self) -> None:
        from core.blood_moon import BloodMoonSim

        bm = BloodMoonSim(rng=random.Random(77))
        bm.update(17.5, 0.25)
        nights_before = bm.nights_until
        bm2 = BloodMoonSim(rng=random.Random(77))
        bm2.load_dict(bm.to_dict())
        bm2.update(18.5, 1.0)
        self.assertTrue(bm2.nights_until < nights_before or bm2.active)

    def test_virtual_explorer_delve_away_hours_and_bonus_deeds_persist(self) -> None:
        from core.emergence import EmergenceManager

        em1 = EmergenceManager(seed=303)
        ex0 = em1.virtual_explorers.explorers[0]
        ex0.away_hours = 7.5
        ex0.bonus_deeds = 12.25
        em2 = EmergenceManager(seed=303)
        em2.virtual_explorers.load_dict(em1.virtual_explorers.to_dict())
        ex0_after = em2.virtual_explorers.explorers[0]
        self.assertAlmostEqual(ex0_after.away_hours, 7.5, places=1)
        self.assertAlmostEqual(ex0_after.bonus_deeds, 12.25, places=2)

    def test_inventory_paper_doll_flag_and_used_slots_round_trip(self) -> None:
        import json
        from assets.items import make_inventory_item

        prof = PlayerProfile()
        prof.level = 50
        prof.inventory.set_paper_doll(True)
        sw = make_inventory_item("longsword", 1)
        idx = prof.inventory.add_item(sw)
        self.assertIsNotNone(idx)
        prof.inventory.equip_slot(idx)
        for _ in range(25):
            prof.inventory.add_item(make_inventory_item("falchion", 1))
        self.assertGreater(prof.inventory.capacity, 25)
        self.assertEqual(prof.inventory.used_slots, 25)
        reloaded = PlayerProfile.from_dict(json.loads(json.dumps(prof.to_dict())))
        self.assertTrue(reloaded.inventory.active_bag.paper_doll)
        self.assertEqual(reloaded.inventory.used_slots, 25)

    def test_inn_stations_refine_and_age_when_stash_is_full(self) -> None:
        from assets.items import make_inventory_item
        from assets.items.cooking_items import add_ingredient_to_inventory
        from assets.professions.herbalism import HERB_CATALOG

        prof = PlayerProfile()
        for _ in range(23):
            prof.inn_stash.add_item(make_inventory_item("longsword", 1))
        prof.inn_stash.add_item(make_inventory_item("pot_minor_healing_d", 1))
        add_ingredient_to_inventory(prof.inn_stash, HERB_CATALOG[0].id, 2)
        self.assertEqual(prof.inn_stash.used_slots, 25)
        prof.emergence.inn_stations.unlocked.add("aging_cask")
        msg = prof.emergence.inn_stations._age_potion(prof.inn_stash)
        self.assertIsNotNone(msg)
        self.assertTrue(
            any(it is not None and it.item_id == "pot_minor_healing_t" for it in prof.inn_stash.active_bag.slots)
        )

    def test_auction_house_claims_compaction_preserves_wealth_and_bounds_size(self) -> None:
        from assets.items import make_inventory_item
        from core.emergence import EmergenceManager

        ah = EmergenceManager(seed=55).item_market.auction
        expected_min_copper = 0
        for i in range(200):
            ah._claim_copper(25, f"Refund #{i}")
            expected_min_copper += 25
            sw = make_inventory_item("short_sword", 1)
            ah._claim_item(sw.to_dict(), f"Expired #{i}")
        self.assertLessEqual(len(ah.claims), ah.CLAIM_KEEP)
        collected_items: list[object] = []
        copper_out, names = ah.collect(lambda it: (collected_items.append(it) or True))
        self.assertGreater(copper_out, expected_min_copper)
        self.assertEqual(len(names), ah.CLAIM_KEEP - 1)
        self.assertEqual(len(ah.claims), 0)

    def test_quest_log_completed_ids_bounded_in_memory(self) -> None:
        from core.quests import Quest, QuestObjective

        ql = PlayerProfile().quest_log
        for i in range(310):
            q = Quest(
                quest_id=f"q_cap_{i}",
                title="Cap Test",
                template_id="tpl_cap",
                objectives=[QuestObjective(text="Done", current=1, target=1, kind="deliver_message")],
                reward_copper=5,
            )
            ql.accept(q)
            ql.turn_in(q.quest_id)
        self.assertLessEqual(len(ql.completed_ids), 200)

    def test_snake_spider_venom_reagent_drop_reachable(self) -> None:
        cc = CombatController(reaction_rules=())
        snake = spawn_monster("snake", "s1", 0.0, 0.0, seed=1)
        drops = cc.spawn_monster_item_drop(snake, force_drop=True)
        self.assertEqual([d.item.item_id for d in drops], ["rg_spider_venom"])

    def test_balance_finesse_dex_scaling_2h_cadence_and_physical_armor_mitigation(self) -> None:
        from assets.items import make_inventory_item
        from assets.weapons.base import InventorySwordWeapon, weapon_from_inventory_item
        from core.inventory import Inventory
        from core.stats import compute_character_stats

        inv = Inventory()
        inv.set_paper_doll(True)
        dag = make_inventory_item("eclipse_fang_daggers", rng=random.Random(9))
        idx = inv.add_item(dag)
        inv.active_bag.slots[idx].equipped = True
        plate = make_inventory_item("aegis_plate_of_eternal_vigil", rng=random.Random(9))
        p_idx = inv.add_item(plate)
        inv.active_bag.slots[p_idx].equipped = True

        st = compute_character_stats(inventory=inv, allocated_stats={"strength": 0, "dexterity": 75, "magic": 0, "vitality": 20})
        wpn = weapon_from_inventory_item(dag)
        self.assertTrue(wpn.is_finesse)
        self.assertTrue(wpn.dual_wield)
        self.assertGreater(st.finesse_damage_bonus, st.melee_damage_bonus)
        self.assertGreater(st.glancing_dodge_reduction(30), 5)
        self.assertGreater(st.armor_rating, 20)
        self.assertGreater(st.physical_armor_mitigation(28), 3)
        self.assertAlmostEqual(InventorySwordWeapon.TWO_HANDED_SWORD_COOLDOWN_MULT, 1.10, places=2)

    def test_congregation_chant_recharge_window_and_direct_bolt_buffs(self) -> None:
        from assets.magic import SPELL_CATALOG

        cg = spawn_monster("congregation", "cg_rch", 0.0, 0.0, seed=4)
        ally = spawn_monster("embalmed", "emb_rch", 3.0, 0.0, seed=4)
        ally.engaged = True
        first = cg.try_cast_archmage_war_chant(0.05, [cg, ally])
        self.assertEqual(len(first), 1)
        self.assertAlmostEqual(cg.chant_recharge_timer, cg.CHANT_RECHARGE_SECONDS, places=2)
        self.assertEqual(cg.try_cast_archmage_war_chant(0.05, [cg, ally]), [])

        self.assertGreaterEqual(SPELL_CATALOG["adept_magic_bolt"].min_damage, 4)
        self.assertGreaterEqual(SPELL_CATALOG["adept_bolt"].min_damage, 4)
        self.assertGreaterEqual(SPELL_CATALOG["adept_holy_bolt"].min_damage, 5)
        self.assertGreaterEqual(SPELL_CATALOG["archmage_nova"].min_damage, 6)
        self.assertGreaterEqual(SPELL_CATALOG["archmage_nova"].max_damage, 9)

    def test_endgame_l30_to_l80_sacred_and_renowned_itemization_and_overheal_ward(self) -> None:
        from assets.items import ITEM_CATALOG, ItemRarity, make_inventory_item
        from assets.professions.alchemy import MONSTER_REAGENT_DROPS, POTION_BY_ID, apply_restorative_heal, potion_heal
        from core.inventory import equip_slot_key
        from core.item_requirements import get_item_requirements
        from core.player_effects import PlayerEffectManager

        sacred_slots = set()
        high_level_items = 0
        for iid, it in ITEM_CATALOG.items():
            inst = make_inventory_item(iid, rng=random.Random(17))
            req = get_item_requirements(inst)
            if req.level >= 30:
                high_level_items += 1
            if it.rarity == ItemRarity.SACRED:
                sk = equip_slot_key(inst)
                if sk:
                    sacred_slots.add(sk)
        self.assertGreaterEqual(high_level_items, 35)
        self.assertEqual(
            sacred_slots,
            {
                "weapon",
                "offhand",
                "armor:head",
                "armor:chest",
                "armor:legs",
                "armor:hands",
                "armor:feet",
                "trinket:necklace",
                "trinket:charm",
            },
        )

        fx = PlayerEffectManager()
        g_heal = potion_heal(POTION_BY_ID["pot_greater_healing"], 3, True)
        new_hp, gained, ward_hp = apply_restorative_heal(
            90, 120, g_heal, tier=3, quintessence=True, potion_name="Greater Healing", player_effects=fx
        )
        self.assertEqual((new_hp, gained), (120, 30))
        self.assertGreater(ward_hp, 0)
        rem_dmg, ward_lbl = fx.mitigate_damage(15, "physical")
        self.assertLess(rem_dmg, 15)
        self.assertIn("Ward", ward_lbl)

        for sp in ("mushroom", "embalmed", "gravestepper"):
            self.assertEqual(MONSTER_REAGENT_DROPS[sp][0], "rg_spider_venom")


class TestEntityUpdatePass(unittest.TestCase):
    def test_only_live_entities_with_something_to_run_are_updated(self) -> None:
        from types import SimpleNamespace

        from core.entity_updates import run_entity_updates

        ran: list[str] = []
        walked: list[str] = []

        def entity(name, *, enabled=True, ignore=False, hidden_parent=False, update=True, scripts=()):
            def has_disabled_ancestor():
                walked.append(name)
                return hidden_parent

            e = SimpleNamespace(enabled=enabled, ignore=ignore, ignore_paused=False, scripts=list(scripts),
                                has_disabled_ancestor=has_disabled_ancestor)
            if update:
                e.update = lambda: ran.append(name)
            return e

        script = SimpleNamespace(enabled=True, update=lambda: ran.append("script"))
        entities = [
            entity("live"), entity("off", enabled=False), entity("ignored", ignore=True),
            entity("hidden", hidden_parent=True), entity("static", update=False),
            entity("scripted", update=False, scripts=[script]),
        ]
        run_entity_updates(entities, paused=False)
        self.assertEqual(ran, ["live", "script"])
        self.assertNotIn("static", walked)  # the parent walk is the cost being avoided

        ran.clear()
        run_entity_updates(entities, paused=True)
        self.assertEqual(ran, [])


if __name__ == "__main__":
    unittest.main()
