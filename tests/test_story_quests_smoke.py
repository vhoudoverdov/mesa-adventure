"""Offscreen smoke test: the story chain in the real game.

Run on demand:
    python -m unittest -q -b tests/test_story_quests_smoke.py
"""
from __future__ import annotations

import os
import unittest


class TestStoryQuestsSmoke(unittest.TestCase):
    def test_act_one_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from core import story_quests as sq
        from tests.test_smoke import get_shared_offscreen_game

        app, game = get_shared_offscreen_game()
        shots = os.environ.get("MESA_STORY_SHOTS", "")

        def frames(n: int = 4) -> None:
            for _ in range(n):
                game.update()
                app.step()

        def shot(name: str) -> None:
            if shots:
                frames()
                from panda3d.core import Filename
                from direct.showbase import ShowBaseGlobal

                base = ShowBaseGlobal.base
                base.graphicsEngine.renderFrame()
                base.graphicsEngine.renderFrame()
                saved = base.win.saveScreenshot(Filename.fromOsSpecific(os.path.join(shots, f"{name}.png")))
                print("shot", name, saved)

        def go(x: float, z: float) -> None:
            game.player.teleport(x, z, 0.0)
            game.cam_rig.snap_to(game.player, yaw_deg=0.0)
            frames()

        def press_f() -> None:
            game._handle_contextual_action()
            frames(2)

        def press(key: str) -> None:
            game.story_note_ui.handle_input(key)
            frames(2)

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            log, pack = game.quest_log, game.profile.inventory
            frames()

            go(-9.0, 127.0)
            self.assertIn(sq.SATCHEL_SITE, game._story_props)
            shot("1_satchel")
            press_f()
            self.assertTrue(game.story_note_ui.is_open)
            shot("2_satchel_note")
            press("y")
            self.assertTrue(pack.has_item("quest_satchel"))
            self.assertNotIn(sq.SATCHEL_SITE, game._story_props)
            game.inventory_ui.open()
            shot("3_pack")
            game.inventory_ui.close()

            game.enter_tavern()
            frames()
            keeper = next(n for n in game.tavern_data.npcs if n.npc_id == sq.INNKEEPER_ID)
            game.player.teleport(keeper.x - 1.4, keeper.z, 90.0)
            frames()
            press_f()
            shot("4_turn_in")
            press("y")  # turn in quest 1; Bramwell offers quest 2 straight away
            self.assertTrue(game.story_note_ui.is_open)
            press("y")
            self.assertEqual(sq.active_story(log).quest_id, "story_02_room")

            game.player.y = game.tavern_data.floor2_y
            frames()
            prop = game._story_props[sq.CHART_EAST_SITE]
            game.player.teleport(prop[1], prop[3], 0.0)
            game.player.y = game.tavern_data.floor2_y
            game.cam_rig.snap_to(game.player, yaw_deg=0.0)
            frames()
            self.assertIn(sq.CHART_EAST_SITE, game._story_props)
            shot("5_chart_upstairs")
            press_f()
            self.assertTrue(pack.has_item("quest_chart_east"))

            game.player.teleport(keeper.x - 1.4, keeper.z, 90.0)
            game.player.y = 0.0
            frames()
            press_f()
            press("y")
            self.assertTrue(log.is_template_completed("story_02_room"))

            game.exit_interior()
            go(15.6, 6.8)
            self.assertIn(sq.JOURNAL_SITE, game._story_props)
            shot("6_journal")
            press_f()
            press("y")
            self.assertEqual(sq.active_story(log).quest_id, "story_03_red_sands")

            game.enter_tomb(theme="sun_tomb")
            frames()
            sanctum = next(r for r in game.tomb_dungeon.rooms if r.archetype == "sun_sanctum")
            game._transition_tomb_room(sanctum.room_id, entry_dir="S")
            frames()
            self.assertNotIn(sq.CHART_WEST_SITE, game._story_props, "guarded")
            for monster in sanctum.monsters:
                monster.hp = 0
            frames()
            prop = game._story_props[sq.CHART_WEST_SITE]
            game.player.teleport(prop[1], prop[3], 0.0)
            game.cam_rig.snap_to(game.player, yaw_deg=0.0)
            frames()
            shot("7_sanctum_chart")
            press_f()
            self.assertTrue(pack.has_item("quest_chart_west"))
            game.exit_tomb()
            frames()

            halvar = next(n for n in game.world_data.overworld_npcs if n.npc_id == sq.HALVAR_ID)
            go(halvar.x + 1.5, halvar.z)
            press_f()
            self.assertTrue(game.story_note_ui.is_open)
            shot("8_halvar")
            press("y")
            self.assertTrue(log.is_template_completed("story_03_red_sands"))
            game.inventory_ui.open()
            game.inventory_ui.set_tab("quests")
            shot("9_journal_tab")
            game.inventory_ui.close()
            frames()

    def test_acts_two_to_five_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from assets.items.catalog import make_inventory_item
        from core import story_quests as sq
        from tests.test_smoke import get_shared_offscreen_game

        app, game = get_shared_offscreen_game()

        def frames(n: int = 4) -> None:
            for _ in range(n):
                game.update()
                app.step()

        def stand(x: float, z: float, y: float | None = None) -> None:
            game.player.teleport(x, z, 0.0)
            if y is not None:
                game.player.y = y
            game.cam_rig.snap_to(game.player, yaw_deg=0.0)
            frames()

        def go_zone(zone: str) -> None:
            if game.current_zone == "tomb":
                game.exit_tomb()  # the Catacombs and the Fane come back out indoors
                frames()
            if game.current_zone != "overworld" and game.current_zone != zone:
                game.exit_interior()
            frames()
            if zone != "overworld" and game.current_zone != zone:
                game.enter_interior(zone)
                frames()

        def person(npc_id: str):
            pools = (game.world_data.overworld_npcs, game.shop_keepers.values(), game.library_data.npcs,
                     [game.temple_data.cleric], game.castle_data.npcs)
            return next(n for pool in pools for n in pool if n.npc_id == npc_id)

        def talk(npc_id: str, action: str) -> None:
            if npc_id == sq.TABLE_ID:
                go_zone("fortress")
                x, z = game.fortress_data.notes_board_pos
                stand(x, z - 1.2)
            else:
                npc = person(npc_id)
                go_zone(npc.zone)
                stand(npc.x, npc.z - 1.3, npc.y)
            opened = []
            real_open = game.story_note_ui.open

            def spy(*args, **kwargs):
                opened.append(kwargs.get("action"))
                real_open(*args, **kwargs)

            with patch.object(game.story_note_ui, "open", side_effect=spy):
                game._handle_contextual_action()
            frames(2)
            self.assertEqual(opened, [action], (npc_id, game.current_zone, game.player.x, game.player.z))
            game.story_note_ui.handle_input("y")
            frames(2)
            game.story_note_ui.close()

        def pick_up(site: str) -> None:
            where = sq.SITES[site]
            if where.zone == "overworld":
                go_zone("overworld")
                stand(*where.pos)
            else:
                go_zone("overworld")
                game.enter_tomb(theme=where.theme)
                frames()
                sanctum = next(r for r in game.tomb_dungeon.rooms if r.archetype == "sun_sanctum")
                game._transition_tomb_room(sanctum.room_id, entry_dir="S")
                frames()
                for monster in sanctum.monsters:
                    monster.hp = 0
                frames()
            self.assertIn(site, game._story_props)
            prop = game._story_props[site]
            stand(prop[1], prop[3])
            game._handle_contextual_action()
            frames(2)

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            log, pack = game.quest_log, game.profile.inventory
            go_zone("overworld")
            log.quests.clear()
            log.completed_counts.clear()
            for bag in pack.bags:
                for idx, item in enumerate(bag.slots):
                    if item is not None and item.item_id.startswith("quest_"):
                        bag.remove(idx)
            for spec in sq.STORY_QUESTS[:3]:
                log.completed_counts[spec.quest_id] = 1
            for item_id in ("quest_sealed_letter", "quest_chart_east", "quest_chart_west"):
                pack.add_item(make_inventory_item(item_id))

            for spec in sq.STORY_QUESTS[3:]:
                if sq.active_story(log) is None:  # some givers offer the next quest right after a turn-in
                    talk(spec.giver_npc, "accept")
                self.assertEqual(sq.active_story(log).template_id, spec.quest_id)
                for goal in spec.objectives:
                    if goal.item.startswith(("ing_", "hide_")):
                        pack.add_item(make_inventory_item(goal.item, quantity=goal.count))
                for site in sq.available_sites(log, pack, game.profile.inn_stash):
                    pick_up(site)
                if spec.trade is not None:
                    talk(spec.trade.npc, "trade")
                for goal in spec.objectives:
                    if goal.step == sq.WICK_STEP:
                        talk(sq.WICK_ID, "step")
                    elif goal.step == sq.BELL_STEP:
                        go_zone("bell_shrine")
                        stand(*game.bell_shrine_data.rope_pos)
                        game._handle_contextual_action()
                        frames(2)
                        self.assertTrue(all(o.done for o in sq.active_story(log).objectives))
                        game.bell_shrine_data.elevator_state = "idle"
                        game.bell_shrine_data.level = "upper"
                talk(spec.turn_in_npc, "turn_in")
                self.assertTrue(log.is_template_completed(spec.quest_id), spec.quest_id)
                game.story_note_ui.close()

            self.assertTrue(pack.has_item(sq.REWARD_CHARM_ID))
            go_zone("overworld")

if __name__ == "__main__":
    unittest.main()
