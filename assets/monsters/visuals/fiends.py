"""Fiend & Astral family 3D monster rigs (imps, seers, tesseracts, machine elves)."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate
from assets.monsters.visuals._common import _PartBuilder


class BrimstoneImpVisual(_PartBuilder):
    """Tiny vivid-crimson Fiend with curled dark horns, bat wings, forked tail, and glowing yellow eyes."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Brimstone Imp rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.1 + monster.home_z * 1.7) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        part = self._part

        skin_red = (218, 36, 40)
        skin_dark = (152, 20, 26)
        skin_bright = (242, 62, 54)
        horn_black = (34, 26, 32)
        wing_mem = (118, 18, 28)
        eye_yellow = (255, 224, 62)

        # Tiny scampering digitigrade legs with charcoal hooves
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.11, 0.30, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.11, 0.30, 0.0))
        part((0.0, -0.12, 0.0), (0.105, 0.22, 0.115), skin_dark, par=self.leg_l)
        part((0.0, -0.26, 0.03), (0.13, 0.08, 0.16), horn_black, par=self.leg_l)
        part((0.0, -0.12, 0.0), (0.105, 0.22, 0.115), skin_dark, par=self.leg_r)
        part((0.0, -0.26, 0.03), (0.13, 0.08, 0.16), horn_black, par=self.leg_r)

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
        part((0.0, -0.13, 0.04), (0.096, 0.24, 0.104), skin_red, par=self.arm_l)
        part((0.0, -0.275, 0.065), (0.078, 0.08, 0.088), horn_black, par=self.arm_l)
        part((0.0, -0.13, 0.04), (0.096, 0.24, 0.104), skin_red, par=self.arm_r)
        part((0.0, -0.275, 0.065), (0.078, 0.08, 0.088), horn_black, par=self.arm_r)

        # Pair of angled bat-like wings on back
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.10, 0.56, -0.12))
        self.wing_r = Entity(parent=self.body_pivot, position=(0.10, 0.56, -0.12))
        part((-0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_l, rot=(0, 24, 18))
        part((-0.18, 0.18, -0.08), (0.28, 0.04, 0.082), horn_black, par=self.wing_l, rot=(0, 24, 24))
        part((0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_r, rot=(0, -24, -18))
        part((0.18, 0.18, -0.08), (0.28, 0.04, 0.082), horn_black, par=self.wing_r, rot=(0, -24, -24))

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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.132, 0.014), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(255, 198, 186), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Brimstone Imp for this frame: attack swing, hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 1.42, m.z)) if show_ui else None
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


