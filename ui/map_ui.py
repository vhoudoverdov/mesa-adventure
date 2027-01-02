"""Coordinate formatting helpers, live fog-of-war Tomb Block Mini-Map, and [M] Full Map overlay.

All 2D UI uses strict Panda3D `fixed` draw bins (zero Z-fighting or alpha occlusion) and
only rebuilds block quads on room change or map open so gameplay stays locked at 60 FPS.
"""
from __future__ import annotations

import textwrap
import time

import numpy as np
from panda3d.core import Texture as PandaTexture
from PIL import Image
from ursina import Entity, Mesh, Text, Texture, Vec2, Vec3, camera, color, destroy, mouse, window

from assets.professions.core import PlayerProfile
from ui import pixel_map
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton
from world import farshore_data as farshore
from world.tomb_dungeon import DIR_OFFSETS, OVERWORLD_EXIT_ID, TombDungeon, TombRoomSpec
from world.overworld_data import (
    BIOME_DISPLAY_NAMES,
    FAST_TRAVEL_SPOTS,
    WORLD_BOUND,
    WorldData,
    biome_weights,
    dominant_biome,
    sample_terrain_height,
    sample_water_level,
)


from ui.theme import ui_layer as _ui_layer
from core.diagnostics import note_swallowed


def compass_dir(yaw_deg: float) -> str:
    """Return 8-way cardinal heading label for Ursina yaw (0 deg = +Z North, +90 = +X East)."""
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int(((yaw_deg % 360.0) + 22.5) // 45) % 8]


def heading_arrow_rotation_z(yaw_deg: float) -> float:
    """Return Ursina camera.ui `rotation_z` (clockwise deg) matching world yaw (0=North/Up, 90=East/Right)."""
    return float(yaw_deg % 360.0)


def next_map_mode(current_mode: str, has_minimap: bool = True) -> str:
    """Next [M] map mode: minimap -> full -> clock (zone & time pill) -> off; `has_minimap=False` skips the minimap."""
    order = ("minimap", "full", "clock", "off") if has_minimap else ("full", "clock", "off")
    if current_mode not in order:
        return order[0]
    return order[(order.index(current_mode) + 1) % len(order)]


def _create_arrow_mesh() -> Mesh:
    """Create a crisp 2D compass chevron/arrow mesh pointing UP (+Y = North) at rotation_z=0."""
    from world.mesh_utils import release_static_mesh_buffers

    verts = [
        Vec3(0.0, 0.56, 0.0),     # 0: sharp front tip
        Vec3(0.40, -0.44, 0.0),   # 1: right wing
        Vec3(0.0, -0.20, 0.0),    # 2: notched tail center
        Vec3(-0.40, -0.44, 0.0),  # 3: left wing
    ]
    tris = [0, 1, 2, 0, 2, 3]
    m = Mesh(vertices=verts, triangles=tris, mode="triangle")
    release_static_mesh_buffers(m)
    return m


def format_overworld_coords(x: float, y: float, z: float, yaw_deg: float) -> str:
    """Crisp bug-reportable coordinate string for overworld exploration."""
    hdg = compass_dir(yaw_deg)
    return f"XYZ ({x:+6.1f}, {y:+4.1f}, {z:+6.1f}) {hdg}"


def format_tomb_coords(spec: TombRoomSpec, x: float, y: float, z: float, seed: int) -> str:
    """Crisp bug-reportable coordinate string for roguelike tomb exploration."""
    return (
        f"GRID ({spec.grid_x:+d},{spec.grid_z:+d})  "
        f"XYZ ({x:+5.1f}, {y:+4.1f}, {z:+5.1f})  SEED {seed}"
    )


def tomb_room_landmark_tags(rm: TombRoomSpec) -> tuple[str, ...]:
    """Return active minimap landmark tags (`portal`, `chest`, `interactive`) for an explored room."""
    tags: list[str] = []
    if rm.return_portal_pos is not None:
        tags.append("portal")
    if any(
        m.species_id == "loot_chest" and m.alive and not m.removed
        for m in getattr(rm, "monsters", ())
    ):
        tags.append("chest")
    if any(not getattr(ix, "activated", False) for ix in getattr(rm, "interactives", ())):
        tags.append("interactive")
    return tuple(tags)


def _render_tomb_grid_blocks(
    parent: Entity,
    dungeon: TombDungeon,
    current_room_id: int,
    center_x: float,
    center_y: float,
    box_w: float,
    box_h: float,
    bin_base: int,
    show_labels: bool = False,
    facing_deg: float = 0.0,
    has_compass: bool = True,
) -> tuple[list[Entity], Entity | None]:
    """Render ONLY explored (visited) tomb rooms as a clean block-based grid with doorway connectors.

    Returns `(created_entities, player_arrow_entity)` so callers can rotate the live facing arrow
    every frame without rebuilding the block grid.
    """
    created: list[Entity] = []
    player_arrow: Entity | None = None
    explored = dungeon.explored_rooms()
    if not explored:
        return created, None

    min_gx = min(r.grid_x for r in explored)
    max_gx = max(r.grid_x for r in explored)
    min_gz = min(r.grid_z for r in explored)
    max_gz = max(r.grid_z for r in explored)

    span_x = max(5, (max_gx - min_gx) + 3)
    span_z = max(5, (max_gz - min_gz) + 3)
    step = min(box_w / span_x, box_h / span_z)
    step = min(step, 0.072 if show_labels else 0.036)
    cell_sz = step * 0.72
    conn_thick = step * 0.22
    conn_len = step * 0.34

    mid_gx = 0.5 * (min_gx + max_gx)
    mid_gz = 0.5 * (min_gz + max_gz)

    def grid_to_ui(gx: float, gz: float) -> tuple[float, float]:
        return (
            center_x + (gx - mid_gx) * step,
            center_y + (gz - mid_gz) * step,
        )

    # 1. Draw doorway connectors first (underneath room blocks)
    for rm in explored:
        rx, ry = grid_to_ui(rm.grid_x, rm.grid_z)
        for d, tgt_id in rm.doors.items():
            ox, oz = DIR_OFFSETS[d]
            if tgt_id == OVERWORLD_EXIT_ID:
                # Bright emerald-gold sunlit exit notch pointing South out of Room 0
                c = _ui_layer(
                    Entity(
                        parent=parent,
                        model="quad",
                        position=(rx, ry - cell_sz * 0.62),
                        scale=(conn_thick * 1.4, conn_len * 1.15),
                        color=color.rgb32(118, 236, 154),
                    ),
                    bin_base,
                )
                created.append(c)
                continue

            tgt = dungeon.get_room(tgt_id)
            if tgt.visited:
                # Draw shared corridor bridge once (only for N and E so no duplicate quads)
                if d in ("N", "E"):
                    mx = rx + ox * step * 0.5
                    my = ry + oz * step * 0.5
                    sc = (conn_thick, step - cell_sz * 0.6) if d == "N" else (step - cell_sz * 0.6, conn_thick)
                    c = _ui_layer(
                        Entity(
                            parent=parent,
                            model="quad",
                            position=(mx, my),
                            scale=sc,
                            color=color.rgb32(198, 166, 118),
                        ),
                        bin_base,
                    )
                    created.append(c)
            else:
                # Subtle cyan nub on the explored room's edge hinting an unexplored doorway
                nx_p = rx + ox * (cell_sz * 0.56)
                ny_p = ry + oz * (cell_sz * 0.56)
                sc = (conn_thick, conn_len * 0.68) if d in ("N", "S") else (conn_len * 0.68, conn_thick)
                c = _ui_layer(
                    Entity(
                        parent=parent,
                        model="quad",
                        position=(nx_p, ny_p),
                        scale=sc,
                        color=color.rgb32(94, 212, 198),
                    ),
                    bin_base,
                )
                created.append(c)

    # 2. Draw explored room blocks
    for rm in explored:
        rx, ry = grid_to_ui(rm.grid_x, rm.grid_z)
        is_cur = rm.room_id == current_room_id
        is_exit = rm.room_id == 0
        is_sanctum = rm.archetype == "sun_sanctum"

        if is_cur:
            bg_col = color.rgb32(255, 224, 96)
        elif is_exit:
            bg_col = color.rgb32(88, 196, 132)
        elif is_sanctum:
            bg_col = color.rgb32(246, 162, 54)
        else:
            bg_col = color.rgb32(158, 124, 88)

        blk = _ui_layer(
            Entity(
                parent=parent,
                model="quad",
                position=(rx, ry),
                scale=(cell_sz, cell_sz),
                color=bg_col,
            ),
            bin_base + 2,
        )
        created.append(blk)

        # Compact landmark corner pips (portal = gold TR, chest = amber TL, interactive = cyan BR)
        lm_tags = tomb_room_landmark_tags(rm)
        if lm_tags:
            pip_s = cell_sz * 0.24
            pip_off = cell_sz * 0.34
            for tag in lm_tags:
                if tag == "portal":
                    px_l, py_l, pcol = rx + pip_off, ry + pip_off, color.rgb32(255, 224, 96)
                elif tag == "chest":
                    px_l, py_l, pcol = rx - pip_off, ry + pip_off, color.rgb32(255, 166, 62)
                else:
                    px_l, py_l, pcol = rx + pip_off, ry - pip_off, color.rgb32(118, 242, 255)
                lm_pip = _ui_layer(
                    Entity(
                        parent=parent,
                        model="quad",
                        position=(px_l, py_l),
                        scale=(pip_s, pip_s),
                        color=pcol,
                    ),
                    bin_base + 7,
                )
                created.append(lm_pip)

        if is_cur:
            if has_compass:
                # Crisp rotating directional arrow inside the current room block once Tomb Compass is obtained
                arrow_sc = cell_sz * (0.68 if not show_labels else 0.56)
                arrow_y = ry if not show_labels else ry - cell_sz * 0.14
                player_arrow = _ui_layer(
                    Entity(
                        parent=parent,
                        model=_create_arrow_mesh(),
                        position=(rx, arrow_y),
                        scale=(arrow_sc, arrow_sc, 1.0),
                        rotation_z=heading_arrow_rotation_z(facing_deg),
                        color=color.rgb32(28, 20, 18),
                        double_sided=True,
                    ),
                    bin_base + 5,
                )
                created.append(player_arrow)
            else:
                # Classic directionless player center pip before finding the Tomb Compass
                pip = _ui_layer(
                    Entity(
                        parent=parent,
                        model="quad",
                        position=(rx, ry if not show_labels else ry - cell_sz * 0.14),
                        scale=(cell_sz * 0.34, cell_sz * 0.34),
                        color=color.rgb32(28, 22, 18),
                    ),
                    bin_base + 4,
                )
                created.append(pip)

        if show_labels:
            lbl = "EX" if is_exit else f"{rm.room_id + 1:02d}"
            tcol = color.rgb32(20, 16, 14) if (is_cur or is_exit or is_sanctum) else color.rgb32(246, 238, 224)
            t = _ui_layer(
                Text(
                    parent=parent,
                    text=lbl,
                    origin=(0, 0),
                    position=(rx, ry + (cell_sz * 0.02 if not is_cur else cell_sz * 0.30)),
                    scale=0.52 if step >= 0.055 else 0.44,
                    color=tcol,
                    use_tags=False,
                ),
                bin_base + 6,
            )
            created.append(t)

    return created, player_arrow


class _DraggableCornerPanel:
    """Shared Unlock / Drag / Re-lock behavior for corner minimaps (never used on Full Screen Map)."""

    def _init_drag_controls(
        self,
        *,
        base_cx: float,
        base_cy: float,
        panel_w: float,
        panel_h: float,
        lock_pos: tuple[float, float],
        lock_size: tuple[float, float] = (0.094, 0.024),
    ) -> None:
        self._base_cx: float = base_cx
        self._base_cy: float = base_cy
        self._panel_w: float = panel_w
        self._panel_h: float = panel_h
        self._lock_pos: tuple[float, float] = lock_pos
        self._lock_size: tuple[float, float] = lock_size
        self.locked: bool = True
        self._dragging: bool = False
        self._drag_offset: tuple[float, float] = (0.0, 0.0)

        self._unlock_frame = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(base_cx, base_cy),
                scale=(panel_w + 0.010, panel_h + 0.010),
                color=color.rgba32(246, 196, 82, 224),
                enabled=False,
            ),
            11,
        )
        self._lock_btn = PadlockToggleButton(
            parent=self.root,
            position=(lock_pos[0] - 0.031, lock_pos[1]),
            on_click=self.toggle_lock,
            size=0.025,
            base_order=33,
            locked=True,
        )
        self.on_close = None
        self._close_btn = CloseToggleButton(
            parent=self.root,
            position=lock_pos,
            on_click=self._handle_close_click,
            size=0.025,
            base_order=33,
        )

    def _handle_close_click(self) -> None:
        """Hide this corner minimap until its hotkey is used again (owner supplies `on_close`)."""
        self._dragging = False
        self.root.enabled = False
        if self.on_close is not None:
            self.on_close()

    def toggle_lock(self) -> bool:
        """Toggle whether this corner minimap is locked in place or unlocked for dragging."""
        if hasattr(self, "_ensure_built"):
            self._ensure_built()
        self.locked = not self.locked
        if self.locked:
            self._dragging = False
            self._unlock_frame.enabled = False
        else:
            self._unlock_frame.enabled = True
        self._lock_btn.set_locked(self.locked)
        return self.locked

    def _current_center(self) -> tuple[float, float]:
        return (self._base_cx + float(self.root.x), self._base_cy + float(self.root.y))

    def is_pointer_over(self) -> bool:
        """True if the cursor is currently over this visible corner minimap."""
        if not self.root.enabled:
            return False
        cx, cy = self._current_center()
        mx, my = float(mouse.x), float(mouse.y)
        return (
            abs(mx - cx) <= self._panel_w * 0.5 + 0.008
            and abs(my - cy) <= self._panel_h * 0.5 + 0.008
        )

    def _pointer_over_lock_btn(self) -> bool:
        return self._lock_btn.is_pointer_over() or self._close_btn.is_pointer_over()

    def update_drag(self) -> None:
        if self.locked or not self.root.enabled:
            self._dragging = False
            return
        if mouse.left:
            if not self._dragging:
                if self.is_pointer_over() and not self._pointer_over_lock_btn():
                    self._dragging = True
                    self._drag_offset = (
                        float(self.root.x) - float(mouse.x),
                        float(self.root.y) - float(mouse.y),
                    )
            if self._dragging:
                half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
                half_w = self._panel_w * 0.5
                half_h = self._panel_h * 0.5
                raw_cx = self._base_cx + float(mouse.x) + self._drag_offset[0]
                raw_cy = self._base_cy + float(mouse.y) + self._drag_offset[1]
                clamped_cx = max(-half_screen_w + half_w + 0.015, min(half_screen_w - half_w - 0.015, raw_cx))
                clamped_cy = max(-0.5 + 0.010 + half_h, min(0.5 - 0.010 - half_h, raw_cy))
                self.root.x = clamped_cx - self._base_cx
                self.root.y = clamped_cy - self._base_cy
        else:
            self._dragging = False


