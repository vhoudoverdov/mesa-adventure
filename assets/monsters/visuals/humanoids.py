"""Humanoid family 3D monster rigs (miners, ogres, pirates, chapel clergy, siege foes, guards, golems)."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from core.blocking import apply_raised_arm_pose
from assets.monsters.visuals._common import _CompactHumanoidVisual, _set_enabled, _plate_layer, _world_to_plate
from assets.monsters.visuals._common import _PartBuilder


class DwarvenMinerVisual:
    """Stout, bearded blocky Dwarven Miner wearing an iron headlamp helmet and wielding a Pickaxe."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        """Build the Dwarven Miner rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, 0.48, 0.195), (0.14, 0.10, 0.04), belt_gold)

        # Left arm (sturdy sleeve + glove)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.385, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.185, 0.40, 0.185), tunic, par=self.arm_l)
        part((0.0, -0.40, 0.02), (0.16, 0.14, 0.165), skin, par=self.arm_l)

        # Right arm holding a blocky forged-iron Pickaxe!
        self.arm_r = Entity(parent=self.body_pivot, position=(0.385, 0.92, 0.0))
        part((0.0, -0.20, 0.0), (0.185, 0.40, 0.185), tunic, par=self.arm_r)
        part((0.0, -0.40, 0.02), (0.16, 0.14, 0.165), skin, par=self.arm_r)

        self.pickaxe_pivot = Entity(parent=self.arm_r, position=(0.0, -0.38, 0.16), rotation=(42, 0, 0))
        # Oak pickaxe handle
        part((0.0, 0.18, 0.0), (0.07, 0.92, 0.07), wood_handle, par=self.pickaxe_pivot)
        # Forged steel pickaxe collar & curved dual-point head
        part((0.0, 0.58, 0.0), (0.12, 0.14, 0.16), pick_steel, par=self.pickaxe_pivot)
        part((0.0, 0.58, 0.22), (0.08, 0.10, 0.34), pick_steel, par=self.pickaxe_pivot, rot=(14, 0, 0))
        part((0.0, 0.53, 0.40), (0.054, 0.08, 0.16), pick_tip, par=self.pickaxe_pivot, rot=(28, 0, 0))
        part((0.0, 0.58, -0.22), (0.08, 0.10, 0.32), pick_steel, par=self.pickaxe_pivot, rot=(-14, 0, 0))
        part((0.0, 0.53, -0.38), (0.054, 0.08, 0.14), pick_tip, par=self.pickaxe_pivot, rot=(-26, 0, 0))

        # Head + bushy braided beard + riveted iron miner's helmet with glowing headlamp!
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.04, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.38, 0.40), skin, par=self.head_pivot)
        # Nose
        part((0.0, 0.17, 0.235), (0.10, 0.09, 0.08), (214, 158, 126), par=self.head_pivot)
        # Thick braided beard & mustache cascading down the chest (stepped Z planes)
        part((0.0, 0.08, 0.215), (0.35, 0.11, 0.09), beard_main, par=self.head_pivot)
        part((0.0, -0.10, 0.20), (0.38, 0.27, 0.10), beard_main, par=self.head_pivot)
        part((0.0, -0.28, 0.18), (0.28, 0.18, 0.09), beard_shade, par=self.head_pivot)
        # Iron miner's helmet + rim + glowing warm headlamp
        part((0.0, 0.38, 0.0), (0.48, 0.18, 0.46), helmet_iron, par=self.head_pivot)
        part((0.0, 0.30, 0.02), (0.54, 0.08, 0.52), helmet_rim, par=self.head_pivot)
        part((0.0, 0.38, 0.255), (0.16, 0.12, 0.08), (255, 224, 108), par=self.head_pivot, emissive=True)

        # Eyes (shift red if provoked)
        self.eye_l = part((-0.10, 0.23, 0.212), (0.06, 0.06, 0.03), (42, 34, 28), par=self.head_pivot, emissive=True)
        self.eye_r = part((0.10, 0.23, 0.212), (0.06, 0.06, 0.03), (42, 34, 28), par=self.head_pivot, emissive=True)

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
        """Animate the Dwarven Miner for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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
        self.hp_fill.color = color.rgb32(242, 76, 64) if angry_eyes else color.rgb32(236, 198, 78)

        new_lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
        if self._last_label != new_lbl:
            self._last_label = new_lbl
            self.label_text.text = new_lbl
        self.label_text.color = color.rgb32(255, 196, 178) if angry_eyes else color.rgb32(236, 236, 224)
        self.label_text.position = (ux, uy + 0.024)


class OgreVisual:
    """Stocky beige-skinned Humanoid Ogre (scaled to ~2.2u — larger than the player without towering
    like a giant) with half-closed big white eyes, forged armor, a crimson mohawk, Huge Club, and Enraged FX.
    """

    PLATE_Y: float = 2.50  # world-space height of the nameplate above the monster's feet
    BODY_SCALE: float = 0.55
    SHADOW_SCALE: float = 1.18

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Ogre rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, scale=self.BODY_SCALE)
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
        part((0.0, -1.24, 0.10), (0.58, 0.24, 0.68), armor_mid, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.42, 1.36, 0.0))
        part((0.0, -0.36, 0.0), (0.48, 0.72, 0.48), skin_shade, par=self.leg_r)
        part((0.0, -0.88, 0.0), (0.52, 0.50, 0.52), armor_dark, par=self.leg_r)
        part((0.0, -1.24, 0.10), (0.58, 0.24, 0.68), armor_mid, par=self.leg_r)

        # Hulking barrel torso + heavy forged iron breastplate & war belt
        part((0.0, 2.08, 0.04), (1.48, 1.40, 1.04), skin)
        part((0.0, 2.22, 0.02), (1.56, 0.96, 1.16), armor_dark)
        part((0.0, 2.26, 0.62), (1.12, 0.72, 0.14), armor_mid)
        part((0.0, 2.26, 0.71), (0.24, 0.60, 0.06), armor_trim)
        # War belt + loin-armor flap
        part((0.0, 1.46, 0.04), (1.58, 0.26, 1.12), leather)
        part((0.0, 1.46, 0.61), (0.34, 0.20, 0.08), armor_trim)
        part((0.0, 1.18, 0.50), (0.76, 0.38, 0.12), armor_dark)

        # Left arm with massive spiked pauldron & bracer
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.98, 2.66, 0.0))
        part((-0.04, 0.10, 0.0), (0.58, 0.48, 0.64), armor_mid, par=self.arm_l, rot=(0, 0, 12))
        part((-0.26, 0.32, 0.0), (0.18, 0.24, 0.18), armor_trim, par=self.arm_l, rot=(0, 0, 24))
        part((0.0, -0.46, 0.0), (0.44, 0.78, 0.44), skin, par=self.arm_l)
        part((0.0, -0.92, 0.0), (0.48, 0.36, 0.48), armor_dark, par=self.arm_l)
        part((0.0, -1.22, 0.06), (0.40, 0.26, 0.40), skin_shade, par=self.arm_l)

        # Right arm wielding a HUGE CLUB
        self.arm_r = Entity(parent=self.body_pivot, position=(0.98, 2.66, 0.0))
        part((0.04, 0.10, 0.0), (0.58, 0.48, 0.64), armor_mid, par=self.arm_r, rot=(0, 0, -12))
        part((0.26, 0.32, 0.0), (0.18, 0.24, 0.18), armor_trim, par=self.arm_r, rot=(0, 0, -24))
        part((0.0, -0.46, 0.0), (0.44, 0.78, 0.44), skin, par=self.arm_r)
        part((0.0, -0.92, 0.0), (0.48, 0.36, 0.48), armor_dark, par=self.arm_r)
        part((0.0, -1.22, 0.06), (0.40, 0.26, 0.40), skin_shade, par=self.arm_r)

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
        part((0.0, 0.15, 0.12), (0.86, 0.30, 0.80), skin_shade, par=self.head_pivot)
        part((0.0, 0.22, 0.53), (0.50, 0.09, 0.05), (42, 28, 26), par=self.head_pivot)
        part((-0.19, 0.30, 0.54), (0.08, 0.18, 0.10), ivory, par=self.head_pivot)
        part((0.19, 0.30, 0.54), (0.08, 0.18, 0.10), ivory, par=self.head_pivot)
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
        part((0.0, 1.06, 0.24), (0.15, 0.34, 0.24), mohawk_bright, par=self.head_pivot, rot=(14, 0, 0))
        part((0.0, 1.14, 0.02), (0.21, 0.44, 0.28), mohawk_red, par=self.head_pivot)
        part((0.0, 1.08, -0.22), (0.15, 0.38, 0.26), mohawk_bright, par=self.head_pivot, rot=(-12, 0, 0))
        part((0.0, 0.96, -0.42), (0.21, 0.28, 0.20), mohawk_red, par=self.head_pivot, rot=(-24, 0, 0))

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
            scale=(self.SHADOW_SCALE, 0.03, self.SHADOW_SCALE),
            color=color.rgba32(12, 14, 22, 125),
            shader=unlit_shader,
            unlit=True,
        )

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.20, 0.017), color=color.rgba32(14, 16, 24, 215), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.19, 0.012), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Ogre for this frame: attack swing, hit flash, enrage tint, health bar, nameplate."""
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

        enraged = bool(m.is_enraged)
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
        proj = _world_to_plate(Vec3(m.x, m.y + self.PLATE_Y, m.z)) if ui_near else None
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


