"""Sara — unique small tortoiseshell cat (Monster -> Critter) residing in The Pinecrest Inn.

There is only one Sara in the world. She lives peacefully inside The Pinecrest Inn in Emerald
Valley (on the first floor or the guarded second-floor gallery overlooking the stairs) and
cannot be knocked out.
"""
from __future__ import annotations

import math

from assets.monsters.base import Critter, _wrap_deg
from core.steering import nav_of


class Sara(Critter):
    """Unique small black-and-brown mottled tortoiseshell cat residing inside The Pinecrest Inn
    in Emerald Valley. Often found perched along the guarded second-floor gallery overlooking the
    stairs or curled up downstairs. Cannot be knocked out.
    """

    native_biomes: tuple[str, ...] = ("valley",)
    indoor_allowed: bool = True
    is_unique: bool = True

    def __init__(
        self,
        monster_id: str = "tavern_cat_sara",
        x: float = -7.9,
        z: float = 1.6,
        y: float = 4.2,
        temperament: str = "passive",
        facing_deg: float = -90.0,
        seed: int = 77,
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
        self.home_y: float = float(y)
        self._wander_wait: float = self._rng.uniform(2.0, 5.0)

    @property
    def species_id(self) -> str:
        return "sara"

    @property
    def name(self) -> str:
        return "Sara"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 1.05 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.85

    @property
    def collision_radius(self) -> float:
        return 0.24

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """Sara can never be knocked out or harmed."""
        self.hp = self.max_hp
        self.engaged = False
        self.hit_flash_timer = 0.0
        return 0, False

    def reroute_wander(self, world, near: float = 0.5) -> None:
        super().reroute_wander(world, near)  # small steps: she keeps to her perch

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Gentle indoor cat wandering: stays on her current floor, pads softly near her perch, and watches visitors."""
        dt = min(dt, 0.05)
        self.engaged = False
        self.hp = self.max_hp
        if self.is_stopped:
            self.vx = 0.0
            self.vz = 0.0
            self.speed_ratio = 0.0
            return 0

        wdx = self._wander_x - self.x
        wdz = self._wander_z - self.z
        wdist = math.hypot(wdx, wdz)
        wish_x, wish_z = 0.0, 0.0
        target_speed = 0.0

        if wdist < 0.28:
            self._wander_wait -= dt
            # While resting, occasionally glance toward a nearby visitor
            dx_p = px - self.x
            dz_p = pz - self.z
            if math.hypot(dx_p, dz_p) < 4.5:
                tgt_deg = math.degrees(math.atan2(dx_p, dz_p))
                self.facing_deg = _wrap_deg(self.facing_deg + _wrap_deg(tgt_deg - self.facing_deg) * min(1.0, 3.0 * dt))
            if self._wander_wait <= 0.0:
                ang = self._rng.uniform(0.0, 2.0 * math.pi)
                rad = self._rng.uniform(0.45, 1.35)
                self._wander_x = self.home_x + math.cos(ang) * rad
                self._wander_z = self.home_z + math.sin(ang) * rad
                self._wander_wait = self._rng.uniform(3.2, 7.5)
        else:
            wish_x = wdx / wdist
            wish_z = wdz / wdist
            target_speed = self.wander_speed
            tgt_deg = math.degrees(math.atan2(wish_x, wish_z))
            self.facing_deg = _wrap_deg(self.facing_deg + _wrap_deg(tgt_deg - self.facing_deg) * min(1.0, 6.5 * dt))

        blend = 1.0 - math.exp(-7.0 * dt)
        self.vx += (wish_x * target_speed - self.vx) * blend
        self.vz += (wish_z * target_speed - self.vz) * blend

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        nx, nz = self.steer(world, nx, nz, dt)
        if hasattr(world, "sample_ground_3d"):
            gy, in_water = world.sample_ground_3d(nx, nz, self.y)
        else:
            gy, in_water = world.sample_ground(nx, nz)

        # Keep Sara safely on her current floor (never tumbles down stairs or into water)
        if not in_water and abs(gy - self.home_y) <= 0.35:
            self.x, self.z, self.y = nx, nz, gy
        else:
            self._wander_x, self._wander_z = self.home_x, self.home_z
            self.vx *= -0.2
            self.vz *= -0.2

        h_spd = math.hypot(self.vx, self.vz) * nav_of(self).pace
        self.speed_ratio = min(1.0, h_spd / max(0.3, self.wander_speed))
        if h_spd > 0.08:
            self.walk_phase += dt * (5.5 + h_spd * 2.5)
        else:
            self.walk_phase *= math.exp(-5.0 * dt)
        return 0
