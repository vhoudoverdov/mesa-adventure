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

from assets.monsters.brimstone_imp import BrimstoneImp
from assets.monsters.cinder_flagellant import CinderFlagellant
from assets.monsters.cultist import Cultist
from assets.monsters.loot_chest import LootChest
from assets.monsters.plague_scavenger import PlagueScavenger
from assets.monsters.revenant import Revenant
from assets.monsters.three_eyed_crow import ThreeEyedCrow
from assets.monsters.tomb_bosses import _SanctumBoss
from assets.monsters.wyrd_hound import WyrdHound
from assets.professions.mining import OreDeposit
from core.cinder_wards import CULTISTS, FLAGELLANTS, HALDRIN, SCAVENGERS, WardSnapshot
from core.living_dungeons import INFESTATION_SUFFIX

# --- World bounds & elevation tiers -----------------------------------------------------------------------
CITY_MIN_X: float = -54.0
CITY_MAX_X: float = 62.0
CITY_MIN_Z: float = -16.0
CITY_MAX_Z: float = 124.0

STREET_Y: float = 0.0
BRIDGE_Y: float = 1.0
COMMONS_Y: float = 2.0
BASILICA_Y: float = 3.0
LOFT_HEIGHT: float = 3.6  # a full ground floor below: plainly a second story, reached only by Leap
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


class HierophantYsmere(_SanctumBoss, Cultist):
    """Champion of the Star Cult: a veiled hierophant who opens rifts faster than any of the flock."""

    base_level = 20
    SUMMON_COOLDOWN = 9.0

    @property
    def name(self) -> str:
        return "Hierophant Ysmere"

    @property
    def max_hp(self) -> int:
        return 52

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


class BellMotherAnsgard(_SanctumBoss, CinderFlagellant):
    """Lord of the Basilica when the Flagellants crown their own: a bell-swinging zealot who never tires."""

    base_level = 22

    @property
    def name(self) -> str:
        return "Bell-Mother Ansgard"

    @property
    def max_hp(self) -> int:
        return 84

    @property
    def attack_damage(self) -> int:
        return 6

    @property
    def move_speed(self) -> float:
        return 2.95 * self.enrage_factor

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 26.0


class SalvageKingDrosk(_SanctumBoss, PlagueScavenger):
    """Lord of the Basilica when the Scavengers win it: throws wyrd-bombs faster than you can count them."""

    base_level = 22
    BOMB_COOLDOWN = 1.5

    @property
    def name(self) -> str:
        return "Salvage-King Drosk"

    @property
    def max_hp(self) -> int:
        return 72

    @property
    def attack_damage(self) -> int:
        return 6

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 26.0


class StarVicar(_SanctumBoss, Cultist):
    """Lord of the Basilica when the Star Cult rises: keeps three fiends at heel."""

    base_level = 22
    SUMMON_COOLDOWN = 7.5
    MAX_ACTIVE_DEMONS = 3

    @property
    def name(self) -> str:
        return "The Star-Vicar"

    @property
    def max_hp(self) -> int:
        return 70

    @property
    def attack_damage(self) -> int:
        return 5

    @property
    def sight_range(self) -> float:
        return 16.0

    @property
    def leash_range(self) -> float:
        return 26.0


CHAMPIONS = {
    FLAGELLANTS: ("cc_boss_vane", MagistrateVane, 18),
    SCAVENGERS: ("cc_boss_korvath", ReaverKorvath, 20),
    CULTISTS: ("cc_boss_ysmere", HierophantYsmere, 20),
}
LORDS = {
    HALDRIN: ("cc_boss_haldrin", LordMayorHaldrin),
    FLAGELLANTS: ("cc_boss_ansgard", BellMotherAnsgard),
    SCAVENGERS: ("cc_boss_drosk", SalvageKingDrosk),
    CULTISTS: ("cc_boss_vicar", StarVicar),
}

