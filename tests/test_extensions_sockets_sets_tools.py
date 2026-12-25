"""Unit tests for caster legs, daggers, bows, elemental/tactical ammo tiers,
tiered profession tools & resource gating, item sockets & gems (mob drops +
Alchemy->Forgecraft pipeline), and the Forestman item set."""
from __future__ import annotations

import random
import unittest

from assets.combat.controller import CombatController
from assets.items import (
    AMMO_CATALOG,
    BOW_CATALOG,
    DAGGER_CATALOG,
    GEM_CATALOG,
    ITEM_CATALOG,
    TOOL_CATALOG,
    ItemRarity,
    equipped_tool_tier,
    make_inventory_item,
)
from assets.items.rolls import is_socket_eligible
from assets.monsters import Skeleton
from assets.professions import alchemy as alch
from assets.professions import forgecraft as fc
from assets.professions.core import PlayerProfile
from assets.professions.fishing import roll_fish_catch
from assets.professions.herbalism import HERB_CATALOG, HerbNode, can_gather_herb
from assets.professions.mining import DEPOSIT_TYPES, MINERAL_CATALOG, MiningSession, OreDeposit
from assets.weapons import InventoryRangedWeapon, weapon_from_inventory_item
from core.inventory import Inventory
from core.item_sets import ITEM_SET_CATALOG, active_set_bonuses, equipped_set_counts
from core.stats import compute_character_stats


class TestCatalogFleshoutAndAmmo(unittest.TestCase):
    def test_caster_legs_daggers_bows_and_ammo_counts(self) -> None:
        caster_legs = [k for k, v in ITEM_CATALOG.items() if getattr(v, "subtype", "") == "caster_legs"]
        daggers = [k for k, v in ITEM_CATALOG.items() if getattr(v, "subtype", "") == "dagger"]
        bows = [k for k, v in ITEM_CATALOG.items() if getattr(v, "subtype", "") == "bow"]
        self.assertGreaterEqual(len(caster_legs), 15)
        self.assertGreaterEqual(len(daggers), 12)
        self.assertGreaterEqual(len(bows), 10)
        self.assertGreaterEqual(len(AMMO_CATALOG), 15)
        self.assertIn("arrows", ITEM_CATALOG)
        self.assertIn("silvered_arrows", ITEM_CATALOG)
        self.assertIn("ember_arrows", ITEM_CATALOG)
        self.assertIn("sunstone_siege_bolts", ITEM_CATALOG)

    def test_bow_fires_elemental_and_tactical_ammo_in_combat(self) -> None:
        inv = Inventory()
        s_bow = inv.add_item(make_inventory_item("yew_hunting_bow"))
        inv.equip_slot(s_bow)
        inv.add_item(make_inventory_item("silvered_arrows", quantity=10))
        wpn = weapon_from_inventory_item(inv.get_slot(s_bow))
        self.assertIsInstance(wpn, InventoryRangedWeapon)
        self.assertTrue(wpn.two_handed)
        self.assertEqual(wpn.ammo_type, "arrows")

        ctrl = CombatController(weapon=wpn)
        ctrl.player_inventory = inv
        skel = Skeleton("sk1", x=0.0, y=0.0, z=4.0)
        events = ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [skel], inventory=inv, rng=random.Random(7))
        self.assertTrue(any(ev.kind == "ranged_shot" for ev in events))
        self.assertEqual(inv.count_ammo("arrows"), 9)
        self.assertEqual(len(ctrl.projectiles), 1)
        self.assertGreater(getattr(ctrl.projectiles[0], "ammo_undead_bonus", 0), 0)


