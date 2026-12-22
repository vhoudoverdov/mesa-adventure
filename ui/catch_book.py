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
import textwrap

from ursina import Button, Entity, Text, Texture, Vec3, camera, color, destroy, held_keys, mouse
from ursina.shaders import unlit_shader

from assets.items.pet_catalog import PET_SPECS, PetSpec
from assets.pets.visuals import PetRig, build_pet_rig
from assets.professions.cooking import DISH_CATALOG, DishSpec, ingredient_name, masterwork_chance
from assets.professions.cooking_visuals import create_dish_entity
from assets.professions.alchemy import POTION_CATALOG, PotionSpec, quintessence_chance
from assets.professions.alchemy_visuals import create_potion_entity
from assets.professions.fishing import FISH_CATALOG, FishSpecies, fishing_stats_for_level
from assets.professions.fishing_visuals import create_fish_entity
from assets.professions.forgecraft import FORGE_RECIPES, ForgeRecipe, catalyst_label, forge_masterwork_chance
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
from ui.specimen_icons import collect_boxes, render_icon
from ui.theme import (
    INK,
    LEATHER_DEEP,
    PARCHMENT,
    SLOT_BG,
    TRIM_BRONZE,
    TRIM_GOLD,
    ThemedText as Text,
    rgb,
    rgba,
    ui_layer,
)
from world.overworld_data import BIOME_DISPLAY_NAMES


STUDIO_ORIGIN = Vec3(0.0, -240.0, 0.0)

