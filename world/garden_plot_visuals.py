"""Ursina visuals for Bramwell's herb bed (`core.garden_plot`): a timber frame, tilled soil and the crop."""
from __future__ import annotations

from ursina import Entity, color, destroy
from ursina.shaders import lit_with_shadows_shader

from assets.professions.herbalism import HERB_BY_ID
from assets.professions.herbalism_visuals import create_herb_entity
from core.garden_plot import BED_HALF_X, BED_HALF_Z
from world.cemetery_data import gate_leaf_yaw
from world.garden_fence import (
    CENTER,
    FENCE_HALF_X,
    GATE_HINGE_Z,
    GATE_LEAF_LEN,
    POST,
    fence_runs,
    post_positions,
)

TIMBER = (112, 76, 46)
SOIL = (84, 58, 38)
FURROW = (64, 44, 30)

RAIL_T = 0.14
RAIL_TOP = 0.22  # above the highest ground under the bed
SOIL_TOP = 0.16
# stage -> plant scale (sprout, half grown, ripe)
STAGE_SCALE: dict[int, float] = {1: 0.35, 2: 0.65, 3: 1.0}


def bed_boxes() -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int]]]:
    """`(centre, size, rgb)` of the static bed, relative to the ground at its centre."""
    hx, hz, t = BED_HALF_X, BED_HALF_Z, RAIL_T
    height = RAIL_TOP + 0.30  # sunk into the ground so slopes never show a gap
    mid = RAIL_TOP - height * 0.5
    boxes = [
        # Long rails run the full width; the short rails butt between them.
        ((0.0, mid, hz - t * 0.5), (hx * 2, height, t), TIMBER),
        ((0.0, mid, -hz + t * 0.5), (hx * 2, height, t), TIMBER),
        ((hx - t * 0.5, mid, 0.0), (t, height, (hz - t) * 2), TIMBER),
        ((-hx + t * 0.5, mid, 0.0), (t, height, (hz - t) * 2), TIMBER),
        ((0.0, SOIL_TOP - 0.18, 0.0), ((hx - t) * 2, 0.36, (hz - t) * 2), SOIL),
    ]
    for dz in (-0.34, 0.0, 0.34):
        boxes.append(((0.0, SOIL_TOP + 0.01, dz), ((hx - t) * 2 - 0.12, 0.05, 0.12), FURROW))
    return boxes


class GardenBedVisual:
    def __init__(self, x: float, y: float, z: float, parent: Entity) -> None:
        self.root = Entity(parent=parent, position=(x, y, z))
        for pos, size, rgb in bed_boxes():
            Entity(
                parent=self.root,
                model="cube",
                position=pos,
                scale=size,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
        self._crop: Entity | None = None
        self._key: tuple[str, int] = ("", 0)

    def sync(self, herb_id: str, stage: int) -> None:
        """Rebuild the crop only when the planted herb or its stage changes."""
        if (herb_id, stage) == self._key:
            return
        self._key = (herb_id, stage)
        if self._crop is not None:
            destroy(self._crop)
            self._crop = None
        if stage <= 0:
            return
        self._crop = Entity(parent=self.root, y=SOIL_TOP + 0.03)
        for dx in (-0.55, 0.0, 0.55):
            ent, _ = create_herb_entity(HERB_BY_ID[herb_id], parent=self._crop, scale=STAGE_SCALE[stage], is_shiny=False)
            ent.position = (dx, 0.0, 0.0)


WOOD = (108, 72, 46)  # weathered post-and-rail timber
RAIL_HEIGHTS = (0.36, 0.72)
POST_HEIGHT = 1.05


def _box(parent: Entity, pos, scale, rgb) -> None:
    Entity(parent=parent, model="cube", position=pos, scale=scale, color=color.rgb32(*rgb), shader=lit_with_shadows_shader)


class GardenFenceVisual:
    """Posts, rails and the two swinging gate leaves; `height_fn` keeps each run on the ground."""

    SWING_DEG_PER_S = 120.0

    def __init__(self, parent: Entity, height_fn, is_open: bool) -> None:
        cx, cz = CENTER

        def ground(lx: float, lz: float) -> float:
            return float(height_fn(cx + lx, cz + lz))

        base = ground(-FENCE_HALF_X, 0.0)
        self.root = Entity(parent=parent, position=(cx, base, cz))
        for lx, lz in post_positions():
            y = ground(lx, lz) - base
            _box(self.root, (lx, y + POST_HEIGHT * 0.5 - 0.1, lz), (POST, POST_HEIGHT + 0.2, POST), WOOD)
        for (ax, az), (bx, bz) in fence_runs():
            y = (ground(ax, az) + ground(bx, bz)) * 0.5 - base
            along_x = az == bz
            span = abs(bx - ax if along_x else bz - az) - POST + 0.04
            for h in RAIL_HEIGHTS:
                size = (span, 0.14, 0.12) if along_x else (0.12, 0.14, span)
                _box(self.root, ((ax + bx) * 0.5, y + h, (az + bz) * 0.5), size, WOOD)
        # Same frame as the cemetery gate, turned 180 degrees so it faces the inn.
        gate = Entity(parent=self.root, position=(-FENCE_HALF_X, 0.0, 0.0), rotation_y=180.0)
        self.leaves: list[tuple[float, Entity]] = []
        for side in (-1.0, 1.0):
            leaf = Entity(parent=gate, position=(0.0, 0.0, side * GATE_HINGE_Z), rotation_y=gate_leaf_yaw(side, is_open))
            self.leaves.append((side, leaf))
            for h in RAIL_HEIGHTS:
                _box(leaf, (-GATE_LEAF_LEN * 0.5 - 0.02, h, 0.0), (GATE_LEAF_LEN, 0.11, 0.07), WOOD)
            for px in (-0.20, -GATE_LEAF_LEN + 0.04):
                _box(leaf, (px, 0.52, 0.0), (0.09, 0.66, 0.10), WOOD)

    def update(self, dt: float, is_open: bool) -> None:
        step = self.SWING_DEG_PER_S * dt
        for side, leaf in self.leaves:
            delta = gate_leaf_yaw(side, is_open) - leaf.rotation_y
            if abs(delta) > 0.01:
                leaf.rotation_y += max(-step, min(step, delta))

