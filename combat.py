"""Engine-agnostic Weapons, Magic Attacks, Monsters, and Combat system for mesa-adventure.

Designed for clean extensibility:
  - `Weapon` is an abstract base class for physical attacks (`damage_type = "physical"`);
    add new weapons (Mace, Bow, Whip, SunBlade) by subclassing `Weapon` and registering in `WEAPON_CATALOG`.
  - `MagicAttack` is an abstract base class for magical attacks (`damage_type = "magic"`)
    with per-spell charge limits tracked via `SpellSlot`; add new spells (MagicBolt, Fireball,
    FrostBolt, ArcaneSpread) by subclassing `MagicAttack` and registering in `MAGIC_CATALOG`.
  - `Monster` is an abstract base class supporting `"passive"` (only fights if provoked)
    and `"aggressive"` (engages whenever the player enters sight range) temperaments;
    add new monsters by subclassing `Monster` and registering in `MONSTER_TYPES`.
  - `CombatController` manages player HP, weapon swings, magic projectiles, hit-arc contact
    checks, knockback, monster aggro/AI ticks, and combat events.
"""
from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


# =============================================================================
# 1. EXTENDABLE WEAPON SYSTEM
# =============================================================================

class Weapon(ABC):
    """Abstract base class for all player weapons."""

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


class ShortSword(Weapon):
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


WEAPON_CATALOG: dict[str, Weapon] = {
    "short_sword": ShortSword(),
}


# =============================================================================
# 2. EXTENDABLE MAGIC ATTACK SYSTEM (PER-SPELL CHARGES)
# =============================================================================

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
        return "Magic Bolt"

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


