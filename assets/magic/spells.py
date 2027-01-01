"""Engine-agnostic Magic Attacks, MagicProjectiles, and per-spell charge tracking (`SpellSlot`).

Add new spells (Fireball, FrostBolt, ArcaneSpread) by subclassing `MagicAttack`
and registering an instance in `MAGIC_CATALOG`.
"""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum

from core.elements import Element, element_of


class SpellRank(Enum):
    """Canonical spell rank hierarchy: Apprentice < Adept < Archmage < Wizard."""

    APPRENTICE = ("apprentice", "Apprentice", 1)
    ADEPT = ("adept", "Adept", 2)
    ARCHMAGE = ("archmage", "Archmage", 3)
    WIZARD = ("wizard", "Wizard", 4)

    @property
    def id(self) -> str:
        return self.value[0]

    @property
    def label(self) -> str:
        return self.value[1]

    @property
    def tier(self) -> int:
        return self.value[2]


SPELL_RANKS: tuple[SpellRank, ...] = (
    SpellRank.APPRENTICE,
    SpellRank.ADEPT,
    SpellRank.ARCHMAGE,
    SpellRank.WIZARD,
)


@dataclass
class MagicProjectile:
    """In-flight magical projectile spawned by a `MagicAttack`."""

    projectile_id: str
    spell_id: str
    owner_id: str
    owner_name: str
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    damage: int = 1
    damage_type: str = "magic"
    radius: float = 0.28
    age: float = 0.0
    max_age: float = 2.6
    alive: bool = True
    from_player: bool = False
    gravity: float = 0.0
    splash_radius: float = 0.0
    splash_damage: int = 0  # >0: bystanders in `splash_radius` take this much instead of `damage`, also on a direct hit
    is_explosive: bool = False
    homing_speed: float = 0.0
    homing_target_id: str = ""  # party member an enemy orb chases ("" = the player)
    current_hp_pct: float = 0.0
    dissipate_fx: bool = False
    is_magical: bool = True
    drain: bool = False  # the caster heals by the damage a direct hit deals


@dataclass
class GroundHazard:
    """Persistent ground zone spawned by a ground-hazard spell (e.g. Adept's Void)."""

    hazard_id: str
    spell_id: str
    owner_id: str
    owner_name: str
    x: float
    y: float
    z: float
    radius: float = 2.4
    damage: int = 2
    damage_type: str = "shadow"
    tick_interval: float = 1.0
    warmup: float = 0.0  # seconds after spawn before the hazard begins ticking damage
    age: float = 0.0
    max_age: float = 10.0
    alive: bool = True
    player_tick_timer: float = 0.0
    ally_tick_timer: float = 0.0  # separate tick clock for party allies standing in an enemy hazard
    from_player: bool = False
    color_rgb: tuple[int, int, int] = (14, 10, 22)
    core_rgb: tuple[int, int, int] = (106, 54, 178)
    # A wall is a strip centred on (x, z) running along `yaw_deg` (0 = +Z); `half_length` 0 means a `radius` circle.
    half_length: float = 0.0
    half_width: float = 0.0
    yaw_deg: float = 0.0
    victim_timers: dict[str, float] = field(default_factory=dict)  # walls tick each victim on its own clock
    blocks: bool = False  # a shield wall: deals nothing, stops hostile missiles and spells crossing it

    def crosses(self, x0: float, z0: float, x1: float, z1: float) -> bool:
        """True when the segment (x0, z0)-(x1, z1) passes through a wall's strip."""
        rad = math.radians(self.yaw_deg)
        sin, cos = math.sin(rad), math.cos(rad)
        t_in, t_out = 0.0, 1.0
        for axis_x, axis_z, half in ((sin, cos, self.half_length), (cos, -sin, self.half_width)):
            start = (x0 - self.x) * axis_x + (z0 - self.z) * axis_z
            delta = (x1 - x0) * axis_x + (z1 - z0) * axis_z
            if abs(delta) < 1e-9:
                if abs(start) > half:
                    return False
                continue
            near, far = sorted(((-half - start) / delta, (half - start) / delta))
            t_in, t_out = max(t_in, near), min(t_out, far)
        return t_in <= t_out

    def covers(self, x: float, z: float, pad: float = 0.0) -> bool:
        """True when a body of radius `pad` at (x, z) is standing in the zone."""
        dx, dz = x - self.x, z - self.z
        if self.half_length <= 0.0:
            return math.hypot(dx, dz) <= self.radius + pad
        rad = math.radians(self.yaw_deg)
        along = dx * math.sin(rad) + dz * math.cos(rad)
        across = dx * math.cos(rad) - dz * math.sin(rad)
        return abs(along) <= self.half_length + pad and abs(across) <= self.half_width + pad


@dataclass
class ChanneledBeam:
    """Persistent channeled tether between a stationary caster and the player (e.g. Archmage's Chain Lightning)."""

    beam_id: str
    spell_id: str
    owner_id: str
    owner_name: str
    ox: float
    oy: float
    oz: float
    tx: float
    ty: float
    tz: float
    min_damage: int = 3
    max_damage: int = 4
    damage_type: str = "lightning"
    tick_interval: float = 1.0
    age: float = 0.0
    max_age: float = 5.0
    max_range: float = 17.5
    breaks_on_los: bool = True
    alive: bool = True
    tick_timer: float = 0.0
    target_ally_id: str | None = None  # set when the caster chose a party ally (merc/companion/summon) over the player
    color_rgb: tuple[int, int, int] = (255, 232, 58)
    core_rgb: tuple[int, int, int] = (255, 254, 214)
    from_player: bool = False  # player-cast tether: damages the monster `target_id` instead of the party
    target_id: str | None = None
    max_chain_targets: int = 3
    chain_range: float = 6.5
    chain_points: list[tuple[float, float, float]] = field(default_factory=list)
    chain_target_ids: list[str] = field(default_factory=list)


# Elements for spells whose `damage_type` does not already name one (buffs, wards, summons, utility, time magic).
# Damaging spells derive theirs from `damage_type` (Tidal=water, Holy/Smite=holy, Void/Entropic Decay=shadow,
# Chain Lightning/Nova/Adept's Bolt=lightning, Spore Bolt=nature, plain Magic Bolt=arcane).
SPELL_ELEMENT_OVERRIDES: dict[str, str] = {
    "apprentice_ward_fire": "fire", "adept_ward_fire": "fire", "archmage_ward_fire": "fire",
    "apprentice_ward_water": "water", "adept_ward_water": "water", "archmage_ward_water": "water",
    "apprentice_ward_shadow": "shadow", "adept_ward_shadow": "shadow", "archmage_ward_shadow": "shadow",
    "apprentice_heal": "holy", "apprentice_bless": "holy", "adept_fervor": "holy",
    "apprentice_regen": "nature",
    "apprentice_candlelight": "holy",
    "adept_illuminate": "holy",
    "adept_enrage": "fire", "archmage_enrage": "fire",
    "apprentice_haste": "time", "archmage_haste": "time", "adept_slow": "time",
    "archmage_stop": "time", "wizard_unwind": "time", "wizard_portal": "arcane",
    "apprentice_summon_skeleton": "shadow", "apprentice_summon_zombie": "shadow",
    "archmage_summon_fiend": "shadow", "adept_summon_bear": "nature",
    "archmage_totem_flame": "fire",
    "wizard_summon_undead_cleric": "holy",
    "adept_hex_of_frailty": "shadow", "adept_dread": "shadow", "archmage_silence": "arcane",
    "adept_lullaby": "nature", "archmage_charm": "arcane", "apprentice_dispel": "holy",
}


class MagicAttack(ABC):
    """Abstract base class for magical attacks (distinct from physical `Weapon`s, with usage limits)."""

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
    def damage_type(self) -> str:
        return "magic"

    @property
    def element(self) -> str:
        """Magic element (`core.elements.Element` value): explicit override, else derived from `damage_type`."""
        override = SPELL_ELEMENT_OVERRIDES.get(self.id)
        if override:
            return override
        return (element_of(self.damage_type) or Element.ARCANE).value

    @property
    def cast_range(self) -> float:
        return 12.5

    @property
    def cooldown(self) -> float:
        return 1.95

    @property
    def projectile_speed(self) -> float:
        return 9.5

    @property
    def projectile_radius(self) -> float:
        return 0.28

    @property
    def max_age(self) -> float:
        return 2.6

    @property
    def max_uses(self) -> int:
        """Per-spell charge capacity before requiring recharge or rest."""
        return 6

    @property
    def recharge_seconds(self) -> float | None:
        """Seconds to recover 1 charge when below `max_uses`, or `None` for non-recharging charges."""
        return 10.0

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def school(self) -> str:
        """Broad spell category: 'projectile' | 'buff' | 'restorative'."""
        return "projectile"

    @property
    def effect_type(self) -> str:
        """Primary combat role: 'damage' | 'buff' | 'healing' | 'regen'."""
        return "damage"

    @property
    def is_restorative(self) -> bool:
        """True for healing, regeneration, and allied blessing/buff spells (never hostile debuffs or unwind)."""
        if not getattr(self, "is_beneficial", True) or self.effect_type in ("debuff", "unwind", "portal"):
            return False
        return self.school in ("restorative", "buff") or self.effect_type in ("healing", "regen", "buff")

    @property
    def healing_min(self) -> int:
        return 0

    @property
    def healing_max(self) -> int:
        return 0

    @property
    def regen_tick_hp(self) -> int:
        return 0

    @property
    def regen_tick_interval(self) -> float:
        return 0.0

    @property
    def buff_duration(self) -> float:
        return 0.0

    @property
    def cast_fx_duration(self) -> float:
        """Seconds that cast-time bars animate around caster/target for instant restorative spells."""
        return 1.6

    @property
    def persistent_fx(self) -> bool:
        """True when the spell's visual aura persistently animates on the target for `buff_duration`."""
        return False

    @property
    def damage_bonus(self) -> int:
        return 0

    @property
    def speed_multiplier(self) -> float:
        return 1.0

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (168, 92, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (242, 224, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        """Monster species_ids that cast this spell, ordered by first implementation."""
        return ()

    @property
    def target_type(self) -> str:
        """Who this spell affects: 'enemy' | 'allies' | 'self' | 'self_or_allies'."""
        return "enemy"

    @property
    def target_monsters(self) -> tuple[str, ...]:
        """Monster species_ids typically targeted by ally-only buff spells (for wiki showcase)."""
        return ()

    @property
    def wiki_showcase_mode(self) -> str:
        """How the wiki 3D viewer frames this spell: 'caster' | 'target' | 'summon' | 'lock'."""
        if self.target_type == "lock":
            return "lock"
        if self.effect_type == "summon" and getattr(self, "summon_species", ""):
            return "summon"
        if (
            self.target_type in ("allies", "all_allies", "self_or_allies", "any")
            or self.effect_type in ("unwind", "portal")
            or bool(self.target_monsters)
        ):
            return "target"
        return "caster"

    @property
    def description(self) -> str:
        return ""

    def roll_damage(self, rng: random.Random | None = None) -> int:
        r = rng or random
        return r.randint(self.min_damage, self.max_damage)

    def roll_healing(self, rng: random.Random | None = None) -> int:
        if self.healing_max <= 0:
            return 0
        r = rng or random
        return r.randint(self.healing_min, self.healing_max)

    def can_cast_on(
        self,
        caster_faction: str,
        target_faction: str,
        *,
        is_manual_player: bool = False,
    ) -> bool:
        """Determine whether `caster_faction` may cast this spell on `target_faction`.

        Restorative/buff spells can technically affect anyone (monster or explorer),
        but AI monsters only cast them on monsters and NPC explorers/friendly NPCs
        never cast them on monsters. Manual player casts are always allowed.
        """
        cf = caster_faction.lower().strip()
        tf = target_faction.lower().strip()
        if self.is_restorative:
            if is_manual_player:
                return True
            if cf == "monster":
                return tf == "monster"
            # Explorer / friendly NPC AI never casts restorative spells on monsters
            return tf != "monster"
        if is_manual_player:
            return True
        return cf != tf

    @abstractmethod
    def cast(
        self,
        owner_id: str,
        owner_name: str,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        seq: int = 1,
        rng: random.Random | None = None,
    ) -> list[MagicProjectile]:
        """Spawn one or more `MagicProjectile`s aimed from `origin` toward `target`."""
        ...


class MagicBolt(MagicAttack):
    """Focused arcane bolt: single-target magic projectile with 6 per-spell charges."""

    @property
    def id(self) -> str:
        return "magic_bolt"

    @property
    def name(self) -> str:
        return "Apprentice's Magic Bolt"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 1

    @property
    def max_uses(self) -> int:
        return 6

    @property
    def recharge_seconds(self) -> float | None:
        return 10.0

    @property
    def casters(self) -> tuple[str, ...]:
        return ("mage", "lich")

    @property
    def description(self) -> str:
        return "Hurls a crisp bolt of condensed violet starlight from a caster's staff."

    def cast(
        self,
        owner_id: str,
        owner_name: str,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        seq: int = 1,
        rng: random.Random | None = None,
    ) -> list[MagicProjectile]:
        ox, oy, oz = origin
        tx, ty, tz = target
        dx, dy, dz = tx - ox, ty - oy, tz - oz
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        inv = 1.0 / max(1e-4, dist)
        spd = self.projectile_speed
        return [
            MagicProjectile(
                projectile_id=f"{owner_id}_{self.id}_{seq}",
                spell_id=self.id,
                owner_id=owner_id,
                owner_name=owner_name,
                x=ox,
                y=oy,
                z=oz,
                vx=dx * inv * spd,
                vy=dy * inv * spd,
                vz=dz * inv * spd,
                damage=self.roll_damage(rng=rng),
                damage_type=self.damage_type,
                radius=self.projectile_radius,
                max_age=self.max_age,
            )
        ]


class ApprenticeMagicBolt(MagicBolt):
    """Apprentice-rank Magic Bolt cast by Skeleton Mages."""

    @property
    def max_damage(self) -> int:
        return 2

    @property
    def id(self) -> str:
        return "apprentice_magic_bolt"

    @property
    def name(self) -> str:
        return "Apprentice's Magic Bolt"


class ApprenticeTidalBolt(MagicBolt):
    """Apprentice-rank foaming Water bolt cast by provoked Seaweed oozes at players (never monsters)."""

    @property
    def id(self) -> str:
        return "apprentice_tidal_bolt"

    @property
    def name(self) -> str:
        return "Apprentice's Tidal Bolt"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def damage_type(self) -> str:
        return "water"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 2

    @property
    def cast_range(self) -> float:
        return 12.0

    @property
    def cooldown(self) -> float:
        return 2.1

    @property
    def projectile_speed(self) -> float:
        return 9.8

    @property
    def max_uses(self) -> int:
        return 6

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (42, 186, 232)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (210, 248, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("seaweed", "sea_hag", "drowned_captain")

    @property
    def description(self) -> str:
        return "Launches a pressurized orb of foaming turquoise seawater that crashes against its target like a breaking wave."


class AdeptMagicBolt(MagicBolt):
    """Adept-rank ember-charged Magic Bolt cast by Ogre Mages: faster, longer range, and heavier impact."""

    @property
    def id(self) -> str:
        return "adept_magic_bolt"

    @property
    def name(self) -> str:
        return "Adept's Magic Bolt"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def min_damage(self) -> int:
        return 4

    @property
    def max_damage(self) -> int:
        return 6

    @property
    def cast_range(self) -> float:
        return 14.0

    @property
    def cooldown(self) -> float:
        return 1.85

    @property
    def projectile_speed(self) -> float:
        return 11.2

    @property
    def max_uses(self) -> int:
        return 8

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 118, 48)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 232, 164)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("ogre_mage", "acolyte", "tesseract", "arch_tesseract", "banner_shaman", "candelabra_wraith", "revenant", "drowned_abbot")

    @property
    def description(self) -> str:
        return "Fires a swift bolt of searing amber force, blazing brighter and striking truer than an apprentice's spark."


class ApprenticeEmberBolt(MagicBolt):
    """Apprentice-rank instant fire bolt hurled by Brimstone Imps (no lingering burn)."""

    @property
    def id(self) -> str:
        return "apprentice_ember_bolt"

    @property
    def name(self) -> str:
        return "Apprentice's Ember Bolt"

    @property
    def damage_type(self) -> str:
        return "fire"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 2

    @property
    def cooldown(self) -> float:
        return 2.0

    @property
    def projectile_speed(self) -> float:
        return 11.0

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (236, 74, 30)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 214, 120)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("brimstone_imp", "sun_pharaoh")

    @property
    def description(self) -> str:
        return "Spits a quick dart of live flame that scorches whatever it strikes."


