"""Where the Cinderstead Outskirts camp grows (pure data).

Props are box specs in the format of `world/living_marks_visuals.py`; `world/cinder_marks_visuals.py` draws them.
Positions are world coordinates around `CINDERSTEAD_OUTSKIRTS_CENTER`. The strip due east of the ritual ring stays open:
fast travel lands there.
"""
from __future__ import annotations

from world.living_marks_visuals import IRON, ROPE, WOOD, Box
from world.overworld_data import CINDERSTEAD_OUTSKIRTS_CENTER

_OX, _OZ = CINDERSTEAD_OUTSKIRTS_CENTER
_NO = (0.0, 0.0, 0.0)
CANVAS = (150, 132, 100)
CANVAS_DARK = (118, 102, 78)
PLANK = (124, 92, 60)
STAKE = (92, 66, 44)
LINEN = (216, 208, 188)
GLOW = (255, 196, 108)
WYRD = (128, 246, 96)

INFIRMARY_POS: tuple[float, float] = (_OX + 11.2, _OZ - 4.6)


def tent_boxes(rgb: tuple[int, int, int]) -> tuple[Box, ...]:
    """A ridge tent, open toward local -Z."""
    pitch = 52.0
    return (
        ((-0.56, 0.72, 0.0), (1.72, 0.07, 2.2), rgb, (0.0, 0.0, -pitch), False),
        ((0.56, 0.72, 0.0), (1.72, 0.07, 2.2), CANVAS_DARK, (0.0, 0.0, pitch), False),
        ((0.0, 1.46, 0.0), (0.12, 0.12, 2.5), WOOD, _NO, False),
        ((0.0, 0.70, 1.02), (0.10, 1.40, 0.10), WOOD, _NO, False),
        ((0.0, 0.70, -1.02), (0.10, 1.40, 0.10), WOOD, _NO, False),
        ((0.0, 0.10, 0.25), (0.72, 0.14, 1.50), (96, 62, 52), _NO, False),
        ((0.0, 0.21, 0.82), (0.48, 0.12, 0.30), LINEN, _NO, False),
    )


def palisade_boxes(seed: int) -> tuple[Box, ...]:
    """A 2 u stretch of sharpened stakes along local X."""
    out: list[Box] = []
    for i in range(5):
        h = 1.9 + 0.16 * ((seed * 7 + i * 5) % 4)
        x = -0.80 + 0.40 * i
        out.append(((x, h / 2.0 - 0.15, 0.0), (0.30, h, 0.28), STAKE if i % 2 else (104, 76, 50), _NO, False))
        out.append(((x, h - 0.10, 0.0), (0.20, 0.32, 0.18), (142, 108, 72), (0.0, 45.0, 0.0), False))
    out.append(((0.0, 1.15, -0.20), (2.0, 0.14, 0.10), WOOD, _NO, False))
    out.append(((0.0, 0.50, -0.20), (2.0, 0.14, 0.10), WOOD, _NO, False))
    return tuple(out)


def infirmary_boxes() -> tuple[Box, ...]:
    """An open canopy over two cots and a kettle, open toward local -Z."""
    out: list[Box] = []
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            out.append(((sx * 1.9, 1.05, sz * 1.3), (0.13, 2.30, 0.13), WOOD, _NO, False))
    out.append(((0.0, 2.38, -0.72), (4.3, 0.08, 1.62), LINEN, (-12.0, 0.0, 0.0), False))
    out.append(((0.0, 2.38, 0.72), (4.3, 0.08, 1.62), (190, 182, 162), (12.0, 0.0, 0.0), False))
    out.append(((0.0, 2.62, 0.0), (4.4, 0.12, 0.14), WOOD, _NO, False))
    for x in (-1.05, 1.05):
        out.append(((x, 0.30, 0.35), (0.86, 0.16, 1.70), PLANK, _NO, False))
        out.append(((x, 0.43, 0.35), (0.76, 0.12, 1.58), LINEN, _NO, False))
        out.append(((x, 0.55, 0.92), (0.56, 0.12, 0.34), (240, 236, 224), _NO, False))
        for lz in (-0.38, 1.08):
            out.append(((x, 0.11, lz), (0.80, 0.22, 0.10), WOOD, _NO, False))
    out.append(((0.0, 0.24, 0.80), (0.40, 0.48, 0.40), IRON, _NO, False))
    out.append(((0.0, 0.51, 0.80), (0.28, 0.06, 0.28), (150, 224, 190), _NO, True))
    out.append(((0.0, 1.72, -1.42), (0.62, 0.52, 0.04), (236, 232, 220), _NO, False))  # healer's sign
    out.append(((0.0, 1.72, -1.46), (0.40, 0.12, 0.05), (74, 150, 104), _NO, False))
    out.append(((0.0, 1.72, -1.47), (0.12, 0.40, 0.05), (74, 150, 104), _NO, False))
    out.append(((0.0, 2.05, -1.38), (0.05, 0.36, 0.05), ROPE, _NO, False))
    return tuple(out)