class TestTieredToolsAndResourceGating(unittest.TestCase):
    def test_mining_deposits_require_tiered_pickaxes(self) -> None:
        self.assertEqual(DEPOSIT_TYPES["copper"].required_tool_tier, 1)
        self.assertEqual(DEPOSIT_TYPES["quartz"].required_tool_tier, 2)
        self.assertEqual(DEPOSIT_TYPES["silver"].required_tool_tier, 2)
        self.assertEqual(DEPOSIT_TYPES["gold"].required_tool_tier, 3)
        self.assertEqual(DEPOSIT_TYPES["amethyst"].required_tool_tier, 3)
        self.assertEqual(DEPOSIT_TYPES["sunstone"].required_tool_tier, 4)

        profile = PlayerProfile()
        sun_dep = OreDeposit("dep_sun", "sunstone", "tomb", 0.0, 0.0, 1.0)
        session = MiningSession()
        ok_t1, msg_t1 = session.try_start(0.0, 0.0, [sun_dep], profile, tool_tier=1)
        self.assertFalse(ok_t1)
        self.assertIn("Tier 4", msg_t1)

        ok_t4, _ = session.try_start(0.0, 0.0, [sun_dep], profile, tool_tier=4)
        self.assertTrue(ok_t4)

    def test_fishing_and_herbalism_respect_tool_tiers(self) -> None:
        rng = random.Random(42)
        for _ in range(30):
            sp, _, _ = roll_fish_catch("mesa", "DAY", 20, rng=rng, tool_tier=1)
            self.assertEqual(sp.required_tool_tier, 1)

        rare_herb = next(h for h in HERB_CATALOG if h.rarity == "rare")
        node = HerbNode("hn1", rare_herb.id, "valley", 0.0, 0.0, 0.0)
        ok_low, msg_low = can_gather_herb(node, tool_tier=1)
        self.assertFalse(ok_low)
        self.assertIn("Tier 3", msg_low)
        ok_hi, _ = can_gather_herb(node, tool_tier=3)
        self.assertTrue(ok_hi)

        inv = Inventory()
        slot = inv.add_item(make_inventory_item("sunstone_war_pickaxe"))
        inv.equip_slot(slot)
        self.assertEqual(equipped_tool_tier(inv, "pickaxe"), 4)
        self.assertGreaterEqual(len(TOOL_CATALOG), 10)


class TestSocketsGemsAndAlchemyForgecraft(unittest.TestCase):
    def test_socket_eligibility_rules_and_count_range(self) -> None:
        # Eligible: chest, head, legs, weapon, shield
        for iid in ("longsword", "forestmans_shield", "linen_under_hose", "novice_cloth_hood", "forestmans_jerkin"):
            it = make_inventory_item(iid, rng=random.Random(1))
            self.assertTrue(is_socket_eligible(it), f"{iid} should be socket-eligible")

        # Ineligible: hands, feet, trinket/charm, ammo, gems
        for iid in ("forestmans_boots", "bolts", "gem_ember_ruby"):
            it = make_inventory_item(iid, rng=random.Random(1))
            self.assertFalse(is_socket_eligible(it), f"{iid} must NOT be socket-eligible")
        charm_id = next(k for k, v in ITEM_CATALOG.items() if v.category == "trinket")
        self.assertFalse(is_socket_eligible(make_inventory_item(charm_id, rng=random.Random(1))))
        gloves_id = next(k for k, v in ITEM_CATALOG.items() if "glove" in getattr(v, "subtype", "") or "gauntlet" in getattr(v, "subtype", ""))
        self.assertFalse(is_socket_eligible(make_inventory_item(gloves_id, rng=random.Random(1))))

        # Rolling sockets produces 1, 2, or 3 sockets when triggered
        rolled_counts = set()
        for seed in range(250):
            it = make_inventory_item("longsword", rng=random.Random(seed))
            if it.sockets > 0:
                rolled_counts.add(it.sockets)
        self.assertTrue(rolled_counts.issubset({1, 2, 3}))
        self.assertGreaterEqual(len(rolled_counts), 2)

    def test_gem_socketing_stats_persistence_and_alchemy_forgecraft_pipeline(self) -> None:
        # Alchemy has Lapidary Flux, and Forgecraft uses it to cut Gems
        self.assertIn("pot_lapidary_flux", alch.POTION_BY_ID)
        copper_mid = next(m.id for m in MINERAL_CATALOG if m.deposit_type == "copper")
        inputs = {f"min_{copper_mid}": 2, "pot_lapidary_flux_d": 1}
        matched = fc.match_forge_recipe(inputs)
        self.assertIsNotNone(matched)
        self.assertEqual(matched[0].kind, "gem")
        self.assertEqual(matched[0].ammo_item_id, "gem_ember_ruby")

        # Socketing a gem applies modest latent stats and round-trips through to_dict/from_dict
        inv = Inventory()
        sword = make_inventory_item("longsword", rng=random.Random(99))
        sword.sockets = 2
        sword.socketed_gems = []
        gem = make_inventory_item("gem_ember_ruby")
        self.assertTrue(sword.can_socket_gem(gem))
        self.assertTrue(sword.socket_gem(gem))
        self.assertEqual(sword.open_sockets, 1)

        restored = type(sword).from_dict(sword.to_dict())
        self.assertEqual(restored.sockets, 2)
        self.assertEqual(restored.socketed_gems, ["gem_ember_ruby"])

        base_stats = compute_character_stats(inv)
        s_idx = inv.add_item(restored)
        inv.equip_slot(s_idx)
        gemmed_stats = compute_character_stats(inv)
        self.assertEqual(gemmed_stats.strength, base_stats.strength + 1)
        self.assertEqual(len(GEM_CATALOG), 8)


