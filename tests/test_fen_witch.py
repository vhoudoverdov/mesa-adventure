"""Bog-Witch Maren as a data-driven vendor: shelf, ecology coupling, work orders, aging service, auction, quests."""
from __future__ import annotations

import random
import unittest

from assets.items import make_inventory_item
from assets.items.cooking_items import add_ingredient_to_inventory
from assets.npcs import vendors as V
from core import vendor_services as VS
from core.currency import Currency
from core.ecology import EcologySim, set_active_ecology
from core.emergence import EmergenceManager
from core.inventory import Inventory
from core.work_orders import WORK_ORDER_SPECS, WorkOrderSim, order_hours

MAREN = "bog_witch_maren"


def _eco_with_fen(pop_frac: float) -> EcologySim:
    eco = EcologySim(random.Random(5))
    pool = eco.pools["herb:fen"]
    pool.pop = pool.spec.cap * pop_frac
    return eco


class TestMarenVendor(unittest.TestCase):
    def tearDown(self) -> None:
        set_active_ecology(None)

    def test_profile_is_registered_everywhere_a_vendor_is(self) -> None:
        from assets.npcs.townsfolk import make_fen_residents
        from core import auction_house as AH
        from core import item_market as IM
        from core.market import CRAFTERS

        p = V.VENDOR_PROFILES[MAREN]
        self.assertIs(V.PROFILE_BY_SHOP["fen_witch"], p)
        self.assertEqual(V.home_place_label(MAREN), "Lantern Fen")
        npcs = {n.npc_id: n for n in make_fen_residents(0.0, 0.0, lambda x, z: 0.0, 0.0)}
        self.assertEqual(npcs[MAREN].shop_id, "fen_witch")
        # exactly one market crafter row (the profile declares it), tied to the fen herb pool
        rows = [c for c in CRAFTERS if c.actor == MAREN]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].output, rows[0].biome), ("elixirs", "fen"))
        self.assertIn(MAREN, AH._vendor_ids())
        patron = next(x for x in IM.PATRONS if x.patron_id == MAREN)
        self.assertEqual(patron.taste, ("trinket",))

    def test_shelf_is_stable_lazy_items_and_rotates(self) -> None:
        p = V.VENDOR_PROFILES[MAREN]
        a = V.vendor_item_ids(p, 1)
        self.assertEqual(a, V.vendor_item_ids(p, 1))
        self.assertTrue(set(p.always) <= a)
        self.assertEqual(len(a), p.stock_size)
        self.assertNotEqual(a, V.vendor_item_ids(p, 2))
        self.assertTrue(all(i.startswith(("pot_", "rg_")) for i in a))

    def test_overharvested_fen_thins_the_shelf_and_lifts_herb_pay(self) -> None:
        p = V.VENDOR_PROFILES[MAREN]
        herb = make_inventory_item("ing_swamp_milkweed")
        other = make_inventory_item("ing_orange_milkweed")
        set_active_ecology(_eco_with_fen(1.0))
        full = len(V.vendor_stock_items(p, 0))
        sell_full = V.price_factors(MAREN, herb)[1]
        set_active_ecology(_eco_with_fen(0.3))
        thin = len(V.vendor_stock_items(p, 0))
        sell_thin = V.price_factors(MAREN, herb)[1]
        self.assertLess(thin, full)
        self.assertGreaterEqual(thin, len(p.always))
        self.assertGreater(sell_thin, sell_full)
        self.assertGreater(sell_thin, V.price_factors(MAREN, other)[1])

    def test_remark_and_chronicle_follow_the_fen_pool(self) -> None:
        set_active_ecology(_eco_with_fen(0.3))
        lines = {V.vendor_remark(MAREN, random.Random(i)) for i in range(60)}
        self.assertTrue(any(l and "picked near bare" in l for l in lines))
        self.assertIn("thinning", V.supply_chronicle_line("Foragers and hunters report the fen herbs have grown scarce."))
        self.assertIn("restocking", V.supply_chronicle_line("The fen herbs are returning in numbers again."))
        self.assertIsNone(V.supply_chronicle_line("The valley herbs are returning in numbers again."))

    def test_depleted_fen_posts_a_notice_board_plea(self) -> None:
        em = EmergenceManager(seed=11)
        self.assertIsNone(em._home_herb_shortage_author())
        em.ecology.pools["herb:fen"].pop = 0.1
        self.assertEqual(em._home_herb_shortage_author(), "Maren")
        q = em._make_notice("herb", 1)
        self.assertEqual((q.title, q.giver), ("Fen Herb Shortage", "Maren"))


