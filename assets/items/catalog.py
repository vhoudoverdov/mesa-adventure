"""Concrete Item definitions & `ITEM_CATALOG` registry for mesa-adventure."""
from __future__ import annotations

from typing import TYPE_CHECKING

from assets.items.armor_catalog import ARMOR_CATALOG, ARMOR_SPECS, CatalogArmorItem
from assets.items.handfoot_catalog import HANDFOOT_CATALOG
from assets.items.magic_catalog import (
    MAGIC_ARMOR_CATALOG,
    MAGIC_ITEM_CATALOG,
    MAGIC_STAFF_CATALOG,
    MAGIC_SWORD_CATALOG,
    MAGIC_TRINKET_CATALOG,
)
from assets.items.rolls import SpellPoolEntry, compute_rolled_value_copper, pick_weighted_spell
from assets.items.mace_catalog import (
    MACE_CATALOG,
    MAGIC_MACE_CATALOG,
    VENDOR_MACE_IDS,
    CatalogMaceItem,
    MaceSpec,
)
from assets.items.shield_catalog import (
    MAGIC_SHIELD_CATALOG,
    SHIELD_CATALOG,
    SHIELD_SPECS,
    VENDOR_SHIELD_IDS,
    CatalogShieldItem,
)
from assets.items.sword_catalog import SWORD_CATALOG, VENDOR_SWORD_IDS, CatalogSwordItem
from assets.items.trinket_catalog import TRINKET_CATALOG, TRINKET_SPECS, CatalogTrinketItem
from assets.items.base import (
    AmmoItem,
    CharmItem,
    CrossbowItem,
    DaggerItem,
    FishingRodItem,
    Item,
    ItemRarity,
    PickaxeItem,
    PotionItem,
    SlingshotItem,
    StaffItem,
    SwordItem,
)

if TYPE_CHECKING:
    from core.inventory import InventoryItem


class ShortSwordItem(SwordItem):
    """Item > Weapon > Sword (Common): the explorer's trusty starting Short Sword."""

    @property
    def id(self) -> str:
        return "short_sword"

    @property
    def name(self) -> str:
        return "Short Sword"

    @property
    def weapon_id(self) -> str:
        return "short_sword"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 25

    @property
    def icon_key(self) -> str:
        return "short_sword"

    @property
    def description(self) -> str:
        return "Trusty steel blade for fending off canyon foes."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "1-5 Physical",
            "Reach": "2.4u Melee",
            "Attack Speed": "Fast (0.42s)",
        }


class EstocItem(SwordItem):
    """Item > Weapon > Sword (Common): stiff, narrow armor-piercing thrusting sword."""

    @property
    def id(self) -> str:
        return "estoc"

    @property
    def name(self) -> str:
        return "Estoc"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 40

    @property
    def icon_key(self) -> str:
        return "estoc"

    @property
    def description(self) -> str:
        return "Long, rigid, edgeless thrusting blade forged to slip between links of mail and gaps in plate."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "3-6 Piercing",
            "Reach": "2.9u Melee",
            "Attack Speed": "Medium (0.95s)",
            "Style": "Thrusting",
        }


class FalchionItem(SwordItem):
    """Item > Weapon > Sword (Common): single-edged medieval chopping blade with a broad flared tip."""

    @property
    def id(self) -> str:
        return "falchion"

    @property
    def name(self) -> str:
        return "Falchion"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 45

    @property
    def icon_key(self) -> str:
        return "falchion"

    @property
    def description(self) -> str:
        return "Heavy single-edged chopping sword whose wide, cleaver-like tip delivers ferocious hacking blows."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "3-7 Slashing",
            "Reach": "2.5u Melee",
            "Attack Speed": "Medium (0.48s)",
            "Style": "Chopping",
        }


class TulwarItem(SwordItem):
    """Item > Weapon > Sword (Common): curved sabre with a distinctive disc pommel and knuckle-bow."""

    @property
    def id(self) -> str:
        return "tulwar"

    @property
    def name(self) -> str:
        return "Tulwar"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 52

    @property
    def icon_key(self) -> str:
        return "tulwar"

    @property
    def description(self) -> str:
        return "Curved sabre fitted with a signature disc hilt and knuckle-bow that locks the wrist into crisp draw-cuts."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "4-7 Slashing",
            "Reach": "2.6u Melee",
            "Attack Speed": "Fast (0.46s)",
            "Style": "Curved Sabre",
        }


