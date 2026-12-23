"""Crownwatch Castle throne dais: the King and Queen seated on their thrones, two palace guards and braziers.

Pure geometry (no Ursina imports) so it can be unit-tested: every builder emits axis-aligned boxes through a
`span(x0, x1, y0, y1, z0, z1, rgb, emissive=False)` callback. Figures face -Z (toward the carpet and the
grand stair). Heights are relative to the gallery floor `fy`.

Z-fighting rules (checked by `tests/test_dungeons_interiors.py`): no two boxes share a coplanar, same-facing
face with overlapping area. Details that sit *on* a surface stand proud of it by >= 0.02u; neighbours that
abut a face are flush only against the *opposite* facing, and nothing ever overlaps in x/z with the same top
or side plane as a sibling.
"""
from __future__ import annotations

from typing import Callable

from world.castle_data import (
    BRAZIER_SPOTS,
    GUARD_SPOTS,
    KING_THRONE_X,
    QUEEN_THRONE_X,
    THRONE_DAIS_HALF_X,
)

RGB = tuple[int, int, int]
Span = Callable[..., None]
FlameSink = Callable[[float, float, float, float], None]

GOLD: RGB = (226, 184, 72)
GOLD_DARK: RGB = (190, 148, 52)
SILVER: RGB = (168, 174, 190)
SILVER_DARK: RGB = (128, 134, 152)
IRON: RGB = (40, 42, 48)
STEEL: RGB = (168, 172, 184)
STEEL_DARK: RGB = (118, 122, 134)
OAK_DARK: RGB = (66, 42, 26)
TRIM: RGB = (150, 146, 140)
CARPET: RGB = (128, 24, 52)
CARPET_GOLD: RGB = (214, 170, 66)
VELVET_RED: RGB = (112, 28, 40)
CUSHION_RED: RGB = (150, 30, 48)
ROBE_RED: RGB = (158, 28, 42)
ROBE_RED_DARK: RGB = (126, 22, 36)
ROBE_BLUE: RGB = (40, 62, 160)
MIDNIGHT: RGB = (28, 40, 96)
ERMINE: RGB = (238, 234, 222)
SKIN: RGB = (224, 178, 140)
SKIN_DARK: RGB = (196, 148, 112)
SCLERA: RGB = (242, 240, 236)
EYE: RGB = (48, 36, 28)
KING_EYE: RGB = (66, 106, 148)
QUEEN_EYE: RGB = (54, 108, 66)
BEARD: RGB = (196, 192, 186)
VIOLET: RGB = (96, 54, 140)
VIOLET_DARK: RGB = (68, 38, 104)
IVORY: RGB = (240, 232, 222)
HAIR_AUBURN: RGB = (126, 62, 36)
TABARD: RGB = (36, 52, 120)
PLUME: RGB = (160, 28, 42)
JEWEL_RED: RGB = (206, 36, 52)
JEWEL_BLUE: RGB = (70, 124, 232)
FLAME_GLOW: RGB = (255, 140, 56)

# z-depth of a seated figure's torso/thrones etc. is expressed in absolute castle Z below.
SEAT_FRONT_Z = 13.6


def _mapper(span: Span, fy: float, cx: float):
    def b(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, rgb: RGB, emissive: bool = False) -> None:
        span(cx + x0, cx + x1, fy + y0, fy + y1, z0, z1, rgb, emissive=emissive)

    return b


# ---------------------------------------------------------------------------------------------------------
# Dais
# ---------------------------------------------------------------------------------------------------------
def build_dais(span: Span, fy: float) -> None:
    """Two-tier dais spanning both thrones, with a crimson runner up the aisle between them."""
    hx = THRONE_DAIS_HALF_X
    span(-hx, hx, fy, fy + 0.2, 12.8, 15.6, TRIM)
    span(-(hx - 0.4), hx - 0.4, fy + 0.2, fy + 0.4, 13.1, 15.4, (135, 131, 126))
    # Runner: tier-1 tread, tier-2 riser and tier-2 top, gold selvedge on the tops
    span(-0.75, 0.75, fy + 0.2, fy + 0.23, 12.8, 13.1, CARPET)
    span(-0.75, 0.75, fy + 0.23, fy + 0.43, 13.07, 13.1, CARPET)
    span(-0.75, 0.75, fy + 0.4, fy + 0.43, 13.1, 15.0, CARPET)
    for x0, x1 in ((-0.75, -0.65), (0.65, 0.75)):
        span(x0, x1, fy + 0.43, fy + 0.47, 13.07, 15.0, CARPET_GOLD)


