"""Monsters package & species registry (`MONSTER_TYPES`, `spawn_monster`).

To add a new monster:
  1. Create a module in `assets/monsters/` subclassing `Monster`.
  2. Register it in `MONSTER_TYPES` below.
  3. Add its 3D visual builder in `assets/monsters/visuals/<family>.py` and register it in `MONSTER_VISUAL_BUILDERS` (`assets/monsters/visuals/__init__.py`).
"""
from __future__ import annotations

from assets.monsters.acolyte import Acolyte
from assets.monsters.arch_tesseract import ArchTesseract
from assets.monsters.tomb_bosses import (
    SunPharaoh,
    AnvilWarden,
    PetrifiedTitan,
    ShatteredSentinel,
    DrownedCaptain,
    ProfanedSeraph,
    DrownedAbbot,
    LastDweller,
)
from assets.monsters.badger import Badger
from assets.monsters.green_dragon import GreenDragon
from assets.monsters.ember_cobra import EmberCobra
from assets.monsters.grass_python import GrassPython
from assets.monsters.ironhorn import Ironhorn
from assets.monsters.scavenger import Scavenger
from assets.monsters.dinosaurs import FrilledSpitter, JungleRaptor, Thornback, TyrantRex
from assets.monsters.drowning_flats import MudCrayfish, OldTidemother, ReefLobster, SeaScorpion, TrapjawWorm
from assets.monsters.base import Aquatic, Beast, Critter, Fiend, Humanoid, Monster, Ooze, Undead
from assets.monsters.bear import Bear
from assets.monsters.brimstone_imp import BrimstoneImp
from assets.monsters.cobalt_demon import CobaltDemon
from assets.monsters.brown_bear import BrownBear
from assets.monsters.butterfly import Butterfly
from assets.monsters.censer_bearer import CenserBearer
from assets.monsters.cultist import Cultist
from assets.monsters.chapel_guardian import ChapelGuardian
from assets.monsters.church_mouse import ChurchMouse
from assets.monsters.cosmic_tear import CosmicTear
from assets.monsters.crab import Crab
from assets.monsters.crownwatch_guard import CrownwatchGuard
from assets.monsters.echo_shade import EchoShade
from assets.monsters.firefly import Firefly
from assets.monsters.flame_totem import FlameTotem
from assets.monsters.forestman import Forestman
from assets.monsters.frog import Frog
from assets.monsters.ghost import Ghost
from assets.monsters.glow_moth import GlowMoth
from assets.monsters.hedgehog import Hedgehog
from assets.monsters.goblin import Goblin
from assets.monsters.hierophant import Hierophant
from assets.monsters.congregation import Congregation
from assets.monsters.horse import BrownHorse, Horse
from assets.monsters.ink_blot import InkBlot
from assets.monsters.magma import Magma
from assets.monsters.lizard import Lizard
from assets.monsters.rattlesnake import Rattlesnake
from assets.monsters.loot_chest import (
    DEFAULT_LOCKED_CHEST_TRAP,
    ChestTrap,
    LootChest,
    LootDropItem,
    TrapSpellStep,
    find_nearby_locked_chest,
)
from assets.monsters.machine_elf import MachineElf
from assets.monsters.mage import Mage
from assets.monsters.mummy import Mummy
from assets.monsters.mushroom import Mushroom
from assets.monsters.ogre import Ogre
from assets.monsters.ogre_mage import OgreMage
from assets.monsters.ogre_warlord import OgreWarlord
from assets.monsters.orc import Orc
from assets.monsters.overseer import Overseer
from assets.monsters.ozone import Ozone
from assets.monsters.penguin import Penguin
from assets.monsters.pirate import Pirate
from assets.monsters.quicksilver import Quicksilver
from assets.monsters.red_salamander import RedSalamander
from assets.monsters.runeforge_sentinel import RuneforgeSentinel
from assets.monsters.sara import Sara
from assets.monsters.seaweed import Seaweed
from assets.monsters.seer import Seer
from assets.monsters.skeleton import Skeleton
from assets.monsters.snake import Snake
from assets.monsters.snow_wolf import SnowWolf
from assets.monsters.wyrd_hound import WyrdHound
from assets.monsters.cinder_flagellant import CinderFlagellant
from assets.monsters.plague_scavenger import PlagueScavenger
from assets.monsters.wyrd_rat import WyrdRat
from assets.monsters.three_eyed_crow import ThreeEyedCrow
from assets.monsters.soot_imp import SootImp
from assets.monsters.squirrel import Squirrel
from assets.monsters.stoat import Stoat
from assets.monsters.tesseract import Tesseract
from assets.monsters.undead_cleric import UndeadCleric
from assets.monsters.banner_shaman import BannerShaman
from assets.monsters.barnacled_hulk import BarnacledHulk
from assets.monsters.candelabra_wraith import CandelabraWraith
from assets.monsters.dread_skull import DreadSkull
from assets.monsters.drowned_deckhand import DrownedDeckhand
from assets.monsters.keep_sapper import KeepSapper
from assets.monsters.lantern_turtle import LanternTurtle
from assets.monsters.mercenary import (
    MERCENARY_CHARACTERISTICS,
    BarbarianMercenary,
    BardMercenary,
    HedgeMageMercenary,
    Mercenary,
    MercenaryCharacteristic,
    RogueMercenary,
)
from assets.monsters.petrified_golem import PetrifiedGolem
from assets.monsters.sconce_crawler import SconceCrawler
from assets.monsters.sea_hag import SeaHag
from assets.monsters.yeti import Yeti
from assets.monsters.yeti_patriarch import YetiPatriarch
from assets.monsters.dweller import Dweller
from assets.monsters.embalmed import Embalmed
from assets.monsters.gravestepper import Gravestepper
from assets.monsters.ectoplasm import Ectoplasm
from assets.monsters.zombie import Zombie
from assets.monsters.rotten import Rotten
from assets.monsters.lich import Lich
from assets.monsters.revenant import Revenant
from assets.monsters.zombie_dwarf import ZombieDwarf

