"""Mercenary Recruitment Modal (`MercenaryHireUI`) and Mercenary Inventory (`MercenaryInventoryUI`).

- `hire_mercenary(...)` and `transfer_item_between_inventories(...)` are engine-agnostic
  and unit-testable without a running Ursina window.
- `MercenaryHireUI`: opened when interacting with a Mercenary Recruiter (Captain Vane in the Faire).
  Displays Barbarian and Rogue contracts, enforces one paid mercenary at a time, and asks for
  explicit confirmation before replacing an existing hired mercenary.
- `MercenaryInventoryUI`: bound to `[O]` (only responds when a mercenary is currently hired).
  Displays the mercenary's stats, equipped gear slots, and 5x5 backpack side-by-side with the
  player's `InventoryUI`. Double-clicking an item in the merc's bag equips it on the merc using
  the exact `Inventory.equip_item()` logic; right-clicking transfers items between player & merc.
"""
from __future__ import annotations

import time
from typing import Callable

from ursina import Entity, Text, camera, color, destroy, mouse, window

from assets.monsters.mercenary import (
    MERC_START_LEVEL,
    MERC_STAT_FOCUS,
    MERCENARY_CATALOG,
    Mercenary,
    create_mercenary,
    merc_start_stats,
)
from core.currency import Currency, format_copper
from core.monster_effects import MonsterEffectsView
from core.stats import STAT_SHORT
from core.inventory import Inventory, InventoryItem, PendingSplit
from ui.inventory_ui import _build_item_icon, _is_ctrl_held, _is_shift_held, _ui_layer, format_item_tooltip_lines
from ui.character_screens import TAB_DEFS, StatsPage, _build_tab_icon
from ui.character_screens import _shade as _stats_shade
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton


# ---------------------------------------------------------------------------
# Engine-agnostic hiring & inventory transfer helpers
# ---------------------------------------------------------------------------


def hire_mercenary(
    merc_id: str,
    currency: Currency,
    player_inventory: Inventory,
    current_merc: Mercenary | None,
    x: float,
    y: float,
    z: float,
) -> tuple[bool, str, Mercenary | None, list[InventoryItem]]:
    """Hire a mercenary from `MERCENARY_CATALOG`, replacing `current_merc` if present.

    Returns `(ok, message, new_merc_or_None, overflow_items_to_drop)`.
    When replacing an existing mercenary, any gear on the dismissed mercenary is returned
    to `player_inventory` (or returned in `overflow_items_to_drop` if the player's pack is full).
    """
    spec = MERCENARY_CATALOG.get(merc_id)
    if spec is None:
        return False, f"Unknown mercenary contract: {merc_id}", None, []
    cost = int(spec["cost_copper"])
    spec_name = str(spec["name"])
    role_title = str(spec["class_label"])
    if not currency.can_afford(cost):
        return (
            False,
            f"Need {format_copper(cost)} to hire {spec_name} (you have {format_copper(currency.total_copper)}).",
            None,
            [],
        )

    currency.spend(cost)
    overflow: list[InventoryItem] = []
    replaced_note = ""
    if current_merc is not None and current_merc.alive:
        returned = current_merc.extract_all_items()
        for it in returned:
            if player_inventory.add_item(it) is None:
                overflow.append(it)
        current_merc.hp = 0
        current_merc.removed = True
        replaced_note = f" (Replaced {current_merc.name}; {len(returned)} item(s) returned.)"

    new_merc = create_mercenary(merc_id, x, y, z)
    return (
        True,
        f"Hired {new_merc.name} ({role_title}) for {format_copper(cost)}!{replaced_note}",
        new_merc,
        overflow,
    )


def transfer_item_between_inventories(
    src_inv: Inventory,
    dst_inv: Inventory,
    slot_idx: int,
    *,
    allow_equipped: bool = True,
) -> tuple[bool, str]:
    """Move the item at `src_inv.active_bag.slots[slot_idx]` into `dst_inv` atomically."""
    item = src_inv.get_slot(slot_idx)
    if item is None:
        return False, "No item in that slot."
    was_eq = bool(getattr(item, "equipped", False))
    if was_eq and not allow_equipped:
        return False, f"Unequip {item.name} first before transferring it."
    item.equipped = False
    placed_idx = dst_inv.add_item(item)
    if placed_idx is None:
        item.equipped = was_eq
        return False, "Destination backpack is full!"
    src_inv.remove_slot(slot_idx)
    return True, f"Transferred {item.name}."


# ---------------------------------------------------------------------------
# Mercenary Recruiter Hire UI (Captain Vane in the Faire)
# ---------------------------------------------------------------------------


