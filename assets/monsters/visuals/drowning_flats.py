"""Rigs for the Drowning Flats: three very different crustaceans, the Sea Scorpion and the Trapjaw Worm, and the marks they leave on the water."""
from __future__ import annotations

import math

from ursina import Entity, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.magic import SPELL_CATALOG
from assets.monsters import Monster
from assets.monsters.visuals._common import _set_enabled
from assets.monsters.visuals.savannah import _SavannahVisual
from world import farshore_data as farshore
from world.flats_data import TIDE

_FOAM = (226, 244, 244)
_EYE_BLACK = (22, 20, 26)


class _TideVisual(_SavannahVisual):
    """Sinks out of sight under water, leaving a wake; rises to strike."""

    _SINK: float = 0.7
    _WAKE: float = 1.0

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self._sunk = 0.0
        super().__init__(monster, world_root, ui_root)
        self.wake = Entity(parent=self.root, enabled=False)
        for side in (-1.0, 1.0):
            for i in range(3):
                Entity(
                    parent=self.wake, model="cube", shader=unlit_shader, unlit=True,
                    color=color.rgba32(*_FOAM, 190 - i * 50),
                    position=(side * (0.22 + 0.34 * i) * self._WAKE, 0.004 * i, (0.9 - 0.75 * i) * self._WAKE),
                    scale=(0.10, 0.02, 0.80 * self._WAKE), rotation=(0.0, side * -24.0, 0.0),
                )

    def _surface_y(self, m: Monster) -> float:
        """Height of the water's surface in the rig's own space."""
        return TIDE.level - m.y + 0.03

    def _submerge(self, m: Monster, time_s: float) -> None:
        under = bool(getattr(m, "is_submerged", False))
        self._sunk += ((1.0 if under else 0.0) - self._sunk) * 0.14
        self.body_pivot.y = -self._SINK * self._sunk
        moving = under and m.speed_ratio > 0.12
        _set_enabled(self.wake, moving)
        if moving:
            self.wake.y = self._surface_y(m)
            self.wake.scale_x = 1.0 + 0.12 * math.sin(time_s * 9.0)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        super().update(time_s, px, pz, show_ui)
        if not self.monster.alive:
            _set_enabled(self.wake, False)


class _EarthBurst:
    """Ground breaking open: Spike Wall's stone teeth and Boulder's flung chunks, in the colours of the earth spells.

    Lives in the world, not on the rig, so the hole stays where it was made. Built on first use.
    """

    LIFE_S: float = 0.95

    def __init__(self, world_root: Entity) -> None:
        self.root = Entity(parent=world_root, enabled=False)
        self._start = -99.0
        self._size = 1.0
        self._wet = False
        quake = SPELL_CATALOG["archmage_quake"]
        rock, pale = (tuple(int(c * 0.68) for c in rgb) for rgb in (quake.color_rgb, quake.core_rgb))  # sunlit, not glowing
        mud = (96, 82, 66)

        def cube(rgb, alpha: int = 255) -> Entity:
            lit = alpha == 255
            return Entity(
                parent=self.root, model="cube", color=color.rgba32(*rgb, alpha),
                shader=lit_with_shadows_shader if lit else unlit_shader, unlit=not lit,
            )

        self.teeth = [cube((rock, mud, pale)[i % 3]) for i in range(9)]
        self.chunks = [cube((mud, rock, mud, pale)[i % 4]) for i in range(16)]
        self.dust = [cube((176, 154, 120), 120) for _ in range(6)]
        self.spray = [cube(_FOAM, 200) for _ in range(10)]

    def start(self, time_s: float, x: float, y: float, z: float, size: float, water_y: float) -> None:
        self._start, self._size, self._wet = time_s, size, water_y > y + 0.3
        self.root.position = (x, y, z)
        self._water = water_y - y
        _set_enabled(self.root, True)
        for ent in self.spray:
            _set_enabled(ent, self._wet)
        for ent in self.dust:
            _set_enabled(ent, not self._wet)

    def update(self, time_s: float) -> None:
        if not self.root.enabled:
            return
        t = (time_s - self._start) / self.LIFE_S
        if not 0.0 <= t < 1.0:
            _set_enabled(self.root, False)
            return
        k = self._size
        punch = min(1.0, t / 0.10) * (1.0 - max(0.0, (t - 0.55) / 0.45) ** 2)  # up at once, then sinking back
        for i, tooth in enumerate(self.teeth):
            a = i * math.tau / len(self.teeth) + 0.2
            h = (0.75 + 0.5 * ((i * 37) % 10) / 10.0) * k
            r = 0.72 * k
            tooth.position = (math.sin(a) * r, h * (0.5 * punch - 0.5) + 0.32 * h * punch, math.cos(a) * r)
            tooth.scale = (0.26 * k, h, 0.20 * k)
            tooth.rotation = (math.cos(a) * 32.0, 0.0, -math.sin(a) * 32.0)
        for i, chunk in enumerate(self.chunks):
            a = i * 2.399963
            v = ((i * 37) % 10) / 10.0
            r = (0.3 + (1.5 + 1.3 * v) * t) * k
            chunk.position = (math.sin(a) * r, max(0.04, ((4.6 + 2.6 * v) * t - (6.0 + 1.2 * v) * t * t) * k), math.cos(a) * r)
            chunk.scale = (0.16 + 0.20 * v) * k * (1.0 - 0.6 * max(0.0, t - 0.6) / 0.4)
            chunk.rotation = (t * 520.0 * (0.5 + v), i * 40.0, t * 360.0)
        for i, puff in enumerate(self.dust):
            a = i * math.tau / len(self.dust)
            r = (0.5 + 1.3 * t) * k
            puff.position = (math.sin(a) * r, (0.15 + 0.5 * t) * k, math.cos(a) * r)
            puff.scale = (0.35 + 0.75 * t) * k
            puff.rotation = (20.0, i * 50.0 + t * 60.0, 15.0)
            puff.color = color.rgba32(176, 154, 120, int(120 * (1.0 - t)))
        for i, drop in enumerate(self.spray):
            a = i * 2.399963 + 0.7
            r = (0.25 + (0.5 + 0.12 * i) * t) * k
            drop.position = (math.sin(a) * r, self._water + max(0.0, ((5.4 + 0.2 * i) * t - 6.4 * t * t) * k), math.cos(a) * r)
            drop.scale = (0.12 * k, (0.12 + 0.55 * (1.0 - t)) * k, 0.12 * k)

    def destroy(self) -> None:
        destroy(self.root)


