"""Season recolouring of the baked overworld (vertex colours only: no extra draw calls, disk cache untouched).

Foliage is recognised by the exact vertex colours the tree builders use; grassy ground by how green it is.
Spring is close to the look as built, plus blossom. No weather particles or puddles belong here.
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
    winter_wood: tuple[Rgb, ...]   # limbs and cactus snow, only shown in winter
    tender: tuple[Rgb, ...]        # flower boxes: thinned in autumn, gone in winter
    dry_grass: tuple[Rgb, ...] = ()  # straw wisps, hidden in spring
    woodland: tuple[Rgb, ...] = ()   # evergreen entries that turn russet in autumn (Dark Forest)
    village: tuple[Rgb, ...] = ()    # evergreen entries that turn gold in autumn (Crownwatch, the Faire)
    marsh: tuple[Rgb, ...] = ()      # fen canopy, moss and lily pads: olive in autumn and winter, never snowy
    reeds: tuple[Rgb, ...] = ()      # fen reeds: straw in autumn and winter

RECOLOURED: tuple[str, ...] = ("summer", "autumn", "winter")
_BOX_VERTS: int = 36  # vertices of one baked cube
_WINTER_ABSENT: tuple[str, ...] = ("butterfly",)

_AUTUMN_LEAVES: tuple[Rgb, ...] = ((214, 132, 40), (190, 76, 46), (232, 172, 56), (168, 92, 48))
# Broadleaf crowns, in `Foliage.deciduous` order: (main, highlight, shade) for each of the five palettes
_SPRING_LEAVES: tuple[Rgb, ...] = (
    (240, 170, 192), (252, 206, 218), (218, 142, 168),  # pink blossom
    (236, 226, 224), (252, 246, 242), (212, 200, 202),  # white blossom
    (82, 166, 74), (118, 198, 92), (58, 144, 56),
    (136, 168, 72), (176, 202, 96), (112, 146, 54),
    (106, 172, 78), (146, 200, 98), (82, 148, 60),
)
_SUMMER_LEAVES: tuple[Rgb, ...] = (
    (92, 148, 58), (126, 174, 74), (70, 124, 44),
    (62, 128, 58), (90, 154, 72), (46, 106, 44),
    (58, 136, 60), (88, 162, 74), (42, 114, 46),
    (114, 146, 60), (146, 172, 78), (92, 124, 46),
    (78, 134, 62), (108, 160, 76), (58, 112, 48),
)
_WOODLAND_AUTUMN: tuple[Rgb, ...] = ((122, 58, 30), (158, 82, 36), (188, 112, 46))
_VILLAGE_AUTUMN: tuple[Rgb, ...] = ((186, 116, 34), (214, 148, 44), (236, 182, 66))
_MARSH_DULL = np.array([0.39, 0.36, 0.21], dtype=np.float32)
_REED_STRAW = np.array([0.68, 0.57, 0.34], dtype=np.float32)
SNOW_CATCH_ALPHA: int = 252  # vertex alpha (of 255) that tags roofs and boulders whose tops hold winter snow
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


def _repaint(out: np.ndarray, codes: np.ndarray, colours: tuple[Rgb, ...], palette: tuple[Rgb, ...]) -> None:
    """Swap each of `colours` for the entry at the same position in `palette` (wrapping), in place."""
    for i, code in enumerate(_codes(colours)):
        out[codes == code, 6:9] = np.array(palette[i % len(palette)], dtype=np.float32) / 255.0


def _wilted(buf: np.ndarray, tender: np.ndarray) -> np.ndarray:
    """Mask of the flower boxes gone by autumn (about two in three); a flower's stem and head share a centre."""
    gone = np.zeros(len(buf), dtype=bool)
    rows = np.flatnonzero(tender)
    if len(rows) % _BOX_VERTS:
        return gone
    centre = buf[rows][:, (0, 2)].reshape(-1, _BOX_VERTS, 2).mean(axis=1)
    keep = np.sin(centre[:, 0] * 2.3 + 0.7) * np.cos(centre[:, 1] * 2.9 - 0.4) > 0.22
    gone[rows] = np.repeat(~keep, _BOX_VERTS)
    return gone


def _settle_snow(out: np.ndarray) -> None:
    """Drift snow over the upward faces tagged `SNOW_CATCH_ALPHA`, uneven enough for tiles to show through."""
    rows = np.flatnonzero((np.abs(out[:, 9] - SNOW_CATCH_ALPHA / 255.0) < 0.002) & (out[:, 4] > 0.55))
    x, y, z = out[rows, 0], out[rows, 1], out[rows, 2]
    n = 0.5 + 0.30 * np.sin(x * 1.13 + y * 0.9) * np.cos(z * 1.27 - y * 0.6) + 0.20 * np.sin(x * 2.1 - z * 1.7 + 0.9)
    t = np.clip((n - 0.22) / 0.40, 0.0, 1.0)
    w = (0.92 * t * t * (3.0 - 2.0 * t))[:, None]
    out[rows, 6:9] = out[rows, 6:9] * (1.0 - w) + _BOUGH_SNOW * w


