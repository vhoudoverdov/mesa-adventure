"""Articulated blocky Ursina rigs for the Primeval Jungle dinosaurs: Raptor, Frilled Spitter, Thornback, Tyrant Rex."""
from __future__ import annotations

import math

from ursina import Entity

from assets.monsters import Monster
from assets.monsters.visuals.savannah import _DARK, _EYE, _IVORY, _MAW, _SavannahVisual


class JungleRaptorVisual(_SavannahVisual):
    """Sleek two-legged theropod with sickle toe claws, counterbalancing tail, and feathered head crest."""

    _PLATE_Y = 2.7
    _SHADOW = (1.1, 2.6)
    _SKIN = (64, 118, 66)
    _STRIPE = (38, 72, 46)
    _BELLY = (152, 178, 114)
    _CREST = (216, 86, 44)
    _DARK_CLAW = (46, 58, 42)

    def _build(self) -> None:
        p = self._part
        p((0.0, 1.24, 0.05), (0.64, 0.62, 1.26), self._SKIN, rot=(8, 0, 0))
        p((0.0, 0.96, 0.06), (0.48, 0.16, 1.06), self._BELLY, rot=(8, 0, 0))
        for z in (0.36, 0.02, -0.32):
            p((0.0, 1.56, z), (0.66, 0.12, 0.18), self._STRIPE, rot=(8, 0, 0))
        for sx in (-1.0, 1.0):
            p((sx * 0.36, 1.08, 0.56), (0.14, 0.40, 0.16), self._SKIN, rot=(34, 0, 0))
            p((sx * 0.36, 0.88, 0.72), (0.12, 0.10, 0.20), _IVORY)
        self.neck = Entity(parent=self.body_pivot, position=(0.0, 1.38, 0.64))
        p((0.0, 0.24, 0.18), (0.34, 0.54, 0.36), self._SKIN, par=self.neck, rot=(28, 0, 0))
        self.head = Entity(parent=self.neck, position=(0.0, 0.48, 0.36))
        p((0.0, 0.08, 0.22), (0.40, 0.34, 0.66), self._SKIN, par=self.head)
        p((0.0, 0.04, 0.64), (0.28, 0.22, 0.40), self._SKIN, par=self.head)
        for i, z in enumerate((0.02, -0.14, -0.28)):
            p((0.0, 0.30 - i * 0.04, z), (0.08, 0.22, 0.16), self._CREST, par=self.head, rot=(-24, 0, 0))
        for sx in (-1.0, 1.0):
            p((sx * 0.21, 0.14, 0.34), (0.04, 0.09, 0.12), _EYE, par=self.head, emissive=True)
        self.jaw = Entity(parent=self.head, position=(0.0, -0.13, 0.14))
        p((0.0, -0.05, 0.38), (0.30, 0.11, 0.72), self._BELLY, par=self.jaw)
        p((0.0, 0.03, 0.44), (0.18, 0.05, 0.56), _MAW, par=self.jaw)
        for sx in (-1.0, 1.0):
            p((sx * 0.09, 0.07, 0.66), (0.05, 0.09, 0.05), _IVORY, par=self.jaw)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 1.32, -0.58))
        p((0.0, 0.02, -0.55), (0.34, 0.34, 1.15), self._SKIN, par=self.tail)
        p((0.0, 0.05, -1.45), (0.20, 0.20, 0.95), self._STRIPE, par=self.tail)
        p((0.0, 0.07, -2.10), (0.12, 0.12, 0.55), self._SKIN, par=self.tail)
        self.legs = [self._hind_leg(sx) for sx in (-1.0, 1.0)]

    def _hind_leg(self, side: float) -> Entity:
        leg = Entity(parent=self.body_pivot, position=(side * 0.34, 1.08, -0.08))
        p = self._part
        p((0.0, -0.26, 0.02), (0.28, 0.56, 0.38), self._SKIN, par=leg, rot=(14, 0, 0))
        p((0.0, -0.68, -0.08), (0.18, 0.50, 0.22), self._STRIPE, par=leg, rot=(-16, 0, 0))
        p((0.0, -1.00, 0.10), (0.24, 0.12, 0.44), self._DARK_CLAW, par=leg)
        p((-side * 0.08, -0.94, 0.32), (0.07, 0.18, 0.16), _IVORY, par=leg, rot=(42, 0, 0))
        return leg

    def _animate(self, m: Monster, time_s: float) -> None:
        pouncing = bool(getattr(m, "is_pouncing", False))
        swing = math.sin(m.walk_phase * 1.25) * 42.0 * m.speed_ratio
        if pouncing:
            self.legs[0].rotation_x = -38.0
            self.legs[1].rotation_x = -38.0
            self.body_pivot.y = 0.48
            self.body_pivot.rotation_x = 16.0
        else:
            self.legs[0].rotation_x = swing
            self.legs[1].rotation_x = -swing
            self.body_pivot.y = abs(math.sin(m.walk_phase * 1.25)) * 0.14 * m.speed_ratio
            self.body_pivot.rotation_x = 10.0 * m.speed_ratio
        bite = self._bite(m)
        self.head.rotation_x = 18.0 * bite + math.sin(time_s * 2.4 + m.home_x) * 4.0
        self.jaw.rotation_x = 42.0 * max(bite, 0.6 if pouncing else 0.0)
        self.tail.rotation_y = math.sin(m.walk_phase + time_s * 1.8) * 14.0


