"""Ogre Warlord: the weekly Petrified Badlands world boss (see `core/world_events.py`).

A far bigger, bone-garbed cousin of the Ogre ("evil Flintstones"): bone necklace, skull pauldrons, a
bone-spiked war club and a mane of bone-white hair. It is never placed by `WorldData`; the world-event sim
spawns it on announcement and removes it when it is slain or its lingering timer runs out.

Balance intent: a *party* boss. Reference monsters of its level have ~25 HP; the Warlord has ~5,200, hits for
~60 (a geared player has ~100-250 HP, so three blows drop them), shrugs off knockback, shaves a flat amount off every
blow (low-damage weapons crawl, end-game weapons barely notice), enrages below 35% HP and, left alone, recovers.
One geared character cannot out-damage that; a full party (or one end-game build) can.
"""
from __future__ import annotations

from assets.monsters.ogre import Ogre
from assets.weapons import HugeClub, Weapon

WARLORD_MAX_HP: int = 5200
WARLORD_HIDE_FLAT: int = 3        # subtracted from every blow (a Short Sword's 1-5 becomes 1-2)
WARLORD_BASE_BLOW: int = 52       # added to the club roll (5-9): ~57-61 per hit
WARLORD_ENRAGE_BELOW: float = 0.35
WARLORD_KNOCKBACK_MULT: float = 0.2
WARLORD_REGEN_DELAY: float = 20.0  # seconds without being hit before it starts to recover
WARLORD_REGEN_FRAC: float = 0.002  # of max HP per second while recovering (~8 min from half health)


class OgreWarlord(Ogre):
    """Level ~37 boss-rank Ogre. Inherits Ogre's enrage hooks; hits far harder and has a much deeper HP pool."""

    native_biomes: tuple[str, ...] = ("badlands",)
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
        weapon: Weapon | None = None,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
            weapon=weapon or HugeClub(),
        )
        self.player_damage: int = 0      # real damage dealt by the player side (player, mercenary, summons)
        self.since_hit: float = 0.0
        self._regen_buf: float = 0.0

    @property
    def is_enraged(self) -> bool:
        return self.enraged_timer > 0.0 or (self.alive and self.hp <= WARLORD_ENRAGE_BELOW * self.max_hp)

    @property
    def species_id(self) -> str:
        return "ogre_warlord"

    @property
    def name(self) -> str:
        return "Ogre Warlord"

    @property
    def max_hp(self) -> int:
        return WARLORD_MAX_HP

    @property
    def move_speed(self) -> float:
        base = 2.6
        return base * self.ENRAGED_SPEED_MULT if self.is_enraged else base

    @property
    def wander_speed(self) -> float:
        return 0.9

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 30.0

    @property
    def attack_range(self) -> float:
        return 3.3

    @property
    def attack_damage(self) -> int:
        return (
            self.weapon.roll_damage(self._rng)
            + WARLORD_BASE_BLOW
            + (self.ENRAGED_DAMAGE_BONUS if self.is_enraged else 0)
        )

    @property
    def attack_cooldown(self) -> float:
        return 1.5 if self.is_enraged else 1.9

    @property
    def collision_radius(self) -> float:
        return 0.86

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 3.0,
    ) -> tuple[int, bool]:
        """Flat hide reduction, near-immunity to knockback, and a running tally of what the player side did."""
        if not self.alive:
            return 0, False
        reduced = max(1, int(amount) - WARLORD_HIDE_FLAT)
        actual, killed = super().take_damage(reduced, from_x, from_z, knockback * WARLORD_KNOCKBACK_MULT)
        self.player_damage += actual
        self.since_hit = 0.0
        return actual, killed

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        if self.alive:
            self.since_hit += min(dt, 0.25)
            if self.since_hit >= WARLORD_REGEN_DELAY and self.hp < self.max_hp:
                self._regen_buf += self.max_hp * WARLORD_REGEN_FRAC * min(dt, 0.25)
                whole = int(self._regen_buf)
                if whole > 0:
                    self.hp = min(self.max_hp, self.hp + whole)
                    self._regen_buf -= whole
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
