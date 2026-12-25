"""Shared Ursina/Panda3D static mesh, packed vertex buffer, and scene cleanup memory helpers."""
from __future__ import annotations

import sys
from typing import Any

import numpy as np

from core.entity_updates import run_entity_updates
from core.diagnostics import note_swallowed

_PACKED_VFORMAT = None
_NAMED_MODEL_TRI_CACHE: dict[str, tuple[np.ndarray, np.ndarray | None]] = {}


def _get_packed_vertex_format():
    """Return a cached Panda3D GeomVertexFormat for interleaved (vertex:3f, normal:3f, color:4f)."""
    global _PACKED_VFORMAT
    if _PACKED_VFORMAT is None:
        from panda3d.core import Geom, GeomVertexArrayFormat, GeomVertexFormat

        af = GeomVertexArrayFormat()
        af.addColumn("vertex", 3, Geom.NT_float32, Geom.C_point)
        af.addColumn("normal", 3, Geom.NT_float32, Geom.C_normal)
        af.addColumn("color", 4, Geom.NT_float32, Geom.C_color)
        _PACKED_VFORMAT = GeomVertexFormat.registerFormat(GeomVertexFormat(af))
    return _PACKED_VFORMAT


def _triangulate_mesh_data(mesh_obj: Any) -> tuple[np.ndarray, np.ndarray | None]:
    """Extract unrolled (3*T, 3) float32 triangle vertices and optional (3*T, 4) colors from an Ursina Mesh."""
    raw_verts = getattr(mesh_obj, "vertices", None)
    if not raw_verts:
        return np.empty((0, 3), dtype=np.float32), None
    first = raw_verts[0]
    if isinstance(first, (int, float)):
        v_arr = np.asarray(raw_verts, dtype=np.float32).reshape(-1, 3)
    else:
        v_arr = np.array([(v[0], v[1], v[2]) for v in raw_verts], dtype=np.float32)

    raw_tris = getattr(mesh_obj, "triangles", None)
    tri_idx: np.ndarray | None = None
    if raw_tris:
        idx: list[int] = []
        for t in raw_tris:
            if isinstance(t, int):
                idx.append(t)
            elif len(t) == 3:
                idx.extend(t)
            elif len(t) == 4:
                idx.extend((t[0], t[1], t[2], t[2], t[3], t[0]))
        usable = (len(idx) // 3) * 3
        if usable == 0:
            return np.empty((0, 3), dtype=np.float32), None
        tri_idx = np.asarray(idx[:usable], dtype=np.int32)
        tri_verts = v_arr[tri_idx]
    else:
        usable = (len(v_arr) // 3) * 3
        if usable == 0:
            return np.empty((0, 3), dtype=np.float32), None
        tri_verts = v_arr[:usable]

    raw_cols = getattr(mesh_obj, "colors", None)
    tri_cols: np.ndarray | None = None
    if raw_cols:
        c_arr = np.array(
            [(c[0], c[1], c[2], c[3] if len(c) > 3 else 1.0) for c in raw_cols],
            dtype=np.float32,
        )
        if tri_idx is not None and len(c_arr) > int(tri_idx.max()):
            tri_cols = c_arr[tri_idx]
        elif len(c_arr) >= len(tri_verts):
            tri_cols = c_arr[: len(tri_verts)]
    return tri_verts, tri_cols


def _extract_geom_node_tris(model_np: Any) -> tuple[np.ndarray, np.ndarray | None]:
    """Fallback triangle extractor reading directly from a Panda3D NodePath's GeomNodes."""
    from panda3d.core import GeomVertexReader

    chunks: list[np.ndarray] = []
    for np_geom in model_np.findAllMatches("**/+GeomNode"):
        gnode = np_geom.node()
        net_mat = np.array(np_geom.getTransform(model_np).getMat(), dtype=np.float32).reshape(4, 4)
        for gi in range(gnode.getNumGeoms()):
            geom = gnode.getGeom(gi).decompose()
            vdata = geom.getVertexData()
            reader = GeomVertexReader(vdata, "vertex")
            verts: list[tuple[float, float, float]] = []
            while not reader.isAtEnd():
                p = reader.getData3f()
                verts.append((p[0], p[1], p[2]))
            if not verts:
                continue
            v_arr = np.asarray(verts, dtype=np.float32)
            v_arr = v_arr @ net_mat[:3, :3] + net_mat[3, :3]
            for pi in range(geom.getNumPrimitives()):
                prim = geom.getPrimitive(pi)
                idx = [prim.getVertex(vi) for vi in range(prim.getNumVertices())]
                usable = (len(idx) // 3) * 3
                if usable > 0:
                    chunks.append(v_arr[np.asarray(idx[:usable], dtype=np.int32)])
    if not chunks:
        return np.empty((0, 3), dtype=np.float32), None
    return np.concatenate(chunks, axis=0), None


def _get_model_triangles(model: Any) -> tuple[np.ndarray, np.ndarray | None]:
    """Return (tri_verts, tri_cols) for an Entity.model, caching named Ursina primitives once."""
    raw_verts = getattr(model, "vertices", None)
    if raw_verts:
        return _triangulate_mesh_data(model)

    mname = getattr(model, "name", None)
    if isinstance(mname, str) and mname:
        cached = _NAMED_MODEL_TRI_CACHE.get(mname)
        if cached is not None:
            return cached
        from ursina import application, mesh_importer

        src = mesh_importer.imported_meshes.get(mname)
        if src is None or not getattr(src, "vertices", None):
            stem = mname.split(".")[0]
            src = mesh_importer.imported_meshes.get(stem)
            if src is None or not getattr(src, "vertices", None):
                src = mesh_importer.load_model(
                    stem, application.internal_models_compressed_folder, use_deepcopy=True
                )
                if src is None:
                    src = mesh_importer.load_model(stem, application.asset_folder, use_deepcopy=True)
        if src is not None and getattr(src, "vertices", None):
            res = _triangulate_mesh_data(src)
        elif hasattr(model, "findAllMatches"):
            res = _extract_geom_node_tris(model)
        else:
            res = (np.empty((0, 3), dtype=np.float32), None)
        if len(res[0]) > 0:
            _NAMED_MODEL_TRI_CACHE[mname] = res
        return res

    if hasattr(model, "findAllMatches"):
        return _extract_geom_node_tris(model)
    return np.empty((0, 3), dtype=np.float32), None


def prune_scene_entities(dead_ids: set[int]) -> None:
    """Remove a batch of destroyed Entity ids from Ursina's global scene.entities list in one O(N) pass."""
    if not dead_ids:
        return
    try:
        from ursina import scene as _u_scene

        _u_scene.entities[:] = [ent for ent in _u_scene.entities if id(ent) not in dead_ids]
    except Exception:
        note_swallowed()


def _bulk_destroy_subtree_entities(
    entities: list[Any],
    *,
    recursive: bool = False,
    deferred_dead_ids: set[int] | None = None,
) -> None:
    """Tear down combined child Entities without O(N^2) per-entity `scene.entities.remove()` scans."""
    if not entities:
        return
    if recursive:
        expanded: list[Any] = []
        seen_exp: set[int] = set()
        stack = list(reversed(entities))
        while stack:
            node = stack.pop()
            nid = id(node)
            if nid in seen_exp or getattr(node, "eternal", False):
                continue
            seen_exp.add(nid)
            expanded.append(node)
            sub = getattr(node, "children", None)
            if sub:
                stack.extend(reversed(sub))
        entities = expanded

    try:
        from ursina import scene as _u_scene

        collidables = getattr(_u_scene, "collidables", None)
    except Exception:
        collidables = None

    dead_ids = {id(e) for e in entities}
    touched_parents: list[Any] = []
    seen_parent_ids: set[int] = set()

    for e in reversed(entities):
        col = getattr(e, "_collider", None)
        if col:
            try:
                col.remove()
            except Exception:
                note_swallowed()
        if collidables and e in collidables:
            collidables.discard(e)
        on_destroy = getattr(e, "on_destroy", None)
        if callable(on_destroy):
            on_destroy()

        parent = getattr(e, "_parent", None)
        parent_alive = (
            parent is not None
            and id(parent) not in dead_ids
            and (not hasattr(parent, "isEmpty") or not parent.isEmpty())
        )
        if parent_alive and id(parent) not in seen_parent_ids:
            seen_parent_ids.add(id(parent))
            touched_parents.append(parent)

        # Preserve any non-destroyed child entities attached beneath a combined entity
        children = getattr(e, "_children", None)
        if children and parent_alive:
            for ch in list(children):
                if id(ch) not in dead_ids and (not hasattr(ch, "isEmpty") or not ch.isEmpty()):
                    ch.parent = parent

        if hasattr(e, "hasPythonTag") and not e.isEmpty() and e.hasPythonTag("Entity"):
            e.clearPythonTag("Entity")
        if hasattr(e, "removeNode") and not e.isEmpty():
            e.removeNode()

    for parent in touched_parents:
        p_children = getattr(parent, "_children", None)
        if p_children:
            p_children[:] = [c for c in p_children if id(c) not in dead_ids]

    if deferred_dead_ids is not None:
        deferred_dead_ids.update(dead_ids)
    else:
        prune_scene_entities(dead_ids)


def pack_vertex_arrays(
    verts: np.ndarray,
    normals: np.ndarray,
    colors: np.ndarray,
) -> np.ndarray:
    """Pack float32 (N, 3) verts, (N, 3) normals, and (N, 3|4) colors into a contiguous (N, 10) float32 buffer."""
    n = int(len(verts))
    buf = np.empty((n, 10), dtype=np.float32)
    buf[:, 0:3] = verts
    buf[:, 3:6] = normals
    if colors.shape[1] == 3:
        buf[:, 6:9] = colors
        buf[:, 9] = 1.0
    else:
        buf[:, 6:10] = colors
    return buf


def make_packed_geom_node(buf: np.ndarray, name: str = "chunk_geom"):
    """Create a static Panda3D NodePath(GeomNode) directly from a contiguous (N, 10) float32 array.

    Bypasses Ursina's Python Vec3/Color vertex lists entirely via a single zero-copy memoryview write.
    """
    from panda3d.core import Geom, GeomNode, GeomTriangles, GeomVertexData, NodePath

    arr = np.ascontiguousarray(buf, dtype=np.float32)
    n = int(arr.shape[0])
    fmt = _get_packed_vertex_format()
    vdata = GeomVertexData(name, fmt, Geom.UHStatic)
    vdata.unclean_set_num_rows(n)
    if n > 0:
        memoryview(vdata.modify_array(0)).cast("B")[:] = memoryview(arr).cast("B")
    prim = GeomTriangles(Geom.UHStatic)
    if n > 65000:
        prim.set_index_type(Geom.NT_uint32)
    if n > 0:
        prim.add_next_vertices(n)
        prim.close_primitive()
    geom = Geom(vdata)
    geom.add_primitive(prim)
    gn = GeomNode(name)
    gn.add_geom(geom)
    return NodePath(gn)


def extract_bucket_packed_buffer(
    bucket: Any,
    *,
    compute_flat_normals: bool = True,
    auto_destroy: bool = True,
    deferred_dead_ids: set[int] | None = None,
) -> np.ndarray | None:
    """Combine a bucket's subtree directly in O(subtree) without scanning global `scene.entities`."""
    children = getattr(bucket, "children", None)
    if not children:
        return None

    stack: list[Any] = list(reversed(children))
    vert_parts: list[np.ndarray] = []
    col_specs: list[tuple[int, np.ndarray | None, tuple[float, float, float, float]]] = []
    to_destroy: list[Any] = []
    total_verts = 0

    while stack:
        e = stack.pop()
        sub = getattr(e, "children", None)
        if sub:
            stack.extend(reversed(sub))
        if not getattr(e, "enabled", True):
            continue
        model = getattr(e, "model", None)
        if model is None or getattr(e, "scripts", None) or getattr(e, "eternal", False):
            continue
        if not hasattr(model, "getTransform"):
            continue

        local_verts, local_cols = _get_model_triangles(model)
        n_v = int(len(local_verts))
        if n_v < 3:
            if auto_destroy:
                to_destroy.append(e)
            continue

        mat = model.getTransform(bucket).getMat()
        m4 = np.array(mat, dtype=np.float32).reshape(4, 4)
        world_verts = local_verts @ m4[:3, :3] + m4[3, :3]
        vert_parts.append(world_verts)

        ec = getattr(e, "_color", None)
        if ec is None:
            ec = getattr(e, "color", (1.0, 1.0, 1.0, 1.0))
        rgba = (float(ec[0]), float(ec[1]), float(ec[2]), float(ec[3]) if len(ec) > 3 else 1.0)
        col_specs.append((n_v, local_cols, rgba))
        total_verts += n_v

        if auto_destroy:
            to_destroy.append(e)

    if auto_destroy and to_destroy:
        _bulk_destroy_subtree_entities(to_destroy, deferred_dead_ids=deferred_dead_ids)

    usable = (total_verts // 3) * 3
    if usable < 3:
        return None

    buf = np.empty((usable, 10), dtype=np.float32)
    off = 0
    for v_part, (n_v, local_cols, rgba) in zip(vert_parts, col_specs):
        end = min(usable, off + n_v)
        span = end - off
        if span <= 0:
            break
        buf[off:end, 0:3] = v_part[:span]
        if local_cols is not None:
            buf[off:end, 6:10] = local_cols[:span] * np.asarray(rgba, dtype=np.float32)
        else:
            buf[off:end, 6] = rgba[0]
            buf[off:end, 7] = rgba[1]
            buf[off:end, 8] = rgba[2]
            buf[off:end, 9] = rgba[3]
        off = end

    if compute_flat_normals:
        n_tris = usable // 3
        tris = buf[:, 0:3].reshape(n_tris, 3, 3)
        n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        safe = lens > 1e-6
        n = np.where(safe, n / np.where(safe, lens, 1.0), np.array([0.0, 1.0, 0.0], dtype=np.float32))
        buf[:, 3:6] = np.repeat(n, 3, axis=0)
    else:
        buf[:, 3:5] = 0.0
        buf[:, 4] = 1.0
        buf[:, 5] = 0.0

    return buf


def batch_static_bucket(
    bucket: Any,
    *,
    emissive: bool = False,
    lit_shader: Any = None,
    apply_shader: bool = True,
    double_sided: bool = True,
    name: str = "static_batch",
) -> Any:
    """Combine a static Entity bucket into 1 zero-copy GeomNode with NaN-safe flat normals."""
    buf = extract_bucket_packed_buffer(bucket, compute_flat_normals=(not emissive))
    if buf is None:
        return None
    gn = make_packed_geom_node(buf, name=name)
    bucket.model = gn
    if apply_shader:
        from ursina.shaders import lit_with_shadows_shader, unlit_shader

        if not emissive:
            bucket.shader = lit_shader if lit_shader is not None else lit_with_shadows_shader
        else:
            bucket.shader = unlit_shader
            bucket.unlit = True
    if double_sided:
        bucket.double_sided = True
    return gn


def extract_entities_packed_buffer(
    pivot: Any,
    entities: list[Any],
    *,
    compute_flat_normals: bool = True,
    auto_destroy: bool = True,
    deferred_dead_ids: set[int] | None = None,
) -> np.ndarray | None:
    """Combine an explicit list of leaf Entities relative to `pivot` into a (N, 10) float32 buffer."""
    if not entities:
        return None

    vert_parts: list[np.ndarray] = []
    col_specs: list[tuple[int, np.ndarray | None, tuple[float, float, float, float]]] = []
    to_destroy: list[Any] = []
    total_verts = 0

    for e in entities:
        if not getattr(e, "enabled", True):
            continue
        model = getattr(e, "model", None)
        if model is None or not hasattr(model, "getTransform"):
            continue
        local_verts, local_cols = _get_model_triangles(model)
        n_v = int(len(local_verts))
        if n_v < 3:
            if auto_destroy:
                to_destroy.append(e)
            continue

        mat = model.getTransform(pivot).getMat()
        m4 = np.array(mat, dtype=np.float32).reshape(4, 4)
        world_verts = local_verts @ m4[:3, :3] + m4[3, :3]
        vert_parts.append(world_verts)

        ec = getattr(e, "_color", None)
        if ec is None:
            ec = getattr(e, "color", (1.0, 1.0, 1.0, 1.0))
        rgba = (float(ec[0]), float(ec[1]), float(ec[2]), float(ec[3]) if len(ec) > 3 else 1.0)
        col_specs.append((n_v, local_cols, rgba))
        total_verts += n_v
        if auto_destroy:
            to_destroy.append(e)

    if auto_destroy and to_destroy:
        _bulk_destroy_subtree_entities(to_destroy, deferred_dead_ids=deferred_dead_ids)

    usable = (total_verts // 3) * 3
    if usable < 3:
        return None

    buf = np.empty((usable, 10), dtype=np.float32)
    off = 0
    for v_part, (n_v, local_cols, rgba) in zip(vert_parts, col_specs):
        end = min(usable, off + n_v)
        span = end - off
        if span <= 0:
            break
        buf[off:end, 0:3] = v_part[:span]
        if local_cols is not None:
            buf[off:end, 6:10] = local_cols[:span] * np.asarray(rgba, dtype=np.float32)
        else:
            buf[off:end, 6] = rgba[0]
            buf[off:end, 7] = rgba[1]
            buf[off:end, 8] = rgba[2]
            buf[off:end, 9] = rgba[3]
        off = end

    if compute_flat_normals:
        n_tris = usable // 3
        tris = buf[:, 0:3].reshape(n_tris, 3, 3)
        n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        safe = lens > 1e-6
        n = np.where(safe, n / np.where(safe, lens, 1.0), np.array([0.0, 1.0, 0.0], dtype=np.float32))
        buf[:, 3:6] = np.repeat(n, 3, axis=0)
    else:
        buf[:, 3:5] = 0.0
        buf[:, 4] = 1.0
        buf[:, 5] = 0.0
    return buf


class _BoneBatchTintProxy:
    """Adapter exposing `.color = ...` for a per-bone vertex-colored monster GeomNode batch."""

    __slots__ = ("_ent", "_last_color", "_rgba_key")
    _NEUTRAL = 200.0 / 255.0

    def __init__(self, ent: Any) -> None:
        self._ent = ent
        self._last_color = getattr(ent, "color", None)
        self._rgba_key: tuple[float, float, float, float] = (self._NEUTRAL, self._NEUTRAL, self._NEUTRAL, 1.0)

    @property
    def color(self) -> Any:
        return self._last_color

    @color.setter
    def color(self, val: Any) -> None:
        self._last_color = val
        r = float(val[0])
        g = float(val[1])
        b = float(val[2])
        a = float(val[3]) if len(val) > 3 else 1.0
        key = (round(r, 4), round(g, 4), round(b, 4), round(a, 4))
        if key == self._rgba_key:
            return
        self._rgba_key = key
        ent = self._ent
        if hasattr(ent, "isEmpty") and ent.isEmpty():
            return
        if r >= 0.99 and g >= 0.99 and b >= 0.99 and a >= 0.99:
            # White hit-flash overrides per-vertex colors to solid white
            ent.setTransparency(0)
            ent.setColorScale(1.0, 1.0, 1.0, 1.0)
            ent.setColor(1.0, 1.0, 1.0, 1.0, 1)
            return
        base = self._NEUTRAL
        ent.setColorOff()
        if abs(r - base) < 0.012 and abs(g - base) < 0.012 and abs(b - base) < 0.012 and a >= 0.999:
            ent.setTransparency(0)
            ent.setColorScale(1.0, 1.0, 1.0, 1.0)
        else:
            ent.setTransparency(1 if a < 0.999 else 0)
            ent.setColorScale(min(2.0, r / base), min(2.0, g / base), min(2.0, b / base), a)

    @property
    def enabled(self) -> bool:
        return bool(self._ent.enabled)

    @enabled.setter
    def enabled(self, val: bool) -> None:
        if bool(self._ent.enabled) != bool(val):
            self._ent.enabled = bool(val)


def _collect_referenced_node_ids(
    obj: Any,
    out: set[int],
    *,
    NodePathCls: Any,
    exclude_attrs: tuple[str, ...] = (),
    depth: int = 0,
    max_depth: int = 3,
    seen_containers: set[int] | None = None,
) -> None:
    """Record `id(node)` for every Panda3D NodePath reachable from `obj`'s attributes/containers."""
    if obj is None or isinstance(obj, (int, float, str, bytes, bool)):
        return
    if isinstance(obj, NodePathCls):
        out.add(id(obj))
        return
    if depth > max_depth:
        return
    if seen_containers is None:
        seen_containers = set()
    oid = id(obj)
    if oid in seen_containers:
        return
    seen_containers.add(oid)

    if isinstance(obj, (list, tuple, set)):
        for item in obj:
            _collect_referenced_node_ids(
                item,
                out,
                NodePathCls=NodePathCls,
                depth=depth + 1,
                max_depth=max_depth,
                seen_containers=seen_containers,
            )
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, NodePathCls):
                out.add(id(k))
            _collect_referenced_node_ids(
                v,
                out,
                NodePathCls=NodePathCls,
                depth=depth + 1,
                max_depth=max_depth,
                seen_containers=seen_containers,
            )
    elif hasattr(obj, "__dict__"):
        excl = set(exclude_attrs) if depth == 0 else ()
        for attr, val in vars(obj).items():
            if attr in excl:
                continue
            _collect_referenced_node_ids(
                val,
                out,
                NodePathCls=NodePathCls,
                depth=depth + 1,
                max_depth=max_depth,
                seen_containers=seen_containers,
            )


def _is_batchable_static_leaf(e: Any, referenced_ids: set[int]) -> tuple[bool, bool]:
    """Return `(eligible, is_unlit)` for an immediate child leaf Entity of a bone pivot."""
    if id(e) in referenced_ids:
        return False, False
    if getattr(e, "children", None):
        return False, False
    if not getattr(e, "enabled", True):
        return False, False
    if getattr(e, "model", None) is None or getattr(e, "texture", None) is not None:
        return False, False
    if getattr(e, "scripts", None) or getattr(e, "eternal", False) or getattr(e, "_collider", None) is not None:
        return False, False
    ec = getattr(e, "_color", None)
    if ec is None:
        ec = getattr(e, "color", None)
    if ec is not None and len(ec) > 3 and float(ec[3]) < 0.999:
        return False, False
    return True, bool(getattr(e, "unlit", False))


def batch_rig_static_bones(
    rig: Any,
    *,
    root_attr: str = "root",
    exclude_attrs: tuple[str, ...] = ("_parts",),
) -> int:
    """Batch unreferenced static leaf cubes under each bone pivot of an articulated character rig.

    No-ops automatically in headless `_ShimEntity` mode (`application.base is None`) so Wiki 3D SVG
    exports and Z-fighting geometry audits inspect original unbatched primitives.
    """
    from panda3d.core import NodePath
    from ursina import Entity, application

    if getattr(application, "base", None) is None:
        return 0
    root = getattr(rig, root_attr, None)
    if not isinstance(root, NodePath) or root.isEmpty():
        return 0

    raw_parts = getattr(rig, "_parts", None)
    has_parts = isinstance(raw_parts, list)
    parts_id_set: set[int] = set()
    if has_parts:
        for item in raw_parts:
            if not isinstance(item, tuple) or len(item) != 2:
                return 0
            rgb = item[1]
            if not isinstance(rgb, tuple) or len(rgb) != 3:
                return 0
            parts_id_set.add(id(item[0]))

    referenced_ids: set[int] = {id(root)}
    _collect_referenced_node_ids(
        rig,
        referenced_ids,
        NodePathCls=NodePath,
        exclude_attrs=exclude_attrs,
        max_depth=3,
    )

    from ursina.shaders import lit_with_shadows_shader, unlit_shader

    pivots: list[Any] = []
    stack: list[Any] = [root]
    while stack:
        node = stack.pop()
        sub = getattr(node, "children", None)
        if sub:
            pivots.append(node)
            stack.extend(reversed(sub))

    dead_ids: set[int] = set()
    combined_part_ids: set[int] = set()
    new_part_proxies: list[tuple[Any, tuple[int, int, int]]] = []
    batches_created = 0

    for piv in pivots:
        tip_fx = getattr(piv, "_staff_tip_fx", None)
        if tip_fx is not None:
            _collect_referenced_node_ids(tip_fx, referenced_ids, NodePathCls=NodePath, max_depth=3)

        lit_leaves: list[Any] = []
        unlit_leaves: list[Any] = []
        for ch in list(getattr(piv, "children", ())):
            ok, is_unlit = _is_batchable_static_leaf(ch, referenced_ids)
            if not ok:
                continue
            cid = id(ch)
            if has_parts:
                if not is_unlit and cid in parts_id_set:
                    lit_leaves.append(ch)
                elif is_unlit and cid not in parts_id_set:
                    unlit_leaves.append(ch)
            else:
                if is_unlit:
                    unlit_leaves.append(ch)
                else:
                    lit_leaves.append(ch)

        if len(lit_leaves) >= 2:
            leaf_ids = [id(e) for e in lit_leaves]
            buf = extract_entities_packed_buffer(
                piv, lit_leaves, compute_flat_normals=True, auto_destroy=True, deferred_dead_ids=dead_ids
            )
            if buf is not None:
                lit_ent = Entity(
                    parent=piv,
                    model=make_packed_geom_node(buf, name="bone_lit_batch"),
                    shader=lit_with_shadows_shader,
                    double_sided=True,
                )
                batches_created += 1
                if has_parts:
                    combined_part_ids.update(leaf_ids)
                    new_part_proxies.append((_BoneBatchTintProxy(lit_ent), (200, 200, 200)))

        if len(unlit_leaves) >= 2:
            buf_u = extract_entities_packed_buffer(
                piv, unlit_leaves, compute_flat_normals=False, auto_destroy=True, deferred_dead_ids=dead_ids
            )
            if buf_u is not None:
                Entity(
                    parent=piv,
                    model=make_packed_geom_node(buf_u, name="bone_unlit_batch"),
                    shader=unlit_shader,
                    unlit=True,
                    double_sided=True,
                )
                batches_created += 1

    if dead_ids:
        prune_scene_entities(dead_ids)
    if has_parts and combined_part_ids:
        rig._parts = [pair for pair in raw_parts if id(pair[0]) not in combined_part_ids] + new_part_proxies
    return batches_created


def batch_entity_group_by_parent(entities: list[Any]) -> list[Any]:
    """Batch dynamic equipment/armor overlay leaf Entities per parent bone pivot into 1 GeomNode each."""
    from panda3d.core import NodePath
    from ursina import Entity, application

    if getattr(application, "base", None) is None or len(entities) < 2:
        return entities
    if not isinstance(entities[0], NodePath):
        return entities

    referenced_ids: set[int] = set()
    by_parent: dict[int, tuple[Any, list[Any]]] = {}
    for e in entities:
        par = getattr(e, "parent", None)
        if par is None or not isinstance(par, NodePath) or par.isEmpty():
            continue
        tip_fx = getattr(par, "_staff_tip_fx", None)
        if tip_fx is not None:
            _collect_referenced_node_ids(tip_fx, referenced_ids, NodePathCls=NodePath, max_depth=3)

    for e in entities:
        par = getattr(e, "parent", None)
        if par is None or not isinstance(par, NodePath) or par.isEmpty():
            continue
        ok, is_unlit = _is_batchable_static_leaf(e, referenced_ids)
        if ok and not is_unlit:
            pid = id(par)
            slot = by_parent.get(pid)
            if slot is None:
                by_parent[pid] = (par, [e])
            else:
                slot[1].append(e)

    if not any(len(grp) >= 2 for _, grp in by_parent.values()):
        return entities

    from ursina.shaders import lit_with_shadows_shader

    dead_ids: set[int] = set()
    consumed_ids: set[int] = set()
    new_batches: list[Any] = []
    for par, grp in by_parent.values():
        if len(grp) < 2:
            continue
        grp_ids = [id(e) for e in grp]
        buf = extract_entities_packed_buffer(
            par, grp, compute_flat_normals=True, auto_destroy=True, deferred_dead_ids=dead_ids
        )
        if buf is not None:
            consumed_ids.update(grp_ids)
            new_batches.append(
                Entity(
                    parent=par,
                    model=make_packed_geom_node(buf, name="equip_bone_batch"),
                    shader=lit_with_shadows_shader,
                    double_sided=True,
                )
            )

    if dead_ids:
        prune_scene_entities(dead_ids)
    if not consumed_ids:
        return entities
    return [e for e in entities if id(e) not in consumed_ids] + new_batches


def batch_part_tuples_by_parent(part_tuples: list[tuple[Any, Any, bool]]) -> list[tuple[Any, Any, bool]]:
    """Batch `(ent, rgb, unlit)` equipment part tuples per parent bone pivot when only lifecycle destroy is needed."""
    if len(part_tuples) < 2:
        return part_tuples
    ents = [t[0] for t in part_tuples]
    orig_ids = {id(e) for e in ents}
    compacted = batch_entity_group_by_parent(ents)
    if compacted is ents:
        return part_tuples
    surviving_ids = {id(e) for e in compacted}
    kept = [t for t in part_tuples if id(t[0]) in surviving_ids]
    added = [(e, (200, 200, 200), False) for e in compacted if id(e) not in orig_ids]
    return kept + added


def release_static_mesh_buffers(mesh: Any) -> None:
    """Release Python-side vertex/normal/color/uv/triangle lists on an already-generated static Mesh.

    Once Ursina's ``Mesh.generate()`` has populated the underlying Panda3D C++ ``GeomNode``,
    retaining the Python lists of ``Vec3``/``Color`` objects serves no purpose for static geometry
    and accounts for tens to hundreds of megabytes of avoidable Python heap RAM.
    """
    if mesh is None:
        return
    for attr in ("vertices", "normals", "colors", "uvs", "triangles"):
        val = getattr(mesh, attr, None)
        if isinstance(val, list):
            val.clear()
        elif val is not None:
            setattr(mesh, attr, [])
    if getattr(mesh, "vertex_buffer", None) is not None:
        mesh.vertex_buffer = None
    if getattr(mesh, "_generated_vertices", None) is not None:
        mesh._generated_vertices = None


def destroy_scene_light(light: Any) -> None:
    """Detach an Ursina AmbientLight/DirectionalLight from Panda3D `render` & `scene` and prune its sequences."""
    if light is None:
        return
    try:
        import builtins
        from ursina import application as _u_app, scene as _u_scene

        _p3d_render = getattr(builtins, "render", None)
        light_nodes = list(light.getChildren())
        lnp = getattr(light, "_light_np", None)
        if lnp is not None and lnp not in light_nodes:
            light_nodes.append(lnp)
        for child in light_nodes:
            _u_scene.clearLight(child)
            if _p3d_render is not None:
                _p3d_render.clearLight(child)
        seqs = getattr(_u_app, "sequences", None)
        if seqs:
            seqs[:] = [
                s
                for s in seqs
                if not any(
                    light in (getattr(f, "args", ()) or ())
                    or light is getattr(getattr(f, "func", None), "__self__", None)
                    for f in (getattr(s, "funcs", ()) or ())
                )
            ]
    except Exception:
        note_swallowed()


_TEXT_FONT_FIX_INSTALLED: bool = False
_TEXTURE_DEL_FIX_INSTALLED: bool = False


def install_texture_del_fix() -> None:
    """Ensure Ursina's `Texture(PandaTexture)` branch initializes `_cached_image = None`.

    Stock Ursina only sets `self._cached_image` in the `Path` and `PIL.Image` branches of
    `Texture.__init__`, so procedural `Texture(PandaTexture)` instances raise `AttributeError`
    inside `Texture.__del__` (and `.width`/`.height`) when garbage-collected or at shutdown.
    """
    global _TEXTURE_DEL_FIX_INSTALLED
    if _TEXTURE_DEL_FIX_INSTALLED:
        return
    try:
        from ursina import Texture

        orig_init = Texture.__init__

        def _safe_texture_init(self, *args, **kwargs):
            self._cached_image = None
            orig_init(self, *args, **kwargs)

        Texture.__init__ = _safe_texture_init
        _TEXTURE_DEL_FIX_INSTALLED = True
    except Exception:
        note_swallowed()


def install_idle_entity_skip_fix() -> None:
    """Swap the running app's entity pass for `core.entity_updates.run_entity_updates` (see that module).

    Call after `Ursina()` exists: its update task is already bound, so the task itself is replaced.
    """
    from ursina import application
    from panda3d.core import ClockObject

    app = getattr(application, "base", None)
    if app is None or getattr(app, "_idle_entity_skip", False) or not hasattr(app, "_update_task"):
        return
    um = sys.modules["ursina.main"]

    def _update(task):
        if application.calculate_dt:
            um.time.dt_unscaled = ClockObject.getGlobalClock().getDt()
            um.time.dt = um.time.dt_unscaled * application.time_scale
        um.mouse.update()
        main_update = getattr(um.__main__, "update", None)
        if main_update and not application.paused:
            main_update()
        for seq in application.sequences:
            seq.update()
        run_entity_updates(um.scene.entities, application.paused)
        return task.cont

    app.taskMgr.remove(app._update_task)
    app._update_task = app.taskMgr.add(_update, "update")
    app._idle_entity_skip = True


def install_unchanged_enabled_skip() -> None:
    """Make assigning `enabled` its current value free.

    Stock Ursina stashes / unstashes the node on every assignment, and per-frame visibility code (HUD text,
    nameplates, the sky) mostly re-assigns what is already there. The stash state is checked too, because
    re-parenting can leave a node's stash out of step with its flag; entities with loose children still run
    the full setter so the children follow.
    """
    from ursina import Entity

    prop = Entity.enabled
    if getattr(prop.fset, "_skips_unchanged", False):
        return
    full_set = prop.fset

    def _set(self, value):
        if (self.__dict__.get("_enabled") is value and not self.loose_children
                and self.is_stashed() is not value):
            return
        full_set(self, value)

    _set._skips_unchanged = True
    Entity.enabled = property(prop.fget, _set)


def install_text_font_cache_fix() -> None:
    """Stop Ursina's `Text.font` setter from wiping Panda3D's shared DynamicTextFont atlas on every `Text()`.

    Stock Ursina calls `self._font.clear()` unconditionally inside `Text.font = ...` even though
    `loader.loadFont()` returns the shared `FontPool` singleton. Every new `Text` (HUD, nameplate,
    interior sign, UI label) therefore orphans the previous 256x256 `DynamicTextPage` textures still
    referenced by live `TextNode`s and forces FreeType to re-rasterize glyphs onto fresh atlas pages
    (~0.6-1.1 MB leaked per zone visit). Only clear/reconfigure when `pixels_per_unit` actually changes.
    """
    global _TEXT_FONT_FIX_INSTALLED
    if _TEXT_FONT_FIX_INSTALLED:
        return
    try:
        import builtins
        from ursina import Text

        if not hasattr(Text, "font") or not isinstance(Text.font, property):
            return

        def _get_font(self):
            return self._font

        def _set_font(self, value):
            font = builtins.loader.loadFont(value)
            if not font:
                return
            self._font = font
            target_res = float(getattr(Text, "default_resolution", 54.0))
            if hasattr(font, "getPixelsPerUnit") and hasattr(font, "setPixelsPerUnit"):
                cur_res = float(font.getPixelsPerUnit())
                if abs(cur_res - target_res) > 1e-3:
                    font.clear()
                    font.setPixelsPerUnit(target_res)
            target_lh = float(getattr(self, "line_height", 1.0))
            if hasattr(font, "getLineHeight") and hasattr(font, "setLineHeight"):
                if abs(float(font.getLineHeight()) - target_lh) > 1e-4:
                    font.setLineHeight(target_lh)
            if getattr(self, "text", ""):
                self.text = self.raw_text

        def _get_res(self):
            return self._font.getPixelsPerUnit()

        def _set_res(self, value):
            font = getattr(self, "_font", None)
            if font is None or not hasattr(font, "setPixelsPerUnit"):
                return
            target = float(value)
            if abs(float(font.getPixelsPerUnit()) - target) > 1e-3:
                font.clear()
                font.setPixelsPerUnit(target)

        Text.font = property(_get_font, _set_font)
        Text.resolution = property(_get_res, _set_res)
        _TEXT_FONT_FIX_INSTALLED = True
    except Exception:
        note_swallowed()
    install_texture_del_fix()


def flush_panda_state_caches(*, flush_geom_cache: bool = False) -> tuple[int, int]:
    """Reclaim dead Panda3D C++ RenderState/TransformState pool entries (and optional GeomCache).

    Building and tearing down interiors, dungeons, or streamed chunks creates thousands of short-lived
    leaf entities before static batching destroys them; Panda3D's incremental state GC lags behind and
    retains dead C++ states until `garbageCollect()` runs.
    """
    try:
        from panda3d.core import GeomCacheManager, RenderState, TransformState

        rs = int(RenderState.garbageCollect())
        ts = int(TransformState.garbageCollect())
        if flush_geom_cache:
            GeomCacheManager.getGlobalPtr().flush()
        return rs, ts
    except Exception:
        return 0, 0


def lit_box(parent, pos, scale, rgb, rot=(0.0, 0.0, 0.0), emissive: bool = False):
    """One cube prop part: shadow-lit, or unlit and full-bright when `emissive`."""
    from ursina import Entity, color
    from ursina.shaders import lit_with_shadows_shader, unlit_shader

    return Entity(
        parent=parent,
        model="cube",
        position=pos,
        scale=scale,
        rotation=rot,
        color=color.rgb32(*rgb),
        shader=unlit_shader if emissive else lit_with_shadows_shader,
        unlit=emissive,
    )