class TombBlockMiniMap(_DraggableCornerPanel):
    """Compact live fog-of-war block grid mini-map shown in bottom-left while inside the Tomb."""

    def __init__(self, parent: Entity) -> None:
        self.root = Entity(parent=parent, enabled=False)
        self._built: bool = False
        self.on_close = None
        self.locked: bool = True
        self._dragging: bool = False
        self._drag_offset: tuple[float, float] = (0.0, 0.0)
        self._base_cx: float = -0.67
        self._base_cy: float = -0.255
        self._panel_w: float = 0.40
        self._panel_h: float = 0.335
        self._grid_entities: list[Entity] = []
        self._player_arrow: Entity | None = None
        self._last_facing_deg: float = 0.0
        self._last_hdg_str: str = ""
        self._has_compass: bool = True

    def _ensure_built(self) -> None:
        """Build the dungeon minimap frame and compass on first use."""
        if self._built:
            return
        self._built = True
        saved_close = self.on_close
        self._init_drag_controls(
            base_cx=-0.67,
            base_cy=-0.255,
            panel_w=0.40,
            panel_h=0.335,
            lock_pos=(-0.4885, -0.106),  # top-right corner (close icon; padlock sits to its left)
            lock_size=(0.092, 0.024),
        )
        if saved_close is not None:
            self.on_close = saved_close
        self._bg = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(-0.67, -0.255),
                scale=(0.40, 0.335),
                color=color.rgba32(16, 13, 16, 226),
            ),
            12,
        )
        self._title = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(-0.855, -0.102),
                scale=0.60,
                color=color.rgb32(246, 214, 134),
                use_tags=False,
            ),
            30,
        )
        self._footer = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(-0.855, -0.376),
                scale=0.56,
                color=color.rgb32(198, 206, 222),
                use_tags=False,
            ),
            30,
        )
        self._grid_holder = Entity(parent=self.root)

        # Compact Compass Rose in top-right corner of the minimap panel (always active inside tombs!)
        self._compass_root = Entity(parent=self.root, enabled=True)
        cx_c, cy_c = -0.515, -0.155
        _ui_layer(
            Entity(
                parent=self._compass_root,
                model="quad",
                position=(cx_c, cy_c),
                scale=(0.072, 0.072),
                color=color.rgba32(28, 24, 34, 236),
            ),
            24,
        )
        # Subtle compass crosshairs
        _ui_layer(
            Entity(parent=self._compass_root, model="quad", position=(cx_c, cy_c), scale=(0.048, 0.002), color=color.rgba32(118, 128, 152, 140)),
            25,
        )
        _ui_layer(
            Entity(parent=self._compass_root, model="quad", position=(cx_c, cy_c), scale=(0.002, 0.048), color=color.rgba32(118, 128, 152, 140)),
            25,
        )
        # Cardinal letters around the dial (N highlighted in warm gold-red)
        for lbl, ox, oy, rgb in (
            ("N", 0.0, 0.029, (255, 118, 86)),
            ("S", 0.0, -0.029, (168, 178, 198)),
            ("E", 0.029, 0.0, (168, 178, 198)),
            ("W", -0.029, 0.0, (168, 178, 198)),
        ):
            _ui_layer(
                Text(
                    parent=self._compass_root,
                    text=lbl,
                    origin=(0, 0),
                    position=(cx_c + ox, cy_c + oy),
                    scale=0.38,
                    color=color.rgb32(*rgb),
                    use_tags=False,
                ),
                31,
            )
        # Live rotating compass needle showing player's exact facing direction
        self._compass_needle = _ui_layer(
            Entity(
                parent=self._compass_root,
                model=_create_arrow_mesh(),
                position=(cx_c, cy_c),
                scale=(0.030, 0.030, 1.0),
                rotation_z=0.0,
                color=color.rgb32(255, 214, 86),
                double_sided=True,
            ),
            32,
        )
        self._heading_text = _ui_layer(
            Text(
                parent=self._compass_root,
                text="N",
                origin=(0, 0),
                position=(cx_c, cy_c - 0.048),
                scale=0.46,
                color=color.rgb32(255, 224, 126),
                use_tags=False,
            ),
            31,
        )

    def set_visible(self, vis: bool) -> None:
        if vis:
            self._ensure_built()
        if self.root.enabled != vis:
            self.root.enabled = vis

    def update_heading(self, facing_deg: float) -> None:
        """Rotate both the minimap compass needle and the in-room player arrow smoothly when compass is unlocked."""
        if not self._built:
            self._last_facing_deg = facing_deg
            return
        self.update_drag()
        self._last_facing_deg = facing_deg
        if not self._has_compass:
            return
        rot_z = heading_arrow_rotation_z(facing_deg)
        self._compass_needle.rotation_z = rot_z
        if self._player_arrow is not None:
            self._player_arrow.rotation_z = rot_z
        hdg = compass_dir(facing_deg)
        if self._last_hdg_str != hdg:
            self._last_hdg_str = hdg
            self._heading_text.text = hdg

    def refresh(self, dungeon: TombDungeon, current_room_id: int, facing_deg: float | None = None) -> None:
        self._ensure_built()
        for e in self._grid_entities:
            destroy(e)
        self._grid_entities.clear()
        self._player_arrow = None

        if facing_deg is not None:
            self._last_facing_deg = facing_deg

        self._has_compass = bool(dungeon.has_compass)
        if self._compass_root.enabled != self._has_compass:
            self._compass_root.enabled = self._has_compass

        spec = dungeon.get_room(current_room_id)
        total = len(dungeon.rooms)
        prefix = (
            "CAVERNS MAP"
            if dungeon.theme == "echoing_caverns"
            else (
                "OSSUARY MAP"
                if dungeon.theme == "the_ossuary"
                else (
                    "FANE MAP"
                    if dungeon.theme == "desecrated_fane"
                    else ("VALOR MAP" if dungeon.theme == "valor" else "TOMB MAP")
                )
            )
        )
        title_s = f"{prefix} ({dungeon.visited_count}/{total})  [M]"
        if self._title.text != title_s:
            self._title.text = title_s

        door_parts: list[str] = []
        for d in ("N", "S", "E", "W"):
            if d not in spec.doors:
                continue
            tid = spec.doors[d]
            if tid == OVERWORLD_EXIT_ID:
                door_parts.append(f"{d}:EXIT")
            else:
                tgt = dungeon.get_room(tid)
                door_parts.append(f"{d}:#{tid + 1:02d}" if tgt.visited else f"{d}:?")

        foot_s = f"#{spec.room_id + 1:02d} {spec.name[:24]}\nDOORS: {' '.join(door_parts)}"
        if self._footer.text != foot_s:
            self._footer.text = foot_s

        self._grid_entities, self._player_arrow = _render_tomb_grid_blocks(
            parent=self._grid_holder,
            dungeon=dungeon,
            current_room_id=current_room_id,
            center_x=-0.70 if self._has_compass else -0.67,
            center_y=-0.240,
            box_w=0.29 if self._has_compass else 0.35,
            box_h=0.21,
            bin_base=16,
            show_labels=False,
            facing_deg=self._last_facing_deg,
            has_compass=self._has_compass,
        )
        self.update_heading(self._last_facing_deg)


# The Full Map is a top-level overlay: lift its draw-bin orders above every other HUD window
# (inventory ~100-150, shops, modals ~200) so nothing underneath bleeds through.
FULL_MAP_LAYER_BOOST = 400


def _fm_layer(ent: Entity, order: int) -> Entity:
    return _ui_layer(ent, order + FULL_MAP_LAYER_BOOST)


def _boost_layers(node: Entity) -> None:
    """Raise the 'fixed' bin order of every already-binned descendant by FULL_MAP_LAYER_BOOST."""
    for ch in list(getattr(node, "children", ())):
        try:
            name = ch.getBinName()
            if name:
                ch.setBin(name, int(ch.getBinDrawOrder()) + FULL_MAP_LAYER_BOOST)
        except Exception:
            note_swallowed()
        _boost_layers(ch)


# Realm map layout, in window units (the window is 1.36 x 0.80, centred on 0, 0)
MAP_H = 0.680
MAP_W = MAP_H * pixel_map.ART_W / pixel_map.ART_H
MAP_X = -0.659 + MAP_W * 0.5
MAP_Y = -0.025
PANEL_L, PANEL_R = MAP_X + MAP_W * 0.5 + 0.016, 0.659
PANEL_GAP = 0.012
PANEL_RGB = (240, 224, 184)
PANEL_INK = (58, 36, 28)
PANEL_DIM = (116, 84, 60)
TAB_Y, TAB_H, TABS_R = 0.3815, 0.027, 0.220     # right edge: clear of the clock and coordinates
SIDE_TABS = ((False, "Mainland", 0.100), (True, "Far Shore", 0.100))