# ----------------------------------------------------------------------------------------------------------
# Garrisons: who stands where depends on which faction holds the ward (`core/cinder_wards.py`)
# ----------------------------------------------------------------------------------------------------------
# ward -> posts (x, z, facing, level). The holder's `KITS` fill them in order.
WARD_POSTS: dict[str, tuple[tuple[float, float, float, int], ...]] = {
    "tanners_row": (
        (-4.5, 16.0, 170.0, 14), (3.5, 18.0, -155.0, 14), (-11.0, 24.0, 140.0, 15), (-20.5, 28.0, 90.0, 15),
        (-6.0, 29.5, 175.0, 16),
    ),
    "shambles_alley": ((-34.0, 23.0, 80.0, 16), (-38.0, 27.0, 60.0, 15), (-41.0, 21.5, 80.0, 16)),
    "weeping_square": ((-9.0, 46.0, 155.0, 16), (12.0, 47.0, -145.0, 16), (-10.5, 55.0, 140.0, 17)),
    "canal_bridge": ((37.5, 56.0, 180.0, 17), (29.0, 46.0, -90.0, 17)),
    "apothecary_yard": (
        (48.0, 72.0, -120.0, 18), (45.5, 80.5, -150.0, 18), (35.0, 78.0, 110.0, 17), (22.0, 77.0, 90.0, 17),
    ),
    "bell_commons": ((-10.0, 78.0, 160.0, 18), (-32.0, 75.0, 70.0, 18), (-15.0, 86.0, 165.0, 19)),
}
BASILICA_POSTS: tuple[tuple[float, float, float, int], ...] = (
    (-6.5, 105.0, 165.0, 19), (6.5, 105.0, -165.0, 19), (-14.5, 107.5, 155.0, 20), (14.5, 107.5, -155.0, 20),
)
# Ambushers tucked inside the open ruins: (key, ward, x, z, facing, level)
ALCOVE_POSTS: tuple[tuple[str, str, float, float, float, int], ...] = (
    ("tenement", "tanners_row", 13.8, 21.0, -90.0, 15),
    ("cellar", "tanners_row", -30.5, 12.8, 10.0, 15),
    ("square", "weeping_square", -24.2, 48.5, 90.0, 17),
    ("shop", "apothecary_yard", 58.6, 75.0, -90.0, 18),
    ("gatehouse", "bell_commons", -27.5, 95.0, 180.0, 19),
)
CHAMPION_POSTS: dict[str, tuple[float, float, float]] = {
    "tanners_row": (-10.0, 31.8, 180.0),
    "shambles_alley": (-37.0, 19.5, 90.0),
    "weeping_square": (2.0, 56.0, 180.0),
    "canal_bridge": (27.5, 48.5, -90.0),
    "apothecary_yard": (38.5, 71.0, 180.0),
    "bell_commons": (-22.0, 84.0, 120.0),
}
# Streets two wards share: a rival patrol walks in from the second ward when their holders differ.
BORDERS: tuple[tuple[str, str, float, float], ...] = (
    ("tanners_row", "shambles_alley", -24.5, 24.5),
    ("weeping_square", "tanners_row", -4.0, 38.0),
    ("canal_bridge", "weeping_square", 25.5, 47.5),
    ("bell_commons", "weeping_square", -8.0, 71.5),
    ("apothecary_yard", "bell_commons", 25.0, 74.5),
)
MAX_PATROLS: int = 2
WARD_CENTRES: dict[str, tuple[float, float]] = {
    "tanners_row": (-9.0, 21.0), "shambles_alley": (-37.0, 23.0), "weeping_square": (9.0, 42.0),
    "canal_bridge": (28.5, 47.5), "apothecary_yard": (37.0, 80.0), "bell_commons": (-12.0, 82.0),
}
GIDEON_SPOTS: dict[str, tuple[float, float]] = {
    "tanners_row": (-24.0, 31.0), "shambles_alley": (-30.0, 29.8), "weeping_square": (-15.5, 38.0),
    "canal_bridge": (28.5, 49.6), "apothecary_yard": (31.5, 83.0), "bell_commons": (-38.5, 72.0),
}


def _burgher(label: str):
    return lambda mid, x, z, y, f, s: MadBurgher(mid, x, z, y=y, label=label, facing_deg=f, seed=s)


def _bomber(label: str):
    return lambda mid, x, z, y, f, s: MaddenedApothecary(mid, x, z, y=y, label=label, facing_deg=f, seed=s)


def _hound(mid, x, z, y, f, s):
    return WyrdHound(mid, x, z, y=y, facing_deg=f, seed=s)


def _cultist(mid, x, z, y, f, s):
    return Cultist(mid, x, z, y=y, facing_deg=f, seed=s)


KITS = {
    FLAGELLANTS: (_burgher("Crazed Burgher"), _burgher("Raving Bell-Zealot"), _burgher("Shard-Touched Watchman")),
    SCAVENGERS: (_bomber("Plague-Mask Scavenger"), _hound, _bomber("Maddened Apothecary"), _hound),
    CULTISTS: (_cultist, _burgher("Chalk Thrall")),
    # Haldrin's own court is a mix of the city's broken and its cult.
    HALDRIN: (_burgher("Shard-Sworn Zealot"), _burgher("Shard-Sworn Zealot"), _cultist, _cultist),
}


def _infested_wards(snap: WardSnapshot) -> dict[str, int]:
    """ward -> extra bodies: one in two wards while the city is stirring, two everywhere once it is infested."""
    import zlib

    if snap.infestation != 1:
        return {w: 2 if snap.infestation > 1 else 0 for w in WARD_POSTS}
    stirred = sorted(WARD_POSTS, key=lambda w: zlib.crc32(f"infest|{w}|{snap.reign}".encode()))[:2]
    return {w: int(w in stirred) for w in WARD_POSTS}


AMBUSHERS = {
    FLAGELLANTS: _burgher("Cellar Lurker"), SCAVENGERS: _bomber("Alley Bomber"), CULTISTS: _burgher("Hooded Lurker"),
}