def stall_boxes(cloth: tuple[int, int, int]) -> tuple[Box, ...]:
    """A salvage stall: counter, striped awning and finds from the city."""
    out: list[Box] = [
        ((0.0, 0.46, 0.0), (2.2, 0.92, 0.70), PLANK, _NO, False),
        ((0.0, 0.96, 0.0), (2.4, 0.09, 0.86), (150, 114, 76), _NO, False),
        ((-1.10, 1.20, 0.62), (0.11, 2.40, 0.11), WOOD, _NO, False),
        ((1.10, 1.20, 0.62), (0.11, 2.40, 0.11), WOOD, _NO, False),
        ((-0.62, 1.14, 0.0), (0.24, 0.28, 0.24), WYRD, (14.0, 30.0, 10.0), True),
        ((0.10, 1.10, 0.06), (0.42, 0.20, 0.30), IRON, (0.0, 20.0, 0.0), False),
        ((0.72, 1.16, -0.06), (0.20, 0.32, 0.20), (176, 140, 72), (0.0, 12.0, 0.0), False),
    ]
    for i in range(5):
        out.append(((-0.96 + 0.48 * i, 2.30, 0.06), (0.47, 0.07, 1.50), cloth if i % 2 == 0 else LINEN, (-16.0, 0.0, 0.0), False))
    return tuple(out)


def lantern_boxes() -> tuple[Box, ...]:
    return (
        ((0.0, 1.15, 0.0), (0.12, 2.40, 0.12), WOOD, _NO, False),
        ((0.21, 2.28, 0.0), (0.50, 0.08, 0.08), WOOD, _NO, False),
        ((0.38, 2.04, 0.0), (0.24, 0.30, 0.24), GLOW, _NO, True),
        ((0.38, 2.22, 0.0), (0.30, 0.06, 0.30), IRON, _NO, False),
    )


def heap_boxes() -> tuple[Box, ...]:
    """Salvage waiting for a buyer."""
    return (
        ((0.0, 0.34, 0.0), (1.30, 0.70, 1.00), PLANK, (0.0, 14.0, 0.0), False),
        ((0.24, 0.92, 0.10), (0.72, 0.52, 0.64), (146, 108, 68), (0.0, -24.0, 0.0), False),
        ((-0.74, 0.40, 0.52), (0.18, 1.05, 0.98), IRON, (26.0, 12.0, 0.0), False),
        ((0.92, 0.24, -0.42), (0.46, 0.48, 0.46), (108, 80, 54), (0.0, 40.0, 0.0), False),
        ((0.92, 0.55, -0.42), (0.26, 0.24, 0.26), WYRD, (18.0, 20.0, 0.0), True),
    )


# (tier it appears at, key, dx, dz, yaw, boxes, collider radius or 0)
CAMP_PROPS: tuple[tuple[int, str, float, float, float, tuple[Box, ...], float], ...] = (
    (1, "tent_a", 7.6, -8.4, 0.0, tent_boxes(CANVAS), 1.25),
    (1, "tent_b", 7.8, 8.2, 180.0, tent_boxes((132, 112, 96)), 1.25),
    (1, "tent_c", 11.6, 8.6, 200.0, tent_boxes((146, 118, 88)), 1.25),
    (1, "lamp_a", 6.2, 4.2, 0.0, lantern_boxes(), 0.20),
    (2, "infirmary", INFIRMARY_POS[0] - _OX, INFIRMARY_POS[1] - _OZ, 0.0, infirmary_boxes(), 0.0),
    *((2, f"wall_{i}", 15.2, z, 90.0, palisade_boxes(i), 0.0) for i, z in enumerate((-10.6, -8.6, -6.6, -4.6, 4.6, 6.6, 8.6, 10.6))),
    (2, "lamp_b", 14.4, 3.0, 180.0, lantern_boxes(), 0.20),
    (2, "lamp_c", 14.4, -3.0, 180.0, lantern_boxes(), 0.20),
    (3, "stall_a", 8.6, 4.4, 0.0, stall_boxes((172, 74, 58)), 0.0),
    (3, "stall_b", 12.2, 4.4, 0.0, stall_boxes((70, 124, 104)), 0.0),
    (3, "heap", 14.0, 7.2, 30.0, heap_boxes(), 0.95),
)
# Extra solid circles for props that are not round: (tier, dx, dz, radius)
CAMP_CIRCLES: tuple[tuple[int, float, float, float], ...] = (
    *((2, 15.2, z + o, 0.45) for z in (-10.6, -8.6, -6.6, -4.6, 4.6, 6.6, 8.6, 10.6) for o in (-0.6, 0.0, 0.6)),
    *((2, 11.2 + x, -4.6 + z, 0.45) for x in (-1.05, 1.05) for z in (0.0, 0.8)),
    *((3, sx + o, 4.4, 0.42) for sx in (8.6, 12.2) for o in (-0.8, 0.0, 0.8)),
)


def camp_props(tier: int) -> list[tuple[str, float, float, float, tuple[Box, ...]]]:
    return [(key, _OX + dx, _OZ + dz, yaw, boxes) for t, key, dx, dz, yaw, boxes, _r in CAMP_PROPS if t <= tier]


def camp_colliders(tier: int) -> list[tuple[float, float, float]]:
    out = [(_OX + dx, _OZ + dz, r) for t, _k, dx, dz, _y, _b, r in CAMP_PROPS if t <= tier and r > 0.0]
    return out + [(_OX + dx, _OZ + dz, r) for t, dx, dz, r in CAMP_CIRCLES if t <= tier]
