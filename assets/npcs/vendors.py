"""Vendor profiles: every shopkeeper's own shelf, price habits and place in the living economy.

Before profiles, a shop's stock was "everything of its category", so two armor vendors would have sold the same gear.
A `VendorProfile` instead describes *what kind* of wares a vendor deals in (categories, armor class, slots, subtypes),
*how many* they keep on the shelf (`stock_size`), *how many of those rotate weekly* (`rotating`) and their *tastes*
(`taste` multipliers on rarity / armor class / slot / subtype tags). The shelf itself is derived, never saved:

* items are scored with a seeded exponential race (`-ln(u) / weight`, `u = crc32(vendor|item|epoch)`), so a vendor
  keeps the same core stock forever (epoch 0) while `rotating` slots turn over each in-game week (the stock epoch),
* selection is stratified by (armor class, slot) / subtype group, so every vendor still covers every slot they
  claim to deal in while two vendors of the same class hold different pieces,
* zero GPU, zero saved state, one pass over the (cached) catalog when a shop window opens.

`price_factors` gives each vendor their own markup / buy-bias on top of the global market index, and the economy
modules (`core/market.py`, `core/item_market.py`, `core/auction_house.py`, `core/guilds.py`) read the same registry
so a new vendor automatically has a purse, a trade role, a collector's estate and a guild loyalty.
"""
from __future__ import annotations

import hashlib
import math
import zlib
from dataclasses import dataclass
from typing import Any, Callable, Iterable

WEEK_DAYS: int = 7

RARE_FAMILIAR_IDS: tuple[str, ...] = ("snowbell_charm", "inkfeather_quill", "wyrdstone_sliver")


@dataclass(frozen=True)
class VendorProfile:
    vendor_id: str                       # the shopkeeper's `npc_id` (purse owner, market actor, patron handle)
    shop_id: str
    categories: tuple[str, ...]          # `Item.category` values the vendor deals in
    stock_size: int                      # shelf size (0 = every eligible item)
    rotating: int = 0                    # how many of `stock_size` turn over each stock epoch (week)
    armor_classes: tuple[str, ...] = ()  # armor filter: caster | leather | fighter (empty = all)
    slots: tuple[str, ...] = ()          # armor_slot filter (empty = all)
    subtypes: tuple[str, ...] = ()       # item.subtype filter (empty = all)
    reagents: bool = False               # also stocks the vendor alchemy reagents
    always: tuple[str, ...] = ()         # item ids that are always on the shelf (when eligible)
    taste: tuple[tuple[str, float], ...] = ()  # tag -> selection weight multiplier (rarity/class/slot/subtype)
    markup: float = 1.0                  # multiplies the vendor buy price of every item
    buy_bias: float = 1.0                # multiplies what the vendor pays for items in their taste
    good: str = "arms"                   # core.market good the vendor trades
    guild: str | None = None             # loyalty: the guild whose Moot form nudges their prices
    blurb: str = ""                      # short specialty line (remarks, wiki)
    display_name: str = ""               # patron/auction name (newcomers; the Faire folk already have one)
    estate: int = 0                      # collector's estate at the Auction House (0 = not a bidder)
    craft_inputs: tuple[tuple[str, float], ...] = ()   # core.market inputs consumed per craft (newcomers)
    craft_rate: float = 0.0              # core.market output units/hour at index 1.0 (0 = does not craft)
    home_biome: str = ""                 # biome whose herb pool supplies the vendor (thins the shelf, lifts herb pay)
    familiar_pool: tuple[str, ...] = ()  # rare familiar charms: each rolls weekly (`PetSpec.vendor_odds`)
    pool_ids: tuple[str, ...] = ()       # extra lazy (non-`ITEM_CATALOG`) item ids eligible for the rotating shelf
    collects: tuple[str, ...] = ()       # auction categories the vendor bids on (default: gear categories they sell)
    services: tuple[str, ...] = ()       # crafter services offered at the counter (see `core/vendor_services.py`)

    @property
    def taste_map(self) -> dict[str, float]:
        return dict(self.taste)


