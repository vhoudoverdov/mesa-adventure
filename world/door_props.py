"""Shared zero-Z-fighting 3D planked door builder for exterior and interior buildings.

Applies the `texture-surfaces` recipe (recessed dark shadow-seam backing, vertical
multi-tone oak/cypress staves with subtle depth relief, proud horizontal timber
battens, wrought-iron strap hinges with knuckles/rivets, and brass latch hardware)
across strictly ordered outward normal (`N`) tiers (`abs(face1 - face2) >= 0.012u`).
"""
from __future__ import annotations

from typing import Any, Callable


DoorBoxEmitter = Callable[[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int]], Any]


def emit_planked_door(
    add_box: DoorBoxEmitter,
    *,
    axis: str,
    u_c: float,
    y_c: float,
    n_ref: float,
    out_s: float,
    door_w: float,
    door_h: float,
    wood_rgb: tuple[int, int, int] = (94, 58, 34),
    batten_rgb: tuple[int, int, int] = (64, 40, 24),
    backing_rgb: tuple[int, int, int] = (38, 24, 15),
    iron_rgb: tuple[int, int, int] = (44, 46, 54),
    hardware_rgb: tuple[int, int, int] = (216, 176, 72),
    double_door: bool = False,
    hinge_side: float = -1.0,
    include_backing: bool = False,
    backing_depth: float = 0.08,
    include_battens: bool = True,
    include_hinges: bool = True,
    include_handle: bool = True,
    center_astragal_rgb: tuple[int, int, int] | None = None,
    seed_tag: int = 0,
) -> None:
    """Emit a textured vertical-plank wooden door on a `±Z` (`axis='z'`) or `±X` (`axis='x'`) wall.

    `n_ref` is the front face of the doorframe/backing slab; all proud staves, battens,
    strap hinges, and handles step outward in `out_s` (`+1.0` or `-1.0`) with `>= 0.012u`
    separation on all 6 faces.
    """
    def _dbox(du: float, dy: float, d0: float, d1: float, su: float, sy: float, rgb: tuple[int, int, int]) -> None:
        dn_c = 0.5 * (d0 + d1)
        sn = d1 - d0
        if axis == "z":
            add_box((u_c + du, y_c + dy, n_ref + out_s * dn_c), (su, sy, sn), rgb)
        else:
            add_box((n_ref + out_s * dn_c, y_c + dy, u_c + du), (sn, sy, su), rgb)

    def _shift(rgb: tuple[int, int, int], delta: int) -> tuple[int, int, int]:
        return (
            max(16, min(246, rgb[0] + delta)),
            max(16, min(246, rgb[1] + int(round(delta * 0.88)))),
            max(16, min(246, rgb[2] + int(round(delta * 0.76)))),
        )

    shades = (
        wood_rgb,
        _shift(wood_rgb, 13),
        _shift(wood_rgb, -12),
        _shift(wood_rgb, 6),
    )

    if include_backing:
        # Dark recessed shadow-groove backing plate strictly behind n_ref (slightly larger in U/Y so edges never co-plane)
        _dbox(0.0, 0.0, -backing_depth, 0.0, door_w + 0.036, door_h + 0.036, backing_rgb)

    plank_h = max(0.20, door_h - 0.032)
    gap_u = 0.018

    def _emit_leaf(u_left: float, u_right: float, n_staves: int, leaf_seed: int) -> None:
        span = u_right - u_left
        pitch = span / float(n_staves)
        stave_w = max(0.055, pitch - gap_u)
        prev_sh = -1
        for i in range(n_staves):
            du = u_left + (i + 0.5) * pitch
            sh_i = (seed_tag * 11 + leaf_seed * 7 + i * 5) % 4
            if i > 0 and sh_i == prev_sh:
                sh_i = (sh_i + 1 + ((i + leaf_seed) % 2)) % 4
            prev_sh = sh_i
            proud = ((seed_tag * 3 + leaf_seed * 5 + i * 7) % 3 == 1)
            d1 = 0.030 if proud else 0.020
            _dbox(du, 0.0, -0.010, d1, stave_w, plank_h, shades[sh_i])

    in_u = 0.016
    if double_door:
        leaf_gap = 0.026
        half_span = 0.5 * door_w - in_u - 0.5 * leaf_gap
        n_leaf_staves = max(3, min(4, int(round(half_span / 0.22))))
        _emit_leaf(-0.5 * door_w + in_u, -0.5 * leaf_gap, n_leaf_staves, 0)
        _emit_leaf(0.5 * leaf_gap, 0.5 * door_w - in_u, n_leaf_staves, 1)
    else:
        full_span = door_w - 2.0 * in_u
        n_staves = max(4, min(6, int(round(full_span / 0.22))))
        _emit_leaf(-0.5 * door_w + in_u, 0.5 * door_w - in_u, n_staves, 0)

    batten_ys = (-door_h * 0.30, door_h * 0.28)
    batten_h = min(0.11, max(0.075, door_h * 0.055))
    if include_battens:
        if double_door:
            leaf_bw = max(0.16, 0.5 * door_w - 0.092)
            leaf_bc = 0.25 * door_w + 0.005
            for by in batten_ys:
                _dbox(-leaf_bc, by, 0.012, 0.044, leaf_bw, batten_h, batten_rgb)
                _dbox(leaf_bc, by, 0.012, 0.044, leaf_bw, batten_h, batten_rgb)
        else:
            bw = max(0.24, door_w - 0.104)
            for by in batten_ys:
                _dbox(0.0, by, 0.012, 0.044, bw, batten_h, batten_rgb)

    if include_hinges:
        strap_h = max(0.048, batten_h - 0.032)
        knuckle_h = batten_h + 0.028
        if double_door:
            strap_w = min(0.46, max(0.22, door_w * 0.24))
            for sgn in (-1.0, 1.0):
                su_c = sgn * (0.5 * door_w - 0.034 - 0.5 * strap_w)
                ku_c = sgn * (0.5 * door_w - 0.024)
                ru_c = sgn * (0.5 * door_w - 0.034 - strap_w * 0.72)
                for by in batten_ys:
                    _dbox(su_c, by, 0.032, 0.058, strap_w, strap_h, iron_rgb)
                    _dbox(ku_c, by, 0.046, 0.074, 0.034, knuckle_h, iron_rgb)
                    _dbox(ru_c, by, 0.048, 0.070, 0.032, max(0.028, strap_h - 0.018), hardware_rgb)
        else:
            h_sgn = -1.0 if hinge_side <= 0.0 else 1.0
            strap_w = min(0.52, max(0.24, door_w * 0.42))
            su_c = h_sgn * (0.5 * door_w - 0.034 - 0.5 * strap_w)
            ku_c = h_sgn * (0.5 * door_w - 0.024)
            ru_c = h_sgn * (0.5 * door_w - 0.034 - strap_w * 0.72)
            for by in batten_ys:
                _dbox(su_c, by, 0.032, 0.058, strap_w, strap_h, iron_rgb)
                _dbox(ku_c, by, 0.046, 0.074, 0.034, knuckle_h, iron_rgb)
                _dbox(ru_c, by, 0.048, 0.070, 0.032, max(0.028, strap_h - 0.018), hardware_rgb)

    if center_astragal_rgb is not None and double_door:
        _dbox(0.0, 0.0, 0.032, 0.062, 0.058, plank_h - 0.036, center_astragal_rgb)

    if include_handle:
        hy = -door_h * 0.04
        plate_dark = _shift(hardware_rgb, -34)
        if double_door:
            off_u = 0.13 if center_astragal_rgb is not None else 0.11
            for sgn in (-1.0, 1.0):
                _dbox(sgn * off_u, hy, 0.032, 0.056, 0.088, 0.156, plate_dark)
                _dbox(sgn * off_u, hy - 0.014, 0.048, 0.082, 0.052, 0.092, hardware_rgb)
        else:
            l_sgn = 1.0 if hinge_side <= 0.0 else -1.0
            hu = l_sgn * (door_w * 0.31)
            _dbox(hu, hy, 0.032, 0.056, 0.096, 0.164, plate_dark)
            _dbox(hu, hy - 0.016, 0.048, 0.082, 0.056, 0.096, hardware_rgb)