class OgreWarlordVisual(OgreVisual):
    """World-boss Ogre Warlord: a ~1.3x Ogre in dark hide with a bone-white mane, bone necklace + trophy skull,
    spiked bone pauldrons, belt skulls, war paint, long tusks, curved horns and a bone-studded club ("evil
    Flintstones"). Reuses OgreVisual's animation/tint loop; only palette, scale and bone extras differ.
    """

    PLATE_Y: float = 3.25
    BODY_SCALE: float = 0.72
    SHADOW_SCALE: float = 1.62

    _RECOLOR: dict[tuple[int, int, int], tuple[int, int, int]] = {
        (212, 184, 148): (178, 156, 132),  # skin -> ashen
        (184, 154, 118): (146, 122, 100),  # skin shade
        (58, 62, 72): (54, 34, 30),        # dark armor -> blackened hide
        (88, 94, 108): (104, 66, 46),      # mid armor -> tanned hide
        (176, 134, 64): (214, 202, 172),   # gold trim -> bone
        (86, 56, 36): (62, 40, 28),        # belt leather
        (216, 38, 38): (236, 230, 212),    # mohawk -> bone-white mane
        (244, 68, 52): (250, 246, 234),
        (114, 74, 42): (92, 62, 42),       # club wood
        (84, 52, 30): (66, 42, 28),
    }

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Ogre Warlord rig under `world_root`, with its ground shadow."""
        super().__init__(monster, world_root, ui_root)
        recolored: list[tuple[Entity, tuple[int, int, int]]] = []
        for ent, rgb in self._parts:
            new_rgb = self._RECOLOR.get(rgb, rgb)
            ent.color = color.rgb32(*new_rgb)
            recolored.append((ent, new_rgb))
        self._parts = recolored

        bone = (232, 224, 202)
        bone_shade = (186, 176, 150)
        dark = (30, 24, 24)
        paint = (150, 28, 24)

        def part(pos, sc, rgb, par, rot=(0, 0, 0)) -> Entity:
            e = Entity(
                parent=par,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._parts.append((e, rgb))
            return e

        bp = self.body_pivot
        # Bone necklace (V of vertebrae) + a big trophy skull on the chest (all >= 0.04 proud of the breastplate)
        for sx in (-1, 1):
            part((sx * 0.46, 2.66, 0.84), (0.14, 0.14, 0.12), bone, bp)
            part((sx * 0.31, 2.52, 0.88), (0.15, 0.15, 0.12), bone_shade, bp)  # stepped in z: no coplanar faces
            part((sx * 0.17, 2.40, 0.84), (0.16, 0.16, 0.12), bone, bp)
        part((0.0, 2.24, 0.90), (0.34, 0.32, 0.20), bone, bp)  # skull
        part((-0.08, 2.27, 1.005), (0.08, 0.09, 0.02), dark, bp)
        part((0.08, 2.27, 1.005), (0.08, 0.09, 0.02), dark, bp)
        part((0.0, 2.13, 1.005), (0.18, 0.05, 0.02), bone_shade, bp)

        # Belt trophy skulls
        for sx in (-1, 1):
            part((sx * 0.60, 1.28, 0.74), (0.22, 0.22, 0.16), bone, bp)
            part((sx * 0.64, 1.30, 0.835), (0.05, 0.06, 0.02), dark, bp)
            part((sx * 0.56, 1.30, 0.835), (0.05, 0.06, 0.02), dark, bp)

        # Bone spikes crowning each pauldron
        for arm, sx in ((self.arm_l, -1), (self.arm_r, 1)):
            part((sx * 0.30, 0.54, 0.0), (0.12, 0.44, 0.12), bone, arm, rot=(0, 0, -sx * 28))
            part((sx * 0.06, 0.62, 0.20), (0.11, 0.38, 0.11), bone_shade, arm, rot=(14, 0, 0))
            part((sx * 0.06, 0.62, -0.20), (0.11, 0.38, 0.11), bone_shade, arm, rot=(-14, 0, 0))

        # Bone-spiked war club: corner spikes on the head and a bone pommel knob
        cp = self.club_pivot
        for sx in (-1, 1):
            for sz in (-1, 1):
                part((sx * 0.30, 1.76, sz * 0.30), (0.16, 0.16, 0.16), bone, cp)
        part((0.0, 1.98, 0.0), (0.22, 0.34, 0.22), bone_shade, cp)
        part((0.0, -0.22, 0.0), (0.30, 0.20, 0.30), bone, cp)

        # Head: long tusks, curved horns, and red war paint under the eyes
        hp = self.head_pivot
        part((-0.32, 0.38, 0.58), (0.12, 0.46, 0.12), bone, hp, rot=(0, 0, -8))
        part((0.32, 0.38, 0.58), (0.12, 0.46, 0.12), bone, hp, rot=(0, 0, 8))
        part((-0.54, 1.00, 0.0), (0.14, 0.44, 0.14), bone, hp, rot=(0, 0, 26))
        part((0.54, 1.00, 0.0), (0.14, 0.44, 0.14), bone, hp, rot=(0, 0, -26))
        part((-0.24, 0.40, 0.48), (0.24, 0.05, 0.04), paint, hp)
        part((0.24, 0.40, 0.48), (0.24, 0.05, 0.04), paint, hp)

    def destroy_all(self) -> None:
        super().destroy_all()


class OgreMageVisual:
    """Stocky bald beige-skinned Ogre Mage (scaled to ~2.2u — larger than the player without towering
    like a giant) with big half-closed white eyes, crimson cape, shamanic sash, and glowing rune staff.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Ogre Mage rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, -1.24, 0.08), (0.50, 0.18, 0.68), (74, 48, 34), par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.40, 1.32, 0.0))
        part((0.0, -0.44, 0.0), (0.46, 0.84, 0.46), robe_dark, par=self.leg_r)
        part((0.0, -1.04, 0.0), (0.44, 0.36, 0.44), skin_shade, par=self.leg_r)
        part((0.0, -1.24, 0.08), (0.50, 0.18, 0.68), (74, 48, 34), par=self.leg_r)

        # Hulking beige torso draped in crimson-and-gold shamanic vestments
        part((0.0, 2.04, 0.04), (1.42, 1.36, 0.98), skin)
        # Crimson shamanic sash & shoulder mantle
        part((0.0, 2.66, 0.0), (1.58, 0.24, 1.14), cape_red)
        part((0.0, 2.68, 0.55), (0.52, 0.14, 0.10), gold_trim)
        part((0.0, 2.08, 0.585), (0.42, 1.06, 0.06), cape_dark, rot=(0, 0, 18))
        part((0.0, 1.44, 0.04), (1.50, 0.24, 1.04), robe_dark)
        part((0.0, 1.46, 0.56), (0.32, 0.14, 0.08), gold_trim)
        part((0.0, 1.12, 0.46), (0.70, 0.44, 0.10), cape_red)

        # Dramatic flowing RED CAPE down the back!
        self.cape_pivot = Entity(parent=self.body_pivot, position=(0.0, 2.64, -0.52), rotation=(8, 0, 0))
        part((0.0, -0.96, -0.04), (1.48, 1.92, 0.12), cape_red, par=self.cape_pivot)
        part((0.0, -1.88, -0.04), (1.52, 0.18, 0.15), gold_trim, par=self.cape_pivot)
        part((-0.68, -0.96, -0.04), (0.10, 1.88, 0.18), cape_dark, par=self.cape_pivot)
        part((0.68, -0.96, -0.04), (0.10, 1.88, 0.18), cape_dark, par=self.cape_pivot)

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
        part((0.0, 0.14, 0.12), (0.84, 0.28, 0.78), skin_shade, par=self.head_pivot)
        part((0.0, 0.22, 0.52), (0.48, 0.08, 0.05), (42, 28, 26), par=self.head_pivot)
        part((-0.18, 0.30, 0.55), (0.075, 0.16, 0.075), ivory, par=self.head_pivot)
        part((0.18, 0.30, 0.55), (0.075, 0.16, 0.075), ivory, par=self.head_pivot)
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
        part((0.0, 0.84, 0.470), (0.15, 0.055, 0.025), tattoo_bright, par=self.head_pivot)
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

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.20, 0.017), color=color.rgba32(14, 16, 24, 215), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.19, 0.012), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Ogre Mage for this frame: attack swing, hit flash, health bar, nameplate."""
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
        proj = _world_to_plate(Vec3(m.x, m.y + 2.45, m.z)) if ui_near else None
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
        """Build the Pirate rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, 0.67, 0.0), (0.59, 0.13, 0.39), sash_red)
        part((0.0, 0.67, 0.208), (0.14, 0.11, 0.04), coat_trim)

        # SMALL COLORED PARROT perched on the Pirate's left shoulder!
        self.parrot_pivot = Entity(parent=self.body_pivot, position=(-0.34, 1.30, 0.02))
        part((0.0, 0.06, 0.0), (0.16, 0.18, 0.18), bird_body, par=self.parrot_pivot)
        part((0.0, 0.20, 0.04), (0.13, 0.12, 0.13), bird_body, par=self.parrot_pivot)
        part((0.0, 0.20, 0.13), (0.06, 0.05, 0.07), (248, 206, 54), par=self.parrot_pivot)  # yellow beak
        part((-0.095, 0.065, -0.01), (0.04, 0.13, 0.14), bird_wing, par=self.parrot_pivot)
        part((0.095, 0.065, -0.01), (0.04, 0.13, 0.14), bird_wing, par=self.parrot_pivot)
        part((0.0, -0.04, -0.13), (0.07, 0.14, 0.06), bird_wing, par=self.parrot_pivot, rot=(34, 0, 0))

        # Left arm (navy sleeve + cuff + hand; spaced cleanly outside coat ±0.28)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.385, 1.18, 0.0))
        part((0.0, -0.20, 0.0), (0.16, 0.40, 0.16), coat, par=self.arm_l)
        part((0.0, -0.38, 0.0), (0.185, 0.09, 0.185), shirt, par=self.arm_l)
        part((0.0, -0.48, 0.005), (0.135, 0.12, 0.135), skin, par=self.arm_l)

        # Right arm wielding a curved steel CUTLASS
        self.arm_r = Entity(parent=self.body_pivot, position=(0.385, 1.18, 0.0))
        part((0.0, -0.20, 0.0), (0.16, 0.40, 0.16), coat, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.185, 0.09, 0.185), shirt, par=self.arm_r)
        part((0.0, -0.48, 0.005), (0.135, 0.12, 0.135), skin, par=self.arm_r)

        self.sword_pivot = Entity(parent=self.arm_r, position=(0.0, -0.48, 0.08), rotation=(60, 0, 0))
        part((0.0, 0.04, 0.0), (0.06, 0.22, 0.06), beard, par=self.sword_pivot)              # grip
        part((0.0, 0.16, 0.02), (0.20, 0.06, 0.14), coat_trim, par=self.sword_pivot)         # brass basket guard
        part((0.0, 0.56, 0.0), (0.06, 0.74, 0.11), blade_steel, par=self.sword_pivot)        # curved blade
        part((0.0, 0.96, 0.04), (0.048, 0.22, 0.09), (226, 234, 244), par=self.sword_pivot, rot=(18, 0, 0))

        # Head: weathered face, eyepatch, beard, & gold-trimmed Tricorn Hat
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.28, 0.0))
        part((0.0, 0.22, 0.0), (0.40, 0.40, 0.38), skin, par=self.head_pivot)
        # Beard + eyepatch + right eye
        part((0.0, 0.07, 0.04), (0.43, 0.15, 0.37), beard, par=self.head_pivot)
        part((-0.09, 0.24, 0.204), (0.10, 0.09, 0.03), hat_black, par=self.head_pivot)       # eyepatch
        part((0.0, 0.27, 0.196), (0.425, 0.03, 0.02), hat_black, par=self.head_pivot, rot=(0, 0, -10))
        part((0.09, 0.24, 0.206), (0.06, 0.06, 0.024), (28, 24, 28), par=self.head_pivot)
        # Red bandana under classic black Tricorn Hat
        part((0.0, 0.41, 0.0), (0.44, 0.07, 0.42), sash_red, par=self.head_pivot)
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
        self._phase: float = (hash(monster.id) % 314) * 0.02

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        """Animate the Pirate for this frame: attack swing, hit flash, health bar, nameplate."""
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
        proj = _world_to_plate(Vec3(m.x, m.y + 2.02, m.z)) if ui_near else None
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


