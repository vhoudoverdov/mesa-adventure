"""GPU-accelerated Ursina 3D expansive multi-biome world builder:
- Single-draw-call smooth-shaded terrain & water
- Sculpted multi-puff cumulus clouds tinted dynamically by time of day
- Diverse multi-color, multi-size trees, broadleaf canopies, blooming saguaro cacti & wildflowers
- Interactive 3D player-pitched Explorer Camps (A-frame tent, lantern, animated campfire, sitting log)
"""
from __future__ import annotations

import gc
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import zlib

import numpy as np
from ui.world_plate import PlateGroup
from ursina import Entity, Mesh, Texture, Vec2, Vec3, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world import farshore_data as farshore
from world.farshore_props import populate_farshore
from world.transitional_props import populate_transitional_sub_biomes
from world.cemetery_data import cemetery_blend
from world.cemetery_props import CemeteryGateVisual, build_cemetery

from world.atmosphere import SkyState
from world.season_palette import (
    SNOW_CATCH_ALPHA,
    Foliage,
    ground_snow,
    look_of,
    recolour_ground,
    recolour_props,
    seasonless_weight,
    tint_ground,
)
from world.terrain_shader import terrain_detail_shader, water_detail_shader
from world.bottle_props import add_bottle
from core.frontier_outposts_site import OUTPOST_SITES, in_outpost_clearing, local_to_world
from core.inn_stations_site import in_clearing as in_backyard_clearing
from core.pond_site import in_clearing as in_pond_clearing
from core.garden_plot import BED_HALF_X, BED_HALF_Z, BED_SITES, COMPOST_POS
from world.daily_forage_visuals import DailyForageVisuals
from world.fish_pond_visuals import FishPondVisual
from world.frontier_outposts_visuals import FrontierOutpostsVisual
from world.host_stronghold_visuals import HostStrongholdsVisual
from world.inn_stations_visuals import InnStationsVisual
from world.mailbox_visuals import MailboxVisuals
from world.garden_fence import in_clearing as in_garden_clearing
from world.garden_plot_visuals import CompostBinVisual, GardenBedVisual, GardenFenceVisual
from world.castle_growth import CastleGrowthVisual
from world.castle_garden import emit_castle_garden, garden_fountains, in_garden_footprint
from world.door_props import emit_planked_door
from world.mushroom_props import emit_giant_toadstool, emit_small_mushroom, giant_shape, has_young
from world.fountain_props import FountainWater, animate_fountain_water, emit_fountain_stone, spawn_fountain_water
from world.fog_gate import get_monolith_glyph_texture, get_swirling_fog_texture, swirling_fog_uv_offset
from world.mesh_utils import (
    _bulk_destroy_subtree_entities,
    batch_static_bucket,
    extract_bucket_packed_buffer,
    flush_panda_state_caches,
    make_packed_geom_node,
    pack_vertex_arrays,
    prune_scene_entities,
    release_static_mesh_buffers,
)
from world.tomb_exteriors import (
    emit_astral_realm_exterior,
    emit_echoing_caverns_exterior,
    emit_forsaken_chapel_exterior,
    emit_valor_exterior,
    emit_ossuary_exterior,
    emit_shattered_keep_exterior,
    emit_smugglers_grotto_exterior,
    emit_sun_tomb_exterior,
)
from assets.professions.herbalism_visuals import HerbNodeVisual
from assets.professions.mining import MiningSession
from assets.professions.mining_visuals import OreDepositNodeVisual
from world.overworld_data import (
    ALPINE_CENTER,
    HERMIT_CABIN_CENTER,
    STAR_SANCTUM_CENTER,
    YETI_LAIR_CENTER,
    BADLANDS_CENTER,
    BELL_SHRINE_EXTERIOR_CENTER,
    CALDERA_CENTER,
    CINDERSTEAD_CENTER,
    CINDERSTEAD_CISTERN_CENTER,
    CINDERSTEAD_OUTSKIRTS_CENTER,
    CINDERSTEAD_RUIN_SPECS,
    CINDER_RITUAL_POS,
    CAVERNS_EXTERIOR_CENTER,
    CAVERNS_EXTERIOR_ROT,
    CASTLE_EXTERIOR_CENTER,
    CHAPEL_EXTERIOR_CENTER,
    VALOR_EXTERIOR_CENTER,
    VALOR_EXTERIOR_ROT,
    CROWNWATCH_CENTER,
    DARK_FOREST_CENTER,
    FAIRE_CENTER,
    COAST_CENTER,
    DWARVEN_CENTER,
    FAST_TRAVEL_SPOTS,
    FEN_CENTER,
    FEN_STILT_HOUSE_CENTER,
    FEN_WITCH_CLEARING_CENTER,
    GROTTO_EXTERIOR_CENTER,
    GROTTO_EXTERIOR_ROT,
    HOLLOW_CENTER,
    KEEP_EXTERIOR_CENTER,
    OSSUARY_EXTERIOR_CENTER,
    PRAIRIE_CENTER,
    ASTRAL_PORTAL_CENTER,
    TAIGA_CENTER,
    TAVERN_EXTERIOR_CENTER,
    TOMB_EXTERIOR_CENTER,
    ARCH_CENTER,
    ARCH_ROT_Y,
    ARCH_PIER_OFFSET,
    arch_pier_world_positions,
    VALLEY_CENTER,
    WATER_LEVEL_ALPINE,
    WATER_LEVEL_COAST,
    WATER_LEVEL_FEN,
    WATER_LEVEL_MESA,
    WATER_LEVEL_TAIGA,
    WATER_LEVEL_VALLEY,
    WorldData,
    biome_weight_map,
    biome_weights,
    dominant_biome,
    sample_terrain_height,
    sample_water_level,
)
from core.diagnostics import note_swallowed


CHUNK_SIZE = 34.0
NPC_SPAWN_RANGE = 64.0      # overworld NPC rigs are built inside this radius...
NPC_DESPAWN_RANGE = 90.0    # ...and destroyed beyond this one (hysteresis stops pop-in/out flicker)
NPC_STREAM_PERIOD = 0.5     # seconds between streaming passes
CHUNK_VIEW_RADIUS = 72.0
TERRAIN_VIEW_RADIUS = 96.0
# Isometric-only camera: tighter active radii (scaled by 1/zoom when zoomed out; capped at loaded chunk radii).
ISO_CHUNK_VIEW_RADIUS = 50.0
ISO_TERRAIN_VIEW_RADIUS = 72.0
# True streaming build/unload hysteresis radii (destroy distant chunks to cut runtime RAM & GPU VBOs).
TERRAIN_LOAD_RADIUS = 104.0
TERRAIN_UNLOAD_RADIUS = 144.0
PROP_LOAD_RADIUS = 72.0
PROP_UNLOAD_RADIUS = 108.0
_TERRAIN_GRID_DIV = 6
_TERRAIN_GRID_SPAN = 468.0 / _TERRAIN_GRID_DIV
# The Far Shore has its own small chunk grid; its column indices start at `_FAR_KEY` to stay distinct.
_FAR_KEY = 100
_FAR_GRID_DIV = 6
_FAR_GRID_SPAN = 2.0 * farshore.HALF / _FAR_GRID_DIV
_FAR_GRID_COLS = round((farshore.X_MAX - farshore.X_MIN) / _FAR_GRID_SPAN)


def _terrain_chunk_bounds(cx_i: int, cz_i: int) -> tuple[float, float, float]:
    """`(x0, z0, span)` of the terrain/water chunk at grid key `(cx_i, cz_i)`."""
    if cx_i >= _FAR_KEY:
        return farshore.X_MIN + (cx_i - _FAR_KEY) * _FAR_GRID_SPAN, farshore.Z_MIN + cz_i * _FAR_GRID_SPAN, _FAR_GRID_SPAN
    return -234.0 + cx_i * _TERRAIN_GRID_SPAN, -234.0 + cz_i * _TERRAIN_GRID_SPAN, _TERRAIN_GRID_SPAN


def _ground_patch_weight(x: np.ndarray, z: np.ndarray, bias: float = 0.0) -> np.ndarray:
    """0..1 mix between a biome's two ground materials at world `(x, z)`, eased over ~2 terrain cells.

    A positive `bias` grows the patches of the second material, a negative one shrinks them.
    """
    n = 0.50 + bias + 0.30 * np.sin(x * 0.21 + 0.4) * np.cos(z * 0.19 - 0.3) + 0.20 * np.sin(x * 0.47 - z * 0.41)
    t = np.clip((n - 0.30) / 0.40, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _cliff_weight(y_pad: np.ndarray, step: float) -> np.ndarray:
    """0..1 cliff-rock weight per grid vertex, from heights padded by one vertex on every side.

    Each vertex averages its four surrounding cells, so rock colour fades into the ground instead of
    switching triangle by triangle. The padding makes neighbouring chunks agree along their shared edge.
    """
    dx = y_pad[:, 1:] - y_pad[:, :-1]
    dz = y_pad[1:, :] - y_pad[:-1, :]
    sx = (dx[:-1, :] + dx[1:, :]) / (2.0 * step)
    sz = (dz[:, :-1] + dz[:, 1:]) / (2.0 * step)
    ny = 1.0 / np.sqrt(1.0 + sx * sx + sz * sz)
    cell = np.clip((0.78 - ny) / 0.12, 0.0, 1.0)
    vert = 0.25 * (cell[:-1, :-1] + cell[:-1, 1:] + cell[1:, :-1] + cell[1:, 1:])
    # Averaging halves a one-cell-wide ledge, so boost it back to near full rock colour.
    return np.clip(vert * 1.5, 0.0, 1.0)


def _terrain_vertex_normals(y_pad: np.ndarray, step: float) -> np.ndarray:
    """Smooth unit normal per grid vertex, from heights padded by one vertex on every side.

    Lighting then fades across facets instead of switching triangle by triangle, and the padding
    makes neighbouring chunks agree along their shared edge.
    """
    sx = (y_pad[1:-1, 2:] - y_pad[1:-1, :-2]) / (2.0 * step)
    sz = (y_pad[2:, 1:-1] - y_pad[:-2, 1:-1]) / (2.0 * step)
    n = np.stack([-sx, np.ones_like(sx), -sz], axis=-1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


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


_UNIT_CONE_CACHE: dict[int, str] = {}
_UNIT_ELLIPSOID_CACHE: dict[tuple[int, int], str] = {}


def _unit_cone_model(sides: int = 7) -> str | Mesh:
    """Return a cached unit-scale (radius=1, height=1) registered model name for low-poly cones."""
    cached = _UNIT_CONE_CACHE.get(sides)
    if cached is not None:
        return cached
    try:
        from ursina import application, mesh_importer

        if getattr(application, "base", None) is not None:
            name = f"_mesa_unit_cone_{sides}"
            m = _flat_cone_mesh(sides=sides, radius=1.0, height=1.0)
            m.name = name
            mesh_importer.imported_meshes[name] = m
            _UNIT_CONE_CACHE[sides] = name
            return name
    except Exception:
        note_swallowed()
    return _flat_cone_mesh(sides=sides, radius=1.0, height=1.0)


_GRASS_BLADE_NAME = "_mesa_unit_grass_blade"


def _unit_grass_blade_model() -> str | Mesh:
    """A tapered blade (width 1, height 1) that bends toward +z, as three flat triangles."""
    from ursina import application, mesh_importer

    mesh = Mesh(
        vertices=[(-0.5, 0.0, 0.0), (0.5, 0.0, 0.0), (-0.32, 0.64, 0.16), (0.32, 0.64, 0.16), (0.0, 0.96, 0.52)],
        triangles=[(0, 1, 3), (0, 3, 2), (2, 3, 4)],
    )
    if getattr(application, "base", None) is None:
        return mesh
    if _GRASS_BLADE_NAME not in mesh_importer.imported_meshes:
        mesh.name = _GRASS_BLADE_NAME
        mesh_importer.imported_meshes[_GRASS_BLADE_NAME] = mesh
    return _GRASS_BLADE_NAME


def _unit_ellipsoid_model(segs: int = 8, rings: int = 4) -> str | Mesh:
    """Return a cached unit-scale (rx=1, ry=1, rz=1) registered model name for low-poly ellipsoids."""
    key = (segs, rings)
    cached = _UNIT_ELLIPSOID_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        from ursina import application, mesh_importer

        if getattr(application, "base", None) is not None:
            name = f"_mesa_unit_ellipsoid_{segs}_{rings}"
            m = _faceted_ellipsoid_mesh(1.0, 1.0, 1.0, segs=segs, rings=rings)
            m.name = name
            mesh_importer.imported_meshes[name] = m
            _UNIT_ELLIPSOID_CACHE[key] = name
            return name
    except Exception:
        note_swallowed()
    return _faceted_ellipsoid_mesh(1.0, 1.0, 1.0, segs=segs, rings=rings)


def _batch_static_bucket(bucket: Entity, emissive: bool = False, lit_shader=None) -> None:
    """Combine all static child props in a spatial chunk into 1 single GPU draw call with flat normals."""
    batch_static_bucket(bucket, emissive=emissive, lit_shader=lit_shader)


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

# Foliage colours the season recolour recognises (`world/season_palette.py`): broadleaf crowns drop in winter.
_DECIDUOUS_RGB = tuple(
    rgb
    for main_c, hi_c in _BROADLEAF_PALETTES
    for rgb in (main_c, hi_c, (max(0, main_c[0] - 24), max(0, main_c[1] - 22), max(0, main_c[2] - 18)))
)
# Big round-crowned trees keep their leaves in winter but turn in autumn: (dark, mid, bright)
_WOODLAND_LEAVES = ((24, 108, 42), (36, 138, 52), (52, 162, 62))
_HOLLOW_TREE_LEAVES = ((34, 138, 52), (50, 164, 64))
_VILLAGE_LEAVES = ((28, 112, 44), (40, 142, 54), (56, 166, 64))  # near-identical greens, told apart in autumn
_EVERGREEN_RGB = tuple(rgb for pair in _PINE_PALETTES for rgb in pair) + _WOODLAND_LEAVES + _VILLAGE_LEAVES + _HOLLOW_TREE_LEAVES

_EVERGREEN_TOP_RGB = tuple(pair[1] for pair in _PINE_PALETTES)
_WINTER_WOOD = ((111, 73, 47), (85, 53, 33))
_DRY_GRASS_RGB = ((222, 196, 124), (198, 168, 102))
_CACTUS_SNOW = (233, 241, 251)  # marker colour: snow clumps on cacti, only shown in winter
# Wildflower and sunflower parts, gone for the winter
_TENDER_RGB = ((54, 142, 72), (252, 218, 78), (184, 138, 250), (248, 118, 132), (116, 224, 248), (74, 136, 56), (252, 212, 46), (96, 58, 31))
_FEN_CANOPY = ((50, 102, 64), (58, 114, 72), (68, 128, 78), (76, 138, 84))
_FEN_MOSS = (96, 152, 88)
_FEN_LILY = (62, 148, 76)
_FEN_REED = (64, 128, 62)
_SEASON_FOLIAGE = Foliage(
    _DECIDUOUS_RGB,
    _EVERGREEN_RGB,
    _EVERGREEN_TOP_RGB,
    _WINTER_WOOD + (_CACTUS_SNOW,),
    _TENDER_RGB,
    dry_grass=_DRY_GRASS_RGB,
    woodland=_WOODLAND_LEAVES + _HOLLOW_TREE_LEAVES,
    village=_VILLAGE_LEAVES,
    marsh=_FEN_CANOPY + (_FEN_MOSS, _FEN_LILY),
    reeds=(_FEN_REED,),
)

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


def _get_astral_fog_texture(size: int = 64) -> Texture:
    """Build and cache a seamless tileable purple-and-gold swirling nebula fog texture for the Astral Realm gate."""
    return get_swirling_fog_texture(
        "astral_purple_gold",
        trough_rgb=(92.0, 32.0, 158.0),
        body_rgb=(184.0, 88.0, 236.0),
        crest_rgb=(254.0, 236.0, 92.0),
        alpha_min=188.0,
        alpha_span=64.0,
        size=size,
    )


class _SkipStaticSentinel:
    """Zero-cost stand-in parent returned by `_static_parent` when persistent prop chunks hit on disk."""

    __slots__ = ("position", "rotation", "scale", "color", "enabled", "shader", "unlit", "double_sided")
    _is_skip_static = True
    children: tuple = ()

    def __init__(self) -> None:
        self.position = (0.0, 0.0, 0.0)
        self.rotation = (0.0, 0.0, 0.0)
        self.scale = (1.0, 1.0, 1.0)
        self.color = None
        self.enabled = True
        self.shader = None
        self.unlit = False
        self.double_sided = False


_SKIP_STATIC = _SkipStaticSentinel()

_PROP_CACHE_SOURCES: tuple[str, ...] = (
    "overworld_scene.py",
    "overworld_data.py",
    "tomb_exteriors.py",
    "castle_garden.py",
    "fort_fields.py",
    "garden_fence.py",
    "../core/frontier_outposts_site.py",
    "../core/inn_stations_site.py",
    "../core/pond_site.py",
    "fountain_props.py",
    "door_props.py",
    "cemetery_data.py",
    "cemetery_props.py",
    "bottle_props.py",
    "mushroom_props.py",
    "mesh_utils.py",
    "shop_sites.py",
    "farshore_data.py",
    "farshore_props.py",
    "flats_data.py",
    "flats_props.py",
    "hearthwind_props.py",
    "jungle_props.py",
    "transitional_props.py",
)


def _prop_chunk_cache_digest(seed: int | None) -> str:
    """Compute a content-addressed SHA-256 digest over all overworld static-prop builder modules + seed."""
    world_dir = Path(__file__).resolve().parent
    h = hashlib.sha256(f"prop_chunks_v2|seed={seed!r}\n".encode("utf-8"))
    for rel in _PROP_CACHE_SOURCES:
        p = world_dir / rel
        if p.is_file():
            h.update(rel.encode("utf-8"))
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


class WorldScene:
    """Constructs and animates the expansive Ursina 3D world backed by WorldData."""

    def __init__(self, world_data: WorldData, initial_pos: tuple[float, float] = (0.0, 0.0)) -> None:
        """Set up terrain and prop streaming, clouds, fixtures and effects, from the prop cache when it is current."""
        self.data = world_data
        self.root = Entity()
        self._skip_static_props: bool = False
        self._outpost_scatter_sink: Entity | None = None
        self.look: str = "spring"  # season the baked scene is drawn in
        self._stale_props: set[tuple[int, int]] = set()
        self._stale_terrain: set[tuple[int, int]] = set()
        self._temp_cache_dir: tempfile.TemporaryDirectory[str] | None = None
        self._cache_dir_path, cache_hit_manifest = self._resolve_prop_cache_dir()

        # True spatial chunk streaming for terrain, water, and static props (build nearby, destroy when distant!)
        self._terrain_grid_meta: list[tuple[int, int, float, float]] = [
            (
                cx_i,
                cz_i,
                -234.0 + (cx_i + 0.5) * _TERRAIN_GRID_SPAN,
                -234.0 + (cz_i + 0.5) * _TERRAIN_GRID_SPAN,
            )
            for cz_i in range(_TERRAIN_GRID_DIV)
            for cx_i in range(_TERRAIN_GRID_DIV)
        ]
        for cz_i in range(_FAR_GRID_DIV):
            for cx_i in range(_FAR_KEY, _FAR_KEY + _FAR_GRID_COLS):
                x0, z0, span = _terrain_chunk_bounds(cx_i, cz_i)
                self._terrain_grid_meta.append((cx_i, cz_i, x0 + 0.5 * span, z0 + 0.5 * span))
        self._terrain_chunks: dict[tuple[int, int], tuple[Entity, float, float]] = {}
        self._water_chunks: dict[tuple[int, int], tuple[Entity, float, float]] = {}
        self._dry_water_chunks: set[tuple[int, int]] = set()
        # The Drowning Flats' water: laid out at high tide and moved up and down as one sheet by `update`
        self._tide_chunks: dict[tuple[int, int], tuple[Entity, float, float]] = {}
        self._tideless_chunks: set[tuple[int, int]] = set()
        self._prop_chunks: dict[tuple[int, int], tuple[Entity, Entity, Entity, float, float]] = {}
        self._prop_chunk_meta: dict[tuple[int, int], tuple[float, float, str, int, int, int]] = {}
        self._loaded_prop_chunks: dict[tuple[int, int], tuple[Entity, float, float]] = {}
        # Per-chunk buckets for ground-surface props (roads, plazas) batched with the soft-tonal ground shader
        self._ground_buckets: dict[tuple[int, int], Entity] = {}

        self._stream_terrain_and_water(initial_pos[0], initial_pos[1], immediate=True)

        self._campfire_fx: list[tuple[Entity, Entity, Entity, list[Entity], tuple[float, float, float], float]] = []
        self._dark_forest_night_lanterns: list[Entity] = []
        self._last_df_night: bool | None = None
        # Each batched cumulus cloud stores (pivot_entity, drift_speed, upper_batch, under_batch)
        self._clouds: list[tuple[Entity, float, Entity, Entity]] = []
        self._last_cloud_phase: str | None = None
        self._snow_root = Entity(parent=self.root, enabled=False)
        self._snowflakes: list[tuple[Entity, float, float, float]] = []
        self._player_camp_roots: list[tuple[Entity, float, float]] = []
        self._player_camp_records: list[tuple[Entity, float, float, Entity, float, float, object, object]] = []
        self._ore_visuals: list[OreDepositNodeVisual] = []
        self._herb_visuals: list[HerbNodeVisual] = [
            HerbNodeVisual(hn, parent=self.root) for hn in self.data.herb_nodes
        ]
        self._garden_beds: list[GardenBedVisual] = [
            GardenBedVisual(
                x,
                max(float(sample_terrain_height(x + sx, z + sz)) for sx in (-BED_HALF_X, BED_HALF_X) for sz in (-BED_HALF_Z, BED_HALF_Z)),
                z,
                parent=self.root,
            )
            for x, z in BED_SITES[:1]
        ]
        self.garden_fence = GardenFenceVisual(self.root, sample_terrain_height, self.data.garden_gate_open)
        cbx, cbz = COMPOST_POS
        self.compost_bin = CompostBinVisual(cbx, float(sample_terrain_height(cbx, cbz)), cbz, parent=self.root)
        self.fish_pond = FishPondVisual(self.root, sample_terrain_height)
        self.inn_stations = InnStationsVisual(self.root, sample_terrain_height)
        self.mailboxes = MailboxVisuals(self.root, sample_terrain_height)
        self.daily_forage_vis = DailyForageVisuals(self.root, sample_terrain_height)
        self.frontier_outposts = FrontierOutpostsVisual(self.root, sample_terrain_height, self.data.fort_fields)
        self.strongholds = HostStrongholdsVisual(self.root, sample_terrain_height)
        cas_x, cas_z = CASTLE_EXTERIOR_CENTER
        self.castle_growth = CastleGrowthVisual(self.root, cas_x, float(sample_terrain_height(cas_x, cas_z)), cas_z)
        self._npc_ui_root = PlateGroup(parent=camera.ui)
        # Overworld NPC rigs are spawned lazily by proximity (`_update_overworld_npc_visuals`): built when the player
        # comes within NPC_SPAWN_RANGE and destroyed beyond NPC_DESPAWN_RANGE, so a populated world costs memory only
        # near the player. Keyed by npc_id; a moved NPC (the travelling jester) is rebuilt at its new spot.
        self._overworld_npc_visuals: list[TownsfolkVisual] = []
        self._ow_npc_by_id: dict[str, TownsfolkVisual] = {}
        self._ow_npc_accum: float = NPC_STREAM_PERIOD  # force a pass on the first frame
        self._tomb_flame_root = Entity(parent=self.root)
        self._tomb_flames: list[tuple[Entity, Entity, float]] = []
        self._fountains: list[tuple[FountainWater, float, float]] = []  # (water rig, world x, world z)
        self._astral_portal_root = Entity(parent=self.root)
        self._astral_fog_sheets: list[Entity] = []
        self._astral_vortex_motes: list[tuple[Entity, float, float]] = []
        self._astral_monoliths: list[tuple[Entity, float, float, float, list[tuple[Entity, float, float]]]] = []
        self._cinder_portal_root = Entity(parent=self.root)
        self._cinder_portal_stones: list[tuple[Entity, float, float, float, float, tuple[float, float, float], tuple[float, float, float]]] = []
        self._crystal_ball_swirls: list[tuple[Entity, float, float, float]] = []
        self._cull_accum: float = 1.0
        self._last_cull_pos: tuple[float, float] = (9999.0, 9999.0)
        self._in_snow_cached: bool = False
        self._visible_ores: list[OreDepositNodeVisual] = []

        if cache_hit_manifest is not None:
            self._populate_props_from_persistent_cache(initial_pos, cache_hit_manifest)
        else:
            colliders_before = len(self.data.colliders)
            self._outpost_scatter_sink = Entity(enabled=False)
            self._populate_props()
            _bulk_destroy_subtree_entities([self._outpost_scatter_sink], recursive=True)
            self._outpost_scatter_sink = None
            for col in list(self.data.colliders[colliders_before:]):
                if in_outpost_clearing(col.x, col.z):
                    self.data.remove_collider(col)
            self._build_fort_grove_trees()
            added_colliders = [
                [float(c.x), float(c.z), float(c.radius)]
                for c in self.data.colliders[colliders_before:]
            ]
            self._bake_static_chunks(initial_pos, static_colliders=added_colliders)
            self._build_dynamic_overworld_fx()
        self.cemetery_gate = CemeteryGateVisual(self.root, self.data.cemetery_gate_open)
        self._build_ambient_effects()

    def set_season(self, season: str, *, immediate: bool = False) -> None:
        """Repaint loaded chunks for `season`, one per frame unless `immediate`."""
        look = look_of(season)
        if look == self.look:
            return
        self.look = look
        self._stale_props = set(self._loaded_prop_chunks)
        self._stale_terrain = set(self._terrain_chunks)
        while immediate and self._refresh_stale_chunk():
            pass

    def _refresh_stale_chunk(self) -> bool:
        """Rebuild one chunk left over from the previous season; False once none remain."""
        if self._stale_props:
            key = self._stale_props.pop()
            old = self._loaded_prop_chunks.pop(key, None)
            if old is not None:
                self._load_prop_chunk(key)
                _set_enabled(self._loaded_prop_chunks[key][0], old[0].enabled)
                destroy(old[0])
            return True
        if self._stale_terrain:
            key = self._stale_terrain.pop()
            old = self._terrain_chunks.get(key)
            if old is not None:
                self._terrain_chunks[key] = self._build_single_terrain_chunk(*key)
                _set_enabled(self._terrain_chunks[key][0], old[0].enabled)
                destroy(old[0])
            if not self._stale_terrain:
                flush_panda_state_caches()
            return True
        return False

    def _resolve_prop_cache_dir(self) -> tuple[str, dict | None]:
        """Locate or create a content-addressed `~/.mesa-adventure/cache/prop_chunks_<hash>` directory."""
        digest = _prop_chunk_cache_digest(getattr(self.data, "seed", None))
        try:
            base_cache = Path.home() / ".mesa-adventure" / "cache"
            target = base_cache / f"prop_chunks_{digest}"
            manifest_path = target / "manifest.json"
            if manifest_path.is_file():
                payload = json.loads(manifest_path.read_text(encoding="utf-8"))
                chunks = payload.get("chunks") if isinstance(payload, dict) else None
                colliders = payload.get("colliders") if isinstance(payload, dict) else None
                if (
                    isinstance(chunks, list)
                    and chunks
                    and isinstance(colliders, list)
                    and all((target / f"c_{int(e[0])}_{int(e[1])}.z").is_file() for e in chunks)
                ):
                    return str(target), payload
            base_cache.mkdir(parents=True, exist_ok=True)
            # Prune superseded prop_chunks_* directories so disk usage stays bounded (~8 MB)
            for sib in base_cache.glob("prop_chunks_*"):
                if sib.name != target.name and sib.is_dir():
                    shutil.rmtree(sib, ignore_errors=True)
            target.mkdir(parents=True, exist_ok=True)
            return str(target), None
        except Exception:
            self._temp_cache_dir = tempfile.TemporaryDirectory(prefix="mesa_prop_chunks_")
            return self._temp_cache_dir.name, None

    def _populate_props_from_persistent_cache(
        self,
        initial_pos: tuple[float, float],
        manifest_payload: dict,
    ) -> None:
        """Restore cached static prop colliders, stream nearby baked `.z` chunks, and build live dynamic FX."""
        for cx_c, cz_c, cr_c in manifest_payload.get("colliders", ()):
            self.data.add_collider(float(cx_c), float(cz_c), float(cr_c))

        ix, iz = initial_pos
        load_r2 = PROP_LOAD_RADIUS * PROP_LOAD_RADIUS
        cache_dir = self._cache_dir_path
        for gx, gz, cx, cz, n_lit, n_unlit, n_ground in manifest_payload["chunks"]:
            key = (int(gx), int(gz))
            path = os.path.join(cache_dir, f"c_{key[0]}_{key[1]}.z")
            self._prop_chunk_meta[key] = (float(cx), float(cz), path, int(n_lit), int(n_unlit), int(n_ground))
            if ((float(cx) - ix) ** 2 + (float(cz) - iz) ** 2) <= load_r2:
                self._load_prop_chunk(key)

        self._build_dynamic_overworld_fx()

    def _static_parent(self, x: float, z: float, emissive: bool = False, ground: bool = False) -> Entity:
        """Return the spatial chunk bucket for static geometry at world (x, z)."""
        if self._skip_static_props:
            return _SKIP_STATIC  # type: ignore[return-value]
        if self._outpost_scatter_sink is not None and not ground and in_outpost_clearing(x, z):
            return self._outpost_scatter_sink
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
        chunk_root, lit_b, unlit_b, _, _ = self._prop_chunks[key]
        if ground and not emissive:
            if key not in self._ground_buckets:
                self._ground_buckets[key] = Entity(parent=chunk_root)
            return self._ground_buckets[key]
        return unlit_b if emissive else lit_b

    def _bake_static_chunks(
        self,
        initial_pos: tuple[float, float] = (0.0, 0.0),
        *,
        static_colliders: list[list[float]] | None = None,
    ) -> None:
        """Bake every spatial chunk into packed float32 buffers, offload to disk cache, and load nearby chunks."""
        ix, iz = initial_pos
        load_r2 = PROP_LOAD_RADIUS * PROP_LOAD_RADIUS
        cache_dir = self._cache_dir_path
        manifest: list[list] = []

        dead_ids: set[int] = set()
        chunk_roots: list[Entity] = []

        for key, (chunk_root, lit_b, unlit_b, cx, cz) in list(self._prop_chunks.items()):
            lit_buf = extract_bucket_packed_buffer(
                lit_b, compute_flat_normals=True, deferred_dead_ids=dead_ids
            )
            unlit_buf = extract_bucket_packed_buffer(
                unlit_b, compute_flat_normals=False, deferred_dead_ids=dead_ids
            )
            ground_b = self._ground_buckets.pop(key, None)
            ground_buf = (
                extract_bucket_packed_buffer(
                    ground_b, compute_flat_normals=True, deferred_dead_ids=dead_ids
                )
                if ground_b is not None
                else None
            )
            chunk_roots.append(chunk_root)

            n_lit = int(lit_buf.shape[0]) if lit_buf is not None else 0
            n_unlit = int(unlit_buf.shape[0]) if unlit_buf is not None else 0
            n_ground = int(ground_buf.shape[0]) if ground_buf is not None else 0
            if n_lit == 0 and n_unlit == 0 and n_ground == 0:
                continue

            parts = [b for b in (lit_buf, unlit_buf, ground_buf) if b is not None]
            raw = b"".join(p.tobytes() for p in parts)
            path = os.path.join(cache_dir, f"c_{key[0]}_{key[1]}.z")
            with open(path, "wb") as fh:
                fh.write(zlib.compress(raw, level=1))
            self._prop_chunk_meta[key] = (cx, cz, path, n_lit, n_unlit, n_ground)
            manifest.append([key[0], key[1], cx, cz, n_lit, n_unlit, n_ground])

            if ((cx - ix) ** 2 + (cz - iz) ** 2) <= load_r2:
                self._load_prop_chunk(key)

        if self._temp_cache_dir is None and manifest:
            try:
                tmp_m = os.path.join(cache_dir, "manifest.json.tmp")
                fin_m = os.path.join(cache_dir, "manifest.json")
                with open(tmp_m, "w", encoding="utf-8") as mfh:
                    json.dump({"chunks": manifest, "colliders": static_colliders or []}, mfh)
                os.replace(tmp_m, fin_m)
            except Exception:
                note_swallowed()

        if chunk_roots:
            _bulk_destroy_subtree_entities(chunk_roots, recursive=True, deferred_dead_ids=dead_ids)
        prune_scene_entities(dead_ids)
        self._prop_chunks.clear()
        self._ground_buckets.clear()
        flush_panda_state_caches(flush_geom_cache=True)
        gc.collect()

    def _load_prop_chunk(self, key: tuple[int, int]) -> None:
        """Stream a baked prop chunk from the session disk cache into a live Panda3D GeomNode."""
        if key in self._loaded_prop_chunks:
            return
        meta = self._prop_chunk_meta.get(key)
        if meta is None:
            return
        cx, cz, path, n_lit, n_unlit, n_ground = meta
        with open(path, "rb") as fh:
            raw = zlib.decompress(fh.read())
        arr = np.frombuffer(raw, dtype=np.float32).reshape(-1, 10)
        chunk_root = Entity(parent=self.root)
        off = 0
        if n_lit > 0:
            lit = recolour_props(arr[off : off + n_lit], self.look, _SEASON_FOLIAGE)
            if len(lit):
                gn = make_packed_geom_node(lit, name=f"prop_lit_{key[0]}_{key[1]}")
                Entity(parent=chunk_root, model=gn, shader=lit_with_shadows_shader, double_sided=True)
            off += n_lit
        if n_unlit > 0:
            gn = make_packed_geom_node(arr[off : off + n_unlit], name=f"prop_unlit_{key[0]}_{key[1]}")
            Entity(parent=chunk_root, model=gn, shader=unlit_shader, unlit=True, double_sided=True)
            off += n_unlit
        if n_ground > 0:
            gn = make_packed_geom_node(arr[off : off + n_ground], name=f"prop_gnd_{key[0]}_{key[1]}")
            Entity(parent=chunk_root, model=gn, shader=terrain_detail_shader, double_sided=True)
        self._loaded_prop_chunks[key] = (chunk_root, cx, cz)

    def sync_garden(self, plot, now_hours: float) -> None:
        """Show each bed's crop at its current growth stage and compost bin level."""
        for bed, visual in zip(plot.beds, self._garden_beds):
            visual.sync(bed.herb_id, bed.stage(now_hours), watered=bed.watered_today(now_hours))
        self.compost_bin.sync(getattr(plot, "compost_charges", 0))

    def sync_mailboxes(self, has_unread: bool) -> None:
        self.mailboxes.sync(has_unread)

    def sync_daily_forage(self, spots) -> None:
        self.daily_forage_vis.sync(spots)

    def sync_pond(self, pond, now_hours: float) -> None:
        """Show the pond's ripe fish as shadows under the water."""
        self.fish_pond.sync(len(pond.batch) if pond.ripe(now_hours) else 0)

    def sync_inn_stations(self, unlocked) -> None:
        """Show only the backyard Pinecrest Inn refining stations currently purchased."""
        self.inn_stations.sync(unlocked)

    def sync_card_tournament_banner(self, active: bool) -> None:
        """Show the crimson-and-gold Pinecrest Card Cup banner above the inn doorway when registering/active."""
        banner = getattr(self, "_tavern_tourney_banner", None)
        if banner is not None:
            banner.enabled = bool(active)

    def sync_frontier_outposts(self, snapshot) -> None:
        """Sync the 6 roadside Frontier Outpost 3D structures to their current stages and guild banners."""
        self.frontier_outposts.sync(snapshot)

    def stream_around(self, px: float, pz: float) -> None:
        """Load everything near `(px, pz)` at once, for arrivals that jump across the map."""
        self._stream_terrain_and_water(px, pz, immediate=True)
        self._stream_prop_chunks(px, pz, immediate=True)

    def _stream_prop_chunks(self, px: float, pz: float, *, immediate: bool = False) -> None:
        """Load nearby baked prop chunks and destroy distant ones with hysteresis."""
        load_r2 = PROP_LOAD_RADIUS * PROP_LOAD_RADIUS
        unload_r2 = PROP_UNLOAD_RADIUS * PROP_UNLOAD_RADIUS
        unloaded = False
        for key in list(self._loaded_prop_chunks.keys()):
            chunk_root, cx, cz = self._loaded_prop_chunks[key]
            if ((cx - px) ** 2 + (cz - pz) ** 2) > unload_r2:
                destroy(chunk_root)
                del self._loaded_prop_chunks[key]
                unloaded = True
        if unloaded:
            flush_panda_state_caches()
        missing: list[tuple[float, tuple[int, int]]] = []
        for key, (cx, cz, _, _, _, _) in self._prop_chunk_meta.items():
            if key in self._loaded_prop_chunks:
                continue
            d2 = (cx - px) ** 2 + (cz - pz) ** 2
            if d2 <= load_r2:
                missing.append((d2, key))
        if missing:
            missing.sort(key=lambda item: item[0])
            budget = len(missing) if immediate else 2
            for _, key in missing[:budget]:
                self._load_prop_chunk(key)

    def _stream_terrain_and_water(self, px: float, pz: float, *, immediate: bool = False) -> None:
        """Build nearby terrain & water chunks on demand and destroy distant ones with hysteresis."""
        load_r2 = TERRAIN_LOAD_RADIUS * TERRAIN_LOAD_RADIUS
        unload_r2 = TERRAIN_UNLOAD_RADIUS * TERRAIN_UNLOAD_RADIUS

        unloaded = False
        for key in list(self._terrain_chunks.keys()):
            ent, cx, cz = self._terrain_chunks[key]
            if ((cx - px) ** 2 + (cz - pz) ** 2) > unload_r2:
                destroy(ent)
                del self._terrain_chunks[key]
                unloaded = True
        for key in list(self._water_chunks.keys()):
            ent, cx, cz = self._water_chunks[key]
            if ((cx - px) ** 2 + (cz - pz) ** 2) > unload_r2:
                destroy(ent)
                del self._water_chunks[key]
                unloaded = True
        for key in list(self._tide_chunks.keys()):
            ent, cx, cz = self._tide_chunks[key]
            if ((cx - px) ** 2 + (cz - pz) ** 2) > unload_r2:
                destroy(ent)
                del self._tide_chunks[key]
                unloaded = True
        if unloaded:
            flush_panda_state_caches()

        missing_t: list[tuple[float, int, int]] = []
        missing_w: list[tuple[float, int, int]] = []
        missing_tide: list[tuple[float, int, int]] = []
        for cx_i, cz_i, cx, cz in self._terrain_grid_meta:
            d2 = (cx - px) ** 2 + (cz - pz) ** 2
            if d2 > load_r2:
                continue
            key = (cx_i, cz_i)
            if key not in self._terrain_chunks:
                missing_t.append((d2, cx_i, cz_i))
            if key not in self._water_chunks and key not in self._dry_water_chunks:
                missing_w.append((d2, cx_i, cz_i))
            if cx_i >= _FAR_KEY and key not in self._tide_chunks and key not in self._tideless_chunks:
                missing_tide.append((d2, cx_i, cz_i))

        if missing_t:
            missing_t.sort(key=lambda item: item[0])
            budget_t = len(missing_t) if immediate else 1
            for _, cx_i, cz_i in missing_t[:budget_t]:
                self._terrain_chunks[(cx_i, cz_i)] = self._build_single_terrain_chunk(cx_i, cz_i)

        if missing_w:
            missing_w.sort(key=lambda item: item[0])
            budget_w = len(missing_w) if immediate else 1
            for _, cx_i, cz_i in missing_w[:budget_w]:
                res = self._build_single_water_chunk(cx_i, cz_i)
                if res is None:
                    self._dry_water_chunks.add((cx_i, cz_i))
                else:
                    self._water_chunks[(cx_i, cz_i)] = res

        if missing_tide:
            missing_tide.sort(key=lambda item: item[0])
            for _, cx_i, cz_i in missing_tide[: len(missing_tide) if immediate else 1]:
                res = self._build_single_water_chunk(cx_i, cz_i, tidal=True)
                if res is None:
                    self._tideless_chunks.add((cx_i, cz_i))
                else:
                    self._tide_chunks[(cx_i, cz_i)] = res

    def _build_single_terrain_chunk(self, cx_i: int, cz_i: int) -> tuple[Entity, float, float]:
        """Build one smooth-shaded terrain chunk at grid `(cx_i, cz_i)` via a zero-copy NumPy GeomNode."""
        x0, z0, span = _terrain_chunk_bounds(cx_i, cz_i)
        sub_n = 40
        x1 = x0 + span
        z1 = z0 + span
        xs = np.linspace(x0, x1, sub_n, dtype=np.float32)
        zs = np.linspace(z0, z1, sub_n, dtype=np.float32)
        X, Z = np.meshgrid(xs, zs)
        step = span / (sub_n - 1)
        xs_pad = np.concatenate([[x0 - step], xs, [x1 + step]]).astype(np.float32)
        zs_pad = np.concatenate([[z0 - step], zs, [z1 + step]]).astype(np.float32)
        y_pad = sample_terrain_height(*np.meshgrid(xs_pad, zs_pad)).astype(np.float32)
        Y = y_pad[1:-1, 1:-1]
        WY = sample_water_level(X, Z).astype(np.float32)
        WM, WV, WA, WT, WP, WD, WFEN, WBAD, WCOA, WHOL, WCAL, WDF, WCW, WCIN = biome_weights(X, Z)

        # Per-vertex shoreline elevation encoded into vertex_color.a (suppressed in caldera/badlands/cinderstead)
        rel_wy = Y - WY
        no_sand = np.clip((WCAL + WBAD + WCIN - 0.55) / 0.25, 0.0, 1.0)
        shore_a = np.clip((rel_wy + 0.35) / 1.10, 0.0, 1.0)
        shore_a = (shore_a * (1.0 - no_sand) + 1.0 * no_sand).astype(np.float32)

        p00 = np.stack([X[:-1, :-1], Y[:-1, :-1], Z[:-1, :-1]], axis=-1)
        p10 = np.stack([X[:-1, 1:], Y[:-1, 1:], Z[:-1, 1:]], axis=-1)
        p01 = np.stack([X[1:, :-1], Y[1:, :-1], Z[1:, :-1]], axis=-1)
        p11 = np.stack([X[1:, 1:], Y[1:, 1:], Z[1:, 1:]], axis=-1)

        # Contour-aligned quad diagonal flipping: align diagonal with the smoother water-relative elevation contour
        d_00_11 = np.abs(rel_wy[:-1, :-1] - rel_wy[1:, 1:])
        d_10_01 = np.abs(rel_wy[:-1, 1:] - rel_wy[1:, :-1])
        flip = (d_00_11 < d_10_01)[..., None, None]
        flip_a = (d_00_11 < d_10_01)[..., None]

        t1_a = np.stack([p00, p01, p10], axis=2)
        t2_a = np.stack([p10, p01, p11], axis=2)
        t1_b = np.stack([p00, p01, p11], axis=2)
        t2_b = np.stack([p00, p11, p10], axis=2)
        t1 = np.where(flip, t1_b, t1_a).reshape(-1, 3, 3)
        t2 = np.where(flip, t2_b, t2_a).reshape(-1, 3, 3)
        tris = np.concatenate([t1, t2], axis=0)

        def corners(grid: np.ndarray) -> np.ndarray:
            """Gather a per-vertex grid into `(triangles, 3, ...)`, in the same order as `tris`."""
            g00, g10, g01, g11 = grid[:-1, :-1], grid[:-1, 1:], grid[1:, :-1], grid[1:, 1:]
            flip_g = flip_a.reshape(flip_a.shape + (1,) * (grid.ndim - 2))
            c1 = np.where(flip_g, np.stack([g00, g01, g11], axis=2), np.stack([g00, g01, g10], axis=2))
            c2 = np.where(flip_g, np.stack([g00, g11, g10], axis=2), np.stack([g10, g01, g11], axis=2))
            return np.concatenate([c1.reshape(-1, 3, *grid.shape[2:]), c2.reshape(-1, 3, *grid.shape[2:])], axis=0)


        # Organic light/dark blend: smooth world-space noise, read per vertex like every colour input.
        par = np.clip(
            0.5
            + 0.22 * np.sin(X * 0.137 + 1.3) * np.cos(Z * 0.151 - 0.7)
            + 0.16 * np.sin(X * 0.311 - Z * 0.287 + 2.1)
            + 0.10 * np.sin(X * 0.73 + Z * 0.61),
            0.0,
            1.0,
        )[..., None]

        # Colours are mixed per grid *vertex*, so the GPU feathers biome borders, cliff rock and snow lines
        # across neighbouring facets instead of stepping along triangle or grid-cell edges.
        wm, wv, wa, wt, wp, wd, wfen, wbad, wcoa, whol, wcal, wdf, wcw, wcin = (
            w[..., None] for w in (WM, WV, WA, WT, WP, WD, WFEN, WBAD, WCOA, WHOL, WCAL, WDF, WCW, WCIN)
        )
        vy = Y[..., None]
        steep_w = _cliff_weight(y_pad, step)[..., None]

        def shade(light: tuple[float, float, float], dark: tuple[float, float, float]) -> np.ndarray:
            return np.array(light) * par + np.array(dark) * (1.0 - par)

        def blend(base: np.ndarray, rgb, w: np.ndarray) -> np.ndarray:
            return base * (1.0 - w) + np.asarray(rgb) * w

        c_mesa = blend(shade((224.0, 134.0, 78.0), (210.0, 120.0, 68.0)), (168.0, 76.0, 52.0), steep_w)
        c_mesa = blend(c_mesa, (196.0, 86.0, 62.0), np.clip((vy - 1.95) / 0.55, 0.0, 1.0))

        c_val = shade((72.0, 184.0, 108.0), (60.0, 166.0, 96.0))
        c_val = tint_ground(c_val, self.look, {"spring": ((104.0, 206.0, 112.0), 0.30), "summer": ((58.0, 150.0, 78.0), 0.40)})
        c_val = blend(c_val, (112.0, 122.0, 138.0), steep_w)
        c_val = blend(c_val, (232.0, 240.0, 250.0), np.clip((vy - 2.45) / 0.70, 0.0, 1.0))

        # Two-material ground patches: snow/grass, gold/sage, stone/gravel...
        patch_w = _ground_patch_weight(X, Z)[..., None]

        c_alp = shade((234.0, 244.0, 255.0), (216.0, 230.0, 248.0))
        if self.look == "summer":  # the low slopes thaw to gravel and alpine turf; the peaks stay white
            thaw = _ground_patch_weight(X, Z, -0.13)[..., None] * np.clip((3.6 - vy) / 1.6, 0.0, 1.0)
            c_alp = blend(c_alp, (138.0, 140.0, 142.0), 0.75 * np.clip(thaw / 0.55, 0.0, 1.0))
            c_alp = blend(c_alp, shade((112.0, 150.0, 92.0), (94.0, 132.0, 80.0)), np.clip((thaw - 0.45) / 0.40, 0.0, 1.0))
        c_alp = blend(c_alp, (114.0, 132.0, 160.0), steep_w)

        # Boreal Taiga: snowy ground interwoven with rich mossy forest-green grass patches
        c_tai = blend(
            shade((220.0, 232.0, 240.0), (200.0, 216.0, 228.0)),
            shade((64.0, 124.0, 80.0), (50.0, 104.0, 68.0)),
            _ground_patch_weight(X, Z, 0.17)[..., None] if self.look == "summer" else patch_w,  # summer thaw
        )
        c_tai = blend(c_tai, (86.0, 102.0, 114.0), steep_w)

        # Golden Prairie: warm sun-drenched wheat-gold & sage-meadow swells (Oregon Trail!)
        c_pra = blend(
            shade((196.0, 184.0, 86.0), (182.0, 170.0, 76.0)),
            shade((154.0, 176.0, 82.0), (140.0, 162.0, 74.0)),
            patch_w,
        )

        c_pra = tint_ground(c_pra, self.look, {"summer": ((214.0, 176.0, 88.0), 0.55)})

        # Dwarven Mountains: rugged granite-slate stone, ironstone gravel & craggy basalt cliffs
        c_dwa = blend(
            shade((122.0, 124.0, 132.0), (106.0, 110.0, 118.0)),
            shade((146.0, 126.0, 108.0), (132.0, 112.0, 96.0)),
            patch_w,
        )
        c_dwa = blend(c_dwa, (76.0, 80.0, 90.0), steep_w)
        c_dwa = blend(c_dwa, (156.0, 162.0, 172.0), np.clip((vy - 3.30) / 0.65, 0.0, 1.0))

        # Lantern Fen: boggy dark peat & mossy marsh hummocks
        c_fen = blend(
            shade((68.0, 76.0, 56.0), (56.0, 64.0, 48.0)),
            shade((58.0, 116.0, 76.0), (48.0, 98.0, 66.0)),
            patch_w,
        )

        c_fen = tint_ground(c_fen, self.look, {"autumn": ((92.0, 82.0, 46.0), 0.45), "winter": ((86.0, 80.0, 56.0), 0.65)})

        # Petrified Badlands: pale fossilized limestone, chalky dust & ochre ridges
        c_bad = blend(shade((196.0, 174.0, 140.0), (180.0, 158.0, 126.0)), (142.0, 114.0, 92.0), steep_w)

        # Coral Cove: warm sunlit beach sand & coastal limestone dunes
        c_coa = shade((232.0, 212.0, 154.0), (218.0, 198.0, 142.0))
        c_coa = tint_ground(c_coa, self.look, {"winter": ((202.0, 192.0, 164.0), 0.50)})

        # Mushroom Hollow: twilight indigo-teal moss & violet fungal turf
        c_hol = blend(
            shade((68.0, 112.0, 118.0), (56.0, 96.0, 104.0)),
            shade((96.0, 78.0, 128.0), (82.0, 66.0, 112.0)),
            patch_w,
        )

        # Obsidian Caldera: volcanic charcoal basalt, glowing ember cracks & dark obsidian
        c_cal = blend(shade((48.0, 44.0, 54.0), (38.0, 34.0, 44.0)), (66.0, 44.0, 46.0), steep_w)

        # Dark Forest: rich medieval forest-green moss & chocolate-brown loam paths
        c_df = blend(shade((38.0, 102.0, 46.0), (28.0, 84.0, 36.0)), (82.0, 56.0, 36.0), steep_w)

        # Crownwatch Village: warm mossy highland meadow & weathered ochre earth
        c_cw = blend(shade((112.0, 138.0, 72.0), (98.0, 124.0, 62.0)), (154.0, 134.0, 92.0), steep_w)

        # Cinderstead: charred ash-slate, scorched cobble, and sickly emerald-tinted crater earth
        cin_r = np.hypot(X - CINDERSTEAD_CENTER[0], Z - CINDERSTEAD_CENTER[1])
        c_cin = blend(
            shade((86.0, 88.0, 90.0), (68.0, 70.0, 72.0)),
            shade((62.0, 64.0, 62.0), (50.0, 52.0, 52.0)),
            patch_w,
        )
        c_cin = blend(c_cin, shade((66.0, 88.0, 64.0), (48.0, 64.0, 48.0)), np.clip((9.8 - cin_r) / 2.6, 0.0, 1.0)[..., None])
        c_cin = blend(c_cin, (54.0, 52.0, 56.0), steep_w)

        # (grid z, grid x, rgb)
        rgb = (
            c_mesa * wm
            + c_val * wv
            + c_alp * wa
            + c_tai * wt
            + c_pra * wp
            + c_dwa * wd
            + c_fen * wfen
            + c_bad * wbad
            + c_coa * wcoa
            + c_hol * whol
            + c_cal * wcal
            + c_df * wdf
            + c_cw * wcw
            + c_cin * wcin
        )
        # Gallowmere Cemetery: a distinct patch of cold, violet-grey grave earth
        grave_w = cemetery_blend(X, Z, inner=1.04, outer=1.34)[..., None]
        rgb = blend(rgb, shade((92.0, 80.0, 94.0), (68.0, 60.0, 72.0)), grave_w) / 255.0
        rgb = recolour_ground(rgb, self.look, seasonless_weight(WFEN, WCOA, WCIN))
        if cx_i >= _FAR_KEY:  # no realm biome reaches out here, and its dry season never turns
            rgb = farshore.ground_rgb(X, Z, Y, par, steep_w) / 255.0
            tidal = np.asarray(farshore.flats_weight(X, Z))  # no fixed shoreline to draw where the water moves
            shore_a = (shore_a * (1.0 - tidal) + tidal).astype(np.float32)
        else:  # dry ground (alpha 1) carries its winter drifts as alpha above 1
            shore_a = shore_a + ground_snow(self.look, WM, WD) * (1.0 - grave_w[..., 0]) * np.clip((shore_a - 0.60) / 0.40, 0.0, 1.0)

        verts_flat = tris.reshape(-1, 3)
        norms_flat = corners(_terrain_vertex_normals(y_pad, step)).reshape(-1, 3)
        cols_rgba = np.empty((len(verts_flat), 4), dtype=np.float32)
        cols_rgba[:, 0:3] = corners(rgb).reshape(-1, 3)
        cols_rgba[:, 3] = corners(shore_a).reshape(-1)
        buf = pack_vertex_arrays(verts_flat, norms_flat, cols_rgba)
        gn = make_packed_geom_node(buf, name=f"terrain_{cx_i}_{cz_i}")
        ent = Entity(parent=self.root, model=gn, shader=terrain_detail_shader, double_sided=True)
        # Only chunks under the Faire road (see `road_distance` in terrain_shader) switch its paint on.
        fx, fz = FAIRE_CENTER
        if x1 > fx - 31.0 and x0 < fx + 28.0 and z1 > fz - 6.0 and z0 < fz + 6.0:
            ent.set_shader_input("road_center", Vec2(fx, fz))
            ent.set_shader_input("road_on", 1)
        return (ent, 0.5 * (x0 + x1), 0.5 * (z0 + z1))

    def _build_single_water_chunk(self, cx_i: int, cz_i: int, tidal: bool = False) -> tuple[Entity, float, float] | None:
        """Build one translucent shimmering water chunk at grid `(cx_i, cz_i)` via a zero-copy NumPy GeomNode.

        `tidal` lays the Drowning Flats' sheet at y = 0 over all the ground high tide covers, for `update` to move.
        """
        x0, z0, span = _terrain_chunk_bounds(cx_i, cz_i)
        sub_n = 40
        x1 = x0 + span
        z1 = z0 + span
        xs = np.linspace(x0, x1, sub_n, dtype=np.float32)
        zs = np.linspace(z0, z1, sub_n, dtype=np.float32)
        X, Z = np.meshgrid(xs, zs)
        Y = sample_terrain_height(X, Z).astype(np.float32)
        WY = (np.zeros_like(X) if tidal else sample_water_level(X, Z)).astype(np.float32)
        _, _, WA, WT, _, _, WFEN, _, _, _, _, _, _, WCIN = biome_weights(X, Z)
        WA = np.clip(WA + WT * 0.65, 0.0, 1.0)

        cell_min_y = np.minimum(np.minimum(Y[:-1, :-1], Y[:-1, 1:]), np.minimum(Y[1:, :-1], Y[1:, 1:]))
        cell_wy = 0.25 * (WY[:-1, :-1] + WY[:-1, 1:] + WY[1:, :-1] + WY[1:, 1:])
        # Only cells whose lowest corner is genuinely under the surface get water.
        wet = cell_min_y < cell_wy + (farshore.flats.HIGH_TIDE if tidal else 0.0) - 0.03
        if cx_i >= _FAR_KEY:  # the basin's border is dry ground, so no cell belongs to both waters
            basin = farshore.in_flats(X, Z)
            basin = basin[:-1, :-1] | basin[:-1, 1:] | basin[1:, :-1] | basin[1:, 1:]
            wet &= basin if tidal else ~basin
        wj, wi = np.where(wet)
        if len(wj) == 0:
            return None

        # Exact per-vertex WY heights eliminate horizontal step cracks between adjacent water quads
        p00 = np.stack([X[wj, wi], WY[wj, wi], Z[wj, wi]], axis=-1)
        p10 = np.stack([X[wj, wi + 1], WY[wj, wi + 1], Z[wj, wi + 1]], axis=-1)
        p01 = np.stack([X[wj + 1, wi], WY[wj + 1, wi], Z[wj + 1, wi]], axis=-1)
        p11 = np.stack([X[wj + 1, wi + 1], WY[wj + 1, wi + 1], Z[wj + 1, wi + 1]], axis=-1)

        t1 = np.stack([p00, p01, p10], axis=1)
        t2 = np.stack([p10, p01, p11], axis=1)
        tris = np.concatenate([t1, t2], axis=0)

        # Smooth noise light/dark blend (replaces the old (i + j) & 1 checkerboard)
        cx_t = tris[:, :, 0].mean(axis=1)
        cz_t = tris[:, :, 2].mean(axis=1)
        par_all = np.clip(
            0.5
            + 0.25 * np.sin(cx_t * 0.143 + 0.9) * np.cos(cz_t * 0.127 - 1.1)
            + 0.15 * np.sin(cx_t * 0.297 - cz_t * 0.331 + 0.4),
            0.0,
            1.0,
        )[:, None]

        def corners(grid: np.ndarray) -> np.ndarray:
            """Per-vertex values for `t1` then `t2`, so ice/swamp/wyrd tints fade instead of stepping."""
            c1 = np.stack([grid[wj, wi], grid[wj + 1, wi], grid[wj, wi + 1]], axis=1)
            c2 = np.stack([grid[wj, wi + 1], grid[wj + 1, wi], grid[wj + 1, wi + 1]], axis=1)
            return np.concatenate([c1, c2], axis=0)[..., None]

        wa_v, wfen_v, wcin_v = corners(WA), corners(WFEN), corners(WCIN)
        par_all = par_all[:, None, :]
        w_base = (np.array([44.0, 192.0, 224.0]) * par_all + np.array([34.0, 174.0, 208.0]) * (1.0 - par_all))
        w_ice = (np.array([134.0, 218.0, 248.0]) * par_all + np.array([114.0, 202.0, 238.0]) * (1.0 - par_all))
        w_swamp = (np.array([34.0, 52.0, 28.0]) * par_all + np.array([44.0, 48.0, 28.0]) * (1.0 - par_all))
        w_wyrd = (np.array([46.0, 124.0, 68.0]) * par_all + np.array([34.0, 98.0, 52.0]) * (1.0 - par_all))
        tri_rgb = w_base * (1.0 - wa_v) + w_ice * wa_v
        tri_rgb = tri_rgb * (1.0 - wfen_v) + w_swamp * wfen_v
        tri_rgb = (tri_rgb * (1.0 - wcin_v) + w_wyrd * wcin_v) / 255.0
        tri_alpha = 0.86 * (1.0 - wfen_v) + 0.98 * wfen_v
        if tidal:  # silty, and clear enough to catch the shape of something swimming under it
            silt = np.array([74.0, 142.0, 146.0]) * par_all + np.array([60.0, 124.0, 132.0]) * (1.0 - par_all)
            tri_rgb, tri_alpha = np.broadcast_to(silt / 255.0, tri_rgb.shape), tri_alpha * 0.0 + 0.72

        verts_flat = tris.reshape(-1, 3)
        norms_flat = np.zeros_like(verts_flat, dtype=np.float32)
        norms_flat[:, 1] = 1.0
        cols_rgba = np.empty((len(verts_flat), 4), dtype=np.float32)
        cols_rgba[:, 0:3] = tri_rgb.reshape(-1, 3)
        cols_rgba[:, 3] = tri_alpha.reshape(-1)

        buf = pack_vertex_arrays(verts_flat, norms_flat, cols_rgba)
        gn = make_packed_geom_node(buf, name=f"{'tide' if tidal else 'water'}_{cx_i}_{cz_i}")
        ent = Entity(parent=self.root, model=gn, shader=water_detail_shader, double_sided=True)
        return (ent, 0.5 * (x0 + x1), 0.5 * (z0 + z1))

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
        ground: bool = False,
        catches_snow: bool = False,
    ) -> Entity:
        target_parent = (
            parent if parent is not None else self._static_parent(pos[0], pos[2], emissive=emissive, ground=ground)
        )
        if getattr(target_parent, "_is_skip_static", False):
            return _SKIP_STATIC  # type: ignore[return-value]
        return Entity(
            parent=target_parent,
            model="cube",
            position=pos,
            scale=scale,
            rotation=(rot_x, rot_y, rot_z),
            color=color.rgba32(*rgb, SNOW_CATCH_ALPHA) if catches_snow else color.rgb32(*rgb),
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
        c_ridge = (min(255, c_main[0] + 22), min(255, c_main[1] + 24), min(255, c_main[2] + 16))
        c_base = (max(0, c_arm[0] - 18), max(0, c_arm[1] - 18), max(0, c_arm[2] - 12))
        thorn_c = (232, 224, 186)
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, by, cz), rotation_y=rot_deg)
        # Woody root collar + ribbed octagonal saguaro trunk + rounded crown dome
        self._box((0, 0.10 * sc, 0), (0.35 * sc, 0.22 * sc, 0.35 * sc), c_base, parent=piv)
        self._box((0, 0.88 * sc, 0), (0.30 * sc, 1.66 * sc, 0.30 * sc), c_main, parent=piv)
        self._box((0, 0.88 * sc, 0), (0.28 * sc, 1.62 * sc, 0.28 * sc), c_arm, rot_y=45.0, parent=piv)
        self._box((0, 0.90 * sc, 0), (0.33 * sc, 1.54 * sc, 0.08 * sc), c_ridge, parent=piv)
        self._box((0, 0.90 * sc, 0), (0.08 * sc, 1.52 * sc, 0.33 * sc), c_ridge, parent=piv)
        self._box((0, 1.74 * sc, 0), (0.22 * sc, 0.12 * sc, 0.22 * sc), c_ridge, parent=piv)
        # Subtle spine tufts along trunk ribs
        for sy_t in (0.52, 1.02, 1.44):
            self._box((0, sy_t * sc, 0), (0.38 * sc, 0.03 * sc, 0.03 * sc), thorn_c, rot_y=sy_t * 50.0, parent=piv)
        # Right curved saguaro arm with elbow bevel, vertical rib & tapered crown
        self._box((0.28 * sc, 0.90 * sc, 0), (0.32 * sc, 0.20 * sc, 0.22 * sc), c_arm, rot_z=-8.0, parent=piv)
        self._box((0.45 * sc, 1.22 * sc, 0), (0.22 * sc, 0.58 * sc, 0.22 * sc), c_main, parent=piv)
        self._box((0.45 * sc, 1.22 * sc, 0), (0.25 * sc, 0.50 * sc, 0.06 * sc), c_ridge, parent=piv)
        self._box((0.45 * sc, 1.54 * sc, 0), (0.16 * sc, 0.09 * sc, 0.16 * sc), c_ridge, parent=piv)
        if sc >= 0.72:
            self._box((-0.27 * sc, 0.70 * sc, 0), (0.30 * sc, 0.20 * sc, 0.22 * sc), c_arm, rot_z=8.0, parent=piv)
            self._box((-0.42 * sc, 1.00 * sc, 0), (0.22 * sc, 0.52 * sc, 0.22 * sc), c_main, parent=piv)
            self._box((-0.42 * sc, 1.00 * sc, 0), (0.25 * sc, 0.44 * sc, 0.06 * sc), c_ridge, parent=piv)
            self._box((-0.42 * sc, 1.29 * sc, 0), (0.16 * sc, 0.09 * sc, 0.16 * sc), c_ridge, parent=piv)
        if bloom_idx >= 0:
            bcol = _BLOSSOM_COLORS[bloom_idx % len(_BLOSSOM_COLORS)]
            piv_u = self._static_parent(cx, cz, emissive=True)
            self._box((cx, by + 1.83 * sc, cz), (0.20 * sc, 0.09 * sc, 0.20 * sc), bcol, rot_y=rot_deg, parent=piv_u, emissive=True)
            self._box((cx, by + 1.89 * sc, cz), (0.10 * sc, 0.07 * sc, 0.10 * sc), (255, 236, 112), rot_y=rot_deg + 45.0, parent=piv_u, emissive=True)
        self._add_cactus_snow(piv, cx, cz, sc)
        self.data.add_collider(cx, cz, 0.28 * sc)

    def _add_cactus_snow(self, piv: Entity, cx: float, cz: float, sc: float) -> None:
        """Small rounded snow clumps on about two cacti in three, stripped outside winter (see `recolour_props`)."""
        roll = zlib.crc32(f"cactus_snow|{cx:.2f}|{cz:.2f}".encode("utf-8"))
        if roll % 3 == 0:
            return
        # (centre, radii) before scaling: crown, both arm tips, elbows, and a little drift against the root
        clumps = [
            ((0.02, 1.77, 0.01), (0.19, 0.085, 0.18)),
            ((-0.09, 1.71, 0.07), (0.12, 0.075, 0.12)),
            ((0.45, 1.56, 0.0), (0.145, 0.075, 0.14)),
            ((0.27, 1.00, 0.03), (0.13, 0.055, 0.11)),
            ((0.13, 0.03, 0.17), (0.30, 0.09, 0.22)),
        ]
        if sc >= 0.72:
            clumps.append(((-0.42, 1.31, 0.0), (0.145, 0.075, 0.14)))
            clumps.append(((-0.26, 0.80, -0.02), (0.13, 0.055, 0.11)))
        model = _unit_ellipsoid_model(segs=8, rings=4)
        for i, ((x, y, z), (rx, ry, rz)) in enumerate(clumps):
            if i and (roll >> (3 + i)) % 4 == 0:  # the crown always keeps its cap; the rest vary
                continue
            Entity(
                parent=piv,
                model=model,
                position=(x * sc, y * sc, z * sc),
                scale=(rx * sc, ry * sc, rz * sc),
                rotation_y=float((roll >> i) % 90),
                color=color.rgb32(*_CACTUS_SNOW),
                shader=lit_with_shadows_shader,
                double_sided=True,
            )

    def _bone_beam(
        self, parent: Entity, start: tuple[float, float, float], yaw: float, tilt: float,
        length: float, thick: float, rgb: tuple[int, int, int],
    ) -> tuple[float, float, float]:
        """Square beam from `start`, tilted from vertical toward `yaw`; returns its far end in `parent` space."""
        heading = Entity(parent=parent, position=start, rotation_y=yaw)
        lean = Entity(parent=heading, rotation_x=tilt)
        self._box((0, length / 2, 0), (thick, length + thick * 0.4, thick), rgb, parent=lean)
        end = parent.getRelativePoint(lean, Vec3(0, length, 0))
        return (end[0], end[1], end[2])

    def _add_longhorn_skull(self, sx: float, sz: float, rot_deg: float, with_ribs: bool, sc: float = 1.1) -> None:
        """Sun-bleached longhorn skull (optionally with a half-buried ribcage); walk-over scenery, no collider."""
        parent = self._static_parent(sx, sz, emissive=False)
        if getattr(parent, "_is_skip_static", False):
            return
        bone, bone_d, tip, hole = (220, 208, 178), (178, 164, 134), (232, 224, 204), (58, 40, 32)
        piv = Entity(parent=parent, position=(sx, float(sample_terrain_height(sx, sz)), sz), rotation_y=rot_deg, scale=sc)
        head = Entity(parent=piv, rotation_x=-4)
        self._box((0, 0.22, -0.05), (0.42, 0.26, 0.34), bone, parent=head)     # cranium
        self._box((0, 0.36, -0.08), (0.34, 0.07, 0.24), bone_d, parent=head)   # brow ridge
        self._box((0, 0.17, 0.24), (0.28, 0.18, 0.28), bone, parent=head)      # muzzle
        self._box((0, 0.13, 0.47), (0.18, 0.12, 0.22), bone, parent=head)
        self._box((0, 0.12, 0.60), (0.14, 0.08, 0.06), bone_d, parent=head)
        for s in (-1, 1):
            self._box((s * 0.13, 0.35, 0.09), (0.12, 0.05, 0.12), hole, parent=head)   # eye sockets
            self._box((s * 0.05, 0.20, 0.56), (0.04, 0.03, 0.09), hole, parent=head)   # nostrils
            a = self._bone_beam(head, (s * 0.18, 0.28, -0.08), s * 90, 86, 0.36, 0.13, bone_d)
            b = self._bone_beam(head, a, s * 74, 60, 0.28, 0.10, bone)
            self._bone_beam(head, b, s * 30, 36, 0.24, 0.065, tip)
        if not with_ribs:
            return
        for i in range(4):
            z = -0.52 - i * 0.23
            k = 1.0 - i * 0.12
            self._box((0, 0.34 * k, z), (0.13, 0.11, 0.20), bone_d, parent=piv)  # vertebra
            for s in (-1, 1):
                if i == 2 and s == 1:
                    continue  # one rib has broken off
                a = self._bone_beam(piv, (s * 0.05, 0.34 * k, z), s * 90, 84, 0.26 * k, 0.075, bone)
                b = self._bone_beam(piv, a, s * 90, 142, 0.24 * k, 0.065, bone)
                self._bone_beam(piv, b, s * 90, 182, 0.18 * k, 0.055, bone)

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
        add_collider: bool = True,
    ) -> None:
        """Plant one pine (trunk, root flare and needle tiers), skipping spots under water."""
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
        bark_dk = (max(0, trunk_c[0] - 22), max(0, trunk_c[1] - 16), max(0, trunk_c[2] - 12))
        # Flared root collar + furrowed bark trunk
        self._box((0, 0.10 * sc, 0), (0.36 * sc, 0.22 * sc, 0.36 * sc), bark_dk, rot_y=22.0, parent=piv)
        self._box((0, 0.42 * sc, 0), (0.24 * sc, 0.82 * sc, 0.24 * sc), trunk_c, parent=piv)
        self._box((0, 0.40 * sc, 0), (0.27 * sc, 0.70 * sc, 0.10 * sc), bark_dk, parent=piv)

        cone7 = _unit_cone_model(sides=7)
        Entity(
            parent=piv,
            model=cone7,
            position=(0, 0.54 * sc, 0),
            scale=(0.94 * sc, 1.22 * sc, 0.94 * sc),
            color=color.rgb32(*c1),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=cone7,
            position=(0, 1.06 * sc, 0),
            scale=(0.76 * sc, 1.08 * sc, 0.76 * sc),
            rotation_y=25.0,
            color=color.rgb32(*c2),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=cone7,
            position=(0, 1.56 * sc, 0),
            scale=(0.56 * sc, 0.96 * sc, 0.56 * sc),
            rotation_y=50.0,
            color=color.rgb32(*c1 if tall_tiers else c2),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        if tall_tiers:
            Entity(
                parent=piv,
                model=cone7,
                position=(0, 2.06 * sc, 0),
                scale=(0.38 * sc, 0.84 * sc, 0.38 * sc),
                rotation_y=15.0,
                color=color.rgb32(*(238, 246, 252) if snow else c2),
                shader=lit_with_shadows_shader,
                double_sided=True,
            )
        elif snow:
            Entity(
                parent=piv,
                model=cone7,
                position=(0, 1.98 * sc, 0),
                scale=(0.36 * sc, 0.56 * sc, 0.36 * sc),
                rotation_y=18.0,
                color=color.rgb32(236, 244, 252),
                shader=lit_with_shadows_shader,
                double_sided=True,
            )
        if add_collider:
            self.data.add_collider(tx, tz, 0.36 * sc)

    def _add_broadleaf_tree(self, tx: float, tz: float, sc: float = 1.0, palette_idx: int = 0) -> None:
        """Sculpted multi-cluster deciduous / autumn tree with flared roots, forked boughs & rich seasonal crown."""
        ty = float(sample_terrain_height(tx, tz))
        if ty < float(sample_water_level(tx, tz)) + 0.16:
            return
        c_main, c_hi = _BROADLEAF_PALETTES[palette_idx % len(_BROADLEAF_PALETTES)]
        c_shade = (max(0, c_main[0] - 24), max(0, c_main[1] - 22), max(0, c_main[2] - 18))
        bark_main = (112, 74, 48)
        bark_dk = (86, 54, 34)
        piv = Entity(parent=self._static_parent(tx, tz, emissive=False), position=(tx, ty, tz), rotation_y=(palette_idx * 53) % 360)
        # Flared root buttress, furrowed bark trunk, and angled wooden bough forks
        self._box((0, 0.12 * sc, 0), (0.44 * sc, 0.26 * sc, 0.44 * sc), bark_dk, rot_y=30.0, parent=piv)
        self._box((0, 0.68 * sc, 0), (0.28 * sc, 1.34 * sc, 0.28 * sc), bark_main, parent=piv)
        self._box((0, 0.66 * sc, 0), (0.31 * sc, 1.16 * sc, 0.11 * sc), bark_dk, parent=piv)
        self._box((0.24 * sc, 1.34 * sc, 0.10 * sc), (0.52 * sc, 0.15 * sc, 0.16 * sc), bark_dk, rot_z=34.0, rot_y=-18.0, parent=piv)
        self._box((-0.22 * sc, 1.28 * sc, -0.10 * sc), (0.48 * sc, 0.14 * sc, 0.15 * sc), bark_main, rot_z=-32.0, rot_y=22.0, parent=piv)

        # Winter limbs: baked with marker colours that `recolour_props` strips in every other season
        limb, twig = _WINTER_WOOD
        for yaw, tilt, base_y, length in ((0, 8, 1.34, 0.86), (80, 46, 1.20, 0.66), (200, 40, 1.34, 0.70), (305, 52, 1.46, 0.56), (140, 30, 1.62, 0.52)):
            end = self._bone_beam(piv, (0.0, base_y * sc, 0.0), yaw, tilt, length * sc, 0.10 * sc, limb)
            mid = (0.5 * end[0], 0.5 * (base_y * sc + end[1]), 0.5 * end[2])
            for off, lean, reach, start in ((55, 38, 0.36, mid), (-60, 44, 0.32, mid), (25, 20, 0.34, end), (-35, 58, 0.28, end)):
                self._bone_beam(piv, start, yaw + off, lean, reach * sc, 0.048 * sc, twig)

        # Four overlapping multi-tone faceted foliage puffs for a lush organic crown
        ell_8_4 = _unit_ellipsoid_model(segs=8, rings=4)
        ell_7_4 = _unit_ellipsoid_model(segs=7, rings=4)
        Entity(
            parent=piv,
            model=ell_8_4,
            position=(0.0, 1.66 * sc, 0.0),
            scale=(0.98 * sc, 0.70 * sc, 0.92 * sc),
            color=color.rgb32(*c_main),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=ell_7_4,
            position=(0.46 * sc, 1.94 * sc, 0.24 * sc),
            scale=(0.74 * sc, 0.58 * sc, 0.70 * sc),
            color=color.rgb32(*c_hi),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=ell_7_4,
            position=(-0.44 * sc, 1.78 * sc, -0.22 * sc),
            scale=(0.68 * sc, 0.52 * sc, 0.66 * sc),
            color=color.rgb32(*c_shade),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        Entity(
            parent=piv,
            model=ell_7_4,
            position=(-0.08 * sc, 2.22 * sc, 0.12 * sc),
            scale=(0.60 * sc, 0.48 * sc, 0.58 * sc),
            color=color.rgb32(*c_hi),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )
        self.data.add_collider(tx, tz, 0.38 * sc)

    def _emit_campfire_static_ring(
        self,
        fx: float,
        fy: float,
        fz: float,
        *,
        parent: Entity,
        with_log: bool = True,
    ) -> None:
        for a in range(6):
            ang = a * math.pi / 3.0
            self._box((0.50 * math.cos(ang), 0.11, 0.50 * math.sin(ang)), (0.24, 0.20, 0.24), (118, 122, 134), math.degrees(ang), parent=parent)
        self._box((0, 0.12, 0), (0.72, 0.14, 0.16), (108, 66, 42), 28, parent=parent)
        self._box((0, 0.12, 0), (0.72, 0.14, 0.16), (96, 58, 36), -46, parent=parent)
        if with_log:
            self._box((-1.35, 0.18, -0.75), (1.25, 0.30, 0.34), (118, 76, 48), 32, parent=parent)

    def _add_campfire_flames(self, fx: float, fy: float, fz: float, phase: float, *, parent: Entity | None = None) -> Entity:
        piv = parent if parent is not None else Entity(parent=self.root, position=(fx, fy, fz))
        outer_f = self._box((0, 0.38, 0), (0.42, 0.52, 0.42), (255, 118, 32), parent=piv, emissive=True)
        inner_f = self._box((0, 0.62, 0), (0.25, 0.40, 0.25), (255, 224, 78), parent=piv, emissive=True)
        embers = [
            self._box((0, 0.9, 0), (0.10, 0.10, 0.10), (255, 196, 72), parent=piv, emissive=True)
            for _ in range(3)
        ]
        self._campfire_fx.append((piv, outer_f, inner_f, embers, (fx, fy, fz), phase))
        return piv

    def _add_campfire(self, fx: float, fy: float, fz: float, phase: float, with_log: bool = True) -> Entity:
        piv = Entity(parent=self.root, position=(fx, fy, fz))
        ring_b = Entity(parent=piv)
        self._emit_campfire_static_ring(fx, fy, fz, parent=ring_b, with_log=with_log)
        _batch_static_bucket(ring_b, emissive=False)
        return self._add_campfire_flames(fx, fy, fz, phase, parent=piv)

    def spawn_player_camp(self, cx: float, cy: float, cz: float, yaw_deg: float = 0.0) -> tuple[float, float, float]:
        """Build a cozy interactive player-pitched Explorer Camp (A-frame tent, lantern, campfire,
        and compact Cooking kettle, Forgecraft travel anvil, and Alchemy field alembic stations).

        Static camp meshes are merged into 2 batched GeomNodes (lit + emissive) under `piv`,
        which are fully reclaimed when `remove_player_camp` destroys `piv`.
        Returns the world `(fx, fy, fz)` coordinates of the new campfire so AtmosphereController
        can attach a dynamic flickering PointLight.
        """
        piv = Entity(parent=self.root, position=(cx, cy, cz), rotation_y=yaw_deg)
        lit_b = Entity(parent=piv)
        glow_b = Entity(parent=piv)

        # Compute world position of campfire in front of tent (+1.12 local Z)
        rad = math.radians(yaw_deg)
        fx = cx + math.sin(rad) * 1.12
        fz = cz + math.cos(rad) * 1.12
        fy = float(sample_terrain_height(fx, fz))
        dy_f = fy - cy

        # Cozy A-frame canvas tent positioned slightly back inside the camp footprint (-Z local)
        tent = Entity(parent=lit_b, position=(0.0, 0.0, -0.55))
        # Ground tarp & rolled teal sleeping bedroll inside
        self._box((0.0, 0.04, 0.0), (1.72, 0.08, 2.05), (92, 74, 58), parent=tent)
        self._box((-0.24, 0.14, -0.05), (0.64, 0.14, 1.45), (56, 178, 194), parent=tent)
        self._box((-0.24, 0.20, -0.62), (0.58, 0.16, 0.28), (236, 224, 196), parent=tent)

        # Left & right sloped A-frame canvas panels meeting cleanly at the ridgepole!
        self._box((-0.44, 0.68, 0.0), (0.09, 1.56, 2.04), (238, 222, 186), rot_z=34, parent=tent)
        self._box((0.44, 0.68, 0.0), (0.09, 1.56, 2.04), (226, 208, 172), rot_z=-34, parent=tent)
        # Wooden ridgepole + front pole
        self._box((0.0, 1.32, 0.0), (0.10, 0.10, 2.18), (124, 78, 48), parent=tent)
        self._box((0.0, 0.66, 1.02), (0.08, 1.34, 0.08), (124, 78, 48), parent=tent)
        # Warm glowing camp lantern hung under the front ridge!
        self._box((0.0, 1.12, 0.37), (0.18, 0.24, 0.18), (255, 214, 88), parent=glow_b, emissive=True)

        # --- 1. COOKING: Hanging cast-iron camp kettle suspended over the campfire ---
        iron = (44, 46, 54)
        iron_dk = (30, 32, 38)
        kettle = Entity(parent=lit_b, position=(0.0, dy_f, 1.12))
        self._box((-0.68, 0.62, 0.0), (0.06, 1.28, 0.06), iron, rot_z=-10, parent=kettle)
        self._box((0.68, 0.62, 0.0), (0.06, 1.28, 0.06), iron, rot_z=10, parent=kettle)
        self._box((0.0, 1.20, 0.0), (1.26, 0.055, 0.055), iron, parent=kettle)
        self._box((0.0, 1.04, 0.0), (0.032, 0.28, 0.032), iron_dk, parent=kettle)
        self._box((0.0, 0.77, 0.0), (0.34, 0.24, 0.34), iron_dk, parent=kettle)
        self._box((0.0, 0.89, 0.0), (0.38, 0.04, 0.38), iron, parent=kettle)
        self._box((0.0, 0.918, 0.0), (0.30, 0.02, 0.30), (224, 152, 54), parent=kettle)

        # --- 2. FORGECRAFT: Mini travel anvil & hammer on a chopping stump (right of fire) ---
        anvil = Entity(parent=lit_b, position=(1.05, 0.0, 0.58), rotation_y=-24)
        self._box((0.0, 0.16, 0.0), (0.38, 0.32, 0.38), (104, 68, 42), parent=anvil)
        self._box((0.0, 0.33, 0.0), (0.34, 0.02, 0.34), (156, 114, 72), parent=anvil)
        self._box((0.0, 0.37, 0.0), (0.30, 0.06, 0.20), (62, 66, 76), parent=anvil)
        self._box((0.0, 0.44, 0.0), (0.18, 0.08, 0.14), (62, 66, 76), parent=anvil)
        self._box((0.02, 0.525, 0.0), (0.34, 0.09, 0.18), (92, 98, 112), parent=anvil)
        self._box((-0.22, 0.53, 0.0), (0.14, 0.06, 0.10), (92, 98, 112), parent=anvil)
        self._box((0.04, 0.605, 0.02), (0.22, 0.032, 0.032), (128, 82, 46), parent=anvil)
        self._box((-0.06, 0.605, 0.02), (0.06, 0.065, 0.09), iron, parent=anvil)

        # --- 3. ALCHEMY: Compact field alembic & retort stand on a slate slab (left of fire) ---
        alembic = Entity(parent=lit_b, position=(-1.05, 0.0, 0.58), rotation_y=24)
        alembic_g = Entity(parent=glow_b, position=(-1.05, 0.0, 0.58), rotation_y=24)
        self._box((0.0, 0.09, 0.0), (0.58, 0.18, 0.40), (82, 86, 96), parent=alembic)
        self._box((-0.22, 0.42, 0.0), (0.04, 0.48, 0.04), (188, 146, 64), parent=alembic)
        self._box((-0.14, 0.38, 0.0), (0.16, 0.032, 0.18), (188, 146, 64), parent=alembic)
        self._box((-0.10, 0.476, 0.0), (0.16, 0.16, 0.16), (92, 238, 144), parent=alembic_g, emissive=True)
        self._box((-0.10, 0.586, 0.0), (0.08, 0.06, 0.08), (188, 146, 64), parent=alembic)
        self._box((0.04, 0.47, 0.0), (0.34, 0.034, 0.034), (176, 102, 58), rot_z=-36, parent=alembic)
        self._box((0.18, 0.25, 0.0), (0.10, 0.14, 0.10), (176, 112, 248), parent=alembic_g, emissive=True)
        self._box((0.18, 0.335, 0.0), (0.07, 0.03, 0.07), (128, 82, 46), parent=alembic)

        _batch_static_bucket(lit_b, emissive=False)
        _batch_static_bucket(glow_b, emissive=True)

        fire_piv = self._add_campfire(fx, fy, fz, phase=len(self._campfire_fx) * 1.7, with_log=False)

        # Register solid colliders so players & wanderers walk cleanly around the tent & fire
        tx_w = cx - math.sin(rad) * 0.55
        tz_w = cz - math.cos(rad) * 0.55
        tent_col = self.data.add_collider(tx_w, tz_w, 1.15)
        fire_col = self.data.add_collider(fx, fz, 0.58)
        self.data.campfires.append((fx, fy, fz))
        self.data.register_explorer_campfire(fx, fy, fz)
        self._player_camp_roots.append((piv, cx, cz))
        self._player_camp_records.append((piv, cx, cz, fire_piv, fx, fz, tent_col, fire_col))
        return fx, fy, fz

    def find_nearby_player_camp(self, px: float, pz: float, max_dist: float = 4.4) -> tuple[float, float] | None:
        """Return `(cx, cz)` of the nearest session-pitched camp within `max_dist`, or None."""
        best: tuple[float, float] | None = None
        best_d = float(max_dist)
        for _piv, rcx, rcz, *_rest in self._player_camp_records:
            d = math.hypot(px - rcx, pz - rcz)
            if d < best_d:
                best_d = d
                best = (rcx, rcz)
        return best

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
                self.data.campfires = [
                    cf for cf in self.data.campfires if not (abs(cf[0] - fx) < 0.05 and abs(cf[2] - fz) < 0.05)
                ]
                self.data.unregister_explorer_campfire(fx, fz)
                destroy(piv)
                destroy(fire_piv)
                return fx, fz
        return None

    def _add_cabin(self, cx: float, cz: float, rot_deg: float = 0.0, *, snow_roof: bool = False) -> None:
        """Build a rustic woodland/alpine shack with staggered stone sill, planked walls, shingle roof & planked door."""
        cy = float(sample_terrain_height(cx, cz))
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, cy, cz), rotation_y=rot_deg)
        piv_u = Entity(parent=self._static_parent(cx, cz, emissive=True), position=(cx, cy, cz), rotation_y=rot_deg)

        stone_mortar = (52, 56, 66)
        stone_base = (92, 98, 110)
        stone_cap = (126, 132, 144)
        plank_shadow = (58, 38, 24)
        plank_base = (138, 90, 54)
        timber_dark = (72, 46, 28)
        timber_trim = (112, 74, 46)
        roof_shingle = (88, 56, 40)
        shutter_col = (58, 86, 62) if not snow_roof else (62, 78, 98)
        iron_col = (44, 46, 54)
        brass_col = (212, 174, 72)
        snow_c = (236, 244, 252)

        # 1. Staggered Cut-Stone Sill Plinth (y in [-0.28, 0.28]) & Front Threshold Stoop
        hx_f, hz_f = 1.24, 1.06
        self._box((0.0, 0.0, 0.0), (hx_f * 2.0, 0.56, hz_f * 2.0), stone_mortar, parent=piv)
        fq_long, fq_short, fq_gap = 0.22, 0.14, 0.022
        for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                piv, cx_q=sx_s * hx_f, cz_q=sz_s * hz_f, sx_s=sx_s, sz_s=sz_s,
                y0=-0.10, y1=0.25, n_rows=2, shades=((104, 110, 122), (80, 86, 98)), seed_tag=80 + q_i,
                arm_long=fq_long, arm_short=fq_short, proud=0.032, gap_y=fq_gap,
            )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_f, out_s=1.0, u0=-hx_f, u1=hx_f, y0=-0.10, y1=0.25,
            n_rows=2, n_cols=4, base_rgb=stone_base, seed_tag=84,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.016, d_out_boss=0.024,
            inset_l_even=fq_long + fq_gap, inset_l_odd=fq_short + fq_gap,
            inset_r_even=fq_long + fq_gap, inset_r_odd=fq_short + fq_gap, tone_spread=10,
        )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_s * hx_f, out_s=sx_s, u0=-hz_f, u1=hz_f, y0=-0.10, y1=0.25,
                n_rows=2, n_cols=3, base_rgb=stone_base, seed_tag=85 + s_idx,
                gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.016, d_out_boss=0.024,
                inset_l_even=fq_short + fq_gap, inset_l_odd=fq_long + fq_gap,
                inset_r_even=fq_short + fq_gap, inset_r_odd=fq_long + fq_gap, tone_spread=10,
            )
        # Front (-Z) foundation split around stone doorstep (x in [-0.88, -0.02])
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_f, out_s=-1.0, u0=-0.01, u1=hx_f, y0=-0.10, y1=0.25,
            n_rows=2, n_cols=2, base_rgb=stone_base, seed_tag=87,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.016, d_out_boss=0.024,
            inset_r_even=fq_long + fq_gap, inset_r_odd=fq_short + fq_gap, tone_spread=10,
        )
        self._box((-0.44, 0.08, -hz_f - 0.24), (0.86, 0.24, 0.42), stone_base, parent=piv)
        for st_i, st_dx in enumerate((-0.26, 0.0, 0.26)):
            self._box((-0.44 + st_dx, 0.214, -hz_f - 0.24), (0.24, 0.024, 0.38), stone_cap if st_i != 1 else stone_base, parent=piv)

        # 2. Recessed Shadow Core, Corner Log Posts & Staggered Horizontal Timber Plank Walls (y in [0.28, 1.62])
        hx_w, hz_w = 1.16, 0.98
        self._box((0.0, 0.95, 0.0), (hx_w * 2.0, 1.34, hz_w * 2.0), plank_shadow, parent=piv)
        for sx_s in (-1.0, 1.0):
            for sz_s in (-1.0, 1.0):
                self._box((sx_s * (hx_w - 0.02), 0.95, sz_s * (hz_w - 0.02)), (0.15, 1.32, 0.15), timber_dark, parent=piv)
        self._box((0.0, 1.67, 0.0), (hx_w * 2.0 + 0.14, 0.10, hz_w * 2.0 + 0.14), timber_dark, parent=piv)

        # Rear (+Z) and Left/Right (±X) staggered horizontal plank panels
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_w, out_s=1.0, u0=-hx_w + 0.12, u1=hx_w - 0.12, y0=0.31, y1=1.59,
            n_rows=5, n_cols=3, base_rgb=plank_base, seed_tag=88,
            gap_u=0.018, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028, tone_spread=12,
        )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_s * hx_w, out_s=sx_s, u0=-hz_w + 0.12, u1=hz_w - 0.12, y0=0.31, y1=1.59,
                n_rows=5, n_cols=2, base_rgb=plank_base, seed_tag=89 + s_idx,
                gap_u=0.018, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028, tone_spread=12,
            )
        # Front (-Z) plank wall flanking & topping the cabin doorway (door x in [-0.78, -0.10], top y = 1.36)
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_w, out_s=-1.0, u0=-hx_w + 0.12, u1=-0.81, y0=0.31, y1=1.59,
            n_rows=5, n_cols=1, base_rgb=plank_base, seed_tag=91,
            gap_u=0.018, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028, tone_spread=12,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_w, out_s=-1.0, u0=-0.07, u1=hx_w - 0.12, y0=0.31, y1=1.59,
            n_rows=5, n_cols=2, base_rgb=plank_base, seed_tag=92,
            gap_u=0.018, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028, tone_spread=12,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_w, out_s=-1.0, u0=-0.78, u1=-0.10, y0=1.39, y1=1.59,
            n_rows=1, n_cols=2, base_rgb=plank_base, seed_tag=93,
            gap_u=0.018, gap_y=0.016, d_out_std=0.018, d_out_boss=0.026, tone_spread=12,
        )

        # 3. Framed Planked Door & Leaded Multi-Pane Cabin Windows (stepped cleanly proud of wall relief)
        z_d_frame = -hz_w - 0.042
        self._box((-0.44, 0.81, z_d_frame - 0.036), (0.72, 1.12, 0.072), timber_dark, parent=piv)
        self._box((-0.44, 1.405, z_d_frame - 0.060), (0.82, 0.07, 0.120), timber_trim, parent=piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=piv),
            axis="z", u_c=-0.44, y_c=0.79, n_ref=z_d_frame - 0.072, out_s=-1.0,
            door_w=0.58, door_h=1.02, wood_rgb=(88, 54, 32), batten_rgb=(58, 36, 22),
            iron_rgb=iron_col, hardware_rgb=brass_col, seed_tag=17,
        )
        self._add_leaded_window(
            piv, piv_u, axis="z", u_pos=0.48, wy_pos=0.96,
            wall_plane=-hz_w - 0.038, dir_n=-1.0, w_w=0.46, w_h=0.44, shutters=True,
            casing_rgb=timber_dark, trim_rgb=timber_trim, shutter_rgb=shutter_col,
        )
        self._add_leaded_window(
            piv, piv_u, axis="x", u_pos=0.0, wy_pos=0.96,
            wall_plane=hx_w + 0.038, dir_n=1.0, w_w=0.50, w_h=0.46, shutters=True,
            casing_rgb=timber_dark, trim_rgb=timber_trim, shutter_rgb=shutter_col,
        )

        # 4. Pitched Staggered Shingle Gable Roof (X-axis ridge), Stepped Plank Gables & Cobblestone Chimney
        d_roof = hz_w * 2.0 + 0.24
        pitch = 32.0
        tan_p = math.tan(math.radians(pitch))
        ridge_y = self._add_staggered_gable_roof(
            piv,
            cx=0.0, cz=0.0, y_plate=1.72, ridge_axis="x",
            span=hx_w * 2.0 + 0.36, wall_perp=d_roof, pitch_deg=pitch,
            roof_rgb=roof_shingle, timber_rgb=timber_dark,
            stone_base_rgb=stone_base, stone_cap_rgb=snow_c if snow_roof else stone_cap,
            num_courses=4, num_cols=5, seed_tag=94,
        )
        for g_idx, dir_gx in enumerate((-1.0, 1.0)):
            gx_c = dir_gx * (hx_w - 0.05)
            for t_i, (zf, c0, c1, g_cols) in enumerate((
                (0.34, 0.00, 0.15, 2),
                (0.18, 0.16, 0.30, 1),
            )):
                ty0 = 1.72 + c0 * d_roof * tan_p
                ty1 = 1.72 + c1 * d_roof * tan_p
                t_w = d_roof * zf * 2.0
                self._box((gx_c, 0.5 * (ty0 + ty1), 0.0), (0.10, ty1 - ty0, t_w), plank_shadow, parent=piv)
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=dir_gx * hx_w, out_s=dir_gx,
                    u0=-0.5 * t_w + 0.03, u1=0.5 * t_w - 0.03, y0=ty0 + 0.012, y1=ty1 - 0.012,
                    n_rows=1, n_cols=g_cols, base_rgb=plank_base, seed_tag=96 + g_idx * 2 + t_i,
                    gap_u=0.016, gap_y=0.014, d_out_std=0.014, d_out_boss=0.022, tone_spread=10,
                )
        self._add_stepped_roof_chimney(
            piv,
            ch_x=0.62, ch_z=0.38, y_bot=1.74, y_base_top=2.22, shaft_h=0.46, base_w=0.56,
            stone_base_rgb=stone_base, stone_shaft_rgb=(76, 82, 94), stone_cap_rgb=snow_c if snow_roof else stone_cap,
            pot_rgb=(156, 78, 52), twin_pots=False,
        )
        if snow_roof:
            # Layered alpine snow-drift mantle perched cleanly atop the ridge beam & sloped eaves
            self._box((0.0, ridge_y + 0.155, 0.0), (hx_w * 2.0 - 0.16, 0.07, 0.30), snow_c, parent=piv)
            for s_side in (-1.0, 1.0):
                self._box(
                    (-0.22 if s_side > 0 else 0.12, 1.98, s_side * 0.68),
                    (1.36, 0.06, 0.56),
                    snow_c,
                    rot_x=s_side * pitch,
                    parent=piv,
                )

    def _add_leaded_window(
        self,
        piv: Entity,
        piv_u: Entity,
        *,
        axis: str,
        u_pos: float,
        wy_pos: float,
        wall_plane: float,
        dir_n: float,
        w_w: float,
        w_h: float,
        shutters: bool = True,
        casing_rgb: tuple[int, int, int] = (76, 48, 30),
        trim_rgb: tuple[int, int, int] = (118, 76, 46),
        shutter_rgb: tuple[int, int, int] = (96, 60, 36),
        flowerbox_cols: tuple[tuple[int, int, int], ...] | None = None,
    ) -> None:
        """Build a cozy multi-pane leaded casement window on a `±Z` (`axis='z'`) or `±X` (`axis='x'`) wall."""
        win_amber = (232, 150, 56)
        win_bright = (255, 226, 132)
        lead_mullion = (44, 34, 28)
        iron_col = (46, 48, 54)

        def _wbox(du: float, dy: float, dn: float, su: float, sy: float, sn: float, rgb: tuple[int, int, int], *, emissive: bool = False) -> None:
            par = piv_u if emissive else piv
            if axis == "z":
                self._box((u_pos + du, wy_pos + dy, wall_plane + dir_n * dn), (su, sy, sn), rgb, parent=par, emissive=emissive)
            else:
                self._box((wall_plane + dir_n * dn, wy_pos + dy, u_pos + du), (sn, sy, su), rgb, parent=par, emissive=emissive)

        # Molded oak casing + overhanging header hood + deep projecting sill (non-overlapping Y tiers prevent Z-fighting)
        _wbox(0.0, 0.0, 0.045, w_w + 0.20, w_h + 0.14, 0.090, casing_rgb)
        _wbox(0.0, w_h * 0.5 + 0.125, 0.095, w_w + 0.32, 0.10, 0.190, trim_rgb)
        _wbox(0.0, -w_h * 0.5 - 0.125, 0.110, w_w + 0.34, 0.10, 0.220, trim_rgb)

        # Warm hearth-amber backdrop + 4 bright candlelit inner panes stepped +0.018u proud
        _wbox(0.0, 0.0, 0.098, w_w, w_h, 0.024, win_amber, emissive=True)
        pw = w_w * 0.36
        ph = w_h * 0.34
        for pu in (-w_w * 0.24, w_w * 0.24):
            for py_c in (-w_h * 0.23, w_h * 0.23):
                _wbox(pu, py_c, 0.116, pw, ph, 0.020, win_bright, emissive=True)

        # Staggered dark lead cross-mullions on distinct outward planes
        mul_t = max(0.045, min(0.065, min(w_w, w_h) * 0.078))
        _wbox(0.0, 0.0, 0.130, mul_t, w_h + 0.02, 0.022, lead_mullion)
        _wbox(0.0, 0.0, 0.142, w_w + 0.02, mul_t, 0.022, lead_mullion)

        if shutters:
            sh_w = max(0.20, min(0.28, w_w * 0.28))
            for s_side in (-1.0, 1.0):
                sh_u = s_side * (w_w * 0.5 + 0.115 + sh_w * 0.5)
                _wbox(sh_u, 0.0, 0.070, sh_w, w_h + 0.06, 0.056, shutter_rgb)
                for hy_s in (-w_h * 0.28, w_h * 0.28):
                    _wbox(sh_u - s_side * 0.012, hy_s, 0.110, sh_w * 0.70, 0.046, 0.020, iron_col)

        if flowerbox_cols:
            trough_y = -w_h * 0.5 - 0.250
            trough_w = w_w + 0.24
            _wbox(0.0, trough_y, 0.140, trough_w, 0.12, 0.19, casing_rgb)
            _wbox(0.0, trough_y + 0.082, 0.140, trough_w - 0.06, 0.040, 0.14, (64, 128, 58))
            n_bl = len(flowerbox_cols)
            for b_idx, b_col in enumerate(flowerbox_cols):
                bu = (b_idx - (n_bl - 1) * 0.5) * (trough_w / max(2.2, float(n_bl) + 0.4))
                _wbox(bu, trough_y + 0.126, 0.144, 0.10, 0.044, 0.10, b_col)

    def _add_tavern_exterior(self, cx: float, cz: float) -> None:
        """Build a cozy two-story timber-framed Alpine inn ('The Pinecrest Inn') facing South (-Z)."""
        cy = float(sample_terrain_height(cx, cz))
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, cy, cz))
        piv_u = Entity(parent=self._static_parent(cx, cz, emissive=True), position=(cx, cy, cz))

        stone_dark = (88, 92, 100)
        stone_mid = (114, 118, 126)
        stone_plinth_mortar = (58, 62, 70)
        stone_wall_mortar = (78, 82, 90)
        timber_dark = (78, 50, 32)
        timber_mid = (118, 76, 46)
        timber_warm = (146, 98, 58)
        cedar_shadow = (88, 56, 36)
        plaster_cream = (228, 214, 186)
        plaster_mortar = (186, 172, 144)
        roof_dark = (68, 44, 34)
        roof_mid = (88, 56, 42)
        roof_trim = (112, 72, 48)
        iron_col = (46, 48, 54)
        win_glow = (255, 204, 92)
        shutter_wood = (96, 60, 36)

        # 1. Staggered Cut-Stone Foundation Plinth on the Bottom & Front Porch Deck
        hx_f, hz_f = 4.10, 3.10
        self._box((0.0, -0.14, 0.0), (hx_f * 2.0, 0.80, hz_f * 2.0), stone_plinth_mortar, parent=piv)
        fq_long, fq_short, fq_gap = 0.34, 0.22, 0.026
        fq_shades = ((96, 100, 108), (78, 82, 90))
        for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                piv, cx_q=sx_s * hx_f, cz_q=sz_s * hz_f, sx_s=sx_s, sz_s=sz_s,
                y0=-0.22, y1=0.23, n_rows=2, shades=fq_shades, seed_tag=30 + q_i,
                arm_long=fq_long, arm_short=fq_short, proud=0.040, gap_y=fq_gap,
            )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_s * hx_f, out_s=sx_s, u0=-hz_f, u1=hz_f, y0=-0.22, y1=0.23,
                n_rows=2, n_cols=6, base_rgb=stone_dark, seed_tag=40 + s_idx,
                gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
                inset_l_even=fq_short + fq_gap, inset_l_odd=fq_long + fq_gap,
                inset_r_even=fq_short + fq_gap, inset_r_odd=fq_long + fq_gap, tone_spread=10,
            )
        # South (-Z) foundation split around front porch (-2.30..+2.30); North (+Z) split around back stoop (-0.78..+0.78)
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_f, out_s=-1.0, u0=-hx_f, u1=-2.34, y0=-0.22, y1=0.23,
            n_rows=2, n_cols=2, base_rgb=stone_dark, seed_tag=42,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
            inset_l_even=fq_long + fq_gap, inset_l_odd=fq_short + fq_gap, tone_spread=10,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_f, out_s=-1.0, u0=2.34, u1=hx_f, y0=-0.22, y1=0.23,
            n_rows=2, n_cols=2, base_rgb=stone_dark, seed_tag=43,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
            inset_r_even=fq_long + fq_gap, inset_r_odd=fq_short + fq_gap, tone_spread=10,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_f, out_s=1.0, u0=-hx_f, u1=-0.82, y0=-0.22, y1=0.23,
            n_rows=2, n_cols=4, base_rgb=stone_dark, seed_tag=44,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
            inset_l_even=fq_long + fq_gap, inset_l_odd=fq_short + fq_gap, tone_spread=10,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_f, out_s=1.0, u0=0.82, u1=hx_f, y0=-0.22, y1=0.23,
            n_rows=2, n_cols=4, base_rgb=stone_dark, seed_tag=45,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
            inset_r_even=fq_long + fq_gap, inset_r_odd=fq_short + fq_gap, tone_spread=10,
        )
        self._box((0.0, 0.34, 0.0), (7.84, 0.16, 5.84), stone_mid, parent=piv)
        # Front wooden porch platform & steps on South (-Z) side
        self._box((0.0, 0.24, -3.35), (4.6, 0.32, 1.55), timber_mid, parent=piv)
        self._box((0.0, 0.06, -4.22), (2.6, 0.22, 0.55), timber_warm, parent=piv)

        # 2. Ground Floor: Staggered Stone Wainscoting (y in [0.42, 1.32]) + Belt Rail + Staggered Cedar Planking (y in [1.44, 2.59])
        hx1_low, hz1_low = 3.68, 2.68
        hx1_up, hz1_up = 3.62, 2.62
        self._box((0.0, 0.87, 0.0), (hx1_low * 2.0, 0.90, hz1_low * 2.0), stone_wall_mortar, parent=piv)
        self._box((0.0, 1.38, 0.0), (7.64, 0.12, 5.64), timber_dark, parent=piv)
        self._box((0.0, 2.015, 0.0), (hx1_up * 2.0, 1.15, hz1_up * 2.0), cedar_shadow, parent=piv)

        # Ground-floor dark corner beams (split cleanly below/above belt rail), bay studs & overhanging floor jetty rail
        for sx in (-3.62, 3.62):
            for sz in (-2.62, 2.62):
                self._box((sx, 0.87, sz), (0.26, 0.88, 0.26), timber_dark, parent=piv)
                self._box((sx, 2.015, sz), (0.26, 1.13, 0.26), timber_dark, parent=piv)
        for sx in (-1.22, 1.22):
            self._box((sx, 2.015, -2.625), (0.18, 1.13, 0.13), timber_dark, parent=piv)
            self._box((sx, 2.015, 2.625), (0.18, 1.13, 0.13), timber_dark, parent=piv)
        for sx in (-3.625, 3.625):
            self._box((sx, 2.015, 0.0), (0.13, 1.13, 0.18), timber_dark, parent=piv)
        self._box((0.0, 2.70, 0.0), (7.96, 0.22, 5.96), timber_dark, parent=piv)

        # Staggered dressed-stone lower wainscoting courses (stone_mid) across all 4 ground-floor faces
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_s * hx1_low, out_s=sx_s, u0=-2.46, u1=2.46, y0=0.45, y1=1.29,
                n_rows=3, n_cols=6, base_rgb=stone_mid, seed_tag=50 + s_idx,
                gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028,
            )
        for p_idx, (u0_s, u1_s) in enumerate(((-3.46, -0.76), (0.76, 3.46))):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=-hz1_low, out_s=-1.0, u0=u0_s, u1=u1_s, y0=0.45, y1=1.29,
                n_rows=3, n_cols=3, base_rgb=stone_mid, seed_tag=52 + p_idx,
                gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028,
            )
        for p_idx, (u0_n, u1_n) in enumerate(((-3.46, -0.68), (0.68, 3.46))):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=hz1_low, out_s=1.0, u0=u0_n, u1=u1_n, y0=0.45, y1=1.29,
                n_rows=3, n_cols=3, base_rgb=stone_mid, seed_tag=54 + p_idx,
                gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028,
            )

        # Staggered horizontal Alpine cedar-plank courses (timber_warm) across all ground-floor timber-framed bays
        for s_idx, (z_pl, out_z, door_hw) in enumerate(((-hz1_up, -1.0, 0.76), (hz1_up, 1.0, 0.68))):
            for b_idx, (bu0, bu1, bcols) in enumerate((
                (-3.46, -1.34, 2),
                (-1.10, -door_hw, 1),
                (door_hw, 1.10, 1),
                (1.34, 3.46, 2),
            )):
                self._add_staggered_wall_panel(
                    piv, axis="z", wall_plane=z_pl, out_s=out_z, u0=bu0, u1=bu1, y0=1.47, y1=2.56,
                    n_rows=4, n_cols=bcols, base_rgb=timber_warm, seed_tag=60 + s_idx * 4 + b_idx,
                    gap_u=0.020, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028, tone_spread=11,
                )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            for b_idx, (bu0, bu1) in enumerate(((-2.46, -0.12), (0.12, 2.46))):
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=sx_s * hx1_up, out_s=sx_s, u0=bu0, u1=bu1, y0=1.47, y1=2.56,
                    n_rows=4, n_cols=2, base_rgb=timber_warm, seed_tag=68 + s_idx * 2 + b_idx,
                    gap_u=0.020, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028, tone_spread=11,
                )

        # Heavy arched oak Front Door (South face) + sturdy North back service door stepped cleanly proud of belt rail (±2.82)
        self._box((0.0, 1.44, -2.80), (1.42, 2.02, 0.08), timber_dark, parent=piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=piv),
            axis="z", u_c=0.0, y_c=1.41, n_ref=-2.84, out_s=-1.0,
            door_w=1.16, door_h=1.86, wood_rgb=(96, 58, 34), batten_rgb=(64, 40, 24),
            iron_rgb=iron_col, hardware_rgb=(218, 178, 72), seed_tag=21,
        )

        self._box((0.0, 1.38, 2.80), (1.24, 1.88, 0.08), timber_dark, parent=piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=piv),
            axis="z", u_c=0.0, y_c=1.35, n_ref=2.84, out_s=1.0,
            door_w=1.02, door_h=1.72, wood_rgb=(92, 56, 32), batten_rgb=(60, 38, 22),
            iron_rgb=iron_col, hardware_rgb=(206, 168, 68), seed_tag=22,
        )
        self._box((0.0, 0.24, 3.46), (1.56, 0.32, 0.60), stone_dark, parent=piv)

        # Covered Front Porch Roof + Support Posts + Hanging Lanterns
        for px in (-2.05, -1.05, 1.05, 2.05):
            self._box((px, 1.48, -3.96), (0.18, 2.16, 0.18), timber_dark, parent=piv)
        self._box((0.0, 2.62, -3.44), (4.8, 0.18, 1.56), roof_mid, rot_x=10.0, parent=piv)
        self._box((0.0, 2.50, -4.08), (4.85, 0.14, 0.16), timber_dark, parent=piv)
        for lx in (-1.55, 1.55):
            self._box((lx, 2.34, -3.86), (0.06, 0.22, 0.06), iron_col, parent=piv)
            self._box((lx, 2.12, -3.86), (0.24, 0.28, 0.24), win_glow, parent=piv_u, emissive=True)

        # Hanging Tavern Sign on iron bracket (West of porch, stepped proud of cedar relief)
        self._box((-4.18, 2.48, -2.40), (0.95, 0.08, 0.08), iron_col, parent=piv)
        self._box((-4.28, 2.02, -2.40), (0.86, 0.62, 0.10), timber_mid, parent=piv)
        self._box((-4.28, 2.02, -2.40), (0.72, 0.46, 0.13), (218, 176, 84), parent=piv)

        # Dynamic Pinecrest Card Cup Exterior Banner (batched, zero PointLights; toggled during registration/cup)
        scene_root = getattr(self, "root", None)
        if scene_root is not None:
            tb_root = Entity(parent=scene_root, position=(cx, cy, cz))
            crimson = (176, 36, 42)
            crimson_deep = (132, 24, 30)
            gold = (224, 178, 64)
            brass = (212, 166, 54)
            # Center cup-crest banner hanging proud of the South porch fascia beam (z = -4.08)
            self._box((0.0, 2.44, -4.19), (1.36, 0.08, 0.08), gold, parent=tb_root)
            self._box((0.0, 2.08, -4.18), (1.18, 0.68, 0.06), crimson, parent=tb_root)
            self._box((0.0, 1.72, -4.18), (0.92, 0.14, 0.06), crimson_deep, parent=tb_root)
            self._box((0.0, 1.78, -4.21), (1.20, 0.05, 0.04), gold, parent=tb_root)
            # Embossed golden cup crest in center of banner
            self._box((0.0, 2.16, -4.225), (0.28, 0.24, 0.04), gold, parent=tb_root)
            self._box((0.0, 1.98, -4.225), (0.10, 0.14, 0.04), brass, parent=tb_root)
            self._box((0.0, 1.90, -4.225), (0.24, 0.05, 0.04), gold, parent=tb_root)
            # Flanking crimson-and-gold side pennants beside the porch posts
            for sx in (-1.55, 1.55):
                self._box((sx, 2.44, -4.18), (0.48, 0.06, 0.06), gold, parent=tb_root)
                self._box((sx, 2.02, -4.17), (0.36, 0.78, 0.05), crimson, parent=tb_root)
                self._box((sx, 1.62, -4.17), (0.22, 0.14, 0.05), gold, parent=tb_root)
            _batch_static_bucket(tb_root, emissive=False)
            tb_root.enabled = False
            self._tavern_tourney_banner = tb_root

        # 3. Overhanging Second Floor (Alpine half-timbered cream plaster with staggered running-bond relief, y in [2.81, 4.94])
        hx2, hz2 = 3.90, 2.90
        self._box((0.0, 3.875, 0.0), (hx2 * 2.0, 2.13, hz2 * 2.0), plaster_mortar, parent=piv)
        # Single-box corner timber posts & 3-bay front/back + 2-bay East/West half-timber vertical studs
        for sx_s in (-1.0, 1.0):
            for sz_s in (-1.0, 1.0):
                self._box((sx_s * 3.87, 3.875, sz_s * 2.87), (0.18, 2.11, 0.18), timber_dark, parent=piv)
        for sx in (-1.30, 1.30):
            self._box((sx, 3.875, -2.91), (0.20, 2.11, 0.10), timber_dark, parent=piv)
            self._box((sx, 3.875, 2.91), (0.20, 2.11, 0.10), timber_dark, parent=piv)
        for sx_s in (-1.0, 1.0):
            self._box((sx_s * 3.91, 3.875, 0.0), (0.10, 2.11, 0.20), timber_dark, parent=piv)
        self._box((0.0, 5.04, 0.0), (8.06, 0.20, 6.06), timber_dark, parent=piv)

        for b_idx, (bu0, bu1) in enumerate(((-3.75, -1.43), (-1.17, 1.17), (1.43, 3.75))):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=-hz2, out_s=-1.0, u0=bu0, u1=bu1, y0=2.85, y1=4.90,
                n_rows=5, n_cols=3, base_rgb=plaster_cream, seed_tag=74 + b_idx,
                gap_u=0.022, gap_y=0.022, d_out_std=0.018, d_out_boss=0.028, tone_spread=10,
            )
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=hz2, out_s=1.0, u0=bu0, u1=bu1, y0=2.85, y1=4.90,
                n_rows=5, n_cols=3, base_rgb=plaster_cream, seed_tag=78 + b_idx,
                gap_u=0.022, gap_y=0.022, d_out_std=0.018, d_out_boss=0.028, tone_spread=10,
            )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            for b_idx, (bu0, bu1) in enumerate(((-2.75, -0.13), (0.13, 2.75))):
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=sx_s * hx2, out_s=sx_s, u0=bu0, u1=bu1, y0=2.85, y1=4.90,
                    n_rows=5, n_cols=3, base_rgb=plaster_cream, seed_tag=82 + s_idx * 2 + b_idx,
                    gap_u=0.022, gap_y=0.022, d_out_std=0.018, d_out_boss=0.028, tone_spread=10,
                )

        # Cozy leaded-pane Tavern Windows across all 4 ground & 2nd-floor facades (stepped proud of wall relief)
        def _tavern_window_z(wx_p: float, wy_p: float, wz_wall: float, dir_z: float, w_w: float, w_h: float, shutters: bool = True) -> None:
            self._add_leaded_window(
                piv,
                piv_u,
                axis="z",
                u_pos=wx_p,
                wy_pos=wy_p,
                wall_plane=wz_wall,
                dir_n=dir_z,
                w_w=w_w,
                w_h=w_h,
                shutters=shutters,
                casing_rgb=timber_dark,
                trim_rgb=timber_mid,
                shutter_rgb=shutter_wood,
            )

        for wx in (-2.42, 2.42):
            _tavern_window_z(wx, 2.02, -2.662, -1.0, 0.94, 0.74, shutters=True)
            _tavern_window_z(wx, 2.02, 2.662, 1.0, 0.94, 0.74, shutters=True)
        for side_x in (-3.662, 3.662):
            dir_x = -1.0 if side_x < 0 else 1.0
            for wz in (-1.32, 1.32):
                self._add_leaded_window(
                    piv,
                    piv_u,
                    axis="x",
                    u_pos=wz,
                    wy_pos=2.02,
                    wall_plane=side_x,
                    dir_n=dir_x,
                    w_w=0.88,
                    w_h=0.72,
                    shutters=True,
                    casing_rgb=timber_dark,
                    trim_rgb=timber_mid,
                    shutter_rgb=shutter_wood,
                )

        for wx in (-2.60, 0.0, 2.60):
            _tavern_window_z(wx, 3.94, -2.942, -1.0, 0.92, 0.80, shutters=True)
            _tavern_window_z(wx, 3.94, 2.942, 1.0, 0.92, 0.80, shutters=True)
        for side_x in (-3.942, 3.942):
            dir_x = -1.0 if side_x < 0 else 1.0
            for wz in (-1.45, 1.45):
                self._add_leaded_window(
                    piv,
                    piv_u,
                    axis="x",
                    u_pos=wz,
                    wy_pos=3.94,
                    wall_plane=side_x,
                    dir_n=dir_x,
                    w_w=0.90,
                    w_h=0.78,
                    shutters=True,
                    casing_rgb=timber_dark,
                    trim_rgb=timber_mid,
                    shutter_rgb=shutter_wood,
                )

        # 4. Steeply Pitched Alpine Shingle Gable Roof (stepped tiers + textured half-timbered gable peaks + ridge beam)
        roof_tiers = [
            (5.26, 8.7, 0.42, 6.6, roof_dark),
            (5.68, 8.6, 0.44, 5.6, roof_mid),
            (6.10, 8.5, 0.44, 4.5, roof_dark),
            (6.52, 8.4, 0.44, 3.4, roof_mid),
            (6.94, 8.3, 0.42, 2.3, roof_dark),
            (7.32, 8.2, 0.36, 1.2, roof_trim),
        ]
        for ry, rx, rh, rz, rcol in roof_tiers:
            self._box((0.0, ry, 0.0), (rx, rh, rz), rcol, parent=piv, catches_snow=True)
        # Stepped plaster gable ends (West & East) with staggered cream-plaster relief, timber tie-beam & attic windows
        gable_specs = (
            (5.15, 5.87, 4.30, 2, 5),
            (5.89, 6.36, 3.10, 1, 4),
            (6.52, 6.98, 1.90, 1, 3),
        )
        for g_idx, (gx, dir_gx) in enumerate(((-3.88, -1.0), (3.88, 1.0))):
            w_pl_g = gx + dir_gx * 0.08
            for t_i, (gy0, gy1, gz_span, g_rows, g_cols) in enumerate(gable_specs):
                self._box((gx, (gy0 + gy1) * 0.5, 0.0), (0.16, gy1 - gy0, gz_span), plaster_mortar, parent=piv)
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=w_pl_g, out_s=dir_gx,
                    u0=-gz_span * 0.5 + 0.04, u1=gz_span * 0.5 - 0.04, y0=gy0 + 0.02, y1=gy1 - 0.02,
                    n_rows=g_rows, n_cols=g_cols, base_rgb=plaster_cream, seed_tag=90 + g_idx * 4 + t_i,
                    gap_u=0.022, gap_y=0.018, d_out_std=0.016, d_out_boss=0.024, tone_spread=10,
                )
            self._box((gx + dir_gx * 0.09, 6.44, 0.0), (0.06, 0.14, 2.65), timber_dark, parent=piv)
            self._add_leaded_window(
                piv,
                piv_u,
                axis="x",
                u_pos=0.0,
                wy_pos=5.82,
                wall_plane=w_pl_g + dir_gx * 0.036,
                dir_n=dir_gx,
                w_w=0.52,
                w_h=0.50,
                shutters=False,
                casing_rgb=timber_dark,
                trim_rgb=timber_mid,
            )
        self._box((0.0, 7.56, 0.0), (8.45, 0.22, 0.28), timber_dark, parent=piv)

        # 5. Rooftop Cobblestone Chimney Stack with staggered ashlar masonry relief
        self._box((2.05, 7.38, 0.92), (0.94, 1.64, 0.94), stone_wall_mortar, parent=piv)
        for ch_s_idx, ch_dir in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=0.92 + ch_dir * 0.47, out_s=ch_dir, u0=1.62, u1=2.48, y0=6.96, y1=8.16,
                n_rows=4, n_cols=2, base_rgb=stone_mid, seed_tag=98 + ch_s_idx,
                gap_u=0.022, gap_y=0.022, d_out_std=0.016, d_out_boss=0.026,
            )
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=2.05 + ch_dir * 0.47, out_s=ch_dir, u0=0.49, u1=1.35, y0=6.96, y1=8.16,
                n_rows=4, n_cols=2, base_rgb=stone_mid, seed_tag=100 + ch_s_idx,
                gap_u=0.022, gap_y=0.022, d_out_std=0.016, d_out_boss=0.026,
            )
        self._box((2.05, 8.32, 0.92), (1.14, 0.24, 1.14), stone_dark, parent=piv)
        self._box((2.05, 8.46, 0.92), (0.60, 0.12, 0.60), (255, 146, 56), parent=piv_u, emissive=True)

        # 6. Cozy Exterior Details: Ale barrels & firewood stack beside porch (stepped clear of foundation relief)
        for bx, bz in ((3.15, -3.48), (3.68, -3.52)):
            self._box((bx, 0.42, bz), (0.58, 0.82, 0.58), timber_mid, parent=piv)
            self._box((bx, 0.22, bz), (0.62, 0.08, 0.62), iron_col, parent=piv)
            self._box((bx, 0.62, bz), (0.62, 0.08, 0.62), iron_col, parent=piv)
        self._box((-3.20, 0.22, -3.48), (0.95, 0.44, 0.56), timber_dark, parent=piv)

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
        ell_7_3 = _unit_ellipsoid_model(segs=7, rings=3)
        for px, py, pz, rx, ry, rz in base_specs:
            Entity(
                parent=under_batch,
                model=ell_7_3,
                position=(px * sc, py * sc, pz * sc),
                scale=(rx * sc, ry * sc, rz * sc),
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
                model=ell_7_3,
                position=(px * sc, py * sc, pz * sc),
                scale=(rx * sc, ry * sc, rz * sc),
                color=color.white,
            )

        _batch_static_bucket(under_batch, emissive=True)
        _batch_static_bucket(up_batch, emissive=True)
        under_batch.color = color.rgba32(214, 212, 224, 224)
        up_batch.color = color.rgba32(248, 244, 246, 232)

        self._clouds.append((piv, speed, up_batch, under_batch))

    def _populate_props(self) -> None:
        """Place every biome's static props, in order.

        The builders share one generator and draw from it in turn, so reordering them moves scattered props.
        """
        rng = self._props_mesa()
        self._props_borderlands(rng)
        self._props_valley(rng)
        self._props_alpine(rng)
        self._props_taiga(rng)
        self._props_prairie(rng)
        self._props_dwarven(rng)
        self._props_fen(rng)
        self._props_badlands(rng)
        self._props_coast(rng)
        self._props_hollow(rng)
        self._props_caldera(rng)
        self._scatter_valley_alpine_foothill_trees()
        populate_transitional_sub_biomes(self)
        populate_farshore(self)

    def _build_fort_grove_trees(self) -> None:
        """Build each frontier fort's woodcutting grove using the biome's own native tree/flora builders."""
        from world.cemetery_props import _build_dead_tree
        from world.fort_fields import BIOME_GROVE_KIND

        hollow_palettes = (
            ((68, 212, 216), (174, 252, 250)),
            ((162, 92, 236), (236, 188, 255)),
            ((224, 88, 174), (255, 198, 234)),
        )
        for site in OUTPOST_SITES:
            kind = BIOME_GROVE_KIND.get(site.primary_biome, "evergreen_pine")
            for n, item in enumerate(self.data.fort_fields.get(site.site_id, ())):
                if item.kind != "tree":
                    continue
                wx, wz = local_to_world(site, item.x, item.z)
                yaw = (site.rot_deg + item.yaw) % 360.0
                if kind == "coastal_palm":
                    self._add_coastal_palm(
                        wx,
                        wz,
                        sc=item.size * 0.92,
                        lean_deg=10.0 + (n % 5) * 1.4,
                        yaw_deg=(yaw + n * 47.0) % 360.0,
                    )
                elif kind == "dark_forest_tree":
                    self._add_dark_forest_tree(
                        wx,
                        wz,
                        sc=item.size * 0.62,
                        rot_deg=yaw,
                        add_collider=False,
                    )
                elif kind == "taiga_pine":
                    sc = item.size * 1.05
                    self._add_pine(
                        wx,
                        wz,
                        sc=sc,
                        snow=(n % 9) < 5,
                        palette_idx=n,
                        tall_tiers=(sc > 1.20),
                        add_collider=False,
                    )
                elif kind == "evergreen_pine":
                    sc = item.size * 1.05
                    self._add_pine(
                        wx,
                        wz,
                        sc=sc,
                        snow=False,
                        palette_idx=n,
                        tall_tiers=(sc > 1.20),
                        add_collider=False,
                    )
                elif kind == "giant_toadstool":
                    wy = float(sample_terrain_height(wx, wz))
                    cap_rgb, spot_rgb = hollow_palettes[n % len(hollow_palettes)]
                    self._add_giant_bioluminescent_toadstool(
                        wx,
                        wy,
                        wz,
                        item.size * 0.85,
                        cap_rgb,
                        spot_rgb,
                        rot_deg=yaw,
                        variant=n,
                    )
                elif kind == "dead_tree":
                    wy = float(sample_terrain_height(wx, wz))
                    _build_dead_tree(
                        self._box,
                        lambda lx, lz, rot_y, y=0.0, tilt_z=0.0: Entity(
                            parent=self._static_parent(lx, lz, emissive=False),
                            position=(lx, y, lz),
                            rotation=(0.0, rot_y, tilt_z),
                        ),
                        wx,
                        wz,
                        n,
                        size=item.size * 0.95,
                        y=wy - 0.06,
                        lean=float(((n % 5) - 2) * 2.5),
                    )

    def _props_mesa(self):
        """Scatter the props of the Red-Rock Mesa."""
        # =====================================================================
        # 1. RED-ROCK MESA CANYON (South-Central: around (0, 2))
        # =====================================================================
        # Towering Stratified Sandstone Archway outside Sunken Sun Tomb (z = 12.0)
        # Centred over the river; each pier stands on its own dry bank (own ground height) so both
        # foundations read clearly above the terrain and boats can pass between them.
        ax, az = ARCH_CENTER
        P = ARCH_PIER_OFFSET
        pier_ground = [float(sample_terrain_height(wx_, wz_)) for wx_, wz_ in arch_pier_world_positions()]
        ay = max(pier_ground) - 0.20
        arch_piv = Entity(parent=self._static_parent(ax, az, emissive=False), position=(ax, ay, az), rotation_y=ARCH_ROT_Y)
        arch_mortar = (104, 48, 34)
        arch_red = (184, 86, 56)
        arch_ochre = (214, 114, 70)
        arch_buff = (232, 146, 88)
        for p_idx, px_a in enumerate((-P, P)):
            sgn_a = -1.0 if px_a < 0 else 1.0
            # Buried footing down to the bank so the plinth never floats on a sloping shore
            foot_h = max(0.0, 0.0 - (pier_ground[p_idx] - ay)) + 1.2
            self._box((px_a, -foot_h * 0.5 + 0.05, 0.0), (1.48, foot_h, 1.56), arch_mortar, parent=arch_piv)
            # Stepped desert-sandstone pier base plinth
            self._box((px_a, 0.32, 0.0), (1.58, 0.64, 1.66), arch_mortar, parent=arch_piv)
            self._box((px_a, 0.68, 0.0), (1.42, 0.10, 1.50), arch_ochre, parent=arch_piv)
            # Stratified sandstone pier core + staggered masonry/rock relief & corner quoins
            self._box((px_a, 2.18, 0.0), (1.16, 2.90, 1.24), arch_mortar, parent=arch_piv)
            for sx_q in (-1.0, 1.0):
                for sz_q in (-1.0, 1.0):
                    self._add_interlocking_quoins(
                        arch_piv, cx_q=px_a + sx_q * 0.58, cz_q=sz_q * 0.62, sx_s=sx_q, sz_s=sz_q,
                        y0=0.76, y1=3.58, n_rows=6, shades=(arch_ochre, arch_red), seed_tag=160 + p_idx * 4 + (0 if sx_q < 0 else 2) + (0 if sz_q < 0 else 1),
                        arm_long=0.24, arm_short=0.16, proud=0.038, gap_y=0.026,
                    )
            for z_s in (-1.0, 1.0):
                self._add_staggered_wall_panel(
                    arch_piv, axis="z", wall_plane=z_s * 0.62, out_s=z_s,
                    u0=px_a - 0.58, u1=px_a + 0.58, y0=0.76, y1=3.58,
                    n_rows=6, n_cols=2, base_rgb=arch_red, seed_tag=170 + p_idx * 2 + (0 if z_s < 0 else 1),
                    gap_u=0.024, gap_y=0.026, d_out_std=0.020, d_out_boss=0.032,
                    inset_l_even=0.264, inset_l_odd=0.184, inset_r_even=0.264, inset_r_odd=0.184, tone_spread=14,
                )
            for x_s in (-1.0, 1.0):
                self._add_staggered_wall_panel(
                    arch_piv, axis="x", wall_plane=px_a + x_s * 0.58, out_s=x_s,
                    u0=-0.62, u1=0.62, y0=0.76, y1=3.58,
                    n_rows=6, n_cols=2, base_rgb=arch_red, seed_tag=174 + p_idx * 2 + (0 if x_s < 0 else 1),
                    gap_u=0.024, gap_y=0.026, d_out_std=0.020, d_out_boss=0.032,
                    inset_l_even=0.184, inset_l_odd=0.264, inset_r_even=0.184, inset_r_odd=0.264, tone_spread=14,
                )
            # Pier impost capital & corbelled inner arch haunch voussoirs
            self._box((px_a, 3.69, 0.0), (1.38, 0.16, 1.44), arch_ochre, parent=arch_piv)
            self._box((px_a - sgn_a * 0.62, 3.44, 0.0), (0.64, 0.34, 1.16), arch_ochre, rot_z=sgn_a * 24.0, parent=arch_piv)
            self._box((px_a - sgn_a * 1.12, 3.68, 0.0), (0.68, 0.32, 1.12), arch_buff, rot_z=sgn_a * 14.0, parent=arch_piv)
            self._box((px_a - sgn_a * 1.64, 3.66, 0.0), (0.72, 0.30, 1.10), arch_ochre, rot_z=sgn_a * 8.0, parent=arch_piv)
            self._box((px_a - sgn_a * 2.14, 3.66, 0.0), (0.72, 0.30, 1.08), arch_buff, rot_z=sgn_a * 3.0, parent=arch_piv)
        # Stratified sandstone arch span, staggered voussoir relief & carved central keystone
        self._box((0.0, 4.06, 0.0), (2 * P + 1.42, 0.58, 1.30), arch_mortar, parent=arch_piv)
        for z_s in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                arch_piv, axis="z", wall_plane=z_s * 0.65, out_s=z_s,
                u0=-(P + 0.65), u1=P + 0.65, y0=3.80, y1=4.32,
                n_rows=2, n_cols=13, base_rgb=arch_ochre, seed_tag=180 + (0 if z_s < 0 else 1),
                gap_u=0.026, gap_y=0.022, d_out_std=0.020, d_out_boss=0.034, tone_spread=14,
            )
        self._box((0.0, 4.04, 0.0), (0.68, 0.74, 1.44), arch_buff, parent=arch_piv)
        self._box((0.0, 4.46, 0.0), (2 * P + 1.66, 0.18, 1.48), arch_buff, parent=arch_piv)
        self._box((0.0, 4.66, 0.0), (2 * P + 0.10, 0.22, 1.18), arch_red, parent=arch_piv)
        self._box((-0.45, 4.84, 0.0), (5.40, 0.14, 0.88), arch_ochre, parent=arch_piv)

        # Wooden Canyon Crossing Bridge (recessed stringers, pilings, staggered multi-tone canyon planks & rope rails)
        bz = 3.6
        bx = -1.2 - 2.3 * math.sin(bz * 0.19) - 0.06 * bz
        bridge_y = WATER_LEVEL_MESA + 0.54
        mesa_planks = ((158, 104, 62), (172, 116, 70), (142, 92, 54), (164, 110, 66))
        for end_s in (-2.05, 2.05):
            self._box((bx + end_s, bridge_y - 0.16, bz), (0.48, 0.42, 1.56), (138, 68, 48))
        for k_p in (-1.35, 0.0, 1.35):
            for side_p in (-0.48, 0.48):
                self._box((bx + k_p, bridge_y - 0.54, bz + side_p), (0.16, 0.86, 0.16), (92, 58, 36))
        for k in range(-5, 6):
            sag = -0.16 * (1.0 - (k / 5.2) ** 2)
            xc = bx + k * 0.38
            yc = bridge_y + sag
            for z_j in (-0.44, 0.44):
                self._box((xc, yc - 0.076, bz + z_j), (0.40, 0.072, 0.12), (84, 52, 32))
            is_odd = (k % 2 != 0)
            wts = ([0.5, 1.0, 1.0, 0.5] if is_odd else [1.0, 1.0, 1.0])
            z_cur = bz - 0.66
            w_pitch = 1.32 / 3.0
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                seg_w = wt * w_pitch
                zc = z_cur + 0.5 * seg_w
                z_cur += seg_w
                sh_i = (17 + (k + 6) * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((k + c_i) % 2)) % 4
                prev_sh = sh_i
                proud = (((k + 6) * 3 + c_i * 5) % 4 == 1)
                yb = yc - 0.032 if proud else yc - 0.026
                yt = yc + 0.062 if proud else yc + 0.050
                self._box((xc, 0.5 * (yb + yt), zc), (0.348, yt - yb, max(0.09, seg_w - 0.022)), mesa_planks[sh_i])
        for side in (-0.62, 0.62):
            self._box((bx, bridge_y - 0.02, bz + side), (4.16, 0.08, 0.10), (108, 68, 42))
            for px_o, post_h in ((-1.92, 0.72), (0.0, 0.58), (1.92, 0.72)):
                sag_p = -0.16 * (1.0 - (px_o / 1.98) ** 2)
                self._box((bx + px_o, bridge_y + sag_p + post_h * 0.5, bz + side), (0.13, post_h, 0.13), (112, 70, 44))
                self._box((bx + px_o, bridge_y + sag_p + post_h + 0.03, bz + side), (0.17, 0.05, 0.17), (86, 54, 34))
            for r_seg in (-0.96, 0.96):
                tilt_r = -4.5 if r_seg < 0 else 4.5
                self._box((bx + r_seg, bridge_y + 0.50, bz + side), (1.82, 0.065, 0.075), (186, 156, 104), rot_z=tilt_r)
                self._box((bx + r_seg, bridge_y + 0.28, bz + side), (1.80, 0.050, 0.060), (168, 138, 90), rot_z=tilt_r)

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

        self._scatter_south_flats_cacti()

        # Longhorn skulls bleaching among the cacti: hand-spaced (>= 18u apart), some with ribcages
        for sx, sz, rot_d, ribs in (
            (10.0, -10.0, 150.0, True), (-22.0, -3.7, 215.0, False), (29.9, -17.8, 95.0, False),
            (-19.6, 31.7, 185.0, True), (-32.7, 13.3, 250.0, False), (27.6, 11.3, 130.0, True),
            (-26.7, -23.7, 20.0, False),
        ):
            self._add_longhorn_skull(sx, sz, rot_deg=rot_d, with_ribs=ribs)
        return rng

    def _scatter_south_flats_cacti(self) -> None:
        """A few lone cacti, far apart, on the bare flats south of the Sunken Sun Tomb.

        Uses its own generator so the rest of the mesa's props stay where they were.
        """
        rng = np.random.default_rng(7319)
        skulls = ((10.0, -10.0), (29.9, -17.8), (-26.7, -23.7))
        planted: list[tuple[float, float]] = []
        for _ in range(400):
            if len(planted) >= 4:
                break
            cx, cz = float(rng.uniform(-16.0, 54.0)), float(rng.uniform(-50.0, -7.0))
            if any(math.hypot(cx - px, cz - pz) < rng.uniform(16.0, 26.0) for px, pz in planted):
                continue
            if dominant_biome(cx, cz) != "mesa" or in_outpost_clearing(cx, cz):
                continue
            if any(math.hypot(cx - sx, cz - sz) < 2.2 for sx, sz in skulls):
                continue
            # Only on open sand, well away from the cacti and rocks already there
            if any(math.hypot(cx - c.x, cz - c.z) < c.radius + 6.0 for c in self.data.colliders):
                continue
            self._add_cactus(
                cx, cz, sc=float(rng.uniform(0.75, 1.6)), rot_deg=float(rng.uniform(-180.0, 180.0)),
                palette_idx=len(planted), bloom_idx=0 if len(planted) == 1 else -1,
            )
            planted.append((cx, cz))

    def _scatter_valley_alpine_foothill_trees(self) -> None:
        """Sporadic foothill trees around (64, 124), blending west-to-east from Emerald Valley
        broadleaf trees into green pines and then snow-covered alpine pines.

        Uses its own generator so every other biome prop stays where it was.
        """
        rng = np.random.default_rng(64124)
        x_lo, x_hi = 34.0, 92.0
        z_lo, z_hi = 92.0, 150.0
        keep_open = [
            (FAIRE_CENTER[0], FAIRE_CENTER[1], 24.0),
            *((h.x, h.z, 2.5) for h in self.data.herb_nodes),
            *((o.x, o.z, 2.5) for o in self.data.ore_deposits),
            *((m.x, m.z, 2.5) for m in self.data.monsters),
        ]
        planted: list[tuple[float, float]] = []
        for _ in range(900):
            if len(planted) >= 34:
                break
            tx = float(rng.uniform(x_lo, x_hi))
            tz = float(rng.uniform(z_lo, z_hi))
            if in_outpost_clearing(tx, tz) or in_garden_clearing(tx, tz) or in_pond_clearing(tx, tz):
                continue
            ty = float(sample_terrain_height(tx, tz))
            if ty < float(sample_water_level(tx, tz)) + 0.25:
                continue
            if any(math.hypot(tx - px, tz - pz) < 5.0 for px, pz in planted):
                continue
            if any(math.hypot(tx - cx, tz - cz) < rad for cx, cz, rad in keep_open):
                continue
            if any(math.hypot(tx - c.x, tz - c.z) < c.radius + 3.6 for c in self.data.colliders):
                continue
            sc = float(rng.uniform(0.80, 1.85))
            idx = len(planted)
            t_prog = (tx - x_lo) / (x_hi - x_lo) + float(rng.uniform(-0.14, 0.14))
            if t_prog < 0.34:
                self._add_broadleaf_tree(tx, tz, sc=sc * 0.88, palette_idx=idx)
            elif t_prog < 0.68:
                self._add_pine(tx, tz, sc=sc, snow=False, palette_idx=idx, tall_tiers=(sc > 1.4))
            else:
                self._add_pine(tx, tz, sc=sc, snow=True, palette_idx=idx, tall_tiers=(sc > 1.4))
            planted.append((tx, tz))

    def _props_borderlands(self, rng):
        """Scatter the props of the mixed foothill trees between biomes."""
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

    def _props_valley(self, rng):
        """Scatter the props of the Emerald Pine Valley."""
        # =====================================================================
        # 3. EMERALD PINE VALLEY (Far North: around (-6, 82))
        # =====================================================================
        vx, vz = VALLEY_CENTER
        vbz = vz - 1.5
        vbx = vx - 1.0 - 2.4 * math.sin(((vbz - vz) + 2.0) * 0.20)
        vby = WATER_LEVEL_VALLEY + 0.36
        val_planks = ((164, 112, 68), (178, 124, 78), (148, 98, 58), (156, 108, 64))
        for end_s in (-1.72, 1.72):
            self._box((vbx + end_s, vby - 0.08, vbz), (0.52, 0.46, 1.54), (96, 104, 112))
            self._box((vbx + end_s, vby + 0.18, vbz), (0.58, 0.08, 1.60), (122, 130, 138))
        for k in range(-4, 5):
            arch = 0.24 * max(0.0, 1.0 - (k / 4.2) ** 2)
            xc = vbx + k * 0.38
            yc = vby + arch
            for z_j in (-0.44, 0.44):
                self._box((xc, yc - 0.076, vbz + z_j), (0.40, 0.072, 0.12), (92, 58, 36))
            is_odd = (k % 2 != 0)
            wts = ([0.5, 1.0, 1.0, 0.5] if is_odd else [1.0, 1.0, 1.0])
            z_cur = vbz - 0.64
            w_pitch = 1.28 / 3.0
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                seg_w = wt * w_pitch
                zc = z_cur + 0.5 * seg_w
                z_cur += seg_w
                sh_i = (29 + (k + 5) * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((k + c_i) % 2)) % 4
                prev_sh = sh_i
                proud = (((k + 5) * 3 + c_i * 5) % 4 == 2)
                yb = yc - 0.030 if proud else yc - 0.024
                yt = yc + 0.062 if proud else yc + 0.050
                self._box((xc, 0.5 * (yb + yt), zc), (0.346, yt - yb, max(0.09, seg_w - 0.022)), val_planks[sh_i])
        for side in (-0.58, 0.58):
            for px_o in (-1.52, 0.0, 1.52):
                arch_p = 0.24 * max(0.0, 1.0 - (px_o / 1.60) ** 2)
                self._box((vbx + px_o, vby + arch_p + 0.34, vbz + side), (0.13, 0.64, 0.13), (116, 74, 46))
                self._box((vbx + px_o, vby + arch_p + 0.68, vbz + side), (0.17, 0.05, 0.17), (144, 96, 58))
            for r_seg in (-0.76, 0.76):
                tilt_v = 7.5 if r_seg < 0 else -7.5
                self._box((vbx + r_seg, vby + 0.72, vbz + side), (1.46, 0.075, 0.085), (132, 86, 52), rot_z=tilt_v)
                self._box((vbx + r_seg, vby + 0.46, vbz + side), (1.44, 0.055, 0.065), (118, 76, 46), rot_z=tilt_v)

        self._add_cabin(vx - 5.4, vz - 0.5, rot_deg=-20)
        self._add_tavern_exterior(*TAVERN_EXTERIOR_CENTER)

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

        tvx, tvz = TAVERN_EXTERIOR_CENTER
        for k in range(44):
            px = vx + float(rng.uniform(-36.0, 36.0))
            pz = vz + float(rng.uniform(-22.0, 30.0))
            if (
                math.hypot(px - (vx - 5.4), pz - (vz - 0.5)) < 4.5
                or math.hypot(px - tvx, pz - tvz) < 7.2
                or math.hypot(px - tvx, pz - (tvz - 4.2)) < 4.5
            ):
                continue
            sc = float(rng.uniform(0.62, 2.02))
            if in_garden_clearing(px, pz) or in_pond_clearing(px, pz) or in_backyard_clearing(px, pz):  # after the draw, so every other tree stays where it was
                continue
            if k % 3 == 0:
                self._add_broadleaf_tree(px, pz, sc=sc * 0.88, palette_idx=k)
            else:
                self._add_pine(px, pz, sc=sc, snow=False, palette_idx=k, tall_tiers=(sc > 1.4))

        # Valley wildflower patches
        for k in range(42):
            fx = vx + float(rng.uniform(-28.0, 28.0))
            fz = vz + float(rng.uniform(-18.0, 22.0))
            fsc = float(rng.uniform(0.75, 1.45))
            if in_backyard_clearing(fx, fz, margin=0.4):  # after the draw, so every other patch stays where it was
                continue
            self._add_wildflowers(fx, fz, sc=fsc, variant=k % 3)

    def _props_alpine(self, rng):
        """Scatter the props of the Alpine Snow Peaks."""
        # =====================================================================
        # 4. ALPINE SNOW PEAKS (Far East-NE: around (82, 54))
        # =====================================================================
        ax, az = ALPINE_CENTER
        dock_y = WATER_LEVEL_ALPINE + 0.16
        alp_planks = ((132, 88, 56), (146, 98, 64), (118, 78, 48), (126, 86, 58))
        for z_j in (-0.42, 0.42):
            self._box((ax - 4.44, dock_y - 0.072, az - 1.5 + z_j), (2.56, 0.072, 0.12), (76, 50, 32))
        for k in range(7):
            xc = ax - 5.58 + k * 0.38
            is_odd = (k % 2 == 1)
            wts = ([0.5, 1.0, 1.0, 0.5] if is_odd else [1.0, 1.0, 1.0])
            z_cur = az - 1.5 - 0.60
            w_pitch = 1.20 / 3.0
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                seg_w = wt * w_pitch
                zc = z_cur + 0.5 * seg_w
                z_cur += seg_w
                sh_i = (37 + k * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((k + c_i) % 2)) % 4
                prev_sh = sh_i
                proud = ((k * 3 + c_i * 5) % 4 == 1)
                yb = dock_y - 0.028 if proud else dock_y - 0.022
                yt = dock_y + 0.058 if proud else dock_y + 0.046
                self._box((xc, 0.5 * (yb + yt), zc), (0.346, yt - yb, max(0.09, seg_w - 0.020)), alp_planks[sh_i])
        for end in (ax - 5.52, ax - 4.44, ax - 3.36):
            for side in (-0.54, 0.54):
                self._box((end, dock_y - 0.22, az - 1.5 + side), (0.15, 0.68, 0.15), (92, 60, 38))
                if end != ax - 4.44:
                    self._box((end, dock_y + 0.24, az - 1.5 + side), (0.14, 0.34, 0.14), (108, 70, 44))
                    self._box((end, dock_y + 0.43, az - 1.5 + side), (0.17, 0.04, 0.17), (236, 244, 252))
        for side in (-0.54, 0.54):
            self._box((ax - 4.44, dock_y + 0.09, az - 1.5 + side), (2.48, 0.06, 0.09), (98, 64, 40))

        shx, shz = ax + 3.2, az + 4.5
        shy = float(sample_terrain_height(shx, shz))
        self._box((shx, shy + 0.18, shz), (2.2, 0.36, 2.2), (124, 138, 162))
        self._box((shx, shy + 1.25, shz), (0.96, 2.0, 0.58), (102, 122, 152))
        self._box((shx, shy + 1.35, shz), (0.48, 0.78, 0.64), (88, 244, 255), emissive=True)

        # Hermit Ice-Fisher's Cabin (Old Halvar) + Snow-Dusted Roof + Fish-Drying Rack
        hcx, hcz = HERMIT_CABIN_CENTER
        hcy = float(sample_terrain_height(hcx, hcz))
        self._add_cabin(hcx, hcz, rot_deg=65.0, snow_roof=True)
        # Wooden fish-drying rack beside the cabin with hanging frosted silver fish
        rkx, rkz = hcx + 1.9, hcz - 2.3
        rky = float(sample_terrain_height(rkx, rkz))
        self._box((rkx - 0.65, rky + 0.62, rkz), (0.12, 1.24, 0.12), (108, 72, 46))
        self._box((rkx + 0.65, rky + 0.62, rkz), (0.12, 1.24, 0.12), (108, 72, 46))
        self._box((rkx, rky + 1.18, rkz), (1.50, 0.10, 0.10), (128, 86, 54))
        for fi, fox in enumerate((-0.38, 0.0, 0.38)):
            f_rgb = (188, 214, 232) if fi % 2 == 0 else (216, 178, 146)
            self._box((rkx + fox, rky + 0.88, rkz), (0.14, 0.38, 0.08), f_rgb)
            self._box((rkx + fox, rky + 0.64, rkz), (0.20, 0.12, 0.06), (146, 168, 188))
        # Stacked split firewood beside the cabin wall
        self._box((hcx - 1.55, hcy + 0.26, hcz + 1.15), (0.72, 0.50, 0.54), (118, 78, 48), rot_y=20.0)
        self._box((hcx - 1.55, hcy + 0.54, hcz + 1.15), (0.74, 0.10, 0.56), (236, 244, 252), rot_y=20.0)

        # THE STAR SANCTUM: High-Ridge Alpine Stone Observatory with Burnished-Brass Telescope & Celestial Dome
        ssx, ssz = STAR_SANCTUM_CENTER
        ssy = float(sample_terrain_height(ssx, ssz)) - 0.12
        ss_piv = Entity(parent=self._static_parent(ssx, ssz, emissive=False), position=(ssx, ssy, ssz), rotation_y=-35.0)
        ss_piv_u = Entity(parent=self._static_parent(ssx, ssz, emissive=True), position=(ssx, ssy, ssz), rotation_y=-35.0)
        obs_mortar = (44, 52, 68)
        obs_dark = (68, 78, 98)
        obs_mid = (106, 118, 140)
        obs_light = (154, 166, 188)
        obs_pale = (186, 198, 218)
        dome_navy = (28, 40, 92)
        dome_mid = (40, 56, 118)
        dome_shadow = (18, 24, 58)
        brass_dark = (156, 120, 44)
        brass = (212, 172, 74)
        brass_hi = (244, 210, 108)
        snow_c = (238, 244, 252)

        # 1. Deep mountain ashlar foundation skirt + staggered granite terrace pavers (zero floating corners on slope)
        self._box((0.0, -1.15, 0.0), (5.92, 2.50, 5.92), obs_mortar, parent=ss_piv)
        self._box((0.0, -1.16, 0.0), (5.84, 2.46, 5.84), obs_dark, rot_y=45.0, parent=ss_piv)
        for s_idx, sx_f in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                ss_piv, axis="x", wall_plane=sx_f * 2.96, out_s=sx_f,
                u0=-2.54, u1=2.54, y0=-0.62, y1=0.06,
                n_rows=2, n_cols=6, base_rgb=obs_dark, seed_tag=190 + s_idx,
                gap_u=0.030, gap_y=0.026, d_out_std=0.022, d_out_boss=0.036, tone_spread=11,
            )
            self._add_staggered_wall_panel(
                ss_piv, axis="z", wall_plane=sx_f * 2.96, out_s=sx_f,
                u0=-2.54, u1=2.54, y0=-0.62, y1=0.06,
                n_rows=2, n_cols=6, base_rgb=obs_dark, seed_tag=192 + s_idx,
                gap_u=0.030, gap_y=0.026, d_out_std=0.022, d_out_boss=0.036, tone_spread=11,
            )
        self._box((0.0, 0.22, 0.0), (5.82, 0.34, 5.82), obs_dark, parent=ss_piv)
        self._box((0.0, 0.21, 0.0), (5.74, 0.30, 5.74), obs_mid, rot_y=45.0, parent=ss_piv)
        # Upper octagonal-framed terrace plinth + staggered frost-granite terrace pavers
        self._box((0.0, 0.54, 0.0), (4.64, 0.30, 4.64), obs_mortar, parent=ss_piv)
        self._box((0.0, 0.53, 0.0), (4.56, 0.28, 4.56), obs_mid, rot_y=45.0, parent=ss_piv)
        paver_cols = (obs_mid, obs_light, (94, 106, 128), (128, 140, 162))
        n_tp = 6
        tp_span = 4.36
        tp_pitch = tp_span / float(n_tp)
        for rz_t in range(n_tp):
            zc_t = -0.5 * tp_span + (rz_t + 0.5) * tp_pitch
            odd_t = (rz_t % 2 == 1)
            wts_t = ([0.5] + [1.0] * (n_tp - 1) + [0.5]) if odd_t else ([1.0] * n_tp)
            x_cur_t = -0.5 * tp_span
            prev_tsh = -1
            for cx_t, wt_t in enumerate(wts_t):
                sw_t = wt_t * tp_pitch
                xc_t = x_cur_t + 0.5 * sw_t
                x_cur_t += sw_t
                t_sh = (31 + rz_t * 7 + cx_t * 11) % 4
                if cx_t > 0 and t_sh == prev_tsh:
                    t_sh = (t_sh + 1 + ((rz_t + cx_t) % 2)) % 4
                prev_tsh = t_sh
                self._box(
                    (xc_t, 0.706, zc_t),
                    (max(0.12, sw_t - 0.030), 0.032, tp_pitch - 0.030),
                    paver_cols[t_sh],
                    parent=ss_piv,
                )
        # Front (-Z) stepped granite observatory approach stairs
        self._box((0.0, 0.50, -2.54), (1.84, 0.20, 0.48), obs_light, parent=ss_piv)
        self._box((0.0, 0.34, -2.88), (2.04, 0.18, 0.48), obs_mid, parent=ss_piv)

        # 2. Main Observatory Stone Tower Shaft (y in [0.72, 4.34]) with Staggered Ashlar, Quoins & Chamfer Pilasters
        hx_tw = 1.66
        self._box((0.0, 2.53, 0.0), (hx_tw * 2.0, 3.62, hx_tw * 2.0), obs_mortar, parent=ss_piv)
        # Angled 45-degree corner chamfer buttress pilasters (sized strictly inside cardinal faces at center & proud at corners)
        self._box((0.0, 2.53, 0.0), (3.14, 3.58, 3.14), obs_dark, rot_y=45.0, parent=ss_piv)
        tq_long, tq_short, tq_gap = 0.30, 0.18, 0.026
        for q_i, (sx_t, sz_t) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                ss_piv, cx_q=sx_t * hx_tw, cz_q=sz_t * hx_tw, sx_s=sx_t, sz_s=sz_t,
                y0=0.76, y1=4.28, n_rows=7, shades=(obs_pale, obs_light), seed_tag=195 + q_i,
                arm_long=tq_long, arm_short=tq_short, proud=0.044, gap_y=tq_gap,
            )
        for f_idx, (ax_tw, sgn_tw) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
            in_ev = (tq_long if ax_tw == "z" else tq_short) + tq_gap
            in_od = (tq_short if ax_tw == "z" else tq_long) + tq_gap
            self._add_staggered_wall_panel(
                ss_piv, axis=ax_tw, wall_plane=sgn_tw * hx_tw, out_s=sgn_tw,
                u0=-hx_tw, u1=hx_tw, y0=0.76, y1=4.28,
                n_rows=7, n_cols=4, base_rgb=obs_mid, seed_tag=200 + f_idx,
                gap_u=tq_gap, gap_y=tq_gap, d_out_std=0.022, d_out_boss=0.036,
                inset_l_even=in_ev, inset_l_odd=in_od, inset_r_even=in_ev, inset_r_odd=in_od, tone_spread=12,
            )
        # Framed planked Sanctum Heavy Brass-Bound Oak Door on Front (-Z) face + 3 Tall Celestial Windows on E/N/W faces
        self._box((0.0, 1.56, -hx_tw - 0.060), (1.14, 1.68, 0.08), obs_pale, parent=ss_piv)
        self._box((0.0, 2.46, -hx_tw - 0.085), (1.28, 0.12, 0.13), brass, parent=ss_piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=ss_piv),
            axis="z", u_c=0.0, y_c=1.52, n_ref=-hx_tw - 0.100, out_s=-1.0,
            door_w=0.92, door_h=1.56, wood_rgb=(54, 42, 34), batten_rgb=obs_dark,
            iron_rgb=brass_dark, hardware_rgb=brass_hi, seed_tag=83,
        )
        for wy_ang in (0.0, 90.0, 180.0, 270.0):
            win_y = 3.30 if wy_ang == 180.0 else 2.74
            win_h = 0.88 if wy_ang == 180.0 else 1.34
            wrad = math.radians(wy_ang)
            s_a, c_a = math.sin(wrad), math.cos(wrad)
            r_frame = hx_tw + 0.075
            r_glass = hx_tw + 0.118
            r_mull = hx_tw + 0.140
            self._box((s_a * r_frame, win_y, c_a * r_frame), (0.72, win_h + 0.18, 0.07), obs_pale, rot_y=wy_ang, parent=ss_piv)
            self._box((s_a * (r_frame + 0.03), win_y + win_h * 0.5 + 0.14, c_a * (r_frame + 0.03)), (0.84, 0.10, 0.14), brass, rot_y=wy_ang, parent=ss_piv)
            self._box((s_a * (r_frame + 0.03), win_y - win_h * 0.5 - 0.13, c_a * (r_frame + 0.03)), (0.86, 0.09, 0.15), obs_light, rot_y=wy_ang, parent=ss_piv)
            self._box((s_a * r_glass, win_y, c_a * r_glass), (0.52, win_h, 0.024), (242, 184, 78), rot_y=wy_ang, parent=ss_piv_u, emissive=True)
            for py_g in (-win_h * 0.24, win_h * 0.24):
                for px_g in (-0.13, 0.13):
                    gx_w = s_a * (r_glass + 0.016) + c_a * px_g
                    gz_w = c_a * (r_glass + 0.016) - s_a * px_g
                    self._box((gx_w, win_y + py_g, gz_w), (0.19, win_h * 0.36, 0.016), (255, 238, 152), rot_y=wy_ang, parent=ss_piv_u, emissive=True)
            self._box((s_a * r_mull, win_y, c_a * r_mull), (0.05, win_h + 0.02, 0.022), brass_dark, rot_y=wy_ang, parent=ss_piv)
            self._box((s_a * (r_mull + 0.014), win_y, c_a * (r_mull + 0.014)), (0.54, 0.05, 0.022), brass_dark, rot_y=wy_ang, parent=ss_piv)

        # 3. Corbelled Stone Observatory Gallery Deck (y = 4.50) & Wrought-Brass Balustrade Railing
        for cb_o in (-1.20, 0.0, 1.20):
            for sgn_c in (-1.0, 1.0):
                self._box((cb_o, 4.24, sgn_c * 1.84), (0.24, 0.22, 0.36), obs_pale, parent=ss_piv)
                self._box((sgn_c * 1.84, 4.24, cb_o), (0.36, 0.22, 0.24), obs_pale, parent=ss_piv)
        self._box((0.0, 4.48, 0.0), (4.24, 0.28, 4.24), obs_light, parent=ss_piv)
        self._box((0.0, 4.47, 0.0), (4.16, 0.24, 4.16), obs_pale, rot_y=45.0, parent=ss_piv)
        self._box((0.0, 4.64, 0.0), (3.86, 0.04, 3.86), brass_dark, parent=ss_piv)  # Brass dome rotation track ring!
        # Open-work wrought-brass gallery posts & double rails
        for sgn_r in (-1.0, 1.0):
            for p_off in (-1.96, -0.98, 0.0, 0.98, 1.96):
                self._box((p_off, 4.86, sgn_r * 2.02), (0.08, 0.48, 0.08), brass_dark, parent=ss_piv)
                if abs(p_off) < 1.90:
                    self._box((sgn_r * 2.02, 4.86, p_off), (0.08, 0.48, 0.08), brass_dark, parent=ss_piv)
            self._box((0.0, 5.12, sgn_r * 2.02), (4.14, 0.06, 0.09), brass_hi, parent=ss_piv)
            self._box((0.0, 4.88, sgn_r * 2.02), (4.06, 0.04, 0.06), brass, parent=ss_piv)
            self._box((sgn_r * 2.02, 5.12, 0.0), (0.09, 0.06, 4.02), brass_hi, parent=ss_piv)
            self._box((sgn_r * 2.02, 4.88, 0.0), (0.06, 0.04, 3.94), brass, parent=ss_piv)

        # 4. Ribbed Midnight-Navy Split Celestial Dome with Stepped Curvature, Brass Meridian Ribs & Shutter Rails
        for d_side in (-1.0, 1.0):
            # Stepped curved dome shell halves flanking the open zenith observing slot (x in [-0.52, +0.52])
            self._box((d_side * 1.16, 5.12, 0.0), (1.28, 0.88, 3.44), dome_navy, parent=ss_piv)
            self._box((d_side * 1.14, 5.13, 0.0), (1.22, 0.84, 3.36), dome_shadow, rot_y=d_side * 22.0, parent=ss_piv)
            self._box((d_side * 1.04, 5.84, 0.0), (1.06, 0.62, 3.02), dome_mid, parent=ss_piv)
            self._box((d_side * 0.90, 6.38, 0.0), (0.86, 0.48, 2.48), dome_navy, parent=ss_piv)
            self._box((d_side * 0.78, 6.76, 0.0), (0.64, 0.30, 1.82), dome_mid, parent=ss_piv)
            # Burnished-brass shutter track arch rails & transverse meridian ribs
            self._box((d_side * 0.54, 5.62, 0.0), (0.09, 1.82, 3.52), brass, parent=ss_piv)
            self._box((d_side * 0.54, 6.72, 0.0), (0.11, 0.42, 2.54), brass_hi, parent=ss_piv)
            self._box((d_side * 1.82, 4.92, 0.0), (0.08, 0.14, 3.50), brass, parent=ss_piv)
            for rib_z, rib_h in ((-1.18, 1.36), (0.0, 1.58), (1.18, 1.36)):
                self._box((d_side * 1.34, 4.72 + rib_h * 0.5, rib_z), (0.98, rib_h, 0.09), brass, parent=ss_piv)
            # Frost & snow drift settled cleanly on upper dome crown
            self._box((d_side * 0.82, 6.94, -0.14), (0.46, 0.07, 1.24), snow_c, parent=ss_piv)
        # Rear (-Z) recessed dome shutter pocket & dark starry interior cavity
        self._box((0.0, 5.48, -1.44), (0.96, 1.56, 0.68), dome_shadow, parent=ss_piv)
        self._box((0.0, 5.36, 0.08), (0.94, 1.34, 2.36), (14, 18, 38), parent=ss_piv)

        # 5. Monumental Burnished-Brass ("Yellow") Grand Celestial Refractor Telescope
        # Dressed granite central pier + brass degree azimuth circle + sculpted equatorial fork yoke
        self._box((0.0, 5.38, 0.16), (1.02, 1.52, 1.02), obs_dark, parent=ss_piv)
        self._box((0.0, 6.18, 0.16), (1.18, 0.14, 1.18), brass_dark, parent=ss_piv)
        self._box((0.0, 6.30, 0.24), (1.68, 0.18, 0.56), brass, parent=ss_piv)
        for yk_x in (-0.74, 0.74):
            sgn_y = -1.0 if yk_x < 0 else 1.0
            self._box((yk_x, 6.82, 0.34), (0.22, 1.24, 0.38), brass, parent=ss_piv)
            self._box((yk_x + sgn_y * 0.13, 6.82, 0.34), (0.06, 1.08, 0.24), brass_dark, parent=ss_piv)
            # Engraved brass declination setting-circle dial & trunnion cap on each fork arm
            self._box((yk_x + sgn_y * 0.16, 7.25, 0.36), (0.08, 0.48, 0.48), brass_hi, parent=ss_piv)
            self._box((yk_x + sgn_y * 0.22, 7.25, 0.36), (0.06, 0.22, 0.22), brass_dark, rot_x=45.0, parent=ss_piv)
        self._box((0.0, 7.25, 0.36), (1.42, 0.24, 0.24), brass_dark, parent=ss_piv)
        # Declined steel counterweight shaft + dual stepped burnished-brass balance weights & locking collars
        self._box((0.0, 6.68, -0.88), (0.16, 0.16, 2.28), obs_pale, rot_x=56.0, parent=ss_piv)
        for cw_y, cw_z, cw_w in ((6.24, -1.17, 0.72), (5.92, -1.39, 0.82)):
            self._box((0.0, cw_y, cw_z), (cw_w, cw_w, 0.20), brass, rot_x=56.0, parent=ss_piv)
            self._box((0.0, cw_y, cw_z), (cw_w * 0.94, cw_w * 0.94, 0.16), brass_dark, rot_x=56.0, rot_z=45.0, parent=ss_piv)
            self._box((0.0, cw_y, cw_z), (0.26, 0.26, 0.26), brass_hi, rot_x=56.0, parent=ss_piv)

        # Pivoted 7.6u-long multi-ringed octagonal burnished-brass & midnight-enamel optical tube aimed skyward (-34 deg)
        tele_piv = Entity(parent=ss_piv, position=(0.0, 7.25, 0.36), rotation_x=-34.0)
        tele_piv_u = Entity(parent=ss_piv_u, position=(0.0, 7.25, 0.36), rotation_x=-34.0)

        def _emit_tube_seg(z_c: float, r_w: float, z_len: float, col_card: tuple[int, int, int], col_diag: tuple[int, int, int]) -> None:
            # True non-coplanar octagonal cross-section: cardinal prism + slightly shorter/wider-distinct 45-deg prism
            self._box((0.0, 0.0, z_c), (r_w, r_w * 0.44, z_len), col_card, parent=tele_piv)
            self._box((0.0, 0.0, z_c), (r_w * 0.44, r_w, z_len - 0.016), col_card, parent=tele_piv)
            self._box((0.0, 0.0, z_c), (r_w * 0.98, r_w * 0.42, z_len - 0.032), col_diag, rot_z=45.0, parent=tele_piv)
            self._box((0.0, 0.0, z_c), (r_w * 0.42, r_w * 0.98, z_len - 0.048), col_diag, rot_z=45.0, parent=tele_piv)

        def _emit_brass_band(z_c: float, r_w: float, z_len: float, col_b: tuple[int, int, int]) -> None:
            self._box((0.0, 0.0, z_c), (r_w, r_w * 0.46, z_len), col_b, parent=tele_piv)
            self._box((0.0, 0.0, z_c), (r_w * 0.46, r_w, z_len - 0.012), col_b, parent=tele_piv)
            self._box((0.0, 0.0, z_c), (r_w * 0.98, r_w * 0.44, z_len - 0.024), brass_dark, rot_z=45.0, parent=tele_piv)
            self._box((0.0, 0.0, z_c), (r_w * 0.44, r_w * 0.98, z_len - 0.036), brass_dark, rot_z=45.0, parent=tele_piv)

        # Breech cell, rack-and-pinion brass focuser drawtube, dual focusing handwheels & 90-deg star-diagonal eyepiece!
        _emit_brass_band(-1.52, 1.12, 0.22, brass_dark)
        _emit_tube_seg(-2.12, 0.62, 1.04, brass, brass_dark)
        _emit_brass_band(-2.66, 0.72, 0.14, brass_hi)
        self._box((0.0, 0.0, -2.96), (0.32, 0.32, 0.52), obs_dark, parent=tele_piv)
        # Dual brass focusing handwheels flanking the focuser
        self._box((0.0, -0.22, -2.52), (0.76, 0.07, 0.07), brass_dark, parent=tele_piv)
        for fw_x in (-0.40, 0.40):
            self._box((fw_x, -0.22, -2.52), (0.06, 0.28, 0.28), brass_hi, parent=tele_piv)
            self._box((fw_x, -0.22, -2.52), (0.04, 0.24, 0.24), brass_dark, rot_x=45.0, parent=tele_piv)
        # Angled star-diagonal prism housing & glowing ocular eyepiece at the breech
        self._box((0.0, 0.18, -3.22), (0.28, 0.36, 0.28), brass_dark, parent=tele_piv)
        self._box((0.0, 0.44, -3.22), (0.24, 0.20, 0.24), brass_hi, parent=tele_piv)
        self._box((0.0, 0.56, -3.22), (0.16, 0.05, 0.16), (146, 232, 255), parent=tele_piv_u, emissive=True)

        # Stage 1: Heavy primary cradle saddle barrel (midnight-navy enamel framed by 3 riveted burnished-brass rings + ribs)
        _emit_tube_seg(-0.46, 1.18, 1.94, (36, 50, 110), (26, 38, 88))
        for bz_r in (-1.34, -0.46, 0.44):
            _emit_brass_band(bz_r, 1.30, 0.20, brass)
        for sx_rib, sy_rib in ((-0.61, 0.0), (0.61, 0.0), (0.0, -0.61)):
            self._box((sx_rib, sy_rib, -0.46), (0.07, 0.07, 1.88), brass_dark, parent=tele_piv)

        # Stage 2: Gleaming fluted burnished-brass main optical tube (3 stepped brass bays + antique-bronze stiffening bands)
        _emit_tube_seg(1.16, 1.06, 1.24, brass, brass_dark)
        _emit_brass_band(1.80, 1.16, 0.16, brass_hi)
        _emit_tube_seg(2.44, 1.02, 1.16, brass_hi, brass)
        _emit_brass_band(3.04, 1.20, 0.20, brass_dark)
        for ang_fl in (0.0, 90.0, 180.0, 270.0):
            rf = math.radians(ang_fl)
            self._box((math.cos(rf) * 0.54, math.sin(rf) * 0.54, 1.80), (0.055, 0.055, 2.38), brass_hi, parent=tele_piv)

        # Stage 3: Flared burnished-brass objective dew-shield hood, dark optical baffle & multi-tier cyan doublet lens!
        _emit_tube_seg(3.74, 1.34, 1.24, brass, brass_hi)
        _emit_brass_band(4.32, 1.46, 0.18, brass_hi)
        self._box((0.0, 0.0, 4.24), (1.16, 1.16, 0.14), (16, 20, 34), parent=tele_piv)
        self._box((0.0, 0.0, 4.34), (1.06, 0.46, 0.06), (64, 186, 242), parent=tele_piv_u, emissive=True)
        self._box((0.0, 0.0, 4.35), (0.46, 1.06, 0.06), (64, 186, 242), parent=tele_piv_u, emissive=True)
        self._box((0.0, 0.0, 4.36), (0.98, 0.44, 0.06), (108, 224, 255), rot_z=45.0, parent=tele_piv_u, emissive=True)
        self._box((0.0, 0.0, 4.37), (0.44, 0.98, 0.06), (108, 224, 255), rot_z=45.0, parent=tele_piv_u, emissive=True)
        self._box((0.18, 0.18, 4.41), (0.28, 0.28, 0.04), (234, 252, 255), rot_z=45.0, parent=tele_piv_u, emissive=True)

        # Parallel top-mounted brass Finder Scope on twin ring-clamp stalks + slow-motion tangent rod below
        for fz_b in (0.12, 2.02):
            self._box((0.0, 0.72, fz_b), (0.12, 0.34, 0.12), obs_dark, parent=tele_piv)
            self._box((0.0, 0.92, fz_b), (0.38, 0.38, 0.10), brass_dark, parent=tele_piv)
        self._box((0.0, 0.92, 1.08), (0.28, 0.28, 2.64), brass_hi, parent=tele_piv)
        self._box((0.0, 0.92, 1.08), (0.26, 0.26, 2.58), brass, rot_z=45.0, parent=tele_piv)
        self._box((0.0, 0.92, 2.42), (0.34, 0.34, 0.12), brass_dark, parent=tele_piv)
        self._box((0.0, 0.92, 2.49), (0.22, 0.22, 0.05), (156, 238, 255), parent=tele_piv_u, emissive=True)
        self._box((0.46, -0.52, -0.82), (0.05, 0.05, 1.96), brass, parent=tele_piv)

        # Front star-chart lectern & multi-ring brass armillary astrolabe beside Astrid's terrace spot
        self._box((0.0, 0.78, -2.14), (0.72, 0.12, 0.62), obs_light, parent=ss_piv)
        self._box((0.0, 1.12, -2.14), (0.48, 0.58, 0.42), obs_dark, parent=ss_piv)
        self._box((0.0, 1.44, -2.14), (0.74, 0.08, 0.56), brass_dark, rot_x=18.0, parent=ss_piv)
        self._box((0.0, 1.50, -2.13), (0.58, 0.03, 0.42), (242, 232, 204), rot_x=18.0, parent=ss_piv)
        self._box((0.0, 1.82, -2.14), (0.52, 0.52, 0.06), brass_hi, rot_z=45.0, parent=ss_piv)
        self._box((0.0, 1.82, -2.14), (0.06, 0.48, 0.48), brass, rot_x=32.0, parent=ss_piv)
        self._box((0.0, 1.82, -2.14), (0.18, 0.18, 0.18), (255, 226, 122), parent=ss_piv_u, emissive=True)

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
            if (
                math.hypot(px - (ax - 3.8), pz - (az - 7.0)) < 4.5
                or math.hypot(px - shx, pz - shz) < 3.5
                or math.hypot(px - hcx, pz - hcz) < 5.5
                or math.hypot(px - ssx, pz - ssz) < 7.0
                or math.hypot(px - 148.0, pz - 131.0) < 2.8
            ):
                continue
            sc = float(rng.uniform(0.60, 2.05))
            self._add_pine(px, pz, sc=sc, snow=True, palette_idx=k, tall_tiers=(sc > 1.42))

        # Dense secluded snow-pine grove isolating the remote NW Yeti Stalker ridge away from people & activity
        yx, yz = YETI_LAIR_CENTER
        for k in range(18):
            ang = (k / 18.0) * math.tau + float(rng.uniform(-0.14, 0.14))
            rad = float(rng.uniform(4.8, 12.5))
            tx_y = yx + math.cos(ang) * rad
            tz_y = yz + math.sin(ang) * rad
            if math.hypot(tx_y - hcx, tz_y - hcz) < 7.0 or math.hypot(tx_y - ssx, tz_y - ssz) < 8.0:
                continue
            sc = float(rng.uniform(1.15, 2.25))
            self._add_pine(tx_y, tz_y, sc=sc, snow=True, palette_idx=k, tall_tiers=(sc > 1.38))

        # Alpine frostbells & winter berry shrubs
        for k in range(28):
            fx = ax + float(rng.uniform(-20.0, 22.0))
            fz = az + float(rng.uniform(-18.0, 20.0))
            self._add_wildflowers(fx, fz, sc=float(rng.uniform(0.75, 1.35)), variant=3)

    def _props_taiga(self, rng):
        """Scatter the props of the Boreal Taiga."""
        # =====================================================================
        # 5. BOREAL TAIGA (Far SE: snow-covered forest extending South from Alpine Peaks!)
        # =====================================================================
        ax, az = ALPINE_CENTER  # the spruce corridor runs down from the Alpine peaks
        tx, tz = TAIGA_CENTER
        t_creek_x = tx + 1.8 + 2.6 * math.sin(-1.5 * 0.16)
        t_bridge_y = WATER_LEVEL_TAIGA + 0.44
        taiga_planks = ((118, 80, 50), (130, 90, 58), (104, 70, 44), (112, 78, 52))
        for end_s in (-2.28, 2.28):
            self._box((t_creek_x + end_s, t_bridge_y - 0.10, tz), (0.52, 0.44, 1.62), (88, 96, 108))
            self._box((t_creek_x + end_s, t_bridge_y + 0.15, tz), (0.56, 0.06, 1.66), (232, 242, 252))
        for k in range(11):
            u = (k / 10.0) * 2.0 - 1.0
            by_p = t_bridge_y + 0.14 * max(0.0, 1.0 - u * u)
            xc = t_creek_x - 2.10 + k * 0.42
            for z_j in (-0.48, 0.48):
                self._box((xc, by_p - 0.076, tz + z_j), (0.44, 0.072, 0.12), (72, 48, 30))
            is_odd = (k % 2 == 1)
            wts = ([0.5, 1.0, 1.0, 0.5] if is_odd else [1.0, 1.0, 1.0])
            z_cur = tz - 0.68
            w_pitch = 1.36 / 3.0
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                seg_w = wt * w_pitch
                zc = z_cur + 0.5 * seg_w
                z_cur += seg_w
                sh_i = (43 + k * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((k + c_i) % 2)) % 4
                prev_sh = sh_i
                proud = ((k * 3 + c_i * 5) % 4 == 2)
                yb = by_p - 0.030 if proud else by_p - 0.024
                yt = by_p + 0.060 if proud else by_p + 0.048
                self._box((xc, 0.5 * (yb + yt), zc), (0.382, yt - yb, max(0.09, seg_w - 0.022)), taiga_planks[sh_i])
        for side in (-0.64, 0.64):
            for px_o in (-2.05, 0.0, 2.05):
                arch_t = 0.14 * max(0.0, 1.0 - (px_o / 2.10) ** 2)
                self._box((t_creek_x + px_o, t_bridge_y + arch_t + 0.32, tz + side), (0.14, 0.60, 0.14), (88, 58, 36))
                self._box((t_creek_x + px_o, t_bridge_y + arch_t + 0.64, tz + side), (0.18, 0.045, 0.18), (232, 242, 252))
            for r_seg in (-1.02, 1.02):
                tilt_t = 3.6 if r_seg < 0 else -3.6
                self._box((t_creek_x + r_seg, t_bridge_y + 0.56, tz + side), (1.96, 0.075, 0.085), (96, 64, 40), rot_z=tilt_t)
                self._box((t_creek_x + r_seg, t_bridge_y + 0.34, tz + side), (1.94, 0.055, 0.065), (84, 54, 34), rot_z=tilt_t)

        # Boreal Trapper's Cabin (snow-dusted roof!)
        tlx, tlz = tx - 7.5, tz - 5.5
        self._add_cabin(tlx, tlz, rot_deg=24.0, snow_roof=True)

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

        # Winter frostbells & snowy bushes across the Taiga floor
        for k in range(28):
            fx = tx + float(rng.uniform(-24.0, 24.0))
            fz = tz + float(rng.uniform(-24.0, 24.0))
            self._add_wildflowers(fx, fz, sc=float(rng.uniform(0.75, 1.30)), variant=3)

    def _props_prairie(self, rng):
        """Scatter the props of the Golden Prairie."""
        # =====================================================================
        # 6. GOLDEN PRAIRIE (Oregon-Trail wildflower grassland separating Mesa from cooler biomes!)
        # =====================================================================
        prx, prz = PRAIRIE_CENTER
        wx_w, wz_w = prx + 2.5, prz + 2.0
        wy_w = float(sample_terrain_height(wx_w, wz_w))
        wagon_piv = Entity(parent=self._static_parent(wx_w, wz_w, emissive=False), position=(wx_w, wy_w, wz_w), rotation_y=28.0)
        # Oregon-Trail Conestoga Wagon: iron-rimmed spoked wheels, staggered planked wagon box & ribbed canvas hoop-top!
        w_shadow = (62, 38, 22)
        w_oak = (128, 82, 48)
        w_trim = (94, 58, 34)
        w_iron = (48, 50, 58)
        w_brass = (186, 152, 78)
        # Undercarriage axle bolsters & central reach beam
        for wz_ax in (-1.02, 1.02):
            self._box((0.0, 0.48, wz_ax), (1.88, 0.12, 0.14), w_trim, parent=wagon_piv)
        self._box((0.0, 0.50, 0.0), (0.14, 0.10, 2.34), w_shadow, parent=wagon_piv)
        # 4 sculpted spoked wooden wheels with iron tire rims (crossed spokes on distinct X planes — zero Z-fighting)
        for wx_o in (-0.98, 0.98):
            out_wx = -1.0 if wx_o < 0 else 1.0
            for wz_o, wh_r in ((-1.02, 0.50), (1.02, 0.44)):
                d_wh = wh_r * 2.0
                # Outer iron tire ring & inner oak felloe blocks (4 rim segments + 4 bevel segments)
                for ang_r in (0.0, 45.0):
                    self._box((wx_o, wh_r, wz_o), (0.10, d_wh, d_wh * 0.42), w_iron, rot_x=ang_r, parent=wagon_piv)
                    self._box((wx_o, wh_r, wz_o), (0.10, d_wh * 0.42, d_wh), w_iron, rot_x=ang_r, parent=wagon_piv)
                    self._box((wx_o + out_wx * 0.012, wh_r, wz_o), (0.09, d_wh * 0.88, d_wh * 0.36), w_trim, rot_x=ang_r, parent=wagon_piv)
                    self._box((wx_o + out_wx * 0.012, wh_r, wz_o), (0.09, d_wh * 0.36, d_wh * 0.88), w_trim, rot_x=ang_r, parent=wagon_piv)
                # Stepped wooden spokes + iron-banded wheel hub
                self._box((wx_o - out_wx * 0.010, wh_r, wz_o), (0.045, d_wh * 0.82, 0.065), w_oak, parent=wagon_piv)
                self._box((wx_o + out_wx * 0.008, wh_r, wz_o), (0.045, 0.065, d_wh * 0.82), w_oak, parent=wagon_piv)
                self._box((wx_o - out_wx * 0.002, wh_r, wz_o), (0.040, d_wh * 0.80, 0.058), w_oak, rot_x=45.0, parent=wagon_piv)
                self._box((wx_o + out_wx * 0.016, wh_r, wz_o), (0.040, 0.058, d_wh * 0.80), w_oak, rot_x=45.0, parent=wagon_piv)
                self._box((wx_o + out_wx * 0.018, wh_r, wz_o), (0.18, 0.24, 0.24), w_trim, parent=wagon_piv)
                self._box((wx_o + out_wx * 0.095, wh_r, wz_o), (0.06, 0.14, 0.14), w_brass, parent=wagon_piv)

        # Recessed dark planked wagon box core + staggered horizontal oak sideboards & vertical exterior ribs
        self._box((0.0, 0.88, 0.0), (1.68, 0.62, 3.04), w_shadow, parent=wagon_piv)
        for s_idx, sx_w in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                wagon_piv, axis="x", wall_plane=sx_w * 0.84, out_s=sx_w,
                u0=-1.48, u1=1.48, y0=0.60, y1=1.16,
                n_rows=3, n_cols=3, base_rgb=w_oak, seed_tag=110 + s_idx,
                gap_u=0.020, gap_y=0.018, d_out_std=0.018, d_out_boss=0.028, tone_spread=12,
            )
            for rz_rib in (-1.36, -0.46, 0.46, 1.36):
                self._box((sx_w * 0.888, 0.89, rz_rib), (0.044, 0.64, 0.085), w_trim, parent=wagon_piv)
            self._box((sx_w * 0.885, 1.20, 0.0), (0.065, 0.065, 3.12), w_trim, parent=wagon_piv)
            # Side-mounted tool box (left) & iron-hooped water keg (right)
            if sx_w < 0:
                self._box((sx_w * 0.99, 0.84, 0.0), (0.18, 0.24, 0.68), w_trim, parent=wagon_piv)
                self._box((sx_w * 1.09, 0.88, 0.0), (0.03, 0.06, 0.14), w_iron, parent=wagon_piv)
            else:
                self._box((sx_w * 1.02, 0.86, -0.15), (0.28, 0.34, 0.28), (138, 88, 52), parent=wagon_piv)
                self._box((sx_w * 1.02, 0.76, -0.15), (0.30, 0.04, 0.30), w_iron, parent=wagon_piv)
                self._box((sx_w * 1.02, 0.96, -0.15), (0.30, 0.04, 0.30), w_iron, parent=wagon_piv)
        # Planked front driver's seat/footboard (+Z) and chained rear tailgate (-Z)
        for z_idx, sz_w in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                wagon_piv, axis="z", wall_plane=sz_w * 1.52, out_s=sz_w,
                u0=-0.80, u1=0.80, y0=0.60, y1=1.16,
                n_rows=3, n_cols=2, base_rgb=w_oak, seed_tag=112 + z_idx,
                gap_u=0.020, gap_y=0.018, d_out_std=0.018, d_out_boss=0.028, tone_spread=12,
            )
        self._box((0.0, 1.18, 1.58), (1.56, 0.08, 0.34), w_trim, parent=wagon_piv)
        self._box((0.0, 0.88, 1.76), (1.36, 0.07, 0.26), w_oak, rot_x=18.0, parent=wagon_piv)
        for ch_x in (-0.64, 0.64):
            self._box((ch_x, 1.04, -1.565), (0.05, 0.26, 0.04), w_iron, parent=wagon_piv)

        # Ribbed Canvas Conestoga Hoop-Top (5 canvas bays separated by recessed seam folds & wooden hoop ribs)
        canvas_shades = ((242, 232, 206), (234, 222, 194), (246, 238, 214), (226, 214, 186))
        self._box((0.0, 1.66, 0.0), (1.60, 0.86, 2.86), (178, 164, 138), parent=wagon_piv)
        n_bays = 5
        bay_z0 = -1.42
        bay_pitch = 2.84 / float(n_bays)
        for b_i in range(n_bays):
            zc_b = bay_z0 + (b_i + 0.5) * bay_pitch
            blen = bay_pitch - 0.036
            c_main = canvas_shades[b_i % 4]
            c_mid = canvas_shades[(b_i + 1) % 4]
            c_top = canvas_shades[(b_i + 2) % 4]
            self._box((0.0, 1.62, zc_b), (1.74, 0.82, blen), c_main, parent=wagon_piv)
            self._box((0.0, 2.11, zc_b), (1.44, 0.32, blen - 0.012), c_mid, parent=wagon_piv)
            self._box((0.0, 2.33, zc_b), (0.96, 0.18, blen - 0.024), c_top, parent=wagon_piv)
        for h_i in range(n_bays + 1):
            hz_r = bay_z0 + h_i * bay_pitch
            self._box((0.0, 1.63, hz_r), (1.78, 0.80, 0.030), (198, 182, 152), parent=wagon_piv)
            self._box((0.0, 2.12, hz_r), (1.48, 0.30, 0.030), (192, 176, 146), parent=wagon_piv)
            self._box((0.0, 2.34, hz_r), (1.00, 0.16, 0.030), (186, 170, 140), parent=wagon_piv)
        # Wooden wagon draft tongue, doubletree crossbar & hooped supply barrel beside the camp
        self._box((0.0, 0.52, 2.22), (0.12, 0.12, 1.56), (112, 72, 44), parent=wagon_piv)
        self._box((0.0, 0.54, 1.82), (1.28, 0.08, 0.10), w_trim, parent=wagon_piv)
        self._box((-1.42, 0.34, 0.45), (0.52, 0.68, 0.52), (138, 88, 52), rot_y=15, parent=wagon_piv)
        self._box((-1.42, 0.18, 0.45), (0.55, 0.06, 0.55), w_iron, rot_y=15, parent=wagon_piv)
        self._box((-1.42, 0.50, 0.45), (0.55, 0.06, 0.55), w_iron, rot_y=15, parent=wagon_piv)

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

        # Scattered wind-swept golden-oak & cottonwood trees dotting the prairie horizon
        for k in range(16):
            tx_p = prx + float(rng.uniform(-40.0, 42.0))
            tz_p = prz + float(rng.uniform(-34.0, 38.0))
            if math.hypot(tx_p - wx_w, tz_p - wz_w) < 7.0 or math.hypot(tx_p - (prx - 4.0), tz_p - (prz - 6.0)) < 6.0:
                continue
            self._add_broadleaf_tree(tx_p, tz_p, sc=float(rng.uniform(0.85, 1.45)), palette_idx=(0 if k % 2 == 0 else 3))

    def _props_dwarven(self, rng):
        """Scatter the props of the Dwarven Mountains."""
        # =====================================================================
        # 7. DWARVEN MOUNTAINS (Expansive SW Mountain Range ~2x Mesa size!)
        # =====================================================================
        dx, dz = DWARVEN_CENTER
        # 7a. Ironpeak Minehead (shared Echoing Caverns exterior builder)
        mhx, mhz = CAVERNS_EXTERIOR_CENTER
        mhy = float(sample_terrain_height(mhx, mhz))
        mh_piv = Entity(parent=self._static_parent(mhx, mhz, emissive=False), position=(mhx, mhy, mhz), rotation_y=CAVERNS_EXTERIOR_ROT)
        mh_u = Entity(parent=self._static_parent(mhx, mhz, emissive=True), position=(mhx, mhy, mhz), rotation_y=CAVERNS_EXTERIOR_ROT)
        emit_echoing_caverns_exterior(self._make_exterior_emitter(mh_piv, mh_u))

        # 7b. Wooden-Tie & Iron-Rail Minecart Tracks leading smoothly out from Ironpeak Minehead
        def _add_rail_polyline(
            stations: list[tuple[float, float]],
            gauge: float = 0.42,
            y_start: float | None = None,
        ) -> None:
            n_pts = len(stations)
            if n_pts < 2:
                return
            # Compute cumulative arc length, smooth tangents, and rail-center heights at every station
            cum_s = [0.0]
            for i in range(1, n_pts):
                cum_s.append(cum_s[-1] + math.hypot(stations[i][0] - stations[i - 1][0], stations[i][1] - stations[i - 1][1]))
            tangents: list[tuple[float, float]] = []
            for i in range(n_pts):
                if i == 0:
                    vx, vz = stations[1][0] - stations[0][0], stations[1][1] - stations[0][1]
                elif i == n_pts - 1:
                    vx, vz = stations[-1][0] - stations[-2][0], stations[-1][1] - stations[-2][1]
                else:
                    v0x, v0z = stations[i][0] - stations[i - 1][0], stations[i][1] - stations[i - 1][1]
                    v1x, v1z = stations[i + 1][0] - stations[i][0], stations[i + 1][1] - stations[i][1]
                    l0 = max(1e-6, math.hypot(v0x, v0z))
                    l1 = max(1e-6, math.hypot(v1x, v1z))
                    vx, vz = v0x / l0 + v1x / l1, v0z / l0 + v1z / l1
                vl = max(1e-6, math.hypot(vx, vz))
                tangents.append((vx / vl, vz / vl))

            rail_ys: list[float] = []
            for i, (sx, sz) in enumerate(stations):
                base_y = float(sample_terrain_height(sx, sz)) + 0.11
                if y_start is not None and cum_s[i] < 3.0:
                    t_b = cum_s[i] / 3.0
                    sm = t_b * t_b * (3.0 - 2.0 * t_b)
                    ry = max(base_y, y_start * (1.0 - sm) + base_y * sm)
                else:
                    ry = base_y
                rail_ys.append(ry)

            left_pts: list[tuple[float, float, float]] = []
            right_pts: list[tuple[float, float, float]] = []
            for i, ((sx, sz), (tx, tz), ry) in enumerate(zip(stations, tangents, rail_ys)):
                # Right-hand horizontal normal to tangent (tx, tz)
                nx, nz = tz, -tx
                left_pts.append((sx - gauge * nx, ry, sz - gauge * nz))
                right_pts.append((sx + gauge * nx, ry, sz + gauge * nz))

            for i in range(n_pts - 1):
                x0, z0 = stations[i]
                x1, z1 = stations[i + 1]
                y0, y1 = rail_ys[i], rail_ys[i + 1]
                mx, my, mz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
                h_len = math.hypot(x1 - x0, z1 - z0)
                ang = math.degrees(math.atan2(x1 - x0, z1 - z0))
                pitch_x = -math.degrees(math.atan2(y1 - y0, max(0.15, h_len)))
                # Deepened wooden sleeper tie resting cleanly beneath the twin rails
                self._box(
                    (mx, my - 0.145, mz),
                    (1.22, 0.22, 0.20),
                    (102, 68, 42),
                    rot_x=pitch_x,
                    rot_y=ang,
                )
                # Continuous endpoint-to-endpoint twin iron rail bars (alternating 4mm thickness prevents Z-fighting)
                rail_h = 0.056 if i % 2 == 0 else 0.060
                for side_pts in (left_pts, right_pts):
                    ax, ay, az = side_pts[i]
                    bx, by, bz = side_pts[i + 1]
                    rdx, rdy, rdz = bx - ax, by - ay, bz - az
                    rh = math.hypot(rdx, rdz)
                    rlen = math.hypot(rh, rdy)
                    rang = math.degrees(math.atan2(rdx, rdz))
                    rpitch = -math.degrees(math.atan2(rdy, max(0.05, rh)))
                    self._box(
                        (0.5 * (ax + bx), 0.5 * (ay + by), 0.5 * (az + bz)),
                        (0.084, rail_h, rlen + 0.012),
                        (138, 146, 158),
                        rot_x=rpitch,
                        rot_y=rang,
                    )

        # Main minehead track: starts flush with the Echoing Caverns threshold rails (local z=1.94, y=0.185),
        # exits straight at CAVERNS_EXTERIOR_ROT (36 deg), curves smoothly (R=6.0) clockwise into the rail yard
        mh_rot = math.radians(CAVERNS_EXTERIOR_ROT)
        mh_fwd = (math.sin(mh_rot), math.cos(mh_rot))
        mh_right = (math.cos(mh_rot), -math.sin(mh_rot))
        main_ang = math.atan2(12.5 - 2.0, -7.5 - (-4.6))  # ~105.35 deg ESE toward rail yard
        main_dir = (math.sin(main_ang), math.cos(main_ang))
        p_thresh = (mhx + 1.94 * mh_fwd[0], mhz + 1.94 * mh_fwd[1])
        p_arc0 = (p_thresh[0] + 0.80 * mh_fwd[0], p_thresh[1] + 0.80 * mh_fwd[1])
        arc_r = 6.0
        arc_cx = p_arc0[0] + arc_r * mh_right[0]
        arc_cz = p_arc0[1] + arc_r * mh_right[1]
        main_stations: list[tuple[float, float]] = [p_thresh, p_arc0]
        n_arc_segs = 9
        for ai in range(1, n_arc_segs + 1):
            th = mh_rot + (main_ang - mh_rot) * (ai / n_arc_segs)
            main_stations.append((arc_cx - arc_r * math.cos(th), arc_cz + arc_r * math.sin(th)))
        p_arc1 = main_stations[-1]
        for si in range(1, 13):
            main_stations.append((p_arc1[0] + si * main_dir[0], p_arc1[1] + si * main_dir[1]))
        # Extend final bay rails straight into the Dwarven Minecart Dispatch Station up to the buffer stop
        main_stations.append((p_arc1[0] + 12.82 * main_dir[0], p_arc1[1] + 12.82 * main_dir[1]))
        main_stations.append((p_arc1[0] + 13.64 * main_dir[0], p_arc1[1] + 13.64 * main_dir[1]))

        _add_rail_polyline(main_stations, gauge=0.42, y_start=mhy + 0.185)

        # 7b-ii. Dwarven Minecart Dispatch & Receiving Station (straddling the rail yard terminus)
        st_x = p_arc1[0] + 12.60 * main_dir[0]
        st_z = p_arc1[1] + 12.60 * main_dir[1]
        st_y = float(sample_terrain_height(st_x, st_z))
        st_rot = math.degrees(main_ang)
        st_piv = Entity(parent=self._static_parent(st_x, st_z, emissive=False), position=(st_x, st_y, st_z), rotation_y=st_rot)
        st_u = Entity(parent=self._static_parent(st_x, st_z, emissive=True), position=(st_x, st_y, st_z), rotation_y=st_rot)
        st_gran_dark = (68, 72, 82)
        st_gran_mid = (98, 104, 116)
        st_gran_light = (128, 134, 146)
        st_oak_dark = (74, 48, 28)
        st_oak_mid = (108, 72, 42)
        st_oak_light = (134, 92, 56)
        st_iron = (44, 48, 56)
        st_brass = (212, 170, 72)
        st_slate = (58, 66, 78)
        st_slate_alt = (72, 80, 94)

        # Gravel/granite track-bay ballast pad & raised ashlar loading platform (x in [+0.82, +2.46])
        self._box((0.0, 0.025, 0.0), (1.76, 0.05, 3.60), st_gran_dark, parent=st_piv)
        self._box((1.64, 0.34, 0.0), (1.64, 0.68, 3.56), st_gran_dark, parent=st_piv)
        # Staggered granite ashlar facing along platform sides
        self._add_staggered_wall_panel(
            st_piv, axis="x", wall_plane=0.82, out_s=-1.0,
            u0=-1.74, u1=1.74, y0=0.04, y1=0.66,
            n_rows=2, n_cols=5, base_rgb=st_gran_mid, seed_tag=731,
            gap_u=0.025, gap_y=0.022, d_out_std=0.022, d_out_boss=0.036, tone_spread=14,
        )
        self._add_staggered_wall_panel(
            st_piv, axis="x", wall_plane=2.46, out_s=1.0,
            u0=-1.74, u1=1.74, y0=0.04, y1=0.66,
            n_rows=2, n_cols=5, base_rgb=st_gran_mid, seed_tag=732,
            gap_u=0.025, gap_y=0.022, d_out_std=0.022, d_out_boss=0.036, tone_spread=14,
        )
        # Timber platform deck coping & outer wooden loading steps
        self._box((1.64, 0.71, 0.0), (1.74, 0.07, 3.66), st_oak_mid, parent=st_piv)
        self._box((2.64, 0.24, 0.0), (0.34, 0.48, 1.32), st_gran_mid, parent=st_piv)
        self._box((2.92, 0.12, 0.0), (0.30, 0.24, 1.32), st_gran_light, parent=st_piv)

        # Heavy oak-and-iron railway buffer stop at the back of the bay (local z = +1.22)
        for bx_s in (-0.54, 0.54):
            self._box((bx_s, 0.46, 1.24), (0.20, 0.88, 0.20), st_oak_dark, parent=st_piv)
            self._box((bx_s, 0.44, 1.54), (0.16, 0.84, 0.16), st_oak_dark, rot_x=34.0, parent=st_piv)
            self._box((bx_s, 0.58, 1.04), (0.24, 0.24, 0.08), st_iron, parent=st_piv)
            self._box((bx_s, 0.58, 0.985), (0.12, 0.12, 0.04), st_brass, parent=st_piv)
        self._box((0.0, 0.58, 1.14), (1.46, 0.28, 0.18), st_oak_light, parent=st_piv)
        self._box((0.0, 0.58, 1.24), (1.50, 0.10, 0.04), st_iron, parent=st_piv)

        # Four iron-strapped oak canopy posts, knee braces & upper timber frame
        for px_s in (-1.02, 2.38):
            for pz_s in (-1.62, 1.62):
                py_base = 0.74 if px_s > 0 else 0.0
                ph_post = 3.12 - py_base
                self._box((px_s, py_base + 0.11, pz_s), (0.34, 0.22, 0.34), st_iron, parent=st_piv)
                self._box((px_s, py_base + ph_post * 0.5, pz_s), (0.26, ph_post, 0.26), st_oak_mid, parent=st_piv)
                self._box((px_s, 2.05, pz_s), (0.30, 0.08, 0.30), st_iron, parent=st_piv)
                # Diagonal knee brace inward along Z
                kz_dir = -1.0 if pz_s > 0 else 1.0
                self._box((px_s, 2.74, pz_s + kz_dir * 0.34), (0.16, 0.68, 0.16), st_oak_dark, rot_x=kz_dir * 38.0, parent=st_piv)
        # Longitudinal eave beams & transverse tie beams
        for px_s in (-1.02, 2.38):
            self._box((px_s, 3.14, 0.0), (0.28, 0.24, 3.74), st_oak_light, parent=st_piv)
        for pz_s in (-1.62, 0.0, 1.62):
            self._box((0.68, 3.12, pz_s), (3.66, 0.22, 0.22), st_oak_dark, parent=st_piv)

        # Pitched A-frame slate-shingle canopy roof (Z-axis ridge at x = +0.68, pitch = 24 deg)
        # Per construct-buildings sign law: -X half uses rot_z = -24, +X half uses rot_z = +24
        roof_pitch = 24.0
        roof_half = 2.24
        y_apex = 4.20
        half_dx = 0.5 * roof_half * math.cos(math.radians(roof_pitch))
        half_dy = 0.5 * roof_half * math.sin(math.radians(roof_pitch))
        for side_r in (-1.0, 1.0):
            rcx = 0.68 + side_r * half_dx
            rcy = y_apex - half_dy
            self._box((rcx, rcy, 0.0), (roof_half, 0.12, 4.10), st_slate, rot_z=side_r * roof_pitch, parent=st_piv, catches_snow=True)
            # Stepped slate shingle courses proud of roof deck (+0.07u along roof normal)
            nx_r = side_r * math.sin(math.radians(roof_pitch))
            ny_r = math.cos(math.radians(roof_pitch))
            for c_i in range(3):
                frac = -0.32 + c_i * 0.32
                sx_c = rcx + side_r * frac * roof_half * math.cos(math.radians(roof_pitch)) + nx_r * 0.075
                sy_c = rcy - frac * roof_half * math.sin(math.radians(roof_pitch)) + ny_r * 0.075
                self._box((sx_c, sy_c, 0.0), (0.58, 0.045, 4.02), st_slate_alt if c_i % 2 == 0 else st_gran_dark, rot_z=side_r * roof_pitch, parent=st_piv, catches_snow=True)
        # Heavy ridge beam capping the apex + gable infill strips at front & back
        self._box((0.68, y_apex + 0.06, 0.0), (0.30, 0.20, 4.18), st_oak_dark, parent=st_piv)
        for pz_g in (-1.62, 1.62):
            self._box((0.68, 3.40, pz_g), (2.30, 0.32, 0.16), st_oak_mid, parent=st_piv)
            self._box((0.68, 3.68, pz_g), (1.16, 0.26, 0.16), st_oak_mid, parent=st_piv)

        # Hanging brass station lantern at the front archway (z = -1.62) & platform dispatch signal post
        self._box((0.68, 2.88, -1.62), (0.06, 0.28, 0.06), st_iron, parent=st_piv)
        self._box((0.68, 2.70, -1.62), (0.30, 0.07, 0.30), st_brass, parent=st_piv)
        self._box((0.68, 2.50, -1.62), (0.22, 0.32, 0.22), (255, 214, 96), parent=st_u, emissive=True)
        self._box((0.68, 2.31, -1.62), (0.28, 0.06, 0.28), st_iron, parent=st_piv)

        # Railway switch lever & glowing amber dispatch signal lamp on platform front corner
        self._box((1.06, 0.84, -1.32), (0.28, 0.20, 0.36), st_iron, parent=st_piv)
        self._box((1.06, 1.18, -1.24), (0.07, 0.64, 0.07), st_iron, rot_x=-26.0, parent=st_piv)
        self._box((1.06, 1.48, -1.09), (0.14, 0.12, 0.14), st_brass, parent=st_piv)
        self._box((1.08, 1.56, -1.56), (0.12, 1.68, 0.12), st_oak_dark, parent=st_piv)
        self._box((1.08, 2.46, -1.56), (0.22, 0.22, 0.22), (255, 178, 62), parent=st_u, emissive=True)

        # Platform ore crates & dispatch tally desk
        self._box((1.72, 1.06, 0.72), (0.72, 0.64, 0.68), st_oak_mid, rot_y=8.0, parent=st_piv)
        self._box((1.72, 0.88, 0.72), (0.76, 0.06, 0.72), st_iron, rot_y=8.0, parent=st_piv)
        self._box((1.72, 1.24, 0.72), (0.76, 0.06, 0.72), st_iron, rot_y=8.0, parent=st_piv)
        self._box((1.70, 1.46, 0.72), (0.28, 0.22, 0.26), (218, 128, 72), rot_y=28.0, parent=st_piv)
        self._box((1.76, 0.98, -0.45), (0.56, 0.48, 0.54), st_oak_dark, rot_y=-12.0, parent=st_piv)
        self._box((1.76, 1.28, -0.45), (0.24, 0.18, 0.24), (246, 198, 62), rot_y=18.0, parent=st_piv)

        # Solid colliders for the raised loading platform and rear buffer stop (front track bay stays open!)
        st_cos = math.cos(main_ang)
        st_sin = math.sin(main_ang)
        plat_wx = st_x + 1.64 * st_cos
        plat_wz = st_z - 1.64 * st_sin
        self.data.add_box_collider(plat_wx, plat_wz, 0.88, 1.84, st_rot)
        buf_wx = st_x + 1.28 * st_sin
        buf_wz = st_z + 1.28 * st_cos
        self.data.add_box_collider(buf_wx, buf_wz, 0.82, 0.34, st_rot)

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
            (dx + 0.72, dz + 0.65, 105.4, (246, 198, 62)),   # Gold-laden cart near Minehead curve exit
            (dx + 8.24, dz - 1.42, 105.4, (218, 128, 72)),   # Copper-laden cart in Rail Yard
            (dx + 16.5, dz + 11.5, -32.0, (246, 198, 62)),   # Outpost gold cart toward Mesa pass
        ]
        for mcx, mcz, mrot, mrgb in minecart_spots:
            _add_minecart(mcx, mcz, mrot, mrgb)

        # 7d. Stratified Granite Boulders & Craggy Mountain Rock Slabs across the expansive 2x-sized region
        def _add_dwarven_boulder(bx_d: float, bz_d: float, sc: float, rot_deg: float, add_col: bool = False) -> None:
            by_d = float(sample_terrain_height(bx_d, bz_d))
            bp = Entity(parent=self._static_parent(bx_d, bz_d, emissive=False), position=(bx_d, by_d, bz_d), rotation_y=rot_deg)
            c_deep = (66, 70, 80)
            c_dark = (84, 88, 98)
            c_mid = (106, 110, 122)
            c_light = (132, 136, 148)
            c_vein = (154, 140, 118)
            # Stepped stratified granite core & weathered shoulder ledges (every tier cleanly separated in X/Y/Z)
            self._box((0.0, 0.38 * sc, 0.0), (1.36 * sc, 0.78 * sc, 1.18 * sc), c_deep, parent=bp, catches_snow=True)
            self._box((0.0, 0.24 * sc, 0.0), (1.46 * sc, 0.42 * sc, 1.28 * sc), c_dark, parent=bp)
            self._box((-0.08 * sc, 0.54 * sc, 0.04 * sc), (1.18 * sc, 0.34 * sc, 1.02 * sc), c_mid, parent=bp, catches_snow=True)
            # Proud fractured side ribs & strata plates breaking up the flat rock flanks
            self._box((0.06 * sc, 0.40 * sc, 0.62 * sc), (0.76 * sc, 0.48 * sc, 0.14 * sc), c_mid, parent=bp)
            self._box((-0.24 * sc, 0.28 * sc, -0.62 * sc), (0.68 * sc, 0.44 * sc, 0.14 * sc), c_light, parent=bp)
            self._box((0.72 * sc, 0.34 * sc, -0.10 * sc), (0.14 * sc, 0.46 * sc, 0.66 * sc), c_light, parent=bp)
            self._box((-0.72 * sc, 0.44 * sc, 0.14 * sc), (0.14 * sc, 0.38 * sc, 0.58 * sc), c_mid, parent=bp)
            # Angled craggy crown boulders + subtle warm ironstone/quartz vein accent
            self._box((0.30 * sc, 0.78 * sc, -0.18 * sc), (0.76 * sc, 0.56 * sc, 0.72 * sc), c_light, rot_y=28, parent=bp, catches_snow=True)
            self._box((-0.36 * sc, 0.32 * sc, 0.30 * sc), (0.68 * sc, 0.50 * sc, 0.64 * sc), c_dark, rot_y=-22, parent=bp, catches_snow=True)
            self._box((-0.18 * sc, 0.79 * sc, 0.16 * sc), (0.56 * sc, 0.18 * sc, 0.48 * sc), c_vein, rot_y=-14, parent=bp, catches_snow=True)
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
            # Keep boulders clear of the minecarts and the main minehead rail line
            if any(math.hypot(bx_d - mcx, bz_d - mcz) < 3.6 for mcx, mcz, _, _ in minecart_spots):
                continue
            if any(math.hypot(bx_d - tx, bz_d - tz) < 2.2 for tx, tz in main_stations):
                continue
            if math.hypot(bx_d - st_x, bz_d - st_z) < 4.8:
                continue
            sc = float(rng.uniform(0.85, 2.35))
            _add_dwarven_boulder(bx_d, bz_d, sc=sc, rot_deg=float(rng.uniform(0.0, 180.0)), add_col=(sc >= 1.35))

        # Scattered smaller mountain rocks & ironstone scree clusters
        for k in range(95):
            rx_d = dx + float(rng.uniform(-58.0, 54.0))
            rz_d = dz + float(rng.uniform(-56.0, 54.0))
            if math.hypot(rx_d - mhx, rz_d - mhz) < 5.0:
                continue
            if any(math.hypot(rx_d - tx, rz_d - tz) < 1.5 for tx, tz in main_stations):
                continue
            if math.hypot(rx_d - st_x, rz_d - st_z) < 4.2:
                continue
            ry_d = float(sample_terrain_height(rx_d, rz_d))
            rsc = float(rng.uniform(0.42, 0.95))
            r_rgb = (96, 100, 110) if k % 3 == 0 else ((122, 116, 110) if k % 3 == 1 else (78, 82, 92))
            self._box((rx_d, ry_d + 0.16 * rsc, rz_d), (0.68 * rsc, 0.36 * rsc, 0.56 * rsc), r_rgb, rot_y=float(rng.uniform(0, 180)), catches_snow=True)

    def _props_fen(self, rng):
        """Scatter the props of the Lantern Fen."""
        # =====================================================================
        # 8. LANTERN FEN (NW: Boardwalk Network, Stilt-House, Sunken Bell-Shrine, Bog-Witch Clearing & Mist)
        # =====================================================================
        fen_x, fen_z = FEN_CENTER
        fen_by = WATER_LEVEL_FEN + 0.44
        stx, stz = FEN_STILT_HOUSE_CENTER
        bs_x, bs_z = BELL_SHRINE_EXTERIOR_CENTER
        wcx, wcz = FEN_WITCH_CLEARING_CENTER

        # 8a. Staggered Swamp-Timber Boardwalk Network, Pilings, Stringers & Marsh Lantern Posts
        self._add_fen_boardwalk(fen_x, fen_z, fen_by)

        # 8b. Old Wick's Lamplighter's Stilt-House (staggered weathered planks, mossy foundation & shingle roof)
        self._add_fen_stilt_house(stx, stz, fen_by)

        # 8c. Sunken Bell-Shrine Exterior (tilted Romanesque ashlar masonry, interlocking quoins & submerged plinth)
        self._add_sunken_bell_shrine_exterior(bs_x, bs_z)

        # 8d. BOG-WITCH'S CAULDRON CLEARING (bubbling emerald cauldron, crooked driftwood awning & spotted toadstool ring)
        wcy = float(sample_terrain_height(wcx, wcz))
        # Cast-iron cauldron over glowing embers + bubbling emerald brew
        self._box((wcx, wcy + 0.18, wcz), (1.65, 0.22, 1.65), (68, 52, 38), rot_y=22)
        self._box((wcx, wcy + 0.34, wcz), (1.05, 0.22, 1.05), (255, 118, 36), emissive=True)
        self._box((wcx, wcy + 0.78, wcz), (1.32, 0.86, 1.32), (38, 42, 46))
        self._box((wcx, wcy + 1.24, wcz), (1.46, 0.14, 1.46), (48, 52, 58))
        self._box((wcx, wcy + 1.28, wcz), (1.12, 0.12, 1.12), (76, 242, 126), emissive=True)
        self._box((wcx + 0.22, wcy + 1.56, wcz - 0.15), (0.24, 0.24, 0.24), (124, 255, 162), emissive=True)
        self._box((wcx - 0.26, wcy + 1.82, wcz + 0.18), (0.18, 0.18, 0.18), (124, 255, 162), emissive=True)
        # Crooked driftwood & moss awning behind the cauldron + potion stump
        self._box((wcx + 2.2, wcy + 1.45, wcz + 1.8), (0.24, 2.9, 0.24), (78, 56, 38), rot_z=8)
        self._box((wcx + 0.4, wcy + 1.35, wcz + 2.6), (0.24, 2.7, 0.24), (78, 56, 38), rot_z=-6)
        self._box((wcx + 1.3, wcy + 2.75, wcz + 2.2), (3.2, 0.24, 2.4), (58, 96, 56), rot_x=-14, rot_y=-18)
        self._box((wcx - 1.8, wcy + 0.42, wcz + 1.4), (0.85, 0.84, 0.85), (84, 62, 44))  # Potion stump
        self._box((wcx - 1.95, wcy + 0.96, wcz + 1.35), (0.18, 0.28, 0.18), (92, 242, 146), emissive=True)
        self._box((wcx - 1.62, wcy + 0.94, wcz + 1.52), (0.16, 0.24, 0.16), (224, 96, 242), emissive=True)
        # Ring of spotted crimson & amber swamp toadstools around the clearing (bulbous stem, gills & raised warts!)
        for ti in range(7):
            tang = ti * (math.tau / 7.0) + 0.4
            tx_m = wcx + math.cos(tang) * 3.1
            tz_m = wcz + math.sin(tang) * 3.1
            ty_m = float(sample_terrain_height(tx_m, tz_m))
            tsc = 0.75 + (ti % 3) * 0.25
            self._box((tx_m, ty_m + 0.08 * tsc, tz_m), (0.24 * tsc, 0.18 * tsc, 0.24 * tsc), (212, 202, 178))
            self._box((tx_m, ty_m + 0.27 * tsc, tz_m), (0.17 * tsc, 0.46 * tsc, 0.17 * tsc), (238, 230, 206))
            self._box((tx_m, ty_m + 0.46 * tsc, tz_m), (0.38 * tsc, 0.06 * tsc, 0.38 * tsc), (196, 184, 158), rot_y=45.0)
            cap_c = (206, 48, 42) if ti % 2 == 0 else (232, 148, 48)
            cap_hi = (228, 72, 64) if ti % 2 == 0 else (246, 176, 72)
            self._box((tx_m, ty_m + 0.54 * tsc, tz_m), (0.58 * tsc, 0.16 * tsc, 0.58 * tsc), cap_c)
            self._box((tx_m, ty_m + 0.55 * tsc, tz_m), (0.54 * tsc, 0.14 * tsc, 0.54 * tsc), cap_c, rot_y=45.0)
            self._box((tx_m, ty_m + 0.65 * tsc, tz_m), (0.36 * tsc, 0.10 * tsc, 0.36 * tsc), cap_hi)
            self._box((tx_m + 0.10 * tsc, ty_m + 0.71 * tsc, tz_m + 0.07 * tsc), (0.09 * tsc, 0.045 * tsc, 0.09 * tsc), (246, 240, 222))
            self._box((tx_m - 0.21 * tsc, ty_m + 0.63 * tsc, tz_m - 0.08 * tsc), (0.08 * tsc, 0.04 * tsc, 0.08 * tsc), (246, 240, 222))

        # Cypress / weeping swamp trees with angled buttress knees, textured bark & hanging Spanish moss curtains
        for k in range(34):
            cx_f = fen_x + float(rng.uniform(-34.0, 34.0))
            cz_f = fen_z + float(rng.uniform(-32.0, 32.0))
            if (
                math.hypot(cx_f - fen_x, cz_f - fen_z) < 8.5
                or math.hypot(cx_f - stx, cz_f - stz) < 7.5
                or math.hypot(cx_f - bs_x, cz_f - bs_z) < 8.5
                or math.hypot(cx_f - wcx, cz_f - wcz) < 7.0
                or math.hypot(cx_f - (fen_x - 7.6), cz_f - (fen_z + 5.2)) < 5.5
            ):
                continue
            cy_f = float(sample_terrain_height(cx_f, cz_f))
            sc = float(rng.uniform(0.85, 1.55))
            c_piv = Entity(parent=self._static_parent(cx_f, cz_f, emissive=False), position=(cx_f, cy_f, cz_f), rotation_y=(k * 43.0) % 360.0)
            # Flared buttressed cypress trunk + bark ridges + angled bough limbs
            self._box((0.0, 0.38 * sc, 0.0), (1.06 * sc, 0.78 * sc, 1.06 * sc), (64, 52, 40), parent=c_piv)
            self._box((0.0, 0.34 * sc, 0.0), (1.14 * sc, 0.62 * sc, 0.64 * sc), (56, 44, 34), rot_y=45.0, parent=c_piv)
            self._box((0.0, 1.50 * sc, 0.0), (0.58 * sc, 2.85 * sc, 0.58 * sc), (82, 66, 50), parent=c_piv)
            self._box((0.0, 1.48 * sc, 0.0), (0.64 * sc, 2.50 * sc, 0.22 * sc), (66, 52, 38), parent=c_piv)
            self._box((0.55 * sc, 2.55 * sc, 0.12 * sc), (1.05 * sc, 0.22 * sc, 0.24 * sc), (72, 56, 42), rot_z=18.0, parent=c_piv)
            self._box((-0.52 * sc, 2.68 * sc, -0.14 * sc), (0.98 * sc, 0.20 * sc, 0.22 * sc), (66, 52, 38), rot_z=-20.0, parent=c_piv)
            # Multi-tier beveled mossy swamp canopy + hanging Spanish moss curtains
            # Tier tops/sides are staggered >=0.11*sc apart (flat tops 3.40 / 3.51 / 3.63 / 3.86; +X faces 1.375 / 1.225)
            # so no two canopy slabs share a coplanar face and the treetops never shimmer/Z-fight.
            self._box((0.0, 3.02 * sc, 0.0), (2.75 * sc, 0.76 * sc, 2.75 * sc), _FEN_CANOPY[0], parent=c_piv)
            self._box((0.0, 3.12 * sc, 0.0), (2.52 * sc, 0.78 * sc, 2.52 * sc), _FEN_CANOPY[1], rot_y=45.0, parent=c_piv)
            self._box((0.40 * sc, 3.36 * sc, 0.35 * sc), (1.65 * sc, 0.54 * sc, 1.65 * sc), _FEN_CANOPY[2], parent=c_piv)
            self._box((-0.42 * sc, 3.58 * sc, -0.25 * sc), (1.75 * sc, 0.56 * sc, 1.75 * sc), _FEN_CANOPY[3], rot_y=28.0, parent=c_piv)
            for mx_o, mz_o, mh_o in ((-0.98, 0.78, 1.42), (0.88, -0.88, 1.28), (-0.78, -0.86, 1.50), (0.95, 0.64, 1.34), (0.12, 1.12, 1.18)):
                self._box((mx_o * sc, 2.04 * sc, mz_o * sc), (0.15 * sc, mh_o * sc, 0.15 * sc), _FEN_MOSS, parent=c_piv)
            self.data.add_collider(cx_f, cz_f, 0.50 * sc)

        # 8e. Atmospheric Fen Details: cypress knees, partially sunken rowboats, rotting logs & low marsh mist
        for k in range(28):
            kx_f = fen_x + float(rng.uniform(-28.0, 28.0))
            kz_f = fen_z + float(rng.uniform(-26.0, 26.0))
            if float(sample_terrain_height(kx_f, kz_f)) < WATER_LEVEL_FEN + 0.08:
                kh = float(rng.uniform(0.35, 0.82))
                self._box((kx_f, WATER_LEVEL_FEN + kh * 0.42, kz_f), (0.20, kh, 0.20), (84, 66, 48))
        # Partially sunken mossy rowboats & rotting swamp logs
        for rx_b, rz_b, ry_b in ((fen_x - 16.5, fen_z - 9.0, 34.0), (fen_x + 6.5, fen_z + 18.0, -48.0)):
            self._box((rx_b, WATER_LEVEL_FEN - 0.02, rz_b), (2.5, 0.36, 1.15), (74, 56, 40), rot_y=ry_b, rot_z=14.0)
            self._box((rx_b, WATER_LEVEL_FEN + 0.14, rz_b), (0.95, 0.12, 0.75), (56, 102, 58), rot_y=ry_b, rot_z=14.0)
        # Floating lily pads & occasional marsh blossom on shallow bog water
        for k in range(36):
            lpx = fen_x + float(rng.uniform(-24.0, 24.0))
            lpz = fen_z + float(rng.uniform(-24.0, 24.0))
            if float(sample_terrain_height(lpx, lpz)) < WATER_LEVEL_FEN - 0.04:
                self._box((lpx, WATER_LEVEL_FEN + 0.03, lpz), (0.72, 0.05, 0.72), _FEN_LILY, rot_y=float(rng.uniform(0, 180)))
                if k % 3 == 0:
                    self._box((lpx, WATER_LEVEL_FEN + 0.11, lpz), (0.22, 0.12, 0.22), (248, 178, 214), emissive=True)

    def _props_badlands(self, rng):
        """Scatter the props of the Petrified Badlands."""
        # =====================================================================
        # 9. PETRIFIED BADLANDS (West: Fossilized Forest & Steaming Geyser Basin)
        # =====================================================================
        bad_x, bad_z = BADLANDS_CENTER
        # Former geyser pool center kept for RNG replay & bone-scatter clearance below
        gx_b, gz_b = bad_x - 3.0, bad_z + 2.0

        os_x, os_z = OSSUARY_EXTERIOR_CENTER
        # Replay the draws of the removed fallen-log scatter so later biomes keep their placement on the shared rng
        for k in range(38):
            px_b = bad_x + float(rng.uniform(-34.0, 34.0))
            pz_b = bad_z + float(rng.uniform(-34.0, 34.0))
            if math.hypot(px_b - gx_b, pz_b - gz_b) < 6.0 or math.hypot(px_b - os_x, pz_b - os_z) < 11.5:
                continue
            rng.uniform(0.75, 1.55)
            if k % 3 == 0:
                rng.uniform(0, 180)

        # Scattered bleached bone & skeleton props (replaces legacy badlands spires)
        self._scatter_badlands_bone_props(bad_x, bad_z, gx_b, gz_b, os_x, os_z)

        # THE OSSUARY: Colossal fossilized rib-arch bone sanctum entrance (shared exterior builder)
        os_y = float(sample_terrain_height(os_x, os_z + 2.0)) - 0.15
        os_piv = Entity(parent=self._static_parent(os_x, os_z, emissive=False), position=(os_x, os_y, os_z))
        os_piv_u = Entity(parent=self._static_parent(os_x, os_z, emissive=True), position=(os_x, os_y, os_z))
        emit_ossuary_exterior(self._make_exterior_emitter(os_piv, os_piv_u))

        # Sun-bleached bone-cairn approach markers leading north from The Ossuary
        for dz_m in (7.4, 11.0):
            for side in (-1.0, 1.0):
                mx_o = os_x + side * 4.2
                mz_o = os_z + dz_m
                my_o = float(sample_terrain_height(mx_o, mz_o))
                self._box((mx_o, my_o + 0.24, mz_o), (1.05, 0.48, 1.05), (146, 128, 104))
                self._box((mx_o, my_o + 0.96, mz_o), (0.34, 1.12, 0.34), (222, 212, 188), rot_z=side * 12)
                self._box((mx_o + side * 0.10, my_o + 1.56, mz_o), (0.42, 0.38, 0.46), (236, 228, 206), rot_y=side * -22)
                self._box((mx_o + side * 0.10, my_o + 1.58, mz_o + 0.22), (0.24, 0.10, 0.08), (255, 178, 56), emissive=True)

    def _props_coast(self, rng):
        """Scatter the props of the Coral Cove."""
        # =====================================================================
        # 10. CORAL COVE (South: Lighthouse, Fishing Pier, Shipwreck & Coral)
        # =====================================================================
        coa_x, coa_z = COAST_CENTER
        # Red-and-white striped Coastal Lighthouse with staggered ashlar/brick masonry, gallery rail & Fresnel beacon!
        lhx, lhz = coa_x + 4.0, coa_z + 2.5
        lhy = float(sample_terrain_height(lhx, lhz))
        lh_piv = Entity(parent=self._static_parent(lhx, lhz, emissive=False), position=(lhx, lhy, lhz))
        lh_piv_u = Entity(parent=self._static_parent(lhx, lhz, emissive=True), position=(lhx, lhy, lhz))
        lh_mortar = (78, 82, 92)
        lh_granite = (128, 134, 146)
        lh_iron = (44, 50, 62)
        lh_brass = (218, 178, 76)
        # Wave-washed coastal limestone base ledges + quoined granite foundation plinth & keeper's planked door
        for ang_r, rx_o, rz_o, rw, rh in ((16.0, -1.45, -1.15, 1.42, 0.48), (-22.0, 1.48, -1.05, 1.34, 0.44), (34.0, 1.35, 1.38, 1.28, 0.40)):
            self._box((rx_o, rh * 0.45, rz_o), (rw, rh, rw * 0.86), (178, 162, 132), rot_y=ang_r, parent=lh_piv)
            self._box((rx_o, 0.08, rz_o), (rw * 1.06, 0.18, rw * 0.92), (76, 86, 88), rot_y=ang_r, parent=lh_piv)
        hx_lf = 1.48
        self._box((0.0, 0.44, 0.0), (hx_lf * 2.0, 0.92, hx_lf * 2.0), lh_mortar, parent=lh_piv)
        lq_long, lq_short, lq_gap = 0.28, 0.18, 0.026
        for q_i, (sx_l, sz_l) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                lh_piv, cx_q=sx_l * hx_lf, cz_q=sz_l * hx_lf, sx_s=sx_l, sz_s=sz_l,
                y0=0.02, y1=0.86, n_rows=2, shades=((146, 152, 164), (112, 118, 130)), seed_tag=210 + q_i,
                arm_long=lq_long, arm_short=lq_short, proud=0.040, gap_y=lq_gap,
            )
        for f_i, (ax_l, sgn_l) in enumerate((("z", 1.0), ("x", -1.0), ("x", 1.0))):
            in_ev = (lq_long if ax_l == "z" else lq_short) + lq_gap
            in_od = (lq_short if ax_l == "z" else lq_long) + lq_gap
            self._add_staggered_wall_panel(
                lh_piv, axis=ax_l, wall_plane=sgn_l * hx_lf, out_s=sgn_l,
                u0=-hx_lf, u1=hx_lf, y0=0.02, y1=0.86,
                n_rows=2, n_cols=4, base_rgb=lh_granite, seed_tag=214 + f_i,
                gap_u=lq_gap, gap_y=lq_gap, d_out_std=0.020, d_out_boss=0.032,
                inset_l_even=in_ev, inset_l_odd=in_od, inset_r_even=in_ev, inset_r_odd=in_od, tone_spread=11,
            )
        # South (-Z) foundation split around keeper's doorway (x in [-0.52, +0.52]) + stone step
        for u_i, (u0_s, u1_s) in enumerate(((-hx_lf, -0.54), (0.54, hx_lf))):
            self._add_staggered_wall_panel(
                lh_piv, axis="z", wall_plane=-hx_lf, out_s=-1.0,
                u0=u0_s, u1=u1_s, y0=0.02, y1=0.86,
                n_rows=2, n_cols=2, base_rgb=lh_granite, seed_tag=218 + u_i,
                gap_u=lq_gap, gap_y=lq_gap, d_out_std=0.020, d_out_boss=0.032,
                inset_l_even=(lq_long + lq_gap if u_i == 0 else 0.0),
                inset_l_odd=(lq_short + lq_gap if u_i == 0 else 0.0),
                inset_r_even=(lq_long + lq_gap if u_i == 1 else 0.0),
                inset_r_odd=(lq_short + lq_gap if u_i == 1 else 0.0),
                tone_spread=11,
            )
        self._box((0.0, 0.94, 0.0), (2.78, 0.12, 2.78), (156, 162, 174), parent=lh_piv)
        self._box((0.0, 0.12, -hx_lf - 0.26), (1.24, 0.24, 0.44), lh_granite, parent=lh_piv)
        # Tapered 4-tier red-and-white striped masonry shaft with staggered painted stone/brick courses & spiral slit windows
        tier_specs = (
            ((234, 236, 242), (168, 172, 182), 2.22),
            ((208, 62, 52), (124, 34, 28), 1.98),
            ((234, 236, 242), (168, 172, 182), 1.74),
            ((208, 62, 52), (124, 34, 28), 1.52),
        )
        for tier, (trgb, t_mortar, tw) in enumerate(tier_specs):
            ty0 = 1.00 + tier * 1.44
            ty1 = ty0 + 1.42
            htw = tw * 0.5
            self._box((0.0, 0.5 * (ty0 + ty1), 0.0), (tw, ty1 - ty0, tw), t_mortar, parent=lh_piv)
            # 45-degree octagonal chamfer corners inset slightly so cardinal masonry courses stay cleanly proud
            self._box((0.0, 0.5 * (ty0 + ty1), 0.0), (tw * 0.94, ty1 - ty0 - 0.02, tw * 0.94), trgb, rot_y=45.0, parent=lh_piv)
            for f_i, (ax_t, sgn_t) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
                if tier == 0 and ax_t == "z" and sgn_t < 0:
                    # Frame around lower keeper's entrance door extending into Tier 0
                    for s_u in (-1.0, 1.0):
                        u_a = -htw + 0.08 if s_u < 0 else 0.52
                        u_b = -0.52 if s_u < 0 else htw - 0.08
                        self._add_staggered_wall_panel(
                            lh_piv, axis="z", wall_plane=-htw, out_s=-1.0,
                            u0=u_a, u1=u_b, y0=ty0 + 0.03, y1=ty1 - 0.03,
                            n_rows=4, n_cols=1, base_rgb=trgb, seed_tag=222 + (0 if s_u < 0 else 1),
                            gap_u=0.022, gap_y=0.022, d_out_std=0.020, d_out_boss=0.032, tone_spread=10,
                        )
                    self._add_staggered_wall_panel(
                        lh_piv, axis="z", wall_plane=-htw, out_s=-1.0,
                        u0=-0.48, u1=0.48, y0=1.84, y1=ty1 - 0.03,
                        n_rows=2, n_cols=2, base_rgb=trgb, seed_tag=224,
                        gap_u=0.022, gap_y=0.022, d_out_std=0.020, d_out_boss=0.032, tone_spread=10,
                    )
                else:
                    self._add_staggered_wall_panel(
                        lh_piv, axis=ax_t, wall_plane=sgn_t * htw, out_s=sgn_t,
                        u0=-htw + 0.08, u1=htw - 0.08, y0=ty0 + 0.03, y1=ty1 - 0.03,
                        n_rows=4, n_cols=3, base_rgb=trgb, seed_tag=230 + tier * 4 + f_i,
                        gap_u=0.024, gap_y=0.022, d_out_std=0.020, d_out_boss=0.032, tone_spread=11,
                    )
            self._box((0.0, ty1 + 0.01, 0.0), (tw + 0.12, 0.06, tw + 0.12), (162, 168, 178), parent=lh_piv)
            # Spiraling iron-framed stair slit window on each tier
            w_ax, w_sgn = (("x", 1.0), ("z", -1.0), ("x", -1.0), ("z", 1.0))[tier]
            wy_s = 0.5 * (ty0 + ty1)
            if w_ax == "z":
                self._box((0.0, wy_s, w_sgn * (htw + 0.052)), (0.34, 0.58, 0.04), lh_iron, parent=lh_piv)
                self._box((0.0, wy_s, w_sgn * (htw + 0.080)), (0.20, 0.44, 0.02), (255, 218, 112), parent=lh_piv_u, emissive=True)
            else:
                self._box((w_sgn * (htw + 0.052), wy_s, 0.0), (0.04, 0.58, 0.34), lh_iron, parent=lh_piv)
                self._box((w_sgn * (htw + 0.080), wy_s, 0.0), (0.02, 0.44, 0.20), (255, 218, 112), parent=lh_piv_u, emissive=True)
        # Planked oak keeper's entrance door at South base of lighthouse
        self._box((0.0, 1.02, -1.16), (0.98, 1.62, 0.10), lh_iron, parent=lh_piv)
        self._box((0.0, 1.88, -1.19), (1.10, 0.10, 0.16), (178, 184, 194), parent=lh_piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=lh_piv),
            axis="z", u_c=0.0, y_c=0.98, n_ref=-1.21, out_s=-1.0,
            door_w=0.80, door_h=1.50, wood_rgb=(92, 58, 34), batten_rgb=(58, 36, 22),
            iron_rgb=lh_iron, hardware_rgb=lh_brass, seed_tag=85,
        )
        # Corbelled stone gallery deck, wrought-iron railing, mullioned glass lantern room & faceted Fresnel lens!
        for cb_l in (-0.54, 0.0, 0.54):
            for sgn_c in (-1.0, 1.0):
                self._box((cb_l, 6.72, sgn_c * 0.84), (0.16, 0.22, 0.28), lh_iron, parent=lh_piv)
                self._box((sgn_c * 0.84, 6.72, cb_l), (0.28, 0.22, 0.16), lh_iron, parent=lh_piv)
        self._box((0.0, 6.94, 0.0), (2.06, 0.22, 2.06), (68, 76, 92), parent=lh_piv)
        for sgn_g in (-1.0, 1.0):
            for gp_o in (-0.94, -0.32, 0.32, 0.94):
                self._box((gp_o, 7.26, sgn_g * 0.96), (0.06, 0.44, 0.06), lh_iron, parent=lh_piv)
                if abs(gp_o) < 0.90:
                    self._box((sgn_g * 0.96, 7.26, gp_o), (0.06, 0.44, 0.06), lh_iron, parent=lh_piv)
            self._box((0.0, 7.48, sgn_g * 0.96), (2.02, 0.05, 0.07), lh_iron, parent=lh_piv)
            self._box((sgn_g * 0.96, 7.48, 0.0), (0.07, 0.05, 1.90), lh_iron, parent=lh_piv)
        # Lantern room iron corner mullions + concentric Fresnel beacon lens + stepped crimson cupola & brass weathervane
        self._box((0.0, 7.16, 0.0), (1.36, 0.24, 1.36), lh_iron, parent=lh_piv)
        for sx_m in (-0.60, 0.60):
            for sz_m in (-0.60, 0.60):
                self._box((sx_m, 7.86, sz_m), (0.09, 1.18, 0.09), lh_iron, parent=lh_piv)
        self._box((0.0, 7.86, 0.0), (1.06, 1.04, 1.06), (255, 224, 108), parent=lh_piv_u, emissive=True)
        self._box((0.0, 7.86, 0.0), (0.98, 0.92, 0.98), (255, 246, 176), rot_y=45.0, parent=lh_piv_u, emissive=True)
        for fy_r in (7.54, 7.86, 8.18):
            self._box((0.0, fy_r, 0.0), (1.14, 0.05, 1.14), lh_brass, parent=lh_piv)
        self._box((0.0, 8.52, 0.0), (1.62, 0.16, 1.62), lh_iron, parent=lh_piv)
        self._box((0.0, 8.74, 0.0), (1.42, 0.30, 1.42), (196, 56, 48), parent=lh_piv)
        self._box((0.0, 9.02, 0.0), (0.96, 0.28, 0.96), (174, 46, 40), parent=lh_piv)
        self._box((0.0, 9.26, 0.0), (0.46, 0.22, 0.46), (196, 56, 48), parent=lh_piv)
        self._box((0.0, 9.60, 0.0), (0.07, 0.52, 0.07), lh_brass, parent=lh_piv)
        self._box((0.12, 9.76, 0.0), (0.42, 0.07, 0.05), lh_brass, parent=lh_piv)

        # Wooden Fishing Pier jutting South from shoreline out into Coral Cove Bay
        pier_y = WATER_LEVEL_COAST + 0.50
        pier_z_shift = -5.50
        pier_planks = ((148, 108, 68), (162, 120, 78), (132, 94, 58), (140, 104, 66))
        for x_j in (-0.82, 0.0, 0.82):
            self._box((coa_x + 4.0 + x_j, pier_y - 0.085, coa_z - 5.65 + pier_z_shift), (0.14, 0.09, 11.20), (86, 58, 36))
        for k in range(22):
            pz_p = coa_z - 0.25 + pier_z_shift - k * 0.51
            is_odd = (k % 2 == 1)
            wts = ([0.5, 1.0, 1.0, 1.0, 0.5] if is_odd else [1.0, 1.0, 1.0, 1.0])
            x_cur = coa_x + 4.0 - 1.12
            w_pitch = 2.24 / 4.0
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                seg_w = wt * w_pitch
                xc = x_cur + 0.5 * seg_w
                x_cur += seg_w
                sh_i = (53 + k * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((k + c_i) % 2)) % 4
                prev_sh = sh_i
                proud = ((k * 3 + c_i * 5) % 4 == 2)
                yb = pier_y - 0.032 if proud else pier_y - 0.024
                yt = pier_y + 0.064 if proud else pier_y + 0.052
                self._box((xc, 0.5 * (yb + yt), pz_p), (max(0.10, seg_w - 0.022), yt - yb, 0.468), pier_planks[sh_i])
            if k % 4 == 1:
                for side in (-1.04, 1.04):
                    self._box((coa_x + 4.0 + side, pier_y - 0.48, pz_p), (0.20, 1.24, 0.20), (96, 66, 40))
                    self._box((coa_x + 4.0 + side, WATER_LEVEL_COAST + 0.04, pz_p), (0.24, 0.22, 0.24), (66, 86, 72))
                    if k == 21:
                        self._box((coa_x + 4.0 + side, pier_y + 0.26, pz_p), (0.22, 0.42, 0.22), (112, 78, 48))
                        self._box((coa_x + 4.0 + side, pier_y + 0.49, pz_p), (0.26, 0.05, 0.26), (52, 56, 64))
                self._box((coa_x + 4.0, pier_y - 0.34, pz_p), (2.02, 0.09, 0.10), (78, 52, 32), rot_z=12.0 if (k // 4) % 2 == 0 else -12.0)
        for side_c in (-1.06, 1.06):
            self._box((coa_x + 4.0 + side_c, pier_y + 0.095, coa_z - 5.65 + pier_z_shift), (0.11, 0.065, 11.16), (104, 72, 44))

        # Half-buried tilted wooden Shipwreck hull with clinker strakes, exposed ribs, snapped mast & tattered banner!
        swx, swz = coa_x - 10.5, coa_z - 3.5
        swy = float(sample_terrain_height(swx, swz))
        sw_p = Entity(parent=self._static_parent(swx, swz, emissive=False), position=(swx, swy + 0.25, swz), rotation=(8, 28, -14))
        # Dark tarred hull core + stepped clinker lapstrake planking bands + exposed hull rib frames
        self._box((0.0, 0.64, 0.0), (2.46, 1.28, 5.26), (62, 40, 24), parent=sw_p)
        self._box((0.0, 0.08, 0.0), (0.26, 0.24, 5.76), (54, 34, 20), parent=sw_p)
        for sx_h in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                sw_p, axis="x", wall_plane=sx_h * 1.23, out_s=sx_h,
                u0=-2.54, u1=2.54, y0=0.10, y1=1.24,
                n_rows=5, n_cols=4, base_rgb=(108, 74, 46), seed_tag=240 + (0 if sx_h < 0 else 1),
                gap_u=0.026, gap_y=0.022, d_out_std=0.024, d_out_boss=0.040, tone_spread=13,
            )
            for rz_rib in (-2.0, -1.0, 0.0, 1.0, 2.0):
                self._box((sx_h * 1.18, 0.84, rz_rib), (0.16, 1.38, 0.14), (78, 50, 30), parent=sw_p)
        # tapered prow & shattered stern transom + staggered planked weather deck with breached cargo hatch
        self._box((0.0, 0.78, 2.92), (1.36, 1.14, 0.86), (96, 64, 38), parent=sw_p)
        self._box((0.0, 0.84, -2.72), (2.28, 1.10, 0.22), (88, 58, 34), parent=sw_p)
        self._add_staggered_plank_deck(
            sw_p,
            x0=-1.08, x1=1.08, z0=-2.40, z1=1.10, y_base=1.28,
            n_strips_x=4, n_boards_z=4, base_rgb=(132, 92, 56), seed_tag=242,
            gap_x=0.024, gap_z=0.026, d_out_std=0.048, d_out_boss=0.068, tone_spread=13,
        )
        self._box((0.42, 1.44, 1.52), (0.86, 0.08, 1.32), (126, 88, 54), rot_z=16.0, parent=sw_p)
        self._box((0.0, 2.85, -0.4), (0.28, 3.2, 0.28), (94, 64, 40), rot_z=12, parent=sw_p)
        self._box((0.0, 3.45, -0.4), (2.2, 0.18, 0.18), (94, 64, 40), rot_y=18, parent=sw_p)
        # Barnacle & sea-kelp clumps clinging to the wave-washed lower hull
        for bx_k, by_k, bz_k in ((-1.30, 0.34, -1.2), (1.30, 0.28, 0.6), (-1.28, 0.26, 1.5)):
            self._box((bx_k, by_k, bz_k), (0.14, 0.28, 0.36), (206, 200, 178), parent=sw_p)
        # Tattered royal merchant Coat-of-Arms banner hanging from the snapped yardarm
        self._add_heraldic_ship_banner(
            sw_p,
            pos=(-0.22, 2.66, -0.24),
            scale=0.88,
            field_rgb=(32, 68, 146),
            quarter_rgb=(176, 38, 44),
            rot=(6.0, 18.0, 10.0),
            tattered=True,
        )

        # Vibrant branching reef coral clusters along Coral Cove (zero gray cube rocks!)
        gr_x, gr_z = GROTTO_EXTERIOR_CENTER
        coral_cols = ((246, 114, 128), (248, 168, 72), (178, 118, 242), (76, 214, 188))
        for k in range(28):
            cx_c = coa_x + float(rng.uniform(-32.0, 32.0))
            cz_c = coa_z + float(rng.uniform(-22.0, 22.0))
            if (
                math.hypot(cx_c - lhx, cz_c - lhz) < 5.5
                or math.hypot(cx_c - swx, cz_c - swz) < 5.5
                or math.hypot(cx_c - gr_x, cz_c - gr_z) < 9.5
            ):
                continue
            cy_c = float(sample_terrain_height(cx_c, cz_c))
            # Multi-branched colorful reef coral cluster (replaces former gray rock cubes entirely)
            cc = coral_cols[k % len(coral_cols)]
            cc_hi = (min(255, cc[0] + 24), min(255, cc[1] + 24), min(255, cc[2] + 24))
            ry_c = float(rng.uniform(0, 180))
            self._box((cx_c, cy_c + 0.12, cz_c), (0.54, 0.22, 0.54), cc, rot_y=ry_c)
            self._box((cx_c, cy_c + 0.36, cz_c), (0.22, 0.54, 0.22), cc_hi, rot_x=12.0, rot_y=ry_c)
            self._box((cx_c + 0.22, cy_c + 0.28, cz_c - 0.14), (0.18, 0.42, 0.18), cc, rot_z=-24.0, rot_y=ry_c + 35.0)
            self._box((cx_c - 0.20, cy_c + 0.26, cz_c + 0.16), (0.16, 0.38, 0.16), cc_hi, rot_z=22.0, rot_y=ry_c - 30.0)

        # SMUGGLER'S GROTTO: Sea-cave embedded into the coastal hillside (shared exterior builder)
        gr_y = float(sample_terrain_height(gr_x + 3.2, gr_z)) - 0.10
        gr_piv = Entity(parent=self._static_parent(gr_x, gr_z, emissive=False), position=(gr_x, gr_y, gr_z), rotation_y=GROTTO_EXTERIOR_ROT)
        gr_piv_u = Entity(parent=self._static_parent(gr_x, gr_z, emissive=True), position=(gr_x, gr_y, gr_z), rotation_y=GROTTO_EXTERIOR_ROT)
        emit_smugglers_grotto_exterior(self._make_exterior_emitter(gr_piv, gr_piv_u))

    def _props_hollow(self, rng):
        """Scatter the props of the Mushroom Hollow."""
        # =====================================================================
        # 11. MUSHROOM HOLLOW (SE: Bioluminescent Giant Toadstools & Stone Circle)
        # =====================================================================
        hol_x, hol_z = HOLLOW_CENTER
        # Ancient glowing Standing Stone Circle in the center of Mushroom Hollow
        for si in range(6):
            ang = si * (math.pi / 3.0)
            sx_h = hol_x + math.cos(ang) * 5.6
            sz_h = hol_z + math.sin(ang) * 5.6
            sy_h = float(sample_terrain_height(sx_h, sz_h))
            self._box((sx_h, sy_h + 1.35, sz_h), (0.78, 2.75, 0.56), (78, 86, 108), rot_y=math.degrees(-ang))
            self._box((sx_h, sy_h + 1.65, sz_h), (0.82, 0.36, 0.60), (88, 242, 232), rot_y=math.degrees(-ang), emissive=True)

        # Giant Bioluminescent Toadstools (flared stem, skirt ring, gills, faceted cap & glowing spots)
        ap_x, ap_z = ASTRAL_PORTAL_CENTER
        cap_palettes = (
            ((68, 212, 216), (174, 252, 250)),
            ((162, 92, 236), (236, 188, 255)),
            ((224, 88, 174), (255, 198, 234)),
        )
        for k in range(34):
            mx_h = hol_x + float(rng.uniform(-36.0, 36.0))
            mz_h = hol_z + float(rng.uniform(-34.0, 34.0))
            if math.hypot(mx_h - hol_x, mz_h - hol_z) < 7.2 or math.hypot(mx_h - ap_x, mz_h - ap_z) < 9.0:
                continue
            my_h = float(sample_terrain_height(mx_h, mz_h))
            sc = float(rng.uniform(0.85, 1.95))
            cap_rgb, spot_rgb = cap_palettes[k % len(cap_palettes)]
            self._add_giant_bioluminescent_toadstool(mx_h, my_h, mz_h, sc, cap_rgb, spot_rgb, rot_deg=(k * 37.0) % 360.0, variant=k)
            self.data.add_collider(mx_h, mz_h, 0.34 * sc)

        # ASTRAL REALM PORTAL: Carved stone pedestal (shared exterior builder); live fog & monoliths built in _build_dynamic_overworld_fx
        ap_y = float(sample_terrain_height(ap_x, ap_z)) - 0.08
        ap_piv = Entity(parent=self._static_parent(ap_x, ap_z, emissive=False), position=(ap_x, ap_y, ap_z))
        ap_piv_u = Entity(parent=self._static_parent(ap_x, ap_z, emissive=True), position=(ap_x, ap_y, ap_z))
        emit_astral_realm_exterior(self._make_exterior_emitter(ap_piv, ap_piv_u), include_dynamic=False)

        # Small glowing ground mushroom clusters (inner hollow + sporadic outer ring filling out the biome)
        for k in range(36):
            gx_h = hol_x + float(rng.uniform(-34.0, 34.0))
            gz_h = hol_z + float(rng.uniform(-32.0, 32.0))
            gy_h = float(sample_terrain_height(gx_h, gz_h))
            cap_rgb = (84, 242, 232) if k % 2 == 0 else (206, 118, 255)
            self._add_ground_mushroom((gx_h, gy_h + 0.01, gz_h), 0.30, 0.14, 0.40, cap_rgb)

        # Sporadic outer giant bioluminescent toadstools filling out the wider Mushroom Hollow perimeter
        for k in range(24):
            ang_o = float(rng.uniform(0.0, math.tau))
            rad_o = float(rng.uniform(28.0, 56.0))
            mx_o = hol_x + math.cos(ang_o) * rad_o
            mz_o = hol_z + math.sin(ang_o) * rad_o
            if math.hypot(mx_o - ap_x, mz_o - ap_z) < 9.5 or math.hypot(mx_o - 130.0, mz_o + 83.0) < 5.5:
                continue
            my_o = float(sample_terrain_height(mx_o, mz_o))
            if my_o < float(sample_water_level(mx_o, mz_o)) + 0.16:
                continue
            sc = float(rng.uniform(0.75, 1.75))
            cap_rgb, spot_rgb = cap_palettes[k % len(cap_palettes)]
            self._add_giant_bioluminescent_toadstool(mx_o, my_o, mz_o, sc, cap_rgb, spot_rgb, rot_deg=(k * 53.0) % 360.0, variant=34 + k)
            self.data.add_collider(mx_o, mz_o, 0.34 * sc)

        # Sporadic outer small glowing ground mushrooms & twin clusters
        for k in range(48):
            ang_s = float(rng.uniform(0.0, math.tau))
            rad_s = float(rng.uniform(24.0, 58.0))
            gx_o = hol_x + math.cos(ang_s) * rad_s
            gz_o = hol_z + math.sin(ang_s) * rad_s
            gy_o = float(sample_terrain_height(gx_o, gz_o))
            if gy_o < float(sample_water_level(gx_o, gz_o)) + 0.14:
                continue
            cap_rgb = ((84, 242, 232), (206, 118, 255), (236, 108, 188))[k % 3]
            h_m = float(rng.uniform(0.24, 0.44))
            self._add_ground_mushroom((gx_o, gy_o, gz_o), h_m, 0.14, 0.42, cap_rgb)
            if k % 3 == 0:
                self._add_ground_mushroom((gx_o + 0.30, gy_o + 0.01, gz_o + 0.24), 0.22, 0.10, 0.28, cap_rgb)

    def _props_caldera(self, rng):
        """Scatter the props of the Obsidian Caldera."""
        # =====================================================================
        # 12. OBSIDIAN CALDERA (Far SW: Volcanic Basalt, Magma Fissures, Emberforge & Shattered Keep)
        # =====================================================================
        cal_x, cal_z = CALDERA_CENTER
        # Emberforge Caldera Ruins (ancient volcanic dwarven forge hearth & obsidian anvil)
        efx, efz = cal_x - 4.0, cal_z - 4.0
        efy = float(sample_terrain_height(efx, efz))
        self._box((efx, efy + 0.25, efz), (5.8, 0.50, 5.8), (44, 40, 50))
        self._box((efx, efy + 1.35, efz - 1.8), (3.8, 2.2, 1.4), (58, 52, 66))
        self._box((efx, efy + 1.05, efz - 1.05), (2.2, 1.1, 0.45), (255, 116, 36), emissive=True)
        self._box((efx, efy + 0.92, efz + 1.0), (1.15, 0.85, 0.72), (34, 34, 42))  # Obsidian Anvil

        # SHATTERED KEEP: Ruined Orc & Goblin fortress gatehouse embedded on the SE basalt ridge
        kp_x, kp_z = KEEP_EXTERIOR_CENTER
        kp_y = float(sample_terrain_height(kp_x, kp_z + 2.0)) - 0.15
        kp_piv = Entity(parent=self._static_parent(kp_x, kp_z, emissive=False), position=(kp_x, kp_y, kp_z))
        kp_piv_u = Entity(parent=self._static_parent(kp_x, kp_z, emissive=True), position=(kp_x, kp_y, kp_z))
        emit_shattered_keep_exterior(self._make_exterior_emitter(kp_piv, kp_piv_u))

        # Charred basalt flagstone causeway leading north from Shattered Keep, flanked by war-braziers & crimson banners
        for si, dz_s in enumerate((4.6, 6.8, 9.0, 11.2, 13.4)):
            sx_p = kp_x + (0.22 if si % 2 else -0.22)
            sz_p = kp_z + dz_s
            sy_p = float(sample_terrain_height(sx_p, sz_p))
            self._box((sx_p, sy_p + 0.06, sz_p), (3.6, 0.14, 1.65), (52, 48, 58), rot_y=(-4 if si % 2 else 3))
            if si in (1, 3):
                for side in (-1.0, 1.0):
                    bx_k = kp_x + side * 3.1
                    bz_k = sz_p
                    by_k = float(sample_terrain_height(bx_k, bz_k))
                    # Iron war-brazier on basalt plinth
                    self._box((bx_k, by_k + 0.42, bz_k), (0.86, 0.84, 0.86), (48, 44, 54))
                    self._box((bx_k, by_k + 1.04, bz_k), (0.98, 0.34, 0.98), (38, 38, 46))
                    self._box((bx_k, by_k + 1.38, bz_k), (0.58, 0.56, 0.58), (255, 118, 28), emissive=True)
                    self._box((bx_k, by_k + 1.72, bz_k), (0.28, 0.36, 0.28), (255, 218, 86), emissive=True)
                    # Tattered crimson Orc war-banner on spiked iron pole behind brazier
                    px_b = bx_k + side * 1.15
                    pz_b = bz_k - 0.55
                    py_b = float(sample_terrain_height(px_b, pz_b))
                    self._box((px_b, py_b + 2.1, pz_b), (0.14, 4.2, 0.14), (66, 48, 34))
                    self._box((px_b, py_b + 3.8, pz_b), (1.15, 0.12, 0.12), (56, 54, 62))
                    self._box((px_b, py_b + 2.75, pz_b + 0.08), (0.92, 1.85, 0.06), (168, 34, 28))
                    self._box((px_b, py_b + 2.85, pz_b + 0.12), (0.34, 0.52, 0.05), (224, 198, 152))  # Skull sigil

        # Orc & Goblin volcanic siege encampment near the approach campfire (barricades, kegs, bomb crates & war-totems)
        camp_x, camp_z = cal_x + 5.6, cal_z - 2.6
        for bar_x, bar_z, bar_ry in (
            (camp_x - 3.4, camp_z + 1.6, 28.0),
            (camp_x + 2.6, camp_z + 3.4, -22.0),
            (kp_x - 6.8, kp_z + 7.2, 18.0),
            (kp_x + 6.8, kp_z + 7.2, -18.0),
        ):
            bar_y = float(sample_terrain_height(bar_x, bar_z))
            bpiv = Entity(parent=self._static_parent(bar_x, bar_z, emissive=False), position=(bar_x, bar_y, bar_z), rotation_y=bar_ry)
            self._box((0.0, 0.42, 0.0), (2.6, 0.30, 0.34), (78, 52, 34), parent=bpiv)
            for sp_x in (-0.95, -0.32, 0.32, 0.95):
                self._box((sp_x, 0.82, 0.18), (0.18, 1.65, 0.18), (94, 64, 40), rot_x=24, parent=bpiv)
                self._box((sp_x, 1.56, 0.50), (0.14, 0.24, 0.14), (168, 162, 156), rot_x=24, parent=bpiv)  # Iron tip
            self.data.add_collider(bar_x, bar_z, 1.2)

        # Black-powder kegs & goblin sapper bomb crates stacked by the siege campfire
        kx, kz = camp_x + 2.1, camp_z - 1.4
        ky = float(sample_terrain_height(kx, kz))
        for dx_k, dz_k, h_k in ((0.0, 0.0, 0.78), (0.68, 0.22, 0.78), (0.34, -0.56, 0.78)):
            self._box((kx + dx_k, ky + h_k * 0.5, kz + dz_k), (0.56, h_k, 0.56), (96, 56, 32))
            self._box((kx + dx_k, ky + h_k * 0.28, kz + dz_k), (0.60, 0.08, 0.60), (48, 48, 56))
            self._box((kx + dx_k, ky + h_k * 0.72, kz + dz_k), (0.60, 0.08, 0.60), (48, 48, 56))
        self._box((kx - 0.85, ky + 0.32, kz + 0.35), (0.88, 0.64, 0.68), (112, 74, 42), rot_y=16)
        self._box((kx - 0.85, ky + 0.74, kz + 0.35), (0.28, 0.28, 0.28), (34, 34, 40))  # Iron bomb resting on crate
        self._box((kx - 0.85, ky + 0.92, kz + 0.35), (0.10, 0.12, 0.10), (255, 196, 62), emissive=True)

        # Smoking lava crags: stepped basalt peaks with molten craters; every third one is claimed by the Orcs
        spot = FAST_TRAVEL_SPOTS["caldera"]
        rock_pal = ((46, 36, 38), (60, 46, 44), (74, 54, 46), (54, 42, 46))
        for k in range(28):
            ox_c = cal_x + float(rng.uniform(-38.0, 36.0))
            oz_c = cal_z + float(rng.uniform(-38.0, 36.0))
            if (
                math.hypot(ox_c - efx, oz_c - efz) < 7.0
                or math.hypot(ox_c - kp_x, oz_c - kp_z) < 12.5
                or math.hypot(ox_c - camp_x, oz_c - camp_z) < 6.0
            ):
                continue
            oy_c = float(sample_terrain_height(ox_c, oz_c))
            sc = float(rng.uniform(0.9, 2.2))
            yaw_c = float(rng.uniform(0, 180))
            if math.hypot(ox_c - spot.x, oz_c - spot.z) < 6.0:
                continue  # keep the fast-travel landing clear (checked after the draws so later props don't shift)
            cpiv = Entity(parent=self._static_parent(ox_c, oz_c, emissive=False), position=(ox_c, oy_c, oz_c), rotation_y=yaw_c)
            cpiv_u = Entity(parent=self._static_parent(ox_c, oz_c, emissive=True), position=(ox_c, oy_c, oz_c), rotation_y=yaw_c)

            # Tapering rock tiers as (width, bottom, top); the first is sunk to sit on sloped ground
            tiers = ((2.30, -0.30, 0.55), (1.72, 0.55, 1.15), (1.22, 1.15, 1.75), (0.80, 1.75, 2.30))
            for ti, (w, y0, y1) in enumerate(tiers):
                self._box((0.0, 0.5 * (y0 + y1) * sc, 0.0), (w * sc, (y1 - y0) * sc, w * 0.9 * sc), rock_pal[(k + ti) % 4], parent=cpiv)
            # Jagged buttress boulders break up the square silhouette
            for bx_o, bz_o, bh, bw, by_r in (
                (-1.10, -0.80, 0.95, 0.80, 24.0),
                (1.12, -0.55, 0.70, 0.72, -31.0),
                (-1.15, 0.62, 0.55, 0.66, 40.0),
                (-0.55, -0.55, 1.55, 0.56, 45.0),
            ):
                self._box((bx_o * sc, bh * 0.45 * sc, bz_o * sc), (bw * sc, bh * sc, bw * sc), rock_pal[(k + 2) % 4], rot_y=by_r, parent=cpiv)

            if k % 3 == 0:
                # Orc lookout: spiked timber stockade, horned skull and crimson war-banner on the summit
                for px_o, pz_o in ((-0.32, -0.28), (0.32, -0.28), (-0.32, 0.28), (0.32, 0.28)):
                    self._box((px_o * sc, 2.52 * sc, pz_o * sc), (0.11 * sc, 0.55 * sc, 0.11 * sc), (94, 64, 40), parent=cpiv)
                    self._box((px_o * sc, 2.85 * sc, pz_o * sc), (0.07 * sc, 0.14 * sc, 0.07 * sc), (168, 162, 156), parent=cpiv)
                self._box((0.0, 2.50 * sc, 0.30 * sc), (0.74 * sc, 0.09 * sc, 0.07 * sc), (78, 52, 34), parent=cpiv)
                self._box((0.0, 2.66 * sc, 0.34 * sc), (0.24 * sc, 0.22 * sc, 0.16 * sc), (224, 214, 188), parent=cpiv)  # Skull
                for side in (-1.0, 1.0):
                    self._box((side * 0.19 * sc, 2.76 * sc, 0.34 * sc), (0.18 * sc, 0.06 * sc, 0.07 * sc), (196, 180, 148), rot_z=-32.0 * side, parent=cpiv)
                self._box((0.0, 3.00 * sc, -0.05 * sc), (0.08 * sc, 1.40 * sc, 0.08 * sc), (66, 48, 34), parent=cpiv)
                self._box((0.27 * sc, 3.38 * sc, -0.05 * sc), (0.46 * sc, 0.52 * sc, 0.04 * sc), (168, 34, 28), parent=cpiv)
            else:
                # Glowing crater ringed by broken rim rocks
                self._box((0.0, 2.33 * sc, 0.0), (0.52 * sc, 0.08 * sc, 0.46 * sc), (255, 112, 30), parent=cpiv_u, emissive=True)
                self._box((0.0, 2.39 * sc, 0.0), (0.26 * sc, 0.05 * sc, 0.22 * sc), (255, 208, 72), parent=cpiv_u, emissive=True)
                for rx_o, rz_o, rh in ((-0.32, 0.0, 0.34), (0.32, 0.04, 0.22), (0.02, -0.29, 0.28)):
                    self._box((rx_o * sc, (2.30 + rh * 0.5) * sc, rz_o * sc), (0.18 * sc, rh * sc, 0.20 * sc), rock_pal[k % 4], parent=cpiv)

            # Lava spilling down the front face, ledge by ledge
            if k % 2 == 0 or k % 3 != 0:
                front = [w * 0.45 for w, _, _ in tiers]
                lava_x = (0.10, -0.12, 0.08, -0.04)
                for ti, (w, y0, y1) in enumerate(tiers):
                    y_lo = max(y0, 0.0)
                    self._box((lava_x[ti] * sc, 0.5 * (y_lo + y1) * sc, (front[ti] + 0.025) * sc), (0.17 * sc, (y1 - y_lo) * sc, 0.05 * sc), (248, 92, 28), parent=cpiv_u, emissive=True)
                    z_in = front[ti + 1] if ti + 1 < len(tiers) else 0.23
                    self._box((lava_x[ti] * sc, (y1 + 0.025) * sc, 0.5 * (front[ti] + z_in) * sc), (0.24 * sc, 0.05 * sc, (front[ti] - z_in + 0.05) * sc), (255, 150, 42), parent=cpiv_u, emissive=True)

        # Enrich all 11 biomes with additional chunk-batched stationary props (0 extra draw calls!)
        self._build_extra_biome_props(rng)

        # Bake static stone/log rings of pre-existing world campfires directly into spatial prop chunks
        # (live animated campfire flames & ore deposit visuals are spawned in _build_dynamic_overworld_fx)
        for fx, fy, fz in self.data.campfires:
            ring_piv = Entity(parent=self._static_parent(fx, fz, emissive=False), position=(fx, fy, fz))
            self._emit_campfire_static_ring(fx, fy, fz, parent=ring_piv, with_log=True)

    def _add_giant_bioluminescent_toadstool(
        self,
        mx: float,
        my: float,
        mz: float,
        sc: float,
        cap_rgb: tuple[int, int, int],
        spot_rgb: tuple[int, int, int],
        rot_deg: float = 0.0,
        variant: int = 0,
    ) -> None:
        """Faceted giant toadstool (dome, bell or parasol cap), sometimes with a young one at its foot."""
        def emit(x: float, z: float, size: float, yaw: float, shape: str) -> None:
            piv = Entity(parent=self._static_parent(x, z), position=(x, my, z), rotation_y=yaw)
            piv_u = Entity(parent=self._static_parent(x, z, emissive=True), position=(x, my, z), rotation_y=yaw)
            emit_giant_toadstool(piv, piv_u, size, cap_rgb, spot_rgb, shape)

        emit(mx, mz, sc, rot_deg, giant_shape(variant))
        if has_young(variant):
            side = math.radians(rot_deg + 60.0)
            emit(mx + math.cos(side) * 0.85 * sc, mz + math.sin(side) * 0.85 * sc, sc * 0.36, rot_deg + 90.0, "dome")

    def _add_ground_mushroom(
        self,
        pos: tuple[float, float, float],
        stem_height: float,
        stem_width: float,
        cap_width: float,
        cap_rgb: tuple[int, int, int],
    ) -> None:
        lit = self._static_parent(pos[0], pos[2])
        glow = self._static_parent(pos[0], pos[2], emissive=True)
        emit_small_mushroom(lit, glow, pos, stem_height, stem_width, cap_width, cap_rgb)

    def _add_heraldic_ship_banner(
        self,
        parent: Entity,
        pos: tuple[float, float, float],
        *,
        scale: float = 1.0,
        field_rgb: tuple[int, int, int] = (34, 72, 152),
        quarter_rgb: tuple[int, int, int] = (182, 42, 46),
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        tattered: bool = True,
    ) -> None:
        """Build a heraldic merchant/royal Coat-of-Arms banner (quartered escutcheon shield, gold border & crown/cross,
        with tattered split tails showing the vessel was ambushed and looted by pirates)."""
        s = scale
        b_piv = Entity(parent=parent, position=pos, rotation=rot)
        gold = (232, 188, 68)
        ivory = (244, 238, 222)
        # Main banner cloth + gold top/bottom hoist trim + ragged pirate-torn fly streamers
        self._box((0.68 * s, 0.0, 0.0), (1.36 * s, 0.72 * s, 0.06 * s), field_rgb, parent=b_piv)
        self._box((0.06 * s, 0.0, 0.0), (0.10 * s, 0.78 * s, 0.09 * s), gold, parent=b_piv)
        self._box((0.68 * s, 0.35 * s, 0.0), (1.34 * s, 0.06 * s, 0.08 * s), gold, parent=b_piv)
        self._box((0.68 * s, -0.35 * s, 0.0), (1.34 * s, 0.06 * s, 0.08 * s), gold, parent=b_piv)
        if tattered:
            self._box((1.56 * s, 0.20 * s, 0.01 * s), (0.48 * s, 0.18 * s, 0.05 * s), field_rgb, rot_z=-8.0, parent=b_piv)
            self._box((1.50 * s, -0.18 * s, -0.01 * s), (0.38 * s, 0.16 * s, 0.05 * s), quarter_rgb, rot_z=11.0, parent=b_piv)
        # Heraldic Coat-of-Arms escutcheon shield centered on both faces (stepped Z planes — zero Z-fighting!)
        self._box((0.66 * s, -0.01 * s, 0.0), (0.50 * s, 0.54 * s, 0.09 * s), gold, parent=b_piv)
        self._box((0.66 * s, -0.26 * s, 0.0), (0.28 * s, 0.14 * s, 0.085 * s), gold, parent=b_piv)
        # Quartered shield field (royal crimson & ivory quarters proud of gold backing)
        self._box((0.55 * s, 0.11 * s, 0.0), (0.20 * s, 0.20 * s, 0.11 * s), quarter_rgb, parent=b_piv)
        self._box((0.77 * s, 0.11 * s, 0.0), (0.20 * s, 0.20 * s, 0.11 * s), ivory, parent=b_piv)
        self._box((0.55 * s, -0.11 * s, 0.0), (0.20 * s, 0.20 * s, 0.11 * s), ivory, parent=b_piv)
        self._box((0.77 * s, -0.11 * s, 0.0), (0.20 * s, 0.20 * s, 0.11 * s), quarter_rgb, parent=b_piv)
        # Central golden heraldic cross & crown crest proud of the quarters
        self._box((0.66 * s, 0.0, 0.0), (0.43 * s, 0.065 * s, 0.128 * s), gold, parent=b_piv)
        self._box((0.66 * s, 0.0, 0.0), (0.065 * s, 0.45 * s, 0.140 * s), gold, parent=b_piv)

    def _add_floating_pirate_flotsam(
        self,
        cx: float,
        cz: float,
        items: tuple[tuple[str, float, float, float, float], ...],
    ) -> None:
        """Scatter floating wooden crates, banded rum/supply barrels, and pried-open looted cargo chests in Coral Cove water."""
        wy = WATER_LEVEL_COAST
        wood_crate = (144, 102, 60)
        wood_dark = (98, 66, 38)
        wood_barrel = (122, 78, 44)
        iron_hoop = (52, 56, 64)
        brass_clasp = (216, 174, 66)
        velvet_lining = (138, 34, 42)
        for kind, dx, dz, yaw, tilt in items:
            fx, fz = cx + dx, cz + dz
            if float(sample_terrain_height(fx, fz)) > wy + 0.18:
                continue
            fp = Entity(
                parent=self._static_parent(fx, fz, emissive=False),
                position=(fx, wy - 0.04, fz),
                rotation=(tilt, yaw, -tilt * 0.7),
            )
            if kind == "crate":
                # Framed wooden shipping crate bobbing half-submerged
                self._box((0.0, 0.06, 0.0), (0.76, 0.68, 0.76), wood_crate, parent=fp)
                self._box((0.0, 0.36, 0.0), (0.82, 0.10, 0.82), wood_dark, parent=fp)
                self._box((0.0, -0.22, 0.0), (0.82, 0.10, 0.82), wood_dark, parent=fp)
                self._box((0.0, 0.07, 0.0), (0.81, 0.10, 0.81), wood_dark, rot_x=36.0, parent=fp)
            elif kind == "barrel":
                # Iron-hooped wooden supply barrel floating on its side
                self._box((0.0, 0.05, 0.0), (0.58, 0.58, 0.86), wood_barrel, parent=fp)
                self._box((0.0, 0.05, 0.0), (0.54, 0.54, 0.88), wood_dark, rot_z=45.0, parent=fp)
                for hz_b in (-0.26, 0.26):
                    self._box((0.0, 0.05, hz_b), (0.63, 0.63, 0.08), iron_hoop, parent=fp)
            else:
                # Pried-open looted merchant cargo chest / strongbox floating empty after pirate raid!
                self._box((0.0, -0.02, 0.0), (0.88, 0.42, 0.56), wood_dark, parent=fp)
                self._box((0.0, 0.12, 0.0), (0.76, 0.16, 0.44), velvet_lining, parent=fp)
                for bx_c in (-0.34, 0.34):
                    self._box((bx_c, -0.01, 0.0), (0.09, 0.45, 0.60), iron_hoop, parent=fp)
                self._box((0.0, 0.06, 0.295), (0.16, 0.14, 0.05), brass_clasp, parent=fp)
                # Cracked-open lid tilted back on rear hinges
                self._box((0.0, 0.34, -0.34), (0.90, 0.14, 0.56), wood_crate, rot_x=-52.0, parent=fp)

    def _add_coastal_ship(
        self,
        x: float,
        z: float,
        *,
        rot_y: float = 0.0,
        half_submerged: bool = False,
        scale: float = 1.0,
    ) -> None:
        """Build a stationary wooden sailing ship (floating or dramatically half-submerged) in Coral Cove."""
        wy = WATER_LEVEL_COAST
        rot = (22.0, rot_y, -16.0) if half_submerged else (0.0, rot_y, 0.0)
        y_base = wy - 0.55 * scale if half_submerged else wy - 0.12 * scale
        piv = Entity(parent=self._static_parent(x, z, emissive=False), position=(x, y_base, z), rotation=rot)
        piv_u = Entity(parent=self._static_parent(x, z, emissive=True), position=(x, y_base, z), rotation=rot)

        hull_dark = (88, 58, 36) if half_submerged else (106, 68, 42)
        hull_mid = (118, 80, 50) if half_submerged else (138, 94, 58)
        stripe_col = (56, 86, 114) if half_submerged else (174, 48, 46)
        trim_col = (168, 128, 72)
        sail_col = (212, 206, 188) if half_submerged else (244, 238, 222)
        s = scale

        # Stepped clinker-planked hull, painted gunwale stripe, hull ribs, planked deck, bowsprit & stern cabin
        self._box((0.0, 0.55 * s, 0.0), (2.62 * s, 1.22 * s, 6.32 * s), (58, 38, 22), parent=piv)
        self._box((0.0, 0.04 * s, 0.0), (0.26 * s, 0.24 * s, 6.68 * s), (48, 30, 18), parent=piv)
        for sx_h in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_h * 1.31 * s, out_s=sx_h,
                u0=-3.06 * s, u1=3.06 * s, y0=0.06 * s, y1=0.92 * s,
                n_rows=4, n_cols=5, base_rgb=hull_dark, seed_tag=244 + (0 if sx_h < 0 else 1),
                gap_u=0.024 * s, gap_y=0.020 * s, d_out_std=0.024 * s, d_out_boss=0.038 * s, tone_spread=12,
            )
            for gp_z in (-1.6 * s, -0.4 * s, 0.8 * s, 2.0 * s):
                self._box((sx_h * 1.42 * s, 1.02 * s, gp_z), (0.05 * s, 0.16 * s, 0.22 * s), (36, 38, 46), parent=piv)
        self._box((0.0, 1.02 * s, 0.0), (2.82 * s, 0.20 * s, 6.50 * s), stripe_col, parent=piv)
        self._box((0.0, 1.26 * s, 0.0), (2.94 * s, 0.22 * s, 6.60 * s), (68, 44, 26), parent=piv)
        self._add_staggered_plank_deck(
            piv,
            x0=-1.24 * s, x1=1.24 * s, z0=-1.06 * s, z1=3.02 * s, y_base=1.37 * s,
            n_strips_x=5, n_boards_z=4, base_rgb=trim_col, seed_tag=245,
            gap_x=0.022 * s, gap_z=0.024 * s, d_out_std=0.024 * s, d_out_boss=0.040 * s, tone_spread=13,
        )
        # Side railing posts & bowsprit with carved golden figurehead
        for rx in (-1.34 * s, 1.34 * s):
            self._box((rx, 1.56 * s, 0.5 * s), (0.12 * s, 0.34 * s, 4.2 * s), trim_col, parent=piv)
            for rz_p in (-1.2 * s, 0.2 * s, 1.6 * s):
                self._box((rx, 1.48 * s, rz_p), (0.15 * s, 0.42 * s, 0.14 * s), hull_dark, parent=piv)
        self._box((0.0, 0.95 * s, 3.6 * s), (1.3 * s, 0.72 * s, 1.5 * s), hull_dark, parent=piv)
        self._box((0.0, 1.18 * s, 4.35 * s), (0.34 * s, 0.48 * s, 0.36 * s), trim_col, parent=piv)
        self._box((0.0, 1.48 * s, 4.7 * s), (0.20 * s, 0.20 * s, 2.2 * s), trim_col, rot_x=-14, parent=piv)
        # Raised stern quarterdeck cabin with staggered planking & warm glowing cabin windows
        self._box((0.0, 1.85 * s, -2.15 * s), (2.42 * s, 1.02 * s, 2.04 * s), (66, 44, 26), parent=piv)
        for sx_c in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_c * 1.21 * s, out_s=sx_c,
                u0=-3.10 * s, u1=-1.20 * s, y0=1.40 * s, y1=2.30 * s,
                n_rows=4, n_cols=2, base_rgb=hull_mid, seed_tag=246 + (0 if sx_c < 0 else 1),
                gap_u=0.020 * s, gap_y=0.018 * s, d_out_std=0.018 * s, d_out_boss=0.028 * s, tone_spread=11,
            )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-3.17 * s, out_s=-1.0,
            u0=-1.15 * s, u1=1.15 * s, y0=1.40 * s, y1=2.30 * s,
            n_rows=4, n_cols=3, base_rgb=hull_mid, seed_tag=248,
            gap_u=0.020 * s, gap_y=0.018 * s, d_out_std=0.018 * s, d_out_boss=0.028 * s, tone_spread=11,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-1.13 * s, out_s=1.0,
            u0=-1.15 * s, u1=1.15 * s, y0=1.40 * s, y1=2.30 * s,
            n_rows=4, n_cols=3, base_rgb=hull_mid, seed_tag=249,
            gap_u=0.020 * s, gap_y=0.018 * s, d_out_std=0.018 * s, d_out_boss=0.028 * s, tone_spread=11,
        )
        # Quarterdeck cabin roof: recessed dark sub-deck + staggered light-brown planking + trim gunwale fascia
        self._box((0.0, 2.41 * s, -2.15 * s), (2.64 * s, 0.16 * s, 2.24 * s), (68, 46, 28), parent=piv)
        self._add_staggered_plank_deck(
            piv,
            x0=-1.26 * s, x1=1.26 * s, z0=-3.21 * s, z1=-1.09 * s, y_base=2.49 * s,
            n_strips_x=5, n_boards_z=3, base_rgb=trim_col, seed_tag=250,
            gap_x=0.022 * s, gap_z=0.024 * s, d_out_std=0.024 * s, d_out_boss=0.042 * s, tone_spread=14,
        )
        for sx_r in (-1.0, 1.0):
            self._box((sx_r * 1.34 * s, 2.45 * s, -2.15 * s), (0.07 * s, 0.21 * s, 2.30 * s), hull_dark, parent=piv)
        for sz_r in (-3.285 * s, -1.015 * s):
            self._box((0.0, 2.45 * s, sz_r), (2.60 * s, 0.21 * s, 0.07 * s), hull_dark, parent=piv)
        if half_submerged:
            # Barnacle & kelp patches along the listing capsized hull + shattered hull breach timbers!
            for bz_m in (-1.8 * s, 0.2 * s, 1.8 * s):
                self._box((1.41 * s, 0.72 * s, bz_m), (0.09 * s, 0.34 * s, 0.64 * s), (54, 108, 68), parent=piv)
                self._box((-1.41 * s, 0.44 * s, bz_m), (0.09 * s, 0.26 * s, 0.42 * s), (204, 198, 176), parent=piv)
        else:
            for wx in (-0.65 * s, 0.0, 0.65 * s):
                self._box((wx, 1.92 * s, -3.23 * s), (0.38 * s, 0.40 * s, 0.04 * s), trim_col, parent=piv)
                self._box((wx, 1.92 * s, -3.26 * s), (0.28 * s, 0.30 * s, 0.04 * s), (255, 214, 112), parent=piv_u, emissive=True)
        # Main mast, mizzen mast, yardarms & billowing sails (snapped & tattered if half-submerged)
        mast_h = 3.8 * s if half_submerged else 5.4 * s
        self._box((0.0, 1.3 * s + mast_h * 0.5, 0.55 * s), (0.26 * s, mast_h, 0.26 * s), (92, 62, 38), parent=piv)
        self._box((0.0, 1.3 * s + mast_h * 0.74, 0.55 * s), (3.5 * s, 0.18 * s, 0.18 * s), (92, 62, 38), parent=piv)
        self._box((0.0, 1.3 * s + mast_h * 0.34, 0.55 * s), (2.8 * s, 0.15 * s, 0.15 * s), (92, 62, 38), parent=piv)
        if half_submerged:
            self._box((-0.65 * s, 1.3 * s + mast_h * 0.48, 0.70 * s), (1.75 * s, 1.65 * s, 0.12 * s), sail_col, rot_z=14, parent=piv)
            self._box((0.85 * s, 1.3 * s + mast_h * 0.58, 0.68 * s), (1.10 * s, 1.05 * s, 0.12 * s), sail_col, rot_z=-18, parent=piv)
            # Tattered royal Coat-of-Arms banner flying from the crippled merchant masthead!
            self._add_heraldic_ship_banner(
                piv,
                pos=(0.14 * s, 1.3 * s + mast_h - 0.34 * s, 0.55 * s),
                scale=1.05 * s,
                field_rgb=(36, 74, 138),
                quarter_rgb=(158, 42, 48),
                rot=(8.0, -14.0, -12.0),
                tattered=True,
            )
        else:
            self._box((0.0, 1.3 * s + mast_h * 0.54, 0.76 * s), (3.15 * s, 2.35 * s, 0.14 * s), sail_col, parent=piv)
            # Painted royal Coat-of-Arms crest emblazoned across the mainsail + tattered masthead heraldic banner!
            self._box((0.0, 1.3 * s + mast_h * 0.54, 0.85 * s), (0.96 * s, 1.08 * s, 0.04 * s), (228, 184, 66), parent=piv)
            self._box((-0.20 * s, 1.3 * s + mast_h * 0.54 + 0.22 * s, 0.885 * s), (0.38 * s, 0.40 * s, 0.03 * s), (178, 38, 44), parent=piv)
            self._box((0.20 * s, 1.3 * s + mast_h * 0.54 - 0.22 * s, 0.885 * s), (0.38 * s, 0.40 * s, 0.03 * s), (178, 38, 44), parent=piv)
            self._box((-0.20 * s, 1.3 * s + mast_h * 0.54 - 0.22 * s, 0.885 * s), (0.38 * s, 0.40 * s, 0.03 * s), (34, 72, 148), parent=piv)
            self._box((0.20 * s, 1.3 * s + mast_h * 0.54 + 0.22 * s, 0.885 * s), (0.38 * s, 0.40 * s, 0.03 * s), (34, 72, 148), parent=piv)
            self._box((0.0, 1.3 * s + mast_h * 0.88, 0.55 * s), (0.80 * s, 0.38 * s, 0.80 * s), trim_col, parent=piv)
            # Secondary stern mizzen mast & pirate-slashed aft sail
            miz_h = 3.2 * s
            self._box((0.0, 2.4 * s + miz_h * 0.5, -1.85 * s), (0.18 * s, miz_h, 0.18 * s), (92, 62, 38), parent=piv)
            self._box((-0.28 * s, 2.4 * s + miz_h * 0.55, -1.68 * s), (1.35 * s, 1.38 * s, 0.12 * s), sail_col, rot_z=7.0, parent=piv)
            self._box((0.68 * s, 2.4 * s + miz_h * 0.50, -1.66 * s), (0.52 * s, 0.96 * s, 0.11 * s), sail_col, rot_z=-14.0, parent=piv)
            # Prominent tattered Coat-of-Arms banner at mainmast peak + secondary stern banner + cabin lantern!
            self._add_heraldic_ship_banner(
                piv,
                pos=(0.14 * s, 1.3 * s + mast_h - 0.18 * s, 0.55 * s),
                scale=1.18 * s,
                field_rgb=(168, 38, 44),
                quarter_rgb=(34, 72, 148),
                rot=(0.0, -8.0, 0.0),
                tattered=True,
            )
            self._add_heraldic_ship_banner(
                piv,
                pos=(0.10 * s, 2.4 * s + miz_h - 0.12 * s, -1.85 * s),
                scale=0.82 * s,
                field_rgb=(34, 72, 148),
                quarter_rgb=(168, 38, 44),
                rot=(0.0, 12.0, 0.0),
                tattered=True,
            )
            # Ransacked deck cargo left behind on the looted ship deck
            self._box((-0.62 * s, 1.62 * s, 1.45 * s), (0.64 * s, 0.44 * s, 0.48 * s), (102, 66, 38), rot_y=24.0, parent=piv)
            self._box((0.56 * s, 1.58 * s, -0.35 * s), (0.52 * s, 0.52 * s, 0.72 * s), (124, 80, 46), rot_y=-32.0, parent=piv)
            self._box((0.0, 2.80 * s, -3.20 * s), (0.30 * s, 0.36 * s, 0.30 * s), (255, 224, 112), parent=piv_u, emissive=True)

    def _add_coastal_skiff(
        self,
        x: float,
        y: float,
        z: float,
        *,
        rot_y: float = 0.0,
        trim_rgb: tuple[int, int, int] = (54, 126, 178),
        has_sail: bool = False,
        has_lantern: bool = True,
        upended: bool = False,
    ) -> None:
        """Build a detailed coastal fishing skiff / smuggler rowboat with gunwales, benches, oars & lantern."""
        rot = (14.0, rot_y, 168.0) if upended else (0.0, rot_y, 0.0)
        y_off = y + (0.62 if upended else 0.0)
        piv = Entity(parent=self._static_parent(x, z, emissive=False), position=(x, y_off, z), rotation=rot)
        piv_u = Entity(parent=self._static_parent(x, z, emissive=True), position=(x, y_off, z), rotation=rot)
        hull = (122, 82, 48)
        hull_dk = (92, 60, 36)
        bench = (156, 114, 72)
        rope = (196, 174, 128)

        # Clinker-built lapstrake skiff hull: keel spine, planked bottom strakes, stepped side strakes, ribs & bow/stern
        hull_hi = (140, 96, 58)
        hull_shadow = (58, 36, 22)
        self._box((0.0, 0.015, 0.0), (0.14, 0.11, 2.58), hull_shadow, parent=piv)
        self._box((0.0, 0.055, 0.0), (1.02, 0.05, 2.34), hull_shadow, parent=piv)
        for bp_i, bx_p in enumerate((-0.36, -0.12, 0.12, 0.36)):
            self._box((bx_p, 0.088, 0.0), (0.21, 0.076, 2.28), hull_dk if bp_i % 2 == 0 else hull, parent=piv)
        for sx_s in (-1.0, 1.0):
            # 3 overlapping clinker hull strakes per flank + painted upper gunwale trim + interior framing ribs
            self._box((sx_s * 0.50, 0.165, 0.0), (0.09, 0.13, 2.34), hull_dk, parent=piv)
            self._box((sx_s * 0.53, 0.275, 0.0), (0.09, 0.13, 2.38), hull, parent=piv)
            self._box((sx_s * 0.56, 0.385, 0.0), (0.09, 0.13, 2.44), hull_hi, parent=piv)
            self._box((sx_s * 0.615, 0.400, 0.0), (0.036, 0.076, 2.36), trim_rgb, parent=piv)
            for rz_f in (-0.82, -0.10, 0.76):
                self._box((sx_s * 0.415, 0.235, rz_f), (0.06, 0.24, 0.07), hull_shadow, parent=piv)
        # Planked stern transom & stepped tapered prow stempost
        self._box((0.0, 0.255, -1.18), (1.06, 0.35, 0.10), hull_dk, parent=piv)
        self._box((0.0, 0.32, -1.24), (1.00, 0.13, 0.04), hull_hi, parent=piv)
        self._box((0.0, 0.28, 1.28), (0.74, 0.38, 0.36), hull, parent=piv)
        self._box((0.0, 0.32, 1.50), (0.38, 0.42, 0.26), hull_dk, parent=piv)
        self._box((0.0, 0.34, 1.66), (0.14, 0.48, 0.16), hull_shadow, parent=piv)
        # Wooden thwarts (benches)
        self._box((0.0, 0.350, -0.45), (0.98, 0.06, 0.26), bench, parent=piv)
        self._box((0.0, 0.350, 0.38), (0.98, 0.06, 0.26), bench, parent=piv)
        if upended:
            # Capsized hull weathering: barnacle clusters, draped sea-kelp & snapped oar lying on the sand beside it!
            self._box((-0.26, -0.04, -0.35), (0.28, 0.08, 0.32), (206, 200, 180), parent=piv)
            self._box((0.22, -0.04, 0.48), (0.24, 0.07, 0.26), (206, 200, 180), parent=piv)
            self._box((0.44, 0.06, -0.10), (0.26, 0.24, 0.78), (44, 114, 72), parent=piv)
            self._box((0.92, 0.48, 0.15), (0.07, 0.06, 1.85), (168, 132, 82), rot_y=24.0, parent=piv)
            self._box((1.24, 0.48, 0.88), (0.20, 0.04, 0.48), (156, 118, 70), rot_y=24.0, parent=piv)
        else:
            self._box((-0.18, 0.44, 0.05), (0.07, 0.05, 2.05), (176, 138, 86), rot_y=12.0, parent=piv)
            self._box((-0.36, 0.44, -0.82), (0.18, 0.04, 0.44), (162, 124, 74), rot_y=12.0, parent=piv)
            self._box((0.18, 0.44, -0.05), (0.07, 0.05, 2.05), (176, 138, 86), rot_y=-14.0, parent=piv)
            self._box((0.40, 0.44, -0.90), (0.18, 0.04, 0.44), (162, 124, 74), rot_y=-14.0, parent=piv)
            self._box((0.0, 0.42, 1.14), (0.32, 0.12, 0.32), rope, parent=piv)
            if has_sail:
                self._box((0.0, 1.48, 0.25), (0.12, 2.45, 0.12), hull_dk, parent=piv)
                self._box((0.0, 1.56, 0.12), (0.10, 1.75, 1.45), (242, 234, 214), rot_y=18.0, parent=piv)
            if has_lantern:
                self._box((0.0, 0.56, -1.18), (0.08, 0.34, 0.08), (58, 62, 70), parent=piv)
                self._box((0.0, 0.78, -1.18), (0.20, 0.24, 0.20), (255, 218, 102), parent=piv_u, emissive=True)

    def _add_coastal_palm(self, x: float, z: float, *, sc: float = 1.0, lean_deg: float = 12.0, yaw_deg: float = 0.0) -> None:
        """Build a wind-bent coastal palm tree crowning the sandy hills of Coral Cove."""
        y = float(sample_terrain_height(x, z))
        if y < WATER_LEVEL_COAST + 0.28:
            return
        piv = Entity(parent=self._static_parent(x, z, emissive=False), position=(x, y, z), rotation_y=yaw_deg)
        trunk_a = (138, 102, 66)
        trunk_b = (118, 84, 52)
        frond_a = (62, 148, 68)
        frond_b = (84, 168, 76)
        cur_y = 0.0
        cur_z = 0.0
        for seg in range(5):
            h_seg = 0.85 * sc
            tilt = lean_deg * (0.45 + seg * 0.22)
            rad = math.radians(tilt)
            seg_w = (0.38 - seg * 0.03) * sc
            self._box(
                (0.0, cur_y + h_seg * 0.5, cur_z + math.sin(rad) * h_seg * 0.4),
                (seg_w, h_seg * 1.06, seg_w),
                trunk_a if seg % 2 == 0 else trunk_b,
                rot_x=tilt,
                parent=piv,
            )
            self._box(
                (0.0, cur_y + h_seg * 0.82, cur_z + math.sin(rad) * h_seg * 0.72),
                (seg_w + 0.05 * sc, 0.10 * sc, seg_w + 0.05 * sc),
                (96, 68, 42),
                rot_x=tilt,
                rot_y=45.0,
                parent=piv,
            )
            cur_y += math.cos(rad) * h_seg
            cur_z += math.sin(rad) * h_seg
        # Coconuts & arched two-segment tropical palm fronds
        self._box((0.18 * sc, cur_y - 0.14 * sc, cur_z + 0.14 * sc), (0.22 * sc, 0.22 * sc, 0.22 * sc), (104, 68, 38), parent=piv)
        self._box((-0.16 * sc, cur_y - 0.16 * sc, cur_z - 0.10 * sc), (0.20 * sc, 0.20 * sc, 0.20 * sc), (94, 62, 34), parent=piv)
        for fi in range(6):
            ang = fi * 60.0 + 15.0
            rad_f = math.radians(ang)
            fx = math.sin(rad_f) * 1.15 * sc
            fz = math.cos(rad_f) * 1.15 * sc
            f_col = frond_a if fi % 2 == 0 else frond_b
            self._box(
                (fx * 0.46, cur_y + 0.16 * sc, cur_z + fz * 0.46),
                (0.44 * sc, 0.10 * sc, 1.25 * sc),
                f_col,
                rot_x=14.0,
                rot_y=ang,
                parent=piv,
            )
            self._box(
                (fx * 1.04, cur_y - 0.08 * sc, cur_z + fz * 1.04),
                (0.32 * sc, 0.08 * sc, 0.92 * sc),
                frond_b if fi % 2 == 0 else frond_a,
                rot_x=38.0,
                rot_y=ang,
                parent=piv,
            )
            self._box(
                (fx * 1.12, cur_y - 0.22 * sc, cur_z + fz * 1.12),
                (0.36 * sc, 0.10 * sc, 1.05 * sc),
                frond_b if fi % 2 == 0 else frond_a,
                rot_x=44.0,
                rot_y=ang,
                parent=piv,
            )

    def _add_dry_grass(self, prx: float, prz: float) -> None:
        """Wisps of straw across the prairie, stripped in spring. Own RNG, so other props do not move."""
        rng = np.random.default_rng(51877)
        blade = _unit_grass_blade_model()
        patches = [(prx + float(rng.uniform(-46.0, 48.0)), prz + float(rng.uniform(-40.0, 44.0))) for _ in range(260)]
        for cx, cz in [c for c in patches for _ in range(3)]:  # three wisps to a patch
            x = cx + float(rng.uniform(-0.55, 0.55))
            z = cz + float(rng.uniform(-0.55, 0.55))
            y = float(sample_terrain_height(x, z))
            if y < float(sample_water_level(x, z)) + 0.16:
                continue
            sc = float(rng.uniform(0.75, 1.25))
            piv = Entity(parent=self._static_parent(x, z), position=(x, y, z), rotation_y=float(rng.uniform(0.0, 360.0)))
            for k, height in enumerate((0.46, 0.34, 0.27)):
                # Each blade leaves the shared root in its own direction and droops toward the tip
                Entity(
                    parent=piv,
                    model=blade,
                    scale=(0.042 * sc, height * sc, height * sc),
                    rotation=(0.0, k * 127.0 + float(rng.uniform(-25.0, 25.0)), 0.0),
                    color=color.rgb32(*_DRY_GRASS_RGB[k % 2]),
                    shader=lit_with_shadows_shader,
                    double_sided=True,
                )

    def _build_extra_biome_props(self, rng: np.random.Generator) -> None:
        """Populate all 11 biomes with rich, chunk-batched stationary props (0 extra draw calls)."""

        # --- 2. GOLDEN PRAIRIE: Lush extra wildflower carpets, tall sunflowers & hay bales ---
        prx, prz = PRAIRIE_CENTER
        for k in range(135):
            fx = prx + float(rng.uniform(-46.0, 48.0))
            fz = prz + float(rng.uniform(-40.0, 44.0))
            self._add_wildflowers(fx, fz, sc=float(rng.uniform(0.9, 1.75)), variant=k % 3)
        for k in range(44):
            sx = prx + float(rng.uniform(-42.0, 44.0))
            sz = prz + float(rng.uniform(-36.0, 40.0))
            sy = float(sample_terrain_height(sx, sz))
            if sy < float(sample_water_level(sx, sz)) + 0.16:
                continue
            h_sf = float(rng.uniform(0.95, 1.45))
            self._box((sx, sy + h_sf * 0.5, sz), (0.10, h_sf, 0.10), (74, 136, 56))
            self._box((sx, sy + h_sf + 0.08, sz), (0.44, 0.44, 0.12), (252, 212, 46), rot_y=float(rng.uniform(-35, 35)))
            self._box((sx, sy + h_sf + 0.08, sz), (0.20, 0.20, 0.15), (96, 58, 31), rot_y=float(rng.uniform(-35, 35)))
        self._add_dry_grass(prx, prz)
        # --- 3. CORAL COVE: Pirate-looted ships, floating crates/barrels/boxes, boats, palms & beach items ---
        coa_x, coa_z = COAST_CENTER
        gr_x, gr_z = GROTTO_EXTERIOR_CENTER
        self._add_coastal_ship(coa_x + 10.5, coa_z - 20.5, rot_y=-38.0, half_submerged=False, scale=1.12)
        self._add_coastal_ship(coa_x - 4.5, coa_z - 22.0, rot_y=52.0, half_submerged=True, scale=1.15)
        # Floating crates, iron-banded barrels & pried-open looted cargo boxes scattered in the water around the ships & boats!
        self._add_floating_pirate_flotsam(
            coa_x + 10.5,
            coa_z - 20.5,
            (
                ("crate", -3.8, 2.2, 24.0, 9.0),
                ("barrel", -2.9, -3.4, 68.0, 12.0),
                ("box", 3.6, 1.8, -42.0, 8.0),
                ("crate", 4.4, -2.6, 51.0, -11.0),
                ("barrel", 1.2, 4.6, -18.0, 10.0),
                ("box", -4.6, -1.2, 114.0, -9.0),
            ),
        )
        self._add_floating_pirate_flotsam(
            coa_x - 4.5,
            coa_z - 22.0,
            (
                ("box", 3.4, 2.6, 34.0, 14.0),
                ("crate", -3.6, 1.9, -28.0, -12.0),
                ("barrel", -2.4, -3.8, 82.0, 11.0),
                ("crate", 2.9, -3.2, -64.0, 13.0),
                ("barrel", 4.5, 0.4, 19.0, -10.0),
                ("box", -0.8, 4.4, 142.0, 10.0),
            ),
        )
        self._add_floating_pirate_flotsam(
            coa_x,
            coa_z,
            (
                ("crate", -12.8, -7.2, 38.0, 11.0),
                ("barrel", -8.4, -7.8, -54.0, 9.0),
                ("box", -10.2, -9.6, 112.0, -12.0),
                ("barrel", 5.4, -9.8, 44.0, 8.0),
                ("crate", 9.0, -10.4, -26.0, -10.0),
                ("box", 19.4, -14.8, 76.0, 9.0),
                ("barrel", 23.6, -12.2, -35.0, 11.0),
            ),
        )
        # 4 distinct characterful coastal boats along Coral Cove (floating skiffs seated in bay water)
        self._add_coastal_skiff(coa_x + 7.2, WATER_LEVEL_COAST - 0.02, coa_z - 16.5, rot_y=22.0, trim_rgb=(54, 132, 186), has_lantern=True)
        bx_sk, bz_sk = coa_x - 18.5, coa_z + 2.5
        self._add_coastal_skiff(bx_sk, float(sample_terrain_height(bx_sk, bz_sk)), bz_sk, rot_y=-42.0, trim_rgb=(178, 48, 46), has_lantern=True)
        up_x, up_z = coa_x - 14.2, coa_z - 1.0
        self._add_coastal_skiff(up_x, float(sample_terrain_height(up_x, up_z)), up_z, rot_y=118.0, trim_rgb=(196, 152, 62), upended=True)
        self._add_coastal_skiff(coa_x + 21.5, WATER_LEVEL_COAST - 0.02, coa_z - 18.0, rot_y=-64.0, trim_rgb=(48, 146, 128), has_sail=True, has_lantern=True)

        # Wind-bent coastal palm trees crowning the sandy hills & bluffs across the extent of Coral Cove
        for px_o, pz_o, psc, plean, pyaw in (
            (-28.0, 14.0, 1.15, 14.0, 35.0),
            (-22.5, 18.5, 0.95, 11.0, -25.0),
            (-14.0, 16.0, 1.05, 13.0, 80.0),
            (-4.0, 21.0, 1.10, 12.0, -55.0),
            (11.5, 15.5, 1.08, 15.0, 145.0),
            (19.0, 12.5, 1.18, 14.0, 210.0),
            (26.5, 8.0, 0.96, 12.0, -110.0),
            (31.0, 16.5, 1.12, 13.0, 18.0),
            (-34.0, 6.5, 1.02, 15.0, 120.0),
        ):
            self._add_coastal_palm(coa_x + px_o, coa_z + pz_o, sc=psc, lean_deg=plean, yaw_deg=pyaw)

        # Warm crackling beach driftwood firepit near the beached smuggler skiff
        bfx, bfz = coa_x - 16.2, coa_z + 4.4
        bfy = float(sample_terrain_height(bfx, bfz))
        for si in range(6):
            ang = si * (math.pi / 3.0)
            self._box((bfx + math.cos(ang) * 0.62, bfy + 0.14, bfz + math.sin(ang) * 0.62), (0.34, 0.24, 0.34), (118, 122, 128), rot_y=si * 28.0)
        self._box((bfx, bfy + 0.16, bfz), (0.85, 0.18, 0.20), (104, 70, 42), rot_y=28.0)
        self._box((bfx, bfy + 0.16, bfz), (0.85, 0.18, 0.20), (104, 70, 42), rot_y=-34.0)
        self._box((bfx, bfy + 0.44, bfz), (0.36, 0.56, 0.36), (255, 146, 42), emissive=True)
        self._box((bfx, bfy + 0.50, bfz), (0.20, 0.36, 0.20), (255, 232, 126), emissive=True)

        # --- 8. LANTERN FEN: Cattail reed clusters & extra blooming lily pads ---
        fen_x, fen_z = FEN_CENTER
        for k in range(48):
            rx_f = fen_x + float(rng.uniform(-30.0, 30.0))
            rz_f = fen_z + float(rng.uniform(-28.0, 28.0))
            ry_f = float(sample_terrain_height(rx_f, rz_f))
            if abs(ry_f - WATER_LEVEL_FEN) < 0.48:
                # Cattail reeds rising from marsh shallows
                for r_i in range(3):
                    ox = (r_i - 1) * 0.18
                    oz = (r_i % 2) * 0.16
                    rh = 0.95 + r_i * 0.18
                    self._box((rx_f + ox, max(ry_f, WATER_LEVEL_FEN) + rh * 0.5, rz_f + oz), (0.07, rh, 0.07), _FEN_REED)
                    self._box((rx_f + ox, max(ry_f, WATER_LEVEL_FEN) + rh - 0.12, rz_f + oz), (0.12, 0.26, 0.12), (108, 66, 38))

        # --- 9. PETRIFIED BADLANDS: Fossilized ribcage arches ---
        bad_x, bad_z = BADLANDS_CENTER
        for r_idx, (rbx, rbz, rrot) in enumerate((
            (bad_x + 11.0, bad_z - 7.0, 24.0),
            (bad_x - 14.0, bad_z - 12.0, -36.0),
            (bad_x + 7.5, bad_z + 13.5, 68.0),
        )):
            rby = float(sample_terrain_height(rbx, rbz))
            rpiv = Entity(parent=self._static_parent(rbx, rbz, emissive=False), position=(rbx, rby, rbz), rotation_y=rrot)
            for rib in range(4):
                rz_o = (rib - 1.5) * 1.15
                self._box((-0.95, 0.85, rz_o), (0.28, 1.75, 0.28), (228, 220, 198), rot_z=-26, parent=rpiv)
                self._box((0.95, 0.85, rz_o), (0.28, 1.75, 0.28), (228, 220, 198), rot_z=26, parent=rpiv)

        # --- 11. OBSIDIAN CALDERA: Orc war-totems ---
        cal_x, cal_z = CALDERA_CENTER
        for k in range(26):
            cx_v = cal_x + float(rng.uniform(-34.0, 34.0))
            cz_v = cal_z + float(rng.uniform(-34.0, 34.0))
            if math.hypot(cx_v - KEEP_EXTERIOR_CENTER[0], cz_v - KEEP_EXTERIOR_CENTER[1]) < 11.0:
                continue
            cy_v = float(sample_terrain_height(cx_v, cz_v))
            ry_t = float(rng.uniform(0, 180))
            if k % 3 == 0:
                # Orc war-totem pole with bleached skull trophy & crimson cloth strips
                self._box((cx_v, cy_v + 0.95, cz_v), (0.22, 1.90, 0.22), (72, 48, 32), rot_y=ry_t)
                self._box((cx_v, cy_v + 1.48, cz_v), (0.92, 0.14, 0.16), (78, 52, 34), rot_y=ry_t)
                self._box((cx_v, cy_v + 1.88, cz_v), (0.38, 0.36, 0.38), (222, 212, 192), rot_y=ry_t)
                self._box((cx_v, cy_v + 1.15, cz_v), (0.34, 0.56, 0.26), (164, 34, 28), rot_y=ry_t)

        # --- 12. DARK FOREST: Thick brown medieval trees + 3 classic green/brown/red/blue woodland landmarks ---
        self._build_dark_forest_structures(rng)

        # --- 13. CROWNWATCH VILLAGE: Half-timbered medieval border hamlet with red & blue pennants ---
        self._build_crownwatch_village(rng)
        self._build_shop_exteriors()

        # --- 14. GRAND MERCHANT FAIRE: Traveling medieval pavilions, striped tents & display wares ---
        self._build_medieval_faire(rng)
        build_cemetery(self)

        # --- 15. CINDERSTEAD: Comet-struck Mordheim-inspired ruined frontier town & outskirts camp ---
        self._build_cinderstead_town(rng)

    def _add_dark_forest_tree(
        self,
        x: float,
        z: float,
        sc: float = 1.0,
        rot_deg: float = 0.0,
        leaves: tuple = _WOODLAND_LEAVES,
        add_collider: bool = True,
    ) -> None:
        """Tall old-growth broadleaf: flared thick trunk, forked boughs and a high crown of faceted puffs."""
        y = float(sample_terrain_height(x, z))
        piv = Entity(parent=self._static_parent(x, z), position=(x, y, z), rotation_y=rot_deg)
        bark_dark = (74, 42, 22)
        bark_mid = (96, 56, 30)
        leaf_dark, leaf_mid, leaf_bright = leaves

        # Flared buttress roots and a furrowed trunk that keeps the crown well above head height
        self._box((0.0, 0.30 * sc, 0.0), (1.30 * sc, 0.62 * sc, 1.30 * sc), bark_dark, rot_y=30.0, parent=piv)
        self._box((0.0, 0.24 * sc, 0.0), (1.62 * sc, 0.46 * sc, 0.62 * sc), bark_dark, rot_y=48.0, parent=piv)
        self._box((0.0, 2.30 * sc, 0.0), (0.82 * sc, 4.10 * sc, 0.82 * sc), bark_mid, parent=piv)
        self._box((0.0, 2.20 * sc, 0.0), (0.90 * sc, 3.60 * sc, 0.30 * sc), bark_dark, parent=piv)
        for yaw, tilt, base_y, length, bark in (
            (90, 52, 3.5, 1.8, bark_mid), (265, 48, 3.8, 1.7, bark_dark),
            (5, 40, 4.0, 1.6, bark_dark), (180, 56, 3.3, 1.5, bark_mid),
        ):
            self._bone_beam(piv, (0.0, base_y * sc, 0.0), yaw, tilt, length * sc, 0.32 * sc, bark)

        ell_8_4 = _unit_ellipsoid_model(segs=8, rings=4)
        ell_7_4 = _unit_ellipsoid_model(segs=7, rings=4)
        for model, pos, size, rgb in (
            (ell_8_4, (0.00, 4.75, 0.00), (1.70, 1.15, 1.62), leaf_mid),
            (ell_7_4, (1.40, 4.40, 0.47), (1.23, 0.86, 1.17), leaf_dark),
            (ell_7_4, (-1.38, 4.62, -0.53), (1.20, 0.86, 1.15), leaf_dark),
            (ell_7_4, (-0.41, 4.25, 1.23), (1.06, 0.75, 1.03), leaf_mid),
            (ell_7_4, (0.53, 4.55, -1.29), (1.06, 0.78, 1.00), leaf_dark),
            (ell_7_4, (0.59, 5.65, 0.33), (1.17, 0.83, 1.13), leaf_bright),
            (ell_7_4, (-0.64, 5.84, -0.21), (0.99, 0.72, 0.94), leaf_mid),
            (ell_7_4, (0.05, 6.42, 0.05), (0.78, 0.58, 0.74), leaf_bright),
        ):
            Entity(
                parent=piv,
                model=model,
                position=(pos[0] * sc, pos[1] * sc, pos[2] * sc),
                scale=(size[0] * sc, size[1] * sc, size[2] * sc),
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
                double_sided=True,
            )
        if add_collider:
            self.data.add_collider(x, z, 0.72 * sc)

    def _scatter_badlands_bone_props(
        self,
        bad_x: float,
        bad_z: float,
        gx_b: float,
        gz_b: float,
        os_x: float,
        os_z: float,
    ) -> None:
        """Scatter ~28 weathered bone & skeleton props across the Petrified Badlands and its outskirts.

        Uses its own seeded RNG so adding/removing badlands props does not shift
        procedural placement in neighboring biomes.
        """
        bone_rng = np.random.default_rng(94127)
        bone_bright = (242, 234, 214)
        bone_ivory = (224, 214, 190)
        bone_shade = (188, 176, 152)
        socket_dark = (68, 56, 44)

        keep_clear = (
            (gx_b, gz_b, 6.5),
            (os_x, os_z, 12.5),
            (bad_x + 11.0, bad_z - 7.0, 4.5),
            (bad_x - 14.0, bad_z - 12.0, 4.5),
            (bad_x + 7.5, bad_z + 13.5, 4.5),
            (bad_x - 35.0, bad_z + 23.0, 8.0),  # fast-travel arrival & test chests
        )

        target_count = 28
        placed: list[tuple[float, float]] = []
        for _ in range(450):
            if len(placed) >= target_count:
                break
            bx = bad_x + float(bone_rng.uniform(-46.0, 46.0))
            bz = bad_z + float(bone_rng.uniform(-46.0, 46.0))
            if any(math.hypot(bx - cx, bz - cz) < rad for cx, cz, rad in keep_clear):
                continue
            if any(math.hypot(bx - px, bz - pz) < 5.8 for px, pz in placed):
                continue
            idx = len(placed)
            placed.append((bx, bz))
            by = float(sample_terrain_height(bx, bz))
            sc = float(bone_rng.uniform(0.72, 1.40))
            if math.hypot(bx - bad_x, bz - bad_z) > 28.0:
                sc *= 0.85
            rot_y = float(bone_rng.uniform(0.0, 360.0))
            piv = Entity(
                parent=self._static_parent(bx, bz, emissive=False),
                position=(bx, by, bz),
                rotation_y=rot_y,
                scale=sc,
            )
            kind = idx % 4
            # Seat the bones straight on the sand (no pedestal): sink each pile until its lowest pieces touch.
            piv.y = by - (0.12, 0.0, 0.05, 0.06)[kind] * sc

            if kind == 0:
                # Half-buried horned beast skull
                self._box((0.0, 0.42, -0.05), (0.88, 0.54, 0.84), bone_ivory, rot_x=6, parent=piv)
                self._box((0.0, 0.60, 0.34), (0.96, 0.14, 0.24), bone_bright, rot_x=6, parent=piv)
                self._box((0.0, 0.34, 0.58), (0.54, 0.32, 0.58), bone_ivory, rot_x=8, parent=piv)
                self._box((0.0, 0.36, 0.86), (0.18, 0.14, 0.08), socket_dark, rot_x=8, parent=piv)
                for tx in (-0.16, 0.0, 0.16):
                    self._box((tx, 0.17, 0.78), (0.09, 0.10, 0.09), bone_bright, parent=piv)
                for sx in (-1.0, 1.0):
                    self._box((sx * 0.42, 0.44, 0.24), (0.12, 0.18, 0.18), socket_dark, parent=piv)
                    # Segmented outward-curving horn
                    self._box((sx * 0.52, 0.58, -0.18), (0.28, 0.20, 0.20), bone_shade, rot_z=sx * 18, parent=piv)
                    self._box((sx * 0.78, 0.68, -0.12), (0.36, 0.15, 0.15), bone_ivory, rot_z=sx * 30, rot_y=sx * -20, parent=piv)
                    self._box((sx * 1.02, 0.84, 0.04), (0.28, 0.11, 0.11), bone_bright, rot_z=sx * 48, rot_y=sx * -34, parent=piv)

            elif kind == 1:
                # Curving spine / vertebra chain lying on the sand
                for vi in range(6):
                    vz = (vi - 2.5) * 0.48
                    vx = math.sin(vi * 0.65) * 0.24
                    bulk = math.sin((vi + 0.5) / 6.0 * math.pi)  # thickest mid-spine
                    vs = 0.82 + bulk * 0.36
                    vy = 0.16 * vs
                    self._box((vx, vy, vz), (0.48 * vs, 0.34 * vs, 0.30 * vs), bone_ivory, rot_y=math.cos(vi * 0.65) * 14, parent=piv)
                    self._box((vx, vy + 0.26 * vs, vz), (0.14 * vs, 0.36 * vs, 0.18 * vs), bone_shade, rot_x=-14, parent=piv)
                    self._box((vx, vy + 0.04 * vs, vz), (0.82 * vs, 0.12 * vs, 0.16 * vs), bone_bright, rot_y=math.cos(vi * 0.65) * 14, parent=piv)

            elif kind == 2:
                # Scattered long-bone / femur & skull pile
                for fx, fy, fz, frot_y, frot_z, flen in (
                    (-0.18, 0.18, 0.04, 24.0, 6.0, 1.44),
                    (0.22, 0.24, -0.06, -46.0, -8.0, 1.32),
                    (0.02, 0.16, 0.42, 78.0, 4.0, 1.18),
                ):
                    bp = Entity(parent=piv, position=(fx, fy, fz), rotation_y=frot_y, rotation_z=frot_z)
                    self._box((0.0, 0.0, 0.0), (0.16, 0.14, flen), bone_ivory, parent=bp)
                    for end in (-1.0, 1.0):
                        self._box((0.0, 0.0, end * (flen * 0.5)), (0.34, 0.20, 0.22), bone_bright, parent=bp)
                sk = Entity(parent=piv, position=(-0.44, 0.30, -0.44), rotation_y=36.0, rotation_z=14.0)
                self._box((0.0, 0.0, 0.0), (0.48, 0.42, 0.50), bone_ivory, parent=sk)
                self._box((0.0, -0.14, 0.14), (0.32, 0.16, 0.24), bone_shade, parent=sk)
                for sx in (-0.12, 0.12):
                    self._box((sx, 0.04, 0.24), (0.11, 0.11, 0.08), socket_dark, parent=sk)

            else:
                # Shattered ribcage fragment partially buried in badlands sand
                for si in range(4):
                    sz = (si - 1.5) * 0.58
                    self._box((0.0, 0.18, sz), (0.36, 0.26, 0.34), bone_shade if si % 2 else bone_ivory, parent=piv)
                for ri, (rz, lh, rh) in enumerate((
                    (-0.82, 1.38, 1.24),
                    (-0.24, 1.56, 0.78),  # snapped shorter right rib
                    (0.34, 1.32, 1.44),
                )):
                    self._box((-0.62, 0.16 + lh * 0.38, rz), (0.20, lh, 0.20), bone_ivory, rot_z=-26 + ri * 4, parent=piv)
                    self._box((-0.26, 0.18 + lh * 0.74, rz), (0.52, 0.18, 0.18), bone_bright, rot_z=18, parent=piv)
                    self._box((0.60, 0.16 + rh * 0.38, rz), (0.20, rh, 0.20), bone_ivory, rot_z=24 - ri * 3, parent=piv)
                    if rh > 1.0:
                        self._box((0.26, 0.18 + rh * 0.74, rz), (0.48, 0.18, 0.18), bone_bright, rot_z=-18, parent=piv)
                # Loose bone shards resting on the sand
                self._box((0.88, 0.13, 0.88), (0.54, 0.12, 0.14), bone_shade, rot_y=32, parent=piv)
                self._box((-0.82, 0.13, 0.94), (0.42, 0.12, 0.14), bone_bright, rot_y=-48, parent=piv)

    def _build_dark_forest_structures(self, rng: np.random.Generator) -> None:
        """Build the cozy medieval Dark Forest landmarks & thick brown ancient woodland."""
        df_x, df_z = DARK_FOREST_CENTER
        bark = (94, 54, 28)
        bark_d = (70, 40, 22)
        stone = (158, 162, 168)
        stone_d = (98, 102, 110)
        roof_blue = (34, 96, 198)
        flag_red = (206, 44, 44)
        leaf_g, leaf_b = _HOLLOW_TREE_LEAVES
        timber = (118, 74, 40)
        black_iron = (32, 34, 40)
        torch_glow = (255, 212, 86)

        # --- Landmark 1: Hollow Tree Fortress (center of Dark Forest) ---
        fy = float(sample_terrain_height(df_x, df_z))
        piv = Entity(parent=self._static_parent(df_x, df_z), position=(df_x, fy, df_z))
        piv_u = Entity(parent=self._static_parent(df_x, df_z, emissive=True), position=(df_x, fy, df_z))
        bark_crev = (48, 26, 14)
        stone_mortar = (58, 62, 68)
        stone_pale = (188, 194, 202)
        blue_shades = (roof_blue, (48, 112, 214), (26, 78, 172), (40, 104, 204))

        # 1. Layered mossy woodland knoll & staggered cut-stone retaining walls flanking the gateway
        self._box((0.0, 0.42, 1.55), (10.8, 1.04, 4.24), (28, 102, 42), parent=piv)
        self._box((-2.8, 0.96, 1.75), (4.6, 0.10, 3.6), (42, 134, 54), rot_y=6.0, parent=piv)
        self._box((3.1, 0.96, 1.70), (4.2, 0.10, 3.5), (36, 124, 48), rot_y=-5.0, parent=piv)
        for rw_i, (rw_cx, rw_w) in enumerate(((-2.55, 2.80), (2.75, 2.60))):
            self._box((rw_cx, 0.54, 0.36), (rw_w, 1.06, 1.32), stone_mortar, parent=piv)
            self._box((rw_cx, 1.11, 0.36), (rw_w + 0.12, 0.09, 1.42), stone, parent=piv)
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=-0.30, out_s=-1.0,
                u0=rw_cx - 0.5 * rw_w + 0.08, u1=rw_cx + 0.5 * rw_w - 0.08, y0=0.06, y1=1.03,
                n_rows=3, n_cols=3, base_rgb=stone_d, seed_tag=250 + rw_i,
                gap_u=0.026, gap_y=0.024, d_out_std=0.022, d_out_boss=0.036, tone_spread=12,
            )

        # 2. Left Great Hollow Tree Keep (furrowed staggered bark trunk + quoined ashlar battlements + blue shingle roofs)
        self._box((-3.6, 0.46, 1.5), (3.36, 0.88, 3.36), bark_d, parent=piv)
        self._box((-3.6, 0.38, 1.5), (3.56, 0.68, 1.90), (58, 34, 18), rot_y=45.0, parent=piv)
        self._box((-3.6, 3.02, 1.5), (2.64, 5.16, 2.64), bark_crev, parent=piv)
        for f_i, (ax_k, sgn_k) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
            wp_k = (1.5 if ax_k == "z" else -3.6) + sgn_k * 1.32
            u_c_k = -3.6 if ax_k == "z" else 1.5
            self._add_staggered_wall_panel(
                piv, axis=ax_k, wall_plane=wp_k, out_s=sgn_k,
                u0=u_c_k - 1.24, u1=u_c_k + 1.24, y0=0.94, y1=5.20,
                n_rows=7, n_cols=4, base_rgb=bark, seed_tag=254 + f_i,
                gap_u=0.030, gap_y=0.024, d_out_std=0.026, d_out_boss=0.044, tone_spread=13,
            )
        # Keep stone crown turret: recessed mortar core + interlocking quoins + staggered grey ashlar + coped merlons
        self._box((-3.6, 5.26, 1.5), (3.24, 0.14, 3.24), stone_d, parent=piv)
        self._box((-3.6, 5.90, 1.5), (3.06, 1.14, 3.06), stone_mortar, parent=piv)
        kq_l, kq_s, kq_g = 0.28, 0.18, 0.026
        for q_i, (sx_k, sz_k) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                piv, cx_q=-3.6 + sx_k * 1.53, cz_q=1.5 + sz_k * 1.53, sx_s=sx_k, sz_s=sz_k,
                y0=5.36, y1=6.44, n_rows=3, shades=(stone_pale, stone), seed_tag=258 + q_i,
                arm_long=kq_l, arm_short=kq_s, proud=0.042, gap_y=kq_g,
            )
        for f_i, (ax_k, sgn_k) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
            wp_s = (1.5 if ax_k == "z" else -3.6) + sgn_k * 1.53
            uc_s = -3.6 if ax_k == "z" else 1.5
            in_ev = (kq_l if ax_k == "z" else kq_s) + kq_g
            in_od = (kq_s if ax_k == "z" else kq_l) + kq_g
            self._add_staggered_wall_panel(
                piv, axis=ax_k, wall_plane=wp_s, out_s=sgn_k,
                u0=uc_s - 1.53, u1=uc_s + 1.53, y0=5.36, y1=6.44,
                n_rows=3, n_cols=3, base_rgb=stone, seed_tag=262 + f_i,
                gap_u=kq_g, gap_y=kq_g, d_out_std=0.020, d_out_boss=0.032,
                inset_l_even=in_ev, inset_l_odd=in_od, inset_r_even=in_ev, inset_r_odd=in_od, tone_spread=12,
            )
        self._box((-3.6, 6.51, 1.5), (3.28, 0.10, 3.28), stone_pale, parent=piv)
        for mx in (-4.8, -3.6, -2.4):
            for mz_m in (0.12, 2.88):
                self._box((mx, 6.76, mz_m), (0.64, 0.40, 0.34), black_iron, parent=piv)
                self._box((mx, 6.99, mz_m), (0.70, 0.06, 0.40), stone_d, parent=piv)
        # Staggered royal-blue shingled side roofs + layered green woodland boughs
        sin32, cos32 = math.sin(math.radians(32.0)), math.cos(math.radians(32.0))
        for s_rf, rx_rf, rz_deg in ((-1.0, -5.36, -32.0), (1.0, -1.84, 32.0)):
            self._box((rx_rf, 4.30, 1.5), (1.76, 0.12, 2.34), bark_d, rot_z=rz_deg, parent=piv)
            for rc_i in range(3):
                t_b = 2 - rc_i
                s_c = -0.50 + rc_i * 0.50
                n_c = 0.08 + t_b * 0.022
                xc_rf = rx_rf + s_rf * (s_c * cos32 + n_c * sin32)
                yc_c = 4.30 - s_c * sin32 + n_c * cos32
                is_odd_rf = (rc_i % 2 == 1)
                wts_rf = ([0.5, 1.0, 1.0, 0.5] if is_odd_rf else [1.0, 1.0, 1.0])
                z_span_rf = 2.26 - (0.044 if is_odd_rf else 0.0)
                z_cur_rf = 1.5 - 0.5 * z_span_rf
                p_rf = z_span_rf / 3.0
                for cz_i, wt_rf in enumerate(wts_rf):
                    sw_rf = wt_rf * p_rf
                    zc_rf = z_cur_rf + 0.5 * sw_rf
                    z_cur_rf += sw_rf
                    self._box(
                        (xc_rf, yc_c, zc_rf),
                        (0.58, 0.08 + t_b * 0.014, max(0.12, sw_rf - 0.028)),
                        blue_shades[(rc_i * 3 + cz_i + (0 if s_rf < 0 else 1)) % 4],
                        rot_z=rz_deg,
                        parent=piv,
                    )
        self._box((-5.25, 5.26, 1.5), (2.16, 0.48, 2.24), leaf_g, parent=piv)
        self._box((-5.15, 5.56, 1.45), (1.56, 0.34, 1.62), leaf_b, rot_y=28.0, parent=piv)
        self._box((-2.15, 5.46, 2.45), (1.92, 0.46, 1.84), leaf_b, parent=piv)
        # Crimson medieval flag atop left keep
        self._box((-4.6, 7.65, 0.3), (0.12, 1.65, 0.12), bark_d, parent=piv)
        self._box((-4.05, 8.22, 0.3), (1.15, 0.40, 0.10), flag_red, parent=piv)

        # 3. Right Hollow Lookout Tower (furrowed bark trunk + quoined stone bastion + slatted crow's nest)
        self._box((4.0, 0.46, 1.5), (2.94, 0.88, 2.94), bark_d, parent=piv)
        self._box((4.0, 0.38, 1.5), (3.12, 0.66, 1.66), (54, 30, 16), rot_y=45.0, parent=piv)
        self._box((4.0, 3.22, 1.5), (2.24, 5.56, 2.24), bark_crev, parent=piv)
        for f_i, (ax_r, sgn_r) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
            wp_r = (1.5 if ax_r == "z" else 4.0) + sgn_r * 1.12
            uc_r = 4.0 if ax_r == "z" else 1.5
            self._add_staggered_wall_panel(
                piv, axis=ax_r, wall_plane=wp_r, out_s=sgn_r,
                u0=uc_r - 1.04, u1=uc_r + 1.04, y0=0.94, y1=5.52,
                n_rows=8, n_cols=3, base_rgb=bark_d, seed_tag=266 + f_i,
                gap_u=0.028, gap_y=0.024, d_out_std=0.024, d_out_boss=0.042, tone_spread=13,
            )
        self._box((4.0, 5.56, 1.5), (2.76, 0.14, 2.76), stone_d, parent=piv)
        self._box((4.0, 6.32, 1.5), (2.56, 1.38, 2.56), stone_mortar, parent=piv)
        for q_i, (sx_r, sz_r) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                piv, cx_q=4.0 + sx_r * 1.28, cz_q=1.5 + sz_r * 1.28, sx_s=sx_r, sz_s=sz_r,
                y0=5.66, y1=6.98, n_rows=3, shades=(stone_pale, stone), seed_tag=270 + q_i,
                arm_long=0.26, arm_short=0.16, proud=0.040, gap_y=0.026,
            )
        for f_i, (ax_r, sgn_r) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
            wp_rs = (1.5 if ax_r == "z" else 4.0) + sgn_r * 1.28
            uc_rs = 4.0 if ax_r == "z" else 1.5
            in_ev = (0.26 if ax_r == "z" else 0.16) + 0.026
            in_od = (0.16 if ax_r == "z" else 0.26) + 0.026
            self._add_staggered_wall_panel(
                piv, axis=ax_r, wall_plane=wp_rs, out_s=sgn_r,
                u0=uc_rs - 1.28, u1=uc_rs + 1.28, y0=5.66, y1=6.98,
                n_rows=3, n_cols=3, base_rgb=stone, seed_tag=274 + f_i,
                gap_u=0.026, gap_y=0.026, d_out_std=0.020, d_out_boss=0.032,
                inset_l_even=in_ev, inset_l_odd=in_od, inset_r_even=in_ev, inset_r_odd=in_od, tone_spread=12,
            )
        # Black-iron & timber slatted Crow's Nest parapet deck
        self._box((4.0, 7.08, 1.5), (2.86, 0.14, 2.86), black_iron, parent=piv)
        for sgn_cn in (-1.0, 1.0):
            for cn_o in (-1.32, -0.44, 0.44, 1.32):
                self._box((4.0 + cn_o, 7.36, 1.5 + sgn_cn * 1.34), (0.12, 0.44, 0.12), black_iron, parent=piv)
                if abs(cn_o) < 1.28:
                    self._box((4.0 + sgn_cn * 1.34, 7.36, 1.5 + cn_o), (0.12, 0.44, 0.12), black_iron, parent=piv)
            self._box((4.0, 7.56, 1.5 + sgn_cn * 1.34), (2.82, 0.09, 0.14), black_iron, parent=piv)
            self._box((4.0 + sgn_cn * 1.34, 7.56, 1.5), (0.14, 0.09, 2.54), black_iron, parent=piv)
        self._box((5.45, 5.60, 1.5), (1.94, 0.44, 1.94), leaf_g, parent=piv)
        self._box((5.35, 5.88, 1.5), (1.36, 0.30, 1.36), leaf_b, rot_y=32.0, parent=piv)
        self._box((2.58, 5.82, 1.5), (1.82, 0.42, 1.82), leaf_b, parent=piv)
        self._box((4.8, 8.15, 0.5), (0.12, 1.45, 0.12), bark_d, parent=piv)
        self._box((5.32, 8.65, 0.5), (1.05, 0.36, 0.10), flag_red, parent=piv)

        # 4. Planked Timber Walkway Bridge connecting the two hollow tree towers + baluster railings & climbing ladder
        for z_jb in (0.98, 2.02):
            self._box((0.2, 3.74, z_jb), (4.36, 0.14, 0.16), bark_d, parent=piv)
        bridge_shades = (timber, (132, 84, 48), (102, 62, 34), (124, 78, 44))
        for bp_i in range(13):
            bx_p = -2.20 + bp_i * 0.40
            self._box((bx_p, 3.86, 1.50), (0.35, 0.09, 1.38), bridge_shades[bp_i % 4], parent=piv)
        for z_rl in (0.88, 2.12):
            for rp_x in (-1.95, -1.23, -0.51, 0.20, 0.91, 1.63, 2.35):
                self._box((rp_x, 4.22, z_rl), (0.10, 0.64, 0.10), bark_d, parent=piv)
            self._box((0.2, 4.56, z_rl), (4.56, 0.11, 0.13), bark_d, parent=piv)
            self._box((0.2, 4.24, z_rl), (4.44, 0.07, 0.07), timber, parent=piv)
        # Runged wooden watchman's ladder leaning beside the right tower
        for lx_f in (2.34, 2.82):
            self._box((lx_f, 2.02, 0.34), (0.09, 3.88, 0.10), timber, rot_x=-11.0, parent=piv)
        for rg_f in range(8):
            self._box((2.58, 0.42 + rg_f * 0.46, -0.02 + rg_f * 0.089), (0.40, 0.06, 0.07), bark, rot_x=-11.0, parent=piv)

        # 5. Bolstered Enterable Hollow-Tree Fortress Gateway centered beneath the bridge (zero Z-fighting!)
        self._box((0.1, 1.85, 1.50), (3.42, 3.12, 2.10), bark_crev, parent=piv)
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=2.55, out_s=1.0,
            u0=-1.52, u1=1.72, y0=0.35, y1=3.32,
            n_rows=5, n_cols=5, base_rgb=bark_d, seed_tag=278,
            gap_u=0.028, gap_y=0.024, d_out_std=0.022, d_out_boss=0.038, tone_spread=12,
        )
        # Dressed ashlar stone gateway surround (split cleanly around the recessed planked oak door!)
        self._box((0.1, 1.72, 0.44), (2.52, 2.76, 0.36), stone_mortar, parent=piv)
        for s_g, gx_u0, gx_u1 in ((-1.0, -1.12, -0.70), (1.0, 0.90, 1.32)):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=0.26, out_s=-1.0,
                u0=gx_u0, u1=gx_u1, y0=0.38, y1=3.02,
                n_rows=6, n_cols=1, base_rgb=stone, seed_tag=280 + (0 if s_g < 0 else 1),
                gap_u=0.024, gap_y=0.024, d_out_std=0.020, d_out_boss=0.032, tone_spread=12,
            )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=0.26, out_s=-1.0,
            u0=-0.68, u1=0.88, y0=2.58, y1=3.02,
            n_rows=1, n_cols=3, base_rgb=stone, seed_tag=282,
            gap_u=0.024, gap_y=0.020, d_out_std=0.020, d_out_boss=0.032, tone_spread=12,
        )
        self._box((0.1, 2.79, 0.20), (0.44, 0.46, 0.10), stone_pale, parent=piv)
        # Staggered royal-blue shingle gateway canopy hood
        self._box((0.1, 3.16, 0.28), (2.88, 0.10, 0.62), bark_d, rot_x=18.0, parent=piv)
        for gc_i in range(2):
            tb_g = 1 - gc_i
            gz_c = 0.42 - gc_i * 0.28
            gy_c = 3.22 + (0.28 - gz_c) * math.sin(math.radians(18.0)) + tb_g * 0.022
            is_odd_g = (gc_i % 2 == 1)
            wts_g = ([0.5, 1.0, 1.0, 1.0, 0.5] if is_odd_g else [1.0, 1.0, 1.0, 1.0])
            x_span_g = 2.82 - (0.044 if is_odd_g else 0.0)
            x_cur_g = 0.1 - 0.5 * x_span_g
            p_g = x_span_g / 4.0
            for gx_i, wt_g in enumerate(wts_g):
                sw_g = wt_g * p_g
                xc_g = x_cur_g + 0.5 * sw_g
                x_cur_g += sw_g
                self._box(
                    (xc_g, gy_c, gz_c),
                    (max(0.10, sw_g - 0.026), 0.085 + tb_g * 0.012, 0.34),
                    blue_shades[(gc_i * 3 + gx_i * 5) % 4],
                    rot_x=18.0,
                    parent=piv,
                )
        # Richly planked dark-oak entrance door stepped cleanly proud of the gateway backing
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=piv),
            axis="z", u_c=0.1, y_c=1.46, n_ref=0.24, out_s=-1.0,
            door_w=1.52, door_h=2.14, wood_rgb=(64, 38, 22), batten_rgb=(40, 24, 14),
            backing_rgb=(28, 16, 10), iron_rgb=black_iron, hardware_rgb=(224, 186, 68),
            include_backing=True, backing_depth=0.08, seed_tag=89,
        )
        # Forestmen Archery Target Butt (straw bale + red/white/gold bullseye) & stacked barrels
        self._box((6.2, 0.95, -0.4), (0.18, 1.35, 0.18), bark_d, rot_x=-14, parent=piv)
        self._box((6.2, 1.32, -0.62), (1.08, 1.08, 0.28), (212, 182, 108), parent=piv)
        self._box((6.2, 1.32, -0.78), (0.76, 0.76, 0.06), (236, 232, 224), parent=piv)
        self._box((6.2, 1.32, -0.82), (0.48, 0.48, 0.06), flag_red, parent=piv)
        self._box((6.2, 1.32, -0.86), (0.20, 0.20, 0.06), (242, 196, 54), parent=piv)
        self._box((-5.4, 0.55, -0.6), (0.68, 0.88, 0.68), timber, parent=piv)
        self._box((-4.6, 0.46, -0.9), (0.62, 0.72, 0.62), bark_d, parent=piv)

        # Campfire seating logs, wooden barrel & glowing wall torches
        self._box((-1.6, 0.32, -3.2), (0.55, 0.45, 1.8), bark_d, parent=piv)
        self._box((1.6, 0.32, -3.2), (0.55, 0.45, 1.8), bark_d, parent=piv)
        self._box((-2.2, 0.45, 0.0), (0.62, 0.82, 0.62), timber, parent=piv)
        for tx_l in (-2.3, 2.7):
            self._box((tx_l, 2.6, 0.05), (0.14, 0.52, 0.14), bark_d, parent=piv)
            self._box((tx_l, 2.96, 0.05), (0.24, 0.28, 0.24), torch_glow, parent=piv_u, emissive=True)

        # Dusk/Night Forestmen Signal Lantern brackets (animated lantern glow cubes spawned in _build_dynamic_overworld_fx)
        for lx_n, ly_n, lz_n in ((-1.15, 2.35, -0.05), (1.35, 2.35, -0.05), (0.10, 4.18, 0.72)):
            self._box((lx_n, ly_n + 0.22, lz_n), (0.08, 0.34, 0.08), black_iron, parent=piv)

        # --- Landmark 2: Forestman's Hideout (West side, North of Lantern Fen) ---
        dh_x, dh_z = df_x - 46.0, df_z + 2.0
        dhy = float(sample_terrain_height(dh_x, dh_z))
        hpiv = Entity(parent=self._static_parent(dh_x, dh_z), position=(dh_x, dhy, dh_z))
        hpiv_u = Entity(parent=self._static_parent(dh_x, dh_z, emissive=True), position=(dh_x, dhy, dh_z))
        # Furrowed ancient hollow tree trunk (recessed dark bark core + vertical staggered bark ridges & roots)
        self._box((-0.35, 2.47, 1.35), (2.26, 4.86, 2.26), (48, 26, 14), parent=hpiv)
        self._box((-0.35, 0.35, 1.35), (2.86, 0.74, 2.86), bark_d, parent=hpiv)
        self._box((-0.35, 0.30, 1.35), (3.02, 0.54, 1.65), (58, 34, 18), rot_y=45.0, parent=hpiv)
        for bk_s in (-1.0, 1.0):
            self._add_staggered_wall_panel(
                hpiv, axis="z", wall_plane=1.35 + bk_s * 1.13, out_s=bk_s,
                u0=-1.42, u1=0.72, y0=0.76, y1=4.76,
                n_rows=6, n_cols=4, base_rgb=bark, seed_tag=120 + (0 if bk_s < 0 else 1),
                gap_u=0.028, gap_y=0.024, d_out_std=0.024, d_out_boss=0.040, tone_spread=13,
            )
            self._add_staggered_wall_panel(
                hpiv, axis="x", wall_plane=-0.35 + bk_s * 1.13, out_s=bk_s,
                u0=0.28, u1=2.42, y0=0.76, y1=4.76,
                n_rows=6, n_cols=4, base_rgb=bark, seed_tag=122 + (0 if bk_s < 0 else 1),
                gap_u=0.028, gap_y=0.024, d_out_std=0.024, d_out_boss=0.040, tone_spread=13,
            )
        # Attached mossy-stone & timber Forestman's shack wing (x in [-0.25, 2.35], z in [-0.70, 1.40])
        self._box((1.05, 1.43, 0.35), (2.60, 2.82, 2.10), (58, 62, 68), parent=hpiv)
        hq_long, hq_short, hq_gap = 0.26, 0.16, 0.026
        for q_i, (sx_h, sz_h) in enumerate(((1.0, -1.0), (1.0, 1.0), (-1.0, -1.0))):
            self._add_interlocking_quoins(
                hpiv, cx_q=1.05 + sx_h * 1.30, cz_q=0.35 + sz_h * 1.05, sx_s=sx_h, sz_s=sz_h,
                y0=0.06, y1=2.76, n_rows=6, shades=(stone, stone_d), seed_tag=125 + q_i,
                arm_long=hq_long, arm_short=hq_short, proud=0.042, gap_y=hq_gap,
            )
        # Front (-Z) stone shack wall split around planked hideout door (x in [0.24, 1.16], top y = 2.04)
        self._add_staggered_wall_panel(
            hpiv, axis="z", wall_plane=-0.70, out_s=-1.0, u0=1.20, u1=2.35, y0=0.06, y1=2.76,
            n_rows=6, n_cols=2, base_rgb=stone_d, seed_tag=128,
            gap_u=hq_gap, gap_y=hq_gap, d_out_std=0.020, d_out_boss=0.032,
            inset_r_even=hq_long + hq_gap, inset_r_odd=hq_short + hq_gap, tone_spread=12,
        )
        self._add_staggered_wall_panel(
            hpiv, axis="z", wall_plane=-0.70, out_s=-1.0, u0=0.22, u1=1.18, y0=2.14, y1=2.76,
            n_rows=2, n_cols=2, base_rgb=stone_d, seed_tag=129,
            gap_u=hq_gap, gap_y=hq_gap, d_out_std=0.020, d_out_boss=0.032, tone_spread=12,
        )
        self._add_staggered_wall_panel(
            hpiv, axis="x", wall_plane=2.35, out_s=1.0, u0=-0.70, u1=1.40, y0=0.06, y1=2.76,
            n_rows=6, n_cols=4, base_rgb=stone_d, seed_tag=130,
            gap_u=hq_gap, gap_y=hq_gap, d_out_std=0.020, d_out_boss=0.032,
            inset_l_even=hq_short + hq_gap, inset_l_odd=hq_long + hq_gap,
            inset_r_even=hq_short + hq_gap, inset_r_odd=hq_long + hq_gap, tone_spread=12,
        )
        self._add_staggered_wall_panel(
            hpiv, axis="z", wall_plane=1.40, out_s=1.0, u0=0.85, u1=2.35, y0=0.06, y1=2.76,
            n_rows=6, n_cols=3, base_rgb=stone_d, seed_tag=131,
            gap_u=hq_gap, gap_y=hq_gap, d_out_std=0.020, d_out_boss=0.032,
            inset_r_even=hq_long + hq_gap, inset_r_odd=hq_short + hq_gap, tone_spread=12,
        )
        # Framed planked hideout door & shuttered window
        self._box((0.70, 1.04, -0.78), (1.04, 2.02, 0.08), bark_d, parent=hpiv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=hpiv),
            axis="z", u_c=0.70, y_c=1.01, n_ref=-0.82, out_s=-1.0,
            door_w=0.84, door_h=1.88, wood_rgb=(82, 50, 28), batten_rgb=(54, 32, 18),
            iron_rgb=black_iron, hardware_rgb=(218, 178, 68), seed_tag=31,
        )
        self._add_leaded_window(
            hpiv, hpiv_u, axis="x", u_pos=0.35, wy_pos=1.62,
            wall_plane=2.392, dir_n=1.0, w_w=0.68, w_h=0.64, shutters=True,
            casing_rgb=bark_d, trim_rgb=timber, shutter_rgb=(44, 84, 52),
        )
        # Pitched staggered royal-blue shingle lean-to roof over the stone hideout wing
        self._box((1.05, 2.98, 0.35), (2.86, 0.14, 2.44), bark_d, rot_x=-14.0, parent=hpiv)
        blue_shades = (roof_blue, (48, 112, 214), (26, 78, 172), (40, 104, 204))
        for r_c in range(4):
            tier_b = 3 - r_c
            zc_r = 1.18 - r_c * 0.56
            yc_r = 3.04 + (zc_r - 0.35) * math.sin(math.radians(14.0)) + tier_b * 0.024
            is_odd_r = (r_c % 2 == 1)
            wts_r = ([0.5, 1.0, 1.0, 1.0, 0.5] if is_odd_r else [1.0, 1.0, 1.0, 1.0])
            r_span = 2.96 - (0.032 if is_odd_r else 0.0)
            x_cur_r = 1.05 - 0.5 * r_span
            p_r = r_span / 4.0
            for c_i, wt_r in enumerate(wts_r):
                sw_r = wt_r * p_r
                xc_r = x_cur_r + 0.5 * sw_r
                x_cur_r += sw_r
                self._box(
                    (xc_r, yc_r, zc_r),
                    (max(0.10, sw_r - 0.024), 0.10 + tier_b * 0.014, 0.62),
                    blue_shades[(r_c * 3 + c_i * 5) % 4],
                    rot_x=-14.0,
                    parent=hpiv,
                )
        # Layered woodland canopy boughs crowning the hollow hideout trunk (stepped in Y so top/bottom planes never co-plane)
        self._box((-1.2, 4.86, 1.35), (2.86, 0.64, 2.66), leaf_g, parent=hpiv)
        self._box((-1.2, 4.94, 1.35), (2.60, 0.54, 2.42), (28, 118, 44), rot_y=36.0, parent=hpiv)
        self._box((0.25, 5.56, 1.35), (2.42, 0.62, 2.42), leaf_b, parent=hpiv)
        # Runged wooden ladder + red pennant + archery target + dusk signal lanterns
        for lx_r in (1.42, 1.94):
            self._box((lx_r, 1.45, -1.04), (0.09, 2.82, 0.11), timber, rot_x=-16.0, parent=hpiv)
        for rg_i in range(6):
            ry_l = 0.36 + rg_i * 0.44
            rz_l = -1.35 + rg_i * 0.126
            self._box((1.68, ry_l, rz_l), (0.44, 0.065, 0.075), bark, rot_x=-16.0, parent=hpiv)
        self._box((-2.2, 0.92, -0.5), (0.96, 0.96, 0.24), (212, 182, 108), parent=hpiv)
        self._box((-2.2, 0.92, -0.64), (0.64, 0.64, 0.05), (238, 234, 224), parent=hpiv)
        self._box((-2.2, 0.92, -0.68), (0.38, 0.38, 0.05), flag_red, parent=hpiv)
        self._box((-2.2, 0.92, -0.72), (0.16, 0.16, 0.05), (242, 196, 54), parent=hpiv)
        self._box((-0.6, 6.25, 1.35), (0.10, 1.35, 0.10), bark_d, parent=hpiv)
        self._box((-0.12, 6.72, 1.35), (0.95, 0.32, 0.08), flag_red, parent=hpiv)
        self._box((2.1, 2.3, -0.82), (0.24, 0.28, 0.24), torch_glow, parent=hpiv_u, emissive=True)

        # --- Landmark 3: Royal Forest Road Camp & Hooded Wagon (East side, North of Emerald Valley) ---
        dw_x, dw_z = df_x + 42.0, df_z - 4.0
        dwy = float(sample_terrain_height(dw_x, dw_z))
        wpiv = Entity(parent=self._static_parent(dw_x, dw_z), position=(dw_x, dwy, dw_z), rotation_y=-24.0)
        wpiv_u = Entity(parent=self._static_parent(dw_x, dw_z, emissive=True), position=(dw_x, dwy, dw_z), rotation_y=-24.0)
        # Royal-blue planked lower chassis + crimson & black medieval treasury wagon cabin + 4 spoked wheels + gilded tax strongbox
        for wz_ax in (-1.05, 1.05):
            self._box((0.0, 0.56, wz_ax), (2.22, 0.14, 0.16), bark_d, parent=wpiv)
        self._box((0.0, 0.58, 0.0), (0.16, 0.12, 2.50), black_iron, parent=wpiv)
        for wx_w in (-1.14, 1.14):
            out_mw = -1.0 if wx_w < 0 else 1.0
            for wz_w, wh_r in ((-1.05, 0.56), (1.05, 0.50)):
                d_mw = wh_r * 2.0
                for ang_m in (0.0, 45.0):
                    self._box((wx_w, wh_r, wz_w), (0.13, d_mw, d_mw * 0.42), black_iron, rot_x=ang_m, parent=wpiv)
                    self._box((wx_w, wh_r, wz_w), (0.13, d_mw * 0.42, d_mw), black_iron, rot_x=ang_m, parent=wpiv)
                    self._box((wx_w, wh_r, wz_w), (0.096, d_mw * 0.86, d_mw * 0.36), bark_d, rot_x=ang_m, parent=wpiv)
                    self._box((wx_w, wh_r, wz_w), (0.096, d_mw * 0.36, d_mw * 0.86), bark_d, rot_x=ang_m, parent=wpiv)
                self._box((wx_w, wh_r, wz_w), (0.062, d_mw * 0.80, 0.07), timber, parent=wpiv)
                self._box((wx_w + out_mw * 0.008, wh_r, wz_w), (0.044, 0.07, d_mw * 0.80), timber, parent=wpiv)
                self._box((wx_w, wh_r, wz_w), (0.062, d_mw * 0.78, 0.06), timber, rot_x=45.0, parent=wpiv)
                self._box((wx_w + out_mw * 0.008, wh_r, wz_w), (0.044, 0.06, d_mw * 0.78), timber, rot_x=45.0, parent=wpiv)
                self._box((wx_w + out_mw * 0.020, wh_r, wz_w), (0.20, 0.26, 0.26), bark_d, parent=wpiv)
                self._box((wx_w + out_mw * 0.110, wh_r, wz_w), (0.06, 0.14, 0.14), (232, 192, 68), parent=wpiv)
        # Staggered royal-blue planked lower chassis box + black-iron corner & side ribs
        self._box((0.0, 0.94, 0.0), (2.02, 0.62, 3.36), (18, 48, 108), parent=wpiv)
        for s_idx, sx_c in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                wpiv, axis="x", wall_plane=sx_c * 1.01, out_s=sx_c,
                u0=-1.62, u1=1.62, y0=0.66, y1=1.22,
                n_rows=3, n_cols=3, base_rgb=roof_blue, seed_tag=132 + s_idx,
                gap_u=0.020, gap_y=0.018, d_out_std=0.018, d_out_boss=0.028, tone_spread=14,
            )
            for rz_st in (-1.54, -0.52, 0.52, 1.54):
                self._box((sx_c * 1.06, 0.94, rz_st), (0.046, 0.64, 0.09), black_iron, parent=wpiv)
        for z_idx, sz_c in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                wpiv, axis="z", wall_plane=sz_c * 1.68, out_s=sz_c,
                u0=-0.95, u1=0.95, y0=0.66, y1=1.22,
                n_rows=3, n_cols=2, base_rgb=roof_blue, seed_tag=134 + z_idx,
                gap_u=0.020, gap_y=0.018, d_out_std=0.018, d_out_boss=0.028, tone_spread=14,
            )
        self._box((0.0, 1.26, 0.0), (2.16, 0.07, 3.48), black_iron, parent=wpiv)
        # Staggered crimson planked treasury cabin (z in [-1.52, 0.82], y in [1.30, 2.54]) + barred side windows & rear door
        self._box((0.0, 1.92, -0.35), (1.88, 1.24, 2.34), (96, 18, 22), parent=wpiv)
        for sx_k in (-1.0, 1.0):
            for sz_k in (-1.0, 1.0):
                self._box((sx_k * 0.92, 1.92, -0.35 + sz_k * 1.15), (0.14, 1.21, 0.14), black_iron, parent=wpiv)
            self._add_staggered_wall_panel(
                wpiv, axis="x", wall_plane=sx_k * 0.94, out_s=sx_k,
                u0=-1.38, u1=0.68, y0=1.33, y1=2.50,
                n_rows=4, n_cols=3, base_rgb=flag_red, seed_tag=136 + (0 if sx_k < 0 else 1),
                gap_u=0.020, gap_y=0.018, d_out_std=0.018, d_out_boss=0.028, tone_spread=14,
            )
            # Iron-barred treasury guard window on each cabin side
            self._box((sx_k * 1.01, 2.02, -0.35), (0.05, 0.44, 0.56), black_iron, parent=wpiv)
            self._box((sx_k * 1.042, 2.02, -0.35), (0.024, 0.32, 0.42), (18, 16, 22), parent=wpiv)
            for bz_g in (-0.48, -0.35, -0.22):
                self._box((sx_k * 1.064, 2.02, bz_g), (0.022, 0.34, 0.036), (118, 124, 136), parent=wpiv)
        self._add_staggered_wall_panel(
            wpiv, axis="z", wall_plane=0.82, out_s=1.0,
            u0=-0.82, u1=0.82, y0=1.33, y1=2.50,
            n_rows=4, n_cols=2, base_rgb=flag_red, seed_tag=138,
            gap_u=0.020, gap_y=0.018, d_out_std=0.018, d_out_boss=0.028, tone_spread=14,
        )
        # Rear (-Z) iron-bound oak treasury cabin door
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=wpiv),
            axis="z", u_c=0.0, y_c=1.90, n_ref=-1.52, out_s=-1.0,
            door_w=0.92, door_h=1.12, wood_rgb=(76, 46, 26), batten_rgb=black_iron,
            iron_rgb=black_iron, hardware_rgb=(232, 192, 68), seed_tag=33,
        )
        # Pitched staggered black-slate wagon roof hood + gold ridge crest
        self._add_staggered_gable_roof(
            wpiv,
            cx=0.0, cz=-0.35, y_plate=2.54, ridge_axis="z",
            span=2.58, wall_perp=1.98, pitch_deg=22.0,
            roof_rgb=(44, 48, 58), timber_rgb=black_iron,
            stone_base_rgb=black_iron, stone_cap_rgb=(232, 192, 68),
            num_courses=3, num_cols=4, seed_tag=139,
        )
        # Iron-strapped gilded royal tax strongbox on the front driver's deck + draft tongue + pennant
        self._box((0.0, 1.56, 1.24), (1.02, 0.56, 0.64), (82, 50, 28), parent=wpiv)
        for sx_sb in (-0.36, 0.36):
            self._box((sx_sb, 1.56, 1.24), (0.08, 0.58, 0.68), black_iron, parent=wpiv)
        self._box((0.0, 1.60, 1.575), (1.06, 0.10, 0.04), (232, 192, 68), parent=wpiv)
        self._box((0.0, 1.54, 1.605), (0.16, 0.18, 0.04), (248, 214, 92), parent=wpiv)
        self._box((0.0, 0.56, 2.42), (0.14, 0.14, 1.62), bark_d, parent=wpiv)
        self._box((0.0, 3.42, -1.48), (0.10, 1.25, 0.10), bark_d, parent=wpiv)
        self._box((0.46, 3.85, -1.48), (0.92, 0.30, 0.08), flag_red, parent=wpiv)
        self._box((0.0, 1.98, 1.75), (0.26, 0.30, 0.26), torch_glow, parent=wpiv_u, emissive=True)

        # --- Landmark 4: Forsaken Chapel (far West Dark Forest — desecrated Crownwatch-style church-tomb) ---
        ch_x, ch_z = CHAPEL_EXTERIOR_CENTER
        self._add_forsaken_chapel_exterior(ch_x, ch_z)
        # --- Alpine High-Ridge Landmark: Valor (lone sun-gilded Gothic spire at 204.5, 20, 116.0) ---
        vx, vz = VALOR_EXTERIOR_CENTER
        self._add_valor_exterior(vx, vz)

        # --- Thick Chocolate-Brown Medieval Trees across the rectangular Dark Forest ---
        clear_zones = (
            (df_x, df_z, 10.5),
            (df_x, df_z - 11.5, 5.5),
            (dh_x, dh_z, 8.0),
            (dw_x, dw_z, 8.0),
            (ch_x, ch_z, 10.0),
        )
        for _ in range(58):
            tx_f = df_x + float(rng.uniform(-92.0, 92.0))
            tz_f = df_z + float(rng.uniform(-28.0, 28.0))
            if any(math.hypot(tx_f - cx, tz_f - cz) < rad for cx, cz, rad in clear_zones):
                continue
            self._add_dark_forest_tree(
                tx_f,
                tz_f,
                sc=float(rng.uniform(0.95, 1.55)),
                rot_deg=float(rng.uniform(0.0, 360.0)),
            )
        self._thicken_dark_forest(clear_zones)

    def _thicken_dark_forest(self, clear_zones: tuple[tuple[float, float, float], ...]) -> None:
        """A few more old trees, two in three along the north and south edges, so the woodland closes in.

        Uses its own generator so everything placed before and after stays where it was.
        """
        rng = np.random.default_rng(4417)
        df_x, df_z = DARK_FOREST_CENTER
        keep_open = [
            *clear_zones, (df_x, df_z - 16.5, 6.0),
            *((h.x, h.z, 2.5) for h in self.data.herb_nodes),
            *((m.x, m.z, 2.5) for m in self.data.monsters),
        ]
        planted = 0
        for _ in range(600):
            if planted >= 20:
                break
            x = df_x + float(rng.uniform(-90.0, 90.0))
            if planted % 3:
                z = df_z + float(rng.choice((-1.0, 1.0))) * float(rng.uniform(17.0, 28.0))
            else:
                z = df_z + float(rng.uniform(-17.0, 17.0))
            if dominant_biome(x, z) != "dark_forest" or in_outpost_clearing(x, z):
                continue
            if any(math.hypot(x - cx, z - cz) < rad for cx, cz, rad in keep_open):
                continue
            # Trunks stay far enough apart to walk between
            if any(math.hypot(x - c.x, z - c.z) < c.radius + 3.0 for c in self.data.colliders):
                continue
            self._add_dark_forest_tree(
                x, z, sc=float(rng.uniform(1.0, 1.6)), rot_deg=float(rng.uniform(0.0, 360.0))
            )
            planted += 1

    def _add_crownwatch_temple_exterior(self, cx: float, cz: float) -> None:
        """Build a dressed pale-limestone sanctuary Temple facing East (+X) with staggered ashlar masonry, quoins, portico, blue slate tile roof & spire."""
        cy = float(sample_terrain_height(cx, cz))
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, cy, cz))
        piv_u = Entity(parent=self._static_parent(cx, cz, emissive=True), position=(cx, cy, cz))

        limestone = (212, 214, 220)
        limestone_light = (234, 236, 242)
        limestone_mortar = (144, 150, 162)
        limestone_shades = (
            limestone,
            (224, 226, 232),
            (198, 200, 208),
            (188, 192, 200),
        )
        quoin_shades = (
            (240, 242, 248),
            (228, 230, 238),
        )
        stone_trim = (158, 164, 176)
        stone_base = (122, 128, 140)
        roof_blue = (44, 78, 142)
        roof_blue_dark = (34, 60, 114)
        gold = (224, 186, 78)
        cross_blue = (42, 108, 224)
        oak_door = (86, 54, 34)
        lantern_glow = (206, 234, 255)
        lead = (30, 34, 44)
        sg_sapphire = (48, 124, 240)
        sg_gold = (248, 198, 66)
        sg_ruby = (224, 56, 78)
        sg_emerald = (58, 196, 102)
        sg_amber = (244, 146, 52)
        sg_amethyst = (164, 78, 224)

        def _add_temple_ashlar(
            axis: str,
            wall_plane: float,
            out_s: float,
            u0: float,
            u1: float,
            y0: float,
            y1: float,
            n_rows: int,
            n_cols: int,
            seed_tag: int,
            inset_even: float = 0.0,
            inset_odd: float = 0.0,
        ) -> None:
            gap_y = 0.030
            gap_u = 0.030
            row_pitch = (y1 - y0) / float(n_rows)
            blk_h = max(0.08, row_pitch - gap_y)
            for r in range(n_rows):
                yc = y0 + (r + 0.5) * row_pitch
                is_odd = (r % 2 == 1)
                ins = inset_odd if is_odd else inset_even
                ra0, ra1 = u0 + ins, u1 - ins
                span_u = ra1 - ra0
                if span_u <= 0.14:
                    continue
                weights = ([0.5] + [1.0] * (n_cols - 1) + [0.5]) if (is_odd and n_cols > 1) else ([1.0] * max(1, n_cols))
                pitch_u = span_u / float(max(1, n_cols))
                u_cur = ra0
                prev_sh = -1
                for c_idx, w_col in enumerate(weights):
                    seg_w = w_col * pitch_u
                    blk_u = max(0.08, seg_w - gap_u)
                    uc = u_cur + 0.5 * seg_w
                    u_cur += seg_w
                    sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
                    if c_idx > 0 and sh_idx == prev_sh:
                        sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                    prev_sh = sh_idx
                    bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 2)
                    d_in = 0.020 if bossed else 0.012
                    d_out = 0.036 if bossed else 0.024
                    thick = d_in + d_out
                    nc = wall_plane + out_s * (0.5 * (d_out - d_in))
                    if axis == "z":
                        self._box((uc, yc, nc), (blk_u, blk_h, thick), limestone_shades[sh_idx], parent=piv)
                    else:
                        self._box((nc, yc, uc), (thick, blk_h, blk_u), limestone_shades[sh_idx], parent=piv)

        def _add_temple_quoins(
            cx_q: float,
            cz_q: float,
            sx_s: float,
            sz_s: float,
            y0: float,
            y1: float,
            n_rows: int,
            seed_tag: int = 0,
            arm_long: float = 0.34,
            arm_short: float = 0.20,
            proud: float = 0.048,
        ) -> None:
            gap_y = 0.030
            row_pitch = (y1 - y0) / float(n_rows)
            qh = max(0.08, row_pitch - gap_y)
            for r in range(n_rows):
                yc = y0 + (r + 0.5) * row_pitch
                even = (r % 2 == 0)
                reach_x = arm_long if even else arm_short
                reach_z = arm_short if even else arm_long
                qx_len = reach_x + proud
                qz_len = reach_z + proud
                px = cx_q + sx_s * (proud - 0.5 * qx_len)
                pz = cz_q + sz_s * (proud - 0.5 * qz_len)
                self._box((px, yc, pz), (qx_len, qh, qz_len), quoin_shades[(r + seed_tag) % 2], parent=piv)

        def _add_exterior_stained_window(
            wx: float,
            wy: float,
            wz: float,
            axis: str,
            out_sign: float,
            win_w: float,
            win_h: float,
            grid: list[list[tuple[int, int, int] | None]],
        ) -> None:
            """Exterior stained-glass lancet/arch stepped cleanly proud (+0.040..+0.153u) of the staggered limestone courses."""
            rows = len(grid)
            cols = len(grid[0])
            frame_w = win_w + 0.20
            frame_h = win_h + 0.20
            step_w = win_w * 0.68
            if axis == "z":
                zf = wz + out_sign * 0.080
                self._box((wx, wy, zf), (frame_w, frame_h, 0.08), stone_trim, parent=piv)
                self._box((wx, wy + frame_h * 0.5 + 0.08, zf), (step_w, 0.16, 0.08), stone_trim, parent=piv)
                self._box((wx, wy, wz + out_sign * 0.115), (win_w, win_h, 0.05), lead, parent=piv)
            else:
                xf = wx + out_sign * 0.080
                self._box((xf, wy, wz), (0.08, frame_h, frame_w), stone_trim, parent=piv)
                self._box((xf, wy + frame_h * 0.5 + 0.08, wz), (0.08, 0.16, step_w), stone_trim, parent=piv)
                self._box((wx + out_sign * 0.115, wy, wz), (0.05, win_h, win_w), lead, parent=piv)

            pad = 0.04
            inner_w = win_w - pad * 2.0
            inner_h = win_h - pad * 2.0
            cell_w = inner_w / cols
            cell_h = inner_h / rows
            gap = 0.032
            pane_w = max(0.04, cell_w - gap)
            pane_h = max(0.04, cell_h - gap)
            for r_idx, row in enumerate(grid):
                py = wy + inner_h * 0.5 - (r_idx + 0.5) * cell_h
                for c_idx, col_rgb in enumerate(row):
                    if col_rgb is None:
                        continue
                    pu = -inner_w * 0.5 + (c_idx + 0.5) * cell_w
                    if axis == "z":
                        self._box(
                            (wx + pu, py, wz + out_sign * 0.138),
                            (pane_w, pane_h, 0.03),
                            col_rgb,
                            parent=piv_u,
                            emissive=True,
                        )
                    else:
                        self._box(
                            (wx + out_sign * 0.138, py, wz + pu),
                            (0.03, pane_h, pane_w),
                            col_rgb,
                            parent=piv_u,
                            emissive=True,
                        )

        # 1. Stepped limestone foundation plinth & broad East-facing sanctuary steps
        self._box((0.0, 0.12, 0.0), (5.8, 0.56, 5.4), stone_base, parent=piv)
        self._box((0.0, 0.44, 0.0), (5.4, 0.14, 5.0), stone_trim, parent=piv)
        self._box((3.05, 0.22, 0.0), (0.72, 0.32, 3.0), stone_trim, parent=piv)
        self._box((3.52, 0.08, 0.0), (0.48, 0.18, 3.2), limestone, parent=piv)

        # 2. Main limestone sanctuary nave (x in [-2.40, +1.80], z in [-2.25, +2.25]) with staggered ashlar & corner quoins
        self._box((-0.30, 1.925, 0.0), (4.20, 2.83, 4.50), limestone_mortar, parent=piv)
        for q_idx, (px_q, sx_s) in enumerate(((-2.40, -1.0), (1.80, 1.0))):
            for z_idx, (pz_q, sz_s) in enumerate(((-2.25, -1.0), (2.25, 1.0))):
                _add_temple_quoins(px_q, pz_q, sx_s, sz_s, 0.56, 3.29, n_rows=6, seed_tag=q_idx * 2 + z_idx)
        _add_temple_ashlar(
            "z", 2.25, 1.0, -2.40, 1.80, 0.56, 3.29, n_rows=6, n_cols=5, seed_tag=1, inset_even=0.370, inset_odd=0.230
        )
        _add_temple_ashlar(
            "z", -2.25, -1.0, -2.40, 1.80, 0.56, 3.29, n_rows=6, n_cols=5, seed_tag=2, inset_even=0.370, inset_odd=0.230
        )
        _add_temple_ashlar(
            "x", -2.40, -1.0, -2.25, 2.25, 0.56, 3.29, n_rows=6, n_cols=5, seed_tag=3, inset_even=0.230, inset_odd=0.370
        )
        _add_temple_ashlar(
            "x", 1.80, 1.0, -2.25, 2.25, 0.56, 3.29, n_rows=6, n_cols=5, seed_tag=4, inset_even=0.230, inset_odd=0.370
        )
        self._box((0.25, 3.46, 0.0), (5.55, 0.24, 4.95), stone_trim, parent=piv)

        # 3. East Colonnade Portico (4 white limestone columns supporting the front gable)
        for pz in (-1.95, -0.78, 0.78, 1.95):
            self._box((2.58, 0.60, pz), (0.44, 0.20, 0.44), stone_trim, parent=piv)
            self._box((2.58, 1.95, pz), (0.28, 2.50, 0.28), limestone_light, parent=piv)
            self._box((2.58, 3.26, pz), (0.46, 0.16, 0.46), stone_trim, parent=piv)

        # Arched Oak Sanctuary Double Doors on East face (x = 1.80) stepped cleanly proud of ashlar blocks
        self._box((1.885, 1.56, 0.0), (0.09, 2.04, 1.56), stone_trim, parent=piv)
        self._box((1.885, 2.67, 0.0), (0.09, 0.18, 1.12), stone_trim, parent=piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=piv),
            axis="x", u_c=0.0, y_c=1.52, n_ref=1.930, out_s=1.0,
            door_w=1.32, door_h=1.92, wood_rgb=oak_door, batten_rgb=(60, 38, 22),
            iron_rgb=(44, 46, 54), hardware_rgb=gold, double_door=True,
            center_astragal_rgb=gold, seed_tag=41,
        )
        for lz in (-1.18, 1.18):
            self._box((2.06, 2.18, lz), (0.20, 0.30, 0.20), lantern_glow, parent=piv_u, emissive=True)

        # Tall arched stained-glass windows along North & South nave walls
        lancet_emerald = [
            [sg_gold, sg_amber, sg_gold],
            [sg_gold, sg_emerald, sg_gold],
            [sg_amber, sg_emerald, sg_amber],
            [sg_gold, sg_ruby, sg_gold],
        ]
        lancet_rose = [
            [sg_sapphire, sg_gold, sg_sapphire],
            [sg_ruby, sg_amber, sg_ruby],
            [sg_amethyst, sg_emerald, sg_amethyst],
            [sg_sapphire, sg_ruby, sg_sapphire],
        ]
        for side_z in (-2.25, 2.25):
            out_sign = -1.0 if side_z < 0 else 1.0
            _add_exterior_stained_window(-1.35, 2.02, side_z, "z", out_sign, 0.72, 1.32, lancet_emerald)
            _add_exterior_stained_window(0.45, 2.02, side_z, "z", out_sign, 0.72, 1.32, lancet_rose)

        # Grand stained-glass sanctuary window on West back wall (mirrors interior altar mosaic)
        grand_west_grid = [
            [sg_sapphire, sg_sapphire, sg_gold, sg_sapphire, sg_sapphire],
            [sg_sapphire, sg_ruby, sg_amber, sg_ruby, sg_sapphire],
            [sg_sapphire, sg_amber, sg_gold, sg_amber, sg_sapphire],
            [sg_sapphire, sg_amethyst, sg_ruby, sg_emerald, sg_sapphire],
            [sg_sapphire, sg_emerald, sg_sapphire, sg_amethyst, sg_sapphire],
        ]
        _add_exterior_stained_window(-2.40, 2.04, 0.0, "x", -1.0, 1.48, 1.56, grand_west_grid)

        # 4. Pitched Running-Bond Staggered Royal-Blue Slate Roof + East Pediment with Blue-Cross-on-White Crest
        self._add_staggered_gable_roof(
            piv,
            cx=0.20,
            cz=0.0,
            y_plate=3.54,
            ridge_axis="x",
            span=5.64,
            wall_perp=4.80,
            pitch_deg=34.0,
            roof_rgb=roof_blue,
            timber_rgb=stone_base,
            stone_base_rgb=stone_trim,
            stone_cap_rgb=limestone_light,
            num_courses=5,
            num_cols=8,
            seed_tag=17,
        )
        # Stepped limestone gable infills on East portico pediment & West sanctuary rear gable (tucked under 34° slate slopes)
        for gx_ped in (-2.31, 2.74):
            self._box((gx_ped, 3.75, 0.0), (0.18, 0.34, 3.44), limestone_light, parent=piv)
            self._box((gx_ped, 4.13, 0.0), (0.18, 0.42, 2.20), limestone_light, parent=piv)
            self._box((gx_ped, 4.54, 0.0), (0.18, 0.40, 1.00), limestone_light, parent=piv)
        # Crisp Blue-Cross-on-White Sanctuary Crest proud on the East front pediment
        self._box((2.86, 4.14, 0.0), (0.06, 0.72, 0.72), (248, 250, 255), parent=piv)
        self._box((2.905, 4.14, 0.0), (0.04, 0.52, 0.15), cross_blue, parent=piv)
        self._box((2.905, 4.14, 0.0), (0.04, 0.15, 0.52), cross_blue, parent=piv)

        # 5. Stepped Limestone Belfry Roof-Saddle Base, Quoined Stone Bell-Spire & Gilded Finial Cross
        self._box((0.20, 4.98, 0.0), (1.38, 0.64, 1.38), stone_trim, parent=piv)
        self._box((0.20, 5.37, 0.0), (1.26, 0.14, 1.26), stone_base, parent=piv)
        self._box((0.20, 6.02, 0.0), (1.12, 1.16, 1.12), limestone_mortar, parent=piv)
        for sx_b, b_tag in ((-1.0, 8), (1.0, 10)):
            for sz_b, bz_off in ((-1.0, 0), (1.0, 1)):
                _add_temple_quoins(
                    0.20 + sx_b * 0.56,
                    sz_b * 0.56,
                    sx_b,
                    sz_b,
                    5.48,
                    6.56,
                    n_rows=3,
                    seed_tag=b_tag + bz_off,
                    arm_long=0.22,
                    arm_short=0.15,
                    proud=0.036,
                )
        # Compact 2x2 stained-glass belfry windows on all four spire faces
        self._box((0.20, 6.02, 0.0), (1.22, 0.54, 0.54), lead, parent=piv)
        self._box((0.20, 6.02, 0.0), (0.54, 0.54, 1.22), lead, parent=piv)
        spire_quads = (
            (-0.13, 0.13, sg_sapphire),
            (0.13, 0.13, sg_gold),
            (-0.13, -0.13, sg_ruby),
            (0.13, -0.13, sg_emerald),
        )
        for u_off, v_off, q_rgb in spire_quads:
            for face_x in (0.20 - 0.625, 0.20 + 0.625):
                self._box((face_x, 6.02 + v_off, u_off), (0.03, 0.21, 0.21), q_rgb, parent=piv_u, emissive=True)
            for face_z in (-0.625, 0.625):
                self._box((0.20 + u_off, 6.02 + v_off, face_z), (0.21, 0.21, 0.03), q_rgb, parent=piv_u, emissive=True)
        self._box((0.20, 6.66, 0.0), (1.24, 0.12, 1.24), stone_trim, parent=piv)
        self._box((0.20, 7.00, 0.0), (0.92, 0.56, 0.92), roof_blue, parent=piv)
        self._box((0.20, 7.54, 0.0), (0.52, 0.52, 0.52), roof_blue_dark, parent=piv)
        self._box((0.20, 8.12, 0.0), (0.12, 0.76, 0.12), gold, parent=piv)
        self._box((0.20, 8.22, 0.0), (0.12, 0.12, 0.52), gold, parent=piv)

    def _add_crownwatch_castle_exterior(self, cx: float, cz: float) -> None:
        """Build Crownwatch Castle in the eastern wooded clearing (~2x townhouse footprint, facing West -X).

        Combines dressed grey ashlar curtain walls, a twin-towered portcullis gatehouse behind a 2-arch
        stone causeway, a half-timbered Tudor rampart hall, three pointed royal spires, and
        Crownwatch royal-blue & crimson-red hanging banners, heraldic shields, and swallowtail pennants.
        """
        cy = float(sample_terrain_height(cx, cz))
        # rotation_y = -90.0 orients local +Z due West (-X) toward Crownwatch Village
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, cy, cz), rotation_y=-90.0)
        piv_u = Entity(parent=self._static_parent(cx, cz, emissive=True), position=(cx, cy, cz), rotation_y=-90.0)

        stone_main = (166, 172, 180)
        stone_light = (194, 200, 208)
        stone_mid = (134, 140, 150)
        stone_mortar = (98, 104, 114)
        stone_rock = (86, 92, 100)
        stone_dark = (58, 62, 70)
        ashlar_shades = (
            stone_main,
            (176, 182, 190),
            (152, 158, 168),
            (142, 148, 158),
        )
        quoin_shades = (
            (198, 204, 212),
            (184, 190, 200),
        )
        flag_blue = (34, 96, 198)
        flag_red = (206, 44, 44)
        crimson_deep = (172, 34, 44)
        spire_blue = (44, 78, 142)
        spire_blue_dark = (34, 60, 114)
        gold = (228, 188, 72)
        plaster = (224, 210, 182)
        timber = (66, 46, 30)
        roof_shingle = (138, 96, 68)
        oak_door = (88, 54, 32)
        iron = (38, 42, 48)
        torch_glow = (255, 212, 98)

        def _add_ashlar_panel(
            axis: str,
            wall_plane: float,
            out_s: float,
            u0: float,
            u1: float,
            y0: float,
            y1: float,
            n_rows: int,
            n_cols: int,
            seed_tag: int,
            inset_even: float = 0.0,
            inset_odd: float = 0.0,
        ) -> None:
            """Lay staggered running-bond ashlar stone courses proud of a recessed mortar-grey wall core."""
            gap_y = 0.032
            gap_u = 0.032
            row_pitch = (y1 - y0) / float(n_rows)
            blk_h = max(0.08, row_pitch - gap_y)
            for r in range(n_rows):
                yc = y0 + (r + 0.5) * row_pitch
                is_odd = (r % 2 == 1)
                ins = inset_odd if is_odd else inset_even
                ra0, ra1 = u0 + ins, u1 - ins
                span_u = ra1 - ra0
                if span_u <= 0.14:
                    continue
                if n_cols <= 1:
                    weights = [1.0]
                    denom = 1.0
                elif is_odd:
                    weights = [0.5] + [1.0] * (n_cols - 1) + [0.5]
                    denom = float(n_cols)
                else:
                    weights = [1.0] * n_cols
                    denom = float(n_cols)
                pitch_u = span_u / denom
                u_cur = ra0
                prev_sh = -1
                for c_idx, w_col in enumerate(weights):
                    seg_w = w_col * pitch_u
                    blk_u = max(0.08, seg_w - gap_u)
                    uc = u_cur + 0.5 * seg_w
                    u_cur += seg_w
                    sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
                    if c_idx > 0 and sh_idx == prev_sh:
                        sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                    prev_sh = sh_idx
                    # ~1 in 4 dressed castle blocks stands slightly prouder (+0.036u vs +0.024u) for tactile relief
                    bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 1)
                    d_in = 0.020 if bossed else 0.012
                    d_out = 0.036 if bossed else 0.024
                    thick = d_in + d_out
                    nc = wall_plane + out_s * (0.5 * (d_out - d_in))
                    if axis == "z":
                        self._box((uc, yc, nc), (blk_u, blk_h, thick), ashlar_shades[sh_idx], parent=piv)
                    else:
                        self._box((nc, yc, uc), (thick, blk_h, blk_u), ashlar_shades[sh_idx], parent=piv)

        def _add_corner_quoins(
            cx_q: float,
            cz_q: float,
            sx_s: float,
            sz_s: float,
            y0: float,
            y1: float,
            n_rows: int,
            seed_tag: int = 0,
            arm_long: float = 0.36,
            arm_short: float = 0.22,
        ) -> None:
            """Stack single-block alternating long/short cut-stone corner quoins wrapping a 90° tower corner."""
            gap_y = 0.032
            proud = 0.048
            row_pitch = (y1 - y0) / float(n_rows)
            qh = max(0.08, row_pitch - gap_y)
            for r in range(n_rows):
                yc = y0 + (r + 0.5) * row_pitch
                even = (r % 2 == 0)
                reach_x = arm_long if even else arm_short
                reach_z = arm_short if even else arm_long
                qx_len = reach_x + proud
                qz_len = reach_z + proud
                px = cx_q + sx_s * (proud - 0.5 * qx_len)
                pz = cz_q + sz_s * (proud - 0.5 * qz_len)
                q_col = quoin_shades[(r + seed_tag) % 2]
                self._box((px, yc, pz), (qx_len, qh, qz_len), q_col, parent=piv)

        def _add_arrow_slit(ax: float, ay: float, az: float, axis: str, out_s: float, h: float = 0.86) -> None:
            if axis == "z":
                self._box((ax, ay, az + out_s * 0.062), (0.38, h + 0.22, 0.06), stone_light, parent=piv)
                self._box((ax, ay, az + out_s * 0.088), (0.12, h, 0.05), stone_dark, parent=piv)
            else:
                self._box((ax + out_s * 0.062, ay, az), (0.06, h + 0.22, 0.38), stone_light, parent=piv)
                self._box((ax + out_s * 0.088, ay, az), (0.05, h, 0.12), stone_dark, parent=piv)

        def _add_hanging_banner(
            bx: float,
            by_top: float,
            bz: float,
            axis: str,
            out_s: float,
            cloth_rgb: tuple[int, int, int],
            emblem_rgb: tuple[int, int, int],
            bw: float = 0.72,
            bh: float = 1.68,
        ) -> None:
            """Vertical swallowtail heraldic wall banner suspended from an iron & gilded crossbar."""
            tail_h = 0.38
            tail_w = bw * 0.42
            tail_off = (bw - tail_w) * 0.5
            if axis == "z":
                zp_rod = bz + out_s * 0.09
                zp_cloth = bz + out_s * 0.09
                zp_trim = bz + out_s * 0.125
                zp_emb = bz + out_s * 0.152
                self._box((bx, by_top + 0.06, zp_rod), (bw + 0.24, 0.07, 0.07), iron, parent=piv)
                for s_end in (-1.0, 1.0):
                    self._box((bx + s_end * (bw * 0.5 + 0.15), by_top + 0.06, zp_rod), (0.11, 0.11, 0.11), gold, parent=piv)
                self._box((bx, by_top - bh * 0.5, zp_cloth), (bw, bh, 0.045), cloth_rgb, parent=piv)
                for s_end in (-1.0, 1.0):
                    self._box((bx + s_end * tail_off, by_top - bh - tail_h * 0.5, zp_cloth), (tail_w, tail_h, 0.045), cloth_rgb, parent=piv)
                self._box((bx, by_top - bh * 0.48, zp_trim), (0.14, bh * 0.64, 0.03), gold, parent=piv)
                self._box((bx, by_top - bh * 0.42, zp_emb), (0.30, 0.30, 0.03), emblem_rgb, parent=piv)
            else:
                xp_rod = bx + out_s * 0.09
                xp_cloth = bx + out_s * 0.09
                xp_trim = bx + out_s * 0.125
                xp_emb = bx + out_s * 0.152
                self._box((xp_rod, by_top + 0.06, bz), (0.07, 0.07, bw + 0.24), iron, parent=piv)
                for s_end in (-1.0, 1.0):
                    self._box((xp_rod, by_top + 0.06, bz + s_end * (bw * 0.5 + 0.15)), (0.11, 0.11, 0.11), gold, parent=piv)
                self._box((xp_cloth, by_top - bh * 0.5, bz), (0.045, bh, bw), cloth_rgb, parent=piv)
                for s_end in (-1.0, 1.0):
                    self._box((xp_cloth, by_top - bh - tail_h * 0.5, bz + s_end * tail_off), (0.045, tail_h, tail_w), cloth_rgb, parent=piv)
                self._box((xp_trim, by_top - bh * 0.48, bz), (0.03, bh * 0.64, 0.14), gold, parent=piv)
                self._box((xp_emb, by_top - bh * 0.42, bz), (0.03, 0.30, 0.30), emblem_rgb, parent=piv)

        def _add_swallowtail_pennant(
            px: float,
            py_base: float,
            pz: float,
            pole_h: float,
            main_rgb: tuple[int, int, int],
            accent_rgb: tuple[int, int, int],
            length: float = 1.18,
            height: float = 0.40,
        ) -> None:
            """Mast with gilded finial & fluttering forked swallowtail pennant extending cleanly along +X."""
            self._box((px, py_base + pole_h * 0.5, pz), (0.10, pole_h, 0.10), timber, parent=piv)
            self._box((px, py_base + pole_h + 0.08, pz), (0.16, 0.16, 0.16), gold, parent=piv)
            fy = py_base + pole_h - height * 0.5 - 0.08
            body_l = length * 0.64
            tail_l = length * 0.36
            x_body = px + 0.065 + body_l * 0.5
            self._box((x_body, fy, pz), (body_l, height, 0.055), main_rgb, parent=piv)
            self._box((px + 0.065 + 0.22, fy, pz + 0.042), (0.24, height * 0.56, 0.025), gold, parent=piv)
            self._box((px + 0.065 + 0.22, fy, pz - 0.042), (0.24, height * 0.56, 0.025), gold, parent=piv)
            # Upper & lower forked swallowtail streamers (stepped slightly in Z for gentle flutter & zero coplanarity)
            tail_h = height * 0.36
            x_tail = px + 0.065 + body_l + tail_l * 0.5
            self._box((x_tail, fy + height * 0.5 - tail_h * 0.5, pz + 0.014), (tail_l, tail_h, 0.045), accent_rgb, parent=piv)
            self._box((x_tail, fy - height * 0.5 + tail_h * 0.5, pz - 0.014), (tail_l, tail_h, 0.045), main_rgb, parent=piv)

        def _add_pointed_spire(
            sx: float,
            sy_base: float,
            sz: float,
            base_w: float,
            spire_h: float,
            tier_cols: tuple[tuple[int, int, int], ...],
            pennant_main: tuple[int, int, int],
            pennant_accent: tuple[int, int, int],
            pennant_len: float = 1.18,
        ) -> None:
            """Stepped royal castle spire with non-overlapping tapered tiers, gilded spire lance & flying pennant."""
            n_tiers = 5
            th = spire_h / n_tiers
            for t_i in range(n_tiers):
                frac = 1.0 - (t_i / n_tiers) * 0.78
                tw = base_w * frac
                ty = sy_base + (t_i + 0.5) * th
                col_t = tier_cols[t_i % len(tier_cols)]
                self._box((sx, ty, sz), (tw, th, tw), col_t, parent=piv)
            top_y = sy_base + spire_h
            # Small gilded collar at spire apex before the timber/gold pennant mast
            self._box((sx, top_y + 0.09, sz), (base_w * 0.26, 0.18, base_w * 0.26), gold, parent=piv)
            _add_swallowtail_pennant(
                sx,
                top_y + 0.18,
                sz,
                pole_h=1.28,
                main_rgb=pennant_main,
                accent_rgb=pennant_accent,
                length=pennant_len,
                height=0.42 if pennant_len >= 1.25 else 0.36,
            )

        # 1. Craggy Highland Rock Foundation & 2-Arch Stone Causeway Bridge
        self._box((0.0, 0.08, -0.15), (10.60, 0.76, 8.20), stone_rock, parent=piv)
        # Flank rocky crags framing the gatehouse approach (distinct heights & Z planes)
        self._box((-3.55, 0.24, 4.22), (2.20, 0.92, 0.96), stone_dark, parent=piv)
        self._box((3.55, 0.28, 4.22), (2.20, 1.00, 0.96), stone_dark, parent=piv)

        # 2-Arch Stone Causeway Bridge leading up to the gatehouse portal (with staggered flagstone pavers)
        for pz_pier in (4.68, 5.42, 6.16):
            self._box((0.0, 0.18, pz_pier), (2.36, 0.52, 0.30), stone_mid, parent=piv)
        self._box((0.0, 0.51, 5.42), (2.52, 0.14, 1.98), stone_mortar, parent=piv)
        br_z0, br_z1 = 4.48, 6.36
        br_x0, br_x1 = -1.04, 1.04
        n_bz, n_bx = 4, 3
        bz_pitch = (br_z1 - br_z0) / float(n_bz)
        for rz_b in range(n_bz):
            zc_b = br_z0 + (rz_b + 0.5) * bz_pitch
            odd_b = (rz_b % 2 == 1)
            b_wts = ([0.5, 1.0, 1.0, 0.5] if odd_b else [1.0, 1.0, 1.0])
            bx_pitch = (br_x1 - br_x0) / float(n_bx)
            x_cur_b = br_x0
            prev_bsh = -1
            for cx_i, bw_col in enumerate(b_wts):
                seg_bx = bw_col * bx_pitch
                xc_b = x_cur_b + 0.5 * seg_bx
                x_cur_b += seg_bx
                b_sh = (41 + rz_b * 7 + cx_i * 11) % 4
                if cx_i > 0 and b_sh == prev_bsh:
                    b_sh = (b_sh + 1 + ((rz_b + cx_i) % 2)) % 4
                prev_bsh = b_sh
                honed_b = ((rz_b * 3 + cx_i * 5) % 4 == 2)
                yb_p = 0.562 if honed_b else 0.568
                yt_p = 0.608 if honed_b else 0.598
                self._box(
                    (xc_b, 0.5 * (yb_p + yt_p), zc_b),
                    (max(0.10, seg_bx - 0.032), yt_p - yb_p, bz_pitch - 0.032),
                    ashlar_shades[b_sh],
                    parent=piv,
                )
        # Sloped approach ramp descending gently toward +Z (rot_x > 0 drops +Z outer toe DOWN, lifts -Z bridge join UP)
        self._box((0.0, 0.29, 6.66), (2.42, 0.16, 0.72), stone_main, rot_x=18.0, parent=piv)
        for s_par in (-1.0, 1.0):
            self._box((s_par * 1.18, 0.74, 5.42), (0.20, 0.28, 1.88), stone_mid, parent=piv)

        # 2. Four-Sided Crenellated Curtain Walls (~10.0u wide x 7.3u deep, mortar-grey core + staggered ashlar courses)
        self._box((0.0, 2.26, -0.15), (10.00, 3.60, 7.30), stone_mortar, parent=piv)
        self._box((0.0, 4.17, -0.15), (10.28, 0.22, 7.58), stone_light, parent=piv)
        # Exposed outer curtain-wall staggered ashlar masonry stretches between corner & gatehouse towers
        _add_ashlar_panel("x", 5.00, 1.0, -2.14, 1.81, 0.54, 4.00, n_rows=6, n_cols=4, seed_tag=1)
        _add_ashlar_panel("x", -5.00, -1.0, -2.21, 1.81, 0.54, 4.00, n_rows=6, n_cols=4, seed_tag=2)
        _add_ashlar_panel("z", -3.80, -1.0, -3.42, -1.34, 0.54, 4.00, n_rows=6, n_cols=2, seed_tag=3)
        _add_ashlar_panel("z", -3.80, -1.0, 2.18, 3.31, 0.54, 4.00, n_rows=6, n_cols=2, seed_tag=4)
        _add_ashlar_panel("z", 3.50, 1.0, -3.43, -3.15, 0.76, 4.00, n_rows=5, n_cols=1, seed_tag=5)
        _add_ashlar_panel("z", 3.50, 1.0, 3.15, 3.43, 0.76, 4.00, n_rows=5, n_cols=1, seed_tag=6)
        # Curtain-wall merlons + pale stone coping caps along right (+X) and rear (-Z) stretches
        for mz_r in (-1.20, 0.15, 1.45):
            self._box((4.96, 4.46, mz_r), (0.36, 0.36, 0.68), stone_main, parent=piv)
            self._box((4.96, 4.675, mz_r), (0.42, 0.07, 0.74), stone_light, parent=piv)
        for mx_b in (-2.65, 2.65):
            self._box((mx_b, 4.46, -3.76), (0.72, 0.36, 0.36), stone_main, parent=piv)
            self._box((mx_b, 4.675, -3.76), (0.78, 0.07, 0.42), stone_light, parent=piv)
        # Side hanging heraldic banners & arrow slits along the +X and -X outer curtain walls
        _add_hanging_banner(5.00, 3.62, 0.20, "x", 1.0, flag_blue, gold, bw=0.68, bh=1.54)
        _add_arrow_slit(5.00, 2.58, -1.35, "x", 1.0, h=0.80)
        _add_hanging_banner(-5.00, 3.62, -0.68, "x", -1.0, flag_red, gold, bw=0.68, bh=1.54)
        _add_arrow_slit(-5.00, 2.58, 0.72, "x", -1.0, h=0.80)

        # 3. Twin-Towered Central Front Gatehouse (staggered ashlar masonry + interlocking corner quoins)
        for g_idx, (side_g, b_col, emb_col) in enumerate(((-1.0, flag_blue, flag_red), (1.0, flag_red, flag_blue))):
            gx = side_g * 2.10
            gz = 3.65
            self._box((gx, 3.31, gz), (2.00, 5.70, 2.30), stone_mortar, parent=piv)
            # Interlocking full-height front corner quoins + upper rear corner quoins
            _add_corner_quoins(gx + side_g * 1.00, gz + 1.15, side_g, 1.0, 0.76, 6.10, n_rows=9, seed_tag=10 + g_idx)
            _add_corner_quoins(gx - side_g * 1.00, gz + 1.15, -side_g, 1.0, 0.76, 6.10, n_rows=9, seed_tag=12 + g_idx)
            _add_corner_quoins(gx + side_g * 1.00, gz - 1.15, side_g, -1.0, 4.34, 6.10, n_rows=3, seed_tag=14 + g_idx)
            # Front (+Z) full-height staggered ashlar panel interlocking between the twin front quoins
            _add_ashlar_panel(
                "z", gz + 1.15, 1.0, gx - 1.00, gx + 1.00, 0.76, 6.10,
                n_rows=9, n_cols=2, seed_tag=20 + g_idx, inset_even=0.392, inset_odd=0.252,
            )
            # Outer flank (±X): lower protruding gatehouse cheek (z >= 3.58) + upper full-depth tower wall (y >= 4.34)
            if side_g > 0:
                _add_ashlar_panel("x", gx + 1.00, 1.0, 3.58, gz + 1.15 - 0.392, 0.76, 4.00, n_rows=5, n_cols=1, seed_tag=22)
                _add_ashlar_panel(
                    "x", gx + 1.00, 1.0, gz - 1.15, gz + 1.15, 4.34, 6.10,
                    n_rows=3, n_cols=2, seed_tag=24, inset_even=0.252, inset_odd=0.392,
                )
            else:
                _add_ashlar_panel("x", gx - 1.00, -1.0, 3.58, gz + 1.15 - 0.392, 0.76, 4.00, n_rows=5, n_cols=1, seed_tag=23)
                _add_ashlar_panel(
                    "x", gx - 1.00, -1.0, gz - 1.15, gz + 1.15, 4.34, 6.10,
                    n_rows=3, n_cols=2, seed_tag=25, inset_even=0.252, inset_odd=0.392,
                )
            _add_ashlar_panel(
                "z", gz - 1.15, -1.0, gx - 1.00, gx + 1.00, 4.34, 6.10,
                n_rows=3, n_cols=2, seed_tag=26 + g_idx, inset_even=0.392, inset_odd=0.252,
            )
            # Flared machicolated corbel band & crenellated parapet crown
            self._box((gx, 6.27, gz), (2.20, 0.22, 2.50), stone_mid, parent=piv)
            self._box((gx, 6.51, gz), (2.38, 0.26, 2.68), stone_light, parent=piv)
            for mx_off in (-0.84, 0.0, 0.84):
                self._box((gx + mx_off, 6.84, gz + 1.12), (0.48, 0.40, 0.32), stone_main, parent=piv)
                self._box((gx + mx_off, 7.075, gz + 1.12), (0.54, 0.07, 0.38), stone_light, parent=piv)
                self._box((gx + mx_off, 6.84, gz - 1.12), (0.48, 0.40, 0.32), stone_main, parent=piv)
                self._box((gx + mx_off, 7.075, gz - 1.12), (0.54, 0.07, 0.38), stone_light, parent=piv)
            for mz_off in (-0.42, 0.42):
                self._box((gx + side_g * 0.98, 6.84, gz + mz_off), (0.32, 0.40, 0.48), stone_main, parent=piv)
                self._box((gx + side_g * 0.98, 7.075, gz + mz_off), (0.38, 0.07, 0.54), stone_light, parent=piv)
            # Upper arrow-slit embrasure + long royal hanging banner below on each gatehouse tower front
            _add_arrow_slit(gx, 4.98, gz + 1.15, "z", 1.0, h=0.86)
            _add_hanging_banner(gx, 3.84, gz + 1.15, "z", 1.0, b_col, emb_col, bw=0.72, bh=1.68)
            # Short battlement pennant pole flying opposite Crownwatch color atop each gatehouse bastion
            _add_swallowtail_pennant(
                gx - 0.35,
                6.64,
                gz + 0.35,
                pole_h=1.32,
                main_rgb=b_col,
                accent_rgb=gold,
                length=0.98,
                height=0.34,
            )

        # Recessed Central Gatehouse Archway, Oak Double Gates, Iron Portcullis & Twin Heraldic Shields
        self._box((0.0, 3.08, 3.52), (2.20, 5.32, 1.80), stone_mortar, parent=piv)
        _add_ashlar_panel("z", 4.42, 1.0, -1.04, 1.04, 3.62, 5.68, n_rows=4, n_cols=2, seed_tag=29)
        self._box((0.0, 5.86, 3.52), (2.20, 0.24, 1.98), stone_light, parent=piv)
        # Gatehouse stone portal surround & keystone cap (front wall at z = 4.42)
        self._box((0.0, 1.94, 4.48), (1.98, 2.84, 0.12), stone_light, parent=piv)
        self._box((0.0, 3.46, 4.50), (1.46, 0.20, 0.16), stone_light, parent=piv)
        # Heavy oak double doors & raised iron portcullis grille (portcullis stepped proud of door hardware)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=piv),
            axis="z", u_c=0.0, y_c=1.78, n_ref=4.540, out_s=1.0,
            door_w=1.62, door_h=2.48, wood_rgb=oak_door, batten_rgb=(58, 36, 20),
            iron_rgb=iron, hardware_rgb=gold, double_door=True, seed_tag=45,
        )
        for px_bar in (-0.54, -0.18, 0.18, 0.54):
            self._box((px_bar, 2.46, 4.652), (0.07, 0.96, 0.04), iron, parent=piv)
        for py_bar in (2.18, 2.62):
            self._box((0.0, py_bar, 4.662), (1.50, 0.07, 0.06), iron, parent=piv)
        # Twin Crownwatch royal-blue & crimson-red heraldic shields side-by-side over the gate (proud of ashlar courses)
        for sh_x, sh_col in ((-0.44, flag_blue), (0.44, flag_red)):
            self._box((sh_x, 4.08, 4.488), (0.50, 0.58, 0.06), gold, parent=piv)
            self._box((sh_x, 4.08, 4.531), (0.40, 0.48, 0.04), sh_col, parent=piv)
            self._box((sh_x, 4.08, 4.561), (0.16, 0.22, 0.03), gold, parent=piv)
        # Arched guardroom window above the shields + flanking gatehouse torches
        self._box((0.0, 5.04, 4.488), (0.76, 0.88, 0.07), stone_light, parent=piv)
        self._box((0.0, 5.04, 4.535), (0.52, 0.64, 0.04), stone_dark, parent=piv)
        self._box((0.0, 5.04, 4.567), (0.36, 0.48, 0.03), torch_glow, parent=piv_u, emissive=True)
        for tx_l in (-1.34, 1.34):
            self._box((tx_l, 2.24, 4.91), (0.10, 0.10, 0.14), iron, parent=piv)
            self._box((tx_l, 2.44, 4.96), (0.22, 0.28, 0.22), torch_glow, parent=piv_u, emissive=True)

        # 4. Half-Timbered Tudor Upper Bailey Hall Wing (-X Rampart, nestled cleanly between rear & front-left towers)
        tw_x, tw_z = -3.92, -0.22
        tw_w, tw_d = 2.56, 3.24
        self._box((tw_x, 4.38, tw_z), (tw_w + 0.16, 0.20, tw_d + 0.16), timber, parent=piv)
        self._box((tw_x, 5.26, tw_z), (tw_w, 1.56, tw_d), plaster, parent=piv)
        for sz_st in (-1.50, 0.0, 1.50):
            self._box((tw_x - tw_w * 0.5 - 0.04, 5.26, tw_z + sz_st), (0.08, 1.58, 0.14), timber, parent=piv)
            self._box((tw_x + tw_w * 0.5 + 0.04, 5.26, tw_z + sz_st), (0.08, 1.58, 0.14), timber, parent=piv)
        self._box((tw_x, 6.12, tw_z), (tw_w + 0.16, 0.16, tw_d + 0.16), timber, parent=piv)
        # Warm glowing leaded windows along the outer Tudor hall wall
        for wz_t in (-0.76, 0.76):
            wx_wall = tw_x - tw_w * 0.5
            self._box((wx_wall - 0.035, 5.30, tw_z + wz_t), (0.07, 0.68, 0.64), timber, parent=piv)
            self._box((wx_wall - 0.075, 5.30, tw_z + wz_t), (0.03, 0.50, 0.46), torch_glow, parent=piv_u, emissive=True)
        # Pitched Z-ridge staggered block-tile roof + stepped stone chimney base over Tudor hall
        tan35 = math.tan(math.radians(35.0))
        self._add_staggered_gable_roof(
            piv,
            cx=tw_x,
            cz=tw_z,
            y_plate=6.12,
            ridge_axis="z",
            span=tw_d + 0.30,
            wall_perp=tw_w,
            pitch_deg=35.0,
            roof_rgb=roof_shingle,
            timber_rgb=timber,
            stone_base_rgb=stone_mid,
            stone_cap_rgb=stone_light,
            num_courses=4,
            num_cols=6,
            seed_tag=11,
        )
        # Compact cut-stone chimney with stepped roof-flashing base on the outer -X Tudor hall slope
        self._add_stepped_roof_chimney(
            piv,
            ch_x=tw_x - tw_w * 0.22,
            ch_z=tw_z + 0.56,
            y_bot=6.26,
            y_base_top=6.92,
            shaft_h=0.88,
            base_w=0.82,
            stone_base_rgb=stone_mid,
            stone_shaft_rgb=stone_rock,
            stone_cap_rgb=stone_light,
            twin_pots=False,
        )
        # Stepped plaster gable strips tucked strictly under the 35° Tudor roof slopes
        gy0 = 6.20
        gy1 = 6.12 + 0.16 * tw_w * tan35
        gy2 = 6.12 + 0.32 * tw_w * tan35
        for dir_gz in (-1.0, 1.0):
            gz_g = tw_z + dir_gz * (tw_d * 0.5 - 0.08)
            self._box((tw_x, (gy0 + gy1) * 0.5, gz_g), (tw_w * 0.66, gy1 - gy0, 0.16), plaster, parent=piv)
            self._box((tw_x, (gy1 + gy2) * 0.5, gz_g), (tw_w * 0.34, gy2 - gy1, 0.16), plaster, parent=piv)

        # 5. Three Asymmetric Castle Towers Crowned with Soaring Pointed Spires & Royal Pennants
        # 5a. Grand Rear-Center Royal Keep & Tallest Crownwatch Spire
        kx, kz = 0.42, -2.35
        self._box((kx, 4.06, kz), (3.40, 7.20, 3.40), stone_mortar, parent=piv)
        # Rear (-Z) outer keep corners are visible full height; front (+Z) bailey corners rise above the curtain wall
        for sx_k, k_tag in ((-1.0, 31), (1.0, 32)):
            _add_corner_quoins(kx + sx_k * 1.70, kz - 1.70, sx_k, -1.0, 0.54, 7.60, n_rows=11, seed_tag=k_tag)
            _add_corner_quoins(kx + sx_k * 1.70, kz + 1.70, sx_k, 1.0, 4.34, 7.60, n_rows=5, seed_tag=k_tag + 2)
        _add_ashlar_panel(
            "z", kz - 1.70, -1.0, kx - 1.70, kx + 1.70, 0.54, 7.60,
            n_rows=11, n_cols=3, seed_tag=35, inset_even=0.392, inset_odd=0.252,
        )
        _add_ashlar_panel(
            "z", kz + 1.70, 1.0, kx - 1.70, kx + 1.70, 4.34, 7.60,
            n_rows=5, n_cols=3, seed_tag=36, inset_even=0.392, inset_odd=0.252,
        )
        for sx_k, k_tag in ((-1.0, 37), (1.0, 38)):
            _add_ashlar_panel(
                "x", kx + sx_k * 1.70, sx_k, kz - 1.70, kz + 1.70, 4.34, 7.60,
                n_rows=5, n_cols=3, seed_tag=k_tag, inset_even=0.392, inset_odd=0.392,
            )
        self._box((kx, 7.77, kz), (3.68, 0.22, 3.68), stone_mid, parent=piv)
        self._box((kx, 8.01, kz), (3.88, 0.26, 3.88), stone_light, parent=piv)
        for km_off in (-1.36, -0.45, 0.45, 1.36):
            self._box((kx + km_off, 8.32, kz + 1.72), (0.50, 0.36, 0.30), stone_main, parent=piv)
            self._box((kx + km_off, 8.535, kz + 1.72), (0.56, 0.07, 0.36), stone_light, parent=piv)
            self._box((kx + km_off, 8.32, kz - 1.72), (0.50, 0.36, 0.30), stone_main, parent=piv)
            self._box((kx + km_off, 8.535, kz - 1.72), (0.56, 0.07, 0.36), stone_light, parent=piv)
            self._box((kx + 1.72, 8.32, kz + km_off), (0.30, 0.36, 0.50), stone_main, parent=piv)
            self._box((kx + 1.72, 8.535, kz + km_off), (0.36, 0.07, 0.56), stone_light, parent=piv)
            self._box((kx - 1.72, 8.32, kz + km_off), (0.30, 0.36, 0.50), stone_main, parent=piv)
            self._box((kx - 1.72, 8.535, kz + km_off), (0.36, 0.07, 0.56), stone_light, parent=piv)
        # Warm keep lancet windows on all 4 upper faces (proud of staggered ashlar blocks)
        for k_dir in (-1.0, 1.0):
            self._box((kx, 6.45, kz + k_dir * 1.768), (0.66, 0.96, 0.07), stone_light, parent=piv)
            self._box((kx, 6.45, kz + k_dir * 1.818), (0.38, 0.68, 0.03), torch_glow, parent=piv_u, emissive=True)
            self._box((kx + k_dir * 1.768, 6.45, kz), (0.07, 0.96, 0.66), stone_light, parent=piv)
            self._box((kx + k_dir * 1.818, 6.45, kz), (0.03, 0.68, 0.38), torch_glow, parent=piv_u, emissive=True)
        _add_pointed_spire(
            kx,
            8.14,
            kz,
            base_w=2.92,
            spire_h=2.95,
            tier_cols=(spire_blue_dark, spire_blue),
            pennant_main=flag_red,
            pennant_accent=flag_blue,
            pennant_len=1.42,
        )

        # 5b. Rear-Right (+X, -Z) Corner Watchtower & Tall Royal-Blue Spire
        t1x, t1z = 4.42, -3.25
        self._box((t1x, 3.56, t1z), (2.10, 6.20, 2.10), stone_mortar, parent=piv)
        _add_corner_quoins(t1x + 1.05, t1z - 1.05, 1.0, -1.0, 0.54, 6.60, n_rows=10, seed_tag=40)
        _add_corner_quoins(t1x + 1.05, t1z + 1.05, 1.0, 1.0, 0.54, 6.60, n_rows=10, seed_tag=41)
        _add_corner_quoins(t1x - 1.05, t1z - 1.05, -1.0, -1.0, 0.54, 6.60, n_rows=10, seed_tag=42)
        _add_corner_quoins(t1x - 1.05, t1z + 1.05, -1.0, 1.0, 4.34, 6.60, n_rows=4, seed_tag=43)
        _add_ashlar_panel(
            "x", t1x + 1.05, 1.0, t1z - 1.05, t1z + 1.05, 0.54, 6.60,
            n_rows=10, n_cols=2, seed_tag=44, inset_even=0.252, inset_odd=0.392,
        )
        _add_ashlar_panel(
            "z", t1z - 1.05, -1.0, t1x - 1.05, t1x + 1.05, 0.54, 6.60,
            n_rows=10, n_cols=2, seed_tag=45, inset_even=0.392, inset_odd=0.252,
        )
        _add_ashlar_panel("x", t1x - 1.05, -1.0, t1z - 1.05 + 0.392, t1z + 1.05 - 0.392, 4.34, 6.60, n_rows=4, n_cols=2, seed_tag=46)
        _add_ashlar_panel("z", t1z + 1.05, 1.0, t1x - 1.05 + 0.392, t1x + 1.05 - 0.392, 4.34, 6.60, n_rows=4, n_cols=2, seed_tag=47)
        self._box((t1x, 6.77, t1z), (2.30, 0.22, 2.30), stone_mid, parent=piv)
        self._box((t1x, 7.00, t1z), (2.46, 0.24, 2.46), stone_light, parent=piv)
        _add_arrow_slit(t1x + 1.05, 5.10, t1z, "x", 1.0, h=0.84)
        _add_arrow_slit(t1x, 5.10, t1z - 1.05, "z", -1.0, h=0.84)
        _add_pointed_spire(
            t1x,
            7.12,
            t1z,
            base_w=1.94,
            spire_h=2.25,
            tier_cols=(spire_blue, spire_blue_dark),
            pennant_main=flag_blue,
            pennant_accent=flag_red,
            pennant_len=1.18,
        )

        # 5c. Matching Front-Right (+X, +Z) and Front-Left (-X, +Z) Flanking Corner Turrets & Crimson-and-Blue Spires
        for ft_idx, (side_ft, ft_pen) in enumerate(((1.0, flag_red), (-1.0, flag_blue))):
            t2x, t2z = side_ft * 4.46, 2.85
            self._box((t2x, 3.26, t2z), (1.96, 5.60, 1.96), stone_mortar, parent=piv)
            _add_corner_quoins(t2x + side_ft * 0.98, t2z + 0.98, side_ft, 1.0, 0.76, 6.00, n_rows=8, seed_tag=50 + ft_idx)
            _add_corner_quoins(t2x + side_ft * 0.98, t2z - 0.98, side_ft, -1.0, 0.76, 6.00, n_rows=8, seed_tag=52 + ft_idx)
            _add_corner_quoins(t2x - side_ft * 0.98, t2z + 0.98, -side_ft, 1.0, 0.76, 6.00, n_rows=8, seed_tag=54 + ft_idx)
            _add_corner_quoins(t2x - side_ft * 0.98, t2z - 0.98, -side_ft, -1.0, 4.34, 6.00, n_rows=3, seed_tag=56 + ft_idx)
            _add_ashlar_panel(
                "x", t2x + side_ft * 0.98, side_ft, t2z - 0.98, t2z + 0.98, 0.76, 6.00,
                n_rows=8, n_cols=2, seed_tag=58 + ft_idx, inset_even=0.252, inset_odd=0.392,
            )
            _add_ashlar_panel(
                "z", t2z + 0.98, 1.0, t2x - 0.98, t2x + 0.98, 0.76, 6.00,
                n_rows=8, n_cols=2, seed_tag=60 + ft_idx, inset_even=0.392, inset_odd=0.252,
            )
            _add_ashlar_panel(
                "x", t2x - side_ft * 0.98, -side_ft, t2z - 0.98 + 0.392, t2z + 0.98 - 0.392, 4.34, 6.00,
                n_rows=3, n_cols=2, seed_tag=62 + ft_idx,
            )
            _add_ashlar_panel(
                "z", t2z - 0.98, -1.0, t2x - 0.98 + 0.392, t2x + 0.98 - 0.392, 4.34, 6.00,
                n_rows=3, n_cols=2, seed_tag=64 + ft_idx,
            )
            self._box((t2x, 6.17, t2z), (2.16, 0.22, 2.16), stone_mid, parent=piv)
            self._box((t2x, 6.40, t2z), (2.32, 0.24, 2.32), stone_light, parent=piv)
            _add_arrow_slit(t2x + side_ft * 0.98, 4.70, t2z, "x", side_ft, h=0.78)
            _add_arrow_slit(t2x, 4.70, t2z + 0.98, "z", 1.0, h=0.78)
            _add_pointed_spire(
                t2x,
                6.52,
                t2z,
                base_w=1.80,
                spire_h=2.05,
                tier_cols=(crimson_deep, flag_red, spire_blue_dark),
                pennant_main=ft_pen,
                pennant_accent=gold,
                pennant_len=1.12,
            )

        # 5d. Rear-Left (-X, -Z) Crenellated Corner Buttress Tower balancing the silhouette
        t3x, t3z = -4.46, -3.25
        self._box((t3x, 3.16, t3z), (1.96, 5.40, 1.96), stone_mortar, parent=piv)
        _add_corner_quoins(t3x - 0.98, t3z - 0.98, -1.0, -1.0, 0.54, 5.80, n_rows=8, seed_tag=70)
        _add_corner_quoins(t3x - 0.98, t3z + 0.98, -1.0, 1.0, 0.54, 5.80, n_rows=8, seed_tag=71)
        _add_corner_quoins(t3x + 0.98, t3z - 0.98, 1.0, -1.0, 0.54, 5.80, n_rows=8, seed_tag=72)
        _add_corner_quoins(t3x + 0.98, t3z + 0.98, 1.0, 1.0, 4.34, 5.80, n_rows=3, seed_tag=73)
        _add_ashlar_panel(
            "x", t3x - 0.98, -1.0, t3z - 0.98, t3z + 0.98, 0.54, 5.80,
            n_rows=8, n_cols=2, seed_tag=74, inset_even=0.252, inset_odd=0.392,
        )
        _add_ashlar_panel(
            "z", t3z - 0.98, -1.0, t3x - 0.98, t3x + 0.98, 0.54, 5.80,
            n_rows=8, n_cols=2, seed_tag=75, inset_even=0.392, inset_odd=0.252,
        )
        _add_ashlar_panel("x", t3x + 0.98, 1.0, t3z - 0.98 + 0.392, t3z + 0.98 - 0.392, 4.34, 5.80, n_rows=3, n_cols=2, seed_tag=76)
        _add_ashlar_panel("z", t3z + 0.98, 1.0, t3x - 0.98 + 0.392, t3x + 0.98 - 0.392, 4.34, 5.80, n_rows=3, n_cols=2, seed_tag=77)
        self._box((t3x, 5.97, t3z), (2.14, 0.22, 2.14), stone_mid, parent=piv)
        self._box((t3x, 6.20, t3z), (2.28, 0.24, 2.28), stone_light, parent=piv)
        for m3 in (-0.72, 0.72):
            self._box((t3x + m3, 6.50, t3z - 0.94), (0.44, 0.36, 0.28), stone_main, parent=piv)
            self._box((t3x + m3, 6.715, t3z - 0.94), (0.50, 0.07, 0.34), stone_light, parent=piv)
            self._box((t3x - 0.94, 6.50, t3z + m3), (0.28, 0.36, 0.44), stone_main, parent=piv)
            self._box((t3x - 0.94, 6.715, t3z + m3), (0.34, 0.07, 0.50), stone_light, parent=piv)

    def _make_exterior_emitter(self, piv: Entity, piv_u: Entity):
        """Return a box-emitter callback bound to static lit/emissive pivots for `world.tomb_exteriors`."""
        def _emit(
            pos: tuple[float, float, float],
            scale: tuple[float, float, float],
            rgb: tuple[int, int, int],
            *,
            rot_x: float = 0.0,
            rot_y: float = 0.0,
            rot_z: float = 0.0,
            emissive: bool = False,
        ) -> Entity:
            return self._box(
                pos,
                scale,
                rgb,
                rot_x=rot_x,
                rot_y=rot_y,
                rot_z=rot_z,
                parent=(piv_u if emissive else piv),
                emissive=emissive,
            )
        return _emit

    def _add_fen_boardwalk(self, fen_x: float, fen_z: float, fen_by: float) -> None:
        """Build Lantern Fen's raised wooden boardwalk network with recessed dark stringers & staggered weathered marsh planks."""
        joist_rgb = (48, 34, 24)
        piling_rgb = (60, 44, 30)
        curb_rgb = (66, 50, 34)
        plank_shades = (
            (88, 68, 48),
            (98, 76, 54),
            (76, 58, 40),
            (78, 68, 46),
        )
        iron_base = (44, 46, 52)
        post_wood = (68, 52, 38)
        lan_glow = (255, 210, 92)

        def _emit_deck_run(
            *,
            run_axis: str,
            x0: float,
            x1: float,
            z0: float,
            z1: float,
            n_courses: int,
            n_boards: int,
            seed_tag: int,
            piling_step: int = 4,
            curb_minus: tuple[tuple[float, float], ...] = (),
            curb_plus: tuple[tuple[float, float], ...] = (),
        ) -> None:
            """Lay one straight run of fen boardwalk: piles, stringers and planks."""
            # Recessed dark sub-deck stringer beams + submerged swamp pilings (strictly below deck planks)
            y_joist_c = fen_by - 0.085
            joist_h = 0.090  # y in [fen_by - 0.130, fen_by - 0.040]
            y_pile_top = fen_by - 0.138
            pile_h = 1.24
            y_pile_c = y_pile_top - 0.5 * pile_h
            if run_axis == "x":
                span_l = x1 - x0
                span_w = z1 - z0
                cx_m = 0.5 * (x0 + x1)
                for z_j in (z0 + 0.22, z1 - 0.22):
                    self._box((cx_m, y_joist_c, z_j), (span_l - 0.12, joist_h, 0.16), joist_rgb)
                c_pitch = span_l / float(n_courses)
                blk_l = max(0.10, c_pitch - 0.032)
                for r in range(n_courses):
                    xc = x0 + (r + 0.5) * c_pitch
                    if piling_step > 0 and (r % piling_step == 1):
                        for z_p in (z0 + 0.18, z1 - 0.18):
                            self._box((xc, y_pile_c, z_p), (0.18, pile_h, 0.18), piling_rgb)
                    is_odd = (r % 2 == 1)
                    weights = ([0.5] + [1.0] * (n_boards - 1) + [0.5]) if (is_odd and n_boards > 1) else ([1.0] * n_boards)
                    w_pitch = span_w / float(n_boards)
                    z_cur = z0
                    prev_sh = -1
                    for c_i, wt in enumerate(weights):
                        seg_w = wt * w_pitch
                        blk_w = max(0.10, seg_w - 0.024)
                        zc = z_cur + 0.5 * seg_w
                        z_cur += seg_w
                        sh_i = (seed_tag * 13 + r * 7 + c_i * 11) % 4
                        if c_i > 0 and sh_i == prev_sh:
                            sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                        prev_sh = sh_i
                        proud = ((seed_tag * 5 + r * 3 + c_i * 7) % 4 == 2)
                        y_bot = fen_by - 0.030 if proud else fen_by - 0.022
                        y_top = fen_by + 0.068 if proud else fen_by + 0.054
                        self._box((xc, 0.5 * (y_bot + y_top), zc), (blk_l, y_top - y_bot, blk_w), plank_shades[sh_i])
                for seg_a, seg_b in curb_minus:
                    self._box((0.5 * (seg_a + seg_b), fen_by + 0.112, z0 + 0.065), (seg_b - seg_a, 0.068, 0.11), curb_rgb)
                for seg_a, seg_b in curb_plus:
                    self._box((0.5 * (seg_a + seg_b), fen_by + 0.112, z1 - 0.065), (seg_b - seg_a, 0.068, 0.11), curb_rgb)
            else:
                span_l = z1 - z0
                span_w = x1 - x0
                cz_m = 0.5 * (z0 + z1)
                for x_j in (x0 + 0.22, x1 - 0.22):
                    self._box((x_j, y_joist_c, cz_m), (0.16, joist_h, span_l - 0.12), joist_rgb)
                c_pitch = span_l / float(n_courses)
                blk_l = max(0.10, c_pitch - 0.032)
                for r in range(n_courses):
                    zc = z0 + (r + 0.5) * c_pitch
                    if piling_step > 0 and (r % piling_step == 1):
                        for x_p in (x0 + 0.18, x1 - 0.18):
                            self._box((x_p, y_pile_c, zc), (0.18, pile_h, 0.18), piling_rgb)
                    is_odd = (r % 2 == 1)
                    weights = ([0.5] + [1.0] * (n_boards - 1) + [0.5]) if (is_odd and n_boards > 1) else ([1.0] * n_boards)
                    w_pitch = span_w / float(n_boards)
                    x_cur = x0
                    prev_sh = -1
                    for c_i, wt in enumerate(weights):
                        seg_w = wt * w_pitch
                        blk_w = max(0.10, seg_w - 0.024)
                        xc = x_cur + 0.5 * seg_w
                        x_cur += seg_w
                        sh_i = (seed_tag * 13 + r * 7 + c_i * 11) % 4
                        if c_i > 0 and sh_i == prev_sh:
                            sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                        prev_sh = sh_i
                        proud = ((seed_tag * 5 + r * 3 + c_i * 7) % 4 == 2)
                        y_bot = fen_by - 0.030 if proud else fen_by - 0.022
                        y_top = fen_by + 0.068 if proud else fen_by + 0.054
                        self._box((xc, 0.5 * (y_bot + y_top), zc), (blk_w, y_top - y_bot, blk_l), plank_shades[sh_i])
                for seg_a, seg_b in curb_minus:
                    self._box((x0 + 0.065, fen_by + 0.112, 0.5 * (seg_a + seg_b)), (0.11, 0.068, seg_b - seg_a), curb_rgb)
                for seg_a, seg_b in curb_plus:
                    self._box((x1 - 0.065, fen_by + 0.112, 0.5 * (seg_a + seg_b)), (0.11, 0.068, seg_b - seg_a), curb_rgb)

        # 1) Central E-W boardwalk (x in [fen_x - 9.35, fen_x + 6.96], z in [fen_z - 1.12, fen_z + 1.12])
        _emit_deck_run(
            run_axis="x", x0=fen_x - 9.35, x1=fen_x + 6.96, z0=fen_z - 1.12, z1=fen_z + 1.12,
            n_courses=26, n_boards=3, seed_tag=11, piling_step=4,
            curb_minus=((fen_x - 9.30, fen_x + 0.84), (fen_x + 3.16, fen_x + 6.90)),
            curb_plus=((fen_x - 7.24, fen_x + 6.90),),
        )
        # NE shoulder strip where central E-W BridgeDeck overhangs north of the East porch deck
        _emit_deck_run(
            run_axis="x", x0=fen_x + 7.00, x1=fen_x + 9.20, z0=fen_z + 0.44, z1=fen_z + 1.12,
            n_courses=4, n_boards=1, seed_tag=12, piling_step=3,
            curb_plus=((fen_x + 7.04, fen_x + 9.16),),
        )
        # 2) Extended NW N-S boardwalk spur (x in [fen_x - 9.50, fen_x - 7.30], z in [fen_z + 1.16, fen_z + 8.94])
        _emit_deck_run(
            run_axis="z", x0=fen_x - 9.50, x1=fen_x - 7.30, z0=fen_z + 1.16, z1=fen_z + 8.94,
            n_courses=13, n_boards=3, seed_tag=13, piling_step=4,
            curb_minus=((fen_z + 1.22, fen_z + 8.88),),
            curb_plus=((fen_z + 1.22, fen_z + 8.88),),
        )
        # 3) West E-W lagoon pier reaching to the Sunken Bell-Shrine (x in [fen_x - 16.30, fen_x - 7.30], z in [fen_z + 8.98, fen_z + 11.42])
        _emit_deck_run(
            run_axis="x", x0=fen_x - 16.30, x1=fen_x - 7.30, z0=fen_z + 8.98, z1=fen_z + 11.42,
            n_courses=15, n_boards=3, seed_tag=14, piling_step=4,
            curb_minus=((fen_x - 16.24, fen_x - 9.56),),
            curb_plus=((fen_x - 16.24, fen_x - 7.36),),
        )
        # 4) South-central N-S fishing jetty (x in [fen_x + 0.90, fen_x + 3.10], z in [fen_z - 9.90, fen_z - 1.16])
        _emit_deck_run(
            run_axis="z", x0=fen_x + 0.90, x1=fen_x + 3.10, z0=fen_z - 9.90, z1=fen_z - 1.16,
            n_courses=14, n_boards=3, seed_tag=15, piling_step=4,
            curb_minus=((fen_z - 9.84, fen_z - 1.22),),
            curb_plus=((fen_z - 9.84, fen_z - 1.22),),
        )
        # 5) East porch platform connecting central boardwalk cleanly to Old Wick's Stilt-House deck
        _emit_deck_run(
            run_axis="z", x0=fen_x + 7.00, x1=fen_x + 11.54, z0=fen_z - 5.60, z1=fen_z + 0.40,
            n_courses=10, n_boards=4, seed_tag=16, piling_step=3,
            curb_minus=((fen_z - 5.54, fen_z - 1.18),),
        )
        _emit_deck_run(
            run_axis="z", x0=fen_x + 11.58, x1=fen_x + 13.80, z0=fen_z - 1.84, z1=fen_z + 0.40,
            n_courses=4, n_boards=2, seed_tag=17, piling_step=3,
        )

        # Glowing warm marsh lantern posts mounted on iron sockets cleanly clear of deck planks & curb rails
        for lpx, lpz, arm_dx, arm_dz in (
            (fen_x - 8.2, fen_z - 0.80, 0.0, 0.24),
            (fen_x - 3.6, fen_z + 0.80, 0.0, -0.24),
            (fen_x + 1.4, fen_z - 0.80, 0.0, 0.24),
            (fen_x + 6.4, fen_z + 0.80, 0.0, -0.24),
            (fen_x - 9.20, fen_z + 3.0, 0.24, 0.0),
            (fen_x - 7.60, fen_z + 7.0, -0.24, 0.0),
            (fen_x - 11.4, fen_z + 11.10, 0.0, -0.24),
            (fen_x - 15.2, fen_z + 9.30, 0.0, 0.24),
            (fen_x + 2.80, fen_z - 5.4, -0.24, 0.0),
            (fen_x + 1.20, fen_z - 9.4, 0.24, 0.0),
            (fen_x + 7.36, fen_z - 5.2, 0.24, 0.0),
        ):
            self._box((lpx, fen_by + 0.114, lpz), (0.24, 0.076, 0.24), iron_base)
            self._box((lpx, fen_by + 1.06, lpz), (0.16, 1.80, 0.16), post_wood)
            self._box(
                (lpx + arm_dx * 0.8, fen_by + 2.03, lpz + arm_dz * 0.8),
                (0.14 + abs(arm_dx) * 1.4, 0.12, 0.14 + abs(arm_dz) * 1.4),
                post_wood,
            )
            self._box((lpx + arm_dx * 1.45, fen_by + 1.76, lpz + arm_dz * 1.45), (0.32, 0.40, 0.32), lan_glow, emissive=True)

    def _add_fen_stilt_house(self, stx: float, stz: float, fen_by: float) -> None:
        """Build Old Wick's Lamplighter's Stilt-House with staggered weathered cypress planks, mossy base & shingle roof."""
        deck_piv = Entity(parent=self._static_parent(stx, stz, emissive=False), position=(stx, fen_by, stz))
        shack_piv = Entity(
            parent=self._static_parent(stx, stz, emissive=False),
            position=(stx, fen_by + 0.18, stz),
            rotation_z=1.5,
        )
        shack_piv_u = Entity(
            parent=self._static_parent(stx, stz, emissive=True),
            position=(stx, fen_by + 0.18, stz),
            rotation_z=1.5,
        )

        piling_rgb = (58, 42, 28)
        joist_rgb = (44, 32, 22)
        deck_shades = ((76, 58, 42), (86, 66, 48), (66, 50, 34), (70, 60, 42))
        moss_stone = (68, 76, 62)
        moss_mortar = (42, 46, 38)
        timber_dark = (58, 40, 26)
        timber_trim = (92, 68, 46)
        plank_wall = (86, 64, 46)
        plank_shadow = (50, 36, 24)
        shutter_moss = (52, 78, 48)
        iron_col = (44, 46, 52)
        brass_col = (196, 158, 66)
        lan_glow = (255, 214, 96)

        # 1. Swamp pilings & staggered weathered stilt-porch deck (4.84u x 4.64u, x in [-2.42, +2.42], z in [-2.32, +2.32])
        for sx_p in (-2.05, 0.0, 2.05):
            for sz_p in (-1.95, 1.95):
                self._box((sx_p, -0.80, sz_p), (0.28, 1.32, 0.28), piling_rgb, parent=deck_piv)
        self._box((0.0, -0.075, 0.0), (4.84, 0.11, 4.64), joist_rgb, parent=deck_piv)
        n_dc, n_db = 8, 3
        z0_d, z1_d = -2.28, 2.28
        x0_d, x1_d = -2.38, 2.38
        dz_p = (z1_d - z0_d) / float(n_dc)
        for r in range(n_dc):
            zc = z0_d + (r + 0.5) * dz_p
            is_odd = (r % 2 == 1)
            wts = ([0.5, 1.0, 1.0, 0.5] if is_odd else [1.0, 1.0, 1.0])
            dx_p = (x1_d - x0_d) / float(n_db)
            x_cur = x0_d
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                seg_x = wt * dx_p
                xc = x_cur + 0.5 * seg_x
                x_cur += seg_x
                sh_i = (19 + r * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                prev_sh = sh_i
                proud = ((r * 3 + c_i * 5) % 4 == 1)
                yb = -0.024 if proud else -0.016
                yt = 0.068 if proud else 0.054
                self._box((xc, 0.5 * (yb + yt), zc), (max(0.12, seg_x - 0.024), yt - yb, dz_p - 0.028), deck_shades[sh_i], parent=deck_piv)

        # 2. Leaning Cabin Mossy-Stone Sill Plinth (y_local in [0.00, 0.44]) & Staggered Weathered Cypress-Plank Walls (y_local in [0.45, 2.85])
        hx_s, hz_s = 2.18, 2.08
        hx_f, hz_f = 2.23, 2.13
        self._box((0.0, 0.22, 0.0), (hx_f * 2.0, 0.44, hz_f * 2.0), moss_mortar, parent=shack_piv)
        fq_long, fq_short, fq_gap = 0.26, 0.16, 0.024
        for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                shack_piv, cx_q=sx_s * hx_f, cz_q=sz_s * hz_f, sx_s=sx_s, sz_s=sz_s,
                y0=0.03, y1=0.41, n_rows=2, shades=((76, 86, 68), (58, 66, 52)), seed_tag=60 + q_i,
                arm_long=fq_long, arm_short=fq_short, proud=0.034, gap_y=fq_gap,
            )
        for z_idx, sz_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                shack_piv, axis="z", wall_plane=sz_s * hz_f, out_s=sz_s, u0=-hx_f, u1=hx_f, y0=0.03, y1=0.41,
                n_rows=2, n_cols=5, base_rgb=moss_stone, seed_tag=64 + z_idx,
                gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.016, d_out_boss=0.026,
                inset_l_even=fq_long + fq_gap, inset_l_odd=fq_short + fq_gap,
                inset_r_even=fq_long + fq_gap, inset_r_odd=fq_short + fq_gap, tone_spread=9,
            )
        self._add_staggered_wall_panel(
            shack_piv, axis="x", wall_plane=hx_f, out_s=1.0, u0=-hz_f, u1=hz_f, y0=0.03, y1=0.41,
            n_rows=2, n_cols=5, base_rgb=moss_stone, seed_tag=66,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.016, d_out_boss=0.026,
            inset_l_even=fq_short + fq_gap, inset_l_odd=fq_long + fq_gap,
            inset_r_even=fq_short + fq_gap, inset_r_odd=fq_long + fq_gap, tone_spread=9,
        )
        # West (-X) sill split around doorway threshold (z in [0.06, 1.24])
        self._add_staggered_wall_panel(
            shack_piv, axis="x", wall_plane=-hx_f, out_s=-1.0, u0=-hz_f, u1=0.04, y0=0.03, y1=0.41,
            n_rows=2, n_cols=2, base_rgb=moss_stone, seed_tag=67,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.016, d_out_boss=0.026,
            inset_l_even=fq_short + fq_gap, inset_l_odd=fq_long + fq_gap, tone_spread=9,
        )
        self._add_staggered_wall_panel(
            shack_piv, axis="x", wall_plane=-hx_f, out_s=-1.0, u0=1.26, u1=hz_f, y0=0.03, y1=0.41,
            n_rows=2, n_cols=1, base_rgb=moss_stone, seed_tag=68,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.016, d_out_boss=0.026,
            inset_r_even=fq_short + fq_gap, inset_r_odd=fq_long + fq_gap, tone_spread=9,
        )

        # Recessed dark tarred-timber wall core + single-box proud corner posts & mid-wall studs
        self._box((0.0, 1.65, 0.0), (hx_s * 2.0, 2.40, hz_s * 2.0), plank_shadow, parent=shack_piv)
        for sx_s in (-1.0, 1.0):
            for sz_s in (-1.0, 1.0):
                self._box((sx_s * (hx_s - 0.03), 1.65, sz_s * (hz_s - 0.03)), (0.17, 2.38, 0.17), timber_dark, parent=shack_piv)
        for sz_s in (-1.0, 1.0):
            self._box((0.0, 1.65, sz_s * (hz_s + 0.008)), (0.15, 2.38, 0.094), timber_dark, parent=shack_piv)
        self._box((hx_s + 0.008, 1.65, 0.0), (0.094, 2.38, 0.15), timber_dark, parent=shack_piv)
        self._box((0.0, 2.93, 0.0), (4.54, 0.16, 4.34), timber_dark, parent=shack_piv)

        # Staggered horizontal weathered cypress-plank courses across all 4 walls
        for z_idx, sz_s in enumerate((-1.0, 1.0)):
            for b_i, (bu0, bu1) in enumerate(((-hx_s + 0.145, -0.10), (0.10, hx_s - 0.145))):
                self._add_staggered_wall_panel(
                    shack_piv, axis="z", wall_plane=sz_s * hz_s, out_s=sz_s, u0=bu0, u1=bu1, y0=0.48, y1=2.82,
                    n_rows=7, n_cols=2, base_rgb=plank_wall, seed_tag=70 + z_idx * 2 + b_i,
                    gap_u=0.020, gap_y=0.022, d_out_std=0.018, d_out_boss=0.030, tone_spread=11,
                )
        for b_i, (bu0, bu1) in enumerate(((-hz_s + 0.145, -0.10), (0.10, hz_s - 0.145))):
            self._add_staggered_wall_panel(
                shack_piv, axis="x", wall_plane=hx_s, out_s=1.0, u0=bu0, u1=bu1, y0=0.48, y1=2.82,
                n_rows=7, n_cols=2, base_rgb=plank_wall, seed_tag=74 + b_i,
                gap_u=0.020, gap_y=0.022, d_out_std=0.018, d_out_boss=0.030, tone_spread=11,
            )
        # West (-X) front wall planks flanking & topping the entrance doorway (z in [0.08, 1.22], y_top = 2.12)
        self._add_staggered_wall_panel(
            shack_piv, axis="x", wall_plane=-hx_s, out_s=-1.0, u0=-hz_s + 0.145, u1=0.04, y0=0.48, y1=2.82,
            n_rows=7, n_cols=2, base_rgb=plank_wall, seed_tag=76,
            gap_u=0.020, gap_y=0.022, d_out_std=0.018, d_out_boss=0.030, tone_spread=11,
        )
        self._add_staggered_wall_panel(
            shack_piv, axis="x", wall_plane=-hx_s, out_s=-1.0, u0=1.26, u1=hz_s - 0.145, y0=0.48, y1=2.82,
            n_rows=7, n_cols=1, base_rgb=plank_wall, seed_tag=77,
            gap_u=0.020, gap_y=0.022, d_out_std=0.018, d_out_boss=0.030, tone_spread=11,
        )
        self._add_staggered_wall_panel(
            shack_piv, axis="x", wall_plane=-hx_s, out_s=-1.0, u0=0.08, u1=1.22, y0=2.20, y1=2.82,
            n_rows=2, n_cols=2, base_rgb=plank_wall, seed_tag=78,
            gap_u=0.020, gap_y=0.022, d_out_std=0.018, d_out_boss=0.030, tone_spread=11,
        )

        # Framed timber door, multi-pane leaded windows & Old Wick's hanging brass porch lantern
        x_d = -hx_s - 0.082
        self._box((x_d, 1.08, 0.65), (0.072, 1.98, 1.12), timber_dark, parent=shack_piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=shack_piv),
            axis="x", u_c=0.65, y_c=1.06, n_ref=x_d - 0.036, out_s=-1.0,
            door_w=0.94, door_h=1.84, wood_rgb=(74, 52, 36), batten_rgb=(48, 34, 22),
            iron_rgb=iron_col, hardware_rgb=brass_col, hinge_side=1.0, seed_tag=51,
        )
        self._box((-hx_s - 0.24, 2.28, 0.65), (0.34, 0.07, 0.07), iron_col, parent=shack_piv)
        self._box((-hx_s - 0.38, 2.02, 0.65), (0.28, 0.36, 0.28), lan_glow, parent=shack_piv_u, emissive=True)

        self._add_leaded_window(
            shack_piv, shack_piv_u, axis="x", u_pos=-0.98, wy_pos=1.60,
            wall_plane=-hx_s - 0.042, dir_n=-1.0, w_w=0.78, w_h=0.72, shutters=True,
            casing_rgb=timber_dark, trim_rgb=timber_trim, shutter_rgb=shutter_moss,
        )
        self._add_leaded_window(
            shack_piv, shack_piv_u, axis="z", u_pos=-1.02, wy_pos=1.60,
            wall_plane=-hz_s - 0.042, dir_n=-1.0, w_w=0.82, w_h=0.72, shutters=True,
            casing_rgb=timber_dark, trim_rgb=timber_trim, shutter_rgb=shutter_moss,
        )
        self._add_leaded_window(
            shack_piv, shack_piv_u, axis="z", u_pos=1.02, wy_pos=1.60,
            wall_plane=hz_s + 0.042, dir_n=1.0, w_w=0.78, w_h=0.70, shutters=True,
            casing_rgb=timber_dark, trim_rgb=timber_trim, shutter_rgb=shutter_moss,
        )

        # 3. Staggered Mossy Shingle Gable Roof (Z-axis ridge), Stepped Plank Gables & Stone Chimney
        tan34 = math.tan(math.radians(34.0))
        self._add_staggered_gable_roof(
            shack_piv,
            cx=0.0,
            cz=0.0,
            y_plate=2.93,
            ridge_axis="z",
            span=4.58,
            wall_perp=4.36,
            pitch_deg=34.0,
            roof_rgb=(58, 92, 54),
            timber_rgb=timber_dark,
            stone_base_rgb=(74, 78, 74),
            stone_cap_rgb=(96, 100, 96),
            num_courses=5,
            num_cols=6,
            seed_tag=63,
            catches_snow=False,  # the fen stays snowless
        )
        gy0 = 3.02
        gy1 = 2.93 + 0.14 * 4.36 * tan34
        gy2 = 2.93 + 0.27 * 4.36 * tan34
        gy3 = 2.93 + 0.38 * 4.36 * tan34
        for g_idx, dir_gz in enumerate((-1.0, 1.0)):
            gz_c = dir_gz * (hz_s - 0.08)
            for t_i, (ty0, ty1, t_w, t_cols) in enumerate((
                (gy0, gy1, 4.36 * 0.70, 3),
                (gy1 + 0.008, gy2, 4.36 * 0.44, 2),
                (gy2 + 0.008, gy3, 4.36 * 0.20, 1),
            )):
                self._box((0.0, 0.5 * (ty0 + ty1), gz_c), (t_w, ty1 - ty0, 0.16), plank_shadow, parent=shack_piv)
                self._add_staggered_wall_panel(
                    shack_piv, axis="z", wall_plane=dir_gz * hz_s, out_s=dir_gz,
                    u0=-0.5 * t_w + 0.03, u1=0.5 * t_w - 0.03, y0=ty0 + 0.02, y1=ty1 - 0.02,
                    n_rows=1, n_cols=t_cols, base_rgb=plank_wall, seed_tag=80 + g_idx * 3 + t_i,
                    gap_u=0.020, gap_y=0.016, d_out_std=0.016, d_out_boss=0.024, tone_spread=10,
                )
        self._add_stepped_roof_chimney(
            shack_piv,
            ch_x=1.08,
            ch_z=-1.08,
            y_bot=3.16,
            y_base_top=3.92,
            shaft_h=0.98,
            base_w=0.90,
            stone_base_rgb=(84, 88, 92),
            stone_shaft_rgb=(66, 70, 76),
            stone_cap_rgb=(108, 112, 116),
            pot_rgb=(142, 76, 54),
            twin_pots=False,
        )

        # Weathered wooden rowboat moored in the bog water beside the stilt-house
        self._box((stx - 1.2, WATER_LEVEL_FEN + 0.08, stz + 3.6), (2.40, 0.30, 1.15), (96, 68, 44), rot_y=18)
        self._box((stx - 1.2, WATER_LEVEL_FEN + 0.27, stz + 3.6), (1.88, 0.08, 0.82), (68, 48, 32), rot_y=18)

    def _add_sunken_bell_shrine_exterior(self, bs_x: float, bs_z: float) -> None:
        """Build the half-submerged, leaning Romanesque Sunken Bell-Shrine with staggered damp ashlar & corner quoins."""
        bs_y = WATER_LEVEL_FEN - 0.65
        bs_piv = Entity(
            parent=self._static_parent(bs_x, bs_z, emissive=False),
            position=(bs_x, bs_y, bs_z),
            rotation=(4.5, 8.0, 6.8),
        )
        bs_piv_u = Entity(
            parent=self._static_parent(bs_x, bs_z, emissive=True),
            position=(bs_x, bs_y, bs_z),
            rotation=(4.5, 8.0, 6.8),
        )
        bs_wet = (40, 48, 38)
        bs_wet_mortar = (24, 30, 22)
        bs_stone_dk = (74, 72, 64)
        bs_stone_mid = (102, 98, 86)
        bs_stone_lt = (124, 118, 102)
        bs_mortar = (52, 50, 44)
        bs_void = (18, 22, 20)
        bs_moss = (44, 68, 42)
        iron_rust = (42, 44, 48)

        # 1. Submerged Algae-Stained Foundation Plinth (y in [-0.05, 2.35], hx = hz = 1.925)
        hx_b = 1.925
        self._box((0.0, 1.15, 0.0), (hx_b * 2.0, 2.40, hx_b * 2.0), bs_wet_mortar, parent=bs_piv)
        bq_long, bq_short, bq_gap = 0.32, 0.20, 0.028
        for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                bs_piv, cx_q=sx_s * hx_b, cz_q=sz_s * hx_b, sx_s=sx_s, sz_s=sz_s,
                y0=0.14, y1=2.28, n_rows=4, shades=((48, 58, 44), (34, 42, 32)), seed_tag=110 + q_i,
                arm_long=bq_long, arm_short=bq_short, proud=0.042, gap_y=bq_gap,
            )
        # North (+Z) full submerged ashlar panel; South (-Z) split cleanly around flooded teal portal (x in [-0.96, +0.96])
        self._add_staggered_wall_panel(
            bs_piv, axis="z", wall_plane=hx_b, out_s=1.0, u0=-hx_b, u1=hx_b, y0=0.14, y1=2.28,
            n_rows=4, n_cols=4, base_rgb=bs_wet, seed_tag=115,
            gap_u=bq_gap, gap_y=bq_gap, d_out_std=0.020, d_out_boss=0.032,
            inset_l_even=bq_long + bq_gap, inset_l_odd=bq_short + bq_gap,
            inset_r_even=bq_long + bq_gap, inset_r_odd=bq_short + bq_gap, tone_spread=8,
        )
        self._add_staggered_wall_panel(
            bs_piv, axis="z", wall_plane=-hx_b, out_s=-1.0, u0=-hx_b, u1=-0.98, y0=0.14, y1=2.28,
            n_rows=4, n_cols=1, base_rgb=bs_wet, seed_tag=116,
            gap_u=bq_gap, gap_y=bq_gap, d_out_std=0.020, d_out_boss=0.032,
            inset_l_even=bq_long + bq_gap, inset_l_odd=bq_short + bq_gap, tone_spread=8,
        )
        self._add_staggered_wall_panel(
            bs_piv, axis="z", wall_plane=-hx_b, out_s=-1.0, u0=0.98, u1=hx_b, y0=0.14, y1=2.28,
            n_rows=4, n_cols=1, base_rgb=bs_wet, seed_tag=117,
            gap_u=bq_gap, gap_y=bq_gap, d_out_std=0.020, d_out_boss=0.032,
            inset_r_even=bq_long + bq_gap, inset_r_odd=bq_short + bq_gap, tone_spread=8,
        )
        self._box((0.0, 2.41, 0.0), (4.00, 0.12, 4.00), bs_stone_dk, parent=bs_piv)

        # 2. Main Tall Romanesque Bell-Tower Shaft (y in [2.47, 8.54], hx_t = 1.82) with Quoins & Staggered Damp Ashlar
        hx_t = 1.82
        self._box((0.0, 5.505, 0.0), (hx_t * 2.0, 6.07, hx_t * 2.0), bs_mortar, parent=bs_piv)
        tq_long, tq_short, tq_gap = 0.34, 0.21, 0.030
        for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                bs_piv, cx_q=sx_s * hx_t, cz_q=sz_s * hx_t, sx_s=sx_s, sz_s=sz_s,
                y0=2.52, y1=8.49, n_rows=10, shades=(bs_stone_lt, bs_stone_dk), seed_tag=120 + q_i,
                arm_long=tq_long, arm_short=tq_short, proud=0.048, gap_y=tq_gap,
            )
        for z_idx, sz_s in enumerate((-1.0, 1.0)):
            y_start_z = 3.42 if sz_s < 0 else 2.52
            rows_z = 8 if sz_s < 0 else 10
            if sz_s < 0:
                for p_i, (u0_s, u1_s, in_l_e, in_l_o, in_r_e, in_r_o) in enumerate((
                    (-hx_t, -0.98, tq_long + tq_gap, tq_short + tq_gap, 0.0, 0.0),
                    (0.98, hx_t, 0.0, 0.0, tq_long + tq_gap, tq_short + tq_gap),
                )):
                    self._add_staggered_wall_panel(
                        bs_piv, axis="z", wall_plane=-hx_t, out_s=-1.0, u0=u0_s, u1=u1_s, y0=2.52, y1=3.39,
                        n_rows=2, n_cols=1, base_rgb=bs_stone_mid, seed_tag=124 + p_i,
                        gap_u=tq_gap, gap_y=tq_gap, d_out_std=0.024, d_out_boss=0.036,
                        inset_l_even=in_l_e, inset_l_odd=in_l_o, inset_r_even=in_r_e, inset_r_odd=in_r_o, tone_spread=13,
                    )
            self._add_staggered_wall_panel(
                bs_piv, axis="z", wall_plane=sz_s * hx_t, out_s=sz_s, u0=-hx_t, u1=hx_t, y0=y_start_z, y1=8.49,
                n_rows=rows_z, n_cols=4, base_rgb=bs_stone_mid, seed_tag=126 + z_idx,
                gap_u=tq_gap, gap_y=tq_gap, d_out_std=0.024, d_out_boss=0.036,
                inset_l_even=tq_long + tq_gap, inset_l_odd=tq_short + tq_gap,
                inset_r_even=tq_long + tq_gap, inset_r_odd=tq_short + tq_gap, tone_spread=13,
            )
        # West (-X) & East (+X) upper shaft ashlar above the crumbling side nave ruins (y in [3.72, 8.49])
        for x_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                bs_piv, axis="x", wall_plane=sx_s * hx_t, out_s=sx_s, u0=-hx_t, u1=hx_t, y0=3.72, y1=8.49,
                n_rows=8, n_cols=4, base_rgb=bs_stone_mid, seed_tag=128 + x_idx,
                gap_u=tq_gap, gap_y=tq_gap, d_out_std=0.024, d_out_boss=0.036,
                inset_l_even=tq_short + tq_gap, inset_l_odd=tq_long + tq_gap,
                inset_r_even=tq_short + tq_gap, inset_r_odd=tq_long + tq_gap, tone_spread=13,
            )
        self._box((0.0, 8.75, 0.0), (4.00, 0.42, 4.00), bs_stone_lt, parent=bs_piv)

        # Stacked Romanesque belfry arch surrounds & deep dark voids stepped cleanly proud of tower ashlar
        for wy, wh in ((5.40, 1.25), (7.35, 1.75)):
            for sz_s in (-1.0, 1.0):
                self._box((0.0, wy, sz_s * (hx_t + 0.080)), (1.24, wh + 0.18, 0.072), bs_stone_lt, parent=bs_piv)
                self._box((0.0, wy, sz_s * (hx_t + 0.136)), (1.02, wh, 0.028), bs_void, parent=bs_piv)
            for sx_s in (-1.0, 1.0):
                self._box((sx_s * (hx_t + 0.080), wy, 0.0), (0.072, wh + 0.18, 1.24), bs_stone_lt, parent=bs_piv)
                self._box((sx_s * (hx_t + 0.136), wy, 0.0), (0.028, wh, 1.02), bs_void, parent=bs_piv)

        # 3. Pointed Stepped Pyramidal Stone Spire (with staggered stone courses) + Crooked Rusted Iron Finial
        spire_tiers = (
            (9.45, 3.24, 0.98, 2, 3),
            (10.45, 2.44, 0.98, 2, 2),
            (11.40, 1.64, 0.90, 2, 2),
            (12.24, 0.92, 0.76, 0, 0),
            (12.88, 0.44, 0.50, 0, 0),
        )
        for t_i, (sy, sw, sh, s_rows, s_cols) in enumerate(spire_tiers):
            self._box((0.0, sy, 0.0), (sw, sh, sw), bs_mortar if s_rows > 0 else bs_stone_dk, parent=bs_piv)
            if s_rows > 0:
                hs_p = sw * 0.5
                for d_i, dir_s in enumerate((-1.0, 1.0)):
                    self._add_staggered_wall_panel(
                        bs_piv, axis="z", wall_plane=dir_s * hs_p, out_s=dir_s,
                        u0=-hs_p + 0.05, u1=hs_p - 0.05, y0=sy - sh * 0.5 + 0.03, y1=sy + sh * 0.5 - 0.03,
                        n_rows=s_rows, n_cols=s_cols, base_rgb=bs_stone_dk, seed_tag=132 + t_i * 4 + d_i,
                        gap_u=0.024, gap_y=0.022, d_out_std=0.016, d_out_boss=0.026, tone_spread=10,
                    )
                    self._add_staggered_wall_panel(
                        bs_piv, axis="x", wall_plane=dir_s * hs_p, out_s=dir_s,
                        u0=-hs_p + 0.05, u1=hs_p - 0.05, y0=sy - sh * 0.5 + 0.03, y1=sy + sh * 0.5 - 0.03,
                        n_rows=s_rows, n_cols=s_cols, base_rgb=bs_stone_dk, seed_tag=134 + t_i * 4 + d_i,
                        gap_u=0.024, gap_y=0.022, d_out_std=0.016, d_out_boss=0.026, tone_spread=10,
                    )
        self._box((0.0, 13.55, 0.0), (0.12, 0.95, 0.12), iron_rust, rot_z=-12, parent=bs_piv)
        self._box((0.0, 13.78, 0.0), (0.58, 0.10, 0.10), iron_rust, rot_z=-12, parent=bs_piv)

        # 4. Crumbling Half-Submerged West Flooded Nave Arch & East Moss-Choked Nave Ruin Wall (with staggered ashlar)
        self._box((-3.82, 1.40, 0.20), (1.10, 2.80, 2.76), bs_wet_mortar, parent=bs_piv)
        for z_idx, dir_z in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                bs_piv, axis="z", wall_plane=0.20 + dir_z * 1.38, out_s=dir_z, u0=-4.32, u1=-3.32, y0=0.20, y1=2.74,
                n_rows=4, n_cols=2, base_rgb=bs_wet, seed_tag=146 + z_idx,
                gap_u=0.026, gap_y=0.026, d_out_std=0.018, d_out_boss=0.028, tone_spread=9,
            )
        self._box((-2.88, 3.22, 0.20), (2.02, 0.84, 2.56), bs_mortar, parent=bs_piv)
        for z_idx, dir_z in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                bs_piv, axis="z", wall_plane=0.20 + dir_z * 1.28, out_s=dir_z, u0=-3.84, u1=-1.94, y0=2.84, y1=3.60,
                n_rows=2, n_cols=3, base_rgb=bs_stone_dk, seed_tag=148 + z_idx,
                gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028, tone_spread=11,
            )
        self._box((-2.62, 1.54, 0.20), (1.36, 2.30, 2.66), bs_void, parent=bs_piv)

        self._box((3.22, 1.32, 0.40), (2.48, 2.44, 2.84), bs_mortar, parent=bs_piv)
        for z_idx, dir_z in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                bs_piv, axis="z", wall_plane=0.40 + dir_z * 1.42, out_s=dir_z, u0=2.04, u1=4.40, y0=0.24, y1=2.48,
                n_rows=4, n_cols=3, base_rgb=bs_stone_dk, seed_tag=150 + z_idx,
                gap_u=0.026, gap_y=0.026, d_out_std=0.018, d_out_boss=0.028, tone_spread=11,
            )
        self._add_staggered_wall_panel(
            bs_piv, axis="x", wall_plane=4.46, out_s=1.0, u0=-0.96, u1=1.76, y0=0.24, y1=2.48,
            n_rows=4, n_cols=3, base_rgb=bs_stone_dk, seed_tag=152,
            gap_u=0.026, gap_y=0.026, d_out_std=0.018, d_out_boss=0.028, tone_spread=11,
        )
        self._box((3.36, 2.66, 0.40), (2.20, 0.24, 2.52), bs_moss, parent=bs_piv)

        # Creeping dark moss clinging proudly outside the lower ashlar relief
        self._box((-1.32, 2.96, -hx_t - 0.068), (0.56, 1.84, 0.056), bs_moss, parent=bs_piv)
        self._box((1.32, 3.16, -hx_t - 0.068), (0.56, 2.04, 0.056), bs_moss, parent=bs_piv)
        self._box((-hx_t - 0.068, 4.35, 1.15), (0.056, 1.64, 0.62), bs_moss, parent=bs_piv)

        # Shadowed black-gray stone doorway facing the wooden boardwalk pier + dim amber hanging lantern
        self._box((0.0, 1.82, -hx_b - 0.082), (1.84, 2.90, 0.072), (34, 36, 40), emissive=True, parent=bs_piv_u)
        self._box((0.0, 1.74, -hx_b - 0.138), (1.24, 2.24, 0.028), (14, 15, 18), emissive=True, parent=bs_piv_u)
        self._box((1.35, 2.65, -hx_b - 0.26), (0.28, 0.36, 0.28), (236, 178, 72), emissive=True, parent=bs_piv_u)

    def _add_forsaken_chapel_exterior(self, cx: float, cz: float) -> None:
        """Build the Forsaken Chapel in Dark Forest via the shared exterior builder."""
        cy = float(sample_terrain_height(cx, cz))
        piv = Entity(parent=self._static_parent(cx, cz, emissive=False), position=(cx, cy, cz))
        piv_u = Entity(parent=self._static_parent(cx, cz, emissive=True), position=(cx, cy, cz))
        emit_forsaken_chapel_exterior(self._make_exterior_emitter(piv, piv_u))

    def _add_valor_exterior(self, cx: float, cz: float) -> None:
        """Build Valor, the lone sun-gilded Gothic spire nestled in the Alpine Peaks crevice."""
        cy = float(sample_terrain_height(cx, cz))
        piv = Entity(
            parent=self._static_parent(cx, cz, emissive=False),
            position=(cx, cy, cz),
            rotation_y=VALOR_EXTERIOR_ROT,
        )
        piv_u = Entity(
            parent=self._static_parent(cx, cz, emissive=True),
            position=(cx, cy, cz),
            rotation_y=VALOR_EXTERIOR_ROT,
        )
        emit_valor_exterior(self._make_exterior_emitter(piv, piv_u))

    def _add_staggered_gable_roof(
        self,
        piv: Entity,
        *,
        cx: float,
        cz: float,
        y_plate: float,
        ridge_axis: str,
        span: float,
        wall_perp: float,
        pitch_deg: float,
        roof_rgb: tuple[int, int, int],
        timber_rgb: tuple[int, int, int],
        stone_base_rgb: tuple[int, int, int],
        stone_cap_rgb: tuple[int, int, int],
        num_courses: int = 5,
        num_cols: int = 7,
        seed_tag: int = 0,
        catches_snow: bool = True,
    ) -> float:
        """Build a pitched running-bond staggered block-tile roof with dark sub-deck, ridge beam & stone peak copings."""
        def _tint(dr: int, dg: int, db: int) -> tuple[int, int, int]:
            return (
                max(18, min(245, roof_rgb[0] + dr)),
                max(18, min(245, roof_rgb[1] + dg)),
                max(18, min(245, roof_rgb[2] + db)),
            )

        shades = (
            roof_rgb,
            _tint(15, 14, 11),
            _tint(-13, -12, -10),
            _tint(7, 6, 3),
        )
        rad = math.radians(pitch_deg)
        sin_p, cos_p, tan_p = math.sin(rad), math.cos(rad), math.tan(rad)
        y_mid = y_plate + 0.24 * wall_perp * tan_p

        def _emit_slope_box(
            u_c: float,
            s_c: float,
            n_c: float,
            u_len: float,
            s_len: float,
            n_thick: float,
            col_rgb: tuple[int, int, int],
            side: float,
        ) -> None:
            perp_c = side * (0.26 * wall_perp + s_c * cos_p + n_c * sin_p)
            y_c = y_mid - s_c * sin_p + n_c * cos_p
            if ridge_axis == "x":
                self._box(
                    (cx + u_c, y_c, cz + perp_c),
                    (u_len, n_thick, s_len),
                    col_rgb,
                    rot_x=side * pitch_deg,
                    parent=piv,
                    catches_snow=catches_snow,
                )
            else:
                self._box(
                    (cx + perp_c, y_c, cz + u_c),
                    (s_len, n_thick, u_len),
                    col_rgb,
                    rot_z=side * pitch_deg,
                    parent=piv,
                    catches_snow=catches_snow,
                )

        s_top = -0.295 * wall_perp
        s_bot = 0.365 * wall_perp
        overlap_s = 0.055
        step_s = (s_bot - s_top - overlap_s) / num_courses
        tile_s_len = step_s + overlap_s
        gap_u = 0.024

        for side in (-1.0, 1.0):
            # Solid dark-timber underlayment deck (inset cleanly from gable edges so seams read as dark shadow grooves)
            _emit_slope_box(
                0.0,
                0.0325 * wall_perp,
                -0.020,
                span - 0.12,
                0.635 * wall_perp,
                0.140,
                timber_rgb,
                side,
            )
            for r in range(num_courses):
                tier = num_courses - 1 - r
                s_c = s_top + r * step_s + 0.5 * tile_s_len
                # Step both bottom (embedded in deck) and top (+0.026u shingle lip per course) so overlapping rows never co-plane
                n_bot = 0.004 + tier * 0.010
                n_top = 0.130 + tier * 0.026
                is_odd = (r % 2 == 1)
                row_span = span - (0.032 if is_odd else 0.0)
                weights = ([0.5] + [1.0] * (num_cols - 1) + [0.5]) if is_odd else ([1.0] * num_cols)
                pitch_u = row_span / float(num_cols)
                u_cur = -0.5 * row_span
                prev_sh = -1
                for c_idx, w_col in enumerate(weights):
                    seg_w = w_col * pitch_u
                    tile_u = max(0.09, seg_w - gap_u)
                    u_c = u_cur + 0.5 * seg_w
                    u_cur += seg_w
                    sh_idx = (seed_tag * 13 + (0 if side < 0 else 5) + r * 7 + c_idx * 11) % 4
                    if c_idx > 0 and sh_idx == prev_sh:
                        sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                    prev_sh = sh_idx
                    _emit_slope_box(
                        u_c,
                        s_c,
                        0.5 * (n_bot + n_top),
                        tile_u,
                        tile_s_len,
                        n_top - n_bot,
                        shades[sh_idx],
                        side,
                    )

        # Timber ridge beam + raised cut-stone gable-peak coping finials at both ends of the ridge
        ridge_y = y_mid + 0.26 * wall_perp * tan_p + 0.13
        if ridge_axis == "x":
            self._box((cx, ridge_y, cz), (span + 0.08, 0.24, 0.30), timber_rgb, parent=piv)
            for dir_u in (-1.0, 1.0):
                uf = cx + dir_u * (span * 0.5 - 0.15)
                self._box((uf, ridge_y + 0.08, cz), (0.26, 0.32, 0.36), stone_base_rgb, parent=piv)
                self._box((uf, ridge_y + 0.28, cz), (0.32, 0.08, 0.42), stone_cap_rgb, parent=piv)
        else:
            self._box((cx, ridge_y, cz), (0.30, 0.24, span + 0.08), timber_rgb, parent=piv)
            for dir_u in (-1.0, 1.0):
                uf = cz + dir_u * (span * 0.5 - 0.15)
                self._box((cx, ridge_y + 0.08, uf), (0.36, 0.32, 0.26), stone_base_rgb, parent=piv)
                self._box((cx, ridge_y + 0.28, uf), (0.42, 0.08, 0.32), stone_cap_rgb, parent=piv)
        return ridge_y

    def _add_stepped_roof_chimney(
        self,
        piv: Entity,
        *,
        ch_x: float,
        ch_z: float,
        y_bot: float,
        y_base_top: float,
        shaft_h: float,
        base_w: float,
        stone_base_rgb: tuple[int, int, int],
        stone_shaft_rgb: tuple[int, int, int],
        stone_cap_rgb: tuple[int, int, int],
        pot_rgb: tuple[int, int, int] = (176, 86, 58),
        twin_pots: bool = True,
    ) -> None:
        """Build a stone chimney with a flared stepped roof-flashing base, ashlar band, corbelled crown & terracotta pot(s)."""
        # 1. Stepped stone roof-saddle base & apron collar straddling the sloped tiles
        self._box((ch_x, 0.5 * (y_bot + y_base_top), ch_z), (base_w, y_base_top - y_bot, base_w), stone_base_rgb, parent=piv)
        self._box((ch_x, y_base_top + 0.075, ch_z), (base_w - 0.12, 0.15, base_w - 0.12), stone_cap_rgb, parent=piv)

        # 2. Main stone chimney stack + proud mid-height masonry band
        y_s0 = y_base_top + 0.15
        y_s1 = y_s0 + shaft_h
        self._box((ch_x, 0.5 * (y_s0 + y_s1), ch_z), (base_w - 0.26, shaft_h, base_w - 0.26), stone_shaft_rgb, parent=piv)
        self._box((ch_x, y_s0 + shaft_h * 0.54, ch_z), (base_w - 0.20, 0.11, base_w - 0.20), stone_base_rgb, parent=piv)

        # 3. Corbelled stone crown & recessed dark flue cap
        self._box((ch_x, y_s1 + 0.055, ch_z), (base_w - 0.16, 0.11, base_w - 0.16), stone_base_rgb, parent=piv)
        self._box((ch_x, y_s1 + 0.175, ch_z), (base_w - 0.04, 0.13, base_w - 0.04), stone_cap_rgb, parent=piv)
        self._box((ch_x, y_s1 + 0.270, ch_z), (base_w - 0.34, 0.06, base_w - 0.34), stone_shaft_rgb, parent=piv)

        # 4. Flanged terracotta chimney pot(s)
        pot_rim = (min(245, pot_rgb[0] + 20), min(245, pot_rgb[1] + 16), min(245, pot_rgb[2] + 12))
        y_p0 = y_s1 + 0.30
        if twin_pots:
            for dx_p in (-0.18, 0.18):
                self._box((ch_x + dx_p, y_p0 + 0.15, ch_z), (0.20, 0.30, 0.20), pot_rgb, parent=piv)
                self._box((ch_x + dx_p, y_p0 + 0.33, ch_z), (0.25, 0.06, 0.25), pot_rim, parent=piv)
        else:
            self._box((ch_x, y_p0 + 0.14, ch_z), (0.26, 0.28, 0.22), pot_rgb, parent=piv)
            self._box((ch_x, y_p0 + 0.31, ch_z), (0.32, 0.06, 0.28), pot_rim, parent=piv)

    def _add_staggered_plank_deck(
        self,
        piv: Entity,
        *,
        x0: float,
        x1: float,
        z0: float,
        z1: float,
        y_base: float,
        n_strips_x: int,
        n_boards_z: int,
        base_rgb: tuple[int, int, int],
        seed_tag: int = 0,
        gap_x: float = 0.022,
        gap_z: float = 0.024,
        d_out_std: float = 0.024,
        d_out_boss: float = 0.040,
        tone_spread: int = 13,
    ) -> None:
        """Emit running-bond staggered horizontal timber planks proud of a recessed dark sub-deck."""
        if n_strips_x <= 0 or n_boards_z <= 0 or (x1 - x0) <= gap_x or (z1 - z0) <= gap_z:
            return

        def _shift(d: int) -> tuple[int, int, int]:
            return (
                max(16, min(248, base_rgb[0] + d)),
                max(16, min(248, base_rgb[1] + int(round(d * 0.90)))),
                max(16, min(248, base_rgb[2] + int(round(d * 0.80)))),
            )

        shades = (
            base_rgb,
            _shift(tone_spread),
            _shift(-tone_spread),
            _shift(max(4, tone_spread // 2)),
        )
        strip_w = (x1 - x0) / float(n_strips_x)
        board_l = (z1 - z0) / float(n_boards_z)
        d_in = 0.010
        for sx_i in range(n_strips_x):
            xc = x0 + (sx_i + 0.5) * strip_w
            is_odd = (sx_i % 2 == 1) and n_boards_z > 1
            wts = ([0.5] + [1.0] * (n_boards_z - 1) + [0.5]) if is_odd else ([1.0] * n_boards_z)
            z_cur = z0
            prev_sh = -1
            for bz_i, wt in enumerate(wts):
                seg_l = wt * board_l
                zc = z_cur + 0.5 * seg_l
                z_cur += seg_l
                sh_i = (seed_tag * 13 + sx_i * 7 + bz_i * 11) % 4
                if bz_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((sx_i + bz_i) % 2)) % 4
                prev_sh = sh_i
                bossed = ((seed_tag * 5 + sx_i * 3 + bz_i * 7) % 4 == 1)
                d_out = d_out_boss if bossed else d_out_std
                thick = d_in + d_out
                yc = y_base + 0.5 * (d_out - d_in)
                self._box(
                    (xc, yc, zc),
                    (max(0.06, strip_w - gap_x), thick, max(0.08, seg_l - gap_z)),
                    shades[sh_i],
                    parent=piv,
                )

    def _add_staggered_wall_panel(
        self,
        piv: Entity,
        *,
        axis: str,
        wall_plane: float,
        out_s: float,
        u0: float,
        u1: float,
        y0: float,
        y1: float,
        n_rows: int,
        n_cols: int,
        base_rgb: tuple[int, int, int],
        seed_tag: int = 0,
        gap_u: float = 0.026,
        gap_y: float = 0.026,
        d_out_std: float = 0.022,
        d_out_boss: float = 0.034,
        inset_l_even: float = 0.0,
        inset_l_odd: float = 0.0,
        inset_r_even: float = 0.0,
        inset_r_odd: float = 0.0,
        tone_spread: int = 12,
    ) -> None:
        """Emit running-bond half-tile staggered surface courses (stone, brick, planking, or pargeted plaster)."""
        if n_rows <= 0 or n_cols <= 0 or (y1 - y0) <= gap_y:
            return

        def _shift(d: int) -> tuple[int, int, int]:
            return (
                max(16, min(248, base_rgb[0] + d)),
                max(16, min(248, base_rgb[1] + int(round(d * 0.92)))),
                max(16, min(248, base_rgb[2] + int(round(d * 0.84)))),
            )

        shades = (
            base_rgb,
            _shift(tone_spread),
            _shift(-tone_spread),
            _shift(max(4, tone_spread // 2)),
        )
        row_pitch = (y1 - y0) / float(n_rows)
        blk_h = max(0.055, row_pitch - gap_y)
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            is_odd = (r % 2 == 1)
            ra0 = u0 + (inset_l_odd if is_odd else inset_l_even)
            ra1 = u1 - (inset_r_odd if is_odd else inset_r_even)
            span_u = ra1 - ra0
            if span_u <= 0.11:
                continue
            eff_cols = max(1, min(n_cols, int(max(1.0, round(span_u / 0.24)))))
            weights = ([0.5] + [1.0] * (eff_cols - 1) + [0.5]) if (is_odd and eff_cols > 1) else ([1.0] * eff_cols)
            pitch_u = span_u / float(eff_cols)
            u_cur = ra0
            prev_sh = -1
            for c_idx, w_col in enumerate(weights):
                seg_w = w_col * pitch_u
                blk_u = max(0.065, seg_w - gap_u)
                uc = u_cur + 0.5 * seg_w
                u_cur += seg_w
                sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
                if c_idx > 0 and sh_idx == prev_sh:
                    sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                prev_sh = sh_idx
                bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 2)
                d_in = 0.020 if bossed else 0.012
                d_out = d_out_boss if bossed else d_out_std
                thick = d_in + d_out
                nc = wall_plane + out_s * (0.5 * (d_out - d_in))
                if axis == "z":
                    self._box((uc, yc, nc), (blk_u, blk_h, thick), shades[sh_idx], parent=piv)
                else:
                    self._box((nc, yc, uc), (thick, blk_h, blk_u), shades[sh_idx], parent=piv)

    def _add_interlocking_quoins(
        self,
        piv: Entity,
        *,
        cx_q: float,
        cz_q: float,
        sx_s: float,
        sz_s: float,
        y0: float,
        y1: float,
        n_rows: int,
        shades: tuple[tuple[int, int, int], tuple[int, int, int]],
        seed_tag: int = 0,
        arm_long: float = 0.28,
        arm_short: float = 0.18,
        proud: float = 0.044,
        gap_y: float = 0.026,
    ) -> None:
        """Emit single-box alternating long/short 90-degree corner quoins with zero internal Z-fighting."""
        if n_rows <= 0 or (y1 - y0) <= gap_y:
            return
        row_pitch = (y1 - y0) / float(n_rows)
        qh = max(0.055, row_pitch - gap_y)
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            even = (r % 2 == 0)
            reach_x = arm_long if even else arm_short
            reach_z = arm_short if even else arm_long
            qx_len = reach_x + proud
            qz_len = reach_z + proud
            px = cx_q + sx_s * (proud - 0.5 * qx_len)
            pz = cz_q + sz_s * (proud - 0.5 * qz_len)
            self._box((px, yc, pz), (qx_len, qh, qz_len), shades[(r + seed_tag) % 2], parent=piv)

    def _add_medieval_townhouse(
        self,
        x: float,
        z: float,
        rot_deg: float,
        roof_rgb: tuple[int, int, int],
        width: float = 5.4,
        depth: float = 4.6,
        pennant: str | None = None,
        variant: int = 0,
    ) -> None:
        """Build a cozy two-story half-timbered Tudor medieval townhouse with staggered wall/plinth relief & leaded windows."""
        y = float(sample_terrain_height(x, z))
        piv = Entity(parent=self._static_parent(x, z), position=(x, y, z), rotation_y=rot_deg)
        piv_u = Entity(parent=self._static_parent(x, z, emissive=True), position=(x, y, z), rotation_y=rot_deg)

        stone_base = (98, 104, 110)
        stone_dark = (72, 78, 86)
        stone_warm = (138, 130, 116)
        brick_warm = (146, 92, 74)
        plaster = (214, 200, 170)
        plaster_warm = (224, 206, 172)
        timber = (66, 46, 30)
        timber_mid = (112, 74, 46)
        timber_warm = (138, 94, 56)
        shutter_green = (58, 92, 66)
        shutter_navy = (52, 72, 104)
        shutter_oak = (96, 62, 38)
        pot_red = (176, 86, 58)
        iron_col = (46, 48, 54)
        brass_col = (218, 178, 72)
        win_glow = (255, 214, 108)
        flag_red = (206, 44, 44)
        flag_blue = (34, 96, 198)

        # Recessed shadow / mortar cores matched to each wall & foundation surface identity
        plinth_mortar = (50, 54, 62)
        stone_mortar = (66, 70, 78)
        limestone_mortar = (98, 92, 82)
        brick_mortar = (92, 56, 44)
        cedar_shadow = (84, 54, 34)
        plaster_mortar = (176, 162, 134)
        plaster_warm_mortar = (184, 168, 138)

        v_idx = int(variant) % 6
        is_library = (v_idx == 5)
        shutter_col = (shutter_oak, shutter_green, shutter_oak, shutter_navy, shutter_green, shutter_navy)[v_idx]
        hx1, hz1 = width * 0.5, depth * 0.5
        door_w = 1.32 if is_library else 1.12
        door_clear_x = door_w * 0.5 + 0.14

        # 1. Staggered Cut-Stone Foundation Plinth on the Bottom (y in [-0.04, 0.48])
        hx_f, hz_f = hx1 + 0.07, hz1 + 0.07
        self._box((0.0, 0.22, 0.0), (hx_f * 2.0, 0.52, hz_f * 2.0), plinth_mortar, parent=piv)
        plinth_quoin_shades = ((80, 86, 94), (66, 72, 80))
        fq_long, fq_short, fq_gap = 0.26, 0.17, 0.026
        for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
            self._add_interlocking_quoins(
                piv,
                cx_q=sx_s * hx_f,
                cz_q=sz_s * hz_f,
                sx_s=sx_s,
                sz_s=sz_s,
                y0=0.02,
                y1=0.45,
                n_rows=2,
                shades=plinth_quoin_shades,
                seed_tag=v_idx * 4 + q_i,
                arm_long=fq_long,
                arm_short=fq_short,
                proud=0.036,
                gap_y=fq_gap,
            )
        stoop_hw = (door_w + 0.56) * 0.5
        # Back (-Z) and Side (±X) foundation ashlar courses + Front (+Z) split cleanly around the entrance stoop
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_f, out_s=-1.0, u0=-hx_f, u1=hx_f, y0=0.02, y1=0.45,
            n_rows=2, n_cols=6, base_rgb=stone_dark, seed_tag=v_idx * 17 + 1,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
            inset_l_even=fq_long + fq_gap, inset_l_odd=fq_short + fq_gap,
            inset_r_even=fq_long + fq_gap, inset_r_odd=fq_short + fq_gap, tone_spread=10,
        )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_s * hx_f, out_s=sx_s, u0=-hz_f, u1=hz_f, y0=0.02, y1=0.45,
                n_rows=2, n_cols=5, base_rgb=stone_dark, seed_tag=v_idx * 17 + 2 + s_idx,
                gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
                inset_l_even=fq_short + fq_gap, inset_l_odd=fq_long + fq_gap,
                inset_r_even=fq_short + fq_gap, inset_r_odd=fq_long + fq_gap, tone_spread=10,
            )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_f, out_s=1.0, u0=-hx_f, u1=-(stoop_hw + 0.028), y0=0.02, y1=0.45,
            n_rows=2, n_cols=2, base_rgb=stone_dark, seed_tag=v_idx * 17 + 4,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
            inset_l_even=fq_long + fq_gap, inset_l_odd=fq_short + fq_gap, tone_spread=10,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_f, out_s=1.0, u0=stoop_hw + 0.028, u1=hx_f, y0=0.02, y1=0.45,
            n_rows=2, n_cols=2, base_rgb=stone_dark, seed_tag=v_idx * 17 + 5,
            gap_u=fq_gap, gap_y=fq_gap, d_out_std=0.018, d_out_boss=0.028,
            inset_r_even=fq_long + fq_gap, inset_r_odd=fq_short + fq_gap, tone_spread=10,
        )

        # 2. Varied First-Floor Walls (y in [0.48, 2.46]) with Recessed Mortar Cores & Staggered Material Relief
        # Belt rail / ashlar stringcourse sits cleanly at y in [0.89, 0.99] across all variants (well below window sills)
        use_stone_quoins = v_idx in (1, 3)
        belt_rgb = stone_warm if v_idx in (1, 3) else (stone_base if is_library else timber)
        self._box((0.0, 0.94, 0.0), (width + 0.15, 0.10, depth + 0.15), belt_rgb, parent=piv)

        q1_long, q1_short, q1_gap = 0.28, 0.18, 0.026
        post1_in = 0.136  # inner reach of timber corner post inside hx1/hz1
        hx_low = hx1 + (0.015 if v_idx in (0, 1, 2, 4) else 0.0)
        hz_low = hz1 + (0.015 if v_idx in (0, 1, 2, 4) else 0.0)
        if use_stone_quoins:
            q1_shades = ((82, 88, 96), (66, 72, 80)) if v_idx == 3 else ((148, 140, 124), (128, 120, 106))
            for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
                self._add_interlocking_quoins(
                    piv, cx_q=sx_s * hx_low, cz_q=sz_s * hz_low, sx_s=sx_s, sz_s=sz_s,
                    y0=0.51, y1=0.86, n_rows=2, shades=q1_shades, seed_tag=v_idx * 4 + q_i,
                    arm_long=q1_long, arm_short=q1_short, proud=0.044, gap_y=0.024,
                )
                self._add_interlocking_quoins(
                    piv, cx_q=sx_s * hx1, cz_q=sz_s * hz1, sx_s=sx_s, sz_s=sz_s,
                    y0=1.02, y1=2.43, n_rows=4, shades=q1_shades, seed_tag=v_idx * 4 + q_i + 1,
                    arm_long=q1_long, arm_short=q1_short, proud=0.046, gap_y=q1_gap,
                )
            low_in_z_ev, low_in_z_od = q1_long + 0.026, q1_short + 0.026
            low_in_x_ev, low_in_x_od = q1_short + 0.026, q1_long + 0.026
            if v_idx == 1:
                # 6-row Tudor brickwork sits cleanly between the 4-row dressed stone corner quoins
                in_z_ev = in_z_od = q1_long + q1_gap
                in_x_ev = in_x_od = q1_long + q1_gap
            else:
                in_z_ev, in_z_od = q1_long + q1_gap, q1_short + q1_gap
                in_x_ev, in_x_od = q1_short + q1_gap, q1_long + q1_gap
        else:
            # Single-box lower & upper corner timber posts stepped proud (+0.056u) clear of belt rail & foundation
            for sx_s in (-1.0, 1.0):
                for sz_s in (-1.0, 1.0):
                    px_c = sx_s * (hx1 - 0.040)
                    pz_c = sz_s * (hz1 - 0.040)
                    self._box((px_c, 0.685, pz_c), (0.192, 0.37, 0.192), timber, parent=piv)
                    self._box((px_c, 1.725, pz_c), (0.192, 1.43, 0.192), timber, parent=piv)
            in_z_ev = in_z_od = post1_in + 0.026
            in_x_ev = in_x_od = post1_in + 0.026
            low_in_z_ev = low_in_z_od = in_z_ev + (hx_low - hx1)
            low_in_x_ev = low_in_x_od = in_x_ev + (hz_low - hz1)

        # Lower 1st-floor wainscoting (y in [0.48, 0.89]) + Upper 1st-floor material (y in [0.99, 2.46])
        low_base_rgb = stone_warm if is_library else stone_base
        low_mortar_rgb = limestone_mortar if is_library else stone_mortar
        if v_idx == 0:
            up_base_rgb, up_mortar_rgb, up_rows, up_cols_z, up_cols_x, up_gap_u, up_gap_y, up_spread = (
                plaster_warm, plaster_warm_mortar, 4, 6, 5, 0.024, 0.024, 10
            )
        elif v_idx == 1:
            up_base_rgb, up_mortar_rgb, up_rows, up_cols_z, up_cols_x, up_gap_u, up_gap_y, up_spread = (
                brick_warm, brick_mortar, 6, 9, 7, 0.022, 0.022, 13
            )
        elif v_idx == 2:
            up_base_rgb, up_mortar_rgb, up_rows, up_cols_z, up_cols_x, up_gap_u, up_gap_y, up_spread = (
                timber_warm, cedar_shadow, 5, 4, 3, 0.020, 0.020, 12
            )
        elif v_idx == 3:
            up_base_rgb, up_mortar_rgb, up_rows, up_cols_z, up_cols_x, up_gap_u, up_gap_y, up_spread = (
                stone_base, stone_mortar, 4, 6, 5, 0.028, 0.028, 12
            )
        elif v_idx == 4:
            up_base_rgb, up_mortar_rgb, up_rows, up_cols_z, up_cols_x, up_gap_u, up_gap_y, up_spread = (
                plaster, plaster_mortar, 4, 6, 5, 0.024, 0.024, 10
            )
        else:
            up_base_rgb, up_mortar_rgb, up_rows, up_cols_z, up_cols_x, up_gap_u, up_gap_y, up_spread = (
                stone_warm, limestone_mortar, 4, 7, 6, 0.028, 0.028, 11
            )

        self._box((0.0, 0.685, 0.0), (hx_low * 2.0, 0.41, hz_low * 2.0), low_mortar_rgb, parent=piv)
        self._box((0.0, 1.725, 0.0), (width, 1.47, depth), up_mortar_rgb, parent=piv)

        # Dress lower wainscoting (y in [0.51, 0.86]) across back, sides, and front flanking the doorway
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz_low, out_s=-1.0, u0=-hx_low, u1=hx_low, y0=0.51, y1=0.86,
            n_rows=2, n_cols=6, base_rgb=low_base_rgb, seed_tag=v_idx * 23 + 1,
            gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028,
            inset_l_even=low_in_z_ev, inset_l_odd=low_in_z_od,
            inset_r_even=low_in_z_ev, inset_r_odd=low_in_z_od,
        )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_s * hx_low, out_s=sx_s, u0=-hz_low, u1=hz_low, y0=0.51, y1=0.86,
                n_rows=2, n_cols=5, base_rgb=low_base_rgb, seed_tag=v_idx * 23 + 2 + s_idx,
                gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028,
                inset_l_even=low_in_x_ev, inset_l_odd=low_in_x_od,
                inset_r_even=low_in_x_ev, inset_r_odd=low_in_x_od,
            )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_low, out_s=1.0, u0=-hx_low, u1=-door_clear_x, y0=0.51, y1=0.86,
            n_rows=2, n_cols=2, base_rgb=low_base_rgb, seed_tag=v_idx * 23 + 4,
            gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028,
            inset_l_even=low_in_z_ev, inset_l_odd=low_in_z_od,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz_low, out_s=1.0, u0=door_clear_x, u1=hx_low, y0=0.51, y1=0.86,
            n_rows=2, n_cols=2, base_rgb=low_base_rgb, seed_tag=v_idx * 23 + 5,
            gap_u=0.026, gap_y=0.024, d_out_std=0.018, d_out_boss=0.028,
            inset_r_even=low_in_z_ev, inset_r_odd=low_in_z_od,
        )

        # Dress upper 1st-floor walls (y in [1.02, 2.43]) across back, sides, and front flanking the doorway
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=-hz1, out_s=-1.0, u0=-hx1, u1=hx1, y0=1.02, y1=2.43,
            n_rows=up_rows, n_cols=up_cols_z, base_rgb=up_base_rgb, seed_tag=v_idx * 29 + 1,
            gap_u=up_gap_u, gap_y=up_gap_y, d_out_std=0.020, d_out_boss=0.032,
            inset_l_even=in_z_ev, inset_l_odd=in_z_od,
            inset_r_even=in_z_ev, inset_r_odd=in_z_od, tone_spread=up_spread,
        )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            self._add_staggered_wall_panel(
                piv, axis="x", wall_plane=sx_s * hx1, out_s=sx_s, u0=-hz1, u1=hz1, y0=1.02, y1=2.43,
                n_rows=up_rows, n_cols=up_cols_x, base_rgb=up_base_rgb, seed_tag=v_idx * 29 + 2 + s_idx,
                gap_u=up_gap_u, gap_y=up_gap_y, d_out_std=0.020, d_out_boss=0.032,
                inset_l_even=in_x_ev, inset_l_odd=in_x_od,
                inset_r_even=in_x_ev, inset_r_odd=in_x_od, tone_spread=up_spread,
            )
        front_side_cols = max(2, up_cols_z // 2 - 1)
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz1, out_s=1.0, u0=-hx1, u1=-door_clear_x, y0=1.02, y1=2.43,
            n_rows=up_rows, n_cols=front_side_cols, base_rgb=up_base_rgb, seed_tag=v_idx * 29 + 4,
            gap_u=up_gap_u, gap_y=up_gap_y, d_out_std=0.020, d_out_boss=0.032,
            inset_l_even=in_z_ev, inset_l_odd=in_z_od, tone_spread=up_spread,
        )
        self._add_staggered_wall_panel(
            piv, axis="z", wall_plane=hz1, out_s=1.0, u0=door_clear_x, u1=hx1, y0=1.02, y1=2.43,
            n_rows=up_rows, n_cols=front_side_cols, base_rgb=up_base_rgb, seed_tag=v_idx * 29 + 5,
            gap_u=up_gap_u, gap_y=up_gap_y, d_out_std=0.020, d_out_boss=0.032,
            inset_r_even=in_z_ev, inset_r_odd=in_z_od, tone_spread=up_spread,
        )

        # Front stone stoop (with staggered flagstone treads) + framed oak plank door stepped proud of wall relief
        z_stoop_in = hz_f + 0.044
        self._box((0.0, 0.20, z_stoop_in + 0.36), (door_w + 0.56, 0.36, 0.72), stone_dark, parent=piv)
        for st_i, st_dx in enumerate((-0.34 * (door_w + 0.44), 0.0, 0.34 * (door_w + 0.44))):
            self._box(
                (st_dx, 0.402, z_stoop_in + 0.36),
                ((door_w + 0.44) * 0.31, 0.028, 0.68),
                stone_base if st_i != 1 else (108, 114, 120),
                parent=piv,
            )
        z_door_base = hz1 + 0.080
        self._box((0.0, 1.33, z_door_base + 0.050), (door_w + 0.22, 1.82, 0.100), timber, parent=piv)
        self._box((0.0, 2.31, z_door_base + 0.085), (door_w + 0.34, 0.11, 0.170), stone_warm if v_idx in (1, 3, 5) else timber_mid, parent=piv)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb, parent=piv),
            axis="z", u_c=0.0, y_c=1.31, n_ref=z_door_base + 0.100, out_s=1.0,
            door_w=door_w, door_h=1.72, wood_rgb=(94, 58, 34), batten_rgb=(62, 38, 22),
            iron_rgb=iron_col, hardware_rgb=brass_col, double_door=is_library,
            seed_tag=60 + v_idx,
        )
        # Wrought-iron bracket lantern beside doorway (skip duplicate on Library which has center crest lantern above)
        if not is_library:
            lan_x = (door_w * 0.5 + 0.26) * (-1.0 if v_idx % 2 == 1 else 1.0)
            self._box((lan_x, 2.04, hz1 + 0.18), (0.06, 0.06, 0.26), iron_col, parent=piv)
            self._box((lan_x, 1.86, hz1 + 0.28), (0.20, 0.24, 0.20), win_glow, parent=piv_u, emissive=True)

        # First-floor leaded windows stepped cleanly proud (+0.044u) of the staggered 1st-floor relief
        front_bay_x = width * 0.295
        gf_w_z = hz1 + 0.044
        gf_w_x = hx1 + 0.044
        if is_library:
            for side_s in (-1.0, 1.0):
                self._add_leaded_window(
                    piv, piv_u, axis="z", u_pos=side_s * (width * 0.305), wy_pos=1.64,
                    wall_plane=gf_w_z, dir_n=1.0, w_w=0.96, w_h=0.82, shutters=True,
                    casing_rgb=timber, trim_rgb=timber_mid, shutter_rgb=shutter_col,
                )
        else:
            gf_specs: tuple[
                tuple[tuple[float, float, bool, tuple[tuple[int, int, int], ...] | None], tuple[float, float, bool, tuple[tuple[int, int, int], ...] | None]],
                ...,
            ] = (
                ((0.90, 0.76, True, ((236, 78, 86), (250, 206, 74), (236, 78, 86))), (0.54, 0.56, False, None)),
                ((0.54, 0.58, False, None), (0.94, 0.78, False, None)),
                ((0.92, 0.78, True, None), (0.56, 0.54, False, ((168, 108, 228), (244, 214, 88), (168, 108, 228)))),
                ((0.52, 0.56, False, None), (0.86, 0.74, True, ((238, 118, 64), (248, 218, 96), (238, 118, 64)))),
                ((0.88, 0.76, True, None), (0.52, 0.52, False, None)),
            )
            left_sp, right_sp = gf_specs[v_idx]
            for side_s, (gw, gh, g_shut, g_flw) in ((-1.0, left_sp), (1.0, right_sp)):
                use_sh = g_shut and (front_bay_x - (gw * 0.5 + 0.36) > door_w * 0.5 + 0.14)
                self._add_leaded_window(
                    piv, piv_u, axis="z", u_pos=side_s * front_bay_x, wy_pos=1.70,
                    wall_plane=gf_w_z, dir_n=1.0, w_w=gw, w_h=gh, shutters=use_sh,
                    casing_rgb=timber, trim_rgb=stone_warm if v_idx in (1, 3) else timber_mid,
                    shutter_rgb=shutter_col, flowerbox_cols=g_flw,
                )

            # Distinct 1st-floor storefront / village life accents per townhouse variant (stepped clear of plinth relief)
            if v_idx == 1:
                aw_x = front_bay_x
                self._box((aw_x - 0.32, 2.28, hz1 + 0.30), (0.62, 0.08, 0.48), flag_red, rot_x=18.0, parent=piv)
                self._box((aw_x + 0.32, 2.28, hz1 + 0.30), (0.62, 0.08, 0.48), plaster, rot_x=18.0, parent=piv)
                self._box((-width * 0.38, 0.44, hz_f + 0.34), (0.48, 0.62, 0.48), timber_mid, parent=piv)
                self._box((-width * 0.38, 0.58, hz_f + 0.34), (0.52, 0.06, 0.52), iron_col, parent=piv)
            elif v_idx == 2:
                self._box((hx1 + 0.38, 2.24, depth * 0.34), (0.68, 0.06, 0.06), iron_col, parent=piv)
                self._box((hx1 + 0.50, 1.90, depth * 0.34), (0.56, 0.44, 0.08), timber_mid, parent=piv)
                self._box((hx1 + 0.50, 1.90, depth * 0.34), (0.44, 0.32, 0.11), brass_col, parent=piv)
                self._box((width * 0.36, 0.38, hz_f + 0.32), (0.56, 0.44, 0.44), timber_mid, parent=piv)
            elif v_idx == 0:
                self._box((front_bay_x, 0.42, hz_f + 0.30), (1.06, 0.08, 0.36), timber_mid, parent=piv)
                for bx_l in (-0.38, 0.38):
                    self._box((front_bay_x + bx_l, 0.22, hz_f + 0.30), (0.10, 0.30, 0.30), timber, parent=piv)
            elif v_idx == 3:
                self._box((-front_bay_x, 0.38, hz_f + 0.30), (0.88, 0.40, 0.38), timber, parent=piv)
                self._box((-front_bay_x, 0.61, hz_f + 0.30), (0.96, 0.07, 0.44), timber_mid, parent=piv)
            elif v_idx == 4:
                for px_s in (-door_w * 0.5 - 0.46, door_w * 0.5 + 0.46):
                    self._box((px_s, 0.28, hz_f + 0.30), (0.32, 0.32, 0.32), pot_red, parent=piv)
                    self._box((px_s, 0.53, hz_f + 0.30), (0.36, 0.28, 0.36), (62, 124, 58), parent=piv)

        # Side (±X) and Back (-Z) 1st-floor varied leaded windows
        side_gf_sizes = ((0.76, 0.68), (0.54, 0.56), (0.88, 0.74), (0.58, 0.60), (0.74, 0.66), (0.90, 0.78))
        sw_a, sh_a = side_gf_sizes[v_idx]
        sw_b, sh_b = side_gf_sizes[(v_idx + 1) % 6]
        for side_x, dir_x, (sw_cur, sh_cur) in ((-gf_w_x, -1.0, (sw_a, sh_a)), (gf_w_x, 1.0, (sw_b, sh_b))):
            self._add_leaded_window(
                piv, piv_u, axis="x", u_pos=0.0, wy_pos=1.68,
                wall_plane=side_x, dir_n=dir_x, w_w=sw_cur, w_h=sh_cur, shutters=(sw_cur >= 0.74),
                casing_rgb=timber, trim_rgb=timber_mid, shutter_rgb=shutter_col,
            )
        for bw_x, (bw_w, bw_h) in ((-width * 0.27, (sw_b, sh_b)), (width * 0.27, (sw_a, sh_a))):
            self._add_leaded_window(
                piv, piv_u, axis="z", u_pos=bw_x, wy_pos=1.68,
                wall_plane=-gf_w_z, dir_n=-1.0, w_w=bw_w, w_h=bw_h, shutters=(bw_w >= 0.80),
                casing_rgb=timber, trim_rgb=timber_mid, shutter_rgb=shutter_col,
            )

        # 3. Overhanging 2nd-story half-timbered jetty (recessed plaster core + staggered pargeted plaster courses in Tudor bays)
        w2, d2 = width + 0.48, depth + 0.44
        hx2, hz2 = w2 * 0.5, d2 * 0.5
        self._box((0.0, 2.58, 0.0), (w2 + 0.14, 0.24, d2 + 0.14), timber, parent=piv)
        self._box((0.0, 3.81, 0.0), (w2, 2.22, d2), plaster_mortar, parent=piv)
        # Single-box corner timber posts + 3-bay front/back & 2-bay side vertical Tudor studs
        for sx_s in (-1.0, 1.0):
            for sz_s in (-1.0, 1.0):
                self._box(
                    (sx_s * (hx2 - 0.032), 3.81, sz_s * (hz2 - 0.032)),
                    (0.176, 2.20, 0.176),
                    timber,
                    parent=piv,
                )
        stud_x = w2 * 0.168
        for sx in (-stud_x, stud_x):
            self._box((sx, 3.81, hz2 + 0.008), (0.16, 2.20, 0.096), timber, parent=piv)
            self._box((sx, 3.81, -hz2 - 0.008), (0.16, 2.20, 0.096), timber, parent=piv)
        for sx_s in (-1.0, 1.0):
            self._box((sx_s * (hx2 + 0.008), 3.81, 0.0), (0.096, 2.20, 0.16), timber, parent=piv)
        self._box((0.0, 5.02, 0.0), (w2 + 0.14, 0.20, d2 + 0.14), timber, parent=piv)

        # Fill each 2nd-story Tudor bay with staggered running-bond cream-plaster relief
        bay_z_spans = (
            (-hx2 + 0.144, -stud_x - 0.104),
            (-stud_x + 0.104, stud_x - 0.104),
            (stud_x + 0.104, hx2 - 0.144),
        )
        for b_idx, (bu0, bu1) in enumerate(bay_z_spans):
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=hz2, out_s=1.0, u0=bu0, u1=bu1, y0=2.74, y1=4.88,
                n_rows=5, n_cols=3, base_rgb=plaster, seed_tag=v_idx * 31 + b_idx,
                gap_u=0.022, gap_y=0.022, d_out_std=0.018, d_out_boss=0.028, tone_spread=10,
            )
            self._add_staggered_wall_panel(
                piv, axis="z", wall_plane=-hz2, out_s=-1.0, u0=bu0, u1=bu1, y0=2.74, y1=4.88,
                n_rows=5, n_cols=3, base_rgb=plaster, seed_tag=v_idx * 31 + 10 + b_idx,
                gap_u=0.022, gap_y=0.022, d_out_std=0.018, d_out_boss=0.028, tone_spread=10,
            )
        bay_x_spans = (
            (-hz2 + 0.144, -0.104),
            (0.104, hz2 - 0.144),
        )
        for s_idx, sx_s in enumerate((-1.0, 1.0)):
            for b_idx, (bu0, bu1) in enumerate(bay_x_spans):
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=sx_s * hx2, out_s=sx_s, u0=bu0, u1=bu1, y0=2.74, y1=4.88,
                    n_rows=5, n_cols=3, base_rgb=plaster, seed_tag=v_idx * 31 + 20 + s_idx * 3 + b_idx,
                    gap_u=0.022, gap_y=0.022, d_out_std=0.018, d_out_boss=0.028, tone_spread=10,
                )

        # Varied 2nd-floor multi-pane leaded windows stepped cleanly proud (+0.040u) of 2nd-floor plaster relief
        up_front_patterns: tuple[tuple[tuple[float, float], tuple[float, float], tuple[float, float]], ...] = (
            ((0.58, 0.62), (0.92, 0.80), (0.58, 0.62)),
            ((0.86, 0.78), (0.54, 0.58), (0.86, 0.78)),
            ((0.76, 0.74), (0.76, 0.74), (0.76, 0.74)),
            ((0.90, 0.80), (0.56, 0.60), (0.72, 0.70)),
            ((0.56, 0.60), (0.88, 0.78), (0.74, 0.72)),
            ((0.94, 0.82), (0.82, 0.74), (0.94, 0.82)),
        )
        bay_xs = (-w2 * 0.33, 0.0, w2 * 0.33)
        pat_f = up_front_patterns[v_idx]
        up_w_z = hz2 + 0.040
        up_w_x = hx2 + 0.040
        for b_i, (wx_u, (uw_w, uw_h)) in enumerate(zip(bay_xs, pat_f)):
            can_shutter = (uw_w <= 0.78) and (b_i != 1 or is_library)
            wy_front = 4.02 if (is_library and b_i == 1) else 3.88
            uh_front = 0.68 if (is_library and b_i == 1) else uw_h
            self._add_leaded_window(
                piv, piv_u, axis="z", u_pos=wx_u, wy_pos=wy_front,
                wall_plane=up_w_z, dir_n=1.0, w_w=uw_w, w_h=uh_front, shutters=can_shutter,
                casing_rgb=timber, trim_rgb=timber_mid, shutter_rgb=shutter_col,
                flowerbox_cols=((236, 78, 86), (250, 210, 84), (236, 78, 86)) if (v_idx in (0, 2) and b_i == 1) else None,
            )
            bw_u, bh_u = pat_f[(b_i + 1) % 3]
            self._add_leaded_window(
                piv, piv_u, axis="z", u_pos=wx_u, wy_pos=3.88,
                wall_plane=-up_w_z, dir_n=-1.0, w_w=bw_u, w_h=bh_u, shutters=False,
                casing_rgb=timber, trim_rgb=timber_mid, shutter_rgb=shutter_col,
            )

        side_up_pairs = (
            ((0.84, 0.74), (0.54, 0.58)),
            ((0.58, 0.62), (0.86, 0.76)),
            ((0.76, 0.72), (0.76, 0.72)),
            ((0.88, 0.76), (0.56, 0.58)),
            ((0.54, 0.58), (0.84, 0.74)),
            ((0.90, 0.78), (0.90, 0.78)),
        )[v_idx]
        for side_x, dir_x in ((-up_w_x, -1.0), (up_w_x, 1.0)):
            for wz_u, (sw_u, sh_u) in zip((-d2 * 0.245, d2 * 0.245), side_up_pairs):
                self._add_leaded_window(
                    piv, piv_u, axis="x", u_pos=wz_u, wy_pos=3.88,
                    wall_plane=side_x, dir_n=dir_x, w_w=sw_u, w_h=sh_u, shutters=False,
                    casing_rgb=timber, trim_rgb=timber_mid, shutter_rgb=shutter_col,
                )

        # Crownwatch Library gilded open-book crest & warm lantern mounted cleanly on the jetty beam above the entrance
        if is_library:
            cz_crest = hz2 + 0.15
            self._box((0.0, 2.86, cz_crest), (1.44, 0.54, 0.12), timber, parent=piv)
            self._box((-0.24, 2.86, cz_crest + 0.075), (0.44, 0.36, 0.05), (242, 232, 198), parent=piv)
            self._box((0.24, 2.86, cz_crest + 0.075), (0.44, 0.36, 0.05), (242, 232, 198), parent=piv)
            self._box((0.0, 2.86, cz_crest + 0.095), (0.06, 0.38, 0.05), (212, 172, 62), parent=piv)
            self._box((0.0, 2.34, cz_crest + 0.12), (0.30, 0.32, 0.22), (255, 214, 112), parent=piv_u, emissive=True)

        # 4. Steeply pitched running-bond staggered block-tile roof + ridge beam & stone gable-peak copings
        tan38 = math.tan(math.radians(38.0))
        self._add_staggered_gable_roof(
            piv,
            cx=0.0,
            cz=0.0,
            y_plate=5.02,
            ridge_axis="x",
            span=w2 + 0.42,
            wall_perp=d2,
            pitch_deg=38.0,
            roof_rgb=roof_rgb,
            timber_rgb=timber,
            stone_base_rgb=stone_base,
            stone_cap_rgb=stone_warm,
            num_courses=5,
            num_cols=(8 if is_library else 7),
            seed_tag=v_idx,
        )
        # Gable infill triangles (3 non-overlapping stepped mortar tiers + staggered plaster courses tucked under 38° roof)
        g_y0 = 5.12
        g_y1 = 5.02 + 0.14 * d2 * tan38
        g_y2 = 5.02 + 0.27 * d2 * tan38
        g_y3 = 5.02 + 0.39 * d2 * tan38
        gable_tiers = (
            (g_y0, g_y1, d2 * 0.72, 4),
            (g_y1 + 0.008, g_y2, d2 * 0.46, 3),
            (g_y2 + 0.008, g_y3, d2 * 0.22, 2),
        )
        for g_idx, dir_gx in enumerate((-1.0, 1.0)):
            gx = dir_gx * (hx2 - 0.09)
            for t_i, (ty0, ty1, t_span, t_cols) in enumerate(gable_tiers):
                self._box((gx, (ty0 + ty1) * 0.5, 0.0), (0.18, ty1 - ty0, t_span), plaster_mortar, parent=piv)
                self._add_staggered_wall_panel(
                    piv, axis="x", wall_plane=dir_gx * hx2, out_s=dir_gx,
                    u0=-t_span * 0.5 + 0.03, u1=t_span * 0.5 - 0.03, y0=ty0 + 0.02, y1=ty1 - 0.02,
                    n_rows=1, n_cols=t_cols, base_rgb=plaster, seed_tag=v_idx * 19 + g_idx * 5 + t_i,
                    gap_u=0.022, gap_y=0.016, d_out_std=0.016, d_out_boss=0.024, tone_spread=9,
                )
            self._add_leaded_window(
                piv, piv_u, axis="x", u_pos=0.0, wy_pos=5.56,
                wall_plane=dir_gx * (hx2 + 0.036), dir_n=dir_gx, w_w=0.48, w_h=0.46, shutters=False,
                casing_rgb=timber, trim_rgb=timber_mid,
            )

        # 4. Stone chimney with flared stepped roof-flashing base, corbelled crown & flanged terracotta pot(s)
        cx_ch = w2 * (0.31 if is_library else 0.27)
        side_ch = 1.0 if (v_idx % 2 == 0) else -1.0
        cz_ch = side_ch * d2 * 0.20
        y_ch_high = 5.02 + (0.50 * d2 - (abs(cz_ch) - 0.54)) * tan38
        self._add_stepped_roof_chimney(
            piv,
            ch_x=cx_ch,
            ch_z=cz_ch,
            y_bot=5.34,
            y_base_top=y_ch_high + 0.28,
            shaft_h=1.08,
            base_w=1.08,
            stone_base_rgb=stone_base,
            stone_shaft_rgb=stone_dark,
            stone_cap_rgb=stone_warm,
            pot_rgb=pot_red,
            twin_pots=(is_library or v_idx in (1, 2, 4)),
        )

        # 5. Optional red/blue medieval pennant flying on dark wooden pole
        if pennant in ("red", "blue", "both"):
            px_p = -w2 * 0.44 if pennant == "both" else -w2 * 0.34
            self._box((px_p, 7.65, 0.0), (0.11, 1.85, 0.11), timber, parent=piv)
            fcol = flag_red if pennant == "red" else flag_blue
            self._box((px_p + 0.52, 8.32, 0.0), (0.96, 0.38, 0.08), fcol, parent=piv)
            if pennant == "both":
                px_p2 = w2 * 0.14
                self._box((px_p2, 7.65, 0.04), (0.11, 1.85, 0.11), timber, parent=piv)
                self._box((px_p2 + 0.52, 8.32, 0.04), (0.96, 0.38, 0.08), flag_red, parent=piv)

    def _add_crownwatch_stone_walkways(self, cw_x: float, cw_z: float, cas_x: float, cas_z: float) -> None:
        """Build Crownwatch's gray stone paveways (main street, Town Square & East Castle walk) with staggered flagstones."""
        grout_rgb = (96, 102, 110)
        curb_rgb = (122, 128, 136)
        paver_shades = (
            (158, 164, 172),
            (144, 150, 158),
            (168, 174, 182),
            (136, 142, 150),
        )

        def _emit_paver_pad(
            *,
            cx: float,
            cz: float,
            sy: float,
            run_axis: str,
            sx_pad: float,
            sz_pad: float,
            n_courses: int,
            n_cols: int,
            seed_tag: int,
            curb_minus: bool = True,
            curb_plus: bool = True,
            curb_w: float = 0.20,
            edge_inset: float = 0.030,
            skip_center_rect: tuple[float, float, float, float] | None = None,
        ) -> None:
            """Lay one pad of Crownwatch paving: grout bed, stones and optional curbs."""
            # Recessed dark stone-grout bed: y in [sy - 0.030, sy + 0.050]
            self._box((cx, sy + 0.010, cz), (sx_pad, 0.080, sz_pad), grout_rgb, ground=True)
            if run_axis == "z":
                if curb_minus:
                    self._box((cx - 0.5 * (sx_pad - curb_w), sy + 0.077, cz), (curb_w, 0.038, sz_pad - 0.02), curb_rgb, ground=True)
                if curb_plus:
                    self._box((cx + 0.5 * (sx_pad - curb_w), sy + 0.077, cz), (curb_w, 0.038, sz_pad - 0.02), curb_rgb, ground=True)
                x0_p = cx - 0.5 * sx_pad + (curb_w + 0.030 if curb_minus else edge_inset)
                x1_p = cx + 0.5 * sx_pad - (curb_w + 0.030 if curb_plus else edge_inset)
                z0_p = cz - 0.5 * sz_pad + edge_inset
                z1_p = cz + 0.5 * sz_pad - edge_inset
                c_pitch = (z1_p - z0_p) / float(n_courses)
                paver_z = max(0.10, c_pitch - 0.038)
                w_span = x1_p - x0_p
                for r in range(n_courses):
                    zc = z0_p + (r + 0.5) * c_pitch
                    is_odd = (r % 2 == 1)
                    wts = ([0.5] + [1.0] * (n_cols - 1) + [0.5]) if (is_odd and n_cols > 1) else ([1.0] * n_cols)
                    x_pitch = w_span / float(n_cols)
                    x_cur = x0_p
                    prev_sh = -1
                    for c_i, wt in enumerate(wts):
                        seg_x = wt * x_pitch
                        xc = x_cur + 0.5 * seg_x
                        x_cur += seg_x
                        sh_i = (seed_tag * 13 + r * 7 + c_i * 11) % 4
                        if c_i > 0 and sh_i == prev_sh:
                            sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                        prev_sh = sh_i
                        if skip_center_rect is not None:
                            rx0, rx1, rz0, rz1 = skip_center_rect
                            if rx0 < xc < rx1 and rz0 < zc < rz1:
                                continue
                        honed = ((seed_tag * 5 + r * 3 + c_i * 7) % 5 == 2)
                        yb = sy + (0.032 if honed else 0.040)
                        yt = sy + (0.078 if honed else 0.068)
                        self._box((xc, 0.5 * (yb + yt), zc), (max(0.10, seg_x - 0.038), yt - yb, paver_z), paver_shades[sh_i], ground=True)
            else:
                if curb_minus:
                    self._box((cx, sy + 0.077, cz - 0.5 * (sz_pad - curb_w)), (sx_pad - 0.02, 0.038, curb_w), curb_rgb, ground=True)
                if curb_plus:
                    self._box((cx, sy + 0.077, cz + 0.5 * (sz_pad - curb_w)), (sx_pad - 0.02, 0.038, curb_w), curb_rgb, ground=True)
                z0_p = cz - 0.5 * sz_pad + (curb_w + 0.030 if curb_minus else edge_inset)
                z1_p = cz + 0.5 * sz_pad - (curb_w + 0.030 if curb_plus else edge_inset)
                x0_p = cx - 0.5 * sx_pad + edge_inset
                x1_p = cx + 0.5 * sx_pad - edge_inset
                c_pitch = (x1_p - x0_p) / float(n_courses)
                paver_x = max(0.10, c_pitch - 0.038)
                w_span = z1_p - z0_p
                for r in range(n_courses):
                    xc = x0_p + (r + 0.5) * c_pitch
                    is_odd = (r % 2 == 1)
                    wts = ([0.5] + [1.0] * (n_cols - 1) + [0.5]) if (is_odd and n_cols > 1) else ([1.0] * n_cols)
                    z_pitch = w_span / float(n_cols)
                    z_cur = z0_p
                    prev_sh = -1
                    for c_i, wt in enumerate(wts):
                        seg_z = wt * z_pitch
                        zc = z_cur + 0.5 * seg_z
                        z_cur += seg_z
                        sh_i = (seed_tag * 13 + r * 7 + c_i * 11) % 4
                        if c_i > 0 and sh_i == prev_sh:
                            sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                        prev_sh = sh_i
                        honed = ((seed_tag * 5 + r * 3 + c_i * 7) % 5 == 2)
                        yb = sy + (0.032 if honed else 0.040)
                        yt = sy + (0.078 if honed else 0.068)
                        self._box((xc, 0.5 * (yb + yt), zc), (paver_x, yt - yb, max(0.10, seg_z - 0.038)), paver_shades[sh_i], ground=True)

        # 1) Central Town Square Flagstone Plaza (11.20u x 9.60u, x in [cw_x - 5.60, cw_x + 5.60], z in [cw_z - 3.80, cw_z + 5.80])
        sq_cz = cw_z + 1.0
        sq_y = float(sample_terrain_height(cw_x, sq_cz))
        _emit_paver_pad(
            cx=cw_x, cz=sq_cz, sy=sq_y, run_axis="z", sx_pad=11.20, sz_pad=9.60,
            n_courses=10, n_cols=9, seed_tag=201, curb_minus=False, curb_plus=False,
            edge_inset=0.26,
            skip_center_rect=(cw_x - 1.15, cw_x + 1.15, sq_cz - 1.15, sq_cz + 1.15),
        )
        # Cut-stone plaza border curbstones with clean street openings on N, S, W & NE Castle approach
        self._box((cw_x - 3.94, sq_y + 0.077, cw_z - 3.69), (3.30, 0.038, 0.22), curb_rgb, ground=True)
        self._box((cw_x + 3.94, sq_y + 0.077, cw_z - 3.69), (3.30, 0.038, 0.22), curb_rgb, ground=True)
        self._box((cw_x - 3.94, sq_y + 0.077, cw_z + 5.69), (3.30, 0.038, 0.22), curb_rgb, ground=True)
        self._box((cw_x + 5.49, sq_y + 0.077, cw_z + 0.36), (0.22, 0.038, 7.82), curb_rgb, ground=True)
        self._box((cw_x - 5.49, sq_y + 0.077, cw_z - 2.24), (0.22, 0.038, 2.62), curb_rgb, ground=True)
        self._box((cw_x - 5.49, sq_y + 0.077, cw_z + 4.24), (0.22, 0.038, 2.62), curb_rgb, ground=True)

        # 2) South Main Street (9 non-overlapping staggered flagstone pads from z = cw_z - 22.76 up to plaza at cw_z - 3.84)
        s_pads = 9
        s_z0, s_z1 = cw_z - 22.76, cw_z - 3.84
        s_step = (s_z1 - s_z0) / float(s_pads)
        for p_i in range(s_pads):
            sz = s_z0 + (p_i + 0.5) * s_step
            taper = min(1.0, (cw_z - 3.84 - sz) / 4.0)
            sx = cw_x + math.sin((sz - cw_z) * 0.14) * 0.62 * taper
            sy = float(sample_terrain_height(sx, sz))
            _emit_paver_pad(
                cx=sx, cz=sz, sy=sy, run_axis="z", sx_pad=4.56, sz_pad=s_step - 0.04,
                n_courses=3, n_cols=4, seed_tag=210 + p_i,
            )

        # 3) North Main Street to Crownwatch Library (4 non-overlapping pads from z = cw_z + 5.84 up to cw_z + 13.44)
        n_pads = 4
        n_z0, n_z1 = cw_z + 5.84, cw_z + 13.44
        n_step = (n_z1 - n_z0) / float(n_pads)
        for p_i in range(n_pads):
            sz = n_z0 + (p_i + 0.5) * n_step
            sy = float(sample_terrain_height(cw_x, sz))
            _emit_paver_pad(
                cx=cw_x, cz=sz, sy=sy, run_axis="z", sx_pad=4.56, sz_pad=n_step - 0.04,
                n_courses=3, n_cols=4, seed_tag=225 + p_i, curb_plus=(p_i > 0),
            )

        # 4) East Royal Stone Walkway leading from the NE Town Square corner to Crownwatch Castle gatehouse bridge
        ne_cx, ne_cz = cw_x + 3.96, cw_z + 6.55
        ne_sy = float(sample_terrain_height(ne_cx, ne_cz))
        _emit_paver_pad(
            cx=ne_cx, cz=ne_cz, sy=ne_sy, run_axis="x", sx_pad=3.28, sz_pad=1.42,
            n_courses=4, n_cols=2, seed_tag=258, curb_minus=False, curb_plus=True, curb_w=0.18,
        )
        c_pads = 11
        c_x0, c_x1 = cw_x + 5.64, cas_x - 7.16
        c_step = (c_x1 - c_x0) / float(c_pads)
        for p_i in range(c_pads):
            lx_c = c_x0 + (p_i + 0.5) * c_step
            taper_c = min(1.0, min(lx_c - c_x0, c_x1 - lx_c) / 3.0)
            lz_c = cas_z + 0.15 * math.sin((lx_c - cw_x) * 0.25) * taper_c
            ly_c = float(sample_terrain_height(lx_c, lz_c))
            _emit_paver_pad(
                cx=lx_c, cz=lz_c, sy=ly_c, run_axis="x", sx_pad=c_step - 0.04, sz_pad=2.52,
                n_courses=3, n_cols=3, seed_tag=260 + p_i, curb_w=0.18,
            )

    def _update_overworld_npc_visuals(self, px: float, pz: float, dt_s: float = 0.016, force: bool = False) -> None:
        """Stream overworld NPC rigs in/out around the player (~2 Hz): spawn inside NPC_SPAWN_RANGE, destroy outside
        NPC_DESPAWN_RANGE (hysteresis), and rebuild a rig whose NPC has moved (the travelling jester)."""
        self._ow_npc_accum += dt_s
        if not force and self._ow_npc_accum < NPC_STREAM_PERIOD:
            return
        self._ow_npc_accum = 0.0
        live = self._ow_npc_by_id
        for npc in getattr(self.data, "overworld_npcs", ()):
            d2 = (npc.x - px) ** 2 + (npc.z - pz) ** 2
            vis = live.get(npc.npc_id)
            if vis is not None:
                moved = abs(vis.root.x - npc.x) > 0.01 or abs(vis.root.z - npc.z) > 0.01
                if moved or d2 > NPC_DESPAWN_RANGE * NPC_DESPAWN_RANGE:
                    self._drop_overworld_npc_visual(npc.npc_id)
                    vis = None
            if vis is None and d2 <= NPC_SPAWN_RANGE * NPC_SPAWN_RANGE:
                vis = TownsfolkVisual(npc, self.root, self._npc_ui_root)
                live[npc.npc_id] = vis
                self._overworld_npc_visuals.append(vis)

    def _drop_overworld_npc_visual(self, npc_id: str) -> None:
        vis = self._ow_npc_by_id.pop(npc_id, None)
        if vis is None:
            return
        if vis in self._overworld_npc_visuals:
            self._overworld_npc_visuals.remove(vis)
        if hasattr(self._npc_ui_root, "remove_plate"):
            self._npc_ui_root.remove_plate(vis.plate)
        vis.destroy_all()

    def _shop_sign_glyph(self, piv: Entity, kind: str, sx: float, sy: float, sz: float, offset_x: float = 0.085) -> None:
        """Small boxy emblem (both faces) on a shop sign board centred at local (sx, sy, sz); every layer >= 0.01 proud."""
        cream, gold, brown, dark = (238, 228, 200), (222, 182, 78), (150, 100, 62), (52, 40, 34)
        for side in (-1.0, 1.0):
            fx = sx + side * offset_x
            if kind == "tailor":      # spool of thread + needle (spool Y clear of caps; needle stepped proud in X)
                self._box((fx, sy, sz), (0.02, 0.29, 0.10), cream, parent=piv)
                self._box((fx, sy + 0.17, sz), (0.02, 0.05, 0.26), gold, parent=piv)
                self._box((fx, sy - 0.17, sz), (0.02, 0.05, 0.26), gold, parent=piv)
                self._box((fx + side * 0.03, sy, sz + 0.20), (0.02, 0.40, 0.025), (196, 200, 212), parent=piv, rot_x=24.0)
            elif kind == "tanner":    # stretched hide
                self._box((fx, sy, sz), (0.02, 0.28, 0.40), brown, parent=piv)
                for dz_, dy_ in ((-0.22, 0.17), (0.22, 0.17), (-0.22, -0.17), (0.22, -0.17)):
                    self._box((fx, sy + dy_, sz + dz_), (0.02, 0.10, 0.10), brown, parent=piv)
            elif kind == "lodge":     # antlers over a pine
                self._box((fx, sy - 0.08, sz), (0.02, 0.24, 0.05), cream, parent=piv)
                for sgn in (-1.0, 1.0):
                    self._box((fx, sy + 0.10, sz + sgn * 0.14), (0.02, 0.24, 0.04), cream, parent=piv, rot_x=sgn * 28.0)
                    self._box((fx, sy + 0.20, sz + sgn * 0.24), (0.02, 0.12, 0.04), cream, parent=piv, rot_x=sgn * 52.0)
            elif kind == "bank":      # three stacked gold coins under a single standing one
                for i, w in enumerate((0.36, 0.32, 0.28)):
                    self._box((fx, sy - 0.14 + i * 0.075, sz), (0.02, 0.055, w), gold, parent=piv)
                self._box((fx, sy + 0.12, sz), (0.02, 0.14, 0.14), gold, parent=piv, rot_x=45.0)
                self._box((fx + side * 0.02, sy + 0.12, sz), (0.02, 0.07, 0.04), dark, parent=piv)
            else:                     # anvil
                self._box((fx, sy - 0.06, sz), (0.02, 0.10, 0.34), dark, parent=piv)
                self._box((fx, sy + 0.04, sz), (0.02, 0.10, 0.22), dark, parent=piv)
                self._box((fx, sy + 0.14, sz), (0.02, 0.07, 0.44), (86, 90, 100), parent=piv)

    def _build_shop_exteriors(self) -> None:
        """Dress the shops and the bank: hanging signs on Crownwatch townhouses 1, 3 and 4, and the two stand-alone
        cabins (trapper's lodge in Boreal Taiga, the Deepforge in the Dwarven Mountains)."""
        from world.shop_sites import SHOP_SITES

        iron, timber, timber_mid = (46, 48, 54), (66, 46, 30), (112, 74, 46)
        board_rgb = {"tailor": (96, 54, 112), "tanner": (122, 82, 50), "lodge": (52, 82, 70), "forge": (86, 44, 36),
                     "bank": (30, 74, 60)}
        for site in SHOP_SITES:
            x, z = site.x, site.z
            y = float(sample_terrain_height(x, z))
            piv = Entity(parent=self._static_parent(x, z), position=(x, y, z), rotation_y=site.rot_deg)
            if site.kind == "townhouse":
                width, depth = (5.4, 4.5) if site.house_index == 1 else (5.2, 4.4)
                hz1 = depth * 0.5
                sx = -(width * 0.5 - 0.14)
                self._box((sx, 2.30, hz1 + 0.13), (0.12, 0.30, 0.06), iron, parent=piv)
                self._box((sx, 2.30, hz1 + 0.52), (0.06, 0.06, 0.86), iron, parent=piv)
                for cz in (hz1 + 0.30, hz1 + 0.74):
                    self._box((sx, 2.17, cz), (0.02, 0.22, 0.02), iron, parent=piv)
                self._box((sx, 1.84, hz1 + 0.52), (0.07, 0.46, 0.74), timber_mid, parent=piv)
                for side in (-1.0, 1.0):
                    self._box((sx + side * 0.055, 1.84, hz1 + 0.52), (0.02, 0.38, 0.62), board_rgb[site.key], parent=piv)
                self._shop_sign_glyph(piv, site.key, sx, 1.84, hz1 + 0.52, offset_x=0.085)
                continue
            # Stand-alone cabin (`_add_cabin` puts its door on local -Z, so rotate +180° to face `site.rot_deg` +Z)
            # with a standing signboard to the left of the stoop.
            if not site.existing:
                self._add_cabin(x, z, rot_deg=site.rot_deg + 180.0, snow_roof=(site.kind == "lodge"))
            wx, wz = self._local_to_world(x, z, site.rot_deg, -1.75, 1.9)
            wy = float(sample_terrain_height(wx, wz))
            sp = Entity(parent=self._static_parent(wx, wz), position=(wx, wy, wz), rotation_y=site.rot_deg + 90.0)
            for oz in (-0.34, 0.34):                                      # sign faces the door's direction
                self._box((0.0, 0.62, oz), (0.09, 1.24, 0.09), timber, parent=sp)
            self._box((0.0, 1.10, 0.0), (0.07, 0.50, 0.84), board_rgb[site.key], parent=sp)
            self._box((0.0, 1.38, 0.0), (0.12, 0.06, 0.96), timber, parent=sp)
            self._shop_sign_glyph(sp, site.key, 0.0, 1.10, 0.0, offset_x=0.055)
            if site.kind == "forge":
                piv_u = Entity(parent=self._static_parent(x, z, emissive=True), position=(x, y, z), rotation_y=site.rot_deg)
                ax, az = 1.9, 1.7                                        # outdoor anvil and a glowing coal basket
                agy = float(sample_terrain_height(*self._local_to_world(x, z, site.rot_deg, ax, az))) - y
                self._box((ax, agy + 0.24, az), (0.46, 0.48, 0.50), (66, 62, 60), parent=piv)
                self._box((ax, agy + 0.56, az), (0.62, 0.16, 0.34), (44, 46, 54), parent=piv)
                self._box((ax, agy + 0.22, az + 0.9), (0.5, 0.44, 0.5), (60, 52, 48), parent=piv)
                self._box((ax, agy + 0.47, az + 0.9), (0.40, 0.06, 0.40), (255, 132, 44), parent=piv_u, emissive=True)

    @staticmethod
    def _local_to_world(x: float, z: float, rot_deg: float, lx: float, lz: float) -> tuple[float, float]:
        r = math.radians(rot_deg)
        return x + lz * math.sin(r) + lx * math.cos(r), z + lz * math.cos(r) - lx * math.sin(r)

    def _add_auction_house_dressing(self, x: float, z: float, rot_deg: float, width: float, depth: float) -> None:
        """Dress townhouse 0 as the Auction House: a gavel hanging sign by the door and a lot notice board in front.

        All coordinates are local to the house (+Z = door face). Every added surface stands >= 0.01 proud of what
        it rests on so the world Z-fight audit (0.006) stays clean.
        """
        y = float(sample_terrain_height(x, z))
        piv = Entity(parent=self._static_parent(x, z), position=(x, y, z), rotation_y=rot_deg)
        iron = (46, 48, 54)
        timber = (66, 46, 30)
        timber_mid = (112, 74, 46)
        brass = (218, 178, 72)
        parchment = (232, 218, 182)
        hz1 = depth * 0.5

        # Hanging gavel sign on an iron bracket at the north (-X local) corner, clear of the left window & shutters.
        sx = -(width * 0.5 - 0.14)
        self._box((sx, 2.30, hz1 + 0.13), (0.12, 0.30, 0.06), iron, parent=piv)           # wall plate
        self._box((sx, 2.30, hz1 + 0.52), (0.06, 0.06, 0.86), iron, parent=piv)           # projecting arm
        for cz in (hz1 + 0.30, hz1 + 0.74):
            self._box((sx, 2.17, cz), (0.02, 0.22, 0.02), iron, parent=piv)               # chains
        self._box((sx, 1.84, hz1 + 0.52), (0.07, 0.46, 0.74), timber_mid, parent=piv)     # sign board
        for side in (-1.0, 1.0):
            fx = sx + side * 0.055
            self._box((fx, 1.84, hz1 + 0.52), (0.02, 0.38, 0.62), brass, parent=piv)      # gilt panel
            ex = sx + side * 0.085
            self._box((ex, 1.94, hz1 + 0.52), (0.02, 0.12, 0.28), timber, parent=piv)     # gavel head
            self._box((ex, 1.76, hz1 + 0.52), (0.02, 0.26, 0.06), timber, parent=piv)     # gavel handle

        # Lot notice board on two posts in front of the house, south of the stoop, facing the street.
        bx, bz = width * 0.5 - 0.70, hz1 + 1.40
        wx = x + bz * math.sin(math.radians(rot_deg)) + bx * math.cos(math.radians(rot_deg))
        wz = z + bz * math.cos(math.radians(rot_deg)) - bx * math.sin(math.radians(rot_deg))
        gy = float(sample_terrain_height(wx, wz)) - y
        for px_o in (-0.52, 0.52):
            self._box((bx + px_o, gy + 0.78, bz), (0.10, 1.56, 0.10), timber, parent=piv)
        self._box((bx, gy + 1.28, bz), (1.20, 0.86, 0.08), timber_mid, parent=piv)
        self._box((bx, gy + 1.78, bz), (1.40, 0.07, 0.30), timber, parent=piv)            # little roof cap
        card_cols = ((232, 218, 182), (222, 206, 164), (236, 226, 196), (226, 212, 172))
        seal_cols = ((176, 44, 48), (44, 84, 170), (212, 160, 60), (176, 44, 48))
        for i, (cdx, cdy) in enumerate(((-0.34, 0.22), (0.14, 0.26), (-0.18, -0.20), (0.34, -0.14))):
            cz = bz + 0.04 + 0.015
            self._box((bx + cdx, gy + 1.28 + cdy, cz), (0.30, 0.34, 0.02), card_cols[i], parent=piv)
            self._box((bx + cdx, gy + 1.28 + cdy + 0.10, cz + 0.03), (0.07, 0.07, 0.02), seal_cols[i], parent=piv)
            self._box((bx + cdx, gy + 1.28 + cdy - 0.04, cz + 0.03), (0.20, 0.02, 0.02), (96, 80, 60), parent=piv)

    def _build_crownwatch_village(self, rng: np.random.Generator) -> None:
        """Build Crownwatch Village: staggered stone walkways, 6 Tudor townhouses, fences, market & red/blue pennants."""
        cw_x, cw_z = CROWNWATCH_CENTER
        cas_x, cas_z = CASTLE_EXTERIOR_CENTER
        timber = (76, 52, 34)
        stone = (128, 134, 142)
        stone_d = (86, 92, 100)
        flag_red = (206, 44, 44)
        flag_blue = (34, 96, 198)
        roof_slate = (102, 122, 142)
        roof_moss = (94, 122, 92)
        roof_brown = (132, 98, 76)

        # 1. Staggered gray flagstone main street (N-S), Town Square & East Castle walkway
        self._add_crownwatch_stone_walkways(cw_x, cw_z, cas_x, cas_z)

        # 2. Low wooden split-rail fences flanking the south cobblestone approach (like a classic village lane)
        for side_x in (-3.2, 3.2):
            for fz in (-18.0, -14.5, -11.0, -7.5):
                fx = cw_x + side_x
                fz_w = cw_z + fz
                fy = float(sample_terrain_height(fx, fz_w))
                self._box((fx, fy + 0.52, fz_w), (0.18, 1.05, 0.18), timber)
                if fz < -8.0:
                    self._box((fx, fy + 0.72, fz_w + 1.75), (0.12, 0.14, 3.5), timber)
                    self._box((fx, fy + 0.36, fz_w + 1.75), (0.12, 0.14, 3.5), timber)

        # 3. Six varied two-story half-timbered Tudor townhouses + Crownwatch Library & Stone Temple
        houses = (
            (-8.5, -10.0, 90.0, roof_brown, 5.2, 4.4, "red"),
            (8.5, -9.5, -90.0, roof_moss, 5.4, 4.5, "blue"),
            (9.2, 1.5, -94.0, roof_moss, 5.6, 4.6, "red"),
            (-8.2, 10.5, 92.0, roof_slate, 5.2, 4.4, "red"),
            (8.4, 10.8, -88.0, roof_brown, 5.2, 4.4, "blue"),
            (0.0, 15.5, 180.0, (54, 88, 152), 6.8, 5.2, "both"),  # Crownwatch Library (North Hall)
        )
        for h_idx, (hx, hz, hrot, rcol, hw, hd, pen) in enumerate(houses):
            self._add_medieval_townhouse(cw_x + hx, cw_z + hz, hrot, rcol, width=hw, depth=hd, pennant=pen, variant=h_idx)

        # Townhouse 0 is the Crownwatch Auction House (no interior yet; the auctioneer works the stoop).
        from assets.npcs.townsfolk import AUCTION_HOUSE_OFFSET, AUCTION_HOUSE_ROT_DEG

        self._add_auction_house_dressing(
            cw_x + AUCTION_HOUSE_OFFSET[0], cw_z + AUCTION_HOUSE_OFFSET[1], AUCTION_HOUSE_ROT_DEG,
            width=houses[0][4], depth=houses[0][5],
        )

        # Crownwatch Temple: dedicated pale-limestone sanctuary with colonnade portico & spire facing East onto the Square
        self._add_crownwatch_temple_exterior(cw_x - 9.2, cw_z + 0.5)

        # Crownwatch Castle: spired grey-stone & Tudor royal stronghold in the eastern wooded clearing behind town
        self._add_crownwatch_castle_exterior(cas_x, cas_z)
        # Walled Royal Garden behind the castle (sealed: visible over the walls / through grilles, not enterable)
        for gf in emit_castle_garden(self._box, cas_x, cas_z, lambda x, z: float(sample_terrain_height(x, z))):
            emit_fountain_stone(self._box, gf.x, gf.y, gf.z, scale=gf.scale, tiers=gf.tiers)

        # 4. Central two-tier stone town fountain (animated water rigs spawned in _build_dynamic_overworld_fx)
        f_x, f_z = cw_x, cw_z + 1.0
        f_y = float(sample_terrain_height(f_x, f_z))
        emit_fountain_stone(self._box, f_x, f_y, f_z, tiers=2)

        # 5. Tall Red & Blue Heraldic Pennant Poles flanking the South entrance & Square
        for px_o, pz_o, pcol in (
            (-3.8, -19.5, flag_red),
            (3.8, -19.5, flag_blue),
            (-4.6, -2.5, flag_blue),
            (4.6, -2.5, flag_red),
        ):
            px_w, pz_w = cw_x + px_o, cw_z + pz_o
            py_w = float(sample_terrain_height(px_w, pz_w))
            self._box((px_w, py_w + 2.25, pz_w), (0.14, 4.5, 0.14), timber)
            self._box((px_w + 0.68, py_w + 4.05, pz_w), (1.32, 0.44, 0.08), pcol)
            self._box((px_w, py_w + 2.65, pz_w + 0.22), (0.24, 0.30, 0.24), (255, 214, 96), emissive=True)

        # 6. Cozy village perimeter leafy trees (framing the hamlet nicely)
        for _ in range(26):
            tx_v = cw_x + float(rng.uniform(-44.0, 44.0))
            tz_v = cw_z + float(rng.uniform(-26.0, 26.0))
            if abs(tx_v - cw_x) < 16.5 and abs(tz_v - cw_z) < 22.0:
                continue
            if abs(tx_v - cw_x) < 6.5 and tz_v < cw_z:
                continue
            if abs(tz_v - (cw_z + 1.0)) < 5.5 and tx_v < cw_x:
                continue
            if abs(tx_v - FAIRE_CENTER[0]) < 24.0 and abs(tz_v - FAIRE_CENTER[1]) < 18.0:
                continue
            if math.hypot(tx_v - cas_x, tz_v - cas_z) < 11.8:
                continue
            if cw_x <= tx_v <= cas_x and abs(tz_v - cas_z) < 4.4:
                continue
            if in_garden_footprint(tx_v, tz_v, cas_x, cas_z, margin=4.5):
                continue
            self._add_dark_forest_tree(
                tx_v,
                tz_v,
                sc=float(rng.uniform(0.75, 1.15)),
                rot_deg=float(rng.uniform(0.0, 360.0)),
                leaves=_VILLAGE_LEAVES,
            )
        # Frame the outer rim of the eastern castle clearing with stately woodland trees
        for c_tx, c_tz, c_sc, c_rot in (
            (cas_x - 3.0, cas_z + 12.6, 1.08, 28.0),
            (cas_x + 4.0, cas_z + 13.8, 1.16, 112.0),  # kept clear of the walled Royal Garden's walls & grilles
            (cas_x + 23.0, cas_z + 12.5, 1.22, 196.0),
            (cas_x + 4.5, cas_z - 13.6, 1.14, 264.0),
            (cas_x - 3.2, cas_z - 12.4, 1.04, 318.0),
        ):
            self._add_dark_forest_tree(c_tx, c_tz, sc=c_sc, rot_deg=c_rot, leaves=_VILLAGE_LEAVES)

    def _build_medieval_faire(self, rng: np.random.Generator) -> None:
        """Build the Grand Merchant Faire between Crownwatch Village and the Dark Forest.

        Features a dirt & gravel faire road, a richly draped open-sided Weapon Pavilion,
        a blue-and-white striped conical round pavilion, a red-and-white scalloped marquee,
        an apothecary curio stall lined with colorful bottles, canvas A-frame tents,
        trestle tables, barrels, banner poles, and a leafy meadow tree border.
        """
        fx, fz = FAIRE_CENTER
        timber = (86, 58, 36)
        timber_d = (62, 42, 26)
        wood_table = (128, 86, 50)
        cream = (238, 230, 212)
        canvas_tan = (214, 198, 168)
        royal_blue = (38, 82, 186)
        crimson = (176, 36, 46)
        burgundy = (124, 24, 42)
        teal = (58, 118, 128)
        saffron = (232, 152, 52)
        gold = (224, 182, 68)
        steel = (194, 206, 222)

        def _h(x: float, z: float) -> float:
            return float(sample_terrain_height(x, z))

        # 1. The faire trade road (from just east of the Faire to Dark Forest) and its central plaza are
        # painted by the terrain shader (`FAIRE_ROAD_STYLE`), so they need no geometry here.

        # Low timber posts & guide ropes lining the western faire approach
        for side_z in (-2.5, 2.5):
            for px_off in (-29.0, -25.5, -22.0, -18.5, -15.0):
                px = fx + px_off
                pz = fz + side_z
                py = _h(px, pz)
                self._box((px, py + 0.48, pz), (0.14, 0.96, 0.14), timber)
                if px_off in (-29.0, -25.5, -22.0, -18.5):
                    py_next = _h(px + 3.5, pz)
                    self._box((px + 1.75, 0.5 * (py + py_next) + 0.70, pz), (3.5, 0.07, 0.07), canvas_tan)

        # Tall heraldic banner poles welcoming travelers from both directions
        for bx, bz, bcol in (
            (fx - 15.5, fz - 3.1, royal_blue),
            (fx - 15.5, fz + 3.1, crimson),
            (fx + 15.5, fz - 3.1, crimson),
            (fx + 15.5, fz + 3.1, gold),
            (fx - 4.8, fz + 3.4, crimson),
            (fx + 4.8, fz + 3.4, gold),
        ):
            by = _h(bx, bz)
            self._box((bx, by + 2.35, bz), (0.14, 4.7, 0.14), timber_d)
            self._box((bx, by + 4.76, bz), (0.24, 0.24, 0.24), gold)
            self._box((bx + 0.58, by + 3.72, bz), (1.06, 1.48, 0.08), bcol)
            self._box((bx + 0.58, by + 3.72, bz + 0.056), (0.48, 0.48, 0.028), gold if bcol != gold else crimson)
            self._box((bx + 0.58, by + 3.72, bz - 0.056), (0.48, 0.48, 0.028), gold if bcol != gold else crimson)

        # 2. GRAND OPEN-SIDED WEAPON PAVILION (North-center — Master Garrick's stall, inspired by Photo #1)
        wx, wz = fx, fz + 6.4
        wy = _h(wx, wz)
        pw, pd, ph = 6.8, 4.2, 3.15
        # 4 corner timber posts + draped burgundy/crimson brocade curtains
        for sx in (-pw * 0.5 + 0.2, pw * 0.5 - 0.2):
            for sz in (-pd * 0.5 + 0.2, pd * 0.5 - 0.2):
                self._box((wx + sx, wy + ph * 0.5, wz + sz), (0.22, ph, 0.22), timber_d)
                # Richly draped patterned curtain folds wrapping each corner post
                self._box((wx + sx * 0.94, wy + ph * 0.48, wz + sz * 0.94), (0.58, ph - 0.18, 0.46), burgundy)
                self._box((wx + sx * 0.90, wy + ph * 0.48, wz + sz * 0.96), (0.22, ph - 0.28, 0.52), crimson)
                self._box((wx + sx * 0.92, wy + ph * 0.80, wz + sz * 0.92), (0.64, 0.24, 0.54), teal)
        # Teal-blue pitched pavilion roof + warm saffron/crimson brocade front valance + fringe
        self._box((wx, wy + ph + 0.18, wz), (pw + 0.45, 0.22, pd + 0.45), teal)
        self._box((wx, wy + ph + 0.52, wz), (pw * 0.68, 0.48, pd * 0.68), (72, 134, 142))
        self._box((wx, wy + ph + 0.88, wz), (pw * 0.32, 0.34, pd * 0.32), (88, 148, 152))
        self._box((wx, wy + ph + 1.15, wz), (0.22, 0.32, 0.22), gold)
        # Decorative saffron-orange & crimson valance across the front & sides
        self._box((wx, wy + ph - 0.16, wz - pd * 0.5 - 0.12), (pw + 0.18, 0.44, 0.12), saffron)
        self._box((wx, wy + ph - 0.14, wz - pd * 0.5 - 0.19), (pw - 0.4, 0.24, 0.04), crimson)
        self._box((wx, wy + ph - 0.45, wz - pd * 0.5 - 0.12), (pw + 0.1, 0.14, 0.08), teal)
        # Hanging woven tapestries along the back beam
        for tx_o, tcol in ((-1.7, burgundy), (0.0, teal), (1.7, crimson)):
            self._box((wx + tx_o, wy + 1.85, wz + pd * 0.5 - 0.14), (1.05, 1.55, 0.08), tcol)
            self._box((wx + tx_o, wy + 1.85, wz + pd * 0.5 - 0.19), (0.68, 0.26, 0.05), gold)
            self._box((wx + tx_o, wy + 1.38, wz + pd * 0.5 - 0.19), (0.78, 0.18, 0.05), cream)
        # Warm hanging pavilion lanterns (emissive!)
        for lx_o in (-2.4, 2.4):
            self._box((wx + lx_o, wy + ph - 0.58, wz - pd * 0.5 + 0.35), (0.26, 0.34, 0.26), (255, 212, 108), emissive=True)

        # Front wooden trestle display table (z = fz + 4.55, right in front of Master Garrick)
        tb_z = wz - 1.85
        self._box((wx, wy + 0.88, tb_z), (4.6, 0.14, 1.15), wood_table)
        for leg_x in (-1.9, 1.9):
            self._box((wx + leg_x, wy + 0.44, tb_z), (0.18, 0.88, 0.92), timber)
        self._box((wx, wy + 0.30, tb_z), (3.8, 0.12, 0.14), timber_d)
        # Display swords laid neatly across the weapon counter + wooden stands
        for sw_x, sw_len, guard_col in (
            (-1.55, 0.95, gold),
            (-0.55, 1.18, (182, 152, 74)),
            (0.50, 1.35, gold),
            (1.55, 1.52, (162, 174, 190)),
        ):
            self._box((wx + sw_x, wy + 0.99, tb_z), (0.14, 0.08, 0.62), timber_d)
            self._box((wx + sw_x, wy + 1.06, tb_z + 0.08), (0.09, 0.05, sw_len), steel)
            self._box((wx + sw_x, wy + 1.06, tb_z - sw_len * 0.34), (0.34, 0.06, 0.08), guard_col)
            self._box((wx + sw_x, wy + 1.06, tb_z - sw_len * 0.48), (0.08, 0.06, 0.22), timber)
        # Small ironbound coin box on the table corner + barrel & stool beside it
        self._box((wx + 2.02, wy + 1.06, tb_z - 0.18), (0.38, 0.24, 0.28), (118, 128, 142))
        self._box((wx - 2.65, wy + 0.44, tb_z - 0.18), (0.76, 0.72, 0.76), (138, 92, 52), rot_z=90)
        self._box((wx - 2.65, wy + 0.16, tb_z - 0.18), (0.68, 0.26, 0.56), timber_d)
        self._box((wx + 2.68, wy + 0.44, tb_z - 0.35), (0.48, 0.09, 0.48), wood_table)
        self._box((wx + 2.68, wy + 0.22, tb_z - 0.35), (0.14, 0.44, 0.14), timber)

        # Back vertical weapon rack displaying tall greatswords behind Master Garrick
        self._box((wx, wy + 0.82, wz + 1.55), (3.4, 0.14, 0.42), timber)
        self._box((wx, wy + 1.52, wz + 1.62), (3.4, 0.12, 0.22), timber)
        for rx_o in (-1.2, -0.4, 0.4, 1.2):
            self._box((wx + rx_o, wy + 1.38, wz + 1.54), (0.11, 1.58, 0.06), steel)
            self._box((wx + rx_o, wy + 0.76, wz + 1.54), (0.42, 0.08, 0.08), gold)

        # 3. MADAME SYBIL'S FORTUNE TELLER CONICAL PAVILION (NW — starlit midnight-navy, celestial slate-blue & spherical crystal ball!)
        bx, bz = fx - 11.5, fz + 5.6
        by = _h(bx, bz)
        tent_r = 2.65
        wall_h = 2.25
        mystic_navy = (20, 32, 76)
        mystic_slate = (42, 72, 118)
        moon_silver = (204, 214, 232)
        for i in range(12):
            ang = i * (2.0 * math.pi / 12.0)
            # Leave front doorway panels (facing south toward the faire road) wide open!
            if i in (8, 9, 10):
                continue
            pcol = mystic_navy if i % 2 == 0 else mystic_slate
            # Alternate panel radius slightly so adjacent colored panels never Z-fight at seams
            r_off = tent_r + (0.018 if i % 2 else 0.0)
            px = bx + math.cos(ang) * r_off
            pz = bz + math.sin(ang) * r_off
            rot_y = -math.degrees(ang) + 90.0
            self._box((px, by + wall_h * 0.5, pz), (1.42, wall_h, 0.16), pcol, rot_y=rot_y)
            self._box((px, by + wall_h + 0.06, pz), (1.46, 0.22, 0.20), gold if i % 2 == 0 else moon_silver, rot_y=rot_y)
        # Conical striped mystic roof panels sloping up to the gilded celestial spire
        for i in range(12):
            ang = i * (2.0 * math.pi / 12.0)
            pcol = mystic_navy if i % 2 == 0 else mystic_slate
            rm = tent_r * 0.54
            rx = bx + math.cos(ang) * rm
            rz = bz + math.sin(ang) * rm
            rot_y = -math.degrees(ang) + 90.0
            y_off = 0.018 if i % 2 else 0.0
            self._box((rx, by + wall_h + 1.05 + y_off, rz), (1.34, 0.14, 3.15), pcol, rot_x=38.0, rot_y=rot_y)
        self._box((bx, by + wall_h + 2.25, bz), (0.18, 0.75, 0.18), timber_d)
        self._box((bx, by + wall_h + 2.68, bz), (0.34, 0.34, 0.34), gold, rot_y=45.0)
        # Inside the Fortune Teller tent: starlit navy rug, round fortune table & spherical Crystal Ball on a brass platform!
        self._box((bx, by + 0.04, bz - 0.35), (2.6, 0.06, 3.0), mystic_navy)
        self._box((bx, by + 0.05, bz - 0.35), (2.2, 0.06, 2.6), gold)
        self._box((bx, by + 0.06, bz - 0.35), (2.0, 0.06, 2.4), mystic_slate)
        # Lowered round velvet-draped table in front of Madame Sybil so she is clearly visible behind the crystal ball!
        cb_z = bz - 0.15
        self._box((bx, by + 0.28, cb_z), (0.30, 0.56, 0.30), timber_d)
        self._box((bx, by + 0.56, cb_z), (1.36, 0.10, 1.36), mystic_navy, rot_y=45.0)
        self._box((bx, by + 0.45, cb_z), (1.32, 0.18, 1.32), mystic_slate, rot_y=45.0)
        self._box((bx, by + 0.53, cb_z), (1.40, 0.05, 1.40), gold, rot_y=45.0)
        # Sculpted wooden-and-brass tiered pedestal platform (animated Crystal Ball spawned in _build_dynamic_overworld_fx)
        self._box((bx, by + 0.64, cb_z), (0.44, 0.07, 0.44), timber_d, rot_y=45.0)
        self._box((bx, by + 0.70, cb_z), (0.32, 0.08, 0.32), gold, rot_y=45.0)
        self._box((bx, by + 0.76, cb_z), (0.20, 0.06, 0.20), (186, 146, 52))
        # Warm mystic lantern hanging inside the doorway arch
        self._box((bx, by + wall_h - 0.28, bz - tent_r + 0.35), (0.26, 0.34, 0.26), (255, 224, 134), emissive=True)

        # 4. TOREN'S ARMOR VENDOR PAVILION (NE — red-and-white scalloped marquee outfitted with armor stands & helms!)
        mx, mz = fx + 11.8, fz + 6.0
        my = _h(mx, mz)
        mw, md, mh = 6.6, 4.2, 3.05
        # 4 sturdy timber corner posts + crimson/cream striped back & side curtains
        for sx in (-mw * 0.5 + 0.18, mw * 0.5 - 0.18):
            for sz in (-md * 0.5 + 0.18, md * 0.5 - 0.18):
                self._box((mx + sx, my + mh * 0.5, mz + sz), (0.22, mh, 0.22), timber_d)
        for seg in range(5):
            sx = mx - mw * 0.4 + seg * (mw * 0.2)
            col = crimson if seg % 2 == 0 else cream
            self._box((sx, my + mh * 0.5, mz + md * 0.5), (mw * 0.20, mh, 0.14), col)
        for seg in range(4):
            sz = mz - md * 0.375 + seg * (md * 0.25)
            col = crimson if seg % 2 == 0 else cream
            self._box((mx - mw * 0.5, my + mh * 0.5, sz), (0.14, mh, md * 0.25), col)
            self._box((mx + mw * 0.5, my + mh * 0.5, sz), (0.14, mh, md * 0.25), col)
        # Cream pitched marquee roof + gilded finial + crimson scalloped front valance + glowing lanterns
        self._box((mx, my + mh + 0.48, mz - md * 0.25), (mw + 0.42, 0.16, md * 0.64), cream, rot_x=-22.0)
        self._box((mx, my + mh + 0.48, mz + md * 0.25), (mw + 0.42, 0.16, md * 0.64), cream, rot_x=22.0)
        self._box((mx, my + mh + 1.02, mz), (mw + 0.30, 0.22, 0.38), cream)
        self._box((mx, my + mh + 1.24, mz), (0.22, 0.28, 0.22), gold)
        self._box((mx, my + mh - 0.08, mz - md * 0.5 - 0.08), (mw + 0.36, 0.40, 0.12), crimson)
        self._box((mx, my + mh - 0.34, mz - md * 0.5 - 0.10), (mw + 0.26, 0.14, 0.08), gold)
        for lx_o in (-2.3, 2.3):
            self._box((mx + lx_o, my + mh - 0.56, mz - md * 0.5 + 0.35), (0.26, 0.34, 0.26), (255, 212, 108), emissive=True)

        # Front wooden trestle armor counter (z = fz + 4.15, right in front of Toren!)
        mt_z = mz - 1.85
        self._box((mx, my + 0.88, mt_z), (4.6, 0.14, 1.15), wood_table)
        for leg_x in (-1.9, 1.9):
            self._box((mx + leg_x, my + 0.44, mt_z), (0.18, 0.88, 0.92), timber)
        self._box((mx, my + 0.30, mt_z), (3.8, 0.12, 0.14), timber_d)
        # Display armor wares on the counter: Steel Great Helm, Kettle Hat, folded Leather Gambeson, folded Cloth Mantle & coin box
        # 1) Steel Great Helm with brass cross
        self._box((mx - 1.55, my + 1.16, mt_z), (0.42, 0.44, 0.42), steel)
        self._box((mx - 1.55, my + 1.16, mt_z - 0.22), (0.34, 0.06, 0.04), gold)
        self._box((mx - 1.55, my + 1.16, mt_z - 0.22), (0.06, 0.38, 0.04), gold)
        # 2) Infantry Kettle Hat
        self._box((mx - 0.55, my + 1.12, mt_z), (0.40, 0.28, 0.40), (168, 178, 194))
        self._box((mx - 0.55, my + 1.00, mt_z), (0.64, 0.06, 0.64), (132, 142, 158))
        # 3) Folded Leather Gambeson + brass buckle
        self._box((mx + 0.48, my + 1.05, mt_z), (0.68, 0.22, 0.56), (142, 96, 56))
        self._box((mx + 0.48, my + 1.17, mt_z), (0.58, 0.06, 0.12), gold)
        # 4) Folded Royal-Blue Caster Mantle + coin box
        self._box((mx + 1.38, my + 1.04, mt_z + 0.08), (0.56, 0.20, 0.52), royal_blue)
        self._box((mx + 1.38, my + 1.15, mt_z + 0.08), (0.14, 0.04, 0.52), gold)
        self._box((mx + 2.02, my + 1.06, mt_z - 0.18), (0.38, 0.24, 0.28), (118, 128, 142))
        # Barrel & stool flanking Toren's counter (matching Garrick's stall)
        self._box((mx - 2.65, my + 0.44, mt_z - 0.18), (0.76, 0.72, 0.76), (138, 92, 52), rot_z=90)
        self._box((mx - 2.65, my + 0.16, mt_z - 0.18), (0.68, 0.26, 0.56), timber_d)
        self._box((mx + 2.68, my + 0.44, mt_z - 0.35), (0.48, 0.09, 0.48), wood_table)
        self._box((mx + 2.68, my + 0.22, mt_z - 0.35), (0.14, 0.44, 0.14), timber)

        # Back row of 3 wooden armor display stands behind Toren (Steel Plate, Leather Brigandine, Caster Robe)
        for st_x, body_c, acc_c, is_plate in (
            (-1.85, (186, 196, 212), gold, True),
            (0.0, (124, 52, 46), (212, 176, 78), False),
            (1.85, (52, 78, 146), gold, False),
        ):
            sz = mz + 1.48
            self._box((mx + st_x, my + 0.72, sz), (0.14, 1.44, 0.14), timber_d)
            self._box((mx + st_x, my + 0.08, sz), (0.56, 0.14, 0.56), timber)
            # Torso armor piece + shoulder crossbar
            self._box((mx + st_x, my + 1.24, sz), (0.68, 0.72, 0.36), body_c)
            self._box((mx + st_x, my + 1.02, sz), (0.72, 0.10, 0.40), acc_c)
            if is_plate:
                # Steel shoulder pauldrons + helm atop the stand!
                self._box((mx + st_x - 0.44, my + 1.46, sz), (0.24, 0.24, 0.30), (206, 216, 232))
                self._box((mx + st_x + 0.44, my + 1.46, sz), (0.24, 0.24, 0.30), (206, 216, 232))
                self._box((mx + st_x, my + 1.78, sz), (0.36, 0.36, 0.36), (196, 206, 222))
            else:
                self._box((mx + st_x - 0.42, my + 1.32, sz), (0.20, 0.42, 0.22), body_c)
                self._box((mx + st_x + 0.42, my + 1.32, sz), (0.20, 0.42, 0.22), body_c)

        # 5. APOTHECARY & CURIO OPEN PAVILION (SW — colorful glass bottles & shelves, Photo #1!)
        ax, az = fx - 8.5, fz - 6.4
        ay = _h(ax, az)
        aw, ad, ah = 5.4, 3.6, 2.85
        for sx in (-aw * 0.5 + 0.18, aw * 0.5 - 0.18):
            for sz in (-ad * 0.5 + 0.18, ad * 0.5 - 0.18):
                self._box((ax + sx, ay + ah * 0.5, az + sz), (0.18, ah, 0.18), timber_d)
                self._box((ax + sx * 0.94, ay + ah * 0.46, az + sz * 0.94), (0.46, ah - 0.16, 0.42), crimson)
        self._box((ax, ay + ah + 0.16, az), (aw + 0.35, 0.18, ad + 0.35), teal)
        self._box((ax, ay + ah + 0.46, az), (aw * 0.62, 0.42, ad * 0.62), (76, 138, 148))
        self._box((ax, ay + ah - 0.16, az + ad * 0.5 + 0.08), (aw + 0.16, 0.40, 0.10), saffron)
        # Front display table facing north onto the road, lined with varied stoppered potions, vials & elixirs!
        at_z = az + 1.55
        self._box((ax, ay + 0.84, at_z), (3.6, 0.12, 1.02), wood_table)
        self._box((ax - 1.45, ay + 0.42, at_z), (0.16, 0.84, 0.84), timber)
        self._box((ax + 1.45, ay + 0.42, at_z), (0.16, 0.84, 0.84), timber)
        faire_lit = self._static_parent(ax, at_z, emissive=False)
        faire_unlit = self._static_parent(ax, at_z, emissive=True)
        # 11 distinct alchemical bottles/vials staggered across the counter (facing north, yaw=180)
        table_bottles = (
            (-1.46, 0.18, "round_elixir", (198, 32, 42), (174, 132, 82), 1.05, 168.0, True, False),
            (-1.18, -0.14, "slender_vial", (44, 178, 92), (186, 146, 86), 1.10, 185.0, True, False),
            (-0.90, 0.22, "teardrop_draught", (46, 98, 224), (218, 178, 72), 1.02, 174.0, True, False),
            (-0.58, -0.10, "gourd_pot", (172, 54, 192), (168, 126, 78), 1.00, 192.0, True, False),
            (-0.26, 0.20, "broad_flask", (232, 168, 46), (206, 166, 74), 0.96, 178.0, False, True),
            (0.06, -0.16, "round_elixir", (204, 34, 38), (206, 166, 74), 1.12, 180.0, True, False),
            (0.38, 0.16, "crystal_decanter", (64, 198, 182), (222, 232, 242), 0.98, 165.0, True, False),
            (0.68, -0.14, "slender_vial", (238, 196, 56), (176, 134, 82), 1.06, 195.0, True, False),
            (0.94, 0.22, "apothecary_jar", (72, 158, 86), (154, 114, 72), 1.00, 175.0, False, True),
            (1.22, -0.12, "teardrop_draught", (166, 48, 178), (214, 174, 72), 0.96, 188.0, True, False),
            (1.48, 0.16, "squat_jug", (184, 96, 38), (164, 122, 74), 0.95, 162.0, False, True),
        )
        for bx_o, bz_o, b_style, b_rgb, st_rgb, b_sc, b_yaw, b_glow, b_lbl in table_bottles:
            add_bottle(
                faire_lit,
                faire_unlit,
                (ax + bx_o, ay + 0.90, at_z + bz_o),
                style=b_style,
                liquid_rgb=b_rgb,
                stopper_rgb=st_rgb,
                scale=b_sc,
                yaw_deg=b_yaw,
                glowing=b_glow,
                label=b_lbl,
            )
        # Back 3-tier apothecary curio shelf stocked with reagent jars, tall vials & elixirs + wooden barrel
        sh_x, sh_z = ax - 1.55, az - 1.25
        self._box((sh_x, ay + 1.05, sh_z - 0.14), (1.55, 2.10, 0.10), timber_d)
        self._box((sh_x - 0.74, ay + 1.05, sh_z + 0.04), (0.09, 2.10, 0.44), timber)
        self._box((sh_x + 0.74, ay + 1.05, sh_z + 0.04), (0.09, 2.10, 0.44), timber)
        shelf_lit = self._static_parent(sh_x, sh_z, emissive=False)
        shelf_unlit = self._static_parent(sh_x, sh_z, emissive=True)
        shelf_stock = (
            (0.62, (-0.48, "apothecary_jar", (142, 82, 48), False, True), (0.0, "squat_jug", (194, 124, 42), False, True), (0.48, "broad_flask", (54, 138, 84), False, True)),
            (1.22, (-0.50, "round_elixir", (196, 32, 38), True, False), (-0.16, "slender_vial", (56, 134, 224), True, False), (0.18, "gourd_pot", (226, 172, 48), True, False), (0.50, "tall_wine", (44, 118, 62), False, True)),
            (1.78, (-0.46, "teardrop_draught", (162, 54, 186), True, False), (0.0, "crystal_decanter", (72, 204, 192), True, False), (0.46, "apothecary_jar", (214, 148, 52), False, True)),
        )
        for sh_y, *items in shelf_stock:
            self._box((sh_x, ay + sh_y - 0.03, sh_z + 0.05), (1.50, 0.06, 0.42), wood_table)
            for ix, st_name, col_rgb, glw, lbl in items:
                add_bottle(
                    shelf_lit,
                    shelf_unlit,
                    (sh_x + ix, ay + sh_y, sh_z + 0.06),
                    style=st_name,
                    liquid_rgb=col_rgb,
                    scale=0.88,
                    yaw_deg=180.0 + ix * 18.0,
                    glowing=glw,
                    label=lbl,
                )
        self._box((ax + 2.25, ay + 0.40, at_z + 0.12), (0.68, 0.64, 0.68), (138, 92, 52), rot_z=90)
        self._box((ax, ay + ah - 0.50, az + ad * 0.5 - 0.25), (0.24, 0.30, 0.24), (255, 214, 112), emissive=True)

        # 5a. VESPERA'S TRINKET PAVILION (SW right next to Mireille — rich dark purple & bold gold!)
        vx, vz = fx - 16.0, fz - 6.4
        vy = _h(vx, vz)
        vw, vd, vh = 5.6, 3.8, 3.05
        dark_purple = (78, 28, 118)
        deep_plum = (52, 18, 84)
        bold_gold = (248, 198, 42)
        rich_amber = (224, 132, 34)
        for sx in (-vw * 0.5 + 0.18, vw * 0.5 - 0.18):
            for sz in (-vd * 0.5 + 0.18, vd * 0.5 - 0.18):
                self._box((vx + sx, vy + vh * 0.5, vz + sz), (0.20, vh, 0.20), timber_d)
                # Dark purple corner drapes tied with bold gold sashes
                self._box((vx + sx * 0.94, vy + vh * 0.48, vz + sz * 0.94), (0.50, vh - 0.16, 0.44), dark_purple)
                self._box((vx + sx * 0.90, vy + vh * 0.52, vz + sz * 0.92), (0.54, 0.22, 0.48), bold_gold)
        # Alternating dark purple, deep plum & bold gold roof stripes + tall pennant spire
        for seg in range(5):
            rx = vx - vw * 0.4 + seg * (vw * 0.2)
            rcol = (dark_purple, bold_gold, deep_plum, bold_gold, dark_purple)[seg]
            self._box((rx, vy + vh + 0.18, vz), (vw * 0.20, 0.22, vd + 0.42), rcol)
        self._box((vx, vy + vh + 0.56, vz), (vw * 0.64, 0.46, vd * 0.64), deep_plum)
        self._box((vx, vy + vh + 0.96, vz), (vw * 0.30, 0.36, vd * 0.30), bold_gold)
        self._box((vx, vy + vh + 1.48, vz), (0.14, 0.92, 0.14), timber_d)
        self._box((vx + 0.54, vy + vh + 1.72, vz), (0.98, 0.38, 0.08), dark_purple)
        # Bold gold & amber scalloped front valance facing the faire road
        self._box((vx, vy + vh - 0.14, vz + vd * 0.5 + 0.10), (vw + 0.22, 0.40, 0.12), dark_purple)
        self._box((vx, vy + vh - 0.14, vz + vd * 0.5 + 0.175), (vw - 0.36, 0.20, 0.04), bold_gold)
        self._box((vx, vy + vh - 0.41, vz + vd * 0.5 + 0.10), (vw + 0.14, 0.14, 0.08), rich_amber)
        # Glowing lanterns + hanging charm banners
        for lx_o in (-2.0, 2.0):
            self._box((vx + lx_o, vy + vh - 0.54, vz + vd * 0.5 - 0.22), (0.26, 0.32, 0.26), (255, 224, 96), emissive=True)
        # Front trinket display table covered in deep plum velvet cloth with necklaces, rings, medallions & charms!
        vt_z = vz + 1.55
        self._box((vx, vy + 0.84, vt_z), (3.8, 0.12, 1.04), wood_table)
        self._box((vx, vy + 0.92, vt_z), (3.4, 0.05, 0.86), deep_plum)
        self._box((vx - 1.55, vy + 0.42, vt_z), (0.16, 0.84, 0.84), timber)
        self._box((vx + 1.55, vy + 0.42, vt_z), (0.16, 0.84, 0.84), timber)

        # 1) Two slanted velvet necklace display stands with golden chains & jeweled pendants (left & right-center)
        for nx_o, gem_c in ((-1.15, (42, 108, 218)), (0.35, (198, 42, 52))):
            nx = vx + nx_o
            self._box((nx, vy + 1.12, vt_z - 0.06), (0.48, 0.42, 0.07), (44, 18, 68), rot_x=-26.0)
            # U-shaped golden chain draped over the slanted display board + diamond pendant
            self._box((nx - 0.12, vy + 1.16, vt_z + 0.01), (0.04, 0.24, 0.03), bold_gold, rot_x=-26.0)
            self._box((nx + 0.12, vy + 1.16, vt_z + 0.01), (0.04, 0.24, 0.03), bold_gold, rot_x=-26.0)
            self._box((nx, vy + 1.04, vt_z + 0.06), (0.24, 0.04, 0.03), bold_gold, rot_x=-26.0)
            self._box((nx, vy + 1.00, vt_z + 0.09), (0.12, 0.12, 0.05), gem_c, rot_x=-26.0, rot_z=45.0)

        # 2) Flat velvet ring tray with 3 tiny gold & silver rings (center-left)
        rx0 = vx - 0.42
        self._box((rx0, vy + 0.96, vt_z + 0.08), (0.68, 0.04, 0.42), (38, 16, 58))
        self._box((rx0, vy + 0.97, vt_z + 0.08), (0.72, 0.03, 0.46), gold)
        for r_off, r_metal, r_gem in (
            (-0.20, bold_gold, (226, 48, 56)),
            (0.0,   (208, 218, 232), (56, 178, 118)),
            (0.20,  bold_gold, (238, 168, 42)),
        ):
            # Hollow-looking miniature ring band standing slightly angled on the tray + tiny jewel crown
            self._box((rx0 + r_off, vy + 1.02, vt_z + 0.08), (0.11, 0.03, 0.11), r_metal)
            self._box((rx0 + r_off, vy + 1.04, vt_z + 0.08), (0.05, 0.035, 0.05), (38, 16, 58))
            self._box((rx0 + r_off, vy + 1.05, vt_z + 0.13), (0.05, 0.05, 0.05), r_gem)

        # 3) Flat bronze medallion, jade scarab amulet & coiled gold bracelet lying on the right side of the velvet cloth
        self._box((vx + 1.02, vy + 0.96, vt_z + 0.12), (0.26, 0.03, 0.26), (196, 152, 64), rot_y=22.0)
        self._box((vx + 1.02, vy + 0.98, vt_z + 0.12), (0.12, 0.03, 0.12), deep_plum, rot_y=22.0)
        self._box((vx + 1.38, vy + 0.97, vt_z - 0.06), (0.20, 0.05, 0.26), (48, 164, 114), rot_y=-16.0)
        self._box((vx + 1.38, vy + 0.96, vt_z + 0.22), (0.22, 0.04, 0.22), bold_gold)
        self._box((vx + 1.38, vy + 0.97, vt_z + 0.22), (0.12, 0.045, 0.12), deep_plum)
        # Back display board hung with flat hanging necklaces & medallions
        self._box((vx, vy + 1.48, vz - 1.45), (3.0, 1.45, 0.16), deep_plum)
        for bx_o, bcol in ((-1.0, bold_gold), (-0.35, rich_amber), (0.35, (186, 42, 48)), (1.0, bold_gold)):
            self._box((vx + bx_o, vy + 1.66, vz - 1.35), (0.24, 0.04, 0.04), gold)
            self._box((vx + bx_o, vy + 1.50, vz - 1.34), (0.18, 0.18, 0.06), bcol, rot_z=45.0)

        # 5b. CANTOR ORIN'S MAGIC WEAPONS PAVILION (SE opposite Toren — deep sapphire, silver & glowing arcane cyan!)
        mx, mz = fx + 10.5, fz - 6.4
        my = _h(mx, mz)
        mw, md, mh = 5.6, 3.8, 3.05
        sapphire = (34, 66, 138)
        midnight_blue = (22, 38, 86)
        arcane_silver = (206, 220, 238)
        arcane_cyan = (96, 214, 255)
        for sx in (-mw * 0.5 + 0.18, mw * 0.5 - 0.18):
            for sz in (-md * 0.5 + 0.18, md * 0.5 - 0.18):
                self._box((mx + sx, my + mh * 0.5, mz + sz), (0.20, mh, 0.20), timber_d)
                self._box((mx + sx * 0.94, my + mh * 0.48, mz + sz * 0.94), (0.48, mh - 0.18, 0.42), sapphire)
                self._box((mx + sx * 0.90, my + mh * 0.52, mz + sz * 0.92), (0.52, 0.20, 0.46), arcane_silver)
        # Striped sapphire, silver & midnight roof + tall spire pennant
        for seg in range(5):
            rx = mx - mw * 0.4 + seg * (mw * 0.2)
            rcol = (sapphire, arcane_silver, midnight_blue, arcane_silver, sapphire)[seg]
            self._box((rx, my + mh + 0.18, mz), (mw * 0.20, 0.22, md + 0.42), rcol)
        self._box((mx, my + mh + 0.56, mz), (mw * 0.62, 0.44, md * 0.62), midnight_blue)
        self._box((mx, my + mh + 0.94, mz), (mw * 0.28, 0.34, md * 0.28), sapphire)
        self._box((mx, my + mh + 1.46, mz), (0.14, 0.90, 0.14), timber_d)
        self._box((mx + 0.52, my + mh + 1.70, mz), (0.96, 0.36, 0.08), sapphire)
        # Front valance facing the faire road (+Z)
        self._box((mx, my + mh - 0.14, mz + md * 0.5 + 0.10), (mw + 0.22, 0.38, 0.12), sapphire)
        self._box((mx, my + mh - 0.14, mz + md * 0.5 + 0.175), (mw - 0.38, 0.18, 0.04), arcane_silver)
        self._box((mx, my + mh - 0.38, mz + md * 0.5 + 0.10), (mw + 0.10, 0.10, 0.08), arcane_cyan, emissive=True)
        # Glowing arcane crystal lanterns
        for lx_o in (-2.0, 2.0):
            self._box((mx + lx_o, my + mh - 0.54, mz + md * 0.5 - 0.22), (0.24, 0.32, 0.24), arcane_cyan, emissive=True)
        # Front counter with sapphire runner & resting display stave + focus crystals
        mt_z = mz + 1.55
        self._box((mx, my + 0.84, mt_z), (3.8, 0.12, 1.02), wood_table)
        self._box((mx, my + 0.92, mt_z), (3.3, 0.05, 0.82), midnight_blue)
        self._box((mx - 1.55, my + 0.42, mt_z), (0.16, 0.84, 0.82), timber)
        self._box((mx + 1.55, my + 0.42, mt_z), (0.16, 0.84, 0.82), timber)
        # Horizontal display stave resting on brass cradles on the front table
        self._box((mx - 0.35, my + 1.04, mt_z + 0.06), (1.75, 0.08, 0.08), (104, 68, 42))
        self._box((mx + 0.56, my + 1.04, mt_z + 0.06), (0.18, 0.18, 0.18), arcane_cyan, emissive=True)
        # Recharging crystal orb pedestal on the right edge of the counter
        self._box((mx + 1.28, my + 1.02, mt_z - 0.04), (0.34, 0.14, 0.34), (196, 162, 72))
        self._box((mx + 1.28, my + 1.22, mt_z - 0.04), (0.24, 0.24, 0.24), arcane_cyan, emissive=True)
        # Standing timber staff rack along the back of the pavilion displaying wooden & crystal-tipped staves
        self._box((mx, my + 0.12, mz - 1.38), (3.0, 0.18, 0.48), timber_d)
        self._box((mx, my + 1.42, mz - 1.38), (3.0, 0.14, 0.18), timber)
        for sx_o, is_magic in ((-1.05, False), (-0.35, True), (0.35, False), (1.05, True)):
            shaft_c = (86, 56, 36) if is_magic else (142, 102, 62)
            self._box((mx + sx_o, my + 1.12, mz - 1.34), (0.09, 2.02, 0.09), shaft_c)
            if is_magic:
                self._box((mx + sx_o, my + 2.16, mz - 1.34), (0.16, 0.12, 0.16), (218, 178, 72))
                self._box((mx + sx_o, my + 2.30, mz - 1.34), (0.18, 0.20, 0.18), arcane_cyan, emissive=True)
            else:
                self._box((mx + sx_o, my + 2.10, mz - 1.34), (0.12, 0.10, 0.12), (186, 150, 74))

        # 5b2. CAPTAIN VANE'S MERCENARY PAVILION (SE beside Cantor Orin — weathered iron-crimson & brass!)
        vx_m, vz_m = fx + 17.8, fz - 6.4
        vy_m = _h(vx_m, vz_m)
        vw_m, vd_m, vh_m = 5.4, 3.8, 3.05
        merc_crimson = (132, 34, 38)
        merc_charcoal = (44, 44, 52)
        merc_brass = (206, 162, 66)
        for sx in (-vw_m * 0.5 + 0.18, vw_m * 0.5 - 0.18):
            for sz in (-vd_m * 0.5 + 0.18, vd_m * 0.5 - 0.18):
                self._box((vx_m + sx, vy_m + vh_m * 0.5, vz_m + sz), (0.20, vh_m, 0.20), timber_d)
                self._box((vx_m + sx * 0.94, vy_m + vh_m * 0.48, vz_m + sz * 0.94), (0.46, vh_m - 0.18, 0.40), merc_charcoal)
        for seg in range(5):
            rx = vx_m - vw_m * 0.4 + seg * (vw_m * 0.2)
            rcol = (merc_crimson, merc_charcoal, merc_crimson, merc_charcoal, merc_crimson)[seg]
            self._box((rx, vy_m + vh_m + 0.18, vz_m), (vw_m * 0.20 - 0.01, 0.22, vd_m + 0.42), rcol)
        self._box((vx_m, vy_m + vh_m + 0.56, vz_m), (vw_m * 0.60, 0.42, vd_m * 0.60), merc_charcoal)
        self._box((vx_m, vy_m + vh_m + 1.38, vz_m), (0.14, 0.86, 0.14), timber_d)
        self._box((vx_m + 0.52, vy_m + vh_m + 1.62, vz_m), (0.94, 0.34, 0.08), merc_crimson)
        # Front valance & crossed-axe emblem
        self._box((vx_m, vy_m + vh_m - 0.14, vz_m + vd_m * 0.5 + 0.10), (vw_m + 0.20, 0.36, 0.12), merc_crimson)
        self._box((vx_m, vy_m + vh_m - 0.14, vz_m + vd_m * 0.5 + 0.175), (vw_m - 0.42, 0.14, 0.04), merc_brass)
        # Contract counter with ledger & inkwell
        vt_z = vz_m + 1.52
        self._box((vx_m, vy_m + 0.84, vt_z), (3.6, 0.12, 0.98), wood_table)
        self._box((vx_m - 1.48, vy_m + 0.42, vt_z), (0.16, 0.84, 0.78), timber)
        self._box((vx_m + 1.48, vy_m + 0.42, vt_z), (0.16, 0.84, 0.78), timber)
        self._box((vx_m - 0.45, vy_m + 0.94, vt_z), (0.64, 0.08, 0.46), (226, 212, 178))  # recruitment ledger
        self._box((vx_m + 0.85, vy_m + 1.00, vt_z), (0.48, 0.24, 0.34), (96, 62, 34))     # coin lockbox
        self._box((vx_m + 0.85, vy_m + 1.06, vt_z + 0.18), (0.12, 0.08, 0.04), merc_brass)
        # Rear weapon rack with a barbarian battle-axe & rogue twin daggers
        self._box((vx_m, vy_m + 0.12, vz_m - 1.38), (2.8, 0.18, 0.46), timber_d)
        self._box((vx_m, vy_m + 1.38, vz_m - 1.38), (2.8, 0.14, 0.18), timber)
        self._box((vx_m - 0.65, vy_m + 1.12, vz_m - 1.34), (0.10, 1.95, 0.10), (92, 62, 36))
        self._box((vx_m - 0.65, vy_m + 1.92, vz_m - 1.34), (0.58, 0.42, 0.08), (186, 194, 206))
        self._box((vx_m + 0.55, vy_m + 1.10, vz_m - 1.34), (0.08, 0.92, 0.08), (176, 188, 210), rot_z=18.0)
        self._box((vx_m + 0.92, vy_m + 1.10, vz_m - 1.34), (0.08, 0.92, 0.08), (176, 188, 210), rot_z=-18.0)

        # 5c. Merchant Horses' Grazing Area (South paddock around 62, 1, 180 — well clear of Cantor Orin's pavilion!)
        hx, hz = fx + 1.5, fz - 14.2
        hy = _h(hx, hz)
        self._box((hx - 2.2, hy + 0.52, hz), (0.16, 1.04, 0.16), timber_d)
        self._box((hx + 2.2, hy + 0.52, hz), (0.16, 1.04, 0.16), timber_d)
        self._box((hx, hy + 0.92, hz), (4.7, 0.14, 0.14), timber)
        # Wooden water trough with clear blue water beside the hitching rail
        self._box((hx + 3.4, hy + 0.28, hz - 0.4), (1.45, 0.52, 0.72), timber)
        self._box((hx + 3.4, hy + 0.46, hz - 0.4), (1.25, 0.14, 0.52), (68, 168, 224))
        # Stacked hay bales for the grazing horses
        self._box((hx - 3.2, hy + 0.32, hz - 1.2), (0.95, 0.62, 0.72), (206, 174, 78), rot_y=14.0)
        self._box((hx - 2.4, hy + 0.30, hz - 1.7), (0.85, 0.58, 0.68), (196, 164, 72), rot_y=-12.0)

        # 6. Lush greenwood tree border framing the outer Faire clearing (keeping road & tents wide open)
        for angle_deg in range(0, 360, 20):
            rad = math.radians(angle_deg)
            rx = fx + math.cos(rad) * 24.5 + float(rng.uniform(-2.2, 2.2))
            rz = fz + math.sin(rad) * 16.5 + float(rng.uniform(-1.8, 1.8))
            if abs(rz - fz) < 4.6 or math.hypot(rx - (fx + 1.0), rz - (fz - 15.5)) < 9.5:
                continue
            self._add_dark_forest_tree(
                rx,
                rz,
                sc=float(rng.uniform(0.78, 1.12)),
                rot_deg=float(rng.uniform(0.0, 360.0)),
                leaves=_VILLAGE_LEAVES,
            )

    def _build_tomb_facade(self) -> None:
        """Build the Petra / Indiana Jones-styled Sunken Sun Tomb entrance via the shared exterior builder."""
        tx, tz = TOMB_EXTERIOR_CENTER
        ty = float(sample_terrain_height(tx, tz - 1.8)) - 0.12
        piv = Entity(parent=self._static_parent(tx, tz, emissive=False), position=(tx, ty, tz))
        piv_u = Entity(parent=self._static_parent(tx, tz, emissive=True), position=(tx, ty, tz))
        emit_sun_tomb_exterior(self._make_exterior_emitter(piv, piv_u), include_flames=False)

    @staticmethod
    def _cinderstead_smolder_spots() -> list[tuple[float, float, float, float]]:
        cin_x, cin_z = CINDERSTEAD_CENTER
        spots: list[tuple[float, float | None, float, float]] = [
            (cin_x - 4.8, None, cin_z - 4.2, 0.85),
            (cin_x + 5.4, None, cin_z - 3.5, 0.95),
            (cin_x + 4.2, None, cin_z + 6.2, 0.90),
        ]
        for rx_o, rz_o, yaw_deg, hw, hd, _variant, burning in CINDERSTEAD_RUIN_SPECS:
            if not burning:
                continue
            hx, hz = cin_x + rx_o, cin_z + rz_o
            floor_y = float(sample_terrain_height(hx, hz)) + 0.98
            yr = math.radians(yaw_deg)
            for lx, lz, sc in ((-hw * 0.20, -hd * 0.12, 1.45), (hw * 0.22, hd * 0.14, 1.05)):
                sfx = hx + lx * math.cos(yr) + lz * math.sin(yr)
                sfz = hz - lx * math.sin(yr) + lz * math.cos(yr)
                spots.append((sfx, floor_y, sfz, sc))
        return [
            (sfx, floor_y if floor_y is not None else float(sample_terrain_height(sfx, sfz)), sfz, s_sc)
            for sfx, floor_y, sfz, s_sc in spots
        ]

    def _build_dynamic_overworld_fx(self) -> None:
        """Spawn all live/animated overworld FX entities that run outside static prop chunks."""
        # 1. Astral Realm Portal phantom fog gate & floating glyph monoliths
        ap_x, ap_z = ASTRAL_PORTAL_CENTER
        ap_y = float(sample_terrain_height(ap_x, ap_z)) - 0.08
        fog_anchor = Entity(parent=self._astral_portal_root, position=(ap_x, ap_y + 2.66, ap_z))
        astral_tex = _get_astral_fog_texture()
        fg_front = Entity(
            parent=fog_anchor,
            model="quad",
            texture=astral_tex,
            texture_scale=(1.25, 1.45),
            position=(0.0, 0.0, 0.10),
            scale=(2.32, 3.16, 1.0),
            color=color.rgba32(214, 166, 255, 224),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
        )
        fg_back = Entity(
            parent=fog_anchor,
            model="quad",
            texture=astral_tex,
            texture_scale=(1.55, 1.20),
            position=(0.0, 0.0, -0.10),
            scale=(2.20, 3.04, 1.0),
            color=color.rgba32(255, 228, 128, 188),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
        )
        fg_cross = Entity(
            parent=fog_anchor,
            model="quad",
            texture=astral_tex,
            texture_scale=(1.40, 1.35),
            position=(0.0, 0.0, 0.0),
            rotation_y=90.0,
            scale=(1.92, 2.96, 1.0),
            color=color.rgba32(228, 188, 255, 152),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
        )
        self._astral_fog_sheets = [fg_front, fg_back, fg_cross]
        for mi in range(8):
            mote = Entity(
                parent=fog_anchor,
                model="cube",
                scale=(0.11, 0.11, 0.11),
                color=color.rgb32(255, 226, 102) if mi % 2 == 0 else color.rgb32(204, 122, 255),
                shader=unlit_shader,
                unlit=True,
            )
            self._astral_vortex_motes.append((mote, mi * (math.pi * 2.0 / 8.0), 1.05 + (mi % 3) * 0.24))

        glyph_tex = get_monolith_glyph_texture()
        for m_i, (m_ang_deg, m_rad, m_h, m_tilt) in enumerate((
            (-135.0, 5.1, 1.75, 11.0),
            (-72.0, 4.6, 2.15, -9.0),
            (-12.0, 5.4, 1.55, 13.0),
            (62.0, 4.9, 2.00, -12.0),
            (132.0, 5.2, 1.65, 8.0),
        )):
            mrad = math.radians(m_ang_deg)
            mx_m = ap_x + math.cos(mrad) * m_rad
            mz_m = ap_z + math.sin(mrad) * m_rad
            my_base = float(sample_terrain_height(mx_m, mz_m)) + m_h
            m_piv = Entity(parent=self._astral_portal_root, position=(mx_m, my_base, mz_m), rotation=(m_tilt, m_ang_deg, -m_tilt * 0.6))
            Entity(parent=m_piv, model="cube", texture=glyph_tex, scale=(0.64, 1.68, 0.56), color=color.white, shader=unlit_shader, unlit=True)
            Entity(parent=m_piv, model="cube", position=(0.0, 0.88, 0.0), scale=(0.44, 0.42, 0.40), rotation=(0, 35, 0), color=color.rgb32(48, 40, 68), shader=lit_with_shadows_shader)
            Entity(parent=m_piv, model="cube", position=(0.0, -0.82, 0.0), scale=(0.36, 0.34, 0.34), rotation=(0, -25, 0), color=color.rgb32(28, 22, 42), shader=lit_with_shadows_shader)
            vein_rgb = (188, 102, 255) if m_i % 2 == 0 else (250, 206, 78)
            Entity(parent=m_piv, model="cube", position=(0.0, 0.08, 0.0), scale=(0.68, 0.10, 0.60), color=color.rgb32(*vein_rgb), shader=unlit_shader, unlit=True)
            Entity(parent=m_piv, model="cube", position=(0.0, -0.34, 0.0), scale=(0.66, 0.06, 0.58), color=color.rgb32(250, 206, 78), shader=unlit_shader, unlit=True)
            pebbles: list[tuple[Entity, float, float]] = []
            for p_i in range(2):
                p_ang = p_i * math.pi + m_i * 0.9
                p_r = 0.72 + p_i * 0.20
                peb = Entity(
                    parent=m_piv,
                    model="cube",
                    scale=(0.14, 0.12, 0.14),
                    color=color.rgb32(58, 48, 82),
                    shader=lit_with_shadows_shader,
                )
                pebbles.append((peb, p_ang, p_r))
            self._astral_monoliths.append((m_piv, my_base, m_i * 1.25, 16.0 if m_i % 2 == 0 else -14.0, pebbles))

        # 1b. Cinderstead Outskirts ritual portal: looping stream of floating emerald-green & charred-black stones
        crx, crz = CINDER_RITUAL_POS
        cry = float(sample_terrain_height(crx, crz))
        self._cinder_portal_root.position = (crx, cry, crz)
        self._cinder_portal_stones.clear()
        stone_green_shades = ((82, 232, 96), (138, 255, 118), (58, 198, 76))
        stone_black_shades = ((24, 26, 30), (38, 40, 46), (18, 20, 24))
        n_cinder_stones = 14
        for si in range(n_cinder_stones):
            is_green = (si % 2 == 0)
            rgb_s = stone_green_shades[(si // 2) % len(stone_green_shades)] if is_green else stone_black_shades[(si // 2) % len(stone_black_shades)]
            base_scale = (
                0.17 + (si % 3) * 0.045,
                0.19 + ((si + 1) % 3) * 0.055,
                0.16 + ((si + 2) % 3) * 0.04,
            )
            stone = Entity(
                parent=self._cinder_portal_root,
                model="cube",
                scale=base_scale,
                color=color.rgb32(*rgb_s),
                shader=unlit_shader if is_green else lit_with_shadows_shader,
                unlit=is_green,
            )
            ph = si / float(n_cinder_stones)
            ang0 = si * 2.39996  # golden-angle spread around the ritual ring
            rad = 0.34 + (si % 4) * 0.25
            spd = 0.23 + (si % 3) * 0.035
            spin = (
                (55.0 + (si % 4) * 18.0) * (1.0 if si % 2 == 0 else -1.0),
                (70.0 + (si % 3) * 22.0) * (-1.0 if si % 3 == 0 else 1.0),
                (40.0 + (si % 5) * 14.0),
            )
            self._cinder_portal_stones.append((stone, ph, ang0, rad, spd, base_scale, spin))

        # 2. World campfire animated flames & Ore Deposit visuals
        for idx, (fx, fy, fz) in enumerate(self.data.campfires):
            self._add_campfire_flames(fx, fy, fz, phase=idx * 2.1)
        for dep in self.data.ore_deposits:
            self._ore_visuals.append(OreDepositNodeVisual(dep, parent=self.root))

        # 3. Dark Forest dusk/night signal lanterns (Hollow Tree Fortress + Forestman's Hideout)
        df_x, df_z = DARK_FOREST_CENTER
        fy_df = float(sample_terrain_height(df_x, df_z))
        for lx_n, ly_n, lz_n in ((-1.15, 2.35, -0.05), (1.35, 2.35, -0.05), (0.10, 4.18, 0.72)):
            self._dark_forest_night_lanterns.append(
                Entity(
                    parent=self.root,
                    model="cube",
                    position=(df_x + lx_n, fy_df + ly_n, df_z + lz_n),
                    scale=(0.24, 0.30, 0.24),
                    color=color.rgb32(255, 198, 78),
                    shader=unlit_shader,
                    unlit=True,
                    enabled=False,
                )
            )
        dh_x, dh_z = df_x - 46.0, df_z + 2.0
        dhy = float(sample_terrain_height(dh_x, dh_z))
        for hlx, hly, hlz in ((-0.8, 3.35, -0.45), (2.0, 3.15, -0.35)):
            self._dark_forest_night_lanterns.append(
                Entity(
                    parent=self.root,
                    model="cube",
                    position=(dh_x + hlx, dhy + hly, dh_z + hlz),
                    scale=(0.24, 0.30, 0.24),
                    color=color.rgb32(255, 198, 78),
                    shader=unlit_shader,
                    unlit=True,
                    enabled=False,
                )
            )

        # 4. Crownwatch Royal Garden & Town Square animated water fountains
        cas_x, cas_z = CASTLE_EXTERIOR_CENTER
        for gf in garden_fountains(cas_x, cas_z, lambda x, z: float(sample_terrain_height(x, z))):
            gw = spawn_fountain_water(self.root, gf.x, gf.y, gf.z, scale=gf.scale, tiers=gf.tiers, phase=gf.phase)
            self._fountains.append((gw, gf.x, gf.z))
        cw_x, cw_z = CROWNWATCH_CENTER
        f_x, f_z = cw_x, cw_z + 1.0
        f_y = float(sample_terrain_height(f_x, f_z))
        self._fountains.append((spawn_fountain_water(self.root, f_x, f_y, f_z, tiers=2), f_x, f_z))

        # 5. Madame Sybil's Fortune Teller crystal ball & swirling nebula ribbons
        fx_f, fz_f = FAIRE_CENTER
        bx_f, bz_f = fx_f - 11.5, fz_f + 5.6
        by_f = float(sample_terrain_height(bx_f, bz_f))
        cb_root = Entity(parent=self.root, position=(bx_f, by_f + 0.98, bz_f - 0.15))
        Entity(
            parent=cb_root,
            model="sphere",
            scale=0.40,
            color=color.rgba32(174, 228, 255, 148),
            shader=unlit_shader,
            unlit=True,
        )
        for sw_sc, sw_rgba, sx_spd, sy_spd, sz_spd in (
            ((0.26, 0.14, 0.26), (132, 198, 255, 220), 42.0, 95.0, 28.0),
            ((0.22, 0.24, 0.12), (196, 148, 255, 210), -58.0, -76.0, 44.0),
            ((0.15, 0.15, 0.15), (236, 248, 255, 240), 75.0, -110.0, 62.0),
        ):
            sw = Entity(
                parent=cb_root,
                model="sphere",
                scale=sw_sc,
                color=color.rgba32(*sw_rgba),
                shader=unlit_shader,
                unlit=True,
            )
            self._crystal_ball_swirls.append((sw, sx_spd, sy_spd, sz_spd))

        # 6. Sunken Sun Tomb entrance brazier flames
        tx, tz = TOMB_EXTERIOR_CENTER
        ty = float(sample_terrain_height(tx, tz - 1.8)) - 0.12
        self._tomb_flame_root.position = (tx, ty, tz)
        for idx, bx_t in enumerate((-2.35, 2.35)):
            outer = self._box((bx_t, 1.72, -2.35), (0.42, 0.56, 0.42), (255, 138, 36), parent=self._tomb_flame_root, emissive=True)
            inner = self._box((bx_t, 1.78, -2.35), (0.24, 0.36, 0.24), (255, 232, 124), parent=self._tomb_flame_root, emissive=True)
            self._tomb_flames.append((outer, inner, idx * 2.1))

        # 7. Cinderstead smoldering impact flames & rising sparks
        for s_idx, (sfx, sfy, sfz, s_sc) in enumerate(self._cinderstead_smolder_spots()):
            fpiv = Entity(parent=self.root, position=(sfx, sfy, sfz), scale=s_sc * 0.82)
            outer_f = self._box((0, 0.34, 0), (0.40, 0.48, 0.40), (242, 92, 26), parent=fpiv, emissive=True)
            inner_f = self._box((0, 0.56, 0), (0.24, 0.36, 0.24), (255, 194, 62), parent=fpiv, emissive=True)
            embers = [
                self._box((0, 0.85, 0), (0.09, 0.09, 0.09), (255, 152, 46), parent=fpiv, emissive=True)
                for _ in range(3)
            ]
            self._campfire_fx.append((fpiv, outer_f, inner_f, embers, (sfx, sfy, sfz), 2.3 + s_idx * 1.4))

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

    def _build_cinderstead_town(self, rng: np.random.Generator) -> None:
        """Build Cinderstead: comet impact crater, 6 blast-tilted Mordheim ruins,
        cracked cistern, quarantine gate, and Outskirts scavenger/apothecary camp."""
        cin_x, cin_z = CINDERSTEAD_CENTER
        cis_x, cis_z = CINDERSTEAD_CISTERN_CENTER
        out_x, out_z = CINDERSTEAD_OUTSKIRTS_CENTER

        char_timber = (48, 32, 22)
        soot_stone = (76, 78, 82)
        soot_dark = (54, 56, 60)
        ruin_core = (60, 42, 30)
        ruin_brown = (112, 80, 54)
        plinth_core = (56, 46, 38)
        plinth_stone = (88, 72, 58)
        chimney_core = (58, 44, 34)
        chimney_brick = (110, 74, 50)
        meteor_col = (38, 42, 40)
        wyrd_bright = (142, 255, 104)
        wyrd_core = (86, 224, 78)

        # 1. Central Wyrdstone Comet Spire wedged into the sunken crater floor
        cy = float(sample_terrain_height(cin_x, cin_z))
        spire_piv = Entity(
            parent=self._static_parent(cin_x, cin_z, emissive=False),
            position=(cin_x, cy, cin_z),
            rotation=(14.0, 22.0, -11.0),
        )
        spire_u = Entity(
            parent=self._static_parent(cin_x, cin_z, emissive=True),
            position=(cin_x, cy, cin_z),
            rotation=(14.0, 22.0, -11.0),
        )
        self._box((0.0, 1.8, 0.0), (2.1, 4.8, 1.9), meteor_col, parent=spire_piv)
        self._box((0.55, 3.8, -0.35), (1.35, 2.8, 1.25), soot_dark, parent=spire_piv)
        self._box((-0.65, 1.1, 0.55), (1.2, 2.4, 1.15), soot_stone, parent=spire_piv)
        # Glowing Wyrdstone crystal veins bursting from the comet spire
        self._box((0.0, 4.6, 0.0), (0.68, 1.95, 0.64), wyrd_bright, parent=spire_u, emissive=True)
        self._box((1.05, 2.1, 0.35), (0.52, 1.55, 0.48), wyrd_core, parent=spire_u, emissive=True)
        self._box((-0.95, 2.7, -0.42), (0.48, 1.45, 0.44), wyrd_bright, parent=spire_u, emissive=True)
        self._box((0.18, 1.2, 1.02), (0.54, 1.25, 0.44), wyrd_core, parent=spire_u, emissive=True)

        # 6 glowing radial crater fissures
        for k in range(6):
            ang = k * (math.pi / 3.0) + 0.25
            for step in (3.0, 5.2, 7.2):
                fx = cin_x + math.cos(ang) * step
                fz = cin_z + math.sin(ang) * step
                fy = float(sample_terrain_height(fx, fz))
                self._box((fx, fy + 0.05, fz), (0.34, 0.10, 1.35), wyrd_core, rot_y=-math.degrees(ang) + 90.0, emissive=True)

        # 1b. Smoldering impact fires on the crater rim & inside the burning ruins (animated flames spawned in _build_dynamic_overworld_fx)
        for s_idx, (sfx, sfy, sfz, s_sc) in enumerate(self._cinderstead_smolder_spots()):
            # Static charred debris + glowing coal bed (batched into chunk static meshes)
            self._box((sfx, sfy + 0.05, sfz), (0.86 * s_sc, 0.10, 0.82 * s_sc), (34, 26, 22), rot_y=s_idx * 37.0)
            self._box((sfx + 0.14 * s_sc, sfy + 0.11, sfz - 0.10 * s_sc), (0.58 * s_sc, 0.10, 0.14 * s_sc), char_timber, rot_y=26.0 + s_idx * 41.0)
            self._box((sfx - 0.12 * s_sc, sfy + 0.11, sfz + 0.12 * s_sc), (0.52 * s_sc, 0.10, 0.13 * s_sc), (38, 28, 22), rot_y=-38.0 + s_idx * 29.0)
            self._box((sfx, sfy + 0.12, sfz), (0.44 * s_sc, 0.07, 0.40 * s_sc), (232, 74, 22), rot_y=s_idx * 23.0, emissive=True)

        # 2. Six blast-tilted weathered-brown Mordheim ruined houses scattered around the crater
        for rx_o, rz_o, yaw_deg, hw, hd, variant, _burning in CINDERSTEAD_RUIN_SPECS:
            hx, hz = cin_x + rx_o, cin_z + rz_o
            hy = float(sample_terrain_height(hx, hz))
            # Tilt ~3.5 degrees away from the blast center
            dist = max(1.0, math.hypot(rx_o, rz_o))
            tilt_x = (rz_o / dist) * 3.6
            tilt_z = -(rx_o / dist) * 3.6
            rpiv = Entity(
                parent=self._static_parent(hx, hz, emissive=False),
                position=(hx, hy, hz),
                rotation=(tilt_x, yaw_deg, tilt_z),
            )
            rpiv_u = Entity(
                parent=self._static_parent(hx, hz, emissive=True),
                position=(hx, hy, hz),
                rotation=(tilt_x, yaw_deg, tilt_z),
            )
            seed_b = 700 + variant * 20
            # Textured soot-brown stone plinth foundation (recessed core + staggered ashlar courses)
            self._box((0.0, 0.45, 0.0), (hw + 0.16, 1.0, hd + 0.16), plinth_core, parent=rpiv)
            for p_s in (-1.0, 1.0):
                self._add_staggered_wall_panel(
                    rpiv, axis="z", wall_plane=p_s * (hd * 0.5 + 0.08), out_s=p_s,
                    u0=-(hw * 0.5 + 0.02), u1=(hw * 0.5 + 0.02), y0=0.06, y1=0.89,
                    n_rows=2, n_cols=5, base_rgb=plinth_stone, seed_tag=seed_b + (0 if p_s < 0 else 1),
                    gap_u=0.028, gap_y=0.026, d_out_std=0.020, d_out_boss=0.032, tone_spread=11,
                )
                self._add_staggered_wall_panel(
                    rpiv, axis="x", wall_plane=p_s * (hw * 0.5 + 0.08), out_s=p_s,
                    u0=-(hd * 0.5 + 0.02), u1=(hd * 0.5 + 0.02), y0=0.06, y1=0.89,
                    n_rows=2, n_cols=4, base_rgb=plinth_stone, seed_tag=seed_b + (2 if p_s < 0 else 3),
                    gap_u=0.028, gap_y=0.026, d_out_std=0.020, d_out_boss=0.032, tone_spread=11,
                )
            # Lower ruined weathered-brown timber/daub walls (recessed dark-brown core + staggered brown planking)
            wall_t = 0.28
            self._box((0.0, 1.85, -hd * 0.5 + wall_t * 0.5), (hw, 1.9, wall_t), ruin_core, parent=rpiv)
            self._add_staggered_wall_panel(
                rpiv, axis="z", wall_plane=-hd * 0.5, out_s=-1.0,
                u0=-hw * 0.5 + 0.12, u1=hw * 0.5 - 0.12, y0=0.99, y1=2.73,
                n_rows=4, n_cols=5, base_rgb=ruin_brown, seed_tag=seed_b + 4,
                gap_u=0.026, gap_y=0.024, d_out_std=0.022, d_out_boss=0.034, tone_spread=12,
            )
            self._add_staggered_wall_panel(
                rpiv, axis="z", wall_plane=-hd * 0.5 + wall_t, out_s=1.0,
                u0=-hw * 0.5 + 0.34, u1=hw * 0.5 - 0.34, y0=0.99, y1=2.73,
                n_rows=4, n_cols=4, base_rgb=(96, 68, 46), seed_tag=seed_b + 5,
                gap_u=0.026, gap_y=0.024, d_out_std=0.020, d_out_boss=0.030, tone_spread=11,
            )
            self._box((-hw * 0.5 + wall_t * 0.5, 1.85, 0.0), (wall_t, 1.9, hd - 0.56), ruin_core, parent=rpiv)
            self._add_staggered_wall_panel(
                rpiv, axis="x", wall_plane=-hw * 0.5, out_s=-1.0,
                u0=-(hd * 0.5 - 0.32), u1=(hd * 0.5 - 0.32), y0=0.99, y1=2.73,
                n_rows=4, n_cols=4, base_rgb=ruin_brown, seed_tag=seed_b + 6,
                gap_u=0.026, gap_y=0.024, d_out_std=0.022, d_out_boss=0.034, tone_spread=12,
            )
            self._box((hw * 0.5 - wall_t * 0.5, 1.65, -0.35), (wall_t, 1.5, hd * 0.68), ruin_core, parent=rpiv)
            self._add_staggered_wall_panel(
                rpiv, axis="x", wall_plane=hw * 0.5, out_s=1.0,
                u0=-0.35 - hd * 0.34 + 0.06, u1=-0.35 + hd * 0.34 - 0.06, y0=0.99, y1=2.35,
                n_rows=3, n_cols=3, base_rgb=ruin_brown, seed_tag=seed_b + 7,
                gap_u=0.026, gap_y=0.024, d_out_std=0.022, d_out_boss=0.034, tone_spread=12,
            )
            # Front wall broken into two flanking textured brown stubs
            self._box((-hw * 0.34, 1.65, hd * 0.5 - wall_t * 0.5), (hw * 0.30, 1.5, wall_t), ruin_core, parent=rpiv)
            self._add_staggered_wall_panel(
                rpiv, axis="z", wall_plane=hd * 0.5, out_s=1.0,
                u0=-hw * 0.49 + 0.10, u1=-hw * 0.19 - 0.04, y0=0.99, y1=2.35,
                n_rows=3, n_cols=2, base_rgb=ruin_brown, seed_tag=seed_b + 8,
                gap_u=0.026, gap_y=0.024, d_out_std=0.022, d_out_boss=0.034, tone_spread=12,
            )
            self._box((hw * 0.36, 1.40, hd * 0.5 - wall_t * 0.5), (hw * 0.26, 1.0, wall_t), ruin_core, parent=rpiv)
            self._add_staggered_wall_panel(
                rpiv, axis="z", wall_plane=hd * 0.5, out_s=1.0,
                u0=hw * 0.23 + 0.04, u1=hw * 0.49 - 0.10, y0=0.99, y1=1.85,
                n_rows=2, n_cols=2, base_rgb=ruin_brown, seed_tag=seed_b + 9,
                gap_u=0.026, gap_y=0.024, d_out_std=0.022, d_out_boss=0.034, tone_spread=12,
            )
            # Charred oak corner timber posts & upper belt beam (proud of staggered wall panels)
            for cx_s in (-1.0, 1.0):
                for cz_s in (-1.0, 1.0):
                    post_h = 3.2 if (cz_s < 0 or (cx_s < 0 and variant % 2 == 0)) else 2.1
                    self._box((cx_s * (hw * 0.5 + 0.04), 0.95 + post_h * 0.5, cz_s * (hd * 0.5 + 0.04)), (0.22, post_h, 0.22), char_timber, parent=rpiv)
            self._box((0.0, 2.86, -hd * 0.5 - 0.04), (hw + 0.28, 0.18, 0.20), char_timber, parent=rpiv)
            # Half-collapsed upper story gable (weathered brown planking) & exposed charred rafters
            self._box((-hw * 0.18, 3.45, -hd * 0.5 + wall_t * 0.5), (hw * 0.62, 1.1, wall_t), ruin_core, parent=rpiv)
            self._add_staggered_wall_panel(
                rpiv, axis="z", wall_plane=-hd * 0.5, out_s=-1.0,
                u0=-hw * 0.49 + 0.10, u1=hw * 0.13 - 0.05, y0=2.98, y1=3.94,
                n_rows=2, n_cols=3, base_rgb=(102, 74, 48), seed_tag=seed_b + 10,
                gap_u=0.026, gap_y=0.024, d_out_std=0.022, d_out_boss=0.034, tone_spread=12,
            )
            for r_i in range(4):
                rx_beam = -hw * 0.38 + r_i * (hw * 0.25)
                self._box((rx_beam, 3.35, -0.35), (0.14, 0.16, hd * 0.86), char_timber, rot_x=14.0, parent=rpiv)
            # Leaning russet-brown brick chimney stack on the side (recessed core + staggered brickwork)
            ch_side = -1.0 if variant % 2 == 0 else 1.0
            ch_x = ch_side * (hw * 0.5 + 0.50)
            ch_z = -hd * 0.18
            self._box((ch_x, 2.45, ch_z), (0.72, 4.9, 0.72), chimney_core, parent=rpiv)
            self._add_staggered_wall_panel(
                rpiv, axis="x", wall_plane=ch_x + ch_side * 0.36, out_s=ch_side,
                u0=ch_z - 0.32, u1=ch_z + 0.32, y0=0.10, y1=4.82,
                n_rows=8, n_cols=2, base_rgb=chimney_brick, seed_tag=seed_b + 11,
                gap_u=0.024, gap_y=0.024, d_out_std=0.020, d_out_boss=0.030, tone_spread=12,
            )
            for cz_o in (-1.0, 1.0):
                self._add_staggered_wall_panel(
                    rpiv, axis="z", wall_plane=ch_z + cz_o * 0.36, out_s=cz_o,
                    u0=ch_x - 0.32, u1=ch_x + 0.32, y0=0.10, y1=4.82,
                    n_rows=8, n_cols=2, base_rgb=chimney_brick, seed_tag=seed_b + (12 if cz_o < 0 else 13),
                    gap_u=0.024, gap_y=0.024, d_out_std=0.020, d_out_boss=0.030, tone_spread=12,
                )
            self._box((ch_x, 5.02, ch_z), (0.86, 0.22, 0.86), (48, 38, 32), parent=rpiv)
            # Scattered fallen rubble & glowing Wyrdstone crystal spur erupting from the corner
            self._box((0.4, 0.22, hd * 0.5 + 0.85), (0.95, 0.44, 0.72), (62, 50, 42), rot_y=24.0, parent=rpiv)
            self._box((-ch_side * (hw * 0.45), 1.35, hd * 0.42), (0.34, 0.92, 0.34), wyrd_core, rot_x=12.0, rot_y=18.0, rot_z=-18.0, parent=rpiv_u, emissive=True)

        # 3. Shattered cobblestone lane leading East from the crater to the Quarantine Gate & green street lanterns
        for step in range(8):
            lx = cin_x + 9.5 + step * 1.9
            lz = cin_z + (step * 0.45) + float(rng.uniform(-0.5, 0.5))
            ly = float(sample_terrain_height(lx, lz))
            self._box((lx, ly + 0.04, lz), (1.35, 0.08, 1.15), soot_stone if step % 2 == 0 else soot_dark, rot_y=float(rng.uniform(-14.0, 14.0)))
        for lp_x, lp_z in (
            (cin_x + 11.0, cin_z - 3.2),
            (cin_x + 16.5, cin_z + 4.8),
            (cin_x - 10.5, cin_z - 1.5),
            (cin_x - 8.5, cin_z + 9.5),
        ):
            lpy = float(sample_terrain_height(lp_x, lp_z))
            self._box((lp_x, lpy + 1.45, lp_z), (0.14, 2.9, 0.14), char_timber, rot_x=4.0, rot_z=-5.0)
            self._box((lp_x + 0.28, lpy + 2.72, lp_z), (0.58, 0.10, 0.10), char_timber)
            self._box((lp_x + 0.48, lpy + 2.44, lp_z), (0.24, 0.30, 0.24), wyrd_bright, emissive=True)

        # 4. Cracked Town Cistern rim (NW sunken jade-water pond for Fishing)
        for k in range(10):
            if k in (2, 7):
                continue  # broken gaps in the stone rim
            ang = k * (2.0 * math.pi / 10.0)
            bx = cis_x + math.cos(ang) * 5.6
            bz = cis_z + math.sin(ang) * 4.8
            by = float(sample_terrain_height(bx, bz))
            self._box((bx, by + 0.42, bz), (1.65, 0.88, 0.62), soot_stone if k % 2 == 0 else soot_dark, rot_y=-math.degrees(ang) + 90.0)
        # Glowing wyrdstone cluster on the cistern bank
        cby = float(sample_terrain_height(cis_x + 4.8, cis_z - 3.6))
        self._box((cis_x + 4.8, cby + 0.55, cis_z - 3.6), (0.42, 1.15, 0.42), wyrd_core, rot_x=10.0, rot_y=20.0, rot_z=-12.0, emissive=True)
        self._box((cis_x + 5.2, cby + 0.38, cis_z - 3.3), (0.30, 0.78, 0.30), wyrd_bright, rot_x=-12.0, rot_y=-15.0, rot_z=16.0, emissive=True)

        # 5. Quarantine Gate & Outskirts Camp (East approach: Apothecary Morwen, Fence Corvus, Watchman Malachi)
        gx = out_x - 4.5
        for side_z in (-3.0, 3.0):
            gz = out_z + side_z
            gy = float(sample_terrain_height(gx, gz))
            self._box((gx, gy + 1.9, gz), (0.42, 3.8, 0.42), char_timber)
            self._box((gx + 0.36, gy + 3.05, gz), (0.28, 0.34, 0.28), wyrd_bright, emissive=True)
            # Flanking splintered timber palisade stakes
            for s_i in range(1, 4):
                sz = gz + (1.0 if side_z > 0 else -1.0) * (s_i * 1.15)
                sy = float(sample_terrain_height(gx, sz))
                sh = 2.1 + (s_i % 2) * 0.45
                self._box((gx, sy + sh * 0.5, sz), (0.24, sh, 0.24), char_timber, rot_z=6.0 if s_i == 2 else -4.0)
        gy_mid = float(sample_terrain_height(gx, out_z))
        self._box((gx, gy_mid + 3.55, out_z), (0.26, 0.32, 6.6), char_timber, rot_x=2.5)

        # Apothecary Morwen's Trestle Table & awning canopy (out_x + 1.4, out_z - 6.2)
        ax_t, az_t = out_x + 1.4, out_z - 6.2
        ay_t = float(sample_terrain_height(ax_t, az_t))
        self._box((ax_t, ay_t + 0.88, az_t), (2.2, 0.14, 1.05), (86, 62, 42))
        for lx_o in (-0.95, 0.95):
            for lz_o in (-0.42, 0.42):
                self._box((ax_t + lx_o, ay_t + 0.42, az_t + lz_o), (0.14, 0.84, 0.14), char_timber)
                self._box((ax_t + lx_o * 1.12, ay_t + 1.38, az_t + lz_o * 1.25), (0.11, 2.76, 0.11), char_timber)
        self._box((ax_t, ay_t + 2.78, az_t), (2.55, 0.12, 1.55), (68, 86, 64), rot_x=7.0)
        # Glowing green & amber alchemical flasks on the table
        for fx_o, fcol in ((-0.65, wyrd_bright), (-0.25, (238, 178, 62)), (0.20, wyrd_core), (0.62, (198, 244, 132))):
            self._box((ax_t + fx_o, ay_t + 1.11, az_t + 0.10), (0.18, 0.30, 0.18), fcol, emissive=True)

        # Fence Silas's Scavenger Wagon (out_x + 2.4, out_z + 6.3) — spoked wheels, planked sideboards, ribs & strapped crates
        wx_t, wz_t = out_x + 2.4, out_z + 6.3
        wy_t = float(sample_terrain_height(wx_t, wz_t))
        wpiv = Entity(parent=self._static_parent(wx_t, wz_t, emissive=False), position=(wx_t, wy_t, wz_t), rotation_y=-24.0)
        wpiv_u = Entity(parent=self._static_parent(wx_t, wz_t, emissive=True), position=(wx_t, wy_t, wz_t), rotation_y=-24.0)
        w_shadow = (46, 32, 22)
        w_oak = (104, 74, 46)
        w_trim = (70, 48, 30)
        w_iron = (44, 46, 52)
        w_brass = (176, 138, 56)
        # Undercarriage reach beam & twin axles
        self._box((0.0, 0.50, 0.0), (2.16, 0.10, 0.14), w_shadow, parent=wpiv)
        for ux in (-0.95, 0.95):
            self._box((ux, 0.48, 0.0), (0.14, 0.12, 1.72), w_trim, parent=wpiv)
        # Four iron-rimmed spoked wheels with staggered wood felloes, oak spokes, hubs & brass caps
        d_wh, wh_y = 0.78, 0.44
        for ux in (-0.95, 0.95):
            for uz_s in (-1.0, 1.0):
                uz = uz_s * 0.88
                for ang_r in (0.0, 45.0):
                    self._box((ux, wh_y, uz), (d_wh, d_wh * 0.42, 0.10), w_iron, rot_z=ang_r, parent=wpiv)
                    self._box((ux, wh_y, uz), (d_wh * 0.42, d_wh, 0.10), w_iron, rot_z=ang_r, parent=wpiv)
                    self._box((ux, wh_y, uz + uz_s * 0.016), (d_wh * 0.88, d_wh * 0.36, 0.096), w_trim, rot_z=ang_r, parent=wpiv)
                    self._box((ux, wh_y, uz + uz_s * 0.016), (d_wh * 0.36, d_wh * 0.88, 0.096), w_trim, rot_z=ang_r, parent=wpiv)
                self._box((ux, wh_y, uz - uz_s * 0.004), (d_wh * 0.82, 0.060, 0.040), w_oak, parent=wpiv)
                self._box((ux, wh_y, uz + uz_s * 0.014), (0.060, d_wh * 0.82, 0.040), w_oak, parent=wpiv)
                self._box((ux, wh_y, uz + uz_s * 0.004), (d_wh * 0.80, 0.055, 0.036), w_oak, rot_z=45.0, parent=wpiv)
                self._box((ux, wh_y, uz + uz_s * 0.022), (0.055, d_wh * 0.80, 0.036), w_oak, rot_z=45.0, parent=wpiv)
                self._box((ux, wh_y, uz + uz_s * 0.018), (0.20, 0.20, 0.17), w_trim, parent=wpiv)
                self._box((ux, wh_y, uz + uz_s * 0.105), (0.11, 0.11, 0.05), w_brass, parent=wpiv)
        # Recessed wagon bed core + 5 staggered deck planks
        self._box((0.0, 0.80, 0.0), (2.80, 0.16, 1.52), w_shadow, parent=wpiv)
        plank_shades = ((96, 68, 42), (108, 78, 50), (88, 62, 38), (102, 72, 46), (94, 66, 40))
        for p_i in range(5):
            pz_d = -0.58 + p_i * 0.29
            self._box((0.0, 0.90, pz_d), (2.74, 0.04, 0.255), plank_shades[p_i], parent=wpiv)
        # Sideboards & rear headboard: recessed dark core + staggered weathered-brown planking + ribs & top rails
        for sz_w in (-1.0, 1.0):
            self._box((0.0, 1.22, sz_w * 0.70), (2.80, 0.60, 0.12), w_shadow, parent=wpiv)
            self._add_staggered_wall_panel(
                wpiv, axis="z", wall_plane=sz_w * 0.76, out_s=sz_w,
                u0=-1.34, u1=1.34, y0=0.94, y1=1.50,
                n_rows=3, n_cols=4, base_rgb=w_oak, seed_tag=840 + (0 if sz_w < 0 else 1),
                gap_u=0.022, gap_y=0.020, d_out_std=0.020, d_out_boss=0.032, tone_spread=11,
            )
            for rx_rib in (-1.32, -0.44, 0.44, 1.32):
                self._box((rx_rib, 1.22, sz_w * 0.804), (0.08, 0.62, 0.044), w_trim, parent=wpiv)
            self._box((0.0, 1.545, sz_w * 0.73), (2.86, 0.05, 0.18), w_trim, parent=wpiv)
        self._box((-1.34, 1.22, 0.0), (0.12, 0.60, 1.28), w_shadow, parent=wpiv)
        self._add_staggered_wall_panel(
            wpiv, axis="x", wall_plane=-1.40, out_s=-1.0,
            u0=-0.60, u1=0.60, y0=0.94, y1=1.50,
            n_rows=3, n_cols=2, base_rgb=w_oak, seed_tag=842,
            gap_u=0.022, gap_y=0.020, d_out_std=0.020, d_out_boss=0.032, tone_spread=11,
        )
        self._box((-1.34, 1.545, 0.0), (0.18, 0.05, 1.28), w_trim, parent=wpiv)
        # Front wooden draft shafts angled down toward the earth
        for sz_sh in (-0.46, 0.46):
            self._box((1.92, 0.64, sz_sh), (1.12, 0.08, 0.08), w_trim, rot_z=-12.0, parent=wpiv)
        # Iron-strapped supply crates & a glowing wyrdstone curio box on the wagon bed
        self._box((-0.55, 1.24, -0.10), (0.70, 0.64, 0.66), (116, 84, 52), parent=wpiv)
        self._box((-0.55, 1.04, -0.10), (0.74, 0.06, 0.70), w_iron, parent=wpiv)
        self._box((-0.55, 1.44, -0.10), (0.74, 0.06, 0.70), w_iron, parent=wpiv)
        self._box((0.48, 1.18, 0.12), (0.62, 0.52, 0.60), (102, 74, 46), parent=wpiv)
        self._box((0.48, 1.02, 0.12), (0.66, 0.055, 0.64), w_iron, parent=wpiv)
        self._box((0.48, 1.34, 0.12), (0.66, 0.055, 0.64), w_iron, parent=wpiv)
        self._box((0.48, 1.58, 0.12), (0.28, 0.28, 0.28), wyrd_bright, parent=wpiv_u, emissive=True)

        # 6. Occult Wyrdstone Ritual Circle (conducted by Watchman Malachi & Silas Knell -> Old Cinderstead)
        rx_c, rz_c = CINDER_RITUAL_POS
        ry_c = float(sample_terrain_height(rx_c, rz_c))
        rp_l = self._static_parent(rx_c, rz_c, emissive=False)
        rp_u = self._static_parent(rx_c, rz_c, emissive=True)
        # Stepped ash-slate plinth + glowing chalk/wyrdstone concentric sigils
        self._box((rx_c, ry_c + 0.04, rz_c), (3.4, 0.08, 3.4), soot_dark, parent=rp_l)
        self._box((rx_c, ry_c + 0.095, rz_c), (2.8, 0.03, 2.8), (186, 246, 168), rot_y=45.0, parent=rp_u, emissive=True)
        self._box((rx_c, ry_c + 0.115, rz_c), (1.95, 0.03, 1.95), wyrd_core, parent=rp_u, emissive=True)
        # Six ritual candles & small emerald Wyrdstone focus shards around the ring
        for k in range(6):
            ang = k * (math.pi / 3.0)
            cx_k = rx_c + math.cos(ang) * 1.48
            cz_k = rz_c + math.sin(ang) * 1.48
            self._box((cx_k, ry_c + 0.22, cz_k), (0.14, 0.28, 0.14), (220, 214, 196), parent=rp_l)
            self._box((cx_k, ry_c + 0.42, cz_k), (0.11, 0.16, 0.11), wyrd_bright, parent=rp_u, emissive=True)
        # Hovering emerald resonance spire in the center of the circle
        self._box((rx_c, ry_c + 1.15, rz_c), (0.28, 0.62, 0.28), wyrd_bright, rot_x=18.0, rot_y=32.0, rot_z=-14.0, parent=rp_u, emissive=True)

    def set_npc_ui_enabled(self, enabled: bool) -> None:
        """Show or hide overworld stationary NPC nameplates & speech bubbles."""
        if getattr(self, "_npc_ui_root", None) is not None:
            self._npc_ui_root.enabled = bool(enabled)

    def update(
        self,
        dt: float,
        time_s: float,
        sky: SkyState | None = None,
        mining_session: MiningSession | None = None,
        player_pos: tuple[float, float] = (0.0, 0.0),
        show_npc_ui: bool = True,
        view_scale: float = 1.0,
    ) -> None:
        """Stream chunks, cull distant props and animate the overworld's live effects around the player."""
        px, pz = player_pos
        if self._stale_props or self._stale_terrain:
            self._refresh_stale_chunk()
        prop_r = min(CHUNK_VIEW_RADIUS, ISO_CHUNK_VIEW_RADIUS * view_scale)
        terr_r = min(TERRAIN_VIEW_RADIUS, ISO_TERRAIN_VIEW_RADIUS * view_scale)
        prop_r2 = prop_r * prop_r
        terr_r2 = terr_r * terr_r

        # 1. Stream active biome/region chunks at ~10Hz or when player moves >1 unit (saves CPU & RAM!)
        self._cull_accum += dt
        moved2 = (px - self._last_cull_pos[0]) ** 2 + (pz - self._last_cull_pos[1]) ** 2
        if self._cull_accum >= 0.10 or moved2 >= 1.0:
            self._cull_accum = 0.0
            self._last_cull_pos = (px, pz)
            immediate_stream = moved2 >= (36.0 * 36.0)
            self._stream_terrain_and_water(px, pz, immediate=immediate_stream)
            self._stream_prop_chunks(px, pz, immediate=immediate_stream)
            for ent, cx, cz in self._terrain_chunks.values():
                _set_enabled(ent, ((cx - px) ** 2 + (cz - pz) ** 2) <= terr_r2)
            for ent, cx, cz in self._water_chunks.values():
                _set_enabled(ent, ((cx - px) ** 2 + (cz - pz) ** 2) <= terr_r2)
            for chunk_root, cx, cz in self._loaded_prop_chunks.values():
                _set_enabled(chunk_root, ((cx - px) ** 2 + (cz - pz) ** 2) <= prop_r2)
            for camp_root, cx, cz in self._player_camp_roots:
                _set_enabled(camp_root, ((cx - px) ** 2 + (cz - pz) ** 2) <= (74.0 * 74.0))
            # Cull ore & herb visibility at 10Hz / >1u movement instead of 60Hz
            vis_ores = []
            for ovis in self._ore_visuals:
                dep = ovis.deposit
                near = ((dep.x - px) ** 2 + (dep.z - pz) ** 2) <= prop_r2
                _set_enabled(ovis.root, near)
                if near:
                    vis_ores.append(ovis)
            self._visible_ores = vis_ores
            _set_enabled(self.garden_fence.root, ((self.garden_fence.root.x - px) ** 2 + (self.garden_fence.root.z - pz) ** 2) <= prop_r2)
            pond_root = self.fish_pond.root
            _set_enabled(pond_root, ((pond_root.x - px) ** 2 + (pond_root.z - pz) ** 2) <= prop_r2)
            self.inn_stations.set_cull(px, pz, prop_r2)
            self.mailboxes.set_cull(px, pz, prop_r2)
            self.daily_forage_vis.set_cull(px, pz, prop_r2)
            _set_enabled(self.compost_bin.root, ((self.compost_bin.root.x - px) ** 2 + (self.compost_bin.root.z - pz) ** 2) <= prop_r2)
            self.frontier_outposts.set_cull(px, pz, prop_r2)
            self.strongholds.set_cull(px, pz, prop_r2)
            self.castle_growth.set_cull(px, pz, prop_r2)
            for bed in self._garden_beds:
                _set_enabled(bed.root, ((bed.root.x - px) ** 2 + (bed.root.z - pz) ** 2) <= prop_r2)
            for hvis in self._herb_visuals:
                hn = hvis.node
                near = ((hn.x - px) ** 2 + (hn.z - pz) ** 2) <= prop_r2
                hvis.sync(near)
            # Check snow biome at 10Hz / >1u movement instead of 60Hz NumPy allocation!
            bmap = biome_weight_map(px, pz)
            self._in_snow_cached = (float(bmap["alpine"]) + float(bmap["taiga"])) > 0.35
            _set_enabled(self._snow_root, self._in_snow_cached)

        # Toggle Forestmen dusk/night signal lanterns in the Dark Forest
        if sky is not None and self._dark_forest_night_lanterns:
            is_df_night = float(getattr(sky, "night_amount", 0.0)) >= 0.35
            if is_df_night != self._last_df_night:
                self._last_df_night = is_df_night
                for lan in self._dark_forest_night_lanterns:
                    _set_enabled(lan, is_df_night)

        wy_off = math.sin(time_s * 1.9) * 0.005
        for ent, _, _ in self._water_chunks.values():
            if ent.enabled:
                ent.y = wy_off
                ent.set_shader_input("water_time", time_s)
        for ent, _, _ in self._tide_chunks.values():
            if ent.enabled:
                ent.y = farshore.flats.TIDE.level + wy_off
                ent.set_shader_input("water_time", time_s)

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

        # 2a. Cull & animate town fountain water (cheap sin/mod motion, only while nearby)
        for fw, f_wx, f_wz in self._fountains:
            f_near = ((f_wx - px) ** 2 + (f_wz - pz) ** 2) <= prop_r2
            _set_enabled(fw.root, f_near)
            if f_near:
                animate_fountain_water(fw, time_s)

        # 2b. Cull & animate Astral Realm purple-and-yellow phantom fog gate in Mushroom Hollow
        astral_near = ((ASTRAL_PORTAL_CENTER[0] - px) ** 2 + (ASTRAL_PORTAL_CENTER[1] - pz) ** 2) <= prop_r2
        _set_enabled(self._astral_portal_root, astral_near)
        if astral_near and len(self._astral_fog_sheets) >= 3:
            fg_front, fg_back, fg_cross = self._astral_fog_sheets
            # Exaggerated counter-shifting & swirling UV drift across the three phantom fog veils
            fg_front.texture_offset = swirling_fog_uv_offset(
                time_s, speed_u=0.24, speed_v=0.19, wave_u=0.14, wave_v=0.11, freq_u=1.45, freq_v=1.15, use_cos_u=False
            )
            fg_back.texture_offset = swirling_fog_uv_offset(
                time_s, speed_u=-0.29, speed_v=-0.17, wave_u=0.16, wave_v=0.12, freq_u=1.75, freq_v=1.35, use_cos_u=True
            )
            fg_cross.texture_offset = swirling_fog_uv_offset(
                time_s, speed_u=0.21, speed_v=-0.23, wave_u=-0.15, wave_v=0.13, freq_u=1.60, freq_v=1.25, use_cos_u=False
            )
            # Subtle ethereal breathing sway on the fog gate sheets
            sway_w = 1.0 + 0.04 * math.sin(time_s * 2.1)
            sway_h = 1.0 + 0.03 * math.cos(time_s * 1.7)
            fg_front.scale = (2.32 * sway_w, 3.16 * sway_h, 1.0)
            fg_back.scale = (2.20 / sway_w, 3.04 * sway_h, 1.0)
            for mote, base_ang, rad in self._astral_vortex_motes:
                a = base_ang + time_s * 1.65
                mote.position = (math.cos(a) * rad, math.sin(a) * rad * 1.22, math.sin(a * 2.0) * 0.35)
                mote.rotation = (time_s * 140.0, time_s * 110.0, 0.0)
            for m_piv, my_base, m_ph, m_spin, pebbles in self._astral_monoliths:
                m_piv.y = my_base + 0.24 * math.sin(time_s * 1.35 + m_ph)
                m_piv.rotation_y = (time_s * m_spin + m_ph * 40.0) % 360.0
                for peb, p_ang, p_r in pebbles:
                    pa = p_ang + time_s * 1.9
                    peb.position = (math.cos(pa) * p_r, 0.22 * math.sin(pa * 1.5), math.sin(pa) * p_r)
                    peb.rotation = (time_s * 90.0, time_s * 110.0, 0.0)

        # 2b-ii. Animate Cinderstead Outskirts ritual portal floating green & black stones
        crx, crz = CINDER_RITUAL_POS
        cinder_portal_near = ((crx - px) ** 2 + (crz - pz) ** 2) <= prop_r2
        _set_enabled(self._cinder_portal_root, cinder_portal_near)
        if cinder_portal_near and self._cinder_portal_stones:
            for si, (stone, ph, ang0, rad, spd, (sx, sy, sz), (rx_s, ry_s, rz_s)) in enumerate(self._cinder_portal_stones):
                cyc = (time_s * spd + ph) % 1.0
                a = ang0 + cyc * 2.4 + time_s * 0.35
                r = rad * (1.0 - 0.25 * cyc) + 0.07 * math.sin(cyc * math.pi * 2.0 + si)
                y_off = 0.20 + cyc * 3.65
                if cyc < 0.14:
                    env = cyc / 0.14
                elif cyc > 0.72:
                    env = max(0.0, (1.0 - cyc) / 0.28)
                else:
                    env = 1.0
                stone.position = (math.cos(a) * r, y_off, math.sin(a) * r)
                stone.scale = (sx * env, sy * env, sz * env)
                stone.rotation = (time_s * rx_s + si * 37.0, time_s * ry_s + si * 53.0, time_s * rz_s)

        # 2c. Animate swirling mist ribbons inside Madame Sybil's Crystal Ball
        if self._crystal_ball_swirls:
            for sw, rx_s, ry_s, rz_s in self._crystal_ball_swirls:
                sw.rotation = (time_s * rx_s, time_s * ry_s, time_s * rz_s)

        # 3. Sync visible Ore Deposits only (culled at 10Hz above!)
        strike_dep = (
            mining_session.target_deposit
            if (mining_session is not None and mining_session.state == MiningSession.STRIKE)
            else None
        )
        for ovis in self._visible_ores:
            ovis.sync(time_s, is_striking_target=(ovis.deposit is strike_dep))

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

        # 6. Animate Snowflakes ONLY when cached in snowy biomes (Alpine Peaks or Boreal Taiga!)
        if self._in_snow_cached:
            self._snow_root.position = (px, 0.0, pz)
            for fl, ox, oz, ph in self._snowflakes:
                fall = (time_s * 0.28 + ph) % 1.0
                fl.position = (
                    ox + math.sin(time_s * 1.4 + ph) * 0.7,
                    10.5 * (1.0 - fall) - 0.5,
                    oz + math.cos(time_s * 1.1 + ph) * 0.6,
                )

        self.cemetery_gate.update(dt, self.data.cemetery_gate_open)
        self.garden_fence.update(dt, self.data.garden_gate_open)
        self.inn_stations.update(time_s)
        self.frontier_outposts.update(time_s)
        self.strongholds.update(time_s)
        self.castle_growth.update(time_s)

        # 7. Update stationary overworld Faire Merchants (idle sway, nameplates & speech bubbles)
        self._update_overworld_npc_visuals(px, pz, dt_s=dt)
        if self._overworld_npc_visuals:
            self._npc_ui_root.enabled = bool(self.root.enabled and show_npc_ui)
            for nvis in self._overworld_npc_visuals:
                dx = nvis.npc.x - px
                dz = nvis.npc.z - pz
                near = (dx * dx + dz * dz) <= (60.0 * 60.0)
                _set_enabled(nvis.root, near)
                nvis.update(time_s, show_ui=(near and bool(self.root.enabled) and show_npc_ui))
