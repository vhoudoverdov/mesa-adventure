"""Shared 3D leaded casement window builder matching The Pinecrest Inn's indoor windows.

Pure helper (no Ursina imports) matching the pattern of `world/door_props.py` so
`tavern_scene.py`, `auction_hall_scene.py`, and `shop_hall_scene.py` share one
single-source-of-truth geometry with strictly stepped planes (no Z-fighting).
"""
from __future__ import annotations

from collections.abc import Callable

RGB = tuple[int, int, int]
BoxFn = Callable[[tuple[float, float, float], tuple[float, float, float], RGB, bool], object]


def emit_pinecrest_window(
    box_fn: BoxFn,
    *,
    wall_x: float,
    wz: float,
    wy: float,
    size: float = 1.7,
    out_x: float = -1.0,
) -> None:
    """Emit a square multi-pane leaded casement window on an X-normal wall.

    Mirrors `OverworldScene._add_leaded_window`: oak casing, header hood, deep sill,
    amber backdrop, four candlelit panes, lead cross-mullions, and side shutters with
    iron hinges. Every overlapping surface is stepped in X (`out_x` direction) by
    `>= 0.012u` (and shutters sit `0.015u` clear of the casing in Z) so there are zero
    same-normal coplanar faces.

    Parameters
    ----------
    box_fn:
        Callback ``(pos, scale, rgb, emissive)`` emitting an axis-aligned box.
    wall_x:
        Inner surface coordinate of the wall along X.
    wz, wy:
        Window center along Z and Y.
    size:
        Width and height of the glass opening.
    out_x:
        Normal pointing into the room (`-1.0` for the East wall facing West,
        `+1.0` for the West wall facing East).
    """
    casing: RGB = (76, 48, 30)
    trim: RGB = (118, 76, 46)
    shutter: RGB = (96, 60, 36)
    amber: RGB = (232, 150, 56)
    bright: RGB = (255, 226, 132)
    lead: RGB = (44, 34, 28)
    iron: RGB = (46, 48, 54)
    w_w = w_h = size

    def wbox(du: float, dy: float, dn: float, su: float, sy: float, sn: float, rgb: RGB, emissive: bool = False) -> None:
        box_fn((wall_x + out_x * dn, wy + dy, wz + du), (sn, sy, su), rgb, emissive)

    wbox(0.0, 0.0, 0.045, w_w + 0.20, w_h + 0.14, 0.090, casing)
    wbox(0.0, w_h * 0.5 + 0.125, 0.095, w_w + 0.32, 0.10, 0.190, trim)
    wbox(0.0, -w_h * 0.5 - 0.125, 0.110, w_w + 0.34, 0.10, 0.220, trim)
    wbox(0.0, 0.0, 0.098, w_w, w_h, 0.024, amber, emissive=True)
    pw, ph = w_w * 0.36, w_h * 0.34
    for pu in (-w_w * 0.24, w_w * 0.24):
        for py_c in (-w_h * 0.23, w_h * 0.23):
            wbox(pu, py_c, 0.116, pw, ph, 0.020, bright, emissive=True)
    mul_t = max(0.045, min(0.065, min(w_w, w_h) * 0.078))
    wbox(0.0, 0.0, 0.130, mul_t, w_h + 0.02, 0.022, lead)
    wbox(0.0, 0.0, 0.142, w_w + 0.02, mul_t, 0.022, lead)
    sh_w = max(0.20, min(0.28, w_w * 0.28))
    for side in (-1.0, 1.0):
        sh_u = side * (w_w * 0.5 + 0.115 + sh_w * 0.5)
        wbox(sh_u, 0.0, 0.070, sh_w, w_h + 0.06, 0.056, shutter)
        for hy in (-w_h * 0.28, w_h * 0.28):
            wbox(sh_u - side * 0.012, hy, 0.110, sh_w * 0.70, 0.046, 0.020, iron)
