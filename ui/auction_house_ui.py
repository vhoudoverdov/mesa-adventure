"""Crownwatch Auction House window: browse / bid / buy out, track bids, list your own gear, collect claims.

The window is a thin view over `core/auction_house.py` (all rules live there; this file only does the money and
inventory bookkeeping the pure API leaves to the caller). Opened from the auctioneer's context menu; Esc / F closes.
Mouse only: rows and buttons are clickable quads, the wheel scrolls the list, and price fields use +/- buttons
(no text entry), matching the other window-style UIs.
"""
from __future__ import annotations

from typing import Any, Callable

from ursina import Entity, Text, camera, color, mouse, window

from core.auction_house import (
    DURATIONS,
    MAX_PLAYER_LISTINGS,
    PLAYER,
    SALE_CUT,
    Listing,
    SupplyLot,
    deposit_for,
    is_consignable,
    is_listable,
    min_raise,
    supply_price_cap,
)
from core.currency import format_copper
from core.item_market import _PATRON_BY_ID
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton

TABS: tuple[tuple[str, str], ...] = (
    ("browse", "Browse"), ("bids", "My Bids"), ("watch", "Watching"), ("mine", "My Auctions"), ("sell", "Sell"), ("supplies", "Supplies"), ("history", "Sold"),
)
SORTS: tuple[tuple[str, str], ...] = (("ending", "Ending soon"), ("price", "Price"), ("rarity", "Rarity"))
_RARITY_RGB: dict[str, tuple[int, int, int]] = {
    "sacred": (150, 38, 46), "renowned": (118, 62, 150), "magic": (36, 86, 150), "common": (52, 36, 24),
}
CATS: tuple[tuple[str, str], ...] = (
    ("", "All gear"), ("weapon", "Weapons"), ("armor", "Armor"), ("shield", "Shields"), ("trinket", "Trinkets"),
)
_ROWS = 10
_ROW_H = 0.0385
_LIST_X0 = -0.555
_LIST_W = 0.58


from ui.theme import ui_layer as _ui_layer


class _Button:
    """A clickable quad + label. `show(False)` hides both (hidden quads cannot be clicked)."""

    def __init__(self, parent: Entity, x: float, y: float, w: float, h: float, label: str,
                 on_click: Callable[[], None], rgb: tuple[int, int, int] = (118, 84, 52), order: int = 138) -> None:
        self.bg = _ui_layer(Entity(parent=parent, model="quad", collider="box", position=(x, y, -0.24),
                                   scale=(w, h), color=color.rgba32(*rgb, 240), on_click=on_click), order)
        self.txt = _ui_layer(Text(parent=parent, text=label, origin=(0, 0), position=(x, y, -0.26), scale=0.64,
                                  color=color.rgb32(250, 240, 220), use_tags=False), order + 4)

    def show(self, on: bool) -> None:
        self.bg.enabled = on
        self.txt.enabled = on

    def label(self, text: str) -> None:
        self.txt.text = text


