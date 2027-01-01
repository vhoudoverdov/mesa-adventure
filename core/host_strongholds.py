"""The Host's four strongholds on the Far Shore, and what each gives to its war on the mainland (engine-free).

`Strongholds` is `HostWar.strongholds` (saved under `"host"` -> `"sh"`), stepped once an in-game hour. They are kept in
`STRONGHOLDS`, never in `OUTPOST_SITES`: they cannot be chartered, captured, supplied or travelled to.

- **Neutral while they stand**: with all four standing the mainland is raided exactly as hard as it was before they
  existed. Sabotage and razing only ever ease things, so a player who cannot cross the sea is not punished for it.
- **Garrison**: `StrongholdSpec.garrison`, one monster a slot (`main._update_strongholds`). The fallen stay down until
  `REMUSTER_HOURS` after the last death, so a fort can be worn down over more than one visit.
- **Sabotage** (`[F]` at the war totem, garrison or no): half the effect for `SABOTAGE_HOURS`, and a weaker garrison.
- **Razing** (`[F]` once the garrison is dead): ruins, then a tier 3 camp with a building crew for the last
  `CAMP_HOURS`, then the full fort again after `REBUILD_HOURS`. Without the warlord's seat the other three rebuild at
  half speed. Wiping out the building crew puts the work back to the start, for no war spoils.

- **Tide** (`core/war_tide.py`): `HostWar` sets `notify` (what happens here moves the front), `idle` (nobody rebuilds
  anything during the peace) and `boost` (later warlords keep stronger garrisons).

Never toasts. What the player does is toasted by `main`; the Host's own news is rumour and Chronicle.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable

from core.frontier_outposts_site import OutpostSiteSpec, charter_world_pos, local_to_world
from world.farshore_data import STRONGHOLD_PADS

SABOTAGE_HOURS: float = 48.0
REBUILD_HOURS: float = 120.0
CAMP_HOURS: float = 48.0
REMUSTER_HOURS: float = 24.0
NO_SEAT_RATE: float = 0.5
SABOTAGED_LEVELS: int = 4              # how much weaker a sabotaged garrison is
CAMP_TIER: int = 3
SIGHT_RANGE: float = 62.0              # close enough to put a stronghold on the map
REACH: float = 2.6

RAID_LAPSE: float = 0.45               # chance that a raid never sails without the harbour
FOUNDRY_MUSTER: float = 0.20           # strength a raid lacks without siege gear
FOUNDRY_MUSTER_GRAND: float = 0.25
PENS_MUSTER: float = 0.10

Point = tuple[float, float]


@dataclass(frozen=True)
class StrongholdSpec:
    site: OutpostSiteSpec
    kind: str                          # "the <kind> of the Host"
    gives: str                         # what it does for the Host
    razed: str                         # what its loss means, said when it falls
    target: str                        # what a saboteur goes for
    level: int
    garrison: tuple[str, ...]          # the first two hold the gate, the last two walk the walls
    crew: tuple[str, ...]              # builders of the camp that rises from the ruins

    @property
    def sid(self) -> str:
        return self.site.site_id

    @property
    def title(self) -> str:
        return f"{self.site.name}, the {self.kind} of the Host"


def _site(sid: str, name: str, biome: str) -> OutpostSiteSpec:
    x, z, _y, rot = STRONGHOLD_PADS[sid]
    return OutpostSiteSpec(
        site_id=sid, name=name, x=x, z=z, rot_deg=rot, primary_biome=biome, linked_biomes=(), caravan_route_ids=(),
        raider_species=("orc",), garrison_bands=(), default_stage="raider_camp",
    )


STRONGHOLDS: tuple[StrongholdSpec, ...] = (
    StrongholdSpec(
        _site("hs_harbour", "Blackwater Harbour", "flats"), "harbour",
        "Its raiding fleets sail from here.", "Fewer raids will reach the mainland until it is rebuilt.",
        "moorings", 62,
        ("pirate", "pirate", "orc", "pirate", "keep_sapper", "banner_shaman", "orc", "pirate"), ("pirate", "orc", "goblin"),
    ),
    StrongholdSpec(
        _site("hs_foundry", "Cinderjaw Foundry", "savannah"), "war foundry",
        "It casts the siege gear its raiders carry.", "Raids and Grand Sieges will come weaker until it is rebuilt.",
        "furnaces", 63,
        ("orc", "orc", "keep_sapper", "keep_sapper", "ogre", "ogre_mage", "orc", "orc"), ("orc", "keep_sapper", "orc"),
    ),
    StrongholdSpec(
        _site("hs_pens", "Thornmaw Pens", "jungle"), "beast pens",
        "It breaks the jungle's beasts for war.", "No war-beasts will march with its raids until it is rebuilt.",
        "cage locks", 65,
        ("orc", "orc", "raptor", "raptor", "spitter", "ogre", "raptor", "raptor"), ("orc", "raptor", "raptor"),
    ),
    StrongholdSpec(
        _site("hs_seat", "Hollow Throne", "jungle"), "warlord's seat",
        "Its warlord rebuilds whatever the others lose.", "The Host will be slow to rebuild anything until it is raised again.",
        "war drums", 67,
        ("ogre", "ogre", "ogre_mage", "banner_shaman", "orc", "thornback", "raptor", "raptor"), ("ogre", "orc", "orc"),
    ),
)
STRONGHOLD_BY_ID: dict[str, StrongholdSpec] = {s.sid: s for s in STRONGHOLDS}

# Where each garrison slot stands, in the fort's own axes (the gate looks along -Z). The last two are patrols.
POST_LOCALS: tuple[Point, ...] = (
    (-2.9, -10.2), (2.9, -10.2), (-3.4, -5.0), (3.4, -5.0), (0.0, -3.0), (3.9, -2.3), (-9.3, -10.6), (9.3, 6.6),
)
CREW_LOCALS: tuple[Point, ...] = ((-1.9, -4.6), (1.9, -4.6), (0.0, -3.0))
# Patrols pace round three sides of the walls and back. The fourth is taken up by the works behind the fort.
PATROL_LOCALS: tuple[Point, ...] = ((-9.3, 6.6), (-9.3, -10.6), (9.3, -10.6), (9.3, 6.6))

# What stands behind each fort's north wall (`world/host_stronghold_visuals.py`), as local `(x, z, half_x, half_z)`.
SHIP_BERTHS: tuple[Point, ...] = ((-3.9, 19.5), (3.9, 20.5))
PIER: tuple[float, float, float, float] = (0.0, 17.4, 1.5, 5.6)
_WORKS: dict[str, tuple[tuple[float, float, float, float], ...]] = {
    "hs_harbour": ((-4.05, 9.55, 1.1, 0.55), (4.2, 9.6, 0.3, 0.3), *((x, z + 0.4, 1.45, 5.0) for x, z in SHIP_BERTHS)),
    "hs_foundry": ((-3.0, 9.7, 1.4, 1.3), (3.0, 9.7, 1.4, 1.3), (0.0, 9.9, 0.9, 0.8)),
    "hs_pens": tuple((x, 9.8, 1.8, 1.5) for x in (-4.3, 0.0, 4.3)),
    "hs_seat": ((0.0, 9.8, 1.7, 1.7), *((sx * 3.5, 9.8, 1.15, 0.6) for sx in (-1.0, 1.0))),
}


def works_rects(sid: str) -> list[tuple[float, float, float, float, float]]:
    """Solid footprints of a standing fort's works, in world space, as `stage_collider_boxes` gives them."""
    site = STRONGHOLD_BY_ID[sid].site
    return [(*local_to_world(site, x, z), hx, hz, site.rot_deg) for x, z, hx, hz in _WORKS[sid]]


