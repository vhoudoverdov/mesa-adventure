"""Fort Works, Great Works and raider works: what gets built against a frontier fort's walls, and what it does.

- **Fort Works** (`WORK_SPECS`): seven buildings a chartered fort's crew raises from the goods it gathers. Each takes
  one plot (`PLOTS_BY_TIER`), and there are fewer plots than buildings, so forts end up different.
- **Great Works** (`GREAT_SPECS`): multi-week projects for a Tier 5 fort with a realm-wide effect. They take no plot,
  a fort holds at most one, and each kind stands only once among the player's forts. Other forts help by sending
  goods on supply wagons (`core/supply_wagons.py`).
- **Raider works** (`RAIDER_SPECS`, `RaiderWorks`): raider strongholds build too. Scouting shows what is coming and
  wrecking the site stops it.

The queue itself (order, delivered goods, the foreman) lives on `core.fort_garrison.FortHolding`. Pure data and logic
(no Ursina); rolls use `zlib.crc32`.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any

PLOTS_BY_TIER: tuple[int, ...] = (0, 1, 2, 3, 4)       # building plots at fort tier 1..5
SALVAGE_COST_MULT: float = 0.5          # rebuilding what burned down with the fort, once it is chartered again
SPLIT_STEPS: tuple[int, ...] = (0, 25, 50, 75, 100)    # % of the crew's goods that go to works
DEFAULT_SPLIT: int = 50
FOREMAN_WAIT_HOURS: float = 24.0        # an empty queue is left this long before the foreman picks something
BARTER_RATE: float = 0.5                # goods a building has no use for are bartered for ones it needs at this rate

STOREHOUSE_CAP: int = 60
COTTAGE_WORKERS: int = 2
MARKET_TOLL_BONUS: float = 0.15
MAST_DEFENSE: float = 0.05              # off-screen odds, on top of the garrison's own cap
MAST_RAID_MULT: float = 0.95            # War Table raiders arrive a little weaker: they were seen coming
INFIRMARY_LOSS_MULT: float = 0.55       # 15% -> 8% chance to lose a destroyed regiment (6% -> 3% with a medic)
DRILL_PERIOD_HOURS: float = 168.0
WORKSHOP_GATHER_BONUS: float = 0.30
ARCHER_TOWER_DEFENSE: float = 0.06      # off-screen odds, on top of the garrison's own cap
ARCHER_TOWER_RAID_MULT: float = 0.94    # War Table raiders softened by arrow volleys
ARCHER_TOWER_RISK_MULT: float = 0.90    # -10% caravan & supply wagon ambush risk on linked roads
ARCHER_TOWER_RELIEF: float = 0.60       # extra hourly raid_pressure reduction
ARCHER_TOWER_PUSH: float = 0.06         # extra hourly control push
ARCHER_TOWER_LOSS_MULT: float = 0.88    # towers thin raiders before melee contact
BALLISTA_BASTION_DEFENSE: float = 0.08  # off-screen odds, on top of the garrison's own cap
BALLISTA_BASTION_RAID_MULT: float = 0.92  # War Table raiders softened by heavy siege bolts
BALLISTA_BASTION_RISK_MULT: float = 0.85  # -15% caravan & supply wagon ambush risk on linked roads
BALLISTA_BASTION_RELIEF: float = 1.00   # extra hourly raid_pressure reduction
BALLISTA_BASTION_PUSH: float = 0.10     # extra hourly control push
BALLISTA_BASTION_TOLL_BONUS: float = 0.08  # +8% road tolls (merchant confidence)
BALLISTA_BASTION_LOSS_MULT: float = 0.85

BEACON_DEFENSE: float = 0.06
BEACON_PUSH: float = 0.12               # hourly control push at every friendly fort
ROAD_RISK_MULT: float = 0.75            # caravans and supply wagons
ROAD_TOLL_BONUS: float = 0.10


@dataclass(frozen=True)
class WorkSpec:
    """One building the crew can raise. `cost` is `((good, amount), ...)`."""

    work_id: str
    name: str
    min_tier: int
    cost: tuple[tuple[str, int], ...]
    blurb: str
    icon_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    great: bool = False
    defense: bool = False


WORK_SPECS: tuple[WorkSpec, ...] = (
    WorkSpec("storehouse", "Storehouse", 2, (("wood", 4),),
             f"Stores hold {STOREHOUSE_CAP} goods", (150, 104, 60), (214, 178, 112)),
    WorkSpec("cottages", "Cottages", 2, (("wood", 5), ("herbs", 1)),
             f"Room for {COTTAGE_WORKERS} more workers", (176, 142, 96), (168, 74, 52)),
    WorkSpec("market", "Market Stalls", 2, (("wood", 4), ("ore", 2)),
             "+15% road tolls", (176, 62, 56), (238, 222, 184)),
    WorkSpec("mast", "Signal Mast", 3, (("wood", 4), ("ore", 3)),
             "+5% defence, scouts neighbours", (92, 112, 152), (244, 196, 92)),
    WorkSpec("infirmary", "Infirmary", 3, (("wood", 3), ("herbs", 5)),
             "Fewer regiments lost for good", (222, 226, 214), (92, 168, 108)),
    WorkSpec("drill_yard", "Drill Yard", 3, (("wood", 5), ("ore", 4)),
             "Trains a free Militia weekly", (150, 124, 84), (196, 84, 60)),
    WorkSpec("workshop", "Sawmill", 4, (("wood", 6), ("ore", 6)),
             "+30% gathering", (128, 92, 58), (198, 204, 212)),
    WorkSpec("archer_tower", "Arrow Bastion", 2, (("wood", 5), ("ore", 2)),
             "+6% def, tower volleys, -10% ambushes", (142, 114, 74), (242, 204, 96), defense=True),
    WorkSpec("ballista_bastion", "Ballista Bastion", 4, (("wood", 6), ("ore", 7)),
             "+8% def, siege bolts, -15% ambushes, +8% tolls", (110, 116, 128), (196, 208, 222), defense=True),
)
GREAT_SPECS: tuple[WorkSpec, ...] = (
    WorkSpec("beacon", "Great Beacon", 5, (("wood", 18), ("ore", 18), ("herbs", 8)),
             "All friendly forts hold firmer", (112, 118, 132), (255, 170, 64), great=True),
    WorkSpec("royal_road", "Royal Road", 5, (("wood", 16), ("ore", 28)),
             "-25% ambush risk, +10% tolls", (128, 122, 108), (222, 184, 92), great=True),
    WorkSpec("war_college", "War College", 5, (("wood", 20), ("ore", 16), ("herbs", 8)),
             "New regiments arrive as Veterans", (78, 88, 140), (232, 206, 120), great=True),
)
WORK_BY_ID: dict[str, WorkSpec] = {w.work_id: w for w in WORK_SPECS + GREAT_SPECS}


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def plots_for_tier(tier: int) -> int:
    return PLOTS_BY_TIER[max(1, min(5, int(tier))) - 1]


def work_name(work_id: str, rich_good: str = "") -> str:
    """Display name; the workshop is a Deep Mine in ore country and a Sawmill elsewhere."""
    if work_id == "workshop" and rich_good == "ore":
        return "Deep Mine"
    spec = WORK_BY_ID.get(work_id)
    return spec.name if spec is not None else work_id


def work_cost(work_id: str, salvaged: bool = False) -> dict[str, float]:
    """Goods needed to raise `work_id`; half when it is rebuilt from salvage."""
    mult = SALVAGE_COST_MULT if salvaged else 1.0
    return {good: n * mult for good, n in WORK_BY_ID[work_id].cost}


def cost_label(cost: dict[str, float]) -> str:
    return " · ".join(f"{n:g} {'herb' if good == 'herbs' and n == 1 else good}" for good, n in cost.items())


# --- Raider works ---------------------------------------------------------------------------------------------
RAIDER_PLOTS_BY_TIER: tuple[int, ...] = (0, 1, 2, 3, 3)
RAIDER_BUILD_HOURS: float = 60.0
SCOUT_HOURS: float = 72.0               # how long a scouting report stays good
WRECK_XP: int = 30                      # wrecking a raider building site
DRUMS_PUSH: float = -0.12               # hourly control push on each neighbouring friendly fort
DITCH_ODDS: float = 0.05                # explorers' off-screen odds against this stronghold
DITCH_ASSAULT_MULT: float = 1.10        # extra defenders on the War Table
KENNELS_RISK_MULT: float = 1.12         # caravans and wagons on roads this stronghold can reach
SIEGE_ODDS: float = 0.06                # raids on neighbouring forts, off-screen
SIEGE_RAID_MULT: float = 1.10           # ...and on the War Table


@dataclass(frozen=True)
class RaiderWorkSpec:
    work_id: str
    name: str
    min_tier: int
    threat: str        # what it will do, for the scouting report


RAIDER_SPECS: tuple[RaiderWorkSpec, ...] = (
    RaiderWorkSpec("drums", "War Drums", 2, "neighbouring forts will slowly lose control"),
    RaiderWorkSpec("kennels", "Hound Kennels", 2, "caravans and wagons nearby will be ambushed more often"),
    RaiderWorkSpec("ditch", "Spiked Ditch", 3, "this stronghold will be harder to storm"),
    RaiderWorkSpec("siege_yard", "Siege Yard", 4, "raids on neighbouring forts will hit harder"),
)
RAIDER_BY_ID: dict[str, RaiderWorkSpec] = {r.work_id: r for r in RAIDER_SPECS}


@dataclass
class RaiderWorks:
    """What the raiders holding one stronghold have built. Void once `serial` is no longer the occupation serial."""

    serial: int
    built: list[str] = field(default_factory=list)
    project: str = ""
    hours_left: float = 0.0
    wrecked: int = 0            # sites wrecked so far; reseeds the next pick
    scouted_h: float = 0.0      # hours the player's scouting report stays good

    def step(self, tier: int, rate: float, key: str) -> str | None:
        """One hour of raider building at `rate` (1.0 = normal). Returns the work finished this hour, if any."""
        self.scouted_h = max(0.0, self.scouted_h - 1.0)
        if not self.project:
            if len(self.built) >= RAIDER_PLOTS_BY_TIER[max(1, min(5, int(tier))) - 1]:
                return None
            pool = [r.work_id for r in RAIDER_SPECS if r.min_tier <= tier and r.work_id not in self.built]
            if not pool:
                return None
            self.project = pool[_crc(f"rwork|{key}|{self.serial}|{len(self.built)}|{self.wrecked}") % len(pool)]
            self.hours_left = RAIDER_BUILD_HOURS
        self.hours_left -= max(0.0, rate)
        if self.hours_left > 0.0:
            return None
        done, self.project, self.hours_left = self.project, "", 0.0
        self.built.append(done)
        return done

    def wreck(self) -> str:
        """Destroy the building site. Returns what was being built ("" when nothing was)."""
        lost, self.project, self.hours_left = self.project, "", 0.0
        if lost:
            self.wrecked += 1
        return lost

    @property
    def progress(self) -> float:
        return 1.0 - self.hours_left / RAIDER_BUILD_HOURS if self.project else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"s": int(self.serial), "b": list(self.built), "p": self.project, "h": round(self.hours_left, 2),
                "w": int(self.wrecked), "sc": round(self.scouted_h, 1)}

    @classmethod
    def from_dict(cls, data: Any) -> "RaiderWorks | None":
        if not isinstance(data, dict):
            return None
        try:
            raw = data.get("b")
            built = list(dict.fromkeys(str(b) for b in raw if str(b) in RAIDER_BY_ID)) if isinstance(raw, list) else []
            project = str(data.get("p", ""))
            if project not in RAIDER_BY_ID or project in built:
                project = ""
            return cls(
                serial=int(data.get("s", 0)), built=built, project=project,
                hours_left=max(0.0, min(RAIDER_BUILD_HOURS, float(data.get("h", 0.0)))) if project else 0.0,
                wrecked=max(0, int(data.get("w", 0))),
                scouted_h=max(0.0, min(SCOUT_HOURS, float(data.get("sc", 0.0)))),
            )
        except (TypeError, ValueError):
            return None


# --- What stands on which plot (read by the 3D model and the colliders) ----------------------------------------
# Buildings are annexes on the outside of the walls, where they can be seen: local `(x, z)` plot centres against the
# side walls, between the corner towers and the barred side gates. The Great Work stands by the front gate.
PLOT_LOCALS: tuple[tuple[float, float], ...] = ((8.22, -5.14), (-8.22, -5.14), (8.22, 3.24), (-8.22, 3.24))
PLOT_HALF: tuple[float, float] = (1.20, 1.20)
PLOT_YAWS: tuple[float, ...] = (-90.0, 90.0, -90.0, 90.0)      # each front looks away from the wall
WORK_SCALE: float = 1.5                 # the models are drawn 1.6 units wide
GREAT_LOCAL: tuple[float, float] = (5.20, -10.06)
GREAT_HALF: tuple[float, float] = (1.38, 1.16)
GREAT_SCALE: float = 1.45
# The herbalist's bed on the other side of the front gate, on plot index -2 while one is hired. The wood and the ore
# field either side of the fort are part of the land (`world/fort_fields.py`).
HERB_BED_LOCAL: tuple[float, float] = (-5.20, -10.06)
HERB_BED_HALF: tuple[float, float] = (1.13, 1.13)
HERB_BED: str = "herb_bed"
PHASES: int = 8             # building phases 0 (staked out) .. 7, each a little taller; `PHASES` = finished

# One entry per occupied plot: `(plot index, -1 for the great work or -2 for the herb bed, work_id, phase)`.
PlotView = tuple[int, str, int]


def phase_for(progress: float) -> int:
    return max(0, min(PHASES - 1, int(progress * PHASES)))


def plot_place(idx: int) -> tuple[tuple[float, float], tuple[float, float]]:
    """Local `((x, z), (half_x, half_z))` of a `PlotView` index."""
    if idx == -1:
        return GREAT_LOCAL, GREAT_HALF
    if idx < -1:
        return HERB_BED_LOCAL, HERB_BED_HALF
    return PLOT_LOCALS[idx], PLOT_HALF


def plot_pose(idx: int) -> tuple[float, float]:
    """`(scale, yaw)` of the model on a `PlotView` index."""
    if idx < 0:
        return (GREAT_SCALE if idx == -1 else WORK_SCALE), 0.0
    return WORK_SCALE, PLOT_YAWS[idx]


def plot_stand(idx: int, along: float = 0.0, gap: float = 0.55) -> tuple[float, float]:
    """Local spot in front of a building, `along` its front, where a worker stands to work on it."""
    (x, z), (hx, hz) = plot_place(idx)
    if idx < 0:
        return x + along, z - hz - gap
    return x + math.copysign(hx + gap, x), z + along


def plot_rects(plots: tuple[PlotView, ...]) -> list[tuple[float, float, float, float]]:
    """Local `(x, z, half_x, half_z)` footprints of everything on the plots."""
    out: list[tuple[float, float, float, float]] = []
    for idx, _wid, _phase in plots:
        (x, z), (hx, hz) = plot_place(idx)
        out.append((x, z, hx, hz))
    return out
