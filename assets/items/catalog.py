"""Concrete Item definitions & `ITEM_CATALOG` registry for mesa-adventure."""
from __future__ import annotations

from typing import TYPE_CHECKING

from assets.items.armor_catalog import ARMOR_CATALOG, ARMOR_SPECS, CatalogArmorItem
from assets.items.gem_catalog import GEM_CATALOG, GEM_SPECS, CatalogGemItem
from assets.items.ranged_dagger_catalog import (
    AMMO_CATALOG,
    AMMO_SPECS,
    BOW_CATALOG,
    BOW_SPECS,
    DAGGER_CATALOG,
    DAGGER_SPECS,
    RANGED_DAGGER_CATALOG,
    CatalogAmmoItem,
    CatalogBowItem,
    CatalogDaggerItem,
)
from assets.items.tool_catalog import TOOL_CATALOG, TOOL_SPECS
from assets.items.handfoot_catalog import HANDFOOT_CATALOG
from assets.items.magic_catalog import (
    MAGIC_ARMOR_CATALOG,
    MAGIC_ITEM_CATALOG,
    MAGIC_STAFF_CATALOG,
    MAGIC_SWORD_CATALOG,
    MAGIC_TRINKET_CATALOG,
)
from assets.items.rolls import (
    SpellPoolEntry,
    StatRollSpec,
    compute_rolled_value_copper,
    pick_weighted_spell,
    roll_stat_specs,
)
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
from assets.items.pet_catalog import DROP_ONLY_PET_CATALOG, PET_CATALOG, RARE_PET_CATALOG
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


class RolledDaggerPairItem(DaggerItem):
    """High-tier Renowned or Sacred paired dual-wield rogue daggers with rolled damage, bonus stats, and DEX requirements."""

    def __init__(
        self,
        item_id: str,
        name: str,
        rarity: ItemRarity,
        base_copper: int,
        min_range: tuple[int, int],
        max_range: tuple[int, int],
        cooldown: float,
        req_level: int,
        req_dex: int,
        description: str,
        primary_rgb: tuple[int, int, int],
        accent_rgb: tuple[int, int, int],
        bonus_rolls: tuple[StatRollSpec, ...],
        *,
        vendor_sold: bool = True,
    ) -> None:
        self._id = item_id
        self._name = name
        self._rarity = rarity
        self._base_copper = base_copper
        self._min_range = min_range
        self._max_range = max_range
        self.reach = 2.35
        self.cooldown = cooldown
        self.knockback = 2.8
        self._req_level = req_level
        self._req_dex = req_dex
        self._description = description
        self.primary_rgb = primary_rgb
        self.accent_rgb = accent_rgb
        self._bonus_rolls = bonus_rolls
        self.vendor_sold = vendor_sold

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def rarity(self) -> ItemRarity:
        return self._rarity

    @property
    def value_copper(self) -> int:
        return self._base_copper

    @property
    def icon_key(self) -> str:
        return "twin_daggers"

    @property
    def description(self) -> str:
        return self._description

    @property
    def handedness(self) -> str:
        return "dual_wield"

    @property
    def min_damage(self) -> int:
        return self._min_range[0]

    @property
    def max_damage(self) -> int:
        return self._max_range[1]

    @property
    def requirements(self) -> tuple[int, dict[str, int]]:
        return self._req_level, {"dexterity": self._req_dex}

    @property
    def stats(self) -> dict[str, str]:
        mn_lo, mn_hi = self._min_range
        mx_lo, mx_hi = self._max_range
        out: dict[str, str] = {
            "Hands": "Two-Handed (Dual-Wield)",
            "Damage": f"{mn_lo}..{mn_hi} - {mx_lo}..{mx_hi} Piercing",
            "Reach": f"{self.reach:.2f}u Melee",
            "Attack Speed": f"Very Fast ({self.cooldown:.2f}s)",
            "Style": "Paired Finesse Daggers",
        }
        for sp in self._bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng=None) -> InventoryItem:
        import random as _rnd

        r = rng or _rnd
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        mn_lo, mn_hi = self._min_range
        mx_lo, mx_hi = self._max_range
        r_min = r.randint(mn_lo, max(mn_lo, mn_hi))
        r_max = max(r_min + 1, r.randint(mx_lo, max(mx_lo, mx_hi)))
        q_min = 1.0 if mn_hi <= mn_lo else (r_min - mn_lo) / float(mn_hi - mn_lo)
        q_max = 1.0 if mx_hi <= mx_lo else (r_max - mx_lo) / float(mx_hi - mx_lo)
        dmg_q = 0.5 * (q_min + q_max)
        inv_item.rolled_min_damage = r_min
        inv_item.rolled_max_damage = r_max
        inv_item.stats["Damage"] = f"{r_min}-{r_max} Piercing"
        for sp in self._bonus_rolls:
            inv_item.stats.pop(sp.label, None)
        rolled_b, bonus_q, extra_c = roll_stat_specs(self._bonus_rolls, rng=r)
        inv_item.stats.update(rolled_b)
        avg_q = 0.5 * (dmg_q + bonus_q) if self._bonus_rolls else dmg_q
        dmg_extra = ((r_min - mn_lo) + (r_max - mx_lo)) * 12
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._base_copper,
            self._rarity,
            avg_q,
            extra_copper=extra_c + dmg_extra,
        )
        return inv_item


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
            "Compact one-handed walnut-stock crossbow fitted with tempered steel prod limbs and a brass trigger lever."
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


