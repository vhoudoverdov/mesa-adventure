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
        from ursina import mouse
        from assets.items import make_inventory_item
        from assets.items.alchemy_items import alchemy_item_catalog
        from core import spellbook as sb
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
                bar.press(*centre(4))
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
                grip = (bar.root.x - 0.165, bar.root.y)
                bar.press(*grip)
                bar.move(grip[0] + 0.2, grip[1] + 0.1)
                bar.release(grip[0] + 0.2, grip[1] + 0.1)
                self.assertAlmostEqual(bar.root.x, home[0] + 0.2)
                self.assertIn("spell_bar", game.profile.hud_positions)
                bar.toggle_lock()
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
