"""Pixel-art 2D icons for every buff / debuff tile (player buff bar, monster HUD, mercenary stats page).

Each icon is a 10x10 character grid (see `PALETTE`; `.` is transparent) drawn over a coloured tile.
Families share art: every poison source uses `poison`, all three wards share one shield with a different
emblem, and so on. `resolve_icon_art(effect)` picks the icon from the effect's spell id / name / potion
`stack_group`, so spells, potions, dishes, mercenary timers and monster timers all light up without each
creation site naming an icon. The Stop clock and Shadow Stealth mask keep their own bespoke renderers
(the resolver returns None for them).

The module is pure data until `icon_texture()` is called (lazy Panda3D import), so tests can use it headless.
"""
from __future__ import annotations

ICON_PX = 10

PALETTE: dict[str, tuple[int, int, int]] = {
    "K": (22, 18, 30), "W": (250, 250, 255), "R": (214, 48, 44), "r": (136, 28, 32),
    "O": (244, 140, 40), "Y": (252, 214, 64), "y": (188, 140, 32), "G": (62, 176, 84),
    "g": (30, 104, 56), "L": (166, 238, 120), "B": (52, 110, 226), "b": (28, 64, 150),
    "C": (122, 214, 250), "P": (142, 78, 214), "p": (84, 42, 142), "M": (248, 128, 176),
    "m": (190, 70, 120), "N": (140, 88, 48), "S": (176, 184, 198), "s": (100, 108, 126),
    "T": (226, 190, 140),
}


def _shield(fill: str, edge: str, emblem: tuple[str, ...]) -> tuple[str, ...]:
    """Shield silhouette (letters `a` fill / `d` edge) with a 4x5 emblem pasted at cols 3-6, rows 2-6."""
    base = [
        ".dddddddd.",
        "daaaaaaaad",
        "daaaaaaaad",
        "daaaaaaaad",
        "daaaaaaaad",
        "daaaaaaaad",
        ".daaaaaad.",
        "..daaaad..",
        "...dddd...",
        "..........",
    ]
    rows = []
    for y, line in enumerate(base):
        chars = list(line)
        if 2 <= y <= 6:
            for x, ch in enumerate(emblem[y - 2]):
                if ch != ".":
                    chars[3 + x] = ch
        rows.append("".join(chars).replace("a", fill).replace("d", edge))
    return tuple(rows)


