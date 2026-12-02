"""GPU-accelerated Ursina 3D expansive multi-biome world builder:
- Single-draw-call flat-shaded terrain & water
- Sculpted multi-puff cumulus clouds tinted dynamically by time of day
- Diverse multi-color, multi-size trees, broadleaf canopies, blooming cacti, shrubs & wildflowers
- Interactive 3D player-pitched Explorer Camps (A-frame tent, lantern, animated campfire, sitting log)
"""
from __future__ import annotations

import math

import numpy as np
from ursina import Color, Entity, Mesh, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.atmosphere import SkyState
from assets.professions.mining import MiningSession
from assets.professions.mining_visuals import OreDepositNodeVisual
from world.overworld_data import (
    ALPINE_CENTER,
    DWARVEN_CENTER,
    FAST_TRAVEL_SPOTS,
    PRAIRIE_CENTER,
    TAIGA_CENTER,
    TOMB_EXTERIOR_CENTER,
    VALLEY_CENTER,
    WATER_LEVEL_ALPINE,
    WATER_LEVEL_MESA,
    WATER_LEVEL_TAIGA,
    WATER_LEVEL_VALLEY,
    WorldData,
    biome_weights,
    sample_terrain_height,
    sample_water_level,
)


CHUNK_SIZE = 34.0
CHUNK_VIEW_RADIUS = 58.0
TERRAIN_VIEW_RADIUS = 96.0


def _set_enabled(ent: Entity, vis: bool) -> None:
    """Only invoke Ursina's expensive .enabled setter when visibility actually changes."""
    if ent.enabled != vis:
        ent.enabled = vis


def _flat_cone_mesh(sides: int = 6, radius: float = 1.0, height: float = 1.5) -> Mesh:
    """Create a crisp flat-shaded low-poly cone mesh matching Panda3D's native cube winding."""
    verts: list[Vec3] = []
    normals: list[Vec3] = []
    apex = Vec3(0.0, height, 0.0)
    ring = [
        Vec3(radius * math.cos(2.0 * math.pi * i / sides), 0.0, radius * math.sin(2.0 * math.pi * i / sides))
        for i in range(sides)
    ]
    for i in range(sides):
        a = ring[i]
        b = ring[(i + 1) % sides]
        # Match Ursina/Panda3D cube winding where cross(v2 - v0, v1 - v0) points outward!
        n = (apex - a).cross(b - a).normalized()
        verts.extend([a, b, apex])
        normals.extend([n, n, n])
    return Mesh(vertices=verts, normals=normals, mode="triangle")


def _faceted_ellipsoid_mesh(rx: float = 1.0, ry: float = 0.85, rz: float = 1.0, segs: int = 8, rings: int = 5) -> Mesh:
    """Create a crisp flat-shaded low-poly rounded puff matching Panda3D's native cube winding."""
    grid: list[list[Vec3]] = []
    for r in range(rings + 1):
        phi = -math.pi * 0.5 + (r / rings) * math.pi
        y = math.sin(phi) * ry
        cr = math.cos(phi)
        row: list[Vec3] = []
        for s in range(segs):
            th = (s / segs) * 2.0 * math.pi
            row.append(Vec3(math.cos(th) * cr * rx, y, math.sin(th) * cr * rz))
        grid.append(row)

    verts: list[Vec3] = []
    normals: list[Vec3] = []
    for r in range(rings):
        for s in range(segs):
            ns = (s + 1) % segs
            p00 = grid[r][s]
            p10 = grid[r][ns]
            p01 = grid[r + 1][s]
            p11 = grid[r + 1][ns]
            for tri in ((p00, p01, p10), (p10, p01, p11)):
                # Orient so cross(v2 - v0, v1 - v0) points strictly outward (matching cube winding!)
                n = (tri[2] - tri[0]).cross(tri[1] - tri[0])
                if n.length() < 1e-5:
                    continue
                n = n.normalized()
                center = (tri[0] + tri[1] + tri[2]) / 3.0
                if n.dot(center) < 0:
                    tri = (tri[0], tri[2], tri[1])
                    n = -n
                verts.extend(tri)
                normals.extend([n, n, n])
    return Mesh(vertices=verts, normals=normals, mode="triangle")


def _batch_static_bucket(bucket: Entity, emissive: bool = False) -> None:
    """Combine all static child props in a spatial chunk into 1 single GPU draw call with flat normals."""
    if not bucket.children:
        return
    mesh = bucket.combine(auto_destroy=True)
    if mesh is None or not mesh.vertices:
        return
    if not emissive:
        verts = np.array([(v[0], v[1], v[2]) for v in mesh.vertices], dtype=np.float32)
        n_tris = len(verts) // 3
        tris = verts[: n_tris * 3].reshape(n_tris, 3, 3)
        n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.maximum(lens, 1e-6)
        norms = np.repeat(n, 3, axis=0)
        mesh.normals = [Vec3(float(nv[0]), float(nv[1]), float(nv[2])) for nv in norms]
        mesh.generate()
        bucket.shader = lit_with_shadows_shader
    else:
        bucket.shader = unlit_shader
        bucket.unlit = True
    bucket.double_sided = True


# Rich pine & spruce color palettes (lower tier, upper tier)
_PINE_PALETTES = [
    ((26, 108, 68), (44, 148, 90)),    # classic emerald pine
    ((32, 124, 92), (58, 168, 122)),   # sunlit spruce jade
    ((28, 92, 98), (48, 134, 138)),    # blue-spruce teal
    ((64, 114, 54), (96, 152, 72)),    # warm olive foothill pine
    ((20, 82, 56), (34, 118, 78)),     # deep old-growth pine
]

_SNOW_PINE_PALETTES = [
    ((30, 96, 78), (232, 244, 255)),   # frost spruce + fresh snow
    ((34, 88, 104), (218, 236, 252)),  # alpine blue spruce + powder
    ((24, 78, 64), (240, 248, 255)),   # deep pine + bright snow cap
]

# Autumn & meadow broadleaf canopy palettes (main crown, highlight crown)
_BROADLEAF_PALETTES = [
    ((218, 138, 46), (242, 182, 68)),  # golden aspen / autumn gold
    ((194, 82, 52), (226, 116, 66)),   # russet canyon maple
    ((82, 166, 74), (118, 198, 92)),   # bright meadow birch
    ((136, 168, 72), (176, 202, 96)),  # sunlit olive-lime oak
    ((166, 98, 62), (204, 134, 74)),   # warm copper foothill oak
]

# Desert cactus greens & blossom accents
_CACTUS_PALETTES = [
    ((54, 146, 80), (46, 130, 70)),    # classic saguaro green
    ((74, 158, 96), (62, 140, 84)),    # sunlit jade cactus
    ((82, 134, 72), (68, 118, 60)),    # dry olive desert cactus
    ((58, 144, 108), (46, 126, 94)),   # sage-teal canyon cactus
]

_BLOSSOM_COLORS = [
    (252, 116, 128),  # coral cactus bloom
    (255, 212, 74),   # golden desert bloom
    (238, 124, 218),  # magenta prickly-pear flower
]


