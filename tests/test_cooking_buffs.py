"""Unit tests for Cooking regional Well-Fed utility buffs and Mercenary feeding."""
from __future__ import annotations

import unittest

from assets.items import get_item
from assets.monsters.mercenary import create_mercenary
from assets.professions.cooking import DISH_CATALOG
from core.player_effects import PlayerEffectManager


class TestCookingBuffsAndMercFeeding(unittest.TestCase):
    def test_all_dishes_build_well_fed_buff_and_scale_with_masterwork(self) -> None:
        mgr = PlayerEffectManager()
        for d in DISH_CATALOG:
            normal = get_item(d.id)
            mw = get_item(d.masterwork_item_id)
            self.assertIsNotNone(normal)
            self.assertIsNotNone(mw)
            fx_n = normal.build_effect()
            fx_mw = mw.build_effect()
            self.assertEqual(fx_n.stack_group, "well_fed")
            self.assertEqual(fx_mw.stack_group, "well_fed")
            self.assertGreater(fx_mw.duration_s, fx_n.duration_s)
            mgr.apply_potion(fx_n)
            mgr.apply_potion(fx_mw)
            self.assertIn("well_fed", mgr.active)
            self.assertEqual(mgr.active["well_fed"].duration_s, fx_mw.duration_s)

    def test_mercenary_feed_dish_heals_and_buffs(self) -> None:
        merc = create_mercenary("merc_barbarian", 0.0, 0.0, 0.0, seed=5)
        merc.hp = max(1, merc.max_hp - 15)
        dish = get_item(DISH_CATALOG[0].masterwork_item_id)
        gained, msg = merc.feed_dish(dish)
        self.assertGreater(gained, 0)
        self.assertIn("Well-Fed", msg)
        self.assertGreater(merc.bless_timer, 0.0)
        self.assertGreater(merc.bless_damage_bonus, 0)
        self.assertGreater(merc.regen_timer, 0.0)


if __name__ == "__main__":
    unittest.main()