class AuctionHouseUI:
    """Parchment auction window. See the module docstring."""

    _PANEL_W = 1.22
    _PANEL_H = 0.84

    def __init__(self, on_close: Callable[[], None] | None = None) -> None:
        self._on_close = on_close
        self.is_open = False
        self.panel_locked = True
        self._dragging_panel = False
        self._drag_off = (0.0, 0.0)
        self._ah: Any = None
        self._market: Any = None
        self._inv: Any = None
        self._cur: Any = None
        self._toast: Callable[[str], None] = lambda m: None
        self._persist: Callable[[], None] = lambda: None
        self._tab = "browse"
        self._sort_i = 0
        self._cat_i = 0
        self._rows: list[Any] = []
        self._sel = -1
        self._scroll = 0
        self._bid = 0
        self._start = 1
        self._buyout = 0
        self._dur_i = 1
        self._auto = 0.0

        self.root = Entity(parent=camera.ui, enabled=False)
        self._backdrop_root = Entity(parent=camera.ui, enabled=False)
        self._built = False

    def _ensure_built(self) -> None:
        """Build the auction window (list, detail and sell columns) on first use."""
        if self._built:
            return
        self._built = True
        _ui_layer(Entity(parent=self._backdrop_root, model="quad", collider="box", position=(0, 0, -0.18),
                         scale=(2.2, 1.2), color=color.rgba32(8, 8, 12, 165)), 130)
        self._unlock_frame = _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0, -0.19),
                                              scale=(self._PANEL_W + 0.024, self._PANEL_H + 0.024),
                                              color=color.rgba32(252, 206, 76, 235), enabled=False), 131)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0, -0.20), scale=(1.22, 0.84),
                         color=color.rgba32(36, 44, 76, 252)), 132)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0, -0.21), scale=(1.16, 0.78),
                         color=color.rgba32(238, 224, 192, 252)), 134)

        def _text(x: float, y: float, s: float = 0.66, rgb=(44, 30, 20), origin=(0, 0), txt: str = "") -> Text:
            return _ui_layer(Text(parent=self.root, text=txt, origin=origin, position=(x, y, -0.25), scale=s,
                                  color=color.rgb32(*rgb), use_tags=False), 142)

        _text(0.0, 0.352, 1.0, (40, 48, 96), txt="CROWNWATCH AUCTION HOUSE")
        self._wallet = _text(-0.56, 0.352, 0.66, (110, 76, 40), (-0.5, 0), "")
        self._tab_btns: dict[str, _Button] = {}
        for i, (tid, label) in enumerate(TABS):
            self._tab_btns[tid] = _Button(self.root, -0.472 + i * 0.157, 0.300, 0.150, 0.040, label,
                                          lambda t=tid: self.set_tab(t), (86, 98, 150))
        hw, hh = self._PANEL_W * 0.5, self._PANEL_H * 0.5
        self._close_btn = CloseToggleButton(parent=self.root, position=(hw - 0.060, hh - 0.050, -0.27),
                                            on_click=self.close, size=0.026, base_order=150)
        self._lock_btn = PadlockToggleButton(parent=self.root, position=(hw - 0.092, hh - 0.050, -0.27),
                                             on_click=self.toggle_lock, size=0.026, base_order=150, locked=True)
        self._collect_btn = _Button(self.root, 0.385, 0.352, 0.175, 0.034, "Collect", self._collect, (46, 120, 70))

        # List column
        _ui_layer(Entity(parent=self.root, model="quad", position=(-0.265, -0.025, -0.22), scale=(0.60, 0.55),
                         color=color.rgba32(226, 210, 174, 240)), 136)
        self._hdr_l = _text(_LIST_X0 + 0.006, 0.226, 0.60, (96, 70, 44), (-0.5, 0), "")
        self._hdr_r = _text(_LIST_X0 + _LIST_W - 0.006, 0.226, 0.60, (96, 70, 44), (0.5, 0), "")
        self._row_bg: list[Entity] = []
        self._row_l: list[Text] = []
        self._row_r: list[Text] = []
        for i in range(_ROWS):
            y = 0.185 - i * _ROW_H
            self._row_bg.append(_ui_layer(Entity(
                parent=self.root, model="quad", collider="box", position=(_LIST_X0 + _LIST_W / 2, y, -0.23),
                scale=(_LIST_W, _ROW_H - 0.004), color=color.rgba32(198, 176, 138, 120),
                on_click=(lambda k=i: self._click_row(k))), 138))
            self._row_l.append(_text(_LIST_X0 + 0.008, y, 0.62, (44, 30, 20), (-0.5, 0)))
            self._row_r.append(_text(_LIST_X0 + _LIST_W - 0.008, y, 0.60, (70, 52, 36), (0.5, 0)))
        self._up = _Button(self.root, 0.055, 0.205, 0.030, 0.034, "^", lambda: self._scroll_by(-3))
        self._dn = _Button(self.root, 0.055, -0.205, 0.030, 0.034, "v", lambda: self._scroll_by(3))
        self._sort_btn = _Button(self.root, -0.47, -0.265, 0.17, 0.036, "Sort: Ending soon", self._cycle_sort, (86, 98, 150))
        self._cat_btn = _Button(self.root, -0.290, -0.265, 0.170, 0.036, "All gear", self._cycle_cat, (86, 98, 150))
        self._count = _text(-0.105, -0.265, 0.60, (96, 70, 44), (0, 0))

        # Detail column
        _ui_layer(Entity(parent=self.root, model="quad", position=(0.325, -0.025, -0.22), scale=(0.48, 0.55),
                         color=color.rgba32(226, 210, 174, 240)), 136)
        self._d_name = _text(0.325, 0.226, 0.80, (44, 30, 20))
        self._d_lines = [_text(0.10, 0.174 - i * 0.0255, 0.56, (52, 36, 24), (-0.5, 0)) for i in range(12)]
        self._bid_lbl = _text(0.325, -0.150, 0.70, (40, 48, 96))
        by = -0.190
        self._b_min = _Button(self.root, 0.135, by, 0.070, 0.034, "Min", lambda: self._set_bid("min"))
        self._b_dec = _Button(self.root, 0.213, by, 0.070, 0.034, "-", lambda: self._set_bid("dec"))
        self._b_inc = _Button(self.root, 0.291, by, 0.070, 0.034, "+5%", lambda: self._set_bid("inc"))
        self._b_inc2 = _Button(self.root, 0.369, by, 0.070, 0.034, "+25%", lambda: self._set_bid("inc2"))
        self._b_watch = _Button(self.root, 0.490, by, 0.080, 0.034, "Watch", self._do_watch, (120, 96, 52))
        self._b_bid = _Button(self.root, 0.232, -0.265, 0.170, 0.040, "Place Bid", self._do_bid, (46, 98, 150))
        self._b_buy = _Button(self.root, 0.418, -0.265, 0.170, 0.040, "Buyout", self._do_buyout, (150, 98, 40))
        self._b_cancel = _Button(self.root, 0.325, -0.265, 0.24, 0.040, "Withdraw Auction", self._do_cancel, (140, 60, 50))
        # Sell controls
        self._s_start = _text(0.100, -0.124, 0.64, (40, 48, 96), (-0.5, 0))
        self._s_buy = _text(0.100, -0.164, 0.64, (40, 48, 96), (-0.5, 0))
        self._s_dur = _text(0.100, -0.204, 0.64, (40, 48, 96), (-0.5, 0))
        self._sb = [
            _Button(self.root, 0.462, -0.124, 0.062, 0.030, "-10%", lambda: self._adj("start", 0.9)),
            _Button(self.root, 0.528, -0.124, 0.062, 0.030, "+10%", lambda: self._adj("start", 1.1)),
            _Button(self.root, 0.462, -0.164, 0.062, 0.030, "-10%", lambda: self._adj("buy", 0.9)),
            _Button(self.root, 0.528, -0.164, 0.062, 0.030, "+10%", lambda: self._adj("buy", 1.1)),
            _Button(self.root, 0.507, -0.204, 0.100, 0.030, "Duration", self._cycle_dur),
        ]
        self._b_list = _Button(self.root, 0.325, -0.265, 0.24, 0.040, "List for Auction", self._do_list, (46, 120, 70))
        self._msg = _text(0.0, -0.325, 0.62, (120, 50, 40), (0, 0))
        self._foot = _text(0.0, -0.360, 0.66, (110, 90, 60), (0, 0),
                           f"Deposit 4% non-refundable; the House keeps {int(SALE_CUT * 100)}% of a sale; "
                           f"up to {MAX_PLAYER_LISTINGS} auctions.")

    # --- lifecycle ------------------------------------------------------------------------------------------
    def open(self, auction: Any, market: Any, inventory: Any, currency: Any,
             toast: Callable[[str], None], persist: Callable[[], None]) -> None:
        self._ensure_built()
        self._ah, self._market, self._inv, self._cur = auction, market, inventory, currency
        self._toast, self._persist = toast, persist
        self.is_open = True
        self.root.enabled = True
        self._backdrop_root.enabled = True
        self._msg.text = ""
        self._auto = 0.0
        self.set_tab("browse")

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self._dragging_panel = False
        self.root.enabled = False
        self._backdrop_root.enabled = False
        if self._on_close is not None:
            self._on_close()

    def toggle_lock(self) -> bool:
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
        return (abs(float(mouse.x) - float(self.root.x)) <= self._PANEL_W * 0.5
                and abs(float(mouse.y) - float(self.root.y)) <= self._PANEL_H * 0.5)

    def tick(self, dt: float) -> None:
        if not self.is_open:
            return
        self._update_drag()
        self._auto += dt
        if self._auto >= 5.0:                       # live: closing hours, new bids, new listings
            self._auto = 0.0
            self.refresh(keep_selection=True)

    def _update_drag(self) -> None:
        if self.panel_locked or not mouse.left:
            self._dragging_panel = False
            return
        mx, my = float(mouse.x), float(mouse.y)
        if not self._dragging_panel and self.is_pointer_over():
            if self._lock_btn.is_pointer_over() or self._close_btn.is_pointer_over():
                return
            # Only start panel drag from the header/border area, not over interactive tabs/buttons/rows
            lx, ly = mx - float(self.root.x), my - float(self.root.y)
            if ly < 0.325 or (0.295 <= lx <= 0.475 and 0.330 <= ly <= 0.375):
                return
            self._dragging_panel = True
            self._drag_off = (float(self.root.x) - mx, float(self.root.y) - my)
        if self._dragging_panel:
            ar = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
            max_x = max(0.25, ar * 0.5 - self._PANEL_W * 0.5 - 0.02)
            max_y = max(0.02, 0.5 - self._PANEL_H * 0.5 - 0.02)
            self.root.x = max(-max_x, min(max_x, mx + self._drag_off[0]))
            self.root.y = max(-max_y, min(max_y, my + self._drag_off[1]))

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        if key in ("scroll up", "up arrow"):
            self._scroll_by(-2)
            return True
        if key in ("scroll down", "down arrow"):
            self._scroll_by(2)
            return True
        return False

    # --- data -----------------------------------------------------------------------------------------------
    def set_tab(self, tab: str) -> None:
        self._tab = tab
        self._scroll = 0
        self._sel = -1
        self._msg.text = ""
        self.refresh()

    def cycle_tab(self) -> None:
        order = [key for key, _label in TABS]
        self.set_tab(order[(order.index(self._tab) + 1) % len(order)])

    def _cycle_sort(self) -> None:
        self._sort_i = (self._sort_i + 1) % len(SORTS)
        self.refresh()

    def _cycle_cat(self) -> None:
        self._cat_i = (self._cat_i + 1) % len(CATS)
        self._scroll = 0
        self.refresh()

    def _do_watch(self) -> None:
        r = self._selected()
        if not isinstance(r, Listing):
            return
        on = self._ah.toggle_watch(r.uid)
        self._say("Watching. You will hear when it nears its end." if on else "No longer watching.")
        self.refresh(keep_selection=True)

    def _sellables(self) -> list[tuple[Any, int, Any]]:
        out = []
        for bag in getattr(self._inv, "bags", ()):
            for idx, it in enumerate(bag.slots):
                if it is not None and is_listable(it):
                    out.append((bag, idx, it))
        out.sort(key=lambda t: -int(t[2].value_copper))
        return out

    def _build_rows(self) -> list[Any]:
        ah = self._ah
        if self._tab == "browse":
            return ah.browse(category=CATS[self._cat_i][0], sort=SORTS[self._sort_i][0])
        if self._tab == "watch":
            return ah.watching()
        if self._tab == "bids":
            return sorted(ah.player_bids(), key=lambda l: l.hours_left)
        if self._tab == "mine":
            return sorted(ah.player_listings(), key=lambda l: l.hours_left)
        if self._tab == "sell":
            return self._sellables()
        if self._tab == "supplies":
            return list(ah.supply_lots) + self._consignables()
        return list(reversed(ah.history))

    def _consignables(self) -> list[tuple[Any, int, Any]]:
        out: list[tuple[Any, int, Any]] = []
        if self._inv is None:
            return out
        for bag in getattr(self._inv, "bags", ()):
            for idx, it in enumerate(bag.slots):
                if is_consignable(it):
                    out.append((bag, idx, it))
        return out

    def refresh(self, keep_selection: bool = False) -> None:
        if self._ah is None:
            return
        sel_key = self._row_key(self._rows[self._sel]) if keep_selection and 0 <= self._sel < len(self._rows) else None
        self._rows = self._build_rows()
        self._sel = -1
        if sel_key is not None:
            for i, r in enumerate(self._rows):
                if self._row_key(r) == sel_key:
                    self._sel = i
                    break
        if self._sel < 0 and self._rows and self._tab != "history":
            self._sel = 0
        self._scroll = max(0, min(self._scroll, max(0, len(self._rows) - _ROWS)))
        if not (keep_selection and sel_key is not None and self._sel >= 0):
            self._reset_controls()                  # a different row: start from its own minimum / appraisal
        for tid, b in self._tab_btns.items():
            b.bg.color = color.rgba32(46, 58, 110, 250) if tid == self._tab else color.rgba32(100, 112, 164, 235)
        self._collect_btn.label(f"Collect ({self._ah.pending_claims()})")
        self._collect_btn.show(self._ah.pending_claims() > 0)
        self._wallet.text = f"Purse: {format_copper(self._cur.total_copper)}"
        self._sort_btn.show(self._tab == "browse")
        self._cat_btn.show(self._tab == "browse")
        self._cat_btn.label(CATS[self._cat_i][1])
        self._sort_btn.label(f"Sort: {SORTS[self._sort_i][1]}")
        self._paint_list()
        self._paint_detail()

    @staticmethod
    def _row_key(r: Any) -> Any:
        if isinstance(r, Listing):
            return ("L", r.uid)
        if isinstance(r, SupplyLot):
            return ("C", r.uid)
        if isinstance(r, tuple):
            return ("S", id(r[2]))
        return None

    def _selected(self) -> Any:
        return self._rows[self._sel] if 0 <= self._sel < len(self._rows) else None

    def _who(self, ident: str) -> str:
        if ident == PLAYER:
            return "You"
        p = _PATRON_BY_ID.get(ident)
        return p.name if p is not None else ident

    # --- list -----------------------------------------------------------------------------------------------
    def _paint_list(self) -> None:
        heads = {"browse": ("Item", "Time  /  Price"), "watch": ("Item", "Time  /  Price"), "bids": ("Item", "Time  /  Price"),
                 "mine": ("Item", "Time  /  Price"), "sell": ("Your pack", "Appraised"), "supplies": ("Delve Supplies", "Qty / Price"),
                 "history": ("Item", "Result")}
        self._hdr_l.text, self._hdr_r.text = heads[self._tab]
        for i in range(_ROWS):
            ri = self._scroll + i
            if ri >= len(self._rows):
                self._row_bg[i].enabled = False
                self._row_l[i].text = self._row_r[i].text = ""
                continue
            self._row_bg[i].enabled = True
            r = self._rows[ri]
            selected = ri == self._sel
            self._row_bg[i].color = color.rgba32(150, 168, 222, 235) if selected else color.rgba32(198, 176, 138, 120)
            if isinstance(r, Listing):
                price = r.current_bid or r.start_bid
                lead = "  (you lead)" if r.bidder_id == PLAYER else ("  *" if r.uid in self._ah.watched else "")
                lbl = r.name + lead
                self._row_l[i].text = lbl if len(lbl) <= 42 else (lbl[:39] + "...")
                self._row_l[i].color = color.rgb32(*_RARITY_RGB.get(r.rarity, (52, 36, 24)))
                self._row_r[i].text = f"{r.hours_left}h  {format_copper(price)}"
            elif isinstance(r, SupplyLot):
                lbl = f"[Board] {r.name} x{r.qty}"
                self._row_l[i].text = lbl if len(lbl) <= 42 else (lbl[:39] + "...")
                self._row_l[i].color = color.rgb32(36, 102, 72)
                self._row_r[i].text = f"{r.hours_left}h  {format_copper(r.unit_price)}/ea"
            elif isinstance(r, tuple):
                it = r[2]
                qty_tag = f" x{it.quantity}" if getattr(it, "quantity", 1) > 1 else ""
                lbl = str(it.name) + qty_tag
                self._row_l[i].text = lbl if len(lbl) <= 42 else (lbl[:39] + "...")
                self._row_l[i].color = color.rgb32(*_RARITY_RGB.get(str(it.rarity), (52, 36, 24)))
                self._row_r[i].text = format_copper(int(it.value_copper))
            else:
                lbl = str(r["name"])
                self._row_l[i].text = lbl if len(lbl) <= 42 else (lbl[:39] + "...")
                self._row_l[i].color = color.rgb32(*_RARITY_RGB.get(str(r["rarity"]), (52, 36, 24)))
                if r["price"]:
                    who = "your sale" if r["mine"] else f"to {r['to']}"
                    self._row_r[i].text = f"{format_copper(int(r['price']))} {who}"
                else:
                    self._row_r[i].text = "no sale"
        n = len(self._rows)
        self._count.text = f"{n} {'item' if n == 1 else 'items'}" + (f"  ({self._scroll + 1}-{min(n, self._scroll + _ROWS)})" if n > _ROWS else "")
        self._up.show(n > _ROWS)
        self._dn.show(n > _ROWS)

    def _scroll_by(self, d: int) -> None:
        self._scroll = max(0, min(max(0, len(self._rows) - _ROWS), self._scroll + d))
        self._paint_list()

    def _click_row(self, i: int) -> None:
        ri = self._scroll + i
        if ri < len(self._rows) and self._tab != "history":
            self._sel = ri
            self._msg.text = ""
            self._reset_controls()
            self._paint_list()
            self._paint_detail()

    def _reset_controls(self) -> None:
        r = self._selected()
        if isinstance(r, Listing):
            self._bid = r.min_next_bid()
        elif isinstance(r, tuple):
            it = r[2]
            if self._tab == "supplies":
                self._start = max(1, min(int(it.value_copper), supply_price_cap(it, self._market.price_multiplier_for_item(it))))
                self._buyout = 0
            else:
                appraised = max(1, int(it.value_copper * self._market.price_multiplier_for_item(it)))
                self._start = max(1, int(appraised * 0.8))
                self._buyout = 0

    # --- detail ---------------------------------------------------------------------------------------------
    def _item_lines(self, item: Any) -> list[str]:
        from assets.items.rolls import format_affix_label

        lines: list[str] = []
        for k, v in list((getattr(item, "stats", None) or {}).items())[:6]:
            lines.append(f"{k}: {v}")
        for a in (getattr(item, "affixes", None) or [])[:3]:
            lbl = format_affix_label(a)
            if lbl:
                lines.append(lbl)
        return lines[:7]

    def _paint_detail(self) -> None:
        """Fill the detail column for the selected row and show only the buttons that apply to it."""
        r = self._selected()
        for b in (self._b_min, self._b_dec, self._b_inc, self._b_inc2, self._b_bid, self._b_buy, self._b_cancel,
                  self._b_list, self._b_watch, *self._sb):
            b.show(False)
        self._bid_lbl.text = self._s_start.text = self._s_buy.text = self._s_dur.text = ""
        for t in self._d_lines:
            t.text = ""
        if r is None:
            self._d_name.text = "Nothing selected" if self._tab != "history" else "Recent hammer prices"
            if self._tab == "history":
                self._d_lines[0].text = "Sales you made show your net after the House's cut."
            elif self._tab == "sell":
                self._d_lines[0].text = "Only unequipped weapons, armor, shields"
                self._d_lines[1].text = "and trinkets can go on the block."
            elif self._tab == "supplies":
                self._d_lines[0].text = "Consign potions, stews, gems, or ammo"
                self._d_lines[1].text = "for virtual delve crews to buy before raids."
            return
        if isinstance(r, SupplyLot):
            self._d_name.text = f"{r.name} x{r.qty}"
            self._d_name.color = color.rgb32(36, 102, 72)
            lines = [
                "Consigned to Delve Supply Board",
                f"Unit price: {format_copper(r.unit_price)}   Time left: {r.hours_left}h",
                f"Sold so far: {r.sold_qty}   House cut: 5%",
                "Delving crews buy these before entering",
                "dungeons, improving their survival odds.",
            ]
            for t, s in zip(self._d_lines, lines):
                t.text = s
            self._b_cancel.show(True)
            return
        if isinstance(r, tuple):
            if self._tab == "supplies":
                self._paint_consign(r[2])
            else:
                self._paint_sell(r[2])
            return
        from core.inventory import InventoryItem

        try:
            item = InventoryItem.from_dict(r.item)
        except (KeyError, TypeError, ValueError):
            return
        self._d_name.text = r.name
        self._d_name.color = color.rgb32(*_RARITY_RGB.get(r.rarity, (52, 36, 24)))
        lines = [f"{r.rarity.title()} {r.subtype or r.category}",
                 f"Seller: {self._who(r.seller)}   Time left: {r.hours_left}h"]
        lines += self._item_lines(item)
        lines.append("")
        if r.current_bid:
            lines.append(f"Top bid: {format_copper(r.current_bid)} by {r.bidder}")
        else:
            lines.append(f"Opening bid: {format_copper(r.start_bid)} (no bids)")
        if r.buyout:
            lines.append(f"Buyout: {format_copper(r.buyout)}")
        for t, s in zip(self._d_lines, lines):
            t.text = s
        if r.is_player_listing:
            self._b_cancel.show(r.bids == 0)
            if r.bids:
                self._bid_lbl.text = "Bids placed: cannot withdraw"
            return
        self._b_watch.show(True)
        self._b_watch.label("Unwatch" if r.uid in self._ah.watched else "Watch")
        floor = r.min_next_bid() if r.bidder_id != PLAYER else r.current_bid + 1
        limit = self._ah.bid_limit(r, self._cur.total_copper)
        affordable = limit >= floor
        self._bid = max(floor, min(self._bid, limit))
        if affordable:
            self._bid_lbl.text = f"Your bid: {format_copper(self._bid)}" + ("  (all you have)" if self._bid >= limit else "")
        else:
            self._bid_lbl.text = f"Not enough coin to bid ({format_copper(floor)} needed)"
        for b in (self._b_min, self._b_dec, self._b_inc, self._b_inc2, self._b_bid):
            b.show(affordable)
        self._b_bid.label("Raise Bid" if r.bidder_id == PLAYER else "Place Bid")
        self._b_buy.show(bool(r.buyout))
        if r.buyout:
            self._b_buy.label("Buyout")

    def _paint_consign(self, item: Any) -> None:
        cap = supply_price_cap(item, self._market.price_multiplier_for_item(item))
        self._start = max(1, min(self._start, cap))
        self._d_name.text = f"{item.name} x{item.quantity}"
        self._d_name.color = color.rgb32(*_RARITY_RGB.get(str(item.rarity), (52, 36, 24)))
        lines = [
            f"Delve Supply ({item.subtype or item.category})",
            f"Fair value: {format_copper(int(item.value_copper))}/ea  (max {format_copper(cap)}/ea)",
        ]
        lines += self._item_lines(item)
        for t, s in zip(self._d_lines, lines):
            t.text = s
        self._s_start.text = f"Unit: {format_copper(self._start)}/ea"
        self._s_buy.text = f"Stack total: {format_copper(self._start * int(item.quantity))} (5% cut)"
        self._s_dur.text = f"Duration: {DURATIONS[self._dur_i]}h  Fee: none"
        for i, b in enumerate(self._sb):
            b.show(i in (0, 1, 4))
        self._b_list.label("Consign Stack")
        self._b_list.show(True)

    def _paint_sell(self, item: Any) -> None:
        self._b_list.label("List Item")
        self._d_name.text = str(item.name)
        self._d_name.color = color.rgb32(*_RARITY_RGB.get(str(item.rarity), (52, 36, 24)))
        lines = [f"{str(item.rarity).title()} {item.subtype or item.category}",
                 f"Appraised: {format_copper(int(item.value_copper))}"]
        lines += self._item_lines(item)
        for t, s in zip(self._d_lines, lines):
            t.text = s
        self._s_start.text = f"Start bid: {format_copper(self._start)}"
        self._s_buy.text = f"Buyout: {format_copper(self._buyout) if self._buyout else 'none'}"
        self._s_dur.text = f"Duration: {DURATIONS[self._dur_i]}h  Deposit: {format_copper(deposit_for(int(item.value_copper), DURATIONS[self._dur_i]))}"
        for b in self._sb:
            b.show(True)
        self._b_list.show(True)

    # --- actions --------------------------------------------------------------------------------------------
    def _say(self, msg: str) -> None:
        self._msg.text = msg
        self._toast(msg)

    def _set_bid(self, how: str) -> None:
        r = self._selected()
        if not isinstance(r, Listing):
            return
        floor = r.min_next_bid() if r.bidder_id != PLAYER else r.current_bid + 1
        if how == "min":
            self._bid = floor
        elif how == "dec":
            self._bid = max(floor, self._bid - max(1, min_raise(self._bid)))
        elif how == "inc":
            self._bid = self._bid + max(1, min_raise(self._bid))
        else:
            self._bid = self._bid + max(1, int(self._bid * 0.25))
        self._paint_detail()                        # clamps to what the purse can cover

    def _do_bid(self) -> None:
        r = self._selected()
        if not isinstance(r, Listing):
            return
        ok, msg, delta = self._ah.place_bid(r.uid, self._bid, self._cur.total_copper)
        if ok:
            self._cur.spend(delta)
            msg = f"Bid placed on {r.name}: {format_copper(self._bid)}."
            self._persist()
        self._msg.text = msg
        self.refresh(keep_selection=True)

    def _do_buyout(self) -> None:
        r = self._selected()
        if not isinstance(r, Listing):
            return
        ok, msg, delta = self._ah.buyout(r.uid, self._cur.total_copper)
        if ok:
            self._cur.spend(delta)
            self._collect(quiet=True)
            msg = f"Bought {r.name} for {format_copper(r.buyout)}."
            self._persist()
        self._msg.text = msg
        self.refresh()

    def _do_cancel(self) -> None:
        r = self._selected()
        if isinstance(r, SupplyLot):
            ok, msg = self._ah.cancel_supply(r.uid)
            if ok:
                self._collect(quiet=True)
                self._persist()
            self._msg.text = msg
            self.refresh()
            return
        if not isinstance(r, Listing):
            return
        ok, msg = self._ah.cancel(r.uid)
        if ok:
            self._collect(quiet=True)
            self._persist()
        self._msg.text = msg
        self.refresh()

    def _adj(self, which: str, mult: float) -> None:
        if which == "start":
            self._start = max(1, int(self._start * mult) if mult < 1 else max(self._start + 1, int(self._start * mult)))
            if self._buyout and self._buyout <= self._start:
                self._buyout = int(self._start * 1.3) + 1
        else:
            base = self._buyout or int(self._start * 1.3) + 1
            self._buyout = max(self._start + 1, int(base * mult) if mult < 1 else max(base + 1, int(base * mult)))
        self._paint_detail()

    def _cycle_dur(self) -> None:
        self._dur_i = (self._dur_i + 1) % len(DURATIONS)
        self._paint_detail()

    def _do_list(self) -> None:
        r = self._selected()
        if not isinstance(r, tuple):
            return
        bag, idx, item = r
        if self._tab == "supplies":
            lot, msg = self._ah.consign_supply(item, int(item.quantity), self._start, DURATIONS[self._dur_i])
            if lot is None:
                self._msg.text = msg
                return
            bag.remove(idx)
            self._msg.text = msg
            self._persist()
            self.refresh()
            return
        dep = deposit_for(int(item.value_copper), DURATIONS[self._dur_i])
        if not self._cur.can_afford(dep):
            self._msg.text = f"You need {format_copper(dep)} for the listing deposit."
            self._paint_detail()
            return
        listing, msg, _ = self._ah.list_item(item, self._start, self._buyout, DURATIONS[self._dur_i])
        if listing is None:
            self._msg.text = msg
            return
        self._cur.spend(dep)
        bag.remove(idx)
        self._msg.text = f"Listed {item.name} for {DURATIONS[self._dur_i]}h (deposit {format_copper(dep)})."
        self._persist()
        self.refresh()

    def _collect(self, quiet: bool = False) -> None:
        if self._ah is None or not self._ah.pending_claims():
            return
        copper, names = self._ah.collect(lambda it: self._inv.add_item(it) is not None)
        if copper:
            self._cur.add(copper)
        parts = ([f"{format_copper(copper)}"] if copper else []) + names
        left = self._ah.pending_claims()
        msg = ("Collected: " + ", ".join(parts)) if parts else "Nothing to collect."
        if left:
            msg += f"  ({left} left: your pack is full)"
        self._msg.text = msg
        if not quiet:
            self._toast(msg)
        self._persist()
        self.refresh(keep_selection=True)
