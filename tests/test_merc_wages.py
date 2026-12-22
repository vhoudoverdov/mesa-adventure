"""Unit tests for weekly mercenary wages (`core.merc_wages`)."""
from __future__ import annotations

import unittest

from assets.professions.core import PlayerProfile
from core import merc_wages
from core.currency import Currency
from core.merc_errand import MercErrand


class TestMercWages(unittest.TestCase):
    def test_wage_scales_with_level(self) -> None:
        self.assertEqual(merc_wages.weekly_wage(2500), 250)
        self.assertEqual(merc_wages.weekly_wage(2500, 10), 375)

    def test_settle_charges_once_per_week(self) -> None:
        purse = Currency(600)
        self.assertEqual(merc_wages.settle(None, 3, 250, purse), ("not_due", 10))
        self.assertEqual(merc_wages.settle(10, 9, 250, purse), ("not_due", 10))
        self.assertEqual(merc_wages.settle(10, 10, 250, purse), ("paid", 17))
        self.assertEqual(merc_wages.settle(17, 40, 250, purse), ("paid", 47))  # no back pay
        self.assertEqual(merc_wages.settle(47, 47, 250, purse), ("unpaid", 47))
        self.assertEqual(purse.total_copper, 100)

    def test_departure_fades_out_once(self) -> None:
        errand = MercErrand.depart(object())
        self.assertTrue(errand.departing)
        self.assertEqual(errand.tick(2.0, "overworld"), "gone")

    def test_due_day_persists(self) -> None:
        prof = PlayerProfile()
        prof.merc_wage_due_day = 123
        self.assertEqual(PlayerProfile.from_dict(prof.to_dict()).merc_wage_due_day, 123)


if __name__ == "__main__":
    unittest.main()
