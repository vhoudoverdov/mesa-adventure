"""Astral Tides, Leylines & Fortune-Telling Forecasts (zero-GPU hourly simulation).

Pure calendar/phase-driven astronomical cycles:
  - Lunar phase (14-day period): New, Waxing, Full, Waning — nudges Shadow/Holy/Arcane,
    passive staff charge refresh, Cantor Orin's recharge fee, and Alchemy Quintessence odds.
  - Elemental Tide (~25-day cycle): Fire, Water, Nature, Shadow — nudges spell/edge damage
    (`0.90x..1.16x`) and gently warms matching `ItemMarket` collector affixes.
  - Rare Conjunctions / Eclipses: deterministic alignments lasting ~18 in-game hours,
    chronicled silently in `WorldHistory`.
  - Madame Sybil's Forecasts: reads 1-3 game days ahead across Astral Tides, Weather Fronts,
    Market/Collector trends, and Living Dungeons.

Persisted by `EmergenceManager` under `"astral"`.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any

LUNAR_PERIOD_DAYS: float = 14.0
TIDE_PERIOD_DAYS: float = 25.0
TIDE_ELEMENTS: tuple[str, ...] = ("nature", "fire", "water", "shadow")
TIDE_TO_AFFIX: dict[str, str] = {
    "fire": "fire_ward",
    "water": "water_ward",
    "shadow": "shadow_ward",
    "nature": "charge_refresh",
}

_ACTIVE_ASTRAL: "AstralTidesSim | None" = None


def set_active_astral(sim: "AstralTidesSim | None") -> None:
    global _ACTIVE_ASTRAL
    _ACTIVE_ASTRAL = sim


def active_astral() -> "AstralTidesSim | None":
    return _ACTIVE_ASTRAL


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


@dataclass(frozen=True)
class AstralSnapshot:
    total_days: float
    lunar_phase: float          # 0.0 (New) .. 0.5 (Full) .. 1.0 (New)
    lunar_name: str             # "New Moon" | "Waxing Moon" | "Full Moon" | "Waning Moon"
    dominant_element: str       # "nature" | "fire" | "water" | "shadow"
    conjunction: str            # "" | "Solar Conjunction" | "Lunar Eclipse" | "Aether Convergence"


class AstralTidesSim:
    """Zero-GPU astronomical & leyline tide simulator."""

    def __init__(self, *, rng: random.Random | None = None) -> None:
        self.rng: random.Random = rng if rng is not None else random.Random(314159)
        self.world_hours: float = 144.0  # Day 6.0 default if no calendar is attached
        self._last_conjunction: str = ""
        self._affix_nudge_accum: float = 0.0

    # --- Pure phase evaluation ------------------------------------------------------------------------------
    def snapshot_at(self, total_days: float) -> AstralSnapshot:
        d = max(0.0, float(total_days))
        lp = (d / LUNAR_PERIOD_DAYS) % 1.0
        if lp < 0.12 or lp >= 0.88:
            lname = "New Moon"
        elif lp < 0.38:
            lname = "Waxing Moon"
        elif lp < 0.62:
            lname = "Full Moon"
        else:
            lname = "Waning Moon"

        # Offset by +3.5 days so elemental tides don't lockstep with season day 0
        tide_idx = int(((d + 3.5) / TIDE_PERIOD_DAYS) % len(TIDE_ELEMENTS))
        dom = TIDE_ELEMENTS[tide_idx]

        # Deterministic rare alignments (~20-26h windows), mutually exclusive by dominant element so a
        # single Full/New Moon never flip-flops between overlapping conjunctions (anti-clumping).
        conj = ""
        tide_frac = ((d + 3.5) % TIDE_PERIOD_DAYS) / TIDE_PERIOD_DAYS
        if dom == "fire" and 0.46 <= lp <= 0.54:
            conj = "Solar Conjunction"
        elif dom == "shadow" and (lp < 0.05 or lp > 0.95):
            conj = "Lunar Eclipse"
        elif dom in ("nature", "water") and 0.46 <= lp <= 0.54 and 0.30 <= tide_frac <= 0.70:
            conj = "Aether Convergence"

        return AstralSnapshot(
            total_days=d,
            lunar_phase=lp,
            lunar_name=lname,
            dominant_element=dom,
            conjunction=conj,
        )

    def current(self) -> AstralSnapshot:
        return self.snapshot_at(self.world_hours / 24.0)

    # --- Gameplay multipliers -------------------------------------------------------------------------------
    def element_damage_mult(self, element_id: str | None) -> float:
        """Return subtle elemental multiplier (`0.90..1.18`) for spells & elemental sword edges."""
        if not element_id:
            return 1.0
        el = str(element_id).strip().lower()
        if el == "magic":
            el = "arcane"
        snap = self.current()
        mult = 1.0
        # Dominant elemental tide
        if el == snap.dominant_element:
            mult += 0.10
        # Opposing tide mildly dampens
        opposites = {"fire": "water", "water": "fire", "shadow": "holy", "holy": "shadow"}
        if opposites.get(snap.dominant_element) == el:
            mult -= 0.06
        # Lunar phase
        if snap.lunar_name == "New Moon":
            if el == "shadow":
                mult += 0.10
            elif el == "holy":
                mult -= 0.05
        elif snap.lunar_name == "Full Moon":
            if el in ("arcane", "holy"):
                mult += 0.08
        elif snap.lunar_name == "Waxing Moon" and el in ("nature", "water"):
            mult += 0.05
        elif snap.lunar_name == "Waning Moon" and el in ("time", "shadow"):
            mult += 0.05
        # Conjunction spike
        if snap.conjunction == "Solar Conjunction" and el in ("fire", "holy"):
            mult += 0.08
        elif snap.conjunction == "Lunar Eclipse" and el in ("shadow", "time"):
            mult += 0.08
        elif snap.conjunction == "Aether Convergence" and el in ("arcane", "lightning"):
            mult += 0.08
        return round(_clamp(mult, 0.90, 1.18), 3)

    def charge_refresh_mult(self) -> float:
        """Passive staff charge refresh multiplier (`0.90..1.25`)."""
        snap = self.current()
        if snap.conjunction == "Aether Convergence":
            return 1.25
        if snap.lunar_name == "Full Moon":
            return 1.15
        if snap.lunar_name == "New Moon":
            return 0.92
        return 1.0

    def recharge_cost_mult(self) -> float:
        """Cantor Orin's staff recharge fee multiplier (`0.85..1.12`)."""
        snap = self.current()
        if snap.conjunction == "Aether Convergence":
            return 0.85
        if snap.lunar_name == "Full Moon":
            return 0.90
        if snap.lunar_name == "New Moon":
            return 1.10
        return 1.0

    def alchemy_quintessence_bonus(self) -> float:
        """Flat bonus (`0.0..0.08`) added to campfire alchemy Quintessence odds."""
        snap = self.current()
        if snap.conjunction:
            return 0.08
        if snap.lunar_name == "Full Moon":
            return 0.04
        if snap.lunar_name == "New Moon":
            return 0.03
        return 0.0

    # --- Hourly tick ----------------------------------------------------------------------------------------
    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        calendar: Any | None = None,
        item_market: Any | None = None,
    ) -> list[str]:
        """Advance astral clock, nudge collector affix fashions, and report rare conjunctions."""
        if dt_game_hours <= 0.0:
            return []
        if calendar is not None:
            yr = int(getattr(calendar, "year", 0))
            day = int(getattr(calendar, "day", 0))
            hr = float(getattr(calendar, "hour", 0.0))
            dpy = int(getattr(calendar, "DAYS_PER_YEAR", 100))
            self.world_hours = (yr * dpy + day) * 24.0 + hr
        else:
            self.world_hours += float(dt_game_hours)

        snap = self.current()
        chronicle: list[str] = []
        if snap.conjunction and snap.conjunction != self._last_conjunction:
            self._last_conjunction = snap.conjunction
            chronicle.append(f"Astral alignment: {snap.conjunction} rose over the realm.")
        elif not snap.conjunction:
            self._last_conjunction = ""

        # Gently nudge ItemMarket affix fashions once per ~12 hours
        self._affix_nudge_accum += float(dt_game_hours)
        if self._affix_nudge_accum >= 12.0:
            self._affix_nudge_accum = 0.0
            if item_market is not None and hasattr(item_market, "nudge_affix_heat"):
                aff = TIDE_TO_AFFIX.get(snap.dominant_element)
                if aff:
                    item_market.nudge_affix_heat(aff, 0.025)
                if snap.conjunction == "Aether Convergence":
                    item_market.nudge_affix_heat("charges", 0.04)
                elif snap.conjunction == "Lunar Eclipse":
                    item_market.nudge_affix_heat("shadow_ward", 0.04)
                elif snap.conjunction == "Solar Conjunction":
                    item_market.nudge_affix_heat("fire_ward", 0.04)
        return chronicle

    # --- Forecasting & diegetic remarks ---------------------------------------------------------------------
    def next_astral_event(self, horizon_days: float = 4.0) -> tuple[float, str] | None:
        """Scan ahead up to `horizon_days` (in 6h steps) for the next Full/New Moon or Conjunction."""
        base_d = self.world_hours / 24.0
        cur = self.snapshot_at(base_d)
        step = 0.25
        d = step
        while d <= horizon_days:
            fut = self.snapshot_at(base_d + d)
            if fut.conjunction and fut.conjunction != cur.conjunction:
                return d, f"a {fut.conjunction}"
            if fut.lunar_name != cur.lunar_name and fut.lunar_name in ("Full Moon", "New Moon"):
                return d, f"the {fut.lunar_name}"
            if fut.dominant_element != cur.dominant_element:
                return d, f"a {fut.dominant_element.title()} leyline tide"
            d += step
        return None

    def sybil_forecast(
        self,
        *,
        market: Any | None = None,
        item_market: Any | None = None,
        weather_fronts: Any | None = None,
        living_dungeons: Any | None = None,
        rng: random.Random | None = None,
    ) -> str:
        """Actionable, diegetic 1-3 day forecast from Madame Sybil's crystal ball."""
        r = rng or self.rng
        visions: list[str] = []

        # 1. Astral forecast
        nxt = self.next_astral_event(horizon_days=4.0)
        if nxt is not None:
            days_away, label = nxt
            when = "within the day" if days_away < 1.0 else f"in about {max(1, int(round(days_away)))} days"
            visions.append(
                f"The glass clears: {label} approaches {when}—staves and stillrooms will answer it."
            )
        else:
            snap = self.current()
            visions.append(
                f"Under the {snap.lunar_name}, {snap.dominant_element.title()} currents run thickest along the leylines."
            )

        # 2. Weather front forecast
        if weather_fronts is not None and hasattr(weather_fronts, "forecast_line"):
            wf = weather_fronts.forecast_line(rng=r)
            if wf:
                visions.append(f"I see clouds turning in the glass: {wf}.")

        # 3. Collector / market foresight
        if item_market is not None:
            lost = item_market.lost_lots() if hasattr(item_market, "lost_lots") else []
            if lost:
                from core.living_dungeons import dungeon_display_name

                ll = r.choice(lost)
                visions.append(
                    f"A gleam in the deep dark—the {ll.name} lies unclaimed in {dungeon_display_name(ll.lost_in)}."
                )
            fashion = item_market.current_fashion() if hasattr(item_market, "current_fashion") else None
            if fashion:
                visions.append(f"Gold follows whim: patrons will pay dearly for {fashion} before the week turns.")

        if market is not None and hasattr(market, "sample_market_rumor"):
            mr = market.sample_market_rumor(rng=r)
            if mr:
                visions.append(f"The scales tilt at the Faire: {mr}.")

        # 4. Brimming dungeon vision
        if living_dungeons is not None:
            from core.living_dungeons import DUNGEON_SPECS

            brimming = [s for s in DUNGEON_SPECS if living_dungeons.state(s.dungeon_id).loot_saturation >= 1.25]
            if brimming:
                sp = r.choice(brimming)
                visions.append(f"Dust settles thick on untouched chests in {sp.name}.")

        return r.choice(visions)

    def orin_aside(self) -> str:
        """Cantor Orin's passing remark on current lunar/leyline recharge conditions."""
        snap = self.current()
        if snap.conjunction == "Aether Convergence":
            return "An Aether Convergence is overhead—staves drink deeply and my recharge fees are light today."
        if snap.lunar_name == "Full Moon":
            return f"Full Moon tonight: staves refill swiftly, and {snap.dominant_element.title()} wards hum bright."
        if snap.lunar_name == "New Moon":
            return "The moon's dark; staves draw aether sluggishly, so recharging takes a heavier touch."
        return f"The {snap.dominant_element.title()} tide is rising under a {snap.lunar_name}—good weather for casters."

    def sample_rumor(self, rng: random.Random | None = None) -> str:
        r = rng or self.rng
        snap = self.current()
        if snap.conjunction:
            return f"a {snap.conjunction} is stirring up staves and cauldrons across the valley"
        if snap.lunar_name == "Full Moon":
            return "the Full Moon has staves recharging faster and alchemists hitting Quintessence"
        if snap.lunar_name == "New Moon":
            return "the moon's thin—shadow magic bites harder and Cantor Orin's charging more to top off staves"
        return r.choice((
            f"{snap.dominant_element.title()} magic runs a touch hotter under this {snap.lunar_name}",
            f"Madame Sybil says the {snap.dominant_element.title()} tide is peaking over the ridges",
        ))

    # --- Persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "world_hours": round(self.world_hours, 2),
            "last_conjunction": self._last_conjunction,
            "affix_nudge_accum": round(self._affix_nudge_accum, 2),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        self.world_hours = max(0.0, float(data.get("world_hours", 144.0)))
        self._last_conjunction = str(data.get("last_conjunction", ""))
        self._affix_nudge_accum = max(0.0, float(data.get("affix_nudge_accum", 0.0)))
