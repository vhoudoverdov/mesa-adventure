"""Shared 3D held weapon, dual-wield, staff, shield, and armor palette builders."""
from __future__ import annotations

import colorsys
from dataclasses import dataclass, field
import math
import zlib
from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from assets.items.sword_catalog import get_sword_visual
from core.diagnostics import note_swallowed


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
        note_swallowed()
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
        note_swallowed()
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
        note_swallowed()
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

    # Curved blades are authored bending toward +X, then rolled 90° about the blade (+Z) axis so the belly faces
    # the ground and the point sweeps skyward. Curved-sword parts only ever yaw, so the roll stays per-part
    # (no extra pivot node to leak): yaw becomes pitch.
    sword_vis = get_sword_visual(weapon_id)
    upturned = weapon_id in ("falchion", "tulwar", "shamshir") or (sword_vis is not None and sword_vis.curve > 0.0)

    def part(
        pos,
        sc,
        rgb,
        rot=(0.0, 0.0, 0.0),
        unlit: bool = False,
        model: str = "cube",
        alpha: int | None = None,
    ) -> Entity:
        if upturned:
            pos = (-pos[1], pos[0], pos[2])
            sc = (sc[1], sc[0], sc[2])
            rot = (-rot[1], 0.0, 0.0)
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
        # Sleek paired rogue daggers (built per hand when dual-wielding; silhouette & palette per catalog item)
        from assets.items import get_item
        from assets.items.item_models_3d import emit_dagger_3d

        cat_dg = get_item(weapon_id)
        emit_dagger_3d(
            lambda pos, sc, rgb, rot=(0.0, 0.0, 0.0), emissive=False, model="cube": part(pos, sc, rgb, rot=rot, unlit=emissive, model=model),
            cat_dg,
            orientation="held",
        )
        slash_z, slash_len, slash_w = 0.56, 0.68, 0.42
    elif (lambda _w: _w is not None and getattr(_w, "subtype", "") == "dagger")((__import__("assets.items", fromlist=["get_item"]).get_item(weapon_id))):
        from assets.items import get_item
        from assets.items.item_models_3d import emit_dagger_3d

        emit_dagger_3d(
            lambda pos, sc, rgb, rot=(0.0, 0.0, 0.0), emissive=False, model="cube": part(pos, sc, rgb, rot=rot, unlit=emissive, model=model),
            get_item(weapon_id),
            orientation="held",
        )
        slash_z, slash_len, slash_w = 0.56, 0.68, 0.42
    elif (lambda _w: _w is not None and getattr(_w, "subtype", "") == "bow")((__import__("assets.items", fromlist=["get_item"]).get_item(weapon_id))):
        from assets.items import get_item
        from assets.items.item_models_3d import emit_bow_3d

        emit_bow_3d(
            lambda pos, sc, rgb, rot=(0.0, 0.0, 0.0), emissive=False, model="cube": part(pos, sc, rgb, rot=rot, unlit=emissive, model=model),
            get_item(weapon_id),
            orientation="held",
        )
        slash_z, slash_len, slash_w = 0.58, 0.52, 0.34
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
        part((0.0, 0.058, 0.39), (0.046, 0.024, 0.52), steel_dark)
        part((0.0, 0.0, 0.63), (0.118, 0.126, 0.090), xb_trim)
        part((0.0, 0.012, 0.63), (0.30, 0.054, 0.060), steel)
        for side in (-1, 1):
            part((side * 0.25, 0.012, 0.55), (0.28, 0.042, 0.048), steel_hi, rot=(0.0, side * 26.0, 0.0))
            part((side * 0.18, 0.042, 0.35), (0.018, 0.018, 0.38), bowstring_c, rot=(0.0, -side * 30.0, 0.0))
        part((0.0, 0.0, 0.75), (0.12, 0.034, 0.13), steel_dark)
        part((0.0, 0.078, 0.48), (0.026, 0.026, 0.42), bolt_wood)
        part((0.0, 0.078, 0.72), (0.044, 0.042, 0.09), steel_hi)
        if weapon_id == "gilded_windlass_crossbow":
            for side in (-1, 1):
                part((side * 0.09, 0.01, 0.02), (0.07, 0.03, 0.03), gold)
                part((side * 0.13, 0.04, 0.02), (0.03, 0.08, 0.03), gold)
        elif weapon_id == "catacomb_siege_arbalest":
            part((0.0, -0.02, 0.82), (0.18, 0.028, 0.16), steel_dark)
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
        part((0.0, 0.0, 0.30), (0.082, 0.050, 0.075), leather_dark)
        part((0.0, 0.034, 0.32), (0.050, 0.050, 0.050), clay)
        slash_z, slash_len, slash_w = 0.50, 0.42, 0.30
    elif weapon_id == "estoc":
        part((0.0, 0.0, 0.08), (0.06, 0.06, 0.30), leather_dark)
        part((0.0, 0.0, -0.09), (0.09, 0.09, 0.09), steel_dark)
        part((0.0, 0.0, 0.25), (0.34, 0.08, 0.07), steel_dark)
        part((0.0, 0.0, 0.80), (0.065, 0.048, 1.08), steel)
        part((0.0, 0.0, 1.38), (0.038, 0.032, 0.16), steel_hi)
        slash_z, slash_len, slash_w = 0.96, 1.15, 0.38
    elif weapon_id == "falchion":
        part((0.0, 0.0, 0.08), (0.07, 0.07, 0.28), leather)
        part((0.0, 0.0, -0.08), (0.11, 0.10, 0.09), brass)
        part((0.0, 0.0, 0.24), (0.36, 0.09, 0.08), brass)
        chain_xz(
            [(0.0, 0.28), (0.01, 0.62), (0.04, 0.94), (0.05, 1.16), (0.01, 1.26)],
            widths=[0.12, 0.15, 0.21, 0.17],
            thickness=0.045,
            colors=[steel] * 4,
            overlap=0.05,
        )
        slash_z, slash_len, slash_w = 0.92, 1.02, 0.62
    elif weapon_id == "tulwar":
        part((0.0, 0.0, 0.08), (0.065, 0.065, 0.26), crimson)
        part((0.0, 0.0, -0.08), (0.15, 0.14, 0.05), gold)
        part((0.0, 0.0, 0.23), (0.34, 0.08, 0.07), gold)
        chain_xz(
            [(-0.15, 0.23), (-0.17, 0.08), (-0.12, -0.06)],  # knuckle-bow sits under the grip, edge side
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
        part((0.0, 0.0, 0.23), (0.32, 0.08, 0.065), gold)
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
        part((0.0, 0.0, 1.49), (0.075, 0.030, 0.18), steel_hi)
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
        part((0.0, 0.0, 0.28), (0.62, 0.10, 0.085), gold)
        part((0.0, 0.0, 0.44), (0.11, 0.068, 0.28), leather_dark)
        part((-0.13, 0.0, 0.62), (0.24, 0.06, 0.06), gold, rot=(0.0, -24.0, 0.0))
        part((0.13, 0.0, 0.62), (0.24, 0.06, 0.06), gold, rot=(0.0, 24.0, 0.0))
        part((0.0, 0.0, 1.18), (0.16, 0.052, 1.32), steel)
        part((0.0, 0.0, 1.90), (0.09, 0.036, 0.22), steel_hi)
        slash_z, slash_len, slash_w = 1.30, 1.64, 0.80
    elif weapon_id == "tundra_gothic_axe":
        haft_w = (112, 82, 54)
        etch = (88, 92, 104)
        mid_s = (144, 152, 166)
        part((0.0, 0.0, 0.48), (0.095, 0.095, 1.66), haft_w)
        part((0.0, 0.0, 0.04), (0.115, 0.115, 0.56), leather_dark)
        part((0.0, 0.0, -0.28), (0.155, 0.155, 0.16), etch)
        part((0.0, 0.0, -0.18), (0.135, 0.135, 0.055), brass)
        part((0.0, 0.0, 0.34), (0.135, 0.135, 0.06), brass)
        part((0.0, 0.0, 0.90), (0.155, 0.155, 0.06), brass)
        part((0.0, 0.0, 1.12), (0.21, 0.21, 0.36), mid_s)
        part((0.0, 0.0, 1.34), (0.16, 0.16, 0.07), brass)
        part((0.0, 0.0, 1.43), (0.09, 0.09, 0.14), brass)
        for side in (-1, 1):
            part((side * 0.26, 0.0, 1.12), (0.34, 0.074, 0.46), etch)
            part((side * 0.34, 0.0, 1.38), (0.30, 0.062, 0.30), etch, rot=(0.0, -side * 28.0, 0.0))
            part((side * 0.34, 0.0, 0.86), (0.30, 0.062, 0.30), etch, rot=(0.0, side * 28.0, 0.0))
            part((side * 0.48, 0.0, 1.12), (0.13, 0.044, 0.56), steel_hi)
            part((side * 0.43, 0.0, 1.48), (0.12, 0.028, 0.34), steel_hi, rot=(0.0, -side * 24.0, 0.0))
            part((side * 0.43, 0.0, 0.76), (0.12, 0.028, 0.34), steel_hi, rot=(0.0, side * 24.0, 0.0))
        slash_z, slash_len, slash_w = 1.24, 1.56, 0.92
    elif weapon_id == "simple_wooden_staff":
        wood_ash = (146, 104, 62)
        part((0.0, 0.0, 0.56), (0.085, 0.085, 1.68), wood_ash)
        part((0.0, 0.0, 0.06), (0.098, 0.098, 0.36), leather)
        part((0.0, 0.0, -0.28), (0.105, 0.105, 0.10), brass)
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
        from assets.items.item_models_3d import emit_arcane_focus_3d

        cat_st = get_item(weapon_id)
        shaft_c = tuple(getattr(cat_st, "primary_rgb", (84, 54, 34))) if cat_st is not None else (84, 54, 34)
        wrap_c = tuple(getattr(cat_st, "accent_rgb", (36, 62, 128))) if cat_st is not None else (36, 62, 128)
        pal = resolve_staff_tip_palette(weapon_id)
        is_renowned = cat_st is not None and getattr(cat_st, "rarity", ItemRarity.COMMON) >= ItemRarity.RENOWNED
        base_w = str(getattr(cat_st, "base_weapon", "Staff") or "Staff").lower()
        if any(k in base_w for k in ("wand", "distaff", "divining", "blasting")):
            tip_z = emit_arcane_focus_3d(
                lambda pos, sc, rgb, rot=(0.0, 0.0, 0.0), emissive=False, model="cube": part(pos, sc, rgb, rot=rot, unlit=emissive, model=model),
                cat_st,
                orientation="held",
                crystal_rgb=pal.crystal_rgb,
                core_rgb=pal.glow_core_rgb,
            )
            outer_sc = (0.14, 0.14, 0.16)
            inner_sc = (0.085, 0.085, 0.095)
            halo_sc = (0.20, 0.20, 0.22)
        else:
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
            part((0.0, 0.0, hz), (0.32 * hs, 0.058 * hs, 0.18 * hs), head_c)
            part((0.0, 0.0, hz), (0.058 * hs, 0.32 * hs, 0.192 * hs), head_c)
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
        pommel_c = vis.pommel_rgb if vis.pommel_rgb is not None else trim_c
        blade_hi = tuple(min(255, int(c * 1.12 + 14)) for c in blade_c)
        grip_len = 0.50 if is_2h else 0.36
        gz = -0.10 + grip_len + 0.05           # guard centre z (grip spans -0.10 .. gz)
        bz = gz + 0.045                        # blade root z
        blen, bw = vis.blade_len, vis.blade_w
        part((0.0, 0.0, -0.10 + grip_len * 0.5), (0.074, 0.074, grip_len), grip_c)
        # Pommel
        if vis.pommel == "disc":
            part((0.0, 0.0, -0.13), (0.15, 0.15, 0.06), pommel_c)
        elif vis.pommel == "wheel":
            part((0.0, 0.0, -0.13), (0.12, 0.12, 0.12), pommel_c)
            part((0.0, 0.0, -0.13), (0.15, 0.15, 0.06), pommel_c, rot=(0.0, 0.0, 45.0))
        elif vis.pommel == "spike":
            part((0.0, 0.0, -0.13), (0.11, 0.11, 0.10), pommel_c)
            part((0.0, 0.0, -0.20), (0.05, 0.05, 0.10), pommel_c)
        else:
            part((0.0, 0.0, -0.13), (0.12, 0.12, 0.12), pommel_c)
        # Guard
        if vis.guard == "short":
            part((0.0, 0.0, gz), (0.20, 0.092, 0.06), trim_c)
        elif vis.guard == "wide":
            part((0.0, 0.0, gz), (0.58, 0.092, 0.07), trim_c)
            part((-0.29, 0.0, gz), (0.07, 0.092, 0.11), trim_c)
            part((0.29, 0.0, gz), (0.07, 0.092, 0.11), trim_c)
        elif vis.guard == "winged":
            part((0.0, 0.0, gz), (0.46, 0.092, 0.07), trim_c)
            part((-0.25, 0.0, gz + 0.07), (0.12, 0.092, 0.17), trim_c, rot=(0.0, 18.0, 0.0))
            part((0.25, 0.0, gz + 0.07), (0.12, 0.092, 0.17), trim_c, rot=(0.0, -18.0, 0.0))
        elif vis.guard == "disc":
            part((0.0, 0.0, gz), (0.30, 0.30, 0.05), trim_c)
        elif vis.guard == "basket":
            part((0.0, 0.0, gz), (0.34, 0.092, 0.06), trim_c)
            part((0.0, 0.14, gz + 0.07), (0.05, 0.05, 0.18), trim_c)
            part((0.0, -0.14, gz + 0.07), (0.05, 0.05, 0.18), trim_c)
            part((0.0, 0.0, gz + 0.14), (0.05, 0.30, 0.05), trim_c)
        else:
            part((0.0, 0.0, gz), (0.40, 0.092, 0.065), trim_c)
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
            chain_xz(pts, widths=widths, thickness=0.05, colors=[blade_c] * 5, overlap=0.05)
        else:
            part((0.0, 0.0, bz + blen * 0.5), (bw, 0.05, blen), blade_c)
            part((0.0, 0.0, bz + blen + 0.07), (bw * 0.55, 0.034, 0.16), blade_hi)
            if vis.glow_rgb is not None:
                part((0.0, 0.0, bz + blen * 0.50), (bw * 0.28, 0.064, blen * 0.70), vis.glow_rgb, unlit=True)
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
        part((0.0, 0.0, 0.26), (0.46, 0.095, 0.085), gold)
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
        part((0.0, 0.0, 1.15), (0.08, 0.030, 0.16), steel_hi)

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
        part((BX, 0.1025, 0.30), (BT, 0.405, 0.05), a_rgb)
        part((BX, 0.1025, -0.10), (BT, 0.405, 0.05), a_rgb)
    elif shape == "pavise":
        part((-0.095, 0.02, 0.10), (0.05, 0.68, 0.44), p_rgb)
        part((BX, 0.02, 0.10), (BT, 0.65, 0.11), a_rgb)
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
        part((BX, 0.0625, 0.30), (BT, 0.405, 0.05), a_rgb)
        part((BX, 0.0625, -0.10), (BT, 0.405, 0.05), a_rgb)
        part((BX, -0.27, 0.10), (BT, 0.05, 0.32), a_rgb)

    # Outward emblem on stepped -X planes (-0.143 / -0.160; fronts >=0.02u / 0.034u proud of the -0.146 rim)
    if emblem == "stag":
        part((-0.143, 0.00, 0.10), (0.046, 0.10, 0.17), e_rgb)
        part((-0.143, 0.095, 0.16), (0.046, 0.09, 0.06), e_rgb)
        part((-0.143, 0.165, 0.19), (0.046, 0.05, 0.09), e_rgb)
        part((-0.143, -0.095, 0.15), (0.046, 0.09, 0.042), e_rgb)
        part((-0.143, -0.095, 0.04), (0.046, 0.09, 0.042), e_rgb)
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


def resolve_armor_visual_spec(
    item,
    fallback_style: str = "robe",
) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str, str, str]:
    """Resolve `(primary_rgb, sleeve_rgb, accent_rgb, style, visual_shape, item_id)` for any equipped armor item."""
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
        shape = str(getattr(cat_it, "visual_shape", "") or "")
        return pr, sl, ar, st, shape, iid
    sub = str(getattr(item, "subtype", "") or "").lower()
    pr, sl, ar, st = ARMOR_VISUAL_STYLES.get(iid, ARMOR_VISUAL_STYLES.get(sub, ARMOR_VISUAL_STYLES[fallback_style]))
    return pr, sl, ar, st, "", iid


