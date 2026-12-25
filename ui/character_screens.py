"""Character-management pages hosted by `InventoryUI` (Equipment, Character Stats, Quest Log) plus the left tab strip.

All coordinates are local to the `InventoryUI.root` panel (0.56 wide x 0.76 tall, centred on 0,0).
Every page exposes `root` (an Entity toggled by `InventoryUI`), `refresh(...)` and `update(mx, my)`.
"""
from __future__ import annotations

import math
import textwrap
from typing import Callable

from ursina import Entity, color, mouse

from assets.items import get_item
from core.currency import format_copper
from core.inventory import equip_slot_key, is_two_handed_item
from core.story_quests import turn_in_verb
from ui.status_icons import icon_texture, resolve_icon_art, tile_colors
from ui.theme import ThemedText as Text
from ui.theme import wrap_to_width


def _layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def _quad(parent: Entity, pos: tuple[float, float], scale: tuple[float, float], rgba: tuple, order: int, **kw) -> Entity:
    return _layer(Entity(parent=parent, model="quad", position=pos, scale=scale, color=color.rgba32(*rgba), **kw), order)


def _txt(parent: Entity, text: str, pos: tuple[float, float], scale: float, rgb: tuple, order: int, origin=(-0.5, 0.0)) -> Text:
    return _layer(
        Text(parent=parent, text=text, origin=origin, position=pos, scale=scale, color=color.rgb32(*rgb), use_tags=False),
        order,
    )


# ---------------------------------------------------------------------------------------------
# Left-side vertical cartoony tab buttons
# ---------------------------------------------------------------------------------------------
CHRONICLE_KEY = "chronicle"
TAB_DEFS: tuple[tuple[str, str, tuple[int, int, int]], ...] = (
    ("inventory", "Inventory", (112, 98, 86)),
    ("equipment", "Equipment", (88, 98, 112)),
    ("stats", "Character", (92, 106, 94)),
    ("quests", "Quest Log", (106, 92, 112)),
    # Action button, not a page: opens the Chronicle of World History (see `InventoryUI.on_open_chronicle`)
    (CHRONICLE_KEY, "World Chronicle", (78, 104, 134)),
)


def _shade(rgb: tuple[int, int, int], f: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * f))) for c in rgb)  # type: ignore[return-value]


_INK = (30, 24, 28, 255)
_CREAM = (244, 234, 208, 255)
_GOLD = (232, 192, 92, 255)
_TAN = (196, 160, 116, 255)


def _shape(root: Entity, model: str, pos: tuple[float, float], size: tuple[float, float], rgba: tuple, order: int, rot: float = 0.0) -> Entity:
    return _layer(
        Entity(parent=root, model=model, position=pos, scale=size, rotation_z=rot, color=color.rgba32(*rgba)), order
    )


def _inked(root: Entity, model: str, pos: tuple[float, float], size: tuple[float, float], rgba: tuple, order: int, rot: float = 0.0, ink: float = 0.004) -> None:
    """Shape with a chunky dark cartoon outline."""
    _shape(root, model, pos, (size[0] + ink * 2, size[1] + ink * 2), _INK, order, rot)
    _shape(root, model, pos, size, rgba, order + 1, rot)


def _build_tab_icon(root: Entity, kind: str) -> None:
    """Chunky cartoon pictograms: leather backpack, sword-behind-shield, smiling hero, spell book."""
    o = 56
    leather = (160, 104, 62, 255)
    leather_dk = (120, 74, 42, 255)
    steel = (214, 222, 232, 255)
    if kind == "inventory":  # leather satchel: carry-strap loop, wide body, rounded flap, gold clasp
        _inked(root, "quad", (-0.011, 0.017), (0.005, 0.014), leather_dk, o, ink=0.0025)   # strap loop (left)
        _inked(root, "quad", (0.011, 0.017), (0.005, 0.014), leather_dk, o, ink=0.0025)    # strap loop (right)
        _inked(root, "quad", (0.0, 0.0235), (0.027, 0.005), leather_dk, o, ink=0.0025)     # strap loop (top)
        _inked(root, "quad", (0.0, -0.007), (0.046, 0.026), leather, o + 3)                # body
        _inked(root, "quad", (0.0, 0.004), (0.046, 0.012), leather_dk, o + 5)              # flap (upper)
        _inked(root, "circle", (0.0, -0.002), (0.046, 0.022), leather_dk, o + 5)           # flap (rounded lower edge)
        _shape(root, "quad", (0.0, 0.004), (0.042, 0.012), leather_dk, o + 8)              # hide flap seams
        _shape(root, "quad", (-0.014, -0.002), (0.0035, 0.0035), _TAN, o + 9)              # stitches
        _shape(root, "quad", (0.014, -0.002), (0.0035, 0.0035), _TAN, o + 9)
        _inked(root, "quad", (0.0, -0.010), (0.009, 0.011), _GOLD, o + 10, ink=0.002)      # clasp
        _shape(root, "quad", (0.0, -0.0105), (0.0025, 0.004), _INK, o + 12)                # keyhole
    elif kind == "equipment":  # sword angled behind a shield; hilt stays inside the button
        # Diagonal sword: pommel top-left, blade running down-right behind the shield (built from squares, no rotation)
        _inked(root, "circle", (-0.0205, 0.0205), (0.008, 0.008), _GOLD, o, ink=0.0025)     # pommel
        _inked(root, "quad", (-0.0165, 0.0165), (0.006, 0.006), leather_dk, o + 1, ink=0.0025)  # grip
        _inked(root, "quad", (-0.0125, 0.0125), (0.006, 0.006), leather_dk, o + 1, ink=0.0025)
        for gx, gy in ((-0.013, 0.003), (-0.0105, 0.0055), (-0.008, 0.008), (-0.0055, 0.0105), (-0.003, 0.013)):
            _inked(root, "quad", (gx, gy), (0.0055, 0.0055), _GOLD, o + 2, ink=0.0022)      # crossguard (perpendicular bar)
        for bx, by in ((-0.0045, 0.0045), (-0.0015, 0.0015), (0.0015, -0.0015), (0.0045, -0.0045), (0.0075, -0.0075)):
            _inked(root, "quad", (bx, by), (0.0058, 0.0058), steel, o + 1, ink=0.002)       # blade
        _inked(root, "quad", (0.007, -0.0105), (0.024, 0.016), _CREAM, o + 6)               # shield top
        _inked(root, "circle", (0.007, -0.0155), (0.024, 0.020), _CREAM, o + 6)             # shield rounded bottom
        _shape(root, "quad", (0.007, -0.0125), (0.021, 0.014), _CREAM, o + 9)               # hide seam
        _shape(root, "quad", (0.007, -0.0125), (0.0035, 0.018), _GOLD, o + 10)              # shield cross
        _shape(root, "quad", (0.007, -0.0085), (0.014, 0.0035), _GOLD, o + 10)
    elif kind == "stats":  # gold head-and-shoulders silhouette beside three rising stat bars
        # Multi-color hero (blue tunic, skin-tone head) beside red/green/blue stat bars. Every dark outline is
        # drawn first, then all fills, so the figure and bars share one clean merged silhouette.
        px = -0.011
        skin, tunic = (244, 200, 156, 255), (70, 120, 200, 255)
        parts = (
            ("circle", (px, -0.012), (0.026, 0.022), tunic),                     # shoulders
            ("quad", (px, -0.0175), (0.026, 0.011), tunic),                      # flat base
            ("circle", (px, 0.008), (0.016, 0.016), skin),                       # head
            ("quad", (0.0075, -0.0155), (0.0052, 0.012), (224, 84, 76, 255)),    # bars (rising)
            ("quad", (0.0153, -0.0125), (0.0052, 0.018), (104, 196, 104, 255)),
            ("quad", (0.0231, -0.0085), (0.0052, 0.026), (96, 168, 236, 255)),
        )
        for model, pos, size, _rgba in parts:
            _shape(root, model, pos, (size[0] + 0.0048, size[1] + 0.0048), _INK, o)
        for i, (model, pos, size, rgba) in enumerate(parts):
            _shape(root, model, pos, size, rgba, o + 2 + i)
    elif kind == CHRONICLE_KEY:  # blue globe (green continents, meridians) with two level green/red stock-ticker lines
        gx, gy = -0.004, 0.005
        _inked(root, "circle", (gx, gy), (0.034, 0.034), (70, 140, 218, 255), o, ink=0.0035)       # ocean
        _shape(root, "circle", (gx - 0.006, gy + 0.007), (0.012, 0.010), (96, 184, 104, 255), o + 3)  # continents
        _shape(root, "circle", (gx + 0.004, gy - 0.002), (0.008, 0.012), (96, 184, 104, 255), o + 3)
        _shape(root, "quad", (gx, gy), (0.034, 0.0022), (190, 220, 250, 255), o + 4)               # equator
        _shape(root, "quad", (gx, gy), (0.0022, 0.034), (190, 220, 250, 255), o + 4)               # prime meridian
        # Stock ticks: two level price lines (green above red) running left-to-right across the globe
        def _poly(pts: list[tuple[float, float]], rgba: tuple, order: int, width: float, ink: bool) -> None:
            # Unrotated squares stepped along each segment (rotated stretched quads rendered as steep spikes)
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 0.0016))
                for i in range(n + 1):
                    t = i / n
                    _shape(root, "quad", (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t), (width, width), rgba, order)

        # Gentle, flat tickers (few vertices, small swings) that stay level instead of bending with the globe:
        # green trending up through the middle, red trending down below it.
        green = [(-0.015, -0.001), (-0.008, 0.002), (-0.002, 0.000), (0.005, 0.005), (0.010, 0.004), (0.015, 0.011)]
        red = [(-0.013, -0.008), (-0.006, -0.005), (0.001, -0.009), (0.007, -0.007), (0.013, -0.012)]
        _poly(green, _INK, o + 6, 0.0052, True)
        _poly(red, _INK, o + 6, 0.0052, True)
        _poly(green, (110, 224, 120, 255), o + 8, 0.0030, False)
        _poly(red, (240, 96, 92, 255), o + 9, 0.0030, False)
    else:  # quests: closed book with spine, page edge, gold clasp and bookmark ribbon
        _inked(root, "quad", (0.0, 0.0), (0.034, 0.040), (132, 72, 64, 255), o)             # cover
        _shape(root, "quad", (-0.0135, 0.0), (0.007, 0.040), (96, 50, 46, 255), o + 3)      # spine
        _shape(root, "quad", (0.0, -0.0215), (0.034, 0.003), _CREAM, o + 3)                 # page edge at bottom
        _inked(root, "quad", (0.003, 0.004), (0.018, 0.020), (170, 100, 88, 255), o + 4, ink=0.002)  # cover plate
        _shape(root, "quad", (0.003, 0.010), (0.004, 0.009), _GOLD, o + 7)                  # "!" bar on cover
        _shape(root, "circle", (0.003, -0.002), (0.004, 0.004), _GOLD, o + 7)               # "!" dot
        _shape(root, "quad", (0.010, -0.021), (0.006, 0.009), (210, 70, 70, 255), o + 2)    # bookmark ribbon


