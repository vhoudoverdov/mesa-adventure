"""Bramwell's shared herb garden: one tilled bed beside The Pinecrest Inn, rented per season.

Pure logic (no Ursina). The player asks Bramwell for a bed, plants a herb from their pack (the herb
is its own seed) and collects a few back once enough in-game time has passed. Nothing ticks: growth and
rent are both worked out from `WorldCalendar.total_hours`, and nothing ever toasts when a crop ripens.

Rent covers one 25-day season. The first time, the season in which Bramwell agrees is free. The bed can
be handed back at any time (fees stop, anything growing is lost); renting it again costs a season up
front unless the current one is already covered, so returning it never buys free seasons. While rent is due the
player cannot plant, but a growing crop is safe and can still be harvested; missed seasons never stack.
The rent can be paid to Bramwell in person or by the mercenary (`core.merc_errand`).
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from assets.items.cooking_items import add_ingredient_to_inventory
from assets.professions.core import RARITY_XP
from assets.professions.herbalism import HERB_BY_ID, can_gather_herb
from core.history import DAYS_PER_SEASON, HOURS_PER_DAY

SEASON_RENT_COPPER: int = 300
SEASON_HOURS: float = DAYS_PER_SEASON * HOURS_PER_DAY

# World (x, z) of each bed. Quests and other progress can unlock more by adding sites here.
BED_SITES: tuple[tuple[float, float], ...] = ((18.0, 122.0),)
BED_HALF_X: float = 1.2
BED_HALF_Z: float = 0.8
INTERACT_RADIUS: float = 1.9

# Rarity -> game hours to ripen. Rarities missing here (mythic) cannot be planted.
GROW_HOURS: dict[str, float] = {"common": 24.0, "uncommon": 48.0, "rare": 72.0}


def season_number(total_hours: float) -> int:
    """Count of whole seasons since Year 0, Day 0."""
    return int(max(0.0, total_hours) // SEASON_HOURS)


def plantable_herbs(inventory: Any) -> list[tuple[str, str, int]]:
    """`(herb_id, name, quantity)` for every non-shiny herb in the pack that a bed can grow."""
    totals: dict[str, int] = {}
    for bag in inventory.bags:
        for item in bag.slots:
            iid = str(getattr(item, "item_id", ""))
            herb = HERB_BY_ID.get(iid[4:]) if iid.startswith("ing_") else None
            if herb is not None and herb.rarity in GROW_HOURS:
                totals[herb.id] = totals.get(herb.id, 0) + int(item.quantity)
    return [(hid, HERB_BY_ID[hid].name, qty) for hid, qty in sorted(totals.items())]


def _take_one(inventory: Any, item_id: str) -> bool:
    for bag in inventory.bags:
        for idx, item in enumerate(bag.slots):
            if item is not None and item.item_id == item_id and item.quantity > 0:
                item.quantity -= 1
                if item.quantity <= 0:
                    bag.remove(idx)
                return True
    return False


@dataclass
class GardenBed:
    herb_id: str = ""
    planted_at: float = 0.0  # calendar total_hours

    @property
    def empty(self) -> bool:
        return not self.herb_id

    def hours_left(self, now: float) -> float:
        if self.empty:
            return 0.0
        need = GROW_HOURS[HERB_BY_ID[self.herb_id].rarity]
        return max(0.0, need - (now - self.planted_at))

    def stage(self, now: float) -> int:
        """0 = empty, 1 = sprout, 2 = half grown, 3 = ripe."""
        if self.empty:
            return 0
        left = self.hours_left(now)
        if left <= 0.0:
            return 3
        return 2 if left <= GROW_HOURS[HERB_BY_ID[self.herb_id].rarity] * 0.5 else 1


class GardenPlot:
    """The player's share of the inn garden."""

    def __init__(self) -> None:
        self.unlocked: bool = False
        self.paid_season: int = -1
        self.welcomed: bool = False  # the free first season has been used
        self.beds: list[GardenBed] = [GardenBed()]

    # --- rent ----------------------------------------------------------------------------
    def entry_fee(self, now: float) -> int:
        """Copper due on saying yes: nothing the first time or while this season is already covered."""
        if not self.welcomed or self.paid_season >= season_number(now):
            return 0
        return SEASON_RENT_COPPER

    def agree(self, now: float, currency: Any = None) -> tuple[bool, str]:
        """Bramwell hands over the bed, collecting `entry_fee` if there is one."""
        if self.unlocked:
            return False, "You already have a bed."
        fee = self.entry_fee(now)
        if fee:
            if currency is None or not currency.can_afford(fee):
                return False, f"The season's share is {fee}c - you don't have enough copper."
            currency.spend(fee)
        self.unlocked = self.welcomed = True
        self.paid_season = max(self.paid_season, season_number(now))
        return True, "The garden bed is yours."

    def surrender(self) -> None:
        """Hand the bed back: fees stop and whatever was growing stays behind."""
        self.unlocked = False
        self.beds = [GardenBed() for _ in self.beds]

    def rent_due(self, now: float) -> bool:
        return self.unlocked and season_number(now) > self.paid_season

    def pay_rent(self, currency: Any, now: float) -> tuple[bool, str]:
        if not self.rent_due(now):
            return False, "The garden is already paid up for this season."
        if not currency.can_afford(SEASON_RENT_COPPER):
            return False, f"The season's share is {SEASON_RENT_COPPER}c - you don't have enough copper."
        currency.spend(SEASON_RENT_COPPER)
        self.paid_season = season_number(now)
        return True, f"Paid Bramwell {SEASON_RENT_COPPER}c for this season's garden share."

    # --- beds ----------------------------------------------------------------------------
    def nearest_bed(self, px: float, pz: float) -> int | None:
        for idx, (x, z) in enumerate(BED_SITES[: len(self.beds)]):
            if (px - x) ** 2 + (pz - z) ** 2 <= INTERACT_RADIUS**2:
                return idx
        return None

    def plant(self, idx: int, herb_id: str, inventory: Any, now: float) -> tuple[bool, str]:
        herb = HERB_BY_ID.get(herb_id)
        if not self.unlocked:
            return False, "Ask Bramwell about the garden first."
        if self.rent_due(now):
            return False, "Your garden share is due. Settle up with Bramwell before planting."
        if not self.beds[idx].empty:
            return False, "Something is already growing there."
        if herb is None or herb.rarity not in GROW_HOURS or not _take_one(inventory, f"ing_{herb_id}"):
            return False, "You don't have a herb to plant."
        self.beds[idx] = GardenBed(herb_id, float(now))
        return True, f"Planted {herb.name}."

    def harvest(self, idx: int, inventory: Any, profile: Any, tool_tier: int, now: float) -> tuple[bool, str]:
        bed = self.beds[idx]
        if bed.stage(now) != 3:
            return False, "Nothing is ready to harvest."
        herb = HERB_BY_ID[bed.herb_id]
        ok, msg = can_gather_herb(SimpleNamespace(spec=herb), tool_tier)
        if not ok:
            return False, msg
        qty = 2 + zlib.crc32(f"{herb.id}:{bed.planted_at:.2f}".encode()) % 2
        if not add_ingredient_to_inventory(inventory, herb.id, qty):
            return False, "Your pack is full."
        xp = max(1, RARITY_XP.get(herb.rarity, 12) // 2)
        prof = profile.get_profession("herbalism")
        leveled = prof.add_xp(xp)
        self.beds[idx] = GardenBed()
        level_tag = f"  LEVEL UP! Herbalism Lv.{prof.level}" if leveled else ""
        return True, f"Harvested {qty}x {herb.name} +{xp} XP{level_tag}"

    # --- persistence ---------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "unlocked": self.unlocked,
            "paid_season": self.paid_season,
            "welcomed": self.welcomed,
            "beds": [{"herb_id": b.herb_id, "planted_at": round(b.planted_at, 4)} for b in self.beds],
        }

    def load_dict(self, data: Any) -> None:
        self.__init__()
        if not isinstance(data, dict):
            return
        try:
            self.unlocked = bool(data.get("unlocked", False))
            self.paid_season = int(data.get("paid_season", -1))
            self.welcomed = bool(data.get("welcomed", self.unlocked))
            beds = []
            for raw in list(data.get("beds") or [])[: len(BED_SITES)]:
                hid = str(raw.get("herb_id", ""))
                known = hid in HERB_BY_ID and HERB_BY_ID[hid].rarity in GROW_HOURS
                beds.append(GardenBed(hid, float(raw.get("planted_at", 0.0))) if known else GardenBed())
            self.beds = beds or [GardenBed()]
        except (TypeError, ValueError, AttributeError):
            self.__init__()
