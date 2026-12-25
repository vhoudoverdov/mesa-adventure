"""Tiered Profession Tools (Fishing Rods, Pickaxes, Herbalism Sickles) for Tiers 1–4.

Progressive gathering tools unlock higher-tier ore veins, rarer fish species, and
rarer wild herbs for the player while leaving emergent virtual explorers unaffected.
"""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import FishingRodItem, HerbalismSickleItem, ItemRarity, PickaxeItem
from core.diagnostics import note_swallowed

TOOL_TIER_LABELS: dict[int, str] = {
    1: "Tier 1 (Starter)",
    2: "Tier 2 (Tempered)",
    3: "Tier 3 (Silvered)",
    4: "Tier 4 (Masterwork)",
}

TOOL_TIER_NAMES: dict[str, dict[int, str]] = {
    "pickaxe": {
        1: "Pickaxe",
        2: "Tempered Steel Pickaxe",
        3: "Silvered Delver's Pickaxe",
        4: "Sunstone Masterwork Pickaxe",
    },
    "fishing_rod": {
        1: "Fishing Rod",
        2: "Ashwood Fly Rod",
        3: "Silverline Angler's Rod",
        4: "Starweave Deep-Water Rod",
    },
    "sickle": {
        1: "Herbalist's Sickle",
        2: "Bronze Pruning Sickle",
        3: "Silver-Moon Sickle",
        4: "Sunstone Botanist's Sickle",
    },
}


@dataclass(frozen=True)
class ToolSpec:
    id: str
    name: str
    tool_kind: str                   # "pickaxe" | "fishing_rod" | "sickle"
    tool_tier: int                   # 1..4
    rarity: ItemRarity
    value_copper: int
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    vendor_sold: bool = True


class _CatalogToolMixin:
    _spec: ToolSpec

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def tool_tier(self) -> int:
        return self._spec.tool_tier

    @property
    def rarity(self) -> ItemRarity:
        return self._spec.rarity

    @property
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def icon_key(self) -> str:
        return self._spec.tool_kind

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        prof_lbl = {"pickaxe": "Mining", "fishing_rod": "Fishing", "sickle": "Herbalism"}.get(
            self._spec.tool_kind, "Gathering"
        )
        unlock_lbl = {
            "pickaxe": {
                1: "Copper Veins",
                2: "Copper, Quartz & Silver",
                3: "Up to Gold & Amethyst",
                4: "All Deposits (incl. Sunstone)",
            },
            "fishing_rod": {
                1: "Common Fish",
                2: "Common & Uncommon Fish",
                3: "Up to Rare Fish",
                4: "All Fish (incl. Mythic)",
            },
            "sickle": {
                1: "Common Herbs",
                2: "Common & Uncommon Herbs",
                3: "Up to Rare Herbs",
                4: "All Herbs (incl. Mythic)",
            },
        }[self._spec.tool_kind][self._spec.tool_tier]
        return {
            "Profession": prof_lbl,
            "Tool Tier": TOOL_TIER_LABELS.get(self._spec.tool_tier, f"Tier {self._spec.tool_tier}"),
            "Gathers": unlock_lbl,
        }


class CatalogPickaxeItem(_CatalogToolMixin, PickaxeItem):
    def __init__(self, spec: ToolSpec) -> None:
        self._spec = spec
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.vendor_sold = spec.vendor_sold


class CatalogFishingRodItem(_CatalogToolMixin, FishingRodItem):
    def __init__(self, spec: ToolSpec) -> None:
        self._spec = spec
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.vendor_sold = spec.vendor_sold


class CatalogSickleItem(_CatalogToolMixin, HerbalismSickleItem):
    def __init__(self, spec: ToolSpec) -> None:
        self._spec = spec
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.vendor_sold = spec.vendor_sold


