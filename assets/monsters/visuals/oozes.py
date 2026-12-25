"""Ooze & elemental anomaly 3D monster rigs."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate


class OzoneVisual:
    """Small squat yellow-and-brown flan-like pudding Humanoid with melted eyes and a scooping mouth."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Ozone rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self.body = Entity(parent=self.body_pivot, y=-0.09)  # rests the lowest tier on the floor
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.3 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            ent = Entity(
                parent=par or self.body,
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

        custard = (232, 198, 56)
        custard_mid = (218, 178, 46)
        top_toasted = (190, 136, 44)      # slightly browner toasted top (lighter than bottom caramel)
        mouth_void = (52, 24, 12)
        eye_orange = (228, 104, 24)
        eye_glow = (255, 178, 68)


        # Squat blocky trapezoid wedge tapering smoothly upward from wide base to slightly browner flat top
        part((0.0, 0.20, 0.0), (0.98, 0.22, 0.94), custard)
        part((0.0, 0.40, 0.0), (0.90, 0.20, 0.86), custard_mid)
        part((0.0, 0.56, 0.0), (0.82, 0.14, 0.78), custard)
        # Slightly browner flat toasted-custard top cap
        part((0.0, 0.65, 0.0), (0.76, 0.07, 0.72), top_toasted)

        # Oversized chunky melted orange eyes with warm glowing amber centers
        part((-0.19, 0.43, 0.46), (0.24, 0.22, 0.08), eye_orange, rot=(0, 0, -8))
        part((-0.17, 0.44, 0.51), (0.10, 0.10, 0.04), eye_glow, emissive=True)
        part((-0.24, 0.30, 0.47), (0.09, 0.09, 0.06), eye_orange)

        part((0.19, 0.45, 0.46), (0.24, 0.22, 0.08), eye_orange, rot=(0, 0, 10))
        part((0.17, 0.46, 0.51), (0.10, 0.10, 0.04), eye_glow, emissive=True)
        part((0.23, 0.32, 0.47), (0.09, 0.08, 0.06), eye_orange)

        # Single continuous zig-zag mouth line across the lower front face
        self.scoop_lip = Entity(parent=self.body, position=(0.0, 0.21, 0.48))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), mouth_void, par=self.scoop_lip, rot=(0, 0, z_rot))

        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(255, 232, 148), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Ozone for this frame: attack swing, hit flash, enrage tint, health bar, nameplate."""
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg

        if not m.alive:
            splat = min(1.0, m.death_timer / 0.40)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Exaggerated gelatinous flan undulation (strong squash/stretch + counter-phase wobble & jelly tilt!)
        wobble = math.sin(time_s * 5.8 + self._phase)
        wobble_z = math.cos(time_s * 5.2 + self._phase)
        stretch_x = 1.0 + 0.16 * wobble
        squash_y = 1.0 - 0.14 * wobble
        stretch_z = 1.0 + 0.13 * wobble_z
        self.body_pivot.scale = (stretch_x, squash_y, stretch_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.8 + self._phase) * 5.5

        # Scooping upward attack motion with makeshift mouth
        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.21 + 0.14 * p
            self.body_pivot.rotation_x = -14.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.21
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(255, 145, 118)
                elif enraged:
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.25 + 65)), int(rgb[1] * 0.62), int(rgb[2] * 0.55))
                else:
                    ent.color = color.rgb32(*rgb)

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 1.15, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.13 * ratio
            self.hp_fill.position = (ux - 0.065 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]" + (" (ENRAGED)" if enraged else "")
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


class InkBlotVisual:
    """Jet-black squat wedge Ooze with stark white melted eyes and exaggerated gelatinous undulation."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self.body = Entity(parent=self.body_pivot, y=-0.09)  # rests the lowest tier on the floor
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.7 + monster.home_z * 1.5) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            ent = Entity(
                parent=par or self.body,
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

        ink_deep = (14, 14, 20)
        ink_mid = (22, 22, 30)
        ink_sheen = (34, 34, 46)
        eye_white = (248, 250, 255)
        eye_drip = (212, 218, 228)


        # Squat blocky jet-black trapezoid wedge tapering upward
        part((0.0, 0.20, 0.0), (0.98, 0.22, 0.94), ink_deep)
        part((0.0, 0.40, 0.0), (0.90, 0.20, 0.86), ink_mid)
        part((0.0, 0.56, 0.0), (0.82, 0.14, 0.78), ink_deep)
        part((0.0, 0.65, 0.0), (0.76, 0.07, 0.72), ink_sheen)

        # Smaller stark glowing white melted eyes
        part((-0.17, 0.44, 0.46), (0.14, 0.13, 0.07), eye_white, rot=(0, 0, -8), emissive=True)
        part((-0.20, 0.35, 0.482), (0.055, 0.055, 0.05), eye_drip, emissive=True)

        part((0.17, 0.45, 0.46), (0.14, 0.13, 0.07), eye_white, rot=(0, 0, 10), emissive=True)
        part((0.20, 0.36, 0.482), (0.055, 0.05, 0.05), eye_drip, emissive=True)

        # Single continuous zig-zag mouth line across the lower front face (pale silver-white so it reads on jet-black!)
        self.scoop_lip = Entity(parent=self.body, position=(0.0, 0.21, 0.48))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), eye_drip, par=self.scoop_lip, rot=(0, 0, z_rot), emissive=True)

        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(228, 232, 244), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Ink Blot for this frame: attack swing, hit flash, enrage tint, health bar, nameplate."""
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg

        if not m.alive:
            splat = min(1.0, m.death_timer / 0.40)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Exaggerated gelatinous undulation
        wobble = math.sin(time_s * 5.8 + self._phase)
        wobble_z = math.cos(time_s * 5.2 + self._phase)
        self.body_pivot.scale = (1.0 + 0.16 * wobble, 1.0 - 0.14 * wobble, 1.0 + 0.13 * wobble_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.8 + self._phase) * 5.5

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.20 + 0.14 * p
            self.body_pivot.rotation_x = -14.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.20
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(210, 218, 240)
                elif enraged:
                    ent.color = color.rgb32(min(255, rgb[0] + 95), rgb[1], rgb[2])
                else:
                    ent.color = color.rgb32(*rgb)

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 1.15, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.13 * ratio
            self.hp_fill.position = (ux - 0.065 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]" + (" (ENRAGED)" if enraged else "")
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


class MagmaVisual(InkBlotVisual):
    """Lava-red Ooze with a basalt crust, glowing molten veins and yellow-orange eyes.

    Shares Ink Blot's squat wedge silhouette, undulation and scooping attack (`InkBlotVisual.update`).
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Magma rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self.body = Entity(parent=self.body_pivot, y=-0.09)  # rests the lowest tier on the floor
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.1 + monster.home_z * 1.7) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False):
            ent = Entity(
                parent=par or self.body,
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

        lava_deep = (164, 28, 16)
        lava_mid = (200, 44, 18)
        lava_top = (128, 26, 18)
        molten = (255, 122, 24)
        molten_hot = (255, 190, 48)
        eye_yellow = (255, 224, 56)
        eye_orange = (255, 140, 20)
        mouth_glow = (255, 168, 40)


        # Squat lava wedge under a darker, half-cooled cap
        part((0.0, 0.20, 0.0), (0.98, 0.22, 0.94), lava_deep)
        part((0.0, 0.40, 0.0), (0.90, 0.20, 0.86), lava_mid)
        part((0.0, 0.56, 0.0), (0.82, 0.14, 0.78), lava_deep)
        part((0.0, 0.65, 0.0), (0.76, 0.07, 0.72), lava_top)

        # Molten pools bubbling through the cap
        part((-0.14, 0.690, -0.08), (0.28, 0.025, 0.22), molten, emissive=True)
        part((0.18, 0.690, 0.14), (0.18, 0.025, 0.16), molten_hot, emissive=True)
        part((0.17, 0.695, -0.19), (0.10, 0.035, 0.10), molten_hot, emissive=True)

        # Glowing veins down the flanks and back, each standing slightly proud of its tier
        for side in (-1.0, 1.0):
            part((side * 0.492, 0.20, 0.12), (0.022, 0.17, 0.07), molten, emissive=True)
            part((side * 0.492, 0.15, -0.22), (0.022, 0.09, 0.16), molten_hot, emissive=True)
            part((side * 0.452, 0.40, -0.06), (0.022, 0.17, 0.08), molten, emissive=True)
        part((-0.18, 0.20, -0.472), (0.08, 0.17, 0.022), molten, emissive=True)
        part((0.16, 0.40, -0.432), (0.07, 0.17, 0.022), molten_hot, emissive=True)

        # Yellow eyes with orange melt dripping beneath
        part((-0.17, 0.44, 0.46), (0.15, 0.13, 0.07), eye_yellow, rot=(0, 0, -8), emissive=True)
        part((-0.17, 0.44, 0.502), (0.06, 0.07, 0.02), eye_orange, emissive=True)
        part((-0.20, 0.35, 0.462), (0.055, 0.055, 0.05), eye_orange, emissive=True)

        part((0.17, 0.45, 0.46), (0.15, 0.13, 0.07), eye_yellow, rot=(0, 0, 10), emissive=True)
        part((0.17, 0.45, 0.502), (0.06, 0.07, 0.02), eye_orange, emissive=True)
        part((0.20, 0.36, 0.462), (0.055, 0.05, 0.05), eye_orange, emissive=True)

        # Zig-zag maw glowing from the heat inside
        self.scoop_lip = Entity(parent=self.body, position=(0.0, 0.21, 0.48))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), mouth_glow, par=self.scoop_lip, rot=(0, 0, z_rot), emissive=True)

        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(255, 186, 112), use_tags=False, enabled=False),
            10,
        )


