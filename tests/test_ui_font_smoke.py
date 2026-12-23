"""Offscreen check that every `Text` shares one UI font and that new labels keep its glyph atlas.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest tests/test_ui_font_smoke.py
"""
from __future__ import annotations

import unittest


class TestUiFontSmoke(unittest.TestCase):
    def test_new_labels_share_one_font_and_keep_its_atlas(self) -> None:
        from tests.test_smoke import get_shared_offscreen_game

        get_shared_offscreen_game()
        from ursina import Text, destroy

        from ui.theme import UI_FONT_PPU, ThemedText

        labels = [ThemedText(text="Atlas 0123", use_tags=False)]
        font = labels[0].font
        page = font.getPage(0)  # holding the reference keeps the address from being reused
        labels.append(ThemedText(text="Atlas 0123", use_tags=False))
        labels.append(Text(text="Atlas 0123", use_tags=False))
        try:
            for label in labels:
                self.assertEqual(label.font.this, font.this)
            self.assertEqual(font.getPixelsPerUnit(), UI_FONT_PPU)
            self.assertEqual(font.getPage(0).this, page.this)
        finally:
            for label in labels:
                destroy(label)


if __name__ == "__main__":
    unittest.main()
