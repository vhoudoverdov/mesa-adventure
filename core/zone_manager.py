"""Engine-agnostic Zone Registry unifying overworld, dungeon, and enterable building specs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ZoneSpec:
    """Declarative specification for a playable zone (overworld, tomb, or enterable building)."""

    zone_id: str
    data: Any
    scene: Any
    is_safe_zone: bool = True
    entry_spawn: tuple[float, float, float] | None = None
    exit_pos_fn: Callable[[], tuple[float, float, float]] | None = None
    exit_cam_yaw: float | None = None  # Optional override for 3rd-person/isometric camera on exit
    landmark_id: str | None = None
    enter_toast: str = ""
    exit_toast: str = ""
    history_entry: str = ""
    sun_rgb: tuple[int, int, int] = (232, 224, 210)
    ambient_rgb: tuple[int, int, int] = (150, 145, 138)


class ZoneRegistry:
    """Central registry of all playable zones so adding a new building doesn't duplicate enter/exit glue."""

    def __init__(self) -> None:
        self._zones: dict[str, ZoneSpec] = {}

    def register(self, spec: ZoneSpec) -> None:
        self._zones[spec.zone_id] = spec

    def get(self, zone_id: str) -> ZoneSpec | None:
        return self._zones.get(zone_id)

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

    def set_only_active_scene(self, active_zone_id: str) -> None:
        """Enable `active_zone_id`'s scene and cleanly deactivate all other registered scenes."""
        for zid, spec in self._zones.items():
            sc = spec.scene
            if sc is None:
                continue
            want = zid == active_zone_id
            if hasattr(sc, "set_active"):
                sc.set_active(want)
            elif hasattr(sc, "root"):
                sc.root.enabled = want
