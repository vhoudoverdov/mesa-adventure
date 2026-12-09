"""Procedural country-themed Cross-Stitch / Needlepoint Sampler textures & Z-fighting-free frames.

Renders authentic woven Aida linen fabric with distinct raised `X`-shaped cross-stitch
embroidery threads onto a single cached Panda3D `Texture` per subject, mounted cleanly
inside a 4-rail carved oak frame (zero overlapping layers = zero Z-fighting).
"""
from __future__ import annotations

import math

import numpy as np
from panda3d.core import Texture as PandaTexture
from ursina import Entity, Texture, color
from ursina.shaders import lit_with_shadows_shader

CROSS_STITCH_THEMES: tuple[str, ...] = (
    "fruit_bowl",       # Delft-blue bowl overflowing with apples, pears, grapes & leaves
    "country_cottage",  # Thatched-roof stone cottage, curling smoke, picket fence & garden
    "woodland_birds",   # Pair of red-breasted robins perched on a blossoming berry branch
    "meadow_pasture",   # Rolling green pastures, grazing white sheep, red barn & split-rail fence
    "orchard_harvest",  # Lush fruiting apple & pear tree with wicker harvest basket below
    "songbird_wreath",  # Folk-art berry & daisy wreath framing a perched golden songbird
)

_SAMPLER_CACHE: dict[str, Texture] = {}

# Grid dimensions (42 wide x 28 tall stitches; 7x7 px per stitch -> 294x196 crisp texture)
_GRID_W: int = 42
_GRID_H: int = 28
_CELL_PX: int = 7

# Classic embroidery floss color palette
_PAL: dict[str, tuple[int, int, int]] = {
    "R": (192, 40, 44),     # crimson apple / barn / robin breast
    "r": (142, 26, 32),     # dark cherry / shadow red
    "P": (236, 146, 164),   # apple blossom pink
    "O": (224, 118, 38),    # harvest orange / terracotta
    "Y": (238, 194, 54),    # warm golden sun / pear / wheat
    "y": (196, 148, 42),    # ochre thatch / basket
    "G": (56, 126, 58),     # meadow / foliage green
    "g": (36, 86, 44),      # deep woodland pine green
    "L": (118, 168, 74),    # sunlit pasture light green
    "B": (62, 118, 186),    # Delft pottery / bluebird blue
    "b": (38, 72, 132),     # deep navy sampler thread
    "S": (146, 194, 228),   # soft country sky blue
    "V": (122, 54, 144),    # ripe grape violet
    "v": (86, 34, 108),     # shadow plum
    "W": (248, 244, 232),   # crisp white sheep / cloud / highlight
    "C": (222, 206, 174),   # warm cream stone / fence
    "T": (132, 86, 48),     # warm oak wood / branch / bark
    "t": (88, 54, 30),      # dark bark / table shadow
    "K": (42, 36, 34),      # charcoal outline / bird eye / hoof
    "H": (166, 162, 156),   # cottage stone / smoke gray
}


def _make_grid() -> list[list[str]]:
    return [["." for _ in range(_GRID_W)] for _ in range(_GRID_H)]


def _put(grid: list[list[str]], x: int, y: int, ch: str) -> None:
    if 0 <= x < _GRID_W and 0 <= y < _GRID_H:
        grid[y][x] = ch


def _rect(grid: list[list[str]], x0: int, y0: int, x1: int, y1: int, ch: str) -> None:
    for yy in range(max(0, y0), min(_GRID_H, y1 + 1)):
        for xx in range(max(0, x0), min(_GRID_W, x1 + 1)):
            grid[yy][xx] = ch


def _ellipse(grid: list[list[str]], cx: float, cy: float, rx: float, ry: float, ch: str) -> None:
    for yy in range(max(0, int(cy - ry - 1)), min(_GRID_H, int(cy + ry + 2))):
        for xx in range(max(0, int(cx - rx - 1)), min(_GRID_W, int(cx + rx + 2))):
            dx = (xx - cx) / max(0.5, rx)
            dy = (yy - cy) / max(0.5, ry)
            if dx * dx + dy * dy <= 1.0:
                grid[yy][xx] = ch


def _line(grid: list[list[str]], x0: int, y0: int, x1: int, y1: int, ch: str) -> None:
    steps = max(1, abs(x1 - x0), abs(y1 - y0))
    for i in range(steps + 1):
        t = i / steps
        _put(grid, int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t)), ch)


