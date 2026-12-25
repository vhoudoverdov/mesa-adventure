"""Procedural 2D item-icon variants (20 per shared family) for armor, staves, necklaces and charms.

Variant `v` (1..19; 0 is the legacy art drawn by `inventory_ui._build_item_icon`) selects:
  - silhouette = v % 5   (five distinct shapes per class/slot)
  - decoration = v // 5  (0..3 trim/emblem/plume options)
  - palette    = v       (20 per-class color schemes)
Every icon stays inside roughly +-0.034 of the slot center (slot square is 0.088).
"""
from __future__ import annotations

from ursina import Entity, color

# ---------------------------------------------------------------------------
# Palettes (20 each)
# ---------------------------------------------------------------------------
# (main, accent)
_CASTER_PAL = [
    ((88, 108, 178), (226, 188, 82)), ((112, 62, 166), (236, 206, 96)), ((150, 36, 56), (236, 196, 90)),
    ((38, 120, 96), (222, 200, 110)), ((236, 232, 244), (212, 170, 70)), ((34, 34, 52), (150, 110, 220)),
    ((32, 98, 150), (150, 226, 246)), ((196, 98, 44), (246, 214, 120)), ((70, 70, 140), (190, 190, 240)),
    ((168, 52, 132), (250, 200, 230)), ((60, 140, 150), (230, 236, 160)), ((122, 98, 56), (236, 214, 148)),
    ((24, 76, 60), (110, 230, 170)), ((206, 170, 214), (110, 70, 150)), ((76, 34, 92), (240, 120, 70)),
    ((190, 60, 60), (250, 244, 230)), ((56, 90, 60), (210, 190, 90)), ((244, 206, 84), (120, 52, 40)),
    ((100, 116, 140), (210, 224, 246)), ((20, 60, 110), (250, 230, 120)),
]
_LEATHER_PAL = [
    ((142, 92, 54), (206, 168, 86)), ((98, 62, 36), (190, 150, 78)), ((176, 124, 72), (96, 60, 34)),
    ((70, 48, 34), (170, 130, 70)), ((120, 98, 60), (196, 186, 110)), ((88, 104, 58), (190, 164, 84)),
    ((54, 74, 52), (176, 150, 80)), ((150, 70, 48), (222, 182, 108)), ((196, 160, 110), (110, 70, 40)),
    ((60, 60, 66), (180, 140, 76)), ((112, 76, 90), (214, 176, 110)), ((36, 40, 46), (170, 120, 60)),
    ((136, 112, 76), (84, 100, 60)), ((170, 90, 40), (60, 42, 30)), ((80, 90, 110), (200, 170, 100)),
    ((104, 54, 44), (214, 190, 140)), ((156, 136, 96), (70, 56, 40)), ((46, 82, 84), (200, 176, 96)),
    ((124, 60, 62), (232, 200, 130)), ((90, 70, 50), (150, 190, 110)),
]
_FIGHTER_PAL = [
    ((176, 188, 206), (222, 184, 76)), ((140, 150, 166), (200, 60, 54)), ((206, 212, 224), (60, 96, 176)),
    ((92, 98, 112), (214, 180, 80)), ((196, 140, 72), (240, 214, 120)), ((226, 192, 82), (150, 40, 44)),
    ((60, 66, 82), (176, 190, 214)), ((120, 136, 170), (236, 214, 130)), ((164, 108, 62), (214, 218, 226)),
    ((184, 60, 56), (232, 220, 190)), ((72, 110, 150), (226, 232, 240)), ((150, 160, 150), (64, 120, 80)),
    ((36, 38, 48), (200, 60, 70)), ((214, 220, 230), (110, 80, 150)), ((110, 90, 70), (210, 190, 140)),
    ((82, 126, 112), (230, 206, 110)), ((196, 200, 210), (40, 44, 58)), ((128, 112, 146), (236, 224, 150)),
    ((170, 150, 110), (70, 76, 90)), ((54, 80, 128), (240, 200, 90)),
]
# staff: (wood, accent metal, gem)
_STAFF_PAL = [
    ((92, 58, 36), (224, 182, 72), (84, 208, 255)), ((150, 106, 62), (198, 162, 74), (120, 240, 140)),
    ((60, 44, 40), (190, 190, 210), (200, 110, 255)), ((176, 134, 84), (226, 184, 72), (255, 120, 90)),
    ((70, 90, 56), (206, 176, 86), (255, 230, 110)), ((40, 40, 54), (160, 170, 200), (110, 150, 255)),
    ((124, 76, 44), (214, 120, 60), (255, 90, 60)), ((200, 190, 170), (150, 130, 90), (140, 230, 230)),
    ((104, 60, 80), (230, 190, 100), (255, 140, 200)), ((84, 70, 50), (120, 200, 160), (160, 255, 200)),
    ((188, 156, 110), (86, 120, 190), (140, 190, 255)), ((50, 62, 70), (210, 214, 224), (250, 250, 255)),
    ((142, 92, 52), (230, 70, 70), (255, 170, 80)), ((66, 52, 90), (236, 206, 110), (190, 150, 255)),
    ((110, 104, 66), (224, 224, 150), (200, 255, 120)), ((30, 36, 30), (210, 90, 90), (255, 70, 90)),
    ((166, 120, 76), (90, 170, 210), (90, 230, 255)), ((78, 48, 30), (180, 140, 60), (255, 200, 60)),
    ((210, 200, 186), (190, 150, 220), (230, 190, 255)), ((100, 80, 64), (80, 200, 120), (60, 255, 140)),
]
# trinket: (metal, body, gem)
_TRINKET_PAL = [
    ((236, 194, 78), (198, 62, 128), (68, 178, 224)), ((206, 214, 226), (60, 90, 170), (230, 70, 80)),
    ((190, 128, 66), (110, 60, 40), (120, 230, 140)), ((226, 154, 130), (130, 50, 90), (250, 240, 200)),
    ((70, 72, 86), (150, 150, 170), (190, 110, 255)), ((96, 170, 140), (40, 90, 80), (255, 220, 100)),
    ((236, 194, 78), (40, 110, 70), (255, 90, 90)), ((206, 214, 226), (90, 60, 130), (120, 220, 255)),
    ((226, 184, 70), (170, 60, 50), (240, 250, 255)), ((176, 150, 110), (90, 70, 50), (255, 160, 60)),
    ((220, 220, 232), (30, 60, 110), (110, 255, 200)), ((200, 140, 60), (120, 34, 44), (255, 230, 120)),
    ((86, 90, 110), (200, 200, 220), (255, 90, 160)), ((236, 200, 90), (220, 220, 210), (90, 150, 255)),
    ((180, 110, 70), (60, 100, 60), (230, 230, 120)), ((210, 220, 230), (150, 40, 110), (140, 255, 255)),
    ((232, 190, 84), (36, 36, 54), (255, 120, 60)), ((150, 160, 90), (210, 190, 110), (200, 90, 255)),
    ((226, 170, 100), (70, 120, 150), (255, 255, 170)), ((120, 130, 150), (170, 60, 60), (120, 255, 120)),
]


