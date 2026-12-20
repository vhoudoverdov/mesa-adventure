"""Alchemy inventory items: reagents (vials, solvents, catalysts, drops, sludge) and brewed potions.

Like the Cooking items these live in a lazily built catalog resolved by `assets.items.catalog.get_item`, so
the ~290 generated entries never inflate the pinned `ITEM_CATALOG` counts or the loot pools. Apothecary
vendors add `VENDOR_REAGENT_IDS` to their stock explicitly (see `ui/merchant_shop_ui.py`).

Potion item ids: `pot_<slug>_<d|t|e>` (Draught/Tincture/Elixir) with a trailing `_q` for Quintessence.
"""
from __future__ import annotations

from assets.items.base import ConsumableItem, Item, ItemRarity
from assets.professions.alchemy import (
    ASPECT_LABEL,
    COOLDOWNS,
    POTION_CATALOG,
    REAGENT_CATALOG,
    TIER_NAMES,
    PotionSpec,
    ReagentSpec,
    make_effect,
    potion_duration,
    potion_heal,
    potion_resists,
    potion_value_copper,
)


def _hex(rgb: tuple[int, int, int]) -> str:
    return "%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


def fmt_seconds(secs: float) -> str:
    secs = int(round(secs))
    return f"{secs // 60}m {secs % 60:02d}s" if secs >= 60 and secs % 60 else (f"{secs // 60} min" if secs >= 60 else f"{secs}s")


class ReagentItem(Item):
    """Item > Ingredient > Reagent — stackable alchemy input sold by apothecaries or dropped by monsters."""

    category = "ingredient"

    def __init__(self, spec: ReagentSpec) -> None:
        self._spec = spec
        self.subtype = "reagent"

    @property
    def spec(self) -> ReagentSpec:
        return self._spec

    @property
    def id(self) -> str:
        return self._spec.id

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def stackable(self) -> bool:
        return True

    @property
    def value_copper(self) -> int:
        return self._spec.price_copper

    @property
    def icon_key(self) -> str:
        motif = self._spec.id[3:] if self._spec.id.startswith("rg_") else self._spec.id
        return f"alch_reagent:{_hex(self._spec.rgb)}:{self._spec.kind}:{motif}"

    @property
    def description(self) -> str:
        return self._spec.lore

    @property
    def stats(self) -> dict[str, str]:
        s = self._spec
        out = {"Type": f"Reagent ({s.kind.title()})"}
        if s.aspects:
            out["Aspects"] = ", ".join(f"{ASPECT_LABEL[a]} +{n}" for a, n in s.aspects)
        if s.kind == "solvent":
            out["Brews"] = TIER_NAMES[s.solvent_tier] + f" (x{ {2: 4, 3: 12}[s.solvent_tier] } duration)"
        out["Use"] = "Alchemy at a campfire" if s.kind != "sludge" else "Vendor trash"
        out["Max Stack"] = "99"
        return out


