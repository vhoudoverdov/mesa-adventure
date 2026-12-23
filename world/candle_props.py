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
    wax_rgb: tuple[int, int, int] | None = None,
    drip_seed: int = 0,
    include_cup: bool = True,
    cup_rgb: tuple[int, int, int] = (146, 118, 56),
    flame_specs_out: list[FlameSpec] | None = None,
    phase: float = 0.0,
    flame_scale: float = 0.92,
) -> None:
    """Place one thin, melty, tilted votive taper candle onto `lit_parent` / `unlit_parent`."""
    cx, base_y, cz = base_pos
    wcol = wax_rgb if wax_rgb is not None else WAX_PALETTES[palette_idx % len(WAX_PALETTES)]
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
    shaft_lo_w = width * 1.08
    shaft_hi_w = width * 0.94
    glow_w = shaft_lo_w + 0.018
    collar_w = glow_w + 0.018
    _cbox(piv, (0.0, height * 0.32, 0.0), (shaft_lo_w, height * 0.64, shaft_lo_w), wcol)
    _cbox(piv, (0.0, height * 0.78, 0.0), (shaft_hi_w, height * 0.44, shaft_hi_w), wcol)
    _cbox(piv, (0.0, height * 0.96, 0.0), (collar_w, 0.024, collar_w), WAX_DRIP_COL)

    # 2-3 asymmetric melted wax rivulets & wax droplets clinging down the sides (cardinal-aligned with >= 0.008u clearance)
    drip_count = 2 + (drip_seed % 2)
    collar_bot = height * 0.96 - 0.016
    for d_i in range(drip_count):
        side_idx = (drip_seed + d_i) % 4
        d_len = min(height * 0.56, 0.070 + ((drip_seed * 7 + d_i * 11) % 8) * 0.022)
        d_thick = 0.024
        d_span = max(0.012, shaft_hi_w - 0.020)
        off_n = shaft_lo_w * 0.50 + 0.001
        if side_idx == 0:
            ox, oz, sx, sz = off_n, 0.0, d_thick, d_span
        elif side_idx == 1:
            ox, oz, sx, sz = -off_n, 0.0, d_thick, d_span
        elif side_idx == 2:
            ox, oz, sx, sz = 0.0, off_n, d_span, d_thick
        else:
            ox, oz, sx, sz = 0.0, -off_n, d_span, d_thick
        top_start = min(collar_bot, height * (0.86 - d_i * 0.09))
        _cbox(piv, (ox, top_start - d_len * 0.5, oz), (sx, d_len, sz), WAX_DRIP_COL)
        drop_s = d_thick + 0.016
        _cbox(piv, (ox, top_start - d_len, oz), (drop_s, 0.022, drop_s), WAX_POOL_COL)

    # Charred dark wick protruding from the top of the melted wax
    _cbox(piv, (0.0, height + 0.020, 0.0), (0.008, 0.040, 0.008), WICK_COL)

    if is_lit:
        # Warm translucent subsurface glow in the top inch of wax right under the flame
        glow_h = min(0.080, height * 0.24)
        glow_y = max(height * 0.64 + glow_h * 0.5 + 0.008, collar_bot - glow_h * 0.5 - 0.004)
        glow_ref = Entity(parent=piv, position=(0.0, glow_y, 0.0))
        grel = glow_ref.world_position - lit_origin
        glow_ref.disable()
        _cbox(
            unlit_parent,
            (grel.x, grel.y, grel.z),
            (glow_w, glow_h, glow_w),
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
                (0.048 * flame_scale, 0.125 * flame_scale, 0.048 * flame_scale),
                FLAME_OUTER_COL,
                emissive=True,
                alpha=162,
            )
            _cbox(
                unlit_parent,
                (trel.x, trel.y + 0.038 * flame_scale, trel.z),
                (0.018 * flame_scale, 0.084 * flame_scale, 0.018 * flame_scale),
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
            (x0, y0 + 0.034 * scale, z0),
            (dish_w * 0.78, 0.014 * scale, dish_w * 0.68),
            WAX_POOL_COL,
            rot=(0.0, yaw_deg + 18.0, 0.0),
        )
        dish_top_y = y0 + 0.042 * scale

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
            (0.048 * f_scale, 0.132 * f_scale, 0.048 * f_scale),
            FLAME_OUTER_COL,
            emissive=True,
            alpha=162,
        )
        _cbox(
            fpiv,
            (0.0, 0.042 * f_scale, 0.0),
            (0.018 * f_scale, 0.088 * f_scale, 0.018 * f_scale),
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


def add_waxen_monolith(
    lit_parent: Entity,
    unlit_parent: Entity,
    pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
    *,
    flame_specs_out: list[FlameSpec] | None = None,
    phase_seed: float = 0.0,
) -> None:
    """Build The Waxen Monolith (Great Vigil Pillar): a towering ~4.3u amalgamated mountain of
    decades of distinct, differently hued candles (ivory, honey beeswax, smoked tallow, faded
    ritual crimson, dusty vigil-plum, and damp olive-tallow) melted together with cascading
    multi-colored wax rivers, half-swallowed brass relics, and a jagged crown of 28 tapers."""
    x0, y0, z0 = pos
    stone_dk = (40, 42, 52)
    stone_trim = (66, 68, 80)
    brass_old = (118, 94, 46)
    brass_dk = (78, 62, 34)
    iron_dk = (36, 38, 44)

    # Rich multi-hue melted wax strata accumulated from generations of different candles
    wax_hues: tuple[tuple[int, int, int], ...] = (
        (238, 224, 188),  # 0: bleached church ivory
        (226, 188, 102),  # 1: warm golden beeswax
        (188, 142, 66),   # 2: deep honey amber
        (174, 154, 116),  # 3: aged smoked tallow
        (162, 66, 62),    # 4: faded ritual crimson wax
        (118, 82, 126),   # 5: dusty vigil-plum wax
        (214, 194, 146),  # 6: weathered cream tallow
        (138, 146, 112),  # 7: damp moss-stained tallow
    )

    # 1. Cracked stepped octagonal stone vigil plinth with multicolored melted wax aprons spilling over it
    _cbox(lit_parent, (x0, y0 + 0.16, z0), (2.42, 0.32, 2.42), stone_dk)
    _cbox(lit_parent, (x0, y0 + 0.16, z0), (2.34, 0.30, 2.34), stone_dk, rot=(0.0, 45.0, 0.0))
    _cbox(lit_parent, (x0, y0 + 0.38, z0), (1.92, 0.14, 1.92), stone_trim)
    # Overlapping melted wax puddles in distinct hues pooled across the plinth & dripping off the stone rim
    for p_i in range(8):
        ang = p_i * (math.tau / 8.0) + 0.22
        prad = 0.62 + (p_i % 3) * 0.16
        px = x0 + math.cos(ang) * prad
        pz = z0 + math.sin(ang) * prad
        pcol = wax_hues[(p_i * 3 + 1) % len(wax_hues)]
        _cbox(lit_parent, (px, y0 + 0.47 + (p_i % 2) * 0.02, pz), (0.68, 0.07, 0.56), pcol, rot=(0.0, math.degrees(ang), 0.0))
        # Wax tongue spilling down over the outer edge of the stone plinth
        ex = x0 + math.cos(ang) * 0.98
        ez = z0 + math.sin(ang) * 0.98
        eh = 0.22 + (p_i % 4) * 0.06
        _cbox(lit_parent, (ex, y0 + 0.44 - eh * 0.5, ez), (0.14, eh, 0.12), pcol, rot=(0.0, math.degrees(ang), 0.0))

    # 2. Inner fused core spine (holds the silhouette solid while outer amalgamated candle ribs create relief)
    for ty, tw, th, h_i, try_deg in (
        (0.95, 1.24, 1.05, 3, 10.0),
        (1.68, 1.00, 0.88, 6, 34.0),
        (2.32, 0.78, 0.72, 1, -18.0),
        (2.82, 0.54, 0.44, 0, 22.0),
    ):
        _cbox(lit_parent, (x0, y0 + ty, z0), (tw, th, tw), wax_hues[h_i], rot=(0.0, try_deg, 0.0))

    # 3. 22 fused, overlapping candle-column ribs of varying heights, thicknesses, leans & distinct hues!
    #    Reads as dozens of individual giant & medium candles melted and amalgamated over decades.
    for r_i in range(22):
        if r_i < 12:
            # Outer ring of thick slumped candle columns
            ang = r_i * (math.tau / 12.0) + (r_i % 3) * 0.09
            rad = 0.58 + (r_i % 3) * 0.12
            rh = 1.15 + ((r_i * 7) % 11) * 0.14
            rw = 0.24 + (r_i % 4) * 0.055
            base_y = y0 + 0.44
        else:
            # Upper fused shoulder columns rising toward the summit
            ang = (r_i - 12) * (math.tau / 10.0) + 0.28
            rad = 0.34 + (r_i % 3) * 0.09
            rh = 1.25 + ((r_i * 5) % 9) * 0.14
            rw = 0.20 + (r_i % 3) * 0.045
            base_y = y0 + 1.28
        rx = x0 + math.cos(ang) * rad
        rz = z0 + math.sin(ang) * rad
        col = wax_hues[(r_i * 5 + 2) % len(wax_hues)]
        lean_x = math.sin(ang) * (3.5 + (r_i % 3) * 2.2)
        lean_z = -math.cos(ang) * (3.5 + ((r_i + 1) % 3) * 2.2)
        _cbox(
            lit_parent,
            (rx, base_y + rh * 0.5, rz),
            (rw, rh, rw * 0.92),
            col,
            rot=(lean_x, math.degrees(ang) + (r_i * 19.0) % 45.0, lean_z),
        )
        # Melted domed top cap on each fused column + occasional charred dead wick stub
        _cbox(
            lit_parent,
            (rx, base_y + rh + 0.02, rz),
            (rw * 1.10, 0.06, rw * 1.05),
            wax_hues[(r_i * 5 + 3) % len(wax_hues)],
            rot=(lean_x, math.degrees(ang), lean_z),
        )
        if r_i % 4 == 1:
            _cbox(lit_parent, (rx, base_y + rh + 0.07, rz), (0.018, 0.07, 0.018), WICK_COL)

    # 4. 20 cascading multi-hue wax stalactites & contrasting melted rivers running down the flanks
    for d_i in range(20):
        ang = d_i * (math.tau / 20.0) + 0.15
        rad = 0.66 + (d_i % 4) * 0.09
        dx = x0 + math.cos(ang) * rad
        dz = z0 + math.sin(ang) * rad
        dh = 0.55 + ((d_i * 11) % 7) * 0.22
        dw = 0.065 + (d_i % 3) * 0.028
        top_y = y0 + 1.45 + (d_i % 4) * 0.36
        dcol = wax_hues[(d_i * 3 + 4) % len(wax_hues)]  # intentionally contrasts with neighboring ribs!
        _cbox(lit_parent, (dx, top_y - dh * 0.5, dz), (dw, dh, dw), dcol, rot=(0.0, math.degrees(ang), 0.0))
        # Bulbous solidified drip tear at bottom of each wax river
        _cbox(lit_parent, (dx, top_y - dh - 0.03, dz), (dw * 1.45, dw * 1.45, dw * 1.45), dcol)

    # 5. Half-swallowed brass votive cups & a crooked broken iron candelabra arm embedded in the wax
    for b_i in range(6):
        ang = b_i * (math.tau / 6.0) + 0.45
        brad = 0.68 + (b_i % 2) * 0.12
        by = y0 + 0.92 + (b_i % 3) * 0.48
        _cbox(
            lit_parent,
            (x0 + math.cos(ang) * brad, by, z0 + math.sin(ang) * brad),
            (0.15, 0.09, 0.15),
            brass_old if b_i % 2 == 0 else brass_dk,
            rot=(22.0, math.degrees(ang), -18.0),
        )
    # Broken tarnished candelabra arm jutting out of the NE flank, crusted in wax
    _cbox(lit_parent, (x0 + 0.78, y0 + 1.72, z0 + 0.44), (0.52, 0.07, 0.07), iron_dk, rot=(0.0, -28.0, 24.0))
    _cbox(lit_parent, (x0 + 0.98, y0 + 1.86, z0 + 0.54), (0.18, 0.05, 0.18), brass_old, rot=(12.0, 15.0, -14.0))

    # 6. Jagged crown of 28 crooked burning tapers in varied candle hues across the summit & ledges
    for idx in range(28):
        if idx < 12:
            # Dense summit vigil crown (y = 3.00)
            ang = idx * (math.tau / 12.0) + 0.20
            rad = 0.10 + (idx % 3) * 0.12
            cy = y0 + 3.00
            ch = 0.54 + (idx % 5) * 0.16
        elif idx < 20:
            # Upper wax shoulder ring (y = 2.42)
            ang = (idx - 12) * (math.tau / 8.0) + 0.14
            rad = 0.44 + (idx % 2) * 0.09
            cy = y0 + 2.42
            ch = 0.42 + (idx % 4) * 0.13
        else:
            # Lower amalgamated ledge ring (y = 1.72)
            ang = (idx - 20) * (math.tau / 8.0) + 0.36
            rad = 0.68 + (idx % 2) * 0.08
            cy = y0 + 1.72
            ch = 0.34 + (idx % 3) * 0.12
        cx = x0 + math.cos(ang) * rad
        cz = z0 + math.sin(ang) * rad
        tilt_x = math.sin(idx * 2.1) * 10.5
        tilt_z = math.cos(idx * 1.7) * 11.5
        is_lit = idx not in (14, 23, 26)  # 25 lit + 3 guttered stubs
        add_single_votive_candle(
            lit_parent,
            unlit_parent,
            (cx, cy, cz),
            height=ch,
            width=0.046 + (idx % 3) * 0.006,
            tilt_x=tilt_x,
            tilt_z=tilt_z,
            rot_y=(idx * 37.0) % 360.0,
            is_lit=is_lit,
            palette_idx=idx % len(WAX_PALETTES),
            wax_rgb=wax_hues[(idx * 3) % len(wax_hues)],
            drip_seed=idx * 3 + 7,
            include_cup=(idx % 2 == 0),
            cup_rgb=brass_old,
            flame_specs_out=flame_specs_out,
            phase=phase_seed + idx * 1.29,
            flame_scale=0.94 + (idx % 4) * 0.08,
        )

