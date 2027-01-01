"""The tide of the war with the Host: one front that every battle moves, a way to win, a peace, and the next warlord (engine-free).

`WarTide` is `HostWar.tide` (saved under `"host"` -> `"td"`), stepped once an in-game hour.

- **Front** (`front`, -100 the Host's .. +100 the Crown's): raids, strongholds, the landing, the beachhead and the castle
  all call `move`. It drifts back to the middle on its own. Crossing a line of `PHASES` is news.
- **What it does**: only ever helps. From `PRESSING` on, raids set out a little weaker, but only once the player has carried
  the war across the sea (`HostWar.stirred`), so the mainland war is as it was for everyone else. Below `LOSING` the castle
  pays more into the war chest.
- **Victory**: at `REELING` the army at the beachhead can march on the Hollow Throne (`Invasion.can_march`). If it wins,
  `win` ends the war: every stronghold lies empty, no fleet sails and nothing marches on the beachhead or the castle.
- **Peace** (`peace_h`): `PEACE_HOURS`, with a warning `RESTLESS_HOURS` before the end. Raiders who already live on the
  mainland still try a fort now and then (`lapses`).
- **Warlords** (`WARLORDS`): the next one raises the strongholds again from camps. Each leads a band of their own and leans
  on one stronghold: razing it counts double against them at the throne. Each is a little stronger than the last, in the
  battles overseas only.

Never toasts. `news` is drained into the Chronicle by `FrontierOutpostsSim`.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from typing import Any

from core.frontier_outposts_site import OutpostSiteSpec
from world.farshore_data import CAIRN_POS

LOSING, PRESSING, REELING = -30.0, 30.0, 60.0
PHASE_SLACK: float = 6.0                 # how far back over a line the front must go before the mood changes again
DRIFT: float = 0.04                      # an hour, back to the middle
PEACE_HOURS: float = 360.0
RESTLESS_HOURS: float = 72.0
PEACE_LAPSE: float = 0.80                # chance that a raid on a fort never comes during the peace
LEVY: float = 1.5                        # the castle's grants while the war goes badly
RAID_EASE: tuple[float, float] = (0.05, 0.10)     # strength a raid lacks from `PRESSING`, and from `REELING`

# How far each deed moves the front
RAID_HELD, RAID_LOST, FORCE_TURNED = 2.5, -3.5, 4.0       # raids that came by sea; a Grand Siege counts double
SABOTAGED, RAZED, RAZED_SEAT, SET_BACK, REBUILT = 3.0, 8.0, 12.0, 3.0, -3.0
LANDED, LANDING_LOST, BEACHHEAD_HELD, BEACHHEAD_LOST = 15.0, -6.0, 6.0, -15.0
CASTLE_HELD, CASTLE_BURNED, THRONE_LOST = 5.0, -6.0, -20.0

CAIRN_ID: str = "warlord_cairn"          # on the strand: one captured banner for each warlord who fell
CAIRN: OutpostSiteSpec = OutpostSiteSpec(
    site_id=CAIRN_ID, name="Warlords' Cairn", x=CAIRN_POS[0], z=CAIRN_POS[1], rot_deg=0.0, primary_biome="farshore",
    linked_biomes=(), caravan_route_ids=(), raider_species=("orc",), garrison_bands=(),
)
CAIRN_BANNERS: int = 5

PHASES: tuple[tuple[str, str], ...] = (
    ("The Host has the upper hand", "The war against the Host is going badly. The King is sending all the coin he has to the war chest."),
    ("The front holds", "Neither the Crown nor the Host has the upper hand."),
    ("The Crown is pressing the Host", "The war is turning. The Crown is pressing the Host."),
    ("The Host is reeling", "The Host is reeling. An army at Wyrmwatch could march on the Hollow Throne itself."),
)


@dataclass(frozen=True)
class Warlord:
    wid: str
    name: str
    title: str
    leans_on: str                        # the stronghold whose loss hurts them most
    way: str                             # how they make war
    band: tuple[str, ...]                # regiments in battles overseas; () is the Host's usual mix

    @property
    def full(self) -> str:
        return f"{self.name} {self.title}"


WARLORDS: tuple[Warlord, ...] = (
    Warlord("gorrak", "Gorrak", "Tidebreaker", "hs_harbour", "He trusts in his ships.", ()),
    Warlord("vhessa", "Vhessa", "Cinderhand", "hs_foundry", "She trusts in fire and siege gear.",
            ("keep_sapper", "orc", "ogre_mage", "pirate", "banner_shaman", "orc", "goblin")),
    Warlord("skarra", "Skarra", "Beastcaller", "hs_pens", "She trusts in the jungle's beasts.",
            ("raptor", "orc", "raptor", "ogre", "banner_shaman", "goblin", "pirate")),
    Warlord("urzog", "Urzog", "the Hollow King", "hs_seat", "He trusts in his throne and the ogres around it.",
            ("ogre", "orc", "goblin", "ogre_mage", "banner_shaman", "orc", "pirate")),
)
WARLORD_BY_ID: dict[str, Warlord] = {w.wid: w for w in WARLORDS}


def _num(data: dict[str, Any], key: str, lo: float, hi: float) -> float:
    try:
        v = float(data.get(key, 0.0))
    except (TypeError, ValueError):
        return 0.0
    return max(lo, min(hi, v)) if math.isfinite(v) else 0.0


class WarTide:
    def __init__(self) -> None:
        self.front: float = 0.0
        self.phase: int = 1                  # index into `PHASES`, as last announced
        self.peace_h: float = 0.0            # hours of peace left
        self.fallen: list[str] = []          # warlords beaten, in order
        self.warlord_id: str = WARLORDS[0].wid
        self.news: list[str] = []            # lines for the Chronicle, drained every hour

    # --- queries --------------------------------------------------------------------------------------------
    @property
    def peace(self) -> bool:
        return self.peace_h > 0.0

    @property
    def warlord(self) -> Warlord:
        """Who leads the Host; during the peace, who led it last."""
        return WARLORD_BY_ID[self.warlord_id]

    @property
    def rank(self) -> int:
        """How many warlords came before this one, as far as it makes them stronger."""
        return min(3, len(self.fallen))

    @property
    def peace_day(self) -> int:
        return 1 + int((PEACE_HOURS - self.peace_h) // 24.0)

    def raid_ease(self) -> float:
        """Strength a new raid lacks because the Host is hard pressed."""
        return RAID_EASE[1] if self.front >= REELING else RAID_EASE[0] if self.front >= PRESSING else 0.0

    def levy(self) -> float:
        """Multiplies the castle's grants to the war chest."""
        return LEVY if self.front <= LOSING and not self.peace else 1.0

    def lapses(self, key: str) -> bool:
        """Whether the raid rolled under `key` never comes, because of the peace."""
        return self.peace and (zlib.crc32(f"peace|{key}".encode()) & 0xFFFFFFFF) % 1000 < PEACE_LAPSE * 1000.0

    # --- what happens to it ---------------------------------------------------------------------------------
    def move(self, points: float) -> None:
        """A battle or deed moved the front. Nothing moves it during the peace."""
        if not self.peace:
            self.front = max(-100.0, min(100.0, self.front + points))

    def win(self) -> None:
        """The warlord is dead and the Host scatters."""
        self.fallen.append(self.warlord_id)
        self.front, self.phase, self.peace_h = 100.0, 3, PEACE_HOURS

    def _phase_now(self) -> int:
        """The phase the front is in, given the one it was in."""
        lines, phase = (LOSING, PRESSING, REELING), self.phase
        while phase < 3 and self.front >= lines[phase] + (PHASE_SLACK if phase == 0 else 0.0):
            phase += 1
        while phase > 0 and self.front < lines[phase - 1] - (PHASE_SLACK if phase > 1 else 0.0):
            phase -= 1
        return phase

    def _rise(self, seed: int) -> None:
        """The peace is over: somebody new leads the Host."""
        others = [w for w in WARLORDS if w.wid != self.warlord_id]
        fresh = [w for w in others if w.wid not in self.fallen] or others
        self.warlord_id = fresh[(zlib.crc32(f"warlord|{seed}|{len(self.fallen)}".encode()) & 0xFFFFFFFF) % len(fresh)].wid
        self.front, self.phase = 0.0, 1
        w = self.warlord
        self.news.append(f"{w.full} has taken the Hollow Throne. {w.way} The peace is over, and the Host is building again.")

    def step_hour(self, seed: int, *, known: bool) -> bool:
        """One hour passes. True in the hour a new warlord rises."""
        if self.peace:
            before, self.peace_h = self.peace_h, max(0.0, self.peace_h - 1.0)
            if before > RESTLESS_HOURS >= self.peace_h:
                self.news.append("Fires have been seen on the Far Shore. Somebody is gathering what is left of the Host.")
            if not self.peace:
                self._rise(seed)
                return True
            return False
        self.front -= math.copysign(min(abs(self.front), DRIFT), self.front)
        phase = self._phase_now()
        if phase != self.phase:
            self.phase = phase
            if known:
                self.news.append(PHASES[phase][1])
        return False

    # --- telling it -----------------------------------------------------------------------------------------
    def headline(self) -> str:
        return f"Peace, day {self.peace_day}" if self.peace else PHASES[self._phase_now()][0]

    def row(self) -> tuple[str, str]:
        """`(headline, detail)` for the castle window."""
        from core.host_strongholds import STRONGHOLD_BY_ID

        w = self.warlord
        if self.peace:
            tail = " Fires have been seen on the Far Shore." if self.peace_h <= RESTLESS_HOURS else ""
            return f"{self.headline()}. {w.full} is dead", f"The Host is scattered. No fleet sails from the Far Shore.{tail}"
        lean = STRONGHOLD_BY_ID[w.leans_on].site.name
        return f"{self.headline()} ({self.front:+.0f})", f"{w.full} leads the Host and leans on {lean}. {w.way}"

    def rumor(self) -> str:
        w = self.warlord
        if self.peace:
            if self.peace_h <= RESTLESS_HOURS:
                return "fishermen have seen fires along the Far Shore again, and nobody knows whose they are"
            return f"{w.full} is dead and the black ships are gone, so the coast sleeps with its doors open"
        mood = ("is winning this war", "will not give an inch", "is losing ground", "is cornered")[self._phase_now()]
        return f"sailors say {w.full}, who leads the Host, {mood}"

    # --- persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if abs(self.front) >= 0.005:
            out["f"] = round(self.front, 2)
        if self.phase != 1:
            out["p"] = self.phase
        if self.peace:
            out["h"] = round(self.peace_h, 2)
        if self.fallen:
            out["x"] = list(self.fallen)
        if self.warlord_id != WARLORDS[0].wid:
            out["w"] = self.warlord_id
        if self.news:
            out["n"] = list(self.news)
        return out

    @classmethod
    def from_dict(cls, data: Any) -> "WarTide":
        t = cls()
        if not isinstance(data, dict):
            return t
        t.front, t.peace_h = _num(data, "f", -100.0, 100.0), _num(data, "h", 0.0, PEACE_HOURS)
        t.phase = int(_num(data, "p", 0, 3)) if "p" in data else 1
        fallen, news = data.get("x"), data.get("n")
        t.fallen = [w for w in fallen if isinstance(w, str) and w in WARLORD_BY_ID] if isinstance(fallen, list) else []
        t.news = [str(n) for n in news][:6] if isinstance(news, list) else []
        who = data.get("w")
        t.warlord_id = who if isinstance(who, str) and who in WARLORD_BY_ID else WARLORDS[0].wid
        return t