class _DarkForestHumanoidVisual:
    """Shared blocky flat-shaded Humanoid rig for Forestman and Crownwatch Escort Guard."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity, variant: str) -> None:
        """Build the Dark Forest Humanoid rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
            part((0.0, -0.22, 0.0), (0.195, 0.44, 0.215), pants, par=leg)
            part((0.0, -0.46, 0.03), (0.22, 0.16, 0.26), boots, par=leg)

        # Torso & belt (cleanly proud of torso Z=±0.17 to avoid coplanar Z-fighting)
        part((0.0, 0.94, 0.0), (0.56, 0.68, 0.34), tunic)
        part((0.0, 0.68, 0.0), (0.59, 0.12, 0.37), leather)
        part((0.0, 0.68, 0.195), (0.14, 0.10, 0.03), gold)

        if variant == "forestman":
            # Back quiver with white-fletched arrows + forest cape (staggered cleanly behind torso Z=-0.17)
            part((0.0, 0.92, -0.225), (0.50, 0.62, 0.06), tunic_d)
            part((0.14, 1.00, -0.32), (0.16, 0.44, 0.10), leather, rot=(0, 0, -14))
            for ao, zo in ((-0.04, -0.31), (0.015, -0.33)):
                part((0.18 + ao, 1.25, zo), (0.04, 0.16, 0.04), (242, 238, 224), rot=(0, 0, -14))
        else:
            # Royal gold crest on surcoat + steel pauldrons (raised cleanly above arm pivots)
            part((0.0, 0.98, 0.18), (0.18, 0.24, 0.04), gold)
            part((-0.38, 1.24, 0.0), (0.24, 0.14, 0.36), steel)
            part((0.38, 1.24, 0.0), (0.24, 0.14, 0.36), steel)

        # Head + expressive eyes (white sclera, natural iris, brows) + signature headgear
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.32, 0.0))
        part((0.0, 0.20, 0.0), (0.42, 0.40, 0.40), skin, par=self.head_pivot)
        eye_iris = (54, 108, 66) if variant == "forestman" else (66, 106, 148)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.100, 0.23, 0.207), (0.080, 0.062, 0.018), (242, 240, 236), par=self.head_pivot)
            part((sgn * 0.098, 0.23, 0.221), (0.044, 0.044, 0.014), eye_iris, par=self.head_pivot)
            part((sgn * 0.100, 0.288, 0.207), (0.086, 0.024, 0.018), eye_dark, par=self.head_pivot)
        if variant == "forestman":
            # Classic pointed Robin Hood Forestman cap with bright crimson feather (stepped cleanly to avoid Z-fighting)
            part((0.0, 0.42, -0.02), (0.48, 0.14, 0.48), cap, par=self.head_pivot)
            part((0.0, 0.54, -0.08), (0.34, 0.16, 0.34), cap, par=self.head_pivot, rot=(-16, 0, 0))
            part((0.0, 0.65, -0.19), (0.20, 0.14, 0.20), tunic_d, par=self.head_pivot, rot=(-28, 0, 0))
            part((0.26, 0.63, 0.02), (0.055, 0.34, 0.095), feather, par=self.head_pivot, rot=(10, 0, -24))
        else:
            # Silver Crownwatch kettle helmet with nasal guard & gold rim
            part((0.0, 0.42, 0.0), (0.50, 0.16, 0.48), steel, par=self.head_pivot)
            part((0.0, 0.54, 0.0), (0.40, 0.16, 0.40), steel_d, par=self.head_pivot)
            part((0.0, 0.30, 0.22), (0.07, 0.18, 0.06), steel, par=self.head_pivot)
            part((0.0, 0.42, 0.25), (0.46, 0.06, 0.04), gold, par=self.head_pivot)

        # Left arm (Forestman's Shield with stylized brown stag for Forestman; blue & gold kite shield for Crownwatch Escort)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 1.15, 0.0))
        part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), tunic_d, par=self.arm_l)
        part((0.0, -0.48, 0.02), (0.155, 0.14, 0.175), skin, par=self.arm_l)
        if variant == "forestman":
            # Forestman's Shield: greenwood heater shield with dark oak rim and stylized brown stag emblem
            sh_green = (36, 118, 52)
            sh_rim = (74, 46, 26)
            stag_brown = (132, 78, 38)
            stag_hi = (168, 108, 56)
            # Shield plank body & tapered lower heater tip (x in [-0.145, -0.095], butted cleanly at y=-0.56)
            part((-0.120, -0.32, 0.14), (0.050, 0.48, 0.40), sh_green, par=self.arm_l)
            part((-0.120, -0.60, 0.14), (0.050, 0.08, 0.24), sh_green, par=self.arm_l)
            # Stepped dark oak outer rim bars (x in [-0.160, -0.080], >=0.015u proud on both +X and -X)
            part((-0.120, -0.07, 0.14), (0.080, 0.055, 0.44), sh_rim, par=self.arm_l)
            part((-0.120, -0.32, 0.345), (0.080, 0.44, 0.05), sh_rim, par=self.arm_l)
            part((-0.120, -0.32, -0.065), (0.080, 0.44, 0.05), sh_rim, par=self.arm_l)
            part((-0.120, -0.64, 0.14), (0.080, 0.055, 0.20), sh_rim, par=self.arm_l)
            # Stylized brown stag emblem raised proudly on outward -X face (x in [-0.180, -0.140], parts butt cleanly)
            part((-0.160, -0.38, 0.14), (0.040, 0.11, 0.19), stag_brown, par=self.arm_l)    # torso
            part((-0.160, -0.270, 0.21), (0.040, 0.11, 0.065), stag_brown, par=self.arm_l)  # neck
            part((-0.160, -0.185, 0.24), (0.040, 0.060, 0.10), stag_brown, par=self.arm_l)  # snout/head
            part((-0.160, -0.485, 0.20), (0.040, 0.10, 0.045), stag_brown, par=self.arm_l)  # foreleg
            part((-0.160, -0.485, 0.07), (0.040, 0.10, 0.045), stag_brown, par=self.arm_l)  # hindleg
            # Branched stag antlers on distinct stepped tier (x in [-0.196, -0.160])
            part((-0.178, -0.13, 0.19), (0.036, 0.11, 0.038), stag_hi, par=self.arm_l)
            part((-0.178, -0.12, 0.25), (0.036, 0.09, 0.038), stag_hi, par=self.arm_l)
            part((-0.178, -0.10, 0.135), (0.036, 0.045, 0.07), stag_hi, par=self.arm_l)
        else:
            # Royal blue & gold kite shield (stepped cross bars to prevent coplanarity)
            part((-0.11, -0.34, 0.14), (0.065, 0.62, 0.46), tunic, par=self.arm_l)
            part((-0.155, -0.34, 0.14), (0.035, 0.48, 0.10), gold, par=self.arm_l)
            part((-0.164, -0.26, 0.14), (0.030, 0.10, 0.34), gold, par=self.arm_l)

        # Right arm + Short Sword (cleanly centered beyond sleeve bottom to avoid Z-fighting)
        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.15, 0.0))
        part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), tunic_d, par=self.arm_r)
        part((0.0, -0.48, 0.02), (0.155, 0.14, 0.175), skin, par=self.arm_r)
        part((0.0, -0.48, 0.22), (0.055, 0.055, 0.22), leather_d, par=self.arm_r)
        part((0.0, -0.48, 0.34), (0.20, 0.075, 0.06), gold, par=self.arm_r)
        part((0.0, -0.48, 0.72), (0.048, 0.095, 0.72), steel, par=self.arm_r)
        if variant == "forestman":
            # Stowed wooden longbow strapped diagonally across back beside the quiver
            part((-0.08, 0.94, -0.28), (0.065, 0.92, 0.075), leather_d, rot=(0, 0, 22))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.86, 0.03, 0.86),
            color=color.rgba32(12, 14, 22, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(242, 238, 224), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Dark Forest Humanoid for this frame: attack swing, hit flash, health bar, nameplate."""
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
        apply_raised_arm_pose(self.arm_l, m.shield_raise)
        self.head_pivot.rotation_y = math.sin(time_s * 1.4 + self._phase) * 7.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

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


class ForestmanVisual(_DarkForestHumanoidVisual):
    """Green-tunicked Sherwood Forestman with feathered cap, back quiver & bow, Forestman's Shield, and short sword."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, variant="forestman")


class CrownwatchGuardVisual(_DarkForestHumanoidVisual):
    """Royal-blue Crownwatch Escort Guard with silver kettle helmet, kite shield, and steel blade."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, variant="crownwatch_guard")


class AcolyteVisual(_PartBuilder):
    """Hunched, skeleton-sized Undead cultist in crimson-red and gold robes with a pitch-black obscured face and two glowing red eyes (unarmed)."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Acolyte rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.5 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        part = self._part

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

        # Hunched upper torso (pitched forward ~18 deg!) with gold stole & dark sash (distinct Z planes)
        self.torso_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.68, 0.0), rotation=(18, 0, 0))
        part((0.0, 0.32, 0.02), (0.54, 0.62, 0.38), crimson, par=self.torso_pivot)
        # Hunched back-cloak bulge & gold ceremonial stole down front
        part((0.0, 0.44, -0.16), (0.56, 0.48, 0.22), crimson_d, par=self.torso_pivot, rot=(-12, 0, 0))
        part((0.0, 0.32, 0.225), (0.14, 0.56, 0.04), gold, par=self.torso_pivot)
        part((0.0, 0.08, 0.02), (0.57, 0.11, 0.41), sash_dark, par=self.torso_pivot)
        part((0.0, 0.08, 0.248), (0.16, 0.095, 0.04), gold_d, par=self.torso_pivot)
        # Crimson-and-gold draped mantle over hunched shoulders
        part((0.0, 0.60, 0.0), (0.66, 0.16, 0.44), crimson_l, par=self.torso_pivot)
        part((0.0, 0.54, 0.24), (0.62, 0.07, 0.045), gold, par=self.torso_pivot)

        # Deep overhanging pointed crimson hood + pitch-black shadow face + TWO GLOWING RED EYES
        self.head_pivot = Entity(parent=self.torso_pivot, position=(0.0, 0.68, 0.10), rotation=(-10, 0, 0))
        # Void-black obscured face inside the hood
        part((0.0, 0.16, 0.06), (0.34, 0.34, 0.30), void_face, par=self.head_pivot)
        # Two piercing glowing crimson eyes peering out of the darkness
        part((-0.09, 0.18, 0.225), (0.075, 0.055, 0.03), eye_red, par=self.head_pivot, emissive=True)
        part((0.09, 0.18, 0.225), (0.075, 0.055, 0.03), eye_red, par=self.head_pivot, emissive=True)
        # Crimson hood walls, overhanging cowl brow, gold trim, and pointed trailing hood tip
        part((0.0, 0.39, -0.02), (0.50, 0.14, 0.50), crimson, par=self.head_pivot)
        part((-0.215, 0.17, 0.01), (0.09, 0.38, 0.44), crimson, par=self.head_pivot)
        part((0.215, 0.17, 0.01), (0.09, 0.38, 0.44), crimson, par=self.head_pivot)
        part((0.0, 0.19, -0.225), (0.46, 0.36, 0.11), crimson_d, par=self.head_pivot)
        # Gold hood border framing the shadowed face
        part((0.0, 0.36, 0.245), (0.56, 0.06, 0.045), gold, par=self.head_pivot)
        part((-0.24, 0.17, 0.245), (0.06, 0.32, 0.045), gold, par=self.head_pivot)
        part((0.24, 0.17, 0.245), (0.06, 0.32, 0.045), gold, par=self.head_pivot)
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(246, 224, 224), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Acolyte for this frame: attack swing, hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.05, m.z)) if show_ui else None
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


