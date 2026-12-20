"""Yeti Patriarch: the Alpine Snow Peaks world boss (see `core/world_events.py`).

A colossal, frost-horned elder cousin of the Yeti Stalker crowned with glacial ice spires and frost-iron shackles.
It is never placed by `WorldData`; the world-event sim spawns it on announcement and removes it when it is slain or
its lingering timer runs out.

Balance intent: a *party* boss matching the Ogre Warlord tier (slightly tankier glacier hide, crushing two-handed
blows, near-immunity to knockback, enrages below 35% HP, and recovers slowly when left unmolested).
"""
from __future__ import annotations

from assets.monsters.yeti import Yeti

PATRIARCH_MAX_HP: int = 5600
PATRIARCH_HIDE_FLAT: int = 4       # thick permafrost pelt shaves a flat amount off every blow
PATRIARCH_BASE_BLOW: int = 56      # added to Yeti's base 5 damage -> ~61 per hit (~79 enraged)
PATRIARCH_ENRAGE_BELOW: float = 0.35
PATRIARCH_KNOCKBACK_MULT: float = 0.15
PATRIARCH_REGEN_DELAY: float = 20.0  # seconds without being hit before it starts to recover
PATRIARCH_REGEN_FRAC: float = 0.002  # of max HP per second while recovering


class YetiPatriarch(Yeti):
    """Level ~38 boss-rank Yeti. Enrages below 35% HP, shrugs off knockback, and regenerates out of combat."""

    native_biomes: tuple[str, ...] = ("alpine",)
    ENRAGED_DAMAGE_BONUS: int = 18
    ENRAGED_SPEED_MULT: float = 1.25
    WORLD_BOSS: bool = True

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
        self.player_damage: int = 0      # real damage dealt by the player side (player, mercenary, summons)
        self.since_hit: float = 0.0
        self._regen_buf: float = 0.0

    @property
    def is_enraged(self) -> bool:
        return self.alive and self.hp <= PATRIARCH_ENRAGE_BELOW * self.max_hp

    @property
    def species_id(self) -> str:
        return "yeti_patriarch"

    @property
    def name(self) -> str:
        return "Yeti Patriarch"

    @property
    def max_hp(self) -> int:
        return PATRIARCH_MAX_HP

    @property
    def move_speed(self) -> float:
        base = 2.65
        return base * self.ENRAGED_SPEED_MULT if self.is_enraged else base

    @property
    def wander_speed(self) -> float:
        return 0.95

    @property
    def sight_range(self) -> float:
        return 16.5

    @property
    def leash_range(self) -> float:
        return 30.0

    @property
    def attack_range(self) -> float:
        return 3.2

    @property
    def attack_damage(self) -> int:
        roll = self._rng.randint(0, 6)
        return (
            super().attack_damage
            + PATRIARCH_BASE_BLOW
            + roll
            + (self.ENRAGED_DAMAGE_BONUS if self.is_enraged else 0)
        )

    @property
    def attack_cooldown(self) -> float:
        return 1.45 if self.is_enraged else 1.85

    @property
    def collision_radius(self) -> float:
        return 0.88

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """Flat permafrost-hide reduction, near-immunity to knockback, and a running tally of player-side damage."""
        if not self.alive:
            return 0, False
        reduced = max(1, int(amount) - PATRIARCH_HIDE_FLAT)
        actual, killed = super().take_damage(reduced, from_x, from_z, knockback * PATRIARCH_KNOCKBACK_MULT)
        self.player_damage += actual
        self.since_hit = 0.0
        return actual, killed

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        if self.alive:
            self.since_hit += min(dt, 0.25)
            if self.since_hit >= PATRIARCH_REGEN_DELAY and self.hp < self.max_hp:
                self._regen_buf += self.max_hp * PATRIARCH_REGEN_FRAC * min(dt, 0.25)
                whole = int(self._regen_buf)
                if whole > 0:
                    self.hp = min(self.max_hp, self.hp + whole)
                    self._regen_buf -= whole
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
