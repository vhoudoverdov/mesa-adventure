"""Shared 3D held weapon, dual-wield, staff, shield, and armor palette builders."""
from __future__ import annotations

import colorsys
from dataclasses import dataclass, field
import math
import zlib
from ursina import Entity, Vec3, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from assets.items.sword_catalog import get_sword_visual


@dataclass(frozen=True)
class StaffTipPalette:
    """Color palette for a staff/wand's orbiting tip dots and optional glowing tip crystal."""

    has_crystal: bool
    crystal_rgb: tuple[int, int, int]
    glow_core_rgb: tuple[int, int, int]
    glow_halo_rgb: tuple[int, int, int]
    dot_rgbs: tuple[tuple[int, int, int], ...]


@dataclass
class StaffTipFx:
    """Live animated tip entities (glowing sphere/core, outer halo, orbiting dots) for a held staff or wand."""

    weapon_id: str
    tip_z: float
    crystal_ents: list[tuple[Entity, tuple[float, float, float], tuple[int, int, int], tuple[int, int, int]]] = field(
        default_factory=list
    )
    halo_ent: tuple[Entity, tuple[float, float, float], tuple[int, int, int]] | None = None
    spark_ents: list[tuple[Entity, tuple[int, int, int]]] = field(default_factory=list)


def _clamp_u8(v: float) -> int:
    return max(0, min(255, int(round(v))))


def _boost_glow_rgb(
    rgb: tuple[int, int, int],
    *,
    sat_floor: float = 0.40,
    val_floor: float = 0.94,
    white_mix: float = 0.24,
) -> tuple[int, int, int]:
    """Intensify an RGB color into a luminous, glowing highlight while keeping its hue."""
    h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    s_new = max(s, sat_floor) if s > 0.08 else s
    v_new = max(v, val_floor)
    r, g, b = colorsys.hsv_to_rgb(h, min(1.0, s_new), min(1.0, v_new))
    r = r + (1.0 - r) * white_mix
    g = g + (1.0 - g) * white_mix
    b = b + (1.0 - b) * white_mix
    return (_clamp_u8(r * 255.0), _clamp_u8(g * 255.0), _clamp_u8(b * 255.0))


def _shift_hue_rgb(
    rgb: tuple[int, int, int],
    delta_h: float,
    *,
    sat_floor: float = 0.58,
    val_floor: float = 0.92,
) -> tuple[int, int, int]:
    """Rotate `rgb`'s hue by `delta_h` (in turns) with vivid saturation/brightness for distinct spark dots."""
    h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    r, g, b = colorsys.hsv_to_rgb((h + delta_h) % 1.0, min(1.0, max(s, sat_floor)), min(1.0, max(v, val_floor)))
    return (_clamp_u8(r * 255.0), _clamp_u8(g * 255.0), _clamp_u8(b * 255.0))


def resolve_staff_tip_palette(weapon_id: str | None) -> StaffTipPalette:
    """Resolve the glowing tip & varied orbiting dot palette for any staff, wand, distaff, or rod."""
    wid = (weapon_id or "").lower().strip()
    if wid == "simple_wooden_staff":
        warm_brass = (224, 184, 96)
        return StaffTipPalette(
            has_crystal=False,
            crystal_rgb=warm_brass,
            glow_core_rgb=(248, 226, 154),
            glow_halo_rgb=(236, 198, 108),
            dot_rgbs=(
                (236, 198, 108),
                (214, 168, 86),
                (248, 224, 152),
                (196, 148, 76),
            ),
        )
    if wid == "cantors_apprentice_stave":
        crys = (96, 214, 255)
        return StaffTipPalette(
            has_crystal=True,
            crystal_rgb=crys,
            glow_core_rgb=_boost_glow_rgb(crys, white_mix=0.34),
            glow_halo_rgb=_boost_glow_rgb(crys, sat_floor=0.65, val_floor=1.0, white_mix=0.14),
            dot_rgbs=(
                (96, 214, 255),
                (168, 236, 255),
                (72, 148, 255),
                (218, 244, 255),
            ),
        )

    from assets.items import get_item

    cat_st = get_item(wid) if wid else None
    crys_c = tuple(getattr(cat_st, "crystal_rgb", (96, 214, 255))) if cat_st is not None else (96, 214, 255)
    acc_c = tuple(getattr(cat_st, "accent_rgb", (36, 62, 128))) if cat_st is not None else (36, 62, 128)
    pri_c = tuple(getattr(cat_st, "primary_rgb", (84, 54, 34))) if cat_st is not None else (84, 54, 34)

    # Deterministic per-staff hue variation so every staff/wand has a distinct dot coloration
    sig = zlib.crc32(wid.encode("utf-8"))
    sign = 1.0 if (sig & 1) else -1.0
    hue_step = sign * (0.065 + ((sig >> 1) % 9) * 0.011)  # ±6.5%..15.3% around the color wheel
    alt_step = -sign * (0.045 + ((sig >> 5) % 7) * 0.010)

    glow_core = _boost_glow_rgb(crys_c, sat_floor=0.0, val_floor=1.0, white_mix=0.36)
    glow_halo = _boost_glow_rgb(crys_c, sat_floor=0.62, val_floor=1.0, white_mix=0.12)

    # Dot 0: vivid crystal match; Dot 1: brightened accent (or shifted primary if accent is near-gray)
    _, acc_s, _ = colorsys.rgb_to_hsv(acc_c[0] / 255.0, acc_c[1] / 255.0, acc_c[2] / 255.0)
    if acc_s >= 0.18:
        dot_1 = _boost_glow_rgb(acc_c, sat_floor=0.58, val_floor=0.92, white_mix=0.10)
    else:
        dot_1 = _shift_hue_rgb(crys_c, alt_step, sat_floor=0.55, val_floor=0.94)
    dot_0 = _boost_glow_rgb(crys_c, sat_floor=0.55, val_floor=0.96, white_mix=0.06)
    dot_2 = _shift_hue_rgb(crys_c, hue_step, sat_floor=0.62, val_floor=0.94)
    # Dot 3: luminous sparkle blending crystal + shifted primary/accent highlight
    mix_3 = (
        _clamp_u8(crys_c[0] * 0.55 + pri_c[0] * 0.25 + dot_2[0] * 0.20),
        _clamp_u8(crys_c[1] * 0.55 + pri_c[1] * 0.25 + dot_2[1] * 0.20),
        _clamp_u8(crys_c[2] * 0.55 + pri_c[2] * 0.25 + dot_2[2] * 0.20),
    )
    dot_3 = _boost_glow_rgb(mix_3, sat_floor=0.32, val_floor=1.0, white_mix=0.38)

    return StaffTipPalette(
        has_crystal=True,
        crystal_rgb=crys_c,
        glow_core_rgb=glow_core,
        glow_halo_rgb=glow_halo,
        dot_rgbs=(dot_0, dot_1, dot_2, dot_3),
    )