MONSTER_TYPES: dict[str, type[Monster]] = {
    "skeleton": Skeleton,
    "zombie": Zombie,
    "rotten": Rotten,
    "lich": Lich,
    "revenant": Revenant,
    "dweller": Dweller,
    "embalmed": Embalmed,
    "gravestepper": Gravestepper,
    "ectoplasm": Ectoplasm,
    "mummy": Mummy,
    "ghost": Ghost,
    "mage": Mage,
    "undead_cleric": UndeadCleric,
    "acolyte": Acolyte,
    "hierophant": Hierophant,
    "congregation": Congregation,
    "censer_bearer": CenserBearer,
    "cultist": Cultist,
    "brimstone_imp": BrimstoneImp,
    "cobalt_demon": CobaltDemon,
    "soot_imp": SootImp,
    "seer": Seer,
    "overseer": Overseer,
    "tesseract": Tesseract,
    "arch_tesseract": ArchTesseract,
    "sun_pharaoh": SunPharaoh,
    "anvil_warden": AnvilWarden,
    "petrified_titan": PetrifiedTitan,
    "shattered_sentinel": ShatteredSentinel,
    "drowned_captain": DrownedCaptain,
    "profaned_seraph": ProfanedSeraph,
    "drowned_abbot": DrownedAbbot,
    "last_dweller": LastDweller,
    "machine_elf": MachineElf,
    "echo_shade": EchoShade,
    "badger": Badger,
    "green_dragon": GreenDragon,
    "ember_cobra": EmberCobra,
    "grass_python": GrassPython,
    "ironhorn": Ironhorn,
    "scavenger": Scavenger,
    "raptor": JungleRaptor,
    "spitter": FrilledSpitter,
    "thornback": Thornback,
    "tyrant_rex": TyrantRex,
    "reef_lobster": ReefLobster,
    "mud_crayfish": MudCrayfish,
    "sea_scorpion": SeaScorpion,
    "trapjaw_worm": TrapjawWorm,
    "tidemother": OldTidemother,
    "hedgehog": Hedgehog,
    "bear": Bear,
    "brown_bear": BrownBear,
    "yeti": Yeti,
    "yeti_patriarch": YetiPatriarch,
    "snow_wolf": SnowWolf,
    "wyrd_hound": WyrdHound,
    "cinder_flagellant": CinderFlagellant,
    "plague_scavenger": PlagueScavenger,
    "brown_horse": BrownHorse,
    "chapel_guardian": ChapelGuardian,
    "zombie_dwarf": ZombieDwarf,
    "mushroom": Mushroom,
    "red_salamander": RedSalamander,
    "goblin": Goblin,
    "orc": Orc,
    "ogre": Ogre,
    "ogre_mage": OgreMage,
    "ogre_warlord": OgreWarlord,
    "pirate": Pirate,
    "barnacled_hulk": BarnacledHulk,
    "sea_hag": SeaHag,
    "drowned_deckhand": DrownedDeckhand,
    "keep_sapper": KeepSapper,
    "banner_shaman": BannerShaman,
    "petrified_golem": PetrifiedGolem,
    "runeforge_sentinel": RuneforgeSentinel,
    "dread_skull": DreadSkull,
    "candelabra_wraith": CandelabraWraith,
    "sconce_crawler": SconceCrawler,
    "merc_barbarian": BarbarianMercenary,
    "merc_rogue": RogueMercenary,
    "merc_hedge_mage": HedgeMageMercenary,
    "merc_bard": BardMercenary,
    "forestman": Forestman,
    "crownwatch_guard": CrownwatchGuard,
    "ozone": Ozone,
    "ink_blot": InkBlot,
    "magma": Magma,
    "quicksilver": Quicksilver,
    "cosmic_tear": CosmicTear,
    "seaweed": Seaweed,
    "penguin": Penguin,
    "butterfly": Butterfly,
    "squirrel": Squirrel,
    "stoat": Stoat,
    "frog": Frog,
    "lantern_turtle": LanternTurtle,
    "lizard": Lizard,
    "rattlesnake": Rattlesnake,
    "crab": Crab,
    "glow_moth": GlowMoth,
    "firefly": Firefly,
    "flame_totem": FlameTotem,
    "snake": Snake,
    "sara": Sara,
    "church_mouse": ChurchMouse,
    "wyrd_rat": WyrdRat,
    "three_eyed_crow": ThreeEyedCrow,
    "loot_chest": LootChest,
}


