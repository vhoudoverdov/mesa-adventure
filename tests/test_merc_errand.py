"""Headless tests for the mercenary quest turn-in errand (`core/merc_errand.py`)."""
from __future__ import annotations

import unittest

from assets.professions.core import PlayerProfile
from core import merc_errand as me
from core.merc_errand import MercErrand, errand_duration, errand_fee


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


if __name__ == "__main__":
    unittest.main()
