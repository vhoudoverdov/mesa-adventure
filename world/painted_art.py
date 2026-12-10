"""Alternate art-medium renderers (Oil Painting & Roman Mosaic) for the cross-stitch subject grids.

Reuses the 42x28 colour-character subject grids and floss palette from `world.cross_stitch_art`,
re-rendering them as a different physical medium onto one cached Panda3D `Texture` per (style, theme),
plus a style-matched Z-fighting-free frame:

* ``oil``    - chunky impasto brush dabs oriented by subject (sky horizontal, grass vertical, foliage
               swirled), per-dab colour wobble, raised light/dark paint ridges, warm aged varnish and
               vignette; heavy stepped gilt frame with a brass nameplate.
* ``mosaic`` - 2x2 hand-laid tesserae per grid cell with grout gaps, per-tile jitter / inset / glaze
               highlight, the folk border kept as a classic mosaic guilloche band; set into a carved
               cream-stone surround.
"""
from __future__ import annotations

import math
import zlib

import numpy as np
from panda3d.core import Texture as PandaTexture
from ursina import Entity, Texture, color
from ursina.shaders import lit_with_shadows_shader

from world.cross_stitch_art import _GRID_H, _GRID_W, _PAL, CROSS_STITCH_THEMES, _build_pattern_grid

ART_STYLES: tuple[str, ...] = ("oil", "mosaic")

_ART_CACHE: dict[tuple[str, str], Texture] = {}

# Warm painterly ground colours for empty ('.') linen cells, by theme
_OIL_GROUND: dict[str, tuple[int, int, int]] = {
    "fruit_bowl": (62, 44, 32),        # classic dark umber still-life backdrop
    "woodland_birds": (176, 196, 186), # soft misty sage
    "songbird_wreath": (70, 52, 40),   # dark warm backdrop
}
_OIL_GROUND_DEFAULT = (210, 196, 160)

_SKYISH = set("SW")
_GRASSY = set("GLg")
_LEAFY = set("gGVvPRY")


def _grid_rgb(theme: str, ground: tuple[int, int, int]) -> tuple[np.ndarray, list[list[str]]]:
    grid = _build_pattern_grid(theme)
    arr = np.empty((_GRID_H, _GRID_W, 3), dtype=np.float32)
    for gy in range(_GRID_H):
        for gx in range(_GRID_W):
            arr[gy, gx] = _PAL.get(grid[gy][gx], ground)
    return arr, grid


