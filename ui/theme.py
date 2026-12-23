"""Shared 'parchment & leather' UI palette for the dark-tan windows (chat, inventory, character, merchant).

Extends the look of the Chronicle of World History book (`ui/history_book_ui.py`): leather frames around
parchment, with a *darker tan* variant for working windows (bags, shops, stats) so item icons and rarity
colours stay legible. Colours are RGB tuples; use `rgba(c, a)` / `rgb(c)` to get Ursina colours.

Fonts: the whole game uses one face, `UI_FONT` (project `assets/fonts/UIFont.ttf`, then Trebuchet MS Bold from
the OS, then serif/sans stand-ins, then Ursina's bundled VeraMono). `install_ui_font()` makes it the default for
plain `Text`; `ThemedText` only adds the small size bump the dark-tan windows use.
"""

from __future__ import annotations

from pathlib import Path

from panda3d.core import TextNode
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
    "assets/fonts/UIFont.ttf",                 # drop an OFL font here to override
    "C:/Windows/Fonts/trebucbd.ttf",           # Trebuchet MS Bold: the game's face (lining digits, sturdy when small)
    "/System/Library/Fonts/Supplemental/Trebuchet MS Bold.ttf",
    "C:/Windows/Fonts/palab.ttf",              # Palatino Linotype Bold: lining digits, distinct 0/O and 1/l/I, heavier strokes
    "C:/Windows/Fonts/BOOKOS.TTF",             # Bookman Old Style (wide, very legible)
    "C:/Windows/Fonts/verdana.ttf",            # Verdana: clearest sans if no serif is available
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
)
FALLBACK_FONT = "VeraMono.ttf"


def resolve_ui_font() -> str:
    """First font file that exists, else the bundled monospace default."""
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
# Themed windows run slightly larger than their nominal scale (the serif stand-ins read smaller than Trebuchet).
FONT_SCALE: float = (
    1.0 if UI_FONT == FALLBACK_FONT else 1.04 if UI_FONT.lower().endswith(("trebucbd.ttf", "trebuchet ms bold.ttf")) else 1.10
)


# Glyph-atlas pixels per text unit, shared by every `Text`. Panda3D keeps one font object per file, so two
# resolutions for the same face would wipe its glyph atlas on every switch.
UI_FONT_PPU: float = 30.0


def install_ui_font() -> None:
    """Make `UI_FONT` the default for every `Text`. Call before the first game `Text` is built."""
    Text.default_font = UI_FONT
    Text.default_resolution = UI_FONT_PPU


def wrap_to_width(probe: Text, text: str, width: float, indent: str = "") -> str:
    """Word-wrap `text` to `width` (in `probe`'s parent units) as `probe` would draw it.

    The UI face is proportional, so a character count wraps too early or too late. Newlines are kept, and
    continuation lines start with `indent`.
    """
    node = TextNode("wrap_probe")
    node.setFont(probe._font)
    limit = width / (probe.size * probe.scale_x)  # in font units, as `calcWidth` measures

    def fits(line: str) -> bool:
        return node.calcWidth(line) <= limit

    lines: list[str] = []
    for para in text.split("\n"):
        if fits(para):
            lines.append(para)
            continue
        first, *words = para.split(" ")
        cur = ""
        for i, word in enumerate([first, *words]):
            joined = f"{cur} {word}" if i else word
            if fits(joined):
                cur = joined
                continue
            if cur.strip():
                lines.append(cur.rstrip())
                cur = indent + word
            else:
                cur = joined
            while not fits(cur) and len(cur) > len(indent) + 1:  # a single word wider than the line
                cut = len(cur) - 1
                while cut > len(indent) + 1 and not fits(cur[:cut]):
                    cut -= 1
                lines.append(cur[:cut])
                cur = indent + cur[cut:]
        lines.append(cur.rstrip())
    return "\n".join(lines)


class ThemedText(Text):
    """`Text` in a themed window: the shared UI font at the window size bump.

    Import as ``from ui.theme import ThemedText as Text`` in a window module. The font setter is inherited, so
    `world.mesh_utils.install_text_font_cache_fix()` keeps new labels from clearing the shared glyph atlas.
    """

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
