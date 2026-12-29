"""Reusable 3D Ursina renderer for stationary Townsfolk NPCs (Librarians, Town Clerics, etc.)."""
from __future__ import annotations

import math
import textwrap

from panda3d.core import Point2, Point3
from ui.world_plate import PlateGroup, anchor_plate, make_plate, plate_layer  # noqa: F401
from ursina import Entity, Text, Vec3, camera, color, destroy, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk import EYE_SCLERA_RGB, TownsfolkNPC, resolve_eye_rgb
from assets.monsters.visuals._common import _world_to_ui


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


# Clan pelts as (coat, markings, pale underside): tiger-like, hyena-like, ironhorn shag, lion-like.
PELTS: dict[str, tuple[tuple[int, int, int], ...]] = {
    "stripes": ((204, 118, 40), (38, 26, 22), (232, 212, 178)),
    "spots": ((190, 154, 100), (58, 38, 26), (166, 112, 62)),
    "shag": ((94, 66, 46), (62, 42, 30), (140, 108, 80)),
    "tawny": ((190, 140, 76), (112, 68, 34), (226, 198, 142)),
}


class TownsfolkVisual:
    """Blocky 3D stationary humanoid NPC in long robes (carrying a book or relic) with nameplate & speech bubble."""

    def __init__(self, npc: TownsfolkNPC, world_root: Entity, ui_root: Entity) -> None:
        """Build a townsperson's robed rig and their nameplate and speech bubble."""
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

        self._juggle: list[tuple[Entity, float, float]] = []
        self._bells: list[Entity] = []
        if npc.role == "swamp_hag":
            self._build_swamp_hag(npc, part)
        elif npc.role == "jester":
            self._build_jester(npc, part)
        elif npc.role == "necromancer":
            self._build_necromancer(npc, part)
        elif npc.role == "clanfolk":
            self._build_clanfolk(npc, part)
        elif npc.role == "dwarf_miner":
            self._build_dwarf_miner(npc, part)
        else:
            # Boots peeking out under long floor-length robe hem
            part((-0.14, 0.07, 0.04), (0.15, 0.14, 0.24), boot)
            part((0.14, 0.07, 0.04), (0.15, 0.14, 0.24), boot)

            # Long flared scholar/cleric robe skirt + lower trim band
            part((0.0, 0.42, 0.0), (0.56, 0.62, 0.38), robe)
            part((0.0, 0.14, 0.0), (0.60, 0.09, 0.42), accent)
            # Upper torso robe + sash/belt + draped scholarly stole
            part((0.0, 0.94, 0.0), (0.48, 0.46, 0.30), robe)
            # Sash: clearly proud (>=0.03u) of both the flared skirt (±0.19) and the upper torso (±0.15) in X/Z
            # so the waist band never co-planes with skirt/buckle faces at the hips (front AND back).
            part((0.0, 0.74, 0.0), (0.62, 0.09, 0.45), robe_dark)
            part((0.0, 0.74, 0.24), (0.11, 0.066, 0.04), accent)
            # Vertical stole lapels draping down front (>=0.015u proud of torso & neck collar)
            part((-0.14, 0.84, 0.16), (0.09, 0.60, 0.03), accent)
            part((0.14, 0.84, 0.16), (0.09, 0.60, 0.03), accent)
            part((0.0, 1.15, 0.0), (0.52, 0.08, 0.32), robe_dark)

            # Left robed arm (spaced cleanly outside torso ±0.24 to prevent shoulder Z-fighting)
            self.arm_l = Entity(parent=self.body_pivot, position=(-0.345, 1.08, 0.0))
            part((0.0, -0.20, 0.0), (0.16, 0.42, 0.18), robe, par=self.arm_l)
            part((0.0, -0.40, 0.0), (0.18, 0.08, 0.20), accent, par=self.arm_l)
            part((0.0, -0.49, 0.02), (0.11, 0.11, 0.11), skin, par=self.arm_l)

            # Right robed arm (bent slightly forward when carrying a book, scepter, or lantern!)
            self.arm_r = Entity(
                parent=self.body_pivot,
                position=(0.345, 1.08, 0.0),
                rotation=(
                    (-36.0, 0.0, 0.0)
                    if npc.held_item == "book"
                    else ((-24.0, 0.0, 0.0) if npc.held_item in ("scepter", "lantern") else (0.0, 0.0, 0.0))
                ),
            )
            part((0.0, -0.20, 0.0), (0.16, 0.42, 0.18), robe, par=self.arm_r)
            part((0.0, -0.40, 0.0), (0.18, 0.08, 0.20), accent, par=self.arm_r)
            part((0.0, -0.49, 0.02), (0.11, 0.11, 0.11), skin, par=self.arm_r)

            if npc.held_item == "book":
                # Thick bound tome carried in the right hand (cover + cream parchment pages + gold clasp)
                book_piv = Entity(parent=self.arm_r, position=(-0.02, -0.52, 0.15), rotation=(24.0, -14.0, 8.0))
                part((0.0, 0.0, 0.0), (0.28, 0.09, 0.34), npc.book_rgb, par=book_piv)
                part((0.04, 0.0, 0.0), (0.27, 0.066, 0.30), (242, 232, 204), par=book_piv)  # fore-edge 0.03u proud of cover
                part((-0.135, 0.0, 0.0), (0.045, 0.115, 0.38), (214, 174, 72), par=book_piv)  # spine clasp wraps the cover
            elif npc.held_item == "scepter":
                # Gilded Holy Scepter with glowing pale-blue sanctuary cross finial
                scep_piv = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.14), rotation=(28.0, 0.0, 0.0))
                gold = (224, 186, 78)
                gold_dark = (168, 134, 52)
                part((0.0, 0.28, 0.0), (0.065, 1.18, 0.065), gold_dark, par=scep_piv)
                part((0.0, 0.78, 0.0), (0.13, 0.10, 0.13), gold, par=scep_piv)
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
                    scale=(0.24, 0.085, 0.072),
                    color=color.rgb32(226, 246, 255),
                    shader=unlit_shader,
                    unlit=True,
                )
            elif npc.held_item == "lantern":
                # Lamplighter's crooked iron pole with a warm glowing amber marsh lantern!
                lpiv = Entity(parent=self.arm_r, position=(0.0, -0.42, 0.14), rotation=(24.0, 0.0, 0.0))
                iron = (56, 60, 68)
                part((0.0, 0.42, 0.0), (0.065, 1.56, 0.065), iron, par=lpiv)
                part((0.0, 1.18, 0.14), (0.06, 0.06, 0.32), iron, par=lpiv)
                part((0.0, 1.04, 0.28), (0.20, 0.06, 0.20), iron, par=lpiv)
                part((0.0, 0.74, 0.28), (0.20, 0.06, 0.20), iron, par=lpiv)
                Entity(
                    parent=lpiv,
                    model="cube",
                    position=(0.0, 0.89, 0.28),
                    scale=(0.16, 0.24, 0.16),
                    color=color.rgb32(255, 206, 86),
                    shader=unlit_shader,
                    unlit=True,
                )

            # Head + expressive eyes (white sclera, natural iris, subtle brows) + distinct hairstyle
            self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
            part((0.0, 0.19, 0.0), (0.38, 0.38, 0.38), skin, par=self.head_pivot)
            eye_rgb = resolve_eye_rgb(npc.npc_id, npc.eye_rgb)
            for sgn in (-1.0, 1.0):
                part((sgn * 0.092, 0.21, 0.197), (0.078, 0.060, 0.018), EYE_SCLERA_RGB, par=self.head_pivot)
                part((sgn * 0.090, 0.21, 0.211), (0.044, 0.042, 0.014), eye_rgb, par=self.head_pivot)
                part((sgn * 0.092, 0.268, 0.197), (0.084, 0.024, 0.018), hair_dark, par=self.head_pivot)

            # Hair top cap + style-specific silhouette
            part((0.0, 0.37, -0.01), (0.42, 0.12, 0.42), hair, par=self.head_pivot)
            part((0.0, 0.21, -0.195), (0.41, 0.32, 0.07), hair, par=self.head_pivot)
            if npc.hair_style == "bun":
                part((0.0, 0.30, -0.27), (0.20, 0.20, 0.16), hair_dark, par=self.head_pivot)
                part((-0.195, 0.23, 0.04), (0.05, 0.24, 0.24), hair, par=self.head_pivot)
                part((0.195, 0.23, 0.04), (0.05, 0.24, 0.24), hair, par=self.head_pivot)
            elif npc.hair_style == "shoulder":
                part((-0.205, 0.16, -0.02), (0.07, 0.38, 0.28), hair, par=self.head_pivot)
                part((0.205, 0.16, -0.02), (0.07, 0.38, 0.28), hair, par=self.head_pivot)
                part((0.0, 0.04, -0.215), (0.36, 0.26, 0.08), hair_dark, par=self.head_pivot)
            elif npc.hair_style == "braid":
                part((-0.09, 0.33, 0.185), (0.22, 0.08, 0.06), hair, par=self.head_pivot)
                part((-0.195, 0.22, 0.02), (0.06, 0.26, 0.24), hair, par=self.head_pivot)
                part((0.195, 0.22, 0.02), (0.06, 0.26, 0.24), hair, par=self.head_pivot)
                part((0.0, 0.02, -0.235), (0.12, 0.36, 0.10), hair_dark, par=self.head_pivot)
                part((0.0, -0.14, -0.235), (0.15, 0.10, 0.13), accent, par=self.head_pivot)
            else:  # "parted"
                part((-0.195, 0.26, 0.0), (0.05, 0.18, 0.34), hair, par=self.head_pivot)
                part((0.195, 0.26, 0.0), (0.05, 0.18, 0.34), hair, par=self.head_pivot)
                part((0.04, 0.33, 0.205), (0.26, 0.07, 0.06), hair_dark, par=self.head_pivot)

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
        self.plate = make_plate()
        if hasattr(ui_root, "add_plate"):
            ui_root.add_plate(self.plate)
        self.name_bg = plate_layer(
            Entity(parent=self.plate, model="quad", scale=(0.18, 0.024), color=color.rgba32(16, 20, 32, 185), enabled=False),
            6,
        )
        self.name_text = plate_layer(
            Text(
                parent=self.plate,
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

        self.bubble_bg = plate_layer(
            Entity(parent=self.plate, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 235), enabled=False),
            8,
        )
        self.bubble_text = plate_layer(
            Text(
                parent=self.plate,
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
        from world.mesh_utils import batch_rig_static_bones

        batch_rig_static_bones(self)

    def set_ui_enabled(self, vis: bool) -> None:
        if not vis:
            if self.name_bg.enabled:
                self.name_bg.enabled = False
            if self.name_text.enabled:
                self.name_text.enabled = False
            if self.bubble_bg.enabled:
                self.bubble_bg.enabled = False
            if self.bubble_text.enabled:
                self.bubble_text.enabled = False

    def _build_swamp_hag(self, npc: TownsfolkNPC, part) -> None:
        """Eccentric swamp hag derived from SeaHagVisual with sea-life dialed back and replaced
        by spotted crimson toadstools, hanging Spanish moss, herb pouches, and a mossy lantern stave."""
        skin = npc.skin_rgb
        skin_shad = (170, 138, 108)
        coat = npc.robe_primary_rgb      # Mossy swamp-olive witch coat
        skirt_dk = (48, 38, 44)
        shawl = (76, 84, 68)             # Weathered sage-moss shawl
        moss_lt = (94, 134, 78)          # Draped Spanish moss tendrils
        sash = (118, 64, 42)             # Earthy leather herb sash
        boot = (44, 34, 28)
        hair_straw = npc.hair_rgb
        hair_dark = (122, 114, 88)
        hat_col = (34, 38, 32)
        toad_red = (204, 48, 42)         # Spotted crimson toadstool cap
        toad_spot = (244, 236, 212)      # Cream toadstool spots & stalks
        vial_green = (86, 242, 132)      # Glowing emerald swamp-brew vial
        wood = (92, 68, 44)

        # Boots + flared layered swamp skirt + hunched upper coat & sage shawl
        part((-0.14, 0.08, 0.04), (0.16, 0.16, 0.24), boot)
        part((0.14, 0.08, 0.04), (0.16, 0.16, 0.24), boot)
        part((0.0, 0.42, 0.0), (0.58, 0.42, 0.42), coat)
        part((0.0, 0.22, 0.0), (0.64, 0.14, 0.46), skirt_dk)
        part((0.0, 0.90, 0.0), (0.46, 0.56, 0.30), coat)
        part((0.0, 1.16, -0.09), (0.56, 0.24, 0.36), shawl, rot=(10.0, 0.0, 0.0))
        part((-0.25, 0.94, 0.05), (0.12, 0.44, 0.22), shawl, rot=(0.0, 0.0, 6.0))
        part((0.25, 0.94, 0.05), (0.12, 0.44, 0.22), shawl, rot=(0.0, 0.0, -6.0))
        # Soft Spanish moss drapes & spotted toadstool cluster on left shoulder
        part((-0.305, 0.88, 0.12), (0.07, 0.34, 0.06), moss_lt, rot=(5.0, 0.0, 6.0))
        part((0.305, 0.84, 0.10), (0.07, 0.30, 0.06), moss_lt, rot=(4.0, 0.0, -6.0))
        part((-0.24, 1.24, 0.02), (0.06, 0.12, 0.06), toad_spot)
        part((-0.24, 1.32, 0.02), (0.16, 0.08, 0.16), toad_red)
        part((-0.20, 1.36, 0.06), (0.04, 0.03, 0.04), toad_spot)
        # Leather herb sash + glowing emerald potion vial at waist
        part((0.0, 0.665, 0.0), (0.50, 0.13, 0.34), sash)
        part((-0.26, 0.56, 0.15), (0.12, 0.12, 0.10), (112, 82, 52))  # Dried herb pouch
        Entity(
            parent=self.body_pivot,
            model="cube",
            position=(0.24, 0.55, 0.15),
            scale=(0.085, 0.13, 0.085),
            color=color.rgb32(*vial_green),
            shader=unlit_shader,
            unlit=True,
        )

        # Left arm + right arm holding crooked mossy toadstool-and-lantern stave
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.31, 1.06, 0.0))
        part((0.0, -0.20, 0.0), (0.14, 0.42, 0.16), coat, par=self.arm_l)
        part((0.0, -0.46, 0.02), (0.10, 0.10, 0.10), skin, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.31, 1.06, 0.0), rotation=(-22.0, 0.0, 0.0))
        part((0.0, -0.20, 0.0), (0.14, 0.42, 0.16), coat, par=self.arm_r)
        part((0.0, -0.46, 0.02), (0.10, 0.10, 0.10), skin, par=self.arm_r)
        spiv = Entity(parent=self.arm_r, position=(0.05, -0.42, 0.14), rotation=(22.0, 0.0, 0.0))
        part((0.0, 0.30, 0.0), (0.07, 1.40, 0.07), wood, par=spiv)
        part((0.0, 0.98, 0.10), (0.07, 0.07, 0.24), wood, par=spiv, rot=(14.0, 0.0, 0.0))
        # Tiny toadstool growing from staff crook + warm emerald-amber marsh lantern
        part((-0.05, 1.04, 0.02), (0.13, 0.06, 0.13), toad_red, par=spiv)
        Entity(
            parent=spiv,
            model="cube",
            position=(0.0, 0.88, 0.20),
            scale=(0.15, 0.20, 0.15),
            color=color.rgb32(142, 244, 152),
            shader=unlit_shader,
            unlit=True,
        )

        # Hunched witch head (crooked nose, bright amber-gold eyes, scraggly straw-gray locks)
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.22, 0.07))
        part((0.0, 0.20, 0.0), (0.38, 0.38, 0.36), skin, par=self.head_pivot)
        part((0.0, 0.03, 0.06), (0.18, 0.09, 0.16), skin_shad, par=self.head_pivot)
        part((0.0, 0.18, 0.21), (0.08, 0.14, 0.13), skin_shad, par=self.head_pivot, rot=(20.0, 0.0, 0.0))
        for sx in (-0.09, 0.09):
            Entity(
                parent=self.head_pivot,
                model="cube",
                position=(sx, 0.23, 0.19),
                scale=(0.07, 0.06, 0.025),
                color=color.rgb32(252, 206, 84),
                shader=unlit_shader,
                unlit=True,
            )
        part((0.0, 0.12, -0.17), (0.40, 0.50, 0.12), hair_dark, par=self.head_pivot)
        part((-0.215, 0.04, 0.03), (0.07, 0.54, 0.09), hair_straw, par=self.head_pivot, rot=(5.0, 0.0, 4.0))
        part((0.215, 0.04, 0.03), (0.07, 0.54, 0.09), hair_straw, par=self.head_pivot, rot=(5.0, 0.0, -4.0))

        # Crooked pointed swamp-witch hat adorned with spotted crimson toadstools!
        part((0.0, 0.40, 0.0), (0.68, 0.06, 0.64), hat_col, par=self.head_pivot, rot=(-4.0, 0.0, 3.0))
        part((0.0, 0.56, -0.02), (0.42, 0.28, 0.40), hat_col, par=self.head_pivot, rot=(-6.0, 0.0, 5.0))
        part((0.04, 0.78, -0.06), (0.28, 0.26, 0.28), hat_col, par=self.head_pivot, rot=(-12.0, 0.0, 12.0))
        part((0.12, 0.96, -0.12), (0.14, 0.22, 0.14), hat_col, par=self.head_pivot, rot=(-20.0, 0.0, 22.0))
        # Spotted toadstool duo perched on hat brim
        part((0.20, 0.47, 0.18), (0.06, 0.10, 0.06), toad_spot, par=self.head_pivot)
        part((0.20, 0.54, 0.18), (0.18, 0.08, 0.18), toad_red, par=self.head_pivot)
        part((0.24, 0.58, 0.22), (0.045, 0.03, 0.045), toad_spot, par=self.head_pivot)
        part((0.16, 0.58, 0.15), (0.04, 0.03, 0.04), toad_spot, par=self.head_pivot)
        part((-0.18, 0.46, 0.20), (0.05, 0.08, 0.05), toad_spot, par=self.head_pivot)
        part((-0.18, 0.51, 0.20), (0.12, 0.06, 0.12), (228, 146, 52), par=self.head_pivot)

    def _build_clanfolk(self, npc: TownsfolkNPC, part) -> None:
        """Bare head and arms for the heat, and an animal pelt worn in one of three cuts (`npc.pelt_cut`):
        "drape" over one shoulder, "cape" across both, or an open "vest". `npc.pelt` picks the animal."""
        base, mark, belly = PELTS[npc.pelt]
        hide, skin, hair = npc.robe_primary_rgb, npc.skin_rgb, npc.hair_rgb
        hair_dark = tuple(max(10, int(c * 0.78)) for c in hair)
        leather, bone = (78, 52, 36), (232, 224, 202)
        cut = npc.pelt_cut

        def marks(cx, cy, z, w, h):
            """The animal's markings on the face at depth `z` of a panel centred at (cx, cy), just proud of it."""
            out = 1.0 if z > 0 else -1.0

            def mark_box(fx, fy, sw, sh, rgb, roll=0.0, lift=0.008):
                part((cx + fx * w, cy + fy * h, z + out * lift), (sw, sh, 0.016), rgb, rot=(0.0, 0.0, roll))

            if npc.pelt == "stripes":  # tapered bands running in from both flanks, never meeting
                for side in (-1.0, 1.0):
                    for i, fy in enumerate((0.32, 0.04, -0.26)):
                        fy += 0.07 if side > 0 else 0.0
                        mark_box(side * 0.37, fy, w * 0.26, 0.050, mark, roll=side * (14.0 + 6 * i))
                        mark_box(side * 0.17, fy - 0.05, w * 0.20, 0.026, mark, roll=side * (26.0 + 6 * i), lift=0.010)
            elif npc.pelt == "spots":  # broken rosettes: a dark ring with a warm centre, and loose flecks between
                for i, (fx, fy) in enumerate(((-0.30, 0.28), (0.16, 0.30), (-0.06, 0.00), (0.31, -0.08), (-0.31, -0.26), (0.10, -0.32))):
                    size = 0.082 - 0.012 * (i % 3)
                    mark_box(fx, fy, size, size * 0.85, mark, roll=20.0 * i)
                    mark_box(fx, fy, size * 0.40, size * 0.36, belly, roll=20.0 * i, lift=0.014)
                for fx, fy in ((-0.05, 0.36), (0.36, 0.18), (-0.36, 0.02), (0.14, -0.10), (-0.10, -0.20), (0.34, -0.34)):
                    mark_box(fx, fy, 0.030, 0.030, mark, roll=45.0)
            else:  # "shag" and "tawny": locks of hair hanging in staggered rows
                heavy = npc.pelt == "shag"
                for i in range(12 if heavy else 8):
                    fx = (i % 4 - 1.5) * 0.23 + (0.08 if (i // 4) % 2 else -0.03)
                    fy = 0.30 - (0.28 if heavy else 0.40) * (i // 4)
                    rgb = (mark, base, belly)[i % 3] if heavy else (belly, mark)[i % 2]
                    mark_box(fx, fy, w * (0.13 if heavy else 0.035), h * (0.30 if heavy else 0.18), rgb,
                             roll=(i % 3 - 1) * 9.0, lift=0.008 + 0.004 * (i % 2))

        def fringe(cy, half_w, half_d, drop):
            """A ragged fur edge: uneven tufts hanging all round a hem."""
            tones = (base, mark, base, belly) if npc.pelt != "tawny" else (base, belly, base, base)
            for i in range(6):
                x = -half_w + (i + 0.5) * half_w / 3.0
                for sgn in (-1.0, 1.0):
                    n = i + (2 if sgn < 0 else 0)
                    part((x, cy - drop * (0.3 + 0.25 * (n % 3)), sgn * half_d), (half_w / 3.6, drop, 0.045),
                         tones[n % 4], rot=(0.0, 0.0, (n % 3 - 1) * 14.0))

        for sx in (-0.14, 0.14):
            part((sx, 0.05, 0.03), (0.17, 0.10, 0.26), leather)  # moccasin
            part((sx, 0.22, 0.0), (0.14, 0.26, 0.16), skin)  # bare shin
            part((sx, 0.19, 0.0), (0.16, 0.035, 0.18), leather)  # lacing
            part((sx, 0.36, 0.0), (0.17, 0.06, 0.19), base)  # fur garter

        # Pelt kilt with a ragged edge: legs of the skin hang as points.
        part((0.0, 0.62, 0.0), (0.54, 0.34, 0.36), base)
        for i, x in enumerate((-0.21, -0.07, 0.07, 0.21)):
            drop = 0.16 if i in (0, 3) else 0.08
            part((x, 0.45 - drop * 0.5, 0.0), (0.11, drop, 0.33), mark if npc.pelt == "shag" and i % 2 else base)
        fringe(0.47, 0.27, 0.172, 0.10)
        marks(0.0, 0.62, 0.18, 0.54, 0.34)
        marks(0.0, 0.62, -0.18, 0.54, 0.34)
        part((0.0, 0.80, 0.0), (0.57, 0.07, 0.39), leather)  # belt
        part((0.0, 0.80, 0.205), (0.09, 0.08, 0.03), bone)
        part((0.0, 0.58, -0.24), (0.09, 0.34, 0.08), base, rot=(18.0, 0.0, 0.0))  # the tail, left on
        part((0.0, 0.40, -0.30), (0.11, 0.12, 0.10), mark)

        if cut == "vest":
            part((0.0, 1.00, -0.01), (0.46, 0.34, 0.26), skin)
            for sgn in (-1.0, 1.0):
                part((sgn * 0.17, 1.00, 0.0), (0.16, 0.37, 0.32), base)
                part((sgn * 0.095, 1.00, 0.165), (0.035, 0.37, 0.025), belly)  # turned edge
            part((0.0, 1.00, -0.15), (0.20, 0.37, 0.04), base)
            marks(0.0, 1.00, -0.17, 0.50, 0.37)
            part((0.0, 1.10, 0.15), (0.13, 0.03, 0.02), leather)  # tie
        else:
            part((0.0, 1.00, 0.0), (0.46, 0.34, 0.28), skin if cut == "drape" else hide)

        if cut == "drape":  # one whole pelt slung from the left shoulder, the right left bare
            part((-0.09, 0.97, 0.0), (0.31, 0.32, 0.33), base)
            part((0.10, 0.90, 0.0), (0.27, 0.16, 0.32), base)
            marks(-0.05, 0.95, 0.166, 0.34, 0.30)
            marks(-0.05, 0.95, -0.166, 0.34, 0.30)
            part((-0.20, 1.17, 0.0), (0.26, 0.11, 0.38), base)  # the knot of the shoulder
            for z in (0.20, -0.20):  # forepaws hanging from it, front and back
                part((-0.22, 1.02, z), (0.09, 0.24, 0.05), base)
                part((-0.22, 0.88, z), (0.11, 0.07, 0.07), mark)
        elif cut == "cape":  # across both shoulders, falling to the knees behind
            part((0.0, 1.17, -0.02), (0.68, 0.12, 0.40), base)
            part((0.0, 0.82, -0.235), (0.58, 0.66, 0.06), base)
            marks(0.0, 0.82, -0.265, 0.58, 0.66)
            for sgn in (-1.0, 1.0):
                part((sgn * 0.19, 1.00, 0.19), (0.10, 0.30, 0.05), base)  # forelegs crossed on the chest
                part((sgn * 0.19, 0.83, 0.20), (0.11, 0.07, 0.06), mark)
            part((0.0, 1.11, 0.20), (0.10, 0.08, 0.05), bone)  # claw clasp

        if cut != "vest":  # the animal's own head rides the left shoulder, so there is no mistaking the skin
            hx = -0.30
            part((hx, 1.25, 0.05), (0.22, 0.15, 0.21), base)
            part((hx, 1.215, 0.20), (0.13, 0.09, 0.10), belly)  # muzzle
            part((hx, 1.248, 0.258), (0.055, 0.035, 0.022), leather)  # nose
            for sgn in (-1.0, 1.0):
                part((hx + sgn * 0.085, 1.355, 0.02), (0.06, 0.085, 0.04), mark, rot=(0.0, 0.0, sgn * 16.0))  # ear
                part((hx + sgn * 0.055, 1.275, 0.158), (0.042, 0.016, 0.012), leather)  # closed eye
                part((hx + sgn * 0.045, 1.165, 0.232), (0.020, 0.050, 0.020), bone)  # fang
        if npc.pelt == "tawny" and cut != "vest":  # a lion keeps its mane
            for i in range(7):
                x = -0.27 + i * 0.09
                for z in (0.185, -0.205):
                    part((x, 1.11 - 0.035 * (i % 2), z + 0.008 * (i % 2)), (0.10, 0.17, 0.07),
                         mark if i % 3 else (152, 102, 52), rot=(0.0, 0.0, (i - 3) * 7.0))

        self.arm_l = Entity(parent=self.body_pivot, position=(-0.335, 1.08, 0.0))
        self.arm_r = Entity(parent=self.body_pivot, position=(0.335, 1.08, 0.0))
        for arm in (self.arm_l, self.arm_r):
            part((0.0, -0.20, 0.0), (0.13, 0.42, 0.15), skin, par=arm)
            part((0.0, -0.36, 0.0), (0.155, 0.11, 0.175), base, par=arm)  # fur bracer
            part((0.0, -0.47, 0.02), (0.11, 0.11, 0.11), skin, par=arm)

        # Bare head: a full head of hair, a leather headband and bone ornaments.
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        part((0.0, 0.19, 0.0), (0.38, 0.38, 0.38), skin, par=self.head_pivot)
        eye_rgb = resolve_eye_rgb(npc.npc_id, npc.eye_rgb)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.092, 0.20, 0.197), (0.078, 0.060, 0.018), EYE_SCLERA_RGB, par=self.head_pivot)
            part((sgn * 0.090, 0.20, 0.211), (0.044, 0.042, 0.014), eye_rgb, par=self.head_pivot)
        part((0.0, 0.39, -0.01), (0.43, 0.12, 0.43), hair, par=self.head_pivot)
        part((0.0, 0.23, -0.20), (0.42, 0.32, 0.07), hair, par=self.head_pivot)
        part((0.0, 0.31, 0.0), (0.45, 0.04, 0.46), leather, par=self.head_pivot)  # headband
        part((0.0, 0.31, 0.24), (0.06, 0.07, 0.03), bone, par=self.head_pivot)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.20, 0.23, -0.01), (0.05, 0.22, 0.36), hair, par=self.head_pivot)
        if npc.hair_style == "bun":
            part((0.0, 0.50, -0.06), (0.20, 0.16, 0.20), hair_dark, par=self.head_pivot)
            part((0.0, 0.50, -0.06), (0.34, 0.035, 0.035), bone, par=self.head_pivot, rot=(0.0, 20.0, 18.0))
        elif npc.hair_style == "braid":
            for sgn in (-1.0, 1.0):
                part((sgn * 0.215, 0.02, 0.10), (0.085, 0.30, 0.09), hair_dark, par=self.head_pivot)
                part((sgn * 0.215, -0.15, 0.10), (0.10, 0.05, 0.10), bone, par=self.head_pivot)
        elif npc.hair_style == "shoulder":
            part((0.0, 0.05, -0.22), (0.40, 0.30, 0.08), hair_dark, par=self.head_pivot)
            part((0.13, 0.50, -0.12), (0.035, 0.24, 0.07), mark, par=self.head_pivot, rot=(-25.0, 0.0, 12.0))  # feather

    def _build_dwarf_miner(self, npc: TownsfolkNPC, part) -> None:
        """Stout, braid-bearded dwarf in a leather vest and headlamp helmet, pickaxe in the right hand."""
        tunic, leather, skin, beard = npc.robe_primary_rgb, npc.robe_accent_rgb, npc.skin_rgb, npc.hair_rgb
        beard_shade = tuple(int(c * 0.76) for c in beard)
        nose = tuple(int(c * 0.9) for c in skin)
        boot, steel, tip = (58, 42, 32), (176, 186, 200), (218, 228, 240)

        def glow(pos, sc, rgb, par) -> Entity:
            return Entity(parent=par, model="cube", position=pos, scale=sc, color=color.rgb32(*rgb), shader=unlit_shader, unlit=True)

        # Short, sturdy legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.42, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.42, 0.0))
        for leg in (self.leg_l, self.leg_r):
            part((0.0, -0.18, 0.0), (0.18, 0.34, 0.20), tunic, par=leg)
            part((0.0, -0.36, 0.04), (0.20, 0.14, 0.26), boot, par=leg)

        # Barrel torso, leather vest and brass-buckled belt
        part((0.0, 0.72, 0.0), (0.58, 0.56, 0.34), tunic)
        part((0.0, 0.72, 0.02), (0.52, 0.50, 0.36), leather)
        part((0.0, 0.48, 0.0), (0.60, 0.12, 0.38), boot)
        part((0.0, 0.48, 0.195), (0.14, 0.10, 0.04), (224, 178, 66))

        self.arm_l = Entity(parent=self.body_pivot, position=(-0.385, 0.92, 0.0))
        self.arm_r = Entity(parent=self.body_pivot, position=(0.385, 0.92, 0.0), rotation=(-14.0, 0.0, 0.0))
        for arm in (self.arm_l, self.arm_r):
            part((0.0, -0.20, 0.0), (0.185, 0.40, 0.185), tunic, par=arm)
            part((0.0, -0.40, 0.02), (0.16, 0.14, 0.165), skin, par=arm)

        # Pickaxe: oak handle, forged collar and a curved two-point head
        self.pickaxe_pivot = Entity(parent=self.arm_r, position=(0.0, -0.38, 0.16), rotation=(42.0, 0.0, 0.0))
        pick = self.pickaxe_pivot
        part((0.0, 0.18, 0.0), (0.07, 0.92, 0.07), (128, 82, 46), par=pick)
        part((0.0, 0.58, 0.0), (0.12, 0.14, 0.16), steel, par=pick)
        part((0.0, 0.58, 0.22), (0.08, 0.10, 0.34), steel, par=pick, rot=(14.0, 0.0, 0.0))
        part((0.0, 0.53, 0.40), (0.054, 0.08, 0.16), tip, par=pick, rot=(28.0, 0.0, 0.0))
        part((0.0, 0.58, -0.22), (0.08, 0.10, 0.32), steel, par=pick, rot=(-14.0, 0.0, 0.0))
        part((0.0, 0.53, -0.38), (0.054, 0.08, 0.14), tip, par=pick, rot=(-26.0, 0.0, 0.0))

        # Head, braided beard and an iron helmet with a lit headlamp
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.04, 0.0))
        head = self.head_pivot
        part((0.0, 0.20, 0.0), (0.42, 0.38, 0.40), skin, par=head)
        part((0.0, 0.17, 0.235), (0.10, 0.09, 0.08), nose, par=head)
        part((0.0, 0.08, 0.215), (0.35, 0.11, 0.09), beard, par=head)
        part((0.0, -0.10, 0.20), (0.38, 0.27, 0.10), beard, par=head)
        part((0.0, -0.28, 0.18), (0.28, 0.18, 0.09), beard_shade, par=head)
        part((0.0, 0.38, 0.0), (0.48, 0.18, 0.46), (118, 126, 140), par=head)
        part((0.0, 0.30, 0.02), (0.54, 0.08, 0.52), (86, 94, 108), par=head)
        glow((0.0, 0.38, 0.255), (0.16, 0.12, 0.08), (255, 224, 108), head)
        for ex in (-0.10, 0.10):
            glow((ex, 0.23, 0.212), (0.06, 0.06, 0.03), (42, 34, 28), head)

    def _build_jester(self, npc: TownsfolkNPC, part) -> None:
        """Wandering jester-minstrel: harlequin motley tunic, striped hose, curled shoes, belled two-horn cap, a ruff,
        face paint, a satchel of far-off curios and three juggled balls that orbit his raised hand."""
        skin = npc.skin_rgb
        red = npc.robe_primary_rgb          # motley left half
        gold = npc.robe_accent_rgb          # motley right half and bells
        teal = npc.hair_rgb                 # cap + diamond paint + hose
        cream = (246, 238, 214)
        plum = (86, 40, 96)
        shoe = (60, 34, 76)

        # Striped hose (left teal, right cream) + curled-toe shoes (stepped proud in X and -Z of legs)
        part((-0.13, 0.30, 0.0), (0.17, 0.52, 0.19), teal)
        part((0.13, 0.30, 0.0), (0.17, 0.52, 0.19), cream)
        part((-0.13, 0.07, 0.05), (0.205, 0.14, 0.32), shoe)
        part((0.13, 0.07, 0.05), (0.205, 0.14, 0.32), shoe)
        part((-0.13, 0.14, 0.24), (0.09, 0.07, 0.10), gold, rot=(-30.0, 0.0, 0.0))
        part((0.13, 0.14, 0.24), (0.09, 0.07, 0.10), gold, rot=(-30.0, 0.0, 0.0))
        # Motley tunic: left half red, right half gold (butt cleanly at x=0, zero overlap), plum belt, scalloped hem
        part((-0.12, 0.84, 0.0), (0.24, 0.60, 0.32), red)
        part((0.12, 0.84, 0.0), (0.24, 0.60, 0.32), gold)
        part((0.0, 0.57, 0.0), (0.54, 0.11, 0.36), plum)
        part((0.0, 0.57, 0.19), (0.12, 0.07, 0.03), gold)
        for i, tx in enumerate((-0.20, -0.07, 0.07, 0.20)):
            part((tx, 0.50, 0.0), (0.12, 0.14, 0.34 if i < 2 else 0.314), red if i < 2 else gold, rot=(0.0, 0.0, 45.0))
        # Ruff collar of cream and teal points
        part((0.0, 1.17, 0.0), (0.52, 0.09, 0.40), cream)
        for sx in (-0.2, -0.07, 0.07, 0.2):
            part((sx, 1.15, 0.20), (0.07, 0.10, 0.03), teal)
        # Satchel of curios: feather, a rolled map and a glint (bottom clear of plum belt -Y)
        part((0.30, 0.64, -0.10), (0.18, 0.22, 0.26), (120, 74, 52))
        part((0.30, 0.81, -0.10), (0.04, 0.22, 0.03), (96, 220, 168), rot=(0.0, 0.0, -14.0))
        part((0.30, 0.57, -0.10), (0.20, 0.06, 0.28), gold)
        part((0.30, 0.74, -0.24), (0.14, 0.05, 0.05), (220, 220, 232), rot=(0.0, 0.0, 20.0))

        # Arms: left waves low, right raised, juggling
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.34, 1.08, 0.0))
        part((0.0, -0.20, 0.0), (0.15, 0.42, 0.17), red, par=self.arm_l)
        part((0.0, -0.40, 0.0), (0.17, 0.07, 0.19), gold, par=self.arm_l)
        part((0.0, -0.48, 0.02), (0.11, 0.11, 0.11), cream, par=self.arm_l)
        self.arm_r = Entity(parent=self.body_pivot, position=(0.34, 1.08, 0.0), rotation=(-128.0, 0.0, -8.0))
        part((0.0, -0.20, 0.0), (0.15, 0.42, 0.17), gold, par=self.arm_r)
        part((0.0, -0.40, 0.0), (0.17, 0.07, 0.19), red, par=self.arm_r)
        part((0.0, -0.48, 0.02), (0.11, 0.11, 0.11), cream, par=self.arm_r)
        for k, (rgb, ph) in enumerate(((red, 0.0), (teal, 2.09), (gold, 4.19))):
            rad = 0.20 + 0.04 * k
            ball = Entity(
                parent=self.body_pivot, model="cube", scale=(0.12, 0.12, 0.12),
                position=(0.34 + math.cos(ph) * (0.16 + rad), 1.72 + abs(math.sin(ph)) * 0.34, 0.12 + math.sin(ph) * 0.10),
                color=color.rgb32(*rgb), shader=unlit_shader, unlit=True,
            )
            self._juggle.append((ball, ph, rad))

        # Head: painted face, teal diamond framing left eye, expressive sclera+iris eyes, grin, belled cap
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.24, 0.0))
        part((0.0, 0.19, 0.0), (0.38, 0.38, 0.38), skin, par=self.head_pivot)
        part((-0.09, 0.22, 0.197), (0.12, 0.12, 0.012), teal, par=self.head_pivot, rot=(0.0, 0.0, 45.0))
        eye_rgb = resolve_eye_rgb(npc.npc_id, npc.eye_rgb)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.092, 0.22, 0.209), (0.076, 0.058, 0.016), EYE_SCLERA_RGB, par=self.head_pivot)
            part((sgn * 0.090, 0.22, 0.222), (0.044, 0.040, 0.014), eye_rgb, par=self.head_pivot)
        part((0.0, 0.08, 0.196), (0.16, 0.04, 0.02), (176, 40, 64), par=self.head_pivot)
        part((0.0, 0.14, 0.2), (0.05, 0.05, 0.03), (236, 120, 110), par=self.head_pivot)
        part((0.0, 0.34, 0.0), (0.42, 0.10, 0.42), plum, par=self.head_pivot)
        part((-0.20, 0.44, 0.0), (0.12, 0.20, 0.20), red, par=self.head_pivot, rot=(0.0, 0.0, 22.0))
        part((-0.30, 0.58, 0.0), (0.10, 0.18, 0.16), red, par=self.head_pivot, rot=(0.0, 0.0, 42.0))
        part((0.20, 0.44, 0.0), (0.12, 0.20, 0.20), gold, par=self.head_pivot, rot=(0.0, 0.0, -22.0))
        part((0.30, 0.58, 0.0), (0.10, 0.18, 0.16), gold, par=self.head_pivot, rot=(0.0, 0.0, -42.0))
        part((0.0, 0.50, -0.02), (0.14, 0.24, 0.22), teal, par=self.head_pivot)
        part((0.0, 0.66, -0.02), (0.10, 0.16, 0.16), teal, par=self.head_pivot, rot=(14.0, 0.0, 0.0))
        for bx, by, bgc in ((-0.36, 0.69, gold), (0.36, 0.69, red), (0.0, 0.78, gold)):
            bell = Entity(
                parent=self.head_pivot, model="cube", position=(bx, by, 0.0), scale=(0.08, 0.08, 0.08),
                color=color.rgb32(*bgc), shader=unlit_shader, unlit=True,
            )
            self._bells.append(bell)
        # Shaggy teal side-locks
        part((-0.205, 0.14, -0.02), (0.06, 0.24, 0.26), teal, par=self.head_pivot)
        part((0.205, 0.14, -0.02), (0.06, 0.24, 0.26), teal, par=self.head_pivot)

    def _build_necromancer(self, npc: TownsfolkNPC, part) -> None:
        """Exiled necromancer on Fennick's proportions, with no wizard hat: pallid, hollow-eyed, unsmiling,
        in grave-dark robes with bone trinkets. `hair_style` is "streaked" | "hood" | "cropped"."""
        robe = npc.robe_primary_rgb
        robe_dk = tuple(max(10, int(c * 0.70)) for c in robe)
        accent = npc.robe_accent_rgb
        skin = npc.skin_rgb
        skin_shad = (160, 156, 166)
        socket = (82, 68, 92)
        hair = npc.hair_rgb
        bone = (214, 208, 188)
        boot = (34, 28, 30)

        def glow(pos, sc, rgb, par=None) -> Entity:
            return Entity(
                parent=par or self.body_pivot, model="cube", position=pos, scale=sc,
                color=color.rgb32(*rgb), shader=unlit_shader, unlit=True,
            )

        for sx in (-0.15, 0.15):
            part((sx, 0.10, 0.03), (0.215, 0.16, 0.29), boot)
            part((sx, 0.32, 0.0), (0.19, 0.36, 0.21), robe_dk)
        part((0.0, 0.48, 0.0), (0.62, 0.46, 0.42), robe)
        part((0.0, 0.268, 0.0), (0.65, 0.06, 0.45), accent)
        part((0.0, 0.47, 0.222), (0.13, 0.40, 0.024), accent)
        part((0.0, 0.94, 0.0), (0.56, 0.70, 0.36), robe)
        part((0.0, 0.95, 0.192), (0.12, 0.44, 0.024), accent)
        part((0.0, 0.69, 0.0), (0.66, 0.08, 0.48), robe_dk)
        part((0.0, 0.69, 0.255), (0.10, 0.10, 0.03), bone)
        part((0.0, 1.24, 0.0), (0.72, 0.16, 0.50), robe_dk)
        part((0.0, 0.82, -0.235), (0.58, 0.92, 0.06), robe_dk)
        # Skull charm and a sickly vial at the belt
        part((0.22, 0.545, 0.245), (0.11, 0.11, 0.07), bone)
        for ex in (-0.026, 0.026):
            part((0.22 + ex, 0.555, 0.285), (0.03, 0.03, 0.014), boot)
        glow((-0.22, 0.545, 0.25), (0.075, 0.12, 0.075), (128, 244, 164))

        self.arm_l = Entity(parent=self.body_pivot, position=(-0.41, 1.15, 0.0))
        r_pitch = {"grimoire": -36.0, "grave_lantern": -24.0, "skull_staff": -18.0}.get(npc.held_item, 0.0)
        self.arm_r = Entity(parent=self.body_pivot, position=(0.41, 1.15, 0.0), rotation=(r_pitch, 0.0, 0.0))
        for arm in (self.arm_l, self.arm_r):
            part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), robe, par=arm)
            part((0.0, -0.38, 0.0), (0.20, 0.12, 0.22), accent, par=arm)
            part((0.0, -0.47, 0.04), (0.15, 0.13, 0.17), skin, par=arm)

        if npc.held_item == "skull_staff":
            piv = Entity(parent=self.arm_r, position=(0.0, -0.47, 0.12), rotation=(18.0, 0.0, 0.0))
            part((0.0, 0.30, 0.0), (0.065, 1.50, 0.065), (58, 46, 44), par=piv)
            part((0.0, 1.15, 0.0), (0.20, 0.18, 0.18), bone, par=piv)
            part((0.0, 1.045, 0.01), (0.13, 0.05, 0.14), bone, par=piv)
            for ex in (-0.05, 0.05):
                glow((ex, 1.16, 0.092), (0.045, 0.045, 0.02), (176, 112, 236), par=piv)
        elif npc.held_item == "grave_lantern":
            piv = Entity(parent=self.arm_r, position=(0.0, -0.42, 0.14), rotation=(24.0, 0.0, 0.0))
            iron = (44, 46, 56)
            part((0.0, 0.34, 0.0), (0.065, 1.40, 0.065), iron, par=piv)
            part((0.0, 1.02, 0.14), (0.05, 0.05, 0.32), iron, par=piv)
            part((0.0, 0.90, 0.28), (0.20, 0.06, 0.20), iron, par=piv)
            part((0.0, 0.62, 0.28), (0.20, 0.06, 0.20), iron, par=piv)
            glow((0.0, 0.76, 0.28), (0.15, 0.22, 0.15), (128, 244, 164), par=piv)
        elif npc.held_item == "grimoire":
            piv = Entity(parent=self.arm_r, position=(-0.02, -0.52, 0.15), rotation=(24.0, -14.0, 8.0))
            part((0.0, 0.0, 0.0), (0.28, 0.09, 0.34), npc.book_rgb, par=piv)
            part((0.04, 0.0, 0.0), (0.27, 0.066, 0.30), (188, 176, 150), par=piv)
            part((-0.135, 0.0, 0.0), (0.045, 0.115, 0.38), accent, par=piv)
            glow((0.0, 0.052, 0.0), (0.09, 0.022, 0.09), (176, 112, 236), par=piv)

        # Head: pallid, sunken eyes, hollow cheeks, a flat mouth
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.32, 0.0))
        head = self.head_pivot
        part((0.0, 0.21, 0.0), (0.42, 0.38, 0.40), skin, par=head)
        eye_rgb = resolve_eye_rgb(npc.npc_id, npc.eye_rgb)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.092, 0.232, 0.206), (0.11, 0.085, 0.016), socket, par=head)
            part((sgn * 0.092, 0.228, 0.220), (0.068, 0.036, 0.018), (222, 222, 228), par=head)
            part((sgn * 0.090, 0.228, 0.230), (0.030, 0.020, 0.014), eye_rgb, par=head)
            part((sgn * 0.148, 0.115, 0.206), (0.07, 0.085, 0.012), skin_shad, par=head)
        part((0.0, 0.165, 0.228), (0.055, 0.09, 0.055), skin_shad, par=head)
        part((0.0, 0.09, 0.207), (0.11, 0.022, 0.014), (112, 76, 92), par=head)

        if npc.hair_style == "hood":
            part((0.0, 0.42, -0.02), (0.50, 0.07, 0.52), robe, par=head)
            for sx in (-0.235, 0.235):
                part((sx, 0.21, -0.03), (0.05, 0.42, 0.42), robe, par=head)
            part((0.0, 0.21, -0.232), (0.42, 0.42, 0.05), robe, par=head)
            part((0.06, 0.362, 0.196), (0.22, 0.05, 0.03), hair, par=head)
        elif npc.hair_style == "streaked":
            part((0.0, 0.40, -0.01), (0.45, 0.09, 0.44), hair, par=head)
            part((0.0, 0.19, -0.212), (0.44, 0.40, 0.05), hair, par=head)
            for sx in (-0.22, 0.22):
                part((sx, 0.18, -0.03), (0.05, 0.42, 0.28), hair, par=head)
            part((0.09, 0.415, 0.02), (0.08, 0.09, 0.47), (206, 204, 214), par=head)  # white streak
        else:  # "cropped"
            part((0.0, 0.40, -0.025), (0.45, 0.07, 0.41), hair, par=head)
            part((0.0, 0.25, -0.21), (0.45, 0.28, 0.04), hair, par=head)
            for sx in (-0.215, 0.215):
                part((sx, 0.29, -0.03), (0.04, 0.16, 0.30), hair, par=head)

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.plate)
        destroy(self.name_bg)
        destroy(self.name_text)
        destroy(self.bubble_bg)
        destroy(self.bubble_text)

    def update(self, time_s: float, show_ui: bool) -> None:
        npc = self.npc
        # Subtle stationary breathing & gentle scholarly head glance
        self.body_pivot.y = math.sin(time_s * 1.6 + self._phase) * 0.016
        self.head_pivot.rotation_y = math.sin(time_s * 0.75 + self._phase) * 10.0
        if npc.role == "necromancer":  # head bowed, slow to look up
            self.head_pivot.rotation_x = 8.0
            self.head_pivot.rotation_y = math.sin(time_s * 0.35 + self._phase) * 6.0
        if npc.role == "dwarf_miner":
            sway = math.sin(time_s * 2.2 + self._phase) * 2.4
            self.arm_l.rotation_x = -34.0 if npc.seated else sway
            self.arm_r.rotation_x = -34.0 if npc.seated else -14.0 - sway
            self.leg_l.rotation_x = self.leg_r.rotation_x = -84.0 if npc.seated else 0.0
            if self.pickaxe_pivot.enabled == npc.seated:
                self.pickaxe_pivot.enabled = not npc.seated
        if self._juggle:
            # Jester: three balls arc between the raised hand and the air; belled cap jingles; a jaunty sway.
            self.body_pivot.rotation_z = math.sin(time_s * 2.2 + self._phase) * 2.5
            self.head_pivot.rotation_z = math.sin(time_s * 3.1 + self._phase) * 5.0
            for ball, ph, rad in self._juggle:
                a = time_s * 3.4 + ph
                ball.position = (0.34 + math.cos(a) * (0.16 + rad), 1.72 + abs(math.sin(a)) * 0.34, 0.12 + math.sin(a) * 0.10)
            for i, bell in enumerate(self._bells):
                bell.rotation_z = math.sin(time_s * 7.0 + i) * 25.0

        if not show_ui:
            self.set_ui_enabled(False)
            return

        ui_pos = anchor_plate(self.plate, Vec3(npc.x, npc.y + (1.85 if npc.role == "dwarf_miner" else 1.98), npc.z))
        if ui_pos is None:
            self.set_ui_enabled(False)
            return

        ux, uy = ui_pos
        self.name_bg.position = (ux, uy, 0.0)
        self.name_text.position = (ux, uy, 0.0)
        if not self.name_bg.enabled:
            self.name_bg.enabled = True
        if not self.name_text.enabled:
            self.name_text.enabled = True

        if False and npc.chat_text and time_s < npc.chat_until:  # bubbles removed; chat window only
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
            if not self.bubble_bg.enabled:
                self.bubble_bg.enabled = True
            if not self.bubble_text.enabled:
                self.bubble_text.enabled = True
        else:
            if self.bubble_bg.enabled:
                self.bubble_bg.enabled = False
            if self.bubble_text.enabled:
                self.bubble_text.enabled = False
