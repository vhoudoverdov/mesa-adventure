"""Crownwatch Castle as the seat of the frontier: what the six forts build there, who keeps it, and who comes to burn it.

- **Wings** (`WING_SPECS`): each is raised from goods that reach the castle and is kept by the people of one fort. Two
  states matter: *built* lasts, *working* needs that fort in friendly hands and its envoy at court. Goods come on supply
  wagons (`core.supply_wagons.CASTLE_ID`) and as a trickle from friendly forts nobody has chartered.
- **Court**: once a week two envoys ask the throne for different things. One is backed; the other fort bears a grudge
  (`favor`). At `FAVOR_LEAVES` its envoy goes home and its wing stands empty until the fort is backed again.
- **March**: while raiders hold `MENACE_FORTS`+ forts, `menace` grows. At `MENACE_HOURS` a warhost leaves the strongest
  stronghold for the castle. Friendly forts near its road wear it down and the player can beat its vanguard.
- **Siege**: at the gates it waits `SIEGE_HOURS`, then attacks. The battle is a War Table battle (`castle_battle`): the
  player may command it, otherwise the captains play the very same battle. A defeat burns wings; nothing else is lost.

Pure logic (no Ursina) owned by `FrontierOutpostsSim.crown`, stepped once an in-game hour and saved under
`"frontier_outposts"` -> `"crown"`. Rolls use `zlib.crc32`. News goes through `FortHoldings.report` (Chronicle and chat);
only the warhost reaching the gates is toasted (owner event `"siege"`).
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any

from core.fort_garrison import FULL_STRENGTH, LIVE_PRIORITY, MAX_VET_WINS, TROOP_BY_ID, barracks_capacity, rich_good
from core.fort_works import BARTER_RATE
from core.frontier_outposts_site import FRIENDLY_OUTPOST_STAGES, OUTPOST_ADJACENCY, OUTPOST_SITE_BY_ID, OUTPOST_SITES
from core.supply_wagons import CASTLE_ID, CASTLE_NAME, CASTLE_POS, MARKET_COPPER_PER_GOOD, ROAD_WINDING
from core.war_tide import CASTLE_BURNED, CASTLE_HELD

GOOD_IDS: tuple[str, ...] = ("wood", "ore", "herbs")

# --- Building ---
TRICKLE_PER_TIER: float = 0.012          # goods an hour from a friendly fort nobody has chartered
GRUDGE_TRICKLE: float = 0.5
FAVOR_TRICKLE: float = 1.5
STORE_CAP: float = 40.0
STEWARD_WAIT_HOURS: float = 12.0         # an empty building site is left this long before the steward picks something
REPAIR_SHARE: float = 0.5                # of the first cost
MASON_REPAIR_SHARE: float = 0.3          # ...while the masons work
MAX_WALLS: int = 3

# --- Court ---
PETITION_PERIOD_HOURS: float = 168.0
PETITION_HOURS: float = 72.0             # then the King decides alone
FAVOR_MIN, FAVOR_MAX = -3, 3
FAVOR_LEAVES: int = -2
REFUSED_CONTROL: float = -12.0

# --- Wings ---
STALL_MARKUP: float = 3.0                # times what the market pays for the same goods
INFIRMARY_BEDS: int = 2
INFIRMARY_HOURS: float = 48.0
INFIRMARY_MAX_STRENGTH: int = 6          # only badly hurt regiments are admitted
GUEST_CAP: int = 6
RANGER_RAID_MULT: float = 0.93           # the castle's own battle: the rangers saw them coming

# --- March and siege ---
MENACE_FORTS: int = 3                    # half the frontier: left alone, the two sides settle around three forts each
MENACE_HOURS: float = 240.0
MENACE_DECAY: float = 0.75
MARCH_UNITS_PER_HOUR: float = 12.0
MARCH_COOLDOWN_HOURS: float = 240.0
HARRY_RANGE: float = 75.0
HARRY_PER_TIER: float = 0.03
HARRY_DELAY_HOURS: float = 2.0
VANGUARD_LOSS: float = 0.20
ORIGIN_LOSS: float = 0.20
MIN_WARHOST: float = 0.45
SIEGE_HOURS: float = 8.0
SIEGE_POINTS: float = 38.0               # raider army points at full strength
RELIEF_PER_FORT: int = 2
RELIEF_CAP: int = 4
WINGS_BURNED: int = 2
STALL_SHUT_HOURS: float = 96.0
SHUT_MERCHANTS: tuple[str, ...] = ("castle_jeweler_ysolde", "castle_quartermaster_hale", "castle_armorer_brannoc")
SIEGE_BOUNTY: tuple[int, int, int] = (900, 500, 10)     # copper, XP, standing


@dataclass(frozen=True)
class WingSpec:
    """One wing of the castle. `cost` is `((good, amount), ...)`."""

    wing_id: str
    name: str
    site_id: str
    room: str
    cost: tuple[tuple[str, int], ...]
    blurb: str
    needs: str = ""                      # another wing that must stand first


WING_SPECS: tuple[WingSpec, ...] = (
    WingSpec("campaign", "Campaign Table", "badlands_pass", "Barracks", (("wood", 8), ("ore", 6)),
             "Captured maps show what every raider stronghold is building"),
    WingSpec("rangers", "Rangers' Post", "fen_causeway", "Barracks", (("wood", 10), ("herbs", 4)),
             "Rangers name the fort most likely to be raided next"),
    WingSpec("feast", "Feast Table", "taiga_ridge", "Great Hall", (("wood", 10), ("herbs", 6)),
             "An explorer who held a fort rides with your next assault"),
    WingSpec("masons", "Masons' Yard", "dwarven_approach", "Undercroft", (("wood", 6), ("ore", 12)),
             "Raises the outer walls and makes repairs cheaper"),
    WingSpec("stall", "Saltwind Stall", "cove_waypost", "Undercroft Market", (("wood", 10), ("ore", 4)),
             "Sells the last wagon's load to your forts"),
    WingSpec("infirmary", "Royal Infirmary", "hollow_glade", "Great Hall", (("wood", 6), ("herbs", 12)),
             f"{INFIRMARY_BEDS} beds that heal badly hurt regiments"),
    WingSpec("garden", "Royal Garden", "hollow_glade", "behind the keep", (("wood", 4), ("ore", 4), ("herbs", 16)),
             "Opens the garden and its herb beds to you", needs="infirmary"),
)
WING_BY_ID: dict[str, WingSpec] = {w.wing_id: w for w in WING_SPECS}
WALLS: str = "walls"
WALL_NAMES: tuple[str, ...] = ("Old Curtain Wall", "Raised Parapets", "Outer Bastions", "Outer Curtain Wall")
WALL_COSTS: tuple[tuple[tuple[str, int], ...], ...] = (
    (("wood", 8), ("ore", 20)), (("wood", 12), ("ore", 30)), (("wood", 16), ("ore", 40)),
)

# What an envoy may ask for: ask_id -> (request, what it does).
ASKS: dict[str, tuple[str, str]] = {
    "masons": ("masons and timber", "two days of building work"),
    "guards": ("a company of the Royal Guard", "firmer control, repaired walls, less raid pressure"),
    "stores": ("a share of the winter stores", "goods, or supplies where you hold no charter"),
    "scouts": ("the King's scouts", "a neighbouring stronghold is sabotaged"),
}


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _roll(text: str) -> float:
    return (_crc(text) % 10000) / 10000.0


def _num(data: dict[str, Any], key: str, default: float = 0.0, lo: float = 0.0, hi: float = 1e6) -> float:
    """A finite saved number clamped to `lo..hi`, or `default`."""
    try:
        v = float(data.get(key, default))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v)) if math.isfinite(v) else default


def _goods(raw: Any) -> dict[str, float]:
    return {g: _num(raw, g, hi=1000.0) for g in GOOD_IDS if _num(raw, g) > 0.0} if isinstance(raw, dict) else {}


def site_name(site_id: str) -> str:
    site = OUTPOST_SITE_BY_ID.get(site_id)
    return site.name if site is not None else site_id


@dataclass
class Petition:
    """Two envoys before the throne."""

    serial: int
    sites: tuple[str, str]
    asks: tuple[str, str]
    hours_left: float = PETITION_HOURS

    def ask_of(self, site_id: str) -> str:
        return self.asks[self.sites.index(site_id)]


@dataclass
class Relief:
    """A regiment away from its fort: marching to the castle's aid, or in an infirmary bed."""

    site_id: str
    unit_id: str
    strength: int
    wins: int = 0
    hours_left: float = 0.0

    def to_list(self) -> list[Any]:
        return [self.site_id, self.unit_id, int(self.strength), int(self.wins), round(self.hours_left, 2)]

    @classmethod
    def from_list(cls, raw: Any) -> "Relief | None":
        try:
            sid, unit, s, w, h = raw
            if sid not in OUTPOST_SITE_BY_ID or unit not in TROOP_BY_ID:
                return None
            return cls(str(sid), str(unit), max(1, min(FULL_STRENGTH, int(s))), max(0, min(MAX_VET_WINS, int(w))),
                       max(0.0, min(INFIRMARY_HOURS, float(h))))
        except (TypeError, ValueError):
            return None


