"""Engine-agnostic Zone Registry unifying overworld, dungeon, and enterable building specs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ZoneSpec:
    """Declarative specification for a playable zone (overworld, tomb, or enterable building)."""

    zone_id: str
    data: Any
    scene: Any = None
    scene_factory: Callable[[], Any] | None = None
    unload_on_exit: bool = False
    on_unload: Callable[[], None] | None = None
    is_safe_zone: bool = True
    entry_spawn: tuple[float, float, float] | None = None
    exit_pos_fn: Callable[[], tuple[float, float, float]] | None = None
    exit_cam_yaw: float | None = None  # Optional override for 3rd-person/isometric camera on exit
    landmark_id: str | None = None
    enter_toast: str = ""
    exit_toast: str = ""
    history_entry: str = ""
    loading_label: str = ""
    display_name: str = ""
    no_map_toast: str = ""
    on_enter: Callable[[], None] | None = None
    on_exit: Callable[[], None] | None = None
    sun_rgb: tuple[int, int, int] = (232, 224, 210)
    ambient_rgb: tuple[int, int, int] = (150, 145, 138)


class ZoneRegistry:
    """Central registry of all playable zones supporting lazy scene construction and unload-on-exit."""

    def __init__(self) -> None:
        self._zones: dict[str, ZoneSpec] = {}
        self._scenes: dict[str, Any] = {}

    def register(self, spec: ZoneSpec) -> None:
        self._zones[spec.zone_id] = spec
        if spec.scene is not None:
            self._scenes[spec.zone_id] = spec.scene
        else:
            self._scenes.pop(spec.zone_id, None)

    def get(self, zone_id: str) -> ZoneSpec | None:
        return self._zones.get(zone_id)

    def is_scene_loaded(self, zone_id: str) -> bool:
        return self._scenes.get(zone_id) is not None

    def get_scene(self, zone_id: str, *, create: bool = True) -> Any:
        """Return the loaded scene for `zone_id`, lazily constructing it via `scene_factory` if needed."""
        sc = self._scenes.get(zone_id)
        if sc is not None or not create:
            return sc
        spec = self._zones.get(zone_id)
        if spec is None:
            return None
        if spec.scene_factory is not None:
            sc = spec.scene_factory()
            self._scenes[zone_id] = sc
            return sc
        return spec.scene

    def unload_scene(self, zone_id: str) -> bool:
        """Destroy and release the loaded scene for `zone_id`, keeping its lightweight `*WorldData` intact."""
        sc = self._scenes.pop(zone_id, None)
        if sc is None:
            return False
        spec = self._zones.get(zone_id)
        if spec is not None and spec.on_unload is not None:
            spec.on_unload()
        if hasattr(sc, "destroy"):
            sc.destroy()
        elif hasattr(sc, "set_active"):
            sc.set_active(False)
        elif hasattr(sc, "root"):
            sc.root.enabled = False
        from world.mesh_utils import flush_panda_state_caches

        flush_panda_state_caches(flush_geom_cache=True)
        return True

    def is_safe_zone(self, zone_id: str) -> bool:
        spec = self._zones.get(zone_id)
        return bool(spec.is_safe_zone) if spec is not None else False

    def active_world(self, zone_id: str, tomb_active_world: Any = None) -> Any:
        if zone_id == "tomb" and tomb_active_world is not None:
            return tomb_active_world
        spec = self._zones.get(zone_id)
        if spec is not None:
            return spec.data
        ow = self._zones.get("overworld")
        return ow.data if ow is not None else None

    def set_only_active_scene(self, active_zone_id: str) -> Any:
        """Enable `active_zone_id`'s scene (lazy-building if needed) and deactivate or unload all other scenes."""
        active_sc = self.get_scene(active_zone_id, create=True)
        for zid, spec in self._zones.items():
            if zid == active_zone_id:
                continue
            if not self.is_scene_loaded(zid):
                continue
            if spec.unload_on_exit:
                self.unload_scene(zid)
                continue
            sc = self._scenes.get(zid)
            if sc is None:
                continue
            if hasattr(sc, "set_active"):
                sc.set_active(False)
            elif hasattr(sc, "root"):
                sc.root.enabled = False
        if active_sc is not None:
            if hasattr(active_sc, "set_active"):
                active_sc.set_active(True)
            elif hasattr(active_sc, "root"):
                active_sc.root.enabled = True
        return active_sc


def resolve_overworld_map_coords(
    current_zone: str,
    zone_spec: ZoneSpec | None,
    player_x: float,
    player_y: float,
    player_z: float,
    player_facing_deg: float,
    terrain_height_fn: Callable[[float, float], float] | None = None,
) -> tuple[float, float, float, float, str | None]:
    """Return `(x, y, z, facing_deg, location_label)` for the Overworld Map.

    In the overworld this is the live player pose with `location_label=None`.
    Inside a building whose `ZoneSpec` defines `exit_pos_fn`, it resolves to the
    building's overworld entrance coordinates and its `display_name` so the full
    overworld map pins the player at the building rather than local `(0, 0)`.
    """
    if current_zone != "overworld" and zone_spec is not None and zone_spec.exit_pos_fn is not None:
        ox, oz, ofacing = zone_spec.exit_pos_fn()
        ox_f, oz_f, of_f = float(ox), float(oz), float(ofacing)
        oy_f = float(terrain_height_fn(ox_f, oz_f)) if terrain_height_fn is not None else 0.0
        label = zone_spec.display_name or current_zone.replace("_", " ").title()
        return (ox_f, oy_f, oz_f, of_f, label)
    return (float(player_x), float(player_y), float(player_z), float(player_facing_deg), None)