class CobaltDemonVisual(_PartBuilder):
    """Pudgy, slightly taller cobalt-and-black Fiend: round belly, tiny black wings, heavy horns, yellow eyes."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Cobalt Demon rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.3) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 2
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        part = self._part

        skin_cobalt = (30, 82, 212)
        skin_deep = (16, 44, 138)
        skin_bright = (72, 134, 242)
        black = (16, 16, 24)
        wing_black = (20, 20, 30)
        wing_bone = (44, 46, 68)
        eye_yellow = (255, 226, 60)
        rune_blue = (120, 200, 255)
        fang_bone = (236, 230, 206)

        # Short, stout legs with black hooves
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.34, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.34, 0.0))
        for leg in (self.leg_l, self.leg_r):
            part((0.0, -0.14, 0.0), (0.17, 0.26, 0.18), skin_deep, par=leg)
            part((0.0, -0.29, 0.025), (0.20, 0.09, 0.26), black, par=leg)

        # Big round belly torso with a paler belly plate and a glowing reflective sigil
        part((0.0, 0.64, 0.0), (0.52, 0.50, 0.42), skin_cobalt, rot=(6, 0, 0))
        part((0.0, 0.58, 0.24), (0.34, 0.34, 0.06), skin_bright, rot=(6, 0, 0))
        self.sigil = part((0.0, 0.58, 0.292), (0.10, 0.10, 0.03), rune_blue, rot=(6, 0, 45), emissive=True)
        # Heavy shoulder hump behind the head
        part((0.0, 0.90, -0.04), (0.40, 0.16, 0.30), skin_deep)

        # Broad, flat, snoutless head: heavy black brow, deep-set slanted yellow eyes, a wide fanged maw,
        # finned cheek frills and ram-like horns that sweep out and down (nothing like the imp's pointed face)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.92, 0.04))
        part((0.0, 0.12, 0.0), (0.46, 0.26, 0.30), skin_cobalt, par=self.head_pivot)
        part((0.0, 0.23, 0.165), (0.50, 0.06, 0.10), black, par=self.head_pivot)
        part((-0.09, 0.15, 0.165), (0.10, 0.04, 0.03), eye_yellow, par=self.head_pivot, rot=(0, 0, -16), emissive=True)
        part((0.09, 0.15, 0.165), (0.10, 0.04, 0.03), eye_yellow, par=self.head_pivot, rot=(0, 0, 16), emissive=True)
        self.maw = part((0.0, 0.035, 0.16), (0.38, 0.075, 0.04), black, par=self.head_pivot)
        for fx in (-0.12, -0.04, 0.04, 0.12):
            part((fx, 0.045, 0.195), (0.035, 0.06, 0.03), fang_bone, par=self.head_pivot)
        part((-0.17, 0.085, 0.195), (0.04, 0.10, 0.03), fang_bone, par=self.head_pivot, rot=(0, 0, -8))
        part((0.17, 0.085, 0.195), (0.04, 0.10, 0.03), fang_bone, par=self.head_pivot, rot=(0, 0, 8))
        part((-0.27, 0.12, 0.0), (0.06, 0.20, 0.22), skin_bright, par=self.head_pivot, rot=(0, 0, 10))
        part((0.27, 0.12, 0.0), (0.06, 0.20, 0.22), skin_bright, par=self.head_pivot, rot=(0, 0, -10))
        part((-0.20, 0.25, -0.02), (0.13, 0.10, 0.12), black, par=self.head_pivot, rot=(0, 0, 35))
        part((-0.31, 0.21, 0.0), (0.14, 0.08, 0.09), black, par=self.head_pivot, rot=(0, 0, 70))
        part((-0.37, 0.12, 0.02), (0.10, 0.06, 0.07), black, par=self.head_pivot, rot=(0, 0, 105))
        part((0.20, 0.25, -0.02), (0.13, 0.10, 0.12), black, par=self.head_pivot, rot=(0, 0, -35))
        part((0.31, 0.21, 0.0), (0.14, 0.08, 0.09), black, par=self.head_pivot, rot=(0, 0, -70))
        part((0.37, 0.12, 0.02), (0.10, 0.06, 0.07), black, par=self.head_pivot, rot=(0, 0, -105))

        # Thick stubby arms ending in black knuckle-claws (pivots clear of the 0.26 torso half-width)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.36, 0.80, 0.04))
        self.arm_r = Entity(parent=self.body_pivot, position=(0.36, 0.80, 0.04))
        for arm in (self.arm_l, self.arm_r):
            part((0.0, -0.15, 0.04), (0.15, 0.28, 0.15), skin_cobalt, par=arm)
            part((0.0, -0.32, 0.06), (0.13, 0.10, 0.14), black, par=arm)

        # Small black wings: undersized for his bulk, barely able to lift him
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.12, 0.76, -0.22))
        self.wing_r = Entity(parent=self.body_pivot, position=(0.12, 0.76, -0.22))
        part((-0.14, 0.04, -0.08), (0.24, 0.16, 0.04), wing_black, par=self.wing_l, rot=(0, 24, 18))
        part((-0.15, 0.13, -0.08), (0.24, 0.04, 0.06), wing_bone, par=self.wing_l, rot=(0, 24, 24))
        part((0.14, 0.04, -0.08), (0.24, 0.16, 0.04), wing_black, par=self.wing_r, rot=(0, -24, -18))
        part((0.15, 0.13, -0.08), (0.24, 0.04, 0.06), wing_bone, par=self.wing_r, rot=(0, -24, -24))

        # Short thick tail with a black spade tip
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.46, -0.20))
        part((0.0, -0.02, -0.12), (0.10, 0.10, 0.24), skin_deep, par=self.tail_pivot, rot=(-14, 0, 0))
        part((0.0, 0.04, -0.28), (0.14, 0.04, 0.14), black, par=self.tail_pivot, rot=(22, 45, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(8, 10, 22, 130),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.150, 0.014), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.144, 0.010), color=color.rgb32(70, 130, 240), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(176, 208, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Cobalt Demon for this frame: attack swing, hit flash, health bar, nameplate."""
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
            self.body_pivot.y = -0.08 * fall
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        speed = math.hypot(m.vx, m.vz)
        effort = 1.0 + 0.35 * min(1.0, speed / 1.6)  # wings labour harder while pushing forward

        # Strained, low hover: each heavy wing beat (fast down-stroke, slow recovery) heaves the body up,
        # then it sags back toward the floor before the next beat.
        p = time_s * 4.2 * effort + self._phase
        stroke = math.sin(p) + 0.38 * math.sin(2.0 * p)
        lift = max(0.0, math.sin(p - 0.55))
        self.body_pivot.y = 0.62 + 0.20 * lift - 0.04 * (1.0 - lift)
        self.body_pivot.rotation_x = -5.0 - 5.0 * lift  # nose tips up on the downbeat
        self.body_pivot.rotation_z = math.sin(p * 0.5) * 3.0
        self.wing_l.rotation_z = stroke * 38.0
        self.wing_r.rotation_z = -stroke * 38.0
        self.wing_l.rotation_y = math.sin(p - 0.8) * 10.0
        self.wing_r.rotation_y = -math.sin(p - 0.8) * 10.0

        # Legs dangle limply and swing with the heave; tail drags and sways
        self.leg_l.rotation_x = 14.0 + lift * 12.0
        self.leg_r.rotation_x = 14.0 + lift * 9.0
        self.tail_pivot.rotation_y = math.sin(time_s * 2.6 + self._phase) * 14.0
        self.tail_pivot.rotation_x = 12.0 - lift * 10.0
        # Head bobs with exertion and the maw gapes on each downbeat
        self.head_pivot.rotation_y = math.sin(time_s * 1.7 + self._phase) * 7.0
        self.head_pivot.rotation_x = 6.0 + lift * 8.0
        self.maw.scale_y = 0.075 + 0.045 * lift
        pulse = 1.0 + 0.18 * math.sin(time_s * 3.0 + self._phase)
        self.sigil.scale = (0.10 * pulse, 0.10 * pulse, 0.03)

        if m.attack_swing_timer > 0.0:
            self.arm_l.rotation_x = -80.0
            self.arm_r.rotation_x = -80.0
        else:
            self.arm_l.rotation_x = -10.0 + lift * 14.0
            self.arm_r.rotation_x = -10.0 + lift * 14.0

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(210, 232, 255) if flashing else color.rgb32(*rgb)

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.05, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.144 * ratio
            self.hp_fill.position = (ux - 0.072 * (1.0 - ratio), uy, 0.0)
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


