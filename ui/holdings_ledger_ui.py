"""Ledger of Holdings: one window over every passive-income holding the player owns.

Pure view. `open(view, tab)` / `refresh(view)` draw a plain dict assembled by the caller (see
`HoldingsLedgerUI.refresh`); every button only calls `on_action(kind, arg)` and the caller re-sends the view and
replies through `set_message`. Actions: ("claim", "all"|source), ("buy_share"|"sell_share", route_id),
("buy_stake"|"sell_stake", guild_id), ("deposit", "100"|"1000"|"all"), ("withdraw", "1000"|"all"),
("sponsor", handle), ("sign_kitchen", ""). Tabs whose id is not in `view["editable_tabs"]` hide their
buy/sell/deposit controls and point at the host NPC instead. Esc / F closes, Tab cycles tabs, the wheel pages.
"""
from __future__ import annotations

from typing import Any, Callable

from ursina import Entity, Text, camera, color, mouse

from core.currency import format_copper
from ui.fort_command_ui import _Button, fit_line, wrap_lines
from ui.padlock_widget import CloseToggleButton
from ui.theme import ui_layer as _ui_layer

RGB = tuple[int, int, int]

TABS: tuple[tuple[str, str], ...] = (
    ("forts", "Forts"), ("trade", "Trade Charters"), ("guild", "Guild Stakes"), ("bank", "Bank Deposits"),
    ("sponsor", "Sponsorships"), ("kitchen", "Kitchen Contract"),
)
_TAB_IDS: tuple[str, ...] = tuple(t for t, _l in TABS)
_BLURBS: dict[str, str] = {
    "forts": "Chartered frontier forts: tolls fill each fort's treasury, which pays its own troops and workers.",
    "trade": "Shares in Captain Vane's caravan routes. Safer roads pay more; raiders can hit a convoy.",
    "guild": "Dividends follow your guild's rank on the Realm Leaders board.",
    "bank": "Weekly interest rises when explorers hold the frontier.",
    "sponsor": "Kit out a named explorer for 4 weeks; they send home a cut plus bonuses for career milestones.",
    "kitchen": "Bramwell's hands harvest your garden bed and net your inn pond, selling to the pantry. "
               "Hybrids and shinies stay for you.",
}
_PENDING_LABEL: dict[str, str] = {
    "trade": "trade", "guild": "guild", "bank": "interest", "sponsor": "sponsorship", "kitchen": "kitchen",
}
_EMPTY_FORTS = ("You hold no Warden's Charters. Support a friendly frontier fort, then buy its charter from the "
                "Quartermaster there.")

_FRAME: RGB = (36, 44, 76)
_FACE: RGB = (238, 224, 192)
_HEADER: RGB = (62, 34, 24)
_ROW: RGB = (226, 210, 174)
_ROW_ALT: RGB = (216, 198, 160)
_INK: RGB = (44, 30, 20)
_INK_SOFT: RGB = (96, 70, 44)
_BLUE: RGB = (40, 48, 96)
_RED: RGB = (140, 50, 40)
_TAB_ON: RGB = (52, 66, 128)
_TAB_OFF: RGB = (110, 118, 150)

_ROWS = 10
_ROW_H = 0.042
_ROW_Y0 = 0.180
_ROW_X0 = -0.615
_ROW_W = 1.23
_CAND_PAGE = 6
_HISTORY = 4


