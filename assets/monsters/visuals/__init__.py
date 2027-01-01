"""Per-family Ursina 3D visuals package for Monsters, Critters, Mercenaries, and Props."""
from __future__ import annotations

import sys
import types
from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.monsters.visuals import _common as _mod__common
from assets.monsters.visuals._common import (
    _world_to_ui,
    _ui_layer,
    _set_enabled,
    _CompactHumanoidVisual,
)
from assets.monsters.visuals import props as _mod_props
from assets.monsters.visuals.props import (
    _create_loot_item_entity,
    FlameTotemVisual,
    LootChestVisual,
)
from assets.monsters.visuals import equipment as _mod_equipment
from assets.monsters.visuals.equipment import (
    StaffTipFx,
    StaffTipPalette,
    animate_staff_tip_fx,
    is_staff_weapon_id,
    is_dual_wield_weapon_id,
    build_held_weapon_parts,
    build_held_shield_parts,
    resolve_armor_visual_palette,
    resolve_staff_tip_palette,
    _merc_equip_snapshot,
    _classify_merc_weapon_mode,
)
from assets.monsters.visuals import mercenaries as _mod_mercenaries
from assets.monsters.visuals.mercenaries import (
    BarbarianMercenaryVisual,
    RogueMercenaryVisual,
    HedgeMageMercenaryVisual,
    BardMercenaryVisual,
)
from assets.monsters.visuals import aquatic as _mod_aquatic
from assets.monsters.visuals.aquatic import (
    BarnacledHulkVisual,
)
from assets.monsters.visuals import undead as _mod_undead
from assets.monsters.visuals.undead import (
    SkeletonVisual,
    ZombieVisual,
    DwellerVisual,
    RottenVisual,
    LichVisual,
    RevenantVisual,
    EmbalmedVisual,
    GravestepperVisual,
    ZombieDwarfVisual,
    MageVisual,
    UndeadClericVisual,
    MummyVisual,
    GhostVisual,
    DrownedDeckhandVisual,
    DreadSkullVisual,
    CandelabraWraithVisual,
)
from assets.monsters.visuals import beasts as _mod_beasts
from assets.monsters.visuals.dragons import GreenDragonVisual
from assets.monsters.visuals.savannah import EmberCobraVisual, GrassPythonVisual, IronhornVisual, ScavengerVisual
from assets.monsters.visuals.dinosaurs import (
    FrilledSpitterVisual,
    JungleRaptorVisual,
    ThornbackVisual,
    TyrantRexVisual,
)
from assets.monsters.visuals.drowning_flats import (
    MudCrayfishVisual,
    OldTidemotherVisual,
    ReefLobsterVisual,
    SeaScorpionVisual,
    TrapjawWormVisual,
)
from assets.monsters.visuals.beasts import (
    BadgerVisual,
    HedgehogVisual,
    BearVisual,
    MushroomVisual,
    RedSalamanderVisual,
    GoblinVisual,
    OrcVisual,
    BrownBearVisual,
    HorseVisual,
    BrownHorseVisual,
    ChapelGuardianVisual,
    YetiVisual,
    YetiPatriarchVisual,
    SnowWolfVisual,
    WyrdHoundVisual,
)
from assets.monsters.visuals import humanoids as _mod_humanoids
from assets.monsters.visuals.humanoids import (
    OgreVisual,
    OgreMageVisual,
    OgreWarlordVisual,
    PirateVisual,
    _DarkForestHumanoidVisual,
    ForestmanVisual,
    CrownwatchGuardVisual,
    AcolyteVisual,
    HierophantVisual,
    CongregationVisual,
    CenserBearerVisual,
    CultistVisual,
    SeaHagVisual,
    KeepSapperVisual,
    BannerShamanVisual,
    PetrifiedGolemVisual,
    RuneforgeSentinelVisual,
    CinderFlagellantVisual,
    PlagueScavengerVisual,
)
from assets.monsters.visuals import fiends as _mod_fiends
from assets.monsters.visuals.fiends import (
    BrimstoneImpVisual,
    CobaltDemonVisual,
    SootImpVisual,
    SeerVisual,
    OverseerVisual,
    TesseractVisual,
    EchoShadeVisual,
    ArchTesseractVisual,
    SconceCrawlerVisual,
    MachineElfVisual,
)
from assets.monsters.visuals import oozes as _mod_oozes
from assets.monsters.visuals.oozes import (
    OzoneVisual,
    InkBlotVisual,
    MagmaVisual,
    EctoplasmVisual,
    QuicksilverVisual,
    CosmicTearVisual,
    SeaweedVisual,
)
from assets.monsters.visuals import critters as _mod_critters
from assets.monsters.visuals.critters import (
    PenguinVisual,
    ButterflyVisual,
    SquirrelVisual,
    StoatVisual,
    FrogVisual,
    LizardVisual,
    RattlesnakeVisual,
    CrabVisual,
    GlowMothVisual,
    SnakeVisual,
    FireflyVisual,
    SaraVisual,
    ChurchMouseVisual,
    LanternTurtleVisual,
    WyrdRatVisual,
    ThreeEyedCrowVisual,
)