class SootImpVisual(_PartBuilder):
    """Tiny jet-black Fiend with glowing cyan eyes, bat wings, curled horns, and a twitching forked tail."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Soot Imp rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.5 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._last_eye_count: int = 3
        self._iris_ents: list[tuple[Entity, Entity]] = []
        self._last_label: str = ""

        part = self._part

        skin_black = (26, 24, 32)
        skin_deep = (16, 14, 20)
        skin_ash = (48, 44, 58)
        horn_slate = (62, 58, 74)
        wing_mem = (38, 32, 48)
        eye_cyan = (72, 238, 255)

        # Tiny nimble legs & hooves
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.11, 0.30, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.11, 0.30, 0.0))
        part((0.0, -0.12, 0.0), (0.105, 0.22, 0.115), skin_deep, par=self.leg_l)
        part((0.0, -0.26, 0.03), (0.13, 0.08, 0.16), horn_slate, par=self.leg_l)
        part((0.0, -0.12, 0.0), (0.105, 0.22, 0.115), skin_deep, par=self.leg_r)
        part((0.0, -0.26, 0.03), (0.13, 0.08, 0.16), horn_slate, par=self.leg_r)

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
        part((0.0, -0.13, 0.04), (0.096, 0.24, 0.104), skin_black, par=self.arm_l)
        part((0.0, -0.275, 0.065), (0.078, 0.08, 0.088), horn_slate, par=self.arm_l)
        part((0.0, -0.13, 0.04), (0.096, 0.24, 0.104), skin_black, par=self.arm_r)
        part((0.0, -0.275, 0.065), (0.078, 0.08, 0.088), horn_slate, par=self.arm_r)

        # Pair of angled bat wings
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.10, 0.56, -0.12))
        self.wing_r = Entity(parent=self.body_pivot, position=(0.10, 0.56, -0.12))
        part((-0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_l, rot=(0, 24, 18))
        part((-0.18, 0.18, -0.08), (0.28, 0.04, 0.082), horn_slate, par=self.wing_l, rot=(0, 24, 24))
        part((0.16, 0.08, -0.08), (0.30, 0.20, 0.04), wing_mem, par=self.wing_r, rot=(0, -24, -18))
        part((0.18, 0.18, -0.08), (0.28, 0.04, 0.082), horn_slate, par=self.wing_r, rot=(0, -24, -24))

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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.132, 0.014), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(204, 236, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Soot Imp for this frame: attack swing, hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 1.42, m.z)) if show_ui else None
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
        """Build the Seer rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.142, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(255, 238, 178), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Seer for this frame: attack swing, hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.35, m.z)) if show_ui else None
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
        """Build the Overseer rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.011), color=color.rgb32(214, 58, 52), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(198, 242, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Overseer for this frame: hit flash, health bar, nameplate."""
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

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.25, m.z)) if show_ui else None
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


class TesseractVisual:
    """Floating 4D hypercube anomaly: nested counter-rotating geometric wireframe cube frame,
    translucent glowing starlight core, and blinking retro red/green/amber/cyan LED nodes.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Tesseract rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(198, 232, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Tesseract for this frame: hit flash, health bar, nameplate."""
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 2.45 + bob, m.z))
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


