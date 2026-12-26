"""Persistent Bestiary Card Binder, deck management, and Pack <-> Binder transfers.

Pure-Python, zero Ursina imports. Owned by `PlayerProfile.card_collection` and saved in
`~/.mesa-adventure/save.json`. Cards live here so collecting 100+ species never clogs the
player's 5x5 Inventory bags, while any owned copy can be withdrawn to Inventory as a lazy
`MonsterCardItem` for peer-to-peer trading (`ExplorerTradeUI`), bartering, or Auction House.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.card_catalog import CARD_CATALOG, card_trade_value

STARTER_DECK_SPECIES: tuple[str, ...] = (
    "skeleton",
    "soot_imp",
    "frog",
    "mushroom",
    "goblin",
)

DECK_SIZE_QUICK: int = 5   # 3x3 Tavern Match
DECK_SIZE_MASTER: int = 8  # 4x4 Master Match


@dataclass
class CardCollection:
    """Player's persistent Bestiary Card Binder and active match deck."""

    normal: dict[str, int] = field(default_factory=dict)
    holo: dict[str, int] = field(default_factory=dict)
    # Active deck entries stored as `(species_id, is_holo)` pairs (up to DECK_SIZE_MASTER)
    active_deck: list[tuple[str, bool]] = field(default_factory=list)
    starter_granted: bool = False
    wins: int = 0
    losses: int = 0
    draws: int = 0
    opponents_beaten: set[str] = field(default_factory=set)

    # --- Ownership helpers ----------------------------------------------------

    def count(self, species_id: str, holo: bool = False) -> int:
        bucket = self.holo if holo else self.normal
        return max(0, int(bucket.get(species_id, 0)))

    def total_copies(self, species_id: str) -> int:
        return self.count(species_id, False) + self.count(species_id, True)

    def has_any(self, species_id: str) -> bool:
        return self.total_copies(species_id) > 0

    def add_card(self, species_id: str, holo: bool = False, qty: int = 1) -> bool:
        """Add `qty` copies of `(species_id, holo)` to the Binder."""
        if species_id not in CARD_CATALOG or qty <= 0:
            return False
        bucket = self.holo if holo else self.normal
        bucket[species_id] = max(0, int(bucket.get(species_id, 0))) + int(qty)
        return True

    def remove_card(self, species_id: str, holo: bool = False, qty: int = 1) -> bool:
        """Remove `qty` copies of `(species_id, holo)` from the Binder, trimming `active_deck` if needed."""
        if qty <= 0:
            return False
        bucket = self.holo if holo else self.normal
        have = max(0, int(bucket.get(species_id, 0)))
        if have < qty:
            return False
        rem = have - qty
        if rem > 0:
            bucket[species_id] = rem
        else:
            bucket.pop(species_id, None)
        self._trim_deck_to_owned()
        return True

    def _trim_deck_to_owned(self) -> None:
        used: dict[tuple[str, bool], int] = {}
        kept: list[tuple[str, bool]] = []
        for sid, is_holo in self.active_deck:
            key = (sid, bool(is_holo))
            avail = self.count(sid, bool(is_holo))
            if used.get(key, 0) < avail:
                used[key] = used.get(key, 0) + 1
                kept.append(key)
        self.active_deck = kept

    def ensure_starter_pack(self) -> bool:
        """Grant a free 5-card Tavern Starter Pack the first time the player engages with cards."""
        if self.starter_granted:
            return False
        self.starter_granted = True
        for sid in STARTER_DECK_SPECIES:
            if self.total_copies(sid) == 0:
                self.add_card(sid, holo=False, qty=1)
        if not self.active_deck:
            self.active_deck = [(sid, False) for sid in STARTER_DECK_SPECIES if self.count(sid, False) > 0]
        return True

    # --- Deck building --------------------------------------------------------

    def toggle_deck_card(self, species_id: str, holo: bool = False, max_size: int = DECK_SIZE_MASTER) -> bool:
        """Add or remove one copy of `(species_id, holo)` from `active_deck`. Returns True if now in deck."""
        key = (species_id, bool(holo))
        if key in self.active_deck:
            self.active_deck.remove(key)
            return False
        if self.count(species_id, bool(holo)) <= 0 or len(self.active_deck) >= max_size:
            return False
        self.active_deck.append(key)
        return True

    def build_hand_for_match(self, hand_size: int = DECK_SIZE_QUICK) -> list[tuple[str, bool]]:
        """Return exactly `hand_size` owned cards for a match, topping up from strongest owned cards if short."""
        self.ensure_starter_pack()
        self._trim_deck_to_owned()
        hand: list[tuple[str, bool]] = list(self.active_deck[:hand_size])
        if len(hand) >= hand_size:
            return hand

        used: dict[tuple[str, bool], int] = {}
        for k in hand:
            used[k] = used.get(k, 0) + 1

        # Pool all remaining owned copies, preferring Holo then higher Power
        pool: list[tuple[int, int, str, bool]] = []
        for sid, spec in CARD_CATALOG.items():
            for is_holo in (True, False):
                avail = self.count(sid, is_holo) - used.get((sid, is_holo), 0)
                for _ in range(max(0, avail)):
                    pool.append((1 if is_holo else 0, spec.power, sid, is_holo))
        pool.sort(reverse=True)
        for _, _, sid, is_holo in pool:
            if len(hand) >= hand_size:
                break
            hand.append((sid, is_holo))
        return hand

    # --- Summary metrics ------------------------------------------------------

    def total_unique(self) -> int:
        return len(set(self.normal) | set(self.holo))

    def total_holo_unique(self) -> int:
        return len(self.holo)

    def total_cards(self) -> int:
        return sum(self.normal.values()) + sum(self.holo.values())

    def collection_value_copper(self) -> int:
        total = 0
        for sid, qty in self.normal.items():
            total += card_trade_value(sid, holo=False) * max(0, int(qty))
        for sid, qty in self.holo.items():
            total += card_trade_value(sid, holo=True) * max(0, int(qty))
        return total

    # --- Pack <-> Binder transfer ---------------------------------------------

    def withdraw_to_inventory(self, inventory: Any, species_id: str, holo: bool = False) -> tuple[bool, str]:
        """Move 1 copy of `(species_id, holo)` from the Binder into `inventory` as a tradeable `MonsterCardItem`."""
        from assets.items import make_inventory_item
        from assets.items.card_items import card_item_id

        if self.count(species_id, holo) <= 0:
            return False, "You don't own that card."
        item_id = card_item_id(species_id, holo=holo)
        inv_item = make_inventory_item(item_id, quantity=1)
        if inventory.add_item(inv_item) is None:
            return False, "Your pack is full!"
        self.remove_card(species_id, holo=holo, qty=1)
        return True, f"Moved {inv_item.name} to your pack."

    def deposit_from_inventory(self, inventory: Any, slot_idx: int) -> tuple[bool, str]:
        """Store 1 `MonsterCardItem` from `inventory.active_bag.slots[slot_idx]` into the Binder."""
        from assets.items.card_items import parse_card_item_id

        slots = inventory.active_bag.slots
        if slot_idx < 0 or slot_idx >= len(slots):
            return False, "Invalid slot."
        inv_item = slots[slot_idx]
        if inv_item is None:
            return False, "Empty slot."
        parsed = parse_card_item_id(inv_item.item_id)
        if parsed is None:
            return False, "That item is not a Bestiary Card."
        sid, is_holo = parsed
        qty = max(1, int(inv_item.quantity))
        self.add_card(sid, holo=is_holo, qty=qty)
        slots[slot_idx] = None
        spec = CARD_CATALOG[sid]
        label = f"Holographic {spec.name} Card" if is_holo else f"{spec.name} Card"
        return True, f"Stored {qty}x {label} in your Card Binder."

    # --- Persistence ----------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "normal": {k: int(v) for k, v in self.normal.items() if int(v) > 0 and k in CARD_CATALOG},
            "holo": {k: int(v) for k, v in self.holo.items() if int(v) > 0 and k in CARD_CATALOG},
            "active_deck": [[sid, bool(h)] for sid, h in self.active_deck if sid in CARD_CATALOG],
            "starter_granted": bool(self.starter_granted),
            "wins": max(0, int(self.wins)),
            "losses": max(0, int(self.losses)),
            "draws": max(0, int(self.draws)),
            "opponents_beaten": sorted(self.opponents_beaten),
        }

    @classmethod
    def from_dict(cls, data: Any) -> CardCollection:
        col = cls()
        if not isinstance(data, dict):
            return col
        raw_n = data.get("normal", {})
        if isinstance(raw_n, dict):
            for k, v in raw_n.items():
                if str(k) in CARD_CATALOG and isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0:
                    col.normal[str(k)] = int(v)
        raw_h = data.get("holo", {})
        if isinstance(raw_h, dict):
            for k, v in raw_h.items():
                if str(k) in CARD_CATALOG and isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0:
                    col.holo[str(k)] = int(v)
        raw_deck = data.get("active_deck", [])
        if isinstance(raw_deck, list):
            for entry in raw_deck:
                if isinstance(entry, (list, tuple)) and len(entry) == 2:
                    sid, is_h = str(entry[0]), bool(entry[1])
                    if sid in CARD_CATALOG:
                        col.active_deck.append((sid, is_h))
        col.starter_granted = bool(data.get("starter_granted", False))
        col.wins = max(0, int(data.get("wins", 0) or 0))
        col.losses = max(0, int(data.get("losses", 0) or 0))
        col.draws = max(0, int(data.get("draws", 0) or 0))
        raw_opp = data.get("opponents_beaten", [])
        if isinstance(raw_opp, list):
            col.opponents_beaten = {str(x) for x in raw_opp if str(x)}
        col._trim_deck_to_owned()
        return col
