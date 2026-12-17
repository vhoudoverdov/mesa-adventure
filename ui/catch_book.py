"""Native Ursina Catch Book UI & live 3D rotating specimen showcase for mesa-adventure.

Supports tabbed browsing across modular professions:
  [1] FISHING (12 zone-specific blocky fish species)
  [2] MINING  (12 zone & dungeon minerals, ores, and relic crystals)
  [3] HERBALISM (wild herbs)
  [4] COOKING (50 campfire seafood-stew dishes, each with a Masterwork version)
  [5] ALCHEMY (43 brewed potions, each with a Quintessence version)
"""
from __future__ import annotations

import math

from ursina import Button, Entity, Text, Vec3, camera, color, destroy, held_keys, mouse
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.cooking import DISH_CATALOG, DishSpec, ingredient_name, masterwork_chance
from assets.professions.cooking_visuals import create_dish_entity
from assets.professions.alchemy import POTION_CATALOG, PotionSpec, quintessence_chance
from assets.professions.alchemy_visuals import create_potion_entity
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
        self.active_tab: str = "fishing"  # "fishing" | "mining" | "herbalism" | "cooking" | "alchemy"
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
            scale=(28.0, 26.0, 0.5),
            color=color.rgb32(18, 22, 34),
            shader=unlit_shader,
            unlit=True,
            fog=False,
        )
        # Studio lighting is driven cleanly by AtmosphereController.apply_studio_lighting()
        # so no stray PointLight competes for lit_with_shadows_shader's p3d_LightSource[0].

        # Rotating collector's display board pivot (beveled molded border, staggered plank relief & brass cradles)
        self.board_pivot = Entity(parent=self.stage, position=(0.80, 0.52, 0.0), scale=0.86)
        # Plaque geometry sits under _plaque_root so Cooking can lay it flat as a hearth trivet under the pot.
        self._plaque_root = Entity(parent=self.board_pivot)
        self.board_trim = Entity(
            parent=self._plaque_root,
            model="cube",
            position=(0.0, 0.0, 0.30),
            scale=(2.82, 1.60, 0.10),
            color=color.rgb32(62, 38, 24),
            shader=lit_with_shadows_shader,
        )
        self._board_border_rails: list[Entity] = [
            Entity(
                parent=self._plaque_root,
                model="cube",
                position=(0.0, sy_r * 0.72, 0.21),
                scale=(2.78, 0.14, 0.12),
                color=color.rgb32(96, 58, 36),
                shader=lit_with_shadows_shader,
            )
            for sy_r in (-1.0, 1.0)
        ] + [
            Entity(
                parent=self._plaque_root,
                model="cube",
                position=(sx_r * 1.32, 0.0, 0.21),
                scale=(0.14, 1.28, 0.12),
                color=color.rgb32(96, 58, 36),
                shader=lit_with_shadows_shader,
            )
            for sx_r in (-1.0, 1.0)
        ]
        for sx_c in (-1.31, 1.31):
            for sy_c in (-0.71, 0.71):
                Entity(
                    parent=self._plaque_root,
                    model="cube",
                    position=(sx_c, sy_c, 0.135),
                    scale=(0.075, 0.075, 0.04),
                    color=color.rgb32(222, 182, 76),
                    shader=lit_with_shadows_shader,
                )
        # Recessed shadow backing (`self.board_face`) + 4 running-bond staggered plank/tile courses
        self.board_face = Entity(
            parent=self._plaque_root,
            model="cube",
            position=(0.0, 0.0, 0.235),
            scale=(2.48, 1.28, 0.06),
            color=color.rgb32(84, 52, 30),
            shader=lit_with_shadows_shader,
        )
        self._board_planks: list[tuple[Entity, int]] = []
        p_ys = (-0.45, -0.15, 0.15, 0.45)
        for r_i, py_b in enumerate(p_ys):
            is_odd_b = (r_i % 2 == 1)
            wts_b = (0.5, 1.0, 1.0, 0.5) if is_odd_b else (1.0, 1.0, 1.0)
            x_cur_b = -1.22
            pitch_b = 2.44 / 3.0
            for c_i, wb in enumerate(wts_b):
                sw_b = wb * pitch_b
                xc_b = x_cur_b + 0.5 * sw_b
                x_cur_b += sw_b
                sh_off = (-10, 10, -4, 6)[(r_i * 3 + c_i * 5) % 4]
                dz_b = 0.185 if ((r_i + c_i) % 3 == 1) else 0.193
                pl = Entity(
                    parent=self._plaque_root,
                    model="cube",
                    position=(xc_b, py_b, dz_b),
                    scale=(sw_b - 0.024, 0.276, 0.036),
                    color=color.rgb32(146, 94, 54),
                    shader=lit_with_shadows_shader,
                )
                self._board_planks.append((pl, sh_off))
        # Twin sculpted brass trophy-mounting pegs projecting cleanly forward to cradle the specimen
        self._fish_brackets: list[Entity] = []
        for bx_m in (-0.42, 0.42):
            br_base = Entity(
                parent=self._plaque_root,
                model="cube",
                position=(bx_m, 0.04, 0.145),
                scale=(0.14, 0.18, 0.05),
                color=color.rgb32(154, 122, 54),
                shader=lit_with_shadows_shader,
            )
            br_arm = Entity(
                parent=self._plaque_root,
                model="cube",
                position=(bx_m, 0.04, 0.01),
                scale=(0.08, 0.10, 0.24),
                color=color.rgb32(204, 166, 74),
                shader=lit_with_shadows_shader,
            )
            self._fish_brackets.extend([br_base, br_arm])
        self._nameplate_frame = Entity(
            parent=self._plaque_root,
            model="cube",
            position=(0.0, -0.49, 0.145),
            scale=(1.26, 0.22, 0.04),
            color=color.rgb32(96, 74, 34),
            shader=lit_with_shadows_shader,
        )
        self.nameplate = Entity(
            parent=self._plaque_root,
            model="cube",
            position=(0.0, -0.49, 0.115),
            scale=(1.16, 0.16, 0.03),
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
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(-0.57, -0.01), scale=(0.60, 0.84), color=color.rgba32(16, 20, 32, 232)), 10)

        # Profession Tab Buttons: [1] Fish | [2] Mine | [3] Herb
        self._tab_buttons: dict[str, Button] = {}
        for tab_key, tab_lbl, tx in (
            ("fishing", "[1] Fish", -0.811),
            ("mining", "[2] Mine", -0.693),
            ("herbalism", "[3] Herb", -0.575),
            ("cooking", "[4] Cook", -0.457),
            ("alchemy", "[5] Brew", -0.339),
        ):
            tbtn = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=tab_lbl,
                    position=(tx, 0.378),
                    scale=(0.112, 0.046),
                    color=color.rgba32(36, 48, 72, 240),
                    highlight_color=color.rgba32(58, 74, 110, 250),
                    pressed_color=color.rgba32(72, 92, 132, 255),
                    on_click=lambda k=tab_key: self.set_tab(k),
                ),
                20,
            )
            if tbtn.text_entity is not None:
                tbtn.text_entity.use_tags = False
                tbtn.text_entity.scale *= 0.50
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
                    position=(-0.57, y_cur),
                    scale=(0.56, 0.048),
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
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0.29, -0.32), scale=(1.12, 0.21), color=color.rgba32(16, 20, 32, 236)), 10)
        self.card_title = ui_layer(Text(parent=self.ui_root, text="", position=(-0.25, -0.235), scale=1.08, color=color.white, use_tags=False), 30)
        self.card_meta = ui_layer(Text(parent=self.ui_root, text="", position=(-0.25, -0.285), scale=0.76, color=color.rgb32(206, 218, 236), use_tags=False), 30)
        self.card_lore = ui_layer(Text(parent=self.ui_root, text="", position=(-0.25, -0.335), scale=0.74, color=color.rgb32(166, 180, 204), use_tags=False), 30)

        # Bottom hotkey footer
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0, -0.468), scale=(2.0, 0.064), color=color.rgba32(14, 18, 28, 240)), 10)
        ui_layer(
            Text(
                parent=self.ui_root,
                text="[1-5] Fish/Mine/Herb/Cook/Brew  |  [Up/Down or Click] Browse  |  [Left/Right or RMB] Spin 3D  |  [Tab] Shiny/Masterwork/Quintessence  |  [C / Esc] Back",
                position=(-0.86, -0.455),
                scale=0.72,
                color=color.rgb32(176, 188, 206),
                use_tags=False,
            ),
            30,
        )

    @property
    def _active_catalog(self) -> tuple[FishSpecies, ...] | tuple[MineralSpec, ...] | tuple[HerbSpec, ...] | tuple[DishSpec, ...] | tuple[PotionSpec, ...]:
        if self.active_tab == "fishing":
            return FISH_CATALOG
        if self.active_tab == "mining":
            return MINERAL_CATALOG
        if self.active_tab == "cooking":
            return DISH_CATALOG
        if self.active_tab == "alchemy":
            return POTION_CATALOG
        return HERB_CATALOG

    @property
    def selected_entry(self) -> FishSpecies | MineralSpec | HerbSpec | DishSpec | PotionSpec:
        cat = self._active_catalog
        return cat[self.selected_idx % len(cat)]

    def set_tab(self, tab_key: str) -> None:
        if tab_key not in ("fishing", "mining", "herbalism", "cooking", "alchemy"):
            return
        if self.active_tab != tab_key:
            self.active_tab = tab_key
            self.selected_idx = 0
            self._scroll_offset = 0
            self.manual_yaw_deg = 0.0
        self.refresh()

    def open_book(self, tab: str | None = None) -> None:
        if tab in ("fishing", "mining", "herbalism", "cooking", "alchemy"):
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

        def _paint_plaque(
            trim_rgb: tuple[int, int, int],
            face_rgb: tuple[int, int, int],
            seam_rgb: tuple[int, int, int],
        ) -> None:
            t_col = color.rgb32(*trim_rgb)
            t_sh = unlit_shader if display_shiny else lit_with_shadows_shader
            self.board_trim.color = color.rgb32(max(12, trim_rgb[0] - 28), max(12, trim_rgb[1] - 22), max(12, trim_rgb[2] - 16))
            self.board_trim.shader = t_sh
            for rl in self._board_border_rails:
                rl.color = t_col
                rl.shader = t_sh
            self.board_face.color = color.rgb32(*seam_rgb)
            for pl, sh_off in self._board_planks:
                pl.color = color.rgb32(
                    max(14, min(248, face_rgb[0] + sh_off)),
                    max(14, min(248, face_rgb[1] + int(round(sh_off * 0.85)))),
                    max(14, min(248, face_rgb[2] + int(round(sh_off * 0.75)))),
                )
            self.nameplate.color = color.rgb32(246, 212, 96) if discovered else color.rgb32(88, 96, 114)
            self._nameplate_frame.color = color.rgb32(118, 92, 40) if discovered else color.rgb32(48, 54, 68)

        # Reset plaque orientation (upright wall board for Fish/Mine/Herb; flat hearth trivet for Cooking)
        self._plaque_root.position = Vec3(0.0, 0.0, 0.0)
        self._plaque_root.rotation = Vec3(0.0, 0.0, 0.0)

        if self.active_tab == "fishing":
            assert isinstance(entry, FishSpecies)
            _paint_plaque(
                (224, 178, 66) if display_shiny else (96, 58, 36),
                (146, 94, 54) if discovered else (54, 58, 72),
                (68, 42, 24) if discovered else (30, 34, 46),
            )
            for br in self._fish_brackets:
                br.enabled = True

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
            _paint_plaque(
                (246, 198, 72) if display_shiny else (118, 92, 64),
                (44, 48, 68) if discovered else (34, 38, 52),
                (22, 26, 38),
            )
            for br in self._fish_brackets:
                br.enabled = False

            self._specimen_root, self._shiny_parts = create_mineral_entity(
                entry,
                parent=self.board_pivot,
                scale=0.66,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
            self._specimen_root.position = Vec3(0.0, -0.08, -0.44)
        elif self.active_tab == "cooking":
            assert isinstance(entry, DishSpec)
            # Smoky hearth-brick serving trivet laid flat under the pot (golden trim for Masterwork)
            _paint_plaque(
                (246, 198, 78) if display_shiny else (130, 70, 44),
                (84, 52, 40) if discovered else (46, 40, 42),
                (36, 24, 20),
            )
            for br in self._fish_brackets:
                br.enabled = False

            # Lay the plaque horizontally with its front face (-Z) pointing straight up (+Y)
            # and its bottom nameplate (-Y) toward the camera (-Z): rotation_x = +90 deg maps
            # (0, -1, 0) -> (0, 0, -1) and (0, 0, -1) -> (0, +1, 0) in Ursina's left-handed frame.
            self._plaque_root.rotation = Vec3(90.0, 0.0, 0.0)
            self._plaque_root.position = Vec3(0.0, -0.05, 0.0)

            self._specimen_root, self._shiny_parts = create_dish_entity(
                entry,
                parent=self.board_pivot,
                scale=1.24,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
            # Rest the pot cleanly on top of the flat hearth bricks, behind the brass nameplate.
            self._specimen_root.position = Vec3(0.0, -0.215, 0.14)
        elif self.active_tab == "alchemy":
            assert isinstance(entry, PotionSpec)
            # Violet-oak apothecary shelf with brass trim; Quintessence gilds the frame
            _paint_plaque(
                (246, 206, 92) if display_shiny else (132, 96, 58),
                (62, 44, 76) if discovered else (40, 36, 52),
                (28, 20, 38),
            )
            for br in self._fish_brackets:
                br.enabled = False

            self._specimen_root, self._shiny_parts = create_potion_entity(
                entry,
                parent=self.board_pivot,
                scale=0.8,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
            self._specimen_root.position = Vec3(0.0, -0.47, -0.44)
        else:
            assert isinstance(entry, HerbSpec)
            # Botanical sage-green pressed-specimen frame for Herbalism!
            _paint_plaque(
                (246, 206, 78) if display_shiny else (86, 118, 76),
                (46, 68, 50) if discovered else (36, 46, 42),
                (24, 36, 28),
            )
            for br in self._fish_brackets:
                br.enabled = False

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
        cook_lv = self.profile.get_profession("cooking").level
        alch_lv = self.profile.get_profession("alchemy").level
        tab_labels = {
            "fishing": f"[1] Fish L{fish_lv}",
            "mining": f"[2] Mine L{mine_lv}",
            "herbalism": f"[3] Herb L{herb_lv}",
            "cooking": f"[4] Cook L{cook_lv}",
            "alchemy": f"[5] Brew L{alch_lv}",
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
        odds_lbl = "SHINY ODDS"
        if self.active_tab == "fishing":
            prof = self.profile.get_profession("fishing")
            stats = fishing_stats_for_level(prof.level)
            prof_lbl = "FISHING"
            var_lbl = "SHINIES"
        elif self.active_tab == "cooking":
            prof = self.profile.get_profession("cooking")
            stats = {"shiny_chance": masterwork_chance(prof.level, self.selected_entry)}
            prof_lbl = "COOKING"
            var_lbl = "MASTERWORKS"
            odds_lbl = "MASTERWORK ODDS"
        elif self.active_tab == "alchemy":
            prof = self.profile.get_profession("alchemy")
            stats = {"shiny_chance": quintessence_chance(prof.level, self.selected_entry)}
            prof_lbl = "ALCHEMY"
            var_lbl = "QUINTESSENCES"
            odds_lbl = "QUINTESSENCE ODDS"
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
            f"|  {odds_lbl}: {stats['shiny_chance'] * 100:.1f}%"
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
                shown_name = f"Shiny {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = f"{shown_name}{shiny_tag}"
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
        elif self.active_tab == "cooking":
            assert isinstance(entry, DishSpec)
            if rec.discovered:
                mw_tag = (
                    "  [*MASTERWORK*]"
                    if (rec.has_shiny and self.show_shiny_variant)
                    else ("  [MASTERWORK UNLOCKED - Press Tab]" if rec.has_shiny else "")
                )
                shown_hp = entry.masterwork_hp if (rec.has_shiny and self.show_shiny_variant) else entry.heal_hp
                recipe = " + ".join(f"{q}x {ingredient_name(sid)}" for sid, q in entry.ingredients)
                self.card_title.text = f"{entry.name}{mw_tag}"
                self.card_meta.text = (
                    f"{RARITY_LABELS[entry.rarity]}  |  RECIPE: {recipe}  |  COOKED: {rec.count} "
                    f"(MASTERWORK: {rec.shiny_count})  |  HEALS: {shown_hp} HP"
                )
                self.card_lore.text = f'"{entry.lore}"  Masterwork heals {entry.masterwork_hp} HP (needs Cooking Lv.{entry.min_level}).'
            else:
                hint = " & ".join(ingredient_name(sid) for sid in entry.fish_ids)
                self.card_title.text = "???  (Undiscovered Dish)"
                self.card_meta.text = f"{RARITY_LABELS[entry.rarity]}  |  MADE WITH: {hint} + herbs"
                self.card_lore.text = "Place fish and herbs in the cooking slots at a campfire [F] and cook them to log this dish."
        elif self.active_tab == "alchemy":
            assert isinstance(entry, PotionSpec)
            if rec.discovered:
                q_tag = (
                    "  [*QUINTESSENCE*]"
                    if (rec.has_shiny and self.show_shiny_variant)
                    else ("  [QUINTESSENCE UNLOCKED - Press Tab]" if rec.has_shiny else "")
                )
                shown = entry.display_name(1, rec.has_shiny and self.show_shiny_variant)
                self.card_title.text = f"{shown}{q_tag}"
                self.card_meta.text = (
                    f"{RARITY_LABELS[entry.rarity]}  |  {entry.family.upper()}  |  RECIPE: {entry.recipe_hint()}  |  "
                    f"BREWED: {rec.count} (QUINTESSENCE: {rec.shiny_count})  |  Lv.{entry.min_level}+"
                )
                self.card_lore.text = f'"{entry.lore}"  Brew with Spring Water for a Tincture, Distilled Spirit for an Elixir.'
            else:
                self.card_title.text = "???  (Undiscovered Potion)"
                self.card_meta.text = f"{RARITY_LABELS[entry.rarity]}  |  {entry.family.upper()}  |  NEEDS: {len(entry.reqs)} aspect(s)  |  Lv.{entry.min_level}+"
                self.card_lore.text = "Combine herbs and reagents at a campfire [F] (Alchemy tab) so their aspects match a recipe to log this potion."
        else:
            assert isinstance(entry, HerbSpec)
            if rec.discovered:
                shiny_tag = (
                    "  [*SHINY*]"
                    if (rec.has_shiny and self.show_shiny_variant)
                    else ("  [SHINY UNLOCKED - Press Tab]" if rec.has_shiny else "")
                )
                shown_name = f"Shiny {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = f"{shown_name}{shiny_tag}"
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
        if self.active_tab == "cooking":
            # High downward culinary angle (46 deg) looking into the dish contents
            # while framing the entire flat hearth trivet cleanly in the showcase pane.
            camera.position = STUDIO_ORIGIN + Vec3(0.08, 4.08, -3.72)
            camera.rotation = (46.0, 0.0, 0.0)
        else:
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
            if isinstance(entry, (DishSpec, PotionSpec)):
                # Dishes and potions keep their own per-part palette; just breathe the brightness.
                k = 0.88 + 0.16 * pulse
                for part in self._shiny_parts:
                    br = getattr(part, "base_rgb", None)
                    if br is not None:
                        part.color = color.rgb32(min(255, int(br[0] * k)), min(255, int(br[1] * k)), min(255, int(br[2] * k)))
            else:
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
                if isinstance(entry, (DishSpec, PotionSpec)):
                    spk.position = Vec3(
                        math.cos(ang) * 0.92,
                        0.36 + math.sin(ang * 1.5) * 0.24,
                        0.08 + math.sin(ang) * 0.62,
                    )
                else:
                    spk.position = Vec3(
                        math.cos(ang) * 1.24,
                        0.08 + math.sin(ang * 1.5) * 0.58,
                        -0.36 - 0.22 * math.sin(ang),
                    )
