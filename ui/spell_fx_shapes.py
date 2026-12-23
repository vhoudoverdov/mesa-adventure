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


# Golden halo shown briefly over the player after respawning and a mercenary after being revived
REVIVE_HALO_SECONDS: float = 3.0
REVIVE_HALO_Y: float = 2.02
_REVIVE_HALO_RINGS: tuple[tuple[tuple[float, float, float], tuple[int, int, int, int]], ...] = (
    ((0.32, 0.7, 0.32), (255, 224, 96, 245)),
    ((0.37, 0.45, 0.37), (255, 210, 72, 75)),  # soft outer glow
)


def build_revive_halo(parent: Entity, y: float = REVIVE_HALO_Y) -> Entity:
    """Build the halo above a rig's head; the caller animates it and destroys it."""
    root = Entity(parent=parent, position=(0.0, y, 0.0))
    for scale, rgba in _REVIVE_HALO_RINGS:
        Entity(
            parent=root,
            model=make_rising_ring_mesh(),
            scale=scale,
            color=color.rgba32(*rgba),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
        )
    return root


def animate_revive_halo(root: Entity, remaining: float, dt: float, y: float = REVIVE_HALO_Y) -> None:
    """Bob, spin and fade out a halo with `remaining` seconds left."""
    root.y = y + 0.05 * math.sin((REVIVE_HALO_SECONDS - remaining) * 4.5)
    root.rotation_y = (root.rotation_y + 90.0 * dt) % 360.0
    fade = min(1.0, remaining / 0.6)
    for ring, (_scale, rgba) in zip(root.children, _REVIVE_HALO_RINGS):
        ring.alpha = (rgba[3] / 255.0) * fade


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


# ---------------------------------------------------------------------------------------------------------------------
# Affliction-spell glyphs (Poison, Frailty, Silence, Sleep, Dread, Charm) - shared by monsters AND the player aura.
# Each kind is a small bundle of blocky unlit cubes. `build_status_glyph` returns a disabled root; `pose_status_glyph`
# animates it every frame (feet at (x, y, z); `head_y` is the overhead anchor, 2.3 for a human-sized rig).
# ---------------------------------------------------------------------------------------------------------------------

# Spell `aura_style` -> glyph kind (player buff-bar aura and Wiki share this mapping).
STATUS_GLYPH_STYLES: dict[str, str] = {
    "venom_bolt": "poison", "venom_mist": "poison", "frail_shards": "frailty", "silence_seal": "silence",
    "sleep_zzz": "sleep", "dread_eyes": "dread", "charm_hearts": "charm",
}
STATUS_GLYPH_RGB: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "poison": ((86, 214, 64), (214, 255, 120)),
    "frailty": ((176, 112, 240), (255, 226, 140)),
    "silence": ((88, 70, 140), (232, 224, 255)),
    "sleep": ((112, 150, 255), (226, 238, 255)),
    "dread": ((96, 64, 142), (244, 244, 255)),
    "charm": ((255, 106, 168), (255, 218, 234)),
}


def _glyph_cube(parent: Entity, pos, scl, rgb, alpha: int = 235, rot=(0.0, 0.0, 0.0)) -> Entity:
    return Entity(
        parent=parent, model="cube", position=pos, scale=scl, rotation=rot,
        color=color.rgba32(rgb[0], rgb[1], rgb[2], alpha), shader=unlit_shader, unlit=True,
    )


def _glyph_item(root: Entity) -> Entity:
    item = Entity(parent=root)
    item.parts = []  # type: ignore[attr-defined]  # (cube, rgb) pairs so alpha can be re-applied each frame
    return item


def _item_cube(item: Entity, pos, scl, rgb, rot=(0.0, 0.0, 0.0)) -> None:
    item.parts.append((_glyph_cube(item, pos, scl, rgb, 235, rot), rgb))  # type: ignore[attr-defined]


def _item_alpha(item: Entity, a: float) -> None:
    ia = int(max(0.0, min(1.0, a)) * 240)
    for cube, rgb in item.parts:  # type: ignore[attr-defined]
        cube.color = color.rgba32(rgb[0], rgb[1], rgb[2], ia)


