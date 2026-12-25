"""Rigs for the Ember Savannah's wildlife: the two giant snakes, the Scavenger and the Ironhorn."""
from __future__ import annotations

import math

from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import unlit_shader

from assets.monsters import Monster
from assets.monsters.visuals._common import _PartBuilder, _plate_layer, _set_enabled, _world_to_plate

_EYE = (255, 190, 40)
_DARK = (38, 30, 24)
_IVORY = (226, 214, 180)
_MAW = (168, 52, 46)


class _SavannahVisual(_PartBuilder):
    """Shared placement, hit flash, death roll and nameplate; subclasses build the body and animate it."""

    _PLATE_Y: float = 3.0
    _SHADOW: tuple[float, float] = (2.0, 3.0)
    _ROLL_DEG: float = 80.0
    _ROLL_LIFT: float = 0.4

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing = False
        self._last_label = ""
        self._build()
        self.shadow = Entity(
            parent=world_root, model="cube", scale=(self._SHADOW[0], 0.03, self._SHADOW[1]),
            color=color.rgba32(12, 14, 22, 100), shader=unlit_shader, unlit=True,
        )
        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.16, 0.015), color=color.rgba32(14, 16, 24, 210), enabled=False), 6
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.15, 0.010), color=color.rgb32(242, 76, 64), enabled=False), 7
        )
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.62, color=color.rgb32(255, 196, 178), use_tags=False,
                 enabled=False),
            8,
        )

    def _build(self) -> None:
        raise NotImplementedError

    def _animate(self, m: Monster, time_s: float) -> None:
        raise NotImplementedError

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def _hide_plate(self) -> None:
        for ent in (self.hp_bg, self.hp_fill, self.label_text):
            _set_enabled(ent, False)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = not m.removed and dist2 <= (100.0 * 100.0)
        lurking = bool(getattr(m, "is_lurking", False))
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive and not lurking)
        if not in_view:
            self._hide_plate()
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.05, m.z)
        self.shadow.rotation_y = m.facing_deg
        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for part, rgb in self._parts:
                part.color = color.rgb32(*((255, 130, 112) if flashing else rgb))
        if not m.alive:
            fall = min(1.0, m.death_timer / 0.6)
            self.body_pivot.rotation_z = self._ROLL_DEG * fall * fall
            self.body_pivot.y = self._ROLL_LIFT * fall
            self._hide_plate()
            return
        self._animate(m, time_s)
        self._plate(m, dist2, show_ui and not lurking)

    @staticmethod
    def _bite(m: Monster) -> float:
        """0 to 1 and back over the attack swing."""
        if m.attack_swing_timer <= 0.0:
            return 0.0
        return math.sin((1.0 - min(1.0, m.attack_swing_timer / 0.30)) * math.pi)

    def _plate(self, m: Monster, dist2: float, show_ui: bool) -> None:
        pos_ui = None
        if show_ui and dist2 <= (30.0 * 30.0):
            pos_ui = _world_to_plate(Vec3(m.x, m.y + self._PLATE_Y, m.z))
        if pos_ui is None:
            self._hide_plate()
            return
        ux, uy = pos_ui
        for ent in (self.hp_bg, self.hp_fill, self.label_text):
            _set_enabled(ent, True)
        ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
        self.hp_bg.position = (ux, uy)
        fill_w = 0.15 * ratio
        self.hp_fill.scale = (max(0.002, fill_w), 0.010)
        self.hp_fill.position = (ux - (0.15 - fill_w) * 0.5, uy)
        label = f"Lv {m.level} {m.name} [{m.hp}/{m.max_hp}]"
        if label != self._last_label:
            self._last_label = label
            self.label_text.text = label
        self.label_text.position = (ux, uy + 0.024)


