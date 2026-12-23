"""Cobalt Demon monster definition (pudgy cobalt-and-black Fiend whose hide reflects magic back at its caster)."""
from __future__ import annotations

from assets.monsters.base import Fiend


class CobaltDemon(Fiend):
    """Squat, round-bellied cobalt devil with stubby black wings, a wide fanged maw, ram-like black horns and slit yellow eyes.

    Slower and sturdier than a Brimstone Imp, it labours along just above the ground on straining wing beats
    and bludgeons with its fists. Its mirror-hard hide
    reflects any *magic* damage (bolts, novas, hazards, mace spells...) back onto whoever cast it — the player,
    a companion, or another monster, depending on which side the demon fights for. Physical damage
    (melee swings, arrows, whirlwinds) is taken normally.
    """

    native_biomes: tuple[str, ...] = ()
    can_cast_magic: bool = False
    reflects_magic: bool = True
    # Heaves itself a little way off the ground with labouring wing beats (flies low; wades no water)
    floats: bool = True

    @property
    def species_id(self) -> str:
        return "cobalt_demon"

    @property
    def name(self) -> str:
        return "Cobalt Demon"

    @property
    def max_hp(self) -> int:
        return 14

    @property
    def move_speed(self) -> float:
        return 2.05 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.00

    @property
    def sight_range(self) -> float:
        return 12.0

    @property
    def leash_range(self) -> float:
        return 22.0

    @property
    def attack_range(self) -> float:
        return 1.70

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.45

    @property
    def collision_radius(self) -> float:
        return 0.40
