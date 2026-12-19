"""Painted book-spine rows: one textured quad stands in for a whole shelf of upright books.

Building every volume as its own spine + page-block + rib cube cost ~7.8k ``Entity`` objects and a
multi-second ``combine()`` on entering Crownwatch Library. Under the isometric-only camera a row of
spines reads identically as a painted strip, so each shelf row is now ONE quad sampling a window of
a small cached atlas of procedurally painted spine rows (``ROW_VARIANTS`` rows stacked vertically).

* ``get_book_atlas()``       - process-wide cached Panda3D ``Texture`` (built once, ~2 MB).
* ``pick_row_window()``      - deterministic variant + window length snapped to a book boundary so a
                               quad never ends mid-volume.
* ``BookRowMeshBuilder``     - accumulates quads for any number of rows into ONE static ``Mesh``.
"""
from __future__ import annotations

import random

import numpy as np
from panda3d.core import Texture as PandaTexture
from ursina import Mesh, Texture, Vec2, Vec3

PPU = 160  # texture pixels per world unit
ROW_H_U = 0.60  # world height covered by one row strip (tallest book is 0.57)
ROW_H_PX = int(ROW_H_U * PPU)  # 96
ATLAS_W_U = 4.5  # widest shelf pack (4.8u unit minus uprights/cornice margins)
ATLAS_W_PX = int(ATLAS_W_U * PPU)  # 720
ROW_VARIANTS = 16

_THICK = (0.058, 0.068, 0.078, 0.064, 0.088, 0.072, 0.098, 0.062)
_HEIGHT = (0.43, 0.49, 0.54, 0.46, 0.57, 0.41, 0.52, 0.48)
_PALETTE = (
    (152, 40, 38), (42, 78, 146), (48, 112, 68), (168, 122, 46), (112, 56, 126),
    (158, 78, 42), (86, 54, 34), (36, 54, 92), (128, 36, 54), (58, 108, 114),
)
_BACK = np.array((34, 21, 12), dtype=np.float32)  # dark recess behind the spines
_GILT = np.array((214, 174, 72), dtype=np.float32)
_LABEL = np.array((226, 208, 160), dtype=np.float32)

_ATLAS: Texture | None = None
_BOUNDARIES: list[list[int]] = []  # per variant: pixel x of every book's right edge (ascending)


