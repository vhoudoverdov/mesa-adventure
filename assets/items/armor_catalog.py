"""80 foundational Common-rarity non-magic medieval Armor items across 8 categories (10 each).

Categories (inspired by Wikipedia's Category:Medieval armour):
  1. Caster Helmets (cloth hoods, crowns, tiaras, mitres, circlets — no fighter helms)
  2. Caster Chests (robes, shrouds, cassocks, vestments, mantles)
  3. Leather Helmets (skullcaps, arming caps, coifs, cowls, cuir bouilli & brigandine caps)
  4. Leather Chest Armor (bard tunics, rogue doublets, gambesons, buff coats, brigandines)
  5. Leather Pants (deerskin hose, breeches, leggings, chausses, cuir bouilli cuisses)
  6. Fighter Helms (cervelliere, spangenhelm, nasal helm, kettle hat, bascinet, barbute, sallet, great helm, armet, close helm)
  7. Fighter Armor (byrnie, hauberk, scale, lamellar, coat of plates, breastplate, asymmetrical/gothic/maximilian plate)
  8. Fighter Pants (mail chausses, padded cuisses, splinted/hinged greaves, poleyn leggings, full leg harness)
"""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import ArmorItem, ItemRarity


ARMOR_SLOT_LABELS: dict[str, str] = {
    "head": "Head", "chest": "Chest", "legs": "Legs", "hands": "Hands", "feet": "Feet",
}
ARMOR_CLASS_LABELS: dict[str, str] = {
    "caster": "Caster (Cloth)", "leather": "Leather", "fighter": "Fighter (Metal)",
}


@dataclass(frozen=True)
class ArmorSpec:
    """Compact data specification for a foundational Common-rarity armor piece."""

    id: str
    name: str
    armor_class: str               # "caster" | "leather" | "fighter"
    armor_slot: str                # "head" | "chest" | "legs"
    subtype: str                   # "caster_helm" | "caster_chest" | "leather_helm" | "leather_chest" | "leather_legs" | "fighter_helm" | "fighter_chest" | "fighter_legs"
    visual_shape: str
    value_copper: int
    defense: int
    weight_label: str
    description: str
    primary_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    set_id: str = ""
    icon_variant: int | None = None


class CatalogArmorItem(ArmorItem):
    """Concrete Common-rarity `ArmorItem` backed by an `ArmorSpec`."""

    def __init__(self, spec: ArmorSpec) -> None:
        self._spec = spec
        self.subtype = spec.subtype
        self.armor_slot = spec.armor_slot
        self.armor_class = spec.armor_class
        self.visual_shape = spec.visual_shape
        self.primary_rgb = spec.primary_rgb
        self.accent_rgb = spec.accent_rgb
        if spec.icon_variant is not None:
            self.icon_variant = spec.icon_variant
            self.icon_tint = (spec.primary_rgb, spec.accent_rgb)

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def defense(self) -> int:
        return self._spec.defense

    @property
    def icon_key(self) -> str:
        return f"armor_{self._spec.armor_class}_{self._spec.armor_slot}"

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def set_id(self) -> str:
        return self._spec.set_id

    @property
    def stats(self) -> dict[str, str]:
        slot_lbl = ARMOR_SLOT_LABELS.get(self._spec.armor_slot, "Armor")
        cls_lbl = {"caster": "Caster (Cloth)", "leather": "Leather", "fighter": "Fighter (Metal)"}.get(
            self._spec.armor_class, self._spec.armor_class.title()
        )
        return {
            "Slot": slot_lbl,
            "Class": cls_lbl,
            "Armor": f"+{self._spec.defense} Physical",
            "Weight": self._spec.weight_label,
        }


# ---------------------------------------------------------------------------
# 80 Foundational Common Armor Specifications (10 per category)
# ---------------------------------------------------------------------------

