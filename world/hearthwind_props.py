"""The Hearthwind Camp and the waterhole reeds of the Ember Savannah.

Everything here is static scenery batched into the overworld's prop chunks. The camp's fire is an ordinary world
campfire (registered in `WorldData.campfires`), so the scene lights it and it can be cooked on.
"""
from __future__ import annotations

import math

from world import farshore_data as far

_FELT = ((214, 196, 162), (196, 176, 142), (224, 208, 176), (184, 164, 132))
_HIDE = ((156, 108, 70), (132, 90, 58), (174, 128, 86))
_FUR = ((108, 80, 58), (84, 62, 48), (188, 170, 144))
_WOOD = (104, 72, 46)
_BONE = (232, 224, 202)
_RED = (176, 58, 42)
_STONE = (148, 130, 112)
_MEAT = (138, 62, 48)
_REED = ((108, 142, 62), (134, 160, 70), (86, 122, 58))
_CATTAIL = (110, 70, 40)

YURT_WALL_H = 1.7
_SEGMENTS = 12


def _place(scene, x, y, z, yaw, local, size, rgb, rot_x=0.0, rot_z=0.0):
    """Add one box at `local` (right, up, forward) from an origin turned `yaw` degrees."""
    s, c = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    lx, ly, lz = local
    scene._box((x + lx * c + lz * s, y + ly, z - lx * s + lz * c), size, rgb, rot_y=yaw, rot_x=rot_x, rot_z=rot_z)


def _ground(x: float, z: float) -> float:
    return float(far.terrain_height(x, z))


def _yurt(scene, x: float, z: float, r: float, yaw: float, tone: int):
    """A round felt tent: a wall of panels, a three-tier cone roof with a smoke ring, and a hide door flap."""
    y = _ground(x, z)
    step = 360.0 / _SEGMENTS
    half_tan = math.tan(math.pi / _SEGMENTS)
    for i in range(_SEGMENTS):
        face = yaw + i * step  # this panel's outward heading; panel 0 carries the door
        _place(scene, x, y, z, face, (0.0, YURT_WALL_H * 0.5, r), (2.0 * r * half_tan + 0.05, YURT_WALL_H, 0.14),
               _FELT[(tone + i % 2) % 4])
        for band_y in (0.55, 1.45):  # lashing ropes
            _place(scene, x, y, z, face, (0.0, band_y, r + 0.08), (2.0 * r * half_tan + 0.09, 0.07, 0.04), _FUR[1])

    eave, smoke = r + 0.32, 0.34
    rise = r * 0.62
    pitch = math.degrees(math.atan2(rise, eave - smoke))
    for tier in range(3):
        outer = eave - (eave - smoke) * tier / 3.0
        inner = eave - (eave - smoke) * (tier + 1) / 3.0
        mid = 0.5 * (outer + inner)
        length = math.hypot(outer - inner, rise / 3.0) + 0.06
        lift = YURT_WALL_H - 0.04 + rise * (tier + 0.5) / 3.0
        for i in range(_SEGMENTS):
            rgb = _FELT[(tone + tier + 1) % 4] if i % 2 else _FELT[(tone + tier) % 4]
            _place(scene, x, y, z, yaw + i * step, (0.0, lift + 0.012 * (i % 2), mid),
                   ((outer + mid) * half_tan + 0.05, 0.09, length), rgb, rot_x=pitch)
    top = YURT_WALL_H + rise
    scene._box((x, y + top, z), (2.0 * smoke + 0.14, 0.16, 2.0 * smoke + 0.14), _WOOD)
    scene._box((x, y + top + 0.1, z), (smoke * 1.2, 0.08, smoke * 1.2), (52, 40, 34))
    # Door: a dark opening, a tied-back hide flap, and a fur hung over the lintel.
    _place(scene, x, y, z, yaw, (0.0, 0.66, r + 0.11), (0.82, 1.30, 0.04), (58, 42, 32))
    _place(scene, x, y, z, yaw, (-0.56, 0.68, r + 0.16), (0.26, 1.28, 0.08), _HIDE[0], rot_z=-8.0)
    _place(scene, x, y, z, yaw, (0.0, 1.40, r + 0.17), (1.14, 0.24, 0.12), _FUR[tone % 3])


def _drying_rack(scene, x: float, z: float, yaw: float):
    y = _ground(x, z)
    for side in (-1.0, 1.0):
        _place(scene, x, y, z, yaw, (side * 1.1, 0.75, 0.0), (0.11, 1.5, 0.11), _WOOD)
    _place(scene, x, y, z, yaw, (0.0, 1.46, 0.0), (2.5, 0.08, 0.08), _WOOD)
    for j, dx in enumerate((-0.75, -0.3, 0.2, 0.7)):
        length = 0.5 + 0.12 * (j % 2)
        _place(scene, x, y, z, yaw, (dx, 1.42 - length * 0.5, 0.0), (0.2, length, 0.06), _MEAT)


