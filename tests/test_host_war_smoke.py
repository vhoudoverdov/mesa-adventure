"""Offscreen smoke test: the Host's ships, the landed waves, the maps and the castle report.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_host_war_smoke.py
Set HOST_WAR_SHOTS to a folder to save pictures.
"""
from __future__ import annotations

import os
import unittest


class TestHostWarSmoke(unittest.TestCase):
    def _shot(self, game, app, name: str) -> None:
        folder = os.environ.get("HOST_WAR_SHOTS")
        if not folder:
            return
        from panda3d.core import Filename
        from ursina import camera

        camera.ui_lens.set_film_size(camera.ui_size * 0.5 * 16 / 9, camera.ui_size * 0.5)     # offscreen has no window to set it
        for _ in range(3):
            game.update()
            app.graphicsEngine.renderFrame()
        app.win.saveScreenshot(Filename.fromOsSpecific(os.path.join(folder, f"{name}.png")))

    def test_ships_waves_and_maps(self) -> None:
        from core.crown_view import court_view
        from core.frontier_outposts_site import OUTPOST_SPAWN_ID_PREFIX
        from core.host_war import HostWar, fleet_xz
        from tests.test_smoke import get_shared_offscreen_game

        app, game = get_shared_offscreen_game()
        fo = game.profile.emergence.frontier_outposts
        sid = "cove_waypost"
        st = fo.states[sid]
        old = (st.stage, st.tier, st.control, st.skirmish, fo.host, fo.next_flashpoint_h)
        prefix = f"{OUTPOST_SPAWN_ID_PREFIX}hf~"
        try:
            st.stage, st.tier, st.control, st.skirmish = "waystation", 3, 60.0, None
            fo.host = HostWar()
            fo.host.launch(sid, 9.0, grand=True)
            fleet = fo.host.fleet
            fleet.sea_done = fleet.sea_total * 0.93
            game.player.teleport(24.0, -126.0, 180.0)
            game.cam_rig.snap_to(game.player, yaw_deg=180.0)
            game._update_host_fleet(0.1)
            self.assertEqual(len(game._fleet_vis._ships), 3)
            game.player.teleport(40.0, -157.0, 270.0)
            game.cam_rig.zoom = game.cam_rig.target_zoom = 0.6
            game.cam_rig.snap_to(game.player, yaw_deg=270.0)
            self._shot(game, app, "ships")
            game.player.teleport(24.0, -126.0, 180.0)
            game.cam_rig.snap_to(game.player, yaw_deg=180.0)
            self.assertFalse([m for m in game.world_data.monsters if m.id.startswith(prefix)])

            fo.host.orders = 3
            px, pz = game.player.x, game.player.z
            game.full_map.open_overworld_map(game.world_data, game.profile, px, 0.0, pz, 0.0)
            self._shot(game, app, "map_sea")
            game.full_map.close_map()
            fo.host.orders = 0

            fleet.grand, fleet.sea_done = False, fleet.sea_total
            for wave, size in ((0, 4), (1, 5)):
                fleet.hold_h = 0.0
                game._update_host_fleet(0.1)
                self.assertTrue(fleet.held)
                foes = [m for m in game.world_data.monsters if m.id.startswith(f"{prefix}{fleet.serial}~{wave}~")]
                self.assertEqual(len(foes), size)
                game._update_frontier_outposts(0.1)
                self.assertTrue(all(m in game.world_data.monsters for m in foes))
                if wave == 0:
                    self._shot(game, app, "wave")
                for m in foes:
                    m.hp = 0
                game._update_host_fleet(0.1)
            self.assertIsNone(fo.host.fleet)
            self.assertEqual((fo.host.turned, fo.host.orders), (1, 2))
            game._update_frontier_outposts(0.1)
            self.assertFalse([m for m in game.world_data.monsters if m.id.startswith(prefix) and not m.removed])

            game._update_host_fleet(0.1)                           # the ship puts out to sea and is gone
            self.assertEqual(len(game._fleet_vis._ships), 1)
            game._update_host_fleet(60.0)
            self.assertEqual(game._fleet_vis._ships, [])

            fo.host.launch(sid, 9.0)
            fo.host.fleet.sea_done = fo.host.fleet.sea_total
            x, z, _f = fleet_xz(game.world_data, fo.host.fleet)
            self.assertGreater(z, -140.0)
            view = court_view(fo)
            self.assertIn("marching on", " ".join(r[0] for r in view["tabs"]["defence"]["rows"]))
        finally:
            st.stage, st.tier, st.control, st.skirmish, fo.host, fo.next_flashpoint_h = old
            for m in game.world_data.monsters:
                if m.id.startswith(prefix):
                    m.removed = True
            if game._fleet_vis is not None:
                game._fleet_vis.clear()


if __name__ == "__main__":
    unittest.main()
