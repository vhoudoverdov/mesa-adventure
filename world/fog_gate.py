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
