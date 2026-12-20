"""50 Hands (gloves) & Feet (boots) armor pieces: 25 per slot across Caster, Leather and Fighter classes.

Per slot: 16 Common + 6 Magic + 3 Renowned (Caster 8 / Leather 9 / Fighter 8). They reuse the existing armor schemas
(`ArmorSpec` / `MagicArmorSpec`) so they flow through every emergent system untouched: `category == "armor"` puts them
in the Armor Merchant / Faire stock, loot-chest pools and the living item market; Magic+ pieces roll their `Armor`
value and bonus stats on `to_inventory_item` and get tattooed affixes; requirements derive from the `subtype`.

Art: every piece carries a primary/accent RGB pair. The 3D rigs paint mitten/boot cubes from it and the 2D icon is the
shared `armor_<class>_<slot>` primitive-quad silhouette family tinted with the same pair (`icon_tint`), with a pinned
silhouette/decoration variant so no two pieces of one class+slot look alike.
"""
from __future__ import annotations

from assets.items.armor_catalog import ArmorSpec, CatalogArmorItem
from assets.items.base import ItemRarity
from assets.items.magic_catalog import MagicArmorItem, MagicArmorSpec
from assets.items.rolls import StatRollSpec

R = StatRollSpec
_M, _R, _S = ItemRarity.MAGIC, ItemRarity.RENOWNED, ItemRarity.SACRED


def _slug(name: str) -> str:
    out = []
    for ch in name.lower().replace("'", ""):
        out.append(ch if ch.isalnum() else "_")
    return "_".join(p for p in "".join(out).split("_") if p)


def _variant(index: int) -> int:
    """Distinct icon variant (1..19) per piece inside one class+slot group; 7 is coprime with 20 (never 0 for i < 9)."""
    return 1 + (index * 7 + 2) % 19


class HandFootCommonItem(CatalogArmorItem):
    """Common hands/feet piece with a pinned, RGB-tinted 2D icon."""

    def __init__(self, spec: ArmorSpec, variant: int) -> None:
        super().__init__(spec)
        self.icon_variant = variant
        self.icon_tint = (spec.primary_rgb, spec.accent_rgb)


class HandFootMagicItem(MagicArmorItem):
    """Magic/Renowned hands/feet piece with rolled stats, a pinned RGB-tinted 2D icon."""

    def __init__(self, spec: MagicArmorSpec, variant: int) -> None:
        super().__init__(spec)
        self.icon_variant = variant
        self.icon_tint = (spec.primary_rgb, spec.accent_rgb)


