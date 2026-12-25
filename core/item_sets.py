"""Engine-agnostic Item Set system & Set Bonus definitions.

Items declaring a `set_id` (e.g. `'forestman'`) count toward their set whenever
equipped. Reaching threshold piece counts (2, 3, 4, 5+) unlocks cumulative bonuses
folded directly into `CharacterStats` and displayed in item tooltips.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SetBonusTier:
    """Single threshold bonus unlocked when `pieces` or more items of a set are equipped."""

    pieces: int
    label: str
    strength: int = 0
    dexterity: int = 0
    magic: int = 0
    vitality: int = 0
    max_hp: int = 0
    armor: int = 0
    resist_all: int = 0
    move_speed_pct: float = 0.0
    attack_speed_pct: float = 0.0
    regen_pct: float = 0.0
    coin_find_pct: float = 0.0


@dataclass(frozen=True)
class ItemSetSpec:
    """Named equipment set with member item IDs and progressive piece bonuses."""

    id: str
    name: str
    item_ids: tuple[str, ...]
    bonuses: tuple[SetBonusTier, ...]
    lore: str = ""


ITEM_SET_CATALOG: dict[str, ItemSetSpec] = {
    "forestman": ItemSetSpec(
        id="forestman",
        name="Forestman's Greenwood Attire",
        item_ids=(
            "forestmans_shield",
            "forestmans_longbow",
            "forestmans_hood",
            "forestmans_jerkin",
            "forestmans_breeches",
            "forestmans_boots",
        ),
        bonuses=(
            SetBonusTier(
                pieces=2,
                label="+10% Coin Find, +2 Dexterity",
                dexterity=2,
                coin_find_pct=0.10,
            ),
            SetBonusTier(
                pieces=3,
                label="+17% Coin Find, +1% Stride, +3% Swiftness",
                move_speed_pct=0.01,
                attack_speed_pct=0.03,
                coin_find_pct=0.17,
            ),
            SetBonusTier(
                pieces=4,
                label="+23% Coin Find, +3 Dexterity, +3 Vitality, +6 Max HP",
                dexterity=3,
                vitality=3,
                max_hp=6,
                coin_find_pct=0.23,
            ),
            SetBonusTier(
                pieces=5,
                label="+33% Coin Find, +2 All Resistances, +10% Regen",
                resist_all=2,
                regen_pct=0.10,
                coin_find_pct=0.33,
            ),
        ),
        lore="Worn by the nimble Greenwood Forestmen, known equally for keen arrows and uncanny luck finding lost coin.",
    ),
    "vermilion_knight": ItemSetSpec(
        id="vermilion_knight",
        name="Vermilion Knight Regalia",
        item_ids=(
            "vermilion_knight_helm",
            "vermilion_knight_cuirass",
            "vermilion_knight_greaves",
            "vermilion_knight_gauntlets",
            "vermilion_knight_sabatons",
        ),
        bonuses=(
            SetBonusTier(
                pieces=2,
                label="+2 Strength, +4 Armor",
                strength=2,
                armor=4,
            ),
            SetBonusTier(
                pieces=3,
                label="+3 Vitality, +10 Max HP, +4% Swiftness",
                vitality=3,
                max_hp=10,
                attack_speed_pct=0.04,
            ),
            SetBonusTier(
                pieces=4,
                label="+3 Strength, +6 Armor, +2 All Resistances",
                strength=3,
                armor=6,
                resist_all=2,
            ),
            SetBonusTier(
                pieces=5,
                label="+4 Strength, +4 Vitality, +16 Max HP, +12% Regen",
                strength=4,
                vitality=4,
                max_hp=16,
                regen_pct=0.12,
            ),
        ),
        lore="Crimson-enameled plate trimmed in blackened steel, forged for the winged vanguard knights of the Vermilion Order.",
    ),
}

ITEM_ID_TO_SET_ID: dict[str, str] = {
    item_id: spec.id
    for spec in ITEM_SET_CATALOG.values()
    for item_id in spec.item_ids
}


def set_id_for_item(item) -> str:
    """Resolve the canonical `set_id` for an `InventoryItem` or catalog `Item`."""
    if item is None:
        return ""
    explicit = str(getattr(item, "set_id", "") or "").strip().lower()
    if explicit in ITEM_SET_CATALOG:
        return explicit
    iid = str(getattr(item, "item_id", "") or getattr(item, "id", "") or "").strip().lower()
    return ITEM_ID_TO_SET_ID.get(iid, "")


def equipped_set_counts(inventory) -> dict[str, int]:
    """Count distinct equipped item IDs belonging to each Item Set."""
    if inventory is None:
        return {}
    seen_per_set: dict[str, set[str]] = {}
    for bag in getattr(inventory, "bags", ()):
        for item in getattr(bag, "slots", ()):
            if item is None or not getattr(item, "equipped", False):
                continue
            sid = set_id_for_item(item)
            if not sid:
                continue
            iid = str(getattr(item, "item_id", "") or "")
            seen_per_set.setdefault(sid, set()).add(iid)
    return {sid: len(ids) for sid, ids in seen_per_set.items() if ids}


def active_set_bonuses(inventory) -> list[tuple[ItemSetSpec, int, list[SetBonusTier]]]:
    """Return `[(set_spec, equipped_count, unlocked_tiers), ...]` for every set with 1+ equipped pieces."""
    counts = equipped_set_counts(inventory)
    out: list[tuple[ItemSetSpec, int, list[SetBonusTier]]] = []
    for sid, count in sorted(counts.items()):
        spec = ITEM_SET_CATALOG.get(sid)
        if spec is None:
            continue
        unlocked = [b for b in spec.bonuses if count >= b.pieces]
        out.append((spec, count, unlocked))
    return out
