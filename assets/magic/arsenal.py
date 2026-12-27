"""Data-driven spell lines: the Frost / Earth / Shadow / Arcane damage sets and the support spells.

Each element follows the fire formula (`assets/magic/spells.py`): an instant bolt, an instant bursting missile, a
field and a wall of ground that hurt only while a body stands in them. Support spells carry a `support` tag that
`CombatController._cast_support_spell` dispatches on; `player_only` keeps one out of Fennick's grimoire.
Imported at the bottom half of `spells.py`, so only names defined above that import are available here.
"""
from __future__ import annotations

import math

from assets.magic.spells import (
    SPELL_ELEMENT_OVERRIDES,
    ArchmageFlameField,
    MagicAttack,
    MagicBolt,
    MagicProjectile,
    RestorativeSpell,
    SpellRank,
    WardSpell,
)

RGB = tuple[int, int, int]
_A, _D, _M, _W = SpellRank.APPRENTICE, SpellRank.ADEPT, SpellRank.ARCHMAGE, SpellRank.WIZARD


class _Spec:
    """Mixin: identity, rank, look and lore come from constructor arguments."""

    def _spec(self, sid: str, name: str, rank: SpellRank, color: RGB, core: RGB, description: str,
              casters: tuple[str, ...] = ()) -> None:
        self._sid, self._name, self._rank = sid, name, rank
        self._color, self._core, self._description, self._casters = color, core, description, casters

    id = property(lambda self: self._sid)
    name = property(lambda self: self._name)
    rank = property(lambda self: self._rank)
    color_rgb = property(lambda self: self._color)
    core_rgb = property(lambda self: self._core)
    description = property(lambda self: self._description)
    casters = property(lambda self: self._casters)


# ---------------------------------------------------------------- damage lines
class ElementBolt(_Spec, MagicBolt):
    """Instant single-target bolt; `drain` returns the damage dealt to the caster as health."""

    def __init__(self, *spec, damage_type: str, damage: tuple[int, int], charges: int = 6, cooldown: float = 2.0,
                 speed: float = 11.0, drain: bool = False, casters: tuple[str, ...] = ()) -> None:
        self._spec(*spec, casters=casters)
        self._damage_type, self._damage, self._charges = damage_type, damage, charges
        self._cooldown, self._speed, self.drain = cooldown, speed, drain
        self.player_only = drain

    damage_type = property(lambda self: self._damage_type)
    min_damage = property(lambda self: self._damage[0])
    max_damage = property(lambda self: self._damage[1])
    max_uses = property(lambda self: self._charges)
    cooldown = property(lambda self: self._cooldown)
    projectile_speed = property(lambda self: self._speed)

    def cast(self, owner_id, owner_name, origin, target, seq=1, rng=None) -> list[MagicProjectile]:
        bolts = super().cast(owner_id, owner_name, origin, target, seq, rng)
        for bolt in bolts:
            self.arm(bolt)
        return bolts

    def arm(self, bolt: MagicProjectile) -> None:
        bolt.drain = self.drain


class ElementBurst(ElementBolt):
    """Instant missile that also hurts whatever is crowded beside its target."""

    SPLASH_DAMAGE = 2
    zone_radius = property(lambda self: 2.0)
    projectile_radius = property(lambda self: 0.40)

    def arm(self, bolt: MagicProjectile) -> None:
        bolt.is_explosive = True
        bolt.splash_radius = self.zone_radius
        bolt.splash_damage = self.SPLASH_DAMAGE


class ElementField(_Spec, ArchmageFlameField):
    """Circle of hostile ground."""

    def __init__(self, *spec, damage_type: str, casters: tuple[str, ...] = (),
                 warmup: float = 0.0, aura_style: str = "flame_field") -> None:
        self._spec(*spec, casters=casters)
        self._damage_type = damage_type
        self._warmup = float(warmup)
        self._aura_style = aura_style

    damage_type = property(lambda self: self._damage_type)
    warmup = property(lambda self: self._warmup)
    aura_style = property(lambda self: self._aura_style)

    def spawn_hazard(self, owner_id, owner_name, target, seq=1, rng=None, *, origin=None):
        hazard = super().spawn_hazard(owner_id, owner_name, target, seq, rng, origin=origin)
        hazard.warmup = self._warmup
        return hazard


