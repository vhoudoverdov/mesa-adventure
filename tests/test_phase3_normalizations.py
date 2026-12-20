"""Regression tests for Phase 3 gameplay bug fixes and normalized schemas."""
from __future__ import annotations

import math
import types
import unittest

from assets.combat import CombatController
from assets.items import all_items_catalog, get_item
from assets.magic import MagicProjectile
from assets.monsters import (
    CandelabraWraith,
    CobaltDemon,
    DreadSkull,
    Embalmed,
    Gravestepper,
    KeepSapper,
)
from assets.npcs.explorer_gear import ARMOR_SLOTS, build_explorer_gear
from assets.professions.core import PROFESSION_IDS, PROFESSION_REGISTRY, PROFESSION_SPECS
from core.interactions import DUNGEON_EXIT_BIOME_LABELS, INTERIOR_EXIT_KINDS
from core.living_dungeons import DUNGEON_SPECS
from core.quests import QuestLog
from core.ursina_headless_shim import ShimEntity, patch_ursina
from ui.modal_manager import ModalManager


class _FlatWorld:
    """Minimal collision-free flat world stub for headless AI & projectile step tests."""

    @staticmethod
    def resolve_collisions(x: float, z: float, player_radius: float = 0.45) -> tuple[float, float]:
        return x, z

    @staticmethod
    def sample_ground(x: float, z: float) -> tuple[float, bool]:
        return 0.0, False

    @staticmethod
    def has_line_of_sight(x0: float, z0: float, x1: float, z1: float) -> bool:
        return True


