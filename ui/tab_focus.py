"""Decide which tabbed window the [Tab] key drives.

Windows are registered in default-priority order (the player's own first). Clicking or
scrolling inside a window focuses it until it closes; full-screen or backdrop windows
registered as `exclusive` take [Tab] outright while open.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass
class _TabWindow:
    name: str
    is_available: Callable[[], bool]
    is_pointer_over: Callable[[], bool]
    cycle: Callable[[], None]
    exclusive: bool


class TabFocus:
    def __init__(self) -> None:
        self._windows: list[_TabWindow] = []
        self.focused: str | None = None

    def register(
        self,
        name: str,
        *,
        is_available: Callable[[], bool],
        cycle: Callable[[], None],
        is_pointer_over: Callable[[], bool] = lambda: False,
        exclusive: bool = False,
    ) -> None:
        self._windows.append(_TabWindow(name, is_available, is_pointer_over, cycle, exclusive))

    def sync(self) -> None:
        """Forget focus on a window that has closed, so reopening it starts from the default."""
        if self.focused is not None and not any(w.name == self.focused and w.is_available() for w in self._windows):
            self.focused = None

    def note_interaction(self) -> None:
        """Focus whichever open window is under the cursor (no change when over none)."""
        for w in self._windows:
            if w.is_available() and w.is_pointer_over():
                self.focused = w.name
                return

    def target(self) -> str | None:
        """Name of the window [Tab] would cycle right now, or None when no tabbed window is open."""
        self.sync()
        open_windows = [w for w in self._windows if w.is_available()]
        for w in open_windows:
            if w.exclusive:
                return w.name
        if self.focused is not None:
            return self.focused
        return open_windows[0].name if open_windows else None

    def cycle(self) -> bool:
        name = self.target()
        for w in self._windows:
            if w.name == name:
                w.cycle()
                return True
        return False
