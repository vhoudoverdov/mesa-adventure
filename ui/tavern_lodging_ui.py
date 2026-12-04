"""Crisp native Ursina UI panels for Innkeeper Bramwell's Room Desk & Permanent Room Stash Chest."""
from __future__ import annotations

import math
from typing import Callable

from ursina import Entity, Text, camera, color

from core.currency import Currency, format_copper
from core.inventory import Inventory
from world.tavern_data import (
    ROOM_BUY_PERMANENT_COPPER,
    ROOM_RENT_NIGHT_COPPER,
    TavernWorldData,
)


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class InnLodgingUI:
    """Modal desk menu arranged through Innkeeper Bramwell on the ground floor."""

    def __init__(self) -> None:
        self.is_open: bool = False
        self.root = Entity(parent=camera.ui, enabled=False)

        _ui_layer(Entity(parent=self.root, model="quad", scale=(2.2, 1.4), color=color.rgba32(8, 10, 14, 150)), 40)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(0.94, 0.56), color=color.rgba32(24, 18, 14, 246)), 42)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.24), scale=(0.94, 0.068), color=color.rgba32(52, 34, 22, 250)), 44)

        self.title_text = _ui_layer(
            Text(parent=self.root, text="THE PINECREST INN  —  ROOMS & LODGING", origin=(0, 0), position=(0, 0.24), scale=0.84, color=color.rgb32(255, 226, 144), use_tags=False),
            46,
        )
        self.status_text = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, 0.145), scale=0.76, color=color.rgb32(236, 232, 220), use_tags=False),
            46,
        )
        self.purse_text = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, 0.088), scale=0.70, color=color.rgb32(252, 214, 108), use_tags=False),
            46,
        )

        # Option 1 card: Rent for the Night (15c)
        self.opt1_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.015), scale=(0.84, 0.105), color=color.rgba32(38, 28, 22, 236)), 44)
        self.opt1_title = _ui_layer(
            Text(parent=self.root, text=f"[1]  Rent a Vacant Room for the Night   ({format_copper(ROOM_RENT_NIGHT_COPPER)})", origin=(-0.5, 0), position=(-0.39, 0.004), scale=0.72, color=color.rgb32(246, 238, 216), use_tags=False),
            46,
        )
        self.opt1_desc = _ui_layer(
            Text(parent=self.root, text="Full heal, skip to dawn/dusk & Well-Rested buff (no personal stash).", origin=(-0.5, 0), position=(-0.39, -0.036), scale=0.58, color=color.rgb32(182, 174, 158), use_tags=False),
            46,
        )

        # Option 2 card: Buy Permanent Room + Stash Chest (10g)
        self.opt2_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.145), scale=(0.84, 0.105), color=color.rgba32(42, 32, 20, 236)), 44)
        self.opt2_title = _ui_layer(
            Text(parent=self.root, text=f"[2]  Buy a Permanent Room + Stash Chest   ({format_copper(ROOM_BUY_PERMANENT_COPPER)})", origin=(-0.5, 0), position=(-0.39, -0.126), scale=0.72, color=color.rgb32(255, 224, 128), use_tags=False),
            46,
        )
        self.opt2_desc = _ui_layer(
            Text(parent=self.root, text="Permanent room deed, free rest anytime & persistent 25-slot Inn Stash!", origin=(-0.5, 0), position=(-0.39, -0.166), scale=0.58, color=color.rgb32(198, 186, 152), use_tags=False),
            46,
        )

        _ui_layer(
            Text(parent=self.root, text="[1] Rent Night   |   [2] Buy Permanent (10g)   |   [Esc] Close", origin=(0, 0), position=(0, -0.24), scale=0.68, color=color.rgb32(186, 198, 212), use_tags=False),
            46,
        )

    def open(self, tavern: TavernWorldData, currency: Currency) -> None:
        self.is_open = True
        self.root.enabled = True
        self.refresh(tavern, currency)

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False

    def refresh(self, tavern: TavernWorldData, currency: Currency) -> None:
        if tavern.owned_room_number is not None:
            self.status_text.text = f"Your Permanent Room: Room {tavern.owned_room_number}  (Bed & Personal Stash Unlocked)"
            self.status_text.color = color.rgb32(142, 246, 168)
        elif tavern.rented_room_number is not None:
            self.status_text.text = f"Tonight's Room: Room {tavern.rented_room_number}  (Head upstairs to rest!)"
            self.status_text.color = color.rgb32(168, 232, 255)
        elif tavern.is_no_vacancy:
            hrs = max(1, int(math.ceil(tavern.no_vacancy_hours_remaining)))
            self.status_text.text = f"NO VACANCY — All rooms are taken! (Clears in ~{hrs}h)"
            self.status_text.color = color.rgb32(255, 132, 118)
        else:
            n_vac = len(tavern.available_rooms)
            self.status_text.text = f"{n_vac} Vacant Room{'s' if n_vac != 1 else ''} Available Upstairs"
            self.status_text.color = color.rgb32(238, 234, 222)

        self.purse_text.text = f"Your Purse: {currency.format_short()}"

        can_rent = (
            tavern.owned_room_number is None
            and tavern.rented_room_number is None
            and not tavern.is_no_vacancy
            and currency.total_copper >= ROOM_RENT_NIGHT_COPPER
        )
        can_buy = (
            tavern.owned_room_number is None
            and (tavern.rented_room_number is not None or not tavern.is_no_vacancy)
            and currency.total_copper >= ROOM_BUY_PERMANENT_COPPER
        )
        self.opt1_bg.color = color.rgba32(46, 36, 26, 240) if can_rent else color.rgba32(26, 22, 20, 210)
        self.opt1_title.color = color.rgb32(246, 238, 216) if can_rent else color.rgb32(126, 120, 114)
        self.opt2_bg.color = color.rgba32(56, 42, 22, 244) if can_buy else color.rgba32(26, 22, 20, 210)
        self.opt2_title.color = color.rgb32(255, 224, 128) if can_buy else color.rgb32(126, 120, 114)


