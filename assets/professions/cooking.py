"""Engine-agnostic Cooking Profession for mesa-adventure.

Cooking is a *secondary* profession: instead of gathering from the world it combines fish
(Fishing) and herbs (Herbalism) already in the player's pack into **dishes** at a campfire.

* 50 seafood-stew recipes (fish + herbs only; no shellfish) live in `DISH_CATALOG`.
* A recipe is a set of 2-5 distinct ingredient species with small stack counts. Placing an exact
  multiple of a recipe cooks several portions at once.
* Every portion rolls for success (skill-scaled) and, on success, for a **Masterwork** dish whose
  chance scales with Cooking level above the recipe's minimum level (not a flat random chance).
* First pass effect: dishes restore a fixed amount of HP (masterwork ~1.6x). Buffs come later.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from assets.professions.core import RARITY_ORDER, RARITY_XP, PlayerProfile
from assets.professions.fishing import FISH_BY_ID
from assets.professions.herbalism import HERB_BY_ID

MAX_COOK_SLOTS: int = 5
INGREDIENT_ITEM_PREFIX: str = "ing_"
DISH_ITEM_PREFIX: str = "dish_"
MASTERWORK_SUFFIX: str = "_mw"
SHINY_SUFFIX: str = "_shiny"

# Heal base by the highest-rarity ingredient used; +5 per distinct ingredient beyond two; +5 per portion-unit beyond 3.
_HEAL_BASE: dict[str, int] = {"common": 20, "uncommon": 30, "rare": 40, "mythic": 50}
_MIN_LEVEL: dict[str, int] = {"common": 1, "uncommon": 3, "rare": 5, "mythic": 8}
MASTERWORK_HEAL_MULT: float = 1.6


def ingredient_item_id(species_id: str, shiny: bool = False) -> str:
    return f"{INGREDIENT_ITEM_PREFIX}{species_id}{SHINY_SUFFIX if shiny else ''}"


def species_id_from_item_id(item_id: str) -> str | None:
    """Return the fish/herb species id behind an ingredient item id, or None if it is not an ingredient."""
    if not item_id.startswith(INGREDIENT_ITEM_PREFIX):
        return None
    sid = item_id[len(INGREDIENT_ITEM_PREFIX):]
    if sid.endswith(SHINY_SUFFIX):  # shiny variants cook exactly like their base species
        sid = sid[: -len(SHINY_SUFFIX)]
    return sid if (sid in FISH_BY_ID or sid in HERB_BY_ID) else None


def is_fish_species(species_id: str) -> bool:
    return species_id in FISH_BY_ID


def ingredient_name(species_id: str) -> str:
    if species_id in FISH_BY_ID:
        return FISH_BY_ID[species_id].name
    return HERB_BY_ID[species_id].name


def ingredient_rarity(species_id: str) -> str:
    if species_id in FISH_BY_ID:
        return FISH_BY_ID[species_id].rarity
    return HERB_BY_ID[species_id].rarity


@dataclass(frozen=True)
class DishSpec:
    id: str                                   # catch-book species id (`dish_<slug>`), globally unique
    name: str
    rarity: str                               # highest ingredient rarity
    ingredients: tuple[tuple[str, int], ...]  # (fish/herb species id, count) — 2..5 distinct species
    heal_hp: int
    masterwork_hp: int
    min_level: int                            # Cooking level where masterwork becomes possible
    biome: str                                # home biome of the dish's principal fish (Catch Book zone tag)
    bowl_rgb: tuple[int, int, int]
    broth_rgb: tuple[int, int, int]
    garnish_rgb: tuple[int, int, int]
    lore: str

    @property
    def item_id(self) -> str:
        return self.id

    @property
    def masterwork_item_id(self) -> str:
        return f"{self.id}{MASTERWORK_SUFFIX}"

    @property
    def masterwork_name(self) -> str:
        return f"Masterwork {self.name}"

    @property
    def recipe_key(self) -> tuple[tuple[str, int], ...]:
        return tuple(sorted(self.ingredients))

    @property
    def fish_ids(self) -> tuple[str, ...]:
        return tuple(sid for sid, _ in self.ingredients if sid in FISH_BY_ID)


def _round5(v: float) -> int:
    return int(round(v / 5.0)) * 5


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(round(a[i] * (1.0 - t) + b[i] * t)))) for i in range(3))  # type: ignore[return-value]


# (slug, display name, ((species_id, count), ...))
_RECIPES: tuple[tuple[str, str, tuple[tuple[str, int], ...]], ...] = (
    ("porchetta", "Porchetta", (("moonlight_carp", 1), ("desert_rosemary", 2))),
    ("sunfish_chowder", "Sunfish Chowder", (("mesa_sunfish", 2), ("wild_clover", 1))),
    ("copperpot_catfish_stew", "Copperpot Catfish Stew", (("copper_catfish", 1), ("desert_rosemary", 1), ("scurvy_cress", 1))),
    ("sunburst_gar_bisque", "Sunburst Gar Bisque", (("sunburst_gar", 1), ("orange_milkweed", 2))),
    ("mirage_koi_broth", "Mirage Koi Broth", (("mirage_koi", 1), ("canyon_poppy", 1), ("common_lavender", 1))),
    ("trailside_trout_stew", "Trailside Trout Stew", (("brook_trout", 2), ("wild_clover", 2))),
    ("emerald_bass_cioppino", "Emerald Bass Cioppino", (("emerald_bass", 1), ("wild_blackberry", 1), ("western_sword_fern", 1))),
    ("salmon_sage_pottage", "Salmon Sage Pottage", (("silver_salmon", 1), ("crownwatch_sage", 2))),
    ("glacial_char_chowder", "Glacial Char Chowder", (("glacial_char", 2), ("alpine_bearberry", 1))),
    ("frostpike_hotpot", "Frostpike Hotpot", (("frost_pike", 1), ("boreal_juniper", 1), ("rock_fern", 1))),
    ("crystal_loach_congee", "Crystal Loach Congee", (("crystal_loach", 2), ("extinguisher_moss", 1))),
    ("aurora_sturgeon_royale", "Aurora Sturgeon Royale", (("aurora_sturgeon", 1), ("blue_of_the_heavens", 1), ("common_lavender", 1), ("wild_blueberry", 1))),
    ("peacock_bass_gumbo", "Peacock Bass Gumbo", (("peacock_bass", 2), ("black_eyed_susan", 1), ("prairie_sunflower", 1))),
    ("paddlefish_pepperpot", "Paddlefish Pepperpot", (("channel_paddlefish", 1), ("western_thistle", 2))),
    ("bowfin_bayou_stew", "Bowfin Bayou Stew", (("swamp_bowfin", 2), ("swamp_milkweed", 1), ("water_fern", 1))),
    ("piranha_fireside_pot", "Piranha Fireside Pot", (("red_bellied_piranha", 1), ("orange_milkweed", 1), ("scurvy_cress", 1))),
    ("lantern_eel_soup", "Lantern Eel Soup", (("electric_knifefish", 1), ("water_fern", 2))),
    ("arapaima_feast_stew", "Arapaima Feast Stew", (("arapaima_giant", 1), ("swamp_milkweed", 2), ("water_fern", 1))),
    ("clownfish_reef_pot", "Clownfish Reef Pot", (("coral_clownfish", 2), ("scurvy_cress", 1))),
    ("lionfish_ember_stew", "Lionfish Ember Stew", (("crimson_lionfish", 1), ("canyon_poppy", 1), ("desert_rosemary", 1))),
    ("marlin_harbor_chowder", "Marlin Harbor Chowder", (("blue_marlin", 1), ("scurvy_cress", 2), ("wild_clover", 1))),
    ("coelacanth_deepwater_stew", "Coelacanth Deepwater Stew", (("coelacanth_ancient", 1), ("fern_leaf_corydalis", 1), ("scurvy_cress", 1))),
    ("grayling_juniper_pot", "Grayling Juniper Pot", (("boreal_grayling", 2), ("boreal_juniper", 1))),
    ("axolotl_sporepot", "Axolotl Sporepot", (("sporefin_axolotl", 1), ("fern_leaf_corydalis", 1), ("rock_fern", 1))),
    ("sunfish_sunflower_stew", "Sunfish Sunflower Stew", (("mesa_sunfish", 1), ("prairie_sunflower", 1))),
    ("catfish_cobbler_gumbo", "Catfish Cobbler Gumbo", (("copper_catfish", 2), ("black_eyed_susan", 1), ("wild_clover", 1))),
    ("gar_and_poppy_pot", "Gar and Poppy Pot", (("sunburst_gar", 1), ("canyon_poppy", 2))),
    ("koi_blossom_soup", "Koi Blossom Soup", (("mirage_koi", 1), ("orange_milkweed", 1), ("prairie_sunflower", 1))),
    ("brookside_bouillabaisse", "Brookside Bouillabaisse", (("brook_trout", 1), ("emerald_bass", 1), ("crownwatch_sage", 1))),
    ("bass_blackberry_braise", "Bass Blackberry Braise", (("emerald_bass", 2), ("wild_blackberry", 2))),
    ("silver_lavender_stew", "Silver Lavender Stew", (("silver_salmon", 1), ("common_lavender", 1))),
    ("carp_feverfew_broth", "Carp Feverfew Broth", (("moonlight_carp", 1), ("woodland_feverfew", 1), ("wild_clover", 1))),
    ("char_bearberry_stew", "Char Bearberry Stew", (("glacial_char", 1), ("alpine_bearberry", 2), ("rock_fern", 1))),
    ("pike_heavens_stew", "Pike-of-the-Heavens Stew", (("frost_pike", 2), ("blue_of_the_heavens", 1))),
    ("loach_mossy_chowder", "Loach Mossy Chowder", (("crystal_loach", 1), ("extinguisher_moss", 1), ("wild_blueberry", 1))),
    ("sturgeon_frostberry_bisque", "Sturgeon Frostberry Bisque", (("aurora_sturgeon", 1), ("wild_blueberry", 2), ("boreal_juniper", 1))),
    ("peacock_fern_pot", "Peacock Fern Pot", (("peacock_bass", 1), ("western_sword_fern", 2))),
    ("paddlefish_prairie_chowder", "Paddlefish Prairie Chowder", (("channel_paddlefish", 2), ("wild_clover", 1), ("prairie_sunflower", 1))),
    ("bowfin_thistle_stew", "Bowfin Thistle Stew", (("swamp_bowfin", 1), ("western_thistle", 1), ("swamp_milkweed", 1))),
    ("piranha_peppercress_soup", "Piranha Peppercress Soup", (("red_bellied_piranha", 2), ("scurvy_cress", 2))),
    ("knifefish_fern_broth", "Knifefish Fern Broth", (("electric_knifefish", 1), ("western_sword_fern", 1), ("water_fern", 1))),
    ("arapaima_royal_stew", "Arapaima Royal Stew", (("arapaima_giant", 1), ("desert_rosemary", 1), ("crownwatch_sage", 1), ("water_fern", 1))),
    ("clownfish_bearberry_stew", "Clownfish Bearberry Stew", (("coral_clownfish", 1), ("scurvy_cress", 1), ("alpine_bearberry", 1))),
    ("lionfish_marlin_stew", "Lionfish and Marlin Stew", (("crimson_lionfish", 1), ("blue_marlin", 1), ("scurvy_cress", 1), ("desert_rosemary", 1))),
    ("coelacanth_elder_pot", "Coelacanth Elder Pot", (("coelacanth_ancient", 1), ("crownwatch_sage", 1), ("extinguisher_moss", 1))),
    ("grayling_heath_stew", "Grayling Heath Stew", (("boreal_grayling", 1), ("wild_blueberry", 1), ("alpine_bearberry", 1))),
    ("axolotl_hollow_stew", "Axolotl Hollow Stew", (("sporefin_axolotl", 2), ("extinguisher_moss", 1))),
    ("fishermans_trinity_stew", "Fisherman's Trinity Stew", (("brook_trout", 1), ("mesa_sunfish", 1), ("swamp_bowfin", 1), ("crownwatch_sage", 1), ("wild_clover", 1))),
    ("grand_mariners_stew", "Grand Mariner's Stew", (("silver_salmon", 1), ("blue_marlin", 1), ("frost_pike", 1), ("scurvy_cress", 1), ("crownwatch_sage", 1))),
    ("mythic_banquet_pot", "Mythic Banquet Pot", (("moonlight_carp", 1), ("aurora_sturgeon", 1), ("mirage_koi", 1), ("common_lavender", 1), ("desert_rosemary", 1))),
    ("amber_gar_fern_stew", "Amber Gar & Fern Stew", (("amber_alligator_gar", 1), ("giant_silver_fern", 2))),
    ("arowana_ginger_pot", "Arowana Ginger Pot", (("primeval_arowana", 1), ("bloodleaf_ginger", 2), ("amber_orchid", 1))),
    ("jungle_pitcher_bisque", "Jungle Pitcher Bisque", (("amber_alligator_gar", 1), ("primeval_arowana", 1), ("crimson_pitcher", 1))),
    ("primeval_dunkle_feast", "Primeval Dunkle Feast", (("fossil_dunkle", 1), ("moonvine_blossom", 1), ("amber_orchid", 1), ("bloodleaf_ginger", 1))),
    ("low_water_flounder", "Low-Water Flounder", (("mudbank_flounder", 1), ("bloodleaf_ginger", 1))),
    ("drowned_king_chowder", "Drowned King Chowder", (("drowned_king_eel", 1), ("ripcurrent_barracuda", 1), ("giant_silver_fern", 1))),
)


def _build_dish(slug: str, name: str, ingredients: tuple[tuple[str, int], ...]) -> DishSpec:
    fish_ids = [sid for sid, _ in ingredients if sid in FISH_BY_ID]
    herb_ids = [sid for sid, _ in ingredients if sid in HERB_BY_ID]
    if not fish_ids or not herb_ids:
        raise ValueError(f"Dish {slug!r} needs at least one fish and one herb")
    if not 2 <= len(ingredients) <= MAX_COOK_SLOTS:
        raise ValueError(f"Dish {slug!r} must use 2..{MAX_COOK_SLOTS} distinct ingredients")
    top = max((ingredient_rarity(sid) for sid, _ in ingredients), key=RARITY_ORDER.index)
    total = sum(q for _, q in ingredients)
    heal = _round5(_HEAL_BASE[top] + 5 * (len(ingredients) - 2) + 5 * max(0, total - 3))
    main_fish = FISH_BY_ID[fish_ids[0]]
    main_herb = HERB_BY_ID[herb_ids[0]]
    broth = _mix(main_fish.belly_rgb, main_herb.accent_rgb, 0.35)
    broth = _mix(broth, (150, 92, 48), 0.40)
    bowl = _mix(main_fish.body_rgb, (120, 84, 54), 0.62)
    names = [ingredient_name(s) for s in fish_ids] + [ingredient_name(s) for s in herb_ids]
    lore = (
        f"A hearty campfire pot of {' and '.join(ingredient_name(s) for s in fish_ids)}, "
        f"simmered slowly with {' and '.join(ingredient_name(s) for s in herb_ids)}."
    )
    del names
    return DishSpec(
        id=f"{DISH_ITEM_PREFIX}{slug}",
        name=name,
        rarity=top,
        ingredients=ingredients,
        heal_hp=heal,
        masterwork_hp=_round5(heal * MASTERWORK_HEAL_MULT),
        min_level=_MIN_LEVEL[top],
        biome=main_fish.biome,
        bowl_rgb=bowl,
        broth_rgb=broth,
        garnish_rgb=main_herb.stem_rgb,
        lore=lore,
    )


DISH_CATALOG: tuple[DishSpec, ...] = tuple(_build_dish(*r) for r in _RECIPES)
DISH_BY_ID: dict[str, DishSpec] = {d.id: d for d in DISH_CATALOG}
_DISH_BY_RECIPE: dict[tuple[tuple[str, int], ...], DishSpec] = {d.recipe_key: d for d in DISH_CATALOG}


def match_recipe(contents: dict[str, int]) -> tuple[DishSpec, int] | None:
    """Match placed ingredients (`species_id -> total count`) to a dish; returns `(dish, portions)` or None.

    Counts must be an exact whole multiple `k` of the recipe (k portions are cooked at once).
    """
    contents = {k: int(v) for k, v in contents.items() if int(v) > 0}
    if not 2 <= len(contents) <= MAX_COOK_SLOTS:
        return None
    for dish in DISH_CATALOG:
        if {sid for sid, _ in dish.ingredients} != set(contents):
            continue
        k = None
        for sid, need in dish.ingredients:
            have = contents[sid]
            if have % need != 0:
                k = None
                break
            ratio = have // need
            if k is None:
                k = ratio
            elif k != ratio:
                k = None
                break
        if k:
            return dish, k
    return None


def cook_success_chance(level: int, dish: DishSpec) -> float:
    """Chance a recipe portion turns out edible; drops when under-leveled for the dish."""
    return max(0.45, min(0.97, 0.70 + 0.04 * (int(level) - dish.min_level)))


def masterwork_chance(level: int, dish: DishSpec) -> float:
    """Skill-scaled (not flat) masterwork chance: 0 below the dish's min level, then +8% per level."""
    if int(level) < dish.min_level:
        return 0.0
    return min(0.80, 0.08 * (int(level) - dish.min_level + 1))