def build_status_glyph(kind: str, parent: Entity | None = None) -> Entity:
    """Build the (disabled) glyph root for `kind` (`poison|frailty|silence|sleep|dread|charm`)."""
    main_rgb, hi_rgb = STATUS_GLYPH_RGB[kind]
    root = Entity(parent=parent, enabled=False)
    root.glyph_kind = kind  # type: ignore[attr-defined]
    root.items = []  # type: ignore[attr-defined]
    if kind == "poison":  # a rising spiral of toxic bubbles
        for i in range(8):
            it = _glyph_item(root)
            rgb = main_rgb if i % 2 == 0 else hi_rgb
            _item_cube(it, (0, 0, 0), (0.16, 0.16, 0.16), rgb, (20.0 * i, 35.0 * i, 0.0))
            _item_cube(it, (0.02, 0.03, 0.0), (0.06, 0.06, 0.06), (255, 255, 255))  # glint
            root.items.append(it)  # type: ignore[attr-defined]
    elif kind == "frailty":  # splintering shards orbiting the body + a cracked weak-point X underfoot
        for i in range(6):
            it = _glyph_item(root)
            _item_cube(it, (0, 0, 0), (0.05, 0.34, 0.05), main_rgb if i % 2 == 0 else hi_rgb, (0.0, 0.0, 28.0))
            root.items.append(it)  # type: ignore[attr-defined]
        floor = _glyph_item(root)
        _item_cube(floor, (0, 0.03, 0), (1.25, 0.02, 0.075), hi_rgb, (0.0, 45.0, 0.0))
        _item_cube(floor, (0, 0.05, 0), (1.25, 0.02, 0.075), main_rgb, (0.0, -45.0, 0.0))
        root.floor_x = floor  # type: ignore[attr-defined]
    elif kind == "silence":  # a "no" sign: sealed rune ring slashed through
        ring = _glyph_item(root)
        for j in range(12):
            a = j * math.tau / 12.0
            _item_cube(ring, (math.cos(a) * 0.30, math.sin(a) * 0.30, 0.0), (0.085, 0.085, 0.06), main_rgb, (0.0, 0.0, math.degrees(a)))
        _item_cube(ring, (0, 0, 0.045), (0.78, 0.075, 0.05), hi_rgb, (0.0, 0.0, -45.0))
        root.items.append(ring)  # type: ignore[attr-defined]
    elif kind == "sleep":  # three drifting Zs
        for _ in range(3):
            it = _glyph_item(root)
            _item_cube(it, (0.0, 0.11, 0.0), (0.24, 0.05, 0.068), hi_rgb)
            _item_cube(it, (0.0, -0.11, 0.0), (0.24, 0.05, 0.068), hi_rgb)
            _item_cube(it, (0.0, 0.0, 0.0), (0.30, 0.05, 0.032), main_rgb, (0.0, 0.0, -38.0))
            root.items.append(it)  # type: ignore[attr-defined]
    elif kind == "dread":  # wide, shaking eyes + sweat drops
        eyes = _glyph_item(root)
        for sx in (-0.15, 0.15):
            _item_cube(eyes, (sx, 0.0, 0.0), (0.19, 0.25, 0.05), hi_rgb)
            _item_cube(eyes, (sx, 0.0, 0.04), (0.06, 0.08, 0.04), (20, 14, 30))
        root.eyes = eyes  # type: ignore[attr-defined]
        for _ in range(3):
            it = _glyph_item(root)
            _item_cube(it, (0, 0, 0), (0.06, 0.12, 0.06), (120, 190, 255))
            root.items.append(it)  # type: ignore[attr-defined]
    elif kind == "charm":  # floating hearts
        for i in range(3):
            it = _glyph_item(root)
            hot = main_rgb if i % 2 == 0 else (255, 150, 196)
            for hx in (-0.065, 0.065):
                _item_cube(it, (hx, 0.075, 0.0), (0.12, 0.12, 0.06), hot)
            _item_cube(it, (0.0, 0.0, 0.0), (0.26, 0.11, 0.06), hot)
            _item_cube(it, (0.0, -0.085, 0.0), (0.14, 0.08, 0.06), hot)
            _item_cube(it, (0.0, -0.14, 0.0), (0.05, 0.05, 0.06), hot)
            _item_cube(it, (-0.07, 0.085, 0.04), (0.04, 0.04, 0.03), hi_rgb)
            root.items.append(it)  # type: ignore[attr-defined]
    pose_status_glyph(root, 0.0, 0.0, 0.0, 0.0)
    return root