# mace: (haft, head, accent)
_MACE_PAL = [
    ((108, 70, 42), (176, 186, 202), (222, 184, 72)), ((78, 52, 36), (146, 156, 174), (210, 170, 68)),
    ((124, 78, 44), (196, 166, 92), (236, 204, 86)), ((88, 56, 36), (166, 176, 194), (110, 212, 255)),
    ((60, 46, 42), (214, 222, 236), (242, 206, 86)), ((116, 40, 46), (228, 192, 80), (124, 224, 255)),
    ((50, 74, 134), (218, 224, 238), (246, 216, 96)), ((96, 62, 38), (132, 140, 156), (234, 184, 72)),
    ((74, 52, 42), (198, 208, 224), (150, 226, 246)), ((54, 46, 86), (188, 212, 246), (122, 224, 255)),
    ((128, 82, 46), (118, 110, 100), (196, 140, 68)), ((86, 54, 34), (138, 92, 54), (176, 208, 172)),
    ((70, 74, 86), (178, 134, 76), (255, 170, 78)), ((56, 48, 76), (104, 92, 154), (196, 136, 255)),
    ((108, 44, 46), (224, 188, 76), (250, 234, 142)), ((116, 74, 42), (58, 60, 76), (236, 116, 74)),
    ((82, 54, 36), (150, 160, 178), (124, 216, 188)), ((44, 68, 128), (238, 200, 82), (248, 232, 134)),
    ((54, 62, 88), (158, 198, 238), (118, 234, 255)), ((142, 34, 48), (244, 206, 86), (248, 136, 170)),
]


def _shade(rgb: tuple[int, int, int], f: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * f))) for c in rgb)  # type: ignore[return-value]


def _dk(rgb):
    return _shade(rgb, 0.58)


def _lt(rgb):
    return tuple(min(255, int(c * 1.25 + 24)) for c in rgb)


_RECTS: list[tuple[float, float, float, float]] = []  # (cx, cy, half_w, half_h) extents in root space


def _record_extent(x, y, w, h, rot, base_rot, ox=0.0, is_circle: bool = False) -> None:
    """Record the axis-aligned extent (in icon root space) of a possibly rotated quad."""
    import math

    x = x + ox
    if is_circle:
        hw, hh = w * 0.5, h * 0.5
        if base_rot:
            b = math.radians(-base_rot)
            c, s = math.cos(b), math.sin(b)
            x, y = x * c - y * s, x * s + y * c
        _RECTS.append((x, y, hw, hh))
        return
    a = math.radians(rot)
    hw = abs(math.cos(a)) * w / 2 + abs(math.sin(a)) * h / 2
    hh = abs(math.sin(a)) * w / 2 + abs(math.cos(a)) * h / 2
    if base_rot:
        # Ursina rotation_z is clockwise-positive (so -45 deg rotates +45 deg CCW in screen XY).
        b = math.radians(-base_rot)
        c, s = math.cos(b), math.sin(b)
        x, y = x * c - y * s, x * s + y * c
        a2 = math.radians(rot + base_rot)
        hw = abs(math.cos(a2)) * w / 2 + abs(math.sin(a2)) * h / 2
        hh = abs(math.sin(a2)) * w / 2 + abs(math.cos(a2)) * h / 2
    _RECTS.append((x, y, hw, hh))


class _Pen:
    """Tiny helper to draw colored quads/circles on a fixed-bin UI layer."""

    def __init__(self, root: Entity, bin_base: int, base_rot: float = 0.0, ox: float = 0.0) -> None:
        self.ox = ox
        self.root = root
        self.bin_base = bin_base
        self.base_rot = base_rot

    def _put(self, model, x, y, w, h, rgb, layer, rot):
        _record_extent(x, y, w, h, rot, self.base_rot, self.ox, is_circle=(model == "circle"))
        ent = Entity(parent=self.root, model=model, position=(x, y), scale=(w, h), rotation_z=rot, color=color.rgb32(*rgb))
        ent.setBin("fixed", self.bin_base + layer)
        ent.setDepthTest(False)
        ent.setDepthWrite(False)
        return ent

    def r(self, x, y, w, h, rgb, layer=0, rot=0):
        return self._put("quad", x, y, w, h, rgb, layer, rot)

    def c(self, x, y, w, h, rgb, layer=0):
        return self._put("circle", x, y, w, h, rgb, layer, 0)


# ---------------------------------------------------------------------------
# Armor: head
# ---------------------------------------------------------------------------
def _deco_head(p: _Pen, deco: int, top: float, mid: float, w: float, a, l) -> None:
    if deco == 1:  # plume / feather
        p.r(0.004, top + 0.008, 0.006, 0.018, a, 3, -18)
        p.r(0.010, top + 0.003, 0.005, 0.013, l, 2, -38)
    elif deco == 2:  # forehead gem
        p.c(0.0, mid, 0.013, 0.013, a, 3)
        p.c(0.0, mid, 0.007, 0.007, l, 4)
    elif deco == 3:  # side trim stripes
        p.r(-w * 0.78, mid, 0.004, 0.026, a, 3)
        p.r(w * 0.78, mid, 0.004, 0.026, a, 3)
        p.r(0.0, mid + 0.015, 0.026, 0.004, a, 3)


