"""Offscreen smoke test: the army musters, lands, holds Wyrmwatch and loses it again in the real game.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_crown_invasion_smoke.py
Set HOST_WAR_SHOTS to a folder to save pictures.
"""
from __future__ import annotations

import os
import unittest

from tests.test_host_war_smoke import TestHostWarSmoke as _HostWarSmoke

_shot = _HostWarSmoke._shot


def _still(app, name: str) -> None:
    """A picture of the War Table. No `game.update()`: that window reads the mouse, which an offscreen buffer lacks."""
    folder = os.environ.get("HOST_WAR_SHOTS")
    if folder:
        from panda3d.core import Filename

        app.graphicsEngine.renderFrame()
        app.graphicsEngine.renderFrame()
        app.win.saveScreenshot(Filename.fromOsSpecific(os.path.join(folder, f"{name}.png")))


del _HostWarSmoke          # so that its own test is not run again from here


class TestCrownInvasionSmoke(unittest.TestCase):
    def test_muster_land_hold_and_lose(self) -> None:
        from core import crown_invasion as ci
        from core.frontier_outposts import FrontierOutpostsSim
        from core.frontier_outposts_site import charter_world_pos, local_to_world
        from core.war_table import GARRISON, RAIDERS
        from tests.test_crown_invasion import _sim
        from tests.test_smoke import get_shared_offscreen_game
        from world import farshore_data as far

        app, game = get_shared_offscreen_game()
        game.modals.close_all()
        em = game.profile.emergence
        # Rewards must not leak into the tests that share this game: XP is only recorded, coin and standing are put back
        paid: list[int] = []
        award, game._award_experience = game._award_experience, lambda xp, **_kw: paid.append(xp)
        purse, standing = game.profile.currency.total_copper, dict(em.factions.scores)
        old = (em.frontier_outposts, game.player.x, game.player.z, game.profile.far_shore.unlocked, game._confirm_side_job)

        def look(x: float, z: float, zoom: float = 0.62) -> None:
            game.player.teleport(x, z, 0.0)
            game.cam_rig.zoom = game.cam_rig.target_zoom = zoom
            game.cam_rig.snap_to(game.player, yaw_deg=0.0)
            game.world_scene.stream_around(x, z)
            step()

        def step() -> None:
            game._stronghold_timer = 0.0
            game._update_strongholds(0.1)
            game._update_frontier_outposts(0.1)

        def decide(winner: str) -> None:
            ui = game.war_table_ui
            self.assertTrue(ui.is_open)
            ui.begin_raid()
            battle = ui.battle
            battle.winner, battle.reason = winner, "It is decided."
            ui.leave()                       # the first press shows the result

        try:
            fo = em.frontier_outposts = _sim()
            self.assertIsInstance(fo, FrontierOutpostsSim)
            iv = fo.host.invasion
            game.profile.far_shore.unlocked = True
            game._sync_frontier_outposts()
            game.player.teleport(40.0, -150.0, 0.0)

            # Muster with Orlan
            iv.chest = 9000.0
            game._open_castle_court("invasion", only="THE INVASION FLEET", at_port=True)
            for i in range(8):
                game._on_castle_action("muster", (ci.PORT_ID, "fen_causeway")[i % 2])
            self.assertEqual(len(iv.army), 8)
            self.assertFalse(game.castle_court_ui._tab_btns["works"].bg.enabled)
            _shot(self, game, app, "inv_muster")
            game._on_castle_action("land", "")
            self.assertFalse(game.castle_court_ui.is_open)
            _still(app, "inv_briefing")
            coin = game.profile.currency.total_copper
            decide(GARRISON)
            self.assertTrue(iv.held)
            self.assertEqual(game.profile.currency.total_copper, coin + ci.LANDING_BOUNTY[0])
            self.assertEqual(paid, [ci.LANDING_BOUNTY[1]])
            _still(app, "inv_victory")
            game.war_table_ui.leave()
            self.assertFalse(game.war_table_ui.is_open)
            step()
            self.assertTrue(far.is_far(game.player.x))
            self.assertLess(abs(game.player.x - far.LANDING[0]), 20.0)

            # The beachhead and its regiments
            for tier in (2, 5):
                iv.tier = tier
                look(*local_to_world(ci.BEACHHEAD, 0.0, -14.5))
                self.assertEqual(len(game.mmo.troops), 8)
                game.mmo_vis._last_stream_time = -999.0       # the offscreen clock hardly moves, so ask for the figures now
                game.update()
                drawn = {id(w.sp) for w in game.mmo_vis.wanderers if w.root.enabled}
                self.assertTrue(all(id(t) in drawn for t in game.mmo.troops))
                _shot(self, game, app, f"inv_fort_t{tier}")
            game.full_map.open_overworld_map(game.world_data, game.profile, game.player.x, 0.0, game.player.z, 0.0)
            _shot(self, game, app, "inv_map")
            game.full_map.close_map()
            look(*charter_world_pos(ci.BEACHHEAD))
            game._interaction_frame_cache = None
            self.assertEqual(game._resolve_interaction().kind, "beachhead")
            game._handle_beachhead_prop()
            self.assertEqual(game.castle_court_ui.only, "WYRMWATCH")
            _shot(self, game, app, "inv_command")
            game.castle_court_ui.close()

            # The Host comes: its vanguard in the field, then the walls
            iv.attack = ci.Attack(7)
            step()
            foes = [m for m in game.world_data.monsters if m.id.startswith("outpost~bh~7~") and m.alive]
            self.assertEqual(len(foes), len(ci.VANGUARD))
            for m in foes:
                m.hp = 0
            step()
            self.assertTrue(iv.attack.vanguard_beaten)
            iv.attack.hours_left, iv.attack.siege_left = 0.0, 5.0
            game._interaction_frame_cache = None
            self.assertIn("Defence", game._resolve_interaction().label)
            game._handle_beachhead_prop()
            _still(app, "inv_defence")
            decide(RAIDERS)
            game.war_table_ui.leave()
            self.assertFalse(iv.held)
            look(*local_to_world(ci.BEACHHEAD, 0.0, -14.5))
            self.assertEqual(game.mmo.troops, [])
            _shot(self, game, app, "inv_fallen")

            # A raid at home: Orlan offers passage once
            asked: list = []
            game._confirm_side_job = lambda title, text, proceed: asked.append((title, proceed))
            fo.can_command = lambda sid: sid == ci.PORT_ID
            game._far_alarm = ci.PORT_ID
            for m in game.world_data.monsters:
                m.engaged = False
            game._answer_far_alarm()
            game._answer_far_alarm()
            self.assertEqual(len(asked), 1)
            asked[0][1]()
            self.assertFalse(far.is_far(game.player.x))
            step()
        finally:
            em.frontier_outposts, x, z, game.profile.far_shore.unlocked, confirm = old
            game._confirm_side_job, game._award_experience = confirm, award
            game.profile.currency.total_copper = purse
            em.factions.scores.clear()
            em.factions.scores.update(standing)
            game._far_alarm = ""
            game.modals.close_all()
            game.war_table_ui.close()
            for m in game.world_data.monsters:
                if m.id.startswith("outpost~"):
                    m.removed = True
            game.player.teleport(x, z, 0.0)
            game._sync_frontier_outposts()


if __name__ == "__main__":
    unittest.main()