def animate_staff_tip_fx(
    fx: StaffTipFx | None,
    time_s: float,
    *,
    phase: float = 0.0,
    cast_t: float = 0.0,
    misfire: bool = False,
    flashing: bool = False,
    alpha_override: int | None = None,
) -> None:
    """Animate a staff/wand's glowing tip sphere/crystal and orbiting small dots (Fennick-style)."""
    if fx is None:
        return
    wave = math.sin(time_s * 3.4 + phase)
    pulse = 1.0 + 0.08 * wave + 0.45 * cast_t
    glow_mix = max(0.0, min(1.0, 0.5 + 0.5 * wave + 0.55 * cast_t))

    for idx, (ce, base_sc, base_rgb, intense_rgb) in enumerate(fx.crystal_ents):
        ce.scale = (base_sc[0] * pulse, base_sc[1] * pulse, base_sc[2] * pulse)
        if not flashing:
            if misfire:
                rgb = (150, 150, 158) if idx == 0 else (110, 110, 120)
            else:
                rgb = (
                    _clamp_u8(base_rgb[0] + (intense_rgb[0] - base_rgb[0]) * glow_mix),
                    _clamp_u8(base_rgb[1] + (intense_rgb[1] - base_rgb[1]) * glow_mix),
                    _clamp_u8(base_rgb[2] + (intense_rgb[2] - base_rgb[2]) * glow_mix),
                )
            if alpha_override is not None:
                ce.color = color.rgba32(rgb[0], rgb[1], rgb[2], alpha_override)
            else:
                ce.color = color.rgb32(*rgb)

    if fx.halo_ent is not None:
        he, h_sc, h_rgb = fx.halo_ent
        h_pulse = 1.0 + 0.13 * wave + 0.55 * cast_t
        he.scale = (h_sc[0] * h_pulse, h_sc[1] * h_pulse, h_sc[2] * h_pulse)
        if not flashing:
            rgb = (140, 140, 150) if misfire else h_rgb
            base_alpha = int(95 + 48 * (0.5 + 0.5 * wave) + 75 * cast_t)
            h_alpha = min(225, base_alpha)
            if alpha_override is not None:
                h_alpha = min(h_alpha, max(24, int(alpha_override * 0.6)))
            he.color = color.rgba32(rgb[0], rgb[1], rgb[2], h_alpha)

    for idx, (se, s_rgb) in enumerate(fx.spark_ents):
        ang = time_s * (2.2 + idx * 0.5) + phase + idx * 1.7
        rad = 0.20 + 0.06 * math.sin(time_s * 3.0 + idx) + (0.18 if (cast_t > 0.0 or misfire) else 0.0)
        se.position = (
            math.cos(ang) * rad,
            math.sin(ang * 1.3) * 0.12,
            fx.tip_z + 0.20 + 0.10 * math.sin(ang),
        )
        if not flashing:
            rgb = (156, 156, 166) if misfire else s_rgb
            if alpha_override is not None:
                se.color = color.rgba32(rgb[0], rgb[1], rgb[2], alpha_override)
            else:
                se.color = color.rgb32(*rgb)


def is_staff_weapon_id(weapon_id: str | None) -> bool:
    """True if `weapon_id` belongs to any staff/stave/sceptre in `ITEM_CATALOG`."""
    wid = (weapon_id or "").lower().strip()
    if not wid:
        return False
    if "staff" in wid or "stave" in wid or "sceptre" in wid or "scepter" in wid:
        return True
    try:
        from assets.items import get_item

        cat_it = get_item(wid)
        if cat_it is not None and (getattr(cat_it, "subtype", "") or "").lower() == "staff":
            return True
    except Exception:
        pass
    return False


def is_mace_weapon_id(weapon_id: str | None) -> bool:
    """True if `weapon_id` belongs to any mace/war hammer/morning star in `ITEM_CATALOG`."""
    wid = (weapon_id or "").lower().strip()
    if not wid:
        return False
    try:
        from assets.items import get_item

        cat_it = get_item(wid)
        if cat_it is not None and (getattr(cat_it, "subtype", "") or "").lower() == "mace":
            return True
    except Exception:
        pass
    return "mace" in wid


def is_dual_wield_weapon_id(weapon_id: str | None) -> bool:
    """True if `weapon_id` is a paired dual-wield weapon (one held in each hand, e.g. Twin Daggers)."""
    wid = (weapon_id or "").lower().strip()
    if not wid:
        return False
    if wid == "twin_daggers":
        return True
    try:
        from assets.items import get_item

        cat_it = get_item(wid)
        if cat_it is not None and bool(getattr(cat_it, "is_dual_wield", False)):
            return True
    except Exception:
        pass
    return False