def nearest_stronghold(px: float, pz: float, reach: float = REACH) -> StrongholdSpec | None:
    """The stronghold whose war totem is within `reach`."""
    for s in STRONGHOLDS:
        cx, cz = charter_world_pos(s.site)
        if (px - cx) ** 2 + (pz - cz) ** 2 <= reach * reach:
            return s
    return None


def patrol_post(spec: StrongholdSpec, slot: int, step: int) -> Point:
    """World `(x, z)` of stop `step` on a patrol's walk, there and back again."""
    n = len(PATROL_LOCALS)
    i = (step + (slot % 2) * (n - 1)) % (2 * (n - 1))
    return local_to_world(spec.site, *PATROL_LOCALS[i if i < n else 2 * (n - 1) - i])


def war_beasts(species: tuple[str, ...]) -> tuple[str, ...]:
    """A raiding band with one of its number replaced by a war-beast of the same War Table class or an even match."""
    for old, new in (("snow_wolf", "raptor"), ("wyrd_hound", "raptor"), ("badger", "raptor"), ("ogre", "thornback"),
                     ("orc", "raptor"), ("pirate", "raptor")):
        if old in species:
            i = len(species) - 1 - species[::-1].index(old)
            return (*species[:i], new, *species[i + 1:])
    return species


def _hours(data: dict[str, Any], key: str, hi: float) -> float:
    try:
        v = float(data.get(key, 0.0))
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(hi, v)) if math.isfinite(v) else 0.0