# Book-page tones that are specific to the Catch Book (the shared parchment/leather palette lives in ui.theme)
PARCHMENT_DEEP = (216, 201, 166)   # idle filter chips
CHIP_HOVER = (228, 214, 180)
CHIP_ON = (62, 34, 24)             # active filter chip (gold text)
TILE_FACE = (247, 238, 215)        # discovered specimen tile
TILE_HOVER = (255, 247, 226)
TILE_UNKNOWN = (214, 199, 164)     # undiscovered ("???") tile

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

    # (group caption, ((tab key, hotkey number, short label), ...)) -> ribbon tabs, one colour per group
    _TAB_GROUPS: tuple[tuple[str, tuple[tuple[str, int, str], ...]], ...] = (
        ("Gathering", (("fishing", 1, "Fish"), ("mining", 2, "Mine"), ("herbalism", 3, "Herb"))),
        ("Crafting", (("cooking", 4, "Cook"), ("alchemy", 5, "Brew"), ("forging", 6, "Forge"))),
        ("Collection", (("pets", 7, "Pets"),)),
    )
    _GROUP_RGB = {"Gathering": (61, 134, 198), "Crafting": (211, 138, 60), "Collection": (138, 106, 208)}
    # Book geometry in camera.ui units (aspect ~16:9 -> x in +-0.89, y in +-0.5)
    _PAGE_X0, _PAGE_X1, _SPINE_X = -0.81, 0.77, 0.09
    _PLATE_X0, _PLATE_X1, _PLATE_Y0, _PLATE_Y1 = 0.14, 0.72, -0.05, 0.37  # see-through window onto the 3D stage
    _COLS = 5
    _TILE_W, _TILE_H, _TILE_GAP = 0.150, 0.135, 0.014
    _GRID_X0, _GRID_W = -0.763, 5 * 0.150 + 4 * 0.014
    _GRID_TOP, _GRID_BOTTOM, _HDR_H, _CHIP_Y = 0.245, -0.385, 0.040, 0.290
    _POOL_TILES, _POOL_HDRS, _CARD_WRAP = 20, 5, 46
    _SB_X, _SB_W, _SB_TOP, _SB_BOT = 0.068, 0.018, 0.220, -0.350   # scrollbar track (camera.ui units)
    _RIB_X, _RIB_W, _RIB_H, _RIB_STEP, _RIB_Y0, _RIB_GROUP_GAP = 0.836, 0.082, 0.085, 0.092, 0.350, 0.018

    def __init__(self, profile: PlayerProfile) -> None:
        self.profile = profile
        self.is_open: bool = False
        self.active_tab: str = "fishing"  # "fishing" | "mining" | "herbalism" | "cooking" | "alchemy"
        self.selected_idx: int = 0
        self._layout_scroll: int = 0  # first visible row of the grouped tile layout
        self._filter: str = "all"  # "all" | "missing" | "variants"
        self._zone: str | None = None  # group-heading filter (biome / family / type)
        self._zones: list[str] = []
        self._layout: list[tuple[str, object]] = []
        self._display: list[int] = []
        self._follow_selection: bool = True  # next tile refresh scrolls the selected tile into view
        self._sb_drag: bool = False
        self._icon_cache: dict[tuple[str, str, bool], Texture] = {}
        self.show_shiny_variant: bool = True
        self.spin_angle: float = 0.0
        self.manual_yaw_deg: float = 0.0
        self._built: bool = False
        self._specimen_root: Entity | None = None
        self._fish_tail: Entity | None = None
        self._shiny_parts: list[Entity] = []
        self._pet_rig: PetRig | None = None  # Menagerie tab: animated rig of the selected familiar

        # Lightweight roots created up front; studio props and 2D album widgets build lazily on first open.
        self.stage = Entity(position=STUDIO_ORIGIN, enabled=False)
        self.ui_root = Entity(parent=camera.ui, enabled=False)

    def _ensure_built(self) -> None:
        """Lazily build the 3D studio stage and 2D Catch Book album on first open."""
        if self._built:
            return
        self._built = True

        # ---------------------------------------------------------------------
        # 1. Dedicated 3D Studio Stage (far below terrain so world never clips in)
        # ---------------------------------------------------------------------
        Entity(
            parent=self.stage,
            model="cube",
            position=(0.0, 0.0, 4.5),
            scale=(28.0, 26.0, 0.5),
            color=color.rgb32(48, 38, 30),  # warm sepia so the 3D plate window reads as part of the book
            shader=unlit_shader,
            unlit=True,
            fog=False,
        )
        # Studio lighting is driven cleanly by AtmosphereController.apply_studio_lighting()
        # so no stray PointLight competes for lit_with_shadows_shader's p3d_LightSource[0].

        # Rotating specimen pivot
        self.board_pivot = Entity(parent=self.stage, position=(1.14, 0.62, 0.0), scale=0.50)  # centred in the right page's plate window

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

        def _quad(x: float, y: float, w: float, h: float, rgb_: tuple[int, int, int], layer: int, a: int = 255) -> Entity:
            return ui_layer(Entity(parent=self.ui_root, model="quad", position=(x, y), scale=(w, h), color=rgba(rgb_, a)), layer)

        # Top header bar (progress summary stays on the dark bar above the book)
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

        # --- The book: leather cover, gold trim, two parchment pages split by a spine -------------------
        px0, px1 = self._PAGE_X0, self._PAGE_X1
        spx = self._SPINE_X
        cover_cx = (px0 + px1) / 2.0 + 0.02
        def _ring(w_: float, h_: float, t_: float, rgb_: tuple[int, int, int], layer: int) -> None:
            # hollow frame (4 strips): a solid cover quad would hide the 3D plate window cut into the right page
            _quad(cover_cx, h_ / 2.0 - t_ / 2.0, w_, t_, rgb_, layer)
            _quad(cover_cx, -h_ / 2.0 + t_ / 2.0, w_, t_, rgb_, layer)
            _quad(cover_cx - w_ / 2.0 + t_ / 2.0, 0.0, t_, h_ - 2 * t_, rgb_, layer)
            _quad(cover_cx + w_ / 2.0 - t_ / 2.0, 0.0, t_, h_ - 2 * t_, rgb_, layer)

        _ring((px1 - px0) + 0.07, 0.87, 0.035, LEATHER_DEEP, 8)
        _ring((px1 - px0) + 0.012, 0.812, 0.006, TRIM_BRONZE, 9)
        _quad((px0 + spx) / 2.0, 0.0, spx - px0, 0.80, PARCHMENT, 10)  # left page (specimen list)
        # right page = parchment frame around a see-through "plate" window so the live 3D stage shows through
        py0, py1 = self._PLATE_Y0, self._PLATE_Y1
        qx0, qx1 = self._PLATE_X0, self._PLATE_X1
        rcx = (spx + px1) / 2.0
        _quad(rcx, (py1 + 0.40) / 2.0, px1 - spx, 0.40 - py1, PARCHMENT, 10)  # above plate
        _quad(rcx, (-0.40 + py0) / 2.0, px1 - spx, py0 + 0.40, PARCHMENT, 10)  # below plate (info card)
        _quad((spx + qx0) / 2.0, (py0 + py1) / 2.0, qx0 - spx, py1 - py0, PARCHMENT, 10)
        _quad((qx1 + px1) / 2.0, (py0 + py1) / 2.0, px1 - qx1, py1 - py0, PARCHMENT, 10)
        for fx, fy, fw, fh in (  # plate frame
            ((qx0 + qx1) / 2.0, py1, qx1 - qx0 + 0.008, 0.006),
            ((qx0 + qx1) / 2.0, py0, qx1 - qx0 + 0.008, 0.006),
            (qx0, (py0 + py1) / 2.0, 0.006, py1 - py0),
            (qx1, (py0 + py1) / 2.0, 0.006, py1 - py0),
        ):
            _quad(fx, fy, fw, fh, TRIM_BRONZE, 12)
        _quad(spx, 0.0, 0.006, 0.80, TRIM_BRONZE, 12)  # spine

        # Left page: title, progress line, filter chips
        self.page_title = ui_layer(Text(parent=self.ui_root, text="", position=(self._GRID_X0, 0.392), scale=1.5, color=rgb(INK), use_tags=False), 30)
        self.page_sub = ui_layer(Text(parent=self.ui_root, text="", position=(self._GRID_X0, 0.343), scale=0.8, color=rgb(TRIM_BRONZE), use_tags=False), 30)
        self._chip_buttons: dict[str, Button] = {}
        for key, w_ in (("all", 0.066), ("missing", 0.106), ("variants", 0.112), ("zone", 0.250)):
            chip = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=" ",
                    position=(0.0, self._CHIP_Y),
                    scale=(w_, 0.030),
                    color=rgba(PARCHMENT_DEEP),
                    highlight_color=rgba(CHIP_HOVER),
                    pressed_color=rgba(TRIM_GOLD),
                    on_click=lambda k=key: self._on_chip(k),
                ),
                20,
            )
            if chip.text_entity is not None:
                chip.text_entity.use_tags = False
                chip.text_entity.scale *= 0.78
                ui_layer(chip.text_entity, 32)
                chip.text_ws = Vec3(*chip.text_entity.world_scale)
            self._chip_buttons[key] = chip

        # Specimen tiles (sliding window over grouped layout rows) + biome/type group headings
        self._tiles: list[dict] = []
        for t_i in range(self._POOL_TILES):
            btn = ui_layer(
                Button(
                    parent=self.ui_root,
                    text=" ",
                    position=(0.0, 0.0),
                    scale=(self._TILE_W, self._TILE_H),
                    color=rgba(TILE_FACE),
                    highlight_color=rgba(TILE_HOVER),
                    pressed_color=rgba(TRIM_GOLD),
                    on_click=lambda i=t_i: self._on_tile(i),
                ),
                20,
            )
            outline = ui_layer(Entity(parent=btn, model="quad", scale=(1.09, 1.10), color=rgba(TRIM_GOLD), enabled=False), 19)
            swatch_bd = ui_layer(Entity(parent=btn, model="quad", position=(0.0, 0.14), scale=(0.80, 0.54), color=rgba((232, 218, 184))), 21)
            swatch = ui_layer(Entity(parent=btn, model="quad", position=(0.0, 0.14), scale=(0.78, 0.50), color=color.white), 22)
            bar = ui_layer(Entity(parent=btn, model="quad", position=(0.0, -0.455), scale=(0.94, 0.07), color=rgba(SLOT_BG)), 22)
            star = ui_layer(Entity(parent=btn, model="quad", position=(0.385, 0.40), scale=(0.15, 0.17), rotation_z=45, color=rgba((255, 224, 96)), enabled=False), 24)
            name = ui_layer(Text(parent=self.ui_root, text="", origin=(0, 0), position=(0.0, 0.0), scale=0.58, color=rgb(INK), use_tags=False), 32)
            self._tiles.append({"btn": btn, "outline": outline, "swatch": swatch, "swatch_bd": swatch_bd, "bar": bar, "star": star, "name": name, "idx": -1})
        self._hdrs: list[dict] = []
        for _h in range(self._POOL_HDRS):
            txt = ui_layer(Text(parent=self.ui_root, text="", position=(0.0, 0.0), scale=0.78, color=rgb(TRIM_BRONZE), use_tags=False), 30)
            rule = _quad(0.0, 0.0, self._GRID_W, 0.003, TRIM_GOLD, 12)
            rule.enabled = False
            self._hdrs.append({"text": txt, "rule": rule})
        self.empty_text = ui_layer(
            Text(parent=self.ui_root, text="", origin=(0, 0), position=(self._GRID_X0 + self._GRID_W / 2.0, 0.05), scale=0.9, color=rgb(TRIM_BRONZE), use_tags=False),
            30,
        )

        # Scrollbar: up / down arrows, a clickable track and a draggable thumb (also driven by the mouse wheel)
        sb_cx, sb_len = self._SB_X, self._SB_TOP - self._SB_BOT
        self._sb_track = ui_layer(
            Button(parent=self.ui_root, model="quad", text=" ", position=(sb_cx, (self._SB_TOP + self._SB_BOT) / 2.0), scale=(self._SB_W, sb_len),
                   color=rgba(PARCHMENT_DEEP), highlight_color=rgba(PARCHMENT_DEEP), pressed_color=rgba(PARCHMENT_DEEP),
                   on_click=self._on_track_click),
            20,
        )
        self._sb_thumb = ui_layer(
            Button(parent=self.ui_root, model="quad", text=" ", position=(sb_cx, self._SB_TOP - 0.05), scale=(self._SB_W, 0.10),
                   color=rgba(TRIM_BRONZE), highlight_color=rgba(TRIM_GOLD), pressed_color=rgba(TRIM_GOLD),
                   on_click=self._begin_thumb_drag),
            22,
        )
        self._sb_arrows: list[Button] = []
        for ay, label, step in ((self._SB_TOP + 0.026, "^", -1), (self._SB_BOT - 0.026, "v", 1)):
            ab = ui_layer(
                Button(parent=self.ui_root, model="quad", text=label, position=(sb_cx, ay), scale=(self._SB_W, 0.024),
                       color=rgba(PARCHMENT_DEEP), highlight_color=rgba(CHIP_HOVER), pressed_color=rgba(TRIM_GOLD),
                       on_click=lambda st=step: self.scroll(st)),
                20,
            )
            if ab.text_entity is not None:
                ab.text_entity.use_tags = False
                ab.text_entity.scale *= 0.7
                ab.text_entity.color = rgb(INK)
                ui_layer(ab.text_entity, 32)
            self._sb_arrows.append(ab)

        # Right page: specimen info under the plate
        ix = qx0 + 0.005
        self.card_title = ui_layer(Text(parent=self.ui_root, text="", position=(ix, py0 - 0.022), scale=1.3, color=rgb(INK), use_tags=False), 30)
        self.card_meta = ui_layer(Text(parent=self.ui_root, text="", position=(ix, py0 - 0.082), scale=0.74, color=rgb(INK), use_tags=False), 30)
        self.card_lore = ui_layer(Text(parent=self.ui_root, text="", position=(ix, -0.318), scale=0.74, color=rgb(TRIM_BRONZE), use_tags=False), 30)

        # Ribbon bookmarks on the right edge: one per tab, colour-coded by group, each carrying its progress count
        self._tab_buttons: dict[str, Button] = {}
        self._tab_outline: dict[str, Entity] = {}
        ry = self._RIB_Y0
        for _caption, tabs in self._TAB_GROUPS:
            rgb_ = self._GROUP_RGB[_caption]
            for tab_key, num, short_lbl in tabs:
                rb = ui_layer(
                    Button(
                        parent=self.ui_root,
                        text=" ",
                        position=(self._RIB_X, ry),
                        scale=(self._RIB_W, self._RIB_H),
                        color=rgba(rgb_),
                        highlight_color=rgba(tuple(min(255, c + 34) for c in rgb_)),
                        pressed_color=rgba(TRIM_GOLD),
                        on_click=lambda k=tab_key: self.set_tab(k),
                    ),
                    20,
                )
                rb.tab_label = f"{num} {short_lbl}"
                if rb.text_entity is not None:
                    rb.text_entity.use_tags = False
                    rb.text_entity.scale *= 0.80
                    ui_layer(rb.text_entity, 32)
                    rb.text_ws = Vec3(*rb.text_entity.world_scale)
                self._tab_buttons[tab_key] = rb
                self._tab_outline[tab_key] = ui_layer(
                    Entity(parent=self.ui_root, model="quad", position=(self._RIB_X, ry), scale=(self._RIB_W + 0.012, self._RIB_H + 0.010), color=rgba(TRIM_GOLD), enabled=False),
                    19,
                )
                ry -= self._RIB_STEP
            ry -= self._RIB_GROUP_GAP

        # Bottom hotkey footer
        ui_layer(Entity(parent=self.ui_root, model="quad", position=(0, -0.468), scale=(2.0, 0.064), color=color.rgba32(14, 18, 28, 240)), 10)
        ui_layer(
            Text(
                parent=self.ui_root,
                text="[1-7] Tabs  |  [W/S] Row  |  [A/D] Prev/Next  |  [Click] Inspect  |  [Left/Right/Q/E or RMB] Spin 3D  |  [Tab] Shiny/Masterwork/Quintessence  |  [C / Esc] Close",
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

    # ------------------------------------------------------------------ entry helpers (shared by every tab)
    def _discovered(self, e) -> bool:
        if isinstance(e, PetSpec):
            return e.pet_id in self.profile.pets_discovered
        return self.profile.get_record(e.id).discovered

    def _has_variant(self, e) -> bool:
        return False if isinstance(e, PetSpec) else self.profile.get_record(e.id).has_shiny

    def _group_of(self, e) -> str:
        """Heading a specimen is filed under: biome for gathered/cooked entries, family/kind for brews and forgings."""
        if isinstance(e, PetSpec):
            return "Familiars"
        if isinstance(e, PotionSpec):
            return e.family.title()
        if isinstance(e, ForgeRecipe):
            return e.kind.title()
        return BIOME_DISPLAY_NAMES.get(e.biome, e.biome.title())

    @staticmethod
    def _swatch_rgb(e) -> tuple[int, int, int]:
        for attr in ("body_rgb", "base_rgb", "petal_rgb", "broth_rgb", "color_rgb", "primary_rgb"):
            v = getattr(e, attr, None)
            if v is not None:
                return tuple(v)
        return (140, 120, 90)

    @staticmethod
    def _bar_rgb(e) -> tuple[int, int, int]:
        if isinstance(e, PetSpec):
            return tuple(e.accent_rgb)
        return tuple(RARITY_RGB[e.rarity])

    @staticmethod
    def _short_name(e) -> str:
        if isinstance(e, PetSpec):
            return e.nickname
        return e.name

    @staticmethod
    def _fit(text: str, n: int) -> str:
        return text if len(text) <= n else text[: n - 1].rstrip() + "."

    def _tab_progress(self, tab_key: str) -> tuple[int, int]:
        cat = self._CATALOG_BY_PROFESSION[tab_key]
        return sum(1 for e in cat if self._discovered(e)), len(cat)

    # ------------------------------------------------------------------ filters & layout
    def _build_layout(self) -> None:
        """Group the active tab's entries (respecting the filter chips) into heading rows and tile rows of `_COLS`."""
        cat = self._active_catalog
        groups: dict[str, list[int]] = {}
        self._zones = []
        for i, e in enumerate(cat):
            g = self._group_of(e)
            if g not in self._zones:
                self._zones.append(g)
            if self._filter == "missing" and self._discovered(e):
                continue
            if self._filter == "variants" and not self._has_variant(e):
                continue
            if self._zone is not None and g != self._zone:
                continue
            groups.setdefault(g, []).append(i)
        self._layout: list[tuple[str, object]] = []
        self._display: list[int] = []
        for g, idxs in groups.items():
            self._layout.append(("h", g))
            for k in range(0, len(idxs), self._COLS):
                self._layout.append(("t", idxs[k : k + self._COLS]))
            self._display.extend(idxs)

    def _sanitize_selection(self) -> None:
        self._build_layout()
        if self._display and self.selected_idx not in self._display:
            self.selected_idx = self._display[0]
            self._follow_selection = True

    def _on_chip(self, key: str) -> None:
        if key == "zone":
            order = [None, *self._zones]
            self._zone = order[(order.index(self._zone) + 1) % len(order)] if self._zone in order else None
        elif key == "all":
            self._filter, self._zone = "all", None
        else:
            self._filter = "all" if key == self._filter else key
        self._layout_scroll = 0
        self._follow_selection = True
        self.manual_yaw_deg = 0.0
        self.refresh()

    def _on_tile(self, slot: int) -> None:
        idx = self._tiles[slot]["idx"]
        if idx >= 0:
            self.select(idx)

    def _row_height(self, kind: str) -> float:
        return self._HDR_H if kind == "h" else self._TILE_H + self._TILE_GAP

    def _visible_rows(self, first: int) -> list[tuple[int, float]]:
        """(layout row index, y of row top) for every row that fits below `first` in the grid window."""
        out: list[tuple[int, float]] = []
        y = self._GRID_TOP
        for r in range(first, len(self._layout)):
            kind = self._layout[r][0]
            h = self._row_height(kind)
            need = h + (self._row_height("t") if kind == "h" else 0.0)  # never strand a heading without its tiles
            if y - need < self._GRID_BOTTOM - 1e-6:
                break
            out.append((r, y))
            y -= h
        return out

    def _selected_row(self) -> int:
        for r, (kind, payload) in enumerate(self._layout):
            if kind == "t" and self.selected_idx in payload:  # type: ignore[operator]
                return r
        return 0

    def _refresh_tiles(self) -> None:
        """Fill the left page: title, progress, chips, grouped specimen tiles."""
        cat = self._active_catalog
        disc, total = self._tab_progress(self.active_tab)
        var_n = sum(1 for e in cat if self._has_variant(e))
        var_name = self._VARIANT_NAME.get(self.active_tab, "")
        self.page_title.text = self._PAGE_TITLE.get(self.active_tab, self.active_tab.title())
        self.page_sub.text = f"{disc} of {total} logged" + (f"   -   {var_n} {var_name}" if var_name else "")

        # chips (left to right; the variant / zone chips are hidden when they would do nothing)
        x = self._GRID_X0
        show = {"all": True, "missing": True, "variants": bool(var_name), "zone": len(self._zones) > 1}
        for key, chip in self._chip_buttons.items():
            chip.enabled = show[key]
            if not show[key]:
                continue
            on = (self._filter == key) if key != "zone" else (self._zone is not None)
            if key == "all":
                on = self._filter == "all" and self._zone is None
            label = {
                "all": "All",
                "missing": "Missing",
                "variants": var_name.title() if var_name else "",
                "zone": f"{self._ZONE_WORD.get(self.active_tab, 'Zone')}: {self._fit(self._zone or 'All', 14)}",
            }[key]
            w = 0.028 + 0.0119 * len(label)  # chips hug their label (monospace button font)
            chip.scale_x = w
            chip.text_entity.world_scale = chip.text_ws  # a Button's text stretches with it unless re-pinned
            chip.x = x + w / 2.0
            x += w + 0.012
            chip.text = label
            chip.color = rgba(CHIP_ON if on else PARCHMENT_DEEP)
            chip.text_color = rgb(TRIM_GOLD if on else INK)

        # keep the selected tile's row inside the window (only after a selection change, so wheel / thumb scrolling sticks)
        if self._follow_selection:
            self._follow_selection = False
            sel_r = self._selected_row()
            if self._layout_scroll > sel_r:
                self._layout_scroll = sel_r
            while self._layout_scroll < sel_r and sel_r not in [r for r, _y in self._visible_rows(self._layout_scroll)]:
                self._layout_scroll += 1
            if self._layout_scroll > 0 and self._layout[self._layout_scroll][0] == "t" and self._layout[self._layout_scroll - 1][0] == "h":
                if self._layout_scroll == sel_r or sel_r in [r for r, _y in self._visible_rows(self._layout_scroll - 1)]:
                    self._layout_scroll -= 1  # show the heading above the first visible tile row when it fits
        self._layout_scroll = max(0, min(self._layout_scroll, self._max_scroll()))

        for t in self._tiles:
            t["btn"].enabled = False
            t["name"].enabled = False
            t["idx"] = -1
        for h in self._hdrs:
            h["text"].enabled = False
            h["rule"].enabled = False
        self.empty_text.text = "" if self._display else "No entries match this filter."

        slot = 0
        hslot = 0
        for r, y_top in self._visible_rows(self._layout_scroll):
            kind, payload = self._layout[r]
            if kind == "h":
                if hslot < len(self._hdrs):
                    h = self._hdrs[hslot]
                    hslot += 1
                    h["text"].enabled = True
                    h["text"].text = str(payload)
                    h["text"].position = (self._GRID_X0, y_top - 0.004)
                    h["rule"].enabled = True
                    h["rule"].position = (self._GRID_X0 + self._GRID_W / 2.0, y_top - 0.032)
                continue
            for c, idx in enumerate(payload):  # type: ignore[arg-type]
                if slot >= len(self._tiles):
                    break
                t = self._tiles[slot]
                slot += 1
                e = cat[idx]
                known = self._discovered(e)
                cx = self._GRID_X0 + self._TILE_W / 2.0 + c * (self._TILE_W + self._TILE_GAP)
                cy = y_top - self._TILE_H / 2.0
                btn = t["btn"]
                btn.enabled = True
                btn.position = (cx, cy)
                t["idx"] = idx
                sel = idx == self.selected_idx
                btn.color = rgba(TILE_FACE if known else TILE_UNKNOWN)
                t["outline"].enabled = sel
                t["swatch"].texture = self._icon_texture(e, known)
                t["bar"].color = rgba(self._bar_rgb(e) if known else (150, 130, 100))
                t["star"].enabled = known and self._has_variant(e)
                nm = t["name"]
                nm.enabled = True
                nm.position = (cx, cy - self._TILE_H * 0.30)
                nm.text = self._fit(self._short_name(e), 12) if known else "???"
                nm.color = rgb(INK if known else (140, 120, 90))
        self._refresh_scrollbar()

    # ------------------------------------------------------------------ 2D specimen icons
    def _icon_texture(self, e, known: bool) -> Texture:
        """Cached sprite of the specimen (a dark cut-out until discovered), rendered from its own 3D builder."""
        key = (self.active_tab, e.pet_id if isinstance(e, PetSpec) else e.id, known)
        tex = self._icon_cache.get(key)
        if tex is None:
            holder = Entity(enabled=False)
            try:
                self._build_icon_source(e, holder)
                img = render_icon(collect_boxes(holder), silhouette=not known)
            finally:
                destroy(holder)
            tex = Texture(img)
            self._icon_cache[key] = tex
        return tex

    def _build_icon_source(self, e, holder: Entity) -> None:
        if isinstance(e, PetSpec):
            build_pet_rig(e, holder, scale=1.0, batch=False)
        elif self.active_tab == "fishing":
            create_fish_entity(e, parent=holder, scale=1.0, is_shiny=False, silhouette=False)
        else:
            builder = {
                "mining": create_mineral_entity,
                "cooking": create_dish_entity,
                "alchemy": create_potion_entity,
                "forging": create_forge_entity,
                "herbalism": create_herb_entity,
            }.get(self.active_tab, create_herb_entity)
            builder(e, parent=holder, scale=1.0, is_shiny=False, silhouette=False)

    # ------------------------------------------------------------------ scrolling
    def _row_offsets(self) -> list[float]:
        offs = [0.0]
        for kind, _p in self._layout:
            offs.append(offs[-1] + self._row_height(kind))
        return offs

    def _max_scroll(self) -> int:
        """Largest first-row index worth scrolling to: from there on every remaining row fits in the window."""
        window = self._GRID_TOP - self._GRID_BOTTOM
        n = len(self._layout)
        s_idx = n
        h = 0.0
        while s_idx > 0:
            nh = h + self._row_height(self._layout[s_idx - 1][0])
            if nh > window + 1e-6:
                break
            h = nh
            s_idx -= 1
        return max(0, s_idx) if n else 0

    def scroll(self, rows: int) -> None:
        """Scroll the tile grid by `rows` layout rows (mouse wheel, arrows)."""
        new = max(0, min(self._max_scroll(), self._layout_scroll + rows))
        if new != self._layout_scroll:
            self._layout_scroll = new
            self._refresh_tiles()

    def _scroll_to_fraction(self, frac: float) -> None:
        offs = self._row_offsets()
        mx = self._max_scroll()
        target = max(0.0, min(1.0, frac)) * offs[mx]
        best = min(range(mx + 1), key=lambda i: abs(offs[i] - target))
        if best != self._layout_scroll:
            self._layout_scroll = best
            self._refresh_tiles()

    def _mouse_fraction(self) -> float:
        thumb_h = self._sb_thumb.scale_y
        track = (self._SB_TOP - self._SB_BOT) - thumb_h
        return 0.0 if track <= 1e-6 else (self._SB_TOP - thumb_h / 2.0 - float(mouse.y)) / track

    def _on_track_click(self) -> None:
        self._scroll_to_fraction(self._mouse_fraction())

    def _begin_thumb_drag(self) -> None:
        self._sb_drag = True

    def _refresh_scrollbar(self) -> None:
        offs = self._row_offsets()
        mx = self._max_scroll()
        window = self._GRID_TOP - self._GRID_BOTTOM
        total = offs[-1] if offs else 0.0
        track = self._SB_TOP - self._SB_BOT
        scrollable = mx > 0 and total > window
        self._sb_thumb.enabled = scrollable
        if not scrollable:
            return
        thumb_h = max(0.05, min(track, track * window / total))
        frac = offs[self._layout_scroll] / offs[mx] if offs[mx] > 0 else 0.0
        self._sb_thumb.scale_y = thumb_h
        self._sb_thumb.y = self._SB_TOP - thumb_h / 2.0 - frac * (track - thumb_h)

    def _refresh_tabs(self) -> None:
        for k, rb in self._tab_buttons.items():
            d, n = self._tab_progress(k)
            rb.text = f"{rb.tab_label}\n{d}/{n}"
            active = k == self.active_tab
            rb.scale_x = self._RIB_W + (0.016 if active else 0.0)
            rb.text_entity.world_scale = rb.text_ws
            rb.x = self._RIB_X - (0.008 if active else 0.0)
            rb.text_color = rgb((255, 244, 200) if active else (24, 18, 12))
            ol = self._tab_outline[k]
            ol.enabled = active
            ol.scale_x = rb.scale_x + 0.012
            ol.x = rb.x

    _VARIANT_NAME = {
        "fishing": "shinies",
        "mining": "pristine",
        "herbalism": "shinies",
        "cooking": "masterworks",
        "alchemy": "quintessences",
        "forging": "masterworks",
    }
    _PAGE_TITLE = {
        "fishing": "Fishing",
        "mining": "Mining",
        "herbalism": "Herbalism",
        "cooking": "Cooking",
        "alchemy": "Alchemy",
        "forging": "Forging",
        "pets": "Menagerie",
    }
    _ZONE_WORD = {"alchemy": "Family", "forging": "Type"}

    def _style_card(self) -> None:
        """Re-flow the info card for the narrow right page: one fact per line, wrapped lore, ink-on-parchment colours."""
        meta = [p.strip() for p in self.card_meta.text.split("|") if p.strip()]
        self.card_meta.text = "\n".join(textwrap.fill(p, self._CARD_WRAP, subsequent_indent="  ") for p in meta)
        self.card_lore.text = textwrap.fill(self.card_lore.text, self._CARD_WRAP + 4)
        n_chars = len(self.card_title.text)
        self.card_title.scale = 1.3 if n_chars <= 22 else max(0.8, 1.3 * 22.0 / n_chars)  # long names shrink to fit the page
        c = self.card_title.color
        dark = (int(c.r * 255 * 0.55), int(c.g * 255 * 0.55), int(c.b * 255 * 0.55))
        self.card_title.color = rgb(dark if self._discovered(self.selected_entry) else INK)
        self.card_meta.color = rgb(INK)
        self.card_lore.color = rgb(TRIM_BRONZE)

    # ------------------------------------------------------------------ navigation
    def set_tab(self, tab_key: str) -> None:
        if tab_key not in self._CATALOG_BY_PROFESSION:
            return
        if self.active_tab != tab_key:
            self.active_tab = tab_key
            self.selected_idx = 0
            self._layout_scroll = 0
            self._filter = "all"
            self._zone = None
            self._follow_selection = True
            self.manual_yaw_deg = 0.0
        self.refresh()

    def open_book(self, tab: str | None = None) -> None:
        self._ensure_built()
        if tab is not None and tab in self._CATALOG_BY_PROFESSION:
            self.active_tab = tab
            self.selected_idx = 0
            self._layout_scroll = 0
            self._filter = "all"
            self._zone = None
        self._follow_selection = True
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
        self._follow_selection = True
        self.manual_yaw_deg = 0.0
        self.refresh()

    def move_selection(self, delta: int) -> None:
        """Move the selection `delta` tile rows up/down (same column where possible), skipping group headings."""
        self._build_layout()
        rows = [(r, p) for r, (k, p) in enumerate(self._layout) if k == "t"]
        cur = next((i for i, (_r, p) in enumerate(rows) if self.selected_idx in p), None)  # type: ignore[operator]
        if cur is None:
            return
        col = rows[cur][1].index(self.selected_idx)  # type: ignore[union-attr]
        nxt = max(0, min(len(rows) - 1, cur + delta))
        payload = rows[nxt][1]
        self.select(payload[min(col, len(payload) - 1)])  # type: ignore[index]

    def step_selection(self, delta: int) -> None:
        """Move to the previous/next visible specimen in reading order."""
        self._build_layout()
        if not self._display:
            return
        pos = self._display.index(self.selected_idx) if self.selected_idx in self._display else 0
        self.select(self._display[max(0, min(len(self._display) - 1, pos + delta))])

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
            # Rigs face +Z but the studio camera looks along +Z: turn the pet around (slight 3/4 angle) to face the viewer.
            rig.root.rotation_y = 160.0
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
        if not self._built:
            return
        self._refresh_tabs()
        self._sanitize_selection()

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

        self._refresh_tiles()

        entry = self.selected_entry
        rec = self.profile.get_record(entry.id)
        r_rgb = RARITY_RGB[entry.rarity]
        self.card_title.color = color.rgb32(*r_rgb)

        if self.active_tab == "fishing":
            assert isinstance(entry, FishSpecies)
            pref_s = " / ".join(entry.preferred_phases) if entry.preferred_phases else "ANY TIME"
            if rec.discovered:
                shown_name = f"Shiny {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = f"{shown_name}"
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
                shown_name = f"Pristine {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = shown_name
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
                shown_hp = entry.masterwork_hp if (rec.has_shiny and self.show_shiny_variant) else entry.heal_hp
                recipe = " + ".join(f"{q}x {ingredient_name(sid)}" for sid, q in entry.ingredients)
                shown_name = f"Masterwork {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = shown_name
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
                shown = entry.display_name(1, rec.has_shiny and self.show_shiny_variant)
                self.card_title.text = f"{shown}"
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
            if entry.requires_catalyst:
                dep_str += f" + 1x {catalyst_label(entry.requires_catalyst)}"
            if rec.discovered:
                shown_name = f"Masterwork {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = f"{shown_name}"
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
                shown_name = f"Shiny {entry.name}" if (rec.has_shiny and self.show_shiny_variant) else entry.name
                self.card_title.text = f"{shown_name}"
                self.card_meta.text = (
                    f"{RARITY_LABELS[entry.rarity]}  |  {BIOME_DISPLAY_NAMES[entry.biome]}  |  "
                    f"{entry.species}  |  GATHERED: {rec.count} (SHINY: {rec.shiny_count})  |  BEST: {rec.best_cm:.1f} g"
                )
                self.card_lore.text = f'"{entry.lore}"'
            else:
                self.card_title.text = "???  (Undiscovered Herb)"
                self.card_meta.text = f"{RARITY_LABELS[entry.rarity]}  |  HABITAT: {BIOME_DISPLAY_NAMES[entry.biome]}  |  {entry.species}"
                self.card_lore.text = "Forage wild plants [F] growing sporadically in this biome to log them in your Catch Book."

        self._style_card()
        self._rebuild_3d_specimen()

    def _refresh_pets(self) -> None:
        """Menagerie tab: header, rows and info card for the cosmetic familiars (no XP / shiny variants)."""
        cat = PET_SPECS
        known = self.profile.pets_discovered
        active = self.profile.active_pet
        self.header_text.text = (
            f"CATCH BOOK  |  MENAGERIE  |  FAMILIARS MET: {sum(1 for s in cat if s.pet_id in known)}/{len(cat)}  "
            f"|  FOLLOWING YOU: {next((s.nickname for s in cat if s.pet_id == active), 'none')}"
        )
        self._refresh_tiles()
        sp = cat[self.selected_idx % len(cat)]
        seen = sp.pet_id in known
        self.card_title.color = color.rgb32(*(sp.primary_rgb if seen else (166, 180, 204)))
        move = "Always on the ground" if sp.locomotion == "ground" else "Floats at shoulder height"
        if seen:
            nick = sp.nickname
            self.card_title.text = nick + ("  [FOLLOWING]" if sp.pet_id == active else "")
            self.card_meta.text = f"Cosmetic familiar  |  {move}  |  Never fights, never buffed  |  Charm: {sp.name}"
            self.card_lore.text = f'"{sp.description}"'
        else:
            self.card_title.text = "???  (Undiscovered Familiar)"
            if sp.drop_only:
                self.card_meta.text = "Cosmetic familiar  |  Very rare: a lucky kill or the Auction House"
                self.card_lore.text = "No merchant stocks this one. Should its charm come your way, double-click it to log it here."
            else:
                self.card_meta.text = "Cosmetic familiar  |  Sold at trinket vendors"
                self.card_lore.text = "Buy a familiar charm, then double-click it in your pack to call it out and log it here."
        self._style_card()
        self._rebuild_3d_specimen()

    def update(self, dt: float, time_s: float) -> None:
        if not self.is_open:
            return

        camera.fov = 52
        if self._sb_drag:
            if mouse.left:
                self._scroll_to_fraction(self._mouse_fraction())
            else:
                self._sb_drag = False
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
            if isinstance(entry, (DishSpec, PotionSpec, ForgeRecipe)):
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
                if isinstance(entry, (DishSpec, PotionSpec, ForgeRecipe)):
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
