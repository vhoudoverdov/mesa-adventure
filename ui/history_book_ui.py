"""Scrollable Chronicle of World History book modal opened inside Crownwatch Library."""
from __future__ import annotations


from ursina import Entity, Mesh, Text, Vec3, camera, color, mouse, window

from core.history import HISTORY_CATEGORIES, PRICE_GROUPS, WorldHistory
from core.currency import format_copper
from core.market import INDEX_MAX, INDEX_MIN
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton

# The Chronicle's category tabs plus the Treasure Ledger (most valuable items; see `core/item_market.py`).
TREASURE_TAB = "treasures"
# Guild table, current Moot and the Realm Leaders (see `core/guilds.py`).
STANDINGS_TAB = "standings"
BOOK_TABS: tuple[str, ...] = (*HISTORY_CATEGORIES, TREASURE_TAB, STANDINGS_TAB)
_RANKED_TABS = (TREASURE_TAB, STANDINGS_TAB)
_RARITY_RGB: dict[str, tuple[int, int, int]] = {
    "sacred": (150, 38, 46), "renowned": (118, 62, 150), "magic": (36, 86, 150), "common": (52, 36, 24),
}
_TREND_MARK: dict[int, str] = {1: "(+)", 0: "(=)", -1: "(-)"}

# Economy-tab price chart (lines are one cheap `Mesh` each, rebuilt only when the tab is painted).
_CHART_RGB: dict[str, tuple[int, int, int]] = {
    "fish": (38, 98, 170),
    "herbs": (42, 120, 52),
    "hides": (176, 122, 74),
    "wood": (118, 78, 44),
    "food": (196, 104, 28),
    "potions": (128, 52, 150),
    "ore": (110, 112, 120),
}
_CHART_X0, _CHART_X1 = -0.50, 0.49
_CHART_Y0, _CHART_Y1 = 0.040, 0.190          # bottom / top of the plot area
_ECON_VISIBLE_LINES: int = 9                 # text lines left under the chart
_ECON_TOP_Y: float = 0.012


from ui.theme import ui_layer as _ui_layer
from ui.theme import wrap_to_width


