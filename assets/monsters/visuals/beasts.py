"""Beast family 3D monster rigs (wildlife, mounts, fungal creatures, goblinoids)."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate
from assets.monsters.visuals._common import _PartBuilder


class BadgerVisual:
    """Squat, stocky low-poly 3D Badger carrying a sharp 3-pronged Trident and an Iron-Rimmed Shield."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Badger rig under `world_root`, with its ground shadow."""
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
        part((0.0, -0.27, 0.20), (0.16, 0.05, 0.07), claw, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.21, 0.30, 0.02))
        part((0.0, -0.14, 0.0), (0.19, 0.28, 0.22), fur_dark, par=self.leg_r)
        part((0.0, -0.27, 0.07), (0.20, 0.08, 0.26), fur_dark, par=self.leg_r)
        part((0.0, -0.27, 0.20), (0.16, 0.05, 0.07), claw, par=self.leg_r)

        # Squat, wide grizzled badger body (dark underside + silver-gray hunched back + stubby tail — stepped Z planes)
        part((0.0, 0.44, -0.02), (0.62, 0.34, 0.54), fur_dark)
        part((0.0, 0.62, -0.02), (0.68, 0.30, 0.60), fur_gray)
        part((0.0, 0.74, -0.04), (0.54, 0.12, 0.48), fur_light)
        # Stubby fluffy badger tail at the back
        part((0.0, 0.50, -0.34), (0.20, 0.17, 0.20), fur_gray)
        part((0.0, 0.51, -0.455), (0.14, 0.11, 0.10), stripe_white)

        # Iconic low-slung striped Badger head (white center stripe + bold black eye masks + snout)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.74, 0.24))
        # Main white-base skull + tapered snout
        part((0.0, 0.14, 0.06), (0.44, 0.34, 0.42), stripe_white, par=self.head_pivot)
        part((0.0, 0.06, 0.30), (0.26, 0.20, 0.24), stripe_white, par=self.head_pivot)
        # Bold black/charcoal badger eye-mask stripes down left & right sides of the face (proud of skull X=±0.22 & Z=+0.27)
        part((-0.155, 0.16, 0.145), (0.15, 0.22, 0.33), fur_dark, par=self.head_pivot)
        part((0.155, 0.16, 0.145), (0.15, 0.22, 0.33), fur_dark, par=self.head_pivot)
        # Crisp white center forehead blaze standing out between the black masks
        part((0.0, 0.25, 0.165), (0.13, 0.17, 0.36), stripe_white, par=self.head_pivot)
        # Dark button nose & lower chin
        part((0.0, 0.09, 0.435), (0.12, 0.09, 0.06), fur_dark, par=self.head_pivot)
        part((0.0, -0.02, 0.24), (0.22, 0.06, 0.20), fur_dark, par=self.head_pivot)
        # Small rounded badger ears (dark with white tips, non-coplanar X/Z)
        part((-0.185, 0.33, 0.0), (0.11, 0.12, 0.085), fur_dark, par=self.head_pivot)
        part((-0.185, 0.40, 0.0), (0.085, 0.05, 0.065), stripe_white, par=self.head_pivot)
        part((0.185, 0.33, 0.0), (0.11, 0.12, 0.085), fur_dark, par=self.head_pivot)
        part((0.185, 0.40, 0.0), (0.085, 0.05, 0.065), stripe_white, par=self.head_pivot)

        # Glowing eyes (warm amber when passive, fiery red-orange when aggressive)
        eye_rgb = (255, 72, 48) if monster.temperament == "aggressive" else (255, 206, 82)
        self.eye_l = part((-0.135, 0.17, 0.326), (0.055, 0.055, 0.026), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.135, 0.17, 0.326), (0.055, 0.055, 0.026), eye_rgb, par=self.head_pivot, emissive=True)

        # Left stubby paw + sturdy Iron-Rimmed Shield!
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 0.58, 0.12))
        part((0.0, -0.06, 0.10), (0.16, 0.16, 0.28), fur_dark, par=self.arm_l)
        self.shield_root = Entity(parent=self.arm_l, position=(-0.10, -0.02, 0.26), rotation=(0, -18, 0))
        # Wooden plank shield face (z in [-0.035, +0.035])
        part((0.0, 0.0, 0.0), (0.48, 0.56, 0.07), wood_shield, par=self.shield_root)
        # Iron border rim around the shield (z in [-0.047, +0.057], >=0.012u proud on both faces; corners butt cleanly)
        part((0.0, 0.26, 0.005), (0.52, 0.07, 0.104), iron_rim, par=self.shield_root)
        part((0.0, -0.26, 0.005), (0.52, 0.07, 0.104), iron_rim, par=self.shield_root)
        part((-0.23, 0.0, 0.005), (0.07, 0.45, 0.104), iron_rim, par=self.shield_root)
        part((0.23, 0.0, 0.005), (0.07, 0.45, 0.104), iron_rim, par=self.shield_root)
        # Central gleaming steel boss
        part((0.0, 0.0, 0.05), (0.16, 0.16, 0.07), steel, par=self.shield_root)

        # Right stubby paw + sharp 3-pronged Trident Weapon!
        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 0.58, 0.12))
        part((0.0, -0.06, 0.10), (0.16, 0.16, 0.28), fur_dark, par=self.arm_r)
        self.trident_root = Entity(parent=self.arm_r, position=(0.06, 0.02, 0.20), rotation=(-16, 0, 0))
        # Long wooden/bronze polearm shaft pointing upward-forward
        part((0.0, 0.32, 0.0), (0.065, 1.24, 0.065), wood_haft, par=self.trident_root)
        # Golden-bronze decorative collar & trident crossbar
        part((0.0, 0.96, 0.0), (0.46, 0.08, 0.08), gold_trim, par=self.trident_root)
        # Three sharp gleaming steel prongs (tall center tine + flanking outer prongs)
        part((0.0, 1.24, 0.0), (0.052, 0.52, 0.045), steel, par=self.trident_root)
        part((0.0, 1.52, 0.0), (0.038, 0.12, 0.030), steel_tip, par=self.trident_root)
        part((-0.20, 1.16, 0.0), (0.055, 0.38, 0.045), steel, par=self.trident_root, rot=(0, 0, 8))
        part((-0.22, 1.36, 0.0), (0.035, 0.10, 0.035), steel_tip, par=self.trident_root, rot=(0, 0, 8))
        part((0.20, 1.16, 0.0), (0.055, 0.38, 0.045), steel, par=self.trident_root, rot=(0, 0, -8))
        part((0.22, 1.36, 0.0), (0.035, 0.10, 0.035), steel_tip, par=self.trident_root, rot=(0, 0, -8))

        self._build_overlays(world_root, ui_root, fur_gray, stripe_white)

    def _build_overlays(self, world_root: Entity, ui_root: Entity, bit_a, bit_b) -> None:
        """Ground shadow, death-pop bits and nameplate (shared with `HedgehogVisual`)."""
        monster = self.monster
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
                color=color.rgb32(*(bit_a if i % 2 == 0 else bit_b)),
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
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 178, 66), enabled=False),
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
        """Animate the Badger for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + 1.88, m.z))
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


class HedgehogVisual(BadgerVisual):
    """Squat low-poly Hedgehog Pikeman built to the Badger's proportions: quill coat, eye mask and a long pike.

    Swaps to a spiny ball while curled.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Hedgehog rig under `world_root`, with its ground shadow."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self.stand = Entity(parent=self.body_pivot)
        self.ball = Entity(parent=self.body_pivot, position=(0.0, 0.42, 0.0), enabled=False)
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []

        coat = (104, 78, 58)
        coat_light = (134, 104, 78)
        quill_brown = (74, 54, 42)
        quill_tip = (222, 202, 168)
        face = (198, 164, 124)
        limb = (54, 42, 38)
        nose = (42, 44, 50)
        claw = (212, 206, 190)
        wood_haft = (118, 76, 44)
        iron = (104, 114, 128)
        steel = (216, 228, 242)
        steel_tip = (244, 248, 255)
        gold_trim = (224, 178, 66)

        def part(pos, sc, rgb=coat, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
            e = Entity(
                parent=par or self.stand,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive and rgb not in (limb, nose):
                self._tint_parts.append((e, rgb))
            return e

        def quill(pos, rot, length, width=0.07, par=None) -> None:
            """Dark quill with a pale tip, growing along its own +Y from `pos`."""
            q = Entity(parent=par or self.stand, position=pos, rotation=rot)
            part((0.0, length * 0.5, 0.0), (width, length, width), quill_brown, par=q)
            part((0.0, length + 0.035, 0.0), (width * 0.62, 0.10, width * 0.62), quill_tip, par=q)

        # Short dark legs with pale claws
        self.leg_l = Entity(parent=self.stand, position=(-0.19, 0.26, 0.03))
        self.leg_r = Entity(parent=self.stand, position=(0.19, 0.26, 0.03))
        for leg in (self.leg_l, self.leg_r):
            part((0.0, -0.11, 0.0), (0.17, 0.24, 0.20), limb, par=leg)
            part((0.0, -0.215, 0.06), (0.19, 0.08, 0.25), limb, par=leg)
            part((0.0, -0.21, 0.19), (0.15, 0.05, 0.07), claw, par=leg)

        # Squat body: tan belly under a domed brown coat
        part((0.0, 0.38, 0.02), (0.50, 0.30, 0.46), face)
        part((0.0, 0.55, -0.05), (0.66, 0.32, 0.56), coat)
        part((0.0, 0.73, -0.08), (0.54, 0.12, 0.46), coat_light)

        # Quill coat sweeping back from the shoulders to the rump, plus two short rows on each flank
        for y, z, tilt, length, count in (
            (0.77, 0.10, -28, 0.20, 3),
            (0.78, -0.04, -42, 0.23, 4),
            (0.76, -0.18, -58, 0.25, 3),
            (0.66, -0.30, -74, 0.24, 4),
            (0.52, -0.31, -87, 0.22, 3),
            (0.40, -0.27, -100, 0.16, 2),
        ):
            for i in range(count):
                off = i - (count - 1) / 2
                quill((off * 0.165, y - abs(off) * 0.02, z), (tilt, 0, off * 11), length)
        for side in (-1, 1):
            for y, z in ((0.64, -0.02), (0.60, -0.19), (0.48, -0.11)):
                quill((side * 0.31, y, z), (-58, 0, side * 42), 0.17, width=0.06)

        # Low-slung head: long tapered snout, dark eye mask, round ears and a quill crest
        self.head_pivot = Entity(parent=self.stand, position=(0.0, 0.64, 0.24))
        part((0.0, 0.11, 0.05), (0.42, 0.32, 0.38), face, par=self.head_pivot)
        part((0.0, 0.045, 0.29), (0.24, 0.18, 0.20), face, par=self.head_pivot)
        part((0.0, 0.03, 0.42), (0.15, 0.12, 0.14), face, par=self.head_pivot)
        part((0.0, 0.065, 0.50), (0.10, 0.085, 0.07), nose, par=self.head_pivot)
        part((0.0, -0.055, 0.27), (0.17, 0.05, 0.20), limb, par=self.head_pivot)
        part((0.0, 0.285, 0.03), (0.45, 0.07, 0.36), quill_brown, par=self.head_pivot)
        for side in (-1, 1):
            part((side * 0.145, 0.135, 0.13), (0.16, 0.13, 0.26), limb, par=self.head_pivot)
            part((side * 0.225, 0.24, -0.03), (0.10, 0.13, 0.08), limb, par=self.head_pivot)
            part((side * 0.228, 0.245, 0.016), (0.055, 0.075, 0.02), face, par=self.head_pivot)
        for i in range(4):
            off = i - 1.5
            quill((off * 0.115, 0.30, 0.12), (-34, 0, off * 9), 0.15, width=0.06, par=self.head_pivot)

        # Glowing eyes (warm amber when passive, fiery red-orange when aggressive)
        eye_rgb = (255, 72, 48) if monster.temperament == "aggressive" else (255, 206, 82)
        self.eye_l = part((-0.125, 0.15, 0.266), (0.055, 0.055, 0.026), eye_rgb, par=self.head_pivot, emissive=True)
        self.eye_r = part((0.125, 0.15, 0.266), (0.055, 0.055, 0.026), eye_rgb, par=self.head_pivot, emissive=True)

        # Clawed paws, with the pike in the right (same wood, gold and steel as the Badger's trident)
        self.arm_l = Entity(parent=self.stand, position=(-0.37, 0.50, 0.13))
        self.arm_r = Entity(parent=self.stand, position=(0.37, 0.50, 0.13))
        for arm in (self.arm_l, self.arm_r):
            part((0.0, -0.05, 0.09), (0.14, 0.14, 0.27), limb, par=arm)
            part((0.0, -0.07, 0.235), (0.11, 0.07, 0.05), claw, par=arm)
        pike = Entity(parent=self.arm_r, position=(0.05, 0.02, 0.20), rotation=(-16, 0, 0))
        part((0.0, 0.52, 0.0), (0.062, 1.52, 0.062), wood_haft, par=pike)
        part((0.0, -0.25, 0.0), (0.085, 0.10, 0.085), iron, par=pike)
        part((0.0, 1.27, 0.0), (0.11, 0.10, 0.11), gold_trim, par=pike)
        part((0.0, 1.31, 0.0), (0.26, 0.045, 0.05), steel, par=pike)
        part((0.0, 1.47, 0.0), (0.11, 0.30, 0.035), steel, par=pike)
        part((0.0, 1.66, 0.0), (0.060, 0.12, 0.020), steel_tip, par=pike)

        # Curled ball: stacked coat-brown core with the same pale-tipped quills in every direction
        part((0.0, 0.0, 0.0), (0.60, 0.60, 0.60), coat, par=self.ball)
        part((0.0, 0.0, 0.0), (0.74, 0.42, 0.42), coat, par=self.ball)
        part((0.0, 0.0, 0.0), (0.44, 0.72, 0.44), coat, par=self.ball)
        part((0.0, 0.0, 0.0), (0.40, 0.40, 0.76), coat, par=self.ball)
        for tilt in (45, 90, 135):
            for yaw in range(0, 360, 45):
                aim = Entity(parent=self.ball, rotation=(0, yaw + (22 if tilt != 90 else 0), 0))
                rad = math.radians(tilt)
                quill((0.0, math.cos(rad) * 0.33, math.sin(rad) * 0.33), (tilt, 0, 0), 0.20, par=aim)
        quill((0.0, 0.33, 0.0), (0, 0, 0), 0.20, par=self.ball)

        self._build_overlays(world_root, ui_root, coat, quill_tip)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        super().update(time_s, px, pz, show_ui)
        m = self.monster
        curled = m.is_curled
        _set_enabled(self.ball, curled)
        _set_enabled(self.stand, not curled)
        self.arm_r.z = min(self.arm_r.z, 0.28)  # the Badger's full thrust would pull this shorter arm off the body
        if curled:
            self.body_pivot.rotation_z = math.sin(time_s * 14.0) * 3.0


class BearVisual:
    """Chunky, lumbering 3D Taiga Bear (quadruped brown grizzly with snow-dusted shoulders and pale claws)."""

    _FUR_DARK = (44, 26, 16)
    _FUR_MID = (62, 36, 22)
    _FUR_WARM = (78, 46, 28)
    _SNOUT_TAN = (114, 80, 52)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Bear rig under `world_root`, with its ground shadow, health bar, nameplate."""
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

        # Four sturdy bear legs with blocky paws & pale claws (spaced proud of body X=±0.470 so stride never Z-fights)
        self.leg_fl = Entity(parent=self.body_pivot, position=(-0.365, 0.48, 0.42))
        part((0.0, -0.22, 0.0), (0.25, 0.46, 0.28), fur_dark, par=self.leg_fl)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_fl)
        part((0.0, -0.46, 0.24), (0.22, 0.06, 0.06), claw, par=self.leg_fl)

        self.leg_fr = Entity(parent=self.body_pivot, position=(0.365, 0.48, 0.42))
        part((0.0, -0.22, 0.0), (0.25, 0.46, 0.28), fur_dark, par=self.leg_fr)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_fr)
        part((0.0, -0.46, 0.24), (0.22, 0.06, 0.06), claw, par=self.leg_fr)

        self.leg_bl = Entity(parent=self.body_pivot, position=(-0.365, 0.48, -0.44))
        part((0.0, -0.22, 0.0), (0.25, 0.46, 0.28), fur_dark, par=self.leg_bl)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_bl)

        self.leg_br = Entity(parent=self.body_pivot, position=(0.365, 0.48, -0.44))
        part((0.0, -0.22, 0.0), (0.25, 0.46, 0.28), fur_dark, par=self.leg_br)
        part((0.0, -0.44, 0.06), (0.28, 0.12, 0.34), fur_dark, par=self.leg_br)

        # Massive barrel chest, muscular dark-brown shoulder hump & round stubby tail
        part((0.0, 0.78, -0.02), (0.94, 0.68, 1.24), fur_mid)
        part((0.0, 1.02, 0.24), (0.86, 0.34, 0.62), fur_warm)
        part((0.0, 0.84, -0.68), (0.22, 0.22, 0.18), fur_dark)

        # Broad bear head with lighter tan muzzle, dark nose, rounded ears & expressive eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.96, 0.64))
        part((0.0, 0.06, 0.16), (0.62, 0.50, 0.52), fur_mid, par=self.head_pivot)
        part((0.0, -0.025, 0.46), (0.36, 0.27, 0.30), snout_tan, par=self.head_pivot)
        part((0.0, 0.075, 0.62), (0.16, 0.10, 0.07), nose_dark, par=self.head_pivot)
        part((-0.25, 0.34, 0.08), (0.15, 0.15, 0.11), fur_dark, par=self.head_pivot)
        part((0.25, 0.34, 0.08), (0.15, 0.15, 0.11), fur_dark, par=self.head_pivot)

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

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.16, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.010), color=color.rgb32(236, 198, 78), enabled=False),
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
        """Animate the Bear for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + 1.86, m.z))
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


