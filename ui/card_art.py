"""Style C2 Tavern Woodblock Tile pixel-art card renderer & real-life ink-over-foil Holo effect.

Pure numpy pixel generation (headless-testable without Panda3D/OpenGL); Panda3D/Ursina `Texture`
creation happens lazily inside `card_texture()` / `card_icon_texture()` with nearest-neighbor
filtering, matching `ui/spell_art.py` and `ui/status_icons.py`.
"""
from __future__ import annotations

import colorsys
import math
from typing import Any

import numpy as np

from core.card_catalog import CARD_CATALOG, ELEMENT_BADGE_RGB
from core.card_sprites import PALETTE, get_card_sprite
from core.elements import Element

CARD_W: int = 72
CARD_H: int = 96
HOLO_PHASE_COUNT: int = 8  # discrete view-angle tilt frames cached lazily per card

# Crisp 4x5 pixel digits for Power 1..9
_DIGITS: dict[int, tuple[str, ...]] = {
    1: ("0100", "1100", "0100", "0100", "1110"),
    2: ("1110", "0001", "0110", "1000", "1111"),
    3: ("1110", "0001", "0110", "0001", "1110"),
    4: ("1001", "1001", "1111", "0001", "0001"),
    5: ("1111", "1000", "1110", "0001", "1110"),
    6: ("0111", "1000", "1110", "1001", "0110"),
    7: ("1111", "0001", "0010", "0100", "0100"),
    8: ("0110", "1001", "0110", "1001", "0110"),
    9: ("0110", "1001", "0111", "0001", "1110"),
}

# Crisp 5x5 pixel glyphs for every `core.elements.Element`
_ELEMENT_GLYPHS: dict[Element, tuple[str, ...]] = {
    Element.FIRE:      ("..1..", ".111.", "11.11", "11111", ".111."),
    Element.WATER:     ("..1..", ".111.", "11111", "11111", ".111."),
    Element.SHADOW:    (".111.", "11...", "11...", "11...", ".111."),
    Element.LIGHTNING: ("..11.", ".11..", "1111.", "..11.", ".11.."),
    Element.HOLY:      ("..1..", "..1..", "11111", "..1..", "..1.."),
    Element.NATURE:    ("..111", ".1111", "1111.", "111..", "1...."),
    Element.TIME:      ("11111", ".111.", "..1..", ".111.", "11111"),
    Element.ARCANE:    ("..1..", ".111.", "11.11", ".111.", "..1.."),
    Element.FROST:     ("1.1.1", ".111.", "11111", ".111.", "1.1.1"),
    Element.EARTH:     ("..1..", ".111.", ".111.", "11111", "11111"),
}

# Deterministic cosmos/starlight glint positions inside the 50x47 portrait foil backdrop
_HOLO_GLINTS: tuple[tuple[int, int, float, bool], ...] = (
    (16, 23, 0.15, True),
    (54, 24, 0.72, True),
    (22, 56, 0.42, True),
    (52, 55, 0.88, True),
    (35, 21, 0.52, False),
    (18, 40, 0.28, False),
    (55, 39, 0.64, False),
    (42, 60, 0.36, False),
    (27, 30, 0.80, False),
    (46, 32, 0.20, False),
)

_OWNER_COLORS: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    # owner -> (wood_dark, wood_mid, wood_light, wax_seal)
    "player":   ((21, 34, 56),  (40, 74, 126),  (77, 121, 184), (29, 78, 216)),
    "blue":     ((21, 34, 56),  (40, 74, 126),  (77, 121, 184), (29, 78, 216)),
    "opponent": ((51, 18, 20),  (122, 34, 36),  (181, 67, 67),  (185, 28, 28)),
    "red":      ((51, 18, 20),  (122, 34, 36),  (181, 67, 67),  (185, 28, 28)),
    "neutral":  ((43, 28, 18),  (92, 60, 36),   (128, 87, 54),  (124, 45, 18)),
}

_FOIL_BACKDROP_CACHE: dict[int, np.ndarray] = {}
_TEX_CACHE: dict[tuple[Any, ...], object] = {}


def _fill_rect(arr: np.ndarray, x: int, y: int, w: int, h: int, rgba: tuple[int, int, int, int]) -> None:
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(arr.shape[1], x + w), min(arr.shape[0], y + h)
    if x1 > x0 and y1 > y0:
        arr[y0:y1, x0:x1] = rgba


def _blend_rect(arr: np.ndarray, x: int, y: int, w: int, h: int, rgb: tuple[int, int, int], alpha: float) -> None:
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(arr.shape[1], x + w), min(arr.shape[0], y + h)
    if x1 <= x0 or y1 <= y0 or alpha <= 0.0:
        return
    dst = arr[y0:y1, x0:x1, :3].astype(np.float32)
    src = np.array(rgb, dtype=np.float32)
    arr[y0:y1, x0:x1, :3] = np.clip(dst * (1.0 - alpha) + src * alpha, 0, 255).astype(np.uint8)


