"""Engine-agnostic Weapons system with a thin 1-level taxonomy for mesa-adventure.

Hierarchy:
  - `Weapon` (ABC)
    - `MeleeWeapon` (`ShortSword`, `Trident`, ...)
    - `RangedWeapon` (future bows, slings, crossbows)
    - `MagicWeapon` (future wands, staves, tomes — `damage_type = "magic"`)

Add new weapons by subclassing the appropriate category and registering an instance in `WEAPON_CATALOG`.
"""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass

from core.elements import parse_elemental_edges


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


class Weapon(ABC):
    """Abstract base class for all weapons (melee, ranged, or magic)."""

    @property
    @abstractmethod
    def id(self) -> str:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def min_damage(self) -> int:
        ...

    @property
    @abstractmethod
    def max_damage(self) -> int:
        ...

    @property
    def category(self) -> str:
        return "melee"

    @property
    def damage_type(self) -> str:
        return "physical"

    @property
    def reach(self) -> float:
        return 2.6

    @property
    def arc_half_deg(self) -> float:
        return 75.0

    @property
    def swing_duration(self) -> float:
        return 0.26

    @property
    def first_person_swing_scale(self) -> float:
        """Visual-only stretch of the swing animation in first person so the weapon stays readable."""
        return 1.5

    @property
    def cooldown(self) -> float:
        return 0.38

    @property
    def knockback(self) -> float:
        return 3.2

    @property
    def two_handed(self) -> bool:
        """True if this weapon requires both hands and cannot be used together with a shield."""
        return False

    @property
    def dual_wield(self) -> bool:
        """True if this two-handed weapon is a paired set (one weapon held in each hand, e.g. Twin Daggers)."""
        return False

    @property
    def is_thrusting(self) -> bool:
        """True for fencing-style weapons (Estoc): `CombatVisualManager` plays a lunging thrust (`core/thrust_pose.py`)."""
        return False

    @property
    def is_finesse(self) -> bool:
        """True for light/DEX-gated melee weapons (daggers, rapiers, estoc, seax, shamshir) scaling off max(STR, DEX)."""
        return False

    def roll_damage(self, rng: random.Random | None = None) -> int:
        r = rng or random
        return r.randint(self.min_damage, self.max_damage)

    def can_hit(
        self,
        px: float,
        pz: float,
        facing_deg: float,
        tx: float,
        tz: float,
        target_radius: float = 0.42,
    ) -> bool:
        """Return True if a target at (tx, tz) is contacted by this weapon's swing arc."""
        dx = tx - px
        dz = tz - pz
        dist = math.hypot(dx, dz)
        if dist > self.reach + target_radius:
            return False
        if dist < 0.55:
            # Point-blank contact always connects
            return True
        target_deg = math.degrees(math.atan2(dx, dz))
        diff = abs(_wrap_deg(target_deg - facing_deg))
        return diff <= self.arc_half_deg


class MeleeWeapon(Weapon):
    """Close-quarters physical weapon (swords, tridents, maces, axes)."""

    @property
    def category(self) -> str:
        return "melee"

    @property
    def damage_type(self) -> str:
        return "physical"


class RangedWeapon(Weapon):
    """Physical ranged weapon (bows, crossbows, slingshots) consuming matching inventory ammo."""

    @property
    def category(self) -> str:
        return "ranged"

    @property
    def damage_type(self) -> str:
        return "physical"

    @property
    def ammo_type(self) -> str:
        """Required inventory ammunition type (`'bolts'`, `'arrows'`, `'pellets'`, ...)."""
        return "arrows"

    @property
    def reach(self) -> float:
        return 13.5

    @property
    def projectile_speed(self) -> float:
        return 16.5


class MagicWeapon(Weapon):
    """Arcane weapon (staves, wands, tomes) dealing magic damage."""

    @property
    def category(self) -> str:
        return "magic"

    @property
    def damage_type(self) -> str:
        return "magic"

    @property
    def reach(self) -> float:
        return 12.5


