"""Regional Faction & Settlement Standing (zero-GPU, engine-independent).

Tracks the player's standing (`-100..+100`) with four communities across the realm and the Far Shore:
  - `crownwatch`: Crownwatch Civic & Guard (notice-board turn-ins, escort defense)
  - `greenwood`: Forestmen & The Greenwood Fence (paying the dusk toll, fencing, dark-forest favors)
  - `exiled`: Gallowmere Exiled Circle (daily visits to the cemetery and errands for its necromancers)
  - `hearthwind`: Hearthwind Clans of the Far Shore (savannah hunting and gathering, camp visits, barter)

Standing unlocks subtle, non-flippable world perks (Fence door-fee discount and slightly better buy rate,
maritime trade bonus, NPC standing remarks) and logs tier milestones silently to the Chronicle (never toasts).

Persisted by `EmergenceManager` under `"factions"`.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

STANDING_MIN: int = -100
STANDING_MAX: int = 100


@dataclass(frozen=True)
class FactionSpec:
    faction_id: str
    name: str
    home_biome: str
    blurb: str


FACTION_SPECS: tuple[FactionSpec, ...] = (
    FactionSpec("crownwatch", "Crownwatch Civic", "crownwatch", "the watch, archivists, and Faire stewards"),
    FactionSpec("greenwood", "Greenwood Circle", "dark_forest", "the Forestmen of the canopy road and the Fence"),
    FactionSpec("exiled", "Gallowmere Exiles", "fen", "the shunned scholars keeping vigil in Gallowmere"),
    FactionSpec("hearthwind", "Hearthwind Clans", "far_shore", "the felt-yurt hunters and herders of Ember Savannah"),
)
FACTION_BY_ID: dict[str, FactionSpec] = {f.faction_id: f for f in FACTION_SPECS}

# Ordered `(min_score, tier_name)` thresholds
STANDING_TIERS: tuple[tuple[int, str], ...] = (
    (-100, "Hostile"),
    (-25, "Wary"),
    (0, "Neutral"),
    (20, "Cordial"),
    (50, "Trusted"),
    (80, "Sworn"),
)


def tier_for_score(score: int) -> str:
    tier = "Neutral"
    for lo, name in STANDING_TIERS:
        if score >= lo:
            tier = name
    return tier


class FactionStandingSim:
    """Tracks player standing across regional communities and computes subtle gameplay modifiers."""

    def __init__(self) -> None:
        self.scores: dict[str, int] = {f.faction_id: 0 for f in FACTION_SPECS}
        self._recent_milestones: list[str] = []
        self._last_visit_day: dict[str, int] = {}

    def first_visit_today(self, npc_id: str, day: int) -> bool:
        """True once per calendar day and person (`day` counts from the start of the world)."""
        if self._last_visit_day.get(npc_id) == int(day):
            return False
        self._last_visit_day[npc_id] = int(day)
        return True

    def exile_gift_count(self) -> int:
        """Grave-grown fen herbs an exile presses on a welcome visitor (once a day)."""
        s = self.score("exiled")
        return 2 if s >= 50 else (1 if s >= 20 else 0)

    def score(self, faction_id: str) -> int:
        return int(self.scores.get(str(faction_id), 0))

    def tier(self, faction_id: str) -> str:
        return tier_for_score(self.score(faction_id))

    def adjust(self, faction_id: str, delta: int, *, reason: str = "") -> tuple[int, str | None]:
        """Shift standing by `delta`. Returns `(new_score, chronicle_line | None)` on tier transitions."""
        fid = str(faction_id)
        if fid not in FACTION_BY_ID or delta == 0:
            return self.score(fid), None
        old = self.score(fid)
        old_tier = tier_for_score(old)
        new = max(STANDING_MIN, min(STANDING_MAX, old + int(delta)))
        self.scores[fid] = new
        new_tier = tier_for_score(new)
        if new_tier != old_tier:
            spec = FACTION_BY_ID[fid]
            why = f" ({reason})" if reason else ""
            line = f"Your standing with {spec.name} is now {new_tier}{why}."
            self._recent_milestones.append(f"{spec.name} now regard you as {new_tier}")
            if len(self._recent_milestones) > 6:
                self._recent_milestones = self._recent_milestones[-6:]
            return new, line
        return new, None

    # --- Subtle, anti-flip gameplay modifiers --------------------------------------------------------------
    def fence_fee_multiplier(self) -> float:
        """Greenwood standing lowers (or raises if hostile) the Greenwood Fence nightly door fee."""
        s = self.score("greenwood")
        if s >= 50:
            return 0.50
        if s >= 20:
            return 0.75
        if s <= -25:
            return 1.25
        return 1.0

    def fence_buy_rate_bonus(self) -> float:
        """Extra share of fair value paid by the Fence (capped at +0.07 so 0.55+0.07=0.62 stays non-flippable)."""
        s = self.score("greenwood")
        if s >= 80:
            return 0.07
        if s >= 50:
            return 0.05
        if s >= 20:
            return 0.03
        return 0.0

    def notice_reward_multiplier(self) -> float:
        """Crownwatch standing nudges Notice Board copper appreciation up to +12%."""
        s = self.score("crownwatch")
        if s >= 80:
            return 1.12
        if s >= 50:
            return 1.08
        if s >= 20:
            return 1.04
        return 1.0

    def hearthwind_trade_bonus(self) -> float:
        """Hearthwind standing nudges Far Shore maritime exchange value up to +15%."""
        s = self.score("hearthwind")
        if s >= 80:
            return 1.15
        if s >= 50:
            return 1.10
        if s >= 20:
            return 1.05
        return 1.0

    def sample_rumor(self, rng: random.Random | None = None) -> str | None:
        r = rng or random
        if self._recent_milestones and r.random() < 0.65:
            return r.choice(self._recent_milestones)
        notable = [f for f in FACTION_SPECS if abs(self.score(f.faction_id)) >= 20]
        if not notable:
            return None
        spec = r.choice(notable)
        t = self.tier(spec.faction_id)
        return f"folk among {spec.name} speak of you as {t}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "scores": {k: int(v) for k, v in self.scores.items() if int(v) != 0},
            "milestones": list(self._recent_milestones[-6:]),
            "visits": dict(self._last_visit_day),
        }

    def load_dict(self, data: Any) -> None:
        self.scores = {f.faction_id: 0 for f in FACTION_SPECS}
        self._recent_milestones = []
        if not isinstance(data, dict):
            return
        raw = data.get("scores")
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k in self.scores and isinstance(v, (int, float)) and not isinstance(v, bool):
                    self.scores[k] = max(STANDING_MIN, min(STANDING_MAX, int(v)))
        raw_v = data.get("visits")
        self._last_visit_day = {str(k): int(v) for k, v in raw_v.items()} if isinstance(raw_v, dict) else {}
        raw_m = data.get("milestones")
        if isinstance(raw_m, list):
            self._recent_milestones = [str(m) for m in raw_m][-6:]
