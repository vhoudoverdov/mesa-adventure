"""The throne room window: what the forts are building at Crownwatch Castle, the envoys' petitions, and its defence.

Pure view over `core.crown_view.court_view`. Every button only calls `on_action(kind, arg)`; the caller applies it and
sends a fresh view through `refresh`. Actions: ("build", wing), ("grant", site), ("buy", site), ("admit", "site|unit"),
("relief", site), ("command", ""), and for the invasion ("gift", ""), ("fortify", ""), ("land", ""), ("march", ""), ("muster", site),
("recall", index). Away from the castle `open(view, tab, only=title)` shows that one tab under its own title. Esc / F closes, Tab cycles tabs, the wheel pages long lists.
"""
from __future__ import annotations

from typing import Any, Callable

from ursina import Entity, Text, camera, color, mouse

from core.crown_view import TABS
from core.currency import format_copper
from ui.fort_command_ui import _Button, fit_line
from ui.padlock_widget import CloseToggleButton
from ui.theme import ui_layer as _ui_layer

RGB = tuple[int, int, int]
_FRAME: RGB = (36, 44, 76)
_FACE: RGB = (238, 224, 192)
_HEADER: RGB = (62, 34, 24)
_ROW: RGB = (226, 210, 174)
_ROW_ALT: RGB = (216, 198, 160)
_INK: RGB = (44, 30, 20)
_INK_SOFT: RGB = (96, 70, 44)
_RED: RGB = (140, 50, 40)
_TAB_ON: RGB = (52, 66, 128)
_TAB_OFF: RGB = (110, 118, 150)
_TAB_IDS: tuple[str, ...] = tuple(t for t, _l in TABS)

_ROWS = 9
_ROW_H = 0.052
_ROW_Y0 = 0.192
_LOG = 4


