"""Ursina 3D renderer for the two-story Alpine Tavern ('The Pinecrest Inn').

Batches all static timber/stone architecture, bar counter, hearth, dining tables,
staircase, beds, chests, and railings into 2 GPU draw calls (lit + unlit) for locked
60 FPS, while animating hinged guest-room doors, flickering hearth flames, and
articulated tavern NPCs with crisp screen-space nameplates and dialogue bubbles.
"""
from __future__ import annotations

import math
import textwrap

import numpy as np
from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.atmosphere import sample_sky_state
from world.tavern_data import (
    CEIL_Y,
    FLOOR1_Y,
    FLOOR2_Y,
    STAIR_X_MAX,
    STAIR_X_MIN,
    STAIR_Z_BOTTOM,
    STAIR_Z_TOP,
    TAVERN_HALF_X,
    TAVERN_HALF_Z,
    TavernDoor,
    TavernNPC,
    TavernWindow,
    TavernWorldData,
)


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    """Combine static geometry into 1 GPU draw call with NaN-safe flat face normals."""
    if not bucket.children:
        return
    mesh = bucket.combine(auto_destroy=True)
    if mesh is None or not mesh.vertices:
        return
    if not emissive:
        verts = np.array([(v[0], v[1], v[2]) for v in mesh.vertices], dtype=np.float32)
        n_tris = len(verts) // 3
        tris = verts[: n_tris * 3].reshape(n_tris, 3, 3)
        n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.maximum(lens, 1e-6)
        norms = np.repeat(n, 3, axis=0)
        mesh.normals = [Vec3(float(nv[0]), float(nv[1]), float(nv[2])) for nv in norms]
        mesh.generate()
        bucket.shader = lit_with_shadows_shader
    else:
        bucket.shader = unlit_shader
        bucket.unlit = True
    bucket.double_sided = True


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


def _world_to_ui(world_pos: Vec3) -> tuple[float, float] | None:
    p_cam = camera.get_relative_point(scene, Point3(world_pos.x, world_pos.y, world_pos.z))
    if p_cam.z <= 0.35:
        return None
    p2d = Point2()
    if not camera.lens.project(p_cam, p2d):
        return None
    if abs(p2d.x) > 1.05 or abs(p2d.y) > 1.05:
        return None
    return (float(p2d.x) * window.aspect_ratio * 0.5, float(p2d.y) * 0.5)


class TavernNPCVisual:
    """Articulated blocky 3D tavern character + crisp screen-space nameplate & speech bubble."""

    def __init__(self, npc: TavernNPC, world_root: Entity, ui_root: Entity) -> None:
        self.npc = npc
        self.root = Entity(parent=world_root)
        self.body_pivot = Entity(parent=self.root)

        def part(pos, sc, rgb, par=None):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        # Articulated legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.14, 0.50, 0.0))
        part((0, -0.24, 0), (0.20, 0.50, 0.22), (52, 46, 44), par=self.leg_l)
        self.leg_r = Entity(parent=self.body_pivot, position=(0.14, 0.50, 0.0))
        part((0, -0.24, 0), (0.20, 0.50, 0.22), (52, 46, 44), par=self.leg_r)

        # Torso / tunic (gender-aware silhouette + hair)
        is_female = getattr(npc, "gender", "male") == "female"
        torso_w = 0.50 if is_female else 0.56
        part((0.0, 0.78, 0.0), (torso_w, 0.58, 0.34), npc.cloak_rgb)
        if is_female:
            skirt_rgb = (max(0, npc.cloak_rgb[0] - 14), max(0, npc.cloak_rgb[1] - 14), max(0, npc.cloak_rgb[2] - 14))
            part((0.0, 0.48, 0.0), (0.58, 0.24, 0.40), skirt_rgb)
        if npc.role == "innkeeper":
            # Cozy cream apron on front of torso
            part((0.0, 0.66, 0.19), (0.42, 0.58, 0.04), (238, 230, 212))

        arm_rgb = (
            max(0, npc.cloak_rgb[0] - 18),
            max(0, npc.cloak_rgb[1] - 18),
            max(0, npc.cloak_rgb[2] - 18),
        )
        arm_x = 0.32 if is_female else 0.36
        arm_w = 0.13 if is_female else 0.15
        self.arm_l = Entity(parent=self.body_pivot, position=(-arm_x, 0.96, 0.0))
        part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_l)
        self.arm_r = Entity(parent=self.body_pivot, position=(arm_x, 0.96, 0.0))
        part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_r)

        # Scarf/collar + head + eyes + hair/hat
        part((0.0, 1.09, 0.0), (0.46, 0.14, 0.38), npc.scarf_rgb)
        part((0.0, 1.32, 0.0), (0.38, 0.36, 0.38), npc.skin_rgb)
        part((-0.09, 1.35, 0.195), (0.06, 0.06, 0.02), (32, 30, 34))
        part((0.09, 1.35, 0.195), (0.06, 0.06, 0.02), (32, 30, 34))
        if is_female:
            hair_rgb = getattr(npc, "hair_rgb", (128, 72, 46))
            part((0.0, 1.32, -0.18), (0.44, 0.44, 0.14), hair_rgb)
            part((-0.20, 1.28, -0.02), (0.09, 0.38, 0.28), hair_rgb)
            part((0.20, 1.28, -0.02), (0.09, 0.38, 0.28), hair_rgb)
            part((0.0, 1.18, -0.23), (0.26, 0.24, 0.12), hair_rgb)
            part((0.0, 1.46, 0.0), (0.42, 0.07, 0.42), npc.scarf_rgb)

        if npc.role == "innkeeper":
            # Warm hair cap instead of wide travel hat
            part((0.0, 1.52, -0.02), (0.42, 0.12, 0.42), npc.hat_rgb)
        elif is_female:
            # Styled brimmed cap/hair crown showing off flowing hair
            part((0.0, 1.53, 0.0), (0.44, 0.11, 0.44), npc.hat_rgb)
            part((0.0, 1.61, 0.0), (0.28, 0.12, 0.28), npc.scarf_rgb)
        else:
            part((0.0, 1.53, 0.0), (0.60, 0.09, 0.60), npc.hat_rgb)
            hat_top = (
                max(0, npc.hat_rgb[0] - 16),
                max(0, npc.hat_rgb[1] - 16),
                max(0, npc.hat_rgb[2] - 16),
            )
            part((0.0, 1.63, 0.0), (0.34, 0.16, 0.34), hat_top)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.80, 0.025, 0.80),
            color=color.rgba32(14, 10, 8, 95),
            shader=unlit_shader,
            unlit=True,
        )

        # Screen-space nameplate + speech bubble (generous sizing so long titles never overrun!)
        label_str = f"{npc.name} ({npc.title})"
        name_col = (255, 224, 134) if npc.role == "innkeeper" else (238, 232, 218)
        self.name_text = _ui_layer(
            Text(
                parent=ui_root,
                text=label_str,
                origin=(0, 0),
                scale=0.60,
                color=color.rgb32(*name_col),
                use_tags=False,
                enabled=False,
            ),
            6,
        )
        w_bg = max(0.10, float(getattr(self.name_text, "width", 0.0)) * float(self.name_text.scale_x) + 0.024)
        self.name_bg = _ui_layer(
            Entity(
                parent=ui_root,
                model="quad",
                scale=(w_bg, 0.028),
                color=color.rgba32(28, 20, 14, 212),
                enabled=False,
            ),
            4,
        )

        self.bubble_bg = _ui_layer(
            Entity(
                parent=ui_root,
                model="quad",
                scale=(0.28, 0.036),
                color=color.rgba32(252, 246, 234, 244),
                enabled=False,
            ),
            8,
        )
        self.bubble_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(28, 22, 18),
                use_tags=False,
                enabled=False,
            ),
            9,
        )
        self._last_bubble: str = ""

    def set_ui_enabled(self, vis: bool) -> None:
        if not vis:
            self.name_bg.enabled = False
            self.name_text.enabled = False
            self.bubble_bg.enabled = False
            self.bubble_text.enabled = False

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.name_bg)
        destroy(self.name_text)
        destroy(self.bubble_bg)
        destroy(self.bubble_text)

    def update(self, time_s: float, show_ui: bool, player_floor: int) -> None:
        npc = self.npc
        self.root.position = (npc.x, npc.y, npc.z)
        self.root.rotation_y = npc.facing_deg

        swing = math.sin(npc.walk_phase) * 26.0 * npc.speed_ratio
        bob = abs(math.sin(npc.walk_phase)) * 0.04 * npc.speed_ratio
        self.body_pivot.y = bob
        self.leg_l.rotation_x = swing
        self.leg_r.rotation_x = -swing
        self.arm_l.rotation_x = -swing * 0.8
        self.arm_r.rotation_x = swing * 0.8
        self.shadow.position = (npc.x, npc.y + 0.025, npc.z)

        # Only show floating UI for NPCs on the same floor and reasonably close
        dist_cam = (camera.world_position - Vec3(npc.x, npc.y, npc.z)).length()
        if not show_ui or npc.floor != player_floor or dist_cam > 18.0:
            self.set_ui_enabled(False)
            return

        proj = _world_to_ui(Vec3(npc.x, npc.y + 2.04, npc.z))
        if proj is None:
            self.set_ui_enabled(False)
            return

        ux, uy = proj
        self.name_bg.position = (ux, uy, 0.0)
        self.name_text.position = (ux, uy, 0.0)
        self.name_bg.enabled = True
        self.name_text.enabled = True

        if npc.chat_text and time_s < npc.chat_until:
            if self._last_bubble != npc.chat_text:
                self._last_bubble = npc.chat_text
                wrapped = textwrap.fill(npc.chat_text, width=34)
                self.bubble_text.text = wrapped
                tw = float(getattr(self.bubble_text, "width", 0.0)) * float(self.bubble_text.scale_x)
                th = float(getattr(self.bubble_text, "height", 0.0)) * float(self.bubble_text.scale_y)
                bw = max(0.10, tw + 0.026)
                bh = max(0.028, th + 0.014)
                self.bubble_bg.scale = (bw, bh)
            by = uy + 0.026 + float(self.bubble_bg.scale_y) * 0.5
            self.bubble_bg.position = (ux, by, 0.0)
            self.bubble_text.position = (ux, by, 0.0)
            self.bubble_bg.enabled = True
            self.bubble_text.enabled = True
        else:
            self.bubble_bg.enabled = False
            self.bubble_text.enabled = False