class TestPhase3BugFixesAndSchemas(unittest.TestCase):
    def test_physical_thrown_projectiles_are_not_spell_reflected_by_cobalt_demon(self) -> None:
        world = _FlatWorld()
        embalmed = Embalmed("emb_1", 0.0, 0.0)
        embalmed.engaged = True
        embalmed.vial_cooldown_timer = 0.0
        vials = embalmed.try_ranged_attack(0.05, 6.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(vials), 1)
        self.assertFalse(vials[0].is_magical)

        stepper = Gravestepper("gs_1", 0.0, 0.0)
        stepper.engaged = True
        stepper.star_cooldown_timer = 0.0
        stars = stepper.try_ranged_attack(0.05, 9.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(stars), 1)
        self.assertFalse(stars[0].is_magical)

        sapper = KeepSapper("sap_1", 0.0, 0.0)
        sapper.engaged = True
        sapper.bomb_cooldown_timer = 0.0
        bombs = sapper.try_ranged_attack(0.05, 6.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(bombs), 1)
        self.assertFalse(bombs[0].is_magical)

        # CobaltDemon ally (`reflects_magic=True`) must take physical thrown star damage rather than spell-reflecting it
        combat = CombatController()
        demon = CobaltDemon("ally_cd", 4.0, 0.0)
        demon.is_player_ally = True
        start_hp = demon.hp
        star = MagicProjectile(
            projectile_id="test_star",
            spell_id="gravestepper_star",
            owner_id=stepper.id,
            owner_name=stepper.name,
            x=4.0,
            y=1.0,
            z=0.0,
            vx=1.0,
            vy=0.0,
            vz=0.0,
            damage=5,
            damage_type="nature",
            is_magical=False,
        )
        combat.projectiles.append(star)
        events = combat.update(0.02, 20.0, 0.0, 20.0, [stepper, demon], world)
        self.assertLess(demon.hp, start_hp)
        self.assertFalse(any("reflect" in ev.message.lower() for ev in events))

        # True magic bolts (`is_magical=True`) ARE reflected by CobaltDemon
        demon_hp_before_magic = demon.hp
        stepper_hp_before = stepper.hp
        mbolt = MagicProjectile(
            projectile_id="test_mbolt",
            spell_id="adept_magic_bolt",
            owner_id=stepper.id,
            owner_name=stepper.name,
            x=4.0,
            y=1.0,
            z=0.0,
            vx=1.0,
            vy=0.0,
            vz=0.0,
            damage=6,
            damage_type="arcane",
            is_magical=True,
        )
        combat.projectiles.append(mbolt)
        m_events = combat.update(0.02, 20.0, 0.0, 20.0, [stepper, demon], world)
        self.assertEqual(demon.hp, demon_hp_before_magic)
        self.assertLess(stepper.hp, stepper_hp_before)
        self.assertTrue(any("reflect" in ev.message.lower() for ev in m_events))

    def test_candelabra_wraith_and_dread_skull_retreat_when_player_closes_in(self) -> None:
        world = _FlatWorld()
        for cls in (CandelabraWraith, DreadSkull):
            mob = cls("mob_1", 10.0, 10.0)
            mob.engaged = True
            px, pz = 12.0, 10.0  # dist = 2.0 < flee_range (5.0 / 5.5)
            d0 = math.hypot(mob.x - px, mob.z - pz)
            mob.update_ai(0.25, px, pz, world, player_alive=True)
            d1 = math.hypot(mob.x - px, mob.z - pz)
            self.assertGreater(d1, d0 + 0.15, f"{cls.__name__} failed to retreat away from close player")

    def test_explorer_gear_supports_all_five_armor_slots(self) -> None:
        self.assertEqual(ARMOR_SLOTS, ("head", "chest", "legs", "hands", "feet"))
        gear = build_explorer_gear("sunset_sam")
        self.assertIsNotNone(gear)
        assert gear is not None
        self.assertEqual(len(gear.snapshot()), 7)
        gear.set_char_level(40)
        # Find any hands and feet items matching fighter or common requirements
        hands_item = next(
            it for it in all_items_catalog().values() if getattr(it, "armor_slot", "") == "hands" and getattr(it, "armor_class", "") == "fighter"
        )
        feet_item = next(
            it for it in all_items_catalog().values() if getattr(it, "armor_slot", "") == "feet" and getattr(it, "armor_class", "") == "fighter"
        )
        self.assertTrue(gear.equip_item_id(hands_item.id))
        self.assertTrue(gear.equip_item_id(feet_item.id))
        self.assertEqual(gear.snapshot()[5], hands_item.id)
        self.assertEqual(gear.snapshot()[6], feet_item.id)

    def test_normalized_dungeon_modal_profession_item_and_shim_schemas(self) -> None:
        # 1. All 9 DungeonSpecs carry unique seed offsets and populate DUNGEON_EXIT_BIOME_LABELS
        self.assertEqual(len(DUNGEON_SPECS), 9)
        self.assertEqual(len({d.seed_offset for d in DUNGEON_SPECS}), 9)
        for d in DUNGEON_SPECS:
            self.assertEqual(DUNGEON_EXIT_BIOME_LABELS[d.dungeon_id], d.exit_label)
        self.assertEqual(len(INTERIOR_EXIT_KINDS), 8)

        # 2. ModalManager supports `.visible`, `is_item_window`, and `close_all`
        class _DummyModal:
            def __init__(self) -> None:
                self.visible = True
                self.pointer = True

            def is_pointer_over(self) -> bool:
                return self.pointer

            def hide(self) -> None:
                self.visible = False

        mm = ModalManager()
        dm = _DummyModal()
        mm.register("dummy", dm, close_on_zone_change=False, is_item_window=True)
        self.assertTrue(mm.any_open())
        self.assertTrue(mm.is_pointer_over_item_window())
        mm.close_all()
        self.assertFalse(mm.any_open())

        # 3. ProfessionSpec registry + QuestLog.record_craft deed hook
        self.assertEqual(PROFESSION_IDS, ("fishing", "mining", "herbalism", "cooking", "alchemy"))
        self.assertEqual(len(PROFESSION_SPECS), 5)
        self.assertEqual(set(PROFESSION_REGISTRY), set(PROFESSION_IDS))
        deeds: list[tuple[str, int]] = []
        ql = QuestLog()
        ql.deed_hook = lambda kind, amt: deeds.append((kind, amt))
        ql.record_craft("cooking", item_id="dish_canyon_fish_stew", item_name="Canyon Fish Stew", amount=2)
        self.assertEqual(deeds, [("craft", 2)])

        # 4. Unified all_items_catalog / get_item resolves gear, cooking, and alchemy items
        all_cat = all_items_catalog()
        self.assertIn("short_sword", all_cat)
        any_ing = next(k for k in all_cat if k.startswith("ing_"))
        any_pot = next(k for k in all_cat if k.startswith("pot_"))
        self.assertIsNotNone(get_item(any_ing))
        self.assertIsNotNone(get_item(any_pot))

        # 5. patch_ursina context manager swaps and restores module attributes cleanly
        dummy_mod = types.SimpleNamespace(Entity=object)
        with patch_ursina(dummy_mod) as shim_cls:
            self.assertIs(dummy_mod.Entity, ShimEntity)
            self.assertIs(shim_cls, ShimEntity)
        self.assertIs(dummy_mod.Entity, object)


if __name__ == "__main__":
    unittest.main()
