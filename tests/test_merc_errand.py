"""Headless tests for the mercenary quest turn-in errand (`core/merc_errand.py`)."""
from __future__ import annotations

import unittest

from assets.professions.core import PlayerProfile
from core import merc_errand as me
from core.merc_errand import (
    MercErrand,
    auction_claim_summary,
    auction_errand_fee,
    errand_duration,
    errand_fee,
    merc_free_bag_slots,
    package_errand_fee,
)


class _FakeMerc:
    name = "Brannoch the Bold"
    alive = True
    removed = False


class TestMercErrand(unittest.TestCase):
    def test_fee_is_a_quarter_of_rewards_with_a_per_quest_floor(self) -> None:
        self.assertEqual(errand_fee([400]), 100)
        self.assertEqual(errand_fee([4]), me.MIN_FEE_PER_QUEST)
        self.assertEqual(errand_fee([400, 4]), 100 + me.MIN_FEE_PER_QUEST)
        self.assertEqual(errand_fee([]), 0)

    def test_duration_grows_per_quest_and_caps(self) -> None:
        self.assertEqual(errand_duration(1), me.BASE_DURATION_S)
        self.assertGreater(errand_duration(3), errand_duration(1))
        self.assertEqual(errand_duration(999), me.MAX_DURATION_S)

    def test_full_cycle_outdoors(self) -> None:
        e = MercErrand.start(_FakeMerc(), quest_count=1, fee=50)
        self.assertEqual(e.state, me.LEAVING)
        self.assertTrue(e.merc_in_world)
        self.assertAlmostEqual(e.fade_scale, 1.0)
        e.tick(me.FADE_S * 0.5, "overworld")
        self.assertLess(e.fade_scale, 0.6)
        self.assertEqual(e.tick(me.FADE_S, "overworld"), "gone")
        self.assertEqual(e.state, me.AWAY)
        self.assertFalse(e.merc_in_world)
        self.assertEqual(e.tick(e.total_s * 0.5, "overworld"), None)
        self.assertAlmostEqual(e.progress, 0.5, places=2)
        self.assertEqual(e.tick(e.total_s, "overworld"), "return")
        self.assertEqual(e.state, me.RETURNING)
        self.assertLessEqual(e.fade_scale, 0.01)
        self.assertEqual(e.tick(me.FADE_S, "overworld"), "back")

    def test_waits_indoors_until_player_exits(self) -> None:
        e = MercErrand.start(_FakeMerc(), quest_count=1, fee=50)
        e.tick(me.FADE_S, "overworld")
        self.assertIsNone(e.tick(e.total_s + 5.0, "tavern"))
        self.assertEqual(e.state, me.WAITING)
        self.assertIn("Waiting", e.label("Brannoch"))
        self.assertIsNone(e.tick(30.0, "tomb"))
        self.assertEqual(e.state, me.WAITING)
        self.assertEqual(e.tick(0.1, "overworld"), "return")

    def test_hud_label_shows_countdown(self) -> None:
        e = MercErrand.start(_FakeMerc(), quest_count=1, fee=50)
        e.tick(me.FADE_S, "overworld")
        self.assertIn("1:00", e.label("Brannoch"))
        self.assertEqual(me.format_clock(61.2), "1:02")

    def test_save_roundtrip_demotes_fades_to_stable_states(self) -> None:
        e = MercErrand.start(_FakeMerc(), quest_count=2, fee=75)
        self.assertEqual(e.to_dict()["state"], me.AWAY)  # leaving -> away
        e.tick(me.FADE_S, "overworld")
        e.tick(20.0, "overworld")
        back = MercErrand.from_dict(e.to_dict(), _FakeMerc())
        assert back is not None
        self.assertEqual(back.state, me.AWAY)
        self.assertAlmostEqual(back.remaining_s, e.remaining_s, places=1)
        self.assertEqual((back.fee, back.quest_count), (75, 2))
        e.tick(e.total_s, "overworld")  # returning -> saved as waiting
        self.assertEqual(e.to_dict()["state"], me.WAITING)
        self.assertIsNone(MercErrand.from_dict({"state": "away"}, None))
        self.assertIsNone(MercErrand.from_dict("junk", _FakeMerc()))

    def test_profile_persists_errand_only_with_a_mercenary(self) -> None:
        prof = PlayerProfile()
        prof.mercenary_data = {"species_id": "merc_barbarian"}
        prof.merc_errand = {"state": "away", "total_s": 90.0, "remaining_s": 40.0, "fee": 60, "quest_count": 2}
        loaded = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(loaded.merc_errand, prof.merc_errand)
        data = prof.to_dict()
        data["mercenary_data"] = None
        self.assertIsNone(PlayerProfile.from_dict(data).merc_errand)

    def test_auction_claim_summary_and_fee(self) -> None:
        self.assertEqual(auction_claim_summary([]), (0, 0, 0))
        self.assertEqual(auction_errand_fee([]), 0)
        claims = [
            {"kind": "copper", "amount": 500, "label": "Sold: Sword"},
            {"kind": "item", "item": {"item_id": "longsword", "name": "Longsword", "stackable": False, "quantity": 1}},
            {"kind": "item", "item": {"item_id": "herb_mint", "name": "Mint", "stackable": True, "quantity": 120}},
        ]
        copper, items, slots = auction_claim_summary(claims)
        self.assertEqual((copper, items, slots), (500, 2, 3))
        self.assertEqual(auction_errand_fee(claims), 50 + 40)
        # Small copper-only claim hits minimum fee floor
        self.assertEqual(auction_errand_fee([{"kind": "copper", "amount": 50}]), me.MIN_FEE_AUCTION)

    def test_package_errand_fee_discounts_multi_task_trips(self) -> None:
        self.assertEqual(package_errand_fee([100]), 100)
        self.assertEqual(package_errand_fee([100, 50]), 120)
        self.assertLess(package_errand_fee([100, 50]), 150)

    def test_merc_free_bag_slots_ignores_equipped_paper_doll_gear(self) -> None:
        from types import SimpleNamespace
        from assets.items import make_inventory_item
        from core.inventory import Inventory

        inv = Inventory()
        inv.set_paper_doll(True)
        merc = SimpleNamespace(inventory=inv)
        cap = inv.visible_capacity
        self.assertEqual(merc_free_bag_slots(merc), cap)
        slot = inv.add_item(make_inventory_item("longsword"))
        self.assertEqual(merc_free_bag_slots(merc), cap - 1)
        inv.equip_slot(slot)
        self.assertEqual(merc_free_bag_slots(merc), cap)

    def test_errand_kinds_roundtrip_and_return_text(self) -> None:
        for kind in ("quests", "auction", "rent", "all"):
            e = MercErrand.start(
                _FakeMerc(),
                quest_count=2,
                fee=80,
                kind=kind,
                tasks=("quests", "auction") if kind == "all" else (kind,),
                rent_copper=250 if kind == "rent" else 0,
            )
            loaded = MercErrand.from_dict(e.to_dict(), _FakeMerc())
            assert loaded is not None
            self.assertEqual(loaded.kind, kind)
            self.assertEqual(loaded.tasks, e.tasks)
            self.assertEqual(loaded.rent_copper, e.rent_copper)
            self.assertTrue(len(loaded.return_task_text()) > 0)


