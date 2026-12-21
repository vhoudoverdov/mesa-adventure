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
            self.assertEqual(len(game.catch_book._active_catalog), 2)
            game.catch_book.move_selection(1)
            game.catch_book.update(0.016, 2.0)
            self.assertIsNotNone(game.catch_book._pet_rig)
            game.toggle_catch_book()
            game.update()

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


if __name__ == "__main__":
    unittest.main()
