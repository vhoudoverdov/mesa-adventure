"""Shared 'parchment & leather' UI palette for the dark-tan windows (chat, inventory, character, merchant).

Extends the look of the Chronicle of World History book (`ui/history_book_ui.py`): leather frames around
parchment, with a *darker tan* variant for working windows (bags, shops, stats) so item icons and rarity
colours stay legible. Colours are RGB tuples; use `rgba(c, a)` / `rgb(c)` to get Ursina colours.

Fonts: `ThemedText` uses a serif face (project `assets/fonts/UIFont.ttf`, then Palatino/Bookman/Verdana from Windows) and
falls back to Ursina's bundled VeraMono so nothing breaks on machines without it. The global default
font is untouched, so unthemed screens (Catch Book, etc.) look the same as before.
"""

from __future__ import annotations

import os
from pathlib import Path

from ursina import Text, color

RGB = tuple[int, int, int]

# --- Frames -----------------------------------------------------------------------------------------
LEATHER: RGB = (62, 34, 24)         # book cover; light-theme frame
LEATHER_DEEP: RGB = (42, 23, 16)    # outer frame of dark-tan windows
TRIM_GOLD: RGB = (217, 164, 65)     # thin inner trim, titles, active tab, unlocked-window glow
TRIM_BRONZE: RGB = (150, 108, 58)   # quieter divider / tooltip border

# --- Surfaces ---------------------------------------------------------------------------------------
PARCHMENT: RGB = (238, 224, 192)    # light pages (books)
TAN_PAGE: RGB = (107, 79, 54)       # main dark-tan window face
TAN_PANEL: RGB = (88, 64, 44)       # inset panels (inspector, currency bar, chat log)
SLOT_BG: RGB = (74, 53, 36)         # inventory / shop slot face
SLOT_BORDER: RGB = (42, 26, 16)     # slot outline
TIP_BG: RGB = (52, 36, 24)          # tooltip body

# --- Text -------------------------------------------------------------------------------------------
CREAM: RGB = (241, 228, 196)        # primary text on tan
CREAM_DIM: RGB = (201, 182, 140)    # secondary text on tan
INK: RGB = (68, 36, 20)             # text on parchment
GOLD_TEXT: RGB = (246, 206, 108)    # titles / item names on tan
QTY_TEXT: RGB = (255, 236, 170)     # stack counts

# Chat channel accents (warm-friendly versions of the old cool-toned ones).
CHAT_TAB_ON: RGB = TRIM_GOLD
CHAT_TAB_OFF: RGB = SLOT_BG


def rgb(c: RGB):
    return color.rgb32(*c)


def rgba(c: RGB, a: int = 255):
    return color.rgba32(c[0], c[1], c[2], a)


def ui_layer(ent, order: int):
    """Pin a 2D UI entity to Panda3D's `'fixed'` render bin with depth test/write disabled so quads never Z-fight."""
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


# --- Font -------------------------------------------------------------------------------------------
_FONT_CANDIDATES: tuple[str, ...] = (
    "assets/fonts/UIFont.ttf",                 # drop an OFL serif here (e.g. EB Garamond) to override
    "C:/Windows/Fonts/palab.ttf",              # Palatino Linotype Bold: lining digits, distinct 0/O and 1/l/I, heavier strokes
    "C:/Windows/Fonts/BOOKOS.TTF",             # Bookman Old Style (wide, very legible)
    "C:/Windows/Fonts/verdana.ttf",            # Verdana: clearest sans if no serif is available
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
)
FALLBACK_FONT = "VeraMono.ttf"


def resolve_ui_font() -> str:
    """First serif font file that exists, else the bundled monospace default."""
    root = Path(__file__).resolve().parent.parent
    for cand in _FONT_CANDIDATES:
        p = Path(cand)
        if not p.is_absolute():
            p = root / cand
        if p.is_file():
            try:
                from panda3d.core import Filename

                return Filename.from_os_specific(str(p)).get_fullpath()  # Panda wants /c/... not C:/...
            except Exception:
                return p.as_posix()
    return FALLBACK_FONT


UI_FONT: str = resolve_ui_font()
# Serif faces read smaller than the old monospace at the same scale, so themed text is enlarged slightly.
FONT_SCALE: float = 1.0 if UI_FONT == FALLBACK_FONT else 1.10


# Glyph-atlas pixels per text unit for the themed font. Ursina's default (54) is 3-5x the size the text is
# actually drawn at, so thin serif strokes get averaged away when the window is not maximised. Rendering
# nearer to on-screen size keeps the glyphs crisp; raise it (e.g. 40) if text looks soft when maximised.
UI_FONT_PPU: float = 30.0


class ThemedText(Text):
    """`Text` that uses the serif UI font unless a font is passed explicitly.

    Import as ``from ui.theme import ThemedText as Text`` in a window module to give just that window
    the themed face; other screens (e.g. the Catch Book) keep the global default font.
    """

    @property
    def font(self):
        return self._font

    @font.setter
    def font(self, value) -> None:
        if value != UI_FONT:
            Text.font.fset(self, value)
            return
        from direct.showbase import ShowBaseGlobal  # noqa: F401  (ensures builtins.loader exists)
        import builtins
        from panda3d.core import SamplerState

        font = builtins.loader.loadFont(value)
        if not font:
            return
        self._font = font
        font.clear()
        font.setPixelsPerUnit(UI_FONT_PPU)
        font.setMinfilter(SamplerState.FT_linear)
        font.setMagfilter(SamplerState.FT_linear)
        font.setLineHeight(self.line_height)
        if self.text:
            self.text = self.raw_text

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("font", UI_FONT)
        sc = kwargs.get("scale")
        if isinstance(sc, (int, float)) and kwargs.get("font") == UI_FONT:
            kwargs["scale"] = sc * FONT_SCALE
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            if kwargs.get("font") == FALLBACK_FONT:
                raise
            kwargs["font"] = FALLBACK_FONT
            super().__init__(*args, **kwargs)