class MushroomVisual:
    """Short, plump blocky Mushroom Hollow creature with orbiting golden-yellow magic sparkles."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        """Build the Mushroom rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        # Luminous golden cap spots (seated cleanly on lower brim shelf & upper crown — zero coplanarity with cap_top ±0.29!)
        part((-0.35, 0.86, 0.18), (0.10, 0.05, 0.11), spot_gold, emissive=True)
        part((0.35, 0.86, -0.18), (0.10, 0.05, 0.11), spot_gold, emissive=True)
        part((0.14, 0.99, 0.14), (0.11, 0.05, 0.11), spot_gold, emissive=True)
        part((-0.17, 0.99, -0.15), (0.10, 0.05, 0.10), spot_gold, emissive=True)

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
        """Animate the Mushroom for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + 1.32, m.z))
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
        """Build the Red Salamander rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.hp_bg = _plate_layer(
            Entity(parent=ui_parent, model="quad", scale=(0.156, 0.015), color=color.rgba32(14, 16, 22, 220), enabled=False),
            12,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_parent, model="quad", scale=(0.15, 0.010), color=color.rgb32(236, 72, 64), enabled=False),
            13,
        )
        self.label_text = _plate_layer(
            Text(parent=ui_parent, text="", origin=(0, 0), scale=0.60, color=color.rgb32(255, 196, 178), use_tags=False, enabled=False),
            14,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        """Animate the Red Salamander for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        pos_ui = _world_to_plate(Vec3(m.x, m.y + 0.96, m.z))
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


class GoblinVisual:
    """Scrappy, agile green-skinned Caldera Goblin with long pointed ears, red eyes, shabby cloth rags, and a Small Club."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Goblin rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, -0.28, 0.0), (0.11, 0.10, 0.105), skin_shade, par=self.leg_l)
        part((0.0, -0.34, 0.04), (0.13, 0.07, 0.21), skin, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.12, 0.36, 0.0))
        part((0.0, -0.14, 0.0), (0.13, 0.24, 0.13), cloth_rag, par=self.leg_r)
        part((0.0, -0.28, 0.0), (0.11, 0.10, 0.105), skin_shade, par=self.leg_r)
        part((0.0, -0.34, 0.04), (0.13, 0.07, 0.21), skin, par=self.leg_r)

        # Hunched shabby cloth tunic, rope sash, & tattered loincloth flaps
        part((0.0, 0.56, 0.0), (0.40, 0.40, 0.26), cloth_main)
        part((0.0, 0.42, 0.0), (0.43, 0.08, 0.29), cloth_sash)
        part((-0.08, 0.32, 0.12), (0.18, 0.16, 0.05), cloth_rag, rot=(8, 0, -6))
        part((0.09, 0.33, -0.12), (0.16, 0.14, 0.05), cloth_rag, rot=(-8, 0, 8))
        # Asymmetric ragged shoulder cloth strap
        part((-0.14, 0.68, 0.0), (0.14, 0.12, 0.28), cloth_rag, rot=(0, 0, 12))

        # Left arm (wiry green arm + cloth wrist wrap)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.28, 0.70, 0.0))
        part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_l)
        part((0.0, -0.26, 0.0), (0.13, 0.08, 0.13), cloth_rag, par=self.arm_l)
        part((0.0, -0.34, 0.02), (0.095, 0.09, 0.105), skin_shade, par=self.arm_l)

        # Right arm wielding a Small Club
        self.arm_r = Entity(parent=self.body_pivot, position=(0.28, 0.70, 0.0))
        part((0.0, -0.16, 0.0), (0.11, 0.32, 0.11), skin, par=self.arm_r)
        part((0.0, -0.26, 0.0), (0.13, 0.08, 0.13), cloth_rag, par=self.arm_r)
        part((0.0, -0.34, 0.02), (0.095, 0.09, 0.105), skin_shade, par=self.arm_r)
        # Small wooden club (handle -> thickened club head + iron ring)
        self.club_pivot = Entity(parent=self.arm_r, position=(0.0, -0.34, 0.08), rotation=(55, 0, 0))
        part((0.0, 0.14, 0.0), (0.07, 0.30, 0.07), club_wood, par=self.club_pivot)
        part((0.0, 0.34, 0.0), (0.14, 0.24, 0.14), club_dark, par=self.club_pivot)
        part((0.0, 0.38, 0.0), (0.16, 0.05, 0.16), iron_band, par=self.club_pivot)

        # Expressive Goblin Head: green skin, glowing red eyes, pointed nose, snaggletooth, & LONG pointed ears
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.78, 0.03))
        part((0.0, 0.18, 0.0), (0.38, 0.34, 0.36), skin, par=self.head_pivot)
        # Brow ridge + pointed nose + grin + fang
        part((0.0, 0.25, 0.188), (0.34, 0.06, 0.05), skin_shade, par=self.head_pivot)
        part((0.0, 0.15, 0.21), (0.08, 0.08, 0.10), skin_shade, par=self.head_pivot)
        part((0.0, 0.07, 0.184), (0.18, 0.04, 0.03), (32, 24, 24), par=self.head_pivot)
        part((0.05, 0.09, 0.198), (0.04, 0.05, 0.026), ivory, par=self.head_pivot)
        # Glowing red eyes
        part((-0.09, 0.20, 0.188), (0.075, 0.055, 0.028), red_eye, par=self.head_pivot, emissive=True)
        part((0.09, 0.20, 0.188), (0.075, 0.055, 0.028), red_eye, par=self.head_pivot, emissive=True)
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

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Goblin for this frame: attack swing, hit flash, health bar, nameplate."""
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
        proj = _world_to_plate(Vec3(m.x, m.y + 1.45, m.z)) if ui_near else None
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
        """Build the Orc rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        part((0.0, -0.22, 0.0), (0.235, 0.42, 0.235), leather, par=self.leg_l)
        part((0.0, -0.52, 0.0), (0.26, 0.28, 0.26), armor_dark, par=self.leg_l)
        part((0.0, -0.68, 0.06), (0.285, 0.12, 0.34), armor_mid, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.21, 0.72, 0.0))
        part((0.0, -0.22, 0.0), (0.235, 0.42, 0.235), leather, par=self.leg_r)
        part((0.0, -0.52, 0.0), (0.26, 0.28, 0.26), armor_dark, par=self.leg_r)
        part((0.0, -0.68, 0.06), (0.285, 0.12, 0.34), armor_mid, par=self.leg_r)

        # Broad armored torso: forged iron breastplate, studded belt, & layered tassets
        part((0.0, 1.12, 0.0), (0.76, 0.72, 0.46), armor_dark)
        part((0.0, 1.18, 0.225), (0.58, 0.46, 0.08), armor_mid)
        part((0.0, 1.18, 0.27), (0.14, 0.38, 0.04), armor_trim)
        # Heavy war belt + bronze buckle + front armor tasset
        part((0.0, 0.78, 0.0), (0.80, 0.14, 0.50), leather)
        part((0.0, 0.78, 0.265), (0.18, 0.12, 0.05), armor_trim)
        part((0.0, 0.64, 0.23), (0.42, 0.20, 0.07), armor_dark)

        # Left arm with heavy spiked iron pauldron & armored bracer
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.50, 1.40, 0.0))
        part((-0.02, 0.04, 0.0), (0.30, 0.26, 0.34), armor_mid, par=self.arm_l, rot=(0, 0, 10))
        part((-0.14, 0.16, 0.0), (0.10, 0.12, 0.10), armor_trim, par=self.arm_l, rot=(0, 0, 22))
        part((0.0, -0.24, 0.0), (0.22, 0.36, 0.22), skin, par=self.arm_l)
        part((0.0, -0.46, 0.0), (0.255, 0.22, 0.26), armor_dark, par=self.arm_l)
        part((0.0, -0.60, 0.015), (0.20, 0.14, 0.19), skin_shade, par=self.arm_l)

        # Right arm with heavy pauldron, bracer, & LARGE SWORD
        self.arm_r = Entity(parent=self.body_pivot, position=(0.50, 1.40, 0.0))
        part((0.02, 0.04, 0.0), (0.30, 0.26, 0.34), armor_mid, par=self.arm_r, rot=(0, 0, -10))
        part((0.14, 0.16, 0.0), (0.10, 0.12, 0.10), armor_trim, par=self.arm_r, rot=(0, 0, -22))
        part((0.0, -0.24, 0.0), (0.22, 0.36, 0.22), skin, par=self.arm_r)
        part((0.0, -0.46, 0.0), (0.255, 0.22, 0.26), armor_dark, par=self.arm_r)
        part((0.0, -0.60, 0.015), (0.20, 0.14, 0.19), skin_shade, par=self.arm_r)

        # Large forged greatsword held upright/forward in right hand
        self.sword_pivot = Entity(parent=self.arm_r, position=(0.0, -0.60, 0.10), rotation=(64, 0, 0))
        part((0.0, -0.10, 0.0), (0.11, 0.09, 0.11), armor_trim, par=self.sword_pivot)        # pommel
        part((0.0, 0.08, 0.0), (0.08, 0.30, 0.08), leather, par=self.sword_pivot)             # grip
        part((0.0, 0.24, 0.0), (0.44, 0.09, 0.12), armor_dark, par=self.sword_pivot)          # wide crossguard
        part((0.0, 0.82, 0.0), (0.20, 1.08, 0.06), blade_steel, par=self.sword_pivot)         # heavy broad blade
        part((0.0, 0.84, 0.032), (0.07, 1.02, 0.02), blade_edge, par=self.sword_pivot)        # fuller/edge highlight
        part((0.0, 1.42, 0.0), (0.12, 0.16, 0.044), blade_edge, par=self.sword_pivot)         # tapered blade tip

        # Tall imposing Orc Head: dark green skin, heavy brow, red eyes, lower tusks, & shorter pointed ears
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.50, 0.04))
        part((0.0, 0.25, 0.0), (0.48, 0.44, 0.46), skin, par=self.head_pivot)
        # Heavybrow ridge + protruding underbite jaw
        part((0.0, 0.35, 0.235), (0.46, 0.09, 0.07), skin_shade, par=self.head_pivot)
        part((0.0, 0.09, 0.05), (0.44, 0.16, 0.40), skin_shade, par=self.head_pivot)
        part((0.0, 0.11, 0.252), (0.28, 0.05, 0.025), (26, 20, 22), par=self.head_pivot)
        # Prominent lower tusks jutting upward
        part((-0.12, 0.17, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        part((0.12, 0.17, 0.28), (0.06, 0.11, 0.06), ivory, par=self.head_pivot)
        # Glowing red eyes
        part((-0.12, 0.28, 0.240), (0.085, 0.055, 0.03), red_eye, par=self.head_pivot, emissive=True)
        part((0.12, 0.28, 0.240), (0.085, 0.055, 0.03), red_eye, par=self.head_pivot, emissive=True)
        # Shorter pointed orc ears (distinct from Goblin's long ears)
        part((-0.28, 0.28, -0.02), (0.11, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, -10, 14))
        part((0.28, 0.28, -0.02), (0.11, 0.09, 0.07), skin, par=self.head_pivot, rot=(0, 10, -14))
        # Iron war-brow band
        part((0.0, 0.45, 0.0), (0.51, 0.09, 0.49), armor_dark, par=self.head_pivot)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(1.08, 0.03, 1.08),
            color=color.rgba32(12, 14, 22, 115),
            shader=unlit_shader,
            unlit=True,
        )

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.17, 0.016), color=color.rgba32(14, 16, 24, 210), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.16, 0.011), color=color.rgb32(236, 78, 66), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Orc for this frame: attack swing, hit flash, health bar, nameplate."""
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
        proj = _world_to_plate(Vec3(m.x, m.y + 2.28, m.z)) if ui_near else None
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
        """Build the Horse rig under `world_root`, with its ground shadow, health bar, nameplate."""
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

        # Sleek horse barrel torso, chest & hindquarters (staggered faces avoid Z-fighting on all 6 axes)
        part((0.0, 1.12, 0.0), (0.66, 0.60, 1.48), coat)
        part((0.0, 1.14, 0.44), (0.69, 0.50, 0.54), coat_l)
        part((0.0, 1.13, -0.46), (0.69, 0.52, 0.50), coat_d)
        # Subtle dark dorsal stripe along back (cleanly proud of barrel top at y=1.42)
        part((0.0, 1.425, -0.06), (0.14, 0.04, 1.18), mane)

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
        # Pointed equine ears with dark tips (offset along -8 deg ear tilt axis to avoid +/-Z' coplanarity)
        for ex in (-0.12, 0.12):
            part((ex, 0.94, 0.26), (0.08, 0.20, 0.10), coat_d, par=self.neck_pivot, rot=(-8, 0, 0))
            part((ex, 1.03, 0.248), (0.056, 0.07, 0.064), mane, par=self.neck_pivot, rot=(-8, 0, 0))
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
            part((0.0, -0.82, 0.01), (0.18, 0.16, 0.21), hoof, par=piv)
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

        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.14, 0.016), color=color.rgba32(14, 16, 22, 215), enabled=False),
            6,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.132, 0.010), color=color.rgb32(220, 68, 56), enabled=False),
            7,
        )
        self.label_text = _plate_layer(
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
        """Animate the Horse for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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

        proj = _world_to_plate(Vec3(m.x, m.y + 2.38, m.z))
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


