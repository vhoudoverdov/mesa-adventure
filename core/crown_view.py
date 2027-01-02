"""What the throne room window shows: plain rows built from `CrownSeat` (`core/crown_seat.py`), drawn by `ui/castle_court_ui.py`.

`court_view(fo, ...)` returns `{"tabs": {tab_id: {"blurb", "rows"}}, "tab", "purse", "log"}`. A row is
`(name, detail, buttons)` with at most one button, a tuple of `(label, action kind, argument, active)`.
"""
from __future__ import annotations

from typing import Any

from core import crown_seat as cs
from core.currency import format_copper
from core.fort_garrison import FULL_STRENGTH, TROOP_BY_ID
from core.fort_works import WORK_BY_ID
from core.frontier_outposts_site import OUTPOST_SITES

Button = tuple[str, str, str, bool]
Row = tuple[str, str, tuple[Button, ...]]

TABS: tuple[tuple[str, str], ...] = (("works", "Wings"), ("court", "Court"), ("services", "Services"), ("defence", "Defence"),
                                     ("invasion", "Invasion"))
_GOOD_NAME: dict[str, str] = {"wood": "timber", "ore": "ore", "herbs": "herbs"}
_FAVOR: dict[int, str] = {-3: "its envoy has left", -2: "its envoy has left", -1: "holds a grudge", 0: "loyal", 1: "pleased",
                          2: "devoted", 3: "devoted"}


def goods_label(goods: dict[str, float]) -> str:
    parts = [f"{n:.0f} {_GOOD_NAME[g]}" if n >= 0.95 else f"a little {_GOOD_NAME[g]}" for g, n in goods.items() if n > 0.05]
    return ", ".join(parts) or "nothing"


def _works(c: cs.CrownSeat, fo: Any) -> list[Row]:
    rows: list[Row] = []
    for pid in (*cs.WING_BY_ID, cs.WALLS):
        walls = pid == cs.WALLS
        spec = cs.WING_BY_ID.get(pid)
        name = c.project_name(pid)
        keeper = cs.site_name("dwarven_approach" if spec is None else spec.site_id)
        state = "site" if walls and c.project == pid else ("none" if walls else c.state_of(fo, pid))
        blurb = "Stronger defences when raiders attack" if spec is None else spec.blurb
        if walls and c.walls == 0:
            blurb += ", and a terrace outside the castle tavern"
        if walls and c.walls >= cs.MAX_WALLS:
            rows.append((f"{name}  (finished)", blurb, ()))
            continue
        if state == "working":
            rows.append((f"{name}  (at work)", f"{blurb}. Kept by {keeper}.", ()))
            continue
        if state == "dark":
            rows.append((f"{name}  (empty)", f"Its people are gone until {keeper} is friendly and has an envoy here.", ()))
            continue
        ok, why = c.can_build(fo, pid)
        left = goods_label(c.missing(fo, pid))
        if state == "site" or c.project == pid:
            rows.append((f"{name}  (building, {c.progress_of(fo, pid):.0%})", f"Still needs {left}.", ()))
            continue
        tag = "  (burned)" if state == "burned" else ""
        rows.append((f"{name}{tag}", f"{blurb}. Needs {left}." if ok else why,
                     (("Rebuild" if state == "burned" else "Build", "build", pid, ok),)))
    return rows


def _court(c: cs.CrownSeat, fo: Any) -> list[Row]:
    rows: list[Row] = []
    p = c.petition
    if p is None:
        rows.append(("No envoys are waiting", f"The next petition is due in about {max(1, int(c.petition_wait_h / 24.0 + 0.5))} days.", ()))
    else:
        for sid, ask in zip(p.sites, p.asks):
            want, gives = cs.ASKS[ask]
            rows.append((f"{cs.site_name(sid)} asks for {want}", f"Brings {gives}.", (("Grant", "grant", sid, True),)))
        rows.append(("Only one can be granted", f"The other fort loses heart. In {int(p.hours_left)}h the King decides.", ()))
    for s in OUTPOST_SITES:
        if c.friendly(fo, s.site_id):
            who = "chartered by you" if fo.holdings.is_chartered(s.site_id) else "sends a few goods each day"
            rows.append((f"{s.name}: {_FAVOR[c.favor.get(s.site_id, 0)]}", who[0].upper() + who[1:] + ".", ()))
        else:
            rows.append((f"{s.name}: no envoy", "The fort is not in friendly hands.", ()))
    return rows


