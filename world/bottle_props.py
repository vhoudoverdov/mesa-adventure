"""Reusable library of 10 distinct 3D stoppered glass bottles, potion vials, flasks,
decanters, and tavern vessels extending the stoppered healing-potion motif.

All geometry attaches to caller-provided `lit_parent` / `unlit_parent` buckets so
dozens of bottles across Merchant Faire stalls and The Pinecrest Inn back-bar batch
into zero extra GPU draw calls.
"""
from __future__ import annotations

import math

from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

BOTTLE_STYLES: tuple[str, ...] = (
    "round_elixir",      # 1. Classic bulbous stoppered potion vial with brass collar & cork
    "tall_wine",         # 2. Tall slender vintage wine bottle with sloped shoulder & foil neck
    "squat_jug",         # 3. Broad low-bellied rum/whiskey jug with curved side ear-handle
    "slender_vial",      # 4. Tall thin alchemical phial/test-tube on a brass foot
    "broad_flask",       # 5. Flattened wide apothecary/travel flask with brass retention bands
    "teardrop_draught",  # 6. 3-tier pear/teardrop elixir bottle with jeweled finial stopper
    "crystal_decanter",  # 7. Broad square-shouldered cut-crystal spirits decanter
    "gourd_pot",         # 8. Double-bulb hourglass alchemical gourd with braided brass waist
    "apothecary_jar",    # 9. Stout wide-mouthed reagent/herbal jar with flat stopper & label
    "tall_flagon",       # 10. Tapered tavern ale/mead flagon with metal hoops & side handle
)