class CharacterTabStrip:
    """Horizontal row of chunky cartoon buttons docked beneath the panel."""

    BTN: float = 0.064
    STEP: float = 0.080
    HEIGHT: float = 0.100  # vertical footprint below the panel (for hit-testing / clamping)

    def __init__(self, parent: Entity, panel_w: float, panel_h: float) -> None:
        self.root = Entity(parent=parent)
        self.active: str = "inventory"
        n = len(TAB_DEFS)
        self._x0 = -(n - 1) * self.STEP * 0.5
        self._y = -panel_h * 0.5 - 0.050
        self._btns: dict[str, dict] = {}
        self._hover: str | None = None
        for i, (key, label, rgb) in enumerate(TAB_DEFS):
            bx = self._x0 + i * self.STEP
            b_root = Entity(parent=self.root, position=(bx, self._y))
            shadow = _quad(b_root, (0.004, -0.005), (self.BTN + 0.004, self.BTN + 0.004), (0, 0, 0, 120), 50)
            outline = _quad(b_root, (0.0, 0.0), (self.BTN + 0.006, self.BTN + 0.006), (40, 26, 20, 255), 51)
            fill = _quad(b_root, (0.0, 0.0), (self.BTN - 0.004, self.BTN - 0.004), (*rgb, 255), 52)
            hi = _quad(b_root, (0.0, self.BTN * 0.30), (self.BTN - 0.012, self.BTN * 0.22), (*_shade(rgb, 1.18), 255), 53)
            lo = _quad(b_root, (0.0, -self.BTN * 0.40), (self.BTN - 0.012, self.BTN * 0.10), (*_shade(rgb, 0.80), 255), 53)
            icon_root = Entity(parent=b_root)
            _build_tab_icon(icon_root, key)
            self._btns[key] = {
                "root": b_root, "outline": outline, "fill": fill, "hi": hi, "lo": lo,
                "shadow": shadow, "rgb": rgb, "label": label, "x": bx,
            }
        self._tip_root = Entity(parent=self.root, enabled=False)
        self._tip_bg = _quad(self._tip_root, (0.0, 0.0), (0.16, 0.034), (52, 36, 24, 245), 70)
        self._tip_txt = _txt(self._tip_root, "", (0.0, 0.0), 0.62, (255, 232, 160), 71, origin=(0, 0))
        self._apply_styles()

    # -- state ------------------------------------------------------------------------------
    def set_active(self, key: str) -> None:
        self.active = key
        self._apply_styles()

    def set_visible(self, visible: bool) -> None:
        self.root.enabled = bool(visible)

    @property
    def visible(self) -> bool:
        return bool(self.root.enabled)

    def _apply_styles(self) -> None:
        for key, b in self._btns.items():
            is_act = key == self.active
            is_hov = key == self._hover
            b["outline"].color = color.rgba32(255, 214, 76, 255) if is_act else (
                color.rgba32(255, 255, 255, 255) if is_hov else color.rgba32(40, 26, 20, 255)
            )
            f = 1.12 if (is_hov and not is_act) else 1.0
            b["fill"].color = color.rgba32(*_shade(b["rgb"], f), 255)
            # Active tab "pops up" toward the panel.
            b["root"].y = self._y + (0.014 if is_act else 0.0)

    # -- hit-testing (coordinates relative to InventoryUI.root) -------------------------------
    def tab_at(self, mx: float, my: float) -> str | None:
        if not self.visible:
            return None
        half = self.BTN * 0.5 + 0.006
        for key, b in self._btns.items():
            if abs(mx - b["x"]) <= half and abs(my - self._y) <= half + 0.014:
                return key
        return None

    def contains(self, mx: float, my: float) -> bool:
        if not self.visible:
            return False
        n = len(self._btns)
        left = self._x0 - self.BTN * 0.5 - 0.01
        right = self._x0 + (n - 1) * self.STEP + self.BTN * 0.5 + 0.01
        return left <= mx <= right and abs(my - self._y) <= self.HEIGHT * 0.5

    def update(self, mx: float, my: float) -> None:
        hov = self.tab_at(mx, my)
        if hov != self._hover:
            self._hover = hov
            self._apply_styles()
        if hov is None:
            self._tip_root.enabled = False
            return
        b = self._btns[hov]
        self._tip_txt.text = b["label"]
        w = max(0.12, len(b["label"]) * 0.0135 + 0.04)
        self._tip_bg.scale = (w, 0.034)
        self._tip_root.position = (b["x"], self._y - self.BTN * 0.5 - 0.030)
        self._tip_root.enabled = True


