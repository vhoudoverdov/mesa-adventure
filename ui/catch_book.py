"""Native Ursina Catch Book UI & live 3D rotating specimen showcase for mesa-adventure.

Supports tabbed browsing across modular professions:
  [1] FISHING (12 zone-specific blocky fish species)
  [2] MINING  (12 zone & dungeon minerals, ores, and relic crystals)
  [3] HERBALISM (wild herbs)
  [4] COOKING (50 campfire seafood-stew dishes, each with a Masterwork version)
  [5] ALCHEMY (43 brewed potions, each with a Quintessence version)
  [6] FORGING (12 campfire forgecraft recipes, each with a Masterwork version)
  [7] PETS    (Menagerie of cosmetic familiars, logged the first time each is summoned)

The tab bar is data-driven (`_TAB_GROUPS`): one row of buttons per group (Gathering / Crafting / Collection).
"""
from __future__ import annotations

import math

from ursina import Button, Entity, Text, Vec3, camera, color, destroy, held_keys, mouse
from ursina.shaders import unlit_shader

from assets.items.pet_catalog import PET_SPECS, PetSpec
from assets.pets.visuals import PetRig, build_pet_rig
from assets.professions.cooking import DISH_CATALOG, DishSpec, ingredient_name, masterwork_chance
from assets.professions.cooking_visuals import create_dish_entity
from assets.professions.alchemy import POTION_CATALOG, PotionSpec, quintessence_chance
from assets.professions.alchemy_visuals import create_potion_entity
from assets.professions.fishing import FISH_CATALOG, FishSpecies, fishing_stats_for_level
from assets.professions.fishing_visuals import create_fish_entity
from assets.professions.forgecraft import FORGE_RECIPES, ForgeRecipe, forge_masterwork_chance
from assets.professions.forgecraft_visuals import create_forge_entity
from assets.professions.herbalism import HERB_CATALOG, HerbSpec, herbalism_stats_for_level
from assets.professions.herbalism_visuals import create_herb_entity
from assets.professions.mining import DEPOSIT_TYPES, MINERAL_CATALOG, MineralSpec, mining_stats_for_level
from assets.professions.mining_visuals import create_mineral_entity
from assets.professions.core import (
    PROFESSION_REGISTRY,
    PROFESSION_SPECS,
    RARITY_LABELS,
    RARITY_RGB,
    PlayerProfile,
)
from ui.theme import ui_layer
from world.overworld_data import BIOME_DISPLAY_NAMES


STUDIO_ORIGIN = Vec3(0.0, -240.0, 0.0)

_ZONE_SHORT = {
    "mesa": "MESA",
    "valley": "VALLEY",
    "alpine": "ALPINE",
    "tomb": "TOMB",
}


def _silhouette(ent: Entity) -> None:
    """Flatten a built rig to a dark unlit silhouette (undiscovered specimen look)."""
    for ch in ent.children:
        if getattr(ch, "model", None) is not None:
            ch.color = color.rgb32(22, 26, 38)
            ch.shader = unlit_shader
            ch.unlit = True
        _silhouette(ch)


