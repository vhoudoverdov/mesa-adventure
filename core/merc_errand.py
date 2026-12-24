"""Mercenary errands: paid quest turn-ins and garden-rent trips for players with a hired mercenary.

The player pays a fee (from the Quest Log page) and the mercenary turns in every completed quest on
their behalf, then vanishes ("Be right back...") for a while. The model is removed from the world,
the mercenary health bar shows an hourglass in a different colour, and after the timer expires the
mercenary fades back in beside the player -- but only once the player is *outdoors* (overworld). If the
player is indoors/in a tomb when the timer ends, the errand waits (state ``waiting``) until they exit.

This module is pure logic (no Ursina) so it is unit-testable headless. `main.py` owns the state
(`Game._errand`), removes/restores the mercenary from the monster lists and drives the visuals; the
fade is exposed as `fade_scale` (applied by `assets/combat/visuals.py` `_apply_errand_fade` via `Monster.errand_fade`: stealth-style ghosting to invisibility).

Persistence: the mercenary itself stays in `profile.mercenary_data` (written from `errand.merc`);
`profile.merc_errand` only stores the timer/state (see `to_dict` / `from_dict`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

FADE_S: float = 1.4  # fade-out / fade-in duration (seconds)
BASE_DURATION_S: float = 60.0
PER_QUEST_DURATION_S: float = 30.0
MAX_DURATION_S: float = 300.0
FEE_FRACTION: float = 0.25  # of each quest's copper reward
MIN_FEE_PER_QUEST: int = 20  # copper

LEAVING = "leaving"
AWAY = "away"
WAITING = "waiting"  # timer done; holding until the player is outdoors
RETURNING = "returning"

OUTDOOR_ZONE = "overworld"


def errand_fee(reward_coppers: list[int] | tuple[int, ...]) -> int:
    """Total copper fee for turning in quests that pay `reward_coppers` each."""
    return sum(max(MIN_FEE_PER_QUEST, int(round(max(0, int(r)) * FEE_FRACTION))) for r in reward_coppers)


def errand_duration(quest_count: int) -> float:
    return min(MAX_DURATION_S, BASE_DURATION_S + PER_QUEST_DURATION_S * max(0, int(quest_count) - 1))


def in_combat(merc: Any, monsters: Any) -> bool:
    """True while the mercenary or any hostile is engaged in a fight (errands cannot start then)."""
    if getattr(merc, "engaged", False):
        return True
    return any(
        getattr(m, "alive", False)
        and not getattr(m, "removed", False)
        and not getattr(m, "is_player_ally", False)
        and getattr(m, "family", "") != "destructible"
        and not getattr(m, "never_engages", False)
        and getattr(m, "engaged", False)
        for m in (monsters or ())
    )


def is_outdoors(zone_id: str) -> bool:
    return zone_id == OUTDOOR_ZONE


def format_clock(seconds: float) -> str:
    s = max(0, int(seconds + 0.999))
    return f"{s // 60}:{s % 60:02d}"


@dataclass
class MercErrand:
    """One in-flight errand. `merc` is the live Mercenary object (not in any monster list while away)."""

    merc: Any
    total_s: float
    remaining_s: float
    fee: int = 0
    quest_count: int = 0
    state: str = LEAVING
    fade_t: float = 0.0  # seconds elapsed within the current leaving/returning fade
    departing: bool = False  # unpaid wages: fade out for good (never persisted as an errand)
    kind: str = "quests"  # "quests" turn-in, or "rent" (Bramwell's garden share)

    @classmethod
    def depart(cls, merc: Any) -> "MercErrand":
        """A one-way fade-out (`core.merc_wages`): the caller drops the errand on the ``"gone"`` event."""
        return cls(merc=merc, total_s=0.0, remaining_s=0.0, departing=True)

    @classmethod
    def start(cls, merc: Any, quest_count: int, fee: int, kind: str = "quests") -> "MercErrand":
        dur = errand_duration(quest_count)
        return cls(merc=merc, total_s=dur, remaining_s=dur, fee=int(fee), quest_count=int(quest_count), kind=kind)

    # --- queries -------------------------------------------------------------------------
    @property
    def merc_in_world(self) -> bool:
        """True while the mercenary model should exist (fading out or fading back in)."""
        return self.state in (LEAVING, RETURNING)

    @property
    def fade_scale(self) -> float:
        """Visibility 1.0 -> 0.0 while leaving (ghosts out like Vex's stealth), 0.0 -> 1.0 while returning."""
        p = max(0.0, min(1.0, self.fade_t / FADE_S))
        if self.state == LEAVING:
            return 1.0 - p
        if self.state == RETURNING:
            return p
        return 1.0

    @property
    def progress(self) -> float:
        """0..1 completion of the away timer (1.0 once waiting/returning)."""
        if self.state in (WAITING, RETURNING):
            return 1.0
        if self.total_s <= 0.0:
            return 1.0
        return max(0.0, min(1.0, 1.0 - self.remaining_s / self.total_s))

    def label(self, short_name: str) -> str:
        if self.state == WAITING:
            return f"{short_name} · Waiting for you outdoors"
        if self.state == RETURNING:
            return f"{short_name} · Returning..."
        return f"{short_name} · Errand {format_clock(self.remaining_s)}"

    # --- simulation ----------------------------------------------------------------------
    def tick(self, dt: float, zone_id: str) -> str | None:
        """Advance the errand by `dt` seconds. Returns an event name or None.

        Events: ``"gone"`` (fade-out finished: remove the model), ``"return"`` (timer done and player is
        outdoors: respawn the mercenary beside the player), ``"back"`` (fade-in finished: errand over).
        """
        dt = max(0.0, float(dt))
        if self.state == LEAVING:
            self.fade_t += dt
            if self.fade_t >= FADE_S:
                self.state = AWAY
                self.fade_t = 0.0
                return "gone"
            return None
        if self.state == AWAY:
            self.remaining_s = max(0.0, self.remaining_s - dt)
            if self.remaining_s > 0.0:
                return None
            self.state = WAITING
        if self.state == WAITING:
            if is_outdoors(zone_id):
                self.state = RETURNING
                self.fade_t = 0.0
                return "return"
            return None
        if self.state == RETURNING:
            self.fade_t += dt
            if self.fade_t >= FADE_S:
                return "back"
        return None

    # --- persistence ---------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        # A fade in progress is saved as its stable neighbour: leaving -> away, returning -> waiting.
        state = {LEAVING: AWAY, RETURNING: WAITING}.get(self.state, self.state)
        return {
            "state": state,
            "total_s": round(float(self.total_s), 2),
            "remaining_s": round(float(self.remaining_s), 2),
            "fee": int(self.fee),
            "quest_count": int(self.quest_count),
            "kind": self.kind,
        }

    @classmethod
    def from_dict(cls, data: Any, merc: Any) -> "MercErrand | None":
        if not isinstance(data, dict) or merc is None:
            return None
        state = data.get("state")
        if state not in (AWAY, WAITING):
            state = AWAY
        try:
            total = max(1.0, float(data.get("total_s", BASE_DURATION_S)))
            remaining = max(0.0, min(total, float(data.get("remaining_s", total))))
            return cls(
                merc=merc,
                total_s=total,
                remaining_s=remaining if state == AWAY else 0.0,
                fee=max(0, int(data.get("fee", 0))),
                quest_count=max(0, int(data.get("quest_count", 0))),
                state=state,
                kind="rent" if data.get("kind") == "rent" else "quests",
            )
        except (TypeError, ValueError):
            return None