class HierophantVisual(_PartBuilder):
    """Upright Undead cult leader in black-and-gold robes, obscured shadow face with glowing red eyes, carrying a yellow tome."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Hierophant rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.4 + monster.home_z * 1.8) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        part = self._part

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
        part((0.0, 0.44, 0.0), (0.62, 0.62, 0.40), robe_black)
        part((0.0, 0.14, 0.0), (0.65, 0.10, 0.44), gold)

        # Upright stately torso with ceremonial gold stole, sash & shoulder mantle (distinct stepped Z & Y planes!)
        part((0.0, 1.08, 0.0), (0.56, 0.66, 0.36), robe_black)
        part((0.0, 1.09, 0.208), (0.16, 0.62, 0.04), gold)
        part((0.0, 0.78, 0.0), (0.64, 0.12, 0.42), robe_accent)
        part((0.0, 0.78, 0.232), (0.18, 0.095, 0.04), gold_d)
        # Broad gold-trimmed shoulder mantle
        part((0.0, 1.36, 0.0), (0.72, 0.16, 0.40), robe_deep)
        part((0.0, 1.30, 0.222), (0.68, 0.07, 0.045), gold)

        # Tall upright black-and-gold hood framing obscured void-black face + two glowing red eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.44, 0.0))
        part((0.0, 0.18, 0.04), (0.34, 0.34, 0.30), void_face, par=self.head_pivot)
        part((-0.09, 0.20, 0.205), (0.075, 0.055, 0.03), eye_red, par=self.head_pivot, emissive=True)
        part((0.09, 0.20, 0.205), (0.075, 0.055, 0.03), eye_red, par=self.head_pivot, emissive=True)
        # Hood walls & gold border + tall ceremonial mitered peak
        part((0.0, 0.42, -0.02), (0.50, 0.14, 0.48), robe_black, par=self.head_pivot)
        part((0.0, 0.54, -0.04), (0.32, 0.16, 0.34), robe_deep, par=self.head_pivot)
        part((-0.215, 0.19, 0.0), (0.09, 0.36, 0.44), robe_black, par=self.head_pivot)
        part((0.215, 0.19, 0.0), (0.09, 0.36, 0.44), robe_black, par=self.head_pivot)
        part((0.0, 0.21, -0.225), (0.46, 0.42, 0.11), robe_deep, par=self.head_pivot)
        part((0.0, 0.36, 0.232), (0.55, 0.06, 0.045), gold, par=self.head_pivot)
        part((-0.24, 0.165, 0.232), (0.06, 0.33, 0.045), gold, par=self.head_pivot)
        part((0.24, 0.165, 0.232), (0.06, 0.33, 0.045), gold, par=self.head_pivot)

        # Left arm holding a bright YELLOW BOOK (cleanly clear of torso ±0.28 & shoulder mantle)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.405, 1.25, 0.0), rotation=(-34, 0, 0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_black, par=self.arm_l)
        part((0.0, -0.44, 0.02), (0.225, 0.08, 0.245), gold, par=self.arm_l)
        part((0.0, -0.50, 0.02), (0.14, 0.12, 0.14), void_face, par=self.arm_l)
        # Yellow book held upright/cradled in left hand
        part((-0.02, -0.46, 0.20), (0.24, 0.32, 0.085), book_yellow, par=self.arm_l, rot=(18, 12, 0))
        part((-0.145, -0.46, 0.20), (0.05, 0.35, 0.115), book_spine, par=self.arm_l, rot=(18, 12, 0))  # spine wraps the cover (>=0.015u proud)
        part((0.09, -0.46, 0.20), (0.06, 0.29, 0.06), book_pages, par=self.arm_l, rot=(18, 12, 0))  # fore-edge pages 0.02u proud of the cover

        # Right arm (unarmed — raised high when channeling Adept's Fervor)
        self.arm_r = Entity(parent=self.body_pivot, position=(0.405, 1.25, 0.0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_black, par=self.arm_r)
        part((0.0, -0.44, 0.02), (0.225, 0.08, 0.245), gold, par=self.arm_r)
        part((0.0, -0.50, 0.02), (0.14, 0.12, 0.14), void_face, par=self.arm_r)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.90, 0.03, 0.90),
            color=color.rgba32(12, 10, 18, 128),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(246, 232, 188), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Hierophant for this frame: hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.25 - 0.36 * kneel, m.z)) if show_ui else None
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


class CenserBearerVisual(_PartBuilder):
    """Hooded charcoal-and-crimson Forsaken Chapel Undead wielding a heavy chained brass censer flail."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Censer Bearer rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.3 + monster.home_z * 2.2) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        part = self._part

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
        part((0.0, 0.44, 0.0), (0.64, 0.58, 0.42), robe_charcoal)
        part((0.0, 0.16, 0.0), (0.67, 0.10, 0.46), crimson)

        # Broad-shouldered cultist torso with crimson tabard & tarnished brass pauldrons
        part((0.0, 1.04, 0.0), (0.60, 0.66, 0.38), robe_charcoal)
        part((0.0, 1.02, 0.218), (0.22, 0.64, 0.04), crimson)
        part((0.0, 0.78, 0.0), (0.66, 0.12, 0.44), robe_dark)
        part((0.0, 0.78, 0.245), (0.16, 0.10, 0.04), brass)
        part((-0.34, 1.32, 0.0), (0.24, 0.16, 0.36), brass_dark)
        part((0.34, 1.32, 0.0), (0.24, 0.16, 0.36), brass_dark)

        # Heavy dark hood with void-black face & two glowing red eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.40, 0.02))
        part((0.0, 0.16, 0.04), (0.34, 0.34, 0.30), void_face, par=self.head_pivot)
        part((-0.09, 0.18, 0.205), (0.075, 0.055, 0.03), eye_red, par=self.head_pivot, emissive=True)
        part((0.09, 0.18, 0.205), (0.075, 0.055, 0.03), eye_red, par=self.head_pivot, emissive=True)
        part((0.0, 0.40, -0.02), (0.50, 0.14, 0.48), robe_charcoal, par=self.head_pivot)
        part((-0.215, 0.19, 0.0), (0.09, 0.38, 0.44), robe_charcoal, par=self.head_pivot)
        part((0.215, 0.19, 0.0), (0.09, 0.38, 0.44), robe_charcoal, par=self.head_pivot)
        part((0.0, 0.19, -0.225), (0.46, 0.42, 0.11), robe_dark, par=self.head_pivot)
        part((0.0, 0.34, 0.232), (0.55, 0.06, 0.045), crimson, par=self.head_pivot)

        # Left balancing arm (spaced cleanly clear of torso ±0.30 & brass pauldrons)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.425, 1.21, 0.0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_charcoal, par=self.arm_l)
        part((0.0, -0.44, 0.02), (0.225, 0.08, 0.245), brass, par=self.arm_l)
        part((0.0, -0.50, 0.02), (0.14, 0.12, 0.14), void_face, par=self.arm_l)

        # Right weapon arm wielding a CHAINED BRASS CENSER FLAIL
        self.arm_r = Entity(parent=self.body_pivot, position=(0.425, 1.21, 0.0))
        part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe_charcoal, par=self.arm_r)
        part((0.0, -0.44, 0.02), (0.225, 0.08, 0.245), brass, par=self.arm_r)
        part((0.0, -0.50, 0.02), (0.14, 0.12, 0.14), void_face, par=self.arm_r)
        # Flail handle grip held forward
        part((0.0, -0.50, 0.22), (0.08, 0.08, 0.44), iron_chain, par=self.arm_r)
        part((0.0, -0.50, 0.45), (0.11, 0.11, 0.07), brass_dark, par=self.arm_r)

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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(246, 224, 198), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Censer Bearer for this frame: attack swing, hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.18, m.z)) if show_ui else None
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