class FullMapOverlay:
    """Toggleable [M] Full Map overlay for both the fog-of-war Tomb Block Map and Overworld Coordinate Map."""

    def __init__(self) -> None:
        self.is_open: bool = False
        self.root = Entity(parent=camera.ui, enabled=False)
        # Set by the game: called when the close icon is clicked (the game owns HUD restore logic).
        self.on_close = None
        self.locked: bool = True
        self._dragging: bool = False
        self._drag_offset: tuple[float, float] = (0.0, 0.0)
        self._built: bool = False
        self._last_status_line: str = ""
        self._last_hover_hint: str = ""
        self._content_entities: list[Entity] = []
        self._overworld_tex: Texture | None = None
        self._overworld_region: pixel_map.Region | None = None
        self._farshore_tex: Texture | None = None
        self._fort_tex: dict[tuple[Any, ...], Texture] = {}
        self._wagon_tex: dict[bool | str, Texture] = {}
        self._map_click_region: pixel_map.Region | None = None
        self._fort_hitboxes: list[tuple[str, str, float, float, float, float]] = []
        self._on_travel_outpost: Callable[[str], str | None] | None = None
        self._on_travel_biome: Callable[[str], str | None] | None = None
        self._side_tabs: list[tuple[bool, float, float]] = []  # `(far_side, centre x, width)` of the realm map's two tabs
        self._redraw_side: Callable[[bool], None] | None = None
        self._shown_far: bool = False
        self._notice_until: float = 0.0
        self._notice_text_str: str = ""

    def _ensure_built(self) -> None:
        """Build the full-screen map frame with its lock and close icons on first use."""
        if self._built:
            return
        self._built = True

        self._backdrop = _fm_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(1.36, 0.80),
                color=color.rgba32(14, 16, 26, 244),
            ),
            50,
        )
        self.header = _fm_layer(
            Text(
                parent=self.root,
                text="",
                origin=(-0.5, 0.0),
                position=(-0.64, 0.360),
                scale=0.76,
                color=color.rgb32(252, 220, 126),
                use_tags=False,
            ),
            62,
        )
        self.status_top_right = _fm_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0.5, 0.0),
                position=(0.64, 0.360),
                scale=0.68,
                color=color.rgb32(226, 238, 255),
                use_tags=False,
            ),
            62,
        )
        self._last_status_line: str = ""
        self.coord_line = _fm_layer(
            Text(
                parent=self.root,
                text="",
                position=(-0.64, 0.315),
                scale=0.68,
                color=color.rgb32(174, 218, 246),
                use_tags=False,
            ),
            62,
        )
        self.legend = _fm_layer(
            Text(
                parent=self.root,
                text="",
                position=(-0.64, -0.352),
                scale=0.66,
                color=color.rgb32(188, 198, 216),
                use_tags=False,
            ),
            62,
        )
        self.hover_hint = _fm_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0.5, 0.0),
                position=(0.659, -0.382),
                scale=0.66,
                color=color.rgb32(252, 224, 134),
                use_tags=False,
            ),
            62,
        )

        self._content_holder = Entity(parent=self.root)

        # Unlock frame (gold outline shown while the map is unlocked for dragging)
        self._unlock_frame = _fm_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(1.37, 0.81),
                color=color.rgba32(246, 196, 82, 224),
                enabled=False,
            ),
            49,
        )
        # Top-right lock + close icons (same layout as the other windows)
        self._close_btn = CloseToggleButton(
            parent=self.root,
            position=(0.68 - 0.0185, 0.40 - 0.0185),
            on_click=self._handle_close_click,
            size=0.025,
            base_order=70 + FULL_MAP_LAYER_BOOST,
        )
        self._lock_btn = PadlockToggleButton(
            parent=self.root,
            position=(0.68 - 0.0185 - 0.031, 0.40 - 0.0185),
            on_click=self.toggle_lock,
            size=0.025,
            base_order=70 + FULL_MAP_LAYER_BOOST,
            locked=True,
        )

        # Floating click-feedback callout shown near a clicked location when travel is refused
        self._notice_root = Entity(parent=self.root, enabled=False)
        self._notice_border = _fm_layer(
            Entity(
                parent=self._notice_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(0.36, 0.07),
                color=color.rgb32(*pixel_map.INK),
            ),
            72,
        )
        self._notice_accent = _fm_layer(
            Entity(
                parent=self._notice_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(0.354, 0.064),
                color=color.rgb32(198, 72, 62),
            ),
            73,
        )
        self._notice_bg = _fm_layer(
            Entity(
                parent=self._notice_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(0.348, 0.058),
                color=color.rgba32(36, 20, 22, 248),
            ),
            74,
        )
        self._notice_label = _fm_layer(
            Text(
                parent=self._notice_root,
                text="",
                origin=(0.0, 0.0),
                position=(0.0, 0.0),
                scale=0.58,
                color=color.rgb32(255, 228, 214),
                use_tags=False,
            ),
            75,
        )

    def _clear_content(self) -> None:
        for e in self._content_entities:
            destroy(e)
        self._content_entities.clear()
        self._fort_hitboxes.clear()
        self._map_click_region = None
        self._on_travel_outpost = None
        self._on_travel_biome = None
        self._side_tabs.clear()
        self._redraw_side = None
        if self._built and self._last_hover_hint:
            self._last_hover_hint = ""
            self.hover_hint.text = ""
        self._hide_click_notice()

    def _hide_click_notice(self) -> None:
        self._notice_until = 0.0
        self._notice_text_str = ""
        if self._built and self._notice_root.enabled:
            self._notice_root.enabled = False

    def show_click_notice(self, message: str, lx: float, ly: float, duration: float = 3.5) -> None:
        """Display a brief refusal callout near local map coordinates `(lx, ly)`."""
        self._ensure_built()
        lines = textwrap.wrap(message.strip(), width=36) or [message.strip()]
        wrapped = "\n".join(lines)
        max_chars = max(len(line) for line in lines)
        box_w = max(0.24, min(0.56, max_chars * 0.0112 + 0.038))
        box_h = max(0.048, len(lines) * 0.026 + 0.024)

        # Position just above the click; flip below if near the top edge, and clamp inside the map window
        ny = ly + box_h * 0.5 + 0.024
        if ny + box_h * 0.5 > 0.355:
            ny = ly - box_h * 0.5 - 0.024
        nx = max(-0.655 + box_w * 0.5, min(0.655 - box_w * 0.5, lx))
        ny = max(-0.355 + box_h * 0.5, min(0.355 - box_h * 0.5, ny))

        self._notice_border.scale = (box_w + 0.010, box_h + 0.010)
        self._notice_accent.scale = (box_w + 0.004, box_h + 0.004)
        self._notice_bg.scale = (box_w, box_h)
        self._notice_label.text = wrapped
        self._notice_root.position = (nx, ny)
        self._notice_root.enabled = True
        self._notice_text_str = message
        self._notice_until = time.monotonic() + float(duration)

    def travel_target_at(self, mx: float, my: float) -> tuple[str, str, str] | None:
        """Return `('outpost', site_id, name)` or `('biome', biome_id, label)` under screen point `(mx, my)`."""
        if not self.is_open or not self.locked:
            return None
        lx = float(mx) - float(self.root.x)
        ly = float(my) - float(self.root.y)
        if self._on_travel_outpost is not None:
            for site_id, site_name, hx, hy, hw, hh in self._fort_hitboxes:
                if abs(lx - hx) <= hw * 0.5 and abs(ly - hy) <= hh * 0.5:
                    return ("outpost", site_id, site_name)
        if self._map_click_region is not None and self._on_travel_biome is not None:
            cell = MAP_W / pixel_map.ART_W
            ax = (lx - (MAP_X - MAP_W * 0.5)) / cell
            ay = (MAP_Y + MAP_H * 0.5 - ly) / cell
            bid = pixel_map.region_biome_at_art(self._map_click_region, ax, ay)
            if bid is not None and bid in FAST_TRAVEL_SPOTS:
                return ("biome", bid, FAST_TRAVEL_SPOTS[bid].label)
        return None

    @property
    def has_sides(self) -> bool:
        """True while the realm map offers its Mainland and Far Shore tabs."""
        return self.is_open and bool(self._side_tabs)

    def switch_side(self, far_side: bool | None = None) -> None:
        """Show the other side of the sea, or the one asked for."""
        want = not self._shown_far if far_side is None else far_side
        if self.has_sides and want != self._shown_far and self._redraw_side is not None:
            self._redraw_side(want)

    def _side_tab_at(self, mx: float, my: float) -> bool | None:
        """The side whose tab is under screen point `(mx, my)`; None when there is no tab there."""
        if not self.has_sides:
            return None
        lx, ly = float(mx) - float(self.root.x), float(my) - float(self.root.y)
        for far_side, cx, w in self._side_tabs:
            if abs(lx - cx) <= w * 0.5 and abs(ly - TAB_Y) <= TAB_H * 0.5:
                return far_side
        return None

    @staticmethod
    def _pointer_xy() -> tuple[float, float] | None:
        try:
            return float(mouse.x), float(mouse.y)
        except Exception:
            return None

    def handle_click(self, mx: float | None = None, my: float | None = None) -> bool:
        """Switch side on a tab, or fast travel to a fort or biome. Returns True when the click lands on one."""
        if mx is None or my is None:
            pt = self._pointer_xy()
            if pt is None:
                return False
            mx, my = pt
        side = self._side_tab_at(mx, my)
        if side is not None:
            self.switch_side(side)
            return True
        hit = self.travel_target_at(mx, my)
        if hit is None:
            self._hide_click_notice()
            return False
        lx = float(mx) - float(self.root.x)
        ly = float(my) - float(self.root.y)
        kind, target_id, _label = hit
        reason: str | None = None
        if kind == "outpost" and self._on_travel_outpost is not None:
            reason = self._on_travel_outpost(target_id)
        elif kind == "biome" and self._on_travel_biome is not None:
            reason = self._on_travel_biome(target_id)
        else:
            return False
        if reason and self.is_open:
            self.show_click_notice(reason, lx, ly)
        return True

    def update_status(self, status_line: str) -> None:
        """Update the top-right Time / FPS / Coordinates readout on the Full Map."""
        self._ensure_built()
        if self._last_status_line != status_line:
            self._last_status_line = status_line
            self.status_top_right.text = status_line
        self.update_drag()
        if self._notice_root.enabled and time.monotonic() >= self._notice_until:
            self._hide_click_notice()
        pt = self._pointer_xy()
        hit = self.travel_target_at(*pt) if pt is not None else None
        if hit is None:
            hint = ""
        elif hit[0] == "outpost":
            hint = f"Click to travel: {hit[2]}"
        else:
            hint = f"Click to fast travel: {hit[2]}"
        if self._last_hover_hint != hint:
            self._last_hover_hint = hint
            self.hover_hint.text = hint

    def _handle_close_click(self) -> None:
        self._dragging = False
        if self.on_close is not None:
            self.on_close()
        else:
            self.close_map()

    def toggle_lock(self) -> bool:
        """Toggle whether the Full Map is locked in place or unlocked for dragging."""
        self._ensure_built()
        self.locked = not self.locked
        if self.locked:
            self._dragging = False
        self._unlock_frame.enabled = not self.locked
        self._lock_btn.set_locked(self.locked)
        return self.locked

    def is_pointer_over(self) -> bool:
        if not self.is_open:
            return False
        return (
            abs(float(mouse.x) - float(self.root.x)) <= 0.68
            and abs(float(mouse.y) - float(self.root.y)) <= 0.40
        )

    def update_drag(self) -> None:
        if self.locked or not self.is_open:
            self._dragging = False
            return
        if mouse.left:
            if not self._dragging:
                if (
                    self.is_pointer_over()
                    and not self._lock_btn.is_pointer_over()
                    and not self._close_btn.is_pointer_over()
                    and self._side_tab_at(mouse.x, mouse.y) is None
                ):
                    self._dragging = True
                    self._drag_offset = (float(self.root.x) - float(mouse.x), float(self.root.y) - float(mouse.y))
            if self._dragging:
                half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
                nx = float(mouse.x) + self._drag_offset[0]
                ny = float(mouse.y) + self._drag_offset[1]
                lim_x = max(0.0, half_screen_w - 0.68)
                lim_y = max(0.0, 0.5 - 0.40)
                self.root.x = max(-lim_x, min(lim_x, nx))
                self.root.y = max(-lim_y, min(lim_y, ny))
        else:
            self._dragging = False

    def close_map(self) -> None:
        self.is_open = False
        self._dragging = False
        self.root.enabled = False
        self._clear_content()

    def open_tomb_map(
        self,
        dungeon: TombDungeon,
        current_room_id: int,
        px: float,
        py: float,
        pz: float,
        facing_deg: float = 0.0,
    ) -> None:
        """Draw the whole dungeon's room grid with doors and the player's position and heading."""
        self._ensure_built()
        self.is_open = True
        self.root.enabled = True
        self._clear_content()
        self._style_frame(False)

        spec = dungeon.get_room(current_room_id)
        total = len(dungeon.rooms)
        has_compass = bool(dungeon.has_compass)
        self.header.text = f"{dungeon.display_name.upper()} — EXPLORED BLOCK MAP  ({dungeon.visited_count}/{total} CHAMBERS DISCOVERED)"
        self.coord_line.enabled = True
        if has_compass:
            hdg = compass_dir(facing_deg)
            self.coord_line.text = (
                f"ROOM #{spec.room_id + 1:02d}: {spec.name}  |  FACING: {hdg}  |  "
                f"{format_tomb_coords(spec, px, py, pz, dungeon.seed)}"
            )
            self.legend.text = (
                "[GOLD ARROW] You + Heading   [GREEN 'EX'] Exit (0,0)   [TAN] Explored   "
                "[CYAN NUB] Unexplored Door   [M / Esc] Close"
            )
        else:
            self.coord_line.text = (
                f"ROOM #{spec.room_id + 1:02d}: {spec.name}  |  COMPASS: UNFOUND  |  "
                f"{format_tomb_coords(spec, px, py, pz, dungeon.seed)}"
            )
            self.legend.text = (
                "[GOLD] You (Find Compass Chest for heading)   [GREEN 'EX'] Exit (0,0)   "
                "[CYAN NUB] Unexplored Door   [M / Esc] Close"
            )

        # Crisp dark map canvas inside overlay
        canvas = _ui_layer(
            Entity(
                parent=self._content_holder,
                model="quad",
                position=(0.0, -0.015),
                scale=(1.26, 0.58),
                color=color.rgba32(20, 17, 22, 236),
            ),
            52,
        )
        self._content_entities.append(canvas)

        blocks, _ = _render_tomb_grid_blocks(
            parent=self._content_holder,
            dungeon=dungeon,
            current_room_id=current_room_id,
            center_x=0.0,
            center_y=-0.015,
            box_w=1.18,
            box_h=0.52,
            bin_base=54,
            show_labels=True,
            facing_deg=facing_deg,
            has_compass=has_compass,
        )
        self._content_entities.extend(blocks)
        _boost_layers(self._content_holder)

    def open_city_map(
        self,
        city_data,
        px: float,
        py: float,
        pz: float,
        facing_deg: float = 0.0,
    ) -> None:
        """Render the full Old Cinderstead cursed-city map with fog-of-war, districts, bosses, chests, and portals."""
        from world.cinder_city_data import (
            CITY_MAX_X,
            CITY_MAX_Z,
            CITY_MIN_X,
            CITY_MIN_Z,
            CITY_NORTH_RITUAL_POS,
            CITY_SOUTH_RITUAL_POS,
            DISTRICTS,
        )
        from core.cinder_wards import FACTION_LABEL_RGB, FACTION_NAMES

        self._ensure_built()
        self.is_open = True
        self.root.enabled = True
        self._clear_content()
        self._style_frame(False)

        disc = len(city_data.discovered_districts)
        total_d = len(DISTRICTS)
        dist_lbl = city_data.district_label(px, pz)
        self.header.text = f"OLD CINDERSTEAD — THE CURSED WARD  ({disc}/{total_d} DISTRICTS DISCOVERED)"
        self.coord_line.enabled = True
        self.coord_line.text = f"DISTRICT: {dist_lbl}  |  {format_overworld_coords(px, py, pz, facing_deg)}"
        self.legend.text = (
            "[GOLD ARROW] You   [GREEN] Ritual Exit   [CRIMSON] Boss   "
            "[AMBER] Chest   STREETS: [ORANGE] Flagellants [YELLOW] Scavengers [VIOLET] Star Cult   [M / Esc] Close"
        )

        map_w, map_h = 0.56, 0.58
        map_cx, map_cy = 0.0, -0.015
        span_x = CITY_MAX_X - CITY_MIN_X
        span_z = CITY_MAX_Z - CITY_MIN_Z

        def _to_ui(wx: float, wz: float) -> tuple[float, float]:
            u = (wx - CITY_MIN_X) / span_x
            v = (wz - CITY_MIN_Z) / span_z
            return (map_cx + (u - 0.5) * map_w, map_cy + (v - 0.5) * map_h)

        # Backing frame + rasterized city map texture
        frame = _ui_layer(
            Entity(
                parent=self._content_holder,
                model="quad",
                position=(map_cx, map_cy),
                scale=(map_w + 0.024, map_h + 0.024),
                color=color.rgba32(14, 18, 16, 240),
            ),
            51,
        )
        self._content_entities.append(frame)

        tex = _build_city_map_texture(city_data, size=192)
        canvas = _ui_layer(
            Entity(
                parent=self._content_holder,
                model="quad",
                position=(map_cx, map_cy),
                scale=(map_w, map_h),
                texture=tex,
                color=color.white,
            ),
            52,
        )
        self._content_entities.append(canvas)

        # Ritual circle exit markers
        for rlbl, (rx, rz) in (("RITUAL EXIT", CITY_SOUTH_RITUAL_POS), ("SANCTUM EXIT", CITY_NORTH_RITUAL_POS)):
            if not city_data.is_cell_explored(rx, rz):
                continue
            ux, uy = _to_ui(rx, rz)
            dot = _ui_layer(
                Entity(parent=self._content_holder, model="quad", position=(ux, uy), scale=(0.018, 0.018), color=color.rgb32(118, 255, 134)),
                56,
            )
            self._content_entities.append(dot)
            lbl = _ui_layer(
                Text(parent=self._content_holder, text=rlbl, position=(ux, uy + 0.018), origin=(0, 0), scale=0.46, color=color.rgb32(174, 255, 186), use_tags=False),
                58,
            )
            self._content_entities.append(lbl)

        # Active loot chests (explored cells only)
        for ch in city_data.active_chests():
            if not city_data.is_cell_explored(ch.x, ch.z):
                continue
            ux, uy = _to_ui(ch.x, ch.z)
            dot = _ui_layer(
                Entity(parent=self._content_holder, model="quad", position=(ux, uy), scale=(0.014, 0.014), color=color.rgb32(255, 206, 86)),
                56,
            )
            self._content_entities.append(dot)

        # Wyrdstone veins: where you have been, or anywhere while the Wyrdstone in your pack answers them
        for dep in city_data.ore_deposits:
            if dep.is_depleted or not (city_data.wyrd_sight or city_data.is_cell_explored(dep.x, dep.z)):
                continue
            self._content_entities.append(_ui_layer(
                Entity(parent=self._content_holder, model="quad", position=_to_ui(dep.x, dep.z), scale=(0.012, 0.012), color=color.rgb32(134, 255, 118)),
                56,
            ))

        # Living bosses (explored cells only)
        for boss in city_data.active_bosses():
            if not city_data.is_cell_explored(boss.x, boss.z):
                continue
            ux, uy = _to_ui(boss.x, boss.z)
            dot = _ui_layer(
                Entity(parent=self._content_holder, model="quad", position=(ux, uy), scale=(0.020, 0.020), color=color.rgb32(255, 68, 74)),
                57,
            )
            self._content_entities.append(dot)

        # Discovered district labels
        for d in DISTRICTS:
            if d.district_id not in city_data.discovered_districts:
                continue
            ux, uy = _to_ui(d.center_x, d.center_z)
            short_lbl = d.label.split("—")[0].strip()
            holder = city_data.snapshot.holders.get(d.district_id)
            if holder is not None:
                short_lbl += f"\n{FACTION_NAMES[holder]}"
            txt = _ui_layer(
                Text(
                    parent=self._content_holder,
                    text=short_lbl,
                    position=(ux, uy),
                    origin=(0, 0),
                    scale=0.50,
                    color=color.rgb32(*(FACTION_LABEL_RGB[holder] if holder else (228, 236, 224))),
                    use_tags=False,
                ),
                58,
            )
            self._content_entities.append(txt)

        # Live player heading arrow
        pux, puy = _to_ui(px, pz)
        arrow = _ui_layer(
            Entity(
                parent=self._content_holder,
                model=_create_arrow_mesh(),
                position=(pux, puy),
                scale=(0.028, 0.028, 1.0),
                rotation_z=heading_arrow_rotation_z(facing_deg),
                color=color.rgb32(255, 238, 92),
                double_sided=True,
            ),
            60,
        )
        self._content_entities.append(arrow)
        _boost_layers(self._content_holder)

    def _quad(self, x: float, y: float, w: float, h: float, rgb: tuple[int, ...], order: int, **kw: Any) -> Entity:
        """A flat rectangle on the map window, centred at `(x, y)`."""
        ent = Entity(
            parent=self._content_holder, model="quad", position=(x, y), scale=(w, h),
            color=color.rgba32(*rgb) if len(rgb) == 4 else color.rgb32(*rgb), **kw,
        )
        self._content_entities.append(_ui_layer(ent, order))
        return ent

    def _picture(self, tex: Texture, x: float, y: float, w: float, h: float, order: int, **kw: Any) -> Entity:
        ent = Entity(parent=self._content_holder, model="quad", position=(x, y), scale=(w, h), texture=tex, color=color.white, **kw)
        self._content_entities.append(_ui_layer(ent, order))
        return ent

    def _text(self, text: str, x: float, y: float, scale: float, rgb: tuple[int, int, int], align: float = -0.5) -> Text:
        """One line of text. `align` is -0.5 for left, 0 for centred, 0.5 for right."""
        ent = Text(parent=self._content_holder, text=text, origin=(align, 0), position=(x, y), scale=scale,
                   color=color.rgb32(*rgb), use_tags=False)
        self._content_entities.append(_ui_layer(ent, 61))
        return ent

    def _panel(self, top: float, height: float, title: str) -> None:
        """A cream side panel with a ruled heading."""
        cx, cy = (PANEL_L + PANEL_R) * 0.5, top - height * 0.5
        self._quad(cx, cy, PANEL_R - PANEL_L, height, pixel_map.INK, 57)
        self._quad(cx, cy, PANEL_R - PANEL_L - 0.006, height - 0.006, PANEL_RGB, 58)
        self._text(title, PANEL_L + 0.017, top - 0.023, 0.74, PANEL_INK)
        self._quad(cx, top - 0.041, PANEL_R - PANEL_L - 0.030, 0.0018, PANEL_DIM, 59)

    def _style_frame(self, pixel: bool) -> None:
        """Dress the shared window for the realm map, or restore it for the tomb and city maps."""
        self._backdrop.color = color.rgba32(*((56, 38, 46, 252) if pixel else (14, 16, 26, 244)))
        self.header.position = (-0.659, 0.3815) if pixel else (-0.64, 0.360)
        self.status_top_right.position = (0.598, 0.3815) if pixel else (0.64, 0.360)
        self.legend.position = (-0.659, -0.382) if pixel else (-0.64, -0.352)

    def _fort_texture(self, *key: Any) -> Texture:
        """Cached fort sprite for `(name, rgb, tier, travel, ruined, mark_rgb, flip)`."""
        tex = self._fort_tex.get(key)
        if tex is None:
            name, rgb, tier, travel, ruined, mark_rgb, flip = key
            tex = self._fort_tex[key] = _pil_texture(pixel_map.fort_sprite(
                name, rgb, tier, travel=travel, ruined=ruined, mark_rgb=mark_rgb, flip=flip))
        return tex

    def open_overworld_map(
        self,
        world: WorldData,
        profile: PlayerProfile,
        px: float,
        py: float,
        pz: float,
        yaw_deg: float,
        *,
        on_travel_outpost: Callable[[str], str | None] | None = None,
        on_travel_biome: Callable[[str], str | None] | None = None,
        location_label: str | None = None,
    ) -> None:
        """Open the realm map on the player's side of the sea. Once the voyage is open, tabs show the other side too."""

        def draw(far_side: bool) -> None:
            self._draw_realm_map(
                world, profile, px, pz, yaw_deg, far_side, on_travel_outpost, on_travel_biome, location_label)
            self._redraw_side = draw

        draw(bool(farshore.is_far(px)))

    def _draw_realm_map(
        self, world: WorldData, profile: PlayerProfile, px: float, pz: float, yaw_deg: float, at_far: bool,
        on_travel_outpost: Callable[[str], str | None] | None, on_travel_biome: Callable[[str], str | None] | None,
        location_label: str | None,
    ) -> None:
        """One side's painted terrain (`ui/pixel_map.py`) with live forts, supply wagons and the player on top.

        `at_far` is the side shown. Travel is offered only on the side the player is on: only Orlan's ship crosses.
        """
        self._ensure_built()
        self.is_open = True
        self.root.enabled = True
        self._clear_content()
        self._style_frame(True)

        self._shown_far = at_far
        player_far = bool(farshore.is_far(px))
        here = player_far == at_far
        if not here:
            on_travel_outpost = on_travel_biome = None
        title = "The Far Shore" if at_far else "The Realm of Mesa"
        self.header.text = f"{title}  ({location_label})" if location_label and here else title
        self.coord_line.text = ""
        self.coord_line.enabled = False
        self.legend.text = (
            "[M] / [Esc] Close"
            if at_far or on_travel_biome is None
            else "Click a region or fort to fast travel   ·   [M] / [Esc] Close"
        )
        if profile.far_shore.unlocked or player_far:
            self._draw_side_tabs(at_far)
            self.legend.text = f"[Tab] {'Mainland' if at_far else 'Far Shore'}   ·   {self.legend.text}"

        if at_far:
            if self._farshore_tex is None:
                self._farshore_tex = _pil_texture(pixel_map.paint_farshore(world))
            map_tex, frame = self._farshore_tex, pixel_map.farshore_frame()
        else:
            if self._overworld_region is None:
                self._overworld_region = pixel_map.overworld_region()
            if self._overworld_tex is None:
                self._overworld_tex = _pil_texture(pixel_map.paint_overworld(world, reg=self._overworld_region))
            map_tex, frame = self._overworld_tex, pixel_map.overworld_frame()
            self._map_click_region = self._overworld_region
            self._on_travel_outpost = on_travel_outpost
            self._on_travel_biome = on_travel_biome
        cell = MAP_W / pixel_map.ART_W          # window units per art pixel
        self._picture(map_tex, MAP_X, MAP_Y, MAP_W, MAP_H, 53)

        def to_ui(ax: float, ay: float) -> tuple[float, float]:
            return MAP_X - MAP_W * 0.5 + ax * cell, MAP_Y + MAP_H * 0.5 - ay * cell

        def w2m(wx: float, wz: float) -> tuple[float, float]:
            return to_ui(*frame.to_art(wx, wz))

        fo = getattr(getattr(profile, "emergence", None), "frontier_outposts", None)
        top = MAP_Y + MAP_H * 0.5
        if fo is not None and not at_far:
            self._draw_frontier_bar(fo)
            self._draw_forts(fo, frame, to_ui, cell, on_travel_outpost)
            top = self._draw_fort_panels(fo, top)
        found = self._draw_strongholds(fo, frame, to_ui, cell) if fo is not None and at_far else False
        if fo is not None and at_far:
            if fo.host.known:
                self._draw_war_bar(fo.host.tide)
            top = self._draw_stronghold_panel(fo.host.strongholds, top)
        self._draw_realm_legend(
            top, here=here, forts=fo is not None and not at_far, travel=on_travel_outpost is not None, strongholds=found and not fo.host.tide.peace,
            beachhead=fo is not None and at_far and fo.host.invasion.held)

        # Supply wagons on the road (`core/supply_wagons.py`): red canvas when raiders have stopped one
        if fo is not None:
            from core.wagon_routes import wagon_xz

            for wag in fo.wagons.wagons:
                gx, gz, _face = wagon_xz(world, wag, fo.hour_fraction)
                if farshore.is_far(gx) == at_far:
                    self._picture(self._wagon_texture(bool(wag.ambushed)), *w2m(gx, gz), 7 * cell, 5 * cell, 57)
            host = fo.crown.march                            # raiders on their way to the castle (`core/crown_seat.py`)
            if host is not None and not at_far:
                gx, gz, _face = wagon_xz(world, host, host.hour_fraction(fo.hour_fraction))
                if "warhost" not in self._wagon_tex:
                    self._wagon_tex["warhost"] = _pil_texture(pixel_map.warhost_sprite())
                self._picture(self._wagon_tex["warhost"], *w2m(gx, gz), 9 * cell, 8 * cell, 58)

            fleet = fo.host.fleet                            # raiders from across the sea (`core/host_war.py`)
            if fleet is not None and not at_far:
                from core.host_war import fleet_xz

                gx, gz, _face = fleet_xz(world, fleet, fo.hour_fraction)
                kind = "fleet" if fleet.at_sea else "warhost"
                if kind not in self._wagon_tex:
                    self._wagon_tex[kind] = _pil_texture(pixel_map.fleet_sprite() if fleet.at_sea else pixel_map.warhost_sprite())
                fx, fy = w2m(gx, gz)
                self._picture(self._wagon_tex[kind], fx, fy, 9 * cell, 8 * cell, 58)
                if fo.host.target_known(rangers=fo.crown.working(fo, "rangers")):
                    from core.frontier_outposts_site import OUTPOST_SITE_BY_ID

                    goal = OUTPOST_SITE_BY_ID[fleet.target]
                    tx, ty = w2m(goal.x, goal.z)
                    for i in range(1, 12):                   # a dotted red line to the fort it is bound for
                        self._quad(fx + (tx - fx) * i / 12.0, fy + (ty - fy) * i / 12.0, 0.0055, 0.0055, (214, 48, 40), 57)

        # The player: a gold arrow on a dark one, so it reads on snow and sand alike
        umx, umy = w2m(px, pz)
        for size, rgb, order in ((0.040, pixel_map.INK, 62), (0.028, (255, 226, 70), 63)) if here else ():
            self._content_entities.append(
                _ui_layer(
                    Entity(
                        parent=self._content_holder, model=_create_arrow_mesh(), position=(umx, umy), scale=(size, size, 1.0),
                        rotation_z=heading_arrow_rotation_z(yaw_deg), color=color.rgb32(*rgb), double_sided=True,
                    ),
                    order,
                )
            )
        _boost_layers(self._content_holder)

    def _draw_side_tabs(self, shown_far: bool) -> None:
        """Mainland and Far Shore tabs in the title row; the side on show is lit."""
        cx = TABS_R - sum(w + 0.004 for _f, _l, w in SIDE_TABS)
        for far_side, label, w in SIDE_TABS:
            lit = far_side == shown_far
            cx += w * 0.5
            self._quad(cx, TAB_Y, w, TAB_H, pixel_map.INK, 57)
            self._quad(cx, TAB_Y, w - 0.005, TAB_H - 0.005, PANEL_RGB if lit else (104, 78, 78), 58)
            self._text(label, cx, TAB_Y, 0.60, PANEL_INK if lit else (226, 206, 180), 0)
            self._side_tabs.append((far_side, cx, w))
            cx += w * 0.5 + 0.004

    def _wagon_texture(self, ambushed: bool) -> Texture:
        tex = self._wagon_tex.get(ambushed)
        if tex is None:
            tex = self._wagon_tex[ambushed] = _pil_texture(pixel_map.wagon_sprite(ambushed))
        return tex

    def _draw_frontier_bar(self, fo: Any) -> None:
        """Explorers against raiders, above the map."""
        exp_n, con_n, rai_n = fo.frontline_counts()
        exp_frac, con_frac, rai_frac, needle_frac, status_txt, status_rgb = frontier_tug_of_war_layout(exp_n, con_n, rai_n)
        left, right = MAP_X - MAP_W * 0.5, MAP_X + MAP_W * 0.5
        y = MAP_Y + MAP_H * 0.5 + 0.021
        self._text(f"Explorers {exp_n}", left, y, 0.60, (132, 186, 255))
        self._text(f"{rai_n} Raider{'' if rai_n == 1 else 's'}", right, y, 0.60, (255, 128, 120), 0.5)
        x0, x1 = left + 0.110, right - 0.100
        w = x1 - x0
        self._quad((x0 + x1) * 0.5, y, w + 0.006, 0.026, pixel_map.INK, 57)
        cursor = x0
        for frac, rgb in ((exp_frac, (56, 112, 208)), (con_frac, pixel_map.FIGHT_RGB), (rai_frac, (204, 56, 46))):
            if frac > 1e-4:
                self._quad(cursor + w * frac * 0.5, y, w * frac, 0.020, rgb, 58)
                cursor += w * frac
        total = max(1, exp_n + con_n + rai_n)
        for i in range(1, total):
            self._quad(x0 + w * i / total, y, 0.0024 if i * 2 == total else 0.0014, 0.020, (*pixel_map.INK, 170), 59)
        needle = x0 + w * needle_frac
        self._quad(needle, y, 0.012, 0.034, pixel_map.INK, 60)
        self._quad(needle, y, 0.007, 0.029, (232, 168, 52), 61)
        self._text(status_txt, PANEL_L, y, 0.60, status_rgb)

    def _draw_war_bar(self, tide: Any) -> None:
        """The Crown against the Host, above the Far Shore map (`core/war_tide.py`). The gold mark is where the throne can be attacked."""
        from core.war_tide import REELING

        left, right = MAP_X - MAP_W * 0.5, MAP_X + MAP_W * 0.5
        y = MAP_Y + MAP_H * 0.5 + 0.021
        self._text("The Crown", left, y, 0.60, (132, 186, 255))
        self._text("The Host", right, y, 0.60, (255, 128, 120), 0.5)
        x0, x1 = left + 0.110, right - 0.100
        w = x1 - x0
        frac = 1.0 if tide.peace else max(0.02, min(0.98, (tide.front + 100.0) / 200.0))
        self._quad((x0 + x1) * 0.5, y, w + 0.006, 0.026, pixel_map.INK, 57)
        self._quad(x0 + w * frac * 0.5, y, w * frac, 0.020, (56, 112, 208), 58)
        if frac < 1.0:
            self._quad(x0 + w * (1.0 + frac) * 0.5, y, w * (1.0 - frac), 0.020, (204, 56, 46), 58)
            self._quad(x0 + w * 0.5, y, 0.0020, 0.020, (*pixel_map.INK, 170), 59)
            self._quad(x0 + w * (REELING + 100.0) / 200.0, y, 0.0040, 0.026, (255, 226, 110), 59)
            self._quad(x0 + w * frac, y, 0.012, 0.034, pixel_map.INK, 60)
            self._quad(x0 + w * frac, y, 0.007, 0.029, (232, 168, 52), 61)
        status = tide.headline() if tide.peace else f"{tide.headline()} ({tide.front:+.0f})"
        self._text(status, PANEL_L, y, 0.60, (150, 220, 150) if tide.peace else (255, 226, 170))

    def _draw_forts(
        self, fo: Any, frame: pixel_map.MapFrame, to_ui: Callable[[float, float], tuple[float, float]], cell: float,
        on_travel_outpost: Callable[[str], None] | None,
    ) -> None:
        """Forts: blue held, red raiders, amber under attack, level on the flag. A bright nameplate border: click to travel."""
        from core.frontier_outposts_site import HOSTILE_OUTPOST_STAGES, OUTPOST_SITES

        for site in OUTPOST_SITES:
            ost = fo.state_for(site.site_id)
            can_go, _reason = fo.can_travel_to(site.site_id)
            if ost.skirmish is not None:
                rgb, mark_rgb = pixel_map.FIGHT_RGB, pixel_map.INK
            elif ost.stage in HOSTILE_OUTPOST_STAGES:
                rgb, mark_rgb = pixel_map.HOSTILE_RGB, (255, 244, 230)
            else:
                rgb, mark_rgb = pixel_map.HELD_RGB, (255, 226, 110)
            tex = self._fort_texture(
                site.name.split()[0], rgb, max(1, min(5, int(ost.tier))),
                bool(can_go) and on_travel_outpost is not None, ost.stage == "sacked",
                mark_rgb, site.site_id in pixel_map.FLAG_LEFT,
            )
            ax, ay = frame.to_art(site.x, site.z)
            cx = ax - pixel_map.FORT_ANCHOR[0] + pixel_map.FORT_W * 0.5
            cy = ay - pixel_map.FORT_ANCHOR[1] + pixel_map.FORT_H * 0.5
            self._picture(tex, *to_ui(cx, cy), pixel_map.FORT_W * cell, pixel_map.FORT_H * cell, 58)
            if on_travel_outpost is not None:
                # Walls and nameplate take the click; the flag and the empty corners do not
                hx, hy = to_ui(ax + 0.5, ay + 4.25)
                self._fort_hitboxes.append((site.site_id, site.name, hx, hy, 34 * cell, 19.5 * cell))

    def _draw_strongholds(
        self, fo: Any, frame: pixel_map.MapFrame, to_ui: Callable[[float, float], tuple[float, float]], cell: float,
    ) -> bool:
        """The Host's strongholds the player has found on the Far Shore. True when there is one to draw."""
        from core.host_strongholds import STRONGHOLDS

        found = False
        for spec in STRONGHOLDS:
            st = fo.host.strongholds.states[spec.sid]
            if not st.scouted:
                continue
            found = True
            rgb = (116, 108, 106) if fo.host.tide.peace else pixel_map.FIGHT_RGB if st.status in ("sabotaged", "camp") else pixel_map.HOSTILE_RGB
            tier = {"ruins": None, "camp": 3}.get(st.status, 5)
            tex = self._fort_texture(spec.site.name.split()[-1], rgb, tier, False, st.status == "ruins", (255, 244, 230), spec.sid == "hs_seat")
            ax, ay = frame.to_art(spec.site.x, spec.site.z)
            cx = ax - pixel_map.FORT_ANCHOR[0] + pixel_map.FORT_W * 0.5
            cy = ay - pixel_map.FORT_ANCHOR[1] + pixel_map.FORT_H * 0.5
            self._picture(tex, *to_ui(cx, cy), pixel_map.FORT_W * cell, pixel_map.FORT_H * cell, 58)
        iv = fo.host.invasion
        if iv.held:
            from core.crown_invasion import BEACHHEAD

            rgb = pixel_map.FIGHT_RGB if iv.attack is not None else pixel_map.HELD_RGB
            tex = self._fort_texture(BEACHHEAD.name, rgb, iv.tier, False, False, (255, 244, 230), True)
            ax, ay = frame.to_art(BEACHHEAD.x, BEACHHEAD.z)
            cx = ax - pixel_map.FORT_ANCHOR[0] + pixel_map.FORT_W * 0.5
            cy = ay - pixel_map.FORT_ANCHOR[1] + pixel_map.FORT_H * 0.5
            self._picture(tex, *to_ui(cx, cy), pixel_map.FORT_W * cell, pixel_map.FORT_H * cell, 58)
        return found

    def _draw_stronghold_panel(self, holds: Any, top: float) -> float:
        """How each stronghold the player has found is faring. Returns the y where the next panel can start."""
        rows = holds.map_rows()
        hidden = len(holds.states) - len(rows)
        row = 0.041
        height = 0.056 + row * len(rows) + (0.026 if hidden else 0.0)
        self._panel(top, height, "Strongholds of the Host")
        left, right = PANEL_L + 0.019, PANEL_R - 0.017
        y = top - 0.058
        for name, note, detail, status in rows:
            rgb = {"standing": (190, 44, 38), "ruins": PANEL_DIM}.get(status, (176, 104, 12))
            self._quad(left + 0.004, y - 0.002, 0.008, 0.018, rgb, 59)
            self._text(name, left + 0.015, y, 0.60, PANEL_INK)
            self._text(note, right, y, 0.54, rgb, 0.5)
            self._text(detail, left + 0.015, y - 0.0165, 0.52, PANEL_DIM)
            y -= row
        if hidden:
            self._text(f"{hidden} not yet found", left, y, 0.56, PANEL_DIM)
        return top - height - PANEL_GAP

    def _draw_fort_panels(self, fo: Any, top: float) -> float:
        """Fort progress and realm bonuses. Returns the y where the next panel can start."""
        from core.frontier_outposts_site import HOSTILE_OUTPOST_STAGES, OUTPOST_SITES, next_tier_progress

        row = 0.0355
        height = 0.056 + row * len(OUTPOST_SITES)
        self._panel(top, height, "Frontier Forts")
        left, right = PANEL_L + 0.019, PANEL_R - 0.017
        for i, site in enumerate(OUTPOST_SITES):
            ost = fo.state_for(site.site_id)
            y = top - 0.058 - row * i
            fighting = ost.skirmish is not None
            hostile = ost.stage in HOSTILE_OUTPOST_STAGES
            rgb = (176, 104, 12) if fighting else (190, 44, 38) if hostile else (38, 92, 184)
            nxt, frac = next_tier_progress(ost.tier, ost.build_hours)
            building = nxt is not None and ost.stage != "sacked"
            note = ("Under attack" if fighting else "Sacked" if ost.stage == "sacked"
                    else "Sabotaged" if ost.sabotaged else f"{int(round(frac * 100))}% to T{nxt}" if building else "Max")
            self._quad(left + 0.004, y - 0.002, 0.008, 0.018, rgb, 59)
            self._text(site.name, left + 0.015, y, 0.60, PANEL_INK)
            self._text(f"{note}   T{ost.tier}", right, y, 0.54, rgb, 0.5)
            bar_l, bar_w = left + 0.015, right - left - 0.015
            self._quad(bar_l + bar_w * 0.5, y - 0.0135, bar_w, 0.0045, (200, 180, 140), 59)
            fill = bar_w * (max(0.0, min(1.0, frac)) if building else 0.0 if ost.stage == "sacked" else 1.0)
            if fill > 1e-4:
                self._quad(bar_l + fill * 0.5, y - 0.0135, fill, 0.0045, (226, 160, 44), 60)
        top -= height + PANEL_GAP

        mods = frontier_active_modifiers(fo)
        if mods:
            height = 0.056 + 0.038 * len(mods)
            self._panel(top, height, "Frontier Bonuses" if all(m[2] for m in mods) else "Frontier Debuffs")
            for i, (title, detail, good) in enumerate(mods):
                y = top - 0.057 - 0.038 * i
                self._text(title, left, y, 0.60, (38, 92, 184) if good else (190, 44, 38))
                self._text(detail, left, y - 0.0165, 0.52, PANEL_DIM)
            top -= height + PANEL_GAP
        return top

    def _draw_realm_legend(self, top: float, *, here: bool, forts: bool, travel: bool, strongholds: bool,
                           beachhead: bool = False) -> None:
        rows: list[tuple[str, str]] = [("you", "You are here")] if here else []
        if forts:
            rows += [("held", "Held fort"), ("raid", "Raider fort"), ("fight", "Fort under attack")]
            if travel:
                rows.append(("travel", "Bright border: click to travel"))
            rows += [("level", "Number on flag: fort level"), ("road", "Supply road")]
        if strongholds:
            rows += [("raid", "Stronghold of the Host"), ("fight", "Sabotaged or being rebuilt")]
        if beachhead:
            rows.append(("held", "The Crown's beachhead"))
        if not rows:
            return
        height = 0.054 + 0.0228 * len(rows)
        self._panel(top, height, "Legend")
        x = PANEL_L + 0.032
        flags = {"held": pixel_map.HELD_RGB, "raid": pixel_map.HOSTILE_RGB, "fight": pixel_map.FIGHT_RGB}
        for i, (kind, text) in enumerate(rows):
            y = top - 0.056 - 0.0228 * i
            if kind == "you":
                for size, rgb, order in ((0.024, pixel_map.INK, 60), (0.016, (255, 226, 70), 61)):
                    self._content_entities.append(_ui_layer(
                        Entity(parent=self._content_holder, model=_create_arrow_mesh(), position=(x, y), scale=(size, size, 1.0),
                               color=color.rgb32(*rgb), double_sided=True), order))
            elif kind in flags:
                self._quad(x - 0.008, y, 0.003, 0.018, pixel_map.INK, 60)
                self._quad(x, y + 0.003, 0.017, 0.012, pixel_map.INK, 59)
                self._quad(x, y + 0.003, 0.013, 0.008, flags[kind], 60)
            elif kind == "travel":
                for w, h, rgb, order in ((0.030, 0.017, pixel_map.INK, 59), (0.026, 0.013, pixel_map.TRAVEL_RGB, 60), (0.020, 0.008, (44, 96, 192), 61)):
                    self._quad(x, y, w, h, rgb, order)
            elif kind == "level":
                self._quad(x, y, 0.019, 0.019, pixel_map.INK, 59)
                self._quad(x, y, 0.015, 0.015, pixel_map.HELD_RGB, 60)
                px = 0.0022                          # the same numeral the flags carry
                for row, line in enumerate(pixel_map.DIGITS[3]):
                    for col, ch in enumerate(line):
                        if ch == "#":
                            self._quad(x + (col - 1) * px, y + (2 - row) * px, px, px, (255, 226, 110), 61)
            else:
                self._quad(x, y, 0.028, 0.007, (150, 112, 66), 59)
                self._quad(x, y + 0.001, 0.028, 0.005, (222, 188, 128), 60)
            self._text(text, PANEL_L + 0.060, y, 0.56, PANEL_INK)


