"""The hosted Live Realm (`tools/live_realm/run_realm.py`): saves written before a good existed must still load."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from core.history import PRICE_GROUPS
from tools.live_realm.run_realm import Realm

REALM_PAGE = Path(__file__).resolve().parents[1] / "wiki" / "realm.html"


class TestLiveRealm(unittest.TestCase):
    def test_save_older_than_a_price_group_still_advances(self) -> None:
        realm = Realm()
        realm.advance(6)
        saved = json.loads(json.dumps(realm.to_dict()))
        del saved["history"]["prices"]["wood"]
        saved["history"]["prices"]["retired_good"] = [1.0]
        ore = list(saved["history"]["prices"]["ore"])

        loaded = Realm()
        loaded.load_dict(saved)
        self.assertEqual(loaded.history.price_series["wood"], [])
        self.assertEqual(loaded.history.price_series["ore"], ore)
        loaded.advance(6)
        self.assertEqual(list(loaded.history.price_series), list(PRICE_GROUPS))
        self.assertTrue(loaded.history.price_series["wood"])
        self.assertGreater(len(loaded.history.price_series["ore"]), len(ore))

    def test_page_has_a_colour_for_every_price_group(self) -> None:
        block = re.search(r"const COLOURS = \{(.*?)\}", REALM_PAGE.read_text(encoding="utf-8"), re.S)
        assert block is not None
        self.assertEqual(set(re.findall(r"(\w+):", block.group(1))), set(PRICE_GROUPS))


if __name__ == "__main__":
    unittest.main()
