"""Cosmetic familiars: charm items, headless follow AI, persistence and vendor shelves."""
from __future__ import annotations

import math
import unittest
from unittest import mock

from assets.items import ITEM_CATALOG, PET_CATALOG, PET_SPECS, make_inventory_item
from assets.npcs.vendors import PROFILE_BY_SHOP, RARE_FAMILIAR_IDS, vendor_stock_items
from core.inventory import equip_slot_key
from assets.items.pet_catalog import DROP_ONLY_PET_CATALOG, RARE_PET_CATALOG, pet_spec_for_item_id
from core.pets import (
    FAMILIAR_DROP_ODDS,
    HOVER_MAX_ABOVE_GROUND,
    SNAP_DISTANCE,
    CosmeticPet,
    PetManager,
    owns_pet_item,
    roll_familiar_drop,
)


def _flat(_x: float, _z: float, _ref: float) -> tuple[float, bool]:
    return 0.0, False


class PetItemTests(unittest.TestCase):
    def test_two_vendor_pet_charms_registered(self) -> None:
        self.assertEqual(set(PET_CATALOG), {"truffle_piglet_figurine", "pocket_dragonling_scale"})
        for iid in PET_CATALOG:
            self.assertIn(iid, ITEM_CATALOG)

    def test_pet_charm_is_never_equippable_rolled_or_socketed(self) -> None:
        for iid in PET_CATALOG:
            it = make_inventory_item(iid)
            self.assertEqual((it.category, it.subtype), ("trinket", "pet"))
            self.assertIsNone(equip_slot_key(it))
            self.assertEqual(it.affixes, [])
            self.assertEqual(it.sockets, 0)
            self.assertFalse(it.equipped)

    def test_sold_at_trinket_vendors(self) -> None:
        ids = {str(it.id) for it in vendor_stock_items(PROFILE_BY_SHOP["faire_trinkets"], 0)}
        self.assertTrue(set(PET_CATALOG).issubset(ids))

    def test_pet_modules_stay_out_of_monster_systems(self) -> None:
        import core.pets as pets_mod

        src = open(pets_mod.__file__, encoding="utf-8").read()
        self.assertNotIn("assets.monsters", src)
        self.assertFalse(hasattr(CosmeticPet, "take_damage"))


class AzureWhelpTests(unittest.TestCase):
    """The drop-only familiar: a lucky kill or an Auction House listing, and nowhere else."""

    ITEM = "azure_whelp_scale"

    @staticmethod
    def _listed_house():
        from core.item_market import ItemMarket

        market = ItemMarket()
        with mock.patch("core.auction_house.FAMILIAR_LIST_ODDS", 1):
            market.auction._maybe_list_familiar()
            market.auction._maybe_list_familiar()  # one on the block at a time
        return market

    def test_never_stocked_but_still_resolves(self) -> None:
        self.assertEqual(set(DROP_ONLY_PET_CATALOG), {self.ITEM})
        self.assertNotIn(self.ITEM, ITEM_CATALOG)
        for profile in PROFILE_BY_SHOP.values():
            self.assertNotIn(self.ITEM, {str(it.id) for it in vendor_stock_items(profile, 0)})
        it = make_inventory_item(self.ITEM)
        self.assertEqual((it.rarity, it.affixes, it.sockets), ("sacred", [], 0))
        self.assertIsNone(equip_slot_key(it))

    def test_drop_is_very_rare_and_only_from_real_foes(self) -> None:
        lucky = mock.Mock(randrange=lambda _n: 0)
        unlucky = mock.Mock(randrange=lambda n: n - 1)
        self.assertEqual(roll_familiar_drop("skeleton", 10, lucky), self.ITEM)
        self.assertIsNone(roll_familiar_drop("skeleton", 10, unlucky))
        self.assertIsNone(roll_familiar_drop("frog", 0, lucky))
        self.assertIsNone(roll_familiar_drop("loot_chest", 10, lucky))
        self.assertGreaterEqual(FAMILIAR_DROP_ODDS, 1000)

    def test_auction_house_lists_one_and_it_can_be_bought(self) -> None:
        ah = self._listed_house().auction
        ours = [l for l in ah.listings if l.item["item_id"] == self.ITEM]
        self.assertEqual(len(ours), 1)
        ok, _msg, cost = ah.buyout(ours[0].uid, 10**9)
        self.assertTrue(ok)
        self.assertEqual(cost, ours[0].buyout)
        got: list = []
        ah.collect(lambda inv: got.append(inv) or True)
        self.assertEqual([i.item_id for i in got], [self.ITEM])

    def test_unsold_or_vendor_won_whelp_never_leaks_to_other_sellers(self) -> None:
        from assets.npcs.vendors import VENDOR_PROFILES

        market = self._listed_house()
        ah = market.auction
        ah._close(ah.listings[-1])  # nobody bid
        self.assertEqual(ah.pop_unsold(), [])
        ah = self._listed_house().auction
        listing = ah.listings[-1]
        listing.current_bid, listing.bidder_id, listing.bidder = 20_000, next(iter(VENDOR_PROFILES)), "A Vendor"
        ah._close(listing)
        self.assertEqual(ah.vendor_finds, {})
        self.assertIsNone(market.adopt_item(make_inventory_item(self.ITEM), holder=None))


