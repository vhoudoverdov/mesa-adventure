"""Season rent shared by the Pinecrest Inn's player plots (`core.garden_plot`, `core.fish_pond`).

Rent covers one 25-day season. The first time, the season in which Bramwell agrees is free. A plot can be
handed back at any time; renting it again costs a season up front unless the current one is already
covered, so returning it never buys free seasons. Missed seasons never stack. Nothing ticks or toasts.
"""
from __future__ import annotations

from typing import Any

from core.history import DAYS_PER_SEASON, HOURS_PER_DAY

SEASON_RENT_COPPER: int = 300
SEASON_HOURS: float = DAYS_PER_SEASON * HOURS_PER_DAY


def season_number(total_hours: float) -> int:
    """Count of whole seasons since Year 0, Day 0."""
    return int(max(0.0, total_hours) // SEASON_HOURS)


class SeasonLease:
    """Rent state; subclasses name the plot and clear its contents in `surrender`."""

    LABEL = "plot"  # "garden", "pond": used in the rent messages
    THING = "plot"  # "garden bed", "fish pond"

    def __init__(self) -> None:
        self.unlocked: bool = False
        self.paid_season: int = -1
        self.welcomed: bool = False  # the free first season has been used

    def entry_fee(self, now: float) -> int:
        """Copper due on saying yes: nothing the first time or while this season is already covered."""
        if not self.welcomed or self.paid_season >= season_number(now):
            return 0
        return SEASON_RENT_COPPER

    def agree(self, now: float, currency: Any = None) -> tuple[bool, str]:
        """Bramwell hands it over, collecting `entry_fee` if there is one."""
        if self.unlocked:
            return False, f"You already have the {self.THING}."
        fee = self.entry_fee(now)
        if fee:
            if currency is None or not currency.can_afford(fee):
                return False, f"The season's share is {fee}c - you don't have enough copper."
            currency.spend(fee)
        self.unlocked = self.welcomed = True
        self.paid_season = max(self.paid_season, season_number(now))
        return True, f"The {self.THING} is yours."

    def surrender(self) -> None:
        self.unlocked = False

    def rent_due(self, now: float) -> bool:
        return self.unlocked and season_number(now) > self.paid_season

    def pay_rent(self, currency: Any, now: float) -> tuple[bool, str]:
        if not self.rent_due(now):
            return False, f"The {self.LABEL} is already paid up for this season."
        if not currency.can_afford(SEASON_RENT_COPPER):
            return False, f"The season's share is {SEASON_RENT_COPPER}c - you don't have enough copper."
        currency.spend(SEASON_RENT_COPPER)
        self.paid_season = season_number(now)
        return True, f"Paid Bramwell {SEASON_RENT_COPPER}c for this season's {self.LABEL} share."

    def lease_dict(self) -> dict[str, Any]:
        return {"unlocked": self.unlocked, "paid_season": self.paid_season, "welcomed": self.welcomed}

    def load_lease(self, data: dict[str, Any]) -> None:
        self.unlocked = bool(data.get("unlocked", False))
        self.paid_season = int(data.get("paid_season", -1))
        self.welcomed = bool(data.get("welcomed", self.unlocked))
