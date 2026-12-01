"""Responsive cross-platform terminal game input handler.

Combines discrete one-shot command events (stdin / msvcrt) with continuous held-key
polling (Windows GetAsyncKeyState when terminal is focused, or timed hold-window
fallback on POSIX/SSH) so WASD + Shift + Space + camera orbit feel fluid at 60 Hz.
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field


@dataclass
class InputState:
    move_fwd: float = 0.0
    move_right: float = 0.0
    orbit_yaw: float = 0.0
    orbit_pitch: float = 0.0
    sprint: bool = False
    jump_pressed: bool = False
    actions: list[str] = field(default_factory=list)


# Windows virtual key codes
_VK = {
    "W": 0x57,
    "A": 0x41,
    "S": 0x53,
    "D": 0x44,
    "Q": 0x51,
    "E": 0x45,
    "SPACE": 0x20,
    "SHIFT": 0x10,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
}

_TERMINAL_WINDOW_CLASSES = {
    "CASCADIA_HOSTING_WINDOW_CLASS",  # Windows Terminal
    "ConsoleWindowClass",             # Classic conhost / PowerShell / cmd
    "PseudoConsoleWindow",
    "WezTerm",
    "Alacritty",
    "mintty",
}


class InputHandler:
    """Context-managed non-blocking keyboard controller for real-time terminal games."""

    def __init__(self) -> None:
        self.is_win = os.name == "nt"
        self._old_termios = None
        self._fd: int | None = None
        self._hold_until: dict[str, float] = {}
        self._prev_space_down: bool = False
        self._last_stdin_ts: float = 0.0
        self._user32 = None
        self._kernel32 = None

        if self.is_win:
            try:
                import ctypes
                self._user32 = ctypes.windll.user32
                self._kernel32 = ctypes.windll.kernel32
            except Exception:
                self._user32 = None

    def __enter__(self) -> InputHandler:
        if not self.is_win:
            import termios
            import tty
            self._fd = sys.stdin.fileno()
            self._old_termios = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)
        return self

    def __exit__(self, *exc) -> None:
        if not self.is_win and self._old_termios is not None and self._fd is not None:
            import termios
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old_termios)

    def _win_terminal_focused(self, now: float) -> bool:
        if self._user32 is None or self._kernel32 is None:
            return False
        try:
            import ctypes
            fg = self._user32.GetForegroundWindow()
            if not fg:
                return False
            con = self._kernel32.GetConsoleWindow()
            if con and fg == con:
                return True
            buf = ctypes.create_unicode_buffer(128)
            if self._user32.GetClassNameW(fg, buf, 128):
                if buf.value in _TERMINAL_WINDOW_CLASSES:
                    return True
            # Also support integrated terminals (e.g. VS Code / Antigravity) right after stdin activity
            return (now - self._last_stdin_ts) < 2.0
        except Exception:
            return False

    def _win_key_down(self, vk: int) -> bool:
        if self._user32 is None:
            return False
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def _read_raw_events(self) -> list[str]:
        events: list[str] = []
        if self.is_win:
            import msvcrt
            while msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    code = msvcrt.getwch()
                    mapped = {
                        "K": "LEFT",
                        "M": "RIGHT",
                        "H": "UP",
                        "P": "DOWN",
                    }.get(code, "")
                    if mapped:
                        events.append(mapped)
                elif ch == "\x1b":
                    events.append("ESC")
                elif ch == "\t":
                    events.append("TAB")
                elif ch == " ":
                    events.append("SPACE")
                elif ch in ("\r", "\n"):
                    events.append("ENTER")
                else:
                    events.append(ch)
        else:
            import select
            if self._fd is None:
                return events
            data = ""
            while select.select([sys.stdin], [], [], 0)[0]:
                chunk = os.read(self._fd, 64).decode(errors="ignore")
                if not chunk:
                    break
                data += chunk
            i = 0
            while i < len(data):
                if data.startswith("\x1b[", i) and i + 2 < len(data):
                    code = data[i + 2]
                    mapped = {"D": "LEFT", "C": "RIGHT", "A": "UP", "B": "DOWN"}.get(code, "")
                    if mapped:
                        events.append(mapped)
                    i += 3
                elif data[i] == "\x1b":
                    events.append("ESC")
                    i += 1
                elif data[i] == "\t":
                    events.append("TAB")
                    i += 1
                elif data[i] == " ":
                    events.append("SPACE")
                    i += 1
                else:
                    events.append(data[i])
                    i += 1
        return events

    def poll(self) -> InputState:
        now = time.perf_counter()
        raw = self._read_raw_events()
        if raw:
            self._last_stdin_ts = now

        state = InputState()
        hold_dur = 0.20

        for ev in raw:
            low = ev.lower() if len(ev) == 1 else ev
            if ev == "ESC":
                state.actions.append("QUIT")
            elif ev == "TAB":
                state.actions.append("TAB")
            elif ev == "SPACE":
                state.jump_pressed = True
            elif low in ("w", "a", "s", "d", "q", "e"):
                self._hold_until[low.upper()] = now + hold_dur
                if low == "w":
                    state.actions.append("NAV_UP")
                elif low == "s":
                    state.actions.append("NAV_DOWN")
            elif ev in ("LEFT", "RIGHT", "UP", "DOWN"):
                self._hold_until[ev] = now + hold_dur
                if ev == "UP":
                    state.actions.append("NAV_UP")
                elif ev == "DOWN":
                    state.actions.append("NAV_DOWN")
            elif low == "f":
                state.actions.append("FISH")
            elif low == "c":
                state.actions.append("TOGGLE_CATALOG")
            elif low == "v":
                state.actions.append("CYCLE_CAM")
            elif low in ("1", "2", "3"):
                state.actions.append(f"BIOME_{low}")
            elif low == "n":
                state.actions.append("NEXT_TIME")
            elif low == "t":
                state.actions.append("TOGGLE_TIME_SPEED")
            elif low == "g":
                state.actions.append("TOGGLE_QUADRANT")
            elif low == "p":
                state.actions.append("SNAPSHOT")
            elif low == "h":
                state.actions.append("TOGGLE_HUD")
            elif ev == "?":
                state.actions.append("TOGGLE_HELP")
            elif ev in ("+", "="):
                state.actions.append("ZOOM_IN")
            elif ev in ("-", "_"):
                state.actions.append("ZOOM_OUT")

        # Continuous held-key detection
        use_win_async = self.is_win and self._win_terminal_focused(now)
        if use_win_async:
            if self._win_key_down(_VK["W"]):
                state.move_fwd += 1.0
            if self._win_key_down(_VK["S"]):
                state.move_fwd -= 1.0
            if self._win_key_down(_VK["D"]):
                state.move_right += 1.0
            if self._win_key_down(_VK["A"]):
                state.move_right -= 1.0
            if self._win_key_down(_VK["LEFT"]) or self._win_key_down(_VK["Q"]):
                state.orbit_yaw += 1.0
            if self._win_key_down(_VK["RIGHT"]) or self._win_key_down(_VK["E"]):
                state.orbit_yaw -= 1.0
            if self._win_key_down(_VK["UP"]):
                state.orbit_pitch += 1.0
            if self._win_key_down(_VK["DOWN"]):
                state.orbit_pitch -= 1.0
            state.sprint = self._win_key_down(_VK["SHIFT"])
            sp_down = self._win_key_down(_VK["SPACE"])
            if sp_down and not self._prev_space_down:
                state.jump_pressed = True
            self._prev_space_down = sp_down
        else:
            # Smooth hold-window fallback (POSIX / SSH / unfocused)
            if self._hold_until.get("W", 0.0) > now:
                state.move_fwd += 1.0
            if self._hold_until.get("S", 0.0) > now:
                state.move_fwd -= 1.0
            if self._hold_until.get("D", 0.0) > now:
                state.move_right += 1.0
            if self._hold_until.get("A", 0.0) > now:
                state.move_right -= 1.0
            if self._hold_until.get("LEFT", 0.0) > now or self._hold_until.get("Q", 0.0) > now:
                state.orbit_yaw += 1.0
            if self._hold_until.get("RIGHT", 0.0) > now or self._hold_until.get("E", 0.0) > now:
                state.orbit_yaw -= 1.0
            if self._hold_until.get("UP", 0.0) > now:
                state.orbit_pitch += 1.0
            if self._hold_until.get("DOWN", 0.0) > now:
                state.orbit_pitch -= 1.0

        return state