class SeaHagVisual(_CompactHumanoidVisual):
    """Hunched, menacing pirate sea-witch extrapolated from PirateVisual: normal weathered skin tone,
    crooked hooked nose, sunken staring eyes with glowing red pinpoint pupils, jagged toothy grin,
    stringy scraggly locks, tattered dark shawl, pointed witch-tricorn hat, and glowing sea-lantern stave."""

    _HP_Y = 2.38
    _SHADOW_SZ = 0.84

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Sea Hag rig under `world_root`, with its ground shadow."""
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
        self._part((0.0, 0.68, 0.0), (0.53, 0.13, 0.37), sash_red)
        self._part((0.0, 0.72, 0.0), (0.56, 0.07, 0.40), rope, rot=(0, 0, 3))
        self._part((0.0, 0.68, 0.205), (0.13, 0.10, 0.04), coat_trim)
        self._part((0.28, 0.50, 0.16), (0.05, 0.18, 0.05), iron)
        self._part((0.31, 0.41, 0.16), (0.10, 0.05, 0.05), iron)

        # Menacing evil witch head jutting slightly forward from hunched shoulders
        self.head_pivot.position = (0.0, 1.24, 0.08)
        self._part((0.0, 0.22, 0.0), (0.38, 0.40, 0.36), skin, par=self.head_pivot)
        # Jutting bony chin & crooked hooked witch nose
        self._part((0.0, 0.03, 0.06), (0.20, 0.10, 0.18), skin_shad, par=self.head_pivot)
        self._part((0.0, 0.19, 0.22), (0.085, 0.15, 0.14), skin_shad, par=self.head_pivot, rot=(22, 0, 0))
        # Steeply angled menacing furrowed brows
        self._part((-0.095, 0.31, 0.212), (0.13, 0.04, 0.024), skin_shad, par=self.head_pivot, rot=(0, 0, -18))
        self._part((0.095, 0.31, 0.212), (0.13, 0.04, 0.024), skin_shad, par=self.head_pivot, rot=(0, 0, 18))
        # Wide sunken dark-rimmed staring eyes with stark white sclera & glowing red pinpoint pupils
        for sx in (-0.095, 0.095):
            self._part((sx, 0.25, 0.182), (0.125, 0.105, 0.03), socket_dark, par=self.head_pivot)
            self._part((sx, 0.25, 0.196), (0.095, 0.080, 0.025), eye_white, par=self.head_pivot, emissive=True)
            self._part((sx, 0.25, 0.210), (0.036, 0.036, 0.02), pupil_red, par=self.head_pivot, emissive=True)
        # Wide wicked grinning mouth with jagged uneven teeth
        self._part((0.0, 0.105, 0.184), (0.22, 0.108, 0.03), socket_dark, par=self.head_pivot)
        self._part((-0.065, 0.125, 0.198), (0.038, 0.036, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((0.005, 0.128, 0.198), (0.042, 0.038, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((0.068, 0.122, 0.198), (0.036, 0.032, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((-0.032, 0.082, 0.198), (0.034, 0.028, 0.02), tooth, par=self.head_pivot, emissive=True)
        self._part((0.045, 0.080, 0.198), (0.036, 0.030, 0.02), tooth, par=self.head_pivot, emissive=True)

        # Scraggly stringy straw-gray witch hair tangled with wet kelp strands
        self._part((0.0, 0.12, -0.17), (0.42, 0.56, 0.12), hair_dark, par=self.head_pivot)
        self._part((-0.20, 0.04, 0.04), (0.08, 0.62, 0.10), hair_straw, par=self.head_pivot, rot=(6, 0, 4))
        self._part((0.20, 0.02, 0.04), (0.08, 0.64, 0.10), hair_straw, par=self.head_pivot, rot=(6, 0, -4))
        self._part((-0.235, 0.08, 0.11), (0.045, 0.48, 0.06), kelp_dk, par=self.head_pivot, rot=(8, 0, 3))
        self._part((0.235, 0.06, 0.11), (0.045, 0.50, 0.06), hair_dark, par=self.head_pivot, rot=(8, 0, -3))

        # Wide crooked pointed witch-tricorn hat encrusted with kelp, barnacles & a clinging starfish!
        self._part((0.0, 0.42, 0.0), (0.68, 0.06, 0.64), hat_black, par=self.head_pivot, rot=(-4, 0, 3))
        self._part((0.0, 0.48, 0.0), (0.41, 0.07, 0.40), coat_trim, par=self.head_pivot)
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
        self._part((0.0, -0.37, 0.0), (0.165, 0.08, 0.165), kelp_dk, par=self.arm_l)
        self._part((0.0, -0.46, 0.04), (0.115, 0.11, 0.14), skin, par=self.arm_l)
        self._part((0.0, -0.48, 0.14), (0.09, 0.04, 0.10), skin_shad, par=self.arm_l, rot=(25, 0, 0))  # clawed fingers

        self._part((0.0, -0.20, 0.0), (0.14, 0.38, 0.14), coat, par=self.arm_r)
        self._part((0.0, -0.37, 0.0), (0.165, 0.08, 0.165), shawl, par=self.arm_r)
        self._part((0.0, -0.46, 0.01), (0.115, 0.11, 0.115), skin, par=self.arm_r)
        # Crooked driftwood stave wrapped in kelp with hanging caged teal ship's lantern (POC #1/#2)
        self._part((0.0, -0.06, 0.24), (0.08, 1.62, 0.08), wood, par=self.arm_r)
        self._part((0.0, 0.22, 0.24), (0.11, 0.07, 0.11), kelp_lt, par=self.arm_r, rot=(18, 0, 24))
        self._part((0.0, 0.54, 0.24), (0.11, 0.07, 0.11), kelp_dk, par=self.arm_r, rot=(-16, 0, -22))
        self._part((0.0, 0.80, 0.31), (0.08, 0.08, 0.22), wood, par=self.arm_r)  # hooked shepherd's crook top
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


class KeepSapperVisual(_CompactHumanoidVisual):
    """Pint-sized Goblin Sapper extended from GoblinVisual (even smaller than standard Goblins):
    green skin, long pointed ears, snaggletooth grin, glowing golden-amber pyromaniac eyes,
    brass blast-goggles, oversized strapped black-powder keg, and a sizzling iron powder-bomb."""

    _HP_Y = 1.48
    _SHADOW_SZ = 0.56

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Keep Sapper rig under `world_root`."""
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
            self._part((0.0, -0.28, 0.0), (0.11, 0.10, 0.10), skin_shade, par=lp)
            self._part((0.0, -0.34, 0.035), (0.13, 0.07, 0.21), skin, par=lp)

        # Hunched goblin torso in soot-smudged leather sapper apron + crossed bandolier straps
        self._part((0.0, 0.56, 0.0), (0.40, 0.40, 0.26), apron_soot)
        self._part((0.0, 0.42, 0.0), (0.43, 0.08, 0.29), leather)
        self._part((0.0, 0.58, 0.138), (0.09, 0.38, 0.03), leather, rot=(0, 0, 28))
        self._part((0.0, 0.58, 0.138), (0.09, 0.38, 0.03), leather, rot=(0, 0, -28))

        # Oversized iron-banded black-powder keg strapped to his tiny back + hemp fuse & sputtering spark!
        self._part((0.0, 0.68, -0.31), (0.46, 0.52, 0.34), keg_wood)
        self._part((0.0, 0.84, -0.31), (0.49, 0.06, 0.37), iron)
        self._part((0.0, 0.52, -0.31), (0.49, 0.06, 0.37), iron)
        self._part((0.0, 0.98, -0.31), (0.045, 0.14, 0.045), (186, 166, 126), rot=(12, 0, -14))
        self._keg_spark = self._part((0.02, 1.07, -0.30), (0.10, 0.10, 0.10), spark, emissive=True)

        # Left wiry green goblin arm
        self.arm_l.position = (-0.285, 0.70, 0.0)
        self._part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_l)
        self._part((0.0, -0.26, 0.0), (0.13, 0.08, 0.13), leather, par=self.arm_l)
        self._part((0.0, -0.34, 0.02), (0.095, 0.09, 0.105), skin_shade, par=self.arm_l)

        # Right wiry green goblin arm clutching a lit round iron powder-bomb with aggressive sputtering fuse!
        self.arm_r.position = (0.285, 0.70, 0.0)
        self._part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_r)
        self._part((0.0, -0.26, 0.0), (0.13, 0.08, 0.13), leather, par=self.arm_r)
        self._part((0.0, -0.34, 0.02), (0.095, 0.09, 0.105), skin_shade, par=self.arm_r)
        self._part((0.0, -0.44, 0.14), (0.24, 0.24, 0.24), (36, 38, 44), par=self.arm_r)
        self._part((0.0, -0.30, 0.14), (0.09, 0.06, 0.09), iron, par=self.arm_r)
        self._part((0.02, -0.21, 0.15), (0.04, 0.14, 0.04), (192, 172, 130), par=self.arm_r, rot=(14, 0, -18))
        self._bomb_spark = self._part((0.04, -0.13, 0.17), (0.11, 0.11, 0.11), (255, 246, 178), par=self.arm_r, emissive=True)
        self._bomb_ember_a = self._part((0.09, -0.03, 0.20), (0.055, 0.055, 0.055), (255, 118, 32), par=self.arm_r, emissive=True)
        self._bomb_ember_b = self._part((-0.02, -0.02, 0.14), (0.050, 0.050, 0.050), (255, 224, 72), par=self.arm_r, emissive=True)
        self._fuse_palette = (
            color.rgb32(255, 252, 214),  # white-hot flare
            color.rgb32(255, 214, 58),   # bright yellow spark
            color.rgb32(255, 96, 26),    # hot orange sputter
            color.rgb32(196, 38, 18),    # brief dim ember dip
        )

        # Expressive GoblinVisual head: green skin, pointed nose, snaggletooth, long ears, amber eyes & brass blast-goggles!
        self.head_pivot.position = (0.0, 0.78, 0.03)
        self._part((0.0, 0.18, 0.0), (0.38, 0.34, 0.36), skin, par=self.head_pivot)
        self._part((0.0, 0.25, 0.188), (0.34, 0.06, 0.05), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.15, 0.21), (0.08, 0.08, 0.10), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.07, 0.184), (0.20, 0.05, 0.03), (32, 24, 24), par=self.head_pivot)
        self._part((0.05, 0.09, 0.198), (0.04, 0.05, 0.026), ivory, par=self.head_pivot)
        self._part((-0.05, 0.09, 0.198), (0.035, 0.045, 0.026), ivory, par=self.head_pivot)
        # Bright golden-amber pyromaniac eyes
        self._part((-0.09, 0.20, 0.188), (0.075, 0.060, 0.028), amber_eye, par=self.head_pivot, emissive=True)
        self._part((0.09, 0.20, 0.188), (0.075, 0.060, 0.028), amber_eye, par=self.head_pivot, emissive=True)
        # Long pointed Goblin ears
        self._part((-0.27, 0.21, -0.02), (0.20, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, -14, 18))
        self._part((-0.41, 0.26, -0.05), (0.14, 0.055, 0.055), skin_shade, par=self.head_pivot, rot=(0, -18, 22))
        self._part((0.27, 0.21, -0.02), (0.20, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, 14, -18))
        self._part((0.41, 0.26, -0.05), (0.14, 0.055, 0.055), skin_shade, par=self.head_pivot, rot=(0, 18, -22))
        # Brass demolitionist goggles pushed up onto his forehead
        self._part((0.0, 0.325, 0.0), (0.415, 0.07, 0.395), leather, par=self.head_pivot)
        self._part((-0.09, 0.32, 0.205), (0.12, 0.11, 0.06), brass, par=self.head_pivot)
        self._part((0.09, 0.32, 0.205), (0.12, 0.11, 0.06), brass, par=self.head_pivot)
        self._part((-0.09, 0.32, 0.238), (0.07, 0.065, 0.025), goggle_lens, par=self.head_pivot, emissive=True)
        self._part((0.09, 0.32, 0.238), (0.07, 0.065, 0.025), goggle_lens, par=self.head_pivot, emissive=True)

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
        """Build the Banner Shaman rig under `world_root`."""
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
            self._part((0.0, -0.22, 0.0), (0.235, 0.42, 0.235), leather, par=lp)
            self._part((0.0, -0.44, 0.0), (0.27, 0.14, 0.27), wolf_fur, par=lp)
            self._part((0.0, -0.58, 0.0), (0.245, 0.20, 0.245), leather, par=lp)
            self._part((0.0, -0.68, 0.06), (0.28, 0.12, 0.34), (58, 40, 28), par=lp)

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
            self._part((nx, 1.32, 0.282), (0.06, 0.14, 0.05), ivory, rot=(0, 0, nx * 35))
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
        self._part((0.0, -0.46, 0.0), (0.255, 0.18, 0.26), leather, par=self.arm_l)
        self._part((0.0, -0.46, 0.135), (0.14, 0.08, 0.05), ivory, par=self.arm_l)
        self._part((0.0, -0.60, 0.015), (0.20, 0.14, 0.19), skin_shade, par=self.arm_l)
        self._part((0.0, -0.66, 0.14), (0.16, 0.16, 0.16), spirit_teal, par=self.arm_l, emissive=True)

        # Right Orc arm with fur pauldron, bone bracer & towering elemental totem-banner staff
        self.arm_r.position = (0.50, 1.40, 0.0)
        self._part((0.02, 0.04, 0.0), (0.32, 0.24, 0.36), tiger_fur, par=self.arm_r, rot=(0, 0, -10))
        self._part((0.02, 0.08, 0.18), (0.24, 0.07, 0.04), tiger_dark, par=self.arm_r, rot=(0, 0, -10))
        self._part((0.0, -0.24, 0.0), (0.22, 0.36, 0.22), skin, par=self.arm_r)
        self._part((0.0, -0.46, 0.0), (0.255, 0.18, 0.26), leather, par=self.arm_r)
        self._part((0.0, -0.60, 0.015), (0.20, 0.14, 0.19), skin_shade, par=self.arm_r)

        # Gnarled elemental totem-banner staff (spaced cleanly outside head & antlers, cloth proud of pole!)
        self._part((0.10, 0.14, 0.28), (0.095, 2.45, 0.095), wood, par=self.arm_r)
        self._part((0.10, 1.18, 0.28), (0.76, 0.12, 0.12), ivory, par=self.arm_r)
        self._part((-0.26, 1.32, 0.28), (0.08, 0.28, 0.08), feather_teal, par=self.arm_r, rot=(0, 0, 18))
        self._part((0.46, 1.32, 0.28), (0.08, 0.28, 0.08), feather_red, par=self.arm_r, rot=(0, 0, -18))
        self._banner_cloth = self._part((0.10, 0.68, 0.36), (0.54, 0.86, 0.04), tiger_fur, par=self.arm_r)
        self._part((0.10, 0.72, 0.398), (0.24, 0.24, 0.03), spirit_teal, par=self.arm_r, emissive=True)
        self._totem_orb = self._part((0.10, 1.48, 0.28), (0.24, 0.24, 0.24), spirit_amber, par=self.arm_r, emissive=True)

        # OrcVisual head: dark green skin, heavy brow, lower tusks, pointed ears, tribal war-paint & beast-antler headdress!
        self.head_pivot.position = (0.0, 1.50, 0.04)
        self._part((0.0, 0.26, 0.0), (0.48, 0.46, 0.46), skin, par=self.head_pivot)
        self._part((0.0, 0.35, 0.235), (0.46, 0.09, 0.07), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.09, 0.05), (0.44, 0.16, 0.40), skin_shade, par=self.head_pivot)
        self._part((0.0, 0.11, 0.252), (0.28, 0.05, 0.025), (26, 20, 22), par=self.head_pivot)
        # Prominent Orc lower tusks
        self._part((-0.12, 0.17, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        self._part((0.12, 0.17, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        # Tribal white war-paint streaks across cheekbones & glowing elemental amber eyes
        self._part((-0.14, 0.21, 0.242), (0.12, 0.035, 0.022), war_paint, par=self.head_pivot, rot=(0, 0, -14))
        self._part((0.14, 0.21, 0.242), (0.12, 0.035, 0.022), war_paint, par=self.head_pivot, rot=(0, 0, 14))
        self._part((-0.12, 0.28, 0.244), (0.085, 0.055, 0.026), spirit_amber, par=self.head_pivot, emissive=True)
        self._part((0.12, 0.28, 0.244), (0.085, 0.055, 0.026), spirit_amber, par=self.head_pivot, emissive=True)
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
            self._part((0.0, -0.54, 0.03), (0.38, 0.28, 0.46), stone_mid, par=lp)
            # Petrified-wood side band: outer face 0.045u proud of the boot (±0.19) and 0.055u of the leg (±0.17)
            self._part((side * 0.185, -0.46, 0.0), (0.08, 0.26, 0.10), bark_red, par=lp)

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


class RuneforgeSentinelVisual(_CompactHumanoidVisual):
    """Dwarven bronze-and-basalt automaton with horned anvil helm, glowing cyan rune visor,
    pulsing runic chest furnace core, tiered bronze pauldrons, and an integral Runic War-Hammer."""

    _HP_Y = 2.85
    _SHADOW_SZ = 1.38

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(132, 232, 255))
        self.body_pivot.scale = 1.18
        basalt_dk = (48, 52, 62)
        basalt_mid = (74, 80, 94)
        bronze_mid = (168, 122, 54)
        bronze_lt = (214, 166, 78)
        iron_dark = (36, 40, 48)
        rune_cyan = (76, 228, 248)
        ember_hot = (255, 174, 52)

        # 1. Heavy basalt-and-bronze piston legs (strictly stepped cross-sections, zero coplanar faces)
        self.leg_l.position = (-0.27, 0.70, 0.0)
        self.leg_r.position = (0.27, 0.70, 0.0)
        for _side, lp in ((-1, self.leg_l), (1, self.leg_r)):
            self._part((0.0, -0.15, 0.0), (0.30, 0.30, 0.32), basalt_dk, par=lp)
            self._part((0.0, -0.35, 0.0), (0.34, 0.10, 0.36), bronze_mid, par=lp)
            self._part((0.0, -0.54, 0.02), (0.38, 0.28, 0.44), basalt_mid, par=lp)

        # 2. Broad Dwarven chassis torso with bronze breastplate yoke & pulsing Runeforge furnace core
        self._part((0.0, 0.77, 0.0), (0.74, 0.18, 0.48), iron_dark)
        self._part((0.0, 1.18, 0.0), (0.92, 0.64, 0.58), basalt_mid)
        self._part((0.0, 1.39, 0.0), (0.98, 0.20, 0.64), bronze_mid)
        self._part((0.0, 1.08, 0.31), (0.38, 0.30, 0.06), bronze_lt)
        self._furnace_core = self._part((0.0, 1.08, 0.355), (0.22, 0.22, 0.05), rune_cyan, rot=(0, 0, 45), emissive=True)
        self._furnace_ember = self._part((0.0, 1.08, 0.39), (0.11, 0.11, 0.04), ember_hot, rot=(0, 0, 45), emissive=True)
        # Dorsal boiler exhaust stack on back
        self._part((0.0, 1.10, -0.33), (0.48, 0.30, 0.10), bronze_mid)

        # 3. Hammered Dwarven helm with horned anvil brow-crown, rune visor & forged bronze beard-plate
        self.head_pivot.position = (0.0, 1.50, 0.03)
        self._part((0.0, 0.21, 0.0), (0.48, 0.38, 0.46), basalt_dk, par=self.head_pivot)
        self._part((0.0, 0.35, 0.0), (0.54, 0.14, 0.52), bronze_lt, par=self.head_pivot)
        for side in (-1, 1):
            self._part((side * 0.33, 0.40, 0.0), (0.12, 0.20, 0.14), bronze_mid, par=self.head_pivot)
        self._part((0.0, 0.195, 0.25), (0.32, 0.065, 0.04), rune_cyan, par=self.head_pivot, emissive=True)
        self._part((0.0, 0.085, 0.25), (0.36, 0.11, 0.06), bronze_mid, par=self.head_pivot)

        # 4. Piston arms (pivots outside ±0.49 yoke!) + integral Dwarven Runic War-Hammer in right hand
        self.arm_l.position = (-0.68, 1.42, 0.0)
        self.arm_r.position = (0.68, 1.42, 0.0)
        for side, ap in ((-1, self.arm_l), (1, self.arm_r)):
            self._part((0.0, 0.04, 0.0), (0.34, 0.28, 0.38), bronze_lt, par=ap)
            self._part((0.0, -0.28, 0.0), (0.26, 0.36, 0.26), basalt_dk, par=ap)
            self._part((side * 0.15, -0.28, 0.0), (0.04, 0.24, 0.08), rune_cyan, par=ap, emissive=True)
            self._part((0.0, -0.55, 0.02), (0.32, 0.18, 0.32), bronze_mid, par=ap)
            if side == 1:
                # Integral Dwarven Runic War-Hammer extending forward along +Z
                self._part((0.0, -0.55, 0.42), (0.09, 0.09, 0.92), iron_dark, par=ap)
                self._part((0.0, -0.55, 0.78), (0.30, 0.48, 0.28), basalt_mid, par=ap)
                self._part((0.0, -0.55, 0.78), (0.34, 0.16, 0.14), rune_cyan, par=ap, emissive=True)

    def _animate_custom(self, time_s: float, stride: float) -> None:
        spd = 7.5 if self.monster.is_enraged else 3.8
        pulse = 1.0 + 0.16 * math.sin(time_s * spd + self._phase)
        self._furnace_core.scale = (0.22 * pulse, 0.22 * pulse, 0.05)


class CongregationVisual:
    """Five tiny kneeling acolytes in crimson-maroon robes; hoods fully shroud the faces (no features at all).

    Every acolyte holds the Hierophant's pleading pose (kneeling, trembling, arms outstretched and waving) all
    the time; while the choir chants (``buff_cast_anim_timer``) the arms lift and the hoods tilt skyward.
    """

    ACOLYTE_SCALE = 0.88
    # (x, z) offsets in congregation space (tight cluster, scaled figures are ~1.7u tall)
    LAYOUT = ((0.0, 0.0), (-1.24, 0.80), (1.24, 0.80), (-1.00, -0.92), (1.00, -0.92))

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Congregation rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.4 + monster.home_z * 1.8) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""
        self._figures: list[dict] = []

        robe = (112, 18, 30)
        robe_deep = (74, 10, 20)
        robe_hi = (140, 26, 40)
        trim = (96, 14, 26)

        def part(pos, scale, rgb, par):
            ent = Entity(parent=par, model="cube", position=pos, scale=scale, color=color.rgb32(*rgb), shader=lit_with_shadows_shader)
            self._parts.append((ent, rgb))
            return ent

        for i, (ox, oz) in enumerate(self.LAYOUT):
            fig = Entity(parent=self.root, position=(ox, 0.0, oz), scale=self.ACOLYTE_SCALE)
            body = Entity(parent=fig)
            # Robe skirt flaring to the floor, torso, shoulder mantle
            leg_l = Entity(parent=body, position=(-0.14, 0.48, 0.0))
            leg_r = Entity(parent=body, position=(0.14, 0.48, 0.0))
            part((0.0, -0.24, 0.0), (0.20, 0.46, 0.22), robe_deep, leg_l)
            part((0.0, -0.24, 0.0), (0.20, 0.46, 0.22), robe_deep, leg_r)
            part((0.0, 0.44, 0.0), (0.62, 0.62, 0.40), robe, body)
            part((0.0, 0.14, 0.0), (0.66, 0.10, 0.44), trim, body)
            part((0.0, 1.08, 0.0), (0.56, 0.66, 0.36), robe, body)
            part((0.0, 1.09, 0.208), (0.16, 0.62, 0.04), robe_hi, body)
            part((0.0, 1.36, 0.0), (0.72, 0.16, 0.40), robe_deep, body)
            # Deep hood: the whole head is cloth (a slightly darker front panel reads as shadowed cloth, never a face)
            head = Entity(parent=body, position=(0.0, 1.44, 0.0))
            part((0.0, 0.20, 0.02), (0.50, 0.46, 0.46), robe_deep, head)
            part((0.0, 0.20, 0.265), (0.34, 0.34, 0.04), (58, 6, 14), head)
            part((0.0, 0.46, -0.02), (0.46, 0.12, 0.50), robe, head)
            part((-0.29, 0.20, 0.0), (0.06, 0.40, 0.46), robe, head)
            part((0.29, 0.20, 0.0), (0.06, 0.40, 0.46), robe, head)
            # Sleeved arms ending in cloth-covered hands (no skin)
            arm_l = Entity(parent=body, position=(-0.405, 1.25, 0.0))
            arm_r = Entity(parent=body, position=(0.405, 1.25, 0.0))
            for arm in (arm_l, arm_r):
                part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), robe, arm)
                part((0.0, -0.44, 0.02), (0.24, 0.08, 0.30), robe_hi, arm)
                part((0.0, -0.50, 0.02), (0.14, 0.12, 0.14), robe_deep, arm)
            self._figures.append({"fig": fig, "body": body, "head": head, "arm_l": arm_l, "arm_r": arm_r,
                                  "leg_l": leg_l, "leg_r": leg_r, "ph": self._phase + i * 1.37})

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(4.60, 0.03, 4.60),
            color=color.rgba32(24, 6, 10, 128),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(246, 214, 200), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Congregation for this frame: hit flash, health bar, nameplate."""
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
            fall = min(1.0, m.death_timer / 0.40)
            for f in self._figures:
                f["body"].rotation_x = -90.0 * fall
                f["body"].y = -0.10 * fall
            for ent in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        chant = min(1.0, float(getattr(m, "buff_cast_anim_timer", 0.0)) / 0.25)
        for f in self._figures:
            ph = f["ph"]
            tremble = math.sin(time_s * 16.0 + ph) * 2.2
            wave = math.sin(time_s * 4.4 + ph) * 4.5
            # The Hierophant's kneeling plea, held constantly
            f["body"].y = -0.36
            f["body"].rotation = (12.0 - 10.0 * chant, 0.0, tremble * 0.65)
            f["leg_l"].rotation_x = 84.0
            f["leg_r"].rotation_x = 84.0
            lift = 38.0 * chant  # arms rise higher while chanting
            f["arm_l"].rotation = (-82.0 - lift + wave, 16.0, -14.0)
            f["arm_r"].rotation = (-86.0 - lift - wave, -16.0, 14.0)
            f["head"].rotation = (-12.0 - 14.0 * chant, math.sin(time_s * 5.2 + ph) * 10.0, 0.0)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 150, 140) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.50, m.z)) if show_ui else None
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
            for ent in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, True)
        else:
            for ent in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)


class CinderFlagellantVisual(_CompactHumanoidVisual):
    """Tattered ash-daubed Cinderstead zealot swinging a glowing wyrdstone-crusted bell-censer."""

    _HP_Y = 2.02
    _SHADOW_SZ = 0.72

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(176, 248, 142))
        robe_dark = (52, 54, 52)
        robe_ash = (92, 94, 88)
        rope_col = (146, 128, 96)
        skin_pale = (188, 182, 168)
        iron = (62, 66, 70)
        brass = (186, 148, 62)
        wyrd_glow = (124, 246, 94)

        self.leg_l.position = (-0.14, 0.46, 0.0)
        self.leg_r.position = (0.14, 0.46, 0.0)
        for lp in (self.leg_l, self.leg_r):
            self._part((0.0, -0.18, 0.0), (0.15, 0.36, 0.15), robe_dark, par=lp)
            self._part((0.0, -0.40, 0.02), (0.18, 0.12, 0.24), (42, 36, 32), par=lp)

        # Tattered charcoal tunic + hemp rope sash
        self._part((0.0, 0.76, 0.0), (0.48, 0.60, 0.30), robe_dark)
        self._part((0.0, 0.54, 0.0), (0.52, 0.10, 0.34), rope_col)
        self._part((0.0, 0.96, 0.0), (0.54, 0.14, 0.34), robe_ash)

        # Left arm (cleanly outside torso/sash half-width 0.27)
        self.arm_l.position = (-0.35, 0.96, 0.0)
        self._part((0.0, -0.17, 0.0), (0.14, 0.34, 0.14), robe_dark, par=self.arm_l)
        self._part((0.0, -0.39, 0.0), (0.11, 0.10, 0.11), skin_pale, par=self.arm_l)

        # Right arm wielding a glowing Wyrd-Censer flail
        self.arm_r.position = (0.35, 0.96, 0.0)
        self._part((0.0, -0.17, 0.0), (0.14, 0.34, 0.14), robe_dark, par=self.arm_r)
        self._part((0.0, -0.39, 0.0), (0.11, 0.10, 0.11), skin_pale, par=self.arm_r)
        self._part((0.0, -0.46, 0.14), (0.045, 0.36, 0.045), iron, par=self.arm_r, rot=(24, 0, 0))
        self._part((0.0, -0.66, 0.22), (0.18, 0.18, 0.18), brass, par=self.arm_r)
        self._part((0.0, -0.66, 0.22), (0.11, 0.22, 0.11), wyrd_glow, par=self.arm_r, emissive=True)

        # Hooded ash-daubed head with feverish glowing green eyes
        self.head_pivot.position = (0.0, 1.08, 0.0)
        self._part((0.0, 0.17, 0.0), (0.30, 0.30, 0.30), skin_pale, par=self.head_pivot)
        self._part((0.0, 0.19, -0.04), (0.36, 0.36, 0.32), robe_ash, par=self.head_pivot)
        self._part((-0.075, 0.19, 0.168), (0.052, 0.042, 0.03), wyrd_glow, par=self.head_pivot, emissive=True)
        self._part((0.075, 0.19, 0.168), (0.052, 0.042, 0.03), wyrd_glow, par=self.head_pivot, emissive=True)


class PlagueScavengerVisual(_CompactHumanoidVisual):
    """Beaked plague-mask Cinderstead raider in an oilcloth coat clutching a glowing Wyrd-flask bomb."""

    _HP_Y = 2.08
    _SHADOW_SZ = 0.72

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root, label_rgb=(176, 248, 142))
        coat_dark = (38, 42, 40)
        coat_trim = (68, 76, 66)
        leather = (74, 54, 38)
        brass = (196, 158, 62)
        mask_bone = (224, 218, 198)
        wyrd_glow = (128, 252, 96)

        self.leg_l.position = (-0.14, 0.46, 0.0)
        self.leg_r.position = (0.14, 0.46, 0.0)
        for lp in (self.leg_l, self.leg_r):
            self._part((0.0, -0.17, 0.0), (0.15, 0.34, 0.15), coat_dark, par=lp)
            self._part((0.0, -0.39, 0.02), (0.18, 0.14, 0.24), leather, par=lp)

        # Dark oilcloth trenchcoat + satchel belt + brass buckle
        self._part((0.0, 0.76, 0.0), (0.50, 0.64, 0.32), coat_dark)
        self._part((0.0, 0.56, 0.0), (0.54, 0.09, 0.36), leather)
        self._part((0.0, 0.56, 0.198), (0.12, 0.11, 0.04), brass)
        self._part((0.0, 0.98, 0.0), (0.56, 0.12, 0.36), coat_trim)

        # Left arm
        self.arm_l.position = (-0.36, 0.96, 0.0)
        self._part((0.0, -0.17, 0.0), (0.14, 0.34, 0.14), coat_dark, par=self.arm_l)
        self._part((0.0, -0.39, 0.0), (0.11, 0.10, 0.11), leather, par=self.arm_l)

        # Right arm clutching a glowing green Wyrd-flask bomb
        self.arm_r.position = (0.36, 0.96, 0.0)
        self._part((0.0, -0.17, 0.0), (0.14, 0.34, 0.14), coat_dark, par=self.arm_r)
        self._part((0.0, -0.39, 0.0), (0.11, 0.10, 0.11), leather, par=self.arm_r)
        self._part((0.0, -0.46, 0.14), (0.16, 0.18, 0.16), wyrd_glow, par=self.arm_r, emissive=True)
        self._part((0.0, -0.34, 0.14), (0.07, 0.06, 0.07), leather, par=self.arm_r)

        # Iconic beaked plague mask + glowing green lenses + wide-brimmed slouch hat
        self.head_pivot.position = (0.0, 1.10, 0.0)
        self._part((0.0, 0.16, 0.0), (0.32, 0.32, 0.32), coat_dark, par=self.head_pivot)
        self._part((0.0, 0.16, 0.185), (0.26, 0.24, 0.05), mask_bone, par=self.head_pivot)
        self._part((0.0, 0.12, 0.30), (0.10, 0.09, 0.20), mask_bone, par=self.head_pivot, rot=(10, 0, 0))
        self._part((-0.075, 0.20, 0.222), (0.068, 0.058, 0.028), wyrd_glow, par=self.head_pivot, emissive=True)
        self._part((0.075, 0.20, 0.222), (0.068, 0.058, 0.028), wyrd_glow, par=self.head_pivot, emissive=True)
        self._part((0.0, 0.345, 0.0), (0.56, 0.05, 0.56), coat_trim, par=self.head_pivot)
        self._part((0.0, 0.46, 0.0), (0.34, 0.18, 0.34), coat_dark, par=self.head_pivot)


class CultistVisual(_PartBuilder):
    """Tall, gaunt Cinderstead Cultist in dusty ash robes, stark square hood, bone mask & upright crook-staff censer."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._censer_glows: list[Entity] = []
        self._phase: float = (monster.home_x * 1.3 + monster.home_z * 2.2) % 6.28
        self._was_flashing: bool = False
        self._was_casting: bool = False
        self._last_label: str = ""

        part = self._part

        # Old Cinderstead palette: weathered beige/tan robes, verdigris-teal scapular, knotted hemp rope, bone mask
        robe_main = (164, 142, 110)
        robe_shade = (128, 108, 82)
        robe_hem = (92, 76, 56)
        stole_teal = (54, 96, 84)
        rope = (122, 94, 62)
        copper_trim = (168, 118, 66)
        iron_dark = (52, 50, 58)
        void_face = (10, 10, 14)
        mask_bone = (218, 210, 188)
        eye_wyrd = (126, 252, 112)
        demon_violet = (218, 62, 168)

        # Shadowed striding legs & worn leather boots beneath floor-length robes
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.54, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.54, 0.0))
        for lp in (self.leg_l, self.leg_r):
            part((0.0, -0.22, 0.0), (0.17, 0.42, 0.18), robe_hem, par=lp)
            part((0.0, -0.48, 0.02), (0.20, 0.12, 0.25), (42, 34, 28), par=lp)

        # Long floor-length ash-cloth robe skirt, darkened hem, and front/back verdigris scapular panels
        part((0.0, 0.54, 0.0), (0.60, 0.88, 0.42), robe_main)
        part((0.0, 0.14, 0.0), (0.64, 0.12, 0.46), robe_hem)
        part((0.0, 0.57, 0.244), (0.22, 0.70, 0.036), stole_teal)
        part((0.0, 0.57, -0.244), (0.22, 0.70, 0.036), stole_teal)

        # Tall gaunt upper robe torso, knotted hemp-rope waist cord + hanging tassel, scapular & shoulder mantle
        part((0.0, 1.38, 0.0), (0.54, 0.80, 0.36), robe_main)
        part((0.0, 1.00, 0.0), (0.66, 0.10, 0.48), rope)
        part((-0.22, 1.00, 0.266), (0.09, 0.10, 0.036), rope)
        part((-0.22, 0.72, 0.266), (0.055, 0.44, 0.036), rope)
        part((0.0, 1.35, 0.214), (0.22, 0.54, 0.036), stole_teal)
        part((0.0, 1.38, 0.252), (0.10, 0.18, 0.024), copper_trim)
        part((0.0, 1.35, -0.214), (0.22, 0.54, 0.036), stole_teal)
        part((0.0, 1.72, 0.0), (0.66, 0.14, 0.44), robe_shade)

        # Stark boxy SQUARE HOOD framing a cracked pale bone ritual mask (~2.38u total height)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.80, 0.0))
        part((0.0, 0.26, -0.02), (0.34, 0.38, 0.28), void_face, par=self.head_pivot)
        part((0.0, 0.24, 0.156), (0.26, 0.30, 0.044), mask_bone, par=self.head_pivot)
        part((-0.07, 0.26, 0.198), (0.068, 0.034, 0.022), eye_wyrd, par=self.head_pivot, emissive=True)
        part((0.07, 0.26, 0.198), (0.068, 0.034, 0.022), eye_wyrd, par=self.head_pivot, emissive=True)
        part((0.0, 0.34, 0.198), (0.028, 0.085, 0.022), demon_violet, par=self.head_pivot, emissive=True)
        # Wide flat square overhanging hood roof, crisp vertical side drapes, back cowl & teal brow trim
        part((0.0, 0.52, 0.02), (0.58, 0.12, 0.56), robe_main, par=self.head_pivot)
        part((-0.23, 0.22, 0.01), (0.09, 0.48, 0.50), robe_shade, par=self.head_pivot)
        part((0.23, 0.22, 0.01), (0.09, 0.48, 0.50), robe_shade, par=self.head_pivot)
        part((0.0, 0.22, -0.215), (0.36, 0.48, 0.08), robe_shade, par=self.head_pivot)
        part((0.0, 0.52, 0.320), (0.56, 0.08, 0.024), stole_teal, par=self.head_pivot)

        # Left robed arm clutching a bound occult demon-sigil grimoire (cleanly outside ±0.33 mantle/rope)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.46, 1.60, 0.0))
        part((0.0, -0.26, 0.0), (0.18, 0.52, 0.20), robe_main, par=self.arm_l)
        part((0.0, -0.54, 0.0), (0.21, 0.08, 0.23), stole_teal, par=self.arm_l)
        part((0.0, -0.63, 0.0), (0.13, 0.12, 0.13), mask_bone, par=self.arm_l)
        part((0.0, -0.63, 0.18), (0.16, 0.22, 0.18), (52, 34, 44), par=self.arm_l)
        g_book = part((0.0, -0.63, 0.286), (0.09, 0.12, 0.020), demon_violet, par=self.arm_l, emissive=True)
        self._censer_glows.append(g_book)

        # Right robed arm carrying a TALL UPRIGHT IRON CROOK-STAFF with a hanging iron-cage demonic censer
        self.arm_r = Entity(parent=self.body_pivot, position=(0.46, 1.60, 0.0))
        part((0.0, -0.26, 0.0), (0.18, 0.52, 0.20), robe_main, par=self.arm_r)
        part((0.0, -0.54, 0.0), (0.21, 0.08, 0.23), stole_teal, par=self.arm_r)
        part((0.0, -0.63, 0.0), (0.13, 0.12, 0.13), mask_bone, par=self.arm_r)
        # Tall vertical iron lantern-crook staff rising above the hood
        part((0.0, -0.10, 0.16), (0.065, 1.92, 0.065), iron_dark, par=self.arm_r)
        part((0.0, 0.86, 0.36), (0.075, 0.075, 0.44), iron_dark, par=self.arm_r)
        part((0.0, 0.86, 0.16), (0.10, 0.12, 0.10), copper_trim, par=self.arm_r)

        # Swinging chained iron-cage demonic censer suspended from the crook tip
        self.censer_chain = Entity(parent=self.arm_r, position=(0.0, 0.82, 0.54))
        part((0.0, -0.10, 0.0), (0.044, 0.16, 0.044), iron_dark, par=self.censer_chain)
        part((0.0, -0.26, 0.0), (0.044, 0.16, 0.044), iron_dark, par=self.censer_chain, rot=(0, 45, 0))
        part((0.0, -0.38, 0.0), (0.24, 0.07, 0.24), iron_dark, par=self.censer_chain)
        part((0.0, -0.74, 0.0), (0.24, 0.07, 0.24), iron_dark, par=self.censer_chain)
        part((0.0, -0.835, 0.0), (0.08, 0.12, 0.08), copper_trim, par=self.censer_chain)
        for bx in (-0.095, 0.095):
            for bz in (-0.095, 0.095):
                part((bx, -0.56, bz), (0.04, 0.29, 0.04), iron_dark, par=self.censer_chain)
        g_core = part((0.0, -0.56, 0.0), (0.14, 0.21, 0.14), demon_violet, par=self.censer_chain, emissive=True)
        self._censer_glows.append(g_core)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.98, 0.03, 0.98),
            color=color.rgba32(12, 10, 18, 134),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.152, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.011), color=color.rgb32(198, 72, 168), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.60, color=color.rgb32(232, 224, 206), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Cultist: gaunt looming stride, crook-staff censer swing, demon-summoning chant, and nameplate."""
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
            self.body_pivot.rotation_x = -90.0 * fall
            self.body_pivot.y = -0.12 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        self.body_pivot.rotation_x = 0.0
        speed = math.hypot(m.vx, m.vz)
        stride = math.sin(time_s * 6.0 + self._phase) * min(1.0, speed / 2.1)
        self.body_pivot.y = abs(stride) * 0.042
        self.leg_l.rotation_x = stride * 18.0
        self.leg_r.rotation_x = -stride * 18.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.1 + self._phase) * 4.5

        cast_timer = float(getattr(m, "cast_anim_timer", 0.0))
        casting = cast_timer > 0.0
        if casting:
            # Raise grimoire and thrust crook-staff forward as demonic rift opens
            self.arm_l.rotation_x = -68.0
            self.arm_r.rotation_x = -46.0
            self.censer_chain.rotation_x = math.sin(time_s * 14.0) * 32.0
        elif m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.38)) * math.pi)
            self.arm_l.rotation_x = -26.0 - stride * 12.0
            self.arm_r.rotation_x = 64.0 * p
            self.censer_chain.rotation_x = -64.0 * p
        else:
            self.arm_l.rotation_x = -24.0 - stride * 12.0
            self.arm_r.rotation_x = -8.0 + stride * 10.0
            self.censer_chain.rotation_x = math.sin(time_s * 3.6 + self._phase) * 16.0

        if casting != self._was_casting:
            self._was_casting = casting
            glow_col = color.rgb32(255, 198, 72) if casting else color.rgb32(218, 62, 168)
            for ge in self._censer_glows:
                ge.color = glow_col

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 118, 108) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.68, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (32.0 * 32.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.146 * ratio
            self.hp_fill.position = (ux - 0.073 * (1.0 - ratio), uy, 0.0)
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


