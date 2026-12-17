"""Pure (engine-free) helpers for the indoor "cutaway" camera used in tomb rooms.

The isometric-only camera used to be clamped *inside* each room, so it sat close to the player and was
blocked by walls and pillars. In cutaway mode the ceiling is hidden, the walls on the camera's side are
lowered to a rim, pillars that stand between camera and player are hidden, and the camera is free to sit outside
the room box with a narrower, flatter FOV.

Static room geometry is batched, so `classify_box` tags each box at build time (`"C"` ceiling, `"N"/"S"/"E"/"W"`
wall, `"P<i>"` pillar *i*, `None` = always visible) and the scene batches one mesh per tag. At runtime only
`.hide()/.show()` flags flip, throttled to when the visible set actually changes.
"""
from __future__ import annotations

import math

# Camera tuning for cutaway rooms (applied by `CameraRig` when `world.camera_cutaway` is true).
CUTAWAY_FOV = 34.0           # narrower than the 48 deg outdoor lens: less distortion, reads as a diorama
CUTAWAY_DIST = 24.5          # ~= 17u at 48 deg FOV in apparent size, but far enough to clear occluders
CUTAWAY_MARGIN = 14.0        # how far past the walls the camera may sit (those walls are hidden)

WALL_LOW_SCALE = 0.07        # camera-facing walls drop to a low rim (scale_y) so edges and doorways stay legible
WALL_HIDE_DOT = 0.12         # wall hides when its outward normal faces the camera by more than this
PILLAR_HIT_RADIUS = 1.25     # pillar hides when within this xz distance of the camera->player segment
CEIL_BAND = 2.0              # boxes whose bottom is within this of the ceiling count as ceiling geometry
WALL_BAND = 0.9              # box centres this close to (or beyond) a wall plane belong to that wall
PILLAR_BAND = 0.95           # box centres within this xz distance of a pillar axis belong to that pillar

WALL_KEYS = ("N", "S", "E", "W")
_WALL_NORMALS = {"N": (0.0, 1.0), "S": (0.0, -1.0), "E": (1.0, 0.0), "W": (-1.0, 0.0)}


def classify_box(
    pos: tuple[float, float, float],
    scale: tuple[float, float, float],
    hx: float,
    hz: float,
    cy: float,
    pillars: tuple[tuple[float, float], ...] = (),
) -> str | None:
    """Return the cutaway tag for one static room box (see module docstring)."""
    x, y, z = pos
    sx, sy, sz = scale
    if y < 0.3 and sy < 1.0:
        return None  # floor decking / inlays stay put
    # Wall planes sit at +-(half + 0.5); anything centred within WALL_BAND of the inner face belongs to the wall.
    over_x = abs(x) - (hx - WALL_BAND)
    over_z = abs(z) - (hz - WALL_BAND)
    if over_x >= 0.0 or over_z >= 0.0:
        if over_x >= over_z:
            return "E" if x > 0 else "W"
        return "N" if z > 0 else "S"
    # Large overhead slabs / beams (small caps stay on their pillars).
    if y - sy * 0.5 >= cy - CEIL_BAND and (sx >= 3.0 or sz >= 3.0):
        return "C"
    if y - sy * 0.5 >= cy - 0.1:
        return "C"
    for i, (px, pz) in enumerate(pillars):
        if (x - px) ** 2 + (z - pz) ** 2 <= PILLAR_BAND**2 and y > 0.3:
            return f"P{i}"
    return None


def hidden_walls(yaw_deg: float, threshold: float = WALL_HIDE_DOT) -> frozenset[str]:
    """Walls whose outward normal faces the camera. `CameraRig` puts the camera at `focus - dir(yaw)`."""
    yaw = math.radians(yaw_deg)
    cam_x, cam_z = -math.sin(yaw), -math.cos(yaw)
    return frozenset(k for k, (nx, nz) in _WALL_NORMALS.items() if nx * cam_x + nz * cam_z > threshold)


def occluding_pillars(
    cam_xz: tuple[float, float],
    player_xz: tuple[float, float],
    pillars: tuple[tuple[float, float], ...],
    radius: float = PILLAR_HIT_RADIUS,
) -> frozenset[int]:
    """Indices of pillars lying on the horizontal segment from the camera to the player (and nearer the camera)."""
    cx, cz = cam_xz
    qx, qz = player_xz
    dx, dz = qx - cx, qz - cz
    seg2 = dx * dx + dz * dz
    out: set[int] = set()
    if seg2 < 1e-6:
        return frozenset()
    for i, (px, pz) in enumerate(pillars):
        t = ((px - cx) * dx + (pz - cz) * dz) / seg2
        if t <= 0.0 or t >= 0.97:
            continue  # behind the camera, or at/after the player
        ex, ez = cx + dx * t - px, cz + dz * t - pz
        if ex * ex + ez * ez <= radius * radius:
            out.add(i)
    return frozenset(out)