# id, x, z, locked, seed, ward ("" = nobody's)
CHEST_SPECS: tuple[tuple[str, float, float, bool, int, str], ...] = (
    ("cc_chest_shambles", -43.5, 24.0, False, 4601, "shambles_alley"),
    ("cc_chest_square", 20.5, 58.0, True, 4602, "weeping_square"),
    ("cc_chest_apothecary", 52.5, 82.0, False, 4603, "apothecary_yard"),
    ("cc_chest_belfry", -38.5, 86.0, True, 4604, "bell_commons"),
    ("cc_chest_basilica", 0.0, 115.2, False, 4605, ""),
    # Second-story ruined-house chests: reached only by Leap
    ("cc_chest_loft_south", -17.8, -1.5, False, 4611, "tanners_row"),
    ("cc_chest_loft_shambles", -37.0, 36.8, False, 4612, "shambles_alley"),
    ("cc_chest_loft_apothecary", 42.0, 90.4, True, 4613, "apothecary_yard"),
)
SEWER_CHEST = ("cc_chest_sewer", 52.5, 28.5, True, 4621, "")
# Extra rolls (or fewer) in a ward's chests: scavengers hoard, flagellants burn worldly goods.
CHEST_BONUS: dict[str, int] = {FLAGELLANTS: -1, SCAVENGERS: 2, CULTISTS: 1}

ORE_SPECS: tuple[tuple[str, float, float, float, float], ...] = (
    ("cc_wyrd_1", -42.0, 18.5, 1.12, 24.0),
    ("cc_wyrd_2", 51.0, 68.5, 1.15, -38.0),
)
_BASE_ORE_IDS = frozenset(o[0] for o in ORE_SPECS)  # their rock bases are already in OBSTACLES
_UNBUILT = object()
TIDE_ORE_SPECS: dict[str, tuple[tuple[str, float, float, float, float], ...]] = {
    "low": (("cc_wyrd_bed_1", 58.6, 55.0, 1.20, 15.0), ("cc_wyrd_bed_2", 47.0, 31.0, 1.22, -20.0)),
    "high": (("cc_wyrd_high_1", 18.5, 38.5, 1.10, 40.0), ("cc_wyrd_high_2", -36.5, 78.5, 1.14, -12.0)),
}

# --- the comet's tide ---------------------------------------------------------------------------------------
CANAL_BED_Y: float = -1.25
SEWER: str = "wyrd_sewer"
# Low tide: a stair down from the Apothecary's Yard, the dry canal bed, and the old sewer beyond it.
LOW_TIDE_RECTS: tuple[CityWalkRect, ...] = (
    CityWalkRect(SEWER, 46.0, 51.0, 59.5, 66.0, STREET_Y, CANAL_BED_Y, "z", 65.5, 60.0),
    CityWalkRect(SEWER, 44.6, 61.0, 51.6, 60.5, CANAL_BED_Y),
    CityWalkRect(SEWER, 50.0, 54.6, 40.0, 52.6, CANAL_BED_Y),
    CityWalkRect(SEWER, 45.0, 60.0, 26.0, 41.0, CANAL_BED_Y),
)
# --- faction dressing ---------------------------------------------------------------------------------------
# ward -> prop anchors (x, z, yaw toward the street), kept to the edges so every lane stays open.
DRESS_SPOTS: dict[str, tuple[tuple[float, float, float], ...]] = {
    "tanners_row": ((-26.8, 33.8, 135.0), (-20.0, 11.4, 0.0), (8.7, 33.6, -135.0), (8.6, 12.0, -45.0)),
    "shambles_alley": ((-44.7, 30.8, 135.0), (-32.0, 17.2, 0.0), (-36.5, 17.2, 0.0)),
    "weeping_square": ((-18.7, 35.6, 45.0), (22.6, 36.0, -45.0), (-18.7, 60.5, 135.0), (14.5, 60.8, 180.0)),
    "canal_bridge": ((24.3, 50.0, 90.0), (31.5, 50.0, 180.0)),
    "apothecary_yard": ((29.4, 84.8, 135.0), (54.8, 66.4, -45.0), (29.4, 66.4, 45.0), (55.0, 84.8, -135.0)),
    "bell_commons": ((-40.7, 69.4, 45.0), (-40.7, 90.8, 135.0), (8.7, 69.4, -45.0), (8.4, 90.6, -135.0), (-18.0, 90.8, 180.0)),
    "cathedral_plaza": ((-22.5, 98.6, 45.0), (22.5, 98.6, -45.0), (-22.5, 118.4, 135.0), (22.5, 118.4, -135.0)),
}
# ward -> flat ground litter (x, z, yaw) in the open street: a hint of who rules it. Keep it few, or the streets look
# littered; and no painted or glowing symbols, which read as interface marks rather than as part of the city.
DECAL_SPOTS: dict[str, tuple[tuple[float, float, float], ...]] = {
    "tanners_row": ((-8.0, 21.0, 10.0), (4.5, 28.5, 35.0)),
    "shambles_alley": ((-33.5, 26.5, 15.0),),
    "weeping_square": ((-12.0, 51.5, -30.0), (12.5, 53.5, 60.0)),
    "canal_bridge": (),
    "apothecary_yard": ((36.0, 73.0, 0.0),),
    "bell_commons": ((-8.0, 74.0, 0.0), (-32.0, 72.5, -25.0)),
    "cathedral_plaza": ((-14.5, 106.0, 45.0), (14.5, 106.0, -45.0)),
}
# Iron cellar grates by the walls (x, z): embers under the houses, and the smoke that seeps up through the bars.
GRATE_SPOTS: tuple[tuple[float, float], ...] = (
    (-10.6, 7.4), (10.4, 5.0), (-26.4, 27.5), (7.4, 33.2), (-44.6, 19.0), (-18.4, 38.0), (22.4, 53.5), (-18.4, 58.5),
    (31.4, 66.8), (54.4, 82.5), (-40.4, 82.0), (8.4, 88.0), (-15.0, 90.4),
)
DECALS: dict[str, tuple[str, ...]] = {
    FLAGELLANTS: ("candle_vigil", "penitent_tracks"), SCAVENGERS: ("salvage_mat", "cart_ruts", "spilled_sack"),
}

