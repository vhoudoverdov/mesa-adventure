"""Ambient non-combat Critter family 3D rigs."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate


class PenguinVisual:
    """Small, cute blocky Alpine Peaks penguin with tuxedo plumage, orange beak, and side-to-side waddle."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.48, 0.48, 1.0),
            color=color.rgba32(10, 14, 24, 74),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False

        black = (28, 32, 42)
        white = (242, 246, 252)
        orange = (246, 152, 42)
        cheek_gold = (252, 206, 94)

        def part(pos, sc, rgb=black, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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

        # Little webbed orange feet
        self.foot_l = part((-0.11, 0.04, 0.06), (0.12, 0.07, 0.18), orange)
        self.foot_r = part((0.11, 0.04, 0.06), (0.12, 0.07, 0.18), orange)

        # Plump tuxedo body + snow-white belly + cute tail nub
        part((0.0, 0.34, 0.0), (0.38, 0.48, 0.32), black)
        part((0.0, 0.32, 0.14), (0.28, 0.40, 0.08), white)
        part((0.0, 0.14, -0.18), (0.14, 0.10, 0.12), black, rot=(-20, 0, 0))

        # Flapping side flippers
        self.flipper_l = Entity(parent=self.body_pivot, position=(-0.21, 0.46, 0.0))
        part((-0.03, -0.14, 0.0), (0.07, 0.30, 0.14), black, par=self.flipper_l, rot=(0, 0, 12))
        self.flipper_r = Entity(parent=self.body_pivot, position=(0.21, 0.46, 0.0))
        part((0.03, -0.14, 0.0), (0.07, 0.30, 0.14), black, par=self.flipper_r, rot=(0, 0, -12))

        # Round penguin head + golden cheek accents + orange beak + bright eyes
        part((0.0, 0.68, 0.01), (0.30, 0.26, 0.28), black)
        part((-0.14, 0.63, 0.08), (0.05, 0.09, 0.09), cheek_gold)
        part((0.14, 0.63, 0.08), (0.05, 0.09, 0.09), cheek_gold)
        part((0.0, 0.64, 0.19), (0.10, 0.07, 0.14), orange)
        part((-0.08, 0.71, 0.155), (0.05, 0.05, 0.03), white, emissive=True)
        part((0.08, 0.71, 0.155), (0.05, 0.05, 0.03), white, emissive=True)

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (52.0 * 52.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 130, 118)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.40)
            self.body_pivot.rotation_x = -88.0 * fall
            self.body_pivot.y = -0.18 * fall
            return

        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.05:
            waddle = math.sin(m.walk_phase * 1.35)
            self.body_pivot.rotation_z = waddle * 11.0 * speed_ratio
            self.body_pivot.y = abs(waddle) * 0.045 * speed_ratio
            self.flipper_l.rotation_z = 12.0 + abs(waddle) * 20.0
            self.flipper_r.rotation_z = -12.0 - abs(waddle) * 20.0
        else:
            self.body_pivot.rotation_z = 0.0
            self.body_pivot.y = 0.0
            idle_f = math.sin(time_s * 2.6 + m.home_x) * 4.0
            self.flipper_l.rotation_z = 8.0 + idle_f
            self.flipper_r.rotation_z = -8.0 - idle_f


