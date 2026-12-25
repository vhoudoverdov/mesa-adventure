"""Undead family 3D monster rigs (tombs, chapels, sunken grottoes)."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Mage, Monster
from assets.monsters.visuals._common import _CompactHumanoidVisual, _set_enabled, _plate_layer, _world_to_plate
from assets.monsters.visuals._common import _PartBuilder


class SkeletonVisual:
    """Cartoony, articulated 3D Skeleton (~same height as explorer, with skull, ribcage, and glowing eyes)."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Skeleton rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        bone((0.0, -0.25, 0.0), (0.11, 0.50, 0.11), ivory, par=self.leg_l)
        bone((0.0, -0.26, 0.0), (0.14, 0.10, 0.14), joint, par=self.leg_l)
        bone((0.0, -0.52, 0.05), (0.14, 0.08, 0.24), ivory_shade, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        bone((0.0, -0.25, 0.0), (0.11, 0.50, 0.11), ivory, par=self.leg_r)
        bone((0.0, -0.26, 0.0), (0.14, 0.10, 0.14), joint, par=self.leg_r)
        bone((0.0, -0.52, 0.05), (0.14, 0.08, 0.24), ivory_shade, par=self.leg_r)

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

        # Expressive oversized cartoony Skull (cranium + recessed jaw + proud eye/nose/mouth features — zero coplanar Z)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        bone((0.0, 0.23, 0.0), (0.46, 0.38, 0.44), ivory, par=self.head_pivot)
        # Protruding cartoony jaw (recessed 0.015u behind cranium front) + toothy grin line
        bone((0.0, 0.01, 0.05), (0.30, 0.12, 0.31), ivory_shade, par=self.head_pivot)
        bone((0.0, 0.015, 0.212), (0.22, 0.036, 0.025), socket_dark, par=self.head_pivot)
        # Dark eye sockets + nose hole (proud of cranium front Z=+0.220)
        bone((-0.11, 0.25, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        bone((0.11, 0.25, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        bone((0.0, 0.14, 0.215), (0.06, 0.07, 0.04), socket_dark, par=self.head_pivot)

        # Glowing cartoony pupils (red-orange when aggressive/engaged, cool ghostly teal when passive)
        eye_rgb = (255, 76, 52) if monster.temperament == "aggressive" else (126, 224, 242)
        self.eye_l = bone((-0.11, 0.25, 0.242), (0.055, 0.055, 0.024), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = bone((0.11, 0.25, 0.242), (0.055, 0.055, 0.024), eye_rgb, par=self.head_pivot, emissive=True)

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
        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Skeleton for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + 2.02, m.z))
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


class ZombieVisual:
    """Shambling, ghoulish 3D Zombie with gray-blue rotting skin, tattered rags, and hunched gait.

    `DwellerVisual` reuses this rig by overriding the class-level palette / scale / eye hooks below.
    """

    PALETTE: dict[str, tuple[int, int, int]] = {
        "skin": (118, 142, 152),
        "skin_bruised": (86, 106, 120),
        "rot_patch": (104, 126, 94),
        "wound": (134, 56, 64),
        "rag_dark": (62, 56, 52),
        "rag_torn": (82, 74, 66),
        "socket_dark": (22, 24, 30),
        "tooth": (206, 198, 158),
    }
    BODY_SCALE: float = 1.0
    SHADOW_SCALE: float = 0.82
    PLATE_Y: float = 2.04
    EYE_ANGRY: tuple[int, int, int] = (255, 72, 48)
    EYE_CALM: tuple[int, int, int] = (176, 232, 92)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Zombie rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, scale=self.BODY_SCALE)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        pal = self.PALETTE
        skin = pal["skin"]
        skin_bruised = pal["skin_bruised"]
        rot_patch = pal["rot_patch"]
        wound = pal["wound"]
        rag_dark = pal["rag_dark"]
        rag_torn = pal["rag_torn"]
        socket_dark = pal["socket_dark"]
        tooth = pal["tooth"]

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
        part((0.0, -0.37, 0.0), (0.145, 0.22, 0.145), skin_bruised, par=self.leg_l)
        part((0.0, -0.52, 0.05), (0.18, 0.09, 0.27), skin, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.56, 0.0))
        part((0.0, -0.18, 0.0), (0.19, 0.34, 0.20), rag_torn, par=self.leg_r)
        part((0.0, -0.40, 0.0), (0.145, 0.16, 0.145), skin, par=self.leg_r)
        part((0.0, -0.52, 0.05), (0.18, 0.09, 0.27), skin_bruised, par=self.leg_r)

        # Hunched, bulky rotting torso in tattered burial rags + exposed ghoulish chest wound
        part((0.0, 0.62, 0.0), (0.46, 0.18, 0.28), rag_dark)
        part((0.0, 0.90, 0.0), (0.52, 0.48, 0.30), rag_torn)
        # Torn rag strips & necrotic skin showing through
        part((-0.14, 0.96, 0.155), (0.20, 0.22, 0.04), skin)
        part((0.12, 0.84, 0.155), (0.18, 0.16, 0.04), wound)
        part((0.12, 0.86, 0.175), (0.13, 0.035, 0.03), tooth)
        part((0.12, 0.80, 0.175), (0.13, 0.035, 0.03), tooth)
        part((-0.10, 0.82, -0.155), (0.24, 0.20, 0.04), rot_patch)
        # Uneven hunched shoulders (spaced cleanly clear of arm pivots)
        part((-0.20, 1.14, 0.02), (0.18, 0.16, 0.24), skin_bruised)
        part((0.20, 1.10, 0.02), (0.18, 0.14, 0.24), rag_dark)

        # Thick gray-blue outstretched arms with mottled rot patches & gnarled hands
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.38, 1.10, 0.02))
        part((0.0, -0.12, 0.0), (0.175, 0.24, 0.175), rag_dark, par=self.arm_l)
        part((0.0, -0.34, 0.0), (0.135, 0.26, 0.135), skin, par=self.arm_l)
        part((0.015, -0.32, 0.062), (0.07, 0.10, 0.04), rot_patch, par=self.arm_l)
        part((0.0, -0.50, 0.03), (0.16, 0.12, 0.17), skin_bruised, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.38, 1.07, 0.02))
        part((0.0, -0.10, 0.0), (0.175, 0.20, 0.175), rag_torn, par=self.arm_r)
        part((0.0, -0.33, 0.0), (0.135, 0.28, 0.135), skin, par=self.arm_r)
        part((-0.015, -0.28, 0.062), (0.07, 0.09, 0.04), wound, par=self.arm_r)
        part((0.0, -0.50, 0.03), (0.16, 0.12, 0.17), skin_bruised, par=self.arm_r)

        # Lopsided ghoulish head with gray-blue necrotic skin, rot blotches, sunken eyes & slack toothy jaw
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.22, 0.06))
        part((0.0, 0.24, 0.0), (0.48, 0.42, 0.46), skin, par=self.head_pivot)
        # Asymmetric overhanging brow ridge & rotting forehead/cheek blotches (each on distinct X/Z planes)
        part((0.0, 0.37, 0.225), (0.45, 0.08, 0.07), skin_bruised, par=self.head_pivot)
        part((-0.23, 0.31, 0.06), (0.05, 0.11, 0.14), rot_patch, par=self.head_pivot)
        part((0.17, 0.14, 0.222), (0.10, 0.08, 0.04), skin_bruised, par=self.head_pivot)
        part((0.12, 0.445, -0.06), (0.20, 0.05, 0.20), rot_patch, par=self.head_pivot)
        # Slack crooked lower jaw + ghoulish open mouth + uneven yellowed teeth
        part((0.02, -0.01, 0.05), (0.34, 0.13, 0.33), skin_bruised, par=self.head_pivot, rot=(0, 0, -5))
        part((0.01, -0.005, 0.216), (0.25, 0.05, 0.036), socket_dark, par=self.head_pivot)
        part((-0.07, 0.012, 0.240), (0.042, 0.036, 0.026), tooth, par=self.head_pivot)
        part((0.02, -0.018, 0.240), (0.042, 0.036, 0.026), tooth, par=self.head_pivot)
        part((0.09, 0.012, 0.240), (0.042, 0.036, 0.026), tooth, par=self.head_pivot)
        # Sunken hollow eye sockets + nose cavity
        part((-0.11, 0.25, 0.226), (0.13, 0.11, 0.04), socket_dark, par=self.head_pivot)
        part((0.11, 0.245, 0.226), (0.13, 0.10, 0.04), socket_dark, par=self.head_pivot)
        part((0.0, 0.145, 0.226), (0.06, 0.06, 0.04), socket_dark, par=self.head_pivot)

        # Sickly glowing eyes (toxic yellow-green when passive, fiery red-orange when aggressive)
        eye_rgb = self.EYE_ANGRY if monster.temperament == "aggressive" else self.EYE_CALM
        self.eye_l = part((-0.11, 0.25, 0.252), (0.055, 0.055, 0.024), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.11, 0.245, 0.252), (0.050, 0.050, 0.024), eye_rgb, par=self.head_pivot, emissive=True)
        self._build_extras(part)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(self.SHADOW_SCALE, 0.03, self.SHADOW_SCALE),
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

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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

    def _build_extras(self, part) -> None:
        """Hook for subclasses to bolt extra boxes onto the finished Zombie rig."""

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.hp_bg)
        destroy(self.hp_fill)
        destroy(self.label_text)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        """Animate the Zombie for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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
            ecol = color.rgb32(*(self.EYE_ANGRY if angry_eyes else self.EYE_CALM))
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + self.PLATE_Y, m.z))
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


class DwellerVisual(ZombieVisual):
    """Hulking end-game Dweller: the Zombie rig scaled up, green-gray skin, ripped black shirt, red eyes."""

    PALETTE = {
        "skin": (104, 126, 96),
        "skin_bruised": (80, 90, 86),
        "rot_patch": (84, 112, 66),
        "wound": (122, 36, 42),
        "rag_dark": (18, 18, 22),
        "rag_torn": (30, 28, 34),
        "socket_dark": (22, 24, 30),
        "tooth": (196, 190, 150),
    }
    BODY_SCALE = 1.32
    SHADOW_SCALE = 1.1
    PLATE_Y = 2.62
    EYE_ANGRY = (255, 24, 24)
    EYE_CALM = (255, 24, 24)

    def _build_extras(self, part) -> None:
        shirt = (14, 14, 18)
        shirt_edge = (36, 34, 40)
        # Ripped black shirt: ragged tatters hanging over the lower torso (front/back panels stand >= 0.01u
        # proud of the torso faces so nothing is coplanar). The torso rags themselves are already near-black.
        for i, (tx, tl) in enumerate(((-0.17, 0.20), (-0.04, 0.28), (0.09, 0.16), (0.20, 0.24))):
            part((tx, 0.64 - tl * 0.5, 0.16), (0.09, tl, 0.02), shirt if i % 2 == 0 else shirt_edge)
        part((0.0, 0.60, -0.16), (0.44, 0.16, 0.02), shirt_edge)


class RottenVisual(ZombieVisual):
    """Mid-level Rotten: a bloated, moss-and-bile corpse, bigger than a Zombie and smaller than a Dweller,
    with bared ribs, weeping boils and a bone spur jutting from one shoulder."""

    PALETTE = {
        "skin": (134, 132, 82),
        "skin_bruised": (104, 88, 74),
        "rot_patch": (92, 104, 46),
        "wound": (116, 44, 40),
        "rag_dark": (58, 42, 30),
        "rag_torn": (88, 66, 42),
        "socket_dark": (24, 20, 18),
        "tooth": (198, 182, 128),
    }
    BODY_SCALE = 1.16
    SHADOW_SCALE = 0.96
    PLATE_Y = 2.32
    EYE_ANGRY = (255, 150, 30)
    EYE_CALM = (224, 190, 60)

    def _build_extras(self, part) -> None:
        bone = (206, 196, 164)
        boil = (182, 190, 74)
        # Bared ribs over the left flank and swollen boils (each stands proud of the torso faces)
        for i in range(3):
            part((-0.16, 0.90 - i * 0.07, 0.19), (0.17, 0.032, 0.03), bone)
        part((0.14, 0.70, 0.17), (0.13, 0.12, 0.06), boil)
        part((0.19, 1.00, 0.17), (0.07, 0.07, 0.05), boil)
        part((-0.08, 1.00, -0.19), (0.14, 0.13, 0.06), boil)
        part((-0.22, 1.27, 0.0), (0.07, 0.18, 0.07), bone, rot=(0, 0, -24))
        part((-0.14, 1.22, -0.06), (0.05, 0.10, 0.05), bone, rot=(-18, 0, -8))


class LichVisual(_CompactHumanoidVisual):
    """Hovering Lich: a legless, crowned sorcerer-corpse in tiered, billowing robes with a gold-trimmed
    mantle, a glowing phylactery and bone shards circling it. `RevenantVisual` recolours this rig."""

    ROBE = (232, 116, 26)
    ROBE_DEEP = (170, 70, 18)
    ROBE_LINING = (66, 30, 16)
    GOLD = (240, 192, 62)
    GLOW = (255, 206, 80)
    BONE = (228, 220, 196)
    TOOTH = (255, 252, 238)
    HOVER = 0.78
    _HP_Y = 3.25
    _SHADOW_SZ = 0.74

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Lich rig under `world_root`."""
        super().__init__(monster, world_root, ui_root, label_rgb=(255, 226, 168))
        robe, deep, lining = self.ROBE, self.ROBE_DEEP, self.ROBE_LINING
        gold, glow, bone = self.GOLD, self.GLOW, self.BONE
        part = self._part
        self._flow: list[tuple[Entity, float, float]] = []

        # Floating skirt: three widening tiers that trail backward, with gold hems and loose tatters.
        # No legs or feet at all, which is what sets the silhouette apart from the walking skeletons.
        for depth_y, width, deep_z, rgb, amp in (
            (0.90, 0.46, 0.30, robe, 2.0),
            (0.62, 0.60, 0.40, deep, 4.5),
            (0.36, 0.74, 0.50, robe, 7.5),
        ):
            piv = Entity(parent=self.body_pivot, position=(0.0, depth_y, 0.0))
            self._flow.append((piv, amp, depth_y * 4.0))
            part((0.0, -0.15, 0.0), (width, 0.30, deep_z), rgb, par=piv)
            part((0.0, -0.263, 0.0), (width + 0.03, 0.045, deep_z + 0.03), gold, par=piv)
            part((0.0, -0.12, deep_z * 0.5 + 0.012), (0.10, 0.22, 0.018), lining, par=piv)
        hem = self._flow[-1][0]
        for i, (tx, tz, length) in enumerate((
            (-0.30, 0.17, 0.22), (-0.10, 0.20, 0.30), (0.12, 0.18, 0.18), (0.30, 0.16, 0.27),
            (-0.22, -0.18, 0.34), (0.06, -0.20, 0.24), (0.27, -0.17, 0.32),
        )):
            piv = Entity(parent=hem, position=(tx, -0.29, tz))
            self._flow.append((piv, 13.0, i * 1.3))
            part((0.0, -length * 0.5, 0.0), (0.12, length, 0.05), deep if i % 2 else robe, par=piv)

        # Billowing back cape, hinged at the shoulders
        self.cape = Entity(parent=self.body_pivot, position=(0.0, 1.42, -0.19))
        part((0.0, -0.36, -0.03), (0.62, 0.72, 0.045), deep, par=self.cape)
        part((0.0, -0.74, -0.03), (0.70, 0.06, 0.062), gold, par=self.cape)

        # Torso: robe over a bare ribcage, gold sash and collar, glowing phylactery on the chest
        part((0.0, 1.17, 0.0), (0.46, 0.54, 0.27), robe)
        part((0.0, 0.93, 0.0), (0.50, 0.085, 0.33), gold)
        part((0.0, 1.20, 0.142), (0.20, 0.36, 0.018), lining)
        for i in range(3):
            part((0.0, 1.30 - i * 0.075, 0.158), (0.17, 0.028, 0.016), bone)
        part((-0.13, 1.19, 0.146), (0.045, 0.46, 0.032), gold)
        part((0.13, 1.19, 0.146), (0.045, 0.46, 0.032), gold)
        part((0.0, 1.06, 0.180), (0.09, 0.09, 0.040), gold, rot=(0, 0, 45))
        part((0.0, 1.06, 0.208), (0.05, 0.05, 0.020), glow, rot=(0, 0, 45), emissive=True)
        for side in (-1.0, 1.0):  # wide gilded pauldrons and a tall standing collar
            part((side * 0.30, 1.44, 0.0), (0.24, 0.11, 0.36), deep)
            part((side * 0.31, 1.51, 0.0), (0.20, 0.045, 0.30), gold)
            part((side * 0.19, 1.62, -0.15), (0.07, 0.34, 0.06), deep, rot=(0, 0, side * 16))
            part((side * 0.245, 1.81, -0.15), (0.05, 0.08, 0.036), gold, rot=(0, 0, side * 16))

        # Head: bare skull under a tall gold crown, burning eyes, slack jaw
        self.head_pivot.position = (0.0, 1.46, 0.02)
        part((0.0, 0.22, 0.0), (0.33, 0.31, 0.31), bone, par=self.head_pivot, emissive=True)
        part((0.0, 0.035, 0.03), (0.23, 0.09, 0.23), bone, par=self.head_pivot, emissive=True)
        # Evil grin: a straight dark gape, fangs at the sides and small teeth between
        part((0.0, 0.070, 0.160), (0.15, 0.050, 0.016), lining, par=self.head_pivot)
        for side in (-1.0, 1.0):
            part((side * 0.051, 0.072, 0.170), (0.022, 0.030, 0.014), self.TOOTH, par=self.head_pivot, emissive=True)
        for tx in (-0.017, 0.017):
            part((tx, 0.078, 0.170), (0.022, 0.018, 0.014), self.TOOTH, par=self.head_pivot, emissive=True)
        for tx in (-0.030, 0.0, 0.030):
            part((tx, 0.058, 0.170), (0.014, 0.012, 0.014), self.TOOTH, par=self.head_pivot, emissive=True)
        for ex in (-0.075, 0.075):
            part((ex, 0.23, 0.158), (0.095, 0.085, 0.018), lining, par=self.head_pivot)
            part((ex, 0.23, 0.174), (0.048, 0.042, 0.018), glow, par=self.head_pivot, emissive=True)
        part((0.0, 0.14, 0.160), (0.038, 0.05, 0.018), lining, par=self.head_pivot)
        part((0.0, 0.40, 0.0), (0.37, 0.07, 0.35), gold, par=self.head_pivot)
        for cx, cz, tall in ((0.0, 0.14, 0.24), (-0.15, 0.10, 0.17), (0.15, 0.10, 0.17),
                             (-0.15, -0.11, 0.13), (0.15, -0.11, 0.13)):
            part((cx, 0.43 + tall * 0.5, cz), (0.05, tall, 0.05), gold, par=self.head_pivot)
        part((0.0, 0.41, 0.190), (0.07, 0.055, 0.022), glow, par=self.head_pivot, emissive=True)

        # Arms: deep bell sleeves over bony wrists and clawed hands
        for side, arm in ((-1.0, self.arm_l), (1.0, self.arm_r)):
            arm.position = (side * 0.36, 1.36, 0.0)
            part((0.0, -0.14, 0.0), (0.16, 0.30, 0.18), robe, par=arm)
            part((0.0, -0.36, 0.0), (0.21, 0.18, 0.23), deep, par=arm)
            part((0.0, -0.455, 0.0), (0.23, 0.04, 0.25), gold, par=arm)
            part((0.0, -0.53, 0.0), (0.065, 0.12, 0.065), bone, par=arm)
            for fx in (-0.045, 0.0, 0.045):
                part((fx, -0.62, 0.012), (0.026, 0.09, 0.03), bone, par=arm)

        # Bone shards circling the phylactery
        self.orbit = Entity(parent=self.body_pivot, position=(0.0, 1.02, 0.0))
        self._shards: list[Entity] = []
        for i in range(4):
            ang = i * math.pi * 0.5
            shard = Entity(parent=self.orbit, position=(math.cos(ang) * 0.66, 0.0, math.sin(ang) * 0.66))
            part((0.0, 0.0, 0.0), (0.05, 0.17, 0.05), bone, par=shard, rot=(0, 0, 24))
            part((0.0, 0.115, 0.0), (0.075, 0.055, 0.075), glow, par=shard, emissive=True)
            self._shards.append(shard)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        super().update(time_s, px, pz, show_ui=show_ui)
        m = self.monster
        if m.removed:
            return
        if not m.alive:
            # The hover gives out: the empty robes drop to the floor as the body pitches over
            fall = min(1.0, m.death_timer / 0.42)
            self.body_pivot.y = self.HOVER * (1.0 - fall)
            _set_enabled(self.orbit, False)
            return
        _set_enabled(self.orbit, True)
        self.body_pivot.y = self.HOVER + math.sin(time_s * 1.9 + self._phase) * 0.09
        self.body_pivot.rotation_x = 7.0 * m.speed_ratio
        self.body_pivot.rotation_z = math.sin(time_s * 1.1 + self._phase) * 2.2

    def _animate_custom(self, time_s: float, stride: float) -> None:
        m = self.monster
        drag = m.speed_ratio * 16.0  # robes stream behind when gliding
        for piv, amp, offset in self._flow:
            piv.rotation_x = math.sin(time_s * 2.4 + self._phase + offset) * amp + drag * (amp / 13.0)
            piv.rotation_z = math.sin(time_s * 1.7 + self._phase + offset * 1.7) * amp * 0.6
        self.cape.rotation_x = 9.0 + drag + math.sin(time_s * 2.0 + self._phase) * 6.0
        self.orbit.rotation_y = (time_s * (110.0 if getattr(m, "cast_anim_timer", 0.0) > 0.0 else 34.0)) % 360.0
        for i, shard in enumerate(self._shards):
            shard.y = math.sin(time_s * 2.6 + i * 1.6) * 0.09
        if getattr(m, "cast_anim_timer", 0.0) <= 0.0 and m.attack_swing_timer <= 0.0:
            self.arm_l.rotation_x = -26.0 + math.sin(time_s * 1.8 + self._phase) * 6.0
            self.arm_r.rotation_x = -26.0 - math.sin(time_s * 1.8 + self._phase) * 6.0
        self.arm_l.rotation_z = 16.0
        self.arm_r.rotation_z = -16.0