# ---------------------------------------------------------------------------------------------
# Equipment page (paper-doll tiled slots)
# ---------------------------------------------------------------------------------------------
# key, equip_slot_key, placeholder label, centre
EQUIP_SLOTS: tuple[tuple[str, str, str, tuple[float, float]], ...] = (
    ("head", "armor:head", "HEAD", (0.0, 0.205)),
    ("weapon", "weapon", "MAIN", (-0.125, 0.085)),
    ("chest", "armor:chest", "BODY", (0.0, 0.085)),
    ("offhand", "offhand", "OFF", (0.125, 0.085)),
    ("legs", "armor:legs", "LEGS", (0.0, -0.035)),
    ("hands", "armor:hands", "HANDS", (0.125, -0.035)),
    ("feet", "armor:feet", "FEET", (0.0, -0.155)),
    ("necklace", "trinket:necklace", "NECK", (-0.190, 0.205)),
    ("charm", "trinket:charm", "CHARM", (0.190, 0.205)),
)


class EquipmentPage:
    SLOT_SZ: float = 0.092

    def __init__(self, parent: Entity) -> None:
        self.root = Entity(parent=parent, enabled=False)
        self.hovered_key: str | None = None
        self._items: dict[str, object | None] = {k: None for k, *_ in EQUIP_SLOTS}
        self._two_hand_blocked: bool = False
        self._slots: dict[str, dict] = {}

        line = (58, 40, 27, 255)
        w = 0.010
        # Body-shaped connector lines (drawn first so tiles sit on top)
        _quad(self.root, (0.0, 0.025), (w, 0.36), line, 49)                # head -> chest -> legs -> feet spine
        _quad(self.root, (0.0625, -0.035), (0.125, w), line, 49)           # legs -> hands
        _quad(self.root, (0.0, 0.085), (0.25, w), line, 49)                # shoulders (main / chest / off)
        _quad(self.root, (0.0, 0.205), (0.38, w), line, 49)                # head row -> neck / charm trinkets

        s = self.SLOT_SZ
        for key, _ek, label, (cx, cy) in EQUIP_SLOTS:
            border = _quad(self.root, (cx, cy), (s + 0.010, s + 0.010), (42, 26, 16, 235), 51)
            bg = _quad(self.root, (cx, cy), (s, s), (74, 53, 36, 245), 52)
            lbl = _txt(self.root, label, (cx, cy), 0.54, (150, 128, 96), 53, origin=(0, 0))
            overlay = _quad(self.root, (cx, cy), (s, s), (30, 18, 10, 150), 60, enabled=False)
            tag = _txt(self.root, "2H", (cx, cy), 0.95, (255, 214, 96), 63, origin=(0, 0))
            tag.enabled = False
            self._slots[key] = {
                "center": (cx, cy), "border": border, "bg": bg, "label": lbl,
                "overlay": overlay, "tag": tag, "icon": None,
            }

        self._hint = _txt(
            self.root,
            "Double-click to unequip  |  Right-click charges",
            (0.0, -0.262), 0.54, (201, 182, 140), 56, origin=(0, 0),
        )
        self._two_hand_note = _txt(
            self.root,
            "Two-handed weapon: off-hand occupied",
            (0.0, -0.292), 0.54, (255, 214, 96), 56, origin=(0, 0),
        )
        self._two_hand_note.enabled = False

    # -- data -------------------------------------------------------------------------------
    @staticmethod
    def collect_equipped(inventory) -> dict[str, object | None]:
        """Map each EQUIP_SLOTS key to the equipped inventory item (or None)."""
        by_ek: dict[str, object] = {}
        for bag in inventory.bags:
            for it in bag.slots:
                if it is not None and getattr(it, "equipped", False):
                    ek = equip_slot_key(it)
                    if ek is not None and ek not in by_ek:
                        by_ek[ek] = it
        return {key: by_ek.get(ek) for key, ek, _l, _c in EQUIP_SLOTS}

    def refresh(self, inventory) -> None:
        from ui.inventory_ui import _build_item_icon

        self._items = self.collect_equipped(inventory)
        main = self._items.get("weapon")
        self._two_hand_blocked = (
            main is not None and self._items.get("offhand") is None and is_two_handed_item(main)
        )
        for key, slot in self._slots.items():
            if slot["icon"] is not None:
                from ursina import destroy

                destroy(slot["icon"])
                slot["icon"] = None
            item = self._items.get(key)
            show_item = item
            blocked = key == "offhand" and self._two_hand_blocked
            if blocked:
                show_item = main
            if show_item is not None:
                icon = _build_item_icon(self.root, show_item.icon_key, bin_base=58, item=show_item)
                icon.position = slot["center"]
                slot["icon"] = icon
            slot["label"].enabled = show_item is None
            slot["overlay"].enabled = blocked
            slot["tag"].enabled = blocked
        self._two_hand_note.enabled = self._two_hand_blocked
        self._hint.enabled = not self._two_hand_blocked
        self._apply_highlights()

    def item_for(self, key: str | None):
        return self._items.get(key) if key else None

    def hovered_item(self):
        return self.item_for(self.hovered_key)

    # -- interaction ------------------------------------------------------------------------
    def slot_at(self, mx: float, my: float) -> str | None:
        half = self.SLOT_SZ * 0.5 + 0.004
        for key, slot in self._slots.items():
            cx, cy = slot["center"]
            if abs(mx - cx) <= half and abs(my - cy) <= half:
                return key
        return None

    def update(self, mx: float, my: float) -> None:
        hov = self.slot_at(mx, my)
        if hov != self.hovered_key:
            self.hovered_key = hov
            self._apply_highlights()

    def _apply_highlights(self) -> None:
        from assets.items import ItemRarity, parse_item_rarity

        for key, slot in self._slots.items():
            item = self._items.get(key)
            blocked = key == "offhand" and self._two_hand_blocked
            hov = key == self.hovered_key
            if item is not None:
                rar = parse_item_rarity(getattr(item, "rarity", "common"))
                if rar > ItemRarity.COMMON:
                    slot["border"].color = color.rgba32(*rar.color_rgb, 255 if hov else 238)
                else:
                    slot["border"].color = color.rgba32(236, 200, 120, 245) if hov else color.rgba32(150, 108, 58, 240)
                slot["bg"].color = color.rgba32(98, 72, 48, 250) if hov else color.rgba32(74, 53, 36, 248)
            elif blocked:
                slot["border"].color = color.rgba32(214, 164, 70, 240)
                slot["bg"].color = color.rgba32(112, 84, 46, 250)
            else:
                slot["border"].color = color.rgba32(236, 200, 120, 230) if hov else color.rgba32(42, 26, 16, 215)
                slot["bg"].color = color.rgba32(98, 72, 48, 250) if hov else color.rgba32(64, 46, 31, 240)


