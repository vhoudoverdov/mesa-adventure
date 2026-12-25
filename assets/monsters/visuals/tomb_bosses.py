"""Sanctum boss rigs. Each boss has its own body plan, unrelated to the species it inherits behaviour from,
and a second-phase reveal at half health:

Sun Pharaoh      a levitating sarcophagus before a sun disc, its crook and flail held by severed hands
Anvil Warden     a four-legged walking furnace carrying an anvil
Petrified Titan  a knuckle-walking ribcage with a fossil beast skull and tombstones in its back
Shattered Sentinel a gaunt empty suit of armour with a broken keep tower for a shoulder
Drowned Captain  a ship's master on a knot of tentacles, swinging an anchor
Profaned Seraph  a masked, legless six-winged effigy
Drowned Abbot    a hooded husk wielding a great silver bell on his staff, swinging a censer
Last Dweller     a huge marked skull on a long neck over eight stilt limbs

Model space: +z is forward, y = 0 is the floor.
"""
from __future__ import annotations

import math

from assets.monsters.visuals._common import (
    Entity,
    Text,
    Vec3,
    _PartBuilder,
    _plate_layer,
    _set_enabled,
    _world_to_plate,
    color,
    destroy,
    unlit_shader,
)


class _SanctumRig(_PartBuilder):
    """Shared plumbing: shadow, name plate, hit-flash/enrage tint, death collapse and the second-phase reveal.

    Subclasses model themselves in `_build` and move in `_animate`.
    """

    HP_Y: float = 3.2
    SHADOW_SZ: float = 1.6
    LABEL_RGB: tuple[int, int, int] = (255, 224, 140)
    FLOATS: bool = False  # floating bosses sink when slain; grounded ones topple

    def __init__(self, monster, world_root, ui_root) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.7 + monster.home_z * 2.3) % 6.28
        self._was_flashing = False
        self._was_enraged = False
        self._last_label = ""
        self._reveals: list[Entity] = []  # shown only in the second phase
        self._build()

        self.shadow = Entity(
            parent=world_root, model="cube", position=(monster.x, monster.y + 0.03, monster.z),
            scale=(self.SHADOW_SZ, 0.03, self.SHADOW_SZ), color=color.rgba32(18, 16, 14, 130),
            shader=unlit_shader, unlit=True,
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.168, 0.016), color=color.rgba32(14, 16, 24, 225), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.162, 0.011), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.60, color=color.rgb32(*self.LABEL_RGB), use_tags=False, enabled=False),
            10,
        )

    def _build(self) -> None:
        raise NotImplementedError

    def _animate(self, t: float, stride: float, swing: float, casting: bool, fury: bool) -> None:
        raise NotImplementedError

    def _group(self, pos=(0.0, 0.0, 0.0), par=None, rot=(0.0, 0.0, 0.0)) -> Entity:
        return Entity(parent=par or self.body_pivot, position=pos, rotation=rot)

    def _glow(self, pos, scale, rgb, par=None, rot=(0, 0, 0)) -> Entity:
        return self._part(pos, scale, rgb, par=par, rot=rot, emissive=True)

    def _reveal(self, par=None) -> Entity:
        grp = self._group(par=par)
        grp.enabled = False
        self._reveals.append(grp)
        return grp

    def destroy_all(self) -> None:
        for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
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
            fall = min(1.0, m.death_timer / 0.6)
            if self.FLOATS:
                self.body_pivot.y = -0.55 * fall
                self.body_pivot.rotation_x = 62.0 * fall
            else:
                self.body_pivot.rotation_x = 80.0 * fall
                self.body_pivot.y = -0.25 * fall
            for ent in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        fury = bool(getattr(m, "second_phase", False))
        for grp in self._reveals:
            _set_enabled(grp, fury)
        casting = max(float(getattr(m, "cast_anim_timer", 0.0)), float(getattr(m, "buff_cast_anim_timer", 0.0))) > 0.0
        swing = 0.0
        if m.attack_swing_timer > 0.0:
            swing = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.32)) * math.pi)
        stride = math.sin(m.walk_phase) * m.speed_ratio
        self._animate(time_s + self._phase, stride, swing, casting, fury)
        self._tint(m)
        self._plate(m, px, pz, show_ui)

    def _tint(self, m) -> None:
        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing == self._was_flashing and enraged == self._was_enraged:
            return
        self._was_flashing = flashing
        self._was_enraged = enraged
        for ent, rgb in self._parts:
            if flashing:
                ent.color = color.rgb32(255, 255, 255)
            elif enraged:
                ent.color = color.rgb32(min(255, int(rgb[0] * 1.15 + 24)), int(rgb[1] * 0.75), int(rgb[2] * 0.75))
            else:
                ent.color = color.rgb32(*rgb)

    def _plate(self, m, px: float, pz: float, show_ui: bool) -> None:
        p2d = None
        if show_ui and (m.x - px) ** 2 + (m.z - pz) ** 2 < 32.0 * 32.0:
            p2d = _world_to_plate(Vec3(m.x, m.y + self.HP_Y, m.z))
        for ent in (self.hp_bg, self.hp_fill, self.label_text):
            _set_enabled(ent, p2d is not None)
        if p2d is None:
            return
        ux, uy = p2d
        ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
        self.hp_bg.position = (ux, uy)
        width = 0.162 * ratio
        self.hp_fill.scale = (max(0.0001, width), 0.011)
        self.hp_fill.position = (ux - (0.162 - width) * 0.5, uy)
        label = f"{m.name}  {m.hp}/{m.max_hp}"
        if label != self._last_label:
            self._last_label = label
            self.label_text.text = label
        self.label_text.position = (ux, uy + 0.024)


