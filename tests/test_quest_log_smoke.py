"""Offscreen smoke test: long quest text is marked as cut on the card and readable in the expanded view.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_quest_log_smoke.py
"""
from __future__ import annotations

import unittest


class TestQuestLogDetailSmoke(unittest.TestCase):
    def test_click_card_opens_full_text_and_back_returns(self) -> None:
        from core.quests import Quest, QuestLog, QuestObjective
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        page = game.inventory_ui.quest_page

        words = "a very long description that cannot possibly fit on a single line of the small quest card"
        log = QuestLog()
        quest = Quest(
            quest_id="q_long", template_id="tpl_long", title="An Exceedingly Long Quest Title For One Card",
            description=words, giver="Tester", objectives=[QuestObjective(text=words, target=1, kind="custom")],
        )
        self.assertTrue(log.accept(quest))
        page.refresh(log)
        self.assertTrue(page._rows[0]["desc"].text.endswith("..."))

        bg = page._rows[0]["bg"]
        self.assertTrue(page.handle_input("left mouse down", bg.x, bg.y))
        self.assertEqual(page.detail_quest_id, "q_long")
        self.assertIn(words, " ".join(page._detail_body.text.split()))
        self.assertFalse(page._rows[0]["root"].enabled)

        self.assertTrue(page.handle_input("left mouse down", page._BACK_X, page._BACK_Y))
        self.assertIsNone(page.detail_quest_id)
        self.assertTrue(page._rows[0]["root"].enabled)

        # Clicking anywhere on the expanded card does the same as Back.
        self.assertTrue(page.handle_input("left mouse down", bg.x, bg.y))
        card = page._detail_bg
        self.assertTrue(page.handle_input("left mouse down", card.x, card.y))
        self.assertIsNone(page.detail_quest_id)

        page.refresh(game.quest_log)  # leave the shared game as it was


if __name__ == "__main__":
    unittest.main()
