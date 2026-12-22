"""Revenant monster definition (mid-level Lich kin that haunts the Desecrated Fane)."""
from __future__ import annotations

from assets.magic import SPELL_CATALOG, AdeptMagicBolt, GroundHazard, SpellSlot
from assets.monsters.lich import Lich


class Revenant(Lich):
    """Greater lich in flowing purple and gold robes, a regular (if dangerous) denizen of the Desecrated Fane.

    Casts Archwizard's Shambling Wake (five Rotten at once, 5 charges, 20s cooldown), Adept's Magic Bolt,
    Adept's Void, Adept's Dread and Adept's Hex of Frailty.
    """

    native_biomes: tuple[str, ...] = ()
    melee_fallback_damage: int = 9
    monster_rank: str = "standard"
    SUMMON_SPELL_ID: str = "archmage_shambling_wake"
    AFFLICTIONS: tuple[tuple[str, int], ...] = (("adept_dread", 3), ("adept_hex_of_frailty", 4))

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.hazard_spell = SPELL_CATALOG["adept_void"]
        self.hazard_slot: SpellSlot = SpellSlot(self.hazard_spell, max_uses=3, recharge_seconds=None)
        self._hazard_seq: int = 0

    def _make_bolt_slot(self) -> SpellSlot:
        return SpellSlot(AdeptMagicBolt(), max_uses=14, recharge_seconds=None)

    @property
    def species_id(self) -> str:
        return "revenant"

    @property
    def name(self) -> str:
        return "Revenant"

    @property
    def max_hp(self) -> int:
        return 130

    def try_cast_ground_hazard(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[GroundHazard]:
        """Open Adept's Void beneath the target (up to 3 times)."""
        self.hazard_slot.tick(min(dt, 0.05))
        if not self.alive or not player_alive or not self.engaged or self.is_silenced or not self.hazard_slot.can_cast:
            return []
        if (px - self.x) ** 2 + (pz - self.z) ** 2 > float(self.hazard_spell.cast_range) ** 2:
            return []
        self.hazard_slot.uses_remaining -= 1
        self.hazard_slot.cooldown_timer = float(self.hazard_spell.cooldown)
        self.cast_anim_timer = 0.52
        self._hazard_seq += 1
        return [
            self.hazard_spell.spawn_hazard(
                owner_id=self.id, owner_name=self.name, target=(px, py, pz), seq=self._hazard_seq
            )
        ]
