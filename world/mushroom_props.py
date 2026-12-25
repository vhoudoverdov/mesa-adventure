"""Rounded, faceted mushrooms of Mushroom Hollow, baked into the static prop chunks.

Caps are surfaces of revolution. Giant caps are lit, so their facets read as a dome, and only the rim, gills and
spots glow. Small ground mushrooms glow all over and stay very low-poly, as there are many of them.
"""
from __future__ import annotations

import math

from ursina import Entity, Mesh, Vec3, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from core.diagnostics import note_swallowed

Rgb = tuple[int, int, int]
Profile = tuple[tuple[float, float], ...]  # (radius, height) pairs, bottom / centre first

STEM_CREAM: Rgb = (226, 220, 208)
SKIRT_GREY: Rgb = (198, 190, 178)
SMALL_STEM: Rgb = (218, 214, 206)

# Cap silhouettes in unit radius and unit height
CAP_PROFILES: dict[str, Profile] = {
    "dome": ((1.00, 0.00), (0.97, 0.28), (0.80, 0.62), (0.50, 0.87), (0.00, 1.00)),
    "bell": ((1.00, 0.00), (0.86, 0.20), (0.72, 0.55), (0.46, 0.85), (0.00, 1.00)),
    "parasol": ((1.00, 0.18), (0.90, 0.40), (0.55, 0.72), (0.26, 0.86), (0.00, 1.00)),
}
# Giant shape -> (cap base height, cap radius, cap height), before the toadstool's own scale
GIANT_SHAPES: dict[str, tuple[float, float, float]] = {
    "dome": (2.10, 1.42, 1.05),
    "bell": (1.85, 1.15, 1.65),
    "parasol": (2.25, 1.65, 0.80),
}
_SHAPE_CYCLE = ("dome", "bell", "dome", "parasol")
# Lighter toward the crown: (first profile point, last profile point, brightness change)
_CAP_BANDS = ((0, 1, -18), (1, 3, 6), (3, 4, 38))
# (angle around the cap, height on the cap, size)
_SPOTS = ((0, 0.97, 0.20), (40, 0.62, 0.19), (165, 0.70, 0.16), (250, 0.45, 0.14), (310, 0.74, 0.13), (105, 0.36, 0.12))

_STEM: Profile = ((1.55, 0.0), (1.45, 0.09), (1.0, 0.22), (0.82, 0.55), (0.78, 1.0))
_SKIRT: Profile = ((0.80, -0.55), (1.45, -0.45), (0.85, 0.55))
_SMALL_STEM: Profile = ((1.25, -0.5), (0.72, 0.5))
_SPOT: Profile = ((1.0, 0.12), (0.0, 0.75))

_MODEL_CACHE: dict[str, str] = {}


def revolve(profile: Profile, sides: int) -> tuple[list[Vec3], list[Vec3]]:
    """Flat-shaded triangles of `profile` spun around the Y axis, wound like Panda3D's cube (faces outward)."""
    verts: list[Vec3] = []
    normals: list[Vec3] = []
    for (r0, y0), (r1, y1) in zip(profile, profile[1:]):
        out_r, out_y = y1 - y0, r0 - r1
        for s in range(sides):
            a, b = math.tau * s / sides, math.tau * (s + 1) / sides
            mid = (a + b) * 0.5
            outward = Vec3(math.cos(mid) * out_r, out_y, math.sin(mid) * out_r)
            low_a, low_b = (Vec3(math.cos(t) * r0, y0, math.sin(t) * r0) for t in (a, b))
            high_a, high_b = (Vec3(math.cos(t) * r1, y1, math.sin(t) * r1) for t in (a, b))
            for tri in ((low_a, high_a, low_b), (low_b, high_a, high_b)):
                normal = (tri[2] - tri[0]).cross(tri[1] - tri[0])
                if normal.length() < 1e-6:  # collapsed against the axis
                    continue
                if normal.dot(outward) < 0:
                    tri, normal = (tri[0], tri[2], tri[1]), -normal
                verts.extend(tri)
                normals.extend([normal.normalized()] * 3)
    return verts, normals


def _model(name: str, profile: Profile, sides: int) -> str | Mesh:
    """Registered model name for a revolved profile (the mesh itself when no app is running)."""
    cached = _MODEL_CACHE.get(name)
    if cached is not None:
        return cached
    verts, normals = revolve(profile, sides)
    mesh = Mesh(vertices=verts, normals=normals, mode="triangle")
    try:
        from ursina import application, mesh_importer

        if getattr(application, "base", None) is not None:
            mesh.name = name
            mesh_importer.imported_meshes[name] = mesh
            _MODEL_CACHE[name] = name
            return name
    except Exception:
        note_swallowed()
    return mesh


