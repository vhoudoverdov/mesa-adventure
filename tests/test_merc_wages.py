"""Unit tests for weekly mercenary wages (`core.merc_wages`)."""
from __future__ import annotations

import json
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
        week = merc_wages.WAGE_PERIOD_HOURS
        self.assertEqual(merc_wages.settle(None, 250, purse), ("not_due", week))
        self.assertEqual(merc_wages.settle(1.0, 250, purse), ("not_due", 1.0))
        self.assertEqual(merc_wages.settle(0.0, 250, purse), ("paid", week))
        self.assertEqual(merc_wages.settle(merc_wages.tick(week, week * 5), 250, purse), ("paid", week))  # no back pay
        self.assertEqual(merc_wages.settle(0.0, 250, purse), ("unpaid", 0.0))
        self.assertEqual(purse.total_copper, 100)

    def test_departure_fades_out_once(self) -> None:
        errand = MercErrand.depart(object())
        self.assertTrue(errand.departing)
        self.assertEqual(errand.tick(2.0, "overworld"), "gone")

    def test_countdown_survives_save_and_reload(self) -> None:
        """The session calendar restarts at day 0, so the week must finish on hours alone."""
        prof = PlayerProfile()
        prof.merc_wage_hours_left = merc_wages.tick(merc_wages.WAGE_PERIOD_HOURS, 100.0)
        loaded = PlayerProfile.from_dict(json.loads(json.dumps(prof.to_dict())))
        self.assertEqual(loaded.merc_wage_hours_left, 68.0)
        left = merc_wages.tick(loaded.merc_wage_hours_left, 68.0)
        self.assertEqual(merc_wages.settle(left, 250, Currency(250))[0], "paid")

    def test_save_with_old_due_day_starts_a_fresh_week(self) -> None:
        data = PlayerProfile().to_dict()
        data.pop("merc_wage_hours_left")
        data["merc_wage_due_day"] = 123
        self.assertIsNone(PlayerProfile.from_dict(data).merc_wage_hours_left)


if __name__ == "__main__":
    unittest.main()
