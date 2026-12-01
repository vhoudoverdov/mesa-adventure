"""Engine-agnostic continuous multi-biome world math, colliders, bridges, and landmarks.

Expansive world layout ([-130, 130] x [-130, 130]) with generous scenic borderlands
separating the three distinct biomes:
  - Red-Rock Mesa Canyon (South-Central): centered around (0, 2)
  - Emerald Pine Valley  (Far North):     centered around (-6, 82)
  - Alpine Snow Peaks    (Far East-NE):   centered around (82, 54)

Coordinate system matches Ursina / Panda3D conventions:
  +X = East, +Y = Up, +Z = North
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


WORLD_BOUND = 128.0
WATER_LEVEL_MESA = -0.88
WATER_LEVEL_VALLEY = -0.38
WATER_LEVEL_ALPINE = -0.35

# Biome anchor centers (widely spaced ~80-95 units apart for real overland journeys!)
MESA_CENTER = (0.0, 2.0)
VALLEY_CENTER = (-6.0, 82.0)
ALPINE_CENTER = (82.0, 54.0)


@dataclass(frozen=True)
class BridgeDeck:
    cx: float
    cz: float
    half_x: float
    half_z: float
    base_y: float
    curve_amp: float  # positive = arch, negative = suspension sag
    axis: str = "x"

    def height_at(self, x: float, z: float) -> float | None:
        if abs(x - self.cx) <= self.half_x and abs(z - self.cz) <= self.half_z:
            t = (x - self.cx) / max(1e-4, self.half_x) if self.axis == "x" else (z - self.cz) / max(1e-4, self.half_z)
            return self.base_y + self.curve_amp * max(0.0, 1.0 - t * t)
        return None


@dataclass(frozen=True)
class CircleCollider:
    x: float
    z: float
    radius: float


@dataclass(frozen=True)
class Landmark:
    id: str
    name: str
    biome: str
    x: float
    z: float
    radius: float


@dataclass(frozen=True)
class FastTravelSpot:
    key: str
    biome_id: str
    label: str
    x: float
    z: float
    facing_deg: float  # Ursina Y rotation in degrees (0 = facing +Z North)
    cam_yaw_deg: float


FAST_TRAVEL_SPOTS: dict[str, FastTravelSpot] = {
    "mesa": FastTravelSpot(
        key="1",
        biome_id="mesa",
        label="Red-Rock Mesa",
        x=2.3,
        z=-1.2,
        facing_deg=-16.0,
        cam_yaw_deg=-14.0,
    ),
    "valley": FastTravelSpot(
        key="2",
        biome_id="valley",
        label="Emerald Valley",
        x=-3.8,
        z=76.5,
        facing_deg=-14.0,
        cam_yaw_deg=-12.0,
    ),
    "alpine": FastTravelSpot(
        key="3",
        biome_id="alpine",
        label="Alpine Peaks",
        x=78.2,
        z=47.0,
        facing_deg=18.0,
        cam_yaw_deg=16.0,
    ),
}

BIOME_DISPLAY_NAMES: dict[str, str] = {
    "mesa": "RED-ROCK MESA",
    "valley": "EMERALD VALLEY",
    "alpine": "ALPINE PEAKS",
}


def biome_weights(x: np.ndarray | float, z: np.ndarray | float):
    """Smooth, wide-radius continuous biome weights (w_mesa, w_valley, w_alpine) summing to 1."""
    mx, mz = MESA_CENTER
    vx, vz = VALLEY_CENTER
    ax, az = ALPINE_CENTER

    # Wide ~44-unit radii create gradual ~30-unit scenic transitional borderlands between regions
    d_mesa = ((x - mx) / 44.0) ** 2 + ((z - mz) / 42.0) ** 2
    d_valley = ((x - vx) / 46.0) ** 2 + ((z - vz) / 44.0) ** 2
    d_alpine = ((x - ax) / 45.0) ** 2 + ((z - az) / 44.0) ** 2

    e_m = np.exp(-2.15 * d_mesa)
    e_v = np.exp(-2.15 * d_valley)
    e_a = np.exp(-2.15 * d_alpine)
    tot = e_m + e_v + e_a + 1e-8
    return e_m / tot, e_v / tot, e_a / tot


def dominant_biome(x: float, z: float) -> str:
    wm, wv, wa = biome_weights(x, z)
    if wm >= wv and wm >= wa:
        return "mesa"
    if wv >= wa:
        return "valley"
    return "alpine"


def _mesa_height(x, z):
    # Meandering canyon river flowing north through Mesa toward Emerald Valley
    river_cx = -1.2 - 2.3 * np.sin(z * 0.19) - 0.06 * np.clip(z, 0.0, 80.0)
    dist = np.abs(x - river_cx)
    gorge = -1.65 * np.exp(-((dist / 2.3) ** 2.6))
    shelf = (
        0.95 * np.tanh((dist - 3.4) * 0.65)
        + 0.42 * np.sin(x * 0.16) * np.cos(z * 0.15)
        + 0.28 * np.sin(x * 0.07 + 0.6) * np.sin(z * 0.08)
    )
    raw = gorge + shelf
    return np.round(raw / 0.42) * 0.42


def _valley_height(x, z):
    vx, vz = VALLEY_CENTER
    lx = x - vx
    lz = z - vz
    river_cx = -1.0 - 2.4 * np.sin((lz + 2.0) * 0.20)
    dist = np.abs(lx - river_cx)
    river = -1.05 * np.exp(-((dist / 1.95) ** 2.2))
    hills = (
        0.95 * np.sin(lx * 0.18 + 0.3) * np.cos(lz * 0.16)
        + 0.45 * np.sin(lx * 0.40 + 1.1) * np.sin(-lz * 0.34 - 0.5)
    )
    north_ridge = np.maximum(0.0, (lz - 12.0) * 0.26) * (0.65 + 0.55 * np.sin(lx * 0.22) ** 2)
    return hills + river + north_ridge + 0.30


def _alpine_height(x, z):
    ax, az = ALPINE_CENTER
    lx = x - ax
    lz = z - az
    # Frozen glacial basin centered near (80.5, 52.5) -> local (-1.5, -1.5)
    lake_d2 = ((lx + 1.5) / 4.8) ** 2 + ((lz + 1.5) / 4.2) ** 2
    lake = -1.78 * np.exp(-lake_d2)
    peaks = (
        0.85 * np.sin(lx * 0.19 - 0.4) * np.cos(lz * 0.18 - 0.5)
        + np.maximum(0.0, (lx - 5.0) * 0.24)
        + np.maximum(0.0, (lz - 5.0) * 0.22)
    )
    raw = peaks + lake + 0.68
    return np.round(raw / 0.38) * 0.38


def sample_terrain_height(x: np.ndarray | float, z: np.ndarray | float):
    """Vectorized continuous terrain elevation across all three connected biomes and borderlands."""
    wm, wv, wa = biome_weights(x, z)
    return wm * _mesa_height(x, z) + wv * _valley_height(x, z) + wa * _alpine_height(x, z)


def sample_water_level(x: np.ndarray | float, z: np.ndarray | float):
    wm, wv, wa = biome_weights(x, z)
    return wm * WATER_LEVEL_MESA + wv * WATER_LEVEL_VALLEY + wa * WATER_LEVEL_ALPINE


class WorldData:
    """Engine-independent collision, bridge, and landmark database for the expansive world."""

    def __init__(self) -> None:
        self.bridges: list[BridgeDeck] = []
        self.colliders: list[CircleCollider] = []
        self.landmarks: list[Landmark] = []
        self.campfires: list[tuple[float, float, float]] = []
        self.shrine_lights: list[tuple[float, float, float, tuple[float, float, float]]] = []
        self._register_layout()

    def _register_layout(self) -> None:
        # 1. RED-ROCK MESA CANYON (South-Central: around (0, 2))
        bz = 3.6
        bx = -1.2 - 2.3 * math.sin(bz * 0.19) - 0.06 * bz
        bridge_y = WATER_LEVEL_MESA + 0.54
        self.bridges.append(BridgeDeck(bx, bz, half_x=2.4, half_z=0.78, base_y=bridge_y + 0.06, curve_amp=-0.16))
        self.landmarks.append(Landmark("canyon_bridge", "Canyon Crossing", "mesa", bx, bz, 3.2))

        # Giant Sandstone Arch (z = 12.0)
        self.colliders.append(CircleCollider(0.6 - 2.2, 12.0, 0.72))
        self.colliders.append(CircleCollider(0.6 + 2.2, 12.0, 0.72))
        self.landmarks.append(Landmark("arch", "Sandstone Arch", "mesa", 0.6, 12.0, 4.0))

        # Mesa Outpost Campfire
        fy = float(sample_terrain_height(6.4, 2.0))
        self.campfires.append((6.4, fy, 2.0))
        self.colliders.append(CircleCollider(6.4, 2.0, 0.55))
        self.colliders.append(CircleCollider(8.1, 2.8, 0.48))
        self.landmarks.append(Landmark("mesa_camp", "Mesa Outpost Camp", "mesa", 6.4, 2.0, 3.4))

        # Borderland Waypost 1: Red-Rock Foothills Pass (midway Mesa -> Emerald Valley!)
        c1y = float(sample_terrain_height(-3.0, 42.0))
        self.campfires.append((-3.0, c1y, 42.0))
        self.colliders.append(CircleCollider(-3.0, 42.0, 0.55))
        self.landmarks.append(Landmark("foothills_pass", "Red-Rock Trail Camp", "mesa", -3.0, 42.0, 4.2))

        # Borderland Waypost 2: Timberline Overlook (midway Mesa -> Alpine Peaks!)
        c2y = float(sample_terrain_height(42.0, 28.0))
        self.campfires.append((42.0, c2y, 28.0))
        self.colliders.append(CircleCollider(42.0, 28.0, 0.55))
        self.landmarks.append(Landmark("timberline_pass", "Timberline Overlook", "alpine", 42.0, 28.0, 4.2))

        # 2. EMERALD PINE VALLEY (Far North: around (-6, 82))
        vx, vz = VALLEY_CENTER
        vbz = vz - 1.5  # 80.5
        vbx = vx - 1.0 - 2.4 * math.sin(((vbz - vz) + 2.0) * 0.20)
        vby = WATER_LEVEL_VALLEY + 0.36
        self.bridges.append(BridgeDeck(vbx, vbz, half_x=2.0, half_z=0.78, base_y=vby + 0.06, curve_amp=0.24))

        # Pinewood Cabin + Glade Campfire
        self.colliders.append(CircleCollider(vx - 5.4, vz - 0.5, 1.40))
        vfy = float(sample_terrain_height(vx - 3.0, vz - 2.6))
        self.campfires.append((vx - 3.0, vfy, vz - 2.6))
        self.colliders.append(CircleCollider(vx - 3.0, vz - 2.6, 0.55))
        self.landmarks.append(Landmark("valley_cabin", "Pinewood Cabin", "valley", vx - 4.2, vz - 1.5, 4.5))

        # Pine Watchtower
        wtx, wtz = vx + 7.4, vz + 6.8
        wty = float(sample_terrain_height(wtx, wtz))
        self.colliders.append(CircleCollider(wtx, wtz, 1.05))
        self.shrine_lights.append((wtx, wty + 3.2, wtz, (1.0, 0.72, 0.25)))
        self.landmarks.append(Landmark("watchtower", "Pine Watchtower", "valley", wtx, wtz, 4.0))

        # 3. ALPINE SNOW PEAKS (Far East-NE: around (82, 54))
        ax, az = ALPINE_CENTER
        dock_y = WATER_LEVEL_ALPINE + 0.16
        self.bridges.append(BridgeDeck(ax - 4.4, az - 1.5, half_x=1.45, half_z=0.68, base_y=dock_y + 0.06, curve_amp=0.0))
        self.landmarks.append(Landmark("frozen_dock", "Frozen Lake Dock", "alpine", ax - 4.2, az - 1.5, 3.6))

        # Frostglow Shrine
        shx, shz = ax + 3.2, az + 4.5
        shy = float(sample_terrain_height(shx, shz))
        self.colliders.append(CircleCollider(shx, shz, 0.90))
        self.shrine_lights.append((shx, shy + 1.5, shz, (0.35, 0.95, 1.0)))
        self.landmarks.append(Landmark("alpine_shrine", "Frostglow Shrine", "alpine", shx, shz, 4.0))

    def add_collider(self, x: float, z: float, radius: float) -> None:
        self.colliders.append(CircleCollider(x, z, radius))

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        """Return (walkable_y, is_in_water) including bridges."""
        ty = float(sample_terrain_height(x, z))
        wy = float(sample_water_level(x, z))
        for br in self.bridges:
            by = br.height_at(x, z)
            if by is not None and by >= ty - 0.15:
                return by, False
        if ty < wy - 0.04:
            return max(ty, wy - 0.34), True
        return ty, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
        """Push player smoothly out of solid circular prop colliders & clamp to world bounds."""
        x = max(-WORLD_BOUND, min(WORLD_BOUND, x))
        z = max(-WORLD_BOUND, min(WORLD_BOUND, z))
        for col in self.colliders:
            dx = x - col.x
            dz = z - col.z
            min_d = col.radius + player_radius
            d2 = dx * dx + dz * dz
            if d2 < min_d * min_d:
                d = math.sqrt(d2) if d2 > 1e-8 else 1e-4
                push = min_d - d
                x += (dx / d) * push
                z += (dz / d) * push
        return x, z

    def validate_camp_spot(
        self,
        cx: float,
        cz: float,
        player_positions: list[tuple[float, float]] | None = None,
        camp_radius: float = 1.65,
    ) -> tuple[bool, str, float]:
        """Validate whether a player camp can be pitched at (cx, cz).

        Rejects water, bridge decks, steep cliffs, collisions with world objects/other camps,
        and collisions with simulated players or the local player.
        Returns `(ok, message, ground_y)`.
        """
        if abs(cx) > WORLD_BOUND - 4.0 or abs(cz) > WORLD_BOUND - 4.0:
            return False, "Too close to the world edge to pitch camp.", 0.0

        # Check center + 4 footprint corners for dry land, no bridge decks, and non-cliff slope
        sample_pts = [
            (cx, cz),
            (cx + camp_radius, cz),
            (cx - camp_radius, cz),
            (cx, cz + camp_radius),
            (cx, cz - camp_radius),
        ]
        heights: list[float] = []
        for sx, sz in sample_pts:
            for br in self.bridges:
                if br.height_at(sx, sz) is not None:
                    return False, "Can't pitch camp on a bridge or dock!", 0.0
            ty = float(sample_terrain_height(sx, sz))
            wy = float(sample_water_level(sx, sz))
            if ty < wy + 0.08:
                return False, "Can't pitch camp on water!", 0.0
            heights.append(ty)

        center_y = heights[0]
        if (max(heights) - min(heights)) > 1.25:
            return False, "Ground is too steep here—find a flatter patch for camp!", center_y

        # Check solid world colliders (trees, cacti, boulders, cabins, existing camps, shrines)
        for col in self.colliders:
            dx = cx - col.x
            dz = cz - col.z
            min_d = col.radius + camp_radius
            if dx * dx + dz * dz < min_d * min_d:
                return False, "Too close to an object or another camp!", center_y

        # Check players (both local player & simulated MMO explorers)
        if player_positions:
            for px, pz in player_positions:
                dx = cx - px
                dz = cz - pz
                if dx * dx + dz * dz < (camp_radius + 0.65) ** 2:
                    return False, "Too close to another explorer to pitch camp!", center_y

        return True, "Camp pitched!", center_y