# ---------------------------------------------------------------------------------------------
# Character stats + active effects page
# ---------------------------------------------------------------------------------------------
class StatsPage:
    ICON_SLOTS: int = 12
    ICONS_PER_ROW: int = 6
    _XP_BAR_W: float = 0.504
    _XP_BAR_H: float = 0.020
    _XP_BAR_Y: float = 0.256
    _PLUS_X: float = 0.228
    _PLUS_SZ: float = 0.032

    def __init__(self, parent: Entity) -> None:
        """Build the level and XP bar and the attribute rows with their spend buttons."""
        from core.stats import STAT_KEYS, STAT_LABELS

        self.root = Entity(parent=parent, enabled=False)
        self._stat_keys = STAT_KEYS
        self._stat_labels = STAT_LABELS
        gold = (246, 206, 108)

        # Level & Experience bar
        self._level_txt = _txt(self.root, "Level 1", (-0.250, 0.292), 0.78, gold, 56)
        self._xp_txt = _txt(self.root, "(0 / 500)", (0.250, 0.292), 0.60, (241, 228, 196), 56, origin=(0.5, 0.0))
        _quad(self.root, (0.0, self._XP_BAR_Y), (self._XP_BAR_W + 0.008, self._XP_BAR_H + 0.008), (150, 108, 58, 240), 51)
        _quad(self.root, (0.0, self._XP_BAR_Y), (self._XP_BAR_W, self._XP_BAR_H), (52, 36, 24, 245), 52)
        self._xp_bar_fill = _quad(
            self.root,
            (-self._XP_BAR_W * 0.5, self._XP_BAR_Y),
            (0.001, self._XP_BAR_H),
            (242, 188, 64, 255),
            53,
            enabled=False,
        )

        # Attributes + spendable red "+" buttons
        _txt(self.root, "ATTRIBUTES", (-0.250, 0.212), 0.64, gold, 56)
        self._unspent_txt = _txt(self.root, "", (0.250, 0.212), 0.56, (255, 118, 108), 56, origin=(0.5, 0.0))
        self._unspent_txt.enabled = False
        self._unspent_points: int = 0
        self._hovered_plus: str | None = None
        self._rows: dict[str, dict] = {}
        for i, skey in enumerate(STAT_KEYS):
            y = 0.168 - i * 0.050
            _quad(self.root, (0.0, y), (0.51, 0.042), (88, 64, 44, 240), 51)
            _txt(self.root, STAT_LABELS[skey], (-0.235, y), 0.62, (241, 228, 196), 56)
            val = _txt(self.root, "10", (-0.060, y), 0.82, (255, 240, 205), 56, origin=(0, 0))
            brk = _txt(self.root, "", (-0.020, y), 0.48, (201, 182, 140), 56)
            plus_root = Entity(parent=self.root, position=(self._PLUS_X, y), enabled=False)
            plus_border = _quad(plus_root, (0.0, 0.0), (self._PLUS_SZ + 0.005, self._PLUS_SZ + 0.005), (128, 24, 24, 255), 54)
            plus_fill = _quad(plus_root, (0.0, 0.0), (self._PLUS_SZ, self._PLUS_SZ), (216, 48, 44, 255), 55)
            _txt(plus_root, "+", (0.0, 0.0), 0.86, (255, 248, 246), 56, origin=(0, 0))
            self._rows[skey] = {
                "val": val,
                "brk": brk,
                "y": y,
                "plus_root": plus_root,
                "plus_border": plus_border,
                "plus_fill": plus_fill,
            }

        _txt(self.root, "COMBAT", (-0.250, -0.036), 0.64, gold, 56)
        self._derived_labels = ("Max HP", "Melee Dmg", "Ranged Dmg", "Spell Dmg", "Move Speed", "Attack Speed")
        self._derived: list[Text] = []
        for i, lbl in enumerate(self._derived_labels):
            col, row = i % 2, i // 2
            x = -0.235 + col * 0.26
            y = -0.072 - row * 0.038
            _txt(self.root, lbl, (x, y), 0.52, (201, 182, 140), 56)
            self._derived.append(_txt(self.root, "", (x + 0.135, y), 0.58, (255, 240, 205), 56))

        _txt(self.root, "ACTIVE EFFECTS", (-0.250, -0.188), 0.64, gold, 56)
        self._prof_summary_txt = _txt(
            self.root, "", (0.250, -0.188), 0.44, (201, 182, 140), 56, origin=(0.5, 0.0)
        )
        self._empty_txt = _txt(
            self.root, "No active buffs or debuffs", (0.0, -0.252), 0.56, (170, 150, 115), 56, origin=(0, 0)
        )

        self._icons: list[dict] = []
        self._effects: list[object | None] = [None] * self.ICON_SLOTS
        for i in range(self.ICON_SLOTS):
            r, c = i // self.ICONS_PER_ROW, i % self.ICONS_PER_ROW
            x = -0.195 + c * 0.078
            y = -0.244 - r * 0.082
            sr = Entity(parent=self.root, position=(x, y), enabled=False)
            border = _quad(sr, (0.0, 0.0), (0.056, 0.056), (46, 66, 118, 255), 52)
            bg = _quad(sr, (0.0, 0.0), (0.048, 0.048), (248, 250, 255, 255), 53)
            cv = _quad(sr, (0.0, 0.0), (0.012, 0.032), (42, 108, 224, 255), 54)
            ch = _quad(sr, (0.0, 0.0), (0.032, 0.012), (42, 108, 224, 255), 54)
            orb = _layer(Entity(parent=sr, model="circle", position=(0.0, 0.0), scale=(0.030, 0.030), color=color.rgba32(218, 62, 46, 255), enabled=False), 54)
            clock = Entity(parent=sr, enabled=False)
            blk = (18, 20, 26, 255)
            _quad(clock, (-0.005, 0.003), (0.014, 0.004), blk, 54, rotation_z=-30.0)
            _quad(clock, (0.007, 0.004), (0.019, 0.003), blk, 54, rotation_z=30.0)
            _quad(clock, (0.0, 0.0), (0.006, 0.006), blk, 55)
            art = _layer(Entity(parent=sr, model="quad", position=(0.0, 0.0), scale=(0.040, 0.040), enabled=False), 54)
            timer = _txt(sr, "", (0.0, -0.037), 0.45, (226, 238, 255), 56, origin=(0, 0))
            self._icons.append({"root": sr, "border": border, "bg": bg, "cv": cv, "ch": ch, "orb": orb, "clock": clock, "art": art, "timer": timer})

        self._tip_root = Entity(parent=self.root, enabled=False)
        self._tip_border = _quad(self._tip_root, (0.0, 0.0), (0.27, 0.100), (217, 164, 65, 240), 74)
        self._tip_bg = _quad(self._tip_root, (0.0, 0.0), (0.262, 0.092), (52, 36, 24, 250), 75)
        self._tip_title = _txt(self._tip_root, "", (-0.120, 0.028), 0.68, (246, 206, 108), 76)
        self._tip_sub = _txt(self._tip_root, "", (-0.120, 0.000), 0.54, (201, 182, 140), 76)
        self._tip_note = _txt(self._tip_root, "", (-0.120, -0.026), 0.50, (201, 182, 140), 76)
        self.effects = None  # PlayerEffectManager | None (assigned by owner)
        self._stats = None
        self._profile = None
        self._max_hp_override: int | None = None

    # -- data -------------------------------------------------------------------------------
    def refresh_progression(self, profile) -> None:
        """Update Level, XP progress bar, and spendable red '+' stat buttons from `PlayerProfile`."""
        from core.leveling import MAX_LEVEL, xp_needed_for_next_level

        self._profile = profile
        if profile is None:
            return
        lvl = max(1, min(MAX_LEVEL, int(getattr(profile, "level", 1))))
        cur_xp = max(0, int(getattr(profile, "xp", 0)))
        req_xp = xp_needed_for_next_level(lvl)
        pts = max(0, int(getattr(profile, "unspent_stat_points", 0)))
        self._unspent_points = pts

        self._level_txt.text = f"Level {lvl}"
        if lvl >= MAX_LEVEL or req_xp <= 0:
            self._xp_txt.text = "(MAX)"
            ratio = 1.0
            fill_rgba = (116, 232, 148, 255)
        else:
            self._xp_txt.text = f"({cur_xp} / {req_xp})"
            ratio = max(0.0, min(1.0, cur_xp / float(req_xp)))
            fill_rgba = (242, 188, 64, 255)

        fill_w = self._XP_BAR_W * ratio
        if fill_w > 0.001:
            self._xp_bar_fill.enabled = True
            self._xp_bar_fill.position = (-self._XP_BAR_W * 0.5 + fill_w * 0.5, self._XP_BAR_Y)
            self._xp_bar_fill.scale = (fill_w, self._XP_BAR_H)
            self._xp_bar_fill.color = color.rgba32(*fill_rgba)
        else:
            self._xp_bar_fill.enabled = False

        if pts > 0:
            self._unspent_txt.text = f"{pts} pt available" if pts == 1 else f"{pts} pts available"
            self._unspent_txt.enabled = True
        else:
            self._unspent_txt.enabled = False

        for row in self._rows.values():
            row["plus_root"].enabled = pts > 0
        self._apply_plus_hover()
        if hasattr(profile, "get_profession"):
            from assets.professions.core import PROFESSION_SPECS

            self._prof_summary_txt.text = " · ".join(
                f"{sp.short_tab} L{profile.get_profession(sp.id).level}" for sp in PROFESSION_SPECS
            )
            self._prof_summary_txt.enabled = True
        else:
            self._prof_summary_txt.enabled = False

    def refresh_merc(self, merc) -> None:
        """Show a mercenary: level/XP from `merc.progress`, attributes from its live gear stats."""
        self._max_hp_override = int(merc.max_hp)
        self.refresh_stats(merc._gear_stats, merc.progress)

    def refresh_stats(self, stats, profile=None) -> None:
        from core.stats import BASE_STAT_VALUE

        self._stats = stats
        if profile is not None:
            self.refresh_progression(profile)
        elif self._profile is not None:
            self.refresh_progression(self._profile)
        if stats is None:
            return
        vals = stats.as_dict()
        alloc_map = getattr(stats, "allocated_bonuses", None) or {}
        for skey, row in self._rows.items():
            v = int(vals.get(skey, BASE_STAT_VALUE))
            row["val"].text = str(v)
            if v > BASE_STAT_VALUE:
                rgb = (124, 242, 166)
            elif v < BASE_STAT_VALUE:
                rgb = (255, 132, 122)
            else:
                rgb = (255, 240, 205)
            row["val"].color = color.rgb32(*rgb)
            a = int(alloc_map.get(skey, 0))
            g = int(stats.gear_bonuses.get(skey, 0))
            e = int(stats.effect_bonuses.get(skey, 0))
            parts = [f"base {BASE_STAT_VALUE + a}" if a else f"base {BASE_STAT_VALUE}"]
            if g:
                parts.append(f"gear {g:+d}")
            if e:
                parts.append(f"effects {e:+d}")
            row["brk"].text = "  ".join(parts)
        atk_pct = (1.0 / max(0.01, stats.attack_cooldown_multiplier) - 1.0) * 100.0
        mv_pct = (stats.move_speed_multiplier - 1.0) * 100.0
        texts = (
            str(self._max_hp_override if self._max_hp_override is not None else stats.max_hp),
            f"{stats.melee_damage_bonus:+d}",
            f"{stats.ranged_damage_bonus:+d}",
            f"{stats.spell_damage_bonus:+d}",
            f"{mv_pct:+.0f}%",
            f"{atk_pct:+.0f}%",
        )
        for t, s in zip(self._derived, texts):
            t.text = s

    def plus_button_at(self, mx: float, my: float) -> str | None:
        """Return the stat key whose red '+' button contains `(mx, my)`, or None."""
        if self._unspent_points <= 0:
            return None
        half = self._PLUS_SZ * 0.5 + 0.005
        for skey, row in self._rows.items():
            if abs(mx - self._PLUS_X) <= half and abs(my - row["y"]) <= half:
                return skey
        return None

    def _apply_plus_hover(self) -> None:
        for skey, row in self._rows.items():
            hov = skey == self._hovered_plus and self._unspent_points > 0
            row["plus_fill"].color = color.rgba32(248, 76, 68, 255) if hov else color.rgba32(216, 48, 44, 255)
            row["plus_border"].color = color.rgba32(255, 224, 128, 255) if hov else color.rgba32(128, 24, 24, 255)

    # -- per-frame effect icons & "+" button hover ----------------------------------------
    def update(self, mx: float, my: float) -> None:
        hov_plus = self.plus_button_at(mx, my)
        if hov_plus != self._hovered_plus:
            self._hovered_plus = hov_plus
            self._apply_plus_hover()
        active = []
        if self.effects is not None:
            try:
                active = list(self.effects.active_list())[: self.ICON_SLOTS]
            except Exception:
                active = []
        self._empty_txt.enabled = not active
        hovered = -1
        for i, slot in enumerate(self._icons):
            if i < len(active):
                eff = active[i]
                self._effects[i] = eff
                slot["root"].enabled = True
                sx, sy = float(slot["root"].x), float(slot["root"].y)
                is_hov = abs(mx - sx) <= 0.032 and abs(my - sy) <= 0.032
                if is_hov:
                    hovered = i
                self._style_icon(slot, eff, is_hov)
                slot["timer"].text = eff.format_remaining()
            else:
                self._effects[i] = None
                slot["root"].enabled = False

        if hovered < 0:
            self._tip_root.enabled = False
            return
        eff = self._effects[hovered]
        kind = "Debuff" if eff.is_debuff else "Buff"
        self._tip_title.text = eff.name
        self._tip_title.color = color.rgb32(255, 132, 122) if eff.is_debuff else color.rgb32(124, 242, 166)
        self._tip_sub.text = f"{kind}  -  {eff.format_remaining()} remaining"
        caster = getattr(eff, "caster_name", "")
        note = f"Cast by {caster}" if caster else ""
        self._tip_note.text = note
        sx, sy = float(self._icons[hovered]["root"].x), float(self._icons[hovered]["root"].y)
        self._tip_root.position = (max(-0.14, min(0.14, sx)), sy + 0.085)
        self._tip_root.enabled = True

    @staticmethod
    def _style_icon(slot: dict, eff, is_hov: bool) -> None:
        style = getattr(eff, "icon_style", "blue_cross")
        art_name = resolve_icon_art(eff)
        slot["art"].enabled = bool(art_name)
        if art_name:
            slot["clock"].enabled = slot["orb"].enabled = slot["cv"].enabled = slot["ch"].enabled = False
            slot["art"].texture = icon_texture(art_name)
            bg_rgb, border_rgb = tile_colors(art_name, bool(eff.is_debuff), is_hov)
            slot["bg"].color = color.rgba32(*bg_rgb, 255)
            slot["border"].color = color.rgba32(*border_rgb, 255)
            return
        is_clock = style == "analog_clock"
        is_orb = style == "red_orb" and not eff.is_debuff
        slot["clock"].enabled = is_clock
        slot["orb"].enabled = is_orb
        slot["cv"].enabled = not (is_clock or is_orb)
        slot["ch"].enabled = not (is_clock or is_orb)
        gold = color.rgba32(246, 206, 92, 255)
        if is_clock:
            slot["bg"].color = color.rgba32(250, 252, 255, 255)
            slot["border"].color = gold if is_hov else color.rgba32(18, 20, 26, 255)
            return
        if eff.is_debuff:
            slot["bg"].color = color.rgba32(255, 236, 236, 255)
            cross = (204, 42, 42)
            slot["border"].color = gold if is_hov else color.rgba32(198, 46, 46, 255)
        elif style == "green_cross":
            slot["bg"].color = color.rgba32(244, 255, 246, 255)
            cross = (48, 178, 86)
            slot["border"].color = gold if is_hov else color.rgba32(36, 124, 62, 255)
        elif style == "blue_cross":
            slot["bg"].color = color.rgba32(248, 250, 255, 255)
            cross = (42, 108, 224)
            slot["border"].color = gold if is_hov else color.rgba32(46, 86, 168, 255)
        else:
            slot["bg"].color = color.rgba32(255, 242, 238, 255)
            cross = (218, 62, 46)
            slot["border"].color = gold if is_hov else color.rgba32(142, 38, 32, 255)
        slot["cv"].color = color.rgb32(*cross)
        slot["ch"].color = color.rgb32(*cross)


