"""Reusable modular Orthodox / Byzantine polychrome sanctuary statue props.

Provides 5 distinct religious figure varieties (`hierarch_blessing`, `monk_scroll`,
`martyr_cross`, `seraph_orans`, `censer_deacon`) in 4 classic church stained-glass
color palettes (`crimson`, `sapphire`, `emerald`, `ochre`), standing ~1.48u tall
(slightly shorter than the player) with gilded halos, embroidered stoles, and
batched static geometry for zero extra GPU draw calls.
"""
from __future__ import annotations

import math

from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

# (outer_robe_rgb, inner_tunic_rgb, trim_gold_rgb, halo_rgb, accent_gem_rgb)
StatuePalette = tuple[
    tuple[int, int, int],
    tuple[int, int, int],
    tuple[int, int, int],
    tuple[int, int, int],
    tuple[int, int, int],
]

STATUE_PALETTES: dict[str, StatuePalette] = {
    # Classic stained-glass church red (deep Byzantine crimson & burnished gold)
    "crimson": (
        (158, 36, 44),
        (96, 22, 30),
        (228, 186, 66),
        (244, 206, 82),
        (68, 134, 226),
    ),
    # Classic stained-glass church blue (royal sapphire, indigo & gold)
    "sapphire": (
        (42, 74, 158),
        (26, 44, 98),
        (228, 186, 66),
        (244, 206, 82),
        (196, 46, 56),
    ),
    # Classic stained-glass church green (liturgical emerald, forest & gold)
    "emerald": (
        (38, 122, 74),
        (22, 72, 46),
        (228, 186, 66),
        (244, 206, 82),
        (218, 166, 54),
    ),
    # Classic stained-glass church yellow (saffron-ochre, bronze & ivory-gold)
    "ochre": (
        (206, 156, 46),
        (138, 94, 28),
        (240, 222, 174),
        (250, 214, 92),
        (168, 42, 48),
    ),
}

STATUE_PALETTE_NAMES: tuple[str, ...] = tuple(STATUE_PALETTES.keys())

STATUE_VARIANTS: tuple[str, ...] = (
    "hierarch_blessing",  # 1. Orthodox Bishop in domed gold mitre, omophorion, blessing hand & Gospel book
    "monk_scroll",        # 2. Hooded monastic saint holding an unrolled parchment scroll in both hands
    "martyr_cross",       # 3. Flowing-mantle martyr holding a slender golden Orthodox three-bar cross
    "seraph_orans",       # 4. Classic Byzantine Orans (both arms raised in prayer) with folded gilded wings
    "censer_deacon",      # 5. Sanctuary deacon in dalmatic vestment holding a golden censer & icon plaque
)


def _sbox(
    parent: Entity,
    pos: tuple[float, float, float],
    scale: tuple[float, float, float],
    rgb: tuple[int, int, int],
    *,
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    emissive: bool = False,
) -> Entity:
    return Entity(
        parent=parent,
        model="cube",
        position=pos,
        scale=scale,
        rotation=rot,
        color=color.rgb32(*rgb),
        shader=unlit_shader if emissive else lit_with_shadows_shader,
        unlit=emissive,
    )


