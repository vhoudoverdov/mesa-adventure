"""Ghost monster definition (translucent hunched incorporeal Undead spectre that teleports and evades non-bludgeoning blows)."""
from __future__ import annotations

import math

from assets.monsters.base import Undead


class Ghost(Undead):
    """Translucent, hunched incorporeal spectre haunting the Sunken Tomb.
    Casts no spells and drifts slowly, but periodically teleports to another clear spot
    in the same room. Non-bludgeoning weapons have an increased chance (50%) of passing
    harmlessly through its spectral form.
    """

    native_biomes: tuple[str, ...] = ("mesa",)
    can_cast_magic: bool = False
    incorporeal_miss_chance: float = 0.50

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
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.blink_cooldown: float = 4.6
        self.blink_flash_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "ghost"

    @property
    def name(self) -> str:
        return "Ghost"

    @property
    def max_hp(self) -> int:
        return 10

    @property
    def move_speed(self) -> float:
        base = 1.15
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.55

    @property
    def sight_range(self) -> float:
        return 13.0

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 1.90

    @property
    def attack_damage(self) -> int:
        return 2

    @property
    def attack_cooldown(self) -> float:
        return 1.50

    @property
    def collision_radius(self) -> float:
        return 0.44

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        if self.blink_flash_timer > 0.0:
            self.blink_flash_timer = max(0.0, self.blink_flash_timer - dt_c)

        dmg = super().update_ai(dt, px, pz, world, player_alive=player_alive)
        if not self.alive or not player_alive or not self.engaged:
            return dmg

        # Somewhat stationary spectre that periodically teleports to another spot in the room
        self.blink_cooldown -= dt_c
        if self.blink_cooldown <= 0.0:
            self.blink_cooldown = 5.2
            for _ in range(8):
                ang = self._rng.uniform(0.0, math.tau)
                rad = self._rng.uniform(3.2, 6.8)
                tx = px + math.cos(ang) * rad
                tz = pz + math.sin(ang) * rad
                rx, rz = world.resolve_collisions(tx, tz, player_radius=self.collision_radius + 0.1)
                if math.hypot(rx - tx, rz - tz) <= 0.15:
                    gy, in_water = world.sample_ground(rx, rz)
                    if not in_water:
                        self.x, self.y, self.z = rx, gy, rz
                        self.blink_flash_timer = 0.45
                        break
        return dmg
