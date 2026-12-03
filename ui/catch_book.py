"""Native Ursina Catch Book UI & live 3D rotating specimen showcase for mesa-adventure.

Supports tabbed browsing across modular professions:
  [1] FISHING (12 zone-specific blocky fish species)
  [2] MINING  (12 zone & dungeon minerals, ores, and relic crystals)
"""
from __future__ import annotations

import math

from ursina import Button, Entity, Text, Vec3, camera, color, destroy, held_keys, mouse
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.fishing import FISH_CATALOG, FishSpecies, fishing_stats_for_level
from assets.professions.fishing_visuals import create_fish_entity
from assets.professions.herbalism import HERB_CATALOG, HerbSpec, herbalism_stats_for_level
from assets.professions.herbalism_visuals import create_herb_entity
from assets.professions.mining import DEPOSIT_TYPES, MINERAL_CATALOG, MineralSpec, mining_stats_for_level
from assets.professions.mining_visuals import create_mineral_entity
from assets.professions.core import RARITY_LABELS, RARITY_RGB, PlayerProfile
from world.overworld_data import BIOME_DISPLAY_NAMES


STUDIO_ORIGIN = Vec3(0.0, -240.0, 0.0)

_ZONE_SHORT = {
    "mesa": "MESA",
    "valley": "VALLEY",
    "alpine": "ALPINE",
    "tomb": "TOMB",
}