def _services(c: cs.CrownSeat, fo: Any, purse: int, market: Any | None, hour: float | None) -> list[Row]:
    rows: list[Row] = []

    def idle(wing: str) -> bool:
        if c.working(fo, wing):
            return False
        rows.append((cs.WING_BY_ID[wing].name, "Nobody is at work here." if c.standing(wing) else "Burned down." if wing in c.burned else "Not built.", ()))
        return True

    if not idle("campaign"):
        plans = []
        for s in OUTPOST_SITES:
            st = fo.states[s.site_id]
            if st.stage == "raider_camp":
                work = st.raiders.project if st.raiders is not None else ""
                plans.append(f"{s.name} T{st.tier}" + (f", building {WORK_BY_ID[work].name}" if work in WORK_BY_ID else ""))
        rows.append(("Campaign Table", "; ".join(plans) + "." if plans else "No stronghold stands on the maps.", ()))
    if not idle("rangers"):
        guess = fo.raid_forecast(hour=hour)
        rows.append(("Rangers' Post", f"Most likely raided next: {cs.site_name(guess[0])}, in about {guess[1]}h."
                     if guess else "No fort is in danger for now.", ()))
    if not idle("feast"):
        guest = c.feast_guest(fo)
        rows.append(("Feast Table", f"{guest} will ride with your next assault." if guest
                     else "No defender of a fort has come to dine yet.", ()))
    if not idle("stall"):
        price = c.stall_price(market)
        forts = list(fo.holdings.forts)
        for sid in forts[:2] if c.stall else ():
            rows.append((f"Saltwind Stall: {goods_label(c.stall)} to {cs.site_name(sid)}", "The last wagon's load, sent to your fort.",
                         ((format_copper(price), "buy", sid, purse >= price),)))
        if not c.stall:
            rows.append(("Saltwind Stall", "No wagon has unloaded in Crownwatch lately.", ()))
        elif not forts:
            rows.append((f"Saltwind Stall: {goods_label(c.stall)}", "Sold only to forts you hold a charter for.", ()))
    if not idle("infirmary"):
        free = cs.INFIRMARY_BEDS - len(c.beds)
        for r in c.beds:
            rows.append((f"Infirmary: {TROOP_BY_ID[r.unit_id].name} from {cs.site_name(r.site_id)}",
                         f"Back at full strength in {int(r.hours_left)}h." if r.hours_left > 0 else "Healed. Waiting for a free bunk.", ()))
        hurt = c.bed_candidates(fo)[:3 if free else 0]
        for sid, unit, strength in hurt:
            rows.append((f"{TROOP_BY_ID[unit].name} at {cs.site_name(sid)}, {strength}/{FULL_STRENGTH} strength",
                         f"Away for {int(cs.INFIRMARY_HOURS)}h, free of charge.", (("Admit", "admit", f"{sid}|{unit}", True),)))
        if free and not hurt:
            rows.append(("Royal Infirmary", f"{free} bed{'s' if free != 1 else ''} free. No regiment of yours is badly hurt.", ()))
    return rows


def _defence(c: cs.CrownSeat, fo: Any) -> list[Row]:
    m = c.march
    rows: list[Row] = [(f"Walls: {cs.WALL_NAMES[c.walls]}", f"Guard: {sum(c.guard().values())} regiments. Attacks beaten off: {c.sieges_won}.", ())]
    rows += [(head, detail, ()) for head, detail in fo.host.status_rows(rangers=c.working(fo, "rangers"))]
    if fo.host.known:
        rows += [(head, detail, ()) for head, detail in fo.host.strongholds.rows()]
    if m is None:
        held = fo.frontline_counts()[2]
        if not any(c.standing(w) for w in c.built):
            rows.append(("No warhost is on the road", "Raiders see nothing here worth burning yet.", ()))
        elif c.cooldown_h > 0.0:
            rows.append(("No warhost is on the road", "The raiders are still licking their wounds.", ()))
        else:
            danger = c.menace / cs.MENACE_HOURS
            mood = "gathering fast" if danger >= 0.66 else "gathering" if danger >= 0.33 else "quiet"
            rows.append((f"No warhost is on the road. The raiders are {mood}.",
                         f"They hold {held} of 6 forts. While they hold {cs.MENACE_FORTS} or more, a warhost gathers.", ()))
        return rows
    size = "huge" if m.strength >= 1.3 else "large" if m.strength >= 1.0 else "weakened"
    if m.at_gates:
        rows.append((f"A {size} warhost from {cs.site_name(m.origin)} is at the gates", f"It attacks within {max(1, int(m.siege_left))}h.",
                     (("Command", "command", "", c.can_command()),)))
    else:
        rows.append((f"A {size} warhost from {cs.site_name(m.origin)} is on the road", f"About {m.hours_to_gates}h away. "
                     + ("Its vanguard is broken." if m.vanguard_beaten else "Meet it on the road to break its vanguard."), ()))
    for r in c.relief:
        rows.append((f"Relief here: {TROOP_BY_ID[r.unit_id].name} from {cs.site_name(r.site_id)}", f"Strength {r.strength}/{FULL_STRENGTH}.", ()))
    for sid in fo.holdings.forts:
        ok, why = c.can_send_relief(fo, sid)
        rows.append((f"Relief from {cs.site_name(sid)}", "Its best regiment marches here and returns after the battle." if ok else why,
                     (("Send", "relief", sid, ok),)))
    return rows


_BLURB: dict[str, str] = {
    "works": "Forts raise and keep each wing. Send a supply wagon to the castle from a fort's Orders to build faster.",
    "court": "Two envoys, one answer. The fort you refuse will remember it.",
    "services": "What the wings can do for you today.",
    "defence": "If raiders break in, wings burn and must be rebuilt.",
    "invasion": "Hold a fort on the Far Shore, push the front, and march on the Hollow Throne to win peace.",
}


def court_view(fo: Any, *, purse: int = 0, market: Any | None = None, hour: float | None = None,
               at_port: bool = False, at_banner: bool = False) -> dict[str, Any]:
    c: cs.CrownSeat = fo.crown
    rows = {"works": _works(c, fo), "court": _court(c, fo), "services": _services(c, fo, purse, market, hour), "defence": _defence(c, fo),
            "invasion": fo.host.invasion.rows(fo, purse, at_port=at_port, at_banner=at_banner)}
    urgent = "defence" if c.march is not None else "invasion" if fo.host.invasion.attack is not None else ("court" if c.petition is not None else "works")
    return {"tabs": {t: {"blurb": _BLURB[t], "rows": r} for t, r in rows.items()}, "tab": urgent, "purse": int(purse),
            "log": list(c.log[-4:])}