# name -> (tile background rgb, tile border rgb, grid)
ICONS: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[str, ...]]] = {
    # --- afflictions -------------------------------------------------------------------------
    "poison": ((226, 250, 214), (36, 124, 62), (
        "....KK....",
        "...KGGK...",
        "...KGLK...",
        "..KGLGGK..",
        ".KGLGGGGK.",
        ".KGLGGGGK.",
        ".KGGGGggK.",
        "..KGGggK..",
        "...KKKK...",
        "..........",
    )),
    "frailty": ((226, 232, 244), (84, 96, 126), (
        ".KKKKKKKK.",
        ".KSSSKSSK.",
        ".KSSKSSSK.",
        ".KSSSKSSK.",
        ".KSSKSSSK.",
        "..KSSKSK..",
        "..KSSSSK..",
        "...KSSK...",
        "....KK....",
        "..........",
    )),
    "silence": ((186, 192, 226), (84, 70, 150), (
        ".KKKKKKKK.",
        "KWWWWWWWWK",
        "KWRWWWWRWK",
        "KWWRWWRWWK",
        "KWWWRRWWWK",
        "KWWWRRWWWK",
        "KWWRWWRWWK",
        "KWRWWWWRWK",
        ".KKKKWWWK.",
        "......KK..",
    )),
    "sleep": ((38, 44, 98), (96, 108, 196), (
        "......CCCC",
        ".......CC.",
        "......CC..",
        "......CCCC",
        "..........",
        "WWWWWW....",
        "...WW.....",
        "..WW......",
        ".WW.......",
        "WWWWWW....",
    )),
    "dread": ((52, 30, 74), (150, 70, 190), (
        "..........",
        "...KKKK...",
        ".KKWWWWKK.",
        "KWWWRRWWWK",
        "KWWRKKRWWK",
        "KWWRKKRWWK",
        ".KKWRRWKK.",
        "...KKKK...",
        "..R.RR.R..",
        "..........",
    )),
    "charm": ((255, 232, 242), (200, 70, 130), (
        "..........",
        ".KKK..KKK.",
        "KMMMKKMMMK",
        "KMWMMMMMMK",
        "KMMMMMMMMK",
        ".KMMMMMMK.",
        "..KMMMMK..",
        "...KMMK...",
        "....KK....",
        "..........",
    )),
    "dispel": ((255, 250, 224), (214, 164, 44), (
        "....YY....",
        "....YY....",
        ".Y..YY..Y.",
        "..YYWWYY..",
        "YYYWWWWYYY",
        "YYYWWWWYYY",
        "..YYWWYY..",
        ".Y..YY..Y.",
        "....YY....",
        "....YY....",
    )),
    "slow": ((232, 246, 224), (96, 138, 64), (
        ".......G.G",
        ".......G.G",
        "..NNNN.GGG",
        ".NYYYYNGGG",
        "NYNYYNYNGG",
        "NYNNNNYNGG",
        ".NYYYYNGGG",
        "..NNNNNGGG",
        "GGGGGGGGGG",
        "..........",
    )),
    # --- blessings ---------------------------------------------------------------------------
    "bless": ((240, 248, 255), (46, 86, 168), (
        "...YYYY...",
        "..Y....Y..",
        "...YYYY...",
        "....BB....",
        "....BB....",
        ".BBBBBBBB.",
        ".BBBBBBBB.",
        "....BB....",
        "....BB....",
        "....BB....",
    )),
    "regen": ((240, 255, 240), (36, 124, 62), (
        "..........",
        ".GGG..GGG.",
        "GLLLGGLLLG",
        "GLLLGGLLLG",
        ".GGLGGLGG.",
        "..GGGGGG..",
        "....gg....",
        "....gg....",
        "...gggg...",
        "..........",
    )),
    "haste": ((255, 250, 220), (200, 150, 30), (
        "......YYY.",
        ".....YYY..",
        "....YYY...",
        "...YYYYYY.",
        "..YYYYYY..",
        "......YY..",
        ".....YY...",
        "....YY....",
        "...YY.....",
        "..Y.......",
    )),
    "enrage": ((255, 236, 226), (150, 36, 30), (
        "....R.....",
        "....RR..R.",
        "...RRR.RR.",
        "..RRORRRR.",
        "..RROORRR.",
        ".RRYOOORR.",
        ".RRYYOORR.",
        ".RRYYYORR.",
        "..RRYYRR..",
        "...RRRR...",
    )),
    "fervor": ((255, 240, 226), (160, 70, 30), (
        ".........S",
        "........SW",
        ".......SWS",
        "......SWS.",
        ".....SWS..",
        "..Y.SWS...",
        "...YWS....",
        "..YYYY....",
        ".N..Y.....",
        "N........."
    )),
    "ward_fire": ((255, 240, 228), (150, 40, 30), _shield("R", "r", (
        "..Y.", ".YO.", "YOOY", "YOOY", ".YY.",
    ))),
    "ward_water": ((232, 244, 255), (36, 76, 150), _shield("B", "b", (
        "..C.", ".CC.", "CCCC", "CCCC", ".CC.",
    ))),
    "ward_shadow": ((240, 232, 255), (84, 42, 142), _shield("P", "p", (
        ".WW.", "WW..", "W...", "WW..", ".WW.",
    ))),
    # --- potion / dish families ---------------------------------------------------------------
    "arcane": ((240, 232, 255), (84, 42, 142), (
        "....PP....",
        "....PP....",
        "...PCCP...",
        ".PPPCCPPP.",
        "PPCCCCCCPP",
        ".PPPCCPPP.",
        "...PCCP...",
        "....PP....",
        "....PP....",
        "..........",
    )),
    "resist": ((236, 240, 248), (84, 96, 126), _shield("S", "s", (
        ".WW.", "WWWW", "WWWW", ".WW.", ".WW.",
    ))),
    "vigor": ((255, 236, 230), (150, 36, 30), (
        "....RR....",
        "...RRRR...",
        "..RROORR..",
        ".RROOOORR.",
        "..........",
        "....RR....",
        "...RRRR...",
        "..RROORR..",
        ".RROOOORR.",
        "..........",
    )),
    "luck": ((240, 255, 240), (36, 124, 62), (
        "..GG..GG..",
        ".GLLGGLLG.",
        ".GLLLLLLG.",
        "..GGLLGG..",
        "..GGLLGG..",
        ".GLLLLLLG.",
        ".GLLGGLLG.",
        "..GG..GG..",
        "......g...",
        ".....g....",
    )),
    "ghost": ((228, 232, 250), (96, 108, 196), (
        "..KKKKKK..",
        ".KWWWWWWK.",
        "KWWWWWWWWK",
        "KWKKWWKKWK",
        "KWKKWWKKWK",
        "KWWWWWWWWK",
        "KWWWKKWWWK",
        "KWWWWWWWWK",
        "KWKWWKWWKK",
        ".K.KKK.K..",
    )),
    "well_fed": ((255, 244, 224), (160, 100, 40), (
        "...W..W...",
        "..W..W....",
        "...W..W...",
        ".OOOOOOOO.",
        "NNNNNNNNNN",
        ".NNNNNNNN.",
        "..NNNNNN..",
        "...NNNN...",
        "..........",
        "..........",
    )),
    # --- fallbacks -----------------------------------------------------------------------------
    "song": ((34, 88, 56), (238, 196, 74), (
        "....YYYYYY",
        "....YYYYYY",
        "....YY..YY",
        "....YY..YY",
        "....YY..YY",
        "..YYYY..YY",
        ".YYYYY.YYY",
        ".YYYY..YYY",
        "..YY....Y.",
        "..........",
    )),
    "generic_buff": ((240, 255, 240), (36, 124, 62), (
        "....GG....",
        "...GLLG...",
        "..GLLLLG..",
        ".GLLGGLLG.",
        "GLLGGGGLLG",
        "...GLLG...",
        "...GLLG...",
        "...GLLG...",
        "...GGGG...",
        "..........",
    )),
    "generic_debuff": ((246, 236, 240), (150, 40, 50), (
        "..SSSSSS..",
        ".SWWWWWWS.",
        "SWWWWWWWWS",
        "SWKKWWKKWS",
        "SWKKWWKKWS",
        "SWWWKKWWWS",
        ".SWWWWWWS.",
        "..SWKWKS..",
        "..SSSSSS..",
        "..........",
    )),
}

