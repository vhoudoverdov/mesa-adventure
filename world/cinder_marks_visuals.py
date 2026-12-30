"""Live overworld side of the Ward War: the growing Outskirts camp and Wyrdstone beacons.

Reads `core/cinder_wards.py` twice a second. Everything is unloaded until the player first comes near Cinderstead.
"""
from __future__ import annotations

import math
from typing import Any, Callable

from world import cinder_marks_data as cmd
from world.living_marks_visuals import build_clusters
from world.overworld_data import CINDERSTEAD_OUTSKIRTS_CENTER

BUILD_RADIUS = 110.0


class CinderMarksVisual:
    def __init__(self, parent: Any, height_fn: Callable[[float, float], float], world: Any) -> None:
        self._parent = parent
        self._height = height_fn
        self._world = world
        self._tier = -1
        self._camp: list[Any] = []
        self._colliders: list[Any] = []
        self._beacons: dict[str, Any] = {}
        self._timer = 0.0
        self._near = False

    def sync_camp(self, tier: int) -> None:
        """Rebuild the camp's props and colliders for `tier`."""
        from ursina import destroy

        if tier == self._tier:
            return
        self._tier = tier
        for ent in self._camp:
            destroy(ent)
        for col in self._colliders:
            self._world.remove_collider(col)
        self._camp = [
            build_clusters(self._parent, self._height, ((0.0, 0.0, boxes),), x, z, yaw, f"cinder_camp_{key}")
            for key, x, z, yaw, boxes in cmd.camp_props(tier)
        ]
        self._colliders = [self._world.add_collider(x, z, r) for x, z, r in cmd.camp_colliders(tier)]

    def _sync_beacons(self, sight: bool) -> None:
        """Thin shafts of light over the area's Wyrdstone veins, for a player whose pack hums."""
        from ursina import Entity, color
        from ursina.shaders import unlit_shader

        for dep in self._world.ore_deposits:
            if dep.biome != "cinderstead":
                continue
            show = sight and not dep.is_depleted
            ent = self._beacons.get(dep.id)
            if ent is None:
                if not show:
                    continue
                ent = self._beacons[dep.id] = Entity(
                    parent=self._parent, model="cube", position=(dep.x, dep.y + 5.4, dep.z), scale=(0.16, 8.0, 0.16),
                    color=color.rgba32(150, 255, 118, 110), shader=unlit_shader, unlit=True,
                )
            if ent.enabled != show:
                ent.enabled = show

    def update(self, dt: float, px: float, pz: float, sim: Any, *, wyrd_sight: bool = False) -> None:
        self._timer -= dt
        if self._timer <= 0.0:
            self._timer = 0.5
            ox, oz = CINDERSTEAD_OUTSKIRTS_CENTER
            near = math.hypot(px - ox, pz - oz) < BUILD_RADIUS
            if near:
                self.sync_camp(sim.camp_tier)
            if near != self._near:
                self._near = near
                for ent in self._camp:
                    ent.enabled = near
            self._sync_beacons(near and wyrd_sight)
