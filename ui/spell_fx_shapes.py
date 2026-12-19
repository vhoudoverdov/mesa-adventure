"""Shared spell-FX geometry: single source of truth for visuals used by BOTH monsters and the player.

Monster renderers (`assets/combat/visuals.py`) and the player aura (`ui/buff_bar_ui.py`) must build
and animate these shapes through this module so the same spell always looks the same.
"""
from __future__ import annotations

import math

from ursina import Entity, Mesh, Vec3, color
from ursina.shaders import unlit_shader

# Adept's Fervor overhead cross
FERVOR_CROSS_RGB: tuple[int, int, int] = (232, 38, 44)
FERVOR_CROSS_PARTS: tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...] = (
    ((0.0, 0.0, 0.0), (0.11, 0.52, 0.11)),   # vertical bar
    ((0.0, 0.08, 0.0), (0.38, 0.11, 0.11)),  # crossbar
)


def build_fervor_cross(parent: Entity | None = None) -> Entity:
    """Build the glowing crimson cross root (disabled; caller enables/positions it)."""
    root = Entity(parent=parent, enabled=False)
    for pos, scl in FERVOR_CROSS_PARTS:
        Entity(
            parent=root,
            model="cube",
            position=pos,
            scale=scl,
            color=color.rgb32(*FERVOR_CROSS_RGB),
            shader=unlit_shader,
            unlit=True,
        )
    return root


def pose_fervor_cross(root: Entity, x: float, y: float, z: float, time_s: float) -> None:
    """Hover the cross 2.38 above the feet at (x, y, z) with the shared bob / spin / pulse."""
    bob = math.sin(time_s * 3.4) * 0.08
    pulse = 0.96 + 0.08 * math.sin(time_s * 6.0)
    root.position = (x, y + 2.38 + bob, z)
    root.rotation_y = time_s * 72.0
    root.scale = (pulse, pulse, pulse)


def build_frozen_analog_clock(parent: Entity | None = None) -> Entity:
    """Build a crisp 3D blocky white-and-black analog clock with numbers (12, 3, 6, 9) and two frozen hands.

    Double-sided (+Z and -Z faces) with strictly staggered Z planes (>= 0.008u spacing) for zero Z-fighting.
    """
    root = Entity(parent=parent)
    blk = color.rgb32(18, 20, 26)
    wht = color.rgb32(250, 252, 255)

    # Black outer analog clock block bezel + top crown lug (z faces at +-0.040)
    Entity(parent=root, model="cube", position=(0.0, 0.0, 0.0), scale=(0.44, 0.44, 0.080), color=blk, shader=unlit_shader, unlit=True)
    Entity(parent=root, model="cube", position=(0.0, 0.246, 0.0), scale=(0.10, 0.052, 0.056), color=blk, shader=unlit_shader, unlit=True)
    # Crisp white clock dial proud of bezel on both sides (z faces at +-0.052, inset to 0.36x0.36)
    Entity(parent=root, model="cube", position=(0.0, 0.0, 0.0), scale=(0.36, 0.36, 0.104), color=wht, shader=unlit_shader, unlit=True)

    # Pixel-blocky numerals (12, 3, 6, 9) + 8 hour ticks proud at z = +-0.062 (inner face buried at +-0.038)
    num_bars: tuple[tuple[float, float, float, float], ...] = (
        # '12' at top
        (-0.022, 0.128, 0.011, 0.042),
        (0.014, 0.144, 0.026, 0.009),
        (0.022, 0.136, 0.009, 0.007),
        (0.014, 0.128, 0.026, 0.009),
        (0.006, 0.120, 0.009, 0.007),
        (0.014, 0.112, 0.026, 0.009),
        # '3' on right
        (0.128, 0.016, 0.024, 0.009),
        (0.130, 0.000, 0.020, 0.009),
        (0.128, -0.016, 0.024, 0.009),
        (0.136, 0.008, 0.009, 0.007),
        (0.136, -0.008, 0.009, 0.007),
        # '6' at bottom
        (0.000, -0.112, 0.024, 0.009),
        (0.000, -0.128, 0.024, 0.009),
        (0.000, -0.144, 0.024, 0.009),
        (-0.008, -0.120, 0.009, 0.007),
        (-0.008, -0.136, 0.009, 0.007),
        (0.008, -0.136, 0.009, 0.007),
        # '9' on left
        (-0.128, 0.016, 0.024, 0.009),
        (-0.128, 0.000, 0.024, 0.009),
        (-0.128, -0.016, 0.024, 0.009),
        (-0.136, 0.008, 0.009, 0.007),
        (-0.120, 0.008, 0.009, 0.007),
        (-0.120, -0.008, 0.009, 0.007),
    )
    tick_angles_deg = (30, 60, 120, 150, 210, 240, 300, 330)
    for sgn in (1.0, -1.0):
        for bx, by, bw, bh in num_bars:
            Entity(
                parent=root,
                model="cube",
                position=(bx * sgn, by, sgn * 0.050),
                scale=(bw, bh, 0.024),
                color=blk,
                shader=unlit_shader,
                unlit=True,
            )
        for ang_d in tick_angles_deg:
            ar = math.radians(ang_d)
            tx = math.sin(ar) * 0.134
            ty = math.cos(ar) * 0.134
            Entity(
                parent=root,
                model="cube",
                position=(tx * sgn, ty, sgn * 0.050),
                scale=(0.013, 0.013, 0.024),
                color=blk,
                shader=unlit_shader,
                unlit=True,
            )
        # Frozen short hour hand (~10 o'clock, outer face +-0.070)
        Entity(
            parent=root,
            model="cube",
            position=(-0.036 * sgn, 0.021, sgn * 0.056),
            scale=(0.088, 0.021, 0.028),
            rotation=(0.0, 0.0, -30.0 * sgn),
            color=blk,
            shader=unlit_shader,
            unlit=True,
        )
        # Frozen longer minute hand (~2 o'clock, outer face +-0.078)
        Entity(
            parent=root,
            model="cube",
            position=(0.050 * sgn, 0.029, sgn * 0.060),
            scale=(0.124, 0.014, 0.036),
            rotation=(0.0, 0.0, 30.0 * sgn),
            color=blk,
            shader=unlit_shader,
            unlit=True,
        )
        # Center arbor pin cap (outer face +-0.086)
        Entity(
            parent=root,
            model="cube",
            position=(0.0, 0.0, sgn * 0.064),
            scale=(0.028, 0.028, 0.044),
            color=blk,
            shader=unlit_shader,
            unlit=True,
        )
    return root