def build_held_weapon_parts(
    parent: Entity,
    weapon_id: str,
) -> tuple[list[tuple[Entity, tuple[int, int, int], bool]], tuple[float, float, float]]:
    """Build 3D weapon geometry along `+Z` under `parent` for player or mercenary rigs.

    Returns `(parts_with_rgb_and_unlit, (slash_z, slash_len, slash_w))`.
    """
    created: list[tuple[Entity, tuple[int, int, int], bool]] = []
    setattr(parent, "_staff_tip_fx", None)

    def part(
        pos,
        sc,
        rgb,
        rot=(0.0, 0.0, 0.0),
        unlit: bool = False,
        model: str = "cube",
        alpha: int | None = None,
    ) -> Entity:
        kwargs = {
            "parent": parent,
            "model": model,
            "position": pos,
            "scale": sc,
            "rotation": rot,
            "color": color.rgba32(*rgb, alpha) if alpha is not None else color.rgb32(*rgb),
            "shader": unlit_shader if unlit else lit_with_shadows_shader,
        }
        if unlit:
            kwargs["unlit"] = True
        ent = Entity(**kwargs)
        created.append((ent, rgb, unlit))
        return ent

    def chain_xz(
        pts: list[tuple[float, float]],
        widths: list[float],
        thickness: float,
        colors: list[tuple[int, int, int]],
        overlap: float = 0.04,
    ) -> None:
        for i in range(len(pts) - 1):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            dx, dz = x1 - x0, z1 - z0
            seg_len = math.hypot(dx, dz)
            if seg_len < 1e-4:
                continue
            mx, mz = (x0 + x1) * 0.5, (z0 + z1) * 0.5
            rot_y = math.degrees(math.atan2(dx, dz))
            w = widths[min(i, len(widths) - 1)]
            col = colors[min(i, len(colors) - 1)]
            part((mx, 0.0, mz), (w, thickness, seg_len + overlap), col, rot=(0.0, rot_y, 0.0))

    steel = (214, 224, 240)
    steel_hi = (240, 246, 255)
    steel_dark = (146, 158, 178)
    gold = (238, 192, 68)
    brass = (206, 162, 64)
    leather = (118, 72, 42)
    leather_dark = (78, 48, 30)
    crimson = (138, 34, 44)

    slash_z, slash_len, slash_w = 0.86, 0.92, 0.55

    if is_dual_wield_weapon_id(weapon_id):
        # Sleek paired rogue daggers (built per hand when dual-wielding; tinted per catalog item if custom)
        from assets.items import get_item

        cat_dg = get_item(weapon_id)
        d_blade = tuple(getattr(cat_dg, "primary_rgb", steel)) if cat_dg is not None else steel
        d_trim = tuple(getattr(cat_dg, "accent_rgb", (108, 116, 132))) if cat_dg is not None else (108, 116, 132)
        d_hi = tuple(min(255, int(c * 1.14 + 12)) for c in d_blade)
        part((0.0, 0.0, 0.05), (0.056, 0.056, 0.22), (54, 42, 36))
        part((0.0, 0.0, -0.08), (0.082, 0.082, 0.065), d_trim)
        part((0.0, 0.0, 0.18), (0.24, 0.064, 0.055), d_trim)
        part((-0.11, 0.0, 0.21), (0.075, 0.052, 0.050), d_trim, rot=(0.0, -24.0, 0.0))
        part((0.11, 0.0, 0.21), (0.075, 0.052, 0.050), d_trim, rot=(0.0, 24.0, 0.0))
        part((0.0, 0.0, 0.44), (0.088, 0.036, 0.48), d_blade)
        part((0.0, 0.0, 0.41), (0.032, 0.050, 0.36), (72, 78, 92))
        part((0.0, 0.0, 0.73), (0.052, 0.028, 0.14), d_hi)
        slash_z, slash_len, slash_w = 0.56, 0.68, 0.42
    elif weapon_id in ("crossbow", "gilded_windlass_crossbow", "catacomb_siege_arbalest"):
        # Compact one-handed crossbow / siege arbalest with bowed steel prod limbs, taut string & nocked bolt
        from assets.items import get_item

        cat_xb = get_item(weapon_id)
        tiller_wood = tuple(getattr(cat_xb, "primary_rgb", (116, 74, 42))) if cat_xb is not None else (116, 74, 42)
        xb_trim = tuple(getattr(cat_xb, "accent_rgb", brass)) if cat_xb is not None else brass
        bolt_wood = (166, 124, 74)
        bowstring_c = (226, 216, 186)
        part((0.0, 0.0, 0.34), (0.088, 0.096, 0.72), tiller_wood)
        part((0.0, -0.10, 0.05), (0.070, 0.16, 0.084), leather_dark, rot=(18.0, 0.0, 0.0))
        part((0.0, -0.08, 0.18), (0.032, 0.09, 0.042), xb_trim)
        part((0.0, 0.058, 0.40), (0.046, 0.024, 0.54), steel_dark)
        part((0.0, 0.0, 0.63), (0.118, 0.126, 0.090), xb_trim)
        part((0.0, 0.012, 0.63), (0.30, 0.054, 0.060), steel)
        for side in (-1, 1):
            part((side * 0.25, 0.012, 0.55), (0.28, 0.042, 0.048), steel_hi, rot=(0.0, side * 26.0, 0.0))
            part((side * 0.18, 0.042, 0.35), (0.018, 0.018, 0.38), bowstring_c, rot=(0.0, -side * 30.0, 0.0))
        part((0.0, 0.0, 0.75), (0.12, 0.034, 0.13), steel_dark)
        part((0.0, 0.078, 0.48), (0.026, 0.026, 0.42), bolt_wood)
        part((0.0, 0.078, 0.72), (0.044, 0.034, 0.09), steel_hi)
        slash_z, slash_len, slash_w = 0.58, 0.52, 0.34
    elif weapon_id == "slingshot":
        # Forked ashwood slingshot: leather-wrapped grip, splayed prongs, stretchy bands to a pouch holding a clay pellet
        fork_wood = (132, 92, 54)
        band_c = (178, 138, 88)
        clay = (198, 122, 86)
        part((0.0, 0.0, 0.10), (0.068, 0.068, 0.34), fork_wood)
        part((0.0, 0.0, 0.02), (0.088, 0.088, 0.16), leather_dark)
        part((0.0, 0.0, 0.31), (0.100, 0.090, 0.12), fork_wood)
        for side in (-1, 1):
            part((side * 0.09, 0.0, 0.50), (0.050, 0.056, 0.28), fork_wood, rot=(0.0, side * 22.6, 0.0))
            part((side * 0.14, 0.0, 0.63), (0.076, 0.076, 0.07), leather_dark)
            part((side * 0.07, 0.0, 0.46), (0.016, 0.016, 0.35), band_c, rot=(0.0, side * 23.6, 0.0))
        part((0.0, 0.0, 0.29), (0.090, 0.050, 0.075), leather_dark)
        part((0.0, 0.034, 0.32), (0.050, 0.050, 0.050), clay)
        slash_z, slash_len, slash_w = 0.50, 0.42, 0.30
    elif weapon_id == "estoc":
        part((0.0, 0.0, 0.08), (0.06, 0.06, 0.30), leather_dark)
        part((0.0, 0.0, -0.09), (0.09, 0.09, 0.09), steel_dark)
        part((0.0, 0.0, 0.25), (0.34, 0.07, 0.07), steel_dark)
        part((0.0, 0.0, 0.80), (0.065, 0.048, 1.08), steel)
        part((0.0, 0.0, 1.38), (0.038, 0.032, 0.16), steel_hi)
        slash_z, slash_len, slash_w = 0.96, 1.15, 0.38
    elif weapon_id == "falchion":
        part((0.0, 0.0, 0.08), (0.07, 0.07, 0.28), leather)
        part((0.0, 0.0, -0.08), (0.11, 0.10, 0.09), brass)
        part((0.0, 0.0, 0.24), (0.36, 0.08, 0.08), brass)
        chain_xz(
            [(0.0, 0.28), (0.01, 0.62), (0.04, 0.94), (0.05, 1.16), (0.01, 1.26)],
            widths=[0.12, 0.15, 0.21, 0.17],
            thickness=0.045,
            colors=[steel, steel, steel_hi, steel_hi],
            overlap=0.05,
        )
        slash_z, slash_len, slash_w = 0.92, 1.02, 0.62
    elif weapon_id == "tulwar":
        part((0.0, 0.0, 0.08), (0.065, 0.065, 0.26), crimson)
        part((0.0, 0.0, -0.08), (0.15, 0.14, 0.05), gold)
        part((0.0, 0.0, 0.23), (0.34, 0.08, 0.07), gold)
        chain_xz(
            [(0.15, 0.23), (0.17, 0.08), (0.12, -0.06)],
            widths=[0.04, 0.04],
            thickness=0.045,
            colors=[gold, gold],
            overlap=0.03,
        )
        chain_xz(
            [(0.0, 0.26), (0.02, 0.50), (0.07, 0.74), (0.16, 0.96), (0.28, 1.16), (0.38, 1.28)],
            widths=[0.11, 0.105, 0.10, 0.085, 0.06],
            thickness=0.04,
            colors=[steel, steel, steel, steel_hi, steel_hi],
            overlap=0.05,
        )
        slash_z, slash_len, slash_w = 0.94, 1.08, 0.62
    elif weapon_id == "shamshir":
        part((0.0, 0.0, 0.09), (0.06, 0.06, 0.24), leather_dark)
        part((-0.05, 0.0, -0.05), (0.065, 0.065, 0.14), leather_dark, rot=(0.0, 38.0, 0.0))
        part((0.0, 0.0, 0.23), (0.32, 0.07, 0.065), gold)
        chain_xz(
            [(0.0, 0.26), (0.03, 0.48), (0.10, 0.70), (0.22, 0.90), (0.38, 1.08), (0.54, 1.20), (0.64, 1.24)],
            widths=[0.095, 0.09, 0.085, 0.08, 0.07, 0.05],
            thickness=0.038,
            colors=[steel, steel, steel, steel_hi, steel_hi, steel_hi],
            overlap=0.05,
        )
        slash_z, slash_len, slash_w = 0.94, 1.10, 0.68
    elif weapon_id == "longsword":
        part((0.0, 0.0, 0.06), (0.07, 0.07, 0.36), leather_dark)
        part((0.0, 0.0, -0.14), (0.12, 0.11, 0.10), gold)
        part((0.0, 0.0, 0.26), (0.48, 0.085, 0.08), steel_dark)
        part((0.0, 0.0, 0.86), (0.13, 0.045, 1.16), steel)
        part((0.0, 0.0, 1.49), (0.075, 0.035, 0.18), steel_hi)
        slash_z, slash_len, slash_w = 1.04, 1.24, 0.64
    elif weapon_id == "claymore":
        part((0.0, 0.0, 0.04), (0.075, 0.075, 0.42), leather)
        part((0.0, 0.0, -0.19), (0.13, 0.12, 0.11), steel_dark)
        part((-0.17, 0.0, 0.34), (0.34, 0.075, 0.075), steel_dark, rot=(0.0, -28.0, 0.0))
        part((0.17, 0.0, 0.34), (0.34, 0.075, 0.075), steel_dark, rot=(0.0, 28.0, 0.0))
        part((-0.31, 0.0, 0.42), (0.09, 0.09, 0.09), steel_hi)
        part((0.31, 0.0, 0.42), (0.09, 0.09, 0.09), steel_hi)
        part((0.0, 0.0, 0.96), (0.15, 0.05, 1.34), steel)
        part((0.0, 0.0, 1.68), (0.085, 0.038, 0.20), steel_hi)
        slash_z, slash_len, slash_w = 1.16, 1.42, 0.72
    elif weapon_id == "zweihander":
        part((0.0, 0.0, 0.02), (0.08, 0.08, 0.48), crimson)
        part((0.0, 0.0, -0.24), (0.14, 0.13, 0.12), gold)
        part((0.0, 0.0, 0.28), (0.62, 0.09, 0.085), gold)
        part((0.0, 0.0, 0.44), (0.11, 0.06, 0.28), leather_dark)
        part((-0.13, 0.0, 0.62), (0.24, 0.06, 0.06), gold, rot=(0.0, -24.0, 0.0))
        part((0.13, 0.0, 0.62), (0.24, 0.06, 0.06), gold, rot=(0.0, 24.0, 0.0))
        part((0.0, 0.0, 1.18), (0.16, 0.052, 1.32), steel)
        part((0.0, 0.0, 1.90), (0.09, 0.04, 0.22), steel_hi)
        slash_z, slash_len, slash_w = 1.30, 1.64, 0.80
    elif weapon_id == "tundra_gothic_axe":
        haft_w = (112, 82, 54)
        etch = (88, 92, 104)
        mid_s = (144, 152, 166)
        part((0.0, 0.0, 0.48), (0.095, 0.095, 1.66), haft_w)
        part((0.0, 0.0, 0.04), (0.115, 0.115, 0.56), leather_dark)
        part((0.0, 0.0, -0.28), (0.145, 0.145, 0.16), etch)
        part((0.0, 0.0, -0.18), (0.135, 0.135, 0.055), brass)
        part((0.0, 0.0, 0.34), (0.135, 0.135, 0.06), brass)
        part((0.0, 0.0, 0.90), (0.155, 0.155, 0.06), brass)
        part((0.0, 0.0, 1.12), (0.21, 0.21, 0.36), mid_s)
        part((0.0, 0.0, 1.34), (0.16, 0.16, 0.07), brass)
        part((0.0, 0.0, 1.43), (0.09, 0.09, 0.14), brass)
        for side in (-1, 1):
            part((side * 0.26, 0.0, 1.12), (0.34, 0.065, 0.46), etch)
            part((side * 0.34, 0.0, 1.38), (0.30, 0.055, 0.30), etch, rot=(0.0, -side * 28.0, 0.0))
            part((side * 0.34, 0.0, 0.86), (0.30, 0.055, 0.30), etch, rot=(0.0, side * 28.0, 0.0))
            part((side * 0.48, 0.0, 1.12), (0.13, 0.048, 0.56), steel_hi)
            part((side * 0.43, 0.0, 1.48), (0.12, 0.038, 0.34), steel_hi, rot=(0.0, -side * 24.0, 0.0))
            part((side * 0.43, 0.0, 0.76), (0.12, 0.038, 0.34), steel_hi, rot=(0.0, side * 24.0, 0.0))
        slash_z, slash_len, slash_w = 1.24, 1.56, 0.92
    elif weapon_id == "simple_wooden_staff":
        wood_ash = (146, 104, 62)
        part((0.0, 0.0, 0.56), (0.085, 0.085, 1.68), wood_ash)
        part((0.0, 0.0, 0.06), (0.098, 0.098, 0.36), leather)
        part((0.0, 0.0, -0.28), (0.096, 0.096, 0.10), brass)
        part((0.0, 0.0, 1.40), (0.105, 0.105, 0.12), brass)
        pal = resolve_staff_tip_palette(weapon_id)
        tip_z = 1.40
        spark_ents: list[tuple[Entity, tuple[int, int, int]]] = []
        for idx, (sx_s, sz_off) in enumerate(((0.18, 0.24), (-0.20, 0.14), (0.06, 0.38), (-0.10, 0.34))):
            s_rgb = pal.dot_rgbs[idx % len(pal.dot_rgbs)]
            spark_ents.append((part((sx_s, 0.0, tip_z + sz_off), (0.03, 0.03, 0.03), s_rgb, unlit=True), s_rgb))
        setattr(parent, "_staff_tip_fx", StaffTipFx(weapon_id=weapon_id, tip_z=tip_z, spark_ents=spark_ents))
        slash_z, slash_len, slash_w = 0.92, 1.24, 0.56
    elif is_staff_weapon_id(weapon_id):
        from assets.items import ItemRarity, get_item

        cat_st = get_item(weapon_id)
        shaft_c = tuple(getattr(cat_st, "primary_rgb", (84, 54, 34))) if cat_st is not None else (84, 54, 34)
        wrap_c = tuple(getattr(cat_st, "accent_rgb", (36, 62, 128))) if cat_st is not None else (36, 62, 128)
        pal = resolve_staff_tip_palette(weapon_id)
        is_renowned = cat_st is not None and getattr(cat_st, "rarity", ItemRarity.COMMON) >= ItemRarity.RENOWNED
        part((0.0, 0.0, 0.56), (0.085, 0.085, 1.68), shaft_c)
        part((0.0, 0.0, 0.06), (0.102, 0.102, 0.36), wrap_c)
        part((0.0, 0.0, -0.28), (0.10, 0.10, 0.10), gold)
        part((0.0, 0.0, 1.38), (0.15, 0.15, 0.14), gold)
        part((-0.09, 0.0, 1.50), (0.045, 0.045, 0.22), gold)
        part((0.09, 0.0, 1.50), (0.045, 0.045, 0.22), gold)
        if is_renowned:
            part((0.0, -0.09, 1.50), (0.045, 0.045, 0.22), gold)
            part((0.0, 0.09, 1.50), (0.045, 0.045, 0.22), gold)
            tip_z = 1.58
            outer_sc = (0.18, 0.18, 0.20)
            inner_sc = (0.105, 0.105, 0.115)
            halo_sc = (0.26, 0.26, 0.28)
        else:
            tip_z = 1.54
            outer_sc = (0.16, 0.16, 0.18)
            inner_sc = (0.095, 0.095, 0.105)
            halo_sc = (0.23, 0.23, 0.25)

        outer_ent = part((0.0, 0.0, tip_z), outer_sc, pal.crystal_rgb, unlit=True, model="sphere")
        inner_ent = part(
            (0.0, 0.0, tip_z - 0.10), inner_sc, pal.glow_core_rgb, rot=(45.0, 45.0, 0.0), unlit=True
        )
        halo_ent = part(
            (0.0, 0.0, tip_z), halo_sc, pal.glow_halo_rgb, unlit=True, model="sphere", alpha=115
        )
        spark_ents = []
        for idx, (sx_s, sz_off) in enumerate(((0.18, 0.24), (-0.20, 0.14), (0.06, 0.38), (-0.10, 0.34))):
            s_rgb = pal.dot_rgbs[idx % len(pal.dot_rgbs)]
            spark_ents.append((part((sx_s, 0.0, tip_z + sz_off), (0.03, 0.03, 0.03), s_rgb, unlit=True), s_rgb))
        setattr(
            parent,
            "_staff_tip_fx",
            StaffTipFx(
                weapon_id=weapon_id,
                tip_z=tip_z,
                crystal_ents=[
                    (outer_ent, outer_sc, pal.crystal_rgb, pal.glow_core_rgb),
                    (inner_ent, inner_sc, pal.glow_core_rgb, (255, 255, 255)),
                ],
                halo_ent=(halo_ent, halo_sc, pal.glow_halo_rgb),
                spark_ents=spark_ents,
            ),
        )
        slash_z, slash_len, slash_w = 0.98, 1.26, 0.58
    elif is_mace_weapon_id(weapon_id):
        # Derived from the Undead Cleric's flanged mace: shaft + pommel + collar + 5 head silhouettes + finial
        from assets.items import ItemRarity, get_item

        cat_m = get_item(weapon_id)
        style = str(getattr(cat_m, "visual_style", "flanged") or "flanged")
        head_c = tuple(getattr(cat_m, "primary_rgb", steel)) if cat_m is not None else steel
        haft_c = tuple(getattr(cat_m, "accent_rgb", leather_dark)) if cat_m is not None else leather_dark
        gem_c = tuple(getattr(cat_m, "gem_rgb", gold)) if cat_m is not None else gold
        head_hi = tuple(min(255, int(c * 1.18 + 14)) for c in head_c)
        head_dk = tuple(max(0, int(c * 0.68)) for c in head_c)
        is_2h = bool(getattr(cat_m, "is_two_handed", False)) if cat_m is not None else False
        is_magic = cat_m is not None and getattr(cat_m, "rarity", ItemRarity.COMMON) >= ItemRarity.MAGIC

        haft_len = 1.48 if is_2h else 0.94
        haft_z = 0.50 if is_2h else 0.34
        hz = haft_z + haft_len * 0.5 + 0.08
        hs = 1.20 if is_2h else 1.0
        # Haft, grip wrap, pommel cap, and neck collar (staggered scales for zero Z-fighting)
        part((0.0, 0.0, haft_z), (0.075 * hs, 0.075 * hs, haft_len), haft_c)
        part((0.0, 0.0, 0.06), (0.092 * hs, 0.092 * hs, 0.34 if is_2h else 0.24), leather_dark)
        part((0.0, 0.0, haft_z - haft_len * 0.5 - 0.04), (0.108 * hs, 0.108 * hs, 0.10), gem_c)
        part((0.0, 0.0, hz - 0.14 * hs), (0.135 * hs, 0.135 * hs, 0.09 * hs), gem_c)

        if style == "flanged":
            # Classic Undead Cleric flanged mace head (central core + 4-way perpendicular flanges + finial)
            part((0.0, 0.0, hz), (0.22 * hs, 0.22 * hs, 0.22 * hs), head_hi)
            part((0.0, 0.0, hz), (0.32 * hs, 0.068 * hs, 0.18 * hs), head_c)
            part((0.0, 0.0, hz), (0.068 * hs, 0.32 * hs, 0.192 * hs), head_c)
            part((0.0, 0.0, hz + 0.16 * hs), (0.11 * hs, 0.11 * hs, 0.12 * hs), gem_c, unlit=is_magic)
        elif style == "knobbed":
            # Heavy knobbed / morning star orb with protruding lugs on all sides + top spike
            part((0.0, 0.0, hz), (0.25 * hs, 0.25 * hs, 0.25 * hs), head_c)
            part((0.0, 0.0, hz), (0.34 * hs, 0.09 * hs, 0.09 * hs), head_hi)
            part((0.0, 0.0, hz), (0.09 * hs, 0.34 * hs, 0.102 * hs), head_hi)
            part((0.0, 0.0, hz), (0.28 * hs, 0.28 * hs, 0.076 * hs), head_dk, rot=(0.0, 0.0, 45.0))
            part((0.0, 0.0, hz + 0.17 * hs), (0.095 * hs, 0.095 * hs, 0.14 * hs), gem_c, unlit=is_magic)
        elif style == "hammer":
            # War hammer: heavy rectangular striking poll (+X) + tapered armor-pick beak (-X) + top spike
            part((0.0, 0.0, hz), (0.20 * hs, 0.19 * hs, 0.20 * hs), head_dk)
            part((0.17 * hs, 0.0, hz), (0.22 * hs, 0.22 * hs, 0.24 * hs), head_c)
            part((0.29 * hs, 0.0, hz), (0.05 * hs, 0.24 * hs, 0.26 * hs), head_hi)
            part((-0.18 * hs, 0.0, hz), (0.24 * hs, 0.085 * hs, 0.11 * hs), head_hi)
            part((0.0, 0.0, hz + 0.16 * hs), (0.09 * hs, 0.09 * hs, 0.15 * hs), gem_c, unlit=is_magic)
        elif style == "ceremonial":
            # Crowned ceremonial / parliamentary / ecclesiastical scepter-mace
            part((0.0, 0.0, hz - 0.03 * hs), (0.20 * hs, 0.20 * hs, 0.18 * hs), head_c)
            part((0.0, 0.0, hz + 0.07 * hs), (0.28 * hs, 0.28 * hs, 0.14 * hs), head_hi)
            part((0.0, 0.0, hz + 0.07 * hs), (0.31 * hs, 0.07 * hs, 0.11 * hs), gem_c)
            part((0.0, 0.0, hz + 0.07 * hs), (0.07 * hs, 0.31 * hs, 0.122 * hs), gem_c)
            part((0.0, 0.0, hz + 0.20 * hs), (0.14 * hs, 0.14 * hs, 0.14 * hs), gem_c, unlit=is_magic)
        else:
            # Chained / bardoukion / meteor hammer: iron link bar + banded heavy striking orb
            part((0.0, 0.0, hz - 0.06 * hs), (0.10 * hs, 0.10 * hs, 0.16 * hs), head_dk)
            part((0.0, 0.0, hz + 0.08 * hs), (0.26 * hs, 0.26 * hs, 0.26 * hs), head_c)
            part((0.0, 0.0, hz + 0.08 * hs), (0.29 * hs, 0.075 * hs, 0.28 * hs), gem_c, unlit=is_magic)
            part((0.0, 0.0, hz + 0.08 * hs), (0.075 * hs, 0.29 * hs, 0.292 * hs), gem_c, unlit=is_magic)
        slash_z = hz
        slash_len = 1.38 if is_2h else 0.96
        slash_w = 0.78 if is_2h else 0.56
    elif get_sword_visual(weapon_id) is not None:
        # Spec-driven catalog sword (assets/items/sword_catalog.py): parametric grip, guard, pommel and blade
        from assets.items import get_item

        vis = get_sword_visual(weapon_id)
        cat_cs = get_item(weapon_id)
        is_2h = bool(getattr(cat_cs, "is_two_handed", False))
        blade_c, trim_c, grip_c = vis.blade_rgb, vis.trim_rgb, vis.grip_rgb
        blade_hi = tuple(min(255, int(c * 1.12 + 14)) for c in blade_c)
        grip_len = 0.50 if is_2h else 0.36
        gz = -0.10 + grip_len + 0.05           # guard centre z (grip spans -0.10 .. gz)
        bz = gz + 0.045                        # blade root z
        blen, bw = vis.blade_len, vis.blade_w
        part((0.0, 0.0, -0.10 + grip_len * 0.5), (0.074, 0.074, grip_len), grip_c)
        # Pommel
        if vis.pommel == "disc":
            part((0.0, 0.0, -0.13), (0.15, 0.15, 0.06), trim_c)
        elif vis.pommel == "wheel":
            part((0.0, 0.0, -0.13), (0.12, 0.12, 0.12), trim_c)
            part((0.0, 0.0, -0.13), (0.15, 0.15, 0.06), trim_c, rot=(0.0, 0.0, 45.0))
        elif vis.pommel == "spike":
            part((0.0, 0.0, -0.13), (0.11, 0.11, 0.10), trim_c)
            part((0.0, 0.0, -0.20), (0.05, 0.05, 0.10), trim_c)
        else:
            part((0.0, 0.0, -0.13), (0.12, 0.12, 0.12), trim_c)
        # Guard
        if vis.guard == "short":
            part((0.0, 0.0, gz), (0.20, 0.085, 0.06), trim_c)
        elif vis.guard == "wide":
            part((0.0, 0.0, gz), (0.58, 0.085, 0.07), trim_c)
            part((-0.29, 0.0, gz), (0.07, 0.085, 0.11), trim_c)
            part((0.29, 0.0, gz), (0.07, 0.085, 0.11), trim_c)
        elif vis.guard == "winged":
            part((0.0, 0.0, gz), (0.46, 0.08, 0.07), trim_c)
            part((-0.25, 0.0, gz + 0.07), (0.12, 0.08, 0.17), trim_c, rot=(0.0, 18.0, 0.0))
            part((0.25, 0.0, gz + 0.07), (0.12, 0.08, 0.17), trim_c, rot=(0.0, -18.0, 0.0))
        elif vis.guard == "disc":
            part((0.0, 0.0, gz), (0.30, 0.30, 0.05), trim_c)
        elif vis.guard == "basket":
            part((0.0, 0.0, gz), (0.34, 0.08, 0.06), trim_c)
            part((0.0, 0.14, gz + 0.08), (0.05, 0.05, 0.22), trim_c)
            part((0.0, -0.14, gz + 0.08), (0.05, 0.05, 0.22), trim_c)
            part((0.0, 0.0, gz + 0.17), (0.05, 0.30, 0.05), trim_c)
        else:
            part((0.0, 0.0, gz), (0.40, 0.08, 0.065), trim_c)
        # Blade (straight, curved or rippling) with an optional luminous fuller and a bright tip
        if vis.curve > 0.0 or vis.wavy:
            pts = [(0.0, bz)]
            for i in range(1, 6):
                t = i / 5.0
                if vis.wavy:
                    dx = 0.045 * (1 if i % 2 else -1) if i < 5 else 0.0
                else:
                    dx = vis.curve * 0.55 * blen * t * t
                pts.append((dx, bz + blen * t))
            widths = [bw * (1.0 - 0.10 * i) for i in range(5)]
            chain_xz(pts, widths=widths, thickness=0.05, colors=[blade_c, blade_c, blade_hi, blade_hi, blade_hi], overlap=0.05)
        else:
            part((0.0, 0.0, bz + blen * 0.5), (bw, 0.05, blen), blade_c)
            part((0.0, 0.0, bz + blen + 0.07), (bw * 0.55, 0.04, 0.16), blade_hi)
            if vis.glow_rgb is not None:
                part((0.0, 0.0, bz + blen * 0.46), (bw * 0.28, 0.064, blen * 0.76), vis.glow_rgb, unlit=True)
        slash_z = bz + blen * 0.5
        slash_len = blen * 1.2 + 0.2
        slash_w = 0.56 + min(0.3, (blen - 0.7) * 0.3) + (0.08 if is_2h else 0.0)
    elif weapon_id in ("singing_steel_blade", "rune_etched_longsword", "starforged_claymore"):
        from assets.items import get_item

        cat_sw = get_item(weapon_id)
        blade_c = tuple(getattr(cat_sw, "primary_rgb", steel)) if cat_sw is not None else steel
        glow_c = tuple(getattr(cat_sw, "accent_rgb", (112, 214, 255))) if cat_sw is not None else (112, 214, 255)
        b_len = 1.34 if weapon_id == "starforged_claymore" else (1.14 if weapon_id == "rune_etched_longsword" else 0.96)
        part((0.0, 0.0, 0.06), (0.075, 0.075, 0.36), (48, 42, 86))
        part((0.0, 0.0, -0.14), (0.12, 0.12, 0.10), glow_c, unlit=True)
        part((0.0, 0.0, 0.26), (0.46, 0.085, 0.085), gold)
        part((0.0, 0.0, 0.28 + b_len * 0.5), (0.14, 0.048, b_len), blade_c)
        part((0.0, 0.0, 0.28 + b_len * 0.48), (0.045, 0.062, b_len * 0.82), glow_c, unlit=True)
        part((0.0, 0.0, 0.28 + b_len + 0.09), (0.085, 0.036, 0.18), steel_hi)
        slash_z, slash_len, slash_w = 1.06, 1.34, 0.68
    else:
        # Default: trusty Short Sword
        part((0.0, 0.0, 0.08), (0.07, 0.07, 0.28), leather)
        part((0.0, 0.0, -0.08), (0.10, 0.10, 0.08), gold)
        part((0.0, 0.0, 0.24), (0.36, 0.09, 0.08), gold)
        part((0.0, 0.0, 0.68), (0.13, 0.045, 0.84), steel)
        part((0.0, 0.0, 1.15), (0.08, 0.035, 0.16), steel_hi)

    return created, (slash_z, slash_len, slash_w)