# ---------------------------------------------------------------------------------------------
# Quest log page
# ---------------------------------------------------------------------------------------------
def _clip(text: str, limit: int) -> str:
    """Cut a card line to `limit` characters, marking the cut so the player knows to open the quest."""
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def quest_detail_text(q, quest_log=None, fit=None) -> str:
    """Everything a quest card says, untruncated and wrapped for the expanded quest view."""
    def wrap(text: str, indent: str = "") -> str:
        if fit is not None:
            return fit(text, indent)
        return textwrap.fill(text, QuestLogPage.DETAIL_WRAP, subsequent_indent=indent)

    blocks = []
    if q.description:
        blocks.append(wrap(q.description))
    if q.objectives:
        blocks.append("\n".join(["OBJECTIVES"] + [wrap(f"{o.progress_label()}  {o.text}", "     ") for o in q.objectives]))
    rewards = []
    if q.reward_copper:
        rewards.append(format_copper(q.reward_copper))
    if q.xp_reward:
        rewards.append(f"{q.xp_reward} XP")
    for item_id in q.reward_items:
        item = get_item(item_id)
        rewards.append(item.name if item is not None else item_id)
    if rewards:
        blocks.append(wrap("Reward: " + ", ".join(rewards), "  "))
    if q.giver:
        blocks.append(wrap(f"From: {q.giver}", "  "))
    if q.turn_in_label:
        blocks.append(wrap(f"{turn_in_verb(quest_log, q)} {q.turn_in_label}", "  "))
    return "\n\n".join(blocks)