class AdeptFireball(MagicBolt):
    """Adept-rank fireball: instant impact damage plus a small burst that catches bystanders."""

    SPLASH_DAMAGE = 2

    @property
    def id(self) -> str:
        return "adept_fireball"

    @property
    def name(self) -> str:
        return "Adept's Fireball"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def damage_type(self) -> str:
        return "fire"

    @property
    def min_damage(self) -> int:
        return 4

    @property
    def max_damage(self) -> int:
        return 6

    @property
    def zone_radius(self) -> float:
        return 2.0

    @property
    def max_uses(self) -> int:
        return 5

    @property
    def cooldown(self) -> float:
        return 2.8

    @property
    def projectile_speed(self) -> float:
        return 10.0

    @property
    def projectile_radius(self) -> float:
        return 0.40

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (232, 92, 20)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 236, 150)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("cinder_flagellant", "magma", "shattered_sentinel", "flame_totem")

    @property
    def description(self) -> str:
        return "Lobs a roaring ball of fire that bursts on impact, scorching the target and anything crowded beside it."

    def cast(self, owner_id, owner_name, origin, target, seq: int = 1, rng: random.Random | None = None) -> list[MagicProjectile]:
        bolts = super().cast(owner_id, owner_name, origin, target, seq, rng)
        for bolt in bolts:
            self.arm(bolt)
        return bolts

    def arm(self, bolt: MagicProjectile) -> None:
        """Give a projectile this spell's impact burst (player and monster casts share it)."""
        bolt.is_explosive = True
        bolt.splash_radius = self.zone_radius
        bolt.splash_damage = self.SPLASH_DAMAGE


class NonProjectileSpell(MagicAttack):
    """A spell the combat controller resolves itself (buffs, beams, hazards, utility), so `cast` launches nothing."""

    def cast(self, owner_id, owner_name, origin, target, seq: int = 1, rng: random.Random | None = None) -> list[MagicProjectile]:
        return []


class ArchmageFlameField(NonProjectileSpell):
    """Archmage-rank circle of burning ground: hurts only while a body stands in it."""

    @property
    def id(self) -> str:
        return "archmage_flame_field"

    @property
    def name(self) -> str:
        return "Archmage's Flame Field"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "hazard"

    @property
    def damage_type(self) -> str:
        return "fire"

    @property
    def min_damage(self) -> int:
        return 3

    @property
    def max_damage(self) -> int:
        return 3

    @property
    def cast_range(self) -> float:
        return 11.5

    @property
    def cooldown(self) -> float:
        return 8.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def zone_radius(self) -> float:
        return 2.8

    @property
    def tick_interval(self) -> float:
        return 1.0

    @property
    def buff_duration(self) -> float:
        return 8.0

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def aura_style(self) -> str:
        return "flame_field"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (224, 72, 18)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 208, 92)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("candelabra_wraith",)

    @property
    def description(self) -> str:
        return "Sets a broad circle of ground ablaze, searing anyone who stays standing in it."

    def spawn_hazard(self, owner_id, owner_name, target, seq: int = 1, rng=None, *, origin=None) -> GroundHazard:
        tx, ty, tz = target
        return GroundHazard(
            hazard_id=f"{owner_id}_{self.id}_{seq}",
            spell_id=self.id,
            owner_id=owner_id,
            owner_name=owner_name,
            x=tx,
            y=ty,
            z=tz,
            radius=self.zone_radius,
            damage=self.roll_damage(rng=rng),
            damage_type=self.damage_type,
            tick_interval=self.tick_interval,
            max_age=self.buff_duration,
            color_rgb=self.color_rgb,
            core_rgb=self.core_rgb,
        )


class WizardFlameWall(ArchmageFlameField):
    """Wizard-rank wall of flame raised across the caster's line of sight."""

    HALF_LENGTH = 3.5
    HALF_WIDTH = 0.7

    @property
    def id(self) -> str:
        return "wizard_flame_wall"

    @property
    def name(self) -> str:
        return "Wizard's Flame Wall"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.WIZARD

    @property
    def min_damage(self) -> int:
        return 4

    @property
    def max_damage(self) -> int:
        return 4

    @property
    def cooldown(self) -> float:
        return 10.0

    @property
    def zone_radius(self) -> float:
        return self.HALF_LENGTH

    @property
    def buff_duration(self) -> float:
        return 14.0

    @property
    def max_uses(self) -> int:
        return 2

    @property
    def aura_style(self) -> str:
        return "flame_wall"

    @property
    def casters(self) -> tuple[str, ...]:
        return ()

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("ogre",)

    @property
    def description(self) -> str:
        return "Raises a long wall of roaring flame across the ground that burns every foe standing within it."

    def spawn_hazard(self, owner_id, owner_name, target, seq: int = 1, rng=None, *, origin=None) -> GroundHazard:
        return self.shape(super().spawn_hazard(owner_id, owner_name, target, seq, rng), target, origin)

    @staticmethod
    def shape(hazard: GroundHazard, target, origin) -> GroundHazard:
        """Turn a circular zone into a wall."""
        hazard.half_length = WizardFlameWall.HALF_LENGTH
        hazard.half_width = WizardFlameWall.HALF_WIDTH
        if origin is not None:
            # Run the wall sideways to the line from the caster to the target.
            hazard.yaw_deg = math.degrees(math.atan2(target[0] - origin[0], target[2] - origin[2])) + 90.0
        return hazard


#: Small undead that `ArchmageSmite` can strike down (never big undead such as Dread Skulls or wraiths).
SMITE_TARGET_SPECIES: frozenset[str] = frozenset(
    {"skeleton", "zombie", "rotten", "zombie_dwarf", "mummy", "drowned_deckhand", "mage", "ghost"}
)


class HolyBolt(MagicBolt):
    """Mace-wielded holy bolt: a faster, straighter, spear-like cousin of the Magic Bolt (`damage_type="holy"`).

    Holy damage has no special rules yet — it is plain damage. Rolled only by Magic+ maces.
    """

    @property
    def id(self) -> str:
        return "holy_bolt"

    @property
    def name(self) -> str:
        return "Holy Bolt"

    @property
    def damage_type(self) -> str:
        return "holy"

    @property
    def projectile_style(self) -> str:
        """Visual style: 'spear' = long straight shaft with a bright tip (no spin, no circling)."""
        return "spear"

    @property
    def aura_style(self) -> str:
        return "holy_spear"

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def projectile_radius(self) -> float:
        return 0.30

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 236, 158)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 255, 250)

    @property
    def casters(self) -> tuple[str, ...]:
        return ()

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("skeleton", "zombie", "mummy")


class ApprenticeHolyBolt(HolyBolt):
    """Apprentice-rank Holy Bolt: a small amount of holy damage."""

    @property
    def id(self) -> str:
        return "apprentice_holy_bolt"

    @property
    def name(self) -> str:
        return "Apprentice's Holy Bolt"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 2

    @property
    def cast_range(self) -> float:
        return 13.0

    @property
    def cooldown(self) -> float:
        return 1.6

    @property
    def projectile_speed(self) -> float:
        return 16.0

    @property
    def max_age(self) -> float:
        return 1.4

    @property
    def max_uses(self) -> int:
        return 8

    @property
    def description(self) -> str:
        return (
            "Sends a slender lance of pale golden light darting straight at its mark, "
            "searing the restless dead with sanctified brilliance."
        )