class ChapelGuardianVisual(_PartBuilder):
    """Towering gray/dark-gray winged stone gargoyle wielding a massive double-bit Great Axe."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Chapel Guardian rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        part = self._part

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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(226, 230, 238), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Chapel Guardian for this frame: walk cycle, attack swing, hit flash, enrage tint, health bar, nameplate."""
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 2.52, m.z))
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


class YetiVisual(_PartBuilder):
    """Towering woolly snow-white & frost-slate Alpine brute (~gargoyle size, unarmed pure melee)."""

    PLATE_Y: float = 2.55
    BODY_SCALE: float = 1.0
    SHADOW_SCALE: float = 1.38

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Yeti rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, scale=self.BODY_SCALE)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.7 + monster.home_z * 2.1) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        part = self._part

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
        part((0.0, -0.72, 0.06), (0.37, 0.24, 0.44), fur_shadow, par=self.leg_l)
        part((0.0, -0.78, 0.29), (0.28, 0.08, 0.08), claw_dark, par=self.leg_l)

        self.leg_r = Entity(parent=self.body_pivot, position=(0.26, 0.86, 0.0))
        part((0.0, -0.32, 0.0), (0.34, 0.64, 0.36), fur_mid, par=self.leg_r)
        part((0.0, -0.72, 0.06), (0.37, 0.24, 0.44), fur_shadow, par=self.leg_r)
        part((0.0, -0.78, 0.29), (0.28, 0.08, 0.08), claw_dark, par=self.leg_r)

        # Massive barrel torso & layered woolly shoulder hump
        part((0.0, 1.02, 0.0), (0.78, 0.38, 0.50), fur_shadow)
        part((0.0, 1.44, 0.04), (1.04, 0.64, 0.62), fur_mid)
        part((0.0, 1.72, 0.02), (1.14, 0.34, 0.69), fur_bright)
        part((0.0, 1.50, 0.33), (0.68, 0.42, 0.14), skin_slate)  # dark frost-weathered chest patch

        # Fierce shaggy head tucked into broad hunched shoulders
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.84, 0.16))
        part((0.0, 0.18, 0.0), (0.54, 0.48, 0.50), fur_bright, par=self.head_pivot)
        part((0.0, 0.39, -0.025), (0.48, 0.16, 0.48), fur_mid, par=self.head_pivot)
        part((0.0, 0.14, 0.245), (0.38, 0.28, 0.12), skin_slate, par=self.head_pivot)
        part((0.0, 0.28, 0.27), (0.44, 0.10, 0.14), fur_bright, par=self.head_pivot)  # heavy shaggy brow
        part((-0.11, 0.20, 0.315), (0.08, 0.06, 0.04), eye_ice, par=self.head_pivot, emissive=True)
        part((0.11, 0.20, 0.315), (0.08, 0.06, 0.04), eye_ice, par=self.head_pivot, emissive=True)
        part((-0.09, 0.03, 0.31), (0.05, 0.10, 0.05), fang_ivory, par=self.head_pivot)
        part((0.09, 0.03, 0.31), (0.05, 0.10, 0.05), fang_ivory, par=self.head_pivot)

        # Massive ape-like woolly arms with heavy slate fists & claws
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.64, 1.66, 0.04))
        part((0.0, -0.34, 0.0), (0.32, 0.68, 0.34), fur_bright, par=self.arm_l)
        part((0.0, -0.82, 0.04), (0.34, 0.42, 0.36), fur_mid, par=self.arm_l)
        part((0.0, -1.04, 0.08), (0.30, 0.20, 0.34), skin_slate, par=self.arm_l)
        part((0.0, -1.14, 0.22), (0.24, 0.08, 0.10), claw_dark, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.64, 1.66, 0.04))
        part((0.0, -0.34, 0.0), (0.32, 0.68, 0.34), fur_bright, par=self.arm_r)
        part((0.0, -0.82, 0.04), (0.34, 0.42, 0.36), fur_mid, par=self.arm_r)
        part((0.0, -1.04, 0.08), (0.30, 0.20, 0.34), skin_slate, par=self.arm_r)
        part((0.0, -1.14, 0.22), (0.24, 0.08, 0.10), claw_dark, par=self.arm_r)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(self.SHADOW_SCALE, 0.03, self.SHADOW_SCALE),
            color=color.rgba32(12, 16, 26, 118),
            shader=unlit_shader,
            unlit=True,
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.152, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(218, 240, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Yeti for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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
            proj = _world_to_plate(Vec3(m.x, m.y + self.PLATE_Y, m.z))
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


class YetiPatriarchVisual(YetiVisual):
    """World-boss Yeti Patriarch: a ~1.32x glacier-crowned elder Yeti with permafrost-blue hide, curved ram horns,
    jagged glacial ice spires along its shoulders and spine, a glowing frost-heart chest crest, frost-iron belt and
    shackled gauntlets. Reuses YetiVisual's animation/tint loop; only palette, scale and glacial extras differ.
    """

    PLATE_Y: float = 3.35
    BODY_SCALE: float = 1.32
    SHADOW_SCALE: float = 1.82

    _RECOLOR: dict[tuple[int, int, int], tuple[int, int, int]] = {
        (238, 244, 250): (214, 234, 248),  # bright fur -> glacial white-blue
        (206, 218, 232): (156, 188, 218),  # mid fur -> frosted sapphire
        (164, 180, 198): (102, 134, 172),  # shadow fur -> deep glacier blue
        (82, 98, 118): (48, 66, 94),       # slate hide -> permafrost navy
        (52, 62, 78): (28, 38, 56),        # claws -> obsidian ice
    }

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Yeti Patriarch rig under `world_root`, with its ground shadow."""
        super().__init__(monster, world_root, ui_root)
        recolored: list[tuple[Entity, tuple[int, int, int]]] = []
        for ent, rgb in self._parts:
            new_rgb = self._RECOLOR.get(rgb, rgb)
            ent.color = color.rgb32(*new_rgb)
            recolored.append((ent, new_rgb))
        self._parts = recolored

        ice_core = (76, 166, 224)
        ice_bright = (182, 232, 255)
        ice_glow = (108, 238, 255)
        horn_ice = (224, 232, 240)
        horn_tip = (138, 172, 206)
        frost_iron = (56, 68, 86)

        def part(pos, sc, rgb, par, rot=(0, 0, 0), emissive: bool = False) -> Entity:
            e = Entity(
                parent=par,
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

        bp = self.body_pivot
        hp = self.head_pivot

        # Head: sweeping curved glacial ram horns, crown frost crest & extra outer tusks
        for sx in (-1, 1):
            part((sx * 0.31, 0.34, 0.02), (0.11, 0.28, 0.11), horn_ice, hp, rot=(0, 0, -sx * 28))
            part((sx * 0.46, 0.48, 0.08), (0.09, 0.24, 0.09), horn_tip, hp, rot=(14, 0, -sx * 56))
            part((sx * 0.15, -0.01, 0.35), (0.055, 0.16, 0.055), horn_ice, hp, rot=(8, 0, -sx * 10))
        part((0.0, 0.52, -0.02), (0.18, 0.16, 0.22), ice_bright, hp)

        # Jagged glacial ice spires crowning both shoulders and running down the spine
        for sx in (-1, 1):
            part((sx * 0.48, 2.02, -0.04), (0.14, 0.46, 0.14), ice_core, bp, rot=(0, 0, -sx * 24))
            part((sx * 0.38, 1.96, 0.12), (0.11, 0.32, 0.11), ice_glow, bp, rot=(16, 0, -sx * 12), emissive=True)
            part((sx * 0.40, 1.94, -0.20), (0.10, 0.30, 0.10), ice_bright, bp, rot=(-18, 0, -sx * 16))
        part((0.0, 1.76, -0.39), (0.14, 0.38, 0.14), ice_glow, bp, rot=(-28, 0, 0), emissive=True)
        part((0.0, 1.46, -0.36), (0.12, 0.30, 0.12), ice_core, bp, rot=(-36, 0, 0))
        part((0.0, 1.18, -0.32), (0.10, 0.24, 0.10), ice_bright, bp, rot=(-42, 0, 0))

        # Glacial chest crest & frost-iron waist belt (all cleanly proud of torso faces)
        part((0.0, 1.50, 0.42), (0.36, 0.24, 0.08), frost_iron, bp)
        part((0.0, 1.50, 0.48), (0.16, 0.16, 0.08), ice_glow, bp, emissive=True)
        for sx in (-1, 1):
            part((sx * 0.28, 1.48, 0.44), (0.08, 0.22, 0.07), horn_ice, bp, rot=(0, 0, sx * 22))
        part((0.0, 1.00, 0.0), (0.86, 0.16, 0.58), frost_iron, bp)
        part((0.0, 1.00, 0.31), (0.22, 0.20, 0.08), ice_bright, bp)
        for sx in (-1, 1):
            part((sx * 0.45, 1.00, 0.0), (0.06, 0.20, 0.22), ice_core, bp)

        # Ice-bound forearm shackles, protruding ice blades & knuckle spikes on both arms
        for arm, sx in ((self.arm_l, -1), (self.arm_r, 1)):
            part((0.0, -0.80, 0.04), (0.42, 0.18, 0.44), frost_iron, arm)
            part((sx * 0.26, -0.78, 0.04), (0.09, 0.28, 0.09), ice_glow, arm, rot=(0, 0, -sx * 42), emissive=True)
            part((0.0, -0.80, 0.28), (0.12, 0.10, 0.06), ice_bright, arm)
            for kx in (-1, 1):
                part((kx * 0.10, -1.04, 0.28), (0.06, 0.08, 0.10), horn_ice, arm)


class SnowWolfVisual(_PartBuilder):
    """Sleek snow-white & silver-gray quadruped Alpine Snow Wolf with pointed ears & bushy tail."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Snow Wolf rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.3 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""

        part = self._part

        fur_white = (234, 240, 248)
        fur_silver = (188, 198, 212)
        fur_slate = (132, 144, 162)
        nose_dark = (32, 34, 42)
        eye_amber = (252, 196, 56)

        # Four agile wolf legs
        self.leg_fl = Entity(parent=self.body_pivot, position=(-0.175, 0.44, 0.34))
        part((0.0, -0.22, 0.0), (0.115, 0.44, 0.125), fur_white, par=self.leg_fl)
        part((0.0, -0.42, 0.03), (0.135, 0.08, 0.17), fur_silver, par=self.leg_fl)

        self.leg_fr = Entity(parent=self.body_pivot, position=(0.175, 0.44, 0.34))
        part((0.0, -0.22, 0.0), (0.115, 0.44, 0.125), fur_white, par=self.leg_fr)
        part((0.0, -0.42, 0.03), (0.135, 0.08, 0.17), fur_silver, par=self.leg_fr)

        self.leg_bl = Entity(parent=self.body_pivot, position=(-0.175, 0.44, -0.36))
        part((0.0, -0.22, 0.0), (0.115, 0.44, 0.125), fur_white, par=self.leg_bl)
        part((0.0, -0.42, 0.03), (0.135, 0.08, 0.17), fur_silver, par=self.leg_bl)

        self.leg_br = Entity(parent=self.body_pivot, position=(0.175, 0.44, -0.36))
        part((0.0, -0.22, 0.0), (0.115, 0.44, 0.125), fur_white, par=self.leg_br)
        part((0.0, -0.42, 0.03), (0.135, 0.08, 0.17), fur_silver, par=self.leg_br)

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
        part((0.0, 0.035, 0.49), (0.09, 0.075, 0.06), nose_dark, par=self.head_pivot)
        part((-0.11, 0.24, 0.04), (0.09, 0.16, 0.08), fur_slate, par=self.head_pivot, rot=(0, 0, 8))
        part((0.11, 0.24, 0.04), (0.09, 0.16, 0.08), fur_slate, par=self.head_pivot, rot=(0, 0, -8))
        eye_l = part((-0.09, 0.09, 0.27), (0.055, 0.045, 0.04), eye_amber, par=self.head_pivot, emissive=True)
        eye_r = part((0.09, 0.09, 0.27), (0.055, 0.045, 0.04), eye_amber, par=self.head_pivot, emissive=True)
        self._eyes = (eye_l, eye_r)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(0.86, 0.03, 1.18),
            color=color.rgba32(12, 16, 26, 102),
            shader=unlit_shader,
            unlit=True,
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.013), color=color.rgba32(14, 16, 24, 210), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.120, 0.009), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.54, color=color.rgb32(236, 242, 250), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Snow Wolf for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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
            proj = _world_to_plate(Vec3(m.x, m.y + 1.38, m.z))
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


