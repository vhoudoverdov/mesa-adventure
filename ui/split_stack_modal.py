"""Compact RPG-styled Stack Split modal matching `InventoryUI`'s visual language."""
from __future__ import annotations

from typing import Callable

from ursina import Entity, Text, camera, color, destroy, mouse

from core.inventory import Inventory, InventoryItem, SplitStackInput
from ui.inventory_ui import MODAL_LAYER_DELTA, _build_item_icon, _ui_layer, item_has_unmet_requirements, raise_ui_layers


class StackSplitModal:
    """Small RPG modal prompting the player to pick 0..N items from a stack.

    Supports both direct numeric typing (0-9, Backspace) and Up/Down arrow keys
    (plus clickable Down/Up buttons), strictly preventing any value outside 0..N.
    """

    _PANEL_W: float = 0.52
    _PANEL_H: float = 0.31

    def __init__(
        self,
        on_confirm: Callable[[Inventory, int, int], None] | None = None,
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self.is_open: bool = False
        self._source_inv: Inventory | None = None
        self._source_slot: int | None = None
        self._selector: SplitStackInput = SplitStackInput(0)
        self._icon_ent: Entity | None = None
        self._error_msg: str = ""
        self._caret_timer: float = 0.0

        self.root = Entity(parent=camera.ui, position=(0.0, 0.03), enabled=False)
        self._built: bool = False
        self._btn_specs: dict[str, tuple[float, float, float, float, Entity, tuple[int, int, int, int], tuple[int, int, int, int]]] = {}

    def _ensure_built(self) -> None:
        """Build the stack-split dialog (preview, number field, steppers and buttons) on first use."""
        if self._built:
            return
        self._built = True

        # Dim backdrop (clicks are absorbed by main.py while modal is open; no collider so it never blocks buttons)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, -0.03),
                scale=(2.8, 2.0),
                color=color.rgba32(8, 10, 16, 128),
            ),
            80,
        )
        # Bronze outer frame + dark RPG slate backing (matches InventoryUI exactly)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W + 0.014, self._PANEL_H + 0.014),
                color=color.rgba32(168, 132, 76, 242),
            ),
            81,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W, self._PANEL_H),
                color=color.rgba32(18, 20, 28, 248),
            ),
            82,
        )

        # Header
        self._title_txt = _ui_layer(
            Text(
                parent=self.root,
                text="SPLIT STACK",
                origin=(0, 0),
                position=(0.0, self._PANEL_H * 0.5 - 0.030),
                scale=0.82,
                color=color.rgb32(252, 220, 128),
                use_tags=False,
            ),
            85,
        )

        # Item preview slot box + item name & stack size
        self._icon_slot_pos: tuple[float, float] = (-0.185, 0.056)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=self._icon_slot_pos,
                scale=(0.072, 0.072),
                color=color.rgba32(96, 108, 134, 232),
            ),
            83,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=self._icon_slot_pos,
                scale=(0.064, 0.064),
                color=color.rgba32(28, 32, 44, 244),
            ),
            84,
        )
        self._item_name_txt = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(-0.5, 0),
                position=(-0.135, 0.070),
                scale=0.66,
                color=color.rgb32(246, 232, 186),
                use_tags=False,
            ),
            85,
        )
        self._prompt_txt = _ui_layer(
            Text(
                parent=self.root,
                text="Select amount (0 - 1):",
                origin=(-0.5, 0),
                position=(-0.135, 0.040),
                scale=0.56,
                color=color.rgb32(186, 198, 218),
                use_tags=False,
            ),
            85,
        )

        # Numeric text field + Down/Up arrow stepper buttons
        row_y = -0.022
        self._field_rect: tuple[float, float, float, float] = (0.0, row_y, 0.071, 0.031)
        self._num_border = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, row_y),
                scale=(0.142, 0.062),
                color=color.rgba32(216, 174, 86, 235),
            ),
            83,
        )
        self._num_bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, row_y),
                scale=(0.132, 0.052),
                color=color.rgba32(12, 14, 22, 246),
            ),
            84,
        )
        self._value_txt = _ui_layer(
            Text(
                parent=self.root,
                text="0",
                origin=(0, 0),
                position=(0.0, row_y),
                scale=1.08,
                color=color.rgb32(255, 236, 158),
                use_tags=False,
            ),
            86,
        )

        # Down (-) button
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(-0.106, row_y),
                scale=(0.054, 0.056),
                color=color.rgba32(96, 108, 134, 232),
            ),
            83,
        )
        self._down_btn = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(-0.106, row_y),
                scale=(0.048, 0.050),
                color=color.rgba32(34, 40, 56, 246),
            ),
            84,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="-",
                origin=(0, 0),
                position=(-0.106, row_y + 0.002),
                scale=1.10,
                color=color.rgb32(236, 240, 248),
                use_tags=False,
            ),
            86,
        )

        # Up (+) button
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.106, row_y),
                scale=(0.054, 0.056),
                color=color.rgba32(96, 108, 134, 232),
            ),
            83,
        )
        self._up_btn = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.106, row_y),
                scale=(0.048, 0.050),
                color=color.rgba32(34, 40, 56, 246),
            ),
            84,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="+",
                origin=(0, 0),
                position=(0.106, row_y + 0.002),
                scale=1.02,
                color=color.rgb32(236, 240, 248),
                use_tags=False,
            ),
            86,
        )

        # Action buttons (Select / Cancel)
        btn_y = -0.092
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(-0.088, btn_y),
                scale=(0.156, 0.048),
                color=color.rgba32(118, 214, 146, 232),
            ),
            83,
        )
        self._ok_btn = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(-0.088, btn_y),
                scale=(0.150, 0.042),
                color=color.rgba32(38, 96, 58, 246),
            ),
            84,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Select",
                origin=(0, 0),
                position=(-0.088, btn_y),
                scale=0.66,
                color=color.rgb32(242, 252, 244),
                use_tags=False,
            ),
            86,
        )

        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.088, btn_y),
                scale=(0.156, 0.048),
                color=color.rgba32(146, 86, 86, 232),
            ),
            83,
        )
        self._cancel_btn = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.088, btn_y),
                scale=(0.150, 0.042),
                color=color.rgba32(82, 36, 40, 246),
            ),
            84,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Cancel",
                origin=(0, 0),
                position=(0.088, btn_y),
                scale=0.66,
                color=color.rgb32(246, 232, 232),
                use_tags=False,
            ),
            86,
        )

        # Button hit-rects in local modal coordinates: (cx, cy, half_w, half_h, entity, base_rgba, hover_rgba)
        self._btn_specs = {
            "down":   (-0.106, row_y, 0.029, 0.030, self._down_btn,   (34, 40, 56, 246),  (56, 68, 94, 252)),
            "up":     (0.106,  row_y, 0.029, 0.030, self._up_btn,     (34, 40, 56, 246),  (56, 68, 94, 252)),
            "ok":     (-0.088, btn_y, 0.079, 0.025, self._ok_btn,     (38, 96, 58, 246),  (56, 134, 82, 252)),
            "cancel": (0.088,  btn_y, 0.079, 0.025, self._cancel_btn, (82, 36, 40, 246),  (118, 52, 56, 252)),
        }

        # Controls / validation hint footer
        self._hint_txt = _ui_layer(
            Text(
                parent=self.root,
                text="Type number or Up/Down arrows  |  Enter / Esc",
                origin=(0, 0),
                position=(0.0, -self._PANEL_H * 0.5 + 0.024),
                scale=0.48,
                color=color.rgb32(152, 166, 190),
                use_tags=False,
            ),
            85,
        )
        # Draw the whole dialog above the inventory, shop and mercenary windows.
        raise_ui_layers(self.root, MODAL_LAYER_DELTA)

    def _clear_icon(self) -> None:
        if self._icon_ent is not None:
            destroy(self._icon_ent)
            self._icon_ent = None

    def open(self, source_inv: Inventory, source_slot: int, item: InventoryItem) -> None:
        """Open the modal for `item` at `(source_inv, source_slot)`."""
        self._ensure_built()
        max_qty = max(1, int(getattr(item, "quantity", 1)))
        self._source_inv = source_inv
        self._source_slot = source_slot
        self._selector = SplitStackInput(max_amount=max_qty)
        self._error_msg = ""
        self._caret_timer = 0.0
        self.is_open = True
        self.root.enabled = True

        self._clear_icon()
        self._icon_ent = _build_item_icon(
            self.root, item.icon_key, bin_base=85 + MODAL_LAYER_DELTA, unmet=item_has_unmet_requirements(item, source_inv)
        )
        self._icon_ent.position = self._icon_slot_pos
        self._icon_ent.scale = (0.76, 0.76, 1.0)

        self._item_name_txt.text = f"{item.name}  (x{max_qty})"
        self._prompt_txt.text = f"Select amount (0 - {max_qty}):"
        self.refresh()

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self._source_inv = None
        self._source_slot = None
        self._error_msg = ""
        self._selector.blur()
        self._clear_icon()

    def cancel(self) -> None:
        if not self.is_open:
            return
        self.close()
        if self._on_cancel is not None:
            self._on_cancel()

    def _confirm(self) -> bool:
        if not self.is_open or self._source_inv is None or self._source_slot is None:
            return False
        ok, amount, err = self._selector.try_confirm()
        if not ok or amount is None:
            self._error_msg = err
            self.refresh()
            return False
        src_inv = self._source_inv
        src_slot = self._source_slot
        self.close()
        if self._on_confirm is not None:
            self._on_confirm(src_inv, src_slot, amount)
        return True

    def _on_click_up(self) -> None:
        if not self.is_open:
            return
        self._selector.blur()
        self._selector.step_up()
        self._error_msg = ""
        self.refresh()

    def _on_click_down(self) -> None:
        if not self.is_open:
            return
        self._selector.blur()
        self._selector.step_down()
        self._error_msg = ""
        self.refresh()

    def _is_in_field(self, mx: float, my: float) -> bool:
        lx = mx - float(self.root.x)
        ly = my - float(self.root.y)
        cx, cy, hw, hh = self._field_rect
        return abs(lx - cx) <= hw and abs(ly - cy) <= hh

    def refresh(self) -> None:
        caret = "|" if (self._selector.focused and int(self._caret_timer * 2.0) % 2 == 0) else ""
        self._value_txt.text = f"{self._selector.display_text}{caret}"
        if self._error_msg:
            self._num_border.color = color.rgba32(246, 118, 108, 250)
            self._num_bg.color = color.rgba32(34, 14, 18, 248)
            self._hint_txt.text = self._error_msg
            self._hint_txt.color = color.rgb32(246, 146, 132)
        elif self._selector.focused:
            self._num_border.color = color.rgba32(142, 212, 248, 255)
            self._num_bg.color = color.rgba32(18, 24, 38, 250)
            self._hint_txt.text = f"Typing amount (0-{self._selector.max_amount})  |  Click Select or Enter"
            self._hint_txt.color = color.rgb32(168, 218, 248)
        else:
            self._num_border.color = color.rgba32(216, 174, 86, 235)
            self._num_bg.color = color.rgba32(12, 14, 22, 246)
            self._hint_txt.text = f"Click number to type  |  Up/Down arrows  |  Select / Cancel"
            self._hint_txt.color = color.rgb32(152, 166, 190)

    def _button_at(self, mx: float, my: float) -> str | None:
        lx = mx - float(self.root.x)
        ly = my - float(self.root.y)
        for name, (cx, cy, hw, hh, _ent, _base, _hov) in self._btn_specs.items():
            if abs(lx - cx) <= hw and abs(ly - cy) <= hh:
                return name
        return None

    def click_at(self, mx: float, my: float) -> bool:
        """Process a left-click at screen-UI coordinates `(mx, my)`."""
        if not self.is_open:
            return False
        if self._is_in_field(mx, my):
            self._selector.focus()
            self._caret_timer = 0.0
            self._error_msg = ""
            self.refresh()
            return True
        hit = self._button_at(mx, my)
        if hit == "down":
            self._on_click_down()
            return True
        if hit == "up":
            self._on_click_up()
            return True
        if hit == "ok":
            self._confirm()
            return True
        if hit == "cancel":
            self.cancel()
            return True
        if self._selector.focused:
            self._selector.blur()
            self.refresh()
        return False

    def update(self, dt: float = 0.016) -> None:
        if not self.is_open:
            return
        hov = self._button_at(float(mouse.x), float(mouse.y))
        for name, (_cx, _cy, _hw, _hh, ent, base_rgba, hov_rgba) in self._btn_specs.items():
            ent.color = color.rgba32(*(hov_rgba if name == hov else base_rgba))
        if self._selector.focused:
            prev_phase = int(self._caret_timer * 2.0) % 2
            self._caret_timer += max(0.0, dt)
            if int(self._caret_timer * 2.0) % 2 != prev_phase:
                self.refresh()

    def handle_input(self, key: str) -> bool:
        """Handle mouse clicks and keyboard input while the modal is open; returns True to consume."""
        if not self.is_open:
            return False
        if key in ("left mouse down", "double click"):
            self.click_at(float(mouse.x), float(mouse.y))
            return True
        res = self._selector.handle_key(key)
        if res == "confirm":
            self._confirm()
            return True
        if res == "cancel":
            self.cancel()
            return True
        if res == "changed":
            self._error_msg = ""
            self._caret_timer = 0.0
            self.refresh()
            return True
        return True
