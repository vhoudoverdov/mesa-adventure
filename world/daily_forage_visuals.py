"""Ursina 3D ground markers for daily beachcombing & post-rain foraging (`core/daily_forage.py`)."""
from __future__ import annotations

from typing import Sequence

from core.daily_forage import ForageSpot


class DailyForageVisuals:
    """Lightweight distance-culled 3D markers rebuilt only when the active spot set changes."""

    def __init__(self, parent, height_fn) -> None:
        self._parent = parent
        self._height_fn = height_fn
        self._roots: dict[str, object] = {}
        self._coords: dict[str, tuple[float, float]] = {}
        self._key: tuple[str, ...] = ()

    def sync(self, spots: Sequence[ForageSpot]) -> None:
        from ursina import Entity, color, destroy
        from ursina.shaders import lit_with_shadows_shader, unlit_shader

        new_key = tuple(s.spot_id for s in spots)
        if new_key == self._key:
            return
        self._key = new_key
        for root in self._roots.values():
            destroy(root)
        self._roots.clear()
        self._coords.clear()

        for s in spots:
            gy = float(self._height_fn(s.x, s.z))
            root = Entity(parent=self._parent, position=(s.x, gy, s.z))
            if s.visual == "bottle":
                Entity(parent=root, model="cube", position=(0.0, 0.08, 0.0), scale=(0.14, 0.14, 0.34),
                       rotation=(0, 28, 12), color=color.rgb32(118, 206, 188), shader=unlit_shader, unlit=True)
                Entity(parent=root, model="cube", position=(0.09, 0.12, 0.16), scale=(0.07, 0.07, 0.09),
                       rotation=(0, 28, 12), color=color.rgb32(168, 124, 76), shader=lit_with_shadows_shader)
            elif s.visual == "driftwood":
                Entity(parent=root, model="cube", position=(0.0, 0.06, 0.0), scale=(0.68, 0.10, 0.18),
                       rotation=(0, 22, 0), color=color.rgb32(146, 128, 102), shader=lit_with_shadows_shader)
                Entity(parent=root, model="cube", position=(0.14, 0.11, 0.08), scale=(0.24, 0.07, 0.12),
                       rotation=(0, -30, 8), color=color.rgb32(124, 106, 82), shader=lit_with_shadows_shader)
            elif s.visual == "mushroom":
                # Small ring of 3 after-rain toadstools
                for dx, dz, sc in ((-0.26, -0.14, 1.0), (0.24, -0.18, 0.85), (0.04, 0.26, 0.92)):
                    Entity(parent=root, model="cube", position=(dx, 0.09 * sc, dz), scale=(0.08 * sc, 0.18 * sc, 0.08 * sc),
                           color=color.rgb32(232, 222, 198), shader=lit_with_shadows_shader)
                    Entity(parent=root, model="cube", position=(dx, 0.21 * sc, dz), scale=(0.22 * sc, 0.09 * sc, 0.22 * sc),
                           color=color.rgb32(198, 78, 56), shader=lit_with_shadows_shader)
            else:  # shell / glinting sand find
                Entity(parent=root, model="cube", position=(0.0, 0.06, 0.0), scale=(0.22, 0.10, 0.20),
                       rotation=(0, 15, 0), color=color.rgb32(238, 214, 174), shader=lit_with_shadows_shader)
                Entity(parent=root, model="cube", position=(0.0, 0.13, 0.0), scale=(0.10, 0.06, 0.10),
                       color=color.rgb32(248, 226, 128), shader=unlit_shader, unlit=True)
            self._roots[s.spot_id] = root
            self._coords[s.spot_id] = (s.x, s.z)

    def set_cull(self, px: float, pz: float, prop_r2: float) -> None:
        for sid, root in self._roots.items():
            sx, sz = self._coords[sid]
            near = ((sx - px) ** 2 + (sz - pz) ** 2) <= prop_r2
            if root.enabled != near:
                root.enabled = near