class SunPharaohVisual(_SanctumRig):
    HP_Y = 3.35
    SHADOW_SZ = 1.1
    FLOATS = True

    def _build(self) -> None:
        gold, gold_dk = (232, 184, 56), (168, 122, 36)
        lapis, linen, obsidian = (38, 96, 188), (214, 200, 164), (30, 26, 32)
        sun, sun_hot = (255, 190, 50), (255, 236, 140)
        self.hover = self._group()
        h = self.hover

        # Coffin: tapers from a narrow foot to broad shoulders
        for y, w, d, rgb in (
            (0.62, 0.30, 0.30, gold_dk), (0.86, 0.38, 0.34, gold), (1.11, 0.46, 0.38, lapis),
            (1.34, 0.56, 0.42, gold), (1.60, 0.70, 0.46, gold_dk), (1.85, 0.86, 0.44, gold),
        ):
            self._part((0.0, y, 0.0), (w, 0.25, d), rgb, par=h)
        for y, w, z in ((0.74, 0.35, 0.185), (1.22, 0.52, 0.23)):
            self._part((0.0, y, z), (w, 0.05, 0.03), obsidian, par=h)
        # Crossed bindings on the breast
        for side in (-1, 1):
            self._part((0.0, 1.68 + side * 0.004, 0.245 + side * 0.008), (0.66, 0.07, 0.03), lapis, par=h, rot=(0, 0, side * 28.0))
        # Linen streaming from the foot
        self.wraps = []
        for x, z, ln in ((-0.10, 0.06, 0.34), (0.09, -0.04, 0.46), (0.01, 0.10, 0.26)):
            piv = self._group((x, 0.50, z), par=h)
            self._part((0.0, -ln * 0.5, 0.0), (0.07, ln, 0.025), linen, par=piv)
            self.wraps.append(piv)

        # Funerary mask and striped headcloth
        self._part((0.0, 2.21, 0.04), (0.38, 0.44, 0.34), gold, par=h)
        for side in (-1, 1):
            self._glow((side * 0.085, 2.27, 0.222), (0.085, 0.035, 0.02), sun_hot, par=h)
            for i, rgb in enumerate((gold_dk, lapis, gold, lapis, gold)):
                self._part((side * (0.235 + i * 0.022), 2.40 - i * 0.14, -0.02 - i * 0.004), (0.13, 0.135, 0.24 - i * 0.012), rgb, par=h)
        self._part((0.0, 2.47, 0.0), (0.42, 0.11, 0.36), lapis, par=h)
        self._part((0.0, 1.90, 0.245), (0.09, 0.24, 0.07), lapis, par=h)

        # Sun disc behind the shoulders
        self.disc = self._group((0.0, 2.10, -0.36), par=h)
        self._glow((0.0, 0.0, 0.0), (0.96, 0.96, 0.05), sun, par=self.disc)
        self._glow((0.0, 0.0, -0.012), (0.95, 0.95, 0.04), sun, par=self.disc, rot=(0, 0, 45))
        for i in range(8):
            a = i * math.tau / 8.0 + math.tau / 16.0
            self._glow((math.cos(a) * 0.90, math.sin(a) * 0.90, -0.005), (0.40, 0.085, 0.03), sun_hot,
                       par=self.disc, rot=(0, 0, -math.degrees(a)))

        # Severed hands bearing the crook and flail
        self.hand_l = self._group((-0.82, 1.45, 0.26), par=h)
        self.hand_r = self._group((0.82, 1.45, 0.26), par=h)
        for hand in (self.hand_l, self.hand_r):
            self._part((0.0, 0.0, 0.0), (0.20, 0.22, 0.20), linen, par=hand)
            self._part((0.0, -0.17, 0.0), (0.23, 0.09, 0.23), gold, par=hand)
            for i, rgb in enumerate((gold, lapis, gold, lapis, gold, lapis)):
                self._part((0.0, -0.30 + i * 0.20, 0.13), (0.065, 0.20, 0.065), rgb, par=hand)
        self._part((-0.02, 0.93, 0.13), (0.24, 0.07, 0.08), gold, par=self.hand_l)  # crook
        self._part((-0.14, 0.82, 0.13), (0.07, 0.20, 0.06), lapis, par=self.hand_l)
        for dx, ln in ((0.07, 0.34), (0.15, 0.46), (0.23, 0.30)):  # flail strands
            self._part((dx, 0.86 - ln * 0.5, 0.13), (0.045, ln, 0.045), obsidian, par=self.hand_r)
            self._glow((dx, 0.83 - ln, 0.13), (0.085, 0.085, 0.085), sun, par=self.hand_r)
        self._part((0.13, 0.88, 0.13), (0.28, 0.05, 0.06), gold, par=self.hand_r)

        # Second phase: the lid splits on a burning core
        core = self._reveal(par=h)
        self._glow((0.0, 1.44, 0.25), (0.17, 0.82, 0.03), sun_hot, par=core)
        self._glow((0.0, 1.40, 0.272), (0.30, 0.19, 0.022), sun, par=core)
        for side in (-1, 1):
            self._part((side * 0.20, 1.30, 0.31), (0.09, 0.86, 0.05), gold_dk, par=core, rot=(0, 0, side * -13.0))

    def _animate(self, t, stride, swing, casting, fury) -> None:
        self.hover.y = 0.12 + math.sin(t * 1.7) * 0.07
        self.hover.rotation_x = abs(stride) * 9.0
        self.disc.rotation_z = t * (110.0 if fury or casting else 16.0)
        lift = 0.55 if casting else 0.0
        self.hand_l.position = (-0.82, 1.45 + lift + math.sin(t * 2.3) * 0.07, 0.26 + swing * 0.20)
        self.hand_r.position = (0.82 - swing * 0.35, 1.45 + lift + math.sin(t * 2.3 + 2.0) * 0.07, 0.26 + swing * 0.55)
        self.hand_r.rotation_x = swing * 75.0
        self.hand_l.rotation_z = -10.0 - lift * 30.0
        for i, piv in enumerate(self.wraps):
            piv.rotation_x = math.sin(t * 2.6 + i * 1.9) * 12.0 - abs(stride) * 26.0


class AnvilWardenVisual(_SanctumRig):
    HP_Y = 3.00
    SHADOW_SZ = 1.9
    LABEL_RGB = (255, 188, 120)

    def _build(self) -> None:
        iron, iron_dk, steel = (74, 72, 80), (42, 40, 46), (150, 156, 168)
        brass, ember, ember_hot = (188, 132, 58), (255, 112, 30), (255, 212, 96)

        # Four jointed legs splayed from the corners
        self.legs = []
        for sx, sz in ((-1, 1), (1, 1), (-1, -1), (1, -1)):
            hip = self._group((sx * 0.56, 0.86, sz * 0.40))
            self._part((sx * 0.17, 0.02, sz * 0.05), (0.40, 0.22, 0.22), brass, par=hip)
            self._part((sx * 0.37, -0.36, sz * 0.09), (0.19, 0.68, 0.21), iron, par=hip)
            self._part((sx * 0.39, -0.775, sz * 0.11), (0.32, 0.17, 0.36), iron_dk, par=hip)
            self.legs.append((hip, sx * sz))

        # Furnace body with banded corners
        self._part((0.0, 1.10, 0.0), (1.14, 0.80, 0.94), iron)
        self._part((0.0, 0.74, 0.0), (1.22, 0.11, 1.02), brass)
        self._part((0.0, 1.49, 0.0), (1.20, 0.10, 1.00), brass)
        # Mouth and grate
        self.mouth = self._group((0.0, 1.08, 0.48))
        self._glow((0.0, 0.0, 0.0), (0.68, 0.46, 0.04), ember, par=self.mouth)
        self._glow((0.0, -0.09, 0.012), (0.46, 0.22, 0.04), ember_hot, par=self.mouth)
        for x in (-0.21, 0.0, 0.21):
            self._part((x, 1.08, 0.54), (0.055, 0.52, 0.045), iron_dk)
        self._part((0.0, 1.36, 0.51), (0.80, 0.10, 0.10), iron_dk)

        # The anvil it carries: foot, waist, face, tapering horn and square heel
        self._part((0.0, 1.62, -0.05), (0.72, 0.17, 0.56), iron_dk)
        self._part((0.0, 1.80, -0.05), (0.40, 0.22, 0.34), iron_dk)
        self._part((0.0, 2.04, -0.08), (0.62, 0.28, 0.94), steel)
        for i, (w, ht) in enumerate(((0.46, 0.22), (0.32, 0.17), (0.18, 0.12), (0.08, 0.07))):
            self._part((0.0, 2.15 - ht * 0.5, 0.48 + i * 0.17), (w, ht, 0.17), steel)
        self._part((0.0, 2.05, -0.64), (0.46, 0.20, 0.20), steel)

        # Chimneys with rising embers
        self.embers = []
        for side in (-1, 1):
            self._part((side * 0.44, 1.92, -0.40), (0.22, 0.80, 0.22), iron)
            self._part((side * 0.44, 2.36, -0.40), (0.30, 0.12, 0.30), brass)
            for i in range(3):
                e = self._glow((side * 0.44, 2.5 + i * 0.13, -0.40), (0.09, 0.09, 0.09), ember_hot if i == 1 else ember)
                self.embers.append((e, side * 0.44, i / 3.0 + (side + 1) * 0.17))

        # Piston hammer and tongs
        self.hammer = self._group((0.72, 1.36, 0.16))
        self._part((0.12, 0.0, 0.0), (0.26, 0.28, 0.28), brass, par=self.hammer)
        self._part((0.17, 0.0, 0.34), (0.12, 0.17, 0.56), steel, par=self.hammer)
        self._part((0.19, 0.02, 0.76), (0.40, 0.66, 0.38), iron_dk, par=self.hammer)
        self._part((0.19, -0.33, 0.76), (0.46, 0.09, 0.44), steel, par=self.hammer)
        self.tongs = self._group((-0.72, 1.20, 0.20))
        self._part((-0.10, 0.0, 0.02), (0.22, 0.22, 0.24), brass, par=self.tongs)
        for side in (-1, 1):
            self._part((-0.12, side * 0.09, 0.44), (0.08, 0.07, 0.72), iron, par=self.tongs, rot=(side * 7.0, 0, 0))
        self._glow((-0.12, 0.0, 0.82), (0.19, 0.11, 0.19), ember_hot, par=self.tongs)

        # Second phase: the furnace splits its seams
        seams = self._reveal()
        for side in (-1, 1):
            self._glow((side * 0.578, 1.14, 0.10), (0.02, 0.56, 0.07), ember_hot, par=seams)
            self._glow((side * 0.578, 1.02, -0.20), (0.02, 0.07, 0.42), ember, par=seams)
            self._glow((side * 0.44, 2.52, -0.40), (0.17, 0.24, 0.17), ember_hot, par=seams)
        self._glow((0.0, 2.195, -0.08), (0.30, 0.02, 0.62), ember, par=seams)

    def _animate(self, t, stride, swing, casting, fury) -> None:
        for hip, diag in self.legs:
            hip.rotation_x = stride * 20.0 * diag
            hip.y = 0.86 + max(0.0, stride * diag) * 0.07
        self.body_pivot.y = abs(stride) * 0.03 + math.sin(t * (9.0 if fury else 2.4)) * 0.012
        self.mouth.scale = 1.0 + math.sin(t * (13.0 if fury else 6.0)) * (0.09 if fury else 0.04)
        self.hammer.rotation_x = -55.0 if casting else -70.0 * swing + (26.0 if swing > 0.6 else 0.0)
        self.tongs.rotation_y = -10.0 + math.sin(t * 1.9) * 7.0
        for ent, x, offset in self.embers:
            u = (t * (1.3 if fury else 0.6) + offset) % 1.0
            ent.position = (x + math.sin(u * 9.0) * 0.08, 2.46 + u * 0.55, -0.40)
            ent.scale = 0.095 * (1.0 - u) + 0.015


