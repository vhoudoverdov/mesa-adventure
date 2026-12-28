"""Far Shore Living-World & Maritime Supply Simulation (zero-GPU, engine-independent).

Simulates the Ember Savannah & Hearthwind Camp (`09-second-world.md`) on the same hourly cadence
as the realm's emergence sims, without coupling Far Shore terrain into realm biomes:
  - Wet/dry savannah cycle (`waterhole_level` 0.25..1.0) driven by the calendar season
  - Nomadic herd migration (`herd_sector`: "waterholes" | "north_bluffs" | "east_grass" | "hearthwind")
  - Dragon territorial stirring (`dragon_restlessness` 0.0..1.0)
  - Orlan's Maritime Trade arbitrage: tracks cross-sea demand multipliers so Far Shore catches/trophies
    fetch a premium in Crownwatch while realm staples (ore/herbs/ale) are prized at Hearthwind Camp.

Persisted by `EmergenceManager` under `"far_shore_sim"`. Never toasts (Chronicle & remarks only).
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

HERD_SECTORS: tuple[str, ...] = ("waterholes", "north_bluffs", "east_grass", "hearthwind")
SECTOR_LABELS: dict[str, str] = {
    "waterholes": "the central waterholes",
    "north_bluffs": "the red rim-rock bluffs",
    "east_grass": "the tall eastern savannah grass",
    "hearthwind": "the outskirts of Hearthwind Camp",
}

SEASON_WATER_TARGET: dict[str, float] = {
    "spring": 0.85,
    "summer": 0.35,
    "autumn": 0.65,
    "winter": 0.78,
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


@dataclass
class FarShoreSim:
    """Hourly savannah hydrology, herd migration, and cross-sea maritime demand simulator."""

    rng: random.Random
    waterhole_level: float = 0.72       # 0.25 (parched) .. 1.0 (brimming)
    herd_sector: str = "waterholes"
    dragon_restlessness: float = 0.35   # 0.0 (basking) .. 1.0 (prowling)
    crownwatch_exotic_demand: float = 1.15  # 0.85..1.45 multiplier for Far Shore goods in realm
    hearthwind_staple_demand: float = 1.12  # 0.85..1.45 multiplier for realm goods at Hearthwind
    _drift_accum: float = 0.0
    _recent_rumors: list[str] | None = None

    def __post_init__(self) -> None:
        if self._recent_rumors is None:
            self._recent_rumors = []

    def _remember(self, text: str) -> None:
        assert self._recent_rumors is not None
        self._recent_rumors.append(text)
        if len(self._recent_rumors) > 6:
            self._recent_rumors = self._recent_rumors[-6:]

    def waterhole_fishing_mult(self) -> float:
        """Low waterholes concentrate Lungfish/Tigerfish (`0.80..1.25` bite speed multiplier)."""
        return round(_clamp(1.25 - 0.35 * self.waterhole_level, 0.80, 1.25), 3)

    def note_staple_delivered(self) -> None:
        """The clans got one more realm fish, herb or stone, so the next is worth a little less to them."""
        self.hearthwind_staple_demand = _clamp(self.hearthwind_staple_demand - 0.02, 0.85, 1.45)

    def maritime_export_mult(self, *, factions: Any | None = None) -> float:
        """Effective multiplier for Far Shore exotic catches/trophies sold back in the realm."""
        bonus = 1.0
        if factions is not None and hasattr(factions, "hearthwind_trade_bonus"):
            bonus = float(factions.hearthwind_trade_bonus())
        return round(_clamp(self.crownwatch_exotic_demand * bonus, 0.85, 1.65), 3)

    def tick_hours(self, dt_game_hours: float, *, season: str | None = None) -> list[str]:
        """Advance savannah waterholes, herd migration, and maritime demand. Returns Chronicle lines."""
        h = max(0.0, min(72.0, float(dt_game_hours)))
        if h <= 0.0:
            return []
        target = SEASON_WATER_TARGET.get(str(season or "spring").lower(), 0.70)
        self.waterhole_level = _clamp(
            self.waterhole_level + (target - self.waterhole_level) * min(1.0, 0.015 * h),
            0.25,
            1.0,
        )
        # Gentle mean-reversion + drift on maritime demand
        self.crownwatch_exotic_demand = _clamp(
            self.crownwatch_exotic_demand + (1.15 - self.crownwatch_exotic_demand) * 0.02 * h
            + self.rng.uniform(-0.02, 0.02),
            0.85,
            1.45,
        )
        self.hearthwind_staple_demand = _clamp(
            self.hearthwind_staple_demand + (1.12 - self.hearthwind_staple_demand) * 0.02 * h
            + self.rng.uniform(-0.02, 0.02),
            0.85,
            1.45,
        )
        self.dragon_restlessness = _clamp(
            self.dragon_restlessness + self.rng.uniform(-0.04, 0.04) * min(4.0, h),
            0.10,
            0.95,
        )

        lines: list[str] = []
        self._drift_accum += h
        if self._drift_accum >= 18.0:
            self._drift_accum = 0.0
            prev = self.herd_sector
            # When waterholes run low, herds crowd around them; when brimming, they range wider.
            if self.waterhole_level < 0.45:
                weights = [3.0, 1.0, 1.0, 1.5]
            else:
                weights = [1.2, 1.8, 2.0, 1.4]
            self.herd_sector = self.rng.choices(HERD_SECTORS, weights=weights, k=1)[0]
            if self.herd_sector != prev:
                label = SECTOR_LABELS[self.herd_sector]
                self._remember(f"Far Shore Ironhorn herds drifted toward {label}")
                lines.append(f"Navigator Orlan reports Far Shore herds moving toward {label}.")
            if self.waterhole_level < 0.42:
                self._remember("the Ember Savannah waterholes are running low, concentrating the Tigerfish")
            elif self.dragon_restlessness > 0.78:
                self._remember("Green Dragons on Wyrmfall Strand have been prowling closer to the dunes")
        return lines

    def sample_rumor(self, rng: random.Random | None = None) -> str | None:
        r = rng or self.rng
        if self.crownwatch_exotic_demand >= 1.22 and r.random() < 0.4:
            return "buyers at the Faire are paying over the odds for savannah fish and herbs"
        if self._recent_rumors:
            return r.choice(self._recent_rumors)
        label = SECTOR_LABELS.get(self.herd_sector, "the savannah")
        return f"sailors say the Far Shore herds are grazing near {label}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "waterhole_level": round(self.waterhole_level, 3),
            "herd_sector": self.herd_sector,
            "dragon_restlessness": round(self.dragon_restlessness, 3),
            "crownwatch_exotic_demand": round(self.crownwatch_exotic_demand, 3),
            "hearthwind_staple_demand": round(self.hearthwind_staple_demand, 3),
            "drift_accum": round(self._drift_accum, 2),
            "rumors": list((self._recent_rumors or [])[-6:]),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        self.waterhole_level = _clamp(float(data.get("waterhole_level", 0.72)), 0.25, 1.0)
        sec = str(data.get("herd_sector", "waterholes"))
        self.herd_sector = sec if sec in HERD_SECTORS else "waterholes"
        self.dragon_restlessness = _clamp(float(data.get("dragon_restlessness", 0.35)), 0.0, 1.0)
        self.crownwatch_exotic_demand = _clamp(float(data.get("crownwatch_exotic_demand", 1.15)), 0.85, 1.45)
        self.hearthwind_staple_demand = _clamp(float(data.get("hearthwind_staple_demand", 1.12)), 0.85, 1.45)
        self._drift_accum = max(0.0, float(data.get("drift_accum", 0.0)))
        raw_r = data.get("rumors")
        self._recent_rumors = [str(x) for x in raw_r][-6:] if isinstance(raw_r, list) else []
