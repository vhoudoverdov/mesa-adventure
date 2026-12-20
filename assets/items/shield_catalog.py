"""20 medieval Shield variations across Common, Magic, and Renowned rarities.

Modeled after authentic medieval shield forms from `Category:Medieval_shields`
(Buckler, Guige-slung shields, Heater shield, Winged Hussar / Eastern-style
asymmetric shield, Kite shield, Pavise, Rondache, Umbo / Shield-boss round
shields, Strapped enarmes shields, and Targe), plus the signature
`Forestman's Shield` bearing a stylized brown stag emblem.

Vendor availability:
  - Exactly 5 shields (`VENDOR_SHIELD_IDS`, `vendor_sold=True`) are sold by Toren,
    the Armor Merchant at the Crownwatch / Grand Merchant Faire marquee.
  - The remaining 15 shields (`vendor_sold=False`) are obtained as world drops
    from defeated monsters, tomb loot chests, and hidden stashes.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from assets.items.base import ItemRarity, ShieldItem
from assets.items.rolls import StatRollSpec, compute_rolled_value_copper, roll_stat_specs


@dataclass(frozen=True)
class ShieldSpec:
    """Data specification for one of the 20 medieval shields (Common, Magic, or Renowned)."""

    id: str
    name: str
    rarity: ItemRarity
    visual_shape: str              # "buckler" | "targe" | "rondache" | "boss_round" | "heater" | "kite" | "pavise" | "winged" | "strapped"
    emblem: str                    # "stag" | "boss" | "cross" | "chevron" | "sun" | "studs" | "wings" | "stripe" | "star"
    base_copper: int
    defense_range: tuple[int, int]
    block_reduction: int
    weight_label: str
    trait: str
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    emblem_rgb: tuple[int, int, int]
    vendor_sold: bool = False
    bonus_rolls: tuple[StatRollSpec, ...] = ()
    req_level: int = 0
    req_stats: tuple[tuple[str, int], ...] = ()
    set_id: str = ""


class CatalogShieldItem(ShieldItem):
    """Concrete one-handed `ShieldItem` (Common, Magic, or Renowned) backed by a `ShieldSpec`."""

    def __init__(self, spec: ShieldSpec) -> None:
        self._spec = spec
        self.visual_shape = spec.visual_shape
        self.emblem = spec.emblem
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.emblem_rgb = spec.emblem_rgb

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def set_id(self) -> str:
        return self._spec.set_id

    @property
    def rarity(self) -> ItemRarity:
        return self._spec.rarity

    @property
    def value_copper(self) -> int:
        return self._spec.base_copper

    @property
    def defense(self) -> int:
        lo, hi = self._spec.defense_range
        return (lo + hi) // 2

    @property
    def block_reduction(self) -> int:
        return self._spec.block_reduction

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
        if self._spec.id == "forestmans_shield":
            return "shield_forestman"
        return f"shield_{self._spec.visual_shape}"

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        lo, hi = self._spec.defense_range
        armor_txt = f"+{lo}-{hi} Physical" if lo != hi else f"+{lo} Physical"
        out: dict[str, str] = {
            "Slot": "Off-Hand",
            "Hands": "One-Handed",
            "Armor": armor_txt,
            "Block": f"-{self._spec.block_reduction} Frontal Damage",
            "Weight": self._spec.weight_label,
            "Trait": self._spec.trait,
        }
        for sp in self._spec.bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng: random.Random | None = None):
        r = rng or random
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        if self._spec.rarity == ItemRarity.COMMON:
            return inv_item

        d_lo, d_hi = self._spec.defense_range
        rolled_def = r.randint(d_lo, max(d_lo, d_hi))
        def_q = 1.0 if d_hi <= d_lo else (rolled_def - d_lo) / float(d_hi - d_lo)
        inv_item.stats["Armor"] = f"+{rolled_def} Physical"

        rolled_bonuses, bonus_q, extra_c = roll_stat_specs(self._spec.bonus_rolls, rng=r)
        for k, v in rolled_bonuses.items():
            inv_item.stats[k] = v

        afx_q = float(getattr(inv_item, "roll_quality", 0.5))
        if afx_q < 0.0:
            afx_q = 0.5
        n_terms = 2 + (1 if self._spec.bonus_rolls else 0)
        avg_q = (def_q + afx_q + (bonus_q if self._spec.bonus_rolls else 0.0)) / float(n_terms)
        def_extra = (rolled_def - d_lo) * 10
        afx_extra = sum(int(a.get("value", 0)) * 6 for a in (inv_item.affixes or []) if isinstance(a, dict))
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._spec.base_copper,
            self._spec.rarity,
            avg_q,
            extra_copper=def_extra + extra_c + afx_extra,
        )
        return inv_item


# ===========================================================================
# 20 Medieval Shield Specifications (10 Common + 6 Magic + 4 Renowned)
# ===========================================================================

SHIELD_SPECS: tuple[ShieldSpec, ...] = (
    # --- 10 COMMON SHIELDS (4 sold by Toren + 6 loot-only including Forestman's Shield) ---
    ShieldSpec(
        id="forestmans_shield",
        name="Forestman's Shield",
        rarity=ItemRarity.COMMON,
        visual_shape="heater",
        emblem="stag",
        base_copper=52,
        defense_range=(3, 3),
        block_reduction=1,
        weight_label="Light",
        trait="Greenwood Stag",
        description=(
            "Greenwood heater shield faced in emerald-dyed hide and ash planks, emblazoned "
            "with a stylized brown stag and dark oak rim."
        ),
        primary_rgb=(36, 118, 52),
        accent_rgb=(74, 46, 26),
        emblem_rgb=(132, 78, 38),
        vendor_sold=False,
        set_id="forestman",
    ),
    ShieldSpec(
        id="iron_boss_buckler",
        name="Iron-Boss Buckler",
        rarity=ItemRarity.COMMON,
        visual_shape="buckler",
        emblem="boss",
        base_copper=28,
        defense_range=(1, 1),
        block_reduction=1,
        weight_label="Feather",
        trait="Fist-Grip Parry",
        description=(
            "Compact circular dueling buckler gripped by a central transverse handle behind "
            "a domed iron boss for deflecting close-quarters thrusts."
        ),
        primary_rgb=(132, 142, 158),
        accent_rgb=(88, 96, 110),
        emblem_rgb=(208, 218, 232),
        vendor_sold=True,
    ),
    ShieldSpec(
        id="studded_oak_targe",
        name="Studded Oak Targe",
        rarity=ItemRarity.COMMON,
        visual_shape="targe",
        emblem="studs",
        base_copper=36,
        defense_range=(2, 2),
        block_reduction=1,
        weight_label="Light",
        trait="Brass-Rivet Rim",
        description=(
            "Flat circular oak-plank targe faced in boiled bullhide and patterned with concentric "
            "rings of hammered brass studs."
        ),
        primary_rgb=(126, 78, 42),
        accent_rgb=(86, 52, 28),
        emblem_rgb=(218, 176, 68),
        vendor_sold=True,
    ),
    ShieldSpec(
        id="enarmes_strapped_shield",
        name="Enarmes Strapped Shield",
        rarity=ItemRarity.COMMON,
        visual_shape="strapped",
        emblem="stripe",
        base_copper=42,
        defense_range=(2, 2),
        block_reduction=1,
        weight_label="Medium",
        trait="Forearm Enarmes",
        description=(
            "Linden-wood strapped shield fitted on the reverse with twin rawhide enarmes loops "
            "that lock snugly across the forearm."
        ),
        primary_rgb=(146, 98, 56),
        accent_rgb=(142, 150, 164),
        emblem_rgb=(178, 54, 48),
        vendor_sold=False,
    ),
    ShieldSpec(
        id="guige_slung_heater_shield",
        name="Guige-Slung Heater Shield",
        rarity=ItemRarity.COMMON,
        visual_shape="heater",
        emblem="chevron",
        base_copper=48,
        defense_range=(3, 3),
        block_reduction=1,
        weight_label="Medium",
        trait="Shoulder Guige",
        description=(
            "Flat-topped knightly heater shield rigged with a buckled leather guige strap so it "
            "hangs balanced from the shoulder on long marches."
        ),
        primary_rgb=(44, 84, 158),
        accent_rgb=(172, 182, 198),
        emblem_rgb=(234, 194, 74),
        vendor_sold=True,
    ),
    ShieldSpec(
        id="umbo_linden_round_shield",
        name="Umbo Linden Round Shield",
        rarity=ItemRarity.COMMON,
        visual_shape="boss_round",
        emblem="boss",
        base_copper=54,
        defense_range=(3, 3),
        block_reduction=1,
        weight_label="Medium",
        trait="Conical Umbo",
        description=(
            "Broad linden-plank round shield bound in rawhide along the rim and centered on a "
            "forged conical iron umbo that turns aside heavy chops."
        ),
        primary_rgb=(156, 112, 64),
        accent_rgb=(104, 72, 42),
        emblem_rgb=(188, 198, 214),
        vendor_sold=False,
    ),
    ShieldSpec(
        id="steel_rondache",
        name="Steel Rondache",
        rarity=ItemRarity.COMMON,
        visual_shape="rondache",
        emblem="star",
        base_copper=60,
        defense_range=(4, 4),
        block_reduction=1,
        weight_label="Medium",
        trait="Rolled Steel Rim",
        description=(
            "Convex circular footman's rondache hammered from tempered sheet steel with a "
            "cord-rolled outer lip that catches sliding blades."
        ),
        primary_rgb=(168, 178, 194),
        accent_rgb=(112, 120, 136),
        emblem_rgb=(228, 188, 76),
        vendor_sold=False,
    ),
    ShieldSpec(
        id="winged_hussar_shield",
        name="Winged Cavalry Shield",
        rarity=ItemRarity.COMMON,
        visual_shape="winged",
        emblem="wings",
        base_copper=66,
        defense_range=(4, 4),
        block_reduction=1,
        weight_label="Medium",
        trait="Swept Neck-Wing",
        description=(
            "Asymmetrical horseman's shield whose upper-left corner sweeps upward into a tall "
            "oblique wing to guard the neck and temple from lances."
        ),
        primary_rgb=(152, 38, 42),
        accent_rgb=(218, 178, 68),
        emblem_rgb=(242, 232, 204),
        vendor_sold=False,
    ),
    ShieldSpec(
        id="teardrop_kite_shield",
        name="Teardrop Kite Shield",
        rarity=ItemRarity.COMMON,
        visual_shape="kite",
        emblem="cross",
        base_copper=72,
        defense_range=(5, 5),
        block_reduction=2,
        weight_label="Heavy",
        trait="Leg-Guard Taper",
        description=(
            "Elongated teardrop kite shield curving around the torso and tapering to a shod "
            "iron point that shelters the lead knee and shin."
        ),
        primary_rgb=(38, 76, 152),
        accent_rgb=(182, 192, 208),
        emblem_rgb=(236, 196, 76),
        vendor_sold=True,
    ),
    ShieldSpec(
        id="crossbowmans_standing_pavise",
        name="Crossbowman's Pavise",
        rarity=ItemRarity.COMMON,
        visual_shape="pavise",
        emblem="cross",
        base_copper=82,
        defense_range=(6, 6),
        block_reduction=2,
        weight_label="Heavy",
        trait="Center Spine Ridge",
        description=(
            "Broad rectangular siege pavise shaped with a raised hollow central spine from "
            "top to base to soak up quarrels and heavy maul strikes."
        ),
        primary_rgb=(136, 44, 40),
        accent_rgb=(156, 164, 178),
        emblem_rgb=(236, 224, 192),
        vendor_sold=False,
    ),

    # --- 6 MAGIC SHIELDS (1 sold by Toren + 5 loot-only) ---
    ShieldSpec(
        id="fluted_duelist_buckler",
        name="Fluted Duelist's Buckler",
        rarity=ItemRarity.MAGIC,
        visual_shape="buckler",
        emblem="star",
        base_copper=135,
        defense_range=(3, 5),
        block_reduction=1,
        weight_label="Feather",
        trait="Blade-Catching Flutes",
        description=(
            "Radial-fluted silver-steel buckler etched with swiftness runes that turn aside "
            "lunges and hasten the wielder's riposte."
        ),
        primary_rgb=(176, 206, 242),
        accent_rgb=(96, 148, 218),
        emblem_rgb=(246, 214, 96),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Swiftness", 4, 9, "+{v}%", 8),),
    ),
    ShieldSpec(
        id="staghorn_ward_targe",
        name="Staghorn Ward Targe",
        rarity=ItemRarity.MAGIC,
        visual_shape="targe",
        emblem="studs",
        base_copper=150,
        defense_range=(4, 6),
        block_reduction=1,
        weight_label="Light",
        trait="Antler-Pin Spike",
        description=(
            "Tooled leather targe studded with silver bosses and an inscribed central spike "
            "that steadies the bearer's footing across rough crags."
        ),
        primary_rgb=(96, 68, 44),
        accent_rgb=(168, 198, 232),
        emblem_rgb=(112, 214, 255),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Stride", 1, 2, "+{v}%", 8),),
    ),
    ShieldSpec(
        id="heraldic_azure_heater",
        name="Heraldic Azure Heater",
        rarity=ItemRarity.MAGIC,
        visual_shape="heater",
        emblem="chevron",
        base_copper=168,
        defense_range=(5, 7),
        block_reduction=2,
        weight_label="Medium",
        trait="Enamel Escutcheon",
        description=(
            "Lacquered cobalt heater shield inlaid with silver ward-filigree along its bevel "
            "to dampen both iron blades and stray hexes."
        ),
        primary_rgb=(44, 108, 204),
        accent_rgb=(214, 226, 244),
        emblem_rgb=(248, 208, 86),
        vendor_sold=True,
        bonus_rolls=(StatRollSpec("Max HP", 2, 5, "+{v}", 12),),
    ),
    ShieldSpec(
        id="gilded_umbone_rondache",
        name="Gilded Umbone Rondache",
        rarity=ItemRarity.MAGIC,
        visual_shape="rondache",
        emblem="sun",
        base_copper=182,
        defense_range=(5, 8),
        block_reduction=2,
        weight_label="Medium",
        trait="Sunburst Boss",
        description=(
            "Domed steel rondache crowned with a gilt sunburst umbo that radiates warmth "
            "against cinder and ember blasts."
        ),
        primary_rgb=(156, 168, 192),
        accent_rgb=(228, 184, 72),
        emblem_rgb=(255, 216, 98),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Fire Ward", 2, 4, "+{v}", 10),),
    ),
    ShieldSpec(
        id="crimson_wing_targe",
        name="Crimson Wing Shield",
        rarity=ItemRarity.MAGIC,
        visual_shape="winged",
        emblem="wings",
        base_copper=196,
        defense_range=(6, 8),
        block_reduction=2,
        weight_label="Medium",
        trait="Lancet Crest",
        description=(
            "High-crested asymmetric cavalry shield painted in deep carmine and traced with "
            "warding script along its swept upper wing."
        ),
        primary_rgb=(168, 36, 52),
        accent_rgb=(234, 192, 78),
        emblem_rgb=(124, 216, 255),
        vendor_sold=False,
        bonus_rolls=(StatRollSpec("Shadow Ward", 2, 4, "+{v}", 10),),
    ),
    ShieldSpec(
        id="ironbound_vanguard_kite",
        name="Ironbound Vanguard Kite",
        rarity=ItemRarity.MAGIC,
        visual_shape="kite",
        emblem="cross",
        base_copper=215,
        defense_range=(6, 9),
        block_reduction=2,
        weight_label="Heavy",
        trait="Riveted Guige & Boss",
        description=(
            "Tall ash-and-iron kite shield strapped with double enarmes and blessed rivet "
            "bands that bolster its bearer's endurance in prolonged melees."
        ),
        primary_rgb=(54, 78, 128),
        accent_rgb=(188, 204, 226),
        emblem_rgb=(112, 224, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Max HP", 3, 6, "+{v}", 12),
            StatRollSpec("Water Ward", 1, 3, "+{v}", 10),
        ),
    ),

    # --- 4 RENOWNED SHIELDS (all 4 loot-only) ---
    ShieldSpec(
        id="starsilver_parrying_buckler",
        name="Starsilver Parrying Buckler",
        rarity=ItemRarity.RENOWNED,
        visual_shape="buckler",
        emblem="star",
        base_copper=310,
        defense_range=(6, 8),
        block_reduction=2,
        weight_label="Feather",
        trait="Astral Riposte",
        description=(
            "Mirror-bright meteoric buckler whose lantern-fluted boss chimes like struck crystal "
            "and feeds arcane charge back into the bearer's gear."
        ),
        primary_rgb=(188, 214, 250),
        accent_rgb=(186, 112, 255),
        emblem_rgb=(252, 224, 106),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Swiftness", 6, 12, "+{v}%", 9),
            StatRollSpec("Charge Refresh", 10, 20, "+{v}%", 6),
        ),
    ),
    ShieldSpec(
        id="suncrest_paladin_heater",
        name="Suncrest Sanctuary Heater",
        rarity=ItemRarity.RENOWNED,
        visual_shape="heater",
        emblem="sun",
        base_copper=345,
        defense_range=(7, 10),
        block_reduction=2,
        weight_label="Medium",
        trait="Radiant Escutcheon",
        description=(
            "Gilded sanctuary heater shield bearing a blazing solar boss in high relief, "
            "steadying the heart and quickening natural recovery."
        ),
        primary_rgb=(238, 202, 88),
        accent_rgb=(244, 246, 252),
        emblem_rgb=(255, 148, 52),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Max HP", 4, 8, "+{v}", 14),
            StatRollSpec("Sanctuary Grace", 10, 22, "+{v}%", 7),
        ),
    ),
    ShieldSpec(
        id="tempest_ward_kite_shield",
        name="Tempest-Ward Kite Shield",
        rarity=ItemRarity.RENOWNED,
        visual_shape="kite",
        emblem="chevron",
        base_copper=375,
        defense_range=(8, 11),
        block_reduction=3,
        weight_label="Heavy",
        trait="Storm-Bound Umbo",
        description=(
            "Deep sapphire kite shield bound in electrum ribs and inscribed down its tapered "
            "spine with tri-fold wards against fire, flood, and shadow."
        ),
        primary_rgb=(36, 68, 144),
        accent_rgb=(232, 196, 84),
        emblem_rgb=(128, 228, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("All Wards", 2, 4, "+{v}", 16),
            StatRollSpec("Spell Focus", 6, 14, "+{v}%", 8),
        ),
    ),
    ShieldSpec(
        id="bastion_of_the_iron_pavise",
        name="Bastion of the Iron Pavise",
        rarity=ItemRarity.RENOWNED,
        visual_shape="pavise",
        emblem="cross",
        base_copper=415,
        defense_range=(9, 12),
        block_reduction=3,
        weight_label="Heavy",
        trait="Unmoving Bulwark",
        description=(
            "Towering siege pavise plated in blackened meteoric iron and gold cross-bands, "
            "turning its bearer into an immovable wall in narrow tomb corridors."
        ),
        primary_rgb=(64, 68, 84),
        accent_rgb=(236, 194, 76),
        emblem_rgb=(196, 124, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Max HP", 5, 10, "+{v}", 14),
            StatRollSpec("All Wards", 1, 3, "+{v}", 16),
        ),
    ),
    ShieldSpec(
        id="sanctuary_aegis_kite",
        name="Sanctuary Aegis Kite Shield",
        rarity=ItemRarity.SACRED,
        visual_shape="kite",
        emblem="sun",
        base_copper=1050,
        defense_range=(18, 24),
        block_reduction=6,
        weight_label="Heavy",
        trait="Dawnwall Bulwark",
        description=(
            "Sanctified kite shield hammered from sun-gilded mithril plate, turning aside crushing "
            "crypt blows and radiating steady sanctuary warmth."
        ),
        primary_rgb=(244, 214, 118),
        accent_rgb=(252, 246, 224),
        emblem_rgb=(255, 152, 48),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Max HP", 10, 18, "+{v}", 14),
            StatRollSpec("All Wards", 2, 4, "+{v}", 18),
            StatRollSpec("Restorative Grace", 10, 20, "+{v}%", 8),
        ),
        req_level=58,
        req_stats=(("strength", 50),),
    ),
    ShieldSpec(
        id="bulwark_of_the_abyssal_gate",
        name="Bulwark of the Abyssal Gate",
        rarity=ItemRarity.SACRED,
        visual_shape="pavise",
        emblem="star",
        base_copper=1320,
        defense_range=(22, 30),
        block_reduction=8,
        weight_label="Massive",
        trait="Unbreakable Seal",
        description=(
            "Monolithic catacomb siege pavise forged from starless adamant and banded with pale rune-silver, "
            "anchored to withstand the heaviest horrors beneath Crownwatch."
        ),
        primary_rgb=(46, 48, 68),
        accent_rgb=(188, 204, 236),
        emblem_rgb=(162, 110, 255),
        vendor_sold=False,
        bonus_rolls=(
            StatRollSpec("Max HP", 14, 24, "+{v}", 14),
            StatRollSpec("Shadow Ward", 3, 6, "+{v}", 14),
            StatRollSpec("All Wards", 2, 5, "+{v}", 18),
        ),
        req_level=74,
        req_stats=(("strength", 60),),
    ),
)

# Clean up any computed IDs to be literal, readable snake_case constants:
assert len(SHIELD_SPECS) == 22, f"Expected 22 shields, found {len(SHIELD_SPECS)}"

SHIELD_CATALOG: dict[str, CatalogShieldItem] = {spec.id: CatalogShieldItem(spec) for spec in SHIELD_SPECS}
MAGIC_SHIELD_CATALOG: dict[str, CatalogShieldItem] = {
    sid: item for sid, item in SHIELD_CATALOG.items() if item.rarity >= ItemRarity.MAGIC
}
VENDOR_SHIELD_IDS: tuple[str, ...] = tuple(spec.id for spec in SHIELD_SPECS if spec.vendor_sold)
assert len(VENDOR_SHIELD_IDS) == 5, f"Expected 5 vendor shields, found {len(VENDOR_SHIELD_IDS)}"
