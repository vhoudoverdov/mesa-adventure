"""The Pinecrest Inn fish pond: stock wild fish, wait, then fish the batch they bred (`core.season_lease` rent).

Pure logic (no Ursina). Releasing 2-4 different wild fish uses them up and fixes the batch at once from a
`crc32` seed, so reloading never rerolls it. Once ripe, the batch is fished out with a rod one at a time.
A batch may include hybrids (`POND_CATALOG`) whose parents were all released. Rent only blocks stocking.
"""
from __future__ import annotations

import random
import zlib
from typing import Any

from assets.professions.fishing import FISH_BY_ID, FISH_CATALOG, FishSpecies, fishing_stats_for_level
from core.pond_site import POND_CENTER, POND_HALF_X, POND_HALF_Z, POND_REACH
from core.season_lease import SeasonLease

MIN_STOCK: int = 2
MAX_STOCK: int = 4
MAX_BATCH: int = 4

# hybrid id -> (parents, chance for each fish in the batch)
HYBRID_RECIPES: dict[str, tuple[tuple[str, ...], float]] = {
    "emberwhisker": (("mesa_sunfish", "copper_catfish"), 0.12),
    "dawnlance": (("mesa_sunfish", "sunburst_gar"), 0.09),
    "mesa_sovereign": (("mesa_sunfish", "copper_catfish", "sunburst_gar"), 0.02),
    "pinecrest_char": (("brook_trout", "glacial_char"), 0.12),
    "mossfrost_pike": (("emerald_bass", "frost_pike"), 0.09),
    "reedreef_bowfin": (("coral_clownfish", "swamp_bowfin"), 0.12),
}

# Catch Book hints for hybrids not yet caught.
HYBRID_HINTS: dict[str, str] = {
    "emberwhisker": "Born in the inn pond where the canyon sun meets a copper whisker.",
    "dawnlance": "Born in the inn pond where the canyon sun meets the long gar.",
    "mesa_sovereign": "Born in the inn pond, rarely, when three canyon bloodlines share it.",
    "pinecrest_char": "Born in the inn pond when a valley trout meets a glacier's char.",
    "mossfrost_pike": "Born in the inn pond when an emerald hunter meets a frozen one.",
    "reedreef_bowfin": "Born in the inn pond when reef colour drifts into marsh reeds.",
}

_STOCKABLE = tuple(f.id for f in FISH_CATALOG if f.rarity != "mythic")


def stockable_fish(inventory: Any) -> list[tuple[str, str, int]]:
    """`(fish_id, name, quantity)` for every non-shiny wild fish in the pack that the pond takes."""
    totals: dict[str, int] = {}
    for bag in inventory.bags:
        for item in bag.slots:
            iid = str(getattr(item, "item_id", ""))
            if iid.startswith("ing_") and iid[4:] in _STOCKABLE:
                totals[iid[4:]] = totals.get(iid[4:], 0) + int(item.quantity)
    return [(fid, FISH_BY_ID[fid].name, qty) for fid, qty in sorted(totals.items())]


def breed_batch(stock: list[str], stocked_at: float, fishing_level: int) -> list[tuple[str, float, bool]]:
    """The `(fish_id, size_cm, is_shiny)` fish a stocking produces. Same inputs, same batch."""
    parents = sorted(set(stock))
    rng = random.Random(zlib.crc32(f"{','.join(parents)}:{stocked_at:.2f}".encode()))
    stats = fishing_stats_for_level(fishing_level)
    batch = []
    for _ in range(min(MAX_BATCH, len(parents) + 1)):
        roll, edge, fish_id = rng.random(), 0.0, ""
        for hybrid, (needs, chance) in HYBRID_RECIPES.items():
            if set(needs) <= set(parents):
                edge += chance
                if roll < edge:
                    fish_id = hybrid
                    break
        sp = FISH_BY_ID[fish_id or rng.choice(parents)]
        size = sp.min_cm + (sp.max_cm - sp.min_cm) * rng.triangular(0.0, 1.0, 0.36 + stats["size_bias"])
        batch.append((sp.id, round(size, 1), rng.random() < stats["shiny_chance"]))
    return batch


