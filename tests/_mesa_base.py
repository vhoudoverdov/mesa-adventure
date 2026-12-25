"""Shared fixtures and core imports for split mesa-adventure unit test suites."""
from __future__ import annotations

import copy
import functools
import json
import random
import tempfile
import unittest
from pathlib import Path

from world import atmosphere
from world.atmosphere import sample_sky_state
from core import astral, weather_fronts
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
from assets.professions.fishing import FISH_CATALOG, POND_CATALOG, FishingSession, find_cast_target, fishing_stats_for_level, roll_fish_catch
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


_TEMPLATE_WORLD: WorldData | None = None


def clone_world_data() -> WorldData:
    """Return an isolated deep copy of a single cached `WorldData()` template (avoids ~220 heightfield evals per test)."""
    global _TEMPLATE_WORLD
    if _TEMPLATE_WORLD is None:
        _TEMPLATE_WORLD = WorldData()
    return copy.deepcopy(_TEMPLATE_WORLD)


@functools.lru_cache(maxsize=1)
def get_wiki_data() -> dict:
    """Load and parse `wiki/data.json` once per test runner process."""
    wiki_path = Path(__file__).resolve().parent.parent / "wiki" / "data.json"
    return json.loads(wiki_path.read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=24)
def cached_dungeon(theme: str = "sun_tomb", seed: int = 42, num_rooms: int = 25) -> TombDungeon:
    """Generate and cache a read-only `TombDungeon` for deterministic layout/spawn tests."""
    return TombDungeon.generate(num_rooms=num_rooms, seed=seed, theme=theme)


@functools.lru_cache(maxsize=1)
def get_shared_emergence_year_run():
    """Run one shared 101-day (4-season + Year 2 rollover) hourly EmergenceManager + WorldHistory simulation.

    Shared across read-only long-horizon tests in `test_ecology`, `test_virtual_explorers`, and `test_market`
    so the headless suite runs one 2,424-hour soak instead of four separate multi-month loops.
    """
    from core.emergence import EmergenceManager
    from core.history import WorldHistory
    from core.market import GOODS

    em = EmergenceManager(seed=19)
    hist = WorldHistory()
    em.history = hist
    market_samples: dict[str, list[float]] = {g: [] for g in GOODS}
    for _ in range(24 * 101):
        hist.advance_hours(1.0)
        em.tick_game_hours(1.0)
        for g in GOODS:
            market_samples[g].append(em.market.index(g))
    return em, hist, market_samples


class MesaWorldTestCase(unittest.TestCase):
    def setUp(self) -> None:
        # A game booted by an earlier test leaves its sky and weather active, which scales elemental damage.
        for module, name in ((astral, "astral"), (weather_fronts, "weather_fronts")):
            setter = getattr(module, f"set_active_{name}")
            self.addCleanup(setter, getattr(module, f"active_{name}")())
            setter(None)
        self.world = clone_world_data()
