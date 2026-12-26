"""Cultist monster definition (tall, square-hooded Cinderstead Humanoid with a chained censer that summons demons)."""
from __future__ import annotations

from assets.magic import SPELL_CATALOG, MagicAttack, SpellSlot
from assets.monsters.base import Humanoid, Monster


class Cultist(Humanoid):
    """Tall, gaunt Cinderstead cultist in floor-length robes and a squared hood, swinging a smoking chained censer.

    Fights in melee with its heavy ritual censer while intermittently tearing open a rift to summon a
    hostile Brimstone Imp or Cobalt Demon (capped to prevent flooding a street).
    """

    native_biomes: tuple[str, ...] = ("cinderstead",)
    can_cast_magic: bool = True
    combat_role: str = "caster"
    overhead_fx_height: float = 2.65
    SUMMON_SPELL_ID: str = "archmage_summon_fiend"
    SUMMON_COOLDOWN: float = 13.5
    MAX_ACTIVE_DEMONS: int = 2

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
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
        )
        self.summon_slot: SpellSlot = SpellSlot(
            SPELL_CATALOG[self.SUMMON_SPELL_ID],
            max_uses=6,
            recharge_seconds=22.0,
        )
        # Brief initial delay after engaging so the player sees the cultist approach before the first rift opens.
        self.summon_slot.cooldown_timer = self._rng.uniform(2.5, 4.2)
        self.cast_anim_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "cultist"

    @property
    def name(self) -> str:
        return "Cultist"

    @property
    def max_hp(self) -> int:
        return 18

    @property
    def move_speed(self) -> float:
        return 2.30 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.95

    @property
    def sight_range(self) -> float:
        return 13.5

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 2.70

    @property
    def attack_damage(self) -> int:
        return 4

    @property
    def attack_cooldown(self) -> float:
        return 1.50

    @property
    def collision_radius(self) -> float:
        return 0.48

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - min(dt, 0.05))
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)

    def try_cast_summon(self, dt: float, world, monsters: list[Monster]) -> list[tuple[MagicAttack, Monster]]:
        """Intermittently summon a hostile Brimstone Imp or Cobalt Demon while engaged."""
        slot = self.summon_slot
        slot.tick(min(dt, 0.05))
        if not self.alive or not self.engaged or self.is_stopped or self.is_silenced or not slot.can_cast:
            return []
        active_demons = sum(
            1
            for om in monsters
            if om.alive and not om.removed and getattr(om, "summoner_id", None) == self.id
        )
        if active_demons >= self.MAX_ACTIVE_DEMONS:
            return []
        spell = slot.attack
        slot.uses_remaining -= 1
        slot.cooldown_timer = float(self.SUMMON_COOLDOWN)
        self.cast_anim_timer = 1.05
        cast_no = slot.max_uses - slot.uses_remaining
        minion, _ = spell.spawn_summon(
            self.x,
            self.z,
            self.y,
            seq=cast_no,
            rng=self._rng,
            summoner_id=self.id,
            for_player=False,
        )
        return [(spell, minion)]