def resolve_armor_visual_palette(
    item,
    fallback_style: str = "robe",
) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str]:
    """Resolve `(torso_rgb, sleeve_rgb, trim_rgb, style)` for any equipped `Armor` `InventoryItem`."""
    pr, sl, ar, st, _, _ = resolve_armor_visual_spec(item, fallback_style)
    return pr, sl, ar, st


def _hi(rgb, f: float = 1.15) -> tuple[int, int, int]:
    return tuple(min(255, int(c * f + 10)) for c in rgb)  # type: ignore[return-value]


#: Per-rig head geometry envelope: `(cy, top_y, cap_w, cap_d, full_w, full_d, full_bot_y)` in the head parent's frame.
#: Sized >= 0.015u proud of head, eyes, beard, bandana, neck scarf and hair boxes so every helmet silhouette stays Z-fight free.
HEAD_RIG_SPECS: dict[str, tuple[float, float, float, float, float, float, float]] = {
    "player":    (1.345, 1.525, 0.46, 0.46, 0.46, 0.46, 1.20),
    "explorer":  (1.340, 1.520, 0.46, 0.50, 0.46, 0.50, 1.195),
    "barbarian": (0.190, 0.380, 0.48, 0.48, 0.48, 0.52, 0.045),
    "rogue":     (0.210, 0.400, 0.50, 0.50, 0.50, 0.52, 0.065),
    "mage":      (0.210, 0.436, 0.50, 0.52, 0.58, 0.56, 0.065),
    "bard":      (0.180, 0.370, 0.48, 0.50, 0.48, 0.52, 0.035),
}

