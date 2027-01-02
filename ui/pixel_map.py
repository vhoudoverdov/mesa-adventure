"""Pixel-art world map painter, shared by the in-game [M] Full Map and the wiki World Atlas.

Everything here is numpy + Pillow (no Ursina), so `tools/render_world_map.py` and headless tests can use it. A map is
painted on an `ART_W` x `ART_H` grid straight from the world's own terrain functions, then enlarged `SCALE` times so
names can be lettered on top. Forts are separate sprites (`fort_sprite`) because their owner and tier change in play.

Invariants:
- Everything that marks a place goes through `MapFrame.to_art`, so pins, roads and terrain always agree.
- Every overworld landmark is either in `LANDMARK_ICONS` or `HIDDEN_LANDMARKS` (`tests/test_pixel_map.py`).
- Props stay sparse: a few clusters per biome, set in `PROP_GROUPS`, clear of roads, names, landmarks and forts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ART_W, ART_H = 282, 199
SCALE = 6                              # output pixels per art pixel
OUT_W, OUT_H = ART_W * SCALE, ART_H * SCALE
INSET_X, INSET_Y = 23.0, 11.5          # sea margin around the playable rectangle, in art pixels

RGB = tuple[int, int, int]
INK: RGB = (42, 28, 28)
HELD_RGB: RGB = (70, 140, 240)
HOSTILE_RGB: RGB = (224, 56, 48)
FIGHT_RGB: RGB = (240, 160, 40)
NEUTRAL_RGB: RGB = (176, 124, 62)
TRAVEL_RGB: RGB = (168, 244, 255)


def _hex(text: str) -> RGB:
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


@dataclass(frozen=True)
class MapFrame:
    """The playable world rectangle a map shows."""

    x0: float
    x1: float
    z0: float
    z1: float

    def to_art(self, x: float, z: float) -> tuple[float, float]:
        """World `(x, z)` to art pixels from the top-left corner. Places past the edge are held at it."""
        u = max(0.0, min(1.0, (x - self.x0) / (self.x1 - self.x0)))
        v = max(0.0, min(1.0, (self.z1 - z) / (self.z1 - self.z0)))
        return INSET_X + u * (ART_W - 2 * INSET_X), INSET_Y + v * (ART_H - 2 * INSET_Y)


# Ground colours per region: base, shade, highlight.
GROUND: dict[str, tuple[RGB, RGB, RGB]] = {
    key: (_hex(a), _hex(b), _hex(c))
    for key, (a, b, c) in {
        "mesa": ("d87a4a", "c4643a", "e8955c"),
        "valley": ("74bc4c", "60a640", "8cd05a"),
        "alpine": ("e6eef8", "ccdaec", "ffffff"),
        "taiga": ("b4d0c8", "98bab4", "d6e8e4"),
        "prairie": ("e4c454", "d0ac40", "f4dc78"),
        "dwarven": ("9c958c", "847c76", "b4aca0"),
        "fen": ("5c8450", "4a7046", "749a5c"),
        "badlands": ("dcc08c", "c8a874", "ecd8a8"),
        "coast": ("f0dca0", "e0c888", "fcecc0"),
        "hollow": ("7c66a8", "685494", "9480bc"),
        "caldera": ("50404a", "40323c", "66525a"),
        "dark_forest": ("3c7040", "305e38", "4c8448"),
        "crownwatch": ("a0c060", "8cac50", "b4d474"),
        "cinderstead": ("84906a", "70805a", "98a47c"),
        # The Far Shore
        "farshore": ("f0dca0", "e0c888", "fcecc0"),
        "savannah": ("dcb654", "c8a044", "ecd074"),
        "jungle": ("48944c", "387c42", "60ac5a"),
        "flats": ("a4b0a0", "90a094", "bcc4b0"),
    }.items()
}

# Region names: text and world (x, z) of the middle of the name, placed clear of forts and landmarks.
OVERWORLD_LABELS: dict[str, tuple[str, float, float]] = {
    "mesa": ("Red-Rock Mesa", -28.0, -25.0),
    "valley": ("Emerald Valley", -12.0, 104.0),
    "alpine": ("Alpine Peaks", 176.0, 102.0),
    "taiga": ("Boreal Taiga", 162.0, -36.0),
    "prairie": ("Golden Prairie", 46.0, 52.0),
    "dwarven": ("Dwarven Mountains", -82.0, -41.0),
    "fen": ("Lantern Fen", -122.0, 98.0),
    "badlands": ("Petrified Badlands", -94.0, 13.0),
    "coast": ("Coral Cove", 18.0, -129.0),
    "hollow": ("Mushroom Hollow", 150.0, -86.0),
    "caldera": ("Obsidian Caldera", -158.0, -203.0),
    "dark_forest": ("Dark Forest", -32.0, 166.0),
    "crownwatch": ("Crownwatch", 146.0, 168.0),
    "cinderstead": ("Cinderstead", -193.0, -36.0),
}


@dataclass(frozen=True)
class Icon:
    """How a landmark is drawn. Shifts are in art pixels and keep icons and names beside a fort readable."""

    label: str
    sprite: str
    palette: str = "house"
    variant: float = 0.8
    dx: float = 0.0
    text_dx: float = 0.0
    text_dy: float = 0.0


LANDMARK_ICONS: dict[str, Icon] = {
    "Sunken Sun Tomb": Icon("Sunken Sun Tomb", "tomb", "tomb"),
    "The Pinecrest Inn": Icon("Pinecrest Inn", "house"),
    "Halvar's Ice-Fishing Cabin": Icon("Halvar's Cabin", "house", text_dx=-3.5),
    "The Star Sanctum": Icon("Star Sanctum", "tower"),
    "Valor": Icon("Valor", "tower"),
    "Echoing Caverns": Icon("Echoing Caverns", "cave", text_dx=6.5, text_dy=-1.5),
    "Sunken Bell-Shrine": Icon("Bell-Shrine", "chapel", dx=4.5),
    "Gallowmere Cemetery": Icon("Gallowmere", "grave", dx=5.0, text_dx=5.0),
    "The Ossuary": Icon("The Ossuary", "grave"),
    "Smuggler's Grotto": Icon("Smuggler's Grotto", "cave"),
    "Astral Realm": Icon("Astral Realm", "tower", text_dx=-4.5),
    "Shattered Keep": Icon("Shattered Keep", "castle", variant=0.2),
    "Hollow Tree Fortress": Icon("Hollow Tree", "bigtree"),
    "Forsaken Chapel": Icon("Forsaken Chapel", "chapel", dx=11.0, text_dx=6.5),
    "Crownwatch Castle": Icon("Crownwatch Castle", "castle", variant=0.2),
    "Grand Merchant Faire": Icon("Merchant Faire", "tent"),
    "Cinderstead Crater": Icon("The Crater", "crater", "cinderstead"),
    "Kask Trapper's Lodge": Icon("Trapper's Lodge", "house"),
    "Brokk's Deepforge": Icon("Deepforge", "house", text_dx=14.5, text_dy=-6.0),
    "Hearthwind Camp": Icon("Hearthwind Camp", "tent"),
    "Mist Lagoon": Icon("Mist Lagoon", "lagoon"),
    "The Tidemother's Pit": Icon("Tidemother's Pit", "cave"),
}
# Places left off so their part of the map stays readable: shops inside Crownwatch's walls, and small fen and ash sites.
HIDDEN_LANDMARKS: frozenset[str] = frozenset({
    "Crownwatch Library", "Crownwatch Temple", "Crownwatch Bank", "Odalys' Needle & Thread", "Hobb's Tannery",
    "Lamplighter's Stilt-House", "Bog-Witch's Clearing", "Cinderstead Outskirts",
})

# region -> (sprite, number of clusters, props per cluster)
PROP_GROUPS: dict[str, tuple[str, int, int]] = {
    "dark_forest": ("pine", 2, 3), "taiga": ("snowpine", 2, 3), "hollow": ("shroom", 3, 2), "caldera": ("volcano", 2, 2),
    "alpine": ("peak", 1, 3), "dwarven": ("mount", 1, 2), "valley": ("tree", 1, 2), "mesa": ("butte", 1, 2),
    "badlands": ("pillar", 2, 1), "coast": ("palm", 2, 1), "cinderstead": ("ruin", 1, 2), "fen": ("reed", 2, 1),
    "prairie": ("tuft", 2, 1),
    "farshore": ("palm", 2, 1), "savannah": ("acacia", 3, 2), "jungle": ("tree", 3, 3), "flats": ("reed", 3, 2),
}
_CLUSTER: dict[int, tuple[tuple[int, int], ...]] = {
    1: ((0, 0),), 2: ((-5, -1), (5, 1)), 3: ((0, -4), (-6, 1), (6, 2)),
}
_TOWN_HOUSES = ((-8, -7, 0.2), (-9, 1, 0.2), (9, -4, 0.8), (15, 3, 0.8))  # around Crownwatch Castle

# `.` is transparent; other characters are keys of `_palette`.
SPRITES: dict[str, tuple[str, ...]] = {
    "tree": ("..ooo..", ".oLLgo.", "oLLggGo", "oLgggGo", "oggGGGo", ".oGGGo.", "..oto..", "..oto.."),
    "pine": ("...o...", "..oLo..", "..ogo..", ".oLgGo.", ".ogGGo.", "oLggGGo", "ogGGGGo", ".ootoo.", "...o..."),
    "snowpine": ("...o...", "..oWo..", "..oWo..", ".oWgGo.", ".oggGo.", "oWWgGGo", "ogGGGGo", ".ootoo.", "...o..."),
    "acacia": ("...ooooo...", ".ooLLLggoo.", "oLLLgggggGo", "oogggGGGGoo", "..ooottoo..", "....otto...", "....oto....", "....oto...."),
    "peak": ("......o......", ".....oWo.....", "....oWWwo....", "....oWWwo....", "...oWWwwSo...", "..oWWrwSSo...",
             "..oWrRrSSSo..", ".orrRrSSSSSo.", "orrRrrSSSSSSo", "ooooooooooooo"),
    "mount": ("....oo.....", "...orSo....", "..orrSSo.o.", "..orrSSooSo", ".orrRSSSoSo", "orrrRSSSSSo", "ooooooooooo"),
    "volcano": ("...oooo...", "...oFFo...", "..orFfSo..", "..orFSSo..", ".orrfSSSo.", ".orRrfSSo.", "orrRrFSSSo", "oooooooooo"),
    "butte": (".oooooo..", "oLLLLLLo.", "orrrrSSo.", "orRrrSSo.", "orrrrSSoo", "orrRrSSSo", "ooooooooo"),
    "tuft": ("y.y.y", ".yYy.", "..y.."),
    "reed": ("t..t.", "t..tt", "g.g.g", "ggggg", ".bbb."),
    "pillar": ("oo.....", "rSo.oo.", "rSo.rSo", "rSo.rSo", "rSo.rSo", "ooooooo"),
    "palm": (".gg.gg.", "gggGggg", "g.ot.gg", "..ot..g", "..ot...", ".ot....", ".ot...."),
    "shroom": ("..oooo..", ".oMMmmo.", "oMWMmWmo", "oMMMmmmo", ".oooooo.", "..oWwo..", "..oWwo..", "..oooo.."),
    "ruin": ("oo....o..", "rSo..oSo.", "rSoo.oSo.", "rrSooSSo.", "rGrSGSSo.", "ooooooooo"),
    "house": ("...ooo...", "..oCCCo..", ".oCCCcco.", "oCCCCccco", ".oWWWwwo.", ".oWtWwwo.", ".oWtWwwo.", ".ooooooo."),
    "chapel": ("..o......", ".oCo.....", "oCCco....", ".oWoooo..", ".oWoCCco.", ".oWCCCcco", ".oWWWwwo.", ".oWtWwwo.", ".ooooooo."),
    "castle": ("..o.....o..", ".oCo.o.oCo.", "oCCcoCoCCco", ".oWoCCcoWo.", ".oWooooowo.", ".oWWWwwwwo.", ".oWoWoWowo.",
               ".oWWtttwwo.", ".oWWtttwwo.", ".ooooooooo."),
    "tower": ("...o...", "..oMo..", ".oMMmo.", "oMMmmmo", ".oWWwo.", ".oWFwo.", ".oWWwo.", ".oWWwo.", ".oWWwo.", ".ooooo."),
    "tent": ("....o....", "...oCo...", "..oCWCo..", "..oWCWo..", ".oCWCWCo.", "oCWCoWCWo", "oWCWoCWCo", "ooooooooo"),
    "cave": ("...ooo...", "..orrSo..", ".orRooSo.", "orrokkoSo", "orRokkoSo", "ooookkooo"),
    "tomb": ("....o....", "...oLo...", "..oLLSo..", ".oLLLSSo.", ".oLooSSo.", "oLLokSSSo", "ooookoooo"),
    "grave": ("..o..", ".orSo", "orrSo", "orSSo", "orrSo", "ooooo"),
    "crater": ("..ooooo..", ".orrrSSo.", "orGGGGSSo", "orGLLGSSo", ".orrSSSo.", "..ooooo.."),
    "lagoon": ("..WWWWW..", ".WbbbbbW.", "WbbWWbbbW", "WbbbbbWbW", ".WbbbbbW.", "..WWWWW.."),
    "bigtree": ("...ooooo...", "..oLLgggo..", ".oLLggggGo.", "oLLgggggGGo", "oLggggGGGGo", "ogggGGGGGGo", ".oGGotoGGo.",
                "..oootooo..", "...ottto...", "...ottto..."),
}
_FORT = (
    "o.o.o.....o.o.o", "oCCCo.....oCCCo", "oWWwoo.o.ooWWwo", "oWkwoWoWoWoWkwo", "oWWwoCCCCcoWWwo", "oWWwoWooowoWWwo",
    "oWWwootttooWWwo", "oWWwootttooWWwo", "oWWwootttooWWwo", "ooooooooooooooo",
)
# Fort levels, lettered on the flag.
DIGITS: dict[int, tuple[str, ...]] = {
    1: (".#.", "##.", ".#.", ".#.", "###"),
    2: ("##.", "..#", ".#.", "#..", "###"),
    3: ("##.", "..#", ".#.", "..#", "##."),
    4: ("#.#", "#.#", "###", "..#", "..#"),
    5: ("###", "#..", "##.", "..#", "##."),
}
_BASE_PALETTE: dict[str, RGB] = {
    k: _hex(v)
    for k, v in dict(
        o="2a1c1c", L="8cd05a", g="4c9a42", G="2c6a3a", t="6b4426", W="fbf4e0", w="c9bfae", r="a29a92", R="c4bdb2", S="6a6470",
        F="ffb83a", f="e8541e", y="c69a2e", Y="f4dc78", b="4f9fb8", k="120c12", M="c07cf0", m="8444b8", C="4f7ede", c="30529e",
    ).items()
}
_TINTS: dict[str, dict[str, str]] = {
    "mesa": dict(L="f4ac6c", r="d0693c", R="e58a54", S="983f2c"),
    "tomb": dict(L="f4ac6c", S="983f2c"),
    "dark_forest": dict(L="4a8a44", g="2a6236", G="17402a"),
    "taiga": dict(g="4a8a7c", G="2c5c58"),
    "alpine": dict(r="a6bcd4", R="d0deec", S="6d86ac"),
    "caldera": dict(r="5c4a50", R="7c646a", S="362a34"),
    "badlands": dict(r="e4cc9c", R="f4e2b8", S="a88a60"),
    "cinderstead": dict(G="78f058", L="c8ff9c"),
    "jungle": dict(L="7cc85c", g="2f7a3a", G="1c5230"),
    "savannah": dict(L="b4c058", g="8c9c3c", G="5c7030"),
}


def _palette(tint: str, variant: float) -> dict[str, RGB]:
    pal = dict(_BASE_PALETTE)
    over = dict(_TINTS.get(tint, {}))
    if tint == "hollow" and variant > 0.33:
        over = dict(M="58dcd8", m="2a98a0") if variant < 0.66 else dict(M="f6a45c", m="c0643a")
    if tint == "house" and variant > 0.5:
        over = dict(C="e05a48", c="a03430")
    pal.update({k: _hex(v) for k, v in over.items()})
    return pal


def _stamp(art: np.ndarray, rows: Iterable[str], x: float, y: float, pal: dict[str, RGB]) -> None:
    """Draw a sprite with its bottom-centre at art pixel `(x, y)`."""
    rows = tuple(rows)
    left, top = int(round(x - max(map(len, rows)) / 2)), int(round(y)) - len(rows) + 1
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch != "." and 0 <= top + j < art.shape[0] and 0 <= left + i < art.shape[1]:
                art[top + j, left + i, :3] = pal[ch]
                if art.shape[2] == 4:
                    art[top + j, left + i, 3] = 255


def _noise(cell: float, seed: int, octaves: int = 4) -> np.ndarray:
    """Smooth 0..1 value noise over the art grid."""
    rng = np.random.default_rng(seed)
    total, amp, norm = np.zeros((ART_H, ART_W), np.float32), 1.0, 0.0
    for _ in range(octaves):
        small = rng.random((int(ART_H / cell) + 3, int(ART_W / cell) + 3)).astype(np.float32)
        total += amp * np.asarray(Image.fromarray(small).resize((ART_W, ART_H), Image.BICUBIC))
        norm += amp
        amp, cell = amp * 0.5, max(1.5, cell * 0.5)
    return total / norm


def _steps_from(mask: np.ndarray, limit: int) -> np.ndarray:
    """Grid steps from `mask` to every cell, capped at `limit`."""
    out = np.full(mask.shape, limit, np.int32)
    out[mask] = 0
    img = Image.fromarray(mask.astype(np.uint8) * 255)
    for i in range(1, limit):
        img = img.filter(ImageFilter.MaxFilter(3))
        out[(np.asarray(img) > 0) & (out == limit)] = i
    return out


def text_mask(text: str, size: int) -> Image.Image:
    """Chunky bitmap lettering as an `L` mask, enlarged `size` times."""
    font = ImageFont.load_default_imagefont()
    img = Image.new("L", (int(font.getlength(text)) + 2, 14))
    ImageDraw.Draw(img).text((1, 0), text, font=font, fill=255)
    img = img.crop(img.getbbox())
    return img.resize((img.width * size, img.height * size), Image.NEAREST)


def _letter(img: Image.Image, text: str, cx: float, cy: float, size: int, fill: RGB, edge: RGB = INK) -> None:
    mask = text_mask(text, size)
    x, y = int(cx - mask.width / 2), int(cy - mask.height / 2)
    for dx in (-size, 0, size):
        for dy in (-size, 0, size):
            img.paste(edge, (x + dx, y + dy), mask)
    img.paste(fill, (x, y), mask)


@dataclass
class Region:
    """One map's terrain, sampled on the art grid (row 0 is the north edge)."""

    frame: MapFrame
    ids: tuple[str, ...]
    index: np.ndarray       # region index per cell
    water: np.ndarray
    height: np.ndarray
    outer_sea: np.ndarray | None = None