class _CrustaceanVisual(_TideVisual):
    """Shared joints and motion: a jointed tail, legs, feelers and clawed arms. Each species supplies its own shapes."""

    _K: float = 1.0
    _SHELL: tuple[int, int, int]
    _DARK: tuple[int, int, int]
    _PALE: tuple[int, int, int]
    _ROLL_DEG = 170.0
    _ROLL_LIFT = 0.8
    _FEELER_UP: float = 30.0
    _FEELER_OUT: float = 30.0
    _TAIL_CURL: float = 7.0

    def _build(self) -> None:
        self.feelers: list[tuple[Entity, float]] = []
        self.tail: list[Entity] = []
        self.legs: list[tuple[Entity, float, int]] = []
        self.arms: list[tuple[Entity, Entity, Entity, float]] = []
        self._shape()

    def _shape(self) -> None:
        raise NotImplementedError

    def _add_tail(self, at, count: int, width: float, taper: float, height: float, length: float) -> None:
        k, parent, pos = self._K, self.body_pivot, tuple(v * self._K for v in at)
        for i in range(count):
            joint = Entity(parent=parent, position=pos)
            self._part((0.0, 0.0, -0.5 * length * k), ((width - taper * i) * k, (height - 0.05 * i) * k, length * k),
                       self._SHELL if i % 2 == 0 else self._DARK, par=joint)
            self.tail.append(joint)
            parent, pos = joint, (0.0, -0.02 * k, -length * k)

    def _add_fan(self, yaws, width: float, length: float) -> None:
        k = self._K
        for i, yaw in enumerate(yaws):
            self._part((-math.sin(math.radians(yaw)) * length * 0.6 * k, (0.012 * i - 0.02) * k, -(0.20 + 0.5 * length) * k),
                       (width * k, 0.09 * k, length * k), self._DARK if i % 2 else self._PALE, par=self.tail[-1], rot=(0, yaw, 0))

    def _add_legs(self, count: int, x: float, y: float, z0: float, step: float, reach: float, thick: float) -> None:
        k = self._K
        for i in range(count):
            for sx in (-1.0, 1.0):
                leg = Entity(parent=self.body_pivot, position=(sx * x * k, y * k, (z0 - step * i) * k),
                             rotation_y=sx * (i - 0.5 * (count - 1)) * 14.0)
                self._part((sx * reach * 0.48 * k, 0.10 * k, 0.0), (reach * k, thick * k, thick * 1.1 * k), self._DARK, par=leg,
                           rot=(0, 0, sx * 18))
                self._part((sx * reach * 1.08 * k, (0.16 - 0.5 * (y + 0.16)) * k, 0.0), (thick * 0.9 * k, (y + 0.10) * k, thick * 0.9 * k),
                           self._PALE, par=leg, rot=(0, 0, sx * -12))
                self.legs.append((leg, sx, i))

    def _add_feelers(self, x: float, y: float, z: float, length: float, thick: float) -> None:
        k = self._K
        for sx in (-1.0, 1.0):
            f = Entity(parent=self.body_pivot, position=(sx * x * k, y * k, z * k))
            self._part((0.0, 0.0, 0.5 * length * k), (thick * k, thick * k, length * k), self._PALE, par=f)
            self.feelers.append((f, sx))

    def _add_arm(self, sx: float, at, reach: float, thick: float) -> tuple[Entity, Entity]:
        """An upper arm; returns `(arm, hand)` for the caller to hang a claw on."""
        k = self._K
        arm = Entity(parent=self.body_pivot, position=(sx * at[0] * k, at[1] * k, at[2] * k))
        self._part((sx * 0.20 * k, 0.0, 0.45 * reach * k), (thick * k, thick * k, reach * k), self._DARK, par=arm, rot=(0, sx * 28, 0))
        hand = Entity(parent=arm, position=(sx * 0.36 * k, 0.02 * k, reach * 0.97 * k), rotation_y=-sx * 14.0)
        return arm, hand

    def _add_eyes(self, x: float, y: float, z: float, stalk: float, size: float) -> None:
        k = self._K
        for sx in (-1.0, 1.0):
            self._part((sx * x * k, (y + 0.5 * stalk) * k, z * k), (size * 0.6 * k, stalk * k, size * 0.6 * k), self._PALE)
            self._part((sx * x * k, (y + stalk + 0.35 * size) * k, (z + 0.02) * k), (size * k, size * 0.9 * k, size * k), _EYE_BLACK)

    def _animate(self, m: Monster, time_s: float) -> None:
        self._submerge(m, time_s)
        wind = bool(getattr(m, "is_winding_up", False))
        bite = self._bite(m)
        for leg, sx, i in self.legs:
            leg.rotation_z = math.sin(m.walk_phase * 1.6 + i * 1.6 + (0.0 if sx > 0 else math.pi)) * 16.0 * m.speed_ratio
        flick = 1.0 if getattr(m, "flick_timer", 0.0) > 0.0 else 0.0
        for i, joint in enumerate(self.tail):
            joint.rotation_x = self._TAIL_CURL + math.sin(time_s * 1.7 + m.home_x - i * 0.5) * 2.5 + flick * 26.0
        for i, (f, sx) in enumerate(self.feelers):
            f.rotation = (-self._FEELER_UP + math.sin(time_s * 2.1 + sx + i + m.home_z) * 9.0,
                          sx * (self._FEELER_OUT + math.sin(time_s * 1.3 + sx) * 12.0), 0.0)
        for arm, hand, thumb, sx in self.arms:
            lift = 58.0 if wind else (20.0 if m.engaged else 4.0)
            arm.rotation_x += (-lift + bite * 46.0 - arm.rotation_x) * 0.3
            arm.rotation_y = sx * ((22.0 if wind else 6.0) - bite * 20.0)
            gape = 34.0 if wind else (16.0 + math.sin(time_s * 3.0 + sx) * 5.0 if m.engaged else 6.0)
            thumb.rotation_y = -sx * gape * (1.0 - bite)