class TavernWindowVisual:
    """Recessed exterior window diorama with simulated live Emerald Valley vistas & sliding curtains."""

    def __init__(self, win: TavernWindow, parent: Entity) -> None:
        self.win = win
        self._phase = float(win.room_number) * 1.73
        self._north_view = win.facing == "S"  # North outer wall looks North toward Alpine Peaks

        # Local frame: +Z points into the guest room, X in [-0.88, +0.88], Y in [-0.56, +0.56]
        self.root = Entity(
            parent=parent,
            position=(win.x, FLOOR2_Y + 1.85, win.z),
            rotation_y=180.0 if win.facing == "S" else 0.0,
        )

        # 1. Sky backdrop (upper zenith + lower horizon bands, driven by sample_sky_state)
        self.sky_top = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.28, 0.055),
            scale=(1.78, 0.58, 0.02),
            color=color.rgb32(62, 132, 212),
            shader=unlit_shader,
            unlit=True,
        )
        self.sky_horizon = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, -0.08, 0.062),
            scale=(1.78, 0.48, 0.02),
            color=color.rgb32(182, 214, 240),
            shader=unlit_shader,
            unlit=True,
        )

        # 2. Celestial layer: sun/moon disc + 5 twinkling night stars
        self.celestial = Entity(
            parent=self.root,
            model="cube",
            position=(0.25, 0.30, 0.082),
            scale=(0.15, 0.15, 0.02),
            color=color.rgb32(255, 242, 178),
            shader=unlit_shader,
            unlit=True,
        )
        self.stars: list[tuple[Entity, float]] = []
        for idx, (sx, sy) in enumerate(((-0.62, 0.40), (-0.24, 0.44), (0.08, 0.34), (0.44, 0.42), (0.68, 0.28))):
            st = Entity(
                parent=self.root,
                model="cube",
                position=(sx, sy, 0.080),
                scale=(0.032, 0.032, 0.02),
                color=color.rgb32(236, 244, 255),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            self.stars.append((st, idx * 1.4 + self._phase))

        # 3. Drifting puffy clouds (varied count, altitudes & speeds per room)
        self.clouds: list[tuple[Entity, float, float, float]] = []
        cloud_presets = {
            101: ((0.38, 0.068, 0.15, 0.34), (0.20, 0.044, 0.95, 0.24)),
            102: ((0.34, 0.055, 0.45, 0.28), (0.24, 0.082, 1.15, 0.20), (0.42, 0.038, 0.80, 0.24)),
            103: ((0.36, 0.048, 0.20, 0.36),),
            104: ((0.40, 0.090, 0.65, 0.22), (0.26, 0.060, 0.10, 0.18)),
            105: ((0.35, 0.062, 0.30, 0.32), (0.18, 0.046, 1.05, 0.26)),
            106: ((0.32, 0.040, 0.55, 0.38), (0.42, 0.054, 1.25, 0.24)),
        }
        for cy, spd, off, cw in cloud_presets.get(win.room_number, ((0.34, 0.065, 0.2, 0.30),)):
            cl = Entity(parent=self.root, position=(0.0, cy, 0.095))
            Entity(
                parent=cl, model="cube", position=(0.0, 0.0, 0.0), scale=(cw, 0.072, 0.02),
                color=color.rgb32(246, 248, 252), shader=unlit_shader, unlit=True,
            )
            Entity(
                parent=cl, model="cube", position=(cw * 0.14, 0.040, 0.002), scale=(cw * 0.62, 0.052, 0.02),
                color=color.rgb32(250, 252, 255), shader=unlit_shader, unlit=True,
            )
            self.clouds.append((cl, spd, off + self._phase * 0.25, cy))

        # 4. Six distinct room-specific landscapes & landmarks (Rooms 101-106)
        self._landscape_parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._emissive_fx: list[tuple[str, Entity, float, float, float]] = []

        def _add_scenery(pos, scl, rgb):
            e = Entity(
                parent=self.root,
                model="cube",
                position=pos,
                scale=scl,
                color=color.rgb32(*rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self._landscape_parts.append((e, rgb))
            return e

        def _add_glow(kind: str, pos, scl, rgb, phase: float = 0.0):
            e = Entity(
                parent=self.root,
                model="cube",
                position=pos,
                scale=scl,
                color=color.rgb32(*rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self._emissive_fx.append((kind, e, pos[0], pos[1], phase))
            return e

        rnum = win.room_number
        if rnum == 101:
            # Room 101 (NW): Tall Alpine Peaks + Cascading Mountain Waterfall + Spruce Grove
            for mx, mw, mh in ((-0.46, 0.66, 0.58), (0.18, 0.58, 0.48), (0.64, 0.44, 0.34)):
                _add_scenery((mx, -0.34 + mh * 0.5, 0.106), (mw, mh, 0.02), (104, 122, 154))
                _add_scenery((mx, -0.34 + mh - 0.055, 0.110), (mw * 0.48, 0.11, 0.02), (238, 244, 252))
            _add_scenery((0.0, -0.44, 0.116), (1.78, 0.28, 0.02), (68, 128, 70))
            # Shimmering waterfall ribbon + cool blue plunge pool
            _add_scenery((-0.44, -0.14, 0.118), (0.11, 0.44, 0.02), (126, 206, 244))
            _add_glow("waterfall", (-0.44, -0.14, 0.123), (0.075, 0.10, 0.02), (214, 244, 255), 0.0)
            _add_glow("waterfall", (-0.44, -0.26, 0.123), (0.09, 0.08, 0.02), (226, 248, 255), 1.6)
            _add_scenery((-0.44, -0.46, 0.121), (0.48, 0.12, 0.02), (76, 166, 218))
            for tx in (0.10, 0.28, 0.52, 0.72):
                _add_scenery((tx, -0.25, 0.121), (0.09, 0.18, 0.02), (38, 86, 46))
        elif rnum == 102:
            # Room 102 (North Center): Twin Pine Ridges + Explorer Camp Tent & Flickering Campfire
            for mx, mw, mh in ((-0.54, 0.56, 0.40), (0.48, 0.62, 0.46)):
                _add_scenery((mx, -0.34 + mh * 0.5, 0.106), (mw, mh, 0.02), (112, 128, 152))
                _add_scenery((mx, -0.34 + mh - 0.045, 0.110), (mw * 0.42, 0.09, 0.02), (234, 240, 248))
            _add_scenery((0.0, -0.44, 0.116), (1.78, 0.28, 0.02), (78, 142, 72))
            # Cozy explorer canvas tent + warm campfire + rising smoke puff
            _add_scenery((-0.24, -0.27, 0.121), (0.24, 0.16, 0.02), (218, 176, 114))
            _add_scenery((-0.24, -0.31, 0.123), (0.08, 0.09, 0.02), (78, 52, 34))
            _add_glow("campfire", (0.04, -0.33, 0.124), (0.075, 0.085, 0.02), (255, 168, 48), 0.3)
            _add_glow("smoke", (0.04, -0.20, 0.123), (0.065, 0.05, 0.02), (210, 214, 224), 0.0)
            for tx in (-0.68, -0.52, 0.42, 0.68):
                _add_scenery((tx, -0.26, 0.120), (0.09, 0.16, 0.02), (42, 92, 48))
        elif rnum == 103:
            # Room 103 (NE): Valley River, Wooden Footbridge & Seated Angler
            for mx, mw, mh in ((-0.40, 0.64, 0.30), (0.36, 0.70, 0.36)):
                _add_scenery((mx, -0.34 + mh * 0.5, 0.106), (mw, mh, 0.02), (96, 134, 98))
            _add_scenery((0.0, -0.43, 0.115), (1.78, 0.30, 0.02), (80, 144, 74))
            # Winding blue river + arched wooden footbridge
            _add_scenery((0.0, -0.46, 0.119), (1.78, 0.14, 0.02), (68, 154, 212))
            _add_scenery((-0.18, -0.37, 0.123), (0.42, 0.055, 0.02), (134, 88, 52))
            _add_scenery((-0.34, -0.41, 0.122), (0.05, 0.10, 0.02), (104, 66, 38))
            _add_scenery((-0.02, -0.41, 0.122), (0.05, 0.10, 0.02), (104, 66, 38))
            # Seated angler on the far bank + tiny bobbing fishing ripple
            _add_scenery((0.34, -0.34, 0.124), (0.055, 0.085, 0.02), (74, 132, 178))
            _add_scenery((0.34, -0.28, 0.124), (0.044, 0.044, 0.02), (242, 206, 168))
            _add_glow("ripple", (0.18, -0.45, 0.125), (0.09, 0.025, 0.02), (206, 240, 255), 0.7)
            for tx in (-0.68, 0.64):
                _add_scenery((tx, -0.24, 0.120), (0.10, 0.18, 0.02), (46, 98, 50))
        elif rnum == 104:
            # Room 104 (SW): Red-Rock Mesa Buttes, Desert Spire & Canyon Trail
            for bx, bw, bh in ((-0.54, 0.52, 0.34), (0.12, 0.24, 0.42), (0.56, 0.54, 0.28)):
                _add_scenery((bx, -0.32 + bh * 0.5, 0.106), (bw, bh, 0.02), (188, 98, 66))
                _add_scenery((bx, -0.32 + bh + 0.02, 0.109), (bw * 0.74, 0.055, 0.02), (218, 132, 86))
            _add_scenery((0.0, -0.44, 0.116), (1.78, 0.28, 0.02), (176, 146, 86))
            _add_scenery((0.0, -0.48, 0.119), (1.78, 0.08, 0.02), (144, 112, 68))
            for cx in (-0.62, 0.34):
                _add_scenery((cx, -0.31, 0.121), (0.05, 0.13, 0.02), (66, 128, 64))
        elif rnum == 105:
            # Room 105 (South Center): Sunlit Wildflower Meadow, Gentle Stream & Forest Bear
            for hx, hw, hh in ((-0.42, 0.76, 0.24), (0.44, 0.74, 0.28)):
                _add_scenery((hx, -0.34 + hh * 0.5, 0.106), (hw, hh, 0.02), (96, 154, 78))
            _add_scenery((0.0, -0.44, 0.116), (1.78, 0.28, 0.02), (88, 158, 72))
            _add_scenery((0.0, -0.50, 0.119), (1.78, 0.08, 0.02), (76, 166, 218))
            # Wildflower specks across the meadow
            for fx, fy, frgb in (
                (-0.56, -0.38, (252, 214, 74)), (-0.32, -0.42, (242, 122, 148)),
                (-0.08, -0.36, (252, 214, 74)), (0.22, -0.41, (142, 188, 252)),
                (0.50, -0.37, (246, 148, 164)), (0.68, -0.43, (252, 224, 92)),
            ):
                _add_scenery((fx, fy, 0.122), (0.04, 0.036, 0.02), frgb)
            for tx in (-0.70, 0.68):
                _add_scenery((tx, -0.24, 0.120), (0.10, 0.18, 0.02), (48, 108, 52))
        else:
            # Room 106 (SE): Distant Stone Watchtower Ruin, Fen Reeds & Beacon Lantern
            for hx, hw, hh in ((-0.46, 0.68, 0.26), (0.38, 0.64, 0.34)):
                _add_scenery((hx, -0.34 + hh * 0.5, 0.106), (hw, hh, 0.02), (76, 118, 92))
            # Distant stone watchtower silhouette on the eastern outcrop
            _add_scenery((0.40, -0.02, 0.112), (0.18, 0.34, 0.02), (124, 122, 130))
            _add_scenery((0.40, 0.16, 0.113), (0.23, 0.055, 0.02), (108, 106, 116))
            _add_glow("beacon", (0.40, 0.10, 0.116), (0.055, 0.065, 0.02), (255, 214, 96), 0.0)
            _add_scenery((0.0, -0.44, 0.116), (1.78, 0.28, 0.02), (62, 114, 76))
            _add_scenery((0.0, -0.49, 0.119), (1.78, 0.09, 0.02), (56, 124, 128))
            for tx in (-0.64, -0.22, 0.12):
                _add_scenery((tx, -0.26, 0.120), (0.08, 0.17, 0.02), (40, 82, 56))

        # 5. Simulated outside activity: birds, night fireflies & room-specific strolling figure/critter
        self.bird = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.12, 0.128),
            scale=(0.095, 0.024, 0.02) if rnum == 101 else (0.078, 0.022, 0.02),
            color=color.rgb32(42, 46, 56),
            shader=unlit_shader,
            unlit=True,
        )
        self.fireflies: list[tuple[Entity, float]] = []
        ff_xs = (-0.52, -0.18, 0.24, 0.56) if rnum == 106 else (-0.34, 0.32)
        for f_idx, fx in enumerate(ff_xs):
            ff = Entity(
                parent=self.root,
                model="cube",
                position=(fx, -0.24, 0.130),
                scale=(0.036, 0.036, 0.02),
                color=color.rgb32(255, 232, 118),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            self.fireflies.append((ff, f_idx * 1.9 + self._phase))

        # Room-specific wandering subject (bear in 105, golden butterfly in 103, distinct explorers elsewhere)
        self._walker_kind = "bear" if rnum == 105 else ("butterfly" if rnum == 103 else "explorer")
        self.walker = Entity(parent=self.root, position=(0.0, -0.36, 0.128))
        if self._walker_kind == "bear":
            Entity(
                parent=self.walker, model="cube", position=(0.0, 0.0, 0.0), scale=(0.14, 0.08, 0.02),
                color=color.rgb32(118, 76, 46), shader=unlit_shader, unlit=True,
            )
            Entity(
                parent=self.walker, model="cube", position=(0.075, 0.02, 0.0), scale=(0.055, 0.055, 0.02),
                color=color.rgb32(102, 64, 38), shader=unlit_shader, unlit=True,
            )
        elif self._walker_kind == "butterfly":
            Entity(
                parent=self.walker, model="cube", position=(0.0, 0.0, 0.0), scale=(0.055, 0.038, 0.02),
                color=color.rgb32(255, 212, 92), shader=unlit_shader, unlit=True,
            )
        else:
            cloak_palette = {
                101: (198, 72, 68),
                102: (62, 158, 142),
                104: (212, 148, 64),
                106: (146, 92, 178),
            }
            Entity(
                parent=self.walker, model="cube", position=(0.0, 0.0, 0.0), scale=(0.055, 0.09, 0.02),
                color=color.rgb32(*cloak_palette.get(rnum, (186, 84, 72))),
                shader=unlit_shader, unlit=True,
            )
            Entity(
                parent=self.walker, model="cube", position=(0.0, 0.068, 0.0), scale=(0.044, 0.044, 0.02),
                color=color.rgb32(242, 206, 168), shader=unlit_shader, unlit=True,
            )

        # 6. Window timber frame + sill + cross-mullions (lit, cleanly framing the recessed vista)
        frame_c = color.rgb32(84, 52, 32)
        sill_c = color.rgb32(106, 68, 42)
        # Outer casing
        Entity(parent=self.root, model="cube", position=(0.0, 0.60, 0.145), scale=(1.98, 0.10, 0.12), color=frame_c, shader=lit_with_shadows_shader)
        Entity(parent=self.root, model="cube", position=(0.0, -0.60, 0.165), scale=(2.06, 0.11, 0.18), color=sill_c, shader=lit_with_shadows_shader)
        Entity(parent=self.root, model="cube", position=(-0.94, 0.0, 0.145), scale=(0.10, 1.24, 0.12), color=frame_c, shader=lit_with_shadows_shader)
        Entity(parent=self.root, model="cube", position=(0.94, 0.0, 0.145), scale=(0.10, 1.24, 0.12), color=frame_c, shader=lit_with_shadows_shader)
        # Thin cross-mullions
        Entity(parent=self.root, model="cube", position=(0.0, 0.0, 0.148), scale=(0.045, 1.16, 0.05), color=frame_c, shader=lit_with_shadows_shader)
        Entity(parent=self.root, model="cube", position=(0.0, 0.02, 0.148), scale=(1.82, 0.045, 0.05), color=frame_c, shader=lit_with_shadows_shader)

        # 7. Adjustable sliding curtains on iron rod with brass finials (cleanly in front of sill)
        rod_c = color.rgb32(52, 46, 44)
        brass_c = color.rgb32(224, 184, 72)
        Entity(parent=self.root, model="cube", position=(0.0, 0.70, 0.265), scale=(2.22, 0.048, 0.048), color=rod_c, shader=lit_with_shadows_shader)
        Entity(parent=self.root, model="cube", position=(-1.13, 0.70, 0.265), scale=(0.075, 0.075, 0.075), color=brass_c, shader=lit_with_shadows_shader)
        Entity(parent=self.root, model="cube", position=(1.13, 0.70, 0.265), scale=(0.075, 0.075, 0.075), color=brass_c, shader=lit_with_shadows_shader)

        cr, cg, cb = win.curtain_rgb
        cloth_c = color.rgb32(max(24, int(cr * 0.84)), max(24, int(cg * 0.84)), max(24, int(cb * 0.84)))
        trim_c = color.rgb32(min(255, int(cr * 1.12)), min(255, int(cg * 1.12)), min(255, int(cb * 1.12)))

        self.curtain_l = Entity(
            parent=self.root,
            model="cube",
            position=(-0.86, 0.01, 0.275),
            scale=(0.26, 1.38, 0.055),
            color=cloth_c,
            shader=lit_with_shadows_shader,
        )
        self.curtain_r = Entity(
            parent=self.root,
            model="cube",
            position=(0.86, 0.01, 0.275),
            scale=(0.26, 1.38, 0.055),
            color=cloth_c,
            shader=lit_with_shadows_shader,
        )
        self.trim_l = Entity(
            parent=self.root,
            model="cube",
            position=(-0.74, 0.01, 0.288),
            scale=(0.035, 1.38, 0.04),
            color=trim_c,
            shader=lit_with_shadows_shader,
        )
        self.trim_r = Entity(
            parent=self.root,
            model="cube",
            position=(0.74, 0.01, 0.288),
            scale=(0.035, 1.38, 0.04),
            color=trim_c,
            shader=lit_with_shadows_shader,
        )
        self._last_curtain_p: float = -1.0

    def update(self, time_s: float, time_of_day: float) -> None:
        """Animate sliding curtains, time-of-day sky colors, drifting clouds, and outside life."""
        # 1. Slide curtains smoothly between 0.0 (closed) and 1.0 (parted open to sides)
        p = self.win.curtain_progress
        if abs(p - self._last_curtain_p) > 1e-4:
            self._last_curtain_p = p
            panel_w = 0.98 - 0.72 * p  # 0.98 closed (meets seamlessly at x=0) -> 0.26 open
            lx = -0.98 + panel_w * 0.5
            rx = 0.98 - panel_w * 0.5
            self.curtain_l.scale_x = panel_w
            self.curtain_l.x = lx
            self.curtain_r.scale_x = panel_w
            self.curtain_r.x = rx
            self.trim_l.x = lx + panel_w * 0.5 - 0.018
            self.trim_r.x = rx - panel_w * 0.5 + 0.018

        # Skip diorama animation if curtains are completely drawn shut
        if p <= 0.02:
            return

        # 2. Live Emerald Valley sky & landscape tinting from time_of_day
        sky = sample_sky_state(time_of_day, w_mesa=0.0, w_valley=1.0)
        self.sky_top.color = color.rgb32(int(sky.zenith[0]), int(sky.zenith[1]), int(sky.zenith[2]))
        self.sky_horizon.color = color.rgb32(int(sky.horizon[0]), int(sky.horizon[1]), int(sky.horizon[2]))

        # Landscape darkens naturally at night while staying legible
        day_mul = max(0.32, 1.0 - 0.64 * sky.night_amount)
        for ent, (br, bg, bb) in self._landscape_parts:
            ent.color = color.rgb32(
                max(14, int(br * day_mul)),
                max(16, int(bg * day_mul)),
                max(24, int(bb * (day_mul + 0.10 * sky.night_amount))),
            )

        # 3. Sun / Moon disc arcing across the window pane
        h = time_of_day % 24.0
        is_night = sky.night_amount > 0.55
        if not is_night:
            arc_t = max(0.0, min(1.0, (h - 6.0) / 12.5))
            self.celestial.color = color.rgb32(255, int(238 - 42 * sky.night_amount), int(168 - 62 * sky.night_amount))
        else:
            night_h = (h - 19.0) % 24.0
            arc_t = max(0.0, min(1.0, night_h / 10.5))
            self.celestial.color = color.rgb32(228, 236, 252)
        self.celestial.x = -0.62 + 1.24 * arc_t
        self.celestial.y = 0.06 + 0.36 * math.sin(arc_t * math.pi)

        # Twinkling stars at dusk / night
        show_stars = sky.star_alpha > 0.10
        for st, sph in self.stars:
            st.enabled = show_stars
            if show_stars:
                tw = 0.65 + 0.35 * math.sin(time_s * 3.4 + sph)
                v = max(40, min(255, int(250 * sky.star_alpha * tw)))
                st.color = color.rgb32(v, v, min(255, v + 12))

        # 4. Gently drifting clouds
        cloud_mul = max(0.30, 1.0 - 0.62 * sky.night_amount)
        c_col = color.rgb32(
            min(255, int(248 * cloud_mul + sky.horizon[0] * 0.14)),
            min(255, int(248 * cloud_mul + sky.horizon[1] * 0.10)),
            min(255, int(252 * cloud_mul + sky.horizon[2] * 0.10)),
        )
        for cl, spd, off, cy in self.clouds:
            cx = ((time_s * spd + off) % 1.48) - 0.74
            cl.x = cx
            cl.y = cy + math.sin(time_s * 0.6 + off) * 0.012
            for child in cl.children:
                child.color = c_col

        # 5. Simulated outside life: room-specific animated landmarks + birds/fireflies + subject
        for kind, ent, bx, by, fph in self._emissive_fx:
            if kind == "waterfall":
                fall_t = (time_s * 0.85 + fph) % 1.0
                ent.y = 0.05 - fall_t * 0.44
            elif kind == "campfire":
                fl = 0.86 + 0.24 * math.sin(time_s * 9.5 + fph)
                ent.scale_y = 0.085 * fl
                ent.color = color.rgb32(255, min(255, int(156 * fl + 24)), 44)
            elif kind == "smoke":
                st = (time_s * 0.35 + fph) % 1.0
                ent.y = -0.26 + st * 0.34
                ent.x = bx + math.sin(time_s * 1.8 + st * 4.0) * 0.035
                ent.scale_x = 0.055 + st * 0.045
            elif kind == "ripple":
                rt = 0.75 + 0.35 * math.sin(time_s * 3.4 + fph)
                ent.scale_x = 0.08 * rt
            elif kind == "beacon":
                ent.enabled = sky.night_amount > 0.32
                if ent.enabled:
                    pulse = 0.78 + 0.22 * math.sin(time_s * 4.2)
                    ent.color = color.rgb32(255, int(214 * pulse), int(96 * pulse))

        self.bird.enabled = not is_night
        if not is_night:
            bx = ((time_s * 0.22 + self._phase) % 1.56) - 0.78
            self.bird.x = bx
            self.bird.y = 0.14 + math.sin(time_s * 2.8 + self._phase) * 0.05
            self.bird.rotation_z = math.sin(time_s * 9.0 + self._phase) * 14.0

        for ff, fph in self.fireflies:
            ff.enabled = is_night
            if is_night:
                ff.x = math.sin(time_s * 0.75 + fph) * 0.58
                ff.y = -0.22 + math.cos(time_s * 1.4 + fph) * 0.09

        # Room-specific wandering subject (bear, butterfly, or explorer with natural pauses)
        if self._walker_kind == "butterfly":
            self.walker.enabled = not is_night
            if not is_night:
                self.walker.x = math.sin(time_s * 0.65 + self._phase) * 0.52
                self.walker.y = -0.18 + math.sin(time_s * 2.4 + self._phase) * 0.07
        elif self._walker_kind == "bear":
            self.walker.x = math.sin(time_s * 0.14 + self._phase) * 0.44
            self.walker.y = -0.35 + abs(math.sin(time_s * 2.2 + self._phase)) * 0.012
        else:
            wx = math.sin(time_s * 0.22 + self._phase) * 0.58
            self.walker.x = wx
            self.walker.y = -0.34 + abs(math.sin(time_s * 3.6 + self._phase)) * 0.018


class TavernScene:
    """Builds and renders the spacious two-story interior of The Pinecrest Inn."""

    def __init__(self, data: TavernWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self.ui_root = Entity(parent=camera.ui, enabled=False)

        self._door_pivots: list[tuple[TavernDoor, Entity]] = []
        self._window_visuals: list[TavernWindowVisual] = []
        self._hearth_flames: list[tuple[Entity, float]] = []
        self._npc_visuals: list[TavernNPCVisual] = []
        self._synced_occupancy_version: int = -1

        lit_b = Entity(parent=self.root)
        unlit_b = Entity(parent=self.root)
        self._build_architecture(lit_b, unlit_b)
        _batch_bucket(lit_b, emissive=False)
        _batch_bucket(unlit_b, emissive=True)

        self._build_dynamic_doors()
        self._build_dynamic_windows()
        self._build_hearth_fire()
        self._sync_npc_visuals()

    def _sync_npc_visuals(self) -> None:
        """Rebuild 3D NPC visuals whenever room occupancy changes (e.g. No Vacancy triggers or clears)."""
        if self._synced_occupancy_version == self.data.occupancy_version:
            return
        for nv in self._npc_visuals:
            nv.destroy_all()
        self._npc_visuals.clear()
        for npc in self.data.npcs:
            self._npc_visuals.append(TavernNPCVisual(npc, self.root, self.ui_root))
        self._synced_occupancy_version = self.data.occupancy_version

    def _box(
        self,
        parent: Entity,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
    ) -> Entity:
        return Entity(
            parent=parent,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    def _build_architecture(self, lit_b: Entity, unlit_b: Entity) -> None:
        hx, hz = TAVERN_HALF_X, TAVERN_HALF_Z
        y1, y2, cy = FLOOR1_Y, FLOOR2_Y, CEIL_Y

        wood_floor = (108, 72, 46)
        wood_plank_alt = (98, 64, 40)
        timber_dark = (68, 44, 28)
        timber_mid = (118, 78, 48)
        timber_warm = (146, 98, 58)
        plaster_warm = (218, 202, 174)
        stone_dark = (76, 78, 86)
        stone_mid = (102, 106, 114)
        rug_red = (148, 46, 44)
        rug_gold = (196, 152, 68)
        iron_col = (44, 46, 52)
        candle_glow = (255, 212, 102)
        win_glow = (255, 206, 112)

        # =====================================================================
        # 1. GROUND FLOOR SLAB, PLANKING & RUGS
        # =====================================================================
        self._box(lit_b, (0.0, y1 - 0.25, 0.0), (hx * 2.0 + 1.2, 0.50, hz * 2.0 + 1.2), timber_dark)
        # Subtle wood floor plank stripes
        for ix in range(-5, 6):
            pcol = wood_floor if ix % 2 == 0 else wood_plank_alt
            self._box(lit_b, (ix * 2.15, y1 + 0.01, 0.0), (2.08, 0.03, hz * 2.0 - 0.2), pcol)

        # Entry runner rug from South front door + Hearth rug in front of fireplace
        self._box(lit_b, (0.0, y1 + 0.035, -6.2), (2.4, 0.025, 5.2), rug_red)
        self._box(lit_b, (0.0, y1 + 0.042, -6.2), (1.85, 0.02, 4.6), rug_gold)
        self._box(lit_b, (0.0, y1 + 0.035, 6.2), (4.8, 0.025, 2.6), rug_red)
        self._box(lit_b, (0.0, y1 + 0.042, 6.2), (4.1, 0.02, 2.0), (168, 72, 54))

        # =====================================================================
        # 2. OUTER PERIMETER WALLS (FULL 2-STORY HEIGHT) + BEAMS + WINDOWS
        # =====================================================================
        wall_h = cy + 0.4
        # North, East, West solid walls
        self._box(lit_b, (0.0, wall_h * 0.5, hz + 0.3), (hx * 2.0 + 1.2, wall_h, 0.6), plaster_warm)
        self._box(lit_b, (hx + 0.3, wall_h * 0.5, 0.0), (0.6, wall_h, hz * 2.0 + 1.2), plaster_warm)
        self._box(lit_b, (-hx - 0.3, wall_h * 0.5, 0.0), (0.6, wall_h, hz * 2.0 + 1.2), plaster_warm)
        # South wall
        self._box(lit_b, (0.0, wall_h * 0.5, -hz - 0.3), (hx * 2.0 + 1.2, wall_h, 0.6), plaster_warm)

        # Ground-floor dark timber wainscoting along perimeter
        self._box(lit_b, (0.0, 0.65, hz - 0.02), (hx * 2.0, 1.3, 0.14), timber_dark)
        self._box(lit_b, (0.0, 0.65, -hz + 0.02), (hx * 2.0, 1.3, 0.14), timber_dark)
        self._box(lit_b, (hx - 0.02, 0.65, 0.0), (0.14, 1.3, hz * 2.0), timber_dark)
        self._box(lit_b, (-hx + 0.02, 0.65, 0.0), (0.14, 1.3, hz * 2.0), timber_dark)

        # Heavy Front Exit Door on South Wall (z = -hz)
        self._box(lit_b, (0.0, 1.55, -hz + 0.08), (2.4, 3.1, 0.24), timber_dark)
        self._box(lit_b, (0.0, 1.48, -hz + 0.16), (1.92, 2.86, 0.16), (94, 58, 34))
        self._box(lit_b, (0.62, 1.35, -hz + 0.26), (0.14, 0.18, 0.10), (222, 182, 74))
        # Warm glowing lantern above exit door
        self._box(unlit_b, (0.0, 3.25, -hz + 0.35), (0.52, 0.32, 0.22), win_glow, emissive=True)

        # Ground-floor warm interior windows on South & West walls
        for wx in (-6.5, 6.5):
            self._box(lit_b, (wx, 2.25, -hz + 0.06), (2.2, 1.35, 0.14), timber_dark)
            self._box(unlit_b, (wx, 2.25, -hz + 0.12), (1.85, 1.05, 0.08), win_glow, emissive=True)

        # Exposed timber vertical pilasters along walls
        for px in (-11.8, -6.0, 0.0, 6.0, 11.8):
            self._box(lit_b, (px, wall_h * 0.5, hz - 0.08), (0.34, wall_h, 0.30), timber_dark)
            self._box(lit_b, (px, wall_h * 0.5, -hz + 0.08), (0.34, wall_h, 0.30), timber_dark)

        # Ceiling slab & timber roof beams at y = CEIL_Y
        self._box(lit_b, (0.0, cy + 0.25, 0.0), (hx * 2.0 + 1.2, 0.50, hz * 2.0 + 1.2), timber_dark)
        for bx in (-9.0, -4.5, 0.0, 4.5, 9.0):
            self._box(lit_b, (bx, cy - 0.18, 0.0), (0.34, 0.36, hz * 2.0), timber_mid)

        # =====================================================================
        # 3. GROUND FLOOR: BAR COUNTER, HEARTH, TABLES, CHANDELIERS
        # =====================================================================
        # Tavern Bar Counter (East side, x = 7.3, z in [-4.8, 4.8])
        self._box(lit_b, (7.30, 0.56, 0.0), (0.95, 1.12, 9.4), timber_mid)
        self._box(lit_b, (7.30, 1.15, 0.0), (1.22, 0.12, 9.7), timber_dark)
        # Bar north/south return counters
        self._box(lit_b, (9.6, 0.56, -4.55), (4.4, 1.12, 0.85), timber_mid)
        self._box(lit_b, (9.6, 1.15, -4.55), (4.5, 0.12, 1.08), timber_dark)
        self._box(lit_b, (9.6, 0.56, 4.55), (4.4, 1.12, 0.85), timber_mid)
        self._box(lit_b, (9.6, 1.15, 4.55), (4.5, 0.12, 1.08), timber_dark)
        # Barstools in front of counter
        for sz in (-3.2, -1.6, 0.0, 1.6, 3.2):
            self._box(lit_b, (6.25, 0.36, sz), (0.14, 0.72, 0.14), timber_dark)
            self._box(lit_b, (6.25, 0.74, sz), (0.48, 0.10, 0.48), timber_warm)
        # Mugs/tankards on bar top
        for mz in (-2.8, -0.9, 1.2, 2.7):
            self._box(lit_b, (7.18, 1.32, mz), (0.16, 0.22, 0.16), (178, 146, 86))
        # Back-bar shelves, ale kegs & glowing bottles along East wall (x = 11.3)
        self._box(lit_b, (11.35, 1.45, 0.0), (0.95, 2.9, 7.6), timber_dark)
        for kz in (-2.4, -0.8, 0.8, 2.4):
            self._box(lit_b, (11.15, 0.62, kz), (0.68, 0.86, 0.68), timber_warm)
            self._box(lit_b, (11.15, 0.44, kz), (0.72, 0.07, 0.72), iron_col)
            self._box(lit_b, (11.15, 0.82, kz), (0.72, 0.07, 0.72), iron_col)
            # Bottles on upper shelf
            self._box(lit_b, (11.12, 1.78, kz - 0.22), (0.16, 0.34, 0.16), (72, 148, 92))
            self._box(lit_b, (11.12, 1.76, kz + 0.20), (0.16, 0.30, 0.16), (192, 124, 54))
        self._box(unlit_b, (10.95, 2.65, -2.0), (0.18, 0.24, 0.18), candle_glow, emissive=True)
        self._box(unlit_b, (10.95, 2.65, 2.0), (0.18, 0.24, 0.18), candle_glow, emissive=True)

        # Roaring Stone Hearth / Fireplace (North wall center, z = +8.8)
        self._box(lit_b, (0.0, 2.1, 8.95), (4.8, 4.2, 1.1), stone_mid)
        self._box(lit_b, (0.0, 0.95, 8.46), (2.5, 1.85, 0.20), (26, 20, 18))  # dark firebox recess
        self._box(lit_b, (0.0, 2.05, 8.22), (5.1, 0.24, 1.55), timber_dark)   # heavy oak mantle
        self._box(lit_b, (0.0, 0.16, 8.05), (5.2, 0.32, 1.65), stone_dark)    # stone hearth apron
        # Firewood logs inside firebox (proud of backing so flames roar clearly)
        self._box(lit_b, (-0.38, 0.34, 8.18), (0.95, 0.22, 0.24), timber_dark, rot=(0, 18, 0))
        self._box(lit_b, (0.38, 0.34, 8.18), (0.95, 0.22, 0.24), timber_mid, rot=(0, -22, 0))
        # Mantle candles
        for cx_m in (-1.6, 1.6):
            self._box(lit_b, (cx_m, 2.30, 8.05), (0.12, 0.26, 0.12), (242, 232, 206))
            self._box(unlit_b, (cx_m, 2.48, 8.05), (0.10, 0.14, 0.10), candle_glow, emissive=True)

        # Physical Wooden Tavern Notice Board mounted on North wall just East of hearth (x = 4.6, z = 9.36)
        nb_x, nb_y, nb_z = 4.6, 1.85, hz - 0.10
        self._box(lit_b, (nb_x, nb_y, nb_z), (2.20, 1.38, 0.12), timber_dark)
        self._box(lit_b, (nb_x, nb_y, nb_z - 0.05), (1.96, 1.14, 0.06), (138, 96, 58))
        # 3 pinned parchment flyers with red wax seals
        for fx_off, fy_off, f_rot in ((-0.58, 0.06, -4), (0.0, -0.04, 3), (0.58, 0.04, -2)):
            self._box(lit_b, (nb_x + fx_off, nb_y + fy_off, nb_z - 0.09), (0.48, 0.62, 0.03), (242, 228, 194), rot=(0, 0, f_rot))
            self._box(lit_b, (nb_x + fx_off, nb_y + fy_off + 0.24, nb_z - 0.11), (0.09, 0.09, 0.04), (198, 48, 44))
        self._box(unlit_b, (nb_x, nb_y + 0.80, nb_z - 0.14), (0.28, 0.14, 0.14), candle_glow, emissive=True)

        # Communal Dining Tables & Benches
        for tx, tz, hw, hd in self.data.tables:
            # Tabletop + 4 legs
            self._box(lit_b, (tx, 0.84, tz), (hw * 2.0, 0.12, hd * 2.0), timber_warm)
            for lx in (-hw + 0.2, hw - 0.2):
                for lz in (-hd + 0.2, hd - 0.2):
                    self._box(lit_b, (tx + lx, 0.40, tz + lz), (0.14, 0.80, 0.14), timber_dark)
            # Two benches (North & South of table)
            for bside in (-hd - 0.38, hd + 0.38):
                self._box(lit_b, (tx, 0.44, tz + bside), (hw * 1.85, 0.09, 0.36), timber_mid)
                self._box(lit_b, (tx - hw * 0.7, 0.22, tz + bside), (0.12, 0.44, 0.30), timber_dark)
                self._box(lit_b, (tx + hw * 0.7, 0.22, tz + bside), (0.12, 0.44, 0.30), timber_dark)
            # Tableware: keep the Dice Table (-3.6, 1.8) center clear for the green-felt dice tray!
            if abs(tx - (-3.6)) < 0.2 and abs(tz - 1.8) < 0.2:
                self._box(lit_b, (tx - 1.08, 0.99, tz - 0.50), (0.16, 0.20, 0.16), (176, 148, 92))
                self._box(lit_b, (tx + 1.08, 0.99, tz + 0.46), (0.16, 0.20, 0.16), (168, 172, 180))
                self._box(lit_b, (tx + 1.08, 1.02, tz - 0.52), (0.10, 0.22, 0.10), (242, 232, 206))
                self._box(unlit_b, (tx + 1.08, 1.18, tz - 0.52), (0.11, 0.14, 0.11), candle_glow, emissive=True)
            else:
                self._box(lit_b, (tx - 0.55, 0.99, tz + 0.18), (0.16, 0.20, 0.16), (176, 148, 92))
                self._box(lit_b, (tx + 0.62, 0.99, tz - 0.22), (0.16, 0.20, 0.16), (168, 172, 180))
                self._box(lit_b, (tx + 0.08, 0.93, tz + 0.05), (0.44, 0.06, 0.34), (214, 178, 112))
                self._box(lit_b, (tx - 0.05, 1.02, tz - 0.05), (0.10, 0.22, 0.10), (242, 232, 206))
                self._box(unlit_b, (tx - 0.05, 1.18, tz - 0.05), (0.11, 0.14, 0.11), candle_glow, emissive=True)

        # Hanging Wrought-Iron Chandeliers on Ground Floor ceiling
        for chx, chz in ((-1.8, -1.8), (2.0, 0.4), (-1.5, 4.2)):
            self._box(lit_b, (chx, y2 - 0.62, chz), (0.08, 0.85, 0.08), iron_col)
            self._box(lit_b, (chx, y2 - 1.02, chz), (1.55, 0.10, 0.14), iron_col)
            self._box(lit_b, (chx, y2 - 1.02, chz), (0.14, 0.10, 1.55), iron_col)
            for cx_o, cz_o in ((-0.70, 0.0), (0.70, 0.0), (0.0, -0.70), (0.0, 0.70)):
                self._box(unlit_b, (chx + cx_o, y2 - 0.86, chz + cz_o), (0.14, 0.20, 0.14), candle_glow, emissive=True)

        # =====================================================================
        # 4. STAIRCASE (West Wall: y = 0.0 at z = -2.2 -> y = 4.2 at z = +6.2)
        # =====================================================================
        n_steps = 14
        stair_cx = (STAIR_X_MIN + STAIR_X_MAX) * 0.5
        stair_w = (STAIR_X_MAX - STAIR_X_MIN)
        dz_step = (STAIR_Z_TOP - STAIR_Z_BOTTOM) / n_steps
        dy_step = (y2 - y1) / n_steps
        for s in range(n_steps):
            sy = y1 + (s + 0.5) * dy_step
            sz = STAIR_Z_BOTTOM + (s + 0.5) * dz_step
            # Solid step riser + warm wooden tread
            self._box(lit_b, (stair_cx, sy * 0.5, sz), (stair_w, sy, dz_step + 0.04), timber_dark)
            self._box(lit_b, (stair_cx, (s + 1) * dy_step - 0.04, sz), (stair_w + 0.08, 0.09, dz_step + 0.08), timber_warm)

        # Staircase east banister posts & sloped handrail
        for s in (0, 4, 8, 12, 14):
            py = y1 + s * dy_step
            pz = STAIR_Z_BOTTOM + s * dz_step
            self._box(lit_b, (STAIR_X_MAX + 0.04, py + 0.55, pz), (0.14, 1.10, 0.14), timber_dark)

        # =====================================================================
        # 5. SECOND FLOOR DECK, GUARDRAILS, HALLWAY CARPET & GUEST ROOMS
        # =====================================================================
        # Main East Deck (x in [-9.0, +12.0], full z in [-9.5, +9.5])
        east_w = (hx + 0.2) - STAIR_X_MAX
        east_cx = (STAIR_X_MAX + hx + 0.2) * 0.5
        self._box(lit_b, (east_cx, y2 - 0.14, 0.0), (east_w, 0.28, hz * 2.0), timber_mid)
        # NW Top Landing Deck (x in [-12.0, -9.0], z in [+6.2, +9.5])
        land_w = STAIR_X_MAX - (-hx)
        land_cx = (-hx + STAIR_X_MAX) * 0.5
        land_d = hz - STAIR_Z_TOP
        land_cz = (STAIR_Z_TOP + hz) * 0.5
        self._box(lit_b, (land_cx, y2 - 0.14, land_cz), (land_w, 0.28, land_d), timber_mid)

        # Floor 2 Stairwell East Guardrail (x = STAIR_X_MAX, z in [-2.0, +6.2])
        rail_len = STAIR_Z_TOP - (-2.0)
        rail_cz = (-2.0 + STAIR_Z_TOP) * 0.5
        self._box(lit_b, (STAIR_X_MAX + 0.06, y2 + 0.92, rail_cz), (0.14, 0.12, rail_len), timber_dark)
        for rz in (-2.0, 0.0, 2.0, 4.0, 6.2):
            self._box(lit_b, (STAIR_X_MAX + 0.06, y2 + 0.46, rz), (0.14, 0.92, 0.14), timber_dark)
        # South Overlook Guardrail (z = -2.0, x in [-9.0, -6.6])
        self._box(lit_b, (-7.8, y2 + 0.92, -2.0), (2.4, 0.12, 0.14), timber_dark)
        for rx_r in (-8.4, -7.2):
            self._box(lit_b, (rx_r, y2 + 0.46, -2.0), (0.12, 0.92, 0.12), timber_dark)

        # Central Upper Hallway Carpet Runner (z = 0.0, x in [-8.2, +11.0])
        self._box(lit_b, (1.4, y2 + 0.02, 0.0), (19.0, 0.03, 1.85), rug_red)
        self._box(lit_b, (1.4, y2 + 0.028, 0.0), (18.4, 0.02, 1.35), rug_gold)

        # Upper Hallway Ceiling Lanterns
        for hlx in (-7.8, -3.6, 2.6, 8.8):
            self._box(lit_b, (hlx, cy - 0.42, 0.0), (0.08, 0.55, 0.08), iron_col)
            self._box(unlit_b, (hlx, cy - 0.72, 0.0), (0.28, 0.28, 0.28), candle_glow, emissive=True)

        # Partition Walls between the 6 Guest Rooms (x = -6.6, -0.5, +5.7)
        rm_h = cy - y2
        rm_cy = y2 + rm_h * 0.5
        for wx in (-6.6, -0.5, 5.7):
            self._box(lit_b, (wx, rm_cy, 5.75), (0.22, rm_h, 7.5), plaster_warm)
            self._box(lit_b, (wx, rm_cy, -5.75), (0.22, rm_h, 7.5), plaster_warm)

        # Corridor Front Walls + Door Frames + Individual Room Furnishings (Bed, Chest, Nightstand, Rug, Window)
        door_h = 2.65
        for rm in self.data.rooms:
            wz = rm.door_z
            dl = rm.door_x - 0.90
            dr = rm.door_x + 0.90
            # Left & right wall segments flanking the 1.8u doorway
            if dl > rm.min_x + 0.05:
                seg_w = dl - rm.min_x
                self._box(lit_b, ((rm.min_x + dl) * 0.5, rm_cy, wz), (seg_w, rm_h, 0.22), plaster_warm)
            if rm.max_x > dr + 0.05:
                seg_w = rm.max_x - dr
                self._box(lit_b, ((dr + rm.max_x) * 0.5, rm_cy, wz), (seg_w, rm_h, 0.22), plaster_warm)
            # Header wall above doorway
            hdr_h = max(0.4, rm_h - door_h)
            self._box(lit_b, (rm.door_x, y2 + door_h + hdr_h * 0.5, wz), (1.84, hdr_h, 0.22), plaster_warm)
            # Timber doorframe jambs + lintel + brass room plaque
            self._box(lit_b, (dl, y2 + door_h * 0.5, wz), (0.14, door_h, 0.28), timber_dark)
            self._box(lit_b, (dr, y2 + door_h * 0.5, wz), (0.14, door_h, 0.28), timber_dark)
            self._box(lit_b, (rm.door_x, y2 + door_h + 0.07, wz), (2.02, 0.16, 0.30), timber_dark)
            plaque_z = wz - 0.16 if rm.door_facing == "S" else wz + 0.16
            self._box(lit_b, (rm.door_x, y2 + door_h + 0.28, plaque_z), (0.58, 0.24, 0.06), (212, 174, 72))

            # --- Room Furniture: Bed ---
            bx, bz = rm.bed_pos
            head_z = bz + 1.05 if rm.door_facing == "S" else bz - 1.05
            foot_z = bz - 1.05 if rm.door_facing == "S" else bz + 1.05
            pillow_z = bz + 0.72 if rm.door_facing == "S" else bz - 0.72
            # Wooden frame, headboard, footboard
            self._box(lit_b, (bx, y2 + 0.24, bz), (1.58, 0.32, 2.25), timber_dark)
            self._box(lit_b, (bx, y2 + 0.72, head_z), (1.64, 1.15, 0.14), timber_mid)
            self._box(lit_b, (bx, y2 + 0.44, foot_z), (1.62, 0.62, 0.12), timber_mid)
            # Mattress, colorful quilt & fluffy pillow
            self._box(lit_b, (bx, y2 + 0.46, bz), (1.44, 0.22, 2.04), (238, 232, 218))
            quilt_z = bz - 0.20 if rm.door_facing == "S" else bz + 0.20
            self._box(lit_b, (bx, y2 + 0.54, quilt_z), (1.48, 0.16, 1.50), rm.quilt_rgb)
            self._box(lit_b, (bx, y2 + 0.62, pillow_z), (1.02, 0.18, 0.44), (248, 244, 236))

            # --- Room Furniture: Traveler's Wooden Chest ---
            cx_c, cz_c = rm.chest_pos
            self._box(lit_b, (cx_c, y2 + 0.34, cz_c), (1.06, 0.66, 0.70), timber_warm)
            self._box(lit_b, (cx_c, y2 + 0.70, cz_c), (1.10, 0.14, 0.74), timber_mid)
            # Iron chest bands & brass clasp
            self._box(lit_b, (cx_c - 0.36, y2 + 0.38, cz_c), (0.09, 0.74, 0.76), iron_col)
            self._box(lit_b, (cx_c + 0.36, y2 + 0.38, cz_c), (0.09, 0.74, 0.76), iron_col)
            clasp_z = cz_c - 0.38 if rm.door_facing == "S" else cz_c + 0.38
            self._box(lit_b, (cx_c, y2 + 0.58, clasp_z), (0.16, 0.18, 0.06), (226, 186, 74))

            # --- Room Furniture: Bedside Nightstand + Candle ---
            nx_t, nz_t = rm.nightstand_pos
            self._box(lit_b, (nx_t, y2 + 0.34, nz_t), (0.66, 0.68, 0.66), timber_mid)
            self._box(lit_b, (nx_t, y2 + 0.70, nz_t), (0.72, 0.08, 0.72), timber_dark)
            self._box(lit_b, (nx_t, y2 + 0.84, nz_t), (0.10, 0.22, 0.10), (242, 232, 206))
            self._box(unlit_b, (nx_t, y2 + 1.00, nz_t), (0.11, 0.14, 0.11), candle_glow, emissive=True)

            # --- Room Rug (Exterior Window + Adjustable Curtains built dynamically in _build_dynamic_windows) ---
            rcx = (rm.min_x + rm.max_x) * 0.5
            rcz = (rm.min_z + rm.max_z) * 0.5
            self._box(lit_b, (rcx, y2 + 0.02, rcz), (2.4, 0.025, 2.2), rm.quilt_rgb)

        # =====================================================================
        # 6. FRAMED WALL PAINTINGS (UPSTAIRS CORRIDOR & DOWNSTAIRS HALL)
        # =====================================================================
        # Upstairs hallway walls between rooms + East end focal gallery piece
        self._add_framed_painting(lit_b, (-0.50, y2 + 1.92, 1.87), "S", "mesa_sunset", width=1.74, height=1.18)
        self._add_framed_painting(lit_b, (5.70, y2 + 1.92, 1.87), "S", "alpine_peaks", width=1.74, height=1.18)
        self._add_framed_painting(lit_b, (-0.50, y2 + 1.92, -1.87), "N", "coral_schooner", width=1.74, height=1.18)
        self._add_framed_painting(lit_b, (5.70, y2 + 1.92, -1.87), "N", "dark_forest_keep", width=1.74, height=1.18)
        self._add_framed_painting(lit_b, (hx - 0.06, y2 + 1.96, 0.0), "W", "sun_tomb", width=1.96, height=1.32)

        # Downstairs tavern walls (clear of hearth, notice board, windows & stairwell)
        self._add_framed_painting(lit_b, (-4.60, y1 + 2.12, hz - 0.06), "S", "lantern_fen", width=1.88, height=1.24)
        self._add_framed_painting(lit_b, (-3.30, y1 + 2.15, -hz + 0.06), "N", "prairie_bloom", width=1.64, height=1.12)
        self._add_framed_painting(lit_b, (3.30, y1 + 2.15, -hz + 0.06), "N", "tavern_still_life", width=1.64, height=1.12)
        self._add_framed_painting(lit_b, (-hx + 0.06, y1 + 2.15, -5.60), "E", "crownwatch_spire", width=1.80, height=1.18)

    def _add_framed_painting(
        self,
        lit_b: Entity,
        pos: tuple[float, float, float],
        facing: str,
        theme: str,
        width: float = 1.70,
        height: float = 1.16,
    ) -> None:
        """Build a stationary framed blocky painting batched directly into lit_b (0 extra draw calls)."""
        px, py, pz = pos
        # Local basis: u_vec = right along painting face, n_vec = outward normal from wall
        if facing == "S":
            ux, uz, nx, nz = 1.0, 0.0, 0.0, -1.0
        elif facing == "N":
            ux, uz, nx, nz = -1.0, 0.0, 0.0, 1.0
        elif facing == "W":
            ux, uz, nx, nz = 0.0, 1.0, -1.0, 0.0
        else:  # "E"
            ux, uz, nx, nz = 0.0, -1.0, 1.0, 0.0

        def _pbox(u: float, v: float, d: float, su: float, sv: float, sd: float, rgb: tuple[int, int, int]) -> None:
            wx = px + u * ux + d * nx
            wy = py + v
            wz = pz + u * uz + d * nz
            sx = su if abs(ux) > 0.5 else sd
            sz = su if abs(uz) > 0.5 else sd
            self._box(lit_b, (wx, wy, wz), (sx, sv, sz), rgb)

        frame_wood = (74, 46, 26)
        frame_gold = (196, 156, 68)
        border = 0.095
        inner_w = width - border * 2.0
        inner_h = height - border * 2.0

        # Outer timber frame rails + inner gilded matting
        _pbox(0.0, height * 0.5 - border * 0.5, 0.045, width, border, 0.09, frame_wood)
        _pbox(0.0, -height * 0.5 + border * 0.5, 0.045, width, border, 0.09, frame_wood)
        _pbox(-width * 0.5 + border * 0.5, 0.0, 0.045, border, height, 0.09, frame_wood)
        _pbox(width * 0.5 - border * 0.5, 0.0, 0.045, border, height, 0.09, frame_wood)
        _pbox(0.0, 0.0, 0.022, inner_w + 0.05, inner_h + 0.05, 0.03, frame_gold)

        # Normalized canvas helper: nu in [-0.5, 0.5], nv in [-0.5, 0.5]
        def _art(nu: float, nv: float, sw: float, sh: float, layer: int, rgb: tuple[int, int, int]) -> None:
            _pbox(nu * inner_w, nv * inner_h, 0.040 + layer * 0.008, sw * inner_w, sh * inner_h, 0.012, rgb)

        if theme == "mesa_sunset":
            # Warm desert sunset over twin red-rock mesas & saguaro silhouette
            _art(0.0, 0.22, 1.0, 0.56, 0, (238, 134, 72))
            _art(0.0, 0.36, 1.0, 0.28, 1, (192, 86, 78))
            _art(0.0, -0.26, 1.0, 0.48, 0, (196, 118, 66))
            _art(0.24, 0.16, 0.18, 0.24, 2, (255, 224, 118))
            _art(-0.26, -0.02, 0.36, 0.34, 2, (162, 68, 44))
            _art(-0.26, 0.13, 0.26, 0.10, 3, (186, 82, 52))
            _art(0.20, -0.06, 0.34, 0.24, 2, (144, 58, 38))
            _art(-0.04, -0.24, 0.06, 0.26, 3, (56, 108, 52))
            _art(0.02, -0.22, 0.08, 0.06, 3, (56, 108, 52))
        elif theme == "alpine_peaks":
            # Crisp snow-capped mountain range over cerulean alpine tarn & pines
            _art(0.0, 0.20, 1.0, 0.60, 0, (112, 168, 224))
            _art(0.0, -0.28, 1.0, 0.44, 0, (62, 118, 168))
            _art(-0.22, 0.06, 0.42, 0.48, 1, (106, 122, 148))
            _art(-0.22, 0.22, 0.22, 0.16, 2, (242, 246, 252))
            _art(0.20, 0.02, 0.46, 0.42, 1, (92, 110, 138))
            _art(0.20, 0.16, 0.24, 0.14, 2, (238, 244, 250))
            _art(0.0, -0.14, 1.0, 0.14, 2, (56, 114, 62))
            for tx in (-0.36, -0.18, 0.04, 0.34):
                _art(tx, -0.10, 0.07, 0.18, 3, (34, 78, 44))
        elif theme == "coral_schooner":
            # White-sailed brigantine gliding over turquoise reef waters
            _art(0.0, 0.22, 1.0, 0.56, 0, (132, 198, 236))
            _art(0.0, -0.24, 1.0, 0.52, 0, (38, 148, 174))
            _art(0.0, -0.36, 1.0, 0.22, 1, (26, 112, 146))
            _art(-0.30, 0.30, 0.15, 0.18, 1, (254, 236, 152))
            _art(0.04, -0.06, 0.36, 0.12, 2, (118, 72, 42))
            _art(0.02, 0.12, 0.04, 0.34, 2, (84, 52, 32))
            _art(0.06, 0.15, 0.22, 0.24, 3, (248, 244, 232))
            _art(-0.08, 0.10, 0.12, 0.18, 3, (242, 238, 224))
            _art(0.02, 0.30, 0.10, 0.05, 3, (206, 56, 48))
        elif theme == "dark_forest_keep":
            # Moonlit midnight watchtower rising above deep spruce silhouettes
            _art(0.0, 0.0, 1.0, 1.0, 0, (32, 42, 68))
            _art(0.0, -0.26, 1.0, 0.48, 1, (24, 48, 36))
            _art(-0.26, 0.26, 0.15, 0.20, 1, (236, 240, 220))
            _art(0.14, 0.02, 0.20, 0.52, 2, (76, 80, 92))
            _art(0.14, 0.30, 0.26, 0.09, 3, (64, 68, 80))
            _art(0.14, 0.12, 0.06, 0.10, 3, (252, 198, 84))
            for tx in (-0.38, -0.22, -0.06, 0.36):
                _art(tx, -0.14, 0.12, 0.36, 3, (18, 38, 28))
        elif theme == "sun_tomb":
            # Grand amber sandstone temple pyramid with glowing cyan rune portal
            _art(0.0, 0.20, 1.0, 0.60, 0, (92, 62, 114))
            _art(0.0, 0.06, 1.0, 0.26, 1, (226, 134, 72))
            _art(0.0, -0.26, 1.0, 0.48, 0, (186, 132, 74))
            _art(0.0, -0.02, 0.56, 0.32, 2, (164, 116, 66))
            _art(0.0, 0.14, 0.36, 0.18, 2, (182, 132, 78))
            _art(0.0, 0.25, 0.18, 0.10, 2, (206, 156, 88))
            _art(0.0, -0.08, 0.12, 0.18, 3, (64, 214, 228))
            _art(-0.34, -0.08, 0.07, 0.32, 3, (148, 98, 56))
            _art(0.34, -0.08, 0.07, 0.32, 3, (148, 98, 56))
        elif theme == "lantern_fen":
            # Misty twilight bog with warm golden lantern posts & willow canopy
            _art(0.0, 0.18, 1.0, 0.64, 0, (66, 88, 102))
            _art(0.0, -0.26, 1.0, 0.48, 0, (44, 76, 68))
            _art(-0.28, 0.04, 0.28, 0.46, 1, (38, 66, 48))
            _art(0.28, 0.00, 0.24, 0.40, 1, (42, 72, 52))
            _art(0.0, -0.22, 0.36, 0.12, 2, (98, 72, 48))
            for lx in (-0.16, 0.16):
                _art(lx, -0.02, 0.04, 0.32, 2, (62, 44, 30))
                _art(lx, 0.14, 0.08, 0.11, 3, (255, 214, 96))
        elif theme == "prairie_bloom":
            # Sunlit golden meadow with crimson & violet wildflowers under puffy clouds
            _art(0.0, 0.22, 1.0, 0.56, 0, (124, 186, 234))
            _art(-0.22, 0.30, 0.24, 0.10, 1, (246, 248, 252))
            _art(0.24, 0.24, 0.28, 0.11, 1, (246, 248, 252))
            _art(0.0, -0.22, 1.0, 0.56, 0, (122, 168, 68))
            _art(0.0, -0.32, 1.0, 0.28, 1, (206, 174, 72))
            for fx, fy, fcol in (
                (-0.32, -0.24, (214, 66, 62)),
                (-0.10, -0.30, (176, 88, 206)),
                (0.14, -0.22, (238, 198, 56)),
                (0.32, -0.32, (214, 66, 62)),
            ):
                _art(fx, fy, 0.07, 0.09, 2, fcol)
        elif theme == "tavern_still_life":
            # Classic warm-lit still life: brass goblet, ruby apple, cheese wheel & lute
            _art(0.0, 0.0, 1.0, 1.0, 0, (56, 40, 32))
            _art(0.0, -0.32, 1.0, 0.36, 1, (112, 74, 44))
            _art(-0.22, -0.02, 0.16, 0.30, 2, (212, 172, 68))
            _art(-0.22, 0.12, 0.20, 0.12, 3, (232, 194, 88))
            _art(0.04, -0.14, 0.16, 0.18, 2, (198, 48, 44))
            _art(0.04, -0.03, 0.04, 0.06, 3, (74, 134, 58))
            _art(0.26, -0.12, 0.22, 0.18, 2, (236, 198, 92))
            _art(-0.06, 0.22, 0.38, 0.12, 2, (158, 98, 54))
        else:  # "crownwatch_spire"
            # Crownwatch medieval village rooftops with royal blue & crimson pennants
            _art(0.0, 0.22, 1.0, 0.56, 0, (118, 174, 222))
            _art(0.0, -0.26, 1.0, 0.48, 0, (78, 136, 72))
            _art(-0.24, -0.06, 0.28, 0.32, 1, (226, 212, 184))
            _art(-0.24, 0.14, 0.34, 0.14, 2, (62, 92, 154))
            _art(0.18, -0.02, 0.30, 0.38, 1, (222, 206, 176))
            _art(0.18, 0.20, 0.36, 0.16, 2, (164, 52, 48))
            _art(0.0, 0.04, 0.14, 0.46, 2, (148, 152, 162))
            _art(0.06, 0.26, 0.12, 0.06, 3, (56, 108, 204))
            _art(-0.24, -0.12, 0.08, 0.12, 3, (248, 208, 96))

    def _build_dynamic_doors(self) -> None:
        """Create hinged interactive 3D doors for all 6 upstairs guest rooms."""
        door_h = 2.58
        timber_panel = (112, 70, 42)
        timber_frame = (78, 48, 28)
        brass = (224, 184, 72)

        for door in self.data.doors:
            # Place hinge pivot on the left jamb (x - width/2) so door swings cleanly inward!
            hinge = Entity(
                parent=self.root,
                position=(door.x - door.width * 0.5 + 0.04, FLOOR2_Y, door.z),
            )
            w = door.width - 0.08
            # Main door slab offset +w/2 from hinge
            Entity(
                parent=hinge,
                model="cube",
                position=(w * 0.5, door_h * 0.5, 0.0),
                scale=(w, door_h, 0.12),
                color=color.rgb32(*timber_panel),
                shader=lit_with_shadows_shader,
            )
            # Decorative recessed cross-rails
            for ry in (0.45, 1.32, 2.20):
                Entity(
                    parent=hinge,
                    model="cube",
                    position=(w * 0.5, ry, 0.0),
                    scale=(w - 0.14, 0.14, 0.16),
                    color=color.rgb32(*timber_frame),
                    shader=lit_with_shadows_shader,
                )
            # Brass doorknob on both sides of the door
            Entity(
                parent=hinge,
                model="cube",
                position=(w - 0.24, 1.18, 0.0),
                scale=(0.12, 0.12, 0.26),
                color=color.rgb32(*brass),
                shader=lit_with_shadows_shader,
            )
            self._door_pivots.append((door, hinge))

    def _build_dynamic_windows(self) -> None:
        """Create simulated exterior scenic windows with adjustable sliding curtains for all 6 rooms."""
        for win in self.data.windows:
            self._window_visuals.append(TavernWindowVisual(win, self.root))

    def _build_hearth_fire(self) -> None:
        """Animated flickering flames inside the ground-floor North stone hearth."""
        flame_specs = (
            (0.0, 0.68, 8.16, 0.78, 1.05, 0.42, (255, 132, 34), 0.0),
            (-0.46, 0.56, 8.18, 0.48, 0.78, 0.34, (255, 168, 48), 1.4),
            (0.46, 0.54, 8.18, 0.46, 0.74, 0.34, (255, 152, 42), 2.7),
            (0.0, 0.60, 8.06, 0.42, 0.68, 0.28, (255, 224, 96), 4.1),
        )
        for fx, fy, fz, sx, sy, sz, rgb, phase in flame_specs:
            ent = Entity(
                parent=self.root,
                model="cube",
                position=(fx, fy, fz),
                scale=(sx, sy, sz),
                color=color.rgb32(*rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self._hearth_flames.append((ent, phase))

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.ui_root.enabled = active
        if not active:
            for nv in self._npc_visuals:
                nv.set_ui_enabled(False)

    def update(
        self,
        dt: float,
        time_s: float,
        sun_light,
        ambient_light,
        show_ui: bool,
        player_y: float,
        time_of_day: float = 14.0,
    ) -> None:
        """Apply warm cozy tavern lighting, animate hinged doors & hearth fire, and update NPC visuals."""
        # Cozy candlelit amber interior atmosphere
        scene.fog_density = 0.008
        scene.fog_color = color.rgb32(34, 24, 18)

        flicker = 1.0 + 0.05 * math.sin(time_s * 5.2) + 0.03 * math.sin(time_s * 11.7)
        sun_light.color = color.rgba32(
            min(255, int(238 * flicker)),
            min(255, int(196 * flicker)),
            min(255, int(146 * flicker)),
            255,
        )
        ambient_light.color = color.rgba32(128, 104, 84, 255)

        # Animate flickering hearth flames
        for ent, phase in self._hearth_flames:
            wobble = 1.0 + 0.16 * math.sin(time_s * 8.5 + phase) + 0.08 * math.cos(time_s * 14.3 + phase)
            ent.scale_y = max(0.35, ent.scale_y * 0.0 + (0.96 if phase == 0.0 else (0.62 if phase > 3.5 else 0.72)) * wobble)
            ent.rotation_y = math.sin(time_s * 4.2 + phase) * 14.0

        # Smoothly rotate hinged guest-room doors
        for door, hinge in self._door_pivots:
            # North-row doors (facing="S") swing inward toward +Z (-95 deg around Y);
            # South-row doors (facing="N") swing inward toward -Z (+95 deg around Y).
            max_ang = -95.0 if door.facing == "S" else 95.0
            hinge.rotation_y = door.open_progress * max_ang

        # Update articulated NPC rigs + screen-space nameplates & speech bubbles
        self._sync_npc_visuals()
        player_floor = 2 if player_y >= 2.2 else 1
        if player_floor == 2:
            for wv in self._window_visuals:
                wv.update(time_s, time_of_day)
        for nv in self._npc_visuals:
            nv.update(time_s, show_ui=show_ui, player_floor=player_floor)
