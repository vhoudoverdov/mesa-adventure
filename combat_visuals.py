"""Ursina 3D visuals for Monsters (Skeleton, Zombie, Mage, LootChest), Weapons, MagicBolts, and HP/damage UI."""
from __future__ import annotations

import math
from dataclasses import dataclass

from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from combat import CombatController, CombatEvent, LootChest, LootDropItem, Mage, MagicProjectile, Monster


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


def _create_loot_item_entity(item: LootDropItem, parent: Entity) -> Entity:
    """Build a crisp, distinctive 3D blocky treasure drop (sword, gold bar, jewel, chalice, or relic)."""
    root = Entity(parent=parent, position=(item.x, item.y, item.z))

    def box(pos, sc, rgb, rot=(0, 0, 0), emissive=False) -> Entity:
        return Entity(
            parent=root,
            model="cube",
            position=pos,
            scale=sc,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    k = item.kind
    if k == "sword":
        # Gleaming dropped short sword / dagger
        box((0.0, 0.0, -0.18), (0.05, 0.05, 0.18), (118, 72, 42))
        box((0.0, 0.0, -0.06), (0.24, 0.06, 0.06), (248, 202, 62), emissive=True)
        box((0.0, 0.0, 0.22), (0.09, 0.035, 0.50), (222, 236, 252), emissive=True)
    elif k == "gold":
        # Stacked gleaming gold ingots & coins
        box((0.0, 0.0, 0.0), (0.30, 0.12, 0.18), (252, 204, 54), emissive=True)
        box((0.08, 0.10, 0.04), (0.24, 0.10, 0.15), (255, 228, 98), rot=(0, 22, 0), emissive=True)
    elif k in ("ruby", "emerald", "sapphire", "amethyst"):
        gem_cols = {
            "ruby": ((248, 62, 78), (255, 146, 158)),
            "emerald": ((56, 232, 128), (146, 255, 188)),
            "sapphire": ((68, 174, 255), (156, 226, 255)),
            "amethyst": ((204, 96, 252), (238, 168, 255)),
        }
        c_main, c_hi = gem_cols[k]
        box((0.0, 0.04, 0.0), (0.20, 0.20, 0.20), c_main, rot=(35, 45, 35), emissive=True)
        box((0.0, 0.10, 0.0), (0.11, 0.11, 0.11), c_hi, rot=(0, 45, 0), emissive=True)
    elif k == "chalice":
        # Ancient golden temple goblet
        box((0.0, -0.04, 0.0), (0.18, 0.06, 0.18), (226, 174, 48))
        box((0.0, 0.06, 0.0), (0.07, 0.16, 0.07), (242, 192, 56))
        box((0.0, 0.18, 0.0), (0.22, 0.16, 0.22), (255, 218, 78), emissive=True)
    else:
        # Glowing ancient sun-relic orb
        box((0.0, 0.06, 0.0), (0.22, 0.22, 0.22), (255, 178, 56), rot=(25, 30, 15), emissive=True)
        box((0.0, 0.06, 0.0), (0.30, 0.06, 0.30), (255, 234, 126), rot=(0, 45, 0), emissive=True)

    return root


class LootChestVisual:
    """3D riveted metal treasure chest that bursts open with bouncing 3D loot when shattered."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.world_root = world_root
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z), rotation_y=monster.facing_deg)

        iron_dark = (68, 76, 92)
        iron_mid = (98, 110, 128)
        steel_band = (164, 178, 198)
        gold_lock = (252, 206, 62)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
            return Entity(
                parent=par or self.root,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        # Lower riveted metal chest body
        part((0.0, 0.30, 0.0), (1.16, 0.56, 0.74), iron_dark)
        # Steel trim bands & corner brackets
        for bx in (-0.48, 0.0, 0.48):
            part((bx, 0.30, 0.0), (0.12, 0.60, 0.78), steel_band)
        part((0.0, 0.06, 0.0), (1.22, 0.10, 0.80), iron_mid)
        # Iron side handles
        part((-0.62, 0.34, 0.0), (0.08, 0.14, 0.24), steel_band)
        part((0.62, 0.34, 0.0), (0.08, 0.14, 0.24), steel_band)
        # Warm golden treasure glow inside open chest (visible once lid pops!)
        self.inner_glow = part((0.0, 0.46, 0.0), (0.96, 0.14, 0.56), (255, 214, 76), emissive=True)
        self.inner_glow.enabled = False

        # Hinged metal lid pivot (at rear top edge -Z so it swings cleanly backward open!)
        self.lid_pivot = Entity(parent=self.root, position=(0.0, 0.58, -0.36))
        part((0.0, 0.14, 0.36), (1.20, 0.28, 0.78), iron_mid, par=self.lid_pivot)
        part((0.0, 0.28, 0.36), (1.06, 0.14, 0.58), iron_dark, par=self.lid_pivot)
        for bx in (-0.48, 0.0, 0.48):
            part((bx, 0.18, 0.36), (0.13, 0.34, 0.82), steel_band, par=self.lid_pivot)
        # Gleaming golden front lock clasp
        part((0.0, 0.04, 0.76), (0.24, 0.26, 0.08), gold_lock, par=self.lid_pivot, emissive=True)

        # Ground shadow
        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(1.32, 0.03, 0.92),
            color=color.rgba32(12, 14, 22, 115),
            shader=unlit_shader,
            unlit=True,
        )

        # Overhead gold label when intact
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text="Metal Loot Chest  [Attack to Break]",
                origin=(0, 0),
                scale=0.62,
                color=color.rgb32(255, 226, 118),
                use_tags=False,
                enabled=False,
            ),
            8,
        )

        self._loot_entities: list[Entity] = []

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.label_text)
        for le in self._loot_entities:
            destroy(le)
        self._loot_entities.clear()

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if not m.alive:
            # Blast lid wide open and reveal inner golden glow!
            t_open = min(1.0, m.death_timer / 0.22)
            self.lid_pivot.rotation_x = -112.0 * t_open
            _set_enabled(self.inner_glow, True)
            _set_enabled(self.label_text, False)

            if isinstance(m, LootChest):
                # Lazily spawn 3D treasure entities for every dropped LootDropItem
                if len(self._loot_entities) < len(m.dropped_loot):
                    for item in m.dropped_loot[len(self._loot_entities):]:
                        self._loot_entities.append(_create_loot_item_entity(item, self.world_root))
                # Sync bouncing physics & gentle gleaming idle hover/spin on floor!
                for item, ent in zip(m.dropped_loot, self._loot_entities):
                    if item.landed:
                        ent.position = (item.x, item.y + math.sin(time_s * 3.2 + item.x) * 0.04, item.z)
                        ent.rotation_y = time_s * 72.0 + item.spin_speed
                    else:
                        ent.position = (item.x, item.y, item.z)
                        ent.rotation_y = m.death_timer * item.spin_speed * 2.0
                        ent.rotation_x = m.death_timer * item.spin_speed
            return

        # Intact chest: subtle enticing shimmer on label when player is nearby
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if not show_ui or dist2 > (18.0 * 18.0):
            _set_enabled(self.label_text, False)
            return
        pos_ui = _world_to_ui(Vec3(m.x, m.y + 1.38, m.z))
        if pos_ui is None:
            _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.label_text, True)
            self.label_text.position = pos_ui


class ZombieVisual:
    """Shambling, ghoulish 3D Zombie with gray-blue rotting skin, tattered rags, and hunched gait."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        skin = (118, 142, 152)
        skin_bruised = (86, 106, 120)
        rot_patch = (104, 126, 94)
        wound = (134, 56, 64)
        rag_dark = (62, 56, 52)
        rag_torn = (82, 74, 66)
        socket_dark = (22, 24, 30)
        tooth = (206, 198, 158)

        def part(pos, sc, rgb=skin, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
                self._tint_parts.append((e, rgb))
            return e

        # Heavy shambling legs with torn pants & exposed gray-blue shins
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.56, 0.0))
        part((0.0, -0.14, 0.0), (0.19, 0.28, 0.20), rag_dark, par=self.leg_l)
        part((0.0, -0.37, 0.0), (0.15, 0.22, 0.16), skin_bruised, par=self.leg_l)
        part((0.0, -0.52, 0.05), (0.18, 0.09, 0.26), skin, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.56, 0.0))
        part((0.0, -0.18, 0.0), (0.19, 0.34, 0.20), rag_torn, par=self.leg_r)
        part((0.0, -0.40, 0.0), (0.15, 0.16, 0.16), skin, par=self.leg_r)
        part((0.0, -0.52, 0.05), (0.18, 0.09, 0.26), skin_bruised, par=self.leg_r)

        # Hunched, bulky rotting torso in tattered burial rags + exposed ghoulish chest wound
        part((0.0, 0.62, 0.0), (0.46, 0.18, 0.28), rag_dark)
        part((0.0, 0.90, 0.0), (0.52, 0.48, 0.30), rag_torn)
        # Torn rag strips & necrotic skin showing through
        part((-0.14, 0.96, 0.155), (0.20, 0.22, 0.04), skin)
        part((0.12, 0.84, 0.155), (0.18, 0.16, 0.04), wound)
        part((0.12, 0.86, 0.175), (0.13, 0.035, 0.03), tooth)
        part((0.12, 0.80, 0.175), (0.13, 0.035, 0.03), tooth)
        part((-0.10, 0.82, -0.155), (0.24, 0.20, 0.04), rot_patch)
        # Uneven hunched shoulders (left slightly higher for shambling silhouette)
        part((-0.24, 1.14, 0.02), (0.22, 0.16, 0.24), skin_bruised)
        part((0.24, 1.10, 0.02), (0.22, 0.14, 0.24), rag_dark)

        # Thick gray-blue outstretched arms with mottled rot patches & gnarled hands
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.36, 1.10, 0.02))
        part((0.0, -0.12, 0.0), (0.17, 0.24, 0.17), rag_dark, par=self.arm_l)
        part((0.0, -0.34, 0.0), (0.14, 0.26, 0.14), skin, par=self.arm_l)
        part((0.03, -0.32, 0.06), (0.08, 0.10, 0.05), rot_patch, par=self.arm_l)
        part((0.0, -0.50, 0.03), (0.15, 0.12, 0.16), skin_bruised, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.36, 1.07, 0.02))
        part((0.0, -0.10, 0.0), (0.17, 0.20, 0.17), rag_torn, par=self.arm_r)
        part((0.0, -0.33, 0.0), (0.14, 0.28, 0.14), skin, par=self.arm_r)
        part((-0.02, -0.28, 0.06), (0.07, 0.09, 0.05), wound, par=self.arm_r)
        part((0.0, -0.50, 0.03), (0.15, 0.12, 0.16), skin_bruised, par=self.arm_r)

        # Lopsided ghoulish head with gray-blue necrotic skin, rot blotches, sunken eyes & slack toothy jaw
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.22, 0.06))
        part((0.0, 0.24, 0.0), (0.48, 0.42, 0.46), skin, par=self.head_pivot)
        # Asymmetric overhanging brow ridge & rotting forehead/cheek blotches
        part((0.0, 0.36, 0.22), (0.46, 0.09, 0.08), skin_bruised, par=self.head_pivot)
        part((-0.17, 0.34, 0.18), (0.14, 0.12, 0.12), rot_patch, par=self.head_pivot)
        part((0.18, 0.18, 0.16), (0.12, 0.14, 0.12), skin_bruised, par=self.head_pivot)
        part((0.12, 0.43, -0.06), (0.20, 0.06, 0.20), rot_patch, par=self.head_pivot)
        # Slack crooked lower jaw + ghoulish open mouth + uneven yellowed teeth
        part((0.02, 0.02, 0.06), (0.34, 0.14, 0.36), skin_bruised, par=self.head_pivot, rot=(0, 0, -5))
        part((0.01, 0.07, 0.232), (0.26, 0.08, 0.04), socket_dark, par=self.head_pivot)
        part((-0.07, 0.09, 0.246), (0.045, 0.045, 0.03), tooth, par=self.head_pivot)
        part((0.02, 0.05, 0.246), (0.045, 0.045, 0.03), tooth, par=self.head_pivot)
        part((0.09, 0.09, 0.246), (0.045, 0.045, 0.03), tooth, par=self.head_pivot)
        # Sunken hollow eye sockets + nose cavity
        part((-0.11, 0.24, 0.224), (0.13, 0.12, 0.04), socket_dark, par=self.head_pivot)
        part((0.11, 0.23, 0.224), (0.13, 0.11, 0.04), socket_dark, par=self.head_pivot)
        part((0.0, 0.15, 0.23), (0.06, 0.06, 0.04), socket_dark, par=self.head_pivot)

        # Sickly glowing eyes (toxic yellow-green when passive, fiery red-orange when aggressive)
        eye_rgb = (255, 76, 52) if monster.temperament == "aggressive" else (176, 232, 92)
        self.eye_l = part((-0.11, 0.24, 0.246), (0.055, 0.055, 0.025), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.11, 0.23, 0.246), (0.050, 0.050, 0.025), eye_rgb, par=self.head_pivot, emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(12, 14, 22, 112),
            shader=unlit_shader,
            unlit=True,
        )

        # Ghoulish pop chunks on defeat
        self._pop_bits = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.14, 0.10, 0.10),
                color=color.rgb32(*(skin if i % 2 == 0 else rot_patch)),
                shader=lit_with_shadows_shader,
                enabled=False,
            )
            for i in range(6)
        ]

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

        angry_eyes = m.temperament == "aggressive" or m.engaged
        if angry_eyes != self._was_engaged_eyes:
            self._was_engaged_eyes = angry_eyes
            ecol = color.rgb32(255, 72, 48) if angry_eyes else color.rgb32(176, 232, 92)
            self.eye_l.color = ecol
            self.eye_r.color = ecol

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 112, 98)
            for part, _ in self._tint_parts:
                part.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for part, orig_rgb in self._tint_parts:
                part.color = color.rgb32(*orig_rgb)

        if not m.alive:
            t_fall = min(1.0, m.death_timer / 0.42)
            self.body_pivot.rotation_x = -88.0 * (t_fall * t_fall)
            self.body_pivot.rotation_z = 0.0
            self.body_pivot.y = 0.14 * (1.0 - t_fall)
            for i, bp in enumerate(self._pop_bits):
                _set_enabled(bp, True)
                ang = i * (2.0 * math.pi / len(self._pop_bits)) + 0.4
                tb = min(1.0, m.death_timer / 0.85)
                bp.position = (
                    math.cos(ang) * (0.25 + tb * 1.15),
                    max(0.08, 0.95 + tb * 1.1 - tb * tb * 1.95),
                    math.sin(ang) * (0.25 + tb * 1.15),
                )
                bp.rotation = (tb * 220.0 + i * 40.0, tb * 160.0, tb * 130.0)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Slow, lurching shambling gait with hunched forward lean & outstretched arms
        swing = math.sin(m.walk_phase) * 24.0 * m.speed_ratio
        lurch = math.sin(m.walk_phase) * 6.5 * m.speed_ratio
        bob = abs(math.sin(m.walk_phase)) * 0.045 * m.speed_ratio
        self.body_pivot.y = bob
        self.body_pivot.rotation_x = 12.0 + abs(math.sin(m.walk_phase)) * 4.0 * m.speed_ratio
        self.body_pivot.rotation_z = lurch
        self.leg_l.rotation_x = swing
        self.leg_r.rotation_x = -swing * 0.72  # asymmetric dragging right leg
        self.head_pivot.rotation_z = 9.0 + math.sin(time_s * 2.1 + m.home_x) * 6.0

        if m.attack_swing_timer > 0.0:
            prog = 1.0 - (m.attack_swing_timer / 0.30)
            arm_rot = -128.0 + 170.0 * prog
            self.arm_l.rotation_x = arm_rot
            self.arm_r.rotation_x = arm_rot
        else:
            # Classic zombie arms held outstretched forward even while shambling
            base_reach = -82.0 if m.engaged else -58.0
            self.arm_l.rotation_x = base_reach + math.sin(m.walk_phase) * 10.0
            self.arm_r.rotation_x = base_reach - math.sin(m.walk_phase) * 10.0 + 8.0

        if not show_ui or dist2 > (24.0 * 24.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 2.04, m.z))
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
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(158, 214, 96)

        tag = "AGGRO" if angry_eyes else "PASSIVE"
        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}] ({tag})"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry_eyes else color.rgb32(214, 242, 224)
        self.label_text.position = (ux, uy + 0.024)