class CastleCourtUI:
    """See the module docstring."""

    _PANEL_W = 1.24
    _PANEL_H = 0.86

    def __init__(self, on_action: Callable[[str, str], None]) -> None:
        self._on_action = on_action
        self.is_open = False
        self.tab = _TAB_IDS[0]
        self._page = 0
        self._view: dict[str, Any] = {}
        self.only = ""                        # title when a single tab is shown away from the castle
        self.root = Entity(parent=camera.ui, enabled=False)
        self._backdrop = Entity(parent=camera.ui, enabled=False)
        self._built = False

    def _text(self, x: float, y: float, s: float, rgb: RGB = _INK, origin=(-0.5, 0), txt: str = "") -> Text:
        return _ui_layer(Text(parent=self.root, text=txt, origin=origin, position=(x, y, -0.25), scale=s,
                              color=color.rgb32(*rgb), use_tags=False), 142)

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        w, h = self._PANEL_W, self._PANEL_H
        _ui_layer(Entity(parent=self._backdrop, model="quad", collider="box", position=(0, 0, -0.18), scale=(2.4, 1.2),
                         color=color.rgba32(8, 8, 12, 165)), 130)
        for pos, scale, rgb, order in (
            ((0, 0, -0.20), (w, h), _FRAME, 132),
            ((0, -0.012, -0.21), (w - 0.04, h - 0.064), _FACE, 133),
            ((0, h / 2 - 0.032, -0.22), (w - 0.04, 0.046), _HEADER, 134),
        ):
            _ui_layer(Entity(parent=self.root, model="quad", position=pos, scale=scale, color=color.rgba32(*rgb, 252)), order)
        self._title = self._text(0.0, h / 2 - 0.032, 0.86, (246, 206, 108), (0, 0), "THE COURT OF CROWNWATCH")
        self._close_btn = CloseToggleButton(parent=self.root, position=(w / 2 - 0.040, h / 2 - 0.032, -0.27), on_click=self.close,
                                            size=0.028, base_order=150)
        x0 = -w / 2 + 0.045
        self._tab_btns: dict[str, _Button] = {}
        for i, (tid, label) in enumerate(TABS):
            self._tab_btns[tid] = _Button(self.root, x0 + 0.080 + i * 0.170, 0.325, 0.160, 0.042, label,
                                          (lambda t=tid: self.set_tab(t)), _TAB_OFF, text_scale=0.64)
        self._purse = self._text(w / 2 - 0.045, 0.325, 0.62, (110, 76, 40), (0.5, 0))
        self._blurb = self._text(x0, 0.262, 0.60, _INK_SOFT)
        self._rows: list[dict[str, Any]] = []
        for i in range(_ROWS):
            y = _ROW_Y0 - i * _ROW_H
            row: dict[str, Any] = {"bg": _ui_layer(Entity(
                parent=self.root, model="quad", position=(0, y, -0.22), scale=(w - 0.07, _ROW_H - 0.005),
                color=color.rgba32(*(_ROW_ALT if i % 2 else _ROW), 235)), 136)}
            row["name"] = self._text(x0, y + 0.010, 0.64)
            row["detail"] = self._text(x0, y - 0.013, 0.52, _INK_SOFT)
            btn = row["btn"] = _Button(self.root, w / 2 - 0.115, y, 0.140, 0.036, "", lambda: None, (46, 98, 150), text_scale=0.60)
            btn.action = None
            btn._cb = lambda b=btn: self._fire(b)
            self._rows.append(row)
        self._msg = self._text(0.0, -0.268, 0.62, _RED, (0, 0))
        self._log = [self._text(x0, -0.300 - i * 0.023, 0.50, _INK_SOFT) for i in range(_LOG)]
        self._foot = self._text(0.0, -0.402, 0.54, (110, 90, 60), (0, 0))

    # --- lifecycle ------------------------------------------------------------------------------------------
    def open(self, view: dict[str, Any], tab: str = "", only: str = "") -> None:
        self._ensure_built()
        self.only = only
        self._title.text = only or "THE COURT OF CROWNWATCH"
        self.is_open = self.root.enabled = self._backdrop.enabled = True
        self._msg.text = ""
        self._view = view
        self.set_tab(tab or str(view.get("tab", "")))

    def close(self) -> None:
        self.is_open = self.root.enabled = self._backdrop.enabled = False

    def set_tab(self, tab: str) -> None:
        self.tab = tab if tab in _TAB_IDS else _TAB_IDS[0]
        self._page = 0
        self.refresh(self._view)

    def set_message(self, text: str) -> None:
        self._ensure_built()
        self._msg.text = fit_line(self._msg, text, self._PANEL_W - 0.09)

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
        elif key == "tab" and not self.only:
            self.set_tab(_TAB_IDS[(_TAB_IDS.index(self.tab) + 1) % len(_TAB_IDS)])
        elif key in ("scroll up", "page up", "scroll down", "page down"):
            self._page += 1 if "down" in key else -1
            self.refresh(self._view)
        else:
            return False
        return True

    def is_pointer_over(self) -> bool:
        return self.is_open and abs(float(mouse.x)) <= self._PANEL_W / 2 and abs(float(mouse.y)) <= self._PANEL_H / 2

    def _fire(self, b: _Button) -> None:
        if b.action is not None:
            self._on_action(*b.action)

    # --- draw -----------------------------------------------------------------------------------------------
    def refresh(self, view: dict[str, Any]) -> None:
        self._ensure_built()
        self._view = view
        tab = view["tabs"][self.tab]
        rows = tab["rows"]
        pages = max(1, (len(rows) + _ROWS - 1) // _ROWS)
        self._page = max(0, min(pages - 1, self._page))
        self._purse.text = f"Purse: {format_copper(int(view.get('purse', 0)))}"
        for tid, b in self._tab_btns.items():
            b.rgb = _TAB_ON if tid == self.tab else _TAB_OFF
            b.show(not self.only)
            b.set_active(True)
        self._blurb.text = fit_line(self._blurb, tab["blurb"], self._PANEL_W - 0.09)
        shown = rows[self._page * _ROWS:(self._page + 1) * _ROWS]
        for i, r in enumerate(self._rows):
            on = i < len(shown)
            r["bg"].enabled = on
            name, detail, buttons = shown[i] if on else ("", "", ())
            room = self._PANEL_W - (0.26 if buttons else 0.09)
            r["name"].text = fit_line(r["name"], name, room) if name else ""
            r["detail"].text = fit_line(r["detail"], detail, room) if detail else ""
            r["btn"].show(bool(buttons))
            r["btn"].action = None
            if buttons:
                label, kind, arg, active = buttons[0]
                r["btn"].label(label)
                r["btn"].action = (kind, arg)
                r["btn"].set_active(active)
        log = list(view.get("log") or [])[-_LOG:]
        for i, t in enumerate(self._log):
            t.text = fit_line(t, log[i], self._PANEL_W - 0.09) if i < len(log) else ""
        self._foot.text = ("" if self.only else "[Tab] Next tab    ") + "[Esc] Close" + (f"    Wheel: page {self._page + 1} of {pages}" if pages > 1 else "")
