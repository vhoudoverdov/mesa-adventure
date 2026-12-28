"""Immersive 3D tabletop visuals & seated first-person camera for Tavern Poker Dice.

Renders a wooden & green-felt dice tray directly on a real table inside The Pinecrest Inn,
with 10 articulated 3D pip-dice (5 ivory player dice + 5 crimson opponent dice) that
tumble, bounce, and slide onto the held rail right in front of your seated opponent—no
abstract scene cut required!
"""
from __future__ import annotations

import math

from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.tavern_dice import WAGER_OPTIONS, TavernDiceSession
from core.currency import Currency, format_copper


# Dedicated Dice Table inside The Pinecrest Inn (Center-West dining table facing the roaring hearth!)
DICE_TABLE_X = -3.6
DICE_TABLE_Z = 1.8
DICE_TABLE_TOP_Y = 0.90

# Seated first-person camera looking across the green-felt dice tray at your opponent & the hearth
SEATED_CAM_POS = Vec3(DICE_TABLE_X, 1.80, DICE_TABLE_Z - 1.65)
SEATED_CAM_LOOK = Vec3(DICE_TABLE_X, 1.06, DICE_TABLE_Z + 0.32)
OPPONENT_SEAT_POS = (DICE_TABLE_X, 0.0, DICE_TABLE_Z + 1.38)


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def _world_to_ui(world_pos: Vec3) -> tuple[float, float] | None:
    p_cam = camera.get_relative_point(scene, Point3(world_pos.x, world_pos.y, world_pos.z))
    if p_cam.z <= 0.20:
        return None
    p2d = Point2()
    if not camera.lens.project(p_cam, p2d):
        return None
    if abs(p2d.x) > 1.05 or abs(p2d.y) > 1.05:
        return None
    return (float(p2d.x) * window.aspect_ratio * 0.5, float(p2d.y) * 0.5)


# Exact Euler (rx, ry, rz) rotations so the corresponding pip face (1..6) points straight UP (+Y)
_DIE_FACE_ROTS: dict[int, tuple[float, float, float]] = {
    1: (0.0, 0.0, 0.0),      # +Y face
    2: (-90.0, 0.0, 0.0),    # +Z face -> rotated up to +Y
    3: (0.0, 0.0, -90.0),    # +X face -> rotated up to +Y
    4: (0.0, 0.0, 90.0),     # -X face -> rotated up to +Y
    5: (90.0, 0.0, 0.0),     # -Z face -> rotated up to +Y
    6: (180.0, 0.0, 0.0),    # -Y face -> rotated up to +Y
}


class _Die3D:
    """Blocky 3D die cube with crisp raised pips on all 6 faces (opposite faces sum to 7)."""

    def __init__(
        self,
        parent: Entity,
        body_rgb: tuple[int, int, int],
        pip_rgb: tuple[int, int, int],
        size: float = 0.145,
    ) -> None:
        """Build one die with pips on all six faces."""
        self.size = size
        self.root = Entity(parent=parent)
        self.cube = Entity(
            parent=self.root,
            model="cube",
            scale=(size, size, size),
            color=color.rgb32(*body_rgb),
            shader=lit_with_shadows_shader,
        )

        # Build 3D pips on all 6 faces
        h = size * 0.505
        d = size * 0.255
        ps = size * 0.155
        pt = size * 0.04

        def pip(pos: tuple[float, float, float], sc: tuple[float, float, float]) -> None:
            Entity(
                parent=self.root,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*pip_rgb),
                shader=unlit_shader,
                unlit=True,
            )

        # Face 1 (+Y): center
        pip((0.0, h, 0.0), (ps, pt, ps))
        # Face 6 (-Y): 2 columns of 3
        for px in (-d, d):
            for pz in (-d, 0.0, d):
                pip((px, -h, pz), (ps, pt, ps))
        # Face 2 (+Z): 2 diagonal
        for px, py in ((-d, -d), (d, d)):
            pip((px, py, h), (ps, ps, pt))
        # Face 5 (-Z): 4 corners + center
        for px, py in ((-d, -d), (-d, d), (0.0, 0.0), (d, -d), (d, d)):
            pip((px, py, -h), (ps, ps, pt))
        # Face 3 (+X): 3 diagonal
        for py, pz in ((-d, -d), (0.0, 0.0), (d, d)):
            pip((h, py, pz), (pt, ps, ps))
        # Face 4 (-X): 4 corners
        for py, pz in ((-d, -d), (-d, d), (d, -d), (d, d)):
            pip((-h, py, pz), (pt, ps, ps))

        # Golden highlight pad underneath die (enabled when held!)
        self.hold_pad = Entity(
            parent=parent,
            model="cube",
            scale=(size * 1.38, 0.014, size * 1.38),
            color=color.rgb32(255, 208, 72),
            shader=unlit_shader,
            unlit=True,
            enabled=False,
        )

    def set_enabled(self, vis: bool) -> None:
        self.root.enabled = vis
        if not vis:
            self.hold_pad.enabled = False

    def set_pose(
        self,
        x: float,
        y: float,
        z: float,
        face_value: int,
        held: bool = False,
        roll_t: float | None = None,
        seed_offset: float = 0.0,
    ) -> None:
        if roll_t is not None:
            # Playful tumbling arc onto the felt tray!
            bounce = abs(math.sin(roll_t * math.pi * 2.5)) * (1.0 - roll_t) * 0.30
            spin = (1.0 - roll_t) * 540.0
            rx, ry, rz = _DIE_FACE_ROTS.get(face_value, (0.0, 0.0, 0.0))
            self.root.position = (x, y + bounce, z)
            self.root.rotation = (
                rx + spin * (0.9 + 0.2 * math.sin(seed_offset)),
                ry + spin * 0.65 + seed_offset * 35.0,
                rz + spin * 0.55,
            )
            self.hold_pad.enabled = False
        else:
            rx, ry, rz = _DIE_FACE_ROTS.get(face_value, (0.0, 0.0, 0.0))
            self.root.position = (x, y, z)
            self.root.rotation = (rx, ry, rz)
            self.hold_pad.position = (x, DICE_TABLE_TOP_Y + 0.032, z)
            self.hold_pad.enabled = held


