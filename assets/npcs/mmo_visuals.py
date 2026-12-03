"""Ursina 3D visuals for simulated MMO explorers, fishing rods/bobbers, screen-space
nameplates, floating overhead speech bubbles, and the cozy bottom-left MMO chat feed.
"""
from __future__ import annotations

import math

from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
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

        # Custom colored cloak, arms, backpack, scarf, head & hat
        part((0.0, 0.78, 0.0), (0.56, 0.58, 0.36), prof.cloak_rgb)
        arm_rgb = (max(0, prof.cloak_rgb[0] - 20), max(0, prof.cloak_rgb[1] - 20), max(0, prof.cloak_rgb[2] - 20))
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.36, 0.96, 0.0))
        part((0, -0.20, 0), (0.15, 0.44, 0.18), arm_rgb, par=self.arm_l)
        self.arm_r = Entity(parent=self.body_pivot, position=(0.36, 0.96, 0.0))
        part((0, -0.20, 0), (0.15, 0.44, 0.18), arm_rgb, par=self.arm_r)

        part((0.0, 0.82, -0.25), (0.40, 0.46, 0.24), prof.pack_rgb)
        part((0.0, 1.09, 0.0), (0.48, 0.14, 0.40), prof.scarf_rgb)
        part((0.0, 1.32, 0.0), (0.38, 0.36, 0.38), (242, 202, 168))
        part((0.0, 1.54, 0.0), (0.66, 0.10, 0.66), prof.hat_rgb)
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
    """Manages all simulated wanderer rigs plus the cozy bottom-left MMO chat box."""

    def __init__(self, sim: MMOSimulator) -> None:
        self.sim = sim
        self.world_root = Entity()
        self.ui_root = Entity(parent=camera.ui)
        self.show_chat_box: bool = True
        self.active_tab: str = "all"  # "all" | "combat"

        self.wanderers = [WandererVisual(sp, self.world_root, self.ui_root) for sp in sim.players]

        # Compact translucent bottom-left MMO chat & Combat Log box with clickable [All] / [Combat] tabs!
        self.chat_root = Entity(parent=camera.ui)
        self.chat_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                position=(-0.54, -0.325),
                scale=(0.68, 0.21),
                color=color.rgba32(12, 16, 26, 206),
            ),
            12,
        )
        # Clickable [All] and [Combat] filter tabs along the top of the chat box
        self.tab_all_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(-0.825, -0.236),
                scale=(0.088, 0.028),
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
                position=(-0.825, -0.236),
                scale=0.62,
                color=color.rgb32(255, 224, 118),
                use_tags=False,
            ),
            30,
        )
        self.tab_combat_bg = _ui_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(-0.715, -0.236),
                scale=(0.118, 0.028),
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
                position=(-0.715, -0.236),
                scale=0.62,
                color=color.rgb32(168, 182, 204),
                use_tags=False,
            ),
            30,
        )
        _ui_layer(
            Text(
                parent=self.chat_root,
                text="([K] Tab | [Y] Wave | [G] Hide)",
                position=(-0.642, -0.228),
                scale=0.58,
                color=color.rgb32(144, 174, 208),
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
                    position=(-0.865, -0.264 - i * 0.0252),
                    scale=0.64,
                    color=color.rgb32(230, 238, 248),
                    use_tags=False,
                ),
                30,
            )
            self.chat_lines.append(t)

    def set_chat_tab(self, tab: str) -> str:
        """Switch chat filter tab ('all' | 'combat') and immediately refresh tab styling."""
        self.active_tab = "combat" if tab == "combat" else "all"
        is_combat = self.active_tab == "combat"
        self.tab_all_bg.color = color.rgba32(26, 32, 46, 220) if is_combat else color.rgba32(46, 72, 108, 240)
        self.tab_all_txt.color = color.rgb32(168, 182, 204) if is_combat else color.rgb32(255, 224, 118)
        self.tab_combat_bg.color = color.rgba32(96, 40, 40, 240) if is_combat else color.rgba32(26, 32, 46, 220)
        self.tab_combat_txt.color = color.rgb32(255, 212, 134) if is_combat else color.rgb32(168, 182, 204)
        self._last_chat_strs = [""] * 6
        self._refresh_chat_lines()
        return self.active_tab

    def cycle_chat_tab(self) -> str:
        return self.set_chat_tab("combat" if self.active_tab == "all" else "all")

    def set_dungeon_layout(self, in_dungeon: bool) -> None:
        """Shift chat box right when inside a dungeon so it sits cleanly beside the bottom-left Tomb Map."""
        self.chat_root.x = 0.44 if in_dungeon else 0.0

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
            self._refresh_chat_lines()
