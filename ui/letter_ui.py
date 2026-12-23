"""Reading view for readable story items: a sheet of parchment with the writing on it.

Read-only: it never touches quests or inventory. Keys: Enter / Escape / right-click close.
"""
from __future__ import annotations

import textwrap

from ursina import Entity, Text, camera, color, mouse

from ui.inventory_ui import MODAL_LAYER_DELTA, _ui_layer, raise_ui_layers


def wrap_page(page: str, width: int) -> str:
    """Wrap each line of `page` on its own, so blank lines between paragraphs survive."""
    return "\n".join(textwrap.fill(line, width) for line in page.split("\n"))


class LetterUI:
    _PANEL_W: float = 0.62
    _PANEL_H: float = 0.62
    _WRAP: int = 52
    _BUTTON_Y: float = -_PANEL_H * 0.5 + 0.044

    def __init__(self) -> None:
        self.is_open: bool = False
        self._built: bool = False
        self.root = Entity(parent=camera.ui, position=(0.0, 0.02), enabled=False)

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        for layer, scale, rgba in (
            (80, (2.8, 2.0), (8, 10, 16, 150)),
            (81, (self._PANEL_W + 0.016, self._PANEL_H + 0.016), (132, 98, 58, 255)),
            (82, (self._PANEL_W, self._PANEL_H), (226, 208, 164, 255)),
        ):
            _ui_layer(Entity(parent=self.root, model="quad", scale=scale, color=color.rgba32(*rgba)), layer)
        self._title = self._text((0.0, self._PANEL_H * 0.5 - 0.046), 1.05, (74, 46, 24), origin=(0, 0))
        _ui_layer(Entity(parent=self.root, model="quad", position=(0.0, self._PANEL_H * 0.5 - 0.078),
                         scale=(self._PANEL_W - 0.09, 0.003), color=color.rgba32(132, 98, 58, 200)), 84)
        self._body = self._text((-self._PANEL_W * 0.5 + 0.046, self._PANEL_H * 0.5 - 0.106), 0.82,
                                (48, 34, 22), origin=(-0.5, 0.5))
        self._close_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(0.0, self._BUTTON_Y),
                                          scale=(0.19, 0.046), color=color.rgba32(96, 66, 40, 255)), 84)
        self._text((0.0, self._BUTTON_Y), 0.72, (248, 240, 220), origin=(0, 0)).text = "Close  [Esc]"
        raise_ui_layers(self.root, MODAL_LAYER_DELTA)

    def _text(self, position, scale: float, rgb, *, origin) -> Text:
        return _ui_layer(Text(parent=self.root, text="", position=position, origin=origin, scale=scale,
                              color=color.rgb32(*rgb), use_tags=False), 86)

    def open(self, title: str, page: str) -> None:
        self._ensure_built()
        self._title.text = title
        self._body.text = wrap_page(page, self._WRAP)
        self.is_open = True
        self.root.enabled = True

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False

    def _close_hovered(self) -> bool:
        lx, ly = float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y)
        return abs(lx) <= 0.095 and abs(ly - self._BUTTON_Y) <= 0.023

    def update(self) -> None:
        if self.is_open:
            self._close_bg.alpha = 1.0 if self._close_hovered() else 0.82

    def handle_input(self, key: str) -> bool:
        """Consume all input while open."""
        if not self.is_open:
            return False
        if key in ("escape", "enter", "return", "right mouse down") or (
            key in ("left mouse down", "double click") and self._close_hovered()
        ):
            self.close()
        return True