def build_held_shield_parts(
    parent: Entity,
    shield_id: str | None = None,
) -> list[tuple[Entity, tuple[int, int, int], bool]]:
    """Build a crisp blocky 3D shield (with distinct medieval silhouette & emblem) for offhand shield equipment."""
    from assets.items import get_item

    cat_sh = get_item(str(shield_id or "").lower()) if shield_id else None
    shape = str(getattr(cat_sh, "visual_shape", "heater") or "heater")
    emblem = str(getattr(cat_sh, "emblem", "boss") or "boss")
    p_rgb = tuple(getattr(cat_sh, "primary_rgb", (118, 76, 44)))
    a_rgb = tuple(getattr(cat_sh, "accent_rgb", (156, 168, 186)))
    e_rgb = tuple(getattr(cat_sh, "emblem_rgb", (228, 186, 72)))
    e_hi = tuple(min(255, int(c * 1.18)) for c in e_rgb)

    created: list[tuple[Entity, tuple[int, int, int], bool]] = []

    def part(pos, sc, rgb, rot=(0, 0, 0), unlit=False) -> None:
        ent = Entity(
            parent=parent,
            model="cube",
            position=pos,
            scale=sc,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if unlit else lit_with_shadows_shader,
            unlit=unlit,
        )
        created.append((ent, rgb, unlit))

    # Plates: main plate x=-0.095 (faces -0.070/-0.120). Any extra SAME-colour plate overlapping it in Y/Z (kite
    # lower/tip, winged wing, heater tail) is stepped to x=-0.107 / -0.083 (>=0.012u) so back (+X) faces never
    # co-plane: the shadow-mapped lit shader self-shadows tied depths even for identical colours.
    # Rim/trim bars (BX=-0.120, BT=0.052): back -0.094 / front -0.146 stay >=0.012u off every plate face.
    BX, BT = -0.120, 0.052

    # Inner forearm strap / grip anchor
    part((-0.055, 0.02, 0.10), (0.04, 0.14, 0.16), (76, 48, 28))

    if shape == "buckler":
        part((-0.095, 0.02, 0.10), (0.05, 0.30, 0.30), p_rgb)
        part((BX, 0.02, 0.10), (BT, 0.24, 0.24), a_rgb, rot=(45, 0, 0))
    elif shape in ("targe", "rondache", "boss_round"):
        sz = 0.44 if shape != "targe" else 0.40
        part((-0.095, 0.02, 0.10), (0.05, sz, sz), p_rgb)
        # Rim bars sit just outside the plate edge (inner half overlaps the plate) with inset ends.
        part((BX, 0.02 + sz * 0.5 + 0.01, 0.10), (BT, 0.05, sz * 0.88), a_rgb)
        part((BX, 0.02 - sz * 0.5 - 0.01, 0.10), (BT, 0.05, sz * 0.88), a_rgb)
        part((BX, 0.02, 0.10 + sz * 0.5 + 0.01), (BT, sz * 0.80, 0.05), a_rgb)
        part((BX, 0.02, 0.10 - sz * 0.5 - 0.01), (BT, sz * 0.80, 0.05), a_rgb)
    elif shape == "kite":
        part((-0.095, 0.10, 0.10), (0.05, 0.44, 0.38), p_rgb)
        part((-0.107, -0.20, 0.10), (0.05, 0.24, 0.26), p_rgb)
        part((-0.083, -0.37, 0.10), (0.05, 0.14, 0.14), p_rgb)
        part((BX, 0.33, 0.10), (BT, 0.05, 0.46), a_rgb)
        part((BX, 0.121, 0.30), (BT, 0.442, 0.05), a_rgb)
        part((BX, 0.121, -0.10), (BT, 0.442, 0.05), a_rgb)
    elif shape == "pavise":
        part((-0.095, 0.02, 0.10), (0.05, 0.68, 0.44), p_rgb)
        part((BX, 0.02, 0.10), (BT, 0.74, 0.11), a_rgb)
        part((BX, 0.37, 0.10), (BT, 0.05, 0.52), a_rgb)
        part((BX, -0.33, 0.10), (BT, 0.05, 0.52), a_rgb)
    elif shape == "winged":
        part((-0.095, 0.00, 0.10), (0.05, 0.46, 0.38), p_rgb)
        part((-0.107, 0.26, 0.20), (0.05, 0.20, 0.22), p_rgb)
        part((BX, 0.196, 0.31), (BT, 0.392, 0.05), a_rgb)
        part((BX, -0.24, 0.10), (BT, 0.05, 0.46), a_rgb)
    else:
        # Heater / Strapped shield
        part((-0.095, 0.06, 0.10), (0.05, 0.44, 0.38), p_rgb)
        part((-0.107, -0.20, 0.10), (0.05, 0.12, 0.24), p_rgb)
        part((BX, 0.29, 0.10), (BT, 0.05, 0.46), a_rgb)
        part((BX, 0.081, 0.30), (BT, 0.442, 0.05), a_rgb)
        part((BX, 0.081, -0.10), (BT, 0.442, 0.05), a_rgb)
        part((BX, -0.27, 0.10), (BT, 0.05, 0.32), a_rgb)

    # Outward emblem on stepped -X planes (-0.143 / -0.160; fronts >=0.02u / 0.034u proud of the -0.146 rim)
    if emblem == "stag":
        part((-0.143, 0.00, 0.10), (0.046, 0.10, 0.17), e_rgb)
        part((-0.143, 0.09, 0.16), (0.046, 0.12, 0.06), e_rgb)
        part((-0.143, 0.15, 0.19), (0.046, 0.06, 0.09), e_rgb)
        part((-0.143, -0.09, 0.15), (0.046, 0.10, 0.042), e_rgb)
        part((-0.143, -0.09, 0.04), (0.046, 0.10, 0.042), e_rgb)
        part((-0.160, 0.22, 0.14), (0.040, 0.10, 0.036), e_hi)
        part((-0.160, 0.23, 0.20), (0.040, 0.08, 0.036), e_hi)
    elif emblem == "cross":
        part((-0.143, 0.02, 0.10), (0.046, 0.38, 0.075), e_rgb)
        part((-0.160, 0.08, 0.10), (0.040, 0.075, 0.26), e_rgb)
    elif emblem == "chevron":
        part((-0.143, 0.06, 0.16), (0.046, 0.07, 0.18), e_rgb, rot=(28, 0, 0))
        part((-0.160, 0.06, 0.04), (0.040, 0.07, 0.18), e_rgb, rot=(-28, 0, 0))
    elif emblem in ("sun", "star"):
        part((-0.143, 0.04, 0.10), (0.046, 0.15, 0.15), e_rgb)
        part((-0.160, 0.04, 0.10), (0.040, 0.15, 0.15), e_hi, rot=(45, 0, 0))
    elif emblem == "studs":
        part((-0.143, 0.02, 0.10), (0.046, 0.11, 0.11), e_rgb)
        for dy, dz in ((0.13, 0.0), (-0.13, 0.0), (0.0, 0.13), (0.0, -0.13)):
            part((-0.143, 0.02 + dy, 0.10 + dz), (0.046, 0.055, 0.055), e_rgb)
    else:
        part((-0.143, 0.03, 0.10), (0.046, 0.14, 0.14), e_rgb)

    return created


