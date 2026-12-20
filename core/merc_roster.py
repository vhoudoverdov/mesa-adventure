"""Persistent mercenary roster: levels, gear and inventory survive dismissal, re-hires and death.

`Profile.merc_roster` maps ``species_id`` -> a `Mercenary.to_save_dict()` payload plus ``"fallen": bool``.
Rules (pure logic, no Ursina):

* Swapping mercs never loses anything; the dismissed merc keeps its level, gear and bag in the roster.
* A merc that dies is *fallen*: it keeps level, gear and bag (nothing drops to the ground), cannot be hired
  until Brother Aldric revives it for `revive_cost(level)`. All three may be fallen at once.
* Re-hiring a known merc restores it from the roster at full HP (the normal hire fee still applies).
"""

from __future__ import annotations

import math
from typing import Any

REVIVE_BASE_COPPER: int = 150


def revive_cost(level: int) -> int:
    """Copper Brother Aldric charges to revive a fallen merc of `level`.

    ``150 * L * (1 + ln L)**2``: the log term flattens the early curve, but because it multiplies
    the level the bill is steep at the top (about 5k at Lv 5, 16k at Lv 10, 87k at Lv 30, 400k at Lv 90).
    Rounded to the nearest 10 copper.
    """
    lv = max(1, int(level))
    raw = REVIVE_BASE_COPPER * lv * (1.0 + math.log(lv)) ** 2
    return int(round(raw / 10.0)) * 10


def entry_level(entry: dict[str, Any] | None, default: int = 1) -> int:
    if not isinstance(entry, dict):
        return default
    try:
        return max(1, int(entry.get("level", default)))
    except (TypeError, ValueError):
        return default


def store(roster: dict[str, dict[str, Any]], merc: Any, *, fallen: bool = False) -> None:
    """Snapshot `merc` (level, XP, stats, gear, bag) into `roster` under its species id."""
    data = merc.to_save_dict()
    data["fallen"] = bool(fallen)
    if fallen:
        data["hp"] = 1
    roster[str(merc.species_id)] = data


def is_fallen(roster: dict[str, dict[str, Any]] | None, species_id: str) -> bool:
    entry = (roster or {}).get(species_id)
    return bool(isinstance(entry, dict) and entry.get("fallen"))


def fallen_ids(roster: dict[str, dict[str, Any]] | None) -> list[str]:
    return [sid for sid, e in (roster or {}).items() if isinstance(e, dict) and e.get("fallen")]


def revive(roster: dict[str, dict[str, Any]], species_id: str) -> bool:
    """Clear the fallen flag; returns False when `species_id` was not fallen."""
    if not is_fallen(roster, species_id):
        return False
    roster[species_id]["fallen"] = False
    return True


def sanitize(raw: Any) -> dict[str, dict[str, Any]]:
    """Load-time cleanup: keep only dict entries keyed by string species ids."""
    if not isinstance(raw, dict):
        return {}
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}