def _paint_row(rng: random.Random) -> tuple[np.ndarray, list[int]]:
    """Paint one (ROW_H_PX, ATLAS_W_PX, 3) strip, row 0 = TOP. Returns (pixels, book right-edges)."""
    img = np.empty((ROW_H_PX, ATLAS_W_PX, 3), dtype=np.float32)
    # Back recess: darker toward the top (shadow under the shelf above).
    grad = np.linspace(0.55, 1.0, ROW_H_PX, dtype=np.float32)[:, None, None]
    img[:] = _BACK * grad
    edges: list[int] = []
    x = 0
    prev_c = -1
    while True:
        bw = max(6, round(rng.choice(_THICK) * PPU))
        if x + bw > ATLAS_W_PX:
            break
        bh = round(rng.choice(_HEIGHT) * PPU)
        c = rng.randrange(len(_PALETTE))
        if c == prev_c:
            c = (c + 1) % len(_PALETTE)
        prev_c = c
        base = np.array(_PALETTE[c], dtype=np.float32)
        top = ROW_H_PX - bh
        # Per-book tonal wobble plus left-lit / right-shadowed rounded spine.
        tone = 1.0 + rng.uniform(-0.10, 0.10)
        cols = np.ones(bw, dtype=np.float32)
        cols[0] = 1.28
        cols[-1] = 0.62
        if bw > 8:
            cols[-2] = 0.80
        vgrad = np.linspace(0.78, 1.0, bh, dtype=np.float32)  # top dimmer, base brighter
        block = (base * tone)[None, None, :] * cols[None, :, None] * vgrad[:, None, None]
        img[top:, x : x + bw] = block
        # Gilt bands on ~1 in 3 volumes (same rule as the old rib boxes).
        if rng.random() < 0.34 and bw >= 9:
            for f in (0.24, 0.76):
                ry = ROW_H_PX - int(bh * f)
                img[ry - 1 : ry + 1, x + 1 : x + bw - 1] = _GILT * 0.95
        # Small title label on ~1 in 4 thicker spines.
        elif rng.random() < 0.28 and bw >= 10 and bh > 50:
            ly = ROW_H_PX - int(bh * 0.62)
            img[ly : ly + max(6, bh // 6), x + 2 : x + bw - 2] = _LABEL * 0.86
        # Dark seam between volumes.
        gap = 1 + (1 if rng.random() < 0.25 else 0)
        edges.append(x + bw)
        x += bw + gap
    return img, edges


def get_book_atlas() -> Texture:
    """Return the cached atlas (ROW_VARIANTS strips stacked top→bottom)."""
    global _ATLAS
    if _ATLAS is not None:
        return _ATLAS
    rng = random.Random(0xB00C5)
    rows = []
    _BOUNDARIES.clear()
    for _ in range(ROW_VARIANTS):
        img, edges = _paint_row(rng)
        rows.append(img)
        _BOUNDARIES.append(edges)
    atlas = np.concatenate(rows, axis=0)  # row 0 = top of variant 0
    h, w, _ = atlas.shape
    rgba = np.empty((h, w, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(atlas[::-1], 0, 255).astype(np.uint8)  # Panda: row 0 = bottom
    rgba[..., 3] = 255
    ptex = PandaTexture("library_book_rows")
    ptex.setup2dTexture(w, h, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(rgba.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_clamp)
    ptex.setWrapV(PandaTexture.WM_clamp)
    ptex.setMagfilter(PandaTexture.FT_linear)
    ptex.setMinfilter(PandaTexture.FT_linear_mipmap_linear)
    _ATLAS = Texture(ptex)
    return _ATLAS


def pick_row_window(variant_hash: int, max_len_u: float) -> tuple[int, float]:
    """Pick a variant and the longest book-aligned window <= ``max_len_u`` world units.

    Returns (variant, length_in_world_units); length is 0.0 if not even one book fits.
    """
    get_book_atlas()
    variant = variant_hash % ROW_VARIANTS
    limit_px = min(int(max_len_u * PPU), ATLAS_W_PX)
    best = 0
    for e in _BOUNDARIES[variant]:
        if e <= limit_px:
            best = e
        else:
            break
    return variant, best / PPU


class BookRowMeshBuilder:
    """Collects vertical, outward-facing book-row quads into a single static ``Mesh``."""

    def __init__(self) -> None:
        self._verts: list[Vec3] = []
        self._uvs: list[Vec2] = []
        self._norms: list[Vec3] = []
        self._tris: list[tuple[int, int, int]] = []

    def __len__(self) -> int:
        return len(self._verts) // 4

    def add_row(
        self,
        origin: tuple[float, float],
        u_axis: tuple[float, float],
        normal: tuple[float, float],
        u0: float,
        length: float,
        y0: float,
        variant: int,
        depth: float,
    ) -> None:
        """Add one row. ``origin`` is the unit centre (x, z); ``u_axis``/``normal`` are unit XZ vectors."""
        if length <= 0.0:
            return
        cx, cz = origin
        ux, uz = u_axis
        nx, nz = normal
        ax, az = cx + nx * depth + ux * u0, cz + nz * depth + uz * u0
        bx, bz = ax + ux * length, az + uz * length
        y1 = y0 + ROW_H_U
        # Atlas uv (v=0 bottom): variant 0 occupies the TOP band.
        v_hi = 1.0 - variant / ROW_VARIANTS
        v_lo = v_hi - 1.0 / ROW_VARIANTS
        u_hi = (length * PPU) / ATLAS_W_PX
        i = len(self._verts)
        self._verts += [Vec3(ax, y0, az), Vec3(bx, y0, bz), Vec3(bx, y1, bz), Vec3(ax, y1, az)]
        self._uvs += [Vec2(0.0, v_lo), Vec2(u_hi, v_lo), Vec2(u_hi, v_hi), Vec2(0.0, v_hi)]
        self._norms += [Vec3(nx, 0.0, nz)] * 4
        # Winding chosen so the front face looks along -normal in Ursina's left-handed space.
        cross_y = ux * nz - uz * nx
        if cross_y > 0:
            self._tris += [(i, i + 2, i + 1), (i, i + 3, i + 2)]
        else:
            self._tris += [(i, i + 1, i + 2), (i, i + 2, i + 3)]

    def build(self) -> Mesh | None:
        if not self._verts:
            return None
        from world.mesh_utils import release_static_mesh_buffers

        m = Mesh(vertices=self._verts, triangles=self._tris, uvs=self._uvs, normals=self._norms, static=True)
        release_static_mesh_buffers(m)
        self._verts.clear()
        self._tris.clear()
        self._uvs.clear()
        self._norms.clear()
        return m