class TavernDiceVisuals:
    """3D tabletop dice tray, tumbling pip-dice, seated camera, and minimal HUD overlay."""

    def __init__(self, tavern_root: Entity) -> None:
        self.tray_root = Entity(parent=tavern_root, position=(DICE_TABLE_X, DICE_TABLE_TOP_Y, DICE_TABLE_Z))
        self._build_tabletop_tray()

        # 5 ivory player dice (near side) + 5 crimson opponent dice (far side)
        self.dice_root = Entity(parent=tavern_root, enabled=False)
        self.player_dice = [
            _Die3D(self.dice_root, body_rgb=(246, 238, 218), pip_rgb=(36, 30, 28))
            for _ in range(5)
        ]
        self.opp_dice = [
            _Die3D(self.dice_root, body_rgb=(176, 44, 48), pip_rgb=(248, 238, 214))
            for _ in range(5)
        ]

        # Minimal non-intrusive HUD strip (leaves the 3D tavern, table, dice & opponent completely open!)
        self.ui_root = Entity(parent=camera.ui, enabled=False)
        self.top_bg = _ui_layer(
            Entity(parent=self.ui_root, model="quad", position=(0.0, 0.395), scale=(1.12, 0.048), color=color.rgba32(18, 14, 12, 224)),
            18,
        )
        self.top_text = _ui_layer(
            Text(parent=self.ui_root, text="", origin=(0, 0), position=(0.0, 0.395), scale=0.74, color=color.rgb32(252, 232, 174), use_tags=False),
            20,
        )

        self.bot_bg = _ui_layer(
            Entity(parent=self.ui_root, model="quad", position=(0.0, -0.395), scale=(1.28, 0.056), color=color.rgba32(18, 14, 12, 228)),
            18,
        )
        self.bot_text = _ui_layer(
            Text(parent=self.ui_root, text="", origin=(0, 0), position=(0.0, -0.395), scale=0.72, color=color.rgb32(236, 240, 246), use_tags=False),
            20,
        )

        # Tiny screen-space [1]..[5] badges projected right below each of the player's 5 3D dice
        self.die_badges: list[tuple[Entity, Text]] = []
        for i in range(5):
            bg = _ui_layer(
                Entity(parent=self.ui_root, model="quad", scale=(0.056, 0.026), color=color.rgba32(18, 16, 14, 205), enabled=False),
                14,
            )
            txt = _ui_layer(
                Text(parent=self.ui_root, text=f"[{i + 1}]", origin=(0, 0), scale=0.60, color=color.rgb32(238, 234, 224), use_tags=False, enabled=False),
                16,
            )
            self.die_badges.append((bg, txt))

        self._saved_opp_pose: tuple[float, float, float, float] | None = None
        self._cam_blend: float = 0.0

    def _build_tabletop_tray(self) -> None:
        """Build the permanent oak-rimmed green-felt dice tray on the tavern's Dice Table."""
        wood_rim = (72, 44, 26)
        felt_green = (34, 92, 56)
        felt_center = (42, 108, 66)

        # Felt mat
        Entity(parent=self.tray_root, model="cube", position=(0.0, 0.015, 0.0), scale=(1.66, 0.03, 1.18), color=color.rgb32(*felt_green), shader=lit_with_shadows_shader)
        Entity(parent=self.tray_root, model="cube", position=(0.0, 0.022, 0.0), scale=(1.50, 0.02, 1.02), color=color.rgb32(*felt_center), shader=lit_with_shadows_shader)
        # Raised dark-oak tray border rails
        Entity(parent=self.tray_root, model="cube", position=(0.0, 0.042, 0.59), scale=(1.76, 0.085, 0.08), color=color.rgb32(*wood_rim), shader=lit_with_shadows_shader)
        Entity(parent=self.tray_root, model="cube", position=(0.0, 0.042, -0.59), scale=(1.76, 0.085, 0.08), color=color.rgb32(*wood_rim), shader=lit_with_shadows_shader)
        Entity(parent=self.tray_root, model="cube", position=(-0.84, 0.042, 0.0), scale=(0.08, 0.085, 1.14), color=color.rgb32(*wood_rim), shader=lit_with_shadows_shader)
        Entity(parent=self.tray_root, model="cube", position=(0.84, 0.042, 0.0), scale=(0.08, 0.085, 1.14), color=color.rgb32(*wood_rim), shader=lit_with_shadows_shader)
        # Brass divider inlay separating player & opponent halves
        Entity(parent=self.tray_root, model="cube", position=(0.0, 0.032, 0.0), scale=(1.46, 0.008, 0.022), color=color.rgb32(198, 162, 74), shader=unlit_shader, unlit=True)

    def set_active(self, active: bool) -> None:
        self.dice_root.enabled = active
        self.ui_root.enabled = active
        if active:
            self._cam_blend = 0.0
        else:
            for bg, txt in self.die_badges:
                bg.enabled = False
                txt.enabled = False

    def destroy(self) -> None:
        """Destroy dice UI on camera.ui and 3D tray/dice roots."""
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.dice_root is not None:
            destroy(self.dice_root)
            self.dice_root = None
        if self.tray_root is not None:
            destroy(self.tray_root)
            self.tray_root = None
        self.die_badges.clear()

    def apply_seated_camera(self, dt: float) -> None:
        """Smoothly glide into the seated first-person view looking across the 3D dice table."""
        self._cam_blend = min(1.0, self._cam_blend + min(dt, 0.05) * 6.5)
        k = 1.0 - (1.0 - self._cam_blend) ** 3
        camera.fov = 62
        if self._cam_blend < 0.99:
            camera.position = camera.position + (SEATED_CAM_POS - camera.position) * max(0.22, k)
        else:
            camera.position = SEATED_CAM_POS
        dx = SEATED_CAM_LOOK.x - camera.position.x
        dy = SEATED_CAM_LOOK.y - camera.position.y
        dz = SEATED_CAM_LOOK.z - camera.position.z
        horiz = max(0.01, math.hypot(dx, dz))
        yaw = math.degrees(math.atan2(dx, dz))
        pitch = -math.degrees(math.atan2(dy, horiz))
        camera.rotation = (pitch, yaw, 0.0)

    def update(self, dt: float, session: TavernDiceSession, currency: Currency) -> None:
        """Drive the dice camera, tumbling and held dice, hold badges and score bars."""
        if not session.is_active:
            return

        self.apply_seated_camera(dt)

        # Position 5 player dice (near half of tray) and 5 opponent dice (far half of tray)
        die_y = DICE_TABLE_TOP_Y + 0.03 + 0.074
        xs = [DICE_TABLE_X - 0.52 + i * 0.26 for i in range(5)]

        show_player_dice = session.state != TavernDiceSession.WAGER
        show_opp_dice = session.state in (
            TavernDiceSession.OPP_ROLLING,
            TavernDiceSession.OPP_THINKING,
            TavernDiceSession.OPP_REROLLING,
            TavernDiceSession.SHOWDOWN,
        )

        roll_prog = min(1.0, session.state_timer / max(0.01, session.ROLL_DURATION))

        for i, d3 in enumerate(self.player_dice):
            d3.set_enabled(show_player_dice)
            if not show_player_dice:
                continue
            held = session.player_held[i]
            # Held dice slide slightly toward the player onto the held rail!
            pz = DICE_TABLE_Z - (0.37 if held else 0.21)
            rolling = (session.state == TavernDiceSession.PLAYER_ROLLING) or (
                session.state == TavernDiceSession.PLAYER_REROLLING and not held
            )
            d3.set_pose(
                xs[i],
                die_y,
                pz,
                session.player_dice[i],
                held=held,
                roll_t=roll_prog if rolling else None,
                seed_offset=i * 1.37,
            )

        for i, d3 in enumerate(self.opp_dice):
            d3.set_enabled(show_opp_dice)
            if not show_opp_dice:
                continue
            held = session.opp_held[i]
            oz = DICE_TABLE_Z + (0.37 if held else 0.21)
            rolling = (session.state == TavernDiceSession.OPP_ROLLING) or (
                session.state == TavernDiceSession.OPP_REROLLING and not held
            )
            d3.set_pose(
                xs[i],
                die_y,
                oz,
                session.opp_dice[i],
                held=held,
                roll_t=roll_prog if rolling else None,
                seed_offset=(i + 5) * 1.51,
            )

        # Project [1]..[5] hold badges right beneath player's 5 3D dice during PLAYER_HOLD
        show_badges = session.state == TavernDiceSession.PLAYER_HOLD
        for i, (bg, txt) in enumerate(self.die_badges):
            if not show_badges:
                bg.enabled = False
                txt.enabled = False
                continue
            held = session.player_held[i]
            pz = DICE_TABLE_Z - (0.37 if held else 0.21)
            proj = _world_to_ui(Vec3(xs[i], die_y - 0.06, pz - 0.12))
            if proj is None:
                bg.enabled = False
                txt.enabled = False
                continue
            ux, uy = proj
            bg.position = (ux, uy, 0.0)
            txt.position = (ux, uy, 0.0)
            lbl = f"[{i + 1}] HOLD" if held else f"[{i + 1}]"
            if txt.text != lbl:
                txt.text = lbl
            bg.scale = (0.095 if held else 0.048, 0.026)
            bg.color = color.rgba32(146, 108, 28, 232) if held else color.rgba32(18, 16, 14, 205)
            txt.color = color.rgb32(255, 246, 198) if held else color.rgb32(236, 232, 222)
            bg.enabled = True
            txt.enabled = True

        # Update minimal top & bottom status bars
        wager_lbl = "Friendly (0c)" if session.wager_copper == 0 else format_copper(session.wager_copper)
        p_lbl = session.player_hand.label if show_player_dice else "--"
        o_lbl = session.opp_hand.label if show_opp_dice else "--"
        purse_lbl = currency.format_short()
        new_top = (
            f"TAVERN DICE vs {session.opponent_name}  |  Wager: {wager_lbl}  |  "
            f"You: {p_lbl}  |  {session.opponent_name}: {o_lbl}  |  Purse: {purse_lbl}"
        )
        if self.top_text.text != new_top:
            self.top_text.text = new_top
            self.top_bg.scale_x = max(1.12, self.top_text.width * self.top_text.scale_x + 0.056)

        if session.state == TavernDiceSession.WAGER:
            opts = []
            for idx, amt in enumerate(WAGER_OPTIONS):
                tag = "0c" if amt == 0 else format_copper(amt)
                mark = "*" if idx == session.wager_idx else ""
                opts.append(f"[{idx + 1}] {mark}{tag}{mark}")
            new_bot = "  ".join(opts) + "   |   [Space/Enter] Roll Dice   |   [Esc] Stand Up"
            self.bot_text.color = color.rgb32(246, 236, 204)
        elif session.state == TavernDiceSession.PLAYER_ROLLING:
            new_bot = "Rolling your ivory dice across the felt..."
            self.bot_text.color = color.rgb32(236, 240, 248)
        elif session.state == TavernDiceSession.PLAYER_HOLD:
            n_held = sum(1 for h in session.player_held if h)
            action_lbl = "Keep All 5" if n_held == 5 else f"Reroll {5 - n_held} Unheld"
            new_bot = f"[1-5] Toggle Hold   |   [Space/Enter] {action_lbl}   |   [Esc] Stand Up"
            self.bot_text.color = color.rgb32(255, 230, 142)
        elif session.state == TavernDiceSession.PLAYER_REROLLING:
            new_bot = "Rerolling unheld dice..."
            self.bot_text.color = color.rgb32(236, 240, 248)
        elif session.state in (TavernDiceSession.OPP_ROLLING, TavernDiceSession.OPP_THINKING, TavernDiceSession.OPP_REROLLING):
            new_bot = f"{session.opponent_name} is rolling the crimson dice..."
            self.bot_text.color = color.rgb32(255, 188, 168)
        else:
            new_bot = f"{session.outcome_text}   |   [Space/Enter] Play Again   |   [Esc] Stand Up"
            if session.outcome == "win":
                self.bot_text.color = color.rgb32(142, 246, 168)
            elif session.outcome == "lose":
                self.bot_text.color = color.rgb32(255, 138, 124)
            else:
                self.bot_text.color = color.rgb32(252, 224, 134)

        if self.bot_text.text != new_bot:
            self.bot_text.text = new_bot