def frontier_tug_of_war_layout(
    exp_n: int,
    con_n: int,
    rai_n: int,
) -> tuple[float, float, float, float, str, tuple[int, int, int]]:
    """Compute `(exp_frac, con_frac, rai_frac, needle_frac, status_text, status_rgb)` for the Overworld Map tug-of-war bar."""
    e = max(0, int(exp_n))
    c = max(0, int(con_n))
    r = max(0, int(rai_n))
    total = e + c + r
    if total <= 0:
        return 0.5, 0.0, 0.5, 0.5, "Frontier Stalemate", (198, 212, 232)

    exp_frac = e / float(total)
    con_frac = c / float(total)
    rai_frac = r / float(total)
    needle_frac = max(0.0, min(1.0, (e + 0.5 * c) / float(total)))

    if c > 0:
        status_txt = f"Frontline Contested ({c} Clash)" if c == 1 else f"Frontline Contested ({c} Clashes)"
        status_rgb = (252, 198, 72)
    elif e >= 5:
        status_txt = f"Realm Secured ({e}/{total})"
        status_rgb = (108, 178, 255)
    elif e >= 4:
        status_txt = f"Explorer Advantage ({e}/{total})"
        status_rgb = (108, 178, 255)
    elif r >= 5:
        status_txt = f"Frontier Crisis ({r}/{total})"
        status_rgb = (248, 113, 113)
    elif r >= 4:
        status_txt = f"Raider Ascendancy ({r}/{total})"
        status_rgb = (248, 113, 113)
    else:
        status_txt = f"Frontier Stalemate ({e}-{r})"
        status_rgb = (198, 212, 232)
    return exp_frac, con_frac, rai_frac, needle_frac, status_txt, status_rgb