class ButterflyVisual:
    """Small, colorful fluttering Golden Prairie butterfly hovering above the wildflowers."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.hover_h: float = float(getattr(monster, "hover_height", 1.1))
        self.phase: float = (monster.home_x * 1.7 + monster.home_z * 2.3) % 6.28
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y + self.hover_h, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))

        wing_main, wing_accent = getattr(monster, "wing_colors", ((248, 138, 36), (255, 224, 96)))
        body_dark = (34, 28, 38)

        # Slender butterfly body
        Entity(
            parent=self.body_pivot,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.05, 0.05, 0.24),
            color=color.rgb32(*body_dark),
            shader=unlit_shader,
            unlit=True,
        )

        # Hinged left & right colorful wings (forewing + hindwing + bright accent spot)
        self.wing_l = Entity(parent=self.body_pivot, position=(-0.03, 0.0, 0.0))
        Entity(parent=self.wing_l, model="cube", position=(-0.15, 0.0, 0.06), scale=(0.28, 0.025, 0.20), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_l, model="cube", position=(-0.11, 0.0, -0.09), scale=(0.20, 0.025, 0.14), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_l, model="cube", position=(-0.18, 0.014, 0.07), scale=(0.10, 0.015, 0.08), color=color.rgb32(*wing_accent), shader=unlit_shader, unlit=True)

        self.wing_r = Entity(parent=self.body_pivot, position=(0.03, 0.0, 0.0))
        Entity(parent=self.wing_r, model="cube", position=(0.15, 0.0, 0.06), scale=(0.28, 0.025, 0.20), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_r, model="cube", position=(0.11, 0.0, -0.09), scale=(0.20, 0.025, 0.14), color=color.rgb32(*wing_main), shader=unlit_shader, unlit=True)
        Entity(parent=self.wing_r, model="cube", position=(0.18, 0.014, 0.07), scale=(0.10, 0.015, 0.08), color=color.rgb32(*wing_accent), shader=unlit_shader, unlit=True)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (44.0 * 44.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return

        bob = math.sin(time_s * 4.2 + self.phase) * 0.22
        sway_x = math.cos(time_s * 2.1 + self.phase) * 0.16
        sway_z = math.sin(time_s * 1.9 + self.phase) * 0.16
        self.root.position = (m.x + sway_x, m.y + self.hover_h + bob, m.z + sway_z)
        self.root.rotation_y = m.facing_deg

        flap = math.sin(time_s * 16.5 + self.phase) * 48.0
        self.wing_l.rotation_z = flap
        self.wing_r.rotation_z = -flap


class SquirrelVisual:
    """Small, bushy-tailed blocky Emerald Valley squirrel that scampers playfully."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.36, 0.44, 1.0),
            color=color.rgba32(10, 14, 18, 68),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False

        fur_main = (156, 86, 42)
        fur_dark = (122, 64, 30)
        belly = (224, 194, 154)
        eye_dark = (26, 20, 18)

        def part(pos, sc, rgb=fur_main, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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

        # Little scampering paws
        self.paw_fl = part((-0.10, 0.06, 0.10), (0.07, 0.12, 0.09), fur_dark)
        self.paw_fr = part((0.10, 0.06, 0.10), (0.07, 0.12, 0.09), fur_dark)
        self.paw_bl = part((-0.10, 0.07, -0.10), (0.08, 0.14, 0.12), fur_dark)
        self.paw_br = part((0.10, 0.07, -0.10), (0.08, 0.14, 0.12), fur_dark)

        # Compact chestnut body + pale cream belly
        part((0.0, 0.19, 0.0), (0.24, 0.20, 0.36), fur_main)
        part((0.0, 0.13, 0.03), (0.18, 0.10, 0.28), belly)

        # Perky head + pointed ears + dark nose & button eyes
        part((0.0, 0.30, 0.20), (0.20, 0.18, 0.22), fur_main)
        part((0.0, 0.28, 0.32), (0.07, 0.05, 0.05), eye_dark)
        part((-0.06, 0.42, 0.18), (0.05, 0.09, 0.05), fur_dark)
        part((0.06, 0.42, 0.18), (0.05, 0.09, 0.05), fur_dark)
        part((-0.10, 0.32, 0.25), (0.03, 0.04, 0.04), eye_dark, emissive=True)
        part((0.10, 0.32, 0.25), (0.03, 0.04, 0.04), eye_dark, emissive=True)

        # Big fluffy curved upright bushy tail!
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.24, -0.18))
        part((0.0, 0.14, -0.10), (0.16, 0.26, 0.16), fur_main, par=self.tail_pivot, rot=(-28, 0, 0))
        part((0.0, 0.34, -0.12), (0.20, 0.24, 0.20), fur_dark, par=self.tail_pivot, rot=(14, 0, 0))
        part((0.0, 0.44, -0.02), (0.16, 0.14, 0.18), fur_main, par=self.tail_pivot, rot=(36, 0, 0))

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (46.0 * 46.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 130, 118)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.35)
            self.body_pivot.rotation_z = 88.0 * fall
            self.body_pivot.y = -0.10 * fall
            return

        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.05:
            hop = abs(math.sin(m.walk_phase * 1.45))
            self.body_pivot.y = hop * 0.14 * speed_ratio
            self.body_pivot.rotation_x = -math.sin(m.walk_phase * 1.45) * 14.0 * speed_ratio
            self.tail_pivot.rotation_x = math.sin(m.walk_phase * 1.45) * 18.0
        else:
            self.body_pivot.y = 0.0
            self.body_pivot.rotation_x = 0.0
            self.tail_pivot.rotation_x = math.sin(time_s * 3.8 + m.home_x) * 8.0


