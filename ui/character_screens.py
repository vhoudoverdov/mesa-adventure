"""Character-management pages hosted by `InventoryUI` (Equipment, Character Stats, Quest Log) plus the left tab strip.

All coordinates are local to the `InventoryUI.root` panel (0.56 wide x 0.76 tall, centred on 0,0).
Every page exposes `root` (an Entity toggled by `InventoryUI`), `refresh(...)` and `update(mx, my)`.
"""
from __future__ import annotations

from ursina import Entity, Text, color

from core.inventory import equip_slot_key, is_two_handed_item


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
TAB_DEFS: tuple[tuple[str, str, tuple[int, int, int]], ...] = (
    ("inventory", "Inventory", (112, 98, 86)),
    ("equipment", "Equipment", (88, 98, 112)),
    ("stats", "Character", (92, 106, 94)),
    ("quests", "Quest Log", (106, 92, 112)),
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
        px = -0.010
        _inked(root, "circle", (px, -0.010), (0.024, 0.022), _GOLD, o, ink=0.0025)            # shoulders
        _shape(root, "quad", (px, -0.0185), (0.024, 0.007), _GOLD, o + 2)                      # flat base
        _shape(root, "quad", (px, -0.0222), (0.0285, 0.0025), _INK, o + 1)                     # base outline
        _inked(root, "circle", (px, 0.009), (0.017, 0.017), _GOLD, o + 3, ink=0.0025)          # head
        for i, h in enumerate((0.012, 0.020, 0.030)):
            bx = 0.008 + i * 0.0078
            _inked(root, "quad", (bx, -0.0205 + h * 0.5), (0.0052, h), _GOLD, o + 1, ink=0.0022)  # bars
    else:  # quests: closed book with spine, page edge, gold clasp and bookmark ribbon
        _inked(root, "quad", (0.0, 0.0), (0.034, 0.040), (132, 72, 64, 255), o)             # cover
        _shape(root, "quad", (-0.0135, 0.0), (0.007, 0.040), (96, 50, 46, 255), o + 3)      # spine
        _shape(root, "quad", (0.0, -0.0215), (0.034, 0.003), _CREAM, o + 3)                 # page edge at bottom
        _inked(root, "quad", (0.003, 0.004), (0.018, 0.020), (170, 100, 88, 255), o + 4, ink=0.002)  # cover plate
        _shape(root, "quad", (0.003, 0.010), (0.004, 0.009), _GOLD, o + 7)                  # "!" bar on cover
        _shape(root, "circle", (0.003, -0.002), (0.004, 0.004), _GOLD, o + 7)               # "!" dot
        _shape(root, "quad", (0.010, -0.025), (0.006, 0.012), (210, 70, 70, 255), o + 2)    # bookmark ribbon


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
        self._tip_bg = _quad(self._tip_root, (0.0, 0.0), (0.16, 0.034), (14, 16, 26, 240), 57)
        self._tip_txt = _txt(self._tip_root, "", (0.0, 0.0), 0.62, (255, 232, 160), 58, origin=(0, 0))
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

        line = (74, 82, 104, 255)
        w = 0.010
        # Body-shaped connector lines (drawn first so tiles sit on top)
        _quad(self.root, (0.0, 0.07), (w, 0.27), line, 49)                 # head -> chest -> legs spine
        _quad(self.root, (0.0, 0.085), (0.25, w), line, 49)                # shoulders (main / chest / off)
        _quad(self.root, (0.0, 0.205), (0.38, w), line, 49)                # head row -> neck / charm trinkets

        s = self.SLOT_SZ
        for key, _ek, label, (cx, cy) in EQUIP_SLOTS:
            border = _quad(self.root, (cx, cy), (s + 0.010, s + 0.010), (64, 72, 92, 230), 51)
            bg = _quad(self.root, (cx, cy), (s, s), (26, 30, 42, 245), 52)
            lbl = _txt(self.root, label, (cx, cy), 0.54, (92, 104, 132), 53, origin=(0, 0))
            overlay = _quad(self.root, (cx, cy), (s, s), (12, 14, 22, 150), 60, enabled=False)
            tag = _txt(self.root, "2H", (cx, cy), 0.95, (255, 214, 96), 63, origin=(0, 0))
            tag.enabled = False
            self._slots[key] = {
                "center": (cx, cy), "border": border, "bg": bg, "label": lbl,
                "overlay": overlay, "tag": tag, "icon": None,
            }

        self._hint = _txt(
            self.root,
            "Double-click an item to unequip it",
            (0.0, -0.262), 0.54, (150, 164, 190), 56, origin=(0, 0),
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
                icon = _build_item_icon(self.root, show_item.icon_key, bin_base=58)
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
                    slot["border"].color = color.rgba32(142, 212, 248, 245) if hov else color.rgba32(96, 108, 134, 235)
                slot["bg"].color = color.rgba32(42, 48, 66, 245) if hov else color.rgba32(32, 38, 52, 245)
            elif blocked:
                slot["border"].color = color.rgba32(214, 164, 70, 240)
                slot["bg"].color = color.rgba32(40, 34, 24, 245)
            else:
                slot["border"].color = color.rgba32(142, 212, 248, 220) if hov else color.rgba32(54, 60, 76, 210)
                slot["bg"].color = color.rgba32(34, 40, 54, 245) if hov else color.rgba32(24, 28, 38, 240)


# ---------------------------------------------------------------------------------------------
# Character stats + active effects page
# ---------------------------------------------------------------------------------------------
class StatsPage:
    ICON_SLOTS: int = 12
    ICONS_PER_ROW: int = 6

    def __init__(self, parent: Entity) -> None:
        from core.stats import STAT_KEYS, STAT_LABELS

        self.root = Entity(parent=parent, enabled=False)
        self._stat_keys = STAT_KEYS
        self._stat_labels = STAT_LABELS
        gold = (252, 220, 128)

        _txt(self.root, "ATTRIBUTES", (-0.25, 0.290), 0.66, gold, 56)
        self._rows: dict[str, dict[str, Text]] = {}
        for i, skey in enumerate(STAT_KEYS):
            y = 0.236 - i * 0.056
            _quad(self.root, (0.0, y), (0.51, 0.047), (22, 26, 38, 240), 51)
            _txt(self.root, STAT_LABELS[skey], (-0.235, y), 0.64, (200, 212, 232), 56)
            val = _txt(self.root, "10", (-0.045, y), 0.86, (214, 224, 240), 56, origin=(0, 0))
            brk = _txt(self.root, "", (0.0, y), 0.50, (140, 154, 180), 56)
            self._rows[skey] = {"val": val, "brk": brk}

        _txt(self.root, "COMBAT", (-0.25, 0.000), 0.66, gold, 56)
        self._derived_labels = ("Max HP", "Melee Dmg", "Ranged Dmg", "Spell Dmg", "Move Speed", "Attack Speed")
        self._derived: list[Text] = []
        for i, lbl in enumerate(self._derived_labels):
            col, row = i % 2, i // 2
            x = -0.235 + col * 0.26
            y = -0.040 - row * 0.042
            _txt(self.root, lbl, (x, y), 0.54, (150, 164, 190), 56)
            self._derived.append(_txt(self.root, "", (x + 0.135, y), 0.60, (226, 236, 250), 56))

        _txt(self.root, "ACTIVE EFFECTS", (-0.25, -0.168), 0.66, gold, 56)
        self._empty_txt = _txt(
            self.root, "No active buffs or debuffs", (0.0, -0.235), 0.58, (120, 134, 160), 56, origin=(0, 0)
        )

        self._icons: list[dict] = []
        self._effects: list[object | None] = [None] * self.ICON_SLOTS
        for i in range(self.ICON_SLOTS):
            r, c = i // self.ICONS_PER_ROW, i % self.ICONS_PER_ROW
            x = -0.195 + c * 0.078
            y = -0.232 - r * 0.090
            sr = Entity(parent=self.root, position=(x, y), enabled=False)
            border = _quad(sr, (0.0, 0.0), (0.058, 0.058), (46, 66, 118, 255), 52)
            bg = _quad(sr, (0.0, 0.0), (0.050, 0.050), (248, 250, 255, 255), 53)
            cv = _quad(sr, (0.0, 0.0), (0.012, 0.034), (42, 108, 224, 255), 54)
            ch = _quad(sr, (0.0, 0.0), (0.034, 0.012), (42, 108, 224, 255), 54)
            orb = _layer(Entity(parent=sr, model="circle", position=(0.0, 0.0), scale=(0.032, 0.032), color=color.rgba32(218, 62, 46, 255), enabled=False), 54)
            clock = Entity(parent=sr, enabled=False)
            blk = (18, 20, 26, 255)
            _quad(clock, (-0.005, 0.003), (0.014, 0.004), blk, 54, rotation_z=-30.0)
            _quad(clock, (0.007, 0.004), (0.019, 0.003), blk, 54, rotation_z=30.0)
            _quad(clock, (0.0, 0.0), (0.006, 0.006), blk, 55)
            timer = _txt(sr, "", (0.0, -0.040), 0.46, (226, 238, 255), 56, origin=(0, 0))
            self._icons.append({"root": sr, "border": border, "bg": bg, "cv": cv, "ch": ch, "orb": orb, "clock": clock, "timer": timer})

        self._tip_root = Entity(parent=self.root, enabled=False)
        self._tip_border = _quad(self._tip_root, (0.0, 0.0), (0.27, 0.100), (216, 174, 86, 240), 74)
        self._tip_bg = _quad(self._tip_root, (0.0, 0.0), (0.262, 0.092), (14, 17, 26, 250), 75)
        self._tip_title = _txt(self._tip_root, "", (-0.120, 0.028), 0.68, (255, 224, 118), 76)
        self._tip_sub = _txt(self._tip_root, "", (-0.120, 0.000), 0.54, (170, 200, 230), 76)
        self._tip_note = _txt(self._tip_root, "", (-0.120, -0.026), 0.50, (150, 164, 190), 76)
        self.effects = None  # PlayerEffectManager | None (assigned by owner)
        self._stats = None

    # -- data -------------------------------------------------------------------------------
    def refresh_stats(self, stats) -> None:
        from core.stats import BASE_STAT_VALUE

        self._stats = stats
        if stats is None:
            return
        vals = stats.as_dict()
        for skey, row in self._rows.items():
            v = int(vals.get(skey, BASE_STAT_VALUE))
            row["val"].text = str(v)
            if v > BASE_STAT_VALUE:
                rgb = (124, 242, 166)
            elif v < BASE_STAT_VALUE:
                rgb = (255, 132, 122)
            else:
                rgb = (214, 224, 240)
            row["val"].color = color.rgb32(*rgb)
            g = int(stats.gear_bonuses.get(skey, 0))
            e = int(stats.effect_bonuses.get(skey, 0))
            parts = [f"base {BASE_STAT_VALUE}"]
            if g:
                parts.append(f"gear {g:+d}")
            if e:
                parts.append(f"effects {e:+d}")
            row["brk"].text = "  ".join(parts)
        atk_pct = (1.0 / max(0.01, stats.attack_cooldown_multiplier) - 1.0) * 100.0
        mv_pct = (stats.move_speed_multiplier - 1.0) * 100.0
        texts = (
            str(stats.max_hp),
            f"{stats.melee_damage_bonus:+d}",
            f"{stats.ranged_damage_bonus:+d}",
            f"{stats.spell_damage_bonus:+d}",
            f"{mv_pct:+.0f}%",
            f"{atk_pct:+.0f}%",
        )
        for t, s in zip(self._derived, texts):
            t.text = s

    # -- per-frame effect icons -----------------------------------------------------------
    def update(self, mx: float, my: float) -> None:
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
        if not eff.is_debuff and eff.can_cancel_by_click:
            note = (note + "  |  " if note else "") + "Right-click HUD icon to remove"
        self._tip_note.text = note
        sx, sy = float(self._icons[hovered]["root"].x), float(self._icons[hovered]["root"].y)
        self._tip_root.position = (max(-0.14, min(0.14, sx)), sy + 0.085)
        self._tip_root.enabled = True

    @staticmethod
    def _style_icon(slot: dict, eff, is_hov: bool) -> None:
        style = getattr(eff, "icon_style", "blue_cross")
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
class QuestLogPage:
    MAX_ROWS: int = 4
    ROW_H: float = 0.150

    def __init__(self, parent: Entity) -> None:
        self.root = Entity(parent=parent, enabled=False)
        _txt(self.root, "ACTIVE QUESTS", (-0.25, 0.290), 0.66, (252, 220, 128), 56)
        self._rows: list[dict] = []
        for i in range(self.MAX_ROWS):
            yc = 0.205 - i * self.ROW_H
            r = Entity(parent=self.root, enabled=False)
            _quad(r, (0.0, yc), (0.51, self.ROW_H - 0.014), (22, 26, 38, 242), 51)
            _quad(r, (-0.247, yc), (0.006, self.ROW_H - 0.014), (252, 206, 76, 255), 52)
            title = _txt(r, "", (-0.230, yc + 0.045), 0.68, (255, 224, 128), 56)
            giver = _txt(r, "", (0.245, yc + 0.045), 0.50, (138, 186, 224), 56, origin=(0.5, 0.0))
            desc = _txt(r, "", (-0.230, yc + 0.014), 0.50, (186, 198, 218), 56)
            objs = _txt(r, "", (-0.230, yc - 0.014), 0.52, (214, 232, 212), 56, origin=(-0.5, 0.5))
            self._rows.append({"root": r, "title": title, "giver": giver, "desc": desc, "objs": objs})
        self._empty_title = _txt(self.root, "No active quests", (0.0, 0.10), 0.86, (150, 164, 190), 56, origin=(0, 0))
        self._empty_hint = _txt(
            self.root,
            "Speak with townsfolk and check notice boards for work.",
            (0.0, 0.055), 0.54, (112, 126, 152), 56, origin=(0, 0),
        )
        self._more = _txt(self.root, "", (0.0, -0.350), 0.52, (150, 164, 190), 56, origin=(0, 0))

    def refresh(self, quest_log) -> None:
        quests = quest_log.active() if quest_log is not None else []
        shown = quests[: self.MAX_ROWS]
        self._empty_title.enabled = not shown
        self._empty_hint.enabled = not shown
        for i, row in enumerate(self._rows):
            if i < len(shown):
                q = shown[i]
                row["root"].enabled = True
                row["title"].text = q.title
                row["giver"].text = f"from {q.giver}" if q.giver else ""
                row["desc"].text = (q.description or "")[:62]
                lines = [f"{o.progress_label():>5}  {o.text}"[:60] for o in q.objectives[:3]]
                row["objs"].text = "\n".join(lines)
            else:
                row["root"].enabled = False
        extra = len(quests) - len(shown)
        self._more.text = f"+{extra} more quest(s)" if extra > 0 else ""

    def update(self, mx: float, my: float) -> None:
        return