def frontier_active_modifiers(fo: Any) -> list[tuple[str, str, bool]]:
    """Return `[(title, detail, is_bonus), ...]` for active realm-wide Frontier Outpost bonuses or debuffs.

    Returns an empty list during a neutral stalemate so the Overworld Map side panel only appears
    when at least one passive bonus or debuff is active.
    """
    if fo is None or not hasattr(fo, "frontline_effects"):
        return []
    fx = fo.frontline_effects()
    if fx.tier == "realm_secured":
        return [
            ("Caravan Safety", "-20% ambush risk on trade roads", True),
            ("Vendor Discount", "-8% town merchant prices", True),
            ("Hearth Vigor", "3m Speed & Regen at Thriving Posts", True),
        ]
    if fx.tier == "explorer_advantage":
        return [
            ("Caravan Safety", "-8% ambush risk on trade roads", True),
            ("Vendor Discount", "-4% town merchant prices", True),
            ("Hearth Vigor", "2.5m Speed & Regen at Thriving Posts", True),
        ]
    if fx.tier == "raider_ascendancy":
        return [
            ("Perilous Roads", "+18% caravan ambush risk", False),
            ("Supply Surcharge", "+6% town merchant prices", False),
        ]
    if fx.tier == "frontier_crisis":
        return [
            ("Roads Under Siege", "+32% caravan ambush risk", False),
            ("Wartime Scarcity", "+12% town merchant prices", False),
        ]
    return []