def pose_status_glyph(root: Entity, x: float, y: float, z: float, time_s: float, head_y: float = 2.3) -> None:
    """Animate a glyph built by `build_status_glyph` around a body standing at (x, y, z)."""
    kind = root.glyph_kind  # type: ignore[attr-defined]
    items = root.items  # type: ignore[attr-defined]
    root.position = (x, y, z)
    n = max(1, len(items))
    if kind == "poison":
        for i, it in enumerate(items):
            p = (time_s * 0.46 + i / n) % 1.0
            ang = i * 0.95 + time_s * 1.7
            r = 0.46 + 0.10 * math.sin(time_s * 2.2 + i)
            it.position = (math.cos(ang) * r, 0.12 + p * (head_y - 0.4), math.sin(ang) * r)
            s = 0.55 + 0.7 * (1.0 - p)
            it.scale = (s, s, s)
            it.rotation = (time_s * 60.0 + i * 20.0, time_s * 90.0, 0.0)
            _item_alpha(it, min(1.0, p * 5.0) * min(1.0, (1.0 - p) * 3.5))
    elif kind == "frailty":
        for i, it in enumerate(items):
            ang = i * math.tau / n - time_s * 1.1
            flick = 0.55 + 0.45 * abs(math.sin(time_s * 5.0 + i * 1.7))
            it.position = (math.cos(ang) * 0.78, 0.72 + 0.34 * math.sin(time_s * 1.9 + i * 1.3), math.sin(ang) * 0.78)
            it.rotation = (0.0, -math.degrees(ang), 28.0 + 40.0 * math.sin(time_s * 2.4 + i))
            _item_alpha(it, flick)
        root.floor_x.rotation_y = time_s * 22.0  # type: ignore[attr-defined]
        _item_alpha(root.floor_x, 0.55 + 0.25 * math.sin(time_s * 3.0))  # type: ignore[attr-defined]
    elif kind == "silence":
        it = items[0]
        it.position = (0.0, head_y + 0.05 * math.sin(time_s * 2.6), 0.0)
        it.rotation = (0.0, 0.0, 0.0)
        _item_alpha(it, 0.9 + 0.1 * math.sin(time_s * 5.0))
    elif kind == "sleep":
        for i, it in enumerate(items):
            p = (time_s * 0.34 + i / n) % 1.0
            it.position = (0.18 + 0.50 * p + 0.05 * math.sin(time_s * 3.0 + i), head_y - 0.25 + 0.95 * p, 0.0)
            s = 0.45 + 0.95 * p
            it.scale = (s, s, s)
            _item_alpha(it, min(1.0, p * 6.0) * min(1.0, (1.0 - p) * 3.0))
    elif kind == "dread":
        shake = math.sin(time_s * 41.0) * 0.022
        root.eyes.position = (shake, head_y, 0.0)  # type: ignore[attr-defined]
        for i, it in enumerate(items):
            p = (time_s * 0.7 + i / n) % 1.0
            side = -1.0 if i % 2 == 0 else 1.0
            it.position = (side * (0.34 + 0.05 * i), head_y - 0.12 - 0.62 * p, 0.0)
            _item_alpha(it, min(1.0, p * 8.0) * min(1.0, (1.0 - p) * 3.0))
    elif kind == "charm":
        for i, it in enumerate(items):
            p = (time_s * 0.30 + i / n) % 1.0
            it.position = (math.sin(time_s * 2.3 + i * 2.1) * 0.42, head_y - 0.9 + 1.05 * p, math.cos(time_s * 2.3 + i * 2.1) * 0.20)
            s = 0.8 + 0.25 * math.sin(time_s * 7.0 + i)
            it.scale = (s, s, s)
            _item_alpha(it, min(1.0, p * 6.0) * min(1.0, (1.0 - p) * 3.0))