def _add_folk_border(grid: list[list[str]], primary: str = "b", accent: str = "R", leaf: str = "G") -> None:
    """Stitch a classic alternating folk-sampler vine/diamond border around the outer 2 rows/cols."""
    for x in range(1, _GRID_W - 1):
        ch = primary if x % 2 == 0 else accent
        _put(grid, x, 1, ch)
        _put(grid, x, _GRID_H - 2, ch)
        if x % 4 == 2 and 3 <= x <= _GRID_W - 4:
            _put(grid, x, 2, leaf)
            _put(grid, x, _GRID_H - 3, leaf)
    for y in range(1, _GRID_H - 1):
        ch = primary if y % 2 == 0 else accent
        _put(grid, 1, y, ch)
        _put(grid, _GRID_W - 2, y, ch)
        if y % 4 == 2 and 3 <= y <= _GRID_H - 4:
            _put(grid, 2, y, leaf)
            _put(grid, _GRID_W - 3, y, leaf)
    # Corner rosettes
    for cx, cy in ((2, 2), (_GRID_W - 3, 2), (2, _GRID_H - 3), (_GRID_W - 3, _GRID_H - 3)):
        _put(grid, cx, cy, accent)


def _build_pattern_grid(theme: str) -> list[list[str]]:
    g = _make_grid()

    if theme == "fruit_bowl":
        _add_folk_border(g, primary="b", accent="R", leaf="G")
        # Rustic oak tabletop
        _rect(g, 3, 21, 38, 24, "T")
        _rect(g, 3, 21, 38, 21, "t")
        # Glazed Delft-blue ceramic fruit bowl with cream rim & decorative band
        _ellipse(g, 21.0, 17.5, 10.5, 5.2, "B")
        _rect(g, 10, 11, 32, 16, ".")  # clear upper half to form open bowl
        _rect(g, 11, 16, 31, 16, "W")  # cream glaze rim
        _rect(g, 13, 18, 29, 18, "b")  # navy decorative stripe
        _rect(g, 16, 22, 26, 22, "b")  # bowl foot
        for dx in range(14, 29, 3):
            _put(g, dx, 18, "W")
        # Red apple (left) + white sheen + stem & leaf
        _ellipse(g, 15.0, 13.5, 3.3, 3.0, "R")
        _put(g, 14, 12, "W")
        _put(g, 15, 10, "t")
        _put(g, 16, 10, "G")
        _put(g, 17, 10, "L")
        # Golden pear (center-right) + ochre shadow & leaf
        _ellipse(g, 22.5, 13.2, 2.8, 2.9, "Y")
        _ellipse(g, 22.5, 10.2, 1.8, 2.1, "Y")
        _put(g, 24, 13, "y")
        _put(g, 21, 12, "W")
        _put(g, 22, 7, "t")
        _put(g, 23, 8, "G")
        # Bright orange (center-front)
        _ellipse(g, 19.0, 14.5, 2.5, 2.2, "O")
        _put(g, 18, 13, "Y")
        # Plump purple grape cluster spilling over right rim of bowl
        for gx, gy in ((27, 12), (29, 12), (26, 14), (28, 14), (30, 14), (27, 16), (29, 16), (31, 16), (28, 18), (30, 18)):
            _put(g, gx, gy, "V")
            _put(g, gx + 1, gy, "v")
        # Lush green foliage tucking behind the fruit
        for lx, ly in ((11, 14), (12, 13), (18, 10), (19, 9), (26, 10), (27, 11), (31, 13)):
            _put(g, lx, ly, "G")
            _put(g, lx, ly - 1, "L")

    elif theme == "country_cottage":
        _add_folk_border(g, primary="G", accent="Y", leaf="R")
        # Soft sky & rolling green meadow hills
        _rect(g, 3, 3, 38, 15, "S")
        _ellipse(g, 11.0, 22.0, 16.0, 7.5, "L")
        _ellipse(g, 31.0, 23.0, 14.0, 7.0, "G")
        _rect(g, 3, 20, 38, 24, "G")
        # Golden sun & puffy white clouds
        _ellipse(g, 33.0, 6.5, 2.2, 2.0, "Y")
        _ellipse(g, 10.0, 6.5, 3.2, 1.4, "W")
        _ellipse(g, 13.0, 6.0, 2.2, 1.3, "W")
        # Stone cottage walls
        _rect(g, 14, 13, 27, 20, "C")
        _rect(g, 14, 20, 27, 20, "H")
        # Warm golden thatched pitched roof + chimney + curling smoke
        for row in range(6):
            _rect(g, 12 + row, 13 - row, 29 - row, 13 - row, "y" if row % 2 == 0 else "Y")
        _rect(g, 24, 7, 26, 10, "r")  # brick chimney
        for sx, sy in ((25, 6), (26, 5), (27, 4), (29, 4)):
            _put(g, sx, sy, "W")
        # Red timber door, sunlit yellow windows & garden path
        _rect(g, 19, 16, 21, 20, "R")
        _put(g, 20, 18, "Y")
        _rect(g, 16, 15, 17, 17, "Y")
        _rect(g, 23, 15, 24, 17, "Y")
        _rect(g, 19, 21, 21, 24, "y")
        # White picket fence & blooming cottage garden flowers
        for fx in range(4, 38, 2):
            if 18 <= fx <= 22:
                continue
            _put(g, fx, 21, "W")
            _put(g, fx, 22, "W")
        for fx, fc in ((6, "R"), (9, "Y"), (12, "P"), (29, "R"), (32, "Y"), (35, "P")):
            _put(g, fx, 23, fc)
            _put(g, fx, 24, "g")
        # Flanking woodland oak tree on left
        _rect(g, 6, 16, 7, 20, "T")
        _ellipse(g, 6.5, 13.5, 3.2, 3.0, "g")
        _ellipse(g, 7.5, 12.5, 2.0, 1.8, "G")

    elif theme == "woodland_birds":
        _add_folk_border(g, primary="g", accent="R", leaf="Y")
        # Diagonal gnarled apple-blossom branch sweeping across the linen
        _line(g, 4, 21, 36, 11, "T")
        _line(g, 4, 22, 36, 12, "t")
        _line(g, 14, 18, 20, 23, "T")
        _line(g, 24, 15, 30, 8, "T")
        # Woodland leaves & pink apple blossoms + red berries along the branch
        for lx, ly in ((7, 19), (10, 21), (15, 16), (21, 21), (26, 16), (31, 10), (34, 13), (28, 7)):
            _ellipse(g, lx, ly, 1.6, 1.1, "G")
            _put(g, lx, ly, "L")
        for bx, by in ((8, 17), (19, 22), (29, 7), (35, 11)):
            _put(g, bx, by, "Y")
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                _put(g, bx + dx, by + dy, "P")
        for rx, ry in ((12, 20), (13, 21), (25, 17), (32, 13)):
            _put(g, rx, ry, "R")
        # Left Robin (facing right): brown-gray back, bright crimson breast, dark eye, yellow beak
        _ellipse(g, 13.5, 13.5, 3.4, 2.6, "T")
        _ellipse(g, 14.8, 14.3, 2.2, 2.0, "R")
        _ellipse(g, 16.2, 10.6, 1.9, 1.8, "T")
        _put(g, 16, 10, "K")
        _put(g, 18, 11, "Y")
        _put(g, 19, 11, "Y")
        _line(g, 10, 14, 7, 16, "t")  # tail
        _put(g, 13, 17, "K")
        _put(g, 15, 17, "K")
        # Right Bluebird (facing left): sapphire-blue back/head, warm orange breast
        _ellipse(g, 27.5, 11.5, 3.3, 2.5, "B")
        _ellipse(g, 26.2, 12.2, 2.1, 1.9, "O")
        _ellipse(g, 24.8, 8.8, 1.9, 1.7, "B")
        _put(g, 25, 8, "K")
        _put(g, 22, 9, "Y")
        _put(g, 23, 9, "Y")
        _line(g, 31, 12, 34, 14, "b")  # tail
        _put(g, 26, 14, "K")
        _put(g, 28, 14, "K")

    elif theme == "meadow_pasture":
        _add_folk_border(g, primary="G", accent="O", leaf="Y")
        # Sky, golden sun & layered green rolling hills
        _rect(g, 3, 3, 38, 13, "S")
        _ellipse(g, 8.0, 6.5, 2.2, 2.0, "Y")
        _ellipse(g, 26.0, 6.0, 3.0, 1.2, "W")
        _ellipse(g, 12.0, 18.0, 15.0, 6.5, "L")
        _ellipse(g, 30.0, 19.0, 15.0, 6.8, "G")
        _rect(g, 3, 17, 38, 24, "L")
        _rect(g, 3, 21, 38, 24, "G")
        # Classic red wooden country barn on the right hill
        _rect(g, 27, 11, 35, 17, "R")
        for row in range(4):
            _rect(g, 26 + row, 11 - row, 36 - row, 11 - row, "r")
        _rect(g, 30, 14, 32, 17, "t")
        _line(g, 30, 14, 32, 17, "W")
        _line(g, 32, 14, 30, 17, "W")
        # Split-rail wooden pasture fence
        _rect(g, 4, 17, 25, 17, "T")
        _rect(g, 4, 19, 25, 19, "T")
        for px in (5, 11, 17, 23):
            _rect(g, px, 16, px, 20, "t")
        # 3 fluffy white sheep grazing in the foreground pasture
        for sx, sy in ((9, 21), (19, 22), (31, 21)):
            _ellipse(g, sx, sy, 2.3, 1.5, "W")
            _put(g, sx - 2, sy, "K")
            _put(g, sx - 3, sy + 1, "K")
            _put(g, sx - 1, sy + 2, "K")
            _put(g, sx + 1, sy + 2, "K")
        # Distant pine trees on left ridge
        for tx in (6, 12):
            _rect(g, tx, 13, tx, 15, "t")
            _ellipse(g, tx, 11.5, 1.8, 2.2, "g")

    elif theme == "orchard_harvest":
        _add_folk_border(g, primary="r", accent="Y", leaf="G")
        # Warm cream linen sky + sunlit meadow grass at bottom
        _rect(g, 3, 21, 38, 24, "L")
        _rect(g, 3, 23, 38, 24, "G")
        # Sturdy orchard tree trunk & spreading boughs
        _rect(g, 19, 13, 22, 22, "T")
        _rect(g, 21, 14, 22, 22, "t")
        _line(g, 20, 15, 13, 11, "T")
        _line(g, 21, 15, 29, 11, "T")
        # Lush multi-layered orchard canopy
        _ellipse(g, 21.0, 10.0, 11.5, 5.8, "g")
        _ellipse(g, 15.0, 10.5, 6.2, 4.4, "G")
        _ellipse(g, 27.0, 10.5, 6.2, 4.4, "G")
        _ellipse(g, 21.0, 8.2, 7.2, 3.8, "L")
        # Ripe crimson apples & golden pears hanging throughout the boughs
        for ax, ay in ((13, 9), (17, 7), (22, 10), (26, 8), (29, 11), (15, 12), (24, 12)):
            _put(g, ax, ay, "R")
            _put(g, ax + 1, ay, "r")
        for px, py in ((19, 9), (25, 10), (12, 11), (28, 9)):
            _put(g, px, py, "Y")
            _put(g, px, py + 1, "y")
        # Woven wicker harvest basket overflowing with apples & pears at tree base
        _rect(g, 25, 19, 33, 22, "y")
        for bx in range(25, 34, 2):
            _put(g, bx, 20, "T")
            _put(g, bx, 22, "t")
        for fx, fy, fc in ((26, 18, "R"), (28, 18, "Y"), (30, 18, "R"), (32, 18, "O"), (29, 17, "R")):
            _put(g, fx, fy, fc)
        # Wildflowers in the meadow
        for wx, wc in ((7, "Y"), (10, "R"), (14, "W"), (35, "Y")):
            _put(g, wx, 22, wc)

    else:  # "songbird_wreath"
        _add_folk_border(g, primary="b", accent="Y", leaf="G")
        # Circular folk-art leafy vine wreath with cherries, strawberries & daisies
        cx, cy = 20.5, 13.5
        for deg in range(0, 360, 10):
            rad = math.radians(deg)
            wx = int(round(cx + math.cos(rad) * 11.5))
            wy = int(round(cy + math.sin(rad) * 8.2))
            _put(g, wx, wy, "g" if deg % 20 == 0 else "G")
            lx = int(round(cx + math.cos(rad) * 12.6))
            ly = int(round(cy + math.sin(rad) * 9.1))
            if deg % 30 == 0:
                _put(g, lx, ly, "L")
        # Cherries, strawberries & daisies spaced around the wreath
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            fx = int(round(cx + math.cos(rad) * 11.5))
            fy = int(round(cy + math.sin(rad) * 8.2))
            if deg % 90 == 0:
                # White-and-gold daisy
                _put(g, fx, fy, "Y")
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    _put(g, fx + dx, fy + dy, "W")
            else:
                # Plump crimson berry pair
                _put(g, fx, fy, "R")
                _put(g, fx + 1, fy, "r")
        # Little twig & golden-breasted songbird perched in center of wreath
        _line(g, 14, 17, 27, 16, "T")
        _ellipse(g, 20.5, 13.8, 3.6, 2.5, "B")
        _ellipse(g, 21.5, 14.5, 2.4, 1.9, "Y")
        _ellipse(g, 23.2, 10.8, 1.9, 1.8, "B")
        _put(g, 23, 10, "K")
        _put(g, 25, 11, "O")
        _put(g, 26, 11, "O")
        _line(g, 17, 14, 14, 15, "b")
        _put(g, 20, 16, "K")
        _put(g, 22, 16, "K")

    return g


