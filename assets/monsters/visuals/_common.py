"""Shared Ursina UI projection, layering helpers, and compact humanoid base rig."""
from __future__ import annotations

import math
from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from ui.world_plate import anchor_active, plate_layer


def _world_to_ui(world_pos: Vec3) -> tuple[float, float] | None:
    p_cam = camera.get_relative_point(scene, Point3(world_pos.x, world_pos.y, world_pos.z))
    if p_cam.z <= 0.35:
        return None
    p2d = Point2()
    if not camera.lens.project(p_cam, p2d):
        return None
    if abs(p2d.x) > 1.05 or abs(p2d.y) > 1.05:
        return None
    return (float(p2d.x) * window.aspect_ratio * 0.5, float(p2d.y) * 0.5)


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def _plate_layer(ent: Entity, order: int) -> Entity:
    """Depth-tested world-space plate layer (see ui/world_plate.py)."""
    return plate_layer(ent, order)


def _world_to_plate(world_pos: Vec3) -> tuple[float, float] | None:
    """Anchor the active monster plate at ``world_pos``; returns local (0, 0) or None if off-screen."""
    return anchor_active(world_pos)


def _set_enabled(ent: Entity, vis: bool) -> None:
    if ent.enabled != vis:
        ent.enabled = vis


class _PartBuilder:
    """`_part` for visuals that rig cubes under `self.body_pivot` and tint the lit ones via `self._parts`."""

    def _part(self, pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False) -> Entity:
        ent = Entity(
            parent=par or self.body_pivot,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )
        if not emissive:
            self._parts.append((ent, rgb))
        return ent


class _CompactHumanoidVisual(_PartBuilder):
    """Shared animation, hit-flash/enrage tinting, and overhead HP bar base for blocky tomb humanoids/undead."""

    _HP_Y: float = 2.18
    _SHADOW_SZ: float = 0.86

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity, label_rgb: tuple[int, int, int] = (236, 240, 248)) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.7 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.66, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.66, 0.0))
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.44, 0.0))
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 1.28, 0.0))
        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.28, 0.0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(self._SHADOW_SZ, 0.03, self._SHADOW_SZ),
            color=color.rgba32(18, 16, 14, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(*label_rgb), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def _animate_custom(self, time_s: float, stride: float) -> None:
        pass

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Compact Humanoid for this frame: walk cycle, attack swing, hit flash, enrage tint, health bar, nameplate."""
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.42)
            self.body_pivot.rotation_x = 88.0 * fall
            self.body_pivot.y = -0.30 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.045
        self.body_pivot.rotation_z = stride * 4.5
        self.leg_l.rotation_x = stride * 28.0
        self.leg_r.rotation_x = -stride * 28.0
        self.head_pivot.rotation_z = math.sin(time_s * 1.6 + self._phase) * 3.0

        cast_t = max(float(getattr(m, "cast_anim_timer", 0.0)), float(getattr(m, "buff_cast_anim_timer", 0.0)))
        if cast_t > 0.0:
            self.arm_r.rotation_x = -125.0 + math.sin(time_s * 14.0) * 10.0
            self.arm_l.rotation_x = -85.0
        elif m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.32)) * math.pi)
            self.arm_r.rotation_x = -35.0 - 85.0 * p
            self.arm_l.rotation_x = -18.0 + 22.0 * p
        else:
            self.arm_l.rotation_x = -stride * 22.0
            self.arm_r.rotation_x = stride * 22.0 - 18.0
        self._animate_custom(time_s, stride)

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(255, 255, 255)
                elif enraged:
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.2 + 35)), int(rgb[1] * 0.65), int(rgb[2] * 0.65))
                else:
                    ent.color = color.rgb32(*rgb)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_plate(Vec3(m.x, m.y + self._HP_Y, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.13 * ratio
                self.hp_fill.scale = (max(0.0001, fw), 0.010)
                self.hp_fill.position = (ux - (0.13 - fw) * 0.5, uy)
                lbl = f"{m.name}  {m.hp}/{m.max_hp}"
                if lbl != self._last_label:
                    self._last_label = lbl
                    self.label_text.text = lbl
                self.label_text.position = (ux, uy + 0.022)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