@dataclass
class Stronghold:
    """One fort's state. All zero means standing at full strength."""

    razed_h: float = 0.0                 # hours of rebuilding left; 0: it stands
    sab_h: float = 0.0
    remuster_h: float = 0.0
    down: set[int] = field(default_factory=set)
    epoch: int = 0                       # changes whenever the garrison is replaced, so old monsters can be told apart
    scouted: bool = False
    times_razed: int = 0

    @property
    def standing(self) -> bool:
        return self.razed_h <= 0.0

    @property
    def status(self) -> str:
        """`standing`, `sabotaged`, `camp` (being rebuilt) or `ruins`."""
        if not self.standing:
            return "camp" if self.razed_h <= CAMP_HOURS else "ruins"
        return "sabotaged" if self.sab_h > 0.0 else "standing"

    @property
    def loss(self) -> float:
        """How much of what it gives the Host is missing: 0 standing, 0.5 sabotaged, 1 razed."""
        return 1.0 if not self.standing else 0.5 if self.sab_h > 0.0 else 0.0

    def new_garrison(self) -> None:
        self.epoch += 1
        self.down.clear()
        self.remuster_h = 0.0

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {k: round(v, 2) for k, v in (("r", self.razed_h), ("s", self.sab_h), ("m", self.remuster_h)) if v > 0.0}
        out.update({k: v for k, v in (("e", self.epoch), ("n", self.times_razed)) if v})
        if self.down:
            out["d"] = sorted(self.down)
        if self.scouted:
            out["c"] = True
        return out

    @classmethod
    def from_dict(cls, data: Any) -> "Stronghold":
        st = cls()
        if not isinstance(data, dict):
            return st
        st.razed_h, st.sab_h = _hours(data, "r", REBUILD_HOURS), _hours(data, "s", SABOTAGE_HOURS)
        st.remuster_h = _hours(data, "m", REMUSTER_HOURS)
        st.epoch, st.times_razed = int(_hours(data, "e", 1e9)), int(_hours(data, "n", 1e9))
        down = data.get("d")
        if isinstance(down, list) and st.remuster_h > 0.0:
            st.down = {i for i in down if isinstance(i, int) and 0 <= i < len(POST_LOCALS)}
        st.scouted = bool(data.get("c", False))
        return st


