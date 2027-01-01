"""Magic elements and monster elemental affinities (weaknesses / resistances).

Every spell carries an `element` (see `MagicAttack.element`); damaging spells already put the same word in their
`damage_type` ("water", "holy", "lightning", "shadow", "nature", ...), which is the wire value `CombatEvent`s use.
Plain `"magic"` is the neutral **Arcane** element (never weak/resisted). Physical damage types (`"physical"`,
`"slashing"`, ...) have no element and are never scaled.

Monsters get affinities from, in order: `SPECIES_AFFINITY[species_id]` (per-species overrides, replaces the family
entry for any element it names) layered over `FAMILY_AFFINITY[family]`. A monster may be weak to zero or more
elements; a multiplier above 1 is a weakness, below 1 a resistance, and anything not listed is neutral (1.0).

`apply_elemental_hit()` is the single combat hook: it scales the damage and applies the family's signature holy
mechanic (Undead are **Turned** and flee, bosses excepted; Fiends are **Banished**: their buffs are stripped and they are slowed).
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from enum import Enum

from core.status_effects import is_boss_monster


class Element(str, Enum):
    FIRE = "fire"
    WATER = "water"
    SHADOW = "shadow"
    LIGHTNING = "lightning"
    HOLY = "holy"
    NATURE = "nature"
    TIME = "time"
    ARCANE = "arcane"  # neutral plain "magic": no monster is weak to or resists it
    FROST = "frost"
    EARTH = "earth"


ELEMENT_LABELS: dict[Element, str] = {e: e.value.title() for e in Element}

# Wire damage_type aliases -> Element (anything else, e.g. "physical"/"slashing"/"piercing", is non-elemental).
_DAMAGE_TYPE_ALIASES: dict[str, Element] = {"magic": Element.ARCANE, "arcane": Element.ARCANE}

WEAK = 1.5
VERY_WEAK = 2.0
RESIST = 0.5
IMMUNE = 0.25  # near-immunity; never 0 so a hit always does at least 1 damage and fights cannot soft-lock


def element_of(damage_type: str | None) -> Element | None:
    """Map a `damage_type` string to an `Element`, or `None` for physical / unknown damage."""
    dt = str(damage_type or "").strip().lower()
    if dt in _DAMAGE_TYPE_ALIASES:
        return _DAMAGE_TYPE_ALIASES[dt]
    try:
        return Element(dt)
    except ValueError:
        return None


# --- Affinity tables --------------------------------------------------------------------------------------------

FAMILY_AFFINITY: dict[str, dict[Element, float]] = {
    # Undead: holy light turns them (see `apply_elemental_hit`); shadow is their native element.
    "undead": {Element.HOLY: WEAK, Element.SHADOW: RESIST},
    # Fiends: holy is *very* damaging and banishes; they shrug off the dark they were summoned from.
    "fiend": {Element.HOLY: 1.75, Element.SHADOW: RESIST},
    # Aquatic creatures conduct lightning and are at home in water.
    "aquatic": {Element.LIGHTNING: WEAK, Element.WATER: RESIST},
    # Oozes are generally conductive; species below intersperse exceptions.
    "ooze": {Element.LIGHTNING: WEAK},
}

SPECIES_AFFINITY: dict[str, dict[Element, float]] = {
    # --- Undead ---
    "zombie": {Element.FIRE: WEAK},
    "rotten": {Element.FIRE: WEAK},
    "lich": {Element.NATURE: RESIST},
    "revenant": {Element.NATURE: RESIST},
    "zombie_dwarf": {Element.FIRE: WEAK},
    "mummy": {Element.FIRE: VERY_WEAK},  # dry linen wrappings
    "embalmed": {Element.FIRE: WEAK, Element.NATURE: RESIST},  # reagent-soaked wrappings, steeped in its own acids
    "gravestepper": {Element.NATURE: RESIST, Element.FIRE: WEAK},  # steeped in its own poisons; dry, rotting shroud
    "ghost": {Element.LIGHTNING: RESIST, Element.TIME: WEAK, Element.EARTH: RESIST},
    "dread_skull": {Element.HOLY: VERY_WEAK, Element.SHADOW: IMMUNE},
    "candelabra_wraith": {Element.WATER: WEAK},  # douses its flames
    "drowned_deckhand": {Element.LIGHTNING: WEAK, Element.WATER: RESIST},
    # --- Fiends ---
    "brimstone_imp": {Element.FIRE: IMMUNE, Element.WATER: WEAK, Element.FROST: WEAK},
    "soot_imp": {Element.FIRE: RESIST, Element.WATER: WEAK, Element.FROST: WEAK},
    "cobalt_demon": {Element.FIRE: RESIST, Element.LIGHTNING: WEAK},
    "sconce_crawler": {Element.FIRE: RESIST, Element.WATER: WEAK},
    "tesseract": {Element.TIME: WEAK},
    "arch_tesseract": {Element.TIME: WEAK, Element.ARCANE: RESIST},
    "machine_elf": {Element.LIGHTNING: VERY_WEAK},
    "echo_shade": {Element.TIME: WEAK},
    # --- Oozes (variety on top of the family's lightning weakness) ---
    "ozone": {Element.LIGHTNING: RESIST, Element.WATER: WEAK},  # already charged gas
    "ink_blot": {Element.FIRE: WEAK, Element.SHADOW: RESIST},
    "ectoplasm": {Element.HOLY: WEAK, Element.LIGHTNING: 1.0, Element.SHADOW: RESIST, Element.NATURE: RESIST},  # ghostly ooze
    "magma": {Element.FIRE: RESIST, Element.WATER: WEAK},  # molten rock quenches
    "quicksilver": {Element.LIGHTNING: VERY_WEAK},  # liquid metal conducts superbly
    "cosmic_tear": {Element.LIGHTNING: 1.0, Element.TIME: WEAK, Element.ARCANE: RESIST},
    "seaweed": {Element.FIRE: VERY_WEAK, Element.NATURE: RESIST, Element.WATER: RESIST},
    # --- Aquatic ---
    "barnacled_hulk": {Element.FIRE: WEAK, Element.EARTH: WEAK},
    # --- Beasts / critters ---
    "mushroom": {Element.FIRE: WEAK, Element.NATURE: RESIST},
    "red_salamander": {Element.FIRE: IMMUNE, Element.WATER: VERY_WEAK, Element.FROST: VERY_WEAK},
    "yeti": {Element.FIRE: WEAK, Element.FROST: IMMUNE},
    "yeti_patriarch": {Element.FROST: IMMUNE},
    "snow_wolf": {Element.FIRE: WEAK, Element.FROST: RESIST},
    "penguin": {Element.FIRE: WEAK, Element.FROST: RESIST},
    "frog": {Element.LIGHTNING: WEAK},
    "lantern_turtle": {Element.LIGHTNING: WEAK},
    "glow_moth": {Element.FIRE: WEAK},
    "firefly": {Element.FIRE: WEAK},
    "chapel_guardian": {Element.HOLY: RESIST, Element.SHADOW: WEAK},
    # --- Humanoids ---
    "petrified_golem": {Element.LIGHTNING: RESIST, Element.TIME: WEAK, Element.EARTH: RESIST},
    "flame_totem": {Element.FIRE: RESIST, Element.WATER: WEAK, Element.FROST: WEAK},
    "runeforge_sentinel": {Element.FIRE: RESIST, Element.LIGHTNING: RESIST, Element.WATER: WEAK, Element.TIME: WEAK,
                           Element.EARTH: RESIST},
    "sea_hag": {Element.LIGHTNING: WEAK, Element.WATER: RESIST},
    "forestman": {Element.FIRE: WEAK, Element.NATURE: RESIST},
    "hierophant": {Element.HOLY: RESIST, Element.SHADOW: WEAK},
    "acolyte": {Element.SHADOW: WEAK},
    "congregation": {Element.HOLY: RESIST, Element.SHADOW: WEAK},  # crimson-robed zealots
    "censer_bearer": {Element.HOLY: RESIST, Element.WATER: WEAK},
    "wyrd_hound": {Element.ARCANE: RESIST, Element.FIRE: WEAK},
    "cinder_flagellant": {Element.FIRE: RESIST, Element.WATER: WEAK, Element.FROST: WEAK},
    "skeleton": {Element.NATURE: RESIST, Element.EARTH: WEAK},
    "crab": {Element.LIGHTNING: WEAK, Element.EARTH: WEAK},
    "plague_scavenger": {Element.NATURE: RESIST, Element.LIGHTNING: WEAK},
}


# Sanctum bosses keep the weaknesses of the resident they are built from.
for _boss, _resident in (
    ("sun_pharaoh", "mummy"), ("anvil_warden", "runeforge_sentinel"), ("petrified_titan", "petrified_golem"),
    ("shattered_sentinel", "orc"), ("drowned_captain", "drowned_deckhand"), ("profaned_seraph", "chapel_guardian"),
    ("drowned_abbot", "revenant"), ("last_dweller", "dweller"),
):
    if _resident in SPECIES_AFFINITY:
        SPECIES_AFFINITY[_boss] = dict(SPECIES_AFFINITY[_resident])


def affinity_for(species_id: str, family: str = "") -> dict[Element, float]:
    """Merged `{element: multiplier}` for a species (species entries override its family's)."""
    out = dict(FAMILY_AFFINITY.get(str(family or "").lower(), {}))
    out.update(SPECIES_AFFINITY.get(str(species_id or ""), {}))
    return {el: mult for el, mult in out.items() if abs(mult - 1.0) > 1e-9}


def monster_affinity(monster) -> dict[Element, float]:
    return affinity_for(monster.species_id, monster.family)


def _frail_peel(monster, mult: float) -> float:
    """Hex of Frailty strips most of a resistance: the multiplier moves 75% of the way back to 1.0."""
    if mult < 1.0 and float(monster.frailty_timer or 0.0) > 0.0:
        return mult + (1.0 - mult) * 0.75
    return mult


def elemental_multiplier(monster, damage_type: str | None) -> float:
    """Damage multiplier for `damage_type` against `monster` (1.0 for physical / neutral)."""
    el = element_of(damage_type)
    if el is None or monster is None:
        return 1.0
    mult = float(monster_affinity(monster).get(el, 1.0))
    return _frail_peel(monster, mult)


# Elements a Bardic Song's `song_resist_bonus` mitigates; shared by the player (`PlayerEffectManager.apply_song`) and allies.
SONG_RESIST_ELEMENTS: tuple[str, ...] = ("fire", "water", "shadow", "nature", "lightning", "frost", "earth")


def incoming_elemental_multiplier(ally, damage_type: str | None) -> float:
    """Damage multiplier for a hostile elemental hit landing on a party ally (companion, summon or mercenary).

    Applies the ally's own species/family affinity (a gargoyle resists Holy, is weak to Shadow) and then the active
    Bardic Song resist, the same additive-fraction rule the player gets (`song_resist_bonus`, capped at 75%).
    """
    el = element_of(damage_type)
    if el is None or ally is None:
        return 1.0
    mult = float(monster_affinity(ally).get(el, 1.0))
    ward = (ally.element_wards or {}).get(el.value)
    if ward and ward[0] > 0.0:
        mult *= 1.0 - min(0.75, 0.25 * ward[1])
    song_res = float(ally.song_resist_bonus or 0.0)
    if song_res > 0.0 and el.value in SONG_RESIST_ELEMENTS:
        mult *= 1.0 - min(0.75, song_res)
    return mult


def scale_incoming_elemental(ally, damage: int, damage_type: str | None) -> int:
    """`damage` after the ally's elemental affinity and Song resist (never below 1 for a positive hit)."""
    dmg = int(damage)
    if dmg <= 0:
        return dmg
    mult = incoming_elemental_multiplier(ally, damage_type)
    if abs(mult - 1.0) < 1e-9:
        return dmg
    return max(1, int(round(dmg * mult)))


# --- Elemental edges on weapons ------------------------------------------------------------------------------------
# A rolled sword may carry bonus elemental damage stored in its `stats` as `"<Element> Damage": "+lo-hi"`
# (e.g. `"Fire Damage": "+2-4"`). Every melee hit adds one roll per edge, scaled by the target's affinities.

_EDGE_STAT_RE = re.compile(r"^\s*([A-Za-z]+) Damage\s*$")
_EDGE_VALUE_RE = re.compile(r"\+?(\d+)(?:\s*-\s*(\d+))?")


def edge_stat_label(element: Element) -> str:
    """Stat-dict key used to store an elemental edge (`Element.FIRE` -> `"Fire Damage"`)."""
    return f"{ELEMENT_LABELS[element]} Damage"


def format_edge_value(lo: int, hi: int) -> str:
    return f"+{lo}-{hi}" if hi > lo else f"+{lo}"


def parse_elemental_edges(stats) -> tuple[tuple[Element, int, int], ...]:
    """Extract `(element, min, max)` bonus-damage edges from an item's `stats` mapping (empty if none)."""
    if not isinstance(stats, dict):
        return ()
    out: list[tuple[Element, int, int]] = []
    for key, value in stats.items():
        m = _EDGE_STAT_RE.match(str(key))
        if not m:
            continue
        try:
            el = Element(m.group(1).lower())
        except ValueError:
            continue
        v = _EDGE_VALUE_RE.search(str(value))
        if not v:
            continue
        lo = int(v.group(1))
        hi = int(v.group(2)) if v.group(2) else lo
        if hi >= lo > 0:
            out.append((el, lo, hi))
    return tuple(out)


# --- Combat hook -------------------------------------------------------------------------------------------------

TURN_UNDEAD_CHANCE = 0.6
TURN_UNDEAD_SECONDS = 3.5
BANISH_SLOW_SECONDS = 4.0
BANISH_SLOW_MULT = 0.55


@dataclass(frozen=True)
class ElementalHit:
    damage: int
    multiplier: float = 1.0
    note: str = ""  # short combat-log line, empty when the hit was neutral and had no side effect


def apply_elemental_hit(
    monster,
    damage_type: str | None,
    damage: int,
    *,
    from_x: float = 0.0,
    from_z: float = 0.0,
    rng: random.Random | None = None,
) -> ElementalHit:
    """Scale `damage` by the monster's affinity for `damage_type` and apply signature side effects.

    Call this immediately before `monster.take_damage(...)` for player/ally spell hits. Never raises for
    non-elemental damage: it just returns the unchanged damage.
    """
    dmg = int(damage)
    el = element_of(damage_type)
    hook_note = ""
    response = getattr(monster, "magic_hit_response", None)  # form-shifters (Ectoplasm) react to magic by form
    if response is not None and monster.alive:
        dmg, hook_note = response(dmg, damage_type)
    if el is None or monster is None or not monster.alive:
        return ElementalHit(dmg, 1.0, hook_note)
    mult = _frail_peel(monster, float(monster_affinity(monster).get(el, 1.0)))
    scaled = max(1, int(round(dmg * mult))) if mult != 1.0 else dmg
    name = str(monster.name)
    notes: list[str] = []
    if mult > 1.0:
        notes.append(f"{name} is weak to {ELEMENT_LABELS[el]}! (x{mult:g})")
    elif mult < 1.0:
        notes.append(f"{name} resists {ELEMENT_LABELS[el]} (x{mult:g})")
    if el is Element.HOLY:
        fam = str(monster.family).lower()
        if fam == "undead" and mult > 1.0:
            r = rng or random
            if (
                r.random() < TURN_UNDEAD_CHANCE
                and not monster.is_player_ally
                and not is_boss_monster(monster)  # bosses hold their ground
                and monster.apply_turn(TURN_UNDEAD_SECONDS, from_x, from_z)
            ):
                notes.append(f"{name} is Turned and flees the holy light!")
        elif fam == "fiend" and mult > 1.0 and not monster.is_player_ally:
            _banish(monster)
            notes.append(f"{name} is Banished: its enchantments are stripped and it staggers!")
    if hook_note:
        notes.insert(0, hook_note)
    return ElementalHit(scaled, mult, " ".join(notes))


def _banish(monster) -> None:
    """Holy banishing: strip a fiend's beneficial timers and slow it."""
    for attr in ("enrage_timer", "haste_timer", "bless_timer", "fervor_timer", "shadow_ward_timer", "water_ward_timer", "fire_ward_timer"):
        if hasattr(monster, attr):
            setattr(monster, attr, 0.0)
    monster.element_wards.clear()
    if hasattr(monster, "slow_timer"):
        monster.slow_timer = max(float(monster.slow_timer), BANISH_SLOW_SECONDS)
        monster.slow_speed_multiplier = min(float(monster.slow_speed_multiplier), BANISH_SLOW_MULT)