# --- registry ----------------------------------------------------------------------------------------------------
# Existing Faire vendors are migrated onto the same subset system; the five newcomers follow.
_PROFILES: tuple[VendorProfile, ...] = (
    VendorProfile(
        "merchant_garrick", "faire_weapons", ("weapon", "ammo"), stock_size=26, rotating=8,
        subtypes=("sword", "dagger", "axe", "crossbow", "bow", "slingshot", "mace", "arrows", "bolts", "pellets"),
        always=("crossbow", "arrows", "bolts", "pellets"),
        taste=(("sword", 1.3), ("bow", 1.3), ("dagger", 1.2), ("common", 1.2), ("mace", 0.7)), good="arms", guild="ironvein",
        blurb="blades, bows, arrows and the odd mace",
    ),
    VendorProfile(
        "merchant_toren", "faire_armor", ("armor", "shield"), stock_size=40, rotating=8,
        taste=(("fighter", 1.2), ("shield", 1.4), ("renowned", 0.8)), good="armor", guild="ironvein",
        blurb="mixed plate, hide and cloth for the road",
    ),
    VendorProfile(
        "merchant_vespera", "faire_trinkets", ("trinket",), stock_size=16, rotating=5,
        always=("truffle_piglet_figurine", "pocket_dragonling_scale"),
        taste=(("charm", 1.2), ("renowned", 0.7)), markup=1.04, buy_bias=1.06, good="charms", guild="wayfarers",
        blurb="amulets, pocket charms and familiar figurines", familiar_pool=RARE_FAMILIAR_IDS,
    ),
    VendorProfile(
        "merchant_orin", "faire_magic_weapons", ("weapon",), stock_size=16, rotating=5, subtypes=("staff",),
        always=("simple_wooden_staff", "cantors_apprentice_stave"),
        taste=(("magic", 1.3), ("common", 1.1)), good="arms", guild="wayfarers",
        blurb="staves and cantors' focuses",
    ),
    VendorProfile(
        "merchant_mireille", "faire_apothecary", ("consumable",), stock_size=0, reagents=True,
        always=("pot_minor_healing_d",), good="tonics", guild="greenhand",
        blurb="tonics, salves and brewing reagents",
    ),
    VendorProfile(
        "hermit_halvar", "alpine_hermit", ("consumable",), stock_size=8, rotating=3, reagents=True,
        always=("pot_minor_healing_d",), markup=1.10, good="tonics", guild="ironvein",
        blurb="hardy supplies for the frozen peaks",
    ),
    # --- the five newcomers ---
    VendorProfile(
        "crown_tailor_odalys", "crown_tailor", ("armor",), stock_size=26, rotating=6, armor_classes=("caster",),
        taste=(("magic", 1.4), ("renowned", 0.9), ("gloves", 1.2), ("boots", 1.2)), markup=1.03,
        good="armor", guild="wayfarers", blurb="robes, cowls, mitts and slippers",
        display_name="Odalys", estate=210_000, craft_inputs=(("herbs", 0.4),), craft_rate=0.35,
    ),
    VendorProfile(
        "crown_tanner_hobb", "crown_tanner", ("armor", "weapon", "ammo"), stock_size=26, rotating=6,
        armor_classes=("leather",), subtypes=(
            "leather_helm", "leather_chest", "leather_legs", "leather_gloves", "leather_boots",
            "crossbow", "bow", "slingshot", "arrows", "bolts", "pellets",
        ),
        taste=(("common", 1.2), ("magic", 1.1)), buy_bias=1.05, good="armor", guild="greenhand",
        blurb="cured leathers and ranged kit",
        display_name="Hobb", estate=190_000, craft_inputs=(("hides", 0.3), ("ore", 0.1)), craft_rate=0.35,
    ),
    VendorProfile(
        "taiga_trapper_ysolde", "taiga_lodge", ("armor", "weapon", "ammo", "profession", "consumable"), stock_size=22, rotating=6,
        armor_classes=("leather",), slots=("hands", "feet", "legs"),
        subtypes=("leather_legs", "leather_gloves", "leather_boots", "dagger", "bow", "arrows", "fishing_rod", "pickaxe", "sickle"),
        always=("fishing_rod", "pickaxe", "herbalist_sickle", "pot_minor_healing_d"), taste=(("magic", 1.3), ("profession", 1.4)), markup=0.97, buy_bias=1.08, good="armor",
        guild="lanternreed", blurb="trapper's furs, tiered field tools, bows and hardy balms",
        display_name="Ysolde Kask", estate=150_000, craft_inputs=(("hides", 0.4),), craft_rate=0.25,
    ),
    VendorProfile(
        "dwarven_forgemaster_brokk", "dwarven_forge", ("armor", "shield", "weapon", "profession"), stock_size=28, rotating=6,
        armor_classes=("fighter",), subtypes=(
            "fighter_helm", "fighter_chest", "fighter_legs", "fighter_gauntlets", "fighter_sabatons", "shield", "mace", "pickaxe",
        ),
        taste=(("shield", 1.5), ("mace", 1.3), ("renowned", 1.1)), markup=1.05, buy_bias=1.10, good="armor",
        guild="deepdelvers", blurb="dwarf-forged plate, bucklers and maces",
        display_name="Brokk Ironvein", estate=270_000, craft_inputs=(("steel", 0.5),), craft_rate=0.35,
    ),
    VendorProfile(
        "bog_witch_maren", "fen_witch", ("consumable",), stock_size=11, rotating=4,
        always=("rg_fen_dew", "pot_redcap_broth_d", "pot_umbraward_d", "pot_nightshade_cloak_d"),
        pool_ids=(
            "pot_redcap_broth_t", "pot_verdantward_d", "pot_tideward_d", "pot_hush_draught_d", "pot_umbraward_t",
            "pot_verdantward_t", "pot_nightshade_cloak_t", "pot_thornbark_brew_d", "pot_duskblood_philter_d",
            "pot_foragers_tonic_d", "pot_fortune_draught_d", "pot_rejuvenating_brew_d",
        ),
        taste=(("resist", 1.3), ("stealth", 1.3)), markup=1.06, buy_bias=1.08, good="elixirs", guild="greenhand",
        blurb="fen-brewed wards, cloaks and redcap broth",
        display_name="Bog-Witch Maren", estate=140_000, collects=("trinket",),
        craft_inputs=(("herbs", 0.7), ("ore", 0.2)), craft_rate=0.9,
        home_biome="fen", services=("potion_aging",),
    ),
    VendorProfile(
        "wandering_jester_quill", "wandering_jester", ("trinket", "weapon", "consumable"), stock_size=12, rotating=12,
        subtypes=("necklace", "charm", "pet", "staff"), reagents=True,
        taste=(("renowned", 1.6), ("magic", 1.4), ("charm", 1.2)), markup=1.18, buy_bias=1.12, good="charms",
        guild=None, blurb="curios gathered from far-off lands; the stock changes with every stop",
        familiar_pool=RARE_FAMILIAR_IDS,
        display_name="Quill Marrowmere", estate=180_000,
    ),
    VendorProfile(
        "cinderstead_apothecary_morwen", "cinderstead_apothecary", ("consumable",), stock_size=12, rotating=3, reagents=True,
        always=("rg_wyrd_dust", "pot_wyrd_tincture_t", "pot_ash_salve_d", "pot_comet_elixir_e", "rg_empty_vial"),
        markup=1.08, buy_bias=1.06, good="tonics", guild=None,
        blurb="Cinderstead comet-tinctures, ash-salves and wyrdstone dust",
        display_name="Apothecary Morwen Grim", estate=165_000,
    ),
    VendorProfile(
        "cinderstead_fence_silas", "cinderstead_fence", ("weapon", "trinket", "profession", "gem"), stock_size=18, rotating=6,
        always=("pickaxe", "herbalist_sickle", "fishing_rod", "rg_wyrd_dust"),
        taste=(("magic", 1.3), ("dagger", 1.4), ("charm", 1.2)), markup=1.12, buy_bias=1.10, good="charms", guild=None,
        blurb="scavenged Cinderstead relics, field tools and shard-touched curios",
        display_name="Silas Knell", estate=175_000,
    ),
)
VENDOR_PROFILES: dict[str, VendorProfile] = {p.vendor_id: p for p in _PROFILES}
PROFILE_BY_SHOP: dict[str, VendorProfile] = {p.shop_id: p for p in _PROFILES}