class ElementWall(ElementField):
    """Wall raised across the caster's line of sight (same footprint as Wizard's Flame Wall)."""

    HALF_LENGTH = 3.5
    HALF_WIDTH = 0.7
    min_damage = property(lambda self: 4)
    max_damage = property(lambda self: 4)
    cooldown = property(lambda self: 10.0)
    zone_radius = property(lambda self: self.HALF_LENGTH)
    buff_duration = property(lambda self: 14.0)
    max_uses = property(lambda self: 2)
    aura_style = property(lambda self: "flame_wall")
    target_monsters = property(lambda self: ("ogre",))

    def spawn_hazard(self, owner_id, owner_name, target, seq=1, rng=None, *, origin=None):
        from assets.magic.spells import WizardFlameWall

        return WizardFlameWall.shape(super().spawn_hazard(owner_id, owner_name, target, seq, rng), target, origin)


class ShieldWall(ElementWall):
    """A standing barrier just in front of the caster: harmless, but hostile missiles and spells stop at it."""

    STAND_OFF = 2.5
    min_damage = property(lambda self: 0)
    max_damage = property(lambda self: 0)
    aura_style = property(lambda self: "ward_wall")

    def spawn_hazard(self, owner_id, owner_name, target, seq=1, rng=None, *, origin=None):
        if origin is not None:
            dx, dz = target[0] - origin[0], target[2] - origin[2]
            dist = math.hypot(dx, dz) or 1.0
            reach = min(self.STAND_OFF, dist)
            target = (origin[0] + dx / dist * reach, origin[1], origin[2] + dz / dist * reach)
        hazard = super().spawn_hazard(owner_id, owner_name, target, seq, rng, origin=origin)
        hazard.blocks, hazard.damage = True, 0
        return hazard


def _element_line(damage_type, color, core, bolt, burst, field, wall, wall_class=ElementWall,
                  field_warmup: float = 0.0, field_aura_style: str = "flame_field") -> list[MagicAttack]:
    """Each argument is `(id, name, description, casters)`; `None` skips a rank that already exists."""
    out: list[MagicAttack] = []
    if bolt:
        out.append(ElementBolt(bolt[0], bolt[1], _A, color, core, bolt[2], damage_type=damage_type, damage=(1, 2),
                               casters=bolt[3]))
    out.append(ElementBurst(burst[0], burst[1], _D, color, core, burst[2], damage_type=damage_type, damage=(4, 6),
                            charges=5, cooldown=2.8, speed=10.0, casters=burst[3]))
    out.append(ElementField(field[0], field[1], _M, color, core, field[2], damage_type=damage_type, casters=field[3],
                            warmup=field_warmup, aura_style=field_aura_style))
    out.append(wall_class(wall[0], wall[1], _W, color, core, wall[2], damage_type=damage_type))
    return out


ELEMENT_LINES: list[MagicAttack] = [
    *_element_line(
        "frost", (70, 160, 236), (224, 248, 255),
        ("apprentice_ice_shard", "Apprentice's Ice Shard", "Flings a needle of hard ice that strikes at once.", ("sea_hag",)),
        ("adept_frost_burst", "Adept's Frost Burst", "Hurls a ball of packed frost that shatters over the target and its neighbours.", ("yeti",)),
        ("archmage_frost_field", "Archmage's Frost Field", "Glazes a broad circle in killing cold that bites anyone standing there.", ("yeti_patriarch",)),
        ("wizard_ice_wall", "Wizard's Ice Wall", "Raises a long rampart of jagged ice that cuts every foe standing within it.", ()),
    ),
    *_element_line(
        "earth", (146, 104, 58), (232, 204, 144),
        ("apprentice_stone_shard", "Apprentice's Stone Shard", "Snaps a chip of flint at the target.", ("petrified_golem", "petrified_titan")),
        ("adept_boulder", "Adept's Boulder", "Heaves a boulder that breaks apart on impact, pelting anything beside the target.", ("petrified_golem", "petrified_titan")),
        ("archmage_quake", "Archmage's Quake", "Shakes a broad circle of ground so hard that it batters anyone standing there.", ("runeforge_sentinel", "anvil_warden")),
        ("wizard_spike_wall", "Wizard's Spike Wall", "Drives a long row of stone spikes up through the ground.", ()),
    ),
    *_element_line(
        "shadow", (88, 40, 132), (184, 140, 240),
        ("apprentice_shadow_bolt", "Apprentice's Shadow Bolt", "Looses a dart of cold darkness.", ("lich",)),
        ("adept_shadow_burst", "Adept's Shadow Burst", "Lobs a knot of darkness that bursts over the target and its neighbours.", ("lich", "profaned_seraph")),
        ("archmage_umbral_field", "Archmage's Umbral Field", "Pools hungry shadow over a broad circle of ground.", ("dread_skull", "last_dweller")),
        ("wizard_shadow_wall", "Wizard's Shadow Wall", "Draws up a long curtain of darkness that gnaws whoever stands inside it.", ()),
        field_warmup=0.9,
        field_aura_style="umbral_field",
    ),
    *_element_line(
        "magic", (168, 92, 255), (242, 224, 255),
        None,  # Apprentice's and Adept's Magic Bolt already are the arcane bolts
        ("adept_arcane_burst", "Adept's Arcane Burst", "Throws a sphere of raw force that detonates over the target.", ("arch_tesseract",)),
        ("archmage_arcane_field", "Archmage's Arcane Field", "Charges a broad circle of ground with crackling raw magic.", ("machine_elf",)),
        ("wizard_arcane_wall", "Wizard's Arcane Wall",
         "Raises a standing shield of raw magic in front of you. It harms nothing, but hostile missiles and spells "
         "cannot pass it.", ()),
        wall_class=ShieldWall,
    ),
]