class ReefLobsterVisual(_CrustaceanVisual):
    """Long and lean with a spined back, whip feelers and unequal claws: a swollen crusher and a slim toothed cutter."""

    _K = 1.35
    _SHELL = (178, 62, 48)
    _DARK = (122, 38, 40)
    _PALE = (232, 158, 112)
    _PLATE_Y = 2.6
    _SHADOW = (1.6, 4.2)
    _SINK = 1.0
    _WAKE = 1.5
    _FEELER_UP = 48.0
    _FEELER_OUT = 34.0

    def _shape(self) -> None:
        p, k = self._part, self._K
        p((0.0, 0.66 * k, 0.32 * k), (0.84 * k, 0.70 * k, 1.60 * k), self._SHELL)
        p((0.0, 0.38 * k, 0.28 * k), (0.62 * k, 0.24 * k, 1.44 * k), self._PALE)
        p((0.0, 0.72 * k, 1.26 * k), (0.52 * k, 0.44 * k, 0.40 * k), self._SHELL)
        p((0.0, 0.98 * k, 1.62 * k), (0.12 * k, 0.12 * k, 0.86 * k), self._DARK, rot=(-14, 0, 0))  # long rostrum
        for i in range(5):  # a comb of spines
            p((0.0, (1.06 - 0.02 * abs(i - 2)) * k, (0.92 - 0.30 * i) * k), (0.11 * k, (0.34 - 0.03 * i) * k, 0.15 * k), self._DARK,
              rot=(-28, 0, 0))
        self._add_eyes(0.25, 0.86, 1.34, 0.16, 0.16)
        self._add_feelers(0.16, 0.88, 1.40, 2.7, 0.055)
        self._add_tail((0.0, 0.66, -0.48), 6, 0.78, 0.06, 0.54, 0.32)
        self._add_fan((-52.0, -26.0, 0.0, 26.0, 52.0), 0.30, 0.62)
        self._add_legs(4, 0.40, 0.54, 0.86, 0.36, 0.66, 0.11)
        # Crusher: short, deep and swollen
        arm, hand = self._add_arm(-1.0, (0.42, 0.64, 1.06), 0.74, 0.24)
        p((0.0, 0.0, 0.40 * k), (0.80 * k, 0.60 * k, 0.78 * k), self._SHELL, par=hand)
        p((-0.04 * k, 0.0, 0.42 * k), (0.62 * k, 0.70 * k, 0.56 * k), self._DARK, par=hand)
        p((-0.20 * k, 0.0, 0.98 * k), (0.38 * k, 0.46 * k, 0.48 * k), self._SHELL, par=hand)
        thumb = Entity(parent=hand, position=(0.22 * k, 0.0, 0.76 * k))
        p((0.0, 0.0, 0.22 * k), (0.28 * k, 0.38 * k, 0.46 * k), self._PALE, par=thumb)
        self.arms.append((arm, hand, thumb, -1.0))
        # Cutter: long, slim and toothed
        arm, hand = self._add_arm(1.0, (0.42, 0.64, 1.06), 0.74, 0.20)
        p((0.0, 0.0, 0.30 * k), (0.38 * k, 0.30 * k, 0.64 * k), self._SHELL, par=hand)
        p((0.12 * k, 0.0, 1.00 * k), (0.15 * k, 0.20 * k, 0.94 * k), self._SHELL, par=hand)
        for i in range(3):
            p((0.02 * k, 0.0, (0.76 + 0.24 * i) * k), (0.10 * k, 0.10 * k, 0.10 * k), self._PALE, par=hand, rot=(0, 45, 0))
        thumb = Entity(parent=hand, position=(-0.12 * k, 0.0, 0.56 * k))
        p((0.0, 0.0, 0.42 * k), (0.12 * k, 0.16 * k, 0.86 * k), self._PALE, par=thumb)
        self.arms.append((arm, hand, thumb, 1.0))


