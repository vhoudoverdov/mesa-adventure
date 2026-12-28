"""Offscreen smoke test: the four specialty shops, the travelling jester and lazy overworld NPC rigs.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_vendors_smoke.py
"""
from __future__ import annotations

import unittest


class TestVendorsSmoke(unittest.TestCase):
    def test_shops_jester_and_lazy_npcs_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from core.interactions import resolve_contextual_interaction
        from tests.test_smoke import get_shared_offscreen_game
        from world.shop_sites import SHOP_SITES

        _app, game = get_shared_offscreen_game()
        shops = [s for s in SHOP_SITES if s.service == "shop"]  # the bank: tests/test_bank_smoke.py
        wd = game.world_data
        orig_pos = (game.player.x, game.player.z, game.player.facing_deg)

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            game.update()
            for site in shops:
                dx, dz = site.door_point(site.entry_out)
                ix = resolve_contextual_interaction(zone="overworld", px=dx, py=0.0, pz=dz, facing_deg=0.0, world_data=wd)
                self.assertEqual((ix.kind, ix.target), ("enter_zone", site.zone_id), site.key)
                game.enter_interior(site.zone_id)
                game.update()
                self.assertEqual(game.current_zone, site.zone_id)
                hall = game.shop_hall_data[site.zone_id]
                k = hall.keeper
                ix = resolve_contextual_interaction(
                    zone=site.zone_id, px=k.x, py=0.0, pz=k.z - 2.0, facing_deg=0.0, world_data=wd, shop_hall_data=hall,
                )
                self.assertEqual((ix.kind, ix.target), ("shop_hall_npc", k))
                ex = resolve_contextual_interaction(
                    zone=site.zone_id, px=hall.exit_pos[0], py=0.0, pz=hall.exit_pos[1], facing_deg=0.0, world_data=wd,
                    shop_hall_data=hall,
                )
                self.assertEqual(ex.kind, "shop_hall_exit")
                game._active_merchant = k
                game._open_active_merchant_shop()
                self.assertTrue(game.merchant_shop_ui.is_open)
                self.assertGreater(len(game.merchant_shop_ui.stock), 5)
                game.merchant_shop_ui.close()
                game.exit_interior(site.zone_id)
                game.update()
                self.assertEqual(game.current_zone, "overworld")
                # Interior nameplates live in `scene` (not under the interior's ui_root): none may outlive the scene.
                from ursina import scene

                leaked = [
                    c.text for e in scene.children if e.enabled for c in e.children
                    if isinstance(getattr(c, "text", None), str) and c.text == k.name
                ]
                self.assertEqual(leaked, [], f"{site.key}: keeper nameplate leaked after exit")

            # Travelling jester: weekly stop, lazily spawned rig near the player, destroyed when far away.
            j = wd.jester
            self.assertIn(j, wd.overworld_npcs)
            game.player.teleport(j.x + 3.0, j.z + 3.0, 0.0)
            scene = game.world_scene
            scene._update_overworld_npc_visuals(game.player.x, game.player.z, force=True)
            self.assertIn(j.npc_id, scene._ow_npc_by_id)
            game.player.teleport(j.x + 400.0, j.z, 0.0)
            scene._update_overworld_npc_visuals(game.player.x, game.player.z, force=True)
            self.assertNotIn(j.npc_id, scene._ow_npc_by_id)
            old = (j.x, j.z)
            for wk in range(1, 6):
                wd.set_jester_week(wk)
                if (j.x, j.z) != old:
                    break
            self.assertNotEqual((j.x, j.z), old)
            wd.set_jester_week(0)
            game.player.teleport(*orig_pos)
            scene._update_overworld_npc_visuals(game.player.x, game.player.z, force=True)


if __name__ == "__main__":
    unittest.main()