# Shop-window nouns for the title bar ("N Armors").
SHOP_NOUNS: dict[str, str] = {
    "faire_armor": "Armors", "faire_trinkets": "Trinkets", "faire_apothecary": "Potions",
    "faire_magic_weapons": "Staves", "alpine_hermit": "Supplies", "crown_tailor": "Garments",
    "crown_tanner": "Leathers", "taiga_lodge": "Furs & Tools", "dwarven_forge": "Forgings",
    "wandering_jester": "Curios",
    "cinderstead_apothecary": "Comet Brews",
    "cinderstead_fence": "Scavenged Goods",
    "fen_witch": "Fen Brews",
}

# Consignments: pieces a vendor won at the Crownwatch auction, offered as one-off extras on their shelf.
_CONSIGN_GET: Callable[[str], list[str]] | None = None
_CONSIGN_SOLD: Callable[[str, str], None] | None = None
_GUILD_RANKS: Callable[[], dict[str, int]] | None = None   # guild_id -> 0-based Moot rank


def set_consignment_hooks(get: Callable[[str], list[str]] | None, sold: Callable[[str, str], None] | None) -> None:
    global _CONSIGN_GET, _CONSIGN_SOLD
    _CONSIGN_GET, _CONSIGN_SOLD = get, sold


def set_guild_rank_provider(provider: Callable[[], dict[str, int]] | None) -> None:
    global _GUILD_RANKS
    _GUILD_RANKS = provider