class AdeptHolyBolt(HolyBolt):
    """Adept-rank Holy Bolt: a moderate amount of holy damage."""

    @property
    def id(self) -> str:
        return "adept_holy_bolt"

    @property
    def name(self) -> str:
        return "Adept's Holy Bolt"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def min_damage(self) -> int:
        return 5

    @property
    def max_damage(self) -> int:
        return 7

    @property
    def cast_range(self) -> float:
        return 14.5

    @property
    def cooldown(self) -> float:
        return 1.45

    @property
    def projectile_speed(self) -> float:
        return 19.0

    @property
    def max_age(self) -> float:
        return 1.3

    @property
    def max_uses(self) -> int:
        return 10

    @property
    def projectile_radius(self) -> float:
        return 0.34

    @property
    def description(self) -> str:
        return (
            "Looses a long, luminous spear of radiant dawnlight that flies swift and true "
            "against creatures of the grave."
        )


class ArchmageSmite(NonProjectileSpell):
    """Archmage-rank holy judgement: 50% chance to instantly KO a single small undead target.

    A large white cross appears over the victim's head, then its body is enveloped in white light. Only
    small undead (`SMITE_TARGET_SPECIES`: Zombie, Skeleton, Mummy, ...) can be struck; big undead such as the
    Dread Skull are immune. Resolved instantly (no projectile) by `CombatController.try_cast_staff_spell`.
    """

    KO_CHANCE: float = 0.5

    @property
    def id(self) -> str:
        return "archmage_smite"

    @property
    def name(self) -> str:
        return "Archwizard's Smite"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "projectile"

    @property
    def effect_type(self) -> str:
        return "damage"

    @property
    def damage_type(self) -> str:
        return "holy"

    @property
    def aura_style(self) -> str:
        return "smite"

    @property
    def target_type(self) -> str:
        return "enemy"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def cast_range(self) -> float:
        return 12.0

    @property
    def cooldown(self) -> float:
        return 2.4

    @property
    def max_uses(self) -> int:
        return 6

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 255, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 252, 226)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("zombie", "skeleton", "mummy")

    @property
    def description(self) -> str:
        return (
            "Calls down a blazing white cross above a lesser undead before wrapping its form in "
            "blinding radiance capable of turning bone to ash in an instant."
        )

    @staticmethod
    def is_valid_target(monster) -> bool:
        """True if `monster` is a living, hostile, small undead that Smite may strike."""
        return (
            monster is not None
            and bool(getattr(monster, "alive", False))
            and not bool(getattr(monster, "removed", False))
            and not bool(getattr(monster, "is_player_ally", False))
            and str(getattr(monster, "species_id", "")) in SMITE_TARGET_SPECIES
        )

    def roll_ko(self, rng: random.Random | None = None) -> bool:
        r = rng or random
        return r.random() < self.KO_CHANCE


class AdeptEnrage(NonProjectileSpell):
    """Adept-rank war-chant buff cast by Ogre Mages to enrage nearby allied Ogres."""

    @property
    def id(self) -> str:
        return "adept_enrage"

    @property
    def name(self) -> str:
        return "Adept's Enrage"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def damage_bonus(self) -> int:
        return 2

    @property
    def speed_multiplier(self) -> float:
        return 1.12

    @property
    def buff_duration(self) -> float:
        return 9.0

    @property
    def cast_range(self) -> float:
        return 16.0

    @property
    def cooldown(self) -> float:
        return 7.5

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (246, 62, 42)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 204, 86)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("ogre_mage",)

    @property
    def target_type(self) -> str:
        return "allies"

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("ogre",)

    @property
    def description(self) -> str:
        return "A crimson shamanic battle-chant that surges through nearby allies, kindling fierce strength and swiftness."


class SporeBolt(MagicBolt):
    """Golden-yellow spore magic bolt cast by Mushroom Hollow mushroom monsters."""

    @property
    def id(self) -> str:
        return "spore_bolt"

    @property
    def name(self) -> str:
        return "Spore Bolt"

    @property
    def damage_type(self) -> str:
        return "nature"

    @property
    def casters(self) -> tuple[str, ...]:
        return ("mushroom",)


class RestorativeSpell(NonProjectileSpell):
    """Base class for restorative & blessing spells that can target either the caster or an ally."""

    @property
    def school(self) -> str:
        return "restorative"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def target_type(self) -> str:
        return "self_or_allies"