# ---------------------------------------------------------------------------------------------------------
# King
# ---------------------------------------------------------------------------------------------------------
def build_king_throne(span: Span, fy: float, cx: float = KING_THRONE_X) -> None:
    """Broad, heavy throne in crimson velvet and gold with a tall crested back and a midnight-blue panel."""
    b = _mapper(span, fy, cx)
    z0 = SEAT_FRONT_Z
    b(-0.55, 0.55, 0.4, 1.05, z0, 14.5, VELVET_RED)
    b(-0.45, 0.45, 1.05, 1.2, 13.7, 14.4, CUSHION_RED)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.55, s * 0.8))
        b(lo, hi, 0.4, 1.5, z0, 14.5, GOLD)  # armrest
        lo, hi = sorted((s * 0.55, s * 0.85))
        b(lo, hi, 1.5, 1.6, z0 - 0.1, 14.5, GOLD_DARK)  # arm cap
        lo, hi = sorted((s * 0.75, s * 0.95))
        b(lo, hi, 0.4, 3.7, 14.5, 14.8, GOLD)  # back post
        lo, hi = sorted((s * 0.72, s * 0.98))
        b(lo, hi, 3.7, 3.9, 14.47, 14.83, GOLD_DARK)  # finial
    b(-0.75, 0.75, 0.4, 3.5, 14.5, 14.8, VELVET_RED)  # back
    b(-0.53, 0.53, 1.22, 3.18, 14.47, 14.5, GOLD)  # panel border
    b(-0.47, 0.47, 1.3, 3.1, 14.44, 14.47, MIDNIGHT)  # panel
    # Crest: three gold points crowning the back
    b(-0.14, 0.14, 3.5, 4.2, 14.55, 14.75, GOLD)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.33, s * 0.57))
        b(lo, hi, 3.5, 3.95, 14.55, 14.75, GOLD)


def build_king(span: Span, fy: float, cx: float = KING_THRONE_X) -> None:
    """Seated king: red robe with a blue stole and hem covering body and legs, ermine collar, golden crown."""
    b = _mapper(span, fy, cx)
    # Toes peeking from under the hem
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.1, s * 0.34))
        b(lo, hi, 0.4, 0.55, 13.3, 13.58, OAK_DARK)
    # Robe over legs: lap (thighs), hanging skirt and blue hem band
    b(-0.46, 0.46, 1.2, 1.55, 13.55, 14.0, ROBE_RED)
    b(-0.44, 0.44, 0.6, 1.2, 13.55, 13.7, ROBE_RED_DARK)
    b(-0.47, 0.47, 0.45, 0.6, 13.52, 13.7, ROBE_BLUE)
    # Blue stole running from chest across the lap and down the front
    b(-0.13, 0.13, 0.6, 1.55, 13.52, 13.55, ROBE_BLUE)
    b(-0.13, 0.13, 1.55, 1.58, 13.52, 14.0, ROBE_BLUE)
    b(-0.13, 0.13, 1.58, 2.0, 13.97, 14.0, ROBE_BLUE)
    # Torso, gold belt, ermine collar
    b(-0.34, 0.34, 1.2, 2.0, 14.0, 14.4, ROBE_RED)
    b(-0.36, 0.36, 1.5, 1.62, 13.95, 14.43, GOLD)
    b(-0.38, 0.38, 1.85, 2.05, 13.93, 14.42, ERMINE)
    # Sleeves: upper arms, forearms resting on the arm caps, blue cuffs and hands
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.34, s * 0.56))
        b(lo, hi, 1.65, 2.0, 14.1, 14.4, ROBE_RED)
        lo, hi = sorted((s * 0.5, s * 0.7))
        b(lo, hi, 1.6, 1.78, 13.75, 14.25, ROBE_RED)
        lo, hi = sorted((s * 0.48, s * 0.72))
        b(lo, hi, 1.58, 1.8, 13.73, 13.9, ROBE_BLUE)
        lo, hi = sorted((s * 0.52, s * 0.68))
        b(lo, hi, 1.62, 1.76, 13.6, 13.73, SKIN)
    # Sceptre planted at his outer side: shaft, collar, orb and jewel
    b(-0.63, -0.57, 1.6, 2.85, 13.62, 13.7, GOLD)
    b(-0.67, -0.53, 2.85, 2.95, 13.58, 13.74, GOLD_DARK)
    b(-0.69, -0.51, 2.95, 3.13, 13.56, 13.76, GOLD)
    b(-0.63, -0.57, 3.13, 3.23, 13.62, 13.7, JEWEL_RED)
    # Head: face, expressive sclera+iris eyes, brows, beard, hair and features
    b(-0.2, 0.2, 2.05, 2.45, 14.02, 14.38, SKIN)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.05, s * 0.13))
        b(lo, hi, 2.23, 2.29, 14.0, 14.02, SCLERA)
        lo, hi = sorted((s * 0.065, s * 0.11))
        b(lo, hi, 2.24, 2.28, 13.98, 14.0, KING_EYE)
        lo, hi = sorted((s * 0.045, s * 0.135))
        b(lo, hi, 2.3, 2.33, 14.0, 14.02, BEARD)
    b(-0.025, 0.025, 2.2, 2.26, 13.97, 14.02, SKIN_DARK)
    b(-0.18, 0.18, 2.03, 2.15, 13.99, 14.04, BEARD)
    b(-0.14, 0.14, 2.15, 2.2, 13.97, 14.04, BEARD)
    b(-0.22, 0.22, 2.36, 2.52, 14.0, 14.42, BEARD)
    b(-0.23, 0.23, 2.1, 2.36, 14.38, 14.43, BEARD)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.2, s * 0.23))
        b(lo, hi, 2.1, 2.36, 14.04, 14.36, BEARD)
    # Golden crown: band, eight points, ruby
    b(-0.24, 0.24, 2.52, 2.64, 13.96, 14.44, GOLD)
    for dx0, dx1 in ((-0.21, -0.15), (-0.035, 0.035), (0.15, 0.21)):
        b(dx0, dx1, 2.64, 2.84, 13.99, 14.06, GOLD)
        b(dx0, dx1, 2.64, 2.84, 14.34, 14.41, GOLD)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.215, s * 0.235))
        b(lo, hi, 2.64, 2.8, 14.17, 14.23, GOLD)
    b(-0.04, 0.04, 2.54, 2.6, 13.94, 13.96, JEWEL_RED)


