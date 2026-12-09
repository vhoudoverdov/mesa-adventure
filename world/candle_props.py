"""Reusable thin, melty, organically tilted votive taper candle cluster props.

Provides 5 compact 2-to-4 candle variants (`duo_lean`, `trio_huddle`, `trio_stub`,
`quartet_altar`, `duo_tall`) plus shared upright flickering flame helpers so tombs,
temples, libraries, taverns, fortresses, and the Sunken Bell-Shrine all share the
same refined candle aesthetic.
"""
from __future__ import annotations

import math

from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

# Per-candle spec: (ox, oz, height, width, tilt_x, tilt_z, rot_y, is_lit, palette_idx)
CandleSpec = tuple[float, float, float, float, float, float, float, bool, int]
# Flame spawn spec: (x, y, z, flame_scale, phase)
FlameSpec = tuple[float, float, float, float, float]

WAX_PALETTES: tuple[tuple[int, int, int], ...] = (
    (236, 218, 168),  # pale ivory beeswax
    (230, 202, 132),  # warm honey beeswax
    (242, 226, 182),  # bleached church taper
    (222, 190, 118),  # aged amber tallow
)
WAX_DRIP_COL: tuple[int, int, int] = (224, 198, 138)
WAX_POOL_COL: tuple[int, int, int] = (214, 188, 132)
WAX_TIP_GLOW: tuple[int, int, int] = (248, 204, 112)
WICK_COL: tuple[int, int, int] = (24, 20, 18)
FLAME_OUTER_COL: tuple[int, int, int] = (255, 174, 48)
FLAME_CORE_COL: tuple[int, int, int] = (255, 250, 216)

# 5 compact 2-to-4 votive candle cluster models for natural drop-in variety across zones
CANDLE_CLUSTER_VARIANTS: dict[str, tuple[CandleSpec, ...]] = {
    # 2 candles: one tall slender taper + one shorter melted companion leaning slightly apart
    "duo_lean": (
        (-0.042, 0.015, 0.40, 0.042, 4.0, -7.5, 16.0, True, 0),
        (0.046, -0.022, 0.25, 0.040, -5.5, 8.5, 42.0, True, 1),
    ),
    # 3 candles: classic staggered-height huddle for reading tables, mantles & nightstands
    "trio_huddle": (
        (-0.058, 0.028, 0.44, 0.042, 3.5, -6.5, 12.0, True, 2),
        (0.022, 0.042, 0.33, 0.040, -6.0, 5.0, 34.0, True, 0),
        (0.056, -0.036, 0.23, 0.042, 7.0, 9.0, 58.0, True, 1),
    ),
    # 3 candles (2 lit + 1 burned-down guttered stub): eerie lived-in look for chapels & ruins
    "trio_stub": (
        (-0.054, 0.022, 0.46, 0.042, -4.5, -8.5, 22.0, True, 1),
        (0.048, 0.030, 0.34, 0.040, 6.5, 10.0, 48.0, True, 0),
        (0.004, -0.052, 0.16, 0.046, -3.0, 4.0, 15.0, False, 3),
    ),
    # 4 candles: fuller votive bouquet for church altars, lecterns & large communal tables
    "quartet_altar": (
        (-0.072, 0.038, 0.50, 0.042, 3.0, -7.0, 14.0, True, 2),
        (-0.008, 0.056, 0.39, 0.040, -5.0, 4.5, 31.0, True, 0),
        (0.068, 0.014, 0.45, 0.042, 4.5, 8.5, 52.0, True, 1),
        (0.018, -0.056, 0.26, 0.044, -7.5, -5.5, 26.0, True, 3),
    ),
    # 2 tall slender tapers leaning gracefully apart — ideal for narrow stands & candelabras
    "duo_tall": (
        (-0.038, 0.008, 0.52, 0.040, 2.5, -6.0, 19.0, True, 2),
        (0.040, -0.012, 0.38, 0.038, -4.5, 7.5, 44.0, True, 0),
    ),
}

CANDLE_VARIANT_NAMES: tuple[str, ...] = tuple(CANDLE_CLUSTER_VARIANTS.keys())


def _cbox(
    parent: Entity,
    pos: tuple[float, float, float],
    scale: tuple[float, float, float],
    rgb: tuple[int, int, int],
    *,
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    emissive: bool = False,
    alpha: int | None = None,
) -> Entity:
    col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
    return Entity(
        parent=parent,
        model="cube",
        position=pos,
        scale=scale,
        rotation=rot,
        color=col,
        shader=unlit_shader if emissive else lit_with_shadows_shader,
        unlit=emissive,
    )


