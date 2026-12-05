"""Engine-agnostic Magic Attacks, MagicProjectiles, and per-spell charge tracking (`SpellSlot`).

Add new spells (Fireball, FrostBolt, ArcaneSpread) by subclassing `MagicAttack`
and registering an instance in `MAGIC_CATALOG`.
"""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum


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
        """Broad spell category: 'projectile' | 'buff' | 'healing'."""
        return "projectile"

    @property
    def effect_type(self) -> str:
        """Primary combat role: 'damage' | 'buff' | 'healing'."""
        return "damage"

    @property
    def healing_min(self) -> int:
        return 0

    @property
    def healing_max(self) -> int:
        return 0

    @property
    def buff_duration(self) -> float:
        return 0.0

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
        """Who this spell affects: 'enemy' | 'allies' | 'self'."""
        return "enemy"

    @property
    def target_monsters(self) -> tuple[str, ...]:
        """Monster species_ids typically targeted by ally-buff spells (for wiki showcase)."""
        return ()

    @property
    def description(self) -> str:
        return ""

    def roll_damage(self, rng: random.Random | None = None) -> int:
        r = rng or random
        return r.randint(self.min_damage, self.max_damage)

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
        return ("mage",)

    @property
    def description(self) -> str:
        return "An entry-rank bolt of condensed arcane violet energy hurled from a caster's staff."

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
    def id(self) -> str:
        return "apprentice_magic_bolt"

    @property
    def name(self) -> str:
        return "Apprentice's Magic Bolt"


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
        return 2

    @property
    def max_damage(self) -> int:
        return 3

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
        return ("ogre_mage",)

    @property
    def description(self) -> str:
        return "A stronger Adept-tier arcane bolt infused with searing amber force, flying faster and hitting harder than the Apprentice variant."


class AdeptEnrage(MagicAttack):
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
        return 1.35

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
        return "A crimson shamanic battle-chant that surges through nearby allies, boosting their strike power and movement speed for 9 seconds."

    def cast(
        self,
        owner_id: str,
        owner_name: str,
        origin: tuple[float, float, float],
        target: tuple[float, float, float],
        seq: int = 1,
        rng: random.Random | None = None,
    ) -> list[MagicProjectile]:
        return []


class SporeBolt(MagicBolt):
    """Golden-yellow spore magic bolt cast by Mushroom Hollow mushroom monsters."""

    @property
    def id(self) -> str:
        return "spore_bolt"

    @property
    def name(self) -> str:
        return "Spore Bolt"

    @property
    def casters(self) -> tuple[str, ...]:
        return ("mushroom",)


# Primary ranked Spell Taxonomy catalog (exported to the Explorer's Guide Spells tab)
SPELL_CATALOG: dict[str, MagicAttack] = {
    "apprentice_magic_bolt": ApprenticeMagicBolt(),
    "adept_magic_bolt": AdeptMagicBolt(),
    "adept_enrage": AdeptEnrage(),
}

MAGIC_CATALOG: dict[str, MagicAttack] = {
    "magic_bolt": MagicBolt(),
    "spore_bolt": SporeBolt(),
    **SPELL_CATALOG,
}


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
        self.cooldown_timer: float = 0.0
        self.recharge_timer: float = 0.0
        self._cast_seq: int = 0

    @property
    def can_cast(self) -> bool:
        return self.uses_remaining > 0 and self.cooldown_timer <= 0.0

    @property
    def is_depleted(self) -> bool:
        return self.uses_remaining <= 0

    def tick(self, dt: float) -> None:
        dt = max(0.0, dt)
        if self.cooldown_timer > 0.0:
            self.cooldown_timer = max(0.0, self.cooldown_timer - dt)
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
