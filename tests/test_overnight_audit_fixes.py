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
        from assets.professions.core import PlayerProfile

        prof = PlayerProfile()
        for _ in range(24):
            prof.inn_stash.add_item(make_inventory_item("longsword", 1))
        prof.inn_stash.add_item(make_inventory_item("pot_minor_healing_d", 1))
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


if __name__ == "__main__":
    unittest.main()