def consigned_ids(vendor_id: str) -> list[str]:
    if _CONSIGN_GET is None:
        return []
    try:
        return list(_CONSIGN_GET(vendor_id))
    except Exception:
        return []


def note_consignment_sold(vendor_id: str, item_id: str) -> None:
    if _CONSIGN_SOLD is not None:
        try:
            _CONSIGN_SOLD(vendor_id, item_id)
        except Exception:
            pass


def guild_rank(p: VendorProfile) -> int | None:
    """The vendor's guild's current Moot rank (0 = leading), or None without a guild/board."""
    if p.guild is None or _GUILD_RANKS is None:
        return None
    try:
        return _GUILD_RANKS().get(p.guild)
    except Exception:
        return None


# Stock epoch (the realm week). `main.py` installs the live calendar; tests/headless default to week 0.
_EPOCH_PROVIDER: Callable[[], int] | None = None


def set_stock_epoch_provider(provider: Callable[[], int] | None) -> None:
    global _EPOCH_PROVIDER
    _EPOCH_PROVIDER = provider


def stock_epoch() -> int:
    if _EPOCH_PROVIDER is None:
        return 0
    try:
        return int(_EPOCH_PROVIDER())
    except Exception:
        return 0


def week_of(year: int, day: int) -> int:
    """Realm week index (100-day years, 7-day weeks)."""
    return (int(year) * 100 + int(day)) // WEEK_DAYS


def profile_for_shop(shop_id: str) -> VendorProfile | None:
    return PROFILE_BY_SHOP.get(shop_id)


def vendor_for_npc(npc_id: str) -> VendorProfile | None:
    return VENDOR_PROFILES.get(npc_id)


def vendors_for_biome(biome: str) -> list[VendorProfile]:
    """Vendors whose herb supply comes from `biome` (their shelves and prices follow its ecology pool)."""
    return [p for p in _PROFILES if p.home_biome and p.home_biome == biome]


def supply_chronicle_line(ecology_line: str) -> str | None:
    """Turn an ecology band line ("... the fen herbs have grown scarce") into the home vendor's own Chronicle line."""
    low = ecology_line.lower()
    for p in _PROFILES:
        if not p.home_biome:
            continue
        label = f"{p.home_biome.replace('_', ' ')} herbs"
        if label not in low:
            continue
        who = p.display_name or p.vendor_id
        if "scarce" in low:
            return f"{who}'s shelves are thinning, and she pays dearly for fresh {label}."
        if "returning" in low:
            return f"With the {label} returning, {who} is restocking her shelves."
    return None


