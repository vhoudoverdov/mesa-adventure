"""Aquatic family 3D monster rigs."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate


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
                part((side * 0.58, -0.28, 0.0), (0.18, 0.64, 0.132), shell_red, par=leg_piv, rot=(0, 0, -side * 18))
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
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.156, 0.016), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.15, 0.011), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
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
            p2d = _world_to_plate(Vec3(m.x, m.y + 1.85, m.z))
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
