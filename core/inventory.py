"""Engine-agnostic grid Inventory system (RuneScape / Warcraft style, 25 slots per bag).

Designed with a multi-bag container (`Inventory.bags`) under the hood so extra bags
and tabs can be added later without changing the core slot API or save format.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from core.icon_variants import split_icon_variant, variant_family, with_icon_variant
from core.diagnostics import note_swallowed

DEFAULT_BAG_SLOTS: int = 25  # 5x5 grid
MAX_STACK_SIZE: int = 99     # max quantity per stackable inventory slot


EQUIPPABLE_CATEGORIES: frozenset[str] = frozenset({"weapon", "armor", "trinket", "profession", "shield", "offhand"})


def get_item_ammo_type(item: InventoryItem | None) -> str:
    """Return the logical ammo family (`'bolts'`, `'arrows'`, `'pellets'`, ...) if `item` is ammunition, else `''`."""
    if item is None:
        return ""
    cat = (item.category or "").strip().lower()
    if cat == "ammo":
        explicit = (getattr(item, "ammo_type", "") or "").strip().lower()
        if explicit:
            return explicit
        try:
            from assets.items import get_item

            cat_item = get_item(item.item_id)
            if cat_item is not None and (getattr(cat_item, "category", "") or "").lower() == "ammo":
                ca = (getattr(cat_item, "ammo_type", "") or "").strip().lower()
                if ca:
                    return ca
        except Exception:
            note_swallowed()
        return (item.subtype or item.item_id or "").strip().lower()
    try:
        from assets.items import AmmoItem, get_item

        cat_item = get_item(item.item_id)
        if isinstance(cat_item, AmmoItem):
            return (cat_item.ammo_type or "").strip().lower()
    except Exception:
        note_swallowed()
    return ""


def is_dual_wield_item(item: InventoryItem | None) -> bool:
    """Return True if `item` is a paired dual-wield weapon (one in each hand, e.g. Twin Daggers)."""
    if item is None or (item.category or "").strip().lower() != "weapon":
        return False
    hands_stat = str(item.stats.get("Hands", "")).lower()
    if "dual-wield" in hands_stat or "dual_wield" in hands_stat:
        return True
    try:
        from assets.items import get_item

        cat_item = get_item(item.item_id)
        if cat_item is not None and bool(getattr(cat_item, "is_dual_wield", False)):
            return True
    except Exception:
        note_swallowed()
    return False


def is_two_handed_item(item: InventoryItem | None) -> bool:
    """Return True if `item` occupies both hands (single two-handed weapon or dual-wield pair)."""
    if item is None or (item.category or "").strip().lower() != "weapon":
        return False
    if is_dual_wield_item(item):
        return True
    hands_stat = str(item.stats.get("Hands", "")).lower()
    if "two-handed" in hands_stat or "two_handed" in hands_stat:
        return True
    try:
        from assets.items import get_item

        cat_item = get_item(item.item_id)
        if cat_item is not None and bool(getattr(cat_item, "is_two_handed", False)):
            return True
    except Exception:
        note_swallowed()
    return False


ARMOR_SLOT_NAMES: tuple[str, ...] = ("head", "chest", "legs", "hands", "feet")


def equip_slot_key(item: InventoryItem) -> str | None:
    """Return the unique equipment slot key for `item`, or None if it is not equippable.

    - Weapons, Trinkets, and Off-Hand/Shields each allow one equipped item per slot.
    - Armor equips by body slot: `armor:head`, `armor:chest`, `armor:legs`, `armor:hands` or `armor:feet`.
    - Profession tools allow one equipped item per profession subtype (e.g. one pickaxe and one fishing rod).
    """
    cat = (item.category or "").strip().lower()
    sub = (item.subtype or "").strip().lower()
    if cat not in EQUIPPABLE_CATEGORIES:
        return None
    if cat in ("shield", "offhand") or sub == "shield":
        return "offhand"
    if cat == "armor":
        slot_stat = str(item.stats.get("Slot", "")).strip().lower()
        if slot_stat in ARMOR_SLOT_NAMES:
            return f"armor:{slot_stat}"
        if any(k in sub for k in ("glove", "gauntlet", "mitt")):
            return "armor:hands"
        if any(k in sub for k in ("boot", "sabaton", "shoe", "sandal", "slipper")):
            return "armor:feet"
        if "helm" in sub or "head" in sub or "hat" in sub or "hood" in sub or "crown" in sub:
            return "armor:head"
        if "leg" in sub or "pant" in sub or "greave" in sub or "chauss" in sub:
            return "armor:legs"
        return "armor:chest"
    if cat == "trinket":
        if sub == "pet":
            return None  # cosmetic familiar charms are click-to-summon, never worn
        slot_txt = str(item.stats.get("Slot", "")).lower()
        if "charm" in sub or "instrument" in sub or "charm" in slot_txt or "instrument" in slot_txt:
            return "trinket:charm"
        return "trinket:necklace"
    if cat == "profession":
        return f"profession:{sub or (item.item_id or '').strip().lower()}"
    return cat


PAPER_DOLL_SLOT_KEYS: frozenset[str] = frozenset({
    "armor:head", "armor:chest", "armor:legs", "armor:hands", "armor:feet", "weapon", "offhand", "trinket:necklace", "trinket:charm",
})

SOCKETABLE_SLOT_KEYS: frozenset[str] = frozenset({
    "armor:head", "armor:chest", "armor:legs", "weapon", "offhand",
})


def is_paper_doll_item(item: InventoryItem | None) -> bool:
    """True if `item` is currently equipped in a slot shown on the Equipment page (so the grid hides it)."""
    if item is None or not getattr(item, "equipped", False):
        return False
    return equip_slot_key(item) in PAPER_DOLL_SLOT_KEYS


def _upgrade_icon_key(icon_key: str, item_id: str) -> str:
    """Give legacy saved icon keys of shared families a stable per-item variant suffix."""
    if icon_key in ("ingredient_fish", "ingredient_herb") and item_id.startswith("ing_"):
        return f"{icon_key}:{item_id[4:]}"  # legacy generic ingredient icon -> per-species icon
    base, _ = split_icon_variant(icon_key)
    if "@" in icon_key or variant_family(base) is None:
        return icon_key
    return with_icon_variant(icon_key, item_id)


_LEGACY_WARD_RE = re.compile(r"\b(Fire|Water|Shadow) Ward\b")
_DROPPED_STATS: tuple[str, ...] = (   # flavor-only or never-implemented attributes older saves still carry
    "Trait", "Tradition", "Poise", "Block Stability", "Bolt Velocity", "Arcane Sight", "Beast Ward",
    "Undead Ward", "Undead Smite", "Knockback Force", "Swing Momentum",
)
_DAGGER_EDGE_RE = re.compile(r"\+(\d+) (Ice|Water|Fire|Nature|Arcane) Damage")   # old "Ice Edge": "+2 Ice Damage"


_STAT_REV: int = 2   # 1: Coin Find / Charge Refresh lowered; 2: Stride / Swiftness / Quick-Cast lowered
_SPEED_KEYS: tuple[str, ...] = ("Stride", "Swiftness", "Quick-Cast")
_UTILITY_KEYS: tuple[str, ...] = ("Coin Find", "Charge Refresh", "Charge Efficiency")


def _two_thirds(value: str | int) -> int:
    return max(1, int(round(int(value) * 2 / 3)))


def _rescale_utility_stats(stats: dict[str, str], affixes: list[dict]) -> None:
    """One-time conversion of a saved item: lower utility percentages and drop the % from Spell Focus."""
    for key, value in stats.items():
        if key in _UTILITY_KEYS:
            value = re.sub(r"\d+", lambda m: str(_two_thirds(m[0])), value, count=1)
        elif key in ("Spell Focus", "Ward Potency"):
            value = value.replace("%", "")
        else:  # summary lines such as a gem's "Socket Bonus" or a forge item's "Effect"
            value = re.sub(r"(\d+)(?=% (?:Coin Find|Charge Refresh))", lambda m: str(_two_thirds(m[1])), value)
            value = re.sub(r"(\d+)% Spell Focus", r"\1 Spell Focus", value)
        stats[key] = value
    for afx in affixes:
        stat = str(afx.get("stat", ""))
        if stat in ("coin_find", "charge_refresh") and "value" in afx:
            afx["value"] = _two_thirds(afx["value"])
            label = "Coin Find" if stat == "coin_find" else "Charge Refresh"
            afx["label"] = f"+{afx['value']}% {label}"


def _rescale_speed_stats(stats: dict[str, str]) -> None:
    """One-time conversion of a saved item to a third of its old Stride / Swiftness numbers."""
    def third(text: str) -> str:
        return str(max(1, int(round(int(text) / 3))))

    for key, value in stats.items():
        if key in _SPEED_KEYS:
            stats[key] = re.sub(r"\d+", lambda m: third(m[0]), value, count=1)
        else:
            stats[key] = re.sub(r"\d+(?=% (?:Stride|Swiftness))", lambda m: third(m[0]), value)


def modernize_resist_text(text: str) -> str:
    """Rewrite gear "Ward" wording from older saves to "Resistance" (ward *spells* keep their names)."""
    return _LEGACY_WARD_RE.sub(r"\1 Resistance", text).replace("All Wards", "All Resistances")


def _migrate_stats(raw: dict) -> dict[str, str]:
    """Saved `stats` -> current names: drop flavor attributes and rename gear wards."""
    out: dict[str, str] = {}
    for key, value in raw.items():
        k, v = str(key), str(value)
        if k in _DROPPED_STATS:
            continue
        edge = _DAGGER_EDGE_RE.fullmatch(v) if k.endswith(" Edge") else None
        if edge:
            el = "Water" if edge[2] == "Ice" else edge[2]
            out[f"{el} Damage"] = f"+{edge[1]}"
            continue
        if _LEGACY_WARD_RE.fullmatch(k):
            v = v.removesuffix(f" {k}")
        elif k == "Socket Bonus":
            v = re.sub(r"(\+\d+) Ward\b", r"\1 All Resistances", v)
        out[modernize_resist_text(k)] = v
    return out


@dataclass
class InventoryItem:
    """Single item occupying one inventory grid slot."""

    item_id: str
    name: str
    category: str = "misc"       # "weapon" | "armor" | "trinket" | "profession" | "misc"
    subtype: str = ""            # "sword" | "axe" | "robe" | "necklace" | "fishing_rod" | "pickaxe" | ...
    rarity: str = "common"       # "common" | "magic" | "renowned" | "sacred"
    value_copper: int = 0
    icon_key: str = "generic"    # "short_sword" | "pickaxe" | "fishing_rod" | "generic"
    description: str = ""
    quantity: int = 1
    stackable: bool = False
    equipped: bool = False
    charges: int = 0
    max_charges: int = 0
    charge_regen_accum: float = 0.0
    spell_id: str = ""
    ammo_type: str = ""
    rolled_min_damage: int = 0
    rolled_max_damage: int = 0
    roll_quality: float = -1.0
    affixes: list[dict[str, Any]] = field(default_factory=list)
    sockets: int = 0
    socketed_gems: list[str] = field(default_factory=list)
    set_id: str = ""
    stats: dict[str, str] = field(default_factory=dict)
    # Black-market "hot goods": in-game-hour stamp (`core.black_market` clock) before which the Auction House refuses it.
    hot_until: float = 0.0

    @property
    def open_sockets(self) -> int:
        """Number of empty gem sockets remaining on this item."""
        return max(0, int(self.sockets) - len(self.socketed_gems))

    def can_socket_gem(self, gem_item: InventoryItem | None) -> bool:
        """Return True if `gem_item` is a socketable gem and this item has an open socket."""
        if gem_item is None or self.open_sockets <= 0:
            return False
        if (gem_item.category or "").strip().lower() != "gem":
            return False
        slot_k = equip_slot_key(self)
        return slot_k in SOCKETABLE_SLOT_KEYS

    def socket_gem(self, gem_item: InventoryItem) -> bool:
        """Socket 1 gem from `gem_item` into this item. Returns True on success."""
        if not self.can_socket_gem(gem_item):
            return False
        self.socketed_gems.append(str(gem_item.item_id))
        self.sync_socket_stat()
        return True

    def sync_socket_stat(self) -> None:
        """Keep the human-readable `Sockets` tooltip stat synchronized with live sockets/gems."""
        if self.sockets > 0:
            filled = len(self.socketed_gems)
            self.stats["Sockets"] = f"{filled} / {self.sockets}"
        else:
            self.stats.pop("Sockets", None)

    @property
    def has_usable_spell_charges(self) -> bool:
        """True if this item (armor/trinket) carries spell charges invoked via right-click."""
        cat = (self.category or "").strip().lower()
        return cat != "weapon" and bool(self.spell_id) and self.max_charges > 0

    def sync_charge_stat(self) -> None:
        """Keep the human-readable `Charges` tooltip stat synchronized with live charge counts."""
        if self.max_charges > 0:
            if self.has_usable_spell_charges:
                from assets.magic import SPELL_CATALOG

                sp = SPELL_CATALOG.get(self.spell_id)
                sp_name = sp.name if sp is not None else self.spell_id
                self.stats["Right-Click Spell"] = f"{sp_name} ({self.charges}/{self.max_charges})"
            else:
                if (self.subtype or "").strip().lower() == "mace" and self.spell_id:
                    from assets.magic import SPELL_CATALOG

                    sp = SPELL_CATALOG.get(self.spell_id)
                    self.stats.pop("Right-Click Spell", None)  # carried by maces in older saves
                    self.stats["Spell"] = sp.name if sp is not None else self.spell_id
                self.stats["Charges"] = f"{self.charges} / {self.max_charges}"

    def consume_charge(self) -> bool:
        """Consume 1 spell charge if available and update tooltip stats."""
        if self.max_charges <= 0 or self.charges <= 0:
            return False
        self.charges = max(0, int(self.charges) - 1)
        self.sync_charge_stat()
        return True

    def recharge_full(self) -> int:
        """Restore all missing charges on this item; returns number of charges restored."""
        if self.max_charges <= 0 or self.charges >= self.max_charges:
            return 0
        restored = int(self.max_charges) - int(self.charges)
        self.charges = int(self.max_charges)
        self.charge_regen_accum = 0.0
        self.sync_charge_stat()
        return restored

    def tick_charge_regen(self, dt: float, interval_s: float = 45.0) -> bool:
        """Slowly refresh 1 charge every `interval_s` seconds when depleted. Returns True if a charge refreshed."""
        if self.max_charges <= 0 or self.charges >= self.max_charges or dt <= 0.0:
            return False
        step = max(1.0, float(interval_s))
        self.charge_regen_accum += float(dt)
        gained = False
        while self.charge_regen_accum >= step and self.charges < self.max_charges:
            self.charge_regen_accum -= step
            self.charges += 1
            gained = True
        if self.charges >= self.max_charges:
            self.charge_regen_accum = 0.0
        if gained:
            self.sync_charge_stat()
        return gained

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "item_id": self.item_id,
            "name": self.name,
            "category": self.category,
            "subtype": self.subtype,
            "rarity": self.rarity,
            "value_copper": int(self.value_copper),
            "icon_key": self.icon_key,
            "description": self.description,
            "quantity": int(self.quantity),
            "stackable": bool(self.stackable),
            "equipped": bool(self.equipped),
            "stat_rev": _STAT_REV,
        }
        if self.max_charges > 0:
            d["charges"] = int(self.charges)
            d["max_charges"] = int(self.max_charges)
        if self.spell_id:
            d["spell_id"] = str(self.spell_id)
        if self.ammo_type:
            d["ammo_type"] = str(self.ammo_type)
        if self.rolled_min_damage > 0 and self.rolled_max_damage > 0:
            d["rolled_min_damage"] = int(self.rolled_min_damage)
            d["rolled_max_damage"] = int(self.rolled_max_damage)
        if self.roll_quality >= 0.0:
            d["roll_quality"] = round(float(self.roll_quality), 3)
        if self.affixes:
            d["affixes"] = [dict(a) for a in self.affixes]
        if self.sockets > 0:
            d["sockets"] = int(self.sockets)
        if self.socketed_gems:
            d["socketed_gems"] = [str(g) for g in self.socketed_gems]
        if self.set_id:
            d["set_id"] = str(self.set_id)
        if self.stats:
            d["stats"] = dict(self.stats)
        if self.hot_until > 0.0:
            d["hot_until"] = round(float(self.hot_until), 2)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InventoryItem:
        raw_stats = data.get("stats", {})
        stats = _migrate_stats(raw_stats) if isinstance(raw_stats, dict) else {}
        raw_affixes = data.get("affixes", [])
        affixes = [dict(a) for a in raw_affixes if isinstance(a, dict)] if isinstance(raw_affixes, list) else []
        rev = int(data.get("stat_rev", 0) or 0)
        if rev < 1:
            _rescale_utility_stats(stats, affixes)
        if rev < 2:
            _rescale_speed_stats(stats)
        raw_gems = data.get("socketed_gems", [])
        socketed_gems = [str(g) for g in raw_gems if g] if isinstance(raw_gems, list) else []
        sockets = max(len(socketed_gems), min(3, max(0, int(data.get("sockets", 0) or 0))))
        max_c = max(0, int(data.get("max_charges", 0)))
        cur_c = max(0, min(max_c, int(data.get("charges", max_c)))) if max_c > 0 else 0
        item = cls(
            item_id=str(data.get("item_id", "")),
            name=str(data.get("name", "Unknown Item")),
            category=str(data.get("category", "misc")),
            subtype=str(data.get("subtype", "")),
            rarity=str(data.get("rarity", "common")),
            value_copper=max(0, int(data.get("value_copper", 0))),
            icon_key=_upgrade_icon_key(str(data.get("icon_key", "generic")), str(data.get("item_id", ""))),
            description=str(data.get("description", "")),
            quantity=max(1, int(data.get("quantity", 1))),
            stackable=bool(data.get("stackable", False)),
            equipped=bool(data.get("equipped", False)),
            charges=cur_c,
            max_charges=max_c,
            spell_id=str(data.get("spell_id", "") or ""),
            ammo_type=str(data.get("ammo_type", "") or ""),
            rolled_min_damage=max(0, int(data.get("rolled_min_damage", 0))),
            rolled_max_damage=max(0, int(data.get("rolled_max_damage", 0))),
            roll_quality=float(data.get("roll_quality", -1.0)),
            affixes=affixes,
            sockets=sockets,
            socketed_gems=socketed_gems,
            set_id=str(data.get("set_id", "") or ""),
            stats=stats,
            hot_until=max(0.0, float(data.get("hot_until", 0.0) or 0.0)),
        )
        if max_c > 0:
            item.sync_charge_stat()
        if sockets > 0:
            item.sync_socket_stat()
        return item


def make_starter_sword() -> InventoryItem:
    from assets.items import make_inventory_item

    return make_inventory_item("short_sword")


def make_starter_pickaxe() -> InventoryItem:
    from assets.items import make_inventory_item

    return make_inventory_item("pickaxe")


def make_starter_fishing_rod() -> InventoryItem:
    from assets.items import make_inventory_item

    return make_inventory_item("fishing_rod")


class InventoryBag:
    """Fixed-size grid bag (default 25 slots = 5x5) where each item occupies one slot."""

    def __init__(self, name: str = "Backpack", capacity: int = DEFAULT_BAG_SLOTS) -> None:
        self.name: str = name
        self.capacity: int = max(1, int(capacity))
        self.base_capacity: int = self.capacity  # visible grid size; hidden equipped gear may extend `slots` beyond it
        self.paper_doll: bool = False  # True for the player: gear on the Equipment page does not occupy a grid slot
        self.slots: list[InventoryItem | None] = [None] * self.capacity

    @property
    def used_slots(self) -> int:
        if self.paper_doll:
            return sum(1 for s in self.slots[: self.base_capacity] if s is not None and not is_paper_doll_item(s))
        return sum(1 for s in self.slots if s is not None)

    @property
    def free_slots(self) -> int:
        """Number of grid slots available for new items (including hidden paper-doll gear slots)."""
        if self.paper_doll:
            return sum(1 for s in self.slots[: self.base_capacity] if s is None or is_paper_doll_item(s))
        return sum(1 for s in self.slots[: self.base_capacity] if s is None)

    def _find_empty(self) -> int | None:
        """First empty grid slot; for paper-doll bags, a slot held by hidden equipped gear is freed by moving that gear off-grid."""
        for idx in range(self.base_capacity):
            if self.slots[idx] is None:
                return idx
        if self.paper_doll:
            for idx in range(self.base_capacity):
                if is_paper_doll_item(self.slots[idx]):
                    self.slots.append(self.slots[idx])
                    self.slots[idx] = None
                    self.capacity = len(self.slots)
                    return idx
        return None

    def has_grid_room_for(self, item: InventoryItem) -> bool:
        """True if `item` (currently equipped) can occupy a grid slot once unequipped."""
        for k in range(self.base_capacity):
            if self.slots[k] is None or self.slots[k] is item:
                return True
        return False

    def normalize_equipment(self) -> None:
        """Keep off-grid slots holding only equipped paper-doll gear; return unequipped gear to the grid."""
        if not self.paper_doll:
            return
        base = self.base_capacity
        i = base
        while i < len(self.slots):
            it = self.slots[i]
            if it is None:
                del self.slots[i]
                continue
            if is_paper_doll_item(it):
                i += 1
                continue
            dest = next((k for k in range(base) if self.slots[k] is None), None)
            if dest is not None:
                self.slots[dest] = it
                del self.slots[i]
                continue
            hidden = next((k for k in range(base) if is_paper_doll_item(self.slots[k])), None)
            if hidden is not None:
                self.slots[i], self.slots[hidden] = self.slots[hidden], it
            i += 1
        self.capacity = len(self.slots)

    def get(self, idx: int) -> InventoryItem | None:
        if 0 <= idx < self.capacity:
            return self.slots[idx]
        return None

    def set(self, idx: int, item: InventoryItem | None) -> bool:
        if 0 <= idx < self.capacity:
            self.slots[idx] = item
            return True
        return False

    def add_item(self, item: InventoryItem) -> int | None:
        """Place `item` in matching stack(s) up to `MAX_STACK_SIZE` (99) or open slot(s); return first slot index or None."""
        if item.stackable:
            remaining = max(1, int(item.quantity))
            first_slot: int | None = None
            # 1. Top up existing matching stacks below MAX_STACK_SIZE
            for idx, existing in enumerate(self.slots):
                if existing is not None and existing.item_id == item.item_id and existing.quantity < MAX_STACK_SIZE:
                    space = MAX_STACK_SIZE - existing.quantity
                    add_n = min(space, remaining)
                    existing.quantity += add_n
                    remaining -= add_n
                    if first_slot is None:
                        first_slot = idx
                    if remaining <= 0:
                        return first_slot
            # 2. Spill any remaining quantity into empty slots (up to 99 per slot)
            while remaining > 0:
                idx = self._find_empty()
                if idx is None:
                    break
                chunk = min(MAX_STACK_SIZE, remaining)
                placed = InventoryItem.from_dict(item.to_dict())
                placed.quantity = chunk
                self.slots[idx] = placed
                remaining -= chunk
                if first_slot is None:
                    first_slot = idx
            return first_slot
        idx = self._find_empty()
        if idx is not None:
            self.slots[idx] = item
            return idx
        return None

    def move_or_swap(self, src_idx: int, dst_idx: int) -> bool:
        """Move item from `src_idx` to `dst_idx`, merging matching stacks up to 99 or swapping."""
        if not (0 <= src_idx < self.capacity and 0 <= dst_idx < self.capacity):
            return False
        if src_idx == dst_idx:
            return False
        src_item = self.slots[src_idx]
        if src_item is None:
            return False
        dst_item = self.slots[dst_idx]
        if dst_item is not None and src_item.stackable and dst_item.item_id == src_item.item_id:
            if dst_item.quantity < MAX_STACK_SIZE:
                space = MAX_STACK_SIZE - dst_item.quantity
                moved = min(space, src_item.quantity)
                dst_item.quantity += moved
                src_item.quantity -= moved
                if src_item.quantity <= 0:
                    self.slots[src_idx] = None
                return True
        self.slots[dst_idx], self.slots[src_idx] = src_item, dst_item
        return True

    def remove(self, idx: int) -> InventoryItem | None:
        if 0 <= idx < self.capacity:
            item = self.slots[idx]
            self.slots[idx] = None
            return item
        return None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "name": self.name,
            "capacity": self.capacity,
            "base_capacity": self.base_capacity,
            "slots": {str(i): item.to_dict() for i, item in enumerate(self.slots) if item is not None},
        }
        if self.paper_doll:
            d["paper_doll"] = True
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InventoryBag:
        cap = max(1, int(data.get("capacity", DEFAULT_BAG_SLOTS)))
        bag = cls(name=str(data.get("name", "Backpack")), capacity=cap)
        bag.base_capacity = max(1, min(cap, int(data.get("base_capacity", cap))))
        bag.paper_doll = bool(data.get("paper_doll", cap > bag.base_capacity))
        raw_slots = data.get("slots", {})
        if isinstance(raw_slots, dict):
            for k, v in raw_slots.items():
                try:
                    idx = int(k)
                except (TypeError, ValueError):
                    continue
                if 0 <= idx < cap and isinstance(v, dict):
                    item = InventoryItem.from_dict(v)
                    if item.item_id:
                        bag.slots[idx] = item
        return bag


class Inventory:
    """Player inventory supporting one or more bags (starts with a single 25-slot bag)."""

    def __init__(self, bags: list[InventoryBag] | None = None) -> None:
        self.bags: list[InventoryBag] = bags if bags else [InventoryBag()]
        self.active_bag_idx: int = 0
        # Owner hook returning `(character_level, allocated_stats)`; when set, `equip_slot` enforces item
        # level/stat requirements (see `core/item_requirements.py`). Bare inventories enforce nothing.
        self.requirement_provider: Callable[[], tuple[int, dict[str, int]]] | None = None
        # Only Bard characters (e.g. Lirael) may equip musical instrument trinkets.
        self.can_equip_instruments: bool = False

    def owner_level_and_stats(self, ignoring: tuple[InventoryItem, ...] = ()) -> tuple[int, dict[str, int]] | None:
        """Owner's `(level, stat totals)` for requirement checks: baseline + allocated points + equipped gear.

        Temporary spell buffs are deliberately excluded, and any item in `ignoring` (the gear about to be swapped
        out) is treated as unequipped so it cannot prop up the requirement of its own replacement.
        Returns None when this inventory has no owner hook (no requirements enforced).
        """
        if self.requirement_provider is None:
            return None
        from core.stats import compute_character_stats

        level, allocated = self.requirement_provider()
        was = [(it, it.equipped) for it in ignoring]
        for it, _ in was:
            it.equipped = False
        try:
            totals = compute_character_stats(self, None, allocated_stats=allocated).as_dict()
        finally:
            for it, flag in was:
                it.equipped = flag
        return int(level), totals

    def unmet_requirements(self, item: InventoryItem, ignoring: tuple[InventoryItem, ...] = ()) -> list[str]:
        """Shortfalls preventing the owner from equipping `item` right now (empty list if allowed)."""
        if (item.subtype or "").strip().lower() == "instrument" and not self.can_equip_instruments:
            return ["Bard class (only a Bard can equip musical instruments)"]
        from core.item_requirements import get_item_requirements, unmet_requirements

        owner = self.owner_level_and_stats(ignoring)
        if owner is None:
            return []
        return unmet_requirements(get_item_requirements(item), owner[0], owner[1])

    @property
    def active_bag(self) -> InventoryBag:
        idx = max(0, min(len(self.bags) - 1, self.active_bag_idx))
        return self.bags[idx]

    @property
    def capacity(self) -> int:
        return self.active_bag.capacity

    @property
    def used_slots(self) -> int:
        return self.active_bag.used_slots

    @property
    def free_slots(self) -> int:
        return self.active_bag.free_slots

    @property
    def visible_capacity(self) -> int:
        """Number of grid slots shown in the UI (excludes off-grid hidden equipped gear)."""
        return self.active_bag.base_capacity

    def set_paper_doll(self, enabled: bool = True) -> None:
        """Hide gear shown on the Equipment page from the grid (player inventory only)."""
        for bag in self.bags:
            bag.paper_doll = bool(enabled)
            bag.normalize_equipment()

    def normalize_equipment(self) -> None:
        for bag in self.bags:
            bag.normalize_equipment()

    def get_slot(self, idx: int) -> InventoryItem | None:
        return self.active_bag.get(idx)

    def add_item(self, item: InventoryItem) -> int | None:
        for bag in self.bags:
            slot = bag.add_item(item)
            if slot is not None:
                return slot
        return None

    def move_or_swap(self, src_idx: int, dst_idx: int) -> bool:
        return self.active_bag.move_or_swap(src_idx, dst_idx)

    def remove_slot(self, idx: int) -> InventoryItem | None:
        """Remove and return the item at `idx` in the active bag, clearing its equipped flag."""
        item = self.active_bag.remove(idx)
        if item is not None:
            item.equipped = False
        return item

    def consume_slot(self, slot_idx: int) -> tuple[bool, str, InventoryItem | None]:
        """Consume 1 unit of a consumable item at `slot_idx`, removing the stack if depleted."""
        item = self.get_slot(slot_idx)
        if item is None:
            return False, "No item in that slot.", None
        if (item.category or "").strip().lower() != "consumable":
            return False, f"{item.name} cannot be consumed.", None
        consumed = InventoryItem.from_dict(item.to_dict())
        consumed.quantity = 1
        if item.quantity > 1:
            item.quantity -= 1
        else:
            self.active_bag.remove(slot_idx)
        return True, f"Consumed {consumed.name}.", consumed

    def get_equipped(self, category: str, subtype: str = "") -> InventoryItem | None:
        """Return the currently equipped item for `category` (and optional `subtype` or armor slot)."""
        cat = (category or "").strip().lower()
        sub = (subtype or "").strip().lower()
        if cat == "profession" and sub:
            target_key = f"profession:{sub}"
        elif cat == "armor" and sub in ARMOR_SLOT_NAMES:
            target_key = f"armor:{sub}"
        elif cat == "armor" and not sub:
            target_key = "armor:chest"
        elif cat == "trinket" and sub == "instrument":
            for bag in self.bags:
                for item in bag.slots:
                    if item is not None and item.equipped and (item.subtype or "").strip().lower() == "instrument":
                        return item
            return None
        elif cat == "trinket" and sub in ("necklace", "charm"):
            target_key = f"trinket:{sub}"
        elif cat in ("shield", "offhand") or sub == "shield":
            target_key = "offhand"
        else:
            target_key = cat
        for bag in self.bags:
            for item in bag.slots:
                if item is not None and item.equipped:
                    k = equip_slot_key(item)
                    if (
                        k == target_key
                        or (cat == "profession" and not sub and (k or "").startswith("profession:"))
                        or (cat == "trinket" and not sub and (k or "").startswith("trinket:"))
                    ):
                        return item
        return None

    def get_equipped_for_item(self, item: InventoryItem | None) -> InventoryItem | None:
        """Return the currently equipped item sharing `item`'s equipment slot, or None if
        `item` is already equipped, not equippable, or no item is equipped in that slot."""
        if item is None or getattr(item, "equipped", False):
            return None
        key = equip_slot_key(item)
        if key is None:
            return None
        for bag in self.bags:
            for eq in bag.slots:
                if eq is not None and eq.equipped and eq is not item:
                    eq_key = equip_slot_key(eq)
                    if eq_key == key:
                        return eq
                    if key == "offhand" and eq_key == "weapon" and is_two_handed_item(eq):
                        return eq
                    if key == "weapon" and is_two_handed_item(item) and eq_key == "offhand":
                        return eq
        return None

    def equip_slot(self, slot_idx: int) -> tuple[bool, str]:
        """Equip (or toggle unequip) the item at `slot_idx`, replacing any currently equipped item in that slot."""
        item = self.get_slot(slot_idx)
        if item is None:
            return False, "No item in that slot."
        key = equip_slot_key(item)
        if key is None:
            return False, f"{item.name} cannot be equipped."
        bag_of_item = next((b for b in self.bags if any(x is item for x in b.slots)), self.active_bag)
        if item.equipped:
            if bag_of_item.paper_doll and not bag_of_item.has_grid_room_for(item):
                return False, f"No room in your pack to unequip {item.name}."
            item.equipped = False
            return True, f"Unequipped {item.name}."

        to_unequip: list[tuple[InventoryItem, str]] = []
        for bag in self.bags:
            for other in bag.slots:
                if other is None or other is item or not other.equipped:
                    continue
                other_key = equip_slot_key(other)
                if other_key == key:
                    to_unequip.append((other, other.name))
                elif key == "weapon" and is_two_handed_item(item) and other_key == "offhand":
                    # Two-handed weapons cannot be used together with a shield/off-hand!
                    to_unequip.append((other, f"{other.name} (two-handed)"))
                elif key == "offhand" and other_key == "weapon" and is_two_handed_item(other):
                    # Equipping a shield unequips any two-handed weapon!
                    to_unequip.append((other, f"{other.name} (two-handed)"))
        if bag_of_item.paper_doll and to_unequip:
            # Gear returning to the grid needs free slots; the newly equipped item frees its own slot.
            returning = [o for o, _n in to_unequip if is_paper_doll_item(o)]
            free = sum(1 for k in range(bag_of_item.base_capacity) if bag_of_item.slots[k] is None)
            free += sum(1 for o in returning if any(bag_of_item.slots[k] is o for k in range(bag_of_item.base_capacity)))
            free += 1 if any(bag_of_item.slots[k] is item for k in range(bag_of_item.base_capacity)) else 0
            if len(returning) > free:
                return False, f"No room in your pack to swap out your current gear for {item.name}."
        missing = self.unmet_requirements(item, ignoring=tuple(o for o, _n in to_unequip))
        if missing:
            return False, f"Cannot equip {item.name}: requires {', '.join(missing)}."
        replaced_names: list[str] = []
        for other, label in to_unequip:
            other.equipped = False
            replaced_names.append(label)
        item.equipped = True
        if replaced_names:
            return True, f"Equipped {item.name} (unequipped {', '.join(replaced_names)})."
        return True, f"Equipped {item.name}."

    def has_item(self, item_id: str) -> bool:
        return any(
            item is not None and item.item_id == item_id
            for bag in self.bags
            for item in bag.slots
        )

    def count_ammo(self, ammo_type: str) -> int:
        """Return total quantity of ammunition matching `ammo_type` (`'bolts'`, `'arrows'`, `'pellets'`, ...) across all bags."""
        target = (ammo_type or "").strip().lower()
        if not target:
            return 0
        total = 0
        for bag in self.bags:
            for item in bag.slots:
                if item is not None and get_item_ammo_type(item) == target:
                    total += max(0, int(item.quantity))
        return total

    def has_ammo(self, ammo_type: str, amount: int = 1) -> bool:
        """Return True if this inventory holds at least `amount` rounds of `ammo_type`."""
        need = max(1, int(amount))
        return self.count_ammo(ammo_type) >= need

    def consume_ammo(self, ammo_type: str, amount: int = 1) -> InventoryItem | None:
        """Expend `amount` rounds of `ammo_type` from this inventory, clearing empty slots.

        Returns a snapshot `InventoryItem` (with `quantity = amount`) representing the expended
        ammunition so callers can inspect ammo properties, or `None` if insufficient ammo exists.
        """
        need = max(1, int(amount))
        target = (ammo_type or "").strip().lower()
        if not target or not self.has_ammo(target, need):
            return None
        remaining = need
        consumed_proto: InventoryItem | None = None
        for bag in self.bags:
            for idx, item in enumerate(bag.slots):
                if item is None or get_item_ammo_type(item) != target:
                    continue
                if consumed_proto is None:
                    consumed_proto = InventoryItem.from_dict(item.to_dict())
                    consumed_proto.quantity = need
                    consumed_proto.equipped = False
                take = min(remaining, max(0, int(item.quantity)))
                item.quantity -= take
                remaining -= take
                if item.quantity <= 0:
                    bag.remove(idx)
                if remaining <= 0:
                    return consumed_proto
        return consumed_proto

    def tick_staff_charges(self, dt: float) -> list[InventoryItem]:
        """Slowly refresh charges on any depleted magic staves in the player's inventory."""
        if dt <= 0.0:
            return []
        from assets.items import get_item

        refreshed: list[InventoryItem] = []
        for bag in self.bags:
            for item in bag.slots:
                if item is None or item.max_charges <= 0 or item.charges >= item.max_charges:
                    continue
                cat_item = get_item(item.item_id)
                interval_s = float(getattr(cat_item, "charge_regen_seconds", 45.0)) if cat_item is not None else 45.0
                if item.tick_charge_regen(dt, interval_s=interval_s):
                    refreshed.append(item)
        return refreshed

    def get_depleted_charged_items(self) -> list[InventoryItem]:
        """Return all charged items (e.g. magic staves) currently missing at least 1 charge."""
        out: list[InventoryItem] = []
        for bag in self.bags:
            for item in bag.slots:
                if item is not None and item.max_charges > 0 and item.charges < item.max_charges:
                    out.append(item)
        return out

    def ensure_starter_items(self, *, backfill_missing: bool = True, auto_equip_defaults: bool = True) -> None:
        """Refresh starter item metadata; on legacy saves, also backfill missing starters and equip defaults."""
        defaults = {m().item_id: m() for m in (make_starter_sword, make_starter_pickaxe, make_starter_fishing_rod)}
        for bag in self.bags:
            for item in bag.slots:
                if item is not None and item.item_id in defaults:
                    canon = defaults[item.item_id]
                    if not item.stats:
                        item.stats = dict(canon.stats)
                    if not item.subtype:
                        item.subtype = canon.subtype
                    if item.category == "tool":
                        item.category = canon.category
                    if not item.rarity:
                        item.rarity = canon.rarity
                    if item.value_copper <= 0:
                        item.value_copper = canon.value_copper
                    if item.item_id == "fishing_rod" and item.name == "Fishing Rod":
                        item.name = canon.name
        if backfill_missing:
            for item_id, starter in defaults.items():
                if not self.has_item(item_id):
                    self.add_item(starter)
        if auto_equip_defaults:
            # Ensure legacy saves (before the equip system) have a default equipped weapon & profession tools
            for cat, sub, default_id in (
                ("weapon", "", "short_sword"),
                ("profession", "pickaxe", "pickaxe"),
                ("profession", "fishing_rod", "fishing_rod"),
            ):
                if self.get_equipped(cat, sub) is None:
                    for bag in self.bags:
                        for item in bag.slots:
                            if item is not None and item.item_id == default_id:
                                item.equipped = True
                                break
                        else:
                            continue
                        break

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_bag_idx": self.active_bag_idx,
            "starters_seeded": True,
            "bags": [b.to_dict() for b in self.bags],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], ensure_starters: bool = True) -> Inventory:
        raw_bags = data.get("bags", [])
        bags = [InventoryBag.from_dict(b) for b in raw_bags if isinstance(b, dict)]
        if not bags:
            return default_starter_inventory() if ensure_starters else cls()
        inv = cls(bags=bags)
        inv.active_bag_idx = max(0, min(len(bags) - 1, int(data.get("active_bag_idx", 0))))
        if ensure_starters:
            is_modern = bool(data.get("starters_seeded", False))
            inv.ensure_starter_items(
                backfill_missing=not is_modern,
                auto_equip_defaults=not is_modern,
            )
        return inv