def _foil_backdrop_for_phase(phase: int) -> np.ndarray:
    """Cached 47x50 RGB array for the real-life metallic rainbow diffraction portrait backdrop."""
    p = int(phase) % HOLO_PHASE_COUNT
    cached = _FOIL_BACKDROP_CACHE.get(p)
    if cached is not None:
        return cached

    # Map phase 0..7 smoothly across tilt range [-0.85, +0.85]
    angle = (p / HOLO_PHASE_COUNT) * 2.0 * math.pi
    tilt_x = math.sin(angle) * 0.85
    tilt_y = math.cos(angle) * 0.45
    angle_shift = tilt_x * 1.15 + tilt_y * 0.65

    h, w = 47, 50
    bg = np.zeros((h, w, 3), dtype=np.uint8)
    for dy in range(h):
        v = dy / float(h)
        for dx in range(w):
            u = dx / float(w)
            diag = u * 0.85 + v * 0.55
            hue = ((diag * 260.0 + angle_shift * 210.0 + 40.0) % 360.0) / 360.0
            spec_pos = 0.70 + angle_shift * 0.45
            spec = max(0.0, 1.0 - abs(diag - spec_pos) * 3.8)
            light = min(0.96, 0.76 + spec * 0.19 - (0.025 if (dx + dy) % 2 == 0 else 0.0))
            sat = 0.48 + spec * 0.38
            r, g, b = colorsys.hls_to_rgb(hue, light, sat)
            bg[dy, dx] = (int(r * 255), int(g * 255), int(b * 255))

    # Angle-gated cosmos/starlight glints
    t_norm = ((tilt_x * 0.5 + tilt_y * 0.35 + 1.5) % 1.0 + 1.0) % 1.0
    for gx, gy, g_phase, is_big in _HOLO_GLINTS:
        d = abs(t_norm - g_phase)
        d = min(d, 1.0 - d)
        if d < 0.16:
            inten = 1.0 - d / 0.16
            lx, ly = gx - 11, gy - 18
            if 0 <= lx < w and 0 <= ly < h:
                _blend_rect(bg, lx, ly, 1, 1, (255, 255, 248), 0.45 + inten * 0.55)
                if inten > 0.35:
                    for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        if 0 <= lx + ox < w and 0 <= ly + oy < h:
                            _blend_rect(bg, lx + ox, ly + oy, 1, 1, (255, 255, 248), 0.40 + inten * 0.50)
                if is_big and inten > 0.60:
                    for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                        if 0 <= lx + ox < w and 0 <= ly + oy < h:
                            _blend_rect(bg, lx + ox, ly + oy, 1, 1, (255, 248, 200), inten * 0.75)

    _FOIL_BACKDROP_CACHE[p] = bg
    return bg