class WorldScene:
    """Constructs and animates the expansive Ursina 3D world backed by WorldData."""

    def __init__(self, world_data: WorldData) -> None:
        self.data = world_data
        self.root = Entity()

        # Spatial chunks for active biome / region streaming (distant biomes cost 0 draw calls!)
        self._terrain_chunks: list[tuple[Entity, float, float]] = self._build_terrain_chunks()
        self._water_chunks: list[tuple[Entity, float, float]] = self._build_water_chunks()
        self._prop_chunks: dict[tuple[int, int], tuple[Entity, Entity, Entity, float, float]] = {}

        self._campfire_fx: list[tuple[Entity, Entity, Entity, list[Entity], tuple[float, float, float], float]] = []
        # Each batched cumulus cloud stores (pivot_entity, drift_speed, upper_batch, under_batch)
        self._clouds: list[tuple[Entity, float, Entity, Entity]] = []
        self._last_cloud_phase: str | None = None
        self._snow_root = Entity(parent=self.root, enabled=False)
        self._snowflakes: list[tuple[Entity, float, float, float]] = []
        self._player_camp_roots: list[tuple[Entity, float, float]] = []
        self._player_camp_records: list[tuple[Entity, float, float, Entity, float, float, object, object]] = []
        self._ore_visuals: list[OreDepositNodeVisual] = []
        self._tomb_flame_root = Entity(parent=self.root)
        self._tomb_flames: list[tuple[Entity, Entity, float]] = []
        self._cull_accum: float = 1.0
        self._last_cull_pos: tuple[float, float] = (9999.0, 9999.0)

        self._populate_props()
        self._bake_static_chunks()
        self._build_ambient_effects()

    def _static_parent(self, x: float, z: float, emissive: bool = False) -> Entity:
        """Return the spatial chunk bucket for static geometry at world (x, z)."""
        gx = int(math.floor(x / CHUNK_SIZE))
        gz = int(math.floor(z / CHUNK_SIZE))
        key = (gx, gz)
        if key not in self._prop_chunks:
            chunk_root = Entity(parent=self.root)
            lit_b = Entity(parent=chunk_root)
            unlit_b = Entity(parent=chunk_root)
            cx = (gx + 0.5) * CHUNK_SIZE
            cz = (gz + 0.5) * CHUNK_SIZE
            self._prop_chunks[key] = (chunk_root, lit_b, unlit_b, cx, cz)
        _, lit_b, unlit_b, _, _ = self._prop_chunks[key]
        return unlit_b if emissive else lit_b

    def _bake_static_chunks(self) -> None:
        """Combine every spatial chunk's static props into 1-2 batched GPU meshes."""
        for _, lit_b, unlit_b, _, _ in self._prop_chunks.values():
            _batch_static_bucket(lit_b, emissive=False)
            _batch_static_bucket(unlit_b, emissive=True)

    def _build_terrain_chunks(self) -> list[tuple[Entity, float, float]]:
        """Build 5x5 flat-shaded terrain chunks across [-184, 184]^2 so distant biomes cull cleanly."""
        chunks: list[tuple[Entity, float, float]] = []
        n_div = 5
        span = 368.0 / n_div
        sub_n = 32
        for cz_i in range(n_div):
            for cx_i in range(n_div):
                x0 = -184.0 + cx_i * span
                x1 = x0 + span
                z0 = -184.0 + cz_i * span
                z1 = z0 + span
                xs = np.linspace(x0, x1, sub_n, dtype=np.float32)
                zs = np.linspace(z0, z1, sub_n, dtype=np.float32)
                X, Z = np.meshgrid(xs, zs)
                Y = sample_terrain_height(X, Z).astype(np.float32)
                WY = sample_water_level(X, Z).astype(np.float32)
                WM, WV, WA, WT, WP, WD = biome_weights(X, Z)

                p00 = np.stack([X[:-1, :-1], Y[:-1, :-1], Z[:-1, :-1]], axis=-1)
                p10 = np.stack([X[:-1, 1:], Y[:-1, 1:], Z[:-1, 1:]], axis=-1)
                p01 = np.stack([X[1:, :-1], Y[1:, :-1], Z[1:, :-1]], axis=-1)
                p11 = np.stack([X[1:, 1:], Y[1:, 1:], Z[1:, 1:]], axis=-1)

                t1 = np.stack([p00, p01, p10], axis=2).reshape(-1, 3, 3)
                t2 = np.stack([p10, p01, p11], axis=2).reshape(-1, 3, 3)
                tris = np.concatenate([t1, t2], axis=0)

                e1 = tris[:, 1] - tris[:, 0]
                e2 = tris[:, 2] - tris[:, 0]
                n = np.cross(e1, e2)
                n_len = np.linalg.norm(n, axis=1, keepdims=True) + 1e-6
                n = n / n_len
                n = np.where(n[:, 1:2] < 0, -n, n)

                cell_wm = (0.25 * (WM[:-1, :-1] + WM[:-1, 1:] + WM[1:, :-1] + WM[1:, 1:])).reshape(-1)
                cell_wv = (0.25 * (WV[:-1, :-1] + WV[:-1, 1:] + WV[1:, :-1] + WV[1:, 1:])).reshape(-1)
                cell_wa = (0.25 * (WA[:-1, :-1] + WA[:-1, 1:] + WA[1:, :-1] + WA[1:, 1:])).reshape(-1)
                cell_wt = (0.25 * (WT[:-1, :-1] + WT[:-1, 1:] + WT[1:, :-1] + WT[1:, 1:])).reshape(-1)
                cell_wp = (0.25 * (WP[:-1, :-1] + WP[:-1, 1:] + WP[1:, :-1] + WP[1:, 1:])).reshape(-1)
                cell_wd = (0.25 * (WD[:-1, :-1] + WD[:-1, 1:] + WD[1:, :-1] + WD[1:, 1:])).reshape(-1)
                cell_wy = (0.25 * (WY[:-1, :-1] + WY[:-1, 1:] + WY[1:, :-1] + WY[1:, 1:])).reshape(-1)

                gi, gj = np.meshgrid(np.arange(sub_n - 1), np.arange(sub_n - 1))
                parity = (((gi + gj) & 1) == 0).reshape(-1)

                wm = np.concatenate([cell_wm, cell_wm])
                wv = np.concatenate([cell_wv, cell_wv])
                wa = np.concatenate([cell_wa, cell_wa])
                wt = np.concatenate([cell_wt, cell_wt])
                wp = np.concatenate([cell_wp, cell_wp])
                wd = np.concatenate([cell_wd, cell_wd])
                wy = np.concatenate([cell_wy, cell_wy])
                par = np.concatenate([parity, parity])

                avg_y = tris[:, :, 1].mean(axis=1)
                steep = n[:, 1] < 0.72
                shore = avg_y < wy + 0.24

                c_mesa = np.where(par[:, None], np.array([224.0, 134.0, 78.0]), np.array([210.0, 120.0, 68.0]))
                c_mesa = np.where(shore[:, None], np.array([208.0, 160.0, 104.0]), c_mesa)
                c_mesa = np.where(steep[:, None], np.array([168.0, 76.0, 52.0]), c_mesa)
                c_mesa = np.where((avg_y > 2.2)[:, None], np.array([196.0, 86.0, 62.0]), c_mesa)

                c_val = np.where(par[:, None], np.array([72.0, 184.0, 108.0]), np.array([60.0, 166.0, 96.0]))
                c_val = np.where(shore[:, None], np.array([194.0, 178.0, 134.0]), c_val)
                c_val = np.where(steep[:, None], np.array([112.0, 122.0, 138.0]), c_val)
                c_val = np.where((avg_y > 2.8)[:, None], np.array([232.0, 240.0, 250.0]), c_val)

                c_alp = np.where(par[:, None], np.array([234.0, 244.0, 255.0]), np.array([216.0, 230.0, 248.0]))
                c_alp = np.where(steep[:, None], np.array([114.0, 132.0, 160.0]), c_alp)

                # Boreal Taiga: snowy ground interwoven with rich mossy forest-green grass patches
                avg_x = tris[:, :, 0].mean(axis=1)
                avg_z = tris[:, :, 2].mean(axis=1)
                patch_n = (
                    0.50
                    + 0.30 * np.sin(avg_x * 0.21 + 0.4) * np.cos(avg_z * 0.19 - 0.3)
                    + 0.20 * np.sin(avg_x * 0.47 - avg_z * 0.41)
                )
                grass_patch = patch_n > 0.50
                c_tai_snow = np.where(par[:, None], np.array([220.0, 232.0, 240.0]), np.array([200.0, 216.0, 228.0]))
                c_tai_grass = np.where(par[:, None], np.array([64.0, 124.0, 80.0]), np.array([50.0, 104.0, 68.0]))
                c_tai = np.where(grass_patch[:, None], c_tai_grass, c_tai_snow)
                c_tai = np.where(shore[:, None], np.array([138.0, 148.0, 142.0]), c_tai)
                c_tai = np.where(steep[:, None], np.array([86.0, 102.0, 114.0]), c_tai)

                # Golden Prairie: warm sun-drenched wheat-gold & sage-meadow swells (Oregon Trail!)
                c_pra_gold = np.where(par[:, None], np.array([196.0, 184.0, 86.0]), np.array([182.0, 170.0, 76.0]))
                c_pra_sage = np.where(par[:, None], np.array([154.0, 176.0, 82.0]), np.array([140.0, 162.0, 74.0]))
                c_pra = np.where(grass_patch[:, None], c_pra_sage, c_pra_gold)
                c_pra = np.where(shore[:, None], np.array([198.0, 178.0, 124.0]), c_pra)

                # Dwarven Mountains: rugged granite-slate stone, ironstone gravel & craggy basalt cliffs
                c_dwa_stone = np.where(par[:, None], np.array([122.0, 124.0, 132.0]), np.array([106.0, 110.0, 118.0]))
                c_dwa_gravel = np.where(par[:, None], np.array([146.0, 126.0, 108.0]), np.array([132.0, 112.0, 96.0]))
                c_dwa = np.where(grass_patch[:, None], c_dwa_gravel, c_dwa_stone)
                c_dwa = np.where(steep[:, None], np.array([76.0, 80.0, 90.0]), c_dwa)
                c_dwa = np.where((avg_y > 3.6)[:, None], np.array([156.0, 162.0, 172.0]), c_dwa)

                tri_rgb = (
                    c_mesa * wm[:, None]
                    + c_val * wv[:, None]
                    + c_alp * wa[:, None]
                    + c_tai * wt[:, None]
                    + c_pra * wp[:, None]
                    + c_dwa * wd[:, None]
                ) / 255.0

                verts_flat = tris.reshape(-1, 3)
                norms_flat = np.repeat(n, 3, axis=0)
                cols_flat = np.repeat(tri_rgb, 3, axis=0)

                mesh = Mesh(
                    vertices=[Vec3(float(v[0]), float(v[1]), float(v[2])) for v in verts_flat],
                    normals=[Vec3(float(nv[0]), float(nv[1]), float(nv[2])) for nv in norms_flat],
                    colors=[Color(float(c[0]), float(c[1]), float(c[2]), 1.0) for c in cols_flat],
                    mode="triangle",
                    static=True,
                )
                ent = Entity(parent=self.root, model=mesh, shader=lit_with_shadows_shader, double_sided=True)
                chunks.append((ent, 0.5 * (x0 + x1), 0.5 * (z0 + z1)))
        return chunks

    def _build_water_chunks(self) -> list[tuple[Entity, float, float]]:
        """Build spatially chunked translucent shimmering water meshes."""
        chunks: list[tuple[Entity, float, float]] = []
        n_div = 5
        span = 368.0 / n_div
        sub_n = 29
        up_n = Vec3(0.0, 1.0, 0.0)
        for cz_i in range(n_div):
            for cx_i in range(n_div):
                x0 = -184.0 + cx_i * span
                x1 = x0 + span
                z0 = -184.0 + cz_i * span
                z1 = z0 + span
                xs = np.linspace(x0, x1, sub_n, dtype=np.float32)
                zs = np.linspace(z0, z1, sub_n, dtype=np.float32)
                X, Z = np.meshgrid(xs, zs)
                Y = sample_terrain_height(X, Z).astype(np.float32)
                WY = sample_water_level(X, Z).astype(np.float32)
                _, _, WA, WT, _, _ = biome_weights(X, Z)
                WA = np.clip(WA + WT * 0.65, 0.0, 1.0)

                cell_min_y = np.minimum(np.minimum(Y[:-1, :-1], Y[:-1, 1:]), np.minimum(Y[1:, :-1], Y[1:, 1:]))
                cell_wy = 0.25 * (WY[:-1, :-1] + WY[:-1, 1:] + WY[1:, :-1] + WY[1:, 1:])
                wet = cell_min_y < cell_wy + 0.08
                wj, wi = np.where(wet)
                if len(wj) == 0:
                    continue

                wy_v = cell_wy[wj, wi]
                p00 = np.stack([X[wj, wi], wy_v, Z[wj, wi]], axis=-1)
                p10 = np.stack([X[wj, wi + 1], wy_v, Z[wj, wi + 1]], axis=-1)
                p01 = np.stack([X[wj + 1, wi], wy_v, Z[wj + 1, wi]], axis=-1)
                p11 = np.stack([X[wj + 1, wi + 1], wy_v, Z[wj + 1, wi + 1]], axis=-1)

                t1 = np.stack([p00, p01, p10], axis=1)
                t2 = np.stack([p10, p01, p11], axis=1)
                tris = np.concatenate([t1, t2], axis=0)

                par = (((wi + wj) & 1) == 0)
                par_all = np.concatenate([par, par])
                wa_all = np.concatenate([WA[wj, wi], WA[wj, wi]])
                w_base = np.where(par_all[:, None], np.array([44.0, 192.0, 224.0]), np.array([34.0, 174.0, 208.0]))
                w_ice = np.where(par_all[:, None], np.array([134.0, 218.0, 248.0]), np.array([114.0, 202.0, 238.0]))
                tri_rgb = (w_base * (1.0 - wa_all[:, None]) + w_ice * wa_all[:, None]) / 255.0

                verts_flat = tris.reshape(-1, 3)
                cols_flat = np.repeat(tri_rgb, 3, axis=0)

                mesh = Mesh(
                    vertices=[Vec3(float(v[0]), float(v[1]), float(v[2])) for v in verts_flat],
                    normals=[up_n] * len(verts_flat),
                    colors=[Color(float(c[0]), float(c[1]), float(c[2]), 0.86) for c in cols_flat],
                    mode="triangle",
                    static=True,
                )
                ent = Entity(parent=self.root, model=mesh, shader=lit_with_shadows_shader, double_sided=True)
                chunks.append((ent, 0.5 * (x0 + x1), 0.5 * (z0 + z1)))
        return chunks

    def _box(
        self,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        rot_y: float = 0.0,
        parent: Entity | None = None,
        emissive: bool = False,
        rot_x: float = 0.0,
        rot_z: float = 0.0,
    ) -> Entity:
        target_parent = parent if parent is not None else self._static_parent(pos[0], pos[2], emissive=emissive)
        return Entity(
            parent=target_parent,
            model="cube",
            position=pos,
            scale=scale,
            rotation=(rot_x, rot_y, rot_z),
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    def _add_cactus(
        self,
        cx: float,
        cz: float,
        sc: float = 1.0,
        rot_deg: float = 0.0,
        palette_idx: int = 0,
        bloom_idx: int = -1,
    ) -> None:
        by = float(sample_terrain_height(cx, cz))
        if by < float(sample_water_level(cx, cz)) + 0.14:
            return
        c_main, c_arm = _CACTUS_PALETTES[palette_idx % len(_CACTUS_PALETTES)]
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, by, cz), rotation_y=rot_deg)
        self._box((0, 0.85 * sc, 0), (0.30 * sc, 1.70 * sc, 0.30 * sc), c_main, parent=piv)
        self._box((0.32 * sc, 0.92 * sc, 0), (0.38 * sc, 0.22 * sc, 0.24 * sc), c_arm, parent=piv)
        self._box((0.45 * sc, 1.20 * sc, 0), (0.24 * sc, 0.58 * sc, 0.24 * sc), c_main, parent=piv)
        if sc >= 0.72:
            self._box((-0.30 * sc, 0.72 * sc, 0), (0.36 * sc, 0.22 * sc, 0.24 * sc), c_arm, parent=piv)
            self._box((-0.42 * sc, 0.98 * sc, 0), (0.24 * sc, 0.52 * sc, 0.24 * sc), c_main, parent=piv)
        if bloom_idx >= 0:
            bcol = _BLOSSOM_COLORS[bloom_idx % len(_BLOSSOM_COLORS)]
            self._box((cx, by + 1.75 * sc, cz), (0.18 * sc, 0.14 * sc, 0.18 * sc), bcol, rot_y=rot_deg, emissive=True)
        self.data.add_collider(cx, cz, 0.28 * sc)

    def _add_desert_shrub(self, sx: float, sz: float, sc: float, variant: int) -> None:
        """Non-colliding low desert sagebrush / agave / flowering scrub tuft."""
        sy = float(sample_terrain_height(sx, sz))
        if sy < float(sample_water_level(sx, sz)) + 0.14:
            return
        pal = [
            (108, 146, 98),   # dusty sagebrush
            (176, 152, 74),   # golden desert grass
            (72, 134, 96),    # blue-green agave
            (142, 114, 68),   # dry canyon scrub
        ][variant % 4]
        piv = Entity(parent=self._static_parent(sx, sz, emissive=False), position=(sx, sy, sz), rotation_y=(variant * 37) % 360)
        Entity(
            parent=piv,
            model=_faceted_ellipsoid_mesh(0.42 * sc, 0.26 * sc, 0.38 * sc, segs=6, rings=3),
            position=(0, 0.18 * sc, 0),
            color=color.rgb32(*pal),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        if variant % 3 == 0:
            bcol = _BLOSSOM_COLORS[variant % len(_BLOSSOM_COLORS)]
            self._box((0.10 * sc, 0.38 * sc, 0.06 * sc), (0.12 * sc, 0.10 * sc, 0.12 * sc), bcol, parent=piv)

    def _add_wildflowers(self, fx: float, fz: float, sc: float, variant: int) -> None:
        """Delicate clusters of meadow wildflowers or alpine frost-berries (no collision)."""
        fy = float(sample_terrain_height(fx, fz))
        if fy < float(sample_water_level(fx, fz)) + 0.12:
            return
        petal_cols = [
            (252, 218, 78),   # golden buttercups
            (184, 138, 250),  # valley lavender
            (248, 118, 132),  # meadow poppies
            (116, 224, 248),  # alpine frostbells
        ]
        pcol = petal_cols[variant % len(petal_cols)]
        piv = Entity(parent=self._static_parent(fx, fz, emissive=False), position=(fx, fy, fz))
        for k, (ox, oz) in enumerate(((-0.22, -0.14), (0.18, 0.12), (-0.06, 0.24))):
            self._box((ox * sc, 0.10 * sc, oz * sc), (0.06 * sc, 0.20 * sc, 0.06 * sc), (54, 142, 72), parent=piv)
            self._box((ox * sc, 0.22 * sc, oz * sc), (0.14 * sc, 0.10 * sc, 0.14 * sc), pcol, parent=piv)

    def _add_pine(
        self,
        tx: float,
        tz: float,
        sc: float = 1.0,
        snow: bool = False,
        palette_idx: int = 0,
        tall_tiers: bool = False,
    ) -> None:
        ty = float(sample_terrain_height(tx, tz))
        if ty < float(sample_water_level(tx, tz)) + 0.14:
            return
        if snow:
            c1, c2 = _SNOW_PINE_PALETTES[palette_idx % len(_SNOW_PINE_PALETTES)]
            trunk_c = (98, 68, 48)
        else:
            c1, c2 = _PINE_PALETTES[palette_idx % len(_PINE_PALETTES)]
            trunk_c = (116, 76, 48) if palette_idx % 2 == 0 else (96, 62, 42)

        piv = Entity(parent=self._static_parent(tx, tz, emissive=False), position=(tx, ty, tz), rotation_y=(palette_idx * 47) % 360)
        self._box((0, 0.36 * sc, 0), (0.24 * sc, 0.74 * sc, 0.24 * sc), trunk_c, parent=piv)

        Entity(
            parent=piv,
            model=_flat_cone_mesh(sides=6, radius=0.90 * sc, height=1.34 * sc),
            position=(0, 0.56 * sc, 0),
            color=color.rgb32(*c1),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=_flat_cone_mesh(sides=6, radius=0.66 * sc, height=1.12 * sc),
            position=(0, 1.26 * sc, 0),
            color=color.rgb32(*c2 if not tall_tiers else c1),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        if tall_tiers:
            Entity(
                parent=piv,
                model=_flat_cone_mesh(sides=6, radius=0.45 * sc, height=0.92 * sc),
                position=(0, 1.92 * sc, 0),
                color=color.rgb32(*c2),
                shader=lit_with_shadows_shader,
                double_sided=True,
            )
        self.data.add_collider(tx, tz, 0.30 * sc)

    def _add_broadleaf_tree(self, tx: float, tz: float, sc: float = 1.0, palette_idx: int = 0) -> None:
        """Sculpted multi-cluster deciduous / autumn tree with warm seasonal canopy colors."""
        ty = float(sample_terrain_height(tx, tz))
        if ty < float(sample_water_level(tx, tz)) + 0.16:
            return
        c_main, c_hi = _BROADLEAF_PALETTES[palette_idx % len(_BROADLEAF_PALETTES)]
        piv = Entity(parent=self._static_parent(tx, tz, emissive=False), position=(tx, ty, tz), rotation_y=(palette_idx * 53) % 360)
        self._box((0, 0.65 * sc, 0), (0.28 * sc, 1.32 * sc, 0.28 * sc), (112, 74, 48), parent=piv)

        # Three overlapping faceted foliage puffs for a lush organic crown
        Entity(
            parent=piv,
            model=_faceted_ellipsoid_mesh(0.95 * sc, 0.72 * sc, 0.90 * sc, segs=7, rings=4),
            position=(0.0, 1.65 * sc, 0.0),
            color=color.rgb32(*c_main),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=_faceted_ellipsoid_mesh(0.72 * sc, 0.58 * sc, 0.68 * sc, segs=7, rings=4),
            position=(0.45 * sc, 1.92 * sc, 0.25 * sc),
            color=color.rgb32(*c_hi),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=_faceted_ellipsoid_mesh(0.66 * sc, 0.52 * sc, 0.66 * sc, segs=7, rings=4),
            position=(-0.42 * sc, 1.78 * sc, -0.22 * sc),
            color=color.rgb32(*c_main),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        self.data.add_collider(tx, tz, 0.34 * sc)

    def _add_cairn(self, cx: float, cz: float) -> None:
        cy = float(sample_terrain_height(cx, cz))
        if cy < float(sample_water_level(cx, cz)) + 0.14:
            return
        self._box((cx, cy + 0.24, cz), (0.85, 0.48, 0.85), (144, 134, 128), rot_y=12)
        self._box((cx, cy + 0.66, cz), (0.58, 0.38, 0.58), (158, 148, 140), rot_y=36)
        self._box((cx, cy + 1.00, cz), (0.34, 0.30, 0.34), (174, 166, 158), rot_y=18)
        self.data.add_collider(cx, cz, 0.48)

    def _add_campfire(self, fx: float, fy: float, fz: float, phase: float, with_log: bool = True) -> None:
        piv = Entity(parent=self.root, position=(fx, fy, fz))
        for a in range(6):
            ang = a * math.pi / 3.0
            self._box((0.50 * math.cos(ang), 0.11, 0.50 * math.sin(ang)), (0.24, 0.20, 0.24), (118, 122, 134), math.degrees(ang), parent=piv)
        self._box((0, 0.12, 0), (0.72, 0.14, 0.16), (108, 66, 42), 28, parent=piv)
        self._box((0, 0.12, 0), (0.72, 0.14, 0.16), (96, 58, 36), -46, parent=piv)
        if with_log:
            self._box((-1.35, 0.18, -0.75), (1.25, 0.30, 0.34), (118, 76, 48), 32, parent=piv)

        outer_f = self._box((0, 0.38, 0), (0.42, 0.52, 0.42), (255, 118, 32), parent=piv, emissive=True)
        inner_f = self._box((0, 0.62, 0), (0.25, 0.40, 0.25), (255, 224, 78), parent=piv, emissive=True)
        embers = [
            self._box((0, 0.9, 0), (0.10, 0.10, 0.10), (255, 196, 72), parent=piv, emissive=True)
            for _ in range(3)
        ]
        self._campfire_fx.append((piv, outer_f, inner_f, embers, (fx, fy, fz), phase))
        return piv

    def spawn_player_camp(self, cx: float, cy: float, cz: float, yaw_deg: float = 0.0) -> tuple[float, float, float]:
        """Build a cozy interactive player-pitched Explorer Camp (A-frame tent, lantern, campfire, log).

        Returns the world `(fx, fy, fz)` coordinates of the new campfire so AtmosphereController
        can attach a dynamic flickering PointLight.
        """
        piv = Entity(parent=self.root, position=(cx, cy, cz), rotation_y=yaw_deg)

        # Cozy A-frame canvas tent positioned slightly back inside the camp footprint (-Z local)
        tent = Entity(parent=piv, position=(0.0, 0.0, -0.55))
        # Ground tarp & rolled teal sleeping bedroll inside
        self._box((0.0, 0.04, 0.0), (1.72, 0.08, 2.05), (92, 74, 58), parent=tent)
        self._box((-0.24, 0.14, -0.05), (0.64, 0.14, 1.45), (56, 178, 194), parent=tent)
        self._box((-0.24, 0.20, -0.64), (0.58, 0.16, 0.28), (236, 224, 196), parent=tent)

        # Left & right sloped A-frame canvas panels meeting cleanly at the ridgepole!
        self._box((-0.44, 0.68, 0.0), (0.09, 1.56, 2.04), (238, 222, 186), rot_z=34, parent=tent)
        self._box((0.44, 0.68, 0.0), (0.09, 1.56, 2.04), (226, 208, 172), rot_z=-34, parent=tent)
        # Back triangular-ish wall closure & wooden ridgepole + front poles
        self._box((0.0, 0.56, -0.98), (1.16, 1.06, 0.08), (212, 122, 74), parent=tent)
        self._box((0.0, 1.32, 0.0), (0.10, 0.10, 2.18), (124, 78, 48), parent=tent)
        self._box((0.0, 0.66, 1.02), (0.08, 1.34, 0.08), (124, 78, 48), parent=tent)
        # Warm glowing camp lantern hung under the front ridge!
        self._box((0.0, 1.12, 0.92), (0.18, 0.24, 0.18), (255, 214, 88), parent=tent, emissive=True)

        # Wooden supply crate + sitting log beside the fire
        self._box((1.18, 0.24, -0.35), (0.52, 0.48, 0.52), (146, 94, 56), rot_y=16, parent=piv)
        self._box((-1.10, 0.18, 0.72), (1.18, 0.30, 0.34), (118, 76, 48), rot_y=-24, parent=piv)

        # Compute world position of campfire in front of tent (+1.10 local Z)
        rad = math.radians(yaw_deg)
        fx = cx + math.sin(rad) * 1.12
        fz = cz + math.cos(rad) * 1.12
        fy = float(sample_terrain_height(fx, fz))
        fire_piv = self._add_campfire(fx, fy, fz, phase=len(self._campfire_fx) * 1.7, with_log=False)

        # Register solid colliders so players & wanderers walk cleanly around the tent & fire
        tx_w = cx - math.sin(rad) * 0.55
        tz_w = cz - math.cos(rad) * 0.55
        tent_col = self.data.add_collider(tx_w, tz_w, 1.15)
        fire_col = self.data.add_collider(fx, fz, 0.58)
        self._player_camp_roots.append((piv, cx, cz))
        self._player_camp_records.append((piv, cx, cz, fire_piv, fx, fz, tent_col, fire_col))
        return fx, fy, fz

    def remove_player_camp(self, cx: float, cz: float) -> tuple[float, float] | None:
        """Cleanly remove an expired player-pitched camp's 3D meshes, flames, and colliders."""
        for idx, rec in enumerate(self._player_camp_records):
            piv, rcx, rcz, fire_piv, fx, fz, tent_col, fire_col = rec
            if abs(rcx - cx) < 0.05 and abs(rcz - cz) < 0.05:
                self._player_camp_records.pop(idx)
                self._player_camp_roots = [r for r in self._player_camp_roots if r[0] is not piv]
                self._campfire_fx = [cf for cf in self._campfire_fx if cf[0] is not fire_piv]
                self.data.remove_collider(tent_col)
                self.data.remove_collider(fire_col)
                destroy(piv)
                destroy(fire_piv)
                return fx, fz
        return None

    def _add_cabin(self, cx: float, cz: float, rot_deg: float = 0.0) -> None:
        cy = float(sample_terrain_height(cx, cz))
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, cy, cz), rotation_y=rot_deg)
        piv_u = Entity(parent=self._static_parent(cx, cz, emissive=True), position=(cx, cy, cz), rotation_y=rot_deg)
        self._box((0, 0.05, 0), (2.55, 0.10, 2.25), (74, 80, 92), parent=piv)
        self._box((0, 0.74, 0), (2.15, 1.32, 1.80), (144, 94, 58), parent=piv)
        self._box((0, 1.50, 0), (2.50, 0.24, 2.15), (98, 66, 48), parent=piv)
        self._box((0, 1.74, 0), (2.10, 0.24, 1.60), (112, 76, 56), parent=piv)
        self._box((0, 1.96, 0), (1.68, 0.22, 0.96), (124, 86, 62), parent=piv)
        self._box((0.65, 1.98, 0.35), (0.36, 0.86, 0.36), (108, 114, 126), parent=piv)
        self._box((-0.38, 0.52, -0.92), (0.46, 0.84, 0.08), (86, 52, 34), parent=piv)
        self._box((0.44, 0.80, -0.92), (0.44, 0.42, 0.08), (255, 206, 86), parent=piv_u, emissive=True)
        self._box((1.09, 0.80, 0.0), (0.08, 0.44, 0.48), (255, 206, 86), parent=piv_u, emissive=True)

    def _add_cumulus_cloud(self, cx: float, cy: float, cz: float, sc: float, speed: float, seed_i: int) -> None:
        """Build a batched 2-draw-call sculpted multi-puff cumulus cloud (upper crown + underbelly)."""
        piv = Entity(parent=self.root, position=(cx, cy, cz), rotation_y=(seed_i * 29) % 360)
        under_batch = Entity(parent=piv)
        up_batch = Entity(parent=piv)

        base_specs = [
            (-1.9, -0.35, 0.1, 2.2, 0.68, 1.55),
            (0.0, -0.40, -0.1, 2.7, 0.72, 1.75),
            (2.0, -0.32, 0.2, 2.1, 0.65, 1.45),
        ]
        for px, py, pz, rx, ry, rz in base_specs:
            Entity(
                parent=under_batch,
                model=_faceted_ellipsoid_mesh(rx * sc, ry * sc, rz * sc, segs=7, rings=3),
                position=(px * sc, py * sc, pz * sc),
                color=color.white,
            )

        top_specs = [
            (-1.4, 0.32, -0.1, 1.55, 1.05, 1.25),
            (0.25, 0.68, 0.1, 1.85, 1.38, 1.45),
            (1.65, 0.28, -0.05, 1.40, 0.96, 1.20),
            (-0.35, 0.24, 0.75, 1.35, 0.85, 1.05),
        ]
        for px, py, pz, rx, ry, rz in top_specs:
            Entity(
                parent=up_batch,
                model=_faceted_ellipsoid_mesh(rx * sc, ry * sc, rz * sc, segs=7, rings=3),
                position=(px * sc, py * sc, pz * sc),
                color=color.white,
            )

        _batch_static_bucket(under_batch, emissive=True)
        _batch_static_bucket(up_batch, emissive=True)
        under_batch.color = color.rgba32(214, 212, 224, 224)
        up_batch.color = color.rgba32(248, 244, 246, 232)

        self._clouds.append((piv, speed, up_batch, under_batch))

    def _populate_props(self) -> None:
        # =====================================================================
        # 1. RED-ROCK MESA CANYON (South-Central: around (0, 2))
        # =====================================================================
        buttes = [
            (-13.5, 19.0, 6.2, 5.2, 4.8, (166, 74, 58)),
            (14.5, 17.5, 6.6, 4.8, 4.8, (176, 82, 58)),
            (-19.0, -9.5, 7.2, 5.4, 5.8, (168, 78, 56)),
            (21.0, -14.0, 7.8, 5.6, 5.6, (172, 80, 56)),
            (-28.0, 28.0, 8.2, 6.4, 6.2, (162, 72, 54)),
            (26.0, 4.0, 7.0, 5.0, 5.4, (178, 84, 60)),
            (0.0, -28.0, 9.5, 6.8, 6.5, (166, 76, 56)),
        ]
        for bx, bz, sx, sy, sz, col in buttes:
            by = float(sample_terrain_height(bx, bz)) - 0.8
            self._box((bx, by + sy * 0.5, bz), (sx, sy, sz), col, rot_y=12)
            self._box((bx, by + sy + 0.35, bz), (sx * 0.72, 0.80, sz * 0.72), (206, 102, 68), rot_y=12)
            self.data.add_collider(bx, bz, max(sx, sz) * 0.46)

        # Towering Sandstone Arch (z = 12.0)
        ax, az = 0.6, 12.0
        ay = float(sample_terrain_height(ax, az)) - 0.45
        arch_piv = Entity(parent=self._static_parent(ax, az, emissive=False), position=(ax, ay, az), rotation_y=6)
        self._box((-2.2, 1.80, 0), (1.08, 3.9, 1.18), (192, 92, 60), parent=arch_piv)
        self._box((2.2, 1.80, 0), (1.08, 3.9, 1.18), (192, 92, 60), parent=arch_piv)
        self._box((0, 3.82, 0), (5.8, 0.92, 1.24), (224, 118, 74), parent=arch_piv)

        # Wooden Canyon Crossing Bridge
        bz = 3.6
        bx = -1.2 - 2.3 * math.sin(bz * 0.19) - 0.06 * bz
        bridge_y = WATER_LEVEL_MESA + 0.54
        for k in range(-4, 5):
            sag = -0.16 * (1.0 - (k / 4.2) ** 2)
            self._box((bx + k * 0.45, bridge_y + sag, bz), (0.39, 0.10, 1.24), (158, 104, 62))
        for side in (-0.56, 0.56):
            for end in (-1.75, 1.75):
                self._box((bx + end, bridge_y + 0.32, bz + side), (0.12, 0.66, 0.12), (124, 78, 48))

        cy_camp = float(sample_terrain_height(8.1, 2.8))
        self._box((8.1, cy_camp + 0.32, 2.8), (0.72, 0.64, 0.72), (152, 98, 56), rot_y=20)

        # Monumental Indiana Jones-styled Sunken Sun Tomb facade carved into Red-Rock Mesa
        self._build_tomb_facade()

        # Diverse desert cacti (varying sizes 0.55x..1.65x, 4 green hues, occasional blooms!)
        rng = np.random.default_rng(101)
        fixed_cacti = [
            (5.4, 1.0, 1.25, 18, 0, 0), (4.8, 5.8, 0.85, -24, 1, -1), (-5.8, 2.6, 1.38, 34, 2, 1),
            (-6.4, 7.2, 1.15, -12, 3, -1), (7.2, 6.5, 0.68, 45, 1, 2), (4.1, -2.4, 0.95, -28, 0, -1),
            (-4.6, -0.8, 1.48, 12, 2, 0), (-7.8, -3.2, 1.10, 24, 3, -1), (8.8, -3.8, 1.22, -18, 0, 1),
            (2.8, -6.2, 0.74, 40, 1, -1), (-3.8, 13.5, 1.30, -35, 3, 2), (6.0, 13.0, 0.92, 6, 2, -1),
        ]
        for cx, cz, sc, rot_d, pi, bi in fixed_cacti:
            self._add_cactus(cx, cz, sc=sc, rot_deg=rot_d, palette_idx=pi, bloom_idx=bi)

        for k in range(42):
            cx = float(rng.uniform(-44.0, 44.0))
            cz = float(rng.uniform(-36.0, 38.0))
            if math.hypot(cx - 2.3, cz + 1.2) < 6.0 or math.hypot(cx - TOMB_EXTERIOR_CENTER[0], cz - (TOMB_EXTERIOR_CENTER[1] - 1.5)) < 7.5:
                continue
            sc = float(rng.uniform(0.55, 1.65))
            bi = int(rng.integers(0, 3)) if rng.random() < 0.38 else -1
            self._add_cactus(cx, cz, sc=sc, rot_deg=float(rng.uniform(-60, 60)), palette_idx=k, bloom_idx=bi)

        # Desert sagebrush & golden scrub tufts
        for k in range(52):
            sx = float(rng.uniform(-42.0, 44.0))
            sz = float(rng.uniform(-32.0, 44.0))
            if math.hypot(sx - TOMB_EXTERIOR_CENTER[0], sz - (TOMB_EXTERIOR_CENTER[1] - 1.5)) < 6.5:
                continue
            self._add_desert_shrub(sx, sz, sc=float(rng.uniform(0.65, 1.55)), variant=k)

        for rx, rz in [
            (4.2, 3.4), (-4.2, 5.2), (1.4, 1.2), (-6.0, -5.2), (10.5, 2.6),
            (-9.5, 22.0), (8.5, 25.0), (19.5, 14.5), (28.0, 18.0), (-12.0, 34.0),
        ]:
            ry = float(sample_terrain_height(rx, rz))
            if ry > WATER_LEVEL_MESA + 0.2:
                self._box((rx, ry + 0.28, rz), (1.05, 0.60, 0.88), (176, 94, 64), rot_y=24)
                self.data.add_collider(rx, rz, 0.56)

        # =====================================================================
        # 2. SCENIC TRANSITIONAL BORDERLANDS (Cairns + Mixed Foothill Trees)
        # =====================================================================
        for cx, cz in [(0.0, 22.0), (-1.5, 32.0), (-3.5, 52.0), (-4.5, 64.0)]:
            self._add_cairn(cx, cz)
        for cx, cz in [(20.5, 11.5), (28.0, 18.0), (54.0, 36.0), (66.0, 44.0)]:
            self._add_cairn(cx, cz)
        for cx, cz in [(18.0, 74.0), (38.0, 68.0), (58.0, 62.0)]:
            self._add_cairn(cx, cz)

        # Transitional pines & warm autumn broadleaf trees along the Prairie -> Valley & Prairie -> Alpine foothills
        for k in range(30):
            tx = float(rng.uniform(-22.0, 30.0))
            tz = float(rng.uniform(78.0, 104.0))
            sc = float(rng.uniform(0.65, 1.75))
            if k % 3 == 0:
                self._add_broadleaf_tree(tx, tz, sc=sc * 0.9, palette_idx=k)
            else:
                self._add_pine(tx, tz, sc=sc, snow=False, palette_idx=k, tall_tiers=(sc > 1.35))

        for k in range(26):
            tx = float(rng.uniform(72.0, 104.0))
            tz = float(rng.uniform(62.0, 96.0))
            sc = float(rng.uniform(0.70, 1.85))
            self._add_pine(tx, tz, sc=sc, snow=(tx > 86.0), palette_idx=k, tall_tiers=(sc > 1.35))

        # =====================================================================
        # 3. EMERALD PINE VALLEY (Far North: around (-6, 82))
        # =====================================================================
        vx, vz = VALLEY_CENTER
        vbz = vz - 1.5
        vbx = vx - 1.0 - 2.4 * math.sin(((vbz - vz) + 2.0) * 0.20)
        vby = WATER_LEVEL_VALLEY + 0.36
        for k in range(-3, 4):
            arch = 0.24 * (1.0 - (k / 3.4) ** 2)
            self._box((vbx + k * 0.46, vby + arch, vbz), (0.40, 0.10, 1.20), (164, 112, 68))
        for side in (-0.54, 0.54):
            for end in (-1.35, 1.35):
                self._box((vbx + end, vby + 0.30, vbz + side), (0.12, 0.62, 0.12), (132, 86, 52))

        self._add_cabin(vx - 5.4, vz - 0.5, rot_deg=-20)

        wtx, wtz = vx + 7.4, vz + 6.8
        wty = float(sample_terrain_height(wtx, wtz))
        self._box((wtx, wty + 1.25, wtz), (1.65, 2.6, 1.65), (148, 156, 172), rot_y=14)
        self._box((wtx, wty + 2.65, wtz), (1.92, 0.34, 1.92), (168, 176, 192), rot_y=14)
        self._box((wtx, wty + 3.04, wtz), (0.50, 0.48, 0.50), (255, 196, 68), rot_y=14, emissive=True)

        valley_trees = [
            (-7.8, -4.0, 1.35, 0, False), (-8.5, 2.5, 1.65, 1, False), (-3.8, 4.2, 0.85, 2, True),
            (4.8, -4.5, 1.15, 0, True), (7.2, -0.2, 1.80, 4, False), (3.4, 1.2, 0.72, 3, False),
            (-6.5, -7.5, 1.25, 1, True), (8.8, 4.0, 1.45, 2, False), (-1.2, 7.0, 1.95, 0, False),
            (-11.0, -1.5, 1.40, 3, True), (12.0, 1.0, 1.20, 4, False), (-5.5, 8.5, 1.55, 1, False),
        ]
        for dx, dz, sc, pi, is_broad in valley_trees:
            if is_broad:
                self._add_broadleaf_tree(vx + dx, vz + dz, sc=sc, palette_idx=pi)
            else:
                self._add_pine(vx + dx, vz + dz, sc=sc, snow=False, palette_idx=pi, tall_tiers=(sc > 1.4))

        for k in range(44):
            px = vx + float(rng.uniform(-36.0, 36.0))
            pz = vz + float(rng.uniform(-22.0, 30.0))
            if math.hypot(px - (vx - 5.4), pz - (vz - 0.5)) < 4.5 or math.hypot(px - wtx, pz - wtz) < 3.5:
                continue
            sc = float(rng.uniform(0.62, 2.02))
            if k % 3 == 0:
                self._add_broadleaf_tree(px, pz, sc=sc * 0.88, palette_idx=k)
            else:
                self._add_pine(px, pz, sc=sc, snow=False, palette_idx=k, tall_tiers=(sc > 1.4))

        # Valley wildflower patches
        for k in range(42):
            fx = vx + float(rng.uniform(-28.0, 28.0))
            fz = vz + float(rng.uniform(-18.0, 22.0))
            self._add_wildflowers(fx, fz, sc=float(rng.uniform(0.75, 1.45)), variant=k % 3)

        # =====================================================================
        # 4. ALPINE SNOW PEAKS (Far East-NE: around (82, 54))
        # =====================================================================
        ax, az = ALPINE_CENTER
        dock_y = WATER_LEVEL_ALPINE + 0.16
        for k in range(5):
            self._box((ax - 5.4 + k * 0.48, dock_y, az - 1.5), (0.42, 0.10, 1.14), (132, 88, 56))
        for end in (ax - 5.3, ax - 3.6):
            for side in (-0.48, 0.48):
                self._box((end, dock_y + 0.18, az - 1.5 + side), (0.12, 0.48, 0.12), (108, 70, 44))

        shx, shz = ax + 3.2, az + 4.5
        shy = float(sample_terrain_height(shx, shz))
        self._box((shx, shy + 0.18, shz), (2.2, 0.36, 2.2), (124, 138, 162))
        self._box((shx, shy + 1.25, shz), (0.96, 2.0, 0.58), (102, 122, 152))
        self._box((shx, shy + 1.35, shz), (0.48, 0.78, 0.64), (88, 244, 255), emissive=True)

        alpine_pines = [
            (-7.5, -4.5, 1.45, 0), (-6.8, 3.2, 1.85, 1), (-0.5, 5.0, 1.25, 2),
            (4.5, -0.5, 0.78, 0), (2.2, -5.5, 1.55, 1), (-8.8, -8.5, 0.95, 2),
            (-9.5, 0.0, 1.30, 0), (6.5, 3.5, 1.95, 1), (0.5, -9.0, 0.72, 2),
            (7.0, -4.0, 1.40, 0), (-2.5, 9.0, 1.75, 1),
        ]
        for dx, dz, sc, pi in alpine_pines:
            self._add_pine(ax + dx, az + dz, sc=sc, snow=True, palette_idx=pi, tall_tiers=(sc > 1.4))

        for k in range(38):
            px = ax + float(rng.uniform(-26.0, 34.0))
            pz = az + float(rng.uniform(-24.0, 32.0))
            if math.hypot(px - (ax - 3.8), pz - (az - 7.0)) < 4.5 or math.hypot(px - shx, pz - shz) < 3.5:
                continue
            sc = float(rng.uniform(0.60, 2.05))
            self._add_pine(px, pz, sc=sc, snow=True, palette_idx=k, tall_tiers=(sc > 1.42))

        # Alpine frostbells & winter berry shrubs
        for k in range(28):
            fx = ax + float(rng.uniform(-20.0, 22.0))
            fz = az + float(rng.uniform(-18.0, 20.0))
            self._add_wildflowers(fx, fz, sc=float(rng.uniform(0.75, 1.35)), variant=3)

        # =====================================================================
        # 5. BOREAL TAIGA (Far SE: snow-covered forest extending South from Alpine Peaks!)
        # =====================================================================
        tx, tz = TAIGA_CENTER
        t_creek_x = tx + 1.8 + 2.6 * math.sin(-1.5 * 0.16)
        t_bridge_y = WATER_LEVEL_TAIGA + 0.44
        for k in range(7):
            u = (k / 6.0) * 2.0 - 1.0
            by_p = t_bridge_y + 0.14 * max(0.0, 1.0 - u * u)
            self._box((t_creek_x - 2.1 + k * 0.70, by_p, tz), (0.60, 0.10, 1.36), (118, 80, 50))
        for side in (-0.64, 0.64):
            self._box((t_creek_x - 2.0, t_bridge_y + 0.28, tz + side), (0.12, 0.56, 0.12), (96, 64, 40))
            self._box((t_creek_x + 2.0, t_bridge_y + 0.28, tz + side), (0.12, 0.56, 0.12), (96, 64, 40))

        # Boreal Trapper's Cabin (snow-dusted roof!)
        tlx, tlz = tx - 7.5, tz - 5.5
        self._add_cabin(tlx, tlz, rot_deg=24.0)
        tl_y = float(sample_terrain_height(tlx, tlz))
        self._box((tlx, tl_y + 2.12, tlz), (1.92, 0.14, 1.24), (232, 242, 252), rot_y=24.0)

        # Gradual Alpine -> Taiga snow-spruce corridor spanning dynamically between ALPINE_CENTER and TAIGA_CENTER
        for k in range(34):
            cx_t = float(rng.uniform(min(ax, tx) - 18.0, max(ax, tx) + 20.0))
            cz_t = float(rng.uniform(tz + 26.0, az - 24.0))
            sc = float(rng.uniform(0.95, 2.05))
            self._add_pine(cx_t, cz_t, sc=sc, snow=(k % 3 != 0), palette_idx=k, tall_tiers=(sc > 1.32))

        # Dense snow-and-evergreen Boreal Taiga spruce forest (mix of snow-capped & lush deep-green pines)
        t_spot = FAST_TRAVEL_SPOTS["taiga"]
        for k in range(105):
            px_t = tx + float(rng.uniform(-32.0, 34.0))
            pz_t = tz + float(rng.uniform(-32.0, 32.0))
            # Keep clearing around fast-travel spawn, bridge, Trapper's Camp, and Bears
            if (
                math.hypot(px_t - t_spot.x, pz_t - t_spot.z) < 4.5
                or math.hypot(px_t - t_creek_x, pz_t - tz) < 4.2
                or math.hypot(px_t - tlx, pz_t - tlz) < 4.8
                or math.hypot(px_t - (tx - 5.5), pz_t - (tz + 1.5)) < 3.6
                or math.hypot(px_t - (tx + 10.5), pz_t - (tz - 8.5)) < 3.6
            ):
                continue
            sc = float(rng.uniform(0.82, 2.35))
            # ~55% snow-capped spruce, ~45% lush evergreen boreal pine so the forest feels unmistakably green & snowy
            is_snowy = (k % 9) < 5
            self._add_pine(px_t, pz_t, sc=sc, snow=is_snowy, palette_idx=k, tall_tiers=(sc > 1.24))

        # Lush evergreen boreal shrubs, mossy grass tufts, and snow-dusted berry bushes across the Taiga floor
        for k in range(72):
            sx = tx + float(rng.uniform(-28.0, 28.0))
            sz = tz + float(rng.uniform(-28.0, 28.0))
            sy = float(sample_terrain_height(sx, sz))
            if sy < float(sample_water_level(sx, sz)) + 0.14:
                continue
            rot_s = float(rng.uniform(0.0, 180.0))
            bsc = float(rng.uniform(0.75, 1.35))
            if k % 3 == 0:
                # Low evergreen juniper/spruce shrub with a light snow dusting
                self._box((sx, sy + 0.20 * bsc, sz), (0.76 * bsc, 0.40 * bsc, 0.72 * bsc), (36, 98, 62), rot_y=rot_s)
                self._box((sx + 0.14 * bsc, sy + 0.34 * bsc, sz - 0.10 * bsc), (0.48 * bsc, 0.28 * bsc, 0.48 * bsc), (48, 122, 74), rot_y=rot_s + 28.0)
                if k % 2 == 0:
                    self._box((sx, sy + 0.42 * bsc, sz), (0.42 * bsc, 0.08 * bsc, 0.38 * bsc), (226, 238, 248), rot_y=rot_s)
            elif k % 3 == 1:
                # Boreal grass & fern tuft cluster peeking out of the snow
                self._box((sx, sy + 0.14 * bsc, sz), (0.58 * bsc, 0.24 * bsc, 0.22 * bsc), (54, 134, 74), rot_y=rot_s)
                self._box((sx, sy + 0.14 * bsc, sz), (0.22 * bsc, 0.26 * bsc, 0.56 * bsc), (42, 114, 66), rot_y=rot_s + 35.0)
                self._box((sx + 0.18 * bsc, sy + 0.10 * bsc, sz + 0.12 * bsc), (0.32 * bsc, 0.18 * bsc, 0.32 * bsc), (72, 148, 84), rot_y=rot_s)
            else:
                # Winter holly / red-berry boreal bush
                self._box((sx, sy + 0.22 * bsc, sz), (0.64 * bsc, 0.42 * bsc, 0.60 * bsc), (32, 88, 56), rot_y=rot_s)
                self._box((sx + 0.18 * bsc, sy + 0.34 * bsc, sz + 0.16 * bsc), (0.10 * bsc, 0.10 * bsc, 0.10 * bsc), (214, 58, 64))
                self._box((sx - 0.16 * bsc, sy + 0.30 * bsc, sz - 0.14 * bsc), (0.10 * bsc, 0.10 * bsc, 0.10 * bsc), (214, 58, 64))

        # Snow-dusted fallen timber logs, tree stumps & frosted granite boulders
        for k in range(22):
            lx = tx + float(rng.uniform(-24.0, 24.0))
            lz = tz + float(rng.uniform(-24.0, 24.0))
            ly = float(sample_terrain_height(lx, lz))
            if ly < float(sample_water_level(lx, lz)) + 0.18:
                continue
            rot_l = float(rng.uniform(-180.0, 180.0))
            if k % 2 == 0:
                # Fallen mossy & snow-dusted log
                self._box((lx, ly + 0.18, lz), (1.85, 0.34, 0.38), (88, 56, 38), rot_y=rot_l)
                self._box((lx + 0.20, ly + 0.36, lz), (0.95, 0.08, 0.30), (232, 242, 250), rot_y=rot_l)
                self._box((lx - 0.45, ly + 0.35, lz), (0.62, 0.07, 0.28), (58, 122, 72), rot_y=rot_l)
                self.data.add_collider(lx, lz, 0.65)
            else:
                # Frost-capped mossy granite boulder
                bsc = float(rng.uniform(0.75, 1.35))
                self._box((lx, ly + 0.32 * bsc, lz), (1.05 * bsc, 0.66 * bsc, 0.92 * bsc), (98, 110, 122), rot_y=rot_l)
                self._box((lx, ly + 0.66 * bsc, lz), (0.86 * bsc, 0.14 * bsc, 0.76 * bsc), (234, 244, 254), rot_y=rot_l)
                self.data.add_collider(lx, lz, 0.56 * bsc)

        # Winter frostbells & snowy bushes across the Taiga floor
        for k in range(28):
            fx = tx + float(rng.uniform(-24.0, 24.0))
            fz = tz + float(rng.uniform(-24.0, 24.0))
            self._add_wildflowers(fx, fz, sc=float(rng.uniform(0.75, 1.30)), variant=3)

        # =====================================================================
        # 6. GOLDEN PRAIRIE (Oregon-Trail wildflower grassland separating Mesa from cooler biomes!)
        # =====================================================================
        prx, prz = PRAIRIE_CENTER
        wx_w, wz_w = prx + 2.5, prz + 2.0
        wy_w = float(sample_terrain_height(wx_w, wz_w))
        wagon_piv = Entity(parent=self._static_parent(wx_w, wz_w, emissive=False), position=(wx_w, wy_w, wz_w), rotation_y=28.0)
        # Wooden wagon bed, 4 spoked wheels & arched canvas Oregon-Trail hoop-top!
        self._box((0.0, 0.72, 0.0), (1.75, 0.42, 3.05), (128, 82, 48), parent=wagon_piv)
        self._box((0.0, 1.05, 0.0), (1.62, 0.28, 2.86), (108, 68, 40), parent=wagon_piv)
        for wx_o in (-0.94, 0.94):
            for wz_o in (-0.98, 0.98):
                self._box((wx_o, 0.48, wz_o), (0.14, 0.92, 0.92), (96, 62, 38), parent=wagon_piv)
                self._box((wx_o, 0.48, wz_o), (0.18, 0.28, 0.28), (156, 134, 96), parent=wagon_piv)
        # Canvas covered hoop-top (tiered blocks for classic rounded Conestoga silhouette)
        self._box((0.0, 1.62, 0.0), (1.72, 0.88, 2.84), (242, 232, 206), parent=wagon_piv)
        self._box((0.0, 2.12, 0.0), (1.42, 0.36, 2.80), (232, 220, 192), parent=wagon_piv)
        self._box((0.0, 2.34, 0.0), (0.96, 0.20, 2.74), (222, 208, 178), parent=wagon_piv)
        # Wooden wagon tongue & supply barrel beside it
        self._box((0.0, 0.56, 2.15), (0.14, 0.14, 1.45), (112, 72, 44), parent=wagon_piv)
        self._box((-1.35, 0.34, 0.45), (0.52, 0.68, 0.52), (138, 88, 52), rot_y=15, parent=wagon_piv)

        # Weathered wooden split-rail trail fence posts framing Pioneer's Rest
        for f_i in range(4):
            fx_f = prx - 8.5 + f_i * 2.4
            fz_f = prz - 9.5 + f_i * 0.6
            fy_f = float(sample_terrain_height(fx_f, fz_f))
            self._box((fx_f, fy_f + 0.42, fz_f), (0.16, 0.84, 0.16), (112, 78, 50))
            if f_i < 3:
                self._box((fx_f + 1.2, fy_f + 0.56, fz_f + 0.3), (2.45, 0.10, 0.10), (124, 88, 58), rot_y=-14)
                self._box((fx_f + 1.2, fy_f + 0.30, fz_f + 0.3), (2.45, 0.10, 0.10), (118, 82, 54), rot_y=-14)

        # Sweeping Oregon-Trail wildflower fields (goldenrod, poppies, lavender lupine, daisies!)
        for k in range(115):
            fx = prx + float(rng.uniform(-44.0, 46.0))
            fz = prz + float(rng.uniform(-38.0, 42.0))
            self._add_wildflowers(fx, fz, sc=float(rng.uniform(0.85, 1.65)), variant=k % 3)

        # Golden tall-grass & sagebrush prairie tufts
        for k in range(68):
            gx_p = prx + float(rng.uniform(-44.0, 46.0))
            gz_p = prz + float(rng.uniform(-38.0, 42.0))
            gy_p = float(sample_terrain_height(gx_p, gz_p))
            if gy_p < float(sample_water_level(gx_p, gz_p)) + 0.14:
                continue
            rot_g = float(rng.uniform(0.0, 180.0))
            gsc = float(rng.uniform(0.80, 1.40))
            g_rgb = (188, 174, 78) if k % 2 == 0 else (146, 166, 74)
            self._box((gx_p, gy_p + 0.18 * gsc, gz_p), (0.56 * gsc, 0.34 * gsc, 0.18 * gsc), g_rgb, rot_y=rot_g)
            self._box((gx_p, gy_p + 0.18 * gsc, gz_p), (0.18 * gsc, 0.36 * gsc, 0.54 * gsc), (168, 162, 72), rot_y=rot_g + 35.0)

        # Scattered wind-swept golden-oak & cottonwood trees dotting the prairie horizon
        for k in range(16):
            tx_p = prx + float(rng.uniform(-40.0, 42.0))
            tz_p = prz + float(rng.uniform(-34.0, 38.0))
            if math.hypot(tx_p - wx_w, tz_p - wz_w) < 7.0 or math.hypot(tx_p - (prx - 4.0), tz_p - (prz - 6.0)) < 6.0:
                continue
            self._add_broadleaf_tree(tx_p, tz_p, sc=float(rng.uniform(0.85, 1.45)), palette_idx=(0 if k % 2 == 0 else 3))

        # =====================================================================
        # 7. DWARVEN MOUNTAINS (Expansive SW Mountain Range ~2x Mesa size!)
        # =====================================================================
        dx, dz = DWARVEN_CENTER
        # 7a. Ironpeak Minehead (carved granite cliff + heavy timber tunnel frame + lanterns)
        mhx, mhz = dx - 8.5, dz - 3.5
        mhy = float(sample_terrain_height(mhx, mhz))
        mh_piv = Entity(parent=self._static_parent(mhx, mhz, emissive=False), position=(mhx, mhy, mhz), rotation_y=36.0)
        mh_u = Entity(parent=self._static_parent(mhx, mhz, emissive=True), position=(mhx, mhy, mhz), rotation_y=36.0)
        # Mountain cliff mound backing the mine portal
        self._box((0.0, 2.3, -1.8), (7.6, 5.2, 4.4), (92, 96, 106), parent=mh_piv)
        self._box((-3.2, 1.8, -0.4), (2.4, 3.8, 2.8), (80, 84, 94), rot_y=12, parent=mh_piv)
        self._box((3.2, 1.8, -0.4), (2.4, 3.8, 2.8), (80, 84, 94), rot_y=-12, parent=mh_piv)
        self._box((0.0, 5.0, -2.0), (5.4, 1.2, 3.4), (112, 116, 126), parent=mh_piv)
        # Heavy oak mine-shaft timber frame
        self._box((-1.55, 1.45, 0.55), (0.42, 2.95, 0.42), (108, 72, 44), parent=mh_piv)
        self._box((1.55, 1.45, 0.55), (0.42, 2.95, 0.42), (108, 72, 44), parent=mh_piv)
        self._box((0.0, 3.02, 0.55), (3.85, 0.44, 0.52), (124, 84, 52), parent=mh_piv)
        # Recessed dark mine tunnel interior
        self._box((0.0, 1.40, 0.30), (2.65, 2.75, 0.45), (18, 16, 22), parent=mh_u, emissive=True)
        # Twin glowing brass mining lanterns hanging on the timber posts
        for side in (-1.55, 1.55):
            self._box((side, 2.35, 0.92), (0.28, 0.34, 0.28), (255, 212, 92), parent=mh_u, emissive=True)
            self._box((side, 2.58, 0.92), (0.34, 0.10, 0.34), (72, 62, 54), parent=mh_piv)

        # 7b. Wooden-Tie & Iron-Rail Minecart Tracks leading out from Ironpeak Minehead
        def _add_rail_track(x0: float, z0: float, x1: float, z1: float, n_ties: int) -> None:
            ang = math.degrees(math.atan2(x1 - x0, z1 - z0))
            length = math.hypot(x1 - x0, z1 - z0)
            seg_len = length / max(1, n_ties)
            for ti in range(n_ties):
                u = (ti + 0.5) / max(1, n_ties)
                rx = x0 + (x1 - x0) * u
                rz = z0 + (z1 - z0) * u
                ry = float(sample_terrain_height(rx, rz))
                tp = Entity(parent=self._static_parent(rx, rz, emissive=False), position=(rx, ry + 0.05, rz), rotation_y=ang)
                # Wooden sleeper tie + twin iron rail segments
                self._box((0.0, 0.0, 0.0), (1.18, 0.07, 0.20), (102, 68, 42), parent=tp)
                self._box((-0.40, 0.06, 0.0), (0.09, 0.07, seg_len + 0.08), (138, 146, 158), parent=tp)
                self._box((0.40, 0.06, 0.0), (0.09, 0.07, seg_len + 0.08), (138, 146, 158), parent=tp)

        _add_rail_track(dx - 6.8, dz - 2.2, dx + 12.5, dz - 7.5, 18)
        _add_rail_track(dx + 2.0, dz - 4.6, dx + 5.8, dz + 7.2, 11)
        _add_rail_track(dx - 6.0, dz - 6.0, dx - 16.5, dz - 16.0, 12)

        # 7c. Blocky Iron Minecarts (loaded with glowing copper/gold/quartz ore chunks!)
        def _add_minecart(mcx: float, mcz: float, rot_deg: float, ore_rgb: tuple[int, int, int]) -> None:
            mcy = float(sample_terrain_height(mcx, mcz))
            mp = Entity(parent=self._static_parent(mcx, mcz, emissive=False), position=(mcx, mcy + 0.10, mcz), rotation_y=rot_deg)
            # Chassis + 4 iron wheels
            self._box((0.0, 0.22, 0.0), (0.94, 0.14, 1.38), (62, 66, 76), parent=mp)
            for wx_m in (-0.46, 0.46):
                for wz_m in (-0.42, 0.42):
                    self._box((wx_m, 0.16, wz_m), (0.12, 0.30, 0.30), (46, 50, 58), parent=mp)
            # Riveted iron tub walls
            self._box((0.0, 0.56, -0.68), (1.06, 0.62, 0.10), (88, 94, 108), parent=mp)
            self._box((0.0, 0.56, 0.68), (1.06, 0.62, 0.10), (88, 94, 108), parent=mp)
            self._box((-0.52, 0.56, 0.0), (0.10, 0.62, 1.44), (78, 84, 96), parent=mp)
            self._box((0.52, 0.56, 0.0), (0.10, 0.62, 1.44), (78, 84, 96), parent=mp)
            # Heaped rock & sparkling ore chunks inside the minecart
            self._box((0.0, 0.62, 0.0), (0.86, 0.42, 1.18), (68, 70, 76), parent=mp)
            self._box((-0.18, 0.88, 0.18), (0.34, 0.26, 0.34), ore_rgb, rot_y=24, parent=mp)
            self._box((0.20, 0.86, -0.20), (0.30, 0.24, 0.32), ore_rgb, rot_y=-18, parent=mp)
            self._box((0.02, 0.92, -0.02), (0.26, 0.22, 0.26), (112, 116, 126), rot_y=40, parent=mp)
            self.data.add_collider(mcx, mcz, 0.82)

        minecart_spots = [
            (dx - 2.2, dz - 3.5, 106.0, (246, 198, 62)),   # Gold-laden cart near Minehead
            (dx + 8.6, dz - 6.4, 106.0, (218, 128, 72)),   # Copper-laden cart in Rail Yard
            (dx + 4.4, dz + 3.2, 18.0, (214, 224, 240)),   # Silver/Quartz cart on north spur
            (dx - 11.8, dz - 11.5, 45.0, (192, 112, 238)), # Amethyst cart on SW spur
            (dx + 16.5, dz + 11.5, -32.0, (246, 198, 62)), # Outpost gold cart toward Mesa pass
        ]
        for mcx, mcz, mrot, mrgb in minecart_spots:
            _add_minecart(mcx, mcz, mrot, mrgb)

        # 7d. Craggy Granite Boulders & Mountain Rocks across the expansive 2x-sized region
        def _add_dwarven_boulder(bx_d: float, bz_d: float, sc: float, rot_deg: float, add_col: bool = False) -> None:
            by_d = float(sample_terrain_height(bx_d, bz_d))
            bp = Entity(parent=self._static_parent(bx_d, bz_d, emissive=False), position=(bx_d, by_d, bz_d), rotation_y=rot_deg)
            c_dark = (82, 86, 96)
            c_mid = (106, 110, 120)
            c_light = (132, 136, 146)
            self._box((0.0, 0.42 * sc, 0.0), (1.35 * sc, 0.88 * sc, 1.18 * sc), c_mid, parent=bp)
            self._box((0.32 * sc, 0.72 * sc, -0.18 * sc), (0.78 * sc, 0.64 * sc, 0.74 * sc), c_light, rot_y=28, parent=bp)
            self._box((-0.38 * sc, 0.30 * sc, 0.28 * sc), (0.70 * sc, 0.56 * sc, 0.66 * sc), c_dark, rot_y=-22, parent=bp)
            if add_col:
                self.data.add_collider(bx_d, bz_d, 0.72 * sc)

        d_spawn = FAST_TRAVEL_SPOTS["dwarven"]
        for k in range(65):
            bx_d = dx + float(rng.uniform(-54.0, 52.0))
            bz_d = dz + float(rng.uniform(-52.0, 50.0))
            if (
                math.hypot(bx_d - mhx, bz_d - mhz) < 7.5
                or math.hypot(bx_d - d_spawn.x, bz_d - d_spawn.z) < 6.5
                or math.hypot(bx_d - dx, bz_d - dz) < 5.5
            ):
                continue
            # Keep boulders clear of the 5 minecarts
            if any(math.hypot(bx_d - mcx, bz_d - mcz) < 3.6 for mcx, mcz, _, _ in minecart_spots):
                continue
            sc = float(rng.uniform(0.85, 2.35))
            _add_dwarven_boulder(bx_d, bz_d, sc=sc, rot_deg=float(rng.uniform(0.0, 180.0)), add_col=(sc >= 1.35))

        # Scattered smaller mountain rocks & ironstone scree clusters
        for k in range(95):
            rx_d = dx + float(rng.uniform(-58.0, 54.0))
            rz_d = dz + float(rng.uniform(-56.0, 54.0))
            if math.hypot(rx_d - mhx, rz_d - mhz) < 5.0:
                continue
            ry_d = float(sample_terrain_height(rx_d, rz_d))
            rsc = float(rng.uniform(0.42, 0.95))
            r_rgb = (96, 100, 110) if k % 3 == 0 else ((122, 116, 110) if k % 3 == 1 else (78, 82, 92))
            self._box((rx_d, ry_d + 0.16 * rsc, rz_d), (0.68 * rsc, 0.36 * rsc, 0.56 * rsc), r_rgb, rot_y=float(rng.uniform(0, 180)))

        # Build all pre-existing world campfires registered in WorldData
        for idx, (fx, fy, fz) in enumerate(self.data.campfires):
            self._add_campfire(fx, fy, fz, phase=idx * 2.1)

        # Build all overworld Ore Deposits (Copper, Silver, Gold, Quartz, Amethyst)
        for dep in self.data.ore_deposits:
            self._ore_visuals.append(OreDepositNodeVisual(dep, parent=self.root))

    def _build_tomb_facade(self) -> None:
        """Build the Petra / Indiana Jones-styled Sunken Sun Tomb entrance carved into Red-Rock Mesa."""
        tx, tz = TOMB_EXTERIOR_CENTER
        ty = float(sample_terrain_height(tx, tz - 1.8)) - 0.12
        piv = Entity(parent=self._static_parent(tx, tz, emissive=False), position=(tx, ty, tz))
        piv_u = Entity(parent=self._static_parent(tx, tz, emissive=True), position=(tx, ty, tz))
        self._tomb_flame_root.position = (tx, ty, tz)

        rock_red = (168, 78, 56)
        sand_dark = (146, 96, 62)
        sand_mid = (188, 128, 78)
        sand_light = (218, 162, 98)
        gold_carved = (242, 192, 62)

        # Red-rock mesa cliff mound backing & framing the carved sandstone facade
        self._box((0.0, 3.6, 2.2), (11.2, 8.2, 5.4), rock_red, parent=piv)
        self._box((-5.2, 2.4, 0.8), (3.4, 5.8, 4.4), (156, 72, 52), rot_y=14, parent=piv)
        self._box((5.2, 2.4, 0.8), (3.4, 5.8, 4.4), (156, 72, 52), rot_y=-14, parent=piv)
        self._box((0.0, 7.6, 2.4), (8.4, 1.4, 4.2), (192, 96, 64), parent=piv)

        # Stepped temple courtyard apron & sandstone stairs leading into the doorway
        self._box((0.0, 0.08, -2.5), (6.6, 0.28, 2.6), sand_dark, parent=piv)
        self._box((0.0, 0.26, -1.7), (5.2, 0.26, 1.4), sand_mid, parent=piv)

        # Monumental carved facade flanking walls + 4 fluted sandstone pillars
        self._box((-2.9, 2.6, -0.6), (2.4, 5.2, 1.4), sand_mid, parent=piv)
        self._box((2.9, 2.6, -0.6), (2.4, 5.2, 1.4), sand_mid, parent=piv)
        for px in (-3.6, -1.7, 1.7, 3.6):
            self._box((px, 0.42, -1.35), (0.86, 0.56, 0.86), sand_dark, parent=piv)
            self._box((px, 2.65, -1.35), (0.62, 4.1, 0.62), sand_light, parent=piv)
            self._box((px, 4.82, -1.35), (0.92, 0.42, 0.92), sand_dark, parent=piv)

        # Tiered ziggurat lintel & Indiana Jones carved golden Sun-Disk frieze
        self._box((0.0, 5.15, -1.1), (8.6, 0.72, 1.8), sand_dark, parent=piv)
        self._box((0.0, 5.85, -0.95), (6.8, 0.78, 1.6), sand_mid, parent=piv)
        self._box((0.0, 6.55, -0.85), (4.6, 0.72, 1.4), sand_light, parent=piv)
        # Golden Sun-Disk emblem above the portal
        self._box((0.0, 5.85, -1.80), (1.35, 1.35, 0.22), gold_carved, rot_z=45, parent=piv_u, emissive=True)
        self._box((0.0, 5.85, -1.86), (0.64, 0.64, 0.24), sand_dark, parent=piv)
        self._box((0.0, 5.85, -1.90), (0.34, 0.34, 0.26), (255, 234, 128), parent=piv_u, emissive=True)

        # Deep shadowed temple doorway & faint warm interior torchlight beckoning from within
        self._box((0.0, 2.20, -0.78), (2.5, 4.0, 0.50), (18, 12, 14), parent=piv_u, emissive=True)
        self._box((0.0, 1.85, -0.52), (1.7, 2.8, 0.16), (92, 46, 22), parent=piv_u, emissive=True)

        # Twin stone entrance braziers with flickering fire
        for idx, bx in enumerate((-2.35, 2.35)):
            self._box((bx, 0.62, -2.35), (0.86, 1.18, 0.86), sand_dark, parent=piv)
            self._box((bx, 1.32, -2.35), (1.06, 0.24, 1.06), (78, 60, 48), parent=piv)
            outer = self._box((bx, 1.72, -2.35), (0.42, 0.56, 0.42), (255, 138, 36), parent=self._tomb_flame_root, emissive=True)
            inner = self._box((bx, 1.78, -2.35), (0.24, 0.36, 0.24), (255, 232, 124), parent=self._tomb_flame_root, emissive=True)
            self._tomb_flames.append((outer, inner, idx * 2.1))

    def _build_ambient_effects(self) -> None:
        # Sculpted multi-puff cumulus cloud fleet drifting across the expansive sky!
        rng = np.random.default_rng(77)
        for idx in range(18):
            cx = float(rng.uniform(-115.0, 115.0))
            cz = float(rng.uniform(-75.0, 125.0))
            cy = float(rng.uniform(17.5, 25.0))
            sc = float(rng.uniform(0.95, 1.85))
            spd = 0.35 + (idx % 5) * 0.08
            self._add_cumulus_cloud(cx, cy, cz, sc=sc, speed=spd, seed_i=idx)

        # Drifting blocky snowflakes (local offset around player, reused across both Alpine & Taiga!)
        for _ in range(36):
            ox = float(rng.uniform(-24.0, 24.0))
            oz = float(rng.uniform(-24.0, 24.0))
            ph = float(rng.uniform(0.0, 10.0))
            fl = Entity(
                parent=self._snow_root,
                model="cube",
                position=(ox, 6.0, oz),
                scale=0.11,
                color=color.rgba32(235, 246, 255, 220),
                shader=unlit_shader,
                unlit=True,
            )
            self._snowflakes.append((fl, ox, oz, ph))

    def update(
        self,
        dt: float,
        time_s: float,
        sky: SkyState | None = None,
        mining_session: MiningSession | None = None,
        player_pos: tuple[float, float] = (0.0, 0.0),
    ) -> None:
        px, pz = player_pos
        prop_r2 = CHUNK_VIEW_RADIUS * CHUNK_VIEW_RADIUS
        terr_r2 = TERRAIN_VIEW_RADIUS * TERRAIN_VIEW_RADIUS

        # 1. Stream active biome/region chunks at ~10Hz or when player moves >1 unit (saves CPU!)
        self._cull_accum += dt
        moved2 = (px - self._last_cull_pos[0]) ** 2 + (pz - self._last_cull_pos[1]) ** 2
        if self._cull_accum >= 0.10 or moved2 >= 1.0:
            self._cull_accum = 0.0
            self._last_cull_pos = (px, pz)
            for ent, cx, cz in self._terrain_chunks:
                _set_enabled(ent, ((cx - px) ** 2 + (cz - pz) ** 2) <= terr_r2)
            for ent, cx, cz in self._water_chunks:
                _set_enabled(ent, ((cx - px) ** 2 + (cz - pz) ** 2) <= terr_r2)
            for chunk_root, _, _, cx, cz in self._prop_chunks.values():
                _set_enabled(chunk_root, ((cx - px) ** 2 + (cz - pz) ** 2) <= prop_r2)
            for camp_root, cx, cz in self._player_camp_roots:
                _set_enabled(camp_root, ((cx - px) ** 2 + (cz - pz) ** 2) <= (74.0 * 74.0))

        wy_off = math.sin(time_s * 1.9) * 0.025
        for ent, _, _ in self._water_chunks:
            if ent.enabled:
                ent.y = wy_off

        # 2. Cull & animate Tomb exterior braziers
        tomb_near = ((TOMB_EXTERIOR_CENTER[0] - px) ** 2 + (TOMB_EXTERIOR_CENTER[1] - pz) ** 2) <= prop_r2
        _set_enabled(self._tomb_flame_root, tomb_near)
        if tomb_near:
            for outer_f, inner_f, ph in self._tomb_flames:
                f1 = 0.86 + 0.22 * math.sin(time_s * 10.2 + ph)
                f2 = 0.84 + 0.24 * math.cos(time_s * 12.8 + ph)
                outer_f.scale_y = 0.56 * f1
                outer_f.rotation_y = time_s * 60.0 + ph * 18.0
                inner_f.scale_y = 0.36 * f2
                inner_f.rotation_y = -time_s * 82.0

        # 3. Cull & sync Ore Deposits
        strike_dep = (
            mining_session.target_deposit
            if (mining_session is not None and mining_session.state == MiningSession.STRIKE)
            else None
        )
        for ovis in self._ore_visuals:
            dep = ovis.deposit
            near = ((dep.x - px) ** 2 + (dep.z - pz) ** 2) <= prop_r2
            _set_enabled(ovis.root, near)
            if near:
                ovis.sync(time_s, is_striking_target=(dep is strike_dep))

        # 4. Cull & animate Campfires
        for piv, outer_f, inner_f, embers, (fx, _, fz), ph in self._campfire_fx:
            near = ((fx - px) ** 2 + (fz - pz) ** 2) <= prop_r2
            _set_enabled(piv, near)
            if not near:
                continue
            f1 = 0.88 + 0.18 * math.sin(time_s * 9.5 + ph)
            f2 = 0.88 + 0.22 * math.cos(time_s * 12.2 + ph)
            outer_f.scale_y = 0.52 * f1
            outer_f.y = 0.26 * f1 + 0.12
            outer_f.rotation_y = time_s * 55.0
            inner_f.scale_y = 0.40 * f2
            inner_f.y = 0.35 * f2 + 0.24
            inner_f.rotation_y = -time_s * 80.0
            for i, emb in enumerate(embers):
                cyc = (time_s * 0.72 + i * 0.33 + ph) % 1.0
                emb.position = (
                    0.22 * math.sin(time_s * 3.1 + i * 2.1),
                    0.75 + cyc * 1.35,
                    0.22 * math.cos(time_s * 2.7 + i * 1.8),
                )

        # 5. Drift batched cumulus clouds (only re-tint when sky phase actually changes!)
        phase = sky.phase_name if sky is not None else "DEFAULT"
        tint_dirty = phase != self._last_cloud_phase
        if tint_dirty:
            self._last_cloud_phase = phase
            if phase in ("SUNSET", "DAWN"):
                top_c = color.rgba32(255, 212, 168, 232)
                bot_c = color.rgba32(176, 108, 134, 224)
            elif phase == "NIGHT":
                top_c = color.rgba32(118, 136, 178, 200)
                bot_c = color.rgba32(58, 70, 108, 192)
            else:
                top_c = color.rgba32(252, 252, 255, 236)
                bot_c = color.rgba32(198, 214, 234, 226)

        for cl, spd, up_batch, under_batch in self._clouds:
            cl.x += spd * dt
            if cl.x > 130.0:
                cl.x = -130.0
            _set_enabled(cl, ((cl.x - px) ** 2 + (cl.z - pz) ** 2) <= (125.0 * 125.0))
            if tint_dirty:
                up_batch.color = top_c
                under_batch.color = bot_c

        # 6. Enable & animate Snowflakes ONLY when in snowy biomes (Alpine Peaks or Boreal Taiga!)
        _, _, wa_p, wt_p, _, _ = biome_weights(px, pz)
        in_snow = (float(wa_p) + float(wt_p)) > 0.35
        _set_enabled(self._snow_root, in_snow)
        if in_snow:
            self._snow_root.position = (px, 0.0, pz)
            for fl, ox, oz, ph in self._snowflakes:
                fall = (time_s * 0.28 + ph) % 1.0
                fl.position = (
                    ox + math.sin(time_s * 1.4 + ph) * 0.7,
                    10.5 * (1.0 - fall) - 0.5,
                    oz + math.cos(time_s * 1.1 + ph) * 0.6,
                )
