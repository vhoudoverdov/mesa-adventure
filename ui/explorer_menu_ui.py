"""Compact floating Explorer interaction menu (Talk / Trade / Wave) and stacked-grid Trade window."""
from __future__ import annotations

import textwrap
from typing import Any, Callable

from core.currency import format_copper
from core.explorer_trade import (
    TRADE_GRID_COLS,
    TRADE_GRID_ROWS,
    TRADE_GRID_SLOTS,
    ExplorerTradeSession,
)
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton


def _ui_layer(ent: Any, order: int) -> Any:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class ExplorerContextMenuUI:
    """Small floating action menu anchored beside/above a target explorer (not a full-screen dialog)."""

    def __init__(
        self,
        *,
        on_talk: Callable[[Any], None] | None = None,
        on_trade: Callable[[Any], None] | None = None,
        on_wave: Callable[[Any], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        from ursina import Entity, Text, Vec3, camera, color

        self.on_talk = on_talk
        self.on_trade = on_trade
        self.on_wave = on_wave
        self.on_close = on_close

        self.is_open: bool = False
        self.target: Any = None
        self._panel_w = 0.22
        self._panel_h = 0.184
        self._row_bounds: list[tuple[str, float, float, float, float]] = []  # (action, x0, x1, y0, y1)

        self.root = Entity(parent=camera.ui, position=(0.0, 0.0, 0.0), enabled=False)

        # Bronze outer border + warm leather backing (matches MerchantShopUI / InventoryUI)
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
                scale=(self._panel_w, 0.036),
                position=(0.0, self._panel_h * 0.5 - 0.018),
            ),
            72,
        )
        self._title = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(-self._panel_w * 0.5 + 0.014, self._panel_h * 0.5 - 0.018),
                origin=(-0.5, 0),
                scale=0.66,
                color=color.rgb32(252, 224, 134),
            ),
            74,
        )
        self._close_btn = CloseToggleButton(
            parent=self.root,
            position=(self._panel_w * 0.5 - 0.020, self._panel_h * 0.5 - 0.018),
            size=0.024,
            on_click=self.close,
            base_order=75,
        )

        # Compact leather option rows: Talk, Trade, Wave
        options = [
            ("talk", "Talk", (82, 58, 38), (241, 228, 196)),
            ("trade", "Trade", (74, 62, 38), (252, 228, 156)),
            ("wave", "Wave", (88, 56, 38), (246, 222, 186)),
        ]
        self._row_bgs: dict[str, tuple[Any, tuple[int, int, int]]] = {}
        row_h = 0.040
        gap = 0.007
        y_top = self._panel_h * 0.5 - 0.045 - row_h * 0.5
        for i, (action, label, bg_rgb, txt_rgb) in enumerate(options):
            ry = y_top - i * (row_h + gap)
            rw = self._panel_w - 0.022
            _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    color=color.rgba32(42, 26, 16, 235),
                    scale=(rw + 0.006, row_h + 0.006),
                    position=(0.0, ry),
                ),
                72,
            )
            rb = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    color=color.rgba32(bg_rgb[0], bg_rgb[1], bg_rgb[2], 246),
                    scale=(rw, row_h),
                    position=(0.0, ry),
                ),
                73,
            )
            _ui_layer(
                Text(
                    parent=self.root,
                    text=label,
                    position=(0.0, ry),
                    origin=(0, 0),
                    scale=0.70,
                    color=color.rgb32(*txt_rgb),
                ),
                75,
            )
            self._row_bgs[action] = (rb, bg_rgb)
            self._row_bounds.append((action, -rw * 0.5, rw * 0.5, ry - row_h * 0.5, ry + row_h * 0.5))

        self._Vec3 = Vec3

    def open(self, explorer: Any) -> None:
        self.target = explorer
        handle = str(getattr(getattr(explorer, "profile", None), "handle", "Explorer"))
        self._title.text = handle
        self.is_open = True
        self.root.enabled = True
        self.update_anchor()

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.target = None
        self.root.enabled = False
        if self.on_close is not None:
            self.on_close()

    def update_anchor(self) -> None:
        """Position the compact floating menu beside/above the target explorer."""
        if not self.is_open or self.target is None:
            return
        from ursina import mouse, window
        from assets.npcs.mmo_visuals import _world_to_ui

        sp = self.target
        ui_pt = _world_to_ui(self._Vec3(float(sp.x), float(sp.y) + 2.45, float(sp.z)))
        if ui_pt is None:
            # Fallback near upper-center if momentarily behind/off edge
            cx, cy = 0.0, 0.14
        else:
            sx, sy = ui_pt
            # Place slightly to the right and above the explorer's head so it doesn't cover them.
            cx = sx + self._panel_w * 0.5 + 0.035
            cy = sy + 0.04
            half_screen_x = float(window.aspect_ratio) * 0.5
            if cx + self._panel_w * 0.5 > half_screen_x - 0.02:
                cx = sx - self._panel_w * 0.5 - 0.035
            cx = max(-half_screen_x + self._panel_w * 0.5 + 0.02, min(half_screen_x - self._panel_w * 0.5 - 0.02, cx))
            cy = max(-0.48 + self._panel_h * 0.5 + 0.02, min(0.48 - self._panel_h * 0.5 - 0.02, cy))
        self.root.position = (cx, cy, 0.0)

        # Hover highlight
        from ursina import color
        mx, my = float(mouse.x), float(mouse.y)
        lx, ly = mx - cx, my - cy
        for action, x0, x1, y0, y1 in self._row_bounds:
            rb, base = self._row_bgs[action]
            hovered = x0 <= lx <= x1 and y0 <= ly <= y1
            if hovered:
                rb.color = color.rgba32(min(255, base[0] + 34), min(255, base[1] + 34), min(255, base[2] + 34), 252)
            else:
                rb.color = color.rgba32(base[0], base[1], base[2], 238)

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
        for action, x0, x1, y0, y1 in self._row_bounds:
            if x0 <= lx <= x1 and y0 <= ly <= y1:
                target = self.target
                self.close()
                if action == "talk" and self.on_talk is not None:
                    self.on_talk(target)
                elif action == "trade" and self.on_trade is not None:
                    self.on_trade(target)
                elif action == "wave" and self.on_wave is not None:
                    self.on_wave(target)
                return True
        if not self.is_pointer_over((mx, my)):
            self.close()
            return False
        return True


