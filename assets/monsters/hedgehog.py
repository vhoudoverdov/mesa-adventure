"""Hedgehog Pikeman (outdoors-only, grassy biomes): a pike fighter that curls into a spiny ball when struck up close.

While curled it neither moves nor attacks, and melee blows only chip 1 damage. Arrows, bolts and spells hit
it normally. It cannot curl again until `CURL_COOLDOWN` has passed, leaving melee fighters an opening.
"""
from __future__ import annotations

from assets.monsters.base import Beast

CURL_SECONDS = 4.0
CURL_COOLDOWN = 4.5  # seconds after uncurling before it can curl again
CURL_KNOCKBACK_MULT = 0.35


class Hedgehog(Beast):
    """Small, prickly meadow soldier with a long pike."""

    native_biomes: tuple[str, ...] = ("valley", "prairie")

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
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )
        self.curl_timer: float = 0.0
        self.curl_cooldown_timer: float = 0.0
        self._notice: str = ""

    @property
    def species_id(self) -> str:
        return "hedgehog"

    @property
    def name(self) -> str:
        return "Hedgehog Pikeman"

    @property
    def max_hp(self) -> int:
        return 9

    @property
    def move_speed(self) -> float:
        return 2.3 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.0

    @property
    def sight_range(self) -> float:
        return 10.0

    @property
    def attack_range(self) -> float:
        return 2.7

    @property
    def attack_damage(self) -> int:
        return self._rng.randint(1, 4)

    @property
    def attack_cooldown(self) -> float:
        return 1.6

    @property
    def collision_radius(self) -> float:
        return 0.46

    @property
    def is_curled(self) -> bool:
        return self.alive and self.curl_timer > 0.0

    def soften_melee(self, amount: int) -> int:
        """A curled ball turns a melee blow into a 1-damage scratch; the first blow on an open one makes it curl."""
        if self.is_curled:
            return 1
        if self.curl_cooldown_timer <= 0.0:
            self.curl_timer = CURL_SECONDS
            self.attack_swing_timer = 0.0
            self._notice = f"{self.name} curled into a spiny ball! Wait it out or strike from range."
        return amount

    def pop_notice(self) -> str:
        notice, self._notice = self._notice, ""
        return notice if self.alive else ""

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        if self.is_curled:
            knockback *= CURL_KNOCKBACK_MULT
        return super().take_damage(amount, from_x, from_z, knockback=knockback)

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        step = min(dt, 0.05)
        if self.alive and not self.is_stopped:
            if self.curl_timer > 0.0:
                self.curl_timer = max(0.0, self.curl_timer - step)
                if self.curl_timer <= 0.0:
                    self.curl_cooldown_timer = CURL_COOLDOWN
                self.hit_flash_timer = max(0.0, self.hit_flash_timer - step)
                self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - step)
                self.vx = self.vz = 0.0
                self.speed_ratio = 0.0
                return 0
            if self.curl_cooldown_timer > 0.0:
                self.curl_cooldown_timer = max(0.0, self.curl_cooldown_timer - step)
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
