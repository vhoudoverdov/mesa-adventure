"""Weekly mercenary wages: a recurring coin sink for keeping a sellsword on contract.

The hire fee covers the first week. Every `WAGE_PERIOD_DAYS` in-game days after that the wage is taken from the
player's purse; if they cannot cover it the mercenary says so, fades out and goes back to Captain Vane, keeping
level, gear and bag in `core.merc_roster` until re-hired (no back pay, the normal hire fee applies).

The week is tracked as in-game hours left (`PlayerProfile.merc_wage_hours_left`), never as a calendar date:
`WorldCalendar` restarts at day 0 each session, so only a countdown survives a save/reload.

Pure logic (no Ursina). `main.py` settles wages only while the player is outdoors and the mercenary is present
(not away on an errand), and owns the fade-out (`core.merc_errand.MercErrand.depart`).
"""
from __future__ import annotations

from typing import Any

WAGE_PERIOD_DAYS: int = 7
WAGE_PERIOD_HOURS: float = WAGE_PERIOD_DAYS * 24.0
WAGE_HIRE_FRACTION: float = 0.10  # weekly wage at starting level, as a share of the hire fee
WAGE_LEVEL_STEP: float = 0.05     # +5% of that base per level above the starting level

DEPARTURE_LINES: dict[str, str] = {
    "merc_barbarian": "No coin, no axe. Find me by Captain Vane when your purse is heavier.",
    "merc_rogue": "I don't work on credit. You'll find me with Captain Vane.",
    "merc_hedge_mage": "My reagents won't buy themselves. I'll be waiting with Captain Vane.",
    "merc_bard": "An unpaid song ends early! Look for me beside Captain Vane.",
}
DEFAULT_DEPARTURE_LINE: str = "My wages are unpaid. I'll be with Captain Vane."


def weekly_wage(hire_cost_copper: int, levels_gained: int = 0) -> int:
    base = max(0, int(hire_cost_copper)) * WAGE_HIRE_FRACTION
    return int(round(base * (1.0 + WAGE_LEVEL_STEP * max(0, int(levels_gained)))))


def tick(hours_left: float | None, game_hours: float) -> float | None:
    """Run the countdown down by elapsed world time (``None`` = no week started)."""
    if hours_left is None:
        return None
    return max(0.0, hours_left - max(0.0, game_hours))


def settle(hours_left: float | None, wage: int, currency: Any) -> tuple[str, float]:
    """Returns `(status, hours_left)`; status is ``"not_due"``, ``"paid"`` or ``"unpaid"``.

    A missing countdown (a save from before wages existed) starts a full free week. A long gap charges one wage.
    """
    if hours_left is None:
        return "not_due", WAGE_PERIOD_HOURS
    if hours_left > 0.0:
        return "not_due", hours_left
    if not currency.spend(wage):
        return "unpaid", 0.0
    return "paid", WAGE_PERIOD_HOURS
