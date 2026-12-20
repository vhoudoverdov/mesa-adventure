"""Spec-driven catalog for Daggers, Bows, and Elemental/Tactical Ranged Ammunition tiers.

Fleshes out finesse melee (`dagger`), two-handed archery (`bow`), and progressive ammunition
tiers (`arrows`, `bolts`, `pellets`) sold by merchants and forged via Forgecraft.
"""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import AmmoItem, BowItem, DaggerItem, ItemRarity
from assets.items.rolls import StatRollSpec, apply_tattooed_affixes, compute_rolled_value_copper, roll_stat_specs


# ---------------------------------------------------------------------------
# Daggers (9 new daggers: 4 Common, 3 Magic, 1 Renowned, 1 Sacred)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DaggerSpec:
    id: str
    name: str
    rarity: ItemRarity
    value_copper: int
    min_dmg_range: tuple[int, int]
    max_dmg_range: tuple[int, int]
    reach: float
    cooldown: float
    knockback: float
    dual_wield: bool
    description: str
    blade_rgb: tuple[int, int, int]
    hilt_rgb: tuple[int, int, int]
    elemental_edge: tuple[str, int] | None = None   # e.g. ("Fire", 3)
    stat_specs: tuple[StatRollSpec, ...] = ()
    vendor_sold: bool = True
    set_id: str = ""


class CatalogDaggerItem(DaggerItem):
    """Spec-driven Common or Magic+ Dagger (single-handed finesse or dual-wield pair)."""

    def __init__(self, spec: DaggerSpec) -> None:
        self._spec = spec
        self.blade_rgb = spec.blade_rgb
        self.hilt_rgb = spec.hilt_rgb
        self.vendor_sold = spec.vendor_sold

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def weapon_id(self) -> str:
        return self._spec.id

    @property
    def handedness(self) -> str:
        return "dual_wield" if self._spec.dual_wield else "one_handed"

    @property
    def rarity(self) -> ItemRarity:
        return self._spec.rarity

    @property
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def icon_key(self) -> str:
        return "twin_daggers" if self._spec.dual_wield else "dagger"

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
    def description(self) -> str:
        return self._spec.description

    @property
    def set_id(self) -> str:
        return self._spec.set_id

    @property
    def stats(self) -> dict[str, str]:
        lo = self._spec.min_dmg_range[0]
        hi = self._spec.max_dmg_range[1]
        out: dict[str, str] = {
            "Hands": "Dual-Wield" if self._spec.dual_wield else "One-Handed",
            "Damage": f"{lo}-{hi} Physical",
            "Reach": f"{self._spec.reach:.2f}u Melee",
            "Attack Speed": f"Fast ({self._spec.cooldown:.2f}s)",
            "Scaling": "Finesse (STR or DEX)",
        }
        if self._spec.elemental_edge is not None:
            el, amt = self._spec.elemental_edge
            out[f"{el} Edge"] = f"+{amt} {el} Damage"
        return out

    def to_inventory_item(self, quantity: int = 1, rng=None):
        import random as _random

        if self._spec.rarity == ItemRarity.COMMON:
            return super().to_inventory_item(quantity=quantity, rng=rng)
        r = rng or _random
        mn_lo, mn_hi = self._spec.min_dmg_range
        mx_lo, mx_hi = self._spec.max_dmg_range
        r_mn = r.randint(mn_lo, mn_hi)
        r_mx = max(r_mn + 1, r.randint(mx_lo, mx_hi))
        inv_item = super().to_inventory_item(quantity=1, rng=r)
        inv_item.rolled_min_damage = r_mn
        inv_item.rolled_max_damage = r_mx
        inv_item.stats["Damage"] = f"{r_mn}-{r_mx} Physical"
        if self._spec.stat_specs:
            rolled_s, q01, extra_c = roll_stat_specs(self._spec.stat_specs, rng=r)
            inv_item.stats.update(rolled_s)
            prev_q = float(getattr(inv_item, "roll_quality", -1.0))
            inv_item.roll_quality = q01 if prev_q < 0.0 else 0.5 * (prev_q + q01)
            inv_item.value_copper = compute_rolled_value_copper(
                self._spec.value_copper, self._spec.rarity, inv_item.roll_quality, extra_copper=extra_c,
            )
        return inv_item