# ---------------------------------------------------------------------------------------------------------
# Queen
# ---------------------------------------------------------------------------------------------------------
def build_queen_throne(span: Span, fy: float, cx: float = QUEEN_THRONE_X) -> None:
    """Slender silver throne on four slim legs with a tall pointed lancet back and violet upholstery."""
    b = _mapper(span, fy, cx)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.36, s * 0.42))
        b(lo, hi, 0.4, 0.7, 13.75, 13.83, SILVER_DARK)  # front legs
        b(lo, hi, 0.4, 0.7, 14.32, 14.4, SILVER_DARK)  # rear legs
        lo, hi = sorted((s * 0.42, s * 0.5))
        b(lo, hi, 0.95, 1.4, 13.8, 13.9, SILVER)  # arm post
        b(lo, hi, 1.4, 1.48, 13.8, 14.4, SILVER)  # arm rail
        lo, hi = sorted((s * 0.45, s * 0.54))
        b(lo, hi, 0.4, 3.2, 14.4, 14.65, SILVER)  # back column
        lo, hi = sorted((s * 0.43, s * 0.56))
        b(lo, hi, 3.2, 3.35, 14.37, 14.68, VIOLET_DARK)  # column cap
    b(-0.42, 0.42, 0.7, 0.95, 13.75, 14.4, SILVER)
    b(-0.36, 0.36, 0.95, 1.1, 13.82, 14.3, VIOLET)
    b(-0.45, 0.45, 0.4, 3.4, 14.4, 14.65, SILVER)  # back
    b(-0.32, 0.32, 1.28, 3.06, 14.38, 14.4, SILVER_DARK)  # panel frame
    b(-0.26, 0.26, 1.34, 3.0, 14.36, 14.38, VIOLET)  # panel
    b(-0.35, 0.35, 3.4, 3.8, 14.42, 14.63, SILVER)  # stepped pointed top
    b(-0.22, 0.22, 3.8, 4.15, 14.44, 14.61, SILVER)
    b(-0.08, 0.08, 4.15, 4.6, 14.47, 14.58, SILVER)
    b(-0.05, 0.05, 3.05, 3.17, 14.34, 14.36, JEWEL_BLUE)