class FrilledSpitterVisual(_SavannahVisual):
    """Two-legged crested dilophosaur with a dramatic folding/flaring colorful neck frill."""

    _PLATE_Y = 2.9
    _SHADOW = (1.1, 2.5)
    _SKIN = (58, 128, 92)
    _DARK_SCALE = (34, 78, 62)
    _BELLY = (176, 206, 146)
    _FRILL_BASE = (218, 92, 38)
    _FRILL_EDGE = (248, 202, 54)
    _CREST = (196, 54, 48)

    def _build(self) -> None:
        p = self._part
        p((0.0, 1.22, 0.0), (0.62, 0.58, 1.22), self._SKIN, rot=(6, 0, 0))
        p((0.0, 0.94, 0.02), (0.46, 0.16, 1.02), self._BELLY, rot=(6, 0, 0))
        for sx in (-1.0, 1.0):
            p((sx * 0.34, 1.04, 0.50), (0.14, 0.38, 0.14), self._DARK_SCALE, rot=(30, 0, 0))
        self.neck = Entity(parent=self.body_pivot, position=(0.0, 1.38, 0.56))
        p((0.0, 0.28, 0.14), (0.34, 0.60, 0.34), self._SKIN, par=self.neck, rot=(20, 0, 0))
        self.frill = Entity(parent=self.neck, position=(0.0, 0.44, 0.24))
        for sx in (-1.0, 1.0):
            p((sx * 0.56, 0.04, -0.02), (0.92, 0.84, 0.08), self._FRILL_BASE, par=self.frill, rot=(0, sx * -16, sx * -8))
            p((sx * 0.78, 0.04, -0.03), (0.28, 0.74, 0.09), self._FRILL_EDGE, par=self.frill, rot=(0, sx * -16, sx * -8))
        self.head = Entity(parent=self.neck, position=(0.0, 0.56, 0.30))
        p((0.0, 0.06, 0.22), (0.38, 0.32, 0.66), self._SKIN, par=self.head)
        p((0.0, 0.02, 0.64), (0.24, 0.20, 0.40), self._SKIN, par=self.head)
        for sx in (-1.0, 1.0):
            p((sx * 0.12, 0.28, 0.34), (0.06, 0.24, 0.48), self._CREST, par=self.head, rot=(0, 0, sx * -12))
            p((sx * 0.20, 0.12, 0.32), (0.04, 0.09, 0.11), _EYE, par=self.head, emissive=True)
        self.jaw = Entity(parent=self.head, position=(0.0, -0.14, 0.12))
        p((0.0, -0.05, 0.38), (0.26, 0.10, 0.70), self._BELLY, par=self.jaw)
        p((0.0, 0.03, 0.44), (0.16, 0.05, 0.54), _MAW, par=self.jaw)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 1.28, -0.58))
        p((0.0, 0.02, -0.58), (0.32, 0.32, 1.20), self._SKIN, par=self.tail)
        p((0.0, 0.05, -1.48), (0.18, 0.18, 0.90), self._DARK_SCALE, par=self.tail)
        self.legs = [self._hind_leg(sx) for sx in (-1.0, 1.0)]

    def _hind_leg(self, side: float) -> Entity:
        leg = Entity(parent=self.body_pivot, position=(side * 0.32, 1.06, -0.08))
        p = self._part
        p((0.0, -0.26, 0.02), (0.26, 0.54, 0.34), self._SKIN, par=leg, rot=(12, 0, 0))
        p((0.0, -0.68, -0.06), (0.18, 0.50, 0.20), self._DARK_SCALE, par=leg, rot=(-14, 0, 0))
        p((0.0, -1.00, 0.08), (0.24, 0.12, 0.40), _DARK, par=leg)
        return leg

    def _animate(self, m: Monster, time_s: float) -> None:
        flaring = bool(getattr(m, "is_flaring", False))
        swing = math.sin(m.walk_phase * 1.15) * 36.0 * m.speed_ratio
        self.legs[0].rotation_x = swing
        self.legs[1].rotation_x = -swing
        self.body_pivot.y = abs(math.sin(m.walk_phase * 1.15)) * 0.11 * m.speed_ratio
        bite = self._bite(m)
        if flaring:
            self.frill.scale = (1.15 + math.sin(time_s * 28.0) * 0.08, 1.12, 1.0)
            self.head.rotation_x = -14.0
        elif m.engaged:
            self.frill.scale = (0.85, 0.85, 1.0)
            self.head.rotation_x = 12.0 * bite
        else:
            self.frill.scale = (0.20, 0.35, 1.0)
            self.head.rotation_x = math.sin(time_s * 1.8 + m.home_x) * 5.0
        self.jaw.rotation_x = 46.0 * max(bite, 0.75 if flaring else 0.0)
        self.tail.rotation_y = math.sin(time_s * 2.2 + m.home_z) * 14.0


