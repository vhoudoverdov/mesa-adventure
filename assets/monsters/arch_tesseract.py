"""The Arch-Tesseract (Shattered Comet) rare Astral Realm apex guardian."""
from __future__ import annotations

from assets.magic import AdeptMagicBolt, ArchmageWardShadow, SpellSlot
from assets.monsters.tesseract import Tesseract


class ArchTesseract(Tesseract):
    """Rare apex hypercube anomaly ('The Arch-Tesseract / Shattered Comet') guarding the deepest
    sanctum of the Astral Realm. Surrounded by orbiting obsidian-and-gold comet shards; defeating it
    is recorded in the Crownwatch Chronicle and yields a Fragment of a Dead Star.
    """

    native_biomes: tuple[str, ...] = ("hollow",)
    can_cast_magic: bool = True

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
        self.spell_slot = SpellSlot(AdeptMagicBolt(), max_uses=10, recharge_seconds=None)
        self.ward_slot = SpellSlot(ArchmageWardShadow(), max_uses=5, recharge_seconds=None)
        from assets.magic import SPELL_CATALOG as _SC
        self.status_slots = [SpellSlot(_SC["archmage_silence"], max_uses=3, recharge_seconds=None)]
        self.blink_cooldown = 3.4

    @property
    def species_id(self) -> str:
        return "arch_tesseract"

    @property
    def name(self) -> str:
        return "The Arch-Tesseract"

    @property
    def max_hp(self) -> int:
        return 36

    @property
    def move_speed(self) -> float:
        return 2.05 * self.enrage_factor

    @property
    def attack_damage(self) -> int:
        return 5

    @property
    def attack_cooldown(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.78