def build_queen(span: Span, fy: float, cx: float = QUEEN_THRONE_X) -> None:
    """Seated queen: violet gown with ivory trim, long auburn hair, silver crown."""
    b = _mapper(span, fy, cx)
    # Gown over the legs: lap, skirt, silver hem and ivory front panel
    b(-0.38, 0.38, 1.1, 1.4, 13.62, 13.98, VIOLET)
    b(-0.36, 0.36, 0.52, 1.1, 13.62, 13.77, VIOLET_DARK)
    b(-0.44, 0.44, 0.4, 0.52, 13.55, 13.8, SILVER)
    b(-0.12, 0.12, 0.52, 1.4, 13.59, 13.62, IVORY)
    b(-0.12, 0.12, 1.4, 1.43, 13.59, 13.94, IVORY)
    # Bodice, silver belt, ivory stomacher, collar
    b(-0.27, 0.27, 1.1, 1.85, 13.98, 14.3, VIOLET)
    b(-0.29, 0.29, 1.4, 1.48, 13.95, 14.33, SILVER)
    b(-0.1, 0.1, 1.48, 1.85, 13.93, 13.98, IVORY)
    b(-0.3, 0.3, 1.8, 1.9, 13.95, 14.33, SILVER)
    # Sleeves, cuffs, hands resting on the arm rails
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.27, s * 0.41))
        b(lo, hi, 1.5, 1.85, 14.05, 14.3, IVORY)
        lo, hi = sorted((s * 0.38, s * 0.52))
        b(lo, hi, 1.48, 1.64, 13.85, 14.25, IVORY)
        lo, hi = sorted((s * 0.36, s * 0.54))
        b(lo, hi, 1.46, 1.66, 13.78, 13.95, SILVER)
        lo, hi = sorted((s * 0.4, s * 0.5))
        b(lo, hi, 1.48, 1.62, 13.7, 13.78, SKIN)
    # Head, long hair, expressive sclera+iris eyes and features
    b(-0.17, 0.17, 1.9, 2.28, 14.0, 14.3, SKIN)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.045, s * 0.115))
        b(lo, hi, 2.09, 2.15, 13.98, 14.0, SCLERA)
        lo, hi = sorted((s * 0.058, s * 0.098))
        b(lo, hi, 2.1, 2.14, 13.96, 13.98, QUEEN_EYE)
    b(-0.04, 0.04, 1.97, 2.0, 13.98, 14.0, JEWEL_RED)
    b(-0.19, 0.19, 2.18, 2.32, 13.98, 14.33, HAIR_AUBURN)
    b(-0.2, 0.2, 1.3, 2.18, 14.3, 14.35, HAIR_AUBURN)
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.17, s * 0.23))
        b(lo, hi, 1.55, 2.28, 13.9, 14.2, HAIR_AUBURN)
    # Silver crown: band, five slender points, sapphire
    b(-0.22, 0.22, 2.32, 2.4, 13.95, 14.35, SILVER)
    for dx0, dx1 in ((-0.2, -0.16), (-0.1, -0.06), (0.06, 0.1), (0.16, 0.2)):
        b(dx0, dx1, 2.4, 2.58, 13.97, 14.03, SILVER)
    b(-0.03, 0.03, 2.4, 2.72, 13.97, 14.03, SILVER)
    b(-0.03, 0.03, 2.72, 2.78, 13.97, 14.03, JEWEL_BLUE)
    b(-0.04, 0.04, 2.33, 2.39, 13.93, 13.95, JEWEL_BLUE)


