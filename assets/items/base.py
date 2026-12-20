"""Engine-agnostic Item taxonomy and ItemRarity hierarchy (`Common < Magic < Renowned < Sacred`).

Thin taxonomy:
    Item
      ├── WeaponItem       (SwordItem, AxeItem, StaffItem, MaceItem, ...)
      ├── ArmorItem        (RobeItem, ...)
      ├── TrinketItem      (NecklaceItem, ...)
      └── ProfessionItem   (FishingRodItem, PickaxeItem, ...)

Every concrete item can be placed in an inventory slot (`to_inventory_item()`),
dropped from chests or monsters, or sold by vendors.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import TYPE_CHECKING

from core.icon_variants import with_icon_pinned_variant, with_icon_variant

if TYPE_CHECKING:
    from core.inventory import InventoryItem


class ItemRarity(Enum):
    """Canonical item rarity hierarchy: Common < Magic < Renowned < Sacred."""

    COMMON = ("common", "Common", 1, (226, 232, 240))
    MAGIC = ("magic", "Magic", 2, (96, 178, 255))
    RENOWNED = ("renowned", "Renowned", 3, (186, 112, 255))
    SACRED = ("sacred", "Sacred", 4, (255, 204, 72))

    @property
    def id(self) -> str:
        return self.value[0]

    @property
    def label(self) -> str:
        return self.value[1]

    @property
    def tier(self) -> int:
        return self.value[2]

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return self.value[3]

    def __lt__(self, other: object) -> bool:
        if isinstance(other, ItemRarity):
            return self.tier < other.tier
        return NotImplemented

    def __le__(self, other: object) -> bool:
        if isinstance(other, ItemRarity):
            return self.tier <= other.tier
        return NotImplemented

    def __gt__(self, other: object) -> bool:
        if isinstance(other, ItemRarity):
            return self.tier > other.tier
        return NotImplemented

    def __ge__(self, other: object) -> bool:
        if isinstance(other, ItemRarity):
            return self.tier >= other.tier
        return NotImplemented


ITEM_RARITIES: tuple[ItemRarity, ...] = (
    ItemRarity.COMMON,
    ItemRarity.MAGIC,
    ItemRarity.RENOWNED,
    ItemRarity.SACRED,
)

_RARITY_BY_ID: dict[str, ItemRarity] = {r.id: r for r in ITEM_RARITIES}


def parse_item_rarity(raw: str | ItemRarity | None) -> ItemRarity:
    """Resolve a rarity id string or enum into an `ItemRarity` (defaults to `COMMON`)."""
    if isinstance(raw, ItemRarity):
        return raw
    if not raw:
        return ItemRarity.COMMON
    return _RARITY_BY_ID.get(str(raw).lower().strip(), ItemRarity.COMMON)


class Item(ABC):
    """Abstract base class for every inventory-slottable, droppable, or purchasable item."""

    category: str = "misc"
    subtype: str = "item"

    @property
    @abstractmethod
    def id(self) -> str:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        """Base trade/appraisal value in copper coins."""
        return 0

    @property
    def icon_key(self) -> str:
        return "generic"

    @property
    def description(self) -> str:
        return ""

    @property
    def stackable(self) -> bool:
        return False

    @property
    def stats(self) -> dict[str, str]:
        return {}

    @property
    def set_id(self) -> str:
        """Optional Item Set identifier (e.g. `'forestman'`)."""
        return ""

    @property
    def subtype_label(self) -> str:
        return self.subtype.replace("_", " ").title()

    @property
    def category_label(self) -> str:
        return self.taxonomy_category.replace("_", " ").title()

    @property
    def taxonomy_category(self) -> str:
        """Category used for taxonomy/Wiki filtering (defaults to the runtime `category`)."""
        return self.category

    @property
    def taxonomy_path(self) -> str:
        return f"Item > {self.category_label} > {self.subtype_label}"

    def to_inventory_item(self, quantity: int = 1, rng=None) -> InventoryItem:
        """Create an `InventoryItem` slot instance representing this `Item` (rolling tattooed affixes for Magic+)."""
        from assets.items.rolls import apply_tattooed_affixes
        from core.economy import common_item_value
        from core.inventory import InventoryItem

        # COMMON items are appraised here; MAGIC+ keep the raw base until `compute_rolled_value_copper` rolls them.
        raw_value = int(self.value_copper)
        if self.rarity == ItemRarity.COMMON and raw_value > 0:
            raw_value = common_item_value(raw_value, stackable=self.stackable)

        inv_item = InventoryItem(
            item_id=self.id,
            name=self.name,
            category=self.category,
            subtype=self.subtype,
            rarity=self.rarity.id,
            value_copper=raw_value,
            icon_key=(
                with_icon_pinned_variant(self.icon_key, self.icon_variant, getattr(self, "icon_tint", None))
                if getattr(self, "icon_variant", None) is not None
                else with_icon_variant(self.icon_key, self.id)
            ),
            description=self.description,
            quantity=max(1, int(quantity)) if self.stackable else 1,
            stackable=self.stackable,
            set_id=self.set_id,
            stats=dict(self.stats),
        )
        if self.rarity >= ItemRarity.MAGIC:
            apply_tattooed_affixes(inv_item, self.rarity, rng=rng)
        else:
            from assets.items.rolls import maybe_roll_sockets

            maybe_roll_sockets(inv_item, self.rarity, rng=rng)
        return inv_item


# ---------------------------------------------------------------------------
# Category Base Classes (1 level below `Item`)
# ---------------------------------------------------------------------------


class WeaponItem(Item, ABC):
    """Item > Weapon — equippable combat weapons (Swords, Axes, Staffs, Maces, etc.)."""

    category: str = "weapon"
    subtype: str = "weapon"

    @property
    def weapon_id(self) -> str:
        """Optional link to `assets.weapons.WEAPON_CATALOG`."""
        return ""

    @property
    def handedness(self) -> str:
        """Return `'one_handed'`, `'two_handed'`, or `'dual_wield'` (two-handed & dual-wield weapons occupy both hands)."""
        return "one_handed"

    @property
    def is_dual_wield(self) -> bool:
        """True if this weapon is a paired set (one weapon held in each hand, e.g. Twin Daggers)."""
        return self.handedness == "dual_wield"

    @property
    def is_two_handed(self) -> bool:
        return self.handedness in ("two_handed", "dual_wield")


class DaggerItem(WeaponItem, ABC):
    """Item > Weapon > Dagger."""

    subtype: str = "dagger"


class SwordItem(WeaponItem, ABC):
    """Item > Weapon > Sword."""

    subtype: str = "sword"


class AxeItem(WeaponItem, ABC):
    """Item > Weapon > Axe."""

    subtype: str = "axe"


class StaffItem(WeaponItem, ABC):
    """Item > Weapon > Staff — one-handed physical or enchanted staves.

    A staff may be purely physical (`spell_id=None`, `passive_spell_id=None`, `max_charges=0`)
    or imbued with a passive spell buff and/or an active spell from `SPELL_CATALOG` with
    between 6 and 24 charges. When active charges are spent, the staff swings physically
    until its charges slowly refresh over time or are recharged at the Grand Merchant Faire.
    """

    subtype: str = "staff"

    @property
    def spell_id(self) -> str | None:
        """Optional active spell id from `assets.magic.SPELL_CATALOG` cast on swing."""
        return None

    @property
    def passive_spell_id(self) -> str | None:
        """Optional passive buff spell id from `assets.magic.SPELL_CATALOG` active while equipped."""
        return None

    @property
    def max_charges(self) -> int:
        """Maximum spell charges (6-24 for active magic staves, 0 for non-magic staves)."""
        return 0

    @property
    def charge_regen_seconds(self) -> float:
        """Seconds required to passively refresh 1 charge over time."""
        return 45.0

    @property
    def has_magic(self) -> bool:
        return bool(self.spell_id or self.passive_spell_id)

    def to_inventory_item(self, quantity: int = 1, rng=None) -> InventoryItem:
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        max_c = max(0, int(self.max_charges))
        if max_c > 0:
            inv_item.max_charges = max_c
            inv_item.charges = max_c
            inv_item.sync_charge_stat()
        if self.spell_id:
            inv_item.spell_id = str(self.spell_id)
        return inv_item


class MaceItem(WeaponItem, ABC):
    """Item > Weapon > Mace."""

    subtype: str = "mace"


class RangedWeaponItem(WeaponItem, ABC):
    """Item > Weapon > Ranged — one- or two-handed physical ranged weapons consuming matching inventory ammo.

    Unlike magic staves (which cast `SPELL_CATALOG` spells from regenerating item charges and fall
    back to physical melee swings when spent), ranged weapons require 1+ matching `AmmoItem`
    (`ammo_type`: `'bolts'`, `'arrows'`, `'pellets'`, etc.) in the wielder's inventory per shot
    and do nothing when out of ammo.
    """

    subtype: str = "ranged"

    @property
    @abstractmethod
    def ammo_type(self) -> str:
        """Required ammo family key (`'bolts'`, `'arrows'`, `'pellets'`, ...)."""
        ...

    @property
    def min_damage(self) -> int:
        return 4

    @property
    def max_damage(self) -> int:
        return 8

    @property
    def reach(self) -> float:
        return 13.5

    @property
    def cooldown(self) -> float:
        return 0.58

    @property
    def knockback(self) -> float:
        return 2.4

    @property
    def projectile_speed(self) -> float:
        return 17.0


class CrossbowItem(RangedWeaponItem, ABC):
    """Item > Weapon > Crossbow — one- or two-handed crossbow firing `'bolts'`."""

    subtype: str = "crossbow"

    @property
    def ammo_type(self) -> str:
        return "bolts"


class BowItem(RangedWeaponItem, ABC):
    """Item > Weapon > Bow — ranged bow firing `'arrows'` (defaults to two-handed)."""

    subtype: str = "bow"

    @property
    def handedness(self) -> str:
        return "two_handed"

    @property
    def ammo_type(self) -> str:
        return "arrows"


class SlingshotItem(RangedWeaponItem, ABC):
    """Item > Weapon > Slingshot — light ranged sling/slingshot firing `'pellets'`."""

    subtype: str = "slingshot"

    @property
    def ammo_type(self) -> str:
        return "pellets"


class AmmoItem(Item, ABC):
    """Item > Ammo — stackable expendable ammunition (`bolts`, `arrows`, `pellets`, etc.).

    Carried in the player's or mercenary's inventory (never equipped directly) and consumed
    1 per shot when firing a matching `RangedWeaponItem`. Designed with `bonus_damage` and
    `damage_type` hooks so enchanted or elemental ammunition can extend physical ammo later.
    """

    category: str = "ammo"
    subtype: str = "ammo"

    @property
    def stackable(self) -> bool:
        return True

    @property
    @abstractmethod
    def ammo_type(self) -> str:
        """Logical ammo family (`'bolts'`, `'arrows'`, `'pellets'`, ...) matched by `RangedWeaponItem`."""
        ...

    @property
    def bonus_damage(self) -> int:
        """Flat bonus damage added to each shot (0 for standard physical ammunition)."""
        return 0

    @property
    def damage_type(self) -> str:
        """Damage type imparted by this ammunition (`'physical'` by default; extensible to magic/elemental)."""
        return "physical"

    @property
    def ammo_tier(self) -> int:
        """Progression tier of this ammunition (1 = basic, 2 = steel/barbed, 3 = silvered/elemental, 4 = masterwork/sunstone)."""
        return 1

    @property
    def undead_bonus_damage(self) -> int:
        """Extra flat damage applied against Undead targets (e.g. Silvered ammo)."""
        return 0

    @property
    def armor_pierce(self) -> int:
        """Flat armor/mitigation penetration or bonus damage against armored foes."""
        return 0

    @property
    def status_effect(self) -> str:
        """Optional status affliction id (`'poison'`, `'slow'`, `'frailty'`, ...) triggered on hit."""
        return ""

    @property
    def status_chance(self) -> float:
        """Probability (0..1) of applying `status_effect` on hit."""
        return 0.0

    @property
    def projectile_rgb(self) -> tuple[int, int, int]:
        """RGB tint for the fired projectile visual."""
        return (232, 212, 168)

    @property
    def vendor_bundle_size(self) -> int:
        """Number of rounds sold per merchant bundle purchase (50 by default)."""
        return 50

    def to_inventory_item(self, quantity: int = 1, rng=None) -> InventoryItem:
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        inv_item.ammo_type = self.ammo_type
        return inv_item


class ArmorItem(Item, ABC):
    """Item > Armor — protective wearable gear (Caster, Leather, and Fighter head/chest/leg pieces)."""

    category: str = "armor"
    subtype: str = "armor"
    armor_slot: str = "chest"      # "head" | "chest" | "legs" | "hands" | "feet"
    armor_class: str = "caster"    # "caster" | "leather" | "fighter"
    icon_variant: int | None = None  # pin a specific 2D icon variant (0..19); None = hash of the item id
    visual_shape: str = "robe"
    primary_rgb: tuple[int, int, int] = (72, 92, 148)
    accent_rgb: tuple[int, int, int] = (212, 174, 76)

    @property
    def defense(self) -> int:
        return 0


class RobeItem(ArmorItem, ABC):
    """Item > Armor > Robe (Caster chest vestments)."""

    subtype: str = "robe"
    armor_slot: str = "chest"
    armor_class: str = "caster"


class HelmItem(ArmorItem, ABC):
    """Item > Armor > Helm (Caster headwear, Leather caps/coifs, Fighter helms)."""

    subtype: str = "helm"
    armor_slot: str = "head"


class ChestArmorItem(ArmorItem, ABC):
    """Item > Armor > Chest Armor (Leather tunics/gambesons and Fighter hauberks/cuirasses)."""

    subtype: str = "chest_armor"
    armor_slot: str = "chest"


class LegArmorItem(ArmorItem, ABC):
    """Item > Armor > Leg Armor (Leather breeches/chausses and Fighter greaves/leg harness)."""

    subtype: str = "leg_armor"
    armor_slot: str = "legs"


class HandArmorItem(ArmorItem, ABC):
    """Item > Armor > Hand Armor (cloth mitts, leather gloves, Fighter gauntlets)."""

    subtype: str = "hand_armor"
    armor_slot: str = "hands"


class FootArmorItem(ArmorItem, ABC):
    """Item > Armor > Foot Armor (slippers, leather boots, Fighter sabatons)."""

    subtype: str = "foot_armor"
    armor_slot: str = "feet"


class ShieldItem(Item, ABC):
    """Item > Armor > Shield — one-handed defensive off-hand armor incompatible with two-handed weapons.

    Shields are armor, not weapons: `taxonomy_category` is `"armor"` (used by `taxonomy_path` and the Wiki
    `category` filter) while the runtime `category` stays `"shield"` so inventory/equip/sheath logic is unchanged.
    """

    category: str = "shield"
    subtype: str = "shield"

    @property
    def taxonomy_category(self) -> str:
        return "armor"
    visual_shape: str = "heater"
    emblem: str = "boss"
    primary_rgb: tuple[int, int, int] = (128, 84, 48)
    accent_rgb: tuple[int, int, int] = (166, 176, 192)
    emblem_rgb: tuple[int, int, int] = (224, 184, 72)

    @property
    def handedness(self) -> str:
        return "one_handed"

    @property
    def is_two_handed(self) -> bool:
        return False

    @property
    def defense(self) -> int:
        return 1

    @property
    def block_reduction(self) -> int:
        return 1

    @property
    def vendor_sold(self) -> bool:
        return False


class TrinketItem(Item, ABC):
    """Item > Trinket — wearable amulets, necklaces, and pocket charms."""

    category: str = "trinket"
    subtype: str = "trinket"
    trinket_slot: str = "necklace"  # "necklace" | "charm"
    visual_shape: str = "medallion"
    primary_rgb: tuple[int, int, int] = (224, 184, 72)
    accent_rgb: tuple[int, int, int] = (64, 132, 214)


class NecklaceItem(TrinketItem, ABC):
    """Item > Trinket > Necklace."""

    subtype: str = "necklace"
    trinket_slot: str = "necklace"


class CharmItem(TrinketItem, ABC):
    """Item > Trinket > Charm."""

    subtype: str = "charm"
    trinket_slot: str = "charm"


class ProfessionItem(Item, ABC):
    """Item > Profession — gathering & crafting tools (Fishing Rods, Pickaxes, Herbalism Sickles)."""

    category: str = "profession"
    subtype: str = "tool"
    profession: str = ""

    @property
    def tool_tier(self) -> int:
        """Gathering tool tier (1 = Starter/Iron, 2 = Tempered/Bronze, 3 = Silvered/Runed, 4 = Sunstone/Masterwork)."""
        return 1


class FishingRodItem(ProfessionItem, ABC):
    """Item > Profession > Fishing Rod."""

    subtype: str = "fishing_rod"
    profession: str = "Fishing"


class PickaxeItem(ProfessionItem, ABC):
    """Item > Profession > Pickaxe."""

    subtype: str = "pickaxe"
    profession: str = "Mining"


class HerbalismSickleItem(ProfessionItem, ABC):
    """Item > Profession > Herbalism Sickle."""

    subtype: str = "sickle"
    profession: str = "Herbalism"


class GemItem(Item, ABC):
    """Item > Gem — socketable cut gemstone imparting a modest, latent enhancement to socketed gear."""

    category: str = "gem"
    subtype: str = "gem"
    gem_rgb: tuple[int, int, int] = (224, 72, 72)

    @property
    def stackable(self) -> bool:
        return True

    @property
    def gem_bonuses(self) -> dict[str, int | float | str]:
        """Latent bonuses granted when socketed into eligible gear."""
        return {}


class ConsumableItem(Item, ABC):
    """Item > Consumable — stackable (up to 99) single-use items consumed from inventory (never equipped)."""

    category: str = "consumable"
    subtype: str = "consumable"
    liquid_rgb: tuple[int, int, int] = (204, 34, 38)
    stopper_rgb: tuple[int, int, int] = (206, 166, 74)

    @property
    def stackable(self) -> bool:
        return True

    @property
    def heal_hp(self) -> int:
        return 0


class PotionItem(ConsumableItem, ABC):
    """Item > Consumable > Potion — glass-vial elixirs, salves, and healing draughts."""

    subtype: str = "potion"
