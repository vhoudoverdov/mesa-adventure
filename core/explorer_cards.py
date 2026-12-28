"""Bestiary Cards that named explorers carry for trade, restocked over game time (engine-independent).

Every explorer picks up 1-2 new cards each `RESTOCK_HOURS` and lets the oldest go beyond `STASH_CAP`, so a Holographic
card (`EXPLORER_HOLO_CHANCE` per restocked card, at any level) is on offer for about a week before it is swapped away.

Restocks are worked out lazily when a trade opens, from `(salt, handle, restock number)`, so reloading a save never
rerolls them. Stashes the player has seen are saved under `"explorer_cards"`: a card that was bought stays bought.
"""
from __future__ import annotations

import random
import zlib
from typing import Any

from assets.items.card_items import card_item_id, parse_card_item_id
from core.card_catalog import CARD_CATALOG, EXPLORER_HOLO_CHANCE

RESTOCK_HOURS: float = 48.0
RESTOCK_CARDS: tuple[int, int] = (1, 2)
STASH_CAP: int = 5
MAX_CATCH_UP: int = 8     # older restocks would have been swapped away again anyway


def _rng(*key: Any) -> random.Random:
    return random.Random(zlib.crc32(":".join(str(k) for k in key).encode("utf-8")))


def tradeable_species(level: int) -> list[str]:
    """Species whose cards an explorer of `level` can come by."""
    max_power = 5 if level < 15 else (7 if level < 35 else (8 if level < 60 else 9))
    return [sid for sid, spec in CARD_CATALOG.items() if spec.power <= max_power]


class ExplorerCardStock:
    """Card stashes of the named explorers. Owned by `EmergenceManager` (`emergence.explorer_cards`)."""

    def __init__(self, salt: int | None = None) -> None:
        self.salt: int = int(salt) if salt is not None else random.randrange(2**31)
        self.hours: float = 0.0
        # handle -> (last restock number applied, card item ids oldest first)
        self.stashes: dict[str, tuple[int, list[str]]] = {}

    def tick_hours(self, dt_game_hours: float) -> None:
        self.hours += max(0.0, float(dt_game_hours))

    def _restock_number(self, handle: str) -> int:
        """How many times `handle` has restocked by now (each explorer has their own market day)."""
        phase = _rng(self.salt, handle, "phase").random() * RESTOCK_HOURS
        return int((self.hours + phase) // RESTOCK_HOURS)

    def cards(self, handle: str, level: int, starting: list[str]) -> list[str]:
        """Current stash of `handle` after any due restocks; `starting` is used the first time they are met."""
        due = self._restock_number(handle)
        last, stash = self.stashes.get(handle, (0, list(starting)))
        species = tradeable_species(level)
        for number in range(max(last + 1, due - MAX_CATCH_UP + 1), due + 1):
            rng = _rng(self.salt, handle, number)
            for sid in rng.sample(species, k=rng.randint(*RESTOCK_CARDS)):
                stash.append(card_item_id(sid, holo=rng.random() < EXPLORER_HOLO_CHANCE))
            del stash[:-STASH_CAP]
        self.stashes[handle] = (max(last, due), stash)
        return list(stash)

    def sync(self, handle: str, level: int, resources: dict[str, int], starting: list[str]) -> None:
        """Write the current stash of `handle` into their trade `resources`."""
        for item_id in [k for k in resources if parse_card_item_id(k) is not None]:
            del resources[item_id]
        for item_id in self.cards(handle, level, starting):
            resources[item_id] = resources.get(item_id, 0) + 1

    def capture(self, handle: str, resources: dict[str, int]) -> None:
        """Remember what a finished trade left in `resources`; cards from the player join as the newest."""
        last, stash = self.stashes.get(handle, (self._restock_number(handle), []))
        left = {k: int(n) for k, n in resources.items() if parse_card_item_id(k) is not None and int(n) > 0}
        kept: list[str] = []
        for item_id in stash:
            if left.get(item_id, 0) > 0:
                left[item_id] -= 1
                kept.append(item_id)
        for item_id, n in left.items():
            kept.extend([item_id] * min(n, STASH_CAP))
        self.stashes[handle] = (last, kept)

    def to_dict(self) -> dict[str, Any]:
        return {
            "salt": self.salt,
            "h": round(self.hours, 3),
            "st": {h: [n, list(cards)] for h, (n, cards) in self.stashes.items()},
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            salt, hours = int(data["salt"]), max(0.0, float(data["h"]))
            stashes = {
                str(h): (int(n), [str(c) for c in cards if parse_card_item_id(str(c)) is not None])
                for h, (n, cards) in dict(data.get("st") or {}).items()
            }
        except (KeyError, TypeError, ValueError):
            return
        self.salt, self.hours, self.stashes = salt, hours, stashes