class ShamshirItem(SwordItem):
    """Item > Weapon > Sword (Common): deeply curved crescent scimitar with a pistol-grip pommel."""

    @property
    def id(self) -> str:
        return "shamshir"

    @property
    def name(self) -> str:
        return "Shamshir"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 60

    @property
    def icon_key(self) -> str:
        return "shamshir"

    @property
    def description(self) -> str:
        return "Radically curved scimitar with a slender sweeping blade and bent pistol-grip pommel built for fluid slashes."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "4-8 Slashing",
            "Reach": "2.65u Melee",
            "Attack Speed": "Fast (0.46s)",
            "Style": "Deep Curve",
        }


class LongswordItem(SwordItem):
    """Item > Weapon > Sword (Common): balanced cruciform knightly blade."""

    @property
    def id(self) -> str:
        return "longsword"

    @property
    def name(self) -> str:
        return "Longsword"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 75

    @property
    def icon_key(self) -> str:
        return "longsword"

    @property
    def description(self) -> str:
        return "Versatile cruciform hand-and-a-half sword with a long straight double-edged blade for both cuts and thrusts."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "5-9 Physical",
            "Reach": "2.9u Melee",
            "Attack Speed": "Medium (0.54s)",
            "Style": "Cruciform",
        }


class ClaymoreItem(SwordItem):
    """Item > Weapon > Sword (Common): broad-hilted greatsword with sloping quatrefoil quillons."""

    @property
    def id(self) -> str:
        return "claymore"

    @property
    def name(self) -> str:
        return "Claymore"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 95

    @property
    def icon_key(self) -> str:
        return "claymore"

    @property
    def description(self) -> str:
        return "Towering broad-hilted greatsword distinguished by its forward-sloping quillons and quatrefoil tips."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "6-11 Physical",
            "Reach": "3.15u Melee",
            "Attack Speed": "Heavy (0.62s)",
            "Style": "Broadblade",
        }


class ZweihanderItem(SwordItem):
    """Item > Weapon > Sword (Common): colossal two-handed greatsword with parrying hooks (Parierhaken)."""

    @property
    def id(self) -> str:
        return "zweihander"

    @property
    def name(self) -> str:
        return "Zweihander"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 125

    @property
    def icon_key(self) -> str:
        return "zweihander"

    @property
    def description(self) -> str:
        return "Colossal two-handed greatsword with a leather-wrapped ricasso and jutting parrying hooks (Parierhaken) for cleaving polearms."

    @property
    def handedness(self) -> str:
        return "two_handed"

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "Two-Handed (No Shield)",
            "Damage": "8-14 Physical",
            "Reach": "3.45u Melee",
            "Attack Speed": "Very Heavy (0.72s)",
            "Style": "Colossal Greatsword",
        }


class TundraGothicAxeItem(SwordItem):
    """Item > Weapon > Two-Handed Axe (Common): oversized double-bitted northern gothic battle-axe."""

    @property
    def id(self) -> str:
        return "tundra_gothic_axe"

    @property
    def name(self) -> str:
        return "Tundra Gothic Axe"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 135

    @property
    def icon_key(self) -> str:
        return "tundra_gothic_axe"

    @property
    def description(self) -> str:
        return "Oversized northern two-handed double-bitted gothic battle-axe with flared etched crescent blades, brass collars, and a leather-bound haft."

    @property
    def handedness(self) -> str:
        return "two_handed"

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "Two-Handed (No Shield)",
            "Damage": "8-13 Physical",
            "Reach": "3.25u Melee",
            "Attack Speed": "Very Heavy (0.70s)",
            "Style": "Gothic Battle-Axe",
        }


class TwinDaggersItem(DaggerItem):
    """Item > Weapon > Dagger (Common): paired shadow-steel rogue daggers wielded one in each hand."""

    @property
    def id(self) -> str:
        return "twin_daggers"

    @property
    def name(self) -> str:
        return "Twin Daggers"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 55

    @property
    def icon_key(self) -> str:
        return "twin_daggers"

    @property
    def description(self) -> str:
        return "Matched pair of shadow-steel rogue daggers wielded one in each hand, trading off-hand defense for swift twin slashes."

    @property
    def handedness(self) -> str:
        return "dual_wield"

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "Two-Handed (Dual-Wield)",
            "Damage": "3-6 Piercing",
            "Reach": "2.25u Melee",
            "Attack Speed": "Very Fast (0.34s)",
            "Style": "Paired Daggers",
        }


