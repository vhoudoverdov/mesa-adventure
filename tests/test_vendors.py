"""Vendor profiles: per-vendor weekly-rotating shelves, price habits and their hooks into the emergent economy."""
from __future__ import annotations

import math
import random
import unittest
from types import SimpleNamespace

from assets.npcs import vendors as V


class TestVendorShelves(unittest.TestCase):
    def test_profiles_are_consistent(self) -> None:
        from assets.items import get_item
        from core.guilds import GUILD_SPECS
        from core.market import GOOD_LABEL

        guild_ids = {g.guild_id for g in GUILD_SPECS}
        self.assertEqual(len(V.VENDOR_PROFILES), len(V.PROFILE_BY_SHOP))
        for p in V.iter_profiles():
            self.assertIn(p.good, GOOD_LABEL, p.vendor_id)
            self.assertTrue(p.guild is None or p.guild in guild_ids, p.vendor_id)
            self.assertTrue(all(get_item(iid) is not None for iid in p.always), p.vendor_id)
            self.assertGreater(len(V.vendor_stock_items(p, 0)), 3, p.vendor_id)

    def test_stock_is_deterministic_and_rotates_weekly(self) -> None:
        for vid in ("merchant_toren", "crown_tailor_odalys", "dwarven_forgemaster_brokk", "wandering_jester_quill"):
            p = V.VENDOR_PROFILES[vid]
            a, a2 = V.vendor_item_ids(p, 3), V.vendor_item_ids(p, 3)
            self.assertEqual(a, a2, vid)
            self.assertEqual(len(a), p.stock_size, vid)
            b = V.vendor_item_ids(p, 4)
            self.assertNotEqual(a, b, f"{vid} should rotate")
            core_a = V.vendor_item_ids(p, 0) & V.vendor_item_ids(p, 9)
            self.assertGreaterEqual(len(core_a), p.stock_size - p.rotating, vid)

    def test_specialists_stay_in_their_lane_and_differ_from_generalists(self) -> None:
        tailor = V.vendor_stock_items(V.VENDOR_PROFILES["crown_tailor_odalys"], 0)
        self.assertTrue(all(i.category == "armor" and i.armor_class == "caster" for i in tailor))
        self.assertEqual({i.armor_slot for i in tailor}, {"head", "chest", "legs", "hands", "feet"})
        tanner = V.vendor_stock_items(V.VENDOR_PROFILES["crown_tanner_hobb"], 0)
        self.assertTrue(all(i.category != "armor" or i.armor_class == "leather" for i in tanner))
        self.assertTrue(any(i.category == "weapon" for i in tanner))
        forge = V.vendor_stock_items(V.VENDOR_PROFILES["dwarven_forgemaster_brokk"], 0)
        self.assertTrue(all(i.category in ("armor", "shield", "weapon", "profession") for i in forge))
        self.assertTrue(all(i.category != "armor" or i.armor_class == "fighter" for i in forge))
        self.assertTrue(all(i.category != "weapon" or i.subtype == "mace" for i in forge))
        self.assertTrue(any(i.category == "shield" for i in forge))
        lodge = V.vendor_item_ids(V.VENDOR_PROFILES["taiga_trapper_ysolde"], 0)
        self.assertTrue({"fishing_rod", "pickaxe", "pot_minor_healing_d"} <= lodge)
        # Two vendors of the same class never hold the same shelf.
        toren = V.vendor_item_ids(V.VENDOR_PROFILES["merchant_toren"], 0)
        self.assertLess(len(V.vendor_item_ids(V.VENDOR_PROFILES["crown_tailor_odalys"], 0) & toren), 20)

    def test_generalists_no_longer_sell_everything(self) -> None:
        from ui.merchant_shop_ui import get_merchant_pool, get_merchant_stock

        for shop in ("faire_armor", "faire_weapons", "faire_trinkets", "faire_magic_weapons"):
            self.assertLess(len(get_merchant_stock(shop)), len(get_merchant_pool(shop)), shop)
        ids = {i.item_id for i in get_merchant_stock("faire_weapons")}
        self.assertTrue({"bolts", "pellets"} <= ids)  # ammo is always on the shelf

    def test_armor_vendors_cover_every_class_slot_group(self) -> None:
        items = V.vendor_stock_items(V.VENDOR_PROFILES["merchant_toren"], 0)
        groups = {(i.armor_class, i.armor_slot) for i in items if i.category == "armor"}
        self.assertGreaterEqual(len(groups), 13)

    def test_prices_follow_markup_and_never_allow_flipping(self) -> None:
        from core import economy
        from ui.merchant_shop_ui import get_merchant_stock

        economy.set_vendor_factor_provider(V.price_factors)
        try:
            for vid, shop in (("wandering_jester_quill", "wandering_jester"), ("dwarven_forgemaster_brokk", "dwarven_forge"),
                              ("taiga_trapper_ysolde", "taiga_lodge")):
                stock = get_merchant_stock(shop)
                economy.set_active_vendor(None)
                neutral = {i.item_id: economy.vendor_buy_unit_price(i) for i in stock}
                economy.set_active_vendor(vid)
                for it in stock:
                    buy, sell = economy.vendor_buy_unit_price(it), economy.vendor_sell_unit_price(it)
                    self.assertLessEqual(sell, buy, (vid, it.item_id))
                    self.assertGreaterEqual(buy, 1)
                if V.VENDOR_PROFILES[vid].markup > 1.05:
                    self.assertGreater(sum(economy.vendor_buy_unit_price(i) for i in stock),
                                       sum(neutral.values()) * 0.99)
        finally:
            economy.set_active_vendor(None)
            economy.set_vendor_factor_provider(None)

    def test_moot_leader_vendor_eases_prices(self) -> None:
        p = V.VENDOR_PROFILES["merchant_toren"]
        item = V.vendor_stock_items(p, 0)[0]
        try:
            V.set_guild_rank_provider(lambda: {p.guild: 0})
            lead = V.price_factors(p.vendor_id, item)[0]
            V.set_guild_rank_provider(lambda: {p.guild: 5})
            last = V.price_factors(p.vendor_id, item)[0]
        finally:
            V.set_guild_rank_provider(None)
        self.assertLess(lead, last)

    def test_consigned_auction_wins_join_the_shelf_once(self) -> None:
        from core.auction_house import AuctionHouse

        ah = AuctionHouse(None)
        V.set_consignment_hooks(lambda vid: ah.vendor_finds.get(vid, []), ah.vendor_sold)
        try:
            p = V.VENDOR_PROFILES["crown_tailor_odalys"]
            absent = next(str(i.id) for i in V._pool(p) if str(i.id) not in V.vendor_item_ids(p))
            for _ in range(5):
                ah._vendor_consign(SimpleNamespace(bidder_id=p.vendor_id, item={"item_id": absent}))
            self.assertEqual(ah.vendor_finds[p.vendor_id], [absent])
            self.assertIn(absent, {i.item_id for i in V.build_vendor_stock(p)})
            ah2 = AuctionHouse(None)
            ah2.load_dict(ah.to_dict())
            self.assertEqual(ah2.vendor_finds, ah.vendor_finds)
            V.note_consignment_sold(p.vendor_id, absent)
            self.assertNotIn(absent, {i.item_id for i in V.build_vendor_stock(p)})
        finally:
            V.set_consignment_hooks(None, None)

    def test_vendor_remarks_reference_stock_and_stop(self) -> None:
        rng = random.Random(4)
        lines = {V.vendor_remark("wandering_jester_quill", rng, stop_label="Coral Cove") for _ in range(40)}
        self.assertTrue(any(l and "Coral Cove" in l for l in lines))
        self.assertIsNone(V.vendor_remark("nobody", rng))