class PetrifiedTitanVisual(_SanctumRig):
    HP_Y = 3.35
    SHADOW_SZ = 2.2
    LABEL_RGB = (255, 232, 188)

    def _build(self) -> None:
        bone, bone_dk, bone_lt = (206, 190, 152), (140, 122, 94), (232, 220, 188)
        stone, stone_dk, hollow = (128, 118, 108), (88, 80, 74), (36, 28, 24)
        amber, amber_hot = (255, 172, 36), (255, 228, 128)

        # Short haunches
        self.haunches = []
        for side in (-1, 1):
            hip = self._group((side * 0.42, 0.66, -0.52))
            self._part((0.0, -0.06, 0.0), (0.36, 0.54, 0.44), stone_dk, par=hip)
            self._part((side * 0.03, -0.53, 0.09), (0.42, 0.24, 0.58), bone_dk, par=hip)
            self.haunches.append((hip, side))

        # Spine climbing from the hips to a high hunch, with open ribs around an amber heart
        for i, (y, z) in enumerate(((0.92, -0.62), (1.28, -0.54), (1.64, -0.42), (1.96, -0.24), (2.14, 0.02), (2.11, 0.30))):
            self._part((0.0, y, z), (0.34 - i * 0.017, 0.30, 0.30), bone if i % 2 else bone_dk)
            self._part((0.0, y + 0.22, z - 0.08), (0.10, 0.24, 0.12), bone_lt, rot=(-30.0 + i * 8.0, 0, 0))
        for i, (y, z, half) in enumerate(((1.80, -0.20, 0.66), (1.86, 0.10, 0.74), (1.78, 0.40, 0.62))):
            for side in (-1, 1):
                self._part((side * half * 0.52, y + 0.16, z), (half * 0.80, 0.12, 0.13), bone, rot=(0, 0, side * 22.0))
                self._part((side * half, y - 0.26, z + 0.006), (0.12, 0.66, 0.13), bone_lt)
                self._part((side * half * 0.70, y - 0.64, z + 0.012), (half * 0.55, 0.11, 0.12), bone_dk, rot=(0, 0, side * -24.0))
        self.heart = self._group((0.0, 1.50, 0.06))
        self._glow((0.0, 0.0, 0.0), (0.42, 0.42, 0.42), amber, par=self.heart, rot=(45, 45, 0))
        self._glow((0.0, 0.0, 0.0), (0.27, 0.27, 0.27), amber_hot, par=self.heart, rot=(0, 20, 45))

        # Tombstones driven into its back
        for x, y, z, ht, tilt in ((-0.42, 2.34, -0.22, 0.66, -16.0), (0.36, 2.48, -0.06, 0.84, 12.0), (0.06, 2.00, -0.66, 0.58, -4.0)):
            stone_piv = self._group((x, y, z), rot=(-22.0, 0, tilt))
            self._part((0.0, 0.0, 0.0), (0.38, ht, 0.13), stone, par=stone_piv)
            self._part((0.0, ht * 0.5 + 0.05, 0.0), (0.26, 0.11, 0.12), stone, par=stone_piv)
            self._part((0.0, ht * 0.12, 0.072), (0.07, ht * 0.46, 0.012), hollow, par=stone_piv)
            self._part((0.0, ht * 0.20, 0.080), (0.20, 0.06, 0.012), hollow, par=stone_piv)

        # Long fossil beast skull slung low in front, with horns and a hinged jaw
        self.skull = self._group((0.0, 1.86, 0.72))
        self._part((0.0, 0.08, 0.02), (0.60, 0.40, 0.42), bone_lt, par=self.skull)
        self._part((0.0, -0.02, 0.38), (0.38, 0.26, 0.38), bone, par=self.skull)
        self._part((0.0, -0.06, 0.62), (0.24, 0.15, 0.16), bone_dk, par=self.skull)
        for side in (-1, 1):
            self._part((side * 0.17, 0.11, 0.235), (0.17, 0.14, 0.03), hollow, par=self.skull)
            self._glow((side * 0.17, 0.11, 0.254), (0.075, 0.065, 0.02), amber_hot, par=self.skull)
            self._part((side * 0.44, 0.20, -0.04), (0.34, 0.16, 0.16), bone_dk, par=self.skull, rot=(0, 0, side * -18.0))
            self._part((side * 0.62, 0.44, 0.04), (0.12, 0.40, 0.12), bone, par=self.skull, rot=(16, 0, side * 14.0))
            for i in range(3):
                self._part((side * 0.145, -0.19, 0.265 + i * 0.13), (0.045, 0.10, 0.05), bone_lt, par=self.skull)
        self.jaw = self._group((0.0, -0.16, 0.10), par=self.skull)
        self._part((0.0, -0.13, 0.26), (0.34, 0.09, 0.56), bone_dk, par=self.jaw)

        # Knuckle-walking arms ending in grave-rubble fists
        self.arms = []
        for side in (-1, 1):
            arm = self._group((side * 0.86, 1.92, 0.20))
            self._part((side * 0.05, -0.02, 0.0), (0.44, 0.40, 0.46), stone_dk, par=arm)
            self._part((side * 0.22, -0.55, 0.08), (0.22, 0.82, 0.24), bone, par=arm, rot=(-6, 0, side * -11.0))
            self._part((side * 0.34, -1.15, 0.20), (0.34, 0.66, 0.36), bone_dk, par=arm, rot=(-12, 0, 0))
            self._part((side * 0.35, -1.66, 0.30), (0.62, 0.50, 0.64), stone, par=arm)
            for dx in (-0.19, 0.01, 0.21):
                self._part((side * 0.35 + dx, -1.79, 0.67), (0.16, 0.22, 0.14), bone_lt, par=arm)
            self.arms.append((arm, side))

        # Second phase: the heart bursts into shards
        burst = self._reveal()
        for i in range(6):
            a = i * math.tau / 6.0
            self._glow((math.cos(a) * 0.46, 1.50 + math.sin(a) * 0.40, 0.14), (0.09, 0.24, 0.09), amber_hot,
                       par=burst, rot=(0, 0, 90.0 - math.degrees(a)))

    def _animate(self, t, stride, swing, casting, fury) -> None:
        for arm, side in self.arms:
            raise_up = -115.0 if casting else -78.0 * swing
            arm.rotation_x = raise_up + stride * side * 17.0
        for hip, side in self.haunches:
            hip.rotation_x = -stride * side * 22.0
        self.body_pivot.y = abs(stride) * 0.07
        self.body_pivot.rotation_z = stride * 3.0
        self.heart.scale = 1.0 + (math.sin(t * 9.0) * 0.20 + 0.18 if fury else math.sin(t * 2.2) * 0.07)
        self.jaw.rotation_x = 34.0 if (casting or swing > 0.0) else (18.0 + math.sin(t * 7.0) * 8.0 if fury else 3.0)
        self.skull.rotation_y = math.sin(t * 0.9) * 9.0


