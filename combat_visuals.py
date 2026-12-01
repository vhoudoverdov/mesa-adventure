"""Ursina 3D visuals for Monsters (cartoony Skeleton), Weapons (Short Sword), slash FX, and HP/damage UI."""
from __future__ import annotations

import math
from dataclasses import dataclass

from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from combat import CombatController, CombatEvent, Monster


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


def _set_enabled(ent: Entity, vis: bool) -> None:
    if ent.enabled != vis:
        ent.enabled = vis


class SkeletonVisual:
    """Cartoony, articulated 3D Skeleton (~same height as explorer, with skull, ribcage, and glowing eyes)."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._bone_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        ivory = (238, 234, 220)
        ivory_shade = (206, 200, 184)
        joint = (176, 170, 156)
        socket_dark = (26, 22, 28)

        def bone(pos, sc, rgb=ivory, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
            e = Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive and rgb != socket_dark:
                self._bone_parts.append((e, rgb))
            return e

        # Bony legs with cartoony knee knobs & skeletal feet
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.56, 0.0))
        bone((0.0, -0.26, 0.0), (0.11, 0.52, 0.11), ivory, par=self.leg_l)
        bone((0.0, -0.26, 0.02), (0.14, 0.10, 0.14), joint, par=self.leg_l)
        bone((0.0, -0.52, 0.06), (0.14, 0.08, 0.22), ivory_shade, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        bone((0.0, -0.26, 0.0), (0.11, 0.52, 0.11), ivory, par=self.leg_r)
        bone((0.0, -0.26, 0.02), (0.14, 0.10, 0.14), joint, par=self.leg_r)
        bone((0.0, -0.52, 0.06), (0.14, 0.08, 0.22), ivory_shade, par=self.leg_r)

        # Pelvis + exposed spine + 3 distinct cartoony rib bars (open air between ribs!)
        bone((0.0, 0.60, 0.0), (0.38, 0.14, 0.22), ivory_shade)
        bone((0.0, 0.88, -0.02), (0.12, 0.52, 0.12), joint)
        for ry, rw in ((0.76, 0.36), (0.90, 0.44), (1.04, 0.48)):
            bone((0.0, ry, 0.02), (rw, 0.08, 0.24), ivory)
        # Collarbone shoulder bar
        bone((0.0, 1.14, 0.0), (0.58, 0.09, 0.14), ivory_shade)

        # Articulated thin bony arms with elbow joints + bony hands
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.34, 1.10, 0.0))
        bone((0.0, -0.24, 0.0), (0.10, 0.48, 0.10), ivory, par=self.arm_l)
        bone((0.0, -0.24, 0.0), (0.13, 0.09, 0.13), joint, par=self.arm_l)
        bone((0.0, -0.49, 0.03), (0.13, 0.11, 0.14), ivory_shade, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.34, 1.10, 0.0))
        bone((0.0, -0.24, 0.0), (0.10, 0.48, 0.10), ivory, par=self.arm_r)
        bone((0.0, -0.24, 0.0), (0.13, 0.09, 0.13), joint, par=self.arm_r)
        bone((0.0, -0.49, 0.03), (0.13, 0.11, 0.14), ivory_shade, par=self.arm_r)

        # Expressive oversized cartoony Skull (cranium + jaw + hollow eye sockets + glowing pupils + teeth!)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        bone((0.0, 0.22, 0.0), (0.46, 0.40, 0.44), ivory, par=self.head_pivot)
        # Protruding cartoony jaw + toothy grin line
        bone((0.0, 0.03, 0.05), (0.30, 0.14, 0.34), ivory_shade, par=self.head_pivot)
        bone((0.0, 0.05, 0.225), (0.22, 0.04, 0.03), socket_dark, par=self.head_pivot)
        # Dark eye sockets + nose hole (facing +Z front)
        bone((-0.11, 0.24, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        bone((0.11, 0.24, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        bone((0.0, 0.14, 0.22), (0.06, 0.07, 0.04), socket_dark, par=self.head_pivot)

        # Glowing cartoony pupils (red-orange when aggressive/engaged, cool ghostly teal when passive)
        eye_rgb = (255, 76, 52) if monster.temperament == "aggressive" else (126, 224, 242)
        self.eye_l = bone((-0.11, 0.24, 0.238), (0.055, 0.055, 0.025), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = bone((0.11, 0.24, 0.238), (0.055, 0.055, 0.025), eye_rgb, par=self.head_pivot, emissive=True)

        # Soft ground shadow
        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.76, 0.03, 0.76),
            color=color.rgba32(12, 14, 22, 105),
            shader=unlit_shader,
            unlit=True,
        )

        # Cartoony bone-pop particles on defeat
        self._bone_pops = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.14, 0.08, 0.08),
                color=color.rgb32(*ivory),
                shader=lit_with_shadows_shader,
                enabled=False,
            )
            for _ in range(6)
        ]

        # Overhead crisp HP bar + label in camera.ui (strict fixed draw bins!)
        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.60,
                color=color.rgb32(246, 238, 222),
                use_tags=False,
                enabled=False,
            ),
            8,
        )
        self._last_label: str = ""
        self._was_flashing: bool = False
        self._was_engaged_eyes: bool = monster.temperament == "aggressive"

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.hp_bg)
        destroy(self.hp_fill)
        destroy(self.label_text)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (68.0 * 68.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        # Eye glow turns bright crimson-amber when aggressive or provoked!
        angry_eyes = m.temperament == "aggressive" or m.engaged
        if angry_eyes != self._was_engaged_eyes:
            self._was_engaged_eyes = angry_eyes
            ecol = color.rgb32(255, 72, 48) if angry_eyes else color.rgb32(126, 224, 242)
            self.eye_l.color = ecol
            self.eye_r.color = ecol

        # Hit flash feedback
        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 112, 98)
            for part, _ in self._bone_parts:
                part.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for part, orig_rgb in self._bone_parts:
                part.color = color.rgb32(*orig_rgb)

        if not m.alive:
            # Cartoony backward topple + bone pop burst!
            t_fall = min(1.0, m.death_timer / 0.36)
            self.body_pivot.rotation_x = -88.0 * (t_fall * t_fall)
            self.body_pivot.y = 0.14 * (1.0 - t_fall)
            for i, bp in enumerate(self._bone_pops):
                _set_enabled(bp, True)
                ang = i * (2.0 * math.pi / len(self._bone_pops)) + 0.4
                tb = min(1.0, m.death_timer / 0.85)
                bp.position = (
                    math.cos(ang) * (0.25 + tb * 1.15),
                    max(0.08, 0.95 + tb * 1.1 - tb * tb * 1.95),
                    math.sin(ang) * (0.25 + tb * 1.15),
                )
                bp.rotation = (tb * 240.0 + i * 40.0, tb * 180.0, tb * 140.0)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Alive animations: jaunty cartoony walk + playful skull bob + melee arm swipe!
        self.body_pivot.rotation_x = 0.0
        swing = math.sin(m.walk_phase) * 34.0 * m.speed_ratio
        bob = abs(math.sin(m.walk_phase)) * 0.07 * m.speed_ratio
        self.body_pivot.y = bob
        self.leg_l.rotation_x = swing
        self.leg_r.rotation_x = -swing
        self.head_pivot.rotation_z = math.sin(time_s * 3.0 + m.home_x) * 5.0

        if m.attack_swing_timer > 0.0:
            prog = 1.0 - (m.attack_swing_timer / 0.30)
            arm_rot = -125.0 + 175.0 * prog
            self.arm_l.rotation_x = arm_rot
            self.arm_r.rotation_x = arm_rot
        elif m.engaged:
            # Arms raised menacingly like a classic cartoon skeleton chasing you!
            self.arm_l.rotation_x = -68.0 + math.sin(m.walk_phase) * 14.0
            self.arm_r.rotation_x = -68.0 - math.sin(m.walk_phase) * 14.0
        else:
            self.arm_l.rotation_x = -swing * 0.75
            self.arm_r.rotation_x = swing * 0.75

        # Overhead HP bar & tag (shown when within 24 units)
        if not show_ui or dist2 > (24.0 * 24.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 2.02, m.z))
        if pos_ui is None:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        ux, uy = pos_ui
        _set_enabled(self.hp_bg, True)
        _set_enabled(self.hp_fill, True)
        _set_enabled(self.label_text, True)

        ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
        self.hp_bg.position = (ux, uy)
        fill_w = 0.14 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.010)
        self.hp_fill.position = (ux - (0.14 - fill_w) * 0.5, uy)
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(236, 198, 78)

        tag = "AGGRO" if angry_eyes else "PASSIVE"
        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}] ({tag})"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry_eyes else color.rgb32(236, 236, 224)
        self.label_text.position = (ux, uy + 0.024)


MONSTER_VISUAL_BUILDERS = {
    "skeleton": SkeletonVisual,
}


@dataclass
class _DamagePopup:
    text_entity: Text
    world_pos: Vec3
    age: float = 0.0
    duration: float = 0.85


class CombatVisualManager:
    """Renders the player's equipped 3D weapon swing, slash trail, active zone monsters, and damage popups."""

    def __init__(self) -> None:
        self.world_root = Entity()
        self.ui_root = Entity(parent=camera.ui)

        # 1. Player's 3D Short Sword + Translucent Slash Arc
        self.sword_pivot = Entity(parent=self.world_root)
        # Leather hilt + golden pommel & crossguard + gleaming steel blade extending along +Z
        Entity(
            parent=self.sword_pivot,
            model="cube",
            position=(0.0, 0.0, 0.08),
            scale=(0.07, 0.07, 0.28),
            color=color.rgb32(118, 72, 42),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.sword_pivot,
            model="cube",
            position=(0.0, 0.0, -0.08),
            scale=(0.10, 0.10, 0.08),
            color=color.rgb32(238, 192, 68),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.sword_pivot,
            model="cube",
            position=(0.0, 0.0, 0.24),
            scale=(0.36, 0.09, 0.08),
            color=color.rgb32(242, 198, 72),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.sword_pivot,
            model="cube",
            position=(0.0, 0.0, 0.68),
            scale=(0.13, 0.045, 0.84),
            color=color.rgb32(218, 228, 242),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.sword_pivot,
            model="cube",
            position=(0.0, 0.0, 1.15),
            scale=(0.08, 0.035, 0.16),
            color=color.rgb32(240, 246, 255),
            shader=lit_with_shadows_shader,
        )

        # Crisp translucent slash glow ribbon visible during the active swing!
        self.slash_arc = Entity(
            parent=self.sword_pivot,
            model="cube",
            position=(0.0, 0.0, 0.86),
            scale=(0.55, 0.04, 0.92),
            color=color.rgba32(255, 244, 186, 155),
            shader=unlit_shader,
            unlit=True,
            enabled=False,
        )

        # Impact sparks on sword contact
        self._sparks = [
            Entity(
                parent=self.world_root,
                model="cube",
                scale=0.11,
                color=color.rgb32(255, 226, 108),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            for _ in range(8)
        ]
        self._spark_origin = Vec3(0, 0, 0)
        self._spark_timer: float = 0.0

        # Active zone monster visuals keyed by monster.id
        self._monster_visuals: dict[str, SkeletonVisual] = {}
        self._popups: list[_DamagePopup] = []

    def set_ui_visible(self, vis: bool) -> None:
        _set_enabled(self.ui_root, vis)

    def clear_monsters(self) -> None:
        for vis in self._monster_visuals.values():
            vis.destroy_all()
        self._monster_visuals.clear()
        self.clear_popups()

    def clear_popups(self) -> None:
        for pop in self._popups:
            destroy(pop.text_entity)
        self._popups.clear()
        self._spark_timer = 0.0

    def trigger_events(self, events: list[CombatEvent]) -> None:
        """Spawn floating damage numbers & impact sparks for combat events."""
        for ev in events:
            if ev.kind in ("hit", "kill"):
                self._spark_origin = Vec3(ev.x, ev.y - 0.5, ev.z)
                self._spark_timer = 0.28
                txt_str = f"-{ev.damage}  KO!" if ev.kind == "kill" else f"-{ev.damage}"
                txt_col = color.rgb32(255, 232, 92) if ev.kind == "kill" else color.rgb32(255, 134, 92)
                t = _ui_layer(
                    Text(
                        parent=self.ui_root,
                        text=txt_str,
                        origin=(0, 0),
                        scale=1.08 if ev.kind == "kill" else 0.96,
                        color=txt_col,
                        use_tags=False,
                    ),
                    40,
                )
                self._popups.append(_DamagePopup(text_entity=t, world_pos=Vec3(ev.x, ev.y + 0.2, ev.z)))
            elif ev.kind == "player_hurt":
                t = _ui_layer(
                    Text(
                        parent=self.ui_root,
                        text=f"-{ev.damage} HP",
                        origin=(0, 0),
                        scale=0.92,
                        color=color.rgb32(255, 86, 86),
                        use_tags=False,
                    ),
                    40,
                )
                self._popups.append(_DamagePopup(text_entity=t, world_pos=Vec3(ev.x, ev.y + 0.35, ev.z)))

    def update(
        self,
        dt: float,
        time_s: float,
        combat: CombatController,
        monsters: list[Monster],
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        show_sword: bool = True,
        show_ui: bool = True,
    ) -> None:
        # 1. Sync active zone monster visuals (spawn new / remove stale)
        active_ids = {m.id for m in monsters if not m.removed}
        stale = [mid for mid in self._monster_visuals if mid not in active_ids]
        for mid in stale:
            self._monster_visuals.pop(mid).destroy_all()

        for m in monsters:
            if m.removed:
                continue
            if m.id not in self._monster_visuals:
                builder = MONSTER_VISUAL_BUILDERS.get(m.species_id, SkeletonVisual)
                self._monster_visuals[m.id] = builder(m, self.world_root, self.ui_root)
            self._monster_visuals[m.id].update(time_s, px, pz, show_ui=show_ui)

        # 2. Update Player's 3D Short Sword & Slash Arc
        _set_enabled(self.sword_pivot, show_sword)
        if show_sword:
            rad = math.radians(facing_deg)
            right_x, right_z = math.cos(rad), -math.sin(rad)
            fwd_x, fwd_z = math.sin(rad), math.cos(rad)
            if combat.is_swinging:
                prog = combat.swing_progress
                # Crisp 160-degree horizontal-diagonal slash across the explorer's front!
                sweep_yaw = -78.0 + 162.0 * (1.0 - (1.0 - prog) ** 2)
                self.sword_pivot.position = Vec3(
                    px + right_x * 0.28 + fwd_x * 0.38,
                    py + 0.92,
                    pz + right_z * 0.28 + fwd_z * 0.38,
                )
                self.sword_pivot.rotation = (8.0 - 18.0 * prog, facing_deg + sweep_yaw, 18.0)
                _set_enabled(self.slash_arc, True)
            else:
                # Carried casually at right hand, pointing gently forward-down
                bob = math.sin(time_s * 3.0) * 0.03
                self.sword_pivot.position = Vec3(
                    px + right_x * 0.42 + fwd_x * 0.16,
                    py + 0.72 + bob,
                    pz + right_z * 0.42 + fwd_z * 0.16,
                )
                self.sword_pivot.rotation = (34.0, facing_deg + 10.0, 0.0)
                _set_enabled(self.slash_arc, False)

        # 3. Impact spark burst
        if self._spark_timer > 0.0:
            self._spark_timer = max(0.0, self._spark_timer - dt)
            t_s = 1.0 - (self._spark_timer / 0.28)
            for i, sp in enumerate(self._sparks):
                _set_enabled(sp, True)
                ang = i * (2.0 * math.pi / len(self._sparks)) + 0.3
                sp.position = Vec3(
                    self._spark_origin.x + math.cos(ang) * (0.2 + t_s * 0.95),
                    self._spark_origin.y + 0.3 + t_s * 0.65 - t_s * t_s * 0.5,
                    self._spark_origin.z + math.sin(ang) * (0.2 + t_s * 0.95),
                )
        else:
            for sp in self._sparks:
                _set_enabled(sp, False)

        # 4. Update floating screen-space damage popups
        alive_popups: list[_DamagePopup] = []
        for pop in self._popups:
            pop.age += dt
            if pop.age >= pop.duration:
                destroy(pop.text_entity)
                continue
            wp = Vec3(pop.world_pos.x, pop.world_pos.y + pop.age * 1.15, pop.world_pos.z)
            p2d = _world_to_ui(wp) if show_ui else None
            if p2d is None:
                _set_enabled(pop.text_entity, False)
            else:
                _set_enabled(pop.text_entity, True)
                pop.text_entity.position = p2d
            alive_popups.append(pop)
        self._popups = alive_popups