def _head(p: _Pen, cls: str, sil: int, deco: int, m, a) -> None:
    """Draw a head-armour icon for the given class, silhouette and decoration."""
    d, l = _dk(m), _lt(m)
    top, mid, w = 0.030, 0.0, 0.044
    if cls == "caster":
        if sil == 0:  # hood
            p.r(0, 0.002, 0.044, 0.034, m, 0); p.c(0, 0.014, 0.042, 0.040, m, 0)
            p.r(0, -0.002, 0.022, 0.020, d, 1); p.r(0, -0.016, 0.050, 0.006, a, 2); top = 0.034
        elif sil == 1:  # wizard hat
            p.r(0, -0.014, 0.060, 0.008, m, 0)
            for i, (yy, ww) in enumerate(((-0.006, 0.040), (0.004, 0.030), (0.014, 0.020), (0.023, 0.010))):
                p.r(0.002 * i, yy, ww, 0.011, m, 0)
            p.r(0, -0.009, 0.040, 0.005, a, 1); top = 0.030; mid = -0.002; w = 0.030
        elif sil == 2:  # circlet with prongs
            p.r(0, 0.004, 0.040, 0.016, m, 0); p.r(0, -0.006, 0.050, 0.010, a, 1)
            for x, h in ((-0.018, 0.012), (0.0, 0.022), (0.018, 0.012)):
                p.r(x, 0.002 + h / 2, 0.007, h, a, 1)
            p.c(0, -0.006, 0.008, 0.008, l, 2); top = 0.028; mid = -0.006
        elif sil == 3:  # turban
            p.c(0, 0.004, 0.052, 0.046, m, 0)
            p.r(0, 0.008, 0.052, 0.005, d, 1, -16); p.r(0, 0.000, 0.052, 0.005, d, 1, -16)
            p.r(0, -0.014, 0.050, 0.008, a, 2); p.c(0, -0.014, 0.009, 0.009, l, 3); top = 0.028; mid = -0.014
        else:  # masked cowl
            p.r(0, 0.004, 0.046, 0.040, m, 0); p.c(0, 0.022, 0.040, 0.018, m, 0)
            p.r(0, -0.010, 0.040, 0.014, d, 1); p.r(0, 0.002, 0.030, 0.005, a, 2); top = 0.030; mid = 0.002
    elif cls == "leather":
        if sil == 0:  # cap
            p.c(0, 0.006, 0.044, 0.040, m, 0); p.r(0, -0.010, 0.052, 0.008, a, 1)
            p.r(0, 0.010, 0.003, 0.016, d, 1); top = 0.026
        elif sil == 1:  # pointed hood
            p.r(0, 0.0, 0.044, 0.030, m, 0); p.c(0, 0.014, 0.034, 0.030, m, 0)
            p.r(0.010, 0.030, 0.008, 0.012, m, 0, -25); p.r(0, -0.004, 0.022, 0.016, d, 1)
            p.r(0, -0.014, 0.046, 0.005, a, 2); top = 0.032
        elif sil == 2:  # skullcap with flaps
            p.c(0, 0.008, 0.044, 0.038, m, 0); p.r(0, -0.004, 0.048, 0.008, a, 1)
            p.r(-0.021, -0.014, 0.008, 0.016, m, 0); p.r(0.021, -0.014, 0.008, 0.016, m, 0)
            p.c(0, 0.010, 0.006, 0.006, a, 2); top = 0.027
        elif sil == 3:  # bandana
            p.r(0, 0.004, 0.046, 0.032, m, 0); p.c(0, 0.020, 0.040, 0.014, m, 0)
            p.r(0, -0.006, 0.048, 0.008, a, 1); p.c(0.026, -0.006, 0.010, 0.010, a, 2)
            p.r(0.030, -0.016, 0.005, 0.012, m, 0, 20); p.r(0.026, -0.016, 0.005, 0.012, d, 0, -10); top = 0.026
        else:  # ranger hat
            p.c(0, -0.006, 0.062, 0.016, m, 0); p.r(0, 0.008, 0.030, 0.022, m, 0); p.c(0, 0.018, 0.030, 0.014, m, 0)
            p.r(0, 0.000, 0.030, 0.005, a, 1); p.r(0.014, 0.014, 0.004, 0.022, l, 2, -25); top = 0.026; mid = 0.0; w = 0.030
    else:  # fighter
        if sil == 0:  # bascinet with visor slit
            p.c(0, 0.010, 0.046, 0.044, m, 0); p.r(0, -0.008, 0.046, 0.026, m, 0)
            p.r(0, 0.000, 0.032, 0.006, d, 1); p.r(0, -0.010, 0.020, 0.0035, d, 1); p.r(0, -0.016, 0.020, 0.0035, d, 1); top = 0.032
        elif sil == 1:  # spangenhelm
            p.r(0, 0.004, 0.040, 0.030, m, 0); p.r(0, 0.020, 0.026, 0.012, m, 0); p.r(0, 0.030, 0.008, 0.010, a, 1)
            p.r(0, 0.006, 0.046, 0.006, a, 1); p.r(0, -0.006, 0.007, 0.026, a, 2); top = 0.034
        elif sil == 2:  # horned
            p.r(0, 0.002, 0.040, 0.034, m, 0); p.c(0, 0.016, 0.040, 0.030, m, 0)
            p.r(-0.025, 0.014, 0.008, 0.026, l, 0, 20); p.r(0.025, 0.014, 0.008, 0.026, l, 0, -20)
            p.r(-0.031, 0.028, 0.006, 0.012, l, 0, 40); p.r(0.031, 0.028, 0.006, 0.012, l, 0, -40)
            p.r(0, -0.004, 0.026, 0.006, d, 1); top = 0.034
        elif sil == 3:  # great helm
            p.r(0, 0.002, 0.040, 0.052, m, 0); p.r(0, 0.026, 0.044, 0.005, a, 1)
            p.r(0, 0.006, 0.030, 0.005, d, 1); p.r(0, 0.000, 0.005, 0.026, d, 1); top = 0.030; w = 0.040
        else:  # kettle hat
            p.c(0, 0.008, 0.042, 0.040, m, 0); p.c(0, -0.004, 0.062, 0.014, l, 1)
            p.r(0, 0.004, 0.036, 0.004, a, 2); top = 0.028; mid = 0.010; w = 0.032
    _deco_head(p, deco, top, mid, w, a, l)


# ---------------------------------------------------------------------------
# Armor: chest
# ---------------------------------------------------------------------------
def _deco_chest(p: _Pen, deco: int, a, l) -> None:
    if deco == 1:  # belt + buckle
        p.r(0, -0.010, 0.042, 0.006, a, 3); p.r(0, -0.010, 0.008, 0.008, l, 4)
    elif deco == 2:  # emblem
        p.r(0, 0.006, 0.012, 0.012, a, 3, 45); p.r(0, 0.006, 0.006, 0.006, l, 4, 45)
    elif deco == 3:  # trim collar & cuffs
        p.r(0, 0.025, 0.022, 0.005, a, 3)
        p.r(-0.026, -0.002, 0.012, 0.004, a, 3); p.r(0.026, -0.002, 0.012, 0.004, a, 3)