def _mute(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (
        max(10, min(255, int(rgb[0] * factor))),
        max(10, min(255, int(rgb[1] * factor))),
        max(10, min(255, int(rgb[2] * factor))),
    )


def add_orthodox_statue(
    lit_parent: Entity,
    unlit_parent: Entity,
    pos: tuple[float, float, float],
    *,
    variant: str | int = 0,
    palette: str | int = 0,
    scale: float = 1.0,
    yaw_deg: float = 0.0,
    weathered: bool = True,
) -> None:
    """Place a decorative Orthodox polychrome sanctuary statue resting on `pos = (x, floor_y, z)`.

    Total height at `scale=1.0` is ~1.50u (slightly shorter than the ~1.8u player).
    All parts attach directly to `lit_parent` / `unlit_parent` for static batching.
    """
    if isinstance(variant, int):
        v_name = STATUE_VARIANTS[variant % len(STATUE_VARIANTS)]
    else:
        v_name = variant if variant in STATUE_VARIANTS else "hierarch_blessing"

    if isinstance(palette, int):
        p_name = STATUE_PALETTE_NAMES[palette % len(STATUE_PALETTE_NAMES)]
    else:
        p_name = palette if palette in STATUE_PALETTES else "crimson"

    robe_rgb, tunic_rgb, gold_rgb, halo_rgb, gem_rgb = STATUE_PALETTES[p_name]
    if weathered:
        robe_rgb = _mute(robe_rgb, 0.86)
        tunic_rgb = _mute(tunic_rgb, 0.84)
        gold_rgb = _mute(gold_rgb, 0.90)

    stone_dk = (66, 68, 78) if weathered else (92, 96, 108)
    stone_lt = (108, 110, 122) if weathered else (142, 146, 158)
    skin_ivory = (212, 198, 174) if weathered else (228, 212, 188)
    beard_col = (146, 138, 128)
    parchment = (232, 218, 182)
    ink = (74, 58, 44)
    wing_ivory = (224, 216, 196)

    x0, y0, z0 = pos
    s = float(scale)
    rad = math.radians(yaw_deg)
    cos_y, sin_y = math.cos(rad), math.sin(rad)

    def _put(
        ox: float,
        oy: float,
        oz: float,
        sx: float,
        sy: float,
        sz: float,
        rgb: tuple[int, int, int],
        *,
        rot_x: float = 0.0,
        rot_y: float = 0.0,
        rot_z: float = 0.0,
        emissive: bool = False,
    ) -> None:
        wx = x0 + (ox * cos_y + oz * sin_y) * s
        wy = y0 + oy * s
        wz = z0 + (-ox * sin_y + oz * cos_y) * s
        parent = unlit_parent if emissive else lit_parent
        _sbox(
            parent,
            (wx, wy, wz),
            (sx * s, sy * s, sz * s),
            rgb,
            rot=(rot_x, yaw_deg + rot_y, rot_z),
            emissive=emissive,
        )

    # 1. Low carved stone pedestal plinth (y = 0.0 -> 0.245, stepped cleanly with zero coplanar seams)
    _put(0.0, 0.07, 0.0, 0.68, 0.14, 0.64, stone_dk)
    _put(0.0, 0.176, 0.0, 0.56, 0.084, 0.52, stone_lt)
    _put(0.0, 0.230, 0.0, 0.50, 0.032, 0.46, gold_rgb)

    # 2. Shared robed lower skirt & sculpted torso (y = 0.24 -> 1.06)
    _put(0.0, 0.48, 0.0, 0.44, 0.48, 0.34, tunic_rgb)
    # Layered draped outer mantle folds
    _put(0.0, 0.46, 0.02, 0.40, 0.46, 0.32, robe_rgb)
    _put(0.0, 0.28, 0.02, 0.45, 0.055, 0.35, gold_rgb)  # gilded bottom hem
    # Sculpted chest & broad ceremonial shoulders
    _put(0.0, 0.86, 0.0, 0.42, 0.34, 0.28, robe_rgb)
    _put(0.0, 0.99, 0.0, 0.48, 0.10, 0.30, tunic_rgb)
    # Vertical liturgical stole (epitrachelion) tucked cleanly below the shoulder collar
    _put(0.0, 0.69, 0.156, 0.11, 0.58, 0.03, gold_rgb)
    # Embroidered cross motif on the stole (staggered Z thicknesses to prevent cross-bar Z-fighting)
    _put(0.0, 0.84, 0.174, 0.08, 0.022, 0.012, gem_rgb)
    _put(0.0, 0.84, 0.175, 0.022, 0.09, 0.018, gem_rgb)

    # 3. Sculpted Byzantine head + radiant circular golden halo (nimbus) behind the head (y = 1.06 -> 1.48)
    head_y = 1.185
    _put(0.0, head_y, 0.02, 0.22, 0.24, 0.22, skin_ivory)
    # Subtle sculpted brow, nose bridge & solemn dark eyes
    _put(-0.048, head_y + 0.02, 0.134, 0.032, 0.020, 0.014, ink)
    _put(0.048, head_y + 0.02, 0.134, 0.032, 0.020, 0.014, ink)
    _put(0.0, head_y - 0.01, 0.136, 0.026, 0.065, 0.020, skin_ivory)
    # Iconic circular golden nimbus (layered octagonal disc with clean Z separation!)
    halo_z = -0.105
    _put(0.0, head_y + 0.04, halo_z, 0.44, 0.44, 0.032, halo_rgb)
    _put(0.0, head_y + 0.04, halo_z - 0.004, 0.42, 0.42, 0.024, halo_rgb, rot_z=45.0)
    _put(0.0, head_y + 0.04, halo_z + 0.022, 0.34, 0.34, 0.014, gold_rgb)
    # Subtle warm gilded halo rim highlight (staggered Z thicknesses so cross bars never Z-fight)
    _put(0.0, head_y + 0.04, halo_z + 0.010, 0.45, 0.03, 0.018, halo_rgb, emissive=True)
    _put(0.0, head_y + 0.04, halo_z + 0.012, 0.03, 0.45, 0.024, halo_rgb, emissive=True)

    # 4. Variant-specific headwear, beard, arms & sacred attributes
    if v_name == "hierarch_blessing":
        # Long sculpted beard + ornate domed golden Orthodox mitre crown (cleanly proud of forehead Z=+0.130)
        _put(0.0, head_y - 0.11, 0.095, 0.16, 0.14, 0.10, beard_col)
        _put(0.0, head_y + 0.16, 0.02, 0.255, 0.14, 0.255, gold_rgb)
        _put(0.0, head_y + 0.25, 0.02, 0.195, 0.08, 0.195, robe_rgb)
        _put(0.0, head_y + 0.17, 0.154, 0.055, 0.055, 0.02, gem_rgb, rot_z=45.0)
        _put(0.0, head_y + 0.32, 0.02, 0.024, 0.08, 0.020, halo_rgb)
        _put(0.0, head_y + 0.33, 0.02, 0.065, 0.022, 0.028, halo_rgb)
        # Wide cross-embroidered omophorion resting cleanly proud of the shoulders & below the chin
        _put(0.0, 1.014, 0.005, 0.52, 0.064, 0.34, parchment)
        # Left arm cradling a jeweled golden Gospel book against the chest
        _put(-0.24, 0.84, 0.06, 0.12, 0.28, 0.14, robe_rgb, rot_x=-26.0)
        _put(-0.14, 0.78, 0.19, 0.18, 0.24, 0.06, gold_rgb, rot_y=12.0)
        _put(-0.14, 0.78, 0.225, 0.06, 0.08, 0.018, gem_rgb, rot_y=12.0)
        # Right arm raised in Orthodox blessing gesture
        _put(0.25, 0.88, 0.08, 0.12, 0.28, 0.14, robe_rgb, rot_x=-48.0)
        _put(0.24, 0.94, 0.22, 0.08, 0.12, 0.07, skin_ivory)

    elif v_name == "monk_scroll":
        # Dark pointed monastic kobluk hood + long ascetic beard (proud of forehead Z=+0.130)
        _put(0.0, head_y - 0.12, 0.09, 0.15, 0.16, 0.09, beard_col)
        _put(0.0, head_y + 0.14, 0.015, 0.275, 0.10, 0.27, tunic_rgb)
        _put(-0.136, head_y + 0.01, 0.01, 0.048, 0.24, 0.25, tunic_rgb)
        _put(0.136, head_y + 0.01, 0.01, 0.048, 0.24, 0.25, tunic_rgb)
        _put(0.0, head_y + 0.23, -0.02, 0.16, 0.12, 0.18, tunic_rgb)
        # Both arms holding an unrolled parchment scroll across the chest
        _put(-0.23, 0.82, 0.08, 0.11, 0.26, 0.13, robe_rgb, rot_x=-38.0)
        _put(0.23, 0.82, 0.08, 0.11, 0.26, 0.13, robe_rgb, rot_x=-38.0)
        _put(0.0, 0.76, 0.20, 0.34, 0.18, 0.03, parchment)
        _put(-0.18, 0.76, 0.20, 0.045, 0.21, 0.045, gold_rgb)
        _put(0.18, 0.76, 0.20, 0.045, 0.21, 0.045, gold_rgb)
        _put(0.0, 0.79, 0.218, 0.22, 0.016, 0.01, ink)
        _put(0.0, 0.74, 0.218, 0.18, 0.016, 0.01, ink)

    elif v_name == "martyr_cross":
        # Sculpted hair/veil framing serene face + flowing asymmetrical mantle (proud of forehead Z=+0.130)
        _put(0.0, head_y + 0.12, 0.01, 0.26, 0.09, 0.265, beard_col)
        _put(-0.132, head_y - 0.01, -0.01, 0.052, 0.24, 0.21, beard_col)
        _put(0.132, head_y - 0.01, -0.01, 0.052, 0.24, 0.21, beard_col)
        # Right hand holding a slender golden Orthodox three-bar cross upright in front!
        _put(0.22, 0.82, 0.08, 0.11, 0.26, 0.13, robe_rgb, rot_x=-34.0)
        _put(0.12, 0.84, 0.21, 0.07, 0.08, 0.07, skin_ivory)
        # Three-bar Orthodox cross (crossbars recessed cleanly inside shaft Z to prevent Z-fighting)
        _put(0.12, 0.92, 0.23, 0.030, 0.44, 0.032, halo_rgb)
        _put(0.12, 1.07, 0.23, 0.11, 0.024, 0.022, halo_rgb)
        _put(0.12, 0.98, 0.23, 0.20, 0.028, 0.024, halo_rgb)
        _put(0.12, 0.80, 0.23, 0.12, 0.024, 0.022, halo_rgb, rot_z=22.0)
        # Left hand held open in serene devotion
        _put(-0.24, 0.84, 0.09, 0.11, 0.26, 0.13, robe_rgb, rot_x=-44.0)
        _put(-0.22, 0.88, 0.21, 0.07, 0.10, 0.06, skin_ivory)

    elif v_name == "seraph_orans":
        # Golden headband diadem + classic Byzantine Orans posture (cleanly proud of forehead Z=+0.130)
        _put(0.0, head_y + 0.12, 0.02, 0.255, 0.09, 0.255, gold_rgb)
        _put(0.0, head_y + 0.10, 0.154, 0.05, 0.05, 0.02, gem_rgb, rot_z=45.0)
        # Both arms raised symmetrically outward & upward (Orans gesture)
        for side in (-1.0, 1.0):
            _put(side * 0.28, 0.96, 0.06, 0.11, 0.28, 0.12, robe_rgb, rot_x=-24.0, rot_z=side * -34.0)
            _put(side * 0.37, 1.12, 0.13, 0.075, 0.11, 0.06, skin_ivory)
            # Folded sculpted ivory-and-gold angelic wings tucked behind the shoulders
            _put(side * 0.26, 0.86, -0.138, 0.16, 0.68, 0.064, wing_ivory, rot_y=side * -18.0, rot_z=side * 8.0)
            _put(side * 0.30, 0.92, -0.156, 0.05, 0.62, 0.076, gold_rgb, rot_y=side * -18.0, rot_z=side * 8.0)

    else:  # "censer_deacon"
        # Tonsured short hair (proud of forehead Z=+0.130) + twin vertical golden dalmatic bands + censer & icon plaque
        _put(0.0, head_y + 0.12, 0.015, 0.255, 0.08, 0.255, beard_col)
        _put(-0.11, 0.72, 0.155, 0.045, 0.62, 0.025, gold_rgb)
        _put(0.11, 0.72, 0.155, 0.045, 0.62, 0.025, gold_rgb)
        # Right hand holding a suspended golden sanctuary censer
        _put(0.25, 0.84, 0.08, 0.11, 0.26, 0.13, robe_rgb, rot_x=-42.0)
        _put(0.25, 0.76, 0.21, 0.022, 0.18, 0.022, gold_rgb)
        _put(0.25, 0.64, 0.21, 0.11, 0.12, 0.11, halo_rgb, rot_y=45.0)
        _put(0.25, 0.65, 0.21, 0.06, 0.05, 0.06, (255, 168, 56), emissive=True)
        # Left hand cradling a small framed sacred icon plaque
        _put(-0.24, 0.82, 0.07, 0.11, 0.26, 0.13, robe_rgb, rot_x=-30.0)
        _put(-0.18, 0.78, 0.19, 0.16, 0.22, 0.04, gold_rgb, rot_y=14.0)
        _put(-0.18, 0.78, 0.212, 0.11, 0.16, 0.014, gem_rgb, rot_y=14.0)
