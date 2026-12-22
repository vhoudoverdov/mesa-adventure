"""Regression tests for persistence, save-bloat, and teardown bugs uncovered by the overnight audit."""
from __future__ import annotations

import json
import random
import unittest


class TestOvernightAuditFixes(unittest.TestCase):
    """Lock in fixes for INV-01..INV-08 and scene teardown helpers."""

    def test_notice_seq_and_empty_notices_round_trip(self) -> None:
        from assets.professions.core import PlayerProfile
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=101)
        qlog = PlayerProfile().quest_log
        for _ in range(5):
            avail = em.available_notices(qlog)
            if avail:
                em.accept_notice(0, qlog)
        seq_before = em._notice_seq
        self.assertGreater(seq_before, 3)

        em_reloaded = EmergenceManager(seed=101)
        em_reloaded.load_dict(em.to_dict())
        self.assertGreaterEqual(em_reloaded._notice_seq, seq_before)

        # Ensure reloaded PlayerProfile never generates colliding notice quest_ids against active quests
        prof = PlayerProfile()
        for _ in range(4):
            avail = prof.emergence.available_notices(prof.quest_log)
            if avail:
                prof.emergence.accept_notice(0, prof.quest_log)
        active_ids = {q.quest_id for q in prof.quest_log.active()}
        prof2 = PlayerProfile.from_dict(json.loads(json.dumps(prof.to_dict())))
        board_ids = {n.quest_id for n in prof2.emergence.notices}
        self.assertTrue(active_ids.isdisjoint(board_ids))

    def test_blood_moon_dusk_countdown_preserved_across_afternoon_save(self) -> None:
        from core.blood_moon import BloodMoonSim

        bm = BloodMoonSim(rng=random.Random(77))
        bm.update(17.5, 0.25)
        nights_before = bm.nights_until

        bm2 = BloodMoonSim(rng=random.Random(77))
        bm2.load_dict(bm.to_dict())
        bm2.update(18.5, 1.0)
        self.assertTrue(bm2.nights_until < nights_before or bm2.active)

    def test_virtual_explorer_delve_away_hours_and_bonus_deeds_persist(self) -> None:
        from core.emergence import EmergenceManager

        em1 = EmergenceManager(seed=303)
        ex0 = em1.virtual_explorers.explorers[0]
        ex0.away_hours = 7.5
        ex0.bonus_deeds = 12.25

        em2 = EmergenceManager(seed=303)
        em2.virtual_explorers.load_dict(em1.virtual_explorers.to_dict())
        ex0_after = em2.virtual_explorers.explorers[0]
        self.assertAlmostEqual(ex0_after.away_hours, 7.5, places=1)
        self.assertAlmostEqual(ex0_after.bonus_deeds, 12.25, places=2)

    def test_inventory_paper_doll_flag_and_used_slots_round_trip(self) -> None:
        from assets.items import make_inventory_item
        from assets.professions.core import PlayerProfile

        prof = PlayerProfile()
        prof.level = 50
        prof.inventory.set_paper_doll(True)
        sw = make_inventory_item("longsword", 1)
        idx = prof.inventory.add_item(sw)
        self.assertIsNotNone(idx)
        prof.inventory.equip_slot(idx)
        for _ in range(25):
            prof.inventory.add_item(make_inventory_item("falchion", 1))

        self.assertGreater(prof.inventory.capacity, 25)
        self.assertEqual(prof.inventory.used_slots, 25)

        reloaded = PlayerProfile.from_dict(json.loads(json.dumps(prof.to_dict())))
        self.assertTrue(reloaded.inventory.active_bag.paper_doll)
        self.assertEqual(reloaded.inventory.used_slots, 25)

    def test_inn_stations_refine_and_age_when_stash_is_full(self) -> None:
        from assets.items import make_inventory_item
        from assets.items.cooking_items import add_ingredient_to_inventory
        from assets.professions.core import PlayerProfile
        from assets.professions.herbalism import HERB_CATALOG

        prof = PlayerProfile()
        for _ in range(23):
            prof.inn_stash.add_item(make_inventory_item("longsword", 1))
        prof.inn_stash.add_item(make_inventory_item("pot_minor_healing_d", 1))
        add_ingredient_to_inventory(prof.inn_stash, HERB_CATALOG[0].id, 2)  # the cask's ingredients
        self.assertEqual(prof.inn_stash.used_slots, 25)

        prof.emergence.inn_stations.unlocked.add("aging_cask")
        msg = prof.emergence.inn_stations._age_potion(prof.inn_stash)
        self.assertIsNotNone(msg)
        self.assertTrue(
            any(
                it is not None and it.item_id == "pot_minor_healing_t"
                for it in prof.inn_stash.active_bag.slots
            )
        )

    def test_auction_house_claims_compaction_preserves_wealth_and_bounds_size(self) -> None:
        from assets.items import make_inventory_item
        from core.emergence import EmergenceManager

        ah = EmergenceManager(seed=55).item_market.auction
        expected_min_copper = 0
        for i in range(200):
            ah._claim_copper(25, f"Refund #{i}")
            expected_min_copper += 25
            sw = make_inventory_item("short_sword", 1)
            ah._claim_item(sw.to_dict(), f"Expired #{i}")

        self.assertLessEqual(len(ah.claims), ah.CLAIM_KEEP)
        collected_items: list[object] = []
        copper_out, names = ah.collect(lambda it: (collected_items.append(it) or True))
        self.assertGreater(copper_out, expected_min_copper)
        self.assertEqual(len(names), ah.CLAIM_KEEP - 1)
        self.assertEqual(len(ah.claims), 0)

    def test_quest_log_completed_ids_bounded_in_memory(self) -> None:
        from assets.professions.core import PlayerProfile
        from core.quests import Quest, QuestObjective

        ql = PlayerProfile().quest_log
        for i in range(310):
            q = Quest(
                quest_id=f"q_cap_{i}",
                title="Cap Test",
                template_id="tpl_cap",
                objectives=[QuestObjective(text="Done", current=1, target=1, kind="deliver_message")],
                reward_copper=5,
            )
            ql.accept(q)
            ql.turn_in(q.quest_id)
        self.assertLessEqual(len(ql.completed_ids), 200)

    def test_snake_spider_venom_reagent_drop_reachable(self) -> None:
        from assets.combat import CombatController
        from assets.monsters import spawn_monster

        cc = CombatController(reaction_rules=())
        snake = spawn_monster("snake", "s1", 0.0, 0.0, seed=1)
        drops = cc.spawn_monster_item_drop(snake, force_drop=True)
        self.assertEqual([d.item.item_id for d in drops], ["rg_spider_venom"])

    def test_balance_finesse_dex_scaling_2h_cadence_and_physical_armor_mitigation(self) -> None:
        from assets.items import make_inventory_item
        from assets.weapons.base import InventorySwordWeapon, weapon_from_inventory_item
        from core.inventory import Inventory
        from core.stats import compute_character_stats

        # 1. Finesse DEX scaling on dual-wield daggers & rapiers + scaled Glancing Dodge
        inv = Inventory()
        inv.set_paper_doll(True)
        dag = make_inventory_item("eclipse_fang_daggers", rng=random.Random(9))
        idx = inv.add_item(dag)
        inv.active_bag.slots[idx].equipped = True
        plate = make_inventory_item("aegis_plate_of_eternal_vigil", rng=random.Random(9))
        p_idx = inv.add_item(plate)
        inv.active_bag.slots[p_idx].equipped = True

        st = compute_character_stats(inventory=inv, allocated_stats={"strength": 0, "dexterity": 75, "magic": 0, "vitality": 20})
        wpn = weapon_from_inventory_item(dag)
        self.assertTrue(wpn.is_finesse)
        self.assertTrue(wpn.dual_wield)
        self.assertGreater(st.finesse_damage_bonus, st.melee_damage_bonus)
        self.assertGreater(st.glancing_dodge_reduction(30), 5)
        self.assertGreater(st.armor_rating, 20)
        self.assertGreater(st.physical_armor_mitigation(28), 3)

        # 2. Reduced 2H sword cooldown tax (1.10x instead of 1.25x)
        self.assertAlmostEqual(InventorySwordWeapon.TWO_HANDED_SWORD_COOLDOWN_MULT, 1.10, places=2)

    def test_congregation_chant_recharge_window_and_direct_bolt_buffs(self) -> None:
        from assets.magic import SPELL_CATALOG
        from assets.monsters import spawn_monster

        cg = spawn_monster("congregation", "cg_rch", 0.0, 0.0, seed=4)
        ally = spawn_monster("embalmed", "emb_rch", 3.0, 0.0, seed=4)
        ally.engaged = True
        first = cg.try_cast_archmage_war_chant(0.05, [cg, ally])
        self.assertEqual(len(first), 1)
        self.assertAlmostEqual(cg.chant_recharge_timer, cg.CHANT_RECHARGE_SECONDS, places=2)
        # Immediate follow-up tick is gated by the 14s recharge window (cannot double-stack Enrage+Haste instantly)
        self.assertEqual(cg.try_cast_archmage_war_chant(0.05, [cg, ally]), [])

        self.assertGreaterEqual(SPELL_CATALOG["adept_magic_bolt"].min_damage, 4)
        self.assertGreaterEqual(SPELL_CATALOG["adept_bolt"].min_damage, 4)
        self.assertGreaterEqual(SPELL_CATALOG["adept_holy_bolt"].min_damage, 5)
        self.assertGreaterEqual(SPELL_CATALOG["archmage_nova"].min_damage, 6)
        self.assertGreaterEqual(SPELL_CATALOG["archmage_nova"].max_damage, 9)

    def test_endgame_l30_to_l80_sacred_and_renowned_itemization_and_overheal_ward(self) -> None:
        from assets.items import ITEM_CATALOG, ItemRarity, make_inventory_item
        from assets.professions.alchemy import MONSTER_REAGENT_DROPS, POTION_BY_ID, apply_restorative_heal, potion_heal
        from core.inventory import equip_slot_key
        from core.item_requirements import get_item_requirements
        from core.player_effects import PlayerEffectManager

        # 1. Sacred items span all 9 paper-doll equipment slots and L25-L80+ requirement tiers exist
        sacred_slots = set()
        high_level_items = 0
        for iid, it in ITEM_CATALOG.items():
            inst = make_inventory_item(iid, rng=random.Random(17))
            req = get_item_requirements(inst)
            if req.level >= 30:
                high_level_items += 1
            if it.rarity == ItemRarity.SACRED:
                sk = equip_slot_key(inst)
                if sk:
                    sacred_slots.add(sk)
        self.assertGreaterEqual(high_level_items, 35)
        self.assertEqual(
            sacred_slots,
            {
                "weapon",
                "offhand",
                "armor:head",
                "armor:chest",
                "armor:legs",
                "armor:hands",
                "armor:feet",
                "trinket:necklace",
                "trinket:charm",
            },
        )

        # 2. Tier 3 / Quintessence restorative excess healing grants a 10s temporary Vitality Ward
        fx = PlayerEffectManager()
        g_heal = potion_heal(POTION_BY_ID["pot_greater_healing"], 3, True)
        new_hp, gained, ward_hp = apply_restorative_heal(
            90, 120, g_heal, tier=3, quintessence=True, potion_name="Greater Healing", player_effects=fx
        )
        self.assertEqual((new_hp, gained), (120, 30))
        self.assertGreater(ward_hp, 0)
        rem_dmg, ward_lbl = fx.mitigate_damage(15, "physical")
        self.assertLess(rem_dmg, 15)
        self.assertIn("Ward", ward_lbl)

        # 3. Hostile combat foes carry rg_spider_venom
        for sp in ("mushroom", "embalmed", "gravestepper"):
            self.assertEqual(MONSTER_REAGENT_DROPS[sp][0], "rg_spider_venom")


if __name__ == "__main__":
    unittest.main()
