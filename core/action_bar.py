"""Action bar contents: ten hotkey slots (keys 1-9, then 0) holding learned spells or consumable items.

Invariants:
  * A slot is "", "spell:<spell_id>" or "item:<item_id>". Items are stored by kind, never by bag
    position, so rearranging the pack or running out leaves the slot where it is.
  * A key sits in at most one slot.
  * Spell Pages are consumables but are read from the pack, never put on the bar.
"""
from __future__ import annotations

from typing import Any

from core.spellbook import spell_id_from_page

SLOT_KEYS: tuple[str, ...] = tuple("1234567890")  # the key for each slot, left to right
ACTION_SLOTS: int = len(SLOT_KEYS)
SPELL: str = "spell:"
ITEM: str = "item:"


def spell_key(spell_id: str) -> str:
    return f"{SPELL}{spell_id}"


def item_key(item_id: str) -> str:
    return f"{ITEM}{item_id}"


def is_bar_item(item: object) -> bool:
    """True for a pack item that can sit on the bar (something used up on use)."""
    return (
        item is not None
        and str(getattr(item, "category", "") or "").strip().lower() == "consumable"
        and spell_id_from_page(str(getattr(item, "item_id", ""))) is None
    )


class ActionBar:
    def __init__(self) -> None:
        self.slots: list[str] = [""] * ACTION_SLOTS
        self.hidden: bool = False

    def slot_of(self, key: str) -> int | None:
        return self.slots.index(key) if key and key in self.slots else None

    def assign(self, slot: int, key: str) -> bool:
        """Put `key` in `slot` (0-based); it leaves any other slot it was in."""
        if not (0 <= slot < ACTION_SLOTS) or not key:
            return False
        self.slots = ["" if k == key else k for k in self.slots]
        self.slots[slot] = key
        return True

    def add_first_empty(self, key: str) -> None:
        if self.slot_of(key) is None and "" in self.slots:
            self.slots[self.slots.index("")] = key

    def swap(self, a: int, b: int) -> None:
        self.slots[a], self.slots[b] = self.slots[b], self.slots[a]

    def clear(self, slot: int) -> None:
        self.slots[slot] = ""

    def to_dict(self) -> dict[str, Any]:
        return {"slots": list(self.slots), "hidden": self.hidden}

    def load_dict(self, data: Any) -> None:
        self.slots, self.hidden = [""] * ACTION_SLOTS, False
        if not isinstance(data, dict):
            return
        self.hidden = bool(data.get("hidden", False))
        raw = data.get("slots")
        if isinstance(raw, list):
            for slot, key in enumerate(raw[:ACTION_SLOTS]):
                if isinstance(key, str) and key.startswith((SPELL, ITEM)):
                    self.assign(slot, key)