def spawn_monster(
    species_id: str,
    monster_id: str,
    x: float,
    z: float,
    y: float = 0.0,
    temperament: str = "aggressive",
    facing_deg: float = 0.0,
    seed: int = 0,
    level: int | None = None,
    **kwargs,
) -> Monster:
    """Factory helper to instantiate any registered monster species by id (optionally scaled to `level`)."""
    cls = MONSTER_TYPES[species_id]
    monster = cls(
        monster_id=monster_id,
        x=x,
        z=z,
        y=y,
        temperament=temperament,
        facing_deg=facing_deg,
        seed=seed,
        **kwargs,
    )
    if level is not None:
        monster.set_level(level, heal_to_full=True)
    return monster


__all__ = [
    "Monster",
    "Undead",
    "Beast",
    "Humanoid",
    "Fiend",
    "Ooze",
    "Aquatic",
    "Critter",
    "Skeleton",
    "Zombie",
    "Rotten",
    "Lich",
    "Revenant",
    "Dweller",
    "Embalmed",
    "Gravestepper",
    "Ectoplasm",
    "Mummy",
    "Ghost",
    "Mage",
    "UndeadCleric",
    "Acolyte",
    "Hierophant",
    "Congregation",
    "CenserBearer",
    "Cultist",
    "BrimstoneImp",
    "CobaltDemon",
    "SootImp",
    "Seer",
    "Overseer",
    "Tesseract",
    "ArchTesseract",
    "SunPharaoh",
    "AnvilWarden",
    "PetrifiedTitan",
    "ShatteredSentinel",
    "DrownedCaptain",
    "ProfanedSeraph",
    "DrownedAbbot",
    "LastDweller",
    "MachineElf",
    "EchoShade",
    "Badger",
    "GreenDragon",
    "EmberCobra",
    "GrassPython",
    "Ironhorn",
    "Scavenger",
    "JungleRaptor",
    "FrilledSpitter",
    "Thornback",
    "TyrantRex",
    "ReefLobster",
    "MudCrayfish",
    "SeaScorpion",
    "TrapjawWorm",
    "OldTidemother",
    "Hedgehog",
    "Bear",
    "BrownBear",
    "Yeti",
    "YetiPatriarch",
    "SnowWolf",
    "Horse",
    "BrownHorse",
    "ChapelGuardian",
    "ZombieDwarf",
    "Mushroom",
    "RedSalamander",
    "Goblin",
    "Orc",
    "Ogre",
    "OgreMage",
    "OgreWarlord",
    "Pirate",
    "BarnacledHulk",
    "SeaHag",
    "DrownedDeckhand",
    "KeepSapper",
    "BannerShaman",
    "PetrifiedGolem",
    "RuneforgeSentinel",
    "DreadSkull",
    "CandelabraWraith",
    "SconceCrawler",
    "Mercenary",
    "MercenaryCharacteristic",
    "MERCENARY_CHARACTERISTICS",
    "BarbarianMercenary",
    "RogueMercenary",
    "HedgeMageMercenary",
    "BardMercenary",
    "Forestman",
    "CrownwatchGuard",
    "Ozone",
    "InkBlot",
    "Magma",
    "Quicksilver",
    "CosmicTear",
    "Seaweed",
    "Penguin",
    "Butterfly",
    "Squirrel",
    "Stoat",
    "Frog",
    "LanternTurtle",
    "Lizard",
    "Rattlesnake",
    "Crab",
    "GlowMoth",
    "Firefly",
    "FlameTotem",
    "Snake",
    "Sara",
    "ChurchMouse",
    "WyrdHound",
    "CinderFlagellant",
    "PlagueScavenger",
    "WyrdRat",
    "ThreeEyedCrow",
    "LootChest",
    "LootDropItem",
    "ChestTrap",
    "TrapSpellStep",
    "DEFAULT_LOCKED_CHEST_TRAP",
    "find_nearby_locked_chest",
    "MONSTER_TYPES",
    "spawn_monster",
]