# ---------------------------------------------------------------- healing
class PowerHeal(_Spec, RestorativeSpell):
    """Instant heal. `support` "heal_party" mends everyone nearby, "heal_chain" leaps between the most hurt."""

    player_only = True
    effect_type = property(lambda self: "healing")
    healing_min = property(lambda self: self._healing[0])
    healing_max = property(lambda self: self._healing[1])
    cast_range = property(lambda self: 16.0)
    cooldown = property(lambda self: self._cooldown)
    max_uses = property(lambda self: self._charges)
    target_type = property(lambda self: "all_allies" if self.support else "self_or_allies")

    def __init__(self, *spec, healing: tuple[int, int], charges: int, cooldown: float, support: str = "",
                 jumps: tuple[float, ...] = ()) -> None:
        self._spec(*spec)
        self._healing, self._charges, self._cooldown = healing, charges, cooldown
        self.support, self.jumps = support, jumps


_HEAL_RGB, _HEAL_CORE = (56, 144, 255), (190, 232, 255)
HEALS: list[MagicAttack] = [
    PowerHeal("adept_heal", "Adept's Heal", _D, _HEAL_RGB, _HEAL_CORE, "Pours strong restorative light into one friend.",
              healing=(10, 14), charges=4, cooldown=6.0),
    PowerHeal("archmage_heal", "Archmage's Heal", _M, _HEAL_RGB, _HEAL_CORE, "Closes even grievous wounds in a single breath.",
              healing=(22, 28), charges=2, cooldown=8.0),
    PowerHeal("adept_healing_circle", "Adept's Healing Circle", _D, _HEAL_RGB, _HEAL_CORE,
              "Washes you and every companion nearby in mending light.", healing=(5, 8), charges=3, cooldown=10.0,
              support="heal_party"),
    PowerHeal("archmage_chain_heal", "Archmage's Chain Heal", _M, _HEAL_RGB, _HEAL_CORE,
              "A leaping arc of light that mends the three most wounded of your party, weaker with each leap.",
              healing=(14, 18), charges=3, cooldown=8.0, support="heal_chain", jumps=(1.0, 0.7, 0.5)),
]

LIFE_DRAIN = ElementBolt(
    "adept_life_drain", "Adept's Life Drain", _D, (150, 30, 70), (255, 150, 180),
    "Tears vitality from a foe and feeds it to the caster.", damage_type="shadow", damage=(3, 5), charges=4,
    cooldown=3.0, drain=True,
)


# ---------------------------------------------------------------- protection, movement and utility
class SupportSpell(_Spec, MagicAttack):
    """Barrier, Stoneskin, Blink, Leap, Water Walking, Invisibility and Detect."""

    player_only = True
    school = property(lambda self: "buff")
    effect_type = property(lambda self: "buff" if self.duration else "utility")
    target_type = property(lambda self: self._target)
    min_damage = property(lambda self: 0)
    max_damage = property(lambda self: 0)
    projectile_speed = property(lambda self: 0.0)
    cast_range = property(lambda self: 14.0)
    cooldown = property(lambda self: self._cooldown)
    max_uses = property(lambda self: self._charges)
    buff_duration = property(lambda self: self.duration)
    persistent_fx = property(lambda self: bool(self.duration))
    aura_style = property(lambda self: "rising_rings")

    def __init__(self, *spec, support: str, target: str = "self", duration: float = 0.0, charges: int = 4,
                 cooldown: float = 8.0, element: str = "arcane", barrier_hp: int = 0, physical_reduction: int = 0,
                 reach: float = 0.0) -> None:
        self._spec(*spec)
        self.support, self._target, self.duration = support, target, duration
        self._charges, self._cooldown, self.reach = charges, cooldown, reach
        self.barrier_hp, self.physical_reduction = barrier_hp, physical_reduction
        self.invisible = support == "invisibility"
        self.water_walk = support == "water_walk"
        SPELL_ELEMENT_OVERRIDES[self.id] = element

    def cast(self, owner_id, owner_name, origin, target, seq=1, rng=None) -> list[MagicProjectile]:
        return []