def add_single_votive_candle(
    lit_parent: Entity,
    unlit_parent: Entity,
    base_pos: tuple[float, float, float],
    *,
    height: float,
    width: float = 0.042,
    tilt_x: float = 0.0,
    tilt_z: float = 0.0,
    rot_y: float = 0.0,
    is_lit: bool = True,
    palette_idx: int = 0,
    drip_seed: int = 0,
    include_cup: bool = True,
    cup_rgb: tuple[int, int, int] = (146, 118, 56),
    flame_specs_out: list[FlameSpec] | None = None,
    phase: float = 0.0,
    flame_scale: float = 0.92,
) -> None:
    """Place one thin, melty, tilted votive taper candle onto `lit_parent` / `unlit_parent`."""
    cx, base_y, cz = base_pos
    wcol = WAX_PALETTES[palette_idx % len(WAX_PALETTES)]
    lit_origin = lit_parent.world_position

    if include_cup:
        _cbox(
            lit_parent,
            (cx, base_y + 0.022, cz),
            (width * 1.95, 0.048, width * 1.95),
            cup_rgb,
            rot=(0.0, rot_y, 0.0),
        )
        shaft_y = base_y + 0.036
    else:
        shaft_y = base_y

    # Tilted candle pivot so wax shaft, melted drips & charred wick lean cohesively
    piv = Entity(parent=lit_parent, position=(cx, shaft_y, cz), rotation=(tilt_x, rot_y, tilt_z))
    _cbox(piv, (0.0, height * 0.32, 0.0), (width * 1.08, height * 0.64, width * 1.08), wcol)
    _cbox(piv, (0.0, height * 0.78, 0.0), (width * 0.94, height * 0.44, width * 0.94), wcol)
    _cbox(piv, (0.0, height * 0.96, 0.0), (width * 1.18, 0.024, width * 1.18), WAX_DRIP_COL)

    # 2-3 asymmetric melted wax rivulets & wax droplets clinging down the sides
    drip_count = 2 + (drip_seed % 2)
    for d_i in range(drip_count):
        ang = (drip_seed * 1.9 + d_i * 2.25) % math.tau
        d_len = min(height * 0.62, 0.075 + ((drip_seed * 7 + d_i * 11) % 8) * 0.026)
        d_w = width * (0.38 + (d_i % 2) * 0.12)
        ox = math.cos(ang) * (width * 0.50)
        oz = math.sin(ang) * (width * 0.50)
        top_start = height * (0.94 - d_i * 0.08)
        _cbox(piv, (ox, top_start - d_len * 0.5, oz), (d_w, d_len, d_w), WAX_DRIP_COL)
        _cbox(piv, (ox * 1.08, top_start - d_len, oz * 1.08), (d_w * 1.35, d_w * 1.35, d_w * 1.35), WAX_POOL_COL)

    # Charred dark wick protruding from the top of the melted wax
    _cbox(piv, (0.0, height + 0.020, 0.0), (0.008, 0.040, 0.008), WICK_COL)

    if is_lit:
        # Warm translucent subsurface glow in the top inch of wax right under the flame
        glow_ref = Entity(parent=piv, position=(0.0, max(0.04, height - 0.042), 0.0))
        grel = glow_ref.world_position - lit_origin
        glow_ref.disable()
        glow_h = min(0.095, height * 0.28)
        _cbox(
            unlit_parent,
            (grel.x, grel.y, grel.z),
            (width * 1.04, glow_h, width * 1.04),
            WAX_TIP_GLOW,
            rot=(tilt_x, rot_y, tilt_z),
            emissive=True,
        )

        # Exact upright wick tip position for the flame (always rises vertically against gravity)
        tip_ref = Entity(parent=piv, position=(0.0, height + 0.040, 0.0))
        trel = tip_ref.world_position - lit_origin
        tip_ref.disable()
        if flame_specs_out is not None:
            flame_specs_out.append((trel.x, trel.y, trel.z, flame_scale, phase))
        else:
            # Static upright two-layer teardrop flame fallback
            _cbox(
                unlit_parent,
                (trel.x, trel.y + 0.052 * flame_scale, trel.z),
                (0.038 * flame_scale, 0.125 * flame_scale, 0.038 * flame_scale),
                FLAME_OUTER_COL,
                emissive=True,
                alpha=162,
            )
            _cbox(
                unlit_parent,
                (trel.x, trel.y + 0.038 * flame_scale, trel.z),
                (0.019 * flame_scale, 0.084 * flame_scale, 0.019 * flame_scale),
                FLAME_CORE_COL,
                emissive=True,
            )


