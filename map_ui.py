"""Coordinate formatting helpers, live fog-of-war Tomb Block Mini-Map, and [Tab] Full Map overlay.

All 2D UI uses strict Panda3D `fixed` draw bins (zero Z-fighting or alpha occlusion) and
only rebuilds block quads on room change or map open so gameplay stays locked at 60 FPS.
"""
from __future__ import annotations

from ursina import Entity, Text, camera, color, destroy

from professions import PlayerProfile
from tomb_dungeon import DIR_OFFSETS, OVERWORLD_EXIT_ID, TombDungeon, TombRoomSpec
from world_data import (
    ALPINE_CENTER,
    MESA_CENTER,
    TOMB_EXTERIOR_CENTER,
    VALLEY_CENTER,
    WORLD_BOUND,
    WorldData,
)


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def compass_dir(yaw_deg: float) -> str:
    """Return 8-way cardinal heading label for Ursina yaw (0 deg = +Z North, +90 = +X East)."""
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int(((yaw_deg % 360.0) + 22.5) // 45) % 8]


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
) -> list[Entity]:
    """Render ONLY explored (visited) tomb rooms as a clean block-based grid with doorway connectors.

    Unexplored rooms remain strictly hidden (fog of war), while explored rooms display
    subtle doorway stubs on walls that lead to an unexplored neighbor so backtracking and
    frontier exploration feel intuitive.
    """
    created: list[Entity] = []
    explored = dungeon.explored_rooms()
    if not explored:
        return created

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

        if is_cur:
            # Crisp player center pip inside current room block
            pip = _ui_layer(
                Entity(
                    parent=parent,
                    model="quad",
                    position=(rx, ry),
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

    return created


class TombBlockMiniMap:
    """Compact live fog-of-war block grid mini-map shown in bottom-left while inside the Tomb."""

    def __init__(self, parent: Entity) -> None:
        self.root = Entity(parent=parent, enabled=False)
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
        self._grid_entities: list[Entity] = []

    def set_visible(self, vis: bool) -> None:
        if self.root.enabled != vis:
            self.root.enabled = vis

    def refresh(self, dungeon: TombDungeon, current_room_id: int) -> None:
        for e in self._grid_entities:
            destroy(e)
        self._grid_entities.clear()

        spec = dungeon.get_room(current_room_id)
        total = len(dungeon.rooms)
        title_s = f"TOMB MAP ({dungeon.visited_count}/{total})  [Tab] Full"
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

        foot_s = f"#{spec.room_id + 1:02d} ({spec.grid_x:+d},{spec.grid_z:+d}) {spec.name[:20]}\nDOORS: {' '.join(door_parts)}"
        if self._footer.text != foot_s:
            self._footer.text = foot_s

        self._grid_entities = _render_tomb_grid_blocks(
            parent=self._grid_holder,
            dungeon=dungeon,
            current_room_id=current_room_id,
            center_x=-0.67,
            center_y=-0.240,
            box_w=0.35,
            box_h=0.22,
            bin_base=16,
            show_labels=False,
        )


class FullMapOverlay:
    """Toggleable [Tab] Full Map overlay for both the fog-of-war Tomb Block Map and Overworld Coordinate Map."""

    def __init__(self) -> None:
        self.is_open: bool = False
        self.root = Entity(parent=camera.ui, enabled=False)

        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(1.36, 0.80),
                color=color.rgba32(14, 16, 26, 244),
            ),
            50,
        )
        self.header = _ui_layer(
            Text(
                parent=self.root,
                text="",
                position=(-0.64, 0.365),
                scale=0.86,
                color=color.rgb32(252, 220, 126),
                use_tags=False,
            ),
            62,
        )
        self.coord_line = _ui_layer(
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
        self.legend = _ui_layer(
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

        self._content_holder = Entity(parent=self.root)
        self._content_entities: list[Entity] = []

    def _clear_content(self) -> None:
        for e in self._content_entities:
            destroy(e)
        self._content_entities.clear()

    def close_map(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self._clear_content()

    def open_tomb_map(self, dungeon: TombDungeon, current_room_id: int, px: float, py: float, pz: float) -> None:
        self.is_open = True
        self.root.enabled = True
        self._clear_content()

        spec = dungeon.get_room(current_room_id)
        total = len(dungeon.rooms)
        self.header.text = f"SUNKEN SUN TOMB — EXPLORED BLOCK MAP  ({dungeon.visited_count}/{total} CHAMBERS DISCOVERED)"
        self.coord_line.text = (
            f"ROOM #{spec.room_id + 1:02d}: {spec.name} (Depth {spec.depth})  |  "
            f"{format_tomb_coords(spec, px, py, pz, dungeon.seed)}"
        )
        self.legend.text = (
            "[GOLD] You   [GREEN 'EX'] Entrance/Exit (0,0)   [TAN] Explored Room   "
            "[CYAN NUB] Unexplored Door   [Tab / Esc] Close"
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

        blocks = _render_tomb_grid_blocks(
            parent=self._content_holder,
            dungeon=dungeon,
            current_room_id=current_room_id,
            center_x=0.0,
            center_y=-0.015,
            box_w=1.18,
            box_h=0.52,
            bin_base=54,
            show_labels=True,
        )
        self._content_entities.extend(blocks)

    def open_overworld_map(
        self,
        world: WorldData,
        profile: PlayerProfile,
        px: float,
        py: float,
        pz: float,
        yaw_deg: float,
    ) -> None:
        self.is_open = True
        self.root.enabled = True
        self._clear_content()

        self.header.text = "MESA-ADVENTURE — OVERWORLD COORDINATE MAP  (X: -128..+128, Z: -128..+128)"
        self.coord_line.text = f"CURRENT POSITION: {format_overworld_coords(px, py, pz, yaw_deg)}"
        self.legend.text = (
            "[YELLOW] You   [ORANGE] Sunken Sun Tomb   [GREEN] Player Camps   "
            "[CYAN] Landmarks   [Tab / Esc] Close"
        )

        map_w, map_h = 0.62, 0.56
        cx0, cy0 = 0.0, -0.015

        def w2m(wx: float, wz: float) -> tuple[float, float]:
            u = max(-1.0, min(1.0, wx / WORLD_BOUND))
            v = max(-1.0, min(1.0, wz / WORLD_BOUND))
            return (cx0 + u * (map_w * 0.46), cy0 + v * (map_h * 0.46))

        # Background map frame + subtle coordinate crosshairs (X=0, Z=0)
        self._content_entities.append(
            _ui_layer(
                Entity(parent=self._content_holder, model="quad", position=(cx0, cy0), scale=(map_w, map_h), color=color.rgba32(22, 26, 36, 240)),
                52,
            )
        )
        self._content_entities.append(
            _ui_layer(
                Entity(parent=self._content_holder, model="quad", position=(cx0, cy0), scale=(map_w * 0.94, 0.0025), color=color.rgba32(66, 78, 98, 160)),
                53,
            )
        )
        self._content_entities.append(
            _ui_layer(
                Entity(parent=self._content_holder, model="quad", position=(cx0, cy0), scale=(0.0025, map_h * 0.94), color=color.rgba32(66, 78, 98, 160)),
                53,
            )
        )

        # Biome region markers
        for bname, (bx, bz), bcol in (
            ("RED-ROCK MESA", MESA_CENTER, (224, 118, 76)),
            ("EMERALD VALLEY", VALLEY_CENTER, (74, 186, 108)),
            ("ALPINE PEAKS", ALPINE_CENTER, (168, 218, 252)),
        ):
            mx, my = w2m(bx, bz)
            self._content_entities.append(
                _ui_layer(
                    Entity(parent=self._content_holder, model="quad", position=(mx, my), scale=(0.14, 0.12), color=color.rgba32(bcol[0], bcol[1], bcol[2], 62)),
                    54,
                )
            )
            self._content_entities.append(
                _ui_layer(
                    Text(parent=self._content_holder, text=bname, origin=(0, 0), position=(mx, my - 0.042), scale=0.46, color=color.rgb32(*bcol), use_tags=False),
                    58,
                )
            )

        # Landmarks & Sunken Sun Tomb
        for lm in world.landmarks:
            lx, ly = w2m(lm.x, lm.z)
            is_tomb = lm.id == "sun_tomb"
            lcol = color.rgb32(255, 164, 58) if is_tomb else color.rgb32(106, 224, 246)
            self._content_entities.append(
                _ui_layer(
                    Entity(parent=self._content_holder, model="quad", position=(lx, ly), scale=(0.015 if is_tomb else 0.010, 0.015 if is_tomb else 0.010), color=lcol),
                    57,
                )
            )
        tx, ty = w2m(*TOMB_EXTERIOR_CENTER)
        self._content_entities.append(
            _ui_layer(
                Text(parent=self._content_holder, text="TOMB", origin=(0, 0), position=(tx + 0.036, ty + 0.012), scale=0.46, color=color.rgb32(255, 188, 86), use_tags=False),
                59,
            )
        )

        # Player-pitched camps
        for camp in profile.player_camps:
            kx, ky = w2m(camp["x"], camp["z"])
            self._content_entities.append(
                _ui_layer(
                    Entity(parent=self._content_holder, model="quad", position=(kx, ky), scale=(0.012, 0.012), color=color.rgb32(106, 232, 138)),
                    58,
                )
            )

        # Player live position pin
        umx, umy = w2m(px, pz)
        self._content_entities.append(
            _ui_layer(
                Entity(parent=self._content_holder, model="quad", position=(umx, umy), scale=(0.018, 0.018), color=color.rgb32(255, 234, 86)),
                60,
            )
        )
        self._content_entities.append(
            _ui_layer(
                Text(parent=self._content_holder, text="YOU", origin=(0, 0), position=(umx, umy + 0.022), scale=0.52, color=color.rgb32(255, 244, 148), use_tags=False),
                61,
            )
        )