DAGGER_SPECS: tuple[DaggerSpec, ...] = (
    DaggerSpec(
        "iron_dirk", "Iron Dirk", ItemRarity.COMMON, 26, (2, 2), (5, 5), 2.15, 0.35, 2.2, False,
        "Straight double-edged iron dirk balanced for quick lunges and off-hand parrying.",
        (178, 186, 198), (118, 86, 56),
    ),
    DaggerSpec(
        "thorn_stiletto", "Thorn Stiletto", ItemRarity.COMMON, 48, (3, 3), (7, 7), 2.20, 0.33, 2.0, False,
        "Slender needle-pointed stiletto forged to slip cleanly between mail links.",
        (166, 178, 188), (82, 108, 66),
    ),
    DaggerSpec(
        "scout_rondel_dagger", "Scout's Rondel Dagger", ItemRarity.COMMON, 78, (4, 4), (9, 9), 2.25, 0.34, 2.4, False,
        "Stiff triangular-bladed rondel with twin brass disk guards favored by ridge scouts.",
        (188, 196, 208), (196, 162, 74),
    ),
    DaggerSpec(
        "steel_twin_knives", "Tempered Twin Knives", ItemRarity.COMMON, 112, (5, 5), (10, 10), 2.25, 0.32, 2.5, True,
        "Matched pair of curved tempered-steel belt knives built for relentless close-quarters flurries.",
        (192, 202, 214), (104, 72, 48),
    ),
    DaggerSpec(
        "frostbite_stiletto", "Frostbite Stiletto", ItemRarity.MAGIC, 195, (5, 7), (10, 13), 2.25, 0.32, 2.3, False,
        "Pale glacial-steel stiletto that trails rime across every quick thrust.",
        (162, 218, 248), (112, 166, 214),
        elemental_edge=("Ice", 2),
        stat_specs=(StatRollSpec("Dexterity", 1, 3, "+{v} Dexterity", 12),),
    ),
    DaggerSpec(
        "ember_kris", "Ember-Edge Kris", ItemRarity.MAGIC, 215, (6, 8), (11, 14), 2.25, 0.33, 2.4, False,
        "Flame-waved forged kris whose bronze-inlaid ripples glow dull orange when swung.",
        (228, 124, 66), (176, 92, 46),
        elemental_edge=("Fire", 2),
        stat_specs=(StatRollSpec("Dexterity", 1, 3, "+{v} Dexterity", 12), StatRollSpec("Swiftness", 3, 6, "+{v}%", 8)),
    ),
    DaggerSpec(
        "gale_twin_dirks", "Gale-Feather Twin Dirks", ItemRarity.MAGIC, 250, (6, 8), (12, 15), 2.30, 0.31, 2.5, True,
        "Feather-light twin dirks etched with wind-spirals that whistle as they cross.",
        (196, 224, 232), (124, 184, 162),
        stat_specs=(StatRollSpec("Dexterity", 2, 4, "+{v} Dexterity", 14), StatRollSpec("Stride", 1, 3, "+{v}%", 8)),
    ),
    DaggerSpec(
        "nightshade_twin_fangs", "Nightshade Twin Fangs", ItemRarity.RENOWNED, 560, (9, 12), (17, 22), 2.30, 0.31, 2.6, True,
        "Curved dark-iron twin daggers grooved along the fuller to carry potent botanical venoms.",
        (82, 114, 86), (138, 76, 156),
        elemental_edge=("Nature", 3),
        stat_specs=(
            StatRollSpec("Dexterity", 3, 6, "+{v} Dexterity", 14),
            StatRollSpec("Swiftness", 5, 10, "+{v}%", 8),
        ),
    ),
    DaggerSpec(
        "starfall_stiletto", "Starfall Stiletto", ItemRarity.SACRED, 920, (13, 16), (23, 29), 2.35, 0.30, 2.7, False,
        "Sacred meteor-iron stiletto whose slender point leaves streaks of astral violet in the air.",
        (144, 134, 218), (246, 206, 86),
        elemental_edge=("Arcane", 4),
        stat_specs=(
            StatRollSpec("Dexterity", 4, 8, "+{v} Dexterity", 14),
            StatRollSpec("Magic", 2, 5, "+{v} Magic", 14),
            StatRollSpec("Swiftness", 8, 14, "+{v}%", 8),
        ),
        vendor_sold=False,
    ),
)