def home_place_label(vendor_id: str) -> str | None:
    """Pretty biome name of a vendor's `home_biome` (chat/history venue tag), or None for Faire/town vendors."""
    p = VENDOR_PROFILES.get(vendor_id or "")
    if p is None or not p.home_biome:
        return None
    from core.virtual_explorers import BIOME_PRETTY

    return BIOME_PRETTY.get(p.home_biome)


# --- eligibility, tags and the seeded race -----------------------------------------------------------------------
def _rarity_tag(item: Any) -> str:
    r = getattr(item, "rarity", "common")
    return str(getattr(r, "name", r)).strip().lower()


def item_tags(item: Any) -> tuple[str, ...]:
    """Taste tags of an item: rarity, armor class, slot, subtype and its tail word (`leather_gloves` -> gloves)."""
    sub = str(getattr(item, "subtype", "") or "")
    tags = [_rarity_tag(item), sub, str(getattr(item, "category", "") or "")]
    if sub:
        tags.append(sub.rsplit("_", 1)[-1])
    ac = getattr(item, "armor_class", None)
    if ac:
        tags.append(str(ac))
    sl = getattr(item, "armor_slot", None)
    if sl:
        tags.append(str(sl))
    return tuple(t for t in tags if t)


def _eligible(p: VendorProfile, item: Any) -> bool:
    cat = getattr(item, "category", "")
    if cat not in p.categories:
        return False
    if not bool(getattr(item, "vendor_sold", True)):
        return False
    if cat == "armor":
        if p.armor_classes and getattr(item, "armor_class", None) not in p.armor_classes:
            return False
        if p.slots and getattr(item, "armor_slot", None) not in p.slots:
            return False
    sub = str(getattr(item, "subtype", "") or "")
    if p.subtypes and cat in ("weapon", "ammo", "armor", "trinket", "shield", "profession", "consumable"):
        # `subtypes` narrows only the categories it names members of; an armor subtype list never drops a shield etc.
        if sub not in p.subtypes and not _subtype_unlisted(p, cat):
            return False
    return True


def _subtype_unlisted(p: VendorProfile, cat: str) -> bool:
    """A category none of whose subtypes appear in `p.subtypes` is not subtype-filtered at all."""
    return not _category_has_listed_subtype(p, cat)


def _category_has_listed_subtype(p: VendorProfile, cat: str) -> bool:
    cache = _SUBTYPES_BY_CATEGORY_CACHE.get(cat)
    if cache is None:
        from assets.items import ITEM_CATALOG

        cache = frozenset(str(getattr(i, "subtype", "") or "") for i in ITEM_CATALOG.values() if i.category == cat)
        _SUBTYPES_BY_CATEGORY_CACHE[cat] = cache
    return any(s in cache for s in p.subtypes)


_SUBTYPES_BY_CATEGORY_CACHE: dict[str, frozenset[str]] = {}


def _u(vendor_id: str, item_id: str, epoch: int) -> float:
    """Stable uniform (0,1] from crc32 (never `hash()`, so reloads and processes agree)."""
    h = zlib.crc32(f"{vendor_id}|{item_id}|{epoch}".encode("utf-8")) & 0xFFFFFFFF
    return (h + 1) / 4294967297.0


def _score(p: VendorProfile, item: Any, epoch: int, taste: dict[str, float]) -> float:
    """Exponential-race key: smaller is more likely to be picked; weight multiplies the item's chance."""
    w = 1.0
    for t in item_tags(item):
        w *= taste.get(t, 1.0)
    return -math.log(_u(p.vendor_id, str(item.id), epoch)) / max(0.05, w)


def _group_key(item: Any) -> str:
    ac, sl = getattr(item, "armor_class", None), getattr(item, "armor_slot", None)
    if ac and sl:
        return f"{ac}:{sl}"
    return f"{item.category}:{getattr(item, 'subtype', '')}"


