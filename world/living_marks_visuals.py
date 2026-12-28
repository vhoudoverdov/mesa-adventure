"""What the living-world sims leave on the ground of the realm: rain, puddles, battlefields and festival garlands.

Drives nothing itself. `LivingMarksVisual.sync` reads `core.world_scars`, `core.festivals` and `core.weather_fronts`;
rain and puddles follow the player. Props are pure box specs (`*_boxes()`), so headless tests can check them for
coplanar faces. All of it is unloaded when unused: no lights, one or two batched meshes per mark.
"""
from __future__ import annotations

import math
import random
import zlib
from typing import Any, Callable, Iterable

from world import farshore_data as farshore

# (pos, scale, rgb, rot_xyz, emissive)
Box = tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float], bool]
# A mark is several clusters `(dx, dz, boxes)`; each stands on its own patch of ground.
Cluster = tuple[float, float, tuple[Box, ...]]

_NO_ROT = (0.0, 0.0, 0.0)

GARLAND_SPAN = 5.0
# (x, z, rotation_y) of the garlands: Crownwatch square, the Grand Merchant Faire, and the road past the Pinecrest Inn.
GARLAND_SITES: tuple[tuple[float, float, float], ...] = (
    (125.5, 194.5, 90.0), (131.5, 190.0, 0.0), (131.5, 199.0, 0.0), (121.0, 188.5, 0.0),
    (61.5, 194.5, 0.0), (69.0, 194.5, 0.0), (55.5, 199.0, 90.0), (66.0, 202.0, 90.0),
    (-15.8, 129.5, 0.0), (11.2, 128.0, 0.0),
)

