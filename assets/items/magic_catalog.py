"""42 Magic & Renowned items (32 Magic + 10 Renowned) across 8 categories with Diablo II-style random rolls.

Categories:
  1. Caster Helmets (4 Magic + 1 Renowned)
  2. Caster Chests  (4 Magic + 1 Renowned)
  3. Magic Staffs   (5 Magic + 2 Renowned) — weighted `SPELL_CATALOG` pools + rolled charge counts (6-24)
  4. Trinkets       (5 Magic + 2 Renowned) — medieval jewelry & incantation charms/necklaces
  5. Fighter Helms  (4 Magic + 1 Renowned)
  6. Fighter Chests (4 Magic + 1 Renowned)
  7. Fighter Pants  (4 Magic + 1 Renowned)
  8. Swords         (2 Magic + 1 Renowned)

Every Magic & Renowned item rolls its numerical stats (and spell/charges for staves) on
`to_inventory_item(rng=...)` and dynamically computes `value_copper` from both its exact
rolled stats and its rarity floor premium.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, replace

from assets.items.armor_catalog import ARMOR_CLASS_LABELS, ARMOR_SLOT_LABELS
from assets.items.base import ArmorItem, ItemRarity, StaffItem, SwordItem, TrinketItem
from assets.items.rolls import (
    SpellPoolEntry,
    StatRollSpec,
    compute_rolled_value_copper,
    pick_weighted_spell,
    roll_stat_specs,
)


# ---------------------------------------------------------------------------
# Magic / Renowned Armor
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MagicArmorSpec:
    id: str
    name: str
    rarity: ItemRarity
    armor_class: str              # "caster" | "fighter"
    armor_slot: str               # "head" | "chest" | "legs"
    subtype: str                  # "caster_helm" | "caster_chest" | "fighter_helm" | "fighter_chest" | "fighter_legs"
    visual_shape: str
    base_copper: int
    defense_range: tuple[int, int]
    weight_label: str
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    bonus_rolls: tuple[StatRollSpec, ...] = ()
    req_level: int = 0
    req_stats: tuple[tuple[str, int], ...] = ()
    vendor_sold: bool = True


class MagicArmorItem(ArmorItem):
    """Magic or Renowned `ArmorItem` with randomized defense & bonus stats and dynamic appraisal."""

    def __init__(self, spec: MagicArmorSpec) -> None:
        self._spec = spec
        self.subtype = spec.subtype
        self.armor_slot = spec.armor_slot
        self.armor_class = spec.armor_class
        self.visual_shape = spec.visual_shape
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.vendor_sold = spec.vendor_sold

    @property
    def requirements(self) -> tuple[int, dict[str, int]] | None:
        if self._spec.req_level > 0:
            return self._spec.req_level, dict(self._spec.req_stats)
        return None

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
    def defense(self) -> int:
        lo, hi = self._spec.defense_range
        return (lo + hi) // 2

    @property
    def icon_key(self) -> str:
        return f"armor_{self._spec.armor_class}_{self._spec.armor_slot}"

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        slot_lbl = ARMOR_SLOT_LABELS.get(self._spec.armor_slot, "Armor")
        cls_lbl = ARMOR_CLASS_LABELS.get(self._spec.armor_class, "Fighter (Metal)")
        lo, hi = self._spec.defense_range
        out: dict[str, str] = {
            "Slot": slot_lbl,
            "Class": cls_lbl,
            "Armor": f"+{lo}-{hi} Physical" if lo != hi else f"+{lo} Physical",
            "Weight": self._spec.weight_label,
        }
        for sp in self._spec.bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng: random.Random | None = None):
        r = rng or random
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        d_lo, d_hi = self._spec.defense_range
        rolled_def = r.randint(d_lo, max(d_lo, d_hi))
        def_q = 1.0 if d_hi <= d_lo else (rolled_def - d_lo) / float(d_hi - d_lo)
        inv_item.stats["Armor"] = f"+{rolled_def} Physical"

        rolled_bonuses, bonus_q, extra_c = roll_stat_specs(self._spec.bonus_rolls, rng=r)
        for k, v in rolled_bonuses.items():
            inv_item.stats[k] = v

        n_terms = 1 + (1 if self._spec.bonus_rolls else 0)
        avg_q = (def_q + (bonus_q if self._spec.bonus_rolls else 0.0)) / float(n_terms)
        def_extra = (rolled_def - d_lo) * 10
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._spec.base_copper,
            self._spec.rarity,
            avg_q,
            extra_copper=extra_c + def_extra,
        )
        return inv_item


# ---------------------------------------------------------------------------
# Magic / Renowned Staffs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MagicStaffSpec:
    id: str
    name: str
    rarity: ItemRarity
    base_copper: int
    charges_range: tuple[int, int]
    spell_pool: tuple[SpellPoolEntry, ...]
    charge_regen_seconds: float
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    crystal_rgb: tuple[int, int, int]
    bonus_rolls: tuple[StatRollSpec, ...] = ()
    base_weapon: str = "Staff"
    req_level: int = 0
    req_stats: tuple[tuple[str, int], ...] = ()
    vendor_sold: bool = True


class MagicStaffItem(StaffItem):
    """Magic or Renowned `StaffItem` rolling its spell from `SPELL_CATALOG` and charge count (6-24)."""

    def __init__(self, spec: MagicStaffSpec) -> None:
        self._spec = spec
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.crystal_rgb = spec.crystal_rgb
        self.vendor_sold = spec.vendor_sold

    @property
    def requirements(self) -> tuple[int, dict[str, int]] | None:
        if self._spec.req_level > 0:
            return self._spec.req_level, dict(self._spec.req_stats)
        return None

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
    def icon_key(self) -> str:
        return f"{self._spec.id}_stave" if not self._spec.id.endswith(("_staff", "_stave")) else self._spec.id

    @property
    def spell_id(self) -> str | None:
        return self._spec.spell_pool[0].spell_id if self._spec.spell_pool else None

    @property
    def spell_pool(self) -> tuple[SpellPoolEntry, ...]:
        return self._spec.spell_pool

    @property
    def max_charges(self) -> int:
        lo, hi = self._spec.charges_range
        return (lo + hi) // 2

    @property
    def charge_regen_seconds(self) -> float:
        return self._spec.charge_regen_seconds

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        from assets.magic import SPELL_CATALOG

        lo, hi = self._spec.charges_range
        sp_names = [SPELL_CATALOG[e.spell_id].name for e in self._spec.spell_pool[:2] if e.spell_id in SPELL_CATALOG]
        spell_summary = " / ".join(sp_names) if sp_names else (self.spell_id or "Arcane")
        if len(self._spec.spell_pool) > 2:
            spell_summary += " (+Rare)"
        out: dict[str, str] = {
            "Hands": "One-Handed",
            "Base Weapon": self._spec.base_weapon,
            "Spell Pool": spell_summary,
            "Charges": f"{lo}-{hi}",
            "Melee Fallback": {"Wand": "1-3", "Divining Rod": "3-6", "Blasting Rod": "4-8"}.get(self._spec.base_weapon, "2-5") + " Bludgeoning",
        }
        for sp in self._spec.bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng: random.Random | None = None):
        from assets.magic import SPELL_CATALOG

        r = rng or random
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        picked = pick_weighted_spell(self._spec.spell_pool, rng=r)
        c_lo, c_hi = self._spec.charges_range
        rolled_charges = max(6, min(24, r.randint(c_lo, max(c_lo, c_hi))))
        chg_q = 1.0 if c_hi <= c_lo else (rolled_charges - c_lo) / float(c_hi - c_lo)

        inv_item.spell_id = picked.spell_id
        inv_item.max_charges = rolled_charges
        inv_item.charges = rolled_charges
        spell_obj = SPELL_CATALOG.get(picked.spell_id)
        spell_label = spell_obj.name if spell_obj is not None else picked.spell_id
        inv_item.stats.pop("Spell Pool", None)
        inv_item.stats["Spell"] = spell_label
        inv_item.sync_charge_stat()

        rolled_bonuses, bonus_q, extra_c = roll_stat_specs(self._spec.bonus_rolls, rng=r)
        for k, v in rolled_bonuses.items():
            inv_item.stats[k] = v

        n_terms = 1 + (1 if self._spec.bonus_rolls else 0)
        avg_q = (chg_q + (bonus_q if self._spec.bonus_rolls else 0.0)) / float(n_terms)
        chg_extra = (rolled_charges - c_lo) * 4 + int(picked.value_bonus_copper)
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._spec.base_copper,
            self._spec.rarity,
            avg_q,
            extra_copper=extra_c + chg_extra,
        )
        return inv_item


# ---------------------------------------------------------------------------
# Magic / Renowned Trinkets
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MagicTrinketSpec:
    id: str
    name: str
    rarity: ItemRarity
    subtype: str                  # "necklace" | "charm"
    visual_shape: str
    base_copper: int
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    bonus_rolls: tuple[StatRollSpec, ...]
    req_level: int = 0
    req_stats: tuple[tuple[str, int], ...] = ()
    vendor_sold: bool = True
    spell_pool: tuple[SpellPoolEntry, ...] = ()


class MagicTrinketItem(TrinketItem):
    """Magic or Renowned `TrinketItem` with rolled enchantment stats and dynamic pricing."""

    def __init__(self, spec: MagicTrinketSpec) -> None:
        self._spec = spec
        self.subtype = spec.subtype
        self.trinket_slot = "charm" if spec.subtype == "instrument" else spec.subtype
        self.visual_shape = spec.visual_shape
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        self.vendor_sold = spec.vendor_sold

    @property
    def spell_id(self) -> str | None:
        return self._spec.spell_pool[0].spell_id if self._spec.spell_pool else None

    @property
    def spell_pool(self) -> tuple[SpellPoolEntry, ...]:
        return self._spec.spell_pool

    @property
    def requirements(self) -> tuple[int, dict[str, int]] | None:
        if self._spec.req_level > 0:
            return self._spec.req_level, dict(self._spec.req_stats)
        return None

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
    def icon_key(self) -> str:
        return f"trinket_{self._spec.subtype}"

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        if self._spec.subtype == "instrument":
            slot_lbl = "Musical Instrument (Charm Slot)"
        elif self._spec.subtype == "necklace":
            slot_lbl = "Necklace (Amulet)"
        else:
            slot_lbl = "Charm (Pocket)"
        out: dict[str, str] = {
            "Slot": slot_lbl,
        }
        if self._spec.subtype == "instrument":
            out["Class"] = "Bard Only"
        if self._spec.spell_pool:
            from assets.magic.spells import SPELL_CATALOG
            sp_names = [SPELL_CATALOG[e.spell_id].name for e in self._spec.spell_pool if e.spell_id in SPELL_CATALOG]
            if sp_names:
                out["Song"] = " / ".join(sp_names)
        for sp in self._spec.bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng: random.Random | None = None):
        r = rng or random
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        rolled_bonuses, avg_q, extra_c = roll_stat_specs(self._spec.bonus_rolls, rng=r)
        for k, v in rolled_bonuses.items():
            inv_item.stats[k] = v
        if self._spec.spell_pool:
            from assets.magic.spells import SPELL_CATALOG
            picked = pick_weighted_spell(self._spec.spell_pool, rng=r)
            inv_item.spell_id = picked.spell_id
            sp_obj = SPELL_CATALOG.get(picked.spell_id)
            if sp_obj is not None:
                inv_item.stats["Song"] = sp_obj.name
            extra_c += int(picked.value_bonus_copper)
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._spec.base_copper,
            self._spec.rarity,
            avg_q,
            extra_copper=extra_c,
        )
        return inv_item


# ---------------------------------------------------------------------------
# Magic / Renowned Swords
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MagicSwordSpec:
    id: str
    name: str
    rarity: ItemRarity
    icon_key: str
    base_copper: int
    min_dmg_range: tuple[int, int]
    max_dmg_range: tuple[int, int]
    reach: float
    cooldown: float
    knockback: float
    two_handed: bool
    style: str
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    bonus_rolls: tuple[StatRollSpec, ...] = ()


class MagicSwordItem(SwordItem):
    """Magic or Renowned `SwordItem` with rolled damage range, bonus affixes, and dynamic pricing."""

    def __init__(self, spec: MagicSwordSpec) -> None:
        self._spec = spec
        self.reach = spec.reach
        self.cooldown = spec.cooldown
        self.knockback = spec.knockback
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
        return self._spec.rarity

    @property
    def handedness(self) -> str:
        return "two_handed" if self._spec.two_handed else "one_handed"

    @property
    def value_copper(self) -> int:
        return self._spec.base_copper

    @property
    def icon_key(self) -> str:
        return self._spec.icon_key

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def stats(self) -> dict[str, str]:
        mn_lo, mn_hi = self._spec.min_dmg_range
        mx_lo, mx_hi = self._spec.max_dmg_range
        out: dict[str, str] = {
            "Hands": "Two-Handed" if self._spec.two_handed else "One-Handed",
            "Damage": f"{mn_lo}..{mn_hi} - {mx_lo}..{mx_hi} Arcane Edge",
            "Reach": f"{self._spec.reach:.1f}u Melee",
            "Style": self._spec.style,
        }
        for sp in self._spec.bonus_rolls:
            out[sp.label] = f"{sp.fmt.format(v=sp.min_val)} to {sp.fmt.format(v=sp.max_val)}"
        return out

    def to_inventory_item(self, quantity: int = 1, rng: random.Random | None = None):
        r = rng or random
        inv_item = super().to_inventory_item(quantity=quantity, rng=r)
        mn_lo, mn_hi = self._spec.min_dmg_range
        mx_lo, mx_hi = self._spec.max_dmg_range
        r_min = r.randint(mn_lo, max(mn_lo, mn_hi))
        r_max = max(r_min + 1, r.randint(mx_lo, max(mx_lo, mx_hi)))
        q_min = 1.0 if mn_hi <= mn_lo else (r_min - mn_lo) / float(mn_hi - mn_lo)
        q_max = 1.0 if mx_hi <= mx_lo else (r_max - mx_lo) / float(mx_hi - mx_lo)
        dmg_q = 0.5 * (q_min + q_max)

        inv_item.rolled_min_damage = r_min
        inv_item.rolled_max_damage = r_max
        inv_item.stats["Damage"] = f"{r_min}-{r_max} Arcane Edge"

        rolled_bonuses, bonus_q, extra_c = roll_stat_specs(self._spec.bonus_rolls, rng=r)
        for k, v in rolled_bonuses.items():
            inv_item.stats[k] = v

        n_terms = 1 + (1 if self._spec.bonus_rolls else 0)
        avg_q = (dmg_q + (bonus_q if self._spec.bonus_rolls else 0.0)) / float(n_terms)
        dmg_extra = ((r_min - mn_lo) + (r_max - mx_lo)) * 12
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            self._spec.base_copper,
            self._spec.rarity,
            avg_q,
            extra_copper=extra_c + dmg_extra,
        )
        return inv_item


# ===========================================================================
# 1-2 & 5-7: MAGIC & RENOWNED ARMOR SPECS (25 items: 20 Magic + 5 Renowned)
# ===========================================================================

MAGIC_ARMOR_SPECS: tuple[MagicArmorSpec, ...] = (
    # --- CASTER HELMETS (4 Magic + 1 Renowned) ---
    MagicArmorSpec(
        "vesper_chant_hood", "Vesper-Chant Hood", ItemRarity.MAGIC, "caster", "head", "caster_helm", "hood",
        135, (3, 5), "Featherlight",
        "Indigo-dyed wool hood stitched along the brow with silvered vesper-verses that calm the mind.",
        (48, 56, 128), (192, 214, 246),
        (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6), StatRollSpec("Shadow Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "cantors_silver_circlet", "Cantor's Silver Circlet", ItemRarity.MAGIC, "caster", "head", "caster_helm", "circlet",
        155, (3, 5), "Featherlight",
        "Hammered silver browband chased with musical neumes that steady spoken incantations.",
        (198, 212, 232), (92, 186, 248),
        (StatRollSpec("Charge Efficiency", 3, 8, "+{v}%", 9), StatRollSpec("Max HP", 1, 3, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "benediction_mitre", "Benediction Mitre", ItemRarity.MAGIC, "caster", "head", "caster_helm", "mitre",
        175, (4, 6), "Light",
        "Twin-peaked ivory silk mitre embroidered with gilded lappets and protective sanctuary sigils.",
        (232, 224, 206), (232, 188, 72),
        (StatRollSpec("Restorative Grace", 6, 14, "+{v}%", 6), StatRollSpec("Fire Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "star_stitched_chaperon", "Star-Stitched Chaperon", ItemRarity.MAGIC, "caster", "head", "caster_helm", "chaperon",
        165, (4, 6), "Light",
        "Deep violet velvet chaperon threaded with tiny gold star-knots that glimmer in dim tomb corridors.",
        (92, 46, 134), (244, 202, 82),
        (StatRollSpec("Water Resistance", 1, 3, "+{v}", 10),),
    ),
    MagicArmorSpec(
        "diadem_of_the_seven_litanies", "Diadem of the Seven Litanies", ItemRarity.RENOWNED, "caster", "head", "caster_helm", "tiara",
        340, (6, 9), "Featherlight",
        "Crystalline silver-and-gold tiara set with seven cabochon sapphire beads, each bound to a forgotten protective litany.",
        (224, 234, 248), (168, 108, 255),
        (
            StatRollSpec("Spell Focus", 10, 20, "+{v}", 8),
            StatRollSpec("Max HP", 3, 6, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
        ),
    ),

    # --- CASTER CHESTS (4 Magic + 1 Renowned) ---
    MagicArmorSpec(
        "lorica_woven_robe", "Lorica-Woven Robe", ItemRarity.MAGIC, "caster", "chest", "caster_chest", "robe",
        165, (4, 6), "Light",
        "Heavy cobalt linen robe whose hem and stole are woven with traditional protective lorica invocations.",
        (44, 78, 148), (218, 184, 82),
        (StatRollSpec("Max HP", 2, 4, "+{v}", 12), StatRollSpec("Shadow Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "canticles_vestment", "Vestment of Canticles", ItemRarity.MAGIC, "caster", "chest", "caster_chest", "vestment",
        185, (4, 7), "Light",
        "Ceremonial burgundy-and-gold brocade vestment that hums faintly whenever a stave is drawn.",
        (134, 38, 62), (236, 194, 76),
        (StatRollSpec("Charge Efficiency", 4, 9, "+{v}%", 9), StatRollSpec("Fire Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "ward_stitched_cassock", "Ward-Stitched Cassock", ItemRarity.MAGIC, "caster", "chest", "caster_chest", "cassock",
        175, (4, 7), "Light",
        "Tailored slate-teal cassock lined with knotted protective threads to blunt hostile bolts.",
        (38, 96, 114), (196, 214, 232),
        (StatRollSpec("Water Resistance", 2, 4, "+{v}", 10), StatRollSpec("Spell Focus", 5, 12, "+{v}", 6)),
    ),
    MagicArmorSpec(
        "astral_thread_mantle", "Astral-Thread Mantle", ItemRarity.MAGIC, "caster", "chest", "caster_chest", "mantle",
        195, (5, 7), "Light",
        "Midnight-indigo shoulder mantle shot through with pale silver-cyan filaments that shimmer like constellations.",
        (36, 42, 96), (112, 214, 255),
        (StatRollSpec("Spell Focus", 6, 14, "+{v}", 6), StatRollSpec("Max HP", 2, 5, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "shroud_of_the_first_cantor", "Shroud of the First Cantor", ItemRarity.RENOWNED, "caster", "chest", "caster_chest", "shroud",
        380, (7, 10), "Featherlight",
        "Luminous plum-and-ivory ritual shroud woven for the earliest archive cantors, turning aside both steel and hex.",
        (82, 42, 124), (246, 212, 92),
        (
            StatRollSpec("Max HP", 4, 8, "+{v}", 14),
            StatRollSpec("Spell Focus", 12, 22, "+{v}", 8),
            StatRollSpec("All Resistances", 2, 5, "+{v}", 16),
        ),
    ),

    # --- FIGHTER HELMS (4 Magic + 1 Renowned) ---
    # --- BARD-THEMED LEATHER GEAR (3 Magic + 1 Renowned; wearable by anyone meeting stats) ---
    MagicArmorSpec(
        "feathered_minstrel_cap", "Feathered Minstrel Cap", ItemRarity.MAGIC, "leather", "head", "leather_helm", "huntsman_cap",
        115, (5, 7), "Featherlight",
        "Forest-green suede cap pinned with a bright gilded feather, favored by quick-witted minstrels and woodland scouts alike.",
        (48, 118, 62), (236, 196, 74),
        (StatRollSpec("Swiftness", 1, 2, "+{v}%", 18), StatRollSpec("Coin Find", 3, 7, "+{v}%", 8)),
    ),
    MagicArmorSpec(
        "troubadours_brigandine", "Troubadour's Brigandine", ItemRarity.MAGIC, "leather", "chest", "leather_chest", "tunic",
        140, (6, 9), "Light",
        "Supple woodland-leather tunic trimmed in crimson and brass lacing, hiding thin flexible lames beneath a performer's cut.",
        (56, 112, 64), (178, 52, 58),
        (StatRollSpec("Max HP", 3, 6, "+{v}", 12), StatRollSpec("Stride", 1, 1, "+{v}%", 24), StatRollSpec("All Resistances", 1, 2, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "merry_outlaws_hose", "Merry Outlaw's Hose", ItemRarity.MAGIC, "leather", "legs", "leather_legs", "leggings",
        120, (5, 7), "Featherlight",
        "Tailored soft-leather breeches reinforced at the knee with stitched suede panels for vaulting tavern railings and forest boughs.",
        (62, 104, 58), (186, 146, 86),
        (StatRollSpec("Stride", 1, 1, "+{v}%", 24), StatRollSpec("Swiftness", 1, 2, "+{v}%", 18)),
    ),
    MagicArmorSpec(
        "silver_tongued_doublet", "Silver-Tongued Doublet", ItemRarity.RENOWNED, "leather", "chest", "leather_chest", "doublet",
        340, (9, 12), "Light",
        "Emerald-dyed calfskin doublet piped with spun silver thread and concealed mail gussets, worn by celebrated wandering bards.",
        (36, 128, 84), (232, 212, 112),
        (
            StatRollSpec("Max HP", 5, 10, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 3, "+{v}", 16),
            StatRollSpec("Swiftness", 2, 3, "+{v}%", 24),
            StatRollSpec("Coin Find", 5, 11, "+{v}%", 9),
        ),
        req_level=14,
    ),
    MagicArmorSpec(
        "rune_etched_barbute", "Rune-Etched Barbute", ItemRarity.MAGIC, "fighter", "head", "fighter_helm", "barbute",
        180, (10, 13), "Medium-Heavy",
        "Polished visorless barbute etched along the T-opening with protective iron-smith runes.",
        (166, 182, 206), (96, 178, 255),
        (StatRollSpec("Max HP", 2, 4, "+{v}", 12), StatRollSpec("Fire Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "gilded_oath_bascinet", "Gilded Oath Bascinet", ItemRarity.MAGIC, "fighter", "head", "fighter_helm", "bascinet",
        195, (11, 14), "Medium-Heavy",
        "Pointed steel bascinet ringed with a brass-linked aventail blessed against tomb curses.",
        (178, 188, 204), (232, 192, 76),
        (StatRollSpec("Shadow Resistance", 2, 4, "+{v}", 10),),
    ),
    MagicArmorSpec(
        "storm_crested_sallet", "Storm-Crested Sallet", ItemRarity.MAGIC, "fighter", "head", "fighter_helm", "sallet",
        215, (11, 15), "Medium-Heavy",
        "Blue-tempered steel sallet with a sweeping neck tail inlaid with pale lightning-silver scrollwork.",
        (134, 156, 192), (168, 228, 255),
        (StatRollSpec("Water Resistance", 2, 4, "+{v}", 10), StatRollSpec("Max HP", 2, 5, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "ward_riveted_great_helm", "Ward-Riveted Great Helm", ItemRarity.MAGIC, "fighter", "head", "fighter_helm", "great_helm",
        235, (12, 16), "Heavy",
        "Barrel-crowned steel great helm pinned with bronze ward-rivets that ring softly when struck.",
        (184, 194, 210), (224, 176, 68),
        (StatRollSpec("Max HP", 3, 6, "+{v}", 12),),
    ),
    MagicArmorSpec(
        "armet_of_unbroken_valor", "Armet of Unbroken Valor", ItemRarity.RENOWNED, "fighter", "head", "fighter_helm", "armet",
        420, (15, 19), "Heavy",
        "Masterwork hinged steel armet chased in royal violet enamel and gold filigree, forged to endure siege and sorcery alike.",
        (198, 208, 226), (186, 112, 255),
        (
            StatRollSpec("Max HP", 5, 9, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
        ),
    ),

    # --- FIGHTER CHESTS (4 Magic + 1 Renowned) ---
    MagicArmorSpec(
        "sigil_linked_hauberk", "Sigil-Linked Hauberk", ItemRarity.MAGIC, "fighter", "chest", "fighter_chest", "hauberk",
        210, (13, 16), "Medium-Heavy",
        "Riveted steel hauberk whose collar links are stamped with tiny protective vows against ambush.",
        (154, 166, 186), (214, 178, 76),
        (StatRollSpec("Max HP", 3, 5, "+{v}", 12), StatRollSpec("Shadow Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "ember_tempered_breastplate", "Ember-Tempered Breastplate", ItemRarity.MAGIC, "fighter", "chest", "fighter_chest", "breastplate",
        245, (15, 18), "Heavy",
        "Darkened volcanic-quenched steel breastplate radiating faint hearth-warmth along its bronze trim.",
        (118, 108, 124), (242, 134, 54),
        (StatRollSpec("Fire Resistance", 2, 5, "+{v}", 12), StatRollSpec("Max HP", 3, 6, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "ward_fluted_cuirass", "Ward-Fluted Cuirass", ItemRarity.MAGIC, "fighter", "chest", "fighter_chest", "gothic_plate",
        280, (16, 20), "Heavy",
        "Ribbed Gothic-profile steel cuirass whose radiating flutes channel glancing blows and stray hexes away.",
        (182, 194, 214), (108, 198, 255),
        (StatRollSpec("Water Resistance", 2, 4, "+{v}", 10),),
    ),
    MagicArmorSpec(
        "sun_gilded_coat_of_plates", "Sun-Gilded Coat of Plates", ItemRarity.MAGIC, "fighter", "chest", "fighter_chest", "coat_of_plates",
        265, (15, 19), "Heavy",
        "Crimson wool surcoat concealing riveted steel lames fastened with gilded sunburst studs.",
        (158, 42, 46), (242, 196, 72),
        (StatRollSpec("Max HP", 3, 7, "+{v}", 12), StatRollSpec("Fire Resistance", 2, 4, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "aegis_plate_of_the_bastion", "Aegis Plate of the Bastion", ItemRarity.RENOWNED, "fighter", "chest", "fighter_chest", "maximilian_plate",
        480, (19, 24), "Very Heavy",
        "Full-fluted ceremonial war harness inlaid with gold roping and arcane wards, built to hold a breach alone.",
        (206, 216, 234), (242, 198, 72),
        (
            StatRollSpec("Max HP", 6, 11, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 5, "+{v}", 16),
        ),
    ),

    # --- FIGHTER PANTS / LEGS (4 Magic + 1 Renowned) ---
    MagicArmorSpec(
        "spell_riveted_chausses", "Spell-Riveted Chausses", ItemRarity.MAGIC, "fighter", "legs", "fighter_legs", "mail_chausses",
        165, (10, 13), "Medium",
        "Supple steel mail leggings woven with silvered knee-rings that lighten a long march.",
        (152, 164, 184), (118, 204, 255),
        (StatRollSpec("Stride", 1, 1, "+{v}%", 24), StatRollSpec("Max HP", 2, 4, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "strider_hinged_greaves", "Strider's Hinged Greaves", ItemRarity.MAGIC, "fighter", "legs", "fighter_legs", "hinged_greaves",
        190, (11, 14), "Medium-Heavy",
        "Anatomical hinged steel greaves inscribed along the calves with wind-lightening runes.",
        (170, 182, 200), (226, 188, 78),
        (StatRollSpec("Stride", 1, 1, "+{v}%", 24), StatRollSpec("Water Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "iron_vow_poleyn_leggings", "Iron-Vow Poleyn Leggings", ItemRarity.MAGIC, "fighter", "legs", "fighter_legs", "poleyn_legs",
        215, (12, 15), "Heavy",
        "Winged steel poleyn leg armor tempered with hearth-oaths to resist knockback and sweep attacks.",
        (178, 188, 206), (218, 174, 72),
        (StatRollSpec("Max HP", 2, 5, "+{v}", 12),),
    ),
    MagicArmorSpec(
        "ward_etched_tasset_cuisses", "Ward-Etched Tasset Cuisses", ItemRarity.MAGIC, "fighter", "legs", "fighter_legs", "tasset_cuisses",
        240, (13, 16), "Heavy",
        "Articulated thigh plates suspended from engraved hip tassets that shed frost and shadow alike.",
        (184, 196, 214), (168, 118, 248),
        (StatRollSpec("Shadow Resistance", 2, 4, "+{v}", 10), StatRollSpec("Max HP", 3, 5, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "greaves_of_the_unyielding_stride", "Greaves of the Unyielding Stride", ItemRarity.RENOWNED, "fighter", "legs", "fighter_legs", "maximilian_legs",
        410, (16, 20), "Very Heavy",
        "Full-fluted articulated steel leg harness gilded at every knee-wing, carrying its wearer steadily through any storm.",
        (204, 214, 232), (242, 196, 72),
        (
            StatRollSpec("Max HP", 4, 8, "+{v}", 14),
            StatRollSpec("Stride", 1, 1, "+{v}%", 24),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
        ),
    ),
    # --- CASTER PANTS / LEGS (3 Magic + 2 Renowned + 1 Sacred) ---
    MagicArmorSpec(
        "runethread_hose", "Runethread Hose", ItemRarity.MAGIC, "caster", "legs", "caster_legs", "hose",
        130, (3, 5), "Featherlight",
        "Indigo cloth hose stitched with pale rune-thread that steadies a caster's stance mid-incantation.",
        (74, 96, 154), (134, 208, 255),
        (StatRollSpec("Magic", 1, 3, "+{v} Magic", 14), StatRollSpec("Charge Refresh", 4, 8, "+{v}%", 12)),
    ),
    MagicArmorSpec(
        "starlit_silk_leggings", "Starlit Silk Leggings", ItemRarity.MAGIC, "caster", "legs", "caster_legs", "silk_legs",
        160, (4, 6), "Featherlight",
        "Midnight-blue silk leggings speckled with silvered thread that shimmer softly beneath moonlight.",
        (56, 72, 134), (218, 228, 252),
        (StatRollSpec("Spell Focus", 6, 12, "+{v}", 9), StatRollSpec("Shadow Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicArmorSpec(
        "emberweave_trousers", "Emberweave Trousers", ItemRarity.MAGIC, "caster", "legs", "caster_legs", "trousers",
        185, (4, 7), "Light",
        "Crimson-dyed wool trousers spun with salamander-ash thread that turn aside scorching blasts.",
        (146, 52, 46), (246, 174, 68),
        (StatRollSpec("Fire Resistance", 2, 4, "+{v}", 10), StatRollSpec("Max HP", 2, 5, "+{v}", 12)),
    ),
    MagicArmorSpec(
        "astral_pleated_chausses", "Astral Pleated Chausses", ItemRarity.RENOWNED, "caster", "legs", "caster_legs", "pleated_legs",
        380, (6, 9), "Featherlight",
        "Deep violet pleated chausses sewn with star-metal clasps that hum softly as staves draw ambient mana.",
        (86, 58, 146), (236, 198, 92),
        (
            StatRollSpec("Magic", 3, 6, "+{v} Magic", 14),
            StatRollSpec("Spell Focus", 10, 18, "+{v}", 9),
            StatRollSpec("Charge Refresh", 7, 12, "+{v}%", 12),
        ),
    ),
    MagicArmorSpec(
        "tidebinder_brocade_leggings", "Tidebinder Brocade Leggings", ItemRarity.RENOWNED, "caster", "legs", "caster_legs", "brocade_legs",
        420, (7, 10), "Light",
        "Sea-teal brocade leggings lined with pearl-weave silk, granting calm footing in flooded vaults.",
        (46, 118, 132), (166, 232, 248),
        (
            StatRollSpec("Magic", 3, 6, "+{v} Magic", 14),
            StatRollSpec("Water Resistance", 2, 5, "+{v}", 12),
            StatRollSpec("Stride", 1, 1, "+{v}%", 24),
        ),
    ),
    MagicArmorSpec(
        "constellation_silk_chausses", "Constellation Silk Chausses", ItemRarity.SACRED, "caster", "legs", "caster_legs", "brocade_legs",
        860, (9, 13), "Featherlight",
        "Sacred midnight-velvet chausses traced with living star-lines that bend hostile magic aside.",
        (42, 44, 96), (252, 214, 98),
        (
            StatRollSpec("Magic", 5, 9, "+{v} Magic", 14),
            StatRollSpec("Spell Focus", 15, 25, "+{v}", 10),
            StatRollSpec("All Resistances", 3, 6, "+{v}", 16),
        ),
        vendor_sold=False,
    ),
    # --- Tier V-VI High-Level Renowned Masterworks (L32-L48, vendor-sold gold sinks) ---
    MagicArmorSpec(
        "cathedral_warden_armet", "Cathedral Warden's Armet", ItemRarity.RENOWNED, "fighter", "head", "fighter_helm", "armet",
        580, (14, 18), "Heavy",
        "High-crested steel armet etched with spire wards and lined in quilted crimson velvet for veteran bastion captains.",
        (196, 206, 224), (240, 192, 74),
        (
            StatRollSpec("Max HP", 7, 13, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
        ),
        req_level=32, req_stats=(("strength", 34),), vendor_sold=True,
    ),
    MagicArmorSpec(
        "catacomb_marshal_cuirass", "Catacomb Marshal's Cuirass", ItemRarity.RENOWNED, "fighter", "chest", "fighter_chest", "gothic_plate",
        740, (19, 24), "Very Heavy",
        "Fluted heavy breastplate reinforced with electrum ribs to withstand bone-crushing blows in the lower vaults.",
        (164, 176, 198), (246, 202, 82),
        (
            StatRollSpec("Max HP", 10, 18, "+{v}", 14),
            StatRollSpec("Shadow Resistance", 2, 5, "+{v}", 12),
        ),
        req_level=44, req_stats=(("strength", 42),), vendor_sold=True,
    ),
    MagicArmorSpec(
        "duskstalker_brigandine_hood", "Duskstalker's Brigandine Hood", ItemRarity.RENOWNED, "leather", "head", "leather_helm", "brigandine_cap",
        560, (10, 13), "Light",
        "Supple dusk-leather hood lined internally with overlapping blued-steel lames for silent veteran scouts.",
        (54, 48, 66), (206, 172, 92),
        (
            StatRollSpec("Swiftness", 2, 4, "+{v}%", 24),
            StatRollSpec("Max HP", 6, 11, "+{v}", 14),
        ),
        req_level=34, req_stats=(("dexterity", 35),), vendor_sold=True,
    ),
    MagicArmorSpec(
        "shadowweave_brigandine_coat", "Shadowweave Brigandine Coat", ItemRarity.RENOWNED, "leather", "chest", "leather_chest", "brigandine",
        710, (14, 19), "Medium",
        "Tailored midnight brigandine studded in muted silver rivets that flex noiselessly during rapid dual-blade lunges.",
        (44, 42, 58), (196, 204, 226),
        (
            StatRollSpec("Max HP", 8, 15, "+{v}", 14),
            StatRollSpec("Stride", 1, 1, "+{v}%", 24),
            StatRollSpec("Shadow Resistance", 2, 4, "+{v}", 12),
        ),
        req_level=46, req_stats=(("dexterity", 43),), vendor_sold=True,
    ),
    MagicArmorSpec(
        "astral_archivist_mitre", "Astral Archivist's Mitre", ItemRarity.RENOWNED, "caster", "head", "caster_helm", "mitre",
        570, (7, 10), "Featherlight",
        "Ceremonial indigo mitre embroidered with silver astrolabe arcs that steady complex incantations under fire.",
        (56, 62, 126), (244, 208, 96),
        (
            StatRollSpec("Spell Focus", 10, 18, "+{v}", 8),
            StatRollSpec("Charge Refresh", 5, 11, "+{v}%", 10),
        ),
        req_level=36, req_stats=(("magic", 36),), vendor_sold=True,
    ),
    MagicArmorSpec(
        "voidspun_cantor_vestment", "Voidspun Cantor's Vestment", ItemRarity.RENOWNED, "caster", "chest", "caster_chest", "mantle",
        720, (11, 15), "Light",
        "Deep plum sanctuary vestment woven with star-metal thread that drinks stray elemental sparks from the air.",
        (82, 46, 118), (246, 206, 92),
        (
            StatRollSpec("Spell Focus", 12, 22, "+{v}", 8),
            StatRollSpec("Max HP", 7, 13, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
        ),
        req_level=48, req_stats=(("magic", 44),), vendor_sold=True,
    ),
    # --- Tier VII-VIII Sacred Endgame Armor Relics (L58-L78, drop & Auction House exclusive) ---
    MagicArmorSpec(
        "crown_of_the_undying_bastion", "Crown of the Undying Bastion", ItemRarity.SACRED, "fighter", "head", "fighter_helm", "close_helm",
        1040, (20, 26), "Very Heavy",
        "Crowned close-helm forged from sun-tempered adamant, worn by the last sentinel of the sunken royal vaults.",
        (228, 220, 196), (252, 198, 68),
        (
            StatRollSpec("Max HP", 12, 22, "+{v}", 14),
            StatRollSpec("All Resistances", 3, 5, "+{v}", 18),
        ),
        req_level=60, req_stats=(("strength", 52),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "aegis_plate_of_eternal_vigil", "Aegis Plate of the Eternal Vigil", ItemRarity.SACRED, "fighter", "chest", "fighter_chest", "maximilian_plate",
        1360, (26, 34), "Massive",
        "Masterwork fluted plate harness inscribed inside every lame with ancient bastion oaths that shrug off lethal blows.",
        (214, 222, 238), (250, 196, 72),
        (
            StatRollSpec("Max HP", 16, 28, "+{v}", 14),
            StatRollSpec("All Resistances", 3, 6, "+{v}", 18),
            StatRollSpec("Restorative Grace", 10, 20, "+{v}%", 8),
        ),
        req_level=76, req_stats=(("strength", 62),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "greaves_of_the_sunken_throne", "Greaves of the Sunken Throne", ItemRarity.SACRED, "fighter", "legs", "fighter_legs", "gothic_legs",
        1120, (21, 28), "Very Heavy",
        "Articulated star-iron leg harness with winged gold poleyns that root the bearer against the fiercest crypt charges.",
        (142, 152, 176), (246, 196, 76),
        (
            StatRollSpec("Max HP", 12, 22, "+{v}", 14),
            StatRollSpec("Stride", 1, 1, "+{v}%", 24),
            StatRollSpec("Shadow Resistance", 3, 6, "+{v}", 14),
        ),
        req_level=66, req_stats=(("strength", 56),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "cowl_of_the_silent_eclipse", "Cowl of the Silent Eclipse", ItemRarity.SACRED, "leather", "head", "leather_helm", "leather_cowl",
        1010, (14, 19), "Light",
        "Razor-fitted eclipse-leather cowl trimmed in moon-silver that sharpens aim in pitch-black catacomb halls.",
        (36, 32, 52), (192, 212, 248),
        (
            StatRollSpec("Swiftness", 3, 5, "+{v}%", 24),
            StatRollSpec("Max HP", 10, 18, "+{v}", 14),
            StatRollSpec("Shadow Resistance", 3, 5, "+{v}", 14),
        ),
        req_level=58, req_stats=(("dexterity", 50),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "cuirass_of_the_crimson_eclipse", "Cuirass of the Crimson Eclipse", ItemRarity.SACRED, "leather", "chest", "leather_chest", "cuir_bouilli",
        1320, (20, 26), "Medium",
        "Molded crimson-black cuir bouilli etched with silver ward-lines, combining plate-like resilience with a duellist's grace.",
        (96, 28, 42), (236, 192, 88),
        (
            StatRollSpec("Max HP", 14, 24, "+{v}", 14),
            StatRollSpec("Swiftness", 3, 5, "+{v}%", 24),
            StatRollSpec("All Resistances", 2, 5, "+{v}", 18),
        ),
        req_level=74, req_stats=(("dexterity", 60),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "leggings_of_the_phantom_stride", "Leggings of the Phantom Stride", ItemRarity.SACRED, "leather", "legs", "leather_legs", "brigandine_legs",
        1090, (16, 22), "Light",
        "Shadow-tanned cuisses reinforced at the knees with pale star-steel cops that carry a rogue past swinging blades.",
        (46, 42, 62), (186, 218, 250),
        (
            StatRollSpec("Stride", 1, 2, "+{v}%", 24),
            StatRollSpec("Max HP", 10, 18, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 18),
        ),
        req_level=64, req_stats=(("dexterity", 54),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "diadem_of_the_first_constellation", "Diadem of the First Constellation", ItemRarity.SACRED, "caster", "head", "caster_helm", "tiara",
        1020, (11, 15), "Featherlight",
        "Three-tiered electrum tiara set with fallen star-sapphires that hum in harmony with high astral tides.",
        (232, 214, 156), (126, 214, 255),
        (
            StatRollSpec("Spell Focus", 16, 26, "+{v}", 8),
            StatRollSpec("Charge Refresh", 8, 15, "+{v}%", 12),
            StatRollSpec("Max HP", 9, 16, "+{v}", 14),
        ),
        req_level=62, req_stats=(("magic", 53),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "mantle_of_the_shattered_firmament", "Mantle of the Shattered Firmament", ItemRarity.SACRED, "caster", "chest", "caster_chest", "shroud",
        1350, (16, 22), "Light",
        "Starless twilight mantle woven with living ley-gold threads that amplify destructive bolts and turn aside dark curses.",
        (38, 32, 78), (248, 206, 86),
        (
            StatRollSpec("Spell Focus", 18, 30, "+{v}", 8),
            StatRollSpec("Max HP", 12, 22, "+{v}", 14),
            StatRollSpec("All Resistances", 3, 6, "+{v}", 18),
        ),
        req_level=78, req_stats=(("magic", 64),), vendor_sold=False,
    ),
    MagicArmorSpec(
        "vestments_of_the_eternal_hourglass", "Vestments of the Eternal Hourglass", ItemRarity.SACRED, "caster", "legs", "caster_legs", "robe_skirt",
        1080, (13, 18), "Light",
        "Layered silk-and-brocade leg vestments weighted with tiny gold hourglasses that steady footing across warped time.",
        (68, 52, 114), (244, 202, 88),
        (
            StatRollSpec("Charge Refresh", 8, 16, "+{v}%", 12),
            StatRollSpec("Stride", 1, 1, "+{v}%", 24),
            StatRollSpec("Max HP", 10, 18, "+{v}", 14),
        ),
        req_level=68, req_stats=(("magic", 57),), vendor_sold=False,
    ),
)


# ===========================================================================
# 3: MAGIC & RENOWNED STAFFS (7 items: 5 Magic + 2 Renowned)
# ===========================================================================

MAGIC_STAFF_SPECS: tuple[MagicStaffSpec, ...] = (
    MagicStaffSpec(
        "rowan_ward_staff", "Rowan Ward-Staff", ItemRarity.MAGIC, 145, (10, 18),
        (
            SpellPoolEntry("apprentice_ward_fire", 10.0, 0),
            SpellPoolEntry("apprentice_ward_water", 10.0, 0),
            SpellPoolEntry("apprentice_ward_shadow", 10.0, 4),
            SpellPoolEntry("adept_ward_fire", 2.5, 28),
            SpellPoolEntry("adept_ward_water", 2.5, 28),
            SpellPoolEntry("adept_ward_shadow", 2.0, 32),
            SpellPoolEntry("apprentice_candlelight", 6.0, 0),
            SpellPoolEntry("adept_illuminate", 2.0, 30),
            SpellPoolEntry("adept_morph_werebear", 3.5, 34),
        ),
        45.0,
        "Rowan-wood warding staff bound in pale silver wire, steeped in protective elemental runes.",
        (134, 88, 54), (204, 216, 234), (96, 218, 248),
        (StatRollSpec("Ward Potency", 4, 10, "+{v}", 6),),
    ),
    MagicStaffSpec(
        "litany_ash_stave", "Litany Ash Stave", ItemRarity.MAGIC, 155, (10, 16),
        (
            SpellPoolEntry("apprentice_heal", 10.0, 0),
            SpellPoolEntry("apprentice_bless", 9.0, 4),
            SpellPoolEntry("apprentice_regen", 8.0, 8),
            SpellPoolEntry("adept_fervor", 2.0, 34),
            SpellPoolEntry("apprentice_dispel", 4.0, 0),
            SpellPoolEntry("apprentice_candlelight", 6.0, 0),
            SpellPoolEntry("adept_illuminate", 2.0, 30),
        ),
        48.0,
        "Pale ashwood sanctuary stave engraved with choir verses, brimming with restorative benedictions.",
        (164, 126, 82), (236, 198, 82), (255, 232, 126),
        (StatRollSpec("Sanctuary Grace", 5, 12, "+{v}%", 6),),
    ),
    MagicStaffSpec(
        "tidecaller_driftwood_staff", "Tidecaller's Driftwood Staff", ItemRarity.MAGIC, 150, (12, 20),
        (
            SpellPoolEntry("apprentice_tidal_bolt", 12.0, 0),
            SpellPoolEntry("apprentice_candlelight", 6.0, 0),
            SpellPoolEntry("adept_illuminate", 2.0, 30),
            SpellPoolEntry("apprentice_magic_bolt", 6.0, 0),
            SpellPoolEntry("adept_magic_bolt", 2.5, 34),
        ),
        44.0,
        "Salt-bleached coastal driftwood staff cradling a sea-glass prism that hurls surging tidal or arcane bolts.",
        (124, 106, 84), (72, 164, 178), (78, 224, 242),
        (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6),),
    ),
    MagicStaffSpec(
        "hex_carved_yew_stave", "Hex-Carved Yew Stave", ItemRarity.MAGIC, 195, (8, 16),
        (
            SpellPoolEntry("adept_bolt", 9.0, 0),
            SpellPoolEntry("adept_magic_bolt", 9.0, 6),
            SpellPoolEntry("adept_void", 4.5, 24),
            SpellPoolEntry("apprentice_ember_bolt", 6.0, 0),
            SpellPoolEntry("adept_fireball", 3.0, 30),
            SpellPoolEntry("archmage_nova", 0.5, 115),
            SpellPoolEntry("apprentice_envenom", 5.0, 0),
            SpellPoolEntry("adept_hex_of_frailty", 3.0, 30),
            SpellPoolEntry("archmage_venom_mist", 0.4, 110),
        ),
        52.0,
        "Gnarled dark yew stave scored with spiral hexes, humming with volatile curses and the rare spark of a nova.",
        (74, 46, 38), (156, 88, 212), (192, 92, 255),
        (StatRollSpec("Spell Focus", 5, 14, "+{v}", 6),),
    ),
    MagicStaffSpec(
        "quicksilver_ferrule_staff", "Quicksilver-Ferrule Staff", ItemRarity.MAGIC, 165, (10, 18),
        (
            SpellPoolEntry("apprentice_haste", 10.0, 0),
            SpellPoolEntry("adept_morph_cheetah", 5.5, 32),
            SpellPoolEntry("apprentice_candlelight", 6.0, 0),
            SpellPoolEntry("adept_illuminate", 2.0, 30),
            SpellPoolEntry("adept_slow", 7.0, 10),
            SpellPoolEntry("apprentice_magic_bolt", 6.0, 0),
            SpellPoolEntry("adept_enrage", 2.0, 28),
            SpellPoolEntry("archmage_stop", 0.8, 115),
            SpellPoolEntry("adept_fiddle", 3.0, 30),
            SpellPoolEntry("adept_lullaby", 3.0, 30),
            SpellPoolEntry("adept_dread", 2.5, 30),
            SpellPoolEntry("adept_hex_of_frailty", 2.0, 30),
            SpellPoolEntry("archmage_silence", 0.6, 110),
        ),
        42.0,
        "Slender ebony stave tipped with a mirror-bright quicksilver sphere that bends pace and tempo in combat.",
        (48, 52, 66), (218, 228, 242), (186, 236, 255),
        (StatRollSpec("Quick-Cast", 1, 3, "+{v}%", 18),),
    ),
    MagicStaffSpec(
        "sceptre_of_the_thunder_choir", "Sceptre of the Thunder Choir", ItemRarity.RENOWNED, 360, (8, 14),
        (
            SpellPoolEntry("adept_magic_bolt", 8.0, 0),
            SpellPoolEntry("adept_bolt", 6.0, 0),
            SpellPoolEntry("archmage_chain_lightning", 2.0, 120),
            SpellPoolEntry("archmage_ward_shadow", 1.2, 95),
        ),
        55.0,
        "Gilded storm-iron sceptre crowned with a crackling fulgurite prong. Favored by war-cantors; rare examples channel Archmage's Chain Lightning.",
        (68, 76, 102), (242, 198, 72), (255, 236, 98),
        (StatRollSpec("Spell Focus", 10, 20, "+{v}", 8), StatRollSpec("Max HP", 2, 5, "+{v}", 12)),
    ),
    MagicStaffSpec(
        "ivory_stave_of_dying_stars", "Ivory Stave of Dying Stars", ItemRarity.RENOWNED, 410, (6, 12),
        (
            SpellPoolEntry("adept_void", 7.0, 0),
            SpellPoolEntry("adept_magic_bolt", 6.0, 0),
            SpellPoolEntry("archmage_nova", 2.2, 130),
            SpellPoolEntry("archmage_flame_field", 1.4, 115),
            SpellPoolEntry("archmage_totem_flame", 1.4, 115),
            SpellPoolEntry("wizard_flame_wall", 0.7, 155),
            SpellPoolEntry("archmage_chain_lightning", 1.2, 125),
            SpellPoolEntry("archmage_stop", 1.1, 125),
            SpellPoolEntry("wizard_unwind", 0.7, 155),
            SpellPoolEntry("wizard_portal", 0.7, 155),
            SpellPoolEntry("wizard_disengage", 0.7, 150),
            SpellPoolEntry("archmage_silence", 0.9, 115),
            SpellPoolEntry("archmage_charm", 0.8, 120),
            SpellPoolEntry("archmage_venom_mist", 1.2, 110),
        ),
        60.0,
        "Pale bone-ivory stave inlaid with black obsidian rings and a captive comet ember. Exceedingly rare specimens unleash Archmage's Nova.",
        (226, 220, 206), (52, 42, 74), (214, 122, 255),
        (StatRollSpec("Spell Focus", 12, 24, "+{v}", 8), StatRollSpec("Shadow Resistance", 2, 5, "+{v}", 14)),
    ),
    MagicStaffSpec(
        "conjurer_ash_stave", "Conjurer's Ash Stave", ItemRarity.MAGIC, 210, (6, 12),
        (
            SpellPoolEntry("apprentice_summon_skeleton", 10.0, 0),
            SpellPoolEntry("apprentice_summon_zombie", 9.0, 0),
            SpellPoolEntry("adept_morph_cheetah", 5.5, 34),
            SpellPoolEntry("adept_morph_werebear", 5.5, 38),
            SpellPoolEntry("adept_summon_bear", 5.5, 40),
            SpellPoolEntry("adept_summon_gargoyle", 5.0, 45),
        ),
        60.0,
        "Bone-ferruled ashwood stave inscribed with binding sigils to call skeletal, shambling, or feral allies into the fray.",
        (98, 86, 74), (168, 214, 152), (146, 236, 178),
        (StatRollSpec("Spell Focus", 5, 12, "+{v}", 6),),
    ),
    MagicStaffSpec(
        "sceptre_of_the_pact", "Sceptre of the Pact", ItemRarity.RENOWNED, 440, (6, 10),
        (
            SpellPoolEntry("adept_summon_bear", 6.0, 0),
            SpellPoolEntry("adept_morph_werebear", 5.0, 0),
            SpellPoolEntry("adept_summon_gargoyle", 6.0, 0),
            SpellPoolEntry("archmage_summon_fiend", 4.5, 85),
            SpellPoolEntry("archmage_summon_stone_golem", 4.5, 95),
            SpellPoolEntry("archmage_totem_flame", 4.5, 110),
            SpellPoolEntry("wizard_summon_undead_cleric", 3.0, 140),
            SpellPoolEntry("archmage_charm", 2.5, 125),
        ),
        75.0,
        "Obsidian-and-gold summoning sceptre sealed with high pacts. Calls forth mighty guardians — though summoned Fiends may turn on their master.",
        (56, 44, 72), (242, 198, 72), (246, 134, 68),
        (StatRollSpec("Spell Focus", 10, 20, "+{v}", 8), StatRollSpec("Max HP", 3, 6, "+{v}", 12)),
    ),
)


# ---------------------------------------------------------------------------
# 3b: Wands, Distaves, Divining Rods & Blasting Rods (25 items: 18 Magic + 7 Renowned)
# Re-use the staff icon / 3D model (recolored via RGB). Every spell in the library can roll.
# ---------------------------------------------------------------------------

FULL_SPELL_LIBRARY: tuple[str, ...] = (
    "apprentice_magic_bolt", "apprentice_tidal_bolt", "adept_magic_bolt", "adept_bolt", "adept_void",
    "apprentice_ember_bolt", "adept_fireball", "archmage_flame_field", "wizard_flame_wall",
    "apprentice_ice_shard", "adept_frost_burst", "archmage_frost_field", "wizard_ice_wall", "apprentice_stone_shard",
    "adept_boulder", "archmage_quake", "wizard_spike_wall", "apprentice_shadow_bolt", "adept_shadow_burst",
    "archmage_umbral_field", "wizard_shadow_wall", "adept_arcane_burst", "archmage_arcane_field", "wizard_arcane_wall",
    "adept_heal", "archmage_heal", "adept_healing_circle", "archmage_chain_heal", "adept_life_drain",
    "adept_blink", "adept_leap", "adept_invisibility", "apprentice_detect", "apprentice_ward_lightning",
    "adept_ward_lightning", "archmage_ward_lightning", "apprentice_ward_nature", "adept_ward_nature", "archmage_ward_nature",
    "apprentice_ward_holy", "adept_ward_holy", "archmage_ward_holy", "adept_barrier", "archmage_barrier",
    "adept_stoneskin", "apprentice_water_walking",
    "archmage_chain_lightning", "archmage_nova", "archmage_entropic_decay",
    "adept_enrage", "archmage_enrage", "adept_slow", "apprentice_haste", "archmage_haste",
    "archmage_stop", "wizard_unwind", "wizard_portal", "wizard_disengage", "adept_fiddle", "adept_fervor",
    "apprentice_heal", "apprentice_bless", "apprentice_regen", "apprentice_candlelight", "adept_illuminate",
    "apprentice_ward_fire", "adept_ward_fire", "archmage_ward_fire",
    "apprentice_ward_water", "adept_ward_water", "archmage_ward_water",
    "apprentice_ward_shadow", "adept_ward_shadow", "archmage_ward_shadow",
    "apprentice_summon_skeleton", "apprentice_summon_zombie", "adept_summon_bear",
    "adept_summon_gargoyle", "archmage_summon_fiend", "archmage_summon_stone_golem",
    "archmage_totem_flame", "wizard_summon_undead_cleric",
    "apprentice_envenom", "archmage_venom_mist", "adept_hex_of_frailty", "archmage_silence",
    "adept_lullaby", "adept_dread", "archmage_charm", "apprentice_dispel",
    "adept_morph_cheetah", "adept_morph_werebear",
)
_TIER_VALUE_BONUS = {"apprentice": 0, "adept": 30, "archmage": 110, "wizard": 150}


def _full_library_pool(*favored: tuple[str, float]) -> tuple[SpellPoolEntry, ...]:
    """Favored spells at heavy weights plus the *entire* spell library at a small base weight."""
    fav = dict(favored)
    entries = [SpellPoolEntry(sid, w, _TIER_VALUE_BONUS[sid.split("_", 1)[0]]) for sid, w in fav.items()]
    entries += [
        SpellPoolEntry(sid, 0.5, _TIER_VALUE_BONUS[sid.split("_", 1)[0]])
        for sid in FULL_SPELL_LIBRARY
        if sid not in fav
    ]
    return tuple(entries)


def _focus(base, sid, name, rarity, copper, charges, favored, regen, desc, rgbs, bonus):
    return MagicStaffSpec(
        sid, name, rarity, copper, charges, _full_library_pool(*favored), regen, desc,
        rgbs[0], rgbs[1], rgbs[2], bonus, base_weapon=base,
    )


_M, _R = ItemRarity.MAGIC, ItemRarity.RENOWNED

ARCANE_FOCUS_SPECS: tuple[MagicStaffSpec, ...] = (
    # --- Wands (7) ---
    _focus("Wand", "willow_spark_wand", "Willow Spark Wand", _M, 120, (10, 18),
           (("apprentice_magic_bolt", 8.0), ("adept_bolt", 5.0), ("apprentice_candlelight", 4.0)), 40.0,
           "Slim peeled willow wand wound with copper thread that crackles with stray sparks.",
           ((198, 176, 118), (196, 120, 62), (255, 214, 96)), (StatRollSpec("Quick-Cast", 1, 3, "+{v}%", 18),)),
    _focus("Wand", "hazel_dowsing_wand", "Hazel Flicker Wand", _M, 125, (10, 18),
           (("apprentice_haste", 7.0), ("adept_slow", 5.0), ("adept_fiddle", 3.0)), 40.0,
           "Forked hazel wand tipped with a flickering amber bead, quick to bend the tempo of a fight.",
           ((148, 112, 64), (232, 176, 66), (255, 196, 84)), (StatRollSpec("Stride", 1, 1, "+{v}%", 18),)),
    _focus("Wand", "bone_whisper_wand", "Bone-Whisper Wand", _M, 150, (8, 16),
           (("apprentice_summon_skeleton", 8.0), ("apprentice_summon_zombie", 6.0), ("adept_void", 3.0)), 48.0,
           "Knucklebone wand etched with hushed names, murmuring to the restless dead.",
           ((228, 222, 204), (92, 82, 70), (160, 236, 168)), (StatRollSpec("Shadow Resistance", 1, 3, "+{v}", 10),)),
    _focus("Wand", "glassblown_tidal_wand", "Glassblown Tidal Wand", _M, 140, (10, 18),
           (("apprentice_tidal_bolt", 8.0), ("apprentice_ward_water", 5.0), ("adept_ward_water", 2.0)), 42.0,
           "Spun-glass wand holding a captive swirl of seawater that sloshes with every flick.",
           ((150, 214, 226), (60, 120, 168), (92, 232, 255)), (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6),)),
    _focus("Wand", "emberthorn_wand", "Emberthorn Wand", _M, 155, (8, 16),
           (("apprentice_ember_bolt", 8.0), ("adept_fireball", 3.0), ("apprentice_ward_fire", 5.0), ("adept_ward_fire", 2.0)), 44.0,
           "Blackthorn wand with a smouldering ember lodged in its barbed tip.",
           ((58, 40, 34), (222, 92, 38), (255, 126, 44)), (StatRollSpec("Fire Resistance", 1, 3, "+{v}", 10),)),
    _focus("Wand", "starlit_ivory_wand", "Starlit Ivory Wand", _R, 380, (8, 14),
           (("archmage_haste", 4.0), ("wizard_unwind", 3.0), ("archmage_stop", 3.0), ("adept_magic_bolt", 5.0)), 52.0,
           "Slender ivory wand speckled with inlaid starlight; rare specimens bend time itself.",
           ((238, 234, 222), (104, 92, 168), (204, 184, 255)),
           (StatRollSpec("Spell Focus", 10, 20, "+{v}", 8), StatRollSpec("Quick-Cast", 2, 4, "+{v}%", 24))),
    _focus("Wand", "sunwarden_gilded_wand", "Sunwarden's Gilded Wand", _R, 400, (8, 14),
           (("apprentice_heal", 5.0), ("apprentice_bless", 5.0), ("adept_fervor", 3.0), ("archmage_ward_fire", 2.0), ("apprentice_candlelight", 5.0), ("adept_illuminate", 3.0)), 50.0,
           "Gilded wand capped with a sunburst of citrine, kept by wardens of the dawn vigil.",
           ((246, 214, 96), (255, 244, 188), (255, 226, 104)),
           (StatRollSpec("Sanctuary Grace", 8, 16, "+{v}%", 8), StatRollSpec("Max HP", 3, 6, "+{v}", 12))),
    # --- Distaves (6) ---
    _focus("Distaff", "spinners_flax_distaff", "Spinner's Flax Distaff", _M, 135, (10, 18),
           (("apprentice_regen", 7.0), ("apprentice_heal", 6.0), ("apprentice_bless", 4.0)), 44.0,
           "Cleft-topped distaff still wrapped in pale flax that unspools into mending light.",
           ((172, 134, 86), (238, 226, 176), (176, 244, 150)), (StatRollSpec("Sanctuary Grace", 4, 10, "+{v}%", 6),)),
    _focus("Distaff", "fate_thread_distaff", "Fate-Thread Distaff", _M, 175, (8, 14),
           (("wizard_unwind", 3.0), ("apprentice_haste", 5.0), ("adept_slow", 5.0), ("adept_fiddle", 3.0)), 48.0,
           "Dark distaff wound with silvery thread that tugs at the hours of the day.",
           ((72, 60, 88), (206, 208, 232), (186, 164, 255)), (StatRollSpec("Quick-Cast", 1, 3, "+{v}%", 18),)),
    _focus("Distaff", "weavers_ward_distaff", "Weaver's Ward-Distaff", _M, 160, (10, 18),
           (("apprentice_ward_fire", 5.0), ("apprentice_ward_water", 5.0), ("apprentice_ward_shadow", 5.0),
            ("adept_ward_shadow", 2.0)), 44.0,
           "Triple-banded distaff woven with red, blue and violet cord to turn aside the elements.",
           ((150, 108, 70), (176, 84, 130), (122, 164, 238)), (StatRollSpec("All Resistances", 1, 3, "+{v}", 12),)),
    _focus("Distaff", "wool_witch_distaff", "Wool-Witch's Distaff", _M, 170, (8, 14),
           (("adept_summon_bear", 6.0), ("adept_summon_gargoyle", 4.0), ("apprentice_summon_zombie", 4.0)), 56.0,
           "Rough-hewn distaff bundled in coarse grey fleece that bristles when beasts are near.",
           ((118, 100, 82), (196, 190, 178), (230, 178, 98)), (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6),)),
    _focus("Distaff", "moonspun_silver_distaff", "Moonspun Silver Distaff", _R, 420, (8, 12),
           (("archmage_ward_water", 4.0), ("archmage_ward_shadow", 4.0), ("archmage_ward_fire", 3.0),
            ("adept_void", 4.0)), 58.0,
           "Silver-limbed distaff wrapped in moonlit thread spun from nothing at all.",
           ((214, 222, 238), (118, 128, 196), (196, 216, 255)),
           (StatRollSpec("All Resistances", 2, 4, "+{v}", 14), StatRollSpec("Spell Focus", 8, 16, "+{v}", 8))),
    _focus("Distaff", "norns_gilded_distaff", "Gilded Distaff of the Three Sisters", _R, 450, (6, 10),
           (("wizard_unwind", 3.0), ("wizard_disengage", 3.0), ("archmage_stop", 3.0), ("archmage_entropic_decay", 3.0)), 66.0,
           "Gold-banded distaff said to measure, draw and sever every thread of fate.",
           ((236, 196, 78), (60, 44, 92), (222, 140, 255)),
           (StatRollSpec("Spell Focus", 12, 24, "+{v}", 8), StatRollSpec("Shadow Resistance", 2, 5, "+{v}", 14))),
    # --- Divining Rods (6) ---
    _focus("Divining Rod", "alder_dowsing_rod", "Alder Dowsing Rod", _M, 130, (10, 18),
           (("apprentice_tidal_bolt", 6.0), ("apprentice_ward_water", 6.0), ("apprentice_regen", 4.0)), 42.0,
           "Forked alder rod that trembles toward water, and sometimes hurls it.",
           ((140, 120, 82), (70, 150, 168), (96, 226, 244)), (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6),)),
    _focus("Divining Rod", "copper_lodestone_rod", "Copper Lodestone Rod", _M, 165, (10, 16),
           (("adept_bolt", 6.0), ("adept_magic_bolt", 5.0), ("archmage_chain_lightning", 0.8)), 46.0,
           "Copper-shod divining rod topped with a humming lodestone that draws sparks from the air.",
           ((196, 112, 66), (96, 104, 124), (255, 226, 112)), (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6),)),
    _focus("Divining Rod", "witch_hazel_seeker_rod", "Witch-Hazel Seeker Rod", _M, 150, (10, 18),
           (("apprentice_bless", 6.0), ("apprentice_heal", 5.0), ("adept_fervor", 3.0)), 44.0,
           "Hazel seeker rod that bows toward wounds and mends them.",
           ((176, 148, 92), (240, 210, 96), (210, 255, 140)), (StatRollSpec("Max HP", 2, 5, "+{v}", 12),)),
    _focus("Divining Rod", "gravesight_iron_rod", "Gravesight Iron Rod", _M, 185, (8, 14),
           (("adept_void", 5.0), ("apprentice_summon_skeleton", 5.0), ("adept_ward_shadow", 4.0)), 50.0,
           "Cold iron rod that points unerringly toward barrows and the things sleeping in them.",
           ((78, 82, 92), (150, 90, 196), (172, 96, 255)), (StatRollSpec("Shadow Resistance", 2, 4, "+{v}", 10),)),
    _focus("Divining Rod", "aurum_seeker_rod", "Aurum Seeker Rod", _R, 390, (8, 14),
           (("adept_magic_bolt", 6.0), ("archmage_haste", 3.0), ("adept_fervor", 3.0), ("archmage_enrage", 2.0)), 52.0,
           "Gold-chased divining rod, bowing hungrily toward riches, power and trouble alike.",
           ((244, 204, 82), (150, 98, 40), (255, 238, 140)),
           (StatRollSpec("Coin Find", 5, 12, "+{v}%", 9), StatRollSpec("Spell Focus", 8, 16, "+{v}", 8))),
    _focus("Divining Rod", "leyline_oracle_rod", "Leyline Oracle Rod", _R, 430, (6, 12),
           (("archmage_nova", 3.0), ("archmage_chain_lightning", 3.0), ("archmage_entropic_decay", 3.0), ("wizard_summon_undead_cleric", 2.0)), 62.0,
           "Crystal-veined rod that sings along the hidden leylines beneath the world.",
           ((120, 200, 188), (60, 88, 150), (126, 255, 230)),
           (StatRollSpec("Spell Focus", 12, 22, "+{v}", 8), StatRollSpec("Charge Refresh", 5, 12, "+{v}%", 9))),
    # --- Blasting Rods (6) ---
    _focus("Blasting Rod", "powder_keg_blasting_rod", "Powder-Keg Blasting Rod", _M, 170, (8, 14),
           (("adept_bolt", 6.0), ("adept_magic_bolt", 5.0), ("archmage_nova", 0.6)), 46.0,
           "Soot-black blasting rod packed with volatile salts; every swing smells of brimstone.",
           ((52, 48, 46), (210, 86, 40), (255, 118, 40)), (StatRollSpec("Spell Focus", 5, 12, "+{v}", 6),)),
    _focus("Blasting Rod", "stormfork_blasting_rod", "Stormfork Blasting Rod", _M, 180, (8, 14),
           (("adept_bolt", 6.0), ("archmage_chain_lightning", 1.5), ("adept_slow", 3.0)), 46.0,
           "Twin-pronged iron rod that drinks static and discharges it in shrieking arcs.",
           ((86, 94, 118), (230, 226, 120), (206, 232, 255)), (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6),)),
    _focus("Blasting Rod", "hollowed_void_blasting_rod", "Hollowed Void Blasting Rod", _M, 190, (8, 14),
           (("adept_void", 7.0), ("apprentice_ward_shadow", 4.0), ("adept_ward_shadow", 2.5)), 50.0,
           "Hollow obsidian rod whose bore opens upon a patch of absolute darkness.",
           ((38, 34, 52), (122, 70, 176), (180, 90, 255)), (StatRollSpec("Spell Focus", 5, 12, "+{v}", 6),)),
    _focus("Blasting Rod", "frostburst_blasting_rod", "Frostburst Blasting Rod", _M, 165, (10, 16),
           (("apprentice_tidal_bolt", 6.0), ("adept_ward_water", 4.0), ("adept_slow", 4.0)), 44.0,
           "Rime-crusted rod that bursts into a spray of freezing shards.",
           ((176, 214, 232), (230, 244, 255), (150, 232, 255)), (StatRollSpec("Quick-Cast", 1, 3, "+{v}%", 18),)),
    _focus("Blasting Rod", "dragonbreath_blasting_rod", "Dragonbreath Blasting Rod", _R, 440, (6, 12),
           (("archmage_nova", 3.5), ("archmage_ward_fire", 3.0), ("adept_ward_fire", 3.0), ("adept_bolt", 5.0)), 56.0,
           "Scale-wrapped red-bronze rod that still holds the final breath of a drake.",
           ((156, 52, 40), (244, 170, 52), (255, 100, 40)),
           (StatRollSpec("Spell Focus", 12, 24, "+{v}", 8), StatRollSpec("Fire Resistance", 2, 5, "+{v}", 14))),
    _focus("Blasting Rod", "worldsplitter_blasting_rod", "Worldsplitter Blasting Rod", _R, 480, (6, 10),
           (("archmage_nova", 4.0), ("archmage_entropic_decay", 3.0), ("archmage_chain_lightning", 3.0),
            ("archmage_summon_stone_golem", 2.0), ("archmage_summon_fiend", 2.0)), 64.0,
           "Cracked meteor-iron rod bound in gold, whose every blast sounds like distant thunder.",
           ((92, 84, 100), (250, 214, 90), (255, 150, 232)),
           (StatRollSpec("Spell Focus", 14, 26, "+{v}", 8), StatRollSpec("Max HP", 3, 7, "+{v}", 14))),
)

MAGIC_STAFF_SPECS = MAGIC_STAFF_SPECS + ARCANE_FOCUS_SPECS + (
    MagicStaffSpec(
        "archcantors_sunspire_staff", "Archcantor's Sunspire Staff", ItemRarity.RENOWNED, 640, (14, 22),
        (
            SpellPoolEntry("adept_magic_bolt", 6.0, 28),
            SpellPoolEntry("adept_bolt", 6.0, 30),
            SpellPoolEntry("archmage_nova", 3.5, 64),
            SpellPoolEntry("archmage_ward_fire", 3.0, 56),
        ),
        40.0,
        "Gilded sunspire stave carried by senior sanctuary lectors, holding a deep well of high arcane power.",
        (178, 132, 68), (246, 204, 84), (255, 214, 96),
        (StatRollSpec("Spell Focus", 14, 24, "+{v}", 8), StatRollSpec("Charge Refresh", 7, 12, "+{v}%", 10)),
        req_level=36, req_stats=(("magic", 36),), vendor_sold=True,
    ),
    MagicStaffSpec(
        "catacomb_leyweaver_stave", "Catacomb Leyweaver Stave", ItemRarity.RENOWNED, 780, (14, 24),
        (
            SpellPoolEntry("archmage_chain_lightning", 4.0, 68),
            SpellPoolEntry("archmage_venom_mist", 3.5, 72),
            SpellPoolEntry("adept_void", 5.0, 38),
            SpellPoolEntry("archmage_ward_shadow", 3.0, 60),
        ),
        38.0,
        "Obsidian-shod leyline stave bound in pale electrum rings, tuned to the deep currents beneath Crownwatch.",
        (56, 48, 76), (212, 184, 96), (176, 118, 255),
        (StatRollSpec("Spell Focus", 16, 26, "+{v}", 8), StatRollSpec("Max HP", 8, 14, "+{v}", 14)),
        req_level=48, req_stats=(("magic", 44),), vendor_sold=True,
    ),
    MagicStaffSpec(
        "sceptre_of_the_unending_choir", "Sceptre of the Unending Choir", ItemRarity.SACRED, 1180, (16, 24),
        (
            SpellPoolEntry("archmage_nova", 5.0, 82),
            SpellPoolEntry("archmage_chain_lightning", 5.0, 84),
            SpellPoolEntry("archmage_haste", 3.0, 74),
            SpellPoolEntry("wizard_summon_undead_cleric", 2.5, 110),
        ),
        34.0,
        "Sacred sanctuary great-stave crowned with a singing solar prism that drinks ambient light to renew its power.",
        (232, 212, 152), (250, 196, 72), (255, 242, 156),
        (
            StatRollSpec("Spell Focus", 20, 32, "+{v}", 8),
            StatRollSpec("Charge Refresh", 11, 19, "+{v}%", 12),
            StatRollSpec("Max HP", 10, 18, "+{v}", 14),
        ),
        req_level=64, req_stats=(("magic", 54),), vendor_sold=False,
    ),
    MagicStaffSpec(
        "chronicle_stave_of_the_first_star", "Chronicle Stave of the First Star", ItemRarity.SACRED, 1450, (18, 24),
        (
            SpellPoolEntry("archmage_nova", 4.5, 86),
            SpellPoolEntry("archmage_entropic_decay", 4.0, 96),
            SpellPoolEntry("archmage_venom_mist", 4.0, 88),
            SpellPoolEntry("archmage_stop", 2.5, 120),
            SpellPoolEntry("wizard_unwind", 2.0, 125),
        ),
        30.0,
        "Ancient meteor-ivory stave inscribed with the realm's earliest astral calendar, bending flame, entropy, and time itself.",
        (44, 38, 86), (248, 208, 88), (144, 232, 255),
        (
            StatRollSpec("Spell Focus", 22, 36, "+{v}", 8),
            StatRollSpec("Charge Refresh", 12, 20, "+{v}%", 12),
            StatRollSpec("All Resistances", 3, 5, "+{v}", 18),
        ),
        req_level=80, req_stats=(("magic", 65),), vendor_sold=False,
    ),
)

# Elemental and support spells each staff / focus leans toward, matched to its lore (`"spell_id weight, ..."`).
THEMED_SPELLS: dict[str, str] = {
    "willow_spark_wand": "apprentice_ember_bolt 3, apprentice_stone_shard 2",
    "hazel_dowsing_wand": "adept_blink 5, adept_leap 4",
    "bone_whisper_wand": "apprentice_shadow_bolt 5, adept_life_drain 3",
    "glassblown_tidal_wand": "apprentice_water_walking 5, apprentice_ice_shard 2",
    "emberthorn_wand": "adept_boulder 1",
    "starlit_ivory_wand": "adept_arcane_burst 3, adept_blink 2",
    "sunwarden_gilded_wand": "adept_heal 4, apprentice_ward_holy 3, adept_ward_holy 2",
    "spinners_flax_distaff": "adept_heal 4, adept_healing_circle 3, archmage_chain_heal 1",
    "fate_thread_distaff": "adept_invisibility 4, adept_blink 3",
    "weavers_ward_distaff": "apprentice_ward_lightning 5, apprentice_ward_nature 5, apprentice_ward_holy 5, adept_barrier 3",
    "wool_witch_distaff": "apprentice_ward_nature 5, adept_ward_nature 3, adept_stoneskin 4",
    "moonspun_silver_distaff": "archmage_barrier 3, archmage_ward_nature 2, archmage_ward_holy 2",
    "norns_gilded_distaff": "adept_invisibility 3, archmage_heal 2",
    "alder_dowsing_rod": "apprentice_water_walking 6, apprentice_detect 5",
    "copper_lodestone_rod": "apprentice_detect 5, apprentice_ward_lightning 4, adept_ward_lightning 2",
    "witch_hazel_seeker_rod": "adept_heal 5, adept_healing_circle 3, apprentice_detect 3",
    "gravesight_iron_rod": "apprentice_shadow_bolt 5, adept_life_drain 4, archmage_umbral_field 1",
    "aurum_seeker_rod": "apprentice_detect 5, adept_arcane_burst 3",
    "leyline_oracle_rod": "archmage_arcane_field 3, archmage_quake 2, wizard_arcane_wall 1",
    "powder_keg_blasting_rod": "adept_fireball 4, adept_boulder 4",
    "stormfork_blasting_rod": "archmage_ward_lightning 2, adept_ward_lightning 3",
    "hollowed_void_blasting_rod": "apprentice_shadow_bolt 6, adept_shadow_burst 4, archmage_umbral_field 2, wizard_shadow_wall 0.8",
    "frostburst_blasting_rod": "apprentice_ice_shard 7, adept_frost_burst 5, archmage_frost_field 2, wizard_ice_wall 0.8",
    "dragonbreath_blasting_rod": "adept_fireball 4, archmage_flame_field 2, archmage_totem_flame 2.5, wizard_flame_wall 0.8",
    "worldsplitter_blasting_rod": "archmage_quake 3, wizard_spike_wall 1.2",
    "rowan_ward_staff": "apprentice_ward_lightning 6, apprentice_ward_nature 6, apprentice_ward_holy 6, adept_ward_lightning 2, adept_ward_nature 2, adept_ward_holy 2, adept_barrier 3, adept_stoneskin 3",
    "litany_ash_stave": "adept_heal 4, adept_healing_circle 3, archmage_heal 0.6, apprentice_ward_holy 4, adept_barrier 2",
    "tidecaller_driftwood_staff": "apprentice_ice_shard 5, adept_frost_burst 2, apprentice_water_walking 4",
    "hex_carved_yew_stave": "apprentice_shadow_bolt 5, adept_shadow_burst 2.5, adept_life_drain 3, apprentice_stone_shard 3",
    "quicksilver_ferrule_staff": "adept_blink 4, adept_leap 3, adept_invisibility 2.5",
    "sceptre_of_the_thunder_choir": "adept_ward_lightning 3, archmage_ward_lightning 1.2",
    "ivory_stave_of_dying_stars": "archmage_umbral_field 1.4, wizard_shadow_wall 0.7, archmage_arcane_field 1.4, wizard_arcane_wall 0.7",
    "archcantors_sunspire_staff": "adept_arcane_burst 4, archmage_heal 3, archmage_ward_holy 2, archmage_totem_flame 2.5",
    "catacomb_leyweaver_stave": "archmage_quake 3.5, archmage_umbral_field 3, archmage_barrier 2",
    "sceptre_of_the_unending_choir": "archmage_chain_heal 4, archmage_heal 3, archmage_arcane_field 3",
    "chronicle_stave_of_the_first_star": "archmage_flame_field 3.5, archmage_frost_field 3.5, archmage_totem_flame 2.5, wizard_arcane_wall 2",
}


def _themed(spec: MagicStaffSpec) -> MagicStaffSpec:
    pool = {e.spell_id: e for e in spec.spell_pool}
    for pair in filter(None, THEMED_SPELLS.get(spec.id, "").split(", ")):
        spell_id, weight = pair.split()
        old = pool.get(spell_id)
        bonus = old.value_bonus_copper if old else _TIER_VALUE_BONUS[spell_id.split("_", 1)[0]]
        pool[spell_id] = SpellPoolEntry(spell_id, float(weight), bonus)
    return replace(spec, spell_pool=tuple(pool.values()))


MAGIC_STAFF_SPECS = tuple(_themed(spec) for spec in MAGIC_STAFF_SPECS)


# ===========================================================================
# 4: MAGIC & RENOWNED TRINKETS (7 items: 5 Magic + 2 Renowned)
# ===========================================================================

MAGIC_TRINKET_SPECS: tuple[MagicTrinketSpec, ...] = (
    MagicTrinketSpec(
        "gimmel_oath_pendant", "Gimmel Oath Pendant", ItemRarity.MAGIC, "necklace", "medallion",
        130,
        "Twin hinged gold rings clasped together as a pendant, engraved inside with a binding vow of resilience.",
        (236, 196, 74), (104, 186, 248),
        (StatRollSpec("Max HP", 2, 5, "+{v}", 12), StatRollSpec("Coin Find", 3, 8, "+{v}%", 8)),
    ),
    MagicTrinketSpec(
        "posie_inscribed_locket", "Posie-Inscribed Locket", ItemRarity.MAGIC, "necklace", "bulla",
        145,
        "Chased silver-gilt locket inscribed in fine script with a protective rhyming posie and filled with dried vervain.",
        (204, 214, 232), (228, 178, 68),
        (StatRollSpec("All Resistances", 1, 3, "+{v}", 14), StatRollSpec("Spell Focus", 4, 10, "+{v}", 6)),
    ),
    MagicTrinketSpec(
        "paternoster_amber_beads", "Paternoster Amber Beads", ItemRarity.MAGIC, "necklace", "beads",
        155,
        "Luminous honey-amber prayer beads spaced with gilded gauds that quicken the slow refresh of arcane staves.",
        (238, 158, 42), (246, 212, 86),
        (StatRollSpec("Charge Refresh", 5, 13, "+{v}%", 9), StatRollSpec("Fire Resistance", 1, 3, "+{v}", 10)),
    ),
    MagicTrinketSpec(
        "wolfssegen_silver_charm", "Wolfssegen Silver Charm", ItemRarity.MAGIC, "charm", "wolf_tooth",
        140,
        "Silver-capped fang wrapped in an incised wolfssegen strip, warding travelers against wild predators and night ambush.",
        (216, 224, 236), (118, 168, 224),
        (StatRollSpec("Stride", 1, 1, "+{v}%", 24),),
    ),
    MagicTrinketSpec(
        "filigree_pomander_sphere", "Filigree Pomander Sphere", ItemRarity.MAGIC, "charm", "relic_pouch",
        150,
        "Pierced brass-and-silver pomander globe packed with cloves, myrrh, and sage to stave off tomb miasma.",
        (218, 178, 72), (68, 158, 134),
        (StatRollSpec("Max HP", 2, 4, "+{v}", 12), StatRollSpec("Shadow Resistance", 2, 4, "+{v}", 10)),
    ),
    MagicTrinketSpec(
        "reliquary_of_the_unbroken_vow", "Reliquary of the Unbroken Vow", ItemRarity.RENOWNED, "necklace", "phylactery",
        330,
        "Jeweled rock-crystal and gold reliquary capsule housing an ancient parchment benediction that never fades.",
        (246, 208, 78), (186, 112, 255),
        (
            StatRollSpec("Max HP", 4, 8, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
            StatRollSpec("Charge Refresh", 8, 16, "+{v}%", 9),
        ),
    ),
    MagicTrinketSpec(
        "memento_mori_signet_charm", "Memento Mori Signet Charm", ItemRarity.RENOWNED, "charm", "bone_charm",
        350,
        "Carved ivory-and-onyx signet medallion worn in the pocket as a solemn ward against undead and sudden ruin.",
        (228, 224, 212), (176, 62, 198),
        (
            StatRollSpec("Coin Find", 7, 15, "+{v}%", 9),
            StatRollSpec("Spell Focus", 8, 16, "+{v}", 8),
        ),
    ),
    MagicTrinketSpec(
        "grand_astrolabe_medallion", "Grand Astrolabe Medallion", ItemRarity.RENOWNED, "necklace", "star_seal",
        580,
        "Heavy gold-and-lapis astrolabe worn on a double chain, aligning its bearer's strikes and spells with the upper stars.",
        (242, 202, 78), (74, 142, 232),
        (
            StatRollSpec("Max HP", 8, 15, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
            StatRollSpec("Charge Refresh", 8, 15, "+{v}%", 10),
        ),
        req_level=38, vendor_sold=True,
    ),
    MagicTrinketSpec(
        "ironpeak_guildmasters_seal", "Ironpeak Guildmaster's Seal", ItemRarity.RENOWNED, "charm", "relic_pouch",
        660,
        "Massive electrum charter-seal carried in a velvet pouch by master delvers, conferring grit and swiftness in deep tombs.",
        (224, 188, 84), (156, 52, 58),
        (
            StatRollSpec("Max HP", 9, 16, "+{v}", 14),
            StatRollSpec("Swiftness", 2, 4, "+{v}%", 24),
            StatRollSpec("Coin Find", 8, 16, "+{v}%", 9),
        ),
        req_level=46, vendor_sold=True,
    ),
    MagicTrinketSpec(
        "amulet_of_the_undying_eclipse", "Amulet of the Undying Eclipse", ItemRarity.SACRED, "necklace", "phylactery",
        1080,
        "Sacred black-diamond phylactery ringed in blazing sun-gold, shielding the heart against abyssal cold and catacomb choirs.",
        (42, 36, 64), (252, 204, 76),
        (
            StatRollSpec("Max HP", 14, 24, "+{v}", 14),
            StatRollSpec("All Resistances", 3, 6, "+{v}", 18),
            StatRollSpec("Spell Focus", 12, 22, "+{v}", 8),
        ),
        req_level=66, vendor_sold=False,
    ),
    MagicTrinketSpec(
        "hourglass_of_the_last_vigil", "Hourglass of the Last Vigil", ItemRarity.SACRED, "charm", "bone_charm",
        1240,
        "Pocket hourglass blown from diamond-clear star-glass whose golden grains fall upward whenever lethal peril draws near.",
        (244, 226, 168), (138, 224, 255),
        (
            StatRollSpec("Max HP", 14, 26, "+{v}", 14),
            StatRollSpec("Swiftness", 3, 5, "+{v}%", 24),
            StatRollSpec("Charge Refresh", 11, 19, "+{v}%", 12),
            StatRollSpec("Stride", 1, 1, "+{v}%", 24),
        ),
        req_level=78, vendor_sold=False,
    ),
    # --- MUSICAL INSTRUMENTS (5 Bard-only Trinkets occupying the Charm slot; roll Song spells only) ---
    MagicTrinketSpec(
        "travelers_lyre", "Traveler's Lyre", ItemRarity.MAGIC, "instrument", "lyre",
        120,
        "Compact bent-ash lyre strung with bright bronze wire, easily slung beside a crossbow for trailside ballads.",
        (182, 126, 62), (238, 198, 84),
        (StatRollSpec("Max HP", 2, 4, "+{v}", 10), StatRollSpec("Stride", 1, 1, "+{v}%", 24)),
        vendor_sold=True,
        spell_pool=(
            SpellPoolEntry("apprentice_song_vigor", 3.0, 20),
            SpellPoolEntry("adept_song_harmony", 1.5, 45),
        ),
    ),
    MagicTrinketSpec(
        "woodland_panpipes", "Woodland Panpipes", ItemRarity.MAGIC, "instrument", "panpipes",
        145,
        "Nine graduated river-reed pipes bound in waxed green twine, tuned to carry clear notes through dense canopy.",
        (196, 168, 102), (58, 134, 68),
        (StatRollSpec("Swiftness", 1, 3, "+{v}%", 18), StatRollSpec("All Resistances", 1, 2, "+{v}", 12)),
        vendor_sold=True,
        spell_pool=(
            SpellPoolEntry("apprentice_song_vigor", 1.5, 20),
            SpellPoolEntry("adept_song_harmony", 3.0, 45),
        ),
    ),
    MagicTrinketSpec(
        "minstrels_lute", "Minstrel's Lute", ItemRarity.MAGIC, "instrument", "lute",
        175,
        "Pear-shaped walnut lute with a carved sound-rose and inlaid ivory frets, prized by fast-talking tavern singers.",
        (158, 92, 46), (236, 214, 152),
        (StatRollSpec("Spell Focus", 4, 10, "+{v}", 6), StatRollSpec("Coin Find", 3, 9, "+{v}%", 8)),
        vendor_sold=True,
        spell_pool=(
            SpellPoolEntry("adept_song_harmony", 3.0, 45),
            SpellPoolEntry("archmage_song_peace", 1.2, 85),
        ),
    ),
    MagicTrinketSpec(
        "silver_strung_cittern", "Silver-Strung Cittern", ItemRarity.RENOWNED, "instrument", "cittern",
        360,
        "Flat-backed cherrywood cittern strung with spun-silver courses whose crystalline chords steady nerves in the deepest tombs.",
        (146, 52, 46), (218, 226, 238),
        (
            StatRollSpec("Max HP", 4, 8, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 3, "+{v}", 16),
            StatRollSpec("Swiftness", 2, 3, "+{v}%", 24),
        ),
        req_level=16, vendor_sold=True,
        spell_pool=(
            SpellPoolEntry("adept_song_harmony", 1.5, 45),
            SpellPoolEntry("archmage_song_peace", 3.0, 85),
        ),
    ),
    MagicTrinketSpec(
        "gilded_court_harp", "Gilded Court Harp", ItemRarity.RENOWNED, "instrument", "harp",
        640,
        "Ornate lap-harp carved from pale maple and leafed in burnished gold, capable of sustaining mythic wardsong across an entire party.",
        (238, 196, 72), (248, 242, 224),
        (
            StatRollSpec("Max HP", 6, 12, "+{v}", 14),
            StatRollSpec("All Resistances", 2, 4, "+{v}", 16),
            StatRollSpec("Spell Focus", 8, 16, "+{v}", 8),
            StatRollSpec("Coin Find", 7, 13, "+{v}%", 9),
        ),
        req_level=32, vendor_sold=True,
        spell_pool=(
            SpellPoolEntry("archmage_song_peace", 2.5, 85),
            SpellPoolEntry("wizard_song_triumph", 2.0, 140),
        ),
    ),
)


# ===========================================================================
# 8: MAGIC & RENOWNED SWORDS (3 items: 2 Magic + 1 Renowned)
# ===========================================================================

MAGIC_SWORD_SPECS: tuple[MagicSwordSpec, ...] = (
    MagicSwordSpec(
        "singing_steel_blade", "Singing Steel Blade", ItemRarity.MAGIC, "singing_steel_blade",
        195, (4, 6), (8, 11), 2.75, 0.43, 3.4, False, "Resonant Edge",
        "Slender silver-blue blade whose fuller hums with a clear bell-like note on every swift arc.",
        (168, 208, 248), (236, 204, 88),
        (StatRollSpec("Swiftness", 1, 3, "+{v}%", 24),),
    ),
    MagicSwordSpec(
        "rune_etched_longsword", "Rune-Etched Longsword", ItemRarity.MAGIC, "rune_etched_longsword",
        240, (6, 8), (10, 13), 2.95, 0.52, 4.0, False, "Inscribed Cruciform",
        "Balanced knightly longsword inlaid along the spine with luminous ward-runes forged to bite through spirit and steel.",
        (194, 212, 236), (112, 214, 255),
        (StatRollSpec("Arcane Edge", 1, 3, "+{v} Magic", 14),),
    ),
    MagicSwordSpec(
        "starforged_claymore", "Starforged Claymore", ItemRarity.RENOWNED, "starforged_claymore",
        460, (8, 11), (13, 17), 3.20, 0.58, 4.6, False, "Meteorite Greatsword",
        "Broad-hilted greatsword hammered from dark meteoric iron with quatrefoil gold quillons and a pale starlight edge.",
        (118, 126, 162), (248, 208, 82),
        (
            StatRollSpec("Starlight Edge", 2, 5, "+{v} Magic", 16),
            StatRollSpec("Max HP", 3, 6, "+{v}", 14),
        ),
    ),
)


MAGIC_ARMOR_CATALOG: dict[str, MagicArmorItem] = {sp.id: MagicArmorItem(sp) for sp in MAGIC_ARMOR_SPECS}
MAGIC_STAFF_CATALOG: dict[str, MagicStaffItem] = {sp.id: MagicStaffItem(sp) for sp in MAGIC_STAFF_SPECS}
MAGIC_TRINKET_CATALOG: dict[str, MagicTrinketItem] = {sp.id: MagicTrinketItem(sp) for sp in MAGIC_TRINKET_SPECS}
MAGIC_SWORD_CATALOG: dict[str, MagicSwordItem] = {sp.id: MagicSwordItem(sp) for sp in MAGIC_SWORD_SPECS}

MAGIC_ITEM_CATALOG: dict[str, object] = {
    **MAGIC_ARMOR_CATALOG,
    **MAGIC_STAFF_CATALOG,
    **MAGIC_TRINKET_CATALOG,
    **MAGIC_SWORD_CATALOG,
}