def render_card_rgba(
    species_id: str,
    *,
    owner: str = "neutral",
    holo: bool = False,
    holo_phase: int = 0,
    discovered: bool = True,
) -> np.ndarray:
    """Render a Style C2 Tavern Woodblock card to a `(96, 72, 4)` uint8 top-row-first RGBA array."""
    arr = np.zeros((CARD_H, CARD_W, 4), dtype=np.uint8)
    wood_dark, wood_mid, wood_light, seal_rgb = _OWNER_COLORS.get(owner, _OWNER_COLORS["neutral"])
    bevel_hi = (232, 200, 116) if holo else wood_light

    # Stained wood tile bevel
    _fill_rect(arr, 1, 0, CARD_W - 2, CARD_H, (*wood_dark, 255))
    _fill_rect(arr, 0, 1, CARD_W, CARD_H - 2, (*wood_dark, 255))
    _fill_rect(arr, 2, 2, CARD_W - 4, CARD_H - 4, (*wood_mid, 255))
    _fill_rect(arr, 2, 2, CARD_W - 4, 2, (*bevel_hi, 255))
    _fill_rect(arr, 2, 2, 2, CARD_H - 4, (*bevel_hi, 255))

    # Clean warm parchment face
    _fill_rect(arr, 5, 5, CARD_W - 10, CARD_H - 10, (240, 227, 198, 255))
    _fill_rect(arr, 5, CARD_H - 8, CARD_W - 10, 3, (224, 204, 163, 255))
    _fill_rect(arr, CARD_W - 7, 5, 2, CARD_H - 10, (224, 204, 163, 255))

    # Hairline inner border (gilded gold on Holo, warm sepia on Standard)
    hair = (201, 163, 78, 255) if holo else (168, 144, 106, 255)
    _fill_rect(arr, 7, 7, CARD_W - 14, 1, hair)
    _fill_rect(arr, 7, CARD_H - 8, CARD_W - 14, 1, hair)
    _fill_rect(arr, 7, 7, 1, CARD_H - 14, hair)
    _fill_rect(arr, CARD_W - 8, 7, 1, CARD_H - 14, hair)

    # Woodblock portrait frame
    _fill_rect(arr, 10, 17, 52, 49, (58, 42, 32, 255))
    if holo and discovered:
        foil = _foil_backdrop_for_phase(holo_phase)
        arr[18:65, 11:61, :3] = foil
        arr[18:65, 11:61, 3] = 255
    else:
        _fill_rect(arr, 11, 18, 50, 47, (246, 236, 212, 255))

    # Signature cross-stitch margin dots
    stitch = (255, 245, 207, 255) if (holo and discovered) else (196, 174, 130, 255)
    for sy in range(21, 62, 4):
        arr[sy, 13] = stitch
        arr[sy, 58] = stitch

    # Opaque 20x20 woodblock monster ink printed OVER the foil (2x = 40x40 centered)
    grid = get_card_sprite(species_id)
    for gy, row in enumerate(grid):
        for gx, ch in enumerate(row):
            if ch == ".":
                continue
            rgb = PALETTE.get(ch)
            if rgb is None:
                continue
            if not discovered:
                rgb = (128, 114, 96)
            _fill_rect(arr, 16 + gx * 2, 22 + gy * 2, 2, 2, (*rgb, 255))

    spec = CARD_CATALOG.get(species_id)
    if spec is not None and discovered:
        # Power wax seal (top-left, 15x15 with crisp sepia edge)
        _fill_rect(arr, 7, 9, 15, 15, (58, 42, 32, 255))
        _fill_rect(arr, 8, 10, 13, 13, (*seal_rgb, 255))
        _blend_rect(arr, 9, 11, 4, 2, (255, 255, 255), 0.24)
        digit = _DIGITS.get(spec.power, _DIGITS[1])
        for r_i, drow in enumerate(digit):
            for c_i, bit in enumerate(drow):
                if bit == "1":
                    arr[14 + r_i, 12 + c_i] = (253, 246, 227, 255)

        # Borderless Element enamel stamp (top-right, 13x13 — NO dark outline!)
        el_rgb = ELEMENT_BADGE_RGB.get(spec.element, (133, 77, 14))
        _fill_rect(arr, CARD_W - 21, 10, 13, 13, (*el_rgb, 255))
        _blend_rect(arr, CARD_W - 20, 11, 4, 2, (255, 255, 255), 0.24)
        glyph = _ELEMENT_GLYPHS.get(spec.element, _ELEMENT_GLYPHS[Element.EARTH])
        for r_i, grow in enumerate(glyph):
            for c_i, bit in enumerate(grow):
                if bit == "1":
                    arr[14 + r_i, CARD_W - 17 + c_i] = (255, 248, 235, 255)

    # Fine sepia divider above title area
    _fill_rect(arr, 12, 70, CARD_W - 24, 1, (110, 84, 64, 255))
    return arr


def _array_to_texture(key: tuple[Any, ...], arr: np.ndarray):
    """Upload a top-row-first `(H, W, 4)` uint8 array into a nearest-filtered Ursina `Texture`."""
    tex = _TEX_CACHE.get(key)
    if tex is None:
        from panda3d.core import Texture as PandaTexture
        from ursina import Texture

        h, w, _ = arr.shape
        flipped = np.ascontiguousarray(arr[::-1])
        ptex = PandaTexture(f"bestiary_card_{'_'.join(map(str, key))}")
        ptex.setup2dTexture(w, h, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
        ptex.setRamImageAs(flipped.tobytes(), "RGBA")
        ptex.setWrapU(PandaTexture.WM_clamp)
        ptex.setWrapV(PandaTexture.WM_clamp)
        ptex.setMagfilter(PandaTexture.FT_nearest)
        ptex.setMinfilter(PandaTexture.FT_nearest)
        tex = _TEX_CACHE[key] = Texture(ptex)
    return tex


def card_texture(
    species_id: str,
    *,
    owner: str = "neutral",
    holo: bool = False,
    holo_phase: int = 0,
    discovered: bool = True,
):
    """Cached nearest-filtered Ursina `Texture` for a Style C2 Bestiary Card."""
    phase = int(holo_phase) % HOLO_PHASE_COUNT if (holo and discovered) else 0
    key = (species_id, owner, bool(holo), phase, bool(discovered))
    tex = _TEX_CACHE.get(key)
    if tex is not None:
        return tex
    arr = render_card_rgba(species_id, owner=owner, holo=holo, holo_phase=phase, discovered=discovered)
    return _array_to_texture(key, arr)


def card_icon_texture(species_id: str, *, holo: bool = False):
    """Cached Ursina `Texture` for a Bestiary Card inside Inventory / Trade / Auction grids."""
    return card_texture(species_id, owner="neutral", holo=holo, holo_phase=2 if holo else 0, discovered=True)