def _shade(rgb: Rgb, change: int) -> Rgb:
    return tuple(max(0, min(255, c + change)) for c in rgb)


def _part(parent: Entity, model, pos, scale, rgb: Rgb, *, glow: bool = False, rot=(0.0, 0.0, 0.0)) -> Entity:
    return Entity(
        parent=parent, model=model, position=pos, scale=scale, rotation=rot, color=color.rgb32(*rgb),
        shader=unlit_shader if glow else lit_with_shadows_shader, unlit=glow, double_sided=True,
    )


def _cap_bands(parent: Entity, kind: str, base: float, radius: float, height: float, rgb: Rgb,
               sides: int, *, glow: bool) -> None:
    profile = CAP_PROFILES[kind]
    for i, (first, last, change) in enumerate(_CAP_BANDS):
        model = _model(f"_mesa_cap_{kind}_{sides}_{i}", profile[first : last + 1], sides)
        _part(parent, model, (0.0, base, 0.0), (radius, height, radius), _shade(rgb, change), glow=glow)


def _surface_at(profile: Profile, y: float, radius: float, height: float) -> tuple[float, float]:
    """Unit radius of the cap at unit height `y`, and how far the surface leans there (degrees from flat)."""
    for (r0, y0), (r1, y1) in zip(profile, profile[1:]):
        if y0 <= y <= y1:
            r = r0 + (r1 - r0) * (y - y0) / max(1e-6, y1 - y0)
            return r, math.degrees(math.atan2((y1 - y0) * height, (r0 - r1) * radius))
    return 0.0, 0.0


def emit_giant_toadstool(lit: Entity, glow: Entity, sc: float, cap_rgb: Rgb, spot_rgb: Rgb, shape: str) -> None:
    """One giant toadstool standing at the origin of the `lit` and `glow` pivots."""
    base, radius, height = (v * sc for v in GIANT_SHAPES[shape])
    stem_top = base + 0.15 * sc
    stem_r = 0.30 * sc
    _part(lit, _model("_mesa_shroom_stem", _STEM, 9), (0.0, 0.0, 0.0), (stem_r, stem_top, stem_r), STEM_CREAM)
    _part(lit, _model("_mesa_shroom_skirt", _SKIRT, 9), (0.0, stem_top * 0.64, 0.0),
          (stem_r, 0.20 * sc, stem_r), SKIRT_GREY)

    _cap_bands(lit, shape, base, radius, height, cap_rgb, 11, glow=False)
    profile = CAP_PROFILES[shape]
    lip = profile[0][1]
    rim: Profile = ((0.97, lip - 0.07), (1.03, lip - 0.03), (1.00, lip + 0.02))
    gills: Profile = ((0.0, lip - 0.22), (0.55, lip - 0.16), (0.97, lip - 0.07))
    for name, part_profile, rgb in (("rim", rim, _shade(cap_rgb, 45)), ("gills", gills, _shade(cap_rgb, -55))):
        model = _model(f"_mesa_cap_{shape}_{name}", part_profile, 11)
        _part(glow, model, (0.0, base, 0.0), (radius, height, radius), rgb, glow=True)

    spot = _model("_mesa_shroom_spot", _SPOT, 6)
    for angle, at, size in _SPOTS:
        crown = at >= 0.95
        y = at if crown else max(lip, at)
        r, lean = _surface_at(profile, y, radius, height)
        holder = Entity(parent=glow, rotation_y=angle)
        _part(holder, spot, (r * radius * 0.98, base + y * height - 0.01, 0.0),
              (size * sc, size * sc * 0.5, size * sc), spot_rgb, glow=True,
              rot=(0.0, 0.0, 0.0 if crown else min(75.0, lean)))


def giant_shape(variant: int) -> str:
    return _SHAPE_CYCLE[variant % len(_SHAPE_CYCLE)]


def has_young(variant: int) -> bool:
    """Whether a young toadstool grows at this giant's foot (kept out of step with shape and colour cycles)."""
    return variant % 7 in (0, 3)


def emit_small_mushroom(lit: Entity, glow: Entity, pos: tuple[float, float, float], stem_height: float,
                        stem_width: float, cap_width: float, cap_rgb: Rgb) -> None:
    """A tiny ground mushroom whose stem starts at `pos`."""
    x, y, z = pos
    stem = _model("_mesa_shroom_stem_small", _SMALL_STEM, 6)
    _part(lit, stem, (x, y + stem_height * 0.5, z), (stem_width * 0.55, stem_height, stem_width * 0.55), SMALL_STEM)
    holder = Entity(parent=glow, position=(x, y + stem_height - 0.03, z))
    _cap_bands(holder, "dome", 0.0, cap_width * 0.62, cap_width * 0.55, cap_rgb, 6, glow=True)
