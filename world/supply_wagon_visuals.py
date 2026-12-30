"""3D supply wagons: an ox and a loaded cart per wagon near the player (`core/supply_wagons.py`).

The ox walks along local +Z. The body is one batched mesh; only the wheels and legs are separate, so they can turn.
"""
from __future__ import annotations

import math
from typing import Any

from world.frontier_outposts_visuals import (
    BONE_PALE, CANVAS_CREAM, IRON_DARK, ROPE_HEMP, TIMBER_DARK, TIMBER_MID, TIMBER_PALE, TIMBER_WARM, BoxSpec, _spec,
)

SHOW_RANGE: float = 85.0
_HIDE = (134, 92, 62)
_HIDE_DARK = (98, 66, 46)
_LOAD_RGB = {"wood": TIMBER_WARM, "ore": (150, 112, 92), "herbs": (92, 148, 84)}
_WHEEL_AT = ((-0.72, -0.95), (0.72, -0.95))
_LEG_AT = ((-0.20, 1.02), (0.20, 1.02), (-0.20, 1.88), (0.20, 1.88))


def wagon_boxes(goods: dict[str, float]) -> list[BoxSpec]:
    """Cart, load, shafts and ox (wheels and legs are added by `SupplyWagonVisuals`)."""
    b: list[BoxSpec] = [
        _spec((0.0, 0.70, -0.95), (1.16, 0.12, 1.80), TIMBER_MID),                # bed, sides and end boards
        _spec((-0.60, 0.92, -0.95), (0.08, 0.46, 1.86), TIMBER_WARM),
        _spec((0.60, 0.92, -0.95), (0.08, 0.46, 1.86), TIMBER_WARM),
        _spec((0.0, 0.90, -1.84), (1.10, 0.36, 0.07), TIMBER_PALE),
        _spec((0.0, 0.90, -0.06), (1.10, 0.36, 0.07), TIMBER_PALE),
        _spec((0.0, 0.52, -0.95), (1.40, 0.10, 0.10), IRON_DARK),                 # axle
        _spec((-0.38, 0.71, 1.00), (0.07, 0.07, 2.14), TIMBER_DARK),              # shafts and yoke
        _spec((0.38, 0.71, 1.00), (0.07, 0.07, 2.14), TIMBER_DARK),
        _spec((0.0, 1.24, 1.80), (0.92, 0.10, 0.13), TIMBER_DARK),
        _spec((0.0, 0.88, 1.44), (0.60, 0.62, 1.24), _HIDE),                      # ox
        _spec((0.0, 1.16, 1.84), (0.46, 0.30, 0.42), _HIDE_DARK),
        _spec((0.0, 1.10, 2.26), (0.36, 0.38, 0.46), _HIDE),
        _spec((0.0, 1.00, 2.51), (0.26, 0.20, 0.14), (206, 176, 148)),
        _spec((-0.26, 1.30, 2.24), (0.26, 0.07, 0.08), BONE_PALE),
        _spec((0.26, 1.30, 2.24), (0.26, 0.07, 0.08), BONE_PALE),
        _spec((-0.40, 1.41, 2.24), (0.07, 0.20, 0.05), BONE_PALE),
        _spec((0.40, 1.41, 2.24), (0.07, 0.20, 0.05), BONE_PALE),
        _spec((-0.19, 1.16, 2.38), (0.03, 0.06, 0.06), (24, 20, 18)),
        _spec((0.19, 1.16, 2.38), (0.03, 0.06, 0.06), (24, 20, 18)),
        _spec((0.0, 0.88, 0.79), (0.07, 0.52, 0.06), _HIDE_DARK),
    ]
    kinds = [g for g in ("wood", "ore", "herbs") if goods.get(g, 0.0) > 0.0] or ["wood"]
    for i, z in enumerate((-1.45, -0.95, -0.45)):
        rgb = _LOAD_RGB[kinds[i % len(kinds)]]
        b.append(_spec((-0.24, 0.98, z), (0.42, 0.44, 0.40), rgb))
        b.append(_spec((0.25, 0.94, z + 0.02), (0.44, 0.36, 0.42), CANVAS_CREAM))
        b.append(_spec((0.25, 1.15, z + 0.02), (0.16, 0.08, 0.16), ROPE_HEMP))
    return b


