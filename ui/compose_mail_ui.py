"""Compose Mail modal (`ui/compose_mail_ui.py`) for sending letters to any valid explorer handle.

Parchment-and-ink modal opened from any physical mailbox (`[F] -> Send a Letter`).
- Two text fields: `To` (explorer handle, validated live against the 300 virtual explorers + named wanderers)
  and `Message` (optional short note).
- `Tab` switches between fields, `Backspace` edits, `Enter` advances/sends, `Esc` cancels.
"""
from __future__ import annotations

from typing import Any, Callable

from ursina import Entity, Text, camera, color, held_keys

from core.mailbox import POSTAGE_COPPER, find_explorer_recipient
from ui.fort_command_ui import _Button
from ui.padlock_widget import CloseToggleButton
from ui.theme import ui_layer as _ui_layer

RGB = tuple[int, int, int]

_FRAME: RGB = (46, 54, 78)
_FACE: RGB = (238, 226, 198)
_HEADER: RGB = (52, 64, 96)
_FIELD_ON: RGB = (252, 246, 232)
_FIELD_OFF: RGB = (224, 212, 186)
_INK: RGB = (42, 32, 22)
_INK_SOFT: RGB = (98, 76, 52)
_GREEN: RGB = (36, 108, 52)
_RED: RGB = (152, 48, 42)
_SEND_RGB: RGB = (46, 114, 68)
_CANCEL_RGB: RGB = (118, 78, 56)

_PRINTABLE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-.,!?':;()")
_SHIFT_MAP = {
    "1": "!", "9": "(", "0": ")", "-": "_", ";": ":", "'": '"', ",": ",", ".": ".", "/": "?",
}


