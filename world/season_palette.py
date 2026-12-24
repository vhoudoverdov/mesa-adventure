"""Season recolouring of the baked overworld (vertex colours only: no extra draw calls, disk cache untouched).

Foliage is recognised by the exact vertex colours the tree builders use; grassy ground by how green it is.
Spring is the look as built. No weather particles or puddles belong here.
New foliage colours must be added to the `Foliage` tuples in `overworld_scene.py` to change with the season.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np

Rgb = tuple[int, int, int]


class Foliage(NamedTuple):
    """Exact vertex colours of the overworld's seasonal scenery."""

    deciduous: tuple[Rgb, ...]
    evergreen: tuple[Rgb, ...]
    evergreen_top: tuple[Rgb, ...]
    winter_wood: tuple[Rgb, ...]   # limbs and dry grass, only shown in winter
    tender: tuple[Rgb, ...]        # gone in winter

RECOLOURED: tuple[str, ...] = ("summer", "autumn", "winter")
_WINTER_ABSENT: tuple[str, ...] = ("butterfly",)

_AUTUMN_LEAVES: tuple[Rgb, ...] = ((214, 132, 40), (190, 76, 46), (232, 172, 56), (168, 92, 48))
_DRY_GRASS = np.array([0.66, 0.50, 0.22], dtype=np.float32)
_SNOW = np.array([0.77, 0.81, 0.90], dtype=np.float32)
_BOUGH_SNOW = np.array([0.92, 0.95, 0.99], dtype=np.float32)


def look_of(season: str) -> str:
    return season if season in RECOLOURED else "spring"


def _code(rgb: np.ndarray) -> np.ndarray:
    return (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]


def _codes(colours) -> np.ndarray:
    return _code(np.array(list(dict.fromkeys(colours)), dtype=np.int64).reshape(-1, 3))


def shelter_for_season(roster: list, sheltered: list, season: str) -> None:
    """Move summer-only creatures out of `roster` for the winter, and back again afterwards (both in place)."""
    if look_of(season) == "winter":
        sheltered.extend(m for m in roster if m.species_id in _WINTER_ABSENT)
        roster[:] = [m for m in roster if m.species_id not in _WINTER_ABSENT]
    elif sheltered:
        roster.extend(sheltered)
        sheltered.clear()


def recolour_props(buf: np.ndarray, season: str, foliage: Foliage) -> np.ndarray:
    """Recoloured copy of a packed `(N, 10)` lit prop buffer (`N` divisible by 3).

    Summer deepens leaves and autumn turns broadleaves gold and russet. Winter drops crowns and wildflowers,
    shows the bare limbs and puts snow on the upper boughs of evergreens.
    """
    look = look_of(season)
    if not len(buf):
        return buf
    codes = _code(np.rint(buf[:, 6:9] * 255.0).astype(np.int64))
    leaves = np.isin(codes, _codes(foliage.deciduous))
    green = np.isin(codes, _codes(foliage.evergreen))
    hidden = np.zeros(len(buf), dtype=bool) if look == "winter" else np.isin(codes, _codes(foliage.winter_wood))
    out = buf
    if look == "summer":
        out = buf.copy()
        out[leaves | green, 6:9] *= np.array([0.86, 0.95, 0.84], dtype=np.float32)
    elif look == "autumn":
        out = buf.copy()
        for i, code in enumerate(_codes(foliage.deciduous)):
            out[codes == code, 6:9] = np.array(_AUTUMN_LEAVES[i % len(_AUTUMN_LEAVES)], dtype=np.float32) / 255.0
    elif look == "winter":
        out = buf.copy()
        top = np.isin(codes, _codes(foliage.evergreen_top))
        out[green, 6:9] = out[green, 6:9] * 0.66 + np.array([0.08, 0.11, 0.14], dtype=np.float32)
        # Snow rests on flat tops (boxed canopies) and caps the upper pine tiers
        out[top | (green & (buf[:, 4] > 0.9)), 6:9] = _BOUGH_SNOW
        hidden = leaves | np.isin(codes, _codes(foliage.tender))
    if not hidden.any():
        return out
    return out[np.repeat(~hidden[::3], 3)]


def recolour_ground(rgb: np.ndarray, season: str) -> np.ndarray:
    """Ground colours `(..., 3)` in 0..1: autumn dries the grass, winter lays snow on it.

    The effect fades in with greenness, so grass fringes blend into sand and rock instead of stepping.
    """
    look = look_of(season)
    if look not in ("autumn", "winter"):
        return rgb
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    safe = np.maximum(g, 1e-4)
    # Green and wheat-gold ground qualify; orange rock (red well above green) and grey stone (blue near green) do not
    grass = np.clip((1.24 - r / safe) / 0.16, 0.0, 1.0) * np.clip((0.90 - b / safe) / 0.20, 0.0, 1.0)
    target, amount = (_DRY_GRASS, 0.45) if look == "autumn" else (_SNOW, 0.93)
    # Keep a little of the ground's own light and shade so snow does not read as flat paint
    shade = 1.0 + (g - 0.60)[..., None] * (0.45 if look == "winter" else 0.0)
    if look == "winter":
        amount = amount - 0.34 * np.clip((r / safe - 0.92) / 0.14, 0.0, 1.0)
    w = (grass * amount)[..., None]
    return (rgb * (1.0 - w) + np.clip(target * shade, 0.0, 1.0) * w).astype(rgb.dtype)