class StoatVisual:
    """Small, sleek winter-white Boreal Taiga stoat (ermine) with a jet-black tail tip."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        self.shadow = Entity(
            parent=world_parent,
            model="quad",
            position=(monster.x, monster.y + 0.03, monster.z),
            rotation_x=90,
            scale=(0.30, 0.56, 1.0),
            color=color.rgba32(12, 16, 24, 68),
            shader=unlit_shader,
            unlit=True,
        )
        self._tint_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False

        fur_white = (244, 246, 250)
        fur_cream = (228, 232, 238)
        tail_black = (24, 26, 32)
        nose_dark = (42, 34, 38)

        def part(pos, sc, rgb=fur_white, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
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

        # Short nimble snow-white legs
        part((-0.085, 0.06, 0.20), (0.06, 0.12, 0.08), fur_cream)
        part((0.085, 0.06, 0.20), (0.06, 0.12, 0.08), fur_cream)
        part((-0.085, 0.06, -0.18), (0.06, 0.12, 0.09), fur_cream)
        part((0.085, 0.06, -0.18), (0.06, 0.12, 0.09), fur_cream)

        # Sleek elongated winter-ermine torso
        part((0.0, 0.16, 0.0), (0.19, 0.16, 0.52), fur_white)
        part((0.0, 0.22, 0.24), (0.16, 0.16, 0.18), fur_white, rot=(-12, 0, 0))

        # Small alert head + rounded ears + beady black eyes & dark nose
        part((0.0, 0.28, 0.34), (0.16, 0.14, 0.20), fur_white)
        part((0.0, 0.26, 0.45), (0.05, 0.04, 0.04), nose_dark)
        part((-0.05, 0.37, 0.30), (0.045, 0.06, 0.04), fur_cream)
        part((0.05, 0.37, 0.30), (0.045, 0.06, 0.04), fur_cream)
        part((-0.08, 0.30, 0.38), (0.03, 0.03, 0.03), tail_black, emissive=True)
        part((0.08, 0.30, 0.38), (0.03, 0.03, 0.03), tail_black, emissive=True)

        # Long slender white tail with signature jet-black ermine tip!
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.16, -0.26))
        part((0.0, 0.02, -0.12), (0.07, 0.07, 0.24), fur_white, par=self.tail_pivot, rot=(10, 0, 0))
        part((0.0, 0.05, -0.28), (0.092, 0.092, 0.14), tail_black, par=self.tail_pivot, rot=(14, 0, 0))

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist2 <= (46.0 * 46.0)
        _set_enabled(self.root, in_view)
        _set_enabled(self.shadow, in_view and m.alive)
        if not in_view:
            return

        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        flashing = m.hit_flash_timer > 0.0
        if flashing:
            self._was_flashing = True
            flash_c = color.rgb32(255, 130, 118)
            for ent, _ in self._tint_parts:
                ent.color = flash_c
        elif self._was_flashing:
            self._was_flashing = False
            for ent, orig_rgb in self._tint_parts:
                ent.color = color.rgb32(*orig_rgb)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.35)
            self.body_pivot.rotation_z = 88.0 * fall
            self.body_pivot.y = -0.08 * fall
            return

        speed_ratio = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        if speed_ratio > 0.05:
            bound = math.sin(m.walk_phase * 1.55)
            self.body_pivot.y = abs(bound) * 0.13 * speed_ratio
            self.body_pivot.rotation_x = -bound * 16.0 * speed_ratio
            self.tail_pivot.rotation_y = math.cos(m.walk_phase * 1.55) * 16.0
        else:
            self.body_pivot.y = 0.0
            self.body_pivot.rotation_x = 0.0
            self.tail_pivot.rotation_y = math.sin(time_s * 3.2 + m.home_z) * 8.0


class FrogVisual:
    """Small emerald-green Lantern Fen marsh frog that hops along the boggy banks."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        green = (78, 174, 82)
        dark_g = (52, 128, 62)
        belly = (182, 224, 134)
        eye_gold = (248, 226, 92)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.11, 0.0), scale=(0.24, 0.14, 0.28), color=color.rgb32(*green), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.06, 0.04), scale=(0.18, 0.07, 0.22), color=color.rgb32(*belly), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(-0.14, 0.07, -0.08), scale=(0.08, 0.11, 0.16), color=color.rgb32(*dark_g), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(0.14, 0.07, -0.08), scale=(0.08, 0.11, 0.16), color=color.rgb32(*dark_g), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(-0.07, 0.20, 0.08), scale=(0.07, 0.07, 0.07), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)
        Entity(parent=self.body_pivot, model="cube", position=(0.07, 0.20, 0.08), scale=(0.07, 0.07, 0.07), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (42.0 * 42.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        spd = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        self.body_pivot.y = abs(math.sin(m.walk_phase * 1.4)) * 0.18 * spd if spd > 0.05 else 0.0


class LizardVisual:
    """Small, zippy Petrified Badlands lizard with terracotta stripes and long swishing tail."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        sand = (198, 134, 74)
        stripe = (146, 78, 48)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.08, 0.0), scale=(0.16, 0.10, 0.42), color=color.rgb32(*sand), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.11, 0.24), scale=(0.14, 0.09, 0.16), color=color.rgb32(*stripe), shader=lit_with_shadows_shader)
        for lx, lz in ((-0.12, 0.14), (0.12, 0.14), (-0.12, -0.14), (0.12, -0.14)):
            Entity(parent=self.body_pivot, model="cube", position=(lx, 0.04, lz), scale=(0.08, 0.05, 0.08), color=color.rgb32(*stripe), shader=lit_with_shadows_shader)
        self.tail = Entity(parent=self.body_pivot, position=(0.0, 0.07, -0.22))
        Entity(parent=self.tail, model="cube", position=(0.0, 0.0, -0.18), scale=(0.08, 0.06, 0.36), color=color.rgb32(*stripe), shader=lit_with_shadows_shader)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (42.0 * 42.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        spd = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        self.tail.rotation_y = math.sin(m.walk_phase * 2.0) * 26.0 * spd


class CrabVisual:
    """Bright coral-red Coral Cove beach crab with raised pincers and eye stalks."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root, position=(0.0, 0.0, 0.0))
        red = (228, 78, 58)
        dark_r = (176, 52, 40)
        Entity(parent=self.body_pivot, model="cube", position=(0.0, 0.12, 0.0), scale=(0.34, 0.14, 0.24), color=color.rgb32(*red), shader=lit_with_shadows_shader)
        self.claw_l = Entity(parent=self.body_pivot, model="cube", position=(-0.22, 0.18, 0.16), scale=(0.12, 0.11, 0.16), color=color.rgb32(*dark_r), shader=lit_with_shadows_shader)
        self.claw_r = Entity(parent=self.body_pivot, model="cube", position=(0.22, 0.18, 0.16), scale=(0.12, 0.11, 0.16), color=color.rgb32(*dark_r), shader=lit_with_shadows_shader)
        for side in (-1, 1):
            for lz in (-0.08, 0.0, 0.08):
                Entity(parent=self.body_pivot, model="cube", position=(side * 0.22, 0.05, lz), scale=(0.12, 0.05, 0.05), color=color.rgb32(*dark_r), shader=lit_with_shadows_shader)
        Entity(parent=self.body_pivot, model="cube", position=(-0.09, 0.23, 0.10), scale=(0.04, 0.08, 0.04), color=color.rgb32(24, 24, 28), shader=unlit_shader, unlit=True)
        Entity(parent=self.body_pivot, model="cube", position=(0.09, 0.23, 0.10), scale=(0.04, 0.08, 0.04), color=color.rgb32(24, 24, 28), shader=unlit_shader, unlit=True)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (42.0 * 42.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        snip = math.sin(time_s * 5.0 + m.home_x) * 0.03
        self.claw_l.y = 0.18 + snip
        self.claw_r.y = 0.18 - snip


class GlowMothVisual:
    """Floating bioluminescent Will-o'-Wisp orb with rotating aura and orbiting spark motes."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.hover_h: float = float(getattr(monster, "hover_height", 1.35))
        self.phase: float = (monster.home_x * 1.9 + monster.home_z * 1.3) % 6.28
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y + self.hover_h, monster.z))
        is_v = bool(getattr(monster, "is_violet", False))
        aura_rgb = (196, 112, 255) if is_v else (74, 242, 232)
        core_rgb = (248, 224, 255) if is_v else (222, 255, 252)

        # Bright luminous orb core
        self.core = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.20, 0.20, 0.20),
            rotation=(45, 45, 0),
            color=color.rgb32(*core_rgb),
            shader=unlit_shader,
            unlit=True,
        )
        # Translucent rotating diamond aura around the orb
        self.aura = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.34, 0.34, 0.34),
            rotation=(25, 45, 25),
            color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 140),
            shader=unlit_shader,
            unlit=True,
        )
        # Two tiny orbiting wisp sparks (initialized at t=0 orbit positions to avoid origin overlap)
        self.spark_a = Entity(
            parent=self.root,
            model="cube",
            position=(0.34, 0.0, 0.0),
            scale=0.075,
            color=color.rgb32(*core_rgb),
            shader=unlit_shader,
            unlit=True,
        )
        self.spark_b = Entity(
            parent=self.root,
            model="cube",
            position=(-0.12, -0.08, 0.25),
            scale=0.065,
            color=color.rgb32(*aura_rgb),
            shader=unlit_shader,
            unlit=True,
        )

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (48.0 * 48.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        bob = math.sin(time_s * 2.6 + self.phase) * 0.28
        self.root.position = (m.x, m.y + self.hover_h + bob, m.z)
        pulse = 1.0 + 0.14 * math.sin(time_s * 4.5 + self.phase)
        self.core.scale = (0.20 * pulse, 0.20 * pulse, 0.20 * pulse)
        self.core.rotation_y = time_s * 55.0
        self.aura.rotation_y = -time_s * 40.0
        self.aura.rotation_x = time_s * 28.0
        a1 = time_s * 3.0 + self.phase
        self.spark_a.position = (math.cos(a1) * 0.34, math.sin(a1 * 1.4) * 0.16, math.sin(a1) * 0.34)
        self.spark_b.position = (math.cos(-a1 * 1.3 + 2.0) * 0.28, -0.18 + math.cos(a1) * 0.10, math.sin(-a1 * 1.3 + 2.0) * 0.28)


class SnakeVisual:
    """Simple crimson-red Lantern Fen snake with articulated slithering body segments."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z))
        red_main = (206, 44, 42)
        red_dark = (154, 28, 30)
        eye_gold = (252, 224, 88)

        # Slightly wider blocky head + golden eyes + tiny dark tongue
        self.head = Entity(parent=self.root, position=(0.0, 0.085, 0.34))
        Entity(parent=self.head, model="cube", position=(0.0, 0.0, 0.0), scale=(0.18, 0.11, 0.22), color=color.rgb32(*red_main), shader=lit_with_shadows_shader)
        Entity(parent=self.head, model="cube", position=(-0.065, 0.055, 0.06), scale=(0.036, 0.036, 0.036), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)
        Entity(parent=self.head, model="cube", position=(0.065, 0.055, 0.06), scale=(0.036, 0.036, 0.036), color=color.rgb32(*eye_gold), shader=unlit_shader, unlit=True)
        Entity(parent=self.head, model="cube", position=(0.0, -0.01, 0.14), scale=(0.04, 0.02, 0.09), color=color.rgb32(64, 18, 22), shader=unlit_shader, unlit=True)

        # 5 tapering crimson body segments for smooth sinusoidal S-wave slithering
        self.segments: list[Entity] = []
        seg_specs = (
            (0.14, 0.145, 0.100, 0.22, red_dark),
            (-0.04, 0.125, 0.086, 0.22, red_main),
            (-0.22, 0.105, 0.072, 0.22, red_dark),
            (-0.38, 0.085, 0.058, 0.20, red_main),
            (-0.54, 0.065, 0.044, 0.18, red_dark),
        )
        for sz, sw, sh, sl, srgb in seg_specs:
            seg = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.070, sz),
                scale=(sw, sh, sl),
                color=color.rgb32(*srgb),
                shader=lit_with_shadows_shader,
            )
            self.segments.append(seg)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        in_view = ((m.x - px) ** 2 + (m.z - pz) ** 2) <= (44.0 * 44.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        spd = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        amp = 0.04 + 0.11 * spd
        ph = m.walk_phase * 1.4 if spd > 0.05 else time_s * 2.2 + m.home_x
        self.head.x = math.sin(ph) * amp * 0.45
        for idx, seg in enumerate(self.segments):
            wave = math.sin(ph - (idx + 1) * 0.85)
            seg.x = wave * amp
            seg.rotation_y = math.cos(ph - (idx + 1) * 0.85) * 18.0


class RattlesnakeVisual:
    """Tan diamondback with a wedge head, dark diamonds and a raised rattle that buzzes at close range."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_parent, position=(monster.x, monster.y, monster.z), scale=1.3)
        tan = (176, 140, 92)
        dark = (92, 62, 40)
        pale = (226, 208, 166)

        def cube(parent: Entity, pos, scale, rgb) -> Entity:
            return Entity(parent=parent, model="cube", position=pos, scale=scale, color=color.rgb32(*rgb), shader=lit_with_shadows_shader)

        self.head = Entity(parent=self.root, position=(0.0, 0.10, 0.38))
        cube(self.head, (0.0, 0.0, -0.02), (0.22, 0.11, 0.16), tan)
        cube(self.head, (0.0, -0.004, 0.11), (0.13, 0.09, 0.10), tan)
        cube(self.head, (0.0, 0.062, -0.01), (0.07, 0.016, 0.14), dark)
        for s in (-1, 1):
            cube(self.head, (s * 0.075, 0.062, 0.03), (0.036, 0.024, 0.036), (30, 22, 16))
        cube(self.head, (0.0, -0.02, 0.19), (0.03, 0.016, 0.08), (150, 40, 40))

        self.segments: list[Entity] = []
        seg_specs = (
            (0.20, 0.140, 0.100),
            (0.02, 0.170, 0.116),
            (-0.16, 0.160, 0.108),
            (-0.34, 0.130, 0.090),
            (-0.50, 0.095, 0.070),
        )
        for sz, w, h in seg_specs:
            seg = Entity(parent=self.root, position=(0.0, 0.070, sz))
            cube(seg, (0.0, 0.0, 0.0), (w, h, 0.21), tan)
            cube(seg, (0.0, h * 0.5 + 0.004, 0.0), (w * 0.58, 0.016, w * 0.58), dark).rotation_y = 45.0
            cube(seg, (0.0, h * 0.5 + 0.015, 0.0), (w * 0.24, 0.008, w * 0.24), pale).rotation_y = 45.0
            self.segments.append(seg)

        self.rattle = Entity(parent=self.root, position=(0.0, 0.085, -0.62), rotation_x=38.0)
        cube(self.rattle, (0.0, 0.0, -0.04), (0.056, 0.052, 0.09), dark)
        for i, size in enumerate((0.074, 0.062, 0.050)):
            cube(self.rattle, (0.0, 0.0, -0.11 - i * 0.052), (size, size, 0.040), pale)

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return
        dist_sq = (m.x - px) ** 2 + (m.z - pz) ** 2
        in_view = dist_sq <= (44.0 * 44.0)
        _set_enabled(self.root, in_view)
        if not in_view:
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        spd = min(1.0, math.hypot(m.vx, m.vz) / max(0.1, m.move_speed))
        amp = 0.03 + 0.10 * spd
        ph = m.walk_phase * 1.4 if spd > 0.05 else time_s * 1.6 + m.home_x
        self.head.x = math.sin(ph) * amp * 0.4
        for idx, seg in enumerate(self.segments):
            seg.x = math.sin(ph - (idx + 1) * 0.85) * amp
            seg.rotation_y = math.cos(ph - (idx + 1) * 0.85) * 16.0
        self.rattle.x = self.segments[-1].x
        warning = dist_sq <= (4.5 * 4.5)
        self.rattle.rotation_y = math.sin(time_s * 55.0) * 22.0 if warning else 0.0


class FireflyVisual:
    """Minimalist tiny glowing yellow firefly speck that blinks on and off above Lantern Fen."""

    def __init__(self, monster: Monster, world_parent: Entity, ui_parent: Entity) -> None:
        self.monster = monster
        self._hover_h: float = float(getattr(monster, "hover_height", 1.15))
        self._period: float = float(getattr(monster, "blink_period", 2.8))
        self._phase: float = float(getattr(monster, "blink_phase", 0.0))

        self.root = Entity(parent=world_parent, position=(monster.x, monster.y + self._hover_h, monster.z))
        self.speck = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.085, 0.085, 0.085),
            color=color.rgb32(255, 238, 92),
            shader=unlit_shader,
            unlit=True,
        )
        self.halo = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.0, 0.0),
            scale=(0.15, 0.15, 0.15),
            rotation=(45.0, 45.0, 0.0),
            color=color.rgba32(255, 222, 68, 96),
            shader=unlit_shader,
            unlit=True,
        )

    def destroy_all(self) -> None:
        destroy(self.root)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed or not m.alive:
            _set_enabled(self.root, False)
            return

        dx = m.x - px
        dz = m.z - pz
        if dx * dx + dz * dz > (58.0 * 58.0):
            _set_enabled(self.root, False)
            return

        # Blink in and out of existence on a natural firefly duty cycle (~44% lit, ~56% dark)
        cycle = ((time_s + self._phase) % self._period) / self._period
        lit = cycle < 0.44
        _set_enabled(self.root, lit)
        if not lit:
            return

        pulse = math.sin((cycle / 0.44) * math.pi)
        bob = math.sin(time_s * 1.6 + self._phase) * 0.18
        self.root.position = (m.x, m.y + self._hover_h + bob, m.z)
        sc = 0.55 + 0.65 * pulse
        self.speck.scale = (0.085 * sc, 0.085 * sc, 0.085 * sc)
        self.halo.scale = (0.155 * sc, 0.155 * sc, 0.155 * sc)


class SaraVisual:
    """Small black-and-brown mottled tortoiseshell cat (Sara) residing in The Pinecrest Inn."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Sara rig under `world_root`, with its ground shadow."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.3) % 6.28

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        coat_black = (20, 18, 20)
        coat_espresso = (72, 44, 24)      # rich dark espresso-brown brindle
        coat_russet = (132, 72, 30)       # deep burnt-orange / dark amber tortoiseshell
        coat_tawny = (176, 122, 68)       # soft warm tawny-tan (brow tufts & chin ruff)
        eye_sage = (178, 210, 150)        # real-life Sara's pale sage-green eyes
        pupil_dark = (12, 14, 12)
        nose_dark = (34, 30, 32)          # dark charcoal nose

        # Sleek tortoiseshell body: deep charcoal-black base with rich dark espresso & burnt-orange brindle
        part((0.0, 0.25, 0.0), (0.24, 0.22, 0.50), coat_black)
        # Brindle patches sit >=0.015u proud of the black base (top 0.36 / sides ±0.12) on distinct stepped tiers
        part((-0.09, 0.30, 0.06), (0.12, 0.15, 0.26), coat_espresso)
        part((0.09, 0.30, -0.06), (0.12, 0.15, 0.24), coat_russet)
        part((0.0, 0.35, -0.08), (0.18, 0.09, 0.24), coat_espresso)
        part((-0.06, 0.365, 0.125), (0.10, 0.07, 0.09), coat_russet)
        # Warm tawny-tan chest ruff just under her chin
        part((0.0, 0.23, 0.24), (0.15, 0.11, 0.08), coat_tawny)

        # Four sleek dark paws with subtle dark-brown mottling
        # Legs are inset 0.015u from the flanks (±0.12) and paws step 0.0125u wider / 0.012u deeper than the leg
        self.leg_fl = Entity(parent=self.body_pivot, position=(-0.07, 0.16, 0.18))
        self.leg_fr = Entity(parent=self.body_pivot, position=(0.07, 0.16, 0.18))
        self.leg_bl = Entity(parent=self.body_pivot, position=(-0.07, 0.16, -0.18))
        self.leg_br = Entity(parent=self.body_pivot, position=(0.07, 0.16, -0.18))
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.07), coat_black, par=self.leg_fl)
        part((0.0, -0.155, 0.01), (0.095, 0.04, 0.114), coat_espresso, par=self.leg_fl)
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.07), coat_black, par=self.leg_fr)
        part((0.0, -0.155, 0.01), (0.095, 0.04, 0.114), coat_russet, par=self.leg_fr)
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.08), coat_black, par=self.leg_bl)
        part((0.0, -0.08, 0.0), (0.07, 0.16, 0.08), coat_espresso, par=self.leg_br)

        # Tortoiseshell head: dark black face/nose, tawny brow tufts, dark russet cheeks & pale sage-green eyes
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.35, 0.26))
        part((0.0, 0.06, 0.04), (0.27, 0.21, 0.22), coat_black, par=self.head_pivot)  # wider than the body (±0.12): cheeks never co-plane with flanks
        # Signature tawny brow patches above her eyes + dark russet cheek mottling
        part((-0.06, 0.135, 0.14), (0.07, 0.04, 0.05), coat_tawny, par=self.head_pivot)
        part((0.06, 0.135, 0.14), (0.07, 0.04, 0.05), coat_tawny, par=self.head_pivot)
        part((0.105, 0.04, 0.07), (0.09, 0.10, 0.12), coat_russet, par=self.head_pivot)
        part((-0.105, 0.04, 0.07), (0.09, 0.10, 0.12), coat_espresso, par=self.head_pivot)
        # Dark charcoal muzzle & nose
        part((0.0, 0.01, 0.15), (0.11, 0.07, 0.07), coat_black, par=self.head_pivot)
        part((0.0, 0.045, 0.19), (0.045, 0.025, 0.03), nose_dark, par=self.head_pivot)
        # Pale sage-green eyes with crisp vertical black slit pupils
        part((-0.06, 0.08, 0.15), (0.06, 0.06, 0.03), eye_sage, par=self.head_pivot, emissive=True)
        part((0.06, 0.08, 0.15), (0.06, 0.06, 0.03), eye_sage, par=self.head_pivot, emissive=True)
        part((-0.06, 0.08, 0.17), (0.018, 0.036, 0.02), pupil_dark, par=self.head_pivot)
        part((0.06, 0.08, 0.17), (0.018, 0.036, 0.02), pupil_dark, par=self.head_pivot)
        # Tall sleek dark charcoal-black pointed ears
        part((-0.08, 0.21, 0.02), (0.07, 0.12, 0.05), coat_black, par=self.head_pivot, rot=(0, 0, 14))
        part((0.08, 0.21, 0.02), (0.07, 0.12, 0.05), coat_black, par=self.head_pivot, rot=(0, 0, -14))

        # Long dark charcoal-black tail with subtle dark espresso-brown brindle flecks
        self.tail_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.30, -0.25))
        part((0.0, 0.10, -0.06), (0.068, 0.24, 0.068), coat_black, par=self.tail_pivot, rot=(-28, 0, 0))
        part((0.0, 0.27, -0.14), (0.052, 0.20, 0.052), coat_espresso, par=self.tail_pivot, rot=(-10, 0, 0))
        part((0.0, 0.40, -0.13), (0.036, 0.14, 0.036), coat_black, par=self.tail_pivot, rot=(18, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.44, 0.02, 0.62),
            color=color.rgba32(14, 10, 12, 95),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.02, monster.z),
        )

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.02, m.z)

        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.02 + math.sin(time_s * 2.2 + self._phase) * 0.006
        self.leg_fl.rotation_x = stride * 26.0
        self.leg_br.rotation_x = stride * 26.0
        self.leg_fr.rotation_x = -stride * 26.0
        self.leg_bl.rotation_x = -stride * 26.0
        self.tail_pivot.rotation_z = math.sin(time_s * 2.8 + self._phase) * 18.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.3 + self._phase) * 9.0


