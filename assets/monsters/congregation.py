"""Crimson Congregation monster definition (end-game stationary Humanoid buffer: five tiny faceless pleading acolytes)."""
from __future__ import annotations

import math

from assets.magic import ArchmageEnrage, ArchmageHaste, MagicAttack, SpellSlot
from assets.monsters.base import Humanoid, Monster


class Congregation(Humanoid):
    """A clergy of five small acolytes (each twice the original 0.44 size) whose faces vanish inside deep crimson-maroon hoods.

    Balance intent (level 90+ end-game mob, same tier as the Dweller / Embalmed / Gravestepper / Ectoplasm):
    it is a *support emplacement*. It never moves (``move_speed == 0``; the only motion is the constant pleading
    pose of the five kneeling figures), never attacks, and chants Archmage's Enrage and Archmage's Haste over every
    nearby allied monster. It chants as soon as an ally in range is engaged or the player is within sight, so the
    right play is to reach and silence the choir first. Spawns sporadically: at most one per Crownwatch Catacombs
    room (see ``world/tomb_dungeon.py``). It is still a single monster with one HP pool.
    """

    native_biomes: tuple[str, ...] = ()
    can_cast_magic: bool = True
    ACOLYTE_COUNT: int = 5
    CHANT_RANGE: float = 16.0
    CHANT_ANIM_SECONDS: float = 0.9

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
        self.haste_slot: SpellSlot = SpellSlot(ArchmageHaste(), max_uses=10**6)
        self.enrage_slot: SpellSlot = SpellSlot(ArchmageEnrage(), max_uses=10**6)
        self.buff_cast_anim_timer: float = 0.0
        self._next_chant_enrage: bool = bool(seed % 2 == 0)
        self._player_near: bool = False
        self.kneel_progress: float = 1.0  # always kneeling & pleading (the visual never stands)

    @property
    def species_id(self) -> str:
        return "congregation"

    @property
    def name(self) -> str:
        return "Crimson Congregation"

    @property
    def max_hp(self) -> int:
        return 260

    @property
    def move_speed(self) -> float:
        return 0.0  # rooted: never moves

    @property
    def wander_speed(self) -> float:
        return 0.0

    @property
    def sight_range(self) -> float:
        return 15.5

    @property
    def leash_range(self) -> float:
        return 24.0

    @property
    def attack_range(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        return 0  # pure support: no weapon, no offensive spell

    @property
    def attack_cooldown(self) -> float:
        return 2.0

    @property
    def collision_radius(self) -> float:
        return 1.40

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        """Stationary: only timers tick and the choir turns to face the player."""
        dt = min(dt, 0.05)
        self.haste_slot.tick(dt)
        self.enrage_slot.tick(dt)
        for name in ("hit_flash_timer", "attack_swing_timer", "attack_cooldown_timer", "flee_timer", "buff_cast_anim_timer"):
            v = getattr(self, name)
            if v > 0.0:
                setattr(self, name, max(0.0, v - dt))

        if not self.alive:
            self.death_timer += dt
            if self.death_timer >= 1.25:
                self.removed = True
            return 0

        self.vx = self.vz = 0.0
        self.speed_ratio = 0.0
        self.engaged = False  # never counts as a melee combatant
        dx = px - self.x
        dz = pz - self.z
        dist = math.hypot(dx, dz)
        self._player_near = bool(player_alive and dist <= self.sight_range)
        if self._player_near and dist > 1e-4:
            self.facing_deg = math.degrees(math.atan2(dx, dz))
        self.walk_phase += dt * 2.0
        return 0

    def try_cast_archmage_war_chant(
        self,
        dt: float,
        monsters: list[Monster],
    ) -> list[tuple[MagicAttack, list[Monster]]]:
        """Archmage's Enrage / Archmage's Haste on every nearby allied monster (never itself), alternating."""
        if not self.alive:
            return []
        allies = [
            m
            for m in monsters
            if m is not self
            and m.alive
            and not m.removed
            and getattr(m, "is_spell_targetable", True)
            and not m.never_engages
            and self.is_friendly_monster(m)
            and getattr(m, "family", "") != "critter"
            and getattr(m, "species_id", "") != "loot_chest"
            and math.hypot(m.x - self.x, m.z - self.z) <= self.CHANT_RANGE
        ]
        if not allies or not (self._player_near or any(a.engaged for a in allies)):
            return []

        order = ("enrage", "haste") if self._next_chant_enrage else ("haste", "enrage")
        for kind in order:
            if kind == "enrage" and self.enrage_slot.can_cast:
                sp = self.enrage_slot.attack
                if all(a.is_enraged for a in allies):
                    continue
                self.enrage_slot.uses_remaining -= 1
                self.enrage_slot.cooldown_timer = sp.cooldown
                for ally in allies:
                    ally.apply_enrage(
                        duration=sp.buff_duration,
                        damage_bonus=sp.damage_bonus,
                        speed_multiplier=sp.speed_multiplier,
                    )
                self._next_chant_enrage = False
                self.buff_cast_anim_timer = self.CHANT_ANIM_SECONDS
                return [(sp, allies)]
            if kind == "haste" and self.haste_slot.can_cast:
                sp = self.haste_slot.attack
                if all(a.is_hasted for a in allies):
                    continue
                self.haste_slot.uses_remaining -= 1
                self.haste_slot.cooldown_timer = sp.cooldown
                for ally in allies:
                    ally.apply_haste(duration=sp.buff_duration, speed_multiplier=sp.speed_multiplier)
                self._next_chant_enrage = True
                self.buff_cast_anim_timer = self.CHANT_ANIM_SECONDS
                return [(sp, allies)]
        return []
