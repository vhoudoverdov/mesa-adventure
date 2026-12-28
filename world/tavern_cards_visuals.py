"""Immersive 3D tabletop visuals & elevated seated camera for Bestiary Cards in The Pinecrest Inn.

Renders a raised oak-and-felt card board directly on any Pinecrest Inn dining table, with
animated 3D woodblock card slabs (using `ui.card_art.card_texture`), 180-degree flip animations
on elemental clashes, pure ray-plane cell picking, `_world_to_ui` flip preview badges, and a
crisp 2D hand strip along the bottom of `camera.ui`.

Engine-independent rules live in `core/card_game.py` (`BestiaryMatch`, `CardAI`).
"""
from __future__ import annotations

import math
from typing import Callable

from panda3d.core import Point2, Point3
from ursina import Button, Entity, Text, Vec3, camera, color, destroy, mouse, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from core.card_catalog import CARD_CATALOG, note_card_trade
from core.card_game import BestiaryMatch, CardAI
from core.currency import format_copper
from ui.card_art import HOLO_PHASE_COUNT, card_texture
from ui.theme import wrap_to_width

TABLE_TOP_Y: float = 0.90
BOARD_SURFACE_Y: float = TABLE_TOP_Y + 0.082  # clears regular platters and tournament placeholder cards cleanly

# Elevated seated camera offsets (more top-down than Poker Dice so the full 3x3 / 4x4 grid reads clearly)
CAM_HEIGHT_OFFSET: float = 1.62  # y = 2.52
CAM_BACK_DIST: float = 1.34
CAM_LOOK_AHEAD: float = 0.14
CAM_FOV: float = 56.0


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def _world_to_ui(world_pos: Vec3) -> tuple[float, float] | None:
    p_cam = camera.get_relative_point(scene, Point3(world_pos.x, world_pos.y, world_pos.z))
    if p_cam.z <= 0.15:
        return None
    p2d = Point2()
    if not camera.lens.project(p_cam, p2d):
        return None
    if abs(p2d.x) > 1.05 or abs(p2d.y) > 1.05:
        return None
    return (float(p2d.x) * window.aspect_ratio * 0.5, float(p2d.y) * 0.5)


def _safe_mouse_xy() -> tuple[float, float] | None:
    try:
        return float(mouse.x), float(mouse.y)
    except Exception:
        return None


def ray_intersect_horizontal_plane(
    mouse_x: float,
    mouse_y: float,
    plane_y: float,
) -> tuple[float, float] | None:
    """Intersect the screen cursor ray with horizontal plane `y = plane_y` in world space."""
    aspect = max(0.1, float(window.aspect_ratio))
    nx = (float(mouse_x) * 2.0) / aspect
    ny = float(mouse_y) * 2.0
    near_p = Point3()
    far_p = Point3()
    if not camera.lens.extrude(Point2(nx, ny), near_p, far_p):
        return None
    w_near = scene.get_relative_point(camera, near_p)
    w_far = scene.get_relative_point(camera, far_p)
    dy = float(w_far.y - w_near.y)
    if abs(dy) < 1e-6:
        return None
    t = (plane_y - float(w_near.y)) / dy
    if t <= 0.0:
        return None
    hx = float(w_near.x) + t * float(w_far.x - w_near.x)
    hz = float(w_near.z) + t * float(w_far.z - w_near.z)
    return hx, hz


def world_to_board_cell(
    world_x: float,
    world_z: float,
    *,
    table_x: float,
    table_z: float,
    player_side: int,
    board_size: int,
    cell_step_x: float,
    cell_step_z: float,
) -> tuple[int, int] | None:
    """Pure-math mapping from a world-space tabletop hit `(world_x, world_z)` to `(row, col)`."""
    dx = world_x - table_x
    dz = world_z - table_z
    # When player sits on North bench (`player_side == +1`), the board is rotated 180 deg around Y.
    if player_side > 0:
        lx, lz = -dx, -dz
    else:
        lx, lz = dx, dz

    half = (board_size - 1) * 0.5
    col_f = lx / cell_step_x + half
    # Row 0 is the far/top row (+Z in local board space); row N-1 is closest to player (-Z).
    row_f = half - lz / cell_step_z
    col = int(round(col_f))
    row = int(round(row_f))
    if not (0 <= row < board_size and 0 <= col < board_size):
        return None
    if abs(col_f - col) > 0.48 or abs(row_f - row) > 0.48:
        return None
    return row, col