class ShortSword(MeleeWeapon):
    """Classic explorer's short sword: brisk swing dealing 1 to 5 damage per hit."""

    @property
    def id(self) -> str:
        return "short_sword"

    @property
    def name(self) -> str:
        return "Short Sword"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 5

    @property
    def reach(self) -> float:
        return 2.75

    @property
    def arc_half_deg(self) -> float:
        return 78.0

    @property
    def swing_duration(self) -> float:
        return 0.26

    @property
    def cooldown(self) -> float:
        return 0.38

    @property
    def knockback(self) -> float:
        return 3.4


class Trident(MeleeWeapon):
    """Sharp three-pronged polearm with longer reach and crisp thrusting damage."""

    @property
    def id(self) -> str:
        return "trident"

    @property
    def name(self) -> str:
        return "Trident"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 4

    @property
    def reach(self) -> float:
        return 3.15

    @property
    def arc_half_deg(self) -> float:
        return 62.0

    @property
    def swing_duration(self) -> float:
        return 0.30

    @property
    def cooldown(self) -> float:
        return 0.50

    @property
    def knockback(self) -> float:
        return 3.8


class Pickaxe(MeleeWeapon):
    """Heavy iron-headed miner's pickaxe: sturdy swing for cracking stone and self-defense."""

    @property
    def id(self) -> str:
        return "pickaxe"

    @property
    def name(self) -> str:
        return "Pickaxe"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 4

    @property
    def reach(self) -> float:
        return 2.55

    @property
    def arc_half_deg(self) -> float:
        return 72.0

    @property
    def swing_duration(self) -> float:
        return 0.32

    @property
    def cooldown(self) -> float:
        return 0.56

    @property
    def knockback(self) -> float:
        return 3.6


class SmallClub(MeleeWeapon):
    """Rough-hewn wooden club wielded by agile Caldera goblins."""

    @property
    def id(self) -> str:
        return "small_club"

    @property
    def name(self) -> str:
        return "Small Club"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 3

    @property
    def reach(self) -> float:
        return 2.0

    @property
    def cooldown(self) -> float:
        return 0.42

    @property
    def knockback(self) -> float:
        return 2.4


class GreatSword(MeleeWeapon):
    """Heavy dark-forged greatsword wielded by armored Caldera orcs."""

    @property
    def id(self) -> str:
        return "great_sword"

    @property
    def name(self) -> str:
        return "Large Sword"

    @property
    def min_damage(self) -> int:
        return 3

    @property
    def max_damage(self) -> int:
        return 6

    @property
    def reach(self) -> float:
        return 3.0

    @property
    def cooldown(self) -> float:
        return 0.65

    @property
    def knockback(self) -> float:
        return 4.4


class HugeClub(MeleeWeapon):
    """Massive iron-studded wooden war club wielded by towering Petrified Badlands Ogres."""

    @property
    def id(self) -> str:
        return "huge_club"

    @property
    def name(self) -> str:
        return "Huge Club"

    @property
    def min_damage(self) -> int:
        return 5

    @property
    def max_damage(self) -> int:
        return 9

    @property
    def reach(self) -> float:
        return 3.4

    @property
    def cooldown(self) -> float:
        return 0.85

    @property
    def knockback(self) -> float:
        return 5.2


class Cutlass(MeleeWeapon):
    """Curved steel boarding cutlass wielded by Smuggler's Grotto pirates."""

    @property
    def id(self) -> str:
        return "cutlass"

    @property
    def name(self) -> str:
        return "Cutlass"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 5

    @property
    def reach(self) -> float:
        return 2.45

    @property
    def cooldown(self) -> float:
        return 0.44

    @property
    def knockback(self) -> float:
        return 3.0


class GreatAxe(MeleeWeapon):
    """Massive iron-and-stone double-bit battle axe wielded by Forsaken Chapel stone gargoyles."""

    @property
    def id(self) -> str:
        return "great_axe"

    @property
    def name(self) -> str:
        return "Great Axe"

    @property
    def min_damage(self) -> int:
        return 3

    @property
    def max_damage(self) -> int:
        return 5

    @property
    def reach(self) -> float:
        return 2.55

    @property
    def cooldown(self) -> float:
        return 0.68

    @property
    def knockback(self) -> float:
        return 4.6


