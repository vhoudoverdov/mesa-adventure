"""Fort Command window: the Quartermaster's view of a frontier fort's Warden's Charter, treasury and garrison.

Pure view. `open(view)` / `refresh(view)` draw a plain dict assembled by the caller (see `FortCommandUI.refresh`
for the keys); every button only calls `on_action(kind, arg)` and the caller re-sends the view afterwards and
replies through `set_message`. The right-hand cards show the garrison, the workers, the works or the Great
Works (`_set_tab`, view only). Actions: ("charter", ""), ("deposit", "100"|"1000"), ("withdraw", "all"),
("hire", unit_id), ("dismiss", unit_id), ("hire_worker", unit_id), ("dismiss_worker", unit_id), ("queue_work", work_id), ("cancel_work", work_id),
("demolish_work", work_id), ("split", ""), ("foreman", ""), ("line", ""), ("bolster", ""), ("rest", ""), ("war_table", ""). Esc / F closes.
"""
from __future__ import annotations

from typing import Any, Callable

from ursina import Entity, Text, camera, color, destroy, mouse

from core.currency import format_copper
from core.fort_garrison import FULL_STRENGTH
from ui.padlock_widget import CloseToggleButton
from ui.theme import ui_layer as _ui_layer, wrap_to_width
from ui.troop_icons import build_troop_icon, set_troop_icon_dimmed

RGB = tuple[int, int, int]
_BTN_OFF: RGB = (136, 128, 116)


class _Button:
    """A clickable quad + label. `show(False)` hides it; `set_active(False)` greys it out.

    Inactive buttons still call `on_click` when `click_when_inactive` is set (the caller explains why via
    `set_message`); otherwise clicks are swallowed.
    """

    def __init__(self, parent: Entity, x: float, y: float, w: float, h: float, label: str,
                 on_click: Callable[[], None], rgb: RGB = (118, 84, 52), order: int = 138,
                 text_scale: float = 0.60, click_when_inactive: bool = False) -> None:
        self.rgb = rgb
        self.active = True
        self.visible = True
        self.action: tuple[str, str] | None = None
        self._cb = on_click
        self._click_inactive = click_when_inactive
        self.bg = _ui_layer(Entity(parent=parent, model="quad", collider="box", position=(x, y, -0.24),
                                   scale=(w, h), color=color.rgba32(*rgb, 240), on_click=self._clicked), order)
        self.txt = _ui_layer(Text(parent=parent, text=label, origin=(0, 0), position=(x, y, -0.26), scale=text_scale,
                                  color=color.rgb32(250, 240, 220), use_tags=False), order + 4)

    def _clicked(self) -> None:
        if self.visible and (self.active or self._click_inactive):
            self._cb()

    def show(self, on: bool) -> None:
        self.visible = bool(on)
        self.bg.enabled = self.visible
        self.txt.enabled = self.visible

    def set_active(self, on: bool) -> None:
        self.active = bool(on)
        self.bg.color = color.rgba32(*(self.rgb if self.active else _BTN_OFF), 240 if self.active else 200)
        self.txt.color = color.rgb32(250, 240, 220) if self.active else color.rgb32(222, 216, 206)

    def label(self, text: str) -> None:
        self.txt.text = text

    def move(self, x: float, y: float) -> None:
        self.bg.x = self.txt.x = x
        self.bg.y = self.txt.y = y


def fit_line(probe: Text, text: str, width: float) -> str:
    """First wrapped line of `text` at `width`, with '...' when anything was cut."""
    if not text:
        return ""
    lines = wrap_to_width(probe, text, width).split("\n")
    if len(lines) <= 1:
        return lines[0]
    first = lines[0]
    while first and wrap_to_width(probe, first + "...", width).count("\n"):
        first = first[:-1]
    return first.rstrip() + "..."


