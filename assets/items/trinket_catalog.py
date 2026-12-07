"""20 foundational Common-rarity Trinket items (10 Necklaces + 10 Charms) inspired by historical amulets & incantations."""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import ItemRarity, TrinketItem


@dataclass(frozen=True)
class TrinketSpec:
    """Compact specification for a foundational Trinket (Necklace or Charm)."""

    id: str
    name: str
    subtype: str                   # "necklace" | "charm"
    visual_shape: str
    value_copper: int
    trait: str
    origin_lore: str
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]


class CatalogTrinketItem(TrinketItem):
    """Concrete Common-rarity `TrinketItem` backed by a `TrinketSpec`."""

    def __init__(self, spec: TrinketSpec) -> None:
        self._spec = spec
        self.subtype = spec.subtype
        self.trinket_slot = spec.subtype
        self.visual_shape = spec.visual_shape
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def icon_key(self) -> str:
        return f"trinket_{self._spec.subtype}"

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        slot_lbl = "Necklace (Amulet)" if self._spec.subtype == "necklace" else "Charm (Pocket)"
        return {
            "Slot": slot_lbl,
            "Trait": self._spec.trait,
            "Tradition": self._spec.origin_lore,
        }


TRINKET_SPECS: tuple[TrinketSpec, ...] = (
    # =========================================================================
    # 1. NECKLACES / AMULETS (10) — Item > Trinket > Necklace
    # =========================================================================
    TrinketSpec(
        "corded_hag_stone", "Corded Hag Stone", "necklace", "hag_stone",
        16, "Ward Against Misstep", "River Folk",
        "Smooth river stone pierced naturally by running water and strung on braided hemp to turn away bad luck.",
        (138, 144, 152), (176, 152, 114),
    ),
    TrinketSpec(
        "cobalt_nazar_pendant", "Cobalt Nazar Pendant", "necklace", "nazar",
        24, "Deflects Ill Gaze", "Apotropaic Glass",
        "Concentric cobalt-blue and white glass eye bead hung on a silvered cord to deflect envious stares.",
        (36, 92, 198), (242, 246, 255),
    ),
    TrinketSpec(
        "carved_cornicello", "Carved Cornicello", "necklace", "cornicello",
        32, "Wards Misfortune", "Coastal Folklore",
        "Slender red-coral horn pendant suspended from a brass bail, traditionally worn by travelers against ill fortune.",
        (206, 48, 52), (224, 184, 76),
    ),
    TrinketSpec(
        "bronze_bulla_locket", "Bronze Bulla Locket", "necklace", "bulla",
        42, "Hollow Relic Case", "Classical Amulet",
        "Rounded hinged bronze locket filled with a pinch of dried sage and rock salt for safe passage.",
        (188, 138, 66), (126, 86, 42),
    ),
    TrinketSpec(
        "faience_scarab_amulet", "Faience Scarab Amulet", "necklace", "scarab",
        54, "Dawn Resilience", "Sun-Tomb Relic",
        "Turquoise glazed beetle pendant symbolizing renewal and endurance across arid canyons and tombs.",
        (46, 176, 168), (226, 188, 78),
    ),
    TrinketSpec(
        "amber_hearth_beads", "Amber Hearth Beads", "necklace", "beads",
        68, "Steady Nerve", "Northern Trade",
        "Strung honey-gold resin beads that hold warmth against the chest on chilly Alpine and Taiga roads.",
        (228, 156, 42), (138, 72, 32),
    ),
    TrinketSpec(
        "silver_phylactery_tube", "Silver Phylactery Tube", "necklace", "phylactery",
        84, "Sealed Prayer Scroll", "Sanctuary Craft",
        "Small horizontal silver cylinder capped at both ends, sealing a tiny rolled blessing parchment inside.",
        (198, 208, 224), (224, 182, 72),
    ),
    TrinketSpec(
        "abraxas_carnelian_pendant", "Abraxas Carnelian Pendant", "necklace", "gem_pendant",
        102, "Inscribed Lore Gem", "Antiquarian Gem",
        "Rust-red carnelian cabochon engraved with archaic script and clasped in a hammered brass bezel.",
        (178, 52, 42), (222, 180, 74),
    ),
    TrinketSpec(
        "sator_square_medallion", "Sator Square Medallion", "necklace", "medallion",
        122, "Palindrome Ward", "Written Formula",
        "Heavy cast-bronze disc stamped with the five-word Sator palindrome grid prized by medieval wayfarers.",
        (196, 154, 68), (74, 52, 34),
    ),
    TrinketSpec(
        "solomon_seal_pendant", "Seal of Solomon Pendant", "necklace", "star_seal",
        148, "Geometric Talisman", "Esoteric Tradition",
        "Finely wrought gilded medallion bearing interlaced geometric stars, treasured by scholars and explorers alike.",
        (236, 194, 72), (62, 108, 188),
    ),

    # =========================================================================
    # 2. CHARMS (10) — Item > Trinket > Charm
    # =========================================================================
    TrinketSpec(
        "pressed_clover_charm", "Pressed Clover Charm", "charm", "clover",
        12, "Trailside Fortune", "Meadow Folklore",
        "Four-leaf clover preserved between thin sheets of beeswax inside a stitched leather pocket slip.",
        (68, 168, 76), (168, 128, 72),
    ),
    TrinketSpec(
        "lucky_rabbits_foot", "Lucky Rabbit's Foot", "charm", "rabbits_foot",
        20, "Nimble Step", "Woodland Folk",
        "Soft furred folk charm capped with a tiny tarnished-brass ferrule and looped onto a belt thong.",
        (216, 206, 188), (194, 154, 68),
    ),
    TrinketSpec(
        "pocket_iron_horseshoe", "Pocket Iron Horseshoe", "charm", "horseshoe",
        28, "Cold-Iron Ward", "Smithy Custom",
        "Miniature hand-forged iron horseshoe carried upright in a pouch to keep luck from spilling out.",
        (146, 156, 172), (96, 104, 118),
    ),
    TrinketSpec(
        "knotted_wind_cord", "Knotted Wind-Cord", "charm", "knot_cord",
        38, "Three-Knot Blessing", "Mariner's Lore",
        "Salt-stiffened hemp cord tied with three traditional coastal knots carried for fair weather.",
        (192, 168, 124), (58, 124, 178),
    ),
    TrinketSpec(
        "wolfssegen_birch_charm", "Wolfssegen Birch Charm", "charm", "wood_tally",
        48, "Beast-Warding Verse", "Forest Incantation",
        "Notched birch-bark pocket tally carved with a traditional woodland traveler's protective rhyme.",
        (212, 194, 162), (104, 72, 44),
    ),
    TrinketSpec(
        "herbal_mojo_sachet", "Herbal Mojo Sachet", "charm", "sachet",
        60, "Aromatic Focus", "Cunning-Folk Pouch",
        "Crimson flannel drawstring pouch filled with dried lavender, rosemary, and cloves.",
        (178, 42, 54), (224, 184, 78),
    ),
    TrinketSpec(
        "pocket_lodestone", "Pocket Lodestone", "charm", "lodestone",
        74, "Magnetic Pull", "Natural Curio",
        "Naturally magnetized ironstone pebble bound in bright copper wire, said to draw coin and luck alike.",
        (78, 84, 96), (212, 124, 62),
    ),
    TrinketSpec(
        "abracadabra_parchment", "Abracadabra Parchment", "charm", "scroll_charm",
        90, "Tapering Incantation", "Written Charm",
        "Folded vellum triangle inscribed with the classic diminishing incantation formula against fevers.",
        (236, 224, 192), (156, 44, 48),
    ),
    TrinketSpec(
        "rolled_lead_incantation", "Rolled Lead Incantation", "charm", "lead_roll",
        110, "Spiral Binding Text", "Antiquity Scroll",
        "Thin hammered lead strip etched with tight spiral verses and rolled into a compact pocket cylinder.",
        (134, 144, 158), (214, 176, 74),
    ),
    TrinketSpec(
        "pocket_incantation_shard", "Pocket Incantation Shard", "charm", "bowl_shard",
        135, "Threshold Safeguard", "Sanctuary Vessel",
        "Glazed terracotta disc bearing concentric ink lettering modeled after ancient protective incantation bowls.",
        (188, 108, 66), (48, 72, 134),
    ),
)


TRINKET_CATALOG: dict[str, CatalogTrinketItem] = {spec.id: CatalogTrinketItem(spec) for spec in TRINKET_SPECS}
