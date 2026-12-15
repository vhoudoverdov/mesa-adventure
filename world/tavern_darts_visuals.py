"""Immersive 3D under-stairs Darts Corridor, wall dartboard, flying darts, and first-person camera.

Mounted on the farthest-left West wall (`x = -11.90`, `z = 7.8`) directly beneath the
NW staircase landing inside The Pinecrest Inn so the under-stairs alcove becomes a
dedicated darts corridor!
"""
from __future__ import annotations

import math

from ursina import Entity, Text, Vec3, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.tavern_darts import (
    BOARD_RADIUS,
    DARTS_WAGER_OPTIONS,
    TavernDartsSession,
)
from core.currency import Currency, format_copper


# Dartboard mounted on the farthest-left West wall under the staircase landing, facing East (+X)
DARTBOARD_X = -11.90
DARTBOARD_Y = 1.68
DARTBOARD_Z = 7.80

# First-person standing camera just west of the stone fireplace (x = -4.20, z = 7.80)
# looking straight West down the under-stairs Darts Corridor at the far-left wall dartboard
OCHE_CAM_POS = Vec3(-4.20, 1.68, DARTBOARD_Z)
OCHE_CAM_LOOK = Vec3(DARTBOARD_X, DARTBOARD_Y, DARTBOARD_Z)


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class _Dart3D:
    """Blocky 3D feathered pub dart (steel tip, brass barrel, colorful fletching)."""

    def __init__(self, parent: Entity, flight_rgb: tuple[int, int, int]) -> None:
        self.root = Entity(parent=parent, enabled=False)
        # Dart points along -X (into the West wall dartboard!)
        # Steel needle tip
        Entity(parent=self.root, model="cube", position=(-0.10, 0.0, 0.0), scale=(0.14, 0.014, 0.014), color=color.rgb32(198, 206, 218), shader=lit_with_shadows_shader)
        # Brass grip barrel
        Entity(parent=self.root, model="cube", position=(0.04, 0.0, 0.0), scale=(0.16, 0.032, 0.032), color=color.rgb32(218, 174, 68), shader=lit_with_shadows_shader)
        # Dark shaft
        Entity(parent=self.root, model="cube", position=(0.18, 0.0, 0.0), scale=(0.14, 0.018, 0.018), color=color.rgb32(48, 44, 42), shader=lit_with_shadows_shader)
        # Crossed feathered fletching fins
        Entity(parent=self.root, model="cube", position=(0.27, 0.0, 0.0), scale=(0.11, 0.095, 0.012), color=color.rgb32(*flight_rgb), shader=lit_with_shadows_shader)
        Entity(parent=self.root, model="cube", position=(0.27, 0.0, 0.0), scale=(0.11, 0.012, 0.095), color=color.rgb32(*flight_rgb), shader=lit_with_shadows_shader)