class RareVendorFamiliarTests(unittest.TestCase):
    """Chick, owlet and wyrdling: only on a familiar dealer's shelf in the odd lucky week."""

    DEALERS = ("faire_trinkets", "wandering_jester")
    WEEKS = 600

    def test_kept_out_of_the_general_catalog(self) -> None:
        self.assertEqual(set(RARE_PET_CATALOG), set(RARE_FAMILIAR_IDS))
        for iid in RARE_FAMILIAR_IDS:
            self.assertNotIn(iid, ITEM_CATALOG)
            it = make_inventory_item(iid)
            self.assertEqual((it.subtype, it.affixes, it.sockets), ("pet", [], 0))

    def test_only_familiar_dealers_and_only_some_weeks(self) -> None:
        for shop, profile in PROFILE_BY_SHOP.items():
            seen = {iid: 0 for iid in RARE_FAMILIAR_IDS}
            for week in range(self.WEEKS if shop in self.DEALERS else 40):
                for iid in {str(it.id) for it in vendor_stock_items(profile, week)} & set(seen):
                    seen[iid] += 1
            if shop not in self.DEALERS:
                self.assertEqual(sum(seen.values()), 0, shop)
                continue
            for iid, n in seen.items():
                odds = pet_spec_for_item_id(iid).vendor_odds
                self.assertAlmostEqual(n / self.WEEKS, 1.0 / odds, delta=0.04, msg=f"{shop} {iid}")

    def test_takes_a_rotating_line_rather_than_growing_the_shelf(self) -> None:
        profile = PROFILE_BY_SHOP["faire_trinkets"]
        sizes = {len(vendor_stock_items(profile, week)) for week in range(60)}
        self.assertEqual(sizes, {profile.stock_size})