def wrap_lines(probe: Text, text: str, width: float, max_lines: int) -> str:
    """Wrap `text` to `width` and keep at most `max_lines` lines (last one ellipsised when cut)."""
    lines = wrap_to_width(probe, text, width).split("\n") if text else [""]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = fit_line(probe, lines[-1] + " ...", width)
    return "\n".join(lines)


# Palette (parchment page on a navy frame, like the Auction House).
_FRAME: RGB = (36, 44, 76)
_FACE: RGB = (238, 224, 192)
_CARD: RGB = (226, 210, 174)
_CARD_LOCKED: RGB = (208, 200, 186)
_HEADER: RGB = (62, 34, 24)
_INK: RGB = (44, 30, 20)
_INK_SOFT: RGB = (96, 70, 44)
_BLUE: RGB = (40, 48, 96)
_RED: RGB = (140, 50, 40)
_GREEN_BTN: RGB = (46, 120, 70)
_BLUE_BTN: RGB = (46, 98, 150)
_TAB_ON: RGB = (62, 72, 128)
_TAB_OFF: RGB = (118, 126, 154)
_RED_BTN: RGB = (140, 60, 50)

_CARD_W = 0.205
_CARD_H = 0.270
_CARD_XS = (-0.1225, 0.0925, 0.3075, 0.5225)
_CARD_YS = (0.115, -0.162)
_LOG_LINES = 6


