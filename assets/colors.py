"""Model-paint color palette enum and nearest-paint matcher for mesa-adventure.

Provides hobby/miniature-paint names (e.g. ``PaintColor.CRIMSON_RED``,
``PaintColor.VIRIDIAN_GREEN``) so monsters, biomes, and the Explorer's Guide
share a friendly, memorable color vocabulary.
"""
from __future__ import annotations

from enum import Enum
from typing import Iterable


class PaintColor(Enum):
    """Curated model-paint colors: ``(display_name, (r, g, b))`` in 0..255."""

    # Reds & Corals
    CRIMSON_RED = ("Crimson Red", (206, 44, 42))
    SCARLET_VERMILION = ("Scarlet Vermilion", (228, 78, 58))
    BLOODSTONE_MAROON = ("Bloodstone Maroon", (148, 30, 32))
    CORAL_ROSE = ("Coral Rose", (246, 114, 128))
    OXBLOOD_UMBER = ("Oxblood Umber", (68, 22, 24))

    # Oranges, Terracottas & Browns
    MAGMA_ORANGE = ("Magma Orange", (248, 92, 28))
    AMBER_FLAME = ("Amber Flame", (246, 152, 42))
    MESA_TERRACOTTA = ("Mesa Terracotta", (224, 134, 78))
    RUST_SIENNA = ("Rust Sienna", (168, 76, 52))
    COPPER_OCHRE = ("Copper Ochre", (198, 134, 74))
    CHESTNUT_BARK = ("Chestnut Bark", (122, 64, 30))
    BAY_BROWN = ("Bay Brown", (118, 68, 38))
    DARK_CHESTNUT = ("Dark Chestnut", (84, 46, 26))
    BUCKSKIN_TAN = ("Buckskin Tan", (176, 132, 84))
    TIMBER_UMBER = ("Timber Umber", (138, 96, 64))
    RAW_WALNUT = ("Raw Walnut", (64, 44, 32))
    ESPRESSO_PELT = ("Espresso Pelt", (44, 26, 16))
    PEACH_PARCHMENT = ("Peach Parchment", (232, 184, 148))

    # Yellows & Golds
    SUNBURST_GOLD = ("Sunburst Gold", (250, 206, 66))
    CITRINE_YELLOW = ("Citrine Yellow", (252, 224, 88))
    LANTERN_GLOW = ("Lantern Glow", (255, 228, 118))
    PALE_SULFUR = ("Pale Sulfur", (255, 248, 186))
    HARVEST_OCHRE = ("Harvest Ochre", (240, 182, 70))
    PRAIRIE_GOLD = ("Prairie Gold", (196, 184, 86))
    SANDSTONE_BUFF = ("Sandstone Buff", (232, 212, 154))
    DRIFTWOOD_TAN = ("Driftwood Tan", (196, 174, 140))

    # Greens & Teals
    LIME_MOSS = ("Lime Moss", (182, 224, 134))
    MEADOW_CHARTREUSE = ("Meadow Chartreuse", (132, 192, 86))
    EMERALD_GREEN = ("Emerald Green", (72, 184, 108))
    VIRIDIAN_GREEN = ("Viridian Green", (54, 146, 80))
    PINE_NEEDLE = ("Pine Needle", (52, 128, 62))
    DEEP_CYPRESS = ("Deep Cypress", (32, 114, 86))
    BOG_OLIVE = ("Bog Olive", (68, 76, 56))
    VERDIGRIS_TEAL = ("Verdigris Teal", (72, 124, 110))
    MIST_TEAL = ("Mist Teal", (68, 112, 118))

    # Cyans & Blues
    AETHER_CYAN = ("Aether Cyan", (74, 242, 232))
    ICE_WISP = ("Ice Wisp", (222, 255, 252))
    TURQUOISE_SURF = ("Turquoise Surf", (62, 194, 214))
    GLACIER_BLUE = ("Glacier Blue", (96, 212, 242))
    CADET_SLATE = ("Cadet Slate", (98, 148, 168))
    STORM_COBALT = ("Storm Cobalt", (68, 86, 114))
    DEEP_FJORD = ("Deep Fjord", (34, 88, 104))

    # Purples & Magentas
    ARCANE_VIOLET = ("Arcane Violet", (196, 112, 255))
    MYCELIUM_LILAC = ("Mycelium Lilac", (176, 118, 228))
    AMETHYST_DUSK = ("Amethyst Dusk", (132, 68, 194))
    TWILIGHT_PLUM = ("Twilight Plum", (96, 78, 128))

    # Whites, Bones, Greys & Blacks
    FROST_WHITE = ("Frost White", (242, 246, 252))
    GLACIAL_SNOW = ("Glacial Snow", (228, 236, 244))
    BONE_IVORY = ("Bone Ivory", (238, 234, 220))
    AGED_PARCHMENT = ("Aged Parchment", (206, 200, 184))
    WARM_ASH = ("Warm Ash", (176, 170, 156))
    SILVER_PEWTER = ("Silver Pewter", (170, 182, 198))
    IRON_SLATE = ("Iron Slate", (114, 126, 144))
    GRANITE_GREY = ("Granite Grey", (86, 102, 116))
    CHARCOAL_BASALT = ("Charcoal Basalt", (52, 54, 64))
    ONYX_GREY = ("Onyx Grey", (40, 42, 48))
    SOOT_BLACK = ("Soot Black", (30, 26, 26))
    OBSIDIAN_BLACK = ("Obsidian Black", (22, 22, 26))
    JET_BLACK = ("Jet Black", (12, 12, 14))

    @property
    def display_name(self) -> str:
        return self.value[0]

    @property
    def rgb(self) -> tuple[int, int, int]:
        return self.value[1]

    @property
    def hex(self) -> str:
        r, g, b = self.value[1]
        return f"#{r:02x}{g:02x}{b:02x}"