# ward -> one line strung overhead (x0, z0, x1, z1, height above street). They run along the sides and far (north) edges:
# the camera looks north and down, so a line across the middle of a street would hide the player.
DRESS_LINES: dict[str, tuple[float, float, float, float, float]] = {
    "tanners_row": (-27.6, 15.0, -27.6, 33.5, 4.7),
    "shambles_alley": (-45.2, 16.4, -45.2, 31.6, 4.8),
    "weeping_square": (-19.4, 61.6, 23.6, 61.6, 4.6),
    "canal_bridge": (32.2, 61.6, 43.8, 61.6, 4.2),
    "apothecary_yard": (28.4, 85.4, 55.6, 85.4, 4.6),
    "bell_commons": (-41.6, 91.6, 9.6, 91.6, 4.8),
}
# faction -> (prop kinds in anchor order, half-size of each on the ground; 0 = flat, walk over it)
DRESS_KITS: dict[str, tuple[tuple[str, float], ...]] = {
    FLAGELLANTS: (("bell_frame", 0.75), ("pyre", 0.80), ("ash_banner", 0.30)),
    SCAVENGERS: (("salvage_heap", 0.85), ("tarp_leanto", 0.85), ("crate_stack", 0.65)),
    CULTISTS: (("rift", 0.60), ("censer_stand", 0.35)),
    HALDRIN: (("shard_banner", 0.30), ("shard_banner", 0.30)),
}


@dataclass(frozen=True)
class DressProp:
    kind: str
    faction: str
    x: float
    y: float
    z: float
    yaw: float
    half: float


# Waypoints for anyone who has to cross the city (bell calls): straight lines between linked points are
# walkable. South Gate stays out of it: its gate may be shut.
ROUTE_NODES: tuple[tuple[float, float], ...] = (
    (-10.0, 24.0), (-27.5, 26.5), (-38.0, 24.0), (-5.0, 35.5), (-10.0, 42.0), (-10.0, 58.0),      # 0-5
    (15.0, 47.0), (28.5, 47.5), (38.0, 48.5), (38.0, 64.5), (38.0, 72.0), (26.0, 78.5),           # 6-11
    (8.0, 77.0), (-8.0, 62.5), (-8.0, 70.5), (-12.0, 80.0), (-31.0, 85.5), (0.0, 89.5),           # 12-17
    (0.0, 99.0), (0.0, 104.5), (-10.0, 50.0),                                                     # 18-20
)
ROUTE_LINKS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (0, 3), (3, 4), (4, 20), (20, 5), (3, 6), (6, 7), (7, 8), (8, 9), (9, 10), (10, 11), (11, 12),
    (12, 15), (5, 13), (13, 14), (14, 15), (12, 14), (15, 16), (15, 17), (12, 17), (17, 18), (18, 19),
)
BELL_POS: tuple[float, float] = (-26.2, 79.8)


