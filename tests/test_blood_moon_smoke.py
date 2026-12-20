"""Offscreen smoke test: a Blood Moon night staged in the real game loop (red sky, ephemeral undead, dawn cleanup).

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_blood_moon_smoke.py
"""
from __future__ import annotations

import math
import unittest


class TestBloodMoonSmoke(unittest.TestCase):
    def test_red_night_spawns_ephemeral_undead_and_dawn_clears_them(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from core import blood_moon as bm
        from core.blood_moon import SpawnRequest
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        sim = game.profile.emergence.blood_moon
        wd = game.world_data
        orig = (game.player.x, game.player.z, game.player.facing_deg, game.time_of_day, game.current_zone)
        saved = (sim.active, sim.serial, sim.nights_until)

        def ours():
            return [m for m in wd.monsters if bm.is_blood_moon_monster(m)]

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            try:
                if game.current_zone != "overworld":
                    self.skipTest("shared game not in the overworld")
                game.player.teleport(-100.0, 60.0, 0.0)   # open country well away from Crownwatch
                sim.active, sim.serial = True, 70
                game.time_of_day = 23.0
                sim._tod = 23.0
                game.update()
                self.assertEqual(game.atmo.blood_moon, 1.0)   # the red sky is live

                # A rolled pack is placed on the ring around the player, at the local level band.
                req = SpawnRequest(70, 1, ("skeleton", "mummy"), 40.0, 30.0, False, 0.5)
                game._blood_requests = [req]
                game.update()
                found = ours()
                self.assertGreaterEqual(len(found), 1)
                for m in found:
                    d = math.hypot(m.x - game.player.x, m.z - game.player.z)
                    self.assertTrue(20.0 < d < 45.0, d)
                    self.assertTrue(m.id.startswith(bm.SPAWN_ID_PREFIX))

                # The live cap holds no matter how many packs the clock rolls.
                for i in range(2, 12):
                    game._blood_requests = [SpawnRequest(70, i, ("ghost", "mage", "skeleton"), 40.0 * i, 32.0, False, 0.2)]
                    game.update()
                self.assertLessEqual(len([m for m in ours() if m.alive]), bm.MAX_LIVE)

                # Dawn: the moon sets, undead that are not fighting the player are removed, the sky is back to normal.
                for m in ours():
                    m.engaged = False
                game.time_of_day = 7.0
                sim.update(7.0, 0.0)
                game.update()
                game.update()
                self.assertFalse(sim.active)
                self.assertEqual(game.atmo.blood_moon, 0.0)
                self.assertEqual(ours(), [])
            finally:
                for m in list(wd.monsters):
                    if bm.is_blood_moon_monster(m):
                        m.removed = True
                wd.monsters[:] = [m for m in wd.monsters if not bm.is_blood_moon_monster(m)]
                sim.active, sim.serial, sim.nights_until = saved
                game._blood_requests = []
                game.time_of_day = orig[3]
                game.player.teleport(*orig[:3])
                game.update()


if __name__ == "__main__":
    unittest.main()
