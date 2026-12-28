"""Real catalog gear, level and stats for the on-screen explorers (`WANDERER_ROSTER`).

Every explorer carries an actual `Inventory` + `CharacterProgression` exactly like a mercenary: the head / chest /
legs armor and weapon (and optional shield) named in `EXPLORER_LOADOUTS` are real `ITEM_CATALOG` items, equipped
through `Inventory.equip_slot`, so the level/stat requirements of `core/item_requirements.py` are enforced.
`build_explorer_gear` picks the lowest character level whose auto-spent stat points (1 per level, bucket focus
stats + Vitality, same as mercs) satisfy every piece, then `compute_character_stats` yields their STR/DEX/MAG/VIT.

Buckets are organisational only (they are not stored on `WandererProfile`): ``caster`` = cloth + staff/wand/slingshot,
``leather`` = leather + daggers/crossbow/rapier/seax, ``fighter`` = mail/plate + sword/axe/hammer (+ shield). The
catalog has no Caster leg armor, so casters' robes simply cover the default trousers.

Loadouts are static at start but the model is live: `ExplorerGear.equip_item_id` (an explorer "finds" or "buys" a
piece) re-equips and bumps `revision`, which `WandererVisual` watches to repaint the rig. No GPU state lives here.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass

from core.leveling import MAX_LEVEL, CharacterProgression
from core.stats import CharacterStats, compute_character_stats

BUCKET_FOCUS: dict[str, tuple[str, ...]] = {
    "caster": ("magic", "vitality"),
    "leather": ("dexterity", "vitality"),
    "fighter": ("strength", "vitality"),
}

ARMOR_SLOTS: tuple[str, ...] = ("head", "chest", "legs", "hands", "feet")
_STYLE_BY_CLASS: dict[str, str] = {"caster": "robe", "leather": "tunic", "fighter": "plate"}


@dataclass(frozen=True)
class ExplorerLoadout:
    """Static starting kit for one explorer (all ids are `ITEM_CATALOG` ids)."""

    bucket: str  # "caster" | "leather" | "fighter" (organisation only)
    head: str = ""
    chest: str = ""
    legs: str = ""
    hands: str = ""
    feet: str = ""
    weapon: str = ""
    offhand: str = ""
    focus: tuple[str, ...] = ()  # optional override of `BUCKET_FOCUS[bucket]` (e.g. a hammer-wielding smith)


def _c(**kw) -> ExplorerLoadout:
    return ExplorerLoadout("caster", **kw)


def _l(**kw) -> ExplorerLoadout:
    return ExplorerLoadout("leather", **kw)


def _f(**kw) -> ExplorerLoadout:
    return ExplorerLoadout("fighter", **kw)


EXPLORER_LOADOUTS: dict[str, ExplorerLoadout] = {
    # --- Casters: cloth head/chest + staff, wand or slingshot ---------------------------------------------------
    "trout_wizard": _c(head="diadem_of_the_seven_litanies", chest="shroud_of_the_first_cantor", weapon="sceptre_of_the_thunder_choir"),
    "spore_sylvie": _c(head="vesper_chant_hood", chest="lorica_woven_robe", weapon="hazel_dowsing_wand"),
    "scribe_elara": _c(head="scholars_linen_coif", chest="archivist_grand_mantle", weapon="cantors_apprentice_stave"),
    "fen_fiona": _c(head="star_stitched_chaperon", chest="ward_stitched_cassock", weapon="willow_spark_wand"),
    "frost_pip": _c(head="woolen_chaperon", chest="acolytes_woolen_robe", weapon="slingshot"),
    "caldera_nora": _c(head="cantors_silver_circlet", chest="astral_thread_mantle", weapon="emberthorn_wand"),
    "baker_marta": _c(head="pleated_linen_wimple", chest="linen_surplice", weapon="simple_wooden_staff"),
    "pine_lofi": _c(head="hammered_brass_circlet", chest="scholars_houppelande", weapon="rowan_ward_staff"),
    "bog_barnaby": _c(head="novice_cloth_hood", chest="travelers_linen_shroud", feet="rope_soled_sandals", weapon="tidecaller_driftwood_staff"),
    "glimmer_odette": _c(head="silver_wire_chaplet", chest="embroidered_chasuble", hands="silk_prayer_gloves", weapon="witch_hazel_seeker_rod"),
    "ember_idris": _c(head="velvet_coronet", chest="canticles_vestment", feet="scholars_soft_shoes", weapon="powder_keg_blasting_rod"),
    # --- Leather: skullcaps/coifs, gambesons/brigandines, leggings + daggers, crossbow, rapier, seax ------------
    "mesa_milo": _l(head="padded_arming_cap", chest="rogues_fitted_doublet", legs="scouts_leather_leggings", weapon="twin_daggers"),
    "prairie_wren": _l(head="soft_leather_coif", chest="suede_scout_jerkin", legs="bards_soft_breeches", weapon="crossbow"),
    "forest_rowan": _l(head="rangers_leather_cowl", chest="padded_gambeson", legs="reinforced_riding_trousers", weapon="crossbow"),
    "briar_wren": _l(head="stitched_huntsman_cap", chest="bards_laced_tunic", legs="deerskin_hose", weapon="seax"),
    "prairie_finn": _l(head="buff_leather_hood", chest="heavy_buff_coat", legs="heavy_buff_breeches", weapon="rapier"),
    "shiny_hunter99": _l(head="cuir_bouilli_cap", chest="studded_leather_jerkin", legs="studded_leather_leggings", weapon="shamshir"),
    "dock_gremlin": _l(head="rawhide_skullcap", chest="quilted_linen_aketon", legs="padded_leather_chausses", weapon="twin_daggers"),
    "coral_claire": _l(head="leather_brigandine_cap", chest="masterwork_brigandine", legs="brigandine_leggings", weapon="gale_cutter_rapier"),
    "wyrd_gideon": _l(head="rangers_leather_cowl", chest="rogues_fitted_doublet", legs="scouts_leather_leggings", weapon="twin_daggers"),
    "tidepool_remy": _l(head="feathered_minstrel_cap", chest="cuir_bouilli_corslet", legs="cuir_bouilli_cuisses", feet="soft_deerskin_boots",
                        weapon="gale_twin_dirks"),
    "dusty_marisol": _l(head="banded_leather_cap", chest="jack_of_plates", legs="splinted_leather_trousers", hands="archers_shooting_gloves",
                        weapon="horn_recurve_bow"),
    "thornwood_maeve": _l(head="forestmans_hood", chest="forestmans_jerkin", legs="forestmans_breeches", feet="forestmans_boots",
                          weapon="yew_hunting_bow"),
    # --- Fighters: mail / plate + swords, axe, hammer, shields -------------------------------------------------
    "sunset_sam": _f(head="iron_cervelliere", chest="iron_ring_byrnie", legs="iron_mail_chausses", weapon="arming_sword", offhand="umbo_linden_round_shield"),
    "iron_bram": _f(head="crusader_great_helm", chest="laced_lamellar_cuirass", legs="scale_plated_chausses", weapon="tundra_gothic_axe"),  # two-handed: no shield
    "taiga_tor": _f(head="riveted_nasal_helm", chest="iron_scale_hauberk", legs="splinted_steel_greaves", weapon="zweihander"),
    "smith_toren": _f(head="iron_spangenhelm", chest="coat_of_plates", legs="padded_steel_cuisses", weapon="war_hammer",
                      offhand="iron_boss_buckler", focus=("strength", "magic", "vitality")),
    "badlands_kade": _f(head="sculpted_barbute", chest="ember_tempered_breastplate", legs="strider_hinged_greaves", weapon="embertongue_flamberge"),
    "cactus_jack": _f(head="storm_crested_sallet", chest="sun_gilded_coat_of_plates", legs="iron_vow_poleyn_leggings",
                      weapon="ironwake_spatha", offhand="ironbound_vanguard_kite"),
    "taiga_astrid": _f(head="gilded_oath_bascinet", chest="sigil_linked_hauberk", legs="ward_etched_tasset_cuisses",
                       weapon="wardwrights_arming_sword", offhand="heraldic_azure_heater"),
    "watch_garrick": _f(head="armet_of_unbroken_valor", chest="aegis_plate_of_the_bastion", legs="greaves_of_the_unyielding_stride",
                        weapon="dawnbringer_longsword", offhand="suncrest_paladin_heater"),
    "copper_dagna": _f(head="infantry_kettle_hat", chest="riveted_mail_hauberk", legs="hinged_steel_greaves", hands="splinted_iron_gloves",
                       weapon="flanged_mace", offhand="steel_rondache", focus=("strength", "magic", "vitality")),
    "ashen_tobias": _f(head="open_face_bascinet", chest="transitional_breastplate", legs="poleyn_guarded_leggings",
                       feet="hobnailed_marching_boots", weapon="two_handed_mace", focus=("strength", "magic", "vitality")),
    "summit_kofi": _f(head="gothic_sallet", chest="forged_steel_cuirass", legs="tasset_cuisse_harness", feet="frostwalker_sollerets",
                      weapon="backsword", offhand="teardrop_kite_shield"),
    "canyon_yara": _f(head="iron_cervelliere", chest="iron_scale_hauberk", legs="iron_mail_chausses", weapon="spatha",
                      offhand="studded_oak_targe"),
}

_EQUIP_ORDER: tuple[str, ...] = ("chest", "head", "legs", "hands", "feet", "weapon", "offhand")


def _stable_seed(handle: str, item_id: str) -> int:
    return zlib.crc32(f"{handle}:{item_id}".encode("utf-8")) & 0xFFFFFFFF


class ExplorerGear:
    """An explorer's own `Inventory`, level, stat allocation and live `CharacterStats` (mercenary-style)."""

    def __init__(self, handle: str, loadout: ExplorerLoadout) -> None:
        from core.inventory import Inventory

        self.handle = handle
        self.loadout = loadout
        self.bucket = loadout.bucket
        self.focus: tuple[str, ...] = loadout.focus or BUCKET_FOCUS.get(loadout.bucket, ())
        self.progress = CharacterProgression(focus=self.focus)
        self.progress.set_level(1)
        self.progress.auto_spend()
        self.inventory = Inventory()
        self.inventory.requirement_provider = lambda: (self.progress.level, self.progress.allocated_stats)
        self.stats: CharacterStats = compute_character_stats(self.inventory, None, allocated_stats=self.progress.allocated_stats)
        self.revision: int = 0

    # --- identity ---------------------------------------------------------------------------------------------
    @property
    def char_level(self) -> int:
        return int(self.progress.level)

    def stat_totals(self) -> dict[str, int]:
        """Live STR/DEX/MAG/VIT totals (baseline + spent points + equipped gear)."""
        return self.stats.as_dict()

    def sync(self) -> None:
        """Recompute live stats after any level / equipment change and bump `revision` for the 3D rig."""
        self.stats = compute_character_stats(self.inventory, None, allocated_stats=self.progress.allocated_stats)
        self.revision += 1

    def set_char_level(self, level: int) -> None:
        """Jump to `level`, re-spending every point on the focus stats (mercenary behaviour)."""
        self.progress.set_level(level)
        self.progress.auto_spend()
        self.sync()

    # --- gear -------------------------------------------------------------------------------------------------
    def equipped(self, slot: str):
        """Equipped `InventoryItem` for `slot` in head/chest/legs/hands/feet/weapon/offhand (or None)."""
        if slot == "weapon":
            return self.inventory.get_equipped("weapon")
        if slot == "offhand":
            return self.inventory.get_equipped("offhand")
        return self.inventory.get_equipped("armor", slot)

    def snapshot(self) -> tuple[str, ...]:
        """Cache key `(weapon, offhand, head, chest, legs, hands, feet)` of equipped item ids."""
        return tuple(
            str(getattr(self.equipped(s), "item_id", "") or "")
            for s in ("weapon", "offhand", "head", "chest", "legs", "hands", "feet")
        )

    def equip_item_id(self, item_id: str, *, quiet: bool = False) -> bool:
        """Add catalog item `item_id` and equip it (swapping the old piece into the pack) if requirements allow.

        This is how an explorer "finds" or "buys" better gear; returns False (and drops the item) when the
        explorer's level/stats are too low or the id is unknown.
        """
        from assets.items import get_item

        cat_item = get_item(item_id)
        if cat_item is None:
            return False
        inv_item = cat_item.to_inventory_item(rng=random.Random(_stable_seed(self.handle, item_id)))
        idx = self.inventory.add_item(inv_item)
        if idx is None:
            return False
        ok, _msg = self.inventory.equip_slot(idx)
        if not ok:
            self.inventory.remove_slot(idx)
            return False
        if not quiet:
            self.sync()
        return True

    def _equip_loadout(self) -> bool:
        ok = True
        for slot in _EQUIP_ORDER:
            iid = getattr(self.loadout, slot, "")
            if iid and not self.equip_item_id(iid, quiet=True):
                ok = False
                break
        self.sync()
        want = tuple(getattr(self.loadout, k, "") for k in ("weapon", "offhand", "head", "chest", "legs", "hands", "feet"))
        return ok and self.snapshot() == want  # a two-handed weapon would silently drop a shield, etc.