# ----------------------------------------------------------------------------------------------------------
# CinderCityWorldData
# ----------------------------------------------------------------------------------------------------------
class CinderCityWorldData:
    """Continuous outdoor Cursed City dungeon: walkable street union, spatial obstacle grid, enemies & fog-of-war.

    What stands in it comes from a `WardSnapshot`. Everything spawned carries a `ward_group`; `configure` rebuilds only
    the groups whose part of the snapshot changed, so a ward you cleared stays clear until somebody else takes it.
    """

    LEAP_RISE: float = LOFT_HEIGHT + 0.2  # how high a Leap climbs here: enough for the lofts

    def __init__(self) -> None:
        self.name: str = "Old Cinderstead — The Cursed Ward"
        self.walk_rects: tuple[CityWalkRect, ...] = WALK_RECTS
        self.obstacles: tuple[tuple[float, float, float, float, float], ...] = OBSTACLES
        self.monsters: list = []
        self.ore_deposits: list[OreDeposit] = []
        self.explored_cells: set[tuple[int, int]] = set()
        self.discovered_districts: set[str] = set()
        self.south_gate_open: bool = False
        self.snapshot: WardSnapshot = WardSnapshot()
        self.dressing: tuple[DressProp, ...] = ()
        self.gideon_npc = None
        self.bell_state: str = "broken"  # "broken" | "ready" | "humming" (kept current by `core/cinder_life.py`)
        self.wyrd_sight: bool = False    # the player's Wyrdstone answers the veins: they show through the fog
        self._group_sigs: dict[str, object] = {}
        self.cleared_stretches: set[str] = set()  # wards (and "basilica") the player emptied since they last filled
        self._obs_cell_size: float = 12.0
        self._obs_grid: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = {}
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

    # ---- building from the war's snapshot ------------------------------------------------------------------
    def populate(self, snapshot: WardSnapshot | None = None) -> None:
        """Start a fresh run: rebuild every group from `snapshot` (default: the current one) and forget the map."""
        self.monsters[:] = [m for m in self.monsters if m.is_player_ally]
        self.explored_cells.clear()
        self.discovered_districts.clear()
        self.south_gate_open = False
        self._group_sigs = {}
        self.cleared_stretches.clear()
        self._apply(snapshot if snapshot is not None else self.snapshot)
        # Reveal starting South Gate landing area immediately
        self.reveal_around(*CITY_ENTRY_SPAWN[:2])

    def configure(self, snapshot: WardSnapshot) -> bool:
        """Bring the city up to date on entry. A new reign is a fresh run; otherwise only what changed is rebuilt.

        Returns True when anything changed.
        """
        if snapshot.reign != self.snapshot.reign:
            self.populate(snapshot)
            return True
        # Strays of the last visit: fallen bodies, demons without a master, hounds that caught a scent.
        self.monsters[:] = [m for m in self.monsters if m.is_player_ally or getattr(m, "ward_group", "")]
        return self._apply(snapshot)

    def _group_specs(self, snap: WardSnapshot) -> dict[str, tuple[object, object]]:
        """group -> (signature, builder). A group is rebuilt when its signature differs from the one it stands on."""
        out: dict[str, tuple[object, object]] = {}
        extra = _infested_wards(snap)
        for ward in WARD_POSTS:
            holder = snap.holders[ward]
            out[f"ward:{ward}"] = (
                (holder, snap.flips.get(ward, 0)), lambda w=ward, h=holder: self._spawn_ward(w, h)
            )
            out[f"infested:{ward}"] = (
                (extra[ward], holder, snap.flips.get(ward, 0)),
                lambda w=ward, h=holder: self._spawn_infested(w, h, extra[w]),
            )
        for fac in CHAMPIONS:
            seat = snap.champions.get(fac, "")
            out[f"champion:{fac}"] = (
                (seat, snap.champion_serial.get(fac, 0)), lambda f=fac, w=seat: self._spawn_champion(f, w)
            )
        out["lord"] = ((snap.lord, snap.reign), lambda: self._spawn_lord(snap.lord))
        out["basilica"] = (snap.reign, lambda: self._spawn_basilica(snap.lord))
        out["patrols"] = (
            tuple(sorted((w, h, snap.flips.get(w, 0)) for w, h in snap.holders.items())),
            lambda: self._spawn_patrols(snap),
        )
        out["omen"] = ((snap.omen, snap.omen_serial if snap.omen else 0), lambda: self._spawn_omen(snap))
        out["tide"] = ((snap.tide, snap.tide_serial), lambda: self._spawn_tide(snap))
        out["gideon"] = ((snap.gideon, snap.gideon_serial if snap.gideon else 0), lambda: self._spawn_gideon(snap))
        return out

    def _apply(self, snap: WardSnapshot) -> bool:
        first = not self._group_sigs
        old_tide = self.snapshot.tide
        self.snapshot = snap
        if first or snap.tide != old_tide or not self.dressing:
            self.walk_rects = LOW_TIDE_RECTS + WALK_RECTS if snap.tide == "low" else WALK_RECTS
        self._sync_ore(snap, first)
        self.dressing = self._layout_dressing(snap)
        self.obstacles = OBSTACLES + tuple(
            (p.x - p.half, p.x + p.half, p.z - p.half, p.z + p.half, p.y) for p in self.dressing if p.half > 0.0
        ) + tuple(
            (d.x - 0.65, d.x + 0.65, d.z - 0.65, d.z + 0.65, d.y) for d in self.ore_deposits if d.id not in _BASE_ORE_IDS
        )
        self._build_obstacle_grid()
        changed = first
        for group, (sig, build) in self._group_specs(snap).items():
            if self._group_sigs.get(group, _UNBUILT) == sig:
                continue
            self._group_sigs[group] = sig
            changed = True
            self.monsters[:] = [m for m in self.monsters if getattr(m, "ward_group", "") != group]
            for m in build():
                m.ward_group = group
                self.monsters.append(m)
                self.cleared_stretches.discard(self.stretch_of(m))
        return changed

    def _gy(self, x: float, z: float) -> float:
        return self.sample_ground(x, z)[0]

    def _post(self, make, mid: str, x: float, z: float, facing: float, level: int, faction: str):
        import zlib

        m = make(mid, x, z, self._gy(x, z), facing, 4000 + zlib.crc32(mid.encode("utf-8")) % 5000)
        m.set_level(level)
        m.ward_faction = faction
        return m

    def _spawn_ward(self, ward: str, holder: str) -> list:
        kit, tag, out = KITS[holder], holder[:4], []
        for i, (x, z, facing, level) in enumerate(WARD_POSTS[ward]):
            out.append(self._post(kit[i % len(kit)], f"cc_{ward}_{tag}_{i}", x, z, facing, level, holder))
        for key, w, x, z, facing, level in ALCOVE_POSTS:
            if w == ward:
                out.append(self._post(AMBUSHERS[holder], f"cc_alcove_{key}_{tag}", x, z, facing, level, holder))
        for cid, x, z, locked, seed, w in CHEST_SPECS:
            if w == ward:
                out.append(self._chest(cid, x, z, locked or holder == CULTISTS, seed))
        return out

    def _spawn_infested(self, ward: str, holder: str, count: int) -> list:
        """`count` extra bodies for the ward's holder, on clear ground near the ordinary posts."""
        import zlib

        posts, kit, out = WARD_POSTS[ward], KITS[holder], []
        taken = [(p[0], p[1]) for p in posts] + [(a[2], a[3]) for a in ALCOVE_POSTS]
        taken += [(c[1], c[2]) for c in CHEST_SPECS] + [(b[2], b[3]) for b in BORDERS]
        taken += [CHAMPION_POSTS[ward][:2], GIDEON_SPOTS[ward], WARD_CENTRES[ward], BELL_POS]
        for i in range(count):
            px, pz, facing, level = posts[(i * 2 + 1) % len(posts)]
            turn = zlib.crc32(f"{ward}|{i}".encode()) % 12
            for step in range(36):
                ang, rad = math.tau * ((turn + step) % 12) / 12.0, 2.0 + 0.8 * (step // 12)
                x, z = px + math.cos(ang) * rad, pz + math.sin(ang) * rad
                if (
                    self.district_at(x, z) == ward
                    and abs(self._gy(x, z) - self._gy(px, pz)) < 0.05
                    and math.dist(self.resolve_collisions(x, z, player_radius=0.6), (x, z)) < 1e-3
                    and all(math.dist((x, z), t) >= 1.4 for t in taken)
                ):
                    out.append(self._post(
                        kit[(i + 1) % len(kit)], f"cc_{ward}_{holder[:4]}_{i}{INFESTATION_SUFFIX}",
                        round(x, 2), round(z, 2), facing, level, holder,
                    ))
                    taken.append((x, z))
                    break
        return out

    @staticmethod
    def stretch_of(m) -> str:
        """The ward (or "basilica") whose clearing `m` stands in the way of; "" for patrols, champions and passers-by."""
        group = getattr(m, "ward_group", "")
        if group in ("basilica", "lord"):
            return "basilica"
        kind, _, ward = group.partition(":")
        return ward if kind in ("ward", "infested") else ""

    def _chest(self, cid: str, x: float, z: float, locked: bool, seed: int) -> LootChest:
        return LootChest(monster_id=cid, x=x, z=z, y=self._gy(x, z), facing_deg=180.0, seed=seed, is_locked=locked)

    def _spawn_champion(self, faction: str, ward: str) -> list:
        if not ward:
            return []
        mid, cls, level = CHAMPIONS[faction]
        x, z, facing = CHAMPION_POSTS[ward]
        boss = cls(mid, x, z, y=self._gy(x, z), facing_deg=facing, seed=4201)
        boss.set_level(level)
        boss.ward_faction, boss.ward_rank = faction, "champion"
        return [boss]

    def _spawn_lord(self, lord: str) -> list:
        if not lord:
            return []
        mid, cls = LORDS[lord]
        boss = cls(mid, 0.0, 107.5, y=self._gy(0.0, 107.5), facing_deg=180.0, seed=4501)
        boss.set_level(22)
        boss.ward_faction, boss.ward_rank = lord, "lord"
        return [boss]

    def _spawn_basilica(self, lord: str) -> list:
        kit, tag = KITS[lord or HALDRIN], (lord or "empty")[:4]
        out = [
            self._post(kit[i % len(kit)], f"cc_guard_{tag}_{i}", x, z, facing, level, lord)
            for i, (x, z, facing, level) in enumerate(BASILICA_POSTS)
        ]
        cid, x, z, locked, seed, _w = next(c for c in CHEST_SPECS if not c[5])
        return out + [self._chest(cid, x, z, locked, seed)]

    def _spawn_patrols(self, snap: WardSnapshot) -> list:
        """Two rivals just inside a neighbour's ward, on up to `MAX_PATROLS` contested borders."""
        import zlib

        hot = [b for b in BORDERS if snap.holders[b[0]] != snap.holders[b[1]]]
        salt = sum(snap.flips.values())
        hot.sort(key=lambda b: zlib.crc32(f"{b[0]}|{b[1]}|{salt}".encode("utf-8")))
        out = []
        for inside, home, x, z in hot[:MAX_PATROLS]:
            fac = snap.holders[home]
            for i, dx in enumerate((-0.9, 0.9)):
                kit = KITS[fac]
                out.append(self._post(kit[i % len(kit)], f"cc_patrol_{inside}_{fac[:4]}_{i}", x + dx, z, 0.0, 16, fac))
        return out

    def _spawn_omen(self, snap: WardSnapshot) -> list:
        """Crows over the ward about to be attacked, and the challenger's scouts already inside it."""
        if snap.omen is None:
            return []
        ward, by = snap.omen
        cx, cz = WARD_CENTRES[ward]
        out = []
        for i in range(6):
            a = i * math.tau / 6.0
            x, z = self.resolve_collisions(cx + math.cos(a) * 2.6, cz + math.sin(a) * 2.6, player_radius=0.3)
            out.append(ThreeEyedCrow(f"cc_omen_crow_{i}", x, z, y=self._gy(x, z), facing_deg=i * 60.0, seed=4700 + i))
        kit = KITS[by]
        for i, (dx, dz) in enumerate(((-1.6, 0.0), (1.6, 0.0))):
            x, z = self.resolve_collisions(cx + dx, cz + dz, player_radius=0.5)
            out.append(self._post(kit[i % len(kit)], f"cc_omen_{ward}_{by[:4]}_{i}", x, z, 0.0, 17, by))
        return out

    def _spawn_tide(self, snap: WardSnapshot) -> list:
        """Low: hounds denning in the sewer round a forgotten strongbox. High: fiends loose wherever the cult rules."""
        if snap.tide == "low":
            cid, x, z, locked, seed, _w = SEWER_CHEST
            return [self._chest(cid, x, z, locked, seed)] + [
                self._post(_hound, f"cc_sewer_hound_{i}", hx, hz, f, 17, "")
                for i, (hx, hz, f) in enumerate(((49.5, 33.0, 0.0), (55.5, 34.5, -30.0), (52.0, 46.5, 0.0)))
            ]
        if snap.tide != "high":
            return []
        out = []
        for ward in WARD_POSTS:
            if snap.holders[ward] != CULTISTS:
                continue
            cx, cz = WARD_CENTRES[ward]
            x, z = self.resolve_collisions(cx + 1.2, cz + 1.2, player_radius=0.5)
            out.append(self._post(
                lambda mid, x, z, y, f, s: BrimstoneImp(mid, x, z, y=y, facing_deg=f, seed=s),
                f"cc_tide_imp_{ward}", x, z, 0.0, 17, CULTISTS,
            ))
        return out

    def _spawn_gideon(self, snap: WardSnapshot) -> list:
        """wyrd_gideon's camp, or wyrd_gideon backed into a corner by the ward's holders."""
        self.gideon_npc = None
        if snap.gideon is None:
            return []
        from assets.npcs.townsfolk import make_city_gideon

        ward, kind = snap.gideon
        x, z = GIDEON_SPOTS[ward]
        self.gideon_npc = make_city_gideon(x, self._gy(x, z), z, trouble=(kind == "trouble"))
        if kind != "trouble":
            return []
        holder = snap.holders[ward]
        kit = KITS[holder]
        out = []
        for i, a in enumerate((0.4, 2.2)):
            gx, gz = self.resolve_collisions(x + math.cos(a) * 2.4, z - abs(math.sin(a)) * 2.4, player_radius=0.5)
            out.append(self._post(kit[i % len(kit)], f"cc_gideon_foe_{holder[:4]}_{i}", gx, gz, 0.0, 16, holder))
        return out

    def gideon_threatened(self) -> bool:
        """True while anyone who cornered Gideon is still standing."""
        return any(m.alive and getattr(m, "ward_group", "") == "gideon" for m in self.monsters)

    def is_near_gideon(self, px: float, pz: float, radius: float = 2.8) -> bool:
        npc = self.gideon_npc
        return npc is not None and math.hypot(px - npc.x, pz - npc.z) <= radius

    def _sync_ore(self, snap: WardSnapshot, first: bool) -> None:
        """The two old veins always, plus whatever the tide lays bare. A vein that stays keeps its regrowth timer."""
        wanted = ORE_SPECS + TIDE_ORE_SPECS.get(snap.tide, ())
        keep = {} if first else {d.id: d for d in self.ore_deposits}
        self.ore_deposits[:] = [
            keep.get(oid) or OreDeposit(
                id=oid, deposit_type="wyrdstone", biome="cinderstead", x=x, y=self._gy(x, z), z=z, scale=sc, rot_deg=yaw,
            )
            for oid, x, z, sc, yaw in wanted
        ]

    def _layout_dressing(self, snap: WardSnapshot) -> tuple[DressProp, ...]:
        out = []
        decal = 0  # runs on across districts, so markings close together never match
        for ward, spots in DRESS_SPOTS.items():
            fac = snap.holders.get(ward, snap.lord if ward == "cathedral_plaza" else "")
            kit = DRESS_KITS.get(fac)
            if kit is None:
                continue
            for i, (x, z, yaw) in enumerate(spots):
                kind, half = kit[i % len(kit)]
                out.append(DressProp(kind, fac, x, self._gy(x, z), z, yaw, half))
            for x, z, yaw in DECAL_SPOTS[ward]:
                kinds = DECALS.get(fac)
                if not kinds:
                    break
                out.append(DressProp(kinds[decal % len(kinds)], fac, x, self._gy(x, z), z, yaw, 0.0))
                decal += 1
        out.extend(DressProp("cellar_grate", "", x, self._gy(x, z), z, 0.0, 0.0) for x, z in GRATE_SPOTS)
        return tuple(out)

    def chest_bonus_at(self, x: float, z: float) -> int:
        """Extra item rolls for a chest here: how much its ward's holders like to hoard (the sewer is always rich)."""
        did = self.district_at(x, z)
        if did == SEWER:
            return 2
        return CHEST_BONUS.get(self.snapshot.holders.get("tanners_row" if did == "south_gate" else did, ""), 0)

    def route(self, x: float, z: float, tx: float, tz: float) -> list[tuple[float, float]]:
        """Waypoints from `(x, z)` to `(tx, tz)` along `ROUTE_LINKS`, ending at the goal itself."""
        import heapq

        def near(px: float, pz: float) -> int:
            return min(range(len(ROUTE_NODES)), key=lambda i: (ROUTE_NODES[i][0] - px) ** 2 + (ROUTE_NODES[i][1] - pz) ** 2)

        start, goal = near(x, z), near(tx, tz)
        links: dict[int, list[int]] = {}
        for a, b in ROUTE_LINKS:
            links.setdefault(a, []).append(b)
            links.setdefault(b, []).append(a)
        best, prev, heap = {start: 0.0}, {}, [(0.0, start)]
        while heap:
            d, n = heapq.heappop(heap)
            if n == goal:
                break
            for o in links[n]:
                nd = d + math.dist(ROUTE_NODES[n], ROUTE_NODES[o])
                if nd < best.get(o, float("inf")):
                    best[o], prev[o] = nd, n
                    heapq.heappush(heap, (nd, o))
        path = [goal]
        while path[-1] != start:
            path.append(prev[path[-1]])
        pts = [ROUTE_NODES[n] for n in reversed(path)]
        # Already past the first point on the way to the second: do not walk back to it.
        if len(pts) > 1 and math.dist((x, z), pts[1]) < math.dist(pts[0], pts[1]):
            pts = pts[1:]
        return pts + [(tx, tz)]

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
        """Return True if `(tx, tz, ty)` cannot be walked to from `(fx, fz, fy)` (a 2nd-story Leap loft).

        Height alone does not count: ramps and stairs join the streets, the canal and the sewer.
        """
        if abs(ty - fy) <= 0.72:
            return False
        rects = (self.walk_rect_at(tx, tz), self.walk_rect_at(fx, fz))
        return any(r is not None and r.is_leap_loft for r in rects)

    def district_at(self, x: float, z: float) -> str:
        r = self.walk_rect_at(x, z)
        return r.district if r is not None else "south_gate"

    def district_label(self, x: float, z: float) -> str:
        did = self.district_at(x, z)
        if did == SEWER:
            return "The Drained Canal" if z > 45.0 else "The Old Sewer"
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
        if did in DISTRICT_BY_ID and did not in self.discovered_districts:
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

    def is_near_bell(self, px: float, pz: float) -> bool:
        """True beside the cracked city bell on the Bell-Tower Commons."""
        return math.hypot(px - BELL_POS[0], pz - BELL_POS[1]) <= 4.4

    def is_boss_alive(self, boss_id: str = "cc_boss_haldrin") -> bool:
        for m in self.monsters:
            if m.id == boss_id:
                return bool(m.alive and not m.removed)
        return False

    def active_bosses(self) -> list:
        return [m for m in self.monsters if getattr(m, "monster_rank", "") == "boss" and m.alive and not m.removed]

    def active_chests(self) -> list:
        return [m for m in self.monsters if m.species_id == "loot_chest" and m.alive and not m.removed]