class WyrdHoundVisual(SnowWolfVisual):
    """Gaunt ash-pelted Cinderstead Wyrd-Hound with glowing green eyes and jagged Wyrdstone dorsal spines."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        super().__init__(monster, world_root, ui_root)
        # Recolor snow-white/silver/slate wolf fur to charred ash-grey & soot tones
        recolor_map = {
            (234, 240, 248): (92, 96, 94),    # ash-grey pelt
            (188, 198, 212): (68, 72, 70),    # soot ruff & paws
            (132, 144, 162): (46, 50, 48),    # charred dorsal stripe & ears
            (32, 34, 42): (24, 26, 26),       # dark snout tip
        }
        new_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        for ent, rgb in self._parts:
            new_rgb = recolor_map.get(rgb, rgb)
            ent.color = color.rgb32(*new_rgb)
            new_parts.append((ent, new_rgb))
        self._parts = new_parts

        # Swap amber eyes to sickly viridian-green directly on the existing eye entities (zero Z-fighting)
        wyrd_bright = (142, 255, 102)
        wyrd_core = (86, 226, 78)
        for eye_ent in self._eyes:
            eye_ent.color = color.rgb32(*wyrd_bright)

        # Three jagged glowing Wyrdstone crystal spines erupting cleanly above the dorsal ridge
        for sp_z, sp_y, sp_h, sp_rot in (
            (0.16, 0.90, 0.26, (-14, 12, 8)),
            (-0.06, 0.92, 0.30, (-18, -10, -6)),
            (-0.26, 0.87, 0.22, (-22, 14, 10)),
        ):
            Entity(
                parent=self.body_pivot,
                model="cube",
                position=(0.0, sp_y, sp_z),
                scale=(0.085, sp_h, 0.085),
                rotation=sp_rot,
                color=color.rgb32(*wyrd_core),
                shader=unlit_shader,
                unlit=True,
            )
