"""Flat 2D sprites of the blocky 3D specimens (fish, ores, herbs, dishes, potions, forge pieces, familiars).

The Catch Book tiles show a little picture of each specimen. Rather than hand-drawing 244 icons, the same
builders that make the live 3D specimen are run once, their cubes are read back (`collect_boxes`) and painted
as a shaded three-quarter view with Pillow (`render_icon`). Everything here is plain Python + numpy + Pillow,
so it is unit-testable without a window; the Catch Book turns the resulting image into a `Texture`.

Transform conventions follow the Wiki exporter (`wiki/app.js`): Ursina position / rotation (Y-X-Z order,
roll negated) / scale, y up, with models that are not a unit cube (custom `Mesh`) reduced to their bounding box.
"""
from __future__ import annotations

import math
from itertools import product
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageDraw

ICON_W, ICON_H = 72, 44          # final sprite size (aspect matches the tile's picture window)
_SS = 4                          # supersampling factor for smooth polygon edges
_MARGIN = 3                      # empty border (final px) around the specimen
_VIEW_YAW_DEG, _VIEW_PITCH_DEG = -32.0, 20.0
_LIGHT = np.array([-0.35, 0.75, 0.55])
_LIGHT = _LIGHT / np.linalg.norm(_LIGHT)
SILHOUETTE_RGB = (58, 44, 32)    # undiscovered specimens: flat dark cut-out
STAR_RGB, STAR_OUTLINE_RGB = (240, 172, 20), (104, 60, 8)  # "variant obtained" tile badge: deep gold, dark rim

_CUBE = np.array(list(product((-0.5, 0.5), repeat=3)), dtype=float)  # index = 4*xb + 2*yb + zb
# (outward normal, 4 corner indices in loop order)
_FACES: tuple[tuple[tuple[float, float, float], tuple[int, int, int, int]], ...] = (
    ((1, 0, 0), (4, 5, 7, 6)),
    ((-1, 0, 0), (0, 1, 3, 2)),
    ((0, 1, 0), (2, 3, 7, 6)),
    ((0, -1, 0), (0, 1, 5, 4)),
    ((0, 0, 1), (1, 3, 7, 5)),
    ((0, 0, -1), (0, 2, 6, 4)),
)

Box = tuple[np.ndarray, tuple[int, int, int, int]]  # (8x3 world corners, rgba)


def _rot_yxz(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    """Three.js 'YXZ' Euler (the Wiki's reading of Ursina rotations): R = Ry * Rx * Rz(-roll)."""
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), -math.radians(rz_deg)
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    ry_m = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx_m = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    rz_m = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return ry_m @ rx_m @ rz_m


def _model_bounds(model: Any) -> tuple[np.ndarray, np.ndarray]:
    """Local-space (min, max) of an entity's model; unit cube unless it is a custom mesh with vertices."""
    unit = (np.full(3, -0.5), np.full(3, 0.5))
    if model is None or getattr(model, "name", "") in ("cube", "quad", "sphere", "diamond", "circle", ""):
        verts = None
    else:
        verts = getattr(model, "vertices", None)
    if not verts:
        return unit
    try:
        arr = np.array([tuple(v)[:3] for v in verts], dtype=float)
    except (TypeError, ValueError):
        return unit
    if arr.size == 0:
        return unit
    return arr.min(axis=0), arr.max(axis=0)


def collect_boxes(container: Any) -> list[Box]:
    """World-space boxes (8 corners + rgba) for every visible model under `container`'s children."""
    out: list[Box] = []

    def walk(ent: Any, parent_m: np.ndarray) -> None:
        if not getattr(ent, "enabled", True):
            return
        pos = np.array(tuple(ent.position)[:3], dtype=float)
        rot = tuple(ent.rotation)[:3]
        scl = np.array(tuple(ent.scale)[:3], dtype=float)
        local = np.eye(4)
        local[:3, :3] = _rot_yxz(*rot) @ np.diag(scl)
        local[:3, 3] = pos
        m = parent_m @ local
        model = getattr(ent, "model", None)
        if model is not None:
            col = getattr(ent, "color", None)
            rgba = tuple(int(max(0.0, min(1.0, float(c))) * 255) for c in (col or (1, 1, 1, 1)))
            if len(rgba) == 3:
                rgba = (*rgba, 255)
            if rgba[3] >= 12:
                lo, hi = _model_bounds(model)
                corners = lo + (_CUBE + 0.5) * (hi - lo)
                world = (m[:3, :3] @ corners.T).T + m[:3, 3]
                out.append((world, rgba))  # type: ignore[arg-type]
        for ch in list(getattr(ent, "children", ())):
            walk(ch, m)

    for child in list(getattr(container, "children", ())):
        walk(child, np.eye(4))
    return out


