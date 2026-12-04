"""Ursina 3D visuals for simulated MMO explorers, fishing rods/bobbers, screen-space
nameplates, floating overhead speech bubbles, and the cozy bottom-left MMO chat feed.
"""
from __future__ import annotations

import math

from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, mouse, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.fishing_visuals import create_fish_entity
from assets.npcs.mmo_sim import MMOSimulator, SimulatedPlayer


def _world_to_ui(world_pos: Vec3) -> tuple[float, float] | None:
    """Project a 3D world point to crisp Ursina camera.ui 2D coordinates, or None if behind/offscreen."""
    p_cam = camera.get_relative_point(scene, Point3(world_pos.x, world_pos.y, world_pos.z))
    if p_cam.z <= 0.35:
        return None
    p2d = Point2()
    if not camera.lens.project(p_cam, p2d):
        return None
    if abs(p2d.x) > 1.05 or abs(p2d.y) > 1.05:
        return None
    return (float(p2d.x) * window.aspect_ratio * 0.5, float(p2d.y) * 0.5)


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class WandererVisual:
    """3D articulated explorer rig + fishing rod/bobber + crisp screen-space nameplate & speech bubble."""

    def __init__(self, sim_player: SimulatedPlayer, world_root: Entity, ui_root: Entity) -> None:
        self.sp = sim_player
        prof = sim_player.profile

        self.root = Entity(parent=world_root)
        self.body_pivot = Entity(parent=self.root)

        def part(pos, sc, rgb, par=None):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        # Articulated legs & arms
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.14, 0.50, 0.0))
        part((0, -0.24, 0), (0.20, 0.50, 0.22), (48, 56, 78), par=self.leg_l)
        self.leg_r = Entity(parent=self.body_pivot, position=(0.14, 0.50, 0.0))
        part((0, -0.24, 0), (0.20, 0.50, 0.22), (48, 56, 78), par=self.leg_r)

        # Custom colored cloak, arms, backpack, scarf, head & hat (gender-aware silhouette & hair)
        is_female = getattr(prof, "gender", "male") == "female"
        torso_w = 0.50 if is_female else 0.56
        part((0.0, 0.78, 0.0), (torso_w, 0.58, 0.34), prof.cloak_rgb)
        if is_female:
            # Flared tunic/skirt hem around hips
            skirt_rgb = (max(0, prof.cloak_rgb[0] - 14), max(0, prof.cloak_rgb[1] - 14), max(0, prof.cloak_rgb[2] - 14))
            part((0.0, 0.48, 0.0), (0.58, 0.24, 0.40), skirt_rgb)
        arm_rgb = (max(0, prof.cloak_rgb[0] - 20), max(0, prof.cloak_rgb[1] - 20), max(0, prof.cloak_rgb[2] - 20))
        arm_x = 0.32 if is_female else 0.36
        arm_w = 0.13 if is_female else 0.15
        self.arm_l = Entity(parent=self.body_pivot, position=(-arm_x, 0.96, 0.0))
        part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_l)
        self.arm_r = Entity(parent=self.body_pivot, position=(arm_x, 0.96, 0.0))
        part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_r)

        part((0.0, 0.82, -0.25), (0.40, 0.46, 0.24), prof.pack_rgb)
        part((0.0, 1.09, 0.0), (0.46, 0.14, 0.38), prof.scarf_rgb)
        part((0.0, 1.32, 0.0), (0.38, 0.36, 0.38), (242, 202, 168))
        if is_female:
            hair_rgb = getattr(prof, "hair_rgb", (132, 74, 48))
            # Flowing blocky hair framing sides and back of head + ribbon
            part((0.0, 1.32, -0.18), (0.44, 0.44, 0.14), hair_rgb)
            part((-0.20, 1.28, -0.02), (0.09, 0.38, 0.28), hair_rgb)
            part((0.20, 1.28, -0.02), (0.09, 0.38, 0.28), hair_rgb)
            part((0.0, 1.18, -0.23), (0.26, 0.24, 0.12), hair_rgb)
            part((0.0, 1.46, 0.0), (0.42, 0.07, 0.42), prof.scarf_rgb)
        part((0.0, 1.54, 0.0), (0.64 if is_female else 0.66, 0.10, 0.64 if is_female else 0.66), prof.hat_rgb)
        hat_top = (max(0, prof.hat_rgb[0] - 18), max(0, prof.hat_rgb[1] - 18), max(0, prof.hat_rgb[2] - 18))
        part((0.0, 1.65, 0.0), (0.36, 0.18, 0.36), hat_top)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.84, 0.03, 0.84),
            color=color.rgba32(12, 16, 24, 105),
            shader=unlit_shader,
            unlit=True,
        )

        # Compact 3D fishing gear (rod, line dots, red/white bobber, bite "!")
        self.fish_root = Entity(parent=world_root, enabled=False)
        self.rod_segs = [
            Entity(parent=self.fish_root, model="cube", scale=(0.07, 0.07, 0.34), color=color.rgb32(150, 98, 56), shader=lit_with_shadows_shader)
            for _ in range(4)
        ]
        self.line_dots = [
            Entity(parent=self.fish_root, model="cube", scale=0.045, color=color.rgb32(232, 240, 250), shader=unlit_shader, unlit=True)
            for _ in range(5)
        ]
        self.bobber = Entity(parent=self.fish_root)
        Entity(parent=self.bobber, model="cube", position=(0, 0.06, 0), scale=(0.16, 0.11, 0.16), color=color.rgb32(242, 66, 66), shader=unlit_shader, unlit=True)
        Entity(parent=self.bobber, model="cube", position=(0, -0.04, 0), scale=(0.16, 0.09, 0.16), color=color.rgb32(244, 246, 250), shader=unlit_shader, unlit=True)

        self.bite_bang = Entity(parent=self.fish_root, enabled=False)
        Entity(parent=self.bite_bang, model="cube", position=(0, 0.86, 0), scale=(0.12, 0.34, 0.12), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)
        Entity(parent=self.bite_bang, model="cube", position=(0, 0.52, 0), scale=(0.12, 0.12, 0.12), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)

        self._caught_fish: Entity | None = None
        self._caught_fish_id: int = -1

        # Crisp screen-space nameplate + speech bubble in camera.ui with strict fixed draw bins!
        self.name_bg = _ui_layer(
            Entity(
                parent=ui_root,
                model="quad",
                scale=(0.16, 0.028),
                color=color.rgba32(14, 18, 28, 195),
                enabled=False,
            ),
            4,
        )
        self.name_text = _ui_layer(
            Text(
                parent=ui_root,
                text=f"{prof.handle} [Lv.{prof.fishing_level}]",
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(234, 240, 250),
                use_tags=False,
                enabled=False,
            ),
            6,
        )

        self.bubble_bg = _ui_layer(
            Entity(
                parent=ui_root,
                model="quad",
                scale=(0.24, 0.036),
                color=color.rgba32(248, 246, 238, 242),
                enabled=False,
            ),
            8,
        )
        self.bubble_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.68,
                color=color.rgb32(22, 26, 38),
                use_tags=False,
                enabled=False,
            ),
            9,
        )
        self._last_bubble_str: str = ""

    def _clear_fish(self) -> None:
        if self._caught_fish is not None:
            destroy(self._caught_fish)
            self._caught_fish = None
        self._caught_fish_id = -1

    def update(self, time_s: float, sim_elapsed: float, show_ui: bool) -> None:
        sp = self.sp
        if getattr(sp, "in_tavern", False):
            self.root.enabled = False
            self.shadow.enabled = False
            self.fish_root.enabled = False
            self.name_bg.enabled = False
            self.name_text.enabled = False
            self.bubble_bg.enabled = False
            self.bubble_text.enabled = False
            return
        if not self.root.enabled:
            self.root.enabled = True
            self.shadow.enabled = True
        self.root.position = (sp.x, sp.y, sp.z)
        self.root.rotation_y = sp.facing_deg

        swing = math.sin(sp.walk_phase) * 30.0 * sp.speed_ratio if sp.grounded else 16.0
        bob = abs(math.sin(sp.walk_phase)) * 0.05 * sp.speed_ratio if sp.grounded else 0.0
        self.body_pivot.y = bob
        self.leg_l.rotation_x = swing
        self.leg_r.rotation_x = -swing
        self.arm_l.rotation_x = -swing * 0.85
        self.arm_r.rotation_x = swing * 0.85

        jump_h = max(0.0, sp.y - sp.ground_y)
        sc = max(0.45, 1.0 - jump_h * 0.20)
        self.shadow.position = (sp.x, sp.ground_y + 0.03, sp.z)
        self.shadow.scale = (0.84 * sc, 0.03, 0.84 * sc)

        # 3D Fishing visuals
        is_fishing = sp.state in ("fish_wait", "fish_bite", "fish_caught")
        self.fish_root.enabled = is_fishing
        if is_fishing:
            rad = math.radians(sp.cast_deg)
            s, c = math.sin(rad), math.cos(rad)
            rx0 = sp.x + 0.34 * c + 0.24 * s
            ry0 = sp.y + 0.88
            rz0 = sp.z - 0.34 * s + 0.24 * c
            bend = 0.20 if sp.state == "fish_bite" else 0.0
            tip = Vec3(rx0 + 1.10 * s, ry0 + 1.00 - bend, rz0 + 1.10 * c)
            for k, seg in enumerate(self.rod_segs):
                t = (k + 0.5) / len(self.rod_segs)
                seg.position = Vec3(rx0 + (tip.x - rx0) * t, ry0 + (tip.y - ry0) * t, rz0 + (tip.z - rz0) * t)
                seg.rotation_y = sp.cast_deg

            show_bob = sp.state in ("fish_wait", "fish_bite")
            self.bobber.enabled = show_bob
            self.bite_bang.enabled = sp.state == "fish_bite"
            for d in self.line_dots:
                d.enabled = show_bob

            if show_bob:
                self._clear_fish()
                dip = -0.16 if sp.state == "fish_bite" else 0.035 * math.sin(time_s * 3.4 + sp.x)
                bpos = Vec3(sp.bobber_x, sp.bobber_y + 0.07 + dip, sp.bobber_z)
                self.bobber.position = bpos
                self.bite_bang.position = Vec3(sp.bobber_x, sp.bobber_y, sp.bobber_z)
                for k, dot in enumerate(self.line_dots):
                    t = (k + 1) / (len(self.line_dots) + 1)
                    dot.position = Vec3(
                        tip.x + (bpos.x - tip.x) * t,
                        tip.y + (bpos.y - tip.y) * t - 0.20 * t * (1.0 - t),
                        tip.z + (bpos.z - tip.z) * t,
                    )
            elif sp.state == "fish_caught" and sp.last_catch is not None:
                species, size_cm, is_shiny = sp.last_catch
                if self._caught_fish_id != id(sp.last_catch):
                    self._clear_fish()
                    fsc = 0.44 + 0.22 * min(1.0, (size_cm - 14.0) / 90.0)
                    self._caught_fish, _, _ = create_fish_entity(species, parent=self.fish_root, scale=fsc, is_shiny=is_shiny)
                    self._caught_fish_id = id(sp.last_catch)
                if self._caught_fish is not None:
                    t = min(1.0, sp.state_timer / 1.5)
                    self._caught_fish.position = Vec3(
                        sp.bobber_x + (sp.x - sp.bobber_x) * (t * 0.6),
                        sp.bobber_y + 0.35 + math.sin(t * math.pi) * 1.9,
                        sp.bobber_z + (sp.z - sp.bobber_z) * (t * 0.6),
                    )
                    self._caught_fish.rotation_y = sp.cast_deg + time_s * 220.0
        else:
            self._clear_fish()

        # Screen-space crisp nameplate + overhead speech bubble!
        dist_cam = (camera.world_position - Vec3(sp.x, sp.y, sp.z)).length()
        if not show_ui or dist_cam > 28.0:
            self.name_bg.enabled = False
            self.name_text.enabled = False
            self.bubble_bg.enabled = False
            self.bubble_text.enabled = False
            return

        proj = _world_to_ui(Vec3(sp.x, sp.y + 2.08, sp.z))
        if proj is None:
            self.name_bg.enabled = False
            self.name_text.enabled = False
            self.bubble_bg.enabled = False
            self.bubble_text.enabled = False
            return

        ux, uy = proj
        # Nameplate (strictly bg.z > text.z -> zero Z-fighting!)
        self.name_bg.enabled = True
        self.name_text.enabled = True
        self.name_bg.position = (ux, uy, 0.14)
        self.name_text.position = (ux, uy, 0.06)
        self.name_bg.scale_x = max(0.15, len(self.name_text.text) * 0.0102)

        # Speech bubble floating cleanly right above nameplate (only rebuild TextNode when text changes!)
        has_speech = bool(sp.speech_text) and sim_elapsed < sp.speech_until
        self.bubble_bg.enabled = has_speech
        self.bubble_text.enabled = has_speech
        if has_speech:
            if self._last_bubble_str != sp.speech_text:
                self._last_bubble_str = sp.speech_text
                self.bubble_text.text = sp.speech_text
                self.bubble_text.color = color.rgb32(22, 26, 38)
            bw = max(0.15, len(sp.speech_text) * 0.0112 + 0.035)
            self.bubble_bg.scale = (bw, 0.036)
            self.bubble_bg.position = (ux, uy + 0.044, 0.04)
            self.bubble_text.position = (ux, uy + 0.044, -0.04)


