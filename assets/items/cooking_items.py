"""Cooking inventory items: gathered fish/herb ingredients and cooked dishes (normal + masterwork).

These live in `COOKING_ITEM_CATALOG` (looked up lazily by `assets.items.catalog.get_item`) so the
generated entries never inflate vendor/loot pools or the pinned `ITEM_CATALOG` counts.
"""
from __future__ import annotations

from assets.items.base import ConsumableItem, Item, ItemRarity


class IngredientItem(Item):
    """Item > Ingredient > Fish | Herb — stackable cooking material gathered by Fishing/Herbalism."""

    category = "ingredient"

    def __init__(self, species_id: str, name: str, kind: str, rarity: str, description: str, shiny: bool = False) -> None:
        self._species_id = species_id
        self._shiny = bool(shiny)
        self._name = f"Shiny {name}" if shiny else name
        self.subtype = kind  # "fish" | "herb"
        self._rarity_id = rarity
        self._description = description

    @property
    def id(self) -> str:
        return f"ing_{self._species_id}{'_shiny' if self._shiny else ''}"

    @property
    def name(self) -> str:
        return self._name

    @property
    def stackable(self) -> bool:
        return True

    @property
    def value_copper(self) -> int:
        base = {"common": 6, "uncommon": 14, "rare": 32, "mythic": 80}.get(self._rarity_id, 6)
        return base * 4 if self._shiny else base

    @property
    def icon_key(self) -> str:
        return f"ingredient_{self.subtype}:{self._species_id}{'_shiny' if self._shiny else ''}"  # per-species 2D icon (colors from the catalog)

    @property
    def description(self) -> str:
        return self._description

    @property
    def stats(self) -> dict[str, str]:
        out = {
            "Type": "Fish" if self.subtype == "fish" else "Herb",
            "Quality": ("Shiny " if self._shiny else "") + self._rarity_id.title(),
            "Use": "Cook at a campfire",
            "Max Stack": "99",
        }
        return out

    def to_inventory_item(self, quantity: int = 1, rng=None):
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        if self._shiny:
            inv_item.rarity = ItemRarity.MAGIC.id  # tint shiny catches like Masterwork dishes
        return inv_item


# Regional Well-Fed buff definitions: biome -> (label, stat_deltas, resist_mods, regen_hp, dmg_bonus, shiny_bonus, charge_refresh_pct)
_BIOME_DISH_BUFFS: dict[str, tuple[str, dict[str, int], dict[str, float], int, int, float, float]] = {
    "valley": ("Hearty Stamina", {"vitality": 2}, {}, 2, 0, 0.0, 0.0),
    "prairie": ("Hearty Stamina", {"vitality": 2}, {}, 2, 0, 0.0, 0.0),
    "mesa": ("Canyon Grit", {"strength": 2}, {"fire": 0.15}, 0, 2, 0.0, 0.0),
    "badlands": ("Canyon Grit", {"strength": 2}, {"fire": 0.15}, 0, 2, 0.0, 0.0),
    "caldera": ("Canyon Grit", {"strength": 2}, {"fire": 0.20}, 0, 2, 0.0, 0.0),
    "alpine": ("Mountain Vigor", {"vitality": 2}, {"water": 0.15}, 0, 2, 0.0, 0.0),
    "taiga": ("Mountain Vigor", {"vitality": 2}, {"water": 0.15}, 0, 2, 0.0, 0.0),
    "dwarven": ("Mountain Vigor", {"vitality": 2}, {"water": 0.15}, 0, 3, 0.0, 0.0),
    "coast": ("Tide-Lucky", {"dexterity": 2}, {"water": 0.15}, 0, 0, 0.08, 0.0),
    "fen": ("Marsh Focus", {"magic": 2}, {"nature": 0.15, "shadow": 0.15}, 0, 0, 0.0, 0.07),
    "hollow": ("Marsh Focus", {"magic": 2}, {"nature": 0.15, "shadow": 0.15}, 0, 0, 0.0, 0.08),
    "dark_forest": ("Marsh Focus", {"magic": 2}, {"shadow": 0.20}, 0, 0, 0.0, 0.08),
}
_DEFAULT_DISH_BUFF = ("Well-Fed", {"vitality": 2}, {}, 2, 0, 0.0, 0.0)