class RolledCrossbowItem(CrossbowItem):
    """High-tier Renowned or Sacred one-handed arbalest/crossbow with rolled damage, bonus stats, and DEX requirements."""

    def __init__(
        self,
        item_id: str,
        name: str,
        rarity: ItemRarity,
        base_copper: int,
        min_range: tuple[int, int],
        max_range: tuple[int, int],
        cooldown: float,
        req_level: int,
        req_dex: int,
        description: str,
        primary_rgb: tuple[int, int, int],
        accent_rgb: tuple[int, int, int],
        bonus_rolls: tuple[StatRollSpec, ...],
        *,
        vendor_sold: bool = True,
    ) -> None:
        self._id = item_id
        self._name = name
        self._rarity = rarity
        self._base_copper = base_copper
        self._min_range = min_range
        self._max_range = max_range
        self._cooldown = cooldown
        self._req_level = req_level
        self._req_dex = req_dex
        self._description = description
        self.primary_rgb = primary_rgb
        self.accent_rgb = accent_rgb
        self._bonus_rolls = bonus_rolls
        self.vendor_sold = vendor_sold

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def weapon_id(self) -> str:
        return self._id

    @property
    def handedness(self) -> str:
        return "one_handed"

    @property
    def rarity(self) -> ItemRarity:
        return self._rarity

    @property
    def value_copper(self) -> int:
        return self._base_copper

    @property
    def icon_key(self) -> str:
        return "crossbow"

    @property
    def min_damage(self) -> int:
        return self._min_range[0]

    @property
    def max_damage(self) -> int:
        return self._max_range[1]

    @property
    def reach(self) -> float:
        return 14.5

    @property
    def cooldown(self) -> float:
        return self._cooldown

    @property
    def knockback(self) -> float:
        return 2.8

    @property
    def projectile_speed(self) -> float:
        return 19.0

    @property
    def requirements(self) -> tuple[int, dict[str, int]]:
        return self._req_level, {"dexterity": self._req_dex}

    @property
    def description(self) -> str:
        return self._description

    @property
    def stats(self) -> dict[str, str]:
        mn_lo, mn_hi = self._min_range
        mx_lo, mx_hi = self._max_range
        out: dict[str, str] = {
            "Hands": "One-Handed",
            "Damage": f"{mn_lo}..{mn_hi} - {mx_lo}..{mx_hi} Physical",
            "Range": f"{self.reach:.1f}u Ranged",
            "Ammo": "Bolts (1 / shot)",
            "Attack Speed": f"Fast ({self._cooldown:.2f}s)",
        }
        for sp in self._bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng=None) -> InventoryItem:
        import random as _rnd

        r = rng or _rnd
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        mn_lo, mn_hi = self._min_range
        mx_lo, mx_hi = self._max_range
        r_min = r.randint(mn_lo, max(mn_lo, mn_hi))
        r_max = max(r_min + 1, r.randint(mx_lo, max(mx_lo, mx_hi)))
        q_min = 1.0 if mn_hi <= mn_lo else (r_min - mn_lo) / float(mn_hi - mn_lo)
        q_max = 1.0 if mx_hi <= mx_lo else (r_max - mx_lo) / float(mx_hi - mx_lo)
        dmg_q = 0.5 * (q_min + q_max)
        inv_item.rolled_min_damage = r_min
        inv_item.rolled_max_damage = r_max
        inv_item.stats["Damage"] = f"{r_min}-{r_max} Physical"
        for sp in self._bonus_rolls:
            inv_item.stats.pop(sp.label, None)
        rolled_b, bonus_q, extra_c = roll_stat_specs(self._bonus_rolls, rng=r)
        inv_item.stats.update(rolled_b)
        avg_q = 0.5 * (dmg_q + bonus_q) if self._bonus_rolls else dmg_q
        dmg_extra = ((r_min - mn_lo) + (r_max - mx_lo)) * 12
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._base_copper,
            self._rarity,
            avg_q,
            extra_copper=extra_c + dmg_extra,
        )
        return inv_item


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
            "Iron-tipped ashwood quarrels fletched with stiff leather vanes, balanced for a hand crossbow."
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
            "Forked ashwood slingshot strung with stretchy bands and a stitched leather pouch. "
            "Light, nimble, and forgiving of weary hands, it is the trusted fallback of wandering mages."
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
            "Smooth round pellets of kiln-fired clay, sized snugly for a stitched slingshot pouch."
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
        SpellPoolEntry("apprentice_envenom", 1.5, 4),
        SpellPoolEntry("apprentice_dispel", 1.5, 4),
        SpellPoolEntry("apprentice_ember_bolt", 1.0, 6),
        SpellPoolEntry("apprentice_ice_shard", 1.0, 6),
        SpellPoolEntry("apprentice_stone_shard", 1.0, 6),
        SpellPoolEntry("apprentice_shadow_bolt", 1.0, 6),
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
            "A carved walnut stave crowned with a sapphire focus crystal, humming with bound apprentice sorcery "
            "and sturdy enough to swing as a walking staff once its spark fades."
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
    "whispersteel_twin_dirks": RolledDaggerPairItem(
        "whispersteel_twin_dirks",
        "Whispersteel Twin Dirks",
        ItemRarity.RENOWNED,
        640,
        (8, 10),
        (15, 19),
        0.33,
        38,
        38,
        "Matched pair of pale whisper-steel rogue dirks balanced for rapid twin lunges in tight crypt corridors.",
        (196, 214, 238),
        (228, 188, 84),
        (StatRollSpec("Dexterity", 2, 5, "+{v} Dexterity", 14), StatRollSpec("Swiftness", 2, 3, "+{v}%", 24)),
        vendor_sold=True,
    ),
    "eclipse_fang_daggers": RolledDaggerPairItem(
        "eclipse_fang_daggers",
        "Eclipse-Fang Twin Daggers",
        ItemRarity.SACRED,
        1180,
        (14, 17),
        (24, 30),
        0.31,
        70,
        58,
        "Paired starless-iron daggers edged in crimson sun-gold that strike faster than the eye can follow.",
        (56, 48, 76),
        (244, 184, 72),
        (
            StatRollSpec("Dexterity", 4, 8, "+{v} Dexterity", 14),
            StatRollSpec("Swiftness", 3, 5, "+{v}%", 24),
            StatRollSpec("Max HP", 10, 18, "+{v}", 12),
        ),
        vendor_sold=False,
    ),
    "crossbow": ExplorerCrossbowItem(),
    "gilded_windlass_crossbow": RolledCrossbowItem(
        "gilded_windlass_crossbow",
        "Gilded Windlass Crossbow",
        ItemRarity.RENOWNED,
        620,
        (9, 12),
        (17, 22),
        0.55,
        36,
        36,
        "Masterwork ironwood hand-arbalest with gilded steel prod limbs and a crisp windlass catch.",
        (92, 58, 38),
        (242, 198, 78),
        (StatRollSpec("Dexterity", 2, 5, "+{v} Dexterity", 14), StatRollSpec("Swiftness", 2, 3, "+{v}%", 24)),
        vendor_sold=True,
    ),
    "catacomb_siege_arbalest": RolledCrossbowItem(
        "catacomb_siege_arbalest",
        "Catacomb Siege Arbalest",
        ItemRarity.SACRED,
        1160,
        (16, 20),
        (28, 35),
        0.52,
        68,
        56,
        "Sacred darksteel hand-arbalest strung with braided silver sinew, driving quarrels clean through undead plate.",
        (48, 46, 66),
        (248, 202, 82),
        (
            StatRollSpec("Dexterity", 5, 8, "+{v} Dexterity", 14),
            StatRollSpec("Swiftness", 3, 5, "+{v}%", 24),
            StatRollSpec("Max HP", 10, 18, "+{v}", 12),
        ),
        vendor_sold=False,
    ),
    "bolts": CrossbowBoltsItem(),
    "slingshot": HedgerowSlingshotItem(),
    "pellets": SlingshotPelletsItem(),
    "simple_wooden_staff": SimpleWoodenStaffItem(),
    "cantors_apprentice_stave": CantorsApprenticeStaveItem(),
    "pickaxe": ExplorerPickaxeItem(),
    "fishing_rod": ExplorerFishingRodItem(),
    "fragment_of_a_dead_star": FragmentOfDeadStarItem(),
    **ARMOR_CATALOG,
    **SHIELD_CATALOG,
    **MACE_CATALOG,
    **SWORD_CATALOG,
    **TRINKET_CATALOG,
    **PET_CATALOG,
    **MAGIC_ITEM_CATALOG,
    **HANDFOOT_CATALOG,
    **RANGED_DAGGER_CATALOG,
    **TOOL_CATALOG,
    **GEM_CATALOG,
}


_ALL_ITEMS_CACHE: dict[str, Item] | None = None


def all_items_catalog() -> dict[str, Item]:
    """Unified lazy-built lookup across `ITEM_CATALOG`, cooking, alchemy, and forgecraft items."""
    global _ALL_ITEMS_CACHE
    if _ALL_ITEMS_CACHE is None:
        from assets.items.alchemy_items import alchemy_item_catalog
        from assets.items.card_items import monster_card_item_catalog
        from assets.items.cooking_items import cooking_item_catalog
        from assets.items.forgecraft_items import forgecraft_item_catalog
        from assets.items.hide_items import hide_item_catalog
        from assets.items.quest_items import quest_item_catalog
        from assets.items.spell_pages import spell_page_catalog
        from assets.items.wood_items import wood_item_catalog

        _ALL_ITEMS_CACHE = {
            **cooking_item_catalog(),
            **alchemy_item_catalog(),
            **forgecraft_item_catalog(),
            **hide_item_catalog(),
            **wood_item_catalog(),
            **spell_page_catalog(),
            **monster_card_item_catalog(),
            **quest_item_catalog(),
            **DROP_ONLY_PET_CATALOG,
            **RARE_PET_CATALOG,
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