class MudCrayfishVisual(_CrustaceanVisual):
    """A squat digger: broad flat shell under a load of mud, spade claws, eyes on tall stalks and a stub of a tail.

    Only the lip of its burrow shows until something passes; then the ground breaks and it leaps out.
    """

    _K = 0.92
    _SHELL = (124, 104, 66)
    _DARK = (84, 72, 50)
    _PALE = (188, 166, 116)
    _MUD = (98, 82, 64)
    _PLATE_Y = 1.7
    _SHADOW = (1.5, 1.9)
    _SINK = 0.5
    _FEELER_UP = 12.0
    _FEELER_OUT = 52.0
    _TAIL_CURL = -16.0  # tucked under
    _LEAP_H = 1.5

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self._world_root = world_root
        self._burst: _EarthBurst | None = None
        self._was_leaping = self._was_ramming = False
        self._was_buried = True
        super().__init__(monster, world_root, ui_root)

    def _shape(self) -> None:
        p, k = self._part, self._K
        p((0.0, 0.44 * k, 0.16 * k), (1.50 * k, 0.40 * k, 1.20 * k), self._SHELL)
        p((0.0, 0.43 * k, 0.16 * k), (1.72 * k, 0.16 * k, 0.94 * k), self._DARK)  # flared rim
        p((0.0, 0.66 * k, 0.06 * k), (1.06 * k, 0.16 * k, 0.86 * k), self._DARK)
        p((0.0, 0.40 * k, 0.92 * k), (1.10 * k, 0.24 * k, 0.40 * k), self._SHELL)
        p((0.0, 0.36 * k, 1.20 * k), (0.84 * k, 0.12 * k, 0.32 * k), self._PALE, rot=(14, 0, 0))  # shovel snout
        for x, y, z, s, yaw in ((-0.28, 0.78, 0.18, 0.34, 20), (0.24, 0.77, -0.12, 0.42, 50), (0.10, 0.79, 0.36, 0.24, 75)):
            p((x * k, y * k, z * k), (s * k, 0.17 * k, s * 0.9 * k), self._MUD, rot=(0, yaw, 6))  # it carries its burrow
        p((0.30 * k, 0.94 * k, -0.12 * k), (0.05 * k, 0.26 * k, 0.05 * k), (86, 108, 58), rot=(0, 0, -14))
        self._add_eyes(0.30, 0.50, 0.98, 0.42, 0.17)
        self._add_feelers(0.42, 0.44, 1.10, 0.75, 0.06)
        self._add_tail((0.0, 0.44, -0.42), 3, 1.04, 0.16, 0.36, 0.26)
        self._add_fan((-30.0, 0.0, 30.0), 0.32, 0.34)
        self._add_legs(3, 0.70, 0.38, 0.56, 0.42, 0.44, 0.15)
        for sx in (-1.0, 1.0):  # spades: wide, flat, blunt
            arm, hand = self._add_arm(sx, (0.60, 0.42, 0.86), 0.52, 0.26)
            p((0.0, 0.0, 0.24 * k), (0.62 * k, 0.20 * k, 0.50 * k), self._SHELL, par=hand)
            p((sx * 0.08 * k, 0.0, 0.66 * k), (0.62 * k, 0.13 * k, 0.42 * k), self._DARK, par=hand)
            for i in range(3):
                p((sx * (0.28 - 0.20 * i) * k, 0.0, 0.92 * k), (0.12 * k, 0.09 * k, 0.20 * k), self._PALE, par=hand)
            thumb = Entity(parent=hand, position=(-sx * 0.30 * k, 0.03 * k, 0.40 * k))
            p((0.0, 0.0, 0.20 * k), (0.15 * k, 0.17 * k, 0.42 * k), self._PALE, par=thumb)
            self.arms.append((arm, hand, thumb, sx))

    def _build(self) -> None:
        super()._build()

        def mud(par, pos, scale, rgb, rot=(0, 0, 0)) -> Entity:
            return Entity(parent=par, model="cube", position=pos, scale=scale, rotation=rot, color=color.rgb32(*rgb),
                          shader=lit_with_shadows_shader)

        self.burrow = Entity(parent=self._world_root)
        self.lid = Entity(parent=self.burrow)  # slabs of dried mud that heave before it breaks
        self.slabs = []
        for i in range(5):
            a = i * math.tau / 5.0
            hinge = Entity(parent=self.lid, rotation_y=math.degrees(a))
            slab = Entity(parent=hinge, position=(0.0, 0.10, 0.62))
            mud(slab, (0.0, 0.05, -0.28), (0.74, 0.16 + 0.02 * (i % 2), 0.62), (138, 122, 98) if i % 2 else (122, 108, 88))
            self.slabs.append(slab)
        for x, z in ((0.0, 0.0), (0.38, 0.22), (-0.32, 0.30)):  # breathing holes
            mud(self.lid, (x, 0.245, z), (0.18, 0.04, 0.18), (34, 30, 30))
        self.hole = Entity(parent=self.burrow, enabled=False)
        mud(self.hole, (0.0, 0.035, 0.0), (1.15, 0.05, 1.15), (34, 28, 26), rot=(0, 20, 0))
        for i in range(9):  # thrown-up rim
            a = i * math.tau / 9.0
            mud(self.hole, (math.sin(a) * 0.86, 0.10, math.cos(a) * 0.86), (0.46, 0.24 + 0.06 * (i % 3), 0.32),
                (122, 108, 88) if i % 2 else self._MUD, rot=(16, math.degrees(a), 0))
        self.bubbles = [
            Entity(parent=self.root, model="cube", scale=0.12, color=color.rgba32(*_FOAM, 220), shader=unlit_shader, unlit=True,
                   enabled=False)
            for _ in range(6)
        ]

    def destroy_all(self) -> None:
        destroy(self.burrow)
        if self._burst is not None:
            self._burst.destroy()
        super().destroy_all()

    def _erupt(self, m: Monster, time_s: float, size: float) -> None:
        if self._burst is None:
            self._burst = _EarthBurst(self._world_root)
        self._burst.start(time_s, m.x, m.y, m.z, size, TIDE.level)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        super().update(time_s, px, pz, show_ui)
        m = self.monster
        buried = m.alive and bool(getattr(m, "is_burrowed", False))
        _set_enabled(self.burrow, self.root.enabled)
        if self.burrow.enabled:
            if buried:
                self.burrow.position = (m.x, self._bed_y(m.x, m.z, m.y), m.z)
            elif self._was_buried:
                self.burrow.position = (m.home_x, self._bed_y(m.home_x, m.home_z, m.y), m.home_z)
            _set_enabled(self.lid, buried)
            _set_enabled(self.hole, not buried)
        self._was_buried = buried
        if self._burst is not None:
            self._burst.update(time_s)

    def _animate(self, m: Monster, time_s: float) -> None:
        hidden = bool(getattr(m, "is_burrowed", False))
        winding = bool(getattr(m, "is_winding_up", False))
        leap = getattr(m, "leap_timer", 0.0)
        ramming = getattr(m, "ram_timer", 0.0) > 0.0
        _set_enabled(self.body_pivot, not hidden)
        if hidden:
            _set_enabled(self.wake, False)
            self._heave(getattr(m, "stir_timer", 0.0), m, time_s)
            if not self._was_buried:
                self._erupt(m, time_s, 0.75)  # digging back in
        else:
            super()._animate(m, time_s)
        self.body_pivot.rotation_x = 0.0
        if leap > 0.0:
            t = 1.0 - leap / m.LEAP_S
            self.body_pivot.y = -0.9 * (1.0 - t) ** 3 + self._LEAP_H * math.sin(math.pi * min(1.0, t * 1.04))
            self.body_pivot.rotation_x = -62.0 * (1.0 - t) ** 1.5 + 14.0 * math.sin(math.pi * t) * t  # nose first, then level
            for arm, _hand, _thumb, sx in self.arms:
                arm.rotation_x, arm.rotation_y = -46.0 * (1.0 - t), sx * 34.0
            if not self._was_leaping:
                self._erupt(m, time_s, 1.25)
        elif ramming and not self._was_ramming:
            self._erupt(m, time_s, 0.55)  # it kicks off out of the mud
        self._was_leaping, self._was_ramming = leap > 0.0, ramming
        boiling = hidden and getattr(m, "stir_timer", 0.0) > 0.0 and self._surface_y(m) > 0.2
        for i, b in enumerate(self.bubbles):
            _set_enabled(b, winding or boiling)
            if boiling:  # the mound is under water: the surface over it boils
                a = i * math.tau / 6.0 + time_s * 5.0
                r = 0.35 + 0.30 * abs(math.sin(time_s * 9.0 + i * 1.7))
                b.position = (math.sin(a) * r, self._surface_y(m) + 0.05, math.cos(a) * r)
            elif winding:  # a line of them points where it is about to go
                b.position = (math.sin(time_s * 11.0 + i) * 0.10, max(0.12, self._surface_y(m)) + 0.05 * (i % 2), 1.4 + i * 0.95)

    @staticmethod
    def _bed_y(x: float, z: float, y: float) -> float:
        """The mud itself: `m.y` rides near the surface once the tide is in."""
        return min(y, float(farshore.terrain_height(x, z))) if farshore.is_far(x) else y

    def _heave(self, stir: float, m: Monster, time_s: float) -> None:
        """The slabs lift and rattle, harder and harder, until the ground gives."""
        up = 1.0 - stir / m.STIR_S if stir > 0.0 else 0.0
        self.lid.x = math.sin(time_s * 70.0) * 0.05 * up
        self.lid.y = 0.30 * up * up
        for i, slab in enumerate(self.slabs):
            slab.rotation_x = -up * (22.0 + 10.0 * (i % 2)) + math.sin(time_s * 55.0 + i * 2.0) * 7.0 * up


