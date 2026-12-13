"""Depth-tested, constant-screen-size world-space plates (nameplates & speech bubbles).

A plate is an Entity parented to ``scene`` whose children are authored in camera.ui units
(screen height == 1.0). Each frame :func:`anchor_plate` places it at a world point, billboards it
to the camera and rescales it so it keeps a constant on-screen size. Because the plate lives in
the 3D scene with depth *testing* on (depth writes off), the GPU hides it behind buildings, tents
and other opaque geometry exactly like the models, at essentially zero CPU cost.
"""
from __future__ import annotations

import math

from panda3d.core import Point2, Point3
from ursina import Entity, Vec3, camera, scene

# Pull the plate toward the camera (along the view ray, so screen position is unchanged) so the
# NPC's own hat/head never clips through it.
_PLATE_PULL = 0.6


def make_plate() -> Entity:
    plate = Entity(parent=scene)
    plate.setBillboardPointEye()
    return plate


def plate_layer(ent: Entity, order: int) -> Entity:
    """Fixed draw bin for stable ordering, but depth TEST on so world geometry occludes it."""
    ent.setBin("fixed", order)
    ent.setDepthTest(True)
    ent.setDepthWrite(False)
    ent.setFogOff()
    ent.setLightOff()
    return ent


def anchor_plate(plate: Entity, world_pos: Vec3) -> tuple[float, float] | None:
    """Place/scale ``plate`` at ``world_pos``. Returns (0.0, 0.0) local offset, or None if the
    point is behind the camera / off-screen (caller should hide the plate)."""
    p_cam = camera.get_relative_point(scene, Point3(world_pos.x, world_pos.y, world_pos.z))
    if p_cam.z <= 0.35:
        return None
    p2d = Point2()
    if not camera.lens.project(p_cam, p2d):
        return None
    if abs(p2d.x) > 1.05 or abs(p2d.y) > 1.05:
        return None
    dist = math.sqrt(p_cam.x * p_cam.x + p_cam.y * p_cam.y + p_cam.z * p_cam.z)
    pull = min(_PLATE_PULL, dist * 0.5)
    k = (dist - pull) / dist
    depth = p_cam.z * k
    vfov = float(camera.lens.get_fov()[1])
    scale = 2.0 * depth * math.tan(math.radians(vfov) * 0.5)
    cam_pos = camera.world_position
    plate.world_position = Vec3(
        cam_pos.x + (world_pos.x - cam_pos.x) * k,
        cam_pos.y + (world_pos.y - cam_pos.y) * k,
        cam_pos.z + (world_pos.z - cam_pos.z) * k,
    )
    plate.scale = scale
    return (0.0, 0.0)


class PlateGroup(Entity):
    """Drop-in replacement for the old camera.ui nameplate root: toggling ``enabled`` also
    shows/hides every registered world-space plate."""

    def __init__(self, **kwargs) -> None:
        self._plates: list[Entity] = []
        super().__init__(**kwargs)

    def add_plate(self, plate: Entity) -> None:
        self._prune()
        self._plates.append(plate)
        plate.enabled = bool(self.enabled)

    def remove_plate(self, plate: Entity) -> None:
        """Forget a plate (call before/after destroying it)."""
        self._plates = [p for p in self._plates if p is not plate]

    def _prune(self) -> None:
        """Drop plates whose NodePath was destroyed (toggling those raises an AssertionError)."""
        self._plates = [p for p in self._plates if not p.is_empty()]

    def _get_enabled(self) -> bool:
        return Entity.enabled.fget(self)

    def _set_enabled(self, value: bool) -> None:
        Entity.enabled.fset(self, value)
        if hasattr(self, "_plates"):
            self._prune()
        for p in getattr(self, "_plates", ()):
            p.enabled = bool(value)

    enabled = property(_get_enabled, _set_enabled)


_active_plate: Entity | None = None


def set_active_plate(plate: Entity | None) -> None:
    """Select the plate that :func:`anchor_active` positions (set per-visual before its update)."""
    global _active_plate
    _active_plate = plate


def anchor_active(world_pos: Vec3) -> tuple[float, float] | None:
    """Anchor the currently active plate; None when no plate is active or the point is off-screen."""
    if _active_plate is None:
        return None
    return anchor_plate(_active_plate, world_pos)
