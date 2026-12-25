"""The sanctum bosses: one apex guardian waits in the deepest chamber of every tomb.

Each borrows the behaviour of a resident its tomb already holds (its rig is its own), with a boss-rank level, a much deeper
health pool, its own spell charges (`assets/monsters/loadouts.py`) and a single second-phase enrage at half
health. The Astral Realm keeps its own guardian, `ArchTesseract`. `TOMB_BOSS_BY_THEME` drives spawning.
"""
from __future__ import annotations

from assets.monsters.chapel_guardian import ChapelGuardian
from assets.monsters.drowned_deckhand import DrownedDeckhand
from assets.monsters.dweller import Dweller
from assets.monsters.mummy import Mummy
from assets.monsters.orc import Orc
from assets.monsters.petrified_golem import PetrifiedGolem
from assets.monsters.revenant import Revenant
from assets.monsters.runeforge_sentinel import RuneforgeSentinel

SECOND_PHASE_HP_RATIO: float = 0.5
SECOND_PHASE_DURATION: float = 600.0


class _SanctumBoss:
    """Shared boss behaviour, mixed in ahead of the resident species whose behaviour each boss borrows."""

    TOMB_BOSS: bool = True
    monster_rank: str = "boss"
    flee_hp_ratio = None
    flee_when_alone: bool = False
    kneels_for_mercy: bool = False
    second_phase: bool = False

    def update_ai(self, *args, **kwargs) -> int:
        if not self.second_phase and self.alive and self.hp <= self.max_hp * SECOND_PHASE_HP_RATIO:
            self.second_phase = True
            self.apply_enrage(
                duration=SECOND_PHASE_DURATION,
                damage_bonus=max(1, self.attack_damage // 4),
                speed_multiplier=1.3,
            )
        return super().update_ai(*args, **kwargs)


class SunPharaoh(_SanctumBoss, Mummy):
    """The Sunken Sun Tomb's entombed king."""

    @property
    def species_id(self) -> str:
        return "sun_pharaoh"

    @property
    def name(self) -> str:
        return "The Sun Pharaoh"

    @property
    def max_hp(self) -> int:
        return 90

    @property
    def move_speed(self) -> float:
        return 1.70 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def attack_range(self) -> float:
        return 2.45

    @property
    def attack_damage(self) -> int:
        return 4

    @property
    def collision_radius(self) -> float:
        return 0.66


class AnvilWarden(_SanctumBoss, RuneforgeSentinel):
    """Master automaton of the Eternal Anvil (Echoing Caverns)."""

    @property
    def species_id(self) -> str:
        return "anvil_warden"

    @property
    def name(self) -> str:
        return "The Anvil Warden"

    @property
    def max_hp(self) -> int:
        return 56

    @property
    def move_speed(self) -> float:
        return 2.05 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def attack_range(self) -> float:
        return 2.90

    @property
    def attack_damage(self) -> int:
        return 5

    @property
    def collision_radius(self) -> float:
        return 0.90


class PetrifiedTitan(_SanctumBoss, PetrifiedGolem):
    """The colossus the Ossuary's sanctum was raised around."""

    @property
    def species_id(self) -> str:
        return "petrified_titan"

    @property
    def name(self) -> str:
        return "The Petrified Titan"

    @property
    def max_hp(self) -> int:
        return 88

    @property
    def move_speed(self) -> float:
        return 1.80 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def attack_range(self) -> float:
        return 3.20

    @property
    def attack_damage(self) -> int:
        return 8

    @property
    def collision_radius(self) -> float:
        return 1.00


class ShatteredSentinel(_SanctumBoss, Orc):
    """Warlord squatting on the Shattered Keep's broken throne."""

    @property
    def species_id(self) -> str:
        return "shattered_sentinel"

    @property
    def name(self) -> str:
        return "The Shattered Sentinel"

    @property
    def max_hp(self) -> int:
        return 62

    @property
    def move_speed(self) -> float:
        return 2.60 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def attack_range(self) -> float:
        return 3.10

    @property
    def attack_damage(self) -> int:
        return self.weapon.roll_damage(self._rng) + 2

    @property
    def collision_radius(self) -> float:
        return 0.80


class DrownedCaptain(_SanctumBoss, DrownedDeckhand):
    """The smuggler captain who never left the hoard cavern."""

    @property
    def species_id(self) -> str:
        return "drowned_captain"

    @property
    def name(self) -> str:
        return "The Drowned Captain"

    @property
    def max_hp(self) -> int:
        return 68

    @property
    def move_speed(self) -> float:
        return 2.20 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def attack_range(self) -> float:
        return 2.80

    @property
    def attack_damage(self) -> int:
        return max(6, self.weapon.roll_damage(self._rng) + 3)

    @property
    def collision_radius(self) -> float:
        return 0.66


class ProfanedSeraph(_SanctumBoss, ChapelGuardian):
    """The high altar's gargoyle, grown vast on the Forsaken Chapel's desecration."""

    @property
    def species_id(self) -> str:
        return "profaned_seraph"

    @property
    def name(self) -> str:
        return "The Profaned Seraph"

    @property
    def max_hp(self) -> int:
        return 66

    @property
    def move_speed(self) -> float:
        return 2.20 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def attack_range(self) -> float:
        return 2.95

    @property
    def attack_damage(self) -> int:
        return 6

    @property
    def collision_radius(self) -> float:
        return 0.85


class DrownedAbbot(_SanctumBoss, Revenant):
    """Head of the Desecrated Fane's drowned order; keeps every Revenant spell."""

    @property
    def species_id(self) -> str:
        return "drowned_abbot"

    @property
    def name(self) -> str:
        return "The Drowned Abbot"

    @property
    def max_hp(self) -> int:
        return 360

    @property
    def sight_range(self) -> float:
        return 16.0


class LastDweller(_SanctumBoss, Dweller):
    """The thing on the throne of the Crownwatch Catacombs."""

    @property
    def species_id(self) -> str:
        return "last_dweller"

    @property
    def name(self) -> str:
        return "The Last Dweller"

    @property
    def max_hp(self) -> int:
        return 900

    @property
    def move_speed(self) -> float:
        return 1.35 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def attack_range(self) -> float:
        return 2.80

    @property
    def attack_damage(self) -> int:
        return 62

    @property
    def collision_radius(self) -> float:
        return 0.85


TOMB_BOSS_BY_THEME: dict[str, str] = {
    "sun_tomb": "sun_pharaoh",
    "echoing_caverns": "anvil_warden",
    "the_ossuary": "petrified_titan",
    "shattered_keep": "shattered_sentinel",
    "smugglers_grotto": "drowned_captain",
    "forsaken_chapel": "profaned_seraph",
    "desecrated_fane": "drowned_abbot",
    "crownwatch_catacombs": "last_dweller",
}
TOMB_BOSS_SPECIES: frozenset[str] = frozenset(TOMB_BOSS_BY_THEME.values())