def _redmean_dist_sq(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    """Perceptually weighted RGB distance squared (low-cost redmean approximation)."""
    rmean = (c1[0] + c2[0]) * 0.5
    dr = c1[0] - c2[0]
    dg = c1[1] - c2[1]
    db = c1[2] - c2[2]
    return (2.0 + rmean / 256.0) * dr * dr + 4.0 * dg * dg + (2.0 + (255.0 - rmean) / 256.0) * db * db


import functools


@functools.lru_cache(maxsize=4096)
def _nearest_paint_rgb255(target: tuple[int, int, int]) -> PaintColor:
    best = PaintColor.BONE_IVORY
    best_dist = float("inf")
    for paint in PaintColor:
        d = _redmean_dist_sq(target, paint.rgb)
        if d < best_dist:
            best_dist = d
            best = paint
    return best


def nearest_paint(rgb: Iterable[float]) -> PaintColor:
    """Return the closest ``PaintColor`` for an RGB triple (0..255 or 0..1)."""
    vals = list(rgb)[:3]
    if len(vals) < 3:
        return PaintColor.BONE_IVORY
    if max(vals) <= 1.0:
        target = (round(vals[0] * 255), round(vals[1] * 255), round(vals[2] * 255))
    else:
        target = (round(vals[0]), round(vals[1]), round(vals[2]))
    return _nearest_paint_rgb255(target)


def paint_swatch_dict(rgb: Iterable[float]) -> dict[str, object]:
    """Serialize an RGB swatch with its resolved ``PaintColor`` metadata."""
    vals = list(rgb)[:3]
    if max(vals) <= 1.0:
        r, g, b = round(vals[0] * 255), round(vals[1] * 255), round(vals[2] * 255)
    else:
        r, g, b = round(vals[0]), round(vals[1]), round(vals[2])
    paint = nearest_paint((r, g, b))
    return {
        "name": paint.display_name,
        "enum": paint.name,
        "rgb": [r, g, b],
    }