def build_explorer_gear(handle: str) -> ExplorerGear | None:
    """Create `handle`'s `ExplorerGear` at the lowest level that can wear its whole loadout (None if no loadout)."""
    loadout = EXPLORER_LOADOUTS.get(handle)
    if loadout is None:
        return None
    for level in range(1, MAX_LEVEL + 1):
        gear = ExplorerGear(handle, loadout)
        gear.set_char_level(level)
        if gear._equip_loadout():
            return gear
    raise ValueError(f"explorer {handle!r} loadout cannot be equipped at any level")


_GEAR_CACHE: dict[str, ExplorerGear | None] = {}


def build_troop_gear(unit_id: str, bucket: str, slots: tuple[tuple[str, str], ...]) -> ExplorerGear | None:
    """Shared `ExplorerGear` for a fort garrison troop type (`core.fort_garrison.TroopSpec.loadout`), cached per unit.

    Equips at the lowest level that can wear the kit, exactly like `build_explorer_gear`; None when the kit is invalid.
    """
    key = f"troop:{unit_id}"
    if key in _GEAR_CACHE:
        return _GEAR_CACHE[key]
    loadout = ExplorerLoadout(bucket, **{slot: iid for slot, iid in slots})
    gear: ExplorerGear | None = None
    for level in range(1, MAX_LEVEL + 1):
        cand = ExplorerGear(key, loadout)
        cand.set_char_level(level)
        if cand._equip_loadout():
            gear = cand
            break
    _GEAR_CACHE[key] = gear
    return gear


def gear_for_handle(handle: str) -> ExplorerGear | None:
    """Shared default `ExplorerGear` for `handle` (used by visuals built without a simulated player)."""
    if handle not in _GEAR_CACHE:
        _GEAR_CACHE[handle] = build_explorer_gear(handle)
    return _GEAR_CACHE[handle]


def armor_palette(item) -> tuple[tuple[int, int, int], tuple[int, int, int], str]:
    """`(primary_rgb, accent_rgb, style)` for an equipped armor `InventoryItem`; style is robe/tunic/plate by class."""
    from assets.items import get_item

    cat_item = get_item(str(getattr(item, "item_id", "") or ""))
    if cat_item is not None and hasattr(cat_item, "primary_rgb"):
        style = _STYLE_BY_CLASS.get(str(getattr(cat_item, "armor_class", "caster")), "robe")
        return tuple(cat_item.primary_rgb), tuple(cat_item.accent_rgb), style  # type: ignore[return-value]
    return (96, 96, 110), (200, 180, 110), "tunic"
