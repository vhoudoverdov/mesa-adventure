"""Cosmetic Familiar charms: click-to-summon pets that purely follow the player.

A *pet* is **not** a `Monster`, companion or mercenary: it has no HP, cannot be targeted or hit, never receives
buffs/spells/auras, never joins combat and is never saved in `WorldData`. The only persisted state is the active
pet id and the set of discovered pets on `PlayerProfile`. The item itself is a `trinket` with subtype `"pet"`;
`core.inventory.equip_slot_key` returns `None` for it, so it never occupies a charm slot. Double-click (or
right-click) it in the pack to summon it; only one pet may follow you at a time.

**Drop-only familiars** (`PetSpec.drop_only`, the Azure Whelp) can only be had as a very rare monster drop
(`core.pets.roll_familiar_drop`) or from an Auction House listing. They are deliberately kept out of `ITEM_CATALOG`
(like other lazy items), so no vendor shelf, chest or ledger roll can ever produce one; `get_item` still resolves them.

**Rare vendor familiars** (`PetSpec.vendor_odds > 0`: Snowbell Chick, Inkfeather Owlet, Comet Wyrdling) are also kept
out of `ITEM_CATALOG`. They only appear when a familiar-dealing vendor's weekly roll hits (1 in `vendor_odds`; see
`VendorProfile.familiar_pool` in `assets/npcs/vendors.py`), taking the place of one rotating shelf line.

Movement/behaviour data lives on `PetSpec` (`core/pets.py` reads it); the 3D rigs live in `assets/pets/visuals.py`.
"""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import ItemRarity, TrinketItem

PET_SUBTYPE: str = "pet"


@dataclass(frozen=True)
class PetSpec:
    """Compact specification for one cosmetic familiar (item + movement profile)."""

    pet_id: str
    item_id: str
    name: str
    locomotion: str                 # "ground" (always on terrain) | "hover" (floats at/below shoulder height)
    value_copper: int
    trait: str
    origin_lore: str
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    visual_shape: str
    follow_dist: float = 1.7        # how far behind the player it likes to trail
    side_offset: float = 0.7        # lateral offset (positive = player's right) so it stays out of the way
    walk_speed: float = 4.2         # cruising speed (units/s); it sprints up to ~2x to catch up
    hover_base: float = 0.0         # hover only: centre height above ground
    hover_amp: float = 0.0          # hover only: bob amplitude
    rarity: ItemRarity = ItemRarity.COMMON
    drop_only: bool = False         # never sold by merchants: rare monster drop or Auction House only
    vendor_odds: int = 0            # >0: a familiar vendor has it in roughly 1 stock week in this many

    @property
    def nickname(self) -> str:
        """The creature's own name ("Summons a Snowbell Chick" -> "Snowbell Chick")."""
        return self.trait.split(" ", 2)[2]