def _bbox(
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


def _lighter(rgb: tuple[int, int, int], boost: int = 42) -> tuple[int, int, int]:
    return (min(255, rgb[0] + boost), min(255, rgb[1] + boost), min(255, rgb[2] + boost))


def _darker(rgb: tuple[int, int, int], drop: int = 36) -> tuple[int, int, int]:
    return (max(12, rgb[0] - drop), max(12, rgb[1] - drop), max(12, rgb[2] - drop))


def add_bottle(
    lit_parent: Entity,
    unlit_parent: Entity,
    pos: tuple[float, float, float],
    *,
    style: str | int = "round_elixir",
    liquid_rgb: tuple[int, int, int] = (196, 32, 38),
    stopper_rgb: tuple[int, int, int] = (174, 132, 82),
    collar_rgb: tuple[int, int, int] = (206, 166, 74),
    scale: float = 1.0,
    yaw_deg: float = 0.0,
    glowing: bool = False,
    label: bool = False,
) -> None:
    """Place a single detailed stoppered glass vessel resting cleanly on `pos = (x, surface_y, z)`.

    `style` may be any name in `BOTTLE_STYLES` or an integer index.
    When `glowing=True`, the inner liquid/glint renders into `unlit_parent` for an eerie magical sheen.
    """
    if isinstance(style, int):
        st = BOTTLE_STYLES[style % len(BOTTLE_STYLES)]
    else:
        st = style if style in BOTTLE_STYLES else "round_elixir"

    x0, y0, z0 = pos
    s = float(scale)
    rad = math.radians(yaw_deg)
    cos_y, sin_y = math.cos(rad), math.sin(rad)

    glass_sheen = _lighter(liquid_rgb, 64)
    body_dark = _darker(liquid_rgb, 28)
    parchment = (232, 218, 184)
    ink = (72, 54, 42)

    def _put(
        ox: float,
        oy: float,
        oz: float,
        sx: float,
        sy: float,
        sz: float,
        rgb: tuple[int, int, int],
        *,
        rot_y: float = 0.0,
        rot_z: float = 0.0,
        emissive: bool = False,
    ) -> None:
        wx = x0 + (ox * cos_y - oz * sin_y) * s
        wy = y0 + oy * s
        wz = z0 + (ox * sin_y + oz * cos_y) * s
        parent = unlit_parent if emissive else lit_parent
        _bbox(
            parent,
            (wx, wy, wz),
            (sx * s, sy * s, sz * s),
            rgb,
            rot=(0.0, yaw_deg + rot_y, rot_z),
            emissive=emissive,
        )

    def _neck_and_stopper(neck_base_y: float, neck_w: float, neck_h: float, stopper_h: float = 0.055) -> None:
        # Glass/metal neck, brass collar, flared lip rim & tapered stopper
        _put(0.0, neck_base_y + neck_h * 0.5, 0.0, neck_w, neck_h, neck_w, body_dark)
        _put(0.0, neck_base_y + neck_h * 0.25, 0.0, neck_w * 1.28, 0.026, neck_w * 1.28, collar_rgb)
        _put(0.0, neck_base_y + neck_h + 0.014, 0.0, neck_w * 1.36, 0.026, neck_w * 1.36, glass_sheen)
        _put(0.0, neck_base_y + neck_h + 0.026 + stopper_h * 0.5, 0.0, neck_w * 0.88, stopper_h, neck_w * 0.88, stopper_rgb)

    if st == "round_elixir":
        # Classic round ruby/mana/emerald stoppered potion vial (octagon-faceted via 45-deg dual cube)
        _put(0.0, 0.022, 0.0, 0.13, 0.044, 0.13, body_dark)
        _put(0.0, 0.115, 0.0, 0.19, 0.16, 0.19, liquid_rgb, emissive=glowing)
        _put(0.0, 0.115, 0.0, 0.185, 0.155, 0.185, liquid_rgb, rot_y=45.0, emissive=glowing)
        _put(-0.055, 0.135, -0.072, 0.032, 0.09, 0.025, glass_sheen, emissive=glowing)
        _put(0.0, 0.205, 0.0, 0.12, 0.035, 0.12, body_dark)
        _neck_and_stopper(0.22, 0.068, 0.068, stopper_h=0.055)
        # Tiny brass stopper ring finial
        _put(0.0, 0.365, 0.0, 0.044, 0.028, 0.044, collar_rgb)

    elif st == "tall_wine":
        # Tall slender tavern wine bottle with sloped shoulder, foil wrap & parchment label
        _put(0.0, 0.145, 0.0, 0.125, 0.29, 0.125, liquid_rgb, emissive=glowing)
        _put(0.0, 0.145, 0.0, 0.120, 0.285, 0.120, liquid_rgb, rot_y=45.0, emissive=glowing)
        _put(0.0, 0.315, 0.0, 0.098, 0.055, 0.098, body_dark)
        _put(-0.035, 0.18, -0.056, 0.022, 0.16, 0.018, glass_sheen, emissive=glowing)
        if label:
            _put(0.0, 0.155, -0.066, 0.088, 0.105, 0.014, parchment)
            _put(0.0, 0.165, -0.072, 0.058, 0.016, 0.008, ink)
            _put(0.0, 0.140, -0.072, 0.048, 0.014, 0.008, ink)
        _neck_and_stopper(0.34, 0.052, 0.11, stopper_h=0.042)

    elif st == "squat_jug":
        # Wide low-bellied rum/whiskey jug with curved side ear-handle & cork
        _put(0.0, 0.095, 0.0, 0.21, 0.19, 0.21, liquid_rgb, emissive=glowing)
        _put(0.0, 0.095, 0.0, 0.20, 0.18, 0.20, liquid_rgb, rot_y=45.0, emissive=glowing)
        _put(0.0, 0.205, 0.0, 0.14, 0.045, 0.14, body_dark)
        # Side ear-handle
        _put(0.115, 0.195, 0.0, 0.055, 0.024, 0.026, collar_rgb)
        _put(0.140, 0.150, 0.0, 0.024, 0.095, 0.026, collar_rgb)
        _put(0.115, 0.105, 0.0, 0.055, 0.024, 0.026, collar_rgb)
        if label:
            _put(0.0, 0.10, -0.108, 0.11, 0.075, 0.014, parchment)
        _neck_and_stopper(0.225, 0.068, 0.055, stopper_h=0.052)

    elif st == "slender_vial":
        # Very thin, tall alchemical phial / test-tube standing in a brass foot ring
        _put(0.0, 0.020, 0.0, 0.095, 0.040, 0.095, collar_rgb)
        _put(0.0, 0.195, 0.0, 0.068, 0.31, 0.068, liquid_rgb, emissive=glowing)
        _put(0.0, 0.195, 0.0, 0.064, 0.305, 0.064, liquid_rgb, rot_y=45.0, emissive=glowing)
        _put(-0.020, 0.21, -0.032, 0.016, 0.20, 0.014, glass_sheen, emissive=glowing)
        _neck_and_stopper(0.35, 0.054, 0.045, stopper_h=0.048)

    elif st == "broad_flask":
        # Flat-sided wide canteen / apothecary flask with horizontal brass retention bands
        _put(0.0, 0.125, 0.0, 0.24, 0.23, 0.115, liquid_rgb, emissive=glowing)
        _put(0.0, 0.055, 0.0, 0.252, 0.026, 0.126, collar_rgb)
        _put(0.0, 0.195, 0.0, 0.252, 0.026, 0.126, collar_rgb)
        _put(-0.065, 0.130, -0.058, 0.034, 0.12, 0.016, glass_sheen, emissive=glowing)
        if label:
            _put(0.0, 0.125, -0.060, 0.12, 0.085, 0.014, parchment)
        _neck_and_stopper(0.24, 0.064, 0.052, stopper_h=0.046)

    elif st == "teardrop_draught":
        # Pear / teardrop 3-tier alchemical elixir with jewel-topped gold stopper
        _put(0.0, 0.065, 0.0, 0.20, 0.13, 0.20, liquid_rgb, emissive=glowing)
        _put(0.0, 0.065, 0.0, 0.192, 0.125, 0.192, liquid_rgb, rot_y=45.0, emissive=glowing)
        _put(0.0, 0.155, 0.0, 0.145, 0.085, 0.145, liquid_rgb, emissive=glowing)
        _put(0.0, 0.220, 0.0, 0.095, 0.060, 0.095, body_dark)
        _put(-0.055, 0.085, -0.078, 0.028, 0.085, 0.020, glass_sheen, emissive=glowing)
        _neck_and_stopper(0.25, 0.056, 0.062, stopper_h=0.044)
        _put(0.0, 0.375, 0.0, 0.052, 0.052, 0.052, glass_sheen, rot_y=45.0, rot_z=45.0, emissive=glowing)

    elif st == "crystal_decanter":
        # Square-shouldered cut-crystal tavern whiskey/brandy decanter with diamond stopper
        _put(0.0, 0.018, 0.0, 0.19, 0.036, 0.19, (214, 224, 232))
        _put(0.0, 0.135, 0.0, 0.175, 0.20, 0.175, liquid_rgb, emissive=glowing)
        _put(0.0, 0.245, 0.0, 0.155, 0.032, 0.155, (214, 224, 232))
        # Cut-glass corner bevel highlights
        _put(-0.072, 0.135, -0.072, 0.026, 0.18, 0.026, (236, 242, 248))
        _put(0.072, 0.135, -0.072, 0.022, 0.18, 0.022, glass_sheen, emissive=glowing)
        if label:
            _put(0.0, 0.135, -0.090, 0.10, 0.075, 0.014, parchment)
        _neck_and_stopper(0.26, 0.066, 0.068, stopper_h=0.040)
        # Oversized faceted crystal stopper knob
        _put(0.0, 0.395, 0.0, 0.078, 0.078, 0.078, (228, 238, 248), rot_y=45.0, rot_z=45.0)

    elif st == "gourd_pot":
        # Double-bulb hourglass alchemical gourd bottle with braided brass waist
        _put(0.0, 0.075, 0.0, 0.195, 0.15, 0.195, liquid_rgb, emissive=glowing)
        _put(0.0, 0.075, 0.0, 0.188, 0.145, 0.188, liquid_rgb, rot_y=45.0, emissive=glowing)
        _put(0.0, 0.165, 0.0, 0.115, 0.038, 0.115, collar_rgb)
        _put(0.0, 0.235, 0.0, 0.145, 0.115, 0.145, liquid_rgb, emissive=glowing)
        _put(0.0, 0.235, 0.0, 0.138, 0.110, 0.138, liquid_rgb, rot_y=45.0, emissive=glowing)
        _put(-0.048, 0.085, -0.074, 0.026, 0.08, 0.020, glass_sheen, emissive=glowing)
        _neck_and_stopper(0.295, 0.058, 0.055, stopper_h=0.050)

    elif st == "apothecary_jar":
        # Stout wide-mouthed herbal/reagent jar with flat lid & parchment apothecary label
        _put(0.0, 0.105, 0.0, 0.18, 0.21, 0.18, liquid_rgb, emissive=glowing)
        _put(0.0, 0.220, 0.0, 0.195, 0.026, 0.195, collar_rgb)
        _put(0.0, 0.252, 0.0, 0.155, 0.044, 0.155, stopper_rgb)
        _put(0.0, 0.282, 0.0, 0.068, 0.024, 0.068, collar_rgb)
        _put(0.0, 0.108, -0.092, 0.115, 0.095, 0.014, parchment)
        _put(0.0, 0.120, -0.098, 0.072, 0.014, 0.008, ink)
        _put(0.0, 0.095, -0.098, 0.058, 0.014, 0.008, ink)

    else:  # "tall_flagon"
        # Tapered tavern ale/mead flagon with metal hoops, side handle & pewter/brass lid
        _put(0.0, 0.095, 0.0, 0.175, 0.19, 0.175, liquid_rgb)
        _put(0.0, 0.245, 0.0, 0.145, 0.13, 0.145, body_dark)
        _put(0.0, 0.055, 0.0, 0.186, 0.024, 0.186, collar_rgb)
        _put(0.0, 0.185, 0.0, 0.168, 0.024, 0.168, collar_rgb)
        _put(0.0, 0.318, 0.0, 0.156, 0.028, 0.156, collar_rgb)
        _put(0.0, 0.345, 0.0, 0.115, 0.032, 0.115, stopper_rgb)
        # Sturdy tavern handle on the right side
        _put(0.098, 0.265, 0.0, 0.055, 0.026, 0.030, collar_rgb)
        _put(0.124, 0.185, 0.0, 0.026, 0.175, 0.030, collar_rgb)
        _put(0.098, 0.105, 0.0, 0.055, 0.026, 0.030, collar_rgb)
