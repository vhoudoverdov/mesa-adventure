"""30 Medieval & Ceremonial Mace variations across Common, Magic, and Renowned rarities.

Derived from 17 classic bludgeoning weapon forms:
  Knobbed mace, Flanged mace, Bardoukion, Pernach, Shestopyor, Bulawa,
  Quauholōlli, Shishpar, Sharur, Two-handed mace, Ceremonial mace,
  Parliamentary mace, Ecclesiastical mace, Morning star, Tokotoko,
  War hammer, and Meteor hammer.

Vendor availability & drops:
  - 12 lower-rarity maces (`VENDOR_MACE_IDS`, `vendor_sold=True`: 10 Common + 2 Magic)
    form the Weapons Merchant's rotating rack, from which Garrick stocks only 5 at a time.
  - The remaining 18 higher-rarity maces (`vendor_sold=False`) are rare world drops
    from defeated monsters and dungeon loot chests.
  - Any Magic or Renowned mace that rolls spell charges can ONLY roll clerical spells
    (Heal, Regen, Bless, Haste, Fervor, Elemental Wards, plus the mace-only Holy Bolts and Smite)
    cast with Ctrl + Left-Click on a target.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from assets.items.base import ItemRarity, MaceItem
from assets.items.rolls import StatRollSpec, compute_rolled_value_copper, roll_stat_specs


@dataclass(frozen=True)
class MaceSpec:
    """Data specification for one of the 30 maces (Common, Magic, or Renowned)."""

    id: str
    name: str
    rarity: ItemRarity
    visual_style: str  # "flanged" | "knobbed" | "hammer" | "ceremonial" | "chained"
    base_copper: int
    min_dmg_range: tuple[int, int]
    max_dmg_range: tuple[int, int]
    reach: float
    cooldown: float
    knockback: float
    two_handed: bool
    weight_label: str
    trait: str
    description: str
    primary_rgb: tuple[int, int, int]   # head metal / stone
    accent_rgb: tuple[int, int, int]    # shaft wood / grip / trim
    gem_rgb: tuple[int, int, int]       # finial / collar / magic accent
    vendor_sold: bool = False
    bonus_rolls: tuple[StatRollSpec, ...] = ()
    req_level: int = 0
    req_stats: tuple[tuple[str, int], ...] = ()


class CatalogMaceItem(MaceItem):
    """Concrete 1H or 2H `MaceItem` (Common, Magic, or Renowned) backed by a `MaceSpec`."""

    def __init__(self, spec: MaceSpec) -> None:
        self._spec = spec
        self.visual_style = spec.visual_style
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.gem_rgb = spec.gem_rgb

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def rarity(self) -> ItemRarity:
        return self._spec.rarity

    @property
    def value_copper(self) -> int:
        return self._spec.base_copper

    @property
    def handedness(self) -> str:
        return "two_handed" if self._spec.two_handed else "one_handed"

    @property
    def min_damage(self) -> int:
        return self._spec.min_dmg_range[0]

    @property
    def max_damage(self) -> int:
        return self._spec.max_dmg_range[1]

    @property
    def reach(self) -> float:
        return self._spec.reach

    @property
    def cooldown(self) -> float:
        return self._spec.cooldown

    @property
    def knockback(self) -> float:
        return self._spec.knockback

    @property
    def vendor_sold(self) -> bool:
        return self._spec.vendor_sold

    @property
    def requirements(self) -> tuple[int, dict[str, int]] | None:
        if self._spec.req_level > 0:
            return self._spec.req_level, dict(self._spec.req_stats)
        return None

    @property
    def icon_key(self) -> str:
        return f"mace_{self._spec.visual_style}"

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        mn_lo, mn_hi = self._spec.min_dmg_range
        mx_lo, mx_hi = self._spec.max_dmg_range
        dmg_txt = f"{mn_lo}-{mx_hi} Bludgeoning" if (mn_lo == mn_hi and mx_lo == mx_hi) else f"{mn_lo}-{mn_hi} to {mx_lo}-{mx_hi} Bludgeoning"
        out: dict[str, str] = {
            "Slot": "Main Hand" if not self._spec.two_handed else "Two-Handed",
            "Hands": "Two-Handed" if self._spec.two_handed else "One-Handed",
            "Damage": dmg_txt,
            "Reach": f"{self._spec.reach:.2f}m",
            "Speed": f"{self._spec.cooldown:.2f}s",
            "Weight": self._spec.weight_label,
            "Trait": self._spec.trait,
        }
        for sp in self._spec.bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng: random.Random | None = None):
        r = rng or random
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        mn_lo, mn_hi = self._spec.min_dmg_range
        mx_lo, mx_hi = self._spec.max_dmg_range
        if self._spec.rarity == ItemRarity.COMMON:
            inv_item.rolled_min_damage = mn_lo
            inv_item.rolled_max_damage = mx_hi
            inv_item.stats["Damage"] = f"{mn_lo}-{mx_hi} Bludgeoning"
            return inv_item

        rolled_min = r.randint(mn_lo, max(mn_lo, mn_hi))
        rolled_max = max(rolled_min, r.randint(mx_lo, max(mx_lo, mx_hi)))
        inv_item.rolled_min_damage = rolled_min
        inv_item.rolled_max_damage = rolled_max
        inv_item.stats["Damage"] = f"{rolled_min}-{rolled_max} Bludgeoning"

        dmg_span = max(1, (mn_hi - mn_lo) + (mx_hi - mx_lo))
        dmg_q = ((rolled_min - mn_lo) + (rolled_max - mx_lo)) / float(dmg_span)

        rolled_bonuses, bonus_q, extra_c = roll_stat_specs(self._spec.bonus_rolls, rng=r)
        for k, v in rolled_bonuses.items():
            inv_item.stats[k] = v

        afx_q = float(getattr(inv_item, "roll_quality", 0.5))
        if afx_q < 0.0:
            afx_q = 0.5
        n_terms = 2 + (1 if self._spec.bonus_rolls else 0)
        avg_q = (dmg_q + afx_q + (bonus_q if self._spec.bonus_rolls else 0.0)) / float(n_terms)
        dmg_extra = (rolled_min - mn_lo) * 8 + (rolled_max - mx_lo) * 6
        afx_extra = sum(int(a.get("value", 0)) * 6 for a in (inv_item.affixes or []) if isinstance(a, dict))
        chg_extra = int(getattr(inv_item, "max_charges", 0)) * 5
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._spec.base_copper,
            self._spec.rarity,
            avg_q,
            extra_copper=dmg_extra + extra_c + afx_extra + chg_extra,
        )
        return inv_item


# ===========================================================================
# 30 Mace Specifications (10 Common + 12 Magic + 8 Renowned; 22 1H + 8 2H)
# ===========================================================================

MACE_SPECS: tuple[MaceSpec, ...] = (
    # --- 10 COMMON MACES (all 10 in the lower-rarity vendor pool) ---
    MaceSpec(
        id="knobbed_mace",
        name="Knobbed Mace",
        rarity=ItemRarity.COMMON,
        visual_style="knobbed",
        base_copper=22,
        min_dmg_range=(2, 2),
        max_dmg_range=(6, 6),
        reach=2.45,
        cooldown=0.48,
        knockback=3.8,
        two_handed=False,
        weight_label="Medium",
        trait="Heavy Lugs",
        description=(
            "Stout ash-hafted bludgeon capped with a cast-iron head ringed in blunt striking knobs."
        ),
        primary_rgb=(136, 144, 158),
        accent_rgb=(112, 74, 44),
        gem_rgb=(176, 144, 72),
        vendor_sold=True,
    ),
    MaceSpec(
        id="flanged_mace",
        name="Flanged Mace",
        rarity=ItemRarity.COMMON,
        visual_style="flanged",
        base_copper=34,
        min_dmg_range=(3, 3),
        max_dmg_range=(7, 7),
        reach=2.55,
        cooldown=0.50,
        knockback=4.0,
        two_handed=False,
        weight_label="Medium",
        trait="Armor-Crushing Flanges",
        description=(
            "Temple-forged steel mace with four sharp radial flanges built to dent plate and shatter bone."
        ),
        primary_rgb=(182, 192, 208),
        accent_rgb=(78, 52, 36),
        gem_rgb=(214, 178, 72),
        vendor_sold=True,
    ),
    MaceSpec(
        id="bardoukion",
        name="Bardoukion",
        rarity=ItemRarity.COMMON,
        visual_style="chained",
        base_copper=28,
        min_dmg_range=(3, 3),
        max_dmg_range=(6, 6),
        reach=2.45,
        cooldown=0.46,
        knockback=3.7,
        two_handed=False,
        weight_label="Light",
        trait="Rider's Smite",
        description=(
            "Compact iron-bound sidearm mace favored by outriders for swift downward strikes."
        ),
        primary_rgb=(150, 158, 172),
        accent_rgb=(126, 80, 46),
        gem_rgb=(196, 152, 68),
        vendor_sold=True,
    ),
    MaceSpec(
        id="pernach",
        name="Pernach",
        rarity=ItemRarity.COMMON,
        visual_style="flanged",
        base_copper=38,
        min_dmg_range=(3, 3),
        max_dmg_range=(8, 8),
        reach=2.60,
        cooldown=0.52,
        knockback=4.1,
        two_handed=False,
        weight_label="Medium",
        trait="Multi-Blade Crown",
        description=(
            "Feathered steel war-mace whose six flared fins bite cleanly into heavy shields."
        ),
        primary_rgb=(168, 178, 196),
        accent_rgb=(92, 56, 36),
        gem_rgb=(204, 162, 66),
        vendor_sold=True,
    ),
    MaceSpec(
        id="shestopyor",
        name="Shestopyor",
        rarity=ItemRarity.COMMON,
        visual_style="flanged",
        base_copper=42,
        min_dmg_range=(4, 4),
        max_dmg_range=(8, 8),
        reach=2.60,
        cooldown=0.52,
        knockback=4.2,
        two_handed=False,
        weight_label="Medium",
        trait="Six-Winged Head",
        description=(
            "Six-flanged bronze-collared mace balanced for disciplined overhead blows."
        ),
        primary_rgb=(190, 184, 170),
        accent_rgb=(84, 52, 34),
        gem_rgb=(220, 176, 68),
        vendor_sold=True,
    ),
    MaceSpec(
        id="bulawa",
        name="Bulawa",
        rarity=ItemRarity.COMMON,
        visual_style="knobbed",
        base_copper=36,
        min_dmg_range=(3, 3),
        max_dmg_range=(7, 7),
        reach=2.50,
        cooldown=0.49,
        knockback=3.9,
        two_handed=False,
        weight_label="Medium",
        trait="Marshal's Orb",
        description=(
            "Spherical brass-studded war club carried as both a mark of command and a skull-cracker."
        ),
        primary_rgb=(196, 164, 92),
        accent_rgb=(110, 62, 38),
        gem_rgb=(230, 194, 84),
        vendor_sold=True,
    ),
    MaceSpec(
        id="quauhololli",
        name="Quauholōlli",
        rarity=ItemRarity.COMMON,
        visual_style="knobbed",
        base_copper=26,
        min_dmg_range=(2, 2),
        max_dmg_range=(7, 7),
        reach=2.50,
        cooldown=0.47,
        knockback=3.9,
        two_handed=False,
        weight_label="Light",
        trait="Hardwood Sphere",
        description=(
            "Dense ironwood staff topped with a heavy stone-weighted sphere bound in rawhide."
        ),
        primary_rgb=(116, 108, 98),
        accent_rgb=(134, 86, 48),
        gem_rgb=(188, 134, 62),
        vendor_sold=True,
    ),
    MaceSpec(
        id="tokotoko",
        name="Tokotoko",
        rarity=ItemRarity.COMMON,
        visual_style="ceremonial",
        base_copper=30,
        min_dmg_range=(3, 3),
        max_dmg_range=(6, 6),
        reach=2.65,
        cooldown=0.46,
        knockback=3.6,
        two_handed=False,
        weight_label="Light",
        trait="Orator's Staff-Club",
        description=(
            "Carved darkwood ceremonial baton weighted at the crown for brisk, authoritative strikes."
        ),
        primary_rgb=(132, 84, 48),
        accent_rgb=(88, 54, 34),
        gem_rgb=(176, 206, 172),
        vendor_sold=True,
    ),
    MaceSpec(
        id="morning_star",
        name="Morning Star",
        rarity=ItemRarity.COMMON,
        visual_style="knobbed",
        base_copper=46,
        min_dmg_range=(4, 4),
        max_dmg_range=(9, 9),
        reach=2.65,
        cooldown=0.55,
        knockback=4.4,
        two_handed=False,
        weight_label="Heavy",
        trait="Spiked Crown",
        description=(
            "Iron-banded wooden haft crowned with a bristling spiked orb that punishes armor and flesh alike."
        ),
        primary_rgb=(142, 150, 166),
        accent_rgb=(98, 60, 38),
        gem_rgb=(204, 212, 224),
        vendor_sold=True,
    ),
    MaceSpec(
        id="war_hammer",
        name="War Hammer",
        rarity=ItemRarity.COMMON,
        visual_style="hammer",
        base_copper=48,
        min_dmg_range=(4, 4),
        max_dmg_range=(9, 9),
        reach=2.65,
        cooldown=0.56,
        knockback=4.6,
        two_handed=False,
        weight_label="Heavy",
        trait="Beaked Poll",
        description=(
            "Steel-headed battlefield hammer pairing a flat crushing poll with a wicked rear armor-pick."
        ),
        primary_rgb=(162, 172, 188),
        accent_rgb=(104, 66, 38),
        gem_rgb=(196, 162, 74),
        vendor_sold=True,
    ),

    # --- 12 MAGIC MACES (2 lower-tier vendor-eligible + 10 drop-only) ---
    MaceSpec(
        id="shishpar",
        name="Shishpar",
        rarity=ItemRarity.MAGIC,
        visual_style="flanged",
        base_copper=88,
        min_dmg_range=(4, 6),
        max_dmg_range=(9, 12),
        reach=2.65,
        cooldown=0.51,
        knockback=4.3,
        two_handed=False,
        weight_label="Medium",
        trait="Eight-Flanged Sunsteel",
        description=(
            "Eight-flanged tempered steel mace inlaid with silver script that hums softly when raised to smite."
        ),
        primary_rgb=(198, 208, 224),
        accent_rgb=(74, 52, 42),
        gem_rgb=(112, 212, 255),
        vendor_sold=True,
        bonus_rolls=(StatRollSpec("Undead Smite", 1, 3, "+{v}", 12),),
    ),
    MaceSpec(
        id="ceremonial_mace",
        name="Ceremonial Mace",
        rarity=ItemRarity.MAGIC,
        visual_style="ceremonial",
        base_copper=94,
        min_dmg_range=(4, 6),
        max_dmg_range=(9, 11),
        reach=2.65,
        cooldown=0.50,
        knockback=4.0,
        two_handed=False,
        weight_label="Medium",
        trait="Gilded Processional",
        description=(
            "Polished brass-and-silver processional mace whose hollow crown rings like a chapel bell on impact."
        ),
        primary_rgb=(226, 190, 78),
        accent_rgb=(124, 38, 46),
        gem_rgb=(122, 224, 255),
        vendor_sold=True,
        bonus_rolls=(StatRollSpec("Charge Refresh", 6, 14, "+{v}%", 6),),
    ),
    MaceSpec(
        id="two_handed_mace",
        name="Two-Handed Mace",
        rarity=ItemRarity.MAGIC,
        visual_style="hammer",
        base_copper=124,
        min_dmg_range=(7, 9),
        max_dmg_range=(13, 17),
        reach=3.20,
        cooldown=0.66,
        knockback=5.6,
        two_handed=True,
        weight_label="Massive",
        trait="Crushing Overhead",
        description=(
            "Long-hafted two-handed iron maul built for devastating overhead smites that send foes reeling."
        ),
        primary_rgb=(132, 142, 160),
        accent_rgb=(82, 50, 32),
        gem_rgb=(234, 184, 72),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Knockback Force", 8, 18, "+{v}%", 8),),
    ),
    MaceSpec(
        id="parliamentary_mace",
        name="Parliamentary Mace",
        rarity=ItemRarity.MAGIC,
        visual_style="ceremonial",
        base_copper=112,
        min_dmg_range=(5, 7),
        max_dmg_range=(10, 13),
        reach=2.70,
        cooldown=0.52,
        knockback=4.2,
        two_handed=False,
        weight_label="Medium",
        trait="Civic Authority",
        description=(
            "Crowned gilded council mace bearing an arched orb finial; heavy enough to settle any floor debate."
        ),
        primary_rgb=(236, 198, 80),
        accent_rgb=(44, 68, 128),
        gem_rgb=(246, 232, 132),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Max HP", 2, 5, "+{v}", 10),),
    ),
    MaceSpec(
        id="ecclesiastical_mace",
        name="Ecclesiastical Mace",
        rarity=ItemRarity.MAGIC,
        visual_style="ceremonial",
        base_copper=118,
        min_dmg_range=(5, 7),
        max_dmg_range=(10, 14),
        reach=2.70,
        cooldown=0.51,
        knockback=4.3,
        two_handed=False,
        weight_label="Medium",
        trait="Sanctuary Rite",
        description=(
            "Silvered temple scepter-mace etched with protective litanies favored by battle-priests."
        ),
        primary_rgb=(218, 224, 236),
        accent_rgb=(54, 82, 148),
        gem_rgb=(96, 214, 255),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Shadow Ward", 1, 3, "+{v}", 12),),
    ),
    MaceSpec(
        id="meteor_hammer",
        name="Meteor Hammer",
        rarity=ItemRarity.MAGIC,
        visual_style="chained",
        base_copper=132,
        min_dmg_range=(7, 9),
        max_dmg_range=(14, 18),
        reach=3.35,
        cooldown=0.64,
        knockback=5.4,
        two_handed=True,
        weight_label="Heavy",
        trait="Linked Meteor Weight",
        description=(
            "Two-handed iron-linked meteor bludgeon with twin counterweighted bronze globes that smash with momentum."
        ),
        primary_rgb=(176, 132, 74),
        accent_rgb=(70, 74, 86),
        gem_rgb=(255, 168, 76),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Swing Momentum", 6, 14, "+{v}%", 8),),
    ),
    MaceSpec(
        id="ironbound_knobbed_mace",
        name="Ironbound Knobbed Mace",
        rarity=ItemRarity.MAGIC,
        visual_style="knobbed",
        base_copper=98,
        min_dmg_range=(5, 7),
        max_dmg_range=(10, 13),
        reach=2.55,
        cooldown=0.50,
        knockback=4.4,
        two_handed=False,
        weight_label="Medium",
        trait="Riveted Knuckles",
        description=(
            "Reinforced oak haft sheathed in riveted iron bands and tipped with a rune-chiseled knobbed head."
        ),
        primary_rgb=(122, 132, 148),
        accent_rgb=(88, 56, 36),
        gem_rgb=(150, 226, 246),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Armor", 1, 3, "+{v}", 10),),
    ),
    MaceSpec(
        id="sanctified_flanged_mace",
        name="Sanctified Flanged Mace",
        rarity=ItemRarity.MAGIC,
        visual_style="flanged",
        base_copper=116,
        min_dmg_range=(5, 7),
        max_dmg_range=(11, 14),
        reach=2.65,
        cooldown=0.51,
        knockback=4.4,
        two_handed=False,
        weight_label="Medium",
        trait="Consecrated Flanges",
        description=(
            "Radiant flanged steel mace blessed at the mesa chapel to scatter restless crypt guardians."
        ),
        primary_rgb=(210, 220, 238),
        accent_rgb=(48, 74, 136),
        gem_rgb=(246, 214, 96),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Shadow Ward", 1, 3, "+{v}", 12),),
    ),
    MaceSpec(
        id="gilded_pernach",
        name="Gilded Pernach",
        rarity=ItemRarity.MAGIC,
        visual_style="flanged",
        base_copper=108,
        min_dmg_range=(5, 7),
        max_dmg_range=(10, 13),
        reach=2.65,
        cooldown=0.51,
        knockback=4.3,
        two_handed=False,
        weight_label="Medium",
        trait="Gold-Inlaid Fins",
        description=(
            "Fine six-bladed pernach trimmed in sun-gold filigree that flashes brightly on every downward smite."
        ),
        primary_rgb=(224, 188, 76),
        accent_rgb=(108, 44, 46),
        gem_rgb=(250, 232, 140),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Coin Find", 6, 14, "+{v}%", 6),),
    ),
    MaceSpec(
        id="suncrest_bulawa",
        name="Suncrest Bulawa",
        rarity=ItemRarity.MAGIC,
        visual_style="knobbed",
        base_copper=110,
        min_dmg_range=(5, 7),
        max_dmg_range=(10, 13),
        reach=2.55,
        cooldown=0.49,
        knockback=4.2,
        two_handed=False,
        weight_label="Medium",
        trait="Solar Bosses",
        description=(
            "Burnished bronze bulawa set with warm amber studs that radiate steadfast vigor to its bearer."
        ),
        primary_rgb=(218, 166, 72),
        accent_rgb=(122, 68, 38),
        gem_rgb=(255, 198, 78),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Fire Ward", 1, 3, "+{v}", 11),),
    ),
    MaceSpec(
        id="obsidian_quauhololli",
        name="Obsidian Quauholōlli",
        rarity=ItemRarity.MAGIC,
        visual_style="knobbed",
        base_copper=136,
        min_dmg_range=(7, 9),
        max_dmg_range=(14, 18),
        reach=3.15,
        cooldown=0.65,
        knockback=5.5,
        two_handed=True,
        weight_label="Heavy",
        trait="Volcanic Sphere",
        description=(
            "Two-handed dark timber pole topped with a banded volcanic-glass globe that cleaves bone with weight alone."
        ),
        primary_rgb=(54, 56, 72),
        accent_rgb=(116, 74, 42),
        gem_rgb=(232, 114, 72),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Fire Ward", 1, 3, "+{v}", 11),),
    ),
    MaceSpec(
        id="cragbreaker_war_hammer",
        name="Cragbreaker War Hammer",
        rarity=ItemRarity.MAGIC,
        visual_style="hammer",
        base_copper=142,
        min_dmg_range=(8, 10),
        max_dmg_range=(14, 19),
        reach=3.25,
        cooldown=0.68,
        knockback=5.8,
        two_handed=True,
        weight_label="Massive",
        trait="Stone-Shatter Poll",
        description=(
            "Long two-handed mountain-forged war hammer capable of cracking stone golems and fortress gates."
        ),
        primary_rgb=(146, 156, 174),
        accent_rgb=(88, 58, 38),
        gem_rgb=(124, 214, 186),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Max HP", 3, 6, "+{v}", 10),),
    ),

    # --- 8 RENOWNED MACES (all 8 rare drops only) ---
    MaceSpec(
        id="sharur",
        name="Sharur",
        rarity=ItemRarity.RENOWNED,
        visual_style="ceremonial",
        base_copper=290,
        min_dmg_range=(8, 11),
        max_dmg_range=(15, 20),
        reach=2.85,
        cooldown=0.48,
        knockback=5.0,
        two_handed=False,
        weight_label="Balanced",
        trait="Smasher of Thousands",
        description=(
            "Mythic gilded temple mace whispered to counsel its wielder in battle and strike with thunderous grace."
        ),
        primary_rgb=(246, 208, 86),
        accent_rgb=(56, 44, 96),
        gem_rgb=(126, 234, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Charge Refresh", 10, 22, "+{v}%", 7),
            StatRollSpec("Max HP", 4, 8, "+{v}", 12),
        ),
    ),
    MaceSpec(
        id="cathedral_ecclesiastical_mace",
        name="Cathedral Ecclesiastical Mace",
        rarity=ItemRarity.RENOWNED,
        visual_style="ceremonial",
        base_copper=310,
        min_dmg_range=(10, 13),
        max_dmg_range=(18, 24),
        reach=3.35,
        cooldown=0.64,
        knockback=5.9,
        two_handed=True,
        weight_label="Heavy",
        trait="High Prelate's Smite",
        description=(
            "Towering two-handed silver-and-cobalt ecclesiastical mace crowned with a radiant sanctuary finial."
        ),
        primary_rgb=(228, 234, 246),
        accent_rgb=(42, 68, 138),
        gem_rgb=(255, 226, 110),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Shadow Ward", 2, 4, "+{v}", 14),
            StatRollSpec("Max HP", 4, 8, "+{v}", 12),
        ),
    ),
    MaceSpec(
        id="sovereign_parliamentary_mace",
        name="Sovereign Parliamentary Mace",
        rarity=ItemRarity.RENOWNED,
        visual_style="ceremonial",
        base_copper=275,
        min_dmg_range=(8, 10),
        max_dmg_range=(15, 19),
        reach=2.80,
        cooldown=0.50,
        knockback=4.8,
        two_handed=False,
        weight_label="Medium",
        trait="Crown's Decree",
        description=(
            "Jeweled sovereign parliamentary mace cast in solid electrum; its every blow carries royal weight."
        ),
        primary_rgb=(244, 204, 84),
        accent_rgb=(142, 34, 48),
        gem_rgb=(248, 132, 168),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Coin Find", 10, 20, "+{v}%", 7),
            StatRollSpec("Armor", 2, 4, "+{v}", 12),
        ),
    ),
    MaceSpec(
        id="dawnbringer_morning_star",
        name="Dawnbringer Morning Star",
        rarity=ItemRarity.RENOWNED,
        visual_style="knobbed",
        base_copper=285,
        min_dmg_range=(8, 11),
        max_dmg_range=(16, 21),
        reach=2.80,
        cooldown=0.52,
        knockback=5.1,
        two_handed=False,
        weight_label="Heavy",
        trait="Radiant Spikes",
        description=(
            "Sun-tempered morning star whose golden spikes flare with pale dawnlight against tomb-born horrors."
        ),
        primary_rgb=(236, 196, 86),
        accent_rgb=(112, 66, 38),
        gem_rgb=(255, 236, 138),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Fire Ward", 2, 4, "+{v}", 14),
            StatRollSpec("Shadow Ward", 2, 4, "+{v}", 14),
        ),
    ),
    MaceSpec(
        id="tempest_shestopyor",
        name="Tempest Shestopyor",
        rarity=ItemRarity.RENOWNED,
        visual_style="flanged",
        base_copper=280,
        min_dmg_range=(8, 11),
        max_dmg_range=(15, 20),
        reach=2.75,
        cooldown=0.49,
        knockback=4.9,
        two_handed=False,
        weight_label="Medium",
        trait="Storm-Flanged",
        description=(
            "Six-winged sky-iron shestopyor that cracks with ozone whenever brought crashing down."
        ),
        primary_rgb=(156, 196, 236),
        accent_rgb=(54, 62, 88),
        gem_rgb=(118, 232, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Water Ward", 2, 4, "+{v}", 14),
            StatRollSpec("Charge Refresh", 10, 20, "+{v}%", 7),
        ),
    ),
    MaceSpec(
        id="astral_meteor_hammer",
        name="Astral Meteor Hammer",
        rarity=ItemRarity.RENOWNED,
        visual_style="chained",
        base_copper=325,
        min_dmg_range=(10, 13),
        max_dmg_range=(19, 25),
        reach=3.45,
        cooldown=0.63,
        knockback=6.0,
        two_handed=True,
        weight_label="Heavy",
        trait="Starfall Momentum",
        description=(
            "Two-handed star-iron meteor hammer forged from fallen sky-ore, bound by luminous violet-steel links."
        ),
        primary_rgb=(98, 86, 148),
        accent_rgb=(54, 48, 76),
        gem_rgb=(196, 136, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Shadow Ward", 2, 4, "+{v}", 14),
            StatRollSpec("Charge Refresh", 10, 22, "+{v}%", 7),
        ),
    ),
    MaceSpec(
        id="warden_two_handed_mace",
        name="Warden's Two-Handed Mace",
        rarity=ItemRarity.RENOWNED,
        visual_style="hammer",
        base_copper=315,
        min_dmg_range=(10, 13),
        max_dmg_range=(19, 25),
        reach=3.35,
        cooldown=0.66,
        knockback=6.2,
        two_handed=True,
        weight_label="Massive",
        trait="Bastion Crusher",
        description=(
            "Colossal two-handed bastion maul of darksteel and brass that breaks shields and bones in one arc."
        ),
        primary_rgb=(104, 114, 134),
        accent_rgb=(76, 48, 32),
        gem_rgb=(236, 192, 78),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Armor", 2, 5, "+{v}", 12),
            StatRollSpec("Max HP", 5, 10, "+{v}", 12),
        ),
    ),
    MaceSpec(
        id="starforged_war_hammer",
        name="Starforged War Hammer",
        rarity=ItemRarity.RENOWNED,
        visual_style="hammer",
        base_copper=335,
        min_dmg_range=(11, 14),
        max_dmg_range=(20, 26),
        reach=3.40,
        cooldown=0.65,
        knockback=6.4,
        two_handed=True,
        weight_label="Massive",
        trait="Celestial Anvil",
        description=(
            "Masterwork two-handed star-steel war hammer inlaid with luminous celestial seams and a wicked rear beak."
        ),
        primary_rgb=(188, 212, 246),
        accent_rgb=(54, 46, 86),
        gem_rgb=(122, 224, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Fire Ward", 2, 4, "+{v}", 14),
            StatRollSpec("Max HP", 5, 10, "+{v}", 12),
        ),
    ),
    MaceSpec(
        id="seraphic_ecclesiastical_mace",
        name="Seraphic Ecclesiastical Mace",
        rarity=ItemRarity.SACRED,
        visual_style="ceremonial",
        base_copper=1080,
        min_dmg_range=(15, 19),
        max_dmg_range=(25, 32),
        reach=2.75,
        cooldown=0.48,
        knockback=4.8,
        two_handed=False,
        weight_label="Medium-Heavy",
        trait="Choir's Benediction",
        description=(
            "Crowned sanctuary scepter-mace wrought of electrum and blessed sun-crystal, singing "
            "with bright liturgical force whenever swung against restless dead."
        ),
        primary_rgb=(246, 220, 126),
        accent_rgb=(112, 68, 44),
        gem_rgb=(255, 244, 178),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Magic", 4, 7, "+{v} Magic", 14),
            StatRollSpec("Vitality", 4, 7, "+{v} Vitality", 14),
            StatRollSpec("Spell Focus", 10, 18, "+{v}%", 8),
        ),
        req_level=60,
        req_stats=(("strength", 38), ("magic", 34)),
    ),
    MaceSpec(
        id="catacomb_bastion_war_hammer",
        name="Catacomb Bastion War Hammer",
        rarity=ItemRarity.SACRED,
        visual_style="hammer",
        base_copper=1380,
        min_dmg_range=(21, 26),
        max_dmg_range=(35, 44),
        reach=3.50,
        cooldown=0.64,
        knockback=6.6,
        two_handed=True,
        weight_label="Massive",
        trait="Crypt-Pillar Breaker",
        description=(
            "Colossal two-handed war hammer forged from deep-vault rune-iron with a blazing amber "
            "poll that shatters ancient sarcophagi and armored horrors alike."
        ),
        primary_rgb=(146, 158, 182),
        accent_rgb=(64, 44, 34),
        gem_rgb=(255, 176, 68),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Strength", 5, 8, "+{v} Strength", 14),
            StatRollSpec("Magic", 3, 6, "+{v} Magic", 14),
            StatRollSpec("Max HP", 12, 20, "+{v}", 12),
        ),
        req_level=76,
        req_stats=(("strength", 48), ("magic", 36)),
    ),
)

MACE_CATALOG: dict[str, CatalogMaceItem] = {spec.id: CatalogMaceItem(spec) for spec in MACE_SPECS}
MAGIC_MACE_CATALOG: dict[str, CatalogMaceItem] = {
    k: v for k, v in MACE_CATALOG.items() if v.rarity >= ItemRarity.MAGIC
}
VENDOR_MACE_IDS: tuple[str, ...] = tuple(spec.id for spec in MACE_SPECS if spec.vendor_sold)
VENDOR_MACE_STOCK_COUNT: int = 5
