"""Socketable Gemstones (`Item > Gem`) for 1–3 socket chests, helmets, pants, weapons, and shields.

Gems impart modest, latent enhancements that elevate strong gear without turning
weak starter equipment overpowered on their own. Obtained as rare monster drops
or faceted via Forgecraft using mined minerals + Alchemy's Lapidary Flux.
"""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import GemItem, ItemRarity


@dataclass(frozen=True)
class GemSpec:
    id: str
    name: str
    rarity: ItemRarity
    value_copper: int
    gem_rgb: tuple[int, int, int]
    description: str
    # Modest, latent stat bonuses folded into CharacterStats when socketed in equipped gear
    strength: int = 0
    dexterity: int = 0
    magic: int = 0
    vitality: int = 0
    max_hp: int = 0
    armor: int = 0
    resist_all: int = 0
    attack_speed_pct: float = 0.0
    spell_focus_pct: float = 0.0
    charge_refresh_pct: float = 0.0
    regen_pct: float = 0.0
    coin_find_pct: float = 0.0
    drop_weight: float = 1.0


class CatalogGemItem(GemItem):
    """Concrete socketable gemstone backed by a `GemSpec`."""

    def __init__(self, spec: GemSpec) -> None:
        self._spec = spec
        self.gem_rgb = spec.gem_rgb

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
    def value_copper(self) -> int:
        return self._spec.value_copper

    @property
    def icon_key(self) -> str:
        return "gem"

    @property
    def description(self) -> str:
        return self._spec.description

    @property
    def gem_bonuses(self) -> dict[str, int | float]:
        out: dict[str, int | float] = {}
        for k in (
            "strength",
            "dexterity",
            "magic",
            "vitality",
            "max_hp",
            "armor",
            "resist_all",
            "attack_speed_pct",
            "spell_focus_pct",
            "charge_refresh_pct",
            "regen_pct",
            "coin_find_pct",
        ):
            v = getattr(self._spec, k, 0)
            if v:
                out[k] = v
        return out

    @property
    def summary_text(self) -> str:
        parts: list[str] = []
        s = self._spec
        if s.strength:
            parts.append(f"+{s.strength} STR")
        if s.dexterity:
            parts.append(f"+{s.dexterity} DEX")
        if s.magic:
            parts.append(f"+{s.magic} MAG")
        if s.vitality:
            parts.append(f"+{s.vitality} VIT")
        if s.max_hp:
            parts.append(f"+{s.max_hp} Max HP")
        if s.armor:
            parts.append(f"+{s.armor} Armor")
        if s.resist_all:
            parts.append(f"+{s.resist_all} All Resistances")
        if s.attack_speed_pct:
            parts.append(f"+{int(round(s.attack_speed_pct * 100))}% Swiftness")
        if s.spell_focus_pct:
            parts.append(f"+{int(round(s.spell_focus_pct * 100))} Spell Focus")
        if s.charge_refresh_pct:
            parts.append(f"+{int(round(s.charge_refresh_pct * 100))}% Charge Refresh")
        if s.regen_pct:
            parts.append(f"+{int(round(s.regen_pct * 100))}% Regen")
        if s.coin_find_pct:
            parts.append(f"+{int(round(s.coin_find_pct * 100))}% Coin Find")
        return ", ".join(parts)

    @property
    def stats(self) -> dict[str, str]:
        return {
            "Type": "Socketable Gem",
            "Socket Bonus": self.summary_text or "Latent Polish",
            "Fits": "Head, Chest, Legs, Weapon, Shield",
            "Max Stack": "99",
        }


GEM_SPECS: tuple[GemSpec, ...] = (
    GemSpec(
        "gem_ember_ruby", "Cut Ember Ruby", ItemRarity.MAGIC, 68, (232, 68, 62),
        "Warm faceted ruby that lends a steady martial weight and faint hearth-ward when socketed.",
        strength=1, resist_all=1, drop_weight=1.2,
    ),
    GemSpec(
        "gem_frost_sapphire", "Cut Frost Sapphire", ItemRarity.MAGIC, 68, (76, 152, 242),
        "Cool cerulean sapphire cut to steady arcane focus and gently hasten staff recharge.",
        magic=1, charge_refresh_pct=0.03, drop_weight=1.2,
    ),
    GemSpec(
        "gem_venom_emerald", "Cut Moss Emerald", ItemRarity.MAGIC, 70, (66, 198, 108),
        "Deep-green faceted emerald that quickens wristwork and lightens the draw of blades and bows.",
        dexterity=1, attack_speed_pct=0.02, drop_weight=1.2,
    ),
    GemSpec(
        "gem_gilded_topaz", "Cut Gilded Topaz", ItemRarity.MAGIC, 74, (246, 202, 72),
        "Honey-gold topaz favored by fortune-hunters for drawing extra coin from fallen foes.",
        dexterity=1, coin_find_pct=0.05, drop_weight=1.0,
    ),
    GemSpec(
        "gem_ward_diamond", "Cut Ward Diamond", ItemRarity.RENOWNED, 145, (226, 240, 255),
        "Clear brilliant-cut diamond that reinforces armor seams and turns aside stray hexes.",
        armor=2, resist_all=1, max_hp=3, drop_weight=0.7,
    ),
    GemSpec(
        "gem_astral_amethyst", "Cut Astral Amethyst", ItemRarity.RENOWNED, 148, (186, 98, 244),
        "Violet star-cut amethyst resonating softly with innate spellcraft.",
        magic=2, spell_focus_pct=0.05, drop_weight=0.7,
    ),
    GemSpec(
        "gem_blood_garnet", "Cut Hearth Garnet", ItemRarity.RENOWNED, 152, (196, 44, 72),
        "Deep crimson garnet radiating quiet vitality and steadier recovery.",
        vitality=2, max_hp=4, regen_pct=0.05, drop_weight=0.7,
    ),
    GemSpec(
        "gem_wyrdstone", "Cut Wyrdstone", ItemRarity.MAGIC, 82, (118, 246, 94),
        "Faceted green meteoric shard from Cinderstead that amplifies arcane focus with eerie resonance.",
        magic=2, spell_focus_pct=0.04, drop_weight=0.9,
    ),
)

GEM_CATALOG: dict[str, CatalogGemItem] = {sp.id: CatalogGemItem(sp) for sp in GEM_SPECS}


def roll_random_gem(rng=None) -> CatalogGemItem:
    """Select one random socketable gem weighted by `drop_weight`."""
    import random as _random

    r = rng or _random
    weights = [max(0.05, sp.drop_weight) for sp in GEM_SPECS]
    picked = r.choices(GEM_SPECS, weights=weights, k=1)[0]
    return GEM_CATALOG[picked.id]
