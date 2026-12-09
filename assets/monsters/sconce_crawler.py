"""Sconce-Crawler — ambush candle mimic disguised as a 3-candle votive dish until approached."""
from __future__ import annotations

import math

from assets.monsters.base import Fiend


class SconceCrawler(Fiend):
    """Ambush fiend masquerading as an ordinary 3-candle tarnished-brass votive saucer on
    chapel flagstones. Remains completely motionless until the player approaches within
    ambush range or strikes it — then unfolds 6 spindly blackened-iron spider legs and
    scuttles rapidly into melee."""

    native_biomes: tuple[str, ...] = ("dark_forest",)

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
        self.disguised: bool = True
        self.unfold_progress: float = 0.0  # 0.0 = flat innocent votive dish, 1.0 = full spider legs

    @property
    def species_id(self) -> str:
        return "sconce_crawler"

    @property
    def name(self) -> str:
        return "Sconce-Crawler"

    @property
    def max_hp(self) -> int:
        return 9

    @property
    def move_speed(self) -> float:
        base = 3.15
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.0

    @property
    def sight_range(self) -> float:
        return 6.2

    @property
    def attack_range(self) -> float:
        return 1.65

    @property
    def attack_damage(self) -> int:
        return 3 + self.enrage_damage_bonus

    @property
    def attack_cooldown(self) -> float:
        return 1.05

    @property
    def collision_radius(self) -> float:
        return 0.50

    def take_damage(self, amount: int, *args, **kwargs) -> bool:
        self.disguised = False
        return super().take_damage(amount, *args, **kwargs)

    def update_ai(
        self,
        dt: float,
        player_x: float,
        player_z: float,
        world,
        player_alive: bool = True,
    ) -> bool:
        if not self.alive:
            return super().update_ai(dt, player_x, player_z, world, player_alive=player_alive)

        dx = player_x - self.x
        dz = player_z - self.z
        dist = math.hypot(dx, dz)

        # Stay completely still & disguised as a floor votive candle dish until approached or attacked
        if self.disguised and not self.engaged:
            if player_alive and dist <= self.sight_range:
                self.disguised = False
                self.engaged = True
            else:
                self.tick_restorative_effects(dt)
                if self.hit_flash_timer > 0.0:
                    self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
                return False

        # Smoothly unfold blackened-iron spider legs once awakened!
        if self.unfold_progress < 1.0:
            self.unfold_progress = min(1.0, self.unfold_progress + dt / 0.35)

        return super().update_ai(dt, player_x, player_z, world, player_alive=player_alive)
