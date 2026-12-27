"""Physical World-State Scars & Ambient Environmental Tells (zero-GPU, engine-independent).

Tracks temporary, sim-driven physical marks on the world that scene/ecology systems can query
without adding per-frame GPU overhead:
  - `world_boss_site`: 24-hour battlefield marker near `spec.meet` / `boss_pos` after a World Boss win or wipe
  - `ambient_node_density_mult(kind, biome_id)`: returns `0.55..1.15` based on `EcologySim` pool abundance
    so heavily over-harvested herb/mineral pools visibly thin out ambient density
  - `rain_puddle_swell(biome_id)`: returns `0.0..1.0` from `WeatherFrontsSim.rain_soak`

Persisted by `EmergenceManager` under `"world_scars"`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

MAX_WORLD_SCARS: int = 12
BOSS_SCAR_HOURS: float = 24.0


@dataclass
class WorldScar:
    scar_id: str
    kind: str              # "world_boss_victory" | "world_boss_wipe" | "caravan_ambush"
    biome_id: str
    x: float
    z: float
    hours_left: float
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.scar_id,
            "k": self.kind,
            "b": self.biome_id,
            "x": round(self.x, 1),
            "z": round(self.z, 1),
            "h": round(max(0.0, self.hours_left), 2),
            "l": self.label,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "WorldScar | None":
        if not isinstance(data, dict) or not data.get("id"):
            return None
        try:
            return cls(
                scar_id=str(data["id"]),
                kind=str(data.get("k", "world_boss_victory")),
                biome_id=str(data.get("b", "mesa")),
                x=float(data.get("x", 0.0)),
                z=float(data.get("z", 0.0)),
                hours_left=max(0.0, float(data.get("h", 0.0))),
                label=str(data.get("l", "")),
            )
        except (TypeError, ValueError):
            return None


class WorldScarsSim:
    """Tracks temporary physical world marks and computes ecology/hydrology density tells."""

    def __init__(self) -> None:
        self.scars: list[WorldScar] = []
        self._seq: int = 0

    def add_scar(
        self,
        kind: str,
        *,
        biome_id: str,
        x: float,
        z: float,
        hours: float = BOSS_SCAR_HOURS,
        label: str = "",
    ) -> WorldScar:
        self._seq += 1
        scar = WorldScar(
            scar_id=f"scar_{self._seq}_{kind}",
            kind=str(kind),
            biome_id=str(biome_id),
            x=float(x),
            z=float(z),
            hours_left=max(1.0, float(hours)),
            label=str(label),
        )
        self.scars.append(scar)
        if len(self.scars) > MAX_WORLD_SCARS:
            self.scars = self.scars[-MAX_WORLD_SCARS:]
        return scar

    def tick_hours(self, dt_game_hours: float) -> None:
        h = max(0.0, float(dt_game_hours))
        if h <= 0.0:
            return
        kept: list[WorldScar] = []
        for s in self.scars:
            s.hours_left = max(0.0, s.hours_left - h)
            if s.hours_left > 0.0:
                kept.append(s)
        self.scars = kept

    def active_scars_near(self, x: float, z: float, radius: float = 45.0) -> list[WorldScar]:
        r2 = float(radius) * float(radius)
        return [s for s in self.scars if (s.x - x) ** 2 + (s.z - z) ** 2 <= r2]

    @staticmethod
    def ambient_node_density_mult(kind: str, biome_id: str, ecology: Any | None) -> float:
        """Return `0.55..1.15` ambient density factor from `EcologySim` pool abundance."""
        if ecology is None or not hasattr(ecology, "abundance"):
            return 1.0
        ab = float(ecology.abundance(kind, biome_id))
        if ab < 0.45:
            return round(max(0.55, 0.55 + (ab / 0.45) * 0.30), 3)
        if ab > 1.15:
            return round(min(1.15, 1.0 + (ab - 1.15) * 0.30), 3)
        return 1.0

    @staticmethod
    def rain_puddle_swell(biome_id: str, weather_fronts: Any | None) -> float:
        """Return `0.0..1.0` puddle swell intensity from `WeatherFrontsSim.rain_soak`."""
        if weather_fronts is None:
            return 0.0
        soak = float(getattr(weather_fronts, "rain_soak", {}).get(biome_id, 0.0))
        return round(max(0.0, min(1.0, soak)), 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": int(self._seq),
            "scars": [s.to_dict() for s in self.scars if s.hours_left > 0.0],
        }

    def load_dict(self, data: Any) -> None:
        self.scars = []
        self._seq = 0
        if not isinstance(data, dict):
            return
        self._seq = max(0, int(data.get("seq", 0)))
        raw = data.get("scars")
        if isinstance(raw, list):
            for row in raw[-MAX_WORLD_SCARS:]:
                sc = WorldScar.from_dict(row)
                if sc is not None and sc.hours_left > 0.0:
                    self.scars.append(sc)