class ExplorerTradeUI:
    """Compact two-sided peer-to-peer trade window with two stacked 5x2 offer grids."""

    def __init__(
        self,
        *,
        player_inventory: Any | None = None,
        on_trade_changed: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_trade_outcome: Callable[[Any, str, str], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        from ursina import Entity, Text, camera, color

        self.player_inventory = player_inventory
        self.on_trade_changed = on_trade_changed
        self.on_status = on_status
        self.on_trade_outcome = on_trade_outcome
        self.on_close = on_close

        self.is_open: bool = False
        self.session: ExplorerTradeSession | None = None

        self._COLS = TRADE_GRID_COLS
        self._ROWS = TRADE_GRID_ROWS
        self._CELL = 0.068
        self._GAP = 0.008
        self._W = self._COLS * self._CELL + (self._COLS - 1) * self._GAP + 0.06
        self._H = 0.68

        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._drag_offset: tuple[float, float] = (0.0, 0.0)
        self._was_mouse_left: bool = False
        # Drag-and-drop state for pulling items back out of Your Offer
        self._drag_offer_idx: int | None = None
        self._drag_offer_start: tuple[float, float] = (0.0, 0.0)
        self._drag_offer_active: bool = False
        self._drag_offer_icon: Any | None = None

        self.root = Entity(parent=camera.ui, position=(-0.34, 0.02, 0.0), enabled=False)

        # Warm bronze outer border + leather panel backing (matches MerchantShopUI / InventoryUI)
        self._border = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(150, 108, 58, 245),
                scale=(self._W + 0.014, self._H + 0.014),
            ),
            78,
        )
        self._bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(107, 79, 54, 252),
                scale=(self._W, self._H),
            ),
            79,
        )
        self._title_bar = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(76, 52, 34, 250),
                scale=(self._W, 0.048),
                position=(0.0, self._H * 0.5 - 0.024),
            ),
            80,
        )
        self._title = _ui_layer(
            Text(
                parent=self.root,
                text="Trade",
                position=(-self._W * 0.5 + 0.022, self._H * 0.5 - 0.024),
                origin=(-0.5, 0),
                scale=0.80,
                color=color.rgb32(252, 224, 134),
            ),
            82,
        )
        self._padlock_btn = PadlockToggleButton(
            parent=self.root,
            position=(self._W * 0.5 - 0.062, self._H * 0.5 - 0.024),
            size=0.032,
            on_click=self._toggle_panel_lock,
            base_order=84,
            locked=True,
        )
        self._close_btn = CloseToggleButton(
            parent=self.root,
            position=(self._W * 0.5 - 0.026, self._H * 0.5 - 0.024),
            size=0.032,
            on_click=self.close,
            base_order=84,
        )

        # Top grid: Explorer's Offer
        self._explorer_label = _ui_layer(
            Text(
                parent=self.root,
                text="Explorer's Offer",
                position=(-self._W * 0.5 + 0.028, 0.270),
                origin=(-0.5, 0),
                scale=0.66,
                color=color.rgb32(252, 224, 134),
            ),
            82,
        )
        self._explorer_coin_text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(self._W * 0.5 - 0.028, 0.270),
                origin=(0.5, 0),
                scale=0.58,
                color=color.rgb32(252, 216, 104),
            ),
            82,
        )
        self._explorer_slots_xy: list[tuple[float, float]] = []
        self._explorer_slot_bgs: list[Any] = []
        self._explorer_icons: list[Any | None] = [None] * TRADE_GRID_SLOTS
        self._explorer_qty_texts: list[Any] = []
        self._build_grid(
            y_top=0.214,
            coords_out=self._explorer_slots_xy,
            bgs_out=self._explorer_slot_bgs,
            qty_out=self._explorer_qty_texts,
            bg_rgb=(74, 53, 36),
        )

        # Divider bar between the two stacked grids
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(168, 126, 72, 185),
                scale=(self._W - 0.05, 0.004),
                position=(0.0, 0.090),
            ),
            81,
        )

        # Bottom grid: Your Offer
        self._player_label = _ui_layer(
            Text(
                parent=self.root,
                text="Your Offer",
                position=(-self._W * 0.5 + 0.028, 0.058),
                origin=(-0.5, 0),
                scale=0.66,
                color=color.rgb32(241, 228, 196),
            ),
            82,
        )
        self._player_coin_text = _ui_layer(
            Text(
                parent=self.root,
                text="0c",
                position=(self._W * 0.5 - 0.028, 0.058),
                origin=(0.5, 0),
                scale=0.58,
                color=color.rgb32(252, 216, 104),
            ),
            82,
        )
        self._player_slots_xy: list[tuple[float, float]] = []
        self._player_slot_bgs: list[Any] = []
        self._player_icons: list[Any | None] = [None] * TRADE_GRID_SLOTS
        self._player_qty_texts: list[Any] = []
        self._build_grid(
            y_top=0.002,
            coords_out=self._player_slots_xy,
            bgs_out=self._player_slot_bgs,
            qty_out=self._player_qty_texts,
            bg_rgb=(70, 50, 34),
        )

        # Compact coin adjustment row under Your Offer
        from core.currency import COPPER_PER_GOLD, COPPER_PER_SILVER

        self._coin_buttons: list[tuple[str, int, float, float, float, float, Any]] = []
        coin_specs = [
            ("-1g", -COPPER_PER_GOLD, -0.148),
            ("-10s", -10 * COPPER_PER_SILVER, -0.074),
            ("0c", 0, 0.0),
            ("+10s", 10 * COPPER_PER_SILVER, 0.074),
            ("+1g", COPPER_PER_GOLD, 0.148),
        ]
        by = -0.132
        bw, bh = 0.064, 0.032
        for lbl, delta, bx in coin_specs:
            bg = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    color=color.rgba32(92, 66, 44, 242),
                    scale=(bw, bh),
                    position=(bx, by),
                ),
                82,
            )
            _ui_layer(
                Text(
                    parent=self.root,
                    text=lbl,
                    position=(bx, by),
                    origin=(0, 0),
                    scale=0.52,
                    color=color.rgb32(246, 232, 198),
                ),
                84,
            )
            self._coin_buttons.append((lbl, delta, bx - bw * 0.5, bx + bw * 0.5, by - bh * 0.5, by + bh * 0.5, bg))

        # Status & hint text
        self._hint_text = _ui_layer(
            Text(
                parent=self.root,
                text="Drag/right-click bag items to add. Drag out to remove.",
                position=(0.0, -0.170),
                origin=(0, 0),
                scale=0.45,
                color=color.rgb32(232, 214, 178),
            ),
            82,
        )
        self._status_text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(0.0, -0.215),
                origin=(0, 0),
                scale=0.49,
                color=color.rgb32(252, 224, 134),
            ),
            82,
        )

        # Confirm / Cancel buttons
        self._confirm_bounds = (-0.17, -0.008, -0.300, -0.252)
        self._cancel_bounds = (0.008, 0.17, -0.300, -0.252)
        self._confirm_bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(58, 102, 54, 240),
                scale=(0.162, 0.048),
                position=(-0.089, -0.276),
            ),
            82,
        )
        self._confirm_text = _ui_layer(
            Text(
                parent=self.root,
                text="Confirm Trade",
                position=(-0.089, -0.276),
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(230, 250, 216),
            ),
            84,
        )
        self._cancel_bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                color=color.rgba32(124, 46, 44, 242),
                scale=(0.162, 0.048),
                position=(0.089, -0.276),
            ),
            82,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Cancel",
                position=(0.089, -0.276),
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(255, 232, 220),
            ),
            84,
        )

        # Full RPG item tooltip (same card as the shop / inventory) + Ctrl-Compare card
        self._tip_w: float = 0.36
        self._tip_h: float = 0.20
        self._tip_root = Entity(parent=camera.ui, enabled=False)
        self._tip_border = _ui_layer(
            Entity(parent=self._tip_root, model="quad", scale=(self._tip_w + 0.010, self._tip_h + 0.010), color=color.rgba32(217, 164, 65, 240)),
            104,
        )
        self._tip_bg = _ui_layer(
            Entity(parent=self._tip_root, model="quad", scale=(self._tip_w, self._tip_h), color=color.rgba32(52, 36, 24, 250)),
            105,
        )
        self._tip_title = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018), scale=0.68, color=color.rgb32(246, 206, 108), use_tags=False),
            106,
        )
        self._tip_cat = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044), scale=0.52, color=color.rgb32(201, 182, 140), use_tags=False),
            106,
        )
        self._tip_body = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072), scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            106,
        )
        from ui.inventory_ui import make_unmet_overlay

        self._tip_body_red = make_unmet_overlay(self._tip_body, 106)
        self._cmp_w: float = 0.36
        self._cmp_h: float = 0.22
        self._cmp_root = Entity(parent=camera.ui, enabled=False)
        self._cmp_border = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", scale=(self._cmp_w + 0.010, self._cmp_h + 0.010), color=color.rgba32(150, 108, 58, 240)),
            104,
        )
        self._cmp_bg = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", scale=(self._cmp_w, self._cmp_h), color=color.rgba32(52, 36, 24, 250)),
            105,
        )
        self._cmp_tag = _ui_layer(
            Text(parent=self._cmp_root, text="CURRENTLY EQUIPPED", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014), scale=0.46, color=color.rgb32(142, 224, 178), use_tags=False),
            106,
        )
        self._cmp_title = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036), scale=0.66, color=color.rgb32(246, 206, 108), use_tags=False),
            106,
        )
        self._cmp_cat = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062), scale=0.50, color=color.rgb32(201, 182, 140), use_tags=False),
            106,
        )
        self._cmp_body = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090), scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            106,
        )
        self._last_tip_key: str = ""
        self._last_cmp_key: str = ""
        self._tip_layers_raised: bool = False

    def _hide_tooltips(self) -> None:
        self._tip_root.enabled = False
        self._cmp_root.enabled = False

    def _show_item_tooltip(self, show_item: Any) -> None:
        """Render the same item card used by the shop/inventory (stats, affixes, requirements, price, Ctrl-compare)."""
        from ursina import color, mouse, window
        from assets.items import parse_item_rarity
        from ui.inventory_ui import (
            _is_ctrl_held,
            format_item_tooltip_lines,
            raise_tooltip_layers_once,
            split_unmet_lines,
        )

        raise_tooltip_layers_once(self)
        inv = self.player_inventory
        eq_item = None
        if inv is not None and not getattr(show_item, "equipped", False):
            try:
                eq_item = inv.get_equipped_for_item(show_item)
            except Exception:
                eq_item = None
        ctrl_held = _is_ctrl_held()
        rar = parse_item_rarity(getattr(show_item, "rarity", "common"))
        lines = format_item_tooltip_lines(
            show_item,
            price_label="Value",
            compare_hint=(eq_item is not None and not ctrl_held),
            owner_inventory=inv,
        )
        body_s = "\n".join(lines)
        sub_raw = getattr(show_item, "subtype", "")
        sub_lbl = f" > {sub_raw.replace('_', ' ').title()}" if sub_raw else ""
        cat_s = f"{rar.label} · {show_item.category.replace('_', ' ').title()}{sub_lbl}"
        tip_key = f"{show_item.item_id}|{body_s}"
        if self._last_tip_key != tip_key:
            self._last_tip_key = tip_key
            self._tip_title.text = show_item.name
            self._tip_title.color = color.rgb32(*rar.color_rgb)
            self._tip_border.color = color.rgba32(*rar.color_rgb, 235)
            self._tip_cat.text = cat_s
            self._tip_body.text, self._tip_body_red.text = split_unmet_lines(lines)
            n_lines = max(2, len(lines))
            self._tip_h = max(0.15, 0.088 + n_lines * 0.024)
            self._tip_border.scale = (self._tip_w + 0.010, self._tip_h + 0.010)
            self._tip_bg.scale = (self._tip_w, self._tip_h)
            self._tip_title.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018)
            self._tip_cat.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044)
            self._tip_body.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072)
            self._tip_body_red.position = self._tip_body.position

        mx, my = float(mouse.x), float(mouse.y)
        half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        tx = mx + self._tip_w * 0.5 + 0.026
        if tx + self._tip_w * 0.5 > half_screen_w - 0.015:
            tx = mx - self._tip_w * 0.5 - 0.026
        ty = max(-0.5 + 0.06 + self._tip_h * 0.5, min(0.5 - 0.065 - self._tip_h * 0.5, my - 0.015))
        self._tip_root.position = (tx, ty)
        self._tip_root.enabled = True

        if eq_item is not None and ctrl_held:
            eq_rar = parse_item_rarity(getattr(eq_item, "rarity", "common"))
            eq_lines = format_item_tooltip_lines(eq_item, price_label="Value", compare_hint=False)
            eq_body = "\n".join(eq_lines)
            eq_sub = getattr(eq_item, "subtype", "")
            eq_sub_lbl = f" > {eq_sub.replace('_', ' ').title()}" if eq_sub else ""
            eq_cat = f"{eq_rar.label} · {eq_item.category.replace('_', ' ').title()}{eq_sub_lbl} · Equipped"
            cmp_key = f"{eq_item.item_id}|{eq_item.name}|{eq_rar.id}|{eq_cat}|{eq_body}"
            if self._last_cmp_key != cmp_key:
                self._last_cmp_key = cmp_key
                self._cmp_title.text = eq_item.name
                self._cmp_title.color = color.rgb32(*eq_rar.color_rgb)
                self._cmp_border.color = color.rgba32(*eq_rar.color_rgb, 235)
                self._cmp_cat.text = eq_cat
                self._cmp_body.text = eq_body
                self._cmp_h = max(0.17, 0.106 + max(2, len(eq_lines)) * 0.024)
                self._cmp_border.scale = (self._cmp_w + 0.010, self._cmp_h + 0.010)
                self._cmp_bg.scale = (self._cmp_w, self._cmp_h)
                self._cmp_tag.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014)
                self._cmp_title.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036)
                self._cmp_cat.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062)
                self._cmp_body.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090)
            cx = tx + self._tip_w * 0.5 + self._cmp_w * 0.5 + 0.018
            if cx + self._cmp_w * 0.5 > half_screen_w - 0.015:
                cx = tx - self._tip_w * 0.5 - self._cmp_w * 0.5 - 0.018
            cy = ty + (self._tip_h - self._cmp_h) * 0.5
            cy = max(-0.5 + 0.06 + self._cmp_h * 0.5, min(0.5 - 0.065 - self._cmp_h * 0.5, cy))
            self._cmp_root.position = (cx, cy)
            self._cmp_root.enabled = True
        else:
            self._cmp_root.enabled = False

    def _build_grid(
        self,
        *,
        y_top: float,
        coords_out: list[tuple[float, float]],
        bgs_out: list[Any],
        qty_out: list[Any],
        bg_rgb: tuple[int, int, int],
    ) -> None:
        from ursina import Entity, Text, color

        grid_w = self._COLS * self._CELL + (self._COLS - 1) * self._GAP
        x0 = -grid_w * 0.5 + self._CELL * 0.5
        for row in range(self._ROWS):
            for col in range(self._COLS):
                sx = x0 + col * (self._CELL + self._GAP)
                sy = y_top - row * (self._CELL + self._GAP)
                _ui_layer(
                    Entity(
                        parent=self.root,
                        model="quad",
                        color=color.rgba32(42, 26, 16, 235),
                        scale=(self._CELL + 0.008, self._CELL + 0.008),
                        position=(sx, sy),
                    ),
                    81,
                )
                bg = _ui_layer(
                    Entity(
                        parent=self.root,
                        model="quad",
                        color=color.rgba32(bg_rgb[0], bg_rgb[1], bg_rgb[2], 242),
                        scale=(self._CELL, self._CELL),
                        position=(sx, sy),
                    ),
                    82,
                )
                qty = _ui_layer(
                    Text(
                        parent=self.root,
                        text="",
                        position=(sx + self._CELL * 0.42, sy - self._CELL * 0.34),
                        origin=(0.5, 0),
                        scale=0.46,
                        color=color.rgb32(255, 244, 198),
                    ),
                    94,
                )
                coords_out.append((sx, sy))
                bgs_out.append(bg)
                qty_out.append(qty)

    def _toggle_panel_lock(self) -> None:
        self.panel_locked = not self.panel_locked
        self._dragging_panel = False
        self._padlock_btn.set_locked(self.panel_locked)

    def open(self, session: ExplorerTradeSession) -> None:
        self.session = session
        self.is_open = True
        self._dragging_panel = False
        self.root.enabled = True
        self.refresh()

    def _clear_drag_offer_icon(self) -> None:
        if self._drag_offer_icon is not None:
            from ursina import destroy

            destroy(self._drag_offer_icon)
            self._drag_offer_icon = None
        self._drag_offer_idx = None
        self._drag_offer_active = False

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.session = None
        self._dragging_panel = False
        self._clear_drag_offer_icon()
        self.root.enabled = False
        self._hide_tooltips()
        if self.on_close is not None:
            self.on_close()

    def receive_from_player_slot(self, slot_idx: int) -> bool:
        """Called when the player right-clicks or double-clicks an item in their pack."""
        if not self.is_open or self.session is None:
            return False
        ok, msg = self.session.add_player_slot(slot_idx)
        if self.on_status is not None and not ok:
            self.on_status(msg)
        self.refresh()
        return True

    def is_pointer_over(self, pos: tuple[float, float] | None = None) -> bool:
        if not self.is_open:
            return False
        from ursina import mouse
        mx, my = (float(mouse.x), float(mouse.y)) if pos is None else (float(pos[0]), float(pos[1]))
        cx, cy = float(self.root.x), float(self.root.y)
        return (
            abs(mx - cx) <= (self._W * 0.5 + 0.008)
            and abs(my - cy) <= (self._H * 0.5 + 0.008)
        )

    def _clear_icons(self, icons: list[Any | None]) -> None:
        from ursina import destroy
        for i in range(len(icons)):
            if icons[i] is not None:
                destroy(icons[i])
                icons[i] = None

    def refresh(self) -> None:
        from ursina import color
        from ui.inventory_ui import _build_item_icon

        s = self.session
        if s is None:
            return
        self._title.text = f"Trade — {s.explorer_name}"
        self._explorer_label.text = f"{s.explorer_name}'s Offer"
        self._explorer_coin_text.text = format_copper(s.explorer_offer.copper) if s.explorer_offer.copper > 0 else ""
        self._player_coin_text.text = format_copper(s.player_offer.copper) if s.player_offer.copper > 0 else "0c"
        self._status_text.text = textwrap.fill(s.status_message, width=42) if s.status_message else ""

        # Repaint Explorer offer icons
        self._clear_icons(self._explorer_icons)
        for i in range(TRADE_GRID_SLOTS):
            self._explorer_qty_texts[i].text = ""
        for i, (_, item) in enumerate(s.explorer_offer.items[:TRADE_GRID_SLOTS]):
            sx, sy = self._explorer_slots_xy[i]
            ic = _build_item_icon(self.root, item.icon_key, bin_base=88, unmet=False)
            ic.position = (sx, sy + 0.004)
            self._explorer_icons[i] = ic
            if int(getattr(item, "quantity", 1)) > 1:
                self._explorer_qty_texts[i].text = str(item.quantity)

        # Repaint Player offer icons
        self._clear_icons(self._player_icons)
        for i in range(TRADE_GRID_SLOTS):
            self._player_qty_texts[i].text = ""
        for i, (_, item) in enumerate(s.player_offer.items[:TRADE_GRID_SLOTS]):
            sx, sy = self._player_slots_xy[i]
            ic = _build_item_icon(self.root, item.icon_key, bin_base=88, unmet=False)
            ic.position = (sx, sy + 0.004)
            self._player_icons[i] = ic
            if int(getattr(item, "quantity", 1)) > 1:
                self._player_qty_texts[i].text = str(item.quantity)

        if s.can_confirm():
            self._confirm_bg.color = color.rgba32(58, 118, 56, 248)
            self._confirm_text.color = color.rgb32(232, 255, 218)
        else:
            self._confirm_bg.color = color.rgba32(78, 60, 44, 215)
            self._confirm_text.color = color.rgb32(182, 166, 144)

    def update(self) -> None:
        if not self.is_open or self.session is None:
            return
        from ursina import mouse, window

        mx, my = float(mouse.x), float(mouse.y)
        left_down = bool(mouse.left)

        # Drag handling when unlocked via the padlock button
        if not self.panel_locked:
            if left_down and not self._was_mouse_left:
                if (
                    self.is_pointer_over((mx, my))
                    and not self._padlock_btn.is_pointer_over()
                    and not self._close_btn.is_pointer_over()
                ):
                    self._dragging_panel = True
                    self._drag_offset = (float(self.root.x) - mx, float(self.root.y) - my)
            elif not left_down:
                self._dragging_panel = False
            if self._dragging_panel and left_down:
                half_x = float(window.aspect_ratio) * 0.5
                nx = mx + self._drag_offset[0]
                ny = my + self._drag_offset[1]
                nx = max(-half_x + self._W * 0.5 + 0.01, min(half_x - self._W * 0.5 - 0.01, nx))
                ny = max(-0.5 + self._H * 0.5 + 0.01, min(0.5 - self._H * 0.5 - 0.01, ny))
                self.root.position = (nx, ny, 0.0)
        else:
            self._dragging_panel = False
            # Handle dragging an item out of Your Offer back to inventory
            if self._drag_offer_idx is not None:
                if left_down:
                    if not self._drag_offer_active:
                        dist = ((mx - self._drag_offer_start[0]) ** 2 + (my - self._drag_offer_start[1]) ** 2) ** 0.5
                        if dist >= 0.014 and self._drag_offer_idx < len(self.session.player_offer.items):
                            from ursina import camera
                            from ui.inventory_ui import _build_item_icon

                            _, drag_item = self.session.player_offer.items[self._drag_offer_idx]
                            self._drag_offer_icon = _build_item_icon(camera.ui, drag_item.icon_key, bin_base=106, unmet=False)
                            self._drag_offer_active = True
                    if self._drag_offer_active and self._drag_offer_icon is not None:
                        self._drag_offer_icon.position = (mx, my)
                else:
                    idx = self._drag_offer_idx
                    was_drag = self._drag_offer_active
                    self._clear_drag_offer_icon()
                    if was_drag and idx is not None and idx < len(self.session.player_offer.items):
                        # Dropped anywhere outside the Your Offer slot -> return to player's inventory
                        lx_rel, ly_rel = mx - float(self.root.x), my - float(self.root.y)
                        sx, sy = self._player_slots_xy[idx]
                        if abs(lx_rel - sx) > self._CELL * 0.5 or abs(ly_rel - sy) > self._CELL * 0.5:
                            self.session.remove_player_offer(idx)
                            self.refresh()
        self._was_mouse_left = left_down

        lx, ly = mx - float(self.root.x), my - float(self.root.y)
        hovered_item = None
        half = self._CELL * 0.5
        for i, (_, item) in enumerate(self.session.explorer_offer.items[:TRADE_GRID_SLOTS]):
            sx, sy = self._explorer_slots_xy[i]
            if abs(lx - sx) <= half and abs(ly - sy) <= half:
                hovered_item = (item, sx, sy)
                break
        if hovered_item is None:
            for i, (_, item) in enumerate(self.session.player_offer.items[:TRADE_GRID_SLOTS]):
                sx, sy = self._player_slots_xy[i]
                if abs(lx - sx) <= half and abs(ly - sy) <= half:
                    hovered_item = (item, sx, sy)
                    break
        if hovered_item is not None:
            self._show_item_tooltip(hovered_item[0])
        else:
            self._hide_tooltips()

    def handle_right_click(self) -> bool:
        """Right-clicking an item in Your Offer removes it back to the player's inventory."""
        if not self.is_open or self.session is None:
            return False
        from ursina import mouse

        mx, my = float(mouse.x), float(mouse.y)
        if not self.is_pointer_over((mx, my)):
            return False
        lx, ly = mx - float(self.root.x), my - float(self.root.y)
        half = self._CELL * 0.5
        for i in range(len(self.session.player_offer.items[:TRADE_GRID_SLOTS])):
            sx, sy = self._player_slots_xy[i]
            if abs(lx - sx) <= half and abs(ly - sy) <= half:
                self.session.remove_player_offer(i)
                self.refresh()
                return True
        return True

    def handle_click(self) -> bool:
        if not self.is_open or self.session is None:
            return False
        from ursina import mouse

        if self._close_btn.is_pointer_over():
            self.close()
            return True
        if self._padlock_btn.is_pointer_over():
            return True
        if not self.panel_locked:
            return True

        mx, my = float(mouse.x), float(mouse.y)
        lx, ly = mx - float(self.root.x), my - float(self.root.y)
        if not self.is_pointer_over((mx, my)):
            return False

        # Cancel button
        x0, x1, y0, y1 = self._cancel_bounds
        if x0 <= lx <= x1 and y0 <= ly <= y1:
            self.close()
            return True

        # Confirm button
        x0, x1, y0, y1 = self._confirm_bounds
        if x0 <= lx <= x1 and y0 <= ly <= y1:
            outcome, msg = self.session.player_press_confirm()
            if outcome == "completed":
                exp = self.session.explorer
                if self.on_trade_changed is not None:
                    self.on_trade_changed()
                if self.on_trade_outcome is not None:
                    self.on_trade_outcome(exp, outcome, msg)
                if self.on_status is not None:
                    self.on_status(msg)
                self.close()
            elif outcome == "declined":
                exp = self.session.explorer
                if self.on_trade_outcome is not None:
                    self.on_trade_outcome(exp, outcome, msg)
                self.refresh()
            else:
                if self.on_status is not None:
                    self.on_status(msg)
                self.refresh()
            return True

        # Coin buttons
        for lbl, delta, x0, x1, y0, y1, _ in self._coin_buttons:
            if x0 <= lx <= x1 and y0 <= ly <= y1:
                if lbl == "0c":
                    self.session.set_player_copper(0)
                else:
                    self.session.adjust_player_copper(delta)
                self.refresh()
                return True

        # Left-press on an item in Your Offer begins a drag (or removes on simple click release)
        half = self._CELL * 0.5
        for i in range(len(self.session.player_offer.items[:TRADE_GRID_SLOTS])):
            sx, sy = self._player_slots_xy[i]
            if abs(lx - sx) <= half and abs(ly - sy) <= half:
                self._drag_offer_idx = i
                self._drag_offer_start = (mx, my)
                self._drag_offer_active = False
                return True

        return True