def resolve_armor_visual_palette(
    item,
    fallback_style: str = "robe",
) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str]:
    """Resolve `(torso_rgb, sleeve_rgb, trim_rgb, style)` for any equipped `Armor` `InventoryItem`."""
    from assets.items import get_item
    from core.player import ARMOR_VISUAL_STYLES

    iid = str(getattr(item, "item_id", "") or "").lower()
    cat_it = get_item(iid)
    if cat_it is not None and hasattr(cat_it, "primary_rgb"):
        pr = tuple(cat_it.primary_rgb)
        ar = tuple(cat_it.accent_rgb)
        sl = tuple(max(12, int(c * 0.84)) for c in pr)
        acls = getattr(cat_it, "armor_class", "caster")
        st = "robe" if acls == "caster" else ("plate" if acls == "fighter" else "tunic")
        return pr, sl, ar, st
    sub = str(getattr(item, "subtype", "") or "").lower()
    return ARMOR_VISUAL_STYLES.get(iid, ARMOR_VISUAL_STYLES.get(sub, ARMOR_VISUAL_STYLES[fallback_style]))


#: `(local_pos, scale)` of the mitten / boot cube overlaid on each hand / foot pivot, per rig. Every box is >= 0.02 proud
#: of the baked default hand/boot geometry on all four sides (and ends flush with the ground) so nothing Z-fights.
HAND_FOOT_BOXES: dict[str, dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]]] = {
    "barbarian": {
        "hand": ((0.0, -0.46, 0.0), (0.27, 0.17, 0.30)),
        "foot": ((0.0, -0.435, 0.03), (0.31, 0.21, 0.36)),
    },
    "rogue": {
        "hand": ((0.0, -0.46, 0.03), (0.24, 0.17, 0.32)),
        "foot": ((0.0, -0.45, 0.03), (0.26, 0.22, 0.34)),
    },
    "mage": {
        "hand": ((0.0, -0.46, 0.03), (0.24, 0.17, 0.32)),
        "foot": ((0.0, -0.45, 0.03), (0.26, 0.22, 0.34)),
    },
    "explorer": {
        "hand": ((0.0, -0.37, 0.0), (0.21, 0.16, 0.25)),
        "foot": ((0.0, -0.42, 0.03), (0.26, 0.16, 0.32)),
    },
}