class _SnakeVisual(_SavannahVisual):
    """A chain of body segments that ripples as it moves, with a head on a lifting neck."""

    _ROLL_DEG = 160.0
    _ROLL_LIFT = 0.55
    _SKIN: tuple[int, int, int]
    _BAND: tuple[int, int, int]
    _BELLY: tuple[int, int, int]
    _GIRTH: float = 0.6
    _SEGMENTS: int = 9
    _NECK_LINKS: int = 3

    def _build(self) -> None:
        p, g = self._part, self._GIRTH
        self.segments: list[Entity] = []
        for i in range(self._SEGMENTS):  # from just behind the neck back to the tail tip
            w = g * (1.0 - 0.72 * i / self._SEGMENTS)
            # Bellies ride at three staggered heights so overlapping rings never share a face.
            seg = Entity(parent=self.body_pivot, position=(0.0, 0.03 + 0.012 * (i % 3) + w * 0.43, -i * g * 0.82))
            p((0.0, 0.0, 0.0), (w, w * 0.86, g * 0.92), self._BAND if i % 2 else self._SKIN, par=seg)
            self.segments.append(seg)
        self.neck: list[Entity] = []
        parent, pos = self.body_pivot, (0.0, g * 0.5, g * 0.55)
        for i in range(self._NECK_LINKS):
            joint = Entity(parent=parent, position=pos)
            w = g * (0.84 - 0.08 * i)
            p((0.0, 0.0, g * 0.34), (w, w * 0.86, g * 0.80), self._SKIN if i % 2 else self._BAND, par=joint)
            p((0.0, -w * 0.46, g * 0.36), (w * 0.70, w * 0.16, g * 0.70), self._BELLY, par=joint)
            self.neck.append(joint)
            parent, pos = joint, (0.0, 0.0, g * 0.68)
        self.head = Entity(parent=parent, position=pos)
        p((0.0, 0.04, g * 0.46), (g * 0.98, g * 0.56, g * 0.94), self._SKIN, par=self.head)
        for sx in (-1.0, 1.0):
            p((sx * g * 0.50, g * 0.14, g * 0.60), (0.08, g * 0.18, g * 0.20), _EYE, par=self.head, emissive=True)
            p((sx * g * 0.24, -g * 0.29, g * 0.84), (0.07, g * 0.34, 0.07), _IVORY, par=self.head)  # fangs
        self.jaw = Entity(parent=self.head, position=(0.0, -g * 0.24, g * 0.10))
        p((0.0, -g * 0.10, g * 0.36), (g * 0.76, g * 0.18, g * 0.76), self._BELLY, par=self.jaw)
        p((0.0, g * 0.02, g * 0.36), (g * 0.50, g * 0.07, g * 0.60), _MAW, par=self.jaw)

    def _ripple(self, m: Monster, time_s: float, sway: float) -> None:
        g = self._GIRTH
        phase = m.walk_phase if m.speed_ratio > 0.05 else time_s * 0.8 + m.home_x
        for i, seg in enumerate(self.segments):
            seg.x = math.sin(phase - i * 0.85) * g * sway * min(1.0, 0.25 + i * 0.3)
            seg.rotation_y = math.cos(phase - i * 0.85) * 22.0 * sway

    def _pose(self, lift: float, lunge: float, gape: float) -> None:
        """`lift` tilts the neck up link by link, levelling again at the head; `lunge` throws it forward."""
        bend = lift / max(1, self._NECK_LINKS - 1)
        total = 0.0
        for i, joint in enumerate(self.neck):
            step = -lift if i == 0 else (0.0 if i < self._NECK_LINKS - 1 else bend * 0.5)
            joint.rotation_x = step + lunge * 14.0
            total += joint.rotation_x
        self.head.rotation_x = -total + lunge * 12.0
        self.jaw.rotation_x = gape


class EmberCobraVisual(_SnakeVisual):
    """Reared up with its hood spread whenever it is roused."""

    _SKIN = (176, 78, 40)
    _BAND = (112, 42, 30)
    _BELLY = (232, 186, 104)
    _GIRTH = 0.78
    _SEGMENTS = 10
    _NECK_LINKS = 4
    _PLATE_Y = 4.0
    _SHADOW = (1.6, 4.0)

    def _build(self) -> None:
        super()._build()
        g = self._GIRTH
        self.hood = Entity(parent=self.neck[-1], position=(0.0, 0.0, g * 0.20))
        p = self._part
        p((0.0, -0.02, 0.0), (g * 2.10, g * 0.20, g * 1.05), self._BAND, par=self.hood)
        p((0.0, -g * 0.21, 0.02), (g * 1.60, g * 0.14, g * 0.90), self._BELLY, par=self.hood)
        for sx in (-1.0, 1.0):  # spectacle marks on the back of the hood
            p((sx * g * 0.58, g * 0.10, 0.0), (g * 0.34, g * 0.09, g * 0.34), _DARK, par=self.hood)

    def _animate(self, m: Monster, time_s: float) -> None:
        roused = m.engaged
        rearing = bool(getattr(m, "is_rearing", False))
        bite = self._bite(m)
        self._ripple(m, time_s, 0.55)
        lift = 82.0 if rearing else (66.0 if roused else 26.0)
        self._pose(lift + math.sin(time_s * 2.1 + m.home_z) * 3.0, bite, 46.0 * max(bite, 0.8 if rearing else 0.0))
        self.neck[0].rotation_y = math.sin(time_s * 1.9 + m.home_x) * (10.0 if roused else 5.0)
        self.hood.scale_x = 1.0 if roused else 0.45