def _pil_texture(img: Image.Image) -> Texture:
    """Upload a painted image once; mipmaps keep its lettering clean when the window is small."""
    rgba = img.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM)
    ptex = PandaTexture("realm_map_tex")
    ptex.setup2dTexture(rgba.width, rgba.height, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(rgba.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_clamp)
    ptex.setWrapV(PandaTexture.WM_clamp)
    ptex.setMagfilter(PandaTexture.FT_linear)
    ptex.setMinfilter(PandaTexture.FT_linear_mipmap_linear)
    return Texture(ptex)


def _build_farshore_map_texture(size: int = 256) -> Texture:
    """The Far Shore's own minimap image: its ground colours, with the sea where the ground is submerged."""
    gx, gz = np.meshgrid(
        np.linspace(farshore.X_MIN, farshore.X_MAX, size, dtype=np.float32),
        np.linspace(farshore.Z_MIN, farshore.Z_MAX, size, dtype=np.float32),
    )
    h = farshore.terrain_height(gx, gz)
    flat = np.full((size, size, 1), 0.5)
    rgb = farshore.ground_rgb(gx, gz, h, flat, np.zeros_like(flat))
    in_flats = farshore.in_flats(gx, gz)
    rgb = np.where(((h < farshore.SEA_LEVEL - 0.04) & ~in_flats)[..., None], (38.0, 138.0, 190.0), rgb)
    rgb = np.where((in_flats & (h < farshore.flats.LOW_TIDE + 0.12))[..., None], (60.0, 124.0, 132.0), rgb)
    rgba = np.full((size, size, 4), 255, dtype=np.uint8)
    rgba[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    ptex = PandaTexture("farshore_minimap_tex")
    ptex.setup_2d_texture(size, size, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.set_ram_image_as(rgba.tobytes(), "RGBA")
    return Texture(ptex)


def _build_overworld_map_texture(size: int = 256) -> Texture:
    """Build a crisp top-down biome + terrain + water RGBA texture once for the WoW-style local minimap."""
    xs = np.linspace(-WORLD_BOUND, WORLD_BOUND, size, dtype=np.float32)
    zs = np.linspace(-WORLD_BOUND, WORLD_BOUND, size, dtype=np.float32)
    gx, gz = np.meshgrid(xs, zs)  # row 0 = South (-WORLD_BOUND), row size-1 = North (+WORLD_BOUND)

    h = sample_terrain_height(gx, gz)
    w = sample_water_level(gx, gz)
    wm, wv, wa, wt, wp, wd, wfen, wbad, wcoa, whol, wcal, wdf, wcw, wcin = biome_weights(gx, gz)

    # Rich, readable biome map colors with subtle elevation relief shading
    shade = np.clip(0.84 + h * 0.028, 0.72, 1.20)
    tai_patch = (
        0.50
        + 0.30 * np.sin(gx * 0.21 + 0.4) * np.cos(gz * 0.19 - 0.3)
        + 0.20 * np.sin(gx * 0.47 - gz * 0.41)
    ) > 0.50
    tai_r = np.where(tai_patch, 64.0, 210.0)
    tai_g = np.where(tai_patch, 124.0, 224.0)
    tai_b = np.where(tai_patch, 80.0, 234.0)
    r = (wm * 212.0 + wv * 76.0 + wa * 204.0 + wt * tai_r + wp * 196.0 + wd * 124.0 + wfen * 66.0 + wbad * 192.0 + wcoa * 224.0 + whol * 96.0 + wcal * 54.0 + wdf * 36.0 + wcw * 126.0 + wcin * 88.0) * shade
    g = (wm * 116.0 + wv * 164.0 + wa * 222.0 + wt * tai_g + wp * 184.0 + wd * 126.0 + wfen * 108.0 + wbad * 170.0 + wcoa * 204.0 + whol * 102.0 + wcal * 44.0 + wdf * 94.0 + wcw * 144.0 + wcin * 94.0) * shade
    b = (wm * 72.0 + wv * 86.0 + wa * 242.0 + wt * tai_b + wp * 88.0 + wd * 136.0 + wfen * 72.0 + wbad * 136.0 + wcoa * 148.0 + whol * 146.0 + wcal * 58.0 + wdf * 44.0 + wcw * 96.0 + wcin * 86.0) * shade

    # Crisp shoreline sand rim & bright turquoise rivers/lakes
    in_water = h < (w - 0.04)
    shore = (~in_water) & (h < (w + 0.36))
    r = np.where(shore, r * 0.45 + 214.0 * 0.55, r)
    g = np.where(shore, g * 0.45 + 194.0 * 0.55, g)
    b = np.where(shore, b * 0.45 + 136.0 * 0.55, b)

    depth = np.clip(w - h, 0.0, 2.5)
    r = np.where(in_water, 38.0 - depth * 6.0, r)
    g = np.where(in_water, 146.0 - depth * 18.0, g)
    b = np.where(in_water, 198.0 - depth * 14.0, b)

    rgba = np.empty((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(r, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(g, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(b, 0, 255).astype(np.uint8)
    rgba[..., 3] = 255

    ptex = PandaTexture("overworld_minimap_tex")
    ptex.setup2dTexture(size, size, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(rgba.tobytes(), "RGBA")
    ptex.setWrapU(PandaTexture.WM_clamp)
    ptex.setWrapV(PandaTexture.WM_clamp)
    ptex.setMagfilter(PandaTexture.FT_linear)
    ptex.setMinfilter(PandaTexture.FT_linear)
    return Texture(ptex)


class OverworldMiniMap(_DraggableCornerPanel):
    """Persistent top-left WoW-style local-area overworld minimap with always-on compass & live blips."""

    def __init__(self, parent: Entity, view_radius: float = 38.0) -> None:
        self.view_radius: float = view_radius
        self.root = Entity(parent=parent, enabled=False)
        self._map_tex: Texture | None = None
        self._far_tex: Texture | None = None
        self._built: bool = False
        self.on_close = None
        cx, cy = -0.695, 0.295
        self._cx = cx
        self._cy = cy
        self._map_sz = 0.260
        self._panel_w = 0.358
        self._panel_h = 0.376
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._last_status: str = ""
        self._last_header: str = ""

    def _ensure_built(self) -> None:
        """Build the minimap frame, terrain viewport, compass letters and blip pool on first use."""
        if self._built:
            return
        self._built = True
        saved_close = self.on_close
        cx, cy = self._cx, self._cy
        self._init_drag_controls(
            base_cx=cx,
            base_cy=cy,
            panel_w=0.358,
            panel_h=0.376,
            lock_pos=(cx + 0.1595, cy + 0.1695),  # top-right corner (close icon; padlock sits to its left)
            lock_size=(0.028, 0.028),
        )
        if saved_close is not None:
            self.on_close = saved_close

        # Sleek dark outer frame + warm gold inner border
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy),
                scale=(0.358, 0.376),
                color=color.rgba32(14, 17, 26, 232),
            ),
            12,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy - 0.018),
                scale=(self._map_sz + 0.012, self._map_sz + 0.012),
                color=color.rgba32(186, 152, 92, 220),
            ),
            14,
        )

        # Scrolling local terrain + water viewport
        self._terrain_quad = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy - 0.018),
                scale=(self._map_sz, self._map_sz),
                color=color.white,
            ),
            16,
        )

        # Top strip inside minimap square: zone name + larger Time, FPS & Coordinates
        self._header = _ui_layer(
            Text(
                parent=self.root,
                text="RED-ROCK MESA",
                origin=(0, 0),
                position=(cx, cy + 0.169),
                scale=0.58,
                color=color.rgb32(246, 222, 146),
                use_tags=False,
            ),
            30,
        )
        self._status_text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0, 0),
                position=(cx, cy + 0.141),
                scale=0.54,
                color=color.rgb32(214, 232, 250),
                use_tags=False,
            ),
            30,
        )
        self._last_status: str = ""
        self._footer = _ui_layer(
            Text(
                parent=self.root,
                text="[M] Toggle",
                origin=(0, 0),
                position=(cx - 0.088, cy - 0.168),
                scale=0.48,
                color=color.rgb32(174, 188, 208),
                use_tags=False,
            ),
            30,
        )

        # Always-on Bold World Compass cardinal poles along the minimap rim
        rim = self._map_sz * 0.435
        for lbl, ox, oy, rgb in (
            ("N", 0.0, rim, (255, 118, 86)),
            ("S", 0.0, -rim, (242, 246, 255)),
            ("E", rim, 0.0, (242, 246, 255)),
            ("W", -rim, 0.0, (242, 246, 255)),
        ):
            px_c, py_c = cx + ox, cy - 0.018 + oy
            # Drop shadow + doubled bold stroke so N/S/E/W stand out crisply over any terrain
            _ui_layer(
                Text(
                    parent=self.root,
                    text=lbl,
                    origin=(0, 0),
                    position=(px_c + 0.0022, py_c - 0.0022),
                    scale=0.68,
                    color=color.rgba32(10, 12, 18, 235),
                    use_tags=False,
                ),
                28,
            )
            _ui_layer(
                Text(
                    parent=self.root,
                    text=lbl,
                    origin=(0, 0),
                    position=(px_c, py_c),
                    scale=0.68,
                    color=color.rgb32(*rgb),
                    use_tags=False,
                ),
                29,
            )
            _ui_layer(
                Text(
                    parent=self.root,
                    text=lbl,
                    origin=(0, 0),
                    position=(px_c + 0.0014, py_c),
                    scale=0.68,
                    color=color.rgb32(*rgb),
                    use_tags=False,
                ),
                29,
            )

        # Pooled local blip quads (reused every frame for zero allocations!)
        self._blip_pool: list[Entity] = [
            _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(cx, cy),
                    scale=(0.009, 0.009),
                    color=color.white,
                    enabled=False,
                ),
                22,
            )
            for _ in range(36)
        ]

        # Live rotating player directional arrow dead center
        self._player_arrow = _ui_layer(
            Entity(
                parent=self.root,
                model=_create_arrow_mesh(),
                position=(cx, cy - 0.018),
                scale=(0.024, 0.024, 1.0),
                rotation_z=0.0,
                color=color.rgb32(255, 238, 92),
                double_sided=True,
            ),
            28,
        )
        self._last_header: str = ""

    def set_visible(self, vis: bool) -> None:
        if vis:
            self._ensure_built()
            if self._map_tex is None:
                self._map_tex = _build_overworld_map_texture(256)
                self._terrain_quad.texture = self._map_tex
        if self.root.enabled != vis:
            self.root.enabled = vis

    def update(
        self,
        world: WorldData,
        profile: PlayerProfile,
        px: float,
        pz: float,
        facing_deg: float,
        status_line: str = "",
    ) -> None:
        """Scroll the terrain under the player, turn the arrow and reposition the nearby blips."""
        if not self.root.enabled:
            return
        self.update_drag()

        # 1. Scroll local terrain window centered live on (px, pz)
        at_far = farshore.is_far(px)
        if at_far and self._far_tex is None:
            self._far_tex = _build_farshore_map_texture()
        tex = self._far_tex if at_far else self._map_tex
        if tex is not None and self._terrain_quad.texture != tex:
            self._terrain_quad.texture = tex
        map_x, map_z, map_half_x, map_bound = (
            (farshore.MAP_X, farshore.CENTER_Z, farshore.MAP_HALF_X, farshore.HALF)
            if at_far else (0.0, 0.0, WORLD_BOUND, WORLD_BOUND)
        )
        span_u = self.view_radius / map_half_x
        span_uv = (2.0 * self.view_radius) / (2.0 * map_bound)
        pu = (px - map_x + map_half_x) / (2.0 * map_half_x)
        pv = (pz - map_z + map_bound) / (2.0 * map_bound)
        self._terrain_quad.texture_scale = Vec2(span_u, span_uv)
        self._terrain_quad.texture_offset = Vec2(pu - 0.5 * span_u, pv - 0.5 * span_uv)

        # 2. Rotate center player arrow & refresh zone name + top status strip
        self._player_arrow.rotation_z = heading_arrow_rotation_z(facing_deg)
        here = dominant_biome(px, pz)
        hdr = BIOME_DISPLAY_NAMES[here]
        if here == "flats":
            hdr = farshore.flats.TIDE_LABELS[farshore.flats.tide_phase(farshore.flats.TIDE.hour)]
        if self._last_header != hdr:
            self._last_header = hdr
            self._header.text = hdr
        if status_line and self._last_status != status_line:
            self._last_status = status_line
            self._status_text.text = status_line

        # 3. Populate pooled nearby blips (landmarks, camps, ore deposits, monsters)
        blips: list[tuple[float, float, float, tuple[int, int, int]]] = []
        r = self.view_radius
        cy_map = self._cy - 0.018
        half_sz = self._map_sz * 0.5

        def add_blip(wx: float, wz: float, sz: float, rgb: tuple[int, int, int]) -> None:
            dx = (wx - px) / r
            dz = (wz - pz) / r
            if abs(dx) <= 0.92 and abs(dz) <= 0.92:
                blips.append((self._cx + dx * half_sz, cy_map + dz * half_sz, sz, rgb))

        for lm in world.landmarks:
            add_blip(lm.x, lm.z, 0.009, (106, 224, 246))
        fo = getattr(getattr(profile, "emergence", None), "frontier_outposts", None)
        if fo is not None:
            from core.frontier_outposts_site import HOSTILE_OUTPOST_STAGES, OUTPOST_SITES
            from core.guilds import GUILD_BY_ID

            for site in OUTPOST_SITES:
                ost = fo.state_for(site.site_id)
                if ost.skirmish is not None:
                    brgb = (255, 174, 52)
                elif ost.stage in HOSTILE_OUTPOST_STAGES:
                    brgb = (236, 82, 74)
                elif ost.sponsor_guild in GUILD_BY_ID:
                    gr = GUILD_BY_ID[ost.sponsor_guild].rgb
                    brgb = (min(255, gr[0] + 64), min(255, gr[1] + 64), min(255, gr[2] + 64))
                else:
                    brgb = (224, 206, 156)
                add_blip(site.x, site.z, 0.011, brgb)
            if at_far:
                from core.crown_invasion import BEACHHEAD
                from core.host_strongholds import STRONGHOLDS

                if fo.host.invasion.held:
                    add_blip(BEACHHEAD.x, BEACHHEAD.z, 0.012, (255, 174, 52) if fo.host.invasion.attack is not None else (96, 156, 255))
                for spec in STRONGHOLDS:
                    hold = fo.host.strongholds.states[spec.sid]
                    if hold.scouted:
                        add_blip(spec.site.x, spec.site.z, 0.012, (236, 82, 74) if hold.standing else (150, 120, 112))
            if fo.crown.march is not None:
                from core.wagon_routes import wagon_xz

                gx, gz, _face = wagon_xz(world, fo.crown.march, fo.crown.march.hour_fraction(fo.hour_fraction))
                add_blip(gx, gz, 0.016, (255, 40, 34))
            if fo.host.fleet is not None:
                from core.host_war import fleet_xz

                gx, gz, _face = fleet_xz(world, fo.host.fleet, fo.hour_fraction)
                add_blip(gx, gz, 0.015, (255, 40, 34))
            if fo.wagons.wagons:
                from core.wagon_routes import wagon_xz

                for wag in fo.wagons.wagons:
                    gx, gz, _face = wagon_xz(world, wag, fo.hour_fraction)
                    add_blip(gx, gz, 0.012 if wag.ambushed else 0.009, (255, 84, 62) if wag.ambushed else (246, 214, 130))
        for dep in world.ore_deposits:
            if not dep.is_depleted:
                add_blip(dep.x, dep.z, 0.007, (238, 204, 118))
        for m in world.monsters:
            if not m.alive or m.removed or m.never_engages:
                continue
            angry = m.temperament == "aggressive" or m.engaged
            add_blip(m.x, m.z, 0.009, (255, 78, 66) if angry else (255, 214, 86))

        for idx, ent in enumerate(self._blip_pool):
            if idx < len(blips):
                bx, by, bsz, rgb = blips[idx]
                if not ent.enabled:
                    ent.enabled = True
                ent.position = (bx, by)
                ent.scale = (bsz, bsz)
                ent.color = color.rgb32(*rgb)
            elif ent.enabled:
                ent.enabled = False