def make_rising_ring_mesh(
    segments: int = 24,
    inner_r: float = 0.58,
    outer_r: float = 0.70,
    band_h: float = 0.065,
) -> Mesh:
    """Build a crisp hollow glowing circle (horizontal ring + thin vertical rim) visible from all camera angles."""
    verts: list[Vec3] = []
    half_h = band_h * 0.5
    for i in range(segments):
        a0 = (2.0 * math.pi * i) / segments
        a1 = (2.0 * math.pi * (i + 1)) / segments
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)

        # Horizontal annulus quad (2 triangles) — reads clearly from isometric & elevated 3rd-person
        i0 = Vec3(c0 * inner_r, 0.0, s0 * inner_r)
        o0 = Vec3(c0 * outer_r, 0.0, s0 * outer_r)
        i1 = Vec3(c1 * inner_r, 0.0, s1 * inner_r)
        o1 = Vec3(c1 * outer_r, 0.0, s1 * outer_r)
        verts.extend([i0, o0, o1, i0, o1, i1])

        # Thin vertical outer ribbon (2 triangles) — reads clearly from low/side-on 3rd-person
        ob0 = Vec3(c0 * outer_r, -half_h, s0 * outer_r)
        ot0 = Vec3(c0 * outer_r, half_h, s0 * outer_r)
        ob1 = Vec3(c1 * outer_r, -half_h, s1 * outer_r)
        ot1 = Vec3(c1 * outer_r, half_h, s1 * outer_r)
        verts.extend([ob0, ot0, ot1, ob0, ot1, ob1])

    from world.mesh_utils import release_static_mesh_buffers

    m = Mesh(vertices=verts, mode="triangle", static=True)
    release_static_mesh_buffers(m)
    return m


# Arrow glyph (Haste = pointing up, Slow-style falling arrows = pointing down)
ARROW_GLYPH_PARTS: tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...] = (
    ((0.0, 0.24, 0.0), (0.09, 0.32, 0.09)),   # shaft
    ((0.0, 0.05, 0.0), (0.30, 0.08, 0.09)),   # head wide shoulders
    ((0.0, -0.03, 0.0), (0.20, 0.08, 0.09)),  # head mid taper
    ((0.0, -0.11, 0.0), (0.10, 0.08, 0.09)),  # head sharp tip
)