class ChurchMouseVisual:
    """Ultra-lightweight blocky Church Mouse critter in brown, black, white, or tan/beige coats."""

    _COAT_PALETTES = {
        "brown": ((124, 86, 56), (98, 66, 42)),
        "black": ((34, 34, 40), (22, 22, 28)),
        "white": ((238, 236, 232), (212, 208, 202)),
        "tan": ((198, 174, 134), (170, 146, 108)),
    }

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._phase: float = (monster.home_x * 3.1 + monster.home_z * 2.7) % 6.28

        coat_key = str(getattr(monster, "coat_variant", "brown"))
        body_rgb, dark_rgb = self._COAT_PALETTES.get(coat_key, self._COAT_PALETTES["brown"])
        pink_ear = (224, 162, 168)
        tail_rgb = (196, 152, 158)
        eye_rgb = (18, 16, 20)

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0)):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        # Compact rounded mouse torso & tapered snout (only 9 total parts for low draw cost!)
        part((0.0, 0.075, -0.02), (0.14, 0.11, 0.22), body_rgb)
        part((0.0, 0.085, 0.12), (0.10, 0.085, 0.11), body_rgb)
        part((0.0, 0.072, 0.185), (0.045, 0.04, 0.04), pink_ear)
        # Perky round mouse ears
        part((-0.062, 0.145, 0.085), (0.06, 0.06, 0.028), dark_rgb, rot=(0, 14, 10))
        part((0.062, 0.145, 0.085), (0.06, 0.06, 0.028), dark_rgb, rot=(0, -14, -10))
        # Tiny dark bead eyes
        part((-0.052, 0.102, 0.145), (0.022, 0.022, 0.022), eye_rgb)
        part((0.052, 0.102, 0.145), (0.022, 0.022, 0.022), eye_rgb)
        # Slender trailing tail
        self.tail = part((0.0, 0.055, -0.22), (0.026, 0.024, 0.24), tail_rgb, rot=(8, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.22, 0.015, 0.28),
            color=color.rgba32(14, 12, 16, 95),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.02, monster.z),
        )

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.02, m.z)
        if not m.alive:
            self.body_pivot.rotation_z = 90.0
            self.body_pivot.y = -0.02
            return
        skitter = math.sin(m.walk_phase * 2.2) * m.speed_ratio
        self.body_pivot.y = abs(skitter) * 0.022
        self.tail.rotation_y = math.sin(time_s * 9.0 + self._phase) * (20.0 if m.speed_ratio > 0.15 else 6.0)