from assets.monsters.visuals import tomb_bosses as _mod_tomb_bosses
from assets.monsters.visuals.tomb_bosses import (
    SunPharaohVisual,
    AnvilWardenVisual,
    PetrifiedTitanVisual,
    ShatteredSentinelVisual,
    DrownedCaptainVisual,
    ProfanedSeraphVisual,
    DrownedAbbotVisual,
    LastDwellerVisual,
)

MONSTER_VISUAL_BUILDERS = {
    "skeleton": SkeletonVisual,
    "zombie": ZombieVisual,
    "dweller": DwellerVisual,
    "rotten": RottenVisual,
    "lich": LichVisual,
    "revenant": RevenantVisual,
    "embalmed": EmbalmedVisual,
    "gravestepper": GravestepperVisual,
    "mummy": MummyVisual,
    "ghost": GhostVisual,
    "mage": MageVisual,
    "undead_cleric": UndeadClericVisual,
    "acolyte": AcolyteVisual,
    "hierophant": HierophantVisual,
    "congregation": CongregationVisual,
    "censer_bearer": CenserBearerVisual,
    "cultist": CultistVisual,
    "brimstone_imp": BrimstoneImpVisual,
    "cobalt_demon": CobaltDemonVisual,
    "soot_imp": SootImpVisual,
    "seer": SeerVisual,
    "overseer": OverseerVisual,
    "tesseract": TesseractVisual,
    "arch_tesseract": ArchTesseractVisual,
    "sun_pharaoh": SunPharaohVisual,
    "anvil_warden": AnvilWardenVisual,
    "petrified_titan": PetrifiedTitanVisual,
    "shattered_sentinel": ShatteredSentinelVisual,
    "drowned_captain": DrownedCaptainVisual,
    "profaned_seraph": ProfanedSeraphVisual,
    "drowned_abbot": DrownedAbbotVisual,
    "green_dragon": GreenDragonVisual,
    "ember_cobra": EmberCobraVisual,
    "grass_python": GrassPythonVisual,
    "ironhorn": IronhornVisual,
    "scavenger": ScavengerVisual,
    "raptor": JungleRaptorVisual,
    "spitter": FrilledSpitterVisual,
    "thornback": ThornbackVisual,
    "tyrant_rex": TyrantRexVisual,
    "reef_lobster": ReefLobsterVisual,
    "mud_crayfish": MudCrayfishVisual,
    "sea_scorpion": SeaScorpionVisual,
    "trapjaw_worm": TrapjawWormVisual,
    "tidemother": OldTidemotherVisual,
    "last_dweller": LastDwellerVisual,
    "machine_elf": MachineElfVisual,
    "echo_shade": EchoShadeVisual,
    "ozone": OzoneVisual,
    "ink_blot": InkBlotVisual,
    "magma": MagmaVisual,
    "ectoplasm": EctoplasmVisual,
    "quicksilver": QuicksilverVisual,
    "cosmic_tear": CosmicTearVisual,
    "seaweed": SeaweedVisual,
    "badger": BadgerVisual,
    "hedgehog": HedgehogVisual,
    "bear": BearVisual,
    "brown_bear": BrownBearVisual,
    "yeti": YetiVisual,
    "yeti_patriarch": YetiPatriarchVisual,
    "snow_wolf": SnowWolfVisual,
    "brown_horse": BrownHorseVisual,
    "chapel_guardian": ChapelGuardianVisual,
    "zombie_dwarf": ZombieDwarfVisual,
    "mushroom": MushroomVisual,
    "red_salamander": RedSalamanderVisual,
    "goblin": GoblinVisual,
    "orc": OrcVisual,
    "ogre": OgreVisual,
    "ogre_mage": OgreMageVisual,
    "ogre_warlord": OgreWarlordVisual,
    "pirate": PirateVisual,
    "barnacled_hulk": BarnacledHulkVisual,
    "sea_hag": SeaHagVisual,
    "drowned_deckhand": DrownedDeckhandVisual,
    "keep_sapper": KeepSapperVisual,
    "banner_shaman": BannerShamanVisual,
    "petrified_golem": PetrifiedGolemVisual,
    "runeforge_sentinel": RuneforgeSentinelVisual,
    "dread_skull": DreadSkullVisual,
    "candelabra_wraith": CandelabraWraithVisual,
    "sconce_crawler": SconceCrawlerVisual,
    "merc_barbarian": BarbarianMercenaryVisual,
    "merc_rogue": RogueMercenaryVisual,
    "merc_hedge_mage": HedgeMageMercenaryVisual,
    "merc_bard": BardMercenaryVisual,
    "forestman": ForestmanVisual,
    "crownwatch_guard": CrownwatchGuardVisual,
    "penguin": PenguinVisual,
    "butterfly": ButterflyVisual,
    "squirrel": SquirrelVisual,
    "stoat": StoatVisual,
    "frog": FrogVisual,
    "lantern_turtle": LanternTurtleVisual,
    "lizard": LizardVisual,
    "rattlesnake": RattlesnakeVisual,
    "crab": CrabVisual,
    "glow_moth": GlowMothVisual,
    "firefly": FireflyVisual,
    "snake": SnakeVisual,
    "sara": SaraVisual,
    "church_mouse": ChurchMouseVisual,
    "wyrd_hound": WyrdHoundVisual,
    "cinder_flagellant": CinderFlagellantVisual,
    "plague_scavenger": PlagueScavengerVisual,
    "wyrd_rat": WyrdRatVisual,
    "three_eyed_crow": ThreeEyedCrowVisual,
    "loot_chest": LootChestVisual,
    "flame_totem": FlameTotemVisual,
}

_SUBMODULES = (_mod__common, _mod_props, _mod_equipment, _mod_mercenaries, _mod_aquatic, _mod_undead, _mod_beasts, _mod_humanoids, _mod_fiends, _mod_oozes, _mod_critters, _mod_tomb_bosses)
_PROPAGATED_ATTRS = frozenset({
    "Entity", "Text", "Vec3", "camera", "color", "destroy", "scene", "window",
    "Point2", "Point3", "lit_with_shadows_shader", "unlit_shader",
    "_world_to_ui", "_ui_layer", "_set_enabled",
})


class _VisualsPackage(types.ModuleType):
    """Propagates unittest.mock.patch overrides on assets.monsters.visuals to submodules."""

    def __setattr__(self, name: str, value: object) -> None:
        super().__setattr__(name, value)
        if name in _PROPAGATED_ATTRS:
            for mod in _SUBMODULES:
                if hasattr(mod, name):
                    setattr(mod, name, value)


sys.modules[__name__].__class__ = _VisualsPackage
