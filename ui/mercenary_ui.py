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

from core import merc_roster, merc_wages
from assets.monsters.mercenary import (
    MERC_START_LEVEL,
    MERC_STAT_FOCUS,
    MERCENARY_CATALOG,
    Mercenary,
    create_mercenary,
    merc_start_stats,
)
from assets.items.quest_items import is_quest_item
from core.currency import Currency, format_copper
from core.merc_errand import ErrandOption
from core.monster_effects import MonsterEffectsView
from core.stats import STAT_SHORT
from core.inventory import Inventory, InventoryItem, PendingSplit, is_paper_doll_item
from ui.inventory_ui import (
    UNMET_SLOT_BG_RGBA,
    UNMET_SLOT_BG_SEL_RGBA,
    _build_item_icon,
    _is_ctrl_held,
    _is_shift_held,
    _ui_layer,
    compute_tooltip_width,
    format_item_tooltip_lines,
    item_has_unmet_requirements,
    make_unmet_overlay,
    split_unmet_lines,
)
from ui.character_screens import TAB_DEFS, EquipmentPage, StatsPage, _build_tab_icon
from ui.character_screens import _shade as _stats_shade
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton
from ui.theme import ThemedText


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
    roster: dict | None = None,
    free: bool = False,
) -> tuple[bool, str, Mercenary | None, list[InventoryItem]]:
    """Hire a mercenary from `MERCENARY_CATALOG`, replacing `current_merc` if present.

    Returns `(ok, message, new_merc_or_None, overflow_items_to_drop)`.
    When replacing an existing mercenary, any gear on the dismissed mercenary is returned
    to `player_inventory` (or returned in `overflow_items_to_drop` if the player's pack is full).

    With a `roster` (`core.merc_roster`, i.e. `Profile.merc_roster`) nothing is lost: the dismissed merc keeps its
    level, gear and bag in the roster, a known merc is restored from it at full HP, and a *fallen* merc cannot be hired
    until Brother Aldric revives it.
    """
    spec = MERCENARY_CATALOG.get(merc_id)
    if spec is None:
        return False, f"Unknown mercenary contract: {merc_id}", None, []
    cost = int(spec["cost_copper"])
    spec_name = str(spec["name"])
    role_title = str(spec["class_label"])
    if roster is not None and merc_roster.is_fallen(roster, merc_id):
        return False, f"{spec_name} has fallen. Ask Brother Aldric at the Crownwatch Temple to revive them.", None, []
    if free:
        cost = 0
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
    if current_merc is not None and current_merc.alive and roster is not None:
        merc_roster.store(roster, current_merc)
        current_merc.hp = 0
        current_merc.removed = True
        replaced_note = f" ({current_merc.name} keeps their level and gear.)"
    elif current_merc is not None and current_merc.alive:
        returned = current_merc.extract_all_items()
        for it in returned:
            if player_inventory.add_item(it) is None:
                overflow.append(it)
        current_merc.hp = 0
        current_merc.removed = True
        replaced_note = f" (Replaced {current_merc.name}; {len(returned)} item(s) returned.)"

    new_merc = None
    if roster is not None and isinstance(roster.get(merc_id), dict):
        new_merc = Mercenary.from_save_dict(roster[merc_id], x=x, z=z, y=y)
        if new_merc is not None:
            new_merc.hp = new_merc.max_hp
            replaced_note += f" Welcome back, Lv {new_merc.char_level}."
    if new_merc is None:
        new_merc = create_mercenary(merc_id, x, y, z)
    if roster is not None:
        merc_roster.store(roster, new_merc)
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
    if is_quest_item(item):
        return False, f"{item.name} stays with you."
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
        get_roster: Callable[[], dict] | None = None,
    ) -> None:
        self.currency = currency
        self._get_roster = get_roster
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
        self._built: bool = False

    def _ensure_built(self) -> None:
        """Build the hiring window's fixed frame on first use."""
        if self._built:
            return
        self._built = True

        # Backdrop + stone-gold modal frame
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                scale=(2.6, 1.8),
                color=color.rgba32(6, 8, 14, 120),
            ),
            70,
        )
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                scale=(1.40, 0.70),
                color=color.rgba32(150, 108, 58, 245),
            ),
            71,
        )
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                scale=(1.384, 0.684),
                color=color.rgba32(107, 79, 54, 252),
            ),
            72,
        )

        self._title_txt = _ui_layer(
            Text(
                parent=self._root,
                text="CAPTAIN VANE'S MERCENARY CONTRACTS",
                position=(0.0, 0.302),
                origin=(0, 0),
                scale=1.18,
                color=color.rgb32(246, 206, 108),
            ),
            75,
        )
        self._purse_txt = _ui_layer(
            Text(
                parent=self._root,
                text="",
                position=(-0.655, 0.250),
                origin=(-0.5, 0),
                scale=0.86,
                color=color.rgb32(240, 214, 140),
            ),
            75,
        )
        self._status_txt = _ui_layer(
            Text(
                parent=self._root,
                text="Select a mercenary contract. Only one mercenary may serve you at a time.",
                position=(0.0, -0.275),
                origin=(0, 0),
                scale=0.80,
                color=color.rgb32(222, 204, 160),
            ),
            75,
        )
        self._close_btn = CloseToggleButton(parent=self._root, position=(0.665, 0.314), on_click=self.hide, size=0.026, base_order=76)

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

    def handle_key(self, key: str) -> bool:
        """Number-key aliases: 1..N picks a contract card; with the replace bar up, 1 confirms and 2 cancels."""
        if not self.visible or len(key) != 1 or not key.isdigit():
            return False
        num = int(key)
        if self._pending_replace_id is not None:
            if num == 1:
                self._execute_hire(self._pending_replace_id)
            elif num == 2:
                self._cancel_replace()
            return True
        specs = list(MERCENARY_CATALOG.values())
        if 1 <= num <= len(specs):
            self._on_pick_merc(str(specs[num - 1]["species_id"]))
        return True

    def _clear_dynamic(self) -> None:
        for ent in self._cards:
            destroy(ent)
        self._cards.clear()
        if self._confirm_root is not None:
            destroy(self._confirm_root)
            self._confirm_root = None

    def _roster(self) -> dict:
        return self._get_roster() if self._get_roster is not None else {}

    def _on_pick_merc(self, merc_id: str) -> None:
        cur = self._get_current_merc()
        spec = MERCENARY_CATALOG.get(merc_id)
        if spec is None:
            return
        if merc_roster.is_fallen(self._roster(), merc_id):
            self._status_msg = f"{spec['name']} has fallen. Brother Aldric at the Crownwatch Temple can revive them."
            self._status_color = color.rgb32(246, 118, 108)
            self.refresh()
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
                f"({cur.name} keeps their level and gear for later.)"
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
        """Redraw the hire cards, prices and replacement confirmation for the current mercenary and purse."""
        self._ensure_built()
        self._clear_dynamic()
        cur = self._get_current_merc()
        self._purse_txt.text = f"Purse: {format_copper(self.currency.total_copper)}"
        self._status_txt.text = self._status_msg
        self._status_txt.color = self._status_color
        # Cards end at y ~ -0.2: with the confirm bar showing, lift the status line and seat the bar below it (inside the frame).
        self._status_txt.y = -0.246 if self._pending_replace_id is not None else -0.275

        specs = list(MERCENARY_CATALOG.values())
        n_specs = max(1, len(specs))
        card_step = 0.41 if n_specs <= 3 else (1.32 / n_specs)
        card_w = 0.375 if n_specs <= 3 else (card_step - 0.018)
        card_h = 0.415
        wrap_chars = 34 if n_specs <= 3 else 28
        title_scale = 0.96 if n_specs <= 3 else 0.78
        btn_w = 0.280 if n_specs <= 3 else (card_w - 0.036)
        xs = [(i - (n_specs - 1) / 2.0) * card_step for i in range(n_specs)]
        for idx, spec in enumerate(specs):
            cx = xs[idx]
            card = Entity(parent=self._root, position=(cx, 0.008))
            self._cards.append(card)
            is_current = cur is not None and cur.alive and cur.species_id == spec["species_id"]
            border_c = color.rgb32(118, 224, 146) if is_current else color.rgb32(150, 108, 58)
            _ui_layer(Entity(parent=card, model="quad", scale=(card_w, card_h), color=border_c), 73)
            _ui_layer(Entity(parent=card, model="quad", scale=(card_w - 0.012, card_h - 0.012), color=color.rgb32(84, 60, 40)), 74)

            _ui_layer(
                Text(
                    parent=card,
                    text=str(spec["name"]),
                    position=(0.0, 0.168),
                    origin=(0, 0),
                    scale=title_scale,
                    color=color.rgb32(246, 206, 108),
                ),
                76,
            )
            _ui_layer(
                Text(
                    parent=card,
                    text=str(spec["class_label"]),
                    position=(0.0, 0.132),
                    origin=(0, 0),
                    scale=0.72,
                    color=color.rgb32(214, 196, 158),
                ),
                76,
            )
            cost_c = int(spec["cost_copper"])
            base_hp = int(spec.get("base_hp", 28 if spec["species_id"] == "merc_barbarian" else 20))
            start_stats = merc_start_stats(str(spec["species_id"]))
            focus_txt = "  ".join(
                f"{STAT_SHORT[k]} {start_stats[k]}" for k in MERC_STAT_FOCUS.get(str(spec["species_id"]), ())
            )
            r_entry = self._roster().get(str(spec["species_id"]))
            fallen = merc_roster.is_fallen(self._roster(), str(spec["species_id"]))
            card_lv = merc_roster.entry_level(r_entry, MERC_START_LEVEL)
            stats_line = f"Lv {card_lv}\nHP {base_hp}  {focus_txt}"
            _ui_layer(
                Text(
                    parent=card,
                    text=stats_line,
                    position=(0.0, 0.080),
                    origin=(0, 0),
                    scale=0.64,
                    color=color.rgb32(152, 232, 168),
                ),
                76,
            )
            # Wrap description cleanly inside card bounds without truncating mid-sentence
            words = str(spec["summary"]).split()
            lines: list[str] = []
            cur_line = ""
            for w in words:
                if cur_line and len(cur_line) + 1 + len(w) > wrap_chars:
                    lines.append(cur_line)
                    cur_line = w
                else:
                    cur_line = f"{cur_line} {w}".strip()
            if cur_line:
                lines.append(cur_line)
            _ui_layer(
                Text(
                    parent=card,
                    text="\n".join(lines[:6]),
                    position=(0.0, -0.026),
                    origin=(0, 0),
                    scale=0.62 if n_specs <= 3 else 0.54,
                    color=color.rgb32(222, 206, 172),
                ),
                76,
            )

            if not fallen:
                wage = merc_wages.weekly_wage(cost_c, card_lv - MERC_START_LEVEL)
                _ui_layer(
                    Text(
                        parent=card,
                        text=f"Wage {format_copper(wage)} / week",
                        position=(0.0, -0.102),  # between the description and the Hire button
                        origin=(0, 0),
                        scale=0.54,
                        color=color.rgb32(216, 208, 186),
                    ),
                    77,
                )

            if is_current:
                # Already hired: no option to hire the same mercenary again.
                _ui_layer(
                    Text(
                        parent=card,
                        text="Currently Hired",
                        position=(0.0, -0.152),
                        origin=(0, 0),
                        scale=0.76,
                        color=color.rgb32(132, 236, 158),
                    ),
                    77,
                )
                continue

            if fallen:
                _ui_layer(
                    Text(
                        parent=card,
                        text=f"Fallen (Lv {card_lv})\nSee Brother Aldric",
                        position=(0.0, -0.150),
                        origin=(0, 0),
                        scale=0.62,
                        color=color.rgb32(246, 118, 108),
                    ),
                    77,
                )
                continue

            can_pay = self.currency.can_afford(cost_c)
            btn_c = color.rgb32(88, 64, 44) if can_pay else color.rgb32(62, 46, 34)
            btn_lbl = (
                f"Replace ({format_copper(cost_c)})"
                if (cur is not None and cur.alive)
                else f"Hire ({format_copper(cost_c)})"
            )
            _ui_layer(Entity(parent=card, model="quad", position=(0.0, -0.152), scale=(btn_w + 0.008, 0.062), color=color.rgb32(150, 108, 58)), 75)
            hire_btn = _ui_layer(
                Entity(
                    parent=card,
                    model="quad",
                    position=(0.0, -0.152),
                    scale=(btn_w, 0.054),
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
                    color=color.rgb32(201, 182, 140) if can_pay else color.rgb32(140, 124, 100),
                ),
                77,
            )

        # Inline replacement confirmation bar
        if self._pending_replace_id is not None:
            pspec = MERCENARY_CATALOG.get(self._pending_replace_id)
            if pspec is not None:
                croot = Entity(parent=self._root, position=(0.0, -0.306))
                self._confirm_root = croot
                yes_btn = _ui_layer(
                    Entity(
                        parent=croot,
                        model="quad",
                        position=(-0.140, 0.0),
                        scale=(0.27, 0.048),
                        color=color.rgb32(120, 82, 44),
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
                        scale=(2.5, 14.5),
                        color=color.white,
                    ),
                    79,
                )
                no_btn = _ui_layer(
                    Entity(
                        parent=croot,
                        model="quad",
                        position=(0.105, 0.0),
                        scale=(0.16, 0.048),
                        color=color.rgb32(70, 52, 38),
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
# Mercenary Errands Page (4th tab on MercenaryInventoryUI)
# ---------------------------------------------------------------------------


class MercenaryErrandsPage:
    """Unified errand dispatch page on the Mercenary character sheet (`[O]` -> green arrow tab)."""

    _CARD_W: float = 0.490
    _CARD_H: float = 0.106
    _CARD_STEP: float = 0.120
    _CARD_TOP_Y: float = 0.162

    def __init__(self, parent: Entity, on_select: Callable[[str], None]) -> None:
        self.root = Entity(parent=parent, enabled=False)
        self._on_select = on_select
        self._last_key: tuple | None = None
        self._cards: list[Entity] = []
        self.options: tuple[ErrandOption, ...] = ()

        self._header = _ui_layer(
            ThemedText(
                parent=self.root,
                text="MERCENARY ERRANDS",
                position=(-0.245, 0.292),
                scale=0.66,
                color=color.rgb32(246, 206, 108),
                use_tags=False,
            ),
            56,
        )
        self._status = _ui_layer(
            ThemedText(
                parent=self.root,
                text="",
                position=(-0.245, 0.248),
                scale=0.50,
                color=color.rgb32(222, 206, 172),
                use_tags=False,
            ),
            56,
        )
        self._empty_root = Entity(parent=self.root, enabled=True)
        _ui_layer(
            ThemedText(
                parent=self._empty_root,
                text="No errands available",
                position=(0.0, 0.055),
                origin=(0, 0),
                scale=0.78,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            56,
        )
        _ui_layer(
            ThemedText(
                parent=self._empty_root,
                text="Complete quests or check Auction House outcomes\nto dispatch your mercenary.",
                position=(0.0, -0.015),
                origin=(0, 0),
                scale=0.50,
                color=color.rgb32(172, 154, 120),
                use_tags=False,
            ),
            56,
        )
        self._footer = _ui_layer(
            ThemedText(
                parent=self.root,
                text="Your mercenary will be away while completing errands.",
                position=(0.0, -0.326),
                origin=(0, 0),
                scale=0.48,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            55,
        )

    def _clear_cards(self) -> None:
        for ent in self._cards:
            destroy(ent)
        self._cards.clear()

    def set_state(
        self,
        status_text: str,
        options: list[ErrandOption] | tuple[ErrandOption, ...],
        *,
        status_rgb: tuple[int, int, int] = (222, 206, 172),
    ) -> None:
        opts = tuple(options)
        key = (status_text, status_rgb, opts)
        if key == self._last_key:
            return
        self._last_key = key
        self.options = opts
        self._status.text = status_text
        self._status.color = color.rgb32(*status_rgb)
        self._clear_cards()
        self._empty_root.enabled = len(opts) == 0

        compact = len(opts) >= 5
        card_h = 0.088 if compact else self._CARD_H
        card_step = 0.098 if compact else self._CARD_STEP
        top_y = 0.172 if compact else self._CARD_TOP_Y

        for i, opt in enumerate(opts):
            yc = top_y - i * card_step
            card = Entity(parent=self.root, position=(0.0, yc))
            self._cards.append(card)
            if opt.enabled:
                border_rgba = (232, 192, 86, 250) if opt.is_package else (106, 224, 134, 245)
                fill_rgba = (66, 108, 54, 248) if opt.is_package else (54, 96, 58, 245)
                title_rgb = (255, 246, 214) if opt.is_package else (238, 252, 232)
                cost_rgb = (246, 206, 108)
                sub_rgb = (206, 232, 196)
            else:
                border_rgba = (94, 72, 50, 230)
                fill_rgba = (60, 44, 32, 228)
                title_rgb = (164, 146, 118)
                cost_rgb = (156, 138, 108)
                sub_rgb = (212, 152, 114)

            _ui_layer(
                Entity(
                    parent=card,
                    model="quad",
                    scale=(self._CARD_W + 0.008, card_h + 0.008),
                    color=color.rgba32(*border_rgba),
                ),
                52,
            )
            bg = _ui_layer(
                Entity(
                    parent=card,
                    model="quad",
                    scale=(self._CARD_W, card_h),
                    color=color.rgba32(*fill_rgba),
                    collider="box",
                ),
                53,
            )
            opt_key = opt.key
            bg.on_click = lambda _k=opt_key: self._on_select(_k)

            _ui_layer(
                ThemedText(
                    parent=card,
                    text=opt.title,
                    position=(-self._CARD_W * 0.5 + 0.018, 0.020),
                    origin=(-0.5, 0.0),
                    scale=0.60,
                    color=color.rgb32(*title_rgb),
                    use_tags=False,
                ),
                56,
            )
            _ui_layer(
                ThemedText(
                    parent=card,
                    text=format_copper(opt.cost_copper),
                    position=(self._CARD_W * 0.5 - 0.018, 0.020),
                    origin=(0.5, 0.0),
                    scale=0.56,
                    color=color.rgb32(*cost_rgb),
                    use_tags=False,
                ),
                56,
            )
            _ui_layer(
                ThemedText(
                    parent=card,
                    text=opt.subtitle,
                    position=(-self._CARD_W * 0.5 + 0.018, -0.022),
                    origin=(-0.5, 0.0),
                    scale=0.47,
                    color=color.rgb32(*sub_rgb),
                    use_tags=False,
                ),
                56,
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
        # Throw-away support: click picks an item up (`selected_slot`), dragging one out of the window drops it.
        # `on_drop_outside(slot, (x, y))` is supplied by main.py, which asks the player to confirm the discard.
        self.on_drop_outside: Callable[[int, tuple[float, float]], bool] | None = None
        self.selected_slot: int | None = None
        self._drag_src: int | None = None
        self._drag_started: bool = False
        self._was_left: bool = False
        self._ghost_icon: Entity | None = None

        px, py = self._PANEL_POS
        self._root = Entity(parent=camera.ui, position=(px, py), enabled=False)
        self.on_close = None
        self.on_errand_select: Callable[[str], None] | None = None
        self.on_errands_refresh: Callable[[], None] | None = None
        self._errands_state: tuple[str, tuple[int, int, int], tuple[ErrandOption, ...]] = (
            "",
            (222, 206, 172),
            (),
        )
        self.tab: str = "inventory"
        self._built: bool = False
        self._slot_centers: list[tuple[float, float]] = []
        self._slot_borders: list[Entity] = []
        self._slot_equip_frames: list[Entity] = []
        self._slot_bgs: list[Entity] = []
        self._slot_icons: list[Entity | None] = [None] * (self._COLS * self._ROWS)
        self._slot_qty_texts: list[Text] = []
        self._slot_equip_badges: list[Text] = []
        self._tab_btns: dict[str, dict] = {}
        self._tab_y: float = -self._PANEL_H * 0.5 - 0.050
        self._tab_hover: str | None = None
        self._tip_root: Entity | None = None
        self._cmp_root: Entity | None = None
        self._tab_tip_root: Entity | None = None

    def _ensure_built(self) -> None:
        """Build the mercenary's bag and stats window on first use."""
        if self._built:
            return
        self._built = True

        # Glowing gold unlock border (visible only when unlocked) + bronze frame + dark RPG slate backing
        self._unlock_frame = _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W + 0.024, self._PANEL_H + 0.024),
                color=color.rgba32(217, 164, 65, 235),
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
                color=color.rgba32(150, 108, 58, 245),
            ),
            48,
        )
        _ui_layer(
            Entity(
                parent=self._root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W, self._PANEL_H),
                color=color.rgba32(107, 79, 54, 252),
            ),
            49,
        )

        # Header + top-right Padlock toggle (identical to InventoryUI)
        self._title_txt = _ui_layer(
            ThemedText(
                parent=self._root,
                text="MERCENARY  (0/25)",
                position=(-self._PANEL_W * 0.5 + 0.03, self._PANEL_H * 0.5 - 0.032),
                scale=0.76,
                color=color.rgb32(246, 206, 108),
                use_tags=False,
            ),
            55,
        )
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
        self.equipment_page = EquipmentPage(self._root)
        self.equipment_page._hint.text = "Double-click to unequip"
        eq_hit = Entity(
            parent=self.equipment_page.root, model="quad", position=(0.0, 0.05), scale=(0.56, 0.46),
            color=color.rgba32(0, 0, 0, 0), collider="box",
        )
        _ui_layer(eq_hit, 64)
        eq_hit.on_click = self._on_equipment_click
        self._last_eq_key: str | None = None
        self.stats_page = StatsPage(self._root)
        self._effects_view = MonsterEffectsView()
        self.stats_page.effects = self._effects_view
        self.errands_page = MercenaryErrandsPage(self._root, on_select=self._on_errand_option_click)
        st_txt, st_rgb, st_opts = self._errands_state
        self.errands_page.set_state(st_txt, st_opts, status_rgb=st_rgb)
        self.tab: str = "inventory"
        self._build_tab_strip()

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
                    color=color.rgba32(42, 26, 16, 235),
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
                    color=color.rgba32(74, 53, 36, 245),
                    collider="box",
                ),
                52,
            )
            si = idx
            bg.on_click = lambda _i=si: self._on_left_click_slot(_i)
            qtxt = _ui_layer(
                ThemedText(
                    parent=self._inv_page,
                    text="",
                    origin=(1, -1),
                    position=(sx + self._SLOT_SZ * 0.44, sy - self._SLOT_SZ * 0.44),
                    scale=0.54,
                    color=color.rgb32(255, 236, 170),
                    use_tags=False,
                ),
                62,
            )
            eq_badge = _ui_layer(
                ThemedText(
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
            ThemedText(
                parent=self._inv_page,
                text="Dbl-click: Equip  |  Shift-click: Split  |  Right-click: Transfer",
                position=(0.0, -0.326),
                origin=(0, 0),
                scale=0.52,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            55,
        )

        # Ephemeral floating RPG item tooltip pane (identical to InventoryUI)
        self._tip_w: float = 0.36
        self._tip_h: float = 0.20
        self._tip_root = Entity(parent=camera.ui, enabled=False)
        self._tip_border = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w + 0.010, self._tip_h + 0.010), color=color.rgba32(217, 164, 65, 240)),
            74,
        )
        self._tip_bg = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w, self._tip_h), color=color.rgba32(52, 36, 24, 250)),
            75,
        )
        self._tip_title = _ui_layer(
            ThemedText(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018), scale=0.68, color=color.rgb32(246, 206, 108), use_tags=False),
            76,
        )
        self._tip_cat = _ui_layer(
            ThemedText(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044), scale=0.52, color=color.rgb32(201, 182, 140), use_tags=False),
            76,
        )
        self._tip_body = _ui_layer(
            ThemedText(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072), scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            76,
        )
        self._tip_body_red = make_unmet_overlay(self._tip_body, 76)

        # Companion Ctrl-Compare tooltip pane (shows merc's currently equipped item for the hovered slot)
        self._cmp_w: float = 0.36
        self._cmp_h: float = 0.22
        self._cmp_root = Entity(parent=camera.ui, enabled=False)
        self._cmp_border = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w + 0.010, self._cmp_h + 0.010), color=color.rgba32(150, 108, 58, 240)),
            74,
        )
        self._cmp_bg = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w, self._cmp_h), color=color.rgba32(52, 36, 24, 250)),
            75,
        )
        self._cmp_tag = _ui_layer(
            ThemedText(parent=self._cmp_root, text="CURRENTLY EQUIPPED", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014), scale=0.46, color=color.rgb32(142, 224, 178), use_tags=False),
            76,
        )
        self._cmp_title = _ui_layer(
            ThemedText(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036), scale=0.66, color=color.rgb32(246, 206, 108), use_tags=False),
            76,
        )
        self._cmp_cat = _ui_layer(
            ThemedText(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062), scale=0.50, color=color.rgb32(201, 182, 140), use_tags=False),
            76,
        )
        self._cmp_body = _ui_layer(
            ThemedText(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090), scale=0.54, color=color.rgb32(241, 228, 196), use_tags=False),
            76,
        )

    # -- Equipment / Character / Inventory / Errands tab strip (docked under the panel, like the player's) --
    _TAB_ORDER: tuple[str, ...] = ("inventory", "equipment", "stats", "errands")
    _TAB_BTN: float = 0.064
    _TAB_STEP: float = 0.080

    def _build_tab_strip(self) -> None:
        defs = {k: (lbl, c) for k, lbl, c in TAB_DEFS}
        defs["errands"] = ("Errands", (78, 104, 84))
        n = len(self._TAB_ORDER)
        self._tab_y = -self._PANEL_H * 0.5 - 0.050
        x0 = -(n - 1) * self._TAB_STEP * 0.5
        b = self._TAB_BTN
        self._tab_btns: dict[str, dict] = {}
        for i, key in enumerate(self._TAB_ORDER):
            label, rgb = defs[key]
            bx = x0 + i * self._TAB_STEP
            root = Entity(parent=self._root, position=(bx, self._tab_y))

            def q(pos, scale, rgba, order, _r=root, **kw):
                return _ui_layer(
                    Entity(parent=_r, model="quad", position=pos, scale=scale, color=color.rgba32(*rgba), **kw), order
                )

            q((0.004, -0.005), (b + 0.004, b + 0.004), (0, 0, 0, 120), 50)
            outline = q((0.0, 0.0), (b + 0.006, b + 0.006), (40, 26, 20, 255), 51)
            fill = q((0.0, 0.0), (b - 0.004, b - 0.004), (*rgb, 255), 52)
            q((0.0, b * 0.30), (b - 0.012, b * 0.22), (*_stats_shade(rgb, 1.18), 255), 53)
            q((0.0, -b * 0.40), (b - 0.012, b * 0.10), (*_stats_shade(rgb, 0.80), 255), 53)
            icon = Entity(parent=root)
            _build_tab_icon(icon, key)
            hit = q((0.0, 0.0), (b, b), (0, 0, 0, 0), 64, collider="box")
            hit.on_click = lambda _k=key: self._on_tab_click(_k)
            self._tab_btns[key] = {"root": root, "outline": outline, "fill": fill, "rgb": rgb, "label": label, "x": bx}
        self._tab_tip_root = Entity(parent=self._root, enabled=False)
        self._tab_tip_bg = _ui_layer(
            Entity(parent=self._tab_tip_root, model="quad", scale=(0.16, 0.034), color=color.rgba32(52, 36, 24, 245)), 57
        )
        self._tab_tip_txt = _ui_layer(
            ThemedText(parent=self._tab_tip_root, text="", origin=(0, 0), scale=0.62,
                 color=color.rgb32(255, 232, 160), use_tags=False),
            58,
        )
        self._tab_hover: str | None = None
        self._apply_tab_styles()

    def _apply_tab_styles(self) -> None:
        for key, bt in self._tab_btns.items():
            act = key == self.tab
            hov = key == self._tab_hover
            bt["outline"].color = (
                color.rgba32(255, 214, 76, 255) if act
                else color.rgba32(255, 255, 255, 255) if hov
                else color.rgba32(40, 26, 20, 255)
            )
            bt["fill"].color = color.rgba32(*_stats_shade(bt["rgb"], 1.12 if (hov and not act) else 1.0), 255)
            bt["root"].y = self._tab_y + (0.014 if act else 0.0)

    def _tab_at(self, mx: float, my: float) -> str | None:
        """`(mx, my)` in panel-root coordinates."""
        half = self._TAB_BTN * 0.5 + 0.006
        for key, bt in self._tab_btns.items():
            if abs(mx - bt["x"]) <= half and abs(my - self._tab_y) <= half + 0.014:
                return key
        return None

    def set_errands_state(
        self,
        status_text: str,
        options: list[ErrandOption] | tuple[ErrandOption, ...],
        *,
        status_rgb: tuple[int, int, int] = (222, 206, 172),
    ) -> None:
        """Update the Errands tab options without forcing eager UI construction."""
        self._errands_state = (status_text, status_rgb, tuple(options))
        if self._built:
            self.errands_page.set_state(status_text, options, status_rgb=status_rgb)

    def _on_errand_option_click(self, key: str) -> None:
        if not self.visible or not self.panel_locked or self.tab != "errands":
            return
        if self.on_errand_select is not None:
            self.on_errand_select(key)

    def set_tab(self, key: str) -> bool:
        """Show the Inventory, Equipment, Character (stats), or Errands page of the mercenary panel."""
        self._ensure_built()
        if key not in self._tab_btns:
            return False
        self.tab = key
        self._inv_page.enabled = key == "inventory"
        self.equipment_page.root.enabled = key == "equipment"
        self.stats_page.root.enabled = key == "stats"
        self.errands_page.root.enabled = key == "errands"
        self._last_click_slot = None
        self._last_eq_key = None
        self._hovered_slot = None
        self._hover_timer_slot = None
        self._tip_root.enabled = False
        self._cmp_root.enabled = False
        self._apply_tab_styles()
        if key == "errands" and self.on_errands_refresh is not None:
            self.on_errands_refresh()
        if self.visible:
            self.refresh()
        return True

    def cycle_tab(self) -> None:
        order = self._TAB_ORDER
        self.set_tab(order[(order.index(self.tab) + 1) % len(order)])

    def _on_tab_click(self, key: str) -> None:
        if self.visible and self.panel_locked:
            self.set_tab(key)

    def _on_equipment_click(self) -> None:
        """Double-click an equipped item on the Equipment page to unequip it."""
        if self.merc is None or not self.merc.alive or not self.panel_locked:
            return
        item = self.equipment_page.hovered_item()
        if item is None:
            return
        now = time.monotonic()
        key = self.equipment_page.hovered_key
        is_double = self._last_eq_key == key and (now - self._last_click_time) <= 0.38
        self._last_eq_key = key
        self._last_click_time = now
        if not is_double:
            self._emit_status(f"[{self.merc.name}] {item.name} - double-click to unequip.")
            return
        self._last_eq_key = None
        for idx, it in enumerate(self.merc.inventory.active_bag.slots):
            if it is item:
                ok, msg = self.merc.inventory.equip_slot(idx)
                if ok:
                    self.merc.sync_gear_stats()
                    if self._on_transfer_refresh is not None:
                        self._on_transfer_refresh()
                self._emit_status(f"[{self.merc.name}] {msg}")
                self.refresh()
                break

    def toggle_lock(self) -> bool:
        """Toggle whether the Mercenary Inventory panel is locked or draggable."""
        self._ensure_built()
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
        if self._tab_at(mx - px, my - py) is not None:
            return True
        return abs(mx - px) <= self._PANEL_W * 0.52 and abs(my - py) <= self._PANEL_H * 0.52

    def _visible_item(self, idx: int | None):
        """Item shown in grid slot `idx` (None for empty slots and gear living on the Equipment page)."""
        if idx is None or self.merc is None:
            return None
        inv = self.merc.inventory
        it = inv.get_slot(idx)
        if it is not None and idx < inv.visible_capacity and not is_paper_doll_item(it):
            return it
        return None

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
        if not self.visible or self.tab != "inventory":
            return None
        return self._slot_at_cursor()

    def set_pending_split(self, pending: PendingSplit | None) -> None:
        """Update active split reference so source slot highlights cleanly in the merc bag."""
        self.pending_split = pending
        if self.visible and self.merc is not None and self.merc.alive:
            self.refresh()

    def _update_tooltip(self, dt: float) -> None:
        """Show the item tooltip for the mercenary slot under the pointer."""
        from ui.inventory_ui import raise_tooltip_layers_once

        raise_tooltip_layers_once(self)
        if not self.visible or self.merc is None or not self.merc.alive or self._dragging_panel:
            self._hovered_slot = None
            self._hover_timer_slot = None
            self._hover_timer = 0.0
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return

        on_eq = self.tab == "equipment"
        if on_eq:
            hov = self.equipment_page.hovered_key
            show_item = self.equipment_page.hovered_item()
        else:
            hov = self._slot_at_cursor()
            self._hovered_slot = hov
            show_item = self._visible_item(hov) if hov is not None else None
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
        eq_item = None if on_eq else self.merc.inventory.get_equipped_for_item(show_item)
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
            self._tip_body.text, self._tip_body_red.text = split_unmet_lines(lines)
            n_lines = max(2, len(lines))
            self._tip_w = compute_tooltip_width(self._tip_title, self._tip_cat, self._tip_body, self._tip_body_red)
            self._tip_h = max(0.15, 0.088 + n_lines * 0.024)
            self._tip_border.scale = (self._tip_w + 0.010, self._tip_h + 0.010)
            self._tip_bg.scale = (self._tip_w, self._tip_h)
            self._tip_title.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018)
            self._tip_cat.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044)
            self._tip_body.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072)
            self._tip_body_red.position = self._tip_body.position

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
                self._cmp_w = compute_tooltip_width(self._cmp_tag, self._cmp_title, self._cmp_cat, self._cmp_body)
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
            if self._tip_root is not None and self._tip_root.enabled:
                self._tip_root.enabled = False
            if self._cmp_root is not None and self._cmp_root.enabled:
                self._cmp_root.enabled = False
            return
        self._ensure_built()
        if not self.panel_locked:
            if mouse.left:
                mx, my = float(mouse.position.x), float(mouse.position.y)
                if not self._dragging_panel:
                    # Don't hijack clicks on the padlock or close icon
                    over_lock = self._lock_btn.is_pointer_over() or self._close_btn.is_pointer_over()
                    if self.is_pointer_over() and not over_lock:
                        self._dragging_panel = True
                        self._panel_drag_offset = (float(self._root.x) - mx, float(self._root.y) - my)
                if self._dragging_panel:
                    ar = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
                    max_x = max(0.25, ar * 0.5 - self._PANEL_W * 0.5 - 0.02)
                    max_y = max(0.08, 0.5 - self._PANEL_H * 0.5 - 0.02)
                    min_y = -max(0.0, 0.5 - self._PANEL_H * 0.5 - 0.130)
                    nx = max(-max_x, min(max_x, mx + self._panel_drag_offset[0]))
                    ny = max(min_y, min(max_y, my + self._panel_drag_offset[1]))
                    self._root.x = nx
                    self._root.y = ny
            else:
                self._dragging_panel = False
        else:
            self._dragging_panel = False
        self._poll_drag()
        rmx, rmy = float(mouse.position.x) - float(self._root.x), float(mouse.position.y) - float(self._root.y)
        hov_tab = self._tab_at(rmx, rmy)
        if hov_tab != self._tab_hover:
            self._tab_hover = hov_tab
            self._apply_tab_styles()
        if hov_tab is None:
            self._tab_tip_root.enabled = False
        else:
            bt = self._tab_btns[hov_tab]
            self._tab_tip_txt.text = bt["label"]
            self._tab_tip_bg.scale = (max(0.12, len(bt["label"]) * 0.0135 + 0.04), 0.034)
            self._tab_tip_root.position = (bt["x"], self._tab_y - self._TAB_BTN * 0.5 - 0.030)
            self._tab_tip_root.enabled = True
        if self.tab == "stats":
            self.stats_page.update(rmx, rmy)
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return
        if self.tab == "errands":
            self._tip_root.enabled = False
            self._cmp_root.enabled = False
            return
        if self.tab == "equipment":
            self.equipment_page.update(rmx, rmy)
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
        self._ensure_built()
        self.merc = merc
        self.visible = True
        self._root.enabled = True
        self.set_tab("inventory")
        self.refresh()

    def _clear_pickup(self) -> None:
        self.selected_slot = None
        self._drag_src = None
        self._drag_started = False
        if self._ghost_icon is not None:
            destroy(self._ghost_icon)
            self._ghost_icon = None

    def _set_ghost(self, icon_key: str, *, unmet: bool = False) -> None:
        if self._ghost_icon is not None:
            destroy(self._ghost_icon)
        self._ghost_icon = _build_item_icon(camera.ui, icon_key, bin_base=205, unmet=unmet)
        self._ghost_icon.position = (float(mouse.x), float(mouse.y))

    def drop_selected_outside(self) -> bool:
        """Drop the click-picked-up item into the world (main.py asks the player to confirm the discard)."""
        slot = self.selected_slot
        self._clear_pickup()
        self._suppress_click_until = time.monotonic() + 0.08
        if slot is None or self.on_drop_outside is None:
            return False
        return bool(self.on_drop_outside(slot, (float(mouse.x), float(mouse.y))))

    def _poll_drag(self) -> None:
        """Detect press-drag-release of a bag item; releasing it outside every window offers to discard it."""
        left = bool(mouse.left)
        hov = self._slot_at_cursor() if self.tab == "inventory" and self.panel_locked else None
        if left and not self._was_left:
            if hov is not None and self.merc is not None and self._visible_item(hov) is not None:
                self._drag_src = hov
                self._drag_started = False
        elif left and self._drag_src is not None:
            if not self._drag_started and hov != self._drag_src:
                item = self._visible_item(self._drag_src) if self.merc is not None else None
                if item is None:
                    self._drag_src = None
                else:
                    self._drag_started = True
                    self.selected_slot = None
                    self._set_ghost(item.icon_key, unmet=item_has_unmet_requirements(item, self.merc.inventory))
        elif not left and self._was_left and self._drag_src is not None:
            src, started = self._drag_src, self._drag_started
            self._clear_pickup()
            if started and not self.is_pointer_over() and self.on_drop_outside is not None:
                self._suppress_click_until = time.monotonic() + 0.08
                self.on_drop_outside(src, (float(mouse.x), float(mouse.y)))
        self._was_left = left
        if self._ghost_icon is not None:
            self._ghost_icon.position = (float(mouse.x), float(mouse.y))

    def hide(self) -> None:
        self._clear_pickup()
        self.visible = False
        self._dragging_panel = False
        if self._root.enabled:
            self._root.enabled = False
        if not self._built:
            return
        self._tab_tip_root.enabled = False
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
        item = self._visible_item(slot_idx)
        if item is not None and item.quantity > 1 and _is_shift_held() and self.on_shift_click_slot is not None:
            if self.on_shift_click_slot(slot_idx):
                self._last_click_slot = None
                return
        is_double = (self._last_click_slot == slot_idx) and ((now - self._last_click_time) <= 0.38)
        self._last_click_slot = slot_idx
        self._last_click_time = now
        if item is None:
            self._clear_pickup()
            self.refresh()
            return
        if not is_double:
            # Single click picks the item up on the cursor (click again to put it back, click the world to throw it away).
            if self.selected_slot == slot_idx:
                self._clear_pickup()
            else:
                self.selected_slot = slot_idx
                self._set_ghost(item.icon_key, unmet=item_has_unmet_requirements(item, self.merc.inventory))
        else:
            self._clear_pickup()
        if is_double:
            ok, msg = self.merc.inventory.equip_slot(slot_idx)
            if ok:
                self.merc.sync_gear_stats()
                if self._on_transfer_refresh is not None:
                    self._on_transfer_refresh()
            self._emit_status(f"[{self.merc.name}] {msg}")
            self.refresh()
        else:
            self._emit_status(f"[{self.merc.name}] {item.name} — double-click to equip, right-click to transfer, click outside to throw away.")
            self.refresh()

    def handle_right_click(self) -> bool:
        """Handle right-click over a merc bag slot to transfer that item to the player's inventory."""
        if not self.visible or self.tab != "inventory" or self.merc is None or not self.merc.alive:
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

    def send_to_player(self, merc_slot_idx: int) -> bool:
        """Transfer the mercenary bag item in `merc_slot_idx` into the player's backpack (drag onto the pack window)."""
        if not self.visible or self.merc is None or not self.merc.alive:
            return False
        ok, msg = transfer_item_between_inventories(self.merc.inventory, self.player_inventory, merc_slot_idx)
        self._emit_status(f"[{self.merc.name} ->] {msg}")
        if ok:
            self.merc.sync_gear_stats()
            self.refresh()
            if self._on_transfer_refresh is not None:
                self._on_transfer_refresh()
        return True

    def receive_from_player_slot(self, player_slot_idx: int) -> bool:
        """Transfer an unequipped item from the player's backpack slot into the mercenary's backpack (dishes feed the merc)."""
        if not self.visible or self.merc is None or not self.merc.alive:
            return False
        src_item = self.player_inventory.get_slot(player_slot_idx)
        if src_item is not None and str(getattr(src_item, "subtype", "")).lower() == "dish":
            from assets.items import get_item

            cat_item = get_item(src_item.item_id)
            if cat_item is not None and hasattr(self.merc, "feed_dish"):
                ok_c, _cmsg, _consumed = self.player_inventory.consume_slot(player_slot_idx)
                if ok_c:
                    _gained, feed_msg = self.merc.feed_dish(cat_item)
                    self._emit_status(f"[-> {self.merc.name}] {feed_msg}")
                    self.refresh()
                    if self._on_transfer_refresh is not None:
                        self._on_transfer_refresh()
                    return True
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
        self._ensure_built()
        self.merc.sync_gear_stats()
        if not self.merc.inventory.active_bag.paper_doll:
            self.merc.inventory.set_paper_doll(True)
        used = self.merc.inventory.used_slots
        cap = self.merc.inventory.visible_capacity
        self._title_txt.text = f"{self.merc.name.upper()}  ({used}/{cap})"
        self._effects_view.monster = self.merc
        self.stats_page.refresh_merc(self.merc)
        self.equipment_page.refresh(self.merc.inventory)

        owner_state = self.merc.inventory.owner_level_and_stats()
        for idx in range(self._COLS * self._ROWS):
            if self._slot_icons[idx] is not None:
                destroy(self._slot_icons[idx])
                self._slot_icons[idx] = None
            item = self._visible_item(idx)
            sx, sy = self._slot_centers[idx]
            if item is not None:
                is_eq = bool(getattr(item, "equipped", False))
                unmet = item_has_unmet_requirements(item, self.merc.inventory, owner_state=owner_state)
                is_split_src = (
                    self.pending_split is not None
                    and self.pending_split.source_inv is self.merc.inventory
                    and idx == self.pending_split.source_slot
                ) or idx == self.selected_slot
                self._slot_equip_frames[idx].enabled = is_eq
                self._slot_equip_badges[idx].enabled = is_eq
                if is_split_src:
                    self._slot_borders[idx].color = color.rgba32(217, 164, 65, 255)
                    self._slot_bgs[idx].color = color.rgba32(*(UNMET_SLOT_BG_SEL_RGBA if unmet else (120, 90, 48, 250)))
                else:
                    self._slot_borders[idx].color = (
                        color.rgba32(94, 232, 142, 245) if is_eq else color.rgba32(150, 108, 58, 240)
                    )
                    self._slot_bgs[idx].color = color.rgba32(
                        *(UNMET_SLOT_BG_RGBA if unmet else ((84, 84, 50, 248) if is_eq else (74, 53, 36, 248)))
                    )
                icon_ent = _build_item_icon(self._inv_page, item.icon_key, bin_base=58, unmet=unmet, item=item)
                icon_ent.position = (sx, sy)
                self._slot_icons[idx] = icon_ent
                self._slot_qty_texts[idx].text = str(item.quantity) if item.quantity > 1 else ""
            else:
                self._slot_equip_frames[idx].enabled = False
                self._slot_equip_badges[idx].enabled = False
                self._slot_borders[idx].color = color.rgba32(42, 26, 16, 235)
                self._slot_bgs[idx].color = color.rgba32(64, 46, 31, 240)
                self._slot_qty_texts[idx].text = ""
