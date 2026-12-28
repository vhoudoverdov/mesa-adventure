"""Ursina 3D renderer for the two-story Alpine Tavern ('The Pinecrest Inn').

Batches all static timber/stone architecture, bar counter, hearth, dining tables,
staircase, beds, chests, and railings into 2 GPU draw calls (lit + unlit) for locked
60 FPS, while animating hinged guest-room doors, flickering hearth flames, and
articulated tavern NPCs with crisp screen-space nameplates and dialogue bubbles.
"""
from __future__ import annotations

import math
import textwrap

from panda3d.core import Point2, Point3
from ui.world_plate import PlateGroup, anchor_plate, make_plate, plate_layer  # noqa: F401
from ursina import Entity, Mesh, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.monsters.visuals import SaraVisual
from world.atmosphere import sample_sky_state
from world.bottle_props import add_bottle
from world.door_props import emit_planked_door
from world.window_props import emit_pinecrest_window
from world.candle_props import (
    FlameSpec,
    add_votive_candle_cluster,
    animate_candle_flames,
    spawn_candle_flames,
)
from world.painted_art import mount_art_frame
from assets.npcs.townsfolk import EYE_SCLERA_RGB, resolve_eye_rgb
from world.mesh_utils import batch_static_bucket, release_static_mesh_buffers
from world.tavern_carpet import BROWN as CARPET_BACKING, Weave, hall_weave, merged_cells, odd_cell_count, runner_weave
from world.tavern_data import (
    BAR_STOOL_X,
    BAR_STOOL_ZS,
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
from assets.monsters.visuals._common import _world_to_ui
from world.mesh_utils import lit_box


# Dining-table finish: dark walnut planks with a honey-gold frame that outlines them against the carpet
TABLE_PLANKS: tuple[tuple[int, int, int], tuple[int, int, int]] = ((52, 38, 36), (62, 46, 42))
TABLE_FRAME: tuple[int, int, int] = (196, 152, 68)


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    """Combine static geometry into 1 GPU draw call with NaN-safe flat face normals."""
    batch_static_bucket(bucket, emissive=emissive, name="tavern_batch")


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class TavernNPCVisual:
    """Articulated blocky 3D tavern character + crisp screen-space nameplate & speech bubble."""

    def __init__(self, npc: TavernNPC, world_root: Entity, ui_root: Entity) -> None:
        """Build a tavern patron's rig, nameplate and speech bubble."""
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

        # Rigid torso/head/hair/hat sub-parts batched into 1 draw call per NPC
        torso_b = Entity(parent=self.body_pivot)
        # Torso / tunic (gender-aware silhouette + hair)
        is_female = getattr(npc, "gender", "male") == "female"
        torso_w = 0.50 if is_female else 0.56
        part((0.0, 0.78, 0.0), (torso_w, 0.58, 0.34), npc.cloak_rgb, par=torso_b)
        if is_female:
            skirt_rgb = (max(0, npc.cloak_rgb[0] - 14), max(0, npc.cloak_rgb[1] - 14), max(0, npc.cloak_rgb[2] - 14))
            part((0.0, 0.48, 0.0), (0.58, 0.24, 0.40), skirt_rgb, par=torso_b)
        if npc.role == "innkeeper":
            # Cozy cream apron on front of torso
            part((0.0, 0.66, 0.19), (0.42, 0.58, 0.04), (238, 230, 212), par=torso_b)

        arm_rgb = (
            max(0, npc.cloak_rgb[0] - 18),
            max(0, npc.cloak_rgb[1] - 18),
            max(0, npc.cloak_rgb[2] - 18),
        )
        arm_x = 0.345 if is_female else 0.385
        arm_w = 0.13 if is_female else 0.15
        self.arm_l = Entity(parent=self.body_pivot, position=(-arm_x, 0.96, 0.0))
        part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_l)
        self.arm_r = Entity(parent=self.body_pivot, position=(arm_x, 0.96, 0.0))
        part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_r)

        # Scarf/collar + head + expressive eyes (white sclera, natural iris, subtle brows) + hair/hat
        part((0.0, 1.085, 0.0), (0.47, 0.14, 0.42), npc.scarf_rgb, par=torso_b)
        part((0.0, 1.32, 0.0), (0.38, 0.36, 0.38), npc.skin_rgb, par=torso_b)
        eye_rgb = resolve_eye_rgb(npc.npc_id, getattr(npc, "eye_rgb", None))
        brow_src = getattr(npc, "hair_rgb", (78, 54, 38))
        brow_rgb = tuple(max(10, int(c * 0.78)) for c in brow_src)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.092, 1.35, 0.197), (0.076, 0.058, 0.018), EYE_SCLERA_RGB, par=torso_b)
            part((sgn * 0.090, 1.35, 0.211), (0.044, 0.040, 0.014), eye_rgb, par=torso_b)
            part((sgn * 0.092, 1.402, 0.197), (0.082, 0.022, 0.018), brow_rgb, par=torso_b)
        if is_female:
            hair_rgb = getattr(npc, "hair_rgb", (128, 72, 46))
            part((0.0, 1.32, -0.165), (0.435, 0.44, 0.13), hair_rgb, par=torso_b)
            part((-0.205, 1.28, -0.02), (0.08, 0.38, 0.28), hair_rgb, par=torso_b)
            part((0.205, 1.28, -0.02), (0.08, 0.38, 0.28), hair_rgb, par=torso_b)
            part((0.0, 1.18, -0.23), (0.26, 0.24, 0.12), hair_rgb, par=torso_b)
            if npc.role != "innkeeper":
                part((0.0, 1.456, -0.005), (0.465, 0.064, 0.465), npc.scarf_rgb, par=torso_b)

        if npc.role == "innkeeper":
            # Warm hair cap instead of wide travel hat
            part((0.0, 1.52, -0.015), (0.455, 0.12, 0.455), npc.hat_rgb, par=torso_b)
        elif is_female:
            # Styled brimmed cap/hair crown showing off flowing hair
            part((0.0, 1.545, 0.0), (0.48, 0.10, 0.48), npc.hat_rgb, par=torso_b)
            part((0.0, 1.625, 0.0), (0.28, 0.12, 0.28), npc.scarf_rgb, par=torso_b)
        else:
            part((0.0, 1.53, 0.0), (0.60, 0.09, 0.60), npc.hat_rgb, par=torso_b)
            hat_top = (
                max(0, npc.hat_rgb[0] - 16),
                max(0, npc.hat_rgb[1] - 16),
                max(0, npc.hat_rgb[2] - 16),
            )
            part((0.0, 1.63, 0.0), (0.34, 0.16, 0.34), hat_top, par=torso_b)
        batch_static_bucket(torso_b, emissive=False, name="tavern_npc_body_batch")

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
        self.plate = make_plate()
        if hasattr(ui_root, "add_plate"):
            ui_root.add_plate(self.plate)
        self.name_text = plate_layer(
            Text(
                parent=self.plate,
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
        self.name_bg = plate_layer(
            Entity(
                parent=self.plate,
                model="quad",
                scale=(w_bg, 0.028),
                color=color.rgba32(28, 20, 14, 212),
                enabled=False,
            ),
            4,
        )

        self.bubble_bg = plate_layer(
            Entity(
                parent=self.plate,
                model="quad",
                scale=(0.28, 0.036),
                color=color.rgba32(252, 246, 234, 244),
                enabled=False,
            ),
            8,
        )
        self.bubble_text = plate_layer(
            Text(
                parent=self.plate,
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
        release_static_mesh_buffers(self.root)
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.plate)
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

        proj = anchor_plate(self.plate, Vec3(npc.x, npc.y + 2.04, npc.z))
        if proj is None:
            self.set_ui_enabled(False)
            return

        ux, uy = proj
        self.name_bg.position = (ux, uy, 0.0)
        self.name_text.position = (ux, uy, 0.0)
        self.name_bg.enabled = True
        self.name_text.enabled = True

        if False and npc.chat_text and time_s < npc.chat_until:  # bubbles removed; chat window only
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
        """Build one guest-room window and the live sky, stars and clouds seen through it."""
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
        self._stars_bucket = Entity(parent=self.root, enabled=False)
        for sx, sy in ((-0.62, 0.40), (-0.24, 0.44), (0.08, 0.34), (0.44, 0.42), (0.68, 0.28)):
            Entity(
                parent=self._stars_bucket,
                model="cube",
                position=(sx, sy, 0.080),
                scale=(0.032, 0.032, 0.02),
                color=color.rgb32(236, 244, 255),
                shader=unlit_shader,
                unlit=True,
            )
        batch_static_bucket(self._stars_bucket, emissive=True, name="tavern_win_stars_batch")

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
            batch_static_bucket(cl, emissive=True, name="tavern_win_cloud_batch")
            self.clouds.append((cl, spd, off + self._phase * 0.25, cy))

        # 4. Six distinct room-specific landscapes & landmarks (Rooms 101-106)
        self._landscape_bucket = Entity(parent=self.root)
        self._emissive_fx: list[tuple[str, Entity, float, float, float]] = []

        def _add_scenery(pos, scl, rgb):
            return Entity(
                parent=self._landscape_bucket,
                model="cube",
                position=pos,
                scale=scl,
                color=color.rgb32(*rgb),
                shader=unlit_shader,
                unlit=True,
            )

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
        batch_static_bucket(self._landscape_bucket, emissive=True, name="tavern_win_landscape_batch")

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
        batch_static_bucket(self.walker, emissive=True, name="tavern_win_walker_batch")

        # 6. Window timber frame + sill + cross-mullions + curtain rod (batched into 1 lit draw call)
        frame_b = Entity(parent=self.root)
        frame_c = color.rgb32(84, 52, 32)
        sill_c = color.rgb32(106, 68, 42)
        # Outer casing
        Entity(parent=frame_b, model="cube", position=(0.0, 0.60, 0.145), scale=(1.98, 0.10, 0.12), color=frame_c, shader=lit_with_shadows_shader)
        Entity(parent=frame_b, model="cube", position=(0.0, -0.60, 0.165), scale=(2.06, 0.11, 0.18), color=sill_c, shader=lit_with_shadows_shader)
        Entity(parent=frame_b, model="cube", position=(-0.94, 0.0, 0.145), scale=(0.10, 1.24, 0.12), color=frame_c, shader=lit_with_shadows_shader)
        Entity(parent=frame_b, model="cube", position=(0.94, 0.0, 0.145), scale=(0.10, 1.24, 0.12), color=frame_c, shader=lit_with_shadows_shader)
        # Thin cross-mullions
        Entity(parent=frame_b, model="cube", position=(0.0, 0.0, 0.148), scale=(0.045, 1.16, 0.05), color=frame_c, shader=lit_with_shadows_shader)
        Entity(parent=frame_b, model="cube", position=(0.0, 0.02, 0.148), scale=(1.82, 0.045, 0.05), color=frame_c, shader=lit_with_shadows_shader)

        # 7. Adjustable sliding curtains on iron rod with brass finials (cleanly in front of sill)
        rod_c = color.rgb32(52, 46, 44)
        brass_c = color.rgb32(224, 184, 72)
        Entity(parent=frame_b, model="cube", position=(0.0, 0.70, 0.265), scale=(2.22, 0.048, 0.048), color=rod_c, shader=lit_with_shadows_shader)
        Entity(parent=frame_b, model="cube", position=(-1.13, 0.70, 0.265), scale=(0.075, 0.075, 0.075), color=brass_c, shader=lit_with_shadows_shader)
        Entity(parent=frame_b, model="cube", position=(1.13, 0.70, 0.265), scale=(0.075, 0.075, 0.075), color=brass_c, shader=lit_with_shadows_shader)
        batch_static_bucket(frame_b, emissive=False, name="tavern_win_frame_batch")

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

        # 2. Clean Daytime (05:00-18:00) vs Nighttime (18:00-05:00) window palette
        h = time_of_day % 24.0
        is_day = 5.0 <= h < 18.0
        is_night = not is_day
        if is_day:
            self.sky_top.color = color.rgb32(62, 134, 218)
            self.sky_horizon.color = color.rgb32(184, 220, 246)
            self._landscape_bucket.color = color.white
        else:
            self.sky_top.color = color.rgb32(16, 24, 52)
            self.sky_horizon.color = color.rgb32(34, 48, 86)
            self._landscape_bucket.color = color.rgb32(92, 96, 128)

        # 3. Sun (05:00-18:00) / Moon (18:00-05:00) disc arcing across the window pane
        if is_day:
            arc_t = max(0.0, min(1.0, (h - 5.0) / 13.0))
            self.celestial.color = color.rgb32(255, 238, 158)
        else:
            night_h = (h - 18.0) % 24.0
            arc_t = max(0.0, min(1.0, night_h / 11.0))
            self.celestial.color = color.rgb32(230, 238, 254)
        self.celestial.x = -0.62 + 1.24 * arc_t
        self.celestial.y = 0.06 + 0.36 * math.sin(arc_t * math.pi)

        # Twinkling stars at night (18:00-05:00)
        self._stars_bucket.enabled = is_night
        if is_night:
            tw = 0.72 + 0.28 * math.sin(time_s * 3.4 + self._phase)
            v = max(60, min(255, int(248 * tw)))
            self._stars_bucket.color = color.rgb32(v, v, min(255, v + 12))

        # 4. Gently drifting clouds
        c_col = color.rgb32(248, 250, 254) if is_day else color.rgb32(72, 86, 122)
        for cl, spd, off, cy in self.clouds:
            cx = ((time_s * spd + off) % 1.48) - 0.74
            cl.x = cx
            cl.y = cy + math.sin(time_s * 0.6 + off) * 0.012
            cl.color = c_col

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
                ent.enabled = is_night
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
        self.ui_root = PlateGroup(parent=camera.ui, enabled=False)

        self._door_pivots: list[tuple[TavernDoor, Entity]] = []
        self._window_visuals: list[TavernWindowVisual] = []
        self._hearth_flames: list[tuple[Entity, float, float, float, float]] = []
        self._hearth_embers: list[tuple[Entity, float]] = []
        self._hearth_sparks: list[tuple[Entity, float, float, float, float]] = []
        self._hearth_glow: Entity | None = None
        self._candle_flame_specs: list[FlameSpec] = []
        self._npc_visuals: list[TavernNPCVisual] = []
        self._synced_occupancy_version: int = -1

        lit_b = Entity(parent=self.root)
        unlit_b = Entity(parent=self.root)
        self._build_architecture(lit_b, unlit_b)
        _batch_bucket(lit_b, emissive=False)
        _batch_bucket(unlit_b, emissive=True)
        self._candle_flames = spawn_candle_flames(self.root, self._candle_flame_specs)

        self._build_dynamic_doors()
        self._build_dynamic_windows()
        self._build_hearth_fire()
        self._regular_tableware_root: Entity = self._build_regular_tableware()
        self._card_table_active: bool = False
        self._tournament_decor_root: Entity = self._build_tournament_decor()
        self._sync_npc_visuals()
        self._cat_visual = SaraVisual(self.data.cat, self.root, self.ui_root)

    def _build_regular_tableware(self) -> Entity:
        """Default serving platters & inner tankards on non-dice tables; cleared automatically during card tournaments."""
        root = Entity(parent=self.root)
        lit_t = Entity(parent=root)
        for tx, tz, _hw, _hd in self.data.tables:
            if abs(tx - (-3.6)) < 0.2 and abs(tz - 1.8) < 0.2:
                continue
            self._box(lit_t, (tx - 0.55, 0.99, tz + 0.18), (0.16, 0.20, 0.16), (176, 148, 92))
            self._box(lit_t, (tx + 0.62, 0.99, tz - 0.22), (0.16, 0.20, 0.16), (168, 172, 180))
            self._box(lit_t, (tx + 0.08, 0.93, tz + 0.05), (0.44, 0.06, 0.34), (214, 178, 112))
        _batch_bucket(lit_t, emissive=False)
        root.enabled = not bool(getattr(self.data, "tournament_active", False))
        return root

    def _build_tournament_decor(self) -> Entity:
        """Batched tournament dressing (bunting, 3x3 tabletop cards, bracket easel, hearth banner,
        velvet-cushioned bar trophy); zero PointLights."""
        decor = Entity(parent=self.root)
        lit_d = Entity(parent=decor)
        unlit_d = Entity(parent=decor)
        crimson = (176, 36, 42)
        crimson_deep = (132, 24, 30)
        gold = (224, 178, 64)
        gold_bright = (255, 224, 118)
        felt = (34, 96, 56)
        cream = (238, 224, 192)
        parchment = (236, 220, 184)
        brass = (212, 166, 54)
        wood_dark = (68, 44, 28)
        wood_mid = (114, 74, 44)
        ink = (56, 42, 32)
        blue_card = (58, 122, 214)
        red_card = (206, 66, 62)
        elem_dots = (
            (236, 120, 44),   # fire
            (64, 168, 224),   # water
            (76, 178, 86),    # nature
            (156, 218, 244),  # frost
            (166, 124, 72),   # earth
            (142, 86, 196),   # shadow
            (242, 206, 92),   # holy
        )

        # 1. Card playmats + miniature 3x3 in-progress card grids on each of the 4 dining tables
        for t_idx, (tx, tz, _hw, _hd) in enumerate(self.data.tables):
            self._box(lit_d, (tx, 0.912, tz), (1.44, 0.020, 1.04), gold)
            self._box(lit_d, (tx, 0.928, tz), (1.32, 0.012, 0.92), felt)
            # Remaining hand stacks on left/right edges of mat
            self._box(lit_d, (tx - 0.52, 0.957, tz - 0.24), (0.14, 0.045, 0.20), cream)
            self._box(lit_d, (tx + 0.52, 0.957, tz + 0.24), (0.14, 0.045, 0.20), cream)
            # Miniature 3x3 grid of face-up cards (leave 1-2 squares open so tables look mid-match)
            skip_cell = (t_idx % 3, (t_idx + 1) % 3)
            skip_cell2 = ((t_idx + 2) % 3, t_idx % 3) if t_idx % 2 == 0 else (-1, -1)
            for gr in range(3):
                for gc in range(3):
                    if (gr, gc) == skip_cell or (gr, gc) == skip_cell2:
                        continue
                    cx_c = tx + (gc - 1) * 0.24
                    cz_c = tz + (gr - 1) * 0.26
                    owner_col = blue_card if (gr + gc + t_idx) % 2 == 0 else red_card
                    el_col = elem_dots[(gr * 3 + gc + t_idx * 2) % len(elem_dots)]
                    self._box(lit_d, (cx_c, 0.942, cz_c), (0.17, 0.014, 0.21), owner_col)
                    self._box(lit_d, (cx_c, 0.953, cz_c), (0.125, 0.008, 0.165), cream)
                    self._box(lit_d, (cx_c, 0.960, cz_c), (0.065, 0.006, 0.075), el_col)

        # 2. Standing Wooden A-Frame Bracket Board near the North hearth wall (between stair side and fireplace)
        # Positioned well clear of the stair foot, angled SSE (+158 deg) toward the hall & isometric camera.
        easel = Entity(parent=lit_d, position=(-5.85, 0.0, 6.85), rotation=(0.0, 158.0, 0.0))
        # Left, right, and rear A-frame tripod legs
        self._box(easel, (-0.58, 0.96, 0.02), (0.075, 1.98, 0.075), wood_dark, rot=(-6.0, 0.0, -7.0))
        self._box(easel, (0.58, 0.96, 0.02), (0.075, 1.98, 0.075), wood_dark, rot=(-6.0, 0.0, 7.0))
        self._box(easel, (0.0, 0.92, -0.38), (0.075, 1.92, 0.075), wood_dark, rot=(18.0, 0.0, 0.0))
        # Horizontal chalk/pin ledge
        self._box(easel, (0.0, 0.78, 0.14), (1.64, 0.075, 0.14), wood_mid)
        # Tilted display face (parented so every bracket line sits cleanly proud of the parchment)
        board = Entity(parent=easel, position=(0.0, 1.38, 0.04), rotation=(-8.0, 0.0, 0.0))
        self._box(board, (0.0, 0.0, 0.0), (1.62, 1.16, 0.06), wood_dark)
        self._box(board, (0.0, 0.0, 0.036), (1.48, 1.02, 0.02), parchment)
        # Crimson title banner & 3-pronged gold crown across the top
        self._box(board, (0.0, 0.42, 0.052), (1.40, 0.13, 0.016), crimson)
        self._box(board, (0.0, 0.42, 0.064), (0.28, 0.06, 0.012), gold)
        for cx_p in (-0.10, 0.0, 0.10):
            self._box(board, (cx_p, 0.46, 0.064), (0.045, 0.05, 0.012), gold)
        # Mirrored 8 -> 4 -> 2 -> 1 single-elimination bracket tree (left 4 & right 4 converging to center)
        r0_ys = (-0.34, -0.14, 0.08, 0.28)
        r1_ys = (-0.24, 0.18)
        r2_y = -0.03
        for side in (-1.0, 1.0):
            # Round 1: 4 entrant lines + pair connectors
            for idx_y, ry in enumerate(r0_ys):
                self._box(board, (side * 0.56, ry, 0.052), (0.26, 0.028, 0.010), ink)
                tag_col = blue_card if (idx_y == 0 and side < 0) else (red_card if idx_y % 2 == 1 else crimson_deep)
                self._box(board, (side * 0.68, ry, 0.054), (0.036, 0.036, 0.010), tag_col)
            for y_lo, y_hi in ((r0_ys[0], r0_ys[1]), (r0_ys[2], r0_ys[3])):
                self._box(board, (side * 0.43, (y_lo + y_hi) * 0.5, 0.052), (0.022, (y_hi - y_lo) + 0.028, 0.010), ink)
            # Round 2 (Semifinals): 2 winner lines + vertical connector
            for ry in r1_ys:
                self._box(board, (side * 0.33, ry, 0.052), (0.20, 0.028, 0.010), ink)
            self._box(board, (side * 0.23, (r1_ys[0] + r1_ys[1]) * 0.5, 0.052), (0.022, (r1_ys[1] - r1_ys[0]) + 0.028, 0.010), crimson)
            # Finalist stub feeding into the center champion box
            self._box(board, (side * 0.16, r2_y, 0.052), (0.14, 0.030, 0.010), crimson)
        # Center Championship gold-framed winner box
        self._box(board, (0.0, r2_y, 0.052), (0.22, 0.16, 0.012), gold)
        self._box(board, (0.0, r2_y, 0.060), (0.17, 0.11, 0.010), crimson)
        self._box(board, (0.0, r2_y, 0.068), (0.08, 0.05, 0.008), gold_bright)

        # 3. Hearth Mantel Crimson-and-Gold Crest Banner (proud of oak mantel front at z = 7.445)
        self._box(lit_d, (0.0, 2.04, 7.40), (3.85, 0.22, 0.04), crimson)
        self._box(lit_d, (0.0, 2.13, 7.385), (3.90, 0.045, 0.04), gold)
        self._box(lit_d, (0.0, 1.94, 7.385), (3.90, 0.045, 0.04), gold)
        # Central shield crest + gold cup motif
        self._box(lit_d, (0.0, 1.84, 7.39), (0.52, 0.56, 0.04), crimson_deep)
        self._box(lit_d, (0.0, 1.84, 7.375), (0.42, 0.46, 0.03), crimson)
        self._box(lit_d, (0.0, 1.87, 7.358), (0.20, 0.18, 0.025), gold)
        self._box(lit_d, (0.0, 1.74, 7.358), (0.08, 0.12, 0.025), brass)
        # Flanking swallowtail banner drops on either side of the firebox
        for sx in (-1.62, 1.62):
            self._box(lit_d, (sx, 1.66, 7.40), (0.42, 0.62, 0.04), crimson)
            self._box(lit_d, (sx, 1.36, 7.39), (0.42, 0.06, 0.04), gold)

        # 4. Golden Pinecrest Cup Trophy on a Crimson Velvet Cushion (East bar counter)
        bar_x, bar_y, bar_z = 7.45, 1.21, 0.85
        # Plush crimson velvet cushion + gold corner tassels
        self._box(lit_d, (bar_x, bar_y + 0.045, bar_z), (0.46, 0.09, 0.46), crimson_deep)
        self._box(lit_d, (bar_x, bar_y + 0.075, bar_z), (0.40, 0.06, 0.40), crimson)
        for tx_o in (-0.21, 0.21):
            for tz_o in (-0.21, 0.21):
                self._box(lit_d, (bar_x + tx_o, bar_y + 0.035, bar_z + tz_o), (0.07, 0.07, 0.07), gold)
        # Pedestal, stem, chalice bowl, and handles
        self._box(lit_d, (bar_x, bar_y + 0.14, bar_z), (0.26, 0.08, 0.26), wood_dark)
        self._box(lit_d, (bar_x, bar_y + 0.26, bar_z), (0.09, 0.18, 0.09), brass)
        self._box(lit_d, (bar_x, bar_y + 0.46, bar_z), (0.28, 0.28, 0.28), gold)
        self._box(lit_d, (bar_x, bar_y + 0.46, bar_z - 0.17), (0.06, 0.18, 0.06), brass)
        self._box(lit_d, (bar_x, bar_y + 0.46, bar_z + 0.17), (0.06, 0.18, 0.06), brass)
        # Subtle unlit emissive gold glint on the trophy rim (zero PointLights)
        self._box(unlit_d, (bar_x - 0.12, bar_y + 0.58, bar_z - 0.08), (0.07, 0.07, 0.07), gold_bright, emissive=True)

        # 5. Festive crimson-and-gold pennant bunting strung overhead across the ground floor
        for bz in (-4.4, 0.2, 4.4):
            self._box(lit_d, (-1.0, FLOOR2_Y - 1.35, bz), (11.5, 0.04, 0.04), (62, 46, 32))
            for i in range(11):
                px = -6.0 + i * 1.0
                sag = 0.28 * (1.0 - ((i - 5.0) / 5.0) ** 2)
                col = crimson if i % 2 == 0 else gold
                self._box(lit_d, (px, FLOOR2_Y - 1.56 - sag, bz), (0.36, 0.38, 0.04), col)

        _batch_bucket(lit_d, emissive=False)
        _batch_bucket(unlit_d, emissive=True)
        decor.enabled = bool(getattr(self.data, "tournament_active", False))
        return decor

    def set_card_table_active(self, active: bool) -> None:
        """Hide regular dining tableware while a live 3D tabletop card match is in progress."""
        self._card_table_active = bool(active)
        if getattr(self, "_regular_tableware_root", None) is not None:
            self._regular_tableware_root.enabled = not (
                self._card_table_active or bool(getattr(self.data, "tournament_active", False))
            )

    def _sync_npc_visuals(self) -> None:
        """Rebuild 3D NPC visuals whenever room occupancy changes (e.g. No Vacancy triggers or clears)."""
        if self._synced_occupancy_version == self.data.occupancy_version:
            return
        # Incremental: keep visuals (and their Text-heavy plates) for NPCs that are still present,
        # only tear down departed NPCs and build newly arrived ones (avoids a hitch on every change).
        current = {id(npc) for npc in self.data.npcs}
        kept: dict[int, TavernNPCVisual] = {}
        for nv in self._npc_visuals:
            if id(nv.npc) in current:
                kept[id(nv.npc)] = nv
            else:
                nv.destroy_all()
        self._npc_visuals = [
            kept.get(id(npc)) or TavernNPCVisual(npc, self.root, self.ui_root) for npc in self.data.npcs
        ]
        if getattr(self, "_tournament_decor_root", None) is not None:
            self._tournament_decor_root.enabled = bool(getattr(self.data, "tournament_active", False))
        if getattr(self, "_regular_tableware_root", None) is not None:
            self._regular_tableware_root.enabled = not (
                self._card_table_active or bool(getattr(self.data, "tournament_active", False))
            )
        self._synced_occupancy_version = self.data.occupancy_version

    _box = staticmethod(lit_box)

    def _build_architecture(self, lit_b: Entity, unlit_b: Entity) -> None:
        """Build the inn: both floors, walls, stairs, bar and fittings."""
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
        iron_col = (44, 46, 52)
        candle_glow = (255, 212, 102)
        win_glow = (255, 206, 112)

        # =====================================================================
        # 1. GROUND FLOOR SLAB & LODGE '74 CARPET
        # =====================================================================
        self._box(lit_b, (0.0, y1 - 0.25, 0.0), (hx * 2.0 + 1.2, 0.50, hz * 2.0 + 1.2), timber_dark)
        # Warm dark oak floor perimeter border
        self._box(lit_b, (0.0, y1 + 0.006, 0.0), (hx * 2.0 - 0.1, 0.02, hz * 2.0 - 0.1), wood_plank_alt)
        # Retro lodge carpet spanning the common hall (batched into lit_b, 0 extra draw calls)
        self._add_lodge_carpet(lit_b, hall_weave, 0.0, y1 + 0.028, 0.0, width=hx * 2.0 - 1.1, depth=hz * 2.0 - 1.1)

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
        self._box(lit_b, (0.0, 1.55, -hz + 0.10), (2.4, 3.1, 0.20), timber_dark)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(lit_b, pos, sc, rgb),
            axis="z", u_c=0.0, y_c=1.45, n_ref=-hz + 0.20, out_s=1.0,
            door_w=1.92, door_h=2.86, wood_rgb=(94, 58, 34), batten_rgb=(60, 38, 22),
            iron_rgb=(44, 46, 54), hardware_rgb=(222, 182, 74), seed_tag=75,
        )
        # Warm glowing lantern above exit door
        self._box(unlit_b, (0.0, 3.25, -hz + 0.35), (0.52, 0.32, 0.22), win_glow, emissive=True)

        # Ground-floor warm leaded-pane tavern windows on South & West walls (amber glow + dark mullions + sills)
        win_amber = (232, 154, 62)
        win_core = (255, 224, 126)
        lead_bar = (42, 34, 28)
        for wx in (-6.5, 6.5):
            # Molded oak surround, deep tavern sill & header lintel
            self._box(lit_b, (wx, 2.25, -hz + 0.05), (2.34, 1.48, 0.10), timber_dark)
            self._box(lit_b, (wx, 1.48, -hz + 0.18), (2.52, 0.12, 0.26), timber_mid)
            self._box(lit_b, (wx, 3.02, -hz + 0.15), (2.46, 0.12, 0.20), timber_mid)
            # Layered warm amber glass + bright inner hearth-lit panes
            self._box(unlit_b, (wx, 2.25, -hz + 0.115), (2.02, 1.18, 0.03), win_amber, emissive=True)
            for px_o in (-0.64, 0.0, 0.64):
                for py_o in (-0.26, 0.26):
                    self._box(unlit_b, (wx + px_o, 2.25 + py_o, -hz + 0.136), (0.48, 0.38, 0.02), win_core, emissive=True)
            # Staggered leaded mullions (3x2 pub casement grid, zero Z-fighting)
            for mx_o in (-0.32, 0.32):
                self._box(lit_b, (wx + mx_o, 2.25, -hz + 0.152), (0.07, 1.20, 0.03), lead_bar)
            self._box(lit_b, (wx, 2.25, -hz + 0.162), (2.04, 0.07, 0.03), lead_bar)
        for wz_w in (-3.2, 3.2):
            self._box(lit_b, (-hx + 0.05, 2.25, wz_w), (0.10, 1.44, 2.14), timber_dark)
            self._box(lit_b, (-hx + 0.18, 1.50, wz_w), (0.26, 0.12, 2.32), timber_mid)
            self._box(lit_b, (-hx + 0.15, 2.98, wz_w), (0.20, 0.12, 2.26), timber_mid)
            self._box(unlit_b, (-hx + 0.115, 2.25, wz_w), (0.03, 1.14, 1.84), win_amber, emissive=True)
            for pz_o in (-0.44, 0.44):
                for py_o in (-0.25, 0.25):
                    self._box(unlit_b, (-hx + 0.136, 2.25 + py_o, wz_w + pz_o), (0.02, 0.36, 0.68), win_core, emissive=True)
            self._box(lit_b, (-hx + 0.152, 2.25, wz_w), (0.03, 1.16, 0.07), lead_bar)
            self._box(lit_b, (-hx + 0.162, 2.25, wz_w), (0.03, 0.07, 1.86), lead_bar)

        # Pinecrest-Inn style square leaded casements on the rear (East) wall, flanking the bottle shelves
        for wz_p in (-6.8, 6.8):
            self._add_pinecrest_window(lit_b, unlit_b, wall_x=hx, wz=wz_p, wy=2.45, size=1.7)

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
        for sz in BAR_STOOL_ZS:
            self._box(lit_b, (BAR_STOOL_X, 0.36, sz), (0.14, 0.72, 0.14), timber_dark)
            self._box(lit_b, (BAR_STOOL_X, 0.74, sz), (0.48, 0.10, 0.48), timber_warm)
        # Mugs/tankards & poured house bottles on bar top
        for mz in (-2.8, -0.9, 1.2, 2.7):
            self._box(lit_b, (7.18, 1.32, mz), (0.16, 0.22, 0.16), (178, 146, 86))
        add_bottle(lit_b, unlit_b, (7.38, 1.21, -1.85), style="tall_wine", liquid_rgb=(44, 112, 58), scale=0.95, yaw_deg=78.0, label=True)
        add_bottle(lit_b, unlit_b, (7.42, 1.21, 0.35), style="squat_jug", liquid_rgb=(176, 102, 38), scale=0.92, yaw_deg=104.0, label=True)
        # Back-bar cabinet behind Bramwell along East wall (x = 11.4): ale kegs below + 3-tier tavern spirits display!
        self._box(lit_b, (11.58, 1.62, 0.0), (0.48, 3.24, 7.6), timber_dark)
        self._box(lit_b, (11.20, 0.62, 0.0), (0.96, 1.24, 7.6), timber_dark)  # lower keg counter base
        self._box(lit_b, (11.18, 1.26, 0.0), (1.02, 0.08, 7.68), timber_mid)  # counter ledge above kegs
        for kz in (-2.4, -0.8, 0.8, 2.4):
            self._box(lit_b, (11.02, 0.62, kz), (0.68, 0.86, 0.68), timber_warm)
            self._box(lit_b, (11.02, 0.44, kz), (0.72, 0.07, 0.72), iron_col)
            self._box(lit_b, (11.02, 0.82, kz), (0.72, 0.07, 0.72), iron_col)
            self._box(lit_b, (10.64, 0.56, kz), (0.14, 0.08, 0.08), (212, 174, 68))  # brass keg tap
        # Three tiered dark-oak spirit shelves with brass guard rails & 24 assorted tavern beverages
        bar_brass = (196, 158, 66)
        for sy_bar in (1.30, 1.96, 2.62):
            self._box(lit_b, (11.18, sy_bar - 0.03, 0.0), (0.52, 0.06, 7.2), timber_mid)
            self._box(lit_b, (10.94, sy_bar + 0.07, 0.0), (0.03, 0.03, 7.1), bar_brass)
        # Shelf 1 (y = 1.30): house wines, ale flagons & spiced rum jugs ready for pouring
        shelf1_drinks = (
            (-3.10, "tall_wine", (38, 104, 54), (168, 126, 78), 1.02, False, True),
            (-2.62, "tall_wine", (118, 28, 38), (168, 126, 78), 0.98, False, True),
            (-2.05, "tall_flagon", (152, 108, 64), (174, 178, 186), 1.00, False, False),
            (-1.35, "squat_jug", (166, 94, 36), (168, 126, 78), 1.04, False, True),
            (-0.62, "tall_wine", (44, 118, 62), (174, 42, 42), 1.00, False, True),
            (0.02, "crystal_decanter", (204, 124, 34), (226, 236, 246), 1.06, False, True),
            (0.68, "tall_wine", (124, 32, 42), (168, 126, 78), 1.02, False, True),
            (1.38, "squat_jug", (142, 78, 34), (164, 122, 74), 1.00, False, True),
            (2.08, "tall_flagon", (134, 96, 62), (174, 178, 186), 1.02, False, False),
            (2.72, "tall_wine", (48, 112, 58), (168, 126, 78), 0.98, False, True),
            (3.16, "tall_wine", (112, 26, 36), (176, 44, 44), 1.04, False, True),
        )
        # Shelf 2 (y = 1.96): aged whiskey decanters, broad cider flasks, herbal liqueurs & vintage bottles
        shelf2_drinks = (
            (-2.95, "broad_flask", (184, 116, 38), (206, 166, 74), 1.00, False, True),
            (-2.22, "crystal_decanter", (196, 110, 28), (226, 236, 246), 1.02, False, True),
            (-1.48, "gourd_pot", (52, 148, 76), (168, 126, 78), 0.98, False, False),
            (-0.76, "tall_wine", (132, 34, 46), (206, 166, 74), 1.04, False, True),
            (-0.08, "squat_jug", (192, 134, 42), (168, 126, 78), 1.02, False, True),
            (0.62, "crystal_decanter", (174, 42, 46), (226, 236, 246), 1.04, False, True),
            (1.36, "broad_flask", (156, 98, 40), (206, 166, 74), 0.98, False, True),
            (2.12, "gourd_pot", (212, 154, 44), (168, 126, 78), 1.00, False, False),
            (2.88, "tall_wine", (42, 108, 60), (168, 126, 78), 1.00, False, True),
        )
        # Shelf 3 (y = 2.62): top-shelf reserves, spiced bitters jars & rare honey-mead draughts
        shelf3_drinks = (
            (-2.60, "apothecary_jar", (178, 112, 42), (154, 114, 72), 1.00, False, True),
            (-1.60, "teardrop_draught", (232, 174, 48), (214, 174, 72), 1.02, True, False),
            (-0.55, "crystal_decanter", (216, 136, 36), (226, 236, 246), 1.08, False, True),
            (0.55, "round_elixir", (188, 38, 48), (206, 166, 74), 1.04, True, False),
            (1.60, "teardrop_draught", (64, 168, 138), (214, 174, 72), 1.00, True, False),
            (2.60, "apothecary_jar", (148, 78, 46), (154, 114, 72), 1.00, False, True),
        )
        for sh_y, row in ((1.30, shelf1_drinks), (1.96, shelf2_drinks), (2.62, shelf3_drinks)):
            for bz_i, b_st, b_rgb, st_rgb, b_sc, b_glow, b_lbl in row:
                add_bottle(
                    lit_b,
                    unlit_b,
                    (11.14, sh_y, bz_i),
                    style=b_st,
                    liquid_rgb=b_rgb,
                    stopper_rgb=st_rgb,
                    scale=b_sc,
                    yaw_deg=90.0 + (bz_i * 7.0) % 18.0 - 9.0,
                    glowing=b_glow,
                    label=b_lbl,
                )
        self._box(unlit_b, (10.95, 3.05, -2.1), (0.18, 0.22, 0.18), candle_glow, emissive=True)
        self._box(unlit_b, (10.95, 3.05, 2.1), (0.18, 0.22, 0.18), candle_glow, emissive=True)

        # Roaring Stone Hearth / Fireplace (North wall center, z = +8.8)
        stone_mortar = (68, 70, 78)
        self._box(lit_b, (0.0, 2.1, 8.95), (4.8, 4.2, 1.1), stone_mortar)  # recessed mortar core
        self._add_hearth_masonry(lit_b, stone_mid)
        self._box(lit_b, (0.0, 0.95, 8.46), (2.5, 1.85, 0.20), (26, 20, 18))  # dark firebox recess
        self._box(lit_b, (0.0, 2.05, 8.22), (5.1, 0.24, 1.55), timber_dark)   # heavy oak mantle
        self._box(lit_b, (0.0, 0.16, 8.05), (5.2, 0.32, 1.65), stone_dark)    # stone hearth apron
        # Wrought-iron fireplace grate/andirons, ash bed & crisscrossed charred firewood logs
        self._box(lit_b, (0.0, 0.33, 8.16), (1.76, 0.05, 0.62), (38, 34, 32))  # ash bed
        for ax_i in (-0.64, 0.64):
            self._box(lit_b, (ax_i, 0.42, 8.14), (0.08, 0.16, 0.58), iron_col)
            self._box(lit_b, (ax_i, 0.56, 7.86), (0.10, 0.30, 0.10), iron_col)
        # Glowing coal base tucked beneath the logs
        self._box(unlit_b, (0.0, 0.37, 8.15), (1.18, 0.08, 0.44), (176, 42, 14), emissive=True)
        # Stacked, crisscrossed split firewood logs with charred glowing undersides
        charred = (36, 24, 20)
        self._box(lit_b, (-0.36, 0.44, 8.20), (1.02, 0.20, 0.22), charred, rot=(0, 18, 4))
        self._box(lit_b, (0.38, 0.44, 8.18), (0.98, 0.19, 0.21), timber_dark, rot=(0, -22, -5))
        self._box(lit_b, (0.02, 0.54, 8.22), (1.12, 0.18, 0.20), charred, rot=(6, -6, 12))
        self._box(lit_b, (-0.18, 0.60, 8.12), (0.86, 0.16, 0.18), timber_mid, rot=(-8, 34, -18))
        self._box(lit_b, (0.24, 0.58, 8.10), (0.78, 0.15, 0.17), charred, rot=(10, -32, 20))
        # Subtle glowing ember cracks along the charred log undersides
        self._box(unlit_b, (-0.14, 0.47, 8.11), (0.48, 0.045, 0.18), (236, 86, 20), rot=(0, 14, 0), emissive=True)
        self._box(unlit_b, (0.22, 0.49, 8.12), (0.42, 0.045, 0.16), (244, 108, 26), rot=(0, -18, 0), emissive=True)
        # Mantle votive candle clusters
        for m_idx, cx_m in enumerate((-1.6, 1.6)):
            add_votive_candle_cluster(
                lit_b,
                unlit_b,
                (cx_m, 2.17, 8.05),
                variant="trio_huddle" if m_idx == 0 else "duo_lean",
                scale=0.95,
                yaw_deg=18.0 if m_idx == 0 else -32.0,
                flame_specs_out=self._candle_flame_specs,
                phase_seed=m_idx * 2.7,
            )

        # Physical Wooden Tavern Notice Board mounted on North wall just East of hearth (x = 4.6, z = 9.36)
        nb_x, nb_y, nb_z = 4.6, 1.85, hz - 0.10
        self._box(lit_b, (nb_x, nb_y, nb_z), (2.20, 1.38, 0.12), timber_dark)
        self._box(lit_b, (nb_x, nb_y, nb_z - 0.05), (1.96, 1.14, 0.06), (138, 96, 58))
        # 3 pinned parchment flyers with red wax seals
        for fx_off, fy_off, f_rot in ((-0.58, 0.06, -4), (0.0, -0.04, 3), (0.58, 0.04, -2)):
            self._box(lit_b, (nb_x + fx_off, nb_y + fy_off, nb_z - 0.09), (0.48, 0.62, 0.03), (242, 228, 194), rot=(0, 0, f_rot))
            self._box(lit_b, (nb_x + fx_off, nb_y + fy_off + 0.24, nb_z - 0.11), (0.09, 0.09, 0.04), (198, 48, 44))
        self._box(unlit_b, (nb_x, nb_y + 0.80, nb_z - 0.14), (0.28, 0.14, 0.14), candle_glow, emissive=True)

        # Communal Dining Tables & Benches (lit warmly by the roaring hearth — no table candles)
        for tx, tz, hw, hd in self.data.tables:
            self._add_dining_table(lit_b, tx, tz, hw, hd)
            # Tableware: Dice Table (-3.6, 1.8) keeps outer mugs clear of the center felt;
            # other tables' platters/mugs live in `_regular_tableware_root` so they clear during card tournaments.
            if abs(tx - (-3.6)) < 0.2 and abs(tz - 1.8) < 0.2:
                self._box(lit_b, (tx - 1.08, 0.99, tz - 0.50), (0.16, 0.20, 0.16), (176, 148, 92))
                self._box(lit_b, (tx + 1.08, 0.99, tz + 0.46), (0.16, 0.20, 0.16), (168, 172, 180))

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
        self._add_lodge_carpet(lit_b, runner_weave, 1.4, y2 + 0.028, 0.0, width=19.0, depth=1.95)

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

            # --- Room Furniture: Bedside Nightstand + Votive Candle Cluster ---
            nx_t, nz_t = rm.nightstand_pos
            self._box(lit_b, (nx_t, y2 + 0.34, nz_t), (0.66, 0.68, 0.66), timber_mid)
            self._box(lit_b, (nx_t, y2 + 0.70, nz_t), (0.72, 0.08, 0.72), timber_dark)
            add_votive_candle_cluster(
                lit_b,
                unlit_b,
                (nx_t, y2 + 0.74, nz_t),
                variant="duo_lean" if rm.room_number % 2 == 0 else "trio_stub",
                scale=0.86,
                yaw_deg=rm.room_number * 41.0,
                flame_specs_out=self._candle_flame_specs,
                phase_seed=14.0 + rm.room_number * 1.7,
            )

            # --- Room Rug (Exterior Window + Adjustable Curtains built dynamically in _build_dynamic_windows) ---
            rcx = (rm.min_x + rm.max_x) * 0.5
            rcz = (rm.min_z + rm.max_z) * 0.5
            self._box(lit_b, (rcx, y2 + 0.02, rcz), (2.4, 0.025, 2.2), rm.quilt_rgb)

        # =====================================================================
        # 6. OLD-WORLD PUB WALL CURIOSITIES, TROPHY, SHELVES, SCONCES & PAINTINGS
        # =====================================================================
        # Mounted Moose / Stag Antler Trophy high above the stone hearth mantle (proud of masonry relief)
        self._add_antler_trophy(lit_b, (0.0, y1 + 3.12, 8.38))

        # High wooden curio ledges packed with tankards, jugs, copper pots & plates
        self._add_curio_shelf(lit_b, (-7.8, y1 + 3.18, hz - 0.14), "S", width=4.6, seed=1)
        self._add_curio_shelf(lit_b, (8.6, y1 + 3.18, hz - 0.14), "S", width=4.4, seed=2)
        self._add_curio_shelf(lit_b, (-3.4, y1 + 3.12, -hz + 0.14), "N", width=3.4, seed=3)
        self._add_curio_shelf(lit_b, (3.4, y1 + 3.12, -hz + 0.14), "N", width=3.4, seed=4)
        self._add_curio_shelf(lit_b, (-hx + 0.14, y1 + 3.12, -5.6), "E", width=4.2, seed=5)

        # Lower eye-level pub shelves (with steins, leaning books & copper mugs) + carved wooden motto plaque
        self._add_curio_shelf(lit_b, (-4.6, y1 + 2.88, hz - 0.14), "S", width=2.2, seed=11, compact=True)
        self._add_curio_shelf(lit_b, (2.75, y1 + 2.62, -hz + 0.14), "N", width=1.45, seed=12, compact=True)
        self._add_curio_shelf(lit_b, (-hx + 0.14, y1 + 2.86, -5.6), "E", width=2.1, seed=13, compact=True)
        # Carved wooden pub motto plaque & brass plates on South wall (left of door)
        self._box(lit_b, (-3.3, y1 + 2.25, -hz + 0.08), (1.85, 0.44, 0.07), timber_dark)
        self._box(lit_b, (-3.3, y1 + 2.25, -hz + 0.12), (1.62, 0.24, 0.03), (186, 152, 86))
        # Decorative brass & pewter wall plates clustered beside shelves & hearth
        for px_p, py_p, pz_p, fac, col_p in (
            (-2.85, y1 + 2.48, hz - 0.07, "S", (196, 158, 72)),
            (-2.85, y1 + 1.98, hz - 0.07, "S", (158, 166, 178)),
            (-2.85, y1 + 1.52, hz - 0.07, "S", (184, 118, 66)),
            (-3.95, y1 + 1.72, -hz + 0.07, "N", (196, 158, 72)),
            (-2.65, y1 + 1.72, -hz + 0.07, "N", (162, 168, 180)),
            (2.75, y1 + 1.88, -hz + 0.07, "N", (188, 122, 68)),
            (-hx + 0.07, y1 + 2.30, -3.55, "E", (196, 158, 72)),
            (-hx + 0.07, y1 + 1.76, -3.55, "E", (160, 168, 180)),
        ):
            self._add_wall_plate(lit_b, (px_p, py_p, pz_p), fac, col_p)

        # Warm glowing brass wall sconces & evergreen pub garlands draped along upper beams
        for sx, sy, sz, fac in (
            (-6.0, y1 + 2.45, hz - 0.12, "S"),
            (2.8, y1 + 2.45, hz - 0.12, "S"),
            (-1.85, y1 + 2.45, -hz + 0.12, "N"),
            (1.85, y1 + 2.45, -hz + 0.12, "N"),
            (-hx + 0.12, y1 + 2.45, -7.8, "E"),
            (hx - 0.12, y1 + 2.45, -5.2, "W"),
            (hx - 0.12, y1 + 2.45, 5.2, "W"),
            # Upstairs corridor wall sconces between rooms
            (-0.50, y2 + 2.38, 1.86, "S"),
            (5.70, y2 + 2.38, -1.86, "N"),
        ):
            self._add_wall_sconce(lit_b, unlit_b, (sx, sy, sz), fac)

        # Evergreen bough garlands draped along the upper timber beams & mantle
        self._add_pub_garland(lit_b, (-4.6, y1 + 3.62, hz - 0.18), "S", width=4.6)
        self._add_pub_garland(lit_b, (0.0, y1 + 2.20, 7.55), "S", width=4.4)
        self._add_pub_garland(lit_b, (0.0, y1 + 3.55, -hz + 0.18), "N", width=5.6)
        self._add_pub_garland(lit_b, (-hx + 0.18, y1 + 3.58, -5.6), "E", width=4.8)

        # Upstairs corridor: impasto oil painting & stone-framed mosaic + curio shelves
        self._add_framed_painting(lit_b, (5.70, y2 + 1.88, 1.87), "S", "meadow_pasture", style="oil", width=1.64, height=1.10)
        self._add_framed_painting(lit_b, (hx - 0.06, y2 + 1.88, 0.0), "W", "songbird_wreath", style="mosaic", width=1.52, height=1.06)
        self._add_curio_shelf(lit_b, (-0.50, y2 + 1.75, 1.82), "S", width=1.75, seed=21, compact=True)
        self._add_curio_shelf(lit_b, (5.70, y2 + 1.75, -1.82), "N", width=1.75, seed=22, compact=True)

        # Downstairs: hearthside oil still life & stone-framed mosaic
        self._add_framed_painting(lit_b, (-4.60, y1 + 2.02, hz - 0.06), "S", "fruit_bowl", style="oil", width=1.76, height=1.16)
        self._add_framed_painting(lit_b, (4.44, y1 + 2.02, -hz + 0.06), "N", "woodland_birds", style="mosaic", width=1.56, height=1.08)

    def _add_dining_table(self, lit_b: Entity, tx: float, tz: float, hw: float, hd: float) -> None:
        """One plank-topped table with two benches; the gold rim outlines it against the busy carpet."""
        # Rim slab sits 0.02u below the plank tops, so it also shows as the seams between planks
        self._box(lit_b, (tx, 0.82, tz), (hw * 2.0, 0.12, hd * 2.0), TABLE_FRAME)  # top: 0.88
        for lx in (-hw + 0.2, hw - 0.2):
            for lz in (-hd + 0.2, hd - 0.2):
                self._box(lit_b, (tx + lx, 0.38, tz + lz), (0.14, 0.76, 0.14), TABLE_FRAME)
        rim, seam, n_planks = 0.07, 0.03, 4
        plank_d = (2.0 * (hd - rim) - seam * (n_planks - 1)) / n_planks
        for k in range(n_planks):
            pz = tz - hd + rim + plank_d * 0.5 + k * (plank_d + seam)
            self._box(lit_b, (tx, 0.87, pz), ((hw - rim) * 2.0, 0.06, plank_d), TABLE_PLANKS[k % 2])  # top: 0.90
        # Two benches (North & South of table)
        for bside in (-hd - 0.38, hd + 0.38):
            self._box(lit_b, (tx, 0.42, tz + bside), (hw * 1.85, 0.09, 0.36), TABLE_FRAME)  # top: 0.465
            self._box(lit_b, (tx, 0.455, tz + bside), (hw * 1.85 - 0.10, 0.06, 0.26), TABLE_PLANKS[0])  # top: 0.485
            for lx in (-hw * 0.7, hw * 0.7):
                self._box(lit_b, (tx + lx, 0.19, tz + bside), (0.12, 0.38, 0.30), TABLE_FRAME)

    def _add_lodge_carpet(
        self,
        lit_b: Entity,
        weave: Weave,
        cx: float,
        y: float,
        cz: float,
        width: float,
        depth: float,
    ) -> None:
        """Lay a woven carpet: a thin backing slab with the pattern as one flat vertex-coloured mesh."""
        self._box(lit_b, (cx, y, cz), (width, 0.020, depth), CARPET_BACKING)  # top: y + 0.010
        ni, nj = odd_cell_count(width), odd_cell_count(depth)
        cell_x, cell_z = width / ni, depth / nj
        verts: list[tuple[float, float, float]] = []
        tris: list[int] = []
        cols: list[tuple[float, float, float, float]] = []
        for i0, i1, j0, j1, (r, g, b) in merged_cells(weave, ni // 2, nj // 2):
            x0, x1 = (i0 - 0.5) * cell_x, (i1 + 0.5) * cell_x
            z0, z1 = (j0 - 0.5) * cell_z, (j1 + 0.5) * cell_z
            n = len(verts)
            verts += [(x0, 0.0, z0), (x1, 0.0, z0), (x1, 0.0, z1), (x0, 0.0, z1)]
            tris += [n, n + 1, n + 2, n + 2, n + 3, n]
            cols += [(r / 255.0, g / 255.0, b / 255.0, 1.0)] * 4
        # 0.008u above the backing: the weave is a single layer, so it cannot Z-fight with itself
        Entity(parent=lit_b, model=Mesh(vertices=verts, triangles=tris, colors=cols), position=(cx, y + 0.018, cz))

    def _add_pinecrest_window(
        self,
        lit_b: Entity,
        unlit_b: Entity,
        *,
        wall_x: float,
        wz: float,
        wy: float,
        size: float,
    ) -> None:
        """Square multi-pane leaded casement (as on the Pinecrest Inn exterior) on the East wall, facing -X."""
        emit_pinecrest_window(
            lambda pos, sc, rgb, emissive=False: self._box(
                unlit_b if emissive else lit_b, pos, sc, rgb, emissive=emissive
            ),
            wall_x=wall_x, wz=wz, wy=wy, size=size, out_x=-1.0,
        )

    def _add_hearth_masonry(self, lit_b: Entity, base_rgb: tuple[int, int, int]) -> None:
        """Dress the hearth chimney breast with staggered running-bond ashlar stonework."""
        br, bg, bb = base_rgb
        palette = (
            (max(0, br - 12), max(0, bg - 12), max(0, bb - 12)),
            (br, bg, bb),
            (min(255, br + 14), min(255, bg + 14), min(255, bb + 14)),
            (min(255, br + 6), min(255, bg + 5), min(255, bb + 4)),
        )
        gap = 0.028

        def _tone(seed: int, row: int, col: int, prev: int) -> int:
            idx = ((seed * 31 + row * 17 + col * 13) ^ (row * 7 + col * 23)) & 3
            if col > 0 and idx == prev:
                idx = (idx + 1) & 3
            return idx

        def _is_bossed(seed: int, row: int, col: int) -> bool:
            return ((seed * 19 + row * 29 + col * 11) % 4) == 0

        def _panel_front(
            x0: float, x1: float, y0: float, y1: float, cols: int, rows: int, seed: int, z_wall: float = 8.40
        ) -> None:
            rh = (y1 - y0 - gap * (rows - 1)) / rows
            usable_w = (x1 - x0) - gap * (cols - 1)
            for r in range(rows):
                yc = y0 + rh * 0.5 + r * (rh + gap)
                if r % 2 == 0:
                    weights = [1.0] * cols
                    denom = float(cols)
                    u_span = usable_w
                else:
                    weights = [0.5] + [1.0] * (cols - 1) + [0.5]
                    denom = float(cols)
                    u_span = (x1 - x0) - gap * cols
                cur_x = x0
                prev_sh = -1
                for c, w in enumerate(weights):
                    bw = u_span * (w / denom)
                    sh = _tone(seed, r, c, prev_sh)
                    prev_sh = sh
                    bossed = _is_bossed(seed, r, c)
                    d_out = 0.036 if bossed else 0.024
                    d_in = 0.020 if bossed else 0.012
                    depth = d_in + d_out
                    zc = z_wall + (d_in - d_out) * 0.5
                    self._box(lit_b, (cur_x + bw * 0.5, yc, zc), (bw, rh, depth), palette[sh])
                    cur_x += bw + gap

        def _panel_side(
            side: float, z0: float, z1: float, y0: float, y1: float, cols: int, rows: int, seed: int
        ) -> None:
            x_wall = side * 2.40
            rh = (y1 - y0 - gap * (rows - 1)) / rows
            usable_d = (z1 - z0) - gap * (cols - 1)
            for r in range(rows):
                yc = y0 + rh * 0.5 + r * (rh + gap)
                if r % 2 == 0:
                    weights = [1.0] * cols
                    denom = float(cols)
                    u_span = usable_d
                else:
                    weights = [0.5] + [1.0] * (cols - 1) + [0.5]
                    denom = float(cols)
                    u_span = (z1 - z0) - gap * cols
                cur_z = z0
                prev_sh = -1
                for c, w in enumerate(weights):
                    bd = u_span * (w / denom)
                    sh = _tone(seed, r, c, prev_sh)
                    prev_sh = sh
                    bossed = _is_bossed(seed, r, c)
                    d_out = 0.036 if bossed else 0.024
                    d_in = 0.020 if bossed else 0.012
                    depth = d_in + d_out
                    xc = x_wall + side * ((d_out - d_in) * 0.5)
                    self._box(lit_b, (xc, yc, cur_z + bd * 0.5), (depth, rh, bd), palette[sh])
                    cur_z += bd + gap

        # Upper chimney breast above oak mantle (y in [2.21, 4.16])
        _panel_front(-2.34, 2.34, 2.21, 4.16, cols=6, rows=4, seed=1)
        # Lower chimney breast piers flanking firebox opening (x in [-2.34, -1.30] and [1.30, 2.34])
        _panel_front(-2.34, -1.30, 0.36, 1.89, cols=2, rows=3, seed=2)
        _panel_front(1.30, 2.34, 0.36, 1.89, cols=2, rows=3, seed=3)
        # Exposed West (-X) and East (+X) chimney return faces
        _panel_side(-1.0, 8.46, 9.42, 2.21, 4.16, cols=2, rows=4, seed=4)
        _panel_side(1.0, 8.46, 9.42, 2.21, 4.16, cols=2, rows=4, seed=5)
        _panel_side(-1.0, 8.46, 9.42, 0.36, 1.89, cols=2, rows=3, seed=6)
        _panel_side(1.0, 8.46, 9.42, 0.36, 1.89, cols=2, rows=3, seed=7)
        # Subtle stone paver blocks along the hearth apron front edge (z = 7.225)
        apron_pal = (
            (66, 68, 76),
            (76, 78, 86),
            (88, 90, 98),
            (82, 84, 92),
        )
        acols = 7
        au_span = 5.12 - gap * (acols - 1)
        abw = au_span / acols
        prev_sh = -1
        for c in range(acols):
            sh = _tone(9, 0, c, prev_sh)
            prev_sh = sh
            self._box(
                lit_b,
                (-2.56 + abw * 0.5 + c * (abw + gap), 0.16, 7.225 - 0.008),
                (abw, 0.25, 0.044),
                apron_pal[sh],
            )

    def _add_antler_trophy(self, lit_b: Entity, pos: tuple[float, float, float]) -> None:
        """Build a mounted Alpine moose trophy head with connected palmated antlers & cowbell."""
        x, y, z = pos
        oak_dark = (58, 36, 22)
        hide = (82, 54, 34)
        hide_dark = (56, 36, 24)
        antler_base = (168, 146, 110)
        antler_palm = (188, 166, 128)
        antler_tip = (206, 186, 150)
        brass = (204, 168, 72)

        def _seg(
            x0: float,
            y0: float,
            x1: float,
            y1: float,
            zc: float,
            thick: float,
            depth: float,
            rgb: tuple[int, int, int],
        ) -> None:
            dx, dy = x1 - x0, y1 - y0
            length = math.hypot(dx, dy) + thick * 0.45
            # Ursina rot_z maps local +X to (cos r, -sin r), so r = -atan2(dy, dx).
            rz = -math.degrees(math.atan2(dy, dx))
            self._box(lit_b, ((x0 + x1) * 0.5, (y0 + y1) * 0.5, zc), (length, thick, depth), rgb, rot=(0.0, 0.0, rz))

        # Carved wooden shield mount
        self._box(lit_b, (x, y, z), (1.18, 1.12, 0.14), oak_dark)
        self._box(lit_b, (x, y, z - 0.07), (0.94, 0.88, 0.06), (96, 62, 38))
        # Neck, head, broad moose snout & ears jutting South (-Z)
        self._box(lit_b, (x, y - 0.04, z - 0.28), (0.44, 0.48, 0.42), hide)
        self._box(lit_b, (x, y - 0.14, z - 0.62), (0.38, 0.34, 0.52), hide_dark)
        self._box(lit_b, (x, y - 0.24, z - 0.86), (0.32, 0.24, 0.22), (44, 28, 20))
        antler_z = z - 0.34
        for side in (-1.0, 1.0):
            # Ear tucked just below the antler pedicle (depth 0.10 -> clears base/head)
            self._box(lit_b, (x + side * 0.29, y + 0.07, antler_z), (0.20, 0.11, 0.100), hide, rot=(0, 0, side * 14))
            # Antler pedicle/burr emerging directly from skull crown (symmetric depth 0.128)
            px, py = x + side * 0.15, y + 0.16
            self._box(lit_b, (px, py, antler_z), (0.11, 0.11, 0.128), antler_base)
            # Continuous main beam sweeping outward and upward from the burr
            _seg(px, py, x + side * 0.46, y + 0.26, antler_z, 0.115, 0.128, antler_base)
            _seg(x + side * 0.44, y + 0.25, x + side * 0.74, y + 0.42, antler_z, 0.125, 0.128, antler_base)
            # Broad palmated moose paddle (depth 0.096 -> 0.016u inset per face from base)
            _seg(x + side * 0.56, y + 0.36, x + side * 0.94, y + 0.58, antler_z, 0.26, 0.096, antler_palm)
            _seg(x + side * 0.72, y + 0.50, x + side * 1.06, y + 0.72, antler_z, 0.22, 0.096, antler_palm)
            # Connected curving tines fanning cleanly out of the beam and palm (depth 0.068 -> 0.014u inset from palm)
            _seg(x + side * 0.36, y + 0.22, x + side * 0.44, y + 0.56, antler_z, 0.082, 0.068, antler_tip)  # brow tine
            _seg(x + side * 0.62, y + 0.46, x + side * 0.68, y + 0.88, antler_z, 0.086, 0.068, antler_tip)  # inner tine
            _seg(x + side * 0.84, y + 0.60, x + side * 0.98, y + 0.96, antler_z, 0.088, 0.068, antler_tip)  # mid tine
            _seg(x + side * 1.00, y + 0.68, x + side * 1.26, y + 0.92, antler_z, 0.082, 0.068, antler_tip)  # outer upper tine
            _seg(x + side * 1.00, y + 0.56, x + side * 1.28, y + 0.66, antler_z, 0.078, 0.068, antler_tip)  # outer spur
        # Hanging brass Alpine cowbell beneath the shield
        self._box(lit_b, (x, y - 0.66, z - 0.14), (0.20, 0.24, 0.18), brass)

    def _add_curio_shelf(
        self,
        lit_b: Entity,
        pos: tuple[float, float, float],
        facing: str,
        width: float,
        seed: int = 0,
        compact: bool = False,
    ) -> None:
        """Build a timber wall shelf crowded with steins, ceramic jugs, copper pots, books & leaning plates."""
        cx, cy, cz = pos
        if facing == "S":
            ux, uz, nx, nz = 1.0, 0.0, 0.0, -1.0
        elif facing == "N":
            ux, uz, nx, nz = -1.0, 0.0, 0.0, 1.0
        elif facing == "E":
            ux, uz, nx, nz = 0.0, -1.0, 1.0, 0.0
        else:  # "W"
            ux, uz, nx, nz = 0.0, 1.0, -1.0, 0.0

        def _sbox(u: float, y: float, d: float, su: float, sy: float, sd: float, rgb: tuple[int, int, int]) -> None:
            wx = cx + u * ux + d * nx
            wz = cz + u * uz + d * nz
            sx = su if abs(ux) > 0.5 else sd
            sz = su if abs(uz) > 0.5 else sd
            self._box(lit_b, (wx, cy + y, wz), (sx, sy, sz), rgb)

        oak_dark = (62, 40, 26)
        oak_mid = (104, 68, 42)
        shelf_d = 0.28 if compact else 0.34
        # Shelf plank + 2 support brackets
        _sbox(0.0, 0.0, shelf_d * 0.45, width, 0.08, shelf_d, oak_mid)
        for bx in (-width * 0.36, width * 0.36):
            _sbox(bx, -0.14, shelf_d * 0.32, 0.09, 0.22, shelf_d * 0.68, oak_dark)

        # Populate with varied old-world pub curios (steins, jugs, copper pots, books, leaning plates)
        curio_colors = (
            (172, 176, 184),  # pewter tankard
            (188, 118, 62),   # copper pot
            (218, 206, 182),  # stoneware beer stein
            (142, 46, 44),    # burgundy book/jug
            (52, 86, 142),    # cobalt ceramic vase
            (196, 158, 72),   # brass plate
            (78, 114, 72),    # green glass bottle
        )
        n_items = max(3, int(width / 0.52))
        step = (width - 0.32) / n_items
        for i in range(n_items):
            u = -((width - 0.32) * 0.5) + (i + 0.5) * step
            kind = (seed * 5 + i * 3) % 5
            col = curio_colors[(seed + i * 2) % len(curio_colors)]
            if kind == 0:  # Pewter/stoneware beer stein
                _sbox(u, 0.18, shelf_d * 0.48, 0.16, 0.28, 0.16, col)
                _sbox(u, 0.33, shelf_d * 0.48, 0.12, 0.05, 0.12, (164, 170, 180))
            elif kind == 1:  # Leaning decorative plate against the wall
                _sbox(u, 0.24, shelf_d * 0.18, 0.34, 0.36, 0.05, (198, 162, 74))
                _sbox(u, 0.24, shelf_d * 0.24, 0.22, 0.24, 0.04, col)
            elif kind == 2:  # Ceramic jug / amphora
                _sbox(u, 0.19, shelf_d * 0.46, 0.22, 0.30, 0.22, col)
                _sbox(u, 0.38, shelf_d * 0.46, 0.12, 0.12, 0.12, col)
            elif kind == 3:  # Stack of 3 pub ledgers/books
                for bk in range(3):
                    bc = curio_colors[(seed + i + bk) % len(curio_colors)]
                    _sbox(u + (bk - 1) * 0.09, 0.19, shelf_d * 0.46, 0.07, 0.30, 0.20, bc)
            else:  # Copper kettle / bowl
                _sbox(u, 0.14, shelf_d * 0.48, 0.26, 0.20, 0.24, (192, 118, 58))
                _sbox(u, 0.26, shelf_d * 0.48, 0.16, 0.05, 0.16, (214, 168, 76))

    def _add_wall_plate(
        self,
        lit_b: Entity,
        pos: tuple[float, float, float],
        facing: str,
        rgb: tuple[int, int, int],
    ) -> None:
        """Mount a decorative brass, pewter, or copper pub plate flush on a wall."""
        x, y, z = pos
        rim = tuple(max(16, int(c * 0.72)) for c in rgb)
        if facing in ("N", "S"):
            out = -0.025 if facing == "S" else 0.025
            self._box(lit_b, (x, y, z), (0.42, 0.42, 0.04), rim)
            self._box(lit_b, (x, y, z + out), (0.30, 0.30, 0.03), rgb)
        else:
            out = 0.025 if facing == "E" else -0.025
            self._box(lit_b, (x, y, z), (0.04, 0.42, 0.42), rim)
            self._box(lit_b, (x + out, y, z), (0.03, 0.30, 0.30), rgb)

    def _add_wall_sconce(
        self,
        lit_b: Entity,
        unlit_b: Entity,
        pos: tuple[float, float, float],
        facing: str,
    ) -> None:
        """Mount a warm brass & amber-shaded tavern wall sconce."""
        x, y, z = pos
        nx, nz = {"S": (0.0, -1.0), "N": (0.0, 1.0), "E": (1.0, 0.0), "W": (-1.0, 0.0)}[facing]
        iron = (48, 44, 42)
        brass = (198, 160, 72)
        glow = (255, 214, 114)
        self._box(lit_b, (x, y, z), (0.14, 0.26, 0.14), iron)
        self._box(lit_b, (x + nx * 0.14, y - 0.02, z + nz * 0.14), (0.10, 0.07, 0.10), brass)
        self._box(unlit_b, (x + nx * 0.18, y + 0.14, z + nz * 0.18), (0.20, 0.24, 0.20), glow, emissive=True)

    def _add_pub_garland(
        self,
        lit_b: Entity,
        pos: tuple[float, float, float],
        facing: str,
        width: float,
    ) -> None:
        """Drape cozy Alpine evergreen foliage garland along an upper timber beam."""
        cx, cy, cz = pos
        ux, uz = (1.0, 0.0) if facing in ("N", "S") else (0.0, 1.0)
        n_segs = max(5, int(width / 0.55))
        step = width / n_segs
        greens = ((36, 74, 42), (48, 92, 50), (30, 62, 36))
        for i in range(n_segs):
            t = (i + 0.5) / n_segs
            u = (t - 0.5) * width
            droop = -math.sin(t * math.pi) * 0.18
            col = greens[i % len(greens)]
            self._box(lit_b, (cx + u * ux, cy + droop, cz + u * uz), (0.34, 0.20, 0.26), col)
            if i % 3 == 1:
                # Subtle warm berry/ribbon accent tucked in the boughs
                self._box(lit_b, (cx + u * ux, cy + droop - 0.04, cz + u * uz), (0.10, 0.10, 0.28), (178, 42, 42))

    def _add_framed_painting(
        self,
        lit_b: Entity,
        pos: tuple[float, float, float],
        facing: str,
        theme: str,
        *,
        style: str = "oil",
        width: float = 1.70,
        height: float = 1.16,
    ) -> None:
        """Mount a Z-fighting-free framed artwork ('oil' or 'mosaic')."""
        mount_art_frame(
            lit_b,
            self.root,
            pos,
            facing,
            theme,
            style,
            width=width,
            height=height,
        )

    def _build_dynamic_doors(self) -> None:
        """Create hinged interactive 3D doors for all 6 upstairs guest rooms."""
        door_h = 2.58
        timber_panel = (112, 70, 42)
        timber_frame = (78, 48, 28)
        brass = (224, 184, 72)

        for d_idx, door in enumerate(self.data.doors):
            # Place hinge pivot on the left jamb (x - width/2) so door swings cleanly inward!
            hinge = Entity(
                parent=self.root,
                position=(door.x - door.width * 0.5 + 0.04, FLOOR2_Y, door.z),
            )
            w = door.width - 0.08
            # Recessed dark shadow core + vertical oak planks on both sides of the swinging room door
            Entity(
                parent=hinge,
                model="cube",
                position=(w * 0.5, door_h * 0.5, 0.0),
                scale=(w, door_h, 0.072),
                color=color.rgb32(52, 32, 18),
                shader=lit_with_shadows_shader,
            )
            stave_shades = (timber_panel, (124, 80, 48), (98, 62, 36), (118, 76, 44))
            n_st = 5
            st_span = w - 0.04
            st_pitch = st_span / float(n_st)
            for s_i in range(n_st):
                sx_c = 0.02 + (s_i + 0.5) * st_pitch
                sh_c = stave_shades[(d_idx * 3 + s_i * 5) % 4]
                st_dz = 0.118 if ((d_idx + s_i) % 3 == 1) else 0.104
                Entity(
                    parent=hinge,
                    model="cube",
                    position=(sx_c, door_h * 0.5, 0.0),
                    scale=(st_pitch - 0.018, door_h - 0.04, st_dz),
                    color=color.rgb32(*sh_c),
                    shader=lit_with_shadows_shader,
                )
            # Decorative proud horizontal cross-battens & iron strap hinges
            for ry in (0.45, 1.32, 2.20):
                Entity(
                    parent=hinge,
                    model="cube",
                    position=(w * 0.5, ry, 0.0),
                    scale=(w - 0.14, 0.13, 0.148),
                    color=color.rgb32(*timber_frame),
                    shader=lit_with_shadows_shader,
                )
            for hy_s in (0.45, 2.20):
                Entity(
                    parent=hinge,
                    model="cube",
                    position=(0.24, hy_s, 0.0),
                    scale=(0.40, 0.06, 0.172),
                    color=color.rgb32(44, 46, 54),
                    shader=lit_with_shadows_shader,
                )
            # Brass escutcheon & doorknob on both sides of the door
            Entity(
                parent=hinge,
                model="cube",
                position=(w - 0.24, 1.14, 0.0),
                scale=(0.14, 0.20, 0.156),
                color=color.rgb32(168, 134, 52),
                shader=lit_with_shadows_shader,
            )
            Entity(
                parent=hinge,
                model="cube",
                position=(w - 0.24, 1.12, 0.0),
                scale=(0.09, 0.09, 0.26),
                color=color.rgb32(*brass),
                shader=lit_with_shadows_shader,
            )
            batch_static_bucket(hinge, emissive=False, name="tavern_door_batch")
            self._door_pivots.append((door, hinge))

    def _build_dynamic_windows(self) -> None:
        """Create simulated exterior scenic windows with adjustable sliding curtains for all 6 rooms."""
        for win in self.data.windows:
            self._window_visuals.append(TavernWindowVisual(win, self.root))

    def _build_hearth_fire(self) -> None:
        """Layered, organic burning log fire inside the ground-floor North stone hearth:
        pulsing ember bed, 9 tapered licking flame tongues anchored in the logs, rising sparks,
        and a soft warm hearth-glow wash."""
        # 1. Pulsing glowing ember chunks nestled between the logs
        for ex, ey, ez, esx, esz, eph in (
            (-0.34, 0.42, 8.13, 0.34, 0.22, 0.0),
            (0.02, 0.44, 8.15, 0.42, 0.26, 1.9),
            (0.36, 0.42, 8.12, 0.32, 0.22, 3.6),
        ):
            emb = Entity(
                parent=self.root,
                model="cube",
                position=(ex, ey, ez),
                scale=(esx, 0.11, esz),
                color=color.rgb32(232, 74, 18),
                shader=unlit_shader,
                unlit=True,
            )
            self._hearth_embers.append((emb, eph))

        # 2. 9 tapered flame tongues rooted at gaps between the logs (base pivot so they stretch UP)
        # (x, base_y, z, width, height, depth, rgb, alpha, phase, speed)
        tongue_specs = (
            # Outer deep-orange flames licking around the back & flanks
            (-0.48, 0.48, 8.20, 0.26, 0.62, 0.20, (242, 92, 20), 192, 0.4, 1.05),
            (-0.22, 0.52, 8.22, 0.30, 0.86, 0.22, (246, 108, 24), 196, 1.7, 0.95),
            (0.04, 0.54, 8.23, 0.34, 0.98, 0.24, (244, 102, 22), 196, 0.0, 1.00),
            (0.30, 0.52, 8.21, 0.28, 0.80, 0.22, (248, 112, 26), 192, 2.9, 1.08),
            (0.50, 0.47, 8.19, 0.24, 0.56, 0.18, (238, 88, 20), 186, 4.1, 1.12),
            # Mid bright amber-gold tongues rising from the heart of the logs
            (-0.28, 0.50, 8.12, 0.22, 0.64, 0.18, (255, 166, 38), 218, 2.2, 1.18),
            (0.00, 0.52, 8.13, 0.26, 0.78, 0.20, (255, 178, 44), 224, 3.4, 1.10),
            (0.26, 0.50, 8.11, 0.21, 0.60, 0.18, (255, 162, 36), 216, 5.0, 1.22),
            # Hot luminous yellow-white inner core tongue
            (0.00, 0.49, 8.07, 0.18, 0.50, 0.14, (255, 238, 148), 245, 1.1, 1.28),
        )
        for fx, by, fz, w, h, d, rgb, alp, phase, spd in tongue_specs:
            piv = Entity(parent=self.root, position=(fx, by, fz))
            col = color.rgba32(rgb[0], rgb[1], rgb[2], alp)
            # Lower fuller belly of the flame tongue
            Entity(
                parent=piv,
                model="cube",
                position=(0.0, h * 0.32, 0.0),
                scale=(w, h * 0.64, d),
                color=col,
                shader=unlit_shader,
                unlit=True,
            )
            # Tapered upper licking tip
            Entity(
                parent=piv,
                model="cube",
                position=(0.0, h * 0.78, 0.0),
                scale=(w * 0.54, h * 0.44, d * 0.54),
                color=col,
                shader=unlit_shader,
                unlit=True,
            )
            self._hearth_flames.append((piv, w, h, phase, spd))

        # 3. 6 lightweight rising sparks drifting lazily up into the stone flue
        for s_i in range(6):
            sp = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.60, 8.10),
                scale=(0.036, 0.036, 0.036),
                color=color.rgb32(255, 206, 76),
                shader=unlit_shader,
                unlit=True,
            )
            self._hearth_sparks.append((sp, (s_i - 2.5) * 0.18, 8.10 + (s_i % 2) * 0.08, s_i * 0.17, 0.34 + (s_i % 3) * 0.09))

        # 4. Soft warm hearthlight glow haze radiating just out of the firebox
        self._hearth_glow = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.92, 7.82),
            scale=(2.35, 1.55, 0.95),
            color=color.rgba32(255, 148, 44, 24),
            shader=unlit_shader,
            unlit=True,
        )

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.ui_root.enabled = active
        if not active:
            for nv in self._npc_visuals:
                nv.set_ui_enabled(False)

    def destroy(self) -> None:
        """Destroy the tavern 3D root, NPC plates on camera.ui, and all dynamic visuals."""
        for nv in self._npc_visuals:
            nv.destroy_all()
        self._npc_visuals.clear()
        self._candle_flames.clear()
        self._hearth_embers.clear()
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.root is not None:
            release_static_mesh_buffers(self.root)
            destroy(self.root)
            self.root = None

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

        # Animate flickering votive candles, layered hearth flames, pulsing embers & rising sparks
        animate_candle_flames(self._candle_flames, time_s)
        for emb, eph in self._hearth_embers:
            pulse = 0.72 + 0.28 * math.sin(time_s * 3.1 + eph) + 0.12 * math.sin(time_s * 6.7 + eph * 1.4)
            emb.color = color.rgb32(
                min(255, int(218 * pulse + 30)),
                min(255, int(74 * pulse + 16)),
                min(255, int(18 * pulse + 6)),
            )
        for piv, _w, _h, phase, spd in self._hearth_flames:
            t = time_s * spd
            f1 = math.sin(t * 7.8 + phase)
            f2 = math.sin(t * 13.4 + phase * 1.6)
            f3 = math.cos(t * 4.5 + phase * 0.8)
            sy = 0.88 + 0.22 * f1 + 0.11 * f2
            sx = 1.0 - 0.10 * f1 + 0.06 * f3
            piv.scale = (sx, max(0.55, sy), sx)
            piv.rotation = (f3 * 7.0, f2 * 16.0, f1 * 9.5 + f3 * 4.5)
        for sp, bx, bz, off, spd in self._hearth_sparks:
            u = (time_s * spd + off) % 1.0
            sp.position = (
                bx + math.sin(time_s * 3.8 + off * 12.0) * (0.08 + u * 0.18),
                0.56 + u * 1.18,
                bz + math.cos(time_s * 3.1 + off * 9.0) * 0.06,
            )
            sc = 0.040 * max(0.0, 1.0 - u * u)
            sp.scale = (sc, sc, sc)
        if self._hearth_glow is not None:
            gp = 1.0 + 0.06 * math.sin(time_s * 6.8) + 0.03 * math.sin(time_s * 12.9)
            self._hearth_glow.scale = (2.35 * gp, 1.55 * gp, 0.95 * gp)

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
        if self._cat_visual is not None:
            self._cat_visual.update(time_s, 0.0, 0.0, show_ui=False)
