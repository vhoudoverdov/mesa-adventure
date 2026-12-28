"""Green Dragon: an ordinary grazing-ground predator of the Far Shore's Ember Savannah.

It bites up close and, at middle range, plants its feet and sweeps a spread of fire. It cannot move while breathing,
so stepping round the side of a breath is the answer to it.
"""
from __future__ import annotations

import math

from assets.magic.spells import MagicProjectile
from assets.monsters.base import Beast


class GreenDragon(Beast):
    """Full-grown green dragon. Stats come from the level budget for its taxonomy entry (`core.leveling`)."""

    native_biomes: tuple[str, ...] = ("savannah",)
    overhead_fx_height: float = 4.6
    BREATH_MIN_RANGE: float = 3.6
    BREATH_MAX_RANGE: float = 13.0
    BREATH_COOLDOWN: float = 5.5
    BREATH_WINDUP: float = 0.7  # jaws open and glow before the first flame, long enough to step aside
    BREATH_DURATION: float = 1.1
    FLAME_INTERVAL: float = 0.085
    FLAME_SPEED: float = 11.0
    FLAME_SWEEP_DEG: float = 17.0
    # Per flame, as a share of the bite. The sweep and the player's hurt grace let only one or two flames of a breath land.
    FLAME_DAMAGE_SCALE: float = 1.25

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
        super().__init__(monster_id, x, z, y=y, temperament=temperament, facing_deg=facing_deg, seed=seed)
        self.breath_timer: float = 0.0  # counts down through windup then fire
        self.breath_cooldown_timer: float = 1.5
        self.restlessness: float = 0.35  # 0 basking .. 1 prowling, set by `core.far_shore_life.sync_wildlife`
        self._flame_timer: float = 0.0
        self._flame_seq: int = 0
        self._breath_yaw: float = 0.0

    @property
    def species_id(self) -> str:
        return "green_dragon"

    @property
    def name(self) -> str:
        return "Green Dragon"

    @property
    def is_breathing(self) -> bool:
        return self.breath_timer > 0.0

    @property
    def is_winding_up(self) -> bool:
        return self.breath_timer > self.BREATH_DURATION

    @property
    def move_speed(self) -> float:
        return 0.0 if self.is_breathing else 3.1 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.0

    @property
    def sight_range(self) -> float:
        return 15.2 + 8.0 * self.restlessness

    @property
    def wander_reach(self) -> float:
        return 4.2 + 12.0 * max(0.0, self.restlessness - 0.35)

    @property
    def leash_range(self) -> float:
        return 38.0

    @property
    def attack_range(self) -> float:
        return 3.4

    @property
    def attack_cooldown(self) -> float:
        return 1.9

    @property
    def collision_radius(self) -> float:
        return 1.5

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        if not self.alive or not player_alive:
            self.breath_timer = 0.0
        damage = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if self.is_breathing:
            self.facing_deg = self._breath_yaw  # committed to the direction it reared back in
            return 0
        return damage

    def try_ranged_attack(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        """Start a breath when the target is at middle range, then emit its flames frame by frame."""
        if not self.alive or self.is_stopped:
            return []
        dt = min(dt, 0.05)
        if not self.is_breathing:
            self.breath_cooldown_timer = max(0.0, self.breath_cooldown_timer - dt)
            dist = math.hypot(px - self.x, pz - self.z)
            if (
                player_alive
                and self.engaged
                and self.breath_cooldown_timer <= 0.0
                and self.BREATH_MIN_RANGE <= dist <= self.BREATH_MAX_RANGE
            ):
                self.breath_timer = self.BREATH_WINDUP + self.BREATH_DURATION
                self.breath_cooldown_timer = self.BREATH_COOLDOWN
                self._breath_yaw = self.facing_deg = math.degrees(math.atan2(px - self.x, pz - self.z))
                self._flame_timer = 0.0
            return []
        self.breath_timer = max(0.0, self.breath_timer - dt)
        if self.is_winding_up or not self.is_breathing:
            return []
        self._flame_timer -= dt
        if self._flame_timer > 0.0:
            return []
        self._flame_timer += self.FLAME_INTERVAL
        return [self._flame(px, py, pz)]

    def _flame(self, px: float, py: float, pz: float) -> MagicProjectile:
        """One gout from the jaws, sweeping side to side about the breath direction."""
        self._flame_seq += 1
        sweep = math.sin(self._flame_seq * 1.35) * self.FLAME_SWEEP_DEG
        yaw = math.radians(self._breath_yaw + sweep)
        fx, fz = math.sin(yaw), math.cos(yaw)
        ox, oy, oz = self.x + fx * 3.0, self.y + 2.4, self.z + fz * 3.0
        flight = max(0.2, math.hypot(px - ox, pz - oz) / self.FLAME_SPEED)
        return MagicProjectile(
            projectile_id=f"{self.id}_flame_{self._flame_seq}",
            spell_id="dragon_fire",
            owner_id=self.id,
            owner_name=self.name,
            x=ox,
            y=oy,
            z=oz,
            vx=fx * self.FLAME_SPEED,
            vy=(py + 0.8 - oy) / flight,
            vz=fz * self.FLAME_SPEED,
            damage=max(1, int(self.attack_damage * self.FLAME_DAMAGE_SCALE)),
            damage_type="fire",
            radius=0.45,
            max_age=1.35,
        )
