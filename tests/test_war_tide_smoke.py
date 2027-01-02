"""Offscreen smoke test: the march on the Hollow Throne, the peace and the next warlord in the real game.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_war_tide_smoke.py
Set HOST_WAR_SHOTS to a folder to save pictures.
"""
from __future__ import annotations

import unittest

from tests.test_crown_invasion_smoke import TestCrownInvasionSmoke as _InvasionSmoke
from tests.test_crown_invasion_smoke import _shot, _still

del _InvasionSmoke          # so that its own test is not run again from here


class TestWarTideSmoke(unittest.TestCase):
    def test_march_peace_and_next_warlord(self) -> None:
        from core import crown_invasion as ci
        from core import war_tide as wt
        from core.frontier_outposts_site import charter_world_pos
        from core.war_table import GARRISON
        from tests.test_smoke import get_shared_offscreen_game
        from tests.test_war_tide import _ready_to_march, _sim
        from world import farshore_data as far

        app, game = get_shared_offscreen_game()
        game.modals.close_all()
        em = game.profile.emergence
        paid: list[int] = []
        award, game._award_experience = game._award_experience, lambda xp, **_kw: paid.append(xp)
        purse, standing = game.profile.currency.total_copper, dict(em.factions.scores)
        old = (em.frontier_outposts, game.player.x, game.player.z, game.profile.far_shore.unlocked)

        def look(x: float, z: float) -> None:
            game.player.teleport(x, z, 0.0)
            game.cam_rig.zoom = game.cam_rig.target_zoom = 0.62
            game.cam_rig.snap_to(game.player, yaw_deg=0.0)
            game.world_scene.stream_around(x, z)
            game._stronghold_timer = 0.0
            game._update_strongholds(0.1)
            game._update_frontier_outposts(0.1)

        def shoot_map(name: str) -> None:
            game.full_map.open_overworld_map(game.world_data, game.profile, game.player.x, 0.0, game.player.z, 0.0)
            _shot(self, game, app, name)
            game.full_map.close_map()

        try:
            fo = em.frontier_outposts = _sim()
            iv = _ready_to_march(fo)
            game.profile.far_shore.unlocked = True
            for st in fo.host.strongholds.states.values():
                st.scouted = True
            game._sync_frontier_outposts()
            look(*charter_world_pos(ci.BEACHHEAD))
            shoot_map("tide_map_war")
            game._handle_beachhead_prop()
            _shot(self, game, app, "tide_command")
            game._on_castle_action("march", "")
            ui = game.war_table_ui
            self.assertTrue(ui.is_open)
            _still(app, "tide_briefing")
            coin = game.profile.currency.total_copper
            ui.begin_raid()
            self.assertTrue(iv.marching)
            ui.battle.winner, ui.battle.reason = GARRISON, "It is decided."
            ui.leave()
            self.assertTrue(fo.host.tide.peace)
            self.assertEqual(game.profile.currency.total_copper, coin + ci.THRONE_BOUNTY[0])
            self.assertEqual(paid, [ci.THRONE_BOUNTY[1]])
            _still(app, "tide_victory")
            ui.leave()
            self.assertFalse(ui.is_open)

            # Peace: the cairn by the landing, empty ruins, and a map that says so
            look(far.CAIRN_POS[0] + 0.6, far.CAIRN_POS[1] - 6.5)
            self.assertGreater(game.world_scene.strongholds._cairn, 0)
            _shot(self, game, app, "tide_cairn_1")
            fo.host.tide.fallen += ["vhessa", "skarra", "urzog", "gorrak"]
            look(far.CAIRN_POS[0] + 0.6, far.CAIRN_POS[1] - 6.5)
            self.assertEqual(game.world_scene.strongholds._cairn, 5)
            _shot(self, game, app, "tide_cairn_5")
            del fo.host.tide.fallen[1:]
            shoot_map("tide_map_peace")
            seat = next(s for s in game.world_scene.strongholds._sites.values() if s.site_id == "hs_seat")
            look(*charter_world_pos(seat))
            self.assertFalse([m for m in game.world_data.monsters if m.id.startswith("outpost~hs~") and m.alive and not m.removed])
            game._handle_stronghold_prop("hs_seat")
            game._open_castle_court("invasion")
            _shot(self, game, app, "tide_castle_peace")
            game.castle_court_ui.close()

            # The next warlord
            fo.host.tide.peace_h = 1.0
            news = fo.host.step_tide(fo)
            self.assertIn(fo.host.tide.warlord.full, news[0])
            self.assertEqual(fo.host.tide.rank, 1)
            look(far.CAIRN_POS[0] + 0.6, far.CAIRN_POS[1] - 6.5)
            shoot_map("tide_map_next")
            self.assertFalse(wt.WarTide().peace)
        finally:
            em.frontier_outposts, x, z, game.profile.far_shore.unlocked = old
            game._award_experience = award
            game.profile.currency.total_copper = purse
            em.factions.scores.clear()
            em.factions.scores.update(standing)
            game.war_table_ui.close()
            game.modals.close_all()
            for m in game.world_data.monsters:
                if m.id.startswith("outpost~"):
                    m.removed = True
            game.player.teleport(x, z, 0.0)
            game._stronghold_timer = 0.0
            game._update_strongholds(0.1)
            game._sync_frontier_outposts()


if __name__ == "__main__":
    unittest.main()