class GrassPythonVisual(_SnakeVisual):
    """Flat and still in the grass until it strikes."""

    _SKIN = (146, 138, 66)
    _BAND = (96, 82, 44)
    _BELLY = (214, 196, 128)
    _GIRTH = 0.86
    _SEGMENTS = 13
    _PLATE_Y = 2.8
    _SHADOW = (1.5, 5.0)

    def _animate(self, m: Monster, time_s: float) -> None:
        bite = self._bite(m)
        if m.is_lurking:
            self._ripple(m, 0.0, 0.7)  # a still S-shape
            self._pose(0.0, 0.0, 0.0)
            return
        self._ripple(m, time_s, 0.8)
        self._pose(34.0 + math.sin(time_s * 2.4 + m.home_z) * 3.0, bite, 44.0 * bite)


class ScavengerVisual(_SavannahVisual):
    """A hulking spotted hyena: high shoulders, low hips, a heavy head."""

    _PLATE_Y = 2.9
    _SHADOW = (1.2, 2.3)
    _FUR = (178, 142, 94)
    _SPOT = (92, 68, 46)
    _MANE = (70, 50, 36)

    def _build(self) -> None:
        p = self._part
        p((0.0, 1.30, 0.28), (0.96, 0.92, 0.94), self._FUR)  # shoulders
        p((0.0, 1.10, -0.55), (0.80, 0.70, 0.84), self._FUR)  # hips
        for i, z in enumerate((0.55, 0.20, -0.15)):
            p((0.0, 1.86 - i * 0.09, z), (0.16, 0.30, 0.34), self._MANE, rot=(-18, 0, 0))
        for sx in (-1.0, 1.0):
            for y, z in ((1.44, 0.42), (1.14, 0.08), (1.20, -0.48), (0.98, -0.78)):
                p((sx * (0.49 if z > -0.2 else 0.41), y, z), (0.04, 0.17, 0.19), self._SPOT)
        self.head = Entity(parent=self.body_pivot, position=(0.0, 1.50, 0.82))
        p((0.0, 0.0, 0.22), (0.66, 0.58, 0.60), self._FUR, par=self.head)
        p((0.0, -0.08, 0.66), (0.38, 0.28, 0.44), self._MANE, par=self.head)  # muzzle
        for sx in (-1.0, 1.0):
            p((sx * 0.25, 0.40, 0.08), (0.20, 0.28, 0.10), self._MANE, par=self.head, rot=(0, 0, sx * 14))
            p((sx * 0.34, 0.08, 0.43), (0.04, 0.10, 0.13), _EYE, par=self.head, emissive=True)
        self.jaw = Entity(parent=self.head, position=(0.0, -0.24, 0.30))
        p((0.0, -0.06, 0.30), (0.32, 0.12, 0.52), self._SPOT, par=self.jaw)
        for sx in (-1.0, 1.0):
            p((sx * 0.11, 0.03, 0.50), (0.06, 0.10, 0.06), _IVORY, par=self.jaw)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 1.24, -0.95))
        p((0.0, -0.18, -0.20), (0.18, 0.56, 0.18), self._MANE, par=self.tail, rot=(34, 0, 0))
        self.legs = [self._leg(sx, z, h) for z, h in ((0.45, 1.00), (-0.70, 0.86)) for sx in (-1.0, 1.0)]

    def _leg(self, side: float, z: float, height: float) -> Entity:
        leg = Entity(parent=self.body_pivot, position=(side * 0.34, height, z))
        p = self._part
        p((0.0, -height * 0.36, 0.0), (0.26, height * 0.74, 0.30), self._FUR, par=leg)
        p((0.0, -height * 0.80, 0.06), (0.21, height * 0.36, 0.23), self._SPOT, par=leg)
        p((0.0, -height + 0.07, 0.12), (0.30, 0.14, 0.38), self._MANE, par=leg)
        return leg

    def _animate(self, m: Monster, time_s: float) -> None:
        swing = math.sin(m.walk_phase) * 34.0 * m.speed_ratio
        for leg, sign in zip(self.legs, (1.0, -1.0, -1.0, 1.0)):
            leg.rotation_x = swing * sign
        self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.10 * m.speed_ratio
        bite = self._bite(m)
        self.head.rotation_x = (10.0 if m.engaged else math.sin(time_s * 0.9 + m.home_x) * 9.0) + 24.0 * bite
        self.head.z = 0.82 + 0.30 * bite
        self.jaw.rotation_x = 36.0 * bite + (10.0 if m.engaged else 0.0)
        self.tail.rotation_y = math.sin(time_s * 3.0 + m.home_z) * 14.0