class FortCommandUI:
    """Fort Command window. See the module docstring."""

    _PANEL_W = 1.30
    _PANEL_H = 0.86

    def __init__(self, on_action: Callable[[str, str], None]) -> None:
        self._on_action = on_action
        self.is_open = False
        self.site_id = ""
        self._view: dict[str, Any] = {}
        self.root = Entity(parent=camera.ui, enabled=False)
        self._backdrop_root = Entity(parent=camera.ui, enabled=False)
        self._built = False
        self._icons: list[Entity | None] = []
        self._icon_ids: list[str] = []
        self._card_units: list[str] = []
        self._tab = "garrison"

    # --- build ----------------------------------------------------------------------------------------------
    def _text(self, x: float, y: float, s: float = 0.62, rgb: RGB = _INK, origin=(-0.5, 0), txt: str = "",
              order: int = 142) -> Text:
        return _ui_layer(Text(parent=self.root, text=txt, origin=origin, position=(x, y, -0.25), scale=s,
                              color=color.rgb32(*rgb), use_tags=False), order)

    def _quad(self, x: float, y: float, w: float, h: float, rgb: RGB, a: int = 252, order: int = 136) -> Entity:
        return _ui_layer(Entity(parent=self.root, model="quad", position=(x, y, -0.22), scale=(w, h),
                                color=color.rgba32(*rgb, a)), order)

    def _act(self, kind: str, arg: str = "") -> Callable[[], None]:
        return lambda: self._on_action(kind, arg)

    def _ensure_built(self) -> None:
        """Build the charter column, the 8 troop cards and the bottom row on first use."""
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
        self._quad(0.0, hh - 0.032, self._PANEL_W - 0.04, 0.046, _HEADER, order=134)
        self._title = self._text(0.0, hh - 0.032, 0.86, (246, 206, 108), (0, 0))
        self._close_btn = CloseToggleButton(parent=self.root, position=(hw - 0.040, hh - 0.032, -0.27),
                                            on_click=self.close, size=0.028, base_order=150)
        self._status = self._text(0.0, 0.345, 0.62, _BLUE, (0, 0))

        # Left column: Warden's Charter
        lx0, lw = -0.625, 0.375
        lcx = lx0 + lw / 2
        self._quad(lcx, -0.015, lw, 0.61, _CARD)
        self._text(lcx, 0.268, 0.70, _BLUE, (0, 0), "WARDEN'S CHARTER")
        self._quad(lcx, 0.247, lw - 0.03, 0.003, _INK_SOFT, order=137)
        self._c_lines = [self._text(lx0 + 0.015, 0.222 - i * 0.031, 0.60, _INK) for i in range(5)]
        self._c_vals = [self._text(lx0 + lw - 0.015, 0.222 - i * 0.031, 0.60, _INK, (0.5, 0)) for i in range(5)]
        self._bar_bg = self._quad(lcx, 0.128, lw - 0.03, 0.018, (150, 132, 104), order=137)
        self._bar_fill = _ui_layer(Entity(parent=self.root, model="quad", origin=(-0.5, 0),
                                          position=(lx0 + 0.015, 0.128, -0.225), scale=(0.001, 0.018),
                                          color=color.rgba32(64, 140, 76, 255)), 138)
        self._reason = self._text(lx0 + 0.015, 0.105, 0.56, _RED, (-0.5, 0.5))
        self._b_charter = _Button(self.root, lcx, -0.060, lw - 0.03, 0.044, "Buy Charter", self._act("charter"),
                                  _GREEN_BTN, text_scale=0.66)
        self._b_dep100 = _Button(self.root, lx0 + 0.0925, 0.058, 0.170, 0.038, "Deposit 100c",
                                 self._act("deposit", "100"), _BLUE_BTN)
        self._b_dep1k = _Button(self.root, lx0 + lw - 0.0925, 0.058, 0.170, 0.038, "Deposit 1,000c",
                                self._act("deposit", "1000"), _BLUE_BTN)
        self._b_withdraw = _Button(self.root, lcx, 0.014, lw - 0.03, 0.038, "Withdraw surplus",
                                   self._act("withdraw", "all"), (150, 98, 40))
        self._ledger_hdr = self._text(lx0 + 0.015, -0.026, 0.58, _INK_SOFT, txt="Ledger")
        self._log = [self._text(lx0 + 0.015, -0.056 - i * 0.034, 0.50, _INK, (-0.5, 0.5)) for i in range(_LOG_LINES)]

        # Right area: garrison cards
        self._tabs: dict[str, _Button] = {
            tab: _Button(self.root, -0.175 + 0.118 * i, 0.270, 0.110, 0.036, label, (lambda t=tab: self._set_tab(t)), _TAB_OFF,
                         text_scale=0.54)
            for i, (tab, label) in enumerate((("garrison", "Garrison"), ("workers", "Workers"), ("works", "Works"),
                                              ("defenses", "Towers"), ("great", "Great Works")))
        }
        self._b_tab_garrison, self._b_tab_workers = self._tabs["garrison"], self._tabs["workers"]
        ox, oy = _CARD_XS[3], _CARD_YS[1]                     # the crew's orders fill the free eighth place on Works
        self._orders_hdr = self._text(ox, oy + 0.112, 0.60, _BLUE, (0, 0), "CREW'S ORDERS")
        self._orders = {
            kind: _Button(self.root, ox, oy + 0.066 - 0.062 * i, _CARD_W, 0.050, "", self._act(kind), rgb, text_scale=0.50)
            for i, (kind, rgb) in enumerate((("split", _BLUE_BTN), ("foreman", (120, 96, 52)), ("line", (150, 98, 40))))
        }
        self._pull_down = ""                                  # work waiting for a second click on Demolish
        self._crew_info = self._text(-0.225, -0.060, 0.60, _INK, (-0.5, 0.5))
        self._garrison_cap = self._text(0.625, 0.268, 0.60, _INK_SOFT, (0.5, 0))
        self._cards: list[dict[str, Any]] = []
        for i in range(8):
            cx, cy = _CARD_XS[i % 4], _CARD_YS[i // 4]
            card: dict[str, Any] = {"cx": cx, "cy": cy}
            card["bg"] = self._quad(cx, cy, _CARD_W, _CARD_H, _CARD)
            card["edge"] = self._quad(cx, cy + _CARD_H / 2 - 0.004, _CARD_W, 0.008, (150, 108, 58), order=137)
            card["count"] = self._text(cx + _CARD_W / 2 - 0.010, cy + 0.108, 0.66, _BLUE, (0.5, 0))
            card["name"] = self._text(cx, cy + 0.012, 0.56, _INK, (0, 0))
            card["cost"] = self._text(cx, cy - 0.020, 0.46, _INK_SOFT, (0, 0))
            card["cap"] = self._text(cx, cy - 0.052, 0.46, _RED, (0, 0))
            card["hire"] = _Button(self.root, cx - 0.050, cy - 0.100, 0.092, 0.036, "Hire",
                                   (lambda k=i: self._card_action("hire", k)), _GREEN_BTN, text_scale=0.56,
                                   click_when_inactive=True)
            card["dismiss"] = _Button(self.root, cx + 0.050, cy - 0.100, 0.092, 0.036, "Dismiss",
                                      (lambda k=i: self._card_action("dismiss", k)), _RED_BTN, text_scale=0.56)
            self._cards.append(card)
            self._icons.append(None)
            self._icon_ids.append("")
            self._card_units.append("")

        # Bottom row
        self._b_bolster = _Button(self.root, -0.525, -0.348, 0.20, 0.040, "Bolster", self._act("bolster"),
                                  (120, 96, 52))
        self._b_rest = _Button(self.root, -0.315, -0.348, 0.20, 0.040, "Warm Up at Hearth", self._act("rest"),
                               (150, 98, 40))
        self._b_spec = _Button(self.root, -0.075, -0.348, 0.22, 0.040, "Dedicate Wing", self._act("specialize"),
                               (108, 74, 146), text_scale=0.54)
        self._b_spec_next = _Button(self.root, 0.052, -0.348, 0.032, 0.040, ">", self._act("next_spec"),
                                    (86, 62, 118), text_scale=0.60)
        self._b_campaign = _Button(self.root, 0.225, -0.348, 0.27, 0.040, "Launch Assault", self._act("campaign"),
                                   _RED_BTN, text_scale=0.54)
        self._b_war = _Button(self.root, 0.515, -0.348, 0.22, 0.040, "War Table", self._act("war_table"), _BLUE_BTN,
                              text_scale=0.66)
        self._msg = self._text(0.0, -0.310, 0.56, _RED, (0, 0))
        self._foot = self._text(0.0, -0.392, 0.58, (110, 90, 60), (0, 0),
                                "Hire fees and weekly wages come from the fort treasury.   [Esc] Close")

    # --- lifecycle ------------------------------------------------------------------------------------------
    def open(self, view: dict) -> None:
        self._ensure_built()
        self.is_open = True
        self.root.enabled = True
        self._backdrop_root.enabled = True
        self._msg.text = ""
        self._tab = "garrison"
        self._pull_down = ""
        self.refresh(view)

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.root.enabled = False
        self._backdrop_root.enabled = False

    def set_message(self, text: str) -> None:
        self._ensure_built()
        self._msg.text = fit_line(self._msg, str(text or ""), 0.55)

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        return False

    def is_pointer_over(self) -> bool:
        if not self.root.enabled:
            return False
        return (abs(float(mouse.x) - float(self.root.x)) <= self._PANEL_W * 0.5
                and abs(float(mouse.y) - float(self.root.y)) <= self._PANEL_H * 0.5)

    def _set_tab(self, tab: str) -> None:
        if tab != self._tab:
            self._tab = tab
            self._msg.text = ""
            self._pull_down = ""
            self.refresh(self._view)

    def _card_action(self, kind: str, idx: int) -> None:
        if 0 <= idx < len(self._card_units) and self._card_units[idx]:
            uid = self._card_units[idx]
            if self._tab == "workers":
                kind += "_worker"
            elif self._tab == "defenses" and uid.startswith("tower_lv"):
                if kind == "hire":
                    self._on_action("upgrade_tower", uid.removeprefix("tower_lv"))
                return
            elif self._tab in ("works", "great", "defenses"):
                if kind == "hire":
                    kind = "queue_work"
                elif self._work_state(uid) != "built":
                    kind = "cancel_work"
                elif self._pull_down != uid:
                    self._pull_down = uid
                    self.set_message("Its goods will be lost. Click Demolish again to pull it down.")
                    return
                else:
                    kind = "demolish_work"
                self._pull_down = ""
            self._on_action(kind, uid)

    def _work_state(self, work_id: str) -> str:
        return next((str(u["state"]) for u in self._view.get(self._tab) or () if u.get("unit_id") == work_id), "")

    # --- draw -----------------------------------------------------------------------------------------------
    def refresh(self, view: dict) -> None:
        """Redraw from `view` (keys: site_id, title, status, tier, chartered, can_charter, charter_reason,
        charter_fee, purse, treasury, wage_bill, payday_hours, toll_per_day, withdrawable, capacity, troop_total,
        player_contrib, can_bolster, bolster_label, can_rest, log, units, workers, worker_total, worker_capacity,
        crew_info, works, great, great_info, plots_used, plots_total, orders)."""
        self._ensure_built()
        v = dict(view or {})
        self._view = v
        self.site_id = str(v.get("site_id", ""))
        fc = format_copper
        self._title.text = str(v.get("title", "Fort Command"))
        self._status.text = fit_line(self._status, str(v.get("status", "")), 1.20)
        chartered = bool(v.get("chartered", False))
        cap = int(v.get("capacity", 0))
        total = int(v.get("troop_total", 0))
        tab = self._tab
        on_workers = tab == "workers"
        w_total, w_cap = int(v.get("worker_total", 0)), int(v.get("worker_capacity", 0))
        housed = {"workers": f"Workers' quarters {w_total}/{w_cap}", "great": "One per fort",
                  "works": f"Plots {int(v.get('plots_used', 0))}/{int(v.get('plots_total', 0))}",
                  "defenses": f"Towers Lv {int(v.get('tower_level', 0))}/3 · Plots {int(v.get('plots_used', 0))}/{int(v.get('plots_total', 0))}",
                  }.get(tab, f"Barracks {total}/{cap}")
        self._garrison_cap.text = f"{housed}   ·   Tier {int(v.get('tier', 1))}"
        for name, tab_btn in self._tabs.items():
            tab_btn.rgb = _TAB_ON if name == tab else _TAB_OFF
            tab_btn.set_active(True)
        self._b_tab_workers.label(f"Workers ({w_total})" if w_total else "Workers")
        self._crew_info.text = "\n\n".join(
            wrap_to_width(self._crew_info, str(s), 0.83)
            for s in (v.get({"workers": "crew_info", "great": "great_info", "defenses": "defense_info"}.get(tab, "")) or ()))
        orders = dict(v.get("orders") or {}) if tab == "works" and chartered else {}
        self._orders_hdr.enabled = bool(orders)
        for kind, btn in self._orders.items():
            btn.show(kind in orders)
            btn.label(fit_line(btn.txt, str(orders.get(kind, "")), _CARD_W - 0.012))

        for t in self._c_lines + self._c_vals:
            t.text = ""
        if not chartered:
            contrib = float(v.get("player_contrib", 0.0))
            rows = [("Charter fee", fc(int(v.get("charter_fee", 0)))), ("Your purse", fc(int(v.get("purse", 0)))),
                    ("Your support", f"{int(contrib)}/40")]
            for i, (a, b) in enumerate(rows):
                self._c_lines[i].text, self._c_vals[i].text = a, b
            self._bar_bg.enabled = self._bar_fill.enabled = True
            frac = max(0.0, min(1.0, contrib / 40.0))
            self._bar_fill.scale_x = max(0.001, (0.375 - 0.03) * frac)
            reason = "" if v.get("can_charter") else str(v.get("charter_reason", ""))
            if not reason and v.get("can_charter"):
                reason = "The Quartermaster will sign the charter over to you."
            self._reason.color = color.rgb32(*(_RED if not v.get("can_charter") else (46, 110, 60)))
            self._reason.text = wrap_lines(self._reason, reason, 0.345, 5)
            self._reason.enabled = True
            self._b_charter.show(True)
            self._b_charter.label(f"Buy Charter ({fc(int(v.get('charter_fee', 0)))})")
            self._b_charter.set_active(bool(v.get("can_charter", False)))
            for b in (self._b_dep100, self._b_dep1k, self._b_withdraw):
                b.show(False)
            self._ledger_hdr.enabled = False
            for t in self._log:
                t.text = ""
        else:
            rows = [("Treasury", fc(int(v.get("treasury", 0)))), ("Weekly wages", fc(int(v.get("wage_bill", 0)))),
                    ("Payday in", f"{int(v.get('payday_hours', 0))}h"),
                    ("Tolls", f"~{fc(int(v.get('toll_per_day', 0)))}/day"), ("Garrison", f"{total}/{cap}")]
            for i, (a, b) in enumerate(rows):
                self._c_lines[i].text, self._c_vals[i].text = a, b
            self._bar_bg.enabled = self._bar_fill.enabled = False
            self._reason.enabled = False
            self._b_charter.show(False)
            for b in (self._b_dep100, self._b_dep1k, self._b_withdraw):
                b.show(True)
            wd = int(v.get("withdrawable", 0))
            self._b_withdraw.label(f"Withdraw surplus ({fc(wd)})")
            self._b_withdraw.set_active(wd > 0)
            self._ledger_hdr.enabled = True
            log = [str(x) for x in list(v.get("log") or [])][-_LOG_LINES:]
            for i, t in enumerate(self._log):
                t.text = fit_line(t, log[i], 0.345) if i < len(log) else ""

        units = list(v.get("units" if tab == "garrison" else tab) or [])
        for i, card in enumerate(self._cards):
            self._draw_card(i, card, units[i] if i < len(units) else None, chartered)

        self._b_bolster.show(bool(v.get("can_bolster", False)))
        self._b_bolster.label(fit_line(self._b_bolster.txt, str(v.get("bolster_label", "Bolster")) or "Bolster", 0.19))
        self._b_rest.show(bool(v.get("can_rest", False)))
        can_spec = bool(v.get("can_specialize", False))
        self._b_spec.show(can_spec)
        self._b_spec_next.show(can_spec)
        if can_spec:
            self._b_spec.label(fit_line(self._b_spec.txt, str(v.get("spec_label", "Dedicate Wing")), 0.21))
        camp_lbl = str(v.get("campaign_label", ""))
        self._b_campaign.show(bool(camp_lbl))
        if camp_lbl:
            self._b_campaign.label(fit_line(self._b_campaign.txt, camp_lbl, 0.26))

    def _draw_card(self, i: int, card: dict[str, Any], u: dict | None, chartered: bool) -> None:
        widgets = ("bg", "edge", "count", "name", "cost", "cap")
        if u is None:
            for k in widgets:
                card[k].enabled = False
            card["hire"].show(False)
            card["dismiss"].show(False)
            self._card_units[i] = ""
            if self._icons[i] is not None:
                self._icons[i].enabled = False
            return
        for k in widgets:
            card[k].enabled = True
        uid = str(u.get("unit_id", ""))
        self._card_units[i] = uid
        if self._icon_ids[i] != uid or self._icons[i] is None:
            if self._icons[i] is not None:
                destroy(self._icons[i])
            self._icons[i] = build_troop_icon(self.root, uid, card["cx"], card["cy"] + 0.075, size=0.078, order=150)
            self._icons[i].z = -0.255
            self._icon_ids[i] = uid
        icon = self._icons[i]
        icon.enabled = True
        locked = bool(u.get("locked", False))
        set_troop_icon_dimmed(icon, locked)
        card["bg"].color = color.rgba32(*(_CARD_LOCKED if locked else _CARD), 252)
        if "state" in u:
            self._draw_work(card, u, chartered)
            return
        card["cap"].y = card["cy"] - 0.052
        card["count"].scale = 0.66
        count = int(u.get("count", 0))
        mx = int(u.get("max_count", 0))
        vet = int(u.get("max_vet", 0))
        stars = "**" if vet >= 2 else ("*" if vet == 1 else "")
        card["count"].text = f"{stars}x{count}" + (f"/{mx}" if mx > 0 else "")
        card["name"].text = fit_line(card["name"], str(u.get("name", uid)), _CARD_W - 0.012)
        card["cost"].text = fit_line(card["cost"], f"Hire {format_copper(int(u.get('hire', 0)))} · "
                                                    f"{format_copper(int(u.get('wage', 0)))}/wk", _CARD_W - 0.010)
        can_hire = bool(u.get("can_hire", False))
        if locked:
            caption = f"Unlocks at T{int(u.get('min_tier', 1))}"
        elif not chartered:
            caption = "Charter required"
        elif int(u.get("strength", count * FULL_STRENGTH)) < count * FULL_STRENGTH:
            caption = f"Refitting: {int(u['strength'])}/{count * FULL_STRENGTH} strength"
        elif not can_hire:
            caption = str(u.get("hire_reason", ""))
        else:
            caption = str(u.get("note", ""))
        good_news = bool(u.get("note")) and caption == u.get("note")
        card["cap"].color = color.rgb32(*(_GREEN_BTN if good_news else _RED))
        card["cap"].text = fit_line(card["cap"], caption, _CARD_W - 0.010)
        show_btns = chartered and not locked
        card["hire"].label("Hire")
        card["dismiss"].label("Dismiss")
        card["hire"].show(show_btns)
        card["hire"].set_active(can_hire)
        if show_btns and count > 0:
            card["dismiss"].show(True)
            card["dismiss"].move(card["cx"] + 0.050, card["cy"] - 0.100)
            card["hire"].move(card["cx"] - 0.050, card["cy"] - 0.100)
        else:
            card["dismiss"].show(False)
            card["hire"].move(card["cx"], card["cy"] - 0.100)

    def _draw_work(self, card: dict[str, Any], u: dict, chartered: bool) -> None:
        """A building: what it costs, what it does, and whether it stands, is going up or waits in the queue."""
        state = str(u["state"])
        card["count"].scale = 0.50
        card["count"].text = {"built": "Built", "queued": "Queued", "building": f"{int(u.get('percent', 0))}%"}.get(state, "")
        card["name"].text = fit_line(card["name"], str(u.get("name", "")), _CARD_W - 0.012)
        card["cost"].text = fit_line(card["cost"], str(u.get("cost", "")), _CARD_W - 0.010)
        card["cap"].y = card["cy"] - 0.054
        card["cap"].color = color.rgb32(*(_GREEN_BTN if state == "built" else _INK_SOFT))
        text = f"{u.get('blurb', '')}. Unlocks at T{int(u.get('min_tier', 1))}" if u.get("locked") else str(u.get("blurb", ""))
        card["cap"].text = wrap_lines(card["cap"], text, _CARD_W - 0.012, 2)
        can = chartered and not u.get("locked")
        is_upgrade = bool(u.get("is_upgrade", False))
        card["hire"].show(can and state == "open")
        card["hire"].label("Upgrade" if is_upgrade else "Build")
        card["hire"].set_active(bool(u.get("can_queue")))
        card["hire"].move(card["cx"], card["cy"] - 0.106)
        card["dismiss"].show(can and state != "open" and not is_upgrade)
        card["dismiss"].label("Demolish" if state == "built" else "Cancel")
        card["dismiss"].move(card["cx"], card["cy"] - 0.106)
