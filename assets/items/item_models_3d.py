"""Engine-agnostic reusable 3D blocky item & weapon builders shared by in-game rigs and Wiki export.

Every builder emits flat leaf primitives via `emit(pos, scale, rgb, rot=(0, 0, 0), emissive=False, model="cube")`,
guaranteed single-component connected (adjacent boxes overlap/touch within <= 0.015u) and free of same-normal
coplanar faces (>= 0.010u separation across parallel faces, including single-axis rotated segments).

Orientation conventions:
- `orientation="wiki"`: item stands upright along `+Y` (base near `y=0`, tip toward `+Y`, face toward `+Z`).
- `orientation="held"`: weapon extends forward along `+Z` from the hand grip at `(0, 0, 0)` (blade/limb plane in XZ).
"""
from __future__ import annotations

import math
from typing import Any, Callable

RGB = tuple[int, int, int]
PartEmitter = Callable[..., Any]


def _clamp_rgb(rgb: tuple[int, ...] | list[int], fallback: RGB) -> RGB:
    if not rgb or len(rgb) < 3:
        return fallback
    return (max(0, min(255, int(rgb[0]))), max(0, min(255, int(rgb[1]))), max(0, min(255, int(rgb[2]))))


def _scale_rgb(rgb: RGB, factor: float, add: int = 0) -> RGB:
    return (
        max(10, min(255, int(rgb[0] * factor + add))),
        max(10, min(255, int(rgb[1] * factor + add))),
        max(10, min(255, int(rgb[2] * factor + add))),
    )


def _item_rgb(item_obj: Any, attr: str, fallback: RGB) -> RGB:
    val = getattr(item_obj, attr, None)
    if val is None:
        return fallback
    return _clamp_rgb(val, fallback)


def _dagger_palette(item_obj: Any) -> tuple[RGB, RGB, RGB]:
    blade = getattr(item_obj, "blade_rgb", None) or getattr(item_obj, "primary_rgb", None) or (214, 224, 240)
    hilt = getattr(item_obj, "hilt_rgb", None) or getattr(item_obj, "accent_rgb", None) or (118, 92, 54)
    b_rgb = _clamp_rgb(blade, (214, 224, 240))
    h_rgb = _clamp_rgb(hilt, (118, 92, 54))
    hi_rgb = _scale_rgb(b_rgb, 1.14, 12)
    return b_rgb, h_rgb, hi_rgb


def _classify_bow_profile(item_obj: Any) -> str:
    iid = str(getattr(item_obj, "id", "") or getattr(item_obj, "item_id", "") or "").lower()
    name = str(getattr(item_obj, "name", "") or "").lower()
    if "recurve" in iid or "recurve" in name or "composite" in iid or "horse" in name or "steppe" in name:
        return "recurve"
    if "longbow" in iid or "greatbow" in iid or "warbow" in iid or "longbow" in name or "greatbow" in name:
        return "longbow"
    return "shortbow"


def _classify_dagger_profile(item_obj: Any) -> str:
    iid = str(getattr(item_obj, "id", "") or getattr(item_obj, "item_id", "") or "").lower()
    name = str(getattr(item_obj, "name", "") or "").lower()
    shape = str(getattr(item_obj, "visual_shape", "") or "").lower()
    txt = f"{iid} {name} {shape}"
    if "stiletto" in txt or "bodkin" in txt or "needle" in txt or "misericorde" in txt:
        return "stiletto"
    if "rondel" in txt or "parrying" in txt or "main_gauche" in txt:
        return "rondel"
    if "kris" in txt:  # only a dagger named as a kris gets the wavy blade; fangs and the rest are straight
        return "kris"
    return "dirk"


# ---------------------------------------------------------------------------------------------------------------------
# 1. Bows (Shortbow / Recurve / Longbow) — Wiki (+Y upright) and Held (+Z forward)
# ---------------------------------------------------------------------------------------------------------------------