UTILITY: list[MagicAttack] = [
    SupportSpell("adept_barrier", "Adept's Barrier", _D, (90, 190, 220), (220, 250, 255),
                 "Wraps a friend in a shell of force that soaks the next 10 damage.", support="barrier",
                 target="self_or_allies", duration=60.0, charges=3, barrier_hp=10),
    SupportSpell("archmage_barrier", "Archmage's Barrier", _M, (60, 160, 240), (225, 245, 255),
                 "A far thicker shell of force that soaks the next 24 damage.", support="barrier",
                 target="self_or_allies", duration=90.0, charges=2, cooldown=10.0, barrier_hp=24),
    SupportSpell("adept_stoneskin", "Adept's Stoneskin", _D, (132, 120, 104), (222, 212, 190),
                 "Hardens the skin like granite, taking 2 off every physical blow.", support="stoneskin",
                 target="self_or_allies", duration=120.0, charges=3, element="earth", physical_reduction=2),
    SupportSpell("adept_blink", "Adept's Blink", _D, (120, 90, 255), (215, 205, 255),
                 "Steps instantly a short way in the direction you face, phasing through iron grates but stopping at solid walls.", support="blink",
                 charges=4, cooldown=4.0, reach=7.0),
    SupportSpell("adept_leap", "Adept's Leap", _D, (90, 170, 120), (205, 245, 215),
                 "Launches you in a long arc forward, able to reach up onto ledges.", support="leap",
                 charges=4, cooldown=5.0, element="nature", reach=10.0),
    SupportSpell("apprentice_water_walking", "Apprentice's Water Walking", _A, (60, 150, 230), (200, 235, 255),
                 "Lets you or an ally stride across water without sinking or slowing.", support="water_walk",
                 target="self_or_allies", duration=180.0, charges=3, element="water"),
    SupportSpell("adept_invisibility", "Adept's Invisibility", _D, (150, 150, 190), (235, 235, 255),
                 "Fades you from sight until you attack or cast.", support="invisibility", duration=20.0,
                 charges=2, cooldown=20.0),
    SupportSpell("apprentice_detect", "Apprentice's Detect", _A, (220, 190, 80), (255, 240, 180),
                 "Reveals trapped and locked chests and counts the foes lurking nearby.", support="detect",
                 charges=6, cooldown=6.0, element="holy", reach=24.0),
]


# ---------------------------------------------------------------- wards
class ElementWard(_Spec, WardSpell):
    def __init__(self, *spec, element: str, duration: float) -> None:
        self._spec(*spec)
        self._element, self._duration = element, duration
        SPELL_ELEMENT_OVERRIDES[self.id] = element

    ward_element = property(lambda self: self._element.title())
    buff_duration = property(lambda self: self._duration)


def _wards() -> list[MagicAttack]:
    out: list[MagicAttack] = []
    ranks = ((_A, "Apprentice", 300.0, "a ring"), (_D, "Adept", 600.0, "twin rings"), (_M, "Archmage", 600.0, "three rings"))
    for element, color, core in (("lightning", (232, 196, 40), (255, 244, 170)), ("nature", (60, 164, 76), (190, 244, 170)),
                                 ("holy", (240, 214, 130), (255, 250, 222))):
        for rank, label, duration, rings in ranks:
            out.append(ElementWard(
                f"{rank.id}_ward_{element}", f"{label}'s Ward: {element.title()}", rank, color, core,
                f"Raises {rings} of warding power against {element}.", element=element, duration=duration,
            ))
    return out


ARSENAL: dict[str, MagicAttack] = {s.id: s for s in (*ELEMENT_LINES, *HEALS, LIFE_DRAIN, *UTILITY, *_wards())}
