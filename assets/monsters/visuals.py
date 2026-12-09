"""Ursina 3D visuals for Monsters (Skeleton, Zombie, Mage, and breakable Metal Loot Chest)."""
from __future__ import annotations

import math
import textwrap

from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.monsters import LootChest, LootDropItem, Mage, Monster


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
        in_view = dist2 <= (56.0 * 56.0)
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

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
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
    elif k == "compass":
        # Gleaming golden-cyan ancient Tomb Compass
        box((0.0, 0.04, 0.0), (0.28, 0.08, 0.28), (248, 202, 62), rot=(0, 45, 0), emissive=True)
        box((0.0, 0.09, 0.0), (0.20, 0.04, 0.20), (34, 48, 68), rot=(0, 45, 0))
        box((0.0, 0.12, 0.04), (0.05, 0.04, 0.16), (255, 76, 68), emissive=True)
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
        is_compass = isinstance(monster, LootChest) and monster.special_item == "tomb_compass"
        lbl_txt = "Compass Chest  [Attack to Open]" if is_compass else "Metal Loot Chest  [Attack to Break]"
        lbl_col = color.rgb32(148, 242, 255) if is_compass else color.rgb32(255, 226, 118)
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text=lbl_txt,
                origin=(0, 0),
                scale=0.62,
                color=lbl_col,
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
        in_view = dist2 <= (56.0 * 56.0)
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
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(236, 198, 78)

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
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
        in_view = dist2 <= (56.0 * 56.0)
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
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(236, 198, 78)

        if isinstance(m, Mage):
            slot = m.spell_slot
            new_lbl = f"{m.name} [{m.hp}/{m.max_hp}] [{slot.uses_remaining}/{slot.max_uses}]"
        else:
            new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 192, 246) if angry_eyes else color.rgb32(226, 212, 255)
        self.label_text.position = (ux, uy + 0.024)



class BadgerVisual:
    """Squat, stocky low-poly 3D Badger carrying a sharp 3-pronged Trident and an Iron-Rimmed Shield."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        fur_gray = (128, 132, 138)
        fur_light = (168, 172, 176)
        fur_dark = (42, 44, 50)
        stripe_white = (242, 242, 236)
        claw = (212, 206, 190)
        wood_haft = (118, 76, 44)
        wood_shield = (138, 92, 54)
        iron_rim = (104, 114, 128)
        steel = (216, 228, 242)
        steel_tip = (244, 248, 255)
        gold_trim = (224, 178, 66)

        def part(pos, sc, rgb=fur_gray, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive and rgb != fur_dark:
                self._tint_parts.append((e, rgb))
            return e

        # Short, stubby dark badger legs with pale claws
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.21, 0.30, 0.02))
        part((0.0, -0.14, 0.0), (0.19, 0.28, 0.22), fur_dark, par=self.leg_l)
        part((0.0, -0.27, 0.07), (0.20, 0.08, 0.26), fur_dark, par=self.leg_l)
        part((0.0, -0.28, 0.19), (0.16, 0.05, 0.06), claw, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.21, 0.30, 0.02))
        part((0.0, -0.14, 0.0), (0.19, 0.28, 0.22), fur_dark, par=self.leg_r)
        part((0.0, -0.27, 0.07), (0.20, 0.08, 0.26), fur_dark, par=self.leg_r)
        part((0.0, -0.28, 0.19), (0.16, 0.05, 0.06), claw, par=self.leg_r)

        # Squat, wide grizzled badger body (dark underside + silver-gray hunched back + stubby tail)
        part((0.0, 0.44, 0.0), (0.64, 0.34, 0.56), fur_dark)
        part((0.0, 0.62, -0.02), (0.68, 0.30, 0.60), fur_gray)
        part((0.0, 0.74, -0.04), (0.54, 0.12, 0.48), fur_light)
        # Stubby fluffy badger tail at the back
        part((0.0, 0.52, -0.34), (0.20, 0.18, 0.20), fur_gray)
        part((0.0, 0.54, -0.44), (0.14, 0.14, 0.10), stripe_white)

        # Iconic low-slung striped Badger head (white center stripe + bold black eye masks + snout)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.74, 0.24))
        # Main white-base skull + tapered snout
        part((0.0, 0.14, 0.06), (0.44, 0.34, 0.42), stripe_white, par=self.head_pivot)
        part((0.0, 0.06, 0.30), (0.26, 0.20, 0.24), stripe_white, par=self.head_pivot)
        # Bold black/charcoal badger eye-mask stripes down left & right sides of the face
        part((-0.14, 0.16, 0.14), (0.15, 0.24, 0.34), fur_dark, par=self.head_pivot)
        part((0.14, 0.16, 0.14), (0.15, 0.24, 0.34), fur_dark, par=self.head_pivot)
        # Crisp white center forehead blaze standing out between the black masks
        part((0.0, 0.24, 0.16), (0.13, 0.18, 0.36), stripe_white, par=self.head_pivot)
        # Dark button nose & lower chin
        part((0.0, 0.09, 0.43), (0.12, 0.09, 0.06), fur_dark, par=self.head_pivot)
        part((0.0, -0.02, 0.24), (0.22, 0.06, 0.20), fur_dark, par=self.head_pivot)
        # Small rounded badger ears (dark with white tips)
        part((-0.19, 0.33, 0.0), (0.11, 0.12, 0.08), fur_dark, par=self.head_pivot)
        part((-0.19, 0.39, 0.0), (0.09, 0.05, 0.07), stripe_white, par=self.head_pivot)
        part((0.19, 0.33, 0.0), (0.11, 0.12, 0.08), fur_dark, par=self.head_pivot)
        part((0.19, 0.39, 0.0), (0.09, 0.05, 0.07), stripe_white, par=self.head_pivot)

        # Glowing eyes (warm amber when passive, fiery red-orange when aggressive)
        eye_rgb = (255, 72, 48) if monster.temperament == "aggressive" else (255, 206, 82)
        self.eye_l = part((-0.13, 0.17, 0.315), (0.055, 0.055, 0.03), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.13, 0.17, 0.315), (0.055, 0.055, 0.03), eye_rgb, par=self.head_pivot, emissive=True)

        # Left stubby paw + sturdy Iron-Rimmed Shield!
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 0.58, 0.12))
        part((0.0, -0.06, 0.10), (0.16, 0.16, 0.28), fur_dark, par=self.arm_l)
        self.shield_root = Entity(parent=self.arm_l, position=(-0.10, -0.02, 0.26), rotation=(0, -18, 0))
        # Wooden plank shield face
        part((0.0, 0.0, 0.0), (0.48, 0.56, 0.07), wood_shield, par=self.shield_root)
        # Iron border rim around the shield
        part((0.0, 0.26, 0.01), (0.52, 0.07, 0.09), iron_rim, par=self.shield_root)
        part((0.0, -0.26, 0.01), (0.52, 0.07, 0.09), iron_rim, par=self.shield_root)
        part((-0.23, 0.0, 0.01), (0.07, 0.54, 0.09), iron_rim, par=self.shield_root)
        part((0.23, 0.0, 0.01), (0.07, 0.54, 0.09), iron_rim, par=self.shield_root)
        # Central gleaming steel boss
        part((0.0, 0.0, 0.05), (0.16, 0.16, 0.07), steel, par=self.shield_root)

        # Right stubby paw + sharp 3-pronged Trident Weapon!
        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 0.58, 0.12))
        part((0.0, -0.06, 0.10), (0.16, 0.16, 0.28), fur_dark, par=self.arm_r)
        self.trident_root = Entity(parent=self.arm_r, position=(0.06, 0.02, 0.20), rotation=(-16, 0, 0))
        # Long wooden/bronze polearm shaft pointing upward-forward
        part((0.0, 0.34, 0.0), (0.065, 1.32, 0.065), wood_haft, par=self.trident_root)
        # Golden-bronze decorative collar & trident crossbar
        part((0.0, 0.96, 0.0), (0.46, 0.08, 0.08), gold_trim, par=self.trident_root)
        # Three sharp gleaming steel prongs (tall center tine + flanking outer prongs)
        part((0.0, 1.24, 0.0), (0.065, 0.52, 0.045), steel, par=self.trident_root)
        part((0.0, 1.52, 0.0), (0.04, 0.12, 0.035), steel_tip, par=self.trident_root)
        part((-0.20, 1.16, 0.0), (0.055, 0.38, 0.045), steel, par=self.trident_root, rot=(0, 0, 8))
        part((-0.22, 1.36, 0.0), (0.035, 0.10, 0.035), steel_tip, par=self.trident_root, rot=(0, 0, 8))
        part((0.20, 1.16, 0.0), (0.055, 0.38, 0.045), steel, par=self.trident_root, rot=(0, 0, -8))
        part((0.22, 1.36, 0.0), (0.035, 0.10, 0.035), steel_tip, par=self.trident_root, rot=(0, 0, -8))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.94, 0.03, 0.88),
            color=color.rgba32(12, 14, 22, 112),
            shader=unlit_shader,
            unlit=True,
        )

        self._pop_bits = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.14, 0.10, 0.10),
                color=color.rgb32(*(fur_gray if i % 2 == 0 else stripe_white)),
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
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 178, 66), enabled=False),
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
        in_view = dist2 <= (56.0 * 56.0)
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
            ecol = color.rgb32(255, 72, 48) if angry_eyes else color.rgb32(255, 206, 82)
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
            t_fall = min(1.0, m.death_timer / 0.36)
            self.body_pivot.rotation_x = -88.0 * (t_fall * t_fall)
            self.body_pivot.rotation_z = 0.0
            self.body_pivot.y = 0.12 * (1.0 - t_fall)
            for i, bp in enumerate(self._pop_bits):
                _set_enabled(bp, True)
                ang = i * (2.0 * math.pi / len(self._pop_bits)) + 0.4
                tb = min(1.0, m.death_timer / 0.85)
                bp.position = (
                    math.cos(ang) * (0.25 + tb * 1.1),
                    max(0.08, 0.72 + tb * 0.95 - tb * tb * 1.7),
                    math.sin(ang) * (0.25 + tb * 1.1),
                )
                bp.rotation = (tb * 220.0 + i * 40.0, tb * 160.0, tb * 130.0)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Waddling squat badger gait + defensive shield brace + trident jab on attack!
        self.body_pivot.rotation_x = 0.0
        swing = math.sin(m.walk_phase) * 28.0 * m.speed_ratio
        waddle = math.sin(m.walk_phase) * 5.0 * m.speed_ratio
        bob = abs(math.sin(m.walk_phase)) * 0.05 * m.speed_ratio
        self.body_pivot.y = bob
        self.body_pivot.rotation_z = waddle
        self.leg_l.rotation_x = swing
        self.leg_r.rotation_x = -swing
        self.head_pivot.rotation_z = math.sin(time_s * 2.6 + m.home_x) * 4.0

        # Shield arm braces forward when engaged
        self.arm_l.rotation_y = 20.0 if m.engaged else 6.0
        self.arm_l.rotation_x = -6.0 if m.engaged else -swing * 0.25

        # Trident arm thrusts sharply forward during attack swing!
        if m.attack_swing_timer > 0.0:
            prog = 1.0 - (m.attack_swing_timer / 0.30)
            thrust = math.sin(prog * math.pi)
            self.arm_r.rotation_x = 58.0 * thrust
            self.arm_r.z = 0.12 + 0.36 * thrust
        elif m.engaged:
            self.arm_r.rotation_x = 18.0 + math.sin(m.walk_phase) * 8.0
            self.arm_r.z = 0.16
        else:
            self.arm_r.rotation_x = -swing * 0.35
            self.arm_r.z = 0.12

        if not show_ui or dist2 > (24.0 * 24.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 1.88, m.z))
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

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry_eyes else color.rgb32(236, 236, 224)
        self.label_text.position = (ux, uy + 0.024)


class BearVisual:
    """Chunky, lumbering 3D Taiga Bear (quadruped brown grizzly with snow-dusted shoulders and pale claws)."""

    _FUR_DARK = (44, 26, 16)
    _FUR_MID = (62, 36, 22)
    _FUR_WARM = (78, 46, 28)
    _SNOUT_TAN = (114, 80, 52)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        fur_dark = self._FUR_DARK
        fur_mid = self._FUR_MID
        fur_warm = self._FUR_WARM
        snout_tan = self._SNOUT_TAN
        nose_dark = (22, 18, 18)
        claw = (206, 198, 180)

        def part(pos, sc, rgb=fur_mid, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive and rgb != nose_dark:
                self._tint_parts.append((e, rgb))
            return e

        # Four sturdy bear legs with blocky paws & pale claws
        self.leg_fl = Entity(parent=self.body_pivot, position=(-0.34, 0.48, 0.42))
        part((0.0, -0.22, 0.0), (0.26, 0.46, 0.28), fur_dark, par=self.leg_fl)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_fl)
        part((0.0, -0.46, 0.24), (0.22, 0.06, 0.06), claw, par=self.leg_fl)

        self.leg_fr = Entity(parent=self.body_pivot, position=(0.34, 0.48, 0.42))
        part((0.0, -0.22, 0.0), (0.26, 0.46, 0.28), fur_dark, par=self.leg_fr)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_fr)
        part((0.0, -0.46, 0.24), (0.22, 0.06, 0.06), claw, par=self.leg_fr)

        self.leg_bl = Entity(parent=self.body_pivot, position=(-0.34, 0.48, -0.44))
        part((0.0, -0.22, 0.0), (0.26, 0.46, 0.28), fur_dark, par=self.leg_bl)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_bl)

        self.leg_br = Entity(parent=self.body_pivot, position=(0.34, 0.48, -0.44))
        part((0.0, -0.22, 0.0), (0.26, 0.46, 0.28), fur_dark, par=self.leg_br)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_br)

        # Massive barrel chest, muscular dark-brown shoulder hump & round stubby tail
        part((0.0, 0.78, -0.02), (0.94, 0.68, 1.24), fur_mid)
        part((0.0, 1.02, 0.24), (0.86, 0.34, 0.62), fur_warm)
        part((0.0, 0.84, -0.68), (0.22, 0.22, 0.18), fur_dark)

        # Broad bear head with lighter tan muzzle, dark nose, rounded ears & expressive eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.96, 0.64))
        part((0.0, 0.06, 0.16), (0.62, 0.50, 0.52), fur_mid, par=self.head_pivot)
        part((0.0, -0.02, 0.46), (0.36, 0.28, 0.30), snout_tan, par=self.head_pivot)
        part((0.0, 0.06, 0.62), (0.16, 0.11, 0.07), nose_dark, par=self.head_pivot)
        part((-0.24, 0.34, 0.08), (0.15, 0.15, 0.10), fur_dark, par=self.head_pivot)
        part((0.24, 0.34, 0.08), (0.15, 0.15, 0.10), fur_dark, par=self.head_pivot)

        eye_rgb = (255, 72, 48) if monster.temperament == "aggressive" else (246, 198, 92)
        self.eye_l = part((-0.17, 0.14, 0.43), (0.065, 0.065, 0.03), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.17, 0.14, 0.43), (0.065, 0.065, 0.03), eye_rgb, par=self.head_pivot, emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.28, 0.03, 1.56),
            color=color.rgba32(12, 14, 22, 118),
            shader=unlit_shader,
            unlit=True,
        )

        self._pop_bits = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.18, 0.12, 0.12),
                color=color.rgb32(*(fur_mid if i % 2 == 0 else fur_warm)),
                shader=lit_with_shadows_shader,
                enabled=False,
            )
            for i in range(6)
        ]

        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.16, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.010), color=color.rgb32(236, 198, 78), enabled=False),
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
        in_view = dist2 <= (56.0 * 56.0)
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
            ecol = color.rgb32(255, 72, 48) if angry_eyes else color.rgb32(246, 198, 92)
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
            self.body_pivot.rotation_z = 88.0 * (t_fall * t_fall)
            self.body_pivot.y = 0.16 * (1.0 - t_fall)
            for i, bp in enumerate(self._pop_bits):
                _set_enabled(bp, True)
                ang = i * (2.0 * math.pi / len(self._pop_bits)) + 0.4
                tb = min(1.0, m.death_timer / 0.85)
                bp.position = (
                    math.cos(ang) * (0.3 + tb * 1.2),
                    max(0.10, 0.85 + tb * 1.0 - tb * tb * 1.8),
                    math.sin(ang) * (0.3 + tb * 1.2),
                )
                bp.rotation = (tb * 200.0 + i * 40.0, tb * 150.0, tb * 120.0)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Heavy lumbering quadruped gait + rearing paw swipe when attacking
        swing = math.sin(m.walk_phase) * 26.0 * m.speed_ratio
        bob = abs(math.sin(m.walk_phase)) * 0.05 * m.speed_ratio
        self.body_pivot.y = bob
        self.body_pivot.rotation_z = math.sin(m.walk_phase) * 3.5 * m.speed_ratio
        self.leg_bl.rotation_x = -swing
        self.leg_br.rotation_x = swing
        self.head_pivot.rotation_z = math.sin(time_s * 1.9 + m.home_x) * 3.5

        if m.attack_swing_timer > 0.0:
            prog = 1.0 - (m.attack_swing_timer / 0.30)
            rear = math.sin(prog * math.pi)
            self.body_pivot.rotation_x = -22.0 * rear
            self.leg_fl.rotation_x = -65.0 * rear
            self.leg_fr.rotation_x = -65.0 * rear
        else:
            self.body_pivot.rotation_x = 0.0
            self.leg_fl.rotation_x = swing
            self.leg_fr.rotation_x = -swing

        if not show_ui or dist2 > (24.0 * 24.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 1.86, m.z))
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
        fill_w = 0.15 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.010)
        self.hp_fill.position = (ux - (0.15 - fill_w) * 0.5, uy)
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(236, 198, 78)

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry_eyes else color.rgb32(236, 236, 224)
        self.label_text.position = (ux, uy + 0.024)


class DwarvenMinerVisual:
    """Stout, bearded blocky Dwarven Miner wearing an iron headlamp helmet and wielding a Pickaxe."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.82, 0.82, 1.0),
            color=color.rgba32(10, 12, 18, 92),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False
        self._was_engaged_eyes: bool = monster.temperament == "aggressive"
        self._last_label: str = ""

        # Dwarven Miner palette (warm skin, auburn braided beard, steel helmet, leather vest)
        skin = (232, 184, 148)
        beard_main = (146, 68, 34)
        beard_shade = (112, 48, 22)
        tunic = (68, 86, 114)
        leather = (118, 74, 44)
        boot_dark = (58, 42, 32)
        helmet_iron = (118, 126, 140)
        helmet_rim = (86, 94, 108)
        belt_gold = (224, 178, 66)
        wood_handle = (128, 82, 46)
        pick_steel = (176, 186, 200)
        pick_tip = (218, 228, 240)

        def part(pos, sc, rgb=tunic, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._tint_parts.append((e, rgb))
            return e

        # Short, sturdy boots & legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.42, 0.0))
        part((0.0, -0.18, 0.0), (0.18, 0.34, 0.20), tunic, par=self.leg_l)
        part((0.0, -0.36, 0.04), (0.20, 0.14, 0.26), boot_dark, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.42, 0.0))
        part((0.0, -0.18, 0.0), (0.18, 0.34, 0.20), tunic, par=self.leg_r)
        part((0.0, -0.36, 0.04), (0.20, 0.14, 0.26), boot_dark, par=self.leg_r)

        # Broad barrel torso + leather miner's vest + brass belt buckle
        part((0.0, 0.72, 0.0), (0.58, 0.56, 0.34), tunic)
        part((0.0, 0.72, 0.02), (0.52, 0.50, 0.36), leather)
        part((0.0, 0.48, 0.0), (0.60, 0.12, 0.38), boot_dark)
        part((0.0, 0.48, 0.19), (0.14, 0.12, 0.04), belt_gold)

        # Left arm (sturdy sleeve + glove)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.38, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.18, 0.40, 0.18), tunic, par=self.arm_l)
        part((0.0, -0.40, 0.02), (0.17, 0.14, 0.18), skin, par=self.arm_l)

        # Right arm holding a blocky forged-iron Pickaxe!
        self.arm_r = Entity(parent=self.body_pivot, position=(0.38, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.18, 0.40, 0.18), tunic, par=self.arm_r)
        part((0.0, -0.40, 0.02), (0.17, 0.14, 0.18), skin, par=self.arm_r)

        self.pickaxe_pivot = Entity(parent=self.arm_r, position=(0.0, -0.38, 0.16), rotation=(42, 0, 0))
        # Oak pickaxe handle
        part((0.0, 0.18, 0.0), (0.07, 0.92, 0.07), wood_handle, par=self.pickaxe_pivot)
        # Forged steel pickaxe collar & curved dual-point head
        part((0.0, 0.58, 0.0), (0.12, 0.14, 0.16), pick_steel, par=self.pickaxe_pivot)
        part((0.0, 0.58, 0.22), (0.08, 0.10, 0.34), pick_steel, par=self.pickaxe_pivot, rot=(14, 0, 0))
        part((0.0, 0.53, 0.40), (0.07, 0.08, 0.16), pick_tip, par=self.pickaxe_pivot, rot=(28, 0, 0))
        part((0.0, 0.58, -0.22), (0.08, 0.10, 0.32), pick_steel, par=self.pickaxe_pivot, rot=(-14, 0, 0))
        part((0.0, 0.53, -0.38), (0.07, 0.08, 0.14), pick_tip, par=self.pickaxe_pivot, rot=(-26, 0, 0))

        # Head + bushy braided beard + riveted iron miner's helmet with glowing headlamp!
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.04, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.38, 0.40), skin, par=self.head_pivot)
        # Nose
        part((0.0, 0.17, 0.22), (0.10, 0.09, 0.08), (214, 158, 126), par=self.head_pivot)
        # Thick braided beard & mustache cascading down the chest
        part((0.0, 0.08, 0.21), (0.36, 0.12, 0.10), beard_main, par=self.head_pivot)
        part((0.0, -0.10, 0.20), (0.38, 0.28, 0.12), beard_main, par=self.head_pivot)
        part((0.0, -0.28, 0.20), (0.28, 0.18, 0.11), beard_shade, par=self.head_pivot)
        # Iron miner's helmet + rim + glowing warm headlamp
        part((0.0, 0.38, 0.0), (0.48, 0.18, 0.46), helmet_iron, par=self.head_pivot)
        part((0.0, 0.30, 0.02), (0.54, 0.08, 0.52), helmet_rim, par=self.head_pivot)
        part((0.0, 0.38, 0.25), (0.16, 0.12, 0.08), (255, 224, 108), par=self.head_pivot, emissive=True)

        # Eyes (shift red if provoked)
        self.eye_l = part((-0.10, 0.23, 0.205), (0.06, 0.06, 0.04), (42, 34, 28), par=self.head_pivot, emissive=True)
        self.eye_r = part((0.10, 0.23, 0.205), (0.06, 0.06, 0.04), (42, 34, 28), par=self.head_pivot, emissive=True)

        # Floating 2D overhead HP bar + name badge
        self.hp_bg = Entity(parent=ui_parent, model="quad", scale=(0.156, 0.015), color=color.rgba32(14, 14, 20, 220), enabled=False)
        self.hp_fill = Entity(parent=ui_parent, model="quad", scale=(0.150, 0.010), color=color.rgb32(236, 198, 78), enabled=False)
        self.label_text = Text(
            parent=ui_parent,
            text="",
            origin=(0, 0),
            scale=0.66,
            color=color.rgb32(236, 236, 224),
            use_tags=False,
            enabled=False,
        )
        for idx, uie in enumerate((self.hp_bg, self.hp_fill, self.label_text)):
            uie.setBin("fixed", 24 + idx)
            uie.setDepthTest(False)
            uie.setDepthWrite(False)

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
        in_view = dist2 <= (56.0 * 56.0)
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
            ecol = color.rgb32(255, 68, 52) if angry_eyes else color.rgb32(42, 34, 28)
            self.eye_l.color = ecol
            self.eye_r.color = ecol

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 118, 102)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation_x = -88.0 * fall
            self.body_pivot.y = -0.35 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.06:
            sw = math.sin(m.walk_phase) * 26.0 * speed_ratio
            self.leg_l.rotation_x = sw
            self.leg_r.rotation_x = -sw
            self.arm_l.rotation_x = -sw * 0.65
            self.arm_r.rotation_x = sw * 0.45 - 12.0
            self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.045 * speed_ratio
        else:
            idle = math.sin(time_s * 2.2) * 2.4
            self.leg_l.rotation_x = 0.0
            self.leg_r.rotation_x = 0.0
            self.arm_l.rotation_x = idle
            self.arm_r.rotation_x = -14.0 - idle
            self.body_pivot.y = 0.0

        if m.attack_swing_timer > 0.0:
            prog = 1.0 - (m.attack_swing_timer / 0.32)
            chop = -115.0 * math.sin(prog * math.pi)
            self.arm_r.rotation_x = chop
            self.body_pivot.rotation_x = 12.0 * math.sin(prog * math.pi)
        else:
            self.body_pivot.rotation_x = 0.0

        if not show_ui or dist2 > (28.0 * 28.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 1.85, m.z))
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
        fill_w = 0.15 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.010)
        self.hp_fill.position = (ux - (0.15 - fill_w) * 0.5, uy)
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(236, 198, 78)

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry_eyes else color.rgb32(236, 236, 224)
        self.label_text.position = (ux, uy + 0.024)


class ZombieDwarfVisual:
    """Decayed, corpse-blue Zombie Dwarf wearing a dented miner's helmet and swinging a Pickaxe."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.82, 0.82, 1.0),
            color=color.rgba32(10, 12, 18, 96),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        # Gross corpse-blue / sickly slate-teal decaying dwarf palette
        skin_blue = (98, 148, 168)
        skin_rot = (72, 124, 110)
        skin_bruise = (82, 92, 134)
        beard_matted = (64, 72, 78)
        beard_rot = (52, 68, 62)
        tunic_torn = (48, 56, 72)
        leather_rot = (76, 62, 52)
        boot_dark = (42, 38, 44)
        helmet_rust = (84, 92, 102)
        helmet_dent = (64, 70, 80)
        wood_handle = (94, 68, 46)
        pick_iron = (138, 148, 162)
        pick_edge = (182, 198, 212)

        def part(pos, sc, rgb=tunic_torn, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._tint_parts.append((e, rgb))
            return e

        # Short, sturdy legs & scuffed boots
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.42, 0.0))
        part((0.0, -0.18, 0.0), (0.18, 0.34, 0.20), tunic_torn, par=self.leg_l)
        part((0.0, -0.36, 0.04), (0.20, 0.14, 0.26), boot_dark, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.42, 0.0))
        part((0.0, -0.18, 0.0), (0.18, 0.34, 0.20), tunic_torn, par=self.leg_r)
        part((0.0, -0.36, 0.04), (0.20, 0.14, 0.26), boot_dark, par=self.leg_r)

        # Broad hunched dwarven torso + tattered mining vest + exposed blue-green rot patch
        part((0.0, 0.72, 0.0), (0.58, 0.56, 0.34), tunic_torn)
        part((0.0, 0.72, 0.02), (0.50, 0.48, 0.36), leather_rot)
        part((-0.14, 0.66, 0.20), (0.16, 0.14, 0.04), skin_rot)
        part((0.0, 0.48, 0.0), (0.60, 0.12, 0.38), boot_dark)

        # Left arm (outstretched zombie-like clawing blue hand)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.38, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.18, 0.40, 0.18), tunic_torn, par=self.arm_l)
        part((0.0, -0.40, 0.02), (0.17, 0.14, 0.18), skin_blue, par=self.arm_l)
        part((0.0, -0.34, 0.11), (0.09, 0.08, 0.05), skin_rot, par=self.arm_l)

        # Right arm wielding a forged Pickaxe
        self.arm_r = Entity(parent=self.body_pivot, position=(0.38, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.18, 0.40, 0.18), tunic_torn, par=self.arm_r)
        part((0.0, -0.40, 0.02), (0.17, 0.14, 0.18), skin_blue, par=self.arm_r)

        self.pickaxe_pivot = Entity(parent=self.arm_r, position=(0.0, -0.38, 0.16), rotation=(44, 0, 0))
        part((0.0, 0.18, 0.0), (0.07, 0.92, 0.07), wood_handle, par=self.pickaxe_pivot)
        part((0.0, 0.58, 0.0), (0.12, 0.14, 0.16), pick_iron, par=self.pickaxe_pivot)
        part((0.0, 0.58, 0.22), (0.08, 0.10, 0.34), pick_iron, par=self.pickaxe_pivot, rot=(14, 0, 0))
        part((0.0, 0.53, 0.40), (0.07, 0.08, 0.16), pick_edge, par=self.pickaxe_pivot, rot=(28, 0, 0))
        part((0.0, 0.58, -0.22), (0.08, 0.10, 0.32), pick_iron, par=self.pickaxe_pivot, rot=(-14, 0, 0))
        part((0.0, 0.53, -0.38), (0.07, 0.08, 0.14), pick_edge, par=self.pickaxe_pivot, rot=(-26, 0, 0))

        # Decaying blue head + blotchy rot spots + scraggly matted beard + crooked miner's helmet
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.04, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.38, 0.40), skin_blue, par=self.head_pivot)
        part((0.14, 0.24, 0.19), (0.12, 0.10, 0.06), skin_rot, par=self.head_pivot)
        part((-0.13, 0.14, 0.19), (0.11, 0.09, 0.06), skin_bruise, par=self.head_pivot)
        part((0.0, 0.17, 0.22), (0.10, 0.09, 0.08), skin_bruise, par=self.head_pivot)
        # Scraggly matted gray-green beard
        part((0.0, 0.08, 0.21), (0.36, 0.12, 0.10), beard_matted, par=self.head_pivot)
        part((0.0, -0.10, 0.20), (0.36, 0.26, 0.12), beard_matted, par=self.head_pivot)
        part((0.06, -0.26, 0.20), (0.24, 0.16, 0.11), beard_rot, par=self.head_pivot, rot=(0, 0, -6))
        # Crooked dented iron helmet with eerie pale-teal headlamp
        part((0.0, 0.38, 0.0), (0.48, 0.18, 0.46), helmet_rust, par=self.head_pivot, rot=(0, 0, 5))
        part((0.0, 0.30, 0.02), (0.54, 0.08, 0.52), helmet_dent, par=self.head_pivot, rot=(0, 0, 5))
        part((0.0, 0.38, 0.25), (0.15, 0.11, 0.08), (112, 242, 232), par=self.head_pivot, emissive=True)

        # Always-aggressive glowing crimson undead eyes
        self.eye_l = part((-0.10, 0.23, 0.205), (0.07, 0.07, 0.04), (255, 58, 48), par=self.head_pivot, emissive=True)
        self.eye_r = part((0.10, 0.23, 0.205), (0.07, 0.07, 0.04), (255, 58, 48), par=self.head_pivot, emissive=True)

        # Floating 2D overhead HP bar + name badge
        self.hp_bg = Entity(parent=ui_parent, model="quad", scale=(0.156, 0.015), color=color.rgba32(14, 14, 20, 220), enabled=False)
        self.hp_fill = Entity(parent=ui_parent, model="quad", scale=(0.150, 0.010), color=color.rgb32(242, 76, 64), enabled=False)
        self.label_text = Text(
            parent=ui_parent,
            text="",
            origin=(0, 0),
            scale=0.66,
            color=color.rgb32(255, 196, 178),
            use_tags=False,
            enabled=False,
        )
        for idx, uie in enumerate((self.hp_bg, self.hp_fill, self.label_text)):
            uie.setBin("fixed", 24 + idx)
            uie.setDepthTest(False)
            uie.setDepthWrite(False)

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
        in_view = dist2 <= (56.0 * 56.0)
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

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 118, 102)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation_x = -88.0 * fall
            self.body_pivot.y = -0.35 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Shuffling undead gait with outstretched left arm and raised pickaxe
        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.06:
            sw = math.sin(m.walk_phase) * 24.0 * speed_ratio
            self.leg_l.rotation_x = sw
            self.leg_r.rotation_x = -sw
            self.arm_l.rotation_x = -62.0 + math.sin(m.walk_phase) * 8.0
            self.arm_r.rotation_x = sw * 0.45 - 24.0
            self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.04 * speed_ratio
            self.body_pivot.rotation_z = math.sin(m.walk_phase) * 4.5
        else:
            idle = math.sin(time_s * 2.4) * 3.0
            self.leg_l.rotation_x = 0.0
            self.leg_r.rotation_x = 0.0
            self.arm_l.rotation_x = -54.0 + idle
            self.arm_r.rotation_x = -22.0 - idle
            self.body_pivot.y = 0.0
            self.body_pivot.rotation_z = 2.0

        if m.attack_swing_timer > 0.0:
            prog = 1.0 - (m.attack_swing_timer / 0.32)
            chop = -120.0 * math.sin(prog * math.pi)
            self.arm_r.rotation_x = chop
            self.body_pivot.rotation_x = 14.0 * math.sin(prog * math.pi)
        else:
            self.body_pivot.rotation_x = 6.0  # slight undead hunch

        if not show_ui or dist2 > (28.0 * 28.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 1.85, m.z))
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
        fill_w = 0.15 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.010)
        self.hp_fill.position = (ux - (0.15 - fill_w) * 0.5, uy)
        self.hp_fill.color = color.rgb32(242, 76, 64)

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.position = (ux, uy + 0.024)


class PenguinVisual:
    """Small, cute blocky Alpine Peaks penguin with tuxedo plumage, orange beak, and side-to-side waddle."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.48, 0.48, 1.0),
            color=color.rgba32(10, 14, 24, 74),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False

        black = (28, 32, 42)
        white = (242, 246, 252)
        orange = (246, 152, 42)
        cheek_gold = (252, 206, 94)

        def part(pos, sc, rgb=black, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._tint_parts.append((e, rgb))
            return e

        # Little webbed orange feet
        self.foot_l = part((-0.11, 0.04, 0.06), (0.12, 0.07, 0.18), orange)
        self.foot_r = part((0.11, 0.04, 0.06), (0.12, 0.07, 0.18), orange)

        # Plump tuxedo body + snow-white belly + cute tail nub
        part((0.0, 0.34, 0.0), (0.38, 0.48, 0.32), black)
        part((0.0, 0.32, 0.14), (0.28, 0.40, 0.08), white)
        part((0.0, 0.14, -0.18), (0.14, 0.10, 0.12), black, rot=(-20, 0, 0))

        # Flapping side flippers
        self.flipper_l = Entity(parent=self.body_pivot, position=(-0.21, 0.46, 0.0))
        part((-0.03, -0.14, 0.0), (0.07, 0.30, 0.14), black, par=self.flipper_l, rot=(0, 0, 12))
        self.flipper_r = Entity(parent=self.body_pivot, position=(0.21, 0.46, 0.0))
        part((0.03, -0.14, 0.0), (0.07, 0.30, 0.14), black, par=self.flipper_r, rot=(0, 0, -12))

        # Round penguin head + golden cheek accents + orange beak + bright eyes
        part((0.0, 0.68, 0.01), (0.30, 0.26, 0.28), black)
        part((-0.14, 0.63, 0.08), (0.05, 0.09, 0.09), cheek_gold)
        part((0.14, 0.63, 0.08), (0.05, 0.09, 0.09), cheek_gold)
        part((0.0, 0.64, 0.19), (0.10, 0.07, 0.14), orange)
        part((-0.08, 0.71, 0.155), (0.05, 0.05, 0.03), white, emissive=True)
        part((0.08, 0.71, 0.155), (0.05, 0.05, 0.03), white, emissive=True)

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (52.0 * 52.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 130, 118)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.40)
            self.body_pivot.rotation_x = -88.0 * fall
            self.body_pivot.y = -0.18 * fall
            return

        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.05:
            waddle = math.sin(m.walk_phase * 1.35)
            self.body_pivot.rotation_z = waddle * 11.0 * speed_ratio
            self.body_pivot.y = abs(waddle) * 0.045 * speed_ratio
            self.flipper_l.rotation_z = 12.0 + abs(waddle) * 20.0
            self.flipper_r.rotation_z = -12.0 - abs(waddle) * 20.0
        else:
            self.body_pivot.rotation_z = 0.0
            self.body_pivot.y = 0.0
            idle_f = math.sin(time_s * 2.6 + m.home_x) * 4.0
            self.flipper_l.rotation_z = 8.0 + idle_f
            self.flipper_r.rotation_z = -8.0 - idle_f


class ButterflyVisual:
    """Small, colorful fluttering Golden Prairie butterfly hovering above the wildflowers."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.hover_h: float = float(getattr(monster, "hover_height", 1.1))
        self.phase: float = (monster.home_x * 1.7 + monster.home_z * 2.3) % 6.28
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y + self.hover_h, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))

        wing_main, wing_accent = getattr(monster, "wing_colors", ((248, 138, 36), (255, 224, 96)))
        body_dark = (34, 28, 38)

        # Slender butterfly body
        Entity(
            parent=self.body_pivot,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.05, 0.05, 0.24),
            color=color.rgb32(*body_dark),
            shader=unlit_shader,
            unlit=True,
        )

        # Hinged left & right colorful wings (forewing + hindwing + bright accent spot)
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.03, 0.0, 0.0))
        Entity(parent=self.wing_l, model="cube", position=(-0.15, 0.0, 0.06), scale=(0.28, 0.025, 0.20), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_l, model="cube", position=(-0.11, 0.0, -0.09), scale=(0.20, 0.025, 0.14), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_l, model="cube", position=(-0.18, 0.014, 0.07), scale=(0.10, 0.015, 0.08), color=color.rgb32(*wing_accent), shader=unlit_shader, unlit=True)

        self.wing_r = Entity(parent=self.body_pivot, position=(0.03, 0.0, 0.0))
        Entity(parent=self.wing_r, model="cube", position=(0.15, 0.0, 0.06), scale=(0.28, 0.025, 0.20), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_r, model="cube", position=(0.11, 0.0, -0.09), scale=(0.20, 0.025, 0.14), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_r, model="cube", position=(0.18, 0.014, 0.07), scale=(0.10, 0.015, 0.08), color=color.rgb32(*wing_accent), shader=unlit_shader, unlit=True)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (44.0 * 44.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return

        bob = math.sin(time_s * 4.2 + self.phase) * 0.22
        sway_x = math.cos(time_s * 2.1 + self.phase) * 0.16
        sway_z = math.sin(time_s * 1.9 + self.phase) * 0.16
        self.root.position = (m.x + sway_x, m.y + self.hover_h + bob, m.z + sway_z)
        self.root.rotation_y = m.facing_deg

        flap = math.sin(time_s * 16.5 + self.phase) * 48.0
        self.wing_l.rotation_z = flap
        self.wing_r.rotation_z = -flap


class SquirrelVisual:
    """Small, bushy-tailed blocky Emerald Valley squirrel that scampers playfully."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.36, 0.44, 1.0),
            color=color.rgba32(10, 14, 18, 68),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False

        fur_main = (156, 86, 42)
        fur_dark = (122, 64, 30)
        belly = (224, 194, 154)
        eye_dark = (26, 20, 18)

        def part(pos, sc, rgb=fur_main, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._tint_parts.append((e, rgb))
            return e

        # Little scampering paws
        self.paw_fl = part((-0.09, 0.06, 0.14), (0.07, 0.12, 0.09), fur_dark)
        self.paw_fr = part((0.09, 0.06, 0.14), (0.07, 0.12, 0.09), fur_dark)
        self.paw_bl = part((-0.10, 0.07, -0.12), (0.08, 0.14, 0.12), fur_dark)
        self.paw_br = part((0.10, 0.07, -0.12), (0.08, 0.14, 0.12), fur_dark)

        # Compact chestnut body + pale cream belly
        part((0.0, 0.19, 0.0), (0.24, 0.20, 0.36), fur_main)
        part((0.0, 0.13, 0.03), (0.18, 0.10, 0.28), belly)

        # Perky head + pointed ears + dark nose & button eyes
        part((0.0, 0.30, 0.20), (0.20, 0.18, 0.22), fur_main)
        part((0.0, 0.28, 0.32), (0.07, 0.05, 0.05), eye_dark)
        part((-0.07, 0.42, 0.18), (0.05, 0.09, 0.05), fur_dark)
        part((0.07, 0.42, 0.18), (0.05, 0.09, 0.05), fur_dark)
        part((-0.10, 0.32, 0.25), (0.03, 0.04, 0.04), eye_dark, emissive=True)
        part((0.10, 0.32, 0.25), (0.03, 0.04, 0.04), eye_dark, emissive=True)

        # Big fluffy curved upright bushy tail!
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.24, -0.18))
        part((0.0, 0.14, -0.10), (0.16, 0.26, 0.16), fur_main, par=self.tail_pivot, rot=(-28, 0, 0))
        part((0.0, 0.34, -0.12), (0.20, 0.24, 0.20), fur_dark, par=self.tail_pivot, rot=(14, 0, 0))
        part((0.0, 0.44, -0.02), (0.16, 0.14, 0.18), fur_main, par=self.tail_pivot, rot=(36, 0, 0))

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (46.0 * 46.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 130, 118)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.35)
            self.body_pivot.rotation_z = 88.0 * fall
            self.body_pivot.y = -0.10 * fall
            return

        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.05:
            hop = abs(math.sin(m.walk_phase * 1.45))
            self.body_pivot.y = hop * 0.14 * speed_ratio
            self.body_pivot.rotation_x = -math.sin(m.walk_phase * 1.45) * 14.0 * speed_ratio
            self.tail_pivot.rotation_x = math.sin(m.walk_phase * 1.45) * 18.0
        else:
            self.body_pivot.y = 0.0
            self.body_pivot.rotation_x = 0.0
            self.tail_pivot.rotation_x = math.sin(time_s * 3.8 + m.home_x) * 8.0


class StoatVisual:
    """Small, sleek winter-white Boreal Taiga stoat (ermine) with a jet-black tail tip."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.30, 0.56, 1.0),
            color=color.rgba32(12, 16, 24, 68),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False

        fur_white = (244, 246, 250)
        fur_cream = (228, 232, 238)
        tail_black = (24, 26, 32)
        nose_dark = (42, 34, 38)

        def part(pos, sc, rgb=fur_white, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._tint_parts.append((e, rgb))
            return e

        # Short nimble snow-white legs
        part((-0.07, 0.06, 0.20), (0.06, 0.12, 0.08), fur_cream)
        part((0.07, 0.06, 0.20), (0.06, 0.12, 0.08), fur_cream)
        part((-0.07, 0.06, -0.18), (0.06, 0.12, 0.09), fur_cream)
        part((0.07, 0.06, -0.18), (0.06, 0.12, 0.09), fur_cream)

        # Sleek elongated winter-ermine torso
        part((0.0, 0.16, 0.0), (0.19, 0.16, 0.52), fur_white)
        part((0.0, 0.22, 0.24), (0.16, 0.16, 0.18), fur_white, rot=(-12, 0, 0))

        # Small alert head + rounded ears + beady black eyes & dark nose
        part((0.0, 0.28, 0.34), (0.16, 0.14, 0.20), fur_white)
        part((0.0, 0.26, 0.45), (0.05, 0.04, 0.04), nose_dark)
        part((-0.06, 0.37, 0.30), (0.05, 0.06, 0.04), fur_cream)
        part((0.06, 0.37, 0.30), (0.05, 0.06, 0.04), fur_cream)
        part((-0.08, 0.30, 0.38), (0.03, 0.03, 0.03), tail_black, emissive=True)
        part((0.08, 0.30, 0.38), (0.03, 0.03, 0.03), tail_black, emissive=True)

        # Long slender white tail with signature jet-black ermine tip!
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.16, -0.26))
        part((0.0, 0.02, -0.12), (0.07, 0.07, 0.24), fur_white, par=self.tail_pivot, rot=(10, 0, 0))
        part((0.0, 0.05, -0.28), (0.08, 0.08, 0.14), tail_black, par=self.tail_pivot, rot=(14, 0, 0))

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (46.0 * 46.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 130, 118)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.35)
            self.body_pivot.rotation_z = 88.0 * fall
            self.body_pivot.y = -0.08 * fall
            return

        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.05:
            bound = math.sin(m.walk_phase * 1.55)
            self.body_pivot.y = abs(bound) * 0.13 * speed_ratio
            self.body_pivot.rotation_x = -bound * 16.0 * speed_ratio
            self.tail_pivot.rotation_y = math.cos(m.walk_phase * 1.55) * 16.0
        else:
            self.body_pivot.y = 0.0
            self.body_pivot.rotation_x = 0.0
            self.tail_pivot.rotation_y = math.sin(time_s * 3.2 + m.home_z) * 8.0


class FrogVisual:
    """Small emerald-green Lantern Fen marsh frog that hops along the boggy banks."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        green = (78, 174, 82)
        dark_g = (52, 128, 62)
        belly = (182, 224, 134)
        eye_gold = (248, 226, 92)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.11, 0.0), scale=(0.24, 0.14, 0.28), color=color.rgb32(*green), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.06, 0.04), scale=(0.18, 0.07, 0.22), color=color.rgb32(*belly), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(-0.14, 0.07, -0.08), scale=(0.08, 0.11, 0.16), color=color.rgb32(*dark_g), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(0.14, 0.07, -0.08), scale=(0.08, 0.11, 0.16), color=color.rgb32(*dark_g), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(-0.08, 0.20, 0.10), scale=(0.07, 0.07, 0.07), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)
        Entity(parent=self.body_pivot, model="cube", position=(0.08, 0.20, 0.10), scale=(0.07, 0.07, 0.07), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (42.0 * 42.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        spd = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        self.body_pivot.y = abs(math.sin(m.walk_phase * 1.4)) * 0.18 * spd if spd > 0.05 else 0.0


class LizardVisual:
    """Small, zippy Petrified Badlands lizard with terracotta stripes and long swishing tail."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        sand = (198, 134, 74)
        stripe = (146, 78, 48)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.08, 0.0), scale=(0.16, 0.10, 0.42), color=color.rgb32(*sand), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.11, 0.24), scale=(0.14, 0.09, 0.16), color=color.rgb32(*stripe), shader=lit_with_shadows_shader)
        for lx, lz in ((-0.12, 0.14), (0.12, 0.14), (-0.12, -0.14), (0.12, -0.14)):
            Entity(parent=self.body_pivot, model="cube", position=(lx, 0.04, lz), scale=(0.08, 0.05, 0.08), color=color.rgb32(*stripe), shader=lit_with_shadows_shader)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 0.07, -0.22))
        Entity(parent=self.tail, model="cube", position=(0.0, 0.0, -0.18), scale=(0.08, 0.06, 0.36), color=color.rgb32(*stripe), shader=lit_with_shadows_shader)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (42.0 * 42.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        spd = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        self.tail.rotation_y = math.sin(m.walk_phase * 2.0) * 26.0 * spd


class CrabVisual:
    """Bright coral-red Coral Cove beach crab with raised pincers and eye stalks."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        red = (228, 78, 58)
        dark_r = (176, 52, 40)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.12, 0.0), scale=(0.34, 0.14, 0.24), color=color.rgb32(*red), shader=lit_with_shadows_shader)
        self.claw_l = Entity(parent=self.body_pivot, model="cube", position=(-0.22, 0.18, 0.16), scale=(0.12, 0.11, 0.16), color=color.rgb32(*dark_r), shader=lit_with_shadows_shader)
        self.claw_r = Entity(parent=self.body_pivot, model="cube", position=(0.22, 0.18, 0.16), scale=(0.12, 0.11, 0.16), color=color.rgb32(*dark_r), shader=lit_with_shadows_shader)
        for side in (-1, 1):
            for lz in (-0.08, 0.0, 0.08):
                Entity(parent=self.body_pivot, model="cube", position=(side * 0.22, 0.05, lz), scale=(0.12, 0.05, 0.05), color=color.rgb32(*dark_r), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(-0.09, 0.23, 0.10), scale=(0.04, 0.08, 0.04), color=color.rgb32(24, 24, 28), shader=unlit_shader, unlit=True)
        Entity(parent=self.body_pivot, model="cube", position=(0.09, 0.23, 0.10), scale=(0.04, 0.08, 0.04), color=color.rgb32(24, 24, 28), shader=unlit_shader, unlit=True)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (42.0 * 42.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        snip = math.sin(time_s * 5.0 + m.home_x) * 0.03
        self.claw_l.y = 0.18 + snip
        self.claw_r.y = 0.18 - snip


class GlowMothVisual:
    """Floating bioluminescent Will-o'-Wisp orb with rotating aura and orbiting spark motes."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.hover_h: float = float(getattr(monster, "hover_height", 1.35))
        self.phase: float = (monster.home_x * 1.9 + monster.home_z * 1.3) % 6.28
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y + self.hover_h, monster.z))
        is_v = bool(getattr(monster, "is_violet", False))
        aura_rgb = (196, 112, 255) if is_v else (74, 242, 232)
        core_rgb = (248, 224, 255) if is_v else (222, 255, 252)

        # Bright luminous orb core
        self.core = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.20, 0.20, 0.20),
            rotation=(45, 45, 0),
            color=color.rgb32(*core_rgb),
            shader=unlit_shader,
            unlit=True,
        )
        # Translucent rotating diamond aura around the orb
        self.aura = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.34, 0.34, 0.34),
            rotation=(25, 45, 25),
            color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 140),
            shader=unlit_shader,
            unlit=True,
        )
        # Two tiny orbiting wisp sparks
        self.spark_a = Entity(
            parent=self.root,
            model="cube",
            scale=0.075,
            color=color.rgb32(*core_rgb),
            shader=unlit_shader,
            unlit=True,
        )
        self.spark_b = Entity(
            parent=self.root,
            model="cube",
            scale=0.065,
            color=color.rgb32(*aura_rgb),
            shader=unlit_shader,
            unlit=True,
        )

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (48.0 * 48.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        bob = math.sin(time_s * 2.6 + self.phase) * 0.28
        self.root.position = (m.x, m.y + self.hover_h + bob, m.z)
        pulse = 1.0 + 0.14 * math.sin(time_s * 4.5 + self.phase)
        self.core.scale = (0.20 * pulse, 0.20 * pulse, 0.20 * pulse)
        self.core.rotation_y = time_s * 55.0
        self.aura.rotation_y = -time_s * 40.0
        self.aura.rotation_x = time_s * 28.0
        a1 = time_s * 3.0 + self.phase
        self.spark_a.position = (math.cos(a1) * 0.34, math.sin(a1 * 1.4) * 0.16, math.sin(a1) * 0.34)
        self.spark_b.position = (math.cos(-a1 * 1.3 + 2.0) * 0.28, -0.18 + math.cos(a1) * 0.10, math.sin(-a1 * 1.3 + 2.0) * 0.28)


class SnakeVisual:
    """Simple crimson-red Lantern Fen snake with articulated slithering body segments."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        red_main = (206, 44, 42)
        red_dark = (154, 28, 30)
        eye_gold = (252, 224, 88)

        # Slightly wider blocky head + golden eyes + tiny dark tongue
        self.head = Entity(parent=self.root, position=(0.0, 0.08, 0.34))
        Entity(parent=self.head, model="cube", position=(0.0, 0.0, 0.0), scale=(0.18, 0.11, 0.22), color=color.rgb32(*red_main), shader=lit_with_shadows_shader)
        Entity(parent=self.head, model="cube", position=(-0.07, 0.04, 0.06), scale=(0.04, 0.04, 0.04), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)
        Entity(parent=self.head, model="cube", position=(0.07, 0.04, 0.06), scale=(0.04, 0.04, 0.04), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)
        Entity(parent=self.head, model="cube", position=(0.0, -0.01, 0.14), scale=(0.04, 0.02, 0.09), color=color.rgb32(64, 18, 22), shader=unlit_shader, unlit=True)

        # 5 tapering crimson body segments for smooth sinusoidal S-wave slithering
        self.segments: list[Entity] = []
        seg_specs = (
            (0.14, 0.14, 0.10, 0.22, red_dark),
            (-0.04, 0.13, 0.09, 0.22, red_main),
            (-0.22, 0.11, 0.08, 0.22, red_dark),
            (-0.38, 0.09, 0.07, 0.20, red_main),
            (-0.54, 0.06, 0.06, 0.18, red_dark),
        )
        for sz, sw, sh, sl, srgb in seg_specs:
            seg = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, sh * 0.5 + 0.02, sz),
                scale=(sw, sh, sl),
                color=color.rgb32(*srgb),
                shader=lit_with_shadows_shader,
            )
            self.segments.append(seg)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (44.0 * 44.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        spd = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        amp = 0.04 + 0.11 * spd
        ph = m.walk_phase * 1.4 if spd > 0.05 else time_s * 2.2 + m.home_x
        self.head.x = math.sin(ph) * amp * 0.45
        for idx, seg in enumerate(self.segments):
            wave = math.sin(ph - (idx + 1) * 0.85)
            seg.x = wave * amp
            seg.rotation_y = math.cos(ph - (idx + 1) * 0.85) * 18.0


class MushroomVisual:
    """Short, plump blocky Mushroom Hollow creature with orbiting golden-yellow magic sparkles."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.68, 0.68, 1.0),
            color=color.rgba32(12, 10, 22, 84),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False
        self._was_engaged_eyes: bool = monster.temperament == "aggressive"
        self._last_label: str = ""

        stalk_cream = (232, 224, 206)
        stalk_shade = (204, 194, 174)
        cap_main = (154, 82, 212)
        cap_top = (178, 104, 232)
        spot_gold = (255, 228, 118)
        spark_yellow = (255, 224, 72)
        spark_bright = (255, 250, 196)

        def part(pos, sc, rgb=stalk_cream, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._tint_parts.append((e, rgb))
            return e

        # Stubby little waddling mushroom feet
        self.foot_l = part((-0.12, 0.07, 0.02), (0.14, 0.14, 0.18), stalk_shade)
        self.foot_r = part((0.12, 0.07, 0.02), (0.14, 0.14, 0.18), stalk_shade)

        # Short plump cream stalk torso
        part((0.0, 0.34, 0.0), (0.40, 0.44, 0.38), stalk_cream)
        part((0.0, 0.56, 0.0), (0.46, 0.10, 0.44), stalk_shade)  # underside gills

        # Wide spotted mushroom cap
        part((0.0, 0.72, 0.0), (0.82, 0.26, 0.82), cap_main)
        part((0.0, 0.90, 0.0), (0.58, 0.16, 0.58), cap_top)
        # Luminous golden cap spots
        part((-0.24, 0.86, 0.22), (0.14, 0.06, 0.14), spot_gold, emissive=True)
        part((0.26, 0.86, -0.18), (0.13, 0.06, 0.13), spot_gold, emissive=True)
        part((0.14, 0.99, 0.14), (0.11, 0.05, 0.11), spot_gold, emissive=True)
        part((-0.18, 0.99, -0.16), (0.10, 0.05, 0.10), spot_gold, emissive=True)

        # Expressive eyes on the stalk (golden when peaceful, bright red when provoked)
        self.eye_l = part((-0.09, 0.38, 0.20), (0.07, 0.07, 0.04), (255, 224, 96), emissive=True)
        self.eye_r = part((0.09, 0.38, 0.20), (0.07, 0.07, 0.04), (255, 224, 96), emissive=True)

        # 4 orbiting golden-yellow magic sparkles around the Mushroom!
        self.sparkles: list[tuple[Entity, float, float, float]] = []
        for idx in range(4):
            sc_s = 0.085 if idx % 2 == 0 else 0.068
            sp = Entity(
                parent=self.root,
                model="cube",
                scale=(sc_s, sc_s, sc_s),
                rotation=(45, 45, 0),
                color=color.rgb32(*(spark_bright if idx % 2 == 0 else spark_yellow)),
                shader=unlit_shader,
                unlit=True,
            )
            self.sparkles.append((sp, idx * (math.pi * 0.5), 0.58 + (idx % 2) * 0.14, 0.45 + idx * 0.16))

        # Yellow casting orb flare when launching SporeBolt
        self.cast_orb = part((0.0, 0.72, 0.52), (0.20, 0.20, 0.20), spark_yellow, emissive=True, rot=(35, 45, 35))
        self.cast_orb.enabled = False

        # Floating 2D overhead HP bar + name badge
        self.hp_bg = Entity(parent=ui_parent, model="quad", scale=(0.156, 0.015), color=color.rgba32(14, 14, 20, 220), enabled=False)
        self.hp_fill = Entity(parent=ui_parent, model="quad", scale=(0.150, 0.010), color=color.rgb32(236, 198, 78), enabled=False)
        self.label_text = Text(
            parent=ui_parent,
            text="",
            origin=(0, 0),
            scale=0.66,
            color=color.rgb32(236, 236, 224),
            use_tags=False,
            enabled=False,
        )
        for idx, uie in enumerate((self.hp_bg, self.hp_fill, self.label_text)):
            uie.setBin("fixed", 24 + idx)
            uie.setDepthTest(False)
            uie.setDepthWrite(False)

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
        in_view = dist2 <= (54.0 * 54.0)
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
            ecol = color.rgb32(255, 68, 52) if angry_eyes else color.rgb32(255, 224, 96)
            self.eye_l.color = ecol
            self.eye_r.color = ecol

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 118, 102)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.42)
            self.body_pivot.rotation_x = -88.0 * fall
            self.body_pivot.y = -0.22 * fall
            _set_enabled(self.cast_orb, False)
            for sp, _, _, _ in self.sparkles:
                _set_enabled(sp, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Slow bouncy waddle + orbiting golden magic sparkles
        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.05:
            w = math.sin(m.walk_phase * 1.3)
            self.body_pivot.y = abs(w) * 0.07 * speed_ratio
            self.body_pivot.rotation_z = w * 8.0 * speed_ratio
        else:
            self.body_pivot.y = math.sin(time_s * 2.4 + m.home_x) * 0.02
            self.body_pivot.rotation_z = 0.0

        casting = m.attack_swing_timer > 0.0
        _set_enabled(self.cast_orb, casting)
        if casting:
            self.cast_orb.rotation_y = time_s * 280.0
            self.body_pivot.scale_y = 1.0 + 0.12 * math.sin((1.0 - m.attack_swing_timer / 0.38) * math.pi)
        else:
            self.body_pivot.scale_y = 1.0

        orbit_spd = 3.6 if casting else 1.9
        for sp, ph, rad, base_y in self.sparkles:
            _set_enabled(sp, True)
            ang = time_s * orbit_spd + ph
            sp.position = (
                math.cos(ang) * rad,
                base_y + math.sin(time_s * 3.4 + ph) * 0.16,
                math.sin(ang) * rad,
            )
            sp.rotation_y = time_s * 120.0

        if not show_ui or dist2 > (26.0 * 26.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 1.32, m.z))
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
        fill_w = 0.15 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.010)
        self.hp_fill.position = (ux - (0.15 - fill_w) * 0.5, uy)
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(236, 198, 78)

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry_eyes else color.rgb32(236, 236, 224)
        self.label_text.position = (ux, uy + 0.024)


class RedSalamanderVisual:
    """Solitary aggressive crimson-and-black Lantern Fen salamander with slithering S-curve body & tail."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._base_colors: list[tuple[Entity, object]] = []
        self._is_flashing: bool = False
        self._last_label: str = ""

        red_main = (206, 44, 42)
        red_bright = (228, 68, 52)
        black_band = (26, 26, 32)
        belly_dark = (88, 22, 24)
        eye_amber = (255, 210, 66)

        def part(parent: Entity, pos: tuple[float, float, float], scale: tuple[float, float, float], rgb: tuple[int, int, int], rot: tuple[float, float, float] = (0.0, 0.0, 0.0), emissive: bool = False) -> Entity:
            e = Entity(
                parent=parent,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            self._base_colors.append((e, e.color))
            return e

        # Low-slung crimson torso with obsidian-black saddle bands (proud of torso top to avoid Z-fighting)
        part(self.body_pivot, (0.0, 0.24, 0.04), (0.44, 0.24, 0.78), red_main)
        part(self.body_pivot, (0.0, 0.14, 0.04), (0.36, 0.10, 0.70), belly_dark)
        part(self.body_pivot, (0.0, 0.295, 0.22), (0.46, 0.16, 0.16), black_band)
        part(self.body_pivot, (0.0, 0.295, -0.14), (0.46, 0.16, 0.16), black_band)
        part(self.body_pivot, (0.0, 0.395, 0.04), (0.10, 0.08, 0.62), red_bright)

        # Broad flat salamander head + black snout stripe + glowing amber eyes
        self.head = Entity(parent=self.body_pivot, position=(0.0, 0.28, 0.56))
        part(self.head, (0.0, 0.0, 0.04), (0.40, 0.22, 0.38), red_bright)
        part(self.head, (0.0, 0.02, 0.20), (0.32, 0.16, 0.14), black_band)
        part(self.head, (-0.15, 0.08, 0.10), (0.08, 0.08, 0.08), eye_amber, emissive=True)
        part(self.head, (0.15, 0.08, 0.10), (0.08, 0.08, 0.08), eye_amber, emissive=True)

        # 4 splayed obsidian-and-red salamander legs
        self.legs: list[Entity] = []
        for lx, lz in ((-0.32, 0.26), (0.32, 0.26), (-0.32, -0.22), (0.32, -0.22)):
            lp = Entity(parent=self.body_pivot, position=(lx, 0.16, lz))
            part(lp, (0.0, -0.02, 0.0), (0.24, 0.12, 0.14), black_band)
            part(lp, (0.08 if lx > 0 else -0.08, -0.09, 0.04), (0.16, 0.10, 0.18), red_main)
            self.legs.append(lp)

        # 2-segment slithering red-and-black tail
        self.tail_base = Entity(parent=self.body_pivot, position=(0.0, 0.20, -0.38))
        part(self.tail_base, (0.0, 0.0, -0.24), (0.28, 0.18, 0.50), red_main)
        part(self.tail_base, (0.0, 0.032, -0.24), (0.30, 0.14, 0.14), black_band)
        self.tail_tip = Entity(parent=self.tail_base, position=(0.0, -0.02, -0.48))
        part(self.tail_tip, (0.0, 0.0, -0.22), (0.16, 0.12, 0.46), black_band)
        part(self.tail_tip, (0.0, 0.0, -0.44), (0.10, 0.08, 0.16), red_bright)

        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            rotation_x=90,
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(1.1, 1.55),
            color=color.rgba32(0, 0, 0, 82),
            shader=unlit_shader,
            unlit=True,
        )

        # Overhead HP bar & status label
        self.hp_bg = _ui_layer(
            Entity(parent=ui_parent, model="quad", scale=(0.156, 0.015), color=color.rgba32(14, 16, 22, 220), enabled=False),
            12,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_parent, model="quad", scale=(0.15, 0.010), color=color.rgb32(236, 72, 64), enabled=False),
            13,
        )
        self.label_text = _ui_layer(
            Text(parent=ui_parent, text="", origin=(0, 0), scale=0.60, color=color.rgb32(255, 196, 178), use_tags=False, enabled=False),
            14,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        dx = m.x - px
        dz = m.z - pz
        dist2 = dx * dx + dz * dz
        in_range = dist2 <= (68.0 * 68.0)
        _set_enabled(self.root, in_range)
        _set_enabled(self.shadow, in_range and m.alive)
        if not in_range:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)
        self.shadow.rotation_y = m.facing_deg

        # Hit flash
        flashing = m.hit_flash_timer > 0.0
        if flashing != self._is_flashing:
            self._is_flashing = flashing
            for e, orig in self._base_colors:
                e.color = color.rgb32(255, 180, 160) if flashing else orig

        if not m.alive:
            fall_t = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation_z = fall_t * 90.0
            self.body_pivot.y = -0.06 * fall_t
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Slithering S-curve body, leg paddle & tail whip
        sway = math.sin(m.walk_phase * 1.4 + time_s * 1.8)
        amp = 1.0 if m.speed_ratio > 0.08 else 0.25
        self.body_pivot.rotation_y = sway * 11.0 * amp
        self.head.rotation_y = -sway * 14.0 * amp
        self.tail_base.rotation_y = -sway * 22.0 * amp
        self.tail_tip.rotation_y = sway * 26.0 * amp
        for idx, lp in enumerate(self.legs):
            sign = 1.0 if idx in (0, 3) else -1.0
            lp.rotation_y = sway * 24.0 * sign * amp

        # Melee bite lunge
        if m.attack_swing_timer > 0.0:
            p = math.sin((1.0 - m.attack_swing_timer / 0.35) * math.pi)
            self.body_pivot.z = 0.28 * max(0.0, p)
        else:
            self.body_pivot.z = 0.0

        if not show_ui or dist2 > (26.0 * 26.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        pos_ui = _world_to_ui(Vec3(m.x, m.y + 0.96, m.z))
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
        fill_w = 0.15 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.010)
        self.hp_fill.position = (ux - (0.15 - fill_w) * 0.5, uy)
        angry = m.engaged or m.temperament == "aggressive"
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry else color.rgb32(236, 198, 78)

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry else color.rgb32(236, 236, 224)
        self.label_text.position = (ux, uy + 0.024)


class FireflyVisual:
    """Minimalist tiny glowing yellow firefly speck that blinks on and off above Lantern Fen."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self._hover_h: float = float(getattr(monster, "hover_height", 1.15))
        self._period: float = float(getattr(monster, "blink_period", 2.8))
        self._phase: float = float(getattr(monster, "blink_phase", 0.0))

        self.root = Entity(parent=world_parent, position=(monster.x, monster.y + self._hover_h, monster.z))
        self.speck = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.085, 0.085, 0.085),
            color=color.rgb32(255, 238, 92),
            shader=unlit_shader,
            unlit=True,
        )
        self.halo = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.15, 0.15, 0.15),
            rotation=(45.0, 45.0, 0.0),
            color=color.rgba32(255, 222, 68, 96),
            shader=unlit_shader,
            unlit=True,
        )

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return

        dx = m.x - px
        dz = m.z - pz
        if dx * dx + dz * dz > (58.0 * 58.0):
            _set_enabled(self.root, False)
            return

        # Blink in and out of existence on a natural firefly duty cycle (~44% lit, ~56% dark)
        cycle = ((time_s + self._phase) % self._period) / self._period
        lit = cycle < 0.44
        _set_enabled(self.root, lit)
        if not lit:
            return

        pulse = math.sin((cycle / 0.44) * math.pi)
        bob = math.sin(time_s * 1.6 + self._phase) * 0.18
        self.root.position = (m.x, m.y + self._hover_h + bob, m.z)
        sc = 0.55 + 0.65 * pulse
        self.speck.scale = (0.085 * sc, 0.085 * sc, 0.085 * sc)
        self.halo.scale = (0.155 * sc, 0.155 * sc, 0.155 * sc)


class GoblinVisual:
    """Scrappy, agile green-skinned Caldera Goblin with long pointed ears, red eyes, shabby cloth rags, and a Small Club."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []

        skin = (98, 166, 72)
        skin_shade = (76, 136, 54)
        cloth_main = (128, 98, 68)
        cloth_rag = (96, 72, 50)
        cloth_sash = (78, 56, 40)
        club_wood = (118, 76, 42)
        club_dark = (88, 56, 32)
        iron_band = (74, 78, 88)
        red_eye = (242, 42, 42)
        ivory = (234, 226, 206)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Short agile legs with shabby cloth leg wraps & bare goblin feet
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.12, 0.36, 0.0))
        part((0.0, -0.14, 0.0), (0.13, 0.24, 0.13), cloth_rag, par=self.leg_l)
        part((0.0, -0.28, 0.0), (0.11, 0.10, 0.11), skin_shade, par=self.leg_l)
        part((0.0, -0.34, 0.05), (0.13, 0.07, 0.20), skin, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.12, 0.36, 0.0))
        part((0.0, -0.14, 0.0), (0.13, 0.24, 0.13), cloth_rag, par=self.leg_r)
        part((0.0, -0.28, 0.0), (0.11, 0.10, 0.11), skin_shade, par=self.leg_r)
        part((0.0, -0.34, 0.05), (0.13, 0.07, 0.20), skin, par=self.leg_r)

        # Hunched shabby cloth tunic, rope sash, & tattered loincloth flaps
        part((0.0, 0.56, 0.0), (0.40, 0.40, 0.26), cloth_main)
        part((0.0, 0.42, 0.0), (0.43, 0.08, 0.29), cloth_sash)
        part((-0.08, 0.32, 0.12), (0.18, 0.16, 0.05), cloth_rag, rot=(8, 0, -6))
        part((0.09, 0.33, -0.12), (0.16, 0.14, 0.05), cloth_rag, rot=(-8, 0, 8))
        # Asymmetric ragged shoulder cloth strap
        part((-0.14, 0.68, 0.0), (0.14, 0.12, 0.28), cloth_rag, rot=(0, 0, 12))

        # Left arm (wiry green arm + cloth wrist wrap)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.26, 0.70, 0.0))
        part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_l)
        part((0.0, -0.26, 0.0), (0.125, 0.08, 0.125), cloth_rag, par=self.arm_l)
        part((0.0, -0.34, 0.02), (0.11, 0.09, 0.12), skin_shade, par=self.arm_l)

        # Right arm wielding a Small Club
        self.arm_r = Entity(parent=self.body_pivot, position=(0.26, 0.70, 0.0))
        part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_r)
        part((0.0, -0.26, 0.0), (0.125, 0.08, 0.125), cloth_rag, par=self.arm_r)
        part((0.0, -0.34, 0.02), (0.11, 0.09, 0.12), skin_shade, par=self.arm_r)
        # Small wooden club (handle -> thickened club head + iron ring)
        self.club_pivot = Entity(parent=self.arm_r, position=(0.0, -0.34, 0.08), rotation=(55, 0, 0))
        part((0.0, 0.14, 0.0), (0.07, 0.30, 0.07), club_wood, par=self.club_pivot)
        part((0.0, 0.34, 0.0), (0.14, 0.24, 0.14), club_dark, par=self.club_pivot)
        part((0.0, 0.38, 0.0), (0.155, 0.05, 0.155), iron_band, par=self.club_pivot)

        # Expressive Goblin Head: green skin, glowing red eyes, pointed nose, snaggletooth, & LONG pointed ears
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.78, 0.03))
        part((0.0, 0.18, 0.0), (0.38, 0.34, 0.36), skin, par=self.head_pivot)
        # Brow ridge + pointed nose + grin + fang
        part((0.0, 0.25, 0.18), (0.34, 0.06, 0.05), skin_shade, par=self.head_pivot)
        part((0.0, 0.15, 0.21), (0.08, 0.08, 0.10), skin_shade, par=self.head_pivot)
        part((0.0, 0.07, 0.182), (0.18, 0.04, 0.03), (32, 24, 24), par=self.head_pivot)
        part((0.05, 0.09, 0.192), (0.04, 0.05, 0.03), ivory, par=self.head_pivot)
        # Glowing red eyes
        part((-0.09, 0.20, 0.186), (0.075, 0.055, 0.03), red_eye, par=self.head_pivot, emissive=True)
        part((0.09, 0.20, 0.186), (0.075, 0.055, 0.03), red_eye, par=self.head_pivot, emissive=True)
        # Long pointed ears angling outward & slightly back
        part((-0.27, 0.21, -0.02), (0.20, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, -14, 18))
        part((-0.41, 0.26, -0.05), (0.14, 0.055, 0.055), skin_shade, par=self.head_pivot, rot=(0, -18, 22))
        part((0.27, 0.21, -0.02), (0.20, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, 14, -18))
        part((0.41, 0.26, -0.05), (0.14, 0.055, 0.055), skin_shade, par=self.head_pivot, rot=(0, 18, -22))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.64, 0.03, 0.64),
            color=color.rgba32(12, 14, 22, 105),
            shader=unlit_shader,
            unlit=True,
        )

        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.58,
                color=color.rgb32(246, 238, 222),
                use_tags=False,
                enabled=False,
            ),
            8,
        )
        self._last_label: str = ""
        self._was_flashing: bool = False
        self._phase: float = (hash(monster.id) % 314) * 0.02

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx = m.x - px
        dz = m.z - pz
        d2 = dx * dx + dz * dz
        near = d2 <= (58.0 * 58.0)
        _set_enabled(self.root, near)
        _set_enabled(self.shadow, near and m.alive)
        if not near:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)

        if not m.alive:
            p = min(1.0, m.death_timer / 0.85)
            self.body_pivot.rotation_x = p * 88.0
            self.body_pivot.y = -0.18 * p
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 12.5 + self._phase) * min(1.0, speed / 2.2)
        self.body_pivot.rotation_x = 6.0  # slight scrappy forward hunch
        self.body_pivot.y = abs(stride) * 0.06
        self.leg_l.rotation_x = stride * 42.0
        self.leg_r.rotation_x = -stride * 42.0
        self.arm_l.rotation_x = -stride * 34.0
        if m.attack_swing_timer > 0.0:
            sw = math.sin((m.attack_swing_timer / 0.28) * math.pi)
            self.arm_r.rotation_x = -85.0 * sw
        else:
            self.arm_r.rotation_x = stride * 34.0 - 16.0
        self.head_pivot.rotation_y = math.sin(time_s * 2.6 + self._phase) * 10.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_near = show_ui and d2 <= (24.0 * 24.0)
        proj = _world_to_ui(Vec3(m.x, m.y + 1.45, m.z)) if ui_near else None
        if proj is not None:
            ux, uy = proj
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
            self.hp_bg.position = (ux, uy)
            frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            w = 0.13 * frac
            self.hp_fill.scale_x = max(0.001, w)
            self.hp_fill.position = (ux - (0.13 - w) * 0.5, uy)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if lbl != self._last_label:
                self._last_label = lbl
                self.label_text.text = lbl
            self.label_text.position = (ux, uy + 0.022)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class OrcVisual:
    """Tall, broad-shouldered dark-green Caldera Orc clad in forged iron armor with red eyes, tusks, and a Large Sword."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []

        skin = (52, 102, 46)        # distinctly darker forest-green than Goblin
        skin_shade = (38, 78, 34)
        armor_dark = (54, 58, 68)
        armor_mid = (82, 88, 102)
        armor_trim = (158, 118, 58)
        leather = (74, 48, 34)
        blade_steel = (182, 192, 206)
        blade_edge = (220, 228, 238)
        red_eye = (246, 38, 38)
        ivory = (238, 230, 210)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Heavy armored legs & iron greaves (~0.72u leg height)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.21, 0.72, 0.0))
        part((0.0, -0.22, 0.0), (0.24, 0.42, 0.24), leather, par=self.leg_l)
        part((0.0, -0.52, 0.0), (0.26, 0.28, 0.26), armor_dark, par=self.leg_l)
        part((0.0, -0.68, 0.06), (0.27, 0.12, 0.34), armor_mid, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.21, 0.72, 0.0))
        part((0.0, -0.22, 0.0), (0.24, 0.42, 0.24), leather, par=self.leg_r)
        part((0.0, -0.52, 0.0), (0.26, 0.28, 0.26), armor_dark, par=self.leg_r)
        part((0.0, -0.68, 0.06), (0.27, 0.12, 0.34), armor_mid, par=self.leg_r)

        # Broad armored torso: forged iron breastplate, studded belt, & layered tassets
        part((0.0, 1.12, 0.0), (0.76, 0.72, 0.46), armor_dark)
        part((0.0, 1.18, 0.22), (0.58, 0.46, 0.08), armor_mid)
        part((0.0, 1.18, 0.265), (0.14, 0.38, 0.04), armor_trim)
        # Heavy war belt + bronze buckle + front armor tasset
        part((0.0, 0.78, 0.0), (0.80, 0.14, 0.50), leather)
        part((0.0, 0.78, 0.26), (0.18, 0.14, 0.05), armor_trim)
        part((0.0, 0.64, 0.22), (0.42, 0.20, 0.07), armor_dark)

        # Left arm with heavy spiked iron pauldron & armored bracer
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.50, 1.40, 0.0))
        part((-0.02, 0.04, 0.0), (0.30, 0.26, 0.34), armor_mid, par=self.arm_l, rot=(0, 0, 10))
        part((-0.14, 0.16, 0.0), (0.10, 0.12, 0.10), armor_trim, par=self.arm_l, rot=(0, 0, 22))
        part((0.0, -0.24, 0.0), (0.22, 0.36, 0.22), skin, par=self.arm_l)
        part((0.0, -0.46, 0.0), (0.25, 0.22, 0.25), armor_dark, par=self.arm_l)
        part((0.0, -0.60, 0.03), (0.20, 0.14, 0.20), skin_shade, par=self.arm_l)

        # Right arm with heavy pauldron, bracer, & LARGE SWORD
        self.arm_r = Entity(parent=self.body_pivot, position=(0.50, 1.40, 0.0))
        part((0.02, 0.04, 0.0), (0.30, 0.26, 0.34), armor_mid, par=self.arm_r, rot=(0, 0, -10))
        part((0.14, 0.16, 0.0), (0.10, 0.12, 0.10), armor_trim, par=self.arm_r, rot=(0, 0, -22))
        part((0.0, -0.24, 0.0), (0.22, 0.36, 0.22), skin, par=self.arm_r)
        part((0.0, -0.46, 0.0), (0.25, 0.22, 0.25), armor_dark, par=self.arm_r)
        part((0.0, -0.60, 0.03), (0.20, 0.14, 0.20), skin_shade, par=self.arm_r)

        # Large forged greatsword held upright/forward in right hand
        self.sword_pivot = Entity(parent=self.arm_r, position=(0.0, -0.60, 0.10), rotation=(64, 0, 0))
        part((0.0, -0.10, 0.0), (0.11, 0.09, 0.11), armor_trim, par=self.sword_pivot)        # pommel
        part((0.0, 0.08, 0.0), (0.08, 0.30, 0.08), leather, par=self.sword_pivot)             # grip
        part((0.0, 0.24, 0.0), (0.44, 0.09, 0.12), armor_dark, par=self.sword_pivot)          # wide crossguard
        part((0.0, 0.82, 0.0), (0.20, 1.08, 0.06), blade_steel, par=self.sword_pivot)         # heavy broad blade
        part((0.0, 0.84, 0.032), (0.07, 1.02, 0.02), blade_edge, par=self.sword_pivot)        # fuller/edge highlight
        part((0.0, 1.42, 0.0), (0.12, 0.16, 0.055), blade_edge, par=self.sword_pivot)         # tapered blade tip

        # Tall imposing Orc Head: dark green skin, heavy brow, red eyes, lower tusks, & shorter pointed ears
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.50, 0.04))
        part((0.0, 0.26, 0.0), (0.48, 0.46, 0.46), skin, par=self.head_pivot)
        # Heavy brow ridge + protruding underbite jaw
        part((0.0, 0.35, 0.23), (0.46, 0.09, 0.07), skin_shade, par=self.head_pivot)
        part((0.0, 0.10, 0.06), (0.44, 0.16, 0.42), skin_shade, par=self.head_pivot)
        part((0.0, 0.12, 0.275), (0.28, 0.05, 0.03), (26, 20, 22), par=self.head_pivot)
        # Prominent lower tusks jutting upward
        part((-0.12, 0.18, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        part((0.12, 0.18, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        # Glowing red eyes
        part((-0.12, 0.28, 0.238), (0.085, 0.055, 0.03), red_eye, par=self.head_pivot, emissive=True)
        part((0.12, 0.28, 0.238), (0.085, 0.055, 0.03), red_eye, par=self.head_pivot, emissive=True)
        # Shorter pointed orc ears (distinct from Goblin's long ears)
        part((-0.28, 0.28, -0.02), (0.11, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, -10, 14))
        part((0.28, 0.28, -0.02), (0.11, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, 10, -14))
        # Iron war-brow band
        part((0.0, 0.44, 0.0), (0.50, 0.09, 0.48), armor_dark, par=self.head_pivot)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.08, 0.03, 1.08),
            color=color.rgba32(12, 14, 22, 115),
            shader=unlit_shader,
            unlit=True,
        )

        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.17, 0.016), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.16, 0.011), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.62,
                color=color.rgb32(246, 238, 222),
                use_tags=False,
                enabled=False,
            ),
            8,
        )
        self._last_label: str = ""
        self._was_flashing: bool = False
        self._phase: float = (hash(monster.id) % 314) * 0.02

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx = m.x - px
        dz = m.z - pz
        d2 = dx * dx + dz * dz
        near = d2 <= (58.0 * 58.0)
        _set_enabled(self.root, near)
        _set_enabled(self.shadow, near and m.alive)
        if not near:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)

        if not m.alive:
            p = min(1.0, m.death_timer / 0.85)
            self.body_pivot.rotation_x = p * 88.0
            self.body_pivot.y = -0.32 * p
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 7.8 + self._phase) * min(1.0, speed / 2.2)
        self.body_pivot.rotation_x = 0.0
        self.body_pivot.y = abs(stride) * 0.05
        self.leg_l.rotation_x = stride * 32.0
        self.leg_r.rotation_x = -stride * 32.0
        self.arm_l.rotation_x = -stride * 26.0
        if m.attack_swing_timer > 0.0:
            sw = math.sin((m.attack_swing_timer / 0.28) * math.pi)
            self.arm_r.rotation_x = -95.0 * sw
        else:
            self.arm_r.rotation_x = stride * 24.0 - 14.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.6 + self._phase) * 7.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_near = show_ui and d2 <= (26.0 * 26.0)
        proj = _world_to_ui(Vec3(m.x, m.y + 2.28, m.z)) if ui_near else None
        if proj is not None:
            ux, uy = proj
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
            self.hp_bg.position = (ux, uy)
            frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            w = 0.16 * frac
            self.hp_fill.scale_x = max(0.001, w)
            self.hp_fill.position = (ux - (0.16 - w) * 0.5, uy)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if lbl != self._last_label:
                self._last_label = lbl
                self.label_text.text = lbl
            self.label_text.position = (ux, uy + 0.024)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class OgreVisual:
    """Stocky beige-skinned Humanoid Ogre (scaled to ~2.2u — larger than the player without towering
    like a giant) with half-closed big white eyes, forged armor, a crimson mohawk, Huge Club, and Enraged FX.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, scale=0.55)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []

        skin = (212, 184, 148)
        skin_shade = (184, 154, 118)
        eye_white = (248, 248, 250)
        pupil_dark = (26, 22, 26)
        armor_dark = (58, 62, 72)
        armor_mid = (88, 94, 108)
        armor_trim = (176, 134, 64)
        leather = (86, 56, 36)
        mohawk_red = (216, 38, 38)
        mohawk_bright = (244, 68, 52)
        club_wood = (114, 74, 42)
        club_dark = (84, 52, 30)
        ivory = (238, 230, 208)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Massive armored legs (~1.36u tall)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.42, 1.36, 0.0))
        part((0.0, -0.36, 0.0), (0.48, 0.72, 0.48), skin_shade, par=self.leg_l)
        part((0.0, -0.88, 0.0), (0.52, 0.50, 0.52), armor_dark, par=self.leg_l)
        part((0.0, -1.24, 0.10), (0.54, 0.24, 0.68), armor_mid, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.42, 1.36, 0.0))
        part((0.0, -0.36, 0.0), (0.48, 0.72, 0.48), skin_shade, par=self.leg_r)
        part((0.0, -0.88, 0.0), (0.52, 0.50, 0.52), armor_dark, par=self.leg_r)
        part((0.0, -1.24, 0.10), (0.54, 0.24, 0.68), armor_mid, par=self.leg_r)

        # Hulking barrel torso + heavy forged iron breastplate & war belt
        part((0.0, 2.08, 0.04), (1.48, 1.40, 1.04), skin)
        part((0.0, 2.22, 0.02), (1.56, 0.96, 1.16), armor_dark)
        part((0.0, 2.26, 0.62), (1.12, 0.72, 0.14), armor_mid)
        part((0.0, 2.26, 0.71), (0.24, 0.60, 0.06), armor_trim)
        # War belt + loin-armor flap
        part((0.0, 1.46, 0.04), (1.58, 0.26, 1.12), leather)
        part((0.0, 1.46, 0.61), (0.34, 0.26, 0.08), armor_trim)
        part((0.0, 1.18, 0.54), (0.76, 0.38, 0.12), armor_dark)

        # Left arm with massive spiked pauldron & bracer
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.98, 2.66, 0.0))
        part((-0.04, 0.10, 0.0), (0.58, 0.48, 0.64), armor_mid, par=self.arm_l, rot=(0, 0, 12))
        part((-0.26, 0.32, 0.0), (0.18, 0.24, 0.18), armor_trim, par=self.arm_l, rot=(0, 0, 24))
        part((0.0, -0.46, 0.0), (0.44, 0.78, 0.44), skin, par=self.arm_l)
        part((0.0, -0.92, 0.0), (0.48, 0.36, 0.48), armor_dark, par=self.arm_l)
        part((0.0, -1.20, 0.06), (0.40, 0.28, 0.40), skin_shade, par=self.arm_l)

        # Right arm wielding a HUGE CLUB
        self.arm_r = Entity(parent=self.body_pivot, position=(0.98, 2.66, 0.0))
        part((0.04, 0.10, 0.0), (0.58, 0.48, 0.64), armor_mid, par=self.arm_r, rot=(0, 0, -12))
        part((0.26, 0.32, 0.0), (0.18, 0.24, 0.18), armor_trim, par=self.arm_r, rot=(0, 0, -24))
        part((0.0, -0.46, 0.0), (0.44, 0.78, 0.44), skin, par=self.arm_r)
        part((0.0, -0.92, 0.0), (0.48, 0.36, 0.48), armor_dark, par=self.arm_r)
        part((0.0, -1.20, 0.06), (0.40, 0.28, 0.40), skin_shade, par=self.arm_r)

        # Huge iron-studded war club (~2.35u long!)
        self.club_pivot = Entity(parent=self.arm_r, position=(0.0, -1.22, 0.16), rotation=(62, 0, 0))
        part((0.0, 0.34, 0.0), (0.18, 0.96, 0.18), club_wood, par=self.club_pivot)
        part((0.0, 1.12, 0.0), (0.38, 0.72, 0.38), club_wood, par=self.club_pivot)
        part((0.0, 1.72, 0.0), (0.54, 0.78, 0.54), club_dark, par=self.club_pivot)
        part((0.0, 1.54, 0.0), (0.58, 0.12, 0.58), armor_dark, par=self.club_pivot)
        part((0.0, 1.92, 0.0), (0.58, 0.12, 0.58), armor_dark, par=self.club_pivot)
        # Iron studs protruding from club head
        for sx, sz in ((0.30, 0.0), (-0.30, 0.0), (0.0, 0.30), (0.0, -0.30)):
            part((sx, 1.74, sz), (0.14, 0.14, 0.14), armor_mid, par=self.club_pivot)

        # Towering Ogre Head: beige skin, BIG HALF-CLOSED WHITE EYES, heavy jaw, & RED MOHAWK
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 2.86, 0.10))
        part((0.0, 0.48, 0.0), (0.94, 0.90, 0.90), skin, par=self.head_pivot)
        # Protruding jaw, mouth, & blunt tusks
        part((0.0, 0.18, 0.12), (0.86, 0.30, 0.80), skin_shade, par=self.head_pivot)
        part((0.0, 0.22, 0.53), (0.50, 0.09, 0.05), (42, 28, 26), par=self.head_pivot)
        part((-0.20, 0.30, 0.54), (0.10, 0.18, 0.10), ivory, par=self.head_pivot)
        part((0.20, 0.30, 0.54), (0.10, 0.18, 0.10), ivory, par=self.head_pivot)
        # Big white eyes with heavy half-closed drooping upper eyelids!
        part((-0.24, 0.54, 0.455), (0.24, 0.20, 0.05), eye_white, par=self.head_pivot)
        part((0.24, 0.54, 0.455), (0.24, 0.20, 0.05), eye_white, par=self.head_pivot)
        part((-0.24, 0.50, 0.485), (0.09, 0.09, 0.03), pupil_dark, par=self.head_pivot)
        part((0.24, 0.50, 0.485), (0.09, 0.09, 0.03), pupil_dark, par=self.head_pivot)
        # Half-closed upper eyelids drooping over top ~52% of each big white eye
        part((-0.24, 0.61, 0.482), (0.27, 0.12, 0.07), skin_shade, par=self.head_pivot, rot=(0, 0, -6))
        part((0.24, 0.61, 0.482), (0.27, 0.12, 0.07), skin_shade, par=self.head_pivot, rot=(0, 0, 6))
        # Chunky ogre ears
        part((-0.52, 0.52, -0.04), (0.16, 0.22, 0.14), skin_shade, par=self.head_pivot)
        part((0.52, 0.52, -0.04), (0.16, 0.22, 0.14), skin_shade, par=self.head_pivot)
        # Bold spiky RED MOHAWK running front-to-back across the crown
        part((0.0, 1.06, 0.24), (0.18, 0.34, 0.24), mohawk_bright, par=self.head_pivot, rot=(14, 0, 0))
        part((0.0, 1.14, 0.02), (0.20, 0.44, 0.28), mohawk_red, par=self.head_pivot)
        part((0.0, 1.08, -0.22), (0.18, 0.38, 0.26), mohawk_bright, par=self.head_pivot, rot=(-12, 0, 0))
        part((0.0, 0.96, -0.42), (0.16, 0.28, 0.20), mohawk_red, par=self.head_pivot, rot=(-24, 0, 0))

        # Orbiting Enraged crimson aura orbs (spheres/circles — hidden unless Ogre Mage buffs this Ogre!)
        self._rage_sparks = [
            Entity(
                parent=self.body_pivot,
                model="sphere",
                scale=(0.24, 0.24, 0.24) if i % 2 == 0 else (0.17, 0.17, 0.17),
                color=color.rgb32(255, 62, 48) if i % 2 == 0 else color.rgb32(255, 148, 52),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            for i in range(6)
        ]

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.18, 0.03, 1.18),
            color=color.rgba32(12, 14, 22, 125),
            shader=unlit_shader,
            unlit=True,
        )

        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.20, 0.017), color=color.rgba32(14, 16, 24, 215), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.19, 0.012), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(246, 238, 222),
                use_tags=False,
                enabled=False,
            ),
            8,
        )
        self._last_label: str = ""
        self._last_tint_mode: str = "normal"
        self._phase: float = (hash(monster.id) % 314) * 0.02

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx = m.x - px
        dz = m.z - pz
        d2 = dx * dx + dz * dz
        near = d2 <= (68.0 * 68.0)
        _set_enabled(self.root, near)
        _set_enabled(self.shadow, near and m.alive)
        if not near:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)

        if not m.alive:
            p = min(1.0, m.death_timer / 0.85)
            self.body_pivot.rotation_x = p * 88.0
            self.body_pivot.y = -0.34 * p
            for spk in self._rage_sparks:
                _set_enabled(spk, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        enraged = bool(getattr(m, "is_enraged", False))
        speed = math.hypot(m.vx, m.vz)
        stride_freq = 9.5 if enraged else 6.4
        stride = math.sin(time_s * stride_freq + self._phase) * min(1.0, speed / 2.2)
        self.body_pivot.rotation_x = 4.0 if enraged else 0.0
        self.body_pivot.y = abs(stride) * 0.05
        self.leg_l.rotation_x = stride * 28.0
        self.leg_r.rotation_x = -stride * 28.0
        self.arm_l.rotation_x = -stride * 24.0
        if m.attack_swing_timer > 0.0:
            sw = math.sin((m.attack_swing_timer / 0.28) * math.pi)
            self.arm_r.rotation_x = -102.0 * sw
        else:
            self.arm_r.rotation_x = stride * 22.0 - 12.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.4 + self._phase) * 7.0

        # Red enraged tint & orbiting rage embers when Strength-Buffed by an Ogre Mage!
        tint_mode = "flash" if m.hit_flash_timer > 0.0 else ("enraged" if enraged else "normal")
        if tint_mode != self._last_tint_mode:
            self._last_tint_mode = tint_mode
            for ent, rgb in self._parts:
                if tint_mode == "flash":
                    ent.color = color.rgb32(255, 118, 108)
                elif tint_mode == "enraged":
                    ent.color = color.rgb32(
                        min(255, int(rgb[0] * 0.85 + 78)),
                        max(0, int(rgb[1] * 0.68)),
                        max(0, int(rgb[2] * 0.64)),
                    )
                else:
                    ent.color = color.rgb32(*rgb)

        n_sparks = len(self._rage_sparks)
        for i, spk in enumerate(self._rage_sparks):
            _set_enabled(spk, enraged)
            if enraged:
                ang = time_s * 4.2 + i * (2.0 * math.pi / n_sparks)
                spk.position = (
                    math.cos(ang) * 1.28,
                    2.65 + math.sin(time_s * 5.0 + i * 1.35) * 0.58,
                    math.sin(ang) * 1.12,
                )
                base_s = 0.24 if i % 2 == 0 else 0.17
                pulse = 1.0 + 0.18 * math.sin(time_s * 7.2 + i * 1.1)
                spk.scale = (base_s * pulse, base_s * pulse, base_s * pulse)

        ui_near = show_ui and d2 <= (32.0 * 32.0)
        proj = _world_to_ui(Vec3(m.x, m.y + 2.50, m.z)) if ui_near else None
        if proj is not None:
            ux, uy = proj
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
            self.hp_bg.position = (ux, uy)
            frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            w = 0.19 * frac
            self.hp_fill.scale_x = max(0.001, w)
            self.hp_fill.position = (ux - (0.19 - w) * 0.5, uy)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}] (ENRAGED!)" if enraged else f"{m.name} [{m.hp}/{m.max_hp}]"
            if lbl != self._last_label:
                self._last_label = lbl
                self.label_text.text = lbl
                self.label_text.color = color.rgb32(255, 118, 86) if enraged else color.rgb32(246, 238, 222)
            self.label_text.position = (ux, uy + 0.025)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class OgreMageVisual:
    """Stocky bald beige-skinned Ogre Mage (scaled to ~2.2u — larger than the player without towering
    like a giant) with big half-closed white eyes, crimson cape, shamanic sash, and glowing rune staff.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, scale=0.55)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []

        skin = (212, 184, 148)
        skin_shade = (184, 154, 118)
        eye_white = (248, 248, 250)
        pupil_dark = (26, 22, 26)
        cape_red = (196, 36, 38)
        cape_dark = (146, 24, 30)
        gold_trim = (232, 184, 62)
        robe_dark = (68, 36, 44)
        staff_wood = (102, 66, 42)
        orb_glow = (255, 92, 54)
        ivory = (238, 230, 208)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Massive legs with dark shamanic wraps & sandals
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.40, 1.32, 0.0))
        part((0.0, -0.44, 0.0), (0.46, 0.84, 0.46), robe_dark, par=self.leg_l)
        part((0.0, -1.04, 0.0), (0.44, 0.36, 0.44), skin_shade, par=self.leg_l)
        part((0.0, -1.24, 0.10), (0.50, 0.18, 0.64), (74, 48, 34), par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.40, 1.32, 0.0))
        part((0.0, -0.44, 0.0), (0.46, 0.84, 0.46), robe_dark, par=self.leg_r)
        part((0.0, -1.04, 0.0), (0.44, 0.36, 0.44), skin_shade, par=self.leg_r)
        part((0.0, -1.24, 0.10), (0.50, 0.18, 0.64), (74, 48, 34), par=self.leg_r)

        # Hulking beige torso draped in crimson-and-gold shamanic vestments
        part((0.0, 2.04, 0.04), (1.42, 1.36, 0.98), skin)
        # Crimson shamanic sash & shoulder mantle
        part((0.0, 2.66, 0.0), (1.58, 0.24, 1.08), cape_red)
        part((0.0, 2.72, 0.52), (0.52, 0.14, 0.10), gold_trim)
        part((0.0, 2.08, 0.53), (0.42, 1.06, 0.08), cape_dark, rot=(0, 0, 18))
        part((0.0, 1.44, 0.04), (1.50, 0.24, 1.04), robe_dark)
        part((0.0, 1.44, 0.56), (0.32, 0.22, 0.08), gold_trim)
        part((0.0, 1.12, 0.50), (0.70, 0.44, 0.10), cape_red)

        # Dramatic flowing RED CAPE down the back!
        self.cape_pivot = Entity(parent=self.body_pivot, position=(0.0, 2.64, -0.52), rotation=(8, 0, 0))
        part((0.0, -0.96, -0.04), (1.48, 1.92, 0.12), cape_red, par=self.cape_pivot)
        part((0.0, -1.88, -0.05), (1.52, 0.18, 0.13), gold_trim, par=self.cape_pivot)
        part((-0.72, -0.96, -0.02), (0.14, 1.88, 0.14), cape_dark, par=self.cape_pivot)
        part((0.72, -0.96, -0.02), (0.14, 1.88, 0.14), cape_dark, par=self.cape_pivot)

        # Left arm with gold cuff
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.94, 2.58, 0.0))
        part((0.0, -0.46, 0.0), (0.42, 0.88, 0.42), skin, par=self.arm_l)
        part((0.0, -0.92, 0.0), (0.46, 0.18, 0.46), gold_trim, par=self.arm_l)
        part((0.0, -1.16, 0.06), (0.38, 0.26, 0.38), skin_shade, par=self.arm_l)

        # Right arm wielding a tall glowing Shaman Staff
        self.arm_r = Entity(parent=self.body_pivot, position=(0.94, 2.58, 0.0))
        part((0.0, -0.46, 0.0), (0.42, 0.88, 0.42), skin, par=self.arm_r)
        part((0.0, -0.92, 0.0), (0.46, 0.18, 0.46), gold_trim, par=self.arm_r)
        part((0.0, -1.16, 0.06), (0.38, 0.26, 0.38), skin_shade, par=self.arm_r)

        self.staff_pivot = Entity(parent=self.arm_r, position=(0.0, -1.12, 0.16), rotation=(22, 0, 0))
        part((0.0, 0.46, 0.0), (0.16, 2.85, 0.16), staff_wood, par=self.staff_pivot)
        part((0.0, 1.86, 0.0), (0.44, 0.14, 0.44), gold_trim, par=self.staff_pivot)
        self.staff_orb = part((0.0, 2.14, 0.0), (0.40, 0.40, 0.40), orb_glow, par=self.staff_pivot, emissive=True)

        # BALD Ogre Mage Head: smooth beige dome, BIG HALF-CLOSED WHITE EYES, tusks (NO mohawk!)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 2.82, 0.10))
        part((0.0, 0.48, 0.0), (0.92, 0.90, 0.88), skin, par=self.head_pivot)
        # Smooth bald dome crown
        part((0.0, 0.94, -0.02), (0.74, 0.14, 0.70), skin, par=self.head_pivot)
        # Jaw & tusks
        part((0.0, 0.18, 0.12), (0.84, 0.28, 0.78), skin_shade, par=self.head_pivot)
        part((0.0, 0.22, 0.52), (0.48, 0.08, 0.05), (42, 28, 26), par=self.head_pivot)
        part((-0.19, 0.30, 0.53), (0.09, 0.16, 0.09), ivory, par=self.head_pivot)
        part((0.19, 0.30, 0.53), (0.09, 0.16, 0.09), ivory, par=self.head_pivot)
        # Big white eyes with heavy half-closed drooping upper eyelids
        part((-0.23, 0.54, 0.445), (0.24, 0.20, 0.05), eye_white, par=self.head_pivot)
        part((0.23, 0.54, 0.445), (0.24, 0.20, 0.05), eye_white, par=self.head_pivot)
        part((-0.23, 0.50, 0.475), (0.09, 0.09, 0.03), pupil_dark, par=self.head_pivot)
        part((0.23, 0.50, 0.475), (0.09, 0.09, 0.03), pupil_dark, par=self.head_pivot)
        part((-0.23, 0.61, 0.472), (0.27, 0.12, 0.07), skin_shade, par=self.head_pivot, rot=(0, 0, -5))
        part((0.23, 0.61, 0.472), (0.27, 0.12, 0.07), skin_shade, par=self.head_pivot, rot=(0, 0, 5))
        # Chunky ogre ears
        part((-0.50, 0.52, -0.04), (0.16, 0.22, 0.14), skin_shade, par=self.head_pivot)
        part((0.50, 0.52, -0.04), (0.16, 0.22, 0.14), skin_shade, par=self.head_pivot)
        # Arcane blue tribal face tattoos (forehead rune, under-eye cheek stripes, & temple bands)
        tattoo_blue = (36, 108, 212)
        tattoo_bright = (58, 148, 236)
        # Forehead vertical center glyph + angled brow chevrons
        part((0.0, 0.79, 0.452), (0.07, 0.22, 0.025), tattoo_blue, par=self.head_pivot)
        part((0.0, 0.84, 0.456), (0.15, 0.055, 0.025), tattoo_bright, par=self.head_pivot)
        part((-0.18, 0.76, 0.452), (0.18, 0.055, 0.025), tattoo_blue, par=self.head_pivot, rot=(0, 0, -18))
        part((0.18, 0.76, 0.452), (0.18, 0.055, 0.025), tattoo_blue, par=self.head_pivot, rot=(0, 0, 18))
        # Under-eye cheek war stripes (pair on each cheek)
        part((-0.26, 0.37, 0.452), (0.20, 0.05, 0.025), tattoo_blue, par=self.head_pivot, rot=(0, 0, 12))
        part((-0.30, 0.31, 0.452), (0.14, 0.042, 0.025), tattoo_bright, par=self.head_pivot, rot=(0, 0, 12))
        part((0.26, 0.37, 0.452), (0.20, 0.05, 0.025), tattoo_blue, par=self.head_pivot, rot=(0, 0, -12))
        part((0.30, 0.31, 0.452), (0.14, 0.042, 0.025), tattoo_bright, par=self.head_pivot, rot=(0, 0, -12))
        # Side temple markings (visible from 3/4 angles)
        part((-0.468, 0.70, 0.14), (0.025, 0.06, 0.24), tattoo_blue, par=self.head_pivot, rot=(14, 0, 0))
        part((0.468, 0.70, 0.14), (0.025, 0.06, 0.24), tattoo_blue, par=self.head_pivot, rot=(14, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.14, 0.03, 1.14),
            color=color.rgba32(12, 14, 22, 120),
            shader=unlit_shader,
            unlit=True,
        )

        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.20, 0.017), color=color.rgba32(14, 16, 24, 215), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.19, 0.012), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(246, 238, 222),
                use_tags=False,
                enabled=False,
            ),
            8,
        )
        self._last_label: str = ""
        self._was_flashing: bool = False
        self._phase: float = (hash(monster.id) % 314) * 0.02

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx = m.x - px
        dz = m.z - pz
        d2 = dx * dx + dz * dz
        near = d2 <= (68.0 * 68.0)
        _set_enabled(self.root, near)
        _set_enabled(self.shadow, near and m.alive)
        if not near:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)

        if not m.alive:
            p = min(1.0, m.death_timer / 0.85)
            self.body_pivot.rotation_x = p * 88.0
            self.body_pivot.y = -0.34 * p
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 6.0 + self._phase) * min(1.0, speed / 2.2)
        self.body_pivot.rotation_x = 0.0
        self.body_pivot.y = abs(stride) * 0.04
        self.leg_l.rotation_x = stride * 26.0
        self.leg_r.rotation_x = -stride * 26.0
        self.arm_l.rotation_x = -stride * 22.0
        self.cape_pivot.rotation_x = 8.0 + abs(stride) * 14.0 + math.sin(time_s * 2.4 + self._phase) * 3.0

        buff_cast = float(getattr(m, "buff_cast_anim_timer", 0.0))
        if buff_cast > 0.0 or m.attack_swing_timer > 0.0:
            self.arm_r.rotation_x = -78.0
            orb_sc = 0.56
        else:
            self.arm_r.rotation_x = stride * 18.0 - 10.0
            orb_sc = 0.40 + 0.06 * math.sin(time_s * 4.0 + self._phase)
        self.staff_orb.scale = (orb_sc, orb_sc, orb_sc)
        self.staff_orb.rotation_y = time_s * 75.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.4 + self._phase) * 7.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_near = show_ui and d2 <= (32.0 * 32.0)
        proj = _world_to_ui(Vec3(m.x, m.y + 2.45, m.z)) if ui_near else None
        if proj is not None:
            ux, uy = proj
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
            self.hp_bg.position = (ux, uy)
            frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            w = 0.19 * frac
            self.hp_fill.scale_x = max(0.001, w)
            self.hp_fill.position = (ux - (0.19 - w) * 0.5, uy)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if lbl != self._last_label:
                self._last_label = lbl
                self.label_text.text = lbl
            self.label_text.position = (ux, uy + 0.025)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class PirateVisual:
    """Always-aggressive buccaneer with a wooden peg leg, tricorn hat, varied colored shoulder parrot, and Cutlass."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []

        skin = (218, 176, 138)
        shirt = (228, 218, 198)
        coat = (38, 48, 70)
        coat_trim = (224, 178, 58)
        sash_red = (196, 42, 44)
        pants = (54, 52, 58)
        boot = (42, 34, 32)
        peg_wood = (126, 84, 46)
        peg_tip = (64, 68, 76)
        hat_black = (30, 32, 40)
        beard = (58, 42, 32)
        blade_steel = (198, 208, 222)
        bird_body = getattr(monster, "bird_body_rgb", (232, 48, 44))
        bird_wing = getattr(monster, "bird_wing_rgb", (246, 204, 52))

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # LEFT LEG: Iconic Wooden Peg Leg (upper pant leg -> tapered oak peg -> iron tip)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.62, 0.0))
        part((0.0, -0.14, 0.0), (0.18, 0.26, 0.18), pants, par=self.leg_l)
        part((0.0, -0.28, 0.0), (0.14, 0.07, 0.14), coat_trim, par=self.leg_l)
        part((0.0, -0.44, 0.0), (0.085, 0.30, 0.085), peg_wood, par=self.leg_l)
        part((0.0, -0.59, 0.0), (0.065, 0.07, 0.065), peg_tip, par=self.leg_l)

        # RIGHT LEG: Sturdy sea-boot
        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.62, 0.0))
        part((0.0, -0.20, 0.0), (0.18, 0.36, 0.18), pants, par=self.leg_r)
        part((0.0, -0.46, 0.0), (0.20, 0.24, 0.20), boot, par=self.leg_r)
        part((0.0, -0.58, 0.05), (0.20, 0.09, 0.28), boot, par=self.leg_r)

        # Torso: linen shirt, open navy pirate coat with gold trim, crimson sash
        part((0.0, 0.94, 0.0), (0.52, 0.62, 0.30), shirt)
        part((-0.18, 0.94, 0.0), (0.20, 0.64, 0.34), coat)
        part((0.18, 0.94, 0.0), (0.20, 0.64, 0.34), coat)
        part((0.0, 0.94, -0.12), (0.54, 0.64, 0.12), coat)
        part((0.0, 0.68, 0.0), (0.56, 0.13, 0.35), sash_red)
        part((0.0, 0.68, 0.185), (0.14, 0.11, 0.04), coat_trim)

        # SMALL COLORED PARROT perched on the Pirate's left shoulder!
        self.parrot_pivot = Entity(parent=self.body_pivot, position=(-0.34, 1.30, 0.02))
        part((0.0, 0.06, 0.0), (0.16, 0.18, 0.18), bird_body, par=self.parrot_pivot)
        part((0.0, 0.20, 0.04), (0.13, 0.12, 0.13), bird_body, par=self.parrot_pivot)
        part((0.0, 0.20, 0.125), (0.06, 0.05, 0.07), (248, 206, 54), par=self.parrot_pivot)  # yellow beak
        part((-0.09, 0.08, -0.01), (0.04, 0.14, 0.14), bird_wing, par=self.parrot_pivot)
        part((0.09, 0.08, -0.01), (0.04, 0.14, 0.14), bird_wing, par=self.parrot_pivot)
        part((0.0, -0.04, -0.13), (0.07, 0.14, 0.06), bird_wing, par=self.parrot_pivot, rot=(34, 0, 0))

        # Left arm (navy sleeve + cuff + hand; spaced cleanly outside coat ±0.28)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.385, 1.18, 0.0))
        part((0.0, -0.20, 0.0), (0.16, 0.40, 0.16), coat, par=self.arm_l)
        part((0.0, -0.38, 0.0), (0.18, 0.09, 0.18), shirt, par=self.arm_l)
        part((0.0, -0.48, 0.02), (0.14, 0.12, 0.14), skin, par=self.arm_l)

        # Right arm wielding a curved steel CUTLASS
        self.arm_r = Entity(parent=self.body_pivot, position=(0.385, 1.18, 0.0))
        part((0.0, -0.20, 0.0), (0.16, 0.40, 0.16), coat, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.18, 0.09, 0.18), shirt, par=self.arm_r)
        part((0.0, -0.48, 0.02), (0.14, 0.12, 0.14), skin, par=self.arm_r)

        self.sword_pivot = Entity(parent=self.arm_r, position=(0.0, -0.48, 0.08), rotation=(60, 0, 0))
        part((0.0, 0.04, 0.0), (0.06, 0.22, 0.06), beard, par=self.sword_pivot)              # grip
        part((0.0, 0.16, 0.03), (0.20, 0.06, 0.12), coat_trim, par=self.sword_pivot)         # brass basket guard
        part((0.0, 0.56, 0.0), (0.06, 0.74, 0.11), blade_steel, par=self.sword_pivot)        # curved blade
        part((0.0, 0.96, 0.04), (0.055, 0.22, 0.09), (226, 234, 244), par=self.sword_pivot, rot=(18, 0, 0))

        # Head: weathered face, eyepatch, beard, & gold-trimmed Tricorn Hat
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.28, 0.0))
        part((0.0, 0.22, 0.0), (0.40, 0.40, 0.38), skin, par=self.head_pivot)
        # Beard + eyepatch + right eye
        part((0.0, 0.08, 0.04), (0.41, 0.15, 0.36), beard, par=self.head_pivot)
        part((-0.09, 0.24, 0.196), (0.10, 0.09, 0.03), hat_black, par=self.head_pivot)       # eyepatch
        part((0.0, 0.27, 0.194), (0.41, 0.03, 0.025), hat_black, par=self.head_pivot, rot=(0, 0, -10))
        part((0.09, 0.24, 0.196), (0.06, 0.06, 0.025), (28, 24, 28), par=self.head_pivot)
        # Red bandana under classic black Tricorn Hat
        part((0.0, 0.41, 0.0), (0.43, 0.07, 0.41), sash_red, par=self.head_pivot)
        part((0.0, 0.47, 0.0), (0.64, 0.07, 0.58), hat_black, par=self.head_pivot)
        part((0.0, 0.58, -0.02), (0.44, 0.22, 0.40), hat_black, par=self.head_pivot)
        part((0.0, 0.54, 0.27), (0.46, 0.14, 0.06), coat_trim, par=self.head_pivot, rot=(-16, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.76, 0.03, 0.76),
            color=color.rgba32(12, 14, 22, 108),
            shader=unlit_shader,
            unlit=True,
        )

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
        self._phase: float = (hash(monster.id) % 314) * 0.02

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx = m.x - px
        dz = m.z - pz
        d2 = dx * dx + dz * dz
        near = d2 <= (58.0 * 58.0)
        _set_enabled(self.root, near)
        _set_enabled(self.shadow, near and m.alive)
        if not near:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)

        if not m.alive:
            p = min(1.0, m.death_timer / 0.85)
            self.body_pivot.rotation_x = p * 88.0
            self.body_pivot.y = -0.24 * p
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 9.5 + self._phase) * min(1.0, speed / 2.2)
        self.body_pivot.rotation_x = 0.0
        self.body_pivot.y = abs(stride) * 0.055
        self.leg_l.rotation_x = stride * 34.0
        self.leg_r.rotation_x = -stride * 34.0
        self.arm_l.rotation_x = -stride * 26.0
        if m.attack_swing_timer > 0.0:
            sw = math.sin((m.attack_swing_timer / 0.28) * math.pi)
            self.arm_r.rotation_x = -92.0 * sw
        else:
            self.arm_r.rotation_x = stride * 26.0 - 14.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.9 + self._phase) * 8.0
        self.parrot_pivot.rotation_y = math.sin(time_s * 3.8 + self._phase) * 16.0
        self.parrot_pivot.y = 1.30 + abs(math.sin(time_s * 4.5 + self._phase)) * 0.025

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_near = show_ui and d2 <= (24.0 * 24.0)
        proj = _world_to_ui(Vec3(m.x, m.y + 2.02, m.z)) if ui_near else None
        if proj is not None:
            ux, uy = proj
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
            self.hp_bg.position = (ux, uy)
            frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            w = 0.14 * frac
            self.hp_fill.scale_x = max(0.001, w)
            self.hp_fill.position = (ux - (0.14 - w) * 0.5, uy)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if lbl != self._last_label:
                self._last_label = lbl
                self.label_text.text = lbl
            self.label_text.position = (ux, uy + 0.022)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class BrownBearVisual(BearVisual):
    """Darker espresso-brown woodland Bear native to the medieval Dark Forest."""

    _FUR_DARK = (26, 15, 10)
    _FUR_MID = (38, 22, 14)
    _FUR_WARM = (52, 30, 20)
    _SNOUT_TAN = (84, 58, 38)


class HorseVisual:
    """Extensible blocky low-poly 3D Horse rig (subclass and override coat/mane colors for new breeds)."""

    _COAT_MAIN = (126, 74, 42)     # Warm bay brown body
    _COAT_DARK = (92, 50, 28)      # Deeper chestnut shading
    _COAT_LIGHT = (148, 92, 54)    # Sunlit shoulder / blaze highlights
    _STOCKING = (34, 28, 26)       # Darker black lower leg markings
    _MANE_TAIL = (26, 22, 22)      # Dark black mane, forelock & tail
    _HOOF = (20, 18, 18)           # Charcoal hooves
    _MUZZLE = (68, 44, 34)         # Soft dark muzzle
    _EYE = (14, 14, 16)            # Glossy black eyes

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        from assets.monsters.horse import HORSE_COAT_PALETTES

        variant_key = str(getattr(monster, "coat_variant", "bay") or "bay")
        pal = HORSE_COAT_PALETTES.get(variant_key)
        if pal is not None:
            coat, coat_d, coat_l, stock, mane, muzzle = pal
        else:
            coat = self._COAT_MAIN
            coat_d = self._COAT_DARK
            coat_l = self._COAT_LIGHT
            stock = self._STOCKING
            mane = self._MANE_TAIL
            muzzle = self._MUZZLE
        hoof = self._HOOF
        eye = self._EYE

        def part(pos, sc, rgb=coat, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
            if not emissive and rgb != eye:
                self._tint_parts.append((e, rgb))
            return e

        # Sleek horse barrel torso, chest & hindquarters (staggered top heights avoid Z-fighting)
        part((0.0, 1.12, 0.0), (0.66, 0.60, 1.48), coat)
        part((0.0, 1.15, 0.44), (0.68, 0.52, 0.54), coat_l)
        part((0.0, 1.14, -0.48), (0.64, 0.54, 0.52), coat_d)
        # Subtle dark dorsal stripe along back (cleanly proud of barrel top at y=1.42)
        part((0.0, 1.445, -0.06), (0.14, 0.04, 1.18), mane)

        # Articulated graceful neck & head (nods gently while grazing)
        self.neck_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.62))
        part((0.0, 0.34, 0.16), (0.34, 0.72, 0.38), coat, par=self.neck_pivot, rot=(22, 0, 0))
        # Dark black flowing mane crest along neck
        part((0.0, 0.38, -0.04), (0.12, 0.74, 0.14), mane, par=self.neck_pivot, rot=(22, 0, 0))
        part((0.0, 0.66, 0.08), (0.14, 0.24, 0.16), mane, par=self.neck_pivot, rot=(14, 0, 0))

        # Sculpted head, tapered muzzle, pointed ears, dark forelock & black eyes
        part((0.0, 0.72, 0.40), (0.36, 0.34, 0.46), coat, par=self.neck_pivot, rot=(10, 0, 0))
        part((0.0, 0.65, 0.68), (0.28, 0.24, 0.30), muzzle, par=self.neck_pivot, rot=(10, 0, 0))
        # Subtle dark nostrils
        part((-0.07, 0.64, 0.83), (0.05, 0.05, 0.03), hoof, par=self.neck_pivot)
        part((0.07, 0.64, 0.83), (0.05, 0.05, 0.03), hoof, par=self.neck_pivot)
        # Pointed equine ears with dark tips
        for ex in (-0.12, 0.12):
            part((ex, 0.94, 0.26), (0.08, 0.20, 0.10), coat_d, par=self.neck_pivot, rot=(-8, 0, 0))
            part((ex, 1.03, 0.26), (0.06, 0.07, 0.08), mane, par=self.neck_pivot, rot=(-8, 0, 0))
        # Forelock tuft between ears
        part((0.0, 0.86, 0.48), (0.12, 0.12, 0.16), mane, par=self.neck_pivot, rot=(18, 0, 0))
        # Glossy black eyes on sides of head
        self.eye_l = part((-0.185, 0.76, 0.44), (0.04, 0.09, 0.10), eye, par=self.neck_pivot)
        self.eye_r = part((0.185, 0.76, 0.44), (0.04, 0.09, 0.10), eye, par=self.neck_pivot)

        # Articulated swishing black tail
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, -0.74))
        part((0.0, -0.14, -0.10), (0.14, 0.36, 0.14), mane, par=self.tail_pivot, rot=(-24, 0, 0))
        part((0.0, -0.44, -0.18), (0.16, 0.42, 0.16), mane, par=self.tail_pivot, rot=(-12, 0, 0))

        # 4 tall slender articulated legs with dark black stockings & hooves
        def make_leg(lx: float, lz: float) -> Entity:
            piv = Entity(parent=self.body_pivot, position=(lx, 0.92, lz))
            part((0.0, -0.22, 0.0), (0.18, 0.44, 0.20), coat_d, par=piv)
            part((0.0, -0.58, 0.0), (0.15, 0.34, 0.16), stock, par=piv)
            part((0.0, -0.82, 0.01), (0.17, 0.16, 0.19), hoof, par=piv)
            return piv

        self.leg_fl = make_leg(-0.22, 0.50)
        self.leg_fr = make_leg(0.22, 0.50)
        self.leg_bl = make_leg(-0.22, -0.50)
        self.leg_br = make_leg(0.22, -0.50)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.05, 0.03, 1.68),
            color=color.rgba32(10, 12, 18, 105),
            shader=unlit_shader,
            unlit=True,
        )

        self._pop_bits = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.24, 0.24, 0.24),
                color=color.rgb32(*(coat if i % 2 == 0 else mane)),
                shader=lit_with_shadows_shader,
                enabled=False,
            )
            for i in range(6)
        ]

        self.hp_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.016), color=color.rgba32(14, 16, 22, 215), enabled=False),
            6,
        )
        self.hp_fill = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.132, 0.010), color=color.rgb32(220, 68, 56), enabled=False),
            7,
        )
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.58,
                color=color.rgb32(236, 240, 248),
                use_tags=False,
                enabled=False,
            ),
            8,
        )
        self._last_label: str = ""
        self._was_flashing: bool = False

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
        in_view = dist2 <= (56.0 * 56.0)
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

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 112, 98)
            for p, _ in self._tint_parts:
                p.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for p, orig_rgb in self._tint_parts:
                p.color = color.rgb32(*orig_rgb)

        if not m.alive:
            t_fall = min(1.0, m.death_timer / 0.42)
            self.body_pivot.rotation_z = 88.0 * (t_fall * t_fall)
            self.body_pivot.y = 0.16 * (1.0 - t_fall)
            for i, bp in enumerate(self._pop_bits):
                _set_enabled(bp, True)
                ang = i * (2.0 * math.pi / len(self._pop_bits)) + 0.4
                tb = min(1.0, m.death_timer / 0.85)
                bp.position = (
                    math.cos(ang) * (0.3 + tb * 1.2),
                    max(0.10, 0.85 + tb * 1.0 - tb * tb * 1.8),
                    math.sin(ang) * (0.3 + tb * 1.2),
                )
                bp.rotation = (tb * 200.0 + i * 40.0, tb * 150.0, tb * 120.0)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_z = 0.0
        swing = math.sin(m.walk_phase) * 28.0 * m.speed_ratio
        self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.05 * m.speed_ratio
        self.leg_fl.rotation_x = swing
        self.leg_br.rotation_x = swing
        self.leg_fr.rotation_x = -swing
        self.leg_bl.rotation_x = -swing

        # Gentle neck nod while walking or grazing; tail swishes softly
        if m.speed_ratio > 0.15:
            self.neck_pivot.rotation_x = math.sin(m.walk_phase) * 7.0
        else:
            self.neck_pivot.rotation_x = 12.0 + math.sin(time_s * 1.4 + m.x) * 8.0
        self.tail_pivot.rotation_z = math.sin(time_s * 2.6 + m.z) * 14.0

        if not show_ui or dist2 > (22.0 * 22.0):
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        proj = _world_to_ui(Vec3(m.x, m.y + 2.38, m.z))
        if proj is None:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        ux, uy = proj
        _set_enabled(self.hp_bg, True)
        _set_enabled(self.hp_fill, True)
        _set_enabled(self.label_text, True)
        self.hp_bg.position = (ux, uy, 0.0)
        frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
        self.hp_fill.scale_x = 0.132 * frac
        self.hp_fill.position = (ux - (0.132 * (1.0 - frac)) * 0.5, uy, 0.0)
        lbl = f"{m.name} ({m.hp}/{m.max_hp})"
        if self._last_label != lbl:
            self._last_label = lbl
            self.label_text.text = lbl
        self.label_text.position = (ux, uy + 0.024, 0.0)


class BrownHorseVisual(HorseVisual):
    """Warm bay-brown mare with darker black mane, tail, stockings, and black eyes."""

    _COAT_MAIN = (118, 68, 38)
    _COAT_DARK = (82, 44, 24)
    _COAT_LIGHT = (142, 86, 48)
    _STOCKING = (28, 24, 22)
    _MANE_TAIL = (22, 18, 18)
    _HOOF = (16, 14, 14)
    _MUZZLE = (62, 38, 28)
    _EYE = (10, 10, 12)


class UndeadClericVisual:
    """Armored skeletal Undead Cleric wearing steel plate mail, a cobalt clerical tabard, and a crested cleric helmet."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []

        ivory = (234, 228, 212)
        ivory_shade = (198, 192, 176)
        socket_dark = (24, 22, 30)
        steel = (146, 156, 172)
        steel_dark = (94, 102, 118)
        steel_bright = (188, 198, 214)
        tabard_blue = (44, 84, 152)
        gold_trim = (218, 182, 78)
        eye_blue = (96, 192, 255)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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
                self._parts.append((e, rgb))
            return e

        # Armored skeletal legs (bony thighs + steel greaves & sabatons)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.56, 0.0))
        part((0.0, -0.14, 0.0), (0.12, 0.26, 0.12), ivory, par=self.leg_l)
        part((0.0, -0.34, 0.01), (0.19, 0.28, 0.19), steel, par=self.leg_l)
        part((0.0, -0.22, 0.04), (0.18, 0.08, 0.16), steel_dark, par=self.leg_l)
        part((0.0, -0.51, 0.06), (0.19, 0.10, 0.27), steel_dark, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.56, 0.0))
        part((0.0, -0.14, 0.0), (0.12, 0.26, 0.12), ivory, par=self.leg_r)
        part((0.0, -0.34, 0.01), (0.19, 0.28, 0.19), steel, par=self.leg_r)
        part((0.0, -0.22, 0.04), (0.18, 0.08, 0.16), steel_dark, par=self.leg_r)
        part((0.0, -0.51, 0.06), (0.19, 0.10, 0.27), steel_dark, par=self.leg_r)

        # Steel cuirass + waist tassets + cobalt clerical tabard with golden cross
        part((0.0, 0.60, 0.0), (0.48, 0.16, 0.28), steel_dark)
        part((0.0, 0.90, 0.0), (0.52, 0.50, 0.30), steel)
        part((0.0, 1.14, 0.0), (0.58, 0.10, 0.32), steel_bright)
        # Cobalt clerical tabard front & back + gold cross emblem
        part((0.0, 0.72, 0.165), (0.28, 0.56, 0.04), tabard_blue)
        part((0.0, 0.72, -0.165), (0.28, 0.54, 0.04), tabard_blue)
        part((0.0, 0.88, 0.192), (0.055, 0.24, 0.025), gold_trim)
        part((0.0, 0.92, 0.192), (0.17, 0.055, 0.025), gold_trim)
        # Gold-buckled belt
        part((0.0, 0.65, 0.0), (0.52, 0.08, 0.33), steel_dark)
        part((0.0, 0.65, 0.178), (0.12, 0.10, 0.04), gold_trim)

        # Armored pauldrons + skeletal arms + steel vambraces + Cleric's flanged mace in right hand
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.38, 1.12, 0.0))
        part((0.0, 0.02, 0.0), (0.24, 0.20, 0.26), steel_bright, par=self.arm_l)
        part((0.0, -0.16, 0.0), (0.11, 0.22, 0.11), ivory, par=self.arm_l)
        part((0.0, -0.34, 0.0), (0.16, 0.22, 0.16), steel, par=self.arm_l)
        part((0.0, -0.49, 0.03), (0.13, 0.11, 0.14), ivory_shade, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.38, 1.12, 0.0))
        part((0.0, 0.02, 0.0), (0.24, 0.20, 0.26), steel_bright, par=self.arm_r)
        part((0.0, -0.16, 0.0), (0.11, 0.22, 0.11), ivory, par=self.arm_r)
        part((0.0, -0.34, 0.0), (0.16, 0.22, 0.16), steel, par=self.arm_r)
        part((0.0, -0.49, 0.03), (0.13, 0.11, 0.14), ivory_shade, par=self.arm_r)

        # Cleric's Flanged Mace (held forward-upward in right hand)
        self.mace_pivot = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.12), rotation=(55, 0, 0))
        part((0.0, 0.26, 0.0), (0.07, 0.78, 0.07), steel_dark, par=self.mace_pivot)
        part((0.0, 0.62, 0.0), (0.12, 0.08, 0.12), gold_trim, par=self.mace_pivot)
        part((0.0, 0.74, 0.0), (0.22, 0.20, 0.22), steel_bright, par=self.mace_pivot)
        part((0.0, 0.74, 0.0), (0.28, 0.16, 0.06), steel, par=self.mace_pivot)
        part((0.0, 0.74, 0.0), (0.06, 0.16, 0.28), steel, par=self.mace_pivot)
        self.mace_gem = part((0.0, 0.88, 0.0), (0.10, 0.12, 0.10), eye_blue, par=self.mace_pivot, emissive=True)

        # Skull + Armored Cleric Helmet (domed steel crown, cheek guards, brow band, gold crest)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.36, 0.40), ivory, par=self.head_pivot)
        part((0.0, 0.03, 0.05), (0.28, 0.12, 0.30), ivory_shade, par=self.head_pivot)
        part((-0.10, 0.22, 0.205), (0.11, 0.10, 0.04), socket_dark, par=self.head_pivot)
        part((0.10, 0.22, 0.205), (0.11, 0.10, 0.04), socket_dark, par=self.head_pivot)
        self.eye_l = part((-0.10, 0.22, 0.226), (0.05, 0.05, 0.025), eye_blue, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.10, 0.22, 0.226), (0.05, 0.05, 0.025), eye_blue, par=self.head_pivot, emissive=True)

        # Cleric Helmet dome, brow band, nasal guard, cheek plates, & tall clerical crest
        part((0.0, 0.37, -0.01), (0.48, 0.18, 0.48), steel, par=self.head_pivot)
        part((0.0, 0.48, -0.01), (0.38, 0.12, 0.40), steel_bright, par=self.head_pivot)
        part((0.0, 0.30, 0.225), (0.50, 0.07, 0.06), gold_trim, par=self.head_pivot)
        part((0.0, 0.20, 0.235), (0.055, 0.20, 0.04), steel_bright, par=self.head_pivot)
        part((-0.235, 0.17, 0.03), (0.06, 0.28, 0.34), steel_dark, par=self.head_pivot)
        part((0.235, 0.17, 0.03), (0.06, 0.28, 0.34), steel_dark, par=self.head_pivot)
        part((0.0, 0.22, -0.23), (0.46, 0.34, 0.06), steel_dark, par=self.head_pivot)
        # Raised clerical mitre crest fin in gold & cobalt
        part((0.0, 0.58, 0.0), (0.08, 0.16, 0.34), gold_trim, par=self.head_pivot)
        part((0.0, 0.56, 0.0), (0.10, 0.10, 0.18), tabard_blue, par=self.head_pivot)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(12, 14, 22, 108),
            shader=unlit_shader,
            unlit=True,
        )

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
                color=color.rgb32(230, 240, 255),
                use_tags=False,
                enabled=False,
            ),
            8,
        )
        self._last_label: str = ""
        self._was_flashing: bool = False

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
        in_view = dist2 <= (56.0 * 56.0)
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

        if not m.alive:
            t = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation_x = -86.0 * t
            self.body_pivot.y = -0.10 * t
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_x = 0.0
        stride = math.sin(m.walk_phase) * 28.0 * m.speed_ratio
        self.leg_l.rotation_x = stride
        self.leg_r.rotation_x = -stride
        self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.05 * m.speed_ratio
        self.head_pivot.rotation_y = math.sin(time_s * 1.9 + m.x) * 8.0

        cast_t = getattr(m, "cast_anim_timer", 0.0)
        if cast_t > 0.0:
            # Raise mace high when channeling Heal / Bless / Regen!
            lift = math.sin(min(1.0, cast_t / 0.65) * math.pi)
            self.arm_r.rotation_x = -125.0 * lift
            self.arm_l.rotation_x = -85.0 * lift
        elif m.attack_swing_timer > 0.0:
            sw = math.sin((m.attack_swing_timer / 0.30) * math.pi)
            self.arm_r.rotation_x = -95.0 * sw
            self.arm_l.rotation_x = -stride * 0.6
        else:
            self.arm_r.rotation_x = -stride * 0.55 - 12.0
            self.arm_l.rotation_x = stride * 0.55

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for e, base_rgb in self._parts:
                e.color = color.rgb32(255, 118, 102) if flashing else color.rgb32(*base_rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 2.15, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.14 * ratio
            self.hp_fill.position = (ux - 0.07 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.022, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class _DarkForestHumanoidVisual:
    """Shared blocky flat-shaded Humanoid rig for Forestman and Crownwatch Escort Guard."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity, variant: str) -> None:
        self.monster = monster
        self._variant = variant
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.3 + monster.home_z * 1.7) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0)):
            ent = Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._parts.append((ent, rgb))
            return ent

        skin = (232, 198, 166)
        eye_dark = (26, 28, 34)
        steel = (192, 202, 214)
        steel_d = (128, 138, 152)
        gold = (228, 188, 68)
        leather = (96, 60, 34)
        leather_d = (66, 40, 22)

        if variant == "forestman":
            tunic = (36, 114, 52)
            tunic_d = (26, 84, 38)
            pants = (58, 44, 30)
            boots = (44, 30, 18)
            cap = (30, 98, 44)
            feather = (218, 44, 42)
        else:  # crownwatch_guard
            tunic = (38, 76, 164)
            tunic_d = (28, 56, 128)
            pants = (74, 80, 92)
            boots = (52, 56, 66)
            cap = steel
            feather = gold

        # Legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.56, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        for leg in (self.leg_l, self.leg_r):
            part((0.0, -0.22, 0.0), (0.20, 0.44, 0.22), pants, par=leg)
            part((0.0, -0.46, 0.03), (0.21, 0.16, 0.26), boots, par=leg)

        # Torso & belt (cleanly proud of torso Z=±0.17 to avoid coplanar Z-fighting)
        part((0.0, 0.94, 0.0), (0.56, 0.68, 0.34), tunic)
        part((0.0, 0.68, 0.0), (0.59, 0.12, 0.37), leather)
        part((0.0, 0.68, 0.195), (0.14, 0.10, 0.03), gold)

        if variant == "forestman":
            # Back quiver with white-fletched arrows + forest cape
            part((0.0, 0.92, -0.20), (0.50, 0.62, 0.08), tunic_d)
            part((0.14, 1.00, -0.26), (0.16, 0.44, 0.14), leather, rot=(0, 0, -14))
            for ao in (-0.04, 0.04):
                part((0.18 + ao, 1.24, -0.26), (0.04, 0.14, 0.04), (242, 238, 224), rot=(0, 0, -14))
        else:
            # Royal gold crest on surcoat + steel pauldrons (raised cleanly above arm pivots)
            part((0.0, 0.98, 0.18), (0.18, 0.24, 0.04), gold)
            part((-0.38, 1.24, 0.0), (0.24, 0.14, 0.36), steel)
            part((0.38, 1.24, 0.0), (0.24, 0.14, 0.36), steel)

        # Head + signature headgear
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.32, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.40, 0.40), skin, par=self.head_pivot)
        part((-0.10, 0.23, 0.21), (0.07, 0.07, 0.04), eye_dark, par=self.head_pivot)
        part((0.10, 0.23, 0.21), (0.07, 0.07, 0.04), eye_dark, par=self.head_pivot)
        if variant == "forestman":
            # Classic pointed Robin Hood Forestman cap with bright crimson feather!
            part((0.0, 0.42, -0.02), (0.48, 0.14, 0.46), cap, par=self.head_pivot)
            part((0.0, 0.54, -0.08), (0.34, 0.18, 0.34), cap, par=self.head_pivot, rot=(-16, 0, 0))
            part((0.0, 0.64, -0.18), (0.20, 0.16, 0.22), tunic_d, par=self.head_pivot, rot=(-28, 0, 0))
            part((0.20, 0.62, 0.02), (0.06, 0.34, 0.10), feather, par=self.head_pivot, rot=(10, 0, -24))
        else:
            # Silver Crownwatch kettle helmet with nasal guard & gold rim
            part((0.0, 0.42, 0.0), (0.50, 0.16, 0.48), steel, par=self.head_pivot)
            part((0.0, 0.54, 0.0), (0.40, 0.16, 0.40), steel_d, par=self.head_pivot)
            part((0.0, 0.30, 0.22), (0.07, 0.18, 0.06), steel, par=self.head_pivot)
            part((0.0, 0.42, 0.25), (0.46, 0.06, 0.04), gold, par=self.head_pivot)

        # Left arm (curved wooden bow for Forestman; blue & gold kite shield for Crownwatch Escort)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 1.15, 0.0))
        part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), tunic_d, par=self.arm_l)
        part((0.0, -0.46, 0.02), (0.16, 0.14, 0.18), skin, par=self.arm_l)
        if variant == "forestman":
            # Wooden longbow held in left hand
            part((-0.06, -0.44, 0.16), (0.07, 0.68, 0.09), leather, par=self.arm_l, rot=(12, 0, 0))
            part((-0.06, -0.12, 0.06), (0.06, 0.22, 0.08), leather_d, par=self.arm_l, rot=(-32, 0, 0))
            part((-0.06, -0.76, 0.06), (0.06, 0.22, 0.08), leather_d, par=self.arm_l, rot=(32, 0, 0))
        else:
            # Royal blue & gold kite shield
            part((-0.10, -0.34, 0.14), (0.08, 0.62, 0.46), tunic, par=self.arm_l)
            part((-0.14, -0.34, 0.14), (0.04, 0.48, 0.10), gold, par=self.arm_l)
            part((-0.14, -0.26, 0.14), (0.04, 0.10, 0.34), gold, par=self.arm_l)

        # Right arm + Short Sword
        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.15, 0.0))
        part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), tunic_d, par=self.arm_r)
        part((0.0, -0.46, 0.02), (0.16, 0.14, 0.18), skin, par=self.arm_r)
        part((0.0, -0.46, 0.22), (0.06, 0.06, 0.22), leather_d, par=self.arm_r)
        part((0.0, -0.46, 0.34), (0.20, 0.06, 0.06), gold, par=self.arm_r)
        part((0.0, -0.46, 0.72), (0.06, 0.10, 0.72), steel, par=self.arm_r)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.86, 0.03, 0.86),
            color=color.rgba32(12, 14, 22, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(242, 238, 224), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.40)
            self.body_pivot.rotation_x = -90.0 * fall
            self.body_pivot.y = -0.10 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_x = 0.0
        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 7.8 + self._phase) * min(1.0, speed / 2.2)
        self.body_pivot.y = abs(stride) * 0.05
        self.leg_l.rotation_x = stride * 28.0
        self.leg_r.rotation_x = -stride * 28.0
        self.arm_l.rotation_x = -stride * 18.0
        if m.attack_swing_timer > 0.0:
            p = 1.0 - (m.attack_swing_timer / 0.30)
            self.arm_r.rotation_x = -82.0 + math.sin(p * math.pi) * 110.0
        else:
            self.arm_r.rotation_x = stride * 18.0 - (24.0 if m.engaged else 0.0)
        self.head_pivot.rotation_y = math.sin(time_s * 1.4 + self._phase) * 7.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 2.15, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.14 * ratio
            self.hp_fill.position = (ux - 0.07 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.022, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class ForestmanVisual(_DarkForestHumanoidVisual):
    """Green-tunicked Sherwood Forestman with feathered cap, back quiver, longbow, and short sword."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, variant="forestman")


class CrownwatchGuardVisual(_DarkForestHumanoidVisual):
    """Royal-blue Crownwatch Escort Guard with silver kettle helmet, kite shield, and steel blade."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, variant="crownwatch_guard")


class AcolyteVisual:
    """Hunched, skeleton-sized Undead cultist in crimson-red and gold robes with a pitch-black obscured face and two glowing red eyes (unarmed)."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.5 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        crimson = (148, 22, 32)
        crimson_d = (104, 14, 22)
        crimson_l = (176, 32, 42)
        gold = (224, 184, 62)
        gold_d = (178, 142, 46)
        void_face = (10, 8, 14)
        eye_red = (252, 42, 46)
        sash_dark = (36, 18, 24)

        # Flowing crimson robe hem & concealed legs (gives gliding/shuffling cultist silhouette)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.14, 0.44, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.14, 0.44, 0.0))
        part((0.0, -0.22, 0.0), (0.20, 0.42, 0.24), crimson_d, par=self.leg_l)
        part((0.0, -0.22, 0.0), (0.20, 0.42, 0.24), crimson_d, par=self.leg_r)
        # Flared robe skirt with ornate gold bottom trim
        part((0.0, 0.42, 0.0), (0.60, 0.56, 0.44), crimson)
        part((0.0, 0.14, 0.0), (0.63, 0.09, 0.47), gold)

        # Hunched upper torso (pitched forward ~18 deg!) with gold stole & dark sash
        self.torso_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.68, 0.0), rotation=(18, 0, 0))
        part((0.0, 0.32, 0.02), (0.54, 0.62, 0.38), crimson, par=self.torso_pivot)
        # Hunched back-cloak bulge & gold ceremonial stole down front
        part((0.0, 0.44, -0.16), (0.56, 0.48, 0.22), crimson_d, par=self.torso_pivot, rot=(-12, 0, 0))
        part((0.0, 0.30, 0.22), (0.14, 0.58, 0.04), gold, par=self.torso_pivot)
        part((0.0, 0.08, 0.02), (0.57, 0.11, 0.41), sash_dark, par=self.torso_pivot)
        part((0.0, 0.08, 0.23), (0.16, 0.11, 0.04), gold_d, par=self.torso_pivot)
        # Crimson-and-gold draped mantle over hunched shoulders
        part((0.0, 0.60, 0.0), (0.66, 0.16, 0.44), crimson_l, par=self.torso_pivot)
        part((0.0, 0.54, 0.22), (0.62, 0.07, 0.05), gold, par=self.torso_pivot)

        # Deep overhanging pointed crimson hood + pitch-black shadow face + TWO GLOWING RED EYES
        self.head_pivot = Entity(parent=self.torso_pivot, position=(0.0, 0.68, 0.10), rotation=(-10, 0, 0))
        # Void-black obscured face inside the hood
        part((0.0, 0.16, 0.06), (0.34, 0.34, 0.30), void_face, par=self.head_pivot)
        # Two piercing glowing crimson eyes peering out of the darkness
        part((-0.09, 0.18, 0.22), (0.075, 0.055, 0.04), eye_red, par=self.head_pivot, emissive=True)
        part((0.09, 0.18, 0.22), (0.075, 0.055, 0.04), eye_red, par=self.head_pivot, emissive=True)
        # Crimson hood walls, overhanging cowl brow, gold trim, and pointed trailing hood tip
        part((0.0, 0.38, -0.02), (0.48, 0.14, 0.50), crimson, par=self.head_pivot)
        part((-0.22, 0.18, 0.02), (0.10, 0.42, 0.46), crimson, par=self.head_pivot)
        part((0.22, 0.18, 0.02), (0.10, 0.42, 0.46), crimson, par=self.head_pivot)
        part((0.0, 0.18, -0.22), (0.46, 0.42, 0.12), crimson_d, par=self.head_pivot)
        # Gold hood border framing the shadowed face
        part((0.0, 0.34, 0.24), (0.48, 0.06, 0.05), gold, par=self.head_pivot)
        part((-0.22, 0.16, 0.24), (0.06, 0.38, 0.05), gold, par=self.head_pivot)
        part((0.22, 0.16, 0.24), (0.06, 0.38, 0.05), gold, par=self.head_pivot)
        # Pointed cultist hood tail drooping behind
        part((0.0, 0.38, -0.32), (0.28, 0.22, 0.26), crimson_d, par=self.head_pivot, rot=(-28, 0, 0))

        # Unarmed draped crimson sleeves with gold cuffs & shadowy hands (cleanly clear of torso & mantle)
        self.arm_l = Entity(parent=self.torso_pivot, position=(-0.395, 0.50, 0.06))
        self.arm_r = Entity(parent=self.torso_pivot, position=(0.395, 0.50, 0.06))
        for arm in (self.arm_l, self.arm_r):
            part((0.0, -0.22, 0.04), (0.20, 0.48, 0.24), crimson, par=arm)
            part((0.0, -0.44, 0.06), (0.22, 0.08, 0.26), gold, par=arm)
            part((0.0, -0.50, 0.08), (0.14, 0.12, 0.14), void_face, par=arm)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.88, 0.03, 0.88),
            color=color.rgba32(12, 10, 18, 128),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(246, 224, 224), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.40)
            self.body_pivot.rotation_x = -90.0 * fall
            self.body_pivot.y = -0.10 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_x = 0.0
        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 6.8 + self._phase) * min(1.0, speed / 2.0)
        self.body_pivot.y = abs(stride) * 0.04
        self.leg_l.rotation_x = stride * 20.0
        self.leg_r.rotation_x = -stride * 20.0
        casting = m.attack_swing_timer > 0.0 or getattr(m, "cast_anim_timer", 0.0) > 0.0
        if casting:
            # Raise both draped crimson sleeves forward to channel shadow/arcane energy
            self.arm_l.rotation_x = -76.0 + math.sin(time_s * 16.0) * 10.0
            self.arm_r.rotation_x = -76.0 - math.sin(time_s * 16.0) * 10.0
        else:
            self.arm_l.rotation_x = -18.0 - stride * 12.0
            self.arm_r.rotation_x = -18.0 + stride * 12.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.2 + self._phase) * 6.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 2.05, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.14 * ratio
            self.hp_fill.position = (ux - 0.07 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.022, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class HierophantVisual:
    """Upright Undead cult leader in black-and-gold robes, obscured shadow face with glowing red eyes, carrying a yellow tome."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.4 + monster.home_z * 1.8) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        robe_black = (24, 24, 30)
        robe_deep = (14, 14, 20)
        robe_accent = (38, 36, 46)
        gold = (232, 192, 66)
        gold_d = (182, 144, 46)
        void_face = (8, 8, 12)
        eye_red = (252, 42, 46)
        book_yellow = (244, 204, 52)
        book_spine = (186, 138, 28)
        book_pages = (244, 236, 208)

        # Tall upright black-and-gold robe skirt & legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.14, 0.48, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.14, 0.48, 0.0))
        part((0.0, -0.24, 0.0), (0.20, 0.46, 0.22), robe_deep, par=self.leg_l)
        part((0.0, -0.24, 0.0), (0.20, 0.46, 0.22), robe_deep, par=self.leg_r)
        part((0.0, 0.44, 0.0), (0.62, 0.62, 0.42), robe_black)
        part((0.0, 0.14, 0.0), (0.65, 0.10, 0.45), gold)

        # Upright stately torso with ceremonial gold stole, sash & shoulder mantle
        part((0.0, 1.06, 0.0), (0.56, 0.68, 0.36), robe_black)
        part((0.0, 1.06, 0.19), (0.16, 0.66, 0.04), gold)
        part((0.0, 0.78, 0.0), (0.59, 0.11, 0.39), robe_accent)
        part((0.0, 0.78, 0.20), (0.18, 0.12, 0.05), gold_d)
        # Broad gold-trimmed shoulder mantle
        part((0.0, 1.36, 0.0), (0.72, 0.16, 0.42), robe_deep)
        part((0.0, 1.30, 0.21), (0.68, 0.07, 0.05), gold)

        # Tall upright black-and-gold hood framing obscured void-black face + two glowing red eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.44, 0.0))
        part((0.0, 0.18, 0.04), (0.34, 0.34, 0.30), void_face, par=self.head_pivot)
        part((-0.09, 0.20, 0.20), (0.075, 0.055, 0.04), eye_red, par=self.head_pivot, emissive=True)
        part((0.09, 0.20, 0.20), (0.075, 0.055, 0.04), eye_red, par=self.head_pivot, emissive=True)
        # Hood walls & gold border + tall ceremonial mitered peak
        part((0.0, 0.40, -0.02), (0.48, 0.14, 0.48), robe_black, par=self.head_pivot)
        part((0.0, 0.52, -0.04), (0.32, 0.16, 0.34), robe_deep, par=self.head_pivot)
        part((-0.22, 0.20, 0.0), (0.10, 0.44, 0.44), robe_black, par=self.head_pivot)
        part((0.22, 0.20, 0.0), (0.10, 0.44, 0.44), robe_black, par=self.head_pivot)
        part((0.0, 0.20, -0.22), (0.46, 0.44, 0.12), robe_deep, par=self.head_pivot)
        part((0.0, 0.36, 0.22), (0.48, 0.06, 0.05), gold, par=self.head_pivot)
        part((-0.22, 0.18, 0.22), (0.06, 0.40, 0.05), gold, par=self.head_pivot)
        part((0.22, 0.18, 0.22), (0.06, 0.40, 0.05), gold, par=self.head_pivot)

        # Left arm holding a bright YELLOW BOOK (cleanly clear of torso ±0.28 & shoulder mantle)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.405, 1.25, 0.0), rotation=(-34, 0, 0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_black, par=self.arm_l)
        part((0.0, -0.44, 0.02), (0.22, 0.08, 0.24), gold, par=self.arm_l)
        part((0.0, -0.50, 0.04), (0.14, 0.12, 0.14), void_face, par=self.arm_l)
        # Yellow book held upright/cradled in left hand
        part((-0.02, -0.46, 0.20), (0.24, 0.32, 0.09), book_yellow, par=self.arm_l, rot=(18, 12, 0))
        part((-0.14, -0.46, 0.20), (0.05, 0.32, 0.10), book_spine, par=self.arm_l, rot=(18, 12, 0))
        part((0.08, -0.46, 0.20), (0.04, 0.28, 0.07), book_pages, par=self.arm_l, rot=(18, 12, 0))

        # Right arm (unarmed — raised high when channeling Adept's Fervor)
        self.arm_r = Entity(parent=self.body_pivot, position=(0.405, 1.25, 0.0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_black, par=self.arm_r)
        part((0.0, -0.44, 0.02), (0.22, 0.08, 0.24), gold, par=self.arm_r)
        part((0.0, -0.50, 0.04), (0.14, 0.12, 0.14), void_face, par=self.arm_r)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.90, 0.03, 0.90),
            color=color.rgba32(12, 10, 18, 128),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(246, 232, 188), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.40)
            self.body_pivot.rotation_x = -90.0 * fall
            self.body_pivot.y = -0.10 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        kneel = float(getattr(m, "kneel_progress", 0.0))
        if kneel > 0.01:
            # Drop to both knees with arms outstretched in front, trembling & pleading for mercy
            tremble = math.sin(time_s * 16.0 + self._phase) * 2.2 * kneel
            plead_wave = math.sin(time_s * 4.4 + self._phase) * 4.5 * kneel
            self.body_pivot.y = -0.36 * kneel
            self.body_pivot.rotation = (12.0 * kneel, 0.0, tremble * 0.65)
            self.leg_l.rotation_x = 84.0 * kneel
            self.leg_r.rotation_x = 84.0 * kneel
            self.arm_l.rotation = (-82.0 * kneel + plead_wave, 16.0 * kneel, -14.0 * kneel)
            self.arm_r.rotation = (-86.0 * kneel - plead_wave, -16.0 * kneel, 14.0 * kneel)
            self.head_pivot.rotation = (-12.0 * kneel, math.sin(time_s * 5.2 + self._phase) * 10.0 * kneel, 0.0)
        else:
            self.body_pivot.rotation = (0.0, 0.0, 0.0)
            speed = math.hypot(m.vx, m.vz)
            stride = math.sin(time_s * 6.4 + self._phase) * min(1.0, speed / 2.0)
            self.body_pivot.y = abs(stride) * 0.04
            self.leg_l.rotation_x = stride * 18.0
            self.leg_r.rotation_x = -stride * 18.0
            casting = getattr(m, "cast_anim_timer", 0.0) > 0.0
            self.arm_l.rotation = (-42.0 if casting else -32.0, 0.0, 0.0)
            self.arm_r.rotation = ((-108.0 + math.sin(time_s * 14.0) * 10.0) if casting else (stride * 14.0), 0.0, 0.0)
            self.head_pivot.rotation = (0.0, math.sin(time_s * 1.1 + self._phase) * 5.0, 0.0)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 2.25 - 0.36 * kneel, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.14 * ratio
            self.hp_fill.position = (ux - 0.07 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.022, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class BrimstoneImpVisual:
    """Tiny vivid-crimson Fiend with curled dark horns, bat wings, forked tail, and glowing yellow eyes."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.1 + monster.home_z * 1.7) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        skin_red = (218, 36, 40)
        skin_dark = (152, 20, 26)
        skin_bright = (242, 62, 54)
        horn_black = (34, 26, 32)
        wing_mem = (118, 18, 28)
        eye_yellow = (255, 224, 62)

        # Tiny scampering digitigrade legs with charcoal hooves
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.11, 0.30, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.11, 0.30, 0.0))
        part((0.0, -0.13, 0.0), (0.11, 0.24, 0.12), skin_dark, par=self.leg_l)
        part((0.0, -0.26, 0.03), (0.12, 0.08, 0.16), horn_black, par=self.leg_l)
        part((0.0, -0.13, 0.0), (0.11, 0.24, 0.12), skin_dark, par=self.leg_r)
        part((0.0, -0.26, 0.03), (0.12, 0.08, 0.16), horn_black, par=self.leg_r)

        # Compact hunched imp torso
        part((0.0, 0.48, 0.02), (0.32, 0.34, 0.24), skin_red, rot=(10, 0, 0))
        part((0.0, 0.45, 0.13), (0.20, 0.22, 0.06), skin_bright, rot=(10, 0, 0))

        # Big mischievous imp head with pointed ears, curled dark horns & glowing yellow eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.68, 0.06))
        part((0.0, 0.14, 0.0), (0.30, 0.26, 0.28), skin_red, par=self.head_pivot)
        # Snout / impish grin ridge
        part((0.0, 0.07, 0.15), (0.18, 0.09, 0.08), skin_dark, par=self.head_pivot)
        # Glowing sulfur-yellow eyes
        part((-0.08, 0.17, 0.15), (0.065, 0.055, 0.04), eye_yellow, par=self.head_pivot, emissive=True)
        part((0.08, 0.17, 0.15), (0.065, 0.055, 0.04), eye_yellow, par=self.head_pivot, emissive=True)
        # Pointed ears
        part((-0.20, 0.16, 0.0), (0.14, 0.07, 0.06), skin_dark, par=self.head_pivot, rot=(0, 0, 22))
        part((0.20, 0.16, 0.0), (0.14, 0.07, 0.06), skin_dark, par=self.head_pivot, rot=(0, 0, -22))
        # Curled dark devil horns
        part((-0.11, 0.32, -0.02), (0.07, 0.16, 0.07), horn_black, par=self.head_pivot, rot=(-16, 0, 22))
        part((-0.16, 0.42, -0.06), (0.05, 0.12, 0.05), horn_black, par=self.head_pivot, rot=(-28, 0, 34))
        part((0.11, 0.32, -0.02), (0.07, 0.16, 0.07), horn_black, par=self.head_pivot, rot=(-16, 0, -22))
        part((0.16, 0.42, -0.06), (0.05, 0.12, 0.05), horn_black, par=self.head_pivot, rot=(-28, 0, -34))

        # Small clawed imp arms
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.21, 0.58, 0.04))
        self.arm_r = Entity(parent=self.body_pivot, position=(0.21, 0.58, 0.04))
        part((0.0, -0.14, 0.04), (0.09, 0.26, 0.10), skin_red, par=self.arm_l)
        part((0.0, -0.27, 0.06), (0.09, 0.08, 0.10), horn_black, par=self.arm_l)
        part((0.0, -0.14, 0.04), (0.09, 0.26, 0.10), skin_red, par=self.arm_r)
        part((0.0, -0.27, 0.06), (0.09, 0.08, 0.10), horn_black, par=self.arm_r)

        # Pair of angled bat-like wings on back
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.10, 0.56, -0.12))
        self.wing_r = Entity(parent=self.body_pivot, position=(0.10, 0.56, -0.12))
        part((-0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_l, rot=(0, 24, 18))
        part((-0.18, 0.18, -0.08), (0.28, 0.04, 0.05), horn_black, par=self.wing_l, rot=(0, 24, 24))
        part((0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_r, rot=(0, -24, -18))
        part((0.18, 0.18, -0.08), (0.28, 0.04, 0.05), horn_black, par=self.wing_r, rot=(0, -24, -24))

        # Pointed spade-tip devil tail
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.34, -0.12))
        part((0.0, -0.04, -0.14), (0.06, 0.06, 0.28), skin_dark, par=self.tail_pivot, rot=(-16, 0, 0))
        part((0.0, 0.04, -0.30), (0.05, 0.05, 0.18), skin_red, par=self.tail_pivot, rot=(28, 0, 0))
        part((0.0, 0.08, -0.40), (0.12, 0.04, 0.12), horn_black, par=self.tail_pivot, rot=(24, 45, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.56, 0.03, 0.56),
            color=color.rgba32(14, 8, 12, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.132, 0.014), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(255, 198, 186), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            fall = min(1.0, m.death_timer / 0.35)
            self.body_pivot.rotation_x = -90.0 * fall
            self.body_pivot.y = -0.06 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_x = 0.0
        speed = math.hypot(m.vx, m.vz)
        scamper = math.sin(time_s * 12.5 + self._phase) * min(1.0, speed / 1.8)
        self.body_pivot.y = abs(scamper) * 0.07
        self.leg_l.rotation_x = scamper * 34.0
        self.leg_r.rotation_x = -scamper * 34.0

        # Rapid mischievous wing flutter & tail flick
        flap = math.sin(time_s * 11.0 + self._phase) * 18.0
        self.wing_l.rotation_y = flap
        self.wing_r.rotation_y = -flap
        self.tail_pivot.rotation_y = math.sin(time_s * 6.5 + self._phase) * 22.0
        self.head_pivot.rotation_y = math.sin(time_s * 2.8 + self._phase) * 8.0

        if m.attack_swing_timer > 0.0:
            self.arm_l.rotation_x = -88.0
            self.arm_r.rotation_x = -88.0
        else:
            self.arm_l.rotation_x = -24.0 - scamper * 22.0
            self.arm_r.rotation_x = -24.0 + scamper * 22.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 200, 140) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 1.42, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.126 * ratio
            self.hp_fill.position = (ux - 0.063 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class CenserBearerVisual:
    """Hooded charcoal-and-crimson Forsaken Chapel Undead wielding a heavy chained brass censer flail."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.3 + monster.home_z * 2.2) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        robe_charcoal = (40, 36, 44)
        robe_dark = (26, 24, 30)
        crimson = (146, 24, 34)
        brass = (206, 162, 58)
        brass_dark = (148, 112, 42)
        iron_chain = (64, 62, 72)
        void_face = (8, 8, 12)
        eye_red = (252, 42, 46)
        ember_glow = (255, 118, 40)

        # Sturdy robe skirt & striding legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.48, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.48, 0.0))
        part((0.0, -0.24, 0.0), (0.21, 0.46, 0.23), robe_dark, par=self.leg_l)
        part((0.0, -0.24, 0.0), (0.21, 0.46, 0.23), robe_dark, par=self.leg_r)
        part((0.0, 0.44, 0.0), (0.64, 0.58, 0.44), robe_charcoal)
        part((0.0, 0.16, 0.0), (0.66, 0.10, 0.46), crimson)

        # Broad-shouldered cultist torso with crimson tabard & tarnished brass pauldrons
        part((0.0, 1.04, 0.0), (0.60, 0.66, 0.40), robe_charcoal)
        part((0.0, 1.02, 0.21), (0.22, 0.64, 0.05), crimson)
        part((0.0, 0.78, 0.0), (0.63, 0.12, 0.43), robe_dark)
        part((0.0, 0.78, 0.22), (0.16, 0.13, 0.05), brass)
        part((-0.34, 1.32, 0.0), (0.24, 0.16, 0.36), brass_dark)
        part((0.34, 1.32, 0.0), (0.24, 0.16, 0.36), brass_dark)

        # Heavy dark hood with void-black face & two glowing red eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.40, 0.02))
        part((0.0, 0.16, 0.04), (0.34, 0.34, 0.30), void_face, par=self.head_pivot)
        part((-0.09, 0.18, 0.20), (0.075, 0.055, 0.04), eye_red, par=self.head_pivot, emissive=True)
        part((0.09, 0.18, 0.20), (0.075, 0.055, 0.04), eye_red, par=self.head_pivot, emissive=True)
        part((0.0, 0.38, -0.02), (0.48, 0.14, 0.48), robe_charcoal, par=self.head_pivot)
        part((-0.22, 0.18, 0.0), (0.10, 0.42, 0.44), robe_charcoal, par=self.head_pivot)
        part((0.22, 0.18, 0.0), (0.10, 0.42, 0.44), robe_charcoal, par=self.head_pivot)
        part((0.0, 0.18, -0.22), (0.46, 0.42, 0.12), robe_dark, par=self.head_pivot)
        part((0.0, 0.34, 0.22), (0.48, 0.06, 0.05), crimson, par=self.head_pivot)

        # Left balancing arm (spaced cleanly clear of torso ±0.30 & brass pauldrons)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.425, 1.21, 0.0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_charcoal, par=self.arm_l)
        part((0.0, -0.44, 0.02), (0.22, 0.08, 0.24), brass, par=self.arm_l)
        part((0.0, -0.50, 0.04), (0.14, 0.12, 0.14), void_face, par=self.arm_l)

        # Right weapon arm wielding a CHAINED BRASS CENSER FLAIL
        self.arm_r = Entity(parent=self.body_pivot, position=(0.425, 1.21, 0.0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_charcoal, par=self.arm_r)
        part((0.0, -0.44, 0.02), (0.22, 0.08, 0.24), brass, par=self.arm_r)
        part((0.0, -0.50, 0.04), (0.14, 0.12, 0.14), void_face, par=self.arm_r)
        # Flail handle grip held forward
        part((0.0, -0.50, 0.24), (0.08, 0.08, 0.48), iron_chain, par=self.arm_r)
        part((0.0, -0.50, 0.46), (0.11, 0.11, 0.08), brass_dark, par=self.arm_r)

        # Swinging iron chain + heavy brass censer orb with glowing ember core
        self.censer_chain = Entity(parent=self.arm_r, position=(0.0, -0.50, 0.48))
        part((0.0, -0.10, 0.0), (0.05, 0.14, 0.05), iron_chain, par=self.censer_chain)
        part((0.0, -0.24, 0.0), (0.05, 0.14, 0.05), iron_chain, par=self.censer_chain, rot=(0, 45, 0))
        part((0.0, -0.38, 0.0), (0.05, 0.14, 0.05), iron_chain, par=self.censer_chain)
        # Heavy ornate brass censer head
        part((0.0, -0.54, 0.0), (0.24, 0.26, 0.24), brass, par=self.censer_chain)
        part((0.0, -0.42, 0.0), (0.16, 0.08, 0.16), brass_dark, par=self.censer_chain)
        part((0.0, -0.68, 0.0), (0.12, 0.09, 0.12), brass_dark, par=self.censer_chain)
        # Glowing ember slits inside the smoking censer
        part((0.0, -0.54, 0.0), (0.26, 0.10, 0.14), ember_glow, par=self.censer_chain, emissive=True)
        part((0.0, -0.54, 0.0), (0.14, 0.10, 0.26), ember_glow, par=self.censer_chain, emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.94, 0.03, 0.94),
            color=color.rgba32(12, 10, 18, 128),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(246, 224, 198), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            self.body_pivot.rotation_x = -90.0 * fall
            self.body_pivot.y = -0.10 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_x = 0.0
        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 6.8 + self._phase) * min(1.0, speed / 2.2)
        self.body_pivot.y = abs(stride) * 0.045
        self.leg_l.rotation_x = stride * 20.0
        self.leg_r.rotation_x = -stride * 20.0
        self.arm_l.rotation_x = -stride * 18.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.2 + self._phase) * 5.0

        # Heavy chained flail swing animation
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.38)) * math.pi)
            self.arm_r.rotation_x = -112.0 * p
            self.censer_chain.rotation_x = -68.0 * p
        else:
            self.arm_r.rotation_x = -18.0 + stride * 16.0
            self.censer_chain.rotation_x = math.sin(time_s * 4.2 + self._phase) * 18.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 2.18, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.14 * ratio
            self.hp_fill.position = (ux - 0.07 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.022, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class SootImpVisual:
    """Tiny jet-black Fiend with glowing cyan eyes, bat wings, curled horns, and a twitching forked tail."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.5 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        skin_black = (26, 24, 32)
        skin_deep = (16, 14, 20)
        skin_ash = (48, 44, 58)
        horn_slate = (62, 58, 74)
        wing_mem = (38, 32, 48)
        eye_cyan = (72, 238, 255)

        # Tiny nimble legs & hooves
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.11, 0.30, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.11, 0.30, 0.0))
        part((0.0, -0.13, 0.0), (0.11, 0.24, 0.12), skin_deep, par=self.leg_l)
        part((0.0, -0.26, 0.03), (0.12, 0.08, 0.16), horn_slate, par=self.leg_l)
        part((0.0, -0.13, 0.0), (0.11, 0.24, 0.12), skin_deep, par=self.leg_r)
        part((0.0, -0.26, 0.03), (0.12, 0.08, 0.16), horn_slate, par=self.leg_r)

        # Compact hunched jet-black imp torso
        part((0.0, 0.48, 0.02), (0.32, 0.34, 0.24), skin_black, rot=(12, 0, 0))
        part((0.0, 0.45, 0.13), (0.20, 0.22, 0.06), skin_ash, rot=(12, 0, 0))

        # Mischievous black imp head with pointed ears, curled horns & bright cyan eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.68, 0.06))
        part((0.0, 0.14, 0.0), (0.30, 0.26, 0.28), skin_black, par=self.head_pivot)
        part((0.0, 0.07, 0.15), (0.18, 0.09, 0.08), skin_deep, par=self.head_pivot)
        part((-0.08, 0.17, 0.15), (0.065, 0.055, 0.04), eye_cyan, par=self.head_pivot, emissive=True)
        part((0.08, 0.17, 0.15), (0.065, 0.055, 0.04), eye_cyan, par=self.head_pivot, emissive=True)
        # Pointed ears
        part((-0.20, 0.16, 0.0), (0.14, 0.07, 0.06), skin_ash, par=self.head_pivot, rot=(0, 0, 22))
        part((0.20, 0.16, 0.0), (0.14, 0.07, 0.06), skin_ash, par=self.head_pivot, rot=(0, 0, -22))
        # Curled slate horns
        part((-0.11, 0.32, -0.02), (0.07, 0.16, 0.07), horn_slate, par=self.head_pivot, rot=(-16, 0, 22))
        part((-0.16, 0.42, -0.06), (0.05, 0.12, 0.05), horn_slate, par=self.head_pivot, rot=(-28, 0, 34))
        part((0.11, 0.32, -0.02), (0.07, 0.16, 0.07), horn_slate, par=self.head_pivot, rot=(-16, 0, -22))
        part((0.16, 0.42, -0.06), (0.05, 0.12, 0.05), horn_slate, par=self.head_pivot, rot=(-28, 0, -34))

        # Small clawed arms
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.21, 0.58, 0.04))
        self.arm_r = Entity(parent=self.body_pivot, position=(0.21, 0.58, 0.04))
        part((0.0, -0.14, 0.04), (0.09, 0.26, 0.10), skin_black, par=self.arm_l)
        part((0.0, -0.27, 0.06), (0.09, 0.08, 0.10), horn_slate, par=self.arm_l)
        part((0.0, -0.14, 0.04), (0.09, 0.26, 0.10), skin_black, par=self.arm_r)
        part((0.0, -0.27, 0.06), (0.09, 0.08, 0.10), horn_slate, par=self.arm_r)

        # Pair of angled bat wings
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.10, 0.56, -0.12))
        self.wing_r = Entity(parent=self.body_pivot, position=(0.10, 0.56, -0.12))
        part((-0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_l, rot=(0, 24, 18))
        part((-0.18, 0.18, -0.08), (0.28, 0.04, 0.05), horn_slate, par=self.wing_l, rot=(0, 24, 24))
        part((0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_r, rot=(0, -24, -18))
        part((0.18, 0.18, -0.08), (0.28, 0.04, 0.05), horn_slate, par=self.wing_r, rot=(0, -24, -24))

        # Twitching spade-tip tail
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.34, -0.12))
        part((0.0, -0.04, -0.14), (0.06, 0.06, 0.28), skin_deep, par=self.tail_pivot, rot=(-16, 0, 0))
        part((0.0, 0.04, -0.30), (0.05, 0.05, 0.18), skin_black, par=self.tail_pivot, rot=(28, 0, 0))
        part((0.0, 0.08, -0.40), (0.12, 0.04, 0.12), horn_slate, par=self.tail_pivot, rot=(24, 45, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.56, 0.03, 0.56),
            color=color.rgba32(10, 10, 16, 128),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.132, 0.014), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(204, 236, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            fall = min(1.0, m.death_timer / 0.35)
            self.body_pivot.rotation_x = -90.0 * fall
            self.body_pivot.y = -0.06 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_x = 0.0
        speed = math.hypot(m.vx, m.vz)
        darting = bool(getattr(m, "is_darting_away", False))
        scamper = math.sin(time_s * (15.0 if darting else 13.0) + self._phase) * min(1.0, speed / 1.8)
        self.body_pivot.y = abs(scamper) * (0.09 if darting else 0.07)
        self.leg_l.rotation_x = scamper * 36.0
        self.leg_r.rotation_x = -scamper * 36.0

        flap_spd = 17.0 if darting else 11.5
        flap = math.sin(time_s * flap_spd + self._phase) * (24.0 if darting else 18.0)
        self.wing_l.rotation_y = flap
        self.wing_r.rotation_y = -flap
        self.tail_pivot.rotation_y = math.sin(time_s * 8.5 + self._phase) * 26.0
        self.head_pivot.rotation_y = math.sin(time_s * 3.4 + self._phase) * 10.0

        if m.attack_swing_timer > 0.0:
            self.arm_l.rotation_x = -94.0
            self.arm_r.rotation_x = -94.0
        else:
            self.arm_l.rotation_x = -26.0 - scamper * 24.0
            self.arm_r.rotation_x = -26.0 + scamper * 24.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(180, 232, 255) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 1.42, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.126 * ratio
            self.hp_fill.position = (ux - 0.063 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class SeerVisual:
    """Floating bulbous, veiny eldritch eyeball Fiend with a glowing golden iris and trailing optical tendrils."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.orb_pivot = Entity(parent=self.root, position=(0.0, 1.42, 0.0))
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "sphere"):
            ent = Entity(
                parent=par or self.orb_pivot,
                model=model,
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

        sclera = (238, 228, 210)
        vein_red = (176, 36, 52)
        vein_purple = (118, 30, 68)
        flesh_rim = (146, 48, 64)
        iris_gold = (248, 198, 36)
        iris_core = (255, 236, 98)
        pupil_black = (10, 8, 14)
        glint_white = (255, 255, 248)

        # True bulbous spherical eyeball body (single sphere draw call!)
        part((0.0, 0.0, 0.0), (0.98, 0.94, 1.02), sclera, model="sphere")

        # Organic crimson & violet veins hugging the curved sides, crown, and back of the eyeball
        part((0.38, 0.12, -0.06), (0.28, 0.10, 0.62), vein_red, rot=(16, 12, 0), model="sphere")
        part((0.36, -0.18, 0.04), (0.26, 0.08, 0.50), vein_purple, rot=(-22, 10, 0), model="sphere")
        part((-0.38, 0.14, -0.04), (0.28, 0.10, 0.60), vein_red, rot=(-16, -12, 0), model="sphere")
        part((-0.36, -0.16, 0.06), (0.26, 0.08, 0.50), vein_purple, rot=(20, -10, 0), model="sphere")
        part((0.10, 0.38, -0.08), (0.10, 0.24, 0.58), vein_red, rot=(0, 18, 0), model="sphere")
        part((-0.14, 0.37, 0.02), (0.09, 0.24, 0.46), vein_purple, rot=(0, -24, 0), model="sphere")
        part((0.0, 0.06, -0.40), (0.56, 0.10, 0.26), vein_red, rot=(0, 0, 22), model="sphere")
        part((0.0, -0.14, -0.38), (0.48, 0.09, 0.24), vein_purple, rot=(0, 0, -26), model="sphere")

        # Front bulging fleshy rim, glowing golden spherical iris, vertical slit pupil & specular glint
        part((0.0, 0.0, 0.34), (0.56, 0.56, 0.38), flesh_rim, model="sphere")
        self.iris_ent = part((0.0, 0.0, 0.38), (0.48, 0.48, 0.34), iris_gold, emissive=True, model="sphere")
        part((0.0, 0.0, 0.42), (0.34, 0.36, 0.28), iris_core, emissive=True, model="sphere")
        part((0.0, 0.0, 0.48), (0.09, 0.28, 0.18), pupil_black, model="sphere")
        part((0.09, 0.10, 0.53), (0.07, 0.07, 0.07), glint_white, emissive=True, model="sphere")

        # Trailing veiny optical nerve tendrils hanging underneath
        self.tendrils: list[Entity] = []
        tendril_specs = [
            (0.0, -0.42, -0.04, 0.13, 0.62, flesh_rim),
            (-0.18, -0.40, -0.12, 0.09, 0.48, vein_red),
            (0.18, -0.40, -0.10, 0.09, 0.46, vein_red),
            (-0.13, -0.38, 0.12, 0.08, 0.38, vein_purple),
            (0.14, -0.38, 0.10, 0.08, 0.40, vein_purple),
        ]
        for tx, ty, tz, tw, th, trgb in tendril_specs:
            piv = Entity(parent=self.orb_pivot, position=(tx, ty, tz))
            part((0.0, -th * 0.5, 0.0), (tw, th, tw), trgb, par=piv, model="sphere")
            self.tendrils.append(piv)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(12, 8, 18, 118),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.142, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(255, 238, 178), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            fall = min(1.0, m.death_timer / 0.45)
            self.orb_pivot.y = 1.42 * (1.0 - fall) + 0.36 * fall
            self.orb_pivot.rotation_x = 75.0 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Eerie hovering bob & cast flare
        bob = math.sin(time_s * 2.4 + self._phase) * 0.14
        cast_lift = 0.18 if m.attack_swing_timer > 0.0 else 0.0
        self.orb_pivot.y = 1.42 + bob + cast_lift
        self.orb_pivot.rotation_x = math.sin(time_s * 1.5 + self._phase) * 7.0
        self.orb_pivot.rotation_z = math.cos(time_s * 1.3 + self._phase) * 6.0

        for idx, piv in enumerate(self.tendrils):
            piv.rotation_x = math.sin(time_s * 3.6 + self._phase + idx * 1.1) * 18.0
            piv.rotation_z = math.cos(time_s * 3.1 + self._phase + idx * 0.9) * 14.0

        self.iris_ent.color = color.rgb32(255, 250, 148) if m.attack_swing_timer > 0.0 else color.rgb32(248, 198, 36)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 168, 160) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 2.35, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.136 * ratio
            self.hp_fill.position = (ux - 0.068 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.022, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class OverseerVisual:
    """Floating triad of 3 smaller eldritch eyeballs sharing one HP pool; eyes die & grow at 2/3 and 1/3 HP."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.cluster_pivot = Entity(parent=self.root, position=(0.0, 1.38, 0.0))
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.1) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        def part(pos, scale, rgb, par, rot=(0, 0, 0), emissive: bool = False, model: str = "sphere"):
            ent = Entity(
                parent=par,
                model=model,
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

        sclera = (226, 224, 240)
        vein_indigo = (104, 42, 138)
        vein_crimson = (168, 38, 68)
        flesh_rim = (128, 48, 92)
        iris_cyan = (88, 224, 255)
        iris_core = (196, 248, 255)
        pupil_black = (10, 10, 16)
        glint_white = (255, 255, 255)

        # Build 3 smaller spherical eldritch eyeballs (each ~0.56u vs Seer's ~0.98u) in a tight triad
        self.eye_pivots: list[Entity] = []
        self._base_offsets: tuple[tuple[float, float, float], ...] = (
            (0.0, 0.24, 0.14),     # Top-front eye (last survivor!)
            (-0.44, -0.14, -0.10), # Lower-left eye (dies at <= 1/3 HP)
            (0.44, -0.14, -0.10),  # Lower-right eye (dies at <= 2/3 HP)
        )
        for ox, oy, oz in self._base_offsets:
            ep = Entity(parent=self.cluster_pivot, position=(ox, oy, oz))
            part((0.0, 0.0, 0.0), (0.56, 0.54, 0.58), sclera, par=ep)
            # Subtle organic veins hugging the smaller eyeball
            part((0.22, 0.06, -0.04), (0.16, 0.06, 0.34), vein_indigo, par=ep, rot=(14, 12, 0))
            part((-0.22, -0.06, -0.04), (0.16, 0.06, 0.34), vein_crimson, par=ep, rot=(-16, -12, 0))
            part((0.0, 0.22, -0.04), (0.06, 0.14, 0.32), vein_indigo, par=ep, rot=(0, 16, 0))
            # Glowing electric-cyan iris (turns bright yellow when down to 1 eye!) + vertical slit pupil + gleam
            part((0.0, 0.0, 0.20), (0.32, 0.32, 0.22), flesh_rim, par=ep)
            iris_o = part((0.0, 0.0, 0.22), (0.27, 0.27, 0.20), iris_cyan, par=ep, emissive=True)
            iris_i = part((0.0, 0.0, 0.24), (0.18, 0.20, 0.16), iris_core, par=ep, emissive=True)
            self._iris_ents.append((iris_o, iris_i))
            part((0.0, 0.0, 0.28), (0.055, 0.17, 0.10), pupil_black, par=ep)
            part((0.05, 0.06, 0.31), (0.04, 0.04, 0.04), glint_white, par=ep, emissive=True)
            # Pair of short trailing tendrils under each eye
            part((-0.08, -0.34, -0.02), (0.055, 0.24, 0.055), vein_indigo, par=ep)
            part((0.08, -0.32, -0.02), (0.05, 0.20, 0.05), vein_crimson, par=ep)
            self.eye_pivots.append(ep)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.05, 0.03, 1.05),
            color=color.rgba32(10, 12, 22, 118),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(198, 242, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            self.cluster_pivot.y = 1.38 * (1.0 - fall) + 0.25 * fall
            for ep in self.eye_pivots:
                _set_enabled(ep, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Dynamic triad state: eyes die at 1/3 and 2/3 HP lost and remaining eyes grow larger!
        n_eyes = int(getattr(m, "active_eye_count", 3))
        eye_sc = float(getattr(m, "eye_scale", 1.0))
        self.cluster_pivot.y = 1.38 + math.sin(time_s * 2.2 + self._phase) * 0.12

        for idx, ep in enumerate(self.eye_pivots):
            alive_eye = idx < n_eyes
            _set_enabled(ep, alive_eye)
            if not alive_eye:
                continue
            ep.scale = (eye_sc, eye_sc, eye_sc)
            bob = math.sin(time_s * 3.1 + self._phase + idx * 2.1) * 0.09
            if n_eyes == 1:
                ep.position = (0.0, bob, 0.0)
            elif n_eyes == 2:
                sgn = -1.0 if idx == 0 else 1.0
                ep.position = (sgn * 0.56, bob, math.cos(time_s * 2.4 + idx * math.pi) * 0.12)
            else:
                bx, by, bz = self._base_offsets[idx]
                ep.position = (
                    bx + math.sin(time_s * 2.1 + idx * 2.1) * 0.08,
                    by + bob,
                    bz + math.cos(time_s * 2.0 + idx * 2.1) * 0.08,
                )
            ep.rotation_x = math.sin(time_s * 1.8 + idx) * 6.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing or n_eyes != self._last_eye_count:
            self._was_flashing = flashing
            self._last_eye_count = n_eyes
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(255, 160, 168)
                elif n_eyes == 2:
                    # Light red / bloodshot flush when 2 eyes remain
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.15 + 32)), int(rgb[1] * 0.66), int(rgb[2] * 0.66))
                elif n_eyes == 1:
                    # Deep crimson red tint when only 1 giant eye remains
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.08 + 26)), int(rgb[1] * 0.34), int(rgb[2] * 0.34))
                else:
                    ent.color = color.rgb32(*rgb)
            # Final surviving eye's iris turns bright glowing yellow!
            for iris_o, iris_i in self._iris_ents:
                if n_eyes == 1:
                    iris_o.color = color.rgb32(255, 222, 36)
                    iris_i.color = color.rgb32(255, 250, 152)
                else:
                    iris_o.color = color.rgb32(88, 224, 255)
                    iris_i.color = color.rgb32(196, 248, 255)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 2.25, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.14 * ratio
            self.hp_fill.position = (ux - 0.07 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.022, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class OzoneVisual:
    """Small squat yellow-and-brown flan-like pudding Humanoid with melted eyes and a scooping mouth."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.3 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            ent = Entity(
                parent=par or self.body_pivot,
                model=model,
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

        custard = (232, 198, 56)
        custard_mid = (218, 178, 46)
        top_toasted = (190, 136, 44)      # slightly browner toasted top (lighter than bottom caramel)
        caramel_bottom = (64, 28, 12)     # even deeper dark brown caramel dragging along the floor
        caramel_rim = (84, 38, 16)
        mouth_void = (52, 24, 12)
        eye_orange = (228, 104, 24)
        eye_glow = (255, 178, 68)

        # Deep dark brown caramel pad on the very BOTTOM (no legs — slides across the floor on this!)
        part((0.0, 0.035, 0.0), (1.10, 0.07, 1.06), caramel_bottom)
        part((0.0, 0.08, 0.0), (1.02, 0.05, 0.98), caramel_rim)

        # Squat blocky trapezoid wedge tapering smoothly upward from wide base to slightly browner flat top
        part((0.0, 0.20, 0.0), (0.98, 0.22, 0.94), custard)
        part((0.0, 0.40, 0.0), (0.90, 0.20, 0.86), custard_mid)
        part((0.0, 0.56, 0.0), (0.82, 0.14, 0.78), custard)
        # Slightly browner flat toasted-custard top cap
        part((0.0, 0.65, 0.0), (0.76, 0.07, 0.72), top_toasted)

        # Oversized chunky melted orange eyes with warm glowing amber centers
        part((-0.19, 0.43, 0.46), (0.24, 0.22, 0.08), eye_orange, rot=(0, 0, -8))
        part((-0.17, 0.44, 0.51), (0.10, 0.10, 0.04), eye_glow, emissive=True)
        part((-0.24, 0.30, 0.47), (0.09, 0.09, 0.06), eye_orange)

        part((0.19, 0.45, 0.46), (0.24, 0.22, 0.08), eye_orange, rot=(0, 0, 10))
        part((0.17, 0.46, 0.51), (0.10, 0.10, 0.04), eye_glow, emissive=True)
        part((0.23, 0.32, 0.47), (0.09, 0.08, 0.06), eye_orange)

        # Single continuous zig-zag mouth line across the lower front face
        self.scoop_lip = Entity(parent=self.body_pivot, position=(0.0, 0.21, 0.48))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), mouth_void, par=self.scoop_lip, rot=(0, 0, z_rot))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.94, 0.03, 0.94),
            color=color.rgba32(18, 12, 8, 124),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(255, 232, 148), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            splat = min(1.0, m.death_timer / 0.40)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Exaggerated gelatinous flan undulation (strong squash/stretch + counter-phase wobble & jelly tilt!)
        wobble = math.sin(time_s * 5.8 + self._phase)
        wobble_z = math.cos(time_s * 5.2 + self._phase)
        stretch_x = 1.0 + 0.16 * wobble
        squash_y = 1.0 - 0.14 * wobble
        stretch_z = 1.0 + 0.13 * wobble_z
        self.body_pivot.scale = (stretch_x, squash_y, stretch_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.8 + self._phase) * 5.5

        # Scooping upward attack motion with makeshift mouth
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.12 + 0.14 * p
            self.body_pivot.rotation_x = -14.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.12
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(255, 145, 118)
                elif enraged:
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.25 + 65)), int(rgb[1] * 0.62), int(rgb[2] * 0.55))
                else:
                    ent.color = color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 1.15, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.13 * ratio
            self.hp_fill.position = (ux - 0.065 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]" + (" (ENRAGED)" if enraged else "")
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class InkBlotVisual:
    """Jet-black squat wedge Ooze with stark white melted eyes and exaggerated gelatinous undulation."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.7 + monster.home_z * 1.5) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            ent = Entity(
                parent=par or self.body_pivot,
                model=model,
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

        ink_base = (8, 8, 12)
        ink_deep = (14, 14, 20)
        ink_mid = (22, 22, 30)
        ink_sheen = (34, 34, 46)
        eye_white = (248, 250, 255)
        eye_drip = (212, 218, 228)

        # Ultra-dark glossy ink puddle base (slides across the deck)
        part((0.0, 0.035, 0.0), (1.10, 0.07, 1.06), ink_base)
        part((0.0, 0.08, 0.0), (1.02, 0.05, 0.98), ink_deep)

        # Squat blocky jet-black trapezoid wedge tapering upward
        part((0.0, 0.20, 0.0), (0.98, 0.22, 0.94), ink_deep)
        part((0.0, 0.40, 0.0), (0.90, 0.20, 0.86), ink_mid)
        part((0.0, 0.56, 0.0), (0.82, 0.14, 0.78), ink_deep)
        part((0.0, 0.65, 0.0), (0.76, 0.07, 0.72), ink_sheen)

        # Smaller stark glowing white melted eyes
        part((-0.17, 0.44, 0.46), (0.14, 0.13, 0.07), eye_white, rot=(0, 0, -8), emissive=True)
        part((-0.20, 0.35, 0.47), (0.055, 0.055, 0.05), eye_drip, emissive=True)

        part((0.17, 0.45, 0.46), (0.14, 0.13, 0.07), eye_white, rot=(0, 0, 10), emissive=True)
        part((0.20, 0.36, 0.47), (0.055, 0.05, 0.05), eye_drip, emissive=True)

        # Single continuous zig-zag mouth line across the lower front face (pale silver-white so it reads on jet-black!)
        self.scoop_lip = Entity(parent=self.body_pivot, position=(0.0, 0.21, 0.48))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), eye_drip, par=self.scoop_lip, rot=(0, 0, z_rot), emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.94, 0.03, 0.94),
            color=color.rgba32(6, 6, 10, 140),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(228, 232, 244), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            splat = min(1.0, m.death_timer / 0.40)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Exaggerated gelatinous undulation
        wobble = math.sin(time_s * 5.8 + self._phase)
        wobble_z = math.cos(time_s * 5.2 + self._phase)
        self.body_pivot.scale = (1.0 + 0.16 * wobble, 1.0 - 0.14 * wobble, 1.0 + 0.13 * wobble_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.8 + self._phase) * 5.5

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.20 + 0.14 * p
            self.body_pivot.rotation_x = -14.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.20
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(210, 218, 240)
                elif enraged:
                    ent.color = color.rgb32(min(255, rgb[0] + 95), rgb[1], rgb[2])
                else:
                    ent.color = color.rgb32(*rgb)

        ui_pos = _world_to_ui(Vec3(m.x, m.y + 1.15, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.13 * ratio
            self.hp_fill.position = (ux - 0.065 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]" + (" (ENRAGED)" if enraged else "")
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            _set_enabled(self.hp_bg, True)
            _set_enabled(self.hp_fill, True)
            _set_enabled(self.label_text, True)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class SaraVisual:
    """Small black-and-brown mottled tortoiseshell cat (Sara) residing in The Pinecrest Inn."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.3) % 6.28

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        coat_black = (20, 18, 20)
        coat_espresso = (72, 44, 24)      # rich dark espresso-brown brindle
        coat_russet = (132, 72, 30)       # deep burnt-orange / dark amber tortoiseshell
        coat_tawny = (176, 122, 68)       # soft warm tawny-tan (brow tufts & chin ruff)
        eye_sage = (178, 210, 150)        # real-life Sara's pale sage-green eyes
        pupil_dark = (12, 14, 12)
        nose_dark = (34, 30, 32)          # dark charcoal nose

        # Sleek tortoiseshell body: deep charcoal-black base with rich dark espresso & burnt-orange brindle
        part((0.0, 0.25, 0.0), (0.24, 0.22, 0.50), coat_black)
        part((-0.09, 0.29, 0.06), (0.12, 0.14, 0.26), coat_espresso)
        part((0.09, 0.28, -0.06), (0.12, 0.16, 0.24), coat_russet)
        part((0.0, 0.34, -0.08), (0.18, 0.08, 0.24), coat_espresso)
        part((-0.06, 0.33, 0.12), (0.10, 0.09, 0.14), coat_russet)
        # Warm tawny-tan chest ruff just under her chin
        part((0.0, 0.23, 0.24), (0.15, 0.11, 0.08), coat_tawny)

        # Four sleek dark paws with subtle dark-brown mottling
        self.leg_fl = Entity(parent=self.body_pivot, position=(-0.08, 0.16, 0.18))
        self.leg_fr = Entity(parent=self.body_pivot, position=(0.08, 0.16, 0.18))
        self.leg_bl = Entity(parent=self.body_pivot, position=(-0.08, 0.16, -0.18))
        self.leg_br = Entity(parent=self.body_pivot, position=(0.08, 0.16, -0.18))
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.07), coat_black, par=self.leg_fl)
        part((0.0, -0.15, 0.01), (0.075, 0.04, 0.085), coat_espresso, par=self.leg_fl)
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.07), coat_black, par=self.leg_fr)
        part((0.0, -0.15, 0.01), (0.075, 0.04, 0.085), coat_russet, par=self.leg_fr)
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.08), coat_black, par=self.leg_bl)
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.08), coat_espresso, par=self.leg_br)

        # Tortoiseshell head: dark black face/nose, tawny brow tufts, dark russet cheeks & pale sage-green eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.35, 0.26))
        part((0.0, 0.06, 0.04), (0.23, 0.21, 0.22), coat_black, par=self.head_pivot)
        # Signature tawny brow patches above her eyes + dark russet cheek mottling
        part((-0.06, 0.13, 0.13), (0.07, 0.05, 0.05), coat_tawny, par=self.head_pivot)
        part((0.06, 0.13, 0.13), (0.07, 0.05, 0.05), coat_tawny, par=self.head_pivot)
        part((0.09, 0.04, 0.08), (0.08, 0.10, 0.12), coat_russet, par=self.head_pivot)
        part((-0.09, 0.04, 0.08), (0.08, 0.10, 0.12), coat_espresso, par=self.head_pivot)
        # Dark charcoal muzzle & nose
        part((0.0, 0.01, 0.15), (0.11, 0.07, 0.07), coat_black, par=self.head_pivot)
        part((0.0, 0.03, 0.19), (0.045, 0.03, 0.03), nose_dark, par=self.head_pivot)
        # Pale sage-green eyes with crisp vertical black slit pupils
        part((-0.06, 0.08, 0.15), (0.06, 0.05, 0.03), eye_sage, par=self.head_pivot, emissive=True)
        part((0.06, 0.08, 0.15), (0.06, 0.05, 0.03), eye_sage, par=self.head_pivot, emissive=True)
        part((-0.06, 0.08, 0.17), (0.018, 0.045, 0.02), pupil_dark, par=self.head_pivot)
        part((0.06, 0.08, 0.17), (0.018, 0.045, 0.02), pupil_dark, par=self.head_pivot)
        # Tall sleek dark charcoal-black pointed ears
        part((-0.08, 0.21, 0.02), (0.07, 0.12, 0.05), coat_black, par=self.head_pivot, rot=(0, 0, 14))
        part((0.08, 0.21, 0.02), (0.07, 0.12, 0.05), coat_black, par=self.head_pivot, rot=(0, 0, -14))

        # Long dark charcoal-black tail with subtle dark espresso-brown brindle flecks
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.30, -0.25))
        part((0.0, 0.10, -0.06), (0.06, 0.24, 0.06), coat_black, par=self.tail_pivot, rot=(-28, 0, 0))
        part((0.0, 0.27, -0.14), (0.055, 0.20, 0.055), coat_espresso, par=self.tail_pivot, rot=(-10, 0, 0))
        part((0.0, 0.40, -0.13), (0.05, 0.14, 0.05), coat_black, par=self.tail_pivot, rot=(18, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.44, 0.02, 0.62),
            color=color.rgba32(14, 10, 12, 95),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.02, monster.z),
        )

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.02, m.z)

        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.02 + math.sin(time_s * 2.2 + self._phase) * 0.006
        self.leg_fl.rotation_x = stride * 26.0
        self.leg_br.rotation_x = stride * 26.0
        self.leg_fr.rotation_x = -stride * 26.0
        self.leg_bl.rotation_x = -stride * 26.0
        self.tail_pivot.rotation_z = math.sin(time_s * 2.8 + self._phase) * 18.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.3 + self._phase) * 9.0


class QuicksilverVisual:
    """Gleaming liquid-chrome/mercury Ooze extending the squat gelatinous silhouette with specular
    metallic highlights, orbiting mercury beads, glowing cyan melted eyes, and 50% split scaling.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.3 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            ent = Entity(
                parent=par or self.body_pivot,
                model=model,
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

        chrome_base = (124, 136, 152)
        chrome_mid = (188, 200, 214)
        chrome_bright = (224, 234, 246)
        chrome_spec = (248, 252, 255)
        eye_cyan = (68, 236, 255)
        eye_drip = (168, 248, 255)
        mouth_steel = (52, 62, 76)

        # Wide gleaming liquid-mercury puddle base
        part((0.0, 0.035, 0.0), (1.16, 0.07, 1.12), chrome_base)
        part((0.0, 0.085, 0.0), (1.06, 0.055, 1.02), chrome_mid)

        # Squat layered chrome dome tapering upward with specular sheen bands
        part((0.0, 0.21, 0.0), (1.02, 0.22, 0.98), chrome_mid)
        part((0.0, 0.41, 0.0), (0.94, 0.20, 0.90), chrome_bright)
        part((0.0, 0.58, 0.0), (0.84, 0.14, 0.80), chrome_mid)
        part((0.0, 0.68, 0.0), (0.74, 0.08, 0.70), chrome_spec, emissive=True)
        # Bright specular mirror streaks across the dome
        part((-0.26, 0.48, 0.36), (0.20, 0.18, 0.14), chrome_spec, rot=(0, 12, 0), emissive=True)
        part((0.28, 0.34, -0.30), (0.18, 0.14, 0.14), chrome_spec, rot=(0, -16, 0), emissive=True)

        # 4 orbiting liquid mercury droplets around the puddle rim
        self._droplets: list[Entity] = []
        for idx in range(4):
            ang = idx * (math.tau / 4.0) + 0.4
            dr = part(
                (math.cos(ang) * 0.66, 0.14 + (idx % 2) * 0.10, math.sin(ang) * 0.66),
                (0.14, 0.12, 0.14),
                chrome_bright,
                model="sphere",
            )
            self._droplets.append(dr)

        # Glowing electric-cyan melted eyes
        part((-0.18, 0.46, 0.48), (0.15, 0.13, 0.07), eye_cyan, rot=(0, 0, -8), emissive=True)
        part((-0.21, 0.37, 0.49), (0.055, 0.055, 0.05), eye_drip, emissive=True)
        part((0.18, 0.47, 0.48), (0.15, 0.13, 0.07), eye_cyan, rot=(0, 0, 10), emissive=True)
        part((0.21, 0.38, 0.49), (0.055, 0.05, 0.05), eye_drip, emissive=True)

        # Continuous zig-zag mouth line in dark polished steel
        self.scoop_lip = Entity(parent=self.body_pivot, position=(0.0, 0.22, 0.50))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), mouth_steel, par=self.scoop_lip, rot=(0, 0, z_rot))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.00, 0.03, 1.00),
            color=color.rgba32(36, 46, 62, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(228, 244, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
        b_sc = float(getattr(m, "body_scale", 1.0))
        self.shadow.position = (m.x, m.y + 0.03, m.z)
        self.shadow.scale = (1.00 * b_sc, 0.03, 1.00 * b_sc)

        if not m.alive:
            splat = min(1.0, m.death_timer / 0.40)
            self.body_pivot.scale = (b_sc * (1.0 + 0.45 * splat), b_sc * max(0.18, 1.0 - 0.80 * splat), b_sc * (1.0 + 0.45 * splat))
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Quick liquid-mercury shimmer undulation
        wobble = math.sin(time_s * 6.8 + self._phase)
        wobble_z = math.cos(time_s * 6.2 + self._phase)
        self.body_pivot.scale = (b_sc * (1.0 + 0.15 * wobble), b_sc * (1.0 - 0.13 * wobble), b_sc * (1.0 + 0.13 * wobble_z))
        self.body_pivot.rotation_z = math.sin(time_s * 4.5 + self._phase) * 5.0

        for idx, dr in enumerate(self._droplets):
            ang = idx * (math.tau / 4.0) + time_s * 1.45 + self._phase
            dr.position = (math.cos(ang) * 0.66, 0.14 + 0.08 * math.sin(time_s * 4.0 + idx * 1.4), math.sin(ang) * 0.66)

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.22 + 0.14 * p
            self.body_pivot.rotation_x = -14.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.22
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(255, 255, 255)
                elif enraged:
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.18 + 30)), int(rgb[1] * 0.72), int(rgb[2] * 0.72))
                else:
                    ent.color = color.rgb32(*rgb)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 1.18 * b_sc, m.z))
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


class CosmicTearVisual:
    """Larger translucent midnight-indigo Ooze representing a living tear in the fabric of space:
    suspended glowing stars, pink/cyan nebula specks, a miniature orbiting ringed planet inside,
    and jagged starlight rift seams around its undulating silhouette.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.5) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgba, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            if len(rgba) == 3:
                col = color.rgb32(*rgba)
                rgba_t = (rgba[0], rgba[1], rgba[2], 255)
            else:
                col = color.rgba32(*rgba)
                rgba_t = rgba
            ent = Entity(
                parent=par or self.body_pivot,
                model=model,
                position=pos,
                scale=scale,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((ent, rgba_t))
            return ent

        # Larger (~1.22x) translucent deep-space membrane layers
        void_base = (12, 8, 28, 224)
        neb_outer = (22, 12, 52, 182)
        neb_mid = (36, 18, 78, 168)
        neb_crown = (54, 24, 108, 158)
        rift_glow = (188, 124, 255)
        star_white = (252, 250, 255)
        neb_pink = (255, 118, 214)
        neb_cyan = (96, 232, 255)

        part((0.0, 0.045, 0.0), (1.36, 0.09, 1.32), void_base)
        part((0.0, 0.24, 0.0), (1.24, 0.30, 1.20), neb_outer)
        part((0.0, 0.50, 0.0), (1.12, 0.26, 1.08), neb_mid)
        part((0.0, 0.72, 0.0), (0.98, 0.18, 0.94), neb_crown)
        part((0.0, 0.85, 0.0), (0.86, 0.08, 0.82), (82, 42, 148, 164))

        # Tiny glowing star sparkles drifting just outside the translucent cosmic membrane
        for sx, sy, sz, s_col, s_sz in (
            (-0.68, 0.44, 0.16, star_white, 0.055),
            (-0.60, 0.62, -0.18, neb_cyan, 0.045),
            (0.66, 0.50, -0.12, star_white, 0.055),
            (0.58, 0.34, 0.24, neb_pink, 0.045),
            (0.06, 0.96, -0.16, star_white, 0.052),
            (-0.14, 0.92, 0.12, neb_cyan, 0.042),
        ):
            part((sx, sy, sz), (s_sz, s_sz, s_sz), s_col, rot=(35, 45, 20), emissive=True)

        # Miniature golden-yellow ringed planet with a circular copper-amber ring floating inside the core!
        self._planet_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.46, 0.0))
        part((0.0, 0.0, 0.0), (0.28, 0.28, 0.28), (255, 218, 54), par=self._planet_pivot, model="sphere", emissive=True)
        ring_tilt = Entity(parent=self._planet_pivot, rotation=(24, 0, 18))
        ring_col = (236, 118, 48)
        n_ring = 10
        ring_r = 0.27
        for ri in range(n_ring):
            ang = ri * (math.tau / n_ring)
            part(
                (math.cos(ang) * ring_r, 0.0, math.sin(ang) * ring_r),
                (0.065, 0.024, 0.19),
                ring_col,
                par=ring_tilt,
                rot=(0.0, -math.degrees(ang), 0.0),
                emissive=True,
            )

        # 10 tiny glowing suspended stars & pink/cyan nebula specks drifting inside
        self._stars: list[tuple[Entity, float, float, float]] = []
        star_pal = (star_white, neb_pink, neb_cyan, star_white, rift_glow)
        for i in range(10):
            ang = i * (math.tau / 10.0) + 0.2
            rad = 0.26 + (i % 3) * 0.12
            sy = 0.22 + (i % 5) * 0.13
            sc = 0.055 if i % 2 == 0 else 0.042
            st = part(
                (math.cos(ang) * rad, sy, math.sin(ang) * rad),
                (sc, sc, sc),
                star_pal[i % len(star_pal)],
                rot=(20 * i, 35 * i, 15 * i),
                emissive=True,
            )
            self._stars.append((st, ang, rad, sy))

        # Bright star-white melted eyes with violet nebula drips
        part((-0.22, 0.56, 0.58), (0.17, 0.15, 0.08), star_white, rot=(0, 0, -9), emissive=True)
        part((-0.26, 0.45, 0.59), (0.065, 0.065, 0.05), neb_cyan, emissive=True)
        part((0.22, 0.57, 0.58), (0.17, 0.15, 0.08), star_white, rot=(0, 0, 11), emissive=True)
        part((0.26, 0.46, 0.59), (0.065, 0.06, 0.05), neb_pink, emissive=True)

        # Glowing violet-pink zig-zag mouth line across the front
        self.scoop_lip = Entity(parent=self.body_pivot, position=(0.0, 0.27, 0.60))
        for zi, zx in enumerate((-0.26, -0.156, -0.052, 0.052, 0.156, 0.26)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.135, 0.036, 0.04), rift_glow, par=self.scoop_lip, rot=(0, 0, z_rot), emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.22, 0.03, 1.22),
            color=color.rgba32(18, 10, 36, 150),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(232, 206, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            splat = min(1.0, m.death_timer / 0.42)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        wobble = math.sin(time_s * 4.6 + self._phase)
        wobble_z = math.cos(time_s * 4.2 + self._phase)
        self.body_pivot.scale = (1.0 + 0.13 * wobble, 1.0 - 0.11 * wobble, 1.0 + 0.12 * wobble_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.0 + self._phase) * 4.5
        self._planet_pivot.rotation_y = time_s * 48.0
        self._planet_pivot.y = 0.46 + math.sin(time_s * 2.4 + self._phase) * 0.05

        for idx, (st, base_ang, rad, sy) in enumerate(self._stars):
            ang = base_ang + time_s * (0.45 if idx % 2 == 0 else -0.35)
            st.position = (math.cos(ang) * rad, sy + 0.03 * math.sin(time_s * 3.1 + idx), math.sin(ang) * rad)

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.27 + 0.15 * p
            self.body_pivot.rotation_x = -12.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.27
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgba in self._parts:
                if flashing:
                    ent.color = color.rgba32(236, 206, 255, rgba[3])
                elif enraged:
                    ent.color = color.rgba32(min(255, rgba[0] + 75), max(0, rgba[1] - 6), rgba[2], rgba[3])
                else:
                    ent.color = color.rgba32(*rgba)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 1.42, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.14 * ratio
                self.hp_fill.scale = (max(0.0001, fw), 0.010)
                self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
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


class TesseractVisual:
    """Floating 4D hypercube anomaly: nested counter-rotating geometric wireframe cube frame,
    translucent glowing starlight core, and blinking retro red/green/amber/cyan LED nodes.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.outer_pivot = Entity(parent=self.root, position=(0.0, 1.45, 0.0))
        self.inner_pivot = Entity(parent=self.root, position=(0.0, 1.45, 0.0))
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.1 + monster.home_z * 1.7) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        frame_rgb = (176, 194, 218)
        inner_frame_rgb = (148, 168, 196)
        strut_rgb = (132, 150, 178)
        frame_hi = (224, 238, 255)
        edge_t = 0.064
        half = 0.62
        in_edge_t = 0.038
        in_half = 0.29

        def _add_wire_cube(h: float, t_bar: float, rgb: tuple[int, int, int]) -> None:
            specs = []
            for sx in (-h, h):
                for sy in (-h, h):
                    specs.append(((sx, sy, 0.0), (t_bar, t_bar, h * 2.0 + t_bar)))
            for sx in (-h, h):
                for sz in (-h, h):
                    specs.append(((sx, 0.0, sz), (t_bar, h * 2.0 + t_bar, t_bar)))
            for sy in (-h, h):
                for sz in (-h, h):
                    specs.append(((0.0, sy, sz), (h * 2.0 + t_bar, t_bar, t_bar)))
            for pos, sc in specs:
                ent = Entity(
                    parent=self.outer_pivot,
                    model="cube",
                    position=pos,
                    scale=sc,
                    color=color.rgb32(*rgb),
                    shader=lit_with_shadows_shader,
                )
                self._parts.append((ent, rgb))

        # 12 outer wireframe edges + 12 inner wireframe edges
        _add_wire_cube(half, edge_t, frame_rgb)
        _add_wire_cube(in_half, in_edge_t, inner_frame_rgb)

        # 8 diagonal corner-to-corner struts + 8 outer & 8 inner glowing vertex nodes (32-edge hypercube!)
        led_palette = (
            (255, 68, 56),
            (62, 238, 124),
            (255, 214, 58),
            (72, 224, 255),
        )
        self._leds: list[tuple[Entity, tuple[int, int, int], int]] = []
        v_idx = 0
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                for sz in (-1.0, 1.0):
                    ox, oy, oz = sx * half, sy * half, sz * half
                    ix, iy, iz = sx * in_half, sy * in_half, sz * in_half
                    # Exact diagonal strut from outer vertex to inner vertex
                    mx, my, mz = (ox + ix) * 0.5, (oy + iy) * 0.5, (oz + iz) * 0.5
                    dx, dy, dz = ix - ox, iy - oy, iz - oz
                    seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
                    yaw = math.degrees(math.atan2(dx, dz))
                    pitch = -math.degrees(math.atan2(dy, max(1e-5, math.hypot(dx, dz))))
                    strut = Entity(
                        parent=self.outer_pivot,
                        model="cube",
                        position=(mx, my, mz),
                        rotation=(pitch, yaw, 0.0),
                        scale=(0.042, 0.042, seg_len),
                        color=color.rgb32(*strut_rgb),
                        shader=lit_with_shadows_shader,
                    )
                    self._parts.append((strut, strut_rgb))

                    lrgb = led_palette[v_idx % len(led_palette)]
                    led_out = Entity(
                        parent=self.outer_pivot,
                        model="sphere",
                        position=(ox, oy, oz),
                        scale=(0.145, 0.145, 0.145),
                        color=color.rgb32(*lrgb),
                        shader=unlit_shader,
                        unlit=True,
                    )
                    led_in = Entity(
                        parent=self.outer_pivot,
                        model="sphere",
                        position=(ix, iy, iz),
                        scale=(0.085, 0.085, 0.085),
                        color=color.rgb32(*lrgb),
                        shader=unlit_shader,
                        unlit=True,
                    )
                    self._leds.append((led_out, lrgb, v_idx))
                    self._leds.append((led_in, lrgb, v_idx + 4))
                    v_idx += 1

        # Compact counter-rotating translucent starlight energy prism suspended inside the inner cube
        Entity(
            parent=self.inner_pivot,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.24, 0.24, 0.24),
            rotation=(45, 45, 0),
            color=color.rgba32(132, 92, 255, 168),
            shader=unlit_shader,
            unlit=True,
        )
        Entity(
            parent=self.inner_pivot,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.12, 0.12, 0.12),
            rotation=(20, 35, 45),
            color=color.rgb32(*frame_hi),
            shader=unlit_shader,
            unlit=True,
        )

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.05, 0.03, 1.05),
            color=color.rgba32(28, 22, 56, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(198, 232, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            collapse = max(0.05, 1.0 - min(1.0, m.death_timer / 0.45))
            self.outer_pivot.scale = (collapse, collapse, collapse)
            self.inner_pivot.scale = (collapse, collapse, collapse)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        bob = math.sin(time_s * 2.4 + self._phase) * 0.14
        blink_boost = 1.25 if getattr(m, "blink_flash_timer", 0.0) > 0.0 else 1.0
        self.outer_pivot.position = (0.0, 1.45 + bob, 0.0)
        self.inner_pivot.position = (0.0, 1.45 + bob, 0.0)
        self.outer_pivot.scale = (blink_boost, blink_boost, blink_boost)
        self.inner_pivot.scale = (blink_boost, blink_boost, blink_boost)
        self.outer_pivot.rotation = (time_s * 24.0, time_s * 38.0, time_s * 16.0)
        self.inner_pivot.rotation = (-time_s * 46.0, -time_s * 54.0, time_s * 32.0)

        for led, lrgb, idx in self._leds:
            on = math.sin(time_s * 4.5 + idx * 1.35 + self._phase) > -0.25
            k = 1.0 if on else 0.35
            led.color = color.rgb32(int(lrgb[0] * k), int(lrgb[1] * k), int(lrgb[2] * k))

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 2.45 + bob, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.14 * ratio
                self.hp_fill.scale = (max(0.0001, fw), 0.010)
                self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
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


class MummyVisual:
    """Shambling bandaged Undead corpse with weathered linen wraps, dangling strips, and glowing red eyes."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.7 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        linen_light = (218, 204, 170)
        linen_mid = (192, 174, 136)
        linen_dark = (158, 138, 104)
        linen_aged = (132, 114, 84)
        skin_rot = (62, 46, 36)
        eye_red = (252, 42, 38)

        # Bandaged legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.66, 0.0))
        part((0.0, -0.32, 0.0), (0.22, 0.66, 0.24), linen_mid, par=self.leg_l)
        part((0.0, -0.18, 0.0), (0.24, 0.12, 0.26), linen_light, par=self.leg_l, rot=(0, 0, 5))
        part((0.0, -0.46, 0.0), (0.24, 0.12, 0.26), linen_dark, par=self.leg_l, rot=(0, 0, -4))

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.66, 0.0))
        part((0.0, -0.32, 0.0), (0.22, 0.66, 0.24), linen_mid, par=self.leg_r)
        part((0.0, -0.22, 0.0), (0.24, 0.12, 0.26), linen_dark, par=self.leg_r, rot=(0, 0, -5))
        part((0.0, -0.50, 0.0), (0.24, 0.12, 0.26), linen_light, par=self.leg_r, rot=(0, 0, 4))

        # Bandaged torso with criss-crossing aged linen wraps
        part((0.0, 1.02, 0.0), (0.58, 0.72, 0.34), linen_mid)
        part((0.0, 1.24, 0.01), (0.61, 0.13, 0.36), linen_light, rot=(0, 0, 4))
        part((0.0, 1.04, -0.01), (0.61, 0.14, 0.36), linen_dark, rot=(0, 0, -5))
        part((0.0, 0.84, 0.01), (0.60, 0.13, 0.36), linen_light, rot=(0, 0, 3))
        part((0.0, 0.69, 0.0), (0.56, 0.11, 0.35), linen_aged)
        # Trailing loose bandage strip from the back/shoulder
        self.trail_strip = part((0.18, 0.88, -0.20), (0.10, 0.56, 0.05), linen_light, rot=(14, 0, -8))

        # Bandaged head with dark recessed eye slit and glowing red eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.44, 0.03))
        part((0.0, 0.22, 0.0), (0.44, 0.44, 0.44), linen_mid, par=self.head_pivot)
        part((0.0, 0.38, 0.0), (0.47, 0.12, 0.47), linen_light, par=self.head_pivot, rot=(0, 0, 4))
        part((0.0, 0.08, 0.0), (0.46, 0.12, 0.46), linen_dark, par=self.head_pivot, rot=(0, 0, -3))
        # Recessed dark gap for the eyes
        part((0.0, 0.24, 0.21), (0.34, 0.11, 0.05), skin_rot, par=self.head_pivot)
        part((-0.095, 0.24, 0.24), (0.08, 0.065, 0.04), eye_red, par=self.head_pivot, emissive=True)
        part((0.095, 0.24, 0.24), (0.08, 0.065, 0.04), eye_red, par=self.head_pivot, emissive=True)

        # Outstretched shambling bandaged arms
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 1.28, 0.04), rotation=(-68, 0, 6))
        part((0.0, -0.28, 0.0), (0.19, 0.58, 0.20), linen_mid, par=self.arm_l)
        part((0.0, -0.16, 0.0), (0.21, 0.11, 0.22), linen_light, par=self.arm_l)
        part((0.0, -0.44, 0.0), (0.20, 0.11, 0.21), linen_dark, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.28, 0.04), rotation=(-62, 0, -6))
        part((0.0, -0.28, 0.0), (0.19, 0.58, 0.20), linen_mid, par=self.arm_r)
        part((0.0, -0.20, 0.0), (0.21, 0.11, 0.22), linen_dark, par=self.arm_r)
        part((0.0, -0.46, 0.0), (0.20, 0.11, 0.21), linen_light, par=self.arm_r)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(18, 16, 14, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(240, 226, 196), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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

        # Slow, heavy shambling lurch
        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.04
        self.body_pivot.rotation_z = stride * 7.5
        self.body_pivot.rotation_x = 6.0 + abs(stride) * 4.0
        self.leg_l.rotation_x = stride * 24.0
        self.leg_r.rotation_x = -stride * 18.0
        self.head_pivot.rotation_z = -stride * 6.0 + math.sin(time_s * 1.4 + self._phase) * 3.0
        self.trail_strip.rotation_x = 14.0 + abs(stride) * 14.0 + math.sin(time_s * 2.5 + self._phase) * 5.0

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.arm_l.rotation_x = -68.0 - 46.0 * p
            self.arm_r.rotation_x = -62.0 - 46.0 * p
        else:
            sway = math.sin(time_s * 2.2 + self._phase) * 5.0
            self.arm_l.rotation_x = -68.0 + sway
            self.arm_r.rotation_x = -62.0 - sway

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
            p2d = _world_to_ui(Vec3(m.x, m.y + 2.15, m.z))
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


class GhostVisual:
    """Translucent, hunched incorporeal Undead spectre with ragged floating shroud and glowing eyes."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.35, 0.0))
        self._parts: list[tuple[Entity, tuple[int, int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.1 + monster.home_z * 1.3) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgba, par=None, rot=(0, 0, 0), emissive: bool = True):
            ent = Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgba32(*rgba),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            self._parts.append((ent, rgba))
            return ent

        mist_core = (196, 240, 252, 152)
        mist_mid = (162, 222, 242, 128)
        mist_pale = (132, 198, 224, 102)
        mist_tail = (118, 184, 214, 82)
        eye_glow = (242, 255, 255, 244)
        hollow = (32, 62, 86, 178)

        # Tapered spectral tail floating above the floor (no legs/feet)
        part((0.0, 0.24, -0.08), (0.30, 0.38, 0.24), mist_tail, rot=(14, 0, 0))
        part((0.0, 0.54, -0.02), (0.48, 0.44, 0.32), mist_mid, rot=(10, 0, 0))

        # Distinctly hunched upper shroud & curved spectral back
        part((0.0, 0.92, 0.04), (0.58, 0.46, 0.38), mist_core, rot=(22, 0, 0))
        part((0.0, 1.14, -0.04), (0.52, 0.26, 0.34), mist_mid, rot=(34, 0, 0))

        # Forward-drooping hooded spectral head
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.16, 0.22), rotation=(18, 0, 0))
        part((0.0, 0.16, 0.0), (0.42, 0.42, 0.44), mist_core, par=self.head_pivot)
        part((0.0, 0.30, -0.04), (0.46, 0.18, 0.48), mist_mid, par=self.head_pivot, rot=(-12, 0, 0))
        part((0.0, 0.14, 0.21), (0.30, 0.26, 0.05), hollow, par=self.head_pivot)
        part((-0.08, 0.18, 0.24), (0.075, 0.085, 0.04), eye_glow, par=self.head_pivot)
        part((0.08, 0.18, 0.24), (0.075, 0.085, 0.04), eye_glow, par=self.head_pivot)

        # Hunched reaching ghostly arms
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.36, 1.02, 0.10), rotation=(-48, 0, 14))
        part((0.0, -0.20, 0.0), (0.14, 0.42, 0.15), mist_mid, par=self.arm_l)
        part((0.0, -0.40, 0.03), (0.10, 0.14, 0.10), mist_pale, par=self.arm_l, rot=(18, 0, 0))

        self.arm_r = Entity(parent=self.body_pivot, position=(0.36, 1.02, 0.10), rotation=(-48, 0, -14))
        part((0.0, -0.20, 0.0), (0.14, 0.42, 0.15), mist_mid, par=self.arm_r)
        part((0.0, -0.40, 0.03), (0.10, 0.14, 0.10), mist_pale, par=self.arm_r, rot=(18, 0, 0))

        # Faint ethereal shadow below
        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.68, 0.02, 0.68),
            color=color.rgba32(96, 186, 214, 58),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(198, 246, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            fade = max(0.05, 1.0 - min(1.0, m.death_timer / 0.45))
            self.body_pivot.scale = (1.0 + (1.0 - fade) * 0.5, fade, 1.0 + (1.0 - fade) * 0.5)
            self.body_pivot.y = 0.35 + (1.0 - fade) * 0.65
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        bob = math.sin(time_s * 2.3 + self._phase) * 0.14
        sway = math.sin(time_s * 1.6 + self._phase) * 5.5
        blink_sc = 1.22 if getattr(m, "blink_flash_timer", 0.0) > 0.0 else 1.0
        self.body_pivot.position = (0.0, 0.35 + bob, 0.0)
        self.body_pivot.scale = (blink_sc, blink_sc, blink_sc)
        self.body_pivot.rotation_z = sway

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.arm_l.rotation_x = -48.0 - 52.0 * p
            self.arm_r.rotation_x = -48.0 - 52.0 * p
        else:
            arm_sway = math.sin(time_s * 2.4 + self._phase) * 7.0
            self.arm_l.rotation_x = -48.0 + arm_sway
            self.arm_r.rotation_x = -48.0 - arm_sway

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgba in self._parts:
                if flashing:
                    ent.color = color.rgba32(255, 255, 255, min(255, rgba[3] + 70))
                else:
                    ent.color = color.rgba32(*rgba)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 2.25 + bob, m.z))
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


class ChurchMouseVisual:
    """Ultra-lightweight blocky Church Mouse critter in brown, black, white, or tan/beige coats."""

    _COAT_PALETTES = {
        "brown": ((124, 86, 56), (98, 66, 42)),
        "black": ((34, 34, 40), (22, 22, 28)),
        "white": ((238, 236, 232), (212, 208, 202)),
        "tan": ((198, 174, 134), (170, 146, 108)),
    }

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._phase: float = (monster.home_x * 3.1 + monster.home_z * 2.7) % 6.28

        coat_key = str(getattr(monster, "coat_variant", "brown"))
        body_rgb, dark_rgb = self._COAT_PALETTES.get(coat_key, self._COAT_PALETTES["brown"])
        pink_ear = (224, 162, 168)
        tail_rgb = (196, 152, 158)
        eye_rgb = (18, 16, 20)

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0)):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        # Compact rounded mouse torso & tapered snout (only 9 total parts for low draw cost!)
        part((0.0, 0.075, -0.02), (0.14, 0.11, 0.22), body_rgb)
        part((0.0, 0.085, 0.12), (0.10, 0.085, 0.11), body_rgb)
        part((0.0, 0.072, 0.185), (0.045, 0.04, 0.04), pink_ear)
        # Perky round mouse ears
        part((-0.062, 0.145, 0.085), (0.06, 0.06, 0.028), dark_rgb, rot=(0, 14, 10))
        part((0.062, 0.145, 0.085), (0.06, 0.06, 0.028), dark_rgb, rot=(0, -14, -10))
        # Tiny dark bead eyes
        part((-0.052, 0.102, 0.145), (0.022, 0.022, 0.022), eye_rgb)
        part((0.052, 0.102, 0.145), (0.022, 0.022, 0.022), eye_rgb)
        # Slender trailing tail
        self.tail = part((0.0, 0.055, -0.22), (0.026, 0.024, 0.24), tail_rgb, rot=(8, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.22, 0.015, 0.28),
            color=color.rgba32(14, 12, 16, 95),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.02, monster.z),
        )

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.02, m.z)
        if not m.alive:
            self.body_pivot.rotation_z = 90.0
            self.body_pivot.y = -0.02
            return
        skitter = math.sin(m.walk_phase * 2.2) * m.speed_ratio
        self.body_pivot.y = abs(skitter) * 0.022
        self.tail.rotation_y = math.sin(time_s * 9.0 + self._phase) * (20.0 if m.speed_ratio > 0.15 else 6.0)


class ChapelGuardianVisual:
    """Towering gray/dark-gray winged stone gargoyle wielding a massive double-bit Great Axe."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        stone_hi = (146, 150, 158)
        stone_mid = (112, 116, 124)
        stone_dark = (78, 82, 90)
        stone_deep = (54, 58, 66)
        axe_haft = (64, 54, 48)
        axe_steel = (162, 170, 182)
        axe_edge = (214, 222, 234)
        eye_glow = (252, 128, 42)

        # Heavy clawed stone legs (~1.25x player scale)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.22, 0.86, 0.0))
        part((0.0, -0.34, 0.0), (0.28, 0.62, 0.30), stone_mid, par=self.leg_l)
        part((0.0, -0.74, 0.05), (0.26, 0.24, 0.36), stone_dark, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.22, 0.86, 0.0))
        part((0.0, -0.34, 0.0), (0.28, 0.62, 0.30), stone_mid, par=self.leg_r)
        part((0.0, -0.74, 0.05), (0.26, 0.24, 0.36), stone_dark, par=self.leg_r)

        # Broad muscular granite torso & tapered waist + stone tail
        part((0.0, 1.00, 0.0), (0.64, 0.34, 0.38), stone_dark)
        part((0.0, 1.38, 0.02), (0.86, 0.56, 0.48), stone_mid)
        part((0.0, 1.54, 0.14), (0.76, 0.26, 0.28), stone_hi)
        part((0.0, 0.90, -0.32), (0.14, 0.14, 0.48), stone_dark, rot=(-24, 0, 0))

        # Fierce horned gargoyle head with jutting stone brow, snout, and glowing amber-crimson eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.74, 0.10))
        part((0.0, 0.22, 0.0), (0.46, 0.44, 0.46), stone_mid, par=self.head_pivot)
        part((0.0, 0.36, 0.08), (0.50, 0.12, 0.42), stone_hi, par=self.head_pivot)
        part((0.0, 0.12, 0.24), (0.30, 0.20, 0.22), stone_dark, par=self.head_pivot)
        part((-0.11, 0.26, 0.24), (0.09, 0.065, 0.04), eye_glow, par=self.head_pivot, emissive=True)
        part((0.11, 0.26, 0.24), (0.09, 0.065, 0.04), eye_glow, par=self.head_pivot, emissive=True)
        # Swept-back curved stone horns
        part((-0.20, 0.46, -0.04), (0.10, 0.28, 0.11), stone_deep, par=self.head_pivot, rot=(-28, 0, 22))
        part((0.20, 0.46, -0.04), (0.10, 0.28, 0.11), stone_deep, par=self.head_pivot, rot=(-28, 0, -22))
        part((-0.28, 0.62, -0.14), (0.07, 0.20, 0.08), stone_dark, par=self.head_pivot, rot=(-42, 0, 16))
        part((0.28, 0.62, -0.14), (0.07, 0.20, 0.08), stone_dark, par=self.head_pivot, rot=(-42, 0, -16))

        # Large articulated bat-like stone wings extending from the back
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.34, 1.56, -0.22), rotation=(8, 22, 16))
        part((-0.44, 0.24, -0.06), (0.86, 0.14, 0.12), stone_dark, par=self.wing_l, rot=(0, 0, 26))
        part((-0.94, 0.10, -0.10), (0.64, 0.12, 0.10), stone_deep, par=self.wing_l, rot=(0, 0, -28))
        part((-0.46, -0.06, -0.08), (0.76, 0.56, 0.05), stone_deep, par=self.wing_l, rot=(0, 0, 10))
        part((-0.98, -0.22, -0.10), (0.56, 0.48, 0.045), stone_dark, par=self.wing_l, rot=(0, 0, -14))

        self.wing_r = Entity(parent=self.body_pivot, position=(0.34, 1.56, -0.22), rotation=(8, -22, -16))
        part((0.44, 0.24, -0.06), (0.86, 0.14, 0.12), stone_dark, par=self.wing_r, rot=(0, 0, -26))
        part((0.94, 0.10, -0.10), (0.64, 0.12, 0.10), stone_deep, par=self.wing_r, rot=(0, 0, 28))
        part((0.46, -0.06, -0.08), (0.76, 0.56, 0.05), stone_deep, par=self.wing_r, rot=(0, 0, -10))
        part((0.98, -0.22, -0.10), (0.56, 0.48, 0.045), stone_dark, par=self.wing_r, rot=(0, 0, 14))

        # Muscular stone arms
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.56, 1.52, 0.02))
        part((0.0, -0.34, 0.0), (0.26, 0.72, 0.26), stone_mid, par=self.arm_l)
        part((0.0, -0.72, 0.04), (0.24, 0.20, 0.24), stone_dark, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.56, 1.52, 0.02), rotation=(-26, 0, -6))
        part((0.0, -0.34, 0.0), (0.26, 0.72, 0.26), stone_mid, par=self.arm_r)
        part((0.0, -0.72, 0.04), (0.24, 0.20, 0.24), stone_dark, par=self.arm_r)

        # Massive double-bit Great Axe gripped in right hand!
        axe_root = Entity(parent=self.arm_r, position=(0.0, -0.72, 0.10), rotation=(68, 0, 0))
        part((0.0, 0.42, 0.0), (0.10, 1.72, 0.10), axe_haft, par=axe_root)
        part((0.0, 1.12, 0.0), (0.18, 0.22, 0.18), stone_deep, par=axe_root)
        # Twin broad axe blades + gleaming honed edges
        part((0.0, 1.12, 0.28), (0.08, 0.56, 0.36), axe_steel, par=axe_root)
        part((0.0, 1.12, 0.48), (0.045, 0.62, 0.09), axe_edge, par=axe_root)
        part((0.0, 1.12, -0.28), (0.08, 0.56, 0.36), axe_steel, par=axe_root)
        part((0.0, 1.12, -0.48), (0.045, 0.62, 0.09), axe_edge, par=axe_root)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.22, 0.03, 1.22),
            color=color.rgba32(18, 20, 24, 140),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(226, 230, 238), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            fall = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation_x = 88.0 * fall
            self.body_pivot.y = -0.34 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.05
        self.leg_l.rotation_x = stride * 26.0
        self.leg_r.rotation_x = -stride * 26.0
        self.arm_l.rotation_x = -stride * 20.0

        wing_flap = math.sin(time_s * 2.6 + self._phase) * 7.0
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.arm_r.rotation_x = -26.0 - 98.0 * p
            self.wing_l.rotation_y = 22.0 + 26.0 * p
            self.wing_r.rotation_y = -22.0 - 26.0 * p
        else:
            self.arm_r.rotation_x = -26.0 + stride * 16.0
            self.wing_l.rotation_y = 22.0 + wing_flap
            self.wing_r.rotation_y = -22.0 - wing_flap

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(255, 255, 255)
                elif enraged:
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.2 + 45)), int(rgb[1] * 0.65), int(rgb[2] * 0.65))
                else:
                    ent.color = color.rgb32(*rgb)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 2.52, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.14 * ratio
                self.hp_fill.scale = (max(0.0001, fw), 0.010)
                self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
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


class SeaweedVisual:
    """Semi-translucent sea-green jelly Ooze with a bright coral-orange starfish and colorful shells suspended inside."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.1 + monster.home_z * 1.7) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgba, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            if len(rgba) == 3:
                col = color.rgb32(*rgba)
                rgba_t = (rgba[0], rgba[1], rgba[2], 255)
            else:
                col = color.rgba32(*rgba)
                rgba_t = rgba
            ent = Entity(
                parent=par or self.body_pivot,
                model=model,
                position=pos,
                scale=scale,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((ent, rgba_t))
            return ent

        # Semi-translucent sea-green / kelp-emerald gelatinous Ooze membrane
        kelp_base = (22, 86, 56, 222)
        kelp_outer = (34, 132, 82, 174)
        kelp_mid = (52, 168, 106, 158)
        kelp_crown = (76, 198, 132, 148)
        eye_foam = (242, 255, 250)
        eye_aqua = (134, 242, 224)
        mouth_col = (164, 248, 212)

        part((0.0, 0.04, 0.0), (1.18, 0.08, 1.14), kelp_base)
        part((0.0, 0.21, 0.0), (1.08, 0.26, 1.04), kelp_outer)
        part((0.0, 0.44, 0.0), (0.98, 0.22, 0.94), kelp_mid)
        part((0.0, 0.62, 0.0), (0.86, 0.15, 0.82), kelp_crown)
        part((0.0, 0.72, 0.0), (0.76, 0.07, 0.72), (104, 218, 156, 152))

        # Bright coral-orange 5-pointed starfish suspended inside the translucent jelly!
        self._starfish_pivot = Entity(parent=self.body_pivot, position=(0.04, 0.40, 0.02), rotation=(18, 12, -16))
        star_col = (252, 112, 62)
        star_center = (255, 164, 88)
        part((0.0, 0.0, 0.0), (0.12, 0.06, 0.12), star_center, par=self._starfish_pivot, emissive=True)
        for si in range(5):
            ang = si * (math.tau / 5.0)
            part(
                (math.cos(ang) * 0.12, 0.0, math.sin(ang) * 0.12),
                (0.18, 0.045, 0.055),
                star_col,
                par=self._starfish_pivot,
                rot=(0.0, -math.degrees(ang), 0.0),
                emissive=True,
            )

        # Colorful pastel seashells & tiny air bubbles suspended inside the jelly
        self._shells: list[tuple[Entity, float, float, float]] = []
        shell_specs = (
            (-0.24, 0.26, 0.14, (0.14, 0.06, 0.12), (248, 160, 194)),   # Shell-pink scallop
            (0.24, 0.24, -0.16, (0.12, 0.10, 0.10), (252, 218, 76)),    # Sunny-yellow spiral shell
            (-0.18, 0.54, -0.18, (0.13, 0.07, 0.11), (192, 148, 244)),  # Lavender clam shell
            (0.20, 0.52, 0.16, (0.11, 0.06, 0.10), (84, 218, 232)),     # Turquoise shell
            (-0.04, 0.20, -0.22, (0.06, 0.06, 0.06), (236, 252, 255)),  # Pearl bubble
            (0.12, 0.60, -0.04, (0.05, 0.05, 0.05), (236, 252, 255)),   # Pearl bubble
        )
        for idx, (sx, sy, sz, ssc, srgb) in enumerate(shell_specs):
            ang0 = math.atan2(sz, sx)
            rad0 = math.hypot(sx, sz)
            sh = part((sx, sy, sz), ssc, srgb, rot=(18 * idx, 32 * idx, 14 * idx), emissive=True)
            self._shells.append((sh, ang0, rad0, sy))

        # Soft seafoam-white melted eyes & pale aqua zig-zag mouth
        part((-0.18, 0.46, 0.49), (0.14, 0.13, 0.07), eye_foam, rot=(0, 0, -8), emissive=True)
        part((-0.21, 0.37, 0.50), (0.055, 0.055, 0.05), eye_aqua, emissive=True)
        part((0.18, 0.47, 0.49), (0.14, 0.13, 0.07), eye_foam, rot=(0, 0, 10), emissive=True)
        part((0.21, 0.38, 0.50), (0.055, 0.05, 0.05), eye_aqua, emissive=True)

        self.scoop_lip = Entity(parent=self.body_pivot, position=(0.0, 0.22, 0.51))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), mouth_col, par=self.scoop_lip, rot=(0, 0, z_rot), emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.04, 0.03, 1.04),
            color=color.rgba32(18, 56, 38, 128),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(188, 250, 216), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            splat = min(1.0, m.death_timer / 0.42)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        wobble = math.sin(time_s * 5.0 + self._phase)
        wobble_z = math.cos(time_s * 4.5 + self._phase)
        self.body_pivot.scale = (1.0 + 0.14 * wobble, 1.0 - 0.12 * wobble, 1.0 + 0.12 * wobble_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.2 + self._phase) * 4.8
        self._starfish_pivot.rotation_y = time_s * 24.0
        self._starfish_pivot.y = 0.40 + math.sin(time_s * 2.6 + self._phase) * 0.04

        for idx, (sh, ang0, rad0, sy) in enumerate(self._shells):
            ang = ang0 + time_s * (0.28 if idx % 2 == 0 else -0.22)
            sh.position = (math.cos(ang) * rad0, sy + 0.025 * math.sin(time_s * 2.8 + idx), math.sin(ang) * rad0)

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.22 + 0.14 * p
            self.body_pivot.rotation_x = -12.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.22
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgba in self._parts:
                if flashing:
                    ent.color = color.rgba32(210, 255, 232, rgba[3])
                elif enraged:
                    ent.color = color.rgba32(min(255, rgba[0] + 95), max(0, rgba[1] - 20), rgba[2], rgba[3])
                else:
                    ent.color = color.rgba32(*rgba)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 1.24, m.z))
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


class YetiVisual:
    """Towering woolly snow-white & frost-slate Alpine brute (~gargoyle size, unarmed pure melee)."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.7 + monster.home_z * 2.1) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        fur_bright = (238, 244, 250)
        fur_mid = (206, 218, 232)
        fur_shadow = (164, 180, 198)
        skin_slate = (82, 98, 118)
        claw_dark = (52, 62, 78)
        eye_ice = (104, 232, 255)
        fang_ivory = (248, 244, 228)

        # Heavy shaggy legs (~1.25x player height, matching Gargoyle scale)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.26, 0.86, 0.0))
        part((0.0, -0.32, 0.0), (0.34, 0.64, 0.36), fur_mid, par=self.leg_l)
        part((0.0, -0.72, 0.06), (0.34, 0.24, 0.44), fur_shadow, par=self.leg_l)
        part((0.0, -0.80, 0.28), (0.28, 0.08, 0.08), claw_dark, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.26, 0.86, 0.0))
        part((0.0, -0.32, 0.0), (0.34, 0.64, 0.36), fur_mid, par=self.leg_r)
        part((0.0, -0.72, 0.06), (0.34, 0.24, 0.44), fur_shadow, par=self.leg_r)
        part((0.0, -0.80, 0.28), (0.28, 0.08, 0.08), claw_dark, par=self.leg_r)

        # Massive barrel torso & layered woolly shoulder hump
        part((0.0, 1.02, 0.0), (0.78, 0.38, 0.50), fur_shadow)
        part((0.0, 1.44, 0.04), (1.04, 0.64, 0.62), fur_mid)
        part((0.0, 1.72, 0.02), (1.14, 0.34, 0.66), fur_bright)
        part((0.0, 1.50, 0.32), (0.68, 0.42, 0.14), skin_slate)  # dark frost-weathered chest patch

        # Fierce shaggy head tucked into broad hunched shoulders
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.84, 0.16))
        part((0.0, 0.18, 0.0), (0.54, 0.48, 0.50), fur_bright, par=self.head_pivot)
        part((0.0, 0.38, -0.02), (0.48, 0.16, 0.48), fur_mid, par=self.head_pivot)
        part((0.0, 0.14, 0.24), (0.38, 0.28, 0.12), skin_slate, par=self.head_pivot)
        part((0.0, 0.28, 0.26), (0.44, 0.10, 0.14), fur_bright, par=self.head_pivot)  # heavy shaggy brow
        part((-0.11, 0.20, 0.31), (0.08, 0.06, 0.04), eye_ice, par=self.head_pivot, emissive=True)
        part((0.11, 0.20, 0.31), (0.08, 0.06, 0.04), eye_ice, par=self.head_pivot, emissive=True)
        part((-0.09, 0.03, 0.30), (0.05, 0.10, 0.05), fang_ivory, par=self.head_pivot)
        part((0.09, 0.03, 0.30), (0.05, 0.10, 0.05), fang_ivory, par=self.head_pivot)

        # Massive ape-like woolly arms with heavy slate fists & claws
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.64, 1.66, 0.04))
        part((0.0, -0.34, 0.0), (0.32, 0.68, 0.34), fur_bright, par=self.arm_l)
        part((0.0, -0.82, 0.04), (0.34, 0.42, 0.36), fur_mid, par=self.arm_l)
        part((0.0, -1.04, 0.08), (0.30, 0.20, 0.34), skin_slate, par=self.arm_l)
        part((0.0, -1.14, 0.20), (0.24, 0.08, 0.10), claw_dark, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.64, 1.66, 0.04))
        part((0.0, -0.34, 0.0), (0.32, 0.68, 0.34), fur_bright, par=self.arm_r)
        part((0.0, -0.82, 0.04), (0.34, 0.42, 0.36), fur_mid, par=self.arm_r)
        part((0.0, -1.04, 0.08), (0.30, 0.20, 0.34), skin_slate, par=self.arm_r)
        part((0.0, -1.14, 0.20), (0.24, 0.08, 0.10), claw_dark, par=self.arm_r)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(1.38, 0.03, 1.38),
            color=color.rgba32(12, 16, 26, 118),
            shader=unlit_shader,
            unlit=True,
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.152, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(218, 240, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed or dist2 > 70.0 * 70.0:
            for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation_x = 88.0 * fall
            self.body_pivot.y = -0.34 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.06
        self.leg_l.rotation_x = stride * 26.0
        self.leg_r.rotation_x = -stride * 26.0
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            # Crushing two-handed overhead Yeti smash
            self.arm_l.rotation_x = -24.0 - 94.0 * p
            self.arm_r.rotation_x = -24.0 - 94.0 * p
        else:
            self.arm_l.rotation_x = -stride * 22.0
            self.arm_r.rotation_x = stride * 22.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 <= 28.0 * 28.0:
            proj = _world_to_ui(Vec3(m.x, m.y + 2.55, m.z))
            if proj is not None:
                ux, uy = proj
                frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, frac > 0.0)
                _set_enabled(self.label_text, True)
                self.hp_bg.position = (ux, uy, 0.0)
                self.hp_fill.scale_x = max(0.002, 0.146 * frac)
                self.hp_fill.position = (ux - 0.146 * 0.5 * (1.0 - frac), uy, 0.0)
                lbl = f"{m.name} ({m.hp}/{m.max_hp})"
                if self._last_label != lbl:
                    self._last_label = lbl
                    self.label_text.text = lbl
                self.label_text.position = (ux, uy + 0.022, 0.0)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class SnowWolfVisual:
    """Sleek snow-white & silver-gray quadruped Alpine Snow Wolf with pointed ears & bushy tail."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.3 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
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

        fur_white = (234, 240, 248)
        fur_silver = (188, 198, 212)
        fur_slate = (132, 144, 162)
        nose_dark = (32, 34, 42)
        eye_amber = (252, 196, 56)

        # Four agile wolf legs
        self.leg_fl = Entity(parent=self.body_pivot, position=(-0.18, 0.44, 0.34))
        part((0.0, -0.22, 0.0), (0.12, 0.44, 0.13), fur_white, par=self.leg_fl)
        part((0.0, -0.42, 0.03), (0.13, 0.08, 0.17), fur_silver, par=self.leg_fl)

        self.leg_fr = Entity(parent=self.body_pivot, position=(0.18, 0.44, 0.34))
        part((0.0, -0.22, 0.0), (0.12, 0.44, 0.13), fur_white, par=self.leg_fr)
        part((0.0, -0.42, 0.03), (0.13, 0.08, 0.17), fur_silver, par=self.leg_fr)

        self.leg_bl = Entity(parent=self.body_pivot, position=(-0.18, 0.44, -0.36))
        part((0.0, -0.22, 0.0), (0.12, 0.44, 0.13), fur_white, par=self.leg_bl)
        part((0.0, -0.42, 0.03), (0.13, 0.08, 0.17), fur_silver, par=self.leg_bl)

        self.leg_br = Entity(parent=self.body_pivot, position=(0.18, 0.44, -0.36))
        part((0.0, -0.22, 0.0), (0.12, 0.44, 0.13), fur_white, par=self.leg_br)
        part((0.0, -0.42, 0.03), (0.13, 0.08, 0.17), fur_silver, par=self.leg_br)

        # Lean wolf torso, thick silver ruff & bushy swishing tail
        part((0.0, 0.56, -0.02), (0.44, 0.38, 0.96), fur_white)
        part((0.0, 0.64, 0.24), (0.50, 0.40, 0.40), fur_silver)  # thick winter neck ruff
        part((0.0, 0.72, -0.04), (0.34, 0.10, 0.68), fur_slate)   # silver-slate dorsal stripe

        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.62, -0.48))
        part((0.0, -0.04, -0.24), (0.16, 0.16, 0.48), fur_white, par=self.tail_pivot, rot=(-16, 0, 0))
        part((0.0, -0.10, -0.44), (0.12, 0.12, 0.18), fur_slate, par=self.tail_pivot, rot=(-16, 0, 0))

        # Sharp canine head, pointed ears, dark nose & glowing amber eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.74, 0.48))
        part((0.0, 0.04, 0.10), (0.34, 0.30, 0.34), fur_white, par=self.head_pivot)
        part((0.0, -0.02, 0.34), (0.20, 0.16, 0.28), fur_silver, par=self.head_pivot)
        part((0.0, 0.02, 0.49), (0.09, 0.07, 0.06), nose_dark, par=self.head_pivot)
        part((-0.11, 0.24, 0.04), (0.09, 0.16, 0.08), fur_slate, par=self.head_pivot, rot=(0, 0, 8))
        part((0.11, 0.24, 0.04), (0.09, 0.16, 0.08), fur_slate, par=self.head_pivot, rot=(0, 0, -8))
        part((-0.09, 0.09, 0.27), (0.055, 0.045, 0.04), eye_amber, par=self.head_pivot, emissive=True)
        part((0.09, 0.09, 0.27), (0.055, 0.045, 0.04), eye_amber, par=self.head_pivot, emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(0.86, 0.03, 1.18),
            color=color.rgba32(12, 16, 26, 102),
            shader=unlit_shader,
            unlit=True,
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.013), color=color.rgba32(14, 16, 24, 210), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.120, 0.009), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.54, color=color.rgb32(236, 242, 250), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed or dist2 > 68.0 * 68.0:
            for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.38)
            self.body_pivot.rotation_z = 86.0 * fall
            self.body_pivot.y = -0.22 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        stride = math.sin(m.walk_phase * 1.15) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.05
        self.leg_fl.rotation_x = stride * 34.0
        self.leg_br.rotation_x = stride * 34.0
        self.leg_fr.rotation_x = -stride * 34.0
        self.leg_bl.rotation_x = -stride * 34.0
        self.tail_pivot.rotation_y = math.sin(time_s * 5.2 + self._phase) * 16.0
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.head_pivot.rotation_x = 24.0 * p
        else:
            self.head_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 <= 24.0 * 24.0:
            proj = _world_to_ui(Vec3(m.x, m.y + 1.38, m.z))
            if proj is not None:
                ux, uy = proj
                frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, frac > 0.0)
                _set_enabled(self.label_text, True)
                self.hp_bg.position = (ux, uy, 0.0)
                self.hp_fill.scale_x = max(0.002, 0.120 * frac)
                self.hp_fill.position = (ux - 0.120 * 0.5 * (1.0 - frac), uy, 0.0)
                lbl = f"{m.name} ({m.hp}/{m.max_hp})"
                if self._last_label != lbl:
                    self._last_label = lbl
                    self.label_text.text = lbl
                self.label_text.position = (ux, uy + 0.020, 0.0)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class EchoShadeVisual:
    """Uncanny space-doppelganger humanoid silhouette: void-black body, silver-violet starlight rim,
    eyeless mirror-mask with a fractured reflection slit, and an eerie out-of-phase trailing afterimage.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int], int]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.7) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), alpha: int = 165):
            col = color.rgba32(*rgb, alpha) if alpha < 255 else color.rgb32(*rgb)
            ent = Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=col,
                shader=unlit_shader if alpha < 255 else lit_with_shadows_shader,
                unlit=(alpha < 255),
            )
            self._parts.append((ent, rgb, alpha))
            return ent

        void_blk = (22, 18, 42)
        void_mid = (36, 28, 64)
        echo_body = (146, 118, 224)
        echo_head = (186, 168, 248)
        echo_limb = (132, 108, 208)

        # Primary darker semi-translucent ethereal silhouette (smooth, featureless)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.13, 0.72, 0.0))
        part((0.0, -0.34, 0.0), (0.16, 0.66, 0.18), void_blk, par=self.leg_l, alpha=158)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.13, 0.72, 0.0))
        part((0.0, -0.34, 0.0), (0.16, 0.66, 0.18), void_blk, par=self.leg_r, alpha=158)

        part((0.0, 1.06, 0.0), (0.46, 0.66, 0.24), void_blk, alpha=168)
        part((0.0, 1.06, 0.0), (0.50, 0.68, 0.14), void_mid, alpha=132)

        self.arm_l = Entity(parent=self.body_pivot, position=(-0.32, 1.32, 0.0))
        part((0.0, -0.34, 0.0), (0.14, 0.68, 0.16), void_blk, par=self.arm_l, alpha=152)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.32, 1.32, 0.0))
        part((0.0, -0.34, 0.0), (0.14, 0.68, 0.16), void_blk, par=self.arm_r, alpha=152)

        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.44, 0.0))
        part((0.0, 0.20, 0.0), (0.36, 0.40, 0.36), void_blk, par=self.head_pivot, alpha=172)

        # Secondary lighter semi-translucent doppelganger body trailing out-of-phase
        self.ghost_echo = Entity(parent=self.root, position=(0.18, 0.04, -0.32))
        part((0.0, 1.06, 0.0), (0.44, 0.66, 0.20), echo_body, par=self.ghost_echo, alpha=96)
        part((0.0, 1.64, 0.0), (0.34, 0.38, 0.32), echo_head, par=self.ghost_echo, alpha=108)
        part((-0.30, 1.00, 0.0), (0.12, 0.62, 0.14), echo_limb, par=self.ghost_echo, alpha=84)
        part((0.30, 1.00, 0.0), (0.12, 0.62, 0.14), echo_limb, par=self.ghost_echo, alpha=84)
        part((-0.12, 0.38, 0.0), (0.14, 0.62, 0.16), echo_limb, par=self.ghost_echo, alpha=80)
        part((0.12, 0.38, 0.0), (0.14, 0.62, 0.16), echo_limb, par=self.ghost_echo, alpha=80)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(0.86, 0.03, 0.86),
            color=color.rgba32(36, 20, 68, 118),
            shader=unlit_shader,
            unlit=True,
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.132, 0.013), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.009), color=color.rgb32(188, 126, 255), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(224, 216, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            self.body_pivot.scale = (max(0.05, 1.0 - fall * 0.85), 1.0 + fall * 0.5, max(0.05, 1.0 - fall * 0.85))
            _set_enabled(self.ghost_echo, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        _set_enabled(self.ghost_echo, True)
        # Uncanny gliding hover + eerie slow head-tilt + lagging doppelganger afterimage
        self.body_pivot.y = 0.08 + 0.07 * math.sin(time_s * 2.2 + self._phase)
        self.head_pivot.rotation_z = math.sin(time_s * 1.4 + self._phase) * 14.0
        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.leg_l.rotation_x = stride * 18.0
        self.leg_r.rotation_x = -stride * 18.0
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.arm_l.rotation_x = -82.0 * p
            self.arm_r.rotation_x = -82.0 * p
        else:
            self.arm_l.rotation_x = -stride * 10.0
            self.arm_r.rotation_x = stride * 10.0

        # Out-of-phase trailing echo shifts eerily around the main silhouette
        self.ghost_echo.position = (
            math.sin(time_s * 1.9 + self._phase) * 0.24,
            0.06 + 0.08 * math.cos(time_s * 2.4 + self._phase),
            -0.30 + math.cos(time_s * 1.5 + self._phase) * 0.12,
        )

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb, alpha in self._parts:
                ent.color = color.rgba32(255, 255, 255, min(255, alpha + 70)) if flashing else color.rgba32(*rgb, alpha)

        if show_ui and dist2 <= 28.0 * 28.0:
            proj = _world_to_ui(Vec3(m.x, m.y + 2.15, m.z))
            if proj is not None:
                ux, uy = proj
                frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, frac > 0.0)
                _set_enabled(self.label_text, True)
                self.hp_bg.position = (ux, uy, 0.0)
                self.hp_fill.scale_x = max(0.002, 0.126 * frac)
                self.hp_fill.position = (ux - 0.126 * 0.5 * (1.0 - frac), uy, 0.0)
                lbl = f"{m.name} ({m.hp}/{m.max_hp})"
                if self._last_label != lbl:
                    self._last_label = lbl
                    self.label_text.text = lbl
                self.label_text.position = (ux, uy + 0.020, 0.0)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class ArchTesseractVisual:
    """Colossal obsidian-and-gold 4D Hypercube / Shattered Comet guardian with nested counter-rotating
    golden frames, blazing violet-white singularity core, and 6 orbiting comet shards.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.pivot = Entity(parent=self.root, position=(0.0, 1.85, 0.0))
        self.outer_frame = Entity(parent=self.pivot)
        self.inner_frame = Entity(parent=self.pivot)
        self.comet_ring = Entity(parent=self.pivot)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._shards: list[tuple[Entity, float, float]] = []
        self._phase: float = (monster.home_x * 1.4 + monster.home_z * 2.1) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        obs = (28, 22, 44)
        gold = (248, 206, 74)
        violet = (196, 112, 255)
        star_white = (255, 250, 232)

        def edge(par, pos, sc, rgb, emissive=False):
            e = Entity(
                parent=par,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Outer colossal hypercube wireframe (12 obsidian-gold edges)
        s_o = 0.78
        t_o = 0.10
        for a in (-s_o, s_o):
            for b in (-s_o, s_o):
                edge(self.outer_frame, (0.0, a, b), (s_o * 2.0 + t_o, t_o, t_o), obs)
                edge(self.outer_frame, (a, 0.0, b), (t_o, s_o * 2.0 + t_o, t_o), gold, emissive=True)
                edge(self.outer_frame, (a, b, 0.0), (t_o, t_o, s_o * 2.0 + t_o), obs)

        # Inner counter-rotating radiant violet-gold hypercube (12 glowing edges)
        s_i = 0.44
        t_i = 0.07
        for a in (-s_i, s_i):
            for b in (-s_i, s_i):
                edge(self.inner_frame, (0.0, a, b), (s_i * 2.0 + t_i, t_i, t_i), violet, emissive=True)
                edge(self.inner_frame, (a, 0.0, b), (t_i, s_i * 2.0 + t_i, t_i), gold, emissive=True)
                edge(self.inner_frame, (a, b, 0.0), (t_i, t_i, s_i * 2.0 + t_i), violet, emissive=True)

        # Blazing Shattered Comet singularity core
        self.core = Entity(
            parent=self.pivot,
            model="cube",
            scale=(0.36, 0.36, 0.36),
            rotation=(45, 45, 0),
            color=color.rgb32(*star_white),
            shader=unlit_shader,
            unlit=True,
        )

        # 6 orbiting jagged obsidian & gold comet shards
        for si in range(6):
            ang = si * (math.tau / 6.0)
            rad = 1.28 + (si % 2) * 0.22
            sh = Entity(
                parent=self.comet_ring,
                model="cube",
                position=(math.cos(ang) * rad, math.sin(ang * 2.0) * 0.35, math.sin(ang) * rad),
                scale=(0.24, 0.14, 0.34),
                rotation=(si * 24, si * 60, 18),
                color=color.rgb32(*(gold if si % 2 == 0 else obs)),
                shader=unlit_shader if si % 2 == 0 else lit_with_shadows_shader,
                unlit=(si % 2 == 0),
            )
            self._shards.append((sh, ang, rad))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(1.55, 0.03, 1.55),
            color=color.rgba32(42, 22, 68, 128),
            shader=unlit_shader,
            unlit=True,
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.168, 0.016), color=color.rgba32(14, 16, 24, 225), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.162, 0.011), color=color.rgb32(248, 198, 66), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.60, color=color.rgb32(255, 232, 138), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.45)
            self.pivot.scale = max(0.04, 1.0 - fall * 0.92)
            self.pivot.y = 1.85 * (1.0 - fall * 0.7)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.pivot.y = 1.85 + 0.22 * math.sin(time_s * 1.9 + self._phase)
        self.outer_frame.rotation = (time_s * 28.0, time_s * 42.0, time_s * 18.0)
        self.inner_frame.rotation = (-time_s * 54.0, -time_s * 38.0, time_s * 46.0)
        self.comet_ring.rotation = (18.0, time_s * 68.0, -14.0)
        pulse = 1.0 + 0.18 * math.sin(time_s * 5.4 + self._phase)
        self.core.scale = (0.36 * pulse, 0.36 * pulse, 0.36 * pulse)
        self.core.rotation = (time_s * 90.0, time_s * 120.0, 0.0)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 <= 32.0 * 32.0:
            proj = _world_to_ui(Vec3(m.x, m.y + 3.15, m.z))
            if proj is not None:
                ux, uy = proj
                frac = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, frac > 0.0)
                _set_enabled(self.label_text, True)
                self.hp_bg.position = (ux, uy, 0.0)
                self.hp_fill.scale_x = max(0.002, 0.162 * frac)
                self.hp_fill.position = (ux - 0.162 * 0.5 * (1.0 - frac), uy, 0.0)
                lbl = f"{m.name} ({m.hp}/{m.max_hp})"
                if self._last_label != lbl:
                    self._last_label = lbl
                    self.label_text.text = lbl
                self.label_text.position = (ux, uy + 0.022, 0.0)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class _CompactHumanoidVisual:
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
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(*label_rgb), use_tags=False, enabled=False),
            10,
        )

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

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def _animate_custom(self, time_s: float, stride: float) -> None:
        pass

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            p2d = _world_to_ui(Vec3(m.x, m.y + self._HP_Y, m.z))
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


class BarnacledHulkVisual:
    """Giant, hulking barnacle-encrusted crab extrapolated from CrabVisual with 6 articulated legs,
    tall eye stalks, calcareous barnacle clusters, and massive swinging melee pincers."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.7 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False) -> Entity:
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

        shell_red = (168, 56, 44)      # Deep weathered crab-red carapace
        shell_dark = (116, 36, 32)     # Heavy armored underside & leg chitin
        shell_ridge = (196, 74, 54)    # Raised dorsal ridge highlight
        barnacle = (212, 206, 186)     # Calcareous limestone barnacle shells
        barnacle_core = (62, 58, 52)   # Hollow barnacle aperture
        kelp = (46, 114, 72)           # Sea-moss patches
        coral = (224, 108, 96)         # Encrusted reef coral
        eye_stalk = (144, 46, 38)
        eye_glow = (255, 214, 68)

        # Massive hulking crab carapace (tiered armored dome)
        part((0.0, 0.72, 0.0), (1.76, 0.54, 1.24), shell_red)
        part((0.0, 1.02, -0.04), (1.42, 0.30, 0.98), shell_ridge)
        part((0.0, 0.50, 0.0), (1.48, 0.22, 1.06), shell_dark)
        # Front serrated brow ridge
        part((0.0, 0.80, 0.62), (1.24, 0.16, 0.14), shell_dark)

        # Encrusted barnacle clusters, coral, and sea-moss across the carapace
        for bx, by, bz, bs in (
            (-0.48, 1.22, -0.18, 0.26),
            (-0.30, 1.26, -0.28, 0.19),
            (0.42, 1.22, 0.10, 0.28),
            (0.56, 1.16, -0.10, 0.20),
            (0.04, 1.24, -0.30, 0.24),
            (-0.66, 0.92, 0.24, 0.22),
            (0.68, 0.90, -0.22, 0.21),
        ):
            part((bx, by, bz), (bs, bs * 0.95, bs), barnacle, rot=(6, 18, -5))
            part((bx, by + bs * 0.44, bz), (bs * 0.52, bs * 0.22, bs * 0.52), barnacle_core)
        part((-0.18, 1.18, 0.18), (0.38, 0.10, 0.28), kelp, rot=(4, 12, 0))
        part((0.36, 1.28, -0.26), (0.20, 0.30, 0.18), coral, rot=(-10, 16, 12))

        # Twin armored eye stalks jutting from the front brow
        for sx in (-0.36, 0.36):
            part((sx, 1.02, 0.56), (0.12, 0.34, 0.12), eye_stalk, rot=(14, 0, -sx * 24))
            part((sx * 1.06, 1.20, 0.62), (0.16, 0.15, 0.16), eye_glow, emissive=True)

        # Six heavy articulated crab walking legs (3 per side, bent outward & downward)
        self._legs: list[tuple[Entity, int, float]] = []
        for side in (-1, 1):
            for idx_l, lz in enumerate((-0.44, 0.0, 0.40)):
                leg_piv = Entity(parent=self.body_pivot, position=(side * 0.82, 0.60, lz))
                part((side * 0.28, 0.04, 0.0), (0.58, 0.16, 0.16), shell_dark, par=leg_piv, rot=(0, 0, side * 14))
                part((side * 0.58, -0.28, 0.0), (0.18, 0.64, 0.16), shell_red, par=leg_piv, rot=(0, 0, -side * 18))
                self._legs.append((leg_piv, side, idx_l * 1.9))

        # Two MASSIVE front melee pincer-claws (left & right articulated pivots)
        self.claw_l = Entity(parent=self.body_pivot, position=(-0.82, 0.72, 0.52))
        self.claw_r = Entity(parent=self.body_pivot, position=(0.82, 0.72, 0.52))
        for side, piv in ((-1, self.claw_l), (1, self.claw_r)):
            # Muscular crab forearm extending forward-outward
            part((side * 0.14, 0.02, 0.34), (0.28, 0.26, 0.64), shell_dark, par=piv, rot=(0, side * -18, 0))
            # Huge outer crusher claw + barnacle encrustation on claw back
            part((side * 0.10, 0.06, 0.84), (0.44, 0.42, 0.68), shell_red, par=piv, rot=(0, side * 10, 0))
            part((side * 0.22, 0.28, 0.78), (0.20, 0.16, 0.20), barnacle, par=piv)
            # Inner snapping pincer jaw
            part((-side * 0.12, 0.02, 0.92), (0.20, 0.26, 0.50), shell_ridge, par=piv, rot=(0, -side * 18, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(2.15, 0.03, 1.75),
            color=color.rgba32(14, 18, 22, 138),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.156, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.15, 0.011), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(255, 198, 174), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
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
            fall = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation_z = 180.0 * fall
            self.body_pivot.y = 0.65 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Heavy scuttling crab gait
        stride = math.sin(m.walk_phase * 1.4) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.055
        self.body_pivot.rotation_z = stride * 4.0
        for leg_piv, side, ph in self._legs:
            leg_sw = math.sin(m.walk_phase * 1.8 + ph) * m.speed_ratio
            leg_piv.rotation_y = leg_sw * 18.0 * side
            leg_piv.rotation_z = abs(leg_sw) * 10.0 * side

        # Crushing melee claw swings when attacking, menacing pincer bob when idle
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.34)) * math.pi)
            self.claw_l.rotation_y = 42.0 * p
            self.claw_r.rotation_y = -42.0 * p
            self.claw_l.rotation_x = -24.0 * p
            self.claw_r.rotation_x = -24.0 * p
        else:
            bob = math.sin(time_s * 3.2 + self._phase) * 8.0
            self.claw_l.rotation_y = -6.0 + bob * 0.4
            self.claw_r.rotation_y = 6.0 - bob * 0.4
            self.claw_l.rotation_x = -8.0 + bob
            self.claw_r.rotation_x = -8.0 - bob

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

        if show_ui and dist2 < 34.0 * 34.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 1.85, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.15 * ratio
                self.hp_fill.scale = (max(0.0001, fw), 0.011)
                self.hp_fill.position = (ux - (0.15 - fw) * 0.5, uy)
                lbl = f"{m.name}  {m.hp}/{m.max_hp}"
                if lbl != self._last_label:
                    self._last_label = lbl
                    self.label_text.text = lbl
                self.label_text.position = (ux, uy + 0.024)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)


class SeaHagVisual(_CompactHumanoidVisual):
    """Hunched, menacing pirate sea-witch extrapolated from PirateVisual: normal weathered skin tone,
    crooked hooked nose, sunken staring eyes with glowing red pinpoint pupils, jagged toothy grin,
    stringy scraggly locks, tattered dark shawl, pointed witch-tricorn hat, and glowing sea-lantern stave."""

    _HP_Y = 2.38
    _SHADOW_SZ = 0.84

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(176, 242, 224))
        skin = (214, 174, 138)       # Normal weathered human skin tone
        skin_shad = (176, 138, 108)  # Wrinkled brow / hooked nose / bony chin shadow
        blouse = (54, 34, 34)        # Dark shadowy collar/bodice
        coat = (30, 48, 52)          # Tattered dark sea-slate witch coat
        shawl = (66, 70, 64)         # Ragged charcoal-gray witch shawl draped over hunched shoulders
        coat_plum = (58, 28, 52)     # Dark plum-charcoal skirt panels
        coat_trim = (186, 146, 54)   # Tarnished pirate gold trim
        sash_red = (152, 34, 42)
        rope = (186, 162, 114)       # Coiled ship's hemp rope & netting
        kelp_dk = (44, 102, 56)      # Draped wet dark sea-kelp fronds
        kelp_lt = (78, 146, 74)      # Brighter mossy sea-kelp highlights
        barnacle = (212, 206, 186)   # Calcareous barnacles clinging to hat & coat
        barnacle_c = (62, 58, 52)
        starfish = (238, 118, 62)    # Clinging coral-orange starfish
        coral_pink = (228, 92, 112)  # Branching reef coral sprigs
        iron = (62, 68, 76)
        boot = (38, 30, 28)
        hair_straw = (168, 158, 122) # Scraggly stringy pale-straw/gray witch locks
        hair_dark = (122, 114, 88)
        hat_black = (24, 26, 34)
        socket_dark = (22, 18, 22)
        eye_white = (246, 244, 236)
        pupil_red = (255, 42, 42)
        tooth = (232, 228, 206)
        wood = (92, 68, 44)
        lantern = (76, 242, 224)

        # Two sturdy pirate sea-boots under flared tattered witch skirt
        self.leg_l.position = (-0.14, 0.62, 0.0)
        self.leg_r.position = (0.14, 0.62, 0.0)
        self._part((0.0, -0.20, 0.0), (0.16, 0.36, 0.16), coat_plum, par=self.leg_l)
        self._part((0.0, -0.46, 0.0), (0.18, 0.24, 0.18), boot, par=self.leg_l)
        self._part((0.0, -0.58, 0.05), (0.18, 0.09, 0.26), boot, par=self.leg_l)
        self._part((0.0, -0.20, 0.0), (0.16, 0.36, 0.16), coat_plum, par=self.leg_r)
        self._part((0.0, -0.46, 0.0), (0.18, 0.24, 0.18), boot, par=self.leg_r)
        self._part((0.0, -0.58, 0.05), (0.18, 0.09, 0.26), boot, par=self.leg_r)

        # Flared tattered pirate-witch skirt, hunched dark coat, ragged gray shawl, kelp drapes & sea life
        self._part((0.0, 0.44, 0.0), (0.58, 0.34, 0.42), coat)
        self._part((0.0, 0.30, 0.0), (0.64, 0.12, 0.46), coat_plum)
        self._part((0.0, 0.94, 0.0), (0.46, 0.58, 0.28), blouse)
        self._part((-0.16, 0.94, 0.0), (0.18, 0.60, 0.32), coat)
        self._part((0.16, 0.94, 0.0), (0.18, 0.60, 0.32), coat)
        self._part((0.0, 0.94, -0.11), (0.48, 0.60, 0.12), coat)
        # Hunched upper-back hump & ragged draped witch shawl
        self._part((0.0, 1.18, -0.10), (0.58, 0.24, 0.36), shawl, rot=(10, 0, 0))
        self._part((-0.26, 0.96, 0.06), (0.12, 0.48, 0.24), shawl, rot=(0, 0, 6))
        self._part((0.26, 0.96, 0.06), (0.12, 0.48, 0.24), shawl, rot=(0, 0, -6))
        # Hanging wet sea-kelp fronds draped over shoulders, hem & back
        self._kelp_strips: list[Entity] = []
        for kx, ky, kz, kh, kc in (
            (-0.30, 1.04, 0.12, 0.42, kelp_lt),
            (0.30, 0.98, 0.10, 0.38, kelp_dk),
            (-0.20, 0.42, 0.23, 0.36, kelp_dk),
            (0.16, 0.38, 0.23, 0.32, kelp_lt),
            (-0.14, 0.52, -0.22, 0.44, kelp_dk),
            (0.18, 0.48, -0.22, 0.40, kelp_lt),
        ):
            self._kelp_strips.append(self._part((kx, ky, kz), (0.09, kh, 0.06), kc, rot=(6, 0, kx * 14)))
        # Encrusted shoulder coral sprig, barnacles & tattered fishing-net apron strips
        self._part((-0.28, 1.24, -0.02), (0.09, 0.22, 0.09), coral_pink, rot=(8, 0, 24))
        self._part((-0.34, 1.32, 0.02), (0.07, 0.15, 0.07), coral_pink, rot=(0, 0, 42))
        self._part((0.26, 1.22, 0.04), (0.11, 0.09, 0.11), barnacle)
        self._part((0.26, 1.26, 0.04), (0.05, 0.04, 0.05), barnacle_c)
        self._part((-0.18, 0.36, 0.24), (0.24, 0.04, 0.03), rope, rot=(0, 0, 28))
        self._part((-0.18, 0.36, 0.24), (0.24, 0.04, 0.03), rope, rot=(0, 0, -28))
        # Coiled hemp rope + crimson sash + tarnished gold buckle & dangling rusted hook
        self._part((0.0, 0.68, 0.0), (0.50, 0.13, 0.34), sash_red)
        self._part((0.0, 0.72, 0.0), (0.53, 0.07, 0.36), rope, rot=(0, 0, 3))
        self._part((0.0, 0.68, 0.18), (0.13, 0.10, 0.04), coat_trim)
        self._part((0.26, 0.50, 0.16), (0.05, 0.18, 0.05), iron)
        self._part((0.29, 0.41, 0.16), (0.10, 0.05, 0.05), iron)

        # Menacing evil witch head jutting slightly forward from hunched shoulders
        self.head_pivot.position = (0.0, 1.24, 0.08)
        self._part((0.0, 0.22, 0.0), (0.38, 0.40, 0.36), skin, par=self.head_pivot)
        # Jutting bony chin & crooked hooked witch nose
        self._part((0.0, 0.03, 0.06), (0.20, 0.10, 0.18), skin_shad, par=self.head_pivot)
        self._part((0.0, 0.19, 0.22), (0.085, 0.15, 0.14), skin_shad, par=self.head_pivot, rot=(22, 0, 0))
        # Steeply angled menacing furrowed brows
        self._part((-0.095, 0.31, 0.192), (0.13, 0.04, 0.04), skin_shad, par=self.head_pivot, rot=(0, 0, -18))
        self._part((0.095, 0.31, 0.192), (0.13, 0.04, 0.04), skin_shad, par=self.head_pivot, rot=(0, 0, 18))
        # Wide sunken dark-rimmed staring eyes with stark white sclera & glowing red pinpoint pupils
        for sx in (-0.095, 0.095):
            self._part((sx, 0.25, 0.182), (0.125, 0.105, 0.03), socket_dark, par=self.head_pivot)
            self._part((sx, 0.25, 0.196), (0.095, 0.080, 0.025), eye_white, par=self.head_pivot, emissive=True)
            self._part((sx, 0.25, 0.210), (0.036, 0.036, 0.02), pupil_red, par=self.head_pivot, emissive=True)
        # Wide wicked grinning mouth with jagged uneven teeth
        self._part((0.0, 0.105, 0.184), (0.22, 0.085, 0.03), socket_dark, par=self.head_pivot)
        self._part((-0.065, 0.125, 0.198), (0.038, 0.036, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((0.005, 0.128, 0.198), (0.042, 0.038, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((0.068, 0.122, 0.198), (0.036, 0.032, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((-0.032, 0.082, 0.198), (0.034, 0.028, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((0.045, 0.080, 0.198), (0.036, 0.030, 0.02), tooth, par=self.head_pivot, emissive=True)

        # Scraggly stringy straw-gray witch hair tangled with wet kelp strands
        self._part((0.0, 0.14, -0.17), (0.42, 0.56, 0.12), hair_dark, par=self.head_pivot)
        self._part((-0.20, 0.04, 0.04), (0.08, 0.62, 0.10), hair_straw, par=self.head_pivot, rot=(6, 0, 4))
        self._part((0.20, 0.02, 0.04), (0.08, 0.64, 0.10), hair_straw, par=self.head_pivot, rot=(6, 0, -4))
        self._part((-0.16, 0.08, 0.11), (0.05, 0.48, 0.06), kelp_dk, par=self.head_pivot, rot=(8, 0, 3))
        self._part((0.16, 0.06, 0.11), (0.05, 0.50, 0.06), hair_dark, par=self.head_pivot, rot=(8, 0, -3))

        # Wide crooked pointed witch-tricorn hat encrusted with kelp, barnacles & a clinging starfish!
        self._part((0.0, 0.42, 0.0), (0.68, 0.06, 0.64), hat_black, par=self.head_pivot, rot=(-4, 0, 3))
        self._part((0.0, 0.48, 0.0), (0.40, 0.07, 0.38), coat_trim, par=self.head_pivot)
        self._part((0.0, 0.62, -0.02), (0.34, 0.24, 0.34), hat_black, par=self.head_pivot)
        self._part((0.0, 0.84, -0.06), (0.22, 0.24, 0.22), hat_black, par=self.head_pivot, rot=(-16, 0, 10))
        self._part((0.04, 1.02, -0.13), (0.11, 0.22, 0.11), hat_black, par=self.head_pivot, rot=(-28, 0, 16))
        # Starfish clinging to front-right of hat cone + barnacles + hanging hat-brim kelp
        self._part((0.14, 0.60, 0.18), (0.18, 0.055, 0.05), starfish, par=self.head_pivot, rot=(0, -14, 16))
        self._part((0.14, 0.60, 0.18), (0.055, 0.18, 0.05), starfish, par=self.head_pivot, rot=(0, -14, 16))
        self._part((-0.14, 0.58, 0.16), (0.10, 0.09, 0.08), barnacle, par=self.head_pivot)
        self._part((-0.14, 0.58, 0.20), (0.045, 0.045, 0.03), barnacle_c, par=self.head_pivot)
        self._part((-0.26, 0.30, 0.16), (0.07, 0.26, 0.05), kelp_lt, par=self.head_pivot, rot=(4, 0, 8))
        self._part((0.28, 0.28, 0.10), (0.07, 0.28, 0.05), kelp_dk, par=self.head_pivot, rot=(6, 0, -6))
        self._part((-0.16, 0.72, 0.06), (0.06, 0.18, 0.06), coral_pink, par=self.head_pivot, rot=(10, 0, 22))

        # Tattered sleeves, gnarled clawed left hand reaching forward, and crooked kelp-wrapped lantern stave
        self.arm_l.position = (-0.33, 1.14, 0.04)
        self.arm_r.position = (0.33, 1.14, 0.04)
        self._part((0.0, -0.20, 0.0), (0.14, 0.38, 0.14), coat, par=self.arm_l)
        self._part((0.0, -0.37, 0.0), (0.16, 0.08, 0.16), kelp_dk, par=self.arm_l)
        self._part((0.0, -0.46, 0.04), (0.12, 0.11, 0.15), skin, par=self.arm_l)
        self._part((0.0, -0.48, 0.14), (0.09, 0.04, 0.10), skin_shad, par=self.arm_l, rot=(25, 0, 0))  # clawed fingers

        self._part((0.0, -0.20, 0.0), (0.14, 0.38, 0.14), coat, par=self.arm_r)
        self._part((0.0, -0.37, 0.0), (0.16, 0.08, 0.16), shawl, par=self.arm_r)
        self._part((0.0, -0.46, 0.02), (0.12, 0.11, 0.12), skin, par=self.arm_r)
        # Crooked driftwood stave wrapped in kelp with hanging caged teal ship's lantern (POC #1/#2)
        self._part((0.0, -0.06, 0.24), (0.08, 1.62, 0.08), wood, par=self.arm_r)
        self._part((0.0, 0.22, 0.24), (0.11, 0.07, 0.11), kelp_lt, par=self.arm_r, rot=(18, 0, 24))
        self._part((0.0, 0.54, 0.24), (0.11, 0.07, 0.11), kelp_dk, par=self.arm_r, rot=(-16, 0, -22))
        self._part((0.0, 0.80, 0.32), (0.08, 0.08, 0.24), wood, par=self.arm_r)  # hooked shepherd's crook top
        self._lantern_piv = Entity(parent=self.arm_r, position=(0.0, 0.78, 0.42))
        self._part((0.0, -0.06, 0.0), (0.04, 0.12, 0.04), iron, par=self._lantern_piv)
        self._part((0.0, -0.14, 0.0), (0.22, 0.05, 0.22), iron, par=self._lantern_piv)
        self._part((0.0, -0.26, 0.0), (0.18, 0.22, 0.18), lantern, par=self._lantern_piv, emissive=True)
        self._part((0.0, -0.38, 0.0), (0.22, 0.05, 0.22), iron, par=self._lantern_piv)

    def _animate_custom(self, time_s: float, stride: float) -> None:
        # Distinct hunched witch posture with swaying kelp fronds & swinging sea-lantern!
        self.body_pivot.rotation_x = 13.5 + abs(stride) * 3.0
        self.head_pivot.rotation_x = -8.0 + math.sin(time_s * 2.4 + self._phase) * 3.0
        self._lantern_piv.rotation_z = math.sin(time_s * 3.1 + self._phase) * 11.0
        for idx_k, ks in enumerate(self._kelp_strips):
            ks.rotation_x = 6.0 + math.sin(time_s * 2.6 + self._phase + idx_k * 1.1) * 7.0
        if float(getattr(self.monster, "cast_anim_timer", 0.0)) <= 0.0:
            self.arm_l.rotation_x = -34.0 + math.sin(time_s * 2.6 + self._phase) * 7.0


class DrownedDeckhandVisual(_CompactHumanoidVisual):
    """Zombie pirate built directly from PirateVisual with ZombieVisual's gray-blue rotting skin,
    tattered salt-worn coat, wooden peg leg, crooked tricorn hat, and rusted steel Cutlass."""

    _HP_Y = 2.18
    _SHADOW_SZ = 0.80

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(176, 224, 218))
        # Exact ZombieVisual corpse-skin hues + salt-worn PirateVisual wardrobe
        skin = (118, 142, 152)
        skin_bruised = (86, 106, 120)
        rot_patch = (104, 126, 94)
        wound = (134, 56, 64)
        socket_dark = (22, 24, 30)
        eye_glow = (176, 232, 128)
        shirt = (158, 154, 138)
        coat = (34, 46, 58)
        coat_trim = (146, 122, 62)
        sash_faded = (128, 44, 48)
        pants = (48, 50, 54)
        boot = (38, 34, 34)
        peg_wood = (92, 66, 42)
        peg_tip = (58, 60, 64)
        hat_black = (28, 32, 36)
        beard = (54, 52, 48)
        blade_rust = (146, 152, 154)

        # LEFT LEG: PirateVisual's Wooden Peg Leg (waterlogged oak + rusted iron tip)
        self.leg_l.position = (-0.16, 0.62, 0.0)
        self._part((0.0, -0.14, 0.0), (0.18, 0.26, 0.18), pants, par=self.leg_l)
        self._part((0.0, -0.28, 0.0), (0.14, 0.07, 0.14), coat_trim, par=self.leg_l)
        self._part((0.0, -0.44, 0.0), (0.085, 0.30, 0.085), peg_wood, par=self.leg_l)
        self._part((0.0, -0.59, 0.0), (0.065, 0.07, 0.065), peg_tip, par=self.leg_l)

        # RIGHT LEG: Torn pirate pant leg exposing gray-blue zombie shin above sea-boot
        self.leg_r.position = (0.16, 0.62, 0.0)
        self._part((0.0, -0.14, 0.0), (0.18, 0.24, 0.18), pants, par=self.leg_r)
        self._part((0.0, -0.32, 0.0), (0.15, 0.16, 0.15), skin_bruised, par=self.leg_r)
        self._part((0.0, -0.46, 0.0), (0.20, 0.20, 0.20), boot, par=self.leg_r)
        self._part((0.0, -0.58, 0.05), (0.20, 0.09, 0.28), boot, par=self.leg_r)

        # Torso: tattered PirateVisual open coat & shirt with necrotic skin & chest wound
        self._part((0.0, 0.94, 0.0), (0.52, 0.62, 0.30), shirt)
        self._part((-0.18, 0.94, 0.0), (0.20, 0.64, 0.34), coat)
        self._part((0.18, 0.94, 0.0), (0.20, 0.64, 0.34), coat)
        self._part((0.0, 0.94, -0.12), (0.54, 0.64, 0.12), coat)
        self._part((0.08, 0.88, 0.16), (0.18, 0.18, 0.04), wound)
        self._part((-0.12, 1.00, 0.16), (0.16, 0.16, 0.04), rot_patch)
        self._part((0.0, 0.68, 0.0), (0.56, 0.13, 0.35), sash_faded)
        self._part((0.0, 0.68, 0.185), (0.14, 0.11, 0.04), coat_trim)

        # Left arm (torn sleeve exposing gray-blue zombie forearm & gnarled hand)
        self.arm_l.position = (-0.36, 1.18, 0.0)
        self._part((0.0, -0.14, 0.0), (0.16, 0.28, 0.16), coat, par=self.arm_l)
        self._part((0.0, -0.34, 0.0), (0.14, 0.20, 0.14), skin, par=self.arm_l)
        self._part((0.0, -0.48, 0.02), (0.14, 0.12, 0.14), skin_bruised, par=self.arm_l)

        # Right arm wielding PirateVisual's curved Cutlass (salt-pitted steel + tarnished guard)
        self.arm_r.position = (0.36, 1.18, 0.0)
        self._part((0.0, -0.18, 0.0), (0.16, 0.34, 0.16), coat, par=self.arm_r)
        self._part((0.0, -0.37, 0.0), (0.15, 0.10, 0.15), skin, par=self.arm_r)
        self._part((0.0, -0.48, 0.02), (0.14, 0.12, 0.14), skin_bruised, par=self.arm_r)
        self.sword_pivot = Entity(parent=self.arm_r, position=(0.0, -0.48, 0.08), rotation=(60, 0, 0))
        self._part((0.0, 0.04, 0.0), (0.06, 0.22, 0.06), beard, par=self.sword_pivot)
        self._part((0.0, 0.16, 0.03), (0.20, 0.06, 0.12), coat_trim, par=self.sword_pivot)
        self._part((0.0, 0.56, 0.0), (0.06, 0.74, 0.11), blade_rust, par=self.sword_pivot)
        self._part((0.0, 0.96, 0.04), (0.055, 0.22, 0.09), (168, 174, 176), par=self.sword_pivot, rot=(18, 0, 0))

        # Head: gray-blue zombie pirate face, sunken dark sockets, pale undead eye, eyepatch, ragged beard & crooked Tricorn Hat
        self.head_pivot.position = (0.0, 1.28, 0.0)
        self._part((0.0, 0.22, 0.0), (0.40, 0.40, 0.38), skin, par=self.head_pivot)
        self._part((-0.14, 0.18, 0.17), (0.10, 0.10, 0.05), rot_patch, par=self.head_pivot)
        self._part((0.0, 0.08, 0.04), (0.41, 0.15, 0.36), beard, par=self.head_pivot)
        self._part((-0.09, 0.24, 0.196), (0.10, 0.09, 0.03), hat_black, par=self.head_pivot)     # eyepatch
        self._part((0.0, 0.27, 0.194), (0.41, 0.03, 0.025), hat_black, par=self.head_pivot, rot=(0, 0, -10))
        self._part((0.09, 0.24, 0.194), (0.09, 0.08, 0.025), socket_dark, par=self.head_pivot)
        self._part((0.09, 0.24, 0.205), (0.055, 0.045, 0.02), eye_glow, par=self.head_pivot, emissive=True)
        # Faded bandana + crooked Tricorn Hat with dangling kelp
        self._part((0.0, 0.41, 0.0), (0.43, 0.07, 0.41), sash_faded, par=self.head_pivot)
        self._part((0.0, 0.47, 0.0), (0.64, 0.07, 0.58), hat_black, par=self.head_pivot, rot=(0, 0, 6))
        self._part((0.0, 0.58, -0.02), (0.44, 0.22, 0.40), hat_black, par=self.head_pivot, rot=(0, 0, 6))
        self._part((0.0, 0.54, 0.27), (0.46, 0.14, 0.06), coat_trim, par=self.head_pivot, rot=(-16, 0, 6))

    def _animate_custom(self, time_s: float, stride: float) -> None:
        # Subtle zombie forward hunch and uneven shambling sway
        self.body_pivot.rotation_x = 7.0 + abs(stride) * 3.5
        self.body_pivot.rotation_z = stride * 7.0


class KeepSapperVisual(_CompactHumanoidVisual):
    """Pint-sized Goblin Sapper extended from GoblinVisual (even smaller than standard Goblins):
    green skin, long pointed ears, snaggletooth grin, glowing golden-amber pyromaniac eyes,
    brass blast-goggles, oversized strapped black-powder keg, and a sizzling iron powder-bomb."""

    _HP_Y = 1.48
    _SHADOW_SZ = 0.56

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(255, 212, 134))
        self.body_pivot.scale = 0.80  # Smaller yet than regular Goblins!
        skin = (98, 166, 72)
        skin_shade = (76, 136, 54)
        apron_soot = (56, 48, 44)
        cloth_rag = (96, 72, 50)
        leather = (78, 52, 34)
        keg_wood = (126, 78, 42)
        iron = (64, 68, 76)
        brass = (204, 158, 56)
        goggle_lens = (146, 224, 242)
        amber_eye = (255, 206, 42)    # Distinct bright golden-amber eyes (vs regular Goblin's red)
        ivory = (234, 226, 206)
        spark = (255, 168, 42)

        # Short agile Goblin legs with soot-stained cloth wraps & bare goblin feet
        self.leg_l.position = (-0.12, 0.36, 0.0)
        self.leg_r.position = (0.12, 0.36, 0.0)
        for lp in (self.leg_l, self.leg_r):
            self._part((0.0, -0.14, 0.0), (0.13, 0.24, 0.13), cloth_rag, par=lp)
            self._part((0.0, -0.28, 0.0), (0.11, 0.10, 0.11), skin_shade, par=lp)
            self._part((0.0, -0.34, 0.05), (0.13, 0.07, 0.20), skin, par=lp)

        # Hunched goblin torso in soot-smudged leather sapper apron + crossed bandolier straps
        self._part((0.0, 0.56, 0.0), (0.40, 0.40, 0.26), apron_soot)
        self._part((0.0, 0.42, 0.0), (0.43, 0.08, 0.29), leather)
        self._part((0.0, 0.58, 0.138), (0.09, 0.38, 0.03), leather, rot=(0, 0, 28))
        self._part((0.0, 0.58, 0.138), (0.09, 0.38, 0.03), leather, rot=(0, 0, -28))

        # Oversized iron-banded black-powder keg strapped to his tiny back + hemp fuse & sputtering spark!
        self._part((0.0, 0.68, -0.28), (0.44, 0.52, 0.36), keg_wood)
        self._part((0.0, 0.84, -0.28), (0.47, 0.06, 0.39), iron)
        self._part((0.0, 0.52, -0.28), (0.47, 0.06, 0.39), iron)
        self._part((0.0, 0.98, -0.28), (0.045, 0.14, 0.045), (186, 166, 126), rot=(12, 0, -14))
        self._keg_spark = self._part((0.02, 1.07, -0.27), (0.10, 0.10, 0.10), spark, emissive=True)

        # Left wiry green goblin arm
        self.arm_l.position = (-0.26, 0.70, 0.0)
        self._part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_l)
        self._part((0.0, -0.26, 0.0), (0.125, 0.08, 0.125), leather, par=self.arm_l)
        self._part((0.0, -0.34, 0.02), (0.11, 0.09, 0.12), skin_shade, par=self.arm_l)

        # Right wiry green goblin arm clutching a lit round iron powder-bomb with aggressive sputtering fuse!
        self.arm_r.position = (0.26, 0.70, 0.0)
        self._part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_r)
        self._part((0.0, -0.26, 0.0), (0.125, 0.08, 0.125), leather, par=self.arm_r)
        self._part((0.0, -0.34, 0.02), (0.11, 0.09, 0.12), skin_shade, par=self.arm_r)
        self._part((0.0, -0.44, 0.14), (0.24, 0.24, 0.24), (36, 38, 44), par=self.arm_r)
        self._part((0.0, -0.30, 0.14), (0.09, 0.06, 0.09), iron, par=self.arm_r)
        self._part((0.02, -0.21, 0.15), (0.04, 0.14, 0.04), (192, 172, 130), par=self.arm_r, rot=(14, 0, -18))
        self._bomb_spark = self._part((0.04, -0.13, 0.17), (0.11, 0.11, 0.11), (255, 246, 178), par=self.arm_r, emissive=True)
        self._bomb_ember_a = self._part((0.04, -0.10, 0.17), (0.055, 0.055, 0.055), (255, 118, 32), par=self.arm_r, emissive=True)
        self._bomb_ember_b = self._part((0.04, -0.10, 0.17), (0.050, 0.050, 0.050), (255, 224, 72), par=self.arm_r, emissive=True)
        self._fuse_palette = (
            color.rgb32(255, 252, 214),  # white-hot flare
            color.rgb32(255, 214, 58),   # bright yellow spark
            color.rgb32(255, 96, 26),    # hot orange sputter
            color.rgb32(196, 38, 18),    # brief dim ember dip
        )

        # Expressive GoblinVisual head: green skin, pointed nose, snaggletooth, long ears, amber eyes & brass blast-goggles!
        self.head_pivot.position = (0.0, 0.78, 0.03)
        self._part((0.0, 0.18, 0.0), (0.38, 0.34, 0.36), skin, par=self.head_pivot)
        self._part((0.0, 0.25, 0.18), (0.34, 0.06, 0.05), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.15, 0.21), (0.08, 0.08, 0.10), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.07, 0.182), (0.20, 0.05, 0.03), (32, 24, 24), par=self.head_pivot)
        self._part((0.05, 0.09, 0.192), (0.04, 0.05, 0.03), ivory, par=self.head_pivot)
        self._part((-0.05, 0.09, 0.192), (0.035, 0.045, 0.03), ivory, par=self.head_pivot)
        # Bright golden-amber pyromaniac eyes
        self._part((-0.09, 0.20, 0.186), (0.075, 0.060, 0.03), amber_eye, par=self.head_pivot, emissive=True)
        self._part((0.09, 0.20, 0.186), (0.075, 0.060, 0.03), amber_eye, par=self.head_pivot, emissive=True)
        # Long pointed Goblin ears
        self._part((-0.27, 0.21, -0.02), (0.20, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, -14, 18))
        self._part((-0.41, 0.26, -0.05), (0.14, 0.055, 0.055), skin_shade, par=self.head_pivot, rot=(0, -18, 22))
        self._part((0.27, 0.21, -0.02), (0.20, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, 14, -18))
        self._part((0.41, 0.26, -0.05), (0.14, 0.055, 0.055), skin_shade, par=self.head_pivot, rot=(0, 18, -22))
        # Brass demolitionist goggles pushed up onto his forehead
        self._part((0.0, 0.31, 0.0), (0.41, 0.07, 0.39), leather, par=self.head_pivot)
        self._part((-0.09, 0.32, 0.20), (0.12, 0.11, 0.06), brass, par=self.head_pivot)
        self._part((0.09, 0.32, 0.20), (0.12, 0.11, 0.06), brass, par=self.head_pivot)
        self._part((-0.09, 0.32, 0.225), (0.07, 0.065, 0.03), goggle_lens, par=self.head_pivot, emissive=True)
        self._part((0.09, 0.32, 0.225), (0.07, 0.065, 0.03), goggle_lens, par=self.head_pivot, emissive=True)

    def _animate_custom(self, time_s: float, stride: float) -> None:
        # Aggressive high-frequency (~16 Hz) sputtering explosive fuse flicker + popping sparks!
        tick = int((time_s + self._phase) * 16.0)
        h1 = (tick * 37 + 13) % 7
        flare = h1 in (0, 2, 5)
        dip = h1 == 3
        self._bomb_spark.color = self._fuse_palette[0 if flare else (3 if dip else (1 if h1 % 2 == 0 else 2))]
        s1 = 0.155 if flare else (0.055 if dip else 0.105)
        self._bomb_spark.scale = (s1, s1, s1)
        self._bomb_spark.rotation = (tick * 47.0, tick * 71.0, 0.0)

        # Two fast-popping sparks shooting off the bomb fuse tip
        u_a = ((time_s * 5.6 + self._phase) % 1.0)
        u_b = ((time_s * 6.8 + self._phase + 0.47) % 1.0)
        self._bomb_ember_a.position = (0.04 + math.sin(tick * 1.9) * 0.10 * u_a, -0.12 + 0.22 * u_a, 0.17 + 0.08 * u_a)
        sa = max(0.015, 0.068 * (1.0 - u_a))
        self._bomb_ember_a.scale = (sa, sa, sa)
        self._bomb_ember_b.position = (0.04 - math.cos(tick * 2.3) * 0.11 * u_b, -0.12 + 0.19 * u_b, 0.17 - 0.07 * u_b)
        sb = max(0.015, 0.060 * (1.0 - u_b))
        self._bomb_ember_b.scale = (sb, sb, sb)

        # Secondary rapid sputter on the backpack powder keg fuse
        h2 = ((tick + 3) * 29 + 7) % 5
        self._keg_spark.color = self._fuse_palette[0 if h2 == 0 else (3 if h2 == 4 else 2)]
        s2 = 0.135 if h2 == 0 else (0.050 if h2 == 4 else 0.090)
        self._keg_spark.scale = (s2, s2, s2)
        self._keg_spark.rotation = (tick * 53.0, -tick * 61.0, 0.0)


class BannerShamanVisual(_CompactHumanoidVisual):
    """Orc witch-doctor & elemental shaman extended from OrcVisual: dark-green Orc physique with tusks
    and tribal war-paint, draped in tiger-striped animal furs, antler-and-feather headdress, bone fetishes,
    and a gnarled elemental nature totem-banner staff."""

    _HP_Y = 2.85
    _SHADOW_SZ = 1.12

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(178, 244, 174))
        # Exact OrcVisual dark forest-green skin + animal-fur & elemental witch-doctor palette
        skin = (52, 102, 46)
        skin_shade = (38, 78, 34)
        ivory = (238, 230, 210)
        tiger_fur = (214, 134, 48)
        tiger_dark = (28, 24, 22)
        wolf_fur = (138, 128, 112)
        leather = (74, 48, 34)
        wood = (76, 52, 34)
        feather_red = (196, 48, 42)
        feather_teal = (54, 188, 168)
        war_paint = (232, 234, 222)
        spirit_amber = (255, 198, 62)
        spirit_teal = (82, 244, 212)

        # Heavy Orc legs (~0.72u) wrapped in hide leggings & fur-trimmed boots
        self.leg_l.position = (-0.21, 0.72, 0.0)
        self.leg_r.position = (0.21, 0.72, 0.0)
        for lp in (self.leg_l, self.leg_r):
            self._part((0.0, -0.22, 0.0), (0.24, 0.42, 0.24), leather, par=lp)
            self._part((0.0, -0.44, 0.0), (0.27, 0.14, 0.27), wolf_fur, par=lp)
            self._part((0.0, -0.58, 0.0), (0.25, 0.20, 0.25), leather, par=lp)
            self._part((0.0, -0.68, 0.06), (0.27, 0.12, 0.34), (58, 40, 28), par=lp)

        # Broad muscular Orc torso with diagonal tiger-pelt sash, tiger-striped fur cloak & bone-tooth necklace
        self._part((0.0, 1.12, 0.0), (0.76, 0.72, 0.46), skin)
        # Diagonal tiger-pelt vest & bold black tiger stripes across chest and back
        self._part((0.0, 1.16, 0.0), (0.80, 0.54, 0.50), tiger_fur)
        self._part((-0.18, 1.28, 0.255), (0.24, 0.07, 0.03), tiger_dark, rot=(0, 0, -14))
        self._part((0.16, 1.14, 0.255), (0.26, 0.07, 0.03), tiger_dark, rot=(0, 0, 12))
        self._part((-0.12, 1.00, 0.255), (0.22, 0.06, 0.03), tiger_dark, rot=(0, 0, -10))
        # Draped tiger-pelt back cloak with stripes
        self._part((0.0, 0.88, -0.27), (0.68, 0.92, 0.08), tiger_fur, rot=(6, 0, 0))
        self._part((0.0, 1.08, -0.31), (0.52, 0.08, 0.03), tiger_dark, rot=(6, 0, 0))
        self._part((0.0, 0.82, -0.31), (0.56, 0.08, 0.03), tiger_dark, rot=(6, 0, 0))
        self._part((0.0, 0.58, -0.31), (0.48, 0.08, 0.03), tiger_dark, rot=(6, 0, 0))
        # Thick wolf-fur mantle & bone-tooth witch-doctor necklace across collar
        self._part((0.0, 1.44, 0.0), (0.88, 0.16, 0.56), wolf_fur)
        for nx in (-0.22, -0.08, 0.08, 0.22):
            self._part((nx, 1.32, 0.27), (0.06, 0.14, 0.05), ivory, rot=(0, 0, nx * 35))
        # Leather war-belt, bone fetish totem buckle & tiger-fur shaman loincloth tabard
        self._part((0.0, 0.78, 0.0), (0.82, 0.14, 0.52), leather)
        self._part((0.0, 0.78, 0.27), (0.18, 0.16, 0.06), ivory)
        self._part((0.0, 0.56, 0.23), (0.44, 0.36, 0.08), tiger_fur)
        self._part((0.0, 0.56, 0.275), (0.34, 0.06, 0.03), tiger_dark)
        self._part((0.0, 0.44, 0.275), (0.30, 0.06, 0.03), tiger_dark)

        # Left Orc arm with fur shoulder-pelt, braided bone bracer & glowing elemental focus stone
        self.arm_l.position = (-0.50, 1.40, 0.0)
        self._part((-0.02, 0.04, 0.0), (0.32, 0.24, 0.36), tiger_fur, par=self.arm_l, rot=(0, 0, 10))
        self._part((-0.02, 0.08, 0.18), (0.24, 0.07, 0.04), tiger_dark, par=self.arm_l, rot=(0, 0, 10))
        self._part((0.0, -0.24, 0.0), (0.22, 0.36, 0.22), skin, par=self.arm_l)
        self._part((0.0, -0.46, 0.0), (0.25, 0.18, 0.25), leather, par=self.arm_l)
        self._part((0.0, -0.46, 0.13), (0.14, 0.08, 0.05), ivory, par=self.arm_l)
        self._part((0.0, -0.60, 0.03), (0.20, 0.14, 0.20), skin_shade, par=self.arm_l)
        self._part((0.0, -0.66, 0.14), (0.16, 0.16, 0.16), spirit_teal, par=self.arm_l, emissive=True)

        # Right Orc arm with fur pauldron, bone bracer & towering elemental totem-banner staff
        self.arm_r.position = (0.50, 1.40, 0.0)
        self._part((0.02, 0.04, 0.0), (0.32, 0.24, 0.36), tiger_fur, par=self.arm_r, rot=(0, 0, -10))
        self._part((0.02, 0.08, 0.18), (0.24, 0.07, 0.04), tiger_dark, par=self.arm_r, rot=(0, 0, -10))
        self._part((0.0, -0.24, 0.0), (0.22, 0.36, 0.22), skin, par=self.arm_r)
        self._part((0.0, -0.46, 0.0), (0.25, 0.18, 0.25), leather, par=self.arm_r)
        self._part((0.0, -0.60, 0.03), (0.20, 0.14, 0.20), skin_shade, par=self.arm_r)

        # Gnarled elemental totem-banner staff (carved horn crossbeam, fur-trimmed elemental banner & floating spirit orb)
        self._part((0.0, 0.14, 0.24), (0.10, 2.45, 0.10), wood, par=self.arm_r)
        self._part((0.0, 1.18, 0.24), (0.86, 0.11, 0.11), ivory, par=self.arm_r)
        self._part((-0.40, 1.32, 0.24), (0.09, 0.28, 0.09), feather_teal, par=self.arm_r, rot=(0, 0, 18))
        self._part((0.40, 1.32, 0.24), (0.09, 0.28, 0.09), feather_red, par=self.arm_r, rot=(0, 0, -18))
        self._banner_cloth = self._part((0.0, 0.70, 0.24), (0.64, 0.88, 0.06), tiger_fur, par=self.arm_r)
        self._part((0.0, 0.74, 0.28), (0.26, 0.26, 0.04), spirit_teal, par=self.arm_r, emissive=True)
        self._totem_orb = self._part((0.0, 1.48, 0.24), (0.24, 0.24, 0.24), spirit_amber, par=self.arm_r, emissive=True)

        # OrcVisual head: dark green skin, heavy brow, lower tusks, pointed ears, tribal war-paint & beast-antler headdress!
        self.head_pivot.position = (0.0, 1.50, 0.04)
        self._part((0.0, 0.26, 0.0), (0.48, 0.46, 0.46), skin, par=self.head_pivot)
        self._part((0.0, 0.35, 0.23), (0.46, 0.09, 0.07), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.10, 0.06), (0.44, 0.16, 0.42), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.12, 0.275), (0.28, 0.05, 0.03), (26, 20, 22), par=self.head_pivot)
        # Prominent Orc lower tusks
        self._part((-0.12, 0.18, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        self._part((0.12, 0.18, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        # Tribal white war-paint streaks across cheekbones & glowing elemental amber eyes
        self._part((-0.14, 0.21, 0.236), (0.12, 0.035, 0.025), war_paint, par=self.head_pivot, rot=(0, 0, -14))
        self._part((0.14, 0.21, 0.236), (0.12, 0.035, 0.025), war_paint, par=self.head_pivot, rot=(0, 0, 14))
        self._part((-0.12, 0.28, 0.238), (0.085, 0.055, 0.03), spirit_amber, par=self.head_pivot, emissive=True)
        self._part((0.12, 0.28, 0.238), (0.085, 0.055, 0.03), spirit_amber, par=self.head_pivot, emissive=True)
        # Pointed Orc ears
        self._part((-0.28, 0.28, -0.02), (0.11, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, -10, 14))
        self._part((0.28, 0.28, -0.02), (0.11, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, 10, -14))
        # Tiger-pelt witch-doctor headdress with curved antlers & spirit feathers
        self._part((0.0, 0.48, -0.02), (0.54, 0.18, 0.52), tiger_fur, par=self.head_pivot)
        self._part((0.0, 0.50, 0.25), (0.36, 0.07, 0.04), tiger_dark, par=self.head_pivot)
        self._part((-0.26, 0.66, 0.02), (0.09, 0.34, 0.09), ivory, par=self.head_pivot, rot=(10, 0, 28))
        self._part((0.26, 0.66, 0.02), (0.09, 0.34, 0.09), ivory, par=self.head_pivot, rot=(10, 0, -28))
        self._part((-0.10, 0.68, -0.06), (0.08, 0.30, 0.06), feather_teal, par=self.head_pivot, rot=(-12, 0, 10))
        self._part((0.10, 0.70, -0.06), (0.08, 0.34, 0.06), feather_red, par=self.head_pivot, rot=(-12, 0, -10))

    def _animate_custom(self, time_s: float, stride: float) -> None:
        self._banner_cloth.rotation_x = math.sin(time_s * 3.8 + self._phase) * 9.0
        self._totem_orb.rotation_y = time_s * 95.0
        self._totem_orb.y = 1.48 + math.sin(time_s * 3.2 + self._phase) * 0.05


class PetrifiedGolemVisual(_CompactHumanoidVisual):
    """Towering sandstone-and-petrified-wood monolith colossus with glowing golden-amber resin core,
    mineral shoulder crags, amber crystal knuckles, and heavy seismic boulder fists."""

    _HP_Y = 3.05
    _SHADOW_SZ = 1.48

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(255, 224, 152))
        self.body_pivot.scale = 1.28
        stone_mid = (158, 138, 114)    # Weathered badlands sandstone
        stone_dk = (112, 96, 80)       # Deep fossilized bark/shale
        stone_lt = (192, 174, 146)     # Pale sun-bleached limestone strata
        bark_red = (138, 86, 62)       # Reddish petrified-wood bands
        amber_glow = (255, 192, 54)    # Glowing fossilized resin core & rune fissures
        amber_hot = (255, 236, 138)

        # Massive pillar-like stone legs with stratified knee slabs
        self.leg_l.position = (-0.28, 0.72, 0.0)
        self.leg_r.position = (0.28, 0.72, 0.0)
        for side, lp in ((-1, self.leg_l), (1, self.leg_r)):
            self._part((0.0, -0.22, 0.0), (0.34, 0.44, 0.36), stone_dk, par=lp)
            self._part((0.0, -0.34, 0.16), (0.28, 0.18, 0.10), stone_lt, par=lp)
            self._part((0.0, -0.54, 0.02), (0.36, 0.28, 0.42), stone_mid, par=lp)
            self._part((side * 0.14, -0.46, 0.0), (0.08, 0.26, 0.10), bark_red, par=lp)

        # Hulking asymmetric monolithic torso with cracked glowing amber resin heart
        self._part((0.0, 1.18, 0.0), (0.98, 0.90, 0.62), stone_mid)
        self._part((0.0, 0.80, 0.0), (0.76, 0.24, 0.48), stone_dk)
        self._part((-0.30, 1.32, 0.10), (0.44, 0.48, 0.56), stone_lt, rot=(6, 8, -8))
        self._part((0.32, 1.24, -0.04), (0.42, 0.44, 0.54), bark_red, rot=(-6, -10, 8))
        # Recessed dark chest fissure with glowing pulsing golden-amber fossilized resin core
        self._part((0.0, 1.18, 0.30), (0.36, 0.34, 0.06), (48, 36, 28))
        self._amber_core = self._part((0.0, 1.18, 0.33), (0.24, 0.24, 0.08), amber_glow, rot=(0, 0, 45), emissive=True)
        self._part((0.0, 1.18, 0.36), (0.12, 0.12, 0.06), amber_hot, rot=(0, 0, 45), emissive=True)
        # Jagged amber crystal spire jutting out of left shoulder crag
        self._part((-0.44, 1.66, -0.06), (0.16, 0.44, 0.16), amber_glow, rot=(-12, 18, 22), emissive=True)
        self._part((-0.32, 1.58, -0.14), (0.12, 0.28, 0.12), amber_hot, rot=(-18, -10, 12), emissive=True)
        # Petrified rock dorsal ridge along back
        self._part((0.0, 1.32, -0.34), (0.56, 0.62, 0.22), stone_dk, rot=(12, 0, 0))

        # Low-set chiseled monolith head framed by heavy brow slab & glowing amber rune eyes
        self.head_pivot.position = (0.0, 1.56, 0.12)
        self._part((0.0, 0.22, 0.0), (0.48, 0.44, 0.46), stone_dk, par=self.head_pivot)
        self._part((0.0, 0.36, 0.06), (0.54, 0.14, 0.48), stone_lt, par=self.head_pivot)
        self._part((-0.12, 0.22, 0.24), (0.11, 0.065, 0.04), amber_hot, par=self.head_pivot, emissive=True)
        self._part((0.12, 0.22, 0.24), (0.11, 0.065, 0.04), amber_hot, par=self.head_pivot, emissive=True)

        # Massive boulder arms with amber veins & colossal stone-slab fists
        self.arm_l.position = (-0.66, 1.46, 0.0)
        self.arm_r.position = (0.66, 1.46, 0.0)
        for side, ap in ((-1, self.arm_l), (1, self.arm_r)):
            self._part((side * 0.04, 0.04, 0.0), (0.36, 0.34, 0.38), stone_lt, par=ap, rot=(0, 0, -side * 10))
            self._part((0.0, -0.32, 0.0), (0.30, 0.50, 0.30), stone_mid, par=ap)
            self._part((side * 0.14, -0.32, 0.06), (0.06, 0.36, 0.08), amber_glow, par=ap, emissive=True)
            # Huge boulder fist + jagged amber knuckle spikes
            self._part((0.0, -0.74, 0.06), (0.42, 0.40, 0.44), stone_dk, par=ap)
            self._part((0.0, -0.82, 0.28), (0.28, 0.14, 0.10), amber_glow, par=ap, emissive=True)

    def _animate_custom(self, time_s: float, stride: float) -> None:
        pulse = 1.0 + 0.14 * math.sin(time_s * 3.4 + self._phase)
        self._amber_core.scale = (0.24 * pulse, 0.24 * pulse, 0.08)


class DreadSkullVisual:
    """Oversized disembodied floating skull (~skeleton height) with no body, sculpted bone cranium,
    void-violet crack veins, glowing eye sockets, hinged fanged jawbone, and orbiting shadow wisps."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.21
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing = False

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.skull_pivot = Entity(parent=self.root, position=(0.0, 1.32, 0.0))
        self.jaw_pivot = Entity(parent=self.skull_pivot, position=(0.0, -0.34, -0.06))

        bone_lt = (232, 224, 202)      # Sun-bleached ivory cranium
        bone_mid = (196, 184, 158)     # Aged bone shading
        bone_dk = (146, 134, 112)      # Deep cranial recesses & sutures
        socket_dk = (18, 12, 24)       # Abyssal eye/nose/mouth void
        void_violet = (158, 62, 244)   # Entropic shadow magic glow
        void_hot = (232, 132, 255)     # Bright eye/cast core
        fang_white = (246, 242, 228)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False) -> Entity:
            e = Entity(
                parent=self.skull_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Oversized sculpted cranium (~1.55u tall overall — equivalent to a full skeleton!)
        part((0.0, 0.14, 0.0), (1.02, 0.88, 1.02), bone_lt)          # Main cranium block
        part((0.0, 0.62, -0.04), (0.84, 0.22, 0.86), bone_mid)       # Rounded parietal crown
        part((0.0, 0.18, -0.44), (0.86, 0.66, 0.24), bone_mid)       # Occipital backplate
        part((0.0, 0.34, 0.44), (1.08, 0.18, 0.26), bone_lt)         # Heavy overhanging brow ridge
        # Sculpted cheekbones & hollow temple recesses
        part((0.0, -0.10, 0.28), (1.10, 0.28, 0.56), bone_mid)
        for side in (-1, 1):
            part((side * 0.52, 0.14, 0.12), (0.10, 0.42, 0.44), bone_dk)  # Sunken temporal fossae
            part((side * 0.44, -0.14, 0.46), (0.24, 0.22, 0.22), bone_lt) # Cheekbone flare

        # Glowing void-violet entropic fracture cracks across the forehead & temples
        part((0.04, 0.48, 0.52), (0.06, 0.28, 0.04), void_violet, rot=(0, 0, 14), emissive=True)
        part((-0.14, 0.54, 0.51), (0.045, 0.18, 0.04), void_violet, rot=(0, 0, -24), emissive=True)
        part((0.48, 0.30, 0.22), (0.05, 0.26, 0.05), void_violet, rot=(18, 0, 0), emissive=True)

        # Deep cavernous eye sockets + pulsing entropic violet eyes
        self._eyes: list[Entity] = []
        for sx in (-0.25, 0.25):
            part((sx, 0.14, 0.50), (0.28, 0.26, 0.10), socket_dk)
            eye = part((sx, 0.14, 0.54), (0.14, 0.12, 0.06), void_hot, emissive=True)
            self._eyes.append(eye)

        # Inverted-heart nasal cavity & protruding upper jaw with jagged fangs
        part((0.0, -0.05, 0.53), (0.14, 0.20, 0.08), socket_dk)
        part((0.0, -0.26, 0.36), (0.68, 0.24, 0.44), bone_lt)        # Upper maxilla
        part((0.0, -0.34, 0.26), (0.58, 0.16, 0.40), socket_dk)      # Dark interior maw
        for tx in (-0.24, -0.12, 0.0, 0.12, 0.24):
            th = 0.13 if abs(tx) > 0.18 else 0.09
            part((tx, -0.40, 0.55), (0.075, th, 0.075), fang_white)

        # Hinged lower jawbone (drops open when casting Archmage's Entropic Decay!)
        part((0.0, -0.16, 0.28), (0.66, 0.18, 0.54), bone_mid, par=self.jaw_pivot)
        for side in (-1, 1):
            part((side * 0.30, 0.02, 0.08), (0.12, 0.32, 0.18), bone_dk, par=self.jaw_pivot)
        for tx in (-0.20, -0.07, 0.07, 0.20):
            part((tx, -0.03, 0.52), (0.07, 0.09, 0.07), fang_white, par=self.jaw_pivot)

        # Orbiting nebulous void-shadow wisps drifting around the floating skull
        self._wisps: list[tuple[Entity, float, float, float]] = []
        for i in range(4):
            ang = i * (math.tau / 4.0)
            wcol = (132, 46, 214, 185) if i % 2 == 0 else (26, 14, 42, 200)
            w = Entity(
                parent=self.skull_pivot,
                model="cube",
                scale=(0.18, 0.18, 0.18),
                rotation=(25, 45, 15),
                color=color.rgba32(*wcol),
                shader=unlit_shader,
                unlit=True,
            )
            self._wisps.append((w, ang, 0.84 + (i % 2) * 0.16, -0.12 + (i % 3) * 0.24))

        # Shadow aura beneath the floating skull
        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.12, 0.03, 1.12),
            color=color.rgba32(28, 14, 44, 150),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(
                parent=ui_root,
                text=monster.name,
                origin=(0, -0.5),
                scale=0.68,
                color=color.rgb32(216, 168, 255),
                enabled=False,
            ),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx_c = m.x - px
        dz_c = m.z - pz
        dist2 = dx_c * dx_c + dz_c * dz_c
        if dist2 > 130.0 * 130.0:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            collapse = max(0.05, 1.0 - min(1.0, m.death_timer / 0.55))
            self.skull_pivot.scale = (collapse, collapse, collapse)
            self.skull_pivot.y = 1.32 * collapse
            self.skull_pivot.rotation_y = m.death_timer * 240.0
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        bob = math.sin(time_s * 2.5 + self._phase) * 0.16
        tilt = math.sin(time_s * 1.8 + self._phase) * 5.0
        self.skull_pivot.position = (0.0, 1.32 + bob, 0.0)
        self.skull_pivot.rotation = (math.cos(time_s * 1.4 + self._phase) * 4.0, 0.0, tilt)

        # Articulated jaw drops wide open when casting Entropic Decay or snapping in melee
        casting = getattr(m, "cast_flash_timer", 0.0) > 0.0
        jaw_open = 34.0 if casting else (24.0 * math.sin(m.attack_swing_timer * 12.0) if m.attack_swing_timer > 0.0 else 5.0 + 3.5 * math.sin(time_s * 3.0 + self._phase))
        self.jaw_pivot.rotation_x = max(0.0, jaw_open)

        # Pulsing void-violet eyes (bright flare during cast)
        eye_p = 1.35 if casting else (0.92 + 0.16 * math.sin(time_s * 5.2 + self._phase))
        for eye in self._eyes:
            eye.scale = (0.14 * eye_p, 0.12 * eye_p, 0.06)
            eye.color = color.rgb32(255, 210, 255) if casting else color.rgb32(216, 102, 255)

        # Swirling shadow wisps orbiting the skull
        for w, base_ang, rad, wy in self._wisps:
            ang = base_ang + time_s * 1.35
            w.position = (math.cos(ang) * rad, wy + math.sin(time_s * 3.1 + base_ang) * 0.10, math.sin(ang) * rad)
            w.rotation = (time_s * 85.0, time_s * 115.0, time_s * 65.0)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 2.38 + bob, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.14 * ratio
                self.hp_fill.scale = (max(0.001, fw), 0.010)
                self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
                self.label_text.position = (ux, uy + 0.014)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.hp_bg)
        destroy(self.hp_fill)
        destroy(self.label_text)


class CandelabraWraithVisual:
    """Floating tarnished-brass gothic candelabra topped with 5 crooked melted beeswax tapers
    whose spectral pale-teal/violet flames visibly snuff out one by one as spells are cast."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.23
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing = False

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 1.18, 0.0))

        brass_dk = (84, 66, 34)
        brass_mid = (128, 102, 50)
        brass_lt = (168, 136, 66)
        wax_col = (232, 214, 168)
        wax_drip = (218, 194, 138)
        wick_col = (24, 20, 18)
        spectral_outer = (96, 224, 214)
        spectral_core = (228, 252, 255)
        spectral_violet = (158, 78, 236)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False, alpha: int | None = None) -> Entity:
            col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Ornate tapered tarnished-brass gothic central stem & turned collars
        part((0.0, -0.32, 0.0), (0.10, 0.88, 0.10), brass_dk)
        part((0.0, -0.74, 0.0), (0.28, 0.10, 0.28), brass_mid, rot=(0, 45, 0))
        part((0.0, -0.44, 0.0), (0.18, 0.09, 0.18), brass_lt)
        part((0.0, 0.04, 0.0), (0.22, 0.16, 0.22), brass_mid, rot=(0, 45, 0))
        # Spectral violet core eye pulsing in the central brass hub
        self._core_eye = part((0.0, 0.04, 0.12), (0.10, 0.10, 0.06), spectral_violet, rot=(0, 0, 45), emissive=True)

        # Curved branching brass arms holding 5 drip saucers (ordered outer -> inner -> center crown)
        # Index 4 (center crown) stays lit the longest!
        arm_specs = (
            (-0.56, 0.22, 0.08, 0.40, 4.0, -9.5),   # 0: far-left
            (0.56, 0.22, -0.08, 0.42, -5.0, 10.0),  # 1: far-right
            (-0.28, 0.34, -0.10, 0.46, 6.0, -6.5),  # 2: mid-left
            (0.28, 0.34, 0.10, 0.45, -4.5, 7.0),    # 3: mid-right
            (0.0, 0.46, 0.0, 0.56, 2.0, -3.0),      # 4: tall central crown
        )
        # Branching crossbar arms connecting stem to outer cups
        part((-0.28, 0.08, 0.02), (0.58, 0.06, 0.06), brass_dk, rot=(0, 0, 14))
        part((0.28, 0.08, -0.02), (0.58, 0.06, 0.06), brass_dk, rot=(0, 0, -14))
        part((-0.14, 0.22, -0.04), (0.30, 0.055, 0.055), brass_mid, rot=(0, 0, 22))
        part((0.14, 0.22, 0.04), (0.30, 0.055, 0.055), brass_mid, rot=(0, 0, -22))

        self._candle_flames: list[tuple[Entity, Entity, Entity, float]] = []
        for i, (ax, ay, az, ch, rx, rz) in enumerate(arm_specs):
            # Ornate brass drip saucer & cup
            part((ax, ay, az), (0.19, 0.04, 0.19), brass_lt, rot=(0, 45, 0))
            part((ax, ay + 0.035, az), (0.11, 0.05, 0.11), brass_mid)
            # Crooked thin melty taper candle + side wax drips + charred wick
            cpiv = Entity(parent=self.body_pivot, position=(ax, ay + 0.05, az), rotation=(rx, i * 28.0, rz))
            cw = 0.052
            part((0.0, ch * 0.5, 0.0), (cw, ch, cw), wax_col, par=cpiv)
            part((0.0, ch * 0.95, 0.0), (cw * 1.22, 0.028, cw * 1.22), wax_drip, par=cpiv)
            part((cw * 0.50, ch * 0.68, 0.0), (cw * 0.42, ch * 0.42, cw * 0.42), wax_drip, par=cpiv)
            part((0.0, ch + 0.022, 0.0), (0.011, 0.044, 0.011), wick_col, par=cpiv)
            tip_glow = part((0.0, ch - 0.045, 0.0), (cw * 1.08, 0.095, cw * 1.08), spectral_outer, par=cpiv, emissive=True)
            # Spectral flame anchored at top of wick
            fpiv = Entity(parent=cpiv, position=(0.0, ch + 0.045, 0.0))
            f_out = part((0.0, 0.068, 0.0), (0.056, 0.165, 0.056), spectral_outer, par=fpiv, emissive=True, alpha=172)
            part((0.0, 0.050, 0.0), (0.026, 0.105, 0.026), spectral_core, par=fpiv, emissive=True)
            self._candle_flames.append((fpiv, f_out, tip_glow, i * 1.45))

        # Faint ghostly mist wisps trailing beneath the floating stem
        self._mist: list[tuple[Entity, float]] = []
        for mi in range(3):
            m_ent = part(
                ((mi - 1) * 0.14, -0.92 - mi * 0.08, 0.0),
                (0.14, 0.24, 0.14),
                (118, 212, 206),
                emissive=True,
                alpha=92,
            )
            self._mist.append((m_ent, mi * 1.8))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.88, 0.03, 0.88),
            color=color.rgba32(20, 26, 36, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.68, color=color.rgb32(162, 242, 232), enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx_c = m.x - px
        dz_c = m.z - pz
        dist2 = dx_c * dx_c + dz_c * dz_c
        if dist2 > 130.0 * 130.0:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            collapse = max(0.05, 1.0 - min(1.0, m.death_timer / 0.55))
            self.body_pivot.y = 1.18 * collapse
            self.body_pivot.rotation_z = min(86.0, m.death_timer * 185.0)
            for fpiv, _fout, tip_glow, _ph in self._candle_flames:
                _set_enabled(fpiv, False)
                _set_enabled(tip_glow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        bob = math.sin(time_s * 2.4 + self._phase) * 0.14
        sway = math.sin(time_s * 1.6 + self._phase) * 6.0
        swing_pitch = 22.0 * math.sin(m.attack_swing_timer * 11.0) if m.attack_swing_timer > 0.0 else 0.0
        self.body_pivot.position = (0.0, 1.18 + bob, 0.0)
        self.body_pivot.rotation = (swing_pitch + math.cos(time_s * 1.3 + self._phase) * 3.5, 0.0, sway)

        # Visibly snuff out candles one by one as spells are spent (outer candles extinguish first!)
        lit_n = getattr(m, "lit_candle_count", 5)
        casting = getattr(m, "cast_flash_timer", 0.0) > 0.0
        for idx, (fpiv, f_out, tip_glow, ph) in enumerate(self._candle_flames):
            is_on = (5 - idx) <= lit_n
            _set_enabled(fpiv, is_on)
            _set_enabled(tip_glow, is_on)
            if is_on:
                f1 = math.sin(time_s * 10.2 + ph)
                f2 = math.sin(time_s * 16.8 + ph * 1.5)
                boost = 1.38 if casting else 1.0
                fpiv.scale = ((1.0 - 0.07 * f1) * boost, (1.0 + 0.18 * f1 + 0.09 * f2) * boost, (1.0 - 0.07 * f1) * boost)
                f_out.color = color.rgba32(196, 108, 255, 200) if casting else color.rgba32(96, 224, 214, 172)

        self._core_eye.color = color.rgb32(236, 168, 255) if casting else color.rgb32(158, 78, 236)
        for m_ent, mph in self._mist:
            m_ent.y = -0.92 + math.sin(time_s * 3.2 + mph) * 0.10
            m_ent.rotation_y = time_s * 65.0 + mph * 30.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 2.42 + bob, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.14 * ratio
                self.hp_fill.scale = (max(0.001, fw), 0.010)
                self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
                self.label_text.position = (ux, uy + 0.014)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.hp_bg)
        destroy(self.hp_fill)
        destroy(self.label_text)


class SconceCrawlerVisual:
    """Ambush candle mimic: sits flush on flagstones as an innocent 3-candle votive dish until
    awakened, then unfolds 6 spindly blackened-iron spider legs and scuttles rapidly into melee."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.19
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing = False

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))

        brass_dk = (92, 74, 38)
        brass_mid = (134, 108, 52)
        iron_leg = (28, 30, 36)
        wax_col = (236, 218, 168)
        wax_drip = (222, 194, 134)
        wick_col = (22, 18, 16)
        flame_outer = (255, 166, 44)
        flame_core = (255, 248, 212)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False, alpha: int | None = None) -> Entity:
            col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Tarnished brass votive saucer & pooled melted beeswax
        part((0.0, 0.03, 0.0), (0.48, 0.06, 0.48), brass_dk, rot=(0, 45, 0))
        part((0.0, 0.055, 0.0), (0.42, 0.04, 0.42), brass_mid)
        part((0.0, 0.078, 0.0), (0.34, 0.025, 0.34), wax_drip, rot=(0, 22, 0))

        # Two tiny glowing ember-red eyes hidden beneath the front rim (revealed when awakened!)
        self._eyes: list[Entity] = []
        for ex in (-0.10, 0.10):
            eye = part((ex, 0.02, 0.22), (0.055, 0.045, 0.04), (255, 68, 36), emissive=True)
            eye.enabled = False
            self._eyes.append(eye)

        # 3 crooked melty votive tapers mounted atop the saucer
        self._flames: list[tuple[Entity, float]] = []
        for idx, (cx, cz, ch, rx, rz) in enumerate(
            (
                (-0.09, 0.05, 0.50, 4.0, -8.5),
                (0.05, 0.08, 0.36, -6.5, 6.0),
                (0.08, -0.07, 0.26, 7.5, 9.5),
            )
        ):
            part((cx, 0.09, cz), (0.09, 0.05, 0.09), brass_mid)
            cpiv = Entity(parent=self.body_pivot, position=(cx, 0.105, cz), rotation=(rx, idx * 35.0, rz))
            cw = 0.050
            part((0.0, ch * 0.5, 0.0), (cw, ch, cw), wax_col, par=cpiv)
            part((0.0, ch * 0.95, 0.0), (cw * 1.20, 0.026, cw * 1.20), wax_drip, par=cpiv)
            part((cw * 0.48, ch * 0.65, 0.0), (cw * 0.42, ch * 0.40, cw * 0.42), wax_drip, par=cpiv)
            part((0.0, ch + 0.020, 0.0), (0.010, 0.040, 0.010), wick_col, par=cpiv)
            part((0.0, ch - 0.040, 0.0), (cw * 1.06, 0.09, cw * 1.06), (248, 204, 112), par=cpiv, emissive=True)
            fpiv = Entity(parent=cpiv, position=(0.0, ch + 0.042, 0.0))
            part((0.0, 0.058, 0.0), (0.048, 0.145, 0.048), flame_outer, par=fpiv, emissive=True, alpha=168)
            part((0.0, 0.044, 0.0), (0.022, 0.094, 0.022), flame_core, par=fpiv, emissive=True)
            self._flames.append((fpiv, idx * 1.6))

        # 6 spindly blackened-iron spider legs folded underneath the brass dish
        self._legs: list[tuple[Entity, float, float, int]] = []
        for side in (-1.0, 1.0):
            for li, z_off in enumerate((-0.14, 0.0, 0.14)):
                lpiv = Entity(parent=self.body_pivot, position=(side * 0.18, 0.02, z_off))
                part((side * 0.14, 0.05, 0.0), (0.28, 0.036, 0.036), iron_leg, par=lpiv, rot=(0, 0, side * -22.0))
                part((side * 0.27, -0.14, 0.0), (0.036, 0.36, 0.036), iron_leg, par=lpiv, rot=(0, 0, side * 16.0))
                lpiv.scale = (0.01, 0.01, 0.01)
                self._legs.append((lpiv, side, z_off, li))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.64, 0.025, 0.64),
            color=color.rgba32(18, 16, 22, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.02, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.014), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.009), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(255, 206, 118), enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        dx_c = m.x - px
        dz_c = m.z - pz
        dist2 = dx_c * dx_c + dz_c * dz_c
        if dist2 > 130.0 * 130.0:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.02, m.z)

        if not m.alive:
            self.body_pivot.y = 0.06
            self.body_pivot.rotation_z = min(165.0, m.death_timer * 320.0)
            for fpiv, _ph in self._flames:
                _set_enabled(fpiv, False)
            for eye in self._eyes:
                _set_enabled(eye, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        unfold = float(getattr(m, "unfold_progress", 0.0))
        disguised = bool(getattr(m, "disguised", False)) and unfold < 0.05
        scuttle_bob = math.sin(time_s * 18.0 + self._phase) * 0.03 * unfold if m.engaged else 0.0
        lunge = 18.0 * math.sin(m.attack_swing_timer * 14.0) if m.attack_swing_timer > 0.0 else 0.0
        self.body_pivot.position = (0.0, 0.34 * unfold + scuttle_bob, 0.0)
        self.body_pivot.rotation = (lunge + 5.0 * unfold, 0.0, math.sin(time_s * 14.0 + self._phase) * 4.0 * unfold)

        for eye in self._eyes:
            _set_enabled(eye, unfold > 0.25)

        for lpiv, side, _z_off, li in self._legs:
            if unfold <= 0.02:
                lpiv.scale = (0.01, 0.01, 0.01)
            else:
                lpiv.scale = (unfold, unfold, unfold)
                stride_ph = time_s * 18.0 + self._phase + li * 2.1 + (0.0 if side < 0 else 1.5)
                swing = math.sin(stride_ph) * 26.0 * unfold if m.engaged else 0.0
                lift = max(0.0, math.cos(stride_ph)) * 18.0 * unfold if m.engaged else 0.0
                lpiv.rotation = (0.0, swing * side, -lift * side)

        flare = 1.24 if m.engaged else 1.0
        for fpiv, ph in self._flames:
            _set_enabled(fpiv, True)
            f1 = math.sin(time_s * 10.0 + ph)
            f2 = math.sin(time_s * 16.5 + ph * 1.4)
            fpiv.scale = ((1.0 - 0.06 * f1) * flare, (1.0 + 0.16 * f1 + 0.08 * f2) * flare, (1.0 - 0.06 * f1) * flare)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and not disguised and dist2 < 28.0 * 28.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 1.15 + 0.34 * unfold, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.13 * ratio
                self.hp_fill.scale = (max(0.001, fw), 0.009)
                self.hp_fill.position = (ux - (0.13 - fw) * 0.5, uy)
                self.label_text.position = (ux, uy + 0.014)
            else:
                _set_enabled(self.hp_bg, False)
                _set_enabled(self.hp_fill, False)
                _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.hp_bg)
        destroy(self.hp_fill)
        destroy(self.label_text)


def is_staff_weapon_id(weapon_id: str | None) -> bool:
    """True if `weapon_id` belongs to any staff/stave/sceptre in `ITEM_CATALOG`."""
    wid = (weapon_id or "").lower().strip()
    if not wid:
        return False
    if "staff" in wid or "stave" in wid or "sceptre" in wid or "scepter" in wid:
        return True
    try:
        from assets.items import get_item

        cat_it = get_item(wid)
        if cat_it is not None and (getattr(cat_it, "subtype", "") or "").lower() == "staff":
            return True
    except Exception:
        pass
    return False


def is_dual_wield_weapon_id(weapon_id: str | None) -> bool:
    """True if `weapon_id` is a paired dual-wield weapon (one held in each hand, e.g. Twin Daggers)."""
    wid = (weapon_id or "").lower().strip()
    if not wid:
        return False
    if wid == "twin_daggers":
        return True
    try:
        from assets.items import get_item

        cat_it = get_item(wid)
        if cat_it is not None and bool(getattr(cat_it, "is_dual_wield", False)):
            return True
    except Exception:
        pass
    return False


def build_held_weapon_parts(
    parent: Entity,
    weapon_id: str,
) -> tuple[list[tuple[Entity, tuple[int, int, int], bool]], tuple[float, float, float]]:
    """Build 3D weapon geometry along `+Z` under `parent` for player or mercenary rigs.

    Returns `(parts_with_rgb_and_unlit, (slash_z, slash_len, slash_w))`.
    """
    created: list[tuple[Entity, tuple[int, int, int], bool]] = []

    def part(pos, sc, rgb, rot=(0.0, 0.0, 0.0), unlit: bool = False) -> Entity:
        kwargs = {
            "parent": parent,
            "model": "cube",
            "position": pos,
            "scale": sc,
            "rotation": rot,
            "color": color.rgb32(*rgb),
            "shader": unlit_shader if unlit else lit_with_shadows_shader,
        }
        if unlit:
            kwargs["unlit"] = True
        ent = Entity(**kwargs)
        created.append((ent, rgb, unlit))
        return ent

    def chain_xz(
        pts: list[tuple[float, float]],
        widths: list[float],
        thickness: float,
        colors: list[tuple[int, int, int]],
        overlap: float = 0.04,
    ) -> None:
        for i in range(len(pts) - 1):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            dx, dz = x1 - x0, z1 - z0
            seg_len = math.hypot(dx, dz)
            if seg_len < 1e-4:
                continue
            mx, mz = (x0 + x1) * 0.5, (z0 + z1) * 0.5
            rot_y = math.degrees(math.atan2(dx, dz))
            w = widths[min(i, len(widths) - 1)]
            col = colors[min(i, len(colors) - 1)]
            part((mx, 0.0, mz), (w, thickness, seg_len + overlap), col, rot=(0.0, rot_y, 0.0))

    steel = (214, 224, 240)
    steel_hi = (240, 246, 255)
    steel_dark = (146, 158, 178)
    gold = (238, 192, 68)
    brass = (206, 162, 64)
    leather = (118, 72, 42)
    leather_dark = (78, 48, 30)
    crimson = (138, 34, 44)

    slash_z, slash_len, slash_w = 0.86, 0.92, 0.55

    if weapon_id == "twin_daggers":
        # Sleek shadow-steel rogue dagger (built per hand when dual-wielding!)
        part((0.0, 0.0, 0.05), (0.056, 0.056, 0.22), (54, 42, 36))
        part((0.0, 0.0, -0.08), (0.082, 0.082, 0.065), (96, 104, 118))
        part((0.0, 0.0, 0.18), (0.24, 0.064, 0.055), (108, 116, 132))
        part((-0.11, 0.0, 0.21), (0.075, 0.052, 0.050), steel_dark, rot=(0.0, -24.0, 0.0))
        part((0.11, 0.0, 0.21), (0.075, 0.052, 0.050), steel_dark, rot=(0.0, 24.0, 0.0))
        part((0.0, 0.0, 0.44), (0.088, 0.036, 0.48), steel)
        part((0.0, 0.0, 0.41), (0.032, 0.050, 0.36), (72, 78, 92))
        part((0.0, 0.0, 0.73), (0.052, 0.028, 0.14), steel_hi)
        slash_z, slash_len, slash_w = 0.56, 0.68, 0.42
    elif weapon_id == "estoc":
        part((0.0, 0.0, 0.08), (0.06, 0.06, 0.30), leather_dark)
        part((0.0, 0.0, -0.09), (0.09, 0.09, 0.09), steel_dark)
        part((0.0, 0.0, 0.25), (0.34, 0.07, 0.07), steel_dark)
        part((0.0, 0.0, 0.80), (0.065, 0.048, 1.08), steel)
        part((0.0, 0.0, 1.38), (0.038, 0.032, 0.16), steel_hi)
        slash_z, slash_len, slash_w = 0.96, 1.15, 0.38
    elif weapon_id == "falchion":
        part((0.0, 0.0, 0.08), (0.07, 0.07, 0.28), leather)
        part((0.0, 0.0, -0.08), (0.11, 0.10, 0.09), brass)
        part((0.0, 0.0, 0.24), (0.36, 0.08, 0.08), brass)
        chain_xz(
            [(0.0, 0.28), (0.01, 0.62), (0.04, 0.94), (0.05, 1.16), (0.01, 1.26)],
            widths=[0.12, 0.15, 0.21, 0.17],
            thickness=0.045,
            colors=[steel, steel, steel_hi, steel_hi],
            overlap=0.05,
        )
        slash_z, slash_len, slash_w = 0.92, 1.02, 0.62
    elif weapon_id == "tulwar":
        part((0.0, 0.0, 0.08), (0.065, 0.065, 0.26), crimson)
        part((0.0, 0.0, -0.08), (0.15, 0.14, 0.05), gold)
        part((0.0, 0.0, 0.23), (0.34, 0.08, 0.07), gold)
        chain_xz(
            [(0.15, 0.23), (0.17, 0.08), (0.12, -0.06)],
            widths=[0.04, 0.04],
            thickness=0.045,
            colors=[gold, gold],
            overlap=0.03,
        )
        chain_xz(
            [(0.0, 0.26), (0.02, 0.50), (0.07, 0.74), (0.16, 0.96), (0.28, 1.16), (0.38, 1.28)],
            widths=[0.11, 0.105, 0.10, 0.085, 0.06],
            thickness=0.04,
            colors=[steel, steel, steel, steel_hi, steel_hi],
            overlap=0.05,
        )
        slash_z, slash_len, slash_w = 0.94, 1.08, 0.62
    elif weapon_id == "shamshir":
        part((0.0, 0.0, 0.09), (0.06, 0.06, 0.24), leather_dark)
        part((-0.05, 0.0, -0.05), (0.065, 0.065, 0.14), leather_dark, rot=(0.0, 38.0, 0.0))
        part((0.0, 0.0, 0.23), (0.32, 0.07, 0.065), gold)
        chain_xz(
            [(0.0, 0.26), (0.03, 0.48), (0.10, 0.70), (0.22, 0.90), (0.38, 1.08), (0.54, 1.20), (0.64, 1.24)],
            widths=[0.095, 0.09, 0.085, 0.08, 0.07, 0.05],
            thickness=0.038,
            colors=[steel, steel, steel, steel_hi, steel_hi, steel_hi],
            overlap=0.05,
        )
        slash_z, slash_len, slash_w = 0.94, 1.10, 0.68
    elif weapon_id == "longsword":
        part((0.0, 0.0, 0.06), (0.07, 0.07, 0.36), leather_dark)
        part((0.0, 0.0, -0.14), (0.12, 0.11, 0.10), gold)
        part((0.0, 0.0, 0.26), (0.48, 0.085, 0.08), steel_dark)
        part((0.0, 0.0, 0.86), (0.13, 0.045, 1.16), steel)
        part((0.0, 0.0, 1.49), (0.075, 0.035, 0.18), steel_hi)
        slash_z, slash_len, slash_w = 1.04, 1.24, 0.64
    elif weapon_id == "claymore":
        part((0.0, 0.0, 0.04), (0.075, 0.075, 0.42), leather)
        part((0.0, 0.0, -0.19), (0.13, 0.12, 0.11), steel_dark)
        part((-0.17, 0.0, 0.34), (0.34, 0.075, 0.075), steel_dark, rot=(0.0, -28.0, 0.0))
        part((0.17, 0.0, 0.34), (0.34, 0.075, 0.075), steel_dark, rot=(0.0, 28.0, 0.0))
        part((-0.31, 0.0, 0.42), (0.09, 0.09, 0.09), steel_hi)
        part((0.31, 0.0, 0.42), (0.09, 0.09, 0.09), steel_hi)
        part((0.0, 0.0, 0.96), (0.15, 0.05, 1.34), steel)
        part((0.0, 0.0, 1.68), (0.085, 0.038, 0.20), steel_hi)
        slash_z, slash_len, slash_w = 1.16, 1.42, 0.72
    elif weapon_id == "zweihander":
        part((0.0, 0.0, 0.02), (0.08, 0.08, 0.48), crimson)
        part((0.0, 0.0, -0.24), (0.14, 0.13, 0.12), gold)
        part((0.0, 0.0, 0.28), (0.62, 0.09, 0.085), gold)
        part((0.0, 0.0, 0.44), (0.11, 0.06, 0.28), leather_dark)
        part((-0.13, 0.0, 0.62), (0.24, 0.06, 0.06), gold, rot=(0.0, -24.0, 0.0))
        part((0.13, 0.0, 0.62), (0.24, 0.06, 0.06), gold, rot=(0.0, 24.0, 0.0))
        part((0.0, 0.0, 1.18), (0.16, 0.052, 1.32), steel)
        part((0.0, 0.0, 1.90), (0.09, 0.04, 0.22), steel_hi)
        slash_z, slash_len, slash_w = 1.30, 1.64, 0.80
    elif weapon_id == "tundra_gothic_axe":
        haft_w = (112, 82, 54)
        etch = (88, 92, 104)
        mid_s = (144, 152, 166)
        part((0.0, 0.0, 0.48), (0.095, 0.095, 1.66), haft_w)
        part((0.0, 0.0, 0.04), (0.115, 0.115, 0.56), leather_dark)
        part((0.0, 0.0, -0.28), (0.145, 0.145, 0.16), etch)
        part((0.0, 0.0, -0.18), (0.135, 0.135, 0.055), brass)
        part((0.0, 0.0, 0.34), (0.135, 0.135, 0.06), brass)
        part((0.0, 0.0, 0.90), (0.155, 0.155, 0.06), brass)
        part((0.0, 0.0, 1.12), (0.21, 0.21, 0.36), mid_s)
        part((0.0, 0.0, 1.34), (0.16, 0.16, 0.07), brass)
        part((0.0, 0.0, 1.43), (0.09, 0.09, 0.14), brass)
        for side in (-1, 1):
            part((side * 0.26, 0.0, 1.12), (0.34, 0.065, 0.46), etch)
            part((side * 0.34, 0.0, 1.38), (0.30, 0.055, 0.30), etch, rot=(0.0, -side * 28.0, 0.0))
            part((side * 0.34, 0.0, 0.86), (0.30, 0.055, 0.30), etch, rot=(0.0, side * 28.0, 0.0))
            part((side * 0.48, 0.0, 1.12), (0.13, 0.048, 0.56), steel_hi)
            part((side * 0.43, 0.0, 1.48), (0.12, 0.038, 0.34), steel_hi, rot=(0.0, -side * 24.0, 0.0))
            part((side * 0.43, 0.0, 0.76), (0.12, 0.038, 0.34), steel_hi, rot=(0.0, side * 24.0, 0.0))
        slash_z, slash_len, slash_w = 1.24, 1.56, 0.92
    elif weapon_id == "simple_wooden_staff":
        wood_ash = (146, 104, 62)
        part((0.0, 0.0, 0.56), (0.085, 0.085, 1.68), wood_ash)
        part((0.0, 0.0, 0.06), (0.098, 0.098, 0.36), leather)
        part((0.0, 0.0, -0.28), (0.096, 0.096, 0.10), brass)
        part((0.0, 0.0, 1.40), (0.105, 0.105, 0.12), brass)
        slash_z, slash_len, slash_w = 0.92, 1.24, 0.56
    elif is_staff_weapon_id(weapon_id):
        from assets.items import ItemRarity, get_item

        cat_st = get_item(weapon_id)
        shaft_c = tuple(getattr(cat_st, "primary_rgb", (84, 54, 34))) if cat_st is not None else (84, 54, 34)
        wrap_c = tuple(getattr(cat_st, "accent_rgb", (36, 62, 128))) if cat_st is not None else (36, 62, 128)
        crys_c = tuple(getattr(cat_st, "crystal_rgb", (96, 214, 255))) if cat_st is not None else (96, 214, 255)
        is_renowned = cat_st is not None and getattr(cat_st, "rarity", ItemRarity.COMMON) >= ItemRarity.RENOWNED
        part((0.0, 0.0, 0.56), (0.085, 0.085, 1.68), shaft_c)
        part((0.0, 0.0, 0.06), (0.102, 0.102, 0.36), wrap_c)
        part((0.0, 0.0, -0.28), (0.10, 0.10, 0.10), gold)
        part((0.0, 0.0, 1.38), (0.15, 0.15, 0.14), gold)
        part((-0.09, 0.0, 1.50), (0.045, 0.045, 0.22), gold)
        part((0.09, 0.0, 1.50), (0.045, 0.045, 0.22), gold)
        if is_renowned:
            part((0.0, -0.09, 1.50), (0.045, 0.045, 0.22), gold)
            part((0.0, 0.09, 1.50), (0.045, 0.045, 0.22), gold)
            part((0.0, 0.0, 1.58), (0.18, 0.18, 0.20), crys_c, unlit=True)
        else:
            part((0.0, 0.0, 1.54), (0.16, 0.16, 0.18), crys_c, unlit=True)
        slash_z, slash_len, slash_w = 0.98, 1.26, 0.58
    elif weapon_id in ("singing_steel_blade", "rune_etched_longsword", "starforged_claymore"):
        from assets.items import get_item

        cat_sw = get_item(weapon_id)
        blade_c = tuple(getattr(cat_sw, "primary_rgb", steel)) if cat_sw is not None else steel
        glow_c = tuple(getattr(cat_sw, "accent_rgb", (112, 214, 255))) if cat_sw is not None else (112, 214, 255)
        b_len = 1.34 if weapon_id == "starforged_claymore" else (1.14 if weapon_id == "rune_etched_longsword" else 0.96)
        part((0.0, 0.0, 0.06), (0.075, 0.075, 0.36), (48, 42, 86))
        part((0.0, 0.0, -0.14), (0.12, 0.12, 0.10), glow_c, unlit=True)
        part((0.0, 0.0, 0.26), (0.46, 0.085, 0.085), gold)
        part((0.0, 0.0, 0.28 + b_len * 0.5), (0.14, 0.048, b_len), blade_c)
        part((0.0, 0.0, 0.28 + b_len * 0.48), (0.045, 0.062, b_len * 0.82), glow_c, unlit=True)
        part((0.0, 0.0, 0.28 + b_len + 0.09), (0.085, 0.036, 0.18), steel_hi)
        slash_z, slash_len, slash_w = 1.06, 1.34, 0.68
    else:
        # Default: trusty Short Sword
        part((0.0, 0.0, 0.08), (0.07, 0.07, 0.28), leather)
        part((0.0, 0.0, -0.08), (0.10, 0.10, 0.08), gold)
        part((0.0, 0.0, 0.24), (0.36, 0.09, 0.08), gold)
        part((0.0, 0.0, 0.68), (0.13, 0.045, 0.84), steel)
        part((0.0, 0.0, 1.15), (0.08, 0.035, 0.16), steel_hi)

    return created, (slash_z, slash_len, slash_w)


def build_held_shield_parts(parent: Entity) -> list[tuple[Entity, tuple[int, int, int], bool]]:
    """Build a crisp blocky iron-rimmed oak heater shield for offhand shield equipment."""
    created: list[tuple[Entity, tuple[int, int, int], bool]] = []
    for pos, sc, rgb in (
        ((-0.09, 0.02, 0.10), (0.06, 0.46, 0.36), (118, 76, 44)),
        ((-0.11, 0.02, 0.10), (0.04, 0.50, 0.40), (156, 168, 186)),
        ((-0.135, 0.02, 0.10), (0.03, 0.14, 0.14), (228, 186, 72)),
    ):
        ent = Entity(
            parent=parent,
            model="cube",
            position=pos,
            scale=sc,
            color=color.rgb32(*rgb),
            shader=lit_with_shadows_shader,
        )
        created.append((ent, rgb, False))
    return created


def resolve_armor_visual_palette(
    item,
    fallback_style: str = "robe",
) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str]:
    """Resolve `(torso_rgb, sleeve_rgb, trim_rgb, style)` for any equipped `Armor` `InventoryItem`."""
    from assets.items import get_item
    from core.player import ARMOR_VISUAL_STYLES

    iid = str(getattr(item, "item_id", "") or "").lower()
    cat_it = get_item(iid)
    if cat_it is not None and hasattr(cat_it, "primary_rgb"):
        pr = tuple(cat_it.primary_rgb)
        ar = tuple(cat_it.accent_rgb)
        sl = tuple(max(12, int(c * 0.84)) for c in pr)
        acls = getattr(cat_it, "armor_class", "caster")
        st = "robe" if acls == "caster" else ("plate" if acls == "fighter" else "tunic")
        return pr, sl, ar, st
    sub = str(getattr(item, "subtype", "") or "").lower()
    return ARMOR_VISUAL_STYLES.get(iid, ARMOR_VISUAL_STYLES.get(sub, ARMOR_VISUAL_STYLES[fallback_style]))


def _merc_equip_snapshot(monster: Monster) -> tuple[str, str, str, str, str]:
    """Return a fast cache key `(weapon, offhand, head, chest, legs)` for a mercenary's equipped gear."""
    inv = getattr(monster, "inventory", None)
    if inv is None:
        return ("", "", "", "", "")

    def _k(it) -> str:
        if it is None:
            return ""
        return f"{getattr(it, 'item_id', '')}|{getattr(it, 'subtype', '')}"

    return (
        _k(inv.get_equipped("weapon")),
        _k(inv.get_equipped("offhand")),
        _k(inv.get_equipped("armor", "head")),
        _k(inv.get_equipped("armor", "chest")),
        _k(inv.get_equipped("armor", "legs")),
    )


def _classify_merc_weapon_mode(eq_wpn) -> str:
    """Classify an equipped mercenary weapon into `'unarmed'`, `'one_handed'`, `'two_handed'`, or `'dual_wield'`."""
    if eq_wpn is None:
        return "unarmed"
    from core.inventory import is_dual_wield_item, is_two_handed_item

    wid = str(getattr(eq_wpn, "item_id", "") or "")
    if is_dual_wield_item(eq_wpn) or is_dual_wield_weapon_id(wid):
        return "dual_wield"
    if is_two_handed_item(eq_wpn):
        return "two_handed"
    return "one_handed"


class BarbarianMercenaryVisual:
    """Fur-clad northern Barbarian mercenary that dynamically renders any equipped weapon
    (1H, two-handed both-hands grip, or dual-wield) and equipped head/chest/leg armor."""

    _DEFAULT_TORSO_RGB = (218, 174, 142)
    _DEFAULT_SLEEVE_RGB = (218, 174, 142)
    _DEFAULT_LEG_RGB = (78, 52, 34)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.17
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, str, str, str, str] | None = None
        self._weapon_mode: str = "two_handed"
        self._was_flashing: bool | None = False

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        skin = self._DEFAULT_TORSO_RGB
        tiger_orange = (224, 122, 34)
        tiger_bright = (242, 146, 48)
        tiger_stripe = (30, 22, 18)
        leather = self._DEFAULT_LEG_RGB
        steel_dk = (66, 70, 80)
        beard = (142, 74, 34)
        horn = (228, 218, 192)
        brass = (218, 172, 54)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False, alpha: int | None = None) -> Entity:
            col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append([e, rgb])
            return e

        # Sturdy tiger-fur-trimmed boots & legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.54, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.54, 0.0))
        self._leg_meshes: list[Entity] = []
        for leg in (self.leg_l, self.leg_r):
            self._leg_meshes.append(part((0.0, -0.22, 0.0), (0.22, 0.44, 0.24), leather, par=leg))
            part((0.0, -0.44, 0.01), (0.26, 0.16, 0.29), tiger_orange, par=leg)
            part((0.0, -0.44, 0.168), (0.22, 0.04, 0.02), tiger_stripe, par=leg)

        # Broad muscular torso + default barbarian war-belt & orange tiger-striped fur mantle
        self._torso_mesh = part((0.0, 0.96, 0.0), (0.62, 0.68, 0.38), skin)
        self._default_chest_parts: list[Entity] = [
            part((0.0, 0.68, 0.0), (0.67, 0.14, 0.43), leather),
            part((0.0, 0.68, 0.225), (0.18, 0.12, 0.035), brass),
            part((0.0, 0.96, 0.02), (0.64, 0.52, 0.40), tiger_orange, rot=(0, 0, 8)),
            part((0.0, 1.28, -0.02), (0.84, 0.22, 0.48), tiger_bright),
            part((0.0, 0.93, -0.23), (0.58, 0.70, 0.10), tiger_orange),
        ]
        for sy_o, sx_o, sw_o in ((1.10, -0.10, 0.42), (0.98, 0.08, 0.46), (0.86, -0.06, 0.42), (0.76, 0.06, 0.36)):
            self._default_chest_parts.append(part((sx_o, sy_o, 0.242), (sw_o, 0.045, 0.024), tiger_stripe, rot=(0, 0, 8)))
        for sx_s in (-0.30, -0.10, 0.10, 0.30):
            self._default_chest_parts.append(part((sx_s, 1.404, -0.02), (0.06, 0.022, 0.46), tiger_stripe))
            self._default_chest_parts.append(part((sx_s, 1.28, 0.236), (0.06, 0.18, 0.022), tiger_stripe))
        for sy_c in (1.16, 1.00, 0.84, 0.68):
            self._default_chest_parts.append(part((0.0, sy_c, -0.294), (0.52, 0.05, 0.022), tiger_stripe))

        # Head, fiery braided beard & default horned northern iron helm
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.43, 0.0))
        part((0.0, 0.19, 0.0), (0.40, 0.38, 0.38), skin, par=self.head_pivot)
        part((-0.09, 0.22, 0.206), (0.06, 0.055, 0.024), (28, 24, 22), par=self.head_pivot)
        part((0.09, 0.22, 0.206), (0.06, 0.055, 0.024), (28, 24, 22), par=self.head_pivot)
        part((0.0, 0.04, 0.175), (0.32, 0.20, 0.12), beard, par=self.head_pivot)
        self._default_head_parts: list[Entity] = [
            part((0.0, 0.39, 0.0), (0.44, 0.16, 0.44), steel_dk, par=self.head_pivot),
            part((-0.26, 0.47, 0.02), (0.10, 0.22, 0.10), horn, par=self.head_pivot, rot=(0, 0, 32)),
            part((0.26, 0.47, 0.02), (0.10, 0.22, 0.10), horn, par=self.head_pivot, rot=(0, 0, -32)),
        ]

        # Muscular arms with tiger-fur cuffs
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.44, 1.22, 0.0))
        self._arm_l_mesh = part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), skin, par=self.arm_l)
        part((0.0, -0.38, 0.0), (0.23, 0.14, 0.24), tiger_orange, par=self.arm_l)
        part((0.0, -0.38, 0.13), (0.20, 0.04, 0.03), tiger_stripe, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.44, 1.22, 0.0))
        self._arm_r_mesh = part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), skin, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.23, 0.14, 0.24), tiger_orange, par=self.arm_r)
        part((0.0, -0.38, 0.13), (0.20, 0.04, 0.03), tiger_stripe, par=self.arm_r)

        # Dynamic weapon attachment pivots: right hand, left hand (dual-wield / shield), and centered 2H grip
        self.weapon_r_piv = Entity(parent=self.arm_r, position=(0.0, -0.44, 0.06))
        self.weapon_l_piv = Entity(parent=self.arm_l, position=(0.0, -0.44, 0.06))
        self.weapon_2h_piv = Entity(parent=self.body_pivot, position=(0.0, 1.02, 0.42), rotation=(-88.0, 0.0, 0.0))

        # Whirlwind slash ring visual (enabled only during Whirlwind spin!)
        self.whirlwind_ring = part((0.0, 0.92, 0.0), (2.9, 0.10, 2.9), (242, 224, 168), rot=(0, 45, 0), emissive=True, alpha=110)
        self.whirlwind_ring.enabled = False

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.94, 0.03, 0.94),
            color=color.rgba32(12, 16, 14, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.156, 0.015), color=color.rgba32(12, 20, 16, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.15, 0.010), color=color.rgb32(76, 232, 134), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(158, 250, 186), enabled=False),
            10,
        )
        self.bubble_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 238), enabled=False),
            11,
        )
        self.bubble_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(28, 24, 22), use_tags=False, enabled=False),
            12,
        )
        self._last_bubble: str = ""
        self._allow_speech_ui: bool = True
        self._sync_equipped_gear()

    def _set_base_part_rgb(self, target_ent: Entity, rgb: tuple[int, int, int]) -> None:
        target_ent.color = color.rgb32(*rgb)
        for pair in self._parts:
            if pair[0] is target_ent:
                pair[1] = rgb
                break

    def _sync_equipped_gear(self) -> None:
        key = _merc_equip_snapshot(self.monster)
        if key == self._equipped_key:
            return
        self._equipped_key = key
        for ent, _, _ in self._equip_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._equip_parts.clear()

        inv = getattr(self.monster, "inventory", None)
        eq_wpn = inv.get_equipped("weapon") if inv is not None else None
        eq_off = inv.get_equipped("offhand") if inv is not None else None
        eq_head = inv.get_equipped("armor", "head") if inv is not None else None
        eq_chest = inv.get_equipped("armor", "chest") if inv is not None else None
        eq_legs = inv.get_equipped("armor", "legs") if inv is not None else None

        def overlay(pos, sc, rgb, parent=None) -> Entity:
            ent = Entity(
                parent=parent or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._equip_parts.append((ent, rgb, False))
            return ent

        # 1. Weapon & Offhand
        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        if self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self.weapon_2h_piv.position = (0.0, 1.02, 0.42)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
            self.arm_l.rotation = (-74.0, 0.0, -44.0)
            self.arm_r.rotation = (-66.0, 0.0, 44.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self.weapon_r_piv.rotation = (-12.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-12.0, 0.0, 0.0)
            self.arm_l.rotation = (-24.0, 8.0, 4.0)
            self.arm_r.rotation = (-24.0, -8.0, -4.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts_r)
            self.weapon_r_piv.rotation = (-32.0, 0.0, 0.0)
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (-18.0, 0.0, 0.0)
        else:
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (0.0, 0.0, 0.0)

        if eq_off is not None and self._weapon_mode in ("one_handed", "unarmed"):
            self._equip_parts.extend(build_held_shield_parts(self.weapon_l_piv))
            self.weapon_l_piv.rotation = (0.0, 0.0, 0.0)

        # 2. Chest Armor
        for dp in self._default_chest_parts:
            dp.enabled = eq_chest is None
        if eq_chest is None:
            self._set_base_part_rgb(self._torso_mesh, self._DEFAULT_TORSO_RGB)
            self._set_base_part_rgb(self._arm_l_mesh, self._DEFAULT_SLEEVE_RGB)
            self._set_base_part_rgb(self._arm_r_mesh, self._DEFAULT_SLEEVE_RGB)
        else:
            torso_rgb, sleeve_rgb, trim_rgb, style = resolve_armor_visual_palette(eq_chest, "robe")
            self._set_base_part_rgb(self._torso_mesh, torso_rgb)
            self._set_base_part_rgb(self._arm_l_mesh, sleeve_rgb)
            self._set_base_part_rgb(self._arm_r_mesh, sleeve_rgb)
            if style == "robe":
                overlay((0.0, 0.44, 0.0), (0.64, 0.36, 0.42), torso_rgb)
                overlay((0.0, 0.29, 0.0), (0.66, 0.08, 0.44), trim_rgb)
                overlay((0.0, 0.96, 0.212), (0.15, 0.62, 0.032), trim_rgb)
            elif style == "plate":
                overlay((0.0, 0.98, 0.0), (0.66, 0.56, 0.42), torso_rgb)
                overlay((0.0, 1.02, 0.232), (0.26, 0.22, 0.032), trim_rgb)
                overlay((0.0, 0.03, 0.0), (0.25, 0.16, 0.27), trim_rgb, parent=self.arm_l)
                overlay((0.0, 0.03, 0.0), (0.25, 0.16, 0.27), trim_rgb, parent=self.arm_r)
            else:
                overlay((0.0, 0.68, 0.0), (0.66, 0.10, 0.42), trim_rgb)

        # 3. Head Armor
        for hp in self._default_head_parts:
            hp.enabled = eq_head is None
        if eq_head is not None:
            h_rgb, _, h_acc, h_style = resolve_armor_visual_palette(eq_head, "robe")
            if h_style == "plate":
                overlay((0.0, 0.295, 0.0), (0.45, 0.29, 0.45), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.225, 0.242), (0.34, 0.055, 0.024), (24, 28, 36), parent=self.head_pivot)
                overlay((0.0, 0.47, 0.0), (0.10, 0.09, 0.38), h_acc, parent=self.head_pivot)
            elif h_style == "robe":
                overlay((0.0, 0.39, 0.0), (0.46, 0.14, 0.46), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.22, -0.22), (0.44, 0.32, 0.08), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.35, 0.246), (0.42, 0.06, 0.024), h_acc, parent=self.head_pivot)
            else:
                overlay((0.0, 0.38, 0.0), (0.45, 0.16, 0.45), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.32, 0.0), (0.47, 0.06, 0.47), h_acc, parent=self.head_pivot)

        # 4. Leg Armor
        if eq_legs is None:
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, self._DEFAULT_LEG_RGB)
        else:
            l_rgb, _, l_acc, l_style = resolve_armor_visual_palette(eq_legs, "tunic")
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, l_rgb)
            if l_style == "plate":
                overlay((0.0, -0.20, 0.142), (0.24, 0.14, 0.036), l_acc, parent=self.leg_l)
                overlay((0.0, -0.20, 0.142), (0.24, 0.14, 0.036), l_acc, parent=self.leg_r)

        self._was_flashing = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self._sync_equipped_gear()
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation = (-90.0 * fall, 0.0, 0.0)
            self.whirlwind_ring.enabled = False
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        ww_t = float(getattr(m, "whirlwind_timer", 0.0))
        if ww_t > 0.0:
            spin = float(getattr(m, "whirlwind_spin_deg", time_s * 960.0))
            self.root.rotation_y = m.facing_deg + spin
            self.body_pivot.rotation = (0.0, 0.0, 0.0)
            if self._weapon_mode == "two_handed":
                self.arm_l.rotation = (-82.0, 0.0, -48.0)
                self.arm_r.rotation = (-82.0, 0.0, 48.0)
                self.weapon_2h_piv.position = (0.0, 1.12, 0.44)
                self.weapon_2h_piv.rotation = (-4.0, 0.0, 0.0)
            else:
                self.arm_r.rotation = (-78.0, 0.0, -32.0)
                self.arm_l.rotation = (-78.0, 0.0, 32.0)
            self.whirlwind_ring.enabled = True
            self.whirlwind_ring.rotation_y = spin * 1.4
        else:
            self.whirlwind_ring.enabled = False
            self.root.rotation_y = m.facing_deg
            self.body_pivot.rotation = (0.0, 0.0, 0.0)
            stride = math.sin(m.walk_phase) * m.speed_ratio
            self.body_pivot.y = abs(stride) * 0.06
            self.leg_l.rotation_x = stride * 32.0
            self.leg_r.rotation_x = -stride * 32.0
            if self._weapon_mode == "two_handed":
                # Both hands grip the upright two-handed weapon together and cleave in unison!
                sway = stride * 4.5
                chop = 68.0 * math.sin(min(1.0, m.attack_swing_timer / 0.30) * math.pi) if m.attack_swing_timer > 0.0 else 0.0
                self.arm_l.rotation = (-74.0 + sway + chop * 0.45, 0.0, -44.0)
                self.arm_r.rotation = (-66.0 + sway + chop * 0.45, 0.0, 44.0)
                self.weapon_2h_piv.position = (0.0, 1.02 - chop * 0.002, 0.42 + chop * 0.002)
                self.weapon_2h_piv.rotation = (-88.0 + chop, 0.0, 0.0)
            elif self._weapon_mode == "dual_wield":
                if m.attack_swing_timer > 0.0:
                    slash = 74.0 * math.sin(m.attack_swing_timer * 13.0)
                    self.arm_r.rotation = (-32.0 - slash, -8.0, -4.0)
                    self.arm_l.rotation = (-32.0 + slash * 0.75, 8.0, 4.0)
                else:
                    self.arm_r.rotation = (-24.0 + stride * 20.0, -8.0, -4.0)
                    self.arm_l.rotation = (-24.0 - stride * 20.0, 8.0, 4.0)
            elif self._weapon_mode == "one_handed":
                self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
                swing = -88.0 * math.sin(m.attack_swing_timer * 10.0) if m.attack_swing_timer > 0.0 else (stride * 24.0 - 18.0)
                self.arm_r.rotation = (swing, 0.0, 0.0)
            else:
                self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
                swing = -72.0 * math.sin(m.attack_swing_timer * 10.0) if m.attack_swing_timer > 0.0 else (stride * 24.0)
                self.arm_r.rotation = (swing, 0.0, 0.0)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 138, 128) if flashing else color.rgb32(*rgb)
            for ent, rgb, is_unlit in self._equip_parts:
                if not is_unlit:
                    ent.color = color.rgb32(255, 138, 128) if flashing else color.rgb32(*rgb)

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        p2d = _world_to_ui(Vec3(m.x, m.y + 2.25, m.z)) if dist2 < 34.0 * 34.0 else None
        if show_ui and p2d is not None:
            ux, uy = p2d
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy)
            fw = 0.15 * ratio
            self.hp_fill.scale = (max(0.001, fw), 0.010)
            self.hp_fill.position = (ux - (0.15 - fw) * 0.5, uy)
            self.label_text.position = (ux, uy + 0.014)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, True)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

        speech_txt = str(getattr(m, "speech_text", "") or "")
        if self._allow_speech_ui and p2d is not None and speech_txt and time_s < float(getattr(m, "speech_until", 0.0)):
            ux, uy = p2d
            if self._last_bubble != speech_txt:
                self._last_bubble = speech_txt
                self.bubble_text.text = textwrap.fill(speech_txt, width=34)
                raw_w = getattr(self.bubble_text, "width", 0.0)
                raw_h = getattr(self.bubble_text, "height", 0.0)
                tw = (float(raw_w) if isinstance(raw_w, (int, float)) else 0.24) * float(self.bubble_text.scale_x)
                th = (float(raw_h) if isinstance(raw_h, (int, float)) else 0.04) * float(self.bubble_text.scale_y)
                self.bubble_bg.scale = (max(0.15, tw + 0.030), max(0.034, th + 0.018))
            y_off = 0.052 if show_ui else 0.018
            by = uy + y_off + float(self.bubble_bg.scale_y) * 0.5
            self.bubble_bg.position = (ux, by)
            self.bubble_text.position = (ux, by)
            _set_enabled(self.bubble_bg, True)
            _set_enabled(self.bubble_text, True)
        else:
            _set_enabled(self.bubble_bg, False)
            _set_enabled(self.bubble_text, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text, self.bubble_bg, self.bubble_text):
            destroy(e)


class RogueMercenaryVisual:
    """Forestman-proportioned dark-clad leather Shadow-Rogue with ninja cowl & facemask/bandana,
    conditional shadow-stealth, and live 3D weapon (dual-wield, 1H, or 2H) & armor display."""

    _DEFAULT_TORSO_RGB = (30, 32, 38)
    _DEFAULT_SLEEVE_RGB = (30, 32, 38)
    _DEFAULT_LEG_RGB = (20, 22, 28)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.21
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, str, str, str, str] | None = None
        self._weapon_mode: str = "dual_wield"
        self._was_flashing = False
        self._last_visual_mode: tuple[bool, bool, bool] | None = (False, False, False)

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        leather_blk = self._DEFAULT_TORSO_RGB
        leather_dk = self._DEFAULT_LEG_RGB
        leather_br = (58, 46, 38)
        bandana = (24, 26, 34)
        scarf_trim = (78, 30, 38)
        buckle = (146, 154, 168)
        skin = (224, 186, 154)
        eye_dark = (22, 24, 30)
        eye_white = (232, 236, 242)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0)) -> Entity:
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._parts.append([e, rgb])
            return e

        # Legs & wrapped shin-guard stealth boots (Forestman humanoid proportions)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.56, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        self._leg_meshes: list[Entity] = []
        for leg in (self.leg_l, self.leg_r):
            self._leg_meshes.append(part((0.0, -0.24, 0.0), (0.19, 0.46, 0.21), leather_dk, par=leg))
            part((0.0, -0.46, 0.03), (0.21, 0.16, 0.26), leather_br, par=leg)
            part((0.0, -0.34, 0.0), (0.21, 0.07, 0.23), leather_br, par=leg)

        # Dark leather jerkin, cross-chest strap, utility belt & shoulder capelet
        self._torso_mesh = part((0.0, 0.94, 0.0), (0.56, 0.68, 0.34), leather_blk)
        part((0.0, 1.24, 0.0), (0.60, 0.12, 0.38), scarf_trim)
        self._default_chest_parts: list[Entity] = [
            part((0.0, 0.68, 0.0), (0.59, 0.12, 0.37), leather_br),
            part((0.0, 0.68, 0.195), (0.13, 0.11, 0.04), buckle),
            part((-0.24, 0.68, 0.18), (0.12, 0.13, 0.08), leather_dk),
            part((0.24, 0.68, 0.18), (0.12, 0.13, 0.08), leather_dk),
            part((0.0, 0.96, 0.185), (0.10, 0.62, 0.03), leather_br, rot=(0, 0, -28)),
            part((0.0, 0.90, -0.215), (0.48, 0.58, 0.07), leather_dk),
        ]

        # Head: Ninja cowl + mouth/nose facemask bandana leaving ONLY the eyes visible!
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.32, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.40, 0.40), leather_blk, par=self.head_pivot)
        part((0.0, 0.24, 0.206), (0.34, 0.11, 0.022), skin, par=self.head_pivot)
        part((-0.09, 0.24, 0.222), (0.08, 0.055, 0.018), eye_white, par=self.head_pivot)
        part((0.09, 0.24, 0.222), (0.08, 0.055, 0.018), eye_white, par=self.head_pivot)
        part((-0.09, 0.24, 0.234), (0.045, 0.045, 0.014), eye_dark, par=self.head_pivot)
        part((0.09, 0.24, 0.234), (0.045, 0.045, 0.014), eye_dark, par=self.head_pivot)
        part((0.0, 0.09, 0.11), (0.44, 0.20, 0.25), bandana, par=self.head_pivot)
        part((0.0, 0.165, 0.242), (0.40, 0.032, 0.018), scarf_trim, par=self.head_pivot)
        part((-0.07, 0.16, -0.25), (0.07, 0.26, 0.05), scarf_trim, par=self.head_pivot, rot=(18, 0, 12))
        part((0.07, 0.14, -0.25), (0.07, 0.22, 0.05), bandana, par=self.head_pivot, rot=(22, 0, -14))
        self._default_head_parts: list[Entity] = [
            part((0.0, 0.36, 0.01), (0.45, 0.12, 0.45), leather_dk, par=self.head_pivot),
            part((0.0, 0.445, -0.02), (0.38, 0.08, 0.38), leather_blk, par=self.head_pivot),
        ]

        # Arms with dark leather bracers & dynamic weapon attachment pivots
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 1.15, 0.0))
        self._arm_l_mesh = part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), leather_blk, par=self.arm_l)
        part((0.0, -0.38, 0.0), (0.20, 0.14, 0.22), leather_br, par=self.arm_l)
        part((0.0, -0.46, 0.02), (0.15, 0.13, 0.17), leather_dk, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.15, 0.0))
        self._arm_r_mesh = part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), leather_blk, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.20, 0.14, 0.22), leather_br, par=self.arm_r)
        part((0.0, -0.46, 0.02), (0.15, 0.13, 0.17), leather_dk, par=self.arm_r)

        self.weapon_r_piv = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.06))
        self.weapon_l_piv = Entity(parent=self.arm_l, position=(0.0, -0.46, 0.06))
        self.weapon_2h_piv = Entity(parent=self.body_pivot, position=(0.0, 0.96, 0.40), rotation=(-88.0, 0.0, 0.0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(12, 14, 22, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(12, 20, 16, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(76, 232, 134), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(158, 250, 186), enabled=False),
            10,
        )
        self.bubble_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 238), enabled=False),
            11,
        )
        self.bubble_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(28, 24, 22), use_tags=False, enabled=False),
            12,
        )
        self._last_bubble: str = ""
        self._allow_speech_ui: bool = True
        self._sync_equipped_gear()

    def _set_base_part_rgb(self, target_ent: Entity, rgb: tuple[int, int, int]) -> None:
        target_ent.color = color.rgb32(*rgb)
        for pair in self._parts:
            if pair[0] is target_ent:
                pair[1] = rgb
                break

    def _sync_equipped_gear(self) -> None:
        key = _merc_equip_snapshot(self.monster)
        if key == self._equipped_key:
            return
        self._equipped_key = key
        for ent, _, _ in self._equip_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._equip_parts.clear()

        inv = getattr(self.monster, "inventory", None)
        eq_wpn = inv.get_equipped("weapon") if inv is not None else None
        eq_off = inv.get_equipped("offhand") if inv is not None else None
        eq_head = inv.get_equipped("armor", "head") if inv is not None else None
        eq_chest = inv.get_equipped("armor", "chest") if inv is not None else None
        eq_legs = inv.get_equipped("armor", "legs") if inv is not None else None

        def overlay(pos, sc, rgb, parent=None) -> Entity:
            ent = Entity(
                parent=parent or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._equip_parts.append((ent, rgb, False))
            return ent

        # 1. Weapon & Offhand
        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        if self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self.weapon_2h_piv.position = (0.0, 0.96, 0.40)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
            self.arm_l.rotation = (-74.0, 0.0, -40.0)
            self.arm_r.rotation = (-66.0, 0.0, 40.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self.weapon_r_piv.rotation = (-8.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-8.0, 0.0, 0.0)
            self.arm_l.rotation = (-20.0, 0.0, 0.0)
            self.arm_r.rotation = (-22.0, 0.0, 0.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts_r)
            self.weapon_r_piv.rotation = (-32.0, 0.0, 0.0)
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (-18.0, 0.0, 0.0)
        else:
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (0.0, 0.0, 0.0)

        if eq_off is not None and self._weapon_mode in ("one_handed", "unarmed"):
            self._equip_parts.extend(build_held_shield_parts(self.weapon_l_piv))
            self.weapon_l_piv.rotation = (0.0, 0.0, 0.0)

        # 2. Chest Armor
        for dp in self._default_chest_parts:
            dp.enabled = eq_chest is None
        if eq_chest is None:
            self._set_base_part_rgb(self._torso_mesh, self._DEFAULT_TORSO_RGB)
            self._set_base_part_rgb(self._arm_l_mesh, self._DEFAULT_SLEEVE_RGB)
            self._set_base_part_rgb(self._arm_r_mesh, self._DEFAULT_SLEEVE_RGB)
        else:
            torso_rgb, sleeve_rgb, trim_rgb, style = resolve_armor_visual_palette(eq_chest, "robe")
            self._set_base_part_rgb(self._torso_mesh, torso_rgb)
            self._set_base_part_rgb(self._arm_l_mesh, sleeve_rgb)
            self._set_base_part_rgb(self._arm_r_mesh, sleeve_rgb)
            if style == "robe":
                overlay((0.0, 0.44, 0.0), (0.58, 0.34, 0.38), torso_rgb)
                overlay((0.0, 0.29, 0.0), (0.60, 0.08, 0.40), trim_rgb)
                overlay((0.0, 0.90, 0.192), (0.14, 0.54, 0.032), trim_rgb)
            elif style == "plate":
                overlay((0.0, 0.91, 0.0), (0.60, 0.52, 0.38), torso_rgb)
                overlay((0.0, 0.94, 0.212), (0.24, 0.20, 0.032), trim_rgb)
                overlay((0.0, 0.03, 0.0), (0.23, 0.15, 0.25), trim_rgb, parent=self.arm_l)
                overlay((0.0, 0.03, 0.0), (0.23, 0.15, 0.25), trim_rgb, parent=self.arm_r)
            else:
                overlay((0.0, 0.68, 0.0), (0.60, 0.10, 0.38), trim_rgb)

        # 3. Head Armor
        for hp in self._default_head_parts:
            hp.enabled = eq_head is None
        if eq_head is not None:
            h_rgb, _, h_acc, h_style = resolve_armor_visual_palette(eq_head, "robe")
            if h_style == "plate":
                overlay((0.0, 0.36, 0.0), (0.47, 0.22, 0.47), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.275, 0.254), (0.38, 0.055, 0.024), (24, 28, 36), parent=self.head_pivot)
                overlay((0.0, 0.50, 0.0), (0.10, 0.09, 0.40), h_acc, parent=self.head_pivot)
            elif h_style == "robe":
                overlay((0.0, 0.40, 0.0), (0.48, 0.14, 0.48), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.23, -0.23), (0.44, 0.32, 0.08), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.35, 0.256), (0.44, 0.06, 0.024), h_acc, parent=self.head_pivot)
            else:
                overlay((0.0, 0.39, 0.0), (0.47, 0.16, 0.47), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.33, 0.0), (0.49, 0.06, 0.49), h_acc, parent=self.head_pivot)

        # 4. Leg Armor
        if eq_legs is None:
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, self._DEFAULT_LEG_RGB)
        else:
            l_rgb, _, l_acc, l_style = resolve_armor_visual_palette(eq_legs, "tunic")
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, l_rgb)
            if l_style == "plate":
                overlay((0.0, -0.20, 0.132), (0.22, 0.13, 0.032), l_acc, parent=self.leg_l)
                overlay((0.0, -0.20, 0.132), (0.22, 0.13, 0.032), l_acc, parent=self.leg_r)

        self._last_visual_mode = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self._sync_equipped_gear()
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.42)
            self.body_pivot.rotation = (-90.0 * fall, 0.0, 0.0)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.06
        self.body_pivot.rotation = (8.0 * m.speed_ratio, 0.0, 0.0)
        self.leg_l.rotation_x = stride * 32.0
        self.leg_r.rotation_x = -stride * 32.0
        if self._weapon_mode == "two_handed":
            sway = stride * 4.5
            chop = 68.0 * math.sin(min(1.0, m.attack_swing_timer / 0.30) * math.pi) if m.attack_swing_timer > 0.0 else 0.0
            self.arm_l.rotation = (-74.0 + sway + chop * 0.45, 0.0, -40.0)
            self.arm_r.rotation = (-66.0 + sway + chop * 0.45, 0.0, 40.0)
            self.weapon_2h_piv.position = (0.0, 0.96 - chop * 0.002, 0.40 + chop * 0.002)
            self.weapon_2h_piv.rotation = (-88.0 + chop, 0.0, 0.0)
        elif self._weapon_mode == "dual_wield":
            swing = -78.0 * math.sin(m.attack_swing_timer * 13.0) if m.attack_swing_timer > 0.0 else (-22.0 + stride * 26.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)
            self.arm_l.rotation = (-swing * 0.65 - 18.0, 0.0, 0.0)
        elif self._weapon_mode == "one_handed":
            self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
            swing = -84.0 * math.sin(m.attack_swing_timer * 11.0) if m.attack_swing_timer > 0.0 else (stride * 24.0 - 18.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)
        else:
            self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
            swing = -72.0 * math.sin(m.attack_swing_timer * 11.0) if m.attack_swing_timer > 0.0 else (stride * 24.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)

        # Solid opaque dark leather normally; translucent shadow-stealth ONLY when stealth_active triggers!
        in_stealth = bool(getattr(m, "stealth_active", False))
        phased = getattr(m, "stealth_flash_timer", 0.0) > 0.0
        flashing = m.hit_flash_timer > 0.0
        mode = (flashing, phased, in_stealth)
        if in_stealth or phased or mode != self._last_visual_mode:
            self._last_visual_mode = mode
            alpha = 105 if phased else (int(138 + 26 * math.sin(time_s * 4.2 + self._phase)) if in_stealth else 255)
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgba32(255, 132, 122, 235)
                elif phased:
                    ent.color = color.rgba32(138, 226, 255, alpha)
                elif in_stealth:
                    ent.color = color.rgba32(rgb[0], rgb[1], rgb[2], alpha)
                else:
                    ent.color = color.rgb32(*rgb)
            for ent, rgb, is_unlit in self._equip_parts:
                if is_unlit and not (flashing or phased or in_stealth):
                    ent.color = color.rgb32(*rgb)
                elif flashing:
                    ent.color = color.rgba32(255, 132, 122, 235)
                elif phased:
                    ent.color = color.rgba32(138, 226, 255, alpha)
                elif in_stealth:
                    ent.color = color.rgba32(rgb[0], rgb[1], rgb[2], alpha)
                else:
                    ent.color = color.rgb32(*rgb)

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        p2d = _world_to_ui(Vec3(m.x, m.y + 2.08, m.z)) if dist2 < 34.0 * 34.0 else None
        if show_ui and p2d is not None:
            ux, uy = p2d
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy)
            fw = 0.14 * ratio
            self.hp_fill.scale = (max(0.001, fw), 0.010)
            self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
            self.label_text.position = (ux, uy + 0.014)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, True)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

        speech_txt = str(getattr(m, "speech_text", "") or "")
        if self._allow_speech_ui and p2d is not None and speech_txt and time_s < float(getattr(m, "speech_until", 0.0)):
            ux, uy = p2d
            if self._last_bubble != speech_txt:
                self._last_bubble = speech_txt
                self.bubble_text.text = textwrap.fill(speech_txt, width=34)
                raw_w = getattr(self.bubble_text, "width", 0.0)
                raw_h = getattr(self.bubble_text, "height", 0.0)
                tw = (float(raw_w) if isinstance(raw_w, (int, float)) else 0.24) * float(self.bubble_text.scale_x)
                th = (float(raw_h) if isinstance(raw_h, (int, float)) else 0.04) * float(self.bubble_text.scale_y)
                self.bubble_bg.scale = (max(0.15, tw + 0.030), max(0.034, th + 0.018))
            y_off = 0.052 if show_ui else 0.018
            by = uy + y_off + float(self.bubble_bg.scale_y) * 0.5
            self.bubble_bg.position = (ux, by)
            self.bubble_text.position = (ux, by)
            _set_enabled(self.bubble_bg, True)
            _set_enabled(self.bubble_text, True)
        else:
            _set_enabled(self.bubble_bg, False)
            _set_enabled(self.bubble_text, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text, self.bubble_bg, self.bubble_text):
            destroy(e)


class LanternTurtleVisual:
    """Peaceful moss-shelled Lantern Fen turtle carrying a warm glowing lantern-fungus crest on its back."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.23
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing = False

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        shell_dk = (44, 68, 46)
        shell_mid = (66, 98, 62)
        moss_lt = (94, 146, 78)
        skin_olive = (104, 128, 84)
        belly = (168, 158, 124)
        eye_amber = (255, 206, 86)
        lantern_glow = (255, 218, 96)
        lantern_core = (255, 246, 178)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False) -> Entity:
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # Belly plastron + sturdy layered mossy carapace dome
        part((0.0, 0.14, 0.0), (0.62, 0.10, 0.76), belly)
        part((0.0, 0.28, 0.0), (0.72, 0.24, 0.86), shell_dk)
        part((0.0, 0.42, 0.0), (0.56, 0.16, 0.68), shell_mid)
        part((0.0, 0.50, -0.02), (0.38, 0.09, 0.48), moss_lt)
        # Tiny mossy twig & warm glowing marsh-lantern crest perched on its shell!
        part((0.0, 0.62, -0.02), (0.08, 0.22, 0.08), (74, 54, 36))
        self._lantern_bulb = part((0.0, 0.76, -0.02), (0.20, 0.20, 0.20), lantern_glow, rot=(0, 45, 0), emissive=True)
        part((0.0, 0.76, -0.02), (0.10, 0.10, 0.10), lantern_core, emissive=True)

        # Curious bobbing head & tiny tail
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.24, 0.44))
        part((0.0, 0.02, 0.12), (0.24, 0.20, 0.28), skin_olive, par=self.head_pivot)
        part((-0.11, 0.06, 0.20), (0.05, 0.05, 0.05), eye_amber, par=self.head_pivot, emissive=True)
        part((0.11, 0.06, 0.20), (0.05, 0.05, 0.05), eye_amber, par=self.head_pivot, emissive=True)
        part((0.0, 0.18, -0.48), (0.10, 0.08, 0.16), skin_olive)

        # Four stubby clawed marsh legs
        self._legs: list[Entity] = []
        for lx, lz in ((-0.34, 0.26), (0.34, 0.26), (-0.34, -0.26), (0.34, -0.26)):
            lp = Entity(parent=self.body_pivot, position=(lx, 0.16, lz))
            part((0.0, -0.08, 0.02), (0.16, 0.16, 0.20), skin_olive, par=lp)
            self._legs.append(lp)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.86, 0.03, 0.98),
            color=color.rgba32(14, 18, 20, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.025, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.12, 0.013), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.114, 0.008), color=color.rgb32(118, 224, 146), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.60, color=color.rgb32(252, 232, 152), enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return
        dx_c = m.x - px
        dz_c = m.z - pz
        dist2 = dx_c * dx_c + dz_c * dz_c
        near = dist2 <= 90.0 * 90.0
        _set_enabled(self.root, near)
        _set_enabled(self.shadow, near and m.alive)
        if not near:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)
        if not m.alive:
            p = min(1.0, m.death_timer / 0.65)
            self.body_pivot.rotation_z = p * 180.0
            self.body_pivot.y = 0.22 * p
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return
        spd = math.hypot(m.vx, m.vz)
        waddle = math.sin(time_s * 5.0 + self._phase) * min(1.0, spd / 0.4)
        for idx, lp in enumerate(self._legs):
            lp.rotation_x = (waddle if idx % 2 == 0 else -waddle) * 22.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.6 + self._phase) * 14.0
        pulse = 0.92 + 0.14 * math.sin(time_s * 3.8 + self._phase)
        self._lantern_bulb.scale = (0.20 * pulse, 0.20 * pulse, 0.20 * pulse)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 < 24.0 * 24.0:
            p2d = _world_to_ui(Vec3(m.x, m.y + 1.15, m.z))
            if p2d is not None:
                ux, uy = p2d
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                self.hp_bg.position = (ux, uy)
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                fw = 0.114 * ratio
                self.hp_fill.scale = (max(0.001, fw), 0.008)
                self.hp_fill.position = (ux - (0.114 - fw) * 0.5, uy)
                self.label_text.position = (ux, uy + 0.012)
            else:
                for e in (self.hp_bg, self.hp_fill, self.label_text):
                    _set_enabled(e, False)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)


class MachineElfVisual:
    """Diminutive (~half Goblin height, ~0.58u tall) self-transforming geometric Fiend composed
    of multiple independently spinning polyhedral parts (halo motes, faceted head, axial ear-prisms,
    counter-rotating torso gimbal & hyper-core, satellite hand gyros, and lower prism ring).
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase: float = (abs(hash(monster.id)) % 100) * 0.19
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False
        self._last_label: str = ""

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        gold = (250, 206, 68)
        teal = (56, 232, 218)
        cyan = (78, 214, 255)
        violet = (158, 72, 248)
        magenta = (242, 74, 198)
        coral = (255, 126, 66)
        indigo = (74, 48, 176)
        eye_lime = (218, 255, 84)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False) -> Entity:
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((e, rgb))
            return e

        # 1. Lower spinning geometric pedestal / leg-ring (y = 0.12)
        self.lower_piv = Entity(parent=self.body_pivot, position=(0.0, 0.12, 0.0))
        part((0.0, -0.025, 0.0), (0.046, 0.056, 0.046), indigo, par=self.lower_piv, rot=(45, 45, 0))
        for i in range(4):
            ang = i * (math.pi * 0.5)
            c_leg = teal if i % 2 == 0 else violet
            part(
                (math.cos(ang) * 0.074, 0.008, math.sin(ang) * 0.074),
                (0.040, 0.040, 0.040),
                c_leg,
                par=self.lower_piv,
                rot=(35, i * 45, 35),
            )

        # 2. Outer spinning brass-gold torso gimbal frame (y = 0.28, hollow 0.18x0.18 square)
        self.torso_outer_piv = Entity(parent=self.body_pivot, position=(0.0, 0.28, 0.0))
        part((0.0, 0.082, 0.0), (0.190, 0.026, 0.028), gold, par=self.torso_outer_piv)
        part((0.0, -0.082, 0.0), (0.190, 0.026, 0.028), gold, par=self.torso_outer_piv)
        part((-0.082, 0.0, 0.0), (0.026, 0.138, 0.028), gold, par=self.torso_outer_piv)
        part((0.082, 0.0, 0.0), (0.026, 0.138, 0.028), gold, par=self.torso_outer_piv)

        # 3. Counter-spinning radiant magenta/cyan inner torso hyper-core (y = 0.28)
        self.torso_inner_piv = Entity(parent=self.body_pivot, position=(0.0, 0.28, 0.0))
        part((0.0, 0.0, 0.0), (0.092, 0.092, 0.092), magenta, par=self.torso_inner_piv, rot=(35, 45, 20), emissive=True)
        part((0.0, 0.0, 0.0), (0.056, 0.118, 0.056), cyan, par=self.torso_inner_piv, emissive=True)

        # 4. Pair of orbiting/spinning geometric satellite hands (x = +-0.165, y = 0.29)
        self.arm_l_piv = Entity(parent=self.body_pivot, position=(-0.165, 0.29, 0.0))
        part((0.0, 0.0, 0.0), (0.078, 0.024, 0.078), cyan, par=self.arm_l_piv, rot=(0, 30, 0))
        part((0.0, 0.0, 0.0), (0.038, 0.096, 0.038), coral, par=self.arm_l_piv, rot=(25, 0, 25), emissive=True)

        self.arm_r_piv = Entity(parent=self.body_pivot, position=(0.165, 0.29, 0.0))
        part((0.0, 0.0, 0.0), (0.078, 0.024, 0.078), cyan, par=self.arm_r_piv, rot=(0, -30, 0))
        part((0.0, 0.0, 0.0), (0.038, 0.096, 0.038), coral, par=self.arm_r_piv, rot=(-25, 0, -25), emissive=True)

        # 5. Faceted spinning geometric elf head + non-clipping glowing eyes (y = 0.445)
        self.head_spin_piv = Entity(parent=self.body_pivot, position=(0.0, 0.445, 0.0))
        part((0.0, 0.0, 0.0), (0.116, 0.116, 0.116), violet, par=self.head_spin_piv, rot=(35, 45, 35))
        part((0.0, 0.0, 0.0), (0.148, 0.034, 0.148), teal, par=self.head_spin_piv, rot=(0, 22, 0))
        # Forward-facing glowing geometric eyes cleanly proud outside max spinning radius (z = 0.116)
        part((-0.038, 0.452, 0.116), (0.032, 0.024, 0.018), eye_lime, emissive=True)
        part((0.038, 0.452, 0.116), (0.032, 0.024, 0.018), eye_lime, emissive=True)

        # 6. Pointed geometric elf-ear prisms angling outward & spinning axially!
        self._ear_l_mount = Entity(parent=self.body_pivot, position=(-0.125, 0.462, -0.005), rotation=(0, -12, 24))
        self.ear_l_spin = Entity(parent=self._ear_l_mount)
        part((-0.032, 0.0, 0.0), (0.068, 0.034, 0.034), teal, par=self.ear_l_spin, rot=(45, 0, 0))
        part((-0.082, 0.0, 0.0), (0.044, 0.020, 0.020), gold, par=self.ear_l_spin, emissive=True)

        self._ear_r_mount = Entity(parent=self.body_pivot, position=(0.125, 0.462, -0.005), rotation=(0, 12, -24))
        self.ear_r_spin = Entity(parent=self._ear_r_mount)
        part((0.032, 0.0, 0.0), (0.068, 0.034, 0.034), teal, par=self.ear_r_spin, rot=(45, 0, 0))
        part((0.082, 0.0, 0.0), (0.044, 0.020, 0.020), gold, par=self.ear_r_spin, emissive=True)

        # 7. Tiny jester-crown fractal halo ring spinning overhead (y = 0.565, top ~0.585u — half Goblin height!)
        self.halo_piv = Entity(parent=self.body_pivot, position=(0.0, 0.565, 0.0))
        for i in range(4):
            ang = i * (math.pi * 0.5)
            mc = gold if i % 2 == 0 else cyan
            part(
                (math.cos(ang) * 0.086, 0.0, math.sin(ang) * 0.086),
                (0.034, 0.034, 0.034),
                mc,
                par=self.halo_piv,
                rot=(45, 45, 0),
                emissive=True,
            )

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.34, 0.025, 0.34),
            color=color.rgba32(18, 12, 34, 110),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.025, monster.z),
        )
        self.hp_bg = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.116, 0.013), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _ui_layer(Entity(parent=ui_root, model="quad", scale=(0.110, 0.008), color=color.rgb32(236, 72, 188), enabled=False), 9)
        self.label_text = _ui_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.54, color=color.rgb32(226, 246, 255), use_tags=False, enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (56.0 * 56.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)

        if not m.alive:
            p = min(1.0, m.death_timer / 0.45)
            sc = max(0.05, 1.0 - p * 0.92)
            self.body_pivot.scale = (sc, sc, sc)
            self.body_pivot.y = 0.25 * p
            self.body_pivot.rotation_y = p * 540.0
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self.body_pivot.scale = (1.0, 1.0, 1.0)
        t = time_s + self._phase
        cast_boost = 2.4 if float(getattr(m, "cast_anim_timer", 0.0)) > 0.0 else 1.0

        # Gentle hovering bob + trippy multi-axis independent spinning on every geometric sub-assembly!
        self.body_pivot.y = 0.03 + math.sin(t * 4.2) * 0.035
        self.lower_piv.rotation = (math.sin(t * 3.1) * 14.0, -t * 210.0 * cast_boost, math.cos(t * 2.7) * 14.0)
        self.torso_outer_piv.rotation = (t * 145.0 * cast_boost, t * 195.0 * cast_boost, t * 85.0)
        self.torso_inner_piv.rotation = (-t * 260.0 * cast_boost, -t * 180.0 * cast_boost, t * 220.0)
        self.arm_l_piv.rotation = (t * 310.0 * cast_boost, -t * 240.0, t * 190.0)
        self.arm_r_piv.rotation = (-t * 310.0 * cast_boost, t * 240.0, -t * 190.0)
        self.arm_l_piv.y = 0.29 + math.sin(t * 5.6) * 0.025
        self.arm_r_piv.y = 0.29 - math.sin(t * 5.6) * 0.025
        self.head_spin_piv.rotation = (math.sin(t * 3.8) * 22.0, t * 230.0 * cast_boost, math.cos(t * 3.4) * 22.0)
        self.ear_l_spin.rotation_x = t * 340.0 * cast_boost
        self.ear_r_spin.rotation_x = -t * 340.0 * cast_boost
        self.halo_piv.rotation = (math.sin(t * 2.9) * 16.0, -t * 275.0 * cast_boost, math.cos(t * 2.5) * 16.0)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 <= (24.0 * 24.0):
            p2d = _world_to_ui(Vec3(m.x, m.y + 0.88, m.z))
            if p2d is not None:
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.110 * ratio
                self.hp_fill.scale = (max(0.002, fw), 0.008)
                self.hp_fill.position = (ux - (0.110 - fw) * 0.5, uy)
                lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
                if self._last_label != lbl:
                    self._last_label = lbl
                    self.label_text.text = lbl
                self.label_text.position = (ux, uy + 0.018)
                for e in (self.hp_bg, self.hp_fill, self.label_text):
                    _set_enabled(e, True)
            else:
                for e in (self.hp_bg, self.hp_fill, self.label_text):
                    _set_enabled(e, False)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)


MONSTER_VISUAL_BUILDERS = {
    "skeleton": SkeletonVisual,
    "zombie": ZombieVisual,
    "mummy": MummyVisual,
    "ghost": GhostVisual,
    "mage": MageVisual,
    "undead_cleric": UndeadClericVisual,
    "acolyte": AcolyteVisual,
    "hierophant": HierophantVisual,
    "censer_bearer": CenserBearerVisual,
    "brimstone_imp": BrimstoneImpVisual,
    "soot_imp": SootImpVisual,
    "seer": SeerVisual,
    "overseer": OverseerVisual,
    "tesseract": TesseractVisual,
    "arch_tesseract": ArchTesseractVisual,
    "machine_elf": MachineElfVisual,
    "echo_shade": EchoShadeVisual,
    "ozone": OzoneVisual,
    "ink_blot": InkBlotVisual,
    "quicksilver": QuicksilverVisual,
    "cosmic_tear": CosmicTearVisual,
    "seaweed": SeaweedVisual,
    "badger": BadgerVisual,
    "bear": BearVisual,
    "brown_bear": BrownBearVisual,
    "yeti": YetiVisual,
    "snow_wolf": SnowWolfVisual,
    "brown_horse": BrownHorseVisual,
    "chapel_guardian": ChapelGuardianVisual,
    "dwarven_miner": DwarvenMinerVisual,
    "zombie_dwarf": ZombieDwarfVisual,
    "mushroom": MushroomVisual,
    "red_salamander": RedSalamanderVisual,
    "goblin": GoblinVisual,
    "orc": OrcVisual,
    "ogre": OgreVisual,
    "ogre_mage": OgreMageVisual,
    "pirate": PirateVisual,
    "barnacled_hulk": BarnacledHulkVisual,
    "sea_hag": SeaHagVisual,
    "drowned_deckhand": DrownedDeckhandVisual,
    "keep_sapper": KeepSapperVisual,
    "banner_shaman": BannerShamanVisual,
    "petrified_golem": PetrifiedGolemVisual,
    "dread_skull": DreadSkullVisual,
    "candelabra_wraith": CandelabraWraithVisual,
    "sconce_crawler": SconceCrawlerVisual,
    "merc_barbarian": BarbarianMercenaryVisual,
    "merc_rogue": RogueMercenaryVisual,
    "forestman": ForestmanVisual,
    "crownwatch_guard": CrownwatchGuardVisual,
    "penguin": PenguinVisual,
    "butterfly": ButterflyVisual,
    "squirrel": SquirrelVisual,
    "stoat": StoatVisual,
    "frog": FrogVisual,
    "lantern_turtle": LanternTurtleVisual,
    "lizard": LizardVisual,
    "crab": CrabVisual,
    "glow_moth": GlowMothVisual,
    "firefly": FireflyVisual,
    "snake": SnakeVisual,
    "sara": SaraVisual,
    "church_mouse": ChurchMouseVisual,
    "loot_chest": LootChestVisual,
}