class HistoryBookUI:
    """Parchment-styled scrollable World History book overlay with category filters."""

    _VISIBLE_LINES: int = 18   # text rows built; `self._vis` rows are shown (fewer under the economy chart)
    _TEXT_W: float = 1.0       # widest a scrollable line may draw, from its left edge to just short of the scrollbar
    _PANEL_W: float = 1.22     # leather cover size; the window is dragged as one unit (backdrop stays put)
    _PANEL_H: float = 0.84
    _TRACK_X: float = 0.518
    _TRACK_Y: float = -0.030
    _TRACK_H: float = 0.421
    _TRACK_W: float = 0.026
    _ARROW_H: float = 0.026
    _ARROW_UP_Y: float = 0.2035
    _ARROW_DN_Y: float = -0.2635
    AUTO_REFRESH_SECONDS: float = 20.0

    def __init__(self, on_close=None) -> None:
        self._on_close = on_close
        self._auto_timer: float = 0.0
        self.is_open: bool = False
        self._history: WorldHistory | None = None
        self._item_market = None
        self._guilds = None
        self._frontier_outposts = None
        self._category: str = "all"
        self._scroll_offset: int = 0
        self._dragging_scroll: bool = False
        self._scroll_drag_offset_y: float = 0.0
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._panel_drag_offset: tuple[float, float] = (0.0, 0.0)
        self._wrapped_lines: list[tuple[str, tuple[int, int, int]]] = []
        self._vis: int = self._VISIBLE_LINES
        self._built: bool = False

        self.root = Entity(parent=camera.ui, enabled=False)
        # The backdrop lives outside `root` so dragging the book never moves the dimmed screen cover.
        self._backdrop_root = Entity(parent=camera.ui, enabled=False)

    def _ensure_built(self) -> None:
        """Lazily construct the Chronicle's 2D widgets on first open to cut boot time & idle UI nodes."""
        if self._built:
            return
        self._built = True

        # Dimmed backdrop (blocks clicks behind modal)
        _ui_layer(
            Entity(
                parent=self._backdrop_root,
                model="quad",
                collider="box",
                position=(0.0, 0.0, -0.18),
                scale=(2.2, 1.2),
                color=color.rgba32(8, 8, 12, 165),
            ),
            130,
        )
        # Leather outer cover & warm parchment inner page
        self._unlock_frame = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.19),
                scale=(self._PANEL_W + 0.024, self._PANEL_H + 0.024),
                color=color.rgba32(252, 206, 76, 235),
                enabled=False,
            ),
            131,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.20),
                scale=(1.22, 0.84),
                color=color.rgba32(62, 34, 24, 252),
            ),
            132,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.21),
                scale=(1.16, 0.78),
                color=color.rgba32(238, 224, 192, 252),
            ),
            134,
        )

        # Book header + live calendar date
        self.title_text = _ui_layer(
            Text(
                parent=self.root,
                text="CHRONICLE OF WORLD HISTORY",
                origin=(0, 0),
                position=(0.0, 0.345, -0.25),
                scale=1.02,
                color=color.rgb32(68, 36, 20),
                use_tags=False,
            ),
            140,
        )
        self.date_text = _ui_layer(
            Text(
                parent=self.root,
                text="Year 0, Day 0, Spring  |  17:30  |  Crownwatch Library",
                origin=(0, 0),
                position=(0.0, 0.305, -0.25),
                scale=0.68,
                color=color.rgb32(114, 78, 46),
                use_tags=False,
            ),
            140,
        )

        # Category filter tabs
        self._tab_bgs: dict[str, Entity] = {}
        self._tab_txts: dict[str, Text] = {}
        tab_labels = {
            "all": "All",
            "travel": "Travel",
            "inn": "Inn",
            "gathering": "Gathering",
            "world": "World",
            "economy": "Economy",
            TREASURE_TAB: "Treasures",
            STANDINGS_TAB: "Standings",
        }
        tab_step = 0.137
        start_x = -tab_step * (len(BOOK_TABS) - 1) / 2.0
        for i, cat in enumerate(BOOK_TABS):
            tx = start_x + i * tab_step
            bg = _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    collider="box",
                    position=(tx, 0.252, -0.24),
                    scale=(0.130, 0.040),
                    color=color.rgba32(186, 162, 122, 235),
                    on_click=(lambda c=cat: self.set_category(c)),
                ),
                138,
            )
            txt = _ui_layer(
                Text(
                    parent=self.root,
                    text=tab_labels[cat],
                    origin=(0, 0),
                    position=(tx, 0.252, -0.26),
                    scale=0.68,
                    color=color.rgb32(48, 30, 18),
                    use_tags=False,
                ),
                142,
            )
            self._tab_bgs[cat] = bg
            self._tab_txts[cat] = txt

        # Shared window chrome: padlock (unlock to drag) + close, on the far top-right edge like other windows
        hw, hh = self._PANEL_W * 0.5, self._PANEL_H * 0.5
        self._close_btn = CloseToggleButton(
            parent=self.root, position=(hw - 0.060, hh - 0.050, -0.27), on_click=self.close, size=0.026, base_order=150
        )
        self._lock_btn = PadlockToggleButton(
            parent=self.root, position=(hw - 0.092, hh - 0.050, -0.27), on_click=self.toggle_lock, size=0.026, base_order=150, locked=True
        )

        # Subtle parchment ink well behind scrollable lines
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, -0.028, -0.22),
                scale=(1.08, 0.49),
                color=color.rgba32(226, 210, 174, 240),
            ),
            136,
        )

        # Scrollable text lines
        self._line_texts: list[Text] = []
        top_y = 0.192
        line_step = 0.0252
        for i in range(self._VISIBLE_LINES):
            t = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    origin=(-0.5, 0.0),
                    position=(-0.515, top_y - i * line_step, -0.25),
                    scale=0.64,
                    color=color.rgb32(44, 30, 20),
                    use_tags=False,
                ),
                142,
            )
            self._line_texts.append(t)

        # Economy price chart: plot backdrop, fair-value baseline, one line mesh + legend label per series
        self._chart_root = Entity(parent=self.root, enabled=False)
        _ui_layer(
            Entity(
                parent=self._chart_root,
                model="quad",
                position=((_CHART_X0 + _CHART_X1) / 2, (_CHART_Y0 + _CHART_Y1) / 2, -0.235),
                scale=(_CHART_X1 - _CHART_X0, _CHART_Y1 - _CHART_Y0),
                color=color.rgba32(36, 28, 22, 238),
            ),
            137,
        )
        base_y = _CHART_Y0 + (1.0 - INDEX_MIN) / (INDEX_MAX - INDEX_MIN) * (_CHART_Y1 - _CHART_Y0)
        _ui_layer(
            Entity(
                parent=self._chart_root,
                model="quad",
                position=((_CHART_X0 + _CHART_X1) / 2, base_y, -0.238),
                scale=(_CHART_X1 - _CHART_X0, 0.0016),
                color=color.rgba32(214, 196, 150, 150),
            ),
            138,
        )
        self._chart_lines: dict[str, Entity] = {}
        self._chart_labels: dict[str, Text] = {}
        for i, grp in enumerate(PRICE_GROUPS):
            self._chart_lines[grp] = _ui_layer(
                Entity(parent=self._chart_root, model=Mesh(vertices=[Vec3(0, 0, 0), Vec3(0, 0, 0)], mode="line", thickness=2),
                       z=-0.245, color=color.rgb32(*_CHART_RGB[grp])),
                139,
            )
            self._chart_labels[grp] = _ui_layer(
                Text(
                    parent=self._chart_root,
                    text="",
                    origin=(-0.5, 0.0),
                    position=(_CHART_X0 + 0.01 + i * (_CHART_X1 - _CHART_X0) / len(PRICE_GROUPS), _CHART_Y1 + 0.008, -0.25),
                    scale=0.62,
                    color=color.rgb32(*_CHART_RGB[grp]),
                    use_tags=False,
                ),
                142,
            )
        self._chart_note = _ui_layer(
            Text(
                parent=self._chart_root,
                text="",
                origin=(0, 0),
                position=((_CHART_X0 + _CHART_X1) / 2, (_CHART_Y0 + _CHART_Y1) / 2, -0.25),
                scale=0.62,
                color=color.rgb32(222, 205, 168),
                use_tags=False,
            ),
            142,
        )

        # Vertical scrollbar (same hit-test/drag model as the quest log: arrows, track, draggable thumb)
        for ay, glyph in ((self._ARROW_UP_Y, "^"), (self._ARROW_DN_Y, "v")):
            _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(self._TRACK_X, ay, -0.24),
                    scale=(self._TRACK_W, self._ARROW_H),
                    color=color.rgba32(118, 84, 52, 240),
                ),
                138,
            )
            _ui_layer(
                Text(
                    parent=self.root,
                    text=glyph,
                    origin=(0, 0),
                    position=(self._TRACK_X, ay, -0.26),
                    scale=0.62,
                    color=color.rgb32(250, 240, 220),
                    use_tags=False,
                ),
                142,
            )
        self._scroll_track = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(self._TRACK_X, self._TRACK_Y, -0.24),
                scale=(self._TRACK_W, self._TRACK_H),
                color=color.rgba32(182, 160, 122, 235),
            ),
            138,
        )
        self._thumb_h: float = self._TRACK_H
        self._thumb_y: float = self._TRACK_Y
        self._scroll_thumb = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(self._TRACK_X, self._TRACK_Y, -0.25),
                scale=(self._TRACK_W * 0.84, self._TRACK_H),
                color=color.rgba32(114, 72, 42, 248),
            ),
            140,
        )

        # Quick Top / Latest jump buttons & footer status
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(-0.46, -0.325, -0.24),
                scale=(0.11, 0.042),
                color=color.rgba32(118, 84, 52, 240),
                on_click=(lambda: self.scroll_to_ratio(0.0)),
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Top",
                origin=(0, 0),
                position=(-0.46, -0.325, -0.26),
                scale=0.64,
                color=color.rgb32(250, 240, 220),
                use_tags=False,
            ),
            142,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(-0.33, -0.325, -0.24),
                scale=(0.12, 0.042),
                color=color.rgba32(118, 84, 52, 240),
                on_click=(lambda: self.scroll_to_ratio(1.0)),
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Latest",
                origin=(0, 0),
                position=(-0.33, -0.325, -0.26),
                scale=0.64,
                color=color.rgb32(250, 240, 220),
                use_tags=False,
            ),
            142,
        )

        self.footer_text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0.5, 0.0),
                position=(0.52, -0.325, -0.25),
                scale=0.62,
                color=color.rgb32(102, 70, 42),
                use_tags=False,
            ),
            140,
        )

    def open(self, history: WorldHistory, item_market=None, guilds=None, frontier_outposts=None) -> None:
        self._ensure_built()
        self._history = history
        self._item_market = item_market
        self._guilds = guilds
        self._frontier_outposts = frontier_outposts
        self._auto_timer = 0.0
        self.is_open = True
        self.root.enabled = True
        self._backdrop_root.enabled = True
        self.refresh(scroll_to_bottom=True)

    def close(self) -> None:
        if not self.is_open:
            return
        self._dragging_scroll = False
        self._dragging_panel = False
        self.is_open = False
        self.root.enabled = False
        self._backdrop_root.enabled = False
        if self._on_close is not None:
            self._on_close()

    def set_category(self, category: str) -> None:
        if category in BOOK_TABS:
            self._category = category
            self.refresh(scroll_to_bottom=True)

    def cycle_tab(self) -> None:
        self.set_category(BOOK_TABS[(BOOK_TABS.index(self._category) + 1) % len(BOOK_TABS)])

    def scroll(self, delta_lines: int) -> None:
        max_off = max(0, len(self._wrapped_lines) - self._vis)
        self._scroll_offset = max(0, min(max_off, self._scroll_offset + int(delta_lines)))
        self._paint_visible()

    def scroll_to_ratio(self, ratio: float) -> None:
        """Jump scroll offset to normalized `[0.0 .. 1.0]` position (0.0 = top, 1.0 = bottom)."""
        max_off = max(0, len(self._wrapped_lines) - self._vis)
        r = max(0.0, min(1.0, float(ratio)))
        self._scroll_offset = int(round(r * max_off))
        self._paint_visible()

    def toggle_lock(self) -> bool:
        """Toggle whether the window is locked in place or draggable."""
        self._ensure_built()
        self.panel_locked = not self.panel_locked
        self._unlock_frame.enabled = not self.panel_locked
        if self.panel_locked:
            self._dragging_panel = False
        self._lock_btn.set_locked(self.panel_locked)
        return self.panel_locked

    def is_pointer_over(self) -> bool:
        if not self.root.enabled:
            return False
        return (
            abs(float(mouse.x) - float(self.root.x)) <= self._PANEL_W * 0.5
            and abs(float(mouse.y) - float(self.root.y)) <= self._PANEL_H * 0.5
        )

    def _local_mouse(self) -> tuple[float, float]:
        return float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y)

    def _ratio_from_center_y(self, center_y: float) -> float:
        travel = max(0.0, self._TRACK_H - self._thumb_h)
        if travel <= 1e-5:
            return 0.0
        top_center = self._TRACK_Y + travel * 0.5
        return max(0.0, min(1.0, (top_center - center_y) / travel))

    def _hit_arrow(self, mx: float, my: float, arrow_y: float) -> bool:
        return abs(mx - self._TRACK_X) <= self._TRACK_W * 0.70 and abs(my - arrow_y) <= self._ARROW_H * 0.65

    def _hit_track(self, mx: float, my: float) -> bool:
        return (
            abs(mx - self._TRACK_X) <= self._TRACK_W * 0.85
            and abs(my - self._TRACK_Y) <= self._TRACK_H * 0.5
        )

    def _handle_scrollbar_press(self) -> bool:
        mx, my = self._local_mouse()
        if self._hit_arrow(mx, my, self._ARROW_UP_Y):
            self.scroll(-1)
            return True
        if self._hit_arrow(mx, my, self._ARROW_DN_Y):
            self.scroll(1)
            return True
        if self._hit_track(mx, my) and len(self._wrapped_lines) > self._vis:
            self._dragging_scroll = True
            if abs(my - self._thumb_y) <= self._thumb_h * 0.5 + 0.004:
                self._scroll_drag_offset_y = self._thumb_y - my
            else:
                self._scroll_drag_offset_y = 0.0
                self.scroll_to_ratio(self._ratio_from_center_y(my))
            return True
        return False

    def update(self) -> None:
        """Per-frame: drag the scrollbar thumb and (when unlocked) the whole window while left mouse is held."""
        if not self.is_open:
            self._dragging_scroll = False
            self._dragging_panel = False
            return
        if self._dragging_scroll:
            if not mouse.left:
                self._dragging_scroll = False
            else:
                _, my = self._local_mouse()
                self.scroll_to_ratio(self._ratio_from_center_y(my + self._scroll_drag_offset_y))
        self._update_panel_drag()

    def _update_panel_drag(self) -> None:
        if self.panel_locked or not mouse.left or self._dragging_scroll:
            self._dragging_panel = False
            return
        mx, my = float(mouse.x), float(mouse.y)
        if not self._dragging_panel:
            if (
                self.is_pointer_over()
                and not (self._close_btn.is_pointer_over() or self._lock_btn.is_pointer_over())
                and not self._pointer_over_interactive()
            ):
                self._dragging_panel = True
                self._panel_drag_offset = (float(self.root.x) - mx, float(self.root.y) - my)
        if self._dragging_panel:
            ar = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
            max_x = max(0.25, ar * 0.5 - self._PANEL_W * 0.5 - 0.02)
            max_y = max(0.02, 0.5 - self._PANEL_H * 0.5 - 0.02)
            self.root.x = max(-max_x, min(max_x, mx + self._panel_drag_offset[0]))
            self.root.y = max(-max_y, min(max_y, my + self._panel_drag_offset[1]))

    def _pointer_over_interactive(self) -> bool:
        """Scrollbar / tab strip / Top-Latest buttons must not start a window drag."""
        mx, my = self._local_mouse()
        if abs(mx - self._TRACK_X) <= self._TRACK_W and -0.29 <= my <= 0.22:
            return True
        return abs(my - 0.252) <= 0.024 or (abs(my + 0.325) <= 0.024 and -0.52 <= mx <= -0.27)

    def tick(self, dt: float) -> None:
        """Gentle live refresh while open (every `AUTO_REFRESH_SECONDS`), as if the book were re-opened.

        Re-reads the active tab and redraws the price chart. A reader scrolled up keeps their place;
        one sitting at the bottom follows new entries. Cost is negligible: one list filter, a
        text rewrite of <=18 rows and one small line-mesh regenerate per refresh.
        """
        if not self.is_open:
            self._auto_timer = 0.0
            return
        self.update()  # always driven from here: the book also opens outside the library zone
        self._auto_timer += dt
        if self._auto_timer < self.AUTO_REFRESH_SECONDS:
            return
        self._auto_timer = 0.0
        if self._dragging_scroll:
            return
        # Treasures is a ranked list (newest-first logic does not apply): live refresh keeps the reader's place.
        at_bottom = self._category not in _RANKED_TABS and self._scroll_offset >= max(
            0, len(self._wrapped_lines) - self._vis
        )
        self.refresh(scroll_to_bottom=at_bottom)

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        if key == "left mouse down":
            return self._handle_scrollbar_press()
        if key == "left mouse up" and self._dragging_scroll:
            self._dragging_scroll = False
            return True
        if key in ("scroll up", "up arrow", "w"):
            self.scroll(-3)
            return True
        if key in ("scroll down", "down arrow", "s"):
            self.scroll(3)
            return True
        if key == "page up":
            self.scroll(-self._vis)
            return True
        if key == "page down":
            self.scroll(self._vis)
            return True
        return False

    def refresh(self, scroll_to_bottom: bool = False) -> None:
        if not self._built:
            return
        if self._history is None:
            return
        self.date_text.text = f"{self._history.calendar.format_full()}  |  Crownwatch Library"

        for cat, bg in self._tab_bgs.items():
            active = cat == self._category
            bg.color = color.rgba32(94, 54, 32, 248) if active else color.rgba32(198, 176, 138, 232)
            self._tab_txts[cat].color = color.rgb32(252, 236, 198) if active else color.rgb32(58, 38, 24)

        econ = self._category == "economy"
        self._vis = _ECON_VISIBLE_LINES if econ else self._VISIBLE_LINES
        top_y = _ECON_TOP_Y if econ else 0.192
        for i, t in enumerate(self._line_texts):
            t.y = top_y - i * 0.0252
        self._chart_root.enabled = econ
        if econ:
            self._update_chart()

        cat_colors = {
            "economy": (28, 108, 58),
            "travel": (38, 78, 122),
            "inn": (128, 56, 32),
            "gathering": (42, 98, 52),
            "world": (68, 44, 28),
        }
        treasures = self._category == TREASURE_TAB
        standings = self._category == STANDINGS_TAB
        entries = [] if (treasures or standings) else self._history.filtered(self._category)
        wrapped: list[tuple[str, tuple[int, int, int]]] = []
        if treasures:
            wrapped = self._treasure_lines()
        elif standings:
            wrapped = self._standings_lines()
        elif not entries:
            wrapped.append(("No chronicle entries recorded in this category yet.", (112, 86, 58)))
        else:
            for e in entries:
                rgb = cat_colors.get(e.category, (52, 36, 24))
                full = e.format_line()
                for ln in self._wrap(full, "             "):
                    wrapped.append((ln, rgb))

        self._wrapped_lines = wrapped
        max_off = max(0, len(self._wrapped_lines) - self._vis)
        if (treasures or standings) and scroll_to_bottom:
            self._scroll_offset = 0  # the Treasures list is ranked: open on the most valuable piece
        elif scroll_to_bottom:
            self._scroll_offset = max_off
        else:
            self._scroll_offset = max(0, min(max_off, self._scroll_offset))
        self._paint_visible()

    def _wrap(self, text: str, indent: str) -> list[str]:
        return wrap_to_width(self._line_texts[0], text, self._TEXT_W, indent).split("\n")

    def _standings_lines(self) -> list[tuple[str, tuple[int, int, int]]]:
        """Guild table for the running Moot plus the Realm Leaders (see `core/guilds.py`)."""
        from core.guilds import GUILD_BY_ID, MOOT_HOURS

        g = self._guilds
        if g is None:
            return [("The Moot board is not available.", (112, 86, 58))]
        left_days = max(0.0, MOOT_HOURS - g.hours_in_moot) / 24.0
        out: list[tuple[str, tuple[int, int, int]]] = [
            (f"Moot {g.moot_no + 1}: the guilds of the realm, {left_days:.1f} days to the count.", (68, 36, 20)),
            ("", (52, 36, 24)),
        ]
        for rank, (spec, st) in enumerate(g.ranked_guilds(), 1):
            head = f"{rank}. {spec.name.capitalize()}  {g.standing_score(spec.guild_id):.1f} pts per member"
            tail = f"      {g.member_count(spec.guild_id)} members, renown {st.renown}, {st.titles} Moot title{'s' if st.titles != 1 else ''}"
            out.append((head, spec.rgb))
            out.append((tail, (96, 70, 46)))
        out.append(("", (52, 36, 24)))
        out.append(("The Realm Leaders (lifetime deeds):", (68, 36, 20)))
        for row in g.leaders():
            spec = GUILD_BY_ID.get(row.guild_id)
            tag = "no guild" if spec is None else spec.name
            rgb = (150, 52, 28) if row.is_player else (52, 36, 24)
            out.append((f"{row.rank:>2}. {row.handle}  {row.deeds} deeds  ({tag})", rgb))
        rank = g.player_rank()
        if rank is not None and rank > 10:
            out.append((f"    ... you stand {rank} on the board with {int(g.player_deeds)} deeds.", (150, 52, 28)))
        elif rank is None:
            out.append(("    You have not yet earned a place on the board; gather and hunt to climb it.", (112, 86, 58)))

        fo = self._frontier_outposts
        if fo is not None:
            from core.frontier_outposts_site import (
                HOSTILE_OUTPOST_STAGES,
                OUTPOST_SITES,
                next_tier_progress,
                outpost_tier_title,
            )

            fx = fo.frontline_effects()
            total = max(1, fx.explorers_held + fx.contested + fx.raiders_held)
            bar_w = 18
            e_n = round(bar_w * fx.explorers_held / total)
            c_n = round(bar_w * fx.contested / total)
            r_n = max(0, bar_w - e_n - c_n)
            bar_str = "[" + ("=" * e_n) + ("!" * c_n) + ("-" * r_n) + "]"
            out.append(("", (52, 36, 24)))
            out.append((f"Frontier War-Table — {fx.label}  {bar_str}", (68, 36, 20)))
            out.append((f"    {fx.summary}", (112, 78, 46)))
            for site in OUTPOST_SITES:
                ost = fo.state_for(site.site_id)
                title = outpost_tier_title(ost.stage, ost.tier, site.primary_biome)
                days = fo.tenure_days(site.site_id)
                ten = f"held {days}d" if days >= 1 else "newly shifted"
                nxt_t, nxt_frac = next_tier_progress(ost.tier, ost.build_hours)
                prog = f", T{nxt_t} {int(round(nxt_frac * 100))}%" if (nxt_t is not None and ost.stage != "sacked") else ""
                if ost.skirmish is not None:
                    rgb = (176, 98, 22)
                    desc = f"    {site.name}: CONTESTED [T{ost.tier} {title}] (skirmish underway)"
                elif ost.stage in HOSTILE_OUTPOST_STAGES:
                    rgb = (156, 44, 42)
                    gband = fo.garrison_band_for(site.site_id)
                    who = gband.label if gband is not None else "raiders"
                    sab = ", Sabotaged" if ost.sabotaged else ""
                    desc = f"    {site.name}: [T{ost.tier}] {title} ({who}, {ten}{prog}{sab})"
                else:
                    g_spec = GUILD_BY_ID.get(ost.sponsor_guild)
                    g_lbl = g_spec.name if g_spec is not None else "surveyors"
                    rgb = g_spec.rgb if g_spec is not None else (52, 78, 52)
                    desc = f"    {site.name}: [T{ost.tier}] {title} ({g_lbl}, {ten}{prog})"
                out.append((desc, rgb))
        return out

    def _treasure_lines(self) -> list[tuple[str, tuple[int, int, int]]]:
        """Text rows for the Treasure Ledger: the 20 dearest pieces in the realm, two rows each."""
        im = self._item_market
        if im is None:
            return [("The treasure ledger is not available.", (112, 86, 58))]
        out: list[tuple[str, tuple[int, int, int]]] = [
            ("The Treasure Ledger: the twenty dearest pieces in the realm.", (68, 36, 20)),
        ]
        fashion = im.current_fashion()
        out.append((f"Collectors are chasing {fashion}." if fashion else "Collectors' tastes are ordinary just now.", (114, 78, 46)))
        out.append(("", (52, 36, 24)))
        try:
            on_block = im.auction.lot_uids()
        except AttributeError:
            on_block = set()
        for rank, lot in enumerate(im.top_lots(20), 1):
            rgb = _RARITY_RGB.get(lot.rarity, _RARITY_RGB["common"])
            head = f"{rank:>2}. {lot.name} ({lot.rarity.title()})  {format_copper(int(lot.value))} {_TREND_MARK[lot.trend]}"
            if lot.uid in on_block:
                head += "  [on the block]"
            for ln in self._wrap(head, "      "):
                out.append((ln, rgb))
            mods = ", ".join(lot.tags) if lot.tags else "no enchantments"
            sold = f"{lot.trades} sale{'s' if lot.trades != 1 else ''}"
            tail = f"      {mods}; {im.status_clause(lot)}, {sold}" + (" (once yours)" if lot.player_origin else "")
            for ln in self._wrap(tail, "      "):
                out.append((ln, (96, 70, 46)))
        return out

    def _update_chart(self) -> None:
        """Redraw the price-index lines (1.0 = fair value) from `WorldHistory.price_series`."""
        series = self._history.price_series if self._history is not None else {}
        enough = any(len(v) >= 2 for v in series.values())
        self._chart_note.text = "" if enough else "Prices are still being gathered..."
        span = INDEX_MAX - INDEX_MIN
        for grp, ent in self._chart_lines.items():
            pts = series.get(grp, [])
            n = len(pts)
            ent.enabled = n >= 2
            if n >= 2:
                verts = [
                    Vec3(
                        _CHART_X0 + (_CHART_X1 - _CHART_X0) * i / (n - 1),
                        _CHART_Y0 + (_CHART_Y1 - _CHART_Y0) * max(0.0, min(1.0, (v - INDEX_MIN) / span)),
                        0,
                    )
                    for i, v in enumerate(pts)
                ]
                ent.model.vertices = verts  # reuse the Mesh built in __init__; only the vertex list changes
                ent.model.generate()
            cur = f"{pts[-1] * 100:.0f}%" if pts else "--"
            self._chart_labels[grp].text = f"{grp.title()} {cur}"

    def _paint_visible(self) -> None:
        total = len(self._wrapped_lines)
        start = self._scroll_offset
        end = min(total, start + self._vis)
        for i in range(self._VISIBLE_LINES):
            idx = start + i if i < self._vis else total
            if idx < total:
                ln, rgb = self._wrapped_lines[idx]
                self._line_texts[i].text = ln
                self._line_texts[i].color = color.rgb32(*rgb)
            else:
                self._line_texts[i].text = ""
        # Update proportional scrollbar thumb height & vertical position
        max_off = max(0, total - self._vis)
        if max_off <= 0:
            thumb_h = self._TRACK_H
            thumb_y = self._TRACK_Y
        else:
            thumb_h = max(0.048, self._TRACK_H * (self._vis / max(1, total)))
            travel = self._TRACK_H - thumb_h
            ratio = start / max_off
            thumb_y = (self._TRACK_Y + travel * 0.5) - ratio * travel
        self._thumb_h = thumb_h
        self._thumb_y = thumb_y
        self._scroll_thumb.scale_y = thumb_h
        self._scroll_thumb.y = thumb_y
        self._scroll_thumb.color = (
            color.rgba32(150, 100, 60, 252) if self._dragging_scroll else color.rgba32(114, 72, 42, 248)
        )

        if self._category == STANDINGS_TAB:
            n_entries = len(self._wrapped_lines)
            unit = "rows"
        elif self._category == TREASURE_TAB:
            n_entries = min(20, len(self._item_market.lots)) if self._item_market is not None else 0
            unit = "treasures"
        else:
            n_entries = len(self._history.filtered(self._category)) if self._history is not None else 0
            unit = "events"
        self.footer_text.text = f"Lines {start + 1}-{max(start + 1, end)}/{max(1, total)} ({n_entries} {unit})  |  Drag Bar / Wheel"