class Crossbow(RangedWeapon):
    """Compact one-handed crossbow firing Bolts (`ammo_type = 'bolts'`) for 4-8 physical damage."""

    @property
    def id(self) -> str:
        return "crossbow"

    @property
    def name(self) -> str:
        return "Crossbow"

    @property
    def ammo_type(self) -> str:
        return "bolts"

    @property
    def min_damage(self) -> int:
        return 4

    @property
    def max_damage(self) -> int:
        return 8

    @property
    def reach(self) -> float:
        return 13.5

    @property
    def swing_duration(self) -> float:
        return 0.24

    @property
    def cooldown(self) -> float:
        return 0.58

    @property
    def knockback(self) -> float:
        return 2.4

    @property
    def projectile_speed(self) -> float:
        return 17.0

    @property
    def two_handed(self) -> bool:
        return False


@dataclass(frozen=True)
class Shield:
    """Defensive off-hand shield that reduces incoming frontal physical damage."""

    id: str = "iron_rimmed_shield"
    name: str = "Iron-Rimmed Shield"
    block_reduction: int = 1


WEAPON_CATALOG: dict[str, Weapon] = {
    "short_sword": ShortSword(),
    "trident": Trident(),
    "pickaxe": Pickaxe(),
    "small_club": SmallClub(),
    "great_sword": GreatSword(),
    "huge_club": HugeClub(),
    "cutlass": Cutlass(),
    "great_axe": GreatAxe(),
    "crossbow": Crossbow(),
}


THRUST_SWING_DURATION = 0.42   # lunge-and-recover animation length (s); cadence ~1 strike/s with `THRUST_COOLDOWN`
THRUST_COOLDOWN = 0.95
THRUST_ARC_HALF_DEG = 38.0


def is_thrusting_item(item_id: str, item=None) -> bool:
    """True for weapons whose catalog `Style` is `Thrusting` (Estoc): they lunge forward instead of slashing."""
    if item_id in _THRUSTING_WEAPON_IDS:
        return True
    style = ""
    try:
        style = str((getattr(item, "stats", None) or {}).get("Style", ""))
    except Exception:
        pass
    return style.strip().lower() == "thrusting"


_THRUSTING_WEAPON_IDS: frozenset[str] = frozenset({"estoc"})


class InventorySwordWeapon(MeleeWeapon):
    """Runtime `MeleeWeapon` adapter constructed from an equipped sword `InventoryItem`.

    Two-handed swords automatically inherit a heavier, slower attack cadence (both
    `cooldown` and `swing_duration`) unless explicitly overridden via
    `heavy_two_handed_cadence=False` or a custom `swing_duration`.
    """

    TWO_HANDED_SWORD_COOLDOWN_MULT: float = 1.10
    TWO_HANDED_SWORD_SWING_MULT: float = 1.25

    def __init__(
        self,
        item_id: str,
        name: str,
        min_dmg: int,
        max_dmg: int,
        reach: float = 2.6,
        cooldown: float = 0.45,
        knockback: float = 3.2,
        two_handed: bool = False,
        *,
        dual_wield: bool = False,
        swing_duration: float | None = None,
        heavy_two_handed_cadence: bool = True,
        thrusting: bool = False,
        finesse: bool = False,
    ) -> None:
        self._id = item_id
        self._name = name
        self._min_dmg = max(1, int(min_dmg))
        self._max_dmg = max(self._min_dmg, int(max_dmg))
        self._reach = float(reach)
        self._thrusting = bool(thrusting)
        if self._thrusting and swing_duration is None:
            swing_duration = THRUST_SWING_DURATION
        self._dual_wield = bool(dual_wield)
        self._finesse = bool(finesse or dual_wield or thrusting)
        self._two_handed = bool(two_handed or dual_wield)
        apply_heavy = self._two_handed and not self._dual_wield and bool(heavy_two_handed_cadence)
        self._cooldown = round(
            float(cooldown) * (self.TWO_HANDED_SWORD_COOLDOWN_MULT if apply_heavy else 1.0),
            3,
        )
        base_swing = super().swing_duration if swing_duration is None else float(swing_duration)
        self._swing_duration = round(
            base_swing * (self.TWO_HANDED_SWORD_SWING_MULT if (apply_heavy and swing_duration is None) else 1.0),
            3,
        )
        self._knockback = float(knockback)
        # Rare bonus elemental damage rolled onto the sword: ((Element, min, max), ...)
        self.elemental_edges: tuple = ()

    def roll_elemental_edges(self, rng: random.Random | None = None) -> list:
        """Roll each elemental edge once: `[(Element, damage), ...]` (empty for plain swords)."""
        r = rng or random
        return [(el, r.randint(lo, hi)) for el, lo, hi in self.elemental_edges]

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def min_damage(self) -> int:
        return self._min_dmg

    @property
    def max_damage(self) -> int:
        return self._max_dmg

    @property
    def reach(self) -> float:
        return self._reach

    @property
    def swing_duration(self) -> float:
        return self._swing_duration

    @property
    def cooldown(self) -> float:
        return self._cooldown

    @property
    def knockback(self) -> float:
        return self._knockback

    @property
    def two_handed(self) -> bool:
        return self._two_handed

    @property
    def dual_wield(self) -> bool:
        return self._dual_wield

    @property
    def is_thrusting(self) -> bool:
        return self._thrusting

    @property
    def is_finesse(self) -> bool:
        return self._finesse

    @property
    def arc_half_deg(self) -> float:
        # A thrust is a precise forward strike: much narrower than a slashing sweep.
        return THRUST_ARC_HALF_DEG if self._thrusting else super().arc_half_deg