class MageVisual:
    """Skeletal 3D Mage wearing a gleaming jeweled gold crown and flowing purple cape, casting arcane bolts."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        ivory = (238, 234, 220)
        ivory_shade = (206, 200, 184)
        joint = (176, 170, 156)
        socket_dark = (26, 22, 28)
        purple_main = (106, 38, 168)
        purple_deep = (74, 24, 124)
        gold = (246, 198, 62)

        def part(pos, sc, rgb=ivory, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
                self._tint_parts.append((e, rgb))
            return e

        # Bony skeletal legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.56, 0.0))
        part((0.0, -0.26, 0.0), (0.11, 0.52, 0.11), ivory, par=self.leg_l)
        part((0.0, -0.26, 0.02), (0.14, 0.10, 0.14), joint, par=self.leg_l)
        part((0.0, -0.52, 0.06), (0.14, 0.08, 0.22), ivory_shade, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        part((0.0, -0.26, 0.0), (0.11, 0.52, 0.11), ivory, par=self.leg_r)
        part((0.0, -0.26, 0.02), (0.14, 0.10, 0.14), joint, par=self.leg_r)
        part((0.0, -0.52, 0.06), (0.14, 0.08, 0.22), ivory_shade, par=self.leg_r)

        # Pelvis, spine, and exposed ribcage (matching Skeleton silhouette)
        part((0.0, 0.60, 0.0), (0.38, 0.14, 0.22), ivory_shade)
        part((0.0, 0.88, -0.02), (0.12, 0.52, 0.12), joint)
        for ry, rw in ((0.76, 0.36), (0.90, 0.44), (1.04, 0.48)):
            part((0.0, ry, 0.02), (rw, 0.08, 0.24), ivory)
        # Royal purple shoulder mantle + golden clasp across collarbones
        part((0.0, 1.15, -0.01), (0.64, 0.13, 0.26), purple_main)
        part((0.0, 1.16, 0.125), (0.14, 0.09, 0.05), gold)

        # Flowing Purple Cape hinged behind the shoulders!
        self.cape_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.14, -0.14))
        part((0.0, -0.26, -0.03), (0.58, 0.48, 0.08), purple_main, par=self.cape_pivot)
        part((0.0, -0.66, -0.06), (0.66, 0.40, 0.07), purple_deep, par=self.cape_pivot)
        part((0.0, -0.88, -0.07), (0.68, 0.07, 0.08), gold, par=self.cape_pivot)
        # Cape side drapes for 3D fullness
        part((-0.30, -0.34, 0.01), (0.08, 0.56, 0.14), purple_deep, par=self.cape_pivot)
        part((0.30, -0.34, 0.01), (0.08, 0.56, 0.14), purple_deep, par=self.cape_pivot)

        # Bony casting arms
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.34, 1.10, 0.0))
        part((0.0, -0.24, 0.0), (0.10, 0.48, 0.10), ivory, par=self.arm_l)
        part((0.0, -0.24, 0.0), (0.13, 0.09, 0.13), joint, par=self.arm_l)
        part((0.0, -0.49, 0.03), (0.13, 0.11, 0.14), ivory_shade, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.34, 1.10, 0.0))
        part((0.0, -0.24, 0.0), (0.10, 0.48, 0.10), ivory, par=self.arm_r)
        part((0.0, -0.24, 0.0), (0.13, 0.09, 0.13), joint, par=self.arm_r)
        part((0.0, -0.49, 0.03), (0.13, 0.11, 0.14), ivory_shade, par=self.arm_r)

        # Glowing arcane casting orb that flares between the Mage's hands when firing a MagicBolt
        self.cast_orb = part(
            (0.0, 1.12, 0.54),
            (0.24, 0.24, 0.24),
            (226, 98, 255),
            emissive=True,
            rot=(25, 45, 25),
        )
        self.cast_orb.enabled = False

        # Skull + Jeweled Golden Crown!
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        part((0.0, 0.22, 0.0), (0.46, 0.40, 0.44), ivory, par=self.head_pivot)
        part((0.0, 0.03, 0.05), (0.30, 0.14, 0.34), ivory_shade, par=self.head_pivot)
        part((0.0, 0.05, 0.225), (0.22, 0.04, 0.03), socket_dark, par=self.head_pivot)
        part((-0.11, 0.24, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        part((0.11, 0.24, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        part((0.0, 0.14, 0.22), (0.06, 0.07, 0.04), socket_dark, par=self.head_pivot)

        # Jeweled Golden Crown perched cleanly on top of the skull
        part((0.0, 0.44, 0.0), (0.48, 0.11, 0.46), gold, par=self.head_pivot)
        # Spiked crown tines around the rim
        for tx, tz, th in (
            (0.0, 0.21, 0.18),
            (-0.20, 0.18, 0.14),
            (0.20, 0.18, 0.14),
            (-0.20, -0.18, 0.13),
            (0.20, -0.18, 0.13),
        ):
            part((tx, 0.49 + th * 0.5, tz), (0.08, th, 0.07), gold, par=self.head_pivot)
        # Bright emissive jewels set into the crown (center Ruby, flanking Sapphires, side Emeralds)
        part((0.0, 0.47, 0.242), (0.09, 0.09, 0.05), (255, 56, 86), par=self.head_pivot, emissive=True)
        part((-0.17, 0.45, 0.238), (0.07, 0.07, 0.045), (66, 182, 255), par=self.head_pivot, emissive=True)
        part((0.17, 0.45, 0.238), (0.07, 0.07, 0.045), (66, 182, 255), par=self.head_pivot, emissive=True)
        part((-0.248, 0.45, 0.0), (0.045, 0.07, 0.07), (58, 238, 134), par=self.head_pivot, emissive=True)
        part((0.248, 0.45, 0.0), (0.045, 0.07, 0.07), (58, 238, 134), par=self.head_pivot, emissive=True)

        # Arcane glowing eyes (violet when passive, bright magenta-crimson when aggressive)
        eye_rgb = (255, 68, 192) if monster.temperament == "aggressive" else (172, 132, 255)
        self.eye_l = part((-0.11, 0.24, 0.238), (0.055, 0.055, 0.025), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.11, 0.24, 0.238), (0.055, 0.055, 0.025), eye_rgb, par=self.head_pivot, emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.80, 0.03, 0.80),
            color=color.rgba32(12, 14, 22, 108),
            shader=unlit_shader,
            unlit=True,
        )

        self._bone_pops = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.14, 0.08, 0.08),
                color=color.rgb32(*(ivory if i % 2 == 0 else purple_main)),
                shader=lit_with_shadows_shader,
                enabled=False,
            )
            for i in range(6)
        ]

        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(214, 86, 246), enabled=False),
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

        angry_eyes = m.temperament == "aggressive" or m.engaged
        if angry_eyes != self._was_engaged_eyes:
            self._was_engaged_eyes = angry_eyes
            ecol = color.rgb32(255, 68, 192) if angry_eyes else color.rgb32(172, 132, 255)
            self.eye_l.color = ecol
            self.eye_r.color = ecol

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 112, 98)
            for part, _ in self._tint_parts:
                part.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for part, orig_rgb in self._tint_parts:
                part.color = color.rgb32(*orig_rgb)

        if not m.alive:
            _set_enabled(self.cast_orb, False)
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

        self.body_pivot.rotation_x = 0.0
        swing = math.sin(m.walk_phase) * 30.0 * m.speed_ratio
        bob = abs(math.sin(m.walk_phase)) * 0.06 * m.speed_ratio
        self.body_pivot.y = bob
        self.leg_l.rotation_x = swing
        self.leg_r.rotation_x = -swing
        self.head_pivot.rotation_z = math.sin(time_s * 2.8 + m.home_x) * 4.0

        # Flowing cape gently billows with movement and flares when casting
        casting = m.attack_swing_timer > 0.0
        cape_billow = 10.0 + m.speed_ratio * 16.0 + math.sin(time_s * 4.2 + m.home_z) * 5.0
        if casting:
            cape_billow += 12.0
        self.cape_pivot.rotation_x = cape_billow

        if casting:
            prog = 1.0 - (m.attack_swing_timer / 0.38)
            # Raise both hands forward-high to unleash a magic bolt!
            arm_rot = -105.0 + 20.0 * math.sin(prog * math.pi)
            self.arm_l.rotation_x = arm_rot
            self.arm_r.rotation_x = arm_rot
            _set_enabled(self.cast_orb, True)
            orb_s = 0.20 + 0.12 * math.sin(prog * math.pi)
            self.cast_orb.scale = (orb_s, orb_s, orb_s)
            self.cast_orb.rotation = (time_s * 220.0, time_s * 310.0, time_s * 180.0)
        elif m.engaged:
            _set_enabled(self.cast_orb, False)
            self.arm_l.rotation_x = -54.0 + math.sin(time_s * 4.0) * 8.0
            self.arm_r.rotation_x = -54.0 - math.sin(time_s * 4.0) * 8.0
        else:
            _set_enabled(self.cast_orb, False)
            self.arm_l.rotation_x = -swing * 0.7
            self.arm_r.rotation_x = swing * 0.7

        if not show_ui or dist2 > (24.0 * 24.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 2.22, m.z))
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
        self.hp_fill.color = color.rgb32(236, 76, 198) if angry_eyes else color.rgb32(178, 128, 246)

        tag = "AGGRO" if angry_eyes else "PASSIVE"
        if isinstance(m, Mage):
            slot = m.spell_slot
            new_lbl = f"{m.name} [{m.hp}/{m.max_hp}] ({tag}) [{slot.uses_remaining}/{slot.max_uses}]"
        else:
            new_lbl = f"{m.name} [{m.hp}/{m.max_hp}] ({tag})"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 192, 246) if angry_eyes else color.rgb32(226, 212, 255)
        self.label_text.position = (ux, uy + 0.024)


_SPELL_PROJECTILE_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "magic_bolt": ((255, 224, 255), (198, 66, 255), (148, 46, 232)),
}


class _MagicProjectileVisual:
    """Glowing spinning 3D arcane projectile rendered for any `MagicProjectile` (extensible by `spell_id`)."""

    def __init__(self, proj: MagicProjectile, world_root: Entity) -> None:
        core_rgb, aura_rgb, tail_rgb = _SPELL_PROJECTILE_PALETTES.get(
            proj.spell_id,
            ((255, 224, 255), (198, 66, 255), (148, 46, 232)),
        )
        self.root = Entity(parent=world_root, position=(proj.x, proj.y, proj.z))
        self.core = Entity(
            parent=self.root,
            model="cube",
            scale=(0.20, 0.20, 0.20),
            rotation=(35, 45, 35),
            color=color.rgb32(*core_rgb),
            shader=unlit_shader,
            unlit=True,
        )
        self.aura = Entity(
            parent=self.root,
            model="cube",
            scale=(0.30, 0.30, 0.30),
            rotation=(15, 25, 40),
            color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 195),
            shader=unlit_shader,
            unlit=True,
        )
        self.tail1 = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, -0.26),
            scale=(0.14, 0.14, 0.24),
            color=color.rgba32(tail_rgb[0], tail_rgb[1], tail_rgb[2], 165),
            shader=unlit_shader,
            unlit=True,
        )
        self.tail2 = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, -0.48),
            scale=(0.09, 0.09, 0.20),
            color=color.rgba32(tail_rgb[0], tail_rgb[1], tail_rgb[2], 125),
            shader=unlit_shader,
            unlit=True,
        )

    def sync(self, proj: MagicProjectile, time_s: float) -> None:
        self.root.position = (proj.x, proj.y, proj.z)
        yaw = math.degrees(math.atan2(proj.vx, proj.vz))
        self.root.rotation_y = yaw
        self.core.rotation = (time_s * 380.0, time_s * 460.0, time_s * 290.0)
        self.aura.rotation = (-time_s * 260.0, time_s * 320.0, -time_s * 210.0)

    def destroy_all(self) -> None:
        destroy(self.root)


MONSTER_VISUAL_BUILDERS = {
    "skeleton": SkeletonVisual,
    "zombie": ZombieVisual,
    "mage": MageVisual,
    "loot_chest": LootChestVisual,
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
        self._sword_in_camera: bool = False
        self._fp_swing_t: float | None = None
        self._was_swinging: bool = False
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
        self._monster_visuals: dict[str, object] = {}
        self._bolt_visuals: dict[str, _MagicProjectileVisual] = {}
        self._popups: list[_DamagePopup] = []

    def set_ui_visible(self, vis: bool) -> None:
        _set_enabled(self.ui_root, vis)

    def set_world_visible(self, vis: bool) -> None:
        """Toggle all 3D combat visuals, including the camera-parented first-person weapon."""
        _set_enabled(self.world_root, vis)
        if not vis:
            _set_enabled(self.sword_pivot, False)

    def clear_monsters(self) -> None:
        for vis in self._monster_visuals.values():
            vis.destroy_all()
        self._monster_visuals.clear()
        self.clear_projectiles()
        self.clear_popups()

    def clear_projectiles(self) -> None:
        for bvis in self._bolt_visuals.values():
            bvis.destroy_all()
        self._bolt_visuals.clear()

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

    def _update_third_person_sword(
        self,
        time_s: float,
        combat: CombatController,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
    ) -> None:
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

    def _update_first_person_sword(self, dt: float, time_s: float, combat: CombatController) -> None:
        """Render the sword as a camera-attached viewmodel with a stretched, view-filling swing.

        The gameplay swing (`weapon.swing_duration`) is far too brief to read in first person, so the
        animation is slowed visually by `weapon.first_person_swing_scale` and swept across the screen.
        Hit detection is unaffected; it still uses the weapon's real swing timing.
        """
        if not self._sword_in_camera:
            self.sword_pivot.parent = camera
            self._sword_in_camera = True

        weapon = combat.weapon
        if combat.is_swinging and not self._was_swinging:
            self._fp_swing_t = 0.0
        self._was_swinging = combat.is_swinging

        swing_w = 0.0
        q = 0.0
        if self._fp_swing_t is not None:
            self._fp_swing_t += dt
            dur = weapon.swing_duration * weapon.first_person_swing_scale
            p = self._fp_swing_t / max(1e-4, dur)
            if p >= 1.0:
                self._fp_swing_t = None
            else:
                q = 1.0 - (1.0 - p) ** 2  # same ease-out as the third-person slash
                # Blend in from the resting pose, then back out again so there's no pop
                swing_w = max(0.0, min(1.0, p / 0.18, (1.0 - p) / 0.25))

        # Resting pose: blade raised at the lower right of the view
        bob = math.sin(time_s * 2.6) * 0.012
        idle = (0.50, -0.52 + bob, 0.88, -52.0, -12.0, 12.0)
        # Slash pose: wind up high on the right, chop diagonally down across to the left
        sw = (
            0.55 - 0.85 * q,
            -0.38 - 0.16 * q,
            0.86 + 0.07 * math.sin(math.pi * q),
            -58.0 + 46.0 * q,
            52.0 - 108.0 * q,
            30.0 - 54.0 * q,
        )
        pose = [i + (s - i) * swing_w for i, s in zip(idle, sw)]
        self.sword_pivot.position = Vec3(pose[0], pose[1], pose[2])
        self.sword_pivot.rotation = (pose[3], pose[4], pose[5])
        _set_enabled(self.slash_arc, self._fp_swing_t is not None and swing_w > 0.35)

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
        first_person: bool = False,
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

        # 1b. Sync active magical projectiles
        active_bolts = {b.projectile_id: b for b in combat.projectiles if b.alive}
        stale_bolts = [bid for bid in self._bolt_visuals if bid not in active_bolts]
        for bid in stale_bolts:
            self._bolt_visuals.pop(bid).destroy_all()
        for bid, bolt in active_bolts.items():
            if bid not in self._bolt_visuals:
                self._bolt_visuals[bid] = _MagicProjectileVisual(bolt, self.world_root)
            self._bolt_visuals[bid].sync(bolt, time_s)

        # 2. Update Player's 3D Short Sword & Slash Arc
        _set_enabled(self.sword_pivot, show_sword)
        if show_sword:
            if first_person:
                self._update_first_person_sword(dt, time_s, combat)
            else:
                self._fp_swing_t = None
                self._was_swinging = False
                if self._sword_in_camera:
                    self.sword_pivot.parent = self.world_root
                    self._sword_in_camera = False
                self._update_third_person_sword(time_s, combat, px, py, pz, facing_deg)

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
