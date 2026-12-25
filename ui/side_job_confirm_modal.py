"""Simple yes/no "What is this side job?" modal shown before a merchant side job (Supply Run, Caravan, Commission,
Shortage Bounty) checks the player's items / coin.

The modal only describes the job and reports the answer through `on_yes()`; it never touches inventories or coin.
Keys: Y / Enter = yes, N / Escape = no. Clicks on the Yes / No buttons work too. Styled like `DiscardConfirmModal`.
"""
from __future__ import annotations

from typing import Callable

from ursina import Entity, Text, camera, color, mouse

from ui.inventory_ui import MODAL_LAYER_DELTA, _ui_layer, raise_ui_layers
from ui.theme import wrap_to_width


class SideJobConfirmModal:
    _PANEL_W: float = 0.62
    _PANEL_H: float = 0.30
    _MAX_LINES: int = 5

    def __init__(self) -> None:
        self.is_open: bool = False
        self._on_yes: Callable[[], None] | None = None
        self._built: bool = False
        self._btn_specs: dict[str, tuple[float, float, float, float, Entity, tuple[int, int, int, int], tuple[int, int, int, int]]] = {}

        self.root = Entity(parent=camera.ui, position=(0.0, 0.03), enabled=False)

    def _ensure_built(self) -> None:
        """Build the side-job confirmation dialog on first use."""
        if self._built:
            return
        self._built = True
        _ui_layer(
            Entity(parent=self.root, model="quad", position=(0.0, -0.03), scale=(2.8, 2.0), color=color.rgba32(8, 10, 16, 128)),
            80,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                scale=(self._PANEL_W + 0.014, self._PANEL_H + 0.014),
                color=color.rgba32(168, 132, 76, 242),
            ),
            81,
        )
        _ui_layer(
            Entity(parent=self.root, model="quad", scale=(self._PANEL_W, self._PANEL_H), color=color.rgba32(18, 20, 28, 248)),
            82,
        )
        self._title_txt = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0, 0),
                position=(0.0, self._PANEL_H * 0.5 - 0.030),
                scale=0.82,
                color=color.rgb32(252, 220, 128),
                use_tags=False,
            ),
            85,
        )
        self._body_txt = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(-0.5, 0.5),
                position=(-self._PANEL_W * 0.5 + 0.030, self._PANEL_H * 0.5 - 0.062),
                scale=0.54,
                color=color.rgb32(236, 226, 196),
                use_tags=False,
            ),
            85,
        )

        btn_y = -self._PANEL_H * 0.5 + 0.038
        for name, label, cx, frame_rgba, base, hov, txt_rgb in (
            ("yes", "Yes  [Y]", -0.088, (118, 214, 146, 232), (38, 96, 58, 246), (56, 134, 82, 252), (242, 252, 244)),
            ("no", "No  [N]", 0.088, (146, 86, 86, 232), (118, 44, 48, 246), (168, 64, 68, 252), (252, 238, 238)),
        ):
            _ui_layer(
                Entity(parent=self.root, model="quad", position=(cx, btn_y), scale=(0.156, 0.048), color=color.rgba32(*frame_rgba)),
                83,
            )
            ent = _ui_layer(
                Entity(parent=self.root, model="quad", position=(cx, btn_y), scale=(0.150, 0.042), color=color.rgba32(*base)),
                84,
            )
            _ui_layer(
                Text(
                    parent=self.root,
                    text=label,
                    origin=(0, 0),
                    position=(cx, btn_y),
                    scale=0.66,
                    color=color.rgb32(*txt_rgb),
                    use_tags=False,
                ),
                86,
            )
            self._btn_specs[name] = (cx, btn_y, 0.079, 0.025, ent, base, hov)

        raise_ui_layers(self.root, MODAL_LAYER_DELTA)

    def open(self, title: str, description: str, on_yes: Callable[[], None]) -> None:
        """Describe a side job (`title` / wrapped `description`); `on_yes` runs only if the player agrees."""
        self._ensure_built()
        lines = wrap_to_width(self._body_txt, str(description), self._PANEL_W - 0.06).split("\n")[: self._MAX_LINES]
        self._title_txt.text = str(title).upper()
        self._body_txt.text = "\n".join(lines)
        self._on_yes = on_yes
        self.is_open = True
        self.root.enabled = True

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self._on_yes = None

    def cancel(self) -> None:
        if self.is_open:
            self.close()

    def confirm(self) -> bool:
        if not self.is_open:
            return False
        cb = self._on_yes
        self.close()
        if cb is not None:
            cb()
        return True

    def _button_at(self, mx: float, my: float) -> str | None:
        lx = mx - float(self.root.x)
        ly = my - float(self.root.y)
        for name, (cx, cy, hw, hh, _e, _b, _h) in self._btn_specs.items():
            if abs(lx - cx) <= hw and abs(ly - cy) <= hh:
                return name
        return None

    def click_at(self, mx: float, my: float) -> bool:
        if not self.is_open:
            return False
        hit = self._button_at(mx, my)
        if hit == "yes":
            self.confirm()
            return True
        if hit == "no":
            self.cancel()
            return True
        return False

    def update(self, dt: float = 0.016) -> None:
        if not self.is_open:
            return
        hov = self._button_at(float(mouse.x), float(mouse.y))
        for name, (_cx, _cy, _hw, _hh, ent, base, hov_rgba) in self._btn_specs.items():
            ent.color = color.rgba32(*(hov_rgba if name == hov else base))

    def handle_input(self, key: str) -> bool:
        """Consume all input while open; returns True."""
        if not self.is_open:
            return False
        if key in ("left mouse down", "double click"):
            self.click_at(float(mouse.x), float(mouse.y))
        elif key in ("y", "1", "enter", "return"):
            self.confirm()
        elif key in ("n", "2", "escape"):
            self.cancel()
        return True