def default_starter_inventory() -> Inventory:
    """Create a fresh 25-slot inventory pre-stocked with equipped Short Sword, Pickaxe, and Fishing Rod."""
    bag = InventoryBag(name="Backpack", capacity=DEFAULT_BAG_SLOTS)
    sw = make_starter_sword()
    sw.equipped = True
    pk = make_starter_pickaxe()
    pk.equipped = True
    fr = make_starter_fishing_rod()
    fr.equipped = True
    bag.set(0, sw)
    bag.set(1, pk)
    bag.set(2, fr)
    return Inventory(bags=[bag])


# ---------------------------------------------------------------------------
# Stack splitting state, validated numeric selector & cross-inventory placement
# ---------------------------------------------------------------------------


@dataclass
class PendingSplit:
    """Represents a confirmed stack split currently held on the cursor awaiting placement."""

    source_inv: Inventory
    source_slot: int
    amount: int
    item_id: str
    item_name: str
    icon_key: str


class SplitStackInput:
    """Engine-agnostic text-field + Up/Down stepper for the stack-split modal.

    - When unfocused, keyboard Up/Down arrows step the integer value within [0, max_amount].
    - When the text field is focused (clicked), the player can freely enter characters
      (digits, optional leading '-', Backspace) without mid-typing rejection.
    - Calling `try_confirm()` (or pressing Enter) validates the entered value against
      [0, max_amount] and returns `(ok, parsed_value_or_None, error_message)`.
    """

    _MAX_TEXT_LEN: int = 6

    def __init__(self, max_amount: int, initial: int | None = None) -> None:
        self.max_amount: int = max(0, int(max_amount))
        if initial is None:
            default_val = max(1, self.max_amount // 2) if self.max_amount > 0 else 0
        else:
            default_val = max(0, min(self.max_amount, int(initial)))
        self.value: int = default_val
        self.text: str = str(default_val)
        self.focused: bool = False
        self._replace_on_type: bool = False

    @property
    def display_text(self) -> str:
        return self.text

    def focus(self) -> None:
        """Focus the numeric text field; the first typed character replaces the current text."""
        self.focused = True
        self._replace_on_type = True

    def blur(self) -> None:
        """Unfocus the text field."""
        self.focused = False
        self._replace_on_type = False

    def _base_int_for_step(self) -> int:
        try:
            n = int(self.text.strip())
            return max(0, min(self.max_amount, n))
        except ValueError:
            return self.value

    def step_up(self) -> bool:
        """Increment by 1 up to `max_amount`. Returns True if value changed."""
        cur = self._base_int_for_step()
        nxt = min(self.max_amount, cur + 1)
        changed = (nxt != cur) or (self.text != str(nxt))
        self.value = nxt
        self.text = str(nxt)
        self._replace_on_type = self.focused
        return changed

    def step_down(self) -> bool:
        """Decrement by 1 down to 0. Returns True if value changed."""
        cur = self._base_int_for_step()
        nxt = max(0, cur - 1)
        changed = (nxt != cur) or (self.text != str(nxt))
        self.value = nxt
        self.text = str(nxt)
        self._replace_on_type = self.focused
        return changed

    def try_confirm(self) -> tuple[bool, int | None, str]:
        """Validate the current text against [0, max_amount]."""
        raw = self.text.strip()
        if not raw:
            return False, None, f"Invalid amount! Enter a number from 0 to {self.max_amount}."
        try:
            parsed = int(raw)
        except ValueError:
            return False, None, f"Invalid amount! Enter a number from 0 to {self.max_amount}."
        if parsed < 0 or parsed > self.max_amount:
            return False, None, f"Amount must be between 0 and {self.max_amount}."
        self.value = parsed
        self.text = str(parsed)
        return True, parsed, ""

    def handle_key(self, key: str) -> str:
        """Process a key name and return 'confirm', 'cancel', 'changed', or 'ignored'."""
        if key in ("enter", "return"):
            return "confirm"
        if key == "escape":
            return "cancel"
        if key in ("up arrow", "up arrow hold"):
            self.step_up()
            return "changed"
        if key in ("down arrow", "down arrow hold"):
            self.step_down()
            return "changed"

        if not self.focused:
            return "ignored"

        if key in ("backspace", "backspace hold"):
            self._replace_on_type = False
            if self.text:
                self.text = self.text[:-1]
                return "changed"
            return "ignored"

        if key.endswith(" up"):
            return "ignored"
        base = key[:-5] if key.endswith(" hold") else key
        if len(base) == 1 and (base.isdigit() or base == "-"):
            if self._replace_on_type:
                self.text = base
                self._replace_on_type = False
                return "changed"
            if len(self.text) < self._MAX_TEXT_LEN:
                self.text += base
                return "changed"
        return "ignored"


def split_stack_to_slot(
    src_inv: Inventory,
    src_slot: int,
    dst_inv: Inventory,
    dst_slot: int,
    amount: int,
) -> tuple[bool, str]:
    """Place `amount` units from `(src_inv, src_slot)` into `(dst_inv, dst_slot)`.

    Supports splitting within the same inventory or across player and mercenary inventories:
    - Empty destination slot: creates a new stack of `amount` and deducts from source.
    - Matching stackable destination slot with room: tops up destination up to `MAX_STACK_SIZE`.
    - Same source & destination slot: returns the stack unchanged (no-op cancel).
    - Full-stack move onto an occupied slot in the same inventory: swaps slots.
    - Partial split onto a non-matching occupied slot: rejected without modifying either inventory.
    """
    if not (0 <= src_slot < src_inv.capacity and 0 <= dst_slot < dst_inv.capacity):
        return False, "Invalid inventory slot."
    src_item = src_inv.get_slot(src_slot)
    if src_item is None:
        return False, "Source stack is no longer there."
    if not isinstance(amount, int) or amount < 0 or amount > src_item.quantity:
        return False, f"Amount must be between 0 and {src_item.quantity}."
    if amount == 0:
        return False, "Split cancelled."
    if src_inv is dst_inv and src_slot == dst_slot:
        return True, f"Returned {src_item.name} to original slot."

    dst_item = dst_inv.get_slot(dst_slot)
    dst_bag = dst_inv.active_bag
    if dst_bag.paper_doll and dst_slot >= dst_bag.base_capacity:
        return False, "Invalid inventory slot."
    if dst_item is not None and dst_bag.paper_doll and is_paper_doll_item(dst_item):
        # Gear shown on the Equipment page still occupies a hidden grid cell; the grid shows it as empty,
        # so move that gear off-grid and treat the cell as free.
        dst_bag.slots.append(dst_item)
        dst_bag.slots[dst_slot] = None
        dst_bag.capacity = len(dst_bag.slots)
        dst_item = None
    if dst_item is None:
        new_item = InventoryItem.from_dict(src_item.to_dict())
        new_item.quantity = amount
        new_item.equipped = False
        dst_inv.active_bag.set(dst_slot, new_item)
        if amount >= src_item.quantity:
            src_inv.remove_slot(src_slot)
        else:
            src_item.quantity -= amount
        return True, f"Placed {amount}x {new_item.name}."

    if src_item.stackable and dst_item.stackable and dst_item.item_id == src_item.item_id:
        if dst_item.quantity >= MAX_STACK_SIZE:
            return False, f"{dst_item.name} stack is already full ({MAX_STACK_SIZE})."
        space = MAX_STACK_SIZE - dst_item.quantity
        moved = min(space, amount)
        dst_item.quantity += moved
        src_item.quantity -= moved
        if src_item.quantity <= 0:
            src_inv.remove_slot(src_slot)
        return True, f"Added {moved}x {dst_item.name} to stack."

    if amount == src_item.quantity and src_inv is dst_inv:
        if src_inv.move_or_swap(src_slot, dst_slot):
            return True, f"Swapped {src_item.name}."
        return False, "Could not swap items."

    return False, "Choose an empty or matching slot."
