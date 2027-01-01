"""The Host: the enemy beyond the southern sea that sends the raids on the mainland forts (engine-free).

`HostWar` is `FrontierOutpostsSim.host` (saved under `"frontier_outposts"` -> `"host"`), stepped once an in-game hour.

- **Fleet**: the sim's flashpoint timer still sets how often forts are raided. Up to `PLAN_HOURS` before one is due,
  `FrontierOutpostsSim._plan_flashpoint` picks its target; if that is a friendly fort, a `Fleet` sails for it. The ships
  follow `SEA_LANE` to the beach by Coral Cove, then the force marches the wagon roads to the fort. The raid starts when
  it gets there. An unopposed fleet has strength 1.0, which is exactly the raid the game had before fleets.
- **Waves**: on land the player can meet the force (`main._update_host_fleet`). Each of the `WAVES` beaten lowers its
  strength and holds it up; an ordinary force turns back after the last one, a Grand Siege only arrives weaker.
- **Orders**: each wave beaten yields captured orders. After `ORDERS_TO_KNOW`, or once Orlan's chart is found, the
  player knows who the enemy is (`known`): it gets its name, and a fleet's target can be read while it is still at sea.

- **Strongholds**: four forts on the Far Shore feed all this (`core/host_strongholds.py`, `strongholds`). Losing them
  makes raids rarer and sets new fleets out with less than full strength (`Fleet.muster`).
- **Invasion**: the Crown can land an army of its own on the Far Shore (`core/crown_invasion.py`, `invasion`). While its
  beachhead stands, fewer raids sail and strongholds are rebuilt slower.
- **Tide**: all of it moves one front (`core/war_tide.py`, `tide`), which decides when the war can be won, how long the
  peace lasts and who leads the Host next.

Never toasts. Lines go to the Chronicle, rumours and chat like other fort news.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from core.crown_invasion import BEACHHEAD_ID, HARRIED_RATE, Invasion
from core.frontier_outposts_site import OUTPOST_SITE_BY_ID
from core.host_strongholds import Strongholds
from core import war_tide
from core.supply_wagons import LANDING_ID, ROAD_WINDING, stop_pos

PLAN_HOURS: float = 10.0              # the target is settled this long before the raid is due
MIN_LEAD_HOURS: float = 4.0           # with less warning than this no fleet can sail (the raiders are local)
MARCH_UNITS_PER_HOUR: float = 70.0
MARCH_MIN_HOURS: float = 2.0
MARCH_MAX_HOURS: float = 6.0

WAVES: int = 2
WAVE_LOSS: float = 0.25               # strength lost with each wave the player beats
WAVE_DELAY_HOURS: float = 1.0
MIN_STRENGTH: float = 0.25
STRENGTH_ODDS: float = 0.60           # off-screen: defence odds gained per point of strength the raiders have lost
INTERCEPT_STANDING: int = 3           # Crownwatch standing for turning a force back

ORDERS_TO_KNOW: int = 3
ORDERS: tuple[str, ...] = (
    "Captured orders: a tide table for Coral Cove, and a tally of ships. These raiders did not come from the hills.",
    "Captured orders: every fort on the frontier is drawn here, in a hand no mainland clan uses.",
    "Captured orders: a chart of harbours on a shore far to the south, and a name for those who hold it. The Host.",
)

# Open water from the edge of the realm to an anchorage outside the cove, clear of the wrecks and Orlan's boat (tested).
SEA_LANE: tuple[tuple[float, float], ...] = ((28.0, -228.0), (33.0, -180.0), (22.0, -157.0))

WAVE_SPECIES: tuple[tuple[str, ...], ...] = (
    ("pirate", "goblin", "goblin", "orc"),
    ("pirate", "orc", "banner_shaman", "goblin", "orc"),
)


def march_hours(target: str) -> float:
    (ax, az), (bx, bz) = stop_pos(LANDING_ID), stop_pos(target)
    return max(MARCH_MIN_HOURS, min(MARCH_MAX_HOURS, math.hypot(bx - ax, bz - az) * ROAD_WINDING / MARCH_UNITS_PER_HOUR))


def _num(data: dict[str, Any], key: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(data.get(key, default))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v)) if math.isfinite(v) else default


@dataclass
class Fleet:
    """One raiding force. On land it has the fields `core.wagon_routes.wagon_xz` reads."""

    serial: int
    target: str
    sea_total: float
    hours_total: float                   # of the march
    sea_done: float = 0.0
    hours_done: float = 0.0
    hold_h: float = 0.0
    waves_beaten: int = 0
    grand: bool = False                  # the Raider Coalition's Grand Siege
    held: bool = False                   # transient: a wave is fighting the player
    origin: str = LANDING_ID
    ambushed: bool = False
    ambush_at: float = -1.0
    muster: float = 1.0                  # strength it set out with
    beasts: bool = False                 # war-beasts march with it

    @property
    def dest(self) -> str:
        return self.target

    @property
    def at_sea(self) -> bool:
        return self.sea_done < self.sea_total

    @property
    def arrived(self) -> bool:
        return not self.at_sea and self.hours_done >= self.hours_total

    @property
    def progress(self) -> float:
        return max(0.0, min(1.0, self.hours_done / max(0.01, self.hours_total)))

    @property
    def strength(self) -> float:
        return max(MIN_STRENGTH, self.muster - WAVE_LOSS * self.waves_beaten)

    @property
    def hours_left(self) -> int:
        return max(0, math.ceil(self.sea_total - self.sea_done + self.hours_total - self.hours_done + self.hold_h))

    @property
    def can_intercept(self) -> bool:
        """A wave stands ready to be met: on land, not regrouping, and not yet at the fort."""
        return not self.at_sea and not self.arrived and self.hold_h <= 0.0 and self.waves_beaten < WAVES

    def hour_fraction(self, fraction: float) -> float:
        return 0.0 if self.held or self.hold_h > 0.0 else max(0.0, min(1.0, fraction))

    def advance(self) -> bool:
        """One hour passes. True in the hour it comes ashore."""
        if self.held:
            return False
        if self.at_sea:
            self.sea_done = min(self.sea_total, self.sea_done + 1.0)
            return not self.at_sea
        if self.hold_h > 0.0:
            self.hold_h = max(0.0, self.hold_h - 1.0)
        else:
            self.hours_done = min(self.hours_total, self.hours_done + 1.0)
        return False

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"n": self.serial, "t": self.target, "st": round(self.sea_total, 2), "sd": round(self.sea_done, 2),
                               "mt": round(self.hours_total, 2), "md": round(self.hours_done, 2)}
        if self.hold_h > 0.0:
            out["hh"] = round(self.hold_h, 2)
        if self.waves_beaten:
            out["wb"] = self.waves_beaten
        if self.grand:
            out["g"] = True
        if self.muster < 1.0:
            out["mu"] = round(self.muster, 3)
        if self.beasts:
            out["be"] = True
        return out

    @classmethod
    def from_dict(cls, data: Any) -> "Fleet | None":
        if not isinstance(data, dict) or data.get("t") not in OUTPOST_SITE_BY_ID:
            return None
        sea, march = _num(data, "st", PLAN_HOURS, 0.0, 48.0), _num(data, "mt", MARCH_MIN_HOURS, 0.5, 48.0)
        return cls(
            serial=int(_num(data, "n", 1, 0, 1e9)), target=str(data["t"]), sea_total=sea, hours_total=march,
            sea_done=_num(data, "sd", 0.0, 0.0, sea), hours_done=_num(data, "md", 0.0, 0.0, march),
            hold_h=_num(data, "hh", 0.0, 0.0, 24.0), waves_beaten=int(_num(data, "wb", 0, 0, WAVES)), grand=bool(data.get("g", False)),
            muster=_num(data, "mu", 1.0, MIN_STRENGTH, 1.0), beasts=bool(data.get("be", False)),
        )


def fleet_xz(world: Any, f: Fleet, hour_fraction: float = 0.0) -> tuple[float, float, float]:
    """`(x, z, facing_deg)` of the ships while at sea, of the marching force once ashore."""
    frac = f.hour_fraction(hour_fraction)
    if not f.at_sea:
        from core.wagon_routes import wagon_xz

        return wagon_xz(world, f, frac)  # type: ignore[arg-type]
    return lane_xz((f.sea_done + frac) / max(0.01, f.sea_total))


def lane_xz(progress: float) -> tuple[float, float, float]:
    """`(x, z, facing_deg)` at `progress` (0..1) along `SEA_LANE`."""
    left = max(0.0, min(1.0, progress)) * sum(math.dist(p, q) for p, q in zip(SEA_LANE, SEA_LANE[1:]))
    for i, (p, q) in enumerate(zip(SEA_LANE, SEA_LANE[1:])):
        run = math.dist(p, q)
        if left <= run or i == len(SEA_LANE) - 2:
            t = min(1.0, left / run)
            return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, math.degrees(math.atan2(q[0] - p[0], q[1] - p[1]))
        left -= run
    raise AssertionError("SEA_LANE needs two points")


class HostWar:
    def __init__(self) -> None:
        self.fleet: Fleet | None = None
        self.push_planned: bool = False      # the next flashpoint is an explorer push, so nothing sails
        self.sent: int = 0
        self.beaten: int = 0                 # raids that came by sea and were thrown back at the walls
        self.turned: int = 0                 # forces that never reached their fort
        self.orders: int = 0
        self.charted: bool = False           # the player has found Orlan's southern chart
        self.strongholds: Strongholds = Strongholds()
        self.invasion: Invasion = Invasion()
        self.tide: war_tide.WarTide = war_tide.WarTide()
        self._wire()

    def _wire(self) -> None:
        """Let the strongholds feel the tide, and the tide feel what happens to them."""
        def notify(what: str, sid: str) -> None:
            self.tide.move({"sabotaged": war_tide.SABOTAGED, "set_back": war_tide.SET_BACK, "rebuilt": war_tide.REBUILT}.get(
                what, war_tide.RAZED_SEAT if sid == "hs_seat" else war_tide.RAZED))

        self.strongholds.notify = notify
        self.strongholds.idle, self.strongholds.boost = self.tide.peace, self.tide.rank

    @property
    def stirred(self) -> bool:
        """The player has carried the war to the Far Shore. Until then its tide leaves the mainland alone."""
        return bool(self.invasion.landings or self.tide.fallen or any(st.times_razed for st in self.strongholds.states.values()))

    def scatter(self) -> None:
        """The warlord is dead (`Invasion.settle`)."""
        self.tide.win()
        self.strongholds.scatter()

    def step_tide(self, fo: Any) -> list[str]:
        """One hour of the war's tide. Returns Chronicle lines."""
        if self.tide.step_hour(fo._seed, known=self.known):
            self.strongholds.rise()
            self.strongholds.boost = self.tide.rank
            self.invasion.war_resumes(fo)
        news, self.tide.news = self.tide.news, []
        return news

    @property
    def known(self) -> bool:
        return self.charted or self.orders >= ORDERS_TO_KNOW

    @property
    def name(self) -> str:
        return "the Host" if self.known else "the black ships"

    def visual_snapshot(self) -> dict[str, tuple[str, str, int]]:
        """What stands on the Far Shore: the strongholds, and the Crown's beachhead once there is one."""
        out = self.strongholds.visual_snapshot()
        beachhead = self.invasion.visual()
        if beachhead is not None:
            out[BEACHHEAD_ID] = beachhead
        if self.tide.fallen:
            out[war_tide.CAIRN_ID] = ("none", "", min(war_tide.CAIRN_BANNERS, len(self.tide.fallen)))
        return out

    def target_known(self, *, rangers: bool = False) -> bool:
        """Whether the player can tell where the fleet is bound."""
        return self.fleet is not None and (not self.fleet.at_sea or self.known or rangers)

    def launch(self, target: str, lead_hours: float, *, grand: bool = False) -> str:
        """A fleet sails for `target`, due in about `lead_hours`. Returns the Chronicle line."""
        march = march_hours(target)
        muster = self.strongholds.muster(grand=grand) - (self.tide.raid_ease() if self.stirred else 0.0)
        self.sent += 1
        self.fleet = Fleet(self.sent, target, max(1.0, lead_hours - march), march, grand=grand,
                           muster=muster, beasts=self.strongholds.beasts)
        ships = "A great fleet under black sails stands" if grand else "Black sails stand"
        if self.known:
            return f"{ships} in from the south. The Host is bound for {OUTPOST_SITE_BY_ID[target].name}."
        return f"{ships} off Coral Cove. Nobody knows the ships, or where they are bound."

    def landed_line(self) -> str:
        assert self.fleet is not None
        who = "The Host has" if self.known else "Raiders from the black ships have"
        return f"{who} come ashore near Coral Cove and {'is' if self.known else 'are'} marching on {OUTPOST_SITE_BY_ID[self.fleet.target].name}."

    def beat_wave(self) -> tuple[list[str], bool]:
        """The player beat the wave in front of them. Returns `(lines, turned back)`."""
        f = self.fleet
        if f is None or f.at_sea or f.waves_beaten >= WAVES:
            return [], False
        f.waves_beaten += 1
        f.held, f.hold_h = False, WAVE_DELAY_HOURS
        name = OUTPOST_SITE_BY_ID[f.target].name
        turned = f.waves_beaten >= WAVES and not f.grand
        if turned:
            lines = [f"You turned back the force marching on {name}. Its ships put out to sea without it."]
            self.turned += 1
            self.tide.move(war_tide.FORCE_TURNED)
            self.fleet = None
        elif f.waves_beaten >= WAVES:
            lines = [f"You bled the great army marching on {name}. It will reach the walls badly weakened."]
        else:
            lines = [f"You broke the vanguard of the force marching on {name}. The main body is close behind."]
        if self.orders < ORDERS_TO_KNOW:
            lines.append(ORDERS[self.orders])
            self.orders += 1
        return lines, turned

    def rumor(self) -> str:
        f = self.fleet
        if f is None:
            return ""
        if f.at_sea:
            return "fishermen at Coral Cove are pulling up their nets because of black sails to the south"
        return f"folk from Coral Cove are on the road with all they can carry, and raiders are marching on {OUTPOST_SITE_BY_ID[f.target].name}"

    def status_rows(self, *, rangers: bool = False) -> list[tuple[str, str]]:
        """`(headline, detail)` for the castle's Defence tab."""
        f = self.fleet
        who = "the Host" if self.known else "unknown raiders"
        tally = f"Fleets sighted: {self.sent}. Beaten at the walls: {self.beaten}. Turned back on the road: {self.turned}."
        if f is None:
            return [("No sails on the southern horizon", tally)] if self.sent else []
        size = "great fleet" if f.grand else "fleet"
        if f.at_sea:
            where = f"bound for {OUTPOST_SITE_BY_ID[f.target].name}" if self.target_known(rangers=rangers) else "bound for no one knows where"
            return [(f"A {size} of {who} is at sea, {where}", f"About {f.hours_left}h from its target. Meet it once it lands by Coral Cove.")]
        state = "Both waves are broken." if f.waves_beaten >= WAVES else "Its vanguard is broken." if f.waves_beaten else "Meet it on the road to weaken it."
        return [(f"Raiders are marching on {OUTPOST_SITE_BY_ID[f.target].name}", f"About {f.hours_left}h away. {state}")]

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {k: v for k, v in (("s", self.sent), ("b", self.beaten), ("tb", self.turned), ("o", self.orders)) if v}
        if self.push_planned:
            out["p"] = True
        if self.charted:
            out["c"] = True
        if self.fleet is not None:
            out["f"] = self.fleet.to_dict()
        if held := self.strongholds.to_dict():
            out["sh"] = held
        if crown := self.invasion.to_dict():
            out["iv"] = crown
        if tide := self.tide.to_dict():
            out["td"] = tide
        return out

    @classmethod
    def from_dict(cls, data: Any) -> "HostWar":
        h = cls()
        if not isinstance(data, dict):
            return h
        h.sent, h.beaten, h.turned = (int(_num(data, k, 0, 0, 1e9)) for k in ("s", "b", "tb"))
        h.orders = int(_num(data, "o", 0, 0, ORDERS_TO_KNOW))
        h.push_planned, h.charted = bool(data.get("p", False)), bool(data.get("c", False))
        h.fleet = Fleet.from_dict(data.get("f"))
        h.strongholds = Strongholds.from_dict(data.get("sh"))
        h.invasion = Invasion.from_dict(data.get("iv"))
        h.tide = war_tide.WarTide.from_dict(data.get("td"))
        h._wire()
        h.strongholds.pace = HARRIED_RATE if h.invasion.held else 1.0
        return h