def _build_city_map_texture(city_data, size: int = 192) -> Texture:
    """Rasterize Old Cinderstead's streets, stairs, canal, ruins, and fog-of-war to a crisp PandaTexture."""
    from world.cinder_city_data import (
        BUILDING_SPECS,
        CITY_MAX_X,
        CITY_MAX_Z,
        CITY_MIN_X,
        CITY_MIN_Z,
        FOG_CELL_SIZE,
    )
    from core.cinder_wards import FACTION_RGB

    xs = np.linspace(CITY_MIN_X, CITY_MAX_X, size, dtype=np.float32)
    zs = np.linspace(CITY_MIN_Z, CITY_MAX_Z, size, dtype=np.float32)
    X, Z = np.meshgrid(xs, zs)  # shape (size, size); row 0 = south (CITY_MIN_Z)

    img = np.zeros((size, size, 4), dtype=np.uint8)
    # Dark ash-earth backdrop
    img[:, :, 0] = 28
    img[:, :, 1] = 28
    img[:, :, 2] = 30
    img[:, :, 3] = 255

    # Wyrd-Canal glowing emerald water strip
    canal_m = (X >= 24.0) & (X <= 62.0) & (Z >= 51.0) & (Z <= 61.5)
    img[canal_m, :3] = (58, 62, 52) if city_data.snapshot.tide == "low" else (34, 128, 72)

    # Ruined Mordheim building rooftops (charred slate; walkable alcove & Leap-loft interiors overpainted by WALK_RECTS)
    for cx, cz, wx, dz, _by, _yaw, _tiers, variant, _burning, _is_alcove, _has_loft in BUILDING_SPECS:
        bm = (X >= cx - wx * 0.5) & (X <= cx + wx * 0.5) & (Z >= cz - dz * 0.5) & (Z <= cz + dz * 0.5)
        if variant in (4, 5):
            img[bm, 0], img[bm, 1], img[bm, 2] = 62, 60, 68
        else:
            img[bm, 0], img[bm, 1], img[bm, 2] = 68, 52, 42

    # Walkable streets, plazas, bridge, stairs, and 2nd-story Leap lofts
    holders = city_data.snapshot.holders
    for r in city_data.walk_rects:
        wm = (X >= r.min_x) & (X <= r.max_x) & (Z >= r.min_z) & (Z <= r.max_z)
        elev = int(round(min(r.y0, r.y1 or r.y0, 0.0) * 14)) or int(round(max(r.y0, r.y1 if r.y1 is not None else r.y0) * 14))
        if r.is_leap_loft:
            img[wm, 0] = 152
            img[wm, 1] = 124
            img[wm, 2] = 84
        elif r.ramp_axis:
            img[wm, 0] = min(255, 134 + elev)
            img[wm, 1] = min(255, 126 + elev)
            img[wm, 2] = min(255, 114 + elev)
        else:
            img[wm, 0] = min(255, 102 + elev)
            img[wm, 1] = min(255, 98 + elev)
            img[wm, 2] = min(255, 94 + elev)
        if not r.is_leap_loft and r.district in holders:  # streets take on their holder's colour
            tint = np.array(FACTION_RGB[holders[r.district]], dtype=np.float32)
            img[wm, :3] = (img[wm, :3] * 0.66 + tint * 0.34).astype(np.uint8)

    # Obstacles (pillars, fountain, stalls, comet-spire)
    for mnx, mxx, mnz, mxz, _fy in city_data.obstacles:
        om = (X >= mnx) & (X <= mxx) & (Z >= mnz) & (Z <= mxz)
        img[om, 0], img[om, 1], img[om, 2] = 56, 52, 54

    # Fog-of-war shroud over unexplored cells
    gx = np.floor(X / FOG_CELL_SIZE).astype(np.int32)
    gz = np.floor(Z / FOG_CELL_SIZE).astype(np.int32)
    explored = city_data.explored_cells
    if explored:
        min_gx = int(gx.min())
        min_gz = int(gz.min())
        nx_c = int(gx.max()) - min_gx + 1
        nz_c = int(gz.max()) - min_gz + 1
        lut = np.zeros((nx_c, nz_c), dtype=bool)
        for ex, ez in explored:
            ix = ex - min_gx
            iz = ez - min_gz
            if 0 <= ix < nx_c and 0 <= iz < nz_c:
                lut[ix, iz] = True
        vis_mask = lut[gx - min_gx, gz - min_gz]
    else:
        vis_mask = np.zeros((size, size), dtype=bool)

    fog = ~vis_mask
    img[fog, 0] = (img[fog, 0].astype(np.uint16) * 28 // 100).astype(np.uint8)
    img[fog, 1] = (img[fog, 1].astype(np.uint16) * 32 // 100).astype(np.uint8)
    img[fog, 2] = (img[fog, 2].astype(np.uint16) * 36 // 100).astype(np.uint8)

    ptex = PandaTexture("cinder_city_map")
    ptex.setup2dTexture(size, size, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
    ptex.setRamImageAs(img.tobytes(), "RGBA")
    ptex.setMagfilter(PandaTexture.FT_nearest)
    ptex.setMinfilter(PandaTexture.FT_linear)
    ptex.setWrapU(PandaTexture.WM_clamp)
    ptex.setWrapV(PandaTexture.WM_clamp)
    return Texture(ptex)


class CinderCityMiniMap(_DraggableCornerPanel):
    """Draggable top-left scrolling fog-of-war minimap for Old Cinderstead — The Cursed Ward."""

    def __init__(self, parent: Entity, view_radius: float = 34.0) -> None:
        self.view_radius: float = view_radius
        self.root = Entity(parent=parent, enabled=False)
        self._map_tex: Texture | None = None
        self._last_explored_count: int = -1
        self._built: bool = False
        self.on_close = None
        cx, cy = -0.695, 0.295
        self._cx = cx
        self._cy = cy
        self._map_sz = 0.260
        self._panel_w = 0.358
        self._panel_h = 0.376
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._last_status: str = ""
        self._last_header: str = ""

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        saved_close = self.on_close
        cx, cy = self._cx, self._cy
        self._init_drag_controls(
            base_cx=cx,
            base_cy=cy,
            panel_w=self._panel_w,
            panel_h=self._panel_h,
            lock_pos=(cx + 0.1595, cy + 0.1695),
            lock_size=(0.028, 0.028),
        )
        if saved_close is not None:
            self.on_close = saved_close

        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy),
                scale=(self._panel_w, self._panel_h),
                color=color.rgba32(14, 18, 16, 232),
            ),
            12,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy - 0.018),
                scale=(self._map_sz + 0.012, self._map_sz + 0.012),
                color=color.rgba32(96, 186, 112, 220),
            ),
            14,
        )
        self._terrain_quad = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy - 0.018),
                scale=(self._map_sz, self._map_sz),
                color=color.white,
            ),
            16,
        )
        self._header = _ui_layer(
            Text(
                parent=self.root,
                text="OLD CINDERSTEAD",
                origin=(0, 0),
                position=(cx, cy + 0.169),
                scale=0.58,
                color=color.rgb32(172, 244, 178),
                use_tags=False,
            ),
            30,
        )
        self._status_text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(cx, cy + 0.144),
                origin=(0, 0),
                scale=0.50,
                color=color.rgb32(188, 240, 198),
                use_tags=False,
            ),
            29,
        )

        self._blip_pool: list[Entity] = [
            _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(cx, cy),
                    scale=(0.009, 0.009),
                    color=color.white,
                    enabled=False,
                ),
                22,
            )
            for _ in range(56)
        ]

        self._player_arrow = _ui_layer(
            Entity(
                parent=self.root,
                model=_create_arrow_mesh(),
                position=(cx, cy - 0.018),
                scale=(0.024, 0.024, 1.0),
                rotation_z=0.0,
                color=color.rgb32(255, 238, 92),
                double_sided=True,
            ),
            28,
        )

    def set_visible(self, vis: bool) -> None:
        if vis:
            self._ensure_built()
        if self.root.enabled != vis:
            self.root.enabled = vis

    def invalidate_texture(self) -> None:
        self._last_explored_count = -1

    def update(
        self,
        city_data,
        px: float,
        pz: float,
        facing_deg: float,
        status_line: str = "",
    ) -> None:
        if not self.root.enabled:
            return
        from world.cinder_city_data import (
            CITY_MAX_X,
            CITY_MAX_Z,
            CITY_MIN_X,
            CITY_MIN_Z,
            CITY_NORTH_RITUAL_POS,
            CITY_SOUTH_RITUAL_POS,
        )

        self.update_drag()

        exp_cnt = len(city_data.explored_cells)
        if self._map_tex is None or exp_cnt != self._last_explored_count:
            self._last_explored_count = exp_cnt
            self._map_tex = _build_city_map_texture(city_data, size=192)
            self._terrain_quad.texture = self._map_tex

        span_x = CITY_MAX_X - CITY_MIN_X
        span_z = CITY_MAX_Z - CITY_MIN_Z
        su = (2.0 * self.view_radius) / span_x
        sv = (2.0 * self.view_radius) / span_z
        pu = (px - CITY_MIN_X) / span_x
        pv = (pz - CITY_MIN_Z) / span_z
        self._terrain_quad.texture_scale = Vec2(su, sv)
        self._terrain_quad.texture_offset = Vec2(pu - 0.5 * su, pv - 0.5 * sv)

        self._player_arrow.rotation_z = heading_arrow_rotation_z(facing_deg)
        hdr = city_data.district_label(px, pz).split("—")[0].strip().upper()
        if self._last_header != hdr:
            self._last_header = hdr
            self._header.text = hdr
        if status_line and self._last_status != status_line:
            self._last_status = status_line
            self._status_text.text = status_line

        blips: list[tuple[float, float, float, tuple[int, int, int]]] = []
        r = self.view_radius
        cy_map = self._cy - 0.018
        half_sz = self._map_sz * 0.5

        def add_blip(wx: float, wz: float, sz: float, rgb: tuple[int, int, int]) -> None:
            dx = (wx - px) / r
            dz = (wz - pz) / r
            if abs(dx) <= 0.92 and abs(dz) <= 0.92:
                blips.append((self._cx + dx * half_sz, cy_map + dz * half_sz, sz, rgb))

        for rx, rz in (CITY_SOUTH_RITUAL_POS, CITY_NORTH_RITUAL_POS):
            add_blip(rx, rz, 0.012, (118, 255, 134))
        for dep in city_data.ore_deposits:
            if not dep.is_depleted:
                add_blip(dep.x, dep.z, 0.008, (134, 255, 118))
        for m in city_data.monsters:
            if not m.alive or m.removed or m.is_player_ally:
                continue
            if m.species_id == "loot_chest":
                add_blip(m.x, m.z, 0.010, (255, 206, 86))
            elif getattr(m, "monster_rank", "") == "boss":
                add_blip(m.x, m.z, 0.013, (255, 56, 68))
            else:
                add_blip(m.x, m.z, 0.009, (255, 108, 86))

        for idx, ent in enumerate(self._blip_pool):
            if idx < len(blips):
                bx, by, bsz, rgb = blips[idx]
                if not ent.enabled:
                    ent.enabled = True
                ent.position = (bx, by)
                ent.scale = (bsz, bsz)
                ent.color = color.rgb32(*rgb)
            elif ent.enabled:
                ent.enabled = False


