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
from core.season_lease import SEASON_HOURS, SEASON_RENT_COPPER, SeasonLease, season_number

# World (x, z) of each bed. Quests and other progress can unlock more by adding sites here.
BED_SITES: tuple[tuple[float, float], ...] = ((18.0, 122.0),)
BED_HALF_X: float = 1.2
BED_HALF_Z: float = 0.8
INTERACT_RADIUS: float = 1.9

# Compost bin tucked just outside the east fence of Bramwell's garden.
COMPOST_POS: tuple[float, float] = (21.6, 122.0)
COMPOST_REACH: float = 1.9
MAX_COMPOST_CHARGES: int = 5
COMPOST_SPEED_MULT: float = 0.80  # 20% faster growth when planted on composted soil

# Daily watering: once per calendar day (or auto-watered by Pinecrest rain).
WATER_HOURS_BONUS: float = 6.0
WATER_SHINY_BONUS: float = 0.06
MAX_WATER_SHINY_BONUS: float = 0.25
SHINY_SEED_BONUS: float = 0.35
MAX_SHINY_BOOST: float = 0.50

# Rarity -> game hours to ripen. Rarities missing here (mythic) cannot be planted.
GROW_HOURS: dict[str, float] = {"common": 24.0, "uncommon": 48.0, "rare": 72.0}