@dataclass
class March:
    """The warhost. It has the fields `core.wagon_routes.wagon_xz` reads, so it follows the same roads as a wagon."""

    serial: int
    origin: str
    hours_total: float
    strength: float = 1.0
    hours_done: float = 0.0
    hold_h: float = 0.0                  # hours it is delayed by a fort's sortie
    passes: list[tuple[float, str]] = field(default_factory=list)     # (progress, fort) still ahead
    vanguard_beaten: bool = False
    origin_lost: bool = False
    siege_left: float = 0.0              # > 0: at the gates
    battle: Any | None = None            # `WarTableBattle` once the player has taken command
    live: bool = False                   # transient: the player is at the table (or deciding)
    held: bool = False                   # transient: its vanguard is fighting the player
    dest: str = CASTLE_ID
    ambushed: bool = False
    ambush_at: float = -1.0

    @property
    def progress(self) -> float:
        return max(0.0, min(1.0, self.hours_done / max(0.01, self.hours_total)))

    @property
    def at_gates(self) -> bool:
        return self.siege_left > 0.0

    @property
    def hours_to_gates(self) -> int:
        return max(0, math.ceil(self.hours_total - self.hours_done + self.hold_h))

    def hour_fraction(self, fraction: float) -> float:
        """How much of the running hour it has marched (none of it while it is held up)."""
        return 0.0 if self.hold_h > 0.0 or self.held or self.at_gates else fraction

    def weaken(self, amount: float) -> None:
        self.strength = max(MIN_WARHOST, self.strength - amount)


def harriers(origin: str) -> list[tuple[float, str]]:
    """Forts close enough to the warhost's road to sally out, as `(march progress, site_id)`, nearest to its camp first."""
    a, (bx, bz) = OUTPOST_SITE_BY_ID[origin], CASTLE_POS
    dx, dz = bx - a.x, bz - a.z
    out: list[tuple[float, str]] = []
    for s in OUTPOST_SITES:
        if s.site_id == origin:
            continue
        t = ((s.x - a.x) * dx + (s.z - a.z) * dz) / max(1.0, dx * dx + dz * dz)
        near = 0.1 < t < 0.95 and math.hypot(a.x + dx * t - s.x, a.z + dz * t - s.z) <= HARRY_RANGE
        if near or s.site_id in OUTPOST_ADJACENCY.get(origin, ()):
            out.append((max(0.15, min(0.9, t)), s.site_id))
    return sorted(out)


