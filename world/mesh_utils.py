"""Shared Ursina/Panda3D static mesh, packed vertex buffer, and scene cleanup memory helpers."""
from __future__ import annotations

from typing import Any

import numpy as np

_PACKED_VFORMAT = None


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


def extract_bucket_packed_buffer(bucket: Any, *, compute_flat_normals: bool = True) -> np.ndarray | None:
    """Combine an Entity bucket's children once, compute NaN-safe flat normals, and return a (N, 10) float32 buffer."""
    if not bucket.children:
        return None
    mesh = bucket.combine(auto_destroy=True)
    if mesh is None or not mesh.vertices:
        return None
    verts = np.array([(v[0], v[1], v[2]) for v in mesh.vertices], dtype=np.float32)
    n_verts = len(verts)
    if n_verts < 3:
        release_static_mesh_buffers(mesh)
        return None
    n_tris = n_verts // 3
    usable = n_tris * 3
    verts = verts[:usable]

    if compute_flat_normals:
        tris = verts.reshape(n_tris, 3, 3)
        n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.maximum(lens, 1e-6)
        norms = np.repeat(n, 3, axis=0)
    else:
        norms = np.zeros((usable, 3), dtype=np.float32)
        norms[:, 1] = 1.0

    raw_cols = getattr(mesh, "colors", None)
    if raw_cols and len(raw_cols) >= usable:
        cols = np.array([(c[0], c[1], c[2], c[3]) for c in raw_cols[:usable]], dtype=np.float32)
    else:
        cols = np.ones((usable, 4), dtype=np.float32)

    release_static_mesh_buffers(mesh)
    return pack_vertex_arrays(verts, norms, cols)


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
