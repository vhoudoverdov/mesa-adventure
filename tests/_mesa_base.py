"""Shared fixtures and core imports for split mesa-adventure unit test suites."""
from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from world import atmosphere
from world.atmosphere import sample_sky_state
from assets.combat import CombatController
from assets.magic import MAGIC_CATALOG, MagicAttack, MagicBolt, MagicProjectile, SpellSlot, SporeBolt
from assets.monsters import (
    MONSTER_TYPES,
    Aquatic,
    Badger,
    Bear,
    Beast,
    Butterfly,
    Crab,
    Critter,
    DwarvenMiner,
    Frog,
    GlowMoth,
    Humanoid,
    Lizard,
    Rattlesnake,
    LootChest,
    Mage,
    Monster,
    Mushroom,
    Penguin,
    Skeleton,
    Snake,
    Squirrel,
    Stoat,
    Undead,
    Zombie,
    ZombieDwarf,
    spawn_monster,
)
from assets.weapons import (
    WEAPON_CATALOG,
    MagicWeapon,
    MeleeWeapon,
    Pickaxe,
    RangedWeapon,
    Shield,
    ShortSword,
    Trident,
    Weapon,
)
from assets.professions.fishing import FISH_CATALOG, FishingSession, find_cast_target, fishing_stats_for_level, roll_fish_catch
from assets.professions.mining import (
    DEPOSIT_TYPES,
    MINERAL_CATALOG,
    MiningSession,
    find_nearby_deposit,
    mining_stats_for_level,
    roll_mineral_yield,
    tick_deposits,
)
from assets.npcs.mmo_sim import MMOSimulator
from assets.professions.core import PlayerProfile
from core.save_data import load_profile, save_profile
from ui.map_ui import (
    compass_dir,
    cycle_overworld_map_mode,
    format_overworld_coords,
    format_tomb_coords,
    heading_arrow_rotation_z,
)
from core.player import indoor_isometric_pose
from world.tomb_dungeon import DIR_OFFSETS, DIR_OPPOSITE, OVERWORLD_EXIT_ID, TombDungeon, TombRoomWorldData
from world.overworld_data import (
    ALPINE_CENTER,
    BADLANDS_CENTER,
    BIOME_IDS,
    CALDERA_CENTER,
    CAVERNS_EXTERIOR_PORTAL,
    COAST_CENTER,
    DWARVEN_CENTER,
    FAST_TRAVEL_SPOTS,
    FEN_CENTER,
    HOLLOW_CENTER,
    MESA_CENTER,
    PRAIRIE_CENTER,
    TAIGA_CENTER,
    TOMB_EXTERIOR_CENTER,
    TOMB_EXTERIOR_PORTAL,
    VALLEY_CENTER,
    WORLD_BOUND,
    WorldData,
    biome_weight_map,
    biome_weights,
    dominant_biome,
)


class MesaWorldTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.world = WorldData()
