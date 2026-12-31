"""Static coral, weed and wreck props for the Drowning Flats, batched into the overworld's prop chunks."""
from __future__ import annotations

import math

from world import farshore_data as far
from world.flats_data import DECK_HALF, DECK_Y

_BARNACLE = (206, 200, 184)
_CORAL = ((214, 106, 98), (226, 150, 96), (178, 98, 148), (232, 196, 140))
_KELP = ((74, 96, 48), (96, 112, 54), (58, 80, 46))
_SHELL = ((234, 222, 204), (216, 178, 158), (196, 186, 190))
_BONE = (206, 200, 180)
_TIMBER = ((96, 74, 54), (80, 60, 44))
_DECK = ((128, 102, 74), (112, 88, 62))
_WEEDY = (66, 88, 58)


def _place(scene, x, y, z, yaw, local, size, rgb, rot_y: float = 0.0, rot_z: float = 0.0, rot_x: float = 0.0):
    """Add one box at `local` (right, up, forward) from a prop origin turned `yaw` degrees."""
    s, c = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    lx, ly, lz = local
    scene._box((x + lx * c + lz * s, y + ly, z - lx * s + lz * c), size, rgb, rot_y=yaw + rot_y, rot_z=rot_z, rot_x=rot_x)


def populate_flats(scene) -> None:
    """Draw everything in `farshore.FLATS_SCENERY`, then the wrecks."""
    for i, (kind, x, z, k, yaw) in enumerate(far.FLATS_SCENERY):
        _BUILDERS[kind](scene, i, x, float(far.terrain_height(x, z)), z, k, yaw)
    for i, (x, z, yaw) in enumerate(far.WRECKS):
        _wreck(scene, i, x, float(far.terrain_height(x, z)), z, yaw)


def _coral(scene, i, x, y, z, k, yaw):
    rgb = _CORAL[i % 4]
    if i % 3 == 0:  # brain coral
        _place(scene, x, y, z, yaw, (0.0, 0.14 * k, 0.0), (0.72 * k, 0.40 * k, 0.72 * k), rgb)
        _place(scene, x, y, z, yaw, (0.0, 0.20 * k, 0.0), (0.56 * k, 0.42 * k, 0.56 * k), rgb, rot_y=45.0)
        return
    for j, (ox, h, lean) in enumerate(((0.0, 0.62, 0.0), (0.20, 0.46, -26.0), (-0.20, 0.50, 26.0), (0.06, 0.38, -44.0))):
        _place(scene, x, y, z, yaw, (ox * k, h * 0.44 * k, 0.07 * (j - 1) * k), (0.11 * k, h * k, 0.12 * k), rgb, rot_z=lean)


def _kelp(scene, i, x, y, z, k, yaw):
    """Bladed weed, long enough to stir at the surface."""
    from ursina import Entity, color
    from ursina.shaders import lit_with_shadows_shader

    from world.overworld_scene import _unit_grass_blade_model  # lazy: that module imports this one

    parent = scene._static_parent(x, z)
    if getattr(parent, "_is_skip_static", False):
        return
    for b, (ox, oz, h) in enumerate(((0.0, 0.0, 0.98), (0.16, 0.10, 0.74), (-0.14, -0.08, 0.84), (0.06, -0.18, 0.60))):
        Entity(
            parent=parent, model=_unit_grass_blade_model(), position=(x + ox * k, y, z + oz * k),
            scale=(0.15 * k, h * k, h * k * 0.8), rotation=(0.0, yaw + b * 97.0, 0.0),
            color=color.rgb32(*_KELP[(i + b) % 3]), shader=lit_with_shadows_shader, double_sided=True,
        )


def _shells(scene, i, x, y, z, k, yaw):
    for j in range(4):
        a = math.radians(j * 95.0 + i * 17.0)
        r = (0.16 + 0.13 * j) * k
        _place(scene, x, y, z, yaw, (math.sin(a) * r, 0.045 + 0.008 * j, math.cos(a) * r), (0.15 * k, 0.09, 0.19 * k),
               _SHELL[(i + j) % 3], rot_y=j * 40.0, rot_z=12.0)