class HoldingsLedgerUI:
    """Ledger of Holdings window. See the module docstring."""

    _PANEL_W = 1.30
    _PANEL_H = 0.86

    def __init__(self, on_action: Callable[[str, str], None]) -> None:
        self._on_action = on_action
        self.is_open = False
        self.tab = "bank"
        self._view: dict[str, Any] = {}
        self._page: dict[str, int] = {t: 0 for t in _TAB_IDS}
        self.root = Entity(parent=camera.ui, enabled=False)
        self._backdrop_root = Entity(parent=camera.ui, enabled=False)
        self._built = False

    # --- build ----------------------------------------------------------------------------------------------
    def _text(self, x: float, y: float, s: float = 0.60, rgb: RGB = _INK, origin=(-0.5, 0), txt: str = "",
              order: int = 142) -> Text:
        return _ui_layer(Text(parent=self.root, text=txt, origin=origin, position=(x, y, -0.25), scale=s,
                              color=color.rgb32(*rgb), use_tags=False), order)

    def _btn(self, x: float, y: float, w: float, h: float, label: str, rgb: RGB, s: float = 0.56) -> _Button:
        b = _Button(self.root, x, y, w, h, label, lambda: None, rgb, text_scale=s)
        b._cb = lambda bb=b: self._fire(bb)
        return b

    def _ensure_built(self) -> None:
        """Build header, tabs, the generic row list, the button bar and the footer on first use."""
        if self._built:
            return
        self._built = True
        _ui_layer(Entity(parent=self._backdrop_root, model="quad", collider="box", position=(0, 0, -0.18),
                         scale=(2.4, 1.2), color=color.rgba32(8, 8, 12, 165)), 130)
        hw, hh = self._PANEL_W * 0.5, self._PANEL_H * 0.5
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0, -0.20), scale=(self._PANEL_W, self._PANEL_H),
                         color=color.rgba32(*_FRAME, 252)), 132)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.012, -0.21),
                         scale=(self._PANEL_W - 0.04, self._PANEL_H - 0.064), color=color.rgba32(*_FACE, 252)), 133)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, hh - 0.032, -0.22),
                         scale=(self._PANEL_W - 0.04, 0.046), color=color.rgba32(*_HEADER, 252)), 134)
        self._text(0.0, hh - 0.032, 0.86, (246, 206, 108), (0, 0), "LEDGER OF HOLDINGS")
        self._close_btn = CloseToggleButton(parent=self.root, position=(hw - 0.040, hh - 0.032, -0.27),
                                            on_click=self.close, size=0.028, base_order=150)
        self._purse = self._text(-0.615, 0.345, 0.64, (110, 76, 40))
        self._payday = self._text(0.10, 0.345, 0.60, _BLUE, (0, 0))
        self._b_claim_all = self._btn(0.515, 0.345, 0.20, 0.036, "Collect all", (46, 120, 70), 0.58)
        self._b_claim_all.action = ("claim", "all")

        self._tab_btns: dict[str, _Button] = {}
        tw = 0.200
        for i, (tid, label) in enumerate(TABS):
            b = _Button(self.root, -0.5175 + i * 0.207, 0.297, tw, 0.040, label, (lambda t=tid: self.set_tab(t)),
                        _TAB_OFF, text_scale=0.58)
            self._tab_btns[tid] = b
        self._blurb = self._text(0.0, 0.252, 0.54, _INK_SOFT, (0, 0))

        self._rows: list[dict[str, Any]] = []
        for i in range(_ROWS):
            y = _ROW_Y0 - i * _ROW_H
            row: dict[str, Any] = {"y": y}
            row["bg"] = _ui_layer(Entity(parent=self.root, model="quad", position=(_ROW_X0 + _ROW_W / 2, y, -0.22),
                                         scale=(_ROW_W, _ROW_H - 0.004),
                                         color=color.rgba32(*(_ROW if i % 2 == 0 else _ROW_ALT), 235)), 136)
            row["name"] = self._text(_ROW_X0 + 0.010, y + 0.008, 0.56, _INK)
            row["detail"] = self._text(_ROW_X0 + 0.010, y - 0.011, 0.45, _INK_SOFT)
            row["solo"] = self._text(_ROW_X0 + 0.010, y, 0.56, _INK)
            row["b1"] = self._btn(0.425, y, 0.110, 0.032, "Buy", (46, 98, 150))
            row["b2"] = self._btn(0.545, y, 0.110, 0.032, "Sell", (140, 60, 50))
            self._rows.append(row)
        self._empty = self._text(-0.55, 0.16, 0.62, _INK_SOFT, (-0.5, 0.5))
        self._bar = [self._btn(0.0, 0.0, 0.205, 0.040, "", (46, 98, 150), 0.58) for _ in range(5)]

        fy = -0.212
        self._pending = self._text(-0.615, fy, 0.60, _BLUE)
        self._manage = self._text(0.08, fy, 0.58, _RED, (0, 0))
        self._b_claim = self._btn(0.515, fy, 0.20, 0.036, "Collect", (46, 120, 70), 0.58)
        self._msg = self._text(0.0, -0.243, 0.58, _RED, (0, 0))
        self._text(-0.615, -0.272, 0.54, _INK_SOFT, txt="Recent")
        self._hist = [self._text(-0.615, -0.295 - i * 0.023, 0.48, _INK) for i in range(_HISTORY)]
        self._text(0.0, -0.392, 0.54, (110, 90, 60), (0, 0), "[Tab] Next tab    Wheel: page lists    [Esc] Close")

    # --- lifecycle ------------------------------------------------------------------------------------------
    def open(self, view: dict, tab: str = "bank") -> None:
        self._ensure_built()
        self.is_open = True
        self.root.enabled = True
        self._backdrop_root.enabled = True
        self._msg.text = ""
        self._view = dict(view or {})
        self.set_tab(tab)

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.root.enabled = False
        self._backdrop_root.enabled = False

    def set_tab(self, tab: str) -> None:
        self.tab = tab if tab in _TAB_IDS else "bank"
        self._page[self.tab] = 0
        self.refresh(self._view)

    def cycle_tab(self) -> None:
        self.set_tab(_TAB_IDS[(_TAB_IDS.index(self.tab) + 1) % len(_TAB_IDS)])

    def set_message(self, text: str) -> None:
        self._ensure_built()
        self._msg.text = fit_line(self._msg, str(text or ""), 1.20)

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        if key == "tab":
            self.cycle_tab()
            return True
        if key in ("scroll up", "page up"):
            self._turn_page(-1)
            return True
        if key in ("scroll down", "page down"):
            self._turn_page(1)
            return True
        return False

    def is_pointer_over(self) -> bool:
        if not self.root.enabled:
            return False
        return (abs(float(mouse.x) - float(self.root.x)) <= self._PANEL_W * 0.5
                and abs(float(mouse.y) - float(self.root.y)) <= self._PANEL_H * 0.5)

    # --- actions --------------------------------------------------------------------------------------------
    def _fire(self, b: _Button) -> None:
        if b.action is None:
            return
        kind, arg = b.action
        if kind == "_page":
            self._turn_page(int(arg))
            return
        self._on_action(kind, arg)

    def _page_count(self) -> int:
        v = self._view
        if self.tab == "sponsor":
            n = len(list((v.get("sponsor") or {}).get("candidates") or []))
            return max(1, (n + _CAND_PAGE - 1) // _CAND_PAGE)
        if self.tab in ("forts", "trade", "guild"):
            n = len(list(v.get(self.tab) or []))
            return max(1, (n + _ROWS - 1) // _ROWS)
        return 1

    def _turn_page(self, d: int) -> None:
        pages = self._page_count()
        self._page[self.tab] = max(0, min(pages - 1, self._page.get(self.tab, 0) + d))
        self.refresh(self._view)

    # --- draw -----------------------------------------------------------------------------------------------
    def _clear_rows(self) -> None:
        for r in self._rows:
            r["bg"].enabled = False
            r["name"].text = r["detail"].text = r["solo"].text = ""
            r["b1"].show(False)
            r["b2"].show(False)
            r["b1"].action = r["b2"].action = None
        for b in self._bar:
            b.show(False)
            b.action = None
            b.bg.scale_x = 0.205
        self._empty.text = ""

    def _row(self, i: int, name: str, detail: str = "", b1: tuple[str, str, str, bool] | None = None,
             b2: tuple[str, str, str, bool] | None = None) -> None:
        """Fill row `i`; `b1` / `b2` are (label, kind, arg, active)."""
        if not 0 <= i < _ROWS:
            return
        r = self._rows[i]
        r["bg"].enabled = True
        w = 0.96 if (b1 or b2) else _ROW_W - 0.02
        if detail:
            r["name"].text = fit_line(r["name"], name, w)
            r["detail"].text = fit_line(r["detail"], detail, w)
        else:
            r["solo"].text = fit_line(r["solo"], name, w)
        for key, spec in (("b1", b1), ("b2", b2)):
            btn: _Button = r[key]
            if spec is None:
                continue
            label, kind, arg, active = spec
            btn.rgb = (140, 60, 50) if kind.startswith("sell") else (46, 98, 150)
            btn.label(label)
            btn.action = (kind, arg)
            btn.show(True)
            btn.set_active(active)

    def _bar_set(self, y: float, specs: list[tuple[str, str, str, bool]]) -> None:
        n = len(specs)
        x0 = -(n - 1) * 0.2175 / 2
        for i, b in enumerate(self._bar):
            if i >= n:
                b.show(False)
                continue
            label, kind, arg, active = specs[i]
            b.move(x0 + i * 0.2175, y)
            b.label(label)
            b.action = (kind, arg)
            b.show(True)
            b.set_active(active)

    def refresh(self, view: dict) -> None:
        """Redraw from `view` (keys: purse, pending, total_pending, payday_hours, history, editable_tabs, hosts,
        forts, trade, guild, bank, sponsor, kitchen)."""
        self._ensure_built()
        v = dict(view or {})
        self._view = v
        fc = format_copper
        self._purse.text = f"Purse: {fc(int(v.get('purse', 0)))}"
        self._payday.text = f"Next payday in {int(v.get('payday_hours', 0))}h"
        tp = int(v.get("total_pending", 0))
        self._b_claim_all.label(f"Collect all ({fc(tp)})")
        self._b_claim_all.set_active(tp > 0)
        for tid, b in self._tab_btns.items():
            b.rgb = _TAB_ON if tid == self.tab else _TAB_OFF
            b.set_active(True)
        self._blurb.text = wrap_lines(self._blurb, _BLURBS.get(self.tab, ""), 1.22, 1)

        editable = self.tab in set(v.get("editable_tabs") or [])
        host = str((v.get("hosts") or {}).get(self.tab, "") or "the holding's keeper")
        self._clear_rows()
        getattr(self, f"_draw_{self.tab}")(v, editable)

        pend = dict(v.get("pending") or {})
        if self.tab in _PENDING_LABEL:
            amt = int(pend.get(self.tab, 0))
            self._pending.text = f"Pending {_PENDING_LABEL[self.tab]} income: {fc(amt)}"
            self._b_claim.show(True)
            self._b_claim.action = ("claim", self.tab)
            self._b_claim.set_active(amt > 0)
        else:
            self._pending.text = ""
            self._b_claim.show(False)
        self._manage.text = "" if editable or self.tab == "forts" else f"Visit {host} to manage this."
        hist = [str(h) for h in list(v.get("history") or [])][-_HISTORY:]
        for i, t in enumerate(self._hist):
            t.text = fit_line(t, hist[i], 1.22) if i < len(hist) else ""

    def _paged(self, items: list) -> tuple[list, int, int]:
        pages = max(1, (len(items) + _ROWS - 1) // _ROWS)
        pg = max(0, min(pages - 1, self._page.get(self.tab, 0)))
        self._page[self.tab] = pg
        return items[pg * _ROWS:(pg + 1) * _ROWS], pg, pages

    def _draw_forts(self, v: dict, editable: bool) -> None:
        forts = list(v.get("forts") or [])
        if not forts:
            self._empty.text = wrap_lines(self._empty, _EMPTY_FORTS, 1.10, 3)
            return
        fc = format_copper
        rows, _pg, _pages = self._paged(forts)
        for i, f in enumerate(rows):
            self._row(i, f"{f.get('name', '?')}  —  Tier {int(f.get('tier', 1))}",
                      f"Treasury {fc(int(f.get('treasury', 0)))}  ·  Wages {fc(int(f.get('wage_bill', 0)))}/wk  ·  "
                      f"Troops {int(f.get('troops', 0))}/{int(f.get('capacity', 0))}  ·  Workers {int(f.get('workers', 0))}  ·  "
                      f"Tolls ~{fc(int(f.get('toll_per_day', 0)))}/day  ·  Payday in {int(f.get('payday_hours', 0))}h")

    def _draw_trade(self, v: dict, editable: bool) -> None:
        fc = format_copper
        rows, _pg, _pages = self._paged(list(v.get("trade") or []))
        for i, r in enumerate(rows):
            sh, mx = int(r.get("shares", 0)), int(r.get("max", 0))
            rid = str(r.get("route_id", ""))
            b1 = ("Buy", "buy_share", rid, sh < mx or mx <= 0) if editable else None
            b2 = ("Sell", "sell_share", rid, True) if editable and sh > 0 else None
            self._row(i, f"{r.get('name', rid)}  ({r.get('good', '')})",
                      f"Shares {sh}/{mx}  ·  Price {fc(int(r.get('price', 0)))}  ·  "
                      f"Dividend {fc(int(r.get('dividend', 0)))}/share/wk  ·  Ambush {int(r.get('ambush_pct', 0))}%  ·  "
                      f"Sells back for {fc(int(r.get('sellback', 0)))}", b1, b2)

    def _draw_guild(self, v: dict, editable: bool) -> None:
        fc = format_copper
        rows, _pg, _pages = self._paged(list(v.get("guild") or []))
        if not rows:
            self._empty.text = "No guild stakes are on offer yet."
        for i, g in enumerate(rows):
            st, mx = int(g.get("stakes", 0)), int(g.get("max", 0))
            gid = str(g.get("guild_id", ""))
            champ = "  (Champion)" if g.get("champion") else ""
            b1 = ("Buy", "buy_stake", gid, st < mx or mx <= 0) if editable else None
            b2 = ("Sell", "sell_stake", gid, True) if editable and st > 0 else None
            self._row(i, f"{g.get('name', gid)}  —  Rank #{int(g.get('rank', 0))}{champ}",
                      f"Stakes {st}/{mx}  ·  Price {fc(int(g.get('price', 0)))}  ·  "
                      f"Dividend {fc(int(g.get('dividend', 0)))}/stake/wk  ·  "
                      f"Sells back for {fc(int(g.get('sellback', 0)))}", b1, b2)

    def _draw_bank(self, v: dict, editable: bool) -> None:
        fc = format_copper
        b = dict(v.get("bank") or {})
        dep, mx = int(b.get("deposit", 0)), int(b.get("max", 0))
        self._row(0, f"On deposit: {fc(dep)}  (limit {fc(mx)})")
        self._row(1, f"Interest: {float(b.get('rate_pct', 0.0)):.1f}% a week  ·  ~{fc(int(b.get('interest', 0)))} "
                     f"next payday")
        self._row(2, str(b.get("frontline_label", "")))
        if editable:
            room = dep < mx or mx <= 0
            self._bar_set(self._rows[4]["y"], [
                ("Deposit 100c", "deposit", "100", room), ("Deposit 1,000c", "deposit", "1000", room),
                ("Deposit all", "deposit", "all", room), ("Withdraw 1,000c", "withdraw", "1000", dep > 0),
                ("Withdraw all", "withdraw", "all", dep > 0),
            ])

    def _draw_sponsor(self, v: dict, editable: bool) -> None:
        fc = format_copper
        s = dict(v.get("sponsor") or {})
        active = list(s.get("active") or [])
        mx = int(s.get("max", 0))
        i = 0
        if not active:
            self._row(i, f"No explorer carries your colours yet (up to {mx} at once).")
            i += 1
        for a in active[:3]:
            self._row(i, f"{a.get('handle', '?')}  —  {int(a.get('weeks_left', 0))} weeks left  ·  "
                         f"base {fc(int(a.get('base', 0)))}/wk")
            i += 1
        cands = [str(c) for c in list(s.get("candidates") or [])]
        pages = max(1, (len(cands) + _CAND_PAGE - 1) // _CAND_PAGE)
        pg = max(0, min(pages - 1, self._page.get("sponsor", 0)))
        self._page["sponsor"] = pg
        hdr = (f"Candidates  ·  fee {fc(int(s.get('fee', 0)))} for {int(s.get('weeks', 4))} weeks  ·  "
               f"page {pg + 1}/{pages}")
        self._row(i, hdr, b1=("<", "_page", "-1", pg > 0), b2=(">", "_page", "1", pg < pages - 1))
        i += 1
        full = mx > 0 and len(active) >= mx
        for c in cands[pg * _CAND_PAGE:(pg + 1) * _CAND_PAGE]:
            self._row(i, c, b2=("Sponsor", "sponsor", c, not full) if editable else None)
            i += 1
        if not cands:
            self._row(i, "No explorers are looking for a patron right now.")

    def _draw_kitchen(self, v: dict, editable: bool) -> None:
        fc = format_copper
        k = dict(v.get("kitchen") or {})
        on = bool(k.get("active", False))
        self._row(0, f"Contract: signed  —  {int(k.get('hours_left', 0))}h left this season" if on
                  else "Contract: not signed this season")
        self._row(1, f"Garden bed: {k.get('garden', '') or 'empty'}")
        self._row(2, f"Inn pond: {k.get('pond', '') or 'empty'}")
        self._row(3, f"Season fee: {fc(int(k.get('fee', 0)))}")
        if editable and not on:
            self._bar_set(self._rows[5]["y"], [(f"Sign for this season ({fc(int(k.get('fee', 0)))})",
                                               "sign_kitchen", "", True)])
            self._bar[0].bg.scale_x = 0.34