class CatchBookUI:
    """Interactive Catch Book (Fishing, Mining, Herbs, Cooking, Brewing, Forging, Pets) with a live 3D showcase stage."""

    # (group caption, ((tab key, hotkey number, short label), ...)) -> one row of tab buttons per group
    _TAB_GROUPS: tuple[tuple[str, tuple[tuple[str, int, str], ...]], ...] = (
        ("Gathering", (("fishing", 1, "Fish"), ("mining", 2, "Mine"), ("herbalism", 3, "Herb"))),
        ("Crafting", (("cooking", 4, "Cook"), ("alchemy", 5, "Brew"), ("forging", 6, "Forge"))),
        ("Collection", (("pets", 7, "Pets"),)),
    )
    _TAB_ROW_Y0: float = 0.394
    _TAB_ROW_STEP: float = 0.044
    _TAB_COL_X: tuple[float, ...] = (-0.76, -0.57, -0.38)
    _ROWS_Y0: float = 0.254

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

        # Rotating specimen pivot
        self.board_pivot = Entity(parent=self.stage, position=(0.80, 0.52, 0.0), scale=0.86)

        self._specimen_root: Entity | None = None
        self._fish_tail: Entity | None = None
        self._shiny_parts: list[Entity] = []
        self._pet_rig: PetRig | None = None  # Menagerie tab: animated rig of the selected familiar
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

        # Grouped tab bar, one row per `_TAB_GROUPS` entry (Gathering | Crafting | Collection)
        self._tab_buttons: dict[str, Button] = {}
        tab_layout: list[tuple[str, int, str, float, float]] = []
        for row_i, (_caption, tabs) in enumerate(self._TAB_GROUPS):
            ty_row = self._TAB_ROW_Y0 - row_i * self._TAB_ROW_STEP
            for col_i, (k_, n_, lbl_) in enumerate(tabs):
                tab_layout.append((k_, n_, lbl_, self._TAB_COL_X[col_i], ty_row))
        for tab_key, num, short_lbl, tx, ty in tab_layout:
            tbtn = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=f"[{num}] {short_lbl}",
                    position=(tx, ty),
                    scale=(0.180, 0.038),
                    color=color.rgba32(36, 48, 72, 240),
                    highlight_color=color.rgba32(58, 74, 110, 250),
                    pressed_color=color.rgba32(72, 92, 132, 255),
                    on_click=lambda k=tab_key: self.set_tab(k),
                ),
                20,
            )
            if tbtn.text_entity is not None:
                tbtn.text_entity.use_tags = False
                tbtn.text_entity.scale *= 0.56
                ui_layer(tbtn.text_entity, 32)
            self._tab_buttons[tab_key] = tbtn

        # 12 reusable specimen entry rows (sliding window over all entries per tab)
        self._row_buttons: list[Button] = []
        y_cur = self._ROWS_Y0
        for idx in range(12):
            btn = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=" ",
                    position=(-0.57, y_cur),
                    scale=(0.56, 0.045),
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
            y_cur -= 0.052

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
                text="[1-7] Fish/Mine/Herb/Cook/Brew/Forge/Pets  |  [Up/Down or Click] Browse  |  [Left/Right or RMB] Spin 3D  |  [Tab] Shiny/Masterwork/Quintessence  |  [C / Esc] Back",
                position=(-0.86, -0.455),
                scale=0.72,
                color=color.rgb32(176, 188, 206),
                use_tags=False,
            ),
            30,
        )

    _CATALOG_BY_PROFESSION = {
        "fishing": FISH_CATALOG,
        "mining": MINERAL_CATALOG,
        "herbalism": HERB_CATALOG,
        "cooking": DISH_CATALOG,
        "alchemy": POTION_CATALOG,
        "forging": FORGE_RECIPES,
        "pets": PET_SPECS,
    }

    @property
    def _active_catalog(self) -> tuple[FishSpecies, ...] | tuple[MineralSpec, ...] | tuple[HerbSpec, ...] | tuple[DishSpec, ...] | tuple[PotionSpec, ...] | tuple[ForgeRecipe, ...] | tuple[PetSpec, ...]:
        return self._CATALOG_BY_PROFESSION.get(self.active_tab, HERB_CATALOG)

    @property
    def selected_entry(self) -> FishSpecies | MineralSpec | HerbSpec | DishSpec | PotionSpec | ForgeRecipe | PetSpec:
        cat = self._active_catalog
        return cat[self.selected_idx % len(cat)]

    def set_tab(self, tab_key: str) -> None:
        if tab_key not in self._CATALOG_BY_PROFESSION:
            return
        if self.active_tab != tab_key:
            self.active_tab = tab_key
            self.selected_idx = 0
            self._scroll_offset = 0
            self.manual_yaw_deg = 0.0
        self.refresh()

    def open_book(self, tab: str | None = None) -> None:
        if tab is not None and tab in self._CATALOG_BY_PROFESSION:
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
        if self._specimen_root is not None:
            destroy(self._specimen_root)
            self._specimen_root = None
            self._fish_tail = None
            self._shiny_parts = []
        self._pet_rig = None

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
        self._pet_rig = None

        if self.active_tab == "pets":
            pet_spec = self.selected_entry
            assert isinstance(pet_spec, PetSpec)
            known = pet_spec.pet_id in self.profile.pets_discovered
            is_hover = pet_spec.locomotion == "hover"
            rig = build_pet_rig(pet_spec, self.board_pivot, scale=2.3 if is_hover else 2.5)
            rig.root.position = Vec3(0.0, 0.0 if is_hover else -0.62, 0.0)
            if not known:
                _silhouette(rig.root)
            self._pet_rig = rig
            self._specimen_root = rig.root
            for spk in self._sparkles:
                spk.enabled = False
            return

        entry = self.selected_entry
        rec = self.profile.get_record(entry.id)
        discovered = rec.discovered
        display_shiny = discovered and rec.has_shiny and self.show_shiny_variant

        pspec = PROFESSION_REGISTRY.get(self.active_tab, PROFESSION_REGISTRY["herbalism"])
        if self.active_tab == "fishing":
            assert isinstance(entry, FishSpecies)
            sc = pspec.stage_scale if entry.body_shape != "titan" else 0.90
            self._specimen_root, self._fish_tail, self._shiny_parts = create_fish_entity(
                entry,
                parent=self.board_pivot,
                scale=sc,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
        else:
            builder = {
                "mining": create_mineral_entity,
                "cooking": create_dish_entity,
                "alchemy": create_potion_entity,
                "forging": create_forge_entity,
                "herbalism": create_herb_entity,
            }.get(self.active_tab, create_herb_entity)
            stage_scale = 2.0 if self.active_tab == "forging" else pspec.stage_scale
            self._specimen_root, self._shiny_parts = builder(
                entry,
                parent=self.board_pivot,
                scale=stage_scale,
                is_shiny=display_shiny,
                silhouette=not discovered,
            )
        self._specimen_root.position = Vec3(*pspec.stage_offset)

        for spk in self._sparkles:
            spk.enabled = discovered and display_shiny

    def refresh(self) -> None:
        """Refresh UI tabs, header stats, roster rows, info card, and 3D mounted specimen."""
        tab_labels = {
            sp.id: f"[{sp.hotkey_num}] {sp.short_tab} L{self.profile.get_profession(sp.id).level}"
            for sp in PROFESSION_SPECS
        }
        tab_labels["forging"] = f"[6] Forge L{self.profile.get_profession('mining').level}"
        for k, tbtn in self._tab_buttons.items():
            if k in tab_labels:
                tbtn.text = tab_labels[k]
            if k == self.active_tab:
                tbtn.color = color.rgba32(72, 96, 142, 250)
                tbtn.text_color = color.rgb32(255, 232, 136)
            else:
                tbtn.color = color.rgba32(26, 32, 48, 220)
                tbtn.text_color = color.rgb32(156, 170, 196)

        if self.active_tab == "pets":
            self._refresh_pets()
            return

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
        elif self.active_tab == "forging":
            prof = self.profile.get_profession("mining")
            stats = {"shiny_chance": forge_masterwork_chance(prof.level, self.selected_entry)}
            prof_lbl = "FORGING (MINING)"
            var_lbl = "MASTERWORKS"
            odds_lbl = "MASTERWORK ODDS"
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
        elif self.active_tab == "forging":
            assert isinstance(entry, ForgeRecipe)
            dep_str = " + ".join(
                f"{qty}x {DEPOSIT_TYPES[d].label if d in DEPOSIT_TYPES else d.title()}" for d, qty in entry.deposits
            )
            if rec.discovered:
                mw_tag = (
                    "  [*MASTERWORK*]"
                    if (rec.has_shiny and self.show_shiny_variant)
                    else ("  [MASTERWORK UNLOCKED - Press Tab]" if rec.has_shiny else "")
                )
                shown_name = f"Masterwork {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = f"{shown_name}{mw_tag}"
                self.card_meta.text = (
                    f"{RARITY_LABELS[entry.rarity]}  |  RECIPE: {dep_str}  |  FORGED: {rec.count} "
                    f"(MASTERWORK: {rec.shiny_count})  |  Mining Lv.{entry.min_level}+"
                )
                self.card_lore.text = f'"{entry.description}"  Shiny minerals boost Masterwork odds by +35%.'
            else:
                self.card_title.text = "???  (Undiscovered Forging Recipe)"
                self.card_meta.text = f"{RARITY_LABELS[entry.rarity]}  |  TYPE: {entry.kind.upper()}  |  NEEDS: {dep_str}  |  Mining Lv.{entry.min_level}+"
                self.card_lore.text = "Place matching mined ores/gems in the Campfire Forge tab [F] to forge and log this recipe."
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

    def _refresh_pets(self) -> None:
        """Menagerie tab: header, rows and info card for the cosmetic familiars (no XP / shiny variants)."""
        cat = PET_SPECS
        known = self.profile.pets_discovered
        active = self.profile.active_pet
        self.header_text.text = (
            f"CATCH BOOK  |  MENAGERIE  |  FAMILIARS MET: {sum(1 for s in cat if s.pet_id in known)}/{len(cat)}  "
            f"|  FOLLOWING YOU: {next((s.name.replace(' Figurine', '').replace(' Scale', '') for s in cat if s.pet_id == active), 'none')}"
        )
        n_rows = len(self._row_buttons)
        self._scroll_offset = max(0, min(self._scroll_offset, max(0, len(cat) - n_rows)))
        for row_i, btn in enumerate(self._row_buttons):
            idx = self._scroll_offset + row_i
            if idx >= len(cat):
                btn.enabled = False
                continue
            btn.enabled = True
            sp = cat[idx]
            seen = sp.pet_id in known
            mark = "*" if sp.pet_id == active else ("+" if seen else ".")
            label = sp.name.replace(" Figurine", "").replace(" Scale", "") if seen else "???  (Familiar)"
            btn.text = f" [{mark}] {label}"
            if idx == self.selected_idx:
                btn.color = color.rgba32(58, 74, 110, 245)
                btn.text_color = color.white
            else:
                btn.color = color.rgba32(24, 30, 46, 200)
                btn.text_color = color.rgb32(*(sp.primary_rgb if seen else (106, 118, 138)))
        sp = cat[self.selected_idx % len(cat)]
        seen = sp.pet_id in known
        self.card_title.color = color.rgb32(*(sp.primary_rgb if seen else (166, 180, 204)))
        move = "Always on the ground" if sp.locomotion == "ground" else "Floats at shoulder height"
        if seen:
            nick = sp.name.replace(" Figurine", "").replace(" Scale", "")
            self.card_title.text = nick + ("  [FOLLOWING]" if sp.pet_id == active else "")
            self.card_meta.text = f"Cosmetic familiar  |  {move}  |  Never fights, never buffed  |  Charm: {sp.name}"
            self.card_lore.text = f'"{sp.description}"'
        else:
            self.card_title.text = "???  (Undiscovered Familiar)"
            self.card_meta.text = "Cosmetic familiar  |  Sold at trinket vendors"
            self.card_lore.text = "Buy a familiar charm, then double-click it in your pack to call it out and log it here."
        self._rebuild_3d_specimen()

    def update(self, dt: float, time_s: float) -> None:
        if not self.is_open:
            return

        camera.fov = 52
        if self.active_tab == "cooking":
            # High downward culinary angle (46 deg) looking into the dish contents.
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

        if self.active_tab == "pets":
            if self._pet_rig is not None:
                self._pet_rig.animate(time_s, moving=False)
                if self._pet_rig.spec.locomotion == "hover":
                    self._pet_rig.root.y = math.sin(time_s * 2.6) * 0.07  # same lazy bob as in the world
            return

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