def recolour_props(buf: np.ndarray, season: str, foliage: Foliage) -> np.ndarray:
    """Recoloured copy of a packed `(N, 10)` lit prop buffer (`N` divisible by 3).

    Spring puts blossom on some broadleaves, summer greens them all and autumn turns them gold and russet, along
    with the big woodland trees. Winter drops crowns and wildflowers, shows the bare limbs and lays snow on
    evergreen boughs, roofs and boulders. The fen only dulls.
    """
    look = look_of(season)
    if not len(buf):
        return buf
    codes = _code(np.rint(buf[:, 6:9] * 255.0).astype(np.int64))
    leaves = np.isin(codes, _codes(foliage.deciduous))
    green = np.isin(codes, _codes(foliage.evergreen))
    hidden = np.isin(codes, _codes(foliage.winter_wood)) & (look != "winter")
    out = buf.copy()
    if look == "spring":
        _repaint(out, codes, foliage.deciduous, _SPRING_LEAVES)
        hidden |= np.isin(codes, _codes(foliage.dry_grass))
    elif look == "summer":
        _repaint(out, codes, foliage.deciduous, _SUMMER_LEAVES)
        out[green, 6:9] *= np.array([0.86, 0.95, 0.84], dtype=np.float32)
    else:
        dull = 0.45 if look == "autumn" else 0.75
        for colours, target in ((foliage.marsh, _MARSH_DULL), (foliage.reeds, _REED_STRAW)):
            rows = np.isin(codes, _codes(colours))
            out[rows, 6:9] = out[rows, 6:9] * (1.0 - dull) + target * dull
        tender = np.isin(codes, _codes(foliage.tender))
        if look == "autumn":
            _repaint(out, codes, foliage.deciduous, _AUTUMN_LEAVES)
            _repaint(out, codes, foliage.woodland, _WOODLAND_AUTUMN)
            _repaint(out, codes, foliage.village, _VILLAGE_AUTUMN)
            hidden |= _wilted(buf, tender)
        else:
            top = np.isin(codes, _codes(foliage.evergreen_top))
            out[green, 6:9] = out[green, 6:9] * 0.66 + np.array([0.08, 0.11, 0.14], dtype=np.float32)
            # Snow rests on flat tops (boxed canopies) and caps the upper pine tiers
            out[top | (green & (buf[:, 4] > 0.9)), 6:9] = _BOUGH_SNOW
            _settle_snow(out)
            hidden |= leaves | tender
    if not hidden.any():
        return out
    return out[np.repeat(~hidden[::3], 3)]


def recolour_ground(rgb: np.ndarray, season: str, hold: np.ndarray | float = 0.0) -> np.ndarray:
    """Ground colours `(..., 3)` in 0..1: autumn dries the grass, winter lays snow on it.

    The effect fades in with greenness, so grass fringes blend into sand and rock instead of stepping.
    `hold` (0..1, per vertex) keeps it off ground that is green or gold but should not turn (`seasonless_weight`).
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
    w = (grass * amount * (1.0 - hold))[..., None]
    return (rgb * (1.0 - w) + np.clip(target * shade, 0.0, 1.0) * w).astype(rgb.dtype)


def seasonless_weight(*weights: np.ndarray) -> np.ndarray:
    """`hold` for `recolour_ground` from the biome weights that colour their own seasons (fen, coast, Cinderstead)."""
    return np.clip((sum(weights) - 0.08) / 0.42, 0.0, 1.0)


def tint_ground(base: np.ndarray, season: str, tints: dict[str, tuple[tuple[float, float, float], float]]) -> np.ndarray:
    """Pull one biome's ground colours (0..255) toward its `{season: (rgb, amount)}` entry, if it has one."""
    rgb, amount = tints.get(look_of(season), ((0.0, 0.0, 0.0), 0.0))
    return base * (1.0 - amount) + np.array(rgb) * amount


def ground_snow(season: str, mesa: np.ndarray, dwarven: np.ndarray) -> np.ndarray:
    """Winter drift strength per terrain vertex: light on mesa sand (up to 0.8), heavier in the mountains (1.4).

    It travels as vertex alpha above 1 and `terrain_detail_shader` draws the drifts from it per pixel, because
    terrain vertices are too far apart for soft-edged patches.
    """
    if look_of(season) != "winter":
        return np.zeros_like(mesa)
    return 0.8 * np.clip((mesa - 0.30) / 0.40, 0.0, 1.0) + 1.4 * np.clip((dwarven - 0.25) / 0.40, 0.0, 1.0)
