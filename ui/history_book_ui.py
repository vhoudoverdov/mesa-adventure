"""Scrollable Chronicle of World History book modal opened inside Crownwatch Library."""
from __future__ import annotations

import textwrap

from ursina import Entity, Text, camera, color

from core.history import HISTORY_CATEGORIES, WorldHistory


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class HistoryBookUI:
    """Parchment-styled scrollable World History book overlay with category filters."""

    _VISIBLE_LINES: int = 18
    _WRAP_CHARS: int = 76

    def __init__(self, on_close=None) -> None:
        self._on_close = on_close
        self.is_open: bool = False
        self._history: WorldHistory | None = None
        self._category: str = "all"
        self._scroll_offset: int = 0
        self._wrapped_lines: list[tuple[str, tuple[int, int, int]]] = []

        self.root = Entity(parent=camera.ui, enabled=False)

        # Dimmed backdrop (blocks clicks behind modal)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, 0.0, -0.18),
                scale=(2.2, 1.2),
                color=color.rgba32(8, 8, 12, 165),
            ),
            130,
        )
        # Leather outer cover & warm parchment inner page
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.20),
                scale=(1.22, 0.84),
                color=color.rgba32(62, 34, 24, 252),
            ),
            132,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.21),
                scale=(1.16, 0.78),
                color=color.rgba32(238, 224, 192, 252),
            ),
            134,
        )

        # Book header + live calendar date
        self.title_text = _ui_layer(
            Text(
                parent=self.root,
                text="CHRONICLE OF WORLD HISTORY",
                origin=(0, 0),
                position=(0.0, 0.345, -0.25),
                scale=1.02,
                color=color.rgb32(68, 36, 20),
                use_tags=False,
            ),
            140,
        )
        self.date_text = _ui_layer(
            Text(
                parent=self.root,
                text="Year 0, Day 0 — 17:30  |  Crownwatch Library",
                origin=(0, 0),
                position=(0.0, 0.305, -0.25),
                scale=0.68,
                color=color.rgb32(114, 78, 46),
                use_tags=False,
            ),
            140,
        )

        # Category filter tabs
        self._tab_bgs: dict[str, Entity] = {}
        self._tab_txts: dict[str, Text] = {}
        tab_labels = {
            "all": "All",
            "travel": "Travel",
            "inn": "Inn",
            "gathering": "Gathering",
            "world": "World",
        }
        start_x = -0.38
        for i, cat in enumerate(HISTORY_CATEGORIES):
            tx = start_x + i * 0.165
            bg = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    collider="box",
                    position=(tx, 0.252, -0.24),
                    scale=(0.148, 0.040),
                    color=color.rgba32(186, 162, 122, 235),
                    on_click=(lambda c=cat: self.set_category(c)),
                ),
                138,
            )
            txt = _ui_layer(
                Text(
                    parent=self.root,
                    text=tab_labels[cat],
                    origin=(0, 0),
                    position=(tx, 0.252, -0.26),
                    scale=0.68,
                    color=color.rgb32(48, 30, 18),
                    use_tags=False,
                ),
                142,
            )
            self._tab_bgs[cat] = bg
            self._tab_txts[cat] = txt

        # Close button (top-right of parchment)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.495, 0.340, -0.24),
                scale=(0.115, 0.044),
                color=color.rgba32(132, 46, 42, 244),
                on_click=self.close,
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Close",
                origin=(0, 0),
                position=(0.495, 0.340, -0.26),
                scale=0.68,
                color=color.rgb32(252, 240, 224),
                use_tags=False,
            ),
            142,
        )

        # Subtle parchment ink well behind scrollable lines
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, -0.028, -0.22),
                scale=(1.08, 0.49),
                color=color.rgba32(226, 210, 174, 240),
            ),
            136,
        )

        # Scrollable text lines
        self._line_texts: list[Text] = []
        top_y = 0.192
        line_step = 0.0252
        for i in range(self._VISIBLE_LINES):
            t = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    origin=(-0.5, 0.0),
                    position=(-0.515, top_y - i * line_step, -0.25),
                    scale=0.64,
                    color=color.rgb32(44, 30, 20),
                    use_tags=False,
                ),
                142,
            )
            self._line_texts.append(t)

        # Scroll Up / Down buttons & footer status
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(-0.44, -0.325, -0.24),
                scale=(0.15, 0.044),
                color=color.rgba32(118, 84, 52, 240),
                on_click=(lambda: self.scroll(-4)),
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Scroll Up",
                origin=(0, 0),
                position=(-0.44, -0.325, -0.26),
                scale=0.64,
                color=color.rgb32(250, 240, 220),
                use_tags=False,
            ),
            142,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(-0.27, -0.325, -0.24),
                scale=(0.15, 0.044),
                color=color.rgba32(118, 84, 52, 240),
                on_click=(lambda: self.scroll(4)),
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Scroll Down",
                origin=(0, 0),
                position=(-0.27, -0.325, -0.26),
                scale=0.64,
                color=color.rgb32(250, 240, 220),
                use_tags=False,
            ),
            142,
        )

        self.footer_text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0.5, 0.0),
                position=(0.52, -0.325, -0.25),
                scale=0.62,
                color=color.rgb32(102, 70, 42),
                use_tags=False,
            ),
            140,
        )

    def open(self, history: WorldHistory) -> None:
        self._history = history
        self.is_open = True
        self.root.enabled = True
        self.refresh(scroll_to_bottom=True)

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.root.enabled = False
        if self._on_close is not None:
            self._on_close()

    def set_category(self, category: str) -> None:
        if category in HISTORY_CATEGORIES:
            self._category = category
            self.refresh(scroll_to_bottom=True)

    def scroll(self, delta_lines: int) -> None:
        max_off = max(0, len(self._wrapped_lines) - self._VISIBLE_LINES)
        self._scroll_offset = max(0, min(max_off, self._scroll_offset + int(delta_lines)))
        self._paint_visible()

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        if key in ("scroll up", "up arrow", "w"):
            self.scroll(-3)
            return True
        if key in ("scroll down", "down arrow", "s"):
            self.scroll(3)
            return True
        if key == "page up":
            self.scroll(-self._VISIBLE_LINES)
            return True
        if key == "page down":
            self.scroll(self._VISIBLE_LINES)
            return True
        return False

    def refresh(self, scroll_to_bottom: bool = False) -> None:
        if self._history is None:
            return
        self.date_text.text = f"{self._history.calendar.format_full()}  |  Crownwatch Library"

        for cat, bg in self._tab_bgs.items():
            active = cat == self._category
            bg.color = color.rgba32(94, 54, 32, 248) if active else color.rgba32(198, 176, 138, 232)
            self._tab_txts[cat].color = color.rgb32(252, 236, 198) if active else color.rgb32(58, 38, 24)

        cat_colors = {
            "travel": (38, 78, 122),
            "inn": (128, 56, 32),
            "gathering": (42, 98, 52),
            "world": (68, 44, 28),
        }
        entries = self._history.filtered(self._category)
        wrapped: list[tuple[str, tuple[int, int, int]]] = []
        if not entries:
            wrapped.append(("No chronicle entries recorded in this category yet.", (112, 86, 58)))
        else:
            for e in entries:
                rgb = cat_colors.get(e.category, (52, 36, 24))
                full = e.format_line()
                parts = textwrap.wrap(
                    full,
                    width=self._WRAP_CHARS,
                    subsequent_indent="             ",
                    break_long_words=True,
                    break_on_hyphens=False,
                ) or [full]
                for ln in parts:
                    wrapped.append((ln, rgb))

        self._wrapped_lines = wrapped
        max_off = max(0, len(self._wrapped_lines) - self._VISIBLE_LINES)
        if scroll_to_bottom:
            self._scroll_offset = max_off
        else:
            self._scroll_offset = max(0, min(max_off, self._scroll_offset))
        self._paint_visible()

    def _paint_visible(self) -> None:
        total = len(self._wrapped_lines)
        start = self._scroll_offset
        end = min(total, start + self._VISIBLE_LINES)
        for i in range(self._VISIBLE_LINES):
            idx = start + i
            if idx < total:
                ln, rgb = self._wrapped_lines[idx]
                self._line_texts[i].text = ln
                self._line_texts[i].color = color.rgb32(*rgb)
            else:
                self._line_texts[i].text = ""
        n_entries = len(self._history.filtered(self._category)) if self._history is not None else 0
        self.footer_text.text = f"Lines {start + 1}-{max(start + 1, end)}/{max(1, total)} ({n_entries} events)  |  Wheel / Arrows"