class OldTidemotherVisual(_CrustaceanVisual):
    """A walking reef: a domed, tiered shell crowned with coral towers, two pairs of claws, and weed trailing from her skirts."""

    _K = 2.7
    _SHELL = (44, 62, 92)
    _DARK = (30, 40, 64)
    _PALE = (120, 148, 156)
    _PLATE_Y = 5.4
    _SHADOW = (4.6, 6.6)
    _SINK = 0.0
    _ROLL_LIFT = 1.8
    _FEELER_UP = 22.0
    _FEELER_OUT = 46.0
    _CORAL = ((206, 104, 104), (206, 200, 184), (178, 98, 148))

    def _shape(self) -> None:
        p, k = self._part, self._K
        p((0.0, 0.56 * k, 0.18 * k), (1.40 * k, 0.46 * k, 1.56 * k), self._SHELL)  # tiers of a dome
        p((0.0, 0.88 * k, 0.12 * k), (1.12 * k, 0.32 * k, 1.24 * k), self._DARK)
        p((0.0, 1.12 * k, 0.06 * k), (0.78 * k, 0.26 * k, 0.86 * k), self._SHELL)
        p((0.0, 0.32 * k, 0.16 * k), (1.10 * k, 0.16 * k, 1.36 * k), self._PALE)
        for sx in (-1.0, 1.0):
            for i in range(4):  # flared skirt plates, each with a strand of weed
                z = 0.72 - 0.36 * i
                p((sx * 0.80 * k, (0.50 + 0.012 * i) * k, z * k), (0.42 * k, 0.10 * k, 0.32 * k), self._DARK, rot=(0, sx * (i - 1) * 9, sx * -26))
                p((sx * 0.97 * k, 0.30 * k, (z - 0.03) * k), (0.05 * k, 0.32 * k, 0.09 * k), (74, 96, 58), rot=(0, 0, sx * 8))
        for i in range(9):  # coral towers and barnacle stacks
            a, r = i * 2.4, 0.16 + 0.045 * i
            h = 0.52 - 0.035 * i
            x, z = math.sin(a) * r, 0.06 + math.cos(a) * r * 1.1
            p((x * k, (1.14 + 0.40 * h - 0.55 * max(0.0, r - 0.30)) * k, z * k), (0.13 * k, h * k, 0.13 * k), self._CORAL[i % 3],
              rot=(math.cos(a) * 14.0, i * 31, -math.sin(a) * 14.0))
        p((0.0, 0.66 * k, 1.08 * k), (0.86 * k, 0.44 * k, 0.42 * k), self._SHELL)
        for sx in (-1.0, 1.0):  # a horned brow over three pairs of lit eyes
            p((sx * 0.36 * k, 0.98 * k, 1.18 * k), (0.13 * k, 0.46 * k, 0.13 * k), self._PALE, rot=(24, 0, sx * -24))
            for i in range(3):
                p((sx * (0.12 + 0.12 * i) * k, (0.76 - 0.05 * i) * k, 1.30 * k), (0.08 * k, 0.07 * k, 0.05 * k), (120, 244, 226),
                  emissive=True)
        self._add_feelers(0.26, 0.60, 1.26, 1.5, 0.06)
        self._add_tail((0.0, 0.56, -0.58), 5, 1.16, 0.12, 0.50, 0.32)
        for i, joint in enumerate(self.tail):  # keeled armour
            p((0.0, (0.30 - 0.02 * i) * k, -0.16 * k), (0.14 * k, 0.20 * k, 0.22 * k), self._PALE, par=joint, rot=(24, 0, 0))
        self._add_fan((-40.0, -14.0, 14.0, 40.0), 0.34, 0.56)
        self._add_legs(4, 0.62, 0.50, 0.66, 0.38, 0.56, 0.15)
        for sx in (-1.0, 1.0):
            arm, hand = self._add_arm(sx, (0.62, 0.62, 0.96), 0.78, 0.28)  # the great claws
            p((0.0, 0.0, 0.40 * k), (0.74 * k, 0.50 * k, 0.86 * k), self._SHELL, par=hand)
            p((sx * 0.10 * k, 0.26 * k, 0.36 * k), (0.34 * k, 0.16 * k, 0.40 * k), self._CORAL[1], par=hand)
            p((sx * 0.20 * k, 0.0, 1.10 * k), (0.30 * k, 0.36 * k, 0.74 * k), self._SHELL, par=hand)
            thumb = Entity(parent=hand, position=(-sx * 0.20 * k, 0.0, 0.76 * k))
            p((0.0, 0.0, 0.32 * k), (0.22 * k, 0.28 * k, 0.70 * k), self._PALE, par=thumb)
            self.arms.append((arm, hand, thumb, sx))
        for sx in (-1.0, 1.0):  # and a smaller pair beneath
            arm, hand = self._add_arm(sx, (0.24, 0.40, 1.16), 0.36, 0.13)
            p((0.0, 0.0, 0.14 * k), (0.22 * k, 0.17 * k, 0.30 * k), self._DARK, par=hand)
            p((sx * 0.06 * k, 0.0, 0.38 * k), (0.09 * k, 0.12 * k, 0.26 * k), self._DARK, par=hand)
            thumb = Entity(parent=hand, position=(-sx * 0.06 * k, 0.0, 0.26 * k))
            p((0.0, 0.0, 0.12 * k), (0.07 * k, 0.10 * k, 0.25 * k), self._PALE, par=thumb)
            self.arms.append((arm, hand, thumb, sx))
        self.drawback = [
            Entity(parent=self.root, model="cube", color=color.rgba32(*_FOAM, 170), shader=unlit_shader, unlit=True, enabled=False)
            for _ in range(5)
        ]

    def _animate(self, m: Monster, time_s: float) -> None:
        super()._animate(m, time_s)
        winding = bool(getattr(m, "is_winding_up", False))
        left = getattr(m, "windup_timer", 0.0) / max(0.1, m.WINDUP_S)
        for i, line in enumerate(self.drawback):  # the water runs back towards her before the wave
            _set_enabled(line, winding)
            if winding:
                reach = 3.0 + ((left + i * 0.2) % 1.0) * (m.WAVE_REACH - 3.0)
                line.position = (0.0, self._surface_y(m) + 0.02, reach)
                line.scale = (reach * 1.3, 0.03, 0.26)


