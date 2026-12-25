"""Immersive seated bar camera & 3D cider glass visuals for The Pinecrest Inn.

Uses the same seated first-person FOV (62) and smooth camera blend as Tavern Dice,
looking East (+X) across the oak bar counter toward Bramwell and the spirit shelves.
"""
from __future__ import annotations

import math

from ursina import Entity, Text, Vec3, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.tavern_bar import CIDER_MAX_SIPS, TavernBarSession
from world.tavern_data import BAR_STOOL_X

BAR_COUNTER_TOP_Y = 1.21
GLASS_BAR_X = 7.04
GLASS_H = 0.24
GLASS_W = 0.145
LIQUID_MAX_H = 0.185
LIQUID_W = 0.118


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def seated_bar_camera_pose(seat_z: float) -> tuple[Vec3, Vec3]:
    """Return (cam_pos, look_target) for a player seated at barstool `seat_z`."""
    cam_pos = Vec3(BAR_STOOL_X - 0.10, 1.88, float(seat_z))
    look_pos = Vec3(9.10, 1.48, float(seat_z))
    return cam_pos, look_pos


class TavernBarVisuals:
    """Manages the seated bar camera, interactive 3D cider glass, and minimal bar HUD."""

    def __init__(self, scene_root: Entity) -> None:
        """Build the cider glass and the seated bar view, hidden until the player sits."""
        self.scene_root = scene_root
        self._cam_blend = 0.0
        self._seat_z = 0.0

        # 3D glass assembly (parented to scene_root, positioned on the oak bar top)
        self.glass_root = Entity(parent=scene_root, enabled=False)
        self.glass_pivot = Entity(parent=self.glass_root, position=(GLASS_BAR_X, BAR_COUNTER_TOP_Y, 0.0))

        # Thick glass base sitting on counter (zero Z-fighting with counter top at +0.002)
        glass_col = color.rgba32(218, 232, 238, 128)
        glass_rim_col = color.rgba32(236, 244, 248, 168)
        self._glass_base = Entity(
            parent=self.glass_pivot,
            model="cube",
            position=(0.0, 0.018, 0.0),
            scale=(GLASS_W, 0.032, GLASS_W),
            color=glass_col,
            shader=unlit_shader,
            unlit=True,
        )
        # 4 thin glass walls around the golden cider interior
        wall_t = 0.014
        wall_h = GLASS_H - 0.034
        wall_y = 0.034 + wall_h * 0.5
        hw = GLASS_W * 0.5 - wall_t * 0.5
        for px, pz, sx, sz in (
            (-hw, 0.0, wall_t, GLASS_W),
            (hw, 0.0, wall_t, GLASS_W),
            (0.0, -hw, GLASS_W - wall_t * 2.0, wall_t),
            (0.0, hw, GLASS_W - wall_t * 2.0, wall_t),
        ):
            Entity(
                parent=self.glass_pivot,
                model="cube",
                position=(px, wall_y, pz),
                scale=(sx, wall_h, sz),
                color=glass_col,
                shader=unlit_shader,
                unlit=True,
            )
        # Subtle glass rim lip
        rim_y = GLASS_H + 0.006
        for px, pz, sx, sz in (
            (-hw, 0.0, wall_t + 0.006, GLASS_W + 0.006),
            (hw, 0.0, wall_t + 0.006, GLASS_W + 0.006),
            (0.0, -hw, GLASS_W - wall_t * 2.0, wall_t + 0.006),
            (0.0, hw, GLASS_W - wall_t * 2.0, wall_t + 0.006),
        ):
            Entity(
                parent=self.glass_pivot,
                model="cube",
                position=(px, rim_y, pz),
                scale=(sx, 0.012, sz),
                color=glass_rim_col,
                shader=unlit_shader,
                unlit=True,
            )

        # Warm amber pine cider liquid inside the glass (scale_y tracks fill_ratio)
        self.cider_liquid = Entity(
            parent=self.glass_pivot,
            model="cube",
            position=(0.0, 0.036 + LIQUID_MAX_H * 0.5, 0.0),
            scale=(LIQUID_W, LIQUID_MAX_H, LIQUID_W),
            color=color.rgb32(214, 140, 34),
            shader=lit_with_shadows_shader,
        )
        # Creamy cider foam head riding atop the liquid
        self.cider_foam = Entity(
            parent=self.glass_pivot,
            model="cube",
            position=(0.0, 0.036 + LIQUID_MAX_H + 0.011, 0.0),
            scale=(LIQUID_W - 0.006, 0.020, LIQUID_W - 0.006),
            color=color.rgb32(246, 232, 188),
            shader=lit_with_shadows_shader,
        )

        # Minimal bar HUD matching TavernDiceVisuals style
        self.ui_root = Entity(parent=camera.ui, enabled=False)
        self.top_bg = _ui_layer(
            Entity(parent=self.ui_root, model="quad", position=(0.0, 0.395), scale=(0.76, 0.046), color=color.rgba32(18, 14, 12, 224)),
            18,
        )
        self.top_text = _ui_layer(
            Text(parent=self.ui_root, text="", origin=(0, 0), position=(0.0, 0.395), scale=0.72, color=color.rgb32(252, 232, 174), use_tags=False),
            20,
        )
        self.bot_bg = _ui_layer(
            Entity(parent=self.ui_root, model="quad", position=(0.0, -0.415), scale=(1.12, 0.052), color=color.rgba32(18, 14, 12, 224)),
            18,
        )
        self.bot_text = _ui_layer(
            Text(parent=self.ui_root, text="", origin=(0, 0), position=(0.0, -0.415), scale=0.68, color=color.rgb32(242, 226, 184), use_tags=False),
            20,
        )

    def set_active(self, active: bool, seat_z: float = 0.0) -> None:
        self._seat_z = float(seat_z)
        self.ui_root.enabled = active
        if active:
            self._cam_blend = 0.0
            self.glass_root.enabled = False
        else:
            self.glass_root.enabled = False

    def destroy(self) -> None:
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.glass_root is not None:
            destroy(self.glass_root)
            self.glass_root = None

    def apply_seated_camera(self, dt: float) -> None:
        self._cam_blend = min(1.0, self._cam_blend + dt * 6.0)
        k = 1.0 - (1.0 - self._cam_blend) ** 3
        cam_pos, look_pos = seated_bar_camera_pose(self._seat_z)
        camera.fov = 62
        if self._cam_blend < 0.99:
            camera.position = camera.position + (cam_pos - camera.position) * max(0.22, k)
        else:
            camera.position = cam_pos
        dx = look_pos.x - camera.position.x
        dy = look_pos.y - camera.position.y
        dz = look_pos.z - camera.position.z
        horiz = max(0.01, math.hypot(dx, dz))
        yaw = math.degrees(math.atan2(dx, dz))
        pitch = -math.degrees(math.atan2(dy, horiz))
        camera.rotation = (pitch, yaw, 0.0)

    def update(self, dt: float, session: TavernBarSession) -> None:
        if not session.is_active:
            return
        self._seat_z = session.seat_z
        self.apply_seated_camera(dt)

        # Update cider glass visibility, liquid level, and sip lift/tilt animation
        self.glass_root.enabled = session.has_cider
        if session.has_cider:
            sip = session.sip_anim
            # Lift up and toward the seated player (-X), tilting gently as they drink
            self.glass_pivot.position = (
                GLASS_BAR_X - sip * 0.44,
                BAR_COUNTER_TOP_Y + sip * 0.36,
                session.seat_z,
            )
            self.glass_pivot.rotation = (0.0, 0.0, sip * 24.0)

            ratio = session.fill_ratio
            if ratio > 0.0:
                liq_h = max(0.012, LIQUID_MAX_H * ratio)
                self.cider_liquid.enabled = True
                self.cider_liquid.scale_y = liq_h
                self.cider_liquid.y = 0.036 + liq_h * 0.5
                self.cider_foam.enabled = True
                self.cider_foam.y = 0.036 + liq_h + 0.011
            else:
                self.cider_liquid.enabled = False
                self.cider_foam.enabled = False

            if session.sips_remaining >= CIDER_MAX_SIPS:
                self.top_text.text = f"Pinecrest Bar  •  Pine Cider ({session.sips_remaining}/{CIDER_MAX_SIPS} sips)"
                self.bot_text.text = "[F / Space / Click] Sip Cider   |   [R] Rooms   |   [Esc] Stand Up"
            elif session.sips_remaining > 0:
                self.top_text.text = f"Pinecrest Bar  •  Pine Cider ({session.sips_remaining}/{CIDER_MAX_SIPS} sips)"
                self.bot_text.text = f"[F / Space / Click] Sip Cider   |   [E / 1] Refill ({session.cider_cost_copper}c)   |   [R] Rooms   |   [Esc] Stand Up"
            else:
                self.top_text.text = "Pinecrest Bar  •  Empty Glass"
                self.bot_text.text = f"[E / 1] Order Another Cider ({session.cider_cost_copper}c)   |   [R] Rooms   |   [Esc] Stand Up"
        else:
            self.top_text.text = "Pinecrest Bar  •  The Pinecrest Inn"
            self.bot_text.text = f"[E / 1] Order Cider ({session.cider_cost_copper}c)   |   [R] Rooms & Lodging   |   [Esc] Stand Up"
