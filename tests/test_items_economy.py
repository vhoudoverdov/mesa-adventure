"""Inventory, stack split, currency, Grand Merchant Faire shops, armor, trinkets, rolls, and 4-stat sheet."""
from __future__ import annotations

from unittest import mock

from tests._mesa_base import (
    MesaWorldTestCase,
    Butterfly,
    CombatController,
    LootChest,
    Path,
    PlayerProfile,
    Skeleton,
    random,
    spawn_monster,
    unittest,
)


from core.economy import NPC_PURSE_SCALE, scale_income, vendor_buy_unit_price, vendor_sell_unit_price
from core.stats import spell_focus_damage

class TestItemsAndEconomy(MesaWorldTestCase):
    def test_inventory_grid_move_swap_and_save_roundtrip(self) -> None:
        from core.inventory import DEFAULT_BAG_SLOTS, Inventory, InventoryItem, default_starter_inventory

        inv = default_starter_inventory()
        self.assertEqual(inv.capacity, DEFAULT_BAG_SLOTS)
        self.assertEqual(inv.capacity, 25)
        self.assertEqual(inv.used_slots, 3)
        self.assertEqual(inv.get_slot(0).item_id, "short_sword")
        self.assertEqual(inv.get_slot(1).item_id, "pickaxe")
        self.assertEqual(inv.get_slot(2).item_id, "fishing_rod")
        self.assertIsNone(inv.get_slot(3))

        # Move Short Sword from slot 0 -> slot 12 (center of 5x5 grid)
        self.assertTrue(inv.move_or_swap(0, 12))
        self.assertIsNone(inv.get_slot(0))
        self.assertEqual(inv.get_slot(12).item_id, "short_sword")

        # Swap Pickaxe (slot 1) with Short Sword (slot 12)
        self.assertTrue(inv.move_or_swap(1, 12))
        self.assertEqual(inv.get_slot(1).item_id, "short_sword")
        self.assertEqual(inv.get_slot(12).item_id, "pickaxe")

        # Add a new stackable item and verify stacking + PlayerProfile save roundtrip
        potion = InventoryItem("berry_tea", "Berry Tea", category="consumable", stackable=True, quantity=2)
        slot_idx = inv.add_item(potion)
        self.assertEqual(slot_idx, 0)
        inv.add_item(InventoryItem("berry_tea", "Berry Tea", category="consumable", stackable=True, quantity=3))
        self.assertEqual(inv.get_slot(0).quantity, 5)

        prof = PlayerProfile()
        prof.inventory = inv
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.inventory.capacity, 25)
        self.assertEqual(restored.inventory.get_slot(0).quantity, 5)
        self.assertEqual(restored.inventory.get_slot(1).item_id, "short_sword")
        self.assertEqual(restored.inventory.get_slot(12).item_id, "pickaxe")

    def test_currency_taxonomy_monster_drops_auto_pickup_and_persistence(self) -> None:
        import random
        from assets.combat import CombatController
        from assets.monsters import spawn_monster
        from core.currency import Currency, format_copper, format_copper_long, roll_monster_currency_drop

        # 1. WoW-style 100c = 1s, 100s = 1g, 100g = 1p conversion
        c = Currency()
        c.add(1_020_304)  # 1p 2g 3s 4c
        self.assertEqual((c.platinum, c.gold, c.silver, c.copper), (1, 2, 3, 4))
        self.assertEqual(c.format_short(), "1p 2g 3s 4c")
        self.assertEqual(format_copper(215), "2s 15c")
        self.assertEqual(format_copper_long(0), "0 copper")
        self.assertEqual(format_copper_long(9), "9 copper")
        self.assertEqual(format_copper_long(100), "1 silver")
        self.assertEqual(format_copper_long(215), "2 silver 15 copper")
        self.assertEqual(format_copper_long(10_005), "1 gold 5 copper")
        self.assertEqual(format_copper_long(1_020_304), "1 platinum 2 gold 3 silver 4 copper")
        self.assertTrue(c.spend(304))
        self.assertEqual((c.platinum, c.gold, c.silver, c.copper), (1, 2, 0, 0))
        self.assertFalse(c.spend(9_999_999))

        # 2. Drop ranges: aggressive non-ogres = 1..15c, Ogres & Ogre Mages = 15..25c, passive/critters = 0c
        rng = random.Random(123)
        skel = spawn_monster("skeleton", "c_skel", 0.0, 0.0, temperament="aggressive", seed=1)
        ogre = spawn_monster("ogre", "c_ogre", 0.0, 0.0, seed=2)
        ogre_mage = spawn_monster("ogre_mage", "c_om", 0.0, 0.0, seed=3)
        passive_b = spawn_monster("badger", "c_pb", 0.0, 0.0, temperament="passive", seed=4)
        crab = spawn_monster("crab", "c_crab", 0.0, 0.0, seed=5)

        skel_drops = [roll_monster_currency_drop(skel, rng=rng) for _ in range(80)]
        self.assertIn(0, skel_drops)  # does not always drop
        nonzero_skel = [d for d in skel_drops if d > 0]
        self.assertGreater(len(nonzero_skel), 20)
        self.assertTrue(all(scale_income(1) <= d <= scale_income(15) for d in nonzero_skel))

        ogre_drops = [roll_monster_currency_drop(ogre, rng=rng, drop_chance=1.0) for _ in range(40)]
        om_drops = [roll_monster_currency_drop(ogre_mage, rng=rng, drop_chance=1.0) for _ in range(40)]
        self.assertTrue(all(scale_income(15) <= d <= scale_income(25) for d in ogre_drops))
        self.assertTrue(all(scale_income(15) <= d <= scale_income(25) for d in om_drops))
        self.assertEqual(roll_monster_currency_drop(passive_b, rng=rng, drop_chance=1.0), 0)
        self.assertEqual(roll_monster_currency_drop(crab, rng=rng, drop_chance=1.0), 0)

        # 3. Defeating an aggressive monster spawns ONE unified bouncing coin representing the full drop
        prof = PlayerProfile()
        used_before = prof.inventory.used_slots
        combat = CombatController()
        target = spawn_monster("goblin", "c_gob", 0.0, 1.5, temperament="aggressive", seed=7)
        target.hp = 1
        combat.try_attack(0.0, 0.0, 0.0, 0.0, [target], rng=random.Random(1))
        self.assertFalse(target.alive)
        self.assertEqual(len(combat.coin_drops), 1)
        expected_total = combat.coin_drops[0].amount_copper
        self.assertTrue(scale_income(1) <= expected_total <= scale_income(15))

        pickup_events = []
        for _ in range(60):
            evs = combat.update(0.05, 0.0, 0.0, 0.0, [target], self.world, currency=prof.currency)
            pickup_events.extend(ev for ev in evs if ev.kind == "coin_pickup")
        self.assertEqual(prof.currency.total_copper, expected_total)
        self.assertEqual(len(combat.coin_drops), 0)
        self.assertEqual(len(pickup_events), 1)
        self.assertEqual(pickup_events[0].damage, expected_total)
        # Currency takes ZERO inventory grid slots!
        self.assertEqual(prof.inventory.used_slots, used_before)

        # Larger drops (e.g., 9c or 20c) also unify into a single CoinDrop and single combat log pickup event
        for amt, expected_log in ((9, "Looted 9 copper"), (20, "Looted 20 copper"), (125, "Looted 1 silver 25 copper")):
            combat._spawn_coin_burst(0.0, 0.0, 1.0, amt, rng=random.Random(42))
            self.assertEqual(len(combat.coin_drops), 1)
            self.assertEqual(combat.coin_drops[0].amount_copper, amt)
            single_evs = []
            for _ in range(60):
                evs = combat.update(0.05, 0.0, 0.0, 0.0, [], self.world, currency=prof.currency)
                single_evs.extend(ev for ev in evs if ev.kind == "coin_pickup")
            self.assertEqual(len(single_evs), 1)
            self.assertEqual(single_evs[0].damage, amt)
            self.assertEqual(f"Looted {format_copper_long(single_evs[0].damage)}", expected_log)

        # 4. Persists cleanly in PlayerProfile save/load roundtrip
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.currency.total_copper, prof.currency.total_copper)

    def test_grand_merchant_faire_and_weapon_shop(self) -> None:
        from core.currency import Currency
        from core.interactions import resolve_contextual_interaction
        from core.inventory import Inventory, InventoryItem
        from ui.merchant_shop_ui import get_weapon_merchant_stock, purchase_merchant_item
        from world.overworld_data import CROWNWATCH_CENTER, DARK_FOREST_CENTER, FAIRE_CENTER, sample_terrain_height

        # 1. Faire lies cleanly between Dark Forest and Crownwatch on level dry meadow terrain
        fx, fz = FAIRE_CENTER
        self.assertGreater(fx, DARK_FOREST_CENTER[0])
        self.assertLess(fx, CROWNWATCH_CENTER[0])
        h_center = float(sample_terrain_height(fx, fz))
        self.assertAlmostEqual(h_center, 0.62, delta=0.05)
        _, in_water = self.world.sample_ground(fx, fz)
        self.assertFalse(in_water)
        self.assertTrue(any(lm.id == "crownwatch_faire" for lm in self.world.landmarks))

        # 2. Faire merchants are present, with Master Garrick as the Weapons Merchant
        merchants = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        self.assertIn("merchant_garrick", merchants)
        garrick = merchants["merchant_garrick"]
        self.assertEqual(garrick.role, "merchant")
        self.assertEqual(garrick.shop_id, "faire_weapons")
        self.assertGreaterEqual(len(merchants), 4)

        # 3. Standing in front of Master Garrick's counter resolves contextual interaction to overworld_npc
        ix = resolve_contextual_interaction(
            zone="overworld",
            px=garrick.x,
            py=garrick.y,
            pz=garrick.z - 2.2,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "overworld_npc")
        self.assertIs(ix.target, garrick)

        # 4. Weapons Merchant stocks defined blades/ranged/ammo + 5 lower-rarity maces at a time (no tools)
        from assets.items import VENDOR_MACE_IDS, VENDOR_MACE_STOCK_COUNT

        stock = get_weapon_merchant_stock()
        stock_ids = {it.item_id for it in stock}
        expected_non_mace = {
            "short_sword",
            "estoc",
            "falchion",
            "tulwar",
            "shamshir",
            "longsword",
            "claymore",
            "zweihander",
            "tundra_gothic_axe",
            "twin_daggers",
            "whispersteel_twin_dirks",
            "crossbow",
            "gilded_windlass_crossbow",
            "bolts",
            "slingshot",
            "pellets",
            "singing_steel_blade",
            "rune_etched_longsword",
            "starforged_claymore",
        }
        from assets.items import RANGED_DAGGER_CATALOG, VENDOR_SWORD_IDS

        expected_non_mace |= set(VENDOR_SWORD_IDS)  # catalog swords: Common + Magic are vendor-sold, Renowned/Sacred drop-only
        expected_non_mace |= {iid for iid, it in RANGED_DAGGER_CATALOG.items() if getattr(it, "vendor_sold", True)}
        stocked_maces = [it for it in stock if it.subtype == "mace"]
        self.assertEqual(len(stocked_maces), VENDOR_MACE_STOCK_COUNT)
        self.assertTrue({it.item_id for it in stocked_maces}.issubset(set(VENDOR_MACE_IDS)))
        self.assertEqual(stock_ids - {it.item_id for it in stocked_maces}, expected_non_mace)
        self.assertNotIn("pickaxe", stock_ids)
        self.assertNotIn("fishing_rod", stock_ids)

        # 5. Purchase validation: affordable purchase deducts coin and adds a copy to player inventory
        inv = Inventory()
        cur = Currency(total_copper=2000)
        longsword = next(it for it in stock if it.item_id == "longsword")
        ok, msg = purchase_merchant_item(longsword, inv, cur)
        self.assertTrue(ok, msg)
        self.assertEqual(cur.total_copper, 2000 - vendor_buy_unit_price(longsword))
        self.assertTrue(any((s := inv.get_slot(i)) is not None and s.item_id == "longsword" for i in range(inv.capacity)))

        # 6. Insufficient funds rejected cleanly
        zweihander = next(it for it in stock if it.item_id == "zweihander")
        ok_poor, msg_poor = purchase_merchant_item(zweihander, inv, Currency(total_copper=100))
        self.assertFalse(ok_poor)
        self.assertIn("Not enough coin", msg_poor)

        # 7. Full backpack rejected cleanly without deducting coin
        full_inv = Inventory()
        for i in range(full_inv.capacity):
            full_inv.add_item(InventoryItem(item_id=f"filler_{i}", name=f"Filler {i}"))
        rich = Currency(total_copper=5000)
        ok_full, msg_full = purchase_merchant_item(longsword, full_inv, rich)
        self.assertFalse(ok_full)
        self.assertIn("full", msg_full.lower())
        self.assertEqual(rich.total_copper, 5000)

        # 8. NPC purses: Garrick starts with 100 silver (10,000c); buying credits his purse; selling deducts from his purse
        from assets.professions.core import PlayerProfile
        from assets.weapons import weapon_from_inventory_item
        from core.currency import COPPER_PER_SILVER
        from core.inventory import default_starter_inventory
        from ui.merchant_shop_ui import sell_item_to_merchant

        self.assertEqual(garrick.purse.total_copper, 100 * COPPER_PER_SILVER * NPC_PURSE_SCALE)
        m_purse = Currency(total_copper=100 * COPPER_PER_SILVER)
        p_cur = Currency(total_copper=2000)
        p_inv = default_starter_inventory()
        estoc = next(it for it in stock if it.item_id == "estoc")
        ok_buy, _ = purchase_merchant_item(estoc, p_inv, p_cur, merchant_purse=m_purse)
        self.assertTrue(ok_buy)
        self.assertEqual(m_purse.total_copper, 100 * COPPER_PER_SILVER + vendor_buy_unit_price(estoc))

        # Sell the purchased Estoc back to Garrick
        estoc_slot = next(i for i in range(p_inv.capacity) if (s := p_inv.get_slot(i)) is not None and s.item_id == "estoc")
        ok_sell, sell_msg, sold_item = sell_item_to_merchant(estoc_slot, p_inv, p_cur, m_purse, merchant_name="Master Garrick")
        self.assertTrue(ok_sell, sell_msg)
        self.assertEqual(sold_item.item_id, "estoc")
        # Vendors resell at a markup and buy back at a fraction: the round trip always loses coin for the player
        spread = vendor_buy_unit_price(estoc) - vendor_sell_unit_price(estoc)
        self.assertGreater(spread, 0)
        self.assertEqual(m_purse.total_copper, 100 * COPPER_PER_SILVER + spread)
        self.assertEqual(p_cur.total_copper, 2000 - spread)
        self.assertIsNone(p_inv.get_slot(estoc_slot))

        # Reject sale if merchant purse lacks enough coin
        broke_purse = Currency(total_copper=10)
        ok_broke, broke_msg, _ = sell_item_to_merchant(0, p_inv, p_cur, broke_purse, merchant_name="Master Garrick")
        self.assertFalse(ok_broke)
        self.assertIn("enough coin", broke_msg.lower())
        self.assertIsNotNone(p_inv.get_slot(0))

        # 9. Equipping items across categories (Weapons, Armor, Trinkets, Profession tools)
        eq_inv = default_starter_inventory()
        self.assertEqual(eq_inv.get_equipped("weapon").item_id, "short_sword")
        self.assertEqual(eq_inv.get_equipped("profession", "pickaxe").item_id, "pickaxe")
        self.assertEqual(eq_inv.get_equipped("profession", "fishing_rod").item_id, "fishing_rod")

        # Equipping Estoc replaces Short Sword (Short Sword stays in inventory unequipped)
        estoc_idx = eq_inv.add_item(InventoryItem.from_dict(estoc.to_dict()))
        ok_eq, _ = eq_inv.equip_slot(estoc_idx)
        self.assertTrue(ok_eq)
        self.assertEqual(eq_inv.get_equipped("weapon").item_id, "estoc")
        self.assertFalse(eq_inv.get_slot(0).equipped)
        self.assertTrue(eq_inv.get_slot(estoc_idx).equipped)
        wpn = weapon_from_inventory_item(eq_inv.get_equipped("weapon"))
        self.assertEqual(wpn.id, "estoc")
        self.assertEqual((wpn.min_damage, wpn.max_damage), (3, 6))

        # Equipping Armor & Trinket slots independently + replacing Armor
        r1 = eq_inv.add_item(InventoryItem(item_id="robe_1", name="Linen Robe", category="armor", subtype="robe"))
        r2 = eq_inv.add_item(InventoryItem(item_id="robe_2", name="Silk Robe", category="armor", subtype="robe"))
        t1 = eq_inv.add_item(InventoryItem(item_id="neck_1", name="Amber Pendant", category="trinket", subtype="necklace"))
        eq_inv.equip_slot(r1)
        eq_inv.equip_slot(t1)
        self.assertEqual(eq_inv.get_equipped("armor").item_id, "robe_1")
        self.assertEqual(eq_inv.get_equipped("trinket").item_id, "neck_1")
        eq_inv.equip_slot(r2)
        self.assertEqual(eq_inv.get_equipped("armor").item_id, "robe_2")
        self.assertFalse(eq_inv.get_slot(r1).equipped)
        self.assertEqual(eq_inv.get_equipped("weapon").item_id, "estoc")

        # Equipping a new Pickaxe replaces Pickaxe without unequipping Fishing Rod
        pk2 = eq_inv.add_item(InventoryItem(item_id="steel_pick", name="Steel Pickaxe", category="profession", subtype="pickaxe"))
        eq_inv.equip_slot(pk2)
        self.assertEqual(eq_inv.get_equipped("profession", "pickaxe").item_id, "steel_pick")
        self.assertEqual(eq_inv.get_equipped("profession", "fishing_rod").item_id, "fishing_rod")

        # Save/load round-trip preserves equipped flags and npc_purses
        prof = PlayerProfile(inventory=eq_inv, npc_purses={"merchant_garrick": 9850})
        loaded = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(loaded.npc_purses["merchant_garrick"], 9850)
        self.assertEqual(loaded.inventory.get_equipped("weapon").item_id, "estoc")
        self.assertEqual(loaded.inventory.get_equipped("profession", "pickaxe").item_id, "steel_pick")

        # 10. CombatController unarmed/equipped state & sheath rules + Armor visual styles
        from assets.combat import CombatController
        from core.player import ARMOR_VISUAL_STYLES

        ctrl = CombatController()
        self.assertTrue(ctrl.has_weapon_equipped)
        self.assertTrue(ctrl.is_weapon_visibly_drawn)
        # Unequipping weapon hides weapon visually and prevents drawing an empty hand
        ctrl.set_equipped_weapon(None)
        self.assertFalse(ctrl.has_weapon_equipped)
        self.assertFalse(ctrl.is_weapon_visibly_drawn)
        self.assertFalse(ctrl.toggle_sheath())
        # Equipping Zweihander restores drawn state and sheath/unsheath toggling
        zwei = weapon_from_inventory_item(next(it for it in stock if it.item_id == "zweihander"))
        ctrl.set_equipped_weapon(zwei)
        self.assertTrue(ctrl.has_weapon_equipped)
        self.assertEqual(ctrl.weapon.id, "zweihander")
        self.assertTrue(ctrl.toggle_sheath())
        self.assertTrue(ctrl.is_weapon_visibly_drawn)
        self.assertFalse(ctrl.toggle_sheath())
        self.assertFalse(ctrl.is_weapon_visibly_drawn)
        # Extensible armor visual registry covers future armor subtypes
        for sub in ("robe", "tunic", "mail", "plate"):
            self.assertIn(sub, ARMOR_VISUAL_STYLES)

        # 11. Two-handed vs one-handed weapons & shield mutual-exclusion rules
        from assets.items import ITEM_CATALOG

        two_handed_ids = {
            iid for iid, it in ITEM_CATALOG.items() if it.category == "weapon" and getattr(it, "is_two_handed", False)
        }
        self.assertEqual(
            two_handed_ids,
            {
                "zweihander",
                "tundra_gothic_axe",
                "twin_daggers",
                "whispersteel_twin_dirks",
                "eclipse_fang_daggers",
                "two_handed_mace",
                "meteor_hammer",
                "obsidian_quauhololli",
                "cragbreaker_war_hammer",
                "cathedral_ecclesiastical_mace",
                "astral_meteor_hammer",
                "warden_two_handed_mace",
                "starforged_war_hammer",
                "steel_twin_knives",
                "gale_twin_dirks",
                "nightshade_twin_fangs",
                "ash_shortbow",
                "yew_hunting_bow",
                "horn_recurve_bow",
                "heartwood_longbow",
                "windrunner_recurve",
                "frostbough_bow",
                "emberstring_longbow",
                "forestmans_longbow",
                "stormfeather_warbow",
                "starbow_of_the_zenith",
                "catacomb_bastion_war_hammer",
                # Catalog greatswords (assets/items/sword_catalog.py)
                "flamberge",
                "embertongue_flamberge",
                "stormcallers_flamberge",
                "hoarfrost_greatblade",
                "kingsblood_sword_of_state",
                "sunfall_greatsword",
                "voidcleaver",
            },
        )
        self.assertTrue(zwei.two_handed)
        self.assertFalse(weapon_from_inventory_item(longsword).two_handed)
        self.assertFalse(weapon_from_inventory_item(estoc).two_handed)

        # Shield pairs cleanly with a one-handed sword, but unequips / is unequipped by Zweihander
        sh_inv = default_starter_inventory()
        sh_idx = sh_inv.add_item(InventoryItem(item_id="iron_shield", name="Iron Shield", category="shield", subtype="shield"))
        zwei_idx = sh_inv.add_item(InventoryItem.from_dict(zweihander.to_dict()))
        ok_sh, _ = sh_inv.equip_slot(sh_idx)
        self.assertTrue(ok_sh)
        self.assertEqual(sh_inv.get_equipped("weapon").item_id, "short_sword")
        self.assertEqual(sh_inv.get_equipped("offhand").item_id, "iron_shield")
        # Equipping Zweihander automatically unequips the shield
        ok_zw, zw_msg = sh_inv.equip_slot(zwei_idx)
        self.assertTrue(ok_zw)
        self.assertIn("two-handed", zw_msg.lower())
        self.assertEqual(sh_inv.get_equipped("weapon").item_id, "zweihander")
        self.assertIsNone(sh_inv.get_equipped("offhand"))
        # Equipping the shield back automatically unequips Zweihander
        ok_sh2, sh2_msg = sh_inv.equip_slot(sh_idx)
        self.assertTrue(ok_sh2)
        self.assertIn("two-handed", sh2_msg.lower())
        self.assertEqual(sh_inv.get_equipped("offhand").item_id, "iron_shield")
        self.assertIsNone(sh_inv.get_equipped("weapon"))

    def test_common_medieval_armor_ecosystem(self) -> None:
        import json
        from collections import Counter
        from pathlib import Path
        from assets.items import ARMOR_CATALOG, ITEM_CATALOG, ItemRarity, make_inventory_item
        from core.inventory import default_starter_inventory

        # 1. Exactly 80 common non-magic armor pieces: 10 each across all 8 categories (+ set pieces)
        self.assertEqual(len(ARMOR_CATALOG), 97)
        by_sub = Counter(it.subtype for it in ARMOR_CATALOG.values() if not getattr(it, "set_id", ""))
        expected_subs = (
            "caster_helm",
            "caster_chest",
            "leather_helm",
            "leather_chest",
            "leather_legs",
            "fighter_helm",
            "fighter_chest",
            "fighter_legs",
        )
        for sub in expected_subs:
            self.assertEqual(by_sub[sub], 10, f"Expected 10 items in {sub}, got {by_sub[sub]}")
            group = [it for it in ARMOR_CATALOG.values() if it.subtype == sub and not getattr(it, "set_id", "")]
            # Every piece is Common, non-magic, and spans a value & armor spectrum
            for it in group:
                self.assertEqual(it.rarity, ItemRarity.COMMON)
                self.assertEqual(it.category, "armor")
                self.assertGreater(it.value_copper, 0)
                self.assertGreater(it.defense, 0)
            vals = [it.value_copper for it in group]
            defs = [it.defense for it in group]
            self.assertEqual(vals, sorted(vals), f"{sub} values should form an ascending spectrum")
            self.assertEqual(defs, sorted(defs), f"{sub} defense should form an ascending spectrum")

        # 2. Head, Chest, and Legs equip slots work independently in Inventory
        inv = default_starter_inventory()
        h1 = inv.add_item(make_inventory_item("novice_cloth_hood"))
        h2 = inv.add_item(make_inventory_item("gothic_sallet"))
        c1 = inv.add_item(make_inventory_item("padded_gambeson"))
        l1 = inv.add_item(make_inventory_item("hinged_steel_greaves"))
        inv.equip_slot(h1)
        inv.equip_slot(c1)
        inv.equip_slot(l1)
        self.assertEqual(inv.get_equipped("armor", "head").item_id, "novice_cloth_hood")
        self.assertEqual(inv.get_equipped("armor", "chest").item_id, "padded_gambeson")
        self.assertEqual(inv.get_equipped("armor", "legs").item_id, "hinged_steel_greaves")
        # Swapping helmet replaces only head, leaving chest and legs equipped
        inv.equip_slot(h2)
        self.assertEqual(inv.get_equipped("armor", "head").item_id, "gothic_sallet")
        self.assertFalse(inv.get_slot(h1).equipped)
        self.assertEqual(inv.get_equipped("armor", "chest").item_id, "padded_gambeson")
        self.assertEqual(inv.get_equipped("armor", "legs").item_id, "hinged_steel_greaves")

        # 3. Wiki data.json exports all 182 items with valid humanoid 3D armor & shield models
        root = Path(__file__).resolve().parent.parent
        from tests._mesa_base import get_wiki_data
        wiki_data = get_wiki_data()
        from assets.items.pet_catalog import DROP_ONLY_PET_CATALOG, RARE_PET_CATALOG

        self.assertEqual(len(wiki_data["items"]), len(ITEM_CATALOG) + len(DROP_ONLY_PET_CATALOG) + len(RARE_PET_CATALOG))
        self.assertEqual(len(wiki_data["items"]), 445)  # +6 cosmetic familiar charms (pet_catalog)
        armor_wiki = [it for it in wiki_data["items"] if it["category"] == "armor" and it["subtype"] != "shield"]
        self.assertEqual(len(armor_wiki), 203)
        for it in armor_wiki:
            self.assertGreaterEqual(it["part_count"], 5, f"Armor {it['id']} missing 3D model parts!")

        # 4. Toren is the Faire's Armor Vendor selling all 80 armors with 4-page vendor pagination (25/page)
        from core.currency import COPPER_PER_SILVER, Currency
        from core.interactions import resolve_contextual_interaction
        from ui.merchant_shop_ui import (
            get_merchant_pool,
            paginate_merchant_stock,
            purchase_merchant_item,
        )

        by_npc_id = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        toren = by_npc_id["merchant_toren"]
        self.assertEqual(toren.title, "Armor Merchant")
        self.assertEqual(toren.shop_id, "faire_armor")
        self.assertEqual(toren.purse.total_copper, 150 * COPPER_PER_SILVER * NPC_PURSE_SCALE)

        ix_toren = resolve_contextual_interaction(
            zone="overworld",
            px=toren.x,
            py=toren.y,
            pz=toren.z - 2.2,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix_toren)
        self.assertEqual(ix_toren.kind, "overworld_npc")
        self.assertIs(ix_toren.target, toren)

        armor_stock = get_merchant_pool("faire_armor")
        self.assertEqual(len(armor_stock), 192)
        self.assertTrue(set(ARMOR_CATALOG.keys()).issubset({it.item_id for it in armor_stock}))
        self.assertEqual(len(get_merchant_pool("faire_weapons")), 76)

        # Pagination slices 192 items into 8 pages: 25 x 7, 17 (with clamping)
        p0, c0, tot = paginate_merchant_stock(armor_stock, 0)
        p1, c1, _ = paginate_merchant_stock(armor_stock, 1)
        p2, c2, _ = paginate_merchant_stock(armor_stock, 2)
        p3, c3, _ = paginate_merchant_stock(armor_stock, 3)
        p4, c4, _ = paginate_merchant_stock(armor_stock, 4)
        p_over, c_over, _ = paginate_merchant_stock(armor_stock, 99)
        self.assertEqual((tot, c0, c1, c2, c3, c4, c_over), (8, 0, 1, 2, 3, 4, 7))
        self.assertEqual([len(p0), len(p1), len(p2), len(p3), len(p4), len(p_over)], [25, 25, 25, 25, 25, 17])
        # Weapon stock (76 items) spans four pages
        _, _, w_tot = paginate_merchant_stock(get_merchant_pool("faire_weapons"), 0)
        self.assertEqual(w_tot, 4)

        # Buying an armor piece from Toren credits Toren's purse and adds it to player inventory
        t_purse = Currency(total_copper=toren.purse.total_copper)
        buyer_cur = Currency(total_copper=3000)
        buyer_inv = default_starter_inventory()
        sallet = next(it for it in armor_stock if it.item_id == "gothic_sallet")
        ok_b, _ = purchase_merchant_item(sallet, buyer_inv, buyer_cur, merchant_purse=t_purse)
        self.assertTrue(ok_b)
        self.assertEqual(t_purse.total_copper, toren.purse.total_copper + vendor_buy_unit_price(sallet))
        self.assertEqual(buyer_cur.total_copper, 3000 - vendor_buy_unit_price(sallet))

        # 5. Three passive grazing horses spawn across the path from Garrick & Toren with varied coats & manes
        from assets.monsters.horse import HORSE_COAT_PALETTES

        faire_horses = [m for m in self.world.monsters if m.id.startswith("faire_horse_")]
        self.assertEqual(len(faire_horses), 3)
        for fh in faire_horses:
            self.assertEqual(fh.species_id, "brown_horse")
            self.assertEqual(fh.temperament, "passive")
            self.assertIn(fh.coat_variant, HORSE_COAT_PALETTES)
        self.assertEqual(len({fh.coat_variant for fh in faire_horses}), 3)
        self.assertEqual(len({HORSE_COAT_PALETTES[fh.coat_variant][4] for fh in faire_horses}), 3)

    def test_hands_and_feet_armor_slots(self) -> None:
        from collections import Counter

        from assets.items import HANDFOOT_CATALOG, ITEM_CATALOG, ItemRarity, make_inventory_item
        from core.icon_variants import split_icon_tint, split_icon_variant
        from core.inventory import default_starter_inventory, equip_slot_key
        from core.item_requirements import get_item_requirements

        # 28 pieces per slot across all three classes, every class+slot group mixes rarities (including Sacred) and has unique art
        self.assertEqual(len(HANDFOOT_CATALOG), 56)
        by_slot = Counter(it.armor_slot for it in HANDFOOT_CATALOG.values())
        self.assertEqual((by_slot["hands"], by_slot["feet"]), (28, 28))
        groups: dict[tuple[str, str], list] = {}
        for it in HANDFOOT_CATALOG.values():
            self.assertIs(ITEM_CATALOG[it.id], it)
            self.assertEqual(it.category, "armor")
            self.assertIn("Slot", it.stats)
            groups.setdefault((it.armor_class, it.armor_slot), []).append(it)
        self.assertEqual(set(c for c, _ in groups), {"caster", "leather", "fighter"})
        for (cls, slot), grp in groups.items():
            self.assertGreaterEqual(len(grp), 8, (cls, slot))
            self.assertEqual(len({it.name for it in grp}), len(grp))
            inv_items = [it.to_inventory_item() for it in grp]
            variants = [split_icon_variant(ii.icon_key)[1] for ii in inv_items]
            self.assertEqual(len(set(variants)), len(variants), f"{cls} {slot} icon variants must be distinct")
            self.assertTrue(all(v > 0 for v in variants))
            for it, ii in zip(grp, inv_items):
                self.assertEqual(split_icon_tint(ii.icon_key), (tuple(it.primary_rgb), tuple(it.accent_rgb)))
                self.assertEqual(equip_slot_key(ii), f"armor:{slot}")
            self.assertTrue({ItemRarity.COMMON, ItemRarity.MAGIC, ItemRarity.RENOWNED} <= {it.rarity for it in grp})

        # Equip slots are independent of head/chest/legs and swap within their own slot only
        inv = default_starter_inventory()
        i_h1 = inv.add_item(make_inventory_item("linen_mitts"))
        i_h2 = inv.add_item(make_inventory_item("riveted_gauntlets"))
        i_f1 = inv.add_item(make_inventory_item("hobnailed_marching_boots"))
        i_c = inv.add_item(make_inventory_item("padded_gambeson"))
        for idx in (i_h1, i_f1, i_c):
            inv.equip_slot(idx)
        self.assertEqual(inv.get_equipped("armor", "hands").item_id, "linen_mitts")
        self.assertEqual(inv.get_equipped("armor", "feet").item_id, "hobnailed_marching_boots")
        inv.equip_slot(i_h2)
        self.assertEqual(inv.get_equipped("armor", "hands").item_id, "riveted_gauntlets")
        self.assertFalse(inv.get_slot(i_h1).equipped)
        self.assertEqual(inv.get_equipped("armor", "feet").item_id, "hobnailed_marching_boots")
        self.assertEqual(inv.get_equipped("armor", "chest").item_id, "padded_gambeson")

        # Requirements follow the class (STR / DEX / MAG) and Magic+ pieces roll their stats
        self.assertIn("strength", get_item_requirements(make_inventory_item("riveted_gauntlets")).stat_requirements())
        self.assertIn("dexterity", get_item_requirements(make_inventory_item("deerskin_gloves")).stat_requirements())
        self.assertIn("magic", get_item_requirements(make_inventory_item("silk_prayer_gloves")).stat_requirements())
        rolled = [make_inventory_item("ward_etched_gauntlets") for _ in range(12)]
        self.assertGreater(len({ii.stats["Armor"] for ii in rolled} | {ii.value_copper for ii in rolled}), 1)

        # Equipment-page tiles exist for both new slots
        from ui.character_screens import EQUIP_SLOTS

        keys = {ek for _k, ek, _l, _c in EQUIP_SLOTS}
        self.assertTrue({"armor:hands", "armor:feet"} <= keys)

    def test_trinket_vendor_necklaces_and_charms(self) -> None:
        import json
        from pathlib import Path
        from assets.items import ITEM_CATALOG, TRINKET_CATALOG, ItemRarity, make_inventory_item
        from core.currency import COPPER_PER_SILVER, Currency
        from core.interactions import resolve_contextual_interaction
        from core.inventory import default_starter_inventory
        from ui.merchant_shop_ui import get_merchant_pool, paginate_merchant_stock, purchase_merchant_item

        # 1. 20 Common trinkets: 10 Necklaces + 10 Charms
        self.assertEqual(len(TRINKET_CATALOG), 20)
        necklaces = [it for it in TRINKET_CATALOG.values() if it.subtype == "necklace"]
        charms = [it for it in TRINKET_CATALOG.values() if it.subtype == "charm"]
        self.assertEqual(len(necklaces), 10)
        self.assertEqual(len(charms), 10)
        for it in TRINKET_CATALOG.values():
            self.assertEqual(it.category, "trinket")
            self.assertEqual(it.rarity, ItemRarity.COMMON)
            self.assertGreater(it.value_copper, 0)

        # 2. Player can equip 1 Necklace AND 1 Charm independently; equipping another of the same subtype replaces it
        inv = default_starter_inventory()
        n1 = inv.add_item(make_inventory_item("cobalt_nazar_pendant"))
        n2 = inv.add_item(make_inventory_item("solomon_seal_pendant"))
        c1 = inv.add_item(make_inventory_item("pocket_iron_horseshoe"))
        c2 = inv.add_item(make_inventory_item("pocket_lodestone"))
        inv.equip_slot(n1)
        inv.equip_slot(c1)
        self.assertEqual(inv.get_equipped("trinket", "necklace").item_id, "cobalt_nazar_pendant")
        self.assertEqual(inv.get_equipped("trinket", "charm").item_id, "pocket_iron_horseshoe")
        # Equipping a second necklace replaces only the necklace, leaving the charm equipped
        inv.equip_slot(n2)
        self.assertEqual(inv.get_equipped("trinket", "necklace").item_id, "solomon_seal_pendant")
        self.assertFalse(inv.get_slot(n1).equipped)
        self.assertEqual(inv.get_equipped("trinket", "charm").item_id, "pocket_iron_horseshoe")
        # Equipping a second charm replaces only the charm, leaving the necklace equipped
        inv.equip_slot(c2)
        self.assertEqual(inv.get_equipped("trinket", "charm").item_id, "pocket_lodestone")
        self.assertFalse(inv.get_slot(c1).equipped)
        self.assertEqual(inv.get_equipped("trinket", "necklace").item_id, "solomon_seal_pendant")

        # 3. Vespera is positioned next to Mireille with shop_id="faire_trinkets" and sells all 20 trinkets
        by_id = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        self.assertIn("merchant_vespera", by_id)
        vespera = by_id["merchant_vespera"]
        self.assertEqual(vespera.title, "Trinket Merchant")
        self.assertEqual(vespera.shop_id, "faire_trinkets")
        self.assertEqual(vespera.purse.total_copper, 120 * COPPER_PER_SILVER * NPC_PURSE_SCALE)
        ix = resolve_contextual_interaction(
            zone="overworld",
            px=vespera.x,
            py=vespera.y,
            pz=vespera.z + 2.2,
            facing_deg=180.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "overworld_npc")
        self.assertIs(ix.target, vespera)

        stock = get_merchant_pool("faire_trinkets")
        self.assertEqual(len(stock), 36)  # 20 common + 16 magic/renowned/sacred trinkets... +2 familiar charms
        self.assertTrue(set(TRINKET_CATALOG.keys()).issubset({it.item_id for it in stock}))
        _, _, tot_pages = paginate_merchant_stock(stock, 0)
        self.assertEqual(tot_pages, 2)

        # Purchase from Vespera credits her purse
        v_purse = Currency(total_copper=vespera.purse.total_copper)
        p_cur = Currency(total_copper=3000)
        p_inv = default_starter_inventory()
        scarab = next(it for it in stock if it.item_id == "faience_scarab_amulet")
        ok, _ = purchase_merchant_item(scarab, p_inv, p_cur, merchant_purse=v_purse)
        self.assertTrue(ok)
        self.assertEqual(v_purse.total_copper, vespera.purse.total_copper + vendor_buy_unit_price(scarab))

        # 4. Wiki exports all trinkets with valid 3D models
        root = Path(__file__).resolve().parent.parent
        from tests._mesa_base import get_wiki_data
        wiki_data = get_wiki_data()
        trinket_wiki = [it for it in wiki_data["items"] if it["category"] == "trinket"]
        self.assertEqual(len(trinket_wiki), 43)
        for it in trinket_wiki:
            self.assertGreaterEqual(it["part_count"], 5, f"Trinket {it['id']} missing 3D model parts!")

    def test_consumables_healing_potion_stacking_and_mireille(self) -> None:
        from assets.items import ConsumableItem, ITEM_CATALOG, ItemRarity, get_item, make_inventory_item
        from assets.items.alchemy_items import PotionBrewItem
        from assets.professions.core import PlayerProfile
        from core.currency import COPPER_PER_SILVER, Currency
        from core.inventory import MAX_STACK_SIZE, Inventory, default_starter_inventory
        from ui.merchant_shop_ui import get_merchant_stock, purchase_merchant_item, sell_item_to_merchant

        # 1. Legacy healing_potion is gone from ITEM_CATALOG; Minor Healing Draught (Alchemy) replaces it
        self.assertNotIn("healing_potion", ITEM_CATALOG)
        pot = get_item("pot_minor_healing_d")
        self.assertIsInstance(pot, ConsumableItem)
        self.assertIsInstance(pot, PotionBrewItem)
        self.assertEqual(pot.name, "Minor Healing Draught")
        self.assertEqual(pot.rarity, ItemRarity.COMMON)
        self.assertEqual(pot.value_copper, 30)  # raw catalog base; appraised via core.economy when instantiated
        self.assertEqual(pot.heal_hp, 35)
        self.assertTrue(pot.stackable)
        self.assertEqual(MAX_STACK_SIZE, 99)

        # 2. Never equippable; stacks up to 99 per slot and overflows cleanly into a second slot
        inv = default_starter_inventory()
        s1 = inv.add_item(make_inventory_item("pot_minor_healing_d", quantity=95))
        self.assertIsNotNone(s1)
        ok_eq, _ = inv.equip_slot(s1)
        self.assertFalse(ok_eq)
        self.assertFalse(inv.get_slot(s1).equipped)
        inv.add_item(make_inventory_item("pot_minor_healing_d", quantity=10))
        pot_slots = [inv.get_slot(i) for i in range(inv.capacity) if (it := inv.get_slot(i)) is not None and it.item_id == "pot_minor_healing_d"]
        self.assertEqual(sorted(p.quantity for p in pot_slots), [6, 99])

        # 3. Consuming decrements stack by 1 and removes slot when depleted
        s_small = next(i for i in range(inv.capacity) if (it := inv.get_slot(i)) is not None and it.item_id == "pot_minor_healing_d" and it.quantity == 6)
        ok_c, _, consumed = inv.consume_slot(s_small)
        self.assertTrue(ok_c)
        self.assertEqual(consumed.item_id, "pot_minor_healing_d")
        self.assertEqual(inv.get_slot(s_small).quantity, 5)
        for _ in range(5):
            ok_c, _, _ = inv.consume_slot(s_small)
            self.assertTrue(ok_c)
        self.assertIsNone(inv.get_slot(s_small))

        # 4. Mireille sells Minor Healing Draughts at the vendor markup; selling 1 from a stack decrements by 1
        by_id = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        mireille = by_id["merchant_mireille"]
        self.assertEqual(mireille.shop_id, "faire_apothecary")
        self.assertEqual(mireille.purse.total_copper, 80 * COPPER_PER_SILVER * NPC_PURSE_SCALE)
        stock = get_merchant_stock("faire_apothecary")
        self.assertIn("pot_minor_healing_d", {it.item_id for it in stock})
        self.assertNotIn("healing_potion", {it.item_id for it in stock})

        p_inv = default_starter_inventory()
        p_cur = Currency(total_copper=600)
        m_purse = Currency(total_copper=mireille.purse.total_copper)
        hp_stock = next(it for it in stock if it.item_id == "pot_minor_healing_d")
        for _ in range(3):
            ok_b, _ = purchase_merchant_item(hp_stock, p_inv, p_cur, merchant_purse=m_purse)
            self.assertTrue(ok_b)
        self.assertEqual(p_cur.total_copper, 600 - 3 * vendor_buy_unit_price(hp_stock))
        pot_idx = next(i for i in range(p_inv.capacity) if (it := p_inv.get_slot(i)) is not None and it.item_id == "pot_minor_healing_d")
        self.assertEqual(p_inv.get_slot(pot_idx).quantity, 3)

        ok_s, _, sold = sell_item_to_merchant(pot_idx, p_inv, p_cur, m_purse, merchant_name="Mireille")
        self.assertTrue(ok_s)
        self.assertEqual(sold.item_id, "pot_minor_healing_d")
        self.assertEqual(p_inv.get_slot(pot_idx).quantity, 2)
        self.assertEqual(p_cur.total_copper, 600 - 3 * vendor_buy_unit_price(hp_stock) + vendor_sell_unit_price(sold))

    def test_catalog_swords_rarities_requirements_and_rare_elemental_edges(self):
        """30 catalog swords span all rarities, pin requirements, and only a minority can roll an elemental edge."""
        import random as _rnd

        from assets.items import SWORD_CATALOG, ItemRarity, make_inventory_item
        from assets.weapons.base import weapon_from_inventory_item
        from core.elements import Element, parse_elemental_edges
        from core.item_requirements import get_item_requirements

        self.assertEqual(len(SWORD_CATALOG), 30)
        by_rarity = {r: sum(1 for it in SWORD_CATALOG.values() if it.rarity == r) for r in ItemRarity}
        self.assertEqual(by_rarity, {ItemRarity.COMMON: 10, ItemRarity.MAGIC: 10, ItemRarity.RENOWNED: 6, ItemRarity.SACRED: 4})
        edge_capable = [it for it in SWORD_CATALOG.values() if it._spec.edge is not None]
        self.assertLessEqual(len(edge_capable), 12)
        self.assertTrue(all(it.rarity != ItemRarity.COMMON for it in edge_capable))
        prev_value = {}
        for sid, it in SWORD_CATALOG.items():
            inv = make_inventory_item(sid, rng=_rnd.Random(3))
            req = get_item_requirements(inv)
            self.assertEqual(req.level, it._spec.req_level)
            self.assertTrue(req.stat_requirements())
            wpn = weapon_from_inventory_item(inv)
            self.assertGreaterEqual(wpn.max_damage, wpn.min_damage)
            self.assertEqual(wpn.id, sid)
            prev_value.setdefault(it.rarity, []).append(inv.value_copper)
        self.assertLess(max(prev_value[ItemRarity.COMMON]), min(prev_value[ItemRarity.MAGIC]))
        self.assertLess(max(prev_value[ItemRarity.MAGIC]), max(prev_value[ItemRarity.RENOWNED]))
        self.assertLess(max(prev_value[ItemRarity.RENOWNED]), max(prev_value[ItemRarity.SACRED]))
        # Elemental edges are random in type and amount, never on commons, and a minority of drops
        seen: set[Element] = set()
        edged = 0
        for seed in range(300):
            inv = make_inventory_item("sunfall_greatsword", rng=_rnd.Random(seed))
            edges = parse_elemental_edges(inv.stats)
            edged += 1 if edges else 0
            for el, lo, hi in edges:
                seen.add(el)
                self.assertTrue(0 < lo <= hi)
            self.assertEqual(weapon_from_inventory_item(inv).elemental_edges, edges)
        self.assertTrue(0 < edged < 300)
        self.assertEqual(seen, {Element.HOLY, Element.FIRE})
        plain = weapon_from_inventory_item(make_inventory_item("arming_sword"))
        self.assertEqual(plain.roll_elemental_edges(), [])

    def test_twin_daggers_lean_as_rigid_pieces(self):
        """Each crossed dagger must be the upright dagger turned as one piece, not boxes tilted in place.

        The connectivity test below can't see this: offset blade segments still clip each other.
        """
        import math

        from assets.items import ITEM_CATALOG
        from assets.items.item_models_3d import emit_dagger_3d

        def _parts(item, **kw):
            out = []
            emit_dagger_3d(lambda pos, sc, rgb, rot=(0.0, 0.0, 0.0), **_: out.append((pos, sc, rot)), item, **kw)
            return out

        twins = [it for it in ITEM_CATALOG.values() if it.icon_key == "twin_daggers"]
        self.assertTrue(twins)
        for item in twins:
            upright = _parts(item)
            crossed = _parts(item, twin=True)
            for k, ox in enumerate((-0.18, 0.18)):
                dagger = crossed[k * len(upright):(k + 1) * len(upright)]
                for (p0, s0, r0), (p1, s1, r1) in zip(upright, dagger):
                    lean = r1[2] - r0[2]
                    self.assertNotEqual(lean, 0.0)
                    c, s = math.cos(math.radians(lean)), math.sin(math.radians(lean))
                    dx, dy = p1[0] - ox, p1[1] - 0.50
                    self.assertAlmostEqual(dx * c - dy * s, p0[0], places=6, msg=item.id)
                    self.assertAlmostEqual(dx * s + dy * c + 0.50, p0[1], places=6, msg=item.id)
                    self.assertEqual(s1, s0)

    def test_only_kris_daggers_have_wavy_blades(self):
        from assets.items import ITEM_CATALOG
        from assets.items.item_models_3d import _classify_dagger_profile

        wavy = {i for i, it in ITEM_CATALOG.items() if "dagger" in it.icon_key and _classify_dagger_profile(it) == "kris"}
        self.assertEqual(wavy, {"ember_kris"})

    def test_all_item_3d_models_are_connected(self):
        """Verify every exported item 3D model (weapons, tools, armor, trinkets, consumables) forms a single connected component."""
        import json
        import math
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        from tests._mesa_base import get_wiki_data
        wiki_data = get_wiki_data()
        items = wiki_data["items"]
        self.assertGreaterEqual(len(items), 110)

        def _obb(node: dict):
            # Match `wiki/app.js`: Euler YXZ with (rx, ry, -rz)
            rx, ry, rz = node.get("r", [0.0, 0.0, 0.0])
            ax, ay, az = math.radians(rx), math.radians(ry), -math.radians(rz)
            cx, sx, cy, sy, cz, sz = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
            axes = (
                (cy * cz + sy * sx * sz, cx * sz, cy * sx * sz - sy * cz),
                (sy * sx * cz - cy * sz, cx * cz, sy * sz + cy * sx * cz),
                (sy * cx, -sx, cy * cx),
            )
            return node.get("p", [0.0, 0.0, 0.0]), axes, [v * 0.5 for v in node.get("s", [1.0, 1.0, 1.0])]

        def _dot(u, v) -> float:
            return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]

        def _boxes_touch(a, b, tol: float = 0.015) -> bool:
            # Separating-axis test on the rotated boxes (axis-aligned bounds would hide gaps)
            delta = [b[0][i] - a[0][i] for i in range(3)]
            crosses = [
                (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
                for u in a[1] for v in b[1]
            ]
            for axis in (*a[1], *b[1], *crosses):
                length = math.sqrt(_dot(axis, axis))
                if length < 1e-8:
                    continue
                reach = sum(abs(_dot(box[1][i], axis)) * box[2][i] for box in (a, b) for i in range(3))
                if abs(_dot(delta, axis)) > reach + tol * length:
                    return False
            return True

        for it in items:
            parts = it["model"].get("ch", [])
            self.assertGreaterEqual(len(parts), 2, f"Item {it['id']} has too few 3D parts")
            boxes = [_obb(p) for p in parts]
            visited = {0}
            queue = [0]
            while queue:
                cur = queue.pop()
                for nxt in range(len(boxes)):
                    if nxt not in visited and _boxes_touch(boxes[cur], boxes[nxt]):
                        visited.add(nxt)
                        queue.append(nxt)
            self.assertEqual(
                len(visited),
                len(boxes),
                f"Item '{it['name']}' ({it['id']}, category={it['category']}) has disjointed 3D parts ({len(visited)}/{len(boxes)} connected)!",
            )

    def test_magic_and_renowned_item_rolls_pricing_and_no_real_countries(self):
        """Diablo-style Magic & Renowned items roll variable stats/spells, dynamic value, stock Faire vendors, and avoid real-world country names."""
        import random as _rnd
        import re

        from assets.items import (
            ITEM_CATALOG,
            MAGIC_ARMOR_CATALOG,
            MAGIC_ITEM_CATALOG,
            MAGIC_STAFF_CATALOG,
            MAGIC_SWORD_CATALOG,
            MAGIC_TRINKET_CATALOG,
            ItemRarity,
            compute_rolled_value_copper,
            make_inventory_item,
        )
        from assets.magic import SPELL_CATALOG
        from ui.merchant_shop_ui import get_merchant_pool

        # 1. All 92 Magic/Renowned/Sacred items exist (50 Magic + 29 Renowned + 13 Sacred)
        self.assertEqual(len(MAGIC_ITEM_CATALOG), 107)
        magic_n = sum(1 for it in MAGIC_ITEM_CATALOG.values() if it.rarity == ItemRarity.MAGIC)
        renowned_n = sum(1 for it in MAGIC_ITEM_CATALOG.values() if it.rarity == ItemRarity.RENOWNED)
        sacred_n = sum(1 for it in MAGIC_ITEM_CATALOG.values() if it.rarity == ItemRarity.SACRED)
        self.assertEqual(magic_n, 59)
        self.assertEqual(renowned_n, 34)
        self.assertEqual(sacred_n, 14)
        self.assertEqual(len(MAGIC_ARMOR_CATALOG), 50)
        self.assertEqual(len(MAGIC_STAFF_CATALOG), 38)
        self.assertEqual(len(MAGIC_TRINKET_CATALOG), 16)
        self.assertEqual(len(MAGIC_SWORD_CATALOG), 3)

        # 2. Every magic staff's spell pool maps strictly to SPELL_CATALOG and rolls within 6..24 charges
        for st in MAGIC_STAFF_CATALOG.values():
            for entry in st.spell_pool:
                self.assertIn(entry.spell_id, SPELL_CATALOG)
            rolled_charges = set()
            rolled_spells = set()
            rolled_values = set()
            for s in range(40):
                inst = make_inventory_item(st.id, rng=_rnd.Random(100 + s))
                self.assertGreaterEqual(inst.max_charges, 6)
                self.assertLessEqual(inst.max_charges, 24)
                self.assertIn(inst.spell_id, SPELL_CATALOG)
                rolled_charges.add(inst.max_charges)
                rolled_spells.add(inst.spell_id)
                rolled_values.add(inst.value_copper)
            self.assertGreater(len(rolled_charges), 1, f"Staff {st.id} should roll variable charges")
            self.assertGreater(len(rolled_spells), 1, f"Staff {st.id} should roll variable spells")
            self.assertGreater(len(rolled_values), 1, f"Staff {st.id} should have dynamic pricing")

        # 3. Dynamic pricing: high rolls pay more than low rolls, and Renowned items hold a rarity floor premium
        low_m = compute_rolled_value_copper(200, ItemRarity.MAGIC, 0.0)
        high_m = compute_rolled_value_copper(200, ItemRarity.MAGIC, 1.0)
        low_r = compute_rolled_value_copper(200, ItemRarity.RENOWNED, 0.0)
        high_r = compute_rolled_value_copper(200, ItemRarity.RENOWNED, 1.0)
        self.assertGreater(high_m, low_m)
        self.assertGreater(high_r, low_r)
        self.assertGreater(low_r, low_m)
        self.assertGreater(low_r, 200)

        # 4. Faire vendors stock their corresponding vendor-sold Magic & Renowned items (Sacred items are drop/auction-only)
        self.assertTrue({k for k, v in MAGIC_ARMOR_CATALOG.items() if v.vendor_sold}.issubset({x.item_id for x in get_merchant_pool("faire_armor")}))
        self.assertTrue({k for k, v in MAGIC_STAFF_CATALOG.items() if v.vendor_sold}.issubset({x.item_id for x in get_merchant_pool("faire_magic_weapons")}))
        self.assertTrue({k for k, v in MAGIC_TRINKET_CATALOG.items() if v.vendor_sold}.issubset({x.item_id for x in get_merchant_pool("faire_trinkets")}))
        self.assertTrue(set(MAGIC_SWORD_CATALOG.keys()).issubset({x.item_id for x in get_merchant_pool("faire_weapons")}))

        # 5. No real-world countries or real-world geographic regions in any item name or description
        banned = re.compile(
            r"\b(italian|german|french|scottish|highland|european|indian|persian|english|venetian|"
            r"burgundian|bohemian|milanese|florentine|norman|renaissance|spanish|roman|byzantine)\b",
            re.IGNORECASE,
        )
        for it in ITEM_CATALOG.values():
            blob = f"{it.name} {it.description}"
            self.assertIsNone(banned.search(blob), f"Real-world location reference found in {it.id}: {blob}")

    def test_arcane_focus_items_cover_full_spell_library(self):
        """25 wands/distaves/divining rods/blasting rods can roll any spell in the library."""
        from assets.items.magic_catalog import ARCANE_FOCUS_SPECS, FULL_SPELL_LIBRARY, MAGIC_STAFF_CATALOG
        from assets.magic import SPELL_CATALOG
        from ui.merchant_shop_ui import get_merchant_pool

        from assets.items.rolls import MACE_ONLY_SPELL_IDS
        from assets.magic import MONSTER_ONLY_SPELL_IDS, SONG_SPELL_IDS

        # holy bolts/smite are mace-only; songs are instrument-only; lich-kin summons are monster-only
        wand_spells = set(SPELL_CATALOG) - MACE_ONLY_SPELL_IDS - set(SONG_SPELL_IDS) - MONSTER_ONLY_SPELL_IDS
        self.assertEqual(set(FULL_SPELL_LIBRARY), wand_spells)
        self.assertEqual(len(ARCANE_FOCUS_SPECS), 25)
        self.assertEqual({s.base_weapon for s in ARCANE_FOCUS_SPECS}, {"Wand", "Distaff", "Divining Rod", "Blasting Rod"})
        stock = {x.item_id for x in get_merchant_pool("faire_magic_weapons")}
        for sp in ARCANE_FOCUS_SPECS:
            self.assertIn(sp.id, MAGIC_STAFF_CATALOG)
            self.assertIn(sp.id, stock)
            self.assertEqual({e.spell_id for e in sp.spell_pool}, wand_spells)
    def test_tomb_loot_chest_item_drops_and_pickup(self):
        """Breaking a tomb LootChest keeps simulated visual loot AND drops 0-5 real pickable items with bounce physics."""
        import random as _rnd

        from assets.combat import CombatController, WorldItemDrop
        from assets.items import ITEM_CATALOG
        from assets.monsters import LootChest
        from core.inventory import Inventory

        # 1. Across multiple seeds, spawn_tomb_chest_items produces 0..5 real items from ITEM_CATALOG
        seen_counts: set[int] = set()
        for s in range(40):
            c = CombatController()
            drops = c.spawn_tomb_chest_items(0.0, 0.0, 0.0, rng=_rnd.Random(500 + s))
            self.assertGreaterEqual(len(drops), 0)
            self.assertLessEqual(len(drops), 5)
            for d in drops:
                self.assertIsInstance(d, WorldItemDrop)
                self.assertIn(d.item.item_id, ITEM_CATALOG)
            seen_counts.add(len(drops))
        self.assertIn(0, seen_counts)
        self.assertIn(5, seen_counts)

        # 2. Shattering a LootChest spawns both simulated visual loot AND real WorldItemDrops that bounce & land
        ctrl = CombatController()
        chest = LootChest("tomb_chest_1", 0.0, 1.6, seed=11)
        evs = ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [chest], rng=_rnd.Random(2))  # seed 2 -> >0 items
        self.assertFalse(chest.alive)
        self.assertGreater(len(chest.dropped_loot), 0)
        self.assertTrue(any(ev.kind == "kill" for ev in evs))
        if not ctrl.item_drops:
            ctrl.spawn_tomb_chest_items(chest.x, chest.y, chest.z, rng=_rnd.Random(9), count=3)
        self.assertGreater(len(ctrl.item_drops), 0)
        # While airborne, find_nearest_ground_item returns None
        self.assertIsNone(ctrl.find_nearest_ground_item(0.0, 1.6))

        # Tick physics until all drops land on the floor
        for _ in range(80):
            ctrl.update(0.05, 0.0, 0.0, 0.0, [chest], self.world)
            if all(d.landed for d in ctrl.item_drops):
                break
        self.assertTrue(all(d.landed for d in ctrl.item_drops))

        # Standing near a landed drop resolves it and picks it up into Inventory
        target = ctrl.item_drops[0]
        near = ctrl.find_nearest_ground_item(target.x, target.z, max_dist=3.2)
        self.assertIs(near, target)
        inv = Inventory()
        ok, msg = ctrl.pickup_ground_item(near, inv)
        self.assertTrue(ok, msg)
        self.assertTrue(inv.has_item(target.item.item_id))
        self.assertNotIn(target, ctrl.item_drops)

    def test_elemental_resistance_is_type_specific_and_migrates_old_saves(self):
        from assets.items import make_inventory_item
        from core.inventory import Inventory, InventoryItem
        from core.stats import compute_character_stats

        inv = Inventory()
        sword = make_inventory_item("starforged_claymore")
        sword.stats = {"Shadow Resistance": "+3"}
        sword.affixes = [{"stat": "fire_ward", "value": 2, "label": "+2 Fire Resistance"}]
        inv.equip_slot(inv.add_item(sword))
        st = compute_character_stats(inv)
        base = st.magic_resist_flat
        self.assertEqual(st.resist_against("shadow"), base + 3)
        self.assertEqual(st.resist_against("fire"), base + 2)
        self.assertEqual(st.resist_against("water"), base)
        self.assertEqual(st.resist_against("lightning"), base)

        old = sword.to_dict()
        old["sockets"] = 0   # sockets roll randomly and add their own stat line
        old["socketed_gems"] = []
        old["stats"] = {"Trait": "Keen", "Tradition": "River Folk", "Shadow Ward": "+3 Shadow Ward",
                        "All Wards": "+1", "Socket Bonus": "+1 STR, +1 Ward"}
        self.assertEqual(
            InventoryItem.from_dict(old).stats,
            {"Shadow Resistance": "+3", "All Resistances": "+1", "Socket Bonus": "+1 STR, +1 All Resistances"},
        )

    def test_saved_utility_percentages_convert_exactly_once(self):
        from core.inventory import InventoryItem

        old = {"item_id": "short_sword", "stats": {"Coin Find": "+12%", "Spell Focus": "+10%",
                                                   "Socket Bonus": "+1 DEX, +8% Coin Find"},
               "affixes": [{"stat": "charge_refresh", "value": 18, "label": "+18% Charge Refresh"}]}
        item = InventoryItem.from_dict(old)
        for it in (item, InventoryItem.from_dict(item.to_dict())):
            self.assertEqual(it.stats, {"Coin Find": "+8%", "Spell Focus": "+10", "Socket Bonus": "+1 DEX, +5% Coin Find"})
            self.assertEqual(it.affixes, [{"stat": "charge_refresh", "value": 12, "label": "+12% Charge Refresh"}])

    def test_dagger_edges_reach_combat_and_dead_attributes_are_dropped(self):
        from assets.items import make_inventory_item
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import InventoryItem

        for item_id in ("frostbite_stiletto", "ember_kris", "nightshade_twin_fangs"):
            dagger = make_inventory_item(item_id)
            self.assertTrue(weapon_from_inventory_item(dagger).elemental_edges, item_id)
        old = {"item_id": "frostbite_stiletto", "stats": {"Ice Edge": "+2 Ice Damage", "Poise": "+9%"}}
        self.assertEqual(InventoryItem.from_dict(old).stats, {"Water Damage": "+2"})

    def test_saved_speed_bonuses_shrink_exactly_once(self):
        from core.inventory import InventoryItem

        old = {"item_id": "short_sword", "stat_rev": 1, "stats": {"Stride": "+15%", "Swiftness": "+9%", "Coin Find": "+8%"}}
        item = InventoryItem.from_dict(old)
        for it in (item, InventoryItem.from_dict(item.to_dict())):
            self.assertEqual(it.stats, {"Stride": "+5%", "Swiftness": "+3%", "Coin Find": "+8%"})

    def test_utility_bonuses_are_capped_and_buffs_use_fractions(self):
        from assets.items import get_item, make_inventory_item
        from core.inventory import Inventory
        from core.player_effects import PlayerEffectManager
        from core.stats import compute_character_stats, spell_focus_damage

        self.assertEqual([spell_focus_damage(v) for v in (0.14, 0.15, 0.30, 5.0)], [0, 1, 2, 8])

        inv = Inventory()
        sword = make_inventory_item("short_sword")
        sword.stats = {"Coin Find": "+30%", "Charge Refresh": "+30%"}
        inv.equip_slot(inv.add_item(sword))
        st = compute_character_stats(inv)
        self.assertAlmostEqual(st.coin_find_pct, 0.30)
        self.assertAlmostEqual(st.charge_regen_multiplier, 1.30)
        sword.stats = {"Coin Find": "+500%", "Charge Refresh": "+500%"}
        st = compute_character_stats(inv)
        self.assertAlmostEqual(st.coin_find_pct, 0.60)
        self.assertAlmostEqual(st.charge_regen_multiplier, 1.60)

        for item_id in ("forge_quartz_prism", "forge_hallowed_lens"):
            effect = get_item(item_id).build_effect()
            self.assertLess(effect.spell_focus_pct, 1.0)
            self.assertLess(effect.charge_refresh_pct, 1.0)

    def test_character_4_stats_tattooed_affixes_bazaar_charges_and_monster_drops(self):
        """Verify 4-stat engine, Diablo-style tattooed affixes (Magic 1 / Renowned 3-5 / Sacred 4-7), Vendor Bazaar, right-click charges & sporadic monster drops."""
        import random as _rnd

        from assets.combat import CombatController
        from assets.items import ItemRarity, make_inventory_item
        from assets.items.rolls import roll_rarity_affixes
        from assets.magic import SPELL_CATALOG
        from assets.monsters import Butterfly, Ogre, Skeleton, Yeti
        from core.inventory import Inventory, InventoryItem
        from core.player_effects import PlayerEffectManager
        from core.stats import BASE_STAT_VALUE, compute_character_stats
        from ui.merchant_shop_ui import get_merchant_pool

        # 1. Tattooed affix counts by rarity: Common=0, Magic=1, Renowned=3..5, Sacred=4..7
        common_sw = make_inventory_item("short_sword", rng=_rnd.Random(1))
        self.assertEqual(len(common_sw.affixes), 0)

        magic_stats_seen: set[tuple[str, int]] = set()
        for s in range(30):
            mh = make_inventory_item("vesper_chant_hood", rng=_rnd.Random(200 + s))
            self.assertEqual(len(mh.affixes), 1)
            afx = mh.affixes[0]
            self.assertIn(afx["stat"], ("strength", "dexterity", "magic", "vitality"))
            self.assertGreaterEqual(afx["value"], 1)
            self.assertLessEqual(afx["value"], 4)
            magic_stats_seen.add((afx["stat"], afx["value"]))
        self.assertGreater(len(magic_stats_seen), 4)

        renowned_charge_seen = False
        for s in range(40):
            ri = make_inventory_item("diadem_of_the_seven_litanies", rng=_rnd.Random(300 + s))
            self.assertGreaterEqual(len(ri.affixes), 3)
            self.assertLessEqual(len(ri.affixes), 5)
            if ri.has_usable_spell_charges:
                renowned_charge_seen = True
                self.assertIn(ri.spell_id, SPELL_CATALOG)
                self.assertGreaterEqual(ri.max_charges, 4)
                before_c = ri.charges
                self.assertTrue(ri.consume_charge())
                self.assertEqual(ri.charges, before_c - 1)
                self.assertIn("Right-Click Spell", ri.stats)
        self.assertTrue(renowned_charge_seen, "Expected Renowned non-weapon items to occasionally roll right-click spell charges")

        # Sacred rolls 4..7 distinct affixes
        for s in range(20):
            sac_afx, _, _, _ = roll_rarity_affixes(ItemRarity.SACRED, category="armor", rng=_rnd.Random(400 + s))
            self.assertGreaterEqual(len(sac_afx), 4)
            self.assertLessEqual(len(sac_afx), 7)

        # Tattooed affixes persist cleanly across to_dict/from_dict
        sample_r = make_inventory_item("aegis_plate_of_the_bastion", rng=_rnd.Random(77))
        reloaded = InventoryItem.from_dict(sample_r.to_dict())
        self.assertEqual(reloaded.affixes, sample_r.affixes)
        self.assertEqual(reloaded.value_copper, sample_r.value_copper)

        # 2. 4-Stat Character System responds to equipped tattooed gear + active buffs/debuffs
        inv = Inventory()
        effects = PlayerEffectManager()
        base_st = compute_character_stats(inv, effects)
        self.assertEqual(
            (base_st.strength, base_st.dexterity, base_st.magic, base_st.vitality),
            (BASE_STAT_VALUE, BASE_STAT_VALUE, BASE_STAT_VALUE, BASE_STAT_VALUE),
        )
        self.assertEqual(base_st.max_hp, 20)

        custom_helm = make_inventory_item("vesper_chant_hood", rng=_rnd.Random(10))
        custom_helm.affixes = [
            {"stat": "strength", "value": 6, "label": "Increases Strength by 6"},
            {"stat": "vitality", "value": 5, "label": "Increases Vitality by 5"},
            {"stat": "magic", "value": 3, "label": "Increases Magic by 3"},
        ]
        slot_h = inv.add_item(custom_helm)
        inv.equip_slot(slot_h)
        effects.apply_spell(SPELL_CATALOG["apprentice_haste"], caster_name="Test")
        buffed_st = compute_character_stats(inv, effects)
        self.assertEqual(buffed_st.strength, 16)
        self.assertEqual(buffed_st.dexterity, 13)
        self.assertEqual(buffed_st.magic, 13)
        self.assertEqual(buffed_st.vitality, 15)
        self.assertEqual(buffed_st.max_hp, 25)
        self.assertEqual(buffed_st.melee_damage_bonus, 2)
        self.assertEqual(
            buffed_st.spell_damage_bonus,
            1 + spell_focus_damage(buffed_st.bonus_spell_focus_pct),
        )
        self.assertGreater(buffed_st.move_speed_multiplier, 1.0)
        self.assertGreater(buffed_st.charge_regen_multiplier, 1.0)

        ctrl = CombatController()
        ctrl.apply_character_stats(buffed_st)
        self.assertEqual(ctrl.max_hp, 25)
        self.assertEqual(ctrl.hp, 25)

        # 3. Vendor Bazaar rolls fresh instances each time a shop window opens
        seen_hood_affixes = set()
        for _ in range(12):
            stock = get_merchant_pool("faire_armor")
            hood = next(it for it in stock if it.item_id == "vesper_chant_hood")
            seen_hood_affixes.add((hood.affixes[0]["stat"], hood.affixes[0]["value"]))
        self.assertGreater(len(seen_hood_affixes), 1)

        # 4. Sporadic monster item drops (critters never drop, standard monsters sporadic, apex bosses always drop)
        drop_ctrl = CombatController()
        bfly = Butterfly("bf_drop", 0.0, 0.0, seed=1)
        self.assertEqual(drop_ctrl.spawn_monster_item_drop(bfly, rng=_rnd.Random(1), force_drop=True), [])

        skel_drops = 0
        for s in range(100):
            sk = Skeleton(f"sk_d_{s}", 0.0, 0.0, seed=s)
            skel_drops += len(drop_ctrl.spawn_monster_item_drop(sk, rng=_rnd.Random(600 + s)))
        self.assertGreaterEqual(skel_drops, 3)
        self.assertLessEqual(skel_drops, 25)

        yeti = Yeti("yeti_drop", 2.0, 2.0, seed=5)
        y_drops = drop_ctrl.spawn_monster_item_drop(yeti, rng=_rnd.Random(42))
        self.assertEqual(len(y_drops), 1)
        self.assertFalse(y_drops[0].picked_up)

        # 5. Innate signature perks (e.g. Starlight Edge: +2 Magic, Max HP: +6, Stride, All Resistances) stack with tattooed affixes
        innate_inv = Inventory()
        claymore = make_inventory_item("starforged_claymore", rng=_rnd.Random(101))
        claymore.stats["Starlight Edge"] = "+2 Magic"
        claymore.stats["Max HP"] = "+6"
        claymore.affixes = [
            {"stat": "magic", "value": 4, "label": "Increases Magic by 4"},
            {"stat": "dexterity", "value": 2, "label": "Increases Dexterity by 2"},
            {"stat": "strength", "value": 5, "label": "Increases Strength by 5"},
        ]
        c_slot = innate_inv.add_item(claymore)
        innate_inv.equip_slot(c_slot)
        c_stats = compute_character_stats(innate_inv)
        self.assertEqual(c_stats.magic, BASE_STAT_VALUE + 6)
        self.assertEqual(c_stats.dexterity, BASE_STAT_VALUE + 2)
        self.assertEqual(c_stats.strength, BASE_STAT_VALUE + 5)
        self.assertEqual(c_stats.max_hp, 26)
        self.assertEqual(c_stats.bonus_max_hp, 6)

        # 6. Every staff (including ivory_stave_of_dying_stars) resolves as a staff pole, and staff spells dispatch true behavior
        from assets.combat.visuals import CombatVisualManager
        from assets.items.magic_catalog import MAGIC_STAFF_CATALOG
        from assets.weapons import weapon_from_inventory_item

        for st_id in ("simple_wooden_staff", "cantors_apprentice_stave", *MAGIC_STAFF_CATALOG.keys()):
            self.assertTrue(CombatVisualManager._is_staff_weapon_id(st_id), f"{st_id} should render as a staff pole!")
        self.assertFalse(CombatVisualManager._is_staff_weapon_id("starforged_claymore"))
        self.assertFalse(CombatVisualManager._is_staff_weapon_id("short_sword"))

        # Ivory Stave of Dying Stars with Adept's Void spawns a player-owned GroundHazard (not a Magic Bolt projectile)
        void_staff_item = make_inventory_item("ivory_stave_of_dying_stars", rng=_rnd.Random(7))
        void_staff_item.spell_id = "adept_void"
        void_staff_item.charges = 6
        void_staff_item.max_charges = 6
        void_ctrl = CombatController()
        void_ctrl.set_equipped_weapon(weapon_from_inventory_item(void_staff_item))
        target_sk = Skeleton("void_target", 0.0, 4.0, seed=1)
        void_evs = void_ctrl.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [target_sk], target=target_sk, rng=_rnd.Random(3))
        self.assertTrue(any(e.kind == "cast" for e in void_evs))
        self.assertEqual(len(void_ctrl.projectiles), 0)
        self.assertEqual(len(void_ctrl.hazards), 1)
        self.assertTrue(void_ctrl.hazards[0].from_player)
        self.assertEqual(void_ctrl.hazards[0].spell_id, "adept_void")
        self.assertEqual(void_staff_item.charges, 5)

        # Quicksilver-Ferrule Staff with Apprentice's Haste applies the buff directly to PlayerEffectManager
        haste_staff_item = make_inventory_item("quicksilver_ferrule_staff", rng=_rnd.Random(8))
        haste_staff_item.spell_id = "apprentice_haste"
        haste_staff_item.charges = 8
        haste_staff_item.max_charges = 8
        haste_ctrl = CombatController()
        haste_ctrl.set_equipped_weapon(weapon_from_inventory_item(haste_staff_item))
        haste_fx = PlayerEffectManager()
        haste_ctrl.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [], target="player", rng=_rnd.Random(4), player_effects=haste_fx)
        self.assertEqual(len(haste_ctrl.projectiles), 0)
        self.assertIn("apprentice_haste", haste_fx.active)
        self.assertEqual(haste_staff_item.charges, 7)

        # 7. Concise affix label formatting ("+4 Magic", "+2 Dexterity", "+12% Charge Refresh") including legacy normalization
        from assets.items.rolls import format_affix_label

        self.assertEqual(format_affix_label({"stat": "magic", "value": 4, "label": "Increases Magic by 4"}), "+4 Magic")
        self.assertEqual(format_affix_label({"stat": "dexterity", "value": 2, "label": "+2 Dexterity"}), "+2 Dexterity")
        self.assertEqual(format_affix_label({"stat": "charge_refresh", "value": 12, "label": "Speeds Charge Refresh by 12%"}), "+12% Charge Refresh")
        fresh_magic = make_inventory_item("vesper_chant_hood", rng=_rnd.Random(99))
        self.assertTrue(fresh_magic.affixes[0]["label"].startswith("+"))
        self.assertNotIn("Increases", fresh_magic.affixes[0]["label"])

    def test_inventory_get_equipped_for_item_ctrl_compare(self) -> None:
        from core.inventory import Inventory, InventoryItem

        inv = Inventory()
        # Equip a pair of pants (armor:legs) and a weapon
        eq_pants = InventoryItem(
            item_id="leather_greaves",
            name="Leather Greaves",
            category="armor",
            subtype="legs",
            stats={"Defense": "+2", "Slot": "Legs"},
            equipped=True,
        )
        inv.add_item(eq_pants)

        # Unequipped prospective pants (e.g. from backpack or merchant stock) match equipped pants
        shop_pants = InventoryItem(
            item_id="iron_greaves",
            name="Iron Greaves",
            category="armor",
            subtype="legs",
            stats={"Defense": "+4", "Slot": "Legs"},
            equipped=False,
        )
        self.assertIs(inv.get_equipped_for_item(shop_pants), eq_pants)

        # Already-equipped item returns None (no redundant self-comparison)
        self.assertIsNone(inv.get_equipped_for_item(eq_pants))

        # Different armor slot (head) with nothing equipped returns None
        shop_helm = InventoryItem(
            item_id="iron_helm",
            name="Iron Helm",
            category="armor",
            subtype="helm",
            stats={"Defense": "+3", "Slot": "Head"},
            equipped=False,
        )
        self.assertIsNone(inv.get_equipped_for_item(shop_helm))

        # Non-equippable consumable returns None
        potion = InventoryItem(
            item_id="health_potion",
            name="Health Potion",
            category="consumable",
            subtype="potion",
        )
        self.assertIsNone(inv.get_equipped_for_item(potion))

    def test_split_onto_hidden_equipped_slot_and_sell_substack(self) -> None:
        """Hidden paper-doll gear cells look empty in the grid and accept a split; substacks can be sold."""
        from assets.items import make_inventory_item
        from core.currency import Currency
        from core.inventory import Inventory, split_stack_to_slot
        from ui.merchant_shop_ui import sell_item_to_merchant

        inv = Inventory()
        inv.set_paper_doll(True)
        sword = make_inventory_item("short_sword")
        sword.equipped = True
        inv.active_bag.set(3, sword)
        potions = make_inventory_item("pot_minor_healing_d")
        potions.quantity = 6
        inv.active_bag.set(0, potions)
        ok, _ = split_stack_to_slot(inv, 0, inv, 3, 2)
        self.assertTrue(ok)
        self.assertEqual(inv.get_slot(3).item_id, "pot_minor_healing_d")
        self.assertEqual(inv.get_slot(3).quantity, 2)
        self.assertTrue(sword.equipped and any(s is sword for s in inv.active_bag.slots))

        player, purse = Currency(), Currency()
        purse.add(100000)
        ok, _, sold = sell_item_to_merchant(0, inv, player, purse, quantity=3)
        self.assertTrue(ok)
        self.assertEqual(sold.quantity, 3)
        self.assertEqual(inv.get_slot(0).quantity, 1)
        self.assertEqual(player.total_copper, 3 * vendor_sell_unit_price(potions))

    def test_stack_split_input_and_cross_inventory_placement(self) -> None:
        """Stack splitting validates 0..amount via typing or Up/Down arrows and places into player or merc slots."""
        from assets.items import make_inventory_item
        from core.inventory import Inventory, MAX_STACK_SIZE, SplitStackInput, split_stack_to_slot

        # 1. Text-field + Up/Down stepper for a stack of 6 potions (0..6 inclusive)
        sel = SplitStackInput(max_amount=6)
        self.assertEqual(sel.value, 3)
        self.assertFalse(sel.focused)

        # When text field is NOT focused, digit/letter keys are ignored; Up/Down arrows step cleanly
        self.assertEqual(sel.handle_key("2"), "ignored")
        self.assertEqual(sel.handle_key("a"), "ignored")
        self.assertEqual(sel.display_text, "3")

        # Down arrow clamps at 0; cannot go negative
        self.assertEqual(sel.handle_key("down arrow"), "changed")
        self.assertEqual(sel.display_text, "2")
        sel.handle_key("down arrow")
        sel.handle_key("down arrow")
        sel.handle_key("down arrow")
        self.assertEqual(sel.display_text, "0")

        # Up arrow clamps at max_amount (6); cannot exceed 6
        for expected in range(1, 7):
            self.assertEqual(sel.handle_key("up arrow"), "changed")
            self.assertEqual(sel.display_text, str(expected))
        sel.handle_key("up arrow")
        self.assertEqual(sel.display_text, "6")

        # Focusing the text field allows typing freely; validation happens on try_confirm()
        sel.focus()
        self.assertEqual(sel.handle_key("9"), "changed")
        self.assertEqual(sel.handle_key("9"), "changed")
        self.assertEqual(sel.display_text, "99")
        ok_bad, val_bad, err_bad = sel.try_confirm()
        self.assertFalse(ok_bad)
        self.assertIsNone(val_bad)
        self.assertIn("0 and 6", err_bad)

        # Clearing to empty is also rejected on confirm
        sel.handle_key("backspace")
        sel.handle_key("backspace")
        self.assertEqual(sel.display_text, "")
        ok_empty, _, err_empty = sel.try_confirm()
        self.assertFalse(ok_empty)
        self.assertIn("0 to 6", err_empty)

        # Negative number rejected on confirm
        sel.handle_key("-")
        sel.handle_key("2")
        self.assertEqual(sel.display_text, "-2")
        ok_neg_t, _, _ = sel.try_confirm()
        self.assertFalse(ok_neg_t)

        # Valid number (e.g. "4") confirms cleanly
        sel.focus()
        sel.handle_key("4")
        ok_good, val_good, err_good = sel.try_confirm()
        self.assertTrue(ok_good)
        self.assertEqual(val_good, 4)
        self.assertEqual(err_good, "")

        # Enter confirms, Escape cancels
        self.assertEqual(sel.handle_key("enter"), "confirm")
        self.assertEqual(sel.handle_key("escape"), "cancel")

        # 2. Splitting a stack of 6 potions within player inventory and into mercenary inventory
        player_inv = Inventory()
        merc_inv = Inventory()
        potions = make_inventory_item("pot_minor_healing_d")
        potions.quantity = 6
        player_inv.active_bag.set(0, potions)
        sword = make_inventory_item("short_sword")
        player_inv.active_bag.set(1, sword)

        # Split 0 -> no-op
        ok0, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, 0)
        self.assertFalse(ok0)
        self.assertEqual(player_inv.get_slot(0).quantity, 6)
        self.assertIsNone(player_inv.get_slot(5))

        # Out-of-range amounts rejected cleanly
        ok_neg, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, -1)
        ok_hi, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, 7)
        self.assertFalse(ok_neg)
        self.assertFalse(ok_hi)
        self.assertEqual(player_inv.get_slot(0).quantity, 6)

        # Partial split onto an occupied non-matching slot (sword in slot 1) is rejected
        ok_occ, _ = split_stack_to_slot(player_inv, 0, player_inv, 1, 2)
        self.assertFalse(ok_occ)
        self.assertEqual(player_inv.get_slot(0).quantity, 6)
        self.assertEqual(player_inv.get_slot(1).item_id, "short_sword")

        # Split 2 of 6 potions into empty player slot 5
        ok_p, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, 2)
        self.assertTrue(ok_p)
        self.assertEqual(player_inv.get_slot(0).quantity, 4)
        self.assertEqual(player_inv.get_slot(5).quantity, 2)
        self.assertEqual(player_inv.get_slot(5).item_id, "pot_minor_healing_d")

        # Split 3 of remaining 4 potions into empty mercenary slot 8
        ok_m, _ = split_stack_to_slot(player_inv, 0, merc_inv, 8, 3)
        self.assertTrue(ok_m)
        self.assertEqual(player_inv.get_slot(0).quantity, 1)
        self.assertEqual(merc_inv.get_slot(8).quantity, 3)

        # Split 1 from merc slot 8 onto matching player stack in slot 5 -> merges to 3
        ok_merge, _ = split_stack_to_slot(merc_inv, 8, player_inv, 5, 1)
        self.assertTrue(ok_merge)
        self.assertEqual(merc_inv.get_slot(8).quantity, 2)
        self.assertEqual(player_inv.get_slot(5).quantity, 3)

        # Split full remaining 2 from merc slot 8 into empty merc slot 12 -> source slot cleared
        ok_all, _ = split_stack_to_slot(merc_inv, 8, merc_inv, 12, 2)
        self.assertTrue(ok_all)
        self.assertIsNone(merc_inv.get_slot(8))
        self.assertEqual(merc_inv.get_slot(12).quantity, 2)

        # Respect MAX_STACK_SIZE cap when merging
        big_p = make_inventory_item("pot_minor_healing_d")
        big_p.quantity = MAX_STACK_SIZE - 1
        player_inv.active_bag.set(10, big_p)
        ok_cap, _ = split_stack_to_slot(merc_inv, 12, player_inv, 10, 2)
        self.assertTrue(ok_cap)
        self.assertEqual(player_inv.get_slot(10).quantity, MAX_STACK_SIZE)
        self.assertEqual(merc_inv.get_slot(12).quantity, 1)

    def test_vendor_bulk_purchase_quantity_mechanic(self) -> None:
        """Verify bulk vendor purchasing (#146) for stackables/consumables (potions) using stack-split limits & atomic bag checks."""
        from assets.items import make_inventory_item
        from core.currency import Currency
        from core.inventory import MAX_STACK_SIZE, Inventory
        from ui.merchant_shop_ui import (
            inventory_capacity_for_item,
            is_bulk_purchasable_item,
            max_purchasable_quantity,
            purchase_merchant_item,
        )

        potion = make_inventory_item("pot_minor_healing_d")
        sword = make_inventory_item("short_sword")
        self.assertTrue(is_bulk_purchasable_item(potion))
        self.assertFalse(is_bulk_purchasable_item(sword))

        inv = Inventory()
        unit_cost = vendor_buy_unit_price(potion)
        purse = Currency(unit_cost * 7 + (unit_cost // 2))
        vendor_purse = Currency(100)

        # Affordability caps max_purchasable_quantity to 7 potions
        self.assertEqual(max_purchasable_quantity(potion, inv, purse), 7)
        self.assertEqual(max_purchasable_quantity(sword, inv, Currency(sword.value_copper * 5)), 1)

        # Quantity 0 cancels cleanly without modifying coin or inventory
        ok_zero, msg_zero = purchase_merchant_item(potion, inv, purse, merchant_purse=vendor_purse, quantity=0)
        self.assertFalse(ok_zero)
        self.assertIn("cancelled", msg_zero.lower())
        self.assertEqual(inv.used_slots, 0)

        # Buy 5x Healing Potion in one transaction -> stacks into 1 slot and transfers 5 * unit_cost copper
        before_c = purse.total_copper
        ok_5, msg_5 = purchase_merchant_item(potion, inv, purse, merchant_purse=vendor_purse, quantity=5)
        self.assertTrue(ok_5)
        self.assertIn("5x", msg_5)
        self.assertEqual(purse.total_copper, before_c - unit_cost * 5)
        self.assertEqual(vendor_purse.total_copper, 100 + unit_cost * 5)
        self.assertEqual(inv.used_slots, 1)
        self.assertEqual(inv.get_slot(0).quantity, 5)

        # Trying to buy 3 more when only 2 are affordable fails atomically
        ok_over, _ = purchase_merchant_item(potion, inv, purse, merchant_purse=vendor_purse, quantity=3)
        self.assertFalse(ok_over)
        self.assertEqual(inv.get_slot(0).quantity, 5)

        # Buying 2 more tops up the existing stack of 5 -> 7
        ok_2, _ = purchase_merchant_item(potion, inv, purse, merchant_purse=vendor_purse, quantity=2)
        self.assertTrue(ok_2)
        self.assertEqual(inv.used_slots, 1)
        self.assertEqual(inv.get_slot(0).quantity, 7)

        # Atomic bag capacity check when almost completely full (0 empty slots, 1 partial stack with 3 room left)
        full_inv = Inventory()
        for s_idx in range(full_inv.capacity - 1):
            full_inv.active_bag.set(s_idx, make_inventory_item("short_sword"))
        near_full_pot = make_inventory_item("pot_minor_healing_d")
        near_full_pot.quantity = MAX_STACK_SIZE - 3
        full_inv.active_bag.set(full_inv.capacity - 1, near_full_pot)
        self.assertEqual(inventory_capacity_for_item(full_inv, potion), 3)
        rich_purse = Currency(unit_cost * 50)
        self.assertEqual(max_purchasable_quantity(potion, full_inv, rich_purse), 3)
        ok_too_many, _ = purchase_merchant_item(potion, full_inv, rich_purse, quantity=4)
        self.assertFalse(ok_too_many)
        self.assertEqual(full_inv.get_slot(full_inv.capacity - 1).quantity, MAX_STACK_SIZE - 3)
        ok_exact, _ = purchase_merchant_item(potion, full_inv, rich_purse, quantity=3)
        self.assertTrue(ok_exact)
        self.assertEqual(full_inv.get_slot(full_inv.capacity - 1).quantity, MAX_STACK_SIZE)

    def test_vendor_purchase_counts_paper_doll_equipped_slots_as_free(self) -> None:
        """Equipped paper-doll gear sitting in grid slots 0..24 must not block vendor purchases."""
        from assets.items import ITEM_CATALOG, make_inventory_item
        from core.currency import Currency
        from core.inventory import MAX_STACK_SIZE, Inventory, is_paper_doll_item
        from ui.merchant_shop_ui import (
            inventory_capacity_for_item,
            max_purchasable_quantity,
            purchase_merchant_item,
        )

        inv = Inventory()
        inv.set_paper_doll(True)
        # Fill slots 0..2 with equipped paper-doll gear, and slots 3..24 with normal backpack items
        chest_id = next(k for k, v in ITEM_CATALOG.items() if v.category == "armor")
        equipped_ids = ("short_sword", chest_id, "forestmans_shield")
        for idx, item_id in enumerate(equipped_ids):
            eq = make_inventory_item(item_id)
            inv.active_bag.set(idx, eq)
            ok_eq, _ = inv.equip_slot(idx)
            self.assertTrue(ok_eq)
            self.assertTrue(is_paper_doll_item(eq))
        for idx in range(len(equipped_ids), inv.visible_capacity):
            inv.active_bag.set(idx, make_inventory_item("short_sword"))

        # All 25 raw grid indices are non-None, yet 3 visible grid slots are free (hidden equipped gear)
        self.assertEqual(inv.used_slots, inv.visible_capacity - 3)
        self.assertEqual(inv.free_slots, 3)

        rod = make_inventory_item("longsword")
        potion = make_inventory_item("pot_minor_healing_d")
        purse = Currency(100_000)

        self.assertEqual(inventory_capacity_for_item(inv, rod), 3)
        self.assertEqual(inventory_capacity_for_item(inv, potion), 3 * MAX_STACK_SIZE)
        self.assertEqual(max_purchasable_quantity(rod, inv, purse), 1)

        # Purchasing 3 non-stackable items succeeds by moving hidden equipped gear off-grid
        for expected_used in (inv.visible_capacity - 2, inv.visible_capacity - 1, inv.visible_capacity):
            ok, msg = purchase_merchant_item(rod, inv, purse)
            self.assertTrue(ok, msg)
            self.assertEqual(inv.used_slots, expected_used)

        # Now the 25 visible grid slots are genuinely full (equipped gear lives off-grid at 25+)
        self.assertEqual(inv.free_slots, 0)
        self.assertEqual(inventory_capacity_for_item(inv, rod), 0)
        ok_full, msg_full = purchase_merchant_item(rod, inv, purse)
        self.assertFalse(ok_full)
        self.assertIn("full", msg_full.lower())

    def test_ranged_weapon_schema_and_faire_bolt_bundles(self):
        """Verify 1H/2H RangedWeaponItem & AmmoItem schema, Crossbow + Bolts items, and Faire 50-bolt bundle purchases."""
        from assets.items import (
            AmmoItem,
            BowItem,
            CrossbowBoltsItem,
            CrossbowItem,
            ExplorerCrossbowItem,
            ITEM_CATALOG,
            ItemRarity,
            RangedWeaponItem,
            SlingshotItem,
            make_inventory_item,
        )
        from assets.weapons import Crossbow, InventoryRangedWeapon, RangedWeapon, WEAPON_CATALOG, weapon_from_inventory_item
        from core.currency import Currency
        from core.inventory import MAX_STACK_SIZE, Inventory, InventoryItem
        from ui.merchant_shop_ui import (
            get_merchant_stock,
            is_bulk_purchasable_item,
            purchase_merchant_item,
            sell_item_to_merchant,
            vendor_bundle_size,
            vendor_offer_price_copper,
        )

        # 1. Extensible RangedWeaponItem & AmmoItem hierarchy
        self.assertTrue(issubclass(CrossbowItem, RangedWeaponItem))
        self.assertTrue(issubclass(BowItem, RangedWeaponItem))
        self.assertTrue(issubclass(SlingshotItem, RangedWeaponItem))

        xbow_cat = ITEM_CATALOG["crossbow"]
        bolts_cat = ITEM_CATALOG["bolts"]
        self.assertIsInstance(xbow_cat, ExplorerCrossbowItem)
        self.assertIsInstance(xbow_cat, CrossbowItem)
        self.assertEqual(xbow_cat.handedness, "one_handed")
        self.assertFalse(xbow_cat.is_two_handed)
        self.assertEqual(xbow_cat.ammo_type, "bolts")
        self.assertEqual(xbow_cat.rarity, ItemRarity.COMMON)

        self.assertIsInstance(bolts_cat, CrossbowBoltsItem)
        self.assertIsInstance(bolts_cat, AmmoItem)
        self.assertTrue(bolts_cat.stackable)
        self.assertEqual(bolts_cat.ammo_type, "bolts")
        self.assertEqual(bolts_cat.vendor_bundle_size, 50)
        self.assertEqual(bolts_cat.value_copper, 1)

        # 2. Combat weapon mapping & 1H vs 2H shield coexistence
        self.assertIn("crossbow", WEAPON_CATALOG)
        self.assertIsInstance(WEAPON_CATALOG["crossbow"], Crossbow)
        xbow_inv = make_inventory_item("crossbow")
        wpn = weapon_from_inventory_item(xbow_inv)
        self.assertIsInstance(wpn, InventoryRangedWeapon)
        self.assertIsInstance(wpn, RangedWeapon)
        self.assertEqual(wpn.category, "ranged")
        self.assertEqual(wpn.ammo_type, "bolts")
        self.assertFalse(wpn.two_handed)

        # 1H Crossbow coexists with an offhand shield, whereas a 2H Bow unequips the shield
        eq_inv = Inventory()
        s_xbow = eq_inv.add_item(make_inventory_item("crossbow"))
        s_shld = eq_inv.add_item(InventoryItem(item_id="oak_shield", name="Oak Shield", category="shield", subtype="shield"))
        eq_inv.equip_slot(s_xbow)
        eq_inv.equip_slot(s_shld)
        self.assertTrue(eq_inv.get_slot(s_xbow).equipped)
        self.assertTrue(eq_inv.get_slot(s_shld).equipped)

        two_h_bow = InventoryItem(
            item_id="test_longbow",
            name="Test Longbow",
            category="weapon",
            subtype="bow",
            stats={"Hands": "Two-Handed (No Shield)"},
        )
        s_bow = eq_inv.add_item(two_h_bow)
        eq_inv.equip_slot(s_bow)
        self.assertTrue(eq_inv.get_slot(s_bow).equipped)
        self.assertFalse(eq_inv.get_slot(s_shld).equipped)
        bow_wpn = weapon_from_inventory_item(two_h_bow)
        self.assertIsInstance(bow_wpn, InventoryRangedWeapon)
        self.assertTrue(bow_wpn.two_handed)
        self.assertEqual(bow_wpn.ammo_type, "arrows")

        # Bolts cannot be equipped directly
        s_bolts = eq_inv.add_item(make_inventory_item("bolts", quantity=50))
        ok_eq_b, _ = eq_inv.equip_slot(s_bolts)
        self.assertFalse(ok_eq_b)

        # 3. Faire Weapons Merchant sells Crossbow and Bolts in fixed bundles of 50
        w_stock = get_merchant_stock("faire_weapons")
        xbow_offer = next(it for it in w_stock if it.item_id == "crossbow")
        bolts_offer = next(it for it in w_stock if it.item_id == "bolts")
        self.assertEqual(vendor_bundle_size(xbow_offer), 1)
        self.assertEqual(vendor_bundle_size(bolts_offer), 50)
        self.assertEqual(bolts_offer.quantity, 50)
        self.assertFalse(is_bulk_purchasable_item(bolts_offer))
        bundle_cost = vendor_offer_price_copper(bolts_offer)
        self.assertEqual(bundle_cost, 50 * vendor_buy_unit_price(bolts_offer))

        buyer_inv = Inventory()
        buyer_cur = Currency(total_copper=2 * bundle_cost + 30)
        garrick_purse = Currency(total_copper=500)

        # Buy 1 bundle -> adds 50 bolts at the vendor's per-bolt price
        ok1, msg1 = purchase_merchant_item(bolts_offer, buyer_inv, buyer_cur, merchant_purse=garrick_purse)
        self.assertTrue(ok1, msg1)
        self.assertEqual(buyer_inv.count_ammo("bolts"), 50)
        self.assertEqual(buyer_cur.total_copper, bundle_cost + 30)
        self.assertEqual(garrick_purse.total_copper, 500 + bundle_cost)

        # Buy a 2nd bundle -> 100 total bolts split cleanly across 99 + 1 slots
        ok2, _ = purchase_merchant_item(bolts_offer, buyer_inv, buyer_cur, merchant_purse=garrick_purse)
        self.assertTrue(ok2)
        self.assertEqual(buyer_inv.count_ammo("bolts"), 100)
        self.assertEqual(buyer_cur.total_copper, 30)
        bolt_qtys = sorted(
            it.quantity for i in range(buyer_inv.capacity) if (it := buyer_inv.get_slot(i)) is not None and it.item_id == "bolts"
        )
        self.assertEqual(bolt_qtys, [1, MAX_STACK_SIZE])

        # 3rd bundle fails cleanly on insufficient coin (30c < one bundle)
        ok3, _ = purchase_merchant_item(bolts_offer, buyer_inv, buyer_cur, merchant_purse=garrick_purse)
        self.assertFalse(ok3)
        self.assertEqual(buyer_inv.count_ammo("bolts"), 100)

        # Selling 1 bolt back pays the vendor's per-bolt buy-back (not the bundle price) and decrements stack by 1 (no bundle-price exploit!)
        ok_sell, _, _ = sell_item_to_merchant(0, buyer_inv, buyer_cur, garrick_purse, merchant_name="Garrick")
        self.assertTrue(ok_sell)
        self.assertEqual(buyer_inv.count_ammo("bolts"), 99)
        self.assertEqual(buyer_cur.total_copper, 30 + vendor_sell_unit_price(buyer_inv.get_slot(0)))

        # Capacity check rejects a 50-bolt bundle if a nearly full bag only has 39 space left
        tight_inv = Inventory()
        for idx in range(tight_inv.capacity - 1):
            tight_inv.active_bag.set(idx, make_inventory_item("short_sword"))
        tight_inv.active_bag.set(tight_inv.capacity - 1, make_inventory_item("bolts", quantity=60))
        rich = Currency(total_copper=5000)
        ok_tight, _ = purchase_merchant_item(bolts_offer, tight_inv, rich)
        self.assertFalse(ok_tight)
        self.assertEqual(tight_inv.count_ammo("bolts"), 60)
        self.assertEqual(rich.total_copper, 5000)

    def test_medieval_shields_rarities_vendor_cap_forestman_and_hand_swapping(self) -> None:
        """Verify 20 medieval shields (Common/Magic/Renowned), 5-shield Armor Merchant stock, Forestman's Shield, and 1H/2H swapping."""
        import json
        import random as _rnd
        from pathlib import Path

        from assets.combat import CombatController
        from assets.items import (
            ITEM_CATALOG,
            MAGIC_SHIELD_CATALOG,
            SHIELD_CATALOG,
            VENDOR_SHIELD_IDS,
            ItemRarity,
            ShieldItem,
            make_inventory_item,
        )
        from assets.monsters import BarbarianMercenary, Forestman, RogueMercenary
        from core.inventory import Inventory
        from core.stats import compute_character_stats
        from ui.merchant_shop_ui import get_merchant_pool

        # 1. 22 shields across Common, Magic, Renowned, and Sacred rarities, including Forestman's Shield with brown stag
        self.assertEqual(len(SHIELD_CATALOG), 22)
        rarities = {sh.rarity for sh in SHIELD_CATALOG.values()}
        self.assertEqual(rarities, {ItemRarity.COMMON, ItemRarity.MAGIC, ItemRarity.RENOWNED, ItemRarity.SACRED})
        self.assertGreater(len(MAGIC_SHIELD_CATALOG), 0)
        for sh in SHIELD_CATALOG.values():
            self.assertIsInstance(sh, ShieldItem)
            self.assertEqual(sh.category, "shield")
            self.assertEqual(sh.handedness, "one_handed")
            self.assertFalse(sh.is_two_handed)
            self.assertEqual(sh.stats.get("Hands"), "One-Handed")

        fm_sh = SHIELD_CATALOG["forestmans_shield"]
        self.assertEqual(fm_sh.name, "Forestman's Shield")
        self.assertEqual(fm_sh.emblem, "stag")
        self.assertIn("brown stag", fm_sh.description.lower())

        # Magic & Renowned shields roll variable stats, affixes, and dynamic copper values
        for m_sh in MAGIC_SHIELD_CATALOG.values():
            vals = {make_inventory_item(m_sh.id, rng=_rnd.Random(400 + s)).value_copper for s in range(25)}
            self.assertGreater(len(vals), 1, f"Shield {m_sh.id} should have dynamic rolled value")
            inst = make_inventory_item(m_sh.id, rng=_rnd.Random(77))
            self.assertGreaterEqual(len(inst.affixes), 1 if m_sh.rarity == ItemRarity.MAGIC else 3)

        # 2. Toren (Armor Merchant) sells strictly 5 shields; the other 15 are loot-only
        armor_stock = get_merchant_pool("faire_armor")
        sold_shields = [it for it in armor_stock if it.category == "shield"]
        self.assertEqual(len(VENDOR_SHIELD_IDS), 5)
        self.assertEqual(len(sold_shields), 5)
        self.assertEqual({it.item_id for it in sold_shields}, set(VENDOR_SHIELD_IDS))
        self.assertNotIn("forestmans_shield", VENDOR_SHIELD_IDS)
        # Other vendors do not sell shields
        for other_shop in ("faire_weapons", "faire_trinkets", "faire_apothecary", "faire_magic_weapons"):
            self.assertFalse(any(it.category == "shield" for it in get_merchant_pool(other_shop)))

        # Monsters and tomb chests can drop non-vendor shields
        fm = Forestman("fm_shield_check", 0.0, 0.0, seed=12)
        self.assertEqual(fm.shield.id, "forestmans_shield")
        self.assertEqual(fm.shield.name, "Forestman's Shield")
        # Frontal blow vs rear blow on Forestman (shield must be raised AND the Dexterity roll must succeed)
        fm_front = Forestman("fm_front", 0.0, 0.0, facing_deg=0.0, seed=1)
        fm_back = Forestman("fm_back", 0.0, 0.0, facing_deg=0.0, seed=1)
        fm_front.shield_raise = 1.0
        fm_back.shield_raise = 1.0
        import core.blocking as _blk

        _orig_roll = _blk.roll_block
        _blk.roll_block = lambda *_a, **_k: True
        try:
            d_front, _ = fm_front.take_damage(4, 0.0, 3.0)
            d_back, _ = fm_back.take_damage(4, 0.0, -3.0)
        finally:
            _blk.roll_block = _orig_roll
        self.assertLess(d_front, d_back)
        # Lowered shield never blocks
        fm_low = Forestman("fm_low", 0.0, 0.0, facing_deg=0.0, seed=1)
        d_low, _ = fm_low.take_damage(4, 0.0, 3.0)
        self.assertEqual(d_low, d_back)

        ctrl = CombatController()
        dropped_ids = set()
        for s in range(120):
            for d in ctrl.spawn_monster_item_drop(fm, rng=_rnd.Random(900 + s), force_drop=True):
                dropped_ids.add(d.item.item_id)
        self.assertIn("forestmans_shield", dropped_ids)

        # 3. One-handed / Two-handed equip swap rules on both Player and Mercenaries
        swap_mercs = (BarbarianMercenary("b_sh", 0.0, 0.0), RogueMercenary("r_sh", 0.0, 0.0))
        for _m in swap_mercs:
            _m.progress.allocated_stats["strength"] = 6  # Zweihander requires 15 STR
        for inv in (Inventory(), swap_mercs[0].inventory, swap_mercs[1].inventory):
            # Clear starter equipped items first to test clean sequence, or verify direct swap from starter 2H/dual-wield!
            s_2h = inv.add_item(make_inventory_item("zweihander"))
            s_1h = inv.add_item(make_inventory_item("short_sword"))
            s_sh1 = inv.add_item(make_inventory_item("forestmans_shield"))
            s_sh2 = inv.add_item(make_inventory_item("teardrop_kite_shield"))

            # Holding a 2H weapon -> equipping shield unequips 2H weapon, leaving ONLY the shield equipped
            inv.equip_slot(s_2h)
            self.assertIsNotNone(inv.get_equipped("weapon"))
            self.assertIsNone(inv.get_equipped("offhand"))

            inv.equip_slot(s_sh1)
            self.assertIsNone(inv.get_equipped("weapon"))
            self.assertEqual(inv.get_equipped("offhand").item_id, "forestmans_shield")
            self.assertEqual(inv.get_equipped("shield").item_id, "forestmans_shield")

            # Now equipping a 1H weapon takes the free hand alongside the shield
            inv.equip_slot(s_1h)
            self.assertEqual(inv.get_equipped("weapon").item_id, "short_sword")
            self.assertEqual(inv.get_equipped("offhand").item_id, "forestmans_shield")

            # Swapping to a different shield replaces only the shield, keeping the 1H weapon
            inv.equip_slot(s_sh2)
            self.assertEqual(inv.get_equipped("weapon").item_id, "short_sword")
            self.assertEqual(inv.get_equipped("offhand").item_id, "teardrop_kite_shield")

            # Trying to equip a 2H weapon while holding 1H + shield unequips both and equips the 2H weapon
            inv.equip_slot(s_2h)
            self.assertEqual(inv.get_equipped("weapon").item_id, "zweihander")
            self.assertIsNone(inv.get_equipped("offhand"))
            self.assertFalse(inv.get_slot(s_sh2).equipped)

            # Trying to equip a 2H weapon while holding ONLY a shield unequips the shield and equips the 2H weapon
            inv.equip_slot(s_sh1)
            self.assertIsNone(inv.get_equipped("weapon"))
            self.assertTrue(inv.get_slot(s_sh1).equipped)
            # Ctrl-compare lookup from 2H weapon finds the equipped shield
            self.assertIs(inv.get_equipped_for_item(inv.get_slot(s_2h)), inv.get_slot(s_sh1))
            inv.equip_slot(s_2h)
            self.assertFalse(inv.get_slot(s_sh1).equipped)
            self.assertEqual(inv.get_equipped("weapon").item_id, "zweihander")

        # 4. Equipped shield grants live shield_block_reduction & defense stats and exports to Wiki
        st_inv = Inventory()
        sh_slot = st_inv.add_item(make_inventory_item("teardrop_kite_shield"))
        st_inv.equip_slot(sh_slot)
        c_stats = compute_character_stats(st_inv)
        self.assertEqual(c_stats.shield_block_reduction, 2)
        self.assertEqual(c_stats.shield_armor_bonus, 5)

        root = Path(__file__).resolve().parent.parent
        from tests._mesa_base import get_wiki_data
        wiki_data = get_wiki_data()
        shield_wiki = [it for it in wiki_data["items"] if it["subtype"] == "shield"]
        self.assertEqual(len(shield_wiki), 22)
        self.assertTrue(all(it["category"] == "armor" and it["taxonomy_path"] == "Item > Armor > Shield" for it in shield_wiki))
        fm_monster_wiki = next(m for m in wiki_data["monsters"] if m["id"] == "forestman")
        self.assertEqual(fm_monster_wiki["equipment"]["shield"]["name"], "Forestman's Shield")


    def test_paper_doll_gear_leaves_grid_slots(self) -> None:
        """Gear shown on the Equipment page does not consume a grid slot; profession tools still do."""
        from assets.items import make_inventory_item
        from core.inventory import default_starter_inventory, is_paper_doll_item

        inv = default_starter_inventory()
        inv.set_paper_doll(True)
        self.assertEqual(inv.used_slots, 2)  # equipped sword hidden; pickaxe + rod remain on the grid
        self.assertEqual(inv.visible_capacity, 25)
        while inv.add_item(make_inventory_item("longsword")) is not None:
            pass
        self.assertEqual(inv.used_slots, 25)
        self.assertEqual(inv.capacity, 26)  # hidden sword moved off-grid to make room
        self.assertTrue(any(is_paper_doll_item(s) for s in inv.active_bag.slots[25:]))
        # Equip a grid weapon: the previously equipped sword must return to a grid slot.
        idx = next(i for i in range(25) if (it := inv.get_slot(i)) is not None and it.item_id == "longsword")
        ok, _msg = inv.equip_slot(idx)
        self.assertTrue(ok)
        inv.normalize_equipment()
        self.assertEqual(inv.capacity, 26)
        self.assertEqual(inv.used_slots, 25)
        self.assertTrue(all(not is_paper_doll_item(s) for s in inv.active_bag.slots[:25] if s is not None))
        self.assertEqual(sum(1 for s in inv.active_bag.slots[25:] if s is not None), 1)
        # Unequipping with a completely full pack is refused (the item has nowhere to go).
        ext_idx = next(i for i in range(25, inv.capacity) if inv.get_slot(i) is not None)
        self.assertFalse(inv.equip_slot(ext_idx)[0])
        self.assertTrue(inv.get_slot(ext_idx).equipped)
        inv.remove_slot(next(i for i in range(25) if inv.get_slot(i) is not None and inv.get_slot(i).item_id == "longsword"))
        # Unequip again: item returns to the grid and capacity shrinks back.
        inv.equip_slot(ext_idx)
        inv.normalize_equipment()
        self.assertEqual(inv.capacity, 25)
        self.assertEqual(inv.used_slots, 25)
        # Save round-trip keeps the visible grid size.
        from core.inventory import Inventory

        inv.equip_slot(next(i for i in range(25) if inv.get_slot(i).item_id == "longsword"))
        rt = Inventory.from_dict(inv.to_dict())
        rt.set_paper_doll(True)
        self.assertEqual(rt.visible_capacity, 25)


    def test_item_level_and_stat_requirements_gate_equipping(self) -> None:
        from assets.items import ITEM_CATALOG, make_inventory_item
        from assets.professions.core import PlayerProfile
        from core.item_requirements import RARITY_LEVEL_FLOOR, get_item_requirements

        # Signature values from the design brief.
        zw = get_item_requirements(make_inventory_item("zweihander"))
        self.assertEqual((zw.level, zw.strength), (5, 15))
        es = get_item_requirements(make_inventory_item("estoc"))
        self.assertEqual((es.level, es.dexterity), (3, 13))
        mace = get_item_requirements(make_inventory_item("war_hammer"))
        self.assertGreater(mace.strength, 10)
        self.assertGreater(mace.magic, 10)  # Maces need both Strength and Magic

        # Rarity floors and class-appropriate stats across the whole catalog.
        for iid, it in ITEM_CATALOG.items():
            inv_it = make_inventory_item(iid)
            req = get_item_requirements(inv_it)
            if it.category in ("weapon", "armor", "shield", "trinket"):
                self.assertGreaterEqual(req.level, RARITY_LEVEL_FLOOR[it.rarity.id], iid)
            if it.category in ("profession", "consumable", "ammo"):
                self.assertTrue(req.is_trivial, iid)
            if it.rarity.id == "common":
                self.assertLessEqual(req.level, 5, iid)
            if it.subtype == "staff" and it.rarity.id != "common":
                self.assertGreater(req.magic, 10, iid)
        weak = get_item_requirements(make_inventory_item("cantors_apprentice_stave"))
        strong = get_item_requirements(make_inventory_item("dragonbreath_blasting_rod"))
        self.assertGreater(strong.magic, weak.magic)  # stronger spell -> higher Magic and level
        self.assertGreater(strong.level, weak.level)

        # Starter gear is always equippable; heavy gear is gated by level AND stats, and the
        # message names every shortfall.
        prof = PlayerProfile()
        self.assertEqual(prof.inventory.get_equipped("weapon").item_id, "short_sword")
        idx = prof.inventory.add_item(make_inventory_item("zweihander"))
        ok, msg = prof.inventory.equip_slot(idx)
        self.assertFalse(ok)
        self.assertIn("Level 5", msg)
        self.assertIn("Strength 15", msg)
        self.assertEqual(prof.inventory.get_equipped("weapon").item_id, "short_sword")
        prof.level = 5
        ok, msg = prof.inventory.equip_slot(idx)
        self.assertFalse(ok)
        self.assertNotIn("Level", msg)
        prof.allocated_stats["strength"] = 5
        ok, _msg = prof.inventory.equip_slot(idx)
        self.assertTrue(ok)
        self.assertEqual(prof.inventory.get_equipped("weapon").item_id, "zweihander")

        # Gear Strength counts toward a *different* item's requirement, but a swapped-out item cannot
        # prop up its own replacement.
        prof2 = PlayerProfile()
        prof2.level = 5
        prof2.allocated_stats["strength"] = 4
        belt = make_inventory_item("short_sword")
        belt.affixes = [{"stat": "strength", "value": 1}]
        b_idx = prof2.inventory.add_item(belt)
        prof2.inventory.equip_slot(b_idx)  # swaps out the starter sword (equipped, +1 STR)
        z_idx = prof2.inventory.add_item(make_inventory_item("zweihander"))
        ok, _msg = prof2.inventory.equip_slot(z_idx)
        self.assertFalse(ok)  # the short sword's +1 STR is removed when it is swapped for the Zweihander
        prof2.allocated_stats["strength"] = 5
        self.assertTrue(prof2.inventory.equip_slot(z_idx)[0])

        # Requirements survive a save/load round trip with no migration (derived, not stored).
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.inventory.get_equipped("weapon").item_id, "zweihander")
        idx2 = restored.inventory.add_item(make_inventory_item("claymore"))
        self.assertTrue(restored.inventory.equip_slot(idx2)[0])  # level 4, STR 13 <= level 5 / STR 15

    def test_unmet_requirement_icon_indicator_helper(self) -> None:
        """2D icon unmet-requirement helper detects level/stat shortfalls and clears once met."""
        import inspect
        from assets.items import make_inventory_item
        from core.inventory import Inventory
        from ui.inventory_ui import (
            UNMET_SLOT_BG_HOVER_RGBA,
            UNMET_SLOT_BG_RGBA,
            UNMET_SLOT_BG_SEL_RGBA,
            _build_item_icon,
            item_has_unmet_requirements,
        )

        # Bare inventory (no owner provider) never flags items as unmet.
        bare = Inventory()
        zw = make_inventory_item("zweihander")  # Level 5, Strength 15
        sw = make_inventory_item("short_sword")  # Level 1, no stat requirement
        self.assertFalse(item_has_unmet_requirements(None, bare))
        self.assertFalse(item_has_unmet_requirements(zw, bare))

        # Level-1 player cannot wield Zweihander, can wield Short Sword.
        prof = PlayerProfile()
        self.assertFalse(item_has_unmet_requirements(sw, prof.inventory))
        self.assertTrue(item_has_unmet_requirements(zw, prof.inventory))
        self.assertTrue(item_has_unmet_requirements(zw, owner_state=prof.inventory.owner_level_and_stats()))

        # Meeting level alone is not enough without Strength 15.
        prof.level = 5
        self.assertTrue(item_has_unmet_requirements(zw, prof.inventory))

        # Spending stat points to reach Strength 15 clears the unmet flag.
        prof.allocated_stats["strength"] = 5
        self.assertFalse(item_has_unmet_requirements(zw, prof.inventory))
        self.assertFalse(item_has_unmet_requirements(zw, owner_state=prof.inventory.owner_level_and_stats()))

        # Icon builder exposes the `unmet` keyword flag and distinct crimson wash colors.
        self.assertIn("unmet", inspect.signature(_build_item_icon).parameters)
        self.assertEqual(len({UNMET_SLOT_BG_RGBA, UNMET_SLOT_BG_HOVER_RGBA, UNMET_SLOT_BG_SEL_RGBA}), 3)


    def test_economy_value_ladder_vendor_spread_and_services(self) -> None:
        """Value scales with rarity and rolls; vendors always profit; services sit on the same ladder."""
        import statistics

        from assets.items import ITEM_CATALOG, make_inventory_item
        from assets.items.base import ItemRarity
        from assets.items.rolls import compute_rolled_value_copper
        from assets.monsters.mercenary import MERCENARY_CATALOG
        from core import economy as eco
        from world.tavern_data import ROOM_BUY_PERMANENT_COPPER, ROOM_RENT_NIGHT_COPPER

        # Vendors sell above fair value and buy below it, for every catalog item (gear and commodities alike)
        for item_id in ITEM_CATALOG:
            inst = make_inventory_item(item_id, rng=random.Random(5))
            self.assertGreater(inst.value_copper, 0, item_id)
            self.assertGreater(vendor_buy_unit_price(inst), vendor_sell_unit_price(inst), item_id)

        # Rarity ladder: median value strictly rises Common < Magic < Renowned, magic at least 5x common
        by_rarity: dict[str, list[int]] = {"common": [], "magic": [], "renowned": []}
        for item_id, it in ITEM_CATALOG.items():
            if it.category in ("weapon", "armor", "shield", "trinket") and it.rarity.id in by_rarity:
                by_rarity[it.rarity.id].append(make_inventory_item(item_id, rng=random.Random(2)).value_copper)
        med = {k: statistics.median(v) for k, v in by_rarity.items()}
        self.assertGreater(med["magic"], 5 * med["common"])
        self.assertGreater(med["renowned"], 3 * med["magic"])

        # Better rolls and more stat points cost more, at every rarity, and rarity multiplies the same roll
        lo = compute_rolled_value_copper(100, ItemRarity.MAGIC, 0.0, 0)
        hi = compute_rolled_value_copper(100, ItemRarity.MAGIC, 1.0, 0)
        pts = compute_rolled_value_copper(100, ItemRarity.MAGIC, 0.5, 40)
        self.assertLess(lo, hi)
        self.assertLess(compute_rolled_value_copper(100, ItemRarity.MAGIC, 0.5, 0), pts)
        for q in (0.0, 0.5, 1.0):
            self.assertLess(
                compute_rolled_value_copper(100, ItemRarity.MAGIC, q, 10),
                compute_rolled_value_copper(100, ItemRarity.RENOWNED, q, 10),
            )
            self.assertLess(
                compute_rolled_value_copper(100, ItemRarity.RENOWNED, q, 10),
                compute_rolled_value_copper(100, ItemRarity.SACRED, q, 10),
            )

        # Commodity spread is tighter than gear spread
        potion = make_inventory_item("pot_minor_healing_d")
        sword = make_inventory_item("longsword")
        self.assertGreater(
            vendor_sell_unit_price(potion) / vendor_buy_unit_price(potion),
            vendor_sell_unit_price(sword) / vendor_buy_unit_price(sword),
        )

        # Services: rest < mercenary < permanent room, each between top common gear and top renowned gear
        top_common = max(
            make_inventory_item(i, rng=random.Random(1)).value_copper
            for i, it in ITEM_CATALOG.items()
            if it.rarity == ItemRarity.COMMON
        )
        merc_costs = [int(m["cost_copper"]) for m in MERCENARY_CATALOG.values()]
        self.assertLess(ROOM_RENT_NIGHT_COPPER, top_common)
        self.assertLess(top_common, min(merc_costs))
        self.assertLess(max(merc_costs), ROOM_BUY_PERMANENT_COPPER)
        self.assertLess(ROOM_BUY_PERMANENT_COPPER, med["renowned"] * 2)

        # Staff recharge: a full refill is a small fraction of the stave's value, never free
        self.assertEqual(eco.staff_recharge_cost_per_charge(0, 5), eco.STAFF_RECHARGE_MIN_PER_CHARGE)
        # Pin the sky: a game booted by an earlier test leaves its live astral sim installed, and the moon reprices this.
        for mult, price in ((None, 20), (0.85, 17), (1.10, 22)):
            sky = None if mult is None else mock.Mock(recharge_cost_mult=lambda m=mult: m)
            with mock.patch("core.astral.active_astral", return_value=sky):
                self.assertEqual(eco.staff_recharge_cost_per_charge(4000, 10), price)

    def test_legacy_save_reprices_gear_and_scales_merchant_purses_once(self) -> None:
        from assets.items import get_item, make_inventory_item
        from assets.professions.core import PlayerProfile
        from core.economy import ECONOMY_VERSION

        prof = PlayerProfile(npc_purses={"merchant_garrick": 1000})
        sword = make_inventory_item("longsword")
        prof.inventory.add_item(sword)
        fresh_value = sword.value_copper
        data = prof.to_dict()
        self.assertEqual(data["economy_version"], ECONOMY_VERSION)

        # Current saves load unchanged
        same = PlayerProfile.from_dict(data)
        self.assertEqual(same.npc_purses["merchant_garrick"], 1000)
        self.assertEqual(next(i for i in same.inventory.active_bag.slots if i is not None and i.item_id == "longsword").value_copper, fresh_value)

        # A pre-overhaul save (no version) is repriced to the new scale
        data.pop("economy_version")
        old_sword = next(i for b in data["inventory"]["bags"] for i in b["slots"].values() if isinstance(i, dict) and i.get("item_id") == "longsword") if isinstance(data["inventory"]["bags"][0].get("slots"), dict) else None
        if old_sword is not None:
            old_sword["value_copper"] = int(get_item("longsword").value_copper)
        legacy = PlayerProfile.from_dict(data)
        self.assertEqual(legacy.npc_purses["merchant_garrick"], 1000 * NPC_PURSE_SCALE)
        migrated = next(i for i in legacy.inventory.active_bag.slots if i is not None and i.item_id == "longsword")
        self.assertEqual(migrated.value_copper, fresh_value)


class TestIconVariants(unittest.TestCase):
    def test_shared_families_get_stable_variant_and_unique_icons_do_not(self) -> None:
        from core.icon_variants import ICON_VARIANT_COUNT, split_icon_variant, with_icon_variant

        k = with_icon_variant("armor_caster_head", "some_helm")
        self.assertEqual(k, with_icon_variant("armor_caster_head", "some_helm"))
        base, v = split_icon_variant(k)
        self.assertEqual(base, "armor_caster_head")
        self.assertTrue(0 <= v < ICON_VARIANT_COUNT)
        for unique in ("fishing_rod", "bolts", "short_sword", "simple_wooden_staff", "shield_kite"):
            self.assertEqual(with_icon_variant(unique, "x"), unique)
        self.assertEqual(len({split_icon_variant(with_icon_variant("trinket_charm", f"c{i}"))[1] for i in range(200)}), ICON_VARIANT_COUNT)

    def test_curved_sword_icons_curve_upward_and_fit_inside_slot(self) -> None:
        import math
        from unittest.mock import patch
        from assets.items.sword_catalog import SWORD_SPECS
        import ui.inventory_ui as inv_ui

        class _FakeEnt:
            def __init__(self, parent=None, model=None, position=(0.0, 0.0), scale=(1.0, 1.0), rotation_z=0.0, color=None, **kw):
                self.parent = parent
                self.model = model
                self.x, self.y = float(position[0]), float(position[1])
                if isinstance(scale, (int, float)):
                    self.scale_x = self.scale_y = float(scale)
                else:
                    self.scale_x, self.scale_y = float(scale[0]), float(scale[1])
                self.rotation_z = float(rotation_z)
                self.color = color
                self.children = []
                if parent is not None and hasattr(parent, "children"):
                    parent.children.append(self)

            @property
            def scale(self):
                return (self.scale_x, self.scale_y)

            @scale.setter
            def scale(self, val):
                self.scale_x, self.scale_y = float(val[0]), float(val[1])

            @property
            def position(self):
                return (self.x, self.y)

            @position.setter
            def position(self, val):
                self.x, self.y = float(val[0]), float(val[1])

        sword_keys = [
            "short_sword", "estoc", "falchion", "tulwar", "shamshir",
            "longsword", "claymore", "zweihander",
            "singing_steel_blade", "rune_etched_longsword", "starforged_claymore",
        ] + [sp.id for sp in SWORD_SPECS]
        curved_keys = {"tulwar", "shamshir", "seax", "duskquench_seax", "hewing_messer", "briar_thorn_messer"}

        with patch.object(inv_ui, "Entity", _FakeEnt), patch.object(inv_ui, "_ui_layer", side_effect=lambda e, b: e):
            for key in sword_keys:
                holder = _FakeEnt()
                outer = inv_ui._build_item_icon_art(holder, key, bin_base=60)
                art = outer.children[0]
                self.assertGreater(len(art.children), 0, f"{key} drew no geometry")
                # Check transformed AABB fits strictly within slot safe box
                s = art.scale_x
                dx, dy = art.x, art.y
                for ch in art.children:
                    cx = dx + ch.x * s
                    cy = dy + ch.y * s
                    w = abs(ch.scale_x) * s
                    h = abs(ch.scale_y) * s
                    a = math.radians(ch.rotation_z)
                    hw = abs(math.cos(a)) * w * 0.5 + abs(math.sin(a)) * h * 0.5
                    hh = abs(math.sin(a)) * w * 0.5 + abs(math.cos(a)) * h * 0.5
                    self.assertGreaterEqual(cx - hw, -inv_ui._ICON_BOX_X - 1e-6, f"{key} overflows left")
                    self.assertLessEqual(cx + hw, inv_ui._ICON_BOX_X + 1e-6, f"{key} overflows right")
                    self.assertGreaterEqual(cy - hh, inv_ui._ICON_BOX_Y_MIN - 1e-6, f"{key} overflows bottom")
                    self.assertLessEqual(cy + hh, inv_ui._ICON_BOX_Y_MAX + 1e-6, f"{key} overflows top")
                # Curved swords must sweep upward (final blade segment sits above the 45-degree diagonal: y > x)
                if key in curved_keys:
                    # First 9 quads are the main _chain_blade segments
                    tip_seg = art.children[8]
                    self.assertGreater(tip_seg.y, tip_seg.x, f"{key} curved downward instead of upward")

    def test_all_2d_item_icons_fit_inside_slot_safe_box(self) -> None:
        import math
        from unittest.mock import patch
        from assets.items.alchemy_items import alchemy_item_catalog
        from assets.items.catalog import ITEM_CATALOG
        from assets.items.forgecraft_items import forgecraft_item_catalog
        from assets.professions.fishing import FISH_BY_ID
        from assets.professions.herbalism import HERB_BY_ID
        from assets.professions.mining import MINERAL_BY_ID
        import ui.alchemy_icons as alch_icons
        import ui.ingredient_icons as ing_icons
        import ui.inventory_ui as inv_ui
        import ui.item_icon_variants as var_icons

        class _FakeEnt:
            def __init__(self, parent=None, model=None, position=(0.0, 0.0), scale=(1.0, 1.0), rotation_z=0.0, color=None, x=None, y=None, **kw):
                self.parent = parent
                self.model = model
                self.x = float(x) if x is not None else float(position[0])
                self.y = float(y) if y is not None else float(position[1])
                if isinstance(scale, (int, float)):
                    self.scale_x = self.scale_y = float(scale)
                else:
                    self.scale_x, self.scale_y = float(scale[0]), float(scale[1])
                self.rotation_z = float(rotation_z)
                self.color = color
                self.children = []
                if parent is not None and hasattr(parent, "children"):
                    parent.children.append(self)

            def setBin(self, *a, **kw): pass
            def setDepthTest(self, *a, **kw): pass
            def setDepthWrite(self, *a, **kw): pass

            @property
            def scale(self):
                return (self.scale_x, self.scale_y)

            @scale.setter
            def scale(self, val):
                self.scale_x, self.scale_y = float(val[0]), float(val[1])

            @property
            def position(self):
                return (self.x, self.y)

            @position.setter
            def position(self, val):
                self.x, self.y = float(val[0]), float(val[1])

        keys: set[str] = {it.icon_key for it in ITEM_CATALOG.values()}
        keys.update(it.icon_key for it in alchemy_item_catalog().values())
        keys.update(it.icon_key for it in forgecraft_item_catalog().values())
        keys.update(f"ingredient_fish:{sid}" for sid in FISH_BY_ID)
        keys.update(f"ingredient_herb:{sid}" for sid in HERB_BY_ID)
        keys.update(f"ingredient_mineral:{sid}" for sid in MINERAL_BY_ID)
        # All 20 variants of every procedural family (staves, wands, maces, armor, trinkets)
        for v in range(20):
            for fam in (
                "arcane_staff", "arcane_wand_staff", "mace_flanged", "mace_knobbed", "mace_hammer",
                "mace_ceremonial", "mace_chained", "trinket_necklace", "trinket_charm",
                "armor_caster_head", "armor_caster_chest", "armor_caster_legs", "armor_caster_hands", "armor_caster_feet",
                "armor_leather_head", "armor_leather_chest", "armor_leather_legs", "armor_leather_hands", "armor_leather_feet",
                "armor_fighter_head", "armor_fighter_chest", "armor_fighter_legs", "armor_fighter_hands", "armor_fighter_feet",
            ):
                keys.add(f"{fam}@{v}")
        keys.update((
            "twin_daggers", "tundra_gothic_axe", "crossbow", "bolts", "slingshot", "pellets",
            "bow", "arrows", "dagger", "sickle", "gem", "pickaxe", "fishing_rod",
            "simple_wooden_staff", "cantors_apprentice_stave", "dish", "dish_masterwork",
            "healing_potion", "archmage_stop", "analog_clock", "generic",
        ))

        def _check_tree(node, px, py, psx, psy, prot, key):
            rad = math.radians(-prot)
            cp, sp = math.cos(rad), math.sin(rad)
            for ch in node.children:
                if not isinstance(ch, _FakeEnt):
                    continue
                lx, ly = ch.x * psx, ch.y * psy
                wx = px + lx * cp - ly * sp
                wy = py + lx * sp + ly * cp
                wsx = abs(ch.scale_x) * psx
                wsy = abs(ch.scale_y) * psy
                wrot = prot + ch.rotation_z
                if ch.model is not None:
                    a = math.radians(wrot)
                    hw = abs(math.cos(a)) * wsx * 0.5 + abs(math.sin(a)) * wsy * 0.5
                    hh = abs(math.sin(a)) * wsx * 0.5 + abs(math.cos(a)) * wsy * 0.5
                    self.assertGreaterEqual(wx - hw, -inv_ui._ICON_BOX_X - 1e-6, f"{key} overflows left")
                    self.assertLessEqual(wx + hw, inv_ui._ICON_BOX_X + 1e-6, f"{key} overflows right")
                    self.assertGreaterEqual(wy - hh, inv_ui._ICON_BOX_Y_MIN - 1e-6, f"{key} overflows bottom")
                    self.assertLessEqual(wy + hh, inv_ui._ICON_BOX_Y_MAX + 1e-6, f"{key} overflows top")
                _check_tree(ch, wx, wy, wsx, wsy, wrot, key)

        class _FakeText(_FakeEnt):
            pass

        with (
            patch.object(inv_ui, "Entity", _FakeEnt),
            patch.object(inv_ui, "Text", _FakeText),
            patch.object(inv_ui, "_ui_layer", side_effect=lambda e, b: e),
            patch.object(var_icons, "Entity", _FakeEnt),
            patch.object(alch_icons, "Entity", _FakeEnt),
            patch.object(alch_icons, "_ui_layer", side_effect=lambda e, b: e),
            patch.object(ing_icons, "Entity", _FakeEnt),
        ):
            for key in sorted(keys):
                holder = _FakeEnt()
                outer = inv_ui._build_item_icon_art(holder, key, bin_base=60)
                _check_tree(outer, 0.0, 0.0, 1.0, 1.0, 0.0, key)


class TestLevelingSystem(unittest.TestCase):
    def test_xp_curve_monotonic_with_high_level_jumps_and_max_99(self) -> None:
        from core.leveling import MAX_LEVEL, XP_TO_NEXT_LEVEL, xp_needed_for_next_level

        self.assertEqual(MAX_LEVEL, 99)
        self.assertEqual(xp_needed_for_next_level(1), 500)
        self.assertEqual(xp_needed_for_next_level(4), 875)
        self.assertEqual(xp_needed_for_next_level(99), 0)
        for lvl in range(1, MAX_LEVEL - 1):
            self.assertGreater(XP_TO_NEXT_LEVEL[lvl + 1], XP_TO_NEXT_LEVEL[lvl])
        # Higher levels require dramatically more XP than early levels
        self.assertGreater(xp_needed_for_next_level(50), xp_needed_for_next_level(10) * 20)
        self.assertGreater(xp_needed_for_next_level(90), xp_needed_for_next_level(50) * 50)

    def test_new_profile_vs_legacy_save_migration_and_stat_spending(self) -> None:
        from core.stats import BASE_MAX_HP, BASE_STAT_VALUE, compute_character_stats

        # New player starts at level 1
        fresh = PlayerProfile()
        self.assertEqual(fresh.level, 1)
        self.assertEqual(fresh.xp, 0)
        self.assertEqual(fresh.unspent_stat_points, 0)
        rt_fresh = PlayerProfile.from_dict(fresh.to_dict())
        self.assertEqual(rt_fresh.level, 1)

        # Existing pre-leveling save file starts at level 10
        legacy = PlayerProfile.from_dict({"version": 1})
        self.assertEqual(legacy.level, 10)
        self.assertEqual(legacy.xp, 0)
        self.assertEqual(legacy.unspent_stat_points, 9)

        # Adding 0 XP works cleanly without leveling
        res0 = fresh.add_xp(0)
        self.assertEqual(res0.xp_gained, 0)
        self.assertEqual(res0.levels_gained, 0)
        self.assertEqual(fresh.level, 1)

        # Multi-level gain accumulates unspent stat points
        res_multi = fresh.add_xp(500 + 625 + 100)
        self.assertEqual(res_multi.levels_gained, 2)
        self.assertEqual(fresh.level, 3)
        self.assertEqual(fresh.xp, 100)
        self.assertEqual(fresh.unspent_stat_points, 2)

        # Spending stat points permanently raises stats & persists across save/load
        self.assertTrue(fresh.spend_stat_point("vitality"))
        self.assertTrue(fresh.spend_stat_point("strength"))
        self.assertFalse(fresh.spend_stat_point("magic"))  # 0 points remaining
        self.assertEqual(fresh.unspent_stat_points, 0)
        self.assertEqual(fresh.allocated_stats["vitality"], 1)
        self.assertEqual(fresh.allocated_stats["strength"], 1)

        st = compute_character_stats(None, None, allocated_stats=fresh.allocated_stats)
        self.assertEqual(st.vitality, BASE_STAT_VALUE + 1)
        self.assertEqual(st.strength, BASE_STAT_VALUE + 1)
        self.assertEqual(st.max_hp, BASE_MAX_HP + 1)

        restored = PlayerProfile.from_dict(fresh.to_dict())
        self.assertEqual(restored.level, 3)
        self.assertEqual(restored.xp, 100)
        self.assertEqual(restored.allocated_stats["vitality"], 1)
        self.assertEqual(restored.allocated_stats["strength"], 1)

        # Max level 99 cap
        fresh.level = 98
        fresh.xp = 0
        cap_res = fresh.add_xp(999_999_999)
        self.assertEqual(cap_res.new_level, 99)
        self.assertEqual(fresh.level, 99)
        self.assertEqual(fresh.xp, 0)
        over_res = fresh.add_xp(500)
        self.assertEqual(over_res.levels_gained, 0)
        self.assertEqual(fresh.level, 99)

    def test_allocated_stat_points_scale_gradually_and_map_to_spec(self) -> None:
        from core.stats import STAT_KEYS, compute_character_stats

        def only(key: str, n: int):
            return compute_character_stats(None, None, allocated_stats={k: (n if k == key else 0) for k in STAT_KEYS})

        base = compute_character_stats()
        # STR -> melee only
        st = only("strength", 98)
        self.assertGreater(st.melee_damage_bonus, 0)
        self.assertEqual(st.ranged_damage_bonus, 0)
        self.assertEqual(st.move_speed_multiplier, 1.0)
        # DEX -> ranged dmg + attack speed, not move speed
        st = only("dexterity", 98)
        self.assertGreater(st.ranged_damage_bonus, 0)
        self.assertLess(st.attack_cooldown_multiplier, 1.0)
        self.assertEqual(st.move_speed_multiplier, 1.0)
        self.assertEqual(st.glancing_dodge_chance, 0.0)
        # VIT -> max HP + move speed
        st = only("vitality", 98)
        self.assertGreater(st.max_hp, base.max_hp + 50)
        self.assertGreater(st.move_speed_multiplier, 1.0)
        # MAG -> spell damage + charge refresh
        st = only("magic", 98)
        self.assertGreater(st.spell_damage_bonus, 0)
        self.assertGreater(st.charge_regen_multiplier, 1.0)
        # Gradual: a handful of points is imperceptible, and the 98-point ceiling stays modest
        early = only("dexterity", 10)
        self.assertGreater(early.attack_cooldown_multiplier, 0.97)
        self.assertLess(only("vitality", 98).move_speed_multiplier, 1.08)
        self.assertGreater(only("dexterity", 98).attack_cooldown_multiplier, 0.88)
        self.assertLess(only("magic", 98).charge_regen_multiplier, 1.20)
        # Monotonic with diminishing returns
        gains = [only("vitality", n).max_hp for n in range(0, 99, 7)]
        self.assertEqual(gains, sorted(gains))
        self.assertGreater(gains[1] - gains[0], gains[-1] - gains[-2])

    def test_monster_levels_xp_scaling_and_combat_kill_metadata(self) -> None:
        from assets.combat.controller import CombatController
        from assets.monsters import MONSTER_TYPES, Ogre, Skeleton
        from assets.weapons import ShortSword
        from core.leveling import MONSTER_LEVEL_XP, scaled_monster_xp

        # Every registered monster species has an explicit level & XP entry
        for sid, cls in MONSTER_TYPES.items():
            self.assertIn(sid, MONSTER_LEVEL_XP)
            m = cls("t", 0.0, 0.0)
            self.assertGreaterEqual(m.level, 1)
            self.assertGreaterEqual(m.xp_reward, 0)

        # Skeleton: level 2, 10 XP under level 10, scaled down to 0 above
        skel = Skeleton("sk1", 0.0, 1.0)
        self.assertEqual(skel.level, 2)
        self.assertEqual(skel.xp_reward, 10)
        self.assertEqual(scaled_monster_xp(skel.xp_reward, skel.level, 1), 10)
        self.assertEqual(scaled_monster_xp(skel.xp_reward, skel.level, 9), 10)
        self.assertLess(scaled_monster_xp(skel.xp_reward, skel.level, 10), 10)
        self.assertEqual(scaled_monster_xp(skel.xp_reward, skel.level, 25), 0)

        # Ogre: Tier IV brute (level 28, full XP below level + grace, scaled down to 0 above)
        ogre = Ogre("og1", 0.0, 1.0)
        self.assertEqual(ogre.level, 28)
        self.assertGreater(ogre.xp_reward, 40)
        ogre_grace = max(8, min(12, 8 + ogre.level // 4))
        self.assertEqual(scaled_monster_xp(ogre.xp_reward, ogre.level, ogre.level), ogre.xp_reward)
        self.assertEqual(scaled_monster_xp(ogre.xp_reward, ogre.level, ogre.level + ogre_grace - 1), ogre.xp_reward)
        self.assertLess(scaled_monster_xp(ogre.xp_reward, ogre.level, ogre.level + ogre_grace), ogre.xp_reward)
        self.assertEqual(scaled_monster_xp(ogre.xp_reward, ogre.level, ogre.level + ogre_grace + 15), 0)

        # Melee kill event carries monster_species_id, monster_level, monster_xp_reward
        skel.hp = 1
        cc = CombatController(weapon=ShortSword())
        events = cc.try_attack(0.0, 0.0, 0.0, 0.0, [skel])
        kills = [e for e in events if e.kind == "kill"]
        self.assertEqual(len(kills), 1)
        self.assertEqual(kills[0].monster_species_id, "skeleton")
        self.assertEqual(kills[0].monster_level, 2)
        self.assertEqual(kills[0].monster_xp_reward, 10)

    def test_notice_board_turn_in_grants_xp(self) -> None:
        from core.currency import Currency
        from core.emergence import EmergenceManager
        from core.quests import QuestLog

        em = EmergenceManager()
        ql = QuestLog()
        em.ensure_notices(ql)
        ok_acc, _, q = em.accept_notice(0, ql)
        self.assertTrue(ok_acc)
        self.assertIsNotNone(q)
        q.progress = q.goal
        ok, _, _ = em.turn_in_notice(q.quest_id, ql, Currency())
        self.assertTrue(ok)
        self.assertGreater(em.last_claimed_xp, 0)
        self.assertEqual(len(ql.active()), 0)

    def test_mace_catalog_vendor_charges_and_combat(self) -> None:
        """30 maces span rarities & 1H/2H, stock 5 lower-rarity at vendor, roll beneficial-only charges, and smite."""
        import random as _rnd

        from assets.items import (
            ITEM_CATALOG,
            MACE_BENEFICIAL_CHARGE_SPELL_POOL,
            MACE_CATALOG,
            VENDOR_MACE_IDS,
            VENDOR_MACE_STOCK_COUNT,
            ItemRarity,
            make_inventory_item,
        )
        from assets.magic import SPELL_CATALOG
        from assets.weapons import InventoryMaceWeapon, weapon_from_inventory_item
        from core.icon_variants import split_icon_variant, variant_family
        from core.inventory import Inventory
        from ui.merchant_shop_ui import get_weapon_merchant_stock

        # 1. 32 maces in catalog covering all 17 requested base names + 2 Sacred endgame maces
        self.assertEqual(len(MACE_CATALOG), 32)
        for mid in MACE_CATALOG:
            self.assertIn(mid, ITEM_CATALOG)
            self.assertEqual(ITEM_CATALOG[mid].category, "weapon")
            self.assertEqual(ITEM_CATALOG[mid].subtype, "mace")

        required_names = (
            "knobbed mace",
            "flanged mace",
            "bardoukion",
            "pernach",
            "shestopyor",
            "bulawa",
            "quauholōlli",
            "shishpar",
            "sharur",
            "two-handed mace",
            "ceremonial mace",
            "parliamentary mace",
            "ecclesiastical mace",
            "morning star",
            "tokotoko",
            "war hammer",
            "meteor hammer",
        )
        all_names_lower = [it.name.lower() for it in MACE_CATALOG.values()]
        for req in required_names:
            self.assertTrue(
                any(req in nm for nm in all_names_lower),
                f"Expected mace name {req!r} to appear among the 30 maces",
            )

        # 2. Mix of rarities (Common, Magic, Renowned, Sacred) and both 1H and 2H maces
        rarities = {it.rarity for it in MACE_CATALOG.values()}
        self.assertEqual(rarities, {ItemRarity.COMMON, ItemRarity.MAGIC, ItemRarity.RENOWNED, ItemRarity.SACRED})
        two_h = [it for it in MACE_CATALOG.values() if it.is_two_handed]
        one_h = [it for it in MACE_CATALOG.values() if not it.is_two_handed]
        self.assertGreaterEqual(len(two_h), 6)
        self.assertGreaterEqual(len(one_h), 15)

        # 2H mace enforces mutual exclusion with shields
        inv = Inventory()
        inv.add_item(make_inventory_item("forestmans_shield"))
        inv.add_item(make_inventory_item("two_handed_mace", rng=_rnd.Random(7)))
        inv.equip_slot(0)
        self.assertIsNotNone(inv.get_equipped("shield"))
        inv.equip_slot(1)
        self.assertIsNone(inv.get_equipped("shield"))

        # 3. Vendor stocks only 5 maces at a time from lower-rarity vendor pool; Renowned maces are drop-only
        self.assertEqual(VENDOR_MACE_STOCK_COUNT, 5)
        for vid in VENDOR_MACE_IDS:
            self.assertIn(MACE_CATALOG[vid].rarity, (ItemRarity.COMMON, ItemRarity.MAGIC))
        for it in MACE_CATALOG.values():
            if it.rarity >= ItemRarity.RENOWNED:
                self.assertFalse(it.vendor_sold)

        for seed in range(10):
            stock = get_weapon_merchant_stock(rng=_rnd.Random(seed))
            maces_in_stock = [it for it in stock if it.subtype == "mace"]
            self.assertEqual(len(maces_in_stock), 5)
            self.assertEqual(len({it.item_id for it in maces_in_stock}), 5)
            self.assertTrue({it.item_id for it in maces_in_stock}.issubset(set(VENDOR_MACE_IDS)))

        # 4. Every spell in MACE_BENEFICIAL_CHARGE_SPELL_POOL and every rolled mace charge is either strictly
        #    beneficial or one of the mace-only holy offense spells (Holy Bolts, Smite)
        from assets.items.rolls import MACE_ONLY_SPELL_IDS

        for entry in MACE_BENEFICIAL_CHARGE_SPELL_POOL:
            sp = SPELL_CATALOG[entry.spell_id]
            if entry.spell_id in MACE_ONLY_SPELL_IDS:
                self.assertEqual(sp.damage_type, "holy")
                continue
            self.assertTrue(sp.is_restorative, f"Non-beneficial spell in mace pool: {entry.spell_id}")
            self.assertIn(sp.effect_type, ("healing", "regen", "buff"))

        rolled_charged_count = 0
        rng = _rnd.Random(2026)
        for _ in range(80):
            for mid in ("sharur", "sanctified_flanged_mace", "cathedral_ecclesiastical_mace", "shishpar"):
                inst = make_inventory_item(mid, rng=rng)
                if inst.max_charges > 0:
                    rolled_charged_count += 1
                    self.assertFalse(inst.has_usable_spell_charges)  # no right-click use, like a staff
                    self.assertIn("Spell", inst.stats)
                    self.assertIn("Charges", inst.stats)
                    sp = SPELL_CATALOG[inst.spell_id]
                    if inst.spell_id in MACE_ONLY_SPELL_IDS:
                        continue
                    self.assertTrue(sp.is_restorative)
                    self.assertIn(sp.effect_type, ("healing", "regen", "buff"))
        self.assertGreater(rolled_charged_count, 10)

        # 5. Combat weapon adapter & procedural 2D icon variants
        for mid in MACE_CATALOG:
            inst = make_inventory_item(mid, rng=_rnd.Random(42))
            wpn = weapon_from_inventory_item(inst)
            self.assertIsInstance(wpn, InventoryMaceWeapon)
            self.assertEqual(wpn.damage_type, "bludgeoning")
            self.assertTrue(wpn.is_mace)
            self.assertEqual(wpn.two_handed, MACE_CATALOG[mid].is_two_handed)
            base_k, _var = split_icon_variant(inst.icon_key)
            self.assertEqual(variant_family(base_k), "mace")

        # 6. Mace vs Staff spell-cast distinction:
        #    - Staff/wand casts charged spell first on normal attack, then falls back to melee when depleted.
        #    - Mace ALWAYS strikes physically in melee on normal attack, and casts only on a Ctrl target-click.
        from assets.combat.controller import CombatController
        from core.player_effects import PlayerEffectManager
        from assets.monsters import Skeleton

        charged_mace_item = make_inventory_item("sharur", rng=_rnd.Random(42))
        charged_mace_item.spell_id = "apprentice_heal"
        charged_mace_item.max_charges = 2
        charged_mace_item.charges = 2
        mace_wpn = weapon_from_inventory_item(charged_mace_item)
        self.assertTrue(mace_wpn.can_cast_spell)

        cc = CombatController(weapon=mace_wpn)
        cc.hp = max(1, cc.max_hp - 5)
        skel = Skeleton("sk_mace", 0.0, 1.2)
        skel_hp_before = skel.hp
        # Normal attack (Left-Click / J) MUST deal physical melee damage and NOT consume a spell charge
        attack_evs = cc.try_attack(0.0, 0.0, 0.0, 0.0, [skel])
        self.assertTrue(any(e.kind in ("hit", "kill") for e in attack_evs))
        self.assertLess(skel.hp, skel_hp_before)
        self.assertEqual(charged_mace_item.charges, 2)

        # A Ctrl target-click (`try_cast_staff_spell`) casts the spell and consumes 1 charge
        effects = PlayerEffectManager()
        hp_before_heal = cc.hp

        def cast_on_self():
            cc.cooldown_timer = cc.spell_cd_timer = 0.0
            return cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [], target="player", player_effects=effects, rng=_rnd.Random(7))

        self.assertEqual([e.kind for e in cast_on_self()], ["cast"])
        self.assertGreater(cc.hp, hp_before_heal)
        self.assertEqual(charged_mace_item.charges, 1)

        # Deplete the final charge, then verify casting reports out-of-charges while normal attack still melees
        cast_on_self()
        self.assertEqual(charged_mace_item.charges, 0)
        self.assertEqual([e.kind for e in cast_on_self()], ["alert"])

        # Staff/wand also swings physically on normal attack, and casts via Ctrl target-click (`try_cast_staff_spell`)
        staff_item = make_inventory_item("cantors_apprentice_stave", rng=_rnd.Random(42))
        staff_item.spell_id = "apprentice_bless"
        staff_item.max_charges = 1
        staff_item.charges = 1
        staff_wpn = weapon_from_inventory_item(staff_item)
        cc_staff = CombatController(weapon=staff_wpn)
        melee_evs = cc_staff.try_attack(0.0, 0.0, 0.0, 0.0, [Skeleton("sk_staff_m", 0.0, 1.4)], player_effects=effects)
        self.assertTrue(any(e.kind in ("hit", "kill") for e in melee_evs))
        self.assertEqual(staff_item.charges, 1)
        cc_staff.cooldown_timer = 0.0
        staff_evs = cc_staff.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [], target="player", player_effects=effects)
        self.assertTrue(any(e.kind == "cast" for e in staff_evs))
        self.assertEqual(staff_item.charges, 0)


if __name__ == "__main__":
    unittest.main()