class ShatteredSentinelVisual(_SanctumRig):
    HP_Y = 3.65
    SHADOW_SZ = 1.4
    LABEL_RGB = (255, 164, 140)

    def _build(self) -> None:
        plate, plate_dk, plate_lt = (70, 72, 84), (40, 40, 50), (122, 124, 136)
        stone, stone_dk, mortar = (146, 138, 124), (104, 98, 90), (178, 170, 154)
        cloth, rust, wood = (128, 34, 36), (132, 80, 48), (82, 58, 40)
        ember, ember_hot = (255, 78, 30), (255, 176, 80)

        # Stilted armoured legs
        self.legs = []
        for side in (-1, 1):
            hip = self._group((side * 0.21, 1.26, 0.0))
            self._part((0.0, -0.30, 0.0), (0.18, 0.62, 0.20), plate, par=hip)
            self._part((0.0, -0.66, 0.02), (0.25, 0.17, 0.26), plate_lt, par=hip)
            self._part((0.0, -0.96, 0.0), (0.16, 0.50, 0.18), plate_dk, par=hip)
            self._part((0.0, -1.20, 0.09), (0.23, 0.12, 0.40), plate, par=hip)
            self.legs.append((hip, side))

        # Wasp waist under a broad cuirass
        self._part((0.0, 1.32, 0.0), (0.44, 0.20, 0.28), plate_dk)
        self._part((0.0, 1.52, 0.0), (0.24, 0.24, 0.18), rust)
        self._part((0.0, 1.90, 0.0), (0.66, 0.56, 0.40), plate)
        self._part((0.0, 2.21, 0.0), (0.76, 0.12, 0.44), plate_lt)
        self._part((0.0, 1.86, 0.21), (0.10, 0.44, 0.04), plate_lt)
        for i, x in enumerate((-0.16, 0.0, 0.16)):  # tassets of torn cloth
            self._part((x, 1.02 - (i % 2) * 0.10, 0.17 + i * 0.006), (0.15, 0.48 + (i % 2) * 0.20, 0.03), cloth)

        # Great helm with a burning eye slit (no crown)
        self.head = self._group((0.0, 2.50, 0.02))
        self._part((0.0, 0.02, 0.0), (0.36, 0.44, 0.38), plate_dk, par=self.head)
        self._part((0.0, 0.27, 0.0), (0.28, 0.08, 0.30), plate, par=self.head)
        self._part((0.0, -0.03, 0.198), (0.07, 0.30, 0.025), plate_lt, par=self.head)
        for side in (-1, 1):
            self._glow((side * 0.095, 0.07, 0.195), (0.12, 0.045, 0.02), ember, par=self.head)

        # Left shoulder: a broken keep tower, lit window and merlons
        tx = -0.64
        self._part((tx, 2.24, -0.02), (0.54, 0.34, 0.54), stone_dk)
        self._part((tx - 0.02, 2.52, -0.02), (0.48, 0.24, 0.48), stone)
        self._part((tx - 0.02, 2.66, -0.02), (0.56, 0.08, 0.56), mortar)
        for dx, dz, ht in ((-0.20, -0.20, 0.34), (0.19, -0.19, 0.20), (-0.19, 0.19, 0.18)):
            self._part((tx - 0.02 + dx, 2.70 + ht * 0.5, -0.02 + dz), (0.15, ht, 0.15), stone)
        self._glow((tx - 0.02, 2.51, 0.228), (0.09, 0.15, 0.02), ember_hot)
        # Right shoulder: a spiked pauldron
        self._part((0.50, 2.20, 0.0), (0.34, 0.24, 0.46), plate_lt)
        self._part((0.62, 2.40, 0.0), (0.09, 0.30, 0.09), rust, rot=(0, 0, 32))

        # War banner standing from the back
        self._part((0.26, 2.40, -0.32), (0.06, 1.80, 0.06), wood)
        self._part((0.54, 3.22, -0.32), (0.66, 0.05, 0.05), wood)
        self.banner = self._group((0.57, 3.19, -0.32))
        self._part((0.0, -0.30, 0.0), (0.52, 0.56, 0.025), cloth, par=self.banner)
        self._part((-0.15, -0.70, 0.0), (0.18, 0.26, 0.022), cloth, par=self.banner)
        self._part((0.17, -0.64, 0.0), (0.14, 0.14, 0.022), cloth, par=self.banner)
        self._part((0.0, -0.28, 0.02), (0.17, 0.17, 0.012), plate_dk, par=self.banner, rot=(0, 0, 45))

        # Tower-arm drags; sword-arm swings a snapped greatsword
        self.arm_l = self._group((-0.56, 2.06, 0.0))
        self._part((-0.08, -0.34, 0.0), (0.17, 0.62, 0.19), plate_dk, par=self.arm_l)
        self._part((-0.10, -0.86, 0.04), (0.28, 0.46, 0.30), stone_dk, par=self.arm_l)
        self.arm_r = self._group((0.52, 2.06, 0.0))
        self._part((0.07, -0.34, 0.0), (0.15, 0.62, 0.19), plate, par=self.arm_r)
        self._part((0.09, -0.78, 0.08), (0.22, 0.28, 0.24), plate_dk, par=self.arm_r)
        sword = self._group((0.09, -0.80, 0.24), par=self.arm_r, rot=(34, 0, 0))
        self._part((0.0, 0.0, -0.12), (0.075, 0.09, 0.42), wood, par=sword)
        self._part((0.0, 0.0, 0.12), (0.52, 0.11, 0.09), rust, par=sword)
        self._part((0.0, 0.0, 0.70), (0.24, 0.055, 1.08), plate_lt, par=sword)
        self._part((-0.055, 0.0, 1.33), (0.12, 0.05, 0.22), plate_lt, par=sword)
        self._part((0.0, 0.031, 0.62), (0.05, 0.012, 0.80), rust, par=sword)

        # Second phase: the empty armour burns from inside
        fire = self._reveal()
        self._glow((-0.17, 1.90, 0.208), (0.07, 0.36, 0.02), ember, par=fire, rot=(0, 0, 24))
        self._glow((0.17, 1.83, 0.208), (0.06, 0.30, 0.018), ember, par=fire, rot=(0, 0, -31))
        head_fire = self._reveal(par=self.head)
        self.flames = []
        for dx, ht in ((-0.11, 0.24), (0.0, 0.36), (0.11, 0.20)):
            flame = self._glow((dx, 0.30 + ht * 0.5, 0.0), (0.09, ht, 0.09), ember_hot if dx == 0.0 else ember, par=head_fire)
            self.flames.append((flame, ht))

    def _animate(self, t, stride, swing, casting, fury) -> None:
        for hip, side in self.legs:
            hip.rotation_x = stride * side * 24.0
        self.body_pivot.y = abs(stride) * 0.05
        self.body_pivot.rotation_z = stride * 3.5
        self.head.rotation_y = math.sin(t * 0.7) * 16.0
        self.banner.rotation_x = math.sin(t * 2.1) * 9.0 - abs(stride) * 18.0
        self.arm_l.rotation_x = -110.0 if casting else -stride * 18.0
        self.arm_r.rotation_x = -110.0 if casting else (-130.0 + 150.0 * (1.0 - swing) if swing > 0.0 else stride * 14.0)
        for i, (flame, ht) in enumerate(self.flames):
            flame.scale_y = ht * (1.0 + math.sin(t * 11.0 + i * 2.0) * 0.35)