class ApprenticeHeal(RestorativeSpell):
    """Apprentice-rank restorative spell that mends the caster or an ally with blue rising bars during cast."""

    @property
    def id(self) -> str:
        return "apprentice_heal"

    @property
    def name(self) -> str:
        return "Apprentice's Heal"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def effect_type(self) -> str:
        return "healing"

    @property
    def healing_min(self) -> int:
        return 4

    @property
    def healing_max(self) -> int:
        return 6

    @property
    def cast_range(self) -> float:
        return 14.0

    @property
    def cooldown(self) -> float:
        return 6.0

    @property
    def cast_fx_duration(self) -> float:
        return 1.6

    @property
    def persistent_fx(self) -> bool:
        return False

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (56, 144, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (178, 224, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("undead_cleric",)

    @property
    def description(self) -> str:
        return "Weaves rising ribbons of restorative blue light around caster and ally to knit fresh wounds."


class ApprenticeBless(RestorativeSpell):
    """Apprentice-rank blessing spell with lighter sky-blue bars that persistently animate for 10 minutes."""

    @property
    def id(self) -> str:
        return "apprentice_bless"

    @property
    def name(self) -> str:
        return "Apprentice's Bless"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def damage_bonus(self) -> int:
        return 1

    @property
    def speed_multiplier(self) -> float:
        return 1.05

    @property
    def buff_duration(self) -> float:
        return 600.0  # 10 minutes

    @property
    def cast_range(self) -> float:
        return 14.0

    @property
    def cooldown(self) -> float:
        return 12.0

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (136, 212, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (226, 246, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("undead_cleric",)

    @property
    def description(self) -> str:
        return "Envelops an ally in shimmering pale-blue benediction, lending steady strength and lighter footing."


class ApprenticeRegen(RestorativeSpell):
    """Apprentice-rank regeneration spell with green bars that persistently mend the target over 2 minutes."""

    @property
    def id(self) -> str:
        return "apprentice_regen"

    @property
    def name(self) -> str:
        return "Apprentice's Regen"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def effect_type(self) -> str:
        return "regen"

    @property
    def healing_min(self) -> int:
        return 1

    @property
    def healing_max(self) -> int:
        return 1

    @property
    def regen_tick_hp(self) -> int:
        return 1

    @property
    def regen_tick_interval(self) -> float:
        return 4.0

    @property
    def buff_duration(self) -> float:
        return 120.0  # 2 minutes

    @property
    def cast_range(self) -> float:
        return 14.0

    @property
    def cooldown(self) -> float:
        return 10.0

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (74, 224, 122)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (194, 255, 210)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("undead_cleric", "seaweed")

    @property
    def description(self) -> str:
        return "Surrounds an ally in gentle emerald light that steadily mends bruised flesh and weary bones."


class WardSpell(MagicAttack):
    """Base class for elemental protective Ward spells using the rising-circle aura (`rising_rings`)."""

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "any"

    @property
    def aura_style(self) -> str:
        return "rising_rings"

    @property
    def aura_ring_count(self) -> int:
        return max(1, int(self.rank.tier))

    @property
    def ward_element(self) -> str:
        return "Elemental"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def cast_range(self) -> float:
        return 14.0

    @property
    def cooldown(self) -> float:
        return 8.0

    @property
    def buff_duration(self) -> float:
        return 300.0  # 5 minutes

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("crownwatch_guard",)

    @property
    def casters(self) -> tuple[str, ...]:
        return ()

    def cast(
        self,
        caster_id: str,
        caster_name: str,
        x: float,
        y: float,
        z: float,
        target_x: float,
        target_y: float,
        target_z: float,
        rng: random.Random | None = None,
    ) -> MagicProjectile | None:
        return None


class ApprenticeWardFire(WardSpell):
    """Apprentice-rank Fire Ward encircling the target in a rising crimson ring of flame protection."""

    @property
    def id(self) -> str:
        return "apprentice_ward_fire"

    @property
    def name(self) -> str:
        return "Apprentice's Ward: Fire"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def ward_element(self) -> str:
        return "Fire"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (236, 68, 52)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 192, 148)

    @property
    def description(self) -> str:
        return "Raises a shimmering crimson ring of warding flame to turn aside searing heat and fire."


class ApprenticeWardWater(WardSpell):
    """Apprentice-rank Water Ward encircling the target in a rising azure ring of tidal protection."""

    @property
    def id(self) -> str:
        return "apprentice_ward_water"

    @property
    def name(self) -> str:
        return "Apprentice's Ward: Water"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def ward_element(self) -> str:
        return "Water"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (56, 148, 244)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (186, 232, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("seaweed",)

    @property
    def description(self) -> str:
        return "Raises a cool azure ring of warding light to blunt freezing tides and watery blasts."


class ApprenticeWardShadow(WardSpell):
    """Apprentice-rank Shadow Ward encircling the target in a rising violet ring of umbral protection."""

    @property
    def id(self) -> str:
        return "apprentice_ward_shadow"

    @property
    def name(self) -> str:
        return "Apprentice's Ward: Shadow"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def ward_element(self) -> str:
        return "Shadow"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (168, 76, 238)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (232, 186, 255)

    @property
    def description(self) -> str:
        return "Raises a pale violet ring of warding light to keep encroaching shadow and dread at bay."


class AdeptWardFire(WardSpell):
    """Adept-rank Fire Ward encircling the target in two rising deep-crimson rings of flame protection."""

    @property
    def id(self) -> str:
        return "adept_ward_fire"

    @property
    def name(self) -> str:
        return "Adept's Ward: Fire"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def ward_element(self) -> str:
        return "Fire"

    @property
    def buff_duration(self) -> float:
        return 600.0  # 10 minutes

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (164, 28, 24)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (218, 92, 68)

    @property
    def description(self) -> str:
        return "Weaves twin deep-crimson rings of warding power that steadily quench incoming flame."


class AdeptWardWater(WardSpell):
    """Adept-rank Water Ward encircling the target in two rising deep-cobalt rings of tidal protection."""

    @property
    def id(self) -> str:
        return "adept_ward_water"

    @property
    def name(self) -> str:
        return "Adept's Ward: Water"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def ward_element(self) -> str:
        return "Water"

    @property
    def buff_duration(self) -> float:
        return 600.0  # 10 minutes

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (24, 84, 178)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (94, 164, 232)

    @property
    def description(self) -> str:
        return "Weaves twin cobalt rings of warding power that part raging surges and biting frost."


class AdeptWardShadow(WardSpell):
    """Adept-rank Shadow Ward encircling the target in two rising deep-violet rings of umbral protection."""

    @property
    def id(self) -> str:
        return "adept_ward_shadow"

    @property
    def name(self) -> str:
        return "Adept's Ward: Shadow"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def ward_element(self) -> str:
        return "Shadow"

    @property
    def buff_duration(self) -> float:
        return 600.0  # 10 minutes

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (98, 28, 168)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (168, 96, 224)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("acolyte",)

    @property
    def description(self) -> str:
        return "Weaves twin deep-violet rings of warding power that steady the soul against shadow sorcery."


class ArchmageWardFire(WardSpell):
    """Archmage-rank Fire Ward encircling the target in three rising dark-crimson rings of flame protection."""

    @property
    def id(self) -> str:
        return "archmage_ward_fire"

    @property
    def name(self) -> str:
        return "Archmage's Ward: Fire"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def ward_element(self) -> str:
        return "Fire"

    @property
    def buff_duration(self) -> float:
        return 900.0  # 15 minutes

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (108, 12, 16)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (168, 42, 34)

    @property
    def description(self) -> str:
        return "Encircles the warded soul in three blazing dark-crimson rings that defy even furnace-hot fire."


class ArchmageWardWater(WardSpell):
    """Archmage-rank Water Ward encircling the target in three rising abyssal-navy rings of tidal protection."""

    @property
    def id(self) -> str:
        return "archmage_ward_water"

    @property
    def name(self) -> str:
        return "Archmage's Ward: Water"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def ward_element(self) -> str:
        return "Water"

    @property
    def buff_duration(self) -> float:
        return 900.0  # 15 minutes

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (12, 42, 118)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (46, 108, 186)

    @property
    def description(self) -> str:
        return "Encircles the warded soul in three abyssal-navy rings that turn aside crushing tides and chill."


class ArchmageWardShadow(WardSpell):
    """Archmage-rank Shadow Ward encircling the target in three rising midnight-violet rings of umbral protection."""

    @property
    def id(self) -> str:
        return "archmage_ward_shadow"

    @property
    def name(self) -> str:
        return "Archmage's Ward: Shadow"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def ward_element(self) -> str:
        return "Shadow"

    @property
    def buff_duration(self) -> float:
        return 900.0  # 15 minutes

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (54, 10, 108)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (112, 44, 172)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("tesseract", "arch_tesseract")

    @property
    def description(self) -> str:
        return "Encircles the warded soul in three midnight-violet rings impervious to all but the deepest gloom."


class AdeptFervor(MagicAttack):
    """Adept-rank inspiration buff cast by Hierophants on other monsters (never self), granting 60s of courage."""

    @property
    def id(self) -> str:
        return "adept_fervor"

    @property
    def name(self) -> str:
        return "Adept's Fervor"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "allies"

    @property
    def aura_style(self) -> str:
        return "overhead_cross"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def cast_range(self) -> float:
        return 16.0

    @property
    def cooldown(self) -> float:
        return 7.0

    @property
    def max_uses(self) -> int:
        return 10

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def buff_duration(self) -> float:
        return 60.0  # 60 seconds

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (224, 38, 44)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 134, 118)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("hierophant",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("acolyte",)

    @property
    def description(self) -> str:
        return (
            "Kindles unwavering zeal in a nearby ally, crowning them with a glowing crimson cross "
            "that steels their resolve."
        )

    def cast(
        self,
        caster_id: str,
        caster_name: str,
        x: float,
        y: float,
        z: float,
        target_x: float,
        target_y: float,
        target_z: float,
        rng: random.Random | None = None,
    ) -> MagicProjectile | None:
        return None


class AdeptBolt(MagicAttack):
    """Adept-rank downward yellow sky-strike cast on another target (never the caster); briefly illuminates the target."""

    @property
    def id(self) -> str:
        return "adept_bolt"

    @property
    def name(self) -> str:
        return "Adept's Bolt"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def school(self) -> str:
        return "projectile"

    @property
    def effect_type(self) -> str:
        return "damage"

    @property
    def damage_type(self) -> str:
        return "lightning"

    @property
    def aura_style(self) -> str:
        return "sky_bolt"

    @property
    def target_type(self) -> str:
        return "enemy"

    @property
    def min_damage(self) -> int:
        return 4

    @property
    def max_damage(self) -> int:
        return 6

    @property
    def cast_range(self) -> float:
        return 14.5

    @property
    def cooldown(self) -> float:
        return 2.35

    @property
    def max_uses(self) -> int:
        return 15

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def projectile_speed(self) -> float:
        return 19.0

    @property
    def projectile_radius(self) -> float:
        return 0.72

    @property
    def max_age(self) -> float:
        return 0.85

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 224, 46)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 252, 206)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("seer",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("skeleton",)

    @property
    def description(self) -> str:
        return (
            "Calls down a brilliant vertical strike of golden light from above, "
            "briefly illuminating its victim in a searing flash."
        )

    def cast(
        self,
        owner_id: str,
        owner_name: str,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        seq: int = 1,
        rng: random.Random | None = None,
    ) -> list[MagicProjectile]:
        tx, ty, tz = target
        return [
            MagicProjectile(
                projectile_id=f"{owner_id}_{self.id}_{seq}",
                spell_id=self.id,
                owner_id=owner_id,
                owner_name=owner_name,
                x=tx,
                y=ty + 6.8,
                z=tz,
                vx=0.0,
                vy=-self.projectile_speed,
                vz=0.0,
                damage=self.roll_damage(rng=rng),
                damage_type=self.damage_type,
                radius=self.projectile_radius,
                max_age=self.max_age,
            )
        ]


class AdeptSlow(NonProjectileSpell):
    """Adept-rank hex cast on any target other than the caster, slowing movement speed by 50% for 5 seconds."""

    @property
    def id(self) -> str:
        return "adept_slow"

    @property
    def name(self) -> str:
        return "Adept's Slow"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "debuff"

    @property
    def target_type(self) -> str:
        return "enemy"

    @property
    def is_beneficial(self) -> bool:
        return False

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 11.5

    @property
    def cooldown(self) -> float:
        return 6.5

    @property
    def max_uses(self) -> int:
        return 5

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def buff_duration(self) -> float:
        return 5.0

    @property
    def speed_multiplier(self) -> float:
        return 0.50

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def aura_style(self) -> str:
        return "falling_arrows"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (244, 134, 34)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 206, 86)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("ozone", "sea_hag")

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("crownwatch_guard",)

    @property
    def description(self) -> str:
        return (
            "Drags down a foe with syrupy astral mire, turning brisk strides into a heavy, laboured trudge."
        )


class AdeptVoid(NonProjectileSpell):
    """Adept-rank ground hazard cast by Ink Blots, tearing open a nebulous black-hole void on the floor."""

    @property
    def id(self) -> str:
        return "adept_void"

    @property
    def name(self) -> str:
        return "Adept's Void"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def school(self) -> str:
        return "hazard"

    @property
    def effect_type(self) -> str:
        return "damage"

    @property
    def target_type(self) -> str:
        return "enemy"

    @property
    def damage_type(self) -> str:
        return "shadow"

    @property
    def min_damage(self) -> int:
        return 2

    @property
    def max_damage(self) -> int:
        return 2

    @property
    def cast_range(self) -> float:
        return 11.5

    @property
    def cooldown(self) -> float:
        return 7.5

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def zone_radius(self) -> float:
        return 2.4

    @property
    def tick_interval(self) -> float:
        return 1.0

    @property
    def buff_duration(self) -> float:
        return 10.0

    @property
    def max_uses(self) -> int:
        return 5

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def aura_style(self) -> str:
        return "void_maw"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (12, 8, 18)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (118, 58, 196)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("ink_blot", "revenant", "drowned_abbot")

    @property
    def description(self) -> str:
        return (
            "Tears open a swirling pool of pitch-black void across the stone, "
            "gnawing at any traveler caught within its hungry shadow."
        )

    def spawn_hazard(
        self,
        owner_id: str,
        owner_name: str,
        target: tuple[float, float, float],
        seq: int = 1,
        rng: random.Random | None = None,
    ) -> GroundHazard:
        tx, ty, tz = target
        return GroundHazard(
            hazard_id=f"{owner_id}_{self.id}_{seq}",
            spell_id=self.id,
            owner_id=owner_id,
            owner_name=owner_name,
            x=tx,
            y=ty,
            z=tz,
            radius=self.zone_radius,
            damage=self.roll_damage(rng=rng),
            damage_type=self.damage_type,
            tick_interval=self.tick_interval,
            max_age=self.buff_duration,
            color_rgb=self.color_rgb,
            core_rgb=self.core_rgb,
        )


class ArchmageChainLightning(NonProjectileSpell):
    """Archmage-rank channeled lightning tether cast by the Overseer (3 casts, 5s channel, heavy lightning/sec)."""

    @property
    def id(self) -> str:
        return "archmage_chain_lightning"

    @property
    def name(self) -> str:
        return "Archmage's Chain Lightning"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "channeled"

    @property
    def effect_type(self) -> str:
        return "damage"

    @property
    def target_type(self) -> str:
        return "enemy"

    @property
    def damage_type(self) -> str:
        return "lightning"

    @property
    def min_damage(self) -> int:
        return 4

    @property
    def max_damage(self) -> int:
        return 5

    @property
    def cast_range(self) -> float:
        return 13.5

    @property
    def max_tether_range(self) -> float:
        return 17.5

    @property
    def max_chain_targets(self) -> int:
        return 3

    @property
    def chain_range(self) -> float:
        return 6.5

    @property
    def cooldown(self) -> float:
        return 9.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def tick_interval(self) -> float:
        return 1.0

    @property
    def buff_duration(self) -> float:
        return 5.0

    @property
    def max_uses(self) -> int:
        return 5

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def aura_style(self) -> str:
        return "chain_lightning"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 232, 58)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 254, 214)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("overseer",)

    @property
    def description(self) -> str:
        return (
            "Roots the caster in place to channel a violently crackling tether of golden lightning "
            "into a target, jumping to up to two nearby enemies (up to 3 targets total)."
        )

    def spawn_beam(
        self,
        owner_id: str,
        owner_name: str,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        seq: int = 1,
    ) -> ChanneledBeam:
        ox, oy, oz = origin
        tx, ty, tz = target
        return ChanneledBeam(
            beam_id=f"{owner_id}_{self.id}_{seq}",
            spell_id=self.id,
            owner_id=owner_id,
            owner_name=owner_name,
            ox=ox,
            oy=oy,
            oz=oz,
            tx=tx,
            ty=ty,
            tz=tz,
            min_damage=self.min_damage,
            max_damage=self.max_damage,
            damage_type=self.damage_type,
            tick_interval=self.tick_interval,
            max_age=self.buff_duration,
            max_range=self.max_tether_range,
            color_rgb=self.color_rgb,
            core_rgb=self.core_rgb,
            max_chain_targets=self.max_chain_targets,
            chain_range=self.chain_range,
        )


class ApprenticeHaste(NonProjectileSpell):
    """Apprentice-rank speed buff cast by split Quicksilver oozes on themselves or allied monsters (3 charges)."""

    @property
    def id(self) -> str:
        return "apprentice_haste"

    @property
    def name(self) -> str:
        return "Apprentice's Haste"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "self_or_allies"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 12.0

    @property
    def cooldown(self) -> float:
        return 6.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def buff_duration(self) -> float:
        return 8.0

    @property
    def speed_multiplier(self) -> float:
        return 1.15

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def aura_style(self) -> str:
        return "rising_arrows"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (64, 232, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (214, 252, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("quicksilver",)

    @property
    def description(self) -> str:
        return (
            "Surrounds an ally in briskly rising cyan wind-ribbons that lend sudden, darting speed."
        )


class ApprenticeCandlelight(NonProjectileSpell):
    """Apprentice-rank utility light: a warm orb hovering over the caster's shoulder for 5 minutes.

    The orb and the light it casts are drawn by `ui/candlelight.py`; the spell has no combat stats.
    Player only: no monster casts it.
    """

    @property
    def id(self) -> str:
        return "apprentice_candlelight"

    @property
    def name(self) -> str:
        return "Apprentice's Candlelight"

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "self"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cooldown(self) -> float:
        return 3.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def buff_duration(self) -> float:
        return 300.0  # 5 minutes

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def aura_style(self) -> str:
        return "candlelight"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 206, 72)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 246, 196)

    @property
    def description(self) -> str:
        return "Kindles a golden orb above your shoulder that lights your surroundings for 5 minutes."


class AdeptIlluminate(ApprenticeCandlelight):
    """Adept-rank Candlelight: the same shoulder orb, larger, brighter and reaching further.

    Only one of the two lights burns at a time (`PlayerEffectManager.apply_spell`).
    """

    @property
    def id(self) -> str:
        return "adept_illuminate"

    @property
    def name(self) -> str:
        return "Adept's Illuminate"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 226, 112)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 253, 232)

    @property
    def description(self) -> str:
        return "Raises a blazing golden orb above your shoulder that floods a wide circle with light for 5 minutes."


class ArchmageNova(NonProjectileSpell):
    """Archmage-rank radial cosmic shockwave erupted by a Cosmic Tear around itself."""

    @property
    def id(self) -> str:
        return "archmage_nova"

    @property
    def name(self) -> str:
        return "Archmage's Nova"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "hazard"

    @property
    def effect_type(self) -> str:
        return "damage"

    @property
    def target_type(self) -> str:
        return "enemy"

    @property
    def damage_type(self) -> str:
        return "lightning"

    @property
    def min_damage(self) -> int:
        return 6

    @property
    def max_damage(self) -> int:
        return 9

    @property
    def cast_range(self) -> float:
        return 4.2

    @property
    def zone_radius(self) -> float:
        return 3.8

    @property
    def cooldown(self) -> float:
        return 8.5

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def max_uses(self) -> int:
        return 4

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def aura_style(self) -> str:
        return "cosmic_nova"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (176, 86, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 168, 244)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("cosmic_tear",)

    @property
    def description(self) -> str:
        return (
            "Detonates a violent radial pulse of starlight and nebula fire around the caster, "
            "scouring everything within arm's reach."
        )