TOOL_SPECS: tuple[ToolSpec, ...] = (
    # --- Tiered Pickaxes (Tier 1 'pickaxe' lives in catalog.py) ---
    ToolSpec(
        "tempered_steel_pickaxe", "Tempered Steel Pickaxe", "pickaxe", 2, ItemRarity.COMMON, 55,
        "Heavy tempered-steel mining pick strong enough to fracture Quartz clusters and Silver seams.",
        (178, 188, 202), (124, 88, 54),
    ),
    ToolSpec(
        "silvered_miner_pickaxe", "Silvered Delver's Pickaxe", "pickaxe", 3, ItemRarity.MAGIC, 165,
        "Runed silver-edged pickaxe forged for deep Gold lodes and crystalline Amethyst geodes.",
        (216, 228, 246), (176, 118, 232),
    ),
    ToolSpec(
        "sunstone_war_pickaxe", "Sunstone Masterwork Pickaxe", "pickaxe", 4, ItemRarity.RENOWNED, 420,
        "Masterwork sunstone-inlaid pickaxe capable of cleaving Ancient Sunstone veins cleanly.",
        (252, 188, 68), (118, 76, 48),
    ),
    # --- Tiered Fishing Rods (Tier 1 'fishing_rod' lives in catalog.py) ---
    ToolSpec(
        "ashwood_fly_rod", "Ashwood Fly Rod", "fishing_rod", 2, ItemRarity.COMMON, 52,
        "Supple two-piece ashwood rod with waxed silk line for landing Uncommon river and reef fish.",
        (166, 124, 78), (218, 212, 188),
    ),
    ToolSpec(
        "silverline_angler_rod", "Silverline Angler's Rod", "fishing_rod", 3, ItemRarity.MAGIC, 155,
        "Balanced yew-and-silver angling rod fitted with a braided wire leader for Rare trophies.",
        (146, 98, 62), (214, 228, 248),
    ),
    ToolSpec(
        "starweave_deep_rod", "Starweave Deep-Water Rod", "fishing_rod", 4, ItemRarity.RENOWNED, 395,
        "Luminous deep-water rod strung with star-silk cord strong enough to haul in Mythic leviathans.",
        (78, 112, 164), (246, 206, 86),
    ),
    # --- Tiered Herbalism Sickles (Tier 1..4) ---
    ToolSpec(
        "herbalist_sickle", "Herbalist's Sickle", "sickle", 1, ItemRarity.COMMON, 20,
        "Curved iron crescent blade for cleanly harvesting common meadow and canyon herbs.",
        (168, 174, 184), (134, 96, 58),
    ),
    ToolSpec(
        "bronze_pruning_sickle", "Bronze Pruning Sickle", "sickle", 2, ItemRarity.COMMON, 50,
        "Fine-edged bronze botanical sickle that preserves delicate Uncommon stems and roots.",
        (208, 146, 78), (112, 82, 48),
    ),
    ToolSpec(
        "silver_moon_sickle", "Silver-Moon Sickle", "sickle", 3, ItemRarity.MAGIC, 150,
        "Silver-bladed crescent sickle that harvests Rare nocturnal and bog flora without bruising their essence.",
        (222, 234, 248), (126, 178, 134),
    ),
    ToolSpec(
        "sunstone_botanist_sickle", "Sunstone Botanist's Sickle", "sickle", 4, ItemRarity.RENOWNED, 385,
        "Masterwork sunstone-rimmed sickle capable of cutting Mythic blooms at peak alchemical potency.",
        (248, 198, 76), (82, 142, 92),
    ),
)


def _build_tool(spec: ToolSpec) -> CatalogPickaxeItem | CatalogFishingRodItem | CatalogSickleItem:
    if spec.tool_kind == "pickaxe":
        return CatalogPickaxeItem(spec)
    if spec.tool_kind == "fishing_rod":
        return CatalogFishingRodItem(spec)
    return CatalogSickleItem(spec)


TOOL_CATALOG: dict[str, CatalogPickaxeItem | CatalogFishingRodItem | CatalogSickleItem] = {
    sp.id: _build_tool(sp) for sp in TOOL_SPECS
}


def tool_tier_of_item(inv_item) -> int:
    """Return the gathering tool tier (1..4) of an `InventoryItem`, or 0 if None."""
    if inv_item is None:
        return 0
    try:
        from assets.items import get_item

        cat = get_item(getattr(inv_item, "item_id", ""))
        if cat is not None:
            return max(1, int(getattr(cat, "tool_tier", 1) or 1))
    except Exception:
        note_swallowed()
    return 1


def equipped_tool_tier(inventory, tool_subtype: str) -> int:
    """Return the tier (1..4) of the player's equipped profession tool of `tool_subtype`, or 0 if none equipped."""
    if inventory is None:
        return 0
    eq = inventory.get_equipped("profession", tool_subtype)
    if eq is None:
        return 0
    return tool_tier_of_item(eq)
