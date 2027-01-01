"""The Host's black-sailed ships off Coral Cove (`core/host_war.py`).

Ships follow `SEA_LANE` in, lie off the beach while their force is ashore, and put out to sea again once it is over.
Each ship is one batched mesh. The bow points along local +Z and the waterline is at y = 0.
"""
from __future__ import annotations

import math
from typing import Any

from core.host_war import lane_xz
from world.frontier_outposts_visuals import BONE_PALE, IRON_DARK, ROPE_HEMP, BoxSpec, _spec

SHOW_RANGE: float = 105.0
DEPART_SECONDS: float = 40.0
WATER_Y: float = -0.22
_HULL = (58, 42, 38)
_HULL_DARK = (40, 30, 30)
_DECK = (104, 76, 54)
_SAIL = (34, 32, 40)
_SAIL_EDGE = (52, 48, 58)
_BLOOD = (196, 48, 40)
_GRAND_BERTHS: tuple[tuple[float, float], ...] = ((0.0, 0.0), (-5.5, -6.0), (5.5, -7.5))     # (sideways, along)


def ship_boxes() -> list[BoxSpec]:
    b: list[BoxSpec] = [
        _spec((0.0, 0.05, -0.3), (2.10, 0.90, 7.60), _HULL_DARK),
        _spec((0.0, 0.78, -0.3), (2.50, 0.62, 7.90), _HULL),
        _spec((0.0, 1.12, -0.3), (2.16, 0.10, 7.50), _DECK),
        _spec((-1.27, 1.30, -0.3), (0.16, 0.46, 7.94), _HULL_DARK),
        _spec((1.27, 1.30, -0.3), (0.16, 0.46, 7.94), _HULL_DARK),
        _spec((0.0, 0.72, 4.00), (1.80, 0.90, 0.90), _HULL),                       # stepped bow and ram
        _spec((0.0, 0.84, 4.72), (1.06, 1.02, 0.74), _HULL),
        _spec((0.0, 0.96, 5.30), (0.46, 1.10, 0.60), _HULL_DARK),
        _spec((0.0, 0.40, 5.86), (0.26, 0.26, 0.90), IRON_DARK),
        _spec((0.0, 1.72, 5.46), (0.54, 0.46, 0.52), BONE_PALE),                   # skull figurehead
        _spec((-0.14, 1.76, 5.73), (0.13, 0.13, 0.05), (24, 18, 18)),
        _spec((0.14, 1.76, 5.73), (0.13, 0.13, 0.05), (24, 18, 18)),
        _spec((0.0, 1.66, -3.55), (2.44, 1.10, 1.50), _HULL),                      # stern castle
        _spec((0.0, 2.26, -3.55), (2.66, 0.12, 1.70), _DECK),
        _spec((0.0, 2.50, -4.34), (2.60, 0.40, 0.12), _HULL_DARK),
        _spec((0.0, 4.10, 0.50), (0.26, 6.10, 0.26), _HULL_DARK),                  # mast, yards and sail
        _spec((0.0, 6.20, 0.58), (4.30, 0.16, 0.18), _HULL_DARK),
        _spec((0.0, 2.62, 0.58), (3.90, 0.14, 0.16), _HULL_DARK),
        _spec((0.0, 5.50, 0.78), (4.00, 1.24, 0.10), _SAIL),
        _spec((0.0, 4.35, 0.94), (3.84, 1.16, 0.10), _SAIL),
        _spec((0.0, 3.22, 0.80), (3.64, 1.14, 0.10), _SAIL_EDGE),
        _spec((0.0, 7.00, 0.10), (0.06, 0.40, 1.00), _BLOOD),                      # pennant
    ]
    for side in (-1.0, 1.0):                                                       # the Host's mark: two fangs under a bar
        for face in (0.0, -0.16):
            z = 1.02 + face * 1.0
            b.append(_spec((side * 0.62, 4.28, z), (0.34, 0.92, 0.06), _BLOOD, (0.0, 0.0, side * 14.0)))
        b.append(_spec((side * 1.02, 3.60, -1.10), (0.05, 5.10, 0.05), ROPE_HEMP, (0.0, 0.0, side * 11.0)))
        for i in range(5):                                                         # shields along the rail
            b.append(_spec((side * 1.40, 1.30, 2.60 - i * 1.15), (0.10, 0.60, 0.60), _BLOOD if i % 2 else IRON_DARK))
    b.append(_spec((0.0, 4.92, 1.02), (1.90, 0.22, 0.06), _BLOOD))
    b.append(_spec((0.0, 4.92, 0.86), (1.90, 0.22, 0.06), _BLOOD))
    return b


class HostFleetVisuals:
    def __init__(self, parent: Any) -> None:
        self._parent = parent
        self._ships: list[Any] = []
        self._progress = -1.0                 # last place on the sea lane; < 0: no fleet was seen
        self._count = 1

    def _build(self) -> Any:
        from ursina import Entity, color
        from ursina.shaders import lit_with_shadows_shader

        from world.mesh_utils import batch_static_bucket

        root = Entity(parent=self._parent)
        for pos, scale, rgb, rot, _em, _tag in ship_boxes():
            ent = Entity(parent=root, model="cube", position=pos, scale=scale, color=color.rgb32(*rgb), shader=lit_with_shadows_shader)
            if any(rot):
                ent.rotation = rot
        batch_static_bucket(root)
        return root

    def sync(self, progress: float | None, grand: bool, player: tuple[float, float], time_s: float, dt: float) -> None:
        """`progress` (0..1) along the sea lane, or None when no fleet is out."""
        leaving = progress is None
        if progress is not None:
            self._progress, self._count = progress, 3 if grand else 1
        elif self._progress >= 0.0:
            self._progress -= dt / DEPART_SECONDS
        x, z, facing = lane_xz(self._progress)
        if self._progress < 0.0 or math.hypot(x - player[0], z - player[1]) > SHOW_RANGE:
            if leaving:
                self._progress = -1.0
            self._drop()
            return
        if len(self._ships) != self._count:
            self._drop()
            self._ships = [self._build() for _ in range(self._count)]
        r = math.radians(facing)
        for i, ship in enumerate(self._ships):
            side, along = _GRAND_BERTHS[i]
            ship.position = (x + side * math.cos(r) + along * math.sin(r),
                             WATER_Y + math.sin(time_s * 0.9 + i * 1.7) * 0.07,
                             z - side * math.sin(r) + along * math.cos(r))
            ship.rotation = (math.sin(time_s * 0.7 + i) * 1.2, facing + (180.0 if leaving else 0.0), math.sin(time_s * 0.8 + i * 2.0) * 2.0)

    def _drop(self) -> None:
        if not self._ships:
            return
        from world.mesh_utils import _bulk_destroy_subtree_entities

        for s in self._ships:
            s.enabled = False
        _bulk_destroy_subtree_entities(self._ships, recursive=True)
        self._ships = []

    def clear(self) -> None:
        self._progress = -1.0
        self._drop()
