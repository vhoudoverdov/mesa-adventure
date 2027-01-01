"""Daily Beachcombing & Post-Rain Foraging (`core/daily_forage.py`, zero-GPU, engine-agnostic).

Deterministic `crc32(day)` daily spots that reward a short stroll without ticking overhead:
- **Morning Beachcombing**: 4 shoreline wash-up spots at Coral Cove + 3 low-tide spots on the
  Far Shore's Drowning Flats (accessible only while `tide_level < -0.5`). Rolls driftwood
  (`wood_pine`), tide reagents (`rg_brine_salt` / `rg_amber_resin`), stray copper, or a
  **Message in a Bottle** readable via `LetterUI` (with wanderer notes, pond-hybrid clues,
  or alchemy aspect hints).
- **Post-Rain Foraging**: Whenever `WeatherFrontsSim.rain_soak` reaches `>= 0.35` in Emerald
  Valley or Dark Forest, 3 temporary mushroom-ring / soft-earth spots appear off the road,
  yielding local herbs or minerals + small Herbalism/Mining XP.

Persisted by `EmergenceManager` under `"daily_forage"`.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from typing import Any

from assets.items import get_item, make_inventory_item

FORAGE_REACH: float = 2.0
RAIN_SOAK_THRESHOLD: float = 0.35
LOW_TIDE_THRESHOLD: float = -0.50


@dataclass(frozen=True)
class ForageSpot:
    spot_id: str
    kind: str         # "beach" | "flats_tide" | "rain_forage"
    biome: str
    x: float
    z: float
    label: str
    visual: str       # "driftwood" | "bottle" | "shell" | "mushroom"


# Fixed candidate coordinates on open, dry ground (well clear of buildings and NPCs).
_CORAL_COVE_SPOTS: tuple[tuple[float, float], ...] = (
    (8.0, -154.0),
    (18.0, -156.0),
    (28.0, -155.0),
    (36.0, -153.5),
)

_FLATS_SPOTS: tuple[tuple[float, float], ...] = (
    (1820.0, 26.0),
    (1815.0, 106.0),
    (1822.0, 176.0),
)

_RAIN_SPOTS: dict[str, tuple[tuple[float, float], ...]] = {
    "valley": ((-14.0, 114.0), (10.0, 112.0), (-28.0, 134.0)),
    "dark_forest": ((-54.0, 186.0), (-72.0, 198.0), (-60.0, 206.0)),
}

# Curated Messages in a Bottle: lore, pond-hybrid clues, and alchemy aspect hints.
BOTTLE_MESSAGES: tuple[tuple[str, str], ...] = (
    (
        "Crumpled Angler's Slip",
        "To whoever fishes this out of the surf:\n\n"
        "Release a Canyon Sunfish and a Copper Catfish together in Bramwell's pond "
        "and keep them fed — my cousin swears the fry come out glowing like embers.\n\n"
        "-- Written on a salt-stained bait wrapper",
    ),
    (
        "Apothecary's Lost Margin",
        "Note to self before the tide takes my satchel:\n\n"
        "Two parts calm and two parts any element in the campfire cauldron will hold "
        "a ward steady. Add Spring Water if you want it to last past the first skirmish.\n\n"
        "-- Initialed M.G., smell of dried sage",
    ),
    (
        "Driftwood Postcard",
        "Day fourteen past the reef:\n\n"
        "The Drowning Flats only give up their pearl seams when the sun climbs past ten "
        "and the water pulls back. Don't linger past two unless your boots walk on waves.\n\n"
        "-- A friend of Navigator Orlan",
    ),
    (
        "Bramwell's Old Pond Ledger",
        "Stocking memo (lost overboard near Coral Cove):\n\n"
        "Brook Trout + Glacial Char yields Pinecrest Char. Coral Clownfish + Swamp Bowfin "
        "yields the Reedreef Bowfin. Three canyon lines together... well, only once in a blue moon.\n\n"
        "-- B.",
    ),
    (
        "Soggy Herbalist's Tip",
        "If the storms roll through Emerald Valley, don't bother hauling a watering can "
        "to Bramwell's garden — the rain soaks the bed for free, and mushrooms pop up "
        "along the forest skirts right after.\n\n"
        "-- Pinecrest Meadow Watcher",
    ),
    (
        "Apiary Keeper's Jotting",
        "Bees work nearly a third faster when a proper blooming flower is growing in the "
        "herb bed next door. Plant a bloom, let them hum, and check the inn stash in a day.\n\n"
        "-- Signed with a thumbprint of wax",
    ),
)


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _beach_roll(day: int, idx: int, prefix: str) -> str:
    """Deterministic reward kind for a shoreline wash-up spot."""
    r = _crc(f"{prefix}:{day}:{idx}") % 100
    if r < 22:
        return "bottle"
    if r < 52:
        return "driftwood"
    if r < 80:
        return "shell"
    return "coin"


def active_spots_for_day(
    day: int,
    *,
    rain_soak: dict[str, float] | None = None,
    tide_level: float = 0.0,
) -> list[ForageSpot]:
    """All daily beachcombing and post-rain spots currently present in the world."""
    spots: list[ForageSpot] = []
    d = max(0, int(day))

    for idx, (x, z) in enumerate(_CORAL_COVE_SPOTS):
        roll = _beach_roll(d, idx, "cove")
        vis = "bottle" if roll == "bottle" else ("driftwood" if roll == "driftwood" else "shell")
        lbl = {
            "bottle": "Message in a Bottle",
            "driftwood": "Washed-Up Driftwood",
            "shell": "Tidepool Curio",
            "coin": "Glinting Beach Find",
        }[roll]
        spots.append(ForageSpot(f"cove:{d}:{idx}", "beach", "coast", x, z, lbl, vis))

    if tide_level < LOW_TIDE_THRESHOLD:
        for idx, (x, z) in enumerate(_FLATS_SPOTS):
            roll = _beach_roll(d, idx, "flats")
            vis = "bottle" if roll == "bottle" else ("driftwood" if roll == "driftwood" else "shell")
            lbl = {
                "bottle": "Flats Drift-Bottle",
                "driftwood": "Wreckage Timber",
                "shell": "Low-Tide Salt & Resin",
                "coin": "Sunken Coin Glint",
            }[roll]
            spots.append(ForageSpot(f"flats:{d}:{idx}", "flats_tide", "flats", x, z, lbl, vis))

    soak = rain_soak or {}
    for biome, coords in _RAIN_SPOTS.items():
        if float(soak.get(biome, 0.0)) >= RAIN_SOAK_THRESHOLD:
            for idx, (x, z) in enumerate(coords):
                spots.append(
                    ForageSpot(
                        f"rain:{biome}:{d}:{idx}",
                        "rain_forage",
                        biome,
                        x,
                        z,
                        "After-Rain Mushroom Ring",
                        "mushroom",
                    )
                )
    return spots


class DailyForageSim:
    """Tracks which daily beachcombing and post-rain spots have been collected today."""

    def __init__(self) -> None:
        self.day: int = 0
        self.collected: set[str] = set()
        self.bottles_read: int = 0

    def sync_day(self, day: int) -> None:
        d = max(0, int(day))
        if d != self.day:
            self.day = d
            self.collected.clear()

    def uncollected_spots(
        self,
        day: int,
        *,
        rain_soak: dict[str, float] | None = None,
        tide_level: float = 0.0,
    ) -> list[ForageSpot]:
        self.sync_day(day)
        return [
            s
            for s in active_spots_for_day(day, rain_soak=rain_soak, tide_level=tide_level)
            if s.spot_id not in self.collected
        ]

    def nearest_spot(
        self,
        px: float,
        pz: float,
        day: int,
        *,
        rain_soak: dict[str, float] | None = None,
        tide_level: float = 0.0,
    ) -> ForageSpot | None:
        best: ForageSpot | None = None
        best_d2 = FORAGE_REACH * FORAGE_REACH
        for s in self.uncollected_spots(day, rain_soak=rain_soak, tide_level=tide_level):
            d2 = (px - s.x) ** 2 + (pz - s.z) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = s
        return best

    def collect(
        self,
        spot: ForageSpot,
        inventory: Any,
        currency: Any,
        profile: Any,
    ) -> tuple[bool, str, tuple[str, str] | None]:
        """Collect `spot`, awarding loot/XP. Returns `(ok, message, optional_letter_tuple)`."""
        if spot.spot_id in self.collected:
            return False, "Already searched here today.", None

        h = _crc(f"collect:{spot.spot_id}")
        letter: tuple[str, str] | None = None

        if spot.kind == "rain_forage":
            from assets.items.cooking_items import add_ingredient_to_inventory
            from assets.items.forgecraft_items import add_mineral_to_inventory
            from assets.professions.herbalism import HERB_CATALOG
            from assets.professions.mining import MINERAL_CATALOG

            if h % 4 == 0:
                minerals = [m for m in MINERAL_CATALOG if m.rarity == "common"]
                spec = minerals[h % len(minerals)]
                if not add_mineral_to_inventory(inventory, spec.id, 1):
                    return False, "Your pack is full.", None
                prof = profile.get_profession("mining")
                prof.add_xp(12)
                self.collected.add(spot.spot_id)
                return True, f"Unearthed 1x {spec.name} from the rain-softened earth (+12 Mining XP).", None
            herbs = [hb for hb in HERB_CATALOG if hb.rarity in ("common", "uncommon")]
            spec = herbs[h % len(herbs)]
            qty = 1 + (h % 2)
            if not add_ingredient_to_inventory(inventory, spec.id, qty):
                return False, "Your pack is full.", None
            prof = profile.get_profession("herbalism")
            prof.add_xp(14)
            self.collected.add(spot.spot_id)
            return True, f"Foraged {qty}x {spec.name} from the rain ring (+14 Herbalism XP).", None

        # Beachcombing / Flats low-tide wash-up
        roll = "bottle" if spot.visual == "bottle" else ("driftwood" if spot.visual == "driftwood" else ("coin" if "Coin" in spot.label or "Glinting" in spot.label else "shell"))
        if roll == "bottle":
            title, body = BOTTLE_MESSAGES[h % len(BOTTLE_MESSAGES)]
            coin = 15 + (h % 21)
            currency.add(coin)
            self.bottles_read += 1
            self.collected.add(spot.spot_id)
            return True, f"Uncorked {title} (+{coin}c tucked inside)!", (title, body)
        if roll == "driftwood":
            wood_id = "wood_oak" if (spot.kind == "flats_tide" and h % 2 == 0) else "wood_pine"
            if get_item(wood_id) is None or inventory.add_item(make_inventory_item(wood_id, quantity=1)) is None:
                return False, "Your pack is full.", None
            self.collected.add(spot.spot_id)
            return True, f"Gathered washed-up {get_item(wood_id).name}.", None
        if roll == "shell":
            rg_id = "rg_brine_salt" if h % 2 == 0 else "rg_amber_resin"
            if get_item(rg_id) is None or inventory.add_item(make_inventory_item(rg_id, quantity=1)) is None:
                return False, "Your pack is full.", None
            self.collected.add(spot.spot_id)
            return True, f"Found 1x {get_item(rg_id).name} along the tide line.", None

        coin = 14 + (h % 24)
        currency.add(coin)
        self.collected.add(spot.spot_id)
        return True, f"Picked up {coin}c glinting in the wet sand.", None

    def summary_counts(
        self,
        day: int,
        *,
        rain_soak: dict[str, float] | None = None,
        tide_level: float = 0.0,
    ) -> dict[str, tuple[int, int]]:
        """`(remaining, total)` counts keyed by `'beach'`, `'flats_tide'`, `'rain_forage'`."""
        self.sync_day(day)
        all_spots = active_spots_for_day(day, rain_soak=rain_soak, tide_level=tide_level)
        out: dict[str, list[int]] = {"beach": [0, 0], "flats_tide": [0, 0], "rain_forage": [0, 0]}
        for s in all_spots:
            bucket = out.setdefault(s.kind, [0, 0])
            bucket[1] += 1
            if s.spot_id not in self.collected:
                bucket[0] += 1
        return {k: (v[0], v[1]) for k, v in out.items()}

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"d": self.day}
        if self.collected:
            out["c"] = sorted(self.collected)
        if self.bottles_read:
            out["b"] = self.bottles_read
        return out

    def load_dict(self, data: Any) -> None:
        self.__init__()
        if not isinstance(data, dict):
            return
        try:
            self.day = max(0, int(data.get("d", 0)))
            self.collected = {str(x) for x in (data.get("c") or [])}
            self.bottles_read = max(0, int(data.get("b", 0)))
        except (TypeError, ValueError):
            self.__init__()