class DishItem(ConsumableItem):
    """Item > Consumable > Dish — cooked meal that restores HP and grants a regional Well-Fed buff."""

    subtype = "dish"

    def __init__(
        self,
        dish_id: str,
        name: str,
        heal: int,
        masterwork: bool,
        value: int,
        description: str,
        biome: str = "valley",
        dish_rarity: str = "common",
    ) -> None:
        self._dish_id = dish_id
        self._name = name
        self._heal = int(heal)
        self._masterwork = bool(masterwork)
        self._value = int(value)
        self._description = description
        self._biome = str(biome or "valley").lower()
        self._dish_rarity = str(dish_rarity or "common").lower()

    @property
    def id(self) -> str:
        return f"{self._dish_id}_mw" if self._masterwork else self._dish_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def rarity(self) -> ItemRarity:
        # Always COMMON so `to_inventory_item` never rolls tattooed affixes; masterwork is tinted afterwards.
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return self._value

    @property
    def heal_hp(self) -> int:
        return self._heal

    @property
    def icon_key(self) -> str:
        return "dish_masterwork" if self._masterwork else "dish"

    @property
    def description(self) -> str:
        return self._description

    @property
    def stats(self) -> dict[str, str]:
        label, _sd, _rm, _rg, _db, _sb, _cr = _BIOME_DISH_BUFFS.get(self._biome, _DEFAULT_DISH_BUFF)
        dur = 360 if self._masterwork else 240
        out = {
            "Effect": f"Restores {self._heal} HP",
            "Well-Fed": f"{label} ({dur}s)",
            "Use": "Double-click to eat (or feed merc)",
            "Max Stack": "99",
        }
        if self._masterwork:
            out["Quality"] = "Masterwork"
        return out

    def build_effect(self):
        """Construct the regional Well-Fed `ActiveSpellEffect` granted on eating this dish."""
        from core.player_effects import ActiveSpellEffect

        label, sd, rm, rg, db, sb, cr = _BIOME_DISH_BUFFS.get(self._biome, _DEFAULT_DISH_BUFF)
        rarity_mult = {"common": 1.0, "uncommon": 1.15, "rare": 1.35, "mythic": 1.6}.get(self._dish_rarity, 1.0)
        mw_mult = 1.5 if self._masterwork else 1.0
        scale = rarity_mult * mw_mult
        dur = 360.0 if self._masterwork else 240.0
        stat_deltas = {k: max(1, int(round(v * scale))) for k, v in sd.items()} or None
        resist_mods = {k: min(0.35, round(v * scale, 2)) for k, v in rm.items()} or None
        return ActiveSpellEffect(
            spell_id="well_fed",
            name=f"Well-Fed: {label}",
            effect_type="buff",
            remaining_s=dur,
            duration_s=dur,
            dispellable=True,
            is_debuff=False,
            damage_bonus=int(round(db * scale)) if db else 0,
            regen_tick_hp=max(1, int(round(rg * scale))) if rg else 0,
            regen_tick_interval=6.0,
            color_rgb=(242, 188, 92),
            core_rgb=(255, 240, 198),
            icon_style="green_cross",
            is_potion=True,
            stack_group="well_fed",
            stat_deltas=stat_deltas,
            resist_mods=resist_mods,
            shiny_bonus=round(sb * scale, 3) if sb else 0.0,
            charge_refresh_pct=round(cr * scale, 3) if cr else 0.0,
        )

    def to_inventory_item(self, quantity: int = 1, rng=None):
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        if self._masterwork:
            inv_item.rarity = ItemRarity.MAGIC.id
        return inv_item


def _build_catalog() -> dict[str, Item]:
    from assets.professions.cooking import DISH_CATALOG
    from assets.professions.fishing import FISH_CATALOG, POND_CATALOG
    from assets.professions.herbalism import HERB_CATALOG

    cat: dict[str, Item] = {}
    for f in FISH_CATALOG:
        it = IngredientItem(f.id, f.name, "fish", f.rarity, f"Freshly caught {f.name}. Combine with herbs at a campfire to cook a stew.")
        cat[it.id] = it
        sh = IngredientItem(f.id, f.name, "fish", f.rarity, f"A rare, gleaming {f.name}. Combine with herbs at a campfire to cook a stew.", shiny=True)
        cat[sh.id] = sh
    for f in POND_CATALOG:  # hybrids: no stew takes them yet
        it = IngredientItem(f.id, f.name, "fish", f.rarity, f"{f.name}, bred in the Pinecrest Inn pond.")
        cat[it.id] = it
        sh = IngredientItem(f.id, f.name, "fish", f.rarity, f"A rare, gleaming {f.name}, bred in the Pinecrest Inn pond.", shiny=True)
        cat[sh.id] = sh
    for h in HERB_CATALOG:
        it = IngredientItem(h.id, h.name, "herb", h.rarity, f"Fragrant {h.name} ({h.species}). Combine with fish at a campfire to cook a stew.")
        cat[it.id] = it
        sh = IngredientItem(h.id, h.name, "herb", h.rarity, f"A rare, luminous {h.name} ({h.species}). Combine with fish at a campfire to cook a stew.", shiny=True)
        cat[sh.id] = sh
    for d in DISH_CATALOG:
        cat[d.id] = DishItem(
            d.id,
            d.name,
            d.heal_hp,
            False,
            d.heal_hp * 4,
            f"{d.lore} Double-click to eat (+{d.heal_hp} HP & Well-Fed) or drag to a mercenary to feed.",
            biome=d.biome,
            dish_rarity=d.rarity,
        )
        cat[d.masterwork_item_id] = DishItem(
            d.id,
            d.masterwork_name,
            d.masterwork_hp,
            True,
            d.masterwork_hp * 5,
            f"A flawlessly cooked version of {d.name}. Double-click to eat (+{d.masterwork_hp} HP & Masterwork Well-Fed) or drag to a mercenary.",
            biome=d.biome,
            dish_rarity=d.rarity,
        )
    return cat


_CACHE: dict[str, Item] | None = None


def cooking_item_catalog() -> dict[str, Item]:
    global _CACHE
    if _CACHE is None:
        _CACHE = _build_catalog()
    return _CACHE


def add_ingredient_to_inventory(inventory, species_id: str, quantity: int = 1, shiny: bool = False) -> bool:
    """Add `quantity` of a gathered fish/herb to `inventory`; returns False if the pack had no room."""
    from assets.professions.cooking import ingredient_item_id

    item = cooking_item_catalog().get(ingredient_item_id(species_id, shiny))
    if item is None:
        return False
    return inventory.add_item(item.to_inventory_item(quantity=quantity)) is not None