class InventoryMaceWeapon(InventorySwordWeapon):
    """Runtime `MeleeWeapon` adapter for one- or two-handed bludgeoning maces (`Item > Weapon > Mace`).

    Deals `"bludgeoning"` damage and signals `is_mace = True` so `CombatVisualManager`
    plays a downward priest-smite strike (with occasional horizontal bludgeon sweeps)
    rather than a sword slash.

    Unlike `InventoryStaffWeapon` (which casts its charged spell first on normal attack and
    falls back to melee when depleted), maces are the opposite: normal attacks (`Left-Click`/`J`)
    ALWAYS strike physically in melee, while any rolled beneficial spell charges are ONLY
    invoked via an explicit Right-Click (`cast_on_right_click_only = True`).
    """

    def __init__(
        self,
        item_id: str,
        name: str,
        min_dmg: int,
        max_dmg: int,
        reach: float = 2.55,
        cooldown: float = 0.50,
        knockback: float = 4.0,
        two_handed: bool = False,
        *,
        source_item=None,
    ) -> None:
        super().__init__(
            item_id,
            name,
            min_dmg,
            max_dmg,
            reach=reach,
            cooldown=cooldown,
            knockback=knockback,
            two_handed=two_handed,
        )
        self.source_item = source_item

    @property
    def damage_type(self) -> str:
        return "bludgeoning"

    @property
    def is_mace(self) -> bool:
        return True

    @property
    def cast_on_right_click_only(self) -> bool:
        return True

    @property
    def swing_duration(self) -> float:
        return round(self._swing_duration * 1.08, 3)

    @property
    def max_charges(self) -> int:
        if self.source_item is not None and int(getattr(self.source_item, "max_charges", 0)) > 0:
            return int(self.source_item.max_charges)
        return 0

    @property
    def current_charges(self) -> int:
        if self.source_item is not None and int(getattr(self.source_item, "max_charges", 0)) > 0:
            return int(getattr(self.source_item, "charges", 0))
        return 0

    @property
    def active_spell_id(self) -> str | None:
        if self.source_item is not None:
            sid = str(getattr(self.source_item, "spell_id", "") or "")
            if sid:
                return sid
        return None

    @property
    def has_active_spell(self) -> bool:
        return bool(self.active_spell_id and self.max_charges > 0)

    @property
    def can_cast_spell(self) -> bool:
        return self.has_active_spell and self.current_charges > 0

    def consume_spell_charge(self) -> bool:
        if not self.can_cast_spell:
            return False
        if self.source_item is not None and hasattr(self.source_item, "consume_charge"):
            return bool(self.source_item.consume_charge())
        return False

    def get_active_spell(self):
        sid = self.active_spell_id
        if not sid:
            return None
        from assets.magic import SPELL_CATALOG

        return SPELL_CATALOG.get(sid)


