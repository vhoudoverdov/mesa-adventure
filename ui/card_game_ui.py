"""Ursina `camera.ui` modal for the Bestiary Cards tabletop match & 100-card Binder / Deck Builder.

Lazy-built on first open (`_ensure_built()`), registered with `ModalManager`, using fixed draw bins
(`ui.theme.ui_layer`) and Style C2 Tavern Woodblock Tile textures from `ui/card_art.py`.
Holographic cards update their tilt-driven diffraction phase (`0..7`) in `update()` via cursor
position when hovered or a gentle ambient light sweep when sitting on the tabletop.
"""
from __future__ import annotations

import math
from typing import Any, Callable

from core.card_catalog import ALL_CARD_IDS, CARD_CATALOG, note_card_trade
from core.card_collection import CardCollection, DECK_SIZE_MASTER, DECK_SIZE_QUICK
from core.card_game import BestiaryMatch, CardAI
from core.currency import format_copper
from ui.card_art import HOLO_PHASE_COUNT, card_texture
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton
from ui.theme import ui_layer as _ui_layer, wrap_to_width


class CardGameUI:
    """Dual-mode modal: Tabletop Match (`open_match`) and Card Binder / Deck Builder (`open_binder`)."""

    PANEL_W: float = 1.18
    PANEL_H: float = 0.84
    BINDER_PER_PAGE: int = 15  # 5 cols x 3 rows

    def __init__(
        self,
        *,
        get_collection: Callable[[], CardCollection],
        get_inventory: Callable[[], Any],
        get_currency: Callable[[], Any],
        on_status: Callable[[str], None] | None = None,
        on_persist: Callable[[], None] | None = None,
        on_result: Callable[[BestiaryMatch], None] | None = None,
        on_inventory_changed: Callable[[], None] | None = None,
        on_rematch: Callable[[BestiaryMatch], None] | None = None,
    ) -> None:
        from ursina import Entity, camera

        self._get_collection = get_collection
        self._get_inventory = get_inventory
        self._get_currency = get_currency
        self._on_status = on_status
        self._on_persist = on_persist
        self._on_result = on_result
        self._on_inventory_changed = on_inventory_changed
        self._on_rematch = on_rematch

        self.is_open: bool = False
        self.mode: str = "binder"  # "match" | "binder"
        self.match: BestiaryMatch | None = None
        self._selected_hand_idx: int | None = None
        self._hover_key: tuple[str, int] | None = None
        self._ai_timer: float = 0.0
        self._holo_clock: float = 0.0
        self._last_holo_phase: int = -1

        # Binder state
        self._binder_filter: str = "all"  # "all" | "owned" | "holo" | "deck"
        self._binder_page: int = 0
        self._selected_species: str | None = None
        self._selected_holo: bool = False
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._drag_offset: tuple[float, float] = (0.0, 0.0)
        self._was_mouse_left: bool = False

        self._built: bool = False
        self.root = Entity(parent=camera.ui, position=(0.0, 0.0, 0.0), enabled=False)

    # --- Lazy UI construction -------------------------------------------------

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        from ursina import Button, Entity, Text, color

        W, H = self.PANEL_W, self.PANEL_H
        self._scrim = _ui_layer(
            Entity(parent=self.root, model="quad", scale=(3.0, 2.0), color=color.rgba32(10, 8, 12, 165)),
            88,
        )
        self._border = _ui_layer(
            Entity(parent=self.root, model="quad", scale=(W + 0.018, H + 0.018), color=color.rgba32(158, 114, 62, 250)),
            89,
        )
        self._bg = _ui_layer(
            Entity(parent=self.root, model="quad", scale=(W, H), color=color.rgba32(62, 42, 28, 252)),
            90,
        )
        self._title_bar = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                scale=(W, 0.056),
                position=(0.0, H * 0.5 - 0.028),
                color=color.rgba32(42, 28, 18, 255),
            ),
            91,
        )
        self._title_text = _ui_layer(
            Text(
                parent=self.root,
                text="Bestiary Cards",
                position=(-W * 0.5 + 0.022, H * 0.5 - 0.028),
                origin=(-0.5, 0),
                scale=0.82,
                color=color.rgb32(252, 224, 134),
            ),
            92,
        )
        self._subtitle_text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(0.0, H * 0.5 - 0.028),
                origin=(0, 0),
                scale=0.66,
                color=color.rgb32(232, 218, 188),
            ),
            92,
        )
        self._padlock_btn = PadlockToggleButton(
            parent=self.root,
            position=(W * 0.5 - 0.064, H * 0.5 - 0.028),
            size=0.032,
            on_click=self._toggle_panel_lock,
            base_order=93,
            locked=True,
        )
        self._close_btn = CloseToggleButton(
            parent=self.root,
            position=(W * 0.5 - 0.026, H * 0.5 - 0.028),
            size=0.032,
            on_click=self.close,
            base_order=93,
        )

        # --- Match Subtree ----------------------------------------------------
        self._match_root = Entity(parent=self.root, enabled=False)
        self._board_bg = _ui_layer(
            Entity(
                parent=self._match_root,
                model="quad",
                position=(-0.10, 0.01),
                scale=(0.56, 0.56),
                color=color.rgba32(34, 22, 14, 245),
            ),
            91,
        )
        self._board_cells: list[dict[str, Any]] = []
        for idx in range(16):  # pool supports 3x3 and 4x4
            btn = _ui_layer(
                Button(
                    parent=self._match_root,
                    model="quad",
                    color=color.rgba32(84, 58, 38, 190),
                    highlight_color=color.rgba32(130, 96, 58, 220),
                    pressed_color=color.rgba32(160, 120, 72, 235),
                    scale=(0.11, 0.145),
                    enabled=False,
                ),
                92,
            )
            art = _ui_layer(
                Entity(parent=btn, model="quad", scale=(0.94, 0.94), color=color.white, enabled=False),
                93,
            )
            lbl = _ui_layer(
                Text(
                    parent=self._match_root,
                    text="",
                    origin=(0, 0),
                    scale=0.52,
                    color=color.rgb32(36, 26, 18),
                    enabled=False,
                ),
                94,
            )
            hint = _ui_layer(
                Text(
                    parent=self._match_root,
                    text="",
                    origin=(0, 0),
                    scale=0.68,
                    color=color.rgb32(255, 238, 130),
                    enabled=False,
                ),
                95,
            )
            self._board_cells.append({"btn": btn, "art": art, "lbl": lbl, "hint": hint, "r": 0, "c": 0})

        # Player hand pool (bottom strip, up to 8 cards)
        self._hand_slots: list[dict[str, Any]] = []
        for hi in range(8):
            btn = _ui_layer(
                Button(
                    parent=self._match_root,
                    model="quad",
                    color=color.rgba32(72, 50, 32, 235),
                    highlight_color=color.rgba32(138, 102, 58, 245),
                    scale=(0.098, 0.13),
                    enabled=False,
                ),
                92,
            )
            art = _ui_layer(
                Entity(parent=btn, model="quad", scale=(0.94, 0.94), color=color.white, enabled=False),
                93,
            )
            lbl = _ui_layer(
                Text(
                    parent=self._match_root,
                    text="",
                    origin=(0, 0),
                    scale=0.46,
                    color=color.rgb32(36, 26, 18),
                    enabled=False,
                ),
                94,
            )
            btn.on_click = lambda i=hi: self._select_hand(i)
            self._hand_slots.append({"btn": btn, "art": art, "lbl": lbl})

        # Right-side match info & prize column
        self._info_panel = _ui_layer(
            Entity(
                parent=self._match_root,
                model="quad",
                position=(0.38, 0.02),
                scale=(0.36, 0.68),
                color=color.rgba32(46, 32, 22, 245),
            ),
            91,
        )
        self._match_status = _ui_layer(
            Text(
                parent=self._match_root,
                text="",
                position=(0.22, 0.30),
                origin=(-0.5, 0.5),
                scale=0.62,
                color=color.rgb32(250, 236, 200),
            ),
            93,
        )
        def _style_btn_text(btn, order: int, mult: float = 0.66, rgb: tuple[int, int, int] = (252, 236, 198)) -> None:
            te = getattr(btn, "text_entity", None)
            if te is not None:
                te.use_tags = False
                te.scale *= mult
                te.color = color.rgb32(*rgb)
                _ui_layer(te, order)

        self._prize_btns: list[Any] = []
        for pi in range(5):
            pb = _ui_layer(
                Button(
                    parent=self._match_root,
                    text=" ",
                    position=(0.38, 0.05 - pi * 0.052),
                    scale=(0.31, 0.042),
                    color=color.rgba32(84, 62, 40, 245),
                    highlight_color=color.rgba32(126, 94, 54, 250),
                    enabled=False,
                ),
                93,
            )
            _style_btn_text(pb, 94, mult=0.62, rgb=(252, 232, 168))
            pb.on_click = lambda idx=pi: self._claim_prize(idx)
            self._prize_btns.append(pb)

        self._play_again_btn = _ui_layer(
            Button(
                parent=self._match_root,
                text="Rematch",
                position=(0.38, -0.225),
                scale=(0.30, 0.044),
                color=color.rgba32(62, 92, 56, 245),
                highlight_color=color.rgba32(88, 128, 78, 250),
                on_click=self._on_rematch_click,
                enabled=False,
            ),
            93,
        )
        _style_btn_text(self._play_again_btn, 94, mult=0.66)

        self._rematch_btn = _ui_layer(
            Button(
                parent=self._match_root,
                text="Edit Deck (Binder)",
                position=(0.38, -0.280),
                scale=(0.30, 0.044),
                color=color.rgba32(72, 54, 36, 245),
                highlight_color=color.rgba32(114, 84, 50, 250),
                on_click=self.open_binder,
                enabled=False,
            ),
            93,
        )
        _style_btn_text(self._rematch_btn, 94, mult=0.64)

        # Compact hover tooltip for cards on the board & in the player's hand
        self._hover_root = Entity(parent=self._match_root, enabled=False)
        self._hover_border = _ui_layer(
            Entity(parent=self._hover_root, model="quad", scale=(0.278, 0.072), color=color.rgba32(184, 138, 72, 250)),
            96,
        )
        self._hover_bg = _ui_layer(
            Entity(parent=self._hover_root, model="quad", scale=(0.270, 0.064), color=color.rgba32(34, 24, 16, 252)),
            97,
        )
        self._hover_text = _ui_layer(
            Text(
                parent=self._hover_root,
                text="",
                position=(0.0, 0.0),
                origin=(0, 0),
                scale=0.58,
                color=color.rgb32(254, 240, 198),
            ),
            98,
        )

        # --- Binder Subtree ---------------------------------------------------
        self._binder_root = Entity(parent=self.root, enabled=False)
        self._filter_btns: dict[str, Any] = {}
        for fi, (fkey, flbl) in enumerate((("all", "All (100)"), ("owned", "Owned"), ("holo", "Holo"), ("deck", "Deck"))):
            fb = _ui_layer(
                Button(
                    parent=self._binder_root,
                    text=flbl,
                    position=(-0.47 + fi * 0.145, 0.335),
                    scale=(0.135, 0.040),
                    color=color.rgba32(78, 56, 38, 245),
                    highlight_color=color.rgba32(120, 88, 52, 250),
                    on_click=lambda k=fkey: self._set_binder_filter(k),
                ),
                92,
            )
            _style_btn_text(fb, 94, mult=0.64)
            self._filter_btns[fkey] = fb

        self._binder_slots: list[dict[str, Any]] = []
        for idx in range(self.BINDER_PER_PAGE):
            r = idx // 5
            c = idx % 5
            bx = -0.45 + c * 0.142
            by = 0.195 - r * 0.215
            btn = _ui_layer(
                Button(
                    parent=self._binder_root,
                    model="quad",
                    position=(bx, by),
                    scale=(0.122, 0.164),
                    color=color.rgba32(74, 52, 34, 235),
                    highlight_color=color.rgba32(132, 98, 56, 245),
                    enabled=False,
                ),
                92,
            )
            art = _ui_layer(
                Entity(parent=btn, model="quad", scale=(0.94, 0.94), color=color.white, enabled=False),
                93,
            )
            lbl = _ui_layer(
                Text(
                    parent=self._binder_root,
                    text="",
                    position=(bx, by - 0.164 * 0.35),
                    origin=(0, 0),
                    scale=0.48,
                    color=color.rgb32(36, 26, 18),
                    enabled=False,
                ),
                94,
            )
            cnt = _ui_layer(
                Text(
                    parent=self._binder_root,
                    text="",
                    position=(bx, by - 0.164 * 0.59),
                    origin=(0, 0),
                    scale=0.52,
                    color=color.rgb32(236, 222, 188),
                    enabled=False,
                ),
                94,
            )
            self._binder_slots.append({"btn": btn, "art": art, "lbl": lbl, "cnt": cnt, "sid": None, "holo": False})

        self._prev_page_btn = _ui_layer(
            Button(
                parent=self._binder_root,
                text="< Prev",
                position=(-0.38, -0.365),
                scale=(0.12, 0.040),
                color=color.rgba32(78, 56, 38, 245),
                on_click=lambda: self._step_binder_page(-1),
            ),
            92,
        )
        _style_btn_text(self._prev_page_btn, 94, mult=0.64)
        self._page_label = _ui_layer(
            Text(
                parent=self._binder_root,
                text="Page 1 / 1",
                position=(-0.18, -0.365),
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(240, 226, 192),
            ),
            92,
        )
        self._next_page_btn = _ui_layer(
            Button(
                parent=self._binder_root,
                text="Next >",
                position=(0.02, -0.365),
                scale=(0.12, 0.040),
                color=color.rgba32(78, 56, 38, 245),
                on_click=lambda: self._step_binder_page(1),
            ),
            92,
        )
        _style_btn_text(self._next_page_btn, 94, mult=0.64)

        # Right-side inspector inside Binder
        self._inspector_bg = _ui_layer(
            Entity(
                parent=self._binder_root,
                model="quad",
                position=(0.39, -0.02),
                scale=(0.35, 0.72),
                color=color.rgba32(46, 32, 22, 245),
            ),
            91,
        )
        self._insp_art = _ui_layer(
            Entity(parent=self._binder_root, model="quad", position=(0.39, 0.16), scale=(0.20, 0.268), color=color.white, enabled=False),
            93,
        )
        self._insp_card_lbl = _ui_layer(
            Text(
                parent=self._binder_root,
                text="",
                position=(0.39, 0.16 - 0.268 * 0.34),
                origin=(0, 0),
                scale=0.62,
                color=color.rgb32(36, 26, 18),
                enabled=False,
            ),
            94,
        )
        self._insp_text = _ui_layer(
            Text(
                parent=self._binder_root,
                text="Select a card to inspect.\n\nCollect cards from slain foes,\nTavern matches, and Explorer trades.",
                position=(0.23, -0.01),
                origin=(-0.5, 0.5),
                scale=0.60,
                color=color.rgb32(244, 232, 202),
            ),
            93,
        )
        self._deck_toggle_btn = _ui_layer(
            Button(
                parent=self._binder_root,
                text="Add / Remove Deck",
                position=(0.39, -0.255),
                scale=(0.30, 0.044),
                color=color.rgba32(62, 86, 126, 245),
                highlight_color=color.rgba32(88, 120, 174, 250),
                on_click=self._on_toggle_deck_selected,
                enabled=False,
            ),
            93,
        )
        _style_btn_text(self._deck_toggle_btn, 94, mult=0.64)
        self._withdraw_btn = _ui_layer(
            Button(
                parent=self._binder_root,
                text="Move a copy to Inventory",
                position=(0.39, -0.312),
                scale=(0.30, 0.044),
                color=color.rgba32(110, 78, 42, 245),
                highlight_color=color.rgba32(150, 108, 58, 250),
                on_click=self._on_withdraw_selected,
                enabled=False,
            ),
            93,
        )
        _style_btn_text(self._withdraw_btn, 94, mult=0.60)

    # --- Public open / close API ----------------------------------------------

    def _take_unclaimed_prize(self) -> None:
        """Leaving a won match without choosing a card takes the best one."""
        if self.mode == "match" and self.match is not None and self.match.has_unclaimed_prize:
            self._claim_prize(self.match.best_prize_index())

    def open_match(self, match: BestiaryMatch) -> None:
        self._ensure_built()
        self._take_unclaimed_prize()
        self.mode = "match"
        self.match = match
        self._selected_hand_idx = 0 if match.player_hand else None
        self._hover_key = None
        self._hover_root.enabled = False
        self._ai_timer = 0.45 if match.turn == "opponent" else 0.0
        self.is_open = True
        self.root.enabled = True
        self._match_root.enabled = True
        self._binder_root.enabled = False
        self._refresh_match()

    def open_binder(self) -> None:
        self._ensure_built()
        self._take_unclaimed_prize()
        col = self._get_collection()
        col.ensure_starter_pack()
        self.mode = "binder"
        self.is_open = True
        self.root.enabled = True
        self._match_root.enabled = False
        self._binder_root.enabled = True
        self._refresh_binder()

    def _toggle_panel_lock(self) -> None:
        self.panel_locked = not self.panel_locked
        self._dragging_panel = False
        self._padlock_btn.set_locked(self.panel_locked)

    def close(self) -> None:
        self._take_unclaimed_prize()
        self.is_open = False
        self._dragging_panel = False
        self.root.enabled = False

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key == "escape" or (key == "y" and self.mode == "binder"):
            self.close()
            return True
        return False

    # --- Frame tick (AI beat + real-life Holo shimmer) ------------------------

    def update(self, dt: float) -> None:
        if not self.is_open or not self._built:
            return
        self._update_panel_drag()
        self._holo_clock += dt
        phase = int(self._holo_clock * 4.5) % HOLO_PHASE_COUNT

        if self.mode == "match" and self.match is not None:
            if not self.match.finished and self.match.turn == "opponent":
                self._ai_timer -= dt
                if self._ai_timer <= 0.0:
                    mv = CardAI.choose_move(self.match, side="opponent")
                    if mv is not None:
                        self.match.place_card("opponent", *mv)
                        self._after_turn()
                    self._refresh_match()
            if phase != self._last_holo_phase:
                self._last_holo_phase = phase
                self._refresh_holo_textures(phase)
            self._update_match_hover()
        elif self.mode == "binder":
            if phase != self._last_holo_phase:
                self._last_holo_phase = phase
                self._refresh_holo_textures(phase)

    def _update_panel_drag(self) -> None:
        """Allow dragging the Card Binder / Match panel by its title bar when unlocked."""
        from ursina import mouse, window

        left_down = bool(mouse.left)
        mx, my = float(mouse.position.x), float(mouse.position.y)
        if not self.panel_locked:
            rx, ry = float(self.root.x), float(self.root.y)
            in_title = (
                (rx - self.PANEL_W * 0.5) <= mx <= (rx + self.PANEL_W * 0.5 - 0.09)
                and (ry + self.PANEL_H * 0.5 - 0.056) <= my <= (ry + self.PANEL_H * 0.5)
            )
            if left_down and not self._was_mouse_left and in_title:
                self._dragging_panel = True
                self._drag_offset = (rx - mx, ry - my)
            elif not left_down:
                self._dragging_panel = False
            if self._dragging_panel and left_down:
                half_x = float(window.aspect_ratio) * 0.5
                nx = max(-half_x + self.PANEL_W * 0.5 + 0.01, min(half_x - self.PANEL_W * 0.5 - 0.01, mx + self._drag_offset[0]))
                ny = max(-0.5 + self.PANEL_H * 0.5 + 0.01, min(0.5 - self.PANEL_H * 0.5 - 0.01, my + self._drag_offset[1]))
                self.root.position = (nx, ny, 0.0)
        else:
            self._dragging_panel = False
        self._was_mouse_left = left_down

    def _update_match_hover(self) -> None:
        """Show a compact name/stat tooltip whenever the player hovers a board or hand card."""
        m = self.match
        if m is None:
            self._hover_root.enabled = False
            self._hover_key = None
            return

        found_key: tuple[str, int] | None = None
        found_card: Any = None
        anchor_x, anchor_y = 0.0, 0.0

        n = m.board_size
        for idx in range(n * n):
            ui_c = self._board_cells[idx]
            btn = ui_c["btn"]
            if btn.enabled and getattr(btn, "hovered", False):
                card = m.board[ui_c["r"]][ui_c["c"]]
                if card is not None:
                    found_key = ("board", idx)
                    found_card = card
                    anchor_x = float(btn.x)
                    anchor_y = float(btn.y) + float(btn.scale_y) * 0.5 + 0.044
                    break

        if found_card is None:
            for hi, slot in enumerate(self._hand_slots):
                btn = slot["btn"]
                if btn.enabled and hi < len(m.player_hand) and getattr(btn, "hovered", False):
                    found_key = ("hand", hi)
                    found_card = m.player_hand[hi]
                    anchor_x = float(btn.x)
                    anchor_y = float(btn.y) + float(btn.scale_y) * 0.5 + 0.044
                    break

        if found_card is None:
            if self._hover_root.enabled:
                self._hover_root.enabled = False
                self._hover_key = None
            return

        self._hover_root.enabled = True
        self._hover_root.position = (
            max(-0.44, min(0.08, anchor_x)),
            min(0.325, anchor_y),
        )
        if found_key != self._hover_key:
            self._hover_key = found_key
            sp = found_card.spec
            prefix = "* Holo " if found_card.holo else ""
            self._hover_text.text = f"{prefix}{sp.name}\nPower {sp.power} · {sp.family} · {sp.element.value.title()}"

    def _refresh_holo_textures(self, phase: int) -> None:
        if self.mode == "match" and self.match is not None:
            n = self.match.board_size
            for idx in range(n * n):
                cell_ui = self._board_cells[idx]
                card = self.match.board[cell_ui["r"]][cell_ui["c"]]
                if card is not None and card.holo:
                    cell_ui["art"].texture = card_texture(card.species_id, owner=card.owner, holo=True, holo_phase=phase)
            for hi, hc in enumerate(self.match.player_hand):
                if hi < len(self._hand_slots) and hc.holo:
                    self._hand_slots[hi]["art"].texture = card_texture(hc.species_id, owner="player", holo=True, holo_phase=phase)
        elif self.mode == "binder":
            if self._selected_species is not None and self._selected_holo and self._insp_art.enabled:
                self._insp_art.texture = card_texture(self._selected_species, owner="neutral", holo=True, holo_phase=phase)

    # --- Match interaction ----------------------------------------------------

    def _select_hand(self, idx: int) -> None:
        if self.match is None or self.match.finished or self.match.turn != "player":
            return
        if 0 <= idx < len(self.match.player_hand):
            self._selected_hand_idx = idx
            self._refresh_match()

    def _click_board_cell(self, r: int, c: int) -> None:
        if self.match is None or self.match.finished or self.match.turn != "player":
            return
        if self._selected_hand_idx is None or self._selected_hand_idx >= len(self.match.player_hand):
            return
        res = self.match.place_card("player", self._selected_hand_idx, r, c)
        if not res.ok:
            if self._on_status:
                self._on_status(res.error)
            return
        self._selected_hand_idx = 0 if self.match.player_hand else None
        self._after_turn()
        self._refresh_match()

    def _after_turn(self) -> None:
        m = self.match
        if m is None:
            return
        if not m.finished and m.turn == "opponent":
            self._ai_timer = 0.45
        elif m.finished:
            col = self._get_collection()
            cur = self._get_currency()
            if m.winner == "player":
                col.wins += 1
                col.opponents_beaten.add(m.opponent_id)
                if m.wager_copper > 0 and cur is not None:
                    cur.add(m.wager_copper)
            elif m.winner == "opponent":
                col.losses += 1
            else:
                col.draws += 1
            if self._on_result:
                self._on_result(m)
            if self._on_persist:
                self._on_persist()

    def _on_rematch_click(self) -> None:
        if self.match is not None and self._on_rematch is not None:
            self._on_rematch(self.match)

    def _claim_prize(self, idx: int) -> None:
        m = self.match
        if m is None or not m.finished or m.winner != "player" or m.prize_claimed:
            return
        if not (0 <= idx < len(m.opponent_initial_hand)):
            return
        sid, is_holo = m.opponent_initial_hand[idx]
        col = self._get_collection()
        col.add_card(sid, holo=is_holo, qty=1)
        note_card_trade(sid, sold_by_player=False)
        m.prize_claimed = True
        spec = CARD_CATALOG[sid]
        tag = "Holographic " if is_holo else ""
        if self._on_status:
            self._on_status(f"Claimed {tag}{spec.name} Card into your Card Binder!")
        if self._on_persist:
            self._on_persist()
        self._refresh_match()

    def _refresh_match(self) -> None:
        from ursina import color

        m = self.match
        if m is None:
            return
        p_score, o_score = m.scores()
        self._title_text.text = f"Bestiary Cards — vs. {m.opponent_name}"
        self._subtitle_text.text = f"You (Blue): {p_score}   |   {m.opponent_name} (Red): {o_score}"

        n = m.board_size
        cell_w = 0.125 if n == 3 else 0.098
        cell_h = 0.166 if n == 3 else 0.130
        gap_x = 0.018 if n == 3 else 0.010
        gap_y = 0.014 if n == 3 else 0.008
        total_w = n * cell_w + (n - 1) * gap_x
        total_h = n * cell_h + (n - 1) * gap_y
        board_cx = -0.17
        board_cy = 0.070
        self._board_bg.position = (board_cx, board_cy)
        self._board_bg.scale = (total_w + 0.064, total_h + 0.040)
        ox = board_cx - total_w * 0.5 + cell_w * 0.5
        oy = board_cy + total_h * 0.5 - cell_h * 0.5

        sel_sid = (
            m.player_hand[self._selected_hand_idx].species_id
            if (self._selected_hand_idx is not None and 0 <= self._selected_hand_idx < len(m.player_hand))
            else None
        )

        phase = max(0, self._last_holo_phase)
        for idx, ui_c in enumerate(self._board_cells):
            if idx >= n * n:
                ui_c["btn"].enabled = False
                ui_c["lbl"].enabled = False
                ui_c["hint"].enabled = False
                continue
            r, c = divmod(idx, n)
            ui_c["r"], ui_c["c"] = r, c
            btn = ui_c["btn"]
            btn.enabled = True
            btn.scale = (cell_w, cell_h)
            cx = ox + c * (cell_w + gap_x)
            cy = oy - r * (cell_h + gap_y)
            btn.position = (cx, cy)
            btn.on_click = lambda rr=r, cc=c: self._click_board_cell(rr, cc)
            ui_c["lbl"].position = (cx, cy - cell_h * 0.35)
            ui_c["lbl"].scale = 0.52 if n == 3 else 0.44
            ui_c["hint"].position = (cx, cy)
            card = m.board[r][c]
            if card is not None:
                ui_c["art"].enabled = True
                ui_c["art"].texture = card_texture(card.species_id, owner=card.owner, holo=card.holo, holo_phase=phase)
                ui_c["lbl"].enabled = True
                ui_c["lbl"].text = card.spec.short_name
                ui_c["hint"].enabled = False
            else:
                ui_c["art"].enabled = False
                ui_c["lbl"].enabled = False
                if sel_sid is not None and not m.finished and m.turn == "player":
                    pvs = m.preview_flips("player", sel_sid, r, c)
                    flips = sum(1 for pv in pvs if pv.will_flip)
                    weak = any(pv.will_flip and pv.modifier > 0 for pv in pvs)
                    if flips > 0:
                        ui_c["hint"].enabled = True
                        ui_c["hint"].text = f"+{flips}!" if not weak else f"+{flips} WEAK!"
                    else:
                        ui_c["hint"].enabled = False
                else:
                    ui_c["hint"].enabled = False

        # Player hand strip along bottom (cleanly below the dark board panel)
        hand = m.player_hand
        hw, hh, hgap = 0.098, 0.130, 0.012
        htot = len(hand) * hw + max(0, len(hand) - 1) * hgap
        hx0 = board_cx - htot * 0.5 + hw * 0.5
        for hi, slot in enumerate(self._hand_slots):
            if hi >= len(hand):
                slot["btn"].enabled = False
                slot["lbl"].enabled = False
                continue
            hc = hand[hi]
            slot["btn"].enabled = True
            is_sel = hi == self._selected_hand_idx and not m.finished
            hx = hx0 + hi * (hw + hgap)
            hy = -0.322 + (0.012 if is_sel else 0.0)
            slot["btn"].position = (hx, hy)
            slot["btn"].color = color.rgba32(180, 146, 76, 250) if is_sel else color.rgba32(72, 50, 32, 235)
            slot["art"].enabled = True
            slot["art"].texture = card_texture(hc.species_id, owner="player", holo=hc.holo, holo_phase=phase)
            slot["lbl"].enabled = True
            slot["lbl"].position = (hx, hy - hh * 0.35)
            slot["lbl"].text = hc.spec.short_name

        # Right-side status & prizes (post-match Rematch & Edit Deck buttons only appear once finished)
        for pb in self._prize_btns:
            pb.enabled = False
        self._play_again_btn.enabled = bool(
            m.finished and self._on_rematch is not None and not str(m.opponent_id).startswith("tourney:")
        )
        self._rematch_btn.enabled = bool(m.finished)
        if m.finished:
            if m.winner == "player":
                wager_note = f"\nWon {format_copper(m.wager_copper)}!" if m.wager_copper > 0 else ""
                if not m.prize_claimed:
                    raw_status = f"VICTORY! ({p_score} - {o_score}){wager_note}\n\nPick 1 card from {m.opponent_name}'s hand:"
                    for pi, (sid, is_h) in enumerate(m.opponent_initial_hand[: len(self._prize_btns)]):
                        sp = CARD_CATALOG[sid]
                        pb = self._prize_btns[pi]
                        pb.enabled = True
                        pb.text = f"{'* HOLO ' if is_h else ''}{sp.name} (P{sp.power})"
                else:
                    raw_status = f"VICTORY! ({p_score} - {o_score}){wager_note}\n\nPrize claimed into your Card Binder."
            elif m.winner == "opponent":
                raw_status = f"DEFEAT ({p_score} - {o_score})\n\n{m.opponent_name} took the table. Try counter-elements!"
            else:
                raw_status = f"DRAW ({p_score} - {o_score})\n\nAn even match across the board."
        else:
            turn_str = "Your turn — pick a card and click an open square." if m.turn == "player" else f"{m.opponent_name} is thinking..."
            sel_note = ""
            if sel_sid is not None:
                sp = CARD_CATALOG[sel_sid]
                sel_note = f"\n\nSelected: {sp.name}\nPower {sp.power} · {sp.family} · {sp.element.value.title()}"
            raw_status = (
                f"{turn_str}{sel_note}\n\n"
                "Rules: Flip orthogonal neighbors (N/S/E/W) with higher Power.\n"
                "Element weakness: +3 (wins ties)\nElement resist: -2"
            )
        self._match_status.text = wrap_to_width(self._match_status, raw_status, 0.31)

    # --- Binder & Deck Builder ------------------------------------------------

    def _filtered_binder_entries(self) -> list[tuple[str, bool]]:
        col = self._get_collection()
        out: list[tuple[str, bool]] = []
        if self._binder_filter == "deck":
            return list(col.active_deck)
        for sid in ALL_CARD_IDS:
            has_h = col.count(sid, True) > 0
            has_n = col.count(sid, False) > 0
            if self._binder_filter == "holo":
                if has_h:
                    out.append((sid, True))
            elif self._binder_filter == "owned":
                if has_h:
                    out.append((sid, True))
                if has_n:
                    out.append((sid, False))
            else:
                out.append((sid, has_h))
        return out

    def _set_binder_filter(self, fkey: str) -> None:
        self._binder_filter = fkey
        self._binder_page = 0
        self._refresh_binder()

    def _step_binder_page(self, delta: int) -> None:
        entries = self._filtered_binder_entries()
        pages = max(1, math.ceil(len(entries) / self.BINDER_PER_PAGE))
        self._binder_page = max(0, min(pages - 1, self._binder_page + delta))
        self._refresh_binder()

    def _select_binder_card(self, sid: str, holo: bool) -> None:
        self._selected_species = sid
        self._selected_holo = holo
        self._refresh_binder()

    def _on_toggle_deck_selected(self) -> None:
        if self._selected_species is None:
            return
        col = self._get_collection()
        added = col.toggle_deck_card(self._selected_species, holo=self._selected_holo, max_size=DECK_SIZE_MASTER)
        if self._on_status:
            sp = CARD_CATALOG[self._selected_species]
            self._on_status(f"{'Added' if added else 'Removed'} {sp.name} {'to' if added else 'from'} Active Deck.")
        if self._on_persist:
            self._on_persist()
        self._refresh_binder()

    def _on_withdraw_selected(self) -> None:
        if self._selected_species is None:
            return
        col = self._get_collection()
        inv = self._get_inventory()
        ok, msg = col.withdraw_to_inventory(inv, self._selected_species, holo=self._selected_holo)
        if self._on_status:
            self._on_status(msg)
        if ok:
            if self._on_inventory_changed:
                self._on_inventory_changed()
            if self._on_persist:
                self._on_persist()
        self._refresh_binder()

    def _refresh_binder(self) -> None:
        from ursina import color

        col = self._get_collection()
        self._title_text.text = "Bestiary Card Binder"
        self._subtitle_text.text = (
            f"Collected: {col.total_unique()}/100  |  Holo: {col.total_holo_unique()}  |  "
            f"Deck: {len(col.active_deck)}/{DECK_SIZE_QUICK}  |  Value: {format_copper(col.collection_value_copper())}"
        )

        for fk, fb in self._filter_btns.items():
            fb.color = color.rgba32(138, 98, 48, 250) if fk == self._binder_filter else color.rgba32(78, 56, 38, 245)

        entries = self._filtered_binder_entries()
        pages = max(1, math.ceil(len(entries) / self.BINDER_PER_PAGE))
        self._binder_page = max(0, min(pages - 1, self._binder_page))
        self._page_label.text = f"Page {self._binder_page + 1} / {pages}"

        start = self._binder_page * self.BINDER_PER_PAGE
        slice_entries = entries[start : start + self.BINDER_PER_PAGE]
        phase = max(0, self._last_holo_phase)

        for idx, slot in enumerate(self._binder_slots):
            if idx >= len(slice_entries):
                slot["btn"].enabled = False
                slot["lbl"].enabled = False
                slot["cnt"].enabled = False
                continue
            sid, is_holo = slice_entries[idx]
            sp = CARD_CATALOG[sid]
            owned = col.count(sid, is_holo) if self._binder_filter in ("owned", "holo", "deck") else col.total_copies(sid)
            discovered = owned > 0
            slot["sid"], slot["holo"] = sid, is_holo
            slot["btn"].enabled = True
            slot["btn"].on_click = lambda s=sid, h=is_holo: self._select_binder_card(s, h)
            is_sel = sid == self._selected_species and is_holo == self._selected_holo
            slot["btn"].color = color.rgba32(176, 142, 74, 250) if is_sel else color.rgba32(74, 52, 34, 235)
            slot["art"].enabled = True
            slot["art"].texture = card_texture(sid, owner="neutral", holo=is_holo and discovered, holo_phase=phase, discovered=discovered)
            slot["lbl"].enabled = True
            slot["lbl"].text = sp.short_name if discovered else "???"
            slot["cnt"].enabled = True
            if discovered:
                n_c, h_c = col.count(sid, False), col.count(sid, True)
                in_d = " [D]" if (sid, is_holo) in col.active_deck else ""
                slot["cnt"].text = f"{'*' if h_c else ''}x{n_c + h_c}{in_d}"
            else:
                slot["cnt"].text = ""

        # Refresh inspector
        if self._selected_species is not None and self._selected_species in CARD_CATALOG:
            sid = self._selected_species
            sp = CARD_CATALOG[sid]
            n_cnt = col.count(sid, False)
            h_cnt = col.count(sid, True)
            # Fall back to whichever edition is owned if selected isn't
            if self._selected_holo and h_cnt <= 0 and n_cnt > 0:
                self._selected_holo = False
            elif not self._selected_holo and n_cnt <= 0 and h_cnt > 0:
                self._selected_holo = True
            owned_this = col.count(sid, self._selected_holo) > 0
            discovered = (n_cnt + h_cnt) > 0
            self._insp_art.enabled = True
            self._insp_art.texture = card_texture(
                sid, owner="neutral", holo=self._selected_holo and owned_this, holo_phase=phase, discovered=discovered
            )
            self._insp_card_lbl.enabled = True
            self._insp_card_lbl.text = sp.short_name if discovered else "???"
            if discovered:
                from core.card_catalog import card_market_multiplier, card_trade_value

                val = card_trade_value(sid, holo=self._selected_holo)
                mult = card_market_multiplier(sid, holo=self._selected_holo)
                pct = int(round((mult - 1.0) * 100))
                trend = f"Hot (+{pct}%)" if pct >= 15 else (f"Abundant ({pct}%)" if pct <= -15 else "Steady")
                ed = "* Holographic" if self._selected_holo else "Standard"
                self._insp_text.text = (
                    f"{sp.name}\n"
                    f"Edition: {ed}\n"
                    f"Power: {sp.power}  |  {sp.family}\n"
                    f"Element: {sp.element.value.title()}  |  {sp.rarity.title()}\n"
                    f"Region: {sp.region_hint}\n"
                    f"Owned: {n_cnt} Std, {h_cnt} Holo\n"
                    f"Trade Value: {format_copper(val)}\n"
                    f"Market: {trend}"
                )
                self._deck_toggle_btn.enabled = owned_this
                in_deck = (sid, self._selected_holo) in col.active_deck
                self._deck_toggle_btn.text = "Remove from Deck" if in_deck else "Add to Active Deck"
                self._withdraw_btn.enabled = owned_this
            else:
                self._insp_text.text = f"Undiscovered Card\n\nRegion hint: {sp.region_hint}\nFamily: {sp.family}"
                self._deck_toggle_btn.enabled = False
                self._withdraw_btn.enabled = False
        else:
            self._insp_art.enabled = False
            self._insp_card_lbl.enabled = False
            self._deck_toggle_btn.enabled = False
            self._withdraw_btn.enabled = False