PET_SPECS: tuple[PetSpec, ...] = (
    PetSpec(
        "truffle_piglet", "truffle_piglet_figurine", "Truffle Piglet Figurine", "ground",
        60, "Summons a Truffle Piglet", "Greenwood Farmstead",
        "Boxwood piglet figurine, painted pink with inked black spots. Double-click it and a real, snuffling "
        "Truffle Piglet trots out to follow you around.",
        (244, 168, 184), (28, 24, 30), "pet_piglet",
        follow_dist=1.6, side_offset=-0.75, walk_speed=4.0,
    ),
    PetSpec(
        "pocket_dragonling", "pocket_dragonling_scale", "Pocket Dragonling Scale", "hover",
        220, "Summons a Pocket Dragonling", "Ember-Hoard Lore",
        "Palm-sized scarlet scale warm to the touch. Double-click it and a tiny red dragonling flutters out, "
        "bobbing along at your shoulder.",
        (206, 40, 46), (246, 176, 72), "pet_dragon",
        follow_dist=1.3, side_offset=0.85, walk_speed=4.6, hover_base=1.02, hover_amp=0.09,
    ),
    PetSpec(
        "azure_whelp", "azure_whelp_scale", "Azure Whelp Scale", "hover",
        25_000, "Summons an Azure Whelp", "Frost-Silver Legend",
        "Deep blue scale rimmed in silver, cool as a winter morning. Double-click it and a tiny blue whelp with "
        "silver horns flutters out to drift at your shoulder. Few collectors have ever held one.",
        (44, 104, 214), (206, 216, 232), "pet_whelp",
        follow_dist=1.3, side_offset=0.85, walk_speed=4.6, hover_base=1.02, hover_amp=0.09,
        rarity=ItemRarity.SACRED, drop_only=True,
    ),
    PetSpec(
        "snowbell_chick", "snowbell_charm", "Snowbell Charm", "ground",
        90, "Summons a Snowbell Chick", "Alpine Hearth Custom",
        "Little brass bell on a scarlet ribbon. Double-click it and a fluffy grey penguin chick in a red scarf "
        "waddles out after the sound.",
        (150, 160, 176), (214, 48, 56), "pet_chick",
        follow_dist=1.5, side_offset=-0.75, walk_speed=4.0, vendor_odds=8,
    ),
    PetSpec(
        "inkfeather_owlet", "inkfeather_quill", "Inkfeather Quill", "hover",
        650, "Summons an Inkfeather Owlet", "Crownwatch Library",
        "Midnight-blue quill that never needs dipping. Double-click it and an ink-dark owlet with wide amber eyes "
        "drifts out to read over your shoulder.",
        (48, 56, 112), (232, 218, 182), "pet_owlet",
        follow_dist=1.3, side_offset=0.85, walk_speed=4.6, hover_base=1.02, hover_amp=0.06, vendor_odds=10,
    ),
    PetSpec(
        "comet_wyrdling", "wyrdstone_sliver", "Wyrdstone Sliver", "hover",
        25_000, "Summons a Comet Wyrdling", "Cinderstead Comet-Fall",
        "Green sliver from the comet crater, humming faintly. Double-click it and a one-eyed shard of living "
        "wyrdstone rises, three small rocks circling it.",
        (64, 196, 112), (196, 255, 140), "pet_wyrdling",
        follow_dist=1.3, side_offset=0.85, walk_speed=4.6, hover_base=1.00, hover_amp=0.12, vendor_odds=25,
        rarity=ItemRarity.SACRED,
    ),
)

PET_SPEC_BY_ID: dict[str, PetSpec] = {sp.pet_id: sp for sp in PET_SPECS}
PET_SPEC_BY_ITEM_ID: dict[str, PetSpec] = {sp.item_id: sp for sp in PET_SPECS}


def pet_spec_for_item_id(item_id: str | None) -> PetSpec | None:
    """The `PetSpec` summoned by inventory item `item_id`, or None when the item is not a pet charm."""
    return PET_SPEC_BY_ITEM_ID.get(str(item_id or ""))


class PetCharmItem(TrinketItem):
    """Trinket that summons a cosmetic follower (never equipped, never rolled, never socketed)."""

    cosmetic = True

    def __init__(self, spec: PetSpec) -> None:
        self._spec = spec
        self.subtype = PET_SUBTYPE
        self.trinket_slot = PET_SUBTYPE
        self.visual_shape = spec.visual_shape
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb

    @property
    def pet_id(self) -> str:
        return self._spec.pet_id

    @property
    def id(self) -> str:
        return self._spec.item_id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def rarity(self) -> ItemRarity:
        return self._spec.rarity

    @property
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def icon_key(self) -> str:
        return f"trinket_{self._spec.visual_shape}"

    @property
    def description(self) -> str:
        return self._spec.description

    def to_inventory_item(self, quantity: int = 1, rng=None):
        if self.rarity == ItemRarity.COMMON:
            return super().to_inventory_item(quantity=quantity, rng=rng)
        # A rare familiar's rarity is prestige only: skip the Magic+ affix and socket rolls.
        from core.inventory import InventoryItem

        return InventoryItem(
            item_id=self.id, name=self.name, category=self.category, subtype=self.subtype, rarity=self.rarity.id,
            value_copper=self.value_copper, icon_key=self.icon_key, description=self.description,
            quantity=1, stackable=False, stats=dict(self.stats),
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Slot": "Pet (Click to Summon)",
            "Trait": self._spec.trait,
            "Tradition": self._spec.origin_lore,
            "Use": "Double-click or right-click to call or dismiss. Purely cosmetic.",
        }


PET_CATALOG: dict[str, PetCharmItem] = {
    sp.item_id: PetCharmItem(sp) for sp in PET_SPECS if not sp.drop_only and not sp.vendor_odds
}
RARE_PET_CATALOG: dict[str, PetCharmItem] = {sp.item_id: PetCharmItem(sp) for sp in PET_SPECS if sp.vendor_odds}
DROP_ONLY_PET_CATALOG: dict[str, PetCharmItem] = {sp.item_id: PetCharmItem(sp) for sp in PET_SPECS if sp.drop_only}