class PotionBrewItem(ConsumableItem):
    """Item > Consumable > Potion — an Alchemy potion at a given tier (Draught/Tincture/Elixir), optionally Quintessence."""

    subtype = "alchemy_potion"

    def __init__(self, spec: PotionSpec, tier: int, quintessence: bool) -> None:
        self.spec = spec
        self.tier = int(tier)
        self.quintessence = bool(quintessence)
        self.liquid_rgb = spec.color_rgb

    @property
    def id(self) -> str:
        return self.spec.item_id(self.tier, self.quintessence)

    @property
    def name(self) -> str:
        return self.spec.display_name(self.tier, self.quintessence)

    @property
    def rarity(self) -> ItemRarity:
        return ItemRarity.COMMON  # keeps `to_inventory_item` from rolling affixes; Quintessence is tinted afterwards

    @property
    def value_copper(self) -> int:
        return potion_value_copper(self.spec, self.tier, self.quintessence)

    @property
    def heal_hp(self) -> int:
        return potion_heal(self.spec, self.tier, self.quintessence)

    @property
    def potion_cooldown(self) -> tuple[str, float]:
        return self.spec.cooldown_group, self.spec.cooldown_s

    def build_effect(self):
        return make_effect(self.spec, self.tier, self.quintessence)

    @property
    def icon_key(self) -> str:
        return f"alch_potion:{_hex(self.spec.color_rgb)}:{'q' if self.quintessence else 'n'}"

    def effect_lines(self) -> list[str]:
        s, t, q = self.spec, self.tier, self.quintessence
        lines: list[str] = []
        if s.heal_hp:
            lines.append(f"Restores {potion_heal(s, t, q)} HP")
            if t >= 3 or q:
                lines.append("Excess heal grants 10s Vitality Ward (up to 50% Max HP)")
        if s.regen_hp:
            lines.append(f"Regenerates {int(round(s.regen_hp * (1.0 if t == 1 else 1.15 if t == 2 else 1.3) * (1.5 if q else 1.0)))} HP / 2s")
        if s.cleanse:
            lines.append("Cleanses debuffs")
        for el, frac in potion_resists(s, t, q).items():
            lines.append(f"{el.title()} {'resist' if frac > 0 else 'vulnerability'} {abs(frac) * 100:.0f}%")
        eff = make_effect(s, t, q)
        if eff is not None:
            for k, v in (eff.stat_deltas or {}).items():
                lines.append(f"{k.title()} {v:+d}")
            if eff.damage_bonus:
                lines.append(f"Damage +{eff.damage_bonus}")
            if eff.speed_multiplier != 1.0:
                lines.append(f"Move speed x{eff.speed_multiplier:.2f}")
            if eff.spell_cd_mult < 1.0:
                lines.append(f"Spell recharge {(1.0 - eff.spell_cd_mult) * 100:.0f}% faster")
            elif eff.spell_cd_mult > 1.0:
                lines.append(f"Spell recharge {(eff.spell_cd_mult - 1.0) * 100:.0f}% slower")
            if eff.charge_refresh_pct:
                lines.append(f"Staff charges refresh +{eff.charge_refresh_pct * 100:.0f}%")
            if eff.spell_focus_pct:
                lines.append(f"Spell damage +{int(round(eff.spell_focus_pct * 10))}")
            if eff.shiny_bonus:
                lines.append(f"Shiny find chance +{eff.shiny_bonus * 100:.0f}%")
            if eff.invisible:
                lines.append("Invisible (breaks when you attack or cast)")
            if eff.drain_hp:
                lines.append(f"Poison: -{eff.drain_hp} HP / 2s")
        return lines

    @property
    def description(self) -> str:
        return f"{self.spec.lore} Double-click in your inventory to drink."

    @property
    def stats(self) -> dict[str, str]:
        s = self.spec
        out: dict[str, str] = {}
        for i, line in enumerate(self.effect_lines()):
            out["Effect" if i == 0 else f"Effect {i + 1}"] = line
        dur = potion_duration(s, self.tier, self.quintessence)
        if dur > 0:
            out["Duration"] = fmt_seconds(dur)
        out["Cooldown"] = f"{COOLDOWNS[s.cooldown_group]:.0f}s ({'healing' if s.cooldown_group == 'heal' else 'potion'} group)"
        out["Quality"] = ("Quintessence " if self.quintessence else "") + TIER_NAMES[self.tier]
        out["Use"] = "Double-click to drink"
        out["Max Stack"] = "99"
        return out

    def to_inventory_item(self, quantity: int = 1, rng=None):
        inv_item = super().to_inventory_item(quantity=quantity, rng=rng)
        if self.quintessence:
            inv_item.rarity = ItemRarity.MAGIC.id
        return inv_item


def _build_catalog() -> dict[str, Item]:
    cat: dict[str, Item] = {}
    for r in REAGENT_CATALOG:
        cat[r.id] = ReagentItem(r)
    for p in POTION_CATALOG:
        for tier in (1, 2, 3):
            for q in (False, True):
                it = PotionBrewItem(p, tier, q)
                cat[it.id] = it
    return cat


_CACHE: dict[str, Item] | None = None


def alchemy_item_catalog() -> dict[str, Item]:
    global _CACHE
    if _CACHE is None:
        _CACHE = _build_catalog()
    return _CACHE