#: Caster headgear that wears a Fennick-style bent pointed wizard hat.
WIZARD_HAT_SHAPES: frozenset[str] = frozenset({"chaperon"})
WIZARD_HAT_IDS: frozenset[str] = frozenset({"vesper_chant_hood"})

#: Fighter helms that sport swept heraldic side wings.
WINGED_HELM_SHAPES: frozenset[str] = frozenset({"armet"})
WINGED_HELM_IDS: frozenset[str] = frozenset({
    "tournament_close_helm",
    "storm_crested_sallet",
    "gilded_oath_bascinet",
    "rune_etched_barbute",
})
#: Elite winged fighter helms that sport twin swept-back Imperial Hussar halo-wing crests.
HUSSAR_WINGED_HELM_IDS: frozenset[str] = frozenset({
    "vermilion_knight_helm",
})


def head_hides_side_hair(eq_head) -> bool:
    """True when the equipped head piece has cheek guards or a full enclose that should hide explorer side-hair."""
    if eq_head is None:
        return False
    _, _, _, style, shape, iid = resolve_armor_visual_spec(eq_head, "robe")
    if style == "plate":
        return True
    if shape in ("leather_coif", "studded_coif", "leather_cowl", "cowl", "buff_hood", "wimple"):
        return True
    return iid in WIZARD_HAT_IDS


