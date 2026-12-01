"""Native Ursina Catch Book UI & live 3D rotating specimen showcase for mesa-adventure."""
from __future__ import annotations

import math

from ursina import Button, Entity, PointLight, Text, Vec3, camera, color, destroy, held_keys, mouse
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from fishing import FISH_CATALOG, FishSpecies, fishing_stats_for_level
from fishing_visuals import create_fish_entity
from professions import RARITY_LABELS, RARITY_RGB, PlayerProfile
from world_data import BIOME_DISPLAY_NAMES


STUDIO_ORIGIN = Vec3(0.0, -240.0, 0.0)


class CatchBookUI:
    """Interactive Catch Book with clickable/keyboard species roster and live 3D showcase stage."""

    def __init__(self, profile: PlayerProfile) -> None:
        self.profile = profile
        self.is_open: bool = False
        self.selected_idx: int = 0
        self.show_shiny_variant: bool = True
        self.spin_angle: float = 0.0
        self.manual_yaw_deg: float = 0.0

        # ---------------------------------------------------------------------
        # 1. Dedicated 3D Studio Stage (far below terrain so world never clips in)
        # ---------------------------------------------------------------------
        self.stage = Entity(position=STUDIO_ORIGIN, enabled=False)
        # Warm studio backdrop & light (explicitly disable world fog so studio colors stay rich!)
        Entity(
            parent=self.stage,
            model="cube",
            position=(0.0, 0.0, 4.5),
            scale=(24.0, 14.0, 0.5),
            color=color.rgb32(18, 22, 34),
            shader=unlit_shader,
            unlit=True,
            fog=False,
        )
        # Warm studio key light
        self.studio_light = PointLight(parent=self.stage, position=(-1.8, 2.2, -3.2), color=color.rgb32(255, 240, 214))
        self.studio_light.attenuation = (1.0, 0.04, 0.005)

        # Rotating wooden display board pivot (framed cleanly right of sidebar and above info card)
        self.board_pivot = Entity(parent=self.stage, position=(0.72, 0.52, 0.0))
        self.board_trim = Entity(
            parent=self.board_pivot,
            model="cube",
            position=(0.0, 0.0, 0.30),
            scale=(2.80, 1.58, 0.14),
            color=color.rgb32(96, 58, 36),
            shader=lit_with_shadows_shader,
        )
        self.board_face = Entity(
            parent=self.board_pivot,
            model="cube",
            position=(0.0, 0.0, 0.20),
            scale=(2.48, 1.32, 0.14),
            color=color.rgb32(146, 94, 54),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.board_pivot,
            model="cube",
            position=(0.0, 0.0, 0.06),
            scale=(0.24, 0.20, 0.26),
            color=color.rgb32(186, 154, 72),
            shader=lit_with_shadows_shader,
        )
        self.nameplate = Entity(
            parent=self.board_pivot,
            model="cube",
            position=(0.0, -0.48, 0.12),
            scale=(1.18, 0.18, 0.06),
            color=color.rgb32(242, 206, 92),
            shader=lit_with_shadows_shader,
        )

        self._fish_root: Entity | None = None
        self._fish_tail: Entity | None = None
        self._shiny_parts: list[Entity] = []
        self._sparkles = [
            Entity(
                parent=self.board_pivot,
                model="cube",
                scale=0.10,
                color=color.rgb32(255, 232, 96) if i % 2 == 0 else color.rgb32(112, 246, 255),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            for i in range(6)
        ]

        # ---------------------------------------------------------------------
        # 2. Razor-Sharp Native Ursina UI Overlay (camera.ui)
        # ---------------------------------------------------------------------
        self.ui_root = Entity(parent=camera.ui, enabled=False)

        def ui_layer(ent: Entity, order: int) -> Entity:
            ent.setBin("fixed", order)
            ent.setDepthTest(False)
            ent.setDepthWrite(False)
            return ent

        # Top header bar (strict fixed 2D draw bins -> zero Z-fighting or alpha occlusion!)
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0, 0.468), scale=(2.0, 0.065), color=color.rgba32(14, 18, 28, 240)), 10)
        self.header_text = ui_layer(
            Text(
                parent=self.ui_root,
                text="",
                position=(-0.86, 0.482),
                scale=0.86,
                color=color.rgb32(246, 216, 138),
                use_tags=False,
            ),
            30,
        )

        # Left sidebar backdrop
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(-0.64, -0.01), scale=(0.46, 0.84), color=color.rgba32(16, 20, 32, 232)), 10)
        ui_layer(
            Text(
                parent=self.ui_root,
                text="CATCH BOOK ENTRIES",
                position=(-0.84, 0.39),
                scale=0.84,
                color=color.rgb32(236, 198, 114),
                use_tags=False,
            ),
            30,
        )

        self._row_buttons: list[Button] = []
        y_cur = 0.345
        last_biome = ""
        for idx, sp in enumerate(FISH_CATALOG):
            if sp.biome != last_biome:
                last_biome = sp.biome
                ui_layer(
                    Text(
                        parent=self.ui_root,
                        text=f"-- {BIOME_DISPLAY_NAMES[sp.biome]} --",
                        position=(-0.84, y_cur + 0.008),
                        scale=0.68,
                        color=color.rgb32(138, 158, 190),
                        use_tags=False,
                    ),
                    30,
                )
                y_cur -= 0.036

            btn = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=" ",
                    position=(-0.64, y_cur),
                    scale=(0.42, 0.042),
                    color=color.rgba32(26, 32, 48, 224),
                    highlight_color=color.rgba32(48, 60, 88, 245),
                    pressed_color=color.rgba32(62, 78, 112, 255),
                    text_origin=(-0.47, 0.0),
                    on_click=lambda i=idx: self.select(i),
                ),
                20,
            )
            if btn.text_entity is not None:
                btn.text_entity.use_tags = False
                btn.text_entity.scale *= 0.76
                ui_layer(btn.text_entity, 32)
            self._row_buttons.append(btn)
            y_cur -= 0.047

        # Bottom-right Specimen Info Card
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0.24, -0.32), scale=(1.22, 0.21), color=color.rgba32(16, 20, 32, 236)), 10)
        self.card_title = ui_layer(Text(parent=self.ui_root, text="", position=(-0.34, -0.235), scale=1.08, color=color.white, use_tags=False), 30)
        self.card_meta = ui_layer(Text(parent=self.ui_root, text="", position=(-0.34, -0.285), scale=0.78, color=color.rgb32(206, 218, 236), use_tags=False), 30)
        self.card_lore = ui_layer(Text(parent=self.ui_root, text="", position=(-0.34, -0.335), scale=0.76, color=color.rgb32(166, 180, 204), use_tags=False), 30)

        # Bottom hotkey footer
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0, -0.468), scale=(2.0, 0.064), color=color.rgba32(14, 18, 28, 240)), 10)
        ui_layer(
            Text(
                parent=self.ui_root,
                text="[Up/Down or Click] Browse  |  [Left/Right or RMB Drag] Spin 3D  |  [Tab] Toggle Shiny  |  [P] Save PNG  |  [C / Esc] Back",
                position=(-0.85, -0.455),
                scale=0.76,
                color=color.rgb32(176, 188, 206),
                use_tags=False,
            ),
            30,
        )

    @property
    def selected_species(self) -> FishSpecies:
        return FISH_CATALOG[self.selected_idx % len(FISH_CATALOG)]

    def open_book(self) -> None:
        self.is_open = True
        self.stage.enabled = True
        self.ui_root.enabled = True
        self.manual_yaw_deg = 0.0
        self.refresh()

    def close_book(self) -> None:
        self.is_open = False
        self.stage.enabled = False
        self.ui_root.enabled = False

    def select(self, idx: int) -> None:
        self.selected_idx = idx % len(FISH_CATALOG)
        self.manual_yaw_deg = 0.0
        self.refresh()

    def move_selection(self, delta: int) -> None:
        self.select(self.selected_idx + delta)

    def toggle_shiny_display(self) -> None:
        self.show_shiny_variant = not self.show_shiny_variant
        self.refresh()

    def _rebuild_3d_specimen(self) -> None:
        if self._fish_root is not None:
            destroy(self._fish_root)
            self._fish_root = None
            self._fish_tail = None
            self._shiny_parts = []

        sp = self.selected_species
        rec = self.profile.get_record(sp.id)
        discovered = rec.discovered
        display_shiny = discovered and rec.has_shiny and self.show_shiny_variant

        # Style wooden display board
        self.board_trim.color = color.rgb32(224, 178, 66) if display_shiny else color.rgb32(96, 58, 36)
        self.board_trim.shader = unlit_shader if display_shiny else lit_with_shadows_shader
        self.board_face.color = color.rgb32(146, 94, 54) if discovered else color.rgb32(54, 58, 72)
        self.nameplate.color = color.rgb32(246, 212, 96) if discovered else color.rgb32(88, 96, 114)

        sc = 1.05 if sp.body_shape != "titan" else 0.90
        self._fish_root, self._fish_tail, self._shiny_parts = create_fish_entity(
            sp,
            parent=self.board_pivot,
            scale=sc,
            is_shiny=display_shiny,
            silhouette=not discovered,
        )
        self._fish_root.position = Vec3(0.0, 0.08, -0.24)

        for spk in self._sparkles:
            spk.enabled = discovered and display_shiny

    def refresh(self) -> None:
        """Refresh UI text, roster button colors, and 3D mounted fish model."""
        prof = self.profile.get_profession("fishing")
        stats = fishing_stats_for_level(prof.level)
        disc_n = sum(1 for f in FISH_CATALOG if self.profile.get_record(f.id).discovered)
        shiny_n = sum(1 for f in FISH_CATALOG if self.profile.get_record(f.id).has_shiny)

        xp_fill = int(round(min(1.0, prof.xp / max(1, prof.next_level_xp)) * 10))
        xp_bar = "#" * xp_fill + "-" * (10 - xp_fill)
        self.header_text.text = (
            f"CATCH BOOK  |  FISHING LV.{prof.level} [{xp_bar}] {prof.xp}/{prof.next_level_xp} XP  "
            f"|  SPECIES: {disc_n}/{len(FISH_CATALOG)}  |  SHINIES: {shiny_n}/{len(FISH_CATALOG)}  "
            f"|  SHINY ODDS: {stats['shiny_chance'] * 100:.1f}%"
        )

        for idx, (sp, btn) in enumerate(zip(FISH_CATALOG, self._row_buttons)):
            rec = self.profile.get_record(sp.id)
            mark = "*" if rec.has_shiny else ("+" if rec.discovered else ".")
            label = sp.name if rec.discovered else "???"
            btn.text = f" [{mark}] {label}"
            if idx == self.selected_idx:
                btn.color = color.rgba32(58, 74, 110, 245)
                btn.text_color = color.rgb32(255, 242, 178) if rec.has_shiny else color.white
            else:
                btn.color = color.rgba32(24, 30, 46, 200)
                rgb = RARITY_RGB[sp.rarity] if rec.discovered else (106, 118, 138)
                btn.text_color = color.rgb32(*rgb)

        sp = self.selected_species
        rec = self.profile.get_record(sp.id)
        pref_s = " / ".join(sp.preferred_phases) if sp.preferred_phases else "ANY TIME"
        r_rgb = RARITY_RGB[sp.rarity]
        self.card_title.color = color.rgb32(*r_rgb)

        if rec.discovered:
            shiny_tag = (
                "  [*SHINY*]"
                if (rec.has_shiny and self.show_shiny_variant)
                else ("  [SHINY UNLOCKED - Press Tab]" if rec.has_shiny else "")
            )
            self.card_title.text = f"{sp.name}{shiny_tag}"
            self.card_meta.text = (
                f"{RARITY_LABELS[sp.rarity]}  |  {BIOME_DISPLAY_NAMES[sp.biome]}  |  "
                f"ACTIVE: {pref_s}  |  CAUGHT: {rec.count} (SHINY: {rec.shiny_count})  |  BEST: {rec.best_cm:.1f} cm"
            )
            self.card_lore.text = f'"{sp.lore}"'
        else:
            self.card_title.text = "???  (Undiscovered Entry)"
            self.card_meta.text = f"{RARITY_LABELS[sp.rarity]}  |  HABITAT: {BIOME_DISPLAY_NAMES[sp.biome]}  |  ACTIVE: {pref_s}"
            self.card_lore.text = "Cast your line [F] in this zone's waters to log this catch in your Catch Book."

        self._rebuild_3d_specimen()

    def update(self, dt: float, time_s: float) -> None:
        if not self.is_open:
            return

        # Position camera cleanly inside the 3D studio stage with zero roll
        camera.fov = 52
        camera.position = STUDIO_ORIGIN + Vec3(0.0, 0.22, -4.85)
        camera.rotation = (0.0, 0.0, 0.0)

        # Manual spin via keyboard or right-click drag
        spin_in = (1.0 if (held_keys["right arrow"] or held_keys["e"]) else 0.0) - (
            1.0 if (held_keys["left arrow"] or held_keys["q"]) else 0.0
        )
        if spin_in != 0.0:
            self.manual_yaw_deg += spin_in * 110.0 * dt
        if mouse.right:
            self.manual_yaw_deg += mouse.velocity[0] * 260.0

        self.spin_angle += dt * 0.65
        self.board_pivot.rotation_y = math.sin(self.spin_angle) * 24.0 + self.manual_yaw_deg

        if self._fish_tail is not None:
            self._fish_tail.rotation_y = math.sin(time_s * 5.2) * 14.0

        # Iridescent shimmer & orbiting sparkles for Shiny entries
        sp = self.selected_species
        rec = self.profile.get_record(sp.id)
        if rec.discovered and rec.has_shiny and self.show_shiny_variant:
            pulse = 0.5 + 0.5 * math.sin(time_s * 4.5)
            b0 = sp.shiny_body_rgb
            f0 = sp.shiny_fin_rgb
            shimmer = color.rgb32(
                min(255, int(b0[0] * (0.86 + 0.18 * pulse) + f0[0] * 0.10)),
                min(255, int(b0[1] * (0.86 + 0.18 * pulse) + f0[1] * 0.10)),
                min(255, int(b0[2] * (0.86 + 0.18 * pulse) + f0[2] * 0.10)),
            )
            for part in self._shiny_parts:
                part.color = shimmer
            for i, spk in enumerate(self._sparkles):
                ang = time_s * 2.4 + i * (math.pi / 3.0)
                spk.position = Vec3(
                    math.cos(ang) * 1.24,
                    0.08 + math.sin(ang * 1.5) * 0.58,
                    -0.36 - 0.22 * math.sin(ang),
                )