def build_arrow_glyph(
    parent: Entity,
    pointing_up: bool = False,
    colors: tuple | None = None,
    default_rgba: tuple[int, int, int, int] = (244, 134, 34, 224),
) -> list[Entity]:
    """Build one crisp 4-piece blocky arrow (shared by player and monster auras). Default points down."""
    sgn = -1.0 if pointing_up else 1.0
    parts: list[Entity] = []
    for idx, (pos, scl) in enumerate(ARROW_GLYPH_PARTS):
        rgba = colors[idx] if colors else default_rgba
        parts.append(
            Entity(
                parent=parent,
                model="cube",
                position=(pos[0], pos[1] * sgn, pos[2]),
                scale=scl,
                color=color.rgba32(*rgba),
                shader=unlit_shader,
                unlit=True,
            )
        )
    return parts


def pose_rising_ring(
    ring: Entity,
    index: int,
    p: float,
    x: float,
    y: float,
    z: float,
    time_s: float,
    c_base: tuple[int, int, int],
    c_hi: tuple[int, int, int],
) -> None:
    """Pose one rising ward/bless ring at rise progress `p` (0 -> 1): rise, widen, flatten, tint, fade."""
    ring.position = (x, y + 0.08 + p * 1.78, z)
    rad_sc = 0.88 + 0.32 * p
    if p < 0.14:
        fade = p / 0.14
    elif p > 0.66:
        fade = max(0.0, (1.0 - p) / 0.34)
    else:
        fade = 1.0
    ring.scale = (rad_sc, 1.0 - 0.35 * p, rad_sc)
    ring.rotation_y = time_s * 48.0 + index * 60.0
    mix = 0.45 * p
    ring.color = color.rgba32(
        int(c_base[0] + (c_hi[0] - c_base[0]) * mix),
        int(c_base[1] + (c_hi[1] - c_base[1]) * mix),
        int(c_base[2] + (c_hi[2] - c_base[2]) * mix),
        int(round(220 * fade)),
    )


def style_orbit_bar(bar: Entity, kind: str, i: int) -> None:
    """Static model/scale/rotation of one orbiting mote for `kind` in heal / regen / enrage / bless."""
    if kind == "enrage":
        bar.model = "sphere"
        s = 0.21 if i % 2 == 0 else 0.15
        bar.scale = (s, s, s)
        bar.rotation = (0.0, 0.0, 0.0)
        return
    bar.model = "cube"
    if kind == "regen":
        bar.scale = (0.16, 0.16, 0.06) if i % 2 == 0 else (0.07, 0.26, 0.07)
        bar.rotation = (0.0, 0.0, 45.0 if i % 2 == 0 else 0.0)
    elif kind == "heal":
        bar.scale = (0.08, 0.36, 0.08) if i % 2 == 0 else (0.15, 0.15, 0.15)
        bar.rotation = (0.0, 0.0, 0.0)
    else:  # bless
        bar.scale = (0.08, 0.34, 0.08) if i % 2 == 0 else (0.14, 0.14, 0.14)
        bar.rotation = (0.0, 0.0, 0.0 if i % 2 == 0 else 45.0)


def pose_orbit_bar(
    bar: Entity, kind: str, i: int, n: int, x: float, y: float, z: float, time_s: float, rad: float | None = None
) -> None:
    """Animate one orbiting mote around (x, y, z) feet position; shared by player and monster auras."""
    if rad is None:
        rad = 0.80 if kind == "enrage" else 0.78
    spin = time_s * (3.1 if kind == "enrage" else (2.4 if kind == "heal" else 1.85))
    ang = spin + i * (2.0 * math.pi / n)
    if kind == "enrage":
        by = 0.92 + math.sin(time_s * 4.8 + i * 1.15) * 0.48
        pulse = 1.0 + 0.16 * math.sin(time_s * 7.5 + i * 0.9)
        base_s = 0.21 if i % 2 == 0 else 0.15
        bar.scale = (base_s * pulse, base_s * pulse, base_s * pulse)
    elif kind == "regen":
        by = 0.34 + ((time_s * 0.72 + i * 0.28) % 1.32)
        if i % 2 == 0:
            bar.rotation_z = 45.0 + time_s * 55.0
    else:
        by = 0.36 + ((time_s * 0.85 + i * 0.31) % 1.25)
        if i % 2 == 1:
            bar.rotation_x = 35.0 + time_s * 70.0
            bar.rotation_z = 45.0 + time_s * 50.0
    bar.position = (x + math.cos(ang) * rad, y + by, z + math.sin(ang) * rad)
    bar.rotation_y = math.degrees(ang)
