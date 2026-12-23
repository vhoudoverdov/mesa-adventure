"""Action bar HUD: five hotkey slots (keys 1-5) for learned spells and consumable items.

The bar owns spell dragging (from the spellbook) and dragging between its own slots; items dragged
from the pack arrive through `drop_item`:
  * a spell or item released over a slot goes there, locked or not;
  * pressing and releasing a slot without moving uses it;
  * right-clicking a spell aims it instead (`main._aim_action_slot`);
  * only while unlocked: dragging slot to slot swaps them, dragging a slot off the bar clears it,
    and dragging the grip, frame or an empty slot moves the bar.
The slot contents live in `core.action_bar.ActionBar`; the X hides the bar until the spellbook is opened again.
"""
from __future__ import annotations

from ursina import Entity, Text, camera, color, destroy, mouse, window

from assets.items import get_item
from core.action_bar import ACTION_SLOTS, ITEM, SPELL, ActionBar, is_bar_item, item_key
from core.spellbook import Spellbook, magic_required
from ui.inventory_ui import _build_item_icon
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton
from ui.spell_art import spell_texture
from ui.theme import INK, LEATHER, PARCHMENT, TRIM_BRONZE, TRIM_GOLD, rgb, rgba
from ui.theme import ui_layer as _ui_layer

_SLOT: float = 0.052
_STEP: float = 0.058
_GRIP_W: float = 0.022
_DRAG_THRESHOLD: float = 0.012
PANEL_W: float = _GRIP_W + ACTION_SLOTS * _STEP + 0.042
PANEL_H: float = 0.066


def _make_icon(parent: Entity, key: str, order: int) -> Entity:
    """The 2D icon for a slot key, sized for a bar slot."""
    holder = Entity(parent=parent)
    if key.startswith(SPELL):
        _ui_layer(Entity(parent=holder, model="quad", scale=(0.044, 0.044), texture=spell_texture(key[len(SPELL):])), order + 1)
    else:
        item = get_item(key[len(ITEM):])
        if item is not None:
            holder.scale = 0.6
            _build_item_icon(holder, item.icon_key, bin_base=order)
    return holder