# ---------------------------------------------------------------------------------------------------------
# Guards & braziers
# ---------------------------------------------------------------------------------------------------------
def build_guard(span: Span, fy: float, gx: float, gz: float, inward: float) -> None:
    """Standing palace guard facing -Z: plumed helm, steel plate, blue tabard, spear on the outer side and
    kite shield on the inner side. `inward` is +1 when the throne lies toward +X, else -1."""
    b = _mapper(span, fy, gx)
    out = -inward  # spear side
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.04, s * 0.2))
        b(lo, hi, 0.0, 0.2, gz - 0.18, gz + 0.1, OAK_DARK)  # boots
        b(lo, hi, 0.2, 0.85, gz - 0.1, gz + 0.08, STEEL_DARK)  # greaves
    b(-0.28, 0.28, 0.85, 1.5, gz - 0.14, gz + 0.12, STEEL)  # breastplate
    b(-0.2, 0.2, 0.5, 1.45, gz - 0.17, gz - 0.14, TABARD)  # tabard front
    b(-0.2, 0.2, 0.5, 1.45, gz + 0.12, gz + 0.15, TABARD)  # tabard back
    b(-0.07, 0.07, 1.15, 1.3, gz - 0.185, gz - 0.17, GOLD)  # crest
    b(-0.3, 0.3, 0.8, 0.88, gz - 0.2, gz + 0.18, GOLD_DARK)  # belt
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.28, s * 0.4))
        b(lo, hi, 0.95, 1.4, gz - 0.1, gz + 0.08, STEEL_DARK)  # arm
        lo, hi = sorted((s * 0.28, s * 0.43))
        b(lo, hi, 1.4, 1.55, gz - 0.15, gz + 0.13, STEEL)  # pauldron
        lo, hi = sorted((s * 0.28, s * 0.44))
        b(lo, hi, 0.82, 0.95, gz - 0.1, gz + 0.08, OAK_DARK)  # gauntlet
    b(-0.2, 0.2, 1.5, 1.58, gz - 0.14, gz + 0.1, STEEL)  # gorget
    b(-0.17, 0.17, 1.58, 1.9, gz - 0.14, gz + 0.1, SKIN)  # face
    for s in (-1.0, 1.0):
        lo, hi = sorted((s * 0.045, s * 0.115))
        b(lo, hi, 1.635, 1.685, gz - 0.16, gz - 0.14, SCLERA)
        lo, hi = sorted((s * 0.06, s * 0.1))
        b(lo, hi, 1.645, 1.675, gz - 0.18, gz - 0.16, EYE)
        lo, hi = sorted((s * 0.17, s * 0.2))
        b(lo, hi, 1.58, 1.74, gz - 0.1, gz + 0.1, STEEL)  # cheek guard
    b(-0.2, 0.2, 1.74, 1.98, gz - 0.17, gz + 0.13, STEEL)  # helm
    b(-0.025, 0.025, 1.66, 1.82, gz - 0.19, gz - 0.17, STEEL)  # nasal
    b(-0.04, 0.04, 1.98, 2.25, gz - 0.12, gz + 0.14, PLUME)
    b(-0.04, 0.04, 1.75, 1.98, gz + 0.14, gz + 0.2, PLUME)
    # Spear on the outer side
    lo, hi = sorted((out * 0.42, out * 0.5))
    b(lo, hi, 0.0, 2.95, gz - 0.04, gz + 0.04, OAK_DARK)
    lo, hi = sorted((out * 0.4, out * 0.52))
    b(lo, hi, 2.95, 3.4, gz - 0.03, gz + 0.03, STEEL)
    lo, hi = sorted((out * 0.44, out * 0.48))
    b(lo, hi, 3.4, 3.6, gz - 0.02, gz + 0.02, STEEL)
    lo, hi = sorted((out * 0.5, out * 0.85))
    b(lo, hi, 2.55, 2.9, gz - 0.01, gz + 0.01, TABARD)
    # Kite shield on the inner side
    lo, hi = sorted((inward * 0.26, inward * 0.64))
    b(lo, hi, 0.73, 1.47, gz - 0.22, gz - 0.17, GOLD_DARK)
    lo, hi = sorted((inward * 0.3, inward * 0.6))
    b(lo, hi, 0.78, 1.42, gz - 0.24, gz - 0.22, TABARD)
    lo, hi = sorted((inward * 0.43, inward * 0.47))
    b(lo, hi, 0.88, 1.04, gz - 0.26, gz - 0.24, GOLD)
    b(lo, hi, 1.1, 1.32, gz - 0.26, gz - 0.24, GOLD)
    lo, hi = sorted((inward * 0.36, inward * 0.54))
    b(lo, hi, 1.04, 1.1, gz - 0.26, gz - 0.24, GOLD)


def build_brazier(span: Span, fy: float, cx: float, cz: float, add_flame: FlameSink) -> None:
    """Iron brazier: base, stem, bowl and a glowing coal bed; registers three animated flames."""
    span(cx - 0.5, cx + 0.5, fy, fy + 0.25, cz - 0.5, cz + 0.5, IRON)
    span(cx - 0.14, cx + 0.14, fy + 0.25, fy + 0.95, cz - 0.14, cz + 0.14, IRON)
    span(cx - 0.55, cx + 0.55, fy + 0.95, fy + 1.25, cz - 0.55, cz + 0.55, IRON)
    span(cx - 0.42, cx + 0.42, fy + 1.25, fy + 1.36, cz - 0.42, cz + 0.42, FLAME_GLOW, emissive=True)
    for k in range(3):
        add_flame(cx - 0.22 + 0.22 * k, fy + 1.36, cz + 0.12 * (k - 1), 6.5)


def build_throne_room(span: Span, fy: float, add_flame: FlameSink) -> None:
    """Everything on the throne dais and around it."""
    build_dais(span, fy)
    build_king_throne(span, fy)
    build_king(span, fy)
    build_queen_throne(span, fy)
    build_queen(span, fy)
    for gx, gz, inward in GUARD_SPOTS:
        build_guard(span, fy, gx, gz, inward)
    for bx, bz in BRAZIER_SPOTS:
        build_brazier(span, fy, bx, bz, add_flame)
