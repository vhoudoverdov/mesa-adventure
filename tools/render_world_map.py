"""Render the wiki World Atlas as a voxel diorama.

Writes ``wiki/world-map.jpg`` and ``wiki/world-map-regions.js`` (label position and hover/click outline
per biome). Both files are committed, so the wiki deploy needs no Pillow. Re-run after changing this
script:

    .venv\\Scripts\\python.exe tools\\render_world_map.py

Invariant: every biome in ``wiki/export.py`` needs an entry in ``BIOME_CENTERS``, ``GROUND`` and
``ELEVATION`` (``tests/test_wiki_world_map.py``).
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]

PLAN_W, PLAN_H = 1280, 720          # flat top-down plan the terrain is laid out on
OUT_W, OUT_H = 1920, 1080           # rendered diorama
STEP = 20                           # plan pixels per voxel column
SS = 3                              # supersampling
MASK_CELL = 6                       # output pixels per region-outline cell
BACKGROUND = (24, 30, 44)

# Biome centres as percentages of the plan (north up, west left).
BIOME_CENTERS = {
    "dark_forest": (39, 15), "crownwatch": (68, 17), "fen": (26, 32), "valley": (58, 35),
    "alpine": (86, 26), "badlands": (19, 46), "mesa": (42, 50), "prairie": (66, 54),
    "taiga": (84, 49), "dwarven": (35, 66), "caldera": (25, 79), "coast": (58, 72),
    "hollow": (84, 72), "cinderstead": (10, 60),
}
# Label shifts, in percent of the image, that keep neighbouring names apart.
LABEL_NUDGE = {"fen": (1.2, -2.0), "mesa": (2.0, -1.5), "dwarven": (-.5, 2.5), "cinderstead": (-1.0, -1.0)}
GROUND = {
    "dark_forest": (38, 62, 34), "crownwatch": (122, 138, 76), "fen": (66, 90, 68),
    "valley": (86, 128, 58), "alpine": (214, 221, 230), "badlands": (176, 148, 108),
    "mesa": (172, 90, 54), "prairie": (188, 164, 82), "taiga": (148, 170, 162),
    "dwarven": (110, 106, 104), "caldera": (52, 44, 46), "coast": (184, 170, 112),
    "hollow": (84, 80, 112), "cinderstead": (104, 108, 82),
}
ELEVATION = {
    "dark_forest": .14, "crownwatch": .08, "fen": .03, "valley": .2, "alpine": .95,
    "badlands": .17, "mesa": .4, "prairie": .08, "taiga": .3, "dwarven": .7,
    "caldera": .45, "coast": .06, "hollow": .22, "cinderstead": .14,
}
COASTLINE = [
    (230, 45), (420, 22), (760, 30), (1020, 40), (1225, 85), (1238, 260), (1210, 400), (1240, 590),
    (1150, 668), (960, 650), (880, 600), (840, 640), (640, 660), (520, 650), (400, 695), (250, 660),
    (190, 560), (130, 520), (55, 450), (62, 370), (120, 300), (165, 200), (215, 160),
]
BAY = [(600, 560), (660, 520), (760, 510), (840, 540), (835, 600), (790, 680), (680, 690), (610, 630)]

WOOD, STONE, DARK = (112, 76, 48), (150, 150, 156), (52, 46, 50)
SNOW, CANVAS, RED, BLUE = (236, 240, 246), (240, 234, 218), (196, 60, 48), (48, 92, 176)
GLOW_GOLD, GLOW_GREEN, LAVA, WATER = (255, 214, 96), (118, 246, 94), (250, 112, 30), (70, 176, 206)


def _tower(dc, dr, wall, roof, height):
    return [(dc, dr, 0, 18, height, wall), (dc, dr, height, 22, 6, roof), (dc, dr, height + 6, 12, 6, roof)]


# One landmark per biome: (cell offset from the centre, [(dc, dr, z, width, height, colour)]).
# Offsets sit in front of the biome centre so the HTML label does not cover them.
LANDMARKS = {
    "crownwatch": ((0, 3), _tower(-1, 0, STONE, BLUE, 26) + _tower(1, 0, STONE, BLUE, 26)
                   + [(0, 0, 0, 26, 20, STONE), (0, 0, 20, 8, 6, STONE), (0, 0, 26, 2, 14, DARK),
                      (0, 0, 34, 10, 6, RED)]),
    "coast": ((-3, 1), [(0, 0, 0, 16, 10, CANVAS), (0, 0, 10, 14, 10, RED), (0, 0, 20, 12, 10, CANVAS),
                        (0, 0, 30, 10, 8, RED), (0, 0, 38, 9, 7, GLOW_GOLD), (0, 0, 45, 13, 4, DARK)]),
    "dark_forest": ((0, 2), [(0, 0, 0, 24, 30, WOOD), (0, 0, 30, 36, 10, (34, 78, 40)),
                             (0, 0, 40, 24, 10, BLUE), (0, 0, 50, 12, 8, BLUE)]),
    "valley": ((2, 1), [(0, 0, 0, 24, 14, WOOD), (0, 0, 14, 28, 6, RED), (0, 0, 20, 16, 6, RED),
                        (1, 0, 0, 20, 12, WOOD), (1, 0, 12, 24, 6, RED), (0, 0, 24, 5, 8, STONE)]),
    "fen": ((1, 2), [(0, 0, 0, 4, 12, WOOD), (0, 0, 12, 26, 4, WOOD), (0, 0, 16, 18, 14, (128, 98, 66)),
                     (0, 0, 30, 24, 6, (74, 96, 80)), (-1, 0, 0, 20, 3, WOOD), (-2, 0, 0, 20, 3, WOOD),
                     (-2, 0, 3, 5, 6, GLOW_GOLD)]),
    "mesa": ((1, 2), [(dc, dr, 0, 24, h, (168, 76, 52)) for dc, dr, h in ((0, 0, 38), (0, 1, 30), (3, 0, 44))]
             + [(dc, dr, h, 24, 5, (232, 150, 96)) for dc, dr, h in ((0, 0, 38), (0, 1, 30), (3, 0, 44))]
             + [(1, 0, 34, 24, 7, (224, 134, 78)), (2, 0, 34, 24, 7, (224, 134, 78))]),
    "prairie": ((0, 2), [(0, 0, 0, 6, 6, DARK), (1, 0, 0, 6, 6, DARK), (0, 0, 6, 24, 7, WOOD),
                         (1, 0, 6, 24, 7, WOOD), (0, 0, 13, 22, 11, CANVAS), (1, 0, 13, 22, 11, CANVAS)]),
    "taiga": ((-1, 2), [(0, 0, 0, 24, 14, WOOD), (0, 0, 14, 30, 6, SNOW), (0, 0, 20, 18, 6, SNOW),
                        (1, 0, 0, 8, 8, LAVA), (1, 0, 8, 4, 6, GLOW_GOLD)]),
    "alpine": ((-3, 2), [(dc, dr, 0, 24, 3, (150, 222, 244)) for dc in range(3) for dr in range(2)]
               + [(1, -1, 0, 20, 14, WOOD), (1, -1, 14, 26, 7, SNOW)]),
    "badlands": ((0, 2), [(0, 0, 0, 16, 6, (232, 226, 210)), (0, 0, 6, 9, 14, (158, 126, 94)),
                          (2, 0, 0, 20, 4, WATER), (2, 0, 4, 8, 16, SNOW), (2, 0, 20, 14, 8, SNOW),
                          (-2, 0, 0, 5, 20, (232, 226, 210)), (-1, 0, 0, 5, 14, (232, 226, 210))]),
    "dwarven": ((1, 2), [(-1, 0, 0, 10, 24, WOOD), (1, 0, 0, 10, 24, WOOD), (0, 0, 0, 24, 18, (20, 16, 18)),
                         (-1, 0, 24, 22, 6, WOOD), (0, 0, 24, 26, 6, WOOD), (1, 0, 24, 22, 6, WOOD),
                         (0, 1, 0, 16, 7, STONE), (0, 1, 7, 10, 4, GLOW_GOLD)]),
    "caldera": ((0, 2), [(dc, dr, 0, 24, 18, DARK) for dc in (-1, 0, 1) for dr in (-1, 0, 1) if dc or dr]
                + [(0, 0, 0, 26, 12, LAVA), (0, 0, 22, 8, 8, LAVA), (0, 0, 34, 6, 6, GLOW_GOLD)]),
    "hollow": ((-1, 1), [(0, 0, 0, 10, 34, (222, 212, 196)), (0, 0, 34, 46, 10, (226, 140, 80)),
                         (0, 0, 44, 30, 8, (226, 140, 80)), (0, 0, 52, 14, 6, (244, 176, 110))]),
    "cinderstead": ((1, 1), [(0, 0, 0, 24, 3, (30, 60, 34)), (0, 0, 3, 12, 12, GLOW_GREEN),
                             (0, 0, 15, 6, 10, GLOW_GREEN), (-1, 0, 16, 9, 8, (96, 92, 88)),
                             (1, 0, 24, 11, 9, (96, 92, 88)), (1, -1, 0, 18, 20, (112, 104, 94)),
                             (-1, 1, 0, 18, 12, (112, 104, 94))]),
}


def _fbm(scale, octaves, seed):
    rng = np.random.default_rng(seed)
    total, amp, norm = np.zeros((PLAN_H, PLAN_W), np.float32), 1.0, 0.0
    for octave in range(octaves):
        cell = max(scale / (2 ** octave), 2)
        small = rng.random((int(PLAN_H / cell) + 3, int(PLAN_W / cell) + 3)).astype(np.float32)
        size = (int(small.shape[1] * cell), int(small.shape[0] * cell))
        total += amp * np.asarray(Image.fromarray(small, "F").resize(size, Image.BICUBIC))[:PLAN_H, :PLAN_W]
        norm += amp
        amp *= 0.5
    return total / norm


def _terrain():
    """Return (land mask, shore falloff, biome index, height) over the flat plan."""
    ids = list(BIOME_CENTERS)
    mask = Image.new("L", (PLAN_W, PLAN_H), 0)
    draw = ImageDraw.Draw(mask)
    draw.polygon(COASTLINE, fill=255)
    draw.polygon(BAY, fill=0)

    yy, xx = np.mgrid[0:PLAN_H, 0:PLAN_W].astype(np.float32)
    wx = xx + (_fbm(110, 4, 1) - .5) * 110
    wy = yy + (_fbm(110, 4, 2) - .5) * 110
    cx = np.clip(xx + (_fbm(60, 5, 3) - .5) * 60, 0, PLAN_W - 1).astype(int)
    cy = np.clip(yy + (_fbm(60, 5, 4) - .5) * 60, 0, PLAN_H - 1).astype(int)
    land = (np.asarray(mask) > 127)[cy, cx]

    centres = [(x * PLAN_W / 100, y * PLAN_H / 100) for x, y in BIOME_CENTERS.values()]
    dist = np.stack([np.hypot(wx - x, wy - y) for x, y in centres])
    region = dist.argmin(0)
    weight = np.exp(-(dist - dist.min(0)) / 16)
    weight /= weight.sum(0)

    ridge = 1 - np.abs(_fbm(90, 5, 7) * 2 - 1)
    detail = _fbm(46, 5, 8)
    elevation = sum(weight[i] * ELEVATION[k] for i, k in enumerate(ids))
    blurred = Image.fromarray((land * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(22))
    soft = np.asarray(blurred, np.float32) / 255
    height = np.clip((soft - .45) * 2.2, 0, 1) * (.12 + elevation * (ridge ** 2 * .75 + detail * .45))
    mesa = weight[ids.index("mesa")]
    height = height * (1 - mesa) + (np.floor(height * 9) / 9) * mesa
    cal_x, cal_y = centres[ids.index("caldera")]
    ring = np.hypot(wx - cal_x, wy - cal_y)
    height += np.exp(-((ring - 46) / 18) ** 2) * .28 - np.exp(-(ring / 26) ** 2) * .12
    return land, soft, region, np.where(land, height, 0)


def render():
    """Return (image, {biome id: {"x", "y", "path"}}) for the diorama."""
    ids = list(BIOME_CENTERS)
    land, soft, region, height = _terrain()
    cols, rows = PLAN_W // STEP, PLAN_H // STEP
    tw, th, zs, u = 24 * SS, 12 * SS, 92 * SS, SS

    def iso(c, r, z):
        return ((c - r) * tw / 2 + rows * tw / 2 + 40 * SS, (c + r) * th / 2 + 120 * SS - z * zs)

    size = (int((cols + rows) * tw / 2 + 80 * SS), int((cols + rows) * th / 2 + 180 * SS))
    image = Image.new("RGB", size, BACKGROUND)
    owner = Image.new("L", size, 0)     # biome index + 1 per pixel, 0 = sea / sky
    draw, mark = ImageDraw.Draw(image), ImageDraw.Draw(owner)
    rng = random.Random(5)

    def face(points, color, tag):
        draw.polygon(points, fill=color)
        mark.polygon(points, fill=tag)

    def block(px, py, w, h, color, tag):
        hw, q = w / 2, w / 4
        face([(px - hw, py - h), (px, py - h + q), (px, py + q), (px - hw, py)],
             tuple(int(v * .72) for v in color), tag)
        face([(px, py - h + q), (px + hw, py - h), (px + hw, py), (px, py + q)],
             tuple(int(v * .52) for v in color), tag)
        face([(px, py - h - q), (px + hw, py - h), (px, py - h + q), (px - hw, py - h)], tuple(color), tag)

    def level(c, r):
        x, y = c * STEP + STEP // 2, r * STEP + STEP // 2
        return round(float(height[y, x]) * 14) / 14 if land[y, x] else -.04

    # Flatten each landmark footprint to one level so it stands on solid ground.
    pieces, ground = {}, {}
    for biome, ((oc, orow), blocks) in LANDMARKS.items():
        x, y = BIOME_CENTERS[biome]
        c0, r0 = int(x * PLAN_W / 100) // STEP + oc, int(y * PLAN_H / 100) // STEP + orow
        # Stand at the height of the footprint and the two cells in front of it, so ridges do not bury it.
        nearby = [level(c0 + dc + step, r0 + dr + step) for dc, dr, *_ in blocks for step in (0, 1, 2)]
        base = min(max(*nearby, .1), .6)
        for dc, dr, z, w, h, color in blocks:
            cell = (c0 + dc, r0 + dr)
            ground[cell] = (base, biome)
            pieces.setdefault(cell, []).append((z, w, h, color))

    for c, r in sorted(((c, r) for r in range(rows) for c in range(cols)), key=lambda t: (t[0] + t[1], t[0])):
        x, y = c * STEP + STEP // 2, r * STEP + STEP // 2
        built = (c, r) in ground
        is_land = built or bool(land[y, x])
        if not is_land and soft[y, x] < .03:
            continue
        z, k = ground[(c, r)] if built else (level(c, r), ids[region[y, x]])
        px, py = iso(c, r, z)
        snowy = k == "alpine" and z >= .5
        if is_land:
            base = SNOW if snowy else GROUND[k]
        else:
            base = (52, 138, 164) if soft[y, x] > .2 else (38, 96, 132)
        jitter = rng.uniform(.93, 1.07)
        top = tuple(min(255, int(v * jitter * 1.08)) for v in base)
        tag = ids.index(k) + 1 if is_land else 0
        drop = max(z + .1, .06) * zs
        face([(px - tw / 2, py), (px, py + th / 2), (px, py + th / 2 + drop), (px - tw / 2, py + drop)],
             tuple(int(v * .68) for v in top), tag)
        face([(px, py + th / 2), (px + tw / 2, py), (px + tw / 2, py + drop), (px, py + th / 2 + drop)],
             tuple(int(v * .48) for v in top), tag)
        face([(px, py - th / 2), (px + tw / 2, py), (px, py + th / 2), (px - tw / 2, py)], top, tag)
        roll = rng.random()
        if built:
            for lift, w, h, color in sorted(pieces[(c, r)]):
                block(px, py - lift * u, w * u, h * u, color, tag)
            continue
        if not is_land or snowy:
            continue
        if k in ("dark_forest", "valley", "taiga") and roll < {"dark_forest": .7, "valley": .22, "taiga": .42}[k]:
            leaf = {"dark_forest": (34, 78, 40), "valley": (44, 112, 62), "taiga": (52, 100, 86)}[k]
            block(px, py, 4 * u, 6 * u, (92, 62, 40), tag)
            for n, w in enumerate((15, 11, 7)):
                block(px, py - (5 + n * 6) * u, w * u, 6 * u, SNOW if k == "taiga" and n == 2 else leaf, tag)
        elif k == "mesa" and roll < .08:
            block(px, py, 5 * u, 17 * u, (62, 130, 70), tag)
        elif k == "hollow" and roll < .13:
            big = rng.choice((1, 1, 2))
            block(px, py, 4 * u * big, 9 * u * big, (222, 212, 196), tag)
            block(px, py - 9 * u * big, 14 * u * big, 5 * u * big,
                  rng.choice([(196, 112, 255), (68, 212, 216), (226, 140, 80)]), tag)
        elif k == "crownwatch" and roll < .32:
            block(px, py, 15 * u, 10 * u, (216, 200, 170), tag)
            block(px, py - 10 * u, 17 * u, 5 * u, rng.choice([RED, BLUE]), tag)
        elif k == "caldera" and roll < .12:
            block(px, py, 14 * u, 3 * u, LAVA, tag)
        elif k == "dwarven" and roll < .05:
            block(px, py, 9 * u, 7 * u, (132, 90, 54), tag)
        elif k == "fen" and roll < .18:
            block(px, py, 3 * u, 10 * u, (90, 78, 56), tag)
            block(px, py - 10 * u, 6 * u, 5 * u, GLOW_GOLD, tag)
        elif k == "badlands" and roll < .07:
            block(px, py, 7 * u, 8 * u, (232, 226, 210), tag)
        elif k == "cinderstead" and roll < .18:
            block(px, py, 10 * u, 9 * u, rng.choice([(96, 92, 88), GLOW_GREEN]), tag)
        elif k == "prairie" and roll < .07:
            block(px, py, 11 * u, 7 * u, (228, 196, 96), tag)

    # Crop to the island, then centre it in the output frame.
    bx0, by0, bx1, by1 = ImageChops.difference(image, Image.new("RGB", size, BACKGROUND)).getbbox()
    scale = min((OUT_W - 48) / (bx1 - bx0), (OUT_H - 48) / (by1 - by0))
    fitted = (round((bx1 - bx0) * scale), round((by1 - by0) * scale))
    ox, oy = (OUT_W - fitted[0]) // 2, (OUT_H - fitted[1]) // 2
    out = Image.new("RGB", (OUT_W, OUT_H), BACKGROUND)
    out.paste(image.crop((bx0, by0, bx1, by1)).resize(fitted, Image.LANCZOS), (ox, oy))
    owners = Image.new("L", (OUT_W, OUT_H), 0)
    owners.paste(owner.crop((bx0, by0, bx1, by1)).resize(fitted, Image.NEAREST), (ox, oy))

    cells = np.asarray(owners)[MASK_CELL // 2::MASK_CELL, MASK_CELL // 2::MASK_CELL]
    regions = {}
    for index, biome in enumerate(ids):
        x, y = BIOME_CENTERS[biome]
        x, y = x * PLAN_W / 100, y * PLAN_H / 100
        px, py = iso(x / STEP - .5, y / STEP - .5, float(height[int(y), int(x)]))
        nudge_x, nudge_y = LABEL_NUDGE.get(biome, (0, 0))
        regions[biome] = {
            "x": round(((px - bx0) * scale + ox) / OUT_W * 100 + nudge_x, 2),
            "y": round(((py - by0) * scale + oy - 20) / OUT_H * 100 + nudge_y, 2),
            "path": _outline(cells == index + 1),
        }
    return out, regions


def _outline(mask):
    """SVG path covering ``mask`` as one rectangle per horizontal run, in output pixels."""
    parts = []
    for row, line in enumerate(mask):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], line.view(np.int8), [0]))))
        for start, end in zip(edges[::2], edges[1::2]):
            width = int(end - start) * MASK_CELL
            parts.append(f"M{int(start) * MASK_CELL} {row * MASK_CELL}h{width}v{MASK_CELL}h-{width}z")
    return "".join(parts)


def main():
    image, regions = render()
    image.save(ROOT / "wiki" / "world-map.jpg", quality=88, optimize=True, progressive=True)
    data = json.dumps({"width": OUT_W, "height": OUT_H, "regions": regions}, separators=(",", ":"))
    (ROOT / "wiki" / "world-map-regions.js").write_text(
        "// Generated by tools/render_world_map.py - do not edit by hand.\n"
        f"export const WORLD_MAP = {data};\n",
        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