class TestVendorEconomyWiring(unittest.TestCase):
    def test_new_vendors_are_market_actors_and_collectors(self) -> None:
        from core.item_market import PATRONS
        from core.market import CRAFTERS, _MERCHANT_FOCUS

        crafters = {c.actor for c in CRAFTERS}
        patrons = {p.patron_id for p in PATRONS}
        for vid in ("crown_tailor_odalys", "crown_tanner_hobb", "taiga_trapper_ysolde", "dwarven_forgemaster_brokk"):
            self.assertIn(vid, crafters)
            self.assertIn(vid, patrons)
            self.assertIn(vid, _MERCHANT_FOCUS)
        self.assertIn("wandering_jester_quill", patrons)
        self.assertIn("wandering_jester_quill", _MERCHANT_FOCUS)


class TestShopSites(unittest.TestCase):
    def test_sites_match_the_world(self) -> None:
        from world.overworld_data import CROWNWATCH_CENTER, DWARVEN_CENTER, TAIGA_CENTER
        from world.shop_sites import JESTER_STOPS, SHOP_SITES, SITE_BY_KEY, jester_stop

        self.assertEqual(CROWNWATCH_CENTER, (128.0, 194.0))
        self.assertEqual(len({s.zone_id for s in SHOP_SITES}), 5)
        lodge, forge = SITE_BY_KEY["lodge"], SITE_BY_KEY["forge"]
        self.assertLess(math.hypot(lodge.x - 117.0, lodge.z - 10.0), 4.0)   # the Boreal Trapper's Cabin
        self.assertEqual((lodge.x, lodge.z), (TAIGA_CENTER[0] - 7.5, TAIGA_CENTER[1] - 5.5))
        self.assertLess(math.hypot(forge.x - DWARVEN_CENTER[0], forge.z - DWARVEN_CENTER[1]), 30.0)
        for site in SHOP_SITES:
            self.assertEqual(site.vendor_id in V.VENDOR_PROFILES, site.service == "shop", site.key)
        bank, tanner = SITE_BY_KEY["bank"], SITE_BY_KEY["tanner"]            # the bank faces the tannery across the street
        self.assertEqual(bank.service, "bank")
        self.assertLess(abs(bank.z - tanner.z), 1.0)
        self.assertLess(tanner.x, CROWNWATCH_CENTER[0])
        self.assertGreater(bank.x, CROWNWATCH_CENTER[0])
        weeks = [jester_stop(w)[0] for w in range(60)]
        self.assertTrue(all(a != b for a, b in zip(weeks, weeks[1:])), "the jester never stays two weeks running")
        self.assertEqual(set(weeks[: len(JESTER_STOPS)]), {s[0] for s in JESTER_STOPS})

    def test_bank_counter_seals_off_the_vault(self) -> None:
        from assets.npcs.townsfolk import make_shop_keepers
        from world.shop_hall_data import COUNTER_Z, HALL_EXIT_POS, ShopHallWorldData
        from world.shop_sites import SITE_BY_KEY

        def reached(key: str) -> list[tuple[float, float]]:
            """Flood the room from the door in small steps, the way a player can walk."""
            hall = ShopHallWorldData(SITE_BY_KEY[key], make_shop_keepers()[key])
            start = hall.resolve_collisions(*HALL_EXIT_POS)
            seen, todo = {(round(start[0] / 0.2), round(start[1] / 0.2))}, [start]
            out = []
            while todo:
                x, z = todo.pop()
                out.append((x, z))
                for dx, dz in ((0.2, 0.0), (-0.2, 0.0), (0.0, 0.2), (0.0, -0.2)):
                    nxt = hall.resolve_collisions(x + dx, z + dz)
                    cell = (round(nxt[0] / 0.2), round(nxt[1] / 0.2))
                    if cell not in seen:
                        seen.add(cell)
                        todo.append(nxt)
            keeper = hall.keeper
            self.assertTrue(any(hall.find_nearby_npc(x, z) is keeper for x, z in out), key)
            return out

        self.assertLess(max(z for _x, z in reached("bank")), COUNTER_Z)
        self.assertGreater(max(z for _x, z in reached("tanner")), COUNTER_Z)  # shop counters keep their gaps

    def test_world_places_jester_and_shop_doors(self) -> None:
        from world.overworld_data import WorldData
        from world.shop_sites import SHOP_SITES

        wd = WorldData()
        self.assertIn(wd.jester, wd.overworld_npcs)
        before = (wd.jester.x, wd.jester.z)
        self.assertTrue(any(wd.set_jester_week(w) for w in range(1, 4)))
        self.assertNotEqual(before, (wd.jester.x, wd.jester.z))
        for site in SHOP_SITES:
            dx, dz = site.door_point(site.entry_out)
            self.assertIs(wd.shop_site_at(dx, dz), site)
            ex, ez, _ = wd.shop_exit_pos(site.key)
            self.assertIsNone(wd.shop_site_at(ex, ez, radius=0.5))


if __name__ == "__main__":
    unittest.main()
