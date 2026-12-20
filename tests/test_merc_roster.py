"""Persistent mercenary roster: levels/gear survive re-hires and death; Brother Aldric revives the fallen."""

from __future__ import annotations

import unittest

from assets.professions.core import PlayerProfile
from core import merc_roster
from core.currency import Currency
from core.inventory import Inventory
from ui.mercenary_ui import hire_mercenary


class TestMercRoster(unittest.TestCase):
    def _hire(self, mid, roster, purse, cur=None):
        return hire_mercenary(mid, purse, Inventory(), cur, 0.0, 0.0, 0.0, roster=roster)

    def test_revive_cost_is_steep_and_monotonic(self) -> None:
        costs = [merc_roster.revive_cost(lv) for lv in (1, 5, 10, 30, 60, 90)]
        self.assertEqual(costs, sorted(costs))
        self.assertEqual(len(set(costs)), len(costs))
        self.assertGreater(merc_roster.revive_cost(60), 10 * merc_roster.revive_cost(10) / 2)
        self.assertGreater(merc_roster.revive_cost(90), 200_000)

    def test_swap_keeps_level_and_gear(self) -> None:
        roster: dict = {}
        purse = Currency(total_copper=100_000)
        ok, _, barb, _ = self._hire("merc_barbarian", roster, purse)
        self.assertTrue(ok)
        barb.set_char_level(14)
        bag_before = sum(1 for s in barb.inventory.active_bag.slots if s is not None)
        ok, _, rogue, ov = self._hire("merc_rogue", roster, purse, barb)
        self.assertTrue(ok)
        self.assertEqual(ov, [])
        self.assertEqual(rogue.char_level, 5)
        ok, _, barb2, _ = self._hire("merc_barbarian", roster, purse, rogue)
        self.assertTrue(ok)
        self.assertEqual(barb2.char_level, 14)
        self.assertEqual(sum(1 for s in barb2.inventory.active_bag.slots if s is not None), bag_before)
        self.assertEqual(barb2.hp, barb2.max_hp)

    def test_fallen_blocks_hire_until_revived_and_all_three_can_fall(self) -> None:
        roster: dict = {}
        purse = Currency(total_copper=100_000)
        mercs = []
        for mid in ("merc_barbarian", "merc_rogue", "merc_hedge_mage"):
            ok, _, m, _ = self._hire(mid, roster, purse)
            self.assertTrue(ok)
            m.set_char_level(9)
            mercs.append(m)
        for m in mercs:
            merc_roster.store(roster, m, fallen=True)
        self.assertEqual(len(merc_roster.fallen_ids(roster)), 3)
        before = purse.total_copper
        for mid in ("merc_barbarian", "merc_rogue", "merc_hedge_mage"):
            ok, msg, m, _ = self._hire(mid, roster, purse)
            self.assertFalse(ok)
            self.assertIn("Aldric", msg)
        self.assertEqual(purse.total_copper, before)
        self.assertTrue(merc_roster.revive(roster, "merc_rogue"))
        free_purse = Currency(total_copper=0)
        ok, _, back, _ = hire_mercenary("merc_rogue", free_purse, Inventory(), None, 0.0, 0.0, 0.0, roster=roster, free=True)
        self.assertTrue(ok)
        self.assertEqual(back.char_level, 9)
        self.assertEqual(free_purse.total_copper, 0)
        self.assertFalse(merc_roster.revive(roster, "merc_rogue"))
        ok, _, rogue, _ = self._hire("merc_rogue", roster, purse)
        self.assertTrue(ok)
        self.assertEqual(rogue.char_level, 9)

    def test_roster_round_trips_and_legacy_save_seeds_roster(self) -> None:
        roster: dict = {}
        ok, _, barb, _ = self._hire("merc_barbarian", roster, Currency(total_copper=10_000))
        barb.set_char_level(11)
        merc_roster.store(roster, barb, fallen=True)
        prof = PlayerProfile()
        prof.merc_roster = roster
        loaded = PlayerProfile.from_dict(prof.to_dict())
        self.assertTrue(merc_roster.is_fallen(loaded.merc_roster, "merc_barbarian"))
        self.assertEqual(merc_roster.entry_level(loaded.merc_roster["merc_barbarian"]), 11)
        legacy = PlayerProfile()
        legacy.mercenary_data = barb.to_save_dict()
        data = legacy.to_dict()
        data.pop("merc_roster", None)
        seeded = PlayerProfile.from_dict(data)
        self.assertFalse(merc_roster.is_fallen(seeded.merc_roster, "merc_barbarian"))
        self.assertEqual(merc_roster.entry_level(seeded.merc_roster["merc_barbarian"]), 11)


if __name__ == "__main__":
    unittest.main()