class FishPond(SeasonLease):
    LABEL = "pond"
    THING = "fish pond"

    def __init__(self) -> None:
        super().__init__()
        self.stocked_at: float = 0.0  # calendar total_hours
        self.hatch_hours: float = 0.0
        self.batch: list[tuple[str, float, bool]] = []

    @property
    def empty(self) -> bool:
        return not self.batch

    def hours_left(self, now: float) -> float:
        return 0.0 if self.empty else max(0.0, self.hatch_hours - (now - self.stocked_at))

    def ripe(self, now: float) -> bool:
        return not self.empty and self.hours_left(now) <= 0.0

    def surrender(self) -> None:
        super().surrender()
        self.batch = []

    def near(self, px: float, pz: float) -> bool:
        dx = max(0.0, abs(px - POND_CENTER[0]) - POND_HALF_X)
        dz = max(0.0, abs(pz - POND_CENTER[1]) - POND_HALF_Z)
        return dx * dx + dz * dz <= POND_REACH**2

    def stock(self, fish_ids: list[str], inventory: Any, fishing_level: int, now: float) -> tuple[bool, str]:
        ids = sorted(set(fish_ids))
        if not self.unlocked:
            return False, "Ask Bramwell about the fish pond first."
        if self.rent_due(now):
            return False, "Your pond share is due. Settle up with Bramwell before stocking."
        if not self.empty:
            return False, "The pond is already stocked."
        if not MIN_STOCK <= len(ids) <= MAX_STOCK:
            return False, f"Release {MIN_STOCK} to {MAX_STOCK} different fish."
        have = {fid for fid, _name, _qty in stockable_fish(inventory)}
        if not set(ids) <= have:
            return False, "You don't have those fish."
        for fid in ids:
            _take_one(inventory, f"ing_{fid}")
        self.stocked_at = float(now)
        rare = any(FISH_BY_ID[f].rarity == "rare" for f in ids)
        self.hatch_hours = 72.0 if rare else 48.0
        self.batch = breed_batch(ids, self.stocked_at, fishing_level)
        return True, f"Released {len(ids)} fish. Give them about {int(self.hatch_hours)} hours."

    def next_catch(self, tool_tier: int) -> tuple[int, FishSpecies, float, bool] | None:
        """First fish in the batch the rod can land, with its index; None when the rod is too weak."""
        for idx, (fid, size, shiny) in enumerate(self.batch):
            if FISH_BY_ID[fid].required_tool_tier <= max(1, int(tool_tier)):
                return idx, FISH_BY_ID[fid], size, shiny
        return None

    def take(self, idx: int) -> None:
        del self.batch[idx]

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.lease_dict(),
            "stocked_at": round(self.stocked_at, 4),
            "hatch_hours": self.hatch_hours,
            "batch": [list(row) for row in self.batch],
        }

    def load_dict(self, data: Any) -> None:
        self.__init__()
        if not isinstance(data, dict):
            return
        try:
            self.load_lease(data)
            self.stocked_at = float(data.get("stocked_at", 0.0))
            self.hatch_hours = float(data.get("hatch_hours", 0.0))
            self.batch = [
                (str(fid), float(size), bool(shiny))
                for fid, size, shiny in list(data.get("batch") or [])[:MAX_BATCH]
                if str(fid) in FISH_BY_ID
            ]
        except (TypeError, ValueError, AttributeError):
            self.__init__()


def _take_one(inventory: Any, item_id: str) -> None:
    for bag in inventory.bags:
        for idx, item in enumerate(bag.slots):
            if item is not None and item.item_id == item_id and item.quantity > 0:
                item.quantity -= 1
                if item.quantity <= 0:
                    bag.remove(idx)
                return