class IronhornVisual(_SavannahVisual):
    """A vast plated grazer with a three-horned head carried low."""

    _PLATE_Y = 4.3
    _SHADOW = (2.9, 4.4)
    _HIDE = (122, 112, 104)
    _PLATE = (90, 82, 80)
    _BELLY = (158, 142, 122)

    def _build(self) -> None:
        p = self._part
        p((0.0, 1.90, -0.10), (2.05, 1.66, 2.50), self._HIDE)
        p((0.0, 2.20, 0.72), (2.20, 1.62, 1.00), self._PLATE)  # shoulder hump
        p((0.0, 1.00, -0.10), (1.56, 0.30, 2.20), self._BELLY)
        p((0.0, 2.02, -1.46), (1.64, 1.26, 0.66), self._PLATE)  # rump
        for z in (0.0, -0.58):
            p((0.0, 2.80, z), (0.30, 0.34, 0.36), self._PLATE, rot=(-20, 0, 0))
        self.head = Entity(parent=self.body_pivot, position=(0.0, 1.90, 1.30))
        p((0.0, -0.16, 0.46), (1.12, 1.02, 1.10), self._HIDE, par=self.head)
        p((0.0, 0.36, 0.20), (1.62, 0.90, 0.20), self._PLATE, par=self.head, rot=(-14, 0, 0))  # frill
        p((0.0, -0.40, 1.16), (0.76, 0.58, 0.52), self._BELLY, par=self.head)  # muzzle
        p((0.0, 0.10, 1.34), (0.22, 0.66, 0.22), _IVORY, par=self.head, rot=(28, 0, 0))  # nose horn
        for sx in (-1.0, 1.0):
            p((sx * 0.56, 0.48, 0.86), (0.24, 0.24, 1.20), _IVORY, par=self.head, rot=(-26, sx * 14, 0))  # brow horns
            p((sx * 0.58, -0.04, 0.82), (0.04, 0.16, 0.20), _DARK, par=self.head)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 2.10, -1.80))
        p((0.0, -0.42, -0.14), (0.22, 0.98, 0.22), self._HIDE, par=self.tail, rot=(18, 0, 0))
        p((0.0, -0.96, -0.30), (0.34, 0.30, 0.34), _DARK, par=self.tail)
        self.legs = [self._leg(sx, z) for z in (0.78, -1.08) for sx in (-1.0, 1.0)]

    def _leg(self, side: float, z: float) -> Entity:
        leg = Entity(parent=self.body_pivot, position=(side * 0.78, 1.32, z))
        p = self._part
        p((0.0, -0.50, 0.0), (0.64, 1.14, 0.70), self._HIDE, par=leg)
        p((0.0, -1.19, 0.05), (0.74, 0.26, 0.82), self._PLATE, par=leg)
        return leg

    def _animate(self, m: Monster, time_s: float) -> None:
        swing = math.sin(m.walk_phase) * 24.0 * m.speed_ratio
        for leg, sign in zip(self.legs, (1.0, -1.0, -1.0, 1.0)):
            leg.rotation_x = swing * sign
        self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.08 * m.speed_ratio
        head_x = math.sin(time_s * 0.6 + m.home_x) * 8.0 + (0.0 if m.engaged else 14.0)  # grazing
        if bool(getattr(m, "is_pawing", False)):
            head_x = 34.0
            self.legs[1].rotation_x = -20.0 + math.sin(time_s * 16.0) * 24.0
        elif bool(getattr(m, "is_charging", False)):
            head_x = 28.0
        elif m.attack_swing_timer > 0.0:
            head_x = 26.0 - 56.0 * self._bite(m)  # an upward toss of the horns
        self.head.rotation_x = head_x
        self.tail.rotation_y = math.sin(time_s * 1.8 + m.home_z) * 16.0
