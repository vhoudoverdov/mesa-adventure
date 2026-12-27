"""Shared compact floating NPC interaction menu (Explorer / Merchant / Innkeeper / Cleric)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

from ui.padlock_widget import CloseToggleButton


from ui.theme import ui_layer as _ui_layer


# Warm leather row presets matching ExplorerContextMenuUI
ROW_COLOR_TALK: tuple[int, int, int] = (82, 58, 38)
ROW_COLOR_ACTION: tuple[int, int, int] = (74, 62, 38)
ROW_COLOR_ALT: tuple[int, int, int] = (88, 56, 38)
ROW_COLOR_LEAVE: tuple[int, int, int] = (76, 52, 38)

TXT_COLOR_LIGHT: tuple[int, int, int] = (241, 228, 196)
TXT_COLOR_GOLD: tuple[int, int, int] = (252, 228, 156)
TXT_COLOR_WARM: tuple[int, int, int] = (246, 222, 186)
TXT_COLOR_MUTED: tuple[int, int, int] = (214, 198, 166)


@dataclass(frozen=True)
class NpcMenuOption:
    """Single compact button row in NpcContextMenuUI."""

    label: str
    callback: Callable[[], None] | None = None
    bg_rgb: tuple[int, int, int] = ROW_COLOR_TALK
    txt_rgb: tuple[int, int, int] = TXT_COLOR_LIGHT


class NpcContextMenuUI:
    """Small floating action menu anchored beside/above a target NPC (not a full-screen dialog)."""

    PANEL_W: float = 0.28
    TITLE_H: float = 0.036
    ROW_H: float = 0.040
    ROW_GAP: float = 0.007
    TOP_PAD: float = 0.045
    BOT_PAD: float = 0.005
    MAX_ROWS: int = 9

    def __init__(
        self,
        *,
        on_close: Callable[[], None] | None = None,
        max_rows: int = MAX_ROWS,
    ) -> None:
        from ursina import Entity, Vec3, camera

        self.on_close = on_close
        self.is_open: bool = False
        self.target: Any = None
        self._anchor_y_offset: float = 2.45
        self._panel_w: float = self.PANEL_W
        self._panel_h: float = self._height_for_count(3)
        self._options: list[NpcMenuOption] = []
        self._row_bounds: list[tuple[int, float, float, float, float]] = []
        self._max_rows: int = max(1, int(max_rows))
        self._built: bool = False
        self._rows: list[tuple[Any, Any, Any]] = []
        self._Vec3 = Vec3

        self.root = Entity(parent=camera.ui, position=(0.0, 0.0, 0.0), enabled=False)

    def _ensure_built(self) -> None:
        """Build the NPC context menu and its row pool on first use."""
        if self._built:
            return
        self._built = True
        from ursina import Entity, Text, color

        # Bronze outer border + warm leather backing (matches ExplorerContextMenuUI / MerchantShopUI / InventoryUI)
        self._border = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(150, 108, 58, 245),
                scale=(self._panel_w + 0.012, self._panel_h + 0.012),
            ),
            70,
        )
        self._bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(107, 79, 54, 252),
                scale=(self._panel_w, self._panel_h),
            ),
            71,
        )
        self._title_bar = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(76, 52, 34, 250),
                scale=(self._panel_w, self.TITLE_H),
                position=(0.0, self._panel_h * 0.5 - self.TITLE_H * 0.5),
            ),
            72,
        )
        self._title = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(-self._panel_w * 0.5 + 0.014, self._panel_h * 0.5 - self.TITLE_H * 0.5),
                origin=(-0.5, 0),
                scale=0.66,
                color=color.rgb32(252, 224, 134),
            ),
            74,
        )
        self._close_btn = CloseToggleButton(
            parent=self.root,
            position=(self._panel_w * 0.5 - 0.020, self._panel_h * 0.5 - self.TITLE_H * 0.5),
            size=0.024,
            on_click=self.close,
            base_order=75,
        )

        # Pre-built row pool so switching menu sizes avoids destroying/recreating Ursina entities.
        rw = self._panel_w - 0.022
        for _ in range(self._max_rows):
            row_border = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    color=color.rgba32(42, 26, 16, 235),
                    scale=(rw + 0.006, self.ROW_H + 0.006),
                    position=(0.0, 0.0),
                    enabled=False,
                ),
                72,
            )
            row_bg = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    color=color.rgba32(ROW_COLOR_TALK[0], ROW_COLOR_TALK[1], ROW_COLOR_TALK[2], 246),
                    scale=(rw, self.ROW_H),
                    position=(0.0, 0.0),
                    enabled=False,
                ),
                73,
            )
            row_txt = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    position=(0.0, 0.0),
                    origin=(0, 0),
                    scale=0.70,
                    color=color.rgb32(*TXT_COLOR_LIGHT),
                    enabled=False,
                ),
                75,
            )
            self._rows.append((row_border, row_bg, row_txt))

    def _height_for_count(self, count: int) -> float:
        n = max(1, count)
        return self.TOP_PAD + n * self.ROW_H + max(0, n - 1) * self.ROW_GAP + self.BOT_PAD

    def open_menu(
        self,
        title: str,
        options: Sequence[NpcMenuOption],
        *,
        target: Any = None,
        anchor_y_offset: float = 2.45,
    ) -> None:
        from ursina import color

        self._ensure_built()
        if self.target is not None and self.target is not target and hasattr(self.target, "interact_held"):
            self.target.interact_held = False
        opts = list(options)[: self._max_rows]
        self._options = opts
        self.target = target
        if target is not None and hasattr(target, "interact_held"):
            target.interact_held = True
        self._anchor_y_offset = float(anchor_y_offset)
        self._title.text = title
        max_row_w = 0.0
        for i, (_, _, row_txt) in enumerate(self._rows):
            if i < len(opts):
                row_txt.text = opts[i].label
                max_row_w = max(max_row_w, float(getattr(row_txt, "width", 0.0)))
        title_w = float(getattr(self._title, "width", 0.0))

        n = max(1, len(opts))
        self._panel_w = min(0.56, max(self.PANEL_W, max_row_w + 0.056, title_w + 0.068))
        self._panel_h = self._height_for_count(n)
        self._border.scale = (self._panel_w + 0.012, self._panel_h + 0.012)
        self._bg.scale = (self._panel_w, self._panel_h)
        title_y = self._panel_h * 0.5 - self.TITLE_H * 0.5
        self._title_bar.scale = (self._panel_w, self.TITLE_H)
        self._title_bar.position = (0.0, title_y)
        self._title.position = (-self._panel_w * 0.5 + 0.014, title_y)
        self._close_btn.root.position = (self._panel_w * 0.5 - 0.020, title_y)

        rw = self._panel_w - 0.022
        y_top = self._panel_h * 0.5 - self.TOP_PAD - self.ROW_H * 0.5
        self._row_bounds = []
        for i, (row_border, row_bg, row_txt) in enumerate(self._rows):
            if i < len(opts):
                opt = opts[i]
                ry = y_top - i * (self.ROW_H + self.ROW_GAP)
                row_border.scale = (rw + 0.006, self.ROW_H + 0.006)
                row_bg.scale = (rw, self.ROW_H)
                row_border.position = (0.0, ry)
                row_bg.position = (0.0, ry)
                row_txt.position = (0.0, ry)
                row_bg.color = color.rgba32(opt.bg_rgb[0], opt.bg_rgb[1], opt.bg_rgb[2], 246)
                row_txt.color = color.rgb32(*opt.txt_rgb)
                row_border.enabled = True
                row_bg.enabled = True
                row_txt.enabled = True
                self._row_bounds.append((i, -rw * 0.5, rw * 0.5, ry - self.ROW_H * 0.5, ry + self.ROW_H * 0.5))
            else:
                row_border.enabled = False
                row_bg.enabled = False
                row_txt.enabled = False

        self.is_open = True
        self.root.enabled = True
        self.update_anchor()

    def close(self) -> None:
        if not self.is_open:
            return
        prev_target = self.target
        self.is_open = False
        self.target = None
        if prev_target is not None and hasattr(prev_target, "interact_held"):
            prev_target.interact_held = False
        self.root.enabled = False
        if self.on_close is not None:
            self.on_close()

    def trigger_option(self, index: int) -> bool:
        """Close the menu and run the callback for the given option index."""
        if not self.is_open or index < 0 or index >= len(self._options):
            return False
        cb = self._options[index].callback
        self.close()
        if cb is not None:
            cb()
        return True

    def update_anchor(self) -> None:
        """Position the compact floating menu beside/above the target NPC and update hover."""
        if not self.is_open:
            return
        from ursina import color, mouse, window
        from assets.npcs.mmo_visuals import _world_to_ui

        sp = self.target
        ui_pt = None
        if sp is not None:
            try:
                tx = float(getattr(sp, "x", 0.0))
                ty = float(getattr(sp, "y", 0.0)) + self._anchor_y_offset
                tz = float(getattr(sp, "z", 0.0))
                ui_pt = _world_to_ui(self._Vec3(tx, ty, tz))
            except Exception:
                ui_pt = None

        if ui_pt is None:
            cx, cy = 0.0, 0.14
        else:
            sx, sy = ui_pt
            cx = sx + self._panel_w * 0.5 + 0.035
            cy = sy + 0.04
            half_screen_x = float(window.aspect_ratio) * 0.5
            if cx + self._panel_w * 0.5 > half_screen_x - 0.02:
                cx = sx - self._panel_w * 0.5 - 0.035
            cx = max(-half_screen_x + self._panel_w * 0.5 + 0.02, min(half_screen_x - self._panel_w * 0.5 - 0.02, cx))
            cy = max(-0.48 + self._panel_h * 0.5 + 0.02, min(0.48 - self._panel_h * 0.5 - 0.02, cy))
        self.root.position = (cx, cy, 0.0)

        mx, my = float(mouse.x), float(mouse.y)
        lx, ly = mx - cx, my - cy
        for idx, x0, x1, y0, y1 in self._row_bounds:
            _, row_bg, _ = self._rows[idx]
            base = self._options[idx].bg_rgb
            hovered = x0 <= lx <= x1 and y0 <= ly <= y1
            if hovered:
                row_bg.color = color.rgba32(
                    min(255, base[0] + 34),
                    min(255, base[1] + 34),
                    min(255, base[2] + 34),
                    252,
                )
            else:
                row_bg.color = color.rgba32(base[0], base[1], base[2], 238)

    def is_pointer_over(self, pos: tuple[float, float] | None = None) -> bool:
        if not self.is_open:
            return False
        from ursina import mouse

        mx, my = (float(mouse.x), float(mouse.y)) if pos is None else (float(pos[0]), float(pos[1]))
        cx, cy = float(self.root.x), float(self.root.y)
        return (
            abs(mx - cx) <= (self._panel_w * 0.5 + 0.008)
            and abs(my - cy) <= (self._panel_h * 0.5 + 0.008)
        )

    def handle_click(self) -> bool:
        """Handle a left-click while open. Returns True if consumed."""
        if not self.is_open:
            return False
        if self._close_btn.is_pointer_over():
            self.close()
            return True
        from ursina import mouse

        mx, my = float(mouse.x), float(mouse.y)
        cx, cy = float(self.root.x), float(self.root.y)
        lx, ly = mx - cx, my - cy
        for idx, x0, x1, y0, y1 in self._row_bounds:
            if x0 <= lx <= x1 and y0 <= ly <= y1:
                self.trigger_option(idx)
                return True
        if not self.is_pointer_over((mx, my)):
            self.close()
            return False
        return True

    def handle_input(self, key: str) -> bool:
        """Handle keyboard/mouse input while open. Returns True if consumed."""
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        if key == "left mouse down":
            return self.handle_click()
        if len(key) == 1 and key.isdigit():
            idx = int(key) - 1
            if 0 <= idx < len(self._options):
                self.trigger_option(idx)
                return True
        return False