class RevenantVisual(LichVisual):
    """The Lich rig in royal purple and gold, with violet witch-light in the sockets."""

    ROBE = (112, 54, 170)
    ROBE_DEEP = (74, 32, 120)
    ROBE_LINING = (32, 16, 50)
    GLOW = (206, 140, 255)


class GravestepperVisual(ZombieVisual):
    """End-game Gravestepper: a lean, hooded undead ninja (Vex-style silhouette) with decaying blue-green skin,
    glowing yellow eyes, a dark wrapped outfit and poison-tipped throwing stars. Reuses the Zombie rig's
    bookkeeping/UI/death handling (`update`) but builds its own slim body and re-poses it each frame."""

    PALETTE = {
        "skin": (70, 126, 114),
        "skin_dark": (46, 88, 96),
        "rot": (96, 126, 72),
        "cloth": (20, 26, 36),
        "cloth_mid": (32, 42, 56),
        "sash": (66, 34, 58),
        "steel": (148, 158, 170),
        "poison": (120, 255, 84),
    }
    BODY_SCALE = 1.0
    SHADOW_SCALE = 0.7
    PLATE_Y = 2.0
    EYE_ANGRY = (255, 226, 40)
    EYE_CALM = (255, 226, 40)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Gravestepper rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, scale=self.BODY_SCALE)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._sway: list[tuple[Entity, float, float]] = []

        pal = self.PALETTE
        skin, skin_dark, rot = pal["skin"], pal["skin_dark"], pal["rot"]
        cloth, cloth_mid, sash = pal["cloth"], pal["cloth_mid"], pal["sash"]
        steel, poison = pal["steel"], pal["poison"]

        def part(pos, sc, rgb=cloth, par=None, emissive=False, rot_=(0, 0, 0)) -> Entity:
            e = Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot_,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._tint_parts.append((e, rgb))
            return e

        def strip(pos, sc, rgb, rx, par=None) -> Entity:
            e = part(pos, sc, rgb, par=par, rot_=(rx, 0, 0))
            self._sway.append((e, rx, (abs(pos[0]) * 5.0 + pos[1] * 2.0) % 6.28))
            return e

        # Legs: dark wrapped trousers, proud shin wraps and split-toe tabi
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.14, 0.56, 0.0))
        part((0.0, -0.16, 0.0), (0.19, 0.44, 0.20), cloth, par=self.leg_l)
        part((0.0, -0.42, 0.0), (0.215, 0.18, 0.225), cloth_mid, par=self.leg_l)
        part((0.0, -0.52, 0.06), (0.19, 0.08, 0.30), cloth, par=self.leg_l)
        self.leg_r = Entity(parent=self.body_pivot, position=(0.14, 0.56, 0.0))
        part((0.0, -0.16, 0.0), (0.19, 0.44, 0.20), cloth, par=self.leg_r)
        part((0.0, -0.42, 0.0), (0.215, 0.18, 0.225), cloth_mid, par=self.leg_r)
        part((0.0, -0.52, 0.06), (0.19, 0.08, 0.30), cloth, par=self.leg_r)

        part((0.0, 0.59, 0.0), (0.38, 0.16, 0.22), cloth)  # hips join the legs to the torso
        part((0.0, 1.16, 0.0), (0.19, 0.10, 0.17), skin_dark)  # neck

        # Slim torso, rotting chest showing through the wrap, obi sash with a hanging tail, star pouch
        part((0.0, 0.90, 0.0), (0.40, 0.50, 0.24), cloth)
        part((0.0, 0.98, 0.128), (0.14, 0.22, 0.02), skin)
        part((0.05, 0.86, 0.136), (0.08, 0.10, 0.02), rot)
        part((-0.07, 1.04, -0.128), (0.16, 0.18, 0.02), skin_dark)
        part((0.0, 0.68, 0.0), (0.44, 0.09, 0.28), sash)
        strip((0.17, 0.46, -0.16), (0.08, 0.34, 0.03), sash, 8.0)
        part((0.17, 0.58, 0.18), (0.12, 0.12, 0.06), cloth_mid)
        for i, px_ in enumerate((-0.03, 0.03)):  # star points peeking out of the pouch
            part((0.17 + px_, 0.655, 0.18), (0.035, 0.03, 0.035), steel)

        # Arms: wrapped sleeves, bracers, bare rotting forearms and hands
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.27, 1.10, 0.0))
        part((0.0, -0.13, 0.0), (0.15, 0.26, 0.15), cloth, par=self.arm_l)
        part((0.0, -0.36, 0.0), (0.12, 0.24, 0.12), skin_dark, par=self.arm_l)
        part((0.0, -0.36, 0.0), (0.14, 0.10, 0.14), cloth_mid, par=self.arm_l)
        part((0.0, -0.52, 0.0), (0.10, 0.10, 0.10), skin, par=self.arm_l)
        self.arm_r = Entity(parent=self.body_pivot, position=(0.27, 1.10, 0.0))
        part((0.0, -0.13, 0.0), (0.15, 0.26, 0.15), cloth, par=self.arm_r)
        part((0.0, -0.36, 0.0), (0.12, 0.24, 0.12), skin, par=self.arm_r)
        part((0.0, -0.36, 0.0), (0.14, 0.10, 0.14), cloth_mid, par=self.arm_r)
        part((0.0, -0.52, 0.0), (0.10, 0.10, 0.10), skin_dark, par=self.arm_r)
        part((-0.069, -0.32, 0.0), (0.02, 0.08, 0.06), rot, par=self.arm_r)

        # Poison-tipped throwing star held in the right hand: crossed steel blades with glowing green tips
        self.hand_star = Entity(parent=self.arm_r, position=(0.0, -0.62, 0.09))
        part((0.0, 0.0, 0.0), (0.22, 0.018, 0.05), steel, par=self.hand_star)
        part((0.0, 0.0, 0.0), (0.05, 0.024, 0.22), steel, par=self.hand_star)
        for tx_ in (0.11, -0.11):
            part((tx_, 0.0, 0.0), (0.05, 0.04, 0.07), poison, par=self.hand_star, emissive=True)
        for tz_ in (0.11, -0.11):
            part((0.0, 0.0, tz_), (0.07, 0.04, 0.05), poison, par=self.hand_star, emissive=True)

        # Head: wrapped hood, rotting eye-slit band, forehead plate, yellow eyes and trailing headband knots
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.12, 0.02))
        part((0.0, 0.20, 0.0), (0.34, 0.36, 0.34), cloth, par=self.head_pivot)
        part((0.0, 0.10, 0.0), (0.36, 0.14, 0.36), cloth_mid, par=self.head_pivot)
        part((0.0, 0.24, 0.178), (0.30, 0.12, 0.02), skin_dark, par=self.head_pivot)
        part((-0.178, 0.20, 0.05), (0.02, 0.10, 0.10), rot, par=self.head_pivot)
        part((0.0, 0.345, 0.182), (0.22, 0.07, 0.02), steel, par=self.head_pivot)
        self.eye_l = part((-0.075, 0.245, 0.206), (0.07, 0.045, 0.024), self.EYE_ANGRY, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.075, 0.245, 0.206), (0.07, 0.045, 0.024), self.EYE_ANGRY, par=self.head_pivot, emissive=True)
        strip((-0.06, 0.18, -0.21), (0.07, 0.32, 0.03), sash, 24.0, par=self.head_pivot)
        strip((0.07, 0.12, -0.22), (0.07, 0.26, 0.03), cloth_mid, 16.0, par=self.head_pivot)
        strip((0.0, 0.98, -0.16), (0.12, 0.46, 0.03), cloth_mid, 10.0)  # scarf streaming off the shoulders

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(self.SHADOW_SCALE, 0.03, self.SHADOW_SCALE),
            color=color.rgba32(8, 12, 20, 120),
            shader=unlit_shader,
            unlit=True,
        )
        self._pop_bits = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.12, 0.09, 0.09),
                color=color.rgb32(*(skin if i % 2 == 0 else cloth_mid)),
                shader=lit_with_shadows_shader,
                enabled=False,
            )
            for i in range(6)
        ]
        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.60, color=color.rgb32(246, 238, 222), use_tags=False, enabled=False),
            8,
        )
        self._last_label: str = ""
        self._was_flashing: bool = False
        self._was_engaged_eyes: bool = True

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        super().update(time_s, px, pz, show_ui)  # position, flash, death fall, name plate
        m = self.monster
        if m.removed or not m.alive:
            return
        phase = (m.home_x * 1.3 + m.home_z * 0.9) % 6.28
        stride = math.sin(m.walk_phase) * m.speed_ratio
        # Low, light-footed stalker's crouch instead of the zombie lurch
        self.body_pivot.rotation_x = 5.0 + abs(stride) * 3.0
        self.body_pivot.rotation_z = stride * 2.5
        self.leg_l.rotation_x = stride * 34.0
        self.leg_r.rotation_x = -stride * 34.0
        self.head_pivot.rotation_z = 0.0
        self.head_pivot.rotation_x = -5.0
        for ent, base_rx, ph in self._sway:
            ent.rotation_x = base_rx + math.sin(time_s * 2.6 + phase + ph) * 8.0 + abs(stride) * 10.0

        t = float(getattr(m, "throw_anim_timer", 0.0))
        throwing = t > 0.0
        self.arm_l.rotation_x = -30.0 + math.sin(time_s * 1.8 + phase) * 4.0 - stride * 20.0
        if throwing:
            p = min(1.0, max(0.0, 1.0 - t / 0.4))
            if p < 0.5:  # draw the star back over the shoulder
                self.arm_r.rotation_x = -20.0 - 150.0 * (p / 0.5)
            else:  # snap forward and release
                self.arm_r.rotation_x = -170.0 + 120.0 * ((p - 0.5) / 0.5)
            self.body_pivot.rotation_x = 5.0 - 8.0 * math.sin(p * math.pi)
        else:
            self.arm_r.rotation_x = -22.0 + math.sin(time_s * 1.8 + phase + 1.0) * 4.0 + stride * 20.0
        # The star leaves the hand at the release point and is re-armed once the throw ends
        self.hand_star.enabled = (not throwing) or (1.0 - t / 0.4) < 0.5
        if self.hand_star.enabled:
            self.hand_star.rotation_y = time_s * 90.0