def _pelt_frame(scene, x: float, z: float, yaw: float, fur: int):
    y = _ground(x, z)
    for side in (-1.0, 1.0):
        _place(scene, x, y, z, yaw, (side * 0.72, 0.72, 0.0), (0.09, 1.44, 0.09), _WOOD)
    for dy in (0.3, 1.34):
        _place(scene, x, y, z, yaw, (0.0, dy, 0.0), (1.55, 0.07, 0.07), _WOOD)
    _place(scene, x, y, z, yaw, (0.0, 0.82, 0.0), (1.08, 0.86, 0.05), _FUR[fur % 3])
    for dx, dy in ((-0.6, 1.2), (0.6, 1.2), (-0.6, 0.44), (0.6, 0.44)):  # stretched corners
        _place(scene, x, y, z, yaw, (dx, dy, 0.0), (0.2, 0.14, 0.045), _FUR[fur % 3])


def _horn_post(scene, x: float, z: float, yaw: float):
    """A clan marker: a tall pole crowned with a horned skull and red streamers."""
    y = _ground(x, z)
    _place(scene, x, y, z, yaw, (0.0, 1.3, 0.0), (0.18, 2.6, 0.18), _WOOD)
    _place(scene, x, y, z, yaw, (0.0, 2.72, 0.05), (0.42, 0.36, 0.34), _BONE)
    for side in (-1.0, 1.0):
        _place(scene, x, y, z, yaw, (side * 0.42, 2.92, 0.0), (0.56, 0.12, 0.12), _BONE, rot_z=side * -28.0)
        _place(scene, x, y, z, yaw, (side * 0.13, 2.14, 0.11), (0.09, 0.66, 0.03), _RED, rot_z=side * -9.0)


def _tusk_gate(scene, x: float, z: float, yaw: float):
    """Two great tusks leaning together over the way in."""
    y = _ground(x, z)
    for side in (-1.0, 1.0):
        _place(scene, x, y, z, yaw, (side * 2.2, 0.9, 0.0), (0.42, 1.9, 0.42), _BONE, rot_z=side * -6.0)
        _place(scene, x, y, z, yaw, (side * 1.85, 2.45, 0.0), (0.32, 1.45, 0.32), _BONE, rot_z=side * -26.0)
        _place(scene, x, y, z, yaw, (side * 1.15, 3.35, 0.0), (0.22, 1.05, 0.22), _BONE, rot_z=side * -52.0)
        _place(scene, x, y, z, yaw, (side * 2.15, 0.14, 0.0), (0.72, 0.28, 0.72), _STONE)


def _fire_seats(scene, fx: float, fz: float):
    """Fur-covered logs around the great fire."""
    y = _ground(fx, fz)
    for i, deg in enumerate((45.0, 135.0, 225.0, 315.0)):
        _place(scene, fx, y, fz, deg, (0.0, 0.18, 2.5), (1.5, 0.32, 0.42), _WOOD)
        _place(scene, fx, y, fz, deg, (0.0, 0.37, 2.5), (1.0, 0.08, 0.5), _FUR[i % 3])


def _woodpile(scene, x: float, z: float, yaw: float):
    y = _ground(x, z)
    for row, count in enumerate((4, 3, 2)):
        for j in range(count):
            _place(scene, x, y, z, yaw, ((j - (count - 1) * 0.5) * 0.27, 0.13 + row * 0.23, 0.0), (0.24, 0.22, 1.1),
                   _WOOD if (row + j) % 2 else _HIDE[1])


def reeds(scene, i, x, y, z, k, yaw):
    """A clump of waterside reeds with a cattail or two."""
    for b, (dx, dz, h) in enumerate(((0.0, 0.0, 1.05), (0.14, 0.06, 0.8), (-0.11, -0.09, 0.9), (0.03, -0.15, 0.65))):
        _place(scene, x, y, z, yaw, (dx * k, h * k * 0.5, dz * k), (0.05, h * k, 0.05), _REED[(i + b) % 3],
               rot_z=(b - 1.5) * 5.0)
    if i % 3 == 0:
        _place(scene, x, y, z, yaw, (0.0, 1.08 * k, 0.0), (0.09, 0.24, 0.09), _CATTAIL)


def populate_hearthwind(scene) -> None:
    """Draw the camp."""
    cx, cz = far.CAMP_CENTER
    for i, (x, z, r, yaw) in enumerate(far.YURTS):
        _yurt(scene, x, z, r, yaw, i)
    _fire_seats(scene, *far.CAMP_FIRE)
    _drying_rack(scene, cx + 7.0, cz + 11.5, 35.0)
    _drying_rack(scene, cx - 12.5, cz - 3.0, 80.0)
    _pelt_frame(scene, cx - 7.0, cz + 13.0, -25.0, 0)
    _pelt_frame(scene, cx - 9.0, cz - 9.5, 45.0, 2)
    _pelt_frame(scene, cx + 14.0, cz - 1.5, -80.0, 1)
    _woodpile(scene, cx + 5.0, cz - 7.0, 60.0)
    _horn_post(scene, cx + 5.5, cz + 6.0, 225.0)
    _horn_post(scene, cx - 6.0, cz - 5.0, 225.0)
    lx, lz = far.CAMP_GATE_TOWARD
    d = math.hypot(lx - cx, lz - cz)
    heading = math.degrees(math.atan2(lx - cx, lz - cz))
    _tusk_gate(scene, cx + (lx - cx) / d * 17.0, cz + (lz - cz) / d * 17.0, heading)