class SupplyWagonVisuals:
    """One root entity per wagon in range."""

    def __init__(self, parent: Any) -> None:
        self._parent = parent
        self._live: dict[int, tuple[Any, list[Any], list[Any]]] = {}

    def _build(self, goods: dict[str, float]) -> tuple[Any, list[Any], list[Any]]:
        from ursina import Entity, color
        from ursina.shaders import lit_with_shadows_shader

        from world.mesh_utils import batch_static_bucket

        def box(parent: Any, pos: tuple, scale: tuple, rgb: tuple) -> Any:
            return Entity(parent=parent, model="cube", position=pos, scale=scale, color=color.rgb32(*rgb),
                          shader=lit_with_shadows_shader)

        root = Entity(parent=self._parent)
        body = Entity(parent=root)
        for pos, scale, rgb, rot, _em, _tag in wagon_boxes(goods):
            ent = box(body, pos, scale, rgb)
            if any(rot):
                ent.rotation = rot
        batch_static_bucket(body)
        wheels, legs = [], []
        for x, z in _WHEEL_AT:
            pivot = Entity(parent=root, position=(x, 0.50, z))
            for ang in (0.0, 45.0):
                spoke = Entity(parent=pivot, rotation_x=ang)
                box(spoke, (0.0, 0.0, 0.0), (0.10 + ang * 0.0006, 0.98, 0.16), TIMBER_DARK)
                box(spoke, (0.0, 0.0, 0.0), (0.07 + ang * 0.0006, 0.16, 0.98), TIMBER_MID)
            for k in range(8):                                                    # iron-shod rim
                a = math.radians(45.0 * k + 22.5)
                rim = box(pivot, (0.0, math.sin(a) * 0.46, math.cos(a) * 0.46), (0.13 + 0.014 * (k % 2), 0.10, 0.40), IRON_DARK)
                rim.rotation_x = -math.degrees(a) + 90.0
            box(pivot, (0.0, 0.0, 0.0), (0.18, 0.22, 0.22), IRON_DARK)
            batch_static_bucket(pivot)
            wheels.append(pivot)
        for x, z in _LEG_AT:
            pivot = Entity(parent=root, position=(x, 0.64, z))
            box(pivot, (0.0, -0.26, 0.0), (0.16, 0.56, 0.18), _HIDE_DARK)
            box(pivot, (0.0, -0.58, 0.0), (0.19, 0.12, 0.22), (52, 40, 34))
            legs.append(pivot)
        return root, wheels, legs

    def sync(self, wagons: list[tuple[int, dict[str, float], float, float, float, bool]], player: tuple[float, float],
             ground: Any, time_s: float, speed: float) -> None:
        """`wagons`: `(serial, goods, x, z, facing_deg, moving)`. `speed` is world units per second on the road."""
        near = {w[0]: w for w in wagons if math.hypot(w[2] - player[0], w[3] - player[1]) <= SHOW_RANGE}
        for serial in [s for s in self._live if s not in near]:
            self._drop(serial)
        for serial, goods, x, z, facing, moving in near.values():
            if serial not in self._live:
                self._live[serial] = self._build(goods)
            root, wheels, legs = self._live[serial]
            r = math.radians(facing)
            sx, cz = math.sin(r), math.cos(r)
            front, back = ground(x + sx * 1.6, z + cz * 1.6)[0], ground(x - sx * 1.2, z - cz * 1.2)[0]
            root.position = (x, (front * 1.2 + back * 1.6) / 2.8, z)
            turn = (facing - root.rotation_y + 180.0) % 360.0 - 180.0
            root.rotation = (-math.degrees(math.atan2(front - back, 2.8)), root.rotation_y + turn * 0.12, 0.0)
            roll = time_s * min(speed, 6.0) if moving else 0.0
            for w in wheels:
                if moving:
                    w.rotation_x = math.degrees(roll / 0.5) % 360.0
            for i, leg in enumerate(legs):
                leg.rotation_x = math.sin(roll * 2.6 + (math.pi if i in (1, 2) else 0.0)) * 20.0 if moving else 0.0

    def _drop(self, serial: int) -> None:
        from world.mesh_utils import _bulk_destroy_subtree_entities

        root = self._live.pop(serial)[0]
        root.enabled = False
        _bulk_destroy_subtree_entities([root], recursive=True)

    def clear(self) -> None:
        for serial in list(self._live):
            self._drop(serial)
