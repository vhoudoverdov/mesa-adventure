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
    ) -> None:
        self._modals[name] = ModalSpec(
            name=name,
            ui=ui,
            blocks_movement=blocks_movement,
            blocks_chat=blocks_chat,
            blocks_hint=blocks_hint,
            close_on_zone_change=close_on_zone_change,
        )

    @staticmethod
    def _is_open(ui: Any) -> bool:
        return bool(getattr(ui, "is_open", False) or getattr(ui, "is_active", False))

    def any_open(self) -> bool:
        return any(self._is_open(spec.ui) for spec in self._modals.values())

    def blocks_movement(self) -> bool:
        return any(spec.blocks_movement and self._is_open(spec.ui) for spec in self._modals.values())

    def blocks_chat(self) -> bool:
        return any(spec.blocks_chat and self._is_open(spec.ui) for spec in self._modals.values())

    def blocks_hint(self) -> bool:
        return any(spec.blocks_hint and self._is_open(spec.ui) for spec in self._modals.values())

    def close_zone_modals(self) -> None:
        """Close all zone-scoped modals cleanly when transitioning between zones."""
        for spec in self._modals.values():
            if not spec.close_on_zone_change or not self._is_open(spec.ui):
                continue
            close_fn = getattr(spec.ui, "close", None) or getattr(spec.ui, "close_map", None)
            if callable(close_fn):
                close_fn()
