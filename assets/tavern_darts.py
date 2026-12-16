"""Engine-agnostic Tavern Wall Darts skill mini-game (two-tap aim & 3-dart scoring).

Played immersively in first-person looking down the under-stairs Darts Corridor
toward the dartboard mounted on the far-left West wall of The Pinecrest Inn.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from core.currency import Currency, format_copper


DARTS_WAGER_OPTIONS: tuple[int, ...] = (0, 20, 60, 200)
DARTS_PER_ROUND: int = 3
BOARD_RADIUS: float = 0.54  # meters in world space (matches 3D dartboard visual)


@dataclass(frozen=True)
class DartThrowResult:
    u: float          # normalized horizontal offset (-1.15 .. +1.15, 0 = center)
    v: float          # normalized vertical offset (-1.15 .. +1.15, 0 = center)
    points: int
    zone_label: str


def score_dart_hit(u: float, v: float) -> DartThrowResult:
    """Score a dart landing at normalized board coordinates `(u, v)` (radius 1.0 = board edge)."""
    r = math.hypot(u, v)
    if r <= 0.14:
        return DartThrowResult(u, v, 50, "BULLSEYE! (50)")
    if r <= 0.30:
        return DartThrowResult(u, v, 25, "Outer Bull (25)")
    if r <= 0.56:
        return DartThrowResult(u, v, 20, "Inner Ring (20)")
    if r <= 0.80:
        return DartThrowResult(u, v, 15, "Mid Ring (15)")
    if r <= 1.02:
        return DartThrowResult(u, v, 10, "Outer Ring (10)")
    return DartThrowResult(u, v, 0, "Miss! (0)")


class TavernDartsSession:
    """Two-tap skill aiming state machine for a 3-dart tavern match."""

    IDLE = "idle"
    WAGER = "wager"
    AIM_H = "aim_h"
    AIM_V = "aim_v"
    FLYING = "flying"
    SHOWDOWN = "showdown"

    FLIGHT_DURATION = 0.42

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)
        self.state: str = self.IDLE
        self.opponent_name: str = "Bramwell"
        self.wager_idx: int = 1
        self.wager_copper: int = 5

        self.aim_u: float = 0.0
        self.aim_v: float = 0.0
        self._sweep_t: float = 0.0
        self.flight_timer: float = 0.0

        self.throws: list[DartThrowResult] = []
        self.pending_throw: DartThrowResult | None = None
        self.opp_score: int = 0
        self.best_score: int = 0

        self.outcome: str = ""  # "win" | "lose" | "draw" | ""
        self.outcome_text: str = ""
        self.last_hit_text: str = ""

    @property
    def is_active(self) -> bool:
        return self.state != self.IDLE

    @property
    def player_score(self) -> int:
        return sum(t.points for t in self.throws)

    @property
    def darts_remaining(self) -> int:
        return max(0, DARTS_PER_ROUND - len(self.throws))

    def start(self, opponent_name: str, currency: Currency) -> None:
        self.opponent_name = opponent_name
        self.state = self.WAGER
        self.throws.clear()
        self.pending_throw = None
        self.aim_u = 0.0
        self.aim_v = 0.0
        self._sweep_t = 0.0
        self.flight_timer = 0.0
        self.outcome = ""
        self.outcome_text = ""
        self.last_hit_text = ""
        # Roll a fair, beatable tavern patron score (typically 45-85 across 3 darts)
        self.opp_score = sum(self.rng.choice((10, 15, 15, 20, 20, 25, 25, 50)) for _ in range(DARTS_PER_ROUND))
        self.wager_idx = 1 if currency.total_copper >= DARTS_WAGER_OPTIONS[1] else 0
        self.wager_copper = DARTS_WAGER_OPTIONS[self.wager_idx]

    def stop(self) -> None:
        self.state = self.IDLE
        self.throws.clear()
        self.pending_throw = None

    def select_wager_index(self, idx: int, currency: Currency) -> tuple[bool, str]:
        if self.state != self.WAGER or not (0 <= idx < len(DARTS_WAGER_OPTIONS)):
            return False, ""
        amt = DARTS_WAGER_OPTIONS[idx]
        if amt > currency.total_copper:
            return False, f"Need {format_copper(amt)} to wager that amount!"
        self.wager_idx = idx
        self.wager_copper = amt
        lbl = "Friendly (0c)" if amt == 0 else format_copper(amt)
        return True, f"Darts wager set to {lbl}"

    def confirm_wager_and_begin(self, currency: Currency) -> tuple[bool, str]:
        if self.state != self.WAGER:
            return False, ""
        if self.wager_copper > currency.total_copper:
            self.wager_idx = 0
            self.wager_copper = 0
            return False, "Not enough copper—switched to Friendly (0c)!"
        if self.wager_copper > 0:
            currency.spend(self.wager_copper)
        self.throws.clear()
        self.pending_throw = None
        self.last_hit_text = ""
        self._begin_next_dart()
        return True, "Step up to the oche — aim your first dart!"

    def _begin_next_dart(self) -> None:
        self.state = self.AIM_H
        self._sweep_t = self.rng.uniform(0.0, math.pi * 2.0)
        self.aim_u = 0.0
        self.aim_v = 0.0

    def trigger_action(self, currency: Currency) -> tuple[bool, str]:
        """Handle [Space]/[Enter]/[LMB] across all darts phases."""
        if self.state == self.WAGER:
            return self.confirm_wager_and_begin(currency)
        if self.state == self.AIM_H:
            self.state = self.AIM_V
            self._sweep_t = self.rng.uniform(0.0, math.pi * 2.0)
            return True, ""
        if self.state == self.AIM_V:
            self.pending_throw = score_dart_hit(self.aim_u, self.aim_v)
            self.state = self.FLYING
            self.flight_timer = 0.0
            return True, ""
        if self.state == self.SHOWDOWN:
            self.start(self.opponent_name, currency)
            return True, ""
        return False, ""

    def _resolve_showdown(self, currency: Currency) -> str:
        p = self.player_score
        o = self.opp_score
        if p > self.best_score:
            self.best_score = p
        if p > o:
            self.outcome = "win"
            if self.wager_copper > 0:
                currency.add(self.wager_copper * 2)
                self.outcome_text = f"YOU WIN! {p} vs {o} (+{format_copper(self.wager_copper)})"
            else:
                self.outcome_text = f"YOU WIN! {p} vs {o} (Friendly)"
        elif o > p:
            self.outcome = "lose"
            if self.wager_copper > 0:
                self.outcome_text = f"{self.opponent_name} WINS! {o} vs {p} (-{format_copper(self.wager_copper)})"
            else:
                self.outcome_text = f"{self.opponent_name} WINS! {o} vs {p} (Friendly)"
        else:
            self.outcome = "draw"
            if self.wager_copper > 0:
                currency.add(self.wager_copper)
                self.outcome_text = f"DRAW! Both scored {p} ({format_copper(self.wager_copper)} returned)"
            else:
                self.outcome_text = f"DRAW! Both scored {p}"
        self.state = self.SHOWDOWN
        return self.outcome

    def update(self, dt: float, currency: Currency) -> bool:
        """Tick crosshair sweep & dart flight. Returns True on the exact tick SHOWDOWN resolves."""
        if not self.is_active:
            return False
        dt = min(dt, 0.05)

        if self.state == self.AIM_H:
            # Slightly brisker sweep on dart 2 & 3 for fun rising tension!
            spd = 2.6 + len(self.throws) * 0.35
            self._sweep_t += dt * spd
            self.aim_u = math.sin(self._sweep_t) * 1.08
        elif self.state == self.AIM_V:
            spd = 2.9 + len(self.throws) * 0.35
            self._sweep_t += dt * spd
            self.aim_v = math.sin(self._sweep_t) * 1.08
        elif self.state == self.FLYING:
            self.flight_timer += dt
            if self.flight_timer >= self.FLIGHT_DURATION:
                if self.pending_throw is not None:
                    self.throws.append(self.pending_throw)
                    self.last_hit_text = self.pending_throw.zone_label
                    self.pending_throw = None
                if len(self.throws) >= DARTS_PER_ROUND:
                    self._resolve_showdown(currency)
                    return True
                self._begin_next_dart()
        return False