class ExplorerCrossbowItem(CrossbowItem):
    """Item > Weapon > Crossbow (Common): compact one-handed steel-prodded crossbow firing Bolts."""

    @property
    def id(self) -> str:
        return "crossbow"

    @property
    def name(self) -> str:
        return "Crossbow"

    @property
    def weapon_id(self) -> str:
        return "crossbow"

    @property
    def handedness(self) -> str:
        return "one_handed"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 65

    @property
    def icon_key(self) -> str:
        return "crossbow"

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

    @property
    def description(self) -> str:
        return (
            "Compact one-handed walnut-stock crossbow fitted with tempered steel prod limbs and a brass trigger lever. "
            "Expends 1 Bolt from the wielder's inventory per shot and cannot fire when out of Bolts."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "4-8 Physical",
            "Range": "13.5u Ranged",
            "Ammo": "Bolts (1 / shot)",
            "Attack Speed": "Medium (0.58s)",
        }


class CrossbowBoltsItem(AmmoItem):
    """Item > Ammo > Bolts (Common): iron-tipped crossbow bolts sold in bundles of 50."""

    subtype: str = "bolts"

    @property
    def id(self) -> str:
        return "bolts"

    @property
    def name(self) -> str:
        return "Bolts"

    @property
    def ammo_type(self) -> str:
        return "bolts"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 1

    @property
    def vendor_bundle_size(self) -> int:
        return 50

    @property
    def icon_key(self) -> str:
        return "bolts"

    @property
    def description(self) -> str:
        return (
            "Iron-tipped ashwood quarrels fletched with stiff leather vanes. "
            "Sold in bundles of 50 and expended from the wielder's inventory when firing a Crossbow."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Ammo Type": "Bolts (Crossbow)",
            "Damage": "Physical",
            "Bundle": "50 Bolts",
            "Max Stack": "99",
        }


class HedgerowSlingshotItem(SlingshotItem):
    """Item > Weapon > Slingshot (Common): forked-ash slingshot with a leather pouch firing Pellets (a caster's fallback)."""

    @property
    def id(self) -> str:
        return "slingshot"

    @property
    def name(self) -> str:
        return "Slingshot"

    @property
    def weapon_id(self) -> str:
        return "slingshot"

    @property
    def handedness(self) -> str:
        return "one_handed"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 28

    @property
    def icon_key(self) -> str:
        return "slingshot"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 4

    @property
    def reach(self) -> float:
        return 11.0

    @property
    def cooldown(self) -> float:
        return 0.52

    @property
    def knockback(self) -> float:
        return 1.4

    @property
    def projectile_speed(self) -> float:
        return 14.5

    @property
    def description(self) -> str:
        return (
            "Forked ashwood slingshot strung with stretchy bands and a stitched leather pouch. Light, easy to draw and "
            "forgiving of weak hands, it is the fallback of mages who have run dry. Expends 1 Pellet per shot."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "2-4 Physical",
            "Range": "11.0u Ranged",
            "Ammo": "Pellets (1 / shot)",
            "Attack Speed": "Medium (0.52s)",
        }


class SlingshotPelletsItem(AmmoItem):
    """Item > Ammo > Pellets (Common): round fired-clay slingshot pellets sold in bundles of 50."""

    subtype: str = "pellets"

    @property
    def id(self) -> str:
        return "pellets"

    @property
    def name(self) -> str:
        return "Pellets"

    @property
    def ammo_type(self) -> str:
        return "pellets"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 1

    @property
    def vendor_bundle_size(self) -> int:
        return 50

    @property
    def icon_key(self) -> str:
        return "pellets"

    @property
    def description(self) -> str:
        return (
            "Smooth round pellets of kiln-fired clay, sized for a slingshot pouch. "
            "Sold in bundles of 50 and expended from the wielder's inventory when firing a Slingshot."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Ammo Type": "Pellets (Slingshot)",
            "Damage": "Physical",
            "Bundle": "50 Pellets",
            "Max Stack": "99",
        }


class ExplorerPickaxeItem(PickaxeItem):
    """Item > Profession > Pickaxe (Common): sturdy iron pickaxe for mining veins."""

    @property
    def id(self) -> str:
        return "pickaxe"

    @property
    def name(self) -> str:
        return "Pickaxe"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 20

    @property
    def icon_key(self) -> str:
        return "pickaxe"

    @property
    def description(self) -> str:
        return "Sturdy iron pickaxe for cracking ore and crystal veins."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Profession": "Mining",
            "Use": "[F] Near Ore Vein",
            "Grade": "Iron Standard",
        }


