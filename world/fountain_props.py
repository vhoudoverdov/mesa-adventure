"""Reusable stone town-fountain prop with depth and cheap animated flowing water.

Two cooperating halves so any scene (village square, temple court, keep yard) can drop one in:

* `emit_fountain_stone(box, x, y, z, ...)` emits the *static* masonry (stepped plinth, coped
  basin walls, corner piers, pedestal, upper bowl, finial) through any `box(pos, scale, rgb)`
  callback, so it is baked with the rest of the scene's static chunks.
* `spawn_fountain_water(parent, x, y, z, ...)` builds ~30 tiny unlit entities under one root
  (water surfaces, falling cascade streaks, arcing jet droplets, expanding ripples) and
  `animate_fountain_water(fw, time_s)` advances them with pure sin/mod maths - no textures,
  no per-frame allocation. Cull by toggling `fw.root.enabled` when the player is far away.

`tiers=2` is the classic pedestal fountain (jet fills the upper bowl, which spills over its
rim into the basin); `tiers=1` is a simple basin with a central stem jet.
All local dimensions are authored for scale 1.0 (basin ~2.8u square) and scaled uniformly.
Same-normal faces of distinct-coloured boxes are kept >= 0.012u apart (see add-game-content skill).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

from ursina import Entity, color
from ursina.shaders import unlit_shader

RGB = tuple[int, int, int]
BoxFn = Callable[..., object]

STONE: RGB = (128, 134, 142)
STONE_DARK: RGB = (86, 92, 100)
STONE_LIGHT: RGB = (156, 162, 170)
BASIN_FLOOR: RGB = (54, 88, 110)
WATER_RGB: RGB = (68, 168, 224)
WATER_FOAM_RGB: RGB = (214, 240, 252)

WATER_LEVEL = 0.64  # lower basin surface height (local, scale 1.0)
BOWL_WATER_LEVEL = 1.58  # upper bowl surface height
JET_BASE_2T = 2.27  # top of finial for the two-tier model
JET_BASE_1T = 1.52  # top of finial for the single-tier model


def _jet_geometry(tiers: int) -> tuple[float, float]:
    """(jet_base_y, droplet_land_y) for a tier count."""
    return (JET_BASE_2T, BOWL_WATER_LEVEL + 0.02) if tiers >= 2 else (JET_BASE_1T, WATER_LEVEL + 0.02)


def emit_fountain_stone(
    box: BoxFn,
    x: float,
    y: float,
    z: float,
    scale: float = 1.0,
    tiers: int = 2,
    stone: RGB = STONE,
    stone_dark: RGB = STONE_DARK,
    stone_light: RGB = STONE_LIGHT,
) -> None:
    """Emit static fountain masonry at world (x, y=ground, z) through `box(pos, scale, rgb)`."""
    s = scale

    def b(lx: float, ly: float, lz: float, sx: float, sy: float, sz: float, rgb: RGB, rot_y: float = 0.0) -> None:
        pos = (x + lx * s, y + ly * s, z + lz * s)
        if rot_y:
            box(pos, (sx * s, sy * s, sz * s), rgb, rot_y=rot_y)
        else:
            box(pos, (sx * s, sy * s, sz * s), rgb)

    # Stepped plinth + dark basin floor (sunken, so the water reads as having depth)
    b(0, 0.06, 0, 3.30, 0.12, 3.30, stone_dark)
    b(0, 0.14, 0, 2.10, 0.04, 2.10, BASIN_FLOOR)
    # Basin walls: N/S span full width, E/W fit between them (no overlapping faces)
    for sz_ in (-1, 1):
        b(0, 0.45, sz_ * 1.23, 2.80, 0.66, 0.34, stone)
        b(sz_ * 1.23, 0.45, 0, 0.34, 0.66, 2.12, stone)
    # Lighter coping stones capping the rim (proud of the wall on all sides)
    for sz_ in (-1, 1):
        b(0, 0.825, sz_ * 1.25, 3.00, 0.10, 0.50, stone_light)
        b(sz_ * 1.25, 0.825, 0, 0.50, 0.10, 2.00, stone_light)
    # Corner piers with capstones
    for px_ in (-1, 1):
        for pz_ in (-1, 1):
            b(px_ * 1.32, 0.57, pz_ * 1.32, 0.40, 1.10, 0.40, stone_dark)
            b(px_ * 1.32, 1.18, pz_ * 1.32, 0.30, 0.12, 0.30, stone_light, rot_y=45.0)

    if tiers >= 2:
        # Pedestal drum -> column -> upper bowl (floor + four rim walls) -> stem -> finial
        b(0, 0.27, 0, 0.90, 0.22, 0.90, stone_dark)
        b(0, 0.85, 0, 0.46, 0.95, 0.46, stone)
        b(0, 1.38, 0, 0.90, 0.14, 0.90, stone_dark)
        b(0, 1.45, 0, 1.50, 0.10, 1.50, stone_light)
        for sz_ in (-1, 1):
            b(0, 1.55, sz_ * 0.68, 1.50, 0.24, 0.14, stone_light)
            b(sz_ * 0.68, 1.55, 0, 0.14, 0.24, 1.22, stone_light)
        b(0, 1.78, 0, 0.20, 0.55, 0.20, stone)
        b(0, 2.12, 0, 0.30, 0.30, 0.30, stone_light, rot_y=45.0)
    else:
        # Single basin: squat drum + slender stem + finial rising from the floor
        b(0, 0.27, 0, 0.80, 0.22, 0.80, stone_dark)
        b(0, 0.82, 0, 0.26, 1.00, 0.26, stone)
        b(0, 1.38, 0, 0.38, 0.28, 0.38, stone_light, rot_y=45.0)


@dataclass
class FountainWater:
    """Handle for one spawned animated fountain-water rig."""

    root: Entity
    tiers: int
    phase: float
    scale: float
    lower: Entity
    upper: Entity | None
    jet: Entity
    ripples: list[Entity] = field(default_factory=list)
    droplets: list[tuple[Entity, float, float]] = field(default_factory=list)  # (ent, angle, phase)
    sheets: list[Entity] = field(default_factory=list)
    streaks: list[tuple[Entity, float]] = field(default_factory=list)  # (ent, phase)


def _wbox(
    parent: Entity,
    pos: tuple[float, float, float],
    scl: tuple[float, float, float],
    rgb: RGB,
    alpha: int = 255,
) -> Entity:
    return Entity(
        parent=parent,
        model="cube",
        position=pos,
        scale=scl,
        color=color.rgba32(rgb[0], rgb[1], rgb[2], alpha),
        shader=unlit_shader,
        unlit=True,
    )


def spawn_fountain_water(
    parent: Entity,
    x: float,
    y: float,
    z: float,
    scale: float = 1.0,
    tiers: int = 2,
    phase: float = 0.0,
) -> FountainWater:
    """Build the animated water rig for a fountain whose ground point is world (x, y, z)."""
    root = Entity(parent=parent, position=(x, y, z), scale=scale)
    jet_y, land_y = _jet_geometry(tiers)
    lower = _wbox(root, (0, WATER_LEVEL, 0), (2.08, 0.03, 2.08), WATER_RGB, 200)
    upper = _wbox(root, (0, BOWL_WATER_LEVEL, 0), (1.30, 0.03, 1.30), WATER_RGB, 215) if tiers >= 2 else None
    jet = _wbox(root, (0, jet_y + 0.2, 0), (0.07, 0.4, 0.07), WATER_FOAM_RGB, 235)
    fw = FountainWater(root=root, tiers=tiers, phase=phase, scale=scale, lower=lower, upper=upper, jet=jet)

    # Expanding ripple slabs on the lower basin (fade as they widen)
    for _ in range(2):
        fw.ripples.append(_wbox(root, (0, WATER_LEVEL + 0.022, 0), (0.5, 0.012, 0.5), WATER_FOAM_RGB, 90))

    # Arcing jet droplets that land in the bowl (tier 2) or basin (tier 1)
    for k in range(8):
        ent = _wbox(root, (0, jet_y, 0), (0.065, 0.065, 0.065), WATER_FOAM_RGB, 230)
        fw.droplets.append((ent, k * (math.tau / 8.0), k * 0.37))

    if tiers >= 2:
        # Cascade sheets spilling from the bowl rim into the basin, one per side, with falling streaks
        top, bot = 1.55, WATER_LEVEL + 0.01
        h = top - bot
        for side, (sx_, sz_) in enumerate(((0, 0.80), (0, -0.80), (0.80, 0), (-0.80, 0))):
            wide_x = sz_ != 0.0
            sheet_scale = (0.30, h, 0.05) if wide_x else (0.05, h, 0.30)
            fw.sheets.append(_wbox(root, (sx_, (top + bot) / 2.0, sz_), sheet_scale, WATER_RGB, 150))
            for j in range(3):
                off = (j - 1) * 0.09
                spos = (sx_ + (off if wide_x else 0.0), top, sz_ + (0.0 if wide_x else off))
                # Streaks sit slightly proud of the sheet face so they never co-plane with it
                if wide_x:
                    spos = (spos[0], spos[1], spos[2] + (0.035 if sz_ > 0 else -0.035))
                else:
                    spos = (spos[0] + (0.035 if sx_ > 0 else -0.035), spos[1], spos[2])
                ent = _wbox(root, spos, (0.07, 0.20, 0.07), WATER_FOAM_RGB, 210)
                fw.streaks.append((ent, (side * 0.23 + j * 0.34) % 1.0))
    return fw


def animate_fountain_water(fw: FountainWater, time_s: float) -> None:
    """Advance one fountain's water for the current time (cheap: only sin / modulo maths)."""
    t = time_s + fw.phase
    jet_y, land_y = _jet_geometry(fw.tiers)

    fw.lower.y = WATER_LEVEL + 0.010 * math.sin(t * 1.7)
    if fw.upper is not None:
        fw.upper.y = BOWL_WATER_LEVEL + 0.008 * math.sin(t * 2.3 + 1.0)

    # Jet column pulses in height
    jh = 0.42 * (0.90 + 0.15 * math.sin(t * 9.0) + 0.05 * math.sin(t * 15.3))
    fw.jet.scale_y = jh
    fw.jet.y = jet_y + jh * 0.5

    # Droplets: parabolic arc from the jet tip out to the receiving surface
    reach = 0.62 if fw.tiers >= 2 else 0.85
    for ent, ang, ph in fw.droplets:
        p = (t * 0.8 + ph) % 1.0
        r = reach * p
        ent.position = (
            math.cos(ang) * r,
            jet_y + 0.62 * 4.0 * p * (1.0 - p) - (jet_y - land_y) * p,
            math.sin(ang) * r,
        )

    # Cascade: sheet width shimmer + streaks sliding top->bottom
    top, bot = 1.55, WATER_LEVEL + 0.01
    for i, sheet in enumerate(fw.sheets):
        wob = 1.0 + 0.12 * math.sin(t * 5.0 + i * 1.7)
        if i < 2:
            sheet.scale_x = 0.30 * wob
        else:
            sheet.scale_z = 0.30 * wob
    for ent, ph in fw.streaks:
        p = (t * 0.9 + ph) % 1.0
        ent.y = top - (top - bot) * p
        ent.scale_y = 0.20 * (1.0 - 0.6 * p)

    # Ripples radiate outward and fade
    for k, rip in enumerate(fw.ripples):
        p = (t * 0.32 + k * 0.5) % 1.0
        sc = 0.5 + 1.5 * p
        rip.scale_x = sc
        rip.scale_z = sc
        rip.color = color.rgba32(WATER_FOAM_RGB[0], WATER_FOAM_RGB[1], WATER_FOAM_RGB[2], int(110 * (1.0 - p)))
        rip.y = fw.lower.y + 0.022