class TavernDartsVisuals:
    """Permanent 3D Dartboard corridor props + live 3D aiming crosshair, flying darts & minimal HUD."""

    def __init__(self, tavern_root: Entity) -> None:
        self.corridor_root = Entity(parent=tavern_root)
        self._build_corridor_and_board()

        # 3D aiming crosshair right on the dartboard face
        self.crosshair_root = Entity(parent=tavern_root, enabled=False)
        self.cross_h = Entity(
            parent=self.crosshair_root,
            model="cube",
            scale=(0.014, 0.020, 0.16),
            color=color.rgb32(255, 232, 82),
            shader=unlit_shader,
            unlit=True,
        )
        self.cross_v = Entity(
            parent=self.crosshair_root,
            model="cube",
            scale=(0.014, 0.16, 0.020),
            color=color.rgb32(255, 232, 82),
            shader=unlit_shader,
            unlit=True,
        )
        # Guide line showing locked vertical/horizontal sweep track
        self.guide_line = Entity(
            parent=self.crosshair_root,
            model="cube",
            scale=(0.010, 0.010, BOARD_RADIUS * 2.2),
            color=color.rgba32(255, 232, 96, 120),
            shader=unlit_shader,
            unlit=True,
        )

        # 3 pinned/flying 3D darts (crimson, emerald, royal blue fletching)
        self.darts = [
            _Dart3D(tavern_root, (226, 56, 52)),
            _Dart3D(tavern_root, (58, 196, 112)),
            _Dart3D(tavern_root, (76, 162, 242)),
        ]

        # Minimal non-intrusive HUD strip (leaves the 3D darts corridor & board completely clear)
        self.ui_root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(Entity(parent=self.ui_root, model="quad", position=(0.0, 0.395), scale=(1.12, 0.048), color=color.rgba32(18, 14, 12, 224)), 18)
        self.top_text = _ui_layer(
            Text(parent=self.ui_root, text="", origin=(0, 0), position=(0.0, 0.395), scale=0.74, color=color.rgb32(252, 232, 174), use_tags=False),
            20,
        )
        _ui_layer(Entity(parent=self.ui_root, model="quad", position=(0.0, -0.395), scale=(1.26, 0.056), color=color.rgba32(18, 14, 12, 228)), 18)
        self.bot_text = _ui_layer(
            Text(parent=self.ui_root, text="", origin=(0, 0), position=(0.0, -0.395), scale=0.72, color=color.rgb32(236, 240, 246), use_tags=False),
            20,
        )

        self._cam_blend: float = 0.0

    def _build_corridor_and_board(self) -> None:
        """Build the dartboard cabinet, concentric pub board, brass sconce, chalkboard & floor oche."""
        bx, by, bz = DARTBOARD_X, DARTBOARD_Y, DARTBOARD_Z
        wood_dark = (68, 42, 26)
        wood_mid = (112, 72, 44)
        brass = (214, 172, 72)

        def box(pos, sc, rgb, rot=(0, 0, 0), emissive=False):
            return Entity(
                parent=self.corridor_root,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        # 1. Dark-oak backboard cabinet on farthest-left West wall
        box((bx + 0.02, by, bz), (0.08, 1.46, 1.46), wood_dark)
        box((bx + 0.04, by, bz), (0.06, 1.32, 1.32), (42, 30, 22))

        # 2. Concentric blocky pub dartboard rings (slightly stepped forward in +X so zero Z-fighting!)
        # Outer black surround (octagonal via two rotated squares, staggered 0.004 in X to prevent Z-fighting)
        r_out = BOARD_RADIUS * 2.08
        box((bx + 0.070, by, bz), (0.03, r_out, r_out), (26, 26, 30))
        box((bx + 0.074, by, bz), (0.03, r_out, r_out), (26, 26, 30), rot=(45, 0, 0))

        # Alternating outer ring (radius ~1.0)
        r1 = BOARD_RADIUS * 1.94
        box((bx + 0.090, by, bz), (0.022, r1, r1), (196, 46, 44))
        box((bx + 0.094, by, bz), (0.022, r1, r1), (42, 134, 68), rot=(45, 0, 0))

        # Main scoring face (cream & charcoal)
        r2 = BOARD_RADIUS * 1.72
        box((bx + 0.110, by, bz), (0.020, r2, r2), (236, 224, 192))
        box((bx + 0.114, by, bz), (0.020, r2, r2), (34, 34, 38), rot=(45, 0, 0))

        # Mid triple accent ring
        r3 = BOARD_RADIUS * 1.16
        box((bx + 0.128, by, bz), (0.018, r3, r3), (42, 134, 68))
        box((bx + 0.132, by, bz), (0.018, r3, r3), (196, 46, 44), rot=(45, 0, 0))

        # Inner ring
        r4 = BOARD_RADIUS * 0.98
        box((bx + 0.144, by, bz), (0.016, r4, r4), (34, 34, 38))
        box((bx + 0.148, by, bz), (0.016, r4, r4), (236, 224, 192), rot=(45, 0, 0))

        # Outer Bull (25 pts - bright green) & Inner Bullseye (50 pts - bright crimson)
        r_ob = BOARD_RADIUS * 0.56
        box((bx + 0.160, by, bz), (0.016, r_ob, r_ob), (44, 168, 76))
        box((bx + 0.164, by, bz), (0.016, r_ob, r_ob), (44, 168, 76), rot=(45, 0, 0))
        r_ib = BOARD_RADIUS * 0.27
        box((bx + 0.176, by, bz), (0.016, r_ib, r_ib), (226, 44, 44))
        box((bx + 0.180, by, bz), (0.016, r_ib, r_ib), (226, 44, 44), rot=(45, 0, 0))

        # 3. Warm glowing brass sconce lamp directly above the dartboard
        box((bx + 0.14, by + 0.90, bz), (0.28, 0.08, 0.08), brass)
        box((bx + 0.28, by + 0.84, bz), (0.18, 0.16, 0.34), (255, 218, 118), emissive=True)

        # 4. Pub chalkboard mounted on the West wall beside the dartboard (z = 6.72)
        box((bx + 0.04, by + 0.04, bz - 1.08), (0.06, 0.92, 0.62), wood_mid)
        box((bx + 0.06, by + 0.04, bz - 1.08), (0.04, 0.78, 0.48), (34, 42, 38))

        # 5. Floor runner & brass oche throw-line marking the Darts Corridor!
        box((-8.05, 0.025, bz), (7.6, 0.02, 1.48), (82, 34, 34))
        box((OCHE_CAM_POS.x, 0.045, OCHE_CAM_POS.z), (0.14, 0.04, 1.56), brass)

    def set_active(self, active: bool) -> None:
        self.ui_root.enabled = active
        if active:
            self._cam_blend = 0.0
            for d in self.darts:
                d.root.enabled = False
        else:
            self.crosshair_root.enabled = False

    def destroy(self) -> None:
        """Destroy darts UI on camera.ui and 3D corridor/crosshair roots."""
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.corridor_root is not None:
            destroy(self.corridor_root)
            self.corridor_root = None
        if self.crosshair_root is not None:
            destroy(self.crosshair_root)
            self.crosshair_root = None
        self.darts.clear()

    def apply_corridor_camera(self, dt: float) -> None:
        """Smoothly glide into the first-person oche view looking straight down the Darts Corridor."""
        self._cam_blend = min(1.0, self._cam_blend + min(dt, 0.05) * 6.5)
        k = 1.0 - (1.0 - self._cam_blend) ** 3
        camera.fov = 50
        if self._cam_blend < 0.99:
            camera.position = camera.position + (OCHE_CAM_POS - camera.position) * max(0.22, k)
        else:
            camera.position = OCHE_CAM_POS
        dx = OCHE_CAM_LOOK.x - camera.position.x
        dy = OCHE_CAM_LOOK.y - camera.position.y
        dz = OCHE_CAM_LOOK.z - camera.position.z
        horiz = max(0.01, math.hypot(dx, dz))
        yaw = math.degrees(math.atan2(dx, dz))
        pitch = -math.degrees(math.atan2(dy, horiz))
        camera.rotation = (pitch, yaw, 0.0)

    def update(self, dt: float, session: TavernDartsSession, currency: Currency) -> None:
        if not session.is_active:
            return

        self.apply_corridor_camera(dt)

        board_face_x = DARTBOARD_X + 0.200

        # 1. Crosshair & sweep guide on the 3D dartboard
        if session.state in (TavernDartsSession.AIM_H, TavernDartsSession.AIM_V):
            self.crosshair_root.enabled = True
            cz = DARTBOARD_Z + session.aim_u * BOARD_RADIUS
            cy = DARTBOARD_Y + session.aim_v * BOARD_RADIUS
            self.cross_h.position = (board_face_x, cy, cz)
            self.cross_v.position = (board_face_x, cy, cz)
            if session.state == TavernDartsSession.AIM_H:
                self.guide_line.position = (board_face_x - 0.004, DARTBOARD_Y, DARTBOARD_Z)
                self.guide_line.scale = (0.010, 0.012, BOARD_RADIUS * 2.2)
            else:
                self.guide_line.position = (board_face_x - 0.004, DARTBOARD_Y, cz)
                self.guide_line.scale = (0.010, BOARD_RADIUS * 2.2, 0.012)
        else:
            self.crosshair_root.enabled = False

        # 2. Pinned & flying 3D darts
        for i, d3 in enumerate(self.darts):
            if i < len(session.throws):
                res = session.throws[i]
                d3.root.enabled = True
                d3.root.position = (
                    board_face_x + 0.08,
                    DARTBOARD_Y + res.v * BOARD_RADIUS,
                    DARTBOARD_Z + res.u * BOARD_RADIUS,
                )
                d3.root.rotation = (0.0, 0.0, 4.0)
            elif i == len(session.throws) and session.state == TavernDartsSession.FLYING and session.pending_throw is not None:
                res = session.pending_throw
                t = min(1.0, session.flight_timer / max(0.01, session.FLIGHT_DURATION))
                start = Vec3(OCHE_CAM_POS.x - 0.38, OCHE_CAM_POS.y - 0.14, OCHE_CAM_POS.z + 0.12)
                end = Vec3(
                    board_face_x + 0.08,
                    DARTBOARD_Y + res.v * BOARD_RADIUS,
                    DARTBOARD_Z + res.u * BOARD_RADIUS,
                )
                arc_y = math.sin(t * math.pi) * 0.28
                d3.root.enabled = True
                d3.root.position = Vec3(
                    start.x + (end.x - start.x) * t,
                    start.y + (end.y - start.y) * t + arc_y,
                    start.z + (end.z - start.z) * t,
                )
                d3.root.rotation = (0.0, 0.0, -14.0 + 18.0 * t)
            else:
                d3.root.enabled = False

        # 3. Minimal HUD bars
        wager_lbl = "Friendly (0c)" if session.wager_copper == 0 else format_copper(session.wager_copper)
        hit_part = f"  |  Last: {session.last_hit_text}" if session.last_hit_text else ""
        new_top = (
            f"TAVERN DARTS vs {session.opponent_name}  |  Wager: {wager_lbl}  |  "
            f"You: {session.player_score}  ({session.darts_remaining} left)  |  "
            f"{session.opponent_name}: {session.opp_score}{hit_part}"
        )
        if self.top_text.text != new_top:
            self.top_text.text = new_top

        if session.state == TavernDartsSession.WAGER:
            opts = []
            for idx, amt in enumerate(DARTS_WAGER_OPTIONS):
                tag = "0c" if amt == 0 else format_copper(amt)
                mark = "*" if idx == session.wager_idx else ""
                opts.append(f"[{idx + 1}] {mark}{tag}{mark}")
            new_bot = "  ".join(opts) + "   |   [Space/LMB] Step Up & Aim   |   [Esc] Leave Corridor"
            self.bot_text.color = color.rgb32(246, 236, 204)
        elif session.state == TavernDartsSession.AIM_H:
            new_bot = f"Dart {len(session.throws) + 1}/3 — [Space / LMB] Lock Horizontal Aim   |   [Esc] Leave"
            self.bot_text.color = color.rgb32(255, 232, 134)
        elif session.state == TavernDartsSession.AIM_V:
            new_bot = f"Dart {len(session.throws) + 1}/3 — [Space / LMB] THROW DART!   |   [Esc] Leave"
            self.bot_text.color = color.rgb32(162, 246, 178)
        elif session.state == TavernDartsSession.FLYING:
            new_bot = "Dart in flight..."
            self.bot_text.color = color.rgb32(236, 240, 248)
        else:
            new_bot = f"{session.outcome_text}   |   [Space / LMB] Play Again   |   [Esc] Leave Corridor"
            if session.outcome == "win":
                self.bot_text.color = color.rgb32(142, 246, 168)
            elif session.outcome == "lose":
                self.bot_text.color = color.rgb32(255, 138, 124)
            else:
                self.bot_text.color = color.rgb32(252, 224, 134)

        if self.bot_text.text != new_bot:
            self.bot_text.text = new_bot
