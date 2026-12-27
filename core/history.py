"""World Calendar (saved across restarts; Year 0, Day 0; 100 days/year; 24 hours/day) and World History Chronicle.

Catalogs emergent actions across the realm — explorer travel, inn stays & games,
gathering milestones, trades, quests, and regional world shifts — so players can
read the living history of their session inside the Crownwatch Library.
"""
from __future__ import annotations

from dataclasses import dataclass

DAYS_PER_YEAR: int = 100
HOURS_PER_DAY: float = 24.0
MAX_HISTORY_ENTRIES: int = 300
# Major entries (importance > 0) are also kept here so routine inn/travel lines cannot push them out.
MAX_MAJOR_ENTRIES: int = 120

HISTORY_CATEGORIES: tuple[str, ...] = ("all", "travel", "inn", "gathering", "world", "economy")

# Price histogram: one point per `PRICE_SAMPLE_HOURS` game hours, newest `MAX_PRICE_SAMPLES` kept (~12 days).
PRICE_SAMPLE_HOURS: float = 3.0
MAX_PRICE_SAMPLES: int = 96
# Chart series -> `core.market` goods averaged into one live price index (1.0 = fair value).
PRICE_GROUPS: dict[str, tuple[str, ...]] = {
    "fish": ("fish",),
    "herbs": ("herbs",),
    "hides": ("hides",),
    "wood": ("wood",),
    "food": ("meals",),
    "potions": ("tonics", "elixirs"),
    "ore": ("ore",),
}

# Four equal seasons per 100-day year (25 days each): Day 0 is the first morning of spring.
SEASONS: tuple[str, ...] = ("spring", "summer", "autumn", "winter")
DAYS_PER_SEASON: int = DAYS_PER_YEAR // len(SEASONS)


def season_index_for_day(day: int) -> int:
    """Index into `SEASONS` for a day-of-year (wraps, so any int is safe)."""
    return (int(day) % DAYS_PER_YEAR) // DAYS_PER_SEASON


def season_for_day(day: int) -> str:
    return SEASONS[season_index_for_day(day)]


def format_hour_hm(hour: float) -> str:
    """Format an hour in [0, 24) as HH:MM."""
    h_mod = float(hour) % HOURS_PER_DAY
    hh = int(h_mod)
    mm = int((h_mod - hh) * 60.0)
    return f"{hh:02d}:{mm:02d}"


