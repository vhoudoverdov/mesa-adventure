"""Animated overhead white thought bubble with blocky profession icons (Fishing / Mining / Herbalism)."""
from __future__ import annotations

import math

from panda3d.core import Point2, Point3
from ursina import Entity, Vec3, camera, color, scene, window


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def _project_to_ui(world_pos: Vec3) -> tuple[float, float] | None:
    p_cam = camera.get_relative_point(scene, Point3(world_pos.x, world_pos.y, world_pos.z))
    if p_cam.z <= 0.35:
        return None
    p2d = Point2()
    if not camera.lens.project(p_cam, p2d):
        return None
    if abs(p2d.x) > 1.05 or abs(p2d.y) > 1.05:
        return None
    return (float(p2d.x) * float(window.aspect_ratio) * 0.5, float(p2d.y) * 0.5)


class ProfessionThoughtBubble:
    """Floating white thought bubble above the explorer's head showing a Fishing or Mining icon."""

    def __init__(self, parent: Entity) -> None:
        self.root = Entity(parent=parent, enabled=False)
        self.bubble_pivot = Entity(parent=self.root)
        self._kind: str | None = None
        self._pop_t: float = 0.0

        outline = color.rgba32(24, 28, 38, 220)
        white = color.rgb32(252, 250, 244)

        # Two trailing thought dots leading up from the explorer's hat
        for dx, dy, sz in ((-0.012, -0.056, 0.011), (-0.005, -0.041, 0.016)):
            _ui_layer(Entity(parent=self.bubble_pivot, model="quad", position=(dx, dy), scale=(sz + 0.004, sz + 0.004), color=outline), 20)
            _ui_layer(Entity(parent=self.bubble_pivot, model="quad", position=(dx, dy), scale=(sz, sz), color=white), 21)

        # Rounded blocky white cloud body (outline + crisp white inner puffs)
        cloud_parts = (
            (0.0, 0.0, 0.088, 0.058),
            (0.0, 0.0, 0.068, 0.072),
            (-0.026, 0.006, 0.046, 0.048),
            (0.026, 0.004, 0.046, 0.048),
            (0.0, 0.014, 0.052, 0.048),
        )
        for cx, cy, sw, sh in cloud_parts:
            _ui_layer(Entity(parent=self.bubble_pivot, model="quad", position=(cx, cy), scale=(sw + 0.006, sh + 0.006), color=outline), 20)
        for cx, cy, sw, sh in cloud_parts:
            _ui_layer(Entity(parent=self.bubble_pivot, model="quad", position=(cx, cy), scale=(sw, sh), color=white), 22)

        # --- FISHING ICON: angled wooden fishing rod + line + red-and-white bobber ---
        self.fishing_icon = Entity(parent=self.bubble_pivot, enabled=False)
        # Rod shaft (angled up-right)
        _ui_layer(Entity(parent=self.fishing_icon, model="quad", position=(-0.006, 0.002), scale=(0.050, 0.0065), rotation_z=-42, color=color.rgb32(138, 86, 46)), 25)
        # Rod handle grip
        _ui_layer(Entity(parent=self.fishing_icon, model="quad", position=(-0.021, -0.012), scale=(0.016, 0.0095), rotation_z=-42, color=color.rgb32(82, 52, 32)), 26)
        # Reel nub
        _ui_layer(Entity(parent=self.fishing_icon, model="quad", position=(-0.012, -0.012), scale=(0.009, 0.009), color=color.rgb32(104, 118, 138)), 26)
        # Hanging fishing line
        _ui_layer(Entity(parent=self.fishing_icon, model="quad", position=(0.015, 0.004), scale=(0.0028, 0.028), color=color.rgb32(82, 168, 212)), 25)
        # Classic red-and-white bobber at end of line
        _ui_layer(Entity(parent=self.fishing_icon, model="quad", position=(0.015, -0.010), scale=(0.013, 0.0075), color=color.rgb32(224, 52, 48)), 26)
        _ui_layer(Entity(parent=self.fishing_icon, model="quad", position=(0.015, -0.0165), scale=(0.013, 0.0065), color=color.rgb32(236, 240, 248)), 26)

        # --- MINING ICON: classic blocky pickaxe with one continuous forged steel arch head ---
        self.mining_icon = Entity(parent=self.bubble_pivot, enabled=False)
        _ui_layer(Entity(parent=self.mining_icon, model="quad", position=(-0.005, -0.005), scale=(0.048, 0.0075), rotation_z=-45, color=color.rgb32(138, 86, 46)), 25)
        _ui_layer(Entity(parent=self.mining_icon, model="quad", position=(0.010, 0.010), scale=(0.039, 0.0095), rotation_z=45, color=color.rgb32(142, 158, 182)), 26)
        _ui_layer(Entity(parent=self.mining_icon, model="quad", position=(0.011, 0.011), scale=(0.012, 0.012), rotation_z=45, color=color.rgb32(72, 84, 102)), 27)
        _ui_layer(Entity(parent=self.mining_icon, model="quad", position=(-0.007, 0.020), scale=(0.014, 0.0085), rotation_z=18, color=color.rgb32(198, 214, 232)), 26)
        _ui_layer(Entity(parent=self.mining_icon, model="quad", position=(0.020, -0.007), scale=(0.0085, 0.014), rotation_z=-18, color=color.rgb32(198, 214, 232)), 26)

        # --- HERBALISM ICON: blocky emerald leaf + stem + bright vein highlight ---
        self.herbalism_icon = Entity(parent=self.bubble_pivot, enabled=False)
        # Stem (bottom-left to center)
        _ui_layer(Entity(parent=self.herbalism_icon, model="quad", position=(-0.014, -0.012), scale=(0.022, 0.0055), rotation_z=-42, color=color.rgb32(62, 118, 56)), 25)
        # Broad leafy blade (angled up-right)
        _ui_layer(Entity(parent=self.herbalism_icon, model="quad", position=(0.004, 0.004), scale=(0.036, 0.022), rotation_z=-38, color=color.rgb32(58, 168, 76)), 26)
        # Pointed leaf tip
        _ui_layer(Entity(parent=self.herbalism_icon, model="quad", position=(0.018, 0.014), scale=(0.016, 0.014), rotation_z=-38, color=color.rgb32(78, 196, 92)), 26)
        # Bright central leaf vein
        _ui_layer(Entity(parent=self.herbalism_icon, model="quad", position=(0.005, 0.005), scale=(0.028, 0.0038), rotation_z=-38, color=color.rgb32(174, 238, 132)), 27)
        # Small blossom accent bud
        _ui_layer(Entity(parent=self.herbalism_icon, model="quad", position=(-0.014, 0.014), scale=(0.010, 0.010), color=color.rgb32(252, 206, 68)), 27)

    def update(
        self,
        dt: float,
        time_s: float,
        kind: str | None,
        player_pos: tuple[float, float, float],
        *,
        first_person: bool = False,
    ) -> None:
        """Show/hide and animate the overhead profession thought bubble ('fishing' | 'mining' | 'herbalism' | None)."""
        if kind not in ("fishing", "mining", "herbalism"):
            self._kind = None
            self._pop_t = 0.0
            if self.root.enabled:
                self.root.enabled = False
            return

        if self._kind != kind:
            self._kind = kind
            self._pop_t = 0.0
            self.fishing_icon.enabled = (kind == "fishing")
            self.mining_icon.enabled = (kind == "mining")
            self.herbalism_icon.enabled = (kind == "herbalism")

        if first_person:
            ux, uy = 0.0, 0.25
        else:
            px, py, pz = player_pos
            proj = _project_to_ui(Vec3(px, py + 2.38, pz))
            if proj is None:
                self.root.enabled = False
                return
            ux, uy = proj

        if not self.root.enabled:
            self.root.enabled = True

        self._pop_t = min(1.0, self._pop_t + dt * 5.5)
        # Elastic pop-in curve (0 -> ~1.08 -> 1.0) + gentle idle float
        pop_scale = 1.0 + 0.14 * math.sin(self._pop_t * math.pi) if self._pop_t < 1.0 else 1.0
        if self._pop_t < 0.35:
            pop_scale = (self._pop_t / 0.35) * 1.06
        bob_y = math.sin(time_s * 3.8) * 0.006

        self.root.position = (ux, uy + bob_y)
        self.bubble_pivot.scale = (pop_scale, pop_scale, 1.0)