class LanternTurtleVisual:
    """Peaceful moss-shelled Lantern Fen turtle carrying a warm glowing lantern-fungus crest on its back."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Lantern Turtle rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.23
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing = False

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        shell_dk = (44, 68, 46)
        shell_mid = (66, 98, 62)
        moss_lt = (94, 146, 78)
        skin_olive = (104, 128, 84)
        belly = (168, 158, 124)
        eye_amber = (255, 206, 86)
        lantern_glow = (255, 218, 96)
        lantern_core = (255, 246, 178)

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

        # Belly plastron + sturdy layered mossy carapace dome
        part((0.0, 0.14, 0.0), (0.62, 0.10, 0.76), belly)
        part((0.0, 0.28, 0.0), (0.72, 0.24, 0.86), shell_dk)
        part((0.0, 0.42, 0.0), (0.56, 0.16, 0.68), shell_mid)
        part((0.0, 0.50, -0.02), (0.38, 0.09, 0.48), moss_lt)
        # Tiny mossy twig & warm glowing marsh-lantern crest perched on its shell!
        part((0.0, 0.62, -0.02), (0.08, 0.22, 0.08), (74, 54, 36))
        self._lantern_bulb = part((0.0, 0.76, -0.02), (0.20, 0.20, 0.20), lantern_glow, rot=(0, 45, 0), emissive=True)
        part((0.0, 0.76, -0.02), (0.10, 0.10, 0.10), lantern_core, emissive=True)

        # Curious bobbing head & tiny tail
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 0.26, 0.44))
        part((0.0, 0.02, 0.12), (0.24, 0.20, 0.28), skin_olive, par=self.head_pivot)
        part((-0.11, 0.06, 0.20), (0.05, 0.05, 0.05), eye_amber, par=self.head_pivot, emissive=True)
        part((0.11, 0.06, 0.20), (0.05, 0.05, 0.05), eye_amber, par=self.head_pivot, emissive=True)
        part((0.0, 0.18, -0.48), (0.10, 0.08, 0.16), skin_olive)

        # Four stubby clawed marsh legs
        self._legs: list[Entity] = []
        for lx, lz in ((-0.34, 0.24), (0.34, 0.24), (-0.34, -0.26), (0.34, -0.26)):
            lp = Entity(parent=self.body_pivot, position=(lx, 0.16, lz))
            part((0.0, -0.08, 0.02), (0.16, 0.16, 0.20), skin_olive, par=lp)
            self._legs.append(lp)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.86, 0.03, 0.98),
            color=color.rgba32(14, 18, 20, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.025, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.12, 0.013), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.114, 0.008), color=color.rgb32(118, 224, 146), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.60, color=color.rgb32(252, 232, 152), enabled=False),
            10,
        )

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return
        dx_c = m.x - px
        dz_c = m.z - pz
        dist2 = dx_c * dx_c + dz_c * dz_c
        near = dist2 <= 90.0 * 90.0
        _set_enabled(self.root, near)
        _set_enabled(self.shadow, near and m.alive)
        if not near:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.025, m.z)
        if not m.alive:
            p = min(1.0, m.death_timer / 0.65)
            self.body_pivot.rotation_z = p * 180.0
            self.body_pivot.y = 0.22 * p
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return
        spd = math.hypot(m.vx, m.vz)
        waddle = math.sin(time_s * 5.0 + self._phase) * min(1.0, spd / 0.4)
        for idx, lp in enumerate(self._legs):
            lp.rotation_x = (waddle if idx % 2 == 0 else -waddle) * 22.0
        self.head_pivot.rotation_y = math.sin(time_s * 1.6 + self._phase) * 14.0
        pulse = 0.92 + 0.14 * math.sin(time_s * 3.8 + self._phase)
        self._lantern_bulb.scale = (0.20 * pulse, 0.20 * pulse, 0.20 * pulse)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 255, 255) if flashing else color.rgb32(*rgb)

        if show_ui and dist2 < 24.0 * 24.0:
            p2d = _world_to_plate(Vec3(m.x, m.y + 1.15, m.z))
            if p2d is not None:
                ux, uy = p2d
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                self.hp_bg.position = (ux, uy)
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                fw = 0.114 * ratio
                self.hp_fill.scale = (max(0.001, fw), 0.008)
                self.hp_fill.position = (ux - (0.114 - fw) * 0.5, uy)
                self.label_text.position = (ux, uy + 0.012)
            else:
                for e in (self.hp_bg, self.hp_fill, self.label_text):
                    _set_enabled(e, False)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
            destroy(e)


class WyrdRatVisual:
    """Soot-furred Cinderstead sewer rat with glowing green eyes and a tiny wyrdstone dorsal shard."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._phase: float = (monster.home_x * 2.9 + monster.home_z * 2.3) % 6.28

        fur_soot = (66, 68, 66)
        fur_dark = (44, 46, 46)
        tail_rgb = (148, 128, 124)
        wyrd_eye = (138, 255, 98)

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        part((0.0, 0.08, -0.02), (0.15, 0.11, 0.24), fur_soot)
        part((0.0, 0.09, 0.13), (0.10, 0.085, 0.12), fur_soot)
        part((0.0, 0.078, 0.20), (0.044, 0.04, 0.04), tail_rgb)
        part((-0.062, 0.15, 0.09), (0.06, 0.06, 0.028), fur_dark, rot=(0, 14, 10))
        part((0.062, 0.15, 0.09), (0.06, 0.06, 0.028), fur_dark, rot=(0, -14, -10))
        part((-0.056, 0.108, 0.155), (0.026, 0.026, 0.026), wyrd_eye, emissive=True)
        part((0.056, 0.108, 0.155), (0.026, 0.026, 0.026), wyrd_eye, emissive=True)
        part((0.0, 0.16, -0.03), (0.045, 0.075, 0.045), wyrd_eye, rot=(12, 20, -10), emissive=True)
        self.tail = part((0.0, 0.055, -0.24), (0.026, 0.024, 0.26), tail_rgb, rot=(8, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.24, 0.015, 0.30),
            color=color.rgba32(14, 16, 14, 95),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.02, monster.z),
        )

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.02, m.z)
        if not m.alive:
            self.body_pivot.rotation_z = 90.0
            self.body_pivot.y = -0.02
            return
        skitter = math.sin(m.walk_phase * 2.4) * m.speed_ratio
        self.body_pivot.y = abs(skitter) * 0.022
        self.tail.rotation_y = math.sin(time_s * 9.0 + self._phase) * (20.0 if m.speed_ratio > 0.15 else 6.0)