class MageVisual:
    """Skeletal 3D Mage wearing a gleaming jeweled gold crown and flowing purple cape, casting arcane bolts."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Mage rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, -0.25, 0.0), (0.11, 0.50, 0.11), ivory, par=self.leg_l)
        part((0.0, -0.26, 0.0), (0.14, 0.10, 0.14), joint, par=self.leg_l)
        part((0.0, -0.52, 0.05), (0.14, 0.08, 0.24), ivory_shade, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        part((0.0, -0.25, 0.0), (0.11, 0.50, 0.11), ivory, par=self.leg_r)
        part((0.0, -0.26, 0.0), (0.14, 0.10, 0.14), joint, par=self.leg_r)
        part((0.0, -0.52, 0.05), (0.14, 0.08, 0.24), ivory_shade, par=self.leg_r)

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
        part((0.0, -0.88, -0.06), (0.68, 0.07, 0.10), gold, par=self.cape_pivot)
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
        part((0.0, 0.23, 0.0), (0.46, 0.38, 0.44), ivory, par=self.head_pivot)
        part((0.0, 0.01, 0.05), (0.30, 0.12, 0.31), ivory_shade, par=self.head_pivot)
        part((0.0, 0.015, 0.212), (0.22, 0.036, 0.025), socket_dark, par=self.head_pivot)
        part((-0.11, 0.25, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        part((0.11, 0.25, 0.215), (0.12, 0.12, 0.04), socket_dark, par=self.head_pivot)
        part((0.0, 0.14, 0.215), (0.06, 0.07, 0.04), socket_dark, par=self.head_pivot)

        # Jeweled Golden Crown perched cleanly on top of the skull
        part((0.0, 0.45, 0.0), (0.49, 0.11, 0.47), gold, par=self.head_pivot)
        # Spiked crown tines around the rim (inset cleanly inside crown outer walls)
        for tx, tz, th in (
            (0.0, 0.185, 0.18),
            (-0.19, 0.165, 0.14),
            (0.19, 0.165, 0.14),
            (-0.19, -0.165, 0.13),
            (0.19, -0.165, 0.13),
        ):
            part((tx, 0.50 + th * 0.5, tz), (0.08, th, 0.07), gold, par=self.head_pivot)
        # Bright emissive jewels set into the crown (center Ruby, flanking Sapphires, side Emeralds)
        part((0.0, 0.47, 0.250), (0.09, 0.09, 0.04), (255, 56, 86), par=self.head_pivot, emissive=True)
        part((-0.17, 0.45, 0.246), (0.07, 0.07, 0.04), (66, 182, 255), par=self.head_pivot, emissive=True)
        part((0.17, 0.45, 0.246), (0.07, 0.07, 0.04), (66, 182, 255), par=self.head_pivot, emissive=True)
        part((-0.256, 0.45, 0.0), (0.04, 0.07, 0.07), (58, 238, 134), par=self.head_pivot, emissive=True)
        part((0.256, 0.45, 0.0), (0.04, 0.07, 0.07), (58, 238, 134), par=self.head_pivot, emissive=True)

        # Arcane glowing eyes (violet when passive, bright magenta-crimson when aggressive)
        eye_rgb = (255, 68, 192) if monster.temperament == "aggressive" else (172, 132, 255)
        self.eye_l = part((-0.11, 0.25, 0.242), (0.055, 0.055, 0.024), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.11, 0.25, 0.242), (0.055, 0.055, 0.024), eye_rgb, par=self.head_pivot, emissive=True)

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

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(214, 86, 246), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Mage for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + 2.22, m.z))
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


class UndeadClericVisual:
    """Armored skeletal Undead Cleric wearing steel plate mail, a cobalt clerical tabard, and a crested cleric helmet."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Undead Cleric rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, -0.33, 0.01), (0.18, 0.26, 0.18), steel, par=self.leg_l)
        part((0.0, -0.21, 0.04), (0.20, 0.08, 0.17), steel_dark, par=self.leg_l)
        part((0.0, -0.51, 0.05), (0.205, 0.10, 0.28), steel_dark, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.56, 0.0))
        part((0.0, -0.14, 0.0), (0.12, 0.26, 0.12), ivory, par=self.leg_r)
        part((0.0, -0.33, 0.01), (0.18, 0.26, 0.18), steel, par=self.leg_r)
        part((0.0, -0.21, 0.04), (0.20, 0.08, 0.17), steel_dark, par=self.leg_r)
        part((0.0, -0.51, 0.05), (0.205, 0.10, 0.28), steel_dark, par=self.leg_r)

        # Steel cuirass + waist tassets + cobalt clerical tabard with golden cross
        part((0.0, 0.60, 0.0), (0.48, 0.16, 0.28), steel_dark)
        part((0.0, 0.90, 0.0), (0.52, 0.50, 0.30), steel)
        part((0.0, 1.14, 0.0), (0.58, 0.10, 0.33), steel_bright)
        # Cobalt clerical tabard front & back + gold cross emblem
        part((0.0, 0.72, 0.17), (0.28, 0.56, 0.036), tabard_blue)
        part((0.0, 0.72, -0.17), (0.28, 0.54, 0.036), tabard_blue)
        part((0.0, 0.88, 0.20), (0.055, 0.24, 0.024), gold_trim)
        part((0.0, 0.92, 0.204), (0.17, 0.055, 0.024), gold_trim)
        # Gold-buckled belt
        part((0.0, 0.65, 0.0), (0.55, 0.08, 0.34), steel_dark)
        part((0.0, 0.65, 0.195), (0.12, 0.10, 0.04), gold_trim)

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

        # Skull + Armored Cleric Helmet (domed steel crown, cheek guards, brow band, gold crest — zero coplanar Z)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        part((0.0, 0.21, 0.0), (0.42, 0.36, 0.40), ivory, par=self.head_pivot)
        part((0.0, 0.01, 0.04), (0.28, 0.12, 0.29), ivory_shade, par=self.head_pivot)
        part((-0.10, 0.22, 0.200), (0.11, 0.10, 0.03), socket_dark, par=self.head_pivot)
        part((0.10, 0.22, 0.200), (0.11, 0.10, 0.03), socket_dark, par=self.head_pivot)
        self.eye_l = part((-0.10, 0.22, 0.224), (0.05, 0.05, 0.024), eye_blue, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.10, 0.22, 0.224), (0.05, 0.05, 0.024), eye_blue, par=self.head_pivot, emissive=True)

        # Cleric Helmet dome, brow band, nasal guard, cheek plates, & tall clerical crest
        part((0.0, 0.38, -0.01), (0.48, 0.18, 0.48), steel, par=self.head_pivot)
        part((0.0, 0.49, -0.01), (0.38, 0.12, 0.40), steel_bright, par=self.head_pivot)
        part((0.0, 0.30, 0.222), (0.51, 0.07, 0.056), gold_trim, par=self.head_pivot)
        part((0.0, 0.20, 0.248), (0.055, 0.20, 0.036), steel_bright, par=self.head_pivot)
        part((-0.235, 0.155, 0.01), (0.06, 0.29, 0.34), steel_dark, par=self.head_pivot)
        part((0.235, 0.155, 0.01), (0.06, 0.29, 0.34), steel_dark, par=self.head_pivot)
        part((0.0, 0.22, -0.235), (0.45, 0.34, 0.06), steel_dark, par=self.head_pivot)
        # Raised clerical mitre crest fin in gold & cobalt
        part((0.0, 0.59, 0.0), (0.08, 0.16, 0.34), gold_trim, par=self.head_pivot)
        part((0.0, 0.58, 0.0), (0.105, 0.10, 0.18), tabard_blue, par=self.head_pivot)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(12, 14, 22, 108),
            shader=unlit_shader,
            unlit=True,
        )

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Undead Cleric for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.15, m.z)) if show_ui else None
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