class MercenaryHireUI:
    """Modal recruitment ledger for hiring or replacing a permanent mercenary companion."""

    def __init__(
        self,
        currency: Currency,
        get_current_merc: Callable[[], Mercenary | None],
        on_hire: Callable[[str], tuple[bool, str]],
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.currency = currency
        self._get_current_merc = get_current_merc
        self._on_hire = on_hire
        self._on_close = on_close
        self.visible = False
        self._pending_replace_id: str | None = None
        self._status_msg: str = ""
        self._status_color = color.rgb32(220, 212, 186)

        self._root = Entity(parent=camera.ui, enabled=False)
        self._cards: list[Entity] = []
        self._confirm_root: Entity | None = None

        # Backdrop + stone-gold modal frame
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                scale=(2.6, 1.8),
                color=color.rgba32(10, 10, 14, 150),
            ),
            70,
        )
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                scale=(1.30, 0.66),
                color=color.rgb32(198, 162, 74),
            ),
            71,
        )
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                scale=(1.284, 0.644),
                color=color.rgb32(30, 26, 24),
            ),
            72,
        )

        self._title_txt = _ui_layer(
            Text(
                parent=self._root,
                text="CAPTAIN VANE'S MERCENARY CONTRACTS",
                position=(0.0, 0.285),
                origin=(0, 0),
                scale=1.18,
                color=color.rgb32(246, 212, 102),
            ),
            75,
        )
        self._purse_txt = _ui_layer(
            Text(
                parent=self._root,
                text="",
                position=(-0.61, 0.235),
                origin=(-0.5, 0),
                scale=0.86,
                color=color.rgb32(236, 206, 118),
            ),
            75,
        )
        self._active_txt = _ui_layer(
            Text(
                parent=self._root,
                text="",
                position=(0.61, 0.235),
                origin=(0.5, 0),
                scale=0.84,
                color=color.rgb32(142, 232, 166),
            ),
            75,
        )
        self._status_txt = _ui_layer(
            Text(
                parent=self._root,
                text="Select a mercenary contract. Only one mercenary may serve you at a time.",
                position=(0.0, -0.255),
                origin=(0, 0),
                scale=0.80,
                color=color.rgb32(216, 208, 186),
            ),
            75,
        )
        self._close_btn = _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                position=(0.60, 0.285),
                scale=(0.06, 0.04),
                color=color.rgb32(146, 44, 44),
                collider="box",
            ),
            76,
        )
        self._close_btn.on_click = self.hide
        _ui_layer(
            Text(
                parent=self._close_btn,
                text="X",
                origin=(0, 0),
                scale=(15.0, 22.0),
                color=color.white,
            ),
            77,
        )

    def show(self) -> None:
        self._pending_replace_id = None
        self._status_msg = "Select a mercenary contract. Press [O] after hiring to manage their gear."
        self._status_color = color.rgb32(216, 208, 186)
        self.visible = True
        self._root.enabled = True
        self.refresh()

    def hide(self) -> None:
        if not self.visible:
            return
        self.visible = False
        self._pending_replace_id = None
        self._root.enabled = False
        if self._on_close is not None:
            self._on_close()

    def _clear_dynamic(self) -> None:
        for ent in self._cards:
            destroy(ent)
        self._cards.clear()
        if self._confirm_root is not None:
            destroy(self._confirm_root)
            self._confirm_root = None

    def _on_pick_merc(self, merc_id: str) -> None:
        cur = self._get_current_merc()
        spec = MERCENARY_CATALOG.get(merc_id)
        if spec is None:
            return
        if cur is not None and cur.alive and cur.species_id == spec["species_id"]:
            return  # Same mercenary is already hired.
        if not self.currency.can_afford(int(spec["cost_copper"])):
            self._status_msg = f"Not enough coin! Need {format_copper(int(spec['cost_copper']))}."
            self._status_color = color.rgb32(246, 118, 108)
            self.refresh()
            return
        if cur is not None and cur.alive:
            # Ask confirmation before replacing current mercenary!
            self._pending_replace_id = merc_id
            self._status_msg = (
                f"Confirm replacing {cur.name} with {spec['name']}? "
                f"({cur.name}'s gear will be returned to your pack.)"
            )
            self._status_color = color.rgb32(252, 212, 102)
            self.refresh()
            return
        self._execute_hire(merc_id)

    def _execute_hire(self, merc_id: str) -> None:
        self._pending_replace_id = None
        ok, msg = self._on_hire(merc_id)
        self._status_msg = msg
        self._status_color = color.rgb32(132, 236, 158) if ok else color.rgb32(246, 118, 108)
        self.refresh()

    def _cancel_replace(self) -> None:
        self._pending_replace_id = None
        self._status_msg = "Replacement cancelled."
        self._status_color = color.rgb32(216, 208, 186)
        self.refresh()

    def refresh(self) -> None:
        self._clear_dynamic()
        cur = self._get_current_merc()
        self._purse_txt.text = f"Purse: {format_copper(self.currency.total_copper)}"
        if cur is not None and cur.alive:
            self._active_txt.text = f"Active Merc: {cur.name} ({cur.hp}/{cur.max_hp} HP)"
        else:
            self._active_txt.text = "Active Merc: None"
        self._status_txt.text = self._status_msg
        self._status_txt.color = self._status_color

        specs = list(MERCENARY_CATALOG.values())
        xs = [(i - (len(specs) - 1) / 2.0) * 0.41 for i in range(len(specs))]
        for idx, spec in enumerate(specs):
            cx = xs[idx]
            card = Entity(parent=self._root, position=(cx, 0.015))
            self._cards.append(card)
            is_current = cur is not None and cur.alive and cur.species_id == spec["species_id"]
            border_c = color.rgb32(118, 224, 146) if is_current else color.rgb32(158, 134, 78)
            _ui_layer(Entity(parent=card, model="quad", scale=(0.375, 0.365), color=border_c), 73)
            _ui_layer(Entity(parent=card, model="quad", scale=(0.363, 0.353), color=color.rgb32(42, 36, 34)), 74)

            _ui_layer(
                Text(
                    parent=card,
                    text=str(spec["name"]),
                    position=(0.0, 0.145),
                    origin=(0, 0),
                    scale=0.98,
                    color=color.rgb32(246, 218, 118),
                ),
                76,
            )
            _ui_layer(
                Text(
                    parent=card,
                    text=str(spec["class_label"]),
                    position=(0.0, 0.108),
                    origin=(0, 0),
                    scale=0.76,
                    color=color.rgb32(186, 198, 224),
                ),
                76,
            )
            cost_c = int(spec["cost_copper"])
            base_hp = int(spec.get("base_hp", 28 if spec["species_id"] == "merc_barbarian" else 20))
            start_stats = merc_start_stats(str(spec["species_id"]))
            focus_txt = " ".join(
                f"{STAT_SHORT[k]} {start_stats[k]}" for k in MERC_STAT_FOCUS.get(str(spec["species_id"]), ())
            )
            stats_line = f"HP: {base_hp}   Lv {MERC_START_LEVEL}   {focus_txt}"
            _ui_layer(
                Text(
                    parent=card,
                    text=stats_line,
                    position=(0.0, 0.075),
                    origin=(0, 0),
                    scale=0.72,
                    color=color.rgb32(152, 232, 168),
                ),
                76,
            )
            # Wrap description
            words = str(spec["summary"]).split()
            lines: list[str] = []
            cur_line = ""
            for w in words:
                if cur_line and len(cur_line) + 1 + len(w) > 34:
                    lines.append(cur_line)
                    cur_line = w
                else:
                    cur_line = f"{cur_line} {w}".strip()
            if cur_line:
                lines.append(cur_line)
            _ui_layer(
                Text(
                    parent=card,
                    text="\n".join(lines[:4]),
                    position=(0.0, -0.024),
                    origin=(0, 0),
                    scale=0.64,
                    color=color.rgb32(218, 212, 198),
                ),
                76,
            )

            if is_current:
                # Already hired: no option to hire the same mercenary again.
                _ui_layer(
                    Text(
                        parent=card,
                        text="Currently Hired",
                        position=(0.0, -0.128),
                        origin=(0, 0),
                        scale=0.8,
                        color=color.rgb32(132, 236, 158),
                    ),
                    77,
                )
                continue

            can_pay = self.currency.can_afford(cost_c)
            btn_c = color.rgb32(52, 118, 68) if can_pay else color.rgb32(82, 56, 56)
            btn_lbl = (
                f"Replace ({format_copper(cost_c)})"
                if (cur is not None and cur.alive)
                else f"Hire ({format_copper(cost_c)})"
            )
            hire_btn = _ui_layer(
                Entity(
                    parent=card,
                    model="quad",
                    position=(0.0, -0.128),
                    scale=(0.28, 0.056),
                    color=btn_c,
                    collider="box",
                ),
                76,
            )
            mid = str(spec["species_id"])
            hire_btn.on_click = lambda _m=mid: self._on_pick_merc(_m)
            _ui_layer(
                Text(
                    parent=hire_btn,
                    text=btn_lbl,
                    origin=(0, 0),
                    scale=(2.9, 14.5),
                    color=color.white,
                ),
                77,
            )

        # Inline replacement confirmation bar
        if self._pending_replace_id is not None:
            pspec = MERCENARY_CATALOG.get(self._pending_replace_id)
            if pspec is not None:
                croot = Entity(parent=self._root, position=(0.0, -0.205))
                self._confirm_root = croot
                yes_btn = _ui_layer(
                    Entity(
                        parent=croot,
                        model="quad",
                        position=(-0.125, 0.0),
                        scale=(0.22, 0.048),
                        color=color.rgb32(176, 86, 36),
                        collider="box",
                    ),
                    78,
                )
                pid = self._pending_replace_id
                yes_btn.on_click = lambda _m=pid: self._execute_hire(_m)
                _ui_layer(
                    Text(
                        parent=yes_btn,
                        text=f"Confirm Hire {pspec['class_label']}",
                        origin=(0, 0),
                        scale=(3.4, 15.5),
                        color=color.white,
                    ),
                    79,
                )
                no_btn = _ui_layer(
                    Entity(
                        parent=croot,
                        model="quad",
                        position=(0.125, 0.0),
                        scale=(0.16, 0.048),
                        color=color.rgb32(78, 72, 72),
                        collider="box",
                    ),
                    78,
                )
                no_btn.on_click = self._cancel_replace
                _ui_layer(
                    Text(
                        parent=no_btn,
                        text="Cancel",
                        origin=(0, 0),
                        scale=(4.6, 15.5),
                        color=color.white,
                    ),
                    79,
                )


