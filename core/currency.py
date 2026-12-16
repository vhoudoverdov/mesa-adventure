"""WoW-style hierarchical currency system (Copper -> Silver -> Gold -> Platinum) and monster coin drops.

Conversion rates:
  100 Copper = 1 Silver
  100 Silver = 1 Gold
  100 Gold   = 1 Platinum
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any


COPPER_PER_SILVER = 100
COPPER_PER_GOLD = 10_000
COPPER_PER_PLATINUM = 1_000_000

CURRENCY_DROP_CHANCE = 0.72  # monsters won't always drop currency


def split_copper(total_copper: int) -> tuple[int, int, int, int]:
    """Decompose total copper into (platinum, gold, silver, copper)."""
    rem = max(0, int(total_copper))
    plat, rem = divmod(rem, COPPER_PER_PLATINUM)
    gold, rem = divmod(rem, COPPER_PER_GOLD)
    silver, copper = divmod(rem, COPPER_PER_SILVER)
    return plat, gold, silver, copper


def format_copper(total_copper: int) -> str:
    """Format a copper amount cleanly (e.g., '12c', '1s 25c', '2g 0s 5c', '1p 0g 0s 0c')."""
    plat, gold, silver, copper = split_copper(total_copper)
    parts: list[str] = []
    if plat:
        parts.append(f"{plat}p")
    if gold or parts:
        parts.append(f"{gold}g")
    if silver or parts:
        parts.append(f"{silver}s")
    parts.append(f"{copper}c")
    return " ".join(parts)


def format_copper_long(total_copper: int) -> str:
    """Format a copper amount in readable words (e.g., '9 copper', '1 silver 25 copper', '2 gold 5 copper')."""
    plat, gold, silver, copper = split_copper(total_copper)
    parts: list[str] = []
    if plat:
        parts.append(f"{plat} platinum")
    if gold:
        parts.append(f"{gold} gold")
    if silver:
        parts.append(f"{silver} silver")
    if copper or not parts:
        parts.append(f"{copper} copper")
    return " ".join(parts)


@dataclass
class Currency:
    """Abstract player currency pouch (takes 0 inventory grid slots)."""

    total_copper: int = 0

    def __post_init__(self) -> None:
        self.total_copper = max(0, int(self.total_copper))

    @property
    def platinum(self) -> int:
        return split_copper(self.total_copper)[0]

    @property
    def gold(self) -> int:
        return split_copper(self.total_copper)[1]

    @property
    def silver(self) -> int:
        return split_copper(self.total_copper)[2]

    @property
    def copper(self) -> int:
        return split_copper(self.total_copper)[3]

    def add(self, amount_copper: int) -> int:
        amt = max(0, int(amount_copper))
        self.total_copper += amt
        return self.total_copper

    def can_afford(self, cost_copper: int) -> bool:
        return self.total_copper >= max(0, int(cost_copper))

    def spend(self, cost_copper: int) -> bool:
        cost = max(0, int(cost_copper))
        if self.total_copper < cost:
            return False
        self.total_copper -= cost
        return True

    def format_short(self) -> str:
        return format_copper(self.total_copper)

    def to_dict(self) -> dict[str, Any]:
        return {"total_copper": self.total_copper}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | int | None) -> Currency:
        if isinstance(data, int):
            return cls(total_copper=max(0, data))
        if isinstance(data, dict):
            return cls(total_copper=max(0, int(data.get("total_copper", 0))))
        return cls(total_copper=0)


@dataclass
class CoinDrop:
    """A shiny bouncing currency coin dropped by a defeated monster that auto-pickups into the player."""

    drop_id: str
    amount_copper: int
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    ground_y: float
    age: float = 0.0
    pickup_delay: float = 0.48
    alive: bool = True

    @property
    def tier(self) -> str:
        if self.amount_copper >= COPPER_PER_PLATINUM:
            return "platinum"
        if self.amount_copper >= COPPER_PER_GOLD:
            return "gold"
        if self.amount_copper >= COPPER_PER_SILVER:
            return "silver"
        return "copper"


def roll_monster_currency_drop(
    monster: Any,
    rng: random.Random | None = None,
    *,
    drop_chance: float = CURRENCY_DROP_CHANCE,
) -> int:
    """Roll a random copper drop for a defeated monster (0 if no drop or non-aggressive).

    Rolled on the legacy scale then multiplied by `core.economy.INCOME_SCALE` (x4):
    - Ogres & Ogre Mages: 60-100 copper
    - All other aggressive monsters: 4-60 copper
    """
    from core.economy import scale_income

    if getattr(monster, "species_id", "") == "loot_chest":
        return 0
    if getattr(monster, "never_engages", False):
        return 0
    if getattr(monster, "temperament", "passive") != "aggressive":
        return 0

    r = rng or random
    if r.random() >= drop_chance:
        return 0

    sp_id = getattr(monster, "species_id", "")
    if sp_id in ("ogre", "ogre_mage"):
        return scale_income(r.randint(15, 25))
    return scale_income(r.randint(1, 15))
