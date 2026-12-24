"""Ursina visuals for the Pinecrest Inn fish pond (`core.fish_pond`): a raised, stone-ringed, man-made pool.

It reads differently from wild water on purpose: a cut-stone rim, still jade-green water, lily pads, reeds
and a carved fish sign. Ripe fish show as dark shapes under the surface, one per fish left in the batch.
"""
from __future__ import annotations

from ursina import Entity, color, destroy
from ursina.shaders import lit_with_shadows_shader

from core.pond_site import POND_CENTER, POND_HALF_X, POND_HALF_Z

RIM = 0.42  # stone width
RIM_TOP = 0.34  # above the highest ground under the pond
WATER_TOP = 0.22
STONES = ((150, 144, 134), (128, 124, 118), (166, 156, 140))
WATER = (46, 128, 108)
PAD = (84, 150, 74)
BLOOM = (240, 150, 190)
REED = (132, 156, 72)
CATTAIL = (108, 68, 40)
WOOD = (108, 72, 46)
FISH_SHADOW = (20, 56, 52)
FISH_SPOTS = ((-1.4, -0.6, 20.0), (0.9, 0.5, 200.0), (-0.3, 0.8, 110.0), (1.5, -0.7, 320.0))


def _box(parent: Entity, pos, scale, rgb, rot_y: float = 0.0) -> Entity:
    return Entity(
        parent=parent, model="cube", position=pos, scale=scale, rotation_y=rot_y,
        color=color.rgb32(*rgb), shader=lit_with_shadows_shader,
    )


def pond_ground(height_fn) -> float:
    """Highest ground under the pond, so the rim is never buried on a slope."""
    cx, cz = POND_CENTER
    return max(
        float(height_fn(cx + i * POND_HALF_X * 0.5, cz + k * POND_HALF_Z * 0.5))
        for i in range(-2, 3)
        for k in range(-2, 3)
    )


class FishPondVisual:
    def __init__(self, parent: Entity, height_fn) -> None:
        cx, cz = POND_CENTER
        hx, hz, t = POND_HALF_X, POND_HALF_Z, RIM
        self.water_y = pond_ground(height_fn) + WATER_TOP
        self.root = Entity(parent=parent, position=(cx, self.water_y - WATER_TOP, cz))
        depth = 1.6  # walls run below ground so downhill sides never show a gap
        mid = RIM_TOP - depth * 0.5

        # Cut stones around the rim, alternating shades; long sides own the corners.
        for sign in (-1.0, 1.0):
            for i in range(6):
                w = hx * 2 / 6
                _box(self.root, (-hx + w * (i + 0.5), mid + (i % 2) * 0.02, sign * (hz - t * 0.5)),
                     (w - 0.03, depth, t), STONES[(i + (sign > 0)) % 3])
            for i in range(4):
                d = (hz - t) * 2 / 4
                _box(self.root, (sign * (hx - t * 0.5), mid + ((i + 1) % 2) * 0.02, -(hz - t) + d * (i + 0.5)),
                     (t, depth, d - 0.03), STONES[(i + 2 * (sign > 0)) % 3])
        _box(self.root, (0.0, WATER_TOP - 0.2, 0.0), ((hx - t) * 2, 0.4, (hz - t) * 2), WATER)

        for px, pz, size in ((-1.9, 1.0, 0.5), (-1.4, 1.25, 0.34), (1.8, 1.1, 0.42), (1.2, -1.2, 0.38), (-2.0, -0.9, 0.3)):
            _box(self.root, (px, WATER_TOP + 0.015, pz), (size, 0.03, size), PAD, rot_y=size * 90.0)
        for px, pz in ((-1.9, 1.0), (1.8, 1.1)):
            _box(self.root, (px, WATER_TOP + 0.08, pz), (0.16, 0.10, 0.16), BLOOM, rot_y=45.0)
        # Reeds and cattails in the back corners.
        for bx, bz in ((-(hx - t - 0.2), hz - t - 0.2), (hx - t - 0.2, hz - t - 0.2)):
            for k, (dx, dz, h) in enumerate(((0.0, 0.0, 0.9), (0.14, -0.1, 0.7), (-0.12, -0.14, 0.6))):
                _box(self.root, (bx + dx, WATER_TOP + h * 0.5, bz + dz), (0.05, h, 0.05), REED)
                if k == 0:
                    _box(self.root, (bx + dx, WATER_TOP + h, bz + dz), (0.11, 0.26, 0.11), CATTAIL)
        # Signpost with a carved fish, on the inn side.
        sx = hx + 0.45
        _box(self.root, (sx, 0.45, -1.4), (0.14, 1.5, 0.14), WOOD)
        _box(self.root, (sx, 1.15, -1.4), (0.10, 0.50, 0.90), (168, 124, 80))
        for face in (-0.06, 0.06):
            _box(self.root, (sx + face, 1.15, -1.45), (0.02, 0.20, 0.42), (232, 150, 70))
            _box(self.root, (sx + face, 1.15, -1.16), (0.02, 0.26, 0.14), (232, 150, 70))

        self._fish: Entity | None = None
        self._count = 0

    def sync(self, count: int) -> None:
        """Show one shadow per fish ready to catch (rebuilds only on change)."""
        if count == self._count:
            return
        self._count = count
        if self._fish is not None:
            destroy(self._fish)
            self._fish = None
        if count <= 0:
            return
        self._fish = Entity(parent=self.root, y=WATER_TOP + 0.006)
        for x, z, yaw in FISH_SPOTS[:count]:
            body = Entity(parent=self._fish, position=(x, 0.0, z), rotation_y=yaw)
            _box(body, (0.0, 0.0, 0.0), (0.18, 0.012, 0.46), FISH_SHADOW)
            _box(body, (0.0, 0.0, -0.30), (0.24, 0.012, 0.12), FISH_SHADOW)