# ---------------------------------------------------------------------------
# Raw data. Common: (name, shape, copper, defense, weight, trait, description, primary, accent)
#           Magic:  (name, rarity, shape, copper, (def_lo, def_hi), weight, trait, description, primary, accent, rolls)
# ---------------------------------------------------------------------------
_COMMON: dict[tuple[str, str], list[tuple]] = {
    ("caster", "hands"): [
        ("Linen Mitts", "mitts", 8, 1, "Featherlight", "Warm Knuckles",
         "Plain unbleached linen mittens stitched by a convent seamstress to keep ink-cold hands supple.",
         (222, 214, 194), (156, 138, 112)),
        ("Knitted Wool Mittens", "wool_mittens", 11, 1, "Featherlight", "Frost-Shedding",
         "Chunky hand-knitted mittens in indigo wool, a pilgrim's first defense against mountain wind.",
         (86, 104, 150), (214, 196, 150)),
        ("Scribe's Ink-Stained Gloves", "scribe_gloves", 14, 1, "Featherlight", "Steady Quill",
         "Thin charcoal gloves with the thumb and finger tips worn black from a lifetime of copying.",
         (58, 52, 70), (200, 170, 90)),
        ("Silk Prayer Gloves", "silk_gloves", 18, 2, "Featherlight", "Hushed Blessing",
         "Pearl-white silk gloves with a gold hem, worn for the long vigils at the Crownwatch altar.",
         (236, 230, 238), (214, 174, 84)),
        ("Velvet Court Gloves", "velvet_gloves", 24, 2, "Light", "Courtly Grace",
         "Wine-dark velvet gloves with gilt cuffs that hush every gesture of a scholar at court.",
         (122, 40, 66), (222, 186, 96)),
    ],
    ("caster", "feet"): [
        ("Linen Foot-Wraps", "foot_wraps", 7, 1, "Featherlight", "Quiet Tread",
         "Strips of coarse linen wound around the foot and ankle, favored by barefoot hermits.",
         (214, 206, 186), (150, 130, 104)),
        ("Pilgrim's Felt Slippers", "felt_slippers", 10, 1, "Featherlight", "Hearthside Comfort",
         "Soft grey felt slippers pressed thick enough to survive a month of road dust.",
         (126, 130, 142), (196, 170, 120)),
        ("Rope-Soled Sandals", "rope_sandals", 12, 1, "Featherlight", "Airy Stride",
         "Braided hemp soles lashed with blue cord, light enough to forget you are wearing them.",
         (74, 112, 156), (206, 180, 120)),
        ("Embroidered Velvet Slippers", "velvet_slippers", 19, 2, "Featherlight", "Plush Footfall",
         "Violet velvet slippers embroidered with silver moons, the fashion of Faire-going scholars.",
         (104, 62, 148), (226, 214, 150)),
        ("Scholar's Soft Shoes", "soft_shoes", 23, 2, "Light", "Library Hush",
         "Pointed black cloth shoes with a thin gold welt, silent on any reading-room floor.",
         (40, 40, 58), (214, 178, 92)),
    ],
    ("leather", "hands"): [
        ("Rawhide Work Gloves", "work_gloves", 12, 1, "Featherlight", "Calloused Grip",
         "Stiff rawhide gloves sewn with waxed thread, good enough for hauling a mule's reins.",
         (170, 128, 84), (112, 78, 48)),
        ("Deerskin Gloves", "deerskin_gloves", 16, 2, "Featherlight", "Supple Grip",
         "Butter-soft deerskin gloves cut close to the fingers for a steady draw.",
         (190, 146, 92), (126, 92, 58)),
        ("Hunter's Fingerless Gloves", "fingerless_gloves", 20, 2, "Featherlight", "Bowstring Feel",
         "Green-dyed gloves with the fingers cut away so a hunter can feel the string and the trigger.",
         (84, 108, 64), (190, 164, 84)),
        ("Archer's Shooting Gloves", "shooting_gloves", 26, 2, "Light", "Clean Release",
         "Reinforced three-finger gloves with a pad across the palm to take the bite of the string.",
         (128, 88, 56), (214, 186, 118)),
        ("Padded Riding Gloves", "riding_gloves", 31, 3, "Light", "Reins Of Iron",
         "Quilted russet gloves with a doubled palm for long rides across the mesa.",
         (150, 70, 48), (222, 182, 108)),
        ("Studded Leather Gloves", "studded_gloves", 38, 3, "Light", "Biting Knuckles",
         "Hard black leather gloves ringed with brass studs across the back of the hand.",
         (46, 44, 50), (196, 154, 76)),
    ],
    ("leather", "feet"): [
        ("Rawhide Moccasins", "moccasins", 12, 1, "Featherlight", "Silent Footwork",
         "Fringed rawhide moccasins that leave scarcely a print in the dust.",
         (176, 132, 86), (120, 84, 52)),
        ("Soft Deerskin Boots", "deerskin_boots", 17, 2, "Featherlight", "Springing Step",
         "Calf-high deerskin boots stitched with sinew, as quiet as a stalking cat.",
         (196, 152, 98), (130, 96, 62)),
        ("Cobbled Walking Boots", "walking_boots", 22, 2, "Light", "Long-Road Sole",
         "Heavy-soled brown boots resoled so often that no two stitches match.",
         (110, 76, 48), (176, 142, 90)),
        ("Riding Boots", "riding_boots", 29, 2, "Light", "Stirrup-Sure",
         "Tall oxblood riding boots with a stout heel to seat firmly in the stirrup.",
         (112, 54, 44), (214, 190, 140)),
        ("Laced Hunter's Boots", "laced_boots", 35, 3, "Light", "Trail Grip",
         "Dark green boots laced to the knee with leather thongs and oiled against marsh water.",
         (62, 84, 58), (186, 160, 84)),
        ("Studded Leather Boots", "studded_boots", 42, 3, "Light", "Iron-Tipped Toes",
         "Black leather boots with a brass-studded cuff and a hardened toe-cap.",
         (44, 46, 52), (196, 154, 76)),
    ],
    ("fighter", "hands"): [
        ("Iron Mail Mitts", "mail_mitts", 26, 2, "Medium", "Linked Knuckles",
         "Mail mittens riveted onto a padded linen liner, the first gloves of any militia recruit.",
         (152, 160, 176), (110, 84, 52)),
        ("Splinted Iron Gloves", "splinted_gloves", 34, 3, "Medium", "Splinted Backs",
         "Leather gloves strengthened with riveted iron splints along every finger.",
         (120, 126, 142), (190, 152, 80)),
        ("Riveted Gauntlets", "riveted_gauntlets", 44, 4, "Medium-Heavy", "Fist Of Iron",
         "Simple riveted steel gauntlets with a flared wrist cuff and no frills.",
         (170, 180, 198), (214, 182, 84)),
        ("Scaled Steel Gauntlets", "scale_gauntlets", 54, 5, "Heavy", "Overlapping Scales",
         "Steel scales laid like fish-skin over each finger, flexible enough for a swordsman's grip.",
         (96, 108, 130), (218, 186, 90)),
        ("Gothic Fluted Gauntlets", "gothic_gauntlets", 66, 6, "Heavy", "Fluted Rigidity",
         "Fluted plate gauntlets with pointed cuffs, polished until they throw back the torchlight.",
         (200, 208, 222), (236, 204, 96)),
    ],
    ("fighter", "feet"): [
        ("Hobnailed Marching Boots", "hobnail_boots", 24, 2, "Medium", "Marching Cadence",
         "Thick black boots shod with hundreds of hobnails, standard issue on the Crownwatch road.",
         (66, 62, 58), (150, 150, 158)),
        ("Mail Boot-Hose", "mail_boots", 32, 3, "Medium", "Linked Ankles",
         "Mail stockings riveted to a leather sole, shielding ankles from low sweeps.",
         (146, 154, 170), (112, 84, 54)),
        ("Splinted Sollerets", "splinted_sollerets", 42, 4, "Medium-Heavy", "Splinted Insteps",
         "Leather boots reinforced with overlapping iron splints across the instep and shin.",
         (116, 124, 140), (186, 150, 80)),
        ("Riveted Sabatons", "riveted_sabatons", 52, 5, "Heavy", "Stamping Weight",
         "Plain steel sabatons riveted along a hinged toe and heel, loud on every flagstone.",
         (172, 182, 200), (214, 182, 84)),
        ("Articulated Sabatons", "articulated_sabatons", 64, 6, "Heavy", "Lamed Toes",
         "Segmented plate sabatons that flex like a lobster tail with every stride.",
         (190, 198, 214), (230, 196, 92)),
    ],
}

