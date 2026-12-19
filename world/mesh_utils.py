"""Shared Ursina/Panda3D static mesh, packed vertex buffer, and scene cleanup memory helpers."""
from __future__ import annotations

from typing import Any

import numpy as np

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
                src = mesh_importer.load_model(stem, application.asset_folder, use_deepcopy=True)
                if src is None:
                    src = mesh_importer.load_model(
                        stem, application.internal_models_compressed_folder, use_deepcopy=True
                    )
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
        pass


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
                pass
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
    """Detach an Ursina AmbientLight/DirectionalLight from Panda3D `scene` before destroying."""
    if light is None:
        return
    try:
        from ursina import scene as _u_scene

        for child in light.getChildren():
            _u_scene.clearLight(child)
    except Exception:
        pass