class MMOVisuals:
    """Manages all simulated wanderer rigs plus the movable MMO chat & dialogue/combat log box."""

    _CHAT_W: float = 0.68
    _CHAT_H: float = 0.21
    _DEFAULT_POS: tuple[float, float] = (-0.54, -0.325)
    _DUNGEON_POS: tuple[float, float] = (-0.10, -0.325)
    _TAB_ORDER: tuple[str, ...] = ("all", "dialogue", "combat")

    def __init__(self, sim: MMOSimulator) -> None:
        self.sim = sim
        self.world_root = Entity()
        self.ui_root = Entity(parent=camera.ui)
        self.show_chat_box: bool = True
        self.active_tab: str = "all"  # "all" | "dialogue" | "combat"
        self.chat_locked: bool = True
        self._dragging_chat: bool = False
        self._drag_offset: tuple[float, float] = (0.0, 0.0)
        self._custom_pos_set: bool = False

        self.wanderers = [WandererVisual(sp, self.world_root, self.ui_root) for sp in sim.players]

        # Movable translucent MMO chat box centered locally around (0, 0) inside `self.chat_root`
        self.chat_root = Entity(parent=camera.ui, position=self._DEFAULT_POS)
        self.chat_unlock_frame = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._CHAT_W + 0.010, self._CHAT_H + 0.010),
                color=color.rgba32(246, 196, 82, 220),
                enabled=False,
            ),
            11,
        )
        self.chat_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._CHAT_W, self._CHAT_H),
                color=color.rgba32(12, 16, 26, 206),
            ),
            12,
        )
        # Clickable [All], [Dialogue], and [Combat] filter tabs along the top of the chat box
        self.tab_all_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(-0.296, 0.089),
                scale=(0.068, 0.028),
                color=color.rgba32(46, 72, 108, 240),
                on_click=lambda: self.set_chat_tab("all"),
            ),
            24,
        )
        self.tab_all_txt = _ui_layer(
            Text(
                parent=self.chat_root,
                text="All",
                origin=(0, 0),
                position=(-0.296, 0.089),
                scale=0.60,
                color=color.rgb32(255, 224, 118),
                use_tags=False,
            ),
            30,
        )
        self.tab_dialogue_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(-0.198, 0.089),
                scale=(0.114, 0.028),
                color=color.rgba32(26, 32, 46, 220),
                on_click=lambda: self.set_chat_tab("dialogue"),
            ),
            24,
        )
        self.tab_dialogue_txt = _ui_layer(
            Text(
                parent=self.chat_root,
                text="Dialogue",
                origin=(0, 0),
                position=(-0.198, 0.089),
                scale=0.60,
                color=color.rgb32(168, 182, 204),
                use_tags=False,
            ),
            30,
        )
        self.tab_combat_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(-0.082, 0.089),
                scale=(0.104, 0.028),
                color=color.rgba32(26, 32, 46, 220),
                on_click=lambda: self.set_chat_tab("combat"),
            ),
            24,
        )
        self.tab_combat_txt = _ui_layer(
            Text(
                parent=self.chat_root,
                text="Combat",
                origin=(0, 0),
                position=(-0.082, 0.089),
                scale=0.60,
                color=color.rgb32(168, 182, 204),
                use_tags=False,
            ),
            30,
        )
        _ui_layer(
            Text(
                parent=self.chat_root,
                text="([K] Tab | [G] Hide)",
                position=(-0.018, 0.097),
                scale=0.54,
                color=color.rgb32(144, 174, 208),
                use_tags=False,
            ),
            30,
        )
        # Clickable Lock / Move toggle button on the top-right corner of the chat box
        self.lock_btn_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(0.286, 0.089),
                scale=(0.096, 0.028),
                color=color.rgba32(28, 36, 52, 232),
                on_click=self.toggle_chat_lock,
            ),
            24,
        )
        self.lock_btn_txt = _ui_layer(
            Text(
                parent=self.chat_root,
                text="Locked",
                origin=(0, 0),
                position=(0.286, 0.089),
                scale=0.56,
                color=color.rgb32(168, 184, 208),
                use_tags=False,
            ),
            30,
        )
        self.chat_lines: list[Text] = []
        self._last_chat_strs: list[str] = [""] * 6
        for i in range(6):
            t = _ui_layer(
                Text(
                    parent=self.chat_root,
                    text="",
                    position=(-0.325, 0.061 - i * 0.0252),
                    scale=0.64,
                    color=color.rgb32(230, 238, 248),
                    use_tags=False,
                ),
                30,
            )
            self.chat_lines.append(t)

    def set_chat_tab(self, tab: str) -> str:
        """Switch chat filter tab ('all' | 'dialogue' | 'combat') and immediately refresh tab styling."""
        self.active_tab = tab if tab in self._TAB_ORDER else "all"
        is_all = self.active_tab == "all"
        is_dlg = self.active_tab == "dialogue"
        is_cbt = self.active_tab == "combat"
        self.tab_all_bg.color = color.rgba32(46, 72, 108, 240) if is_all else color.rgba32(26, 32, 46, 220)
        self.tab_all_txt.color = color.rgb32(255, 224, 118) if is_all else color.rgb32(168, 182, 204)
        self.tab_dialogue_bg.color = color.rgba32(36, 94, 78, 240) if is_dlg else color.rgba32(26, 32, 46, 220)
        self.tab_dialogue_txt.color = color.rgb32(148, 246, 204) if is_dlg else color.rgb32(168, 182, 204)
        self.tab_combat_bg.color = color.rgba32(96, 40, 40, 240) if is_cbt else color.rgba32(26, 32, 46, 220)
        self.tab_combat_txt.color = color.rgb32(255, 212, 134) if is_cbt else color.rgb32(168, 182, 204)
        self._last_chat_strs = [""] * 6
        self._refresh_chat_lines()
        return self.active_tab

    def cycle_chat_tab(self) -> str:
        idx = self._TAB_ORDER.index(self.active_tab)
        return self.set_chat_tab(self._TAB_ORDER[(idx + 1) % len(self._TAB_ORDER)])

    def toggle_chat_lock(self) -> bool:
        """Toggle whether the chat box is locked in place or unlocked for dragging."""
        self.chat_locked = not self.chat_locked
        if self.chat_locked:
            self._dragging_chat = False
            self.chat_unlock_frame.enabled = False
            self.lock_btn_bg.color = color.rgba32(28, 36, 52, 232)
            self.lock_btn_txt.text = "Locked"
            self.lock_btn_txt.color = color.rgb32(168, 184, 208)
        else:
            self.chat_unlock_frame.enabled = True
            self.lock_btn_bg.color = color.rgba32(126, 86, 28, 245)
            self.lock_btn_txt.text = "Move: ON"
            self.lock_btn_txt.color = color.rgb32(255, 232, 142)
        return self.chat_locked

    def _clamp_chat_pos(self, x: float, y: float) -> tuple[float, float]:
        half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        half_w = self._CHAT_W * 0.5
        half_h = self._CHAT_H * 0.5
        cx = max(-half_screen_w + half_w + 0.015, min(half_screen_w - half_w - 0.015, x))
        cy = max(-0.5 + 0.055 + half_h, min(0.5 - 0.062 - half_h, y))
        return (cx, cy)

    def is_pointer_over_chat(self) -> bool:
        """True if the mouse cursor is currently over the visible chat box."""
        if not self.chat_root.enabled:
            return False
        mx, my = float(mouse.x), float(mouse.y)
        return (
            abs(mx - float(self.chat_root.x)) <= self._CHAT_W * 0.5 + 0.008
            and abs(my - float(self.chat_root.y)) <= self._CHAT_H * 0.5 + 0.008
        )

    def _pointer_over_chat_buttons(self) -> bool:
        """Avoid starting a drag when the user clicks one of the header tabs or Lock button."""
        mx, my = float(mouse.x) - float(self.chat_root.x), float(mouse.y) - float(self.chat_root.y)
        if abs(my - 0.089) > 0.016:
            return False
        return (mx <= -0.025) or (mx >= 0.232)

    def _update_drag(self) -> None:
        if self.chat_locked or not self.chat_root.enabled:
            self._dragging_chat = False
            return
        if mouse.left:
            if not self._dragging_chat:
                if self.is_pointer_over_chat() and not self._pointer_over_chat_buttons():
                    self._dragging_chat = True
                    self._drag_offset = (
                        float(self.chat_root.x) - float(mouse.x),
                        float(self.chat_root.y) - float(mouse.y),
                    )
            if self._dragging_chat:
                nx, ny = self._clamp_chat_pos(
                    float(mouse.x) + self._drag_offset[0],
                    float(mouse.y) + self._drag_offset[1],
                )
                self.chat_root.x = nx
                self.chat_root.y = ny
                self._custom_pos_set = True
        else:
            self._dragging_chat = False

    def set_dungeon_layout(self, in_dungeon: bool) -> None:
        """Shift chat box right when inside a dungeon unless the user moved it to a custom spot."""
        if self._custom_pos_set:
            return
        tx, ty = self._DUNGEON_POS if in_dungeon else self._DEFAULT_POS
        self.chat_root.position = (tx, ty)

    def set_visible(self, visible: bool) -> None:
        self.ui_root.enabled = visible
        self.chat_root.enabled = visible and self.show_chat_box

    def set_world_visible(self, visible: bool) -> None:
        """Toggle 3D overworld wanderer bodies (hidden when local player enters an interior zone)."""
        self.world_root.enabled = visible
        if not visible:
            self.ui_root.enabled = False

    def toggle_chat_box(self) -> bool:
        self.show_chat_box = not self.show_chat_box
        self.chat_root.enabled = self.show_chat_box
        return self.show_chat_box

    def _refresh_chat_lines(self) -> None:
        recent = self.sim.recent_messages(tab=self.active_tab, limit=6)
        for idx, txt in enumerate(self.chat_lines):
            if idx < len(recent):
                m = recent[idx]
                if m.channel == "combat":
                    new_s = f"[Combat] {m.text}"[:62]
                elif m.is_system:
                    new_s = f"* {m.text}"[:62]
                else:
                    new_s = f"[{m.biome}] {m.sender}: {m.text}"[:62]
                if self._last_chat_strs[idx] != new_s:
                    self._last_chat_strs[idx] = new_s
                    txt.text = new_s
                    txt.color = color.rgb32(*m.rgb)
            elif self._last_chat_strs[idx] != "":
                self._last_chat_strs[idx] = ""
                txt.text = ""

    def update_chat_only(self, show_chat: bool) -> None:
        """Keep the Chat / Combat Log box live even when indoors inside a dungeon."""
        vis = show_chat and self.show_chat_box
        if self.chat_root.enabled != vis:
            self.chat_root.enabled = vis
        if vis:
            self._update_drag()
            self._refresh_chat_lines()

    def update(self, time_s: float, ui_visible: bool, player_pos: tuple[float, float] | None = None) -> None:
        if self.ui_root.enabled != ui_visible:
            self.ui_root.enabled = ui_visible
        show_chat = ui_visible and self.show_chat_box
        if self.chat_root.enabled != show_chat:
            self.chat_root.enabled = show_chat

        px, pz = player_pos if player_pos is not None else (0.0, 0.0)
        for w in self.wanderers:
            if player_pos is not None:
                dx = w.sp.x - px
                dz = w.sp.z - pz
                in_range = (dx * dx + dz * dz) <= (62.0 * 62.0)
                if not in_range:
                    if w.root.enabled:
                        w.root.enabled = False
                        w.shadow.enabled = False
                        w.fish_root.enabled = False
                        w.name_bg.enabled = False
                        w.name_text.enabled = False
                        w.bubble_bg.enabled = False
                        w.bubble_text.enabled = False
                    continue
                if not w.root.enabled:
                    w.root.enabled = True
                    w.shadow.enabled = True
            w.update(time_s, self.sim.elapsed, show_ui=ui_visible)

        if self.chat_root.enabled:
            self._update_drag()
            self._refresh_chat_lines()