class InventoryStaffWeapon(MeleeWeapon):
    """Runtime `Weapon` adapter for one-handed staves (`Item > Weapon > Staff`).

    Non-magic staves swing physically (`damage_type = "bludgeoning"`). Magic staves map to
    canonical `SPELL_CATALOG` spells: they can grant a passive buff (`passive_spell_id`)
    and/or cast an active spell (`spell_id`) using charges stored on the underlying
    `InventoryItem`. When out of charges, the staff automatically falls back to physical
    melee swings while charges slowly refresh or until recharged at the Grand Merchant Faire.
    """

    def __init__(
        self,
        item_id: str,
        name: str,
        min_dmg: int = 2,
        max_dmg: int = 5,
        reach: float = 2.70,
        cooldown: float = 0.48,
        knockback: float = 3.0,
        *,
        spell_id: str | None = None,
        passive_spell_id: str | None = None,
        max_charges: int = 0,
        charge_regen_seconds: float = 45.0,
        source_item=None,
    ) -> None:
        self._id = item_id
        self._name = name
        self._min_dmg = max(1, int(min_dmg))
        self._max_dmg = max(self._min_dmg, int(max_dmg))
        self._reach = float(reach)
        self._cooldown = float(cooldown)
        self._knockback = float(knockback)
        self.spell_id: str | None = spell_id
        self.passive_spell_id: str | None = passive_spell_id
        self._max_charges: int = max(0, int(max_charges))
        self._fallback_charges: int = self._max_charges
        self.charge_regen_seconds: float = float(charge_regen_seconds)
        self.source_item = source_item

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def category(self) -> str:
        return "magic" if self.can_cast_spell else "melee"

    @property
    def damage_type(self) -> str:
        return "bludgeoning"

    @property
    def min_damage(self) -> int:
        return self._min_dmg

    @property
    def max_damage(self) -> int:
        return self._max_dmg

    @property
    def reach(self) -> float:
        return self._reach

    @property
    def cooldown(self) -> float:
        return self._cooldown

    @property
    def knockback(self) -> float:
        return self._knockback

    @property
    def two_handed(self) -> bool:
        return False

    @property
    def max_charges(self) -> int:
        if self.source_item is not None and int(getattr(self.source_item, "max_charges", 0)) > 0:
            return int(self.source_item.max_charges)
        return self._max_charges

    @property
    def current_charges(self) -> int:
        if self.source_item is not None and int(getattr(self.source_item, "max_charges", 0)) > 0:
            return int(getattr(self.source_item, "charges", 0))
        return self._fallback_charges

    @property
    def active_spell_id(self) -> str | None:
        if self.source_item is not None:
            sid = str(getattr(self.source_item, "spell_id", "") or "")
            if sid:
                return sid
        return self.spell_id

    @property
    def has_active_spell(self) -> bool:
        return bool(self.active_spell_id and self.max_charges > 0)

    @property
    def can_cast_spell(self) -> bool:
        return self.has_active_spell and self.current_charges > 0

    @property
    def cast_on_right_click_only(self) -> bool:
        return False

    def consume_spell_charge(self) -> bool:
        if not self.can_cast_spell:
            return False
        if self.source_item is not None and hasattr(self.source_item, "consume_charge"):
            return bool(self.source_item.consume_charge())
        if self._fallback_charges > 0:
            self._fallback_charges -= 1
            return True
        return False

    def get_active_spell(self):
        sid = self.active_spell_id
        if not sid:
            return None
        from assets.magic import SPELL_CATALOG

        return SPELL_CATALOG.get(sid)

    def get_passive_spell(self):
        if not self.passive_spell_id:
            return None
        from assets.magic import SPELL_CATALOG

        return SPELL_CATALOG.get(self.passive_spell_id)


_SWORD_COMBAT_SPECS: dict[str, tuple[int, int, float, float, float, bool]] = {
    "short_sword": (1, 5, 2.40, 0.42, 3.0, False),
    "twin_daggers": (3, 6, 2.25, 0.34, 2.6, True),
    "whispersteel_twin_dirks": (8, 19, 2.35, 0.33, 2.8, True),
    "eclipse_fang_daggers": (14, 30, 2.35, 0.31, 2.8, True),
    "estoc":       (3, 6, 2.90, THRUST_COOLDOWN, 3.0, False),
    "falchion":    (3, 7, 2.50, 0.48, 3.5, False),
    "tulwar":      (4, 7, 2.60, 0.46, 3.3, False),
    "shamshir":    (4, 8, 2.65, 0.46, 3.3, False),
    "longsword":   (5, 9, 2.90, 0.54, 3.8, False),
    "claymore":    (6, 11, 3.15, 0.62, 4.4, False),
    "zweihander":  (8, 14, 3.45, 0.72, 5.0, True),
    "tundra_gothic_axe": (8, 13, 3.25, 0.70, 5.2, True),
}