_MAGIC: dict[tuple[str, str], list[tuple]] = {
    ("caster", "hands"): [
        ("Sigil-Stitched Cantor's Gloves", _M, "cantor_gloves", 150, (2, 4), "Featherlight", "Resonant Fingers",
         "Violet gloves stitched along each finger with a tiny sigil that steadies the cadence of a spoken charm.",
         (84, 60, 138), (236, 200, 96),
         (R("Spell Focus", 4, 10, "+{v}%", 6), R("Charge Efficiency", 3, 8, "+{v}%", 6))),
        ("Moonthread Mitts", _M, "moon_mitts", 165, (3, 5), "Featherlight", "Tidal Warmth",
         "Mittens woven from silver moonthread that glow faintly when water is near.",
         (176, 190, 222), (120, 200, 255),
         (R("Restorative Grace", 5, 12, "+{v}%", 6), R("Water Ward", 1, 3, "+{v}", 10))),
        ("Hands of the Quiet Litany", _R, "litany_gloves", 330, (5, 8), "Featherlight", "Whispered Binding",
         "Ivory silk gloves whose palms are embroidered with a litany that only the wearer's hands can recite.",
         (240, 236, 250), (150, 110, 255),
         (R("Spell Focus", 10, 20, "+{v}%", 8), R("Max HP", 3, 6, "+{v}", 14), R("All Wards", 1, 3, "+{v}", 16))),
        ("Handwraps of the Astral Choir", _S, "astral_handwraps", 990, (10, 14), "Featherlight", "Starlit Cadence",
         "Luminous star-silk handwraps threaded with silver constellations that quicken every arcane gesture.",
         (54, 44, 108), (168, 224, 255),
         (R("Spell Focus", 16, 26, "+{v}%", 8), R("Charge Refresh", 12, 22, "+{v}%", 8), R("Max HP", 8, 14, "+{v}", 14)),
         58, (("magic", 50),), False),
    ],
    ("caster", "feet"): [
        ("Hushstep Slippers", _M, "hush_slippers", 145, (2, 4), "Featherlight", "Muffled Tread",
         "Charcoal slippers soled in felted ghost-wool that swallow every footfall.",
         (70, 74, 96), (150, 170, 232),
         (R("Shadow Ward", 1, 3, "+{v}", 10), R("Stride", 1, 2, "+{v}%", 8))),
        ("Starlit Sandals", _M, "star_sandals", 160, (2, 4), "Featherlight", "Constellation Gait",
         "Indigo sandals whose straps are studded with chips of star-glass that wink in the dark.",
         (44, 56, 128), (246, 224, 120),
         (R("Arcane Sight", 2, 5, "+{v}u", 8), R("Fire Ward", 1, 3, "+{v}", 10))),
        ("Slippers of the Wandering Saint", _R, "saint_slippers", 320, (5, 7), "Featherlight", "Unhurried Pilgrimage",
         "Cream slippers worn threadbare on a thousand pilgrim roads yet never once soiled.",
         (236, 226, 204), (232, 188, 72),
         (R("Max HP", 3, 6, "+{v}", 14), R("Stride", 2, 4, "+{v}%", 8), R("Restorative Grace", 6, 14, "+{v}%", 6))),
        ("Treads of the Firmament Vault", _S, "firmament_treads", 1010, (10, 14), "Featherlight", "Horizon Step",
         "Velvet horizon-treads heeled with pale meteoric silver that glide untouched above cold crypt flagstones.",
         (42, 62, 124), (246, 212, 108),
         (R("Stride", 3, 5, "+{v}%", 8), R("All Wards", 2, 4, "+{v}", 16), R("Max HP", 8, 15, "+{v}", 14)),
         64, (("magic", 54),), False),
    ],
    ("leather", "hands"): [
        ("Whisperfinger Gloves", _M, "rogue_gloves", 170, (4, 6), "Light", "Light Fingers",
         "Black kidskin gloves tanned so thin they feel like a second skin on a lockpick.",
         (36, 40, 46), (170, 120, 60),
         (R("Coin Find", 3, 8, "+{v}%", 6), R("Shadow Ward", 1, 3, "+{v}", 10))),
        ("Thornbriar Gloves", _M, "briar_gloves", 185, (4, 7), "Light", "Briar Hide",
         "Mossy leather gloves twined with dried briar that sheds the sting of nettle and blade alike.",
         (62, 94, 56), (198, 164, 90),
         (R("Poise", 5, 12, "+{v}%", 6), R("Max HP", 2, 4, "+{v}", 12))),
        ("Gloves of the Nightlock", _R, "nightlock_gloves", 345, (8, 11), "Light", "Nightlock Grasp",
         "Indigo-black gloves with silver lock-wards stitched into every seam, said to open any door twice.",
         (34, 36, 66), (190, 196, 230),
         (R("Coin Find", 6, 14, "+{v}%", 8), R("Max HP", 3, 6, "+{v}", 14), R("Shadow Ward", 2, 4, "+{v}", 10))),
        ("Grips of the Dusk Phantom", _S, "phantom_grips", 1020, (13, 18), "Light", "Razor Reflex",
         "Supple shadow-cured gauntlets reinforced with whisper-thin steel splines along every tendon.",
         (32, 30, 46), (226, 92, 108),
         (R("Swiftness", 8, 15, "+{v}%", 8), R("Max HP", 8, 15, "+{v}", 14), R("Shadow Ward", 2, 5, "+{v}", 12)),
         56, (("dexterity", 48),), False),
    ],
    ("leather", "feet"): [
        ("Footpad's Hush Boots", _M, "hush_boots", 175, (4, 6), "Light", "Soft Landing",
         "Soft-soled black boots wrapped in cloth that muffle a prowler's every step.",
         (38, 40, 48), (150, 120, 70),
         (R("Stride", 1, 2, "+{v}%", 8), R("Shadow Ward", 1, 3, "+{v}", 10))),
        ("Ranger's Trailwalkers", _M, "trail_boots", 190, (5, 7), "Light", "Pathfinder",
         "Forest-green boots with a wolf-fur cuff, patient enough to walk a trail from dawn to dusk.",
         (58, 90, 62), (200, 170, 100),
         (R("Stride", 1, 3, "+{v}%", 8), R("Beast Ward", 1, 3, "+{v}", 10))),
        ("Boots of the Thousand Leagues", _R, "league_boots", 360, (8, 11), "Light", "Endless Road",
         "Burnished tawny boots patched with a hundred different hides, worn by one wanderer across a hundred maps.",
         (150, 104, 56), (240, 214, 130),
         (R("Max HP", 3, 7, "+{v}", 14), R("Stride", 2, 4, "+{v}%", 8), R("All Wards", 1, 3, "+{v}", 16))),
        ("Striders of the Eclipse Veil", _S, "eclipse_striders", 1040, (13, 18), "Light", "Windless Leap",
         "Midnight-dyed stalker boots buckled in pale electrum, built to outpace any horror in the deep vaults.",
         (44, 34, 58), (236, 186, 88),
         (R("Stride", 3, 5, "+{v}%", 8), R("Max HP", 9, 16, "+{v}", 14), R("All Wards", 2, 4, "+{v}", 16)),
         62, (("dexterity", 52),), False),
    ],
    ("fighter", "hands"): [
        ("Ward-Etched Gauntlets", _M, "ward_gauntlets", 200, (6, 9), "Medium-Heavy", "Etched Palms",
         "Steel gauntlets with a ward-rune acid-etched on each palm to turn aside a hostile spell.",
         (176, 188, 208), (168, 118, 248),
         (R("Shadow Ward", 2, 4, "+{v}", 10), R("Max HP", 2, 5, "+{v}", 12))),
        ("Oathbinder's Gauntlets", _M, "oath_gauntlets", 225, (7, 10), "Heavy", "Binding Grip",
         "Gilded gauntlets engraved with a knight's vows; the grip is said to tighten when a promise is kept.",
         (190, 176, 140), (236, 206, 96),
         (R("Poise", 6, 14, "+{v}%", 6), R("Block Stability", 4, 10, "+{v}%", 8))),
        ("Fists of the Iron Vigil", _R, "vigil_gauntlets", 390, (11, 14), "Very Heavy", "Unyielding Fist",
         "Black-steel gauntlets gilded at the knuckles, forged for a watchman who never once lowered his guard.",
         (60, 66, 82), (242, 196, 72),
         (R("Max HP", 4, 8, "+{v}", 14), R("Block Stability", 8, 16, "+{v}%", 8), R("All Wards", 2, 4, "+{v}", 16))),
        ("Gauntlets of the Sunforged Bastion", _S, "sunforged_gauntlets", 1080, (18, 24), "Very Heavy", "Sovereign Grip",
         "Articulated sun-steel gauntlets riveted in gold, crushing weapon hafts and shrugging off tomb frost.",
         (224, 212, 180), (250, 194, 68),
         (R("Max HP", 10, 18, "+{v}", 14), R("All Wards", 2, 4, "+{v}", 16), R("Poise", 10, 18, "+{v}%", 8)),
         60, (("strength", 52),), False),
    ],
    ("fighter", "feet"): [
        ("Ironstride Sabatons", _M, "ironstride_sabatons", 200, (6, 9), "Heavy", "Hammering Stride",
         "Polished sabatons with a tuned heel plate that rings like a smith's anvil with every stamp.",
         (172, 182, 202), (232, 190, 78),
         (R("Stride", 1, 2, "+{v}%", 8), R("Max HP", 2, 4, "+{v}", 12))),
        ("Frostwalker Sollerets", _M, "frost_sollerets", 215, (6, 10), "Heavy", "Rimed Footing",
         "Pale steel sollerets frosted at the welt that grip even the glassiest ice.",
         (170, 204, 226), (120, 214, 255),
         (R("Water Ward", 2, 4, "+{v}", 10), R("Poise", 5, 12, "+{v}%", 6))),
        ("Sabatons of the Unbroken March", _R, "march_sabatons", 400, (11, 15), "Very Heavy", "Relentless Cadence",
         "Gilded gothic sabatons, said to carry a whole legion across a frozen pass without a single halt.",
         (206, 214, 232), (244, 200, 74),
         (R("Max HP", 4, 8, "+{v}", 14), R("Stride", 2, 4, "+{v}%", 8), R("Poise", 8, 16, "+{v}%", 8))),
        ("Sabatons of the Eternal Citadel", _S, "citadel_sabatons", 1100, (18, 24), "Very Heavy", "Earthshaker Step",
         "Fluted adamant sabatons anchored with rune-gold spurs that hold firm against any shockwave.",
         (92, 102, 126), (246, 200, 78),
         (R("Max HP", 10, 18, "+{v}", 14), R("Stride", 2, 4, "+{v}%", 8), R("All Wards", 2, 4, "+{v}", 16)),
         70, (("strength", 58),), False),
    ],
}

