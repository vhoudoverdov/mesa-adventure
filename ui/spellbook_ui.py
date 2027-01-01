"""Spellbook window (`L`): a parchment two-page spread with a grid of learned spells on each page.

Each rank starts a new page. Hovering a spell describes it; `1`-`5` put the hovered spell in that
action bar slot, or it can be dragged onto the bar (`ui/spell_bar_ui.py` owns the drag). The window is
shrunk and raised so the bar stays clear below it.
"""
from __future__ import annotations


from ursina import Entity, Text, camera, color, mouse

from assets.magic import SPELL_CATALOG
from core.action_bar import SLOT_KEYS, ActionBar, spell_key
from core.spellbook import Spellbook, magic_required, spell_tier
from ui.padlock_widget import CloseToggleButton
from ui.spell_art import spell_texture
from ui.theme import INK, LEATHER, PARCHMENT, TRIM_BRONZE, TRIM_GOLD, rgb, rgba
from ui.theme import ui_layer as _ui_layer
from ui.theme import wrap_to_width

COLUMNS: int = 4
CELLS_PER_PAGE: int = 16
_CELL_DX: float = 0.128
_CELL_DY: float = 0.118
_PAGE_X: tuple[float, float] = (-0.484, 0.100)  # centre of each page's first column
_GRID_TOP_Y: float = 0.222
_CELL_HALF: float = 0.052
_ARROW_Y: float = -0.370
_ARROW_X: float = 0.500
_SCALE: float = 0.94
_RAISE_Y: float = 0.045
_PIPS: dict[int, str] = {1: "I", 2: "II", 3: "III", 4: "IV"}


def spellbook_pages(book: Spellbook) -> list[tuple[str, list[str]]]:
    """`(rank heading, spell ids)` per page, in the order the pages are turned."""
    pages: list[tuple[str, list[str]]] = []
    by_tier: dict[int, list[str]] = {}
    for sid in book.known_ids():
        by_tier.setdefault(spell_tier(sid), []).append(sid)
    for tier in sorted(by_tier):
        ids = by_tier[tier]
        label = SPELL_CATALOG[ids[0]].rank.label.upper()
        pages.extend((label, ids[i : i + CELLS_PER_PAGE]) for i in range(0, len(ids), CELLS_PER_PAGE))
    return pages