class EchoShadeVisual:
    """Uncanny space-doppelganger humanoid silhouette: void-black body, silver-violet starlight rim,
    eyeless mirror-mask with a fractured reflection slit, and an eerie out-of-phase trailing afterimage.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Echo Shade rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.132, 0.013), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.126, 0.009), color=color.rgb32(188, 126, 255), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(224, 216, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Echo Shade for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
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
            proj = _world_to_plate(Vec3(m.x, m.y + 2.15, m.z))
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
        """Build the Arch Tesseract rig under `world_root`, with its ground shadow, health bar, nameplate."""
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

        # Outer colossal hypercube wireframe (12 obsidian-gold edges + 8 non-overlapping vertex nodes)
        s_o = 0.78
        t_o = 0.10
        span_o = s_o * 2.0 - t_o - 0.016
        node_o = t_o + 0.020
        for a in (-s_o, s_o):
            for b in (-s_o, s_o):
                edge(self.outer_frame, (0.0, a, b), (span_o, t_o, t_o), obs)
                edge(self.outer_frame, (a, 0.0, b), (t_o, span_o, t_o), gold, emissive=True)
                edge(self.outer_frame, (a, b, 0.0), (t_o, t_o, span_o), obs)
                for c in (-s_o, s_o):
                    edge(self.outer_frame, (a, b, c), (node_o, node_o, node_o), gold, emissive=True)

        # Inner counter-rotating radiant violet-gold hypercube (12 glowing edges + 8 vertex nodes)
        s_i = 0.44
        t_i = 0.07
        span_i = s_i * 2.0 - t_i - 0.014
        node_i = t_i + 0.018
        for a in (-s_i, s_i):
            for b in (-s_i, s_i):
                edge(self.inner_frame, (0.0, a, b), (span_i, t_i, t_i), violet, emissive=True)
                edge(self.inner_frame, (a, 0.0, b), (t_i, span_i, t_i), gold, emissive=True)
                edge(self.inner_frame, (a, b, 0.0), (t_i, t_i, span_i), violet, emissive=True)
                for c in (-s_i, s_i):
                    edge(self.inner_frame, (a, b, c), (node_i, node_i, node_i), gold, emissive=True)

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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.168, 0.016), color=color.rgba32(14, 16, 24, 225), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.162, 0.011), color=color.rgb32(248, 198, 66), enabled=False), 9)
        self.label_text = _plate_layer(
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
            proj = _world_to_plate(Vec3(m.x, m.y + 3.15, m.z))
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


class SconceCrawlerVisual:
    """Ambush candle mimic: sits flush on flagstones as an innocent 3-candle votive dish until
    awakened, then unfolds 6 spindly blackened-iron spider legs and scuttles rapidly into melee."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Sconce Crawler rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
            part((cx, 0.098, cz), (0.09, 0.046, 0.09), brass_mid)
            cpiv = Entity(parent=self.body_pivot, position=(cx, 0.105, cz), rotation=(rx, idx * 35.0, rz))
            cw = 0.050
            part((0.0, ch * 0.5, 0.0), (cw, ch, cw), wax_col, par=cpiv)
            part((0.0, ch - 0.068, 0.0), (cw * 1.52, 0.026, cw * 1.52), wax_drip, par=cpiv)
            part((cw * 0.48, ch * 0.58, 0.0), (cw * 0.42, ch * 0.32, cw * 0.42), wax_drip, par=cpiv)
            part((0.0, ch + 0.020, 0.0), (0.010, 0.040, 0.010), wick_col, par=cpiv)
            part((0.0, ch - 0.022, 0.0), (cw * 1.26, 0.032, cw * 1.26), (248, 204, 112), par=cpiv, emissive=True)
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.014), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.009), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(255, 206, 118), enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Sconce Crawler for this frame: attack swing, hit flash, health bar, nameplate."""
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 1.15 + 0.34 * unfold, m.z))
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


class MachineElfVisual:
    """Diminutive (~half Goblin height, ~0.58u tall) self-transforming geometric Fiend composed
    of multiple independently spinning polyhedral parts (halo motes, faceted head, axial ear-prisms,
    counter-rotating torso gimbal & hyper-core, satellite hand gyros, and lower prism ring).
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Machine Elf rig under `world_root`, with its ground shadow, health bar, nameplate."""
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.116, 0.013), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.110, 0.008), color=color.rgb32(236, 72, 188), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.54, color=color.rgb32(226, 246, 255), use_tags=False, enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Machine Elf for this frame: hit flash, health bar, nameplate."""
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 0.88, m.z))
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