_SUBTYPE = {
    ("caster", "hands"): "caster_gloves", ("caster", "feet"): "caster_boots",
    ("leather", "hands"): "leather_gloves", ("leather", "feet"): "leather_boots",
    ("fighter", "hands"): "fighter_gauntlets", ("fighter", "feet"): "fighter_sabatons",
}


def _build() -> tuple[tuple[ArmorSpec, ...], tuple[MagicArmorSpec, ...], dict[str, object]]:
    common_specs: list[ArmorSpec] = []
    magic_specs: list[MagicArmorSpec] = []
    items: dict[str, object] = {}
    for key, sub in _SUBTYPE.items():
        cls, slot = key
        idx = 0
        for (name, shape, copper, dfn, weight, trait, desc, pri, acc) in _COMMON[key]:
            spec = ArmorSpec(_slug(name), name, cls, slot, sub, shape, copper, dfn, weight, trait, desc, pri, acc)
            common_specs.append(spec)
            items[spec.id] = HandFootCommonItem(spec, _variant(idx))
            idx += 1
        for row in _MAGIC[key]:
            name, rarity, shape, copper, drange, weight, trait, desc, pri, acc, rolls = row[:11]
            req_lv = row[11] if len(row) > 11 else 0
            req_st = row[12] if len(row) > 12 else ()
            v_sold = row[13] if len(row) > 13 else True
            mspec = MagicArmorSpec(
                _slug(name), name, rarity, cls, slot, sub, shape, copper, drange, weight, trait, desc, pri, acc, rolls,
                req_level=req_lv, req_stats=req_st, vendor_sold=v_sold,
            )
            magic_specs.append(mspec)
            items[mspec.id] = HandFootMagicItem(mspec, _variant(idx))
            idx += 1
    return tuple(common_specs), tuple(magic_specs), items


HANDFOOT_COMMON_SPECS, HANDFOOT_MAGIC_SPECS, HANDFOOT_CATALOG = _build()