class TestMarenCrafting(unittest.TestCase):
    def tearDown(self) -> None:
        set_active_ecology(None)

    def test_redcap_and_fen_dew_brew_redcap_broth(self) -> None:
        from assets.professions import alchemy as A
        from assets.professions.herbalism import HERB_BY_ID

        self.assertEqual(HERB_BY_ID["redcap_toadstool"].biome, "fen")
        m = A.match_potion({"redcap_toadstool": 1, "rg_fen_dew": 1})
        self.assertIsNotNone(m)
        self.assertEqual(m[0].id, "pot_redcap_broth")

    def test_work_order_uses_her_pool_and_ecology_pace(self) -> None:
        spec = WORK_ORDER_SPECS["fen_witch"]
        set_active_ecology(_eco_with_fen(1.0))
        base = order_hours(spec)
        set_active_ecology(_eco_with_fen(0.4))
        slow = order_hours(spec)
        self.assertEqual(base, spec.hours)
        self.assertGreater(slow, base)
        sim = WorkOrderSim(random.Random(3))
        item = sim._roll_order_item(spec, used_shiny=False)
        self.assertIn(item.item_id, spec.output_pool)

    def test_potion_aging_service(self) -> None:
        self.assertEqual(VS.services_for_shop("fen_witch"), ("potion_aging",))
        self.assertEqual(VS.services_for_shop("faire_weapons"), ())
        em = EmergenceManager(seed=2)
        pack = Inventory()
        cur = Currency(5000)
        purse = Currency(100)
        pack.add_item(make_inventory_item("pot_minor_healing_d"))
        ok, msg = VS.age_potion(pack, cur, market=em.market, vendor_name="Maren")
        self.assertFalse(ok, msg)                                   # no herbs yet
        add_ingredient_to_inventory(pack, "swamp_milkweed", 2)
        before = em.market.goods["herbs"].stock
        ok, msg = VS.age_potion(pack, cur, market=em.market, merchant_purse=purse, vendor_name="Maren")
        self.assertTrue(ok, msg)
        ids = {getattr(it, "item_id", "") for bag in pack.bags for it in bag.slots if it is not None}
        self.assertIn("pot_minor_healing_t", ids)
        self.assertNotIn("pot_minor_healing_d", ids)
        self.assertEqual(cur.total_copper, 5000 - VS.AGING_STEPS[1].fee_copper)
        self.assertEqual(purse.total_copper, 100 + VS.AGING_STEPS[1].fee_copper)
        self.assertGreater(em.market.goods["herbs"].stock, before)
        # Tincture -> Elixir needs Fen-Dew as well as herbs
        add_ingredient_to_inventory(pack, "swamp_milkweed", 4)
        ok, msg = VS.age_potion(pack, cur, market=em.market, vendor_name="Maren")
        self.assertFalse(ok)
        self.assertIn("Fen-Dew", msg)
        pack.add_item(make_inventory_item("rg_fen_dew"))
        ok, msg = VS.age_potion(pack, cur, market=em.market, vendor_name="Maren")
        self.assertTrue(ok, msg)
        ids = {getattr(it, "item_id", "") for bag in pack.bags for it in bag.slots if it is not None}
        self.assertIn("pot_minor_healing_e", ids)
        self.assertNotIn("rg_fen_dew", ids)

    def test_aging_keeps_quintessence_and_ignores_elixirs(self) -> None:
        pack = Inventory()
        pack.add_item(make_inventory_item("pot_minor_healing_e"))
        ok, _ = VS.age_potion(pack, Currency(5000))
        self.assertFalse(ok)
        self.assertEqual(VS.aging_label(pack), "Age Potion")
        from core.inn_stations import aged_potion_id

        self.assertEqual(aged_potion_id("pot_x_d_q"), "pot_x_t_q")
        self.assertIsNone(aged_potion_id("pot_x_e"))
        self.assertIsNone(aged_potion_id("min_copper"))


if __name__ == "__main__":
    unittest.main()