DAGGER_CATALOG: dict[str, CatalogDaggerItem] = {sp.id: CatalogDaggerItem(sp) for sp in DAGGER_SPECS}


# ---------------------------------------------------------------------------
# Bows (10 bows: 4 Common, 3 Magic, 2 Renowned incl. Forestman's Longbow, 1 Sacred)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BowSpec:
    id: str
    name: str
    rarity: ItemRarity
    value_copper: int
    min_dmg_range: tuple[int, int]
    max_dmg_range: tuple[int, int]
    reach: float
    cooldown: float
    knockback: float
    projectile_speed: float
    description: str
    wood_rgb: tuple[int, int, int]
    trim_rgb: tuple[int, int, int]
    stat_specs: tuple[StatRollSpec, ...] = ()
    vendor_sold: bool = True
    set_id: str = ""


class CatalogBowItem(BowItem):
    """Spec-driven two-handed Bow firing Arrows (`ammo_type = 'arrows'`)."""

    def __init__(self, spec: BowSpec) -> None:
        self._spec = spec
        self.wood_rgb = spec.wood_rgb
        self.trim_rgb = spec.trim_rgb
        self.vendor_sold = spec.vendor_sold

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def weapon_id(self) -> str:
        return self._spec.id

    @property
    def rarity(self) -> ItemRarity:
        return self._spec.rarity

    @property
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def icon_key(self) -> str:
        return "bow"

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
    def projectile_speed(self) -> float:
        return self._spec.projectile_speed

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def set_id(self) -> str:
        return self._spec.set_id

    @property
    def stats(self) -> dict[str, str]:
        lo = self._spec.min_dmg_range[0]
        hi = self._spec.max_dmg_range[1]
        return {
            "Hands": "Two-Handed",
            "Damage": f"{lo}-{hi} Physical",
            "Range": f"{self._spec.reach:.1f}u Ranged",
            "Ammo": "Arrows (1 / shot)",
            "Attack Speed": f"Medium ({self._spec.cooldown:.2f}s)",
        }

    def to_inventory_item(self, quantity: int = 1, rng=None):
        import random as _random

        if self._spec.rarity == ItemRarity.COMMON:
            return super().to_inventory_item(quantity=quantity, rng=rng)
        r = rng or _random
        mn_lo, mn_hi = self._spec.min_dmg_range
        mx_lo, mx_hi = self._spec.max_dmg_range
        r_mn = r.randint(mn_lo, mn_hi)
        r_mx = max(r_mn + 1, r.randint(mx_lo, mx_hi))
        inv_item = super().to_inventory_item(quantity=1, rng=r)
        inv_item.rolled_min_damage = r_mn
        inv_item.rolled_max_damage = r_mx
        inv_item.stats["Damage"] = f"{r_mn}-{r_mx} Physical"
        if self._spec.stat_specs:
            rolled_s, q01, extra_c = roll_stat_specs(self._spec.stat_specs, rng=r)
            inv_item.stats.update(rolled_s)
            prev_q = float(getattr(inv_item, "roll_quality", -1.0))
            inv_item.roll_quality = q01 if prev_q < 0.0 else 0.5 * (prev_q + q01)
            inv_item.value_copper = compute_rolled_value_copper(
                self._spec.value_copper, self._spec.rarity, inv_item.roll_quality, extra_copper=extra_c,
            )
        return inv_item