def calendar_day(now: float) -> int:
    return max(0, int(float(now) // 24.0))


def compostable_items(inventory: Any) -> list[tuple[str, str, int, int]]:
    """`(item_id, name, qty_owned, need_per_charge)` for items the compost bin accepts."""
    totals: dict[str, tuple[str, int, int]] = {}
    for bag in inventory.bags:
        for item in bag.slots:
            if item is None or getattr(item, "equipped", False):
                continue
            iid = str(getattr(item, "item_id", ""))
            qty = int(getattr(item, "quantity", 0))
            if qty <= 0:
                continue
            if iid == "rg_murky_sludge":
                prev = totals.get(iid, (item.name, 0, 1))
                totals[iid] = (prev[0], prev[1] + qty, 1)
            elif iid.startswith("ing_") and not iid.endswith("_shiny"):
                herb = HERB_BY_ID.get(iid[4:])
                if herb is not None and herb.rarity == "common":
                    prev = totals.get(iid, (herb.name, 0, 2))
                    totals[iid] = (prev[0], prev[1] + qty, 2)
    return [
        (iid, name, qty, need)
        for iid, (name, qty, need) in sorted(totals.items())
        if qty >= need
    ]


def plantable_herbs(inventory: Any) -> list[tuple[str, str, int]]:
    """`(herb_key, name, quantity)` for every herb (normal or shiny) in the pack that a bed can grow."""
    totals: dict[tuple[str, bool], int] = {}
    for bag in inventory.bags:
        for item in bag.slots:
            if item is None:
                continue
            qty = int(getattr(item, "quantity", 0))
            if qty <= 0:
                continue
            iid = str(getattr(item, "item_id", ""))
            if not iid.startswith("ing_"):
                continue
            is_shiny = iid.endswith("_shiny")
            raw_id = iid[4:-6] if is_shiny else iid[4:]
            herb = HERB_BY_ID.get(raw_id)
            if herb is not None and herb.rarity in GROW_HOURS:
                key = (herb.id, is_shiny)
                totals[key] = totals.get(key, 0) + qty
    out: list[tuple[str, str, int]] = []
    for (hid, is_shiny), qty in sorted(totals.items()):
        herb = HERB_BY_ID[hid]
        if is_shiny:
            out.append((f"{hid}_shiny", f"Shiny {herb.name}", qty))
        else:
            out.append((hid, herb.name, qty))
    return out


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
    watered_day: int = -1    # last calendar day watered (manual or rain)
    water_bonus_hours: float = 0.0
    shiny_boost: float = 0.0
    composted: bool = False
    festival_seed: bool = False
    shiny_seed: bool = False

    @property
    def empty(self) -> bool:
        return not self.herb_id

    def total_grow_hours(self) -> float:
        if self.empty:
            return 0.0
        base = GROW_HOURS[HERB_BY_ID[self.herb_id].rarity]
        return base * COMPOST_SPEED_MULT if self.composted else base

    def watered_today(self, now: float) -> bool:
        return not self.empty and self.watered_day == calendar_day(now)

    def hours_left(self, now: float) -> float:
        if self.empty:
            return 0.0
        need = self.total_grow_hours()
        elapsed = (now - self.planted_at) + self.water_bonus_hours
        return max(0.0, need - elapsed)

    def stage(self, now: float) -> int:
        """0 = empty, 1 = sprout, 2 = half grown, 3 = ripe."""
        if self.empty:
            return 0
        left = self.hours_left(now)
        if left <= 0.0:
            return 3
        return 2 if left <= self.total_grow_hours() * 0.5 else 1


class GardenPlot(SeasonLease):
    """The player's share of the inn garden."""

    LABEL = "garden"
    THING = "garden bed"

    def __init__(self) -> None:
        super().__init__()
        self.beds: list[GardenBed] = [GardenBed()]
        self.compost_charges: int = 0

    def surrender(self) -> None:
        """Hand the bed back: fees stop and whatever was growing stays behind."""
        super().surrender()
        self.beds = [GardenBed() for _ in self.beds]

    def has_blooming_crop(self, now: float) -> bool:
        """True if any bed currently holds a living 'bloom'-shaped herb (speeds up the Apiary Beehive)."""
        for bed in self.beds:
            if bed.empty:
                continue
            herb = HERB_BY_ID.get(bed.herb_id)
            if herb is not None and getattr(herb, "shape", "") == "bloom" and bed.stage(now) >= 1:
                return True
        return False

    # --- beds & compost ------------------------------------------------------------------
    def nearest_bed(self, px: float, pz: float) -> int | None:
        for idx, (x, z) in enumerate(BED_SITES[: len(self.beds)]):
            if (px - x) ** 2 + (pz - z) ** 2 <= INTERACT_RADIUS**2:
                return idx
        return None

    def near_compost(self, px: float, pz: float) -> bool:
        cx, cz = COMPOST_POS
        return (px - cx) ** 2 + (pz - cz) ** 2 <= COMPOST_REACH**2

    def add_compost(self, item_id: str, inventory: Any) -> tuple[bool, str]:
        if not self.unlocked:
            return False, "Ask Bramwell about the garden first."
        if self.compost_charges >= MAX_COMPOST_CHARGES:
            return False, f"The compost bin is full ({MAX_COMPOST_CHARGES}/{MAX_COMPOST_CHARGES})."
        options = {iid: (name, qty, need) for iid, name, qty, need in compostable_items(inventory)}
        entry = options.get(item_id)
        if entry is None:
            return False, "You don't have enough of that to compost."
        name, _qty, need = entry
        for _ in range(need):
            if not _take_one(inventory, item_id):
                return False, "Missing compost ingredients."
        self.compost_charges = min(MAX_COMPOST_CHARGES, self.compost_charges + 1)
        return True, f"Composted {need}x {name}. Rich soil ready ({self.compost_charges}/{MAX_COMPOST_CHARGES})."

    def water(self, idx: int, now: float, *, is_rain: bool = False) -> tuple[bool, str]:
        bed = self.beds[idx]
        if bed.empty:
            return False, "Nothing is planted there to water."
        if bed.stage(now) >= 3:
            return False, "This crop is already ripe for harvest."
        day = calendar_day(now)
        if bed.watered_day == day:
            return False, "Already watered today."
        bed.watered_day = day
        bed.water_bonus_hours += WATER_HOURS_BONUS
        cap = MAX_SHINY_BOOST if (bed.shiny_seed or bed.festival_seed) else MAX_WATER_SHINY_BONUS
        bed.shiny_boost = max(bed.shiny_boost, min(cap, bed.shiny_boost + WATER_SHINY_BONUS))
        herb = HERB_BY_ID[bed.herb_id]
        if is_rain:
            return True, f"Pinecrest rain watered your {herb.name}."
        return True, f"Watered {herb.name} (-{int(WATER_HOURS_BONUS)}h growth, +{int(WATER_SHINY_BONUS * 100)}% shiny chance)."

    def apply_rain(self, now: float, rain_soak: float) -> bool:
        """Auto-water planted beds for free when Pinecrest has active rain soak."""
        if rain_soak < 0.35:
            return False
        watered_any = False
        for idx in range(len(self.beds)):
            ok, _ = self.water(idx, now, is_rain=True)
            if ok:
                watered_any = True
        return watered_any

    def plant(
        self,
        idx: int,
        herb_id: str,
        inventory: Any,
        now: float,
        *,
        consume_item: bool = True,
        festival_seed: bool = False,
        shiny_seed: bool = False,
    ) -> tuple[bool, str]:
        if herb_id.endswith("_shiny"):
            herb_id = herb_id[:-6]
            shiny_seed = True
        herb = HERB_BY_ID.get(herb_id)
        if not self.unlocked:
            return False, "Ask Bramwell about the garden first."
        if self.rent_due(now):
            return False, "Your garden share is due. Settle up with Bramwell before planting."
        if not self.beds[idx].empty:
            return False, "Something is already growing there."
        if herb is None or herb.rarity not in GROW_HOURS:
            return False, "You don't have a herb to plant."
        item_id = f"ing_{herb_id}_shiny" if shiny_seed else f"ing_{herb_id}"
        if consume_item and not _take_one(inventory, item_id):
            return False, "You don't have a herb to plant."
        used_compost = self.compost_charges > 0
        if used_compost:
            self.compost_charges -= 1
        base_boost = 0.0
        if festival_seed:
            base_boost += 0.20
        if shiny_seed:
            base_boost += SHINY_SEED_BONUS
        self.beds[idx] = GardenBed(
            herb_id=herb_id,
            planted_at=float(now),
            shiny_boost=min(MAX_SHINY_BOOST, base_boost),
            composted=used_compost,
            festival_seed=festival_seed,
            shiny_seed=shiny_seed,
        )
        notes = []
        if used_compost:
            notes.append("composted")
        if festival_seed:
            notes.append("Festival Seed")
        suffix = f" ({', '.join(notes)})" if notes else ""
        label = f"Shiny {herb.name}" if shiny_seed else herb.name
        return True, f"Planted {label}{suffix}."

    def harvest(self, idx: int, inventory: Any, profile: Any, tool_tier: int, now: float) -> tuple[bool, str]:
        bed = self.beds[idx]
        if bed.stage(now) != 3:
            return False, "Nothing is ready to harvest."
        herb = HERB_BY_ID[bed.herb_id]
        ok, msg = can_gather_herb(SimpleNamespace(spec=herb), tool_tier)
        if not ok:
            return False, msg
        seed_val = zlib.crc32(f"{herb.id}:{bed.planted_at:.2f}".encode())
        qty = 2 + (seed_val % 2)
        if bed.composted:
            qty += 1
        if bed.festival_seed:
            qty += 1
        # Roll shiny on 1 harvested herb if watered/festival-seeded
        shiny_roll = ((seed_val >> 8) % 1000) / 1000.0
        got_shiny = bed.shiny_boost > 0.0 and shiny_roll < bed.shiny_boost
        if got_shiny and qty >= 1:
            if not add_ingredient_to_inventory(inventory, herb.id, 1, shiny=True):
                return False, "Your pack is full."
            if qty > 1 and not add_ingredient_to_inventory(inventory, herb.id, qty - 1):
                # Pack ran out after shiny; still succeed with the 1 shiny
                qty = 1
        else:
            if not add_ingredient_to_inventory(inventory, herb.id, qty):
                return False, "Your pack is full."
        xp = max(1, RARITY_XP.get(herb.rarity, 12) // 2)
        prof = profile.get_profession("herbalism")
        leveled = prof.add_xp(xp)
        self.beds[idx] = GardenBed()
        level_tag = f"  LEVEL UP! Herbalism Lv.{prof.level}" if leveled else ""
        shiny_tag = " (1 Shiny!)" if got_shiny else ""
        return True, f"Harvested {qty}x {herb.name}{shiny_tag} +{xp} XP{level_tag}"

    # --- persistence ---------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        beds_out = []
        for b in self.beds:
            row: dict[str, Any] = {"herb_id": b.herb_id, "planted_at": round(b.planted_at, 4)}
            if b.watered_day >= 0:
                row["wd"] = b.watered_day
            if b.water_bonus_hours > 0.0:
                row["wb"] = round(b.water_bonus_hours, 2)
            if b.shiny_boost > 0.0:
                row["sb"] = round(b.shiny_boost, 4)
            if b.composted:
                row["cp"] = True
            if b.festival_seed:
                row["fs"] = True
            if b.shiny_seed:
                row["ss"] = True
            beds_out.append(row)
        out: dict[str, Any] = {**self.lease_dict(), "beds": beds_out}
        if self.compost_charges > 0:
            out["compost"] = self.compost_charges
        return out

    def load_dict(self, data: Any) -> None:
        self.__init__()
        if not isinstance(data, dict):
            return
        try:
            self.load_lease(data)
            self.compost_charges = max(0, min(MAX_COMPOST_CHARGES, int(data.get("compost", 0))))
            beds = []
            for raw in list(data.get("beds") or [])[: len(BED_SITES)]:
                hid = str(raw.get("herb_id", ""))
                known = hid in HERB_BY_ID and HERB_BY_ID[hid].rarity in GROW_HOURS
                if known:
                    beds.append(
                        GardenBed(
                            herb_id=hid,
                            planted_at=float(raw.get("planted_at", 0.0)),
                            watered_day=int(raw.get("wd", -1)),
                            water_bonus_hours=max(0.0, float(raw.get("wb", 0.0))),
                            shiny_boost=max(0.0, min(MAX_SHINY_BOOST, float(raw.get("sb", 0.0)))),
                            composted=bool(raw.get("cp", False)),
                            festival_seed=bool(raw.get("fs", False)),
                            shiny_seed=bool(raw.get("ss", False)),
                        )
                    )
                else:
                    beds.append(GardenBed())
            self.beds = beds or [GardenBed()]
        except (TypeError, ValueError, AttributeError):
            self.__init__()
