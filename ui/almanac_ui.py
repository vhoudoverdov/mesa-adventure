"""Realm Almanac & Homestead Tracker UI (`ui/almanac_ui.py`).

Pure view. Tracks and summarizes all "side" characteristics of the realm in one tabbed window
opened via `[H]`:
  - **Season & World (`season`)**: Calendar, active seasonal ecology/world tendencies, Weather
    Fronts (current biome + Pinecrest rain-soak), Astral Tides & alignment, active World Pulses.
  - **Homestead (`homestead`)**: Bramwell's Herb Garden (growth, watering, compost, rent),
    Pinecrest Fish Pond (ripening, daily feedings, rent), and all 4 Backyard Stations including
    the Apiary Beehive (progress %, bloom speed-up, total refined).
  - **Daily & Mail (`daily`)**: Mailbox unread/gift summary with one-click letter reading,
    Coral Cove & Drowning Flats beachcombing counts (+ tide phase), Post-Rain foraging rings,
    and yearly Seasonal Festival ritual checklist.
  - **Side Jobs (`jobs`)**: Active Crafter Work Orders, Caravans/Supply Runs, Inn Room / Kitchen
    Contract, and next Pinecrest Card Cup date.

Esc / H closes, Tab cycles tabs. Action callbacks fire `on_action(kind, arg)`.
"""
from __future__ import annotations

from typing import Any, Callable

from ursina import Entity, Text, camera, color, mouse

from ui.fort_command_ui import _Button, fit_line
from ui.padlock_widget import CloseToggleButton
from ui.theme import ui_layer as _ui_layer

RGB = tuple[int, int, int]

TABS: tuple[tuple[str, str], ...] = (
    ("season", "Season & World"),
    ("homestead", "Homestead"),
    ("daily", "Daily & Mail"),
    ("jobs", "Side Jobs"),
)
_TAB_IDS: tuple[str, ...] = tuple(t for t, _l in TABS)

_FRAME: RGB = (44, 54, 40)
_FACE: RGB = (238, 226, 198)
_HEADER: RGB = (52, 68, 46)
_ROW: RGB = (228, 214, 182)
_ROW_ALT: RGB = (218, 202, 168)
_INK: RGB = (42, 32, 22)
_INK_SOFT: RGB = (96, 74, 48)
_GREEN: RGB = (38, 102, 52)
_BLUE: RGB = (42, 68, 118)
_AMBER: RGB = (148, 92, 26)
_RED: RGB = (148, 52, 42)
_TAB_ON: RGB = (58, 92, 56)
_TAB_OFF: RGB = (112, 122, 104)

_ROWS = 12
_ROW_H = 0.044
_ROW_Y0 = 0.215
_ROW_X0 = -0.600
_ROW_W = 1.20


def progress_bar_str(frac: float, width: int = 12) -> str:
    """Compact ASCII progress bar `[######......] 50%`."""
    f = max(0.0, min(1.0, float(frac)))
    filled = int(round(f * width))
    return f"[{'#' * filled}{'.' * (width - filled)}] {int(round(f * 100))}%"