ARMOR_SPECS: tuple[ArmorSpec, ...] = (
    # =========================================================================
    # 1. CASTER HELMETS (10) — Cloth hoods, crowns, tiaras, circlets (NO fighter helms)
    # =========================================================================
    ArmorSpec(
        "linen_headscarf", "Linen Headscarf", "caster", "head", "caster_helm", "headscarf",
        10, 1, "Featherlight",
        "Simple unbleached linen wrap tied neatly behind the neck, keeping dust and hair out of a traveler's eyes.",
        (214, 206, 188), (156, 138, 112),
    ),
    ArmorSpec(
        "novice_cloth_hood", "Novice's Cloth Hood", "caster", "head", "caster_helm", "hood",
        16, 1, "Featherlight",
        "Loose hooded mantle of coarse dyed wool worn by wandering initiates to ward off rain and chill.",
        (68, 86, 136), (176, 164, 136),
    ),
    ArmorSpec(
        "woolen_chaperon", "Woolen Chaperon", "caster", "head", "caster_helm", "chaperon",
        22, 2, "Light",
        "Folded medieval hood-and-liripipe wrapped into a cushioned turban-like crown favored by town scholars.",
        (134, 46, 54), (208, 174, 92),
    ),
    ArmorSpec(
        "scholars_linen_coif", "Scholar's Linen Coif", "caster", "head", "caster_helm", "cloth_coif",
        28, 2, "Light",
        "Close-fitting white linen cap tied beneath the jaw, prized by scribes for warmth without blocking peripheral sight.",
        (228, 224, 212), (124, 108, 88),
    ),
    ArmorSpec(
        "pleated_linen_wimple", "Pleated Linen Wimple", "caster", "head", "caster_helm", "wimple",
        34, 2, "Light",
        "Layered cloth head-drape framing the cheeks and neck in crisp pleats to shield against wind and glare.",
        (222, 216, 202), (76, 98, 148),
    ),
    ArmorSpec(
        "hammered_brass_circlet", "Hammered Brass Circlet", "caster", "head", "caster_helm", "circlet",
        42, 2, "Featherlight",
        "Slender hand-beaten brass browband that holds hair back cleanly while offering zero visual obstruction.",
        (198, 158, 66), (146, 108, 42),
    ),
    ArmorSpec(
        "silver_wire_chaplet", "Silver-Wire Chaplet", "caster", "head", "caster_helm", "chaplet",
        52, 3, "Featherlight",
        "Braided silver-wire wreath set with polished river pebbles, worn by ceremonial readers and court envoys.",
        (196, 206, 220), (88, 136, 198),
    ),
    ArmorSpec(
        "velvet_coronet", "Velvet Coronet", "caster", "head", "caster_helm", "coronet",
        64, 3, "Light",
        "Plush burgundy velvet cap encircled by a low scalloped bronze rim for soft padding and dignified bearing.",
        (126, 36, 54), (218, 176, 74),
    ),
    ArmorSpec(
        "ceremonial_cloth_mitre", "Ceremonial Cloth Mitre", "caster", "head", "caster_helm", "mitre",
        78, 4, "Light",
        "Stiffened twin-peaked cloth headpiece lined with thick felt and embroidered trim, offering surprising brow padding.",
        (232, 228, 216), (186, 52, 58),
    ),
    ArmorSpec(
        "gilded_filigree_tiara", "Gilded Filigree Tiara", "caster", "head", "caster_helm", "tiara",
        95, 4, "Featherlight",
        "Finely wrought gilded diadem arched across the forehead; purely mundane craftsmanship, yet prized by high scholars.",
        (232, 192, 74), (168, 48, 56),
    ),

    # =========================================================================
    # 2. CASTER CHESTS (10) — Robes, shrouds, cassocks, vestments, mantles
    # =========================================================================
    ArmorSpec(
        "homespun_cassock", "Homespun Cassock", "caster", "chest", "caster_chest", "cassock",
        14, 1, "Featherlight",
        "Ankle-length tunic of plain woven wool buttoned down the front, easy to mend and effortless to travel in.",
        (106, 98, 88), (156, 144, 126),
    ),
    ArmorSpec(
        "travelers_linen_shroud", "Traveler's Linen Shroud", "caster", "chest", "caster_chest", "shroud",
        20, 2, "Featherlight",
        "Billowing hooded cloth cloak pinned at the collarbone, shielding the torso from canyon dust and drizzle.",
        (146, 136, 118), (94, 82, 68),
    ),
    ArmorSpec(
        "acolytes_woolen_robe", "Acolyte's Woolen Robe", "caster", "chest", "caster_chest", "robe",
        28, 2, "Light",
        "Full-cut dark wool robe cinched with a braided cord, tailored with wide inner pockets for scrolls and herbs.",
        (54, 68, 114), (188, 174, 138),
    ),
    ArmorSpec(
        "linen_surplice", "Linen Surplice", "caster", "chest", "caster_chest", "surplice",
        36, 3, "Light",
        "Crisp pleated tunic with bell sleeves worn over an under-robe, allowing effortless arm motion for gestures.",
        (228, 224, 214), (62, 92, 152),
    ),
    ArmorSpec(
        "monastic_scapular", "Monastic Scapular", "caster", "chest", "caster_chest", "scapular",
        45, 3, "Light",
        "Heavy woolen apron-cloth draped front and back over a belted robe, doubling torso fabric against scrapes.",
        (92, 68, 52), (206, 186, 148),
    ),
    ArmorSpec(
        "scholars_houppelande", "Scholar's Houppelande", "caster", "chest", "caster_chest", "houppelande",
        55, 4, "Light",
        "Voluminous high-collared medieval gown of thick fulled wool that cushions the shoulders and retains warmth.",
        (124, 42, 54), (216, 178, 86),
    ),
    ArmorSpec(
        "woven_dalmatic", "Woven Dalmatic", "caster", "chest", "caster_chest", "dalmatic",
        66, 4, "Light",
        "Structured tunic split along the lower sides with woven vertical clavi bands for balanced coverage and agility.",
        (46, 86, 142), (224, 186, 82),
    ),
    ArmorSpec(
        "layered_clerical_vestment", "Layered Clerical Vestment", "caster", "chest", "caster_chest", "vestment",
        78, 5, "Medium-Light",
        "Multi-layered sanctuary vestment stitched with a thin quilted linen lining that softens glancing blows.",
        (216, 214, 206), (52, 94, 168),
    ),
    ArmorSpec(
        "embroidered_chasuble", "Embroidered Chasuble", "caster", "chest", "caster_chest", "chasuble",
        92, 5, "Medium-Light",
        "Dense, bell-shaped outer garment of tightly loomed tapestry cloth stiffened along the central orphrey band.",
        (136, 34, 48), (228, 190, 78),
    ),
    ArmorSpec(
        "archivist_grand_mantle", "Archivist's Grand Mantle", "caster", "chest", "caster_chest", "mantle",
        110, 6, "Medium-Light",
        "Floor-length master scholar's robe backed with dense layered wool felt across the chest and shoulders.",
        (42, 58, 112), (218, 176, 72),
    ),

    # =========================================================================
    # 3. LEATHER HELMETS (10) — Caps, coifs, cowls, boiled & brigandine caps
    # =========================================================================
    ArmorSpec(
        "rawhide_skullcap", "Rawhide Skullcap", "leather", "head", "leather_helm", "leather_cap",
        15, 2, "Featherlight",
        "Simple dome of stitched rawhide stretched over a wooden form; light enough to forget you're wearing it.",
        (142, 96, 58), (98, 64, 38),
    ),
    ArmorSpec(
        "padded_arming_cap", "Padded Arming Cap", "leather", "head", "leather_helm", "arming_cap",
        22, 3, "Light",
        "Thick quilted leather-and-linen cap originally made to sit beneath helms, effective standalone against clubs.",
        (164, 134, 96), (112, 82, 52),
    ),
    ArmorSpec(
        "soft_leather_coif", "Soft Leather Coif", "leather", "head", "leather_helm", "leather_coif",
        30, 3, "Light",
        "Tanned deerskin coif hugging the ears and nape without creaking, favored by scouts and night watchmen.",
        (114, 78, 48), (78, 52, 32),
    ),
    ArmorSpec(
        "rangers_leather_cowl", "Ranger's Leather Cowl", "leather", "head", "leather_helm", "leather_cowl",
        38, 4, "Light",
        "Oiled-leather hood with an extended shoulder capelet that sheds rain and hides the wearer in brush.",
        (86, 72, 46), (124, 98, 62),
    ),
    ArmorSpec(
        "stitched_huntsman_cap", "Stitched Huntsman Cap", "leather", "head", "leather_helm", "huntsman_cap",
        48, 4, "Light",
        "Turned-brim woodland cap of waxed calfskin with reinforced crown seams for long days on the trail.",
        (98, 76, 44), (156, 118, 64),
    ),
    ArmorSpec(
        "buff_leather_hood", "Buff Leather Hood", "leather", "head", "leather_helm", "buff_hood",
        58, 5, "Light",
        "Pliable yet dense ox-hide hood cut wide across the collar to turn aside slashing cuts at the throat.",
        (168, 128, 78), (116, 84, 48),
    ),
    ArmorSpec(
        "cuir_bouilli_cap", "Cuir Bouilli Cap", "leather", "head", "leather_helm", "boiled_cap",
        70, 6, "Medium-Light",
        "Leather boiled in wax and molded rigid over a steel block, offering near-metal crown resistance at half the weight.",
        (92, 58, 36), (146, 102, 56),
    ),
    ArmorSpec(
        "studded_leather_coif", "Studded Leather Coif", "leather", "head", "leather_helm", "studded_coif",
        82, 6, "Medium-Light",
        "Heavy cowhide coif reinforced across the temples and crown with domed brass rivets to deflect grazing blades.",
        (106, 68, 42), (206, 170, 74),
    ),
    ArmorSpec(
        "banded_leather_cap", "Banded Leather Cap", "leather", "head", "leather_helm", "banded_cap",
        96, 7, "Medium",
        "Domed boiled-leather cap braced by four intersecting leather-and-iron straps riveted to a sturdy brow band.",
        (84, 54, 36), (152, 162, 176),
    ),
    ArmorSpec(
        "leather_brigandine_cap", "Leather Brigandine Cap", "leather", "head", "leather_helm", "brigandine_cap",
        112, 8, "Medium",
        "Supple suede outer cap concealing small overlapping iron plates riveted inside for top-tier leather head defense.",
        (112, 56, 42), (186, 162, 102),
    ),

    # =========================================================================
    # 4. LEATHER CHEST ARMOR (10) — Bard tunics, rogue gear, gambesons, brigandines
    # =========================================================================
    ArmorSpec(
        "bards_laced_tunic", "Bard's Laced Tunic", "leather", "chest", "leather_chest", "tunic",
        18, 2, "Featherlight",
        "Tailored soft-leather tunic with cross-laced collar and flared hem, prized by minstrels for style and ease of motion.",
        (134, 72, 48), (212, 178, 104),
    ),
    ArmorSpec(
        "suede_scout_jerkin", "Suede Scout Jerkin", "leather", "chest", "leather_chest", "jerkin",
        26, 3, "Light",
        "Sleeveless brushed-suede vest laced tightly at the ribs so bowstrings and blades never snag.",
        (118, 86, 54), (82, 58, 36),
    ),
    ArmorSpec(
        "quilted_linen_aketon", "Quilted Linen Aketon", "leather", "chest", "leather_chest", "aketon",
        36, 4, "Light",
        "Vertical-channeled padded jacket stuffed with layered linen batting to absorb bruising impacts.",
        (182, 164, 132), (118, 86, 56),
    ),
    ArmorSpec(
        "rogues_fitted_doublet", "Rogue's Fitted Doublet", "leather", "chest", "leather_chest", "doublet",
        46, 4, "Light",
        "Close-cut dark oiled-leather doublet with hidden buckle straps that never rattle in tight corridors.",
        (64, 56, 52), (108, 92, 74),
    ),
    ArmorSpec(
        "padded_gambeson", "Padded Gambeson", "leather", "chest", "leather_chest", "gambeson",
        58, 5, "Medium-Light",
        "Thick medieval quilted war-coat stitched in tight diamond channels, capable of turning aside a hasty slash.",
        (146, 114, 78), (96, 68, 42),
    ),
    ArmorSpec(
        "heavy_buff_coat", "Heavy Buff Coat", "leather", "chest", "leather_chest", "buff_coat",
        72, 6, "Medium-Light",
        "Long-skirted coat cut from oil-tanned oxhide, flexible enough for swift swordplay yet tough against cuts.",
        (174, 134, 82), (118, 82, 44),
    ),
    ArmorSpec(
        "studded_leather_jerkin", "Studded Leather Jerkin", "leather", "chest", "leather_chest", "studded_jerkin",
        86, 7, "Medium",
        "Thick boiled-hide vest reinforced across the chest and abdomen with rows of domed iron studs.",
        (102, 64, 38), (186, 194, 204),
    ),
    ArmorSpec(
        "cuir_bouilli_corslet", "Cuir Bouilli Corslet", "leather", "chest", "leather_chest", "cuir_bouilli",
        102, 8, "Medium",
        "Sculpted torso shell of wax-boiled leather buckled at the sides, giving plate-like deflection without metal bulk.",
        (88, 52, 32), (168, 128, 66),
    ),
    ArmorSpec(
        "jack_of_plates", "Jack of Plates", "leather", "chest", "leather_chest", "jack_of_plates",
        120, 9, "Medium",
        "Sturdy canvas-and-leather doublet sewn internally with small overlapping iron squares that flex as you bend.",
        (114, 92, 64), (154, 162, 174),
    ),
    ArmorSpec(
        "masterwork_brigandine", "Masterwork Brigandine", "leather", "chest", "leather_chest", "brigandine",
        140, 10, "Medium",
        "Crimson-dyed leather doublet lined with articulated steel plates fastened by tidy rows of brass rivets.",
        (126, 44, 46), (218, 180, 78),
    ),

    # =========================================================================
    # 5. LEATHER PANTS (10) — Hose, breeches, leggings, chausses, cuisses
    # =========================================================================
    ArmorSpec(
        "deerskin_hose", "Deerskin Hose", "leather", "legs", "leather_legs", "hose",
        14, 2, "Featherlight",
        "Supple soft-tanned deerskin trousers stitched close to the calf for effortless sprinting and stealth.",
        (146, 106, 68), (104, 72, 44),
    ),
    ArmorSpec(
        "bards_soft_breeches", "Bard's Soft Breeches", "leather", "legs", "leather_legs", "breeches",
        22, 2, "Featherlight",
        "Full-cut leather breeches gathered neatly at the knee with decorative cord ties and reinforced pockets.",
        (122, 68, 52), (198, 166, 98),
    ),
    ArmorSpec(
        "reinforced_riding_trousers", "Reinforced Riding Trousers", "leather", "legs", "leather_legs", "trousers",
        30, 3, "Light",
        "Sturdy saddle-stitched leather trousers patched along the inner thigh and knees for long overworld journeys.",
        (106, 74, 46), (72, 48, 30),
    ),
    ArmorSpec(
        "scouts_leather_leggings", "Scout's Leather Leggings", "leather", "legs", "leather_legs", "leggings",
        40, 4, "Light",
        "Oiled-leather ranger trousers with wrapped shin gaiters that shrug off thorns, rocky scree, and low bites.",
        (82, 72, 48), (118, 96, 60),
    ),
    ArmorSpec(
        "padded_leather_chausses", "Padded Leather Chausses", "leather", "legs", "leather_legs", "padded_chausses",
        50, 5, "Light",
        "Laced quilted leggings lined with wool batting across the thighs to soften clumsy tumbles and strikes.",
        (152, 126, 92), (102, 74, 48),
    ),
    ArmorSpec(
        "heavy_buff_breeches", "Heavy Buff Breeches", "leather", "legs", "leather_legs", "buff_breeches",
        62, 5, "Medium-Light",
        "Dense oil-tanned buff leather breeches with double-layered knee caps built for rugged skirmishing.",
        (166, 126, 78), (114, 80, 46),
    ),
    ArmorSpec(
        "cuir_bouilli_cuisses", "Cuir Bouilli Cuisses", "leather", "legs", "leather_legs", "leather_cuisses",
        76, 6, "Medium-Light",
        "Boiled-leather thigh guards strapped over dark trousers, pairing rigid protection with light footwork.",
        (92, 56, 36), (156, 114, 62),
    ),
    ArmorSpec(
        "studded_leather_leggings", "Studded Leather Leggings", "leather", "legs", "leather_legs", "studded_leggings",
        90, 7, "Medium",
        "Heavy cowhide trousers lined down the outer thighs and shins with gleaming brass studs.",
        (102, 66, 40), (206, 172, 76),
    ),
    ArmorSpec(
        "splinted_leather_trousers", "Splinted Leather Trousers", "leather", "legs", "leather_legs", "splinted_leather",
        106, 8, "Medium",
        "Tough leather leggings reinforced vertically with narrow riveted iron splints along the front of each leg.",
        (86, 58, 38), (164, 174, 188),
    ),
    ArmorSpec(
        "brigandine_leggings", "Brigandine Leggings", "leather", "legs", "leather_legs", "brigandine_legs",
        124, 9, "Medium",
        "Fitted dyed-leather chausses concealing overlapping iron scales at the thigh and knee without noisy plate clatter.",
        (114, 48, 44), (204, 172, 86),
    ),

    # =========================================================================
    # 6. FIGHTER HELMS (10) — Iconic medieval steel helmets
    # =========================================================================
    ArmorSpec(
        "iron_cervelliere", "Iron Cervelliere", "fighter", "head", "fighter_helm", "cervelliere",
        25, 4, "Medium",
        "Hemispherical iron skullcap fitted snugly over a padded liner; light, breathable, and easy to see out of.",
        (146, 156, 170), (96, 104, 118),
    ),
    ArmorSpec(
        "iron_spangenhelm", "Iron Spangenhelm", "fighter", "head", "fighter_helm", "spangenhelm",
        36, 5, "Medium",
        "Early-medieval conical helm built from four iron plates riveted to sturdy vertical spangen strips.",
        (152, 162, 176), (192, 154, 72),
    ),
    ArmorSpec(
        "riveted_nasal_helm", "Riveted Nasal Helm", "fighter", "head", "fighter_helm", "nasal_helm",
        48, 6, "Medium",
        "Conical steel helm with a forged vertical nose guard that shields the face without sacrificing breathing.",
        (162, 172, 188), (112, 122, 138),
    ),
    ArmorSpec(
        "infantry_kettle_hat", "Infantry Kettle Hat", "fighter", "head", "fighter_helm", "kettle_hat",
        62, 7, "Medium",
        "Wide-brimmed steel infantry helm excelling at deflecting downward chops, arrows, and falling debris.",
        (158, 168, 182), (108, 118, 134),
    ),
    ArmorSpec(
        "open_face_bascinet", "Open-Face Bascinet", "fighter", "head", "fighter_helm", "bascinet",
        78, 8, "Medium-Heavy",
        "Pointed steel helm extending low around the cheeks with a draped chainmail aventail guarding the throat.",
        (172, 182, 198), (118, 126, 142),
    ),
    ArmorSpec(
        "sculpted_barbute", "Sculpted Barbute", "fighter", "head", "fighter_helm", "barbute",
        96, 9, "Medium-Heavy",
        "Sleek visorless barbute helm sculpted with a narrow T-shaped facial opening for strong jaw protection.",
        (178, 188, 204), (126, 134, 150),
    ),
    ArmorSpec(
        "gothic_sallet", "Gothic Sallet", "fighter", "head", "fighter_helm", "sallet",
        116, 10, "Medium-Heavy",
        "Gracefully elongated late-medieval steel helm with a pivoted visor slit and flared lobster-tail neck guard.",
        (184, 194, 210), (206, 174, 82),
    ),
    ArmorSpec(
        "crusader_great_helm", "Great Helm", "fighter", "head", "fighter_helm", "great_helm",
        138, 11, "Heavy",
        "Flat-topped cylindrical steel war helm enclosing the entire head behind a brass-trimmed cruciform eye slit.",
        (172, 182, 198), (222, 182, 72),
    ),
    ArmorSpec(
        "articulated_armet", "Articulated Armet", "fighter", "head", "fighter_helm", "armet",
        162, 12, "Heavy",
        "Compact rounded knightly helm whose hinged cheekpieces lock tight around the chin beneath a pointed visor.",
        (190, 200, 216), (138, 148, 166),
    ),
    ArmorSpec(
        "tournament_close_helm", "Tournament Close Helm", "fighter", "head", "fighter_helm", "close_helm",
        190, 13, "Heavy",
        "Pinnacle of common medieval armorcraft: a fully enclosed steel helm with fluted visor and gilded trim.",
        (198, 208, 224), (228, 188, 76),
    ),

    # =========================================================================
    # 7. FIGHTER ARMOR (10) — Mail, scale, lamellar, coat of plates, steel plate
    # =========================================================================
    ArmorSpec(
        "iron_ring_byrnie", "Iron Ring Byrnie", "fighter", "chest", "fighter_chest", "byrnie",
        32, 5, "Medium",
        "Hip-length shirt of interlocking iron rings offering reliable slash resistance without heavy plate weight.",
        (136, 146, 162), (96, 104, 118),
    ),
    ArmorSpec(
        "riveted_mail_hauberk", "Riveted Mail Hauberk", "fighter", "chest", "fighter_chest", "hauberk",
        48, 7, "Medium-Heavy",
        "Full-sleeved medieval hauberk of hand-riveted iron links cinched at the waist with a broad leather belt.",
        (148, 158, 174), (114, 78, 48),
    ),
    ArmorSpec(
        "iron_scale_hauberk", "Iron Scale Hauberk", "fighter", "chest", "fighter_chest", "scale_armor",
        66, 8, "Medium-Heavy",
        "Leather-backed tunic shingled with hundreds of leaf-shaped iron scales that turn thrusts and arrows alike.",
        (156, 166, 180), (186, 152, 72),
    ),
    ArmorSpec(
        "laced_lamellar_cuirass", "Laced Lamellar Cuirass", "fighter", "chest", "fighter_chest", "lamellar",
        86, 9, "Medium-Heavy",
        "Horizontal rows of rectangular steel plates laced tightly together with rawhide cords for sturdy torso flexibility.",
        (152, 162, 178), (146, 62, 52),
    ),
    ArmorSpec(
        "coat_of_plates", "Coat of Plates", "fighter", "chest", "fighter_chest", "coat_of_plates",
        108, 11, "Medium-Heavy",
        "Heavy woolen war surcoat reinforced internally with broad overlapping iron plates buckled across the back.",
        (134, 42, 48), (178, 188, 204),
    ),
    ArmorSpec(
        "transitional_breastplate", "Transitional Breastplate", "fighter", "chest", "fighter_chest", "breastplate",
        132, 12, "Heavy",
        "Single forged steel breastplate worn over mail, its rounded chest curve engineered to glance spear points aside.",
        (174, 184, 200), (118, 128, 144),
    ),
    ArmorSpec(
        "forged_steel_cuirass", "Forged Steel Cuirass", "fighter", "chest", "fighter_chest", "steel_cuirass",
        158, 13, "Heavy",
        "Matched breastplate and backplate buckled cleanly at the shoulders with an articulated steel fauld skirt.",
        (182, 192, 208), (126, 136, 154),
    ),
    ArmorSpec(
        "asymmetrical_plate_cuirass", "Asymmetrical Plate Cuirass", "fighter", "chest", "fighter_chest", "curved_plate",
        186, 14, "Heavy",
        "Smooth contoured steel cuirass paired with oversized asymmetrical shoulder pauldrons for battlefield durability.",
        (188, 198, 214), (196, 164, 76),
    ),
    ArmorSpec(
        "gothic_fluted_cuirass", "Gothic Fluted Cuirass", "fighter", "chest", "fighter_chest", "gothic_plate",
        218, 15, "Heavy",
        "Slender fluted Gothic cuirass embossed with radiating ridges that boost rigidity while trimming excess weight.",
        (194, 204, 220), (218, 180, 74),
    ),
    ArmorSpec(
        "maximilian_plate_armor", "Maximilian Plate Armor", "fighter", "chest", "fighter_chest", "maximilian_plate",
        255, 16, "Very Heavy",
        "Globose steel cuirass covered in crisp parallel fluting with roped borders and gilded brass edging.",
        (202, 212, 228), (232, 192, 76),
    ),

    # =========================================================================
    # 8. FIGHTER PANTS (10) — Mail chausses, greaves, poleyns, full leg harness
    # =========================================================================
    ArmorSpec(
        "iron_mail_chausses", "Mail Chausses", "fighter", "legs", "fighter_legs", "mail_chausses",
        26, 4, "Medium",
        "Tailored leggings of riveted iron mail laced behind the calf, providing full leg flexibility in combat.",
        (140, 150, 166), (96, 104, 118),
    ),
    ArmorSpec(
        "padded_steel_cuisses", "Padded Steel Cuisses", "fighter", "legs", "fighter_legs", "padded_cuisses",
        40, 6, "Medium",
        "Thick quilted gamboised thigh guards capped with forged steel plates buckled over the knees.",
        (158, 148, 128), (168, 178, 194),
    ),
    ArmorSpec(
        "splinted_steel_greaves", "Splinted Steel Greaves", "fighter", "legs", "fighter_legs", "splinted_greaves",
        56, 7, "Medium-Heavy",
        "Parallel steel splints riveted onto heavy leather backing, buckled tightly around the calves and shins.",
        (156, 166, 182), (108, 74, 46),
    ),
    ArmorSpec(
        "scale_plated_chausses", "Scale-Plated Chausses", "fighter", "legs", "fighter_legs", "scale_chausses",
        74, 8, "Medium-Heavy",
        "Reinforced war leggings shingled with overlapping steel scales from hip to ankle.",
        (160, 170, 186), (186, 152, 72),
    ),
    ArmorSpec(
        "hinged_steel_greaves", "Hinged Steel Greaves", "fighter", "legs", "fighter_legs", "hinged_greaves",
        94, 9, "Medium-Heavy",
        "Two-piece hinged steel shin armor shaped to the calf, enclosing the lower leg against low sweeps.",
        (174, 184, 200), (118, 128, 144),
    ),
    ArmorSpec(
        "poleyn_guarded_leggings", "Poleyn-Guarded Leggings", "fighter", "legs", "fighter_legs", "poleyn_legs",
        116, 10, "Heavy",
        "Mail-and-plate leg defenses fitted with flared steel poleyns that shield the knees from side strikes.",
        (178, 188, 204), (206, 172, 76),
    ),
    ArmorSpec(
        "tasset_cuisse_harness", "Tasset & Cuisse Harness", "fighter", "legs", "fighter_legs", "tasset_cuisses",
        140, 11, "Heavy",
        "Articulated steel thigh plates suspended beneath layered hip tassets for seamless waist-to-knee defense.",
        (182, 192, 208), (128, 138, 156),
    ),
    ArmorSpec(
        "curved_plate_leg_harness", "Curved Plate Leg Harness", "fighter", "legs", "fighter_legs", "curved_plate_legs",
        166, 12, "Heavy",
        "Smooth full-leg steel plate combining curved cuisses, compact poleyns, and closed greaves.",
        (188, 198, 214), (196, 164, 76),
    ),
    ArmorSpec(
        "gothic_fluted_leg_harness", "Gothic Fluted Leg Harness", "fighter", "legs", "fighter_legs", "gothic_legs",
        196, 13, "Heavy",
        "Sharply ridged fluted Gothic leg armor with pointed poleyn wings and contoured thigh plates.",
        (194, 204, 220), (218, 180, 74),
    ),
    ArmorSpec(
        "maximilian_full_leg_plate", "Maximilian Full Leg Plate", "fighter", "legs", "fighter_legs", "maximilian_legs",
        230, 14, "Very Heavy",
        "Masterfully fluted full steel leg harness with articulated lames, roped knee borders, and gilded rivets.",
        (202, 212, 228), (232, 192, 76),
    ),
    # =========================================================================
    # 9. CASTER PANTS / LEGS (8) — Hose, trousers, pleated skirts, silk leggings, brocade chausses
    # =========================================================================
    ArmorSpec(
        "linen_under_hose", "Linen Under-Hose", "caster", "legs", "caster_legs", "hose",
        10, 1, "Featherlight",
        "Plain unbleached linen hose tied at the waist with hemp cord, worn beneath novice robes on dusty trails.",
        (212, 204, 186), (154, 138, 114),
    ),
    ArmorSpec(
        "novice_wool_trousers", "Novice's Wool Trousers", "caster", "legs", "caster_legs", "trousers",
        18, 1, "Featherlight",
        "Dyed indigo wool trousers hemmed double at the cuff to keep out damp cellar drafts.",
        (72, 92, 142), (176, 162, 132),
    ),
    ArmorSpec(
        "scribe_pleated_skirt", "Scribe's Pleated Skirt", "caster", "legs", "caster_legs", "pleated_legs",
        28, 2, "Featherlight",
        "Layered cloth lower vestments pleated for easy kneeling at lecterns and campfires alike.",
        (88, 72, 126), (202, 174, 96),
    ),
    ArmorSpec(
        "cantor_silk_leggings", "Cantor's Silk Leggings", "caster", "legs", "caster_legs", "silk_legs",
        42, 2, "Featherlight",
        "Fine twilight-dyed silk leggings stitched with silvered hem thread that never rustles in solemn halls.",
        (78, 108, 152), (206, 214, 228),
    ),
    ArmorSpec(
        "hermit_homespun_breeches", "Hermit's Homespun Breeches", "caster", "legs", "caster_legs", "breeches",
        58, 3, "Light",
        "Sturdy brushed-wool breeches reinforced at the knees with waxed canvas for ridge-walking.",
        (114, 96, 74), (168, 142, 96),
    ),
    ArmorSpec(
        "scholar_velvet_chausses", "Scholar's Velvet Chausses", "caster", "legs", "caster_legs", "velvet_legs",
        76, 3, "Light",
        "Plush plum velvet chausses piped along the outer seam in gold braid and clasped with brass garters.",
        (116, 62, 112), (222, 184, 82),
    ),
    ArmorSpec(
        "warden_embroidered_trousers", "Warden's Embroidered Trousers", "caster", "legs", "caster_legs", "embroidered_legs",
        98, 4, "Light",
        "Heavy teal broadcloth trousers embroidered down both thighs with protective lantern-weave knots.",
        (56, 116, 124), (218, 186, 88),
    ),
    ArmorSpec(
        "archivist_brocade_leggings", "Archivist's Brocade Leggings", "caster", "legs", "caster_legs", "brocade_legs",
        125, 4, "Light",
        "Rich crimson-and-gold brocade leggings tailored for senior keepers of the Crownwatch stacks.",
        (134, 48, 58), (234, 198, 86),
    ),
    # =========================================================================
    # 10. FORESTMAN'S GREENWOOD ATTIRE SET PIECES (Head, Chest, Legs, Feet)
    # =========================================================================
    ArmorSpec(
        "forestmans_hood", "Forestman's Plumed Hood", "leather", "head", "leather_helm", "cowl",
        74, 4, "Light",
        "Emerald-dyed pointed leather hood pinned with a scarlet feather and brass stag clasp.",
        (36, 118, 52), (186, 52, 42),
        set_id="forestman",
    ),
    ArmorSpec(
        "forestmans_jerkin", "Forestman's Leather Jerkin", "leather", "chest", "leather_chest", "tunic",
        118, 7, "Light",
        "Supple greenwood-dyed leather jerkin laced with dark oak leather and stitched with hidden coin pockets.",
        (36, 118, 52), (132, 78, 38),
        set_id="forestman",
    ),
    ArmorSpec(
        "forestmans_breeches", "Forestman's Briar Breeches", "leather", "legs", "leather_legs", "breeches",
        92, 5, "Light",
        "Briar-proof forest-green deerskin breeches reinforced at the knee for silent stalking through brush.",
        (42, 108, 54), (112, 72, 40),
        set_id="forestman",
    ),
    ArmorSpec(
        "forestmans_boots", "Forestman's Soft-Tread Boots", "leather", "feet", "leather_boots", "boots",
        84, 4, "Light",
        "Turned-cuff emerald suede boots soled in quiet oiled hide for swift woodland travel.",
        (44, 102, 52), (124, 78, 42),
        set_id="forestman",
    ),
    # =========================================================================
    # 11. VERMILION KNIGHT REGALIA SET PIECES (Head, Chest, Legs, Hands, Feet)
    # =========================================================================
    ArmorSpec(
        "vermilion_knight_helm", "Vermilion Knight's Winged Helm", "fighter", "head", "fighter_helm", "armet",
        175, 12, "Heavy",
        "Crimson-enameled knightly armet trimmed in blackened steel, crowned with twin swept halo-wing crests of serrated crimson vanes.",
        (178, 28, 38), (28, 30, 36),
        set_id="vermilion_knight",
        icon_variant=9,
    ),
    ArmorSpec(
        "vermilion_knight_cuirass", "Vermilion Knight's Cuirass", "fighter", "chest", "fighter_chest", "gothic_plate",
        235, 15, "Heavy",
        "Fluted crimson steel cuirass edged in obsidian-black trim with layered shoulder pauldrons and an articulated fauld.",
        (178, 28, 38), (28, 30, 36),
        set_id="vermilion_knight",
        icon_variant=9,
    ),
    ArmorSpec(
        "vermilion_knight_greaves", "Vermilion Knight's Greaves", "fighter", "legs", "fighter_legs", "poleyn_legs",
        185, 12, "Heavy",
        "Articulated crimson plate leg harness with blackened steel knee poleyns and riveted thigh cuisses.",
        (178, 28, 38), (28, 30, 36),
        set_id="vermilion_knight",
        icon_variant=9,
    ),
    ArmorSpec(
        "vermilion_knight_gauntlets", "Vermilion Knight's Gauntlets", "fighter", "hands", "fighter_gauntlets", "gothic_gauntlets",
        140, 9, "Heavy",
        "Flared crimson steel gauntlets riveted with blackened knuckle plates for unyielding swordplay.",
        (178, 28, 38), (28, 30, 36),
        set_id="vermilion_knight",
        icon_variant=9,
    ),
    ArmorSpec(
        "vermilion_knight_sabatons", "Vermilion Knight's Sabatons", "fighter", "feet", "fighter_sabatons", "articulated_sabatons",
        145, 9, "Heavy",
        "Pointed crimson steel sabatons anchored with blackened ankle guards and armored soles for a steadfast charge.",
        (178, 28, 38), (28, 30, 36),
        set_id="vermilion_knight",
        icon_variant=9,
    ),
)


ARMOR_CATALOG: dict[str, CatalogArmorItem] = {spec.id: CatalogArmorItem(spec) for spec in ARMOR_SPECS}
