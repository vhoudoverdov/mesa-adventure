"""Shared Style C2 woodblock pixel-art palette for all 100 Bestiary Cards.

Every 20x20 sprite in `core/card_sprites/` uses `.` for transparent parchment and single-character
keys from `PALETTE` below. Core woodblock inks (`U`/`u`) and warm parchment highlights (`P`/`p`)
unify the entire deck while each monster uses 2-3 signature pigment tokens matched to its 3D rig.
"""
from __future__ import annotations

PALETTE: dict[str, tuple[int, int, int]] = {
    # Woodblock sepia inks & parchment
    "U": (58, 42, 32),      # primary woodblock ink
    "u": (110, 84, 64),     # mid sepia shading
    "P": (240, 227, 198),   # bright parchment highlight
    "p": (216, 196, 156),   # aged parchment shadow
    # Bone & white / silver / stone
    "W": (250, 248, 242),   # pure highlight white
    "I": (238, 234, 220),   # ivory bone
    "i": (206, 200, 184),   # shaded bone
    "S": (182, 192, 206),   # bright steel / silver
    "s": (118, 128, 146),   # dark iron / slate
    "K": (34, 26, 32),      # charcoal / horn black
    "k": (72, 62, 74),      # mid charcoal
    # Reds, crimsons & embers
    "R": (218, 36, 40),     # crimson imp / blood red
    "r": (152, 20, 26),     # dark crimson
    "B": (242, 62, 54),     # bright vermilion / ember
    "M": (118, 18, 28),     # bat-wing / maroon
    "E": (255, 76, 52),     # glowing red-orange eye
    "O": (244, 140, 40),    # flame orange
    "f": (255, 126, 32),    # dragon maw flame
    # Golds, yellows & furs
    "Y": (255, 224, 62),    # sulfur yellow / gold glow
    "a": (255, 176, 40),    # amber gold
    "g": (196, 152, 48),    # antique brass / crown gold
    "b": (196, 190, 112),   # pale dragon belly / sand
    "h": (214, 204, 172),   # bone horn / linen wrap
    "T": (198, 148, 96),    # tan leather / fur
    "t": (146, 98, 56),     # warm brown fur / wood
    "N": (94, 58, 34),      # deep umber / bark
    # Greens (slime, dragon, forest, swamp)
    "G": (52, 240, 96),     # neon ectoplasm green
    "L": (206, 255, 190),   # bright lime crest
    "w": (150, 255, 170),   # ghostly mint
    "l": (84, 150, 66),     # leaf / bright dragon scale
    "d": (52, 122, 58),     # mid forest / dragon green
    "D": (34, 86, 46),      # deep pine / dark scale
    "m": (122, 148, 72),    # moss / olive membrane
    "z": (104, 142, 92),    # zombie sage skin
    # Blues, teals & frost
    "C": (112, 214, 244),   # frost ice / spectral cyan
    "c": (52, 148, 198),    # ocean teal / cerulean
    "A": (42, 86, 176),     # cobalt demon / royal blue
    "q": (26, 52, 116),     # deep navy / abyssal
    "e": (32, 168, 156),    # seafoam / drowned teal
    # Purples & pinks
    "V": (148, 76, 214),    # arcane violet
    "v": (86, 42, 142),     # deep shadow purple
    "X": (236, 134, 186),   # pink / arcane magenta
    "x": (176, 72, 126),    # berry / rose
}