def _drowned_bones(scene, i, x, y, z, k, yaw):
    """The ribs of something the tide kept."""
    _place(scene, x, y, z, yaw, (0.0, 0.10 * k, 0.0), (0.24 * k, 0.20 * k, 3.6 * k), _BONE)
    for j in range(5):
        tall = (1.35 - 0.15 * abs(j - 2)) * k
        for side in (-1.0, 1.0):
            _place(scene, x, y, z, yaw, (side * 0.56 * k, 0.42 * tall, (j - 2) * 0.64 * k), (0.12 * k, tall, 0.13 * k),
                   _BONE if j % 2 else _WEEDY, rot_z=side * 28.0)


def _wreck(scene, i, x, y, z, yaw):
    """A hull sunk to its gunwales in the mud. Its deck is the walkable `BridgeDeck` at `DECK_Y`."""
    hw, hl = DECK_HALF

    def part(local, size, rgb, **turn):
        _place(scene, x, 0.0, z, yaw, local, size, rgb, **turn)

    keel = y - 0.3
    side_h = DECK_Y - keel
    planks = 12
    for j in range(planks):
        pz = -hl + (j + 0.5) * 2.0 * hl / planks
        part((0.0, DECK_Y - 0.07, pz), (2.0 * hw, 0.13, 2.0 * hl / planks - 0.05), _DECK[(i + j) % 2])
    part((0.0, keel + side_h * 0.5 - 0.08, 0.0), (2.0 * hw - 0.5, side_h - 0.14, 2.0 * hl - 0.4), _TIMBER[1])  # dark hold
    for side in (-1.0, 1.0):
        for j, (drop, bulge) in enumerate(((0.0, 0.10), (0.42, 0.02), (0.84, -0.10))):
            part((side * (hw + bulge), DECK_Y - 0.24 - drop, 0.0), (0.16, 0.40, 2.0 * hl - 0.3 * j), _TIMBER[j % 2])
        for j in range(6):  # broken bulwark posts
            if (i + j) % 4:
                part((side * (hw + 0.02), DECK_Y + 0.24, -hl + 0.8 + j * 1.68), (0.14, 0.50 + 0.14 * (j % 3), 0.16), _TIMBER[1])
        part((side * (hw + 0.13), DECK_Y - 0.62, 1.4), (0.10, 0.34, 2.6), _WEEDY)
    for j, (dz, w, h) in enumerate(((0.40, 2.9, 1.30), (0.98, 1.9, 1.52), (1.46, 0.9, 1.80))):  # stepped bow
        part((0.0, DECK_Y + 0.12 * j - h * 0.5 + 0.22, hl + dz), (w, h, 0.62), _TIMBER[j % 2])
    part((0.0, DECK_Y + 0.60, hl + 2.5), (0.16, 0.16, 2.6), _DECK[1], rot_x=-20.0)  # bowsprit
    part((0.0, DECK_Y + 0.16, -hl - 0.12), (2.0 * hw + 0.1, 1.5, 0.24), _TIMBER[0])  # transom
    part((0.45, DECK_Y + 1.35, 1.3), (0.30, 2.9, 0.30), _TIMBER[0], rot_z=-9.0)  # snapped mast
    part((0.70, DECK_Y + 2.95, 1.3), (0.16, 0.62, 0.18), _DECK[0], rot_z=14.0)
    for j in range(5):
        a = j * 1.9 + i
        part((math.sin(a) * hw * 0.98, DECK_Y - 0.78, math.cos(a) * hl * 0.8), (0.34, 0.26, 0.34), _BARNACLE, rot_y=j * 33.0)


_BUILDERS = {
    "coral": _coral, "kelp": _kelp, "shells": _shells, "drowned_bones": _drowned_bones,
}
