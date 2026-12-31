"""Lightweight modal overlay registry for centralized movement, chat, hint, and zone-exit gating."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class ModalSpec:
    """Metadata describing a modal overlay registered with `ModalManager`."""

    name: str
    ui: Any
    blocks_movement: bool = True
    blocks_chat: bool = True
    blocks_hint: bool = True
    close_on_zone_change: bool = True
    is_item_window: bool = False


class ModalManager:
    """Tracks UI modal overlays so `main.py` never needs 10+ scattered `and not self.X.is_open` checks."""

    def __init__(self) -> None:
        self._modals: dict[str, ModalSpec] = {}

    def register(
        self,
        name: str,
        ui: Any,
        *,
        blocks_movement: bool = True,
        blocks_chat: bool = True,
        blocks_hint: bool = True,
        close_on_zone_change: bool = True,
        is_item_window: bool = False,
    ) -> None:
        self._modals[name] = ModalSpec(
            name=name,
            ui=ui,
            blocks_movement=blocks_movement,
            blocks_chat=blocks_chat,
            blocks_hint=blocks_hint,
            close_on_zone_change=close_on_zone_change,
            is_item_window=is_item_window,
        )

    @staticmethod
    def _is_open(ui: Any) -> bool:
        return bool(getattr(ui, "is_open", False) or getattr(ui, "is_active", False) or getattr(ui, "visible", False))

    @staticmethod
    def _close_ui(ui: Any) -> None:
        for attr in ("close", "close_map", "close_book", "hide"):
            fn = getattr(ui, attr, None)
            if callable(fn):
                fn()
                return

    def any_open(self) -> bool:
        return any(self._is_open(spec.ui) for spec in self._modals.values())

    def blocks_movement(self) -> bool:
        return any(spec.blocks_movement and self._is_open(spec.ui) for spec in self._modals.values())

    def blocks_chat(self) -> bool:
        return any(spec.blocks_chat and self._is_open(spec.ui) for spec in self._modals.values())

    def blocks_hint(self) -> bool:
        return any(spec.blocks_hint and self._is_open(spec.ui) for spec in self._modals.values())

    def is_pointer_over_item_window(self) -> bool:
        """True if the cursor is over any open registered item-bearing modal window."""
        for spec in self._modals.values():
            if not spec.is_item_window or not self._is_open(spec.ui):
                continue
            hit_fn = getattr(spec.ui, "is_pointer_over", None)
            if callable(hit_fn) and hit_fn():
                return True
        return False

    def is_pointer_over_window(self) -> bool:
        """True if the cursor is over any open registered window that knows its own bounds."""
        for spec in self._modals.values():
            hit_fn = getattr(spec.ui, "is_pointer_over", None)
            if callable(hit_fn) and self._is_open(spec.ui) and hit_fn():
                return True
        return False

    def close_zone_modals(self) -> None:
        """Close all zone-scoped modals cleanly when transitioning between zones."""
        for spec in self._modals.values():
            if not spec.close_on_zone_change or not self._is_open(spec.ui):
                continue
            self._close_ui(spec.ui)

    def close_all(self) -> None:
        """Close every currently open registered modal regardless of zone scope."""
        for spec in self._modals.values():
            if self._is_open(spec.ui):
                self._close_ui(spec.ui)
