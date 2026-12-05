"""Reusable 3D Ursina renderer for stationary Townsfolk NPCs (Librarians, Town Clerics, etc.)."""
from __future__ import annotations

import math
import textwrap

from panda3d.core import Point2, Point3
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk import TownsfolkNPC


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


class TownsfolkVisual:
    """Blocky 3D stationary humanoid NPC in long robes (carrying a book or relic) with nameplate & speech bubble."""

    def __init__(self, npc: TownsfolkNPC, world_root: Entity, ui_root: Entity) -> None:
        self.npc = npc
        self.root = Entity(parent=world_root, position=(npc.x, npc.y, npc.z), rotation_y=npc.facing_deg)
        self.body_pivot = Entity(parent=self.root)

        robe = npc.robe_primary_rgb
        robe_dark = tuple(max(12, int(c * 0.74)) for c in robe)
        accent = npc.robe_accent_rgb
        skin = npc.skin_rgb
        hair = npc.hair_rgb
        hair_dark = tuple(max(10, int(c * 0.78)) for c in hair)
        boot = (46, 34, 28)

        def part(pos, sc, rgb, par=None, rot=(0.0, 0.0, 0.0)) -> Entity:
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        # Boots peeking out under long floor-length robe hem
        part((-0.14, 0.07, 0.04), (0.15, 0.14, 0.24), boot)
        part((0.14, 0.07, 0.04), (0.15, 0.14, 0.24), boot)

        # Long flared scholar/cleric robe skirt + lower trim band
        part((0.0, 0.42, 0.0), (0.56, 0.62, 0.38), robe)
        part((0.0, 0.14, 0.0), (0.60, 0.09, 0.42), accent)
        # Upper torso robe + sash/belt + draped scholarly stole
        part((0.0, 0.94, 0.0), (0.48, 0.46, 0.30), robe)
        part((0.0, 0.72, 0.0), (0.51, 0.09, 0.33), robe_dark)
        part((0.0, 0.72, 0.17), (0.11, 0.10, 0.04), accent)
        # Vertical stole lapels draping down front & back
        part((-0.14, 0.86, 0.155), (0.09, 0.64, 0.03), accent)
        part((0.14, 0.86, 0.155), (0.09, 0.64, 0.03), accent)
        part((0.0, 1.15, 0.0), (0.52, 0.08, 0.32), robe_dark)

        # Left robed arm (relaxed at side with cuffed sleeve)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.32, 1.08, 0.0))
        part((0.0, -0.20, 0.0), (0.16, 0.42, 0.18), robe, par=self.arm_l)
        part((0.0, -0.40, 0.0), (0.18, 0.08, 0.20), accent, par=self.arm_l)
        part((0.0, -0.49, 0.02), (0.11, 0.11, 0.11), skin, par=self.arm_l)

        # Right robed arm (bent slightly forward when carrying a book or holy scepter!)
        self.arm_r = Entity(
            parent=self.body_pivot,
            position=(0.32, 1.08, 0.0),
            rotation=(
                (-36.0, 0.0, 0.0)
                if npc.held_item == "book"
                else ((-24.0, 0.0, 0.0) if npc.held_item == "scepter" else (0.0, 0.0, 0.0))
            ),
        )
        part((0.0, -0.20, 0.0), (0.16, 0.42, 0.18), robe, par=self.arm_r)
        part((0.0, -0.40, 0.0), (0.18, 0.08, 0.20), accent, par=self.arm_r)
        part((0.0, -0.49, 0.02), (0.11, 0.11, 0.11), skin, par=self.arm_r)

        if npc.held_item == "book":
            # Thick bound tome carried in the right hand (cover + cream parchment pages + gold clasp)
            book_piv = Entity(parent=self.arm_r, position=(-0.02, -0.52, 0.15), rotation=(24.0, -14.0, 8.0))
            part((0.0, 0.0, 0.0), (0.28, 0.09, 0.34), npc.book_rgb, par=book_piv)
            part((0.02, 0.0, 0.0), (0.24, 0.065, 0.30), (242, 232, 204), par=book_piv)
            part((-0.135, 0.0, 0.0), (0.035, 0.095, 0.345), (214, 174, 72), par=book_piv)
        elif npc.held_item == "scepter":
            # Gilded Holy Scepter with glowing pale-blue sanctuary cross finial
            scep_piv = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.14), rotation=(28.0, 0.0, 0.0))
            gold = (224, 186, 78)
            gold_dark = (168, 134, 52)
            part((0.0, 0.28, 0.0), (0.065, 1.18, 0.065), gold_dark, par=scep_piv)
            part((0.0, 0.78, 0.0), (0.13, 0.10, 0.13), gold, par=scep_piv)
            # Glowing blue-white holy cross finial
            Entity(
                parent=scep_piv,
                model="cube",
                position=(0.0, 0.98, 0.0),
                scale=(0.085, 0.32, 0.085),
                color=color.rgb32(136, 212, 255),
                shader=unlit_shader,
                unlit=True,
            )
            Entity(
                parent=scep_piv,
                model="cube",
                position=(0.0, 1.00, 0.0),
                scale=(0.24, 0.085, 0.085),
                color=color.rgb32(226, 246, 255),
                shader=unlit_shader,
                unlit=True,
            )

        # Head + eyes + distinct hairstyle
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        part((0.0, 0.19, 0.0), (0.38, 0.38, 0.38), skin, par=self.head_pivot)
        part((-0.09, 0.21, 0.195), (0.055, 0.055, 0.02), (24, 22, 28), par=self.head_pivot)
        part((0.09, 0.21, 0.195), (0.055, 0.055, 0.02), (24, 22, 28), par=self.head_pivot)

        # Hair top cap + style-specific silhouette
        part((0.0, 0.37, -0.01), (0.42, 0.12, 0.42), hair, par=self.head_pivot)
        part((0.0, 0.21, -0.195), (0.41, 0.32, 0.07), hair, par=self.head_pivot)
        if npc.hair_style == "bun":
            # Neat librarian bun at back + soft side framing
            part((0.0, 0.30, -0.27), (0.20, 0.20, 0.16), hair_dark, par=self.head_pivot)
            part((-0.195, 0.23, 0.04), (0.05, 0.24, 0.24), hair, par=self.head_pivot)
            part((0.195, 0.23, 0.04), (0.05, 0.24, 0.24), hair, par=self.head_pivot)
        elif npc.hair_style == "shoulder":
            # Flowing shoulder-length hair framing both cheeks & back
            part((-0.205, 0.12, -0.02), (0.07, 0.42, 0.28), hair, par=self.head_pivot)
            part((0.205, 0.12, -0.02), (0.07, 0.42, 0.28), hair, par=self.head_pivot)
            part((0.0, 0.04, -0.20), (0.40, 0.26, 0.08), hair_dark, par=self.head_pivot)
        elif npc.hair_style == "braid":
            # Side-parted bangs + long braided tail draped down the back
            part((-0.09, 0.33, 0.185), (0.22, 0.08, 0.06), hair, par=self.head_pivot)
            part((-0.195, 0.22, 0.02), (0.06, 0.26, 0.24), hair, par=self.head_pivot)
            part((0.195, 0.22, 0.02), (0.06, 0.26, 0.24), hair, par=self.head_pivot)
            part((0.0, 0.02, -0.235), (0.12, 0.36, 0.10), hair_dark, par=self.head_pivot)
            part((0.0, -0.14, -0.235), (0.09, 0.10, 0.09), accent, par=self.head_pivot)
        else:  # "parted"
            part((-0.195, 0.26, 0.0), (0.05, 0.18, 0.34), hair, par=self.head_pivot)
            part((0.195, 0.26, 0.0), (0.05, 0.18, 0.34), hair, par=self.head_pivot)
            part((0.06, 0.34, 0.185), (0.26, 0.07, 0.06), hair_dark, par=self.head_pivot)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(npc.x, npc.y + 0.03, npc.z),
            scale=(0.74, 0.025, 0.74),
            color=color.rgba32(12, 14, 22, 96),
            shader=unlit_shader,
            unlit=True,
        )

        # Crisp screen-space nameplate + wrapped speech bubble
        self.name_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.18, 0.024), color=color.rgba32(16, 20, 32, 185), enabled=False),
            6,
        )
        self.name_text = _ui_layer(
            Text(
                parent=ui_root,
                text=npc.name,
                origin=(0, 0),
                scale=0.58,
                color=color.rgb32(246, 232, 198),
                use_tags=False,
                enabled=False,
            ),
            7,
        )
        tw_n = float(getattr(self.name_text, "width", 0.0)) * float(self.name_text.scale_x)
        th_n = float(getattr(self.name_text, "height", 0.0)) * float(self.name_text.scale_y)
        self.name_bg.scale = (max(0.11, tw_n + 0.022), max(0.022, th_n + 0.010))

        self.bubble_bg = _ui_layer(
            Entity(parent=ui_root, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 235), enabled=False),
            8,
        )
        self.bubble_text = _ui_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.56,
                color=color.rgb32(28, 24, 22),
                use_tags=False,
                enabled=False,
            ),
            9,
        )
        self._last_bubble: str = ""
        self._phase: float = (hash(npc.npc_id) % 100) * 0.06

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

    def update(self, time_s: float, show_ui: bool) -> None:
        npc = self.npc
        # Subtle stationary breathing & gentle scholarly head glance
        self.body_pivot.y = math.sin(time_s * 1.6 + self._phase) * 0.016
        self.head_pivot.rotation_y = math.sin(time_s * 0.75 + self._phase) * 10.0

        if not show_ui:
            self.set_ui_enabled(False)
            return

        ui_pos = _world_to_ui(Vec3(npc.x, npc.y + 1.98, npc.z))
        if ui_pos is None:
            self.set_ui_enabled(False)
            return

        ux, uy = ui_pos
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
                self.bubble_bg.scale = (max(0.14, tw + 0.028), max(0.032, th + 0.016))
            by = uy + 0.024 + float(self.bubble_bg.scale_y) * 0.5
            self.bubble_bg.position = (ux, by, 0.0)
            self.bubble_text.position = (ux, by, 0.0)
            self.bubble_bg.enabled = True
            self.bubble_text.enabled = True
        else:
            self.bubble_bg.enabled = False
            self.bubble_text.enabled = False
