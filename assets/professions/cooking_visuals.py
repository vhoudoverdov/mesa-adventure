"""Ursina 3D visuals for Cooking: blocky stew bowls / pots for the Catch Book and Wiki.

Masterwork dishes get a gilded rim, glowing broth, golden garnish sparks and rising steam.
All stacked faces are offset by >= 0.012u so nothing Z-fights.
"""
from __future__ import annotations

import math
import random

from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.cooking import DishSpec
from assets.professions.fishing import FISH_BY_ID
from assets.professions.herbalism import HERB_BY_ID


def _dish_rng(spec: DishSpec) -> random.Random:
    return random.Random(sum((i + 1) * ord(c) for i, c in enumerate(spec.id)))


def create_dish_entity(
    spec: DishSpec,
    parent: Entity | None = None,
    scale: float = 1.0,
    is_shiny: bool = False,
    silhouette: bool = False,
) -> tuple[Entity, list[Entity]]:
    """Build a 3D stew bowl. `is_shiny` renders the Masterwork version; `silhouette` is the undiscovered dark mock-up."""
    root = Entity(parent=parent, scale=scale)
    shiny_parts: list[Entity] = []
    rng = _dish_rng(spec)

    if silhouette:
        bowl_c = color.rgb32(40, 46, 60)
        rim_c = color.rgb32(54, 62, 80)
        broth_c = color.rgb32(66, 76, 98)
        food_c = color.rgb32(82, 92, 114)
        leaf_c = color.rgb32(74, 84, 106)
        glow = False
    elif is_shiny:
        bowl_c = color.rgb32(*spec.bowl_rgb)
        rim_c = color.rgb32(248, 206, 84)
        broth_c = color.rgb32(*(min(255, int(c * 1.18) + 12) for c in spec.broth_rgb))
        food_c = color.rgb32(255, 236, 190)
        leaf_c = color.rgb32(176, 255, 160)
        glow = True
    else:
        bowl_c = color.rgb32(*spec.bowl_rgb)
        rim_c = color.rgb32(*(max(0, int(c * 0.78)) for c in spec.bowl_rgb))
        broth_c = color.rgb32(*spec.broth_rgb)
        food_c = color.rgb32(*FISH_BY_ID[spec.fish_ids[0]].body_rgb)
        leaf_c = color.rgb32(*spec.garnish_rgb)
        glow = False

    def box(pos, sc, col, rot=(0.0, 0.0, 0.0), emissive: bool = False, track: bool = False) -> Entity:
        e = Entity(
            parent=root,
            model="cube",
            position=pos,
            scale=sc,
            rotation=rot,
            color=col,
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )
        if track:
            shiny_parts.append(e)
        return e

    style = sum(ord(c) for c in spec.id) % 3  # 0 bowl | 1 clay pot | 2 cauldron

    if style == 1:
        # Round-shouldered clay pot with two lug handles
        box((0.0, 0.10, 0.0), (0.46, 0.20, 0.46), bowl_c)
        box((0.0, 0.31, 0.0), (0.74, 0.24, 0.74), bowl_c)
        rim_y, half = 0.45, 0.43
        box((-0.40, 0.31, 0.0), (0.10, 0.10, 0.18), rim_c)
        box((0.40, 0.31, 0.0), (0.10, 0.10, 0.18), rim_c)
    elif style == 2:
        # Squat iron-banded cauldron on three stubby legs
        for lx, lz in ((-0.26, -0.26), (0.26, -0.26), (0.0, 0.30)):
            box((lx, 0.05, lz), (0.12, 0.10, 0.12), rim_c)
        box((0.0, 0.30, 0.0), (0.82, 0.40, 0.82), bowl_c)
        box((0.0, 0.34, 0.0), (0.86, 0.06, 0.86), rim_c)
        rim_y, half = 0.53, 0.46
    else:
        # Wide stepped wooden bowl
        box((0.0, 0.08, 0.0), (0.42, 0.16, 0.42), bowl_c)
        box((0.0, 0.28, 0.0), (0.70, 0.24, 0.70), bowl_c)
        box((0.0, 0.40, 0.0), (0.78, 0.04, 0.78), bowl_c)
        rim_y, half = 0.45, 0.42

    # Rim slabs (outside the broth footprint) + broth surface
    thick = 0.07
    box((0.0, rim_y, half - thick / 2), (half * 2 + 0.02, 0.08, thick), rim_c, emissive=glow, track=True)
    box((0.0, rim_y, -half + thick / 2), (half * 2 + 0.02, 0.08, thick), rim_c, emissive=glow, track=True)
    box((half - thick / 2, rim_y, 0.0), (thick, 0.08, half * 2 - 2 * thick - 0.02), rim_c, emissive=glow, track=True)
    box((-half + thick / 2, rim_y, 0.0), (thick, 0.08, half * 2 - 2 * thick - 0.02), rim_c, emissive=glow, track=True)
    inner = (half - thick) * 2 - 0.02
    box((0.0, rim_y - 0.01, 0.0), (inner, 0.05, inner), broth_c, emissive=glow, track=glow)

    # Fish chunks bobbing in the stew
    top_y = rim_y + 0.05
    n_chunks = 3 + len(spec.fish_ids)
    for i in range(n_chunks):
        ang = rng.uniform(0.0, math.tau)
        rad = rng.uniform(0.0, inner * 0.30)
        w = rng.uniform(0.12, 0.20)
        box(
            (math.cos(ang) * rad, top_y + 0.006 * i, math.sin(ang) * rad),
            (w, 0.05, w * rng.uniform(0.7, 1.2)),
            food_c,
            rot=(0, rng.uniform(0, 90), 0),
            emissive=glow,
            track=glow,
        )

    # Herb garnish leaves (tinted by the dish's herbs)
    herb_cols: list[tuple[int, int, int]] = [
        HERB_BY_ID[sid].stem_rgb for sid, _ in spec.ingredients if sid in HERB_BY_ID
    ]
    for i in range(4 + len(herb_cols)):
        ang = rng.uniform(0.0, math.tau)
        rad = rng.uniform(inner * 0.10, inner * 0.38)
        lc = leaf_c if (silhouette or is_shiny) else color.rgb32(*herb_cols[i % len(herb_cols)])
        box(
            (math.cos(ang) * rad, top_y + 0.045 + 0.006 * i, math.sin(ang) * rad),
            (0.07, 0.025, 0.14),
            lc,
            rot=(rng.uniform(-12, 12), rng.uniform(0, 180), rng.uniform(-12, 12)),
            emissive=glow,
            track=glow,
        )

    # Steam wisps (pale; golden for Masterwork)
    if not silhouette:
        steam_c = color.rgb32(255, 238, 168) if is_shiny else color.rgb32(226, 232, 240)
        for sx, sz, h in ((-0.12, 0.06, 0.20), (0.06, -0.10, 0.28), (0.14, 0.10, 0.16)):
            box((sx, top_y + 0.20 + h * 0.4, sz), (0.05, h, 0.05), steam_c, emissive=True, track=is_shiny)

    if is_shiny and not silhouette:
        for sx, sz in ((-0.30, 0.30), (0.32, -0.28), (0.0, 0.0)):
            box((sx, top_y + 0.46, sz), (0.06, 0.06, 0.06), color.rgb32(255, 244, 150), rot=(45, 45, 0), emissive=True, track=True)

    return root, shiny_parts
