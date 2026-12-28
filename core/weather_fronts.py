"""Traveling Weather Fronts & Hydrology (zero-GPU hourly simulation).

Simulates 2-3 moving weather fronts (`storm`, `heatwave`, `coastal_fog`, `early_frost`)
drifting across the 13-biome overworld map, plus per-biome `rain_soak` hydrology for
post-rain herb/mushroom flushes.

Coupling:
  - Fishing bite speed (`fishing_bite_mult`)
  - Herb regrowth & shiny bonus (`rain_soak` / `herb_shiny_bonus`)
  - Ecology pool nudges (post-rain herb flush, drought dip)
  - VirtualExplorerSim biome comfort (`biome_comfort_mult`)
  - Combat elemental nudges (`element_damage_mult`)
  - Subtle atmospheric fog/sun tint (`atmosphere_tint`)
  - Upwind explorer warnings & Madame Sybil forecasts (`forecast_line`, `sample_rumor`)

Persisted by `EmergenceManager` under `"weather_fronts"`.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any

WORLD_MIN = -220.0
WORLD_MAX = 230.0
TARGET_FRONTS = 2
MAX_FRONTS = 3
MAX_STEPS_PER_TICK = 72

BIOME_CENTERS: dict[str, tuple[float, float]] = {
    "mesa": (0.0, 2.0),
    "prairie": (42.0, 52.0),
    "valley": (-8.0, 124.0),
    "alpine": (118.0, 108.0),
    "taiga": (126.0, 18.0),
    "dwarven": (-76.0, -72.0),
    "fen": (-118.0, 114.0),
    "badlands": (-126.0, 8.0),
    "coast": (12.0, -118.0),
    "hollow": (122.0, -104.0),
    "caldera": (-164.0, -158.0),
    "dark_forest": (-64.0, 194.0),
    "crownwatch": (128.0, 194.0),
}

BIOME_PRETTY: dict[str, str] = {
    "mesa": "Red-Rock Mesa",
    "prairie": "Golden Prairie",
    "valley": "Emerald Valley",
    "alpine": "Alpine Peaks",
    "taiga": "Boreal Taiga",
    "dwarven": "Dwarven Mountains",
    "fen": "Lantern Fen",
    "badlands": "Petrified Badlands",
    "coast": "Coral Cove",
    "hollow": "Mushroom Hollow",
    "caldera": "Obsidian Caldera",
    "dark_forest": "Dark Forest",
    "crownwatch": "Crownwatch Village",
}

FRONT_LABELS: dict[str, str] = {
    "storm": "heavy storm front",
    "heatwave": "dry heatwave",
    "coastal_fog": "thick fog bank",
    "early_frost": "biting frost front",
}

SEASON_FRONT_WEIGHTS: dict[str, tuple[tuple[str, float], ...]] = {
    "spring": (("storm", 0.45), ("coastal_fog", 0.30), ("early_frost", 0.15), ("heatwave", 0.10)),
    "summer": (("heatwave", 0.45), ("storm", 0.35), ("coastal_fog", 0.15), ("early_frost", 0.05)),
    "autumn": (("coastal_fog", 0.35), ("storm", 0.35), ("early_frost", 0.25), ("heatwave", 0.05)),
    "winter": (("early_frost", 0.55), ("storm", 0.25), ("coastal_fog", 0.20), ("heatwave", 0.0)),
}

_ACTIVE_WEATHER_FRONTS: "WeatherFrontsSim | None" = None


def set_active_weather_fronts(sim: "WeatherFrontsSim | None") -> None:
    global _ACTIVE_WEATHER_FRONTS
    _ACTIVE_WEATHER_FRONTS = sim


def active_weather_fronts() -> "WeatherFrontsSim | None":
    return _ACTIVE_WEATHER_FRONTS


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _nearest_biome(x: float, z: float) -> str:
    return min(BIOME_CENTERS.keys(), key=lambda b: (BIOME_CENTERS[b][0] - x) ** 2 + (BIOME_CENTERS[b][1] - z) ** 2)


def _compass_dir(vx: float, vz: float) -> str:
    if abs(vx) < 0.5 and abs(vz) < 0.5:
        return "inland"
    ang = math.degrees(math.atan2(vz, vx))  # 0 = east (+x), 90 = north (+z)
    dirs = ("east", "northeast", "north", "northwest", "west", "southwest", "south", "southeast")
    idx = int(((ang + 22.5) % 360.0) // 45.0)
    return dirs[idx % 8]


@dataclass
class WeatherFront:
    kind: str               # "storm" | "heatwave" | "coastal_fog" | "early_frost"
    x: float
    z: float
    vx: float               # world units per in-game hour
    vz: float
    radius: float = 82.0
    intensity: float = 0.75
    hours_left: float = 20.0

    def strength_at(self, px: float, pz: float) -> float:
        d = math.hypot(px - self.x, pz - self.z)
        if d >= self.radius:
            return 0.0
        # Smooth cosine falloff
        u = 1.0 - d / max(1.0, self.radius)
        return self.intensity * (u * u * (3.0 - 2.0 * u))

    def to_list(self) -> list[Any]:
        return [
            self.kind, round(self.x, 1), round(self.z, 1), round(self.vx, 2), round(self.vz, 2),
            round(self.radius, 1), round(self.intensity, 3), round(self.hours_left, 2),
        ]

    @classmethod
    def from_list(cls, row: Any) -> "WeatherFront | None":
        try:
            kind, x, z, vx, vz, rad, inten, hrs = row[:8]
            if str(kind) not in FRONT_LABELS:
                return None
            return cls(
                kind=str(kind), x=float(x), z=float(z), vx=float(vx), vz=float(vz),
                radius=_clamp(float(rad), 45.0, 120.0),
                intensity=_clamp(float(inten), 0.2, 1.0),
                hours_left=max(0.5, float(hrs)),
            )
        except (TypeError, ValueError):
            return None


class WeatherFrontsSim:
    """Zero-GPU drifting weather front and post-rain hydrology simulator."""

    def __init__(self, *, rng: random.Random | None = None) -> None:
        self.rng: random.Random = rng if rng is not None else random.Random(161803)
        self.fronts: list[WeatherFront] = []
        self.rain_soak: dict[str, float] = {b: 0.0 for b in BIOME_CENTERS}
        self.season: str = "spring"
        self._ensure_fronts()

    def _spawn_front(self) -> WeatherFront:
        r = self.rng
        table = SEASON_FRONT_WEIGHTS.get(self.season, SEASON_FRONT_WEIGHTS["spring"])
        kinds = [k for k, _ in table]
        weights = [w for _, w in table]
        kind = r.choices(kinds, weights=weights, k=1)[0]
        # Spawn near one of the outer biomes and drift across the map
        cx, cz = r.choice(list(BIOME_CENTERS.values()))
        x = _clamp(cx + r.uniform(-35.0, 35.0), WORLD_MIN, WORLD_MAX)
        z = _clamp(cz + r.uniform(-35.0, 35.0), WORLD_MIN, WORLD_MAX)
        # Drift generally toward the interior so fronts cross multiple biomes
        ang = math.atan2(-z + r.uniform(-90.0, 90.0), -x + r.uniform(-90.0, 90.0))
        spd = r.uniform(11.0, 20.0)
        return WeatherFront(
            kind=kind,
            x=x,
            z=z,
            vx=math.cos(ang) * spd,
            vz=math.sin(ang) * spd,
            radius=r.uniform(72.0, 96.0),
            intensity=r.uniform(0.60, 0.95),
            hours_left=r.uniform(14.0, 28.0),
        )

    def _ensure_fronts(self) -> None:
        while len(self.fronts) < TARGET_FRONTS:
            self.fronts.append(self._spawn_front())

    # --- Hourly tick ----------------------------------------------------------------------------------------
    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        season: str | None = None,
        ecology: Any | None = None,
    ) -> list[str]:
        if dt_game_hours <= 0.0:
            return []
        if season in SEASON_FRONT_WEIGHTS:
            self.season = str(season)
        h = min(float(MAX_STEPS_PER_TICK), float(dt_game_hours))
        steps = max(1, int(math.ceil(h)))
        sub_dt = h / float(steps)

        for _ in range(steps):
            alive: list[WeatherFront] = []
            for f in self.fronts:
                f.x += f.vx * sub_dt
                f.z += f.vz * sub_dt
                f.hours_left -= sub_dt
                if f.hours_left > 0.0 and (WORLD_MIN - 90.0 <= f.x <= WORLD_MAX + 90.0) and (WORLD_MIN - 90.0 <= f.z <= WORLD_MAX + 90.0):
                    alive.append(f)
            self.fronts = alive
            self._ensure_fronts()
            if len(self.fronts) < MAX_FRONTS and self.rng.random() < 0.04 * sub_dt:
                self.fronts.append(self._spawn_front())

            # Update per-biome rain soak & gently feed ecology herb pools
            for bid, (bx, bz) in BIOME_CENTERS.items():
                storm_s = self.front_strength_at(bx, bz, "storm")
                heat_s = self.front_strength_at(bx, bz, "heatwave")
                soak = self.rain_soak.get(bid, 0.0)
                if storm_s > 0.15:
                    soak = _clamp(soak + 0.18 * storm_s * sub_dt, 0.0, 1.0)
                else:
                    dry_rate = 0.055 + 0.08 * heat_s
                    soak = _clamp(soak - dry_rate * sub_dt, 0.0, 1.0)
                self.rain_soak[bid] = soak

                # Gentle ecology coupling: post-rain flush aids herbs; heatwave dries them slightly
                if ecology is not None and hasattr(ecology, "pools"):
                    hp = ecology.pools.get(f"herb:{bid}")
                    if hp is not None and hasattr(hp, "pop") and hasattr(hp, "spec"):
                        cap = float(getattr(hp.spec, "cap", 0.0))
                        if cap > 0.0:
                            if soak >= 0.40:
                                hp.pop = min(cap * 1.15, float(hp.pop) + 0.08 * soak * sub_dt)
                            elif heat_s >= 0.45:
                                hp.pop = max(cap * 0.12, float(hp.pop) - 0.05 * heat_s * sub_dt)

        return []

    # --- Spatial queries ------------------------------------------------------------------------------------
    def front_strength_at(self, x: float, z: float, kind: str | None = None) -> float:
        best = 0.0
        for f in self.fronts:
            if kind is None or f.kind == kind:
                best = max(best, f.strength_at(x, z))
        return best

    def harsh_biomes(self) -> set[str]:
        """Biomes whose center currently sits under a real storm or early frost."""
        return {
            b for b, (x, z) in BIOME_CENTERS.items()
            if max(self.front_strength_at(x, z, "storm"), self.front_strength_at(x, z, "early_frost")) > 0.15
        }

    def dominant_front_at(self, x: float, z: float) -> tuple[str | None, float]:
        best_kind: str | None = None
        best_s = 0.0
        for f in self.fronts:
            s = f.strength_at(x, z)
            if s > best_s:
                best_s = s
                best_kind = f.kind
        return (best_kind, best_s) if best_s >= 0.12 else (None, 0.0)

    def dominant_front_for_biome(self, biome_id: str) -> tuple[str | None, float]:
        pos = BIOME_CENTERS.get(biome_id)
        if pos is None:
            return None, 0.0
        return self.dominant_front_at(pos[0], pos[1])

    # --- Gameplay multipliers -------------------------------------------------------------------------------
    def fishing_bite_mult(self, biome_id: str) -> float:
        """Storms & fog stir fish to bite faster (`0.86..1.25`)."""
        kind, s = self.dominant_front_for_biome(biome_id)
        if kind == "storm":
            return round(1.0 + 0.24 * s, 3)
        if kind == "coastal_fog":
            return round(1.0 + 0.12 * s, 3)
        if kind in ("heatwave", "early_frost"):
            return round(1.0 - 0.14 * s, 3)
        return 1.0

    def herb_shiny_bonus(self, biome_id: str) -> float:
        """Post-rain soak gives a shiny herb flush bonus (`0.0..0.08`)."""
        soak = self.rain_soak.get(biome_id, 0.0)
        return round(0.08 * soak, 3) if soak >= 0.35 else 0.0

    def biome_comfort_mult(self, biome_id: str) -> float:
        """Used by VirtualExplorerSim migration: harsh heat/frost pushes gatherers away."""
        kind, s = self.dominant_front_for_biome(biome_id)
        soak = self.rain_soak.get(biome_id, 0.0)
        mult = 1.0
        if kind in ("heatwave", "early_frost"):
            mult -= 0.22 * s
        elif kind == "storm":
            mult += 0.06 * s
        if soak >= 0.40:
            mult += 0.10 * soak
        return round(_clamp(mult, 0.72, 1.18), 3)

    def element_damage_mult(self, biome_id: str | None, element_id: str | None) -> float:
        """Subtle weather-element resonance in overworld combat (`0.92..1.12`)."""
        if not biome_id or not element_id:
            return 1.0
        kind, s = self.dominant_front_for_biome(biome_id)
        if not kind or s < 0.15:
            return 1.0
        el = str(element_id).strip().lower()
        if kind == "storm":
            if el in ("water", "lightning"):
                return round(1.0 + 0.11 * s, 3)
            if el == "fire":
                return round(1.0 - 0.08 * s, 3)
        elif kind == "heatwave":
            if el == "fire":
                return round(1.0 + 0.11 * s, 3)
            if el == "water":
                return round(1.0 - 0.08 * s, 3)
        elif kind == "early_frost":
            if el == "water":
                return round(1.0 + 0.09 * s, 3)
            if el == "nature":
                return round(1.0 - 0.06 * s, 3)
        elif kind == "coastal_fog":
            if el in ("shadow", "lightning"):
                return round(1.0 + 0.08 * s, 3)
        return 1.0

    def atmosphere_tint(self, x: float, z: float) -> tuple[tuple[float, float, float], float, float]:
        """Return `(fog_rgb_mult, fog_range_scale, sun_scale)` for `AtmosphereController.update`."""
        kind, s = self.dominant_front_at(x, z)
        if not kind or s < 0.10:
            return (1.0, 1.0, 1.0), 1.0, 1.0
        if kind == "storm":
            return (1.0 - 0.18 * s, 1.0 - 0.14 * s, 1.0 - 0.06 * s), 1.0 - 0.24 * s, 1.0 - 0.28 * s
        if kind == "coastal_fog":
            return (0.96, 0.99, 1.02), 1.0 - 0.34 * s, 1.0 - 0.16 * s
        if kind == "heatwave":
            return (1.0 + 0.08 * s, 1.0 + 0.02 * s, 1.0 - 0.08 * s), 1.0 + 0.06 * s, 1.0 + 0.06 * s
        if kind == "early_frost":
            return (0.94, 0.99, 1.0 + 0.08 * s), 1.0 - 0.12 * s, 1.0 - 0.08 * s
        return (1.0, 1.0, 1.0), 1.0, 1.0

    # --- Forecasts & upwind rumors --------------------------------------------------------------------------
    def forecast_line(self, rng: random.Random | None = None) -> str | None:
        if not self.fronts:
            return None
        r = rng or self.rng
        f = r.choice(self.fronts)
        # Project 6 in-game hours ahead
        fx, fz = f.x + f.vx * 6.0, f.z + f.vz * 6.0
        dest = BIOME_PRETTY.get(_nearest_biome(fx, fz), "the valley")
        label = FRONT_LABELS.get(f.kind, f.kind)
        return f"a {label} is drifting {_compass_dir(f.vx, f.vz)} toward {dest}"

    def sample_rumor(self, biome_id: str | None = None, rng: random.Random | None = None) -> str | None:
        r = rng or self.rng
        candidates: list[str] = []
        # Mention post-rain flushes first if any exist
        soaked = [b for b, v in self.rain_soak.items() if v >= 0.45]
        if soaked:
            b = r.choice(soaked)
            candidates.append(f"after the rain in {BIOME_PRETTY.get(b, b)}, wild herbs and mushrooms are springing up thick")
        if self.fronts:
            f = r.choice(self.fronts)
            cur_b = BIOME_PRETTY.get(_nearest_biome(f.x, f.z), "the ridges")
            dest_b = BIOME_PRETTY.get(_nearest_biome(f.x + f.vx * 5.0, f.z + f.vz * 5.0), "the valley")
            label = FRONT_LABELS.get(f.kind, f.kind)
            if cur_b != dest_b:
                candidates.append(f"a {label} is rolling {_compass_dir(f.vx, f.vz)} out of {cur_b} toward {dest_b}")
            else:
                candidates.append(f"a {label} is sitting right over {cur_b}")
        if not candidates:
            return None
        return r.choice(candidates)

    # --- Persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "fronts": [f.to_list() for f in self.fronts[:MAX_FRONTS]],
            "rain_soak": {b: round(v, 3) for b, v in self.rain_soak.items() if v > 0.01},
            "season": self.season,
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        raw_fronts = data.get("fronts")
        if isinstance(raw_fronts, list):
            parsed = [WeatherFront.from_list(row) for row in raw_fronts[:MAX_FRONTS]]
            self.fronts = [f for f in parsed if f is not None]
        raw_soak = data.get("rain_soak")
        self.rain_soak = {b: 0.0 for b in BIOME_CENTERS}
        if isinstance(raw_soak, dict):
            for b, v in raw_soak.items():
                if b in self.rain_soak:
                    self.rain_soak[b] = _clamp(float(v), 0.0, 1.0)
        s = str(data.get("season", "spring"))
        if s in SEASON_FRONT_WEIGHTS:
            self.season = s
        self._ensure_fronts()