def build_head_armor_overlays(
    overlay,
    eq_head,
    head_parent,
    rig: str,
) -> str:
    """Build distinct blocky 3D headwear overlays from an equipped armor item's `visual_shape` & palette.

    `overlay(pos, scale, rgb, parent=None, rot=(0, 0, 0))` is the rig's own overlay factory.
    Returns the resolved armor style (`"plate"`, `"robe"`, or `"tunic"`), or `"none"` when `eq_head` is `None`.
    """
    if eq_head is None:
        return "none"
    pr, _, acc, style, shape, iid = resolve_armor_visual_spec(eq_head, "robe")
    p_dk = _dim(pr, 0.80)
    p_hi = _hi(pr, 1.14)
    acc_hi = _hi(acc, 1.12)
    cy, top_y, w, d, fw, fd, full_bot = HEAD_RIG_SPECS[rig]
    cap_y = top_y + 0.005     # h=0.13 -> [top_y - 0.06, top_y + 0.07] (clear of mage side-hair & explorer back-hair)
    cap_top = cap_y + 0.065
    visor_dark = (24, 28, 36)

    def box(pos, sc, rgb, rot=(0.0, 0.0, 0.0)) -> None:
        overlay(pos, sc, rgb, head_parent, rot)

    if style == "plate":
        full_h = (cap_top - full_bot)
        full_cy = full_bot + full_h * 0.5
        has_wings = (shape in WINGED_HELM_SHAPES) or (iid in WINGED_HELM_IDS)

        if shape == "great_helm":
            # Flat-topped barrel great helm with eye slit and staggered cruciform reinforcement cross
            box((0.0, full_cy, 0.0), (fw, full_h, fd), pr)
            box((0.0, cap_top + 0.025, 0.0), (fw - 0.04, 0.05, fd - 0.04), p_hi)
            box((0.0, cy + 0.045, fd * 0.5 + 0.015), (fw * 0.74, 0.055, 0.03), visor_dark)
            box((0.0, full_cy, fd * 0.5 + 0.038), (0.065, full_h * 0.84, 0.028), acc)
            box((0.0, cy + 0.005, fd * 0.5 + 0.055), (fw * 0.78, 0.055, 0.024), acc_hi)
        elif shape == "kettle_hat":
            # Wide-brimmed infantry kettle hat with domed crown and accent hatband
            box((0.0, cap_y + 0.03, 0.0), (w, 0.17, d), pr)
            box((0.0, top_y - 0.015, 0.0), (w + 0.28, 0.055, d + 0.28), p_dk)
            box((0.0, top_y + 0.038, 0.0), (w + 0.06, 0.048, d + 0.06), acc)
            box((0.0, cap_y + 0.145, 0.0), (w * 0.62, 0.065, d * 0.62), p_hi)
        elif shape == "sallet":
            # Sleek gothic sallet with stepped front visor, swept lobster-tail neck guard, and crest/wings
            box((0.0, cap_y + 0.01, 0.01), (w, 0.16, d + 0.04), pr)
            box((0.0, top_y - 0.055, d * 0.5 + 0.045), (w * 0.88, 0.11, 0.07), p_hi)
            box((0.0, top_y - 0.055, d * 0.5 + 0.088), (w * 0.72, 0.042, 0.024), visor_dark)
            box((0.0, cy - 0.01, -(d * 0.5 + 0.10)), (w * 0.90, 0.075, 0.24), p_dk, rot=(26.0, 0.0, 0.0))
            box((0.0, cap_y + 0.13, 0.0), (0.07, 0.09, d * 0.78), acc)
        elif shape in ("armet", "close_helm"):
            # Closed knightly armet / close helm with pointed visor, eye slit, and tall crest (or crown spikes)
            box((0.0, full_cy, 0.0), (fw, full_h, fd), pr)
            box((0.0, cy + 0.02, fd * 0.5 + 0.038), (fw * 0.78, 0.18, 0.076), p_hi)
            box((0.0, cy + 0.055, fd * 0.5 + 0.084), (fw * 0.64, 0.044, 0.024), visor_dark)
            if iid == "crown_of_the_undying_bastion":
                # Regal crowned bastion crest: gleaming diadem band + 3 tall crown spikes + plume
                box((0.0, cap_top - 0.01, 0.0), (fw + 0.04, 0.055, fd + 0.04), acc)
                for sx_sp in (-fw * 0.34, 0.0, fw * 0.34):
                    h_sp = 0.13 if sx_sp == 0.0 else 0.095
                    box((sx_sp, cap_top + h_sp * 0.5 + 0.018, fd * 0.5 + 0.025), (0.065, h_sp, 0.045), acc_hi)
                box((0.0, cap_top + 0.085, -0.04), (0.085, 0.12, fd * 0.72), acc)
            else:
                box((0.0, cap_top + 0.055, 0.0), (0.085, 0.11, fd * 0.80), acc)
        elif shape == "bascinet":
            # Pointed steeple-top bascinet with browband and cheek plates
            box((0.0, cap_y + 0.01, 0.0), (w, 0.16, d), pr)
            box((0.0, cap_y + 0.125, 0.0), (w * 0.66, 0.09, d * 0.66), p_hi)
            box((0.0, cap_y + 0.195, 0.0), (w * 0.34, 0.07, d * 0.34), p_hi)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.052, d + 0.06), acc)
            if rig != "mage":
                for sx_c in (-1.0, 1.0):
                    box((sx_c * (w * 0.5 - 0.01), cy - 0.01, 0.02), (0.065, 0.20, 0.24), p_dk)
        elif shape == "barbute":
            # T-faced barbute with sculpted cheek plates and nasal ridge
            box((0.0, cap_y + 0.01, 0.0), (w, 0.16, d), pr)
            box((0.0, cap_y + 0.11, 0.0), (0.075, 0.07, d * 0.74), acc)
            box((0.0, cy + 0.01, d * 0.5 + 0.018), (0.055, 0.19, 0.036), p_hi)
            if rig != "mage":
                for sx_c in (-1.0, 1.0):
                    box((sx_c * (w * 0.5 - 0.01), cy - 0.02, 0.06), (0.075, 0.22, 0.22), pr)
            box((0.0, cy - 0.02, -(d * 0.5 + 0.02)), (w * 0.94, 0.22, 0.07), p_dk)
        elif shape == "spangenhelm":
            # Domed iron cap with staggered crossed accent bands and top boss
            box((0.0, cap_y + 0.01, 0.0), (w, 0.15, d), pr)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.050, d + 0.06), acc)
            box((0.0, cap_y + 0.030, 0.0), (w + 0.028, 0.135, 0.065), acc)
            box((0.0, cap_y + 0.048, 0.0), (0.065, 0.145, d + 0.028), acc_hi)
            box((0.0, cap_y + 0.145, 0.0), (0.10, 0.055, 0.10), acc_hi)
        elif shape == "nasal_helm":
            # Domed iron helm with accent rim and bold vertical nasal bar
            box((0.0, cap_y + 0.01, 0.0), (w, 0.15, d), pr)
            box((0.0, cap_y + 0.11, 0.0), (w * 0.68, 0.06, d * 0.68), p_hi)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.050, d + 0.06), acc)
            box((0.0, cy + 0.015, d * 0.5 + 0.022), (0.06, 0.20, 0.04), p_hi)
        else:
            # Cervelliere / fallback close-fitting iron skullcap
            box((0.0, cap_y + 0.005, 0.0), (w, 0.15, d), pr)
            box((0.0, cap_y + 0.105, 0.0), (w * 0.70, 0.06, d * 0.70), p_hi)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.046, d + 0.06), acc)

        if has_wings:
            wing_w = fw if shape in ("armet", "close_helm") else w
            if iid in HUSSAR_WINGED_HELM_IDS:
                # Imperial Hussar twin swept-back halo-wing crests with serrated crimson-and-black vanes
                ember = (min(255, int(pr[0] * 1.24 + 10)), min(255, int(pr[1] * 1.45 + 18)), min(255, int(pr[2] * 1.35 + 10)))
                box((0.0, cap_top - 0.04, 0.0), (wing_w + 0.036, 0.052, fd + 0.036), acc_hi)
                box((0.0, cap_top + 0.115, -0.02), (0.054, 0.048, fd * 0.62), p_hi)
                for side in (-1.0, 1.0):
                    # Temple socket anchored into helm wall
                    box((side * (wing_w * 0.5 + 0.022), cap_y - 0.005, -0.04), (0.074, 0.145, 0.16), acc_hi)
                    # 3-segment curved obsidian crescent spine arching behind the crown
                    box((side * (wing_w * 0.5 + 0.056), cap_y + 0.095, -0.14), (0.054, 0.24, 0.084), acc, rot=(-32.0, side * 10.0, side * -18.0))
                    box((side * (wing_w * 0.5 + 0.084), cap_y + 0.240, -0.215), (0.050, 0.23, 0.080), acc_hi, rot=(-12.0, side * 8.0, side * -10.0))
                    box((side * (wing_w * 0.5 + 0.060), cap_y + 0.370, -0.195), (0.046, 0.19, 0.074), acc, rot=(24.0, side * 4.0, side * 12.0))
                    # 5 serrated stepped vanes fanning outward along the halo spine
                    for dx, dy, dz, sx, sy, sz, rx, rz, col in (
                        (0.084, 0.055, -0.195, 0.028, 0.068, 0.18, -18.0, -18.0, pr),
                        (0.108, 0.148, -0.245, 0.032, 0.068, 0.21, -8.0, -14.0, p_hi),
                        (0.114, 0.240, -0.280, 0.034, 0.068, 0.23, 4.0, -10.0, ember),
                        (0.100, 0.332, -0.272, 0.030, 0.068, 0.21, 18.0, -2.0, p_hi),
                        (0.066, 0.410, -0.238, 0.026, 0.062, 0.18, 34.0, 12.0, acc_hi),
                    ):
                        box((side * (wing_w * 0.5 + dx), cap_y + dy, dz), (sx, sy, sz), col, rot=(rx, side * 8.0, side * rz))
            else:
                # Swept heraldic side wings angled cleanly outside the helm walls
                for side in (-1.0, 1.0):
                    wx = side * (wing_w * 0.5 + 0.065)
                    box((wx, cap_y + 0.07, -0.03), (0.045, 0.24, 0.16), acc_hi, rot=(-16.0, 0.0, side * -26.0))
                    box((wx + side * 0.045, cap_y + 0.18, -0.08), (0.035, 0.16, 0.10), acc, rot=(-22.0, 0.0, side * -34.0))

    elif style == "robe":
        if shape in WIZARD_HAT_SHAPES or iid in WIZARD_HAT_IDS:
            # Fennick-style bent pointed wizard hat: wide brim, buckled band, and 3 jaunty tilted spire tiers!
            box((0.0, top_y + 0.015, 0.0), (w + 0.22, 0.055, d + 0.22), p_dk)
            box((0.0, top_y + 0.068, 0.0), (w + 0.015, 0.055, d + 0.015), acc)
            box((0.0, top_y + 0.068, (d + 0.015) * 0.5 + 0.016), (0.11, 0.085, 0.032), acc_hi)
            box((0.0, top_y + 0.14, 0.0), (w * 0.86, 0.14, d * 0.86), pr)
            box((0.015, top_y + 0.27, -0.02), (w * 0.64, 0.15, d * 0.64), pr, rot=(0.0, 0.0, 7.0))
            box((0.055, top_y + 0.40, -0.04), (w * 0.44, 0.15, d * 0.44), pr, rot=(0.0, 0.0, -13.0))
            box((0.11, top_y + 0.51, -0.06), (0.12, 0.16, 0.12), pr, rot=(0.0, 0.0, -29.0))
        elif shape in ("circlet", "chaplet", "tiara"):
            # Open gleaming browband / filigree diadem (leaves hair/crown visible!)
            bw, bd = w + 0.06, d + 0.06
            band_y = top_y - 0.042
            fz = bd * 0.5 - 0.022
            box((0.0, band_y, fz), (bw, 0.054, 0.044), pr)
            box((0.0, band_y, -fz), (bw, 0.054, 0.044), pr)
            box((-(bw * 0.5 - 0.022), band_y, 0.0), (0.044, 0.054, bd - 0.10), pr)
            box((bw * 0.5 - 0.022, band_y, 0.0), (0.044, 0.054, bd - 0.10), pr)
            # Central arched crest + bright jewel (stepped proud in Z so no face co-planes with the browband)
            box((0.0, band_y + 0.062, fz + 0.018), (0.16, 0.095, 0.044), p_hi)
            box((0.0, band_y + 0.062, fz + 0.052), (0.068, 0.068, 0.028), acc_hi)
            if shape in ("tiara", "chaplet"):
                for sx_t in (-0.14, 0.14):
                    box((sx_t, band_y + 0.060, fz + 0.014), (0.055, 0.066, 0.032), p_hi)
                box((0.0, band_y + 0.135, fz + 0.014), (0.062, 0.054, 0.032), p_hi)
        elif shape == "mitre":
            # Tall twin-peaked ceremonial mitre with embroidered front band & twin trailing back lappets
            box((0.0, cap_y + 0.01, 0.0), (w, 0.14, d), pr)
            box((0.0, cap_y + 0.16, 0.09), (w * 0.88, 0.22, 0.14), pr)
            box((0.0, cap_y + 0.31, 0.09), (w * 0.48, 0.11, 0.11), p_hi)
            box((0.0, cap_y + 0.16, -0.09), (w * 0.88, 0.22, 0.14), p_dk)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.052, d + 0.06), acc)
            box((0.0, cap_y + 0.16, 0.176), (0.075, 0.24, 0.032), acc_hi)
            for sx_l in (-0.14, 0.14):
                box((sx_l, cy - 0.04, -(d * 0.5 + 0.018)), (0.068, 0.24, 0.032), acc)
        elif shape == "coronet":
            # Plush velvet cap encircled by a scalloped gold/bronze coronet rim with front peaks
            box((0.0, cap_y + 0.025, 0.0), (w - 0.02, 0.18, d - 0.02), pr)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.056, d + 0.06), acc)
            for sx_c, ch in ((-0.16, 0.07), (0.0, 0.10), (0.16, 0.07)):
                box((sx_c, top_y + 0.015 + ch * 0.5, (d + 0.06) * 0.5 + 0.016), (0.068, ch, 0.032), acc_hi)
        else:
            # Draped cloth hood / headscarf / cloth_coif / wimple
            drape_h = 0.25 if rig == "mage" else 0.34
            drape_y = (cy + 0.03) if rig == "mage" else (cy - 0.01)
            box((0.0, cap_y + 0.01, -0.01), (w + 0.01, 0.14, d + 0.02), pr)
            box((0.0, drape_y, -(d * 0.5 + 0.02)), (w * 0.94, drape_h, 0.10), p_dk)
            box((0.0, top_y - 0.015, (d + 0.02) * 0.5 + 0.014), (w * 0.90, 0.055, 0.032), acc)
            if shape == "hood":
                box((0.0, cap_y + 0.03, -(d * 0.5 + 0.11)), (w * 0.56, 0.16, 0.18), p_dk, rot=(20.0, 0.0, 0.0))
            elif shape == "wimple" and rig != "mage":
                for sx_w in (-1.0, 1.0):
                    box((sx_w * (w * 0.5 + 0.01), cy - 0.02, -0.02), (0.055, 0.24, 0.24), p_hi)

    else:
        # Leather headwear (huntsman_cap, cowl/hood, coif/studded_coif, banded/brigandine, skullcap)
        if shape == "huntsman_cap":
            # Wide-brimmed ranger/huntsman hat with a tall jaunty accent feather
            box((0.0, top_y + 0.01, 0.02), (w + 0.20, 0.055, d + 0.22), p_dk)
            box((0.0, top_y + 0.110, -0.02), (w * 0.84, 0.13, d * 0.84), pr)
            box((0.0, top_y + 0.052, -0.02), (w * 0.90, 0.044, d * 0.90), acc)
            box((w * 0.48, top_y + 0.21, -0.04), (0.045, 0.24, 0.09), acc_hi, rot=(0.0, 0.0, -14.0))
        elif shape in ("leather_cowl", "cowl", "buff_hood"):
            # Deep ranger hood/cowl with peaked brow and trailing back tail
            drape_h = 0.24 if rig == "mage" else 0.30
            drape_y = (cy + 0.03) if rig == "mage" else (cy - 0.01)
            box((0.0, cap_y + 0.015, -0.01), (w + 0.02, 0.15, d + 0.04), pr)
            box((0.0, cap_y + 0.05, -(d * 0.5 + 0.10)), (w * 0.58, 0.16, 0.18), p_dk, rot=(22.0, 0.0, 0.0))
            box((0.0, drape_y, -(d * 0.5 + 0.02)), (w * 0.94, drape_h, 0.09), p_dk)
            box((0.0, top_y - 0.052, -0.01), (w + 0.06, 0.048, d + 0.09), acc)
        elif shape in ("banded_cap", "brigandine_cap"):
            # Reinforced cap with crossed bands or brow rivets
            box((0.0, cap_y + 0.01, 0.0), (w, 0.16, d), pr)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.050, d + 0.06), acc)
            if shape == "banded_cap":
                box((0.0, cap_y + 0.030, 0.0), (w + 0.028, 0.135, 0.065), acc)
                box((0.0, cap_y + 0.048, 0.0), (0.065, 0.145, d + 0.028), acc_hi)
            else:
                for rx in (-0.13, 0.0, 0.13):
                    box((rx, cap_y + 0.02, d * 0.5 + 0.016), (0.052, 0.052, 0.03), acc_hi)
        elif shape in ("leather_coif", "studded_coif"):
            # Fitted coif with cheek flaps (+ proud brass brow studs on studded_coif)
            box((0.0, cap_y + 0.01, 0.0), (w, 0.15, d), pr)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.048, d + 0.06), acc)
            if rig != "mage":
                for sx_c in (-1.0, 1.0):
                    box((sx_c * (w * 0.5 - 0.01), cy - 0.02, -0.01), (0.065, 0.24, 0.24), p_dk)
            if shape == "studded_coif":
                for rx in (-0.13, 0.0, 0.13):
                    box((rx, cap_y + 0.02, d * 0.5 + 0.016), (0.052, 0.052, 0.03), acc_hi)
        else:
            # Snug leather skullcap / arming_cap / boiled_cap
            box((0.0, cap_y + 0.01, 0.0), (w, 0.16, d), pr)
            box((0.0, top_y - 0.052, 0.0), (w + 0.06, 0.052, d + 0.06), acc)
            if shape == "boiled_cap":
                box((0.0, cap_y + 0.11, 0.0), (w * 0.64, 0.06, d * 0.64), p_hi)

    return style