class QuicksilverVisual:
    """Gleaming liquid-chrome/mercury Ooze with a pure faceless liquid-metal dome,
    specular metallic highlights, and 50% split scaling.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self.body = Entity(parent=self.body_pivot, y=-0.11)  # rests the lowest tier on the floor
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.3 + monster.home_z * 1.9) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgb, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            ent = Entity(
                parent=par or self.body,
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

        chrome_deep = (96, 108, 124)
        chrome_base = (128, 140, 158)
        chrome_mid = (188, 200, 214)
        chrome_bright = (226, 236, 248)
        chrome_spec = (248, 252, 255)


        # Faceless layered liquid-chrome dome tapering upward with beveled metallic contours
        part((0.0, 0.22, 0.0), (1.00, 0.22, 0.96), chrome_mid)
        part((0.0, 0.24, 0.0), (0.90, 0.20, 0.86), chrome_base, rot=(0, 45, 0))
        part((0.0, 0.41, 0.0), (0.92, 0.20, 0.88), chrome_bright)
        part((0.0, 0.43, 0.0), (0.82, 0.18, 0.78), chrome_mid, rot=(0, 45, 0))
        part((0.0, 0.57, 0.0), (0.80, 0.14, 0.76), chrome_mid)
        part((0.0, 0.67, 0.0), (0.66, 0.08, 0.62), chrome_bright)
        part((0.0, 0.73, 0.0), (0.46, 0.05, 0.44), chrome_spec, emissive=True)
        # Sleek mirror-like specular surface streaks across the mercury dome (no face or orbiting spheres)
        part((-0.25, 0.49, 0.34), (0.20, 0.16, 0.10), chrome_spec, rot=(-14, 18, 0), emissive=True)
        part((0.26, 0.35, -0.29), (0.18, 0.13, 0.10), chrome_spec, rot=(12, -20, 0), emissive=True)

        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(228, 244, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Quicksilver for this frame: attack swing, hit flash, enrage tint, health bar, nameplate."""
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        b_sc = float(getattr(m, "body_scale", 1.0))

        if not m.alive:
            splat = min(1.0, m.death_timer / 0.40)
            self.body_pivot.scale = (b_sc * (1.0 + 0.45 * splat), b_sc * max(0.18, 1.0 - 0.80 * splat), b_sc * (1.0 + 0.45 * splat))
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        # Quick liquid-mercury shimmer undulation
        wobble = math.sin(time_s * 6.8 + self._phase)
        wobble_z = math.cos(time_s * 6.2 + self._phase)
        self.body_pivot.scale = (b_sc * (1.0 + 0.15 * wobble), b_sc * (1.0 - 0.13 * wobble), b_sc * (1.0 + 0.13 * wobble_z))
        self.body_pivot.rotation_z = math.sin(time_s * 4.5 + self._phase) * 5.0

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.body_pivot.rotation_x = -14.0 * p
        else:
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgb32(255, 255, 255)
                elif enraged:
                    ent.color = color.rgb32(min(255, int(rgb[0] * 1.18 + 30)), int(rgb[1] * 0.72), int(rgb[2] * 0.72))
                else:
                    ent.color = color.rgb32(*rgb)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_plate(Vec3(m.x, m.y + 1.18 * b_sc, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.13 * ratio
                self.hp_fill.scale = (max(0.0001, fw), 0.010)
                self.hp_fill.position = (ux - (0.13 - fw) * 0.5, uy)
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


class CosmicTearVisual:
    """Larger translucent midnight-indigo Ooze representing a living tear in the fabric of space:
    suspended glowing stars, pink/cyan nebula specks, a miniature orbiting ringed planet inside,
    and jagged starlight rift seams around its undulating silhouette.
    """

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Cosmic Tear rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self.body = Entity(parent=self.body_pivot, y=-0.09)  # rests the lowest tier on the floor
        self._parts: list[tuple[Entity, tuple[int, int, int, int]]] = []
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.5) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgba, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            if len(rgba) == 3:
                col = color.rgb32(*rgba)
                rgba_t = (rgba[0], rgba[1], rgba[2], 255)
            else:
                col = color.rgba32(*rgba)
                rgba_t = rgba
            ent = Entity(
                parent=par or self.body,
                model=model,
                position=pos,
                scale=scale,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((ent, rgba_t))
            return ent

        # Larger (~1.22x) translucent deep-space membrane layers
        neb_outer = (22, 12, 52, 182)
        neb_mid = (36, 18, 78, 168)
        neb_crown = (54, 24, 108, 158)
        rift_glow = (188, 124, 255)
        star_white = (252, 250, 255)
        neb_pink = (255, 118, 214)
        neb_cyan = (96, 232, 255)

        part((0.0, 0.24, 0.0), (1.24, 0.30, 1.20), neb_outer)
        part((0.0, 0.50, 0.0), (1.12, 0.26, 1.08), neb_mid)
        part((0.0, 0.72, 0.0), (0.98, 0.18, 0.94), neb_crown)
        part((0.0, 0.85, 0.0), (0.86, 0.08, 0.82), (82, 42, 148, 164))

        # Tiny glowing star sparkles drifting just outside the translucent cosmic membrane
        for sx, sy, sz, s_col, s_sz in (
            (-0.68, 0.44, 0.16, star_white, 0.055),
            (-0.60, 0.62, -0.18, neb_cyan, 0.045),
            (0.66, 0.50, -0.12, star_white, 0.055),
            (0.58, 0.34, 0.24, neb_pink, 0.045),
            (0.06, 0.96, -0.16, star_white, 0.052),
            (-0.14, 0.92, 0.12, neb_cyan, 0.042),
        ):
            part((sx, sy, sz), (s_sz, s_sz, s_sz), s_col, rot=(35, 45, 20), emissive=True)

        # Miniature golden-yellow ringed planet with a circular copper-amber ring floating inside the core!
        self._planet_pivot = Entity(parent=self.body, position=(0.0, 0.46, 0.0))
        part((0.0, 0.0, 0.0), (0.28, 0.28, 0.28), (255, 218, 54), par=self._planet_pivot, model="sphere", emissive=True)
        ring_tilt = Entity(parent=self._planet_pivot, rotation=(24, 0, 18))
        ring_col = (236, 118, 48)
        n_ring = 10
        ring_r = 0.27
        for ri in range(n_ring):
            ang = ri * (math.tau / n_ring)
            part(
                (math.cos(ang) * ring_r, 0.0, math.sin(ang) * ring_r),
                (0.065, 0.024, 0.19),
                ring_col,
                par=ring_tilt,
                rot=(0.0, -math.degrees(ang), 0.0),
                emissive=True,
            )

        # 10 tiny glowing suspended stars & pink/cyan nebula specks drifting inside
        self._stars: list[tuple[Entity, float, float, float]] = []
        star_pal = (star_white, neb_pink, neb_cyan, star_white, rift_glow)
        for i in range(10):
            ang = i * (math.tau / 10.0) + 0.2
            rad = 0.26 + (i % 3) * 0.12
            sy = 0.22 + (i % 5) * 0.13
            sc = 0.055 if i % 2 == 0 else 0.042
            st = part(
                (math.cos(ang) * rad, sy, math.sin(ang) * rad),
                (sc, sc, sc),
                star_pal[i % len(star_pal)],
                rot=(20 * i, 35 * i, 15 * i),
                emissive=True,
            )
            self._stars.append((st, ang, rad, sy))

        # Bright star-white melted eyes with violet nebula drips
        part((-0.22, 0.56, 0.58), (0.17, 0.15, 0.08), star_white, rot=(0, 0, -9), emissive=True)
        part((-0.26, 0.45, 0.608), (0.065, 0.065, 0.05), neb_cyan, emissive=True)
        part((0.22, 0.57, 0.58), (0.17, 0.15, 0.08), star_white, rot=(0, 0, 11), emissive=True)
        part((0.26, 0.46, 0.608), (0.065, 0.06, 0.05), neb_pink, emissive=True)

        # Glowing violet-pink zig-zag mouth line across the front
        self.scoop_lip = Entity(parent=self.body, position=(0.0, 0.27, 0.60))
        for zi, zx in enumerate((-0.26, -0.156, -0.052, 0.052, 0.156, 0.26)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.135, 0.036, 0.04), rift_glow, par=self.scoop_lip, rot=(0, 0, z_rot), emissive=True)

        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.58, color=color.rgb32(232, 206, 255), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Cosmic Tear for this frame: attack swing, hit flash, enrage tint, health bar, nameplate."""
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg

        if not m.alive:
            splat = min(1.0, m.death_timer / 0.42)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        wobble = math.sin(time_s * 4.6 + self._phase)
        wobble_z = math.cos(time_s * 4.2 + self._phase)
        self.body_pivot.scale = (1.0 + 0.13 * wobble, 1.0 - 0.11 * wobble, 1.0 + 0.12 * wobble_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.0 + self._phase) * 4.5
        self._planet_pivot.rotation_y = time_s * 48.0
        self._planet_pivot.y = 0.46 + math.sin(time_s * 2.4 + self._phase) * 0.05

        for idx, (st, base_ang, rad, sy) in enumerate(self._stars):
            ang = base_ang + time_s * (0.45 if idx % 2 == 0 else -0.35)
            st.position = (math.cos(ang) * rad, sy + 0.03 * math.sin(time_s * 3.1 + idx), math.sin(ang) * rad)

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.27 + 0.15 * p
            self.body_pivot.rotation_x = -12.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.27
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgba in self._parts:
                if flashing:
                    ent.color = color.rgba32(236, 206, 255, rgba[3])
                elif enraged:
                    ent.color = color.rgba32(min(255, rgba[0] + 75), max(0, rgba[1] - 6), rgba[2], rgba[3])
                else:
                    ent.color = color.rgba32(*rgba)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_plate(Vec3(m.x, m.y + 1.42, m.z))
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


class SeaweedVisual:
    """Semi-translucent sea-green jelly Ooze with a bright coral-orange starfish and colorful shells suspended inside."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Seaweed rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self.body = Entity(parent=self.body_pivot, y=-0.08)  # rests the lowest tier on the floor
        self._parts: list[tuple[Entity, tuple[int, int, int, int]]] = []
        self._phase: float = (monster.home_x * 2.1 + monster.home_z * 1.7) % 6.28
        self._was_flashing: bool = False
        self._was_enraged: bool = False
        self._last_label: str = ""

        def part(pos, scale, rgba, par=None, rot=(0, 0, 0), emissive: bool = False, model: str = "cube"):
            if len(rgba) == 3:
                col = color.rgb32(*rgba)
                rgba_t = (rgba[0], rgba[1], rgba[2], 255)
            else:
                col = color.rgba32(*rgba)
                rgba_t = rgba
            ent = Entity(
                parent=par or self.body,
                model=model,
                position=pos,
                scale=scale,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((ent, rgba_t))
            return ent

        # Semi-translucent sea-green / kelp-emerald gelatinous Ooze membrane
        kelp_outer = (34, 132, 82, 174)
        kelp_mid = (52, 168, 106, 158)
        kelp_crown = (76, 198, 132, 148)
        eye_foam = (242, 255, 250)
        eye_aqua = (134, 242, 224)
        mouth_col = (164, 248, 212)

        part((0.0, 0.21, 0.0), (1.08, 0.26, 1.04), kelp_outer)
        part((0.0, 0.44, 0.0), (0.98, 0.22, 0.94), kelp_mid)
        part((0.0, 0.62, 0.0), (0.86, 0.15, 0.82), kelp_crown)
        part((0.0, 0.72, 0.0), (0.76, 0.07, 0.72), (104, 218, 156, 152))

        # Bright coral-orange 5-pointed starfish suspended inside the translucent jelly!
        self._starfish_pivot = Entity(parent=self.body, position=(0.04, 0.40, 0.02), rotation=(18, 12, -16))
        star_col = (252, 112, 62)
        star_center = (255, 164, 88)
        part((0.0, 0.0, 0.0), (0.12, 0.06, 0.12), star_center, par=self._starfish_pivot, emissive=True)
        for si in range(5):
            ang = si * (math.tau / 5.0)
            part(
                (math.cos(ang) * 0.12, 0.0, math.sin(ang) * 0.12),
                (0.18, 0.045, 0.055),
                star_col,
                par=self._starfish_pivot,
                rot=(0.0, -math.degrees(ang), 0.0),
                emissive=True,
            )

        # Colorful pastel seashells & tiny air bubbles suspended inside the jelly
        self._shells: list[tuple[Entity, float, float, float]] = []
        shell_specs = (
            (-0.24, 0.26, 0.14, (0.14, 0.06, 0.12), (248, 160, 194)),   # Shell-pink scallop
            (0.24, 0.24, -0.16, (0.12, 0.10, 0.10), (252, 218, 76)),    # Sunny-yellow spiral shell
            (-0.18, 0.54, -0.18, (0.13, 0.07, 0.11), (192, 148, 244)),  # Lavender clam shell
            (0.20, 0.52, 0.16, (0.11, 0.06, 0.10), (84, 218, 232)),     # Turquoise shell
            (-0.04, 0.20, -0.22, (0.06, 0.06, 0.06), (236, 252, 255)),  # Pearl bubble
            (0.12, 0.60, -0.04, (0.05, 0.05, 0.05), (236, 252, 255)),   # Pearl bubble
        )
        for idx, (sx, sy, sz, ssc, srgb) in enumerate(shell_specs):
            ang0 = math.atan2(sz, sx)
            rad0 = math.hypot(sx, sz)
            sh = part((sx, sy, sz), ssc, srgb, rot=(18 * idx, 32 * idx, 14 * idx), emissive=True)
            self._shells.append((sh, ang0, rad0, sy))

        # Soft seafoam-white melted eyes & pale aqua zig-zag mouth
        part((-0.18, 0.46, 0.49), (0.14, 0.13, 0.07), eye_foam, rot=(0, 0, -8), emissive=True)
        part((-0.21, 0.37, 0.512), (0.055, 0.055, 0.05), eye_aqua, emissive=True)
        part((0.18, 0.47, 0.49), (0.14, 0.13, 0.07), eye_foam, rot=(0, 0, 10), emissive=True)
        part((0.21, 0.38, 0.512), (0.055, 0.05, 0.05), eye_aqua, emissive=True)

        self.scoop_lip = Entity(parent=self.body, position=(0.0, 0.22, 0.51))
        for zi, zx in enumerate((-0.22, -0.132, -0.044, 0.044, 0.132, 0.22)):
            z_rot = 38 if zi % 2 == 0 else -38
            part((zx, 0.0, 0.02), (0.115, 0.032, 0.04), mouth_col, par=self.scoop_lip, rot=(0, 0, z_rot), emissive=True)

        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(188, 250, 216), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Seaweed for this frame: attack swing, hit flash, enrage tint, health bar, nameplate."""
        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg

        if not m.alive:
            splat = min(1.0, m.death_timer / 0.42)
            self.body_pivot.scale = (1.0 + 0.45 * splat, max(0.18, 1.0 - 0.80 * splat), 1.0 + 0.45 * splat)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        wobble = math.sin(time_s * 5.0 + self._phase)
        wobble_z = math.cos(time_s * 4.5 + self._phase)
        self.body_pivot.scale = (1.0 + 0.14 * wobble, 1.0 - 0.12 * wobble, 1.0 + 0.12 * wobble_z)
        self.body_pivot.rotation_z = math.sin(time_s * 3.2 + self._phase) * 4.8
        self._starfish_pivot.rotation_y = time_s * 24.0
        self._starfish_pivot.y = 0.40 + math.sin(time_s * 2.6 + self._phase) * 0.04

        for idx, (sh, ang0, rad0, sy) in enumerate(self._shells):
            ang = ang0 + time_s * (0.28 if idx % 2 == 0 else -0.22)
            sh.position = (math.cos(ang) * rad0, sy + 0.025 * math.sin(time_s * 2.8 + idx), math.sin(ang) * rad0)

        if m.attack_swing_timer > 0.0:
            p = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
            self.scoop_lip.rotation_x = -46.0 * p
            self.scoop_lip.y = 0.22 + 0.14 * p
            self.body_pivot.rotation_x = -12.0 * p
        else:
            self.scoop_lip.rotation_x = 0.0
            self.scoop_lip.y = 0.22
            self.body_pivot.rotation_x = 0.0

        flashing = m.hit_flash_timer > 0.0
        enraged = m.is_enraged
        if flashing != self._was_flashing or enraged != self._was_enraged:
            self._was_flashing = flashing
            self._was_enraged = enraged
            for ent, rgba in self._parts:
                if flashing:
                    ent.color = color.rgba32(210, 255, 232, rgba[3])
                elif enraged:
                    ent.color = color.rgba32(min(255, rgba[0] + 95), max(0, rgba[1] - 20), rgba[2], rgba[3])
                else:
                    ent.color = color.rgba32(*rgba)

        if show_ui and dist2 < 32.0 * 32.0:
            p2d = _world_to_plate(Vec3(m.x, m.y + 1.24, m.z))
            if p2d is not None:
                _set_enabled(self.hp_bg, True)
                _set_enabled(self.hp_fill, True)
                _set_enabled(self.label_text, True)
                ux, uy = p2d
                ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
                self.hp_bg.position = (ux, uy)
                fw = 0.13 * ratio
                self.hp_fill.scale = (max(0.0001, fw), 0.010)
                self.hp_fill.position = (ux - (0.13 - fw) * 0.5, uy)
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


# (core_pos, core_scale) of each neon-green block in the condensed, swamp-thing-like humanoid silhouette.
# The same blocks scatter and drift apart in Mist form; every box edge differs from its overlapping neighbours so
# nothing is coplanar (>= 0.006u separation), which also keeps the translucent shell free of Z-fighting.
_ECTO_BLOCKS: tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...] = (
    ((0.00, 0.34, 0.00), (0.44, 0.52, 0.36)),    # wisp-tapered lower body (it floats; no legs)
    ((0.04, 0.78, 0.02), (0.62, 0.44, 0.47)),    # hips / waist
    ((0.00, 1.22, 0.00), (0.86, 0.50, 0.55)),    # torso
    ((-0.03, 1.62, -0.02), (1.02, 0.46, 0.61)),  # heavy chest
    ((0.00, 1.80, -0.27), (0.70, 0.43, 0.33)),   # hunched back mass
    ((0.00, 2.08, 0.05), (0.52, 0.47, 0.49)),    # lumpy head
    ((-0.22, 2.40, 0.01), (0.19, 0.25, 0.21)),   # swamp-moss tuft
    ((0.15, 2.37, -0.04), (0.23, 0.17, 0.17)),   # swamp-moss tuft
    ((-0.64, 1.70, 0.01), (0.44, 0.42, 0.43)),   # left shoulder
    ((0.64, 1.72, -0.01), (0.46, 0.40, 0.41)),   # right shoulder
    ((-0.78, 1.20, 0.05), (0.31, 0.64, 0.33)),   # left upper arm
    ((0.78, 1.18, 0.03), (0.33, 0.66, 0.31)),    # right upper arm
    ((-0.84, 0.66, 0.12), (0.38, 0.52, 0.40)),   # left heavy fist
    ((0.84, 0.64, 0.10), (0.40, 0.55, 0.37)),    # right heavy fist
    ((-0.34, 0.98, 0.30), (0.17, 0.36, 0.15)),   # dangling vine
    ((0.31, 0.92, 0.31), (0.15, 0.42, 0.17)),    # dangling vine
    ((0.18, 1.12, -0.36), (0.19, 0.44, 0.15)),   # dangling vine (back)
    ((-0.26, 0.40, 0.22), (0.21, 0.30, 0.19)),   # trailing wisp
    ((0.27, 0.30, -0.19), (0.23, 0.26, 0.21)),   # trailing wisp
    ((0.00, 1.50, 0.34), (0.54, 0.31, 0.12)),    # glistening chest slab
)


class EctoplasmVisual:
    """Floating neon-green ghostly mass: scattered pulsing Mist blocks that condense into a Swamp-Thing-like Core.

    The nebulous shell reuses the Astral Realm fog-gate swirl texture (`world/fog_gate.py`) with counter-shifting UV
    scroll per block, so the mist visibly churns like the Mushroom Hollow portal. `monster.form_blend` (0 mist -> 1 core)
    drives the morph: blocks lerp from drifting orbit offsets into the humanoid layout, grow denser and darker.
    """

    HOVER_MIST = 0.55
    HOVER_CORE = 0.22

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Ectoplasm rig under `world_root`, with its health bar, nameplate."""
        self.monster = monster
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)
        self._phase: float = (monster.home_x * 1.9 + monster.home_z * 2.4) % 6.28
        self._was_flashing: bool = False
        self._last_label: str = ""
        try:
            from world.fog_gate import get_swirling_fog_texture

            tex = get_swirling_fog_texture(
                "ectoplasm_neon",
                trough_rgb=(6.0, 120.0, 42.0),
                body_rgb=(52.0, 240.0, 96.0),
                crest_rgb=(206.0, 255.0, 190.0),
                alpha_min=170.0,
                alpha_span=80.0,
            )
        except ImportError:  # headless wiki export shims panda3d; the flat neon colour is enough there
            tex = None
        self._blocks: list[Entity] = []
        for i, (pos, scale) in enumerate(_ECTO_BLOCKS):
            ent = Entity(
                parent=self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                texture=tex,
                color=color.rgba32(150, 255, 170, 200),
                shader=unlit_shader,
                unlit=True,
            )
            self._blocks.append(ent)
        # Glowing hollow eyes on the head: they flare in Core form and fade to faint embers in Mist.
        self._eyes: list[Entity] = []
        for ex in (-0.13, 0.13):
            self._eyes.append(
                Entity(
                    parent=self.body_pivot,
                    model="cube",
                    position=(ex, 2.12, 0.30),
                    scale=(0.13, 0.06, 0.04),
                    color=color.rgb32(236, 255, 210),
                    shader=unlit_shader,
                    unlit=True,
                )
            )
        # Soft inner nucleus that pulses inside the mass (always visible through the translucent shell).
        self.nucleus = Entity(
            parent=self.body_pivot,
            model="cube",
            position=(0.0, 1.30, 0.0),
            scale=(0.30, 0.30, 0.30),
            color=color.rgba32(214, 255, 200, 230),
            shader=unlit_shader,
            unlit=True,
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.136, 0.015), color=color.rgba32(14, 16, 24, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.13, 0.010), color=color.rgb32(236, 56, 48), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(190, 255, 200), use_tags=False, enabled=False),
            10,
        )

    def destroy_all(self) -> None:
        for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
            destroy(ent)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Ectoplasm for this frame: attack swing, hit flash, enrage tint, health bar, nameplate."""
        from world.fog_gate import swirling_fog_uv_offset

        m = self.monster
        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if m.removed:
            for ent in (self.root, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg

        if not m.alive:
            # Dissipates: blocks spread outward and sink while the whole mass fades.
            k = min(1.0, m.death_timer / 0.60)
            self.body_pivot.scale = (1.0 + 0.9 * k, max(0.1, 1.0 - 0.85 * k), 1.0 + 0.9 * k)
            for ent in self._blocks:
                ent.alpha = max(0.0, 0.8 * (1.0 - k))
            _set_enabled(self.nucleus, False)
            for e in self._eyes:
                _set_enabled(e, False)
            _set_enabled(self.hp_bg, False)
            _set_enabled(self.hp_fill, False)
            _set_enabled(self.label_text, False)
            return

        b = float(getattr(m, "form_blend", 0.0))
        b = b * b * (3.0 - 2.0 * b)  # smoothstep
        mist = 1.0 - b
        t = time_s
        ph = self._phase
        hover = (self.HOVER_MIST * mist + self.HOVER_CORE * b) + 0.07 * math.sin(t * 1.7 + ph)
        self.body_pivot.position = (0.0, hover, 0.0)
        self.body_pivot.scale = (1.0, 1.0, 1.0)
        # Core sways ponderously like a lumbering swamp thing; mist wobbles loosely.
        self.body_pivot.rotation_z = math.sin(t * 1.3 + ph) * (2.5 * b + 4.0 * mist)

        pulse = 0.5 + 0.5 * math.sin(t * 5.2 + ph)  # bright pulse, strongest in Mist
        spread = 1.0 + 0.85 * mist  # blocks drift apart in Mist
        flashing = m.hit_flash_timer > 0.0
        swing = 0.0
        if m.attack_swing_timer > 0.0:
            swing = math.sin(min(1.0, max(0.0, 1.0 - m.attack_swing_timer / 0.30)) * math.pi)
        for i, ent in enumerate(self._blocks):
            (cx, cy, cz), (sx, sy, sz) = _ECTO_BLOCKS[i]
            a = ph + i * 1.37
            drift = 0.30 * mist
            ent.position = (
                cx * spread + drift * math.sin(t * 0.9 + a),
                (cy - 1.1) * spread + 1.1 + drift * math.sin(t * 1.1 + a * 1.3),
                cz * spread + drift * math.cos(t * 0.8 + a * 0.7),
            )
            if swing and i in (12, 13):  # heavy fists slam forward in Core form
                ent.z = cz + 0.55 * swing * b
                ent.y = cy + 0.25 * swing * b
            grow = 1.0 - 0.30 * mist + 0.22 * mist * math.sin(t * 4.0 + a)
            ent.scale = (sx * grow, sy * grow, sz * grow)
            ent.texture_offset = swirling_fog_uv_offset(
                t + i * 0.37,
                speed_u=0.24 if i % 2 == 0 else -0.29,
                speed_v=0.19 if i % 2 == 0 else -0.17,
                wave_u=0.14,
                wave_v=0.11,
                freq_u=1.45,
                freq_v=1.15,
                use_cos_u=bool(i % 2),
            )
            if flashing:
                ent.color = color.rgba32(235, 255, 235, 235)
            else:
                # Mist: bright, pale and see-through, pulsing. Core: saturated, darker, dense.
                r = int(60 + 120 * mist * pulse + 40 * mist)
                g = int(200 + 55 * mist * pulse)
                bl = int(90 + 90 * mist * pulse)
                al = int(235 * b + (115 + 75 * pulse) * mist)
                ent.color = color.rgba32(min(255, r), min(255, g), min(255, bl), min(255, al))
        self._was_flashing = flashing

        self.nucleus.y = 1.30 + 0.06 * math.sin(t * 2.4 + ph)
        n_s = 0.30 * (0.9 + 0.5 * pulse * mist + 0.15 * b)
        self.nucleus.scale = (n_s, n_s, n_s)
        self.nucleus.rotation_y = t * 60.0
        self.nucleus.alpha = 0.55 + 0.35 * pulse * mist
        for e in self._eyes:
            _set_enabled(e, True)
            e.alpha = 0.25 + 0.75 * b
            e.scale = (0.13, 0.06 * (0.4 + 0.6 * b), 0.04)

        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.7, m.z)) if show_ui else None
        if ui_pos is not None and dist2 <= (30.0 * 30.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.13 * ratio
            self.hp_fill.position = (ux - 0.065 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            form_tag = "Core" if getattr(m, "form", "mist") == "core" else "Mist"
            lbl = f"{m.name} - {form_tag} [{m.hp}/{m.max_hp}]" + (" (ENRAGED)" if m.is_enraged else "")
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
