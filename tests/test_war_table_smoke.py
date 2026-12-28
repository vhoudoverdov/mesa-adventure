"""Offscreen smoke test: open the War Table from Fort Command, play a turn, auto-play to the end, and leave.

    python -m unittest -q -b tests/test_war_table_smoke.py
"""
from __future__ import annotations

import unittest


class TestWarTableSmoke(unittest.TestCase):
    def test_practice_battle_in_the_real_game(self) -> None:
        from core.frontier_outposts_site import FRIENDLY_OUTPOST_STAGES, OUTPOST_SITES
        from core.war_table import GARRISON
        from tests.test_smoke import get_shared_offscreen_game, stub_offscreen_mouse

        _app, game = get_shared_offscreen_game()
        with stub_offscreen_mouse():
            fo = game.profile.emergence.frontier_outposts
            site = next(s for s in OUTPOST_SITES if fo.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES)
            fo.states[site.site_id].skirmish = None
            before = fo.to_dict()
            purse = game.profile.currency.total_copper
            ui = game.war_table_ui

            game._handle_frontier_outpost_prop(site.site_id)
            game._on_fort_action("war_table", "")
            self.assertTrue(ui.is_open)
            self.assertFalse(game.fort_command_ui.is_open)
            self.assertTrue(game.modals.blocks_movement())
            self.assertTrue(ui.busy)                    # briefing first
            ui.start("drill")
            b = ui.battle
            self.assertFalse(ui.busy)

            # Select, move, undo, turn, then hold: the raiders answer on their own
            u = max(b.ready(), key=lambda r: len(b.reachable(r)))
            ui.click_cell(u.cell)
            self.assertEqual(ui.selected, u.uid)
            start = u.cell
            goal = next(c for c, p in b.reachable(u).items() if p)
            ui.click_cell(goal)
            self.assertEqual(u.cell, goal)
            self._settle(ui)
            game._input_windows("z")
            self.assertEqual(u.cell, start)
            self._settle(ui)
            game._input_windows("e")
            self.assertEqual(u.facing, 1)
            game._input_windows("h")
            self.assertTrue(u.acted)
            for _ in range(400):
                ui.update(0.05)
                if not ui.busy:
                    break
            self.assertEqual(b.side, GARRISON)

            game._input_windows("a")
            for _ in range(12_000):
                ui.update(0.05)
                if b.finished and ui._over.enabled:
                    break
            self.assertTrue(b.finished)
            self.assertIn(ui._o_title.text, ("Victory!", "The Fort Has Fallen"))
            ui.start("siege")                           # rematch
            self.assertIsNot(ui.battle, b)
            game.update()

            game._input_windows("escape")
            self.assertFalse(ui.is_open)
            self.assertTrue(game.fort_command_ui.is_open)
            game.fort_command_ui.handle_input("escape")
            self.assertEqual(game.profile.currency.total_copper, purse)
            self.assertEqual(fo.to_dict()["gar"], before["gar"])

    def test_real_raid_in_the_real_game(self) -> None:
        from core.frontier_outposts import ActiveSkirmish
        from core.frontier_outposts_site import OUTPOST_SITES, charter_world_pos
        from unittest.mock import patch

        from core.interactions import resolve_contextual_interaction
        from core.war_table import GARRISON, RAIDERS, WarTableBattle
        from tests.test_smoke import get_shared_offscreen_game, stub_offscreen_mouse

        _app, game = get_shared_offscreen_game()
        with stub_offscreen_mouse():
            fo, ui = game.profile.emergence.frontier_outposts, game.war_table_ui
            site, other = OUTPOST_SITES[0], OUTPOST_SITES[1]
            sid = site.site_id
            old_pos, old_zone = (game.player.x, game.player.z), game.current_zone
            try:
                for s in (site, other):
                    st = fo.states[s.site_id]
                    st.stage, st.tier, st.skirmish, st.control = "waystation", 3, None, 60.0
                    fo.holdings.add_charter(s.site_id, st.occupation_serial).treasury = 3_000
                h = fo.holdings.get(sid)
                h.troops = {"militia": 2, "crossbowman": 2}
                h.set_strengths("militia", [10, 5])

                def _raid(serial: int) -> None:
                    fo.states[sid].skirmish = ActiveSkirmish("raid_assault", ("cactus_jack", "mesa_milo"), serial=serial)

                # The alert shows once, not for a raid already decided, and the map brings the Warden to the gate
                _raid(900)
                for undecided in (True, False):
                    fo.holdings.pop_events()
                    fo.holdings.raid_alert(sid, site.name, 3.5)
                    if not undecided:
                        fo.states[sid].skirmish = None
                    game.set_toast("quiet")
                    game._update_holdings_events(2.0)
                    self.assertEqual("attacking" in game.banner_text.text, undecided)
                _raid(900)
                with patch.object(game, "fast_travel_blocked_reason", return_value=None):
                    game.travel_to_outpost(sid)
                ix = resolve_contextual_interaction(
                    zone="overworld", px=game.player.x, py=game.player.y, pz=game.player.z, facing_deg=0.0,
                    world_data=game.world_data, frontier_outposts=fo)
                self.assertIn("Take Command", ix.label)

                # The 3D fight starts, waits while the briefing is up, and resumes when the player declines
                game.current_zone = "overworld"
                game.player.x, game.player.z = charter_world_pos(site)
                _raid(901)
                game._update_frontier_outposts(0.05)
                sess = game._outpost_skirmishes[sid]
                worn = [c for c in sess.combatants if c.unit_id == "militia"]
                self.assertAlmostEqual(worn[1].hp / worn[1].max_hp, 0.5, delta=0.02)
                sess.raiders[0].hp = 1
                game._handle_frontier_outpost_prop(sid)
                self.assertEqual(ui._raid_state, "briefing")
                clock = sess.elapsed
                game._update_frontier_outposts(0.05)
                self.assertEqual(sess.elapsed, clock)
                game._input_windows("escape")
                self.assertFalse(ui.is_open)
                self.assertFalse(game.fort_command_ui.is_open)
                game._update_frontier_outposts(0.05)
                self.assertGreater(sess.elapsed, clock)

                # Take command: the 3D fight ends for good, and leaving hands the battle to the captains
                game._handle_frontier_outpost_prop(sid)
                ui.begin_raid()
                self.assertNotIn(sid, game._outpost_skirmishes)
                self.assertIs(fo.states[sid].skirmish.battle, ui.battle)
                game._update_frontier_outposts(0.05)
                self.assertNotIn(sid, game._outpost_skirmishes)
                b = ui.battle
                game._input_windows("escape")
                self.assertTrue(ui.is_open)                 # asks first
                b.units[-1].strength = 1
                b._end(GARRISON, "The raiders broke and ran.")
                deeds = game.profile.emergence.guilds.player_deeds
                self._until_result(ui)
                self.assertEqual(ui._o_title.text, "Victory!")
                self.assertIsNone(fo.states[sid].skirmish)
                self.assertTrue(fo.holdings.is_chartered(sid))
                self.assertGreater(game.profile.emergence.guilds.player_deeds, deeds)
                game._input_windows("escape")
                self.assertFalse(ui.is_open)

                # A zone change mid-battle still settles it
                _raid(902)
                game._handle_frontier_outpost_prop(sid)
                ui.begin_raid()
                ui.battle._end(GARRISON, "test")
                game.modals.close_zone_modals()
                self.assertFalse(ui.is_open)
                self.assertIsNone(fo.states[sid].skirmish)

                # A saved battle found after loading is finished without the window
                _raid(903)
                saved = fo.raid_battle(sid)
                saved._end(GARRISON, "test")
                fo.states[sid].skirmish.battle = WarTableBattle.from_dict(saved.to_dict())
                game._update_frontier_outposts(0.05)
                self.assertIsNone(fo.states[sid].skirmish)

                # Retreat: two presses, the survivors reach the other fort
                _raid(904)
                game._handle_frontier_outpost_prop(sid)
                ui.begin_raid()
                count = h.total_troops
                game._input_windows("r")
                self.assertFalse(ui.battle.finished)
                game._input_windows("r")
                self.assertEqual(ui.battle.winner, RAIDERS)
                self._until_result(ui)
                self.assertEqual(ui._o_title.text, "The Fort Has Fallen")
                self.assertFalse(fo.holdings.is_chartered(sid))
                self.assertEqual(fo.holdings.get(other.site_id).total_troops, count)
                game._input_windows("escape")
                game.update()
            finally:
                ui.close()
                fo.holdings.forts.clear()
                game.player.x, game.player.z = old_pos
                game.current_zone = old_zone

    @staticmethod
    def _until_result(ui) -> None:
        for _ in range(400):
            ui.update(0.05)
            if ui._over.enabled:
                return

    @staticmethod
    def _settle(ui) -> None:
        for _ in range(200):
            if not ui._anim:
                return
            ui.update(0.05)


if __name__ == "__main__":
    unittest.main()