class ArchmageHaste(NonProjectileSpell):
    """Archmage-rank multi-target haste chant that accelerates all nearby allied monsters in a single cast."""

    @property
    def id(self) -> str:
        return "archmage_haste"

    @property
    def name(self) -> str:
        return "Archmage's Haste"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "all_allies"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 16.0

    @property
    def cooldown(self) -> float:
        return 11.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def buff_duration(self) -> float:
        return 12.0

    @property
    def speed_multiplier(self) -> float:
        return 1.25

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (126, 232, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (238, 252, 255)

    @property
    def aura_style(self) -> str:
        return "rising_arrows"

    @property
    def casters(self) -> tuple[str, ...]:
        return ("banner_shaman", "congregation")

    @property
    def description(self) -> str:
        return (
            "Unleashes a sweeping war-wind incantation that carries an entire band of allies forward "
            "in a sudden blur of motion."
        )


class ArchmageEnrage(NonProjectileSpell):
    """Archmage-rank multi-target battle-frenzy chant that enrages all nearby allied monsters in a single cast."""

    @property
    def id(self) -> str:
        return "archmage_enrage"

    @property
    def name(self) -> str:
        return "Archmage's Enrage"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "all_allies"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def damage_bonus(self) -> int:
        return 4

    @property
    def speed_multiplier(self) -> float:
        return 1.18

    @property
    def buff_duration(self) -> float:
        return 12.0

    @property
    def cast_range(self) -> float:
        return 16.0

    @property
    def cooldown(self) -> float:
        return 12.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 58, 38)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 224, 96)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("banner_shaman", "congregation")

    @property
    def description(self) -> str:
        return (
            "Ignites every nearby ally at once with a roaring war-chant of untamed fury and blistering speed."
        )


# Primary ranked Spell Taxonomy catalog (exported to the Explorer's Guide Spells tab)
class ArchmageEntropicDecay(MagicAttack):
    """Archmage-rank ranged shadow spell: a very slow-moving, pulsing nebulous orb of void magic
    that relentlessly homes in on its target for up to 20 seconds. On hitting the target it dissipates
    and deals 50% of the target's current HP (rounded down, min 1); it also dissipates on obstacle
    impact or when its 20-second duration expires."""

    @property
    def id(self) -> str:
        return "archmage_entropic_decay"

    @property
    def name(self) -> str:
        return "Archmage's Entropic Decay"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 1

    @property
    def damage_type(self) -> str:
        return "shadow"

    @property
    def cooldown(self) -> float:
        return 4.2

    @property
    def max_uses(self) -> int:
        return 2

    @property
    def cast_range(self) -> float:
        return 16.0

    @property
    def projectile_speed(self) -> float:
        return 2.05

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (126, 46, 204)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (20, 12, 32)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("dread_skull",)

    @property
    def description(self) -> str:
        return (
            "Conjures a slow, pulsing orb of entropic shadow that drifts relentlessly after its prey, "
            "draining away half their remaining vitality on impact."
        )

    # Most a player-side orb can tear from one foe, so it never halves a boss.
    FOE_DAMAGE_CAP = 40

    def arm(self, bolt: MagicProjectile) -> None:
        bolt.current_hp_pct = 0.5

    def cast(
        self,
        owner_id: str,
        owner_name: str,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        seq: int = 0,
        rng: random.Random | None = None,
    ) -> list[MagicProjectile]:
        ox, oy, oz = origin
        tx, ty, tz = target
        dx, dy, dz = tx - ox, ty - oy, tz - oz
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist < 1e-4:
            dx, dy, dz, dist = 0.0, 0.0, 1.0, 1.0
        spd = self.projectile_speed
        return [
            MagicProjectile(
                projectile_id=f"{owner_id}:{self.id}:{seq}",
                spell_id=self.id,
                owner_id=owner_id,
                owner_name=owner_name,
                x=ox,
                y=oy,
                z=oz,
                vx=(dx / dist) * spd,
                vy=(dy / dist) * spd,
                vz=(dz / dist) * spd,
                damage=self.min_damage,
                damage_type=self.damage_type,
                radius=0.42,
                max_age=20.0,
                homing_speed=spd,
                current_hp_pct=0.5,
                dissipate_fx=True,
            )
        ]


class SummonSpell(NonProjectileSpell, ABC):
    """Base class for companion-summoning spells (`Apprentice` -> `Wizard`).

    Summons a player-friendly instance of an existing `MONSTER_TYPES` species that
    inherits all base stats, melee attacks, and spells, with inverted faction targeting
    (buffs/heals the player and attacks hostile monsters). Spells with `hostile_chance > 0`
    (such as `ArchmageSummonFiend`) risk summoning an uncontrolled hostile monster instead!
    """

    school: str = "summon"
    effect_type: str = "summon"
    target_type: str = "self"
    summon_species: str = "skeleton"
    # Optional rarer variants as `(species_id, chance)`; each is rolled in order, otherwise `summon_species` is used.
    alt_summon_species: tuple[tuple[str, float], ...] = ()
    hostile_chance: float = 0.0
    summon_duration_s: float = 90.0
    # How many are raised per cast (monster casters only; see `Lich.try_cast_summon`).
    summon_count: int = 1
    damage_type: str = "magic"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def cooldown(self) -> float:
        return 2.0

    @property
    def cast_range(self) -> float:
        return 4.0

    def spawn_summon(
        self,
        x: float,
        z: float,
        y: float = 0.0,
        *,
        seq: int = 1,
        rng: random.Random | None = None,
        summoner_id: str | None = "player",
        for_player: bool = True,
    ):
        """Instantiate the summoned monster and return `(monster, is_hostile)`."""
        from assets.monsters import spawn_monster
        from assets.monsters.base import SUMMON_MATERIALIZE_DURATION

        r = rng or random
        is_hostile = (not for_player) or (self.hostile_chance > 0.0 and r.random() < self.hostile_chance)
        species_id = self.summon_species
        for alt_id, alt_chance in self.alt_summon_species:
            if r.random() < alt_chance:
                species_id = alt_id
                break
        m = spawn_monster(
            species_id=species_id,
            monster_id=f"summon_{species_id}_{seq}_{r.randint(1000, 9999)}",
            x=float(x),
            z=float(z),
            y=float(y),
            temperament="aggressive",
            facing_deg=0.0,
            seed=r.randint(1, 999999),
        )
        m.is_summoned = True
        m.summon_materialize_timer = SUMMON_MATERIALIZE_DURATION
        if not for_player:
            m.is_player_ally = False
            m.summoner_id = summoner_id
            m.engaged = False
            m.summon_lifetime = float(self.summon_duration_s)
        elif is_hostile:
            m.is_player_ally = False
            m.summoner_id = None
            m.engaged = True
            m.summon_lifetime = None
        else:
            m.is_player_ally = True
            m.summoner_id = summoner_id or "player"
            m.engaged = False
            m.summon_lifetime = float(self.summon_duration_s)
        return m, is_hostile


class ApprenticeSummonSkeleton(SummonSpell):
    rank: SpellRank = SpellRank.APPRENTICE
    summon_species: str = "skeleton"
    summon_duration_s: float = 75.0
    color_rgb: tuple[int, int, int] = (224, 218, 198)
    core_rgb: tuple[int, int, int] = (164, 232, 224)

    @property
    def id(self) -> str:
        return "apprentice_summon_skeleton"

    @property
    def name(self) -> str:
        return "Apprentice's Summon Skeleton"

    @property
    def description(self) -> str:
        return "Conjures a rattling, loyal Skeleton from scattered bones to fight at your side."


class ApprenticeSummonZombie(SummonSpell):
    rank: SpellRank = SpellRank.APPRENTICE
    summon_species: str = "zombie"
    summon_duration_s: float = 75.0
    color_rgb: tuple[int, int, int] = (118, 166, 108)
    core_rgb: tuple[int, int, int] = (174, 224, 146)

    @property
    def id(self) -> str:
        return "apprentice_summon_zombie"

    @property
    def name(self) -> str:
        return "Apprentice's Summon Zombie"

    @property
    def description(self) -> str:
        return "Raises a sturdy shambling Zombie to soak heavy blows and wade into the fray beside you."


class AdeptSummonBear(SummonSpell):
    rank: SpellRank = SpellRank.ADEPT
    summon_species: str = "bear"
    summon_duration_s: float = 90.0
    color_rgb: tuple[int, int, int] = (158, 104, 58)
    core_rgb: tuple[int, int, int] = (232, 184, 96)

    @property
    def id(self) -> str:
        return "adept_summon_bear"

    @property
    def name(self) -> str:
        return "Adept's Summon Bear"

    @property
    def description(self) -> str:
        return "Calls forth a sturdy Bear bruiser to tear into nearby foes with heavy claws."


class AdeptSummonGargoyle(SummonSpell):
    rank: SpellRank = SpellRank.ADEPT
    summon_species: str = "chapel_guardian"
    summon_duration_s: float = 90.0
    color_rgb: tuple[int, int, int] = (156, 162, 182)
    core_rgb: tuple[int, int, int] = (212, 162, 255)

    @property
    def id(self) -> str:
        return "adept_summon_gargoyle"

    @property
    def name(self) -> str:
        return "Adept's Summon Gargoyle"

    @property
    def description(self) -> str:
        return "Animates a winged stone Gargoyle guardian to defend you with crushing blows and arcane blasts."


class ArchmageSummonFiend(SummonSpell):
    rank: SpellRank = SpellRank.ARCHMAGE
    summon_species: str = "brimstone_imp"
    alt_summon_species: tuple[tuple[str, float], ...] = (("cobalt_demon", 0.35),)
    hostile_chance: float = 0.50
    summon_duration_s: float = 90.0
    color_rgb: tuple[int, int, int] = (238, 66, 46)
    core_rgb: tuple[int, int, int] = (255, 206, 86)

    @property
    def id(self) -> str:
        return "archmage_summon_fiend"

    @property
    def name(self) -> str:
        return "Archmage's Summon Fiend"

    @property
    def description(self) -> str:
        return (
            "Tears open a fiery rift to bind a Brimstone Imp or a spell-reflecting Cobalt Demon. "
            "Fickle magic—the summoned fiend may just as easily slip its leash and turn on its master."
        )

    @property
    def casters(self) -> tuple[str, ...]:
        return ("cultist",)


class ArchmageSummonStoneGolem(SummonSpell):
    rank: SpellRank = SpellRank.ARCHMAGE
    summon_species: str = "petrified_golem"
    summon_duration_s: float = 105.0
    color_rgb: tuple[int, int, int] = (182, 152, 112)
    core_rgb: tuple[int, int, int] = (248, 178, 56)

    @property
    def id(self) -> str:
        return "archmage_summon_stone_golem"

    @property
    def name(self) -> str:
        return "Archmage's Summon Stone Golem"

    @property
    def description(self) -> str:
        return "Binds a towering Petrified Stone Golem of sandstone and amber to crush your enemies."


class WizardSummonUndeadCleric(SummonSpell):
    rank: SpellRank = SpellRank.WIZARD
    summon_species: str = "undead_cleric"
    summon_duration_s: float = 120.0
    color_rgb: tuple[int, int, int] = (112, 224, 246)
    core_rgb: tuple[int, int, int] = (246, 232, 154)

    @property
    def id(self) -> str:
        return "wizard_summon_undead_cleric"

    @property
    def name(self) -> str:
        return "Wizard's Summon Undead Cleric"

    @property
    def description(self) -> str:
        return (
            "Calls an allied Undead Cleric into your service, lending grim litanies of mending "
            "and blessing while wading into battle."
        )


DEFAULT_MAX_ACTIVE_TOTEMS: int = 1