class PetFollowTests(unittest.TestCase):
    def _walk(self, pet: CosmeticPet, seconds: float, speed: float = 4.5, start_x: float = 0.0) -> float:
        px = start_x
        dt = 1.0 / 60.0
        for _ in range(int(seconds / dt)):
            px += speed * dt
            pet.update(dt, px, 0.0, 0.0, _flat)
        return px

    def test_follows_without_crowding_the_player(self) -> None:
        for spec in PET_SPECS:
            pet = CosmeticPet(spec)
            pet.place_near(0.0, 0.0, 0.0, 90.0, _flat)
            px = self._walk(pet, 6.0)
            gap = math.hypot(pet.x - px, pet.z)
            self.assertLess(gap, 3.5, spec.pet_id)
            self.assertGreater(gap, 0.6, spec.pet_id)

    def test_ground_pet_hugs_terrain_and_hover_pet_stays_below_shoulder(self) -> None:
        def hilly(x: float, z: float, _r: float) -> tuple[float, bool]:
            return 0.3 * math.sin(x * 0.4), False

        for spec in PET_SPECS:
            pet = CosmeticPet(spec)
            pet.place_near(0.0, 0.0, 0.0, 90.0, hilly)
            px, dt = 0.0, 1.0 / 60.0
            for _ in range(600):
                px += 3.0 * dt
                pet.update(dt, px, 0.3 * math.sin(px * 0.4), 0.0, hilly)
                gy = hilly(pet.x, pet.z, 0.0)[0]
                if spec.locomotion == "ground":
                    self.assertAlmostEqual(pet.y, gy, places=3)
                else:
                    self.assertLessEqual(pet.y - gy, HOVER_MAX_ABOVE_GROUND + 1e-6)
                    self.assertGreater(pet.y - gy, 0.4)

    def test_ground_pet_refuses_water(self) -> None:
        def lake(x: float, _z: float, _r: float) -> tuple[float, bool]:
            return 0.0, x > 4.0

        spec = next(s for s in PET_SPECS if s.locomotion == "ground")
        pet = CosmeticPet(spec)
        pet.place_near(0.0, 0.0, 0.0, 90.0, lake)
        for _ in range(900):
            pet.update(1.0 / 60.0, 8.0, 0.0, 0.0, lake)  # player stands in/behind the lake
        self.assertLessEqual(pet.x, 4.1)

    def test_steps_aside_when_player_walks_into_it(self) -> None:
        spec = PET_SPECS[0]
        pet = CosmeticPet(spec)
        pet.place_near(0.0, 0.0, 0.0, 0.0, _flat)
        pet.x, pet.z = 0.3, 0.2
        for _ in range(60):
            pet.update(1.0 / 60.0, 0.0, 0.0, 0.0, _flat)
        self.assertGreater(math.hypot(pet.x, pet.z), 0.9)

    def test_far_gap_and_zone_change_snap_next_to_player(self) -> None:
        mgr = PetManager()
        self.assertTrue(mgr.summon("pocket_dragonling", 0.0, 0.0, 0.0, 0.0, _flat, zone_key="overworld"))
        mgr.update(1.0 / 60.0, 500.0, 0.0, 0.0, 0.0, _flat, zone_key="overworld")
        self.assertLess(math.hypot(mgr.pet.x - 500.0, mgr.pet.z), SNAP_DISTANCE)
        mgr.update(1.0 / 60.0, -80.0, 0.0, 40.0, 0.0, _flat, zone_key="tavern")  # new zone
        self.assertLess(math.hypot(mgr.pet.x + 80.0, mgr.pet.z - 40.0), 3.0)

    def test_tomb_room_change_snaps_behind_player_instead_of_mid_room(self) -> None:
        def room_collide(x: float, z: float, _y: float) -> tuple[float, float]:
            return max(-8.4, min(8.4, x)), max(-8.4, min(8.4, z))

        for pet_id in ("snowbell_chick", "inkfeather_owlet", "truffle_piglet"):
            mgr = PetManager()
            # Player leaves Room 0 through the North doorway; pet trails near z=+5.5.
            self.assertTrue(
                mgr.summon(pet_id, 0.0, 0.0, 7.0, 0.0, _flat, zone_key="tomb:sun_tomb:0", collide=room_collide)
            )
            self.assertGreater(mgr.pet.z, 4.0)
            # Player enters Room 1 at the South doorway (z=-6.85) facing North (0 deg); gap is < SNAP_DISTANCE.
            mgr.update(
                1.0 / 60.0, 0.0, 0.0, -6.85, 0.0, _flat, collide=room_collide, zone_key="tomb:sun_tomb:1"
            )
            self.assertLess(mgr.pet.z, -6.85, pet_id)  # behind the player at the doorway, not ahead in the room
            self.assertGreaterEqual(mgr.pet.z, -8.4, pet_id)  # clamped inside room walls
            self.assertLess(math.hypot(mgr.pet.x, mgr.pet.z + 6.85), 2.5, pet_id)

    def test_large_teleport_does_not_flip_heading_ahead_of_player(self) -> None:
        mgr = PetManager()
        self.assertTrue(mgr.summon("inkfeather_owlet", 0.0, 0.0, 10.0, 0.0, _flat, zone_key="tomb:sun_tomb:0"))
        # Teleport backwards across a large room (> SNAP_DISTANCE) while still facing North (0 deg).
        mgr.update(1.0 / 60.0, 0.0, 0.0, -10.0, 0.0, _flat, zone_key="tomb:sun_tomb:0")
        self.assertLess(mgr.pet.z, -10.0)  # behind the player, not ahead at z > -10

    def test_snap_repositions_even_in_same_room(self) -> None:
        mgr = PetManager()
        self.assertTrue(mgr.summon("snowbell_chick", 0.0, 0.0, 5.0, 0.0, _flat, zone_key="tomb:sun_tomb:0"))
        mgr.snap(0.0, 0.0, -6.85, 0.0, _flat, zone_key="tomb:sun_tomb:0")
        self.assertLess(mgr.pet.z, -6.85)
        self.assertLess(math.hypot(mgr.pet.x, mgr.pet.z + 6.85), 2.5)

    def test_only_one_pet_and_toggle_dismisses(self) -> None:
        mgr = PetManager()
        args = (0.0, 0.0, 0.0, 0.0, _flat)
        self.assertTrue(mgr.toggle("truffle_piglet", *args))
        self.assertTrue(mgr.toggle("pocket_dragonling", *args))
        self.assertEqual(mgr.active_pet_id, "pocket_dragonling")
        self.assertFalse(mgr.toggle("pocket_dragonling", *args))
        self.assertIsNone(mgr.pet)
        self.assertFalse(mgr.summon("not_a_pet", *args))