MAGIC_CATALOG: dict[str, MagicAttack] = {
    "magic_bolt": MagicBolt(),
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


# =============================================================================
# 3. EXTENDABLE MONSTER SYSTEM
# =============================================================================


class Monster(ABC):
    """Abstract base class for non-playable monsters (passive or aggressive)."""

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        if temperament not in ("passive", "aggressive"):
            raise ValueError(f"Unsupported monster temperament: {temperament!r}")

        self.id: str = monster_id
        self.temperament: str = temperament
        self.home_x: float = x
        self.home_z: float = z
        self.x: float = x
        self.y: float = y
        self.z: float = z
        self.vx: float = 0.0
        self.vz: float = 0.0
        self.facing_deg: float = facing_deg

        self.hp: int = self.max_hp
        self.engaged: bool = False
        self.walk_phase: float = 0.0
        self.speed_ratio: float = 0.0

        self.hit_flash_timer: float = 0.0
        self.attack_cooldown_timer: float = 0.0
        self.attack_swing_timer: float = 0.0
        self.death_timer: float = 0.0
        self.removed: bool = False
        self._pending_projectiles: list[MagicProjectile] = []

        self._rng = random.Random(seed ^ hash(monster_id))
        self._wander_x: float = x
        self._wander_z: float = z
        self._wander_wait: float = self._rng.uniform(0.8, 2.6)

    @property
    @abstractmethod
    def species_id(self) -> str:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def max_hp(self) -> int:
        ...

    @property
    def move_speed(self) -> float:
        return 2.75

    @property
    def wander_speed(self) -> float:
        return 1.25

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def leash_range(self) -> float:
        return 20.0

    @property
    def attack_range(self) -> float:
        return 1.85

    @property
    def attack_damage(self) -> int:
        return 1

    @property
    def attack_cooldown(self) -> float:
        return 1.35

    @property
    def collision_radius(self) -> float:
        return 0.42

    @property
    def alive(self) -> bool:
        return self.hp > 0

    def pop_projectiles(self) -> list[MagicProjectile]:
        """Drain any newly fired projectiles queued by this monster during its AI tick."""
        if not self._pending_projectiles:
            return []
        out = list(self._pending_projectiles)
        self._pending_projectiles.clear()
        return out

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """Apply damage, provoke passive monsters into combat, and return `(damage_dealt, killed)`."""
        if not self.alive:
            return 0, False

        dmg = max(1, int(amount))
        actual = min(self.hp, dmg)
        self.hp -= actual
        self.engaged = True
        self.hit_flash_timer = 0.24

        dx = self.x - from_x
        dz = self.z - from_z
        dist = math.hypot(dx, dz)
        if dist > 1e-4:
            self.vx = (dx / dist) * knockback
            self.vz = (dz / dist) * knockback

        killed = self.hp <= 0
        if killed:
            self.death_timer = 0.0
            self.speed_ratio = 0.0
        return actual, killed

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Advance monster AI, movement, collisions, and melee strikes. Returns damage dealt to player."""
        dt = min(dt, 0.05)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_cooldown_timer > 0.0:
            self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)

        if not self.alive:
            self.death_timer += dt
            # Apply knockback slide briefly as it topples
            if self.death_timer < 0.30:
                nx = self.x + self.vx * dt
                nz = self.z + self.vz * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                self.x, self.z = nx, nz
                self.y = world.sample_ground(self.x, self.z)[0]
                damp = math.exp(-8.0 * dt)
                self.vx *= damp
                self.vz *= damp
            if self.death_timer >= 1.25:
                self.removed = True
            return 0

        dx_p = px - self.x
        dz_p = pz - self.z
        dist_p = math.hypot(dx_p, dz_p)
        dist_home = math.hypot(self.x - self.home_x, self.z - self.home_z)

        # Aggro check: aggressive monsters engage immediately when player is in sight
        if player_alive and self.temperament == "aggressive" and dist_p <= self.sight_range:
            self.engaged = True
        elif not player_alive or dist_p > self.leash_range or dist_home > self.leash_range * 1.4:
            self.engaged = False

        damage_to_player = 0
        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0

        if self.engaged and player_alive:
            if dist_p > 1e-4:
                self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
            if dist_p > self.attack_range * 0.86:
                wish_x = dx_p / max(1e-4, dist_p)
                wish_z = dz_p / max(1e-4, dist_p)
                target_speed = self.move_speed
            if dist_p <= self.attack_range and self.attack_cooldown_timer <= 0.0:
                self.attack_cooldown_timer = self.attack_cooldown
                self.attack_swing_timer = 0.30
                damage_to_player = self.attack_damage
        else:
            # Calm idle wandering around home anchor
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.65:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    ang = self._rng.uniform(0.0, 2.0 * math.pi)
                    rad = self._rng.uniform(1.2, 4.2)
                    self._wander_x = self.home_x + math.cos(ang) * rad
                    self._wander_z = self.home_z + math.sin(ang) * rad
                    self._wander_wait = self._rng.uniform(1.8, 4.5)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                diff = _wrap_deg(tgt_deg - self.facing_deg)
                self.facing_deg = _wrap_deg(self.facing_deg + diff * (1.0 - math.exp(-7.0 * dt)))

        # Smooth velocity blend (preserves knockback impulses cleanly!)
        blend = 1.0 - math.exp(-7.5 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
        gy, in_water = world.sample_ground(nx, nz)
        # Keep non-aquatic monsters out of deep water or steep cliff jumps
        if in_water or abs(gy - self.y) > 0.95:
            nx, nz = self.x, self.z
            self.vx *= -0.25
            self.vz *= -0.25
            gy = world.sample_ground(nx, nz)[0]
            if not self.engaged:
                self._wander_x, self._wander_z = self.home_x, self.home_z

        self.x, self.y, self.z = nx, gy, nz
        h_spd = math.hypot(self.vx, self.vz)
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.2:
            self.walk_phase += dt * (4.5 + h_spd * 1.65)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)

        return damage_to_player


class Skeleton(Monster):
    """Cartoony bony skeleton monster with 5 HP (can be passive or aggressive)."""

    @property
    def species_id(self) -> str:
        return "skeleton"

    @property
    def name(self) -> str:
        return "Skeleton"

    @property
    def max_hp(self) -> int:
        return 5

    @property
    def move_speed(self) -> float:
        return 2.9

    @property
    def sight_range(self) -> float:
        return 11.0

    @property
    def attack_damage(self) -> int:
        return 1


class Zombie(Monster):
    """Shambling, ghoulish undead brute: slower than a Skeleton, but tougher with 10 HP."""

    @property
    def species_id(self) -> str:
        return "zombie"

    @property
    def name(self) -> str:
        return "Zombie"

    @property
    def max_hp(self) -> int:
        return 10

    @property
    def move_speed(self) -> float:
        return 1.75

    @property
    def wander_speed(self) -> float:
        return 0.78

    @property
    def sight_range(self) -> float:
        return 10.5

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.65


class Mage(Monster):
    """Crowned, purple-caped skeletal spellcaster that casts ranged `MagicAttack`s with per-spell charges."""

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
        spell: MagicAttack | None = None,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )
        self.spell_slot: SpellSlot = SpellSlot(spell or MagicBolt())

    @property
    def species_id(self) -> str:
        return "mage"

    @property
    def name(self) -> str:
        return "Mage"

    @property
    def max_hp(self) -> int:
        return 5

    @property
    def move_speed(self) -> float:
        return 2.55

    @property
    def sight_range(self) -> float:
        return 13.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return self.spell_slot.attack.cast_range

    @property
    def preferred_range(self) -> float:
        return 8.0

    @property
    def retreat_range(self) -> float:
        return 4.2

    @property
    def attack_damage(self) -> int:
        return self.spell_slot.attack.max_damage

    @property
    def attack_cooldown(self) -> float:
        return self.spell_slot.attack.cooldown

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Advance ranged Mage AI: keeps casting distance and casts from `self.spell_slot`."""
        dt = min(dt, 0.05)

        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_swing_timer > 0.0:
            self.attack_swing_timer = max(0.0, self.attack_swing_timer - dt)
        self.spell_slot.tick(dt)
        self.attack_cooldown_timer = self.spell_slot.cooldown_timer

        if not self.alive:
            self.death_timer += dt
            if self.death_timer < 0.30:
                nx = self.x + self.vx * dt
                nz = self.z + self.vz * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
                self.x, self.z = nx, nz
                self.y = world.sample_ground(self.x, self.z)[0]
                damp = math.exp(-8.0 * dt)
                self.vx *= damp
                self.vz *= damp
            if self.death_timer >= 1.25:
                self.removed = True
            return 0

        dx_p = px - self.x
        dz_p = pz - self.z
        dist_p = math.hypot(dx_p, dz_p)
        dist_home = math.hypot(self.x - self.home_x, self.z - self.home_z)

        if player_alive and self.temperament == "aggressive" and dist_p <= self.sight_range:
            self.engaged = True
        elif not player_alive or dist_p > self.leash_range or dist_home > self.leash_range * 1.4:
            self.engaged = False

        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0

        if self.engaged and player_alive:
            if dist_p > 1e-4:
                self.facing_deg = math.degrees(math.atan2(dx_p, dz_p))
            inv_d = 1.0 / max(1e-4, dist_p)
            dir_x = dx_p * inv_d
            dir_z = dz_p * inv_d

            if dist_p > self.preferred_range and not self.spell_slot.is_depleted:
                wish_x, wish_z = dir_x, dir_z
                target_speed = self.move_speed
            elif dist_p < self.retreat_range or (self.spell_slot.is_depleted and dist_p < self.preferred_range):
                # Back away gently when the player closes in or while waiting for charges to recover
                wish_x, wish_z = -dir_x, -dir_z
                target_speed = self.move_speed * 0.72

            if dist_p <= self.attack_range and self.spell_slot.can_cast:
                origin = (self.x + dir_x * 0.55, self.y + 1.18, self.z + dir_z * 0.55)
                target = (px, world.sample_ground(px, pz)[0] + 0.95, pz)
                spawned = self.spell_slot.try_cast(
                    owner_id=self.id,
                    owner_name=self.name,
                    origin=origin,
                    target=target,
                    rng=self._rng,
                )
                if spawned:
                    self.attack_swing_timer = 0.38
                    self.attack_cooldown_timer = self.spell_slot.cooldown_timer
                    self._pending_projectiles.extend(spawned)
        else:
            wdx = self._wander_x - self.x
            wdz = self._wander_z - self.z
            wdist = math.hypot(wdx, wdz)
            if wdist < 0.65:
                self._wander_wait -= dt
                if self._wander_wait <= 0.0:
                    ang = self._rng.uniform(0.0, 2.0 * math.pi)
                    rad = self._rng.uniform(1.2, 4.2)
                    self._wander_x = self.home_x + math.cos(ang) * rad
                    self._wander_z = self.home_z + math.sin(ang) * rad
                    self._wander_wait = self._rng.uniform(1.8, 4.5)
            else:
                wish_x = wdx / wdist
                wish_z = wdz / wdist
                target_speed = self.wander_speed
                tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
                diff = _wrap_deg(tgt_deg - self.facing_deg)
                self.facing_deg = _wrap_deg(self.facing_deg + diff * (1.0 - math.exp(-7.0 * dt)))

        blend = 1.0 - math.exp(-7.5 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        nx, nz = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
        gy, in_water = world.sample_ground(nx, nz)
        if in_water or abs(gy - self.y) > 0.95:
            nx, nz = self.x, self.z
            self.vx *= -0.25
            self.vz *= -0.25
            gy = world.sample_ground(nx, nz)[0]
            if not self.engaged:
                self._wander_x, self._wander_z = self.home_x, self.home_z

        self.x, self.y, self.z = nx, gy, nz
        h_spd = math.hypot(self.vx, self.vz)
        self.speed_ratio = min(1.0, h_spd / max(0.5, self.move_speed))
        if h_spd > 0.2:
            self.walk_phase += dt * (4.5 + h_spd * 1.65)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)

        return 0


@dataclass
class LootDropItem:
    """Visual treasure item that pops out of a broken LootChest onto the floor."""

    kind: str  # "sword" | "gold" | "ruby" | "emerald" | "sapphire" | "amethyst" | "chalice" | "relic"
    vx: float
    vy: float
    vz: float
    spin_speed: float
    x: float = 0.0
    y: float = 0.5
    z: float = 0.0
    landed: bool = False
    bounced: bool = False


_LOOT_KINDS: tuple[str, ...] = (
    "gold",
    "gold",
    "ruby",
    "emerald",
    "sapphire",
    "amethyst",
    "sword",
    "chalice",
    "relic",
)


class LootChest(Monster):
    """Breakable metal treasure chest: 1 HP, passive, immobile, bursts with random loot when shattered."""

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="passive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.dropped_loot: list[LootDropItem] = []

    @property
    def species_id(self) -> str:
        return "loot_chest"

    @property
    def name(self) -> str:
        return "Metal Loot Chest"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 0.0

    @property
    def wander_speed(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        return 0

    @property
    def collision_radius(self) -> float:
        return 0.72

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 0.0,
    ) -> tuple[int, bool]:
        """Shatter the chest on first hit and spawn a fountain of random treasure drops!"""
        actual, killed = super().take_damage(amount, from_x, from_z, knockback=0.0)
        self.vx = 0.0
        self.vz = 0.0
        if killed and not self.dropped_loot:
            n_items = self._rng.randint(8, 11)
            # Guarantee at least one weapon, gold stack, and jewel in every chest burst!
            guaranteed = ["sword", "gold", "ruby", "emerald", "chalice"]
            kinds = list(guaranteed) + [self._rng.choice(_LOOT_KINDS) for _ in range(max(0, n_items - len(guaranteed)))]
            self._rng.shuffle(kinds)
            for idx, kind in enumerate(kinds):
                base_ang = (2.0 * math.pi * idx) / len(kinds) + self._rng.uniform(-0.28, 0.28)
                spd = self._rng.uniform(1.65, 3.15)
                self.dropped_loot.append(
                    LootDropItem(
                        kind=kind,
                        vx=math.cos(base_ang) * spd,
                        vy=self._rng.uniform(4.2, 6.4),
                        vz=math.sin(base_ang) * spd,
                        spin_speed=self._rng.uniform(95.0, 210.0),
                        x=self.x,
                        y=self.y + 0.55,
                        z=self.z,
                    )
                )
        return actual, killed

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Chest never moves or attacks; once broken, simulates bouncing loot drops settling on the floor."""
        dt = min(dt, 0.05)
        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)

        if not self.alive:
            self.death_timer += dt
            # Keep chest + scattered loot visible on the sanctum floor (never set removed=True!)
            for item in self.dropped_loot:
                if item.landed:
                    continue
                item.vy -= 14.5 * dt
                nx = item.x + item.vx * dt
                nz = item.z + item.vz * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=0.18)
                item.x, item.z = nx, nz
                item.y += item.vy * dt
                gy = world.sample_ground(item.x, item.z)[0] + 0.14
                if item.y <= gy:
                    item.y = gy
                    if not item.bounced and abs(item.vy) > 1.8:
                        item.bounced = True
                        item.vy = abs(item.vy) * 0.36
                        item.vx *= 0.45
                        item.vz *= 0.45
                    else:
                        item.vy = 0.0
                        item.vx = 0.0
                        item.vz = 0.0
                        item.landed = True
        return 0


MONSTER_TYPES: dict[str, type[Monster]] = {
    "skeleton": Skeleton,
    "zombie": Zombie,
    "mage": Mage,
    "loot_chest": LootChest,
}


def spawn_monster(
    species_id: str,
    monster_id: str,
    x: float,
    z: float,
    y: float = 0.0,
    temperament: str = "aggressive",
    facing_deg: float = 0.0,
    seed: int = 0,
) -> Monster:
    """Factory helper to instantiate any registered monster species by id."""
    cls = MONSTER_TYPES[species_id]
    return cls(
        monster_id=monster_id,
        x=x,
        z=z,
        y=y,
        temperament=temperament,
        facing_deg=facing_deg,
        seed=seed,
    )


# =============================================================================
# 4. COMBAT CONTROLLER
# =============================================================================

@dataclass(frozen=True)
class CombatEvent:
    kind: str               # "hit" | "kill" | "miss" | "player_hurt" | "player_ko"
    damage: int = 0
    damage_type: str = "physical"  # "physical" | "magic"
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    target_name: str = ""
    message: str = ""


class CombatController:
    """Tracks player health, equipped weapon, active swing timing, and monster combat ticks."""

    def __init__(self, weapon: Weapon | None = None, max_hp: int = 20) -> None:
        self.weapon: Weapon = weapon or ShortSword()
        self.max_hp: int = max_hp
        self.hp: int = max_hp

        self.swing_timer: float = 0.0
        self.cooldown_timer: float = 0.0
        self.hurt_grace_timer: float = 0.0
        self.out_of_combat_timer: float = 0.0
        self.total_defeated: int = 0
        self.projectiles: list[MagicProjectile] = []

    def clear_projectiles(self) -> None:
        self.projectiles.clear()

    @property
    def is_swinging(self) -> bool:
        return self.swing_timer > 0.0

    @property
    def swing_progress(self) -> float:
        if self.swing_timer <= 0.0:
            return 0.0
        return 1.0 - (self.swing_timer / max(1e-4, self.weapon.swing_duration))

    def equip(self, weapon: Weapon) -> None:
        self.weapon = weapon
        self.swing_timer = 0.0
        self.cooldown_timer = 0.0

    def try_attack(
        self,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        monsters: list[Monster],
        rng: random.Random | None = None,
    ) -> list[CombatEvent]:
        """Swing the equipped weapon and resolve damage against all contacted alive monsters."""
        if self.cooldown_timer > 0.0:
            return []

        self.swing_timer = self.weapon.swing_duration
        self.cooldown_timer = self.weapon.cooldown
        events: list[CombatEvent] = []

        hit_any = False
        for m in monsters:
            if not m.alive:
                continue
            if self.weapon.can_hit(px, pz, facing_deg, m.x, m.z, target_radius=m.collision_radius):
                hit_any = True
                self.out_of_combat_timer = 0.0
                dmg = self.weapon.roll_damage(rng=rng)
                actual, killed = m.take_damage(dmg, px, pz, knockback=self.weapon.knockback)
                if killed:
                    is_chest = m.species_id == "loot_chest"
                    if not is_chest:
                        self.total_defeated += 1
                    msg_k = (
                        f"Shattered {m.name}! Treasure bursts onto the floor!"
                        if is_chest
                        else f"Defeated {m.name} with {self.weapon.name} (-{actual} dmg)!"
                    )
                    events.append(
                        CombatEvent(
                            kind="kill",
                            damage=actual,
                            x=m.x,
                            y=m.y + 1.5,
                            z=m.z,
                            target_name=m.name,
                            message=msg_k,
                        )
                    )
                else:
                    events.append(
                        CombatEvent(
                            kind="hit",
                            damage=actual,
                            x=m.x,
                            y=m.y + 1.5,
                            z=m.z,
                            target_name=m.name,
                            message=f"Hit {m.name} for {actual} damage ({m.hp}/{m.max_hp} HP)",
                        )
                    )

        if not hit_any:
            events.append(CombatEvent(kind="miss", x=px, y=py + 1.0, z=pz))
        return events

    def _apply_player_damage(
        self,
        dmg_in: int,
        attacker_name: str,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        events: list[CombatEvent],
        verb: str = "struck",
        damage_type: str = "physical",
    ) -> None:
        if dmg_in <= 0 or self.hurt_grace_timer > 0.0:
            return
        self.hurt_grace_timer = 0.65
        self.out_of_combat_timer = 0.0
        self.hp = max(0, self.hp - dmg_in)
        if self.hp <= 0:
            self.hp = self.max_hp
            self.projectiles.clear()
            # Disengage nearby monsters on recovery
            for om in monsters:
                om.engaged = False
            events.append(
                CombatEvent(
                    kind="player_ko",
                    damage=dmg_in,
                    damage_type=damage_type,
                    x=px,
                    y=py + 1.5,
                    z=pz,
                    target_name=attacker_name,
                    message=f"Knocked out by {attacker_name}! Recovered at full HP.",
                )
            )
        else:
            events.append(
                CombatEvent(
                    kind="player_hurt",
                    damage=dmg_in,
                    damage_type=damage_type,
                    x=px,
                    y=py + 1.5,
                    z=pz,
                    target_name=attacker_name,
                    message=f"{attacker_name} {verb} you for -{dmg_in} HP ({self.hp}/{self.max_hp})",
                )
            )

    def update(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        world,
    ) -> list[CombatEvent]:
        """Tick weapon timers, monster AI, ranged magic bolts, incoming damage, and passive regen."""
        dt = min(dt, 0.05)
        events: list[CombatEvent] = []

        if self.swing_timer > 0.0:
            self.swing_timer = max(0.0, self.swing_timer - dt)
        if self.cooldown_timer > 0.0:
            self.cooldown_timer = max(0.0, self.cooldown_timer - dt)
        if self.hurt_grace_timer > 0.0:
            self.hurt_grace_timer = max(0.0, self.hurt_grace_timer - dt)

        any_engaged = False
        for m in monsters:
            if m.removed:
                continue
            if m.alive and m.engaged:
                any_engaged = True
            dmg_in = m.update_ai(dt, px, pz, world, player_alive=(self.hp > 0))
            new_bolts = m.pop_projectiles()
            if new_bolts:
                self.projectiles.extend(new_bolts)
            if dmg_in > 0:
                self._apply_player_damage(dmg_in, m.name, px, py, pz, monsters, events, verb="struck")

        # Advance active ranged MagicProjectiles and check wall/player collisions
        alive_bolts: list[MagicProjectile] = []
        for bolt in self.projectiles:
            if not bolt.alive:
                continue
            bolt.age += dt
            if bolt.age >= bolt.max_age:
                bolt.alive = False
                continue
            bolt.x += bolt.vx * dt
            bolt.y += bolt.vy * dt
            bolt.z += bolt.vz * dt

            # Stop projectile if it hits a wall, pillar, boulder, or ground
            rx, rz = world.resolve_collisions(bolt.x, bolt.z, player_radius=bolt.radius)
            gy, _ = world.sample_ground(bolt.x, bolt.z)
            if math.hypot(rx - bolt.x, rz - bolt.z) > 0.05 or bolt.y <= gy + 0.05:
                bolt.alive = False
                continue

            # Player hit check
            if math.hypot(bolt.x - px, bolt.z - pz) <= (bolt.radius + 0.48) and abs(bolt.y - (py + 0.95)) <= 1.15:
                bolt.alive = False
                self._apply_player_damage(
                    bolt.damage,
                    bolt.owner_name,
                    px,
                    py,
                    pz,
                    monsters,
                    events,
                    verb="blasted",
                    damage_type=bolt.damage_type,
                )
                continue

            alive_bolts.append(bolt)
        self.projectiles = alive_bolts

        # Gentle passive HP recovery when out of combat
        if not any_engaged and self.hp < self.max_hp:
            self.out_of_combat_timer += dt
            if self.out_of_combat_timer >= 3.5:
                self.out_of_combat_timer = 0.0
                self.hp = min(self.max_hp, self.hp + 1)

        return events