@dataclass
class WorldCalendar:
    """Simple realm calendar starting at Year 0, Day 0 (100 days/year, 24h/day)."""

    year: int = 0
    day: int = 0
    hour: float = 17.5

    def advance_hours(self, dt_hours: float) -> None:
        """Advance calendar by `dt_hours`, rolling over days at 24:00 and years at Day 100."""
        if dt_hours <= 0.0:
            return
        total_h = self.hour + float(dt_hours)
        days_passed = int(total_h // HOURS_PER_DAY)
        self.hour = total_h - days_passed * HOURS_PER_DAY
        if days_passed > 0:
            total_days = self.day + days_passed
            years_passed = total_days // DAYS_PER_YEAR
            self.day = total_days % DAYS_PER_YEAR
            self.year += years_passed

    @property
    def total_hours(self) -> float:
        """Game hours since Year 0, Day 0, 00:00."""
        return (self.year * DAYS_PER_YEAR + self.day) * HOURS_PER_DAY + self.hour

    def sync_hour(self, new_hour: float) -> None:
        """Snap the current time-of-day hour without altering year/day (e.g. manual clock jump)."""
        self.hour = float(new_hour) % HOURS_PER_DAY

    @property
    def season(self) -> str:
        """Current season name (`core.ecology` and the market key their supply off this)."""
        return season_for_day(self.day)

    def format_short(self) -> str:
        return f"Y{self.year} D{self.day} {format_hour_hm(self.hour)}"

    def format_full(self) -> str:
        return f"Year {self.year}, Day {self.day}, {self.season.capitalize()}  |  {format_hour_hm(self.hour)}"


@dataclass(frozen=True)
class HistoryEntry:
    year: int
    day: int
    hour: float
    category: str  # "travel" | "inn" | "gathering" | "world"
    text: str
    importance: int = 0  # 0 = routine; above 0 survives the ring buffer

    @property
    def total_hours(self) -> float:
        return (self.year * DAYS_PER_YEAR + self.day) * HOURS_PER_DAY + self.hour

    @property
    def timestamp_short(self) -> str:
        return f"Y{self.year} D{self.day} {format_hour_hm(self.hour)}"

    def format_line(self) -> str:
        return f"[{self.timestamp_short}] {self.text}"


class WorldHistory:
    """In-session chronicle of emergent world events, readable in Crownwatch Library."""

    def __init__(self, start_hour: float = 17.5) -> None:
        self.calendar = WorldCalendar(year=0, day=0, hour=float(start_hour) % HOURS_PER_DAY)
        self.entries: list[HistoryEntry] = []
        self.major: list[HistoryEntry] = []
        self.price_series: dict[str, list[float]] = {g: [] for g in PRICE_GROUPS}
        self._price_accum: float = PRICE_SAMPLE_HOURS  # sample on the first market tick
        self.record("The Chronicle of the Realm was opened at Crownwatch Library.", category="world")

    def advance_hours(self, dt_hours: float) -> None:
        self.calendar.advance_hours(dt_hours)

    def record(self, text: str, category: str = "world", importance: int = 0) -> HistoryEntry | None:
        clean = " ".join(str(text).strip().split())
        if not clean:
            return None
        cat = category if category in HISTORY_CATEGORIES and category != "all" else "world"
        # Avoid back-to-back duplicate lines at the same minute
        if self.entries:
            last = self.entries[-1]
            if last.text == clean and last.year == self.calendar.year and last.day == self.calendar.day:
                return None
        entry = HistoryEntry(
            year=self.calendar.year,
            day=self.calendar.day,
            hour=self.calendar.hour,
            category=cat,
            text=clean,
            importance=max(0, int(importance)),
        )
        if entry.importance > 0:
            self.major.append(entry)
            del self.major[:-MAX_MAJOR_ENTRIES]
        self.entries.append(entry)
        if len(self.entries) > MAX_HISTORY_ENTRIES:
            self.entries = self.entries[-MAX_HISTORY_ENTRIES:]
        return entry

    def sample_prices(self, market: object, dt_hours: float) -> None:
        """Append a price-index point per chart group every `PRICE_SAMPLE_HOURS` (cheap: a few floats)."""
        self._price_accum += max(0.0, float(dt_hours))
        if self._price_accum < PRICE_SAMPLE_HOURS:
            return
        self._price_accum = 0.0
        for group, goods in PRICE_GROUPS.items():
            vals = [float(market.index(g)) for g in goods]  # type: ignore[attr-defined]
            series = self.price_series[group]
            series.append(sum(vals) / len(vals))
            if len(series) > MAX_PRICE_SAMPLES:
                del series[0]

    def filtered(self, category: str = "all") -> list[HistoryEntry]:
        out = list(self.entries)
        if self.major:  # major entries the ring buffer already dropped stay listed, oldest first
            kept = set(out)
            lost = [e for e in self.major if e not in kept]
            if lost:
                out = sorted(lost + out, key=lambda e: e.total_hours)
        if category == "all" or category not in HISTORY_CATEGORIES:
            return out
        return [e for e in out if e.category == category]

    # --- persistence ---------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        """Only the calendar carries across restarts; the Chronicle and price charts belong to the session."""
        cal = self.calendar
        return {"calendar": [cal.year, cal.day, round(cal.hour, 3)]}

    def load_dict(self, data: object) -> bool:
        """Continue a saved date; returns False (leaving the fresh one) for old or malformed saves."""
        if not isinstance(data, dict):
            return False
        try:
            year, day, hour = data["calendar"]
            calendar = WorldCalendar(max(0, int(year)), int(day) % DAYS_PER_YEAR, float(hour) % HOURS_PER_DAY)
        except (KeyError, TypeError, ValueError):
            return False
        self.calendar = calendar
        opened = self.entries
        self.entries = []
        for entry in opened:  # re-stamp the opening line with the restored date
            self.record(entry.text, entry.category)
        return True