class ExplorerFishingRodItem(FishingRodItem):
    """Item > Profession > Fishing Rod (Common): flexible wooden rod for angling."""

    @property
    def id(self) -> str:
        return "fishing_rod"

    @property
    def name(self) -> str:
        return "Explorer's Fishing Rod"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 15

    @property
    def icon_key(self) -> str:
        return "fishing_rod"

    @property
    def description(self) -> str:
        return "Flexible wooden rod with line and bobber for angling."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Profession": "Fishing",
            "Use": "[F] Near Water",
            "Grade": "Canyon Timber",
        }


class HealingPotionItem(PotionItem):
    """Item > Consumable > Healing Potion (Common): ruby-red glass vial that immediately restores 20 HP."""

    subtype: str = "healing_potion"
    liquid_rgb: tuple[int, int, int] = (204, 34, 38)
    stopper_rgb: tuple[int, int, int] = (206, 166, 74)

    @property
    def id(self) -> str:
        return "healing_potion"

    @property
    def name(self) -> str:
        return "Healing Potion"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 50

    @property
    def heal_hp(self) -> int:
        return 20

    @property
    def potion_cooldown(self) -> tuple[str, float]:
        """(group, seconds) shared with Alchemy restoratives; no sickness, just a short use cooldown."""
        return "heal", 15.0

    @property
    def icon_key(self) -> str:
        return "healing_potion"

    @property
    def description(self) -> str:
        return "Round ruby-red glass vial sealed with a brass stopper. Double-click in your inventory to immediately restore 20 HP."

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Effect": "Restores 20 HP",
            "Use": "Double-click to consume",
            "Max Stack": "99",
        }


class FragmentOfDeadStarItem(CharmItem):
    """Rare cosmic charm dropped upon shattering The Arch-Tesseract in the Astral Realm."""

    visual_shape: str = "dead_star"
    primary_rgb: tuple[int, int, int] = (36, 26, 62)
    accent_rgb: tuple[int, int, int] = (250, 208, 74)

    @property
    def id(self) -> str:
        return "fragment_of_a_dead_star"

    @property
    def name(self) -> str:
        return "Fragment of a Dead Star"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.RENOWNED

    @property
    def value_copper(self) -> int:
        return 350

    @property
    def icon_key(self) -> str:
        return "trinket_charm"

    @property
    def description(self) -> str:
        return (
            "A jagged shard of cold obsidian veined with faint golden starlight, recovered from "
            "The Arch-Tesseract in the deepest chamber of the Astral Realm."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Slot": "Charm",
            "Origin": "The Arch-Tesseract (Astral Realm)",
            "Aura": "Shattered Comet Relic",
        }


class SimpleWoodenStaffItem(StaffItem):
    """Item > Weapon > Staff (Common): sturdy one-handed wooden staff with no magical abilities."""

    @property
    def id(self) -> str:
        return "simple_wooden_staff"

    @property
    def name(self) -> str:
        return "Simple Wooden Staff"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return 22

    @property
    def icon_key(self) -> str:
        return "simple_wooden_staff"

    @property
    def description(self) -> str:
        return (
            "A well-seasoned ashwood walking staff bound with leather and a brass ferrule. "
            "Devoid of arcane enchantment, it strikes reliably as a light one-handed bludgeon."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Damage": "2-5 Bludgeoning",
            "Reach": "2.7u Melee",
            "Attack Speed": "Medium (0.48s)",
            "Magic": "None (Physical)",
        }