class ThornbackVisual(_SavannahVisual):
    """Armored four-legged stegosaur with twin dorsal plates and a four-spiked tail."""

    _PLATE_Y = 4.2
    _SHADOW = (2.8, 4.8)
    _HIDE = (88, 108, 82)
    _DARK_HIDE = (62, 78, 60)
    _BELLY = (146, 158, 124)
    _PLATE = (192, 134, 58)

    def _build(self) -> None:
        p = self._part
        p((0.0, 1.88, -0.10), (1.96, 1.62, 2.70), self._HIDE)
        p((0.0, 2.48, -0.15), (1.46, 0.56, 2.10), self._DARK_HIDE)
        p((0.0, 1.04, -0.10), (1.52, 0.28, 2.36), self._BELLY)
        for idx, (z, h) in enumerate(((1.10, 0.72), (0.55, 1.08), (-0.05, 1.24), (-0.65, 1.12), (-1.22, 0.86))):
            side = 0.30 if idx % 2 == 0 else -0.30
            p((side, 2.76 + h * 0.42, z), (0.14, h, 0.58), self._PLATE, rot=(0, 0, side * 18))
        self.head = Entity(parent=self.body_pivot, position=(0.0, 1.64, 1.32))
        p((0.0, -0.16, 0.38), (0.64, 0.62, 0.90), self._HIDE, par=self.head, rot=(18, 0, 0))
        p((0.0, -0.34, 0.96), (0.48, 0.42, 0.64), self._DARK_HIDE, par=self.head)
        for sx in (-1.0, 1.0):
            p((sx * 0.25, -0.26, 1.04), (0.04, 0.10, 0.12), _DARK, par=self.head)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 1.82, -1.46))
        p((0.0, -0.12, -0.78), (0.86, 0.78, 1.60), self._HIDE, par=self.tail)
        p((0.0, -0.20, -1.96), (0.48, 0.46, 1.20), self._DARK_HIDE, par=self.tail)
        for z_sp in (-1.92, -2.38):
            for sx in (-1.0, 1.0):
                p((sx * 0.52, -0.10, z_sp), (0.84, 0.14, 0.14), _IVORY, par=self.tail, rot=(0, sx * -18, sx * 24))
        self.legs = [self._leg(sx, z, h) for z, h in ((0.88, 1.24), (-1.02, 1.44)) for sx in (-1.0, 1.0)]

    def _leg(self, side: float, z: float, height: float) -> Entity:
        leg = Entity(parent=self.body_pivot, position=(side * 0.80, height, z))
        p = self._part
        p((0.0, -height * 0.44, 0.0), (0.62, height * 0.92, 0.66), self._HIDE, par=leg)
        p((0.0, -height + 0.12, 0.07), (0.70, 0.24, 0.74), self._DARK_HIDE, par=leg)
        return leg

    def _animate(self, m: Monster, time_s: float) -> None:
        swing = math.sin(m.walk_phase) * 22.0 * m.speed_ratio
        for leg, sign in zip(self.legs, (1.0, -1.0, -1.0, 1.0)):
            leg.rotation_x = swing * sign
        self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.06 * m.speed_ratio
        coiling = bool(getattr(m, "is_coiling", False))
        bite = self._bite(m)
        if coiling:
            self.tail.rotation_y = -58.0 + math.sin(time_s * 18.0) * 6.0
        elif bite > 0.0:
            self.tail.rotation_y = -58.0 + 124.0 * bite
        else:
            self.tail.rotation_y = math.sin(time_s * 1.4 + m.home_z) * 14.0
        self.head.rotation_x = math.sin(time_s * 0.7 + m.home_x) * 8.0 + (0.0 if m.engaged else 16.0)