BOW_SPECS: tuple[BowSpec, ...] = (
    BowSpec(
        "ash_shortbow", "Ash Shortbow", ItemRarity.COMMON, 34, (3, 3), (7, 7), 13.5, 0.54, 2.0, 17.5,
        "Supple self-bow of seasoned ashwood strung with waxed linen. Expends 1 Arrow per shot.",
        (164, 122, 74), (112, 84, 52),
    ),
    BowSpec(
        "yew_hunting_bow", "Yew Hunting Bow", ItemRarity.COMMON, 68, (5, 5), (10, 10), 14.5, 0.52, 2.2, 18.5,
        "Stout heartwood-and-sapwood yew bow prized by trail hunters for clean flat shots. Expends 1 Arrow per shot.",
        (144, 88, 48), (196, 168, 96),
    ),
    BowSpec(
        "horn_recurve_bow", "Horn-Backed Recurve Bow", ItemRarity.COMMON, 118, (7, 7), (13, 13), 15.0, 0.49, 2.4, 19.5,
        "Laminated horn-and-sinew recurve bow with reflexed tips that snap arrows downrange. Expends 1 Arrow per shot.",
        (124, 96, 68), (218, 206, 178),
    ),
    BowSpec(
        "heartwood_longbow", "Heartwood War Longbow", ItemRarity.COMMON, 168, (9, 9), (16, 16), 16.0, 0.54, 2.8, 20.5,
        "Tall six-foot war longbow tipped with horn nocks, drawing heavy enough to punch through hide. Expends 1 Arrow per shot.",
        (114, 72, 42), (186, 176, 148),
    ),
    BowSpec(
        "windrunner_recurve", "Windrunner Recurve", ItemRarity.MAGIC, 240, (8, 10), (15, 19), 15.5, 0.47, 2.4, 20.5,
        "Sleek silver-limbed recurve bow whose string hums softly in a tailwind. Expends 1 Arrow per shot.",
        (146, 166, 152), (216, 232, 238),
        stat_specs=(StatRollSpec("Dexterity", 1, 4, "+{v} Dexterity", 14), StatRollSpec("Swiftness", 4, 8, "+{v}%", 8)),
    ),
    BowSpec(
        "frostbough_bow", "Frostbough Longbow", ItemRarity.MAGIC, 285, (9, 12), (17, 21), 16.0, 0.50, 2.6, 20.5,
        "Carved from pale winter-bough timber that chills every nocked arrow along the stave. Expends 1 Arrow per shot.",
        (158, 198, 224), (216, 242, 255),
        stat_specs=(StatRollSpec("Dexterity", 2, 4, "+{v} Dexterity", 14), StatRollSpec("Water Ward", 1, 3, "+{v}", 10)),
    ),
    BowSpec(
        "emberstring_longbow", "Emberstring Longbow", ItemRarity.MAGIC, 310, (10, 13), (18, 23), 16.0, 0.50, 2.7, 21.0,
        "Charred ironwood bow bound in bronze wire that sparks brightly at full draw. Expends 1 Arrow per shot.",
        (118, 56, 42), (242, 166, 68),
        stat_specs=(StatRollSpec("Dexterity", 2, 4, "+{v} Dexterity", 14), StatRollSpec("Fire Ward", 1, 3, "+{v}", 10)),
    ),
    BowSpec(
        "forestmans_longbow", "Forestman's Longbow", ItemRarity.RENOWNED, 540, (11, 14), (21, 26), 16.5, 0.48, 2.8, 21.5,
        "Greenwood yew longbow inlaid with a brass stag crest, carried by the legendary Forestmen of the Deepwood. Expends 1 Arrow per shot.",
        (76, 114, 62), (222, 186, 82),
        stat_specs=(
            StatRollSpec("Dexterity", 3, 6, "+{v} Dexterity", 14),
            StatRollSpec("Coin Find", 8, 16, "+{v}% Coin Find", 8),
        ),
        vendor_sold=True,
        set_id="forestman",
    ),
    BowSpec(
        "stormfeather_warbow", "Stormfeather Warbow", ItemRarity.RENOWNED, 660, (13, 16), (24, 30), 17.0, 0.48, 3.0, 22.0,
        "Laminated ash-and-electrum warbow whose heavy draw sends arrows whistling like gale-force bolts. Expends 1 Arrow per shot.",
        (78, 92, 128), (224, 214, 122),
        stat_specs=(
            StatRollSpec("Dexterity", 3, 6, "+{v} Dexterity", 14),
            StatRollSpec("Swiftness", 6, 12, "+{v}%", 8),
        ),
    ),
    BowSpec(
        "starbow_of_the_zenith", "Starbow of the Zenith", ItemRarity.SACRED, 960, (18, 22), (32, 40), 17.5, 0.46, 3.2, 23.0,
        "Sacred ivory-and-sunmetal greatbow strung with luminous starlight sinew. Expends 1 Arrow per shot.",
        (228, 224, 206), (252, 208, 86),
        stat_specs=(
            StatRollSpec("Dexterity", 5, 9, "+{v} Dexterity", 14),
            StatRollSpec("Swiftness", 8, 15, "+{v}%", 8),
            StatRollSpec("Max HP", 10, 18, "+{v}", 12),
        ),
        vendor_sold=False,
    ),
)

BOW_CATALOG: dict[str, CatalogBowItem] = {sp.id: CatalogBowItem(sp) for sp in BOW_SPECS}