def build_hand_foot_overlays(
    overlay,
    eq_hands,
    eq_feet,
    arm_pivots,
    leg_pivots,
    rig: str,
) -> None:
    """Add simple mitten (hands) and boot (feet) cubes to each arm / leg pivot from the equipped item's RGB pair.

    `overlay(pos, scale, rgb, parent)` is the rig's own overlay factory (it tracks the entity for cleanup). Caster
    pieces get a bright cuff / ankle band, leather pieces a dark sole, fighter ("plate") pieces a knuckle / toe plate.
    """
    boxes = HAND_FOOT_BOXES[rig]
    for item, pivots, key, is_foot in ((eq_hands, arm_pivots, "hand", False), (eq_feet, leg_pivots, "foot", True)):
        if item is None:
            continue
        rgb, _, acc, style = resolve_armor_visual_palette(item, "tunic")
        (px, py, pz), (sx, sy, sz) = boxes[key]
        for piv in pivots:
            if is_foot:
                # Boot body starts 0.02u above the ground; the sole is 0.02u wider on every side and flush with it
                overlay((px, py + 0.01, pz), (sx, sy - 0.02, sz), rgb, piv)
                overlay((px, py - sy / 2.0 + 0.02, pz), (sx + 0.04, 0.04, sz + 0.04), _dim(acc, 0.72), piv)
            else:
                overlay((px, py, pz), (sx, sy, sz), rgb, piv)
            if style == "robe":
                top = py + sy / 2.0 - 0.005
                overlay((px, top, pz), (sx + 0.03, 0.04, sz + 0.03), acc, piv)  # cuff / ankle band
            elif style == "plate":
                front = pz + sz / 2.0 + 0.01
                if is_foot:
                    overlay((px, py - 0.02, front), (sx * 0.55, 0.07, 0.04), acc, piv)  # toe plate
                else:
                    overlay((px, py + 0.01, front), (sx * 0.6, 0.05, 0.04), acc, piv)  # knuckle plate
            elif is_foot:
                overlay((px, py + sy / 2.0 - 0.01, pz), (sx + 0.03, 0.05, sz + 0.03), acc, piv)  # boot cuff
            else:
                overlay((px, py + sy / 2.0 - 0.005, pz), (sx + 0.03, 0.04, sz + 0.03), acc, piv)  # wrist strap


