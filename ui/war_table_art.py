"""Pixel art for the War Table (`ui/war_table_ui.py`): regiment tokens, class badges and the battle board.

Pure numpy (headless-testable); textures are created lazily and cached. Raiders reuse the 20x20 Bestiary Card
sprites; garrison troops have their own 20x20 busts here in the same woodblock palette, all in fort blue.
A token shows, at a glance: who (figures, fewer as strength drops), what (class badge), state (strength pips,
white flag = shaken, shield = braced, greyed = has acted) and facing (gold chevron on the rim).
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Any

import numpy as np

from core.card_sprites import PALETTE, get_card_sprite
from core.war_table import COLS, GARRISON, GATE_ROWS, KEEP_CELLS, ROWS, WALL_COL, WALL_HP, Regiment, WarTableBattle

RGB = tuple[int, int, int]
TOKEN: int = 52                 # token texture size (px)
TILE: int = 32                  # board texture size per square (px)
_TOKEN_CACHE_MAX: int = 400

# --- Garrison busts -------------------------------------------------------------------------------------------
# Left halves (10 columns), mirrored; then `_OVERLAYS` paints weapons as (ink, x, y, w, h) rectangles.
_HALVES: dict[str, tuple[str, ...]] = {
    "militia": (
        "..........", ".......UUU", ".....UUsSS", "....UsSSWW", "..UUUUUUUU", "..UssSSSSS", "...UUUUUUU",
        "....UppUpp", "....UppUpp", "....UppppT", ".....UpTTT", "....UUUUUU", "..UUAAccAA", ".UAAAccAAA",
        ".UAAAccAAA", "..UUUUUUUU"),
    "crossbowman": (
        "..........", ".......UUU", ".....UUAAA", "....UAAccA", "...UAAcAAA", "...UAAUUUU", "...UAUUppp",
        "...UAUpUpp", "...UAUpUpp", "...UAAUppT", "....UAAUUU", "....UUAAAA", "..UUttAAAA", ".UttTttAAg",
        ".UttTttAAA", "..UUUUUUUU"),
    "outrider": (
        "..........", "......UUUU", ".....UtTTT", "....UtTTTT", "...UUtttgg", "..UtttUUUU", "...UUUpppp",
        "....UppUpp", "....UppUpp", "....UppppT", ".....URRRR", "....URRrRR", "..UUAArrRR", ".UAAcAAAgg",
        ".UAAcAAAAA", "..UUUUUUUU"),
    "medic": (
        "..........", ".......UUU", ".....UUWWW", "....UWWIII", "...UWWIIRR", "...UWIUUUU", "...UWUpppp",
        "...UWUpUpp", "...UWUpUpp", "...UWWUppT", "....UWWUUU", "....UUWWWW", "..UUIIWWRR", ".UIIWWWRRR",
        ".UIIWWWWRR", "..UUUUUUUU"),
    "shieldwall": (
        "..........", ".......UUU", ".....UUSSW", "....USSSSW", "....USsSSW", "....UUUUUU", "....UsKKKs",
        "....UsKCKs", "....USsssS", "....USSsKK", "....UUSSSS", "..UUssUUUU", ".USSssAAAA", ".USSSsAAgg",
        ".USSsAAAgg", "..UUUUUUUU"),
    "sapper": (
        "..........", ".......UUU", ".....UUaaa", "....UaaaYY", "....Uggggg", "...UUUUUUU", "....UppUpp",
        "....UppUpp", "....UpppTT", "....UNNNNN", ".....UNNNN", "....UUUNNN", "..UUttAAAA", ".UtTttAAAA",
        ".UtTtgAAAA", "..UUUUUUUU"),
    "captain": (
        ".......UAA", "......UAcc", ".....UUUcc", "....UggYYg", "...UgYYYYW", "...UgggggY", "...UUUUUUU",
        "...USKKKKS", "...USKYKKS", "...USSsssS", "....USSSSS", "..UUUUggYY", ".UggSSAAAA", ".UgYSAAAgY",
        ".UggSAAAAg", "..UUUUUUUU"),
    "hero": (
        "..........", "......UUUU", "....UUaaaa", "...UaaaaYY", "...UaaaaaY", "...UaaUppp", "...UaUpppp",
        "...UaUpUpp", "....UppUpp", "....UppppT", ".....UpTTT", "....UUUUUU", "..UUeettgg", ".UeeettttT",
        ".UeeettttT", "..UUUUUUUU"),
}
_OVERLAYS: dict[str, tuple[tuple[str, int, int, int, int], ...]] = {
    "militia": (("U", 16, 0, 3, 16), ("t", 17, 5, 1, 11), ("S", 17, 1, 1, 4), ("U", 17, 0, 1, 1)),
    "crossbowman": (("U", 10, 11, 9, 3), ("t", 11, 12, 7, 1), ("U", 15, 8, 3, 9), ("g", 16, 9, 1, 7), ("S", 18, 12, 1, 1)),
    "outrider": (("W", 13, 0, 1, 4), ("X", 14, 1, 1, 2), ("U", 16, 3, 3, 12), ("W", 17, 4, 1, 8), ("g", 16, 12, 3, 1)),
    "medic": (("U", 15, 9, 4, 6), ("t", 16, 10, 2, 4), ("W", 16, 11, 2, 1)),
    "shieldwall": (("U", 11, 8, 8, 9), ("A", 12, 9, 6, 7), ("Y", 14, 9, 2, 7), ("Y", 12, 11, 6, 2)),
    "sapper": (("U", 13, 1, 6, 3), ("s", 14, 2, 4, 1), ("U", 15, 3, 3, 12), ("t", 16, 4, 1, 11)),
    "captain": (("U", 16, 2, 3, 14), ("W", 17, 3, 1, 9), ("Y", 15, 11, 5, 1), ("t", 17, 12, 1, 3)),
    "hero": (("U", 16, 3, 3, 13), ("C", 17, 4, 1, 8), ("g", 15, 11, 5, 1), ("t", 17, 12, 1, 3)),
}
# The ballista is an engine, not a bust: a full 20-wide drawing.
_BALLISTA: tuple[str, ...] = (
    "....................", ".........UU.........", ".UUU.....US.....UUU.", "UttUUU..UWSU..UUUttU", "UtTttUUUUtTUUUUttTtU",
    ".UUtTttttgTgttttTtUU", "..pUUUttgYYgttUUUp..", "..p...UUgTtgUU...p..", "...p....UTtU....p...", "....ppppUTtUpppp....",
    "........UTtU........", "..UUUUUUUTtUUUUUUU..", ".UttTTttttttttTTttU.", ".UUUUUUtUTtUtUUUUUU.", ".UNNU.UtUTtUtU.UNNU.",
    "UNggNUUUUTtUUUUNggNU", "UNggNU..UUUU..UNggNU", ".UNNU..........UNNU.", "..UU............UU..", "....................",
)


def _build_bust(unit_id: str) -> tuple[str, ...]:
    grid = [list(h + h[::-1]) for h in _HALVES[unit_id]]
    grid += [["."] * 20 for _ in range(20 - len(grid))]
    for ink, x, y, w, h in _OVERLAYS.get(unit_id, ()):
        for yy in range(y, y + h):
            for xx in range(x, min(20, x + w)):
                grid[yy][xx] = ink
    return tuple("".join(r) for r in grid)


GARRISON_SPRITES: dict[str, tuple[str, ...]] = {**{u: _build_bust(u) for u in _HALVES}, "ballista": _BALLISTA}

# --- Badges (7x7) ---------------------------------------------------------------------------------------------
_GLYPHS: dict[str, tuple[str, ...]] = {
    "sword":  (".....11", "....111", "1..111.", "11111..", ".111...", "1111...", "11..1.."),
    "bow":    ("1111...", "1..11..", "1...11.", "1111111", "1...11.", "1..11..", "1111..."),
    "horse":  (".11111.", "11...11", "11...11", "11...11", "11...11", "11...11", ".1...1."),
    "cross":  ("..111..", "..111..", "1111111", "1111111", "1111111", "..111..", "..111.."),
    "shield": ("1111111", "1111111", "1111111", "1111111", ".11111.", "..111..", "...1..."),
    "pick":   (".11111.", "11.1.11", "1..1..1", "...1...", "...1...", "...1...", "...1..."),
    "bolt":   ("...1...", "..111..", ".11111.", "...1...", "...1...", "..111..", "..1.1.."),
    "crown":  ("1..1..1", "1..1..1", "11.1.11", "1111111", "1111111", ".......", "1111111"),
    "star":   ("...1...", "...1...", "1111111", ".11111.", "..111..", ".11.11.", ".1...1."),
    "claw":   ("1..1..1", "1..1..1", "11.11.1", ".1..1.1", ".11.11.", "..1..1.", "......."),
    "fist":   (".11111.", "1111111", "1.1.1.1", "1111111", "1111111", ".11111.", "..111.."),
    "hex":    ("...1...", ".11111.", "11...11", "1..1..1", "11...11", ".11111.", "...1..."),
    "flag":   ("11.....", "111111.", "1111111", "111111.", "11.....", "1......", "1......"),
    "bomb":   ("....1.1", "...1.1.", "..111..", ".11111.", ".11111.", ".11111.", "..111.."),
    "skull":  (".11111.", "1111111", "1..1..1", "1111111", ".11111.", ".1.1.1.", "......."),
    "swarm":  ("11...11", "11...11", "...1...", "..111..", "...1...", "11...11", "11...11"),
    "boot":   (".111...", ".111...", ".111...", ".1111..", ".111111", "1111111", "......."),
    "heart":  (".11.11.", "1111111", "1111111", "1111111", ".11111.", "..111..", "...1..."),
}
CLASS_GLYPH: dict[str, str] = {
    "militia": "sword", "crossbowman": "bow", "outrider": "horse", "medic": "cross", "shieldwall": "shield",
    "sapper": "pick", "ballista": "bolt", "captain": "crown", "hero": "star",
    "swarm": "swarm", "warrior": "sword", "brute": "fist", "beast": "claw", "shooter": "bow", "caster": "hex",
    "leader": "flag", "breacher": "bomb", "horror": "skull", "warlord": "crown",
}
_BADGE_RGB: dict[str, RGB] = {
    "sword": (120, 74, 40), "bow": (56, 112, 58), "horse": (112, 70, 150), "cross": (196, 44, 48),
    "shield": (70, 88, 124), "pick": (176, 104, 30), "bolt": (52, 106, 140), "crown": (190, 138, 24),
    "star": (28, 134, 124), "claw": (150, 76, 34), "fist": (124, 40, 40), "hex": (112, 48, 160),
    "flag": (182, 56, 42), "bomb": (60, 54, 62), "skull": (74, 60, 96), "swarm": (92, 122, 44),
}

_BIG_CLASSES = frozenset({"brute", "captain", "hero", "ballista", "leader"})
_SIDE_RGB: dict[bool, dict[str, RGB]] = {
    True: {"dark": (18, 32, 66), "rim": (44, 88, 168), "hi": (116, 164, 230), "field": (198, 216, 236), "low": (170, 192, 220)},
    False: {"dark": (60, 14, 18), "rim": (158, 40, 40), "hi": (226, 104, 88), "field": (238, 208, 188), "low": (220, 180, 158)},
}
_GOLD: RGB = (255, 214, 74)


def _rect(a: np.ndarray, x: int, y: int, w: int, h: int, rgb: RGB) -> None:
    x0, y0, x1, y1 = max(0, x), max(0, y), min(a.shape[1], x + w), min(a.shape[0], y + h)
    if x1 > x0 and y1 > y0:
        a[y0:y1, x0:x1, :3] = rgb
        if a.shape[2] == 4:
            a[y0:y1, x0:x1, 3] = 255


def _sprite(a: np.ndarray, grid: tuple[str, ...], x: int, y: int, k: int = 1) -> None:
    for gy, row in enumerate(grid):
        for gx, ch in enumerate(row):
            rgb = PALETTE.get(ch)
            if rgb is not None:
                _rect(a, x + gx * k, y + gy * k, k, k, rgb)


def _glyph(a: np.ndarray, name: str, x: int, y: int, rgb: RGB, k: int = 1) -> None:
    for gy, row in enumerate(_GLYPHS[name]):
        for gx, bit in enumerate(row):
            if bit == "1":
                _rect(a, x + gx * k, y + gy * k, k, k, rgb)


def sprite_for(kind: str) -> tuple[str, ...]:
    return GARRISON_SPRITES.get(kind) or get_card_sprite(kind)


def _badge(a: np.ndarray, name: str, x: int, y: int) -> None:
    _rect(a, x + 1, y, 9, 11, (30, 22, 20))
    _rect(a, x, y + 1, 11, 9, (30, 22, 20))
    _rect(a, x + 1, y + 1, 9, 9, _BADGE_RGB[name])
    _glyph(a, name, x + 2, y + 2, (255, 248, 230))


def render_token(kind: str, class_id: str, *, garrison: bool, strength: int, facing: int, shaken: bool = False,
                 braced: bool = False, spent: bool = False) -> np.ndarray:
    """A `(TOKEN, TOKEN, 4)` top-row-first RGBA regiment token."""
    a = np.zeros((TOKEN, TOKEN, 4), dtype=np.uint8)
    c = _SIDE_RGB[garrison]
    n = TOKEN
    # Tray: chunky movement base with clipped corners and a lit top-left bevel.
    _rect(a, 2, 0, n - 4, n, c["dark"])
    _rect(a, 0, 2, n, n - 4, c["dark"])
    _rect(a, 2, 2, n - 4, n - 5, c["rim"])
    _rect(a, 2, 2, n - 4, 1, c["hi"])
    _rect(a, 2, 2, 1, n - 5, c["hi"])
    _rect(a, 5, 5, n - 10, n - 11, c["field"])
    _rect(a, 5, 32, n - 10, 7, c["low"])
    grid = sprite_for(kind)
    if class_id in _BIG_CLASSES:
        _sprite(a, grid, 6, 5, 2)
    else:
        figures = max(1, min(5, (strength + 1) // 2))
        spots = {1: ((16, 14),), 2: ((8, 14), (24, 14)), 3: ((16, 6), (8, 17), (24, 17)),
                 4: ((9, 6), (23, 6), (8, 17), (24, 17)), 5: ((4, 6), (16, 5), (28, 6), (9, 18), (23, 18))}[figures]
        for x, y in spots:
            _sprite(a, grid, x, y)
    # Strength pips on a dark strip along the bottom.
    _rect(a, 5, 39, n - 10, 8, c["dark"])
    pip = (104, 214, 92) if strength > 6 else (250, 196, 58) if strength > 3 else (242, 82, 62)
    for i in range(10):
        _rect(a, 6 + i * 4, 41, 3, 4, pip if i < strength else (74, 66, 70))
    _badge(a, CLASS_GLYPH[class_id], 3, 3)
    if shaken:
        _rect(a, n - 14, 3, 11, 11, (30, 22, 20))
        _rect(a, n - 13, 4, 9, 9, (206, 60, 44))
        _glyph(a, "flag", n - 12, 5, (255, 255, 255))
    elif braced:
        _rect(a, n - 14, 3, 11, 11, (30, 22, 20))
        _rect(a, n - 13, 4, 9, 9, (56, 74, 108))
        _glyph(a, "shield", n - 12, 5, (224, 232, 244))
    if spent:
        rgb = a[..., :3].astype(np.float32)
        grey = rgb.mean(axis=2, keepdims=True)
        a[..., :3] = np.clip((rgb * 0.35 + grey * 0.65) * 0.72, 0, 255).astype(np.uint8)
    # Facing chevron, drawn last so it stays bright: a gold wedge pointing out of the facing edge.
    chev = np.zeros((n, n), dtype=bool)
    for i in range(6):
        chev[n // 2 - 7 + i:n // 2 + 7 - i, n - 7 + i] = True
    turned = np.rot90(chev, k=-(int(facing) % 4))
    halo = turned.copy()
    for ax, sh in ((0, 1), (0, -1), (1, 1), (1, -1)):
        halo |= np.roll(turned, sh, axis=ax)
    a[halo] = (52, 34, 16, 255)
    a[turned] = (*_GOLD, 255)
    return a


# --- Board ----------------------------------------------------------------------------------------------------
_GROUND: dict[str, tuple[RGB, RGB]] = {
    "badlands": ((206, 142, 92), (196, 130, 80)), "dark_forest": ((98, 128, 74), (88, 118, 66)),
    "taiga": ((212, 224, 232), (198, 212, 224)), "dwarven": ((136, 124, 118), (124, 112, 108)),
    "coast": ((226, 208, 156), (216, 196, 142)), "hollow": ((110, 104, 138), (100, 94, 128)),
}
_CANOPY: dict[str, tuple[RGB, RGB, RGB]] = {      # dark, mid, light
    "badlands": ((70, 104, 56), (104, 146, 74), (150, 186, 100)), "taiga": ((34, 74, 66), (56, 108, 92), (226, 238, 244)),
    "dwarven": ((70, 60, 62), (104, 92, 92), (238, 120, 48)), "coast": ((44, 104, 62), (76, 148, 82), (142, 200, 104)),
    "hollow": ((92, 44, 112), (150, 76, 168), (222, 160, 226)),
}
_DEFAULT_CANOPY = ((28, 62, 36), (50, 98, 52), (98, 150, 78))


def _tree(a: np.ndarray, x: int, y: int, inks: tuple[RGB, RGB, RGB]) -> None:
    dark, mid, light = inks
    _rect(a, x + 5, y + 13, 3, 4, (84, 56, 36))
    for i, (w, yy) in enumerate(((3, 0), (5, 2), (7, 4), (9, 7), (13, 10))):
        _rect(a, x + 6 - w // 2, y + yy, w, 3 if i < 4 else 4, dark)
        _rect(a, x + 7 - w // 2, y + yy, max(1, w - 3), 2, mid)
        _rect(a, x + 7 - w // 2, y + yy, max(1, w // 3), 1, light)


def render_board(b: WarTableBattle) -> np.ndarray:
    """The whole battlefield: ground, road, woods, walls, towers, keep and traps, `(ROWS*TILE, COLS*TILE, 4)`."""
    h, w = ROWS * TILE, COLS * TILE
    a = np.zeros((h, w, 4), dtype=np.uint8)
    a[..., 3] = 255
    g0, g1 = _GROUND.get(b.biome, ((140, 172, 92), (130, 162, 84)))
    rng = np.random.default_rng(b.seed & 0xFFFF)
    wc = b.wall_col
    for r in range(ROWS):
        for c in range(COLS):
            x, y = c * TILE, r * TILE
            inside = (c > wc) if b.is_assault else (c < wc)
            base = ((176, 160, 134), (168, 152, 126))[(r + c) % 2] if inside else (g0, g1)[(r + c) % 2]
            _rect(a, x, y, TILE, TILE, base)
            if r in GATE_ROWS and not inside:           # trodden road to the gate
                _rect(a, x, y + (6 if r == GATE_ROWS[0] else 0), TILE, TILE - 6,
                      tuple(int(v * 0.6 + e * 0.4) for v, e in zip(base, (150, 112, 74))))  # type: ignore[arg-type]
            for _ in range(5):
                sx, sy = (int(v) for v in rng.integers(2, TILE - 4, 2))
                shade = 0.88 if rng.random() < 0.6 else 1.08
                _rect(a, x + sx, y + sy, 2, 1, tuple(min(255, int(v * shade)) for v in a[y + sy, x + sx, :3]))  # type: ignore[arg-type]
            if inside:                                  # flagstone joints
                _rect(a, x, y + TILE // 2, TILE, 1, (150, 134, 110))
                _rect(a, x + (10 if r % 2 else 20), y, 1, TILE // 2, (150, 134, 110))
            _rect(a, x, y, TILE, 1, tuple(int(v * 0.86) for v in base))  # type: ignore[arg-type]
            _rect(a, x, y, 1, TILE, tuple(int(v * 0.86) for v in base))  # type: ignore[arg-type]
    keep_rgb = (142, 40, 38) if b.is_assault else (38, 70, 140)
    for c, r in b.keep_cells:                           # the prize: a blue (or crimson) carpet with a gold star
        x, y = c * TILE, r * TILE
        _rect(a, x + 2, y + 2, TILE - 4, TILE - 4, (196, 152, 48))
        _rect(a, x + 4, y + 4, TILE - 8, TILE - 8, keep_rgb)
        _glyph(a, "star", x + 9, y + 9, _GOLD, 2)
    for r in GATE_ROWS:                                 # gate threshold planks
        x, y = wc * TILE, r * TILE
        for i in range(4):
            _rect(a, x + i * 8, y + 1, 7, TILE - 1, (134, 92, 54))
            _rect(a, x + i * 8, y + 1, 1, TILE - 1, (168, 122, 76))
    inks = _CANOPY.get(b.biome, _DEFAULT_CANOPY)
    for c, r in sorted(b.forest, key=lambda p: (p[1], p[0])):
        x, y = c * TILE, r * TILE
        for dx, dy in ((9, 1), (1, 6), (17, 7), (8, 13)):
            _tree(a, x + dx, y + dy, inks)
    stone = b.tier >= 3
    for (c, r), hp in b.walls.items():
        x, y = c * TILE, r * TILE
        if stone:
            _rect(a, x + 3, y, TILE - 6, TILE, (66, 66, 76))
            for i in range(4):
                off = 0 if i % 2 else 6
                for bx in range(-off, TILE - 8, 13):
                    x0, x1 = max(0, bx), min(TILE - 8, bx + 12)
                    if x1 > x0:
                        _rect(a, x + 4 + x0, y + i * 8, x1 - x0, 7, (146, 148, 158))
                        _rect(a, x + 4 + x0, y + i * 8, x1 - x0, 1, (186, 188, 198))
        else:
            for i in range(4):
                _rect(a, x + 6, y + i * 8, 20, 7, (70, 44, 26))
                _rect(a, x + 7, y + i * 8, 17, 5, (146, 100, 58))
                _rect(a, x + 7, y + i * 8, 17, 1, (186, 138, 86))
                _rect(a, x + 24, y + i * 8 + 1, 4, 4, (206, 164, 108))
        if hp < WALL_HP:                                # battered: a crack that widens
            for i in range(9):
                _rect(a, x + 8 + i + (i % 3) * 2, y + 3 + i * 3, 2 + (WALL_HP - hp), 3, (34, 26, 28))
    for c, r in b.towers:
        x, y = c * TILE, r * TILE
        _rect(a, x, y + 1, TILE, TILE - 2, (40, 34, 38))
        _rect(a, x + 2, y + 3, TILE - 4, TILE - 6, (128, 88, 50) if not stone else (122, 124, 136))
        for i in (0, 2, 4):
            _rect(a, x + 2 + i * 6, y + 1, 5, 5, (206, 164, 108) if not stone else (198, 200, 210))
            _rect(a, x + 2 + i * 6, y + TILE - 7, 5, 5, (170, 128, 80) if not stone else (166, 168, 180))
        _rect(a, x + 8, y + 9, 15, 14, (52, 38, 32))
        _glyph(a, "bow", x + 12, y + 12, _GOLD)
    for c, r in b.traps:
        x, y = c * TILE, r * TILE
        _rect(a, x + 4, y + 5, 24, 22, (72, 50, 36))
        for i in range(3):
            for j in range(3):
                _rect(a, x + 7 + i * 7, y + 11 + j * 6, 4, 2, (120, 126, 138))
                _rect(a, x + 8 + i * 7, y + 7 + j * 6, 2, 4, (226, 232, 240))
    return a


# --- Textures -------------------------------------------------------------------------------------------------
_TOKENS: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
_MISC: dict[tuple[Any, ...], Any] = {}


def to_texture(arr: np.ndarray, name: str = "war_table") -> Any:
    """Nearest-filtered Ursina `Texture` from a top-row-first RGBA array (not cached)."""
    from panda3d.core import Texture as PandaTexture
    from ursina import Texture

    h, w, _ = arr.shape
    tex = PandaTexture(name)
    tex.setup2dTexture(w, h, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    tex.setRamImageAs(np.ascontiguousarray(arr[::-1]).tobytes(), "RGBA")
    tex.setWrapU(PandaTexture.WM_clamp)
    tex.setWrapV(PandaTexture.WM_clamp)
    tex.setMagfilter(PandaTexture.FT_nearest)
    tex.setMinfilter(PandaTexture.FT_linear)
    out = Texture(tex)
    out._cached_image = None    # Ursina's `Texture.__del__` expects it, and board textures are replaced often
    return out


def token_texture(u: Regiment) -> Any:
    """Cached token texture for a regiment's current state."""
    key = (u.kind, u.cls.class_id, u.side == GARRISON, u.strength, u.facing, u.shaken, u.braced, u.acted)
    tex = _TOKENS.get(key)
    if tex is None:
        tex = _TOKENS[key] = to_texture(render_token(
            u.kind, u.cls.class_id, garrison=u.side == GARRISON, strength=u.strength, facing=u.facing,
            shaken=u.shaken, braced=u.braced, spent=u.acted))
        if len(_TOKENS) > _TOKEN_CACHE_MAX:
            _TOKENS.popitem(last=False)
    else:
        _TOKENS.move_to_end(key)
    return tex


def glyph_texture(name: str, rgb: RGB) -> Any:
    """Cached 7x7 stat icon."""
    key = ("glyph", name, rgb)
    if key not in _MISC:
        a = np.zeros((7, 7, 4), dtype=np.uint8)
        _glyph(a, name, 0, 0, rgb)
        _MISC[key] = to_texture(a)
    return _MISC[key]