def build_almanac_view(
    *,
    profile: Any,
    calendar: Any,
    biome_id: str,
    tide_level: float = 0.0,
    tide_phase: str = "",
) -> dict[str, Any]:
    """Assemble the pure-data dict consumed by `AlmanacUI.refresh(view)` (headless-testable)."""
    em = profile.emergence
    now = float(getattr(calendar, "total_hours", 0.0))
    year = int(getattr(calendar, "year", 0))
    day = int(getattr(calendar, "day", 0))
    hour = float(getattr(calendar, "hour", 0.0))
    season = str(getattr(calendar, "season", "spring")).lower()
    total_day = year * 100 + day

    header = f"Year {year + 1}, {season.title()} Day {day + 1}  |  {int(hour):02d}:{int((hour % 1) * 60):02d}"

    # --- Tab 1: Season & World ---
    season_rows: list[tuple[str, str, RGB]] = []
    season_blurb = {
        "spring": "Herbs flourish (+regrowth), rain fronts common, wildlife waking up.",
        "summer": "Warm waters & abundant fish, heatwaves & storms drive alchemy demand.",
        "autumn": "Peak harvest markets, coastal fogs, brisk tavern & festival trade.",
        "winter": "Warm-weather critters hibernate; timber & elixirs command higher value.",
    }.get(season, "Balanced realm weather and trade.")
    season_rows.append(("Season Tendency", season_blurb, _GREEN))

    # Festival status
    fest = em.festivals.active_festival()
    if fest is not None:
        done = em.festivals.ritual_done(year, fest.festival_id)
        f_txt = f"{fest.name} ACTIVE NOW! Ritual: {'Completed' if done else 'Available at Pinecrest Inn'}"
        season_rows.append(("Active Festival", f_txt, _AMBER if not done else _GREEN))
    else:
        from core.festivals import FESTIVAL_SPECS

        nxt = min(FESTIVAL_SPECS, key=lambda f: (f.start_day - day) % 100)
        diff = (nxt.start_day - day) % 100
        season_rows.append(("Next Festival", f"{nxt.name} in {diff} day(s) (Day {nxt.start_day + 1})", _INK_SOFT))

    # Weather fronts
    wf = getattr(em, "weather_fronts", None)
    if wf is not None:
        v_soak = float(getattr(wf, "rain_soak", {}).get("valley", 0.0))
        b_soak = float(getattr(wf, "rain_soak", {}).get(biome_id, 0.0))
        pine_rain = "Rain-soaked (auto-waters garden!)" if v_soak >= 0.35 else f"Dry ({int(v_soak * 100)}% soak)"
        season_rows.append(("Pinecrest Weather", pine_rain, _BLUE if v_soak >= 0.35 else _INK_SOFT))
        here_txt = f"{biome_id.replace('_', ' ').title()}: {int(b_soak * 100)}% rain soak"
        if hasattr(wf, "forecast_line"):
            fc = wf.forecast_line()
            if fc:
                here_txt = f"{here_txt}  |  {fc.capitalize()}"
        season_rows.append(("Local Weather", here_txt, _INK))

    # Astral tides
    astral = getattr(em, "astral", None)
    if astral is not None and hasattr(astral, "current"):
        snap = astral.current()
        lunar = getattr(snap, "lunar_name", "Unknown")
        elem = getattr(snap, "dominant_element", "balanced")
        align = getattr(snap, "conjunction", "") or "None"
        season_rows.append(("Astral Sky", f"{lunar}  |  Elemental Tide: {str(elem).title()}  |  Alignment: {align}", _BLUE))

    # Active World Pulses
    pulses = list(getattr(em, "active_pulses", ()) or ())
    if pulses:
        for p in pulses[:4]:
            season_rows.append((f"Pulse: {p.biome_name}", f"{p.title} ({p.effect_kind.replace('_', ' ')})", _GREEN))
    else:
        season_rows.append(("World Pulses", "No regional world pulses active right now.", _INK_SOFT))

    # --- Tab 2: Homestead ---
    home_rows: list[tuple[str, str, RGB]] = []
    garden = profile.garden
    bed = garden.beds[0]
    if not garden.unlocked:
        home_rows.append(("Herb Garden", "Not rented yet — ask Bramwell at The Pinecrest Inn.", _INK_SOFT))
    else:
        rent_str = "RENT DUE (pay Bramwell)" if garden.rent_due(now) else "Lease paid"
        if bed.empty:
            home_rows.append(("Herb Garden", f"Empty bed  |  {rent_str}  |  Compost: {garden.compost_charges}/5", _AMBER if garden.rent_due(now) else _INK))
        else:
            from assets.professions.herbalism import HERB_BY_ID

            hname = HERB_BY_ID[bed.herb_id].name
            total_h = max(1.0, bed.total_grow_hours())
            left_h = bed.hours_left(now)
            frac = 1.0 - (left_h / total_h)
            stage_lbl = "RIPE!" if left_h <= 0.0 else f"{left_h:.1f}h left"
            wat = "Watered" if bed.watered_today(now) else "Needs water"
            comp = " +Compost" if bed.composted else ""
            home_rows.append(("Herb Garden", f"{hname} {progress_bar_str(frac, 10)} {stage_lbl} ({wat}{comp})", _GREEN if left_h <= 0.0 else _INK))
            home_rows.append(("Garden Care", f"Lease: {rent_str}  |  Shiny boost: +{int(bed.shiny_boost * 100)}%  |  Compost Bin: {garden.compost_charges}/5", _INK_SOFT))

    pond = profile.pond
    if not pond.unlocked:
        home_rows.append(("Fish Pond", "Not rented yet — ask Bramwell at The Pinecrest Inn.", _INK_SOFT))
    else:
        rent_str = "RENT DUE" if pond.rent_due(now) else "Lease paid"
        if pond.empty:
            home_rows.append(("Fish Pond", f"Empty — release 2-4 wild fish  |  {rent_str}", _AMBER if pond.rent_due(now) else _INK))
        elif pond.ripe(now):
            home_rows.append(("Fish Pond", f"RIPE! {len(pond.batch)} fish waiting to be caught  |  Fed {pond.feed_count}/3", _GREEN))
        else:
            left_h = pond.hours_left(now)
            frac = 1.0 - (left_h / max(1.0, pond.hatch_hours))
            fed_lbl = "Fed today" if pond.fed_today(now) else "Can feed today"
            home_rows.append(("Fish Pond", f"Breeding {progress_bar_str(frac, 10)} {left_h:.1f}h left ({fed_lbl}, {pond.feed_count}/3)", _BLUE))

    # Backyard Stations (all 4 including Apiary Beehive)
    from core.inn_stations import INN_STATIONS

    st = em.inn_stations
    bloom_active = garden.has_blooming_crop(now)
    for spec in INN_STATIONS:
        if st.is_unlocked(spec.station_id):
            acc = float(st.accums.get(spec.station_id, 0.0))
            frac = min(1.0, acc / max(1.0, spec.interval_hours))
            extra = " (Bloom +30%!)" if (spec.station_id == "apiary_hive" and bloom_active) else ""
            home_rows.append((spec.name, f"{progress_bar_str(frac, 10)} {acc:.1f}/{spec.interval_hours:.0f}h{extra}", _GREEN if frac >= 0.85 else _INK))
        else:
            home_rows.append((spec.name, f"Locked ({spec.cost_copper}c + {spec.raw_qty}x {spec.raw_good} at Bramwell)", _INK_SOFT))

    # --- Tab 3: Daily & Mail ---
    daily_rows: list[tuple[str, str, RGB]] = []
    mb = em.mailbox
    unread = mb.unread_count
    unclaimed = mb.unclaimed_count
    in_transit = len(getattr(mb, "pending_replies", ()))
    transit_tag = f", {in_transit} reply(s) in transit" if in_transit else ""
    mail_summary = f"{unread} unread, {unclaimed} gift(s){transit_tag} (Pinecrest / Crownwatch / Faire / Hearthwind)"
    daily_rows.append(("Realm Mailboxes", mail_summary, _AMBER if unread > 0 else _INK_SOFT))
    for letter in mb.letters[:4]:
        tag = "[NEW] " if not letter.read else ("[GIFT] " if (not letter.claimed and (letter.gift_copper or letter.gift_item_id)) else "")
        daily_rows.append((f"Mail: {letter.sender[:18]}", f"{tag}{letter.subject}", _BLUE if not letter.read else _INK_SOFT))

    rain_soak = getattr(wf, "rain_soak", {}) if wf is not None else {}
    counts = em.daily_forage.summary_counts(total_day, rain_soak=rain_soak, tide_level=tide_level)
    b_rem, b_tot = counts["beach"]
    f_rem, f_tot = counts["flats_tide"]
    r_rem, r_tot = counts["rain_forage"]
    daily_rows.append(("Coral Cove Beach", f"{b_rem}/{b_tot} wash-up spots remaining today (bottles Read: {em.daily_forage.bottles_read})", _GREEN if b_rem > 0 else _INK_SOFT))
    tide_txt = f"{f_rem}/{f_tot} low-tide spots" if f_tot > 0 else f"Submerged (tide: {tide_phase or 'high'})"
    daily_rows.append(("Drowning Flats", tide_txt, _BLUE if f_rem > 0 else _INK_SOFT))
    rain_txt = f"{r_rem}/{r_tot} post-rain mushroom rings active!" if r_tot > 0 else "None (appears after rain in Valley / Dark Forest)"
    daily_rows.append(("Post-Rain Forage", rain_txt, _GREEN if r_rem > 0 else _INK_SOFT))

    from core.festivals import FESTIVAL_SPECS

    fest_bits = []
    for f in FESTIVAL_SPECS:
        mark = "Done" if em.festivals.ritual_done(year, f.festival_id) else (
            "NOW" if em.festivals.active_festival_id == f.festival_id else f"D{f.start_day + 1}"
        )
        fest_bits.append(f"{f.season[:3].title()}:{mark}")
    daily_rows.append(("Yearly Festivals", "  |  ".join(fest_bits), _INK))

    # --- Tab 4: Side Jobs ---
    job_rows: list[tuple[str, str, RGB]] = []
    wo = getattr(em, "work_orders", None)
    active_orders = list(getattr(wo, "active_orders", ()) or ()) if wo is not None else []
    if active_orders:
        for order in active_orders[:4]:
            rem = float(getattr(order, "hours_remaining", 0.0))
            status = "READY FOR PICKUP!" if rem <= 0.0 else f"{rem:.1f}h remaining"
            job_rows.append((f"Order: {order.vendor_name}", status, _GREEN if rem <= 0.0 else _INK))
    else:
        job_rows.append(("Work Orders", "No active crafter commissions.", _INK_SOFT))

    car = getattr(em, "caravans", None)
    active_cars = list(getattr(car, "active_runs", ()) or ()) if car is not None else []
    if active_cars:
        for run in active_cars[:3]:
            rem = float(getattr(run, "hours_remaining", 0.0))
            lbl = getattr(run, "label", getattr(run, "route_id", "Caravan"))
            job_rows.append((f"Caravan: {lbl}", "Arriving!" if rem <= 0.0 else f"{rem:.1f}h remaining", _BLUE))
    else:
        job_rows.append(("Caravans", "No active caravans or supply runs (visit Captain Vane).", _INK_SOFT))

    room_str = f"Room #{profile.owned_tavern_room} (Permanent)" if profile.owned_tavern_room else "Not owned (2g 50s at Bramwell)"
    job_rows.append(("Pinecrest Room", room_str, _GREEN if profile.owned_tavern_room else _INK_SOFT))

    holdings = getattr(em, "holdings", None)
    if holdings is not None and hasattr(holdings, "total_pending"):
        pend = int(holdings.total_pending())
        job_rows.append(("Passive Holdings", f"{pend}c unclaimed across charters/bank/kitchen" if pend > 0 else "All dividends collected.", _AMBER if pend > 0 else _INK_SOFT))

    ct = getattr(em, "card_tournament", None)
    if ct is not None:
        cup_days = (20, 45, 70, 95)
        nxt_cup = min(cup_days, key=lambda d: (d - day) % 100)
        cup_diff = (nxt_cup - day) % 100
        job_rows.append(("Pinecrest Card Cup", "Today at 14:00!" if cup_diff == 0 else f"Next tournament in {cup_diff} day(s) (Day {nxt_cup + 1})", _BLUE if cup_diff <= 2 else _INK_SOFT))

    latest_id = mb.letters[0].letter_id if mb.letters else ""
    return {
        "header": header,
        "tabs": {
            "season": season_rows,
            "homestead": home_rows,
            "daily": daily_rows,
            "jobs": job_rows,
        },
        "latest_letter_id": latest_id,
        "unread_mail": unread,
    }