def _chest(p: _Pen, cls: str, sil: int, deco: int, m, a) -> None:
    """Draw a chest-armour icon for the given class, silhouette and decoration."""
    d, l = _dk(m), _lt(m)
    if cls == "caster":
        if sil == 0:  # long robe
            p.r(0, 0.008, 0.034, 0.036, m, 0); p.r(0, -0.016, 0.040, 0.020, m, 0); p.r(0, -0.026, 0.046, 0.010, m, 0)
            p.r(-0.024, 0.006, 0.012, 0.030, m, 0, 8); p.r(0.024, 0.006, 0.012, 0.030, m, 0, -8)
            p.r(0, 0.020, 0.012, 0.012, d, 1, 45); p.r(0, -0.030, 0.046, 0.005, a, 1)
        elif sil == 1:  # tunic
            p.r(0, 0, 0.038, 0.050, m, 0); p.r(-0.026, 0.010, 0.014, 0.026, m, 0); p.r(0.026, 0.010, 0.014, 0.026, m, 0)
            p.r(0, -0.004, 0.040, 0.008, a, 1)
        elif sil == 2:  # mantle & cowl
            p.r(0, 0, 0.036, 0.050, m, 0); p.c(0, 0.014, 0.058, 0.032, l, 1); p.c(0, 0.020, 0.022, 0.014, a, 2)
        elif sil == 3:  # vestment with sash
            p.r(0, 0, 0.040, 0.052, m, 0); p.r(-0.027, 0.006, 0.012, 0.034, m, 0); p.r(0.027, 0.006, 0.012, 0.034, m, 0)
            p.r(0, 0, 0.012, 0.054, a, 1); p.r(0, 0.014, 0.030, 0.004, a, 1)
        else:  # shawl over robe
            p.r(0, -0.002, 0.044, 0.050, m, 0); p.r(-0.027, 0.002, 0.012, 0.030, m, 0, 8); p.r(0.027, 0.002, 0.012, 0.030, m, 0, -8)
            p.r(0, 0.014, 0.030, 0.030, l, 1, 45); p.c(0, 0.012, 0.008, 0.008, a, 2)
    elif cls == "leather":
        if sil == 0:  # laced jerkin
            p.r(0, 0, 0.038, 0.050, m, 0); p.r(-0.025, 0.014, 0.012, 0.018, m, 0); p.r(0.025, 0.014, 0.012, 0.018, m, 0)
            p.r(0, 0.004, 0.004, 0.036, d, 1)
            for yy in (0.016, 0.006, -0.004, -0.014):
                p.r(0, yy, 0.014, 0.0025, a, 2)
        elif sil == 1:  # vest with shoulder pads
            p.r(0, 0, 0.034, 0.050, m, 0); p.r(-0.020, 0.008, 0.008, 0.030, l, 0); p.r(0.020, 0.008, 0.008, 0.030, l, 0)
            p.c(-0.024, 0.020, 0.020, 0.016, a, 1); p.c(0.024, 0.020, 0.020, 0.016, a, 1)
        elif sil == 2:  # studded
            p.r(0, 0, 0.040, 0.050, m, 0); p.r(-0.026, 0.010, 0.012, 0.026, m, 0); p.r(0.026, 0.010, 0.012, 0.026, m, 0)
            for xx in (-0.011, 0.0, 0.011):
                for yy in (0.014, 0.002, -0.010):
                    p.c(xx, yy, 0.005, 0.005, a, 1)
        elif sil == 3:  # long coat
            p.r(0, 0.004, 0.038, 0.040, m, 0); p.r(0, -0.020, 0.044, 0.016, m, 0); p.r(0, -0.020, 0.004, 0.016, d, 1)
            p.r(-0.026, 0.006, 0.012, 0.032, m, 0); p.r(0.026, 0.006, 0.012, 0.032, m, 0)
            for yy in (0.014, 0.004, -0.006):
                p.c(0.006, yy, 0.005, 0.005, a, 2)
        else:  # crossed harness
            p.r(0, 0, 0.036, 0.050, l, 0); p.r(-0.024, 0.010, 0.012, 0.024, d, 0); p.r(0.024, 0.010, 0.012, 0.024, d, 0)
            p.r(0, 0.002, 0.058, 0.006, a, 1, 40); p.r(0, 0.002, 0.058, 0.006, a, 2, -40); p.c(0, 0.002, 0.010, 0.010, m, 3)
    else:  # fighter
        if sil == 0:  # breastplate
            p.r(0, 0, 0.040, 0.050, m, 0); p.c(-0.026, 0.018, 0.016, 0.016, m, 0); p.c(0.026, 0.018, 0.016, 0.016, m, 0)
            p.r(-0.008, 0.004, 0.008, 0.034, l, 1); p.r(0.004, 0, 0.003, 0.050, d, 1); p.r(0, -0.020, 0.040, 0.006, a, 2)
        elif sil == 1:  # big pauldrons
            p.r(0, -0.002, 0.034, 0.046, m, 0); p.c(-0.026, 0.016, 0.022, 0.022, m, 1); p.c(0.026, 0.016, 0.022, 0.022, m, 1)
            p.r(-0.026, 0.006, 0.022, 0.004, a, 2); p.r(0.026, 0.006, 0.022, 0.004, a, 2)
            p.r(-0.029, 0.029, 0.005, 0.008, a, 2); p.r(0.029, 0.029, 0.005, 0.008, a, 2)
        elif sil == 2:  # chainmail hauberk
            p.r(0, 0, 0.040, 0.052, m, 0); p.r(-0.026, 0.010, 0.012, 0.028, m, 0); p.r(0.026, 0.010, 0.012, 0.028, m, 0)
            for row, yy in enumerate((0.018, 0.010, 0.002, -0.006, -0.014, -0.022)):
                for xx in ((-0.012, 0.0, 0.012) if row % 2 == 0 else (-0.006, 0.006)):
                    p.c(xx, yy, 0.005, 0.005, d, 1)
            p.r(0, 0.026, 0.020, 0.005, a, 2)
        elif sil == 3:  # cuirass with tabard
            p.r(0, 0.002, 0.038, 0.048, m, 0); p.r(-0.025, 0.016, 0.014, 0.016, m, 0); p.r(0.025, 0.016, 0.014, 0.016, m, 0)
            p.r(0, -0.008, 0.022, 0.040, a, 1); p.r(0, -0.004, 0.004, 0.020, d, 2); p.r(0, 0.002, 0.014, 0.004, d, 2)
        else:  # brigandine
            p.r(0, 0, 0.040, 0.050, m, 0); p.r(-0.026, 0.016, 0.012, 0.016, m, 0); p.r(0.026, 0.016, 0.012, 0.016, m, 0)
            for yy in (0.014, 0.0, -0.014):
                p.r(0, yy, 0.040, 0.003, d, 1)
                p.c(-0.012, yy + 0.007, 0.004, 0.004, a, 2); p.c(0.012, yy + 0.007, 0.004, 0.004, a, 2)
            p.r(0, 0.026, 0.024, 0.005, a, 2)
    _deco_chest(p, deco, a, l)


# ---------------------------------------------------------------------------
# Armor: legs
# ---------------------------------------------------------------------------
def _deco_legs(p: _Pen, deco: int, a, l) -> None:
    if deco == 1:  # waist band
        p.r(0, 0.025, 0.046, 0.005, a, 3)
    elif deco == 2:  # knee gems
        for x in (-0.012, 0.012):
            p.c(x, -0.006, 0.009, 0.009, a, 3); p.c(x, -0.006, 0.004, 0.004, l, 4)
    elif deco == 3:  # side stripes
        p.r(-0.021, -0.004, 0.003, 0.042, a, 3); p.r(0.021, -0.004, 0.003, 0.042, a, 3)