# ---------------------------------------------------------------------------
# Ranged Ammunition Tiers (Physical, Elemental, & Tactical)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AmmoSpec:
    id: str
    name: str
    ammo_type: str                 # "arrows" | "bolts" | "pellets"
    rarity: ItemRarity
    value_copper: int
    ammo_tier: int
    bonus_damage: int
    damage_type: str               # "physical" | "fire" | "ice" | "nature" | "lightning"
    description: str
    projectile_rgb: tuple[int, int, int]
    undead_bonus_damage: int = 0
    armor_pierce: int = 0
    status_effect: str = ""        # "" | "poison" | "slow" | "frailty"
    status_chance: float = 0.0
    vendor_bundle_size: int = 50
    vendor_sold: bool = True


class CatalogAmmoItem(AmmoItem):
    """Spec-driven tiered ranged ammunition (physical, tactical, or elemental)."""

    def __init__(self, spec: AmmoSpec) -> None:
        self._spec = spec
        self.subtype = spec.ammo_type
        self.vendor_sold = spec.vendor_sold

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def ammo_type(self) -> str:
        return self._spec.ammo_type

    @property
    def rarity(self) -> ItemRarity:
        return self._spec.rarity

    @property
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def ammo_tier(self) -> int:
        return self._spec.ammo_tier

    @property
    def bonus_damage(self) -> int:
        return self._spec.bonus_damage

    @property
    def damage_type(self) -> str:
        return self._spec.damage_type

    @property
    def undead_bonus_damage(self) -> int:
        return self._spec.undead_bonus_damage

    @property
    def armor_pierce(self) -> int:
        return self._spec.armor_pierce

    @property
    def status_effect(self) -> str:
        return self._spec.status_effect

    @property
    def status_chance(self) -> float:
        return self._spec.status_chance

    @property
    def projectile_rgb(self) -> tuple[int, int, int]:
        return self._spec.projectile_rgb

    @property
    def vendor_bundle_size(self) -> int:
        return self._spec.vendor_bundle_size

    @property
    def icon_key(self) -> str:
        return self._spec.ammo_type

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        weapon_lbl = {"arrows": "Bow", "bolts": "Crossbow", "pellets": "Slingshot"}.get(
            self._spec.ammo_type, self._spec.ammo_type.title()
        )
        out: dict[str, str] = {
            "Ammo Type": f"{self._spec.ammo_type.title()} ({weapon_lbl})",
            "Tier": f"Tier {self._spec.ammo_tier}",
            "Damage": (
                f"+{self._spec.bonus_damage} {self._spec.damage_type.title()}"
                if self._spec.bonus_damage > 0
                else self._spec.damage_type.title()
            ),
            "Bundle": f"{self._spec.vendor_bundle_size} {self._spec.ammo_type.title()}",
            "Max Stack": "99",
        }
        if self._spec.undead_bonus_damage > 0:
            out["Vs Undead"] = f"+{self._spec.undead_bonus_damage} Bonus Damage"
        if self._spec.armor_pierce > 0:
            out["Armor Pierce"] = f"+{self._spec.armor_pierce} Penetration"
        if self._spec.status_effect and self._spec.status_chance > 0.0:
            pct = int(round(self._spec.status_chance * 100))
            out["On Hit"] = f"{pct}% {self._spec.status_effect.title()}"
        return out