def indoor_clock_phase_style(phase_name: str, blood_moon: bool = False) -> tuple[str, tuple[int, int, int]]:
    """Return `(label, rgb)` for the compact indoor time-of-day HUD bar."""
    if blood_moon:
        return ("Night · Blood Moon", (255, 122, 112))
    key = (phase_name or "").strip().upper()
    if key == "DAWN":
        return ("Dawn", (255, 210, 138))
    if key == "DAY":
        return ("Day", (252, 232, 154))
    if key == "SUNSET":
        return ("Dusk", (255, 170, 102))
    if key == "NIGHT":
        return ("Night", (166, 204, 255))
    return (key.title() if key else "Day", (241, 228, 196))


class IndoorClockPill(_DraggableCornerPanel):
    """Compact draggable top-left zone name & time-of-day HUD bar: the "clock" [M] map mode in every area.

    Styled after `SpellBarUI` (leather frame, bronze drag-grip bars, stacked close/padlock buttons)
    paired with the dark-tan window surface (`TAN_PANEL`) and bold shadowed `ThemedText`.
    """

    def __init__(self, parent: Entity) -> None:
        self.root = Entity(parent=parent, enabled=False)
        self._built: bool = False
        self.on_close = None
        self._cx: float = -0.690
        self._cy: float = 0.442
        self._panel_w: float = 0.370
        self._panel_h: float = 0.080
        self._last_header: str = ""
        self._last_clock: str = ""
        self._last_rgb: tuple[int, int, int] = (252, 232, 154)

    def _ensure_built(self) -> None:
        if self._built:
            return
        from ui.theme import (
            CREAM_DIM,
            GOLD_TEXT,
            LEATHER,
            LEATHER_DEEP,
            SLOT_BG,
            TAN_PANEL,
            TRIM_BRONZE,
            ThemedText,
            rgb as _rgb,
            rgba as _rgba,
        )

        self._built = True
        saved_close = self.on_close
        cx, cy = self._cx, self._cy
        pw, ph = self._panel_w, self._panel_h
        bx = cx + pw * 0.5 - 0.019
        self._init_drag_controls(
            base_cx=cx,
            base_cy=cy,
            panel_w=pw,
            panel_h=ph,
            lock_pos=(bx, cy + 0.015),
            lock_size=(0.024, 0.024),
        )
        # Stack Close (top) and Padlock (bottom) on the right edge like SpellBarUI, with warm leather tones
        self._close_btn.root.position = (bx, cy + 0.015, 0.0)
        self._lock_btn.root.position = (bx, cy - 0.015, 0.0)
        self._close_btn.bg.color = _rgba(SLOT_BG, 240)
        if self.locked:
            self._lock_btn.bg.color = _rgba(SLOT_BG, 240)
        if saved_close is not None:
            self.on_close = saved_close

        # Leather outer frame + deep leather edge trim
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy),
                scale=(pw + 0.006, ph + 0.006),
                color=_rgba(LEATHER_DEEP, 248),
            ),
            12,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(cx, cy),
                scale=(pw, ph),
                color=_rgba(LEATHER, 250),
            ),
            13,
        )
        # 3 bronze drag-grip bars on the left edge (matches SpellBarUI)
        left_edge = cx - pw * 0.5
        for i in range(3):
            _ui_layer(
                Entity(
                    parent=self.root,
                    model="quad",
                    position=(left_edge + 0.012, cy + 0.011 - i * 0.011),
                    scale=(0.010, 0.003),
                    color=_rgba(TRIM_BRONZE, 226),
                ),
                15,
            )

        # Recessed dark-tan plaque (`TAN_PANEL`) with `TRIM_BRONZE` border
        plaque_left = left_edge + 0.023
        plaque_right = cx + pw * 0.5 - 0.036
        plaque_w = plaque_right - plaque_left
        plaque_h = ph - 0.014
        plaque_cx = 0.5 * (plaque_left + plaque_right)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(plaque_cx, cy),
                scale=(plaque_w + 0.004, plaque_h + 0.004),
                color=_rgba(TRIM_BRONZE, 224),
            ),
            14,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(plaque_cx, cy),
                scale=(plaque_w, plaque_h),
                color=_rgba(TAN_PANEL, 248),
            ),
            15,
        )

        # Phase-colored square pip on the clock line
        pip_x = plaque_left + 0.013
        pip_y = cy - 0.015
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(pip_x, pip_y),
                scale=(0.011, 0.011),
                color=_rgba(LEATHER_DEEP, 240),
            ),
            27,
        )
        self._accent = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(pip_x, pip_y),
                scale=(0.008, 0.008),
                color=color.rgb32(252, 232, 154),
            ),
            28,
        )

        # Bold shadowed ThemedText labels (location title, clock + phase verbiage, and [M] Toggle hint)
        text_x = plaque_left + 0.010
        shadow_col = _rgba(LEATHER_DEEP, 238)
        self._header_shadow = _ui_layer(
            ThemedText(
                parent=self.root,
                text="",
                origin=(-0.5, 0),
                position=(text_x + 0.0014, cy + 0.015 - 0.0016),
                scale=0.60,
                color=shadow_col,
                use_tags=False,
            ),
            29,
        )
        self._header = _ui_layer(
            ThemedText(
                parent=self.root,
                text="",
                origin=(-0.5, 0),
                position=(text_x, cy + 0.015),
                scale=0.60,
                color=_rgb(GOLD_TEXT),
                use_tags=False,
            ),
            30,
        )
        clock_x = plaque_left + 0.023
        self._clock_shadow = _ui_layer(
            ThemedText(
                parent=self.root,
                text="",
                origin=(-0.5, 0),
                position=(clock_x + 0.0014, cy - 0.015 - 0.0016),
                scale=0.62,
                color=shadow_col,
                use_tags=False,
            ),
            29,
        )
        self._clock_text = _ui_layer(
            ThemedText(
                parent=self.root,
                text="",
                origin=(-0.5, 0),
                position=(clock_x, cy - 0.015),
                scale=0.62,
                color=color.rgb32(252, 232, 154),
                use_tags=False,
            ),
            30,
        )
        hint_x = plaque_right - 0.007
        _ui_layer(
            ThemedText(
                parent=self.root,
                text="[M] Toggle",
                origin=(0.5, 0),
                position=(hint_x + 0.0012, cy - 0.015 - 0.0014),
                scale=0.49,
                color=shadow_col,
                use_tags=False,
            ),
            29,
        )
        _ui_layer(
            ThemedText(
                parent=self.root,
                text="[M] Toggle",
                origin=(0.5, 0),
                position=(hint_x, cy - 0.015),
                scale=0.49,
                color=_rgb(CREAM_DIM),
                use_tags=False,
            ),
            30,
        )

    def toggle_lock(self) -> bool:
        from ui.theme import SLOT_BG, rgba as _rgba

        locked = super().toggle_lock()
        if locked and hasattr(self, "_lock_btn"):
            self._lock_btn.bg.color = _rgba(SLOT_BG, 240)
        return locked

    def set_visible(self, vis: bool) -> None:
        if vis and not self._built:
            self._ensure_built()
        self.root.enabled = vis

    def update(
        self,
        location_name: str,
        clock_str: str,
        phase_name: str,
        *,
        blood_moon: bool = False,
    ) -> None:
        if not self.root.enabled:
            return
        self.update_drag()
        hdr = (location_name or "INDOORS").upper()
        if len(hdr) > 22:
            hdr = hdr[:21].rstrip() + "…"
        if self._last_header != hdr:
            self._last_header = hdr
            self._header.text = hdr
            self._header_shadow.text = hdr
        phase_lbl, rgb = indoor_clock_phase_style(phase_name, blood_moon=blood_moon)
        line = f"{clock_str} {phase_lbl}"
        if self._last_clock != line:
            self._last_clock = line
            self._clock_text.text = line
            self._clock_shadow.text = line
        if self._last_rgb != rgb:
            self._last_rgb = rgb
            col = color.rgb32(*rgb)
            self._clock_text.color = col
            self._accent.color = col