class _Card3D:
    """One articulated 3D Bestiary Card slab lying on the tabletop with place & flip animations."""

    def __init__(
        self,
        parent: Entity,
        species_id: str,
        owner: str,
        holo: bool,
        target_pos: Vec3,
        start_pos: Vec3,
        card_w: float,
        card_d: float,
    ) -> None:
        self.species_id = species_id
        self.owner = owner
        self.holo = holo
        self.target_pos = Vec3(target_pos)
        self.start_pos = Vec3(start_pos)
        self.place_t: float = 0.0
        self.place_dur: float = 0.26
        self.flip_t: float = 1.0
        self.flip_dur: float = 0.32
        self._pending_owner: str | None = None
        self._holo_phase: int = 0

        self.root = Entity(parent=parent, position=start_pos)
        # Woodblock backing thickness
        self.slab = Entity(
            parent=self.root,
            model="cube",
            scale=(card_w, 0.014, card_d),
            color=color.rgb32(62, 42, 28),
            shader=lit_with_shadows_shader,
        )
        # Crisp textured top face (quad lies in XY; rotation_x=90 lays it flat facing +Y with +Y -> +Z)
        self.face = Entity(
            parent=self.root,
            model="quad",
            position=(0.0, 0.0085, 0.0),
            rotation=(90.0, 0.0, 0.0),
            scale=(card_w * 0.98, card_d * 0.98, 1.0),
            texture=card_texture(species_id, owner=owner, holo=holo, holo_phase=0),
            color=color.white,
            shader=unlit_shader,
            unlit=True,
        )

    def trigger_flip(self, new_owner: str) -> None:
        self._pending_owner = new_owner
        self.flip_t = 0.0

    def update(self, dt: float, holo_phase: int) -> None:
        if self.holo and holo_phase != self._holo_phase:
            self._holo_phase = holo_phase
            self.face.texture = card_texture(
                self.species_id, owner=self.owner, holo=True, holo_phase=holo_phase
            )

        y_lift = 0.0
        rot_z = 0.0
        if self.place_t < 1.0:
            self.place_t = min(1.0, self.place_t + dt / self.place_dur)
            u = 1.0 - (1.0 - self.place_t) ** 3
            pos = self.start_pos + (self.target_pos - self.start_pos) * u
            y_lift += math.sin(self.place_t * math.pi) * 0.22
            self.root.position = Vec3(pos.x, pos.y + y_lift, pos.z)
        else:
            if self.flip_t < 1.0:
                prev = self.flip_t
                self.flip_t = min(1.0, self.flip_t + dt / self.flip_dur)
                if prev < 0.5 <= self.flip_t and self._pending_owner is not None:
                    self.owner = self._pending_owner
                    self._pending_owner = None
                    self.face.texture = card_texture(
                        self.species_id, owner=self.owner, holo=self.holo, holo_phase=self._holo_phase
                    )
                y_lift = math.sin(self.flip_t * math.pi) * 0.16
                # Full 360-deg visual roll around Z so card lands face-up with new owner color
                rot_z = self.flip_t * 360.0
            self.root.position = Vec3(self.target_pos.x, self.target_pos.y + y_lift, self.target_pos.z)
        self.root.rotation = (0.0, 0.0, rot_z)

    def destroy(self) -> None:
        if self.root is not None:
            destroy(self.root)
            self.root = None


