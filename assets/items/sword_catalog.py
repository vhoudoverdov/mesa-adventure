"""30 spec-driven medieval swords spanning every rarity (10 Common, 10 Magic, 6 Renowned, 4 Sacred).

Unlike `MagicSwordItem` (a handful of hand-built Arcane Edge blades) these are plain *swords*: their damage is
physical (Slashing / Piercing). A small minority may roll an **elemental edge** at creation time: bonus damage of
one (rarely two) element(s) stored in the slot's `stats` as `"<Element> Damage": "+lo-hi"`. The sword is not a magic
weapon; the edge is a rare extra. Only specs that declare an `EdgeSpec` can ever roll one, and each such roll has a
`chance` below 1, so most copies are purely physical. See `core.elements.parse_elemental_edges` for the combat side.

Every spec pins its own level + stat requirements (`ItemRequirements` consults `CatalogSwordItem.requirements`)
and a raw `base_copper` (appraised through `core.economy`: Common x6, Magic x15, Renowned x24, Sacred x42).
Visuals (2D icon, held mesh, Wiki diorama) are generated from each spec's `SwordVisual`, so there is no per-sword art.

No real-world country, region, people or named historic sword appears in any name or description
(enforced by `test_magic_and_renowned_item_rolls_pricing_and_no_real_countries`).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from assets.items.base import ItemRarity, SwordItem
from assets.items.rolls import StatRollSpec, compute_rolled_value_copper, roll_stat_specs
from core.elements import Element, edge_stat_label, format_edge_value

RGB = tuple[int, int, int]

# Copper of extra appraisal per average point of elemental edge damage (legacy scale, like rolled stat points).
EDGE_VALUE_PER_POINT = 14


@dataclass(frozen=True)
class SwordVisual:
    """Parametric look shared by the 2D icon, the 3D held mesh and the Wiki diorama."""

    blade_len: float = 0.95        # held-mesh blade length (grip/guard excluded); ~0.65 dagger-like .. 1.55 greatsword
    blade_w: float = 0.13          # blade width
    curve: float = 0.0             # 0 straight .. ~0.4 strongly curved (blade bends toward +X)
    wavy: bool = False             # rippling (flame-bladed) edge
    guard: str = "cross"           # cross | short | wide | winged | disc | basket
    pommel: str = "round"          # round | disc | wheel | spike
    blade_rgb: RGB = (206, 216, 232)
    trim_rgb: RGB = (214, 172, 72)   # guard (+ pommel fallback)
    grip_rgb: RGB = (96, 62, 40)
    glow_rgb: RGB | None = None      # luminous fuller (unlit) for enchanted-looking blades
    pommel_rgb: RGB | None = None    # optional distinct pommel metal/gem tint


@dataclass(frozen=True)
class EdgeSpec:
    """Rare elemental bonus damage a sword *may* roll.

    `elements` is the pool one element is drawn from; with probability `dual_chance` a second, different element
    is added. Each edge rolls `lo` in `lo_range` and `hi = lo + span`.
    """

    elements: tuple[Element, ...]
    chance: float
    lo_range: tuple[int, int]
    span: tuple[int, int] = (1, 3)
    dual_chance: float = 0.0


@dataclass(frozen=True)
class SwordSpec:
    id: str
    name: str
    rarity: ItemRarity
    base_copper: int
    min_range: tuple[int, int]
    max_range: tuple[int, int]
    two_handed: bool
    reach: float
    cooldown: float
    knockback: float
    style: str
    damage_type: str               # "Slashing" | "Piercing"
    req_level: int
    req_stats: tuple[tuple[str, int], ...]
    description: str
    visual: SwordVisual
    bonus_rolls: tuple[StatRollSpec, ...] = ()
    edge: EdgeSpec | None = None
    vendor_sold: bool = True


def _rolls(*specs: StatRollSpec) -> tuple[StatRollSpec, ...]:
    return tuple(specs)


C, M, R, S = ItemRarity.COMMON, ItemRarity.MAGIC, ItemRarity.RENOWNED, ItemRarity.SACRED
SLASH, PIERCE = "Slashing", "Piercing"

SWORD_SPECS: tuple[SwordSpec, ...] = (
    # ------------------------------------------------------------------------------------------ COMMON (10)
    SwordSpec(
        "arming_sword", "Arming Sword", C, 36, (4, 4), (8, 8), False, 2.65, 0.46, 3.4, "Cut and Thrust", SLASH,
        2, (("strength", 11),),
        "Plain double-edged knightly sidearm with a stout cruciform hilt, balanced for both cutting and thrusting.",
        SwordVisual(0.92, 0.12, guard="cross", pommel="round", trim_rgb=(176, 146, 82), grip_rgb=(112, 54, 42), pommel_rgb=(210, 174, 88)),
    ),
    SwordSpec(
        "seax", "Seax", C, 28, (3, 3), (7, 7), False, 2.35, 0.40, 2.8, "Broken-Back Cutter", SLASH,
        2, (("dexterity", 12),),
        "Heavy single-edged hunting blade with a thick back and an angled point, as handy at the table as in a scrap.",
        SwordVisual(0.70, 0.15, curve=0.10, guard="short", pommel="disc", trim_rgb=(132, 102, 64), grip_rgb=(188, 166, 126), pommel_rgb=(162, 124, 68)),
    ),
    SwordSpec(
        "hewing_messer", "Hewing Messer", C, 40, (4, 4), (8, 8), False, 2.55, 0.44, 3.5, "Hewing Cutter", SLASH,
        3, (("strength", 12),),
        "Broad single-edged war-knife grown to sword size, with a clipped point and a short thumb-notched guard.",
        SwordVisual(0.88, 0.17, curve=0.16, guard="short", pommel="disc", trim_rgb=(128, 134, 146), grip_rgb=(74, 52, 38), pommel_rgb=(178, 184, 196)),
    ),
    SwordSpec(
        "ox_tongue_cinquedea", "Ox-Tongue Cinquedea", C, 44, (4, 4), (9, 9), False, 2.35, 0.46, 3.6, "Broad Short Blade", SLASH,
        3, (("strength", 12),),
        "Short blade as wide at the hilt as a hand is across, tapering like an ox's tongue and etched with hunting scenes.",
        SwordVisual(0.66, 0.25, guard="cross", pommel="wheel", trim_rgb=(212, 162, 66), grip_rgb=(218, 206, 180), pommel_rgb=(168, 52, 58)),
    ),
    SwordSpec(
        "alley_cat_katzbalger", "Alley-Cat Katzbalger", C, 38, (4, 4), (8, 8), False, 2.40, 0.40, 3.2, "Close-Quarters Brawler", SLASH,
        3, (("strength", 12),),
        "Short, wide-waisted brawler's sword with a figure-eight guard, built for crowded shield walls and tavern floors.",
        SwordVisual(0.78, 0.15, curve=0.05, guard="basket", pommel="disc", trim_rgb=(138, 144, 158), grip_rgb=(54, 72, 56), pommel_rgb=(190, 142, 64)),
    ),
    SwordSpec(
        "spatha", "Spatha", C, 52, (5, 5), (9, 9), False, 2.85, 0.50, 3.7, "Long Riding Blade", SLASH,
        4, (("strength", 13),),
        "Long straight-bladed riding sword whose extra reach lets a mounted fighter cut down at those on foot.",
        SwordVisual(1.04, 0.12, guard="cross", pommel="disc", trim_rgb=(186, 128, 66), grip_rgb=(132, 82, 46), pommel_rgb=(216, 166, 78)),
    ),
    SwordSpec(
        "backsword", "Backsword", C, 56, (5, 5), (9, 9), False, 2.70, 0.47, 3.6, "Single-Edged Guarded", SLASH,
        4, (("strength", 13),),
        "Single-edged blade with a thick unsharpened back and a bar-and-ring hilt that shelters the whole hand.",
        SwordVisual(0.98, 0.13, guard="basket", pommel="round", trim_rgb=(104, 114, 132), grip_rgb=(46, 56, 84), pommel_rgb=(180, 188, 202)),
    ),
    SwordSpec(
        "rapier", "Rapier", C, 60, (3, 3), (7, 7), False, 3.05, 0.78, 3.0, "Thrusting", PIERCE,
        3, (("dexterity", 13),),
        "Slender needle-pointed duelling blade with a swept hilt, made for quick lunges and precise stabs.",
        SwordVisual(1.20, 0.07, guard="basket", pommel="wheel", trim_rgb=(210, 174, 82), grip_rgb=(118, 36, 52), pommel_rgb=(230, 198, 102)),
    ),
    SwordSpec(
        "bastard_sword", "Bastard Sword", C, 78, (6, 6), (11, 11), False, 2.95, 0.58, 4.0, "Hand-and-a-Half", SLASH,
        5, (("strength", 14),),
        "Hand-and-a-half sword with a long grip, swung one-handed on horseback or two-handed when the fight turns ugly.",
        SwordVisual(1.16, 0.14, guard="wide", pommel="wheel", trim_rgb=(142, 148, 162), grip_rgb=(52, 42, 40), pommel_rgb=(196, 158, 72)),
    ),
    SwordSpec(
        "flamberge", "Flamberge", C, 104, (7, 7), (13, 13), True, 3.30, 0.66, 4.8, "Wavy Greatsword", SLASH,
        5, (("strength", 15),),
        "Great two-handed blade ground into a rippling, flame-like wave so that every strike gouges and tears.",
        SwordVisual(1.50, 0.15, wavy=True, guard="winged", pommel="wheel", trim_rgb=(188, 132, 58), grip_rgb=(128, 38, 42), pommel_rgb=(224, 178, 76)),
    ),
    # ------------------------------------------------------------------------------------------- MAGIC (10)
    SwordSpec(
        "duskquench_seax", "Duskquench Seax", M, 190, (4, 6), (8, 10), False, 2.40, 0.38, 3.0, "Dusk-Quenched Cutter", SLASH,
        5, (("dexterity", 14),),
        "Dark-bladed seax quenched in twilight water; its edge seems to cut a little faster than the arm that swings it.",
        SwordVisual(0.72, 0.15, curve=0.10, guard="short", pommel="disc", blade_rgb=(104, 112, 150), trim_rgb=(134, 118, 186), grip_rgb=(54, 44, 82), glow_rgb=(128, 118, 220), pommel_rgb=(174, 152, 232)),
        _rolls(StatRollSpec("Swiftness", 4, 10, "+{v}%", 8)),
    ),
    SwordSpec(
        "wardwrights_arming_sword", "Wardwright's Arming Sword", M, 230, (5, 7), (9, 12), False, 2.65, 0.46, 3.5, "Warded Cruciform", SLASH,
        5, (("strength", 14),),
        "Arming sword whose crossguard is stamped with a row of tiny ward-marks, favoured by sentries who mean to go home.",
        SwordVisual(0.94, 0.12, guard="cross", pommel="round", blade_rgb=(214, 224, 238), trim_rgb=(176, 196, 224), grip_rgb=(44, 70, 118), pommel_rgb=(228, 194, 88)),
        _rolls(StatRollSpec("Max HP", 3, 8, "+{v}", 12)),
    ),
    SwordSpec(
        "gale_cutter_rapier", "Gale-Cutter Rapier", M, 250, (4, 5), (8, 10), False, 3.10, 0.72, 3.0, "Thrusting", PIERCE,
        6, (("dexterity", 15),),
        "Whip-thin rapier with a wind-polished blade; duellists swear it hums just before a lunge lands.",
        SwordVisual(1.22, 0.07, guard="basket", pommel="wheel", blade_rgb=(196, 226, 244), trim_rgb=(150, 188, 214), grip_rgb=(188, 206, 216), pommel_rgb=(112, 208, 246)),
        _rolls(StatRollSpec("Swiftness", 5, 12, "+{v}%", 8)),
        EdgeSpec((Element.LIGHTNING,), 0.30, (1, 2), (1, 2)),
    ),
    SwordSpec(
        "briar_thorn_messer", "Briar-Thorn Messer", M, 245, (6, 8), (10, 13), False, 2.55, 0.44, 3.6, "Thorned Cutter", SLASH,
        6, (("strength", 15),),
        "Hewing messer whose guard is forged as a knot of thorny briar; wounds from it itch and ache for days.",
        SwordVisual(0.90, 0.17, curve=0.16, guard="short", pommel="disc", blade_rgb=(170, 196, 164), trim_rgb=(92, 128, 70), grip_rgb=(74, 96, 52), pommel_rgb=(186, 152, 72)),
        _rolls(StatRollSpec("Vitality", 1, 3, "+{v} Vitality", 14)),
    ),
    SwordSpec(
        "tidebreaker_backsword", "Tidebreaker Backsword", M, 270, (6, 8), (11, 14), False, 2.70, 0.47, 3.8, "Surf-Hardened Guard", SLASH,
        7, (("strength", 16),),
        "Salt-grey backsword with a hand-guard shaped like a cresting wave, always faintly damp to the touch.",
        SwordVisual(1.00, 0.13, guard="basket", pommel="round", blade_rgb=(172, 200, 222), trim_rgb=(96, 150, 186), grip_rgb=(42, 82, 102), pommel_rgb=(150, 212, 232)),
        _rolls(StatRollSpec("Water Ward", 1, 3, "+{v} Water Ward", 10)),
        EdgeSpec((Element.WATER,), 0.30, (1, 3), (1, 2)),
    ),
    SwordSpec(
        "ironwake_spatha", "Ironwake Spatha", M, 290, (7, 9), (11, 14), False, 2.90, 0.50, 3.9, "Heavy Riding Blade", SLASH,
        7, (("strength", 16),),
        "Long, heavily fullered spatha that rings like a bell when it strikes mail, leaving riders' arms numb.",
        SwordVisual(1.06, 0.13, guard="cross", pommel="disc", blade_rgb=(184, 192, 208), trim_rgb=(120, 128, 144), grip_rgb=(92, 54, 42), pommel_rgb=(192, 156, 82)),
        _rolls(StatRollSpec("Strength", 1, 3, "+{v} Strength", 14)),
    ),
    SwordSpec(
        "gravediggers_katzbalger", "Gravedigger's Katzbalger", M, 235, (6, 8), (10, 12), False, 2.40, 0.40, 3.3, "Grave-Cold Brawler", SLASH,
        6, (("strength", 15),),
        "Squat brawler's sword blackened with grave-earth; the hand that carries it never quite warms.",
        SwordVisual(0.80, 0.15, curve=0.05, guard="basket", pommel="disc", blade_rgb=(120, 128, 140), trim_rgb=(88, 80, 100), grip_rgb=(54, 48, 56), pommel_rgb=(142, 126, 168)),
        _rolls(StatRollSpec("Shadow Ward", 1, 3, "+{v} Shadow Ward", 10)),
    ),
    SwordSpec(
        "candlelit_bastard_sword", "Candlelit Bastard Sword", M, 330, (7, 9), (12, 15), False, 3.00, 0.58, 4.1, "Vigil-Blessed Hand-and-a-Half", SLASH,
        8, (("strength", 16), ("magic", 12)),
        "Hand-and-a-half sword left to gutter under chapel candles for a hundred nights; a steady glow lingers in the steel.",
        SwordVisual(1.18, 0.14, guard="wide", pommel="wheel", blade_rgb=(236, 232, 214), trim_rgb=(226, 190, 96), grip_rgb=(208, 194, 162), glow_rgb=(255, 224, 140), pommel_rgb=(248, 212, 112)),
        _rolls(StatRollSpec("Spell Focus", 4, 10, "+{v}%", 6)),
    ),
    SwordSpec(
        "embertongue_flamberge", "Ember-Tongue Flamberge", M, 400, (9, 11), (14, 18), True, 3.35, 0.66, 5.0, "Smouldering Wave-Blade", SLASH,
        8, (("strength", 17),),
        "Rippling greatsword whose wave-ground edge stays warm long after a fight, as if still glowing from the forge.",
        SwordVisual(1.52, 0.15, wavy=True, guard="winged", pommel="wheel", blade_rgb=(214, 168, 140), trim_rgb=(172, 88, 52), grip_rgb=(64, 34, 30), glow_rgb=(255, 130, 60), pommel_rgb=(232, 126, 54)),
        _rolls(StatRollSpec("Fire Ward", 1, 3, "+{v} Fire Ward", 10)),
        EdgeSpec((Element.FIRE,), 0.30, (1, 3), (1, 3)),
    ),
    SwordSpec(
        "moonlit_cinquedea", "Moonlit Cinquedea", M, 210, (5, 7), (9, 11), False, 2.35, 0.45, 3.5, "Silvered Broad Blade", SLASH,
        5, (("strength", 13), ("magic", 12)),
        "Broad short blade polished until it holds a pale, cool light like a winter moon on still water.",
        SwordVisual(0.68, 0.25, guard="cross", pommel="wheel", blade_rgb=(214, 226, 248), trim_rgb=(180, 190, 226), grip_rgb=(62, 68, 108), glow_rgb=(170, 190, 255), pommel_rgb=(212, 224, 255)),
        _rolls(StatRollSpec("Moonlit Insight", 1, 3, "+{v} Magic", 14)),
    ),
    # ----------------------------------------------------------------------------------------- RENOWNED (6)
    SwordSpec(
        "dawnbringer_longsword", "Dawnbringer Longsword", R, 620, (9, 12), (15, 19), False, 3.05, 0.56, 4.2, "Sunrise Cruciform", SLASH,
        10, (("strength", 19),),
        "A knightly longsword gilded along the fuller, carried at the head of dawn marches by an order long since disbanded.",
        SwordVisual(1.22, 0.14, guard="wide", pommel="wheel", blade_rgb=(240, 236, 220), trim_rgb=(240, 196, 80), grip_rgb=(176, 66, 48), glow_rgb=(255, 214, 120), pommel_rgb=(252, 224, 116)),
        _rolls(StatRollSpec("Max HP", 4, 9, "+{v}", 12), StatRollSpec("Strength", 1, 3, "+{v} Strength", 14)),
        EdgeSpec((Element.HOLY, Element.FIRE), 0.50, (2, 4), (1, 3), 0.20),
        vendor_sold=False,
    ),
    SwordSpec(
        "widowmaker_bastard_sword", "Widowmaker Bastard Sword", R, 700, (10, 13), (16, 21), False, 3.05, 0.58, 4.4, "Grim Hand-and-a-Half", SLASH,
        11, (("strength", 20),),
        "Black-bladed hand-and-a-half sword with forty tally-notches filed into its guard, none of them for victories at sea.",
        SwordVisual(1.20, 0.15, guard="wide", pommel="spike", blade_rgb=(88, 90, 110), trim_rgb=(140, 40, 52), grip_rgb=(42, 34, 46), glow_rgb=(150, 70, 190), pommel_rgb=(186, 58, 76)),
        _rolls(StatRollSpec("Strength", 2, 4, "+{v} Strength", 14), StatRollSpec("Shadow Ward", 1, 3, "+{v} Shadow Ward", 10)),
        EdgeSpec((Element.SHADOW, Element.NATURE), 0.50, (2, 4), (1, 3), 0.15),
        vendor_sold=False,
    ),
    SwordSpec(
        "verdant_court_rapier", "Verdant Court Rapier", R, 640, (8, 10), (14, 18), False, 3.15, 0.70, 3.2, "Thrusting", PIERCE,
        12, (("dexterity", 21),),
        "Courtly rapier with a hilt woven of living-looking green gold, said to keep leaves in its pommel through winter.",
        SwordVisual(1.26, 0.07, guard="basket", pommel="wheel", blade_rgb=(204, 232, 206), trim_rgb=(104, 188, 96), grip_rgb=(54, 96, 56), glow_rgb=(120, 230, 130), pommel_rgb=(220, 190, 82)),
        _rolls(StatRollSpec("Dexterity", 2, 4, "+{v} Dexterity", 14), StatRollSpec("Max HP", 3, 7, "+{v}", 12)),
        EdgeSpec((Element.NATURE, Element.HOLY), 0.45, (2, 4), (1, 3), 0.15),
        vendor_sold=False,
    ),
    SwordSpec(
        "kingsblood_sword_of_state", "Kingsblood Sword of State", R, 1100, (11, 14), (19, 24), True, 3.25, 0.66, 4.6, "Ceremonial Greatsword", SLASH,
        12, (("strength", 22),),
        "Towering ceremonial sword of a lost dynasty, its crimson-wrapped grip and gilded quillons fit for coronations and for war.",
        SwordVisual(1.46, 0.17, guard="wide", pommel="wheel", blade_rgb=(226, 230, 240), trim_rgb=(242, 200, 84), grip_rgb=(136, 30, 44), pommel_rgb=(188, 42, 58)),
        _rolls(StatRollSpec("Strength", 3, 5, "+{v} Strength", 14), StatRollSpec("Max HP", 6, 12, "+{v}", 12)),
        vendor_sold=False,
    ),
    SwordSpec(
        "stormcallers_flamberge", "Stormcaller's Flamberge", R, 820, (13, 16), (21, 27), True, 3.40, 0.68, 5.0, "Tempest Wave-Blade", SLASH,
        13, (("strength", 24),),
        "Wave-bladed greatsword whose ripples are said to be frozen thunderclaps; the air crackles around a swing.",
        SwordVisual(1.55, 0.16, wavy=True, guard="winged", pommel="wheel", blade_rgb=(184, 200, 232), trim_rgb=(112, 130, 190), grip_rgb=(46, 56, 98), glow_rgb=(150, 200, 255), pommel_rgb=(162, 206, 252)),
        _rolls(StatRollSpec("Stride", 1, 2, "+{v}%", 8), StatRollSpec("Strength", 2, 4, "+{v} Strength", 14)),
        EdgeSpec((Element.LIGHTNING, Element.WATER), 0.50, (2, 5), (1, 3), 0.25),
        vendor_sold=False,
    ),
    SwordSpec(
        "hoarfrost_greatblade", "Hoarfrost Greatblade", R, 900, (14, 17), (22, 28), True, 3.45, 0.72, 5.2, "Rime-Crusted Greatsword", SLASH,
        14, (("strength", 25),),
        "Massive two-handed blade that never loses its coat of rime; the grip is wrapped to spare the wielder's hands.",
        SwordVisual(1.58, 0.17, guard="winged", pommel="disc", blade_rgb=(204, 226, 244), trim_rgb=(122, 160, 200), grip_rgb=(206, 218, 228), glow_rgb=(170, 230, 255), pommel_rgb=(176, 226, 252)),
        _rolls(StatRollSpec("Water Ward", 2, 4, "+{v} Water Ward", 10), StatRollSpec("Max HP", 5, 10, "+{v}", 12)),
        EdgeSpec((Element.WATER, Element.TIME), 0.50, (2, 5), (1, 4), 0.20),
        vendor_sold=False,
    ),
    # ------------------------------------------------------------------------------------------- SACRED (4)
    SwordSpec(
        "sunfall_greatsword", "Sunfall Greatsword", S, 1000, (20, 24), (32, 40), True, 3.60, 0.74, 5.6, "Radiant Greatsword", SLASH,
        22, (("strength", 29),),
        "A colossal blade beaten from a fallen sunstone; its edge blazes whenever a darkness is near.",
        SwordVisual(1.66, 0.19, guard="winged", pommel="wheel", blade_rgb=(255, 238, 190), trim_rgb=(255, 204, 72), grip_rgb=(164, 54, 42), glow_rgb=(255, 190, 70), pommel_rgb=(255, 236, 130)),
        _rolls(StatRollSpec("Strength", 4, 7, "+{v} Strength", 14), StatRollSpec("Vitality", 3, 6, "+{v} Vitality", 14), StatRollSpec("Max HP", 10, 18, "+{v}", 12)),
        EdgeSpec((Element.HOLY, Element.FIRE), 0.70, (3, 6), (2, 4), 0.40),
        vendor_sold=False,
    ),
    SwordSpec(
        "voidcleaver", "Voidcleaver", S, 1150, (21, 25), (34, 42), True, 3.60, 0.76, 5.8, "Starless Greatsword", SLASH,
        24, (("strength", 31),),
        "Greatsword of lightless metal that seems to swallow the light around it and part the air with a faint moan.",
        SwordVisual(1.68, 0.19, guard="winged", pommel="spike", blade_rgb=(52, 50, 74), trim_rgb=(122, 76, 190), grip_rgb=(36, 28, 52), glow_rgb=(170, 100, 240), pommel_rgb=(186, 118, 250)),
        _rolls(StatRollSpec("Strength", 5, 8, "+{v} Strength", 14), StatRollSpec("Shadow Ward", 2, 4, "+{v} Shadow Ward", 10), StatRollSpec("Max HP", 10, 18, "+{v}", 12)),
        EdgeSpec((Element.SHADOW, Element.ARCANE), 0.70, (3, 6), (2, 4), 0.40),
        vendor_sold=False,
    ),
    SwordSpec(
        "tempest_crowned_rapier", "Tempest-Crowned Rapier", S, 850, (14, 17), (24, 30), False, 3.30, 0.66, 3.4, "Thrusting", PIERCE,
        20, (("dexterity", 27),),
        "A rapier whose swept hilt is crowned with storm-glass; every lunge is followed a heartbeat later by thunder.",
        SwordVisual(1.32, 0.08, guard="basket", pommel="wheel", blade_rgb=(214, 232, 255), trim_rgb=(120, 170, 240), grip_rgb=(42, 62, 112), glow_rgb=(140, 210, 255), pommel_rgb=(234, 206, 104)),
        _rolls(StatRollSpec("Dexterity", 4, 7, "+{v} Dexterity", 14), StatRollSpec("Swiftness", 8, 16, "+{v}%", 8)),
        EdgeSpec((Element.LIGHTNING, Element.WATER), 0.70, (3, 5), (2, 4), 0.40),
        vendor_sold=False,
    ),
    SwordSpec(
        "worldroot_spatha", "Worldroot Spatha", S, 900, (16, 19), (26, 32), False, 3.10, 0.54, 4.6, "Living-Root Riding Blade", SLASH,
        21, (("strength", 28),),
        "Long blade grown, not forged, from the heartwood of the oldest root; leaf-green light pulses slowly along its length.",
        SwordVisual(1.20, 0.14, guard="cross", pommel="round", blade_rgb=(176, 212, 150), trim_rgb=(126, 92, 52), grip_rgb=(78, 112, 60), glow_rgb=(140, 255, 150), pommel_rgb=(162, 224, 124)),
        _rolls(StatRollSpec("Vitality", 4, 7, "+{v} Vitality", 14), StatRollSpec("Max HP", 10, 20, "+{v}", 12), StatRollSpec("All Wards", 1, 2, "+{v}", 20)),
        EdgeSpec((Element.NATURE, Element.HOLY), 0.70, (3, 6), (2, 4), 0.40),
        vendor_sold=False,
    ),
)


class CatalogSwordItem(SwordItem):
    """Spec-driven `SwordItem` (Common: fixed stats; Magic and above: rolled damage, bonus stats, rare elemental edge)."""

    def __init__(self, spec: SwordSpec) -> None:
        self._spec = spec
        self.reach = spec.reach
        self.cooldown = spec.cooldown
        self.knockback = spec.knockback
        self.primary_rgb = spec.visual.blade_rgb
        self.accent_rgb = spec.visual.trim_rgb
        self.visual = spec.visual
        self.vendor_sold = spec.vendor_sold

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
        return self._spec.id

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def min_damage(self) -> int:
        return self._spec.min_range[0]

    @property
    def max_damage(self) -> int:
        return self._spec.max_range[0]

    @property
    def requirements(self) -> tuple[int, dict[str, int]]:
        """Pinned `(level, {stat: total})` consumed by `core.item_requirements`."""
        return self._spec.req_level, dict(self._spec.req_stats)

    @property
    def _is_rolled(self) -> bool:
        return self._spec.rarity != ItemRarity.COMMON

    @property
    def stats(self) -> dict[str, str]:
        sp = self._spec
        mn_lo, mn_hi = sp.min_range
        mx_lo, mx_hi = sp.max_range
        if self._is_rolled:
            dmg = f"{mn_lo}..{mn_hi} - {mx_lo}..{mx_hi} {sp.damage_type}"
        else:
            dmg = f"{mn_lo}-{mx_lo} {sp.damage_type}"
        out: dict[str, str] = {
            "Hands": "Two-Handed" if sp.two_handed else "One-Handed",
            "Damage": dmg,
            "Reach": f"{sp.reach:.1f}u Melee",
            "Style": sp.style,
        }
        for roll in sp.bonus_rolls:
            out[roll.label] = f"{roll.fmt.format(v=roll.min_val)} to {roll.fmt.format(v=roll.max_val)}"
        if sp.edge is not None:
            names = " / ".join(e.value.title() for e in sp.edge.elements)
            out["Possible Edge"] = f"{names} (rare)"
        return out

    def _roll_edges(self, r) -> tuple[dict[str, str], int]:
        """Roll the optional elemental edge(s): returns `({"Fire Damage": "+2-4"}, avg_points_sum)`."""
        edge = self._spec.edge
        if edge is None or r.random() >= edge.chance:
            return {}, 0
        pool = list(edge.elements)
        r.shuffle(pool)
        picks = pool[:1]
        if len(pool) > 1 and r.random() < edge.dual_chance:
            picks = pool[:2]
        out: dict[str, str] = {}
        pts = 0
        for el in picks:
            lo = r.randint(*edge.lo_range)
            hi = lo + r.randint(*edge.span)
            out[edge_stat_label(el)] = format_edge_value(lo, hi)
            pts += (lo + hi) // 2
        return out, pts

    def to_inventory_item(self, quantity: int = 1, rng: random.Random | None = None):
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        inv_item.stats.pop("Possible Edge", None)
        if not self._is_rolled:
            return inv_item
        r = rng or random
        sp = self._spec
        mn_lo, mn_hi = sp.min_range
        mx_lo, mx_hi = sp.max_range
        r_min = r.randint(mn_lo, max(mn_lo, mn_hi))
        r_max = max(r_min + 1, r.randint(mx_lo, max(mx_lo, mx_hi)))
        q_min = 1.0 if mn_hi <= mn_lo else (r_min - mn_lo) / float(mn_hi - mn_lo)
        q_max = 1.0 if mx_hi <= mx_lo else (r_max - mx_lo) / float(mx_hi - mx_lo)
        dmg_q = 0.5 * (q_min + q_max)
        inv_item.rolled_min_damage = r_min
        inv_item.rolled_max_damage = r_max
        inv_item.stats["Damage"] = f"{r_min}-{r_max} {sp.damage_type}"
        # Clear catalog "min..max" bonus-roll ranges, replace with rolled values.
        for roll in sp.bonus_rolls:
            inv_item.stats.pop(roll.label, None)
        rolled, bonus_q, extra_c = roll_stat_specs(sp.bonus_rolls, rng=r)
        inv_item.stats.update(rolled)
        edge_stats, edge_pts = self._roll_edges(r)
        inv_item.stats.update(edge_stats)
        n_terms = 1 + (1 if sp.bonus_rolls else 0)
        avg_q = (dmg_q + (bonus_q if sp.bonus_rolls else 0.0)) / float(n_terms)
        dmg_extra = ((r_min - mn_lo) + (r_max - mx_lo)) * 12
        inv_item.roll_quality = avg_q
        inv_item.value_copper = compute_rolled_value_copper(
            sp.base_copper,
            sp.rarity,
            avg_q,
            extra_copper=extra_c + dmg_extra + edge_pts * EDGE_VALUE_PER_POINT,
        )
        return inv_item


SWORD_CATALOG: dict[str, CatalogSwordItem] = {sp.id: CatalogSwordItem(sp) for sp in SWORD_SPECS}
SWORD_VISUALS: dict[str, SwordVisual] = {sp.id: sp.visual for sp in SWORD_SPECS}
VENDOR_SWORD_IDS: tuple[str, ...] = tuple(sp.id for sp in SWORD_SPECS if sp.vendor_sold)


def get_sword_visual(item_id: str | None) -> SwordVisual | None:
    """Parametric look for a `SWORD_CATALOG` id (`None` for any other item)."""
    return SWORD_VISUALS.get(str(item_id or "").lower().strip())