def _legs(p: _Pen, cls: str, sil: int, deco: int, m, a) -> None:
    """Draw a leg-armour icon for the given class, silhouette and decoration."""
    d, l = _dk(m), _lt(m)
    if cls == "caster":
        if sil == 0:  # long skirt
            p.r(0, 0.022, 0.040, 0.010, a, 1); p.r(0, -0.004, 0.046, 0.040, m, 0); p.r(0, -0.027, 0.050, 0.005, a, 1)
            p.r(0, -0.010, 0.003, 0.030, d, 1)
        elif sil == 1:  # loose trousers
            p.r(0, 0.022, 0.042, 0.010, a, 1)
            for x in (-0.012, 0.012):
                p.r(x, -0.006, 0.020, 0.044, m, 0); p.r(x, -0.026, 0.020, 0.005, a, 1)
        elif sil == 2:  # trousers with hanging sash
            for x in (-0.010, 0.010):
                p.r(x, -0.006, 0.016, 0.044, m, 0)
            p.r(0, 0.022, 0.040, 0.008, a, 1); p.r(0.014, 0.004, 0.008, 0.032, a, 2, -6)
        elif sil == 3:  # leggings with boots
            for x in (-0.011, 0.011):
                p.r(x, 0.0, 0.016, 0.044, m, 0); p.r(x, -0.024, 0.020, 0.010, d, 1); p.r(x, -0.018, 0.020, 0.004, a, 2)
            p.r(0, 0.022, 0.040, 0.008, a, 1)
        else:  # split tabard over legs
            for x in (-0.012, 0.012):
                p.r(x, -0.006, 0.017, 0.042, d, 0)
            p.r(0, -0.002, 0.022, 0.046, m, 1); p.r(0, -0.002, 0.004, 0.046, a, 2); p.r(0, 0.022, 0.040, 0.008, a, 1)
    elif cls == "leather":
        if sil == 0:  # pants
            p.r(0, 0.020, 0.044, 0.012, a, 1)
            for x in (-0.012, 0.012):
                p.r(x, -0.006, 0.017, 0.042, m, 0)
            p.r(0, -0.010, 0.003, 0.030, d, 1)
        elif sil == 1:  # chaps with straps
            for x in (-0.012, 0.012):
                p.r(x, -0.006, 0.018, 0.042, m, 0); p.r(x, 0.004, 0.020, 0.004, a, 1); p.r(x, -0.012, 0.020, 0.004, a, 1)
            p.r(0, 0.022, 0.044, 0.008, d, 1)
        elif sil == 2:  # shorts + boots
            for x in (-0.012, 0.012):
                p.r(x, 0.008, 0.018, 0.020, m, 0); p.r(x, -0.012, 0.011, 0.020, l, 0); p.r(x, -0.022, 0.018, 0.014, d, 1)
            p.r(0, 0.020, 0.044, 0.006, a, 1)
        elif sil == 3:  # wrapped legs
            for x in (-0.012, 0.012):
                p.r(x, -0.004, 0.016, 0.046, m, 0)
                for yy in (-0.006, -0.014, -0.022):
                    p.r(x, yy, 0.019, 0.005, a, 1)
            p.r(0, 0.022, 0.042, 0.008, d, 1)
        else:  # kilt + straps
            p.r(0, 0.008, 0.044, 0.028, m, 0)
            for x in (-0.012, 0.0, 0.012):
                p.r(x, 0.006, 0.003, 0.026, d, 1)
            for x in (-0.010, 0.010):
                p.r(x, -0.016, 0.012, 0.020, l, 0); p.r(x, -0.014, 0.014, 0.004, a, 1)
            p.r(0, 0.022, 0.046, 0.006, a, 1)
    else:  # fighter
        if sil == 0:  # plate greaves
            p.r(0, 0.022, 0.044, 0.012, a, 1)
            for x in (-0.012, 0.012):
                p.r(x, -0.006, 0.018, 0.042, m, 0); p.r(x - 0.004, -0.004, 0.004, 0.034, l, 1); p.c(x, -0.002, 0.014, 0.014, a, 2)
        elif sil == 1:  # chain leggings
            for x in (-0.012, 0.012):
                p.r(x, -0.004, 0.018, 0.046, m, 0)
                for yy in (0.012, 0.002, -0.008, -0.018):
                    p.c(x - 0.003, yy, 0.004, 0.004, d, 1); p.c(x + 0.003, yy - 0.004, 0.004, 0.004, d, 1)
            p.r(0, 0.024, 0.044, 0.008, a, 1)
        elif sil == 2:  # tassets + legs
            for x in (-0.012, 0.012):
                p.r(x, -0.012, 0.016, 0.036, m, 0)
            for i, yy in enumerate((0.024, 0.016, 0.008)):
                p.r(0, yy, 0.046 - 0.002 * i, 0.009, m if i % 2 == 0 else l, 1 + i % 2)
            p.r(0, 0.008, 0.046, 0.002, d, 3)
        elif sil == 3:  # poleyns + sabatons
            for x in (-0.012, 0.012):
                p.r(x, 0.0, 0.016, 0.044, m, 0); p.c(x, 0.002, 0.014, 0.014, a, 1); p.c(x, 0.002, 0.006, 0.006, l, 2)
                p.r(x, -0.025, 0.020, 0.008, d, 1)
            p.r(0, 0.024, 0.042, 0.008, a, 1)
        else:  # cuisses + hanging cloth
            for x in (-0.013, 0.013):
                p.r(x, -0.006, 0.016, 0.042, m, 0)
            p.r(0, 0.0, 0.016, 0.044, a, 1); p.r(0, 0.022, 0.044, 0.008, d, 2); p.r(0, -0.020, 0.016, 0.004, d, 2)
    _deco_legs(p, deco, a, l)


# ---------------------------------------------------------------------------
# Armor: hands (gloves / mitts / gauntlets) - primitive quads tinted by the item's own RGB pair
# ---------------------------------------------------------------------------
_FINGER_LEN = (0.018, 0.024, 0.025, 0.020)


def _glove(p: _Pen, x: float, s: float, m, a, l, *, fingers: int = 4, mitten: bool = False,
           cuff_h: float = 0.012, cuff_w: float = 0.034, stubs: bool = False) -> None:
    """One glove silhouette centred on `x` (scale `s`): palm + fingers/mitten cap + thumb + cuff."""
    p.r(x, -0.004 * s, 0.030 * s, 0.028 * s, m, 0)
    if mitten:
        p.c(x, 0.016 * s, 0.032 * s, 0.030 * s, m, 0)
    else:
        for i in range(fingers):
            fx = x + (i - (fingers - 1) / 2.0) * 0.0073 * s
            ln = (0.010 if stubs else _FINGER_LEN[i % 4]) * s
            p.r(fx, 0.010 * s + ln / 2.0, 0.0068 * s, ln, m if i % 2 == 0 else l, 0)
    p.r(x - 0.0190 * s, 0.002 * s, 0.010 * s, 0.020 * s, m, 0, 28)
    p.r(x, -0.0245 * s, cuff_w * s, cuff_h * s, a, 1)


def _hands(p: _Pen, cls: str, sil: int, deco: int, m, a) -> None:
    d, l = _dk(m), _lt(m)
    if cls == "caster":
        if sil == 0:  # twin soft mittens
            _glove(p, -0.016, 0.78, m, a, l, mitten=True); _glove(p, 0.017, 0.78, m, a, l, mitten=True)
        elif sil == 1:  # long silk gloves with flared cuff
            _glove(p, 0.0, 1.0, m, a, l, cuff_h=0.022, cuff_w=0.040); p.r(0, -0.0365, 0.046, 0.005, a, 2)
        elif sil == 2:  # fingerless wraps
            _glove(p, 0.0, 1.0, m, a, l, stubs=True)
            for yy in (-0.012, -0.002):
                p.r(0, yy, 0.032, 0.004, a, 2)
        elif sil == 3:  # big embroidered mitten
            _glove(p, 0.0, 1.05, m, a, l, mitten=True); p.c(0, 0.004, 0.010, 0.010, a, 2)
        else:  # pair of slim gloves
            _glove(p, -0.014, 0.80, m, a, l); _glove(p, 0.016, 0.80, m, a, l, cuff_h=0.016)
    elif cls == "leather":
        if sil == 0:  # five-finger work glove
            _glove(p, 0.0, 1.0, m, a, l, fingers=4)
        elif sil == 1:  # fingerless with strap
            _glove(p, 0.0, 1.0, m, a, l, stubs=True); p.r(0, -0.004, 0.032, 0.005, d, 2)
        elif sil == 2:  # long flared gauntlet cuff
            _glove(p, 0.0, 0.95, m, a, l, cuff_h=0.020, cuff_w=0.046); p.r(0, -0.030, 0.050, 0.005, d, 2)
        elif sil == 3:  # pair of gloves
            _glove(p, -0.015, 0.80, m, a, l); _glove(p, 0.017, 0.80, m, a, l)
        else:  # studded glove
            _glove(p, 0.0, 1.0, m, a, l)
            for sx in (-0.008, 0.0, 0.008):
                p.c(sx, -0.004, 0.005, 0.005, a, 3)
    else:  # fighter
        if sil == 0:  # mail mitt
            _glove(p, 0.0, 1.0, m, a, l, mitten=True)
            for yy in (0.022, 0.012, 0.002):
                p.c(-0.006, yy, 0.004, 0.004, d, 3); p.c(0.006, yy - 0.004, 0.004, 0.004, d, 3)
        elif sil == 1:  # plate gauntlet with finger lames
            _glove(p, 0.0, 1.0, m, a, l, cuff_h=0.016)
            for yy in (0.012, 0.022):
                p.r(0, yy, 0.032, 0.002, d, 3)
        elif sil == 2:  # big flared steel cuff
            _glove(p, 0.0, 0.95, m, a, l, mitten=True, cuff_h=0.024, cuff_w=0.048)
            p.r(0, -0.0125, 0.050, 0.004, l, 3)
        elif sil == 3:  # knuckle spikes
            _glove(p, 0.0, 1.0, m, a, l)
            for sx in (-0.011, 0.0, 0.011):
                p.r(sx, 0.036, 0.004, 0.008, a, 3)
        else:  # pair of lobster-plate gauntlets
            _glove(p, -0.015, 0.80, m, a, l, cuff_h=0.014); _glove(p, 0.017, 0.80, m, a, l, cuff_h=0.014)
    if deco == 1:  # bright cuff stripe
        p.r(0, -0.0245, 0.030, 0.003, l, 3)
    elif deco == 2:  # gem on the back of the hand
        p.c(0, -0.002, 0.008, 0.008, a, 4); p.c(0, -0.002, 0.004, 0.004, l, 5)
    elif deco == 3:  # trim rivets on the cuff
        for sx in (-0.012, 0.0, 0.012):
            p.c(sx, -0.0245, 0.004, 0.004, d, 3)


