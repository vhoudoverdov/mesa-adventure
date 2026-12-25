"""Static scenery for the Far Shore, batched into the overworld's prop chunks like any other biome."""
from __future__ import annotations

import math

from world import farshore_data as far

_TRUNK = (112, 82, 54)
_GRASS = ((218, 182, 88), (196, 158, 70), (232, 204, 118))
_BONE = (226, 218, 196)
_PLANK = ((134, 100, 66), (116, 86, 56))
_HULL = (104, 66, 46)
_SAIL = (232, 224, 204)


def _place(scene, x: float, y: float, z: float, yaw: float, local, size, rgb, rot_z: float = 0.0, rot_x: float = 0.0, **kw):
    """Add one box at `local` (right, up, forward) from a prop origin turned `yaw` degrees."""
    s, c = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    lx, ly, lz = local
    pos = (x + lx * c + lz * s, y + ly, z - lx * s + lz * c)
    scene._box(pos, size, rgb, rot_y=yaw, rot_z=rot_z, rot_x=rot_x, **kw)


def populate_farshore(scene) -> None:
    """Draw every scenery item in `farshore.SCENERY`, plus the jetty and Orlan's sailboat at both posts."""
    for i, (kind, x, z, k, yaw) in enumerate(far.SCENERY):
        y = float(far.terrain_height(x, z))
        _BUILDERS[kind](scene, i, x, y, z, k, yaw)
    _jetty(scene)
    _sailboat(scene, far.FAR_BOAT[0], far.SEA_LEVEL, far.FAR_BOAT[1], far.FAR_BOAT[2])
    _sailboat(scene, far.COVE_BOAT[0], far.COVE_WATER_Y, far.COVE_BOAT[1], far.COVE_BOAT[2])


def _tuft(scene, i, x, y, z, k, yaw):
    for b, (ox, oz, h) in enumerate(((0.0, 0.0, 0.62), (0.16, 0.07, 0.44), (-0.14, -0.08, 0.50))):
        _place(scene, x, y, z, yaw, (ox * k, 0.5 * h * k, oz * k), (0.055 * k, h * k, 0.055 * k), _GRASS[(i + b) % 3],
               rot_z=(b - 1) * 14.0)


def _bones(scene, i, x, y, z, k, yaw):
    """The ribcage of something very large."""
    _place(scene, x, y, z, yaw, (0.0, 0.12 * k, 0.0), (0.22 * k, 0.2 * k, 3.4 * k), _BONE)
    for j in range(5):
        off = (j - 2) * 0.62 * k
        tall = (1.5 - 0.16 * abs(j - 2)) * k
        for side in (-1.0, 1.0):
            _place(scene, x, y, z, yaw, (side * 0.55 * k, 0.45 * tall, off), (0.13 * k, tall, 0.13 * k), _BONE, rot_z=side * 30.0)
    _place(scene, x, y, z, yaw, (0.0, 0.3 * k, 2.1 * k), (0.75 * k, 0.55 * k, 0.9 * k), _BONE, rot_x=12.0)


def _jetty(scene):
    x, z, hx, hz = far.JETTY_X, far.JETTY_Z, far.JETTY_HALF_X, far.JETTY_HALF_Z
    top = far.JETTY_Y
    planks = int(2.0 * hz / 0.6)
    for j in range(planks):
        pz = z - hz + (j + 0.5) * (2.0 * hz / planks)
        scene._box((x, top - 0.08, pz), (2.0 * hx, 0.14, 2.0 * hz / planks - 0.05), _PLANK[j % 2])
    for j in range(5):
        pz = z - hz + 0.3 + j * (2.0 * hz - 0.6) / 4.0
        for side in (-1.0, 1.0):
            scene._box((x + side * (hx - 0.12), top - 0.85, pz), (0.24, 1.9, 0.24), _PLANK[1])


def _sailboat(scene, x: float, water_y: float, z: float, yaw: float):
    """Orlan's open sailboat: room for about five on three benches, one mast, a single sail."""

    def part(local, size, rgb, rot_z: float = 0.0):
        _place(scene, x, water_y, z, yaw, local, size, rgb, rot_z=rot_z)

    part((0.0, 0.02, -0.1), (1.7, 0.30, 4.8), _HULL)  # keel tub
    part((0.0, 0.20, -0.1), (1.62, 0.08, 4.6), _PLANK[0])  # floorboards
    for side in (-1.0, 1.0):
        part((side * 0.96, 0.40, -0.2), (0.20, 0.62, 4.4), _HULL, rot_z=side * -10.0)
        part((side * 1.02, 0.74, -0.2), (0.26, 0.10, 4.5), _PLANK[1])  # gunwale
    part((0.0, 0.42, -2.45), (1.9, 0.70, 0.24), _HULL)  # stern board
    for dz, w, h in ((2.25, 1.55, 0.66), (2.72, 1.00, 0.74), (3.10, 0.48, 0.86)):
        part((0.0, 0.10 + h * 0.5, dz), (w, h, 0.52), _HULL)  # stepped bow
    for dz in (-1.6, -0.35, 1.25):
        part((0.0, 0.52, dz), (1.76, 0.09, 0.42), _PLANK[1])  # benches
    part((0.0, 2.45, 0.6), (0.16, 4.6, 0.16), _TRUNK)
    part((0.0, 1.55, -0.55), (0.11, 0.11, 2.5), _TRUNK)  # boom
    for i, length in enumerate((2.15, 1.80, 1.42, 1.02, 0.62)):
        part((0.0, 1.88 + i * 0.56, 0.50 - length * 0.5), (0.06, 0.54, length), _SAIL)
    part((0.0, 4.66, 0.32), (0.05, 0.22, 0.55), (196, 72, 58))  # pennant


_BUILDERS = {"tuft": _tuft, "bones": _bones}
