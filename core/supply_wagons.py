"""Supply wagons: chartered forts send spare goods to each other, to Crownwatch Castle, or sell them at its market.

A fort with a supply line (`FortHolding.line`) sets aside the crew's share that is not going into works. Every
`WAGON_LOAD` goods fill a wagon, which takes a few in-game hours to arrive. Goods sent to another fort go into its
building site first and its stores second; goods sent to the castle build its wings (`core/crown_seat.py`); goods sent to market pay into the sending fort's treasury.

Raiders may stop a wagon on the road (`ambush_risk`: the realm frontline, raider strongholds beside the road and their
Hound Kennels raise it; Road Outriders at either end and the Royal Road lower it). A stopped wagon waits
`AMBUSH_HOURS` for the player to drive the raiders off (`main._update_supply_wagons`). Left alone, its escort may still
fight through (`rescue_odds`); otherwise the load is lost.

Pure logic owned by `FrontierOutpostsSim.wagons`, saved under `"frontier_outposts"` -> `"wag"`. Rolls use `zlib.crc32`.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any

from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, OUTPOST_SITES, OutpostSiteSpec

MARKET_ID: str = "market"
MARKET_NAME: str = "Crownwatch market"
MARKET_POS: tuple[float, float] = (128.0, 168.0)      # the open ground on the village's south side
CASTLE_ID: str = "castle"
CASTLE_NAME: str = "Crownwatch Castle"
CASTLE_POS: tuple[float, float] = (145.5, 200.0)      # at the foot of the causeway
LANDING_ID: str = "landing"                           # the beach by Coral Cove where the Host lands (never a wagon stop)
LANDING_POS: tuple[float, float] = (24.0, -125.0)
TOWN_STOPS: dict[str, tuple[str, tuple[float, float]]] = {
    MARKET_ID: (MARKET_NAME, MARKET_POS), CASTLE_ID: (CASTLE_NAME, CASTLE_POS),
}
MARKET_COPPER_PER_GOOD: float = 7.0                   # times the good's live market index

WAGON_LOAD: int = 8
WAGON_UNITS_PER_HOUR: float = 60.0
ROAD_WINDING: float = 1.25              # roads are longer than the straight line
AMBUSH_HOURS: float = 3.0
AMBUSH_BASE: float = 0.14
AMBUSH_MIN: float = 0.02
AMBUSH_MAX: float = 0.45
STRONGHOLD_RISK: float = 0.35           # added per T3+ raider stronghold next to either end
OUTRIDER_RISK_STEP: float = 0.20        # each Road Outrider at either end removes this share...
OUTRIDER_RISK_FLOOR: float = 0.30       # ...down to this
RESCUE_BASE: float = 0.15
RESCUE_PER_OUTRIDER: float = 0.20
RESCUE_MAX: float = 0.75
MAX_WAGONS: int = 12


def _roll(text: str) -> float:
    return (zlib.crc32(text.encode("utf-8")) % 10000) / 10000.0


def stop_pos(stop_id: str) -> tuple[float, float]:
    """World `(x, z)` where wagons load or unload."""
    if stop_id in TOWN_STOPS:
        return TOWN_STOPS[stop_id][1]
    if stop_id == LANDING_ID:
        return LANDING_POS
    site = OUTPOST_SITE_BY_ID[stop_id]
    return site.x, site.z


def stop_name(stop_id: str) -> str:
    if stop_id in TOWN_STOPS:
        return TOWN_STOPS[stop_id][0]
    site = OUTPOST_SITE_BY_ID.get(stop_id)
    return site.name if site is not None else ""


def can_link(origin: str, dest: str) -> bool:
    """A line runs from a fort to the market, the castle or another fort."""
    return origin in OUTPOST_SITE_BY_ID and origin != dest and (dest in TOWN_STOPS or dest in OUTPOST_SITE_BY_ID)


def trip_hours(origin: str, dest: str) -> float:
    (ax, az), (bx, bz) = stop_pos(origin), stop_pos(dest)
    return max(1.0, math.hypot(bx - ax, bz - az) * ROAD_WINDING / WAGON_UNITS_PER_HOUR)


def ambush_risk(frontline_mult: float, strongholds: int, outriders: int, *, kennels: float = 1.0,
                road_mult: float = 1.0) -> float:
    """Chance that one trip is stopped by raiders."""
    risk = AMBUSH_BASE * frontline_mult * (1.0 + STRONGHOLD_RISK * max(0, strongholds)) * kennels * road_mult
    risk *= max(OUTRIDER_RISK_FLOOR, 1.0 - OUTRIDER_RISK_STEP * max(0, outriders))
    return max(AMBUSH_MIN, min(AMBUSH_MAX, risk))


def rescue_odds(outriders: int) -> float:
    return min(RESCUE_MAX, RESCUE_BASE + RESCUE_PER_OUTRIDER * max(0, outriders))


@dataclass
class SupplyWagon:
    serial: int
    origin: str
    dest: str
    goods: dict[str, float]
    hours_total: float
    hours_done: float = 0.0
    ambush_at: float = -1.0         # trip hour at which raiders strike (-1: a quiet road)
    ambush_left: float = 0.0        # > 0: stopped by raiders, hours until it is decided without the player
    escort: int = 0                 # Road Outriders riding along

    @property
    def progress(self) -> float:
        return max(0.0, min(1.0, self.hours_done / max(0.01, self.hours_total)))

    @property
    def ambushed(self) -> bool:
        return self.ambush_left > 0.0

    @property
    def cargo(self) -> float:
        return sum(self.goods.values())

    @property
    def x_z(self) -> tuple[float, float]:
        """Rough world position along the straight line (the 3D wagon follows a real route, `core/wagon_routes.py`)."""
        (ax, az), (bx, bz) = stop_pos(self.origin), stop_pos(self.dest)
        return ax + (bx - ax) * self.progress, az + (bz - az) * self.progress

    def to_dict(self) -> dict[str, Any]:
        return {"n": self.serial, "o": self.origin, "d": self.dest, "g": {k: round(v, 3) for k, v in self.goods.items()},
                "t": round(self.hours_total, 2), "h": round(self.hours_done, 2), "a": round(self.ambush_at, 2),
                "l": round(self.ambush_left, 2), "e": int(self.escort)}

    @classmethod
    def from_dict(cls, data: Any) -> "SupplyWagon | None":
        try:
            origin, dest = str(data["o"]), str(data["d"])
            if not can_link(origin, dest):
                return None
            goods = {g: min(float(WAGON_LOAD), float(data["g"][g])) for g in ("wood", "ore", "herbs")
                     if float(data["g"].get(g, 0.0)) > 0.0}
            total = max(1.0, min(48.0, float(data["t"])))
            return cls(int(data["n"]), origin, dest, goods, total, max(0.0, min(total, float(data["h"]))),
                       float(data["a"]), max(0.0, min(AMBUSH_HOURS, float(data["l"]))), max(0, int(data["e"])))
        except (AttributeError, KeyError, TypeError, ValueError):
            return None


@dataclass
class SupplyWagons:
    """Every wagon on the road."""

    wagons: list[SupplyWagon] = field(default_factory=list)
    serial: int = 0

    def get(self, serial: int) -> SupplyWagon | None:
        return next((w for w in self.wagons if w.serial == serial), None)

    def dispatch(self, origin: str, dest: str, goods: dict[str, float], *, risk: float, escort: int,
                 seed: int) -> SupplyWagon | None:
        if len(self.wagons) >= MAX_WAGONS or not can_link(origin, dest):
            return None
        self.serial += 1
        key = f"wagon|{seed}|{origin}|{dest}|{self.serial}"
        hours = trip_hours(origin, dest)
        ambush = hours * (0.35 + 0.30 * _roll(key + "|where")) if _roll(key) < risk else -1.0
        w = SupplyWagon(self.serial, origin, dest, dict(goods), hours, ambush_at=ambush, escort=max(0, int(escort)))
        self.wagons.append(w)
        return w

    def step_hour(self, seed: int, held: frozenset[int] | set[int] = frozenset()) -> list[tuple[str, SupplyWagon]]:
        """One hour on the road. Returns `[(what, wagon), ...]`: `"ambush"`, `"saved"`, `"lost"` or `"arrived"`.
        Serials in `held` are being fought over in front of the player and wait for that fight."""
        out: list[tuple[str, SupplyWagon]] = []
        for w in list(self.wagons):
            if w.ambushed:
                if w.serial in held:
                    continue
                w.ambush_left = max(0.0, w.ambush_left - 1.0)
                if w.ambush_left > 0.0:
                    continue
                if _roll(f"wagon_rescue|{seed}|{w.serial}") < rescue_odds(w.escort):
                    out.append(("saved", w))
                else:
                    self.wagons.remove(w)
                    out.append(("lost", w))
                continue
            nxt = w.hours_done + 1.0
            if 0.0 <= w.ambush_at <= nxt:
                w.hours_done, w.ambush_at, w.ambush_left = w.ambush_at, -1.0, AMBUSH_HOURS
                out.append(("ambush", w))
                continue
            w.hours_done = min(w.hours_total, nxt)
            if w.hours_done >= w.hours_total:
                self.wagons.remove(w)
                out.append(("arrived", w))
        return out

    def rescue(self, serial: int) -> SupplyWagon | None:
        """The player drove the raiders off: the wagon rolls on."""
        w = self.get(serial)
        if w is None or not w.ambushed:
            return None
        w.ambush_left = 0.0
        return w

    def to_dict(self) -> dict[str, Any]:
        return {"n": int(self.serial), "w": [w.to_dict() for w in self.wagons]}

    def load_dict(self, data: Any) -> None:
        self.wagons, self.serial = [], 0
        if not isinstance(data, dict):
            return
        raw = data.get("w")
        for item in raw if isinstance(raw, list) else ():
            w = SupplyWagon.from_dict(item)
            if w is not None and self.get(w.serial) is None and len(self.wagons) < MAX_WAGONS:
                self.wagons.append(w)
        try:
            self.serial = max(0, int(data.get("n", 0)))
        except (TypeError, ValueError):
            self.serial = 0
        self.serial = max([self.serial, *(w.serial for w in self.wagons)])


def nearest_landmark(x: float, z: float) -> OutpostSiteSpec:
    """The fort closest to `(x, z)`, to tell the player where a wagon was stopped."""
    return min(OUTPOST_SITES, key=lambda s: (s.x - x) ** 2 + (s.z - z) ** 2)
