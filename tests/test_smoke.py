"""Offscreen OpenGL smoke test for MesaUrsinaApp startup, overworld frame, tomb entry, and merchant UI.

Run on demand or before merging PRs (zero impact on game runtime performance):
    python -m unittest tests/test_smoke.py
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any
import unittest

_SHARED_URSINA_APP: Any = None
_SHARED_OFFSCREEN: tuple[Any, Any] | None = None


def get_shared_offscreen_game():
    """Return a process-wide `(Ursina, MesaUrsinaApp)` offscreen pair (`--no-save --biome crownwatch`).

    Panda3D allows only one `ShowBase`/`Ursina` instance per Python process; sharing it across
    all offscreen `*_smoke.py` `TestCase`s avoids paying multiple cold startups and ensures
    `--no-save` never mutates `~/.mesa-adventure/save.json`.
    """
    global _SHARED_URSINA_APP, _SHARED_OFFSCREEN
    if _SHARED_OFFSCREEN is not None:
        return _SHARED_OFFSCREEN
    from panda3d.core import loadPrcFileData

    loadPrcFileData("", "window-type offscreen")
    loadPrcFileData("", "audio-library-name null")

    from ursina import Ursina
    import main

    main.configure_ursina_environment()
    if _SHARED_URSINA_APP is None:
        _SHARED_URSINA_APP = Ursina(window_type="offscreen")
    args = main.build_parser().parse_args(["--no-save", "--biome", "crownwatch"])
    game = main.MesaUrsinaApp(args)
    _SHARED_OFFSCREEN = (_SHARED_URSINA_APP, game)
    return _SHARED_OFFSCREEN


@contextmanager
def stub_offscreen_mouse(x: float = 0.0, y: float = 0.0):
    """Stub `ursina.mouse.x` / `mouse.y` in offscreen GraphicsBuffer mode where no OS pointer exists."""
    from unittest.mock import PropertyMock, patch
    from ursina import mouse

    with (
        patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=x),
        patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=y),
    ):
        yield


class TestOffscreenStartupSmoke(unittest.TestCase):
    """Boot real Ursina in offscreen mode and verify core scenes & UIs initialize and tick cleanly."""

    def test_01_app_startup_overworld_tomb_and_merchant_shop(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import application, mouse

        _app, game = get_shared_offscreen_game()

        self.assertTrue(_app._idle_entity_skip)  # the faster entity pass replaced Ursina's update task

        with stub_offscreen_mouse():
            _app.step()
            # 1. Tick overworld frames cleanly (interiors & tombs must NOT be eagerly built at startup;
            #    overworld terrain & prop chunks must be streamed, not all loaded at once!)
            for lazy_zone in ("tomb", "tavern", "library", "temple", "fortress", "bell_shrine", "castle"):
                self.assertFalse(game.zones.is_scene_loaded(lazy_zone))
            self.assertEqual(len(game._dungeons), 0)
            self.assertGreater(len(game.world_scene._terrain_chunks), 0)
            self.assertLess(len(game.world_scene._terrain_chunks), 36)
            self.assertGreater(len(game.world_scene._loaded_prop_chunks), 0)
            self.assertLess(len(game.world_scene._loaded_prop_chunks), len(game.world_scene._prop_chunk_meta))
            game.update()
            # Exercise real OpenGL offscreen frame cull + GLSL shader compilation once on the overworld
            if getattr(application, "base", None) is not None and getattr(application.base, "graphicsEngine", None) is not None:
                application.base.graphicsEngine.renderFrame()
            self.assertEqual(game.current_zone, "overworld")

            # 1b. Summoned companion buff strip shows a hover tooltip naming the active effect
            from types import SimpleNamespace

            idle = dict.fromkeys((f"{n}_timer" for n in ("regen", "haste", "enrage", "fervor", "fire_ward", "water_ward",
                                                      "shadow_ward", "stop", "slow")), 0.0)
            fake_summon = SimpleNamespace(name="Wisp", alive=True, removed=False, bless_timer=30.0, **idle)
            game.summon_buff_bars_ui.update([fake_summon], show_hud=True, anchor_x=0.0, anchor_y=0.0)
            bar0 = game.summon_buff_bars_ui._bars[0]
            self.assertTrue(bar0._tip_root.enabled)
            self.assertIn("Wisp: Bless", bar0._tip_txt.text)
            game.summon_buff_bars_ui.update([], show_hud=True, anchor_x=0.0, anchor_y=0.0)
            self.assertFalse(bar0._tip_root.enabled)

            # 1c. Player buff strip anchored near the top of the screen keeps its tooltip on-screen
            from core.player_effects import ActiveSpellEffect

            game.player_effects.active["_smoke"] = ActiveSpellEffect(
                spell_id="_smoke", name="Bless", effect_type="buff", remaining_s=30.0, duration_s=60.0
            )
            with patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.463):
                game.buff_bar_ui.update(game.player_effects, show_hud=True, anchor_x=0.0, anchor_y=0.463)
            self.assertTrue(game.buff_bar_ui._tip_root.enabled)
            self.assertLess(float(game.buff_bar_ui._tip_root.y) + 0.016, 0.5)
            game.player_effects.active.pop("_smoke", None)

            # 2. Open and close Armor, Trinket, Apothecary, Magic Weapons & Weapon Vendor shops cleanly
            #    and verify Ctrl-Compare tooltip displays equipped counterpart in MerchantShopUI & InventoryUI
            from ursina import held_keys

            for npc_id in ("merchant_toren", "merchant_vespera", "merchant_mireille", "merchant_orin", "merchant_garrick"):
                npc = next(n for n in game.world_data.overworld_npcs if n.npc_id == npc_id)
                game._active_merchant = npc
                game._open_active_merchant_shop()
                self.assertTrue(game.merchant_shop_ui.is_open)
                self.assertTrue(game.inventory_ui.is_open)
                if npc_id == "merchant_garrick" and game.merchant_shop_ui.stock:
                    # Hover a weapon for sale while holding Ctrl -> companion comparison card appears!
                    game.merchant_shop_ui._hovered_slot = 0
                    game.merchant_shop_ui._hover_timer_slot = 0
                    game.merchant_shop_ui._hover_timer = 1.5
                    held_keys["control"] = 1
                    try:
                        game.merchant_shop_ui._update_hover_tooltip(0.05)
                        self.assertTrue(game.merchant_shop_ui._tip_root.enabled)
                        if game.profile.inventory.get_equipped_for_item(game.merchant_shop_ui.stock[0]) is not None:
                            self.assertTrue(game.merchant_shop_ui._cmp_root.enabled)
                    finally:
                        held_keys["control"] = 0
                        game.merchant_shop_ui._update_hover_tooltip(0.05)
                        self.assertFalse(game.merchant_shop_ui._cmp_root.enabled)
                game.update()
                game.merchant_shop_ui.close()
                self.assertFalse(game.merchant_shop_ui.is_open)

            # 2b. Equip staff/wand 3D viewmodels (verifying glowing tip sphere + orbiting dots) and shield offhand visual cleanly
            from assets.items import make_inventory_item
            from assets.weapons import weapon_from_inventory_item

            for wid in (
                "simple_wooden_staff",
                "cantors_apprentice_stave",
                "emberthorn_wand",
                "ivory_stave_of_dying_stars",
                "short_sword",
            ):
                game.combat.set_equipped_weapon(weapon_from_inventory_item(make_inventory_item(wid)))
                game.combat_vis.set_equipped_weapon(wid)
                game.update()
                if wid == "simple_wooden_staff":
                    self.assertIsNotNone(game.combat_vis._weapon_tip_fx)
                    self.assertEqual(len(game.combat_vis._weapon_tip_fx.spark_ents), 4)
                    self.assertEqual(len(game.combat_vis._weapon_tip_fx.crystal_ents), 0)
                elif wid == "short_sword":
                    self.assertIsNone(game.combat_vis._weapon_tip_fx)
                else:
                    self.assertIsNotNone(game.combat_vis._weapon_tip_fx)
                    self.assertEqual(len(game.combat_vis._weapon_tip_fx.spark_ents), 4)
                    self.assertEqual(len(game.combat_vis._weapon_tip_fx.crystal_ents), 2)
                    self.assertIsNotNone(game.combat_vis._weapon_tip_fx.halo_ent)

            sh_idx = game.profile.inventory.add_item(make_inventory_item("forestmans_shield"))
            if sh_idx is not None:
                game.profile.inventory.equip_slot(sh_idx)
                game._sync_equipped_gear()
                game.inventory_ui.refresh()
                game.update()
                game.profile.inventory.remove_slot(sh_idx)
                game._sync_equipped_gear()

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
            from core.player import front_facing_cam_yaw

            self.assertAlmostEqual(game.cam_rig.yaw_deg, front_facing_cam_yaw(game.player.facing_deg), places=4)
            game.update()

            # 4. Enter Smuggler's Grotto, Shattered Keep, The Ossuary, and Forsaken Chapel
            #    (verifies Barnacled Hulk/Sea Hag, Banner Shaman/Keep Sapper, Petrified Golem/Dread Skull,
            #     and Candelabra Wraith/Sconce-Crawler/Waxen Monolith visuals)
            for theme_id in ("smugglers_grotto", "shattered_keep", "the_ossuary", "forsaken_chapel"):
                dng = game._get_dungeon(theme_id)
                sanctum_id = next((rm.room_id for rm in dng.rooms if rm.archetype == "sun_sanctum"), 0)
                if theme_id == "forsaken_chapel":
                    # Also visit an obelisk room to verify The Waxen Monolith 3D monument & flames
                    ob_id = next((rm.room_id for rm in dng.rooms if rm.center_feature == "obelisk"), None)
                    if ob_id is not None:
                        game.enter_tomb(room_id=ob_id, theme=theme_id)
                        self.assertEqual(game.current_zone, "tomb")
                        game.update()
                        game._transition_tomb_room(sanctum_id, entry_dir="S")
                    else:
                        game.enter_tomb(room_id=sanctum_id, theme=theme_id)
                else:
                    # Enter directly into sanctum_id so Room 0 is not built and immediately discarded
                    game.enter_tomb(room_id=sanctum_id, theme=theme_id)
                self.assertEqual(game.current_zone, "tomb")
                game.combat.room_entry_grace_timer = 0.0
                for m in game.tomb_scene.active_spec.monsters:
                    m.engaged = True
                for _ in range(3):
                    game.update()
                game.exit_tomb()
                game.update()

            # 5. Enter Sunken Bell-Shrine, ride the shaft elevator down to Sunken Undercroft, enter Desecrated Fane & return!
            game.enter_interior("bell_shrine")
            self.assertEqual(game.current_zone, "bell_shrine")
            game.bell_shrine_scene.ring_bell()
            game.bell_shrine_data.start_elevator()
            # Tick through 20s departure, deep granite shaft scroll, and arrival in Sunken Undercroft
            for _ in range(4):
                game.bell_shrine_data.tick_elevator(5.1)
                game.update()
            self.assertEqual(game.bell_shrine_data.level, "lower")
            self.assertFalse(game.bell_shrine_data.is_riding_elevator)
            # Fast travel is blocked deep underground in Sunken Undercroft and Desecrated Fane!
            self.assertIsNotNone(game.fast_travel_blocked_reason())
            self.assertIsNotNone(game.portal_blocked_reason())  # Wizard's Portal has no gate override (yet)
            game.fast_travel("mesa")
            self.assertEqual(game.current_zone, "bell_shrine")
            # Enter Desecrated Fane directly at its Sanctum from Sunken Undercroft, verify fast travel blocked & return
            fane_dng = game._get_dungeon("desecrated_fane")
            fane_sanctum = next((rm.room_id for rm in fane_dng.rooms if rm.archetype == "sun_sanctum"), 0)
            game.enter_tomb(room_id=fane_sanctum, theme="desecrated_fane")
            self.assertEqual(game.current_zone, "tomb")
            self.assertIsNotNone(game.fast_travel_blocked_reason())
            game.update()
            game.exit_tomb()
            self.assertEqual(game.current_zone, "bell_shrine")
            self.assertEqual(game.bell_shrine_data.level, "lower")
            # Back in Upper Belfry, fast travel cleanly unwinds to the chosen overworld biome!
            from world.overworld_data import FAST_TRAVEL_SPOTS

            game.bell_shrine_data.reset_to_upper()
            self.assertIsNone(game.fast_travel_blocked_reason())
            game.fast_travel("mesa")
            self.assertEqual(game.current_zone, "overworld")
            self.assertFalse(game.zones.is_scene_loaded("bell_shrine"))
            mesa_spot = FAST_TRAVEL_SPOTS["mesa"]
            self.assertAlmostEqual(game.player.x, mesa_spot.x, delta=1.5)
            self.assertAlmostEqual(game.player.z, mesa_spot.z, delta=1.5)
            game.update()

            # Crownwatch Catacombs: enter Castle (verifying lazy load + unload), enter Undercroft gate, render Dweller room & return
            self.assertFalse(game.zones.is_scene_loaded("castle"))
            game.enter_castle()
            self.assertEqual(game.current_zone, "castle")
            self.assertTrue(game.zones.is_scene_loaded("castle"))
            cat_dng = game._get_dungeon("crownwatch_catacombs")
            dweller_room = next(
                (rm.room_id for rm in cat_dng.rooms if any(m.species_id == "dweller" for m in rm.monsters)), 1
            )
            game.enter_tomb(room_id=dweller_room, theme="crownwatch_catacombs")
            self.assertEqual(game.current_zone, "tomb")
            self.assertIsNotNone(game.fast_travel_blocked_reason())
            self.assertIsNotNone(game.portal_blocked_reason())
            game.update()
            game.exit_tomb()
            self.assertEqual(game.current_zone, "castle")
            self.assertTrue(game.zones.is_scene_loaded("castle"))
            game.update()
            game.exit_interior("castle")
            self.assertFalse(game.zones.is_scene_loaded("castle"))

            # 5b. Enter Astral Realm, render MachineElfVisual, exercise Archmage's Stop (HUD + 3D frozen clocks) & Wizard's Unwind
            from assets.magic import SPELL_CATALOG
            from ui.inventory_ui import _build_item_icon
            from ursina import Entity, destroy

            icon_probe = Entity()
            _build_item_icon(icon_probe, "analog_clock")
            destroy(icon_probe)

            astral_dng = game._get_dungeon("astral_realm")
            elf_room_id = next(
                rm.room_id for rm in astral_dng.rooms if any(m.species_id == "machine_elf" for m in rm.monsters)
            )
            game.enter_tomb(room_id=elf_room_id, theme="astral_realm")
            self.assertEqual(game.current_zone, "tomb")
            game.tomb_dungeon.record_room_transition(0, "N", elf_room_id)
            game.combat.room_entry_grace_timer = 0.0
            elf_mob = next(m for m in game.tomb_scene.active_spec.monsters if m.species_id == "machine_elf")
            elf_mob.apply_stop(5.0)
            game.player_effects.apply_spell(SPELL_CATALOG["archmage_stop"], caster_name="Machine Elf")
            self.assertTrue(game.player_effects.is_stopped)
            self.assertIsNotNone(game.fast_travel_blocked_reason())
            for _ in range(3):
                game.update()
            game.player_effects.counter_time_stop("smoke_ally")
            self.assertFalse(game.player_effects.is_stopped)
            uw_res = game.tomb_dungeon.unwind_room(game.tomb_scene.current_room_id)
            self.assertIsNotNone(uw_res)
            game._apply_unwind_result(uw_res)
            self.assertEqual(game.tomb_scene.current_room_id, 0)
            game.update()
            game.exit_tomb()
            self.assertEqual(game.current_zone, "overworld")
            from core.player import front_facing_cam_yaw

            self.assertAlmostEqual(game.cam_rig.yaw_deg, front_facing_cam_yaw(game.player.facing_deg), places=4)
            game.update()

            # 5b-ii. Wizard's Portal: swirl first, then the party lands mid-aisle in Crownwatch Temple (from outdoors
            # and from another interior); it refuses to open when already inside the temple.
            from world.temple_data import TEMPLE_PORTAL_SPAWN

            for start_zone in ("overworld", "tavern"):
                if start_zone == "tavern":
                    game.enter_tavern()
                    self.assertEqual(game.current_zone, "tavern")
                self.assertIsNone(game.portal_blocked_reason())
                game.combat_vis.spawn_portal_swirl(game.player.x, game.player.y, game.player.z)
                game._begin_portal_teleport()
                self.assertIsNotNone(game.portal_blocked_reason())  # already unfolding
                game._update_portal_teleport(0.2)
                self.assertNotEqual(game.current_zone, "temple")  # still swirling
                game._update_portal_teleport(5.0)
                self.assertEqual(game.current_zone, "temple")
                self.assertAlmostEqual(game.player.x, TEMPLE_PORTAL_SPAWN[0], delta=0.5)
                self.assertAlmostEqual(game.player.z, TEMPLE_PORTAL_SPAWN[1], delta=0.5)
                self.assertIsNotNone(game.portal_blocked_reason())  # already in the temple
                for _ in range(3):
                    game.update()
                game.exit_temple()
                self.assertEqual(game.current_zone, "overworld")
                game.update()

            # 5c. Campfire Cooking: [F] at a campfire opens the 5-slot window, pack transfers work, cancel restores the pack
            from assets.items.cooking_items import add_ingredient_to_inventory
            from assets.items import make_inventory_item as _mk_item

            game.current_zone = "overworld"
            cfx, _cfy, cfz = game.world_data.campfires[0]
            game.player.x, game.player.z = cfx + 1.0, cfz
            ix_cf = game._resolve_interaction(include_professions=True)
            self.assertEqual(ix_cf.kind, "campfire")
            # The starter pack can be full of gear; free room so the ingredient adds below cannot fail.
            _inv = game.profile.inventory
            for _i in range(_inv.active_bag.base_capacity - 1, -1, -1):
                if sum(1 for _j in range(_inv.active_bag.base_capacity) if _inv.get_slot(_j) is None) >= 4:
                    break
                _it = _inv.get_slot(_i)
                if _it is not None and not _it.equipped and not _it.item_id.startswith("ing_") and _it.item_id != "pot_minor_healing_d":
                    _inv.active_bag.remove(_i)
            self.assertTrue(add_ingredient_to_inventory(game.profile.inventory, "moonlight_carp", 1))
            self.assertTrue(add_ingredient_to_inventory(game.profile.inventory, "desert_rosemary", 2))
            game._handle_contextual_action()
            self.assertTrue(game.cooking_ui.is_open)
            self.assertTrue(game.inventory_ui.is_open)

            def _pack_slot(item_id: str) -> int:
                inv = game.profile.inventory
                return next(i for i in range(inv.capacity) if (it := inv.get_slot(i)) is not None and it.item_id == item_id)

            self.assertTrue(game.cooking_ui.receive_from_player_slot(_pack_slot("ing_moonlight_carp")))
            self.assertTrue(game.cooking_ui.receive_from_player_slot(_pack_slot("ing_desert_rosemary")))
            self.assertTrue(game.cooking_ui.receive_from_player_slot(_pack_slot("ing_desert_rosemary")))
            game.profile.inventory.add_item(_mk_item("pot_minor_healing_d"))
            self.assertFalse(game.cooking_ui.receive_from_player_slot(_pack_slot("pot_minor_healing_d")))
            self.assertEqual(game.cooking_ui.contents(), {"moonlight_carp": 1, "desert_rosemary": 2})
            game.update()
            self.assertNotIn("combination", game.cooking_ui._recipe_line.text)
            self.assertFalse(game.cooking_ui.toggle_lock())  # unlocked -> draggable (False == not locked)
            game.cooking_ui.toggle_lock()
            game.handle_input("escape")  # cancel returns every placed ingredient
            self.assertFalse(game.cooking_ui.is_open)
            self.assertEqual(game.cooking_ui.contents(), {})
            self.assertEqual(game.profile.inventory.get_slot(_pack_slot("ing_desert_rosemary")).quantity, 2)
            game._handle_contextual_action()
            for _ in range(2):
                game.cooking_ui.receive_from_player_slot(_pack_slot("ing_desert_rosemary"))
            game.cooking_ui.receive_from_player_slot(_pack_slot("ing_moonlight_carp"))
            game.cooking_ui.do_cook()
            self.assertEqual(game.cooking_ui.contents(), {})
            self.assertTrue(game.cooking_ui.last_result_text)
            game.catch_book.open_book("cooking")
            self.assertEqual(len(game.catch_book._active_catalog), 56)
            game.catch_book.update(0.016, 1.0)
            from ursina import camera as _u_cam
            self.assertGreater(_u_cam.rotation_x, 30.0)
            game.catch_book.set_tab("fishing")
            game.catch_book.update(0.016, 1.0)
            self.assertAlmostEqual(_u_cam.rotation_x, 0.0, places=2)
            game.catch_book.close_book()
            game.cooking_ui.close()

            # 5d. Campfire Alchemy: the same window switches to the alembic; brew, drink with cooldown, Catch Book tab [5]
            from assets.professions import alchemy as _alch

            for rid, n in (("rg_empty_vial", 3), ("rg_honeycomb", 3), ("rg_spring_water", 1)):
                game.profile.inventory.add_item(_mk_item(rid, quantity=n))
            game._handle_contextual_action()
            self.assertTrue(game.cooking_ui.is_open)
            game.handle_input("tab")
            self.assertEqual(game.cooking_ui.mode, "alchemy")
            self.assertFalse(game.cooking_ui.receive_from_player_slot(_pack_slot("rg_empty_vial")))  # vials are automatic
            self.assertFalse(game.cooking_ui.receive_from_player_slot(_pack_slot("pot_minor_healing_d")))
            for _ in range(2):
                self.assertTrue(game.cooking_ui.receive_from_player_slot(_pack_slot("rg_honeycomb")))
            self.assertTrue(game.cooking_ui.receive_from_player_slot(_pack_slot("rg_spring_water")))
            game.update()
            self.assertIn("Vigor", game.cooking_ui._chance_line.text)
            game.cooking_ui.do_brew()
            self.assertEqual(game.cooking_ui.alchemy_contents()[0], {})
            self.assertTrue(game.cooking_ui.last_result_text.startswith("Brewed"))
            brewed = [it for it in game.profile.inventory.active_bag.slots if it is not None and it.item_id.startswith("pot_")]
            self.assertTrue(brewed or "spoiled" in game.cooking_ui.last_result_text)
            game.cooking_ui.close()
            if brewed:
                game.profile.inventory.add_item(_mk_item("pot_hush_draught_d"))
                game._on_inventory_consume(_pack_slot("pot_hush_draught_d"))
                self.assertTrue(game.player_effects.is_invisible)
                self.assertGreater(game.player_effects.cooldown_remaining("brew"), 0.0)
                game.profile.inventory.add_item(_mk_item("pot_hush_draught_d"))
                game._on_inventory_consume(_pack_slot("pot_hush_draught_d"))  # blocked by the cooldown: potion stays in the pack
                self.assertTrue(any(it is not None and it.item_id == "pot_hush_draught_d" for it in game.profile.inventory.active_bag.slots))
                game.update()
            game.catch_book.open_book("alchemy")
            self.assertEqual(len(game.catch_book._active_catalog), len(_alch.POTION_CATALOG))
            game.catch_book.update(0.016, 1.0)
            game.catch_book.move_selection(1)
            game.catch_book.close_book()
            # Clean up alchemy test items/effects on the shared `--no-save` profile before subsequent smoke tests.
            game.player_effects.active.clear()
            bag = game.profile.inventory.active_bag
            for idx, it in enumerate(list(bag.slots)):
                if it is not None and it.item_id.startswith(("pot_", "rg_")):
                    bag.remove(idx)
            game.profile.professions.pop("alchemy", None)
            for key in [k for k in game.profile.catalog if k.startswith("pot_")]:
                del game.profile.catalog[key]
            game.profile.get_profession("alchemy")

            # 6. Escape opens Exit Confirmation modal instead of quitting immediately; N/Escape cancels cleanly
            self.assertFalse(game.show_exit_confirm)
            game.handle_input("escape")
            self.assertTrue(game.show_exit_confirm)
            self.assertTrue(game.exit_confirm_root.enabled)
            game.update()
            game.handle_input("n")
            self.assertFalse(game.show_exit_confirm)
            self.assertFalse(game.exit_confirm_root.enabled)

            # 6b. Dropping a pack item into the world asks "Throw away?"; Yes destroys it, No keeps it
            from core.inventory import InventoryItem as _InvItem

            inv = game.profile.inventory
            probe = _InvItem(item_id="discard_probe", name="Discard Probe", icon_key="generic")
            if True:
                slot = inv.add_item(probe)
                self.assertIsNotNone(slot)
                self.assertTrue(game._request_discard(inv, slot))
                self.assertTrue(game.discard_modal.is_open)
                game.update()
                game.handle_input("n")
                self.assertFalse(game.discard_modal.is_open)
                self.assertIs(inv.get_slot(slot), probe)
                self.assertTrue(game._request_discard(inv, slot))
                game.handle_input("y")
                self.assertFalse(game.discard_modal.is_open)
                self.assertIsNone(inv.get_slot(slot))

            # 6c. Starting a Commission first shows a yes/no description; No does nothing, Yes places the order
            apothecary = next(n for n in game.world_data.overworld_npcs if n.npc_id == "merchant_mireille")
            game._active_merchant = apothecary
            game.profile.currency.add(5000)
            wo = game.profile.emergence.work_orders
            wo.orders.clear()
            game._handle_active_merchant_order()
            self.assertTrue(game.side_job_modal.is_open)
            self.assertEqual(len(wo.orders), 0)
            game.update()
            game.handle_input("n")
            self.assertFalse(game.side_job_modal.is_open)
            self.assertEqual(len(wo.orders), 0)
            game._handle_active_merchant_order()
            game.handle_input("y")
            self.assertFalse(game.side_job_modal.is_open)  # items missing -> toast, but the dialog came first
            wo.orders.clear()
            game._active_merchant = None

            # 7. Exercise vendor bulk-purchase quantity UI (#146),
            #    animated /sit (auto-sheath) + /bow + /wave emotes (#161), and Pinecrest Inn / Temple interiors (#160, #162)
            mireille = next(n for n in game.world_data.overworld_npcs if n.npc_id == "merchant_mireille")
            game._active_merchant = mireille
            game.profile.currency.add(5000)
            game._open_active_merchant_shop()
            pot_idx = next(
                i for i, it in enumerate(game.merchant_shop_ui.stock)
                if it is not None and it.item_id == "pot_minor_healing_d"
            )
            game.merchant_shop_ui._open_confirm(pot_idx)
            self.assertTrue(game.merchant_shop_ui._confirm_root.enabled)
            self.assertTrue(game.merchant_shop_ui._qty_root.enabled)
            game.merchant_shop_ui._step_confirm_qty(1)
            game.merchant_shop_ui._step_confirm_qty(1)
            self.assertEqual(game.merchant_shop_ui._qty_selector.value, 3)
            game.update()
            game.merchant_shop_ui._execute_confirm_purchase()
            game.merchant_shop_ui.close()

            # Animated /sit sheaths drawn weapon immediately; /bow and /wave animate cleanly (#161, #168)
            from assets.items import make_inventory_item
            from assets.weapons import weapon_from_inventory_item
            from core.chat_commands import WAVE_2H_SHEATH_DURATION, WAVE_2H_TOTAL_DURATION, WAVE_DURATION

            game.combat.set_equipped_weapon(weapon_from_inventory_item(make_inventory_item("short_sword")))
            game.combat_vis.set_equipped_weapon("short_sword")
            game._sync_player_weapon_grip()

            game.cam_rig.mode_idx = 0  # isometric (only mode)
            game.combat.weapon_drawn = True
            game.player.grounded = True
            game.player.in_water = False
            game._submit_chat_input("/sit")
            self.assertFalse(game.combat.weapon_drawn)
            self.assertEqual(game.player.active_emote, "sit")
            game.update()
            game._submit_chat_input("/bow")
            game.update()

            # (#168) 1H drawn weapon stays in the waving right hand and moves overhead with the wave animation
            game.combat.unsheath_weapon()
            game._submit_chat_input("/wave")
            self.assertTrue(game.combat.weapon_drawn)
            self.assertFalse(game.player.wave_two_handed_sequence)
            game.player.emote_timer = WAVE_DURATION * 0.275
            game.player._sync_transforms()
            game.update()
            self.assertTrue(game.combat_vis.sword_pivot.enabled)
            self.assertIs(game.combat_vis.sword_pivot.parent, game.player.arm_r_piv)
            pos_wave_a = game.combat_vis.sword_pivot.getPos(game.player.root)
            self.assertGreater(float(pos_wave_a.y), 1.05)
            game.player.emote_timer = WAVE_DURATION * 0.425
            game.player._sync_transforms()
            game.update()
            pos_wave_b = game.combat_vis.sword_pivot.getPos(game.player.root)
            self.assertGreater(abs(float(pos_wave_b.x) - float(pos_wave_a.x)), 0.15)
            game.player.clear_emote()
            game.update()
            self.assertIs(game.combat_vis.sword_pivot.parent, game.combat_vis.world_root)

            # Held weapon carry angles: staves upright (like Fennick), 1H swords & dual-wield angled upward (no ground clip)
            game.combat.set_equipped_weapon(weapon_from_inventory_item(make_inventory_item("longsword")))
            game.combat_vis.set_equipped_weapon("longsword")
            game.combat.unsheath_weapon()
            game._sync_player_weapon_grip()
            game.update()
            self.assertLessEqual(float(game.combat_vis.sword_pivot.rotation_x), -10.0)
            self.assertGreaterEqual(float(game.combat_vis.sword_pivot.rotation_x), -35.0)

            game.combat.set_equipped_weapon(weapon_from_inventory_item(make_inventory_item("simple_wooden_staff")))
            game.combat_vis.set_equipped_weapon("simple_wooden_staff")
            game._sync_player_weapon_grip()
            game.update()
            self.assertLessEqual(float(game.combat_vis.sword_pivot.rotation_x), -80.0)

            game.combat.set_equipped_weapon(weapon_from_inventory_item(make_inventory_item("twin_daggers")))
            game.combat_vis.set_equipped_weapon("twin_daggers")
            game._sync_player_weapon_grip()
            game.update()
            self.assertLess(float(game.combat_vis.sword_pivot.rotation_x), 0.0)
            self.assertLess(float(game.combat_vis.offhand_pivot.rotation_x), 0.0)

            # (#168) 2H drawn weapon sheaths first, hides during empty-handed wave, then unsheaths back to 2H grip
            game.combat.set_equipped_weapon(weapon_from_inventory_item(make_inventory_item("zweihander")))
            game.combat_vis.set_equipped_weapon("zweihander")
            game.combat.unsheath_weapon()
            game._sync_player_weapon_grip()
            game.update()
            self.assertTrue(game.player.two_handed_grip)
            self.assertLessEqual(float(game.combat_vis.sword_pivot.rotation_x), -85.0)

            game._submit_chat_input("/wave")
            self.assertFalse(game.combat.weapon_drawn)
            self.assertTrue(game.player.wave_two_handed_sequence)
            # Sheath sweep visible at start
            game.player.emote_timer = 0.12
            game.player._sync_transforms()
            game.update()
            self.assertTrue(game.combat_vis.sword_pivot.enabled)
            # Hidden during active empty-handed wave
            game.player.emote_timer = WAVE_2H_SHEATH_DURATION + WAVE_DURATION * 0.45
            game.player._sync_transforms()
            game.update()
            self.assertFalse(game.combat_vis.sword_pivot.enabled)
            # Unsheath sweep visible near end
            game.player.emote_timer = WAVE_2H_SHEATH_DURATION + WAVE_DURATION + 0.12
            game.player._sync_transforms()
            game.update()
            self.assertTrue(game.combat_vis.sword_pivot.enabled)
            # Completion restores weapon_drawn=True and two_handed_grip=True
            game.player.emote_timer = WAVE_2H_TOTAL_DURATION - 0.01
            game.player.update_physics(0.03, 0.0, 0.0, game.cam_rig.yaw_deg, False, False)
            game.update()
            self.assertIsNone(game.player.active_emote)
            self.assertFalse(game.player.wave_two_handed_sequence)
            self.assertTrue(game.combat.weapon_drawn)
            self.assertTrue(game.player.two_handed_grip)
            self.assertTrue(game.combat_vis.sword_pivot.enabled)

            # Already-sheathed 2H weapon stays sheathed after /wave
            game.combat.sheath_weapon()
            game._submit_chat_input("/wave")
            self.assertFalse(game.player.wave_two_handed_sequence)
            game.player.clear_emote()
            self.assertFalse(game.combat.weapon_drawn)

            # /bow with a drawn weapon: sheath -> bow -> unsheath back to original grip; sheathed stays sheathed
            from core.chat_commands import BOW_DURATION

            game.combat.unsheath_weapon()
            game._sync_player_weapon_grip()
            game._submit_chat_input("/bow")
            self.assertFalse(game.combat.weapon_drawn)
            self.assertTrue(game.player.bow_sheath_sequence)
            game.update()
            self.assertFalse(game.combat_vis.sword_pivot.enabled)
            game.player.emote_timer = BOW_DURATION - 0.01
            game.player.update_physics(0.03, 0.0, 0.0, game.cam_rig.yaw_deg, False, False)
            game.update()
            self.assertIsNone(game.player.active_emote)
            self.assertFalse(game.player.bow_sheath_sequence)
            self.assertTrue(game.combat.weapon_drawn)
            self.assertTrue(game.player.two_handed_grip)
            game.combat.sheath_weapon()
            game._submit_chat_input("/bow")
            self.assertFalse(game.player.bow_sheath_sequence)
            game.player.clear_emote()
            self.assertFalse(game.combat.weapon_drawn)

            # Restore equipped weapon from profile
            game._sync_equipped_gear()
            game.combat.unsheath_weapon()
            game.update()

            # Pinecrest Inn & Crownwatch Temple interiors build & tick cleanly (Crownwatch Castle verified in step 5)
            from core.player import front_facing_cam_yaw

            for int_zone in ("tavern", "temple"):
                self.assertFalse(game.zones.is_scene_loaded(int_zone))
                game.enter_interior(int_zone)
                self.assertEqual(game.current_zone, int_zone)
                self.assertTrue(game.zones.is_scene_loaded(int_zone))
                game.update()
                if int_zone == "tavern":
                    tav_scene = game.zones.get_scene("tavern")
                    vis_geoms = sum(
                        1 for g in tav_scene.root.findAllMatches("**/+GeomNode") if not g.isHidden()
                    )
                    self.assertLess(vis_geoms, 300, f"Pinecrest Inn GeomNodes regressed: {vis_geoms}")
                    self.assertEqual(
                        sum(len(h.findAllMatches("**/+GeomNode")) for _, h in tav_scene._door_pivots),
                        len(tav_scene._door_pivots),
                    )
                game.exit_interior()
                self.assertFalse(game.zones.is_scene_loaded(int_zone))

            # Chat tabs must never bleed text from another tab (stale lines after a tab switch)
            vis = game.mmo_vis
            vis.sim.push_dialogue(sender="Zed", biome="Mesa", text="bleedcheck dialogue line", rgb=(230, 230, 230))
            vis.sim.push_dialogue(sender="Bryn", biome="Mesa", text="bleedcheck economy line", is_economy=True)
            vis.sim.push_combat("bleedcheck combat line")
            for tab in ("all", "dialogue", "economy", "combat", "all", "economy", "combat", "dialogue"):
                vis.set_chat_tab(tab)
                shown = [t.text for t in vis.chat_lines if t.text]
                if tab == "combat":
                    self.assertFalse(any("bleedcheck dialogue" in x for x in shown))
                    self.assertFalse(any("bleedcheck economy" in x for x in shown))
                    self.assertTrue(any("bleedcheck combat" in x for x in shown))
                elif tab == "economy":
                    self.assertFalse(any("bleedcheck combat" in x for x in shown))
                    self.assertFalse(any("bleedcheck dialogue" in x for x in shown))
                    self.assertTrue(any("bleedcheck economy" in x for x in shown))
                elif tab == "dialogue":
                    self.assertFalse(any("bleedcheck combat" in x for x in shown))
                    self.assertTrue(any("bleedcheck dialogue" in x for x in shown))
                    self.assertTrue(any("bleedcheck economy" in x for x in shown))
                else:
                    self.assertTrue(any("bleedcheck combat" in x for x in shown))
                    self.assertTrue(any("bleedcheck dialogue" in x for x in shown))
                    self.assertTrue(any("bleedcheck economy" in x for x in shown))
                self.assertAlmostEqual(game.cam_rig.yaw_deg, front_facing_cam_yaw(game.player.facing_deg), places=4)
                game.update()

            # [H] opens the Realm Almanac & Homestead Tracker (not the Help overlay); [?] toggles Help.
            self.assertFalse(game.almanac_ui.is_open)
            self.assertFalse(game.show_help)
            game.handle_input("h")
            self.assertTrue(game.almanac_ui.is_open)
            self.assertFalse(game.show_help)
            first_tab = game.almanac_ui.tab
            game.handle_input("tab")
            self.assertNotEqual(game.almanac_ui.tab, first_tab)
            game.handle_input("h")
            self.assertFalse(game.almanac_ui.is_open)
            game.handle_input("?")
            self.assertTrue(game.show_help)
            self.assertFalse(game.almanac_ui.is_open)
            game.handle_input("?")
            self.assertFalse(game.show_help)


def load_tests(
    loader: unittest.TestLoader,
    standard_tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    """Run `TestOffscreenStartupSmoke` first on the fresh boot, then local `TestCase`s and `test_*_smoke.py` suites.

    The story quest smoke test is a separate script, run by naming it on its own.
    """
    import importlib
    from pathlib import Path
    import sys

    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(TestOffscreenStartupSmoke))
    this_mod = sys.modules[__name__]
    for obj in vars(this_mod).values():
        if (
            isinstance(obj, type)
            and issubclass(obj, unittest.TestCase)
            and obj is not unittest.TestCase
            and obj is not TestOffscreenStartupSmoke
        ):
            suite.addTests(loader.loadTestsFromTestCase(obj))
    if pattern is not None:  # `unittest discover` already collects the other smoke modules itself
        return suite
    tests_dir = Path(__file__).resolve().parent
    for path in sorted(tests_dir.glob("test_*_smoke.py")):
        if path.stem == "test_story_quests_smoke":
            continue
        mod = importlib.import_module(f"tests.{path.stem}")
        suite.addTests(loader.loadTestsFromModule(mod))
    return suite


class TestReviveHaloSmoke(unittest.TestCase):
    def test_aldric_revival_crowns_the_mercenary_until_it_fades(self) -> None:
        from core import merc_roster

        _app, game = get_shared_offscreen_game()
        saved_roster = dict(game.profile.merc_roster)
        saved_coin = game.profile.currency.total_copper
        try:
            game.modals.close_all()
            game.enter_temple()
            self.assertTrue(game._hire_mercenary_contract("merc_barbarian", free=True)[0])
            game._on_merc_fallen(game.active_mercenary)
            game.profile.currency.add(100_000)
            game._revive_merc("merc_barbarian")
            merc = game.active_mercenary
            self.assertFalse(merc_roster.is_fallen(game.profile.merc_roster, "merc_barbarian"))
            game.update()
            visual = game.combat_vis._monster_visuals[merc.id]
            self.assertIsNotNone(visual._revive_halo)
            game.combat_vis._sync_revive_halo(merc, visual, 10.0)
            self.assertIsNone(visual._revive_halo)
            self.assertNotIn(merc.id, game.combat_vis._revive_halos)
        finally:
            merc = game.active_mercenary
            if merc is not None and merc in game.active_monsters:
                game.active_monsters.remove(merc)
            game.active_mercenary = None
            game.profile.mercenary_data = None
            game.profile.merc_roster.clear()
            game.profile.merc_roster.update(saved_roster)
            game.profile.currency.total_copper = saved_coin
            game.exit_temple()


if __name__ == "__main__":
    unittest.main()
