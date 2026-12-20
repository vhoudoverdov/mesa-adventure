"""Blood Moon: a rare red-sky night when the restless dead drift across the open country (zero-GPU clock sim).

Not a boss event, so it lives beside (not inside) `core/world_events.py`: no recruiting, party or HP pool. It owns
only a *calendar* (every ``MIN_GAP_NIGHTS``..``MAX_GAP_NIGHTS`` nights a dusk turns red), the sky ``intensity`` the
renderer reads, and a gentle stream of ``SpawnRequest``s that `main.py` turns into a few ephemeral overworld undead
(skeletons, mummies, ghosts, mages) around the player.

Rules that keep it cheap and fair:

* Nothing is pre-spawned. While the moon is up, every ``ATTEMPT_HOURS`` of game time one roll (``PROC_CHANCE``) may
  yield a pack of 1-3; `main.py` caps the live total (``MAX_LIVE``) and only places them on a ring near the player (or
  near a visible named explorer, who then fights them: `MMOSimulator.update_skirmishes`).
* Spawns carry the ``bloodmoon~`` id prefix: they are never in `WorldData`'s saved set and never feed the ecology
  respawn tickets (`core/ecology.py` `sync_kills` skips the prefix). They vanish at dawn or when left far behind.
* Their level follows the *local band* (`local_level_band`): the levels of the wild monsters around the spawn point.
* Every roll is `crc32`-seeded per night serial + attempt, so a reload cannot re-roll a night. Only the calendar is
  persisted (a handful of numbers); live monsters are not.
* Nothing is toasted except the dusk/dawn system line; the Chronicle gets one line per night.
"""
from __future__ import annotations

import math
import random
import zlib
from dataclasses import dataclass
from typing import Any, Iterable

from core.explorer_roster import WANDERER_HANDLES

DUSK_HOUR: float = 18.0           # the night window (and the first chance of a blood moon) opens here
DAWN_HOUR: float = 6.0
RAMP_IN_END: float = 19.5         # the sky is fully red from here...
RAMP_OUT_START: float = 4.5       # ...until here, then fades back toward dawn
MIN_GAP_NIGHTS: int = 8
MAX_GAP_NIGHTS: int = 14
FIRST_GAP_NIGHTS: tuple[int, int] = (3, 9)

ATTEMPT_HOURS: float = 0.25       # one spawn roll per quarter game-hour of moonlight (~17 s at LIVE speed)
PROC_CHANCE: float = 0.22
MIN_SPAWN_INTENSITY: float = 0.5  # no spawns while the red is still fading in/out
MAX_LIVE: int = 8                 # live blood-moon undead at once (memory cap)
PACK_COUNTS: tuple[tuple[int, float], ...] = ((1, 0.60), (2, 0.28), (3, 0.12))
SPECIES_WEIGHTS: tuple[tuple[str, float], ...] = (
    ("skeleton", 5.0), ("mummy", 2.0), ("ghost", 2.0), ("mage", 1.0),
)
SPAWN_ID_PREFIX: str = "bloodmoon~"
RING_MIN: float = 26.0            # spawn ring around the player: outside the normal view, inside streaming range
RING_MAX: float = 42.0
NEAR_EXPLORER_CHANCE: float = 0.40  # share of packs that rise near a visible named explorer
DESPAWN_RADIUS: float = 95.0      # left this far behind -> quietly removed
SAFE_TOWN_RADIUS: float = 58.0    # no spawns this close to Crownwatch

DUSK_RGB: tuple[int, int, int] = (255, 96, 84)
DUSK_LINE = "The moon has risen blood-red. The dead are stirring across the open country tonight."
DAWN_LINE = "The red moon sets, and the restless dead sink back into the earth."
CHRONICLE_RISE = "A blood moon rose over the realm; the dead walked the open country until dawn."
REACT_DUSK: tuple[str, ...] = (
    "That moon is the colour of a fresh wound. Keep your blade close.",
    "Red moon. Bones will be walking out here tonight - stay sharp.",
    "Not a night for fishing. Something is climbing out of the ground.",
    "Blood moon... I'll keep my back to a wall and my eyes on the dark.",
    "Did the sky just turn red? Everyone arm up.",
)
REACT_DAWN: tuple[str, ...] = (
    "Dawn at last. Count your limbs, everyone.",
    "Sun's up. The dead have gone back where they belong.",
    "Survived another red moon. I'll sleep well today.",
)