class MummyVisual(_PartBuilder):
    """Shambling bandaged Undead corpse with weathered linen wraps, dangling strips, and glowing red eyes."""

    # Subclass hooks (see `EmbalmedVisual`): palette, overall scale, name-plate height and eye colour.
    PALETTE: dict[str, tuple[int, int, int]] = {
        "linen_light": (218, 204, 170),
        "linen_mid": (192, 174, 136),
        "linen_dark": (158, 138, 104),
        "linen_aged": (132, 114, 84),
        "skin_rot": (62, 46, 36),
        "eye": (252, 42, 38),
    }
    BODY_SCALE: float = 1.0
    SHADOW_SCALE: float = 1.0
    PLATE_Y: float = 2.15

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Mummy rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, scale=self.BODY_SCALE)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.7 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        part = self._part

        pal = self.PALETTE
        linen_light = pal["linen_light"]
        linen_mid = pal["linen_mid"]
        linen_dark = pal["linen_dark"]
        linen_aged = pal["linen_aged"]
        skin_rot = pal["skin_rot"]
        eye_red = pal["eye"]

        # Bandaged legs (wraps centered & >=0.015u proud on all 4 sides)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.66, 0.0))
        part((0.0, -0.32, 0.0), (0.22, 0.66, 0.24), linen_mid, par=self.leg_l)
        part((0.0, -0.18, 0.0), (0.25, 0.12, 0.27), linen_light, par=self.leg_l, rot=(0, 0, 5))
        part((0.0, -0.46, 0.0), (0.25, 0.12, 0.27), linen_dark, par=self.leg_l, rot=(0, 0, -4))

        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.66, 0.0))
        part((0.0, -0.32, 0.0), (0.22, 0.66, 0.24), linen_mid, par=self.leg_r)
        part((0.0, -0.22, 0.0), (0.25, 0.12, 0.27), linen_dark, par=self.leg_r, rot=(0, 0, -5))
        part((0.0, -0.50, 0.0), (0.25, 0.12, 0.27), linen_light, par=self.leg_r, rot=(0, 0, 4))

        # Bandaged torso with criss-crossing aged linen wraps (centered at z=0 and proud on BOTH front & back!)
        part((0.0, 1.02, 0.0), (0.58, 0.72, 0.34), linen_mid)
        part((0.0, 1.24, 0.0), (0.62, 0.13, 0.38), linen_light, rot=(0, 0, 4))
        part((0.0, 1.04, 0.0), (0.62, 0.14, 0.38), linen_dark, rot=(0, 0, -5))
        part((0.0, 0.84, 0.0), (0.61, 0.13, 0.375), linen_light, rot=(0, 0, 3))
        part((0.0, 0.69, 0.0), (0.605, 0.11, 0.365), linen_aged)
        # Trailing loose bandage strip from the back/shoulder
        self.trail_strip = part((0.18, 0.88, -0.22), (0.10, 0.56, 0.05), linen_light, rot=(14, 0, -8))

        # Bandaged head with dark recessed eye slit and glowing red eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.44, 0.03))
        part((0.0, 0.22, 0.0), (0.44, 0.44, 0.44), linen_mid, par=self.head_pivot)
        part((0.0, 0.38, 0.0), (0.48, 0.12, 0.48), linen_light, par=self.head_pivot, rot=(0, 0, 4))
        part((0.0, 0.08, 0.0), (0.47, 0.12, 0.47), linen_dark, par=self.head_pivot, rot=(0, 0, -3))
        # Recessed dark gap for the eyes
        part((0.0, 0.24, 0.212), (0.34, 0.11, 0.045), skin_rot, par=self.head_pivot)
        part((-0.095, 0.24, 0.245), (0.08, 0.065, 0.03), eye_red, par=self.head_pivot, emissive=True)
        part((0.095, 0.24, 0.245), (0.08, 0.065, 0.03), eye_red, par=self.head_pivot, emissive=True)

        # Outstretched shambling bandaged arms
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 1.28, 0.04), rotation=(-68, 0, 6))
        part((0.0, -0.28, 0.0), (0.19, 0.58, 0.20), linen_mid, par=self.arm_l)
        part((0.0, -0.16, 0.0), (0.22, 0.11, 0.23), linen_light, par=self.arm_l)
        part((0.0, -0.44, 0.0), (0.215, 0.11, 0.225), linen_dark, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.28, 0.04), rotation=(-62, 0, -6))
        part((0.0, -0.28, 0.0), (0.19, 0.58, 0.20), linen_mid, par=self.arm_r)
        part((0.0, -0.20, 0.0), (0.22, 0.11, 0.23), linen_dark, par=self.arm_r)
        part((0.0, -0.46, 0.0), (0.215, 0.11, 0.225), linen_light, par=self.arm_r)

        self._build_extras(part)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82 * self.SHADOW_SCALE, 0.03, 0.82 * self.SHADOW_SCALE),
            color=color.rgba32(18, 16, 14, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(240, 226, 196), use_tags=False, enabled=False),
            10,
        )

    def _build_extras(self, part) -> None:
        """Subclass hook: add extra parts after the base mummy rig is built."""

    def _animate_extras(self, time_s: float) -> None:
        """Subclass hook: per-frame animation of extras (runs after the base arm/torso pose is set)."""

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Mummy for this frame: walk cycle, attack swing, hit flash, enrage tint, health bar, nameplate."""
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
        self._animate_extras(time_s)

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
            p2d = _world_to_plate(Vec3(m.x, m.y + self.PLATE_Y, m.z))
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


class EmbalmedVisual(MummyVisual):
    """End-game Embalmed: a larger, meaner Mummy in filthy chemical-stained wraps with ragged trailing strips,
    dull ember eyes under a heavy brow, a belt of acid vials and one more in its throwing hand."""

    PALETTE = {
        "linen_light": (150, 138, 108),
        "linen_mid": (114, 102, 78),
        "linen_dark": (78, 68, 52),
        "linen_aged": (56, 48, 38),
        "skin_rot": (12, 10, 10),
        "eye": (122, 16, 20),
    }
    BODY_SCALE = 1.18
    SHADOW_SCALE = 1.15
    PLATE_Y = 2.55
    GLASS = {
        "green": (92, 232, 84),
        "red": (236, 52, 52),
        "blue": (66, 128, 255),
        "yellow": (250, 226, 56),
        "violet": (176, 84, 240),
        "orange": (255, 148, 36),
    }

    def _build_extras(self, part) -> None:
        stain = ((72, 98, 38), (108, 58, 30), (44, 72, 98), (132, 118, 38))
        leather = (38, 30, 24)
        cork = (150, 112, 70)
        self._sway: list[tuple[Entity, tuple[float, float, float], float]] = []

        def strip(pos, scale, rgb, rot, par=None):
            ent = part(pos, scale, rgb, par=par, rot=rot)
            self._sway.append((ent, rot, (abs(pos[0]) * 7.0 + pos[1] * 3.0) % 6.28))
            return ent

        # Chemical stains seeped through the front and back wraps (>= 0.009u proud of the linen faces)
        for i, (sx, sy, sw, sh) in enumerate(((-0.14, 1.12, 0.17, 0.20), (0.15, 0.93, 0.15, 0.17), (-0.05, 0.78, 0.20, 0.12), (0.12, 1.18, 0.12, 0.13))):
            part((sx, sy, 0.206), (sw, sh, 0.012), stain[i % 4])
        part((0.08, 1.00, -0.206), (0.24, 0.30, 0.012), stain[1])
        part((-0.17, 0.80, -0.206), (0.14, 0.22, 0.012), stain[0])

        # Messy, half-unraveled bandage strips hanging and trailing off the whole body
        strip((-0.31, 1.18, -0.10), (0.10, 0.62, 0.04), self.PALETTE["linen_light"], (12, 0, 14))
        strip((0.30, 1.22, -0.12), (0.09, 0.74, 0.04), self.PALETTE["linen_dark"], (18, 0, -16))
        strip((-0.10, 0.80, -0.24), (0.11, 0.70, 0.04), self.PALETTE["linen_mid"], (22, 0, 6))
        strip((0.05, 0.62, 0.24), (0.08, 0.46, 0.035), self.PALETTE["linen_light"], (-8, 0, -10))
        strip((-0.22, 0.58, 0.245), (0.07, 0.38, 0.035), self.PALETTE["linen_dark"], (-6, 0, 12))
        strip((-0.16, 0.18, 0.17), (0.07, 0.40, 0.035), self.PALETTE["linen_light"], (-10, 0, 7))
        strip((0.17, 0.30, -0.16), (0.08, 0.44, 0.035), self.PALETTE["linen_mid"], (14, 0, -9))
        # Forearm strips that dangle past the hands
        strip((0.0, -0.66, 0.0), (0.06, 0.34, 0.03), self.PALETTE["linen_light"], (8, 0, 10), par=self.arm_l)
        strip((0.05, -0.62, 0.0), (0.05, 0.30, 0.03), self.PALETTE["linen_dark"], (-8, 0, -8), par=self.arm_l)

        # Head: slanted heavy brow over the eyes, ragged crown strip and a hanging jaw wrap
        part((-0.105, 0.315, 0.238), (0.16, 0.05, 0.05), (10, 8, 8), par=self.head_pivot, rot=(0, 0, -14))
        part((0.105, 0.315, 0.238), (0.16, 0.05, 0.05), (10, 8, 8), par=self.head_pivot, rot=(0, 0, 14))
        strip((-0.10, 0.50, -0.06), (0.09, 0.36, 0.04), self.PALETTE["linen_light"], (20, 0, 18), par=self.head_pivot)
        strip((0.09, 0.02, 0.262), (0.12, 0.22, 0.04), self.PALETTE["linen_mid"], (-6, 0, 6), par=self.head_pivot)

        # Belt of acid vials: glass body + cork, one of each colour in a row
        part((0.0, 0.72, 0.0), (0.64, 0.07, 0.40), leather)
        for i, key in enumerate(("green", "red", "blue", "yellow")):
            vx = -0.225 + 0.15 * i
            part((vx, 0.64, 0.252), (0.09, 0.14, 0.09), self.GLASS[key], emissive=True)
            part((vx, 0.735, 0.252), (0.045, 0.05, 0.045), cork)

        # Vial held in the right (throwing) hand
        self.hand_vial = part((0.0, -0.66, 0.05), (0.11, 0.16, 0.11), self.GLASS["green"], par=self.arm_r, emissive=True)
        self.hand_cork = part((0.0, -0.56, 0.05), (0.05, 0.05, 0.05), cork, par=self.arm_r)

    def _animate_extras(self, time_s: float) -> None:
        m = self.monster
        for ent, (rx, ry, rz), ph in self._sway:
            ent.rotation_x = rx + math.sin(time_s * 2.3 + self._phase + ph) * 7.0
            ent.rotation_z = rz + math.sin(time_s * 1.7 + ph * 1.3) * 4.0
        t = float(getattr(m, "throw_anim_timer", 0.0))
        throwing = t > 0.0
        if throwing:
            p = min(1.0, max(0.0, 1.0 - t / 0.5))
            # Wind up overhead for the first 60%, then snap forward and release the vial
            if p < 0.6:
                self.arm_r.rotation_x = -62.0 - 105.0 * (p / 0.6)
            else:
                q = (p - 0.6) / 0.4
                self.arm_r.rotation_x = -167.0 + 130.0 * q
            self.body_pivot.rotation_x = 6.0 - 10.0 * math.sin(p * math.pi)
        # The vial leaves the hand at the release point and reappears when the arm is re-armed
        show_vial = (not throwing) or (1.0 - t / 0.5) < 0.6
        self.hand_vial.enabled = show_vial
        self.hand_cork.enabled = show_vial


class GhostVisual:
    """Translucent, hunched incorporeal Undead spectre with ragged floating shroud and glowing eyes."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Ghost rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(198, 246, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Ghost for this frame: attack swing, hit flash, health bar, nameplate."""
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 2.25 + bob, m.z))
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


