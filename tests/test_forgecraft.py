"""Unit tests for Stashable Minerals and Consumable Forgecraft."""
from __future__ import annotations

import random
import unittest

from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.items.forgecraft_items import (
    ForgeConsumableItem,
    MineralItem,
    add_mineral_to_inventory,
    forgecraft_item_catalog,
    mineral_item_id,
)
from assets.professions import forgecraft as fc
from assets.professions.core import PlayerProfile
from assets.professions.mining import DEPOSIT_TYPES, MINERAL_CATALOG
from core.market import good_for_item
from core.player_effects import PlayerEffectManager


class TestForgecraft(unittest.TestCase):
    def test_all_minerals_are_lazy_stashable_and_map_to_ore(self) -> None:
        cat = forgecraft_item_catalog()
        profile = PlayerProfile()
        for m in MINERAL_CATALOG:
            for shiny in (False, True):
                iid = mineral_item_id(m.id, shiny=shiny)
                self.assertNotIn(iid, ITEM_CATALOG)
                item = get_item(iid)
                self.assertIsInstance(item, MineralItem)
                self.assertIn(iid, cat)
                self.assertEqual(good_for_item(item), "ore")
        ok = add_mineral_to_inventory(profile.inventory, MINERAL_CATALOG[0].id, 3, shiny=False)
        self.assertTrue(ok)
        ok_shiny = add_mineral_to_inventory(profile.inventory, MINERAL_CATALOG[0].id, 1, shiny=True)
        self.assertTrue(ok_shiny)

    def test_every_recipe_is_reachable_and_produces_valid_items(self) -> None:
        by_dep = {}
        for m in MINERAL_CATALOG:
            by_dep.setdefault(m.deposit_type, m.id)

        for recipe in fc.FORGE_RECIPES:
            for dep, _ in recipe.deposits:
                self.assertIn(dep, DEPOSIT_TYPES)
                self.assertIn(dep, by_dep)
            inputs = {mineral_item_id(by_dep[dep]): qty for dep, qty in recipe.deposits}
            if recipe.requires_catalyst:
                inputs[fc.catalyst_item_id(recipe.requires_catalyst)] = 1
            matched = fc.match_forge_recipe(inputs)
            self.assertIsNotNone(matched, f"Recipe {recipe.id} did not match its own inputs")
            m_rec, batches, shiny = matched
            self.assertEqual(m_rec.id, recipe.id)
            self.assertEqual(batches, 1)
            self.assertFalse(shiny)

            # Batch of 3
            batch_inputs = {k: v * 3 for k, v in inputs.items()}
            matched3 = fc.match_forge_recipe(batch_inputs)
            self.assertIsNotNone(matched3)
            self.assertEqual(matched3[1], 3)

            if recipe.kind in ("ammo", "gem"):
                self.assertIsNotNone(get_item(recipe.ammo_item_id))
            else:
                for suffix in ("", "_mw"):
                    iid = f"{recipe.id}{suffix}"
                    self.assertNotIn(iid, ITEM_CATALOG)
                    it = get_item(iid)
                    self.assertIsInstance(it, ForgeConsumableItem)
                    self.assertEqual(good_for_item(it), "steel")
                    fx = it.build_effect()
                    self.assertIsNotNone(fx)
                    mgr = PlayerEffectManager()
                    mgr.apply_potion(fx)
                    self.assertIn(fx.spell_id, mgr.active)

    def test_forge_awards_mining_xp_and_shiny_boosts_masterwork(self) -> None:
        profile = PlayerProfile()
        profile.get_profession("mining").level = 10
        copper_mid = next(m.id for m in MINERAL_CATALOG if m.deposit_type == "copper")
        normal_p = fc.forge_masterwork_chance(1, fc.FORGE_RECIPE_BY_ID["forge_copper_whetstone"], has_shiny=False)
        shiny_p = fc.forge_masterwork_chance(1, fc.FORGE_RECIPE_BY_ID["forge_copper_whetstone"], has_shiny=True)
        self.assertGreater(shiny_p, normal_p)

        res = fc.forge(profile, {mineral_item_id(copper_mid, shiny=True): 4}, rng=random.Random(42))
        self.assertIsNotNone(res.recipe)
        self.assertEqual(res.batches, 2)
        self.assertGreater(res.xp_gained, 0)
        self.assertTrue(profile.get_record(res.recipe.id).discovered)
        self.assertTrue(len(res.outputs) >= 1)
        for out_id, qty in res.outputs:
            inv_item = make_inventory_item(out_id, quantity=qty)
            self.assertEqual(inv_item.quantity, qty)

    def test_crystal_recipes_have_staff_recharge(self) -> None:
        crystals = [r for r in fc.FORGE_RECIPES if r.kind == "crystal"]
        self.assertGreaterEqual(len(crystals), 3)
        for r in crystals:
            normal = get_item(r.id)
            mw = get_item(f"{r.id}_mw")
            self.assertGreater(normal.staff_recharge, 0)
            self.assertGreater(mw.staff_recharge, normal.staff_recharge)


if __name__ == "__main__":
    unittest.main()