class SpellbookUI:
    """Modal two-page spread over the player's `Spellbook`."""

    def __init__(self, on_changed=None, on_drag=None) -> None:
        self._on_changed = on_changed
        self._on_drag = on_drag
        self.is_open: bool = False
        self.spread: int = 0
        self.hovered: str = ""
        self._book: Spellbook | None = None
        self._bar: ActionBar | None = None
        self._magic: int = 0
        self._built: bool = False
        self.root = Entity(parent=camera.ui, position=(0, _RAISE_Y, 0), scale=_SCALE, enabled=False)

    # --- construction -----------------------------------------------------------------------------
    def _quad(self, order: int, position, scale, col, parent=None, **kwargs) -> Entity:
        return _ui_layer(
            Entity(parent=parent or self.root, model="quad", position=position, scale=scale, color=col, **kwargs), order
        )

    def _text(self, order: int, position, scale: float, rgb_c=INK, *, origin=(0, 0), text: str = "") -> Text:
        return _ui_layer(
            Text(parent=self.root, text=text, origin=origin, position=position, scale=scale, color=rgb(rgb_c), use_tags=False),
            order,
        )

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        self._quad(130, (0, 0, -0.18), (2.4, 1.3), color.rgba32(8, 8, 12, 165), collider="box")
        self._quad(132, (0, 0, -0.20), (1.22, 0.84), rgba(LEATHER, 252))
        self._quad(134, (0, 0, -0.21), (1.16, 0.78), rgba(PARCHMENT, 252))
        self._quad(135, (0, 0.071, -0.22), (0.006, 0.57), rgba(TRIM_BRONZE, 200))  # spine
        self._headings = [self._text(142, (x, 0.335, -0.25), 0.90) for x in (-0.29, 0.29)]
        self._close_btn = CloseToggleButton(
            parent=self.root, position=(0.550, 0.370, -0.27), on_click=self.close, size=0.026, base_order=150
        )

        self._cells: list[dict] = []
        for page in range(2):
            for i in range(CELLS_PER_PAGE):
                x = _PAGE_X[page] + (i % COLUMNS) * _CELL_DX
                y = _GRID_TOP_Y - (i // COLUMNS) * _CELL_DY
                self._cells.append(
                    {
                        "x": x,
                        "y": y,
                        "frame": self._quad(136, (x, y, -0.23), (0.092, 0.092), rgba(TRIM_GOLD, 120)),
                        "icon": self._quad(140, (x, y, -0.25), (0.078, 0.078), color.white),
                        "slot": self._text(146, (x - 0.040, y + 0.036, -0.27), 0.70),
                        "rank": self._text(146, (x + 0.040, y + 0.036, -0.27), 0.55),
                        "uses": self._text(146, (x, y - 0.056, -0.27), 0.55),
                        "sid": "",
                    }
                )

        self._quad(135, (0, -0.232, -0.22), (1.10, 0.004), rgba(TRIM_BRONZE, 200))
        self._info_title = self._text(142, (0, -0.256, -0.25), 0.82)
        self._info_body = self._text(142, (0, -0.305, -0.25), 0.62)
        self._footer = self._text(142, (0, _ARROW_Y, -0.25), 0.60)
        self._arrows = []
        for x, glyph in ((-_ARROW_X, "< prev"), (_ARROW_X, "next >")):
            self._arrows.append(self._text(142, (x, _ARROW_Y, -0.25), 0.66, text=glyph))

    # --- state ------------------------------------------------------------------------------------
    @property
    def spread_count(self) -> int:
        return max(1, (len(spellbook_pages(self._book)) + 1) // 2) if self._book is not None else 1

    def open(self, book: Spellbook, magic: int, bar: ActionBar) -> None:
        self._ensure_built()
        self._book, self._bar = book, bar
        self._magic = int(magic)
        self.hovered = ""
        self.is_open = True
        self.root.enabled = True
        self.refresh()

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.root.enabled = False

    def turn(self, step: int) -> None:
        self.spread = max(0, min(self.spread_count - 1, self.spread + step))
        self.hovered = ""
        self.refresh()

    def assign(self, slot: int, spell_id: str) -> bool:
        if self._book is None or not self._book.knows(spell_id) or not self._bar.assign(slot, spell_key(spell_id)):
            return False
        if self._on_changed is not None:
            self._on_changed()
        self.refresh()
        return True

    # --- drawing ----------------------------------------------------------------------------------
    def refresh(self) -> None:
        if not self.is_open or self._book is None:
            return
        book = self._book
        pages = spellbook_pages(book)
        self.spread = max(0, min(self.spread_count - 1, self.spread))
        shown = pages[self.spread * 2 : self.spread * 2 + 2]
        for page in range(2):
            label, ids = shown[page] if page < len(shown) else ("", [])
            self._headings[page].text = label
            for i in range(CELLS_PER_PAGE):
                cell = self._cells[page * CELLS_PER_PAGE + i]
                sid = ids[i] if i < len(ids) else ""
                cell["sid"] = sid
                for key in ("frame", "icon", "slot", "rank", "uses"):
                    cell[key].enabled = bool(sid)
                if not sid:
                    continue
                entry = book.entry(sid)
                usable = entry.charges > 0 and self._magic >= magic_required(sid)
                cell["icon"].texture = spell_texture(sid)
                cell["icon"].color = color.white if usable else color.rgba32(255, 255, 255, 110)
                slot = self._bar.slot_of(spell_key(sid))
                cell["frame"].color = rgba(TRIM_GOLD, 230 if slot is not None else 70)
                cell["slot"].text = "" if slot is None else SLOT_KEYS[slot]
                cell["rank"].text = _PIPS[spell_tier(sid)]
                cell["uses"].text = f"{entry.charges}/{entry.max_charges}"
        count = self.spread_count
        self._footer.text = f"{self.spread + 1} / {count}"
        self._arrows[0].enabled = self.spread > 0
        self._arrows[1].enabled = self.spread < count - 1
        self._describe()

    def _describe(self) -> None:
        sid, book = self.hovered, self._book
        if not sid or book is None or not book.knows(sid):
            if book is not None and not book.entries:
                self._info_title.text = "The pages are blank."
                self._info_body.text = "Disenchant spell-bearing gear at the Forge to find Spell Pages."
            else:
                self._info_title.text = "Hover a spell to read it"
                self._info_body.text = f"Drag it to the action bar, or press {SLOT_KEYS[0]}-{SLOT_KEYS[-2]} or {SLOT_KEYS[-1]} while pointing at it."
            return
        spell, entry = SPELL_CATALOG[sid], book.entry(sid)
        need = magic_required(sid)
        short = f"  (you have {self._magic})" if self._magic < need else ""
        self._info_title.text = f"{spell.name}  -  {entry.charges}/{entry.max_charges} charges  -  Magic {need}{short}"
        self._info_body.text = wrap_to_width(self._info_body, str(getattr(spell, "description", "") or ""), 1.08)

    # --- input ------------------------------------------------------------------------------------
    def _local_mouse(self) -> tuple[float, float]:
        return (float(mouse.x) - float(self.root.x)) / _SCALE, (float(mouse.y) - float(self.root.y)) / _SCALE

    def spell_at(self, mx: float, my: float) -> str:
        for cell in self._cells:
            if cell["sid"] and abs(mx - cell["x"]) <= _CELL_HALF and abs(my - cell["y"]) <= _CELL_HALF:
                return cell["sid"]
        return ""

    def update(self) -> None:
        if not self.is_open:
            return
        sid = self.spell_at(*self._local_mouse())
        if sid != self.hovered:
            self.hovered = sid
            self._describe()

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "l"):
            self.close()
        elif key in ("scroll up", "left arrow", "a"):
            self.turn(-1)
        elif key in ("scroll down", "right arrow", "d"):
            self.turn(1)
        elif key in SLOT_KEYS:
            self.assign(SLOT_KEYS.index(key), self.hovered)
        elif key == "left mouse down":
            mx, my = self._local_mouse()
            sid = self.spell_at(mx, my)
            if sid:
                if self._on_drag is not None:
                    self._on_drag(sid)
            elif abs(my - _ARROW_Y) <= 0.025 and abs(abs(mx) - _ARROW_X) <= 0.06:
                self.turn(1 if mx > 0 else -1)
        else:
            return False
        return True