class SpellBarUI:
    DEFAULT_POS: tuple[float, float] = (0.0, -0.383)

    def __init__(self, parent: Entity, *, on_cast=None, on_changed=None) -> None:
        self._on_cast = on_cast
        self._on_changed = on_changed
        self._book: Spellbook | None = None
        self._bar: ActionBar | None = None
        self._magic: int = 0
        self._signature: tuple = ()
        self.locked: bool = True
        self.drag_key: str = ""  # slot key being dragged, from the book or from a slot
        self.drag_from: int | None = None  # source slot, or None when dragged from the book
        self._press_at: tuple[float, float] = (0.0, 0.0)
        self._moved: bool = False
        self._panel_offset: tuple[float, float] | None = None

        self.root = Entity(parent=parent, position=(self.DEFAULT_POS[0], self.DEFAULT_POS[1], 0.0))
        self._unlock_frame = self._quad(158, (0, 0, -0.40), (PANEL_W + 0.012, PANEL_H + 0.012), color.rgba32(246, 196, 82, 226))
        self._unlock_frame.enabled = False
        self._quad(160, (0, 0, -0.41), (PANEL_W, PANEL_H), rgba(LEATHER, 250))
        left = -PANEL_W * 0.5
        for i in range(3):
            self._quad(162, (left + 0.012, 0.010 - i * 0.010, -0.42), (0.010, 0.003), rgba(TRIM_BRONZE, 220))

        self._slots: list[dict] = []
        for i in range(ACTION_SLOTS):
            x = left + _GRIP_W + _STEP * (i + 0.5)
            self._quad(161, (x, 0, -0.415), (_SLOT + 0.004, _SLOT + 0.004), rgba(TRIM_BRONZE, 220))
            self._quad(162, (x, 0, -0.42), (_SLOT, _SLOT), rgba(PARCHMENT, 245))
            self._slots.append(
                {
                    "x": x,
                    "art": None,
                    "art_key": "",
                    "dim": self._quad(186, (x, 0, -0.435), (_SLOT, _SLOT), rgba(PARCHMENT, 165)),
                    "key": self._text(188, (x - 0.021, 0.019, -0.44), 0.55, str(i + 1)),
                    "uses": self._text(188, (x + 0.015, -0.019, -0.44), 0.50),
                    "wait": self._text(188, (x, 0, -0.44), 0.75),
                }
            )
        bx = PANEL_W * 0.5 - 0.019
        self._close_btn = CloseToggleButton(parent=self.root, position=(bx, 0.015, -0.44), on_click=self.hide, size=0.024, base_order=168)
        self._lock_btn = PadlockToggleButton(
            parent=self.root, position=(bx, -0.015, -0.44), on_click=self.toggle_lock, size=0.024, base_order=168, locked=True
        )
        for slot in self._slots:
            slot["dim"].enabled = False
        self._ghost = Entity(parent=camera.ui, enabled=False)
        self._ghost_art: Entity | None = None
        self._ghost_key: str = ""

    def _quad(self, order: int, position, scale, col) -> Entity:
        return _ui_layer(Entity(parent=self.root, model="quad", position=position, scale=scale, color=col), order)

    def _text(self, order: int, position, scale: float, text: str = "") -> Text:
        return _ui_layer(
            Text(parent=self.root, text=text, origin=(0, 0), position=position, scale=scale, color=rgb(INK), use_tags=False), order
        )

    # --- state ------------------------------------------------------------------------------------
    @property
    def visible(self) -> bool:
        return bool(self.root.enabled)

    @property
    def top(self) -> float:
        return float(self.root.y) + PANEL_H * 0.5

    def hide(self) -> None:
        if self._bar is not None:
            self._bar.hidden = True
        self.cancel_drag()
        self.root.enabled = False
        self._changed()

    def toggle_lock(self) -> bool:
        self.locked = not self.locked
        if self.locked:
            self._panel_offset = None
        self._unlock_frame.enabled = not self.locked
        self._lock_btn.set_locked(self.locked)
        return self.locked

    def cancel_drag(self) -> None:
        self.drag_key, self.drag_from, self._panel_offset, self._moved = "", None, None, False
        self._ghost.enabled = False

    def _changed(self) -> None:
        if self._on_changed is not None:
            self._on_changed()

    # --- hit testing ------------------------------------------------------------------------------
    def _local(self, mx: float, my: float) -> tuple[float, float]:
        return mx - float(self.root.x), my - float(self.root.y)

    def is_over(self, mx: float, my: float) -> bool:
        lx, ly = self._local(mx, my)
        return self.visible and abs(lx) <= PANEL_W * 0.5 and abs(ly) <= PANEL_H * 0.5

    def is_pointer_over(self) -> bool:
        return self.is_over(float(mouse.x), float(mouse.y))

    def slot_at(self, mx: float, my: float) -> int | None:
        if not self.is_over(mx, my):
            return None
        lx = self._local(mx, my)[0]
        for i, slot in enumerate(self._slots):
            if abs(lx - slot["x"]) <= _STEP * 0.5:
                return i
        return None

    # --- dragging ---------------------------------------------------------------------------------
    def press(self, mx: float | None = None, my: float | None = None) -> bool:
        """Start a press on the bar. Returns True when the click belongs to the bar."""
        mx, my = (float(mouse.x) if mx is None else mx), (float(mouse.y) if my is None else my)
        if self._bar is None or not self.is_over(mx, my):
            return False
        if self._local(mx, my)[0] > PANEL_W * 0.5 - 0.038:
            return True  # the X / padlock buttons handle their own clicks
        slot = self.slot_at(mx, my)
        key = self._bar.slots[slot] if slot is not None else ""
        self._press_at, self._moved = (mx, my), False
        if key:
            self.drag_key, self.drag_from = key, slot
        elif not self.locked:
            self._panel_offset = (float(self.root.x) - mx, float(self.root.y) - my)
        return True

    def begin_drag(self, spell_id: str) -> None:
        """Pick up a spell from the spellbook."""
        self.drag_key, self.drag_from, self._moved = f"{SPELL}{spell_id}", None, True
        self._press_at = (float(mouse.x), float(mouse.y))

    def drop_item(self, item: object, mx: float | None = None, my: float | None = None) -> bool:
        """Put a pack item released at the pointer on the slot there. False leaves the item alone."""
        mx, my = (float(mouse.x) if mx is None else mx), (float(mouse.y) if my is None else my)
        slot = self.slot_at(mx, my)
        if slot is None or self._bar is None or not is_bar_item(item):
            return False
        self._bar.assign(slot, item_key(item.item_id))
        self._changed()
        return True

    def move(self, mx: float, my: float) -> None:
        if self._panel_offset is not None:
            half_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
            limit_x = half_w - PANEL_W * 0.5 - 0.012
            limit_y = 0.5 - PANEL_H * 0.5 - 0.010
            self.root.x = max(-limit_x, min(limit_x, mx + self._panel_offset[0]))
            self.root.y = max(-limit_y, min(limit_y, my + self._panel_offset[1]))
            return
        if not self.drag_key or (self.locked and self.drag_from is not None):
            return  # a locked bar keeps its spells put
        if abs(mx - self._press_at[0]) > _DRAG_THRESHOLD or abs(my - self._press_at[1]) > _DRAG_THRESHOLD:
            self._moved = True
        if self._moved:
            if self._ghost_key != self.drag_key:
                if self._ghost_art is not None:
                    destroy(self._ghost_art)
                self._ghost_art, self._ghost_key = _make_icon(self._ghost, self.drag_key, 195), self.drag_key
            self._ghost.position = (mx, my, -0.60)
            self._ghost.enabled = True

    def release(self, mx: float, my: float) -> None:
        moved_panel = self._panel_offset is not None
        key, source, moved = self.drag_key, self.drag_from, self._moved
        self.cancel_drag()
        if moved_panel:
            self._changed()
            return
        if not key or self._bar is None:
            return
        target = self.slot_at(mx, my)
        if source is None:
            if target is not None and self._bar.assign(target, key):
                self._changed()
        elif not moved:
            if target == source and self._on_cast is not None:
                self._on_cast(source)
        elif target is not None:
            self._bar.swap(source, target)
            self._changed()
        elif not self.is_over(mx, my):
            self._bar.clear(source)
            self._changed()

    # --- per frame --------------------------------------------------------------------------------
    def update(
        self,
        bar: ActionBar,
        book: Spellbook,
        magic: int,
        *,
        inventory=None,
        cooldown_left=None,
        show_hud: bool = True,
    ) -> None:
        self._bar, self._book, self._magic = bar, book, int(magic)
        self.root.enabled = show_hud and not bar.hidden
        if self.drag_key or self._panel_offset is not None:
            if not show_hud:
                self.cancel_drag()
            else:
                mx, my = float(mouse.x), float(mouse.y)
                self.move(mx, my)
                if not mouse.left:
                    self.release(mx, my)
        if self.root.enabled:
            self.refresh(inventory, cooldown_left)

    def _slot_state(self, key: str, inventory, cooldown_left) -> tuple:
        """`(key, count shown, usable, seconds still cooling down)`."""
        if key.startswith(SPELL):
            sid = key[len(SPELL):]
            entry = self._book.entry(sid)
            if entry is None:
                return ("", "", False, 0)
            return (key, str(entry.charges), entry.charges > 0 and self._magic >= magic_required(sid), 0)
        if key.startswith(ITEM):
            item_id = key[len(ITEM):]
            held = inventory.active_bag.slots if inventory is not None else ()
            count = sum(it.quantity for it in held if it is not None and it.item_id == item_id)
            group = getattr(get_item(item_id), "potion_cooldown", None)
            left = cooldown_left(group[0]) if group is not None and cooldown_left is not None else 0.0
            return (key, str(count), count > 0, int(left + 0.999))
        return ("", "", False, 0)

    def refresh(self, inventory=None, cooldown_left=None) -> None:
        if self._bar is None:
            return
        state = tuple(self._slot_state(key, inventory, cooldown_left) for key in self._bar.slots)
        if state == self._signature:
            return
        self._signature = state
        for slot, (key, count, usable, wait) in zip(self._slots, state):
            if slot["art_key"] != key:
                if slot["art"] is not None:
                    destroy(slot["art"])
                slot["art"], slot["art_key"] = None, key
                if key:
                    slot["art"] = _make_icon(self.root, key, 170)
                    slot["art"].position = (slot["x"], 0, -0.43)
            slot["dim"].enabled = bool(key) and (not usable or wait > 0)
            slot["uses"].text = count
            slot["wait"].text = str(wait) if wait > 0 else ""
