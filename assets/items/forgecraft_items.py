"""Lazy Forgecraft inventory items: stashed minerals (`min_*`) and forged consumables (`forge_*`).

Resolved lazily by `assets.items.catalog.get_item()` (like `cooking_items.py` and `alchemy_items.py`)
so generated entries never inflate vendor/loot pools or pinned `ITEM_CATALOG` counts.
"""
from __future__ import annotations

from assets.items.base import ConsumableItem, Item, ItemRarity
from assets.professions.forgecraft import FORGE_RECIPES, ForgeRecipe
from assets.professions.mining import DEPOSIT_TYPES, MINERAL_BY_ID, MINERAL_CATALOG


class MineralItem(Item):
    """Item > Ingredient > Mineral — stackable ore or gemstone gathered by Mining."""

    category = "ingredient"
    subtype = "mineral"

    def __init__(self, mineral_id: str, name: str, deposit_type: str, rarity: str, description: str, shiny: bool = False) -> None:
        self._mineral_id = mineral_id
        self._deposit_type = deposit_type
        self._shiny = bool(shiny)
        self._name = f"Shiny {name}" if shiny else name
        self._rarity_id = rarity
        self._description = description

    @property
    def id(self) -> str:
        return f"min_{self._mineral_id}{'_shiny' if self._shiny else ''}"

    @property
    def name(self) -> str:
        return self._name

    @property
    def stackable(self) -> bool:
        return True

    @property
    def value_copper(self) -> int:
        base = {"common": 8, "uncommon": 18, "rare": 40, "mythic": 96}.get(self._rarity_id, 8)
        return base * 4 if self._shiny else base

    @property
    def icon_key(self) -> str:
        return f"ingredient_mineral:{self._mineral_id}{'_shiny' if self._shiny else ''}"

    @property
    def description(self) -> str:
        return self._description

    @property
    def stats(self) -> dict[str, str]:
        dep_label = DEPOSIT_TYPES[self._deposit_type].label if self._deposit_type in DEPOSIT_TYPES else self._deposit_type.title()
        return {
            "Type": "Mineral",
            "Deposit": dep_label,
            "Quality": ("Shiny " if self._shiny else "") + self._rarity_id.title(),
            "Use": "Forge at a campfire",
            "Max Stack": "99",
        }

    def to_inventory_item(self, quantity: int = 1, rng=None):
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        if self._shiny:
            inv_item.rarity = ItemRarity.MAGIC.id
        return inv_item