def enforce_totem_limit(
    monsters: list,
    *,
    summoner_id: str = "player",
    max_totems: int = DEFAULT_MAX_ACTIVE_TOTEMS,
) -> list:
    """Enforce the per-caster active totem cap before placing a new totem.

    Dissipates the oldest active totem(s) owned by `summoner_id` until fewer than
    `max_totems` remain, returning the totems that were replaced.
    """
    cap = max(1, int(max_totems))
    active = [
        m
        for m in monsters
        if getattr(m, "is_totem", False)
        and m.alive
        and not m.removed
        and not m.is_dissipating
        and getattr(m, "summoner_id", None) == summoner_id
    ]
    if len(active) < cap:
        return []
    # Lowest remaining summon_lifetime == oldest placed totem.
    active.sort(key=lambda m: float(m.summon_lifetime) if m.summon_lifetime is not None else 1e9)
    replaced = []
    while len(active) >= cap:
        oldest = active.pop(0)
        oldest.begin_summon_dissipate()
        replaced.append(oldest)
    return replaced


class TotemSpell(SummonSpell, ABC):
    """Base class for stationary totem-summoning spells targeting open ground with a per-caster cap."""

    target_type: str = "ground"
    max_active_totems: int = DEFAULT_MAX_ACTIVE_TOTEMS

    @property
    def cast_range(self) -> float:
        return 10.0


class ArchmageTotemFlame(TotemSpell):
    """Archwizard-rank spell that plants a brittle wooden jungle tiki Flame Totem for 5 minutes."""

    rank: SpellRank = SpellRank.ARCHMAGE
    summon_species: str = "flame_totem"
    summon_duration_s: float = 300.0
    damage_type: str = "fire"
    color_rgb: tuple[int, int, int] = (244, 118, 34)
    core_rgb: tuple[int, int, int] = (255, 224, 92)

    @property
    def id(self) -> str:
        return "archmage_totem_flame"

    @property
    def name(self) -> str:
        return "Archwizard's Totem: Flame"

    @property
    def cooldown(self) -> float:
        return 2.5

    @property
    def description(self) -> str:
        return (
            "Plants a carved jungle wooden tiki totem that stands fast for 5 minutes, "
            "relentlessly hurling Adept's Fireball at nearby foes. Brittle if struck; "
            "only one totem may stand at a time."
        )


class AdeptBoneStir(SummonSpell):
    """Lich signature: raises a whole rank of Skeletons at once (monster-only, not in any gear pool)."""

    rank: SpellRank = SpellRank.ADEPT
    summon_species: str = "skeleton"
    summon_count: int = 5
    summon_duration_s: float = 90.0
    color_rgb: tuple[int, int, int] = (238, 134, 40)
    core_rgb: tuple[int, int, int] = (255, 214, 104)

    @property
    def id(self) -> str:
        return "adept_bone_stir"

    @property
    def name(self) -> str:
        return "Adept's Bone Stir"

    @property
    def description(self) -> str:
        return "Stirs the bones underfoot, raising five Skeletons at once. 5 charges, 15 second cooldown."

    @property
    def casters(self) -> tuple[str, ...]:
        return ("lich",)

    @property
    def max_uses(self) -> int:
        return 5

    @property
    def cooldown(self) -> float:
        return 15.0

    @property
    def recharge_seconds(self) -> float | None:
        return None


class ArchmageShamblingWake(SummonSpell):
    """Revenant signature: wakes a shambling pack of Rotten (monster-only, not in any gear pool)."""

    rank: SpellRank = SpellRank.ARCHMAGE
    summon_species: str = "rotten"
    summon_count: int = 5
    summon_duration_s: float = 90.0
    color_rgb: tuple[int, int, int] = (132, 70, 190)
    core_rgb: tuple[int, int, int] = (240, 198, 88)

    @property
    def id(self) -> str:
        return "archmage_shambling_wake"

    @property
    def name(self) -> str:
        return "Archwizard's Shambling Wake"

    @property
    def description(self) -> str:
        return "Holds a wake the dead attend in person: five Rotten rise at once. 5 charges, 20 second cooldown."

    @property
    def casters(self) -> tuple[str, ...]:
        return ("revenant", "drowned_abbot",)

    @property
    def max_uses(self) -> int:
        return 5

    @property
    def cooldown(self) -> float:
        return 20.0

    @property
    def recharge_seconds(self) -> float | None:
        return None


