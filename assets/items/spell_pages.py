"""Spell Pages: one generated consumable per learnable spell, dropped only by disenchanting gear.

Like the Alchemy items these are built lazily and resolved by `assets.items.catalog.get_item`, so they stay
out of `ITEM_CATALOG`, vendor shelves and loot pools. Item ids are `page_<spell_id>`.
"""
from __future__ import annotations

from assets.items.base import ConsumableItem, Item
from assets.magic import SPELL_CATALOG
from core.spellbook import LEARNABLE_SPELL_IDS, MAX_CHARGES_BY_TIER, magic_required, page_item_id

_RAW_VALUE_BY_TIER: dict[int, int] = {1: 20, 2: 45, 3: 90, 4: 180}


class SpellPageItem(ConsumableItem):
    """Item > Consumable > Spell Page — double-click to learn the spell written on it."""

    subtype = "spell_page"

    def __init__(self, spell_id: str) -> None:
        self.spell_id_taught = spell_id
        self._spell = SPELL_CATALOG[spell_id]

    @property
    def id(self) -> str:
        return page_item_id(self.spell_id_taught)

    @property
    def name(self) -> str:
        return f"Page of {self._spell.name}"

    @property
    def value_copper(self) -> int:
        return _RAW_VALUE_BY_TIER[self._spell.rank.tier]

    @property
    def icon_key(self) -> str:
        return f"spell_page:{self.spell_id_taught}"

    @property
    def description(self) -> str:
        return f"A torn leaf of working notes for {self._spell.name}. Double-click in your inventory to learn it."

    @property
    def stats(self) -> dict[str, str]:
        tier = self._spell.rank.tier
        return {
            "Rank": self._spell.rank.label,
            "Charges": str(MAX_CHARGES_BY_TIER[tier]),
            "Requires": f"Magic {magic_required(self.spell_id_taught)} to cast",
            "Use": "Double-click to learn",
            "Max Stack": "99",
        }


_CACHE: dict[str, Item] | None = None


def spell_page_catalog() -> dict[str, Item]:
    global _CACHE
    if _CACHE is None:
        _CACHE = {page.id: page for page in map(SpellPageItem, LEARNABLE_SPELL_IDS)}
    return _CACHE
