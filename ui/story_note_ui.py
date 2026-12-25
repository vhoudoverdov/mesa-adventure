"""Small window for story quest text: an offer, a turn-in, or a note (see `core/story_quests.py`).

The window never touches quests or inventory; it only reports which button was pressed.
Keys: Y / Enter primary, N secondary, Escape close.
"""
from __future__ import annotations

from typing import Callable

from ursina import Entity, Text, camera, color, mouse

from ui.inventory_ui import MODAL_LAYER_DELTA, _ui_layer, raise_ui_layers
from ui.theme import wrap_to_width

_PRIMARY_LABELS = {"accept": "Accept  [Y]", "turn_in": "Turn In  [Y]", "trade": "Hand Over  [Y]",
                   "step": "Nod  [Y]", "sail": "Set Sail  [Y]"}


class StoryNoteUI:
    _PANEL_W: float = 0.64
    _PANEL_H: float = 0.34

    def __init__(self) -> None:
        self.is_open: bool = False
        self._on_primary: Callable[[], None] | None = None
        self._on_secondary: Callable[[], None] | None = None
        self._built: bool = False
        self._buttons: dict[str, tuple[float, Entity, Text]] = {}
        self.root = Entity(parent=camera.ui, position=(0.0, 0.04), enabled=False)

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        for layer, scale, rgba in (
            (80, (2.8, 2.0), (8, 10, 16, 120)),
            (81, (self._PANEL_W + 0.014, self._PANEL_H + 0.014), (168, 132, 76, 242)),
            (82, (self._PANEL_W, self._PANEL_H), (32, 26, 22, 250)),
        ):
            _ui_layer(Entity(parent=self.root, model="quad", scale=scale, color=color.rgba32(*rgba)), layer)
        self._title = self._text("", (0.0, self._PANEL_H * 0.5 - 0.034), 0.90, (252, 220, 128), origin=(0, 0))
        self._body = self._text("", (-self._PANEL_W * 0.5 + 0.034, 0.088), 0.70, (240, 230, 204), origin=(-0.5, 0.5))
        # Bottom-anchored above the buttons, so it sits in the same place however long the flavor text runs.
        self._summary = self._text("", (-self._PANEL_W * 0.5 + 0.034, self._button_y + 0.042), 0.70,
                                   (252, 220, 128), origin=(-0.5, -0.5))
        for name, cx, base in (("primary", -0.11, (38, 96, 58)), ("secondary", 0.11, (86, 66, 48))):
            bg = _ui_layer(Entity(parent=self.root, model="quad", position=(cx, self._button_y),
                                  scale=(0.19, 0.044), color=color.rgba32(*base, 250)), 84)
            self._buttons[name] = (cx, bg, self._text("", (cx, self._button_y), 0.68, (248, 244, 232), origin=(0, 0)))
        raise_ui_layers(self.root, MODAL_LAYER_DELTA)

    @property
    def _button_y(self) -> float:
        return -self._PANEL_H * 0.5 + 0.040

    def _text(self, text: str, position, scale: float, rgb, *, origin) -> Text:
        return _ui_layer(Text(parent=self.root, text=text, position=position, origin=origin, scale=scale,
                              color=color.rgb32(*rgb), use_tags=False), 86)

    def open(
        self,
        title: str,
        body: str,
        *,
        action: str = "",
        summary: str = "",
        on_primary: Callable[[], None] | None = None,
        secondary_label: str = "",
        on_secondary: Callable[[], None] | None = None,
    ) -> None:
        self._ensure_built()
        self._on_primary = on_primary
        self._on_secondary = on_secondary
        self._title.text = title
        self._body.text = wrap_to_width(self._body, body, self._PANEL_W - 0.068)
        self._summary.text = wrap_to_width(self._summary, f"Goal: {summary}", self._PANEL_W - 0.068) if summary else ""
        self._buttons["primary"][2].text = _PRIMARY_LABELS.get(action, "Close  [Y]")
        cx, bg, label = self._buttons["secondary"]
        bg.enabled = label.enabled = bool(secondary_label)
        label.text = f"{secondary_label}  [N]" if secondary_label else ""
        self.is_open = True
        self.root.enabled = True

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self._on_primary = self._on_secondary = None

    def _press(self, name: str) -> None:
        cb = self._on_primary if name == "primary" else self._on_secondary
        self.close()
        if cb is not None:
            cb()

    def _button_at(self, mx: float, my: float) -> str | None:
        lx, ly = mx - float(self.root.x), my - float(self.root.y)
        for name, (cx, bg, _label) in self._buttons.items():
            if bg.enabled and abs(lx - cx) <= 0.095 and abs(ly - self._button_y) <= 0.022:
                return name
        return None

    def update(self) -> None:
        if not self.is_open:
            return
        hovered = self._button_at(float(mouse.x), float(mouse.y))
        for name, (_cx, bg, _label) in self._buttons.items():
            bg.alpha = 1.0 if name == hovered else 0.82

    def handle_input(self, key: str) -> bool:
        """Consume all input while open."""
        if not self.is_open:
            return False
        if key in ("left mouse down", "double click"):
            hit = self._button_at(float(mouse.x), float(mouse.y))
            if hit:
                self._press(hit)
        elif key in ("y", "enter", "return"):
            self._press("primary")
        elif key == "n" and self._buttons["secondary"][1].enabled:
            self._press("secondary")
        elif key == "escape":
            self.close()
        return True