def region_biome_at_art(reg: Region, ax: float, ay: float) -> str | None:
    """Biome id at art pixel `(ax, ay)`, or `None` outside the map or in the surrounding outer sea."""
    ix, iy = int(ax), int(ay)
    if not (0 <= ix < ART_W and 0 <= iy < ART_H):
        return None
    if reg.outer_sea is not None and bool(reg.outer_sea[iy, ix]):
        return None
    return reg.ids[int(reg.index[iy, ix])]


def _warped_grid(frame: MapFrame, warp: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """World `(x, z)` per art cell, gently warped so borders look hand drawn, and the distance outside the play area."""
    yy, xx = np.mgrid[0:ART_H, 0:ART_W].astype(np.float32) + 0.5
    off = np.hypot(
        np.maximum(np.maximum(INSET_X - xx, xx - (ART_W - INSET_X)), 0),
        1.5 * np.maximum(np.maximum(INSET_Y - yy, yy - (ART_H - INSET_Y)), 0),
    )
    if warp:
        xx = xx + (_noise(11.5, 1) - 0.5) * warp
        yy = yy + (_noise(11.5, 2) - 0.5) * warp
    u = np.clip((xx - INSET_X) / (ART_W - 2 * INSET_X), 0, 1)
    v = np.clip((yy - INSET_Y) / (ART_H - 2 * INSET_Y), 0, 1)
    return frame.x0 + u * (frame.x1 - frame.x0), frame.z1 - v * (frame.z1 - frame.z0), off


def _outer_sea(off: np.ndarray) -> np.ndarray:
    """Sea beyond a ragged coast that always lies outside the play area."""
    return off > 2.0 + 15.5 * np.clip(_noise(17.0, 5) * 1.5 - 0.42, 0, 1)


def overworld_frame() -> MapFrame:
    from world.overworld_data import WORLD_BOUND

    b = float(WORLD_BOUND)
    return MapFrame(-b, b, -b, b)


def farshore_frame() -> MapFrame:
    from world import farshore_data as far

    return MapFrame(far.MAP_X - far.MAP_HALF_X, far.MAP_X + far.MAP_HALF_X, far.CENTER_Z - far.HALF, far.CENTER_Z + far.HALF)


def overworld_region() -> Region:
    from world.overworld_data import BIOME_IDS, biome_weights, sample_terrain_height, sample_water_level

    frame = overworld_frame()
    gx, gz, off = _warped_grid(frame, 0.0)
    wx, wz, _ = _warped_grid(frame, 10.0)
    height = sample_terrain_height(gx, gz)
    sea = _outer_sea(off)
    water = (height < sample_water_level(gx, gz) - 0.04) | sea
    return Region(frame, tuple(BIOME_IDS), np.argmax(np.stack(biome_weights(wx, wz)), axis=0), water, height, sea)


def farshore_region() -> Region:
    from world import farshore_data as far

    frame = farshore_frame()
    gx, gz, off = _warped_grid(frame, 0.0)
    height = far.terrain_height(gx, gz)
    wx, wz, _ = _warped_grid(frame, 10.0)
    flats = far.in_flats(wx, wz) & (height < 2.6)
    shore = far._shore_z(gx)
    ids = ("savannah", "farshore", "jungle", "flats")
    index = np.zeros(gx.shape, np.int32)
    index[wz >= far._jungle_z(wx)] = 2
    index[gz < shore + 17.0] = 1
    index[flats] = 3
    water = (height < far.SEA_LEVEL - 0.04) & ~flats
    water |= flats & (height < far.flats.LOW_TIDE + 0.12)
    sea = _outer_sea(off)
    return Region(frame, ids, index, water | sea, height, sea)


def _paint_ground(reg: Region) -> np.ndarray:
    tones = np.array([GROUND[b] for b in reg.ids], np.float32)
    n = _noise(22.0, 31, 2)
    img = tones[reg.index, np.where(n > 0.68, 2, np.where(n < 0.33, 1, 0))]
    speck = np.random.default_rng(4).random(reg.water.shape) < 0.006
    img[speck] = tones[reg.index, 2][speck]
    # Soft ledges where the land steps down toward the south
    step = np.floor(np.asarray(reg.height, np.float32) / 4.0)
    ledge = np.zeros_like(reg.water)
    ledge[1:] = step[:-1] > step[1:]
    img[ledge] *= 0.84

    deep = _steps_from(~reg.water, 12)
    sea = np.array([(86, 196, 212), (56, 156, 196), (40, 120, 172), (32, 98, 150)], np.float32)[np.digitize(deep, [3, 6, 10])]
    yy, xx = np.mgrid[0:ART_H, 0:ART_W]
    sea[((xx + (yy // 7) * 5) % 17 < 4) & (yy % 7 == 0) & (deep > 6)] = (104, 176, 212)
    img[reg.water] = sea[reg.water]
    # Surf on open water only: narrow rivers would turn white
    img[reg.water & (deep == 1) & (_steps_from(deep >= 4, 5) < 5)] = (240, 250, 250)
    bank = np.zeros_like(reg.water)
    bank[:-1] = reg.water[1:] & ~reg.water[:-1]
    img[bank] *= 0.62
    return img


def _smooth_path(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Chaikin corner cutting, after thinning the grid-search zigzag."""
    pts = np.array(points[::2] + points[-1:], np.float32)
    for _ in range(3):
        nxt = np.vstack([pts[1:], pts[-1:]])
        out = np.empty((len(pts) * 2, 2), np.float32)
        out[0::2], out[1::2] = pts * 0.75 + nxt * 0.25, pts * 0.25 + nxt * 0.75
        pts = out
    return [(float(x), float(z)) for x, z in pts]


def _road_mask(frame: MapFrame, roads: Iterable[list[tuple[float, float]]], width: int) -> np.ndarray:
    img = Image.new("L", (ART_W, ART_H))
    draw = ImageDraw.Draw(img)
    for road in roads:
        if len(road) > 1:
            draw.line([frame.to_art(*p) for p in _smooth_path(road)], fill=255, width=width)
    return np.asarray(img) > 0


def _label_size(text: str) -> tuple[float, float]:
    mask = text_mask(text, 1)
    return mask.width / 2.0, mask.height / 2.0      # lettered at half an art pixel per font pixel


def _place_props(
    reg: Region, road: np.ndarray, icons: list[tuple[Icon, float, float]], forts: list[tuple[float, float]],
    labels: Iterable[tuple[str, float, float]],
) -> list[tuple[str, str, float, float, float]]:
    """A few small clusters per region, far from everything else: `(sprite, region, variant, x, y)` in art pixels."""
    blocked = reg.water | (_steps_from(road, 5) < 4)
    blocked[:13] = blocked[-7:] = True
    blocked[:, :6] = blocked[:, -6:] = True

    def block(x0: float, y0: float, x1: float, y1: float) -> None:
        blocked[max(0, int(y0)):max(0, int(y1)), max(0, int(x0)):max(0, int(x1))] = True

    busy = [(x, y) for _, x, y in icons] + list(forts)
    for ic, x, y in icons:
        half = _label_size(ic.label)[0] / 3.0 + 6.0      # names are lettered a third smaller than regions
        block(x - 11, y - 9, x + 11, y + 15)
        block(x + ic.text_dx - half, y - 2, x + ic.text_dx + half, y + 15)
    for x, y in forts:
        block(x - 20, y - 22, x + 20, y + 24)
    for text, x, y in labels:
        w, h = _label_size(text)
        block(x - w / 2 - 5, y - h / 2 - 2, x + w / 2 + 5, y + h / 2 + 11)

    yy, xx = np.mgrid[0:ART_H, 0:ART_W]
    clear = np.full(blocked.shape, 24.0)
    for x, y in busy:
        clear = np.minimum(clear, np.hypot(xx - x, yy - y))
    out: list[tuple[str, str, float, float, float]] = []
    for idx, region in enumerate(reg.ids):
        if region not in PROP_GROUPS:
            continue
        sprite, groups, size = PROP_GROUPS[region]
        mine = (reg.index == idx) & ~reg.water
        fits = np.ones_like(mine)
        for dx, dy in _CLUSTER[size]:
            fits &= np.roll(mine & ~blocked, (-dy, -dx), (0, 1))
        inner = _steps_from(~mine, 12)
        seeds: list[tuple[int, int]] = []
        for g in range(groups):
            if not fits.any():
                break
            score = 3.0 * inner + clear
            apart = np.full(mine.shape, 48.0)
            for sx, sy in seeds:
                apart = np.minimum(apart, np.hypot(xx - sx, yy - sy))
            score = np.where(fits & (apart > 22), score + apart, -1.0)
            at = int(np.argmax(score))
            if score.flat[at] < 0:
                break
            sy, sx = divmod(at, ART_W)
            seeds.append((sx, sy))
            for k, (dx, dy) in enumerate(_CLUSTER[size]):
                out.append((sprite, region, (0.1, 0.5, 0.9)[(k + g) % 3], float(sx + dx), float(sy + dy)))
    return out


def landmark_icons(landmarks: Iterable[Any], far_side: bool) -> list[tuple[Icon, float, float]]:
    """`(icon, world x, world z)` for each landmark shown. An unlisted one still gets a house and its own name."""
    from world.farshore_data import is_far

    return [
        (LANDMARK_ICONS.get(lm.name, Icon(lm.name, "house")), float(lm.x), float(lm.z))
        for lm in landmarks
        if is_far(lm.x) == far_side and lm.name not in HIDDEN_LANDMARKS
    ]


def paint_map(
    reg: Region,
    landmarks: list[tuple[Icon, float, float]],
    labels: dict[str, tuple[str, float, float]],
    roads: Iterable[list[tuple[float, float]]] = (),
    forts: Iterable[tuple[float, float]] = (),
    seas: Iterable[tuple[str, float, float]] = (),
) -> Image.Image:
    """Paint terrain, roads, props, landmarks and names. Forts only reserve their space here (see `fort_sprite`)."""
    frame, roads = reg.frame, list(roads)
    art = _paint_ground(reg)
    road = _road_mask(frame, roads, 2)
    art[road] = (222, 188, 128)
    under = np.zeros_like(road)
    under[1:] = road[:-1] & ~road[1:]
    art[under] *= 0.62
    canvas = np.clip(art, 0, 255).astype(np.uint8)

    icons = [(ic, frame.to_art(x, z)[0] + ic.dx, frame.to_art(x, z)[1] + 3.0) for ic, x, z in landmarks]
    names = [(text, *frame.to_art(x, z)) for text, x, z in labels.values()]
    sea_names = [(text, *frame.to_art(x, z)) for text, x, z in seas]
    props = _place_props(reg, road, icons, [frame.to_art(*f) for f in forts], names + sea_names)
    drawn = [(y, SPRITES[s], x, _palette(region, var)) for s, region, var, x, y in props]
    for ic, x, y in icons:
        drawn.append((y, SPRITES[ic.sprite], x, _palette(ic.palette, ic.variant)))
        if ic.label == "Crownwatch Castle":
            drawn += [(y + dy, SPRITES["house"], x + dx, _palette("house", var)) for dx, dy, var in _TOWN_HOUSES]
    for y, rows, x, pal in sorted(drawn, key=lambda d: d[0]):
        _stamp(canvas, rows, x, y, pal)

    img = Image.fromarray(canvas).resize((OUT_W, OUT_H), Image.NEAREST)
    for ic, x, y in icons:
        _letter(img, ic.label, (x + ic.text_dx) * SCALE, (y + 3.2 + ic.text_dy) * SCALE, 2, (255, 250, 228))
    for text, x, y in names:
        _letter(img, text, x * SCALE, y * SCALE, 3, (255, 244, 212), (58, 36, 28))
    for text, x, y in sea_names:
        _letter(img, text, x * SCALE, y * SCALE, 3, (226, 246, 250), (24, 72, 116))
    draw = ImageDraw.Draw(img)
    for i, rgb in enumerate((INK, (222, 176, 92), (150, 98, 48), INK)):
        draw.rectangle([i * SCALE, i * SCALE, OUT_W - 1 - i * SCALE, OUT_H - 1 - i * SCALE], outline=rgb, width=SCALE)
    return img


# ---------------------------------------------------------------- forts
FORT_W, FORT_H = 44, 35                # art pixels
FORT_ANCHOR = (22, 19)                 # the fort's map position inside its sprite


def fort_sprite(
    name: str, rgb: RGB, tier: int | None, *, travel: bool = False, ruined: bool = False,
    mark_rgb: RGB = (255, 226, 110), flip: bool = False,
) -> Image.Image:
    """A fort with its flag and nameplate, as an RGBA image at `SCALE`.

    The flag carries the fort's level (1 to 5) in `mark_rgb`, or a plain cross when `tier` is None. `travel` lights the
    nameplate's border and `ruined` blackens the walls.
    """
    art = np.zeros((FORT_H, FORT_W, 4), np.uint8)
    cx, base = FORT_ANCHOR[0], FORT_ANCHOR[1] + 3
    yy, xx = np.mgrid[0:FORT_H, 0:FORT_W]
    ring = ((xx - cx) / 9.8) ** 2 + ((yy - base + 1) / 3.8) ** 2
    for limit, fill in ((1.34, INK), (1.06, rgb), (0.72, (214, 180, 124))):
        art[ring < limit] = (*fill, 255)
    pal = dict(_BASE_PALETTE, C=rgb, c=tuple(int(v * 0.68) for v in rgb), W=_hex("faf2de"), w=_hex("cec0aa"))
    if ruined:
        pal.update(W=_hex("7c7070"), w=_hex("5c5054"))
    _stamp(art, _FORT, cx + 0.5, base + 1, pal)

    flag = np.zeros((9, 12, 4), np.uint8)            # pole in columns 0-1, cloth to the right
    flag[:, 2:12] = (*INK, 255)
    flag[1:8, 2:10] = (*rgb, 255)
    flag[1, 2:10] = (*(min(255, v + 50) for v in rgb), 255)
    flag[3:6, 10:12] = 0
    flag[2:7, 9] = (*INK, 255)
    if flip:
        flag = flag[:, ::-1]
    mark = ("...", ".#.", "###", ".#.", "...") if tier is None else DIGITS[tier]
    mark_x = 5 if flip else 4                        # placed after the flip, so the number is never mirrored
    for my, row in enumerate(mark):
        for mx, ch in enumerate(row):
            if ch == "#":
                flag[2 + my, mark_x + mx] = (*mark_rgb, 255)
    top = base - 21
    left = cx + 1 - 12 if flip else cx - 1
    spot = art[top:top + 9, left:left + 12]
    spot[flag[..., 3] > 0] = flag[flag[..., 3] > 0]
    art[top:base - 5, cx - 1:cx + 1] = (*INK, 255)

    img = Image.fromarray(art).resize((FORT_W * SCALE, FORT_H * SCALE), Image.NEAREST)
    draw = ImageDraw.Draw(img)
    mask = text_mask(name, 3)
    x = int((cx + 0.5) * SCALE - mask.width / 2)
    y = int((base + 6) * SCALE - mask.height / 2)
    box = [x - 15, y - 9, x + mask.width + 14, y + mask.height + 8]
    draw.rectangle([box[0] - 6, box[1] - 6, box[2] + 6, box[3] + 6], fill=(*INK, 255))
    if travel:
        draw.rectangle(box, fill=(*TRAVEL_RGB, 255))
    inner = [box[0] + 5, box[1] + 5, box[2] - 5, box[3] - 5] if travel else box
    draw.rectangle(inner, fill=(*(int(v * 0.8) for v in rgb), 255))
    img.paste((*INK, 255), (x + 3, y + 3), mask)
    img.paste((255, 255, 255, 255), (x, y), mask)
    return img


FLAG_LEFT: frozenset[str] = frozenset({"badlands_pass", "dwarven_approach"})    # a landmark stands to the right of these


def wagon_sprite(ambushed: bool) -> Image.Image:
    """A covered supply wagon; red canvas when raiders have stopped it."""
    rows = (".ooooo.", "oWWWWwo", "oWWWWwo", "ottttto", ".ko.ko.")
    art = np.zeros((5, 7, 4), np.uint8)
    pal = dict(_BASE_PALETTE)
    if ambushed:
        pal.update(W=(255, 92, 70), w=(190, 44, 40))
    _stamp(art, rows, 3.5, 4, pal)
    return Image.fromarray(art).resize((7 * SCALE, 5 * SCALE), Image.NEAREST)


def warhost_sprite() -> Image.Image:
    """The raider warhost marching on Crownwatch Castle: a red war banner over two ranks of spears."""
    rows = ("..okRRRR.", "..okRRrr.", "..okRr...", "o.oko.o.o", "sosososos", "oRoRoRoRo", "rrrrrrrrr", "k.k.k.k.k")
    art = np.zeros((8, 9, 4), np.uint8)
    pal = dict(_BASE_PALETTE)
    pal.update(R=(224, 62, 48), r=(150, 34, 34), s=(206, 206, 214))
    _stamp(art, rows, 4.5, 7, pal)
    return Image.fromarray(art).resize((9 * SCALE, 8 * SCALE), Image.NEAREST)


def fleet_sprite() -> Image.Image:
    """A raiding ship of the Host: black sail, red mark."""
    rows = ("....k....", "..BBkBB..", "..BRBRB..", "..BBRBB..", "....k....", "h...k...h", "hhhhhhhhh", ".hhhhhhh.")
    art = np.zeros((8, 9, 4), np.uint8)
    pal = dict(_BASE_PALETTE)
    pal.update(B=(44, 40, 52), R=(232, 62, 48), h=(104, 62, 46))
    _stamp(art, rows, 4.5, 7, pal)
    return Image.fromarray(art).resize((9 * SCALE, 8 * SCALE), Image.NEAREST)


def supply_roads(world: Any) -> list[list[tuple[float, float]]]:
    """The routes supply wagons drive between the forts, the market and the castle (shared with the wagon sim's cache)."""
    from core.frontier_outposts_site import OUTPOST_SITES
    from core.supply_wagons import CASTLE_ID, MARKET_ID
    from core.wagon_routes import route

    return [list(route(world, site.site_id, MARKET_ID)[0]) for site in OUTPOST_SITES] + [list(route(world, MARKET_ID, CASTLE_ID)[0])]


def paint_overworld(world: Any, reg: Region | None = None) -> Image.Image:
    from core.frontier_outposts_site import OUTPOST_SITES

    return paint_map(
        overworld_region() if reg is None else reg, landmark_icons(world.landmarks, False), OVERWORLD_LABELS, supply_roads(world),
        [(s.x, s.z) for s in OUTPOST_SITES], [("Southern Sea", 20.0, -205.0)],
    )


def farshore_labels() -> dict[str, tuple[str, float, float]]:
    from world import farshore_data as far

    cx = far.CENTER_X
    return {
        "farshore": ("Wyrmfall Strand", cx + 20.0, -42.0),
        "savannah": ("Ember Savannah", cx - 34.0, 52.0),
        "jungle": ("Primeval Jungle", cx - 10.0, 262.0),
        "flats": ("Drowning Flats", cx - 272.0, 104.0),
    }


def paint_farshore(world: Any) -> Image.Image:
    from world import farshore_data as far

    return paint_map(
        farshore_region(), landmark_icons(world.landmarks, True), farshore_labels(),
        seas=[("Southern Sea", far.CENTER_X, -112.0)],
    )