# ---------------------------------------------------------------------------
# Armor: feet (slippers / boots / sabatons) - side-on boot built from quads
# ---------------------------------------------------------------------------
def _boot(p: _Pen, shaft_h: float, m, a, d, l, *, toe: float = 0.0, cuff: bool = True) -> None:
    """Side-on boot facing +x: sole, foot, rounded toe cap, heel and an optional shaft with an accent cuff."""
    p.r(0.006, -0.020, 0.050, 0.016, m, 0)
    p.c(0.031 + toe * 0.5, -0.020, 0.016 + toe, 0.016, m, 0)
    p.r(0.006, -0.0295, 0.054, 0.004, a, 1)
    p.r(-0.014, -0.0305, 0.012, 0.006, d, 1)
    if shaft_h > 0.0:
        p.r(-0.008, -0.012 + shaft_h / 2.0, 0.022, shaft_h, m, 0)
        if cuff:
            p.r(-0.008, -0.012 + shaft_h, 0.026, 0.006, a, 1)


def _feet(p: _Pen, cls: str, sil: int, deco: int, m, a) -> None:
    d, l = _dk(m), _lt(m)
    top = 0.012
    if cls == "caster":
        if sil == 0:  # slipper with curled toe
            _boot(p, 0.008, m, a, d, l); p.r(0.040, -0.011, 0.006, 0.012, a, 2)
        elif sil == 1:  # sandal with crossed straps
            p.r(0.006, -0.027, 0.054, 0.006, d, 0)
            for sx in (-0.004, 0.008, 0.020):
                p.r(sx, -0.019, 0.005, 0.016, a, 1)
            p.r(-0.014, -0.010, 0.010, 0.016, m, 0); top = 0.006
        elif sil == 2:  # soft ankle shoe
            _boot(p, 0.016, m, a, d, l)
        elif sil == 3:  # felt boot with fold-down
            _boot(p, 0.032, m, a, d, l, cuff=False); p.r(-0.008, 0.014, 0.028, 0.008, l, 1); top = 0.024
        else:  # long poulaine toe
            _boot(p, 0.014, m, a, d, l, toe=0.016); p.r(0.056, -0.019, 0.012, 0.007, m, 0); top = 0.008
    elif cls == "leather":
        if sil == 0:  # ankle boot
            _boot(p, 0.020, m, a, d, l)
        elif sil == 1:  # tall riding boot
            _boot(p, 0.042, m, a, d, l); p.r(-0.008, 0.002, 0.024, 0.004, d, 2); top = 0.032
        elif sil == 2:  # laced boot
            _boot(p, 0.030, m, a, d, l)
            for yy in (-0.004, 0.004, 0.012):
                p.r(-0.002, yy, 0.008, 0.002, a, 3)
            top = 0.024
        elif sil == 3:  # moccasin with fur trim
            _boot(p, 0.012, m, a, d, l, cuff=False); p.r(-0.008, 0.001, 0.026, 0.006, l, 1)
        else:  # buckled strap boot
            _boot(p, 0.030, m, a, d, l); p.r(-0.008, 0.002, 0.024, 0.005, d, 2); p.c(-0.008, 0.002, 0.007, 0.007, a, 3)
            top = 0.024
    else:  # fighter
        if sil == 0:  # segmented sabaton
            p.r(-0.014, -0.0305, 0.012, 0.006, d, 1); p.r(0.006, -0.0295, 0.054, 0.004, a, 1)
            for i in range(5):
                p.r(-0.012 + i * 0.0105, -0.020, 0.0095, 0.016 + (0.004 if i < 2 else 0.0), m if i % 2 == 0 else l, 0)
            p.c(0.040, -0.020, 0.014, 0.014, m, 0); top = 0.002
        elif sil == 1:  # mail boot-hose
            _boot(p, 0.030, m, a, d, l)
            for yy in (-0.006, 0.002, 0.010):
                p.c(-0.012, yy, 0.004, 0.004, d, 3); p.c(-0.004, yy - 0.003, 0.004, 0.004, d, 3)
            top = 0.024
        elif sil == 2:  # tall plated boot with bands
            _boot(p, 0.042, m, a, d, l); p.r(-0.008, 0.000, 0.024, 0.004, a, 2); p.r(-0.008, 0.012, 0.024, 0.004, a, 2); top = 0.032
        elif sil == 3:  # pointed spiked sabaton
            _boot(p, 0.020, m, a, d, l); p.r(0.044, -0.020, 0.016, 0.006, a, 2); p.r(0.052, -0.020, 0.008, 0.003, a, 2)
        else:  # hobnailed heavy boot
            _boot(p, 0.026, m, a, d, l)
            for sx in (-0.012, -0.004, 0.004, 0.012, 0.020):
                p.c(sx, -0.0300, 0.004, 0.004, d, 3)
            top = 0.020
    if deco == 1:  # bright bands
        p.r(0.006, -0.0255, 0.050, 0.003, l, 3)
    elif deco == 2:  # gem on the instep
        p.c(0.014, -0.019, 0.007, 0.007, a, 4); p.c(0.014, -0.019, 0.003, 0.003, l, 5)
    elif deco == 3:  # side buckle
        p.r(-0.006, -0.018, 0.012, 0.004, d, 3); p.r(0.004, -0.018, 0.004, 0.008, a, 4)


# ---------------------------------------------------------------------------
# Staves (drawn along local +x then rotated -45 degrees like the legacy art)
# ---------------------------------------------------------------------------
_STAFF_LEN = 0.066   # shaft length of staves, distaffs, divining rods and blasting rods
_WAND_LEN = 0.036    # wands are distinctly shorter