AMMO_SPECS: tuple[AmmoSpec, ...] = (
    # --- Arrows (7 tiers: Common T1 -> Renowned T4) ---
    AmmoSpec(
        "arrows", "Arrows", "arrows", ItemRarity.COMMON, 1, 1, 0, "physical",
        "Goose-fletched ashwood arrows with simple bodkin points. Expended from inventory when firing a Bow.",
        (228, 210, 168),
    ),
    AmmoSpec(
        "steel_broadhead_arrows", "Steel Broadhead Arrows", "arrows", ItemRarity.COMMON, 3, 2, 2, "physical",
        "Heavy tempered-steel broadheads ground to punch cleanly through hide and mail.",
        (206, 214, 224), armor_pierce=1,
    ),
    AmmoSpec(
        "silvered_arrows", "Silvered Arrows", "arrows", ItemRarity.MAGIC, 6, 3, 3, "physical",
        "Fine silver-plated arrowheads prized by catacomb delvers for biting deep into the restless dead.",
        (224, 236, 250), undead_bonus_damage=4,
    ),
    AmmoSpec(
        "ember_arrows", "Ember-Tipped Arrows", "arrows", ItemRarity.MAGIC, 7, 3, 4, "fire",
        "Pitch-and-sunstone-dusted arrowheads that flare into bright flame the instant they leave the bowstring.",
        (255, 146, 58),
    ),
    AmmoSpec(
        "frost_arrows", "Frost-Tipped Arrows", "arrows", ItemRarity.MAGIC, 7, 3, 4, "ice",
        "Quartz-chilled arrowheads trailing biting mist that can slow struck foes.",
        (142, 224, 255), status_effect="slow", status_chance=0.25,
    ),
    AmmoSpec(
        "venom_arrows", "Venom-Barbed Arrows", "arrows", ItemRarity.MAGIC, 7, 3, 3, "nature",
        "Barbed hunting arrows steeped in bog-herb venom that lingers in wounds.",
        (114, 218, 92), status_effect="poison", status_chance=0.35,
    ),
    AmmoSpec(
        "sunstone_piercer_arrows", "Sunstone Piercer Arrows", "arrows", ItemRarity.RENOWNED, 12, 4, 6, "fire",
        "Masterwork sunstone-tipped war arrows forged to cleave heavy armor in a burst of solar fire.",
        (255, 206, 84), armor_pierce=3,
    ),
    # --- Bolts (5 new tiers extending Common T1 'bolts') ---
    AmmoSpec(
        "barbed_bolts", "Barbed Steel Bolts", "bolts", ItemRarity.COMMON, 3, 2, 2, "physical",
        "Heavy forged steel crossbow quarrels with wicked armor-splitting barbs.",
        (198, 206, 218), armor_pierce=2,
    ),
    AmmoSpec(
        "silvered_bolts", "Silvered Bolts", "bolts", ItemRarity.MAGIC, 6, 3, 3, "physical",
        "Silver-jacketed quarrels blessed against the grave, dealing extra harm to Undead.",
        (222, 234, 248), undead_bonus_damage=4,
    ),
    AmmoSpec(
        "ember_bolts", "Ember Bolts", "bolts", ItemRarity.MAGIC, 7, 3, 4, "fire",
        "Incendiary quarrel heads packed with hearth-resin and copper filings.",
        (255, 136, 52),
    ),
    AmmoSpec(
        "voltaic_bolts", "Voltaic Bolts", "bolts", ItemRarity.MAGIC, 7, 3, 4, "lightning",
        "Copper-coiled crystal bolts that snap with crackling lightning on impact.",
        (168, 212, 255),
    ),
    AmmoSpec(
        "sunstone_siege_bolts", "Sunstone Siege Bolts", "bolts", ItemRarity.RENOWNED, 12, 4, 6, "fire",
        "Dense sunstone-cored siege quarrels built to punch through warlord armor.",
        (255, 202, 78), armor_pierce=4,
    ),
    # --- Pellets (3 new tiers extending Common T1 'pellets') ---
    AmmoSpec(
        "iron_shot_pellets", "Iron Shot Pellets", "pellets", ItemRarity.COMMON, 2, 2, 2, "physical",
        "Cast iron sling shot heavier and truer in flight than kiln-fired clay.",
        (164, 172, 184), armor_pierce=1,
    ),
    AmmoSpec(
        "silver_shot_pellets", "Silver Shot Pellets", "pellets", ItemRarity.MAGIC, 5, 3, 3, "physical",
        "Solid silver sling pellets effective against restless undead and spectral foes.",
        (220, 232, 246), undead_bonus_damage=3,
    ),
    AmmoSpec(
        "alchemical_ember_pellets", "Alchemical Ember Pellets", "pellets", ItemRarity.MAGIC, 6, 3, 4, "fire",
        "Clay-shelled ember beads that burst into sparks on impact.",
        (255, 148, 62),
    ),
)

AMMO_CATALOG: dict[str, CatalogAmmoItem] = {sp.id: CatalogAmmoItem(sp) for sp in AMMO_SPECS}

RANGED_DAGGER_CATALOG: dict[str, CatalogDaggerItem | CatalogBowItem | CatalogAmmoItem] = {
    **DAGGER_CATALOG,
    **BOW_CATALOG,
    **AMMO_CATALOG,
}