def add_votive_candle_cluster(
    lit_parent: Entity,
    unlit_parent: Entity,
    pos: tuple[float, float, float],
    *,
    variant: str | int = 0,
    scale: float = 1.0,
    yaw_deg: float = 0.0,
    include_dish: bool = True,
    dish_rgb: tuple[int, int, int] = (118, 96, 48),
    cup_rgb: tuple[int, int, int] = (146, 118, 56),
    flame_specs_out: list[FlameSpec] | None = None,
    phase_seed: float = 0.0,
) -> None:
    """Drop in a compact 2-to-4 votive candle cluster resting on surface `pos = (x, surface_y, z)`."""
    if isinstance(variant, int):
        v_name = CANDLE_VARIANT_NAMES[variant % len(CANDLE_VARIANT_NAMES)]
    else:
        v_name = variant if variant in CANDLE_CLUSTER_VARIANTS else "trio_huddle"
    specs = CANDLE_CLUSTER_VARIANTS[v_name]

    x0, y0, z0 = pos
    rad = math.radians(yaw_deg)
    cos_y, sin_y = math.cos(rad), math.sin(rad)

    dish_top_y = y0
    if include_dish:
        dish_w = (0.24 if len(specs) <= 2 else 0.29 if len(specs) == 3 else 0.34) * scale
        _cbox(lit_parent, (x0, y0 + 0.014 * scale, z0), (dish_w, 0.028 * scale, dish_w * 0.90), dish_rgb, rot=(0.0, yaw_deg, 0.0))
        _cbox(
            lit_parent,
            (x0, y0 + 0.030 * scale, z0),
            (dish_w * 0.78, 0.014 * scale, dish_w * 0.68),
            WAX_POOL_COL,
            rot=(0.0, yaw_deg + 18.0, 0.0),
        )
        dish_top_y = y0 + 0.032 * scale

    for idx, (ox, oz, ch, cw, rx, rz, ry, is_lit, pal_i) in enumerate(specs):
        rx_off = (ox * cos_y - oz * sin_y) * scale
        rz_off = (ox * sin_y + oz * cos_y) * scale
        add_single_votive_candle(
            lit_parent,
            unlit_parent,
            (x0 + rx_off, dish_top_y, z0 + rz_off),
            height=ch * scale,
            width=cw * scale,
            tilt_x=rx,
            tilt_z=rz,
            rot_y=ry + yaw_deg,
            is_lit=is_lit,
            palette_idx=pal_i,
            drip_seed=int(abs(phase_seed * 13.0)) + idx * 5,
            include_cup=True,
            cup_rgb=cup_rgb,
            flame_specs_out=flame_specs_out,
            phase=phase_seed + idx * 1.43,
            flame_scale=(0.84 + (idx % 3) * 0.08) * max(0.75, scale),
        )


def spawn_candle_flames(parent: Entity, flame_specs: list[FlameSpec]) -> list[tuple[Entity, float, float]]:
    """Spawn upright two-layer animated teardrop flames for every recorded `FlameSpec`."""
    flames: list[tuple[Entity, float, float]] = []
    for tx, ty, tz, f_scale, phase in flame_specs:
        fpiv = Entity(parent=parent, position=(tx, ty, tz))
        _cbox(
            fpiv,
            (0.0, 0.056 * f_scale, 0.0),
            (0.040 * f_scale, 0.132 * f_scale, 0.040 * f_scale),
            FLAME_OUTER_COL,
            emissive=True,
            alpha=162,
        )
        _cbox(
            fpiv,
            (0.0, 0.042 * f_scale, 0.0),
            (0.020 * f_scale, 0.088 * f_scale, 0.020 * f_scale),
            FLAME_CORE_COL,
            emissive=True,
        )
        flames.append((fpiv, f_scale, phase))
    return flames


def animate_candle_flames(flames: list[tuple[Entity, float, float]], elapsed: float) -> None:
    """Organic multi-harmonic flicker & gentle draft sway for all spawned votive flames."""
    for fpiv, _f_scale, phase in flames:
        f1 = math.sin(elapsed * 9.6 + phase)
        f2 = math.sin(elapsed * 16.4 + phase * 1.7)
        f3 = math.sin(elapsed * 4.2 + phase * 0.65)
        sy = 1.0 + 0.16 * f1 + 0.09 * f2
        sx = 1.0 - 0.06 * f1 + 0.05 * f3
        fpiv.scale = (sx, sy, sx)
        fpiv.rotation = (math.cos(elapsed * 5.1 + phase) * 5.2, 0.0, f3 * 7.8 + f1 * 3.4)