class QuestLogPage:
    MAX_ROWS: int = 4
    ROW_H: float = 0.146
    DETAIL_WRAP: int = 46  # character fallback when no widget is there to measure
    _DETAIL_W: float = 0.47
    _BACK_X: float = -0.175
    _BACK_Y: float = -0.282
    _SB_X: float = 0.248
    _SB_W: float = 0.024
    _SB_BTN_H: float = 0.026
    _SB_UP_Y: float = 0.255
    _SB_DN_Y: float = -0.282

    def __init__(self, parent: Entity) -> None:
        """Build the quest list, its scrollbar, the expanded quest view and the errand buttons."""
        self.root = Entity(parent=parent, enabled=False)
        self._header = _txt(self.root, "ACTIVE QUESTS", (-0.25, 0.292), 0.66, (246, 206, 108), 56)
        self._quest_log = None
        self._quests: list = []
        self._scroll_offset: int = 0
        self._max_scroll: int = 0
        self._dragging_scroll: bool = False
        self._scroll_drag_offset_y: float = 0.0

        track_top = self._SB_UP_Y - self._SB_BTN_H * 0.5 - 0.005
        track_bot = self._SB_DN_Y + self._SB_BTN_H * 0.5 + 0.005
        self._sb_track_h: float = max(0.05, track_top - track_bot)
        self._sb_track_y: float = (track_top + track_bot) * 0.5
        self._sb_thumb_h: float = self._sb_track_h
        self._sb_thumb_y: float = self._sb_track_y

        self._rows: list[dict] = []
        for i in range(self.MAX_ROWS):
            yc = 0.205 - i * self.ROW_H
            r = Entity(parent=self.root, enabled=False)
            bg = _quad(r, (-0.018, yc), (0.474, self.ROW_H - 0.012), (88, 64, 44, 242), 51)
            accent = _quad(r, (-0.252, yc), (0.006, self.ROW_H - 0.012), (252, 206, 76, 255), 52)
            title = _txt(r, "", (-0.238, yc + 0.044), 0.62, (246, 206, 108), 56)
            status = _txt(r, "", (0.212, yc + 0.044), 0.48, (201, 182, 140), 56, origin=(0.5, 0.0))
            desc = _txt(r, "", (-0.238, yc + 0.014), 0.48, (222, 205, 168), 56)
            objs = _txt(r, "", (-0.238, yc - 0.012), 0.50, (241, 228, 196), 56, origin=(-0.5, 0.5))
            self._rows.append(
                {
                    "root": r,
                    "bg": bg,
                    "accent": accent,
                    "title": title,
                    "status": status,
                    "desc": desc,
                    "objs": objs,
                }
            )

        # Vertical Scrollbar + Directional Up/Down Arrows (shown when more quests exist than MAX_ROWS)
        self._sb_root = Entity(parent=self.root, enabled=False)
        self.scroll_up_bg = _quad(self._sb_root, (self._SB_X, self._SB_UP_Y), (self._SB_W, self._SB_BTN_H), (74, 53, 36, 238), 54)
        self.scroll_up_txt = _txt(self._sb_root, "^", (self._SB_X, self._SB_UP_Y - 0.001), 0.56, (241, 228, 196), 56, origin=(0, 0))
        self.scroll_track = _quad(self._sb_root, (self._SB_X, self._sb_track_y), (self._SB_W * 0.84, self._sb_track_h), (52, 36, 24, 226), 52)
        self.scroll_thumb = _quad(self._sb_root, (self._SB_X, self._sb_track_y), (self._SB_W * 0.76, self._sb_track_h), (201, 160, 90, 242), 55)
        self.scroll_down_bg = _quad(self._sb_root, (self._SB_X, self._SB_DN_Y), (self._SB_W, self._SB_BTN_H), (74, 53, 36, 238), 54)
        self.scroll_down_txt = _txt(self._sb_root, "v", (self._SB_X, self._SB_DN_Y + 0.001), 0.52, (241, 228, 196), 56, origin=(0, 0))

        self._empty_title = _txt(self.root, "No active quests", (0.0, 0.10), 0.86, (201, 182, 140), 56, origin=(0, 0))
        self._empty_hint = _txt(
            self.root,
            "Speak with townsfolk and check notice boards for work.",
            (0.0, 0.055), 0.54, (170, 150, 115), 56, origin=(0, 0),
        )
        self._more = _txt(self.root, "", (0.0, -0.316), 0.46, (201, 182, 140), 56, origin=(0, 0))

        # Expanded view of one quest (opened by clicking its card)
        self._detail_id: str | None = None
        self._detail_root = Entity(parent=self.root, enabled=False)
        self._detail_bg = _quad(self._detail_root, (-0.006, -0.018), (0.498, 0.584), (88, 64, 44, 250), 51)
        self._detail_title = _txt(self._detail_root, "", (-0.238, 0.258), 0.66, (246, 206, 108), 56, origin=(-0.5, 0.5))
        self._detail_status = _txt(self._detail_root, "", (-0.238, 0.0), 0.50, (201, 182, 140), 56, origin=(-0.5, 0.5))
        self._detail_body = _txt(self._detail_root, "", (-0.238, 0.0), 0.54, (241, 228, 196), 56, origin=(-0.5, 0.5))
        _quad(self._detail_root, (self._BACK_X, self._BACK_Y), (0.12, 0.032), (120, 90, 58, 245), 54)
        _txt(self._detail_root, "< Back", (self._BACK_X, self._BACK_Y), 0.52, (241, 228, 196), 56, origin=(0, 0))

        # Mercenary errand button ("send the mercenary to turn in completed quests for a fee")
        self.on_errand: Callable[[], None] | None = None
        self._errand_visible: bool = False
        self._errand_enabled: bool = False
        self._errand_label: str = ""
        self._errand_root = Entity(parent=self.root, enabled=False)
        self._errand_bg = _quad(self._errand_root, (self._ERRAND_X, self._ERRAND_Y), (self._ERRAND_W, self._ERRAND_H), (74, 53, 36, 238), 54)
        self._errand_edge = _quad(self._errand_root, (self._ERRAND_X, self._ERRAND_Y - self._ERRAND_H * 0.5 + 0.002), (self._ERRAND_W, 0.004), (252, 206, 76, 255), 55)
        self._errand_txt = _txt(self._errand_root, "", (self._ERRAND_X, self._ERRAND_Y), 0.50, (241, 228, 196), 56, origin=(0, 0))

        # Second errand button: send the mercenary to pay a due garden rent
        self.on_rent_errand: Callable[[], None] | None = None
        self._rent_state: tuple[bool, bool, str] = (False, False, "")
        self._rent_root = Entity(parent=self.root, enabled=False)
        self._rent_bg = _quad(self._rent_root, (self._ERRAND_X, self._RENT_Y), (self._ERRAND_W, self._RENT_H), (74, 53, 36, 238), 54)
        self._rent_txt = _txt(self._rent_root, "", (self._ERRAND_X, self._RENT_Y), 0.50, (241, 228, 196), 56, origin=(0, 0))

    def set_rent_errand(self, *, visible: bool, enabled: bool, label: str) -> None:
        if (visible, enabled, label) == self._rent_state:
            return
        self._rent_state = (visible, enabled, label)
        self._rent_root.enabled = visible
        self._more.enabled = not visible  # the button takes the "more quests" line
        self._rent_txt.text = label
        self._rent_bg.color = color.rgba32(70, 112, 62, 242) if enabled else color.rgba32(58, 44, 32, 220)
        self._rent_txt.color = color.rgb32(236, 250, 226) if enabled else color.rgb32(150, 134, 106)

    def _hit_rent(self, mx: float, my: float) -> bool:
        return (
            self._rent_state[0]
            and abs(mx - self._ERRAND_X) <= self._ERRAND_W * 0.5
            and abs(my - self._RENT_Y) <= self._RENT_H * 0.5
        )

    _RENT_Y: float = -0.3175
    _RENT_H: float = 0.028
    _ERRAND_X: float = -0.01
    _ERRAND_Y: float = -0.350
    _ERRAND_W: float = 0.470
    _ERRAND_H: float = 0.032

    def set_errand(self, *, visible: bool, enabled: bool, label: str) -> None:
        """Show/enable the mercenary-errand button (state is computed by the game each frame the page is open)."""
        if (visible, enabled, label) == (self._errand_visible, self._errand_enabled, self._errand_label):
            return
        self._errand_visible, self._errand_enabled, self._errand_label = visible, enabled, label
        self._errand_root.enabled = visible
        self._errand_txt.text = label
        if enabled:
            self._errand_bg.color = color.rgba32(70, 112, 62, 242)
            self._errand_edge.color = color.rgba32(138, 248, 162, 255)
            self._errand_txt.color = color.rgb32(236, 250, 226)
        else:
            self._errand_bg.color = color.rgba32(58, 44, 32, 220)
            self._errand_edge.color = color.rgba32(120, 100, 70, 255)
            self._errand_txt.color = color.rgb32(150, 134, 106)

    def _hit_errand(self, mx: float, my: float) -> bool:
        return (
            self._errand_visible
            and abs(mx - self._ERRAND_X) <= self._ERRAND_W * 0.5
            and abs(my - self._ERRAND_Y) <= self._ERRAND_H * 0.5
        )

    @property
    def max_scroll(self) -> int:
        return self._max_scroll

    def scroll_by(self, delta: int) -> bool:
        """Scroll quest list by `delta` rows (+down / -up). Returns True if offset changed."""
        if self._max_scroll <= 0:
            return False
        new_off = max(0, min(self._max_scroll, self._scroll_offset + int(delta)))
        if new_off == self._scroll_offset:
            return False
        self._scroll_offset = new_off
        self._paint()
        return True

    def scroll_to_ratio(self, ratio_from_top: float) -> None:
        if self._max_scroll <= 0:
            self._scroll_offset = 0
        else:
            r = max(0.0, min(1.0, float(ratio_from_top)))
            self._scroll_offset = int(round(r * self._max_scroll))
        self._paint()

    def _ratio_from_center_y(self, target_center_y: float) -> float:
        travel = max(0.0, self._sb_track_h - self._sb_thumb_h)
        if travel <= 1e-5:
            return 0.0
        top_center = self._sb_track_y + travel * 0.5
        return max(0.0, min(1.0, (top_center - target_center_y) / travel))

    def _hit_up_arrow(self, mx: float, my: float) -> bool:
        return abs(mx - self._SB_X) <= self._SB_W * 0.70 and abs(my - self._SB_UP_Y) <= self._SB_BTN_H * 0.65

    def _hit_down_arrow(self, mx: float, my: float) -> bool:
        return abs(mx - self._SB_X) <= self._SB_W * 0.70 and abs(my - self._SB_DN_Y) <= self._SB_BTN_H * 0.65

    def _hit_track(self, mx: float, my: float) -> bool:
        track_top = self._sb_track_y + self._sb_track_h * 0.5
        track_bot = self._sb_track_y - self._sb_track_h * 0.5
        return abs(mx - self._SB_X) <= self._SB_W * 0.85 and track_bot <= my <= track_top

    def handle_input(self, key: str, mx: float, my: float) -> bool:
        """Handle mouse clicks on scrollbar/arrows and scroll-wheel events."""
        if key in ("scroll up", "scroll down"):
            if self._detail_id is None:
                self.scroll_by(-1 if key == "scroll up" else 1)
            return True
        if key == "left mouse down" and self._hit_rent(mx, my):
            if self._rent_state[1] and self.on_rent_errand is not None:
                self.on_rent_errand()
            return True
        if key == "left mouse down" and self._hit_errand(mx, my):
            if self._errand_enabled and self.on_errand is not None:
                self.on_errand()
            return True
        if key == "left mouse down" and self._detail_id is not None:
            bg = self._detail_bg  # the whole card goes back; "< Back" sits inside it
            if abs(mx - bg.x) <= bg.scale_x * 0.5 and abs(my - bg.y) <= bg.scale_y * 0.5:
                self.close_detail()
                return True
            return False
        if key == "left mouse down" and self._max_scroll > 0:
            if self._hit_up_arrow(mx, my):
                self.scroll_by(-1)
                return True
            if self._hit_down_arrow(mx, my):
                self.scroll_by(1)
                return True
            if self._hit_track(mx, my):
                self._dragging_scroll = True
                if abs(my - self._sb_thumb_y) <= self._sb_thumb_h * 0.5 + 0.004:
                    self._scroll_drag_offset_y = self._sb_thumb_y - my
                else:
                    self._scroll_drag_offset_y = 0.0
                    self.scroll_to_ratio(self._ratio_from_center_y(my))
                return True
        if key == "left mouse up" and self._dragging_scroll:
            self._dragging_scroll = False
            self._sync_scrollbar()
            return True
        if key == "left mouse down":
            quest = self._quest_at(mx, my)
            if quest is not None:
                self.open_detail(quest.quest_id)
                return True
        return False

    @property
    def detail_quest_id(self) -> str | None:
        return self._detail_id

    def _quest_at(self, mx: float, my: float):
        """The quest whose card is under `(mx, my)`, or None."""
        for row, q in zip(self._rows, self._quests[self._scroll_offset :]):
            bg = row["bg"]
            if abs(mx - bg.x) <= bg.scale_x * 0.5 and abs(my - bg.y) <= bg.scale_y * 0.5:
                return q
        return None

    def open_detail(self, quest_id: str) -> None:
        self._detail_id = quest_id
        self._dragging_scroll = False
        self._paint()

    def close_detail(self) -> None:
        if self._detail_id is not None:
            self._detail_id = None
            self._paint()

    def _paint_detail(self, q) -> None:
        is_ready = bool(q.is_complete)
        cat_lbl = "Story" if q.term == "story" else q.category_label
        self._detail_title.text = wrap_to_width(self._detail_title, q.title, self._DETAIL_W)
        status_y = self._detail_title.y - self._detail_title.height - 0.010
        self._detail_status.y = status_y
        self._detail_status.text = f"{cat_lbl} - READY TO TURN IN" if is_ready else cat_lbl
        self._detail_status.color = color.rgb32(138, 248, 162) if is_ready else color.rgb32(201, 182, 140)
        self._detail_body.y = status_y - 0.034
        self._detail_body.text = quest_detail_text(
            q, self._quest_log, lambda text, indent: wrap_to_width(self._detail_body, text, self._DETAIL_W, indent)
        )

    def refresh(self, quest_log) -> None:
        self._quest_log = quest_log
        if quest_log is not None:
            quest_log.sync_items()
        active = quest_log.active() if quest_log is not None else []
        self._quests = sorted(active, key=lambda q: q.term != "story")  # the story chain is pinned on top
        self._max_scroll = max(0, len(self._quests) - self.MAX_ROWS)
        self._scroll_offset = max(0, min(self._scroll_offset, self._max_scroll))
        if self._max_scroll <= 0:
            self._dragging_scroll = False
        self._header.text = f"ACTIVE QUESTS ({len(self._quests)})" if self._quests else "ACTIVE QUESTS"
        self._paint()

    def _sync_scrollbar(self) -> None:
        total = len(self._quests)
        show_sb = self._max_scroll > 0
        self._sb_root.enabled = show_sb
        if not show_sb:
            return
        frac = min(1.0, self.MAX_ROWS / float(max(1, total)))
        min_thumb = min(self._sb_track_h, 0.042)
        thumb_h = max(min_thumb, self._sb_track_h * frac)
        ratio = self._scroll_offset / float(self._max_scroll) if self._max_scroll > 0 else 0.0
        travel = max(0.0, self._sb_track_h - thumb_h)
        top_center = self._sb_track_y + travel * 0.5
        thumb_y = top_center - ratio * travel
        self._sb_thumb_h = thumb_h
        self._sb_thumb_y = thumb_y
        self.scroll_thumb.scale = (self._SB_W * 0.76, thumb_h)
        self.scroll_thumb.position = (self._SB_X, thumb_y)

        can_up = self._scroll_offset > 0
        can_dn = self._scroll_offset < self._max_scroll
        self.scroll_up_bg.color = color.rgba32(98, 72, 48, 240) if can_up else color.rgba32(64, 46, 31, 195)
        self.scroll_up_txt.color = color.rgb32(241, 228, 196) if can_up else color.rgb32(130, 112, 86)
        self.scroll_down_bg.color = color.rgba32(98, 72, 48, 240) if can_dn else color.rgba32(64, 46, 31, 195)
        self.scroll_down_txt.color = color.rgb32(241, 228, 196) if can_dn else color.rgb32(130, 112, 86)
        self.scroll_thumb.color = (
            color.rgba32(232, 196, 120, 252) if self._dragging_scroll else color.rgba32(201, 160, 90, 244)
        )

    def _paint(self) -> None:
        detail = next((q for q in self._quests if q.quest_id == self._detail_id), None)
        if detail is None:
            self._detail_id = None  # turned in or abandoned while open
        self._detail_root.enabled = detail is not None
        shown = [] if detail is not None else self._quests[self._scroll_offset : self._scroll_offset + self.MAX_ROWS]
        self._empty_title.enabled = not self._quests
        self._empty_hint.enabled = not self._quests
        for i, row in enumerate(self._rows):
            if i < len(shown):
                q = shown[i]
                is_ready = bool(getattr(q, "is_complete", False))
                cat_lbl = "Story" if getattr(q, "term", "") == "story" else getattr(q, "category_label", "")
                cat_prefix = f"[{cat_lbl}] " if cat_lbl else ""
                row["root"].enabled = True
                row["bg"].color = color.rgba32(70, 84, 50, 246) if is_ready else color.rgba32(88, 64, 44, 242)
                row["accent"].color = color.rgba32(114, 236, 152, 255) if is_ready else color.rgba32(252, 206, 76, 255)
                row["title"].text = _clip(cat_prefix + q.title if len(cat_prefix + q.title) <= 36 else q.title, 36)
                if is_ready:
                    row["status"].text = "READY TO TURN IN"
                    row["status"].color = color.rgb32(138, 248, 162)
                else:
                    row["status"].text = _clip(f"from {q.giver}" if q.giver else "", 22)
                    row["status"].color = color.rgb32(201, 182, 140)
                row["desc"].text = _clip(q.description or "", 74)
                lines = [_clip(f"{o.progress_label():>5}  {o.text}", 70) for o in q.objectives[:2 if is_ready or getattr(q, "term", "") != "story" else 3]]
                if is_ready and getattr(q, "turn_in_label", ""):
                    lines.append(_clip(f"-> {turn_in_verb(self._quest_log, q)} {q.turn_in_label}", 70))
                row["objs"].text = "\n".join(lines)
                row["objs"].color = color.rgb32(196, 240, 170) if is_ready else color.rgb32(241, 228, 196)
            else:
                row["root"].enabled = False
        if detail is not None:
            self._paint_detail(detail)
            self._sb_root.enabled = False
            self._more.text = ""
            return
        self._sync_scrollbar()
        if self._max_scroll > 0:
            first = self._scroll_offset + 1
            last = min(len(self._quests), self._scroll_offset + self.MAX_ROWS)
            self._more.text = f"Showing {first}-{last} of {len(self._quests)} quests  (Click one to read, scroll for more)"
        else:
            self._more.text = "Click a quest to read it in full" if self._quests else ""

    def update(self, mx: float, my: float) -> None:
        if not self._dragging_scroll:
            return
        if not bool(mouse.left):
            self._dragging_scroll = False
            self._sync_scrollbar()
            return
        self.scroll_to_ratio(self._ratio_from_center_y(my + self._scroll_drag_offset_y))