class TyrantRexVisual(_SavannahVisual):
    """Colossal two-legged apex tyrannosaur with massive jaws, tiny arms, and a heavy sweeping tail."""

    _PLATE_Y = 5.4
    _SHADOW = (2.8, 5.2)
    _SKIN = (92, 102, 62)
    _STRIPE = (56, 62, 40)
    _BELLY = (164, 156, 118)

    def _build(self) -> None:
        p = self._part
        p((0.0, 2.75, 0.15), (1.74, 1.62, 2.86), self._SKIN, rot=(8, 0, 0))
        p((0.0, 1.96, 0.18), (1.32, 0.34, 2.40), self._BELLY, rot=(8, 0, 0))
        for z in (0.95, 0.25, -0.45):
            p((0.0, 3.58, z), (1.76, 0.22, 0.36), self._STRIPE, rot=(8, 0, 0))
        for sx in (-1.0, 1.0):
            p((sx * 0.88, 2.32, 1.38), (0.24, 0.62, 0.26), self._SKIN, rot=(36, 0, 0))
            p((sx * 0.88, 2.00, 1.62), (0.18, 0.14, 0.22), _IVORY)
        self.neck = Entity(parent=self.body_pivot, position=(0.0, 3.04, 1.54))
        p((0.0, 0.42, 0.36), (1.10, 1.18, 1.04), self._SKIN, par=self.neck, rot=(22, 0, 0))
        self.head = Entity(parent=self.neck, position=(0.0, 0.86, 0.82))
        p((0.0, 0.26, 0.56), (1.18, 0.96, 1.48), self._SKIN, par=self.head)
        p((0.0, 0.16, 1.48), (0.92, 0.72, 0.88), self._SKIN, par=self.head)
        for sx in (-1.0, 1.0):
            p((sx * 0.61, 0.42, 0.72), (0.06, 0.20, 0.26), _EYE, par=self.head, emissive=True)
            for tz in (0.96, 1.34, 1.68):
                p((sx * 0.35, -0.24, tz), (0.09, 0.24, 0.09), _IVORY, par=self.head)
        self.jaw = Entity(parent=self.head, position=(0.0, -0.26, 0.22))
        p((0.0, -0.16, 0.82), (0.92, 0.32, 1.62), self._BELLY, par=self.jaw)
        p((0.0, 0.03, 0.86), (0.68, 0.10, 1.36), _MAW, par=self.jaw)
        for sx in (-1.0, 1.0):
            p((sx * 0.26, 0.11, 1.40), (0.09, 0.20, 0.09), _IVORY, par=self.jaw)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 2.86, -1.28))
        p((0.0, 0.02, -0.96), (1.06, 1.04, 2.02), self._SKIN, par=self.tail)
        p((0.0, 0.06, -2.52), (0.66, 0.64, 1.64), self._STRIPE, par=self.tail)
        p((0.0, 0.10, -3.72), (0.36, 0.36, 1.12), self._SKIN, par=self.tail)
        self.legs = [self._hind_leg(sx) for sx in (-1.0, 1.0)]

    def _hind_leg(self, side: float) -> Entity:
        leg = Entity(parent=self.body_pivot, position=(side * 0.86, 2.38, -0.18))
        p = self._part
        p((0.0, -0.58, 0.04), (0.76, 1.24, 0.96), self._SKIN, par=leg, rot=(12, 0, 0))
        p((0.0, -1.52, -0.14), (0.50, 1.08, 0.56), self._STRIPE, par=leg, rot=(-14, 0, 0))
        p((0.0, -2.22, 0.22), (0.72, 0.32, 1.08), _DARK, par=leg)
        for tx in (-0.22, 0.0, 0.22):
            p((tx, -2.28, 0.78), (0.14, 0.18, 0.24), _IVORY, par=leg)
        return leg

    def _animate(self, m: Monster, time_s: float) -> None:
        roaring = bool(getattr(m, "is_roaring", False))
        swing = math.sin(m.walk_phase) * 30.0 * m.speed_ratio
        self.legs[0].rotation_x = swing
        self.legs[1].rotation_x = -swing
        self.body_pivot.y = abs(math.sin(m.walk_phase)) * 0.16 * m.speed_ratio
        bite = self._bite(m)
        if roaring:
            self.neck.rotation_x = -26.0 + math.sin(time_s * 24.0) * 3.0
            self.head.rotation_x = -18.0
            self.jaw.rotation_x = 52.0
        else:
            self.neck.rotation_x = 18.0 * bite
            self.head.rotation_x = 24.0 * bite + math.sin(time_s * 1.1 + m.home_x) * 4.0
            self.jaw.rotation_x = 48.0 * bite + (12.0 if m.engaged else 0.0)
        self.tail.rotation_y = math.sin(time_s * 1.6 + m.home_z) * 16.0