def emit_bow_3d(emit: PartEmitter, item_obj: Any, *, orientation: str = "wiki") -> None:
    """Build a connected, zero-coplanar 3D bow (shortbow, recurve, or longbow)."""
    profile = _classify_bow_profile(item_obj)
    wood = _item_rgb(item_obj, "primary_rgb", (138, 92, 48))
    trim = _item_rgb(item_obj, "accent_rgb", (212, 174, 72))
    grip_c = _scale_rgb(wood, 0.56)
    string_c = (228, 220, 194)
    arrow_wood = (176, 134, 82)
    fletch_c = (232, 74, 62)

    if profile == "longbow":
        h_mid, h_tip, x_bow, x_tip, limb_w = 0.44, 0.88, 0.14, 0.30, 0.082
    elif profile == "recurve":
        h_mid, h_tip, x_bow, x_tip, limb_w = 0.36, 0.72, 0.17, 0.18, 0.088
    else:  # shortbow
        h_mid, h_tip, x_bow, x_tip, limb_w = 0.32, 0.64, 0.13, 0.25, 0.078

    if orientation == "held":
        # Vertical bow held in front of hand (+Z forward, limbs along +-Y, bowstring toward -Z)
        s = 0.82
        emit((0.0, 0.0, 0.12), (0.068, 0.24 * s, 0.080), grip_c)
        emit((0.0, 0.13 * s, 0.12), (0.084, 0.044, 0.094), trim)
        emit((0.0, -0.13 * s, 0.12), (0.084, 0.044, 0.094), trim)
        for sgn in (1.0, -1.0):
            emit((0.0, sgn * h_mid * 0.78 * s, 0.12 - x_bow * 0.45 * s), (0.056, h_mid * 1.05 * s, limb_w * 0.76), wood, rot=(sgn * -18.0, 0.0, 0.0))
            tip_ang = sgn * (-16.0 if profile == "recurve" else -34.0)
            emit((0.0, sgn * (h_mid + h_tip) * 0.50 * s, 0.12 - x_tip * 0.55 * s), (0.042, (h_tip - h_mid) * 1.15 * s, limb_w * 0.60), _scale_rgb(wood, 1.12), rot=(tip_ang, 0.0, 0.0))
            emit((0.0, sgn * h_tip * s, 0.12 - x_tip * 0.72 * s), (0.062, 0.062, 0.066), trim)
        str_z = 0.12 - x_tip * 0.72 * s
        emit((0.0, 0.0, str_z), (0.016, h_tip * 2.0 * s, 0.016), string_c)
        # Nocked arrow resting across the riser
        emit((0.036, 0.03, (0.12 + str_z) * 0.5 + 0.16), (0.022, 0.022, 0.74 * s), arrow_wood)
        emit((0.036, 0.03, (0.12 + str_z) * 0.5 + 0.54 * s), (0.052, 0.038, 0.10), (222, 232, 244))
        return

    # Wiki upright orientation (center at y=1.02, bow curve in XY plane, stepped Z thicknesses so rotated segments never co-plane)
    cy = 1.02
    emit((0.0, cy, 0.0), (0.10, 0.30, 0.112), grip_c)
    emit((0.0, cy + 0.16, 0.0), (0.12, 0.055, 0.132), trim)
    emit((0.0, cy - 0.16, 0.0), (0.12, 0.055, 0.132), trim)
    for sgn in (1.0, -1.0):
        emit((-x_bow * 0.45, cy + sgn * h_mid * 0.78, 0.0), (limb_w, h_mid * 1.05, 0.088), wood, rot=(0.0, 0.0, sgn * -18.0))
        tip_rot = sgn * (-14.0 if profile == "recurve" else -34.0)
        emit((-(x_bow * 0.45 + x_tip) * 0.55, cy + sgn * (h_mid * 0.85 + h_tip * 0.55) * 0.68, 0.0), (limb_w * 0.80, (h_tip - h_mid) * 1.18, 0.064), _scale_rgb(wood, 1.12), rot=(0.0, 0.0, tip_rot))
        emit((-x_tip, cy + sgn * h_tip, 0.0), (0.09, 0.085, 0.098), trim)
    # Taut bowstring spanning tip-to-tip
    emit((-x_tip, cy, 0.0), (0.022, h_tip * 2.0, 0.022), string_c)
    # Nocked arrow resting cleanly against the grip & bowstring
    emit((0.12 - x_tip * 0.35, cy + 0.04, 0.062), (0.92, 0.028, 0.028), arrow_wood)
    emit((0.60 - x_tip * 0.35, cy + 0.04, 0.062), (0.13, 0.068, 0.012), (222, 232, 244))
    emit((-x_tip - 0.02, cy + 0.04, 0.062), (0.12, 0.072, 0.012), fletch_c)


# ---------------------------------------------------------------------------------------------------------------------
# 2. Single & Twin Daggers (Dirk / Stiletto / Rondel / Kris)
# ---------------------------------------------------------------------------------------------------------------------

def _kris_wave(start: float, end: float, amp: float, wide: float, narrow: float, n: int = 10):
    """Yield `(across, along, width, length, angle)` for short segments tracing a smooth tapering kris wave.

    Many short legs, so neighbors differ by only a few degrees and read as one blade. The last item is
    the point: a square turned 45 degrees, as wide as the blade it finishes.
    """
    pts = [(amp * math.sin(3.0 * math.pi * i / n), start + (end - start) * i / n) for i in range(n + 1)]
    for i, ((a0, l0), (a1, l1)) in enumerate(zip(pts, pts[1:])):
        da, dl = a1 - a0, l1 - l0
        width = wide + (narrow - wide) * i / (n - 1)
        yield (a0 + a1) * 0.5, (l0 + l1) * 0.5, width, math.hypot(da, dl) + 0.012, math.degrees(math.atan2(da, dl))
    ang = math.degrees(math.atan2(da, dl))
    side = narrow / math.sqrt(2.0)
    yield a1, l1, side, side, ang + 45.0