def _seeded(*parts: Any) -> random.Random:
    return random.Random(zlib.crc32("|".join(str(p) for p in parts).encode()))


def is_night(tod: float) -> bool:
    h = tod % 24.0
    return h >= DUSK_HOUR or h < DAWN_HOUR


def _smooth(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def moon_intensity(tod: float) -> float:
    """0..1 redness of a blood-moon night at `tod` (eases in after dusk, holds, eases out toward dawn)."""
    h = tod % 24.0
    if h >= DUSK_HOUR:
        return _smooth((h - DUSK_HOUR) / (RAMP_IN_END - DUSK_HOUR))
    if h < RAMP_OUT_START:
        return 1.0
    if h < DAWN_HOUR:
        return _smooth((DAWN_HOUR - h) / (DAWN_HOUR - RAMP_OUT_START))
    return 0.0


@dataclass(frozen=True)
class SpawnRequest:
    """One roll's result: a pack of undead for `main.py` to place (positions need the live world)."""

    serial: int
    attempt: int
    species: tuple[str, ...]
    angle_deg: float
    dist: float
    near_explorer: bool
    level_roll: float          # 0..1 -> position inside the local level band

    def monster_id(self, i: int) -> str:
        return f"{SPAWN_ID_PREFIX}{self.serial}_{self.attempt}_{i}"


def is_blood_moon_monster(m: Any) -> bool:
    return str(getattr(m, "id", "")).startswith(SPAWN_ID_PREFIX)


def local_level_band(monsters: Iterable[Any], x: float, z: float, radius: float = 80.0) -> tuple[int, int] | None:
    """Min/max level of the wild, hostile-able monsters near (x, z); None when nothing comparable is around."""
    lo = hi = None
    r2 = radius * radius
    for m in monsters:
        if getattr(m, "removed", False) or not getattr(m, "alive", True) or is_blood_moon_monster(m):
            continue
        if getattr(m, "family", "") in ("critter", "destructible") or getattr(m, "is_player_ally", False):
            continue
        if str(getattr(m, "id", "")).startswith("world_boss") or getattr(m, "species_id", "") == "loot_chest":
            continue
        dx, dz = getattr(m, "x", 0.0) - x, getattr(m, "z", 0.0) - z
        if dx * dx + dz * dz > r2:
            continue
        lvl = int(getattr(m, "level", 0) or 0)
        if lvl <= 0:
            continue
        lo = lvl if lo is None else min(lo, lvl)
        hi = lvl if hi is None else max(hi, lvl)
    return None if lo is None or hi is None else (lo, hi)


def pick_level(band: tuple[int, int] | None, roll: float) -> int | None:
    """A level inside the local band (None = keep the species' own base level)."""
    if band is None:
        return None
    lo, hi = band
    return lo + min(hi - lo, int(max(0.0, min(0.9999, roll)) * (hi - lo + 1)))


class BloodMoonSim:
    """Calendar + spawn-roll clock. `update(tod, dt_game_hours)` is called every frame the clock advances."""

    def __init__(self, rng: random.Random | None = None, roster: tuple[str, ...] = WANDERER_HANDLES) -> None:
        self.rng: random.Random = rng if rng is not None else random.Random(2718281)
        self.roster: tuple[str, ...] = tuple(roster)
        self.serial: int = 0
        self.active: bool = False
        self.nights_until: int = self.rng.randint(*FIRST_GAP_NIGHTS)
        self.attempt: int = 0
        self.total_nights: int = 0
        self.total_packs: int = 0
        self._accum: float = 0.0
        self._day_seen: bool = False      # a full day has been seen since the last night (never saved)
        self._tod: float = 12.0
        self._chronicle: list[tuple[str, str]] = []
        self._chat: list[tuple[str, str, str]] = []  # (kind "system"|"say", handle, text)

    # ------------------------------------------------------------------ queries
    @property
    def intensity(self) -> float:
        """Sky redness 0..1 (0 whenever no blood moon is up)."""
        return moon_intensity(self._tod) if self.active else 0.0

    def pop_chronicle(self) -> list[tuple[str, str]]:
        out, self._chronicle = self._chronicle, []
        return out

    def pop_chat(self) -> list[tuple[str, str, str]]:
        out, self._chat = self._chat, []
        return out

    # ------------------------------------------------------------------ clock
    def update(self, tod: float, dt_game_hours: float) -> list[SpawnRequest]:
        """Advance with the world clock; returns the pack(s) rolled this call (usually none)."""
        self._tod = tod % 24.0
        if not is_night(self._tod):
            self._day_seen = True
            if self.active:
                self._end()
            return []
        if not self.active and self._day_seen:
            self._day_seen = False
            self.nights_until -= 1
            if self.nights_until <= 0:
                self._begin()
        if not self.active:
            return []
        self._accum += max(0.0, float(dt_game_hours))
        out: list[SpawnRequest] = []
        steps = 0
        while self._accum >= ATTEMPT_HOURS and steps < 4:
            self._accum -= ATTEMPT_HOURS
            steps += 1
            if moon_intensity(self._tod) < MIN_SPAWN_INTENSITY:
                continue
            self.attempt += 1
            rng = _seeded("bloodmoon", self.serial, self.attempt)
            if rng.random() < PROC_CHANCE:
                out.append(self._make_request(rng))
        self._accum = min(self._accum, ATTEMPT_HOURS)
        return out

    def note_spawned(self, n_packs: int = 1) -> None:
        self.total_packs += max(0, int(n_packs))

    # ------------------------------------------------------------------ lifecycle
    def _gap(self, serial: int) -> int:
        return MIN_GAP_NIGHTS + zlib.crc32(f"bloodmoon|gap|{serial}".encode()) % (MAX_GAP_NIGHTS - MIN_GAP_NIGHTS + 1)

    def _begin(self) -> None:
        self.serial += 1
        self.total_nights += 1
        self.active = True
        self.attempt = 0
        self._accum = 0.0
        self._chat.append(("system", "", DUSK_LINE))
        self._chronicle.append(("world", CHRONICLE_RISE))
        self._react(REACT_DUSK, "dusk", 2)

    def _end(self) -> None:
        self.active = False
        self.nights_until = self._gap(self.serial)
        self._accum = 0.0
        self._chat.append(("system", "", DAWN_LINE))
        self._react(REACT_DAWN, "dawn", 1)

    def _react(self, lines: tuple[str, ...], tag: str, n: int) -> None:
        if not self.roster:
            return
        rng = _seeded("bloodmoon", self.serial, tag)
        for handle in rng.sample(list(self.roster), min(n, len(self.roster))):
            self._chat.append(("say", handle, rng.choice(lines)))

    def _make_request(self, rng: random.Random) -> SpawnRequest:
        r = rng.random()
        count = PACK_COUNTS[-1][0]
        acc = 0.0
        for n, w in PACK_COUNTS:
            acc += w
            if r < acc:
                count = n
                break
        names = [s for s, _ in SPECIES_WEIGHTS]
        weights = [w for _, w in SPECIES_WEIGHTS]
        species = tuple(rng.choices(names, weights=weights, k=count))
        return SpawnRequest(
            serial=self.serial,
            attempt=self.attempt,
            species=species,
            angle_deg=rng.uniform(0.0, 360.0),
            dist=rng.uniform(RING_MIN, RING_MAX),
            near_explorer=rng.random() < NEAR_EXPLORER_CHANCE,
            level_roll=rng.random(),
        )

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict[str, Any]:
        return {
            "serial": self.serial,
            "active": self.active,
            "nights_until": self.nights_until,
            "attempt": self.attempt,
            "total_nights": self.total_nights,
            "total_packs": self.total_packs,
            "day_seen": bool(self._day_seen),
            "accum": round(float(self._accum), 4),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            serial = max(0, int(data.get("serial", self.serial)))
            active = bool(data.get("active", False))
            nights_until = max(0, int(data.get("nights_until", self.nights_until)))
            attempt = max(0, int(data.get("attempt", 0)))
            total_nights = max(0, int(data.get("total_nights", 0)))
            total_packs = max(0, int(data.get("total_packs", 0)))
            raw_acc = data.get("accum", 0.0)
            accum = max(0.0, float(raw_acc)) if isinstance(raw_acc, (int, float)) and not isinstance(raw_acc, bool) else 0.0
            day_seen = bool(data.get("day_seen", False))
        except (TypeError, ValueError):
            return
        self.serial = serial
        self.active = active
        self.nights_until = nights_until
        self.attempt = attempt
        self.total_nights = total_nights
        self.total_packs = total_packs
        self._accum = accum
        self._day_seen = day_seen