class DrownedCaptainVisual(_SanctumRig):
    HP_Y = 3.15
    SHADOW_SZ = 1.9
    LABEL_RGB = (150, 244, 222)

    def _build(self) -> None:
        coat, coat_dk, gold = (32, 58, 96), (22, 38, 66), (214, 172, 66)
        flesh, flesh_dk, sucker = (86, 150, 132), (56, 110, 100), (196, 214, 188)
        iron, iron_dk, barnacle = (110, 116, 122), (62, 68, 76), (204, 196, 170)
        ghost = (96, 255, 214)

        # A knot of tentacles in place of legs
        self.tentacles = []
        for i in range(7):
            a = i * math.tau / 7.0 + 0.22
            base = self._group((math.sin(a) * 0.24, 0.72, math.cos(a) * 0.24), rot=(0, math.degrees(a), 0))
            bend = self._group(par=base)
            rgb = flesh if i % 2 else flesh_dk
            self._part((0.0, -0.17, 0.14), (0.24, 0.26, 0.38), rgb, par=bend, rot=(42, 0, 0))
            self._part((0.0, -0.47, 0.42), (0.18, 0.18, 0.40), rgb, par=bend, rot=(36, 0, 0))
            tip = self._group((0.0, -0.61, 0.60), par=bend)
            self._part((0.0, 0.0, 0.14), (0.13, 0.11, 0.32), rgb, par=tip)
            self._part((0.0, 0.07, 0.33), (0.09, 0.15, 0.09), rgb, par=tip)
            self._part((0.0, -0.062, 0.14), (0.08, 0.02, 0.24), sucker, par=tip)
            self.tentacles.append((bend, tip, i))
        self._part((0.0, 0.76, 0.0), (0.56, 0.34, 0.50), flesh_dk)

        # Greatcoat, epaulettes and buttons
        self._part((0.0, 1.03, -0.02), (0.68, 0.24, 0.50), coat_dk)
        self._part((0.0, 1.45, 0.0), (0.60, 0.64, 0.40), coat)
        for side in (-1, 1):
            self._part((side * 0.15, 1.50, 0.21), (0.10, 0.52, 0.025), gold, rot=(0, 0, side * 9.0))
            self._part((side * 0.40, 1.78, 0.0), (0.26, 0.09, 0.34), gold)
            self._part((side * 0.50, 1.68, 0.0), (0.05, 0.14, 0.26), gold)
        for y in (1.30, 1.46, 1.62):
            self._part((0.0, y, 0.212), (0.06, 0.06, 0.025), gold)
        self._part((0.0, 1.85, -0.22), (0.50, 0.26, 0.09), coat_dk)  # standing collar

        # Head, tentacle beard and tricorn
        self.head = self._group((0.0, 2.02, 0.03))
        self._part((0.0, 0.02, 0.0), (0.36, 0.34, 0.34), flesh, par=self.head)
        self._glow((-0.09, 0.07, 0.178), (0.085, 0.075, 0.02), ghost, par=self.head)
        self._part((0.09, 0.07, 0.178), (0.11, 0.10, 0.02), iron_dk, par=self.head)
        self.beard = []
        for i, x in enumerate((-0.13, -0.045, 0.04, 0.125)):
            piv = self._group((x, -0.11, 0.17), par=self.head)
            ln = 0.34 if i in (1, 2) else 0.25
            self._part((0.0, -ln * 0.5, 0.0), (0.07, ln, 0.07), flesh_dk, par=piv)
            self.beard.append(piv)
        self._part((0.0, 0.23, -0.01), (0.66, 0.07, 0.56), coat_dk, par=self.head)
        self._part((0.0, 0.34, -0.03), (0.40, 0.18, 0.36), coat_dk, par=self.head)
        for side in (-1, 1):
            self._part((side * 0.31, 0.32, -0.02), (0.07, 0.17, 0.44), coat_dk, par=self.head, rot=(0, 0, side * 20.0))
        self._part((0.0, 0.33, 0.162), (0.12, 0.10, 0.02), barnacle, par=self.head)

        # Barnacle crust
        for pos, sc in (((-0.30, 1.62, 0.16), 0.11), ((-0.33, 1.50, 0.10), 0.08), ((0.24, 1.22, 0.20), 0.09)):
            self._part(pos, (sc, sc, sc), barnacle, rot=(20, 30, 15))

        # Right arm: a ship's anchor. Left arm: a drowned lantern.
        self.arm_r = self._group((0.46, 1.70, 0.02))
        self._part((0.07, -0.30, 0.0), (0.18, 0.56, 0.20), coat, par=self.arm_r)
        self._part((0.08, -0.62, 0.05), (0.13, 0.16, 0.21), flesh, par=self.arm_r)
        anchor = self._group((0.14, -0.64, 0.18), par=self.arm_r)
        self._part((0.0, -0.10, 0.0), (0.11, 1.28, 0.11), iron, par=anchor)
        self._part((0.0, 0.42, 0.0), (0.52, 0.09, 0.09), iron_dk, par=anchor)
        self._part((0.0, 0.63, 0.0), (0.24, 0.20, 0.08), iron_dk, par=anchor)
        self._part((0.0, -0.76, 0.0), (0.72, 0.13, 0.13), iron_dk, par=anchor)
        for side in (-1, 1):
            self._part((side * 0.37, -0.61, 0.0), (0.12, 0.30, 0.12), iron, par=anchor, rot=(0, 0, side * -18.0))
            self._part((side * 0.43, -0.43, 0.0), (0.21, 0.13, 0.09), iron, par=anchor, rot=(0, 0, side * -30.0))
        self.arm_l = self._group((-0.46, 1.70, 0.02))
        self._part((-0.07, -0.30, 0.0), (0.18, 0.56, 0.20), coat, par=self.arm_l)
        self._part((-0.08, -0.63, 0.06), (0.14, 0.14, 0.19), flesh, par=self.arm_l)
        self._part((-0.08, -0.76, 0.12), (0.035, 0.18, 0.035), iron, par=self.arm_l)
        self.lamp = self._group((-0.08, -0.98, 0.12), par=self.arm_l)
        self._glow((0.0, 0.0, 0.0), (0.18, 0.22, 0.18), ghost, par=self.lamp)
        for y in (-0.13, 0.13):
            self._part((0.0, y, 0.0), (0.24, 0.05, 0.24), iron_dk, par=self.lamp)

        # Second phase: the tide wakes in him
        tide = self._reveal()
        for i in range(8):
            a = i * math.tau / 8.0
            self._glow((math.sin(a) * 1.02, 0.14, math.cos(a) * 1.02), (0.10, 0.22, 0.10), ghost, par=tide, rot=(0, math.degrees(a), 0))
        self.tide = tide
        self._glow((0.09, 0.07, 0.192), (0.075, 0.065, 0.02), ghost, par=self._reveal(par=self.head))

    def _animate(self, t, stride, swing, casting, fury) -> None:
        rate = 6.0 if fury else 2.4
        amp = 15.0 if fury else 7.0
        for bend, tip, i in self.tentacles:
            wave = math.sin(t * rate + i * 1.3)
            bend.rotation_x = wave * amp * 0.5 - abs(stride) * 8.0 * (1 if i % 2 else -1)
            tip.rotation_x = math.sin(t * rate + i * 1.3 + 1.6) * amp * 1.6
            tip.rotation_y = wave * amp
        self.body_pivot.y = math.sin(t * 1.8) * 0.035 + abs(stride) * 0.05
        for i, piv in enumerate(self.beard):
            piv.rotation_x = math.sin(t * rate * 0.8 + i) * 11.0
        self.arm_r.rotation_x = -140.0 if casting else -115.0 * swing + stride * 10.0
        self.arm_l.rotation_x = -95.0 if casting else -20.0 - stride * 10.0
        self.lamp.rotation_x = -self.arm_l.rotation_x + math.sin(t * 2.0) * 9.0
        self.head.rotation_z = math.sin(t * 1.1) * 4.0
        self.tide.rotation_y = t * 90.0


