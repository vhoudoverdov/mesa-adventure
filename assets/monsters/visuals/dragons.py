"""Dragon rigs for the Far Shore."""
from __future__ import annotations

import math

from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.monsters import Monster
from assets.monsters.visuals._common import _PartBuilder, _plate_layer, _set_enabled, _world_to_plate

_SCALE_DARK = (34, 86, 46)
_SCALE_MID = (52, 122, 58)
_SCALE_LIGHT = (84, 150, 66)
_BELLY = (196, 190, 112)
_MEMBRANE = (122, 148, 72)
_HORN = (214, 204, 172)
_CLAW = (40, 36, 30)
_EYE = (255, 176, 40)
_MAW = (255, 126, 32)


class GreenDragonVisual(_PartBuilder):
    """A four-legged, winged green dragon several times the explorer's height."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the rig under `world_root`, with its ground shadow, health bar and nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing = False
        self._last_label = ""
        self._build_body()
        self._build_neck_and_head()
        self._build_tail()
        self.wing_l = self._build_wing(-1.0)
        self.wing_r = self._build_wing(1.0)
        self.legs = [self._build_leg(sx, z) for z in (1.05, -0.95) for sx in (-1.0, 1.0)]
        self.shadow = Entity(
            parent=world_root, model="cube", scale=(3.6, 0.03, 4.8), color=color.rgba32(12, 14, 22, 110),
            shader=unlit_shader, unlit=True,
        )
        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.22, 0.017), color=color.rgba32(14, 16, 24, 210), enabled=False), 6
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.21, 0.011), color=color.rgb32(242, 76, 64), enabled=False), 7
        )
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.66, color=color.rgb32(255, 196, 178), use_tags=False,
                 enabled=False),
            8,
        )

    def _build_body(self) -> None:
        p = self._part
        p((0.0, 1.60, 0.10), (1.70, 1.25, 2.60), _SCALE_MID)
        p((0.0, 1.78, 0.90), (1.82, 1.34, 1.02), _SCALE_DARK)  # shoulders
        p((0.0, 0.98, 0.20), (1.24, 0.30, 2.34), _BELLY)
        p((0.0, 1.64, -1.42), (1.28, 1.00, 0.80), _SCALE_DARK)  # hips
        for i, z in enumerate((0.95, 0.30, -0.35, -1.00)):
            p((0.0, 2.50 - 0.07 * i, z), (0.18, 0.40, 0.34), _HORN, rot=(-24, 0, 0))

    def _build_neck_and_head(self) -> None:
        p = self._part
        self.neck = Entity(parent=self.body_pivot, position=(0.0, 1.95, 1.35))
        p((0.0, 0.28, 0.25), (0.80, 0.80, 0.90), _SCALE_MID, par=self.neck, rot=(-38, 0, 0))
        p((0.0, 0.84, 0.64), (0.66, 0.76, 0.66), _SCALE_DARK, par=self.neck, rot=(-24, 0, 0))
        p((0.0, 1.34, 0.86), (0.56, 0.62, 0.52), _SCALE_MID, par=self.neck)
        self.head = Entity(parent=self.neck, position=(0.0, 1.62, 1.02))
        p((0.0, 0.10, 0.22), (0.84, 0.60, 0.86), _SCALE_LIGHT, par=self.head)
        p((0.0, 0.04, 0.92), (0.54, 0.34, 0.66), _SCALE_MID, par=self.head)  # snout
        for sx in (-1.0, 1.0):
            p((sx * 0.29, 0.52, -0.16), (0.14, 0.16, 0.78), _HORN, par=self.head, rot=(24, sx * 14, 0))
            p((sx * 0.44, 0.22, 0.46), (0.05, 0.13, 0.19), _EYE, par=self.head, emissive=True)
            p((sx * 0.15, 0.23, 1.18), (0.09, 0.08, 0.11), _CLAW, par=self.head)  # nostrils
        self.jaw = Entity(parent=self.head, position=(0.0, -0.20, 0.20))
        p((0.0, -0.08, 0.50), (0.46, 0.17, 1.00), _BELLY, par=self.jaw)
        self.maw = self._part((0.0, 0.07, 0.62), (0.30, 0.12, 0.60), _MAW, par=self.jaw, emissive=True)
        self.maw.enabled = False

    def _build_tail(self) -> None:
        self.tail: list[Entity] = []
        parent, pos = self.body_pivot, (0.0, 1.60, -1.70)
        for i, (w, length) in enumerate(((0.92, 1.05), (0.66, 1.00), (0.44, 0.95), (0.26, 0.90))):
            joint = Entity(parent=parent, position=pos)
            self._part((0.0, 0.0, -length * 0.5), (w, w * 0.82, length + 0.08), _SCALE_MID if i % 2 else _SCALE_DARK, par=joint)
            if i:
                self._part((0.0, w * 0.52, -length * 0.5), (0.12, 0.24, 0.30), _HORN, par=joint, rot=(-24, 0, 0))
            self.tail.append(joint)
            parent, pos = joint, (0.0, -0.20, -length)
        self._part((0.0, 0.0, -1.02), (0.70, 0.10, 0.46), _HORN, par=self.tail[-1])  # tail blade

    def _build_wing(self, side: float) -> Entity:
        """Half-raised wing: an upper arm, a long finger bone and two sheets of membrane."""
        wing = Entity(parent=self.body_pivot, position=(side * 0.86, 2.20, 0.55))
        p = self._part
        p((side * 0.72, 0.42, 0.10), (1.60, 0.18, 0.22), _SCALE_DARK, par=wing, rot=(0, 0, -side * 30))
        p((side * 2.10, 0.66, -0.20), (1.70, 0.13, 0.16), _SCALE_DARK, par=wing, rot=(0, side * 22, side * 8))
        p((side * 0.78, 0.30, -0.56), (1.56, 0.07, 1.20), _MEMBRANE, par=wing, rot=(0, 0, -side * 30))
        p((side * 2.04, 0.62, -0.90), (1.52, 0.05, 1.22), _MEMBRANE, par=wing, rot=(0, side * 12, side * 8))
        p((side * 2.94, 0.79, -0.62), (0.10, 0.10, 0.30), _CLAW, par=wing)
        return wing

    def _build_leg(self, side: float, z: float) -> Entity:
        leg = Entity(parent=self.body_pivot, position=(side * 0.98, 1.34, z))
        p = self._part
        p((0.0, -0.28, 0.0), (0.54, 0.86, 0.66), _SCALE_DARK, par=leg)
        p((side * 0.02, -0.92, 0.10), (0.38, 0.68, 0.40), _SCALE_MID, par=leg)
        p((side * 0.02, -1.24, 0.28), (0.52, 0.20, 0.72), _SCALE_DARK, par=leg)
        for tx in (-0.17, 0.0, 0.17):
            p((side * 0.02 + tx, -1.27, 0.70), (0.09, 0.11, 0.20), _CLAW, par=leg)
        return leg

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def _hide_plate(self) -> None:
        for ent in (self.hp_bg, self.hp_fill, self.label_text):
            _set_enabled(ent, False)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        """Animate for this frame: gait, breathing, fire breath, bite, hit flash, death and nameplate."""
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = not m.removed and dist2 <= (100.0 * 100.0)  # big enough to read from far off
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            self._hide_plate()
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.05, m.z)
        self.shadow.rotation_y = m.facing_deg
        self._flash(m)
        if not m.alive:
            fall = min(1.0, m.death_timer / 0.6)
            self.body_pivot.rotation_z = 76.0 * fall * fall
            self.body_pivot.y = 0.55 * fall
            _set_enabled(self.maw, False)
            self._hide_plate()
            return
        self._animate(m, time_s)
        self._plate(m, dist2, show_ui)

    def _flash(self, m: Monster) -> None:
        flashing = m.hit_flash_timer > 0.0
        if flashing == self._was_flashing:
            return
        self._was_flashing = flashing
        for part, rgb in self._parts:
            part.color = color.rgb32(*((255, 130, 112) if flashing else rgb))

    def _animate(self, m: Monster, time_s: float) -> None:
        idle = math.sin(time_s * 1.3 + m.home_x)
        swing = math.sin(m.walk_phase) * 24.0 * m.speed_ratio
        for leg, sign in zip(self.legs, (1.0, -1.0, -1.0, 1.0)):
            leg.rotation_x = swing * sign
        self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.09 * m.speed_ratio
        self.wing_l.rotation_z = idle * 5.0
        self.wing_r.rotation_z = -idle * 5.0
        for i, joint in enumerate(self.tail):
            joint.rotation_y = math.sin(time_s * 1.7 - i * 0.8 + m.home_z) * 9.0
        neck_x, jaw_x = idle * 3.0, 3.0
        breathing = bool(getattr(m, "is_breathing", False))
        if breathing and m.is_winding_up:  # rear back
            neck_x, jaw_x = -18.0, 26.0
        elif breathing:  # head down and forward, sweeping with the flames
            neck_x, jaw_x = 26.0, 40.0
        elif m.attack_swing_timer > 0.0:
            lunge = math.sin((1.0 - m.attack_swing_timer / 0.30) * math.pi)
            neck_x, jaw_x = 34.0 * lunge, 38.0 * lunge
        self.neck.rotation_x = neck_x
        self.neck.rotation_y = math.sin(time_s * 9.0) * 8.0 if breathing and not m.is_winding_up else idle * 4.0
        self.jaw.rotation_x = jaw_x
        _set_enabled(self.maw, breathing)

    def _plate(self, m: Monster, dist2: float, show_ui: bool) -> None:
        pos_ui = _world_to_plate(Vec3(m.x, m.y + 4.6, m.z)) if show_ui and dist2 <= (34.0 * 34.0) else None
        if pos_ui is None:
            self._hide_plate()
            return
        ux, uy = pos_ui
        for ent in (self.hp_bg, self.hp_fill, self.label_text):
            _set_enabled(ent, True)
        ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
        self.hp_bg.position = (ux, uy)
        fill_w = 0.21 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.011)
        self.hp_fill.position = (ux - (0.21 - fill_w) * 0.5, uy)
        label = f"Lv {m.level} {m.name} [{m.hp}/{m.max_hp}]"
        if label != self._last_label:
            self._last_label = label
            self.label_text.text = label
        self.label_text.position = (ux, uy + 0.026)