#: Caster footwear that gets upturned pointed elfin/wizard toes.
POINTED_SHOE_SHAPES: frozenset[str] = frozenset({
    "soft_shoes", "velvet_slippers", "hush_slippers", "saint_slippers", "firmament_treads",
})
#: Leather footwear with taller turned-down riding/hunter cuffs.
TALL_BOOT_SHAPES: frozenset[str] = frozenset({
    "riding_boots", "laced_boots", "trail_boots", "league_boots", "eclipse_striders",
})
#: Fighter footwear with pointed armored sabaton toes and ankle guards.
POINTED_SABATON_SHAPES: frozenset[str] = frozenset({
    "articulated_sabatons", "march_sabatons", "citadel_sabatons", "ironstride_sabatons",
})
#: Caster gloves with a wide flared bell cuff.
FLARED_CUFF_GLOVE_SHAPES: frozenset[str] = frozenset({
    "velvet_gloves", "silk_gloves", "cantor_gloves", "litany_gloves", "astral_handwraps",
})
#: Leather gloves with proud brass/accent knuckle studs.
STUDDED_GLOVE_SHAPES: frozenset[str] = frozenset({
    "studded_gloves", "briar_gloves", "nightlock_gloves", "phantom_grips",
})
#: Fighter gauntlets with flared gothic wrist cuffs.
FLARED_GAUNTLET_SHAPES: frozenset[str] = frozenset({
    "gothic_gauntlets", "oath_gauntlets", "vigil_gauntlets", "sunforged_gauntlets",
})


