"""Bestiary Cards as lazy tradeable items (`card_<species_id>` and `card_<species_id>_holo`).

Like Spell Pages (`assets/items/spell_pages.py`), these are built lazily and resolved via
`assets.items.catalog.get_item()`, so they stay out of `ITEM_CATALOG`, general vendor shelves,
and tomb loot tables while integrating cleanly with `ExplorerTradeUI`, merchant sell-back,
and the Crownwatch Auction House.
"""
from __future__ import annotations

from assets.items.base import ConsumableItem, Item
from core.card_catalog import ALL_CARD_IDS, CARD_CATALOG, CardSpec


def card_item_id(species_id: str, holo: bool = False) -> str:
    return f"card_{species_id}_holo" if holo else f"card_{species_id}"


def parse_card_item_id(item_id: str) -> tuple[str, bool] | None:
    """Return `(species_id, is_holo)` for a `card_*` item id, or `None` if not a card item."""
    if not isinstance(item_id, str) or not item_id.startswith("card_"):
        return None
    body = item_id[5:]
    if body.endswith("_holo"):
        sid = body[:-5]
        return (sid, True) if sid in CARD_CATALOG else None
    return (body, False) if body in CARD_CATALOG else None


class MonsterCardItem(ConsumableItem):
    """Item > Consumable > Bestiary Card — tradeable in Explorer/Auction trades, double-click to bind."""

    subtype = "monster_card"

    def __init__(self, species_id: str, holo: bool = False) -> None:
        self.species_id: str = species_id
        self.is_holo: bool = bool(holo)
        self._spec: CardSpec = CARD_CATALOG[species_id]

    @property
    def id(self) -> str:
        return card_item_id(self.species_id, holo=self.is_holo)

    @property
    def name(self) -> str:
        if self.is_holo:
            return f"Holographic {self._spec.name} Card"
        return f"{self._spec.name} Card"

    @property
    def value_copper(self) -> int:
        return self._spec.holo_value_copper if self.is_holo else self._spec.base_value_copper

    @property
    def icon_key(self) -> str:
        tag = "holo" if self.is_holo else "norm"
        return f"monster_card:{self.species_id}:{tag}"

    @property
    def description(self) -> str:
        if self.is_holo:
            return (
                f"An ultra-rare prismatic woodblock card depicting {self._spec.name} "
                f"({self._spec.family}, {self._spec.element.value.title()}). "
                "Prized by collectors and traders. Double-click to store in your Card Binder."
            )
        return (
            f"A carved tavern woodblock card depicting {self._spec.name} "
            f"({self._spec.family}, {self._spec.element.value.title()}). "
            "Double-click to store in your Card Binder, or trade with explorers."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Power": str(self._spec.power),
            "Family": self._spec.family,
            "Element": self._spec.element.value.title(),
            "Edition": "Holographic" if self.is_holo else "Standard",
            "Rarity": self._spec.rarity.title(),
            "Use": "Double-click to bind",
            "Max Stack": "99",
        }


_CACHE: dict[str, Item] | None = None


def monster_card_item_catalog() -> dict[str, Item]:
    global _CACHE
    if _CACHE is None:
        items: dict[str, Item] = {}
        for sid in ALL_CARD_IDS:
            n = MonsterCardItem(sid, holo=False)
            h = MonsterCardItem(sid, holo=True)
            items[n.id] = n
            items[h.id] = h
        _CACHE = items
    return _CACHE