def emit_dagger_3d(emit: PartEmitter, item_obj: Any, *, orientation: str = "wiki", twin: bool = False) -> None:
    """Build a connected, zero-coplanar dagger (dirk, stiletto, rondel, or wavy kris)."""
    profile = _classify_dagger_profile(item_obj)
    b_rgb, h_rgb, hi_rgb = _dagger_palette(item_obj)
    grip_c = _scale_rgb(h_rgb, 0.54)
    fuller_c = _scale_rgb(b_rgb, 0.62)

    if orientation == "held":
        emit((0.0, 0.0, 0.05), (0.056, 0.056, 0.22), grip_c)
        emit((0.0, 0.0, -0.08), (0.084, 0.084, 0.068), h_rgb)
        if profile == "rondel":
            emit((0.0, 0.0, 0.18), (0.17, 0.17, 0.048), h_rgb, rot=(0.0, 0.0, 45.0))
            emit((0.0, 0.0, 0.48), (0.058, 0.058, 0.54), b_rgb, rot=(0.0, 0.0, 45.0))
            emit((0.0, 0.0, 0.78), (0.036, 0.036, 0.14), hi_rgb, rot=(0.0, 0.0, 45.0))
        elif profile == "stiletto":
            emit((0.0, 0.0, 0.18), (0.20, 0.068, 0.048), h_rgb)
            emit((0.0, 0.0, 0.50), (0.046, 0.046, 0.62), b_rgb, rot=(0.0, 0.0, 45.0))
            emit((0.0, 0.0, 0.84), (0.028, 0.028, 0.14), hi_rgb, rot=(0.0, 0.0, 45.0))
        elif profile == "kris":
            emit((0.0, 0.0, 0.18), (0.22, 0.078, 0.060), h_rgb)
            for i, (x, z, w, length, ang) in enumerate(_kris_wave(0.21, 0.80, 0.022, 0.082, 0.050)):
                emit((x, 0.0, z), (w, 0.040 if i % 2 else 0.032, length), b_rgb, rot=(0.0, ang, 0.0))
        else:  # dirk
            emit((0.0, 0.0, 0.18), (0.24, 0.074, 0.055), h_rgb)
            emit((-0.11, 0.0, 0.21), (0.075, 0.052, 0.050), h_rgb, rot=(0.0, -24.0, 0.0))
            emit((0.11, 0.0, 0.21), (0.075, 0.052, 0.050), h_rgb, rot=(0.0, 24.0, 0.0))
            emit((0.0, 0.0, 0.44), (0.088, 0.036, 0.48), b_rgb)
            emit((0.0, 0.0, 0.41), (0.032, 0.052, 0.36), fuller_c)
            emit((0.0, 0.0, 0.68), (0.062, 0.022, 0.062), hi_rgb, rot=(0.0, 45.0, 0.0))  # point, as wide as the blade
        return

    def _emit_one(ox: float, oz: float, rz: float) -> None:
        # Build upright along +Y; when twin=True, offset cleanly in Z so crossed blades never co-plane!
        # `rz` leans the whole dagger about its guard (ox, 0.50): every part's center has to swing onto the
        # leaning axis as well as rotate, or the blade breaks into a staircase of separate segments.
        sin_z, cos_z = math.sin(math.radians(rz)), math.cos(math.radians(rz))
        # The wiki viewer applies yaw after roll, so a 45-degree diamond section would swing a leaning
        # blade off its axis: only upright daggers get it.
        yaw = 0.0 if rz else 45.0

        def _part(x: float, y: float, sc: tuple[float, float, float], rgb: RGB, *, ry: float = 0.0, bend: float = 0.0) -> None:
            dy = y - 0.50
            pos = (ox + x * cos_z + dy * sin_z, 0.50 + dy * cos_z - x * sin_z, oz)
            emit(pos, sc, rgb, rot=(0.0, ry, rz + bend))

        _part(0.0, 0.10, (0.14, 0.11, 0.14), h_rgb)
        _part(0.0, 0.30, (0.095, 0.34, 0.095), grip_c)
        if profile == "rondel":
            _part(0.0, 0.50, (0.26, 0.07, 0.26), h_rgb, ry=yaw)
            _part(0.0, 0.96, (0.095, 0.88, 0.095), b_rgb, ry=yaw)
            _part(0.0, 1.46, (0.056, 0.22, 0.056), hi_rgb, ry=yaw)
        elif profile == "stiletto":
            _part(0.0, 0.50, (0.34, 0.075, 0.11), h_rgb)
            _part(0.0, 1.02, (0.078, 1.00, 0.078), b_rgb, ry=yaw)
            _part(0.0, 1.56, (0.046, 0.20, 0.046), hi_rgb, ry=yaw)
        elif profile == "kris":
            _part(0.0, 0.50, (0.38, 0.09, 0.12), h_rgb)
            for i, (x, y, w, length, ang) in enumerate(_kris_wave(0.52, 1.46, 0.034, 0.15, 0.090)):
                _part(x, y, (w, length, 0.076 if i % 2 else 0.064), b_rgb, bend=ang)
        else:  # dirk
            _part(0.0, 0.50, (0.42, 0.09, 0.12), h_rgb)
            _part(0.0, 0.96, (0.16, 0.86, 0.068), b_rgb)
            _part(0.0, 0.94, (0.064, 0.70, 0.088), fuller_c)
            _part(0.0, 1.39, (0.113, 0.113, 0.048), hi_rgb, bend=45.0)  # point, as wide as the blade

    if twin:
        # Paired crossed daggers connected at their guards with stepped Z separation (>= 0.14u)
        _emit_one(-0.18, -0.07, 16.0)
        _emit_one(0.18, 0.07, -16.0)
        emit((0.0, 0.50, 0.0), (0.44, 0.07, 0.16), h_rgb)
    else:
        _emit_one(0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------------------------------------------------
# 3. Arcane Focuses (Wand / Distaff / Divining Rod / Blasting Rod / Staff)
# ---------------------------------------------------------------------------------------------------------------------

def emit_arcane_focus_3d(
    emit: PartEmitter,
    item_obj: Any,
    *,
    orientation: str = "wiki",
    crystal_rgb: RGB = (146, 224, 255),
    core_rgb: RGB = (242, 250, 255),
) -> float:
    """Build a connected, zero-coplanar arcane focus branched by `base_weapon`. Returns tip coordinate along primary axis."""
    base_w = str(getattr(item_obj, "base_weapon", "") or "Staff").lower()
    shaft_c = _item_rgb(item_obj, "primary_rgb", (92, 60, 38))
    accent_c = _item_rgb(item_obj, "accent_rgb", (224, 184, 68))
    metal_dk = _scale_rgb(accent_c, 0.70)

    def _p(x: float, ax: float, z: float, sx: float, sax: float, sz: float, rgb: RGB, *, rot=(0.0, 0.0, 0.0), emissive: bool = False, model: str = "cube") -> None:
        if orientation == "held":
            emit((x, z, ax), (sx, sz, sax), rgb, rot=(rot[0], rot[2], rot[1]), emissive=emissive, model=model)
        else:
            emit((x, ax, z), (sx, sax, sz), rgb, rot=rot, emissive=emissive, model=model)

    if "wand" in base_w:
        # Compact tapered casting baton + filigree collar + glowing tip prism
        _p(0.0, 0.14, 0.0, 0.088, 0.34, 0.088, accent_c)
        _p(0.0, 0.54, 0.0, 0.068, 0.54, 0.068, shaft_c)
        _p(0.0, 0.84, 0.0, 0.105, 0.07, 0.105, accent_c)
        _p(0.0, 0.96, 0.0, 0.11, 0.14, 0.11, crystal_rgb, rot=(0.0, 45.0, 0.0), emissive=True)
        return 0.96

    if "distaff" in base_w:
        # Cleft lantern-cage roving head + hanging spindle whorl
        _p(0.0, 0.56, 0.0, 0.080, 1.32, 0.080, shaft_c)
        _p(0.0, 0.16, 0.0, 0.102, 0.32, 0.102, accent_c)
        _p(0.0, 1.24, 0.0, 0.16, 0.08, 0.16, accent_c)
        for sx_c in (-0.11, 0.11):
            _p(sx_c, 1.44, 0.0, 0.044, 0.38, 0.056, metal_dk)
        _p(0.0, 1.62, 0.0, 0.26, 0.07, 0.09, accent_c)
        _p(0.0, 1.44, 0.0, 0.13, 0.22, 0.13, crystal_rgb, rot=(0.0, 45.0, 0.0), emissive=True)
        return 1.44

    if "divining" in base_w:
        # Y-forked dowsing branches + suspended lodestone plumb
        _p(0.0, 0.36, 0.0, 0.084, 0.82, 0.084, shaft_c)
        _p(0.0, 0.10, 0.0, 0.106, 0.26, 0.106, accent_c)
        _p(0.0, 0.78, 0.0, 0.13, 0.10, 0.13, accent_c)
        for sgn in (-1.0, 1.0):
            _p(sgn * 0.14, 1.08, 0.0, 0.060, 0.58, 0.068, shaft_c, rot=(0.0, 0.0, sgn * -24.0))
            _p(sgn * 0.25, 1.34, 0.0, 0.092, 0.092, 0.092, accent_c)
        _p(0.0, 1.34, 0.0, 0.44, 0.036, 0.036, metal_dk)
        _p(0.0, 1.18, 0.0, 0.13, 0.24, 0.13, crystal_rgb, rot=(0.0, 45.0, 0.0), emissive=True)
        return 1.18

    if "blasting" in base_w:
        # Banded artillery conduit barrel + vented muzzle rings & twin discharge prongs
        _p(0.0, 0.46, 0.0, 0.102, 1.06, 0.102, metal_dk)
        _p(0.0, 0.12, 0.0, 0.126, 0.32, 0.126, shaft_c)
        for ry in (0.44, 0.72, 0.96):
            _p(0.0, ry, 0.0, 0.148, 0.07, 0.148, accent_c)
        for sgn in (-1.0, 1.0):
            _p(sgn * 0.09, 1.14, 0.0, 0.042, 0.32, 0.054, accent_c)
        _p(0.0, 1.12, 0.0, 0.11, 0.18, 0.11, crystal_rgb, emissive=True)
        _p(0.0, 1.24, 0.0, 0.07, 0.09, 0.07, core_rgb, emissive=True)
        return 1.16

    # Default: full wizard Staff
    _p(0.0, 0.76, 0.0, 0.086, 1.64, 0.086, shaft_c)
    _p(0.0, 0.28, 0.0, 0.106, 0.34, 0.106, accent_c)
    _p(0.0, -0.06, 0.0, 0.11, 0.11, 0.11, accent_c)
    _p(0.0, 1.56, 0.0, 0.17, 0.14, 0.17, accent_c)
    for sgn in (-1.0, 1.0):
        _p(sgn * 0.11, 1.72, 0.0, 0.048, 0.26, 0.056, accent_c)
    _p(0.0, 1.76, 0.0, 0.17, 0.19, 0.17, crystal_rgb, rot=(0.0, 45.0, 0.0), emissive=True)
    return 1.76


# ---------------------------------------------------------------------------------------------------------------------
# 4. Profession Tools (Pickaxe / Fishing Rod / Sickle) — Tiered & Zero-Coplanar
# ---------------------------------------------------------------------------------------------------------------------

def emit_profession_tool_3d(emit: PartEmitter, item_obj: Any, *, orientation: str = "wiki") -> None:
    """Build a tier-colored, zero-coplanar Pickaxe, Fishing Rod, or Sickle."""
    iid = str(getattr(item_obj, "id", "") or getattr(item_obj, "item_id", "") or "").lower()
    sub = str(getattr(item_obj, "subtype", "") or "").lower()
    tier = int(getattr(item_obj, "tool_tier", 1) or 1)
    p_rgb = _item_rgb(item_obj, "primary_rgb", (142, 152, 168))
    a_rgb = _item_rgb(item_obj, "accent_rgb", (128, 86, 46))
    p_hi = _scale_rgb(p_rgb, 1.16, 10)
    wood_dk = _scale_rgb(a_rgb, 0.72)

    if "pickaxe" in iid or "pickaxe" in sub:
        # Upright (+Y handle, +-X curved pickaxe head with stepped Z thicknesses!)
        emit((0.0, 0.62, 0.0), (0.095, 1.30, 0.095), a_rgb)
        emit((0.0, 0.18, 0.0), (0.118, 0.34, 0.118), wood_dk)
        emit((0.0, 1.24, 0.0), (0.18, 0.18, 0.16), p_rgb)
        for sgn in (-1.0, 1.0):
            emit((sgn * 0.26, 1.22, 0.0), (0.40, 0.12, 0.112), p_rgb, rot=(0.0, 0.0, sgn * 14.0))
            emit((sgn * 0.48, 1.15, 0.0), (0.20, 0.09, 0.084), p_hi, rot=(0.0, 0.0, sgn * 28.0))
        if tier >= 3:
            emit((0.0, 1.38, 0.0), (0.12, 0.10, 0.12), a_rgb)
        if tier >= 4:
            emit((0.0, 0.0, 0.0), (0.14, 0.12, 0.14), p_hi, emissive=True)
    elif "rod" in iid or "rod" in sub:
        # Tapered fishing pole with brass reel, stepped ferrules, and hanging bobber line
        emit((0.0, 0.20, 0.0), (0.10, 0.42, 0.10), wood_dk)
        emit((0.0, 0.44, 0.0), (0.126, 0.07, 0.126), a_rgb)
        emit((0.11, 0.32, 0.0), (0.14, 0.13, 0.124), a_rgb)
        emit((0.02, 0.76, 0.0), (0.074, 0.64, 0.074), p_rgb, rot=(0.0, 0.0, 5.0))
        emit((0.08, 1.32, 0.0), (0.050, 0.56, 0.050), p_hi, rot=(0.0, 0.0, 11.0))
        emit((0.15, 1.62, 0.0), (0.072, 0.06, 0.072), a_rgb)
        emit((0.15, 1.34, 0.0), (0.018, 0.56, 0.018), (228, 232, 240))
        emit((0.15, 1.04, 0.0), (0.11, 0.12, 0.11), (228, 56, 48))
        emit((0.15, 0.96, 0.0), (0.086, 0.07, 0.086), (242, 244, 248))
    else:
        # Crescent herbalist sickle with stepped Z spine & curved blade
        emit((0.0, 0.24, 0.0), (0.095, 0.50, 0.095), a_rgb)
        emit((0.0, 0.50, 0.0), (0.13, 0.08, 0.13), wood_dk)
        emit((0.06, 0.76, 0.0), (0.12, 0.48, 0.074), p_rgb, rot=(0.0, 0.0, 14.0))
        emit((0.24, 0.99, 0.0), (0.42, 0.13, 0.054), p_hi, rot=(0.0, 0.0, 26.0))
        emit((0.46, 0.91, 0.0), (0.24, 0.095, 0.074), p_rgb, rot=(0.0, 0.0, 62.0))


# ---------------------------------------------------------------------------------------------------------------------
# 5. Trinkets (17 Dedicated Shapes) & Gems (4 Cuts)
# ---------------------------------------------------------------------------------------------------------------------

def emit_trinket_3d(emit: PartEmitter, item_obj: Any) -> bool:
    """Build a dedicated connected 3D model for fallback trinkets. Returns True if handled."""
    iid = str(getattr(item_obj, "id", "") or "").lower()
    shape = str(getattr(item_obj, "visual_shape", "") or "").lower()
    p_rgb = _item_rgb(item_obj, "primary_rgb", (212, 174, 72))
    a_rgb = _item_rgb(item_obj, "accent_rgb", (142, 168, 212))
    p_dk = _scale_rgb(p_rgb, 0.72)
    key = f"{iid} {shape}"

    if "hourglass" in key:
        emit((0.0, 0.14, 0.0), (0.56, 0.10, 0.56), p_rgb)
        emit((0.0, 1.24, 0.0), (0.56, 0.10, 0.56), p_rgb)
        for sx in (-0.21, 0.21):
            for sz in (-0.21, 0.21):
                emit((sx, 0.69, sz), (0.065, 1.06, 0.065), p_dk)
        emit((0.0, 0.42, 0.0), (0.34, 0.44, 0.34), (218, 232, 244))
        emit((0.0, 0.96, 0.0), (0.34, 0.44, 0.34), (218, 232, 244))
        emit((0.0, 0.34, 0.0), (0.24, 0.24, 0.24), a_rgb, emissive=True)
        emit((0.0, 0.69, 0.0), (0.10, 0.36, 0.10), a_rgb, emissive=True)
        return True
    if "pomander" in key:
        emit((0.0, 0.70, 0.0), (0.62, 0.62, 0.62), p_rgb, model="sphere")
        emit((0.0, 0.70, 0.0), (0.68, 0.08, 0.68), p_dk)
        emit((0.0, 0.70, 0.0), (0.08, 0.68, 0.71), a_rgb)
        emit((0.0, 1.08, 0.0), (0.16, 0.18, 0.10), p_rgb)
        emit((0.0, 0.34, 0.0), (0.14, 0.14, 0.14), a_rgb)
        return True
    if "rabbits_foot" in key or "rabbit" in key:
        emit((0.0, 0.96, 0.0), (0.30, 0.20, 0.30), a_rgb)
        emit((0.0, 0.64, 0.0), (0.26, 0.52, 0.24), p_rgb)
        emit((0.0, 0.32, 0.06), (0.28, 0.22, 0.34), _scale_rgb(p_rgb, 0.90))
        emit((0.0, 0.26, 0.24), (0.20, 0.12, 0.12), _scale_rgb(p_rgb, 0.78))
        emit((0.0, 1.12, 0.0), (0.12, 0.16, 0.08), a_rgb)
        return True
    if "knot_cord" in key or "cord" in key:
        for i in range(4):
            ang = i * 45.0
            emit((0.0, 0.68, 0.0), (0.52, 0.12, 0.12 + (i % 2) * 0.04), p_rgb if i % 2 == 0 else a_rgb, rot=(0.0, 0.0, ang))
        emit((0.0, 0.26, 0.0), (0.12, 0.38, 0.12), p_dk)
        return True
    if "wood_tally" in key or "tally" in key:
        emit((0.0, 0.72, 0.0), (0.28, 1.16, 0.10), p_rgb)
        for ny in (0.34, 0.54, 0.74, 0.94, 1.10):
            emit((0.0, ny, 0.0), (0.32, 0.045, 0.125), a_rgb)
        return True
    if "lodestone" in key:
        emit((0.0, 0.68, 0.0), (0.54, 0.62, 0.42), p_rgb, rot=(12.0, 22.0, -8.0))
        emit((0.18, 0.76, 0.10), (0.32, 0.36, 0.28), p_dk, rot=(-16.0, 35.0, 14.0))
        emit((-0.14, 0.86, 0.14), (0.16, 0.16, 0.16), a_rgb, emissive=True)
        emit((0.10, 0.44, -0.10), (0.22, 0.22, 0.20), p_dk, rot=(10.0, -18.0, 6.0))
        emit((0.0, 1.04, 0.0), (0.14, 0.16, 0.10), a_rgb)
        return True
    if "bowl_shard" in key or "shard" in key:
        emit((0.0, 0.64, 0.0), (0.62, 0.54, 0.12), p_rgb, rot=(0.0, 0.0, 16.0))
        emit((0.16, 0.88, 0.0), (0.32, 0.30, 0.092), a_rgb, rot=(0.0, 0.0, -18.0))
        emit((-0.14, 0.44, 0.0), (0.26, 0.22, 0.092), p_dk, rot=(0.0, 0.0, 28.0))
        emit((0.0, 0.64, 0.08), (0.28, 0.08, 0.04), a_rgb, rot=(0.0, 0.0, 16.0))
        emit((0.0, 0.52, 0.08), (0.22, 0.06, 0.04), p_dk, rot=(0.0, 0.0, 16.0))
        return True
    if "wolf_tooth" in key or "tooth" in key or "fang" in key:
        emit((0.0, 1.04, 0.0), (0.24, 0.22, 0.24), a_rgb)
        emit((0.0, 1.18, 0.0), (0.12, 0.14, 0.08), p_dk)
        emit((0.0, 0.72, 0.0), (0.20, 0.48, 0.18), p_rgb)
        emit((0.04, 0.38, 0.0), (0.14, 0.32, 0.14), _scale_rgb(p_rgb, 1.06), rot=(0.0, 0.0, -16.0))
        emit((0.09, 0.22, 0.0), (0.08, 0.14, 0.08), (244, 240, 228), rot=(0.0, 0.0, -24.0))
        return True
    if "relic_pouch" in key or "wax_seal" in key or "last_light" in key or "pouch" in key:
        emit((0.0, 0.56, 0.0), (0.58, 0.62, 0.38), p_rgb)
        emit((0.0, 0.90, 0.0), (0.36, 0.12, 0.28), a_rgb)
        emit((0.0, 1.02, 0.0), (0.44, 0.16, 0.32), p_dk)
        emit((0.0, 0.56, 0.22), (0.22, 0.22, 0.08), a_rgb, rot=(0.0, 0.0, 45.0))
        emit((0.0, 1.14, 0.0), (0.14, 0.14, 0.08), a_rgb)
        return True
    if "memento_signet" in key or "signet" in key or "gimmel" in key:
        emit((0.0, 0.62, 0.0), (0.52, 0.52, 0.16), p_rgb)
        emit((0.0, 0.62, 0.0), (0.34, 0.34, 0.19), (26, 28, 36))
        emit((0.0, 0.90, 0.0), (0.28, 0.16, 0.24), a_rgb)
        emit((0.0, 0.96, 0.0), (0.14, 0.08, 0.14), p_dk)
        emit((0.18, 0.56, 0.06), (0.46, 0.46, 0.11), a_rgb, rot=(0.0, 24.0, 0.0))
        return True
    if "scroll_charm" in key or "abracadabra" in key or "parchment" in key:
        emit((0.0, 0.72, 0.0), (0.62, 0.62, 0.10), p_rgb, rot=(0.0, 0.0, 45.0))
        emit((0.0, 0.72, 0.06), (0.32, 0.32, 0.06), a_rgb, rot=(0.0, 0.0, 45.0))
        emit((0.0, 0.72, -0.06), (0.32, 0.32, 0.06), p_dk, rot=(0.0, 0.0, 45.0))
        emit((0.0, 0.72, 0.10), (0.14, 0.14, 0.04), (242, 232, 198), rot=(0.0, 0.0, 45.0))
        emit((0.0, 1.12, 0.0), (0.14, 0.16, 0.08), p_dk)
        return True
    if "hag_stone" in key:
        emit((0.0, 0.66, 0.0), (0.64, 0.58, 0.24), p_rgb)
        emit((0.0, 0.66, 0.0), (0.24, 0.24, 0.28), (24, 28, 34))
        emit((0.0, 0.94, 0.0), (0.24, 0.10, 0.28), p_dk)
        emit((0.0, 1.04, 0.0), (0.14, 0.18, 0.10), a_rgb)
        emit((0.0, 0.36, 0.0), (0.38, 0.10, 0.20), p_dk)
        return True
    if "nazar" in key:
        emit((0.0, 0.70, 0.0), (0.64, 0.64, 0.14), (34, 86, 198))
        emit((0.0, 0.70, 0.0), (0.44, 0.44, 0.18), (242, 246, 252))
        emit((0.0, 0.70, 0.0), (0.26, 0.26, 0.22), (82, 186, 238))
        emit((0.0, 0.70, 0.0), (0.12, 0.12, 0.26), (18, 22, 34))
        emit((0.0, 1.06, 0.0), (0.16, 0.16, 0.10), a_rgb)
        return True
    if "bulla" in key:
        emit((0.0, 0.66, 0.0), (0.62, 0.62, 0.24), p_rgb, model="sphere")
        emit((0.0, 0.66, 0.0), (0.68, 0.10, 0.28), p_dk)
        emit((0.0, 1.02, 0.0), (0.24, 0.18, 0.18), a_rgb)
        emit((0.0, 0.66, 0.14), (0.22, 0.22, 0.06), a_rgb, rot=(0.0, 0.0, 45.0))
        emit((0.0, 1.14, 0.0), (0.14, 0.12, 0.10), p_dk)
        return True
    if "scarab" in key:
        emit((0.0, 0.68, 0.0), (0.48, 0.66, 0.24), p_rgb)
        emit((0.0, 0.68, 0.10), (0.06, 0.60, 0.10), p_dk)
        emit((0.0, 1.04, 0.0), (0.34, 0.18, 0.20), a_rgb)
        for sgn in (-1.0, 1.0):
            emit((sgn * 0.28, 0.76, 0.0), (0.14, 0.10, 0.12), a_rgb)
            emit((sgn * 0.28, 0.56, 0.0), (0.14, 0.10, 0.12), a_rgb)
        return True
    if "astrolabe" in key:
        emit((0.0, 0.72, 0.0), (0.72, 0.72, 0.10), p_rgb)
        emit((0.0, 0.72, 0.0), (0.50, 0.50, 0.13), (28, 34, 48))
        emit((0.0, 0.72, 0.0), (0.66, 0.09, 0.16), a_rgb, rot=(0.0, 0.0, 32.0))
        emit((0.0, 0.72, 0.0), (0.16, 0.16, 0.20), a_rgb, rot=(0.0, 0.0, 45.0))
        emit((0.0, 1.14, 0.0), (0.16, 0.18, 0.10), p_dk)
        return True
    return False


def emit_gem_3d(emit: PartEmitter, item_obj: Any) -> None:
    """Build a faceted gemstone in 4 distinct cuts (cabochon, step_emerald, brilliant, wyrd_cluster)."""
    iid = str(getattr(item_obj, "id", "") or "").lower()
    p_rgb = _item_rgb(item_obj, "primary_rgb", (112, 214, 248))
    p_hi = _scale_rgb(p_rgb, 1.24, 18)
    p_dk = _scale_rgb(p_rgb, 0.70)

    if "wyrd" in iid or "cluster" in iid or "shard" in iid:
        emit((0.0, 0.64, 0.0), (0.28, 0.72, 0.28), p_rgb, rot=(0.0, 45.0, 0.0), emissive=True)
        emit((-0.20, 0.52, 0.06), (0.20, 0.50, 0.20), p_dk, rot=(8.0, 20.0, 22.0))
        emit((0.20, 0.50, -0.06), (0.20, 0.46, 0.20), p_hi, rot=(-8.0, -25.0, -24.0), emissive=True)
    elif "emerald" in iid or "jade" in iid or "tourmaline" in iid:
        # Step-cut rectangular emerald
        emit((0.0, 0.66, 0.0), (0.48, 0.66, 0.30), p_rgb)
        emit((0.0, 0.66, 0.0), (0.36, 0.52, 0.38), p_hi, emissive=True)
        emit((0.0, 0.66, 0.0), (0.54, 0.54, 0.20), p_dk)
    elif "pearl" in iid or "opal" in iid or "amber" in iid or "moonstone" in iid:
        # Smooth cabochon dome on filigree bezel
        emit((0.0, 0.46, 0.0), (0.58, 0.16, 0.58), p_dk)
        emit((0.0, 0.66, 0.0), (0.50, 0.44, 0.50), p_rgb, model="sphere")
        emit((-0.10, 0.76, 0.16), (0.14, 0.14, 0.14), p_hi, emissive=True, model="sphere")
    else:
        # Classic brilliant-cut diamond/ruby/sapphire
        emit((0.0, 0.76, 0.0), (0.52, 0.26, 0.52), p_hi, rot=(0.0, 45.0, 0.0), emissive=True)
        emit((0.0, 0.52, 0.0), (0.40, 0.34, 0.40), p_rgb, rot=(0.0, 45.0, 0.0))
        emit((0.0, 0.30, 0.0), (0.22, 0.22, 0.22), p_dk, rot=(0.0, 45.0, 0.0))


# ---------------------------------------------------------------------------------------------------------------------
# 6. Flattened Familiar PetRig Builder for Wiki 3D Export
# ---------------------------------------------------------------------------------------------------------------------

def emit_familiar_for_wiki(item_obj: Any, emit: PartEmitter) -> bool:
    """Flatten `build_pet_rig(spec, ..., batch=False)` into root-space leaf boxes on a thematic pedestal base."""
    import numpy as np
    from assets.items.pet_catalog import PET_SPECS
    from assets.pets.visuals import build_pet_rig
    from core.ursina_headless_shim import _ShimEntity

    iid = str(getattr(item_obj, "id", "") or "")
    spec = next((s for s in PET_SPECS if s.item_id == iid), None)
    if spec is None:
        return False

    # Build the actual in-game PetRig into a headless shim root
    root_shim = _ShimEntity(name="pet_wiki_root")
    rig = build_pet_rig(spec, root_shim, scale=1.45, batch=False)

    # Walk the entity hierarchy and flatten every cube into root-space leaf boxes
    def _rot_yxz(rx_d: float, ry_d: float, rz_d: float) -> np.ndarray:
        rx, ry, rz = math.radians(rx_d), math.radians(ry_d), math.radians(-rz_d)
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        Rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float64)
        Ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
        Rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        return Ry @ Rx @ Rz

    # Thematic low pedestal base so ground & hovering pets sit solidly connected at y=0
    p_rgb = _item_rgb(item_obj, "primary_rgb", (142, 112, 72))
    a_rgb = _item_rgb(item_obj, "accent_rgb", (214, 182, 82))
    is_hover = spec.visual_shape in ("pet_dragon", "pet_whelp", "pet_owlet", "pet_wyrdling")
    lift_y = 0.56 if is_hover else 0.14

    emit((0.0, 0.06, 0.0), (0.86, 0.12, 0.86), _scale_rgb(p_rgb, 0.72))
    emit((0.0, 0.13, 0.0), (0.72, 0.06, 0.72), a_rgb)
    if is_hover:
        # Subtle translucent arcane perch pillar connecting floating familiar to its scale/plinth base
        emit((0.0, 0.34, 0.0), (0.14, 0.42, 0.14), a_rgb, emissive=True)

    def _walk(ent: Any, pmat: np.ndarray, acc_rot: tuple[float, float, float]) -> None:
        if not getattr(ent, "enabled", True):
            return
        p = getattr(ent, "position", (0.0, 0.0, 0.0))
        r = getattr(ent, "rotation", (0.0, 0.0, 0.0))
        s = getattr(ent, "scale", (1.0, 1.0, 1.0))
        lp = (float(p[0]), float(p[1]), float(p[2]))
        lr = (float(r[0]), float(r[1]), float(r[2]))
        ls = (float(s[0]), float(s[1]), float(s[2]))
        M_loc = np.eye(4, dtype=np.float64)
        M_loc[:3, :3] = _rot_yxz(lr[0], lr[1], lr[2]) @ np.diag(ls)
        M_loc[:3, 3] = lp
        M = pmat @ M_loc
        cur_rot = (acc_rot[0] + lr[0], acc_rot[1] + lr[1], acc_rot[2] + lr[2])

        if getattr(ent, "model", None) == "cube" and getattr(ent, "color", None) is not None:
            col = ent.color
            rgb = (
                max(0, min(255, int(round(float(col[0]) * 255)))),
                max(0, min(255, int(round(float(col[1]) * 255)))),
                max(0, min(255, int(round(float(col[2]) * 255)))),
            )
            sx = float(np.linalg.norm(M[:3, 0]))
            sy = float(np.linalg.norm(M[:3, 1]))
            sz = float(np.linalg.norm(M[:3, 2]))
            pos = (float(M[0, 3]), float(M[1, 3]) + lift_y, float(M[2, 3]))
            emit(pos, (sx, sy, sz), rgb, rot=cur_rot, emissive=bool(getattr(ent, "unlit", False)))

        for ch in getattr(ent, "children", []):
            _walk(ch, M, cur_rot)

    _walk(rig.root, np.eye(4, dtype=np.float64), (0.0, 0.0, 0.0))

    # For comet_wyrdling, connect the 3 orbiting stones to the core via 3 glowing arcane tether arcs
    if spec.visual_shape == "pet_wyrdling":
        sc = 1.45
        for i in range(3):
            a = math.tau * i / 3.0
            tx = math.cos(a) * 0.27 * sc
            ty = (i - 1) * 0.06 * sc + lift_y
            tz = math.sin(a) * 0.27 * sc
            emit((tx * 0.5, (lift_y + ty) * 0.5, tz * 0.5), (0.045, 0.045, 0.30 * sc), (112, 238, 168), rot=(0.0, -math.degrees(a) + 90.0, 0.0), emissive=True)

    return True
