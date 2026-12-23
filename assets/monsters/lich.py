"""Lich monster definition (hovering Undead bone-caller, entry-level boss of the Sunken Sun Tomb).

Invariants: the summon slot holds finite charges (no recharge; only a room reset refills them), and the
minions are hostile, short-lived summons that `CombatController` places around the caster.
"""
from __future__ import annotations

from assets.magic import SPELL_CATALOG, ApprenticeMagicBolt, MagicAttack, SpellSlot
from assets.monsters.base import Monster, Undead
from assets.monsters.mage import Mage


class Lich(Undead):
    """Crowned, legless sorcerer-corpse in flowing orange and gold robes that floats above the floor.

    Casts Adept's Bone Stir (five Skeletons at once, 5 charges, 15s cooldown), Apprentice's Magic Bolt and
    Adept's Hex of Frailty, then rakes with bony claws once every charge is spent.
    """

    native_biomes: tuple[str, ...] = ("mesa",)
    can_cast_magic: bool = True
    floats: bool = True
    has_melee_fallback_weapon: bool = True
    melee_fallback_range: float = 2.25
    melee_fallback_damage: int = 3
    melee_fallback_cooldown: float = 1.5
    monster_rank: str = "boss"
    combat_role: str = "caster"
    overhead_fx_height: float = 3.3
    SUMMON_SPELL_ID: str = "adept_bone_stir"
    AFFLICTIONS: tuple[tuple[str, int], ...] = (("adept_hex_of_frailty", 4),)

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
        self.summon_slot: SpellSlot = SpellSlot(SPELL_CATALOG[self.SUMMON_SPELL_ID])
        self.spell_slot: SpellSlot = self._make_bolt_slot()
        self.status_slots = [
            SpellSlot(SPELL_CATALOG[sid], max_uses=uses, recharge_seconds=None) for sid, uses in self.AFFLICTIONS
        ]
        self.cast_anim_timer: float = 0.0

    def _make_bolt_slot(self) -> SpellSlot:
        return SpellSlot(ApprenticeMagicBolt(), max_uses=12, recharge_seconds=None)

    @property
    def species_id(self) -> str:
        return "lich"

    @property
    def name(self) -> str:
        return "Lich"

    @property
    def max_hp(self) -> int:
        return 60

    @property
    def move_speed(self) -> float:
        return 2.2 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.8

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

    @property
    def collision_radius(self) -> float:
        return 0.48

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        if self.cast_anim_timer > 0.0:
            self.cast_anim_timer = max(0.0, self.cast_anim_timer - min(dt, 0.05))
        return Mage.update_ai(self, dt, px, pz, world, player_alive=player_alive)

    def try_cast_summon(self, dt: float, world, monsters: list[Monster]) -> list[tuple[MagicAttack, Monster]]:
        """Spend one charge to raise a whole pack of hostile minions while engaged."""
        slot = self.summon_slot
        slot.tick(min(dt, 0.05))
        if not self.alive or not self.engaged or self.is_stopped or self.is_silenced or not slot.can_cast:
            return []
        spell = slot.attack
        slot.uses_remaining -= 1
        slot.cooldown_timer = float(spell.cooldown)
        self.cast_anim_timer = 0.9
        cast_no = slot.max_uses - slot.uses_remaining
        raised: list[tuple[MagicAttack, Monster]] = []
        for i in range(spell.summon_count):
            minion, _ = spell.spawn_summon(
                self.x, self.z, self.y,
                seq=cast_no * 10 + i, rng=self._rng, summoner_id=self.id, for_player=False,
            )
            raised.append((spell, minion))
        return raised
