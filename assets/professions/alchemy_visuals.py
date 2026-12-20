"""Ursina 3D visuals for Alchemy: blocky potion flasks for the Catch Book and Wiki.

Quintessence (shiny) potions glow, gain a gilded stopper and drifting sparks. Stacked faces are offset by
>= 0.012u so nothing Z-fights.
"""
from __future__ import annotations

import math
import random
import time as _time

from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.alchemy import PotionSpec


def _mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(a[i] * (1.0 - t) + b[i] * t))) for i in range(3))  # type: ignore[return-value]


def create_potion_entity(
    spec: PotionSpec,
    parent: Entity | None = None,
    scale: float = 1.0,
    is_shiny: bool = False,
    silhouette: bool = False,
) -> tuple[Entity, list[Entity]]:
    """Build a 3D flask. `is_shiny` renders the Quintessence version; `silhouette` is the undiscovered dark mock-up."""
    root = Entity(parent=parent, scale=scale)
    shiny_parts: list[Entity] = []
    rng = random.Random(sum((i + 1) * ord(c) for i, c in enumerate(spec.id)))
    style = sum(ord(c) for c in spec.id) % 3  # 0 round flask | 1 tall vial | 2 squat jar

    if silhouette:
        glass_c, liquid_c, cork_c, glow = (40, 46, 60), (66, 76, 98), (54, 62, 80), False
    elif is_shiny:
        glass_c = _mix((240, 246, 252), (255, 232, 140), 0.45)
        liquid_c = _mix(spec.color_rgb, (255, 255, 255), 0.30)
        cork_c, glow = (248, 206, 84), True
    else:
        glass_c = (214, 230, 242)
        liquid_c = spec.color_rgb
        cork_c, glow = (156, 108, 62), False

    def box(pos, sc, col, rot=(0.0, 0.0, 0.0), emissive: bool = False, track: bool = False, alpha: int = 255) -> Entity:
        c = color.rgba32(col[0], col[1], col[2], alpha) if alpha < 255 else color.rgb32(*col)
        e = Entity(parent=root, model="cube", position=pos, scale=sc, rotation=rot, color=c,
                   shader=unlit_shader if emissive else lit_with_shadows_shader, unlit=emissive)
        if track:
            e.base_rgb = tuple(col)
            shiny_parts.append(e)
        return e

    if style == 1:      # tall slim vial
        body_w, body_h, body_y, neck_y = 0.42, 0.82, 0.45, 0.98
    elif style == 2:    # squat jar
        body_w, body_h, body_y, neck_y = 0.80, 0.46, 0.27, 0.62
    else:               # round-bellied flask (stepped cubes)
        body_w, body_h, body_y, neck_y = 0.64, 0.56, 0.32, 0.74
        box((0.0, body_y - 0.02, 0.0), (body_w + 0.14, body_h - 0.20, body_w + 0.14), liquid_c, emissive=glow, track=True)
    # Liquid body framed by opaque glass: four corner posts plus top and bottom caps (no alpha, so nothing sorts wrongly)
    box((0.0, body_y, 0.0), (body_w, body_h, body_w), liquid_c, emissive=glow, track=True)
    post = 0.06
    for sx in (-1, 1):
        for sz in (-1, 1):
            box((sx * (body_w * 0.5 + post * 0.1), body_y, sz * (body_w * 0.5 + post * 0.1)), (post, body_h + 0.04, post), glass_c)
    box((0.0, body_y - body_h * 0.5 - 0.02, 0.0), (body_w + 0.12, 0.05, body_w + 0.12), glass_c)
    box((0.0, body_y + body_h * 0.5 + 0.02, 0.0), (body_w + 0.12, 0.05, body_w + 0.12), glass_c)
    box((0.0, body_y + body_h * 0.5 + 0.0, 0.0), (body_w - 0.06, 0.03, body_w - 0.06), _mix(liquid_c, (255, 255, 255), 0.35), emissive=True, track=glow)
    # Neck, lip and stopper
    box((0.0, neck_y, 0.0), (0.20, 0.22, 0.20), glass_c)
    box((0.0, neck_y + 0.15, 0.0), (0.28, 0.05, 0.28), glass_c)
    box((0.0, neck_y + 0.23, 0.0), (0.18, 0.14, 0.18), cork_c, emissive=glow, track=glow)
    # Bubbles / glint
    if not silhouette:
        for i in range(3 + (2 if is_shiny else 0)):
            bx = rng.uniform(-body_w * 0.3, body_w * 0.3)
            box((bx, body_y + rng.uniform(-0.12, 0.14), -body_w * 0.5 - 0.02), (0.05, 0.05, 0.02), _mix(liquid_c, (255, 255, 255), 0.6), emissive=True)
        glint_x = -(body_w * 0.5 + (0.11 if style == 0 else 0.05))
        glint_z = -(body_w * 0.5 + (0.09 if style == 0 else 0.04))
        box((glint_x, body_y + 0.04, glint_z), (0.04, body_h * 0.55, 0.012), (255, 255, 255), emissive=True)

    if is_shiny and not silhouette:
        motes: list[tuple[Entity, float, float]] = []
        for k in range(5):
            m = box((0.0, 0.4, 0.0), (0.05, 0.05, 0.05), (255, 236, 150), rot=(45, 45, 0), emissive=True, track=True)
            motes.append((m, k / 5.0, 0.45 + 0.8 * rng.random()))

        def _drift(motes=motes) -> None:
            now = _time.time()
            for m, ph, rad in motes:
                a = now * 1.1 + ph * math.tau
                m.position = (math.cos(a) * rad, 0.45 + 0.4 * math.sin(a * 1.4 + ph * 3.0), math.sin(a) * rad * 0.6)

        holder = Entity(parent=root)
        holder.update = _drift
        _drift()

    return root, shiny_parts