class DrownedDeckhandVisual(_CompactHumanoidVisual):
    """Zombie pirate built directly from PirateVisual with ZombieVisual's gray-blue rotting skin,
    tattered salt-worn coat, wooden peg leg, crooked tricorn hat, and rusted steel Cutlass."""

    _HP_Y = 2.18
    _SHADOW_SZ = 0.80

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Drowned Deckhand rig under `world_root`."""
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
        self._part((0.0, 0.67, 0.0), (0.59, 0.13, 0.39), sash_faded)
        self._part((0.0, 0.67, 0.208), (0.14, 0.11, 0.04), coat_trim)

        # Left arm (torn sleeve exposing gray-blue zombie forearm & gnarled hand)
        self.arm_l.position = (-0.375, 1.18, 0.0)
        self._part((0.0, -0.14, 0.0), (0.165, 0.28, 0.165), coat, par=self.arm_l)
        self._part((0.0, -0.34, 0.0), (0.145, 0.20, 0.145), skin, par=self.arm_l)
        self._part((0.0, -0.48, 0.02), (0.125, 0.12, 0.13), skin_bruised, par=self.arm_l)

        # Right arm wielding PirateVisual's curved Cutlass (salt-pitted steel + tarnished guard)
        self.arm_r.position = (0.375, 1.18, 0.0)
        self._part((0.0, -0.18, 0.0), (0.165, 0.34, 0.165), coat, par=self.arm_r)
        self._part((0.0, -0.37, 0.0), (0.145, 0.10, 0.145), skin, par=self.arm_r)
        self._part((0.0, -0.48, 0.02), (0.125, 0.12, 0.13), skin_bruised, par=self.arm_r)
        self.sword_pivot = Entity(parent=self.arm_r, position=(0.0, -0.48, 0.08), rotation=(60, 0, 0))
        self._part((0.0, 0.04, 0.0), (0.06, 0.22, 0.06), beard, par=self.sword_pivot)
        self._part((0.0, 0.16, 0.02), (0.20, 0.06, 0.14), coat_trim, par=self.sword_pivot)
        self._part((0.0, 0.56, 0.0), (0.06, 0.74, 0.11), blade_rust, par=self.sword_pivot)
        self._part((0.0, 0.96, 0.04), (0.048, 0.22, 0.09), (168, 174, 176), par=self.sword_pivot, rot=(18, 0, 0))

        # Head: gray-blue zombie pirate face, sunken dark sockets, pale undead eye, eyepatch, ragged beard & crooked Tricorn Hat
        self.head_pivot.position = (0.0, 1.28, 0.0)
        self._part((0.0, 0.22, 0.0), (0.40, 0.40, 0.38), skin, par=self.head_pivot)
        self._part((-0.13, 0.17, 0.185), (0.10, 0.09, 0.04), rot_patch, par=self.head_pivot)
        self._part((0.0, 0.07, 0.04), (0.43, 0.15, 0.37), beard, par=self.head_pivot)
        self._part((-0.09, 0.24, 0.204), (0.10, 0.09, 0.03), hat_black, par=self.head_pivot)     # eyepatch
        self._part((0.0, 0.27, 0.196), (0.425, 0.03, 0.016), hat_black, par=self.head_pivot, rot=(0, 0, -10))
        self._part((0.09, 0.24, 0.200), (0.09, 0.08, 0.040), socket_dark, par=self.head_pivot)
        self._part((0.09, 0.24, 0.226), (0.055, 0.045, 0.024), eye_glow, par=self.head_pivot, emissive=True)
        # Faded bandana + crooked Tricorn Hat with dangling kelp
        self._part((0.0, 0.41, 0.0), (0.44, 0.07, 0.42), sash_faded, par=self.head_pivot)
        self._part((0.0, 0.47, 0.0), (0.64, 0.07, 0.58), hat_black, par=self.head_pivot, rot=(0, 0, 6))
        self._part((0.0, 0.58, -0.02), (0.44, 0.22, 0.40), hat_black, par=self.head_pivot, rot=(0, 0, 6))
        self._part((0.0, 0.54, 0.27), (0.46, 0.14, 0.06), coat_trim, par=self.head_pivot, rot=(-16, 0, 6))

    def _animate_custom(self, time_s: float, stride: float) -> None:
        # Subtle zombie forward hunch and uneven shambling sway
        self.body_pivot.rotation_x = 7.0 + abs(stride) * 3.5
        self.body_pivot.rotation_z = stride * 7.0


class DreadSkullVisual:
    """Oversized disembodied floating skull (~skeleton height) with no body, sculpted bone cranium,
    void-violet crack veins, glowing eye sockets, hinged fanged jawbone, and orbiting shadow wisps."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Dread Skull rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, -0.10, 0.255), (1.08, 0.28, 0.55), bone_mid)
        for side in (-1, 1):
            part((side * 0.525, 0.14, 0.12), (0.10, 0.42, 0.44), bone_dk)  # Sunken temporal fossae
            part((side * 0.44, -0.14, 0.465), (0.25, 0.22, 0.23), bone_lt) # Cheekbone flare

        # Glowing void-violet entropic fracture cracks across the forehead & temples
        part((0.04, 0.48, 0.525), (0.06, 0.28, 0.04), void_violet, rot=(0, 0, 14), emissive=True)
        part((-0.14, 0.54, 0.515), (0.045, 0.18, 0.04), void_violet, rot=(0, 0, -24), emissive=True)
        part((0.515, 0.30, 0.22), (0.05, 0.26, 0.05), void_violet, rot=(18, 0, 0), emissive=True)

        # Deep cavernous eye sockets + pulsing entropic violet eyes
        self._eyes: list[Entity] = []
        for sx in (-0.25, 0.25):
            part((sx, 0.14, 0.50), (0.28, 0.26, 0.10), socket_dk)
            eye = part((sx, 0.14, 0.545), (0.14, 0.12, 0.05), void_hot, emissive=True)
            self._eyes.append(eye)

        # Inverted-heart nasal cavity & protruding upper jaw with jagged fangs
        part((0.0, -0.05, 0.52), (0.14, 0.20, 0.08), socket_dk)
        part((0.0, -0.26, 0.36), (0.68, 0.24, 0.44), bone_lt)        # Upper maxilla
        part((0.0, -0.33, 0.26), (0.58, 0.13, 0.40), socket_dk)      # Dark interior maw
        for tx in (-0.24, -0.12, 0.0, 0.12, 0.24):
            th = 0.13 if abs(tx) > 0.18 else 0.09
            part((tx, -0.40, 0.56), (0.075, th, 0.075), fang_white)

        # Hinged lower jawbone (drops open when casting Archmage's Entropic Decay!)
        part((0.0, -0.16, 0.28), (0.66, 0.18, 0.54), bone_mid, par=self.jaw_pivot)
        for side in (-1, 1):
            part((side * 0.30, 0.02, 0.08), (0.12, 0.32, 0.18), bone_dk, par=self.jaw_pivot)
        for tx in (-0.20, -0.07, 0.07, 0.20):
            part((tx, -0.045, 0.54), (0.07, 0.09, 0.07), fang_white, par=self.jaw_pivot)

        # Orbiting nebulous void-shadow wisps drifting around the floating skull
        self._wisps: list[tuple[Entity, float, float, float]] = []
        for i in range(4):
            ang = i * (math.tau / 4.0)
            wcol = (132, 46, 214, 185) if i % 2 == 0 else (26, 14, 42, 200)
            w = Entity(
                parent=self.skull_pivot,
                model="cube",
                position=(math.cos(ang) * 0.85, 0.0, math.sin(ang) * 0.85),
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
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
        """Animate the Dread Skull for this frame: attack swing, hit flash, health bar, nameplate."""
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 2.38 + bob, m.z))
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
        """Build the Candelabra Wraith rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, 0.055, 0.0), (0.22, 0.16, 0.22), brass_mid, rot=(0, 45, 0))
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
            part((0.0, ch - 0.068, 0.0), (cw * 1.52, 0.026, cw * 1.52), wax_drip, par=cpiv)
            part((cw * 0.50, ch * 0.60, 0.0), (cw * 0.42, ch * 0.34, cw * 0.42), wax_drip, par=cpiv)
            part((0.0, ch + 0.022, 0.0), (0.011, 0.044, 0.011), wick_col, par=cpiv)
            tip_glow = part((0.0, ch - 0.022, 0.0), (cw * 1.26, 0.032, cw * 1.26), spectral_outer, par=cpiv, emissive=True)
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.68, color=color.rgb32(162, 242, 232), enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Candelabra Wraith for this frame: attack swing, hit flash, health bar, nameplate."""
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 2.42 + bob, m.z))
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