class SeaScorpionVisual(_TideVisual):
    """Flat and broad, with paddles, short pincers and a long tail that rises over its back."""

    _SHELL = (52, 122, 118)
    _DARK = (32, 78, 86)
    _PALE = (170, 206, 176)
    _PLATE_Y = 2.9
    _SHADOW = (1.9, 3.0)
    _SINK = 0.7
    _WAKE = 1.3
    _ROLL_DEG = 170.0
    _ROLL_LIFT = 0.7

    def _build(self) -> None:
        p = self._part
        p((0.0, 0.51, 0.92), (1.50, 0.46, 0.92), self._SHELL)  # head shield
        p((0.0, 0.52, 1.44), (1.06, 0.30, 0.24), self._DARK)
        for sx in (-1.0, 1.0):
            p((sx * 0.48, 0.75, 1.08), (0.24, 0.12, 0.30), (244, 206, 88), emissive=True)
        for i in range(5):
            p((0.0, 0.48 + 0.012 * (i % 2), 0.30 - i * 0.34), (1.56 - 0.17 * i, 0.38 - 0.02 * i, 0.33),
              self._DARK if i % 2 == 0 else self._SHELL)
        self.tail: list[Entity] = []
        parent, pos = self.body_pivot, (0.0, 0.52, -1.26)
        for i in range(6):
            joint = Entity(parent=parent, position=pos)
            w = 0.62 - 0.07 * i
            p((0.0, 0.0, -0.23), (w, w * 0.62, 0.45), self._SHELL if i % 2 else self._DARK, par=joint)
            self.tail.append(joint)
            parent, pos = joint, (0.0, 0.0, -0.45)
        p((0.0, 0.0, -0.56), (0.13, 0.13, 0.86), self._PALE, par=self.tail[-1])  # spike
        p((0.0, 0.0, -1.06), (0.09, 0.09, 0.30), (240, 240, 226), par=self.tail[-1])
        self.paddles = []
        for sx in (-1.0, 1.0):
            pad = Entity(parent=self.body_pivot, position=(sx * 0.70, 0.46, 0.44))
            p((sx * 0.46, 0.0, -0.12), (0.88, 0.12, 0.24), self._DARK, par=pad, rot=(0, sx * 20, 0))
            p((sx * 1.04, -0.01, -0.36), (0.50, 0.10, 0.62), self._PALE, par=pad, rot=(0, sx * 20, 0))
            self.paddles.append((pad, sx))
            for i in range(3):
                p((sx * (0.92 + 0.04 * i), 0.30, 0.94 - 0.32 * i), (0.62, 0.10, 0.11), self._DARK, rot=(0, sx * (i * 14 - 20), sx * -20))
        self.pincers = []
        for sx in (-1.0, 1.0):
            arm = Entity(parent=self.body_pivot, position=(sx * 0.40, 0.46, 1.46))
            p((0.0, 0.0, 0.34), (0.16, 0.16, 0.70), self._DARK, par=arm)
            p((sx * 0.09, 0.0, 0.88), (0.11, 0.14, 0.52), self._PALE, par=arm, rot=(0, sx * -8, 0))
            p((-sx * 0.09, 0.0, 0.84), (0.09, 0.12, 0.42), self._PALE, par=arm, rot=(0, sx * 12, 0))
            self.pincers.append((arm, sx))

    def _animate(self, m: Monster, time_s: float) -> None:
        self._submerge(m, time_s)
        winding = bool(getattr(m, "is_winding_up", False))
        stab = self._bite(m)
        curl = 30.0 if winding or stab > 0.0 else (9.0 if m.engaged else 2.0)
        for i, joint in enumerate(self.tail):
            aim = curl * (1.0 if i else 1.2) + stab * 9.0
            joint.rotation_x += (aim - joint.rotation_x) * 0.25
            joint.rotation_y = math.sin(time_s * 2.6 - i * 0.6 + m.home_x) * (0.0 if winding else 6.0)
        for pad, sx in self.paddles:
            pad.rotation_y = sx * math.sin(m.walk_phase * 1.3) * 30.0 * m.speed_ratio
            pad.rotation_z = sx * math.cos(m.walk_phase * 1.3) * 10.0 * m.speed_ratio
        for arm, sx in self.pincers:
            arm.rotation_y = sx * (14.0 + math.sin(time_s * 2.4 + sx) * 8.0)


