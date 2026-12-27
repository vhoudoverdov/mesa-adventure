"""Calendar-Driven Civic & Seasonal Festivals (zero-GPU, engine-independent).

Runs four 2-day non-combat seasonal gatherings tied to `WorldCalendar` (`DAYS_PER_YEAR = 100`):
  - Days 10–11 (Spring): **Spring Planting Faire** (herbs & elixirs demand bump, Pinecrest Inn hearth bustle)
  - Days 35–36 (Summer): **Midsummer Angler's Moot** (fish demand bump, fishing enthusiasm)
  - Days 60–61 (Autumn): **Autumn Harvest Faire** (ale/food/charms demand bump, higher tavern stakes)
  - Days 85–86 (Winter): **Midwinter Hearth Night** (hearth ale/stew demand bump, warm tavern mood)

Chronicles opening silently (zero toast spam per the emergence silence rule) and surfaces via
NPC `#festival_rumor#` remarks, gentle `MarketSim` demand nudges, and tavern stake bonuses.

Persisted by `EmergenceManager` under `"festivals"`.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FestivalSpec:
    festival_id: str
    name: str
    season: str
    start_day: int          # day-of-year (0..99)
    duration_days: int
    demand_goods: tuple[str, ...]
    tavern_stake_mult: float
    rumor: str


FESTIVAL_SPECS: tuple[FestivalSpec, ...] = (
    FestivalSpec(
        "spring_planting",
        "Spring Planting Faire",
        "spring",
        10,
        2,
        ("herbs", "elixirs"),
        1.25,
        "Crownwatch and Pinecrest are celebrating the Spring Planting Faire — apothecaries are buying herbs briskly",
    ),
    FestivalSpec(
        "midsummer_anglers",
        "Midsummer Angler's Moot",
        "summer",
        35,
        2,
        ("fish", "ale"),
        1.35,
        "anglers are gathering for the Midsummer Angler's Moot — fresh fish and tavern wagers are running hot",
    ),
    FestivalSpec(
        "autumn_harvest",
        "Autumn Harvest Faire",
        "autumn",
        60,
        2,
        ("fish", "herbs", "charms"),
        1.50,
        "lanterns are up for the Autumn Harvest Faire — market stalls and tavern tables are packed",
    ),
    FestivalSpec(
        "midwinter_hearth",
        "Midwinter Hearth Night",
        "winter",
        85,
        2,
        ("herbs", "elixirs", "charms", "wood"),
        1.40,
        "everyone is crowding around Pinecrest's fire for Midwinter Hearth Night — spiced tea and dice are flying",
    ),
)
FESTIVAL_BY_ID: dict[str, FestivalSpec] = {f.festival_id: f for f in FESTIVAL_SPECS}


class FestivalSim:
    """Evaluates active seasonal festivals from `WorldCalendar` and applies subtle economy/tavern nudges."""

    def __init__(self) -> None:
        self.active_festival_id: str = ""
        self._last_announced_key: str = ""  # "<year>:<festival_id>"

    def active_festival(self) -> FestivalSpec | None:
        return FESTIVAL_BY_ID.get(self.active_festival_id)

    def tavern_stake_multiplier(self) -> float:
        spec = self.active_festival()
        return spec.tavern_stake_mult if spec is not None else 1.0

    def festival_for_day(self, day_of_year: int) -> FestivalSpec | None:
        d = int(day_of_year) % 100
        for spec in FESTIVAL_SPECS:
            if spec.start_day <= d < spec.start_day + spec.duration_days:
                return spec
        return None

    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        calendar: Any | None = None,
        market: Any | None = None,
    ) -> list[str]:
        """Update active festival from `calendar` and apply gentle market demand nudges. Returns Chronicle lines."""
        if dt_game_hours <= 0.0 or calendar is None:
            return []
        day = int(getattr(calendar, "day", 0))
        year = int(getattr(calendar, "year", 0))
        spec = self.festival_for_day(day)
        lines: list[str] = []
        if spec is None:
            self.active_festival_id = ""
            return []

        self.active_festival_id = spec.festival_id
        key = f"{year}:{spec.festival_id}"
        if key != self._last_announced_key:
            self._last_announced_key = key
            lines.append(f"The {spec.name} has begun across the realm!")

        # Gentle festival demand draw on `MarketSim` stocks (capped so it never breaks price bounds)
        if market is not None and hasattr(market, "goods"):
            draw = min(0.35, 0.05 * float(dt_game_hours))
            for good in spec.demand_goods:
                g = market.goods.get(good)
                if g is not None and hasattr(g, "stock"):
                    g.stock = max(2.0, float(g.stock) - draw)
        return lines

    def sample_rumor(self, rng: random.Random | None = None, *, calendar: Any | None = None) -> str | None:
        spec = self.active_festival()
        if spec is not None:
            return spec.rumor
        if calendar is not None:
            day = int(getattr(calendar, "day", 0)) % 100
            for f in FESTIVAL_SPECS:
                diff = (f.start_day - day) % 100
                if 1 <= diff <= 4:
                    return f"folk are already hanging ribbons for the {f.name} in {diff} days"
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active_festival_id,
            "announced": self._last_announced_key,
        }

    def load_dict(self, data: Any) -> None:
        self.active_festival_id = ""
        self._last_announced_key = ""
        if not isinstance(data, dict):
            return
        aid = str(data.get("active", ""))
        self.active_festival_id = aid if aid in FESTIVAL_BY_ID else ""
        self._last_announced_key = str(data.get("announced", ""))