class TestMercWages(unittest.TestCase):
    def test_wage_scales_with_level(self) -> None:
        from core import merc_wages

        self.assertEqual(merc_wages.weekly_wage(2500), 250)
        self.assertEqual(merc_wages.weekly_wage(2500, 10), 375)

    def test_settle_charges_once_per_week(self) -> None:
        from core import merc_wages
        from core.currency import Currency

        purse = Currency(600)
        week = merc_wages.WAGE_PERIOD_HOURS
        self.assertEqual(merc_wages.settle(None, 250, purse), ("not_due", week))
        self.assertEqual(merc_wages.settle(1.0, 250, purse), ("not_due", 1.0))
        self.assertEqual(merc_wages.settle(0.0, 250, purse), ("paid", week))
        self.assertEqual(merc_wages.settle(merc_wages.tick(week, week * 5), 250, purse), ("paid", week))
        self.assertEqual(merc_wages.settle(0.0, 250, purse), ("unpaid", 0.0))
        self.assertEqual(purse.total_copper, 100)

    def test_departure_fades_out_once(self) -> None:
        errand = MercErrand.depart(object())
        self.assertTrue(errand.departing)
        self.assertEqual(errand.tick(2.0, "overworld"), "gone")

    def test_countdown_survives_save_and_reload(self) -> None:
        import json
        from core import merc_wages
        from core.currency import Currency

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