class CrownSeat:
    """State of the castle. Every method that looks at the forts takes the owning `FrontierOutpostsSim` as `fo`."""

    def __init__(self, seed: int = 0) -> None:
        self._seed = int(seed)
        self.built: set[str] = set()
        self.burned: set[str] = set()
        self.walls: int = 0
        self.project: str = ""
        self.sites: dict[str, dict[str, float]] = {}     # wing (or "walls") -> goods on its building site
        self.stores: dict[str, float] = {}
        self.idle_h: float = 0.0
        self.favor: dict[str, int] = {}
        self.petition: Petition | None = None
        self.petition_n: int = 0
        self.petition_wait_h: float = PETITION_PERIOD_HOURS * 0.5
        self.stall: dict[str, float] = {}
        self.beds: list[Relief] = []
        self.guests: list[str] = []
        self.menace: float = 0.0
        self.cooldown_h: float = 0.0
        self.march: March | None = None
        self.march_n: int = 0
        self.relief: list[Relief] = []
        self.sieges_won: int = 0
        self.shut_h: float = 0.0
        self.shut_merchant: str = ""
        self.log: list[str] = []

    # --- queries --------------------------------------------------------------------------------------------
    @staticmethod
    def friendly(fo: Any, site_id: str) -> bool:
        return fo.states[site_id].stage in FRIENDLY_OUTPOST_STAGES

    def envoy_present(self, fo: Any, site_id: str) -> bool:
        return self.friendly(fo, site_id) and self.favor.get(site_id, 0) > FAVOR_LEAVES

    def standing(self, wing_id: str) -> bool:
        return wing_id in self.built and wing_id not in self.burned

    def working(self, fo: Any, wing_id: str) -> bool:
        """True while the wing stands and its fort's people keep it."""
        return self.standing(wing_id) and self.envoy_present(fo, WING_BY_ID[wing_id].site_id)

    def state_of(self, fo: Any, wing_id: str) -> str:
        """`"none"`, `"site"`, `"burned"`, `"dark"` or `"working"`."""
        if wing_id in self.burned:
            return "burned"
        if wing_id in self.built:
            return "working" if self.working(fo, wing_id) else "dark"
        return "site" if self.project == wing_id else "none"

    def visual_key(self, fo: Any) -> tuple[Any, ...]:
        """Everything the 3D castle shows: `(wing states, wall level, walls under way, banners, beacon, shut merchant,
        warhost at the gates)`."""
        return (
            tuple((w.wing_id, self.state_of(fo, w.wing_id)) for w in WING_SPECS),
            self.walls,
            self.project == WALLS,
            tuple((s.site_id, fo.states[s.site_id].sponsor_guild, self.envoy_present(fo, s.site_id))
                  for s in OUTPOST_SITES if self.friendly(fo, s.site_id)),
            self.beacon_lit(fo),
            self.shut_merchant if self.shut_h > 0.0 else "",
            self.march is not None and self.march.at_gates,
        )

    def beacon_lit(self, fo: Any) -> bool:
        """The castle beacon burns while any fort is raided or a warhost is on the road."""
        return self.march is not None or any(
            st.skirmish is not None and st.skirmish.kind == "raid_assault" for st in fo.states.values())

    def raid_points_mult(self, fo: Any) -> float:
        return RANGER_RAID_MULT if self.working(fo, "rangers") else 1.0

    def note(self, line: str) -> None:
        self.log.append(line)
        del self.log[:-8]

    def _report(self, fo: Any, line: str) -> None:
        self.note(line)
        fo.holdings.report("castle", "", line)

    # --- building ------------------------------------------------------------------------------------------
    def project_name(self, pid: str) -> str:
        if pid == WALLS:
            return WALL_NAMES[min(MAX_WALLS, self.walls + 1)]
        return WING_BY_ID[pid].name if pid in WING_BY_ID else ""

    def cost_of(self, fo: Any, pid: str) -> dict[str, float]:
        if pid == WALLS:
            return dict(WALL_COSTS[self.walls]) if self.walls < MAX_WALLS else {}
        share = 1.0
        if pid in self.burned:
            share = MASON_REPAIR_SHARE if self.working(fo, "masons") else REPAIR_SHARE
        return {g: n * share for g, n in WING_BY_ID[pid].cost}

    def missing(self, fo: Any, pid: str) -> dict[str, float]:
        have = self.sites.get(pid, {})
        left = {g: n - have.get(g, 0.0) for g, n in self.cost_of(fo, pid).items()}
        return {g: n for g, n in left.items() if n > 1e-6}

    def progress_of(self, fo: Any, pid: str) -> float:
        total = sum(self.cost_of(fo, pid).values())
        return 1.0 - sum(self.missing(fo, pid).values()) / total if total > 0.0 else 0.0

    def can_build(self, fo: Any, pid: str) -> tuple[bool, str]:
        if self.march is not None and self.march.at_gates:
            return False, "Nobody builds while raiders stand at the gates."
        if pid == WALLS:
            if self.walls >= MAX_WALLS:
                return False, "The walls are as strong as they can be made."
            return (True, "") if self.working(fo, "masons") else (False, "Needs the Masons' Yard at work.")
        spec = WING_BY_ID.get(pid)
        if spec is None:
            return False, "There is no such wing."
        if self.standing(pid):
            return False, f"The {spec.name} already stands."
        if spec.needs and not self.standing(spec.needs):
            return False, f"Needs the {WING_BY_ID[spec.needs].name} first."
        if not self.envoy_present(fo, spec.site_id):
            return False, f"Needs {site_name(spec.site_id)} in friendly hands, with its envoy at court."
        return True, ""

    def set_project(self, fo: Any, pid: str) -> tuple[bool, str]:
        ok, why = self.can_build(fo, pid)
        if not ok:
            return False, why
        self.project, self.idle_h = pid, 0.0
        for good, amount in list(self.stores.items()):
            self.stores.pop(good)
            self.receive(fo, {good: amount}, tell=False)
        return True, f"The castle now builds: {WING_BY_ID[pid].name if pid in WING_BY_ID else 'its walls'}."

    def _steward_pick(self, fo: Any) -> str:
        """What the steward builds when nobody decides: repairs, then the cheapest wing, then the walls."""
        open_ = [w.wing_id for w in WING_SPECS if self.can_build(fo, w.wing_id)[0]]
        if open_:
            return min(open_, key=lambda w: (w not in self.burned, sum(self.missing(fo, w).values())))
        return WALLS if self.can_build(fo, WALLS)[0] else ""

    def receive(self, fo: Any, goods: dict[str, float], *, tell: bool = True) -> None:
        """Goods reach the castle: the building site first (bartering what it cannot use), then the stores."""
        for good, amount in goods.items():
            if self.project:
                for g, rate in [(good, 1.0)] + [(g, BARTER_RATE) for g in GOOD_IDS if g != good]:
                    used = min(amount, self.missing(fo, self.project).get(g, 0.0) / rate)
                    if used > 0.0:
                        site = self.sites.setdefault(self.project, {})
                        site[g] = site.get(g, 0.0) + used * rate
                        amount -= used
            room = STORE_CAP - sum(self.stores.values())
            if min(amount, room) > 1e-9:
                self.stores[good] = self.stores.get(good, 0.0) + min(amount, room)
        if self.project and not self.missing(fo, self.project):
            self._finish(fo)
        if tell:
            self.note(f"A wagon brought {sum(goods.values()):g} goods.")

    def _finish(self, fo: Any) -> None:
        pid, self.project = self.project, ""
        self.sites.pop(pid, None)
        self.idle_h = 0.0
        if pid == WALLS:
            self.walls += 1
            self._report(fo, f"Masons of {site_name('dwarven_approach')} have finished the {WALL_NAMES[self.walls]} at {CASTLE_NAME}.")
            return
        spec = WING_BY_ID[pid]
        again = pid in self.burned
        self.burned.discard(pid)
        self.built.add(pid)
        self._report(fo, f"The {spec.name} at {CASTLE_NAME} {'has been rebuilt' if again else 'is finished'}, "
                         f"kept by people from {site_name(spec.site_id)}.")

    # --- court --------------------------------------------------------------------------------------------
    def _asks_for(self, fo: Any, site_id: str) -> list[str]:
        out = ["masons", "guards", "stores"]
        if any(fo.states[a].stage == "raider_camp" for a in OUTPOST_ADJACENCY.get(site_id, ())):
            out.append("scouts")
        return out

    def _open_petition(self, fo: Any) -> None:
        here = [s.site_id for s in OUTPOST_SITES if self.friendly(fo, s.site_id)]
        if len(here) < 2:
            return
        self.petition_n += 1
        key = f"petition|{self._seed}|{self.petition_n}"
        here.sort(key=lambda s: (self.favor.get(s, 0), _crc(f"{key}|{s}")))     # the aggrieved are heard first
        a, b = here[0], here[1]
        pool_a = self._asks_for(fo, a)
        ask_a = pool_a[_crc(f"{key}|a") % len(pool_a)]
        pool_b = [x for x in self._asks_for(fo, b) if x != ask_a]
        ask_b = pool_b[_crc(f"{key}|b") % len(pool_b)]
        self.petition = Petition(self.petition_n, (a, b), (ask_a, ask_b))
        self._report(fo, f"Envoys at court: {site_name(a)} asks for {ASKS[ask_a][0]}, {site_name(b)} for {ASKS[ask_b][0]}. "
                         f"The throne can grant only one.")

    def grant(self, fo: Any, site_id: str, *, by_king: bool = False) -> tuple[bool, str]:
        """Back one envoy. The other fort loses heart and remembers it."""
        p = self.petition
        if p is None or site_id not in p.sites:
            return False, "No such petition is before the throne."
        other = p.sites[1 - p.sites.index(site_id)]
        ask = p.ask_of(site_id)
        self.petition = None
        self.petition_wait_h = PETITION_PERIOD_HOURS
        self.favor[site_id] = max(1, min(FAVOR_MAX, self.favor.get(site_id, 0) + 1))      # a grudge ends at once
        self._apply_ask(fo, site_id, ask)
        line = f"{'The King' if by_king else 'You'} granted {site_name(site_id)} {ASKS[ask][0]}."
        if self.friendly(fo, other):
            self.favor[other] = max(FAVOR_MIN, self.favor.get(other, 0) - 1)
            st = fo.states[other]
            st.control = max(1.0, st.control + REFUSED_CONTROL) if st.control > 1.0 else st.control
            st.sync_prosperity()
            line += f" {site_name(other)} was refused"
            line += " and its envoy has gone home." if self.favor[other] <= FAVOR_LEAVES else "."
        self._report(fo, line)
        return True, line

    def _apply_ask(self, fo: Any, site_id: str, ask: str) -> None:
        st, site = fo.states[site_id], OUTPOST_SITE_BY_ID[site_id]
        if not self.friendly(fo, site_id):
            return
        if ask == "masons":
            st.build_hours += 48.0
        elif ask == "guards":
            st.control = min(100.0, st.control + 20.0)
            st.raid_pressure = max(0.0, st.raid_pressure - 20.0)
            st.breached = False
        elif ask == "stores":
            if fo.holdings.is_chartered(site_id):
                fo.holdings.receive_goods(site_id, {g: 3.0 for g in GOOD_IDS}, site.name, site.primary_biome)
            else:
                st.control = min(100.0, st.control + 10.0)
                st.build_hours += 24.0
        elif ask == "scouts":
            camps = [a for a in OUTPOST_ADJACENCY.get(site_id, ()) if fo.states[a].stage == "raider_camp"]
            if camps:
                camp = fo.states[max(camps, key=lambda a: (fo.states[a].tier, a))]
                camp.sabotaged = True
                if camp.raiders is not None:
                    camp.raiders.wreck()
        st.sync_prosperity()

    # --- wings at work --------------------------------------------------------------------------------------
    def note_defence(self, handles: tuple[str, ...]) -> None:
        """Explorers held a fort: they have a seat at the Feast Table."""
        for h in handles:
            if h in self.guests:
                self.guests.remove(h)
            self.guests.append(h)
        del self.guests[:-GUEST_CAP]

    def feast_guest(self, fo: Any, taken: tuple[str, ...] = ()) -> str:
        """The explorer from the Feast Table who joins the next assault or the castle's defence ("" for nobody)."""
        if not self.working(fo, "feast"):
            return ""
        return next((h for h in reversed(self.guests) if h not in taken), "")

    def stock_stall(self, fo: Any, goods: dict[str, float]) -> None:
        """A wagon unloaded in Crownwatch: its load is what the Saltwind Stall offers now."""
        if self.working(fo, "stall"):
            self.stall = {g: float(n) for g, n in goods.items() if n > 0.0}

    def stall_price(self, market: Any | None) -> int:
        """Copper for the whole load. Always well above what the market pays, so goods cannot be sold round in circles."""
        return int(math.ceil(sum(n * MARKET_COPPER_PER_GOOD * STALL_MARKUP * max(1.0, market.index(g) if market is not None else 1.0)
                                 for g, n in self.stall.items())))

    def buy_stall(self, fo: Any, site_id: str, currency: Any, market: Any | None) -> tuple[bool, str]:
        if not self.working(fo, "stall") or not self.stall:
            return False, "The Saltwind Stall has nothing to sell."
        if not fo.holdings.is_chartered(site_id):
            return False, "The load can only go to a fort you hold a charter for."
        h = fo.holdings.forts[site_id]
        load = sum(self.stall.values())
        room = h.store_cap - sum(h.stores.values())
        if h.project:
            room += sum(n for g, n in h.missing_goods(h.project).items() if g in self.stall)
        if room < load:
            return False, f"{site_name(site_id)} has no room for {load:g} goods."
        if not currency.spend(self.stall_price(market)):
            return False, "You cannot afford the load."
        goods, self.stall = self.stall, {}
        site = OUTPOST_SITE_BY_ID[site_id]
        fo.holdings.receive_goods(site_id, goods, site.name, site.primary_biome)
        h.note(f"The Saltwind Stall sent {load:g} goods.")
        return True, f"{load:g} goods are on their way into the stores of {site.name}."

    def bed_candidates(self, fo: Any) -> list[tuple[str, str, int]]:
        """Badly hurt regiments the infirmary would admit, worst first: `(site_id, unit_id, strength)`."""
        out = [(sid, u, h.strengths(u)[-1]) for sid, h in fo.holdings.forts.items() if fo.states[sid].skirmish is None
               for u in h.troops if h.strengths(u) and h.strengths(u)[-1] <= INFIRMARY_MAX_STRENGTH]
        return sorted(out, key=lambda c: (c[2], c[0], c[1]))

    def admit(self, fo: Any, site_id: str, unit_id: str) -> tuple[bool, str]:
        """The weakest `unit_id` regiment of a fort leaves for the infirmary and comes back at full strength."""
        if not self.working(fo, "infirmary"):
            return False, "The Royal Infirmary is not at work."
        if len(self.beds) >= INFIRMARY_BEDS:
            return False, "Every bed is taken."
        h = fo.holdings.get(site_id)
        have = h.strengths(unit_id) if h is not None else []
        if not have or have[-1] > INFIRMARY_MAX_STRENGTH or fo.states[site_id].skirmish is not None:
            return False, "That regiment cannot be moved."
        wins = h.veterancies(unit_id)
        self.beds.append(Relief(site_id, unit_id, have[-1], wins[-1], INFIRMARY_HOURS))
        h.set_strengths(unit_id, have[:-1], wins[:-1])
        return True, f"A {TROOP_BY_ID[unit_id].name} regiment from {site_name(site_id)} is in the infirmary for {int(INFIRMARY_HOURS)}h."

    def _send_home(self, fo: Any, r: Relief) -> str:
        """Put a regiment back into its fort, or the player's next one with a bunk. Returns the fort's id ("" for none)."""
        cap = TROOP_BY_ID[r.unit_id].max_count
        for sid in [r.site_id] + [s for s in fo.holdings.forts if s != r.site_id]:
            h = fo.holdings.get(sid)
            if h is None or (cap and h.count(r.unit_id) >= cap) or h.total_troops >= barracks_capacity(fo.states[sid].tier):
                continue
            h.set_strengths(r.unit_id, h.strengths(r.unit_id) + [r.strength], h.veterancies(r.unit_id) + [r.wins])
            return sid
        return ""

    def _step_beds(self, fo: Any) -> None:
        rate = 1.0 if self.working(fo, "infirmary") else 0.25          # an empty infirmary still shelters them
        for r in list(self.beds):
            r.hours_left = max(0.0, r.hours_left - rate)
            if r.hours_left > 0.0:
                continue
            r.strength = FULL_STRENGTH
            home = self._send_home(fo, r)
            if home:
                self.beds.remove(r)
                self._report(fo, f"A healed {TROOP_BY_ID[r.unit_id].name} regiment has returned to {site_name(home)}.")
            elif not fo.holdings.forts:
                self.beds.remove(r)
                self.note(f"A healed {TROOP_BY_ID[r.unit_id].name} regiment had no fort to return to and disbanded.")

    # --- march and siege -----------------------------------------------------------------------------------
    def _start_march(self, fo: Any, raiders: int) -> None:
        camps = [s for s in OUTPOST_SITES if fo.states[s.site_id].stage == "raider_camp" and fo.states[s.site_id].skirmish is None]
        if not camps:
            return
        self.march_n += 1
        origin = max(camps, key=lambda s: (fo.states[s.site_id].tier, _crc(f"march|{self._seed}|{self.march_n}|{s.site_id}")))
        hours = math.hypot(CASTLE_POS[0] - origin.x, CASTLE_POS[1] - origin.z) * ROAD_WINDING / MARCH_UNITS_PER_HOUR
        prize = sum(self.standing(w) for w in self.built) + 1.5 * self.walls       # a richer castle draws a bigger host
        strength = 0.95 + 0.04 * prize + 0.08 * (raiders - MENACE_FORTS) + 0.03 * (fo.states[origin.site_id].tier - 3)
        self.march = March(self.march_n, origin.site_id, max(14.0, hours), strength=strength, passes=harriers(origin.site_id))
        self.menace = 0.0
        fo._remember(f"a raider warhost has left {origin.name} for {CASTLE_NAME}")
        self._report(fo, f"On orders from {fo.host.name}, a raider warhost has left {origin.name} for {CASTLE_NAME}. It will reach the gates in about "
                         f"{self.march.hours_to_gates} hours. The map shows where it is.")

    def _step_march(self, fo: Any) -> None:
        m = self.march
        assert m is not None
        if not m.origin_lost and self.friendly(fo, m.origin):
            m.origin_lost = True
            m.weaken(ORIGIN_LOSS)
            self._report(fo, f"{site_name(m.origin)} has fallen behind the warhost's back. Part of it has deserted.")
        if m.at_gates:
            if m.battle is not None:
                if not m.live:                       # the player quit mid-battle: the captains finish it
                    self.settle(fo)
                return
            if m.live:
                return
            m.siege_left = max(0.0, m.siege_left - 1.0)
            if m.siege_left <= 0.0:
                m.battle = self.build_battle(fo)
                self.settle(fo)
            return
        if m.held:
            return
        if m.hold_h > 0.0:
            m.hold_h = max(0.0, m.hold_h - 1.0)
            return
        m.hours_done = min(m.hours_total, m.hours_done + 1.0)
        while m.passes and m.progress >= m.passes[0][0]:
            _at, sid = m.passes.pop(0)
            st = fo.states[sid]
            if self.friendly(fo, sid) and st.skirmish is None:
                m.weaken(HARRY_PER_TIER * st.tier)
                m.hold_h += HARRY_DELAY_HOURS
                self._report(fo, f"The garrison of {site_name(sid)} fell on the passing warhost and slowed it down.")
        if m.hours_done >= m.hours_total:
            m.siege_left = SIEGE_HOURS
            line = f"The raider warhost stands at the gates of {CASTLE_NAME}!"
            self._report(fo, line)
            fo.holdings.events.append({"kind": "siege", "site_id": "", "text": (
                f"{line} It attacks within {int(SIEGE_HOURS)} hours. Take command at the castle.")})

    def beat_vanguard(self, fo: Any) -> str:
        """The player beat the warhost's vanguard on the road. Returns the Chronicle line."""
        m = self.march
        if m is None or m.vanguard_beaten or m.at_gates:
            return ""
        m.vanguard_beaten, m.held = True, False
        m.weaken(VANGUARD_LOSS)
        m.hold_h += HARRY_DELAY_HOURS
        line = f"You broke the vanguard of the warhost marching on {CASTLE_NAME}."
        self.note(line)
        return line

    def can_send_relief(self, fo: Any, site_id: str) -> tuple[bool, str]:
        m, h = self.march, fo.holdings.get(site_id)
        if m is None or m.battle is not None:
            return False, "The castle needs no relief now."
        if h is None or not self.friendly(fo, site_id):
            return False, "You hold no charter there."
        if fo.states[site_id].skirmish is not None:
            return False, "That fort is under attack itself."
        if sum(r.site_id == site_id for r in self.relief) >= RELIEF_PER_FORT or len(self.relief) >= RELIEF_CAP:
            return False, "No more relief can be quartered at the castle."
        if h.total_troops < 2:
            return False, "One regiment must stay behind."
        return True, ""

    def send_relief(self, fo: Any, site_id: str) -> tuple[bool, str]:
        """The fort's best regiment marches to the castle. It comes home after the battle."""
        ok, why = self.can_send_relief(fo, site_id)
        if not ok:
            return False, why
        h = fo.holdings.forts[site_id]
        unit = next(u for u in LIVE_PRIORITY if h.count(u) > 0)
        picked = h.pop_strongest(unit)
        assert picked is not None
        self.relief.append(Relief(site_id, unit, picked[0], picked[1]))
        line = f"A {TROOP_BY_ID[unit].name} regiment from {site_name(site_id)} marched to relieve the castle."
        h.note("A regiment left to relieve the castle.")
        self.note(line)
        return True, line

    def guard(self) -> dict[str, int]:
        """The castle's own regiments. Better walls bring better troops."""
        out = {"militia": 2, "crossbowman": 2, "shieldwall": 1}
        if self.walls >= 2:
            out["ballista"] = 1
        if self.walls >= 3:
            out["captain"] = 1
        return out

    def build_battle(self, fo: Any) -> Any:
        """The War Table battle at the gates as things stand now."""
        from core.war_table import castle_battle

        m = self.march
        assert m is not None
        origin = OUTPOST_SITE_BY_ID[m.origin]
        heroes = tuple(fo._pick_skirmish_squad(origin, frozenset())[:2])
        guest = self.feast_guest(fo, heroes)
        return castle_battle(
            tier=2 + self.walls, guard=self.guard(), heroes=heroes + ((guest,) if guest else ()),
            relief=[(r.unit_id, r.strength, r.wins) for r in self.relief],
            species=origin.raider_species, band_label=f"the warhost of {origin.name}",
            budget=SIEGE_POINTS * m.strength * self.raid_points_mult(fo),
            seed=_crc(f"siege|{self._seed}|{m.serial}"), site_name=CASTLE_NAME,
        )

    def can_command(self) -> bool:
        m = self.march
        return m is not None and m.at_gates and m.battle is None

    def begin_command(self, battle: Any) -> bool:
        """The player commits to `battle`. From here it is decided on the War Table and nowhere else."""
        if not self.can_command():
            return False
        assert self.march is not None
        self.march.battle, self.march.live = battle, True
        return True

    def settle(self, fo: Any) -> Any | None:
        """Apply the battle at the gates exactly once. The AI first finishes it if it was cut short."""
        from core.frontier_outposts import RaidReport
        from core.war_table import GARRISON, WarTableAI

        m = self.march
        if m is None or m.battle is None:
            return None
        b = m.battle
        if not b.finished:
            WarTableAI.play_out(b)
        won = b.winner == GARRISON
        fo.host.tide.move(CASTLE_HELD if won else CASTLE_BURNED)
        self.march, self.menace, self.cooldown_h = None, 0.0, MARCH_COOLDOWN_HOURS
        notes: list[str] = []
        back = lost = 0
        for r, unit in zip(self.relief, [u for u in b.units if u.source == "relief"]):
            r.strength, r.wins = unit.strength, min(MAX_VET_WINS, r.wins + int(won))
            if r.strength > 0 and self._send_home(fo, r):
                back += 1
            else:
                lost += 1
        self.relief = []
        if back or lost:
            notes.append(f"Relief: {back} regiment{'s' if back != 1 else ''} marched home" + (f", {lost} lost." if lost else "."))
        if won:
            self.sieges_won += 1
            origin = fo.states[m.origin]
            if origin.stage == "raider_camp":
                origin.sabotaged = True
                origin.control = min(0.0, origin.control + 20.0)
                origin.sync_prosperity()
                notes.append(f"{site_name(m.origin)} is left half empty: its garrison is weakened.")
            line = f"The raider warhost broke against the walls of {CASTLE_NAME}."
            notes.append("Every wing of the castle stands.")
        else:
            pool = sorted((w for w in self.built if w not in self.burned),
                          key=lambda w: (not self.working(fo, w), _crc(f"burn|{self._seed}|{m.serial}|{w}")))
            lost_wings = pool[:WINGS_BURNED]
            self.burned.update(lost_wings)
            self.project, self.stores, self.idle_h = "", {}, 0.0
            if self.walls:
                self.walls -= 1
                notes.append(f"The {WALL_NAMES[self.walls + 1]} came down.")
            self.shut_h = STALL_SHUT_HOURS
            self.shut_merchant = SHUT_MERCHANTS[_crc(f"shut|{self._seed}|{m.serial}") % len(SHUT_MERCHANTS)]
            names = " and the ".join(WING_BY_ID[w].name for w in lost_wings)
            line = f"Raiders broke into {CASTLE_NAME} and burned the {names}." if names else f"Raiders looted {CASTLE_NAME}."
            if names:
                notes.append(f"Burned: {names}. Wagons can bring what is needed to rebuild.")
            notes.append("One market stall stays shut for some days.")
        fo._remember(line[0].lower() + line[1:].rstrip("."))
        self._report(fo, line)
        return RaidReport(won, False, line, 2, tuple(notes))

    # --- the hour ------------------------------------------------------------------------------------------
    def step_hour(self, fo: Any) -> None:
        for s in OUTPOST_SITES:
            st = fo.states[s.site_id]
            if not self.friendly(fo, s.site_id):
                self.favor.pop(s.site_id, None)              # whoever retakes the fort owes the throne nothing
            elif not fo.holdings.is_chartered(s.site_id) and st.skirmish is None:
                fav = self.favor.get(s.site_id, 0)
                mult = GRUDGE_TRICKLE if fav < 0 else (FAVOR_TRICKLE if fav >= 2 else 1.0)
                self.receive(fo, {rich_good(s.primary_biome): TRICKLE_PER_TIER * st.tier * mult}, tell=False)
            if st.stage == "raider_camp" and st.raiders is not None and self.working(fo, "campaign"):
                st.raiders.scouted_h = max(st.raiders.scouted_h, 24.0)
        if self.project and not self.can_build(fo, self.project)[0]:
            self.project = ""                                # its people have left; goods on the site stay there
        if not self.project:
            self.idle_h += 1.0
            if self.idle_h >= STEWARD_WAIT_HOURS:
                pick = self._steward_pick(fo)
                if pick:
                    self.set_project(fo, pick)
        self._step_beds(fo)
        self.shut_h = max(0.0, self.shut_h - 1.0)

        if self.petition is not None:
            p = self.petition
            p.hours_left = max(0.0, p.hours_left - 1.0)
            if not all(self.friendly(fo, s) for s in p.sites):
                self.petition, self.petition_wait_h = None, PETITION_PERIOD_HOURS * 0.5
            elif p.hours_left <= 0.0:
                self.grant(fo, p.sites[_crc(f"king|{self._seed}|{p.serial}") % 2], by_king=True)
        elif self.march is None:
            self.petition_wait_h = max(0.0, self.petition_wait_h - 1.0)
            if self.petition_wait_h <= 0.0:
                self._open_petition(fo)
                if self.petition is None:
                    self.petition_wait_h = 24.0

        self.cooldown_h = max(0.0, self.cooldown_h - 1.0)
        if self.march is not None:
            self._step_march(fo)
            return
        raiders = fo.frontline_counts()[2]
        if raiders >= MENACE_FORTS and self.cooldown_h <= 0.0 and not fo.host.tide.peace and any(self.standing(w) for w in self.built):
            self.menace += 1.0 + 0.5 * (raiders - MENACE_FORTS)
            if self.menace >= MENACE_HOURS:
                self._start_march(fo, raiders)
        else:
            self.menace = max(0.0, self.menace - MENACE_DECAY)

    # --- persistence --------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "b": sorted(self.built), "x": sorted(self.burned), "w": self.walls, "p": self.project,
            "s": {k: {g: round(n, 4) for g, n in v.items()} for k, v in self.sites.items() if v},
            "st": {g: round(n, 4) for g, n in self.stores.items()}, "ih": round(self.idle_h, 1),
            "f": {k: v for k, v in self.favor.items() if v}, "pn": self.petition_n, "pw": round(self.petition_wait_h, 1),
            "sl": {g: round(n, 3) for g, n in self.stall.items()}, "bd": [r.to_list() for r in self.beds],
            "g": list(self.guests), "m": round(self.menace, 1), "cd": round(self.cooldown_h, 1), "mn": self.march_n,
            "r": [r.to_list() for r in self.relief], "sw": self.sieges_won, "sh": round(self.shut_h, 1),
            "sm": self.shut_merchant, "l": list(self.log),
        }
        if self.petition is not None:
            p = self.petition
            out["pt"] = [p.serial, *p.sites, *p.asks, round(p.hours_left, 1)]
        m = self.march
        if m is not None:
            out["mr"] = {"n": m.serial, "o": m.origin, "t": round(m.hours_total, 2), "d": round(m.hours_done, 2),
                         "s": round(m.strength, 3), "h": round(m.hold_h, 1), "p": [[round(t, 3), s] for t, s in m.passes],
                         "v": m.vanguard_beaten, "ol": m.origin_lost, "sg": round(m.siege_left, 1)}
            if m.battle is not None:
                out["mr"]["b"] = m.battle.to_dict()
        return out

    @classmethod
    def from_dict(cls, data: Any, seed: int = 0) -> "CrownSeat":
        c = cls(seed)
        if not isinstance(data, dict):
            return c

        def rows(key: str) -> list[Any]:
            raw = data.get(key)
            return raw if isinstance(raw, list) else []

        c.built = {w for w in WING_BY_ID if w in rows("b")}
        c.burned = {w for w in c.built if w in rows("x")}
        c.walls = int(_num(data, "w", hi=MAX_WALLS))
        c.project = data["p"] if data.get("p") in (*WING_BY_ID, WALLS) else ""
        raw_sites = data.get("s")
        if isinstance(raw_sites, dict):
            c.sites = {k: _goods(v) for k, v in raw_sites.items() if k in WING_BY_ID or k == WALLS}
        c.stores, c.stall = _goods(data.get("st")), _goods(data.get("sl"))
        c.idle_h = _num(data, "ih")
        raw_f = data.get("f")
        if isinstance(raw_f, dict):
            c.favor = {s: int(_num(raw_f, s, lo=FAVOR_MIN, hi=FAVOR_MAX)) for s in OUTPOST_SITE_BY_ID if s in raw_f}
        c.petition_n = int(_num(data, "pn", hi=1e9))
        c.petition_wait_h = _num(data, "pw", c.petition_wait_h, hi=PETITION_PERIOD_HOURS)
        c.beds = [r for r in map(Relief.from_list, rows("bd")) if r is not None][:INFIRMARY_BEDS]
        c.relief = [r for r in map(Relief.from_list, rows("r")) if r is not None][:RELIEF_CAP]
        c.guests = [str(h) for h in rows("g")][-GUEST_CAP:]
        c.menace, c.cooldown_h = _num(data, "m", hi=MENACE_HOURS), _num(data, "cd", hi=MARCH_COOLDOWN_HOURS)
        c.march_n, c.sieges_won = int(_num(data, "mn", hi=1e9)), int(_num(data, "sw", hi=1e9))
        c.shut_h = _num(data, "sh", hi=STALL_SHUT_HOURS)
        c.shut_merchant = data["sm"] if data.get("sm") in SHUT_MERCHANTS else ""
        c.log = [str(x) for x in rows("l")][-8:]
        pt = rows("pt")
        if len(pt) == 6 and pt[1] in OUTPOST_SITE_BY_ID and pt[2] in OUTPOST_SITE_BY_ID and pt[1] != pt[2] \
                and pt[3] in ASKS and pt[4] in ASKS:
            c.petition = Petition(c.petition_n, (pt[1], pt[2]), (pt[3], pt[4]), _num({"h": pt[5]}, "h", 1.0, hi=PETITION_HOURS))
        mr = data.get("mr")
        if isinstance(mr, dict) and mr.get("o") in OUTPOST_SITE_BY_ID:
            total = _num(mr, "t", 24.0, lo=1.0, hi=96.0)
            m = March(int(_num(mr, "n", hi=1e9)), mr["o"], total, _num(mr, "s", 1.0, lo=MIN_WARHOST, hi=2.0),
                      _num(mr, "d", hi=total), _num(mr, "h", hi=24.0))
            for item in mr.get("p") if isinstance(mr.get("p"), list) else ():
                if isinstance(item, list) and len(item) == 2 and item[1] in OUTPOST_SITE_BY_ID:
                    m.passes.append((_num({"t": item[0]}, "t", 0.5, hi=1.0), item[1]))
            m.vanguard_beaten, m.origin_lost = bool(mr.get("v")), bool(mr.get("ol"))
            m.siege_left = _num(mr, "sg", hi=SIEGE_HOURS)
            if m.hours_done >= m.hours_total and not m.at_gates:
                m.siege_left = 1.0
            if mr.get("b") is not None and m.at_gates:
                from core.war_table import WarTableBattle

                m.battle = WarTableBattle.from_dict(mr["b"])
            c.march = m
        elif c.relief:                                       # no war to fight: they wait for a bunk like the healed do
            c.beds, c.relief = (c.beds + c.relief)[:INFIRMARY_BEDS], []
        return c