_DUAL_WIELD_WEAPON_IDS: frozenset[str] = frozenset({"twin_daggers", "whispersteel_twin_dirks", "eclipse_fang_daggers"})

_STAFF_COMBAT_SPECS: dict[str, tuple[int, int, float, float, float]] = {
    "simple_wooden_staff":      (2, 5, 2.70, 0.48, 3.0),
    "cantors_apprentice_stave": (2, 5, 2.70, 0.56, 3.0),
}

_FOCUS_COMBAT_BY_SUFFIX: tuple[tuple[str, tuple[int, int, float, float, float]], ...] = (
    ("_wand", (1, 3, 2.10, 0.34, 2.0)),            # short, fast, light
    ("_distaff", (2, 5, 2.70, 0.50, 3.0)),
    ("_blasting_rod", (4, 8, 2.80, 0.66, 4.0)),    # heaviest hitter
    ("_rod", (3, 6, 2.60, 0.58, 3.4)),             # divining rod
)


def _focus_combat_spec(item_id: str) -> tuple[int, int, float, float, float]:
    """Melee fallback stats for wands / distaves / divining & blasting rods (default staff stats otherwise)."""
    for suffix, spec in _FOCUS_COMBAT_BY_SUFFIX:
        if item_id.endswith(suffix):
            return spec
    return (2, 5, 2.70, 0.50, 3.0)


# (min_dmg, max_dmg, reach, cooldown, knockback, projectile_speed, two_handed, ammo_type)
_RANGED_COMBAT_SPECS: dict[str, tuple[int, int, float, float, float, float, bool, str]] = {
    "crossbow": (4, 8, 13.5, 0.58, 2.4, 17.0, False, "bolts"),
    "gilded_windlass_crossbow": (9, 22, 14.5, 0.55, 2.8, 19.0, False, "bolts"),
    "catacomb_siege_arbalest": (16, 35, 14.5, 0.52, 2.8, 19.0, False, "bolts"),
    # Slingshot: a caster's fallback — weaker and slower-flying than bows/crossbows, fires Pellets.
    "slingshot": (2, 4, 11.0, 0.52, 1.4, 14.5, False, "pellets"),
}


class InventoryRangedWeapon(RangedWeapon):
    """Runtime `RangedWeapon` adapter constructed from an equipped ranged `InventoryItem`.

    Supports one-handed or two-handed ranged weapons (`Crossbow`, `Bow`, `Slingshot`, etc.)
    requiring 1+ matching `ammo_type` rounds (`'bolts'`, `'arrows'`, `'pellets'`) per shot.
    Unlike `InventoryStaffWeapon`, ranged weapons never fall back to melee swings when depleted.
    """

    def __init__(
        self,
        item_id: str,
        name: str,
        min_dmg: int,
        max_dmg: int,
        *,
        ammo_type: str = "bolts",
        reach: float = 13.5,
        cooldown: float = 0.58,
        knockback: float = 2.4,
        projectile_speed: float = 17.0,
        two_handed: bool = False,
        swing_duration: float = 0.24,
        source_item=None,
    ) -> None:
        self._id = item_id
        self._name = name
        self._min_dmg = max(1, int(min_dmg))
        self._max_dmg = max(self._min_dmg, int(max_dmg))
        self._ammo_type = (ammo_type or "bolts").strip().lower()
        self._reach = float(reach)
        self._cooldown = round(float(cooldown), 3)
        self._knockback = float(knockback)
        self._projectile_speed = float(projectile_speed)
        self._two_handed = bool(two_handed)
        self._swing_duration = float(swing_duration)
        self.source_item = source_item

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def ammo_type(self) -> str:
        return self._ammo_type

    @property
    def min_damage(self) -> int:
        return self._min_dmg

    @property
    def max_damage(self) -> int:
        return self._max_dmg

    @property
    def reach(self) -> float:
        return self._reach

    @property
    def swing_duration(self) -> float:
        return self._swing_duration

    @property
    def cooldown(self) -> float:
        return self._cooldown

    @property
    def knockback(self) -> float:
        return self._knockback

    @property
    def projectile_speed(self) -> float:
        return self._projectile_speed

    @property
    def two_handed(self) -> bool:
        return self._two_handed