def render_star(size: int = 64) -> Image.Image:
    """Outlined five-pointed gold star on a transparent `size` x `size` sprite."""
    big = size * _SS
    mid, outer, inner = big / 2.0, big * 0.41, big * 0.17
    pts = [
        (mid + math.cos(a) * r, mid * 1.02 + math.sin(a) * r)  # nudged down: a star's points sit high in its circle
        for a, r in ((-math.pi / 2 + i * math.pi / 5, outer if i % 2 == 0 else inner) for i in range(10))
    ]
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.polygon(pts, fill=(*STAR_RGB, 255))
    draw.line(pts + pts[:2], fill=(*STAR_OUTLINE_RGB, 255), width=max(1, big // 14), joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def render_icon(
    boxes: Iterable[Box],
    *,
    width: int = ICON_W,
    height: int = ICON_H,
    silhouette: bool = False,
) -> Image.Image:
    """Paint boxes as a shaded 3/4 view, fitted and centred in a transparent `width` x `height` sprite."""
    boxes = list(boxes)
    img = Image.new("RGBA", (width * _SS, height * _SS), (0, 0, 0, 0))
    if not boxes:
        return img.resize((width, height), Image.LANCZOS)

    yaw, pitch = math.radians(_VIEW_YAW_DEG), math.radians(_VIEW_PITCH_DEG)
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    view = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])

    projected = [((view @ c.T).T, rgba) for c, rgba in boxes]
    allpts = np.concatenate([p for p, _ in projected], axis=0)
    lo, hi = allpts.min(axis=0), allpts.max(axis=0)
    span = np.maximum(hi - lo, 1e-6)
    inner_w, inner_h = (width - 2 * _MARGIN) * _SS, (height - 2 * _MARGIN) * _SS
    k = min(inner_w / span[0], inner_h / span[1])
    cx0 = (lo[0] + hi[0]) / 2.0
    cy0 = (lo[1] + hi[1]) / 2.0

    def to_px(pt: np.ndarray) -> tuple[float, float]:
        return (width * _SS / 2.0 + (pt[0] - cx0) * k, height * _SS / 2.0 - (pt[1] - cy0) * k)

    draw = ImageDraw.Draw(img)
    for pts, rgba in sorted(projected, key=lambda b: float(b[0][:, 2].mean())):  # far (low z) first; camera looks down -z
        r, g, b, a = rgba
        centre = pts.mean(axis=0)
        for normal, idx in _FACES:
            # face normal in view space via the box's own edge vectors (handles scale + rotation + mirroring)
            p0, p1, p2 = pts[idx[0]], pts[idx[1]], pts[idx[2]]
            n = np.cross(p1 - p0, p2 - p1)
            ln = float(np.linalg.norm(n))
            if ln < 1e-9:
                continue  # degenerate (zero-thickness) face
            n = n / ln
            if float(np.dot(n, pts[idx[0]] - centre)) < 0.0:
                n = -n  # make it point outward from the box centre
            if n[2] <= 0.0:
                continue  # back-facing
            if silhouette:
                fill = SILHOUETTE_RGB
                edge = SILHOUETTE_RGB
            else:
                lam = max(0.0, float(np.dot(n, _LIGHT)))
                shade = 0.52 + 0.48 * lam
                fill = (min(255, int(r * shade)), min(255, int(g * shade)), min(255, int(b * shade)))
                edge = (int(fill[0] * 0.62), int(fill[1] * 0.62), int(fill[2] * 0.62))
            poly = [to_px(pts[i]) for i in idx]
            draw.polygon(poly, fill=(*fill, a if a < 255 else 255), outline=(*edge, 255))
    return img.resize((width, height), Image.LANCZOS)
