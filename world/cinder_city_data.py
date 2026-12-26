"""Engine-agnostic outdoor Cursed City dungeon layout, collision, fog-of-war, and rosters for Old Cinderstead.

Entered via Watchman Malachi and Silas Knell's occult Wyrdstone ritual circle at Cinderstead Outskirts,
Old Cinderstead ("The Cursed Ward") is a large, continuous outdoor city expanse (~128u x 134u) with no
room-to-room loading breaks. The player progresses through six interconnected Mordheim-style districts:

    1. South Gate & Ritual Landing (y = 0.0)   — safe arrival alley & Return Ritual Circle
    2. Tanner's Row & The Shambles (y = 0.0)   — leaning charred tenements, side-alley chest & ore vein
    3. The Weeping Square          (y = 0.0)   — central plaza, shattered fountain, Mini-Boss: Magistrate Vane
    4. Wyrd-Canal & Apothecary Yard(y = 0..1)  — stone bridge over glowing canal, courtyard chest & ore vein
    5. The Bell-Tower Commons      (y = 2.0)   — elevated terrace, ruined belfry, Mini-Boss: Alchemist-Reaver Korvath
    6. The Comet Basilica Plaza    (y = 3.0)   — ruined cathedral nave, Final Boss: Lord-Mayor Haldrin + Sanctum Exit

All walkable zones are laid out side-by-side (never vertically stacked), so `sample_ground(x, z)` is exact,
the isometric camera has unobstructed sightlines, and `resolve_collisions` projects smoothly onto the walkable
union while pushing out of spatially indexed obstacle AABBs.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from assets.monsters.cinder_flagellant import CinderFlagellant
from assets.monsters.cultist import Cultist
from assets.monsters.loot_chest import LootChest
from assets.monsters.plague_scavenger import PlagueScavenger
from assets.monsters.revenant import Revenant
from assets.monsters.tomb_bosses import _SanctumBoss
from assets.monsters.wyrd_hound import WyrdHound
from assets.professions.mining import OreDeposit

# --- World bounds & elevation tiers -----------------------------------------------------------------------
CITY_MIN_X: float = -54.0
CITY_MAX_X: float = 62.0
CITY_MIN_Z: float = -16.0
CITY_MAX_Z: float = 124.0

STREET_Y: float = 0.0
BRIDGE_Y: float = 1.0
COMMONS_Y: float = 2.0
BASILICA_Y: float = 3.0
LOFT_HEIGHT: float = 2.25
CANAL_WATER_Y: float = -1.35

# Entry & exit ritual anchors
CITY_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -6.5, 0.0)
CITY_SOUTH_RITUAL_POS: tuple[float, float] = (0.0, -9.2)
CITY_NORTH_RITUAL_POS: tuple[float, float] = (0.0, 117.2)

# South Gate interactable quarantine iron gate (between the two barricade piers at z = 9.5)
SOUTH_GATE_Z: float = 9.5
SOUTH_GATE_HALF_X: float = 3.15
SOUTH_GATE_OBSTACLE: tuple[float, float, float, float, float] = (-3.4, 3.4, 8.9, 10.1, STREET_Y)

# Fog-of-war grid resolution (world units per cell)
FOG_CELL_SIZE: float = 4.0
FOG_REVEAL_RADIUS: float = 18.0


@dataclass(frozen=True)
class CityWalkRect:
    """Walkable axis-aligned street/plaza/stair patch. Ramps interpolate `y0 -> y1` along `ramp_axis`."""

    district: str
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    y0: float
    y1: float | None = None
    ramp_axis: str = ""  # "" (flat) | "x" | "z"
    a0: float = 0.0
    a1: float = 0.0
    is_leap_loft: bool = False

    def contains(self, x: float, z: float, inset: float = 0.0) -> bool:
        return (self.min_x + inset) <= x <= (self.max_x - inset) and (self.min_z + inset) <= z <= (self.max_z - inset)

    def height(self, x: float, z: float) -> float:
        if not self.ramp_axis or self.y1 is None:
            return self.y0
        a = x if self.ramp_axis == "x" else z
        t = (a - self.a0) / (self.a1 - self.a0) if abs(self.a1 - self.a0) > 1e-6 else 0.0
        t = max(0.0, min(1.0, t))
        return self.y0 + (self.y1 - self.y0) * t


@dataclass(frozen=True)
class CityDistrict:
    """Named city pocket for entry toasts, atmosphere tuning, and map labels."""

    district_id: str
    label: str
    center_x: float
    center_z: float
    floor_y: float


DISTRICTS: tuple[CityDistrict, ...] = (
    CityDistrict("south_gate", "South Gate — Ritual Landing", 0.0, -2.0, STREET_Y),
    CityDistrict("tanners_row", "Tanner's Row", -10.0, 22.0, STREET_Y),
    CityDistrict("shambles_alley", "The Shambles", -37.0, 24.0, STREET_Y),
    CityDistrict("weeping_square", "The Weeping Square", 2.0, 48.0, STREET_Y),
    CityDistrict("canal_bridge", "Wyrd-Canal Causeway", 35.0, 54.0, BRIDGE_Y),
    CityDistrict("apothecary_yard", "Apothecary's Yard", 42.0, 74.0, STREET_Y),
    CityDistrict("bell_commons", "Bell-Tower Commons", -16.0, 80.0, COMMONS_Y),
    CityDistrict("cathedral_plaza", "Comet Basilica Plaza", 0.0, 108.0, BASILICA_Y),
)
DISTRICT_BY_ID: dict[str, CityDistrict] = {d.district_id: d for d in DISTRICTS}


# Walkable union of streets, plazas, alleys, bridge ramps, ceremonial stairs, and open ruined-house alcoves.
# Overlapping edges (>= 1.0u overlap at junctions) guarantee smooth collision projection across transitions.
WALK_RECTS: tuple[CityWalkRect, ...] = (
    # 1. South Gate & Ritual Landing
    CityWalkRect("south_gate", -12.0, 12.0, -12.0, 11.0, STREET_Y),
    # 1a. Second-story Leap loft inside west ruined house off South Gate (open facing +X)
    CityWalkRect("south_gate", -21.6, -11.0, -4.6, 1.6, STREET_Y + LOFT_HEIGHT, is_leap_loft=True),
    # 2. Tanner's Row (broad southwest avenue + connector from South Gate)
    CityWalkRect("tanners_row", -28.0, 10.0, 10.0, 35.0, STREET_Y),
    # 2a. Walkable gutted tenement alcove on east side of Tanner's Row (open on -X)
    CityWalkRect("tanners_row", 9.0, 17.2, 16.5, 25.5, STREET_Y),
    # 2b. The Shambles (west side alley off Tanner's Row)
    CityWalkRect("shambles_alley", -46.0, -27.0, 16.0, 32.0, STREET_Y),
    # 2b-loft. Second-story Leap loft inside north ruined house off The Shambles (open facing -Z)
    CityWalkRect("shambles_alley", -41.4, -32.6, 31.0, 40.2, STREET_Y + LOFT_HEIGHT, is_leap_loft=True),
    # 2c. Walkable ruined cellar alcove tucked south of Shambles / Tanner's Row corner (open on +Z)
    CityWalkRect("tanners_row", -34.5, -26.5, 9.5, 17.0, STREET_Y),
    # 3. The Weeping Square (central market plaza)
    CityWalkRect("weeping_square", -20.0, 24.0, 34.0, 62.0, STREET_Y),
    # 3a. Walkable smoldering townhouse alcove on west side of Weeping Square (open on +X)
    CityWalkRect("weeping_square", -28.2, -19.0, 44.0, 53.0, STREET_Y),
    # 4. Wyrd-Canal Causeway: east street (stops at canal bank z=51) -> bridge ramp up -> bridge span -> ramp down
    CityWalkRect("canal_bridge", 23.0, 34.0, 44.0, 51.0, STREET_Y),
    CityWalkRect("canal_bridge", 33.0, 43.0, 46.0, 52.0, STREET_Y, BRIDGE_Y, "z", 46.0, 52.0),
    CityWalkRect("canal_bridge", 33.0, 43.0, 51.0, 61.0, BRIDGE_Y),
    CityWalkRect("canal_bridge", 33.0, 43.0, 60.0, 66.0, BRIDGE_Y, STREET_Y, "z", 60.0, 66.0),
    # 4b. Apothecary's Yard (northeast courtyard)
    CityWalkRect("apothecary_yard", 28.0, 56.0, 65.0, 86.0, STREET_Y),
    # 4b-loft. Second-story Leap loft inside north ruined house off Apothecary's Yard (open facing -Z)
    CityWalkRect("apothecary_yard", 36.4, 47.6, 85.0, 93.6, STREET_Y + LOFT_HEIGHT, is_leap_loft=True),
    # 4c. Walkable burned apothecary shop alcove on east side of Apothecary's Yard (open on -X)
    CityWalkRect("apothecary_yard", 55.0, 62.2, 71.0, 79.0, STREET_Y),
    # 4d. North Canal Walk (elevating stair connector from Apothecary's Yard west to Bell-Tower Commons)
    CityWalkRect("apothecary_yard", 16.0, 29.0, 72.0, 82.0, STREET_Y),
    CityWalkRect("bell_commons", 9.0, 17.0, 72.0, 82.0, COMMONS_Y, STREET_Y, "x", 9.0, 17.0),
    # 5. Grand West Stair from Weeping Square up to Bell-Tower Commons
    CityWalkRect("bell_commons", -14.0, -2.0, 61.0, 69.0, STREET_Y, COMMONS_Y, "z", 61.0, 69.0),
    # 5b. Bell-Tower Commons (elevated northwest plaza)
    CityWalkRect("bell_commons", -42.0, 10.0, 68.0, 92.0, COMMONS_Y),
    # 5c. Walkable ruined gatehouse alcove north of Bell-Tower Commons (open on -Z)
    CityWalkRect("bell_commons", -32.0, -23.0, 91.0, 98.5, COMMONS_Y),
    # 6. Ceremonial Basilica Steps up to the Comet Basilica Plaza
    CityWalkRect("cathedral_plaza", -8.0, 8.0, 91.0, 98.0, COMMONS_Y, BASILICA_Y, "z", 91.0, 98.0),
    # 6b. Comet Basilica Plaza (northern finale courtyard)
    CityWalkRect("cathedral_plaza", -24.0, 24.0, 97.0, 120.0, BASILICA_Y),
)


# Crooked wrought-iron green street lanterns (shared by 3D scene & OBSTACLES so every lamp plinth is solid)
STREET_LANTERN_SPOTS: tuple[tuple[float, float, float], ...] = (
    (-9.5, -2.0, STREET_Y), (9.5, -2.0, STREET_Y),
    (-24.0, 16.0, STREET_Y), (7.5, 22.0, STREET_Y),
    (-36.0, 30.0, STREET_Y), (-16.0, 56.0, STREET_Y),
    (20.0, 42.0, STREET_Y), (32.2, 45.2, STREET_Y),
    (49.0, 78.0, STREET_Y), (-14.0, 72.0, COMMONS_Y),
    (-36.0, 88.0, COMMONS_Y), (-18.0, 102.0, BASILICA_Y),
    (18.0, 102.0, BASILICA_Y),
)

# Solid obstacle AABBs inside walkable zones: (min_x, max_x, min_z, max_z, base_y)
# Kept well-spaced so players, mercenaries, and direct-steering monsters navigate cleanly around them.
_BASE_OBSTACLES: tuple[tuple[float, float, float, float, float], ...] = (
    # South Gate shattered quarantine barricade pillars (wide 6.8u central passage with interactable iron gate)
    (-11.5, -3.4, 8.6, 10.4, STREET_Y),
    (3.4, 11.5, 8.6, 10.4, STREET_Y),
    # Tanner's Row: overturned wagon (+ spilled crate) & gallows dais (+ steps)
    (-18.0, -14.1, 19.0, 22.9, STREET_Y),
    (-2.8, 0.8, 25.1, 28.4, STREET_Y),
    # Weeping Square: central shattered Wyrdstone fountain
    (-1.8, 5.8, 45.2, 52.8, STREET_Y),
    # Apothecary's Yard: ruined alembic stone table
    (41.4, 45.6, 74.2, 77.8, STREET_Y),
    # Bell-Tower Commons: cracked bell-monument plinth
    (-28.5, -23.9, 77.5, 82.1, COMMONS_Y),
    # Comet Basilica Plaza: flanking broken nave pillars (wide 12u central lane)
    (-11.32, -8.68, 102.08, 104.72, BASILICA_Y),
    (8.68, 11.32, 102.08, 104.72, BASILICA_Y),
    (-11.32, -8.68, 110.08, 112.72, BASILICA_Y),
    (8.68, 11.32, 110.08, 112.72, BASILICA_Y),
    # Comet Basilica Plaza: central Wyrdstone comet-spire altar
    (-2.35, 2.35, 110.65, 114.35, BASILICA_Y),
    # Wyrdstone ore vein rock bases (players mine from within 2.7u)
    (-42.65, -41.35, 17.85, 19.15, STREET_Y),
    (50.35, 51.65, 67.85, 69.15, STREET_Y),
)


# Ruined Mordheim building footprints (shared by 3D scene & city map):
# (cx, cz, width_x, depth_z, base_y, yaw_deg, height_tiers, variant, burning, is_alcove, has_loft)
#   yaw_deg faces the street (+Z local = front broken doorway/facade).
#   variant 0..3 = Cinderstead Mordheim ruined houses (gutted/half-collapsed/smoldering)
#   variant 4    = Gothic Clocktower / Belfry
#   variant 5    = Cathedral flank / nave wall
#   is_alcove    = True means ground floor matches a walkable alcove in WALK_RECTS (enterable ambush ruin!)
#   has_loft     = True means exposed second-story timber loft (+LOFT_HEIGHT) reachable only via Leap!
BUILDING_SPECS: tuple[tuple[float, float, float, float, float, float, int, int, bool, bool, bool], ...] = (
    # Framing South Gate & Tanner's Row (west house has exposed 2nd-story Leap loft!)
    (-17.8, -1.5, 8.8, 10.6, STREET_Y, 90.0, 2, 0, True, False, True),
    (17.8, -1.5, 8.8, 10.6, STREET_Y, -90.0, 2, 1, False, False, False),
    # Walkable gutted tenement alcove on east side of Tanner's Row (open facing -X street: yaw=-90)
    (13.6, 21.0, 9.6, 8.2, STREET_Y, -90.0, 2, 2, True, True, False),
    # Walkable ruined cellar alcove tucked south of Shambles / Tanner's Row (open facing +Z: yaw=0)
    (-30.5, 13.0, 8.6, 8.2, STREET_Y, 0.0, 2, 3, False, True, False),
    # Shambles north house with exposed 2nd-story Leap loft (open facing -Z street: yaw=180)
    (-37.0, 36.8, 11.5, 9.0, STREET_Y, 180.0, 2, 0, True, False, True),
    (-51.2, 24.0, 7.6, 12.0, STREET_Y, 90.0, 2, 1, False, False, False),
    # Walkable smoldering townhouse alcove on west side of Weeping Square (open facing +X: yaw=90)
    (-24.0, 48.5, 9.6, 9.2, STREET_Y, 90.0, 2, 0, True, True, False),
    (29.0, 36.0, 8.5, 9.4, STREET_Y, -90.0, 2, 3, True, False, False),
    # Walkable burned apothecary shop alcove on east side of Apothecary's Yard (open facing -X: yaw=-90)
    (59.0, 75.0, 8.6, 7.8, STREET_Y, -90.0, 2, 2, True, True, False),
    # Apothecary Yard north house with exposed 2nd-story Leap loft (open facing -Z courtyard: yaw=180)
    (42.0, 90.4, 14.0, 8.2, STREET_Y, 180.0, 2, 1, False, False, True),
    # Framing Bell-Tower Commons (iconic tall ruined Belfry at x = -48.5, z = 80)
    (-48.5, 80.0, 9.0, 10.0, COMMONS_Y, 0.0, 4, 4, False, False, False),  # variant 4 = Gothic Clocktower / Belfry
    # Walkable ruined gatehouse alcove north of Bell-Tower Commons (open facing -Z: yaw=180)
    (-27.5, 95.0, 9.6, 8.4, COMMONS_Y, 180.0, 2, 3, True, True, False),
    # Framing Comet Basilica Plaza (broken cathedral nave walls & rear apse)
    (-30.5, 108.5, 8.5, 20.0, BASILICA_Y, 0.0, 3, 5, True, False, False),
    (30.5, 108.5, 8.5, 20.0, BASILICA_Y, 0.0, 3, 5, True, False, False),
    (0.0, 125.5, 28.0, 7.0, BASILICA_Y, 0.0, 3, 5, False, False, False),
)


def _build_all_obstacles() -> tuple[tuple[float, float, float, float, float], ...]:
    """Combine base set-piece obstacles, all street lantern plinths, and alcove front wall stubs."""
    out: list[tuple[float, float, float, float, float]] = list(_BASE_OBSTACLES)
    for lx, lz, ly in STREET_LANTERN_SPOTS:
        out.append((lx - 0.28, lx + 0.28, lz - 0.28, lz + 0.28, ly))
    # Add flanking front wall stubs for every walkable alcove ruin (leaving the 4.1u central doorway open)
    door_half = 2.05
    wall_t = 0.36
    for cx, cz, hw, hd, by, yaw, _tiers, _var, _burn, is_alcove, _loft in BUILDING_SPECS:
        if not is_alcove:
            continue
        rad = math.radians(yaw)
        cos_y = math.cos(rad)
        sin_y = math.sin(rad)
        stub_w = max(0.5, hw * 0.5 - door_half)
        for sign in (-1.0, 1.0):
            lx0 = sign * door_half
            lx1 = sign * (door_half + stub_w)
            lz0 = hd * 0.5 - wall_t
            lz1 = hd * 0.5
            xs: list[float] = []
            zs: list[float] = []
            for lx in (lx0, lx1):
                for lz in (lz0, lz1):
                    xs.append(cx + lx * cos_y + lz * sin_y)
                    zs.append(cz - lx * sin_y + lz * cos_y)
            out.append((min(xs), max(xs), min(zs), max(zs), by))
    return tuple(out)


OBSTACLES: tuple[tuple[float, float, float, float, float], ...] = _build_all_obstacles()


# ----------------------------------------------------------------------------------------------------------
# Cursed City Resident Variants & Named Bosses
# ----------------------------------------------------------------------------------------------------------
class MadBurgher(CinderFlagellant):
    """Frenzied Cinderstead resident swinging a wyrd-tainted censer; keeps CinderFlagellant 3D rig."""

    def __init__(self, monster_id: str, x: float, z: float, y: float = 0.0, *, label: str = "Crazed Burgher", **kw):
        self._custom_name = label
        super().__init__(monster_id=monster_id, x=x, z=z, y=y, **kw)

    @property
    def name(self) -> str:
        return self._custom_name

    @property
    def sight_range(self) -> float:
        return 11.5

    @property
    def leash_range(self) -> float:
        return 20.0


class MaddenedApothecary(PlagueScavenger):
    """Deranged Cinderstead apothecary/scavenger hurling volatile green flasks."""

    def __init__(self, monster_id: str, x: float, z: float, y: float = 0.0, *, label: str = "Maddened Apothecary", **kw):
        self._custom_name = label
        super().__init__(monster_id=monster_id, x=x, z=z, y=y, **kw)

    @property
    def name(self) -> str:
        return self._custom_name

    @property
    def sight_range(self) -> float:
        return 12.5

    @property
    def leash_range(self) -> float:
        return 22.0


class MagistrateVane(_SanctumBoss, CinderFlagellant):
    """Mini-Boss #1 (The Weeping Square): Cinderstead's raving magistrate, crowned in green embers."""

    base_level = 18

    @property
    def name(self) -> str:
        return "Magistrate Vane, the Raving"

    @property
    def max_hp(self) -> int:
        return 46

    @property
    def attack_damage(self) -> int:
        return 5

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 24.0


