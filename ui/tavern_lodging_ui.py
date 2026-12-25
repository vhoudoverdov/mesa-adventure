"""Crisp native Ursina UI panels for Innkeeper Bramwell's Room Desk & Permanent Room Stash Chest."""
from __future__ import annotations

import math
from typing import Callable

from ursina import Entity, Text, camera, color

from core.currency import Currency, format_copper
from core.emergence import NOTICE_BOARD_SOURCE_ID
from core.inventory import Inventory
from world.tavern_data import (
    ROOM_BUY_PERMANENT_COPPER,
    ROOM_RENT_NIGHT_COPPER,
    TavernWorldData,
)


from ui.theme import ui_layer as _ui_layer


class InnLodgingUI:
    """Modal desk menu arranged through Innkeeper Bramwell on the ground floor."""

    def __init__(self) -> None:
        self.is_open: bool = False
        self.root = Entity(parent=camera.ui, enabled=False)
        self._built: bool = False

    def _ensure_built(self) -> None:
        """Build the inn's rent, buy and pantry cards on first use."""
        if self._built:
            return
        self._built = True

        _ui_layer(Entity(parent=self.root, model="quad", scale=(2.2, 1.4), color=color.rgba32(8, 10, 14, 150)), 40)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(0.98, 0.72), color=color.rgba32(24, 18, 14, 246)), 42)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.32), scale=(0.98, 0.068), color=color.rgba32(52, 34, 22, 250)), 44)

        self.title_text = _ui_layer(
            Text(parent=self.root, text="THE PINECREST INN  —  ROOMS, PANTRY & RECORDS", origin=(0, 0), position=(0, 0.32), scale=0.80, color=color.rgb32(255, 226, 144), use_tags=False),
            46,
        )
        self.status_text = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, 0.235), scale=0.74, color=color.rgb32(236, 232, 220), use_tags=False),
            46,
        )
        self.purse_text = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, 0.185), scale=0.68, color=color.rgb32(252, 214, 108), use_tags=False),
            46,
        )
        self.special_text = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, 0.138), scale=0.60, color=color.rgb32(174, 234, 194), use_tags=False),
            46,
        )

        # Option 1 card: Rent for 24 Hours
        self.opt1_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.045), scale=(0.88, 0.095), color=color.rgba32(38, 28, 22, 236)), 44)
        self.opt1_title = _ui_layer(
            Text(parent=self.root, text=f"[1]  Rent a Vacant Room for 24 Hours   ({format_copper(ROOM_RENT_NIGHT_COPPER)})", origin=(-0.5, 0), position=(-0.41, 0.062), scale=0.70, color=color.rgb32(246, 238, 216), use_tags=False),
            46,
        )
        self.opt1_desc = _ui_layer(
            Text(parent=self.root, text="Full heal & Well-Rested buff anytime for 24 in-game hours (no personal stash).", origin=(-0.5, 0), position=(-0.41, 0.024), scale=0.56, color=color.rgb32(182, 174, 158), use_tags=False),
            46,
        )

        # Option 2 card: Buy Permanent Room + Stash Chest
        self.opt2_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.070), scale=(0.88, 0.095), color=color.rgba32(42, 32, 20, 236)), 44)
        self.opt2_title = _ui_layer(
            Text(parent=self.root, text=f"[2]  Buy a Permanent Room + Stash Chest   ({format_copper(ROOM_BUY_PERMANENT_COPPER)})", origin=(-0.5, 0), position=(-0.41, -0.053), scale=0.70, color=color.rgb32(255, 224, 128), use_tags=False),
            46,
        )
        self.opt2_desc = _ui_layer(
            Text(parent=self.root, text="Permanent room deed, free rest anytime & persistent 25-slot Inn Stash!", origin=(-0.5, 0), position=(-0.41, -0.091), scale=0.56, color=color.rgb32(198, 186, 152), use_tags=False),
            46,
        )

        # Option 3 card: Supply Inn Pantry (Fish / Herbs -> Copper + Daily Special)
        self.opt3_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.185), scale=(0.88, 0.095), color=color.rgba32(30, 42, 32, 236)), 44)
        self.opt3_title = _ui_layer(
            Text(parent=self.root, text="[3]  Supply Inn Pantry (Fresh Fish / Herbs)", origin=(-0.5, 0), position=(-0.41, -0.168), scale=0.70, color=color.rgb32(168, 244, 184), use_tags=False),
            46,
        )
        self.opt3_desc = _ui_layer(
            Text(parent=self.root, text="Earn bonus copper when pantry is low & update tonight's Daily Special!", origin=(-0.5, 0), position=(-0.41, -0.206), scale=0.56, color=color.rgb32(172, 206, 178), use_tags=False),
            46,
        )

        self.records_text = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, -0.268), scale=0.60, color=color.rgb32(218, 204, 168), use_tags=False),
            46,
        )
        _ui_layer(
            Text(parent=self.root, text="[1] Rent   |   [2] Buy Permanent (2g 50s)   |   [3] Supply Pantry   |   [Esc] Close", origin=(0, 0), position=(0, -0.320), scale=0.64, color=color.rgb32(186, 198, 212), use_tags=False),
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
        self._ensure_built()
        if tavern.owned_room_number is not None:
            self.status_text.text = f"Your Permanent Room: Room {tavern.owned_room_number}  (Bed & Personal Stash Unlocked)"
            self.status_text.color = color.rgb32(142, 246, 168)
        elif tavern.rented_room_number is not None:
            hrs = max(1, int(math.ceil(tavern.rented_room_hours_remaining)))
            self.status_text.text = f"Rented Room: Room {tavern.rented_room_number}  (~{hrs}h remaining — rest anytime!)"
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

        em = getattr(tavern, "emergence", None)
        if em is not None:
            p = em.pantry
            r = em.records
            self.special_text.text = f"Tonight's Special: {p.daily_special}   |   Pantry: Fish {int(p.fish)}%  Herbs {int(p.herbs)}%"
            fish_pay = p.payout_copper("fish")
            herb_pay = p.payout_copper("herbs")
            best_pay = max(fish_pay, herb_pay)
            self.opt3_title.text = f"[3]  Supply Inn Pantry (Fresh Fish / Herbs)   (+{format_copper(best_pay)})"
            self.records_text.text = f"Records:  Darts — {r.darts_holder} ({r.darts_best_score} pts)   |   Poker Dice — {r.dice_holder} ({r.dice_best_streak}-win streak)"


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
        self._built: bool = False
        self._pack_cells: list[tuple[Entity, Text]] = []
        self._stash_cells: list[tuple[Entity, Text]] = []

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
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
        self._ensure_built()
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
        self._ensure_built()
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


class TavernNoticeBoardUI:
    """Interactive modal showing ready-to-turn-in & available Notice Board Quests + Regional World Pulses."""

    MAX_CARDS: int = 5

    def __init__(self, on_select_slot: Callable[[int], None] | None = None) -> None:
        self.is_open: bool = False
        self._on_select_slot = on_select_slot
        self._slot_actions: list[tuple[str, object]] = []
        self.root = Entity(parent=camera.ui, enabled=False)
        self._built: bool = False
        self._cards: list[tuple[Entity, Text, Text, Text]] = []

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True

        _ui_layer(Entity(parent=self.root, model="quad", scale=(2.2, 1.4), color=color.rgba32(8, 10, 14, 155)), 40)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(1.08, 0.82), color=color.rgba32(28, 20, 14, 248)), 42)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.372), scale=(1.08, 0.068), color=color.rgba32(58, 38, 22, 250)), 44)

        _ui_layer(
            Text(parent=self.root, text="THE PINECREST INN  —  TAVERN NOTICE BOARD", origin=(0, 0), position=(0, 0.372), scale=0.82, color=color.rgb32(255, 226, 144), use_tags=False),
            46,
        )
        self.pulse_text = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, 0.300), scale=0.58, color=color.rgb32(158, 232, 248), use_tags=False),
            46,
        )

        start_y = 0.205
        step_y = 0.118
        for i in range(self.MAX_CARDS):
            cy = start_y - i * step_y
            bg = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(0, cy),
                    scale=(0.98, 0.104),
                    color=color.rgba32(42, 32, 24, 240),
                    collider="box",
                ),
                44,
            )
            bg.on_click = (lambda idx=i: self._handle_card_click(idx))
            t_title = _ui_layer(
                Text(parent=self.root, text="", origin=(-0.5, 0), position=(-0.46, cy + 0.022), scale=0.66, color=color.rgb32(252, 232, 168), use_tags=False),
                46,
            )
            t_desc = _ui_layer(
                Text(parent=self.root, text="", origin=(-0.5, 0), position=(-0.46, cy - 0.020), scale=0.53, color=color.rgb32(214, 206, 192), use_tags=False),
                46,
            )
            t_stat = _ui_layer(
                Text(parent=self.root, text="", origin=(0.5, 0), position=(0.46, cy + 0.022), scale=0.62, color=color.rgb32(142, 246, 168), use_tags=False),
                46,
            )
            self._cards.append((bg, t_title, t_desc, t_stat))

        self.journal_hint = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0), position=(0, -0.332), scale=0.56, color=color.rgb32(214, 206, 174), use_tags=False),
            46,
        )
        _ui_layer(
            Text(parent=self.root, text="[1-5] or Click: Accept / Turn In Quest   |   [Esc] Close", origin=(0, 0), position=(0, -0.376), scale=0.62, color=color.rgb32(186, 198, 212), use_tags=False),
            46,
        )

    def _handle_card_click(self, idx: int) -> None:
        if not self.is_open or self._on_select_slot is None:
            return
        if 0 <= idx < len(self._slot_actions):
            self._on_select_slot(idx)

    def slot_action(self, idx: int) -> tuple[str, object] | None:
        """Return `("turn_in", quest_id)` or `("accept", avail_idx)` for displayed slot `idx`."""
        if 0 <= idx < len(self._slot_actions):
            return self._slot_actions[idx]
        return None

    def open(self, emergence, quest_log=None) -> None:
        self.is_open = True
        self.root.enabled = True
        self.refresh(emergence, quest_log=quest_log)

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False

    def refresh(self, emergence, quest_log=None) -> None:
        """Rebuild the notice board list from completed quests, offers and world pulses."""
        self._ensure_built()
        pulses = getattr(emergence, "active_pulses", [])
        if pulses:
            p_str = "  |  ".join(f"{p.biome_name}: {p.title}" for p in pulses)
            self.pulse_text.text = f"Regional Conditions: {p_str}"
        else:
            self.pulse_text.text = "Regional Conditions: Calm skies across all biomes"

        ready_quests = (
            quest_log.ready_to_turn_in(source_id=NOTICE_BOARD_SOURCE_ID)
            if quest_log is not None
            else []
        )
        avail_quests = (
            emergence.available_notices(quest_log)
            if hasattr(emergence, "available_notices")
            else list(getattr(emergence, "notices", []))
        )
        active_board = (
            quest_log.active_for_source(NOTICE_BOARD_SOURCE_ID)
            if quest_log is not None
            else []
        )

        # Build unified clickable list: completed quests ready to turn in first, then available postings
        entries: list[tuple[str, object, object]] = []
        for q in ready_quests:
            entries.append(("turn_in", q.quest_id, q))
        for avail_idx, q in enumerate(avail_quests):
            entries.append(("accept", avail_idx, q))
        entries = entries[: self.MAX_CARDS]
        self._slot_actions = [(kind, payload) for kind, payload, _ in entries]

        for i, (bg, t_title, t_desc, t_stat) in enumerate(self._cards):
            if i >= len(entries):
                bg.enabled = False
                t_title.enabled = False
                t_desc.enabled = False
                t_stat.enabled = False
                continue
            bg.enabled = True
            t_title.enabled = True
            t_desc.enabled = True
            t_stat.enabled = True
            kind, _payload, q = entries[i]
            cat_tag = f"[{q.category_label}]"
            xp_tag = f" +{q.xp_reward} XP" if q.xp_reward > 0 else ""
            reward_str = f"{format_copper(q.reward_copper)}{xp_tag}"
            t_title.text = f"[{i + 1}]  {cat_tag} {q.title}  (by {q.giver})  —  {reward_str}"
            t_desc.text = q.description
            if kind == "turn_in":
                t_stat.text = f"READY! [{i + 1}] TURN IN"
                t_stat.color = color.rgb32(138, 248, 162)
                bg.color = color.rgba32(32, 56, 36, 246)
            else:
                t_stat.text = f"[{i + 1}] ACCEPT"
                t_stat.color = color.rgb32(252, 224, 134)
                bg.color = color.rgba32(44, 34, 24, 240)

        if not entries:
            bg, t_title, t_desc, t_stat = self._cards[0]
            bg.enabled = True
            t_title.enabled = True
            t_desc.enabled = True
            t_stat.enabled = False
            bg.color = color.rgba32(30, 24, 20, 220)
            t_title.text = "No new postings right now."
            t_desc.text = "Complete and turn in your active Notice Board quests to receive fresh postings."

        in_prog = len(active_board) - len(ready_quests)
        if active_board:
            self.journal_hint.text = (
                f"Active Notice Board Quests in Journal: {len(active_board)} "
                f"({len(ready_quests)} ready to turn in, {in_prog} in progress)  —  Track in Quest Log [I]"
            )
        else:
            self.journal_hint.text = "Accept a notice to add it to your Quest Log [I], then return here once completed."
