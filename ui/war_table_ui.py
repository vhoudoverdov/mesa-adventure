"""War Table window: the top-down regiment battles played on `core/war_table.py`.

`open(factory)` shows the practice briefing (rules and difficulty); `factory(difficulty)` returns a fresh
`WarTableBattle`. `open_raid(setup)` shows a real raid instead: its stakes, one battle and no rematch. The window
owns no rules: clicks become engine commands, and the engine's `Event`s are queued in `_anim` and played back one
at a time (input waits meanwhile). It never touches the profile, forts or saves; a raid reports through the
`RaidSetup` callbacks, and always settles once begun (closing the window lets the AI finish the battle).

Mouse: click a regiment, then a blue square to move or a red enemy to attack (it walks to the best reachable
square first). Keys: H hold, T special order, Q / E turn, Z undo move, A auto-play, R retreat (raids only),
Esc cancel / close.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ursina import Entity, Text, camera, color, mouse

from core.war_table import (
    COLS,
    DIFFICULTIES,
    GARRISON,
    MAX_ROUNDS,
    MAX_STRENGTH,
    RAIDERS,
    ROWS,
    Cell,
    Event,
    Plan,
    Regiment,
    WarTableAI,
    WarTableBattle,
)
from ui.fort_command_ui import _Button, fit_line, wrap_lines
from ui.padlock_widget import CloseToggleButton
from ui.theme import ui_layer as _ui_layer
from ui.war_table_art import glyph_texture, render_board, to_texture, token_texture

RGB = tuple[int, int, int]

_FRAME: RGB = (58, 38, 24)
_FACE: RGB = (92, 62, 40)
_CARD: RGB = (236, 220, 184)
_INK: RGB = (44, 30, 20)
_INK_SOFT: RGB = (104, 76, 48)
_GOLD: RGB = (252, 214, 110)
_CREAM: RGB = (246, 232, 200)
_BLUE: RGB = (44, 88, 168)
_RED: RGB = (164, 46, 42)
_GREEN: RGB = (46, 120, 70)

_CELL = 0.087
_BOARD_L = -0.655                       # left edge of the board
_BOARD_T = 0.350                        # top edge of the board
_SIDE_X = 0.4475                        # centre of the right-hand column
_SIDE_W = 0.415
_TOKENS = 26
_FLOATS = 10
_LOG_LINES = 5
_DUR: dict[str, float] = {"move": 0.26, "attack": 0.24, "shoot": 0.26, "hit": 0.30, "rout": 0.36, "heal": 0.40, "trap": 0.25,
                          "set_trap": 0.25, "breach": 0.35, "hold": 0.12, "rally": 0.45, "tower": 0.28, "round": 0.55, "end": 0.30}
_AI_BEAT = 0.30
_CONFIRM_S = 5.0                        # how long "press again" stays armed
_TERMS = {"front": "Frontal attack", "flank": "Flank attack", "rear": "Rear attack", "shot": "Shot"}
_SPECIAL_LABEL = {"heal": "Heal", "trap": "Lay trap", "rally": "Rally"}


@dataclass
class RaidSetup:
    """A real raid as the window needs it. `begin` commits, `settle` applies the result and returns report lines,
    `checkpoint` saves progress, `dismiss` runs when the player walks away from the briefing."""

    battle: WarTableBattle
    stakes: list[str]
    begin: Callable[[], bool]
    settle: Callable[[], list[str]]
    checkpoint: Callable[[], None]
    dismiss: Callable[[], None]
    refuge: str = ""                      # where a retreat leads; "" = nowhere to go
    castle: bool = False                  # the battle is for Crownwatch Castle, not for a fort
    words: dict[str, str] = field(default_factory=dict)   # own wording: heading, title, sides, ask, away, lost, stay


class WarTableUI:
    """The War Table window. See the module docstring."""

    _PANEL_W = 1.38
    _PANEL_H = 0.93

    def __init__(self, on_leave: Callable[[], None] | None = None) -> None:
        self._on_leave = on_leave
        self.is_open = False
        self.battle: WarTableBattle | None = None
        self.selected = -1
        self.order_mode = ""                  # "" | "heal" | "trap": the next click picks the special's target
        self.auto_play = False
        self._factory: Callable[[str], WarTableBattle] | None = None
        self._difficulty = "raid"
        self._anim: list[Event] = []
        self._anim_t = 0.0
        self._ai_wait = 0.0
        self._ai_plan: Plan | None = None
        self._hover: Cell | None = None
        self._log_lines: list[str] = []
        self._raid: RaidSetup | None = None
        self._raid_state = ""                 # "" (practice) | "briefing" | "fighting" | "settled"
        self._raid_notes: list[str] = []
        self._confirm = ""                    # order waiting for a second press: "retreat" | "leave"
        self._confirm_t = 0.0
        self._built = False
        self.root = Entity(parent=camera.ui, enabled=False)

    # --- build ----------------------------------------------------------------------------------------------
    def _quad(self, parent: Entity, x: float, y: float, w: float, h: float, rgb: RGB, order: int, a: int = 255) -> Entity:
        return _ui_layer(Entity(parent=parent, model="quad", position=(x, y, -0.2), scale=(w, h),
                                color=color.rgba32(*rgb, a)), order)

    def _label(self, parent: Entity, x: float, y: float, s: float, rgb: RGB, order: int, origin=(-0.5, 0), txt: str = "") -> Text:
        return _ui_layer(Text(parent=parent, text=txt, origin=origin, position=(x, y, -0.25), scale=s,
                              color=color.rgb32(*rgb), use_tags=False), order)

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        r = self.root
        _ui_layer(Entity(parent=r, model="quad", collider="box", position=(0, 0, -0.1), scale=(2.4, 1.2),
                         color=color.rgba32(8, 8, 12, 190)), 160)
        hw, hh = self._PANEL_W / 2, self._PANEL_H / 2
        self._quad(r, 0, 0, self._PANEL_W, self._PANEL_H, _FRAME, 161)
        self._quad(r, 0, -0.022, self._PANEL_W - 0.024, self._PANEL_H - 0.066, _FACE, 162)
        self._title = self._label(r, -hw + 0.03, hh - 0.027, 0.86, _GOLD, 164)
        self._close_btn = CloseToggleButton(parent=r, position=(hw - 0.032, hh - 0.027, -0.27), on_click=self.leave,
                                            size=0.030, base_order=166)
        self._b_retreat = _Button(r, hw - 0.190, hh - 0.027, 0.240, 0.036, "Sound the retreat [R]", self.order_retreat,
                                  _RED, order=165, text_scale=0.56)

        # Army balance and round pips above the board
        bw = COLS * _CELL
        ty = _BOARD_T + 0.027
        self._bal_l = _BOARD_L + 0.105
        self._bal_w = bw - 0.21
        self._label(r, _BOARD_L, ty, 0.60, (150, 190, 246), 164, txt="Garrison")
        self._label(r, _BOARD_L + bw, ty, 0.60, (250, 150, 130), 164, (0.5, 0), "Raiders")
        self._quad(r, self._bal_l + self._bal_w / 2, ty, self._bal_w + 0.008, 0.026, (30, 20, 14), 163)
        self._quad(r, self._bal_l + self._bal_w / 2, ty, self._bal_w, 0.018, _RED, 164)
        self._bal_fill = _ui_layer(Entity(parent=r, model="quad", origin=(-0.5, 0), position=(self._bal_l, ty, -0.21),
                                          scale=(self._bal_w / 2, 0.018), color=color.rgb32(*_BLUE)), 165)

        # Board, highlights, tokens and floating numbers
        self._quad(r, _BOARD_L + bw / 2, _BOARD_T - ROWS * _CELL / 2, bw + 0.012, ROWS * _CELL + 0.012, (30, 20, 14), 163)
        self._board = _ui_layer(Entity(parent=r, model="quad", position=(_BOARD_L + bw / 2, _BOARD_T - ROWS * _CELL / 2, -0.2),
                                       scale=(bw, ROWS * _CELL), color=color.white), 164)
        self._marks: dict[Cell, Entity] = {}
        for c in range(COLS):
            for row in range(ROWS):
                x, y = self._xy((c, row))
                m = self._quad(r, x, y, _CELL * 0.985, _CELL * 0.985, _BLUE, 165)
                m.enabled = False
                self._marks[(c, row)] = m
        self._cursor = [self._quad(r, 0, 0, 1, 1, _GOLD, 176) for _ in range(4)]
        self._tokens = []
        for _ in range(_TOKENS):
            t = _ui_layer(Entity(parent=r, model="quad", position=(0, 0, -0.22), scale=(_CELL * 0.90, _CELL * 0.90),
                                 color=color.white, enabled=False), 168)
            self._tokens.append(t)
        self._bolt = self._quad(r, 0, 0, 0.018, 0.018, _GOLD, 177)
        self._bolt.enabled = False
        self._floats: list[dict[str, Any]] = []
        for _ in range(_FLOATS):
            back = self._label(r, 0, 0, 1.15, (24, 14, 10), 178, (0, 0))
            txt = self._label(r, 0, 0, 1.15, (255, 96, 72), 179, (0, 0))
            back.enabled = txt.enabled = False
            self._floats.append({"back": back, "txt": txt, "t": 0.0})
        self._hint = self._label(r, _BOARD_L, -hh + 0.040, 0.58, _CREAM, 164)

        self._build_side()
        self._build_overlay()

    def _build_side(self) -> None:
        r = self.root
        lx = _SIDE_X - _SIDE_W / 2 + 0.015
        # Round pips (up to 10 for Assault / Grand Siege)
        self._turn = self._label(r, _SIDE_X - _SIDE_W / 2, 0.377, 0.64, _GOLD, 164)
        self._pips = [self._quad(r, _SIDE_X + _SIDE_W / 2 - 0.012 - (10 - 1 - i) * 0.018, 0.377, 0.014, 0.014,
                                 (60, 42, 28), 164) for i in range(10)]
        # Regiment card
        self._quad(r, _SIDE_X, 0.221, _SIDE_W, 0.258, _CARD, 163)
        self._card_strip = self._quad(r, _SIDE_X, 0.346, _SIDE_W, 0.008, _BLUE, 164)
        self._portrait = _ui_layer(Entity(parent=r, model="quad", position=(lx + 0.054, 0.276, -0.22), scale=(0.112, 0.112),
                                          color=color.white), 165)
        tx = lx + 0.125
        self._c_name = self._label(r, tx, 0.318, 0.66, _INK, 165)
        self._c_class = self._label(r, tx, 0.290, 0.54, _INK_SOFT, 165)
        self._stat_rows = []
        for i, (glyph, rgb) in enumerate((("heart", (196, 44, 48)), ("flag", (150, 104, 30)))):
            y = 0.262 - i * 0.026
            self._icon(tx + 0.009, y, glyph, rgb)
            self._quad(r, tx + 0.105, y, 0.160, 0.014, (120, 100, 78), 164)
            fill = _ui_layer(Entity(parent=r, model="quad", origin=(-0.5, 0), position=(tx + 0.025, y, -0.21),
                                    scale=(0.16, 0.014), color=color.rgb32(*rgb)), 165)
            self._stat_rows.append((fill, self._label(r, tx + 0.193, y, 0.52, _INK, 165)))
        self._nums = []
        for i, (glyph, rgb) in enumerate((("sword", (120, 74, 40)), ("shield", (70, 88, 124)), ("boot", (110, 80, 50)),
                                          ("bow", (56, 112, 58)))):
            x = lx + 0.012 + i * 0.098
            self._icon(x, 0.194, glyph, rgb, 0.022)
            self._nums.append(self._label(r, x + 0.019, 0.194, 0.62, _INK, 165))
        self._c_hint = self._label(r, lx, 0.172, 0.52, _INK_SOFT, 165, (-0.5, 0.5))
        # Preview card
        self._quad(r, _SIDE_X, 0.018, _SIDE_W, 0.130, (250, 238, 210), 163)
        self._p_title = self._label(r, lx, 0.066, 0.64, _INK, 165)
        self._p_lines = [self._label(r, lx, 0.040 - i * 0.025, 0.56, _INK_SOFT, 165) for i in range(3)]
        # Orders
        half = (_SIDE_W - 0.010) / 2
        xl, xr = _SIDE_X - half / 2 - 0.005, _SIDE_X + half / 2 + 0.005
        self._b_hold = _Button(r, xl, -0.078, half, 0.040, "Hold [H]", self.order_hold, _BLUE, order=165)
        self._b_special = _Button(r, xr, -0.078, half, 0.040, "", self.order_special, (128, 74, 150), order=165)
        self._b_left = _Button(r, xl, -0.124, half, 0.040, "Turn left [Q]", lambda: self.order_turn(-1), (120, 92, 56), order=165)
        self._b_right = _Button(r, xr, -0.124, half, 0.040, "Turn right [E]", lambda: self.order_turn(1), (120, 92, 56), order=165)
        self._b_undo = _Button(r, xl, -0.170, half, 0.040, "Undo move [Z]", self.order_undo, (120, 92, 56), order=165)
        self._b_auto = _Button(r, xr, -0.170, half, 0.040, "Auto-play [A]", self.toggle_auto, _GREEN, order=165)
        # Battle log
        self._quad(r, _SIDE_X, -0.302, _SIDE_W, 0.200, (52, 34, 22), 163)
        self._label(r, lx, -0.218, 0.56, _GOLD, 165, txt="Battle log")
        self._log = [self._label(r, lx, -0.246 - i * 0.030, 0.52, _CREAM, 165) for i in range(_LOG_LINES)]

    def _icon(self, x: float, y: float, glyph: str, rgb: RGB, size: float = 0.018) -> Entity:
        return _ui_layer(Entity(parent=self.root, model="quad", texture=glyph_texture(glyph, rgb), position=(x, y, -0.22),
                                scale=(size, size), color=color.white), 165)

    def _build_overlay(self) -> None:
        """Briefing before the battle and the result banner after it (same card, over the board)."""
        self._over = o = Entity(parent=self.root, enabled=False)
        cx, cy = _BOARD_L + COLS * _CELL / 2, _BOARD_T - ROWS * _CELL / 2
        self._quad(o, cx, cy, COLS * _CELL, ROWS * _CELL, (14, 10, 8), 180, 150)
        self._quad(o, cx, cy, 0.716, 0.516, (150, 108, 52), 181)
        self._quad(o, cx, cy, 0.70, 0.50, _CARD, 182)
        self._o_head = self._quad(o, cx, cy + 0.215, 0.70, 0.070, _BLUE, 183)
        self._o_title = self._label(o, cx, cy + 0.215, 1.05, _GOLD, 184, (0, 0))
        self._o_sub = self._label(o, cx, cy + 0.155, 0.62, _INK_SOFT, 184, (0, 0))
        self._o_lines = [self._label(o, cx - 0.32, cy + 0.108 - i * 0.034, 0.58, _INK, 184) for i in range(6)]
        self._o_pick = self._label(o, cx, cy - 0.112, 0.62, _INK, 184, (0, 0), "Choose the raiders' strength")
        self._o_btns = []
        cols = {"drill": _GREEN, "raid": (176, 112, 36), "siege": _RED}
        for i, (did, (name, _m)) in enumerate(DIFFICULTIES.items()):
            self._o_btns.append(_Button(o, cx + (i - 1) * 0.215, cy - 0.170, 0.200, 0.054, name,
                                        (lambda d=did: self.start(d)), cols[did], order=183, text_scale=0.80))
        self._o_go = _Button(o, cx - 0.115, cy - 0.170, 0.215, 0.054, "Take command", self.begin_raid, _RED, order=183,
                             text_scale=0.80)
        self._o_away = _Button(o, cx + 0.115, cy - 0.170, 0.215, 0.054, "Not now", self.leave, (120, 92, 56), order=183,
                               text_scale=0.80)
        self._o_foot = self._label(o, cx, cy - 0.222, 0.54, _INK_SOFT, 184, (0, 0), "Practice only: no coin, troops or forts are at risk.")

    # --- geometry -------------------------------------------------------------------------------------------
    @staticmethod
    def _xy(cell: Cell) -> tuple[float, float]:
        return _BOARD_L + (cell[0] + 0.5) * _CELL, _BOARD_T - (cell[1] + 0.5) * _CELL

    @staticmethod
    def cell_at(x: float, y: float) -> Cell | None:
        """Board square under a `camera.ui` point."""
        c, r = (x - _BOARD_L) / _CELL, (_BOARD_T - y) / _CELL
        return (int(c), int(r)) if 0 <= c < COLS and 0 <= r < ROWS else None

    # --- lifecycle ------------------------------------------------------------------------------------------
    def open(self, factory: Callable[[str], WarTableBattle]) -> None:
        self._ensure_built()
        self._factory = factory
        self._raid, self._raid_state = None, ""
        self.is_open = True
        self.root.enabled = True
        self._load(factory(self._difficulty))
        self._show_briefing()

    def open_raid(self, setup: RaidSetup) -> None:
        """Show the briefing of a real raid."""
        self._ensure_built()
        self._factory = None
        self._raid, self._raid_state, self._raid_notes = setup, "briefing", []
        self.is_open = True
        self.root.enabled = True
        self._load(setup.battle)
        self._show_briefing()

    def begin_raid(self) -> None:
        """The player takes command: from here the battle counts."""
        if self._raid is None or self._raid_state != "briefing":
            return
        if not self._raid.begin():
            self.leave()
            return
        self._raid_state = "fighting"
        self._over.enabled = False
        self.refresh()

    def _settle_raid(self) -> None:
        """Apply the raid's result exactly once."""
        if self._raid is not None and self._raid_state == "fighting":
            self._raid_state = "settled"
            self._raid_notes = self._raid.settle()

    def close(self) -> None:
        if self._raid is not None and self._raid_state == "briefing":
            self._raid.dismiss()
        self._settle_raid()
        self._raid, self._raid_state = None, ""
        self.is_open = False
        self.battle = None
        self._anim.clear()
        self.root.enabled = False

    def _confirmed(self, what: str, warning: str) -> bool:
        """True on the second request within `_CONFIRM_S`; the first only shows `warning`."""
        if self._confirm == what and self._confirm_t > 0.0:
            self._confirm = ""
            return True
        self._confirm, self._confirm_t = what, _CONFIRM_S
        self._set_hint(warning)
        return False

    def leave(self) -> None:
        """The player closed the window (zone changes call `close` directly)."""
        if not self.is_open:
            return
        if self._raid_state == "fighting" and self.battle is not None:
            if not self.battle.finished:
                if not self._confirmed("leave", "Leave the table? Your captains will finish the battle. Press again to go."):
                    return
                WarTableAI.play_out(self.battle)
            self._anim.clear()
            self.battle.pop_events()
            self.refresh()
            self._show_result()
            return
        self.close()
        if self._on_leave is not None:
            self._on_leave()

    def start(self, difficulty: str) -> None:
        if self._factory is None:
            return
        self._difficulty = difficulty
        self._load(self._factory(difficulty))
        self._over.enabled = False
        self.refresh()

    def _load(self, battle: WarTableBattle) -> None:
        self.battle = battle
        self.selected, self.order_mode, self.auto_play = -1, "", False
        self._confirm = ""
        self._anim.clear()
        self._ai_plan, self._ai_wait, self._hover = None, _AI_BEAT, None
        self._log_lines = []
        self._bolt.enabled = False
        for f in self._floats:
            f["t"] = 0.0
            f["back"].enabled = f["txt"].enabled = False
        self._title.text = self._word("heading", f"{'Raid on' if self._raid is not None else 'War Table:'} {battle.site_name}")
        self._redraw_board()
        self.refresh()

    def _word(self, key: str, default: str) -> str:
        return self._raid.words.get(key, default) if self._raid is not None else default

    def _show_briefing(self) -> None:
        b = self.battle
        assert b is not None
        self._over.enabled = True
        self._show_overlay_buttons()
        castle = self._raid is not None and self._raid.castle
        self._o_sub.text = fit_line(
            self._o_sub, self._word("sides", f"{'The castle guard' if castle else f'Tier {b.tier} fort'} against {b.band_label}"), 0.66)
        if self._raid is not None:
            self._o_head.color = color.rgb32(*_RED)
            self._o_title.text = self._word("title", "Raiders Are at the Gates!" if castle else "Your Fort Is Under Attack!")
            self._fill_lines(self._raid.stakes)
            self._o_pick.text = self._word("ask", "Will you command the defence?")
            self._o_foot.text = self._word("away", "Not now: the raid goes on without you.")
            return
        self._o_head.color = color.rgb32(*_BLUE)
        self._o_title.text = "Practice Battle"
        self._o_foot.text = "Practice only: no coin, troops or forts are at risk."
        for t, line in zip(self._o_lines, (
            "Hold the fort for 8 rounds, or rout the raiders.",
            "Lose if raiders end a round on the starred keep.",
            "Click a regiment, then a blue square or a red enemy.",
            "Gold arrow = facing. Hit flanks and rears for more damage.",
            "Green pips = strength. White flag = shaken, hits weaker.",
            "No dice: the preview shows exactly what will happen.",
        )):
            t.text = line
        self._o_pick.text = "Choose the raiders' strength"

    def _show_overlay_buttons(self) -> None:
        """Difficulty buttons for practice; command / dismiss for a raid."""
        raid = self._raid is not None
        for btn in self._o_btns:
            btn.show(not raid)
        self._o_go.show(raid and self._raid_state == "briefing")
        self._o_away.show(raid)
        briefing = self._raid_state == "briefing"
        self._o_away.label("Not now" if briefing else "Continue")
        self._o_away.move(_BOARD_L + COLS * _CELL / 2 + (0.115 if briefing else 0.0), float(self._o_away.bg.y))

    def _fill_lines(self, lines: list[str]) -> None:
        for i, t in enumerate(self._o_lines):
            t.text = fit_line(t, lines[i], 0.64) if i < len(lines) else ""

    def _show_result(self) -> None:
        self._settle_raid()
        b = self.battle
        assert b is not None
        won = b.winner == GARRISON
        self._over.enabled = True
        self._show_overlay_buttons()
        self._o_head.color = color.rgb32(*(_BLUE if won else _RED))
        self._o_title.text = "Victory!" if won else self._word(
            "lost", "Assault Repulsed" if b.is_assault else "The Castle Was Sacked" if b.difficulty == "castle" else "The Fort Has Fallen")
        self._o_sub.text = b.reason
        ours, foes = [u for u in b.units if u.side == GARRISON], [u for u in b.units if u.side == RAIDERS]
        kept = [u for u in ours if not u.routed]
        best = max(kept or ours, key=lambda u: (u.strength, u.cls.points))
        lines = [f"Rounds fought: {b.round} of {b.max_rounds}",
                 f"Regiments standing: {len(kept)} of {len(ours)}",
                 f"Raider regiments routed: {sum(u.routed for u in foes)} of {len(foes)}",
                 f"{'Strongest survivor' if kept else 'Last to stand'}: {best.name}"]
        if self._raid is not None:
            self._fill_lines(lines[1:3] + self._raid_notes)
            self._o_pick.text = ""
            self._o_foot.text = "The Chronicle has recorded this battle."
            return
        self._fill_lines(lines)
        self._o_pick.text = "Fight again?"

    # --- input ----------------------------------------------------------------------------------------------
    def is_pointer_over(self) -> bool:
        return self.is_open

    @property
    def busy(self) -> bool:
        """True while the player cannot give orders."""
        b = self.battle
        return b is None or b.finished or bool(self._anim) or b.side != GARRISON or self.auto_play or self._over.enabled

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key == "escape":
            if self._over.enabled or self.battle is None or (self.selected < 0 and not self.order_mode):
                self.leave()
            else:
                self._cancel()
            return True
        if key == "right mouse down":
            self._cancel()
        elif key == "left mouse down":
            cell = self.cell_at(float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y))
            if cell is not None:
                self.click_cell(cell)
        elif key == "h":
            self.order_hold()
        elif key == "t":
            self.order_special()
        elif key in ("q", "e"):
            self.order_turn(-1 if key == "q" else 1)
        elif key == "z":
            self.order_undo()
        elif key == "a":
            self.toggle_auto()
        elif key == "r":
            self.order_retreat()
        return True

    def _cancel(self) -> None:
        """Step back once: special order, then an unfinished move, then the selection."""
        if self.busy:
            return
        if self.order_mode:
            self.order_mode = ""
        elif self.battle is not None and self.battle.can_undo():
            self.order_undo()
            return
        elif self.battle is not None and self.battle.active < 0:
            self.selected = -1
        self.refresh()

    def _sel(self) -> Regiment | None:
        b = self.battle
        if b is None or self.selected < 0:
            return None
        u = b.units[self.selected]
        return None if u.routed or u.acted or u.side != GARRISON else u

    def click_cell(self, cell: Cell) -> None:
        """Select, move, attack or aim a special order, depending on what is on the square."""
        b = self.battle
        if b is None or self.busy:
            return
        u, there = self._sel(), b.at(cell)
        if u is not None and self.order_mode:
            mode, self.order_mode = self.order_mode, ""
            if mode == "heal" and there is not None:
                b.heal(u.uid, there.uid)
            elif mode == "trap":
                b.lay_trap(u.uid, cell)
            self._after_command()
            return
        if there is not None and there.side == GARRISON:
            if b.active < 0 and not there.acted:
                self.selected = there.uid
            self.refresh()
            return
        if u is None:
            return
        if there is not None:
            found = b.best_approach(u, there)
            if found is None:
                self._set_hint(f"{u.name} cannot reach {there.name} this turn.")
                return
            if found[0] != u.cell:
                b.move(u.uid, found[0])
            b.attack(u.uid, there.uid)
        elif cell in b.wall_targets(u):
            b.batter_wall(u.uid, cell)
        elif not b.move(u.uid, cell):
            return
        self._after_command()

    def order_hold(self) -> None:
        u = self._sel()
        if u is not None and not self.busy and self.battle is not None:
            self.battle.hold(u.uid)
            self._after_command()

    def order_special(self) -> None:
        u, b = self._sel(), self.battle
        if u is None or b is None or self.busy or not u.cls.special:
            return
        if u.uses <= 0:
            self._set_hint(f"{u.name} has no uses left this battle.")
        elif u.cls.special == "rally":
            b.rally(u.uid)
            self._after_command()
        elif self.order_mode:
            self.order_mode = ""
            self.refresh()
        elif not (b.heal_targets(u) if u.cls.special == "heal" else b.trap_cells(u)):
            self._set_hint("Nobody next to them needs healing." if u.cls.special == "heal" else "No free square next to them.")
        else:
            self.order_mode = u.cls.special
            self.refresh()

    def order_turn(self, step: int) -> None:
        u = self._sel()
        if u is not None and not self.busy and self.battle is not None:
            self.battle.turn(u.uid, u.facing + step)
            self.refresh()

    def order_undo(self) -> None:
        if not self.busy and self.battle is not None and self.battle.undo_move():
            self._after_command()

    def order_retreat(self) -> None:
        """Raids only: abandon the fort so that surviving regiments reach another one."""
        b = self.battle
        if self._raid is None or self._raid_state != "fighting" or b is None or b.finished or self._anim:
            return
        if not self._raid.refuge:
            self._set_hint(self._word("stay", "The castle guard will not leave its walls." if self._raid.castle
                                      else "You hold no other fort with room to fall back to."))
        elif self._confirmed("retreat", f"Abandon the fort and fall back to {self._raid.refuge}? Press R again."):
            b.retreat()
            self._after_command()

    def toggle_auto(self) -> None:
        """Let the AI command the garrison too (press again to take back control)."""
        if self.battle is None or self.battle.finished or self._over.enabled:
            return
        self.auto_play = not self.auto_play
        self.order_mode = ""
        if self.battle.active < 0:
            self.selected = -1
        self.refresh()

    # --- playback -------------------------------------------------------------------------------------------
    def _after_command(self) -> None:
        b = self.battle
        if b is None:
            return
        if b.active < 0 and (self.selected < 0 or b.units[self.selected].acted or b.units[self.selected].routed):
            self.selected = -1
        self._confirm = ""
        fresh = b.pop_events()
        self._anim.extend(fresh)
        if self._raid is not None and self._raid_state == "fighting" and any(e.kind == "round" for e in fresh):
            self._raid.checkpoint()
        self._anim_t = 0.0
        self._ai_plan, self._ai_wait = None, _AI_BEAT
        if self._anim:
            self._begin(self._anim[0])
        self._draw_marks()
        self._draw_side()

    def update(self, dt: float) -> None:
        if not self.is_open or self.battle is None:
            return
        self._tick_floats(dt)
        self._confirm_t = max(0.0, self._confirm_t - dt)
        if self._anim:
            self._tick_anim(dt)
        elif not self._over.enabled:
            b = self.battle
            if b.finished:
                self._show_result()
            elif b.side == RAIDERS or self.auto_play:
                self._tick_ai(dt)
        hover = self.cell_at(float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y))
        if hover != self._hover:
            self.set_hover(hover)

    def _tick_ai(self, dt: float) -> None:
        b = self.battle
        assert b is not None
        if self._ai_plan is None:                      # show who is about to act, then act
            self._ai_plan = WarTableAI.plan(b)
            self._ai_wait = _AI_BEAT
            if self._ai_plan is not None:
                self._place_cursor(b.units[self._ai_plan.uid].cell)
            return
        self._ai_wait -= dt
        if self._ai_wait <= 0.0:
            WarTableAI.execute(b, self._ai_plan)
            self._after_command()

    def _tick_anim(self, dt: float) -> None:
        ev = self._anim[0]
        dur = _DUR.get(ev.kind, 0.2)
        self._anim_t += dt
        k = min(1.0, self._anim_t / dur)
        self._pose(ev, k)
        if k < 1.0:
            return
        self._anim.pop(0)
        self._anim_t = 0.0
        self._bolt.enabled = False
        if self._anim:
            self._begin(self._anim[0])
        else:
            self.refresh()

    def _begin(self, ev: Event) -> None:
        """One-off effects when an event starts playing."""
        b = self.battle
        assert b is not None
        if ev.text:
            self._log_lines = (self._log_lines + [ev.text])[-_LOG_LINES:]
            self._draw_log()
        if ev.kind in ("move", "attack", "shoot"):
            self._place_cursor(None)
        if ev.kind == "hit":
            u = b.units[ev.uid]
            self._float(self._token_xy(ev.uid), f"-{ev.amount}", (255, 244, 190))
            self._tokens[ev.uid].texture = token_texture(u)
        elif ev.kind == "heal":
            self._float(self._token_xy(ev.target), f"+{ev.amount}", (132, 240, 120))
            self._tokens[ev.target].texture = token_texture(b.units[ev.target])
        elif ev.kind == "rout":
            self._float(self._token_xy(ev.uid), "Routed!", (255, 226, 120))
        elif ev.kind == "rally":
            self._float(self._token_xy(ev.uid), "Rally!", (150, 200, 255))
        elif ev.kind in ("breach", "set_trap", "trap"):
            self._redraw_board()
            if ev.kind == "breach":
                self._float(self._xy(ev.cells[0]), "Breach!" if ev.amount else "Crack!", (255, 200, 110))
        elif ev.kind == "round":
            self._float((_BOARD_L + COLS * _CELL / 2, _BOARD_T - ROWS * _CELL / 2), ev.text, _GOLD)

    def _token_xy(self, uid: int) -> tuple[float, float]:
        return float(self._tokens[uid].x), float(self._tokens[uid].y)

    def _pose(self, ev: Event, k: float) -> None:
        """Place the pieces an event moves at progress `k` (0..1)."""
        b = self.battle
        assert b is not None
        if ev.kind == "move" and len(ev.cells) > 1:
            f = k * (len(ev.cells) - 1)
            i = min(len(ev.cells) - 2, int(f))
            (x0, y0), (x1, y1) = self._xy(ev.cells[i]), self._xy(ev.cells[i + 1])
            t = self._tokens[ev.uid]
            t.x, t.y = x0 + (x1 - x0) * (f - i), y0 + (y1 - y0) * (f - i)
        elif ev.kind == "attack":
            (x0, y0), (x1, y1) = self._xy(b.units[ev.uid].cell), self._xy(b.units[ev.target].cell)
            push = 0.45 * (1.0 - abs(2.0 * k - 1.0))
            t = self._tokens[ev.uid]
            t.x, t.y = x0 + (x1 - x0) * push, y0 + (y1 - y0) * push
        elif ev.kind in ("shoot", "tower"):
            start = self._xy(ev.cells[0]) if ev.kind == "tower" else self._xy(b.units[ev.uid].cell)
            end = self._xy(b.units[ev.target].cell)
            self._bolt.enabled = True
            self._bolt.x, self._bolt.y = start[0] + (end[0] - start[0]) * k, start[1] + (end[1] - start[1]) * k
        elif ev.kind == "hit":
            t = self._tokens[ev.uid]
            x, _y = self._xy(b.units[ev.uid].cell)
            t.x = x + (0.006 if int(k * 8) % 2 else -0.006) * (1.0 - k)
        elif ev.kind == "rout":
            t = self._tokens[ev.uid]
            x, _y = self._xy(b.units[ev.uid].cell)
            t.x = x + (-0.05 if b.units[ev.uid].side == GARRISON else 0.05) * k
            t.color = color.rgba32(255, 255, 255, int(255 * (1.0 - k)))
            if k >= 1.0:
                t.enabled = False

    def _float(self, at: tuple[float, float], text: str, rgb: RGB) -> None:
        f = min(self._floats, key=lambda e: e["t"])
        f["t"] = 0.9
        f["txt"].text = f["back"].text = text
        f["txt"].color = color.rgb32(*rgb)
        f["txt"].position = (at[0], at[1] + 0.02, -0.3)
        f["back"].position = (at[0] + 0.002, at[1] + 0.0175, -0.3)
        f["txt"].enabled = f["back"].enabled = True

    def _tick_floats(self, dt: float) -> None:
        for f in self._floats:
            if f["t"] <= 0.0:
                continue
            f["t"] -= dt
            f["txt"].y += dt * 0.05
            f["back"].y += dt * 0.05
            if f["t"] <= 0.0:
                f["txt"].enabled = f["back"].enabled = False

    # --- draw -----------------------------------------------------------------------------------------------
    def _redraw_board(self) -> None:
        if self.battle is not None:
            old = self._board.texture
            self._board.texture = to_texture(render_board(self.battle), "war_table_board")
            if old is not None and getattr(old, "_texture", None) is not None:
                old._texture.releaseAll()

    def refresh(self) -> None:
        """Redraw everything from the engine state."""
        b = self.battle
        if b is None:
            return
        for i, t in enumerate(self._tokens):
            u = b.units[i] if i < len(b.units) else None
            t.enabled = u is not None and not u.routed
            if u is not None and not u.routed:
                t.color = color.white
                t.texture = token_texture(u)
                t.x, t.y = self._xy(u.cell)
        self._draw_marks()
        self._draw_side()
        self._draw_log()

    def _place_cursor(self, cell: Cell | None) -> None:
        """Gold frame around the active regiment."""
        for q in self._cursor:
            q.enabled = cell is not None
        if cell is None:
            return
        x, y = self._xy(cell)
        h, t = _CELL / 2, 0.005
        for q, (dx, dy, w, hh) in zip(self._cursor, ((0, h, _CELL + t, t), (0, -h, _CELL + t, t), (-h, 0, t, _CELL + t), (h, 0, t, _CELL + t))):
            q.position = (x + dx, y + dy, -0.24)
            q.scale = (w, hh)

    def _mark(self, cell: Cell, rgb: RGB, a: int) -> None:
        m = self._marks[cell]
        m.enabled = True
        m.color = color.rgba32(*rgb, a)

    def _draw_marks(self) -> None:
        for m in self._marks.values():
            m.enabled = False
        b, u = self.battle, self._sel()
        self._place_cursor(u.cell if u is not None else None)
        for t in self._tokens:
            t.color = color.white if not self._anim else t.color
        if b is None or self.busy:
            if b is not None and not b.finished and not self._over.enabled:
                self._set_hint("Your captains command the garrison. Press A to take over." if self.auto_play
                               else "The raiders are moving..." if b.side == RAIDERS else "")
            elif b is not None:
                self._set_hint("")
            return
        if u is None:
            for f in b.ready():
                self._mark(f.cell, _GOLD, 170)
            self._set_hint("Choose a regiment to command. Greyed ones have already acted.")
            return
        if self.order_mode:
            cells = [f.cell for f in b.heal_targets(u)] if self.order_mode == "heal" else b.trap_cells(u)
            for c in cells:
                self._mark(c, (90, 220, 110), 210)
            self._set_hint("Click a green square, or press Esc to cancel.")
            return
        for c in b.reachable(u):
            if c != u.cell:
                self._mark(c, (70, 140, 250), 130)
        foes = 0
        for e in b.enemies(u):
            if b.best_approach(u, e) is not None:
                self._mark(e.cell, (255, 50, 40), 255)
                self._tokens[e.uid].color = color.rgb32(255, 196, 186)
                foes += 1
        for w in b.wall_targets(u):
            self._mark(w, (235, 130, 50), 210)
            foes += 1
        if b.active == u.uid:
            self._set_hint("Attack, turn or hold to finish this regiment's turn." if foes else "Turn if you like, then hold to finish.")
        else:
            self._set_hint("Blue squares: move. Red enemies: charge or shoot. H: hold the line.")

    def _set_hint(self, text: str) -> None:
        self._hint.text = fit_line(self._hint, text, COLS * _CELL)

    def set_hover(self, cell: Cell | None) -> None:
        self._hover = cell
        if self.battle is not None and not self._over.enabled:
            self._draw_side()

    def _draw_side(self) -> None:
        b = self.battle
        if b is None:
            return
        ours = sum(u.strength for u in b.alive(GARRISON))
        foes = sum(u.strength for u in b.alive(RAIDERS))
        self._bal_fill.scale_x = max(0.001, self._bal_w * ours / max(1, ours + foes))
        whose = "Battle over" if b.finished else "Auto-play" if self.auto_play else "Your turn" if b.side == GARRISON else "Raiders' turn"
        self._turn.text = f"Round {b.round}: {whose}"
        for i, p in enumerate(self._pips):
            p.enabled = i < b.max_rounds
            p.color = color.rgb32(*((252, 214, 110) if i < b.round else (60, 42, 28)))
        u = self._sel()
        over = b.at(self._hover) if self._hover is not None else None
        self._draw_card(over or u)
        self._draw_preview(u, over)
        live = u is not None and not self.busy
        self._b_hold.set_active(live)
        self._b_left.set_active(live)
        self._b_right.set_active(live)
        self._b_undo.set_active(live and b.can_undo())
        self._b_auto.label("Take command [A]" if self.auto_play else "Auto-play [A]")
        self._b_retreat.show(self._raid_state == "fighting" and not b.finished)
        special = u.cls.special if u is not None else ""
        self._b_special.show(bool(special))
        if u is not None and special:
            self._b_special.label(f"{_SPECIAL_LABEL[special]} [T] x{u.uses}")
            self._b_special.set_active(live and u.uses > 0)

    def _draw_card(self, u: Regiment | None) -> None:
        shown = u is not None
        self._portrait.enabled = shown
        for fill, num in self._stat_rows:
            fill.enabled = shown
            num.text = ""
        if u is None:
            self._c_name.text = self._c_class.text = ""
            self._c_hint.text = wrap_lines(self._c_hint, "Point at a regiment to see its strength, nerve and role.", _SIDE_W - 0.03, 2)
            for n in self._nums:
                n.text = "-"
            return
        ours = u.side == GARRISON
        self._card_strip.color = color.rgb32(*(_BLUE if ours else _RED))
        self._portrait.texture = token_texture(u)
        stars = " **" if u.vet >= 2 else (" *" if u.vet == 1 else "")
        self._c_name.text = fit_line(self._c_name, f"{u.name}{stars}", 0.255)
        state = "shaken" if u.shaken else "braced" if u.braced else "steady"
        self._c_class.text = f"{u.cls.label}, {state}"
        for (fill, num), v, top in zip(self._stat_rows, (u.strength, u.nerve), (MAX_STRENGTH, u.max_nerve)):
            fill.scale_x = max(0.001, 0.16 * v / max(1, top))
            num.text = f"{v}/{top}"
        atk_v = u.cls.attack + (1 if u.vet >= 1 else 0)
        arm_v = u.cls.armor + u.cls.shield + (1 if u.vet >= 2 else 0)
        shot_v = (u.cls.shot + (1 if u.vet >= 1 else 0)) if u.cls.shot else "-"
        for n, v in zip(self._nums, (atk_v, arm_v, u.cls.move, shot_v)):
            n.text = str(v)
        self._c_hint.text = wrap_lines(self._c_hint, u.cls.hint, _SIDE_W - 0.03, 2)

    def _draw_preview(self, u: Regiment | None, over: Regiment | None) -> None:
        b = self.battle
        assert b is not None
        title, lines = "", ["", "", ""]
        if u is not None and over is not None and over.side != u.side and not self.busy:
            found = b.best_approach(u, over)
            if found is None:
                title, lines[0] = "Out of reach", "Move closer this turn, strike next turn."
            else:
                cell, pv = found
                title = _TERMS[pv.angle]
                lines[0] = f"{over.name}: -{pv.damage} strength, -{pv.nerve_loss} nerve"
                lines[1] = f"You: -{pv.counter} strength, -{pv.counter_nerve} nerve" if pv.counter else "You take no damage back."
                lines[2] = ("They will rout!" if pv.routs else "Your regiment would rout!" if pv.attacker_routs
                            else "Marches in first." if cell != u.cell else "")
                self._place_cursor(u.cell)
        elif self._hover is not None and over is None:
            c = self._hover
            if c in b.towers:
                title, lines[0] = "Watchtower", "Hits the nearest raider each round (range 3)."
            elif c in b.walls:
                title, lines[0] = "Wall", "Blocks movement. Raiders can break it."
            elif c in b.traps:
                title, lines[0] = "Spike trap", "Stops a raider regiment and wounds it."
            elif c in b.forest:
                title, lines[0], lines[1] = "Woods", "Slow to enter.", "Shots at troops inside do 1 less damage."
            elif c in ((0, 3), (0, 4)):
                title, lines[0] = "The keep", "Lost if raiders end a round here."
        if not title:
            title = "Preview"
            lines[0] = "Point at a red enemy to see the result." if u is not None else "Select a regiment first."
        self._p_title.text = title
        for t, s in zip(self._p_lines, lines):
            t.text = fit_line(t, s, _SIDE_W - 0.03)

    def _draw_log(self) -> None:
        for i, t in enumerate(self._log):
            t.text = fit_line(t, self._log_lines[i], _SIDE_W - 0.03) if i < len(self._log_lines) else ""