class Strongholds:
    def __init__(self) -> None:
        self.states: dict[str, Stronghold] = {s.sid: Stronghold() for s in STRONGHOLDS}
        self.notify: Callable[[str, str], None] = lambda what, sid: None     # "sabotaged", "razed", "set_back", "rebuilt"
        self.idle: bool = False
        self.boost: int = 0                  # levels added to every garrison
        self.pace: float = 1.0               # of rebuilding; the Crown's beachhead slows it (`core/crown_invasion.py`)

    # --- what they give the war -----------------------------------------------------------------------------
    def raid_lapses(self, key: str) -> bool:
        """Whether the raid rolled under `key` never sails, for want of a harbour."""
        chance = RAID_LAPSE * self.states["hs_harbour"].loss
        return chance > 0.0 and (zlib.crc32(f"lapse|{key}".encode()) & 0xFFFFFFFF) % 1000 < chance * 1000.0

    def muster(self, *, grand: bool = False) -> float:
        """Strength a new raid sets out with: 1.0 while the foundry and the pens stand."""
        foundry = FOUNDRY_MUSTER_GRAND if grand else FOUNDRY_MUSTER
        return 1.0 - foundry * self.states["hs_foundry"].loss - PENS_MUSTER * self.states["hs_pens"].loss

    @property
    def beasts(self) -> bool:
        """Whether war-beasts march with new raids."""
        return self.states["hs_pens"].standing

    # --- garrisons ------------------------------------------------------------------------------------------
    def roster(self, sid: str) -> tuple[tuple[int, str, Point, int], ...]:
        """`(slot, species, world position, level)` of everyone on their feet at `sid`."""
        spec, st = STRONGHOLD_BY_ID[sid], self.states[sid]
        if st.status == "ruins":
            return ()
        camp = st.status == "camp"
        species, posts = (spec.crew, CREW_LOCALS) if camp else (spec.garrison, POST_LOCALS)
        base = spec.level + self.boost - (2 if camp else SABOTAGED_LEVELS if st.sab_h > 0.0 else 0)
        captain = 4                     # the one by the totem is the strongest
        return tuple(
            (i, sp, local_to_world(spec.site, *posts[i]), base + (2 if i == captain else i % 2))
            for i, sp in enumerate(species) if i not in st.down
        )

    def note_down(self, sid: str, slot: int) -> bool:
        """A member of the garrison died. True when it was the last one."""
        spec, st = STRONGHOLD_BY_ID[sid], self.states[sid]
        if slot in st.down or st.status == "ruins":
            return False
        st.down.add(slot)
        st.remuster_h = REMUSTER_HOURS
        return len(st.down) >= len(spec.crew if st.status == "camp" else spec.garrison)

    def defenders(self, sid: str) -> int:
        return len(self.roster(sid))

    # --- what the player does -------------------------------------------------------------------------------
    def sight(self, px: float, pz: float) -> StrongholdSpec | None:
        """Put the first stronghold newly in view on the map."""
        for s in STRONGHOLDS:
            st = self.states[s.sid]
            if not st.scouted and (s.site.x - px) ** 2 + (s.site.z - pz) ** 2 <= SIGHT_RANGE ** 2:
                st.scouted = True
                return s
        return None

    def can_sabotage(self, sid: str) -> bool:
        return self.states[sid].status == "standing" and self.defenders(sid) > 0

    def sabotage(self, sid: str) -> str:
        """Returns the Chronicle line ("" when there is nothing left to sabotage)."""
        if not self.can_sabotage(sid):
            return ""
        spec = STRONGHOLD_BY_ID[sid]
        self.states[sid].sab_h = SABOTAGE_HOURS
        self.notify("sabotaged", sid)
        return f"You sabotaged the {spec.target} of {spec.title}."

    def can_raze(self, sid: str) -> bool:
        return self.states[sid].standing and self.defenders(sid) == 0

    def raze(self, sid: str) -> str:
        """Burn a fort whose garrison is dead. Returns the Chronicle line ("" when it cannot be done)."""
        if not self.can_raze(sid):
            return ""
        spec, st = STRONGHOLD_BY_ID[sid], self.states[sid]
        st.razed_h, st.sab_h, st.scouted = REBUILD_HOURS, 0.0, True
        st.times_razed += 1
        st.new_garrison()
        self.notify("razed", sid)
        return f"You razed {spec.title}. {spec.razed}"

    def set_back(self, sid: str) -> str:
        """The building crew is dead: the work starts over. Returns the Chronicle line."""
        st = self.states[sid]
        if st.status != "camp":
            return ""
        st.razed_h = REBUILD_HOURS
        st.new_garrison()
        self.notify("set_back", sid)
        return f"You drove off the crew rebuilding {STRONGHOLD_BY_ID[sid].site.name}. The Host must start again."

    def scatter(self) -> None:
        """The warlord is dead: every stronghold is left in ruins, and nobody rebuilds it (`idle`)."""
        for st in self.states.values():
            st.razed_h, st.sab_h = REBUILD_HOURS, 0.0
            st.new_garrison()
        self.idle = True

    def rise(self) -> None:
        """A new warlord: building crews are at work in every stronghold."""
        for st in self.states.values():
            st.razed_h, st.sab_h = CAMP_HOURS, 0.0
            st.new_garrison()
        self.idle = False

    # --- time -----------------------------------------------------------------------------------------------
    def step_hour(self) -> list[str]:
        """One hour passes. Returns Chronicle lines for forts that were finished."""
        lines: list[str] = []
        if self.idle:
            return lines
        slow = NO_SEAT_RATE if not self.states["hs_seat"].standing else 1.0
        for s in STRONGHOLDS:
            st = self.states[s.sid]
            st.sab_h = max(0.0, st.sab_h - 1.0)
            if st.remuster_h > 0.0:
                st.remuster_h = max(0.0, st.remuster_h - 1.0)
                if st.remuster_h <= 0.0:
                    st.down.clear()
            if st.standing:
                continue
            was = st.status
            st.razed_h = max(0.0, st.razed_h - self.pace * (1.0 if s.sid == "hs_seat" else slow))
            if st.status != was:
                st.new_garrison()
            if st.standing:
                self.notify("rebuilt", s.sid)
                lines.append(f"The Host has raised {s.site.name} again on the Far Shore.")
        return lines

    def hours_to_rebuild(self, sid: str) -> int:
        """Hours until `sid` stands again, allowing for the seat coming back first."""
        left = self.states[sid].razed_h
        seat = 0.0 if sid == "hs_seat" else self.states["hs_seat"].razed_h
        return math.ceil((left / NO_SEAT_RATE if left <= seat * NO_SEAT_RATE else left + seat * (1.0 - NO_SEAT_RATE)) / self.pace)

    # --- telling it -----------------------------------------------------------------------------------------
    def visual_snapshot(self) -> dict[str, tuple[str, str, int]]:
        """`{site id: (stage, "", tier)}`, as `FrontierOutpostsSim.visual_snapshot` gives for the mainland forts."""
        out: dict[str, tuple[str, str, int]] = {}
        for sid, st in self.states.items():
            stage, tier = {"ruins": ("sacked", 1), "camp": ("raider_camp", CAMP_TIER)}.get(st.status, ("raider_camp", 5))
            out[sid] = (stage, "", tier)
        return out

    def status_text(self, sid: str) -> str:
        st = self.states[sid]
        if self.idle:
            return "Abandoned since the warlord fell."
        if st.status == "ruins":
            return f"Razed. Rebuilt in about {self.hours_to_rebuild(sid)}h."
        if st.status == "camp":
            return f"The Host is rebuilding it: about {self.hours_to_rebuild(sid)}h left."
        return (f"Sabotaged for another {math.ceil(st.sab_h)}h. " if st.sab_h > 0.0 else "") + self.garrison_text(sid)

    def garrison_text(self, sid: str) -> str:
        roster = self.roster(sid)
        if not roster:
            return "Nobody is left to defend it."
        return f"{len(roster)} of {len(STRONGHOLD_BY_ID[sid].garrison)} defenders, level {min(r[3] for r in roster)} and up."

    def map_rows(self) -> list[tuple[str, str, str, str]]:
        """`(name, note, detail, status)` for the Far Shore map's panel: the strongholds the player has found."""
        rows = []
        for s in STRONGHOLDS:
            st = self.states[s.sid]
            if not st.scouted:
                continue
            note = {"standing": "Standing", "sabotaged": f"Sabotaged, {math.ceil(st.sab_h)}h",
                    "camp": "Rebuilding", "ruins": "Razed"}[st.status]
            if self.idle:
                rows.append((s.site.name, "Abandoned", "Empty since the warlord fell.", "ruins"))
                continue
            detail = self.garrison_text(s.sid) if st.standing else f"Stands again in about {self.hours_to_rebuild(s.sid)}h."
            rows.append((s.site.name, note, detail, st.status))
        return rows

    def rows(self) -> list[tuple[str, str]]:
        """`(headline, detail)` for the castle's Defence tab: the strongholds the player has found."""
        found = [s for s in STRONGHOLDS if self.states[s.sid].scouted]
        rows = [(s.title, self.status_text(s.sid) + ("" if self.idle else f" {s.gives}")) for s in found]
        hidden = len(STRONGHOLDS) - len(found)
        if hidden:
            rows.append((f"{hidden} stronghold{'s' if hidden != 1 else ''} of the Host not yet found",
                         "They stand somewhere on the Far Shore. Navigator Orlan sails there."))
        return rows

    def rumor(self, pick: int) -> str:
        """Something heard about a stronghold in trouble, or about one that is not."""
        hurt = [s for s in STRONGHOLDS if self.states[s.sid].loss > 0.0]
        if hurt:
            s = hurt[pick % len(hurt)]
            what = "burned down" if not self.states[s.sid].standing else "sabotaged"
            return f"word from across the sea is that someone {what} {s.title}"
        s = STRONGHOLDS[pick % len(STRONGHOLDS)]
        return f"sailors swear they saw {s.title}, on the Far Shore"

    def to_dict(self) -> dict[str, Any]:
        return {sid: d for sid, st in self.states.items() if (d := st.to_dict())}

    @classmethod
    def from_dict(cls, data: Any) -> "Strongholds":
        out = cls()
        if isinstance(data, dict):
            for sid in out.states:
                out.states[sid] = Stronghold.from_dict(data.get(sid))
        return out
