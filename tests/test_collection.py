"""Guard: `unittest discover` must collect each test once (the aggregator modules must not re-add others)."""
from __future__ import annotations

import collections
import unittest
from pathlib import Path


def _ids(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _ids(item)
        else:
            yield item.id()


class TestCollection(unittest.TestCase):
    def test_discover_collects_every_test_once(self) -> None:
        tests_dir = Path(__file__).resolve().parent
        found = unittest.TestLoader().discover(str(tests_dir), top_level_dir=str(tests_dir.parent))
        twice = [i for i, n in collections.Counter(_ids(found)).items() if n > 1]
        self.assertEqual(twice, [])


if __name__ == "__main__":
    unittest.main()
