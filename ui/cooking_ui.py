"""Campfire Cooking window: five inventory-style slots fed from the pack with fish and herbs.

Flow (opened with `[F]` at a campfire):
  * Drag a fish/herb from the Inventory onto the window (or right-click it in the pack) to add 1 unit.
  * Click a cooking slot to return its whole stack; right-click it to return 1 unit.
  * `Cook` consumes the placed ingredients and produces dishes (or ruined food).
  * `Cancel` / `Esc` / leaving the zone returns every placed ingredient to the pack.
Pure game logic lives in `assets/professions/cooking.py`; this module only owns the widgets and the transfers.
"""
from __future__ import annotations

from typing import Callable

from ursina import Entity, Text, camera, color, destroy, mouse, window

from assets.professions.cooking import (
    MAX_COOK_SLOTS,
    cook,
    cook_success_chance,
    masterwork_chance,
    match_recipe,
    species_id_from_item_id,
)
from core.inventory import Inventory, InventoryItem
from ui.inventory_ui import _build_item_icon, _ui_layer
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton


class CookingUI:
    is_open: bool = False

    _PANEL_POS: tuple[float, float] = (-0.30, 0.04)
    _PANEL_W: float = 0.56
    _PANEL_H: float = 0.62
    _SLOT_SZ: float = 0.088
    _SLOT_STEP: float = 0.100
    _SLOT_Y: float = 0.10
    _BTN_Y: float = -0.235
    _BTN_W: float = 0.22
    _BTN_H: float = 0.064
    _BTN_DX: float = 0.13

    def __init__(
        self,
        profile,
        on_inventory_changed: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_closed: Callable[[], None] | None = None,
    ) -> None:
        self.profile = profile
        self._on_inventory_changed = on_inventory_changed
        self._on_status = on_status
        self._on_closed = on_closed
        self.slots: list[InventoryItem | None] = [None] * MAX_COOK_SLOTS
        self._icons: list[Entity | None] = [None] * MAX_COOK_SLOTS
        self.last_result_text: str = ""
        self._hover: int | None = None

        self.root = Entity(parent=camera.ui, position=self._PANEL_POS, enabled=False)
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._panel_drag_offset: tuple[float, float] = (0.0, 0.0)
        self._unlock_frame = _ui_layer(
            Entity(parent=self.root, model="quad", scale=(self._PANEL_W + 0.024, self._PANEL_H + 0.024), color=color.rgba32(252, 206, 76, 235), enabled=False),
            98,
        )
        _ui_layer(Entity(parent=self.root, model="quad", scale=(self._PANEL_W + 0.012, self._PANEL_H + 0.012), color=color.rgba32(214, 150, 66, 235)), 100)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(self._PANEL_W, self._PANEL_H), color=color.rgba32(26, 20, 18, 238)), 101)
        self._title = _ui_layer(Text(parent=self.root, text="CAMPFIRE COOKING", origin=(0, 0), position=(0.0, 0.272), scale=1.05, color=color.rgb32(255, 214, 120), use_tags=False), 140)
        self._sub = _ui_layer(
            Text(
                parent=self.root,
                text="Place fish and herbs here",
                origin=(0, 0),
                position=(0.0, 0.232),
                scale=0.62,
                color=color.rgb32(196, 180, 160),
                use_tags=False,
            ),
            140,
        )

        self._slot_centers: list[tuple[float, float]] = []
        self._slot_bgs: list[Entity] = []
        self._slot_qty: list[Text] = []
        x0 = -(MAX_COOK_SLOTS - 1) * 0.5 * self._SLOT_STEP
        for i in range(MAX_COOK_SLOTS):
            sx = x0 + i * self._SLOT_STEP
            self._slot_centers.append((sx, self._SLOT_Y))
            _ui_layer(Entity(parent=self.root, model="quad", position=(sx, self._SLOT_Y), scale=(self._SLOT_SZ + 0.008, self._SLOT_SZ + 0.008), color=color.rgb32(96, 70, 44)), 110)
            bg = _ui_layer(Entity(parent=self.root, model="quad", position=(sx, self._SLOT_Y), scale=(self._SLOT_SZ, self._SLOT_SZ), color=color.rgb32(46, 36, 30)), 112)
            self._slot_bgs.append(bg)
            self._slot_qty.append(
                _ui_layer(Text(parent=self.root, text="", origin=(0.5, -0.5), position=(sx + 0.040, self._SLOT_Y - 0.040), scale=0.72, color=color.white, use_tags=False), 150)
            )

        self._name_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, 0.020), scale=0.72, color=color.rgb32(236, 226, 206), use_tags=False), 140)
        self._recipe_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.040), scale=0.78, color=color.rgb32(255, 232, 160), use_tags=False), 140)
        self._chance_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.090), scale=0.70, color=color.rgb32(176, 214, 176), use_tags=False), 140)
        self._level_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.140), scale=0.66, color=color.rgb32(176, 186, 206), use_tags=False), 140)
        self._result_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.185), scale=0.72, color=color.rgb32(255, 244, 196), use_tags=False), 140)

        self._btn_cook_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(-self._BTN_DX, self._BTN_Y), scale=(self._BTN_W, self._BTN_H), color=color.rgb32(170, 84, 36)), 112)
        _ui_layer(Text(parent=self.root, text="COOK", origin=(0, 0), position=(-self._BTN_DX, self._BTN_Y), scale=0.95, color=color.rgb32(255, 244, 214), use_tags=False), 150)
        self._btn_cancel_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(self._BTN_DX, self._BTN_Y), scale=(self._BTN_W, self._BTN_H), color=color.rgb32(70, 62, 70)), 112)
        _ui_layer(Text(parent=self.root, text="CANCEL", origin=(0, 0), position=(self._BTN_DX, self._BTN_Y), scale=0.95, color=color.rgb32(230, 226, 236), use_tags=False), 150)
        _ui_layer(
            Text(parent=self.root, text="[Esc / F] Cancel  -  unused ingredients return to your pack", origin=(0, 0), position=(0.0, -0.288), scale=0.58, color=color.rgb32(150, 140, 128), use_tags=False),
            140,
        )

        self._lock_pos = (self._PANEL_W * 0.5 - 0.068, self._PANEL_H * 0.5 - 0.044)
        self._close_btn = CloseToggleButton(
            parent=self.root, position=(self._PANEL_W * 0.5 - 0.036, self._PANEL_H * 0.5 - 0.044), on_click=self.close, size=0.026, base_order=150
        )
        self._lock_btn = PadlockToggleButton(parent=self.root, position=self._lock_pos, on_click=self.toggle_lock, size=0.026, base_order=150, locked=True)

    def toggle_lock(self) -> bool:
        """Toggle whether the window is locked in place or draggable."""
        self.panel_locked = not self.panel_locked
        self._unlock_frame.enabled = not self.panel_locked
        if self.panel_locked:
            self._dragging_panel = False
        self._lock_btn.set_locked(self.panel_locked)
        return self.panel_locked

    # ------------------------------------------------------------------ helpers
    @property
    def inventory(self) -> Inventory:
        return self.profile.inventory

    def _say(self, msg: str) -> None:
        if self._on_status is not None:
            self._on_status(msg)

    def _changed(self) -> None:
        if self._on_inventory_changed is not None:
            self._on_inventory_changed()

    def contents(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for it in self.slots:
            if it is None:
                continue
            sid = species_id_from_item_id(it.item_id)
            if sid is not None:
                out[sid] = out.get(sid, 0) + int(it.quantity)
        return out

    def is_pointer_over(self) -> bool:
        if not self.is_open:
            return False
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        return abs(mx) <= self._PANEL_W * 0.5 and abs(my) <= self._PANEL_H * 0.5

    def _slot_at_cursor(self) -> int | None:
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        half = self._SLOT_SZ * 0.5 + 0.004
        for idx, (sx, sy) in enumerate(self._slot_centers):
            if abs(mx - sx) <= half and abs(my - sy) <= half:
                return idx
        return None

    def _over_button(self, bx: float) -> bool:
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        return abs(mx - bx) <= self._BTN_W * 0.5 and abs(my - self._BTN_Y) <= self._BTN_H * 0.5

    # ------------------------------------------------------------------ open / close
    def open(self) -> None:
        self.is_open = True
        self.last_result_text = ""
        self.root.enabled = True
        self.refresh()

    def close(self) -> None:
        """Return every placed ingredient to the pack and hide the window."""
        if not self.is_open and not any(s is not None for s in self.slots):
            return
        self.return_all()
        self.is_open = False
        self.root.enabled = False
        if self._on_closed is not None:
            self._on_closed()

    cancel = close

    def return_all(self) -> None:
        returned = False
        for i in range(MAX_COOK_SLOTS):
            returned |= self._return_slot(i, all_units=True, quiet=True)
        if returned:
            self._changed()
        self.refresh()

    # ------------------------------------------------------------------ transfers
    def receive_from_player_slot(self, inv_slot_idx: int) -> bool:
        """Move 1 unit of a pack ingredient into the cooking slots (drag-drop or right-click)."""
        item = self.inventory.get_slot(inv_slot_idx)
        if item is None:
            return False
        if species_id_from_item_id(item.item_id) is None:
            self._say("Only fish and herbs can be cooked.")
            return False
        target = next((i for i, s in enumerate(self.slots) if s is not None and s.item_id == item.item_id), None)
        if target is None:
            target = next((i for i, s in enumerate(self.slots) if s is None), None)
        if target is None:
            self._say("All five cooking slots are full.")
            return False
        placed = self.slots[target]
        if placed is not None and placed.quantity >= 99:
            return False
        ok, _msg, consumed = self._take_one(inv_slot_idx)
        if not ok or consumed is None:
            return False
        if placed is None:
            self.slots[target] = consumed
        else:
            placed.quantity += 1
        self._changed()
        self.refresh()
        return True

    def _take_one(self, inv_slot_idx: int) -> tuple[bool, str, InventoryItem | None]:
        item = self.inventory.get_slot(inv_slot_idx)
        if item is None:
            return False, "No item.", None
        taken = InventoryItem.from_dict(item.to_dict())
        taken.quantity = 1
        taken.equipped = False
        if item.quantity > 1:
            item.quantity -= 1
        else:
            self.inventory.active_bag.remove(inv_slot_idx)
        return True, "", taken

    def _return_slot(self, idx: int, all_units: bool, quiet: bool = False) -> bool:
        it = self.slots[idx]
        if it is None:
            return False
        amount = it.quantity if all_units else 1
        back = InventoryItem.from_dict(it.to_dict())
        back.quantity = amount
        self.inventory.add_item(back)
        it.quantity -= amount
        if it.quantity <= 0:
            self.slots[idx] = None
        if not quiet:
            self._changed()
            self.refresh()
        return True

    # ------------------------------------------------------------------ input
    def handle_click(self) -> bool:
        """Handle a left click; returns True when the click was consumed by this window."""
        if not self.is_open:
            return False
        if self._close_btn.is_pointer_over() or self._lock_btn.is_pointer_over():
            return True  # handled by the icon's own on_click
        idx = self._slot_at_cursor()
        if idx is not None:
            self._return_slot(idx, all_units=True)
            return True
        if self._over_button(-self._BTN_DX):
            self.do_cook()
            return True
        if self._over_button(self._BTN_DX):
            self.close()
            return True
        return self.is_pointer_over()

    def handle_right_click(self) -> bool:
        if not self.is_open:
            return False
        idx = self._slot_at_cursor()
        if idx is not None:
            self._return_slot(idx, all_units=False)
            return True
        return False

    # ------------------------------------------------------------------ cooking
    def do_cook(self) -> None:
        contents = self.contents()
        if not contents:
            self.last_result_text = "Place some fish and herbs first."
            self.refresh()
            return
        res = cook(self.profile, contents)
        # Ingredients are consumed no matter the outcome.
        self.slots = [None] * MAX_COOK_SLOTS

        from assets.items import make_inventory_item

        lost = 0
        if res.dish is None:
            self.last_result_text = "That combination makes an inedible mess - ingredients ruined."
        else:
            for item_id, n in ((res.dish.item_id, res.normal), (res.dish.masterwork_item_id, res.masterwork)):
                if n > 0 and self.inventory.add_item(make_inventory_item(item_id, quantity=n)) is None:
                    lost += n
            parts: list[str] = []
            if res.normal:
                parts.append(f"{res.normal}x {res.dish.name}")
            if res.masterwork:
                parts.append(f"{res.masterwork}x {res.dish.masterwork_name}!")
            if res.failed:
                parts.append(f"{res.failed} burnt")
            self.last_result_text = "Cooked: " + ", ".join(parts) + f"  (+{res.xp_gained} XP)"
            if lost:
                self.last_result_text += f"  [{lost} lost - pack full]"
        if res.leveled_up:
            self.last_result_text += f"  LEVEL UP! Cooking Lv.{res.new_level}"
        self._say(self.last_result_text)
        self._changed()
        self.refresh()

    # ------------------------------------------------------------------ view
    def refresh(self) -> None:
        for i in range(MAX_COOK_SLOTS):
            if self._icons[i] is not None:
                destroy(self._icons[i])
                self._icons[i] = None
            it = self.slots[i]
            if it is not None:
                holder = Entity(parent=self.root, position=self._slot_centers[i])
                _build_item_icon(holder, it.icon_key, bin_base=120)
                self._icons[i] = holder
            self._slot_qty[i].text = str(it.quantity) if it is not None and it.quantity > 1 else ""

        prof = self.profile.get_profession("cooking")
        self._level_line.text = f"Cooking Lv.{prof.level}   XP {prof.xp}/{prof.next_level_xp}"
        contents = self.contents()
        matched = match_recipe(contents) if contents else None
        if not contents:
            self._recipe_line.text = "Add ingredients to begin"
            self._chance_line.text = ""
        elif matched is None:
            # One ingredient type (however many units) is not a recipe yet; only mixes can be "unknown".
            self._recipe_line.text = "Unknown recipe - cooking it will ruin the food" if len(contents) > 1 else "Add another ingredient"
            self._chance_line.text = ""
        else:
            dish, k = matched
            rec = self.profile.get_record(dish.id)
            known = rec.discovered
            self._recipe_line.text = (f"Recipe: {dish.name}" if known else "Recipe: ??? (new dish)") + (f"  x{k}" if k > 1 else "")
            lv = prof.level
            self._chance_line.text = (
                f"Success {cook_success_chance(lv, dish) * 100:.0f}%   Masterwork {masterwork_chance(lv, dish) * 100:.0f}%"
                f"   (Masterwork needs Lv.{dish.min_level})"
            )
        self._result_line.text = self.last_result_text
        self._name_line.text = ""

    def update(self, dt: float = 0.0) -> None:
        if not self.is_open:
            self._dragging_panel = False
            return
        self._update_drag()
        hov = self._slot_at_cursor()
        for i, bg in enumerate(self._slot_bgs):
            bg.color = color.rgb32(74, 58, 44) if i == hov else color.rgb32(46, 36, 30)
        if hov is not None and self.slots[hov] is not None:
            it = self.slots[hov]
            self._name_line.text = f"{it.name} x{it.quantity}"
        else:
            self._name_line.text = ""
        self._btn_cook_bg.color = color.rgb32(206, 104, 46) if self._over_button(-self._BTN_DX) else color.rgb32(170, 84, 36)
        self._btn_cancel_bg.color = color.rgb32(98, 88, 98) if self._over_button(self._BTN_DX) else color.rgb32(70, 62, 70)

    def _update_drag(self) -> None:
        if self.panel_locked or not mouse.left:
            self._dragging_panel = False
            return
        mx, my = float(mouse.position.x), float(mouse.position.y)
        if not self._dragging_panel:
            if self.is_pointer_over() and not (self._close_btn.is_pointer_over() or self._lock_btn.is_pointer_over()):
                self._dragging_panel = True
                self._panel_drag_offset = (float(self.root.x) - mx, float(self.root.y) - my)
        if self._dragging_panel:
            ar = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
            max_x = max(0.25, ar * 0.5 - self._PANEL_W * 0.5 - 0.02)
            max_y = max(0.08, 0.5 - self._PANEL_H * 0.5 - 0.02)
            self.root.x = max(-max_x, min(max_x, mx + self._panel_drag_offset[0]))
            self.root.y = max(-max_y, min(max_y, my + self._panel_drag_offset[1]))
