"""Offscreen smoke test: cosmetic familiars in the real game + the Catch Book clearing other UI.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_pets_smoke.py
"""
from __future__ import annotations

import math
import unittest


class TestPetsSmoke(unittest.TestCase):
    def test_summon_follow_dismiss_and_menagerie_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from assets.items import make_inventory_item
        from core.pets import HOVER_MAX_ABOVE_GROUND
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            game.update()
            bag = game.profile.inventory.active_bag
            slots = {}
            for iid in ("truffle_piglet_figurine", "pocket_dragonling_scale"):
                idx = next(i for i, s in enumerate(bag.slots) if s is None)
                bag.slots[idx] = make_inventory_item(iid)
                slots[iid] = idx

            # Click-to-summon: no equip needed, one pet at a time, never occupies a charm slot.
            self.assertTrue(game._on_use_pet_item(slots["truffle_piglet_figurine"]))
            self.assertEqual(game.profile.active_pet, "truffle_piglet")
            self.assertFalse(bag.slots[slots["truffle_piglet_figurine"]].equipped)
            self.assertIsNotNone(game._pet_vis)
            self.assertIn("truffle_piglet", game.profile.pets_discovered)
            for _ in range(5):
                game.update()
            pet = game.pets.pet
            self.assertLess(math.hypot(pet.x - game.player.x, pet.z - game.player.z), 4.0)

            self.assertTrue(game._on_use_pet_item(slots["pocket_dragonling_scale"]))
            self.assertEqual(game.pets.active_pet_id, "pocket_dragonling")
            for _ in range(5):
                game.update()
            pet = game.pets.pet
            self.assertLessEqual(pet.y - pet.ground_y, HOVER_MAX_ABOVE_GROUND + 1e-6)

            # Catch Book Menagerie tab + it clears the pack and buff strips instead of letting them bleed through.
            game.inventory_ui.open()
            game.toggle_catch_book()
            self.assertFalse(game.inventory_ui.is_open)
            self.assertFalse(game.buff_bar_ui.root.enabled)
            game.catch_book.set_tab("pets")
            game.catch_book.update(0.016, 1.0)
            self.assertEqual(len(game.catch_book._active_catalog), 6)
            game.catch_book.move_selection(1)
            game.catch_book.update(0.016, 2.0)
            self.assertIsNotNone(game.catch_book._pet_rig)
            game.toggle_catch_book()
            game.update()

            # A lucky kill drops the Azure Whelp's charm straight into the pack, and it summons like the others.
            from types import SimpleNamespace

            ev = SimpleNamespace(monster_species_id="skeleton", monster_xp_reward=10, target_name="Skeleton",
                                 x=game.player.x, y=game.player.y, z=game.player.z)
            with patch("main.roll_familiar_drop", return_value="azure_whelp_scale"):
                game._maybe_drop_familiar(ev)
            idx = next(i for i, s in enumerate(bag.slots) if s is not None and s.item_id == "azure_whelp_scale")
            self.assertTrue(game._on_use_pet_item(idx))
            self.assertEqual(game.pets.active_pet_id, "azure_whelp")
            for _ in range(5):
                game.update()
            self.assertTrue(game._on_use_pet_item(idx))
            bag.slots[idx] = None
            self.assertTrue(game._on_use_pet_item(slots["pocket_dragonling_scale"]))

            # Dismiss by clicking the active charm again.
            self.assertTrue(game._on_use_pet_item(slots["pocket_dragonling_scale"]))
            self.assertIsNone(game.pets.pet)
            self.assertEqual(game.profile.active_pet, "")
            self.assertIsNone(game._pet_vis)

            # Losing the charm quietly sends the pet home.
            game._on_use_pet_item(slots["truffle_piglet_figurine"])
            bag.slots[slots["truffle_piglet_figurine"]] = None
            game._pet_check_timer = 2.0
            game.update()
            self.assertIsNone(game.pets.pet)
            self.assertEqual(game.profile.active_pet, "")


    def test_catch_book_book_layout_filters_and_navigation(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        cb = game.catch_book
        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            cb.open_book("fishing")
            cb.update(0.016, 1.0)
            n_tiles = sum(1 for t in cb._tiles if t["btn"].enabled)
            self.assertGreater(n_tiles, 5)
            self.assertLessEqual(n_tiles, cb._POOL_TILES)
            # every ribbon shows "<hotkey> <label>" plus its progress
            for key, rb in cb._tab_buttons.items():
                self.assertIn("/", rb.text, key)
            self.assertTrue(cb._tab_outline["fishing"].enabled)

            # Row / step navigation stays inside the visible (filtered) set and never skips into a heading.
            first = cb.selected_idx
            cb.step_selection(1)
            self.assertNotEqual(cb.selected_idx, first)
            cb.step_selection(-1)
            self.assertEqual(cb.selected_idx, first)
            cb.move_selection(1)
            self.assertIn(cb.selected_idx, cb._display)

            # "Missing" filter keeps only undiscovered entries and re-selects into the filtered set; clicking again clears it.
            cb._on_chip("missing")
            self.assertEqual(cb._filter, "missing")
            self.assertTrue(all(not cb._discovered(cb._active_catalog[i]) for i in cb._display))
            self.assertIn(cb.selected_idx, cb._display)
            cb._on_chip("missing")
            self.assertEqual(cb._filter, "all")

            # Zone chip cycles through biome groups then back to All; "All" resets everything.
            zones = list(cb._zones)
            self.assertGreater(len(zones), 1)
            cb._on_chip("zone")
            self.assertEqual(cb._zone, zones[0])
            self.assertTrue(all(cb._group_of(cb._active_catalog[i]) == zones[0] for i in cb._display))
            cb._on_chip("all")
            self.assertIsNone(cb._zone)

            # Tiles carry a real 2D sprite (not a flat colour); undiscovered ones are cached separately as silhouettes.
            shown = [t for t in cb._tiles if t["btn"].enabled]
            self.assertTrue(all(t["swatch"].texture is not None for t in shown))
            self.assertGreater(len(cb._icon_cache), 0)

            # Scrollbar: wheel / arrows / thumb drag move the window without changing the selection, and clamp at both ends.
            cb.set_tab("cooking")
            cb.update(0.016, 1.0)
            self.assertGreater(cb._max_scroll(), 0)
            self.assertTrue(cb._sb_thumb.enabled)
            sel = cb.selected_idx
            top_y = cb._sb_thumb.y
            cb.scroll(1)
            self.assertEqual(cb._layout_scroll, 1)
            self.assertLess(cb._sb_thumb.y, top_y)  # thumb moved down the track
            self.assertEqual(cb.selected_idx, sel)
            cb.scroll(999)
            self.assertEqual(cb._layout_scroll, cb._max_scroll())
            cb.scroll(-999)
            self.assertEqual(cb._layout_scroll, 0)
            cb._scroll_to_fraction(1.0)
            self.assertEqual(cb._layout_scroll, cb._max_scroll())
            cb._scroll_to_fraction(0.0)
            self.assertEqual(cb._layout_scroll, 0)
            # selecting something far away scrolls it back into view
            cb.select(cb._display[-1])  # last tile in reading order (a group far below the fold)
            self.assertGreater(cb._layout_scroll, 0)
            self.assertTrue(any(t["idx"] == cb.selected_idx and t["btn"].enabled for t in cb._tiles))

            # The info card has no bracketed "[... UNLOCKED - Press Tab]" style tags.
            for tab in cb._CATALOG_BY_PROFESSION:
                cb.set_tab(tab)
                for i in range(min(8, len(cb._active_catalog))):
                    cb.select(i)
                    self.assertNotIn("[", cb.card_title.text)
                    self.assertNotIn("UNLOCKED", cb.card_title.text)
            cb.set_tab("fishing")

            # Tiles are clickable and every tab builds a layout without errors.
            slot = next(i for i, t in enumerate(cb._tiles) if t["btn"].enabled and t["idx"] != cb.selected_idx)
            target = cb._tiles[slot]["idx"]
            cb._on_tile(slot)
            self.assertEqual(cb.selected_idx, target)
            for tab in cb._CATALOG_BY_PROFESSION:
                cb.set_tab(tab)
                cb.update(0.016, 1.0)
                self.assertTrue(any(t["btn"].enabled for t in cb._tiles), tab)
            cb.close_book()


if __name__ == "__main__":
    unittest.main()
