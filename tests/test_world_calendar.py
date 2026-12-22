"""The saved world calendar and retention of major Chronicle entries (headless)."""
from __future__ import annotations

import json
import unittest

from assets.professions.core import PlayerProfile
from core.history import MAX_HISTORY_ENTRIES, WorldHistory


class TestSavedCalendar(unittest.TestCase):
    def test_date_carries_over_but_the_chronicle_does_not(self) -> None:
        history = WorldHistory()
        history.advance_hours(24.0 * 180 + 3.0)
        history.record("A thing happened.", "inn")
        profile = PlayerProfile()
        profile.world_history = history.to_dict()
        saved = PlayerProfile.from_dict(json.loads(json.dumps(profile.to_dict()))).world_history
        restored = WorldHistory()
        self.assertTrue(restored.load_dict(saved))
        self.assertEqual(restored.calendar, history.calendar)
        self.assertEqual((restored.calendar.year, restored.calendar.season), (1, "winter"))
        self.assertEqual(set(saved), {"calendar"})
        self.assertNotIn("A thing happened.", [e.text for e in restored.entries])
        self.assertEqual([e.day for e in restored.entries], [history.calendar.day])

    def test_old_and_malformed_saves_keep_the_fresh_date(self) -> None:
        profile = PlayerProfile.from_dict({"version": 1})
        for data in (profile.world_history, None, {"calendar": [1, 2]}, {"calendar": ["x", 0, 0]}):
            history = WorldHistory()
            self.assertFalse(history.load_dict(data))
            self.assertEqual(history.calendar.day, 0)


class TestMajorEntries(unittest.TestCase):
    def test_major_entries_outlast_routine_lines(self) -> None:
        history = WorldHistory()
        history.record("The boss fell.", importance=5)
        for i in range(MAX_HISTORY_ENTRIES + 50):
            history.advance_hours(0.1)
            history.record(f"Routine {i}.", "travel")
        self.assertIn("The boss fell.", [e.text for e in history.filtered("all")])


if __name__ == "__main__":
    unittest.main()