def get_cross_stitch_texture(theme: str) -> Texture:
    """Generate and cache a crisp woven-linen + raised `X`-stitch Panda3D Texture for `theme`."""
    key = theme if theme in CROSS_STITCH_THEMES else "fruit_bowl"
    cached = _SAMPLER_CACHE.get(key)
    if cached is not None:
        return cached

    grid = _build_pattern_grid(key)
    img_w = _GRID_W * _CELL_PX
    img_h = _GRID_H * _CELL_PX
    rgba = np.empty((img_h, img_w, 4), dtype=np.uint8)
    rgba[..., 3] = 255

    # 1. Woven unbleached Aida linen fabric base (subtle warp/weft threads + corner needle holes)
    linen_base = np.array([232, 221, 194], dtype=np.int16)
    rgba[..., :3] = linen_base
    # Subtle horizontal & vertical woven threads every 2px
    rgba[0::2, :, :3] = np.clip(rgba[0::2, :, :3].astype(np.int16) - 6, 0, 255).astype(np.uint8)
    rgba[:, 0::2, :3] = np.clip(rgba[:, 0::2, :3].astype(np.int16) - 5, 0, 255).astype(np.uint8)
    # Recessed Aida fabric grid holes at each stitch cell corner
    rgba[0::_CELL_PX, 0::_CELL_PX, :3] = np.array([186, 172, 146], dtype=np.uint8)
    rgba[_CELL_PX - 1::_CELL_PX, _CELL_PX - 1::_CELL_PX, :3] = np.array([196, 182, 156], dtype=np.uint8)

    # 2. Render each stitched cell with distinct raised `\` (under) and `/` (over) cross-stitch floss!
    # Note: Panda3D `setRamImageAs` row 0 is the BOTTOM of the image, so flip vertical row index!
    for gy in range(_GRID_H):
        py0 = (_GRID_H - 1 - gy) * _CELL_PX
        row = grid[gy]
        for gx in range(_GRID_W):
            ch = row[gx]
            if ch == ".":
                continue
            rgb = _PAL.get(ch)
            if rgb is None:
                continue
            px0 = gx * _CELL_PX
            under_c = np.array([max(8, int(c * 0.80)) for c in rgb], dtype=np.uint8)
            over_c = np.array([min(255, int(c * 1.04)) for c in rgb], dtype=np.uint8)
            hi_c = np.array([min(255, int(c * 1.16 + 10)) for c in rgb], dtype=np.uint8)
            edge_c = np.array([max(6, int(c * 0.66)) for c in rgb], dtype=np.uint8)

            # Under-diagonal (`\`) across the 7x7 cell (1..5)
            for k in range(1, 6):
                rgba[py0 + k, px0 + k, :3] = under_c
                if k < 5:
                    rgba[py0 + k, px0 + k + 1, :3] = edge_c
                    rgba[py0 + k + 1, px0 + k, :3] = edge_c
            # Over-diagonal (`/`) laid cleanly atop the under-stroke
            for k in range(1, 6):
                oy = 6 - k
                rgba[py0 + oy, px0 + k, :3] = hi_c if k == 3 else over_c
                if k < 5:
                    rgba[py0 + oy, px0 + k + 1, :3] = over_c
                if k > 1:
                    rgba[py0 + oy, px0 + k - 1, :3] = under_c

    ptex = PandaTexture(f"cross_stitch_{key}")
    ptex.setup2dTexture(img_w, img_h, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(rgba.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_clamp)
    ptex.setWrapV(PandaTexture.WM_clamp)
    ptex.setMagfilter(PandaTexture.FT_linear)
    ptex.setMinfilter(PandaTexture.FT_linear)
    tex = Texture(ptex)
    _SAMPLER_CACHE[key] = tex
    return tex


def mount_cross_stitch_frame(
    frame_lit_parent: Entity,
    canvas_parent: Entity,
    pos: tuple[float, float, float],
    facing: str,
    theme: str,
    *,
    width: float = 1.66,
    height: float = 1.12,
) -> Entity:
    """Mount a Z-fighting-free carved oak frame (batched into `frame_lit_parent`) holding a
    single textured cross-stitch sampler quad (parented to `canvas_parent`)."""
    cx, cy, cz = pos
    # Outward normal & Euler yaw so `quad` local +Z/-Z faces cleanly into the room
    basis = {
        "S": ((0.0, -1.0), 0.0),    # Mounted on North wall, facing South (-Z)
        "N": ((0.0, 1.0), 180.0),   # Mounted on South wall, facing North (+Z)
        "E": ((1.0, 0.0), -90.0),   # Mounted on West wall, facing East (+X)
        "W": ((-1.0, 0.0), 90.0),   # Mounted on East wall, facing West (-X)
    }
    (nx, nz), yaw_deg = basis[facing]
    ux, uz = (1.0, 0.0) if facing in ("N", "S") else (0.0, 1.0)

    oak_outer = (76, 46, 26)
    oak_inner = (118, 78, 42)
    gold_fillet = (196, 158, 66)

    def _fbox(u: float, v: float, n_off: float, su: float, sv: float, sn: float, rgb: tuple[int, int, int]) -> None:
        wx = cx + u * ux + n_off * nx
        wy = cy + v
        wz = cz + u * uz + n_off * nz
        sx, sz = (su, sn) if facing in ("N", "S") else (sn, su)
        Entity(
            parent=frame_lit_parent,
            model="cube",
            position=(wx, wy, wz),
            scale=(sx, sv, sz),
            color=color.rgb32(*rgb),
            shader=lit_with_shadows_shader,
        )

    # 1. Solid dark backing recessed behind the linen (never coplanar with the front quad!)
    _fbox(0.0, 0.0, 0.015, width - 0.06, height - 0.06, 0.025, oak_outer)

    # 2. Four butt-jointed outer oak frame rails (zero corner Z-fighting!)
    rail = 0.095
    inner_w = width - 2.0 * rail
    inner_h = height - 2.0 * rail
    _fbox(0.0, (height - rail) * 0.5, 0.050, width, rail, 0.075, oak_outer)
    _fbox(0.0, -(height - rail) * 0.5, 0.050, width, rail, 0.075, oak_outer)
    _fbox(-(width - rail) * 0.5, 0.0, 0.050, rail, inner_h, 0.075, oak_inner)
    _fbox((width - rail) * 0.5, 0.0, 0.050, rail, inner_h, 0.075, oak_inner)

    # 3. Thin gilded inner mat fillet sitting proudly around the linen edges
    mat_t = 0.028
    _fbox(0.0, (inner_h - mat_t) * 0.5, 0.058, inner_w, mat_t, 0.022, gold_fillet)
    _fbox(0.0, -(inner_h - mat_t) * 0.5, 0.058, inner_w, mat_t, 0.022, gold_fillet)
    _fbox(-(inner_w - mat_t) * 0.5, 0.0, 0.058, mat_t, inner_h - 2.0 * mat_t, 0.022, gold_fillet)
    _fbox((inner_w - mat_t) * 0.5, 0.0, 0.058, mat_t, inner_h - 2.0 * mat_t, 0.022, gold_fillet)

    # 4. Single crisp textured cross-stitch quad cleanly proud of the backing (zero Z-fighting!)
    tex = get_cross_stitch_texture(theme)
    art_w = inner_w - 2.0 * mat_t + 0.008
    art_h = inner_h - 2.0 * mat_t + 0.008
    canvas = Entity(
        parent=canvas_parent,
        model="quad",
        position=(cx + 0.048 * nx, cy, cz + 0.048 * nz),
        scale=(art_w, art_h),
        rotation=(0.0, yaw_deg, 0.0),
        texture=tex,
        color=color.white,
        shader=lit_with_shadows_shader,
    )
    return canvas