class ProfanedSeraphVisual(_SanctumRig):
    HP_Y = 3.55
    SHADOW_SZ = 1.1
    FLOATS = True
    LABEL_RGB = (216, 170, 255)

    def _build(self) -> None:
        robe, robe_dk, ash = (60, 36, 80), (36, 22, 50), (150, 142, 160)
        porcelain, ink, gilt = (236, 230, 220), (24, 16, 30), (178, 140, 70)
        pitch = (14, 11, 18)
        violet, violet_hot = (184, 84, 255), (232, 180, 255)
        self.hover = self._group()
        h = self.hover

        # Legless robe tapering to a point
        for y, w, d in ((0.56, 0.07, 0.07), (0.78, 0.16, 0.14), (1.04, 0.28, 0.22), (1.32, 0.40, 0.28)):
            self._part((0.0, y, 0.0), (w, 0.28, d), robe_dk, par=h)
        self._part((0.0, 1.60, 0.0), (0.44, 0.30, 0.30), robe, par=h)
        self._part((0.0, 1.93, 0.0), (0.56, 0.38, 0.34), robe, par=h)
        self._part((0.0, 1.47, 0.166), (0.09, 0.90, 0.025), gilt, par=h)
        self._glow((0.0, 1.93, 0.18), (0.14, 0.09, 0.02), violet, par=h)  # the eye in its breast
        self._part((0.0, 1.93, 0.195), (0.035, 0.075, 0.015), ink, par=h)

        # Porcelain mask under a cowl, weeping ink
        self.head = self._group((0.0, 2.38, 0.04), par=h)
        self._part((0.0, 0.03, -0.09), (0.40, 0.46, 0.22), robe_dk, par=self.head)
        self.mask = []
        for side in (-1, 1):
            half = self._group((side * 0.082, 0.0, 0.07), par=self.head)
            self._part((0.0, 0.0, 0.0), (0.16, 0.40, 0.09), porcelain, par=half)
            self._part((0.0, 0.06, 0.05), (0.085, 0.032, 0.02), ink, par=half)
            self._part((side * -0.008, -0.05, 0.052), (0.022, 0.19, 0.016), ink, par=half)
            self.mask.append((half, side))

        # Three pairs of bladed wings
        self.wings = []
        for tier, (y, lift, length, rgb) in enumerate(((2.16, 38.0, 1.30, robe_dk), (1.86, 4.0, 1.10, robe), (1.56, -34.0, 0.82, pitch))):
            for side in (-1, 1):
                wing = self._group((side * 0.22, y, -0.20 - tier * 0.03), par=h, rot=(0, 0, -side * lift))
                self._part((side * length * 0.50, 0.03, 0.0), (length, 0.10, 0.09), rgb, par=wing)
                for i in range(5):
                    u = 0.24 + i * 0.185
                    ln = 0.26 + i * 0.085
                    self._part((side * length * u, -ln * 0.5, -0.012 - i * 0.003), (length * 0.15, ln, 0.035),
                               pitch if i == 4 else rgb, par=wing, rot=(0, 0, side * -i * 4.0))
                self._glow((side * length * 0.62, 0.03, 0.055), (0.085, 0.055, 0.02), violet, par=wing)
                self.wings.append((wing, side, lift, tier))

        # Long thin arms with talons
        self.arms = []
        for side in (-1, 1):
            arm = self._group((side * 0.34, 2.02, 0.02), par=h)
            self._part((side * 0.09, -0.26, 0.0), (0.10, 0.54, 0.11), robe, par=arm, rot=(0, 0, side * -18.0))
            self._part((side * 0.18, -0.72, 0.06), (0.07, 0.50, 0.08), ash, par=arm, rot=(-12, 0, 0))
            for dx in (-0.05, 0.0, 0.05):
                self._part((side * 0.18 + dx, -1.07, 0.12), (0.028, 0.22, 0.03), ink, par=arm, rot=(-18, 0, dx * -180.0))
            self.arms.append((arm, side))

        # Second phase: the mask cracks open on violet fire
        fire = self._reveal(par=self.head)
        self._glow((0.0, 0.0, 0.075), (0.09, 0.42, 0.06), violet_hot, par=fire)
        shards = self._reveal(par=h)
        for i in range(7):
            a = math.pi * (0.08 + i * 0.14)
            self._glow((math.cos(a) * 0.78, 2.46 + math.sin(a) * 0.55, -0.34), (0.06, 0.26, 0.04), violet,
                       par=shards, rot=(0, 0, 90.0 - math.degrees(a)))

    def _animate(self, t, stride, swing, casting, fury) -> None:
        self.hover.y = 0.16 + math.sin(t * 1.5) * 0.09
        self.hover.rotation_x = abs(stride) * 12.0
        beat = math.sin(t * (7.0 if fury else 2.2))
        for wing, side, lift, tier in self.wings:
            spread = 16.0 if (casting or fury) else 0.0
            wing.rotation_z = -side * (lift + beat * (12.0 - tier * 2.0) + (spread if tier == 0 else spread * 0.4))
            wing.rotation_y = side * (10.0 + beat * 8.0)
        for half, side in self.mask:
            half.x = side * (0.135 if fury else 0.082)
        for arm, side in self.arms:
            arm.rotation_x = -130.0 if casting else -92.0 * swing - 8.0
            arm.rotation_z = -side * (38.0 if casting else 6.0)
        self.head.rotation_z = math.sin(t * 0.8) * 9.0