class PersonalStashUI:
    """Dual 5x5 grid UI for transferring items between Travel Pack and Permanent Room Inn Stash."""

    COLS = 5
    ROWS = 5

    def __init__(
        self,
        pack: Inventory,
        stash: Inventory,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        self.pack = pack
        self.stash = stash
        self.on_changed = on_changed
        self.is_open: bool = False
        self.room_number: int = 101

        self.root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(2.2, 1.4), color=color.rgba32(8, 10, 14, 155)), 40)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(1.18, 0.72), color=color.rgba32(22, 18, 16, 246)), 42)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.32), scale=(1.18, 0.068), color=color.rgba32(50, 34, 22, 250)), 44)

        self.header_text = _ui_layer(
            Text(parent=self.root, text="PERSONAL INN STASH", origin=(0, 0), position=(0, 0.32), scale=0.82, color=color.rgb32(255, 224, 134), use_tags=False),
            46,
        )
        self.pack_hdr = _ui_layer(
            Text(parent=self.root, text="TRAVEL PACK (0/25)", origin=(0, 0), position=(-0.29, 0.245), scale=0.72, color=color.rgb32(204, 226, 244), use_tags=False),
            46,
        )
        self.stash_hdr = _ui_layer(
            Text(parent=self.root, text="INN STASH (0/25)", origin=(0, 0), position=(0.29, 0.245), scale=0.72, color=color.rgb32(255, 224, 142), use_tags=False),
            46,
        )
        self.msg_text = _ui_layer(
            Text(parent=self.root, text="Click any item to transfer between your Travel Pack and Personal Stash.   [Esc] Close", origin=(0, 0), position=(0, -0.315), scale=0.64, color=color.rgb32(194, 204, 218), use_tags=False),
            46,
        )

        self._pack_cells: list[tuple[Entity, Text]] = []
        self._stash_cells: list[tuple[Entity, Text]] = []
        self._build_grid(-0.29, is_stash=False, out_cells=self._pack_cells)
        self._build_grid(0.29, is_stash=True, out_cells=self._stash_cells)

    def _build_grid(self, cx: float, is_stash: bool, out_cells: list[tuple[Entity, Text]]) -> None:
        cell_w = 0.095
        cell_h = 0.088
        gap = 0.008
        start_x = cx - 2.0 * (cell_w + gap)
        start_y = 0.165

        for idx in range(self.COLS * self.ROWS):
            r = idx // self.COLS
            c = idx % self.COLS
            x = start_x + c * (cell_w + gap)
            y = start_y - r * (cell_h + gap)
            bg = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(x, y),
                    scale=(cell_w, cell_h),
                    color=color.rgba32(36, 30, 26, 236),
                    collider="box",
                ),
                44,
            )
            bg.on_click = (lambda i=idx, st=is_stash: self._transfer_slot(i, from_stash=st))
            txt = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    origin=(0, 0),
                    position=(x, y),
                    scale=0.52,
                    color=color.rgb32(242, 238, 226),
                    use_tags=False,
                ),
                46,
            )
            out_cells.append((bg, txt))

    def _transfer_slot(self, idx: int, from_stash: bool) -> None:
        if not self.is_open:
            return
        src_bag = self.stash.active_bag if from_stash else self.pack.active_bag
        dst_bag = self.pack.active_bag if from_stash else self.stash.active_bag
        item = src_bag.get(idx)
        if item is None:
            return
        placed = dst_bag.add_item(item)
        if placed is None:
            dest_name = "Travel Pack" if from_stash else "Personal Stash"
            self.msg_text.text = f"{dest_name} is full!"
            return
        src_bag.remove(idx)
        verb = "Withdrew" if from_stash else "Stored"
        self.msg_text.text = f"{verb} {item.name}.   [Esc] Close"
        self.refresh()
        if self.on_changed is not None:
            self.on_changed()

    def open(self, room_number: int) -> None:
        self.room_number = room_number
        self.is_open = True
        self.root.enabled = True
        self.header_text.text = f"PERSONAL INN STASH  —  ROOM {room_number}"
        self.msg_text.text = "Click any item to transfer between your Travel Pack and Personal Stash.   [Esc] Close"
        self.refresh()

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False

    def refresh(self) -> None:
        p_bag = self.pack.active_bag
        s_bag = self.stash.active_bag
        self.pack_hdr.text = f"TRAVEL PACK ({p_bag.used_slots}/{p_bag.capacity})"
        self.stash_hdr.text = f"INN STASH ({s_bag.used_slots}/{s_bag.capacity})"

        for idx, (bg, txt) in enumerate(self._pack_cells):
            item = p_bag.get(idx)
            if item is None:
                txt.text = ""
                bg.color = color.rgba32(34, 30, 28, 220)
            else:
                short = item.name[:9] + ("." if len(item.name) > 9 else "")
                txt.text = f"{short}\nx{item.quantity}" if item.quantity > 1 else short
                bg.color = color.rgba32(48, 62, 82, 240)

        for idx, (bg, txt) in enumerate(self._stash_cells):
            item = s_bag.get(idx)
            if item is None:
                txt.text = ""
                bg.color = color.rgba32(38, 30, 24, 220)
            else:
                short = item.name[:9] + ("." if len(item.name) > 9 else "")
                txt.text = f"{short}\nx{item.quantity}" if item.quantity > 1 else short
                bg.color = color.rgba32(78, 56, 32, 240)