class TavernCardsVisuals:
    """3D tabletop Bestiary Cards board, elevated seated camera, flip previews, and 2D hand strip."""

    def __init__(
        self,
        tavern_root: Entity | None = None,
        *,
        get_collection: Callable,
        get_currency: Callable,
        on_status: Callable[[str], None] | None = None,
        on_persist: Callable[[], None] | None = None,
        on_result: Callable[[BestiaryMatch], str | None] | None = None,  # may return a line for the finish screen
        on_rematch: Callable[[BestiaryMatch], None] | None = None,
        on_close: Callable[[], None] | None = None,
        on_first_card: Callable[[BestiaryMatch], None] | None = None,
    ) -> None:
        self._on_first_card = on_first_card
        self._tavern_root = tavern_root
        self._get_collection = get_collection
        self._get_currency = get_currency
        self._on_status = on_status
        self._on_persist = on_persist
        self._on_result = on_result
        self._on_rematch = on_rematch
        self._on_close = on_close

        self.is_active: bool = False
        self.match: BestiaryMatch | None = None
        self.table_x: float = -3.6
        self.table_y: float = TABLE_TOP_Y
        self.table_z: float = 1.8
        self.player_side: int = -1  # -1 = South bench looking North, +1 = North bench looking South
        self._makeshift_table: bool = False
        self._cell_step_x: float = 0.27
        self._cell_step_z: float = 0.33
        self._card_w: float = 0.22
        self._card_d: float = 0.29

        self._selected_hand_idx: int | None = None
        self._grid_pick_mode: bool = False
        self._leave_warned: bool = False  # first [Esc] of a cup match only warns
        self._result_note: str = ""
        self._hover_cell: tuple[int, int] | None = None
        self._hand_block_x: float = 0.62
        self._ai_timer: float = 0.0
        self._cam_blend: float = 0.0
        self._holo_accum: float = 0.0
        self._holo_phase: int = 0

        # 3D board entities (created per match on the chosen table)
        self.board_root: Entity | None = None
        self._cell_pads: dict[tuple[int, int], Entity] = {}
        self._cards_3d: dict[tuple[int, int], _Card3D] = {}

        # Minimal 2D HUD on camera.ui: top score bar, bottom hand strip, hover badges, post-match prize bar
        self.ui_root = Entity(parent=camera.ui, enabled=False)
        self._top_bg = _ui_layer(
            Entity(
                parent=self.ui_root,
                model="quad",
                position=(0.0, 0.435),
                scale=(1.22, 0.052),
                color=color.rgba32(18, 14, 12, 228),
            ),
            18,
        )
        self._top_text = _ui_layer(
            Text(
                parent=self.ui_root,
                text="",
                origin=(0, 0),
                position=(0.0, 0.435),
                scale=0.76,
                color=color.rgb32(252, 232, 174),
                use_tags=False,
            ),
            20,
        )
        self._hint_bg = _ui_layer(
            Entity(
                parent=self.ui_root,
                model="quad",
                position=(0.0, 0.378),
                scale=(0.86, 0.036),
                color=color.rgba32(18, 14, 12, 196),
            ),
            18,
        )
        self._hint_text = _ui_layer(
            Text(
                parent=self.ui_root,
                text="",
                origin=(0, 0),
                position=(0.0, 0.378),
                scale=0.64,
                color=color.rgb32(228, 224, 212),
                use_tags=False,
            ),
            20,
        )

        # Up to 8 hand card slots arranged vertically along the right margin (keeps the 3D grid unobstructed)
        # Labels live as siblings in ui_root (uniform scale) matching ui/card_game_ui.py's dark-ink nameplate.
        self._hand_slots: list[dict] = []
        for i in range(8):
            btn = _ui_layer(
                Button(
                    parent=self.ui_root,
                    text="",
                    color=color.rgba32(72, 50, 32, 235),
                    highlight_color=color.rgba32(138, 102, 58, 245),
                    pressed_color=color.rgba32(160, 120, 72, 245),
                    scale=(0.122, 0.158),
                    position=(0.74, 0.0),
                    enabled=False,
                ),
                16,
            )
            btn.on_click = lambda idx=i: self.select_hand(idx)
            art = _ui_layer(
                Entity(
                    parent=btn,
                    model="quad",
                    position=(0.0, 0.0, -0.01),
                    scale=(0.94, 0.94, 1.0),
                    color=color.white,
                ),
                18,
            )
            lbl = _ui_layer(
                Text(
                    parent=self.ui_root,
                    text="",
                    origin=(0, 0),
                    position=(0.74, 0.0),
                    scale=0.48,
                    color=color.rgb32(36, 26, 18),
                    use_tags=False,
                    enabled=False,
                ),
                20,
            )
            self._hand_slots.append({"btn": btn, "art": art, "lbl": lbl})

        # Up to 16 projected dark-ink nameplates for 3D cards resting on the tabletop
        self._board_name_labels: list[Text] = [
            _ui_layer(
                Text(
                    parent=self.ui_root,
                    text="",
                    origin=(0, 0),
                    scale=0.50,
                    color=color.rgb32(36, 26, 18),
                    use_tags=False,
                    enabled=False,
                ),
                12,
            )
            for _ in range(16)
        ]

        # Up to 9 projected keyboard-placement badges ("1"-"9") shown on open cells when Space/Enter is pressed
        self._grid_key_badges: list[tuple[Entity, Text]] = []
        for gi in range(9):
            bg = _ui_layer(
                Entity(
                    parent=self.ui_root,
                    model="quad",
                    scale=(0.044, 0.044),
                    color=color.rgba32(24, 20, 16, 218),
                    enabled=False,
                ),
                14,
            )
            txt = _ui_layer(
                Text(
                    parent=self.ui_root,
                    text=str(gi + 1),
                    origin=(0, 0),
                    scale=0.86,
                    color=color.rgb32(252, 224, 134),
                    use_tags=False,
                    enabled=False,
                ),
                15,
            )
            self._grid_key_badges.append((bg, txt))

        # Up to 4 projected flip-preview badges for orthogonal neighbors
        self._preview_badges: list[tuple[Entity, Text]] = []
        for _ in range(4):
            bg = _ui_layer(
                Entity(
                    parent=self.ui_root,
                    model="quad",
                    scale=(0.11, 0.032),
                    color=color.rgba32(22, 68, 38, 232),
                    enabled=False,
                ),
                22,
            )
            txt = _ui_layer(
                Text(
                    parent=self.ui_root,
                    text="",
                    origin=(0, 0),
                    scale=0.60,
                    color=color.rgb32(244, 250, 236),
                    use_tags=False,
                    enabled=False,
                ),
                24,
            )
            self._preview_badges.append((bg, txt))

        # Post-match prize claim & exit panel (uniform-scale root so button text is never squished)
        self._finish_panel = Entity(parent=self.ui_root, enabled=False)
        _ui_layer(
            Entity(
                parent=self._finish_panel,
                model="quad",
                position=(0.0, -0.335),
                scale=(1.12, 0.23),
                color=color.rgba32(18, 14, 12, 240),
            ),
            24,
        )
        self._finish_title = _ui_layer(
            Text(
                parent=self._finish_panel,
                text="",
                origin=(0, 0),
                position=(0.0, -0.258, -0.01),
                scale=0.82,
                color=color.rgb32(252, 224, 134),
                use_tags=False,
            ),
            26,
        )
        self._prize_btns: list[Button] = []
        for pi in range(5):
            pb = _ui_layer(
                Button(
                    parent=self._finish_panel,
                    text=" ",
                    scale=(0.195, 0.068),
                    position=(-0.41 + pi * 0.205, -0.335, -0.01),
                    color=color.rgba32(44, 72, 48, 242),
                    highlight_color=color.rgba32(68, 112, 72, 250),
                    enabled=False,
                ),
                26,
            )
            if pb.text_entity is not None:
                pb.text_entity.scale = (3.4, 9.6)
            pb.on_click = lambda idx=pi: self._claim_prize(idx)
            self._prize_btns.append(pb)

        self._rematch_btn = _ui_layer(
            Button(
                parent=self._finish_panel,
                text="Play Again",
                scale=(0.21, 0.052),
                position=(-0.13, -0.410, -0.01),
                color=color.rgba32(48, 86, 54, 242),
                highlight_color=color.rgba32(68, 118, 74, 250),
                enabled=False,
            ),
            26,
        )
        if self._rematch_btn.text_entity is not None:
            self._rematch_btn.text_entity.scale = (3.4, 13.5)
        self._rematch_btn.on_click = self._on_rematch_click

        self._stand_btn = _ui_layer(
            Button(
                parent=self._finish_panel,
                text="Stand Up [Esc]",
                scale=(0.23, 0.052),
                position=(0.13, -0.410, -0.01),
                color=color.rgba32(104, 42, 38, 242),
                highlight_color=color.rgba32(138, 58, 52, 250),
                enabled=False,
            ),
            26,
        )
        if self._stand_btn.text_entity is not None:
            self._stand_btn.text_entity.scale = (3.1, 13.5)
        self._stand_btn.on_click = self._trigger_close

    # --- Lifecycle ------------------------------------------------------------

    @property
    def is_open(self) -> bool:
        """ModalManager compatibility alias for `is_active`."""
        return self.is_active

    @property
    def board_surface_y(self) -> float:
        return self.table_y + 0.082

    def start(
        self,
        match: BestiaryMatch,
        *,
        table_x: float,
        table_z: float,
        table_y: float = TABLE_TOP_Y,
        player_side: int = -1,
        board_parent: Entity | None = None,
        makeshift_table: bool = False,
    ) -> None:
        self._settle_before_leaving()
        self._clear_board()
        self.match = match
        self._leave_warned = False
        self._result_note = ""
        self.table_x = float(table_x)
        self.table_y = float(table_y)
        self.table_z = float(table_z)
        self.player_side = 1 if player_side > 0 else -1
        self._makeshift_table = bool(makeshift_table)
        self.is_active = True
        self._cam_blend = 0.0
        self._ai_timer = 0.45 if match.turn == "opponent" else 0.0
        self._selected_hand_idx = 0 if match.player_hand else None
        self._grid_pick_mode = False
        self._hover_cell = None

        n = match.board_size
        if n >= 4:
            self._cell_step_x, self._cell_step_z = 0.22, 0.26
            self._card_w, self._card_d = 0.185, 0.235
        else:
            self._cell_step_x, self._cell_step_z = 0.28, 0.34
            self._card_w, self._card_d = 0.235, 0.305

        parent_ent = board_parent if board_parent is not None else (self._tavern_root if self._tavern_root is not None else scene)
        self._build_board_3d(n, parent_ent=parent_ent, makeshift_table=self._makeshift_table)
        self.ui_root.enabled = True
        self._finish_panel.enabled = False
        self._refresh_hud()

    def _settle_before_leaving(self) -> None:
        """Leaving the table: a cup match in progress is conceded and an unclaimed prize is picked for the player."""
        m = self.match
        if m is None:
            return
        if m.leaving_concedes:
            m.concede()
            self._record_result(m)
        elif m.has_unclaimed_prize:
            self._claim_prize(m.best_prize_index())

    def stop(self) -> None:
        self._settle_before_leaving()
        self.is_active = False
        self.match = None
        self._selected_hand_idx = None
        self._grid_pick_mode = False
        self._hover_cell = None
        self.ui_root.enabled = False
        self._finish_panel.enabled = False
        for bg, txt in self._preview_badges:
            bg.enabled = False
            txt.enabled = False
        for bg, txt in self._grid_key_badges:
            bg.enabled = False
            txt.enabled = False
        for nl in self._board_name_labels:
            nl.enabled = False
        for slot in self._hand_slots:
            slot["btn"].enabled = False
            slot["lbl"].enabled = False
        self._clear_board()

    def close(self) -> None:
        self._trigger_close()

    def _trigger_close(self) -> None:
        if self._on_close is not None:
            self._on_close()
        else:
            self.stop()

    def destroy(self) -> None:
        self._clear_board()
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None

    def _clear_board(self) -> None:
        for c3 in self._cards_3d.values():
            c3.destroy()
        self._cards_3d.clear()
        self._cell_pads.clear()
        if self.board_root is not None:
            destroy(self.board_root)
            self.board_root = None

    # --- 3D Board Geometry ----------------------------------------------------

    def _cell_local_pos(self, row: int, col: int) -> Vec3:
        assert self.match is not None
        half = (self.match.board_size - 1) * 0.5
        lx = (col - half) * self._cell_step_x
        lz = (half - row) * self._cell_step_z
        return Vec3(lx, 0.088, lz)

    def _cell_world_pos(self, row: int, col: int) -> Vec3:
        lp = self._cell_local_pos(row, col)
        if self.player_side > 0:
            wx, wz = self.table_x - lp.x, self.table_z - lp.z
        else:
            wx, wz = self.table_x + lp.x, self.table_z + lp.z
        return Vec3(wx, self.table_y + lp.y, wz)

    def _build_board_3d(self, board_size: int, *, parent_ent: Entity, makeshift_table: bool = False) -> None:
        yaw = 180.0 if self.player_side > 0 else 0.0
        self.board_root = Entity(
            parent=parent_ent,
            position=(self.table_x, self.table_y, self.table_z),
            rotation=(0.0, yaw, 0.0),
        )
        wood_rim = (72, 44, 26)
        gold_trim = (212, 168, 62)
        felt_dark = (28, 78, 48)
        felt_mid = (38, 98, 60)

        bw = max(1.18, board_size * self._cell_step_x + 0.34)
        bd = max(1.18, board_size * self._cell_step_z + 0.26)

        if makeshift_table:
            # Makeshift outdoor camp table: travel cloth over a plank-topped supply crate + two log benches.
            # Extends down into terrain so it never floats on hills; zero PointLights.
            Entity(
                parent=self.board_root,
                model="cube",
                position=(0.0, -0.008, 0.0),
                scale=(bw + 0.28, 0.018, bd + 0.26),
                color=color.rgb32(124, 58, 44),
                shader=lit_with_shadows_shader,
            )
            Entity(
                parent=self.board_root,
                model="cube",
                position=(0.0, -0.044, 0.0),
                scale=(bw + 0.38, 0.060, bd + 0.34),
                color=color.rgb32(118, 86, 54),
                shader=lit_with_shadows_shader,
            )
            Entity(
                parent=self.board_root,
                model="cube",
                position=(0.0, -0.43, 0.0),
                scale=(bw + 0.08, 0.72, bd + 0.04),
                color=color.rgb32(88, 62, 38),
                shader=lit_with_shadows_shader,
            )
            for strap_y in (-0.16, -0.40):
                Entity(
                    parent=self.board_root,
                    model="cube",
                    position=(0.0, strap_y, 0.0),
                    scale=(bw + 0.13, 0.055, bd + 0.09),
                    color=color.rgb32(54, 42, 32),
                    shader=lit_with_shadows_shader,
                )
            for bench_z in (-1.22, 1.22):
                Entity(
                    parent=self.board_root,
                    model="cube",
                    position=(0.0, -0.36, bench_z),
                    scale=(0.86, 0.56, 0.34),
                    color=color.rgb32(76, 54, 36),
                    shader=lit_with_shadows_shader,
                )
            # Decorative unlit camp lantern on the far-left corner clear of the card grid
            lx, lz = -(bw * 0.5 + 0.13), bd * 0.5 + 0.04
            Entity(
                parent=self.board_root,
                model="cube",
                position=(lx, 0.015, lz),
                scale=(0.09, 0.03, 0.09),
                color=color.rgb32(48, 46, 44),
                shader=lit_with_shadows_shader,
            )
            Entity(
                parent=self.board_root,
                model="cube",
                position=(lx, 0.075, lz),
                scale=(0.072, 0.095, 0.072),
                color=color.rgb32(248, 204, 112),
                shader=unlit_shader,
                unlit=True,
            )
            Entity(
                parent=self.board_root,
                model="cube",
                position=(lx, 0.132, lz),
                scale=(0.095, 0.024, 0.095),
                color=color.rgb32(48, 46, 44),
                shader=lit_with_shadows_shader,
            )
        # Solid oak-and-felt raised board (sits cleanly over any static tabletop decor)
        Entity(
            parent=self.board_root,
            model="cube",
            position=(0.0, 0.036, 0.0),
            scale=(bw + 0.14, 0.072, bd + 0.14),
            color=color.rgb32(*wood_rim),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.board_root,
            model="cube",
            position=(0.0, 0.074, 0.0),
            scale=(bw + 0.04, 0.010, bd + 0.04),
            color=color.rgb32(*gold_trim),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.board_root,
            model="cube",
            position=(0.0, 0.078, 0.0),
            scale=(bw - 0.02, 0.008, bd - 0.02),
            color=color.rgb32(*felt_dark),
            shader=lit_with_shadows_shader,
        )

        # Recessed grid pads for each cell
        for r in range(board_size):
            for c in range(board_size):
                lp = self._cell_local_pos(r, c)
                pad = Entity(
                    parent=self.board_root,
                    model="cube",
                    position=(lp.x, 0.0825, lp.z),
                    scale=(self._card_w + 0.024, 0.006, self._card_d + 0.024),
                    color=color.rgb32(*felt_mid),
                    shader=unlit_shader,
                    unlit=True,
                )
                self._cell_pads[(r, c)] = pad

    # --- Camera ---------------------------------------------------------------

    def _apply_seated_camera(self, dt: float) -> None:
        self._cam_blend = min(1.0, self._cam_blend + min(dt, 0.05) * 6.5)
        k = 1.0 - (1.0 - self._cam_blend) ** 3
        camera.fov = CAM_FOV
        cam_z = self.table_z + self.player_side * CAM_BACK_DIST
        look_z = self.table_z - self.player_side * CAM_LOOK_AHEAD
        target_pos = Vec3(self.table_x, self.table_y + CAM_HEIGHT_OFFSET, cam_z)
        look_pos = Vec3(self.table_x, self.table_y + 0.08, look_z)

        if self._cam_blend < 0.99:
            camera.position = camera.position + (target_pos - camera.position) * max(0.22, k)
        else:
            camera.position = target_pos

        dx = look_pos.x - camera.position.x
        dy = look_pos.y - camera.position.y
        dz = look_pos.z - camera.position.z
        horiz = max(0.01, math.hypot(dx, dz))
        yaw = math.degrees(math.atan2(dx, dz))
        pitch = -math.degrees(math.atan2(dy, horiz))
        camera.rotation = (pitch, yaw, 0.0)

    # --- Interaction & Gameplay -----------------------------------------------

    def select_hand(self, idx: int) -> None:
        m = self.match
        if m is None or m.finished or m.turn != "player":
            return
        if 0 <= idx < len(m.player_hand):
            self._selected_hand_idx = idx
            self._grid_pick_mode = False
            self._leave_warned = False
            self._refresh_hud()

    def handle_input(self, key: str) -> bool:
        if not self.is_active:
            return False
        if key == "escape":
            if self._grid_pick_mode:
                self._grid_pick_mode = False
                self._refresh_hud()
                return True
            if self.match is not None and self.match.leaving_concedes and not self._leave_warned:
                self._leave_warned = True
                self._refresh_hud()
                return True
            self._trigger_close()
            return True
        m = self.match
        if m is None:
            return True
        if m.finished:
            if m.winner == "player" and not m.prize_claimed and key in ("1", "2", "3", "4", "5"):
                self._claim_prize(int(key) - 1)
                return True
            if key in ("space", "enter", "return") and self._rematch_btn.enabled:
                self._on_rematch_click()
                return True
            return False
        if m.turn == "player":
            if key in ("space", "enter", "return"):
                if self._selected_hand_idx is not None and 0 <= self._selected_hand_idx < len(m.player_hand):
                    self._grid_pick_mode = not self._grid_pick_mode
                    self._refresh_hud()
                return True
            if key in ("1", "2", "3", "4", "5", "6", "7", "8", "9"):
                if self._grid_pick_mode:
                    idx = int(key) - 1
                    n = m.board_size
                    if 0 <= idx < n * n:
                        r, c = divmod(idx, n)
                        if m.board[r][c] is None:
                            self._place_player_card(r, c)
                    return True
                if key != "9":
                    self.select_hand(int(key) - 1)
                    return True
        if key == "left mouse down":
            if m.finished or m.turn != "player" or self._selected_hand_idx is None:
                return False
            mxy = _safe_mouse_xy()
            # Ignore clicks in the right-side 2D hand column so hand button clicks work normally
            if mxy is None or mxy[0] > self._hand_block_x:
                return False
            cell = self._pick_hovered_cell()
            if cell is not None:
                r, c = cell
                self._place_player_card(r, c)
                return True
        return False

    def _pick_hovered_cell(self) -> tuple[int, int] | None:
        m = self.match
        if m is None or not self.is_active:
            return None
        mxy = _safe_mouse_xy()
        if mxy is None:
            return None
        hit = ray_intersect_horizontal_plane(mxy[0], mxy[1], self.board_surface_y)
        if hit is None:
            return None
        return world_to_board_cell(
            hit[0],
            hit[1],
            table_x=self.table_x,
            table_z=self.table_z,
            player_side=self.player_side,
            board_size=m.board_size,
            cell_step_x=self._cell_step_x,
            cell_step_z=self._cell_step_z,
        )

    def _place_player_card(self, row: int, col: int) -> None:
        m = self.match
        if m is None or m.finished or m.turn != "player" or self._selected_hand_idx is None:
            return
        res = m.place_card("player", self._selected_hand_idx, row, col)
        if not res.ok or res.card is None:
            return
        if self._on_first_card is not None and res.player_score + res.opponent_score == 1:
            self._on_first_card(m)
        self._spawn_card_3d(row, col, res.card.species_id, "player", res.card.holo, from_player=True)
        for pv in res.flips:
            c3 = self._cards_3d.get((pv.row, pv.col))
            if c3 is not None:
                c3.trigger_flip("player")
        self._selected_hand_idx = 0 if m.player_hand else None
        self._grid_pick_mode = False
        self._leave_warned = False
        self._after_turn()

    def _spawn_card_3d(
        self,
        row: int,
        col: int,
        species_id: str,
        owner: str,
        holo: bool,
        *,
        from_player: bool,
    ) -> None:
        if self.board_root is None:
            return
        target = self._cell_local_pos(row, col)
        start_z = -0.82 if from_player else 0.82
        start = Vec3(target.x * 0.4, target.y + 0.16, start_z)
        self._cards_3d[(row, col)] = _Card3D(
            self.board_root,
            species_id=species_id,
            owner=owner,
            holo=holo,
            target_pos=target,
            start_pos=start,
            card_w=self._card_w,
            card_d=self._card_d,
        )

    def _after_turn(self) -> None:
        m = self.match
        if m is None:
            return
        if not m.finished and m.turn == "opponent":
            self._ai_timer = 0.55
        elif m.finished:
            self._record_result(m)
        self._refresh_hud()

    def _record_result(self, m: BestiaryMatch) -> None:
        col = self._get_collection()
        cur = self._get_currency()
        if m.winner == "player":
            col.wins += 1
            col.opponents_beaten.add(m.opponent_id)
            if m.wager_copper > 0 and cur is not None:
                cur.add(m.wager_copper)
        elif m.winner == "opponent":
            col.losses += 1
        else:
            col.draws += 1
        if self._on_result is not None:
            self._result_note = self._on_result(m) or ""
        if self._on_persist is not None:
            self._on_persist()

    def _claim_prize(self, idx: int) -> None:
        m = self.match
        if m is None or not m.finished or m.winner != "player" or m.prize_claimed:
            return
        if not (0 <= idx < len(m.opponent_initial_hand)):
            return
        sid, is_holo = m.opponent_initial_hand[idx]
        col = self._get_collection()
        col.add_card(sid, holo=is_holo, qty=1)
        note_card_trade(sid, sold_by_player=False)
        m.prize_claimed = True
        spec = CARD_CATALOG[sid]
        tag = "Holographic " if is_holo else ""
        if self._on_status is not None:
            self._on_status(f"Claimed {tag}{spec.name} Card into your Card Binder!")
        if self._on_persist is not None:
            self._on_persist()
        self._refresh_hud()

    def _on_rematch_click(self) -> None:
        if self.match is not None and self._on_rematch is not None:
            self._on_rematch(self.match)

    # --- Per-Frame Update -----------------------------------------------------

    def update(self, dt: float) -> None:
        if not self.is_active:
            return
        m = self.match
        if m is None:
            return

        self._apply_seated_camera(dt)

        # Holo shimmer tick
        self._holo_accum += dt
        if self._holo_accum >= 0.16:
            self._holo_accum = 0.0
            self._holo_phase = (self._holo_phase + 1) % HOLO_PHASE_COUNT

        # Animate 3D cards on the board
        for c3 in self._cards_3d.values():
            c3.update(dt, self._holo_phase)

        # Opponent AI beat
        if not m.finished and m.turn == "opponent":
            self._ai_timer -= dt
            if self._ai_timer <= 0.0:
                mv = CardAI.choose_move(m, side="opponent")
                if mv is not None:
                    hi, r, c = mv
                    res = m.place_card("opponent", hi, r, c)
                    if res.ok and res.card is not None:
                        self._spawn_card_3d(r, c, res.card.species_id, "opponent", res.card.holo, from_player=False)
                        for pv in res.flips:
                            c3 = self._cards_3d.get((pv.row, pv.col))
                            if c3 is not None:
                                c3.trigger_flip("opponent")
                self._after_turn()

        # Hover cell highlight, projected board card nameplates, & flip-preview badges
        self._update_board_nameplates()
        self._update_hover_and_previews()

    def _update_board_nameplates(self) -> None:
        m = self.match
        for nl in self._board_name_labels:
            nl.enabled = False
        if m is None or not self._cards_3d:
            return
        base_scale = 0.50 if m.board_size == 3 else 0.40
        idx = 0
        for (r, c), c3 in self._cards_3d.items():
            if idx >= len(self._board_name_labels):
                break
            # Hide while flying into place or mid-flip so the nameplate snaps in cleanly on landing
            if c3.place_t < 0.99 or c3.flip_t < 0.99:
                continue
            lp = self._cell_local_pos(r, c)
            local_z = lp.z - self._card_d * 0.35
            if self.player_side > 0:
                wx, wz = self.table_x - lp.x, self.table_z - local_z
            else:
                wx, wz = self.table_x + lp.x, self.table_z + local_z
            proj = _world_to_ui(Vec3(wx, self.table_y + lp.y + 0.012, wz))
            if proj is None:
                continue
            spec = CARD_CATALOG.get(c3.species_id)
            if spec is None:
                continue
            nl = self._board_name_labels[idx]
            nl.text = spec.short_name
            nl.scale = base_scale
            nl.position = (proj[0], proj[1], 0.0)
            nl.enabled = True
            idx += 1

    def _update_hover_and_previews(self) -> None:
        m = self.match
        for bg, txt in self._preview_badges:
            bg.enabled = False
            txt.enabled = False
        if m is None:
            return

        mxy = _safe_mouse_xy()
        can_place = (
            not m.finished
            and m.turn == "player"
            and self._selected_hand_idx is not None
            and 0 <= self._selected_hand_idx < len(m.player_hand)
            and mxy is not None
            and mxy[0] <= self._hand_block_x
        )
        hovered = self._pick_hovered_cell() if can_place else None
        if hovered is not None and m.board[hovered[0]][hovered[1]] is not None:
            hovered = None
        self._hover_cell = hovered

        # Update grid pad colors & keyboard-placement cell badges (1-9)
        show_grid_keys = bool(self._grid_pick_mode and not m.finished and m.turn == "player")
        for bg, txt in self._grid_key_badges:
            bg.enabled = False
            txt.enabled = False
        for (r, c), pad in self._cell_pads.items():
            if hovered == (r, c):
                pad.color = color.rgb32(232, 192, 74)
            elif m.board[r][c] is None:
                pad.color = color.rgb32(58, 126, 78) if show_grid_keys else color.rgb32(38, 98, 60)
                if show_grid_keys:
                    gi = r * m.board_size + c
                    if 0 <= gi < len(self._grid_key_badges):
                        wp = self._cell_world_pos(r, c)
                        proj = _world_to_ui(Vec3(wp.x, wp.y + 0.02, wp.z))
                        if proj is not None:
                            bg, txt = self._grid_key_badges[gi]
                            bg.position = (proj[0], proj[1], 0.0)
                            txt.position = (proj[0], proj[1], 0.0)
                            bg.enabled = True
                            txt.enabled = True
            else:
                pad.color = color.rgb32(28, 74, 46)

        if hovered is None or self._selected_hand_idx is None:
            return
        sid = m.player_hand[self._selected_hand_idx].species_id
        pvs = m.preview_flips("player", sid, hovered[0], hovered[1])
        for idx, pv in enumerate(pvs[: len(self._preview_badges)]):
            wp = self._cell_world_pos(pv.row, pv.col)
            proj = _world_to_ui(Vec3(wp.x, wp.y + 0.08, wp.z))
            if proj is None:
                continue
            bg, txt = self._preview_badges[idx]
            ux, uy = proj
            bg.position = (ux, uy, 0.0)
            txt.position = (ux, uy, 0.0)
            if pv.will_flip:
                label = "FLIP! (+3)" if pv.modifier > 0 else "FLIP!"
                bg.color = color.rgba32(28, 118, 54, 236)
                txt.color = color.rgb32(236, 255, 224)
            elif pv.modifier < 0:
                label = "RESIST (-2)"
                bg.color = color.rgba32(138, 38, 34, 236)
                txt.color = color.rgb32(255, 220, 214)
            else:
                label = f"{pv.eff_power} vs {pv.def_power}"
                bg.color = color.rgba32(38, 36, 34, 220)
                txt.color = color.rgb32(214, 210, 200)
            txt.text = label
            bg.enabled = True
            txt.enabled = True

    # --- HUD Refresh ----------------------------------------------------------

    def _fit_hint(self) -> None:
        """Wrap the hint line and grow its plate downward from under the score bar."""
        txt = self._hint_text
        txt.text = wrap_to_width(txt, txt.text, 1.12)
        h = max(0.036, txt.height * txt.scale_y + 0.014)
        self._hint_bg.scale = (max(0.86, txt.width * txt.scale_x + 0.05), h)
        self._hint_bg.y = txt.y = 0.396 - h * 0.5

    def _refresh_hud(self) -> None:
        m = self.match
        if m is None:
            return
        p_score, o_score = m.scores()
        turn_lbl = (
            "MATCH COMPLETE"
            if m.finished
            else ("Your Turn" if m.turn == "player" else f"{m.opponent_name}'s Turn...")
        )
        self._top_text.text = (
            f"BESTIARY CARDS vs. {m.opponent_name}   |   You (Blue): {p_score}  -  "
            f"{m.opponent_name} (Red): {o_score}   |   {turn_lbl}"
        )
        self._top_bg.scale_x = max(1.18, self._top_text.width * self._top_text.scale_x + 0.06)

        if not m.finished:
            self._finish_panel.enabled = False
            if m.turn == "player" and self._selected_hand_idx is not None and self._selected_hand_idx < len(m.player_hand):
                hc = m.player_hand[self._selected_hand_idx]
                sp = hc.spec
                if self._grid_pick_mode:
                    self._hint_text.text = (
                        f"Placing {sp.name} (Power {sp.power} · {sp.element.value.title()}): "
                        f"press [1-9] for an open square   |   [Space/Esc] Back to Hand"
                    )
                else:
                    self._hint_text.text = (
                        f"Selected: {sp.name} (Power {sp.power} · {sp.element.value.title()})   |   "
                        f"[1-{len(m.player_hand)}] Card   |   [Space] Place on Grid (or Click)   |   [Esc] Stand Up"
                    )
            elif m.turn == "player":
                self._hint_text.text = "Pick a card [1-5], then press [Space] or click a square   |   [Esc] Stand Up"
            else:
                self._hint_text.text = f"{m.opponent_name} is eyeing the board..."
            if self._leave_warned:
                self._hint_text.text = "Standing up now forfeits this cup match. Press [Esc] again to concede, or play on."
            self._fit_hint()

            n_hand = len(m.player_hand)
            card_w, card_h = (0.094, 0.106) if n_hand > 5 else (0.122, 0.158)
            edge_x = max(0.54, float(window.aspect_ratio) * 0.5 - card_w * 0.5 - 0.032)
            step_y = 0.110 if n_hand > 5 else 0.168
            lbl_base_scale = 0.38 if n_hand > 5 else 0.48
            center_y = -0.05
            start_y = center_y + step_y * (n_hand - 1) * 0.5
            self._hand_block_x = edge_x - card_w * 0.85
            for i, slot in enumerate(self._hand_slots):
                if i < n_hand:
                    hc = m.player_hand[i]
                    sel = i == self._selected_hand_idx
                    bx = edge_x - (0.032 if sel else 0.0)
                    by = start_y - i * step_y
                    slot["btn"].enabled = True
                    slot["btn"].scale = (card_w, card_h)
                    slot["btn"].position = (bx, by)
                    slot["btn"].color = (
                        color.rgba32(180, 146, 76, 250) if sel else color.rgba32(72, 50, 32, 235)
                    )
                    slot["art"].texture = card_texture(
                        hc.species_id, owner="player", holo=hc.holo, holo_phase=self._holo_phase
                    )
                    lbl = slot["lbl"]
                    lbl.enabled = True
                    lbl.text = hc.spec.short_name
                    max_w = card_w * 0.80
                    raw_w = float(getattr(lbl, "width", 0.0) or 0.0)
                    s = min(lbl_base_scale, max_w / raw_w) if raw_w > 1e-4 else lbl_base_scale
                    lbl.scale = s
                    lbl.position = (bx, by - card_h * 0.35)
                else:
                    slot["btn"].enabled = False
                    slot["lbl"].enabled = False
        else:
            for slot in self._hand_slots:
                slot["btn"].enabled = False
                slot["lbl"].enabled = False
            self._finish_panel.enabled = True
            self._stand_btn.enabled = True
            is_tourney = str(m.opponent_id).startswith("tourney:")
            self._rematch_btn.enabled = bool(self._on_rematch is not None and not is_tourney)
            self._stand_btn.position = (0.13 if self._rematch_btn.enabled else 0.0, -0.410, -0.01)

            for pb in self._prize_btns:
                pb.enabled = False
            if m.winner == "player":
                wager_note = f"  (+{format_copper(m.wager_copper)})" if m.wager_copper > 0 else ""
                if not m.prize_claimed:
                    self._finish_title.text = f"VICTORY! ({p_score} - {o_score}){wager_note} — Claim 1 card from {m.opponent_name}:"
                    self._hint_text.text = "Click a prize card below to add it to your Card Binder!"
                    n_p = min(len(self._prize_btns), len(m.opponent_initial_hand))
                    step_p = 0.205
                    sx_p = -step_p * (n_p - 1) * 0.5
                    for pi in range(n_p):
                        sid, is_h = m.opponent_initial_hand[pi]
                        sp = CARD_CATALOG[sid]
                        pb = self._prize_btns[pi]
                        pb.enabled = True
                        pb.position = (sx_p + pi * step_p, -0.335, -0.01)
                        pb.text = f"{'* ' if is_h else ''}{sp.short_name}\nP{sp.power}"
                else:
                    self._finish_title.text = f"VICTORY! ({p_score} - {o_score}){wager_note} — Prize claimed into your Binder."
                    self._hint_text.text = "Press [Esc] or click Stand Up to return to The Pinecrest Inn."
            elif m.winner == "opponent":
                self._finish_title.text = f"DEFEAT ({p_score} - {o_score}) — {m.opponent_name} took the table."
                self._hint_text.text = "Press [Esc] or click Stand Up to return to The Pinecrest Inn."
            else:
                self._finish_title.text = f"DRAW ({p_score} - {o_score}) — An even match across the board."
                self._hint_text.text = "Press [Esc] or click Stand Up to return to The Pinecrest Inn."
            if self._result_note:
                self._hint_text.text = f"{self._result_note}\n{self._hint_text.text}"
            self._fit_hint()
