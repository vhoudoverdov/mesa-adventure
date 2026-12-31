"""Offscreen smoke test: Works tabs, building sites, the visible crew, and a supply wagon ambush in the real game.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_fort_works_smoke.py
"""
from __future__ import annotations

import math
import unittest
from unittest import mock


class TestFortWorksSmoke(unittest.TestCase):
    def test_works_crew_and_wagons_in_the_real_game(self) -> None:
        from core.fort_works import RaiderWorks
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, OUTPOST_SITES
        from core.supply_wagons import MARKET_ID
        from core.wagon_routes import wagon_xz
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        fo = game.profile.emergence.frontier_outposts
        site = OUTPOST_SITE_BY_ID["dwarven_approach"]
        sid = site.site_id
        saved = {s.site_id: fo.states[s.site_id].to_dict() for s in OUTPOST_SITES}
        try:
            st = fo.states[sid]
            st.stage, st.tier, st.skirmish, st.control = "thriving_post", 5, None, 70.0
            hold = fo.holdings.add_charter(sid, st.occupation_serial)
            hold.treasury = 90_000
            for unit in ("woodcutter", "miner", "herbalist"):
                self.assertTrue(fo.hire_worker(sid, unit)[0])

            # The window: queue, cancel, the crew's orders, and Demolish asks twice
            game._open_fort_command(sid)
            ui = game.fort_command_ui
            ui._tabs["works"]._clicked()
            self.assertEqual(ui._card_units[:2], ["storehouse", "cottages"])
            bar = game.spell_bar_ui                               # the action bar stays behind the window
            top = max(n.getBinDrawOrder() for n in bar.root.findAllMatches("**") if n.hasBin())
            self.assertLess(top, min(n.getBinDrawOrder() for n in ui.root.findAllMatches("**") if n.hasBin()))
            self.assertLess(top, 40)                              # where the lowest window starts
            chat = max(n.getBinDrawOrder() for n in game.mmo_vis.chat_root.findAllMatches("**") if n.hasBin())
            self.assertLess(chat, min(n.getBinDrawOrder() for n in bar.root.findAllMatches("**") if n.hasBin()))
            with mock.patch.object(ui, "is_pointer_over", return_value=True):
                self.assertFalse(bar.press(float(bar.root.x), float(bar.root.y)))
            ui._cards[0]["hire"]._clicked()
            self.assertEqual(hold.queue, ["storehouse"])
            self.assertEqual(ui._cards[0]["count"].text, "0%")
            ui._cards[0]["dismiss"]._clicked()
            self.assertEqual(hold.queue, [])
            for kind in ("split", "foreman", "line"):
                ui._orders[kind]._clicked()
            self.assertEqual((hold.split, hold.foreman, hold.line), (75, False, MARKET_ID))
            hold.works = ["storehouse", "market"]
            hold.assign_plots()
            game._refresh_fort_command()
            ui._cards[0]["dismiss"]._clicked()
            self.assertIn("storehouse", hold.works)
            ui._cards[0]["dismiss"]._clicked()
            self.assertEqual(hold.works, ["market"])
            ui._tabs["great"]._clicked()
            self.assertEqual(ui._card_units, ["beacon", "royal_road", "war_college"] + [""] * 5)
            ui._cards[0]["hire"]._clicked()
            self.assertEqual(hold.project, "beacon")
            self.assertFalse(ui._orders["split"].visible)
            ui._tabs["garrison"]._clicked()
            self.assertEqual(ui._cards[0]["hire"].txt.text, "Hire")
            ui.handle_input("escape")

            # The crew walks its rounds while the player stands by, and goes in at night
            px, pz = site.x, site.z - 16.0
            game._sync_frontier_outposts()
            seen: set[str] = set()
            crew = game._fort_crew
            start: dict[str, tuple[float, float]] = {}
            for _ in range(int(150 / 0.05)):
                crew.update(0.05, fo, px, pz, 12.0)
                for sp in game.mmo.crew:
                    seen.add(crew._jobs[id(sp)]["leg"])
                    x0, z0 = start.setdefault(sp.profile.handle, (sp.x, sp.z))
                    self.assertLess(math.dist((sp.x, sp.z), (site.x, site.z)), 22.0)
            self.assertEqual(len(game.mmo.crew), 3)
            self.assertLessEqual({"out", "gather", "back", "build"}, seen)
            game.mmo_vis._stream_wanderer_visuals(px, pz, force=True)
            self.assertTrue({id(sp) for sp in game.mmo.crew} <= set(game.mmo_vis._wanderer_by_id))
            self.assertEqual(game.mmo.troops, [])
            crew_vis = [game.mmo_vis._wanderer_by_id[id(sp)] for sp in game.mmo.crew]
            hand = crew_vis[0]                                    # one tool at a time, and none is left behind
            for tool in ("hammer", "hatchet", ""):
                hand._show_work_tool(tool)
                self.assertEqual([t for t, root in hand._tool_roots.items() if root.enabled], [tool] if tool else [])
            for vis in crew_vis:                                  # nameless, even right in front of the camera
                with mock.patch("assets.npcs.mmo_visuals.camera") as cam:
                    cam.world_position = vis.root.world_position
                    vis.update(0.0, 0.0, show_ui=True)
                self.assertTrue(vis.root.enabled)
                self.assertFalse(vis.name_text.enabled or vis.name_bg.enabled)
            for _ in range(int(60 / 0.05)):
                crew.update(0.05, fo, px, pz, 22.0)
            self.assertEqual(game.mmo.crew, [])
            game.mmo_vis._stream_wanderer_visuals(px, pz, force=True)      # and no frozen body stays in the yard
            self.assertFalse(set(crew_vis) & set(game.mmo_vis._wanderer_by_id.values()))
            self.assertFalse(set(crew_vis) & set(game.mmo_vis.wanderers))

            # A wagon is stopped beside the player: raiders appear, and beating them frees it
            w = fo.wagons.dispatch(sid, MARKET_ID, {"wood": 4.0, "ore": 4.0}, risk=0.0, escort=0, seed=1)
            w.hours_done, w.ambush_left = 1.0, 3.0
            x, z, _f = wagon_xz(game.world_data, w)
            game.player.x, game.player.z = x + 6.0, z
            game._update_supply_wagons()
            raiders = [m for m in game.world_data.monsters if m.id.startswith(f"outpost~wg~{w.serial}~")]
            self.assertEqual(len(raiders), 3)
            self.assertIn(w.serial, fo.wagons_held)
            self.assertEqual(len(game._wagon_vis._live), 1)
            game._update_frontier_outposts(0.02)
            self.assertTrue(all(m in game.world_data.monsters for m in raiders))
            for m in raiders:
                m.hp = 0
            game._update_supply_wagons()
            self.assertFalse(w.ambushed)
            game._update_supply_wagons()
            fo.wagons.wagons.clear()
            game._update_supply_wagons()
            self.assertEqual(game._wagon_vis._live, {})

            # A raider building site draws, scouts and wrecks
            camp = fo.states["cove_waypost"]
            camp.stage, camp.tier, camp.skirmish, camp.sabotaged = "raider_camp", 4, None, True
            camp.raider_works = RaiderWorks(camp.occupation_serial, built=["drums"], project="siege_yard", hours_left=30.0)
            game._sync_frontier_outposts()
            game._handle_frontier_outpost_prop("cove_waypost")
            self.assertIn("Siege Yard", fo.raider_report("cove_waypost"))
            self.assertTrue(fo.wreck_works("cove_waypost")[0])
            game._sync_frontier_outposts()
        finally:
            fo.holdings.forts.pop(sid, None)
            fo.wagons.wagons.clear()
            game._fort_crew.clear()
            for key, data in saved.items():
                fo.states[key] = type(fo.states[key]).from_dict(OUTPOST_SITE_BY_ID[key], data)
            game._sync_frontier_outposts()


if __name__ == "__main__":
    unittest.main()
