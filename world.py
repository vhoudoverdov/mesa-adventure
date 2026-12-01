"""Continuous multi-biome procedural world for mesa-adventure.

Three seamlessly blended regions in one open world (plus fast-travel presets):
  1. Red-Rock Mesa Canyon (Center / South, default spawn): layered terracotta cliffs,
     turquoise canyon gorge, wooden bridge, giant sandstone arch, mesa buttes, cacti,
     and a desert campfire outpost.
  2. Emerald Pine Valley (North): rolling terraced green hills, river bend, wooden
     footbridge, cozy log cabin with lit windows, pine groves, and cliffside watchtower.
  3. Alpine Snow Peaks (East / Northeast): snowy pine ridges, frozen glacial lake with
     wooden dock, and a glowing cyan mountain shrine.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


WORLD_BOUND = 46.0
WATER_LEVEL_MESA = -0.88
WATER_LEVEL_VALLEY = -0.38
WATER_LEVEL_ALPINE = -0.35


@dataclass(frozen=True)
class BridgeDeck:
    cx: float
    cz: float
    half_x: float
    half_z: float
    base_y: float
    curve_amp: float  # positive = arch, negative = suspension sag
    axis: str = "x"   # span direction: "x" or "z"

    def height_at(self, x: float, z: float) -> float | None:
        if abs(x - self.cx) <= self.half_x and abs(z - self.cz) <= self.half_z:
            if self.axis == "x":
                t = (x - self.cx) / max(1e-4, self.half_x)
            else:
                t = (z - self.cz) / max(1e-4, self.half_z)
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
class PointLight:
    x: float
    y: float
    z: float
    color: tuple[float, float, float]
    radius: float
    flicker: float = 0.0
    phase: float = 0.0
    night_factor: float = 1.0  # 1.0 = only bright at dusk/night, 0.0 = always on


@dataclass(frozen=True)
class FastTravelSpot:
    key: str
    biome_id: str
    label: str
    x: float
    z: float
    facing_yaw: float
    cam_yaw: float


FAST_TRAVEL_SPOTS: dict[str, FastTravelSpot] = {
    "mesa": FastTravelSpot(
        key="1",
        biome_id="mesa",
        label="Red-Rock Mesa",
        x=2.2,
        z=1.2,
        facing_yaw=math.pi + 0.32,
        cam_yaw=0.28,
    ),
    "valley": FastTravelSpot(
        key="2",
        biome_id="valley",
        label="Emerald Valley",
        x=2.2,
        z=-22.5,
        facing_yaw=math.pi + 0.25,
        cam_yaw=0.24,
    ),
    "alpine": FastTravelSpot(
        key="3",
        biome_id="alpine",
        label="Alpine Snow",
        x=24.5,
        z=-15.5,
        facing_yaw=math.pi - 0.30,
        cam_yaw=-0.30,
    ),
}

BIOME_DISPLAY_NAMES: dict[str, str] = {
    "mesa": "RED-ROCK MESA",
    "valley": "EMERALD VALLEY",
    "alpine": "ALPINE PEAKS",
}


class MeshBuilder:
    """Utility to construct flat-shaded low-poly triangle meshes."""

    def __init__(self) -> None:
        self.v: list[list[np.ndarray]] = []
        self.c: list[tuple[float, float, float]] = []
        self.em: list[float] = []

    def add_tri(self, p0, p1, p2, color: tuple[float, float, float], emissive: float = 0.0) -> None:
        self.v.append([
            np.asarray(p0, dtype=np.float32),
            np.asarray(p1, dtype=np.float32),
            np.asarray(p2, dtype=np.float32),
        ])
        self.c.append(color)
        self.em.append(emissive)

    def add_box(
        self,
        cx: float,
        cy: float,
        cz: float,
        sx: float,
        sy: float,
        sz: float,
        color: tuple[float, float, float],
        yaw: float = 0.0,
        emissive: float = 0.0,
    ) -> None:
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        corners = np.array(
            [
                [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
                [-hx, -hy,  hz], [hx, -hy,  hz], [hx, hy,  hz], [-hx, hy,  hz],
            ],
            dtype=np.float32,
        )
        if yaw != 0.0:
            c, s = math.cos(yaw), math.sin(yaw)
            rot = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float32)
            corners = corners @ rot.T
        corners += np.array([cx, cy, cz], dtype=np.float32)
        faces = (
            (0, 2, 1), (0, 3, 2),  # back (-z)
            (4, 5, 6), (4, 6, 7),  # front (+z)
            (0, 1, 5), (0, 5, 4),  # bottom (-y)
            (3, 7, 6), (3, 6, 2),  # top (+y)
            (0, 4, 7), (0, 7, 3),  # left (-x)
            (1, 2, 6), (1, 6, 5),  # right (+x)
        )
        for a, b, ci in faces:
            self.add_tri(corners[a], corners[b], corners[ci], color, emissive=emissive)

    def add_cone(
        self,
        cx: float,
        by: float,
        cz: float,
        radius: float,
        height: float,
        sides: int,
        color: tuple[float, float, float],
        emissive: float = 0.0,
    ) -> None:
        apex = np.array([cx, by + height, cz], dtype=np.float32)
        ring = [
            np.array(
                [
                    cx + radius * math.cos(2.0 * math.pi * i / sides),
                    by,
                    cz + radius * math.sin(2.0 * math.pi * i / sides),
                ],
                dtype=np.float32,
            )
            for i in range(sides)
        ]
        for i in range(sides):
            self.add_tri(ring[i], apex, ring[(i + 1) % sides], color, emissive=emissive)

    def build(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if not self.v:
            return (
                np.zeros((0, 3, 3), dtype=np.float32),
                np.zeros((0, 3), dtype=np.float32),
                np.zeros((0,), dtype=np.float32),
            )
        return (
            np.array(self.v, dtype=np.float32),
            np.array(self.c, dtype=np.float32),
            np.array(self.em, dtype=np.float32),
        )


def biome_weights(x: np.ndarray | float, z: np.ndarray | float):
    """Smooth continuous biome weights (w_mesa, w_valley, w_alpine) summing to 1."""
    # Anchor centers in world (x, z):
    #   Mesa Canyon:    (0, -2)
    #   Emerald Valley: (-2, -28)
    #   Alpine Snow:    (28, -22)
    d_mesa = ((x - 0.0) / 18.5) ** 2 + ((z + 2.0) / 17.5) ** 2
    d_valley = ((x + 2.0) / 19.0) ** 2 + ((z + 28.0) / 17.0) ** 2
    d_alpine = ((x - 28.0) / 18.0) ** 2 + ((z + 22.0) / 17.5) ** 2

    # Sharp-but-smooth Gaussian softmax so transitions feel natural (~6 units wide)
    e_m = np.exp(-2.1 * d_mesa)
    e_v = np.exp(-2.1 * d_valley)
    e_a = np.exp(-2.1 * d_alpine)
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
    river_cx = -1.2 + 2.3 * np.sin(z * 0.19)
    dist = np.abs(x - river_cx)
    gorge = -1.65 * np.exp(-((dist / 2.2) ** 2.6))
    shelf = 0.92 * np.tanh((dist - 3.2) * 0.72) + 0.34 * np.sin(x * 0.24) * np.cos(z * 0.19)
    raw = gorge + shelf
    return np.round(raw / 0.42) * 0.42


def _valley_height(x, z):
    river_cx = -1.0 + 2.4 * np.sin((z + 26.0) * 0.20)
    dist = np.abs(x - river_cx)
    river = -1.05 * np.exp(-((dist / 1.85) ** 2.2))
    hills = (
        0.90 * np.sin(x * 0.22 + 0.3) * np.cos(z * 0.19)
        + 0.42 * np.sin(x * 0.48 + 1.1) * np.sin(z * 0.40 - 0.5)
    )
    north_ridge = np.maximum(0.0, (-z - 36.0) * 0.32) * (0.65 + 0.55 * np.sin(x * 0.26) ** 2)
    return hills + river + north_ridge + 0.28


def _alpine_height(x, z):
    # Frozen glacial basin centered near (26.5, -20.5)
    lake_d2 = ((x - 26.5) / 4.2) ** 2 + ((z + 20.5) / 3.8) ** 2
    lake = -1.75 * np.exp(-lake_d2)
    peaks = (
        0.75 * np.sin(x * 0.24 - 0.4) * np.cos(z * 0.22 + 0.5)
        + np.maximum(0.0, (x - 31.0) * 0.26)
        + np.maximum(0.0, (-z - 25.0) * 0.24)
    )
    raw = peaks + lake + 0.52
    return np.round(raw / 0.38) * 0.38


def sample_terrain_height(x: np.ndarray | float, z: np.ndarray | float):
    """Vectorized continuous terrain elevation across all three connected biomes."""
    wm, wv, wa = biome_weights(x, z)
    hm = _mesa_height(x, z)
    hv = _valley_height(x, z)
    ha = _alpine_height(x, z)
    return wm * hm + wv * hv + wa * ha


def sample_water_level(x: np.ndarray | float, z: np.ndarray | float):
    wm, wv, wa = biome_weights(x, z)
    return wm * WATER_LEVEL_MESA + wv * WATER_LEVEL_VALLEY + wa * WATER_LEVEL_ALPINE


class World:
    """Holds static world props, bridges, colliders, landmarks, point lights, and cached local terrain."""

    def __init__(self) -> None:
        self.bridges: list[BridgeDeck] = []
        self.colliders: list[CircleCollider] = []
        self.landmarks: list[Landmark] = []
        self.point_lights: list[PointLight] = []
        self.campfire_coords: list[tuple[float, float, float]] = []

        # Cached player-centered local terrain mesh
        self._terrain_cache_key: tuple[int, int] | None = None
        self._terrain_v = np.zeros((0, 3, 3), dtype=np.float32)
        self._terrain_c = np.zeros((0, 3), dtype=np.float32)
        self._terrain_em = np.zeros((0,), dtype=np.float32)

        # Static world props pre-built into NumPy arrays + bounding centers for quick culling
        self.static_v, self.static_c, self.static_em = self._build_static_props()
        self.static_centers = self.static_v.mean(axis=1) if len(self.static_v) else np.zeros((0, 3), dtype=np.float32)

        # Ambient clouds drifting lazily overhead
        self.clouds = [
            (-16.0, 12.5, -14.0, 4.8, 0.75, 2.6),
            (10.0, 14.0, -24.0, 6.2, 0.85, 3.0),
            (28.0, 13.0, -10.0, 5.2, 0.75, 2.8),
            (-8.0, 13.5, -38.0, 5.8, 0.80, 2.6),
            (16.0, 12.0, 6.0, 4.4, 0.70, 2.4),
        ]

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        """Return (walkable_y, is_in_water) including bridges."""
        ty = float(sample_terrain_height(x, z))
        wy = float(sample_water_level(x, z))
        for br in self.bridges:
            by = br.height_at(x, z)
            if by is not None and by >= ty - 0.15:
                return by, False
        if ty < wy - 0.04:
            # Allow shallow wading in river/lake
            return max(ty, wy - 0.34), True
        return ty, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.34) -> tuple[float, float]:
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

    def _add_cactus(self, mb: MeshBuilder, cx: float, cz: float, sc: float = 1.0, yaw: float = 0.0) -> None:
        by = float(sample_terrain_height(cx, cz))
        if by < float(sample_water_level(cx, cz)) + 0.12:
            return
        c, s = math.cos(yaw), math.sin(yaw)

        def loc(lx: float, ly: float, lz: float):
            return (cx + lx * c + lz * s, by + ly, cz - lx * s + lz * c)

        mb.add_box(cx, by + 0.03, cz, 0.72 * sc, 0.04, 0.72 * sc, (108, 54, 38), yaw=yaw)
        mb.add_box(*loc(0.0, 0.85 * sc, 0.0), 0.30 * sc, 1.70 * sc, 0.30 * sc, (56, 146, 78), yaw=yaw)
        mb.add_box(*loc(0.32 * sc, 0.92 * sc, 0.0), 0.38 * sc, 0.22 * sc, 0.24 * sc, (48, 134, 70), yaw=yaw)
        mb.add_box(*loc(0.45 * sc, 1.20 * sc, 0.0), 0.24 * sc, 0.58 * sc, 0.24 * sc, (58, 150, 82), yaw=yaw)
        mb.add_box(*loc(-0.30 * sc, 0.72 * sc, 0.0), 0.36 * sc, 0.22 * sc, 0.24 * sc, (48, 134, 70), yaw=yaw)
        mb.add_box(*loc(-0.42 * sc, 0.98 * sc, 0.0), 0.24 * sc, 0.52 * sc, 0.24 * sc, (58, 150, 82), yaw=yaw)
        self.colliders.append(CircleCollider(cx, cz, 0.28 * sc))

    def _add_pine(self, mb: MeshBuilder, tx: float, tz: float, sc: float = 1.0, snow: bool = False) -> None:
        ty = float(sample_terrain_height(tx, tz))
        if ty < float(sample_water_level(tx, tz)) + 0.14:
            return
        shadow_c = (120, 140, 168) if snow else (22, 46, 34)
        mb.add_box(tx, ty + 0.03, tz, 1.15 * sc, 0.04, 1.15 * sc, shadow_c)
        mb.add_box(tx, ty + 0.36 * sc, tz, 0.25 * sc, 0.72 * sc, 0.25 * sc, (112, 74, 48))
        c1 = (32, 96, 78) if snow else (26, 108, 68)
        c2 = (228, 240, 252) if snow else (42, 142, 88)
        mb.add_cone(tx, ty + 0.58 * sc, tz, 0.88 * sc, 1.32 * sc, 6, c1)
        mb.add_cone(tx, ty + 1.28 * sc, tz, 0.64 * sc, 1.10 * sc, 6, c2)
        self.colliders.append(CircleCollider(tx, tz, 0.32 * sc))

    def _add_campfire_site(self, mb: MeshBuilder, fx: float, fz: float, phase: float = 0.0) -> None:
        fy = float(sample_terrain_height(fx, fz))
        # Stone ring + crossed logs + sitting log
        for a in range(6):
            ang = a * math.pi / 3.0
            mb.add_box(
                fx + 0.50 * math.cos(ang),
                fy + 0.11,
                fz + 0.50 * math.sin(ang),
                0.24,
                0.20,
                0.24,
                (118, 122, 134),
                yaw=ang,
            )
        mb.add_box(fx, fy + 0.12, fz, 0.72, 0.14, 0.16, (108, 66, 42), yaw=0.5)
        mb.add_box(fx, fy + 0.12, fz, 0.72, 0.14, 0.16, (96, 58, 36), yaw=-0.8)
        mb.add_box(fx - 1.35, fy + 0.18, fz + 0.75, 1.25, 0.30, 0.34, (118, 76, 48), yaw=0.55)
        self.colliders.append(CircleCollider(fx, fz, 0.55))
        self.campfire_coords.append((fx, fy, fz))
        self.point_lights.append(
            PointLight(fx, fy + 0.85, fz, (1.45, 0.76, 0.24), radius=7.5, flicker=0.18, phase=phase, night_factor=0.65)
        )

    def _add_cabin(self, mb: MeshBuilder, cx: float, cz: float, yaw: float = 0.0) -> None:
        cy = float(sample_terrain_height(cx, cz))
        mb.add_box(cx, cy + 0.05, cz, 2.55, 0.10, 2.25, (74, 80, 92), yaw=yaw)
        mb.add_box(cx, cy + 0.74, cz, 2.15, 1.32, 1.80, (144, 94, 58), yaw=yaw)
        mb.add_box(cx, cy + 1.50, cz, 2.50, 0.24, 2.15, (98, 66, 48), yaw=yaw)
        mb.add_box(cx, cy + 1.74, cz, 2.10, 0.24, 1.60, (112, 76, 56), yaw=yaw)
        mb.add_box(cx, cy + 1.96, cz, 1.68, 0.22, 0.96, (124, 86, 62), yaw=yaw)
        c, s = math.cos(yaw), math.sin(yaw)

        def loc(lx: float, ly: float, lz: float):
            return (cx + lx * c + lz * s, cy + ly, cz - lx * s + lz * c)

        mb.add_box(*loc(0.65, 1.98, -0.35), 0.36, 0.86, 0.36, (108, 114, 126), yaw=yaw)
        mb.add_box(*loc(-0.38, 0.52, 0.92), 0.46, 0.84, 0.08, (86, 52, 34), yaw=yaw)
        # Warm glowing windows (emissive so they pop warmly at sunset/night)
        mb.add_box(*loc(0.44, 0.80, 0.92), 0.44, 0.42, 0.08, (255, 206, 86), yaw=yaw, emissive=0.85)
        mb.add_box(*loc(1.09, 0.80, 0.0), 0.08, 0.44, 0.48, (255, 206, 86), yaw=yaw, emissive=0.85)
        self.colliders.append(CircleCollider(cx, cz, 1.35))
        wx, wy, wz = loc(0.65, 0.95, 1.25)
        self.point_lights.append(PointLight(wx, wy, wz, (0.95, 0.62, 0.22), radius=5.2, night_factor=0.9))

    def _build_static_props(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        mb = MeshBuilder()

        # =====================================================================
        # 1. RED-ROCK MESA CANYON (Flagship Spawn Region)
        # =====================================================================
        # Grounded flat-topped mesa buttes framing the sunset horizon
        buttes = [
            (-10.2, -16.2, 5.2, 4.4, 4.0, (166, 74, 58)),
            (10.8, -14.8, 5.6, 4.1, 4.2, (176, 82, 58)),
            (-13.5, 6.5, 5.0, 3.8, 4.2, (168, 78, 56)),
        ]
        for bx, bz, sx, sy, sz, col in buttes:
            by = float(sample_terrain_height(bx, bz)) - 0.8
            mb.add_box(bx, by + sy * 0.5, bz, sx, sy, sz, col, yaw=0.2)
            mb.add_box(bx, by + sy + 0.35, bz, sx * 0.72, 0.75, sz * 0.72, (206, 102, 68), yaw=0.2)
            self.colliders.append(CircleCollider(bx, bz, max(sx, sz) * 0.46))

        # Giant blocky sandstone arch framing the setting sun over the canyon rim!
        ax, az = 0.8, -10.2
        ay = float(sample_terrain_height(ax, az)) - 0.45
        mb.add_box(ax - 2.1, ay + 1.75, az, 1.05, 3.8, 1.15, (192, 92, 60), yaw=-0.10)
        mb.add_box(ax + 2.1, ay + 1.75, az, 1.05, 3.8, 1.15, (192, 92, 60), yaw=-0.10)
        mb.add_box(ax, ay + 3.72, az, 5.6, 0.90, 1.22, (224, 118, 74), yaw=-0.10)
        self.colliders.append(CircleCollider(ax - 2.1, az, 0.65))
        self.colliders.append(CircleCollider(ax + 2.1, az, 0.65))
        self.landmarks.append(Landmark("arch", "Sandstone Arch", "mesa", ax, az, 3.6))

        # Wooden canyon footbridge spanning the turquoise river gorge at z = -3.6
        bz = -3.6
        bx = -1.2 + 2.3 * math.sin(bz * 0.19)
        bridge_y = WATER_LEVEL_MESA + 0.54
        for k in range(-4, 5):
            px = bx + k * 0.45
            sag = -0.16 * (1.0 - (k / 4.2) ** 2)
            mb.add_box(px, bridge_y + sag, bz, 0.39, 0.10, 1.22, (158, 104, 62))
        for side in (-0.56, 0.56):
            for end in (-1.75, 1.75):
                mb.add_box(bx + end, bridge_y + 0.32, bz + side, 0.12, 0.66, 0.12, (124, 78, 48))
        self.bridges.append(BridgeDeck(bx, bz, half_x=2.25, half_z=0.72, base_y=bridge_y + 0.06, curve_amp=-0.16))
        self.landmarks.append(Landmark("canyon_bridge", "Canyon Crossing", "mesa", bx, bz, 2.8))

        # Mesa Campfire Outpost on the eastern overlook
        self._add_campfire_site(mb, 6.4, -2.0, phase=0.0)
        # Small desert shade awning / supply crate beside mesa camp
        cy_camp = float(sample_terrain_height(8.1, -2.8))
        mb.add_box(8.1, cy_camp + 0.32, -2.8, 0.72, 0.64, 0.72, (152, 98, 56), yaw=0.35)
        self.colliders.append(CircleCollider(8.1, -2.8, 0.48))
        self.landmarks.append(Landmark("mesa_camp", "Mesa Outpost Camp", "mesa", 6.4, -2.0, 3.2))

        # Blocky saguaro cacti & desert boulders
        for cx, cz, sc, yaw in [
            (5.4, -1.0, 1.15, 0.3), (4.8, -5.8, 1.05, -0.4), (-5.8, -2.6, 1.10, 0.6),
            (-6.4, -7.2, 1.20, -0.2), (7.2, -6.5, 0.95, 0.8), (4.1, 2.4, 0.95, -0.5),
            (-4.6, 0.8, 1.0, 0.2), (-7.8, 3.2, 1.1, 0.4), (8.8, 3.8, 1.05, -0.3),
            (2.8, 6.2, 0.95, 0.7), (-3.8, -11.5, 1.05, -0.6), (5.5, -11.0, 1.0, 0.1),
        ]:
            self._add_cactus(mb, cx, cz, sc=sc, yaw=yaw)

        for rx, rz in [(4.2, -3.4), (-4.2, -5.2), (1.4, -1.2), (-6.0, 5.2), (9.0, -5.0)]:
            ry = float(sample_terrain_height(rx, rz))
            if ry > WATER_LEVEL_MESA + 0.2:
                mb.add_box(rx, ry + 0.26, rz, 0.95, 0.55, 0.82, (176, 94, 64), yaw=0.4)
                self.colliders.append(CircleCollider(rx, rz, 0.52))

        # =====================================================================
        # 2. EMERALD PINE VALLEY (North Region: around z = -22..-38)
        # =====================================================================
        vbz = -26.5
        vbx = -1.0 + 2.4 * math.sin((vbz + 26.0) * 0.20)
        vby = WATER_LEVEL_VALLEY + 0.36
        for k in range(-3, 4):
            arch = 0.24 * (1.0 - (k / 3.4) ** 2)
            mb.add_box(vbx + k * 0.46, vby + arch, vbz, 0.40, 0.10, 1.18, (164, 112, 68))
        for side in (-0.54, 0.54):
            for end in (-1.35, 1.35):
                mb.add_box(vbx + end, vby + 0.30, vbz + side, 0.12, 0.62, 0.12, (132, 86, 52))
        self.bridges.append(BridgeDeck(vbx, vbz, half_x=1.85, half_z=0.72, base_y=vby + 0.06, curve_amp=0.24))

        # Cozy log cabin + glade campfire
        self._add_cabin(mb, -5.4, -27.5, yaw=0.35)
        self._add_campfire_site(mb, -3.0, -25.4, phase=2.1)
        self.landmarks.append(Landmark("valley_cabin", "Pinewood Cabin", "valley", -4.2, -26.5, 4.0))

        # Stone Watchtower ruin on northern valley ridge with glowing beacon brazier
        tx, tz = 5.4, -33.2
        ty = float(sample_terrain_height(tx, tz))
        mb.add_box(tx, ty + 1.25, tz, 1.65, 2.6, 1.65, (148, 156, 172), yaw=0.25)
        mb.add_box(tx, ty + 2.65, tz, 1.92, 0.34, 1.92, (168, 176, 192), yaw=0.25)
        mb.add_box(tx, ty + 3.04, tz, 0.50, 0.48, 0.50, (255, 196, 68), yaw=0.25, emissive=1.0)
        self.colliders.append(CircleCollider(tx, tz, 1.05))
        self.point_lights.append(PointLight(tx, ty + 3.2, tz, (1.25, 0.80, 0.25), radius=7.0, flicker=0.12, phase=4.0, night_factor=0.5))
        self.landmarks.append(Landmark("watchtower", "Pine Watchtower", "valley", tx, tz, 3.8))

        for px, pz, sc in [
            (-7.8, -24.0, 1.15), (-8.5, -30.5, 1.25), (-3.8, -32.2, 1.10),
            (4.8, -23.5, 1.05), (7.2, -27.8, 1.20), (3.4, -29.2, 1.0),
            (-6.5, -20.5, 1.05), (8.8, -32.0, 1.15), (-1.2, -35.0, 1.25),
            (1.6, -19.0, 0.95), (-4.2, -18.5, 1.0), (9.5, -23.0, 1.10),
        ]:
            self._add_pine(mb, px, pz, sc=sc, snow=False)

        # =====================================================================
        # 3. ALPINE SNOW PEAKS (East / Northeast: around x = 20..36, z = -12..-30)
        # =====================================================================
        # Wooden dock jutting onto the frozen glacial lake at (24.5, -20.5)
        dock_y = WATER_LEVEL_ALPINE + 0.16
        for k in range(5):
            mb.add_box(22.6 + k * 0.48, dock_y, -20.5, 0.42, 0.10, 1.12, (132, 88, 56))
        for end in (22.7, 24.4):
            for side in (-0.48, 0.48):
                mb.add_box(end, dock_y + 0.18, -20.5 + side, 0.12, 0.48, 0.12, (108, 70, 44))
        self.bridges.append(BridgeDeck(23.6, -20.5, half_x=1.25, half_z=0.62, base_y=dock_y + 0.06, curve_amp=0.0))
        self.landmarks.append(Landmark("frozen_dock", "Frozen Lake Dock", "alpine", 23.8, -20.5, 3.2))

        # Glowing cyan mountain shrine monolith on upper snow terrace
        sx, sz = 31.2, -26.5
        sy = float(sample_terrain_height(sx, sz))
        mb.add_box(sx, sy + 0.18, sz, 2.2, 0.36, 2.2, (124, 138, 162))
        mb.add_box(sx, sy + 1.25, sz, 0.96, 2.0, 0.58, (102, 122, 152))
        mb.add_box(sx, sy + 1.35, sz, 0.48, 0.78, 0.64, (88, 244, 255), emissive=1.0)
        self.colliders.append(CircleCollider(sx, sz, 0.85))
        self.point_lights.append(PointLight(sx, sy + 1.5, sz, (0.35, 1.15, 1.35), radius=7.5, flicker=0.06, phase=1.2, night_factor=0.35))
        self.landmarks.append(Landmark("alpine_shrine", "Frostglow Shrine", "alpine", sx, sz, 3.8))

        for px, pz, sc in [
            (20.5, -17.5, 1.15), (21.2, -25.2, 1.20), (27.5, -27.0, 1.25),
            (32.5, -21.5, 1.10), (30.2, -16.5, 1.15), (19.2, -13.5, 1.0),
            (18.5, -22.0, 1.10), (34.5, -25.5, 1.20), (28.5, -13.0, 1.05),
        ]:
            self._add_pine(mb, px, pz, sc=sc, snow=True)

        return mb.build()

    def build_dynamic_props(self, time_s: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Rebuild lightweight animated props (flickering campfire flames, rising embers, drifting clouds)."""
        mb = MeshBuilder()

        for idx, (fx, fy, fz) in enumerate(self.campfire_coords):
            flick = 0.88 + 0.18 * math.sin(time_s * 9.5 + idx * 1.9)
            flick2 = 0.88 + 0.22 * math.cos(time_s * 12.2 + idx * 2.7)
            mb.add_box(fx, fy + 0.38 * flick, fz, 0.40, 0.50 * flick, 0.40, (255, 118, 32), yaw=time_s * 0.9, emissive=1.0)
            mb.add_box(fx, fy + 0.62 * flick2, fz, 0.24, 0.38 * flick2, 0.24, (255, 224, 78), yaw=-time_s * 1.3, emissive=1.0)
            # Two gently rising ember sparks
            for e_i in range(2):
                cycle = (time_s * 0.75 + e_i * 0.5 + idx * 0.33) % 1.0
                ex = fx + 0.18 * math.sin(time_s * 3.0 + e_i * 3.1)
                ez = fz + 0.18 * math.cos(time_s * 2.6 + e_i * 2.4)
                ey = fy + 0.75 + cycle * 1.15
                mb.add_box(ex, ey, ez, 0.11, 0.11, 0.11, (255, 196, 72), emissive=1.0)

        # Slow drifting blocky clouds high overhead
        for idx, (cx, cy, cz, sx, sy, sz) in enumerate(self.clouds):
            drift_x = ((cx + time_s * 0.35 + 45.0) % 90.0) - 45.0
            mb.add_box(drift_x, cy, cz, sx, sy, sz, (240, 232, 238), emissive=0.22)

        return mb.build()

    def get_local_terrain(self, px: float, pz: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Player-centered world-snapped radial-LOD terrain + water mesh (cached per grid cell)."""
        snap_x = int(round(px / 1.5))
        snap_z = int(round(pz / 1.5))
        key = (snap_x, snap_z)
        if key == self._terrain_cache_key:
            return self._terrain_v, self._terrain_c, self._terrain_em

        cx = snap_x * 1.5
        cz = snap_z * 1.5

        # Build a clean 26x26 world-snapped mesh centered around the player (radius ~22 units)
        # Non-uniform spacing: finer 1.15-unit cells near the player, wider 2.3-unit cells toward horizon!
        offsets = np.array(
            [
                -22.5, -18.5, -15.0, -12.0, -9.6, -7.6, -6.0, -4.6, -3.4, -2.2, -1.1,
                0.0,
                1.1, 2.2, 3.4, 4.6, 6.0, 7.6, 9.6, 12.0, 15.0, 18.5, 22.5,
            ],
            dtype=np.float32,
        )
        xs = cx + offsets
        zs = cz + offsets
        X, Z = np.meshgrid(xs, zs)
        Y = sample_terrain_height(X, Z).astype(np.float32)
        WY = sample_water_level(X, Z).astype(np.float32)
        WM, WV, WA = biome_weights(X, Z)

        ny, nx = X.shape
        # Vectorized quad-to-triangle extraction: 2 triangles per cell
        p00 = np.stack([X[:-1, :-1], Y[:-1, :-1], Z[:-1, :-1]], axis=-1)
        p10 = np.stack([X[:-1, 1:], Y[:-1, 1:], Z[:-1, 1:]], axis=-1)
        p01 = np.stack([X[1:, :-1], Y[1:, :-1], Z[1:, :-1]], axis=-1)
        p11 = np.stack([X[1:, 1:], Y[1:, 1:], Z[1:, 1:]], axis=-1)

        t1 = np.stack([p00, p01, p10], axis=2).reshape(-1, 3, 3)
        t2 = np.stack([p10, p01, p11], axis=2).reshape(-1, 3, 3)
        tris_v = np.concatenate([t1, t2], axis=0)

        # Compute cell-level biome weights, average height, checkerboard parity, and cliff slope
        cell_wm = (0.25 * (WM[:-1, :-1] + WM[:-1, 1:] + WM[1:, :-1] + WM[1:, 1:])).reshape(-1)
        cell_wv = (0.25 * (WV[:-1, :-1] + WV[:-1, 1:] + WV[1:, :-1] + WV[1:, 1:])).reshape(-1)
        cell_wa = (0.25 * (WA[:-1, :-1] + WA[:-1, 1:] + WA[1:, :-1] + WA[1:, 1:])).reshape(-1)
        cell_wy = (0.25 * (WY[:-1, :-1] + WY[:-1, 1:] + WY[1:, :-1] + WY[1:, 1:])).reshape(-1)

        gi, gj = np.meshgrid(np.arange(nx - 1), np.arange(ny - 1))
        parity = (((gi + gj + snap_x + snap_z) & 1) == 0).reshape(-1)

        wm_all = np.concatenate([cell_wm, cell_wm])
        wv_all = np.concatenate([cell_wv, cell_wv])
        wa_all = np.concatenate([cell_wa, cell_wa])
        wy_all = np.concatenate([cell_wy, cell_wy])
        par_all = np.concatenate([parity, parity])

        avg_y = tris_v[:, :, 1].mean(axis=1)
        e1 = tris_v[:, 1] - tris_v[:, 0]
        e2 = tris_v[:, 2] - tris_v[:, 0]
        n = np.cross(e1, e2)
        upness = np.abs(n[:, 1]) / (np.linalg.norm(n, axis=1) + 1e-6)
        steep = upness < 0.72
        shore = avg_y < wy_all + 0.24

        # Biome base colors (blended smoothly!)
        # 1) Mesa Canyon
        c_mesa = np.where(par_all[:, None], np.array([224.0, 134.0, 78.0]), np.array([212.0, 122.0, 70.0]))
        c_mesa = np.where(shore[:, None], np.array([208.0, 160.0, 104.0]), c_mesa)
        c_mesa = np.where(steep[:, None], np.array([168.0, 76.0, 52.0]), c_mesa)
        c_mesa = np.where((avg_y > 2.2)[:, None], np.array([196.0, 86.0, 62.0]), c_mesa)

        # 2) Emerald Valley
        c_val = np.where(par_all[:, None], np.array([68.0, 182.0, 108.0]), np.array([58.0, 166.0, 96.0]))
        c_val = np.where(shore[:, None], np.array([194.0, 178.0, 134.0]), c_val)
        c_val = np.where(steep[:, None], np.array([112.0, 122.0, 138.0]), c_val)
        c_val = np.where((avg_y > 2.6)[:, None], np.array([232.0, 240.0, 250.0]), c_val)

        # 3) Alpine Snow
        c_alp = np.where(par_all[:, None], np.array([232.0, 242.0, 254.0]), np.array([216.0, 230.0, 248.0]))
        c_alp = np.where(steep[:, None], np.array([114.0, 132.0, 160.0]), c_alp)

        tris_c = (c_mesa * wm_all[:, None] + c_val * wv_all[:, None] + c_alp * wa_all[:, None]).astype(np.float32)

        # Only emit water quads where terrain dips below water level!
        cell_min_y = np.minimum(np.minimum(Y[:-1, :-1], Y[:-1, 1:]), np.minimum(Y[1:, :-1], Y[1:, 1:]))
        cell_wy_2d = 0.25 * (WY[:-1, :-1] + WY[:-1, 1:] + WY[1:, :-1] + WY[1:, 1:])
        wet_mask = cell_min_y < cell_wy_2d + 0.05
        if np.any(wet_mask):
            wj, wi = np.where(wet_mask)
            wy_vals = cell_wy_2d[wj, wi]
            wp00 = np.stack([X[wj, wi], wy_vals, Z[wj, wi]], axis=-1)
            wp10 = np.stack([X[wj, wi + 1], wy_vals, Z[wj, wi + 1]], axis=-1)
            wp01 = np.stack([X[wj + 1, wi], wy_vals, Z[wj + 1, wi]], axis=-1)
            wp11 = np.stack([X[wj + 1, wi + 1], wy_vals, Z[wj + 1, wi + 1]], axis=-1)
            wt1 = np.stack([wp00, wp01, wp10], axis=1)
            wt2 = np.stack([wp10, wp01, wp11], axis=1)
            water_v = np.concatenate([wt1, wt2], axis=0).astype(np.float32)

            w_par = (((wi + wj + snap_x + snap_z) & 1) == 0)
            w_par_all = np.concatenate([w_par, w_par])
            w_alp = np.concatenate([WA[wj, wi], WA[wj, wi]])
            # Turquoise canyon/valley river blending into pale glacial ice in alpine biome
            w_base = np.where(w_par_all[:, None], np.array([44.0, 184.0, 214.0]), np.array([36.0, 168.0, 198.0]))
            w_ice = np.where(w_par_all[:, None], np.array([128.0, 214.0, 244.0]), np.array([110.0, 198.0, 232.0]))
            water_c = (w_base * (1.0 - w_alp[:, None]) + w_ice * w_alp[:, None]).astype(np.float32)

            tris_v = np.concatenate([tris_v, water_v], axis=0)
            tris_c = np.concatenate([tris_c, water_c], axis=0)

        tris_em = np.zeros((len(tris_v),), dtype=np.float32)
        self._terrain_cache_key = key
        self._terrain_v = tris_v
        self._terrain_c = tris_c
        self._terrain_em = tris_em
        return tris_v, tris_c, tris_em