#: `(local_pos, scale)` of the mitten / boot cube overlaid on each hand / foot pivot, per rig. Every box is >= 0.02 proud
#: of the baked default hand/boot geometry on all four sides (and ends flush with the ground) so nothing Z-fights.
HAND_FOOT_BOXES: dict[str, dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]]] = {
    "barbarian": {
        "hand": ((0.0, -0.475, 0.015), (0.27, 0.16, 0.30)),
        "foot": ((0.0, -0.435, 0.03), (0.31, 0.21, 0.36)),
    },
    "rogue": {
        "hand": ((0.0, -0.518, 0.0), (0.24, 0.145, 0.28)),
        "foot": ((0.0, -0.45, 0.03), (0.26, 0.22, 0.34)),
    },
    "mage": {
        "hand": ((0.0, -0.440, 0.03), (0.24, 0.160, 0.32)),
        "foot": ((0.0, -0.45, 0.022), (0.26, 0.22, 0.33)),
    },
    "explorer": {
        "hand": ((0.0, -0.37, 0.0), (0.21, 0.16, 0.25)),
        "foot": ((0.0, -0.42, 0.03), (0.26, 0.16, 0.34)),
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
    """Add varied hand (glove/gauntlet) and foot (slipper/boot/sabaton) overlays from the item's `visual_shape` & RGB pair.

    `overlay(pos, scale, rgb, parent=None, rot=(0, 0, 0))` is the rig's own overlay factory (it tracks the entity for
    cleanup). Caster slippers can sport pointed upturned tips, leather boots tall cuffs or toe-caps, fighter sabatons
    pointed armored toes, and gloves/gauntlets flared cuffs or knuckle studs.
    """
    boxes = HAND_FOOT_BOXES[rig]

    def _emit(pos, sc, rgb, piv, rot=(0.0, 0.0, 0.0)) -> None:
        if rot == (0.0, 0.0, 0.0):
            overlay(pos, sc, rgb, piv)
        else:
            try:
                overlay(pos, sc, rgb, piv, rot)
            except TypeError:
                overlay(pos, sc, rgb, piv)

    for item, pivots, key, is_foot in ((eq_hands, arm_pivots, "hand", False), (eq_feet, leg_pivots, "foot", True)):
        if item is None:
            continue
        rgb, _, acc, style, shape, _ = resolve_armor_visual_spec(item, "tunic")
        acc_hi = _hi(acc, 1.12)
        (px, py, pz), (sx, sy, sz) = boxes[key]
        for piv in pivots:
            if is_foot:
                # Boot body starts 0.032u above the ground (clear of baked merc boots at +0.02); sole sits flush at ground
                _emit((px, py + 0.016, pz), (sx, sy - 0.032, sz), rgb, piv)
                _emit((px, py - sy / 2.0 + 0.018, pz), (sx + 0.04, 0.036, sz + 0.04), _dim(acc, 0.72), piv)
            else:
                _emit((px, py, pz), (sx, sy, sz), rgb, piv)

            if style == "robe":
                top = py + sy / 2.0 - 0.005
                _emit((px, top, pz), (sx + 0.03, 0.04, sz + 0.03), acc, piv)  # cuff / ankle band
                if is_foot:
                    if shape in POINTED_SHOE_SHAPES:
                        # Pointed elfin/wizard toe + upturned accent curl (strictly above sole top +0.04)
                        toe_y = py - sy / 2.0 + 0.082
                        _emit((px, toe_y, pz + sz / 2.0 + 0.045), (sx * 0.54, 0.056, 0.11), rgb, piv)
                        _emit(
                            (px, toe_y + 0.028, pz + sz / 2.0 + 0.105),
                            (sx * 0.30, 0.044, 0.075),
                            acc_hi,
                            piv,
                            rot=(-24.0, 0.0, 0.0),
                        )
                    elif shape in ("rope_sandals", "star_sandals"):
                        # Instep cross-strap accent band (cleanly proud of leg +Z)
                        _emit((px, py + 0.025, pz + 0.065), (sx + 0.026, 0.034, 0.08), acc_hi, piv)
                elif shape in FLARED_CUFF_GLOVE_SHAPES:
                    # Wide flared bell cuff above the wrist band
                    _emit((px, top + 0.052, pz), (sx + 0.045, 0.032, sz + 0.035), acc_hi, piv)
            elif style == "plate":
                front = pz + sz / 2.0 + 0.01
                if is_foot:
                    if shape in POINTED_SABATON_SHAPES:
                        # Pointed articulated sabaton toe + flared ankle guard
                        toe_y = py - sy / 2.0 + 0.084
                        _emit((px, toe_y, pz + sz / 2.0 + 0.042), (sx * 0.58, 0.062, 0.10), acc, piv)
                        _emit((px, py + sy / 2.0 + 0.006, pz), (sx + 0.035, 0.042, sz + 0.026), acc_hi, piv)
                    else:
                        _emit((px, py + 0.008, front), (sx * 0.55, 0.056, 0.04), acc, piv)  # toe plate
                else:
                    _emit((px, py + 0.01, front), (sx * 0.6, 0.05, 0.04), acc, piv)  # knuckle plate
                    if shape in FLARED_GAUNTLET_SHAPES:
                        _emit((px, py + sy / 2.0 - 0.004, pz), (sx + 0.045, 0.044, sz + 0.035), acc_hi, piv)
            elif is_foot:
                if shape in TALL_BOOT_SHAPES:
                    # Taller turned-down riding/hunter cuff + front buckle
                    _emit((px, py + sy / 2.0 + 0.018, pz), (sx + 0.035, 0.058, sz + 0.026), acc, piv)
                    _emit((px, py + sy / 2.0 + 0.018, pz + sz / 2.0 + 0.026), (0.065, 0.044, 0.036), acc_hi, piv)
                else:
                    _emit((px, py + sy / 2.0 + 0.005, pz), (sx + 0.03, 0.040, sz + 0.03), acc, piv)  # boot cuff
                    if shape in ("studded_boots", "walking_boots"):
                        _emit((px, py - sy / 2.0 + 0.082, pz + sz / 2.0 + 0.012), (sx * 0.58, 0.055, 0.035), acc, piv)
            else:
                _emit((px, py + sy / 2.0 - 0.005, pz), (sx + 0.03, 0.04, sz + 0.03), acc, piv)  # wrist strap
                if shape in STUDDED_GLOVE_SHAPES:
                    _emit((px, py + 0.005, pz + sz / 2.0 + 0.014), (sx * 0.54, 0.042, 0.028), acc_hi, piv)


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
