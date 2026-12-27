"""Engine-agnostic Consumable Forgecraft logic for mesa-adventure.

Closes the Mining resource loop: mined minerals (copper, silver, gold, quartz,
amethyst, sunstone) are stashed as stackable items (`min_*`) and forged at any
campfire's Forge tab into consumable Whetstones, Armor Plating kits, Focusing
Crystals (instant staff charge restoration + arcane buffs), and ammunition.

Uses the player's Mining level for success and Masterwork odds and awards Mining XP.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from assets.magic import SPELL_CATALOG
from assets.professions.core import RARITY_XP, PlayerProfile
from assets.professions.mining import DEPOSIT_TYPES, MINERAL_BY_ID
from core.spellbook import Spellbook, eligible_page_spells, page_chance, page_item_id, roll_pages

MAX_FORGE_BATCH: int = 5
SHINY_MASTERWORK_BONUS: float = 0.35


@dataclass(frozen=True)
class ForgeRecipe:
    """Declarative recipe mapping deposit-type counts to a forged consumable or ammo batch."""

    id: str
    name: str
    kind: str                                  # "whetstone" | "plating" | "crystal" | "ammo"
    rarity: str                                # "common" | "uncommon" | "rare" | "mythic"
    min_level: int
    deposits: tuple[tuple[str, int], ...]      # ((deposit_type, count), ...)
    value_copper: int
    description: str
    # --- Consumable buff parameters (used when kind != "ammo") ---
    duration_s: float = 0.0
    damage_bonus: int = 0
    mw_damage_bonus: int = 0
    stat_deltas: tuple[tuple[str, int], ...] = ()
    mw_stat_deltas: tuple[tuple[str, int], ...] = ()
    resist_mods: tuple[tuple[str, float], ...] = ()
    mw_resist_mods: tuple[tuple[str, float], ...] = ()
    staff_recharge: int = 0
    mw_staff_recharge: int = 0
    charge_refresh_pct: float = 0.0
    mw_charge_refresh_pct: float = 0.0
    spell_focus_pct: float = 0.0
    mw_spell_focus_pct: float = 0.0
    spell_cd_mult: float = 1.0
    mw_spell_cd_mult: float = 1.0
    # --- Ammunition / Gem batch parameters ---
    ammo_item_id: str = ""
    ammo_qty: int = 0
    mw_ammo_qty: int = 0
    requires_catalyst: str = ""                # e.g. "lapidary_flux" (from Alchemy) for gem cutting
    color_rgb: tuple[int, int, int] = (218, 152, 92)

    @property
    def total_inputs(self) -> int:
        return sum(qty for _, qty in self.deposits)

    @property
    def req_dict(self) -> dict[str, int]:
        return dict(self.deposits)

    @property
    def biome(self) -> str:
        return self.kind


FORGE_RECIPES: tuple[ForgeRecipe, ...] = (
    # --- Whetstones (weapon damage buffs, stack_group="whetstone") ---
    ForgeRecipe(
        id="forge_copper_whetstone",
        name="Copper Whetstone",
        kind="whetstone",
        rarity="common",
        min_level=1,
        deposits=(("copper", 2),),
        value_copper=22,
        description="A coarse bronze-grit honing block that puts a keen bite on any blade.",
        duration_s=180.0,
        damage_bonus=4,
        mw_damage_bonus=6,
        color_rgb=(218, 128, 72),
    ),
    ForgeRecipe(
        id="forge_silver_whetstone",
        name="Silvered Whetstone",
        kind="whetstone",
        rarity="uncommon",
        min_level=3,
        deposits=(("silver", 2),),
        value_copper=52,
        description="Fine silver-dusted stone that leaves a gleaming, razor-true edge.",
        duration_s=210.0,
        damage_bonus=7,
        mw_damage_bonus=10,
        color_rgb=(214, 228, 244),
    ),
    ForgeRecipe(
        id="forge_gold_whetstone",
        name="Gilded Honing Stone",
        kind="whetstone",
        rarity="rare",
        min_level=5,
        deposits=(("gold", 1), ("silver", 1)),
        value_copper=120,
        description="Weighted gold-inlaid whetstone balanced for crisp, heavy strikes.",
        duration_s=240.0,
        damage_bonus=10,
        mw_damage_bonus=14,
        stat_deltas=(("strength", 1), ("dexterity", 1)),
        mw_stat_deltas=(("strength", 2), ("dexterity", 2)),
        color_rgb=(248, 204, 72),
    ),
    ForgeRecipe(
        id="forge_sunstone_edge",
        name="Sunstone Edge Oil",
        kind="whetstone",
        rarity="mythic",
        min_level=7,
        deposits=(("sunstone", 1), ("copper", 1)),
        value_copper=210,
        description="Powdered sunstone suspended in tempered copper filings; burns bright along steel.",
        duration_s=270.0,
        damage_bonus=12,
        mw_damage_bonus=16,
        resist_mods=(("fire", 0.25),),
        mw_resist_mods=(("fire", 0.35),),
        color_rgb=(255, 168, 56),
    ),
    # --- Armor Plating / Temper Kits (defensive buffs, stack_group="plating") ---
    ForgeRecipe(
        id="forge_copper_rivets",
        name="Copper Rivet Kit",
        kind="plating",
        rarity="common",
        min_level=1,
        deposits=(("copper", 2), ("quartz", 1)),
        value_copper=38,
        description="Quick-set bronze studs and quartz grit to reinforce armor seams in the field.",
        duration_s=240.0,
        stat_deltas=(("vitality", 2),),
        mw_stat_deltas=(("vitality", 3),),
        resist_mods=(("nature", 0.15), ("water", 0.15)),
        mw_resist_mods=(("nature", 0.22), ("water", 0.22)),
        color_rgb=(188, 134, 96),
    ),
    ForgeRecipe(
        id="forge_silver_plates",
        name="Silvered Ward Plates",
        kind="plating",
        rarity="rare",
        min_level=4,
        deposits=(("silver", 2), ("amethyst", 1)),
        value_copper=135,
        description="Thin silver shims etched with amethyst dust to turn aside dark and arcane blows.",
        duration_s=270.0,
        stat_deltas=(("vitality", 3),),
        mw_stat_deltas=(("vitality", 4),),
        resist_mods=(("shadow", 0.25), ("arcane", 0.25)),
        mw_resist_mods=(("shadow", 0.35), ("arcane", 0.35)),
        color_rgb=(196, 174, 236),
    ),
    ForgeRecipe(
        id="forge_sunstone_gilding",
        name="Sunstone Aegis Polish",
        kind="plating",
        rarity="mythic",
        min_level=7,
        deposits=(("sunstone", 1), ("gold", 1)),
        value_copper=260,
        description="Radiant mineral paste baked over armor plates to deflect elemental fury.",
        duration_s=300.0,
        stat_deltas=(("vitality", 4),),
        mw_stat_deltas=(("vitality", 6),),
        resist_mods=(("fire", 0.25), ("lightning", 0.25), ("shadow", 0.25)),
        mw_resist_mods=(("fire", 0.35), ("lightning", 0.35), ("shadow", 0.35)),
        color_rgb=(255, 206, 92),
    ),
    # --- Focusing Crystals (instant staff recharge + arcane buffs, stack_group="crystal") ---
    ForgeRecipe(
        id="forge_quartz_prism",
        name="Quartz Focusing Prism",
        kind="crystal",
        rarity="uncommon",
        min_level=2,
        deposits=(("quartz", 2),),
        value_copper=48,
        description="A hand-faceted quartz prism that channels ambient mana back into spent staves.",
        duration_s=120.0,
        staff_recharge=4,
        mw_staff_recharge=6,
        charge_refresh_pct=7.0,
        mw_charge_refresh_pct=11.0,
        color_rgb=(196, 228, 255),
    ),
    ForgeRecipe(
        id="forge_amethyst_core",
        name="Amethyst Resonance Core",
        kind="crystal",
        rarity="rare",
        min_level=5,
        deposits=(("amethyst", 2),),
        value_copper=128,
        description="Humming violet crystal core that recharges staves and sharpens spellcraft.",
        duration_s=180.0,
        staff_recharge=8,
        mw_staff_recharge=12,
        spell_focus_pct=15.0,
        mw_spell_focus_pct=22.0,
        spell_cd_mult=0.92,
        mw_spell_cd_mult=0.88,
        color_rgb=(198, 114, 250),
    ),
    ForgeRecipe(
        id="forge_astral_lens",
        name="Sun-Cut Astral Lens",
        kind="crystal",
        rarity="mythic",
        min_level=8,
        deposits=(("sunstone", 1), ("amethyst", 1)),
        value_copper=245,
        description="An ancient-style dual crystal lens that floods staves with power and hastens incantations.",
        duration_s=240.0,
        staff_recharge=14,
        mw_staff_recharge=20,
        stat_deltas=(("magic", 2),),
        mw_stat_deltas=(("magic", 3),),
        spell_focus_pct=25.0,
        mw_spell_focus_pct=35.0,
        spell_cd_mult=0.88,
        mw_spell_cd_mult=0.82,
        color_rgb=(248, 168, 255),
    ),
    # --- Forged Ammunition (yields real catalog bolts / pellets) ---
    ForgeRecipe(
        id="forge_copper_bolts",
        name="Copper-Tipped Bolts",
        kind="ammo",
        rarity="common",
        min_level=1,
        deposits=(("copper", 1),),
        value_copper=14,
        description="Hand-hammered copper quarrel tips fletched over the campfire.",
        ammo_item_id="bolts",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(212, 126, 70),
    ),
    ForgeRecipe(
        id="forge_silver_pellets",
        name="Silvered Sling Pellets",
        kind="ammo",
        rarity="uncommon",
        min_level=2,
        deposits=(("silver", 1),),
        value_copper=24,
        description="Dense cast silver shot molded for crisp sling arcs.",
        ammo_item_id="silver_shot_pellets",
        ammo_qty=30,
        mw_ammo_qty=45,
        color_rgb=(214, 226, 240),
    ),
    ForgeRecipe(
        id="forge_quartz_arrows",
        name="Fletched Bodkin Arrows",
        kind="ammo",
        rarity="common",
        min_level=1,
        deposits=(("quartz", 1),),
        value_copper=14,
        description="Straight ashwood arrows tipped with knapped stone-and-iron bodkin points.",
        ammo_item_id="arrows",
        ammo_qty=30,
        mw_ammo_qty=45,
        color_rgb=(228, 210, 168),
    ),
    ForgeRecipe(
        id="forge_iron_shot_pellets",
        name="Cast Iron Sling Pellets",
        kind="ammo",
        rarity="common",
        min_level=1,
        deposits=(("copper", 1), ("quartz", 1)),
        value_copper=22,
        description="Heavy cast iron pellets ground round against quartz grit for truer arcs.",
        ammo_item_id="iron_shot_pellets",
        ammo_qty=30,
        mw_ammo_qty=45,
        color_rgb=(164, 172, 184),
    ),
    ForgeRecipe(
        id="forge_steel_broadhead_arrows",
        name="Steel Broadhead Arrows",
        kind="ammo",
        rarity="uncommon",
        min_level=2,
        deposits=(("copper", 1), ("silver", 1)),
        value_copper=36,
        description="Tempered armor-piercing broadheads forged for hunting and delve skirmishes.",
        ammo_item_id="steel_broadhead_arrows",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(206, 214, 224),
    ),
    ForgeRecipe(
        id="forge_barbed_bolts",
        name="Barbed Steel Bolts",
        kind="ammo",
        rarity="uncommon",
        min_level=2,
        deposits=(("copper", 2), ("silver", 1)),
        value_copper=38,
        description="Heavy barbed steel quarrels hammered to punch cleanly through hide and mail.",
        ammo_item_id="barbed_bolts",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(198, 206, 218),
    ),
    ForgeRecipe(
        id="forge_silvered_arrows",
        name="Silvered Arrows",
        kind="ammo",
        rarity="rare",
        min_level=3,
        deposits=(("silver", 1), ("quartz", 1)),
        value_copper=64,
        description="Silver-jacketed arrowheads that bite deep into restless undead.",
        ammo_item_id="silvered_arrows",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(224, 236, 250),
    ),
    ForgeRecipe(
        id="forge_silvered_bolts",
        name="Silvered Bolts",
        kind="ammo",
        rarity="rare",
        min_level=3,
        deposits=(("silver", 2), ("quartz", 1)),
        value_copper=72,
        description="Catacomb-ready silvered quarrels blessed against the grave.",
        ammo_item_id="silvered_bolts",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(222, 234, 248),
    ),
    ForgeRecipe(
        id="forge_ember_arrows",
        name="Ember-Tipped Arrows",
        kind="ammo",
        rarity="rare",
        min_level=4,
        deposits=(("copper", 1), ("gold", 1)),
        value_copper=78,
        description="Gilded incendiary arrowheads that ignite into fiery streaks upon release.",
        ammo_item_id="ember_arrows",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(255, 146, 58),
    ),
    ForgeRecipe(
        id="forge_frost_arrows",
        name="Frost-Tipped Arrows",
        kind="ammo",
        rarity="rare",
        min_level=4,
        deposits=(("quartz", 2), ("silver", 1)),
        value_copper=78,
        description="Quartz-chilled arrowheads that trail rime and slow struck targets.",
        ammo_item_id="frost_arrows",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(142, 224, 255),
    ),
    ForgeRecipe(
        id="forge_venom_arrows",
        name="Venom-Barbed Arrows",
        kind="ammo",
        rarity="rare",
        min_level=4,
        deposits=(("copper", 1), ("amethyst", 1)),
        value_copper=80,
        description="Grooved hunting arrows steeped in acrid mineral-and-bog venom.",
        ammo_item_id="venom_arrows",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(114, 218, 92),
    ),
    ForgeRecipe(
        id="forge_ember_bolts",
        name="Ember Bolts",
        kind="ammo",
        rarity="rare",
        min_level=4,
        deposits=(("copper", 2), ("gold", 1)),
        value_copper=82,
        description="Incendiary crossbow quarrels packed with hearth-resin and hot shavings.",
        ammo_item_id="ember_bolts",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(255, 136, 52),
    ),
    ForgeRecipe(
        id="forge_voltaic_bolts",
        name="Voltaic Bolts",
        kind="ammo",
        rarity="rare",
        min_level=5,
        deposits=(("silver", 1), ("amethyst", 1)),
        value_copper=86,
        description="Copper-and-amethyst coiled quarrels that discharge crackling lightning on hit.",
        ammo_item_id="voltaic_bolts",
        ammo_qty=25,
        mw_ammo_qty=40,
        color_rgb=(168, 212, 255),
    ),
    ForgeRecipe(
        id="forge_sunstone_piercer_arrows",
        name="Sunstone Piercer Arrows",
        kind="ammo",
        rarity="mythic",
        min_level=7,
        deposits=(("sunstone", 1), ("silver", 1)),
        value_copper=165,
        description="Masterwork sunstone-tipped war arrows that cleave heavy armor in solar fire.",
        ammo_item_id="sunstone_piercer_arrows",
        ammo_qty=20,
        mw_ammo_qty=35,
        color_rgb=(255, 206, 84),
    ),
    ForgeRecipe(
        id="forge_sunstone_siege_bolts",
        name="Sunstone Siege Bolts",
        kind="ammo",
        rarity="mythic",
        min_level=7,
        deposits=(("sunstone", 1), ("quartz", 1)),
        value_copper=170,
        description="Dense sunstone-cored siege quarrels built to pierce warlord plate.",
        ammo_item_id="sunstone_siege_bolts",
        ammo_qty=20,
        mw_ammo_qty=35,
        color_rgb=(255, 202, 78),
    ),
    # --- Faceted Socketable Gems (require mined minerals + Alchemy's Lapidary Flux) ---
    ForgeRecipe(
        id="forge_gem_ember_ruby",
        name="Cut Ember Ruby",
        kind="gem",
        rarity="uncommon",
        min_level=3,
        deposits=(("copper", 2),),
        value_copper=74,
        description="Facet copper-rich ore with Alchemy's Lapidary Flux to bind a socketable Ember Ruby.",
        ammo_item_id="gem_ember_ruby",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(232, 68, 62),
    ),
    ForgeRecipe(
        id="forge_gem_frost_sapphire",
        name="Cut Frost Sapphire",
        kind="gem",
        rarity="uncommon",
        min_level=3,
        deposits=(("quartz", 2),),
        value_copper=74,
        description="Steep quartz clusters in Lapidary Flux and facet a socketable Frost Sapphire.",
        ammo_item_id="gem_frost_sapphire",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(76, 152, 242),
    ),
    ForgeRecipe(
        id="forge_gem_venom_emerald",
        name="Cut Moss Emerald",
        kind="gem",
        rarity="uncommon",
        min_level=3,
        deposits=(("copper", 1), ("quartz", 1)),
        value_copper=76,
        description="Fuse verdigris copper and clear quartz in Lapidary Flux into a socketable Moss Emerald.",
        ammo_item_id="gem_venom_emerald",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(66, 198, 108),
    ),
    ForgeRecipe(
        id="forge_gem_gilded_topaz",
        name="Cut Gilded Topaz",
        kind="gem",
        rarity="rare",
        min_level=4,
        deposits=(("gold", 1),),
        value_copper=88,
        description="Clarify raw gold lode with Lapidary Flux into a lucky socketable Gilded Topaz.",
        ammo_item_id="gem_gilded_topaz",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(246, 202, 72),
    ),
    ForgeRecipe(
        id="forge_gem_ward_diamond",
        name="Cut Ward Diamond",
        kind="gem",
        rarity="rare",
        min_level=5,
        deposits=(("silver", 2),),
        value_copper=145,
        description="Compress silver-bound crystal with Lapidary Flux into a resilient Ward Diamond.",
        ammo_item_id="gem_ward_diamond",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(226, 240, 255),
    ),
    ForgeRecipe(
        id="forge_gem_astral_amethyst",
        name="Cut Astral Amethyst",
        kind="gem",
        rarity="rare",
        min_level=5,
        deposits=(("amethyst", 2),),
        value_copper=148,
        description="Star-cut amethyst geodes bathed in Lapidary Flux into a socketable Astral Amethyst.",
        ammo_item_id="gem_astral_amethyst",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(186, 98, 244),
    ),
    ForgeRecipe(
        id="forge_gem_blood_garnet",
        name="Cut Hearth Garnet",
        kind="gem",
        rarity="mythic",
        min_level=7,
        deposits=(("sunstone", 1),),
        value_copper=160,
        description="Quench sunstone in Alchemy's Lapidary Flux to facet a socketable Hearth Garnet.",
        ammo_item_id="gem_blood_garnet",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(196, 44, 72),
    ),
    ForgeRecipe(
        id="forge_gem_wyrdstone",
        name="Cut Wyrdstone",
        kind="gem",
        rarity="rare",
        min_level=4,
        deposits=(("wyrdstone", 1),),
        value_copper=92,
        description="Quench Cinderstead Wyrdstone in Alchemy's Lapidary Flux to facet a socketable Cut Wyrdstone.",
        ammo_item_id="gem_wyrdstone",
        ammo_qty=1,
        mw_ammo_qty=2,
        requires_catalyst="lapidary_flux",
        color_rgb=(118, 246, 94),
    ),
    # --- Essence-Bound Treatments (mined minerals + one essence from disenchanting, per batch) ---
    ForgeRecipe(
        id="forge_mote_whetstone",
        name="Mote-Honed Whetstone",
        kind="whetstone",
        rarity="uncommon",
        min_level=3,
        deposits=(("silver", 2),),
        value_copper=90,
        description="A silvered stone quickened with a Faded Mote; the edge it leaves hums softly.",
        duration_s=240.0,
        damage_bonus=9,
        mw_damage_bonus=12,
        requires_catalyst="faded_mote",
        color_rgb=(96, 178, 255),
    ),
    ForgeRecipe(
        id="forge_storied_plates",
        name="Storied Temper Plates",
        kind="plating",
        rarity="rare",
        min_level=5,
        deposits=(("gold", 1), ("quartz", 1)),
        value_copper=220,
        description="Gilt temper plates set with a Storied Shard, warding as their first owner once did.",
        duration_s=300.0,
        stat_deltas=(("vitality", 4),),
        mw_stat_deltas=(("vitality", 5),),
        resist_mods=(("water", 0.25), ("nature", 0.25), ("arcane", 0.25)),
        mw_resist_mods=(("water", 0.35), ("nature", 0.35), ("arcane", 0.35)),
        requires_catalyst="storied_shard",
        color_rgb=(186, 112, 255),
    ),
    ForgeRecipe(
        id="forge_hallowed_lens",
        name="Hallowed Focusing Lens",
        kind="crystal",
        rarity="mythic",
        min_level=8,
        deposits=(("amethyst", 2),),
        value_copper=320,
        description="Amethyst ground around a Hallowed Ember, pouring its light back into a spent stave.",
        duration_s=300.0,
        staff_recharge=18,
        mw_staff_recharge=24,
        stat_deltas=(("magic", 3),),
        mw_stat_deltas=(("magic", 4),),
        spell_focus_pct=30.0,
        mw_spell_focus_pct=40.0,
        spell_cd_mult=0.85,
        mw_spell_cd_mult=0.80,
        requires_catalyst="hallowed_ember",
        color_rgb=(255, 204, 72),
    ),
)

FORGE_RECIPE_BY_ID: dict[str, ForgeRecipe] = {r.id: r for r in FORGE_RECIPES}


def mineral_id_from_item_id(item_id: str) -> tuple[str, bool] | None:
    """Decode `min_<mineral_id>[_shiny]` -> `(mineral_id, is_shiny)`, or None if not a mineral item."""
    if not isinstance(item_id, str) or not item_id.startswith("min_"):
        return None
    rest = item_id[4:]
    shiny = rest.endswith("_shiny")
    if shiny:
        rest = rest[:-6]
    if rest not in MINERAL_BY_ID:
        return None
    return rest, shiny


# Essences double as Forge catalysts: rarity of the disenchanted item -> essence item id.
ESSENCE_BY_RARITY: dict[str, str] = {"magic": "rg_faded_mote", "renowned": "rg_storied_shard", "sacred": "rg_hallowed_ember"}
ESSENCE_CATALYSTS: frozenset[str] = frozenset(i[3:] for i in ESSENCE_BY_RARITY.values())


def catalyst_item_id(slug: str) -> str:
    """A pack item id that satisfies the catalyst `slug`."""
    return f"rg_{slug}" if slug in ESSENCE_CATALYSTS else f"pot_{slug}_d"


def catalyst_label(slug: str) -> str:
    return slug.replace("_", " ").title()


def catalyst_slug_from_item_id(item_id: str) -> tuple[str, bool] | None:
    """Return `(catalyst_slug, is_quintessence)` if `item_id` is a forge catalyst (Lapidary Flux or an essence)."""
    if isinstance(item_id, str) and item_id.startswith("rg_") and item_id[3:] in ESSENCE_CATALYSTS:
        return item_id[3:], False
    if not isinstance(item_id, str) or not item_id.startswith("pot_lapidary_flux_"):
        return None
    return "lapidary_flux", item_id.endswith("_q")


def is_forge_input(item_id: str) -> bool:
    """True when `item_id` is accepted by the Forge tray (mined mineral, Alchemy Lapidary Flux or an essence)."""
    return mineral_id_from_item_id(item_id) is not None or catalyst_slug_from_item_id(item_id) is not None


def deposit_counts_from_items(item_counts: dict[str, int]) -> tuple[dict[str, int], bool]:
    """Sum placed `min_*` items into `{deposit_type: count}` and return whether any shiny mineral was present."""
    pool: dict[str, int] = {}
    has_shiny = False
    for item_id, qty in item_counts.items():
        if qty <= 0:
            continue
        decoded = mineral_id_from_item_id(item_id)
        if decoded is not None:
            mid, is_shiny = decoded
            if is_shiny:
                has_shiny = True
            dep = MINERAL_BY_ID[mid].deposit_type
            pool[dep] = pool.get(dep, 0) + int(qty)
            continue
        cat = catalyst_slug_from_item_id(item_id)
        if cat is not None and cat[1]:
            has_shiny = True
    return pool, has_shiny


def catalyst_counts_from_items(item_counts: dict[str, int]) -> dict[str, int]:
    """Count catalysts (`lapidary_flux` vials, essences) placed in the Forge tray."""
    cats: dict[str, int] = {}
    for item_id, qty in item_counts.items():
        if qty <= 0:
            continue
        cat = catalyst_slug_from_item_id(item_id)
        if cat is not None:
            cats[cat[0]] = cats.get(cat[0], 0) + int(qty)
    return cats


def match_forge_recipe(item_counts: dict[str, int]) -> tuple[ForgeRecipe, int, bool] | None:
    """Match an exact multiple (`1..MAX_FORGE_BATCH`) of a `ForgeRecipe`'s deposit (+ optional catalyst) requirements.

    Returns `(recipe, batch_count, has_shiny)` or `None` if no recipe matches cleanly.
    """
    pool, has_shiny = deposit_counts_from_items(item_counts)
    cats = catalyst_counts_from_items(item_counts)
    if not pool:
        return None
    best: tuple[ForgeRecipe, int] | None = None
    for recipe in FORGE_RECIPES:
        req = recipe.req_dict
        if set(pool.keys()) != set(req.keys()):
            continue
        if recipe.requires_catalyst:
            if set(cats.keys()) != {recipe.requires_catalyst}:
                continue
        elif cats:
            continue
        k: int | None = None
        ok = True
        for dep, need in req.items():
            have = pool.get(dep, 0)
            if have < need or have % need != 0:
                ok = False
                break
            mult = have // need
            if k is None:
                k = mult
            elif k != mult:
                ok = False
                break
        if ok and k is not None and recipe.requires_catalyst:
            if cats.get(recipe.requires_catalyst, 0) != k:
                ok = False
        if ok and k is not None and 1 <= k <= MAX_FORGE_BATCH:
            if best is None or recipe.total_inputs > best[0].total_inputs:
                best = (recipe, k)
    if best is None:
        return None
    return best[0], best[1], has_shiny


def forge_success_chance(mining_level: int, recipe: ForgeRecipe) -> float:
    return max(0.50, min(0.98, 0.76 + 0.04 * (int(mining_level) - int(recipe.min_level))))


def forge_masterwork_chance(mining_level: int, recipe: ForgeRecipe, has_shiny: bool = False) -> float:
    if int(mining_level) < int(recipe.min_level):
        base = 0.0
    else:
        base = min(0.80, 0.08 * (int(mining_level) - int(recipe.min_level) + 1))
    if has_shiny:
        base = min(0.95, base + SHINY_MASTERWORK_BONUS)
    return base


@dataclass(frozen=True)
class ForgeResult:
    recipe: ForgeRecipe | None
    batches: int
    normal: int
    masterwork: int
    failed: int
    outputs: tuple[tuple[str, int], ...]       # ((item_id, quantity), ...)
    xp_gained: int
    leveled_up: bool
    new_level: int


def forge(
    profile: PlayerProfile,
    item_counts: dict[str, int],
    rng: random.Random | None = None,
) -> ForgeResult:
    """Forge placed minerals using the player's Mining skill and award Mining XP."""
    rng = rng or random.Random()
    prof = profile.get_profession("mining")
    lv = prof.level
    matched = match_forge_recipe(item_counts)
    if matched is None:
        return ForgeResult(None, 0, 0, 0, 0, (), 0, False, lv)

    recipe, batches, has_shiny = matched
    succ_p = forge_success_chance(lv, recipe)
    mw_p = forge_masterwork_chance(lv, recipe, has_shiny=has_shiny)
    normal = 0
    masterwork = 0
    failed = 0
    out_counts: dict[str, int] = {}

    for _ in range(batches):
        if rng.random() > succ_p:
            failed += 1
            continue
        is_mw = rng.random() < mw_p
        if is_mw:
            masterwork += 1
        else:
            normal += 1
        profile.get_record(recipe.id).record_catch(1.0, is_shiny=is_mw, biome=recipe.kind)
        if recipe.kind in ("ammo", "gem"):
            qty = recipe.mw_ammo_qty if is_mw else recipe.ammo_qty
            out_counts[recipe.ammo_item_id] = out_counts.get(recipe.ammo_item_id, 0) + qty
        else:
            out_id = f"{recipe.id}_mw" if is_mw else recipe.id
            out_counts[out_id] = out_counts.get(out_id, 0) + 1

    base_xp = RARITY_XP.get(recipe.rarity, 10)
    xp = normal * base_xp + masterwork * int(round(base_xp * 1.5)) + failed * max(2, base_xp // 4)
    leveled_up = False
    if xp > 0:
        before_lv = prof.level
        prof.add_xp(xp)
        leveled_up = prof.level > before_lv

    return ForgeResult(
        recipe=recipe,
        batches=batches,
        normal=normal,
        masterwork=masterwork,
        failed=failed,
        outputs=tuple(out_counts.items()),
        xp_gained=xp,
        leveled_up=leveled_up,
        new_level=prof.level,
    )


def format_deposit_pool(pool: dict[str, int]) -> str:
    """Short human-readable summary of placed deposit types for the Forge UI."""
    if not pool:
        return ""
    parts = []
    for dep in sorted(pool.keys()):
        label = DEPOSIT_TYPES[dep].label.split()[0] if dep in DEPOSIT_TYPES else dep.title()
        parts.append(f"{label} x{pool[dep]}")
    return ", ".join(parts)


# --- Gear Salvage & Smelting --------------------------------------------------------------------------------
SALVAGEABLE_CATEGORIES: frozenset[str] = frozenset({"weapon", "armor", "shield", "trinket"})
_SALVAGE_XP: dict[str, int] = {"common": 6, "magic": 14, "renowned": 30, "sacred": 60}


HIGH_ROLL_QUALITY: float = 0.75      # Renowned/Sacred gear rolled this well yields a second essence


def is_salvageable(item: object) -> bool:
    """True when an `InventoryItem` is unequipped non-stackable gear that can be smelted/salvaged."""
    if item is None or bool(getattr(item, "equipped", False)) or bool(getattr(item, "stackable", False)):
        return False
    if str(getattr(item, "subtype", "") or "").lower() == "pet":  # familiar charms are never broken down
        return False
    return str(getattr(item, "category", "") or "").lower() in SALVAGEABLE_CATEGORIES


def is_disenchantable(item: object) -> bool:
    """True for Magic-or-better salvageable gear, which also yields an essence."""
    return is_salvageable(item) and str(getattr(item, "rarity", "") or "").lower() in ESSENCE_BY_RARITY


def needs_salvage_confirm(item: object) -> bool:
    """Gear that must never be destroyed on a single click: Magic-or-better, or socketed."""
    return is_disenchantable(item) or int(getattr(item, "sockets", 0) or 0) > 0 or bool(getattr(item, "socketed_gems", None))


def essence_yield(item: object) -> tuple[str, int] | None:
    rarity = str(getattr(item, "rarity", "") or "").lower()
    essence = ESSENCE_BY_RARITY.get(rarity)
    if essence is None:
        return None
    high = rarity != "magic" and float(getattr(item, "roll_quality", -1.0)) >= HIGH_ROLL_QUALITY
    return essence, 2 if high else 1


def _first_mineral_of(deposit_type: str) -> str:
    for m in MINERAL_BY_ID.values():
        if m.deposit_type == deposit_type:
            return m.id
    return next(iter(MINERAL_BY_ID.keys()))


@dataclass(frozen=True)
class SalvageResult:
    items_salvaged: int
    outputs: tuple[tuple[str, int], ...]       # ((item_id, qty), ...)
    xp_gained: int
    leveled_up: bool
    new_level: int


def _gear_class_of(it: object) -> str:
    ac = str(getattr(it, "armor_class", "") or "").lower()
    if ac in ("caster", "leather", "fighter"):
        return ac
    sub = str(getattr(it, "subtype", "") or "").lower()
    for prefix in ("caster", "leather", "fighter"):
        if sub.startswith(prefix):
            return prefix
    return ""


def page_odds_preview(items: list[object], book: Spellbook) -> str:
    """One line per spell these items could teach, with this break-down's first-roll page chance."""
    lines = [
        f"Page of {SPELL_CATALOG[sid].name}: {page_chance(sid, book.page_misses.get(sid, 0)) * 100:.0f}%"
        for sid in eligible_page_spells(items, book)
    ]
    if len(lines) > 2:
        lines = [lines[0], f"and {len(lines) - 1} more possible pages"]
    return "\n".join(lines)


def salvage_preview(items: list[object]) -> str:
    """Short preview string for the Forge UI when salvageable gear is placed."""
    n = len(items)
    if n == 0:
        return ""
    verb = "Disenchant" if any(is_disenchantable(it) for it in items) else "Salvage"
    kinds: set[str] = set()
    for it in items:
        cat = str(getattr(it, "category", "") or "").lower()
        sub = str(getattr(it, "subtype", "") or "").lower()
        ac = _gear_class_of(it)
        if cat == "trinket" or ac == "caster" or sub == "staff":
            kinds.add("crystals & dust")
        elif ac == "leather" and cat == "armor":
            kinds.add("ore & hides")
        elif ac == "leather" or sub in ("bow", "crossbow", "slingshot"):
            kinds.add("ore & herbs")
        else:
            kinds.add("smelted ore")
    if verb == "Disenchant":
        kinds.add("essences")
    return f"{verb} {n} gear -> " + ", ".join(sorted(kinds))


def salvage_outputs(mining_level: int, items: list[object], rng: random.Random, book: Spellbook | None = None) -> dict[str, int]:
    """What breaking down `items` returns, without awarding XP. Socketed gems always come back intact.

    With a `book`, spell-bearing gear may also drop Spell Pages; the book is read, never changed.
    """
    from assets.professions.herbalism import HERB_CATALOG

    out_counts: dict[str, int] = {}

    copper_id = _first_mineral_of("copper")
    silver_id = _first_mineral_of("silver")
    gold_id = _first_mineral_of("gold")
    quartz_id = _first_mineral_of("quartz")
    amethyst_id = _first_mineral_of("amethyst")
    sunstone_id = _first_mineral_of("sunstone")
    common_herb_id = f"ing_{HERB_CATALOG[0].id}" if HERB_CATALOG else ""

    for it in items:
        if not is_salvageable(it):
            continue
        for gem_id in getattr(it, "socketed_gems", None) or ():
            out_counts[gem_id] = out_counts.get(gem_id, 0) + 1
        essence = essence_yield(it)
        if essence is not None:
            out_counts[essence[0]] = out_counts.get(essence[0], 0) + essence[1]
        rarity = str(getattr(it, "rarity", "common") or "common").lower()
        cat = str(getattr(it, "category", "") or "").lower()
        sub = str(getattr(it, "subtype", "") or "").lower()
        ac = _gear_class_of(it)

        shiny_p = min(0.30, 0.04 + 0.02 * mining_level) if rarity in ("magic", "renowned", "sacred") else 0.0
        shiny_suffix = "_shiny" if (shiny_p > 0.0 and rng.random() < shiny_p) else ""

        if cat == "trinket" or ac == "caster" or sub in ("staff", "wand"):
            base_min = amethyst_id if rarity in ("renowned", "sacred") else quartz_id
            qty = 2 if rarity in ("renowned", "sacred") else 1
            iid = f"min_{base_min}{shiny_suffix}"
            out_counts[iid] = out_counts.get(iid, 0) + qty
            if sub in ("staff", "wand"):
                wood_id = "wood_oak" if rarity in ("renowned", "sacred") else "wood_pine"
                out_counts[wood_id] = out_counts.get(wood_id, 0) + 1
            if rarity in ("magic", "renowned", "sacred"):
                reag = "rg_moonstone_dust" if rarity != "sacred" else "rg_amber_resin"
                out_counts[reag] = out_counts.get(reag, 0) + 1
        elif ac == "leather" or sub in ("bow", "crossbow", "slingshot"):
            # Leather armor gives back hides; bows, crossbows and slings give back timber.
            if ac == "leather" and cat == "armor":
                soft_id = "hide_small_pelt"
            elif sub in ("bow", "crossbow", "slingshot"):
                soft_id = "wood_oak" if rarity in ("renowned", "sacred") else "wood_pine"
            else:
                soft_id = common_herb_id
            base_min = silver_id if rarity in ("magic", "renowned", "sacred") else copper_id
            iid = f"min_{base_min}{shiny_suffix}"
            out_counts[iid] = out_counts.get(iid, 0) + 1
            if soft_id:
                out_counts[soft_id] = out_counts.get(soft_id, 0) + (2 if rarity != "common" else 1)
        else:
            if rarity == "sacred":
                base_min, qty = sunstone_id, 2
            elif rarity == "renowned":
                base_min, qty = gold_id, 2
            elif rarity == "magic":
                base_min, qty = silver_id, 2
            else:
                base_min, qty = copper_id, 2
            iid = f"min_{base_min}{shiny_suffix}"
            out_counts[iid] = out_counts.get(iid, 0) + qty
            if rarity in ("renowned", "sacred"):
                out_counts["rg_silver_filings"] = out_counts.get("rg_silver_filings", 0) + 1
    if book is not None:  # rolled last, so pages never shift the material rolls above
        for sid in roll_pages([it for it in items if is_salvageable(it)], book, rng)[0]:
            out_counts[page_item_id(sid)] = 1
    return out_counts


def salvage_gear(
    profile: PlayerProfile,
    items: list[object],
    rng: random.Random | None = None,
) -> SalvageResult:
    """Break down unequipped gear into minerals, herbs, catalysts, essences, gems and Spell Pages; awards Mining XP.

    Yields are tuned strictly below vendor gear buy prices so buying gear to salvage is never profitable.
    """
    prof = profile.get_profession("mining")
    gear = [it for it in items if is_salvageable(it)]
    rng = rng or random.Random()
    book = profile.spellbook
    out_counts = salvage_outputs(prof.level, gear, rng)
    dropped, book.page_misses = roll_pages(gear, book, rng)
    for sid in dropped:
        out_counts[page_item_id(sid)] = 1
    salvaged = len(gear)
    xp = sum(_SALVAGE_XP.get(str(getattr(it, "rarity", "common") or "common").lower(), 6) for it in gear)

    leveled_up = False
    if xp > 0:
        before_lv = prof.level
        prof.add_xp(xp)
        leveled_up = prof.level > before_lv

    return SalvageResult(
        items_salvaged=salvaged,
        outputs=tuple(out_counts.items()),
        xp_gained=xp,
        leveled_up=leveled_up,
        new_level=prof.level,
    )