def _to_texture(rgb: np.ndarray, name: str) -> Texture:
    """rgb: (H, W, 3) float image with row 0 = TOP. Flips for Panda3D (row 0 = bottom)."""
    h, w, _ = rgb.shape
    rgba = np.empty((h, w, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(rgb[::-1], 0, 255).astype(np.uint8)
    rgba[..., 3] = 255
    ptex = PandaTexture(name)
    ptex.setup2dTexture(w, h, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(rgba.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_clamp)
    ptex.setWrapV(PandaTexture.WM_clamp)
    ptex.setMagfilter(PandaTexture.FT_linear)
    ptex.setMinfilter(PandaTexture.FT_linear)
    return Texture(ptex)


# --------------------------------------------------------------------------------------------- oil
def render_oil_rgb(theme: str) -> np.ndarray:
    """Return the oil-painting image (row 0 = top) as a float32 (H, W, 3) array."""
    ground = _OIL_GROUND.get(theme, _OIL_GROUND_DEFAULT)
    cells, grid = _grid_rgb(theme, ground)
    # Paintings drop the sampler's stitched folk border: crop to the 36x22 interior.
    cells = cells[3:-3, 3:-3]
    grid = [row[3:-3] for row in grid[3:-3]]
    gh, gw = cells.shape[:2]
    cp = 12
    h, w = gh * cp, gw * cp
    rng = np.random.default_rng(zlib.crc32(f"oil:{theme}".encode()))

    # 1. Soft underpainting: upsample cells then blur so shapes melt into each other a little.
    under = np.repeat(np.repeat(cells, cp, axis=0), cp, axis=1)
    for _ in range(3):
        under = 0.2 * (under + np.roll(under, 4, 0) + np.roll(under, -4, 0) + np.roll(under, 4, 1) + np.roll(under, -4, 1))
    img = under.copy()

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 2. Impasto dabs, back-to-front: big loose strokes first, smaller detail strokes on top.
    for n_dabs, length, width in ((900, 22.0, 9.0), (2600, 13.0, 5.5)):
        for _ in range(n_dabs):
            cx = rng.uniform(0, w)
            cy = rng.uniform(0, h)
            gx = min(gw - 1, int(cx // cp))
            gy = min(gh - 1, int(cy // cp))
            ch = grid[gy][gx]
            base = cells[gy, gx]
            if ch in _SKYISH:
                ang = rng.normal(0.0, 0.12)
            elif ch in _GRASSY:
                ang = math.pi / 2 + rng.normal(0.0, 0.35)
            elif ch in _LEAFY:
                ang = rng.uniform(0, math.pi)
            else:
                ang = rng.normal(0.0, 0.5) + (math.pi / 2 if rng.random() < 0.35 else 0.0)
            L = length * rng.uniform(0.7, 1.25)
            W = width * rng.uniform(0.75, 1.2)
            r = int(L * 0.5 + W) + 2
            x0, x1 = max(0, int(cx) - r), min(w, int(cx) + r)
            y0, y1 = max(0, int(cy) - r), min(h, int(cy) + r)
            if x0 >= x1 or y0 >= y1:
                continue
            dx = xx[y0:y1, x0:x1] - cx
            dy = yy[y0:y1, x0:x1] - cy
            ca, sa = math.cos(ang), math.sin(ang)
            u = dx * ca + dy * sa      # along stroke
            v = -dx * sa + dy * ca     # across stroke
            # Rounded-end brush footprint with slightly ragged bristle edge
            mask = (np.abs(u) / (L * 0.5)) ** 2 + (np.abs(v) / (W * 0.5)) ** 4 <= 1.0
            if not mask.any():
                continue
            wobble = 1.0 + rng.normal(0.0, 0.055, 3)
            col = np.clip(base * wobble, 0, 255)
            # Bristle streaks along the stroke + raised ridge lit from the upper-left
            streak = 1.0 + 0.06 * np.sin(v * 2.3 + rng.uniform(0, 6.28))
            # Paint ridge: the flank facing the upper-left light catches light, the other falls into shade.
            # Across-stroke unit normal is (-sin, cos); light comes from (-0.6, -0.8) in image space.
            flank = np.clip(v / (W * 0.5), -1.0, 1.0)
            facing_light = 0.6 * sa - 0.8 * ca
            shade = (streak + 0.13 * flank * facing_light)[..., None]
            region = img[y0:y1, x0:x1]
            region[mask] = (col[None, None, :] * shade)[mask]

    # 3. Aged warm varnish, gentle vignette and faint canvas weave.
    img *= np.array([1.02, 0.97, 0.84], dtype=np.float32)
    nx = (xx / w - 0.5) * 2.0
    ny = (yy / h - 0.5) * 2.0
    vign = 1.0 - 0.28 * np.clip(nx * nx * 0.8 + ny * ny, 0.0, 1.4) ** 1.4
    img *= vign[..., None]
    weave = 1.0 - 0.035 * (((xx.astype(np.int32) // 2 + yy.astype(np.int32) // 2) & 1))
    img *= weave[..., None]
    return img


# ------------------------------------------------------------------------------------------ mosaic
def render_mosaic_rgb(theme: str) -> np.ndarray:
    """Return the mosaic image (row 0 = top) as a float32 (H, W, 3) array."""
    cells, _ = _grid_rgb(theme, (226, 214, 188))
    sub = 2          # tesserae per grid cell, per axis
    tp = 6           # pixels per tessera (incl. 1px grout)
    h, w = _GRID_H * sub * tp, _GRID_W * sub * tp
    rng = np.random.default_rng(zlib.crc32(f"mosaic:{theme}".encode()))
    grout = np.array([120, 112, 100], dtype=np.float32)
    img = np.empty((h, w, 3), dtype=np.float32)
    img[:] = grout
    # Grout gets a slight mottled cement texture
    img *= (1.0 + rng.normal(0.0, 0.04, (h, w)))[..., None]

    for ty in range(_GRID_H * sub):
        for tx in range(_GRID_W * sub):
            base = cells[ty // sub, tx // sub]
            # Hand-cut stone/glass: per-tile tint & brightness jitter
            tile = np.clip(base * (1.0 + rng.normal(0.0, 0.07)) * (1.0 + rng.normal(0.0, 0.035, 3)), 0, 255)
            # Irregular inset so tiles never line up perfectly
            l = int(rng.integers(0, 2))
            t = int(rng.integers(0, 2))
            r = tp - 1 - int(rng.integers(0, 2))
            b = tp - 1 - int(rng.integers(0, 2))
            y0, x0 = ty * tp, tx * tp
            img[y0 + t:y0 + b, x0 + l:x0 + r] = tile
            # Glazed bevel: lighter top-left edge, darker bottom-right edge
            img[y0 + t, x0 + l:x0 + r] = np.clip(tile * 1.14 + 8, 0, 255)
            img[y0 + t:y0 + b, x0 + l] = np.clip(tile * 1.08 + 4, 0, 255)
            img[y0 + b - 1, x0 + l:x0 + r] = tile * 0.82
            img[y0 + t:y0 + b, x0 + r - 1] = tile * 0.86
    return img


def get_art_texture(style: str, theme: str) -> Texture:
    """Return a cached Texture of `theme` rendered in `style` ('oil' or 'mosaic')."""
    key_theme = theme if theme in CROSS_STITCH_THEMES else "fruit_bowl"
    key = (style, key_theme)
    cached = _ART_CACHE.get(key)
    if cached is not None:
        return cached
    rgb = render_oil_rgb(key_theme) if style == "oil" else render_mosaic_rgb(key_theme)
    tex = _to_texture(rgb, f"art_{style}_{key_theme}")
    _ART_CACHE[key] = tex
    return tex


# ------------------------------------------------------------------------------------------ frames
def mount_art_frame(
    frame_lit_parent: Entity,
    canvas_parent: Entity,
    pos: tuple[float, float, float],
    facing: str,
    theme: str,
    style: str,
    *,
    width: float = 1.66,
    height: float = 1.12,
) -> Entity:
    """Mount a style-matched, Z-fighting-free frame (batched into `frame_lit_parent`) holding one
    textured art quad (parented to `canvas_parent`). Layer depths are staggered >= 0.008u."""
    cx, cy, cz = pos
    basis = {
        "S": ((0.0, -1.0), 0.0),
        "N": ((0.0, 1.0), 180.0),
        "E": ((1.0, 0.0), -90.0),
        "W": ((-1.0, 0.0), 90.0),
    }
    (nx, nz), yaw_deg = basis[facing]
    ux, uz = (1.0, 0.0) if facing in ("N", "S") else (0.0, 1.0)

    def _fbox(u: float, v: float, n_off: float, su: float, sv: float, sn: float, rgb: tuple[int, int, int]) -> None:
        sx, sz = (su, sn) if facing in ("N", "S") else (sn, su)
        Entity(
            parent=frame_lit_parent,
            model="cube",
            position=(cx + u * ux + n_off * nx, cy + v, cz + u * uz + n_off * nz),
            scale=(sx, sv, sz),
            color=color.rgb32(*rgb),
            shader=lit_with_shadows_shader,
        )

    def _rails(w_: float, h_: float, rail: float, n_off: float, depth: float, top: tuple, side: tuple) -> None:
        _fbox(0.0, (h_ - rail) * 0.5, n_off, w_, rail, depth, top)
        _fbox(0.0, -(h_ - rail) * 0.5, n_off, w_, rail, depth, top)
        _fbox(-(w_ - rail) * 0.5, 0.0, n_off, rail, h_ - 2.0 * rail, depth, side)
        _fbox((w_ - rail) * 0.5, 0.0, n_off, rail, h_ - 2.0 * rail, depth, side)

    if style == "oil":
        # Heavy stepped gilt frame: dark bole outer lip -> broad gold moulding -> bright gold sight edge
        gold_dk, gold, gold_hi, bole = (142, 104, 38), (196, 154, 62), (232, 196, 104), (74, 46, 26)
        _rails(width, height, 0.070, 0.050, 0.085, gold_dk, gold_dk)
        w2, h2 = width - 0.14, height - 0.14
        _rails(w2, h2, 0.060, 0.062, 0.070, gold, gold)
        w3, h3 = w2 - 0.12, h2 - 0.12
        _fbox(0.0, 0.0, 0.015, w3, h3, 0.025, bole)
        _rails(w3, h3, 0.022, 0.070, 0.060, gold_hi, gold_hi)
        art_w, art_h = w3 - 0.044 + 0.008, h3 - 0.044 + 0.008
        # Little brass nameplate below the frame
        _fbox(0.0, -height * 0.5 - 0.075, 0.030, 0.36, 0.085, 0.030, (206, 170, 84))
        _fbox(0.0, -height * 0.5 - 0.075, 0.044, 0.30, 0.040, 0.022, (92, 66, 30))
    else:
        # Mosaic set into a carved travertine-slate surround with a terracotta inner band
        stone_top, stone_side, stone_dk, terra = (148, 136, 116), (130, 118, 100), (96, 86, 72), (174, 86, 52)
        _rails(width, height, 0.085, 0.048, 0.072, stone_top, stone_side)
        w2, h2 = width - 0.17, height - 0.17
        _fbox(0.0, 0.0, 0.014, w2, h2, 0.020, stone_dk)
        _rails(w2, h2, 0.026, 0.064, 0.056, terra, terra)
        art_w, art_h = w2 - 0.052 + 0.008, h2 - 0.052 + 0.008
        # Corner rosette blocks cleanly proud of both stone rails (0.084) and terracotta band (0.092)
        for su in (-1.0, 1.0):
            for sv in (-1.0, 1.0):
                _fbox(su * (width - 0.085) * 0.5, sv * (height - 0.085) * 0.5, 0.068, 0.10, 0.10, 0.072, stone_dk)

    canvas = Entity(
        parent=canvas_parent,
        model="quad",
        position=(cx + 0.048 * nx, cy, cz + 0.048 * nz),
        scale=(art_w, art_h),
        rotation=(0.0, yaw_deg, 0.0),
        texture=get_art_texture(style, theme),
        color=color.white,
        shader=lit_with_shadows_shader,
    )
    return canvas