def _pool(p: VendorProfile) -> list[Any]:
    from assets.items import ITEM_CATALOG, get_item

    pool = [it for it in ITEM_CATALOG.values() if _eligible(p, it)]
    have = {str(it.id) for it in pool}
    for iid in p.always:
        if iid not in have:
            it = get_item(iid)
            if it is not None:
                pool.append(it)
                have.add(iid)
    for iid in p.pool_ids:
        if iid not in have:
            it = get_item(iid)
            if it is not None:
                pool.append(it)
                have.add(iid)
    if p.reagents:
        from assets.items.alchemy_items import alchemy_item_catalog
        from assets.professions.alchemy import VENDOR_REAGENT_IDS

        cat = alchemy_item_catalog()
        pool.extend(cat[rid] for rid in VENDOR_REAGENT_IDS if rid in cat and rid not in have)
    return pool


def _pick(p: VendorProfile, items: list[Any], n: int, epoch: int, taste: dict[str, float]) -> list[Any]:
    """Stratified top-`n`: each (class, slot)/subtype group gets a quota proportional to its size (min 1)."""
    if n >= len(items):
        return list(items)
    groups: dict[str, list[Any]] = {}
    for it in items:
        groups.setdefault(_group_key(it), []).append(it)
    total = float(len(items))
    chosen: list[Any] = []
    leftovers: list[Any] = []
    for g in sorted(groups):
        members = sorted(groups[g], key=lambda it: _score(p, it, epoch, taste))
        if g == "trinket:instrument":
            # Musical instruments appear sparingly at trinket vendors (at most 1 per rotation)
            quota = 1
            chosen.extend(members[:quota])
            continue
        quota = max(1, int(round(n * len(members) / total)))
        chosen.extend(members[:quota])
        leftovers.extend(members[quota:])
    if len(chosen) > n:
        chosen.sort(key=lambda it: _score(p, it, epoch, taste))
        chosen = chosen[:n]
    elif len(chosen) < n:
        leftovers.sort(key=lambda it: _score(p, it, epoch, taste))
        chosen.extend(leftovers[: n - len(chosen)])
    return chosen


def home_herb_abundance(p: VendorProfile) -> float:
    """Live herb-pool abundance of the vendor's `home_biome` (1.0 = nominal; neutral with no ecology or no biome)."""
    if not p.home_biome:
        return 1.0
    try:
        from core.ecology import active_ecology

        eco = active_ecology()
        return 1.0 if eco is None else float(eco.abundance("herb", p.home_biome))
    except Exception:
        return 1.0


def _supplied_stock_size(p: VendorProfile) -> int:
    """Shelf size after supply: a vendor whose home herb pool is over-harvested stocks fewer rotating lines.

    Only the rotating portion thins (never below the `always` core + 2), so shelves stay stable at nominal supply.
    """
    if p.stock_size <= 0 or not p.home_biome:
        return p.stock_size
    ab = home_herb_abundance(p)
    if ab >= 0.85:
        return p.stock_size
    floor = min(p.stock_size, len(p.always) + 2)
    return max(floor, int(round(p.stock_size * max(0.5, ab))))


def rare_familiars_in_stock(p: VendorProfile, epoch: int) -> list[Any]:
    """Rare familiar charms `p` happens to carry this stock week (usually none)."""
    if not p.familiar_pool:
        return []
    from assets.items import get_item
    from assets.items.pet_catalog import pet_spec_for_item_id

    out: list[Any] = []
    for iid in p.familiar_pool:
        spec = pet_spec_for_item_id(iid)
        if spec is None or spec.vendor_odds <= 0:
            continue
        # sha256, not crc32: crc32 is linear, so consecutive weeks would not roll independently.
        digest = hashlib.sha256(f"familiar|{p.vendor_id}|{iid}|{epoch}".encode("utf-8")).digest()
        if int.from_bytes(digest[:8], "big") % spec.vendor_odds == 0:
            out.append(get_item(iid))
    return out