class CatchBookUI:
    """Interactive Catch Book with Fishing & Mining tabs and live 3D showcase stage."""

    def __init__(self, profile: PlayerProfile) -> None:
        self.profile = profile
        self.is_open: bool = False
        self.active_tab: str = "fishing"  # "fishing" | "mining" | "herbalism"
        self.selected_idx: int = 0
        self._scroll_offset: int = 0
        self.show_shiny_variant: bool = True
        self.spin_angle: float = 0.0
        self.manual_yaw_deg: float = 0.0

        # ---------------------------------------------------------------------
        # 1. Dedicated 3D Studio Stage (far below terrain so world never clips in)
        # ---------------------------------------------------------------------
        self.stage = Entity(position=STUDIO_ORIGIN, enabled=False)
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
        # Studio lighting is driven cleanly by AtmosphereController.apply_studio_lighting()
        # so no stray PointLight competes for lit_with_shadows_shader's p3d_LightSource[0].

        # Rotating collector's display board pivot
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

        self._specimen_root: Entity | None = None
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

        # Top header bar
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0, 0.468), scale=(2.0, 0.065), color=color.rgba32(14, 18, 28, 240)), 10)
        self.header_text = ui_layer(
            Text(
                parent=self.ui_root,
                text="",
                position=(-0.86, 0.482),
                scale=0.84,
                color=color.rgb32(246, 216, 138),
                use_tags=False,
            ),
            30,
        )

        # Left sidebar backdrop
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(-0.64, -0.01), scale=(0.46, 0.84), color=color.rgba32(16, 20, 32, 232)), 10)

        # Profession Tab Buttons: [1] Fish | [2] Mine | [3] Herb
        self._tab_buttons: dict[str, Button] = {}
        for tab_key, tab_lbl, tx in (
            ("fishing", "[1] Fish", -0.785),
            ("mining", "[2] Mine", -0.640),
            ("herbalism", "[3] Herb", -0.495),
        ):
            tbtn = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=tab_lbl,
                    position=(tx, 0.378),
                    scale=(0.140, 0.046),
                    color=color.rgba32(36, 48, 72, 240),
                    highlight_color=color.rgba32(58, 74, 110, 250),
                    pressed_color=color.rgba32(72, 92, 132, 255),
                    on_click=lambda k=tab_key: self.set_tab(k),
                ),
                20,
            )
            if tbtn.text_entity is not None:
                tbtn.text_entity.use_tags = False
                tbtn.text_entity.scale *= 0.60
                ui_layer(tbtn.text_entity, 32)
            self._tab_buttons[tab_key] = tbtn

        # 12 reusable specimen entry rows (sliding window over all 24 species per profession)
        self._row_buttons: list[Button] = []
        y_cur = 0.318
        for idx in range(12):
            btn = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=" ",
                    position=(-0.64, y_cur),
                    scale=(0.42, 0.048),
                    color=color.rgba32(26, 32, 48, 224),
                    highlight_color=color.rgba32(48, 60, 88, 245),
                    pressed_color=color.rgba32(62, 78, 112, 255),
                    text_origin=(-0.47, 0.0),
                    on_click=lambda i=idx: self.select(self._scroll_offset + i),
                ),
                20,
            )
            if btn.text_entity is not None:
                btn.text_entity.use_tags = False
                btn.text_entity.scale *= 0.72
                ui_layer(btn.text_entity, 32)
            self._row_buttons.append(btn)
            y_cur -= 0.056

        # Bottom-right Specimen Info Card
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0.24, -0.32), scale=(1.22, 0.21), color=color.rgba32(16, 20, 32, 236)), 10)
        self.card_title = ui_layer(Text(parent=self.ui_root, text="", position=(-0.34, -0.235), scale=1.08, color=color.white, use_tags=False), 30)
        self.card_meta = ui_layer(Text(parent=self.ui_root, text="", position=(-0.34, -0.285), scale=0.76, color=color.rgb32(206, 218, 236), use_tags=False), 30)
        self.card_lore = ui_layer(Text(parent=self.ui_root, text="", position=(-0.34, -0.335), scale=0.74, color=color.rgb32(166, 180, 204), use_tags=False), 30)

        # Bottom hotkey footer
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0, -0.468), scale=(2.0, 0.064), color=color.rgba32(14, 18, 28, 240)), 10)
        ui_layer(
            Text(
                parent=self.ui_root,
                text="[1/2/3] Fish/Mine/Herb  |  [Up/Down or Click] Browse  |  [Left/Right or RMB] Spin 3D  |  [Tab] Shiny  |  [C / Esc] Back",
                position=(-0.86, -0.455),
                scale=0.72,
                color=color.rgb32(176, 188, 206),
                use_tags=False,
            ),
            30,
        )

    @property
    def _active_catalog(self) -> tuple[FishSpecies, ...] | tuple[MineralSpec, ...] | tuple[HerbSpec, ...]:
        if self.active_tab == "fishing":
            return FISH_CATALOG
        if self.active_tab == "mining":
            return MINERAL_CATALOG
        return HERB_CATALOG

    @property
    def selected_entry(self) -> FishSpecies | MineralSpec | HerbSpec:
        cat = self._active_catalog
        return cat[self.selected_idx % len(cat)]

    def set_tab(self, tab_key: str) -> None:
        if tab_key not in ("fishing", "mining", "herbalism"):
            return
        if self.active_tab != tab_key:
            self.active_tab = tab_key
            self.selected_idx = 0
            self._scroll_offset = 0
            self.manual_yaw_deg = 0.0
        self.refresh()

    def open_book(self, tab: str | None = None) -> None:
        if tab in ("fishing", "mining", "herbalism"):
            self.active_tab = tab
            self.selected_idx = 0
            self._scroll_offset = 0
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
        self.selected_idx = idx % len(self._active_catalog)
        self.manual_yaw_deg = 0.0
        self.refresh()

    def move_selection(self, delta: int) -> None:
        self.select(self.selected_idx + delta)

    def toggle_shiny_display(self) -> None:
        self.show_shiny_variant = not self.show_shiny_variant
        self.refresh()

    def _rebuild_3d_specimen(self) -> None:
        if self._specimen_root is not None:
            destroy(self._specimen_root)
            self._specimen_root = None
            self._fish_tail = None
            self._shiny_parts = []

        entry = self.selected_entry
        rec = self.profile.get_record(entry.id)
        discovered = rec.discovered
        display_shiny = discovered and rec.has_shiny and self.show_shiny_variant

        if self.active_tab == "fishing":
            assert isinstance(entry, FishSpecies)
            self.board_trim.color = color.rgb32(224, 178, 66) if display_shiny else color.rgb32(96, 58, 36)
            self.board_trim.shader = unlit_shader if display_shiny else lit_with_shadows_shader
            self.board_face.color = color.rgb32(146, 94, 54) if discovered else color.rgb32(54, 58, 72)
            self.nameplate.color = color.rgb32(246, 212, 96) if discovered else color.rgb32(88, 96, 114)

            sc = 1.05 if entry.body_shape != "titan" else 0.90
            self._specimen_root, self._fish_tail, self._shiny_parts = create_fish_entity(
                entry,
                parent=self.board_pivot,
                scale=sc,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
            self._specimen_root.position = Vec3(0.0, 0.08, -0.24)
        elif self.active_tab == "mining":
            assert isinstance(entry, MineralSpec)
            # Obsidian-slate velvet display frame for Mining specimens!
            self.board_trim.color = color.rgb32(246, 198, 72) if display_shiny else color.rgb32(118, 92, 64)
            self.board_trim.shader = unlit_shader if display_shiny else lit_with_shadows_shader
            self.board_face.color = color.rgb32(42, 46, 64) if discovered else color.rgb32(34, 38, 52)
            self.nameplate.color = color.rgb32(246, 212, 96) if discovered else color.rgb32(88, 96, 114)

            self._specimen_root, self._shiny_parts = create_mineral_entity(
                entry,
                parent=self.board_pivot,
                scale=0.66,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
            self._specimen_root.position = Vec3(0.0, -0.08, -0.44)
        else:
            assert isinstance(entry, HerbSpec)
            # Botanical sage-green pressed-specimen frame for Herbalism!
            self.board_trim.color = color.rgb32(246, 206, 78) if display_shiny else color.rgb32(86, 118, 76)
            self.board_trim.shader = unlit_shader if display_shiny else lit_with_shadows_shader
            self.board_face.color = color.rgb32(44, 64, 48) if discovered else color.rgb32(36, 46, 42)
            self.nameplate.color = color.rgb32(246, 212, 96) if discovered else color.rgb32(88, 96, 114)

            self._specimen_root, self._shiny_parts = create_herb_entity(
                entry,
                parent=self.board_pivot,
                scale=1.18,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
            self._specimen_root.position = Vec3(0.0, -0.34, -0.44)

        for spk in self._sparkles:
            spk.enabled = discovered and display_shiny

    def refresh(self) -> None:
        """Refresh UI tabs, header stats, roster rows, info card, and 3D mounted specimen."""
        fish_lv = self.profile.get_profession("fishing").level
        mine_lv = self.profile.get_profession("mining").level
        herb_lv = self.profile.get_profession("herbalism").level
        tab_labels = {
            "fishing": f"[1] Fish Lv.{fish_lv}",
            "mining": f"[2] Mine Lv.{mine_lv}",
            "herbalism": f"[3] Herb Lv.{herb_lv}",
        }
        for k, tbtn in self._tab_buttons.items():
            if k in tab_labels:
                tbtn.text = tab_labels[k]
            if k == self.active_tab:
                tbtn.color = color.rgba32(72, 96, 142, 250)
                tbtn.text_color = color.rgb32(255, 232, 136)
            else:
                tbtn.color = color.rgba32(26, 32, 48, 220)
                tbtn.text_color = color.rgb32(156, 170, 196)

        cat = self._active_catalog
        if self.active_tab == "fishing":
            prof = self.profile.get_profession("fishing")
            stats = fishing_stats_for_level(prof.level)
            prof_lbl = "FISHING"
            var_lbl = "SHINIES"
        elif self.active_tab == "mining":
            prof = self.profile.get_profession("mining")
            stats = mining_stats_for_level(prof.level)
            prof_lbl = "MINING"
            var_lbl = "PRISTINE"
        else:
            prof = self.profile.get_profession("herbalism")
            stats = herbalism_stats_for_level(prof.level)
            prof_lbl = "HERBALISM"
            var_lbl = "SHINIES"

        disc_n = sum(1 for item in cat if self.profile.get_record(item.id).discovered)
        shiny_n = sum(1 for item in cat if self.profile.get_record(item.id).has_shiny)
        xp_fill = int(round(min(1.0, prof.xp / max(1, prof.next_level_xp)) * 10))
        xp_bar = "#" * xp_fill + "-" * (10 - xp_fill)
        self.header_text.text = (
            f"CATCH BOOK  |  {prof_lbl} LV.{prof.level} [{xp_bar}] {prof.xp}/{prof.next_level_xp} XP  "
            f"|  LOGGED: {disc_n}/{len(cat)}  |  {var_lbl}: {shiny_n}/{len(cat)}  "
            f"|  SHINY ODDS: {stats['shiny_chance'] * 100:.1f}%"
        )

        # Keep selected_idx inside the visible 12-row window
        n_rows = len(self._row_buttons)
        if self.selected_idx < self._scroll_offset:
            self._scroll_offset = self.selected_idx
        elif self.selected_idx >= self._scroll_offset + n_rows:
            self._scroll_offset = self.selected_idx - n_rows + 1
        max_off = max(0, len(cat) - n_rows)
        self._scroll_offset = max(0, min(self._scroll_offset, max_off))

        for row_i, btn in enumerate(self._row_buttons):
            idx = self._scroll_offset + row_i
            if idx >= len(cat):
                btn.enabled = False
                continue
            btn.enabled = True
            item = cat[idx]
            rec = self.profile.get_record(item.id)
            mark = "*" if rec.has_shiny else ("+" if rec.discovered else ".")
            ztag = _ZONE_SHORT.get(item.biome, item.biome.upper())
            label = item.name if rec.discovered else f"??? ({ztag})"
            btn.text = f" [{mark}] {label}"
            if idx == self.selected_idx:
                btn.color = color.rgba32(58, 74, 110, 245)
                btn.text_color = color.rgb32(255, 242, 178) if rec.has_shiny else color.white
            else:
                btn.color = color.rgba32(24, 30, 46, 200)
                rgb = RARITY_RGB[item.rarity] if rec.discovered else (106, 118, 138)
                btn.text_color = color.rgb32(*rgb)

        entry = self.selected_entry
        rec = self.profile.get_record(entry.id)
        r_rgb = RARITY_RGB[entry.rarity]
        self.card_title.color = color.rgb32(*r_rgb)

        if self.active_tab == "fishing":
            assert isinstance(entry, FishSpecies)
            pref_s = " / ".join(entry.preferred_phases) if entry.preferred_phases else "ANY TIME"
            if rec.discovered:
                shiny_tag = (
                    "  [*SHINY*]"
                    if (rec.has_shiny and self.show_shiny_variant)
                    else ("  [SHINY UNLOCKED - Press Tab]" if rec.has_shiny else "")
                )
                self.card_title.text = f"{entry.name}{shiny_tag}"
                self.card_meta.text = (
                    f"{RARITY_LABELS[entry.rarity]}  |  {BIOME_DISPLAY_NAMES[entry.biome]}  |  "
                    f"ACTIVE: {pref_s}  |  CAUGHT: {rec.count} (SHINY: {rec.shiny_count})  |  BEST: {rec.best_cm:.1f} cm"
                )
                self.card_lore.text = f'"{entry.lore}"'
            else:
                self.card_title.text = "???  (Undiscovered Fish)"
                self.card_meta.text = f"{RARITY_LABELS[entry.rarity]}  |  HABITAT: {BIOME_DISPLAY_NAMES[entry.biome]}  |  ACTIVE: {pref_s}"
                self.card_lore.text = "Cast your line [F] in this zone's waters to log this catch in your Catch Book."
        elif self.active_tab == "mining":
            assert isinstance(entry, MineralSpec)
            dep_lbl = DEPOSIT_TYPES[entry.deposit_type].label
            if rec.discovered:
                shiny_tag = (
                    "  [*PRISTINE*]"
                    if (rec.has_shiny and self.show_shiny_variant)
                    else ("  [PRISTINE UNLOCKED - Press Tab]" if rec.has_shiny else "")
                )
                self.card_title.text = f"{entry.name}{shiny_tag}"
                self.card_meta.text = (
                    f"{RARITY_LABELS[entry.rarity]}  |  {BIOME_DISPLAY_NAMES[entry.biome]}  |  "
                    f"DEPOSIT: {dep_lbl}  |  MINED: {rec.count} (PRISTINE: {rec.shiny_count})  |  BEST: {rec.best_cm:.1f} ct"
                )
                self.card_lore.text = f'"{entry.lore}"'
            else:
                self.card_title.text = "???  (Undiscovered Mineral)"
                self.card_meta.text = f"{RARITY_LABELS[entry.rarity]}  |  ZONE: {BIOME_DISPLAY_NAMES[entry.biome]}  |  NODE: {dep_lbl}"
                self.card_lore.text = "Mine matching ore deposits [F] in this zone to log this mineral in your Catch Book."
        else:
            assert isinstance(entry, HerbSpec)
            if rec.discovered:
                shiny_tag = (
                    "  [*SHINY*]"
                    if (rec.has_shiny and self.show_shiny_variant)
                    else ("  [SHINY UNLOCKED - Press Tab]" if rec.has_shiny else "")
                )
                self.card_title.text = f"{entry.name}{shiny_tag}"
                self.card_meta.text = (
                    f"{RARITY_LABELS[entry.rarity]}  |  {BIOME_DISPLAY_NAMES[entry.biome]}  |  "
                    f"{entry.species}  |  GATHERED: {rec.count} (SHINY: {rec.shiny_count})  |  BEST: {rec.best_cm:.1f} g"
                )
                self.card_lore.text = f'"{entry.lore}"'
            else:
                self.card_title.text = "???  (Undiscovered Herb)"
                self.card_meta.text = f"{RARITY_LABELS[entry.rarity]}  |  HABITAT: {BIOME_DISPLAY_NAMES[entry.biome]}  |  {entry.species}"
                self.card_lore.text = "Forage wild plants [F] growing sporadically in this biome to log them in your Catch Book."

        self._rebuild_3d_specimen()

    def update(self, dt: float, time_s: float) -> None:
        if not self.is_open:
            return

        camera.fov = 52
        camera.position = STUDIO_ORIGIN + Vec3(0.0, 0.22, -4.85)
        camera.rotation = (0.0, 0.0, 0.0)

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

        entry = self.selected_entry
        rec = self.profile.get_record(entry.id)
        if rec.discovered and rec.has_shiny and self.show_shiny_variant:
            pulse = 0.5 + 0.5 * math.sin(time_s * 4.5)
            if isinstance(entry, FishSpecies):
                b0, f0 = entry.shiny_body_rgb, entry.shiny_fin_rgb
            elif isinstance(entry, HerbSpec):
                b0, f0 = entry.shiny_petal_rgb, entry.shiny_accent_rgb
            else:
                b0, f0 = entry.shiny_rgb, entry.shiny_accent_rgb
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
