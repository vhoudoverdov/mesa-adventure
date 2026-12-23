"""Unit tests for Gear Salvage & Smelting in Forgecraft."""
from __future__ import annotations

import random
import unittest

from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.professions import forgecraft as fc
from assets.professions.core import PlayerProfile
from core.economy import vendor_buy_unit_price, vendor_sell_unit_price


class TestGearSalvage(unittest.TestCase):
    def test_salvage_fighter_caster_and_leather_gear(self) -> None:
        profile = PlayerProfile()
        fighter_id = next(
            k for k, v in ITEM_CATALOG.items()
            if getattr(v, "category", "") == "armor" and getattr(v, "armor_class", "") == "fighter"
        )
        caster_id = next(
            k for k, v in ITEM_CATALOG.items()
            if getattr(v, "category", "") == "armor" and getattr(v, "armor_class", "") == "caster"
        )
        leather_id = next(
            k for k, v in ITEM_CATALOG.items()
            if getattr(v, "category", "") == "armor" and getattr(v, "armor_class", "") == "leather"
        )
        items = [make_inventory_item(iid) for iid in (fighter_id, caster_id, leather_id)]
        for it in items:
            self.assertTrue(fc.is_salvageable(it))

        res = fc.salvage_gear(profile, items, rng=random.Random(7))
        self.assertEqual(res.items_salvaged, 3)
        self.assertGreater(res.xp_gained, 0)
        self.assertGreaterEqual(len(res.outputs), 2)
        for out_id, qty in res.outputs:
            self.assertIsNotNone(get_item(out_id))
            self.assertGreater(qty, 0)

    def test_salvage_is_never_vendor_flippable(self) -> None:
        profile = PlayerProfile()
        profile.get_profession("mining").level = 10
        rng = random.Random(19)
        for item_id, spec in list(ITEM_CATALOG.items())[:80]:
            inv_it = make_inventory_item(item_id, rng=rng)
            if not fc.is_salvageable(inv_it):
                continue
            buy_cost = vendor_buy_unit_price(inv_it)
            res = fc.salvage_gear(profile, [inv_it], rng=rng)
            yield_val = sum(get_item(oid).value_copper * qty for oid, qty in res.outputs)
            self.assertLess(yield_val, buy_cost, f"Salvaging {item_id} yielded {yield_val}c >= buy {buy_cost}c")

    def test_disenchanting_yields_one_essence_tier_per_rarity(self) -> None:
        for rarity, essence in fc.ESSENCE_BY_RARITY.items():
            it = make_inventory_item("short_sword")
            it.equipped, it.rarity, it.roll_quality = False, rarity, 0.2
            self.assertEqual(fc.essence_yield(it), (essence, 1))
            it.roll_quality = 0.9
            self.assertEqual(fc.essence_yield(it), (essence, 1 if rarity == "magic" else 2))
            self.assertTrue(fc.needs_salvage_confirm(it))
            self.assertEqual(fc.salvage_gear(PlayerProfile(), [it]).outputs[0][0], essence)
        plain = make_inventory_item("short_sword")
        plain.equipped, plain.sockets = False, 0
        self.assertIsNone(fc.essence_yield(plain))
        self.assertFalse(fc.needs_salvage_confirm(plain))

    def test_socketed_gems_come_back_and_familiars_are_refused(self) -> None:
        it = make_inventory_item("short_sword")
        it.equipped, it.sockets, it.socketed_gems = False, 3, ["gem_ember_ruby", "gem_ember_ruby", "gem_frost_sapphire"]
        self.assertTrue(fc.needs_salvage_confirm(it))
        outputs = dict(fc.salvage_gear(PlayerProfile(), [it]).outputs)
        self.assertEqual((outputs["gem_ember_ruby"], outputs["gem_frost_sapphire"]), (2, 1))
        self.assertFalse(fc.is_salvageable(make_inventory_item("azure_whelp_scale")))

    def test_disenchanting_bought_gear_never_turns_a_profit(self) -> None:
        profile = PlayerProfile()
        rng = random.Random(3)
        for item_id in ITEM_CATALOG:
            for _ in range(3):
                inv_it = make_inventory_item(item_id, rng=rng)
                inv_it.equipped = False
                if not fc.is_disenchantable(inv_it):
                    continue
                inv_it.roll_quality = 1.0  # the two-essence case
                profile.get_profession("mining").level = 10
                outputs = fc.salvage_outputs(10, [inv_it], rng)
                resale = sum(vendor_sell_unit_price(make_inventory_item(o)) * n for o, n in outputs.items())
                self.assertLess(resale, vendor_buy_unit_price(inv_it), item_id)


class TestLeatherSalvageHides(unittest.TestCase):
    def test_leather_armor_returns_hides_and_bows_do_not(self) -> None:
        leather = next(
            k for k, v in ITEM_CATALOG.items()
            if getattr(v, "category", "") == "armor" and getattr(v, "armor_class", "") == "leather"
        )
        bow = next(k for k, v in ITEM_CATALOG.items() if getattr(v, "subtype", "") == "bow")
        self.assertIn("hide_small_pelt", fc.salvage_outputs(1, [make_inventory_item(leather)], random.Random(3)))
        self.assertNotIn("hide_small_pelt", fc.salvage_outputs(1, [make_inventory_item(bow)], random.Random(3)))


class TestSalvageWindow(unittest.TestCase):
    def test_full_pack_keeps_the_gear(self) -> None:
        from ui.cooking_ui import CookingUI

        profile = PlayerProfile()
        ui = CookingUI.__new__(CookingUI)
        ui.profile = profile
        outputs = {"rg_faded_mote": 1}
        self.assertTrue(ui._outputs_fit(outputs))
        for bag in profile.inventory.bags:
            bag.slots = [s or make_inventory_item("short_sword") for s in bag.slots]
        self.assertFalse(ui._outputs_fit(outputs))


if __name__ == "__main__":
    unittest.main()