def vendor_stock_items(p: VendorProfile, epoch: int | None = None) -> list[Any]:
    """Catalog items on `p`'s shelf for stock `epoch` (default: the live realm week), in catalog order."""
    ep = stock_epoch() if epoch is None else int(epoch)
    pool = _pool(p)
    size = _supplied_stock_size(p)
    rare = rare_familiars_in_stock(p, ep)
    if size <= 0 or len(pool) <= size:
        return pool + rare
    taste = p.taste_map
    always = [it for it in pool if str(it.id) in p.always]
    rest = [it for it in pool if str(it.id) not in p.always]
    slots = max(0, size - len(always))
    rot = min(max(0, p.rotating), slots)
    core_n = slots - rot
    core_pool = [it for it in rest if _group_key(it) != "trinket:instrument"] if rot > 0 else rest
    core = _pick(p, core_pool, core_n, 0, taste) if core_n > 0 else []
    core_ids = {id(it) for it in core}
    remaining = [it for it in rest if id(it) not in core_ids]
    fresh = _pick(p, remaining, rot, ep, taste) if rot > 0 else []
    if rare:  # a lucky familiar takes the place of a rotating line, so the shelf stays the same size
        fresh = fresh[: max(0, len(fresh) - len(rare))]
    picked = {id(it) for it in always} | core_ids | {id(it) for it in fresh}
    return [it for it in pool if id(it) in picked] + rare


def build_vendor_stock(p: VendorProfile, rng: Any = None, epoch: int | None = None) -> list[Any]:
    """`InventoryItem`s for the shop window (ammo sold in its fixed bundle size)."""
    out: list[Any] = []
    for it in vendor_stock_items(p, epoch):
        if getattr(it, "category", "") == "ammo":
            out.append(it.to_inventory_item(quantity=max(1, int(getattr(it, "vendor_bundle_size", 50))), rng=rng))
        else:
            try:
                out.append(it.to_inventory_item(rng=rng) if rng is not None else it.to_inventory_item())
            except TypeError:
                out.append(it.to_inventory_item())
    # One-off extras the vendor won at the Crownwatch auction (no duplicates of what is already on the shelf).
    have = {str(getattr(i, "item_id", "")) for i in out}
    for cid in consigned_ids(p.vendor_id):
        if cid in have:
            continue
        try:
            from assets.items import get_item

            cat = get_item(cid)
            if cat is not None:
                out.append(cat.to_inventory_item(rng=rng) if rng is not None else cat.to_inventory_item())
                have.add(cid)
        except Exception:
            continue
    return out


def vendor_item_ids(p: VendorProfile, epoch: int | None = None) -> set[str]:
    return {str(it.id) for it in vendor_stock_items(p, epoch)}


def vendors_selling(item_id: str, epoch: int | None = None) -> list[str]:
    """Vendor ids whose current shelf holds `item_id` (used by remarks / the wiki)."""
    return [vid for vid, p in VENDOR_PROFILES.items() if item_id in vendor_item_ids(p, epoch)]


# --- pricing ----------------------------------------------------------------------------------------------------
def price_factors(vendor_id: str | None, item: Any) -> tuple[float, float]:
    """(buy_factor, sell_factor) applied on top of the global index while `vendor_id`'s shop is open.

    Buying costs the vendor's `markup` (a little less for items squarely in their taste); selling pays the vendor's
    `buy_bias` for items in their taste and a hair under par for everything else.
    """
    p = VENDOR_PROFILES.get(vendor_id or "")
    if p is None:
        return 1.0, 1.0
    taste = p.taste_map
    tags = item_tags(item)
    liked = any(taste.get(t, 1.0) > 1.0 for t in tags)
    cat_ok = getattr(item, "category", "") in p.categories
    buy = p.markup * (0.97 if liked and cat_ok else 1.0)
    rank = guild_rank(p)
    if rank is not None:                                     # a Moot-leading guild's vendor eases prices; the last squeezes
        buy *= 0.98 if rank == 0 else (1.02 if rank >= 5 else 1.0)
    sell = p.buy_bias if (liked and cat_ok) else (1.0 if cat_ok else 0.96)
    if p.home_biome and _is_home_herb(p, item):
        # Fresh herbs from the vendor's own biome: pays more the scarcer the local pool (herbs are never on the shelf).
        scarcity = min(1.25, max(1.0, 1.0 / max(0.4, home_herb_abundance(p))))
        return max(0.5, buy), max(0.5, 1.04 * scarcity)
    return max(0.5, buy), max(0.5, min(sell, 1.0 / max(0.5, buy) * 1.05))