@dataclass
class CookResult:
    dish: DishSpec | None        # None => unrecognised combination (everything ruined)
    portions: int                # portions attempted
    normal: int = 0
    masterwork: int = 0
    failed: int = 0
    xp_gained: int = 0
    leveled_up: bool = False
    new_level: int = 1
    is_new_recipe: bool = False

    @property
    def succeeded(self) -> int:
        return self.normal + self.masterwork


def cook(
    profile: PlayerProfile,
    contents: dict[str, int],
    rng: random.Random | None = None,
) -> CookResult:
    """Resolve a cooking attempt. Caller consumes the placed ingredients and grants the produced dishes."""
    r = rng or random
    prof = profile.get_profession("cooking")
    matched = match_recipe(contents)
    if matched is None:
        xp = 3
        leveled = prof.add_xp(xp)
        return CookResult(dish=None, portions=1, failed=1, xp_gained=xp, leveled_up=leveled, new_level=prof.level)

    dish, portions = matched
    level_at_start = prof.level
    s_chance = cook_success_chance(level_at_start, dish)
    m_chance = masterwork_chance(level_at_start, dish)
    res = CookResult(dish=dish, portions=portions)
    base_xp = RARITY_XP.get(dish.rarity, 12)
    rec = profile.get_record(dish.id)
    xp = 0
    for _ in range(portions):
        if r.random() >= s_chance:
            res.failed += 1
            xp += 4
            continue
        is_mw = r.random() < m_chance
        _new, _pb = rec.record_catch(dish.masterwork_hp if is_mw else dish.heal_hp, is_mw, dish.biome)
        if _new:
            res.is_new_recipe = True
            xp += 10
        if is_mw:
            res.masterwork += 1
            xp += base_xp + base_xp // 2
        else:
            res.normal += 1
            xp += base_xp
    res.xp_gained = xp
    res.leveled_up = prof.add_xp(xp)
    res.new_level = prof.level
    return res