def _dim(rgb, f: float) -> tuple[int, int, int]:
    return tuple(max(12, int(c * f)) for c in rgb)  # type: ignore[return-value]


def _merc_equip_snapshot(monster: Monster) -> tuple[str, ...]:
    """Return a fast cache key `(weapon, offhand, head, chest, legs, hands, feet)` for a mercenary's equipped gear."""
    inv = getattr(monster, "inventory", None)
    if inv is None:
        return ("", "", "", "", "", "", "")

    def _k(it) -> str:
        if it is None:
            return ""
        return f"{getattr(it, 'item_id', '')}|{getattr(it, 'subtype', '')}"

    return (
        _k(inv.get_equipped("weapon")),
        _k(inv.get_equipped("offhand")),
        _k(inv.get_equipped("armor", "head")),
        _k(inv.get_equipped("armor", "chest")),
        _k(inv.get_equipped("armor", "legs")),
        _k(inv.get_equipped("armor", "hands")),
        _k(inv.get_equipped("armor", "feet")),
    )


def _classify_merc_weapon_mode(eq_wpn) -> str:
    """Classify an equipped mercenary weapon into `'unarmed'`, `'one_handed'`, `'two_handed'`, or `'dual_wield'`."""
    if eq_wpn is None:
        return "unarmed"
    from core.inventory import is_dual_wield_item, is_two_handed_item

    wid = str(getattr(eq_wpn, "item_id", "") or "")
    if is_dual_wield_item(eq_wpn) or is_dual_wield_weapon_id(wid):
        return "dual_wield"
    if is_two_handed_item(eq_wpn):
        return "two_handed"
    return "one_handed"
