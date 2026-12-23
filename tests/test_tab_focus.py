"""Headless tests for the [Tab] window-focus rule (`ui/tab_focus.py`)."""
from __future__ import annotations

import unittest

from ui.tab_focus import TabFocus


class _Window:
    def __init__(self, focus: TabFocus, name: str, *, exclusive: bool = False) -> None:
        self.open = False
        self.hover = False
        self.cycles = 0
        focus.register(
            name,
            is_available=lambda: self.open,
            is_pointer_over=lambda: self.hover,
            cycle=self._cycle,
            exclusive=exclusive,
        )

    def _cycle(self) -> None:
        self.cycles += 1

    def click(self, focus: TabFocus) -> None:
        self.hover = True
        focus.note_interaction()
        self.hover = False


class TestTabFocus(unittest.TestCase):
    def setUp(self) -> None:
        self.focus = TabFocus()
        self.player = _Window(self.focus, "player")
        self.merc = _Window(self.focus, "merc")
        self.book = _Window(self.focus, "book", exclusive=True)

    def test_nothing_open_does_nothing(self) -> None:
        self.assertFalse(self.focus.cycle())

    def test_player_is_the_default_and_a_lone_window_needs_no_click(self) -> None:
        self.merc.open = True
        self.assertEqual(self.focus.target(), "merc")
        self.player.open = True
        self.assertEqual(self.focus.target(), "player")

    def test_last_interaction_wins(self) -> None:
        self.player.open = self.merc.open = True
        self.merc.click(self.focus)
        self.assertTrue(self.focus.cycle())
        self.assertEqual((self.player.cycles, self.merc.cycles), (0, 1))
        self.focus.note_interaction()  # a click on neither window keeps the focus
        self.assertEqual(self.focus.target(), "merc")
        self.player.click(self.focus)
        self.assertEqual(self.focus.target(), "player")

    def test_closing_the_focused_window_restores_the_default(self) -> None:
        self.player.open = self.merc.open = True
        self.merc.click(self.focus)
        self.merc.open = False
        self.focus.sync()
        self.merc.open = True
        self.assertEqual(self.focus.target(), "player")

    def test_exclusive_window_takes_tab(self) -> None:
        self.player.open = self.merc.open = True
        self.merc.click(self.focus)
        self.book.open = True
        self.assertEqual(self.focus.target(), "book")
        self.book.open = False
        self.assertEqual(self.focus.target(), "merc")


if __name__ == "__main__":
    unittest.main()