class TrapjawWormVisual(_TideVisual):
    """A column of rings with four hooked jaws; buried, it is only the ripples at your feet."""

    _SKIN = (176, 92, 112)
    _BAND = (132, 60, 88)
    _HOOK = (238, 226, 198)
    _PLATE_Y = 3.6
    _SHADOW = (1.2, 1.2)
    _SINK = 0.0
    _ROLL_DEG = 95.0

    def _build(self) -> None:
        p = self._part
        self.rings: list[Entity] = []
        parent, pos = self.body_pivot, (0.0, -0.3, 0.0)
        for i in range(7):
            joint = Entity(parent=parent, position=pos)
            w = 0.92 - 0.045 * i
            p((0.0, 0.22, 0.0), (w, 0.43, w), self._SKIN if i % 2 else self._BAND, par=joint, rot=(0, (i % 2) * 22, 0))
            self.rings.append(joint)
            parent, pos = joint, (0.0, 0.43, 0.0)
        self.head = Entity(parent=parent, position=pos)
        p((0.0, 0.05, 0.0), (0.50, 0.12, 0.50), (74, 18, 34), par=self.head)
        self.jaws = []
        for i in range(4):
            hinge = Entity(parent=self.head, rotation_y=i * 90.0)
            jaw = Entity(parent=hinge, position=(0.0, 0.02, 0.32))
            p((0.0, 0.36, 0.0), (0.34, 0.74, 0.14), self._SKIN, par=jaw)
            p((0.0, 0.82, -0.09), (0.15, 0.36, 0.12), self._HOOK, par=jaw, rot=(-28, 0, 0))
            self.jaws.append(jaw)
        self.ripples = Entity(enabled=False)
        for ring in range(2):
            for i in range(10):
                a = i * math.tau / 10.0
                r = 1.0 + 0.7 * ring
                Entity(parent=self.ripples, model="cube", position=(math.sin(a) * r, 0.006 * ring, math.cos(a) * r),
                       rotation_y=math.degrees(a), scale=(0.52 + 0.3 * ring, 0.03, 0.09),
                       color=color.rgba32(*_FOAM, 225 - 70 * ring), shader=unlit_shader, unlit=True)

    def destroy_all(self) -> None:
        destroy(self.ripples)
        super().destroy_all()

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        super().update(time_s, px, pz, show_ui)
        m = self.monster
        marking = m.alive and not m.removed and bool(getattr(m, "is_winding_up", False))
        _set_enabled(self.ripples, marking)
        if marking:
            mx, mz = m.mark
            ground = farshore.ground_fast(mx, mz)[0] if farshore.is_far(mx) else m.y
            self.ripples.position = (mx, max(ground, TIDE.level if farshore.is_far(mx) else ground) + 0.07, mz)
            k = 0.55 + 0.75 * (m.windup_timer / m.WINDUP_S)  # closing in
            self.ripples.scale = (k, 1.0, k)

    def _animate(self, m: Monster, time_s: float) -> None:
        out = bool(getattr(m, "is_out", False)) or not hasattr(m, "is_out")
        self._sunk += ((0.0 if out else 1.0) - self._sunk) * (0.5 if out else 0.2)
        self.body_pivot.y = -4.6 * self._sunk
        _set_enabled(self.body_pivot, self._sunk < 0.97)
        for i, joint in enumerate(self.rings):
            joint.rotation_x = math.sin(time_s * 2.8 + i * 0.5) * 4.0
            joint.rotation_z = math.cos(time_s * 2.2 + i * 0.6) * 4.0
        gape = 14.0 + 38.0 * (1.0 - self._bite(m)) if m.attack_swing_timer > 0.0 else 26.0 + math.sin(time_s * 4.0) * 8.0
        for jaw in self.jaws:
            jaw.rotation_x = gape
