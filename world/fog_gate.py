"""Shared procedural swirling fog-gate texture & UV animation utilities.

Used by both the sealed gray Tomb doorway fog gates (`world/tomb_scene.py`) and
the purple-and-yellow Astral Realm phantom fog gate (`world/overworld_scene.py`).
"""
from __future__ import annotations

import math

import numpy as np
from panda3d.core import Texture as PandaTexture
from ursina import Texture


_FOG_TEXTURE_CACHE: dict[str, Texture] = {}


def get_swirling_fog_texture(
    cache_key: str,
    *,
    trough_rgb: tuple[float, float, float],
    body_rgb: tuple[float, float, float],
    crest_rgb: tuple[float, float, float],
    alpha_min: float = 188.0,
    alpha_span: float = 64.0,
    size: int = 64,
) -> Texture:
    """Build and cache a seamless tileable domain-warped swirling fog texture."""
    cached = _FOG_TEXTURE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    u = np.linspace(0.0, 2.0 * math.pi, size, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 2.0 * math.pi, size, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    # Exaggerated multi-octave domain-warped swirling mist waves (100% seamless under WM_repeat!)
    swirl_u = uu + 0.95 * np.sin(vv + 0.6 * np.cos(uu))
    swirl_v = vv + 0.95 * np.cos(uu - 0.6 * np.sin(vv))
    n1 = 0.5 + 0.5 * np.sin(swirl_u) * np.cos(swirl_v)
    n2 = 0.5 + 0.5 * np.sin(2.0 * swirl_u - swirl_v + 1.2) * np.cos(swirl_u + 2.0 * swirl_v + 0.4)
    n3 = 0.5 + 0.5 * np.sin(3.0 * uu + 2.0 * vv) * np.sin(2.0 * uu - 3.0 * vv + 1.8)
    cloud = np.clip(0.46 * n1 + 0.34 * n2 + 0.20 * n3, 0.0, 1.0)
    crest_mix = np.clip((cloud - 0.48) * 2.2, 0.0, 1.0)

    rgba = np.empty((size, size, 4), dtype=np.uint8)
    for ch in range(3):
        base_v = trough_rgb[ch] + (body_rgb[ch] - trough_rgb[ch]) * cloud
        final_v = base_v + (crest_rgb[ch] - base_v) * crest_mix
        rgba[..., ch] = np.clip(final_v, 0.0, 255.0).astype(np.uint8)
    rgba[..., 3] = np.clip(alpha_min + alpha_span * cloud, 0.0, 255.0).astype(np.uint8)

    ptex = PandaTexture(f"fog_gate_{cache_key}")
    ptex.setup2dTexture(size, size, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(rgba.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_repeat)
    ptex.setWrapV(PandaTexture.WM_repeat)
    ptex.setMagfilter(PandaTexture.FT_linear)
    ptex.setMinfilter(PandaTexture.FT_linear)
    tex = Texture(ptex)
    _FOG_TEXTURE_CACHE[cache_key] = tex
    return tex


def swirling_fog_uv_offset(
    time_s: float,
    *,
    speed_u: float,
    speed_v: float,
    wave_u: float,
    wave_v: float,
    freq_u: float,
    freq_v: float,
    use_cos_u: bool = False,
    extra_v: float = 0.0,
) -> tuple[float, float]:
    """Compute exaggerated counter-shifting & swirling UV scroll offsets for a fog veil layer."""
    osc_u = math.cos(time_s * freq_u) if use_cos_u else math.sin(time_s * freq_u)
    osc_v = math.sin(time_s * freq_v) if use_cos_u else math.cos(time_s * freq_v)
    return (
        (time_s * speed_u + wave_u * osc_u) % 1.0,
        (time_s * speed_v + wave_v * osc_v + extra_v) % 1.0,
    )


_MONOLITH_GLYPH_TEX: Texture | None = None


def get_monolith_glyph_texture() -> Texture:
    """Build and cache a dark-obsidian stone texture etched with thin white ancient hieroglyphic glyphs.

    Shared by both the floating Mushroom Hollow monoliths and the standing architectural
    columns inside the Astral Realm tomb (`WM_repeat` on V so tall columns tile cleanly).
    """
    global _MONOLITH_GLYPH_TEX
    if _MONOLITH_GLYPH_TEX is not None:
        return _MONOLITH_GLYPH_TEX

    w, h = 64, 128
    rgba = np.empty((h, w, 4), dtype=np.uint8)
    # Deep black-obsidian stone base with subtle horizontal strata variation
    rgba[..., 0] = 24
    rgba[..., 1] = 20
    rgba[..., 2] = 36
    rgba[..., 3] = 255
    for y in range(h):
        d = int(4 * math.sin(y * (2.0 * math.pi / 32.0)))
        rgba[y, :, 0] = np.clip(24 + d, 14, 48)
        rgba[y, :, 1] = np.clip(20 + d, 12, 42)
        rgba[y, :, 2] = np.clip(36 + d, 22, 62)

    def _hline(y0: int, x0: int, x1: int, col=(244, 246, 255)) -> None:
        if 0 <= y0 < h:
            rgba[y0, max(0, x0):min(w, x1 + 1), :3] = col

    def _vline(x0: int, y0: int, y1: int, col=(244, 246, 255)) -> None:
        if 0 <= x0 < w:
            rgba[max(0, y0):min(h, y1 + 1), x0, :3] = col

    def _dot(x0: int, y0: int, col=(244, 246, 255)) -> None:
        if 0 <= x0 < w and 0 <= y0 < h:
            rgba[y0, x0, :3] = col

    def _draw_glyph(gx: int, gy: int, kind: int) -> None:
        """Draw a crisp 1px-thin white ancient hieroglyphic symbol inside a 10x12 cell."""
        if kind == 0:  # Ankh / staff-and-diamond glyph
            _vline(gx + 5, gy + 1, gy + 10)
            _hline(gy + 5, gx + 2, gx + 8)
            _hline(gy + 1, gx + 3, gx + 7)
            _vline(gx + 3, gy + 1, gy + 4)
            _vline(gx + 7, gy + 1, gy + 4)
        elif kind == 1:  # Celestial eye / bracketed dot glyph
            _hline(gy + 2, gx + 2, gx + 8)
            _hline(gy + 8, gx + 2, gx + 8)
            _vline(gx + 1, gy + 3, gy + 7)
            _vline(gx + 9, gy + 3, gy + 7)
            _dot(gx + 5, gy + 5)
            _dot(gx + 4, gy + 5)
            _dot(gx + 6, gy + 5)
        elif kind == 2:  # Stepped spiral / meander rune
            _hline(gy + 1, gx + 1, gx + 9)
            _vline(gx + 9, gy + 1, gy + 9)
            _hline(gy + 9, gx + 3, gx + 9)
            _vline(gx + 3, gy + 4, gy + 9)
            _hline(gy + 4, gx + 3, gx + 6)
            _dot(gx + 6, gy + 6)
        elif kind == 3:  # Trident / three-prong astral fork
            _vline(gx + 5, gy + 1, gy + 10)
            _vline(gx + 2, gy + 1, gy + 6)
            _vline(gx + 8, gy + 1, gy + 6)
            _hline(gy + 6, gx + 2, gx + 8)
            _hline(gy + 10, gx + 3, gx + 7)
        elif kind == 4:  # Twin parallel bars + central stem + dots
            _hline(gy + 2, gx + 1, gx + 9)
            _hline(gy + 6, gx + 2, gx + 8)
            _hline(gy + 10, gx + 1, gx + 9)
            _vline(gx + 5, gy + 2, gy + 10)
            _dot(gx + 2, gy + 4)
            _dot(gx + 8, gy + 8)
        else:  # Hourglass / twin-chevron sigil
            _hline(gy + 1, gx + 2, gx + 8)
            _hline(gy + 10, gx + 2, gx + 8)
            for s in range(5):
                _dot(gx + 2 + s, gy + 2 + s)
                _dot(gx + 8 - s, gy + 2 + s)
                _dot(gx + 2 + s, gy + 9 - s)
                _dot(gx + 8 - s, gy + 9 - s)

    # Subtle thin white vertical framing borders & horizontal cartouche dividers
    _vline(5, 0, h - 1, (190, 196, 220))
    _vline(w - 6, 0, h - 1, (190, 196, 220))
    # 6 rows x 3 columns of thin white hieroglyphs (tiles seamlessly vertically)
    for row in range(6):
        ry = 6 + row * 21
        _hline(ry - 3, 9, w - 10, (124, 130, 162))
        for col_i in range(3):
            rx = 11 + col_i * 16
            _draw_glyph(rx, ry, (row * 3 + col_i + (row % 2)) % 6)

    ptex = PandaTexture("astral_monolith_glyphs_tex")
    ptex.setup2dTexture(w, h, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(rgba.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_repeat)
    ptex.setWrapV(PandaTexture.WM_repeat)
    ptex.setMagfilter(PandaTexture.FT_nearest)
    ptex.setMinfilter(PandaTexture.FT_linear)
    _MONOLITH_GLYPH_TEX = Texture(ptex)
    return _MONOLITH_GLYPH_TEX