class CantorsApprenticeStaveItem(StaffItem):
    """Item > Weapon > Staff (Magic): enchanted apprentice stave rolling 12-18 charges and a weighted spell."""

    SPELL_POOL: tuple[SpellPoolEntry, ...] = (
        SpellPoolEntry("apprentice_magic_bolt", 12.0, 0),
        SpellPoolEntry("apprentice_tidal_bolt", 2.0, 8),
        SpellPoolEntry("adept_magic_bolt", 1.0, 38),
    )
    CHARGES_RANGE: tuple[int, int] = (12, 18)

    @property
    def id(self) -> str:
        return "cantors_apprentice_stave"

    @property
    def name(self) -> str:
        return "Cantor's Apprentice Stave"

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.MAGIC

    @property
    def value_copper(self) -> int:
        return 85

    @property
    def icon_key(self) -> str:
        return "cantors_apprentice_stave"

    @property
    def spell_id(self) -> str | None:
        return "apprentice_magic_bolt"

    @property
    def max_charges(self) -> int:
        return 15

    @property
    def charge_regen_seconds(self) -> float:
        return 45.0

    @property
    def description(self) -> str:
        return (
            "A carved walnut stave crowned with a sapphire focus crystal. Swinging it unleashes "
            "its bound spell (typically Apprentice's Magic Bolt, 12-18 charges); when spent, it swings "
            "as a physical staff while slowly recharging or until restored by Cantor Orin at the Faire."
        )

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Hands": "One-Handed",
            "Spell": "Apprentice's Magic Bolt (+Rare)",
            "Charges": "12-18",
            "Melee Fallback": "2-5 Bludgeoning",
            "Cast Speed": "Medium (0.56s)",
        }

    def to_inventory_item(self, quantity: int = 1, rng=None) -> InventoryItem:
        import random as _rnd
        from assets.magic import SPELL_CATALOG

        r = rng or _rnd
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        picked = pick_weighted_spell(self.SPELL_POOL, rng=r)
        c_lo, c_hi = self.CHARGES_RANGE
        rolled_c = r.randint(c_lo, c_hi)
        chg_q = (rolled_c - c_lo) / float(max(1, c_hi - c_lo))

        inv_item.spell_id = picked.spell_id
        inv_item.max_charges = rolled_c
        inv_item.charges = rolled_c
        sp_obj = SPELL_CATALOG.get(picked.spell_id)
        inv_item.stats["Spell"] = sp_obj.name if sp_obj is not None else picked.spell_id
        inv_item.sync_charge_stat()
        inv_item.roll_quality = chg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self.value_copper,
            self.rarity,
            chg_q,
            extra_copper=(rolled_c - c_lo) * 3 + int(picked.value_bonus_copper),
        )
        return inv_item


ITEM_CATALOG: dict[str, Item] = {
    "short_sword": ShortSwordItem(),
    "estoc": EstocItem(),
    "falchion": FalchionItem(),
    "tulwar": TulwarItem(),
    "shamshir": ShamshirItem(),
    "longsword": LongswordItem(),
    "claymore": ClaymoreItem(),
    "zweihander": ZweihanderItem(),
    "tundra_gothic_axe": TundraGothicAxeItem(),
    "twin_daggers": TwinDaggersItem(),
    "crossbow": ExplorerCrossbowItem(),
    "bolts": CrossbowBoltsItem(),
    "slingshot": HedgerowSlingshotItem(),
    "pellets": SlingshotPelletsItem(),
    "simple_wooden_staff": SimpleWoodenStaffItem(),
    "cantors_apprentice_stave": CantorsApprenticeStaveItem(),
    "pickaxe": ExplorerPickaxeItem(),
    "fishing_rod": ExplorerFishingRodItem(),
    "healing_potion": HealingPotionItem(),
    "fragment_of_a_dead_star": FragmentOfDeadStarItem(),
    **ARMOR_CATALOG,
    **SHIELD_CATALOG,
    **MACE_CATALOG,
    **SWORD_CATALOG,
    **TRINKET_CATALOG,
    **MAGIC_ITEM_CATALOG,
    **HANDFOOT_CATALOG,
}


_ALL_ITEMS_CACHE: dict[str, Item] | None = None


def all_items_catalog() -> dict[str, Item]:
    """Unified lazy-built lookup across `ITEM_CATALOG`, `cooking_item_catalog()`, and `alchemy_item_catalog()`."""
    global _ALL_ITEMS_CACHE
    if _ALL_ITEMS_CACHE is None:
        from assets.items.alchemy_items import alchemy_item_catalog
        from assets.items.cooking_items import cooking_item_catalog

        _ALL_ITEMS_CACHE = {
            **cooking_item_catalog(),
            **alchemy_item_catalog(),
            **ITEM_CATALOG,
        }
    return _ALL_ITEMS_CACHE


def get_item(item_id: str) -> Item | None:
    """Look up an `Item` definition by its canonical `item_id` across all gear, consumables, ingredients, dishes, and potions."""
    found = ITEM_CATALOG.get(item_id)
    if found is not None:
        return found
    return all_items_catalog().get(item_id)


def make_inventory_item(item_id: str, quantity: int = 1, rng=None) -> InventoryItem:
    """Instantiate an `InventoryItem` slot entry from `ITEM_CATALOG` (rolling stats for Magic+ items)."""
    item = get_item(item_id)
    if item is None:
        raise KeyError(item_id)
    return item.to_inventory_item(quantity=quantity, rng=rng)