class ComposeMailUI:
    """Modal for composing and posting a letter to an explorer handle."""

    _PANEL_W = 0.78
    _PANEL_H = 0.56

    def __init__(
        self,
        on_send: Callable[[str, str], tuple[bool, str]],
        virtual_explorers_provider: Callable[[], Any] | None = None,
    ) -> None:
        self._on_send = on_send
        self._ve_provider = virtual_explorers_provider or (lambda: None)
        self.is_open: bool = False
        self._built: bool = False
        self._focus: str = "to"  # "to" | "msg"
        self.to_text: str = ""
        self.msg_text: str = ""
        self._status: str = ""
        self._status_rgb: RGB = _INK_SOFT
        self.root = Entity(parent=camera.ui, enabled=False)
        self._backdrop = Entity(parent=camera.ui, enabled=False)

    def _text(self, x: float, y: float, s: float = 0.62, rgb: RGB = _INK, origin=(-0.5, 0), txt: str = "", order: int = 162) -> Text:
        return _ui_layer(
            Text(parent=self.root, text=txt, origin=origin, position=(x, y, -0.30), scale=s, color=color.rgb32(*rgb), use_tags=False),
            order,
        )

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        _ui_layer(Entity(parent=self._backdrop, model="quad", collider="box", position=(0, 0, -0.24),
                         scale=(2.4, 1.2), color=color.rgba32(8, 10, 14, 170)), 150)
        hw, hh = self._PANEL_W * 0.5, self._PANEL_H * 0.5
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0, -0.26), scale=(self._PANEL_W, self._PANEL_H),
                         color=color.rgba32(*_FRAME, 252)), 152)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.012, -0.27),
                         scale=(self._PANEL_W - 0.036, self._PANEL_H - 0.060), color=color.rgba32(*_FACE, 252)), 153)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, hh - 0.030, -0.28),
                         scale=(self._PANEL_W - 0.036, 0.044), color=color.rgba32(*_HEADER, 252)), 154)
        self._text(0.0, hh - 0.030, 0.78, (246, 220, 134), (0, 0), "COMPOSE REALM LETTER")
        self._close_btn = CloseToggleButton(parent=self.root, position=(hw - 0.038, hh - 0.030, -0.32),
                                            on_click=self.close, size=0.026, base_order=170)

        self._text(-0.34, 0.170, 0.58, _INK, (-0.5, 0), "To (Explorer Handle):")
        self._to_bg = _ui_layer(
            Entity(parent=self.root, model="quad", collider="box", position=(0.0, 0.122, -0.28), scale=(0.68, 0.052),
                   color=color.rgba32(*_FIELD_ON, 255), on_click=lambda: self._set_focus("to")),
            156,
        )
        self._to_txt = self._text(-0.325, 0.122, 0.62, _INK)
        self._match_txt = self._text(-0.34, 0.078, 0.52, _INK_SOFT)

        self._text(-0.34, 0.028, 0.58, _INK, (-0.5, 0), "Short Note (optional):")
        self._msg_bg = _ui_layer(
            Entity(parent=self.root, model="quad", collider="box", position=(0.0, -0.042, -0.28), scale=(0.68, 0.095),
                   color=color.rgba32(*_FIELD_OFF, 255), on_click=lambda: self._set_focus("msg")),
            156,
        )
        self._msg_txt = self._text(-0.325, -0.015, 0.56, _INK, (-0.5, 0.5))

        self._status_txt = self._text(0.0, -0.125, 0.54, _INK_SOFT, (0, 0))
        self._btn_send = _Button(
            self.root, -0.13, -0.195, 0.24, 0.046, f"Send ({POSTAGE_COPPER}c)", self._submit, _SEND_RGB, order=160, text_scale=0.60
        )
        self._btn_cancel = _Button(
            self.root, 0.15, -0.195, 0.20, 0.046, "Cancel [Esc]", self.close, _CANCEL_RGB, order=160, text_scale=0.58
        )
        self._text(0.0, -0.246, 0.48, _INK_SOFT, (0, 0), "[Tab] Switch field   |   [Enter] Next / Send   |   [Esc] Cancel")

    def open(self, prefill_to: str = "") -> None:
        self._ensure_built()
        self.to_text = str(prefill_to or "")
        self.msg_text = ""
        self._focus = "to" if not self.to_text else "msg"
        self._status = ""
        self._status_rgb = _INK_SOFT
        self.is_open = True
        self._backdrop.enabled = True
        self.root.enabled = True
        self._refresh()

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self._backdrop.enabled = False

    def _set_focus(self, field: str) -> None:
        self._focus = "msg" if field == "msg" else "to"
        self._refresh()

    def _submit(self) -> None:
        ok, msg = self._on_send(self.to_text, self.msg_text)
        if ok:
            self.close()
        else:
            self._status = msg
            self._status_rgb = _RED
            self._refresh()

    def _refresh(self) -> None:
        if not self._built:
            return
        self._to_bg.color = color.rgba32(*(_FIELD_ON if self._focus == "to" else _FIELD_OFF), 255)
        self._msg_bg.color = color.rgba32(*(_FIELD_ON if self._focus == "msg" else _FIELD_OFF), 255)
        caret_to = "_" if self._focus == "to" else ""
        caret_msg = "_" if self._focus == "msg" else ""
        self._to_txt.text = f"{self.to_text}{caret_to}"
        # Simple 2-line display wrap for note
        m = f"{self.msg_text}{caret_msg}"
        if len(m) > 48:
            self._msg_txt.text = f"{m[:48]}\n{m[48:96]}"
        else:
            self._msg_txt.text = m
        ve = self._ve_provider()
        if not self.to_text.strip():
            self._match_txt.text = "Type any explorer handle from chat or Standings (e.g. cactus_jack)."
            self._match_txt.color = color.rgb32(*_INK_SOFT)
        else:
            found = find_explorer_recipient(self.to_text, ve)
            if found is not None:
                h, biome, _act = found
                self._match_txt.text = f"Valid explorer: {h} ({biome.replace('_', ' ').title()})"
                self._match_txt.color = color.rgb32(*_GREEN)
            else:
                self._match_txt.text = "Unknown handle — check spelling against chat or Standings."
                self._match_txt.color = color.rgb32(*_RED)
        self._status_txt.text = self._status
        self._status_txt.color = color.rgb32(*self._status_rgb)

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key == "escape":
            self.close()
            return True
        if key == "tab":
            self._set_focus("msg" if self._focus == "to" else "to")
            return True
        if key in ("enter", "return"):
            if self._focus == "to" and self.to_text.strip() and not self.msg_text:
                self._set_focus("msg")
            else:
                self._submit()
            return True
        if key in ("backspace", "backspace hold"):
            if self._focus == "to":
                self.to_text = self.to_text[:-1]
            else:
                self.msg_text = self.msg_text[:-1]
            self._status = ""
            self._refresh()
            return True
        if key == "space":
            ch = " "
        elif len(key) == 1:
            shifted = bool(held_keys["shift"] or held_keys["left shift"] or held_keys["right shift"])
            if shifted and key.isalpha():
                ch = key.upper()
            elif shifted and key in _SHIFT_MAP:
                ch = _SHIFT_MAP[key]
            else:
                ch = key
        else:
            return True
        if ch not in _PRINTABLE:
            return True
        if self._focus == "to":
            if ch != " " and len(self.to_text) < 28:
                self.to_text += ch
        else:
            if len(self.msg_text) < 92:
                self.msg_text += ch
        self._status = ""
        self._refresh()
        return True