def _staff(root: Entity, bin_base: int, v: int, shaft_len: float = _STAFF_LEN) -> None:
    wood, metal, gem = _STAFF_PAL[v % 20]
    sil, deco = v % 5, v // 5
    holder = Entity(parent=root, rotation_z=-45)
    # Shaft spans x in [-0.035, -0.035 + shaft_len]; the head sits at the far end (staff: tip at x ~ 0.031).
    x_end = -0.035 + shaft_len
    k = shaft_len / _STAFF_LEN
    tip_dx = x_end - 0.031
    p = _Pen(holder, bin_base, base_rot=-45)
    p.r(-0.035 + shaft_len / 2, 0, shaft_len, 0.0085, wood, 0)
    p.r(-0.035 + shaft_len / 2 + 0.002, 0.0022, shaft_len - 0.006, 0.0025, _lt(wood), 1)
    p.r(-0.032, 0, 0.006, 0.0095, metal, 2)
    if deco == 1:
        for x in (-0.012, -0.006, 0.0):
            p.r(x * k - (0.0 if k == 1 else 0.004), 0, 0.0035, 0.0105, _dk(wood), 2)
    elif deco == 2:
        p.r(x_end - 0.009, 0, 0.007, 0.0105, metal, 2)
        if k == 1:
            p.r(-0.014, 0, 0.012, 0.0105, metal, 2)
    elif deco == 3:
        p.c(-0.012 * k - (0.0 if k == 1 else 0.008), 0, 0.007, 0.007, gem, 2); p.c(x_end - 0.023, 0, 0.007, 0.007, gem, 2)
    tip = Entity(parent=holder, x=tip_dx)
    p = _Pen(tip, bin_base, base_rot=-45, ox=tip_dx)
    if sil == 0:  # claw-held orb
        p.r(0.030, 0, 0.008, 0.007, metal, 2)
        p.r(0.036, 0.008, 0.010, 0.003, metal, 2); p.r(0.036, -0.008, 0.010, 0.003, metal, 2)
        p.c(0.039, 0, 0.016, 0.016, gem, 3); p.c(0.040, 0.002, 0.006, 0.006, _lt(gem), 4)
    elif sil == 1:  # open ring
        p.r(0.030, 0, 0.008, 0.007, metal, 2)
        p.r(0.038, 0.009, 0.014, 0.004, metal, 2); p.r(0.038, -0.009, 0.014, 0.004, metal, 2)
        p.r(0.045, 0.0, 0.004, 0.018, metal, 2)
        p.c(0.038, 0, 0.009, 0.009, gem, 3)
    elif sil == 2:  # forked prongs
        p.r(0.032, 0, 0.012, 0.005, metal, 2)
        p.r(0.041, 0.007, 0.016, 0.0035, metal, 2); p.r(0.041, -0.007, 0.016, 0.0035, metal, 2)
        p.r(0.041, 0, 0.016, 0.0035, wood, 2); p.c(0.044, 0, 0.007, 0.007, gem, 3)
    elif sil == 3:  # crystal diamond
        p.r(0.030, 0, 0.007, 0.011, metal, 2)
        p.r(0.040, 0, 0.016, 0.016, gem, 3, 45); p.r(0.040, 0, 0.008, 0.008, _lt(gem), 4, 45)
    else:  # round head with dark core
        p.c(0.038, 0, 0.022, 0.022, metal, 2); p.c(0.038, 0, 0.014, 0.014, gem, 3); p.c(0.038, 0, 0.006, 0.006, _dk(gem), 4)

# ---------------------------------------------------------------------------
# Maces (drawn along local +x then rotated -45 degrees; 5 silhouettes x 4 decos x 20 palettes)
# ---------------------------------------------------------------------------
_MACE_SIL_BY_KEY = {
    "mace_flanged": 0,
    "mace_knobbed": 1,
    "mace_hammer": 2,
    "mace_ceremonial": 3,
    "mace_chained": 4,
}