class ThreeEyedCrowVisual:
    """Soot-black Cinderstead crow bearing a faintly glowing green third eye on its brow."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 3.1) % 6.28

        feather = (30, 32, 36)
        wing_rgb = (44, 48, 54)
        beak_rgb = (164, 152, 92)
        leg_rgb = (84, 78, 66)
        wyrd_eye = (132, 252, 96)

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        # Slender crow legs
        part((-0.045, 0.06, 0.0), (0.025, 0.12, 0.025), leg_rgb)
        part((0.045, 0.06, 0.0), (0.025, 0.12, 0.025), leg_rgb)
        # Sleek charcoal torso, folded wings & fanned tail
        part((0.0, 0.19, 0.0), (0.16, 0.15, 0.24), feather)
        self.wing_l = part((-0.105, 0.19, -0.01), (0.042, 0.11, 0.21), wing_rgb, rot=(0, 0, -6))
        self.wing_r = part((0.105, 0.19, -0.01), (0.042, 0.11, 0.21), wing_rgb, rot=(0, 0, 6))
        part((0.0, 0.16, -0.18), (0.12, 0.04, 0.16), wing_rgb, rot=(18, 0, 0))
        # Head, beak & three glowing green eyes (two side eyes + central brow third eye)
        part((0.0, 0.30, 0.11), (0.13, 0.12, 0.14), feather)
        part((0.0, 0.285, 0.23), (0.048, 0.042, 0.11), beak_rgb)
        part((-0.068, 0.315, 0.145), (0.022, 0.022, 0.022), wyrd_eye, emissive=True)
        part((0.068, 0.315, 0.145), (0.022, 0.022, 0.022), wyrd_eye, emissive=True)
        part((0.0, 0.328, 0.185), (0.026, 0.024, 0.024), wyrd_eye, emissive=True)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.24, 0.015, 0.28),
            color=color.rgba32(12, 14, 16, 95),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.02, monster.z),
        )

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            return
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.02, m.z)
        if not m.alive:
            self.body_pivot.rotation_z = 90.0
            self.body_pivot.y = -0.02
            return
        hop = abs(math.sin(m.walk_phase * 2.0)) * m.speed_ratio
        self.body_pivot.y = hop * 0.08
        flap = math.sin(time_s * 6.0 + self._phase) * (18.0 if m.speed_ratio > 0.15 else 3.0)
        self.wing_l.rotation_z = -6.0 - flap
        self.wing_r.rotation_z = 6.0 + flap