class ForgeConsumableItem(ConsumableItem):
    """Item > Consumable > Forgecraft — whetstones, armor plating kits, and focusing crystals."""

    subtype = "forgecraft"
    potion_cooldown = ("forge", 8.0)

    def __init__(self, recipe: ForgeRecipe, masterwork: bool = False) -> None:
        self.spec = recipe
        self._masterwork = bool(masterwork)

    @property
    def id(self) -> str:
        return f"{self.spec.id}_mw" if self._masterwork else self.spec.id

    @property
    def name(self) -> str:
        return f"Masterwork {self.spec.name}" if self._masterwork else self.spec.name

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON

    @property
    def value_copper(self) -> int:
        return int(round(self.spec.value_copper * (1.5 if self._masterwork else 1.0)))

    @property
    def icon_key(self) -> str:
        suffix = "_mw" if self._masterwork else ""
        return f"forge_{self.spec.kind}{suffix}"

    @property
    def description(self) -> str:
        return self.spec.description

    @property
    def staff_recharge(self) -> int:
        return self.spec.mw_staff_recharge if self._masterwork else self.spec.staff_recharge

    @property
    def consume_verb(self) -> str:
        if self.spec.kind == "crystal":
            return "Attuned"
        return "Applied"

    @property
    def stats(self) -> dict[str, str]:
        r = self.spec
        mw = self._masterwork
        dur = int(round(r.duration_s * (1.5 if mw else 1.0)))
        parts: list[str] = []
        dmg = r.mw_damage_bonus if mw else r.damage_bonus
        if dmg > 0:
            parts.append(f"+{dmg} Weapon Damage")
        if self.staff_recharge > 0:
            parts.append(f"+{self.staff_recharge} Staff Charges")
        for k, v in (r.mw_stat_deltas if mw else r.stat_deltas):
            parts.append(f"+{v} {k.title()}")
        for el, frac in (r.mw_resist_mods if mw else r.resist_mods):
            parts.append(f"+{int(round(frac * 100))}% {el.title()} Resist")
        refresh = r.mw_charge_refresh_pct if mw else r.charge_refresh_pct
        if refresh > 0:
            parts.append(f"+{int(round(refresh))}% Charge Refresh")
        focus = r.mw_spell_focus_pct if mw else r.spell_focus_pct
        if focus > 0:
            parts.append(f"+{int(round(focus))} Spell Focus")
        cd = r.mw_spell_cd_mult if mw else r.spell_cd_mult
        if cd < 1.0:
            parts.append(f"-{int(round((1.0 - cd) * 100))}% Spell Cooldown")
        out = {
            "Effect": ", ".join(parts) if parts else "Forgecraft treatment",
            "Duration": f"{dur}s" if dur > 0 else "Instant",
            "Use": "Double-click to apply",
            "Max Stack": "99",
        }
        if mw:
            out["Quality"] = "Masterwork"
        return out

    def build_effect(self):
        """Construct an `ActiveSpellEffect` applied via `PlayerEffectManager.apply_potion`."""
        r = self.spec
        mw = self._masterwork
        if r.duration_s <= 0.0:
            return None
        from core.player_effects import ActiveSpellEffect

        dur = float(r.duration_s * (1.5 if mw else 1.0))
        dmg = r.mw_damage_bonus if mw else r.damage_bonus
        stat_deltas = dict(r.mw_stat_deltas if mw else r.stat_deltas) or None
        resist_mods = dict(r.mw_resist_mods if mw else r.resist_mods) or None
        refresh = r.mw_charge_refresh_pct if mw else r.charge_refresh_pct
        focus = r.mw_spell_focus_pct if mw else r.spell_focus_pct
        cd = r.mw_spell_cd_mult if mw else r.spell_cd_mult
        icon_style = "blue_cross" if r.kind == "crystal" else ("green_cross" if r.kind == "plating" else "red_orb")
        return ActiveSpellEffect(
            spell_id=f"forge_{r.kind}",
            name=self.name,
            effect_type="buff",
            remaining_s=dur,
            duration_s=dur,
            dispellable=True,
            is_debuff=False,
            damage_bonus=int(dmg),
            color_rgb=r.color_rgb,
            core_rgb=(255, 246, 224),
            icon_style=icon_style,
            is_potion=True,
            stack_group=f"forge_{r.kind}",
            stat_deltas=stat_deltas,
            resist_mods=resist_mods,
            spell_cd_mult=float(cd),
            charge_refresh_pct=float(refresh) / 100.0,
            spell_focus_pct=float(focus) / 100.0,
        )

    def to_inventory_item(self, quantity: int = 1, rng=None):
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        if self._masterwork:
            inv_item.rarity = ItemRarity.MAGIC.id
        return inv_item


_FORGECRAFT_CACHE: dict[str, Item] | None = None


def forgecraft_item_catalog() -> dict[str, Item]:
    """Lazily build all mineral (`min_*`) and forgecraft consumable (`forge_*`) items."""
    global _FORGECRAFT_CACHE
    if _FORGECRAFT_CACHE is not None:
        return _FORGECRAFT_CACHE
    out: dict[str, Item] = {}
    for m in MINERAL_CATALOG:
        for shiny in (False, True):
            it = MineralItem(m.id, m.name, m.deposit_type, m.rarity, m.lore, shiny=shiny)
            out[it.id] = it
    for rec in FORGE_RECIPES:
        if rec.kind == "ammo":
            continue
        for mw in (False, True):
            it = ForgeConsumableItem(rec, masterwork=mw)
            out[it.id] = it
    _FORGECRAFT_CACHE = out
    return _FORGECRAFT_CACHE


def mineral_item_id(mineral_id: str, shiny: bool = False) -> str:
    return f"min_{mineral_id}{'_shiny' if shiny else ''}"


def add_mineral_to_inventory(inventory, mineral_id: str, quantity: int = 1, shiny: bool = False) -> bool:
    """Add a mined mineral specimen to `inventory` as a stackable `min_*` item."""
    if mineral_id not in MINERAL_BY_ID or quantity <= 0:
        return False
    it = forgecraft_item_catalog().get(mineral_item_id(mineral_id, shiny=shiny))
    if it is None:
        return False
    return bool(inventory.add_item(it.to_inventory_item(quantity=quantity)))
