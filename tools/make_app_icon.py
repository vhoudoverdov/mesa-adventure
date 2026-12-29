"""Render the launcher icon (mesa-hat explorer) to `assets/app_icon/mesa_adventure.ico`.

Run from the repo root after changing the art:  .venv\\Scripts\\python.exe tools\\make_app_icon.py
Shapes use a 256x256 grid. Sizes up to 32 px use a simplified drawing so they stay readable.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

OUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "app_icon" / "mesa_adventure.ico"
DETAILED_SIZES = (256, 128, 96, 64, 48)
SIMPLE_SIZES = (32, 24, 20, 16)
SS = 8  # supersampling factor

INK = "#3A2030"
SKY = "#5CC8E8"
SUN = "#FFE08A"
ROCK = "#D9672F"
ROCK_LIGHT = "#FFA552"
ROCK_MID = "#F58A42"
BRIM = "#A26636"
SKIN = "#F6D0AE"
SKIN_SHADE = "#D9A585"
SCARF = "#F65656"
CLOAK = "#23927F"
STRAP = "#F4AE36"
CACTUS = "#4FB05A"


class Pen:
    """Draws 256-grid shapes, with strokes centred on the edge, on a supersampled canvas."""

    def __init__(self) -> None:
        self.img = Image.new("RGBA", (256 * SS, 256 * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def rect(self, x0, y0, x1, y1, fill=None, radius=0.0, stroke=0.0) -> None:
        if stroke:
            h = stroke / 2
            self._rrect(x0 - h, y0 - h, x1 + h, y1 + h, radius + h, INK)
            x0, y0, x1, y1, radius = x0 + h, y0 + h, x1 - h, y1 - h, max(0.0, radius - h)
        self._rrect(x0, y0, x1, y1, radius, fill)

    def _rrect(self, x0, y0, x1, y1, r, fill) -> None:
        self.d.rounded_rectangle((x0 * SS, y0 * SS, x1 * SS - 1, y1 * SS - 1), r * SS, fill=fill)

    def frame(self, inset, radius, width) -> None:
        h = width / 2
        a, b = (inset - h) * SS, (256 - inset + h) * SS - 1
        self.d.rounded_rectangle((a, a, b, b), (radius + h) * SS, outline=INK, width=round(width * SS))

    def circle(self, cx, cy, r, fill) -> None:
        self.d.ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), fill=fill)

    def line(self, pts, width, fill) -> None:
        self.d.line([(x * SS, y * SS) for x, y in pts], fill=fill, width=round(width * SS))
        for x, y in pts:
            self.circle(x, y, width / 2, fill)

    def poly(self, pts, fill, stroke=0.0) -> None:
        self.d.polygon([(x * SS, y * SS) for x, y in pts], fill=fill)
        if stroke:
            self.line([*pts, pts[0]], stroke, INK)


def draw_detailed() -> Image.Image:
    p = Pen()
    p.rect(6, 6, 250, 250, SKY, 54)
    p.circle(128, 116, 90, SUN)
    # Cloak and backpack straps run down into the frame, which covers their lower edge
    p.rect(52, 214, 204, 246, CLOAK, 14, 8)
    p.rect(78, 216, 98, 246, STRAP, 0, 8)
    p.rect(158, 216, 178, 246, STRAP, 0, 8)
    p.rect(78, 120, 178, 208, SKIN, 8, 8)
    p.rect(64, 198, 192, 222, SCARF, 6, 8)
    for width, col in ((18, INK), (8, CACTUS)):
        p.line([(144, 54), (144, 26)], width, col)
        p.line([(144, 44), (156, 44), (156, 34)], width, col)
    # Hat crown: a stepped, striped red-rock mesa
    p.poly([(94, 54), (162, 54), (168, 80), (176, 80), (184, 116), (72, 116), (80, 80), (88, 80)], ROCK, 8)
    p.poly([(97, 58), (159, 58), (161, 67), (95, 67)], ROCK_LIGHT)
    p.poly([(83, 84), (173, 84), (175, 94), (81, 94)], ROCK_MID)
    p.rect(82, 124, 174, 142, SKIN_SHADE)
    p.rect(30, 106, 226, 132, BRIM, 10, 8)
    for x in (96, 142):
        p.rect(x, 154, x + 18, 182, INK, 6)
        p.rect(x + 8, 157, x + 15, 165, "#FFFFFF")
    p.frame(6, 54, 10)
    return p.img


def draw_simple() -> Image.Image:
    p = Pen()
    p.rect(0, 0, 256, 256, SKY, 48)
    p.poly([(88, 24), (168, 24), (192, 104), (64, 104)], ROCK)
    p.rect(80, 48, 176, 64, ROCK_LIGHT)
    p.rect(64, 112, 192, 208, SKIN)
    p.rect(16, 96, 240, 128, "#6B3A22")
    p.rect(88, 144, 112, 184, INK)
    p.rect(144, 144, 168, 184, INK)
    p.rect(48, 208, 208, 256, SCARF)
    return p.img


def render_sizes() -> list[Image.Image]:
    big, small = draw_detailed(), draw_simple()
    return [big.resize((s, s), Image.Resampling.BOX if s == 256 else Image.Resampling.LANCZOS) for s in DETAILED_SIZES] + [
        small.resize((s, s), Image.Resampling.BOX) for s in SIMPLE_SIZES
    ]


def main() -> int:
    images = render_sizes()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    # BMP entries: the Win32 icon loader Panda3D uses is pickier than Explorer about PNG entries
    images[0].save(
        OUT_PATH,
        format="ICO",
        sizes=[im.size for im in images],
        append_images=images[1:],
        bitmap_format="bmp",
    )
    print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