# ---------------------------------------------------------------------------
# Mercenary Inventory UI ([O] key — left-side companion to InventoryUI)
# ---------------------------------------------------------------------------


class MercenaryInventoryUI:
    """5x5 (25-slot) Mercenary Inventory styled identically to the player's `InventoryUI`.

    - Matches `InventoryUI`'s dark RPG slate backing, bronze border, glowing gold unlock frame,
      top-right `PadlockToggleButton` (lock/unlock + drag-to-move), and emerald equipped outlines + `E` badges.
    - Double-click an item in the 5x5 grid -> equips/unequips it on the mercenary (exact `Inventory.equip_slot` logic).
    - Right-click an item in the 5x5 grid -> transfers it to the player's backpack.
    """

    _COLS: int = 5
    _ROWS: int = 5
    _PANEL_POS: tuple[float, float] = (-0.34, 0.02)
    _PANEL_W: float = 0.56
    _PANEL_H: float = 0.76
    _SLOT_SZ: float = 0.088
    _SLOT_STEP: float = 0.100
    _TOOLTIP_DELAY_S: float = 1.0

    def __init__(
        self,
        player_inventory: Inventory,
        on_transfer_refresh: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.player_inventory = player_inventory
        self._on_transfer_refresh = on_transfer_refresh
        self._on_status = on_status
        self.merc: Mercenary | None = None
        self.visible = False
        self._last_click_slot: int | None = None
        self._last_click_time: float = 0.0
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._panel_drag_offset: tuple[float, float] = (0.0, 0.0)
        self._hovered_slot: int | None = None
        self._hover_timer_slot: int | None = None
        self._hover_timer: float = 0.0
        self._last_tip_key: str = ""
        self._last_cmp_key: str = ""
        self.on_shift_click_slot: Callable[[int], bool] | None = None
        self.on_split_place_slot: Callable[[int], bool] | None = None
        self.pending_split: PendingSplit | None = None
        self._suppress_click_until: float = 0.0

        px, py = self._PANEL_POS
        self._root = Entity(parent=camera.ui, position=(px, py), enabled=False)
        self._slot_centers: list[tuple[float, float]] = []
        self._slot_borders: list[Entity] = []
        self._slot_equip_frames: list[Entity] = []
        self._slot_bgs: list[Entity] = []
        self._slot_icons: list[Entity | None] = [None] * (self._COLS * self._ROWS)
        self._slot_qty_texts: list[Text] = []
        self._slot_equip_badges: list[Text] = []

        # Glowing gold unlock border (visible only when unlocked) + bronze frame + dark RPG slate backing
        self._unlock_frame = _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W + 0.024, self._PANEL_H + 0.024),
                color=color.rgba32(252, 206, 76, 235),
                enabled=False,
            ),
            47,
        )
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W + 0.014, self._PANEL_H + 0.014),
                color=color.rgba32(168, 132, 76, 236),
            ),
            48,
        )
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W, self._PANEL_H),
                color=color.rgba32(18, 20, 28, 246),
            ),
            49,
        )

        # Header + top-right Padlock toggle (identical to InventoryUI)
        self._title_txt = _ui_layer(
            Text(
                parent=self._root,
                text="MERCENARY  (0/25)",
                position=(-self._PANEL_W * 0.5 + 0.03, self._PANEL_H * 0.5 - 0.032),
                scale=0.76,
                color=color.rgb32(252, 220, 128),
                use_tags=False,
            ),
            55,
        )
        self.on_close = None
        self._lock_pos: tuple[float, float] = (self._PANEL_W * 0.5 - 0.068, self._PANEL_H * 0.5 - 0.044)
        self._close_btn = CloseToggleButton(
            parent=self._root,
            position=(self._PANEL_W * 0.5 - 0.036, self._PANEL_H * 0.5 - 0.044),
            on_click=self._handle_close_click,
            size=0.026,
            base_order=54,
        )
        self._lock_btn = PadlockToggleButton(
            parent=self._root,
            position=self._lock_pos,
            on_click=self.toggle_lock,
            size=0.026,
            base_order=54,
            locked=True,
        )

        # Inventory page (grid + hint) and Character Stats page share the panel; the stats button toggles them.
        self._inv_page = Entity(parent=self._root)
        self.stats_page = StatsPage(self._root)
        self._effects_view = MonsterEffectsView()
        self.stats_page.effects = self._effects_view
        self.show_stats: bool = False
        self._build_stats_button()

        # 5x5 slot grid (identical geometry, colors, and emerald equipped outlines + 'E' badges as InventoryUI)
        grid_top_y = 0.254
        grid_left_x = -((self._COLS - 1) * 0.5) * self._SLOT_STEP
        for idx in range(self._COLS * self._ROWS):
            r = idx // self._COLS
            c = idx % self._COLS
            sx = grid_left_x + c * self._SLOT_STEP
            sy = grid_top_y - r * self._SLOT_STEP
            self._slot_centers.append((sx, sy))

            border = _ui_layer(
                Entity(
                    parent=self._inv_page,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ + 0.008, self._SLOT_SZ + 0.008),
                    color=color.rgba32(64, 72, 92, 220),
                ),
                51,
            )
            eq_frame = _ui_layer(
                Entity(
                    parent=self._inv_page,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ + 0.011, self._SLOT_SZ + 0.011),
                    color=color.rgba32(94, 232, 142, 245),
                    enabled=False,
                ),
                51,
            )
            bg = _ui_layer(
                Entity(
                    parent=self._inv_page,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ, self._SLOT_SZ),
                    color=color.rgba32(28, 32, 44, 240),
                    collider="box",
                ),
                52,
            )
            si = idx
            bg.on_click = lambda _i=si: self._on_left_click_slot(_i)
            qtxt = _ui_layer(
                Text(
                    parent=self._inv_page,
                    text="",
                    origin=(1, -1),
                    position=(sx + self._SLOT_SZ * 0.44, sy - self._SLOT_SZ * 0.44),
                    scale=0.54,
                    color=color.rgb32(255, 232, 148),
                    use_tags=False,
                ),
                62,
            )
            eq_badge = _ui_layer(
                Text(
                    parent=self._inv_page,
                    text="E",
                    origin=(-0.5, 0.5),
                    position=(sx - self._SLOT_SZ * 0.42, sy + self._SLOT_SZ * 0.42),
                    scale=0.50,
                    color=color.rgb32(118, 250, 162),
                    use_tags=False,
                    enabled=False,
                ),
                63,
            )
            self._slot_borders.append(border)
            self._slot_equip_frames.append(eq_frame)
            self._slot_bgs.append(bg)
            self._slot_qty_texts.append(qtxt)
            self._slot_equip_badges.append(eq_badge)

        # Subtle controls hint (HP / level / attributes live on the stats page)
        self._hint_txt = _ui_layer(
            Text(
                parent=self._inv_page,
                text="Dbl-click: Equip  |  Shift-click: Split  |  Right-click: Transfer",
                position=(0.0, -0.326),
                origin=(0, 0),
                scale=0.52,
                color=color.rgb32(152, 166, 190),
                use_tags=False,
            ),
            55,
        )

        # Ephemeral floating RPG item tooltip pane (identical to InventoryUI)
        self._tip_w: float = 0.36
        self._tip_h: float = 0.20
        self._tip_root = Entity(parent=camera.ui, enabled=False)
        self._tip_border = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w + 0.010, self._tip_h + 0.010), color=color.rgba32(216, 174, 86, 240)),
            74,
        )
        self._tip_bg = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w, self._tip_h), color=color.rgba32(14, 17, 26, 248)),
            75,
        )
        self._tip_title = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018), scale=0.68, color=color.rgb32(255, 224, 118), use_tags=False),
            76,
        )
        self._tip_cat = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044), scale=0.52, color=color.rgb32(138, 186, 224), use_tags=False),
            76,
        )
        self._tip_body = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072), scale=0.54, color=color.rgb32(214, 232, 212), use_tags=False),
            76,
        )

        # Companion Ctrl-Compare tooltip pane (shows merc's currently equipped item for the hovered slot)
        self._cmp_w: float = 0.36
        self._cmp_h: float = 0.22
        self._cmp_root = Entity(parent=camera.ui, enabled=False)
        self._cmp_border = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w + 0.010, self._cmp_h + 0.010), color=color.rgba32(138, 186, 224, 240)),
            74,
        )
        self._cmp_bg = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w, self._cmp_h), color=color.rgba32(12, 16, 26, 248)),
            75,
        )
        self._cmp_tag = _ui_layer(
            Text(parent=self._cmp_root, text="CURRENTLY EQUIPPED", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014), scale=0.46, color=color.rgb32(142, 224, 178), use_tags=False),
            76,
        )
        self._cmp_title = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036), scale=0.66, color=color.rgb32(255, 224, 118), use_tags=False),
            76,
        )
        self._cmp_cat = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062), scale=0.50, color=color.rgb32(138, 186, 224), use_tags=False),
            76,
        )
        self._cmp_body = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090), scale=0.54, color=color.rgb32(214, 232, 212), use_tags=False),
            76,
        )

    # -- character stats page (small button docked under the panel) ---------------------------
    _STATS_BTN: float = 0.056

    def _build_stats_button(self) -> None:
        rgb = next(c for k, _lbl, c in TAB_DEFS if k == "stats")
        self._stats_btn_rgb = rgb
        self._stats_btn_pos = (0.0, -self._PANEL_H * 0.5 - 0.046)
        b = self._STATS_BTN
        root = Entity(parent=self._root, position=self._stats_btn_pos)
        self._stats_btn_root = root

        def q(pos, scale, rgba, order, **kw):
            return _ui_layer(
                Entity(parent=root, model="quad", position=pos, scale=scale, color=color.rgba32(*rgba), **kw), order
            )

        q((0.004, -0.005), (b + 0.004, b + 0.004), (0, 0, 0, 120), 50)
        self._stats_btn_outline = q((0.0, 0.0), (b + 0.006, b + 0.006), (40, 26, 20, 255), 51)
        self._stats_btn_fill = q((0.0, 0.0), (b - 0.004, b - 0.004), (*rgb, 255), 52)
        q((0.0, b * 0.30), (b - 0.012, b * 0.22), (*_stats_shade(rgb, 1.18), 255), 53)
        q((0.0, -b * 0.40), (b - 0.012, b * 0.10), (*_stats_shade(rgb, 0.80), 255), 53)
        icon = Entity(parent=root)
        _build_tab_icon(icon, "stats")
        hit = q((0.0, 0.0), (b, b), (0, 0, 0, 0), 64, collider="box")
        hit.on_click = self.toggle_stats_page
        self._stats_tip_root = Entity(parent=root, position=(0.0, -0.050), enabled=False)
        _ui_layer(
            Entity(parent=self._stats_tip_root, model="quad", scale=(0.16, 0.034), color=color.rgba32(14, 16, 26, 240)), 57
        )
        self._stats_tip_txt = _ui_layer(
            Text(parent=self._stats_tip_root, text="Character", origin=(0, 0), scale=0.62,
                 color=color.rgb32(255, 232, 160), use_tags=False),
            58,
        )
        self._apply_stats_button_style(False)

    def _apply_stats_button_style(self, hover: bool) -> None:
        self._stats_btn_outline.color = (
            color.rgba32(255, 214, 76, 255) if self.show_stats
            else color.rgba32(255, 255, 255, 255) if hover
            else color.rgba32(40, 26, 20, 255)
        )
        f = 1.12 if (hover and not self.show_stats) else 1.0
        self._stats_btn_fill.color = color.rgba32(*_stats_shade(self._stats_btn_rgb, f), 255)
        self._stats_btn_root.y = self._stats_btn_pos[1] + (0.012 if self.show_stats else 0.0)
        self._stats_tip_txt.text = "Inventory" if self.show_stats else "Character"

    def _stats_button_hit(self, mx: float, my: float) -> bool:
        """`(mx, my)` in panel-root coordinates."""
        half = self._STATS_BTN * 0.5 + 0.006
        return (
            abs(mx - self._stats_btn_pos[0]) <= half
            and abs(my - (self._stats_btn_pos[1] + (0.012 if self.show_stats else 0.0))) <= half
        )

    def set_stats_page(self, show: bool) -> None:
        """Swap the 5x5 bag for the Character Stats page (same layout as the player's Character tab)."""
        self.show_stats = bool(show)
        self._inv_page.enabled = not self.show_stats
        self.stats_page.root.enabled = self.show_stats
        self._last_click_slot = None
        self._hovered_slot = None
        self._hover_timer_slot = None
        self._tip_root.enabled = False
        self._cmp_root.enabled = False
        self._apply_stats_button_style(False)
        if self.visible:
            self.refresh()

    def toggle_stats_page(self) -> bool:
        if not self.visible or not self.panel_locked:
            return self.show_stats
        self.set_stats_page(not self.show_stats)
        return self.show_stats

    def toggle_lock(self) -> bool:
        """Toggle whether the Mercenary Inventory panel is locked or draggable."""
        self.panel_locked = not self.panel_locked
        self._unlock_frame.enabled = not self.panel_locked
        if self.panel_locked:
            self._dragging_panel = False
        self._lock_btn.set_locked(self.panel_locked)
        return self.panel_locked

    def is_pointer_over(self) -> bool:
        if not self.visible:
            return False
        mx, my = float(mouse.position.x), float(mouse.position.y)
        px, py = float(self._root.x), float(self._root.y)
        if self._stats_button_hit(mx - px, my - py):
            return True
        return abs(mx - px) <= self._PANEL_W * 0.52 and abs(my - py) <= self._PANEL_H * 0.52

    def _slot_at_cursor(self) -> int | None:
        mx = float(mouse.position.x) - float(self._root.x)
        my = float(mouse.position.y) - float(self._root.y)
        half = self._SLOT_SZ * 0.5 + 0.004
        for idx, (sx, sy) in enumerate(self._slot_centers):
            if abs(mx - sx) <= half and abs(my - sy) <= half:
                return idx
        return None

    def slot_at_cursor(self) -> int | None:
        """Public helper returning the merc slot index under the cursor, or None."""
        if not self.visible or self.show_stats:
            return None
        return self._slot_at_cursor()

    def set_pending_split(self, pending: PendingSplit | None) -> None:
        """Update active split reference so source slot highlights cleanly in the merc bag."""
        self.pending_split = pending
        if self.visible and self.merc is not None and self.merc.alive:
            self.refresh()

    def _update_tooltip(self, dt: float) -> None:
        from ui.inventory_ui import raise_tooltip_layers_once

        raise_tooltip_layers_once(self)
        if not self.visible or self.merc is None or not self.merc.alive or self._dragging_panel:
            self._hovered_slot = None
            self._hover_timer_slot = None
            self._hover_timer = 0.0
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return

        hov = self._slot_at_cursor()
        self._hovered_slot = hov
        show_item = self.merc.inventory.get_slot(hov) if hov is not None else None
        if show_item is None:
            self._hover_timer_slot = None
            self._hover_timer = 0.0
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return

        if hov != self._hover_timer_slot:
            self._hover_timer_slot = hov
            self._hover_timer = 0.0
        else:
            self._hover_timer += dt

        if self._hover_timer < self._TOOLTIP_DELAY_S:
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return

        from assets.items import parse_item_rarity

        rar = parse_item_rarity(getattr(show_item, "rarity", "common"))
        eq_item = self.merc.inventory.get_equipped_for_item(show_item)
        ctrl_held = _is_ctrl_held()
        lines = format_item_tooltip_lines(
            show_item,
            price_label="Value",
            compare_hint=(eq_item is not None and not ctrl_held),
            owner_inventory=self.merc.inventory,
        )
        body_s = "\n".join(lines)
        sub_raw = getattr(show_item, "subtype", "")
        sub_lbl = f" > {sub_raw.replace('_', ' ').title()}" if sub_raw else ""
        eq_lbl = " · Equipped" if getattr(show_item, "equipped", False) else ""
        cat_s = f"{rar.label} · {show_item.category.replace('_', ' ').title()}{sub_lbl}{eq_lbl}"
        tip_key = f"{show_item.item_id}|{show_item.name}|{rar.id}|{cat_s}|{body_s}"
        if self._last_tip_key != tip_key:
            self._last_tip_key = tip_key
            self._tip_title.text = show_item.name
            self._tip_title.color = color.rgb32(*rar.color_rgb)
            self._tip_border.color = color.rgba32(*rar.color_rgb, 235)
            self._tip_cat.text = cat_s
            self._tip_body.text = body_s
            n_lines = max(2, len(lines))
            self._tip_h = max(0.15, 0.088 + n_lines * 0.024)
            self._tip_border.scale = (self._tip_w + 0.010, self._tip_h + 0.010)
            self._tip_bg.scale = (self._tip_w, self._tip_h)
            self._tip_title.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018)
            self._tip_cat.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044)
            self._tip_body.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072)

        mx, my = float(mouse.position.x), float(mouse.position.y)
        half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        tx = mx + self._tip_w * 0.5 + 0.026
        if tx + self._tip_w * 0.5 > half_screen_w - 0.015:
            tx = mx - self._tip_w * 0.5 - 0.026
        ty = max(-0.5 + 0.06 + self._tip_h * 0.5, min(0.5 - 0.065 - self._tip_h * 0.5, my - 0.015))
        self._tip_root.position = (tx, ty)
        if not self._tip_root.enabled:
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
                n_eq = max(2, len(eq_lines))
                self._cmp_h = max(0.17, 0.106 + n_eq * 0.024)
                self._cmp_border.scale = (self._cmp_w + 0.010, self._cmp_h + 0.010)
                self._cmp_bg.scale = (self._cmp_w, self._cmp_h)
                self._cmp_tag.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014)
                self._cmp_title.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036)
                self._cmp_cat.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062)
                self._cmp_body.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090)

            cx = tx + self._tip_w * 0.5 + self._cmp_w * 0.5 + 0.018
            if cx + self._cmp_w * 0.5 > half_screen_w - 0.015:
                cx = tx - self._tip_w * 0.5 - self._cmp_w * 0.5 - 0.018
            cy = max(-0.5 + 0.06 + self._cmp_h * 0.5, min(0.5 - 0.065 - self._cmp_h * 0.5, ty + (self._tip_h - self._cmp_h) * 0.5))
            self._cmp_root.position = (cx, cy)
            if not self._cmp_root.enabled:
                self._cmp_root.enabled = True
        elif self._cmp_root.enabled:
            self._cmp_root.enabled = False

    def update(self, dt: float = 0.016) -> None:
        """Handle smooth drag-to-move when unlocked and hover tooltips (mirrors `InventoryUI`)."""
        if not self.visible:
            self._dragging_panel = False
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return
        if not self.panel_locked:
            if mouse.left:
                mx, my = float(mouse.position.x), float(mouse.position.y)
                if not self._dragging_panel:
                    # Don't hijack clicks on the padlock icon itself
                    lx = float(self._root.x) + self._lock_pos[0]
                    ly = float(self._root.y) + self._lock_pos[1]
                    over_lock = (abs(mx - lx) <= 0.025 and abs(my - ly) <= 0.025) or self._close_btn.is_pointer_over()
                    if self.is_pointer_over() and not over_lock:
                        self._dragging_panel = True
                        self._panel_drag_offset = (float(self._root.x) - mx, float(self._root.y) - my)
                if self._dragging_panel:
                    ar = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
                    max_x = max(0.25, ar * 0.5 - self._PANEL_W * 0.5 - 0.02)
                    max_y = max(0.08, 0.5 - self._PANEL_H * 0.5 - 0.02)
                    nx = max(-max_x, min(max_x, mx + self._panel_drag_offset[0]))
                    ny = max(-max_y, min(max_y, my + self._panel_drag_offset[1]))
                    self._root.x = nx
                    self._root.y = ny
            else:
                self._dragging_panel = False
        else:
            self._dragging_panel = False
        rmx, rmy = float(mouse.position.x) - float(self._root.x), float(mouse.position.y) - float(self._root.y)
        hov_btn = self._stats_button_hit(rmx, rmy)
        self._stats_tip_root.enabled = hov_btn
        self._apply_stats_button_style(hov_btn)
        if self.show_stats:
            self.stats_page.update(rmx, rmy)
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return
        self._update_tooltip(dt)

    def _handle_close_click(self) -> None:
        """Close button: delegate to the owner's [O] toggle (restores player inventory state) or just hide."""
        if self.on_close is not None:
            self.on_close()
        else:
            self.hide()

    def show(self, merc: Mercenary | None) -> None:
        if merc is None or not merc.alive:
            return
        self.merc = merc
        self.visible = True
        self._root.enabled = True
        self.set_stats_page(False)
        self.refresh()

    def hide(self) -> None:
        self.visible = False
        self._dragging_panel = False
        self._root.enabled = False
        self._stats_tip_root.enabled = False
        self._tip_root.enabled = False
        self._cmp_root.enabled = False
        self._hovered_slot = None
        self._hover_timer_slot = None
        self._hover_timer = 0.0
        self._last_click_slot = None

    def _emit_status(self, msg: str) -> None:
        if self._on_status is not None:
            self._on_status(msg)

    def _on_left_click_slot(self, slot_idx: int) -> None:
        if self.merc is None or not self.merc.alive or not self.panel_locked:
            return
        now = time.monotonic()
        if now < self._suppress_click_until:
            return
        if self.pending_split is not None and self.on_split_place_slot is not None:
            self._suppress_click_until = now + 0.08
            self.on_split_place_slot(slot_idx)
            return
        item = self.merc.inventory.get_slot(slot_idx)
        if item is not None and item.quantity > 1 and _is_shift_held() and self.on_shift_click_slot is not None:
            if self.on_shift_click_slot(slot_idx):
                self._last_click_slot = None
                return
        is_double = (self._last_click_slot == slot_idx) and ((now - self._last_click_time) <= 0.38)
        self._last_click_slot = slot_idx
        self._last_click_time = now
        if item is None:
            return
        if is_double:
            ok, msg = self.merc.inventory.equip_slot(slot_idx)
            if ok:
                self.merc.sync_gear_stats()
                if self._on_transfer_refresh is not None:
                    self._on_transfer_refresh()
            self._emit_status(f"[{self.merc.name}] {msg}")
            self.refresh()
        else:
            self._emit_status(f"[{self.merc.name}] {item.name} — double-click to equip, right-click to transfer.")

    def handle_right_click(self) -> bool:
        """Handle right-click over a merc bag slot to transfer that item to the player's inventory."""
        if not self.visible or self.show_stats or self.merc is None or not self.merc.alive:
            return False
        mx = float(mouse.position.x) - float(self._root.x)
        my = float(mouse.position.y) - float(self._root.y)
        half = self._SLOT_SZ * 0.5
        for idx, (sx, sy) in enumerate(self._slot_centers):
            if abs(mx - sx) <= half and abs(my - sy) <= half:
                ok, msg = transfer_item_between_inventories(
                    self.merc.inventory,
                    self.player_inventory,
                    idx,
                )
                if ok:
                    self.merc.sync_gear_stats()
                    self._emit_status(f"[{self.merc.name}] {msg}")
                    self.refresh()
                    if self._on_transfer_refresh is not None:
                        self._on_transfer_refresh()
                else:
                    self._emit_status(msg)
                return True
        return False

    def receive_from_player_slot(self, player_slot_idx: int) -> bool:
        """Transfer an unequipped item from the player's backpack slot into the mercenary's backpack."""
        if not self.visible or self.merc is None or not self.merc.alive:
            return False
        ok, msg = transfer_item_between_inventories(
            self.player_inventory,
            self.merc.inventory,
            player_slot_idx,
            allow_equipped=False,
        )
        self._emit_status(f"[-> {self.merc.name}] {msg}")
        if ok:
            self.refresh()
            if self._on_transfer_refresh is not None:
                self._on_transfer_refresh()
        return True

    def refresh(self) -> None:
        if self.merc is None or not self.merc.alive:
            self.hide()
            return
        self.merc.sync_gear_stats()
        used = self.merc.inventory.used_slots
        cap = self.merc.inventory.capacity
        self._title_txt.text = f"{self.merc.name.upper()}  ({used}/{cap})"
        self._effects_view.monster = self.merc
        self.stats_page.refresh_merc(self.merc)

        for idx in range(self._COLS * self._ROWS):
            if self._slot_icons[idx] is not None:
                destroy(self._slot_icons[idx])
                self._slot_icons[idx] = None
            item = self.merc.inventory.get_slot(idx)
            sx, sy = self._slot_centers[idx]
            if item is not None:
                is_eq = bool(getattr(item, "equipped", False))
                is_split_src = (
                    self.pending_split is not None
                    and self.pending_split.source_inv is self.merc.inventory
                    and idx == self.pending_split.source_slot
                )
                self._slot_equip_frames[idx].enabled = is_eq
                self._slot_equip_badges[idx].enabled = is_eq
                if is_split_src:
                    self._slot_borders[idx].color = color.rgba32(252, 206, 76, 255)
                    self._slot_bgs[idx].color = color.rgba32(52, 46, 30, 245)
                else:
                    self._slot_borders[idx].color = (
                        color.rgba32(94, 232, 142, 245) if is_eq else color.rgba32(74, 84, 108, 225)
                    )
                    self._slot_bgs[idx].color = (
                        color.rgba32(34, 48, 42, 244) if is_eq else color.rgba32(32, 37, 50, 242)
                    )
                icon_ent = _build_item_icon(self._inv_page, item.icon_key, bin_base=58)
                icon_ent.position = (sx, sy)
                self._slot_icons[idx] = icon_ent
                self._slot_qty_texts[idx].text = str(item.quantity) if item.quantity > 1 else ""
            else:
                self._slot_equip_frames[idx].enabled = False
                self._slot_equip_badges[idx].enabled = False
                self._slot_borders[idx].color = color.rgba32(64, 72, 92, 220)
                self._slot_bgs[idx].color = color.rgba32(28, 32, 44, 240)
                self._slot_qty_texts[idx].text = ""