def weapon_from_inventory_item(item) -> Weapon:
    """Resolve an equipped `InventoryItem` into a `Weapon` instance for `CombatController`."""
    if item is None:
        return ShortSword()
    item_id = str(getattr(item, "item_id", "") or "")
    if item_id == "short_sword":
        return ShortSword()
    spec = _SWORD_COMBAT_SPECS.get(item_id)
    if spec is not None:
        mn, mx, rch, cd, kb, two_h = spec
        r_mn = int(getattr(item, "rolled_min_damage", 0))
        r_mx = int(getattr(item, "rolled_max_damage", 0))
        if r_mn > 0 and r_mx >= r_mn:
            mn, mx = r_mn, r_mx
        is_dw = item_id in _DUAL_WIELD_WEAPON_IDS
        is_fin = is_dw or any(tok in item_id for tok in ("dagger", "estoc", "rapier", "shamshir", "seax"))
        sw_dur = 0.22 if is_dw else None
        wpn = InventorySwordWeapon(
            item_id,
            str(getattr(item, "name", item_id)),
            mn,
            mx,
            rch,
            cd,
            kb,
            two_handed=two_h,
            dual_wield=is_dw,
            swing_duration=sw_dur,
            thrusting=is_thrusting_item(item_id, item),
            finesse=is_fin,
        )
        wpn.elemental_edges = parse_elemental_edges(getattr(item, "stats", None))
        return wpn
    sub = str(getattr(item, "subtype", "") or "").lower().strip()
    if sub in ("sword", "dagger"):
        r_mn = int(getattr(item, "rolled_min_damage", 0))
        r_mx = int(getattr(item, "rolled_max_damage", 0))
        two_h = False
        is_dw = False
        rch, cd, kb = (2.25, 0.34, 2.6) if sub == "dagger" else (2.75, 0.48, 3.5)
        try:
            from assets.items import get_item

            cat = get_item(item_id)
            if cat is not None:
                is_dw = bool(getattr(cat, "is_dual_wield", False))
                two_h = bool(getattr(cat, "is_two_handed", False))
                rch = float(getattr(cat, "reach", rch))
                cd = float(getattr(cat, "cooldown", cd))
                kb = float(getattr(cat, "knockback", kb))
                if r_mn <= 0:  # un-rolled catalog sword (Common): use its fixed damage
                    r_mn = int(getattr(cat, "min_damage", 0) or 0)
                    r_mx = int(getattr(cat, "max_damage", 0) or 0)
        except Exception:
            pass
        r_mn = r_mn or 4
        r_mx = max(r_mn, r_mx or 8)
        is_fin = (sub == "dagger") or is_dw or any(tok in item_id for tok in ("dagger", "estoc", "rapier", "shamshir", "seax"))
        try:
            from core.item_requirements import get_item_requirements

            reqs = get_item_requirements(item).stat_requirements()
            if "dexterity" in reqs and "strength" not in reqs:
                is_fin = True
        except Exception:
            pass
        wpn = InventorySwordWeapon(
            item_id,
            str(getattr(item, "name", item_id)),
            r_mn,
            r_mx,
            rch,
            cd,
            kb,
            two_handed=two_h,
            dual_wield=is_dw,
            swing_duration=0.22 if is_dw else None,
            thrusting=is_thrusting_item(item_id, item),
            finesse=is_fin,
        )
        wpn.elemental_edges = parse_elemental_edges(getattr(item, "stats", None))
        return wpn
    if sub == "mace":
        mn, mx = 3, 7
        rch, cd, kb = 2.55, 0.50, 4.0
        two_h = False
        try:
            from assets.items import get_item
            from core.inventory import is_two_handed_item

            cat = get_item(item_id)
            if cat is not None:
                mn = int(getattr(cat, "min_damage", mn))
                mx = int(getattr(cat, "max_damage", mx))
                rch = float(getattr(cat, "reach", rch))
                cd = float(getattr(cat, "cooldown", cd))
                kb = float(getattr(cat, "knockback", kb))
                two_h = bool(getattr(cat, "is_two_handed", False))
            elif is_two_handed_item(item):
                two_h = True
        except Exception:
            pass
        r_mn = int(getattr(item, "rolled_min_damage", 0))
        r_mx = int(getattr(item, "rolled_max_damage", 0))
        if r_mn > 0 and r_mx >= r_mn:
            mn, mx = r_mn, r_mx
        return InventoryMaceWeapon(
            item_id,
            str(getattr(item, "name", item_id)),
            mn,
            mx,
            rch,
            cd,
            kb,
            two_handed=two_h,
            source_item=item,
        )
    if item_id in _RANGED_COMBAT_SPECS or sub in ("crossbow", "bow", "slingshot", "ranged"):
        default_ammo = "arrows" if sub == "bow" else ("pellets" if sub == "slingshot" else "bolts")
        default_2h = sub == "bow"
        mn, mx, rch, cd, kb, pspd, two_h, ammo_t = _RANGED_COMBAT_SPECS.get(
            item_id,
            (4, 8, 13.5, 0.58, 2.4, 17.0, default_2h, default_ammo),
        )
        try:
            from assets.items import get_item
            from core.inventory import is_two_handed_item

            cat = get_item(item_id)
            if cat is not None:
                mn = int(getattr(cat, "min_damage", mn))
                mx = int(getattr(cat, "max_damage", mx))
                rch = float(getattr(cat, "reach", rch))
                cd = float(getattr(cat, "cooldown", cd))
                kb = float(getattr(cat, "knockback", kb))
                pspd = float(getattr(cat, "projectile_speed", pspd))
                two_h = bool(getattr(cat, "is_two_handed", two_h))
                ammo_t = str(getattr(cat, "ammo_type", ammo_t) or ammo_t)
            elif is_two_handed_item(item):
                two_h = True
        except Exception:
            pass
        if getattr(item, "ammo_type", ""):
            ammo_t = str(item.ammo_type)
        r_mn = int(getattr(item, "rolled_min_damage", 0))
        r_mx = int(getattr(item, "rolled_max_damage", 0))
        if r_mn > 0 and r_mx >= r_mn:
            mn, mx = r_mn, r_mx
        return InventoryRangedWeapon(
            item_id=item_id,
            name=str(getattr(item, "name", item_id)),
            min_dmg=mn,
            max_dmg=mx,
            ammo_type=ammo_t,
            reach=rch,
            cooldown=cd,
            knockback=kb,
            projectile_speed=pspd,
            two_handed=two_h,
            source_item=item,
        )
    if item_id in _STAFF_COMBAT_SPECS or sub == "staff":
        mn, mx, rch, cd, kb = _STAFF_COMBAT_SPECS.get(item_id) or _focus_combat_spec(item_id)
        spell_id = str(getattr(item, "spell_id", "") or "") or None
        passive_spell_id = None
        max_charges = int(getattr(item, "max_charges", 0))
        regen_s = 45.0
        try:
            from assets.items import get_item

            cat = get_item(item_id)
            if cat is not None:
                if not spell_id:
                    spell_id = getattr(cat, "spell_id", None)
                passive_spell_id = getattr(cat, "passive_spell_id", None)
                if max_charges <= 0:
                    max_charges = int(getattr(cat, "max_charges", 0))
                regen_s = float(getattr(cat, "charge_regen_seconds", 45.0))
        except Exception:
            pass
        return InventoryStaffWeapon(
            item_id=item_id,
            name=str(getattr(item, "name", item_id)),
            min_dmg=mn,
            max_dmg=mx,
            reach=rch,
            cooldown=cd,
            knockback=kb,
            spell_id=spell_id,
            passive_spell_id=passive_spell_id,
            max_charges=max_charges,
            charge_regen_seconds=regen_s,
            source_item=item,
        )
    if item_id in WEAPON_CATALOG:
        return WEAPON_CATALOG[item_id]
    return ShortSword()