def _mace(root: Entity, bin_base: int, base_key: str, v: int) -> None:
    haft, head, accent = _MACE_PAL[v % 20]
    sil = _MACE_SIL_BY_KEY.get(base_key, v % 5)
    deco = (v // 5) % 4
    holder = Entity(parent=root, rotation_z=-45)
    p = _Pen(holder, bin_base, base_rot=-45)
    # Sturdy bludgeon haft + pommel cap + neck collar
    p.r(-0.008, 0, 0.052, 0.0095, haft, 0)
    p.r(-0.008, 0.0024, 0.046, 0.0026, _lt(haft), 1)
    p.r(-0.034, 0, 0.008, 0.0125, accent, 2)
    p.r(0.017, 0, 0.008, 0.0135, accent, 2)
    if deco == 1:  # banded grip wraps
        for x in (-0.022, -0.014, -0.006):
            p.r(x, 0, 0.0035, 0.0115, _dk(haft), 2)
    elif deco == 2:  # studded shaft collar
        p.r(-0.014, 0, 0.007, 0.012, accent, 2)
        p.c(0.005, 0, 0.0065, 0.0065, _lt(accent), 3)
    elif deco == 3:  # pommel gem & mid-ring
        p.c(-0.036, 0, 0.0075, 0.0075, _lt(accent), 3)
        p.r(0.004, 0, 0.005, 0.012, accent, 2)

    if sil == 0:  # flanged (Undead Cleric style)
        p.r(0.029, 0, 0.020, 0.018, head, 2)
        p.r(0.029, 0, 0.014, 0.032, _lt(head), 3)
        p.r(0.029, 0, 0.024, 0.006, _dk(head), 3)
        p.r(0.041, 0, 0.009, 0.009, accent, 4, 45)
    elif sil == 1:  # knobbed / morning star orb
        p.c(0.030, 0, 0.026, 0.026, head, 2)
        p.c(0.031, 0.003, 0.010, 0.010, _lt(head), 3)
        for dx, dy in ((0.014, 0.0), (0.0, 0.014), (0.0, -0.014), (0.010, 0.010), (0.010, -0.010)):
            p.r(0.030 + dx, dy, 0.006, 0.006, accent, 3, 45)
    elif sil == 2:  # war hammer / two-handed maul
        p.r(0.028, 0, 0.018, 0.016, _dk(head), 2)
        p.r(0.028, 0.013, 0.016, 0.016, head, 3)
        p.r(0.028, 0.020, 0.018, 0.005, _lt(head), 4)
        p.r(0.028, -0.014, 0.008, 0.018, head, 3, 18)
        p.r(0.040, 0, 0.008, 0.006, accent, 3)
    elif sil == 3:  # ceremonial / ecclesiastical / parliamentary
        p.r(0.026, 0, 0.014, 0.024, head, 2)
        p.r(0.034, 0, 0.012, 0.028, _lt(head), 3)
        p.r(0.034, 0, 0.005, 0.030, accent, 4)
        p.c(0.042, 0, 0.011, 0.011, accent, 4)
    else:  # chained / bardoukion / meteor hammer
        p.r(0.023, 0, 0.012, 0.007, _dk(head), 2)
        p.c(0.035, 0, 0.022, 0.022, head, 3)
        p.r(0.035, 0, 0.024, 0.005, accent, 4)
        p.r(0.035, 0, 0.005, 0.024, accent, 4)
        p.c(0.036, 0.003, 0.007, 0.007, _lt(head), 5)


# ---------------------------------------------------------------------------
# Trinkets
# ---------------------------------------------------------------------------
def _necklace(root: Entity, bin_base: int, v: int) -> None:
    metal, body, gem = _TRINKET_PAL[v % 20]
    sil, deco = v % 5, v // 5
    p = _Pen(root, bin_base)
    p.r(0, 0.016, 0.036, 0.006, metal, 0); p.r(-0.016, 0.004, 0.006, 0.026, metal, 0); p.r(0.016, 0.004, 0.006, 0.026, metal, 0)
    if deco == 1:
        for x in (-0.012, 0.0, 0.012):
            p.c(x, 0.016, 0.007, 0.007, _lt(metal), 1)
    elif deco == 2:
        p.c(0, 0.020, 0.010, 0.010, _lt(metal), 1)
    elif deco == 3:
        p.c(-0.016, 0.0, 0.008, 0.008, gem, 1); p.c(0.016, 0.0, 0.008, 0.008, gem, 1)
    y = -0.014
    if sil == 0:
        p.r(0, y, 0.024, 0.024, metal, 1, 45); p.r(0, y, 0.014, 0.014, gem, 2, 45)
    elif sil == 1:
        p.r(0, y + 0.010, 0.010, 0.010, metal, 1, 45); p.c(0, y, 0.022, 0.022, metal, 1); p.c(0, y, 0.013, 0.013, gem, 2)
    elif sil == 2:
        p.r(0, y, 0.008, 0.028, metal, 1); p.r(0, y + 0.004, 0.024, 0.008, metal, 1); p.c(0, y + 0.004, 0.007, 0.007, gem, 2)
    elif sil == 3:
        p.c(0, y, 0.028, 0.028, metal, 1); p.c(0, y, 0.020, 0.020, body, 2); p.c(0, y, 0.012, 0.012, gem, 3)
    else:
        p.r(0, y + 0.006, 0.030, 0.004, metal, 1)
        for x, yy in ((-0.011, y + 0.002), (0.0, y - 0.006), (0.011, y + 0.002)):
            p.c(x, yy, 0.012, 0.012, gem if x == 0 else body, 2)


def _charm(root: Entity, bin_base: int, v: int) -> None:
    metal, body, gem = _TRINKET_PAL[v % 20]
    sil, deco = v % 5, v // 5
    p = _Pen(root, bin_base)
    if sil == 0:  # pouch
        p.r(0, -0.004, 0.034, 0.038, body, 0); p.c(0, -0.020, 0.034, 0.014, body, 0)
        p.r(0, 0.018, 0.022, 0.010, metal, 1); p.r(0, -0.004, 0.016, 0.016, gem, 2, 45)
    elif sil == 1:  # horseshoe
        p.r(0, 0.014, 0.032, 0.008, metal, 0); p.r(-0.012, 0.0, 0.008, 0.028, metal, 0); p.r(0.012, 0.0, 0.008, 0.028, metal, 0)
        p.r(-0.012, -0.016, 0.010, 0.006, body, 1); p.r(0.012, -0.016, 0.010, 0.006, body, 1); p.c(0, 0.010, 0.009, 0.009, gem, 2)
    elif sil == 2:  # coin
        p.c(0, -0.002, 0.040, 0.040, metal, 0); p.c(0, -0.002, 0.032, 0.032, body, 1)
        p.r(0, -0.002, 0.014, 0.014, gem, 2, 45)
    elif sil == 3:  # feather
        p.r(0, 0.0, 0.003, 0.054, metal, 1, -30); p.r(0.002, 0.004, 0.018, 0.040, body, 0, -30)
        p.c(-0.014, -0.020, 0.010, 0.010, gem, 2)
    else:  # rune stone
        p.r(0, 0, 0.030, 0.042, body, 0); p.r(0, 0, 0.040, 0.030, body, 0)
        p.r(0, 0, 0.004, 0.026, gem, 1); p.r(0.004, 0.006, 0.004, 0.014, gem, 1, 40); p.r(-0.004, -0.006, 0.004, 0.012, gem, 1, 40)
    if deco == 1:
        p.c(0, 0.028, 0.010, 0.010, metal, 3); p.c(0, 0.028, 0.005, 0.005, _dk(metal), 4)
    elif deco == 2:
        p.r(0, -0.030, 0.005, 0.010, metal, 3); p.c(0, -0.034, 0.008, 0.008, gem, 3)
    elif deco == 3:
        p.r(-0.028, 0.014, 0.008, 0.008, _lt(gem), 3, 45); p.r(0.028, 0.014, 0.008, 0.008, _lt(gem), 3, 45)


# Safe drawing box inside the 0.088 slot: clear of the slot sides, the top edge and the bottom-right price text.
_BOX_X = 0.034
_BOX_Y_MIN = -0.028
_BOX_Y_MAX = 0.030


_STAFF_BOX = (0.036, -0.034, 0.033)  # (half-width, y_min, y_max) — clear of 0.088 slot border & shop +0.006 Y offset


def _fit_to_box(inner: Entity, box=None, allow_shrink: bool = True) -> None:
    """Scale down (if needed) and nudge the drawn icon so every part stays inside the safe box."""
    if not _RECTS:
        return
    bx, ymin, ymax = box or (_BOX_X, _BOX_Y_MIN, _BOX_Y_MAX)
    x0 = min(x - hw for x, y, hw, hh in _RECTS); x1 = max(x + hw for x, y, hw, hh in _RECTS)
    y0 = min(y - hh for x, y, hw, hh in _RECTS); y1 = max(y + hh for x, y, hw, hh in _RECTS)
    s = min(1.0, 2 * bx / max(x1 - x0, 1e-6), (ymax - ymin) / max(y1 - y0, 1e-6))
    x0, x1, y0, y1 = x0 * s, x1 * s, y0 * s, y1 * s
    dx = dy = 0.0
    if x1 > bx: dx = bx - x1
    elif x0 < -bx: dx = -bx - x0
    if y1 > ymax: dy = ymax - y1
    elif y0 < ymin: dy = ymin - y0
    inner.scale = (s, s)
    inner.position = (dx, dy)

def build_variant_icon(root: Entity, base_key: str, variant: int, bin_base: int, tint=None) -> bool:
    """Draw variant `variant` (1..19) of a shared-family icon onto `root`. Returns False if not applicable.

    `tint` is an optional `(main_rgb, accent_rgb)` pair (see `core.icon_variants.split_icon_tint`) that overrides the
    variant's palette so a catalog item's 2D icon matches its own 3D colors (hands/feet armor use this).
    """
    v = int(variant) % 20
    is_mace = base_key == "mace" or base_key.startswith("mace_")
    if v == 0 and not base_key.endswith(("_staff", "_stave")) and not is_mace and tint is None:
        return False
    drawn = _draw_variant(Entity(parent=root), base_key, v, bin_base, tint)
    return drawn


def _draw_variant(root: Entity, base_key: str, v: int, bin_base: int, tint=None) -> bool:
    _RECTS.clear()
    ok = _draw_variant_inner(root, base_key, v, bin_base, tint)
    if ok:
        # Diagonal staves & maces keep full length: slide them into the wider box (shrink only as a last resort).
        use_diag_box = base_key.endswith(("_staff", "_stave")) or base_key == "mace" or base_key.startswith("mace_")
        _fit_to_box(root, _STAFF_BOX if use_diag_box else None)
    return ok


def _draw_variant_inner(root: Entity, base_key: str, v: int, bin_base: int, tint=None) -> bool:
    if base_key.startswith("armor_") and len(base_key.split("_")) == 3:
        _, cls, slot = base_key.split("_")
        pal = {"caster": _CASTER_PAL, "leather": _LEATHER_PAL, "fighter": _FIGHTER_PAL}.get(cls, _FIGHTER_PAL)
        m, a = tint if tint is not None else pal[v % 20]
        p = _Pen(root, bin_base)
        fn = {"head": _head, "chest": _chest, "hands": _hands, "feet": _feet}.get(slot, _legs)
        fn(p, cls, v % 5, v // 5, m, a)
        return True
    if base_key.endswith(("_staff", "_stave")):
        _staff(root, bin_base, v, _WAND_LEN if "_wand" in base_key else _STAFF_LEN)
        return True
    if base_key == "mace" or base_key.startswith("mace_"):
        _mace(root, bin_base, base_key, v)
        return True
    if base_key == "trinket_necklace":
        _necklace(root, bin_base, v)
        return True
    if base_key == "trinket_charm":
        _charm(root, bin_base, v)
        return True
    return False