class DrownedAbbotVisual(_SanctumRig):
    HP_Y = 3.90
    SHADOW_SZ = 1.7
    LABEL_RGB = (150, 220, 232)

    def _build(self) -> None:
        habit, habit_dk, cord = (50, 76, 74), (32, 50, 52), (168, 150, 108)
        silver, silver_dk, gold = (94, 100, 112), (64, 68, 80), (240, 190, 62)
        bronze, bronze_dk = (164, 122, 62), (108, 80, 46)  # the censer
        flesh, kelp, void = (138, 164, 156), (44, 104, 62), (12, 18, 20)
        tide, tide_hot = (84, 222, 232), (188, 252, 255)

        # Trailing habit, no feet
        for y, w, d, rgb in ((0.14, 0.98, 0.86, habit_dk), (0.42, 0.82, 0.72, habit), (0.72, 0.68, 0.60, habit), (1.04, 0.58, 0.50, habit)):
            self._part((0.0, y, 0.04), (w, 0.32, d), rgb)
        self._part((0.0, 1.06, 0.305), (0.60, 0.09, 0.03), cord)
        self._part((0.13, 0.76, 0.352), (0.06, 0.52, 0.025), cord)

        # Hunched back and a deep, empty hood
        self._part((0.0, 1.42, 0.14), (0.66, 0.50, 0.50), habit, rot=(24, 0, 0))
        self.head = self._group((0.0, 1.70, 0.50))
        self._part((0.0, 0.02, -0.04), (0.46, 0.44, 0.40), habit_dk, par=self.head)
        self._part((0.0, -0.01, 0.165), (0.30, 0.30, 0.025), void, par=self.head)
        self._part((0.0, 0.215, 0.14), (0.50, 0.09, 0.16), habit, par=self.head)
        for side in (-1, 1):
            self._part((side * 0.195, -0.01, 0.15), (0.09, 0.36, 0.12), habit, par=self.head)

        # Kelp hanging from the shoulders
        self.kelp = []
        for x, y, z, ln, par in ((-0.42, 1.62, 0.24, 0.70, self.body_pivot), (0.40, 1.60, 0.30, 0.44, self.body_pivot)):
            piv = self._group((x, y, z), par=par)
            self._part((0.0, -ln * 0.5, 0.0), (0.08, ln, 0.035), kelp, par=piv)
            self.kelp.append(piv)

        # Staff arm and censer arm
        self.arm_l = self._group((-0.42, 1.52, 0.26))
        self._part((-0.10, -0.24, 0.06), (0.22, 0.52, 0.24), habit_dk, par=self.arm_l)
        self._part((-0.12, -0.54, 0.14), (0.14, 0.14, 0.15), flesh, par=self.arm_l)
        # A long staff crowned with the great silver bell
        self._part((-0.14, 0.09, 0.22), (0.085, 2.80, 0.085), cord, par=self.arm_l)
        self._part((-0.14, -1.33, 0.22), (0.13, 0.11, 0.13), gold, par=self.arm_l)
        self._part((-0.14, 0.70, 0.22), (0.15, 0.09, 0.15), gold, par=self.arm_l)
        self.bell = self._group((-0.14, 1.78, 0.22), par=self.arm_l)
        self.bell.scale = 0.80
        self._part((0.0, 0.07, 0.0), (0.14, 0.20, 0.14), gold, par=self.bell)
        self._part((0.0, -0.13, 0.0), (0.50, 0.22, 0.50), silver, par=self.bell)
        self._part((0.0, -0.26, 0.0), (0.56, 0.06, 0.56), gold, par=self.bell)
        self._part((0.0, -0.53, 0.0), (0.68, 0.50, 0.68), silver, par=self.bell)
        self._part((0.0, -0.50, 0.0), (0.72, 0.07, 0.72), gold, par=self.bell)
        self._part((0.0, -0.87, 0.0), (0.90, 0.20, 0.90), silver_dk, par=self.bell)
        self._part((0.0, -1.03, 0.0), (1.02, 0.13, 1.02), gold, par=self.bell)
        for side in (-1, 1):  # gilt studs front and back
            for x in (-0.22, 0.22):
                self._part((x, -0.70, side * 0.345), (0.07, 0.07, 0.02), gold, par=self.bell)
        self.arm_r = self._group((0.42, 1.52, 0.26))
        self._part((0.10, -0.22, 0.10), (0.22, 0.48, 0.24), habit_dk, par=self.arm_r, rot=(-24, 0, 0))
        self._part((0.12, -0.46, 0.26), (0.14, 0.14, 0.15), flesh, par=self.arm_r)
        self.censer = self._group((0.12, -0.50, 0.32), par=self.arm_r)
        for i in range(4):
            self._part((0.0, -0.08 - i * 0.12, 0.0), (0.035, 0.085, 0.035), bronze_dk, par=self.censer)
        self._part((0.0, -0.64, 0.0), (0.28, 0.20, 0.28), bronze, par=self.censer)
        self._glow((0.0, -0.64, 0.0), (0.295, 0.06, 0.20), tide, par=self.censer)
        self._part((0.0, -0.50, 0.0), (0.18, 0.09, 0.18), bronze_dk, par=self.censer)

        # Second phase: the bell tolls, its cracks alight
        toll = self._reveal(par=self.bell)
        for x, y, ln, rz in ((0.10, -0.62, 0.20, 24.0), (0.03, -0.78, 0.18, -28.0)):
            self._glow((x, y, 0.468), (0.038, ln, 0.012), tide_hot, par=toll, rot=(0, 0, rz))
        for x, rz in ((-0.18, 18.0), (0.20, -22.0)):
            self._glow((x, -0.42, 0.368), (0.05, 0.26, 0.014), tide_hot, par=toll, rot=(0, 0, rz))
        rings = self._reveal()
        self.ripples = []
        for i in range(8):
            a = i * math.tau / 8.0
            self.ripples.append((self._glow((0.0, 0.08, 0.0), (0.30, 0.05, 0.08), tide, par=rings, rot=(0, math.degrees(a), 0)), a))

    def _animate(self, t, stride, swing, casting, fury) -> None:
        self.body_pivot.y = abs(stride) * 0.035
        self.body_pivot.rotation_z = stride * 3.0
        self.bell.rotation_z = math.sin(t * (7.0 if fury else 1.2)) * (7.0 if fury else 1.5)
        # The belled staff is his weapon: he hoists it to cast and brings it down to strike
        self.arm_l.rotation_x = -18.0 if casting else 62.0 * swing + stride * 6.0
        self.arm_l.rotation_z = 8.0 if casting else 0.0
        self.arm_r.rotation_x = -105.0 if casting else -35.0 * swing - 6.0
        self.censer.rotation_x = -self.arm_r.rotation_x + math.sin(t * 2.6) * 20.0
        self.head.rotation_y = math.sin(t * 0.6) * 14.0
        for i, piv in enumerate(self.kelp):
            piv.rotation_x = math.sin(t * 1.7 + i * 1.4) * 10.0
        reach = 0.75 + (t * 0.9) % 1.0 * 0.85
        for ripple, a in self.ripples:
            ripple.position = (math.sin(a) * reach, 0.08, math.cos(a) * reach)