class PetPersistenceTests(unittest.TestCase):
    def test_profile_round_trip_and_sanitising(self) -> None:
        from assets.professions.core import PlayerProfile

        prof = PlayerProfile()
        prof.active_pet = "truffle_piglet"
        prof.pets_discovered = {"truffle_piglet", "pocket_dragonling"}
        data = prof.to_dict()
        back = PlayerProfile.from_dict(data)
        self.assertEqual(back.active_pet, "truffle_piglet")
        self.assertEqual(back.pets_discovered, {"truffle_piglet", "pocket_dragonling"})
        data["active_pet"] = "bogus"
        data["pets_discovered"] = ["bogus", "pocket_dragonling"]
        back2 = PlayerProfile.from_dict(data)
        self.assertEqual(back2.active_pet, "")
        self.assertEqual(back2.pets_discovered, {"pocket_dragonling"})

    def test_owns_pet_item_scans_the_bags(self) -> None:
        from core.inventory import Inventory

        inv = Inventory()
        self.assertFalse(owns_pet_item(inv, "truffle_piglet"))
        inv.active_bag.slots[0] = make_inventory_item("truffle_piglet_figurine")
        self.assertTrue(owns_pet_item(inv, "truffle_piglet"))


class CatchBookTabTests(unittest.TestCase):
    def test_every_catalog_tab_is_on_the_tab_bar(self) -> None:
        from ui.catch_book import CatchBookUI

        bar = {k for _cap, tabs in CatchBookUI._TAB_GROUPS for k, _n, _l in tabs}
        self.assertEqual(bar, set(CatchBookUI._CATALOG_BY_PROFESSION))
        self.assertIn("pets", bar)


class PetVisualShadowTests(unittest.TestCase):
    def test_shadow_top_clears_castle_carpet_and_trim(self) -> None:
        from assets.pets import visuals as pet_vis
        from core.ursina_headless_shim import _ShimColor, _ShimEntity

        with mock.patch.multiple(pet_vis, Entity=_ShimEntity, color=_ShimColor):
            for spec in PET_SPECS:
                pet = CosmeticPet(spec)
                pet.place_near(38.0, -4.0, 0.5, 0.0, lambda _x, _z, _ref: (-4.0, False))
                vis = pet_vis.PetVisual(pet, world_parent=_ShimEntity(name="world"))
                vis.update(0.016, 1.0, visible=True)
                self.assertEqual(vis.shadow.model, "cube")
                top_y = float(vis.shadow.position[1]) + float(vis.shadow.scale[1]) * 0.5
                # Castle carpets sit at ground_y + 0.03 and their trim at ground_y + 0.04.
                self.assertGreater(top_y, pet.ground_y + 0.042, spec.visual_shape)


if __name__ == "__main__":
    unittest.main()