def _is_home_herb(p: VendorProfile, item: Any) -> bool:
    iid = str(getattr(item, "item_id", getattr(item, "id", "")) or "")
    if not iid.startswith("ing_"):
        return False
    hid = iid[4:-6] if iid.endswith("_shiny") else iid[4:]
    from assets.professions.herbalism import HERB_BY_ID

    spec = HERB_BY_ID.get(hid)
    return spec is not None and spec.biome == p.home_biome


def specialties(p: VendorProfile) -> tuple[str, ...]:
    return tuple(sorted({c for c in p.categories}))


# --- the travelling jester --------------------------------------------------------------------------------------
JESTER_ID = "wandering_jester_quill"


def _cycle_order(cycle: int, n: int) -> list[int]:
    order = sorted(range(n), key=lambda i: zlib.crc32(f"jester|{cycle}|{i}".encode("utf-8")))
    if cycle > 0 and n > 2:
        prev_last = sorted(range(n), key=lambda i: zlib.crc32(f"jester|{cycle - 1}|{i}".encode("utf-8")))[-1]
        if order[0] == prev_last:                      # never the same stop two weeks running
            order[0], order[1] = order[1], order[0]
    return order


def jester_stop_index(week: int, n_stops: int) -> int:
    """Which stop the jester plays this week: every stop once per cycle of `n_stops` weeks in a seeded shuffled
    order, never the same stop two weeks running (also across cycle boundaries)."""
    if n_stops <= 1:
        return 0
    w = max(0, int(week))
    return _cycle_order(w // n_stops, n_stops)[w % n_stops]


def iter_profiles() -> Iterable[VendorProfile]:
    return _PROFILES


def vendor_remark(vendor_id: str, rng: Any, guild_name: str = "", stop_label: str = "") -> str | None:
    """A passing line from a vendor about their own shelf, the week's rotation, a consignment or their guild."""
    p = VENDOR_PROFILES.get(vendor_id)
    if p is None:
        return None
    choices: list[str] = []
    if vendor_id == JESTER_ID and stop_label:
        choices.append(f"This week the road has me in {stop_label}. Next week? Ask the wind. My stock turns over with every stop.")
    try:
        items = vendor_stock_items(p)
        fresh = [it for it in items if str(it.id) in vendor_item_ids(p, stock_epoch()) - vendor_item_ids(p, stock_epoch() - 1)]
        if fresh:
            it = rng.choice(fresh)
            choices.append(f"Fresh in this week: a {it.name}. Only the one, so do not dawdle.")
    except Exception:
        pass
    cons = consigned_ids(vendor_id)
    if cons:
        try:
            from assets.items import get_item

            cat = get_item(cons[-1])
            if cat is not None:
                choices.append(f"I won a {cat.name} at the Crownwatch auction. It is on my shelf, priced fair.")
        except Exception:
            pass
    if p.home_biome:
        place = home_place_label(vendor_id) or p.home_biome
        ab = home_herb_abundance(p)
        if ab < 0.6:
            choices.append(f"The {place} herb patches are picked near bare. My shelves run thin and I pay dearly for fresh cuttings.")
        elif ab > 1.15:
            choices.append(f"The {place} herbs are thick this season. My cauldron is full, so my brews come quicker and cheaper.")
    if "potion_aging" in p.services:
        choices.append("Hand me a Draught and a few herbs and I will steep it into a Tincture. Fen-dew gets you an Elixir.")
    rank = guild_rank(p)
    if guild_name and rank == 0:
        choices.append(f"{guild_name.capitalize()} leads the Moot, and trade has never been better. I have trimmed my prices a touch.")
    elif guild_name and rank is not None and rank >= 5:
        choices.append(f"{guild_name.capitalize()} is trailing the Moot, and my margins feel it. Forgive the prices.")
    if p.blurb:
        choices.append(f"I deal in {p.blurb}. Nothing else, and I do it properly.")
    return rng.choice(choices) if choices else None


def _pool_ids_reagents() -> tuple[str, ...]:
    from assets.professions.alchemy import VENDOR_REAGENT_IDS

    return VENDOR_REAGENT_IDS