class TestForestmanItemSet(unittest.TestCase):
    def test_forestman_set_bonuses_and_coin_find_scaling(self) -> None:
        self.assertIn("forestman", ITEM_SET_CATALOG)
        inv = Inventory()
        for iid in ("forestmans_hood", "forestmans_jerkin", "forestmans_breeches", "forestmans_boots"):
            slot = inv.add_item(make_inventory_item(iid, rng=random.Random(10)))
            inv.equip_slot(slot)
        counts = equipped_set_counts(inv)
        self.assertEqual(counts.get("forestman"), 4)
        bonuses = active_set_bonuses(inv)
        self.assertEqual(len(bonuses), 1)
        self.assertEqual(len(bonuses[0][2]), 3)  # 2pc, 3pc, 4pc unlocked

        stats = compute_character_stats(inv)
        self.assertAlmostEqual(stats.coin_find_pct, 0.50, places=2)  # two thirds of 15% + 25% + 35%
        self.assertGreaterEqual(stats.dexterity, 10 + 5)           # +2 (2pc) + 3 (4pc)

        ctrl = CombatController()
        ctrl.player_stats = stats
        ctrl._spawn_coin_burst(0.0, 0.0, 0.0, 100, rng=random.Random(3))
        self.assertEqual(len(ctrl.coin_drops), 1)
        self.assertEqual(ctrl.coin_drops[0].amount_copper, 150)

    def test_item_tooltip_wraps_set_bonuses_and_long_stats_and_sizes_width(self) -> None:
        from types import SimpleNamespace
        from ui.inventory_ui import (
            TOOLTIP_MAX_LINE_CHARS,
            TOOLTIP_MAX_W,
            TOOLTIP_MIN_W,
            compute_tooltip_width,
            format_item_tooltip_lines,
        )

        shield = make_inventory_item("forestmans_shield", rng=random.Random(10))
        lines = format_item_tooltip_lines(shield)
        self.assertTrue(any("Set: Forestman's Greenwood Attire" in ln for ln in lines))
        for ln in lines:
            self.assertLessEqual(
                len(ln),
                TOOLTIP_MAX_LINE_CHARS,
                f"Tooltip line exceeded {TOOLTIP_MAX_LINE_CHARS} chars: {ln!r}",
            )
        joined = " ".join(ln.strip() for ln in lines)
        for expected in ("+17% Coin Find", "+3% Swiftness", "+23% Coin Find", "+6 Max HP", "+33% Coin Find", "+10% Regen"):
            self.assertIn(expected, joined)

        # General long stat value also wraps cleanly within the line limit
        shield.stats["Trait"] = "Greenwood Stag of the Whispering Canopy and Silver Brook"
        long_lines = format_item_tooltip_lines(shield)
        for ln in long_lines:
            self.assertLessEqual(len(ln), TOOLTIP_MAX_LINE_CHARS, f"Long stat line not wrapped: {ln!r}")

        # Dynamic tooltip width stays at min_w for short text, expands for wide text, and caps at max_w
        short_ent = SimpleNamespace(text="Short", scale_x=0.54, width=0.10)
        self.assertAlmostEqual(compute_tooltip_width(short_ent), TOOLTIP_MIN_W)
        wide_ent = SimpleNamespace(text="Wide Header", scale_x=0.60, width=0.70)
        self.assertAlmostEqual(compute_tooltip_width(wide_ent), 0.70 * 0.60 + 0.036)
        huge_ent = SimpleNamespace(text="Huge", scale_x=0.60, width=2.0)
        self.assertAlmostEqual(compute_tooltip_width(huge_ent), TOOLTIP_MAX_W)

    def test_vermilion_knight_regalia_five_piece_set_bonuses_and_tooltip(self) -> None:
        from ui.inventory_ui import TOOLTIP_MAX_LINE_CHARS, format_item_tooltip_lines

        self.assertIn("vermilion_knight", ITEM_SET_CATALOG)
        spec = ITEM_SET_CATALOG["vermilion_knight"]
        self.assertEqual(spec.name, "Vermilion Knight Regalia")
        self.assertEqual(len(spec.item_ids), 5)

        inv = Inventory()
        piece_ids = (
            "vermilion_knight_helm",
            "vermilion_knight_cuirass",
            "vermilion_knight_greaves",
            "vermilion_knight_gauntlets",
            "vermilion_knight_sabatons",
        )
        for iid in piece_ids:
            slot = inv.add_item(make_inventory_item(iid, rng=random.Random(17)))
            inv.equip_slot(slot)

        counts = equipped_set_counts(inv)
        self.assertEqual(counts.get("vermilion_knight"), 5)
        bonuses = active_set_bonuses(inv)
        self.assertEqual(len(bonuses), 1)
        self.assertEqual(len(bonuses[0][2]), 4)  # 2pc, 3pc, 4pc, 5pc all unlocked

        stats = compute_character_stats(inv)
        # Strength: base 10 + 2 (2pc) + 3 (4pc) + 4 (5pc) = 19
        self.assertEqual(stats.strength, 19)
        # Vitality: base 10 + 3 (3pc) + 4 (5pc) = 17
        self.assertEqual(stats.vitality, 17)
        # Armor: 12 + 15 + 12 + 9 + 9 = 57 base + 4 (2pc) + 6 (4pc) = 67
        self.assertEqual(stats.armor_rating, 67)
        self.assertEqual(stats.bonus_resist_all, 2)
        self.assertEqual(stats.bonus_max_hp, 26)
        self.assertAlmostEqual(stats.bonus_attack_speed_pct, 0.04, places=3)
        self.assertAlmostEqual(stats.bonus_regen_pct, 0.12, places=3)

        helm = inv.get_equipped("armor", "head")
        lines = format_item_tooltip_lines(helm, owner_inventory=inv)
        self.assertTrue(any("Set: Vermilion Knight Regalia (5/5)" in ln for ln in lines))
        for ln in lines:
            self.assertLessEqual(len(ln), TOOLTIP_MAX_LINE_CHARS, f"Tooltip line too wide: {ln!r}")

        # Verify Imperial Hussar winged helm produces elaborate multi-part 3D overlays on rigs
        from assets.monsters.visuals.equipment import build_head_armor_overlays

        emitted: list[tuple] = []
        build_head_armor_overlays(
            lambda pos, sc, rgb, parent=None, rot=(0.0, 0.0, 0.0): emitted.append((pos, sc, rgb, rot)),
            helm,
            None,
            "explorer",
        )
        self.assertGreaterEqual(len(emitted), 20)


if __name__ == "__main__":
    unittest.main()