class AlmanacUI:
    """Tabbed Realm Almanac & Homestead Tracker (`[H]`)."""

    _PANEL_W = 1.28
    _PANEL_H = 0.84

    def __init__(self, on_action: Callable[[str, str], None] | None = None) -> None:
        self._on_action = on_action or (lambda _k, _a: None)
        self.is_open = False
        self.tab = "season"
        self._view: dict[str, Any] = {}
        self.root = Entity(parent=camera.ui, enabled=False)
        self._backdrop_root = Entity(parent=camera.ui, enabled=False)
        self._built = False

    def _text(self, x: float, y: float, s: float = 0.58, rgb: RGB = _INK, origin=(-0.5, 0), txt: str = "", order: int = 142) -> Text:
        return _ui_layer(
            Text(parent=self.root, text=txt, origin=origin, position=(x, y, -0.25), scale=s, color=color.rgb32(*rgb), use_tags=False),
            order,
        )

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        _ui_layer(Entity(parent=self._backdrop_root, model="quad", collider="box", position=(0, 0, -0.18),
                         scale=(2.4, 1.2), color=color.rgba32(8, 10, 12, 165)), 130)
        hw, hh = self._PANEL_W * 0.5, self._PANEL_H * 0.5
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0, -0.20), scale=(self._PANEL_W, self._PANEL_H),
                         color=color.rgba32(*_FRAME, 252)), 132)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.012, -0.21),
                         scale=(self._PANEL_W - 0.04, self._PANEL_H - 0.064), color=color.rgba32(*_FACE, 252)), 133)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, hh - 0.032, -0.22),
                         scale=(self._PANEL_W - 0.04, 0.046), color=color.rgba32(*_HEADER, 252)), 134)
        self._text(0.0, hh - 0.032, 0.84, (244, 214, 126), (0, 0), "REALM ALMANAC & HOMESTEAD")
        self._close_btn = CloseToggleButton(parent=self.root, position=(hw - 0.040, hh - 0.032, -0.27),
                                            on_click=self.close, size=0.028, base_order=150)
        self._subhead = self._text(0.0, 0.340, 0.60, _INK_SOFT, (0, 0))

        self._tab_btns: dict[str, _Button] = {}
        tw = 0.285
        for i, (tid, label) in enumerate(TABS):
            b = _Button(self.root, -0.442 + i * 0.295, 0.286, tw, 0.040, label, (lambda t=tid: self.set_tab(t)),
                        _TAB_OFF, text_scale=0.58)
            self._tab_btns[tid] = b

        self._row_bgs: list[Entity] = []
        self._row_keys: list[Text] = []
        self._row_vals: list[Text] = []
        for idx in range(_ROWS):
            ry = _ROW_Y0 - idx * _ROW_H
            bg = _ui_layer(
                Entity(parent=self.root, model="quad", position=(0.0, ry, -0.22), scale=(_ROW_W, _ROW_H - 0.004),
                       color=color.rgba32(*(_ROW if idx % 2 == 0 else _ROW_ALT), 245)),
                136,
            )
            k_txt = self._text(_ROW_X0 + 0.015, ry, 0.56, _INK, (-0.5, 0))
            v_txt = self._text(_ROW_X0 + 0.315, ry, 0.55, _INK_SOFT, (-0.5, 0))
            self._row_bgs.append(bg)
            self._row_keys.append(k_txt)
            self._row_vals.append(v_txt)

        self._btn_read_mail = _Button(
            self.root, 0.44, -0.355, 0.28, 0.040, "Read Latest Mail",
            self._read_latest_mail, _BLUE, text_scale=0.56,
        )
        self._footer = self._text(-0.59, -0.355, 0.52, _INK_SOFT, (-0.5, 0),
                                  "[Tab] Switch tab   |   [H] / [Esc] Close   |   Visit any Mailbox to claim gifts")

    def _read_latest_mail(self) -> None:
        lid = str(self._view.get("latest_letter_id", ""))
        if lid:
            self._on_action("read_mail", lid)

    def open(self, view: dict[str, Any], tab: str | None = None) -> None:
        self._ensure_built()
        if tab in _TAB_IDS:
            self.tab = tab
        self.is_open = True
        self._backdrop_root.enabled = True
        self.root.enabled = True
        self.refresh(view)

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self._backdrop_root.enabled = False

    def set_tab(self, tab: str) -> None:
        if tab in _TAB_IDS:
            self.tab = tab
            if self.is_open:
                self.refresh(self._view)

    def refresh(self, view: dict[str, Any]) -> None:
        self._view = view or {}
        if not self._built:
            return
        self._subhead.text = str(self._view.get("header", ""))
        for tid, btn in self._tab_btns.items():
            btn.rgb = _TAB_ON if tid == self.tab else _TAB_OFF
            btn.set_active(True)
        rows = list((self._view.get("tabs") or {}).get(self.tab, ()))
        for idx in range(_ROWS):
            if idx < len(rows):
                k, v, rgb = rows[idx]
                self._row_bgs[idx].enabled = True
                self._row_keys[idx].enabled = True
                self._row_vals[idx].enabled = True
                self._row_keys[idx].text = fit_line(self._row_keys[idx], str(k), 0.29)
                self._row_vals[idx].text = fit_line(self._row_vals[idx], str(v), 0.86)
                self._row_vals[idx].color = color.rgb32(*rgb)
            else:
                self._row_bgs[idx].enabled = False
                self._row_keys[idx].enabled = False
                self._row_vals[idx].enabled = False
        show_mail_btn = (self.tab == "daily") and bool(self._view.get("latest_letter_id"))
        self._btn_read_mail.show(show_mail_btn)

    def update(self) -> None:
        pass

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "h"):
            self.close()
            return True
        if key == "tab":
            i = (_TAB_IDS.index(self.tab) + 1) % len(_TAB_IDS)
            self.set_tab(_TAB_IDS[i])
            return True
        return True