class ZombieDwarfVisual:
    """Decayed, corpse-blue Zombie Dwarf wearing a dented miner's helmet and swinging a Pickaxe."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        """Build the Zombie Dwarf rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.385, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.185, 0.40, 0.185), tunic_torn, par=self.arm_l)
        part((0.0, -0.40, 0.02), (0.16, 0.14, 0.165), skin_blue, par=self.arm_l)
        part((0.0, -0.34, 0.105), (0.09, 0.08, 0.04), skin_rot, par=self.arm_l)

        # Right arm wielding a forged Pickaxe
        self.arm_r = Entity(parent=self.body_pivot, position=(0.385, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.185, 0.40, 0.185), tunic_torn, par=self.arm_r)
        part((0.0, -0.40, 0.02), (0.16, 0.14, 0.165), skin_blue, par=self.arm_r)

        self.pickaxe_pivot = Entity(parent=self.arm_r, position=(0.0, -0.38, 0.16), rotation=(44, 0, 0))
        part((0.0, 0.18, 0.0), (0.07, 0.92, 0.07), wood_handle, par=self.pickaxe_pivot)
        part((0.0, 0.58, 0.0), (0.12, 0.14, 0.16), pick_iron, par=self.pickaxe_pivot)
        part((0.0, 0.58, 0.22), (0.08, 0.10, 0.34), pick_iron, par=self.pickaxe_pivot, rot=(14, 0, 0))
        part((0.0, 0.53, 0.40), (0.054, 0.08, 0.16), pick_edge, par=self.pickaxe_pivot, rot=(28, 0, 0))
        part((0.0, 0.58, -0.22), (0.08, 0.10, 0.32), pick_iron, par=self.pickaxe_pivot, rot=(-14, 0, 0))
        part((0.0, 0.53, -0.38), (0.054, 0.08, 0.14), pick_edge, par=self.pickaxe_pivot, rot=(-26, 0, 0))

        # Decaying blue head + blotchy rot spots + scraggly matted beard + crooked miner's helmet
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.04, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.38, 0.40), skin_blue, par=self.head_pivot)
        part((0.13, 0.26, 0.196), (0.10, 0.07, 0.04), skin_rot, par=self.head_pivot)
        part((-0.115, 0.15, 0.196), (0.09, 0.07, 0.04), skin_bruise, par=self.head_pivot)
        part((0.0, 0.17, 0.235), (0.10, 0.09, 0.08), skin_bruise, par=self.head_pivot)
        # Scraggly matted gray-green beard (stepped Z planes)
        part((0.0, 0.08, 0.215), (0.35, 0.11, 0.09), beard_matted, par=self.head_pivot)
        part((0.0, -0.10, 0.20), (0.36, 0.25, 0.10), beard_matted, par=self.head_pivot)
        part((0.06, -0.26, 0.18), (0.24, 0.16, 0.09), beard_rot, par=self.head_pivot, rot=(0, 0, -6))
        # Crooked dented iron helmet with eerie pale-teal headlamp
        part((0.0, 0.38, 0.0), (0.48, 0.18, 0.46), helmet_rust, par=self.head_pivot, rot=(0, 0, 5))
        part((0.0, 0.30, 0.02), (0.54, 0.08, 0.52), helmet_dent, par=self.head_pivot, rot=(0, 0, 5))
        part((0.0, 0.38, 0.255), (0.15, 0.11, 0.08), (112, 242, 232), par=self.head_pivot, emissive=True)

        # Always-aggressive glowing crimson undead eyes
        self.eye_l = part((-0.10, 0.23, 0.212), (0.07, 0.07, 0.03), (255, 58, 48), par=self.head_pivot, emissive=True)
        self.eye_r = part((0.10, 0.23, 0.212), (0.07, 0.07, 0.03), (255, 58, 48), par=self.head_pivot, emissive=True)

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
        """Animate the Zombie Dwarf for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + 1.85, m.z))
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