class ArchmageStop(NonProjectileSpell):
    """Archmage-rank time-magic hex that completely stops one enemy target in place for 5 seconds."""

    is_time_stop: bool = True

    @property
    def id(self) -> str:
        return "archmage_stop"

    @property
    def name(self) -> str:
        return "Archmage's Stop"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "debuff"

    @property
    def target_type(self) -> str:
        return "enemy"

    @property
    def is_beneficial(self) -> bool:
        return False

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 13.5

    @property
    def cooldown(self) -> float:
        return 8.5

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def max_uses(self) -> int:
        return 5

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def buff_duration(self) -> float:
        return 5.0

    @property
    def speed_multiplier(self) -> float:
        return 0.0

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def aura_style(self) -> str:
        return "overhead_clock"

    @property
    def icon_style(self) -> str:
        return "analog_clock"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (246, 248, 252)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (18, 20, 26)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("machine_elf",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("crownwatch_guard",)

    @property
    def description(self) -> str:
        return (
            "Freezes a single foe mid-stride beneath a hovering, silent clockface, "
            "leaving them stranded in suspended time."
        )


class WizardPortal(NonProjectileSpell):
    """Wizard-rank instant teleport that whisks the whole party to Crownwatch Temple (a swirl of blue plays first)."""

    @property
    def id(self) -> str:
        return "wizard_portal"

    @property
    def name(self) -> str:
        return "Wizard's Portal"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.WIZARD

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "portal"

    @property
    def target_type(self) -> str:
        return "self"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 4.0

    @property
    def cooldown(self) -> float:
        return 4.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def max_uses(self) -> int:
        return 2

    @property
    def recharge_seconds(self) -> float | None:
        return None

    aura_style: str = "portal_swirl"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (40, 132, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (190, 240, 255)

    @property
    def description(self) -> str:
        return (
            "A tower of blue force spirals up around your party and folds the road away, setting everyone down "
            "in Crownwatch Temple among the pews. Will not open in the Sunken Undercroft, the Desecrated Fane "
            "or the Crownwatch Catacombs."
        )


class WizardUnwind(NonProjectileSpell):
    """Wizard-rank temporal incantation that rewinds the party to the previous dungeon chamber and resets the unwound room."""

    @property
    def id(self) -> str:
        return "wizard_unwind"

    @property
    def name(self) -> str:
        return "Wizard's Unwind"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.WIZARD

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "unwind"

    @property
    def target_type(self) -> str:
        return "self"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 4.0

    @property
    def cooldown(self) -> float:
        return 4.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def recharge_seconds(self) -> float | None:
        return None

    aura_style: str = "unwind_coil"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (54, 152, 252)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (182, 236, 255)

    @property
    def description(self) -> str:
        return (
            "Rewinds the hours across a dungeon threshold, pulling your party back into the previous "
            "chamber as the room behind snaps back to how you found it."
        )


class LockSpell(NonProjectileSpell):
    """Utility spells that only target locked treasure chests or locked doors (never monsters, players, or critters).

    Every attempt springs the chest's trap, whether or not the lock yields. Doors carry no traps.
    """

    unlock_chance: float = 1.0
    is_beneficial: bool = False

    @property
    def school(self) -> str:
        return "utility"

    @property
    def effect_type(self) -> str:
        return "unlock"

    @property
    def target_type(self) -> str:
        return "lock"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 5.0

    @property
    def cooldown(self) -> float:
        return 1.5

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def recharge_seconds(self) -> float | None:
        return None

    def roll_unlock(self, rng: random.Random | None = None) -> bool:
        r = rng or random
        return r.random() < self.unlock_chance

    def can_cast_on(self, caster_faction: str, target_faction: str, *, is_manual_player: bool = False) -> bool:
        return False


class AdeptFiddle(LockSpell):
    """Adept-rank lock tinkering: a 10% chance to open a locked chest or door (the trap springs regardless)."""

    unlock_chance = 0.10

    @property
    def id(self) -> str:
        return "adept_fiddle"

    @property
    def name(self) -> str:
        return "Adept's Fiddle"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (212, 172, 74)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 238, 170)

    @property
    def description(self) -> str:
        return (
            "Prods stubborn tumblers inside a locked chest or door with fickle arcane fingers—"
            "rarely successful, and never gentle enough to spare a hidden trap."
        )


class WizardDisengage(LockSpell):
    """Wizard-rank lock disengagement: opens any locked chest or door outright (the trap still springs)."""

    unlock_chance = 1.0

    @property
    def id(self) -> str:
        return "wizard_disengage"

    @property
    def name(self) -> str:
        return "Wizard's Disengage"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.WIZARD

    @property
    def max_uses(self) -> int:
        return 1

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (96, 196, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (222, 246, 255)

    @property
    def description(self) -> str:
        return (
            "Throws every bolt and tumbler of a locked chest or door wide open in one deft gesture, "
            "though any warded trap inside still snaps awake."
        )


# ---------------------------------------------------------------------------
# Affliction spells (Poison / Frailty / Silence / Sleep / Dread / Charm / Dispel) - see core/status_effects.py
# ---------------------------------------------------------------------------


class _AfflictionSpell(NonProjectileSpell):
    """Shared shape of the instant, targeted status spells (no projectile): a timed debuff on one target."""

    STATUS: str = ""

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "debuff"

    @property
    def is_beneficial(self) -> bool:
        return False

    @property
    def is_restorative(self) -> bool:
        return False

    @property
    def status_kind(self) -> str:
        return self.STATUS

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def max_uses(self) -> int:
        return 4

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def cast_range(self) -> float:
        return 11.5

    @property
    def cooldown(self) -> float:
        return 6.0

    @property
    def persistent_fx(self) -> bool:
        return True


class ApprenticeEnvenom(MagicBolt):
    """Apprentice-rank venom bolt: a sliver of damage, then 1 nature damage per second for 8s (refresh, never stack)."""

    @property
    def id(self) -> str:
        return "apprentice_envenom"

    @property
    def name(self) -> str:
        return "Apprentice's Envenom"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def damage_type(self) -> str:
        return "nature"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 1

    @property
    def status_kind(self) -> str:
        return "poison"

    @property
    def poison_damage(self) -> int:
        return 1

    @property
    def poison_interval(self) -> float:
        return 1.0

    @property
    def buff_duration(self) -> float:
        return 8.0

    @property
    def projectile_speed(self) -> float:
        return 8.6

    @property
    def aura_style(self) -> str:
        return "venom_bolt"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (86, 214, 64)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (226, 255, 150)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("mushroom",)

    @property
    def description(self) -> str:
        return (
            "Lobs a glob of curdled spore-venom that stings on contact and lingers in living blood, "
            "though mindless undead feel nothing of its bite."
        )


class ArchmageVenomMist(NonProjectileSpell):
    """Archmage-rank ground cloud of green miasma: everything standing in it is poisoned for as long as it lingers."""

    @property
    def id(self) -> str:
        return "archmage_venom_mist"

    @property
    def name(self) -> str:
        return "Archmage's Venom Mist"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def school(self) -> str:
        return "hazard"

    @property
    def effect_type(self) -> str:
        return "damage"

    @property
    def damage_type(self) -> str:
        return "nature"

    @property
    def min_damage(self) -> int:
        return 1

    @property
    def max_damage(self) -> int:
        return 2

    @property
    def status_kind(self) -> str:
        return "poison"

    @property
    def poison_damage(self) -> int:
        return 2

    @property
    def poison_interval(self) -> float:
        return 1.0

    @property
    def poison_duration(self) -> float:
        """How long each breath of the cloud keeps the poison running (the cloud itself lasts `buff_duration`)."""
        return 4.0

    @property
    def cast_range(self) -> float:
        return 12.5

    @property
    def cooldown(self) -> float:
        return 9.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def zone_radius(self) -> float:
        return 3.2

    @property
    def tick_interval(self) -> float:
        return 1.0

    @property
    def buff_duration(self) -> float:
        return 9.0

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def recharge_seconds(self) -> float | None:
        return None

    @property
    def aura_style(self) -> str:
        return "venom_mist"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (74, 176, 52)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (206, 255, 120)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("ectoplasm",)

    @property
    def description(self) -> str:
        return (
            "Exhales a slow, rolling bank of emerald miasma that chokes every living lung caught "
            "in its haze—friend and foe alike."
        )

    def spawn_hazard(self, owner_id, owner_name, target, seq=1, rng=None) -> GroundHazard:
        tx, ty, tz = target
        return GroundHazard(
            hazard_id=f"{owner_id}_{self.id}_{seq}",
            spell_id=self.id,
            owner_id=owner_id,
            owner_name=owner_name,
            x=tx,
            y=ty,
            z=tz,
            radius=self.zone_radius,
            damage=self.roll_damage(rng=rng),
            damage_type=self.damage_type,
            tick_interval=self.tick_interval,
            max_age=self.buff_duration,
            color_rgb=self.color_rgb,
            core_rgb=self.core_rgb,
        )


class AdeptHexOfFrailty(_AfflictionSpell):
    """Adept-rank hex: the target's elemental resistances are peeled away and every hit it takes lands 20% harder."""

    STATUS = "frailty"

    @property
    def id(self) -> str:
        return "adept_hex_of_frailty"

    @property
    def name(self) -> str:
        return "Adept's Hex of Frailty"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def buff_duration(self) -> float:
        return 12.0

    @property
    def aura_style(self) -> str:
        return "frail_shards"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (176, 112, 240)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 226, 140)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("sea_hag", "lich", "revenant", "drowned_abbot")

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("crownwatch_guard",)

    @property
    def description(self) -> str:
        return (
            "A splintering hex that fractures a target's wards and armor alike, leaving them "
            "markedly vulnerable to blade and sorcery."
        )


class ArchmageSilence(_AfflictionSpell):
    """Archmage-rank seal that locks a caster's spellbook shut."""

    STATUS = "silence"

    @property
    def id(self) -> str:
        return "archmage_silence"

    @property
    def name(self) -> str:
        return "Archmage's Silence"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def buff_duration(self) -> float:
        return 8.0

    @property
    def cooldown(self) -> float:
        return 8.0

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def aura_style(self) -> str:
        return "silence_seal"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (88, 70, 140)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (232, 224, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("arch_tesseract",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("mage",)

    @property
    def description(self) -> str:
        return (
            "Brands a sealed rune above a foe's brow, muting every incantation and snuffing "
            "the spark of wands and staves until the mark fades."
        )


class AdeptLullaby(_AfflictionSpell):
    """Adept-rank lullaby: the target drops into a deep sleep until struck (and is struck harder for it)."""

    STATUS = "sleep"

    @property
    def id(self) -> str:
        return "adept_lullaby"

    @property
    def name(self) -> str:
        return "Adept's Lullaby"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def buff_duration(self) -> float:
        return 7.0

    @property
    def cooldown(self) -> float:
        return 7.0

    @property
    def aura_style(self) -> str:
        return "sleep_zzz"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (112, 150, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (226, 238, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("seer",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("ogre",)

    @property
    def description(self) -> str:
        return (
            "Weaves a soft, drowsy refrain that lulls a living creature into a sudden stupor, "
            "leaving it wide open to a rude awakening."
        )


class AdeptDread(_AfflictionSpell):
    """Adept-rank terror: monsters bolt in panic; explorers are rattled."""

    STATUS = "dread"

    @property
    def id(self) -> str:
        return "adept_dread"

    @property
    def name(self) -> str:
        return "Adept's Dread"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def buff_duration(self) -> float:
        return 5.0

    @property
    def aura_style(self) -> str:
        return "dread_eyes"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (96, 64, 142)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (244, 244, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("acolyte", "revenant", "drowned_abbot")

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("ogre",)

    @property
    def description(self) -> str:
        return (
            "Whispers a target's deepest fear, sending lesser beasts fleeing in blind panic "
            "and shaking even seasoned travelers' nerve."
        )


class ArchmageCharm(_AfflictionSpell):
    """Archmage-rank domination: a monster fights for the caster until the spell frays."""

    STATUS = "charm"

    @property
    def id(self) -> str:
        return "archmage_charm"

    @property
    def name(self) -> str:
        return "Archmage's Charm"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def buff_duration(self) -> float:
        return 20.0

    @property
    def cooldown(self) -> float:
        return 9.0

    @property
    def max_uses(self) -> int:
        return 2

    @property
    def aura_style(self) -> str:
        return "charm_hearts"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 106, 168)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 218, 234)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("banner_shaman",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("ogre",)

    @property
    def description(self) -> str:
        return (
            "Wreathes a foe in drifting crimson hearts, bending its loyalty to the caster "
            "until the enchantment breaks and old grudges return."
        )


class ApprenticeDispel(NonProjectileSpell):
    """Apprentice-rank unravelling: strips an enemy's enchantments, or washes the afflictions off a friend."""

    @property
    def id(self) -> str:
        return "apprentice_dispel"

    @property
    def name(self) -> str:
        return "Apprentice's Dispel"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "dispel"

    @property
    def target_type(self) -> str:
        return "any"

    @property
    def is_restorative(self) -> bool:
        return False

    @property
    def status_kind(self) -> str:
        return "dispel"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cast_range(self) -> float:
        return 12.0

    @property
    def cooldown(self) -> float:
        return 4.0

    @property
    def max_uses(self) -> int:
        return 6

    @property
    def recharge_seconds(self) -> float | None:
        return 12.0

    @property
    def aura_style(self) -> str:
        return "dispel_burst"

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (255, 244, 190)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 255, 255)

    @property
    def casters(self) -> tuple[str, ...]:
        return ("hierophant",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("ogre",)

    @property
    def description(self) -> str:
        return (
            "Sends a ring of pale gold light rippling outward, stripping away hostile enchantments "
            "from foes or washing curses and hexes from allies."
        )


# =============================================================================
# Bardic Song Spells (Persistent party-wide buffs cast via musical instruments)
# =============================================================================
class SongSpell(NonProjectileSpell):
    """Base class for persistent Bardic Song spells cast through Musical Instrument trinkets.

    Unlike timed Wards, a Song has no finite duration: once performed by a Bard mercenary it
    remains active across the entire party (player + all friendly companions/summons) for as long
    as the Bard is alive, present, and has the instrument equipped. Only one Song can be active
    at a time.
    """

    is_song: bool = True

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "allies"

    @property
    def is_beneficial(self) -> bool:
        return True

    @property
    def aura_style(self) -> str:
        return "song"

    @property
    def icon_style(self) -> str:
        return "song"

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def cast_range(self) -> float:
        return 18.0

    @property
    def cooldown(self) -> float:
        return 4.0

    @property
    def max_uses(self) -> int:
        return 99

    @property
    def recharge_seconds(self) -> float | None:
        return 10.0

    @property
    def buff_duration(self) -> float:
        return 0.0  # Persistent while the Bard is alive & present

    @property
    def persistent_fx(self) -> bool:
        return True

    @property
    def song_stat_deltas(self) -> dict[str, int]:
        return {}

    @property
    def song_resist_bonus(self) -> float:
        return 0.0

    @property
    def song_immunities(self) -> tuple[str, ...]:
        return ()

    @property
    def song_damage_bonus(self) -> int:
        return 0

    @property
    def casters(self) -> tuple[str, ...]:
        return ("merc_bard",)

    @property
    def target_monsters(self) -> tuple[str, ...]:
        return ("merc_bard",)

    def can_cast_on(self, caster_faction: str, target_faction: str, *, is_manual_player: bool = False) -> bool:
        return caster_faction == target_faction


class ApprenticeSongVigor(SongSpell):
    @property
    def id(self) -> str:
        return "apprentice_song_vigor"

    @property
    def name(self) -> str:
        return "Apprentice's Song of Vigor"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.APPRENTICE

    @property
    def song_stat_deltas(self) -> dict[str, int]:
        return {"strength": 2, "dexterity": 2}

    @property
    def song_resist_bonus(self) -> float:
        return 0.10

    @property
    def song_damage_bonus(self) -> int:
        return 1

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (118, 224, 148)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (242, 255, 224)

    @property
    def description(self) -> str:
        return (
            "A lively woodland marching tune that steadies every companion's hand "
            "(+2 STR, +2 DEX, +10% elemental resist, +1 attack damage) while the Bard performs."
        )


class AdeptSongHarmony(SongSpell):
    @property
    def id(self) -> str:
        return "adept_song_harmony"

    @property
    def name(self) -> str:
        return "Adept's Song of Harmony"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def song_stat_deltas(self) -> dict[str, int]:
        return {"strength": 2, "dexterity": 2, "magic": 2, "vitality": 2}

    @property
    def song_resist_bonus(self) -> float:
        return 0.20

    @property
    def song_immunities(self) -> tuple[str, ...]:
        return ("sleep",)

    @property
    def song_damage_bonus(self) -> int:
        return 1

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (112, 206, 248)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (244, 252, 255)

    @property
    def description(self) -> str:
        return (
            "An uplifting chordal ballad weaving the whole party into unison "
            "(+2 all stats, +20% elemental resist, Sleep immunity) while the Bard performs."
        )


class ArchmageSongPeace(SongSpell):
    @property
    def id(self) -> str:
        return "archmage_song_peace"

    @property
    def name(self) -> str:
        return "Archwizard's Song of Peace"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ARCHMAGE

    @property
    def song_stat_deltas(self) -> dict[str, int]:
        return {"magic": 3, "vitality": 3}

    @property
    def song_resist_bonus(self) -> float:
        return 0.30

    @property
    def song_immunities(self) -> tuple[str, ...]:
        return ("charm", "dread", "sleep")

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (248, 214, 108)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 252, 232)

    @property
    def description(self) -> str:
        return (
            "A serene, resonant melody that calms minds and wards every companion against "
            "manipulation (+3 MAG, +3 VIT, +30% elemental resist, Charm/Dread/Sleep immunity) while the Bard performs."
        )


class WizardSongTriumph(SongSpell):
    @property
    def id(self) -> str:
        return "wizard_song_triumph"

    @property
    def name(self) -> str:
        return "Wizard's Song of Triumph"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.WIZARD

    @property
    def song_stat_deltas(self) -> dict[str, int]:
        return {"strength": 4, "dexterity": 4, "magic": 4, "vitality": 4}

    @property
    def song_resist_bonus(self) -> float:
        return 0.35

    @property
    def song_immunities(self) -> tuple[str, ...]:
        return ("charm", "dread", "sleep", "poison")

    @property
    def song_damage_bonus(self) -> int:
        return 2

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (246, 178, 255)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 248, 214)

    @property
    def description(self) -> str:
        return (
            "A soaring mythic anthem that elevates every ally in the party "
            "(+4 all stats, +35% elemental resist, +2 attack damage, Charm/Dread/Sleep/Poison immunity) while the Bard performs."
        )


SONG_SPELL_IDS: tuple[str, ...] = (
    "apprentice_song_vigor",
    "adept_song_harmony",
    "archmage_song_peace",
    "wizard_song_triumph",
)


class MorphSpell(NonProjectileSpell):
    """Persistent self-transformation spell (Werebear, Cheetah, etc.).

    Remains active until the player right-clicks its status icon (or is knocked out / shifts into
    another Morph). While morphed, the caster cannot cast spells or wield weapons — fighting solely
    with natural claws — while still able to drink potions.
    """

    @property
    def school(self) -> str:
        return "buff"

    @property
    def effect_type(self) -> str:
        return "buff"

    @property
    def target_type(self) -> str:
        return "self"

    @property
    def is_beneficial(self) -> bool:
        return True

    @property
    def player_only(self) -> bool:
        return True

    @property
    def min_damage(self) -> int:
        return 0

    @property
    def max_damage(self) -> int:
        return 0

    @property
    def cooldown(self) -> float:
        return 3.0

    @property
    def max_uses(self) -> int:
        return 3

    @property
    def recharge_seconds(self) -> float | None:
        return 30.0

    @property
    def projectile_speed(self) -> float:
        return 0.0

    @property
    def buff_duration(self) -> float:
        return 9999.0

    @property
    def is_persistent_buff(self) -> bool:
        return True

    @property
    def persistent_fx(self) -> bool:
        return False

    @property
    def aura_style(self) -> str:
        return "morph"

    @property
    def morph_form(self) -> str:
        return ""

    @property
    def morph_stat_deltas(self) -> dict[str, int]:
        return {}

    @property
    def morph_physical_reduction(self) -> int:
        return 0

    @property
    def morph_speed_multiplier(self) -> float:
        return 1.0

    @property
    def morph_block_reduction(self) -> int:
        return 0

    @property
    def morph_threat_multiplier(self) -> float:
        return 1.0

    @property
    def morph_claw_name(self) -> str:
        return "Claws"

    @property
    def morph_claw_damage(self) -> tuple[int, int]:
        return (4, 7)

    @property
    def morph_claw_cooldown(self) -> float:
        return 0.55

    @property
    def morph_claw_swing_duration(self) -> float:
        return 0.24

    @property
    def morph_claw_range(self) -> float:
        return 2.5

    @property
    def morph_claw_arc_deg(self) -> float:
        return 85.0

    @property
    def morph_claw_knockback(self) -> float:
        return 1.2

    @property
    def morph_claw_is_finesse(self) -> bool:
        return False


class AdeptMorphCheetah(MorphSpell):
    """Adept-rank shapeshift: swift spotted Cheetah for scouting, kiting, and rapid claw strikes."""

    @property
    def id(self) -> str:
        return "adept_morph_cheetah"

    @property
    def name(self) -> str:
        return "Adept's Morph: Cheetah"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def icon_style(self) -> str:
        return "morph_cheetah"

    @property
    def morph_form(self) -> str:
        return "cheetah"

    @property
    def morph_stat_deltas(self) -> dict[str, int]:
        return {"dexterity": 4}

    @property
    def morph_speed_multiplier(self) -> float:
        return 1.45

    @property
    def morph_claw_name(self) -> str:
        return "Cheetah Claws"

    @property
    def morph_claw_damage(self) -> tuple[int, int]:
        return (3, 6)

    @property
    def morph_claw_cooldown(self) -> float:
        return 0.38

    @property
    def morph_claw_swing_duration(self) -> float:
        return 0.18

    @property
    def morph_claw_range(self) -> float:
        return 2.4

    @property
    def morph_claw_arc_deg(self) -> float:
        return 75.0

    @property
    def morph_claw_knockback(self) -> float:
        return 0.7

    @property
    def morph_claw_is_finesse(self) -> bool:
        return True

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (232, 184, 72)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (255, 236, 174)

    @property
    def description(self) -> str:
        return (
            "Transforms the caster into a swift spotted Cheetah (+4 DEX, +45% move speed, "
            "rapid natural claw strikes) until dismissed. "
            "Cannot cast spells or wield weapons while morphed; potions may still be used."
        )


class AdeptMorphWerebear(MorphSpell):
    """Adept-rank shapeshift: towering bipedal Werebear tank with heavy claws and forearm blocking."""

    @property
    def id(self) -> str:
        return "adept_morph_werebear"

    @property
    def name(self) -> str:
        return "Adept's Morph: Werebear"

    @property
    def rank(self) -> SpellRank:
        return SpellRank.ADEPT

    @property
    def icon_style(self) -> str:
        return "morph_werebear"

    @property
    def morph_form(self) -> str:
        return "werebear"

    @property
    def morph_stat_deltas(self) -> dict[str, int]:
        return {"strength": 5, "vitality": 6}

    @property
    def morph_physical_reduction(self) -> int:
        return 3

    @property
    def morph_speed_multiplier(self) -> float:
        return 0.94

    @property
    def morph_block_reduction(self) -> int:
        return 5

    @property
    def morph_threat_multiplier(self) -> float:
        return 2.0

    @property
    def morph_claw_name(self) -> str:
        return "Werebear Claws"

    @property
    def morph_claw_damage(self) -> tuple[int, int]:
        return (6, 11)

    @property
    def morph_claw_cooldown(self) -> float:
        return 0.72

    @property
    def morph_claw_swing_duration(self) -> float:
        return 0.30

    @property
    def morph_claw_range(self) -> float:
        return 2.85

    @property
    def morph_claw_arc_deg(self) -> float:
        return 110.0

    @property
    def morph_claw_knockback(self) -> float:
        return 2.4

    @property
    def morph_claw_is_finesse(self) -> bool:
        return False

    @property
    def color_rgb(self) -> tuple[int, int, int]:
        return (138, 92, 56)

    @property
    def core_rgb(self) -> tuple[int, int, int]:
        return (224, 198, 156)

    @property
    def description(self) -> str:
        return (
            "Transforms the caster into a towering bipedal Werebear (+5 STR, +6 VIT, -3 physical "
            "damage taken, forearm blocking, sweeping natural claws, 2x threat) until dismissed. "
            "Cannot cast spells or wield weapons while morphed; potions may still be used."
        )


MORPH_SPELL_IDS: tuple[str, ...] = (
    "adept_morph_cheetah",
    "adept_morph_werebear",
)


from assets.magic.arsenal import ARSENAL  # noqa: E402  (needs the classes above)

SPELL_CATALOG: dict[str, MagicAttack] = {
    **ARSENAL,
    "adept_bone_stir": AdeptBoneStir(),
    "archmage_shambling_wake": ArchmageShamblingWake(),
    "apprentice_song_vigor": ApprenticeSongVigor(),
    "adept_song_harmony": AdeptSongHarmony(),
    "archmage_song_peace": ArchmageSongPeace(),
    "wizard_song_triumph": WizardSongTriumph(),
    "adept_morph_cheetah": AdeptMorphCheetah(),
    "adept_morph_werebear": AdeptMorphWerebear(),
    "adept_fiddle": AdeptFiddle(),
    "wizard_disengage": WizardDisengage(),
    "apprentice_magic_bolt": ApprenticeMagicBolt(),
    "apprentice_tidal_bolt": ApprenticeTidalBolt(),
    "adept_magic_bolt": AdeptMagicBolt(),
    "apprentice_ember_bolt": ApprenticeEmberBolt(),
    "adept_fireball": AdeptFireball(),
    "archmage_flame_field": ArchmageFlameField(),
    "wizard_flame_wall": WizardFlameWall(),
    "apprentice_holy_bolt": ApprenticeHolyBolt(),
    "adept_holy_bolt": AdeptHolyBolt(),
    "archmage_smite": ArchmageSmite(),
    "adept_bolt": AdeptBolt(),
    "adept_void": AdeptVoid(),
    "archmage_chain_lightning": ArchmageChainLightning(),
    "archmage_nova": ArchmageNova(),
    "archmage_entropic_decay": ArchmageEntropicDecay(),
    "adept_enrage": AdeptEnrage(),
    "archmage_enrage": ArchmageEnrage(),
    "adept_slow": AdeptSlow(),
    "apprentice_haste": ApprenticeHaste(),
    "apprentice_candlelight": ApprenticeCandlelight(),
    "adept_illuminate": AdeptIlluminate(),
    "archmage_haste": ArchmageHaste(),
    "archmage_stop": ArchmageStop(),
    "wizard_unwind": WizardUnwind(),
    "wizard_portal": WizardPortal(),
    "apprentice_envenom": ApprenticeEnvenom(),
    "archmage_venom_mist": ArchmageVenomMist(),
    "adept_hex_of_frailty": AdeptHexOfFrailty(),
    "archmage_silence": ArchmageSilence(),
    "adept_lullaby": AdeptLullaby(),
    "adept_dread": AdeptDread(),
    "archmage_charm": ArchmageCharm(),
    "apprentice_dispel": ApprenticeDispel(),
    "adept_fervor": AdeptFervor(),
    "apprentice_heal": ApprenticeHeal(),
    "apprentice_bless": ApprenticeBless(),
    "apprentice_regen": ApprenticeRegen(),
    "apprentice_ward_fire": ApprenticeWardFire(),
    "adept_ward_fire": AdeptWardFire(),
    "archmage_ward_fire": ArchmageWardFire(),
    "apprentice_ward_water": ApprenticeWardWater(),
    "adept_ward_water": AdeptWardWater(),
    "archmage_ward_water": ArchmageWardWater(),
    "apprentice_ward_shadow": ApprenticeWardShadow(),
    "adept_ward_shadow": AdeptWardShadow(),
    "archmage_ward_shadow": ArchmageWardShadow(),
    "apprentice_summon_skeleton": ApprenticeSummonSkeleton(),
    "apprentice_summon_zombie": ApprenticeSummonZombie(),
    "adept_summon_bear": AdeptSummonBear(),
    "adept_summon_gargoyle": AdeptSummonGargoyle(),
    "archmage_summon_fiend": ArchmageSummonFiend(),
    "archmage_summon_stone_golem": ArchmageSummonStoneGolem(),
    "archmage_totem_flame": ArchmageTotemFlame(),
    "wizard_summon_undead_cleric": WizardSummonUndeadCleric(),
}

MAGIC_CATALOG: dict[str, MagicAttack] = {
    "magic_bolt": MagicBolt(),
    "spore_bolt": SporeBolt(),
    **SPELL_CATALOG,
}


# Minimum seconds between any two spell casts by the same hostile monster (shared across its slots).
MONSTER_GCD_SECONDS: float = 1.2

# Signature spells no explorer, mercenary or piece of gear can ever learn.
MONSTER_ONLY_SPELL_IDS: frozenset[str] = frozenset({"adept_bone_stir", "archmage_shambling_wake"})


class SpellSlot:
    """Tracks per-spell usage charges, cast cooldown, and optional recharge for a `MagicAttack`."""

    def __init__(
        self,
        attack: MagicAttack,
        max_uses: int | None = None,
        recharge_seconds: float | None = ...,  # type: ignore[assignment]
    ) -> None:
        self.attack: MagicAttack = attack
        self.max_uses: int = max(1, attack.max_uses if max_uses is None else int(max_uses))
        self.uses_remaining: int = self.max_uses
        self.recharge_seconds: float | None = (
            attack.recharge_seconds if recharge_seconds is ... else recharge_seconds
        )
        self._cooldown_timer: float = 0.0
        self.recharge_timer: float = 0.0
        self._cast_seq: int = 0
        # Optional caster sharing a global cooldown (`cast_gcd` attribute) across all its slots.
        self.gcd_owner = None
        # Monster that owns this slot once it has been silenced; see `Monster._bind_silence`.
        self.silence_owner = None

    @property
    def cooldown_timer(self) -> float:
        return self._cooldown_timer

    @cooldown_timer.setter
    def cooldown_timer(self, value: float) -> None:
        """Setting a positive cooldown means a cast just happened: start the owner's GCD."""
        self._cooldown_timer = value
        owner = self.gcd_owner
        if owner is not None and value > 0.0:
            owner.cast_gcd = max(float(getattr(owner, "cast_gcd", 0.0)), MONSTER_GCD_SECONDS)

    @property
    def can_cast(self) -> bool:
        if self.silence_owner is not None and self.silence_owner.is_silenced:
            return False
        owner = self.gcd_owner
        if owner is not None and getattr(owner, "cast_gcd", 0.0) > 0.0:
            return False
        return self.uses_remaining > 0 and self._cooldown_timer <= 0.0

    @property
    def is_depleted(self) -> bool:
        return self.uses_remaining <= 0

    def tick(self, dt: float) -> None:
        dt = max(0.0, dt)
        if self._cooldown_timer > 0.0:
            self._cooldown_timer = max(0.0, self._cooldown_timer - dt)
        if self.uses_remaining < self.max_uses and self.recharge_seconds is not None and self.recharge_seconds > 0.0:
            self.recharge_timer += dt
            while self.recharge_timer >= self.recharge_seconds and self.uses_remaining < self.max_uses:
                self.recharge_timer -= self.recharge_seconds
                self.uses_remaining += 1
            if self.uses_remaining >= self.max_uses:
                self.recharge_timer = 0.0

    def try_cast(
        self,
        owner_id: str,
        owner_name: str,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        rng: random.Random | None = None,
    ) -> list[MagicProjectile]:
        if not self.can_cast:
            return []
        self.uses_remaining -= 1
        self.cooldown_timer = self.attack.cooldown
        self._cast_seq += 1
        return self.attack.cast(
            owner_id=owner_id,
            owner_name=owner_name,
            origin=origin,
            target=target,
            seq=self._cast_seq,
            rng=rng,
        )

    def restore(self, amount: int | None = None) -> None:
        if amount is None:
            self.uses_remaining = self.max_uses
            self.recharge_timer = 0.0
        else:
            self.uses_remaining = min(self.max_uses, self.uses_remaining + max(0, int(amount)))
            if self.uses_remaining >= self.max_uses:
                self.recharge_timer = 0.0