class ReaverKorvath(_SanctumBoss, PlagueScavenger):
    """Mini-Boss #2 (Bell-Tower Commons): Master alchemist-raider pelting the terrace with wyrd-bombs."""

    base_level = 20
    BOMB_COOLDOWN = 2.1

    @property
    def name(self) -> str:
        return "Alchemist-Reaver Korvath"

    @property
    def max_hp(self) -> int:
        return 54

    @property
    def attack_damage(self) -> int:
        return 5

    @property
    def sight_range(self) -> float:
        return 15.0

    @property
    def leash_range(self) -> float:
        return 24.0


class LordMayorHaldrin(_SanctumBoss, Revenant):
    """Final Boss (Comet Basilica Plaza): The shard-crowned lord of Old Cinderstead."""

    base_level = 22

    @property
    def name(self) -> str:
        return "Lord-Mayor Haldrin, the Shard-Crowned"

    @property
    def max_hp(self) -> int:
        return 78

    @property
    def attack_damage(self) -> int:
        return 6

    @property
    def move_speed(self) -> float:
        return 2.25 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def collision_radius(self) -> float:
        return 0.62


# ----------------------------------------------------------------------------------------------------------
# CinderCityWorldData
# ----------------------------------------------------------------------------------------------------------
class CinderCityWorldData:
    """Continuous outdoor Cursed City dungeon: walkable street union, spatial obstacle grid, enemies & fog-of-war."""

    def __init__(self) -> None:
        self.name: str = "Old Cinderstead — The Cursed Ward"
        self.walk_rects: tuple[CityWalkRect, ...] = WALK_RECTS
        self.obstacles: tuple[tuple[float, float, float, float, float], ...] = OBSTACLES
        self.monsters: list = []
        self.ore_deposits: list[OreDeposit] = []
        self.explored_cells: set[tuple[int, int]] = set()
        self.discovered_districts: set[str] = set()
        self.south_gate_open: bool = False
        self._obs_cell_size: float = 12.0
        self._obs_grid: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = {}
        self._build_obstacle_grid()
        self.populate()

    def _build_obstacle_grid(self) -> None:
        cs = self._obs_cell_size
        grid: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = {}
        for obs in self.obstacles:
            mnx, mxx, mnz, mxz, _fy = obs
            gx0 = int(math.floor((mnx - 1.5) / cs))
            gx1 = int(math.floor((mxx + 1.5) / cs))
            gz0 = int(math.floor((mnz - 1.5) / cs))
            gz1 = int(math.floor((mxz + 1.5) / cs))
            for gx in range(gx0, gx1 + 1):
                for gz in range(gz0, gz1 + 1):
                    grid.setdefault((gx, gz), []).append(obs)
        self._obs_grid = grid

    def populate(self) -> None:
        """Spawn (or reset) all cursed residents, mini-bosses, final boss, chests, and Wyrdstone veins."""
        self.monsters.clear()
        self.ore_deposits.clear()
        self.explored_cells.clear()
        self.discovered_districts.clear()
        self.south_gate_open = False

        def _gy(x: float, z: float) -> float:
            return self.sample_ground(x, z)[0]

        spawns = [
            # Pocket 1->2 threshold: feral pack prowling past South Gate
            WyrdHound("cc_hound_1", -4.5, 16.0, y=_gy(-4.5, 16.0), facing_deg=170.0, seed=4101),
            WyrdHound("cc_hound_2", 3.5, 18.0, y=_gy(3.5, 18.0), facing_deg=-155.0, seed=4102),
            # Pocket 2: Tanner's Row & The Shambles
            MadBurgher("cc_burgher_1", -11.0, 24.0, y=_gy(-11.0, 24.0), label="Crazed Burgher", facing_deg=140.0, seed=4111),
            MadBurgher("cc_burgher_2", -20.5, 28.0, y=_gy(-20.5, 28.0), label="Raving Bell-Zealot", facing_deg=90.0, seed=4112),
            Cultist("cc_cultist_1", -6.0, 29.5, y=_gy(-6.0, 29.5), facing_deg=175.0, seed=4115),
            MaddenedApothecary("cc_apoth_1", -34.0, 23.0, y=_gy(-34.0, 23.0), label="Shambles Scavenger", facing_deg=80.0, seed=4113),
            WyrdHound("cc_hound_3", -38.0, 27.0, y=_gy(-38.0, 27.0), facing_deg=60.0, seed=4114),
            # Pocket 3: The Weeping Square (Mini-Boss #1 + zealot retinue)
            MagistrateVane("cc_boss_vane", 2.0, 56.0, y=_gy(2.0, 56.0), facing_deg=180.0, seed=4201),
            MadBurgher("cc_burgher_3", -9.0, 46.0, y=_gy(-9.0, 46.0), label="Crazed Burgher", facing_deg=155.0, seed=4202),
            MadBurgher("cc_burgher_4", 12.0, 47.0, y=_gy(12.0, 47.0), label="Shard-Touched Watchman", facing_deg=-145.0, seed=4203),
            Cultist("cc_cultist_2", -10.5, 55.0, y=_gy(-10.5, 55.0), facing_deg=140.0, seed=4204),
            # Pocket 4: Wyrd-Canal Causeway & Apothecary's Yard
            MaddenedApothecary("cc_apoth_2", 37.5, 56.0, y=_gy(37.5, 56.0), label="Canal Scavenger", facing_deg=180.0, seed=4301),
            MaddenedApothecary("cc_apoth_3", 48.0, 72.0, y=_gy(48.0, 72.0), label="Maddened Apothecary", facing_deg=-120.0, seed=4302),
            Cultist("cc_cultist_3", 45.5, 80.5, y=_gy(45.5, 80.5), facing_deg=-150.0, seed=4305),
            WyrdHound("cc_hound_4", 35.0, 78.0, y=_gy(35.0, 78.0), facing_deg=110.0, seed=4303),
            MadBurgher("cc_burgher_5", 22.0, 77.0, y=_gy(22.0, 77.0), label="Raving Bell-Zealot", facing_deg=90.0, seed=4304),
            # Pocket 5: Bell-Tower Commons (Mini-Boss #2 + watchmen)
            ReaverKorvath("cc_boss_korvath", -22.0, 84.0, y=_gy(-22.0, 84.0), facing_deg=120.0, seed=4401),
            MadBurgher("cc_burgher_6", -10.0, 78.0, y=_gy(-10.0, 78.0), label="Shard-Touched Watchman", facing_deg=160.0, seed=4402),
            MadBurgher("cc_burgher_7", -32.0, 75.0, y=_gy(-32.0, 75.0), label="Raving Bell-Zealot", facing_deg=70.0, seed=4403),
            Cultist("cc_cultist_4", -15.0, 86.0, y=_gy(-15.0, 86.0), facing_deg=165.0, seed=4404),
            # Pocket 6: Comet Basilica Plaza (Final Boss + fanatical honor guard)
            LordMayorHaldrin("cc_boss_haldrin", 0.0, 107.5, y=_gy(0.0, 107.5), facing_deg=180.0, seed=4501),
            MadBurgher("cc_guard_1", -6.5, 105.0, y=_gy(-6.5, 105.0), label="Shard-Sworn Zealot", facing_deg=165.0, seed=4502),
            MadBurgher("cc_guard_2", 6.5, 105.0, y=_gy(6.5, 105.0), label="Shard-Sworn Zealot", facing_deg=-165.0, seed=4503),
            Cultist("cc_cultist_5", -14.5, 107.5, y=_gy(-14.5, 107.5), facing_deg=155.0, seed=4504),
            Cultist("cc_cultist_6", 14.5, 107.5, y=_gy(14.5, 107.5), facing_deg=-155.0, seed=4505),
            # Hidden Alcove Ambushes (tucked inside gutted doorways & smoldering ruined houses)
            MadBurgher("cc_alcove_tenement", 13.8, 21.0, y=_gy(13.8, 21.0), label="Cellar Lurker", facing_deg=-90.0, seed=4551),
            WyrdHound("cc_alcove_cellar", -30.5, 12.8, y=_gy(-30.5, 12.8), facing_deg=10.0, seed=4552),
            MaddenedApothecary("cc_alcove_square", -24.2, 48.5, y=_gy(-24.2, 48.5), label="Alley Bomber", facing_deg=90.0, seed=4553),
            MadBurgher("cc_alcove_shop", 58.6, 75.0, y=_gy(58.6, 75.0), label="Charred Shopkeep", facing_deg=-90.0, seed=4554),
            MaddenedApothecary("cc_alcove_gatehouse", -27.5, 95.0, y=_gy(-27.5, 95.0), label="Belfry Fanatic", facing_deg=180.0, seed=4555),
        ]
        # Tune levels cleanly along the progression curve (Lv 14 -> 22)
        level_map = {
            "cc_hound_1": 14, "cc_hound_2": 14,
            "cc_burgher_1": 15, "cc_burgher_2": 15, "cc_cultist_1": 16, "cc_apoth_1": 16, "cc_hound_3": 15,
            "cc_boss_vane": 18, "cc_burgher_3": 16, "cc_burgher_4": 16, "cc_cultist_2": 17,
            "cc_apoth_2": 17, "cc_apoth_3": 18, "cc_cultist_3": 18, "cc_hound_4": 17, "cc_burgher_5": 17,
            "cc_boss_korvath": 20, "cc_burgher_6": 18, "cc_burgher_7": 18, "cc_cultist_4": 19,
            "cc_boss_haldrin": 22, "cc_guard_1": 19, "cc_guard_2": 19, "cc_cultist_5": 20, "cc_cultist_6": 20,
            "cc_alcove_tenement": 15, "cc_alcove_cellar": 15,
            "cc_alcove_square": 17, "cc_alcove_shop": 18, "cc_alcove_gatehouse": 19,
        }
        for m in spawns:
            lvl = level_map.get(m.id)
            if lvl is not None and hasattr(m, "set_level"):
                m.set_level(lvl)
            self.monsters.append(m)

        # Loot Chests tucked in side alleys, mini-boss plazas, Grand Vault, and 2nd-story Leap lofts
        chest_specs = (
            ("cc_chest_shambles", -43.5, 24.0, False, 4601),
            ("cc_chest_square", 20.5, 58.0, True, 4602),
            ("cc_chest_apothecary", 52.5, 82.0, False, 4603),
            ("cc_chest_belfry", -38.5, 86.0, True, 4604),
            ("cc_chest_basilica", 0.0, 115.2, False, 4605),
            # Second-story ruined-house chests requiring Leap to reach
            ("cc_chest_loft_south", -17.8, -1.5, False, 4611),
            ("cc_chest_loft_shambles", -37.0, 36.8, False, 4612),
            ("cc_chest_loft_apothecary", 42.0, 90.4, True, 4613),
        )
        for cid, cx, cz, locked, cseed in chest_specs:
            self.monsters.append(
                LootChest(
                    monster_id=cid,
                    x=cx,
                    z=cz,
                    y=_gy(cx, cz),
                    facing_deg=180.0,
                    seed=cseed,
                    is_locked=locked,
                )
            )

        # Wyrdstone ore veins in the Shambles & Apothecary Yard
        ore_specs = (
            ("cc_wyrd_1", "wyrdstone", "cinderstead", -42.0, 18.5, 1.12, 24.0),
            ("cc_wyrd_2", "wyrdstone", "cinderstead", 51.0, 68.5, 1.15, -38.0),
        )
        for dep_id, dep_type, biome_id, ox, oz, sc, yaw in ore_specs:
            self.ore_deposits.append(
                OreDeposit(
                    id=dep_id,
                    deposit_type=dep_type,
                    biome=biome_id,
                    x=ox,
                    y=_gy(ox, oz),
                    z=oz,
                    scale=sc,
                    rot_deg=yaw,
                )
            )

        # Reveal starting South Gate landing area immediately
        self.reveal_around(*CITY_ENTRY_SPAWN[:2])

    # ---- queries -------------------------------------------------------------------------------------------
    def walk_rect_at(self, x: float, z: float) -> CityWalkRect | None:
        best: CityWalkRect | None = None
        loft_fallback: CityWalkRect | None = None
        for r in self.walk_rects:
            if r.contains(x, z):
                if r.is_leap_loft:
                    if loft_fallback is None:
                        loft_fallback = r
                    continue
                if r.ramp_axis:
                    return r
                if best is None:
                    best = r
        return best if best is not None else loft_fallback

    def is_isolated_location(
        self,
        tx: float,
        tz: float,
        ty: float,
        fx: float,
        fz: float,
        fy: float,
    ) -> bool:
        """Return True if `(tx, tz, ty)` cannot be walked to from `(fx, fz, fy)` (e.g. 2nd-story Leap loft)."""
        return abs(ty - fy) > 0.72

    def district_at(self, x: float, z: float) -> str:
        r = self.walk_rect_at(x, z)
        return r.district if r is not None else "south_gate"

    def district_label(self, x: float, z: float) -> str:
        did = self.district_at(x, z)
        d = DISTRICT_BY_ID.get(did)
        return d.label if d is not None else "Old Cinderstead"

    def sample_ground(self, x: float, z: float, current_y: float | None = None) -> tuple[float, bool]:
        r = self.walk_rect_at(x, z)
        if r is None:
            return STREET_Y, False
        return r.height(x, z), False

    def sample_ground_3d(self, x: float, z: float, current_y: float) -> tuple[float, bool]:
        return self.sample_ground(x, z, current_y=current_y)

    def _project_walkable(self, x: float, z: float, inset: float) -> tuple[float, float]:
        best_d = float("inf")
        bx, bz = x, z
        for r in self.walk_rects:
            cx = max(r.min_x + inset, min(r.max_x - inset, x))
            cz = max(r.min_z + inset, min(r.max_z - inset, z))
            d = (cx - x) ** 2 + (cz - z) ** 2
            if d < best_d:
                best_d, bx, bz = d, cx, cz
                if d == 0.0:
                    break
        return bx, bz

    def resolve_collisions(
        self,
        x: float,
        z: float,
        player_radius: float = 0.36,
        y: float | None = None,
    ) -> tuple[float, float]:
        r = player_radius
        if y is None:
            y = self.sample_ground(x, z)[0]
        x, z = self._project_walkable(x, z, r)

        cell = (int(math.floor(x / self._obs_cell_size)), int(math.floor(z / self._obs_cell_size)))
        nearby = list(self._obs_grid.get(cell, ()))
        if not self.south_gate_open:
            nearby.append(SOUTH_GATE_OBSTACLE)
        for (mnx, mxx, mnz, mxz, fy) in nearby:
            if y < fy - 0.9 or y > fy + 3.4:
                continue
            nx = max(mnx, min(mxx, x))
            nz = max(mnz, min(mxz, z))
            dx, dz = x - nx, z - nz
            d2 = dx * dx + dz * dz
            if d2 >= r * r:
                continue
            if d2 > 1e-9:
                d = math.sqrt(d2)
                x = nx + dx / d * r
                z = nz + dz / d * r
            else:
                exits = ((x - mnx, -1.0, 0.0), (mxx - x, 1.0, 0.0), (z - mnz, 0.0, -1.0), (mxz - z, 0.0, 1.0))
                dist, ux, uz = min(exits, key=lambda e: e[0])
                x += ux * (dist + r)
                z += uz * (dist + r)

        return self._project_walkable(x, z, r)

    def resolve_collisions_3d(self, x: float, z: float, current_y: float, player_radius: float = 0.36) -> tuple[float, float]:
        return self.resolve_collisions(x, z, player_radius=player_radius, y=current_y)

    # ---- fog-of-war & interaction anchors ------------------------------------------------------------------
    def reveal_around(self, px: float, pz: float, radius: float = FOG_REVEAL_RADIUS) -> bool:
        """Reveal fog-of-war cells within `radius` of `(px, pz)`. Returns True if any new cell was revealed."""
        cs = FOG_CELL_SIZE
        gx0 = int(math.floor((px - radius) / cs))
        gx1 = int(math.floor((px + radius) / cs))
        gz0 = int(math.floor((pz - radius) / cs))
        gz1 = int(math.floor((pz + radius) / cs))
        r2 = radius * radius
        added = False
        for gx in range(gx0, gx1 + 1):
            cx = (gx + 0.5) * cs
            dx2 = (cx - px) ** 2
            for gz in range(gz0, gz1 + 1):
                cz = (gz + 0.5) * cs
                if dx2 + (cz - pz) ** 2 <= r2:
                    key = (gx, gz)
                    if key not in self.explored_cells:
                        self.explored_cells.add(key)
                        added = True
        did = self.district_at(px, pz)
        if did not in self.discovered_districts:
            self.discovered_districts.add(did)
            added = True
        return added

    def is_cell_explored(self, x: float, z: float) -> bool:
        return (int(math.floor(x / FOG_CELL_SIZE)), int(math.floor(z / FOG_CELL_SIZE))) in self.explored_cells

    def is_near_exit(self, px: float, pz: float, radius: float = 2.6) -> bool:
        """True near either the South Arrival Ritual Circle or the North Sanctum Return Ritual Circle."""
        if math.hypot(px - CITY_SOUTH_RITUAL_POS[0], pz - CITY_SOUTH_RITUAL_POS[1]) <= radius:
            return True
        if math.hypot(px - CITY_NORTH_RITUAL_POS[0], pz - CITY_NORTH_RITUAL_POS[1]) <= radius:
            return True
        return False

    def set_south_gate(self, is_open: bool) -> None:
        """Open or close the South Gate quarantine iron gate."""
        self.south_gate_open = bool(is_open)

    def is_near_south_gate(self, px: float, pz: float) -> bool:
        """True when standing near either side of the South Gate quarantine iron gate."""
        return abs(px) <= (SOUTH_GATE_HALF_X + 0.85) and abs(pz - SOUTH_GATE_Z) <= 2.4

    def in_south_gate_sweep(self, px: float, pz: float) -> bool:
        """True when standing directly inside the closing sweep of the South Gate leaves."""
        return abs(px) <= (SOUTH_GATE_HALF_X + 0.45) and abs(pz - SOUTH_GATE_Z) <= 1.35

    def is_boss_alive(self, boss_id: str = "cc_boss_haldrin") -> bool:
        for m in self.monsters:
            if m.id == boss_id:
                return bool(m.alive and not m.removed)
        return False

    def active_bosses(self) -> list:
        return [m for m in self.monsters if getattr(m, "monster_rank", "") == "boss" and m.alive and not m.removed]

    def active_chests(self) -> list:
        return [m for m in self.monsters if m.species_id == "loot_chest" and m.alive and not m.removed]
