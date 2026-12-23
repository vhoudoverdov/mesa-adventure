"""Dark Forest Brown Bear monster definition (rich dark-coated woodland Beast)."""
from __future__ import annotations

from assets.monsters.bear import Bear


class BrownBear(Bear):
    """Deep-coated Dark Forest brown bear—darker and slightly sturdier than its Taiga cousin, roaming mossy trails beneath the ancient canopy."""

    native_biomes: tuple[str, ...] = ("dark_forest",)

    @property
    def species_id(self) -> str:
        return "brown_bear"

    @property
    def name(self) -> str:
        return "Brown Bear"

    @property
    def max_hp(self) -> int:
        return 16

    @property
    def move_speed(self) -> float:
        return 2.55 * self.enrage_factor

    @property
    def attack_damage(self) -> int:
        return 4
