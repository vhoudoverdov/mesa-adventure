"""Reusable compact Padlock Icon toggle button (locked vs. unlocked) for draggable HUD panes."""
from __future__ import annotations

import time

from ursina import Entity, color, mouse


from ui.theme import ui_layer as _ui_layer


class PadlockToggleButton:
    """Small clickable square padlock icon: closed shackle when locked, raised/open shackle when unlocked."""

    def __init__(
        self,
        parent: Entity,
        position: tuple[float, float] | tuple[float, float, float],
        on_click,
        size: float = 0.026,
        base_order: int = 32,
        locked: bool = True,
    ) -> None:
        """Build a clickable padlock whose shackle opens when unlocked."""
        self._size = float(size)
        self._locked = bool(locked)
        pos3 = (position[0], position[1], position[2] if len(position) > 2 else 0.0)
        self.root = Entity(parent=parent, position=pos3)

        self.bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, 0.0, 0.0),
                scale=(size, size),
                color=color.rgba32(28, 36, 52, 232),
                on_click=on_click,
            ),
            base_order,
        )
        # Padlock body (lower rectangle) + keyhole dot
        bw = size * 0.54
        bh = size * 0.42
        self._body = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, -size * 0.14, -0.002),
                scale=(bw, bh),
                color=color.rgb32(174, 188, 210),
            ),
            base_order + 1,
        )
        self._keyhole = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, -size * 0.14, -0.004),
                scale=(size * 0.11, size * 0.15),
                color=color.rgb32(24, 30, 44),
            ),
            base_order + 2,
        )
        # Shackle pivot (lifts & opens when unlocked!)
        self._shackle = Entity(parent=self.root, position=(0.0, size * 0.16, -0.002))
        sw = size * 0.36
        th = size * 0.085
        leg_h = size * 0.24
        self._sh_top = _ui_layer(
            Entity(parent=self._shackle, model="quad", position=(0.0, leg_h * 0.5, 0.0), scale=(sw, th), color=color.rgb32(174, 188, 210)),
            base_order + 1,
        )
        self._sh_left = _ui_layer(
            Entity(parent=self._shackle, model="quad", position=(-sw * 0.5 + th * 0.5, 0.0, 0.0), scale=(th, leg_h), color=color.rgb32(174, 188, 210)),
            base_order + 1,
        )
        self._sh_right = _ui_layer(
            Entity(parent=self._shackle, model="quad", position=(sw * 0.5 - th * 0.5, 0.0, 0.0), scale=(th, leg_h), color=color.rgb32(174, 188, 210)),
            base_order + 1,
        )
        self._leg_h = leg_h
        self._sw = sw
        self._th = th
        self.set_locked(self._locked)

    def set_locked(self, locked: bool) -> None:
        self._locked = bool(locked)
        s = self._size
        if self._locked:
            self.bg.color = color.rgba32(28, 36, 52, 232)
            col = color.rgb32(174, 188, 210)
            self._shackle.position = (0.0, s * 0.15, -0.002)
            self._sh_right.scale_y = self._leg_h
            self._sh_right.y = 0.0
        else:
            self.bg.color = color.rgba32(132, 90, 26, 246)
            col = color.rgb32(255, 234, 146)
            # Lifted, open shackle shifted slightly right so the unlocked state is unmistakable!
            self._shackle.position = (s * 0.10, s * 0.22, -0.002)
            self._sh_right.scale_y = self._leg_h * 0.52
            self._sh_right.y = self._leg_h * 0.24
        self._body.color = col
        self._sh_top.color = col
        self._sh_left.color = col
        self._sh_right.color = col

    def set_enabled(self, vis: bool) -> None:
        self.root.enabled = vis

    def is_pointer_over(self) -> bool:
        if not self.root.enabled or self.root.isHidden():
            return False
        from ursina import camera
        wp = self.root.get_pos(camera.ui)
        ws = self.root.get_scale(camera.ui)
        half_x = self._size * abs(float(ws.x)) * 0.58
        half_y = self._size * abs(float(ws.y)) * 0.58
        return abs(float(mouse.x) - float(wp.x)) <= half_x and abs(float(mouse.y) - float(wp.y)) <= half_y


_LAST_CLOSE_CLICK_T: float = -10.0


def close_click_recent(window_s: float = 0.25) -> bool:
    """True if a HUD close button was clicked within `window_s` (prevents the same click from also triggering an attack)."""
    return (time.monotonic() - _LAST_CLOSE_CLICK_T) < window_s


class CloseToggleButton:
    """Small clickable square 'X' close icon styled to match `PadlockToggleButton`."""

    def __init__(
        self,
        parent: Entity,
        position: tuple[float, float] | tuple[float, float, float],
        on_click,
        size: float = 0.026,
        base_order: int = 32,
    ) -> None:
        self._size = float(size)
        self._on_click = on_click
        pos3 = (position[0], position[1], position[2] if len(position) > 2 else 0.0)
        self.root = Entity(parent=parent, position=pos3)

        def _clicked() -> None:
            global _LAST_CLOSE_CLICK_T
            _LAST_CLOSE_CLICK_T = time.monotonic()
            self._on_click()

        self.bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, 0.0, 0.0),
                scale=(size, size),
                color=color.rgba32(28, 36, 52, 232),
                on_click=_clicked,
            ),
            base_order,
        )
        bar_len = size * 0.62
        bar_th = size * 0.10
        col = color.rgb32(174, 188, 210)
        self._bars = []
        for i, rot in enumerate((45.0, -45.0)):
            self._bars.append(
                _ui_layer(
                    Entity(
                        parent=self.root,
                        model="quad",
                        position=(0.0, 0.0, -0.002 - 0.001 * i),
                        scale=(bar_len, bar_th),
                        rotation_z=rot,
                        color=col,
                    ),
                    base_order + 1 + i,
                )
            )

    def set_enabled(self, vis: bool) -> None:
        self.root.enabled = vis

    def is_pointer_over(self) -> bool:
        if not self.root.enabled or self.root.isHidden():
            return False
        from ursina import camera
        wp = self.root.get_pos(camera.ui)
        ws = self.root.get_scale(camera.ui)
        half_x = self._size * abs(float(ws.x)) * 0.58
        half_y = self._size * abs(float(ws.y)) * 0.58
        return abs(float(mouse.x) - float(wp.x)) <= half_x and abs(float(mouse.y) - float(wp.y)) <= half_y