# Effects whose bespoke (non-pixel) renderers in the HUD classes stay in charge.
_BESPOKE_STYLES = ("analog_clock", "bandit_mask")

# (substrings of "<spell_id> <name>" lowercased, icon). First hit wins.
_NAME_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("envenom", "venom", "poison"), "poison"),
    (("frailty",), "frailty"),
    (("silence",), "silence"),
    (("lullaby", "sleep"), "sleep"),
    (("dread",), "dread"),
    (("charm",), "charm"),
    (("dispel",), "dispel"),
    (("ward_fire", "ward: fire"), "ward_fire"),
    (("ward_water", "ward: water"), "ward_water"),
    (("ward_shadow", "ward: shadow"), "ward_shadow"),
    (("bless",), "bless"),
    (("regen",), "regen"),
    (("haste",), "haste"),
    (("enrage",), "enrage"),
    (("fervor",), "fervor"),
    (("song",), "song"),
    (("slow",), "slow"),
)

_GROUP_ICONS: dict[str, str] = {
    "regen": "regen", "arcane": "arcane", "resist": "resist", "vigor": "vigor",
    "luck": "luck", "stealth": "ghost", "well_fed": "well_fed",
}


def resolve_icon_art(eff) -> str | None:
    """Pixel icon name for an `ActiveSpellEffect`, or None when a bespoke renderer (clock / mask) owns it."""
    if str(getattr(eff, "icon_style", "")) in _BESPOKE_STYLES:
        return None
    explicit = str(getattr(eff, "icon_art", "") or "")
    if explicit in ICONS:
        return explicit
    key = f"{getattr(eff, 'spell_id', '')} {getattr(eff, 'name', '')}".lower()
    for needles, art in _NAME_RULES:
        if any(n in key for n in needles):
            return art
    group = str(getattr(eff, "stack_group", "") or "")
    if group in _GROUP_ICONS:
        return _GROUP_ICONS[group]
    if getattr(eff, "invisible", False):
        return "ghost"
    return "generic_debuff" if getattr(eff, "is_debuff", False) else "generic_buff"


def icon_pixels(name: str) -> list[list[tuple[int, int, int, int]]]:
    """RGBA rows (top row first) for icon `name`."""
    _bg, _border, grid = ICONS[name]
    out = []
    for line in grid:
        out.append([(*PALETTE[ch], 255) if ch != "." else (0, 0, 0, 0) for ch in line])
    return out


def tile_colors(name: str, is_debuff: bool, hovered: bool) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(background rgb, border rgb) for the tile behind icon `name` - debuffs get a red frame, hover gold."""
    bg, border, _grid = ICONS[name]
    if hovered:
        return bg, (246, 206, 92)
    if is_debuff:
        return bg, (198, 46, 46)
    return bg, border


_TEX_CACHE: dict[str, object] = {}


def icon_texture(name: str):
    """Nearest-filtered Ursina `Texture` for icon `name` (built once, lazily; needs Panda3D)."""
    tex = _TEX_CACHE.get(name)
    if tex is not None:
        return tex
    import numpy as np
    from panda3d.core import Texture as PandaTexture
    from ursina import Texture

    px = icon_pixels(name)
    # Panda's 2D texture memory runs bottom row first.
    arr = np.array(px[::-1], dtype=np.uint8).reshape(ICON_PX, ICON_PX, 4)
    ptex = PandaTexture(f"status_icon_{name}")
    ptex.setup2dTexture(ICON_PX, ICON_PX, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(arr.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_clamp)
    ptex.setWrapV(PandaTexture.WM_clamp)
    ptex.setMagfilter(PandaTexture.FT_nearest)
    ptex.setMinfilter(PandaTexture.FT_nearest)
    tex = Texture(ptex)
    _TEX_CACHE[name] = tex
    return tex
