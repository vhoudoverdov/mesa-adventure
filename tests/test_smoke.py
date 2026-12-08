"""Offscreen OpenGL smoke test for MesaUrsinaApp startup, overworld frame, tomb entry, and merchant UI.

Run on demand or before merging PRs (zero impact on game runtime performance):
    python -m unittest tests/test_smoke.py
"""
from __future__ import annotations

import unittest


class TestOffscreenStartupSmoke(unittest.TestCase):
    """Boot real Ursina in offscreen mode and verify core scenes & UIs initialize and tick cleanly."""

    def test_app_startup_overworld_tomb_and_merchant_shop(self) -> None:
        from panda3d.core import loadPrcFileData

        loadPrcFileData("", "window-type offscreen")
        loadPrcFileData("", "audio-library-name null")

        from unittest.mock import PropertyMock, patch
        from ursina import Ursina, mouse
        import main

        _app = Ursina(window_type="offscreen")
        args = main.build_parser().parse_args(["--biome", "crownwatch"])
        game = main.MesaUrsinaApp(args)

        # Offscreen GraphicsBuffer has no OS mouse pointer; stub mouse x/y for UI hover/click ticks
        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            # 1. Tick overworld frames cleanly
            game.update()
            self.assertEqual(game.current_zone, "overworld")

            # 2. Open and close Armor, Trinket, Apothecary, Magic Weapons & Weapon Vendor shops cleanly
            for npc_id in ("merchant_toren", "merchant_vespera", "merchant_mireille", "merchant_orin", "merchant_garrick"):
                npc = next(n for n in game.world_data.overworld_npcs if n.npc_id == npc_id)
                game._active_merchant = npc
                game._open_active_merchant_shop()
                self.assertTrue(game.merchant_shop_ui.is_open)
                self.assertTrue(game.inventory_ui.is_open)
                game.update()
                game.merchant_shop_ui.close()
                self.assertFalse(game.merchant_shop_ui.is_open)

            # 2b. Equip every new staff 3D viewmodel cleanly (verifies CombatVisuals.set_equipped_weapon)
            for wid in ("simple_wooden_staff", "cantors_apprentice_stave", "short_sword"):
                game.combat_vis.set_equipped_weapon(wid)
                game.update()

            # 3. Enter Sunken Sun Tomb, spawn & land a floor item drop (verifies 3D drop + floating tethered stat pane), and exit
            game.enter_tomb(theme="sun_tomb")
            self.assertEqual(game.current_zone, "tomb")
            drops = game.combat.spawn_tomb_chest_items(game.player.x, game.player.y, game.player.z + 1.4, count=2)
            for d in drops:
                d.landed = True
                d.x, d.y, d.z = game.player.x, game.player.y + 0.16, game.player.z + 1.4
            game.update()
            game.exit_tomb()
            self.assertEqual(game.current_zone, "overworld")
            game.update()

            # 4. Enter Smuggler's Grotto, Shattered Keep, and The Ossuary
            #    (verifies Barnacled Hulk/Sea Hag/Drowned Deckhand, Banner Shaman/Keep Sapper, and Petrified Golem/Bone Stalker visuals)
            for theme_id in ("smugglers_grotto", "shattered_keep", "the_ossuary"):
                game.enter_tomb(theme=theme_id)
                self.assertEqual(game.current_zone, "tomb")
                # Jump to sanctum room and clear entry grace so all signature monsters & spell casts execute in Ursina
                sanctum_id = next((rm.room_id for rm in game.tomb_dungeon.rooms if rm.archetype == "sun_sanctum"), 0)
                game._transition_tomb_room(sanctum_id, entry_dir="S")
                game.combat.room_entry_grace_timer = 0.0
                for m in game.tomb_scene.active_spec.monsters:
                    m.engaged = True
                for _ in range(3):
                    game.update()
                game.exit_tomb()
                game.update()


if __name__ == "__main__":
    unittest.main()