class LastDwellerVisual(_SanctumRig):
    HP_Y = 4.05
    SHADOW_SZ = 2.3
    LABEL_RGB = (176, 230, 255)

    def _build(self) -> None:
        hide, hide_dk, sinew = (34, 44, 46), (18, 24, 28), (70, 88, 86)
        pale, pale_dk, maw = (208, 214, 202), (150, 160, 152), (6, 8, 10)
        bone, bone_mid, bone_dk = (232, 224, 202), (196, 184, 158), (146, 134, 112)
        fang, mark, soot = (246, 242, 228), (42, 148, 150), (34, 30, 34)
        eye, eye_hot = (140, 208, 255), (222, 244, 255)

        # Eight stilt limbs arching high above a slung body
        self.legs = []
        for i, yaw in enumerate((34.0, 72.0, 112.0, 148.0, -34.0, -72.0, -112.0, -148.0)):
            base = self._group((math.sin(math.radians(yaw)) * 0.28, 0.98, math.cos(math.radians(yaw)) * 0.34), rot=(0, yaw, 0))
            swing = self._group(par=base)
            knee_y = 0.86 if i % 4 in (1, 2) else 0.64
            self._part((0.0, knee_y * 0.5, 0.30), (0.12, 0.12, math.hypot(knee_y, 0.60)), hide,
                       par=swing, rot=(-math.degrees(math.atan2(knee_y, 0.60)), 0, 0))
            self._part((0.0, knee_y, 0.60), (0.17, 0.17, 0.17), maw, par=swing)
            drop = knee_y + 0.98
            self._part((0.0, knee_y - drop * 0.5, 0.79), (0.085, math.hypot(drop, 0.38), 0.085), hide_dk,
                       par=swing, rot=(-math.degrees(math.atan2(0.38, drop)), 0, 0))
            self._part((0.0, -0.93, 0.98), (0.09, 0.10, 0.20), pale_dk, par=swing)
            self.legs.append((swing, i))

        # Slung abdomen
        self.torso = self._group((0.0, 0.98, -0.10))
        self._part((0.0, 0.0, 0.0), (0.66, 0.50, 0.78), hide, par=self.torso)
        self._part((0.0, 0.14, -0.50), (0.50, 0.46, 0.34), hide_dk, par=self.torso)
        self._part((0.0, 0.02, 0.42), (0.46, 0.38, 0.14), sinew, par=self.torso)
        for i in range(5):
            self._part((0.0, 0.31 + (0.05 if i < 2 else 0.0), -0.52 + i * 0.19), (0.10, 0.20, 0.09), pale_dk,
                       par=self.torso, rot=(-28.0, 0, 0))

        # Long segmented neck ending in a pale face
        self.neck = []
        parent = self._group((0.0, 1.14, 0.30))
        for i, rz in enumerate((24.0, 8.0, -14.0, -20.0)):
            seg = self._group(par=parent, rot=(rz, 0, 0))
            self._part((0.0, 0.20, 0.0), (0.27 - i * 0.015, 0.44, 0.27 - i * 0.015), hide if i % 2 else sinew, par=seg)
            self.neck.append((seg, rz))
            parent = self._group((0.0, 0.40, 0.0), par=seg)
        # A huge skull, daubed with the marks of the dead below
        self.face = self._group((0.0, 0.34, 0.12), par=parent)
        f = self.face
        self._part((0.0, 0.12, 0.0), (0.98, 0.80, 0.86), bone, par=f)          # cranium
        self._part((0.0, 0.58, -0.03), (0.78, 0.18, 0.70), bone_mid, par=f)    # crown of the dome
        self._part((0.0, 0.14, -0.40), (0.80, 0.60, 0.20), bone_mid, par=f)    # occiput
        self._part((0.0, 0.29, 0.38), (1.04, 0.16, 0.24), bone, par=f)         # brow ridge
        self._part((0.0, -0.11, 0.19), (1.02, 0.26, 0.50), bone_mid, par=f)    # cheeks
        for side in (-1, 1):
            self._part((side * 0.50, 0.12, 0.08), (0.08, 0.36, 0.38), bone_dk, par=f)
            self._part((side * 0.40, -0.15, 0.40), (0.20, 0.20, 0.20), bone, par=f)
            self._part((side * 0.23, 0.10, 0.44), (0.28, 0.25, 0.08), maw, par=f)      # socket
            self._glow((side * 0.23, 0.09, 0.488), (0.11, 0.10, 0.03), eye_hot, par=f)
        self._part((0.0, -0.08, 0.45), (0.13, 0.18, 0.07), maw, par=f)         # nasal pit
        self._part((0.0, -0.29, 0.30), (0.62, 0.20, 0.40), bone, par=f)        # upper jaw
        self._part((0.0, -0.37, 0.21), (0.52, 0.09, 0.34), maw, par=f)
        for tx in (-0.22, -0.11, 0.0, 0.11, 0.22):
            ht = 0.17 if abs(tx) > 0.2 else 0.10
            self._part((tx, -0.39 - ht * 0.5 + 0.02, 0.45), (0.07, ht, 0.07), fang, par=f)
        self.jaw = self._group((0.0, -0.36, -0.05), par=f)
        self._part((0.0, -0.20, 0.27), (0.60, 0.15, 0.48), bone_mid, par=self.jaw)
        for side in (-1, 1):
            self._part((side * 0.28, -0.06, 0.07), (0.10, 0.28, 0.16), bone_dk, par=self.jaw)
        for tx in (-0.17, -0.055, 0.055, 0.17):
            self._part((tx, -0.10, 0.47), (0.06, 0.09, 0.06), fang, par=self.jaw)

        # Markings: a lidded third socket, teal war-paint and stitched sutures
        self._part((0.0, 0.47, 0.437), (0.17, 0.17, 0.02), mark, par=f, rot=(0, 0, 45))
        self._part((0.0, 0.47, 0.452), (0.045, 0.14, 0.012), soot, par=f)
        for side in (-1, 1):
            self._part((side * 0.23, 0.47, 0.442), (0.22, 0.04, 0.012), mark, par=f, rot=(0, 0, side * -20.0))
            self._part((side * 0.36, 0.56, 0.446), (0.16, 0.035, 0.012), mark, par=f, rot=(0, 0, side * -48.0))
            self._part((side * 0.40, -0.11, 0.506), (0.05, 0.17, 0.012), mark, par=f)
            for k in (0, 1):  # bands round the dome
                self._part((side * 0.497, 0.34 - k * 0.0, -0.20 + k * 0.30), (0.012, 0.34, 0.05), mark, par=f, rot=(24, 0, 0))
        for i in range(5):  # suture running back over the crown
            self._part((0.0, 0.677, 0.24 - i * 0.14), (0.05, 0.018, 0.10), soot, par=f)
            self._part((0.0, 0.684, 0.24 - i * 0.14), (0.15, 0.014, 0.028), soot, par=f)

        # Second phase: the third eye opens and the war-paint burns
        eyes = self._reveal(par=self.face)
        self._glow((0.0, 0.47, 0.464), (0.09, 0.13, 0.012), eye_hot, par=eyes)
        for side in (-1, 1):
            self._glow((side * 0.23, 0.47, 0.456), (0.21, 0.03, 0.012), eye, par=eyes, rot=(0, 0, side * -20.0))
            self._glow((side * 0.40, -0.11, 0.518), (0.036, 0.16, 0.012), eye, par=eyes)
        flanks = self._reveal(par=self.torso)
        for side in (-1, 1):
            for y, z, s in ((0.08, 0.20, 0.11), (-0.06, -0.08, 0.08), (0.14, -0.22, 0.065)):
                self._glow((side * 0.335, y, z), (0.02, s, s), eye, par=flanks)

    def _animate(self, t, stride, swing, casting, fury) -> None:
        walk = self.monster.walk_phase
        for leg, i in self.legs:
            offset = math.pi if i % 2 else 0.0
            step = math.sin(walk + offset) * self.monster.speed_ratio
            leg.rotation_y = step * 12.0 + math.sin(t * 0.9 + i) * 2.0
            leg.rotation_x = -max(0.0, math.cos(walk + offset)) * self.monster.speed_ratio * 10.0
            if i in (0, 4) and (swing > 0.0 or casting):
                leg.rotation_x = -62.0 if casting else -58.0 * swing
        self.torso.y = 0.98 + math.sin(t * (4.0 if fury else 1.3)) * 0.05
        for j, (seg, rest) in enumerate(self.neck):
            seg.rotation_x = rest + math.sin(t * 1.4 - j * 0.8) * 5.0 + swing * 17.0
            seg.rotation_z = math.sin(t * 0.8 - j * 0.9) * 6.0
        self.face.rotation_z = math.sin(t * 0.55) * (26.0 if fury else 14.0)
        self.face.rotation_x = -swing * 30.0
        self.jaw.rotation_x = 30.0 if (casting or swing > 0.0) else (15.0 + math.sin(t * 8.0) * 7.0 if fury else 4.0)
