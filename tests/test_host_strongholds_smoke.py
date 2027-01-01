"""Offscreen smoke test: the Host's strongholds are found, sabotaged, cleared and razed in the real game.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_host_strongholds_smoke.py
Set HOST_WAR_SHOTS to a folder to save pictures.
"""
from __future__ import annotations

import unittest

from tests.test_host_war_smoke import TestHostWarSmoke as _HostWarSmoke

_shot = _HostWarSmoke._shot
del _HostWarSmoke          # so that its own test is not run again from here


class TestHostStrongholdsSmoke(unittest.TestCase):
    def test_find_sabotage_clear_and_raze(self) -> None:
        from core.crown_view import court_view
        from core.frontier_outposts_site import charter_world_pos, local_to_world
        from core.host_strongholds import STRONGHOLDS
        from core.host_war import HostWar
        from tests.test_smoke import get_shared_offscreen_game

        app, game = get_shared_offscreen_game()
        fo = game.profile.emergence.frontier_outposts
        old = (fo.host, game.player.x, game.player.z, game._confirm_side_job)
        prefix = "outpost~hs~"

        def garrison(sid: str) -> list:
            return [m for m in game.world_data.monsters if m.id.startswith(f"{prefix}{sid}~") and m.alive and not m.removed]

        def step() -> None:
            game._stronghold_timer = 0.0
            game._update_strongholds(0.1)
            game._update_frontier_outposts(0.1)

        def look(x: float, z: float, zoom: float = 0.62) -> None:
            game.player.teleport(x, z, 0.0)
            game.cam_rig.zoom = game.cam_rig.target_zoom = zoom
            game.cam_rig.snap_to(game.player, yaw_deg=0.0)
            game.world_scene.stream_around(x, z)
            step()

        try:
            fo.host = HostWar()
            game._confirm_side_job = lambda _title, _text, proceed: proceed()
            game._sync_frontier_outposts()
            holds = fo.host.strongholds
            for spec in STRONGHOLDS:
                x, z = local_to_world(spec.site, 0.0, -17.0)
                look(x, z)
                self.assertEqual(len(garrison(spec.sid)), 8, spec.sid)
                for m in garrison(spec.sid):
                    m.temperament = "passive"            # a level 1 tester would not live to take the pictures
                self.assertTrue(holds.states[spec.sid].scouted)
                _shot(self, game, app, f"fort_{spec.sid}")
                look(*local_to_world(spec.site, *((0.0, 15.0) if spec.sid == "hs_harbour" else (7.5, 6.9))), zoom=0.7)
                _shot(self, game, app, f"works_{spec.sid}")
            self.assertTrue(fo.host.known)

            spec = STRONGHOLDS[1]
            sid = spec.sid
            look(*local_to_world(spec.site, 0.0, -17.0))
            levels = {m.id: m.level for m in garrison(sid)}
            walker = next(m for m in garrison(sid) if m.id.endswith("~6"))
            walker.x, walker.z = walker.home_x, walker.home_z
            post = (walker.home_x, walker.home_z)
            step()
            self.assertNotEqual((walker.home_x, walker.home_z), post)

            look(*charter_world_pos(spec.site))
            game._interaction_frame_cache = None
            ix = game._resolve_interaction()
            self.assertEqual((ix.kind, ix.target), ("host_stronghold", sid))
            self.assertIn("Sabotage", ix.label)
            game._handle_stronghold_prop(sid)
            self.assertEqual(holds.states[sid].status, "sabotaged")
            self.assertTrue(all(m.level < levels[m.id] for m in garrison(sid)))

            for m in garrison(sid):
                m.hp = 0
            step()
            self.assertTrue(holds.can_raze(sid))
            coin = game.profile.currency.total_copper
            game._handle_stronghold_prop(sid)
            self.assertEqual(holds.states[sid].status, "ruins")
            self.assertGreater(game.profile.currency.total_copper, coin)
            look(*local_to_world(spec.site, 0.0, -14.0))
            self.assertEqual(garrison(sid), [])
            _shot(self, game, app, "fort_razed")

            holds.states[sid].razed_h = 20.0
            look(*local_to_world(spec.site, 0.0, -60.0))
            look(*local_to_world(spec.site, 0.0, -14.0))
            self.assertEqual(len(garrison(sid)), 3)
            for m in garrison(sid):
                m.temperament = "passive"
            _shot(self, game, app, "fort_rebuilding")
            for m in garrison(sid):
                m.hp = 0
            step()
            self.assertEqual(holds.states[sid].status, "ruins")

            px, pz = game.player.x, game.player.z
            holds.states["hs_pens"].sab_h = 20.0
            game.full_map.open_overworld_map(game.world_data, game.profile, px, 0.0, pz, 0.0)
            _shot(self, game, app, "map_far")
            game.full_map.close_map()
            rows = " ".join(r[0] + r[1] for r in court_view(fo)["tabs"]["defence"]["rows"])
            self.assertIn(spec.site.name, rows)
            self.assertIn("Razed", rows)

            game.player.teleport(0.0, 0.0, 0.0)
            step()
            self.assertFalse([m for m in game.world_data.monsters if m.id.startswith(prefix) and m.alive and not m.removed])
        finally:
            fo.host, x, z, confirm = old
            game._confirm_side_job = confirm
            for m in game.world_data.monsters:
                if m.id.startswith(prefix):
                    m.removed = True
            game.player.teleport(x, z, 0.0)
            game._sync_frontier_outposts()


if __name__ == "__main__":
    unittest.main()