# festival id -> (pennant colours, lantern glow, base colour of the heap at the pole's foot, heap accent)
FESTIVAL_LOOKS: dict[str, tuple[tuple[tuple[int, int, int], ...], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "spring_planting": (((238, 142, 176), (126, 196, 104), (250, 226, 130)), (255, 232, 170), (122, 82, 50), (108, 184, 92)),
    "midsummer_anglers": (((72, 148, 204), (240, 240, 232), (62, 190, 178)), (190, 236, 255), (132, 102, 66), (150, 186, 204)),
    "autumn_harvest": (((222, 118, 44), (188, 60, 44), (236, 188, 74)), (255, 184, 88), (170, 122, 62), (226, 122, 40)),
    "midwinter_hearth": (((176, 40, 48), (240, 240, 244), (44, 110, 70)), (255, 206, 120), (92, 62, 40), (52, 118, 76)),
}

WOOD = (112, 76, 46)
ROPE = (196, 176, 132)
IRON = (120, 126, 138)
CHAR = (44, 40, 40)
CHURNED = (92, 70, 50)


def garland_boxes(festival_id: str) -> tuple[Box, ...]:
    """Two poles, a sagging line of pennants between them, a lantern on each and a seasonal heap below one."""
    pennants, glow, heap, accent = FESTIVAL_LOOKS[festival_id]
    half = GARLAND_SPAN / 2.0
    out: list[Box] = []
    for sx in (-1.0, 1.0):
        x = sx * half
        out.append(((x, 1.55, 0.0), (0.13, 3.3, 0.13), WOOD, _NO_ROT, False))
        out.append(((x, 3.26, 0.0), (0.22, 0.10, 0.22), ROPE, _NO_ROT, False))
        out.append(((x, 2.40, -0.24), (0.07, 0.06, 0.40), WOOD, _NO_ROT, False))
        out.append(((x, 2.21, -0.38), (0.20, 0.28, 0.20), glow, _NO_ROT, True))
        out.append(((x, 2.38, -0.38), (0.25, 0.05, 0.25), IRON, _NO_ROT, False))
    n = 9
    prev: tuple[float, float] | None = None
    for i in range(n + 1):
        u = i / n
        x = -half + GARLAND_SPAN * u
        y = 3.10 - 0.55 * 4.0 * u * (1.0 - u)
        if prev is not None:
            mx, my = (prev[0] + x) / 2.0, (prev[1] + y) / 2.0
            length = math.hypot(x - prev[0], y - prev[1])
            tilt = -math.degrees(math.atan2(y - prev[1], x - prev[0]))
            out.append(((mx, my, 0.0), (length, 0.035, 0.035), ROPE, (0.0, 0.0, tilt), False))
            rgb = pennants[i % len(pennants)]
            out.append(((mx, my - 0.16, 0.0), (0.26, 0.24, 0.022), rgb, _NO_ROT, False))
            out.append(((mx, my - 0.345, 0.0), (0.13, 0.13, 0.022), rgb, _NO_ROT, False))
        prev = (x, y)
    hx = -half + 0.42
    out.append(((hx, 0.17, 0.10), (0.52, 0.40, 0.44), heap, _NO_ROT, False))
    for i, (dx, dz, s) in enumerate(((-0.12, 0.02, 0.22), (0.13, 0.17, 0.19), (0.11, -0.02, 0.24))):
        out.append(((hx + dx, 0.37 + s * 0.45, 0.10 + dz - 0.08), (s, s, s), accent, (0.0, 25.0 * (i + 1), 0.0), False))
    return tuple(out)


def scar_clusters(kind: str) -> tuple[Cluster, ...]:
    """Churned ground and leavings of a fight: `world_boss_victory`, `world_boss_wipe` or `caravan_ambush`."""
    patch = CHAR if kind == "world_boss_wipe" else CHURNED
    out: list[Cluster] = []
    for i in range(9):
        a = i * 2.4
        r = 0.9 + 0.42 * i
        out.append((math.cos(a) * r, math.sin(a) * r, (
            ((0.0, 0.01, 0.0), (0.95 - 0.04 * i, 0.05, 0.60 + 0.03 * i), patch, (0.0, 37.0 * i, 0.0), False),
        )))
    if kind == "world_boss_victory":
        out.append((0.0, 0.0, (  # a spear planted in a cairn, flying a pennant
            ((0.0, 0.20, 0.0), (0.90, 0.40, 0.80), (128, 124, 118), _NO_ROT, False),
            ((0.05, 0.52, 0.02), (0.56, 0.30, 0.50), (146, 142, 134), (0.0, 24.0, 0.0), False),
            ((0.0, 1.70, 0.0), (0.08, 2.30, 0.08), WOOD, _NO_ROT, False),
            ((0.0, 2.95, 0.0), (0.14, 0.34, 0.05), IRON, _NO_ROT, False),
            ((0.40, 2.42, 0.0), (0.72, 0.42, 0.03), (206, 164, 58), _NO_ROT, False),
        )))
        debris = ((2.4, 1.2, 40.0), (-2.1, 1.9, 115.0), (-1.4, -2.5, 200.0))
    elif kind == "world_boss_wipe":
        out.append((0.0, 0.0, (  # a banner somebody dropped, and embers still in the ash
            ((0.0, 0.10, 0.0), (0.09, 0.09, 2.10), WOOD, (0.0, 30.0, 0.0), False),
            ((0.62, 0.05, 0.40), (0.90, 0.06, 0.62), (150, 52, 48), (0.0, 30.0, 0.0), False),
            ((-0.55, 0.06, 0.30), (0.16, 0.12, 0.16), (236, 104, 40), (0.0, 15.0, 0.0), True),
            ((-0.30, 0.05, -0.55), (0.12, 0.10, 0.12), (255, 156, 62), (0.0, 50.0, 0.0), True),
        )))
        debris = ((2.4, 1.2, 40.0), (-2.1, 1.9, 115.0), (-1.4, -2.5, 200.0), (2.0, -2.2, 260.0), (0.4, 3.1, 320.0))
    else:
        out.append((0.0, 0.0, (  # an overturned handcart and its spilled crates
            ((0.0, 0.46, 0.0), (1.70, 0.12, 0.92), WOOD, (62.0, 0.0, 0.0), False),
            ((0.0, 0.78, -0.42), (1.58, 0.34, 0.08), (136, 94, 58), (62.0, 0.0, 0.0), False),
            ((-0.62, 0.62, 0.52), (0.09, 0.78, 0.78), (84, 58, 38), (45.0, 0.0, 0.0), False),
        )))
        out.append((1.7, 0.7, (((0.0, 0.24, 0.0), (0.52, 0.50, 0.52), (164, 120, 72), (0.0, 22.0, 0.0), False),)))
        out.append((1.3, -1.2, (((0.0, 0.17, 0.0), (0.62, 0.34, 0.44), (150, 108, 64), (0.0, 70.0, 0.0), False),)))
        debris = ((-2.2, 1.1, 115.0),)
    for i, (x, z, yaw) in enumerate(debris):
        if i % 2 == 0:  # a snapped blade
            out.append((x, z, (
                ((0.0, 0.07, 0.0), (0.12, 0.05, 0.86), IRON, (0.0, yaw, 0.0), False),
                ((0.0, 0.07, 0.0), (0.34, 0.09, 0.09), (150, 112, 52), (0.0, yaw, 0.0), False),
            )))
        else:  # a split shield
            out.append((x, z, (
                ((0.0, 0.09, 0.0), (0.66, 0.08, 0.60), (126, 60, 48), (0.0, yaw, 0.0), False),
                ((0.0, 0.11, 0.0), (0.20, 0.13, 0.20), IRON, (0.0, yaw, 0.0), False),
            )))
    return tuple(out)


# --- puddles ----------------------------------------------------------------------------------------------------
PUDDLE_CELL = 4.5
PUDDLE_RANGE = 30.0
PUDDLE_POOL = 40
_DRY_BIOMES = frozenset({"alpine", "taiga"})  # what falls there stays snow


def puddle_site(ix: int, iz: int) -> tuple[float, float, float, float, float]:
    """`(x, z, size, yaw, soak it needs)` for one grid cell: each hollow always fills at the same wetness."""
    r = zlib.crc32(f"puddle|{ix}|{iz}".encode())
    u = [((r >> s) & 0xFF) / 255.0 for s in (0, 8, 16, 24)]
    return (
        (ix + 0.15 + 0.7 * u[0]) * PUDDLE_CELL, (iz + 0.15 + 0.7 * u[1]) * PUDDLE_CELL,
        0.55 + 0.75 * u[2], 360.0 * u[3], 0.12 + 0.75 * ((r >> 5) & 0xFF) / 255.0,
    )


def puddles_near(
    px: float, pz: float, soak_at: Callable[[float, float], float], is_flat: Callable[[float, float, float], bool],
) -> list[tuple[float, float, float, float]]:
    """`(x, z, size, yaw)` of the puddles standing within `PUDDLE_RANGE` of the player, nearest first."""
    if farshore.is_far(px):
        return []
    n = int(PUDDLE_RANGE // PUDDLE_CELL) + 1
    cx, cz = math.floor(px / PUDDLE_CELL), math.floor(pz / PUDDLE_CELL)
    found: list[tuple[float, float, float, float, float]] = []
    for ix in range(cx - n, cx + n + 1):
        for iz in range(cz - n, cz + n + 1):
            x, z, size, yaw, need = puddle_site(ix, iz)
            d2 = (x - px) ** 2 + (z - pz) ** 2
            if d2 > PUDDLE_RANGE * PUDDLE_RANGE:
                continue
            soak = soak_at(x, z)
            if soak <= need:
                continue
            size *= 0.6 + 0.4 * min(1.0, (soak - need) / 0.25)
            if is_flat(x, z, size):
                found.append((d2, x, z, size, yaw))
    found.sort()
    return [(x, z, s, yaw) for _d, x, z, s, yaw in found[:PUDDLE_POOL]]


# --- rain -------------------------------------------------------------------------------------------------------
RAIN_MIN_STRENGTH = 0.15   # the same threshold at which a storm soaks the ground (`core/weather_fronts.py`)
RAIN_LAYERS = 3            # each adds drops as the storm strengthens
RAIN_DROPS = 230
RAIN_HEIGHT = 11.0
RAIN_RADIUS = 21.0


def rain_layers(strength: float) -> int:
    """How many rain layers a storm of `strength` draws (0 = dry)."""
    if strength < RAIN_MIN_STRENGTH:
        return 0
    return min(RAIN_LAYERS, 1 + int((strength - RAIN_MIN_STRENGTH) / 0.25))


class LivingMarksVisual:
    """Live Ursina side of the marks above, parented to the overworld scene root."""

    def __init__(self, parent: Any, height_fn: Callable[[float, float], float], world: Any) -> None:
        self._parent = parent
        self._height = height_fn
        self._world = world
        self._scars: dict[str, tuple[Any, float, float]] = {}
        self._garlands: list[tuple[Any, float, float]] = []
        self._festival = ""
        self._puddles: list[Any] = []
        self._puddle_key: tuple | None = None
        self._flat_cache: dict[tuple[float, float], bool] = {}
        self._rain: list[Any] = []
        self._rain_on = 0
        self._timer = 0.0

    # --- props ------------------------------------------------------------------------------------------------
    def _build(self, clusters: Iterable[Cluster], x: float, z: float, yaw: float, name: str) -> Any:
        from ursina import Entity, application, color
        from ursina.shaders import lit_with_shadows_shader, unlit_shader
        from world.mesh_utils import batch_static_bucket

        gy = float(self._height(x, z))
        root = Entity(parent=self._parent, position=(x, gy, z), rotation_y=yaw)
        lit, unlit = Entity(parent=root), Entity(parent=root)
        a = math.radians(yaw)
        for dx, dz, boxes in clusters:
            wx, wz = x + dx * math.cos(a) + dz * math.sin(a), z - dx * math.sin(a) + dz * math.cos(a)
            dy = float(self._height(wx, wz)) - gy
            for (bx, by, bz), scale, rgb, rot, emissive in boxes:
                Entity(
                    parent=unlit if emissive else lit, model="cube", position=(dx + bx, dy + by, dz + bz), scale=scale,
                    rotation=rot, color=color.rgb32(*rgb), shader=unlit_shader if emissive else lit_with_shadows_shader,
                    unlit=emissive,
                )
        if getattr(application, "base", None) is not None:
            for bucket, glow in ((lit, False), (unlit, True)):
                if bucket.children:
                    batch_static_bucket(bucket, emissive=glow, name=f"{name}_{'glow' if glow else 'lit'}")
        return root

    def _sync_props(self, scars: Iterable[Any], festival_id: str) -> None:
        from ursina import destroy

        wanted = {s.scar_id: s for s in scars}
        for sid in [k for k in self._scars if k not in wanted]:
            destroy(self._scars.pop(sid)[0])
        for sid, s in wanted.items():
            if sid not in self._scars:
                yaw = float(zlib.crc32(sid.encode()) % 360)
                self._scars[sid] = (self._build(scar_clusters(s.kind), s.x, s.z, yaw, sid), s.x, s.z)
        if festival_id != self._festival:
            self._festival = festival_id
            for root, _x, _z in self._garlands:
                destroy(root)
            self._garlands = []
            if festival_id in FESTIVAL_LOOKS:
                boxes = garland_boxes(festival_id)
                self._garlands = [
                    (self._build(((0.0, 0.0, boxes),), x, z, yaw, f"garland_{i}"), x, z)
                    for i, (x, z, yaw) in enumerate(GARLAND_SITES)
                ]

    # --- weather ----------------------------------------------------------------------------------------------
    def _is_flat_dry(self, x: float, z: float, size: float) -> bool:
        key = (round(x, 2), round(z, 2))
        hit = self._flat_cache.get(key)
        if hit is None:
            hs = [float(self._height(x + dx, z + dz)) for dx, dz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))]
            gy, wet = self._world.sample_ground(x, z)
            qx, qz = self._world.resolve_collisions(x, z, player_radius=0.9)
            hit = max(hs) - min(hs) < 0.09 and not wet and abs(gy - hs[0]) < 0.03 and math.hypot(qx - x, qz - z) < 1e-3
            if len(self._flat_cache) > 4000:
                self._flat_cache.clear()
            self._flat_cache[key] = hit
        return hit

    def _sync_puddles(self, px: float, pz: float, fronts: Any) -> None:
        from ursina import Entity, Mesh, Vec3, color
        from ursina.shaders import unlit_shader
        from world.overworld_data import dominant_biome

        soak = fronts.rain_soak
        key = (int(px // 4), int(pz // 4), tuple(round(v, 1) for v in soak.values()))
        if key == self._puddle_key:
            return
        self._puddle_key = key
        if max(soak.values(), default=0.0) <= 0.12:
            spots = []
        else:
            def soak_at(x: float, z: float) -> float:
                biome = dominant_biome(x, z)
                return 0.0 if biome in _DRY_BIOMES else float(soak.get(biome, 0.0))

            spots = puddles_near(px, pz, soak_at, self._is_flat_dry)
        while len(self._puddles) < len(spots):
            k = len(self._puddles) % 3
            rim = [
                Vec3(math.cos(a) * r, 0.0, math.sin(a) * r * 0.72)
                for a, r in ((math.tau * i / 9, 1.0 - 0.24 * ((i * (k + 2)) % 4) / 3.0) for i in range(9))
            ]
            verts = [Vec3(0, 0, 0), *rim]
            tris = [t for i in range(9) for t in (0, 1 + (i + 1) % 9, 1 + i)]
            self._puddles.append(Entity(
                parent=self._parent, model=Mesh(vertices=verts, triangles=tris), color=color.rgba32(96, 128, 158, 150),
                shader=unlit_shader, unlit=True, double_sided=True, enabled=False,
            ))
        for i, ent in enumerate(self._puddles):
            ent.enabled = i < len(spots)
            if ent.enabled:
                x, z, size, yaw = spots[i]
                ent.position = (x, float(self._height(x, z)) + 0.05, z)
                ent.rotation_y = yaw
                ent.scale = (size, 1.0, size)

    def _make_rain(self) -> None:
        """Each layer is one mesh of falling streaks, two heights tall, scrolled down and wrapped."""
        from ursina import Entity, Mesh, Vec3, color
        from ursina.shaders import unlit_shader

        for layer in range(RAIN_LAYERS):
            rng = random.Random(4100 + layer)
            verts: list[Any] = []
            for _ in range(RAIN_DROPS):
                x, z = rng.uniform(-RAIN_RADIUS, RAIN_RADIUS), rng.uniform(-RAIN_RADIUS, RAIN_RADIUS)
                y, length = rng.uniform(0.0, RAIN_HEIGHT), rng.uniform(0.45, 0.8)
                for lift in (0.0, RAIN_HEIGHT):
                    for ax, az in ((0.014, 0.0), (0.0, 0.014)):
                        lo = (Vec3(x - ax, y + lift, z - az), Vec3(x + ax, y + lift, z + az))
                        hi = (Vec3(x - ax + 0.06, y + lift + length, z - az), Vec3(x + ax + 0.06, y + lift + length, z + az))
                        verts += [lo[0], lo[1], hi[1], lo[0], hi[1], hi[0]]
            self._rain.append(Entity(
                parent=self._parent, model=Mesh(vertices=verts), color=color.rgba32(186, 206, 232, 105),
                shader=unlit_shader, unlit=True, double_sided=True, enabled=False,
            ))

    def update(
        self, dt: float, time_s: float, px: float, pz: float, *, scars: Iterable[Any], festival_id: str,
        fronts: Any, snowing: bool, cull_r: float = 74.0,
    ) -> None:
        """Per-frame: scroll the rain. Twice a second: rebuild changed props, cull them and refill the puddles."""
        self._timer -= dt
        if self._timer <= 0.0:
            self._timer = 0.5
            self._sync_props(scars, festival_id)
            for root, x, z in (*self._scars.values(), *self._garlands):
                near = (x - px) ** 2 + (z - pz) ** 2 <= cull_r * cull_r
                if root.enabled != near:
                    root.enabled = near
            self._sync_puddles(px, pz, fronts)
            storm = 0.0 if snowing or farshore.is_far(px) else fronts.front_strength_at(px, pz, "storm")
            self._rain_on = rain_layers(storm)
            if self._rain_on and not self._rain:
                self._make_rain()
            for i, ent in enumerate(self._rain):
                if ent.enabled != (i < self._rain_on):
                    ent.enabled = i < self._rain_on
        if self._rain_on:
            gy = float(self._height(px, pz)) - 1.0
            for i, ent in enumerate(self._rain[: self._rain_on]):
                fall = (time_s * (15.0 + 1.7 * i) + 3.1 * i) % RAIN_HEIGHT
                ent.position = (px, gy - fall, pz)
