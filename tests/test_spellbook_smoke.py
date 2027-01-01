"""Offscreen smoke test: reading a Spell Page, the spellbook window, and casting from a hotkey.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_spellbook_smoke.py
"""
from __future__ import annotations

import dataclasses
import unittest


class TestSpellbookSmoke(unittest.TestCase):
    def test_read_page_open_book_and_cast_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse, window
        from assets.items import make_inventory_item
        from assets.items.alchemy_items import alchemy_item_catalog
        from core import spellbook as sb
        from ui.spell_bar_ui import PANEL_W
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        book = game.profile.spellbook
        saved = book.to_dict()
        slots = game.profile.action_bar
        saved_slots = slots.to_dict()
        saved_hud = dict(game.profile.hud_positions)

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            try:
                book.load_dict(None)
                slots.load_dict(None)
                game.modals.close_all()
                game.handle_input("l")  # blank book opens cleanly
                self.assertTrue(game.spellbook_ui.is_open)
                game.update()
                game.handle_input("escape")
                self.assertFalse(game.spellbook_ui.is_open)

                inv = game.profile.inventory
                page = inv.add_item(make_inventory_item("page_apprentice_bless"))
                self.assertIsNotNone(page)
                slot = next(i for i, it in enumerate(inv.active_bag.slots) if it is not None and it.item_id == "page_apprentice_bless")
                game.inventory_ui.open()
                game._on_inventory_consume(slot)
                game.inventory_ui.close()
                self.assertTrue(book.knows("apprentice_bless"))
                self.assertIsNone(inv.get_slot(slot))

                for sid in sb.LEARNABLE_SPELL_IDS:
                    book.learn(sid)
                game.handle_input("l")
                ui = game.spellbook_ui
                for _ in range(ui.spread_count):
                    ui.hovered = next(c["sid"] for c in ui._cells if c["sid"])
                    ui.refresh()
                    game.update()
                    game.handle_input("scroll down")
                ui.turn(-99)
                ui.hovered = "apprentice_bless"
                game.handle_input("2")
                self.assertEqual(slots.slots[1], "spell:apprentice_bless")
                game.handle_input("l")

                game.combat.player_stats = dataclasses.replace(game.combat.player_stats, magic=40)
                before = book.entry("apprentice_bless").charges
                game.combat.cooldown_timer = game.combat.spell_cd_timer = 0.0
                game.handle_input("2")
                self.assertEqual(book.entry("apprentice_bless").charges, before - 1)
                game.update()

                # the tenth slot is on the 0 key, both for assigning and for casting
                game.handle_input("l")
                ui.hovered = "apprentice_bless"
                game.handle_input("0")
                self.assertEqual((slots.slots[1], slots.slots[9]), ("", "spell:apprentice_bless"))
                game.handle_input("l")
                before = book.entry("apprentice_bless").charges
                game.combat.cooldown_timer = game.combat.spell_cd_timer = 0.0
                game.handle_input("0")
                self.assertEqual(book.entry("apprentice_bless").charges, before - 1)
                slots.clear(9)

                # action bar: drag from the book, swap, drag off, click to cast
                bar = game.spell_bar_ui
                centre = lambda i: (bar.root.x + bar._slots[i]["x"], bar.root.y)
                game.handle_input("l")
                slots.clear(3)
                slots.clear(4)
                bar.begin_drag("apprentice_bless")
                bar.move(*centre(3))
                bar.release(*centre(3))
                self.assertEqual(slots.slots[3], "spell:apprentice_bless")
                game.handle_input("l")
                for drop in (centre(4), (0.0, 0.2)):  # locked: no swapping, no dragging off
                    bar.press(*centre(3))
                    bar.move(*drop)
                    bar.release(*drop)
                    self.assertEqual((slots.slots[3], slots.slots[4]), ("spell:apprentice_bless", ""))
                bar.toggle_lock()
                self.assertTrue(bar.press(*centre(3)))
                bar.move(*centre(4))
                bar.release(*centre(4))
                self.assertEqual((slots.slots[3], slots.slots[4]), ("", "spell:apprentice_bless"))
                before = book.entry("apprentice_bless").charges
                game.combat.cooldown_timer = game.combat.spell_cd_timer = 0.0
                bar.press(*centre(4))
                bar.release(*centre(4))
                self.assertEqual(book.entry("apprentice_bless").charges, before - 1)
                # right-click a spell slot: aim with the reticle, then left-click the target
                at4 = centre(4)
                before = book.entry("apprentice_bless").charges
                game.combat.cooldown_timer = game.combat.spell_cd_timer = 0.0
                with (
                    patch.object(bar, "is_pointer_over", return_value=True),
                    patch.object(bar, "slot_at", return_value=4),
                ):
                    game.handle_input("right mouse down")
                self.assertEqual(game._pending_spell_target.source_kind, "action_bar")
                self.assertEqual(game.game_cursor.mode, "target")
                self.assertEqual(book.entry("apprentice_bless").charges, before)
                with patch.object(game, "_pick_staff_spell_target", return_value="player"):
                    game.handle_input("left mouse down")
                self.assertIsNone(game._pending_spell_target)
                self.assertEqual(book.entry("apprentice_bless").charges, before - 1)
                # Dispel with nothing targeted: falls on the player only when there is something to remove
                from core.status_effects import apply_status_to_player
                from assets.magic import SPELL_CATALOG

                effects = game.player_effects
                saved_effects = dict(effects.active)
                effects.active.clear()
                slots.slots[2] = "spell:apprentice_dispel"
                full = book.entry("apprentice_dispel").charges
                casts = (lambda: game._use_action_slot(2, clicked=True), lambda: game.handle_input("3"))
                with patch.object(game, "_pick_staff_spell_target", return_value=None):
                    for cast in casts:
                        game.combat.cooldown_timer = game.combat.spell_cd_timer = 0.0
                        cast()
                        self.assertEqual(book.entry("apprentice_dispel").charges, full)
                    for spent, cast in enumerate(casts, start=1):
                        apply_status_to_player(SPELL_CATALOG["adept_hex_of_frailty"], effects)
                        self.assertTrue(effects.has_cleansable())
                        # a cleanse re-syncs the stats, so restore the Magic that Dispel needs
                        game.combat.player_stats = dataclasses.replace(game.combat.player_stats, magic=40)
                        game.combat.cooldown_timer = game.combat.spell_cd_timer = 0.0
                        cast()
                        self.assertFalse(effects.has_cleansable())
                        self.assertEqual(book.entry("apprentice_dispel").charges, full - spent)
                effects.active.clear()
                effects.active.update(saved_effects)
                slots.clear(2)

                bar.press(*at4)
                bar.move(0.0, 0.2)
                bar.release(0.0, 0.2)
                self.assertEqual(slots.slots[4], "")

                # a potion dragged from the pack is used from the bar and stays there when it runs out
                held = {it.item_id for it in inv.active_bag.slots if it is not None}  # the app is shared between tests
                potion = next(i for i, it in alchemy_item_catalog().items() if getattr(it, "heal_hp", 0) > 0 and i not in held)
                inv.add_item(make_inventory_item(potion))
                at = next(i for i, it in enumerate(inv.active_bag.slots) if it is not None and it.item_id == potion)
                with patch.object(bar, "is_pointer_over", return_value=True), patch.object(bar, "slot_at", return_value=0):
                    self.assertTrue(game._on_inventory_drop_outside(at, centre(0)))
                self.assertEqual(slots.slots[0], f"item:{potion}")
                self.assertFalse(game.discard_modal.is_open)
                game.update()
                self.assertEqual(bar._signature[0][1], "1")
                game.combat.hp = 1
                game.handle_input("1")
                self.assertGreater(game.combat.hp, 1)
                game.update()
                self.assertEqual((slots.slots[0], bar._signature[0][1]), (f"item:{potion}", "0"))
                game.handle_input("1")  # none left: silently nothing

                # padlock and grip move the bar; X hides it until the book is opened again
                home = (bar.root.x, bar.root.y)
                grip = (bar.root.x - PANEL_W * 0.5 + 0.012, bar.root.y)
                bar.press(*grip)
                bar.move(grip[0] + 0.2, grip[1] + 0.1)
                bar.release(grip[0] + 0.2, grip[1] + 0.1)
                self.assertAlmostEqual(bar.root.x, home[0] + 0.2)
                self.assertIn("spell_bar", game.profile.hud_positions)
                bar.toggle_lock()
                bar.place(-5.0, home[1])  # a spot saved for a narrower bar is pulled back on screen
                self.assertGreater(bar.root.x - PANEL_W * 0.5, -window.aspect_ratio * 0.5)
                bar.root.x, bar.root.y = home
                bar.hide()
                game.update()
                self.assertFalse(bar.visible)
                game.handle_input("l")
                game.handle_input("l")
                game.update()
                self.assertTrue(bar.visible)
            finally:
                book.load_dict(saved)
                slots.load_dict(saved_slots)
                game.profile.hud_positions = saved_hud
                game.spell_bar_ui.root.position = (*game.spell_bar_ui.DEFAULT_POS, 0.0)
                game.spellbook_ui.close()
                game._sync_character_stats()


if __name__ == "__main__":
    unittest.main()
