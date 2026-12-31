"""Ursina 3D visuals for simulated MMO explorers, fishing rods/bobbers, screen-space
nameplates, floating overhead speech bubbles, and the cozy bottom-left MMO chat feed.
"""
from __future__ import annotations

import math
import textwrap

from panda3d.core import Point2, Point3
from ui.world_plate import PlateGroup, anchor_plate, make_plate, plate_layer  # noqa: F401
from ui.theme import wrap_to_width
from ui.theme import ThemedText
from ursina import Entity, Text, Vec3, camera, color, destroy, held_keys, mouse, scene, window
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.fishing_visuals import create_fish_entity, layout_line_segments, make_line_segments
from assets.npcs.explorer_gear import armor_palette, gear_for_handle
from assets.npcs.mmo_sim import (
    MMOSimulator,
    SimulatedPlayer,
    cycle_chat_mode,
    slice_chat_window,
    wrap_all_chat_messages,
)
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton
from assets.monsters.visuals._common import _world_to_ui


def _dim(rgb, f: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * f))) for c in rgb)  # type: ignore[return-value]


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


_CHAT_LAYER: int = -30         # the chat box lies under the action bar, which in turn lies under every window


def _chat_layer(ent: Entity, order: int) -> Entity:
    return _ui_layer(ent, order + _CHAT_LAYER)


def _set_enabled(ent: Entity, vis: bool) -> None:
    if ent.enabled != vis:
        ent.enabled = vis


WANDERER_SPAWN_RANGE: float = 66.0
WANDERER_DESPAWN_RANGE: float = 92.0
WANDERER_STREAM_PERIOD: float = 0.5
CARD_BACK_RGBS: tuple[tuple[int, int, int], ...] = ((196, 62, 54), (58, 104, 186))  # the two players' cards


_HAFT, _HAFT_WRAP = (138, 92, 52), (92, 60, 38)
_TOOL_IRON, _TOOL_STEEL, _TOOL_EDGE = (84, 90, 102), (136, 144, 158), (206, 214, 224)
# tool -> `(position, size, rgb, rotation)` boxes: grip at the origin, haft along +Z, working end down (-Y)
WORK_TOOL_PARTS: dict[str, tuple] = {
    "pickaxe": (
        ((0.0, 0.0, 0.26), (0.056, 0.064, 0.86), _HAFT, (0.0, 0.0, 0.0)),
        ((0.0, 0.0, 0.02), (0.076, 0.084, 0.24), _HAFT_WRAP, (0.0, 0.0, 0.0)),
        ((0.0, 0.0, 0.62), (0.104, 0.16, 0.13), _TOOL_IRON, (0.0, 0.0, 0.0)),
        *(p for s in (-1.0, 1.0) for p in (                     # two arms that taper and curve back to a point
            ((0.0, s * 0.16, 0.612), (0.080, 0.20, 0.092), _TOOL_STEEL, (-s * 10.0, 0.0, 0.0)),
            ((0.0, s * 0.31, 0.570), (0.062, 0.17, 0.070), _TOOL_STEEL, (-s * 24.0, 0.0, 0.0)),
            ((0.0, s * 0.425, 0.500), (0.040, 0.15, 0.046), _TOOL_EDGE, (-s * 38.0, 0.0, 0.0)),
        )),
    ),
    "hatchet": (
        ((0.0, 0.0, 0.18), (0.054, 0.070, 0.66), _HAFT, (0.0, 0.0, 0.0)),
        ((0.0, 0.0, -0.10), (0.072, 0.096, 0.12), _HAFT_WRAP, (0.0, 0.0, 0.0)),
        ((0.0, 0.02, 0.42), (0.100, 0.17, 0.12), _TOOL_IRON, (0.0, 0.0, 0.0)),      # eye and poll
        ((0.0, -0.12, 0.42), (0.074, 0.13, 0.15), _TOOL_STEEL, (0.0, 0.0, 0.0)),    # one blade, flaring to its edge
        ((0.0, -0.21, 0.41), (0.052, 0.10, 0.23), _TOOL_STEEL, (0.0, 0.0, 0.0)),
        ((0.0, -0.275, 0.40), (0.028, 0.06, 0.30), _TOOL_EDGE, (0.0, 0.0, 0.0)),
    ),
    "hammer": (
        ((0.0, 0.0, 0.16), (0.054, 0.064, 0.58), _HAFT, (0.0, 0.0, 0.0)),
        ((0.0, 0.0, 0.40), (0.120, 0.24, 0.12), _TOOL_IRON, (0.0, 0.0, 0.0)),
        ((0.0, -0.14, 0.40), (0.145, 0.07, 0.145), _TOOL_STEEL, (0.0, 0.0, 0.0)),
    ),
}


class WandererVisual:
    """3D articulated explorer rig + fishing rod/bobber + crisp screen-space nameplate & speech bubble."""

    def _name_label(self) -> str:
        """Nameplate text: handle, earned epithet (`core/explorer_careers.py`) and level."""
        prof = self.sp.profile
        level = self.gear.char_level if self.gear is not None else prof.fishing_level
        title = f", {self.sp.epithet}" if self.sp.epithet else ""
        return f"{prof.handle}{title} [Lv.{level}]"

    def __init__(self, sim_player: SimulatedPlayer, world_root: Entity, ui_root: Entity) -> None:
        """Build one explorer's rig (limbs, clothing or catalog gear, sitting pose), nameplate and speech bubble."""
        self.sp = sim_player
        self._ui_root = ui_root
        self._world_root = world_root
        self._card_root = None       # crate + cards, built only while hosting a game
        self._card_ents: list = []
        prof = sim_player.profile
        # Real catalog gear (head/chest/legs/weapon/shield) replaces the legacy hat + outfit silhouettes.
        self.gear = getattr(sim_player, "gear", None) or gear_for_handle(prof.handle)
        geared = self.gear is not None
        self._gear_parts: list = []
        self._weapon_parts: list = []
        self._gear_rev: int = -1
        self._weapons_visible: bool = True
        self._tip_fx = None

        self.root = Entity(parent=world_root)
        self.body_pivot = Entity(parent=self.root)

        def part(pos, sc, rgb, par=None, rot=(0.0, 0.0, 0.0)):
            return Entity(
                parent=par or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        self._part = part

        # Articulated legs & arms (custom trousers/boots per explorer!)
        pants_rgb = getattr(prof, "pants_rgb", (48, 56, 78))
        boot_rgb = (max(0, pants_rgb[0] - 18), max(0, pants_rgb[1] - 18), max(0, pants_rgb[2] - 18))
        self._pants_ents: list = []
        self._boot_ents: list = []
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.14, 0.50, 0.0))
        self._pants_ents.append(part((0, -0.20, 0), (0.20, 0.40, 0.22), pants_rgb, par=self.leg_l))
        self._boot_ents.append(part((0, -0.44, 0.02), (0.23, 0.12, 0.29), boot_rgb, par=self.leg_l))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.14, 0.50, 0.0))
        self._pants_ents.append(part((0, -0.20, 0), (0.20, 0.40, 0.22), pants_rgb, par=self.leg_r))
        self._boot_ents.append(part((0, -0.44, 0.02), (0.23, 0.12, 0.29), boot_rgb, par=self.leg_r))

        # Cross-legged sitting rig for smooth 1.0s `/sit` animations on simulated explorers
        self._sit_legs_root = Entity(parent=self.body_pivot, enabled=False)
        for l_pos, l_sc, l_ry in (
            ((-0.22, 0.44, 0.14), (0.20, 0.18, 0.40), -42.0),
            ((0.22, 0.44, 0.14), (0.20, 0.18, 0.40), 42.0),
            ((-0.03, 0.415, 0.28), (0.40, 0.16, 0.17), 22.0),
            ((0.03, 0.445, 0.30), (0.40, 0.16, 0.17), -22.0),
        ):
            self._pants_ents.append(Entity(
                parent=self._sit_legs_root,
                model="cube",
                position=l_pos,
                scale=l_sc,
                rotation_y=l_ry,
                color=color.rgb32(*pants_rgb),
                shader=lit_with_shadows_shader,
            ))
        for b_pos, b_ry in (((0.18, 0.41, 0.34), 22.0), ((-0.18, 0.44, 0.36), -22.0)):
            self._boot_ents.append(Entity(
                parent=self._sit_legs_root,
                model="cube",
                position=b_pos,
                scale=(0.14, 0.13, 0.18),
                rotation_y=b_ry,
                color=color.rgb32(*boot_rgb),
                shader=lit_with_shadows_shader,
            ))

        # Varied clothing silhouettes (tunic, cloak, vest, coat, poncho) + gender-aware framing
        is_female = getattr(prof, "gender", "male") == "female"
        outfit_style = getattr(prof, "outfit_style", "tunic")
        hat_style = getattr(prof, "hat_style", "wide_brim")
        pack_style = getattr(prof, "pack_style", "rucksack")
        torso_w = 0.50 if is_female else 0.56
        base_col = prof.cloak_rgb
        dark_col = (max(0, base_col[0] - 22), max(0, base_col[1] - 22), max(0, base_col[2] - 22))
        light_col = (min(255, base_col[0] + 24), min(255, base_col[1] + 24), min(255, base_col[2] + 24))

        self._torso_w = torso_w
        self._is_female = is_female
        self._torso = part((0.0, 0.78, 0.0), (torso_w, 0.58, 0.34), base_col)
        if geared:
            pass  # chest/legs/head/weapon come from `_refresh_gear` (real catalog items)
        elif outfit_style == "cloak":
            # Draped shoulder mantle + trailing back cape
            part((0.0, 1.02, 0.0), (torso_w + 0.14, 0.14, 0.40), dark_col)
            # Cape front (-0.115) is buried inside the torso and clear (>=0.015u) of every back-gear front face
            part((0.0, 0.64, -0.185), (torso_w + 0.06, 0.68, 0.14), dark_col)
        elif outfit_style == "vest":
            # Contrasting chest vest + leather belt
            # Vest front (+0.205) is proud of the torso (+0.17); belt (+/-0.23) is proud of the vest
            part((0.0, 0.78, 0.035), (torso_w - 0.06, 0.50, 0.34), dark_col)
            part((0.0, 0.55, 0.0), (torso_w + 0.06, 0.08, 0.50), (82, 54, 34))
        elif outfit_style == "coat":
            # Long trail coat with lower skirt/tails & bright lapel trim
            part((0.0, 0.44, 0.0), (torso_w + 0.06, 0.32, 0.40), dark_col)
            part((0.0, 0.86, 0.16), (0.14, 0.36, 0.05), prof.scarf_rgb)
        elif outfit_style == "poncho":
            # Wide woven poncho + contrasting horizontal hem stripe
            part((0.0, 0.80, 0.0), (torso_w + 0.18, 0.44, 0.42), base_col)
            part((0.0, 0.62, 0.0), (torso_w + (0.30 if is_female else 0.36), 0.13, 0.50), prof.scarf_rgb)
        else:  # "tunic"
            # Belted tunic with brass buckle
            part((0.0, 0.572, 0.0), (torso_w + 0.06, 0.09, 0.40), (86, 58, 36))
            part((0.0, 0.572, 0.225), (0.10, 0.12, 0.08), (222, 184, 76))
        if not geared and is_female and outfit_style not in ("coat", "poncho"):
            skirt_rgb = (max(0, base_col[0] - 14), max(0, base_col[1] - 14), max(0, base_col[2] - 14))
            part((0.0, 0.48, 0.0), (0.62, 0.24, 0.46), skirt_rgb)

        arm_rgb = light_col if outfit_style == "vest" else dark_col
        arm_x = 0.32 if is_female else 0.36
        self._arm_x = arm_x
        self._default_cols = (base_col, arm_rgb, prof.scarf_rgb, pants_rgb, boot_rgb)
        arm_w = 0.13 if is_female else 0.15
        skin_rgb = getattr(prof, "skin_rgb", (238, 202, 172))
        eye_rgb = getattr(prof, "eye_rgb", (64, 44, 30))
        hand_w = 0.134 if is_female else 0.136  # >=0.007u/side clear of all held weapon grips/pommels (<=0.120); butts below sleeve (-0.420)
        self.arm_l = Entity(parent=self.body_pivot, position=(-arm_x, 0.96, 0.0))
        self._sleeve_ents = [part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_l)]
        part((0, -0.465, 0.01), (hand_w, 0.09, 0.11), skin_rgb, par=self.arm_l)
        self.arm_r = Entity(parent=self.body_pivot, position=(arm_x, 0.96, 0.0))
        self._sleeve_ents.append(part((0, -0.20, 0), (arm_w, 0.44, 0.16), arm_rgb, par=self.arm_r))
        part((0, -0.465, 0.01), (hand_w, 0.09, 0.11), skin_rgb, par=self.arm_r)
        # Held-weapon pivots at each hand (built by `_refresh_gear` from the equipped catalog weapon / shield)
        self.weapon_r_piv = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.06))
        self.weapon_l_piv = Entity(parent=self.arm_l, position=(0.0, -0.46, 0.06))

        # Work tools in the right hand: the pickaxe while mining, and whatever `sp.work_tool` a fort worker carries.
        # The haft runs along +Z and the head along Y, in the plane the arm swings through.
        self.pickaxe_root = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.03), rotation=(24, 0, 0), enabled=False)
        for pos, size, rgb, rot in WORK_TOOL_PARTS["pickaxe"]:
            part(pos, size, rgb, par=self.pickaxe_root, rot=rot)
        self._tool_roots: dict = {"pickaxe": self.pickaxe_root}      # hatchet and hammer join on first use

        # Varied Backpacks / Back Gear (rucksack, bedroll_pack, satchel, quiver, herb_basket, mining_pack, none)
        pack_dark = (max(0, prof.pack_rgb[0] - 22), max(0, prof.pack_rgb[1] - 22), max(0, prof.pack_rgb[2] - 22))
        if pack_style == "rucksack":
            part((0.0, 0.82, -0.25), (0.40, 0.46, 0.24), prof.pack_rgb)
            # Flap is >=0.02u proud of the pack on every side and clear of the torso top (1.07) and scarf
            part((0.0, 1.055, -0.26), (0.54, 0.10, 0.30), pack_dark)
        elif pack_style == "bedroll_pack":
            part((0.0, 0.80, -0.25), (0.38, 0.42, 0.22), prof.pack_rgb)
            part((0.0, 1.06, -0.25), (torso_w + 0.06, 0.16, 0.20), prof.scarf_rgb)
        elif pack_style == "satchel":
            # Satchel +X=0.230 stays >=0.02u clear of female/male torsos (+0.25/+0.28), plate belts (+0.27/+0.30) & cuirasses (+0.29/+0.32)
            part((0.12, 0.70, -0.21), (0.22, 0.30, 0.14), prof.pack_rgb)
            # Cross-chest strap sits proud of every front layer (torso/belt/vest/poncho) and is anchored in the torso
            part((0.0, 0.84, 0.22), (0.07, 0.56, 0.12), pack_dark)
        elif pack_style == "quiver":
            part((0.10, 0.86, -0.23), (0.16, 0.52, 0.16), prof.pack_rgb)
            part((0.12, 1.13, -0.23), (0.10, 0.10, 0.10), (232, 224, 198))
        elif pack_style == "herb_basket":
            part((0.0, 0.78, -0.26), (0.42, 0.38, 0.26), (176, 134, 78))
            part((0.0, 0.975, -0.26), (0.36, 0.14, 0.24), (76, 162, 74))  # +Y=1.045 clears cuirass top (1.060) by 0.015u
            part((-0.10, 1.06, -0.26), (0.10, 0.10, 0.10), (236, 186, 78))
        elif pack_style == "mining_pack":
            part((0.0, 0.82, -0.25), (0.42, 0.44, 0.24), prof.pack_rgb)
            part((0.0, 0.82, -0.38), (0.34, 0.08, 0.06), (138, 146, 158))
            part((0.0, 0.76, -0.38), (0.06, 0.36, 0.09), (118, 76, 44))
        # pack_style == "none": unburdened silhouette

        # Scarf cleanly proud in X/Z (±0.235/±0.21) of torso, cloak mantle, and head (±0.19) while enclosing head base Y=1.16
        self._neck = part((0.0, 1.10, 0.0), (0.47, 0.14, 0.42), prof.scarf_rgb)
        part((0.0, 1.34, 0.0), (0.38, 0.36, 0.38), skin_rgb)
        # Natural expressive eyes (white sclera + varied natural iris color, proud of head Z=+0.190)
        part((-0.092, 1.36, 0.196), (0.075, 0.055, 0.018), (242, 240, 236))
        part((0.092, 1.36, 0.196), (0.075, 0.055, 0.018), (242, 240, 236))
        part((-0.090, 1.36, 0.208), (0.044, 0.030, 0.014), eye_rgb)
        part((0.090, 1.36, 0.208), (0.044, 0.030, 0.014), eye_rgb)

        hair_rgb = getattr(prof, "hair_rgb", (92, 62, 42))
        self._hair_side_ents: list = []
        self._hair_cap_ents: list = []
        if is_female:
            # Flowing blocky hair framing sides and back of head + ribbon
            part((0.0, 1.32, -0.165), (0.40, 0.44, 0.13), hair_rgb)
            if hat_style != "hood":
                self._hair_side_ents.append(part((-0.21, 1.28, -0.02), (0.08, 0.38, 0.28), hair_rgb))
                self._hair_side_ents.append(part((0.21, 1.28, -0.02), (0.08, 0.38, 0.28), hair_rgb))
            part((0.0, 1.18, -0.215), (0.26, 0.24, 0.10), hair_rgb)
        elif geared or hat_style in ("none", "bandana"):
            # Short styled hair cap cleanly proud of forehead Z=+0.190 (hidden while a helm/cap is worn)
            self._hair_cap_ents.append(part((0.0, 1.50, -0.005), (0.415, 0.13, 0.415), hair_rgb))
            self._hair_cap_ents.append(part((0.0, 1.38, -0.19), (0.405, 0.26, 0.08), hair_rgb))

        if geared:
            hat_style = "geared"  # head armor from `_refresh_gear` replaces the legacy hat silhouettes
        # Varied Hat Silhouettes (wide_brim, beanie, hood, tricorn, feather_cap, bandana, none)
        hat_top = (max(0, prof.hat_rgb[0] - 18), max(0, prof.hat_rgb[1] - 18), max(0, prof.hat_rgb[2] - 18))
        if hat_style == "wide_brim":
            part((0.0, 1.54, 0.0), (0.64 if is_female else 0.66, 0.10, 0.64 if is_female else 0.66), prof.hat_rgb)
            part((0.0, 1.65, 0.0), (0.36, 0.18, 0.36), hat_top)
        elif hat_style == "beanie":
            part((0.0, 1.52, 0.0), (0.44, 0.10, 0.44), prof.scarf_rgb)
            part((0.0, 1.62, -0.02), (0.38, 0.18, 0.38), prof.hat_rgb)
            part((0.0, 1.74, -0.04), (0.14, 0.10, 0.14), prof.scarf_rgb)
        elif hat_style == "hood":
            part((0.0, 1.56, -0.02), (0.48, 0.14, 0.48), prof.hat_rgb)
            part((0.0, 1.39, -0.24), (0.46, 0.38, 0.12), hat_top)
            part((-0.22, 1.39, -0.01), (0.08, 0.38, 0.42), hat_top)
            part((0.22, 1.39, -0.01), (0.08, 0.38, 0.42), hat_top)
        elif hat_style == "tricorn":
            part((0.0, 1.55, 0.0), (0.58, 0.11, 0.52), prof.hat_rgb)
            part((0.0, 1.66, -0.02), (0.36, 0.16, 0.36), hat_top)
            part((0.0, 1.62, 0.275), (0.10, 0.10, 0.05), (232, 194, 78))
        elif hat_style == "feather_cap":
            part((0.0, 1.54, 0.0), (0.46, 0.12, 0.48), prof.hat_rgb)
            part((0.0, 1.64, -0.06), (0.34, 0.14, 0.42), hat_top)
            part((0.24, 1.72, -0.04), (0.06, 0.24, 0.10), prof.scarf_rgb)
        elif hat_style == "bandana":
            part((0.0, 1.47, -0.005), (0.465, 0.16, 0.465), prof.hat_rgb)
            part((0.0, 1.42, -0.27), (0.14, 0.18, 0.08), prof.hat_rgb)
        elif is_female and not geared:
            # Bareheaded female explorers keep a neat ribbon band cleanly proud of flowing hair
            part((0.0, 1.49, -0.005), (0.465, 0.08, 0.50), prof.scarf_rgb)

        self._skin_rgb = skin_rgb
        from world.mesh_utils import batch_rig_static_bones

        batch_rig_static_bones(self)
        if geared:
            self._refresh_gear()

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.84, 0.03, 0.84),
            color=color.rgba32(12, 16, 24, 105),
            shader=unlit_shader,
            unlit=True,
        )

        # Compact 3D fishing gear (connected straight/slightly-crooked rod, line dots, red/white bobber, bite "!")
        self.fish_root = Entity(parent=world_root, enabled=False)
        self.rod_pivot = Entity(parent=self.fish_root)
        m_grip = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.13),
            scale=(0.068, 0.068, 0.26),
            color=color.rgb32(94, 58, 36),
            shader=lit_with_shadows_shader,
        )
        m_ferrule = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.27),
            scale=(0.078, 0.078, 0.048),
            color=color.rgb32(196, 162, 76),
            shader=lit_with_shadows_shader,
        )
        m_shaft = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.72),
            scale=(0.050, 0.050, 0.88),
            color=color.rgb32(150, 98, 56),
            shader=lit_with_shadows_shader,
        )
        self.rod_tip_piv = Entity(parent=self.rod_pivot, position=(0.0, 0.0, 1.14), rotation_x=6.5)
        m_tip = Entity(
            parent=self.rod_tip_piv,
            model="cube",
            position=(0.0, 0.0, 0.18),
            scale=(0.036, 0.036, 0.40),
            color=color.rgb32(170, 116, 66),
            shader=lit_with_shadows_shader,
        )
        self.rod_eyelet = Entity(
            parent=self.rod_tip_piv,
            model="cube",
            position=(0.0, -0.022, 0.37),
            scale=(0.026, 0.026, 0.026),
            color=color.rgb32(210, 176, 84),
            shader=lit_with_shadows_shader,
        )
        self.rod_segs = [m_grip, m_ferrule, m_shaft, m_tip, self.rod_eyelet]
        self.line_dots = make_line_segments(self.fish_root, 7, entity_cls=Entity)
        self.bobber = Entity(parent=self.fish_root)
        Entity(parent=self.bobber, model="cube", position=(0, 0.06, 0), scale=(0.16, 0.11, 0.16), color=color.rgb32(242, 66, 66), shader=unlit_shader, unlit=True)
        Entity(parent=self.bobber, model="cube", position=(0, -0.04, 0), scale=(0.16, 0.09, 0.16), color=color.rgb32(244, 246, 250), shader=unlit_shader, unlit=True)

        self.bite_bang = Entity(parent=self.fish_root, enabled=False)
        Entity(parent=self.bite_bang, model="cube", position=(0, 0.86, 0), scale=(0.12, 0.34, 0.12), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)
        Entity(parent=self.bite_bang, model="cube", position=(0, 0.52, 0), scale=(0.12, 0.12, 0.12), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)

        self._caught_fish: Entity | None = None
        self._caught_fish_id: int = -1

        # Crisp screen-space nameplate + speech bubble in camera.ui with strict fixed draw bins!
        self.plate = make_plate()
        if hasattr(ui_root, "add_plate"):
            ui_root.add_plate(self.plate)
        self.name_bg = plate_layer(
            Entity(
                parent=self.plate,
                model="quad",
                scale=(0.16, 0.028),
                color=color.rgba32(14, 18, 28, 195),
                enabled=False,
            ),
            4,
        )
        self.name_text = plate_layer(
            Text(
                parent=self.plate,
                text=self._name_label(),
                origin=(0, 0),
                scale=0.64,
                color=color.rgb32(234, 240, 250),
                use_tags=False,
                enabled=False,
            ),
            6,
        )

        self.hp_bg = plate_layer(
            Entity(
                parent=self.plate,
                model="quad",
                scale=(0.092, 0.010),
                color=color.rgba32(18, 20, 26, 215),
                enabled=False,
            ),
            5,
        )
        self.hp_fill = plate_layer(
            Entity(
                parent=self.plate,
                model="quad",
                scale=(0.088, 0.006),
                color=color.rgb32(94, 218, 114),
                enabled=False,
            ),
            7,
        )
        self._last_flash_state: int = 0

        self.bubble_bg = plate_layer(
            Entity(
                parent=self.plate,
                model="quad",
                scale=(0.24, 0.036),
                color=color.rgba32(248, 246, 238, 242),
                enabled=False,
            ),
            8,
        )
        self.bubble_text = plate_layer(
            Text(
                parent=self.plate,
                text="",
                origin=(0, 0),
                scale=0.68,
                color=color.rgb32(22, 26, 38),
                use_tags=False,
                enabled=False,
            ),
            9,
        )
        self._last_bubble_str: str = ""

    def _show_work_tool(self, tool: str) -> None:
        """Put `tool` ("" = none) in the worker's hand and the others away."""
        if tool and tool not in self._tool_roots:
            root = self._tool_roots[tool] = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.03), rotation=(24, 0, 0))
            for pos, size, rgb, rot in WORK_TOOL_PARTS[tool]:
                self._part(pos, size, rgb, par=root, rot=rot)
        for name, root in self._tool_roots.items():
            _set_enabled(root, name == tool)

    def _paint(self, ents, rgb) -> None:
        for ent in ents:
            ent.color = color.rgb32(*rgb)

    def _set_weapons_visible(self, visible: bool) -> None:
        if visible == self._weapons_visible:
            return
        self._weapons_visible = visible
        self.weapon_r_piv.enabled = visible
        self.weapon_l_piv.enabled = visible

    def _refresh_gear(self) -> None:
        """(Re)paint chest / legs / head armor and the held weapon + shield from the explorer's equipped catalog items."""
        from assets.monsters.visuals.equipment import (
            _classify_merc_weapon_mode,
            build_hand_foot_overlays,
            build_head_armor_overlays,
            build_held_shield_parts,
            build_held_weapon_parts,
            head_hides_side_hair,
        )

        gear = self.gear
        self._gear_rev = gear.revision
        for ent in self._gear_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._gear_parts.clear()
        for ent, _rgb, _unlit in self._weapon_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._weapon_parts.clear()

        def overlay(pos, sc, rgb, par=None, rot=(0.0, 0.0, 0.0)):
            ent = self._part(pos, sc, rgb, par=par, rot=rot)
            self._gear_parts.append(ent)
            return ent

        tw, ax, fem = self._torso_w, self._arm_x, self._is_female
        base_col, arm_rgb, neck_rgb, pants_rgb, boot_rgb = self._default_cols

        # --- Chest ---------------------------------------------------------------------------------------------
        eq_chest = gear.equipped("chest")
        if eq_chest is None:
            self._torso.color = color.rgb32(*base_col)
            self._paint(self._sleeve_ents, arm_rgb)
            self._neck.color = color.rgb32(*neck_rgb)
        else:
            pr, acc, style = armor_palette(eq_chest)
            self._torso.color = color.rgb32(*pr)
            self._paint(self._sleeve_ents, _dim(pr, 0.84))
            self._neck.color = color.rgb32(*acc)
            if style == "robe":
                # Floor-length cloth hem over the trousers, trim band, front panel and a shoulder mantle
                overlay((0.0, 0.40, 0.0), (tw + 0.12, 0.36, 0.44), pr)
                overlay((0.0, 0.235, 0.0), (tw + 0.14, 0.05, 0.48), acc)
                overlay((0.0, 0.80, 0.20), (0.12, 0.52, 0.06), acc)
                overlay((0.0, 1.02, 0.0), (tw + 0.14, 0.14, 0.40), _dim(pr, 0.86))
            elif style == "plate":
                overlay((0.0, 0.835, 0.0), (tw + 0.08, 0.45, 0.40), pr)
                overlay((0.0, 0.545, 0.0), (tw + 0.04, 0.13, 0.42), acc)
                overlay((0.0, 0.89, 0.21), (0.22, 0.20, 0.04), acc)
                overlay((-ax, 1.05, 0.0), (0.24, 0.14, 0.28), _dim(pr, 0.92))  # +Y=1.120 clears rucksack flap (1.105)
                overlay((ax, 1.05, 0.0), (0.24, 0.14, 0.28), _dim(pr, 0.92))
            else:  # leather: belted jerkin with shoulder pads
                # Z=[-0.090, +0.220] clears shoulder pads (-0.120), hands (-0.125), wrist cuffs (-0.140), torso (±0.170) & belt (±0.200)
                overlay((0.0, 0.80, 0.065), (tw - 0.06, 0.46, 0.31), _dim(pr, 0.88))
                overlay((0.0, 0.572, 0.0), (tw + 0.06, 0.09, 0.40), (86, 58, 36))
                overlay((0.0, 0.572, 0.225), (0.10, 0.12, 0.08), acc)
                overlay((-ax, 1.02, 0.0), (0.22, 0.08, 0.24), _dim(acc, 0.85))
                overlay((ax, 1.02, 0.0), (0.22, 0.08, 0.24), _dim(acc, 0.85))

        # --- Legs ----------------------------------------------------------------------------------------------
        eq_legs = gear.equipped("legs")
        if eq_legs is None:
            self._paint(self._pants_ents, pants_rgb)
            self._paint(self._boot_ents, boot_rgb)
        else:
            pr, acc, style = armor_palette(eq_legs)
            self._paint(self._pants_ents, pr)
            self._paint(self._boot_ents, _dim(pr, 0.70))
            for leg in (self.leg_l, self.leg_r):
                if style == "plate":
                    overlay((0.0, -0.14, 0.125), (0.24, 0.12, 0.04), acc, par=leg)
                    overlay((0.0, -0.30, 0.125), (0.19, 0.16, 0.03), _dim(pr, 0.85), par=leg)
                else:
                    overlay((0.0, -0.06, 0.0), (0.23, 0.06, 0.25), _dim(acc, 0.85), par=leg)

        # --- Head ----------------------------------------------------------------------------------------------
        eq_head = gear.equipped("head")
        for ent in self._hair_cap_ents:
            ent.enabled = eq_head is None
        if eq_head is not None:
            build_head_armor_overlays(
                lambda pos, sc, rgb, parent=None, rot=(0.0, 0.0, 0.0): overlay(pos, sc, rgb, par=parent, rot=rot),
                eq_head,
                self.body_pivot,
                "explorer",
            )
        hide_sides = head_hides_side_hair(eq_head)
        for ent in self._hair_side_ents:
            ent.enabled = not hide_sides

        # --- Hands & Feet --------------------------------------------------------------------------------------
        eq_hands = gear.equipped("hands")
        eq_feet = gear.equipped("feet")
        # Hide baked standing boots while equipped foot armor overlays replace them (prevents coplanar sole faces)
        for ent in self._boot_ents[:2]:
            ent.enabled = eq_feet is None
        if eq_hands is not None or eq_feet is not None:
            build_hand_foot_overlays(
                lambda pos, sc, rgb, parent=None, rot=(0.0, 0.0, 0.0): overlay(pos, sc, rgb, par=parent, rot=rot),
                eq_hands,
                eq_feet,
                (self.arm_l, self.arm_r),
                (self.leg_l, self.leg_r),
                "explorer",
            )

        # --- Held weapon + shield --------------------------------------------------------------------------------
        eq_wpn = gear.equipped("weapon")
        eq_off = gear.equipped("offhand")
        mode = _classify_merc_weapon_mode(eq_wpn)
        wid = str(getattr(eq_wpn, "item_id", "") or "")
        self.weapon_r_piv.rotation = (0.0, 0.0, 0.0)
        self.weapon_l_piv.rotation = (0.0, 0.0, 0.0)
        self._tip_fx = None
        if wid and mode == "two_handed":
            self._weapon_parts.extend(build_held_weapon_parts(self.weapon_r_piv, wid)[0])
            self.weapon_r_piv.rotation = (-80.0, 0.0, 0.0)
        elif wid and mode == "dual_wield":
            self._weapon_parts.extend(build_held_weapon_parts(self.weapon_r_piv, wid)[0])
            self._weapon_parts.extend(build_held_weapon_parts(self.weapon_l_piv, wid)[0])
            self.weapon_r_piv.rotation = (-12.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-12.0, 0.0, 0.0)
        elif wid:
            self._weapon_parts.extend(build_held_weapon_parts(self.weapon_r_piv, wid)[0])
            self.weapon_r_piv.rotation = (-32.0, 0.0, 0.0)
        self._tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
        if eq_off is not None and mode in ("one_handed", "unarmed"):
            self._weapon_parts.extend(build_held_shield_parts(self.weapon_l_piv, getattr(eq_off, "item_id", None)))
        from world.mesh_utils import batch_entity_group_by_parent, batch_part_tuples_by_parent

        self._gear_parts = batch_entity_group_by_parent(self._gear_parts)
        self._weapon_parts = batch_part_tuples_by_parent(self._weapon_parts)

    def _update_card_table(self) -> None:
        """Crate and a growing grid of Bestiary Cards between two explorers; drawn by the hosting player only."""
        sp = self.sp
        if not (sp.state == "card_game" and getattr(sp, "card_host", False)):
            self._clear_card_table()
            return
        if self._card_root is None:
            gy = self._card_ground_y()
            yaw = math.degrees(math.atan2(sp.card_x - sp.x, sp.card_z - sp.z))
            self._card_root = Entity(parent=self._world_root, position=(sp.card_x, gy, sp.card_z), rotation_y=yaw)
            wood, dark = color.rgb32(142, 100, 62), color.rgb32(104, 70, 42)
            for y, size, tint in ((0.12, (0.62, 0.36, 0.62), wood), (0.315, (0.70, 0.03, 0.70), dark)):
                Entity(parent=self._card_root, model="cube", y=y, scale=size, color=tint, shader=lit_with_shadows_shader)
            for i in range(9):
                side = CARD_BACK_RGBS[i % 2]
                self._card_ents.append(Entity(
                    parent=self._card_root, model="cube", enabled=False, color=color.rgb32(*side),
                    position=((i % 3 - 1) * 0.20, 0.336, (i // 3 - 1) * 0.21), scale=(0.14, 0.012, 0.17),
                    shader=lit_with_shadows_shader,
                ))
        dealt = int(9.0 * min(1.0, sp.state_timer / max(1.0, sp.state_duration * 0.92)))
        for i, slot in enumerate((4, 0, 8, 2, 6, 1, 7, 3, 5)):
            _set_enabled(self._card_ents[slot], i < dealt)

    def _card_ground_y(self) -> float:
        from world.overworld_data import sample_terrain_height

        return max(self.sp.ground_y, float(sample_terrain_height(self.sp.card_x, self.sp.card_z)))

    def _clear_card_table(self) -> None:
        if self._card_root is not None:
            destroy(self._card_root)
            self._card_root = None
            self._card_ents = []

    def _clear_fish(self) -> None:
        if self._caught_fish is not None:
            destroy(self._caught_fish)
            self._caught_fish = None
        self._caught_fish_id = -1

    def destroy(self) -> None:
        """Tear down all 3D rig, shadow, fishing gear, and world-space plate entities cleanly."""
        self._clear_fish()
        self._clear_card_table()
        if hasattr(self._ui_root, "remove_plate"):
            self._ui_root.remove_plate(self.plate)
        destroy(self.plate)
        destroy(self.fish_root)
        destroy(self.shadow)
        destroy(self.root)

    def _hide_ui_plates(self) -> None:
        _set_enabled(self.name_bg, False)
        _set_enabled(self.name_text, False)
        _set_enabled(self.hp_bg, False)
        _set_enabled(self.hp_fill, False)
        _set_enabled(self.bubble_bg, False)
        _set_enabled(self.bubble_text, False)

    def update(self, time_s: float, sim_elapsed: float, show_ui: bool) -> None:
        """Pose the explorer for this frame (walking, fishing, mining, emotes) and place their nameplate and bubble."""
        sp = self.sp
        if getattr(sp, "in_tavern", False):
            _set_enabled(self.root, False)
            _set_enabled(self.shadow, False)
            _set_enabled(self.fish_root, False)
            self._clear_card_table()
            self._hide_ui_plates()
            return
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, True)
        if self.gear is not None and self.gear.revision != self._gear_rev:
            self._refresh_gear()
        self.root.position = (sp.x, sp.y, sp.z)
        self.root.rotation_y = sp.facing_deg

        from core.chat_commands import BOW_DURATION, WAVE_DURATION, _smoothstep, compute_bow_amount, compute_wave_pose

        swing = math.sin(sp.walk_phase) * 30.0 * sp.speed_ratio if sp.grounded else 16.0
        bob = abs(math.sin(sp.walk_phase)) * 0.05 * sp.speed_ratio if sp.grounded else 0.0
        sit_prog = float(getattr(sp, "sit_progress", 0.0))
        act_emote = getattr(sp, "active_emote", None)
        em_timer = float(getattr(sp, "emote_timer", 0.0))
        em_dur = float(getattr(sp, "emote_duration", 0.0))

        if sit_prog > 1e-3 and sp.grounded:
            _set_enabled(self.pickaxe_root, False)
            p = _smoothstep(sit_prog)
            self.body_pivot.position = (0.0, -0.34 * p, 0.0)
            self.body_pivot.rotation_x = 12.0 * math.sin(p * math.pi) + 5.0 * p
            if p >= 0.72:
                _set_enabled(self.leg_l, False)
                _set_enabled(self.leg_r, False)
                _set_enabled(self._sit_legs_root, True)
            else:
                k = p / 0.72
                _set_enabled(self.leg_l, True)
                _set_enabled(self.leg_r, True)
                _set_enabled(self._sit_legs_root, False)
                self.leg_l.rotation = (-68.0 * k, -16.0 * k, 0.0)
                self.leg_r.rotation = (-68.0 * k, 16.0 * k, 0.0)
            self.arm_l.rotation = (-34.0 * p, 20.0 * p, -10.0 * p)
            self.arm_r.rotation = (-34.0 * p, -20.0 * p, 10.0 * p)
        elif act_emote == "bow" and sp.grounded:
            _set_enabled(self.pickaxe_root, False)
            _set_enabled(self.leg_l, True)
            _set_enabled(self.leg_r, True)
            _set_enabled(self._sit_legs_root, False)
            bow_amt = compute_bow_amount(em_timer, em_dur if em_dur > 0.0 else BOW_DURATION)
            bow_deg = 42.0 * bow_amt
            bow_rad = math.radians(bow_deg)
            hip_h = 0.50
            self.body_pivot.position = (0.0, hip_h * (1.0 - math.cos(bow_rad)), -hip_h * math.sin(bow_rad))
            self.body_pivot.rotation_x = bow_deg
            self.leg_l.rotation = (-bow_deg, 0.0, 0.0)
            self.leg_r.rotation = (-bow_deg, 0.0, 0.0)
            self.arm_r.rotation = (-38.0 * bow_amt, -32.0 * bow_amt, 26.0 * bow_amt)
            self.arm_l.rotation = (14.0 * bow_amt, 0.0, -10.0 * bow_amt)
        elif act_emote == "wave" and sp.grounded:
            _set_enabled(self.pickaxe_root, False)
            _set_enabled(self.leg_l, True)
            _set_enabled(self.leg_r, True)
            _set_enabled(self._sit_legs_root, False)
            env, osc = compute_wave_pose(em_timer, em_dur if em_dur > 0.0 else WAVE_DURATION)
            self.body_pivot.position = (0.0, 0.0, 0.0)
            self.body_pivot.rotation_x = 0.0
            self.leg_l.rotation = (0.0, 0.0, 0.0)
            self.leg_r.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (-148.0 * env, 0.0, (14.0 + osc) * env)
            self.arm_l.rotation = (0.0, 0.0, -6.0 * env)
        else:
            _set_enabled(self.leg_l, True)
            _set_enabled(self.leg_r, True)
            _set_enabled(self._sit_legs_root, False)
            self.body_pivot.position = (0.0, bob, 0.0)
            self.leg_l.rotation = (0.0, 0.0, 0.0)
            self.leg_r.rotation = (0.0, 0.0, 0.0)
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (0.0, 0.0, 0.0)
            if getattr(sp, "fight_swing", False) and (
                getattr(sp, "skirmish_timer", 0.0) > 0.0 or getattr(sp, "outpost_hold", False)
            ):
                _set_enabled(self.pickaxe_root, False)  # a skirmish: weapon arm chops, off arm braces
                self.body_pivot.rotation_x = 6.0
                self.leg_l.rotation_x = 10.0
                self.leg_r.rotation_x = -10.0
                self.arm_l.rotation_x = -20.0
                self.arm_r.rotation_x = -70.0 + math.sin(sp.walk_phase) * 60.0
            elif sp.state == "mine_swing":
                _set_enabled(self.pickaxe_root, getattr(sp, "work_tool", "") in ("", "pickaxe"))
                self.body_pivot.rotation_x = 8.0
                self.leg_l.rotation_x = 0.0
                self.leg_r.rotation_x = 0.0
                self.arm_l.rotation_x = -14.0
                self.arm_r.rotation_x = -62.0 + math.sin(sp.walk_phase) * 52.0
            elif sp.state == "herb_gather":
                _set_enabled(self.pickaxe_root, False)
                self.body_pivot.rotation_x = 20.0
                self.leg_l.rotation_x = 0.0
                self.leg_r.rotation_x = 0.0
                pluck = math.sin(sp.walk_phase) * 18.0
                self.arm_l.rotation_x = -46.0 + pluck
                self.arm_r.rotation_x = -46.0 - pluck
            else:
                _set_enabled(self.pickaxe_root, False)
                self.body_pivot.rotation_x = 0.0
                self.leg_l.rotation_x = swing
                self.leg_r.rotation_x = -swing
                self.arm_l.rotation_x = -swing * 0.85
                self.arm_r.rotation_x = swing * 0.85

        tool = getattr(sp, "work_tool", "") if sp.state != "herb_gather" else ""
        if tool or len(self._tool_roots) > 1:
            self._show_work_tool(tool)

        jump_h = max(0.0, sp.y - sp.ground_y)
        sc = max(0.45, 1.0 - jump_h * 0.20)
        self.shadow.position = (sp.x, sp.ground_y + 0.03, sp.z)
        self.shadow.scale = (0.84 * sc, 0.03, 0.84 * sc)

        # Subtle hit/heal flash tint on the explorer rig during live Frontier Outpost skirmishes
        hit_fl = float(getattr(sp, "skirmish_hit_flash", 0.0)) > 0.0
        heal_fl = float(getattr(sp, "skirmish_heal_flash", 0.0)) > 0.0
        fl_state = 1 if hit_fl else (2 if heal_fl else 0)
        if fl_state != self._last_flash_state:
            self._last_flash_state = fl_state
            if hasattr(self.root, "setColorScale"):
                if fl_state == 1:
                    self.root.setColorScale(1.45, 0.62, 0.62, 1.0)
                elif fl_state == 2:
                    self.root.setColorScale(0.76, 1.38, 0.82, 1.0)
                else:
                    self.root.setColorScale(1.0, 1.0, 1.0, 1.0)

        self._update_card_table()

        # 3D Fishing visuals
        is_fishing = sp.state in ("fish_wait", "fish_bite", "fish_caught")
        # Rod / pickaxe take the hand while working; the sword/staff is sheathed (and out of the waving hand)
        self._set_weapons_visible(not is_fishing and sp.state != "mine_swing" and act_emote != "wave")
        if self._tip_fx is not None and self._weapons_visible:
            from assets.monsters.visuals.equipment import animate_staff_tip_fx

            animate_staff_tip_fx(self._tip_fx, time_s, phase=float(hash(sp.profile.handle) % 628) / 100.0)
        _set_enabled(self.fish_root, is_fishing)
        if is_fishing:
            rad = math.radians(sp.cast_deg)
            s, c = math.sin(rad), math.cos(rad)
            rx0 = sp.x + 0.34 * c + 0.24 * s
            ry0 = sp.y + 0.88
            rz0 = sp.z - 0.34 * s + 0.24 * c
            bend = 0.20 if sp.state == "fish_bite" else 0.0
            aim_pt = Vec3(rx0 + 1.10 * s, ry0 + 1.00 - bend, rz0 + 1.10 * c)
            self.rod_pivot.position = Vec3(rx0, ry0, rz0)
            self.rod_pivot.look_at(aim_pt)
            self.rod_tip_piv.rotation_x = 15.0 if sp.state == "fish_bite" else 6.5
            tip = Vec3(self.rod_eyelet.world_position)

            show_bob = sp.state in ("fish_wait", "fish_bite")
            _set_enabled(self.bobber, show_bob)
            _set_enabled(self.bite_bang, sp.state == "fish_bite")
            for d in self.line_dots:
                _set_enabled(d, show_bob)

            if show_bob:
                self._clear_fish()
                dip = -0.16 if sp.state == "fish_bite" else 0.035 * math.sin(time_s * 3.4 + sp.x)
                bpos = Vec3(sp.bobber_x, sp.bobber_y + 0.07 + dip, sp.bobber_z)
                self.bobber.position = bpos
                self.bite_bang.position = Vec3(sp.bobber_x, sp.bobber_y, sp.bobber_z)
                layout_line_segments(self.line_dots, tip, bpos, 0.20)
            elif sp.state == "fish_caught" and sp.last_catch is not None:
                species, size_cm, is_shiny = sp.last_catch
                if self._caught_fish_id != id(sp.last_catch):
                    self._clear_fish()
                    fsc = 0.44 + 0.22 * min(1.0, (size_cm - 14.0) / 90.0)
                    self._caught_fish, _, _ = create_fish_entity(species, parent=self.fish_root, scale=fsc, is_shiny=is_shiny)
                    self._caught_fish_id = id(sp.last_catch)
                if self._caught_fish is not None:
                    t = min(1.0, sp.state_timer / 1.5)
                    self._caught_fish.position = Vec3(
                        sp.bobber_x + (sp.x - sp.bobber_x) * (t * 0.6),
                        sp.bobber_y + 0.35 + math.sin(t * math.pi) * 1.9,
                        sp.bobber_z + (sp.z - sp.bobber_z) * (t * 0.6),
                    )
                    self._caught_fish.rotation_y = sp.cast_deg + time_s * 220.0
        else:
            self._clear_fish()

        # Screen-space crisp nameplate + overhead speech bubble!
        dist_cam = (camera.world_position - Vec3(sp.x, sp.y, sp.z)).length()
        if not show_ui or not sp.show_nameplate or dist_cam > 28.0:
            self._hide_ui_plates()
            return

        proj = anchor_plate(self.plate, Vec3(sp.x, sp.y + 2.08, sp.z))
        if proj is None:
            self._hide_ui_plates()
            return

        ux, uy = proj
        label = self._name_label()
        if label != self.name_text.text:
            self.name_text.text = label
        # Nameplate (strictly bg.z > text.z -> zero Z-fighting; generous width so text never overruns!)
        _set_enabled(self.name_bg, True)
        _set_enabled(self.name_text, True)
        self.name_bg.position = (ux, uy, 0.0)
        self.name_text.position = (ux, uy, 0.0)
        self.name_bg.scale_x = max(0.10, float(getattr(self.name_text, "width", 0.0)) * float(self.name_text.scale_x) + 0.024)

        # Compact live skirmish HP bar tucked right beneath nameplate during Frontier Outpost battles
        sk_max = int(getattr(sp, "skirmish_max_hp", 0))
        show_hp = bool(getattr(sp, "outpost_hold", False)) and sk_max > 0
        _set_enabled(self.hp_bg, show_hp)
        _set_enabled(self.hp_fill, show_hp)
        if show_hp:
            frac = max(0.0, min(1.0, float(getattr(sp, "skirmish_hp", 0)) / float(sk_max)))
            hy = uy - 0.017
            self.hp_bg.position = (ux, hy, 0.0)
            fill_w = max(0.002, 0.088 * frac)
            self.hp_fill.scale_x = fill_w
            self.hp_fill.position = (ux - (0.088 - fill_w) * 0.5, hy, 0.0)
            if frac > 0.55:
                self.hp_fill.color = color.rgb32(94, 218, 114)
            elif frac > 0.25:
                self.hp_fill.color = color.rgb32(246, 194, 72)
            else:
                self.hp_fill.color = color.rgb32(236, 76, 72)

        # Speech bubble floating cleanly right above nameplate (snug word-wrapped RPG bubble!)
        has_speech = False  # spoken dialog now lives in the chat window only
        _set_enabled(self.bubble_bg, has_speech)
        _set_enabled(self.bubble_text, has_speech)
        if has_speech:
            if self._last_bubble_str != sp.speech_text:
                self._last_bubble_str = sp.speech_text
                wrapped = textwrap.fill(sp.speech_text, width=34)
                self.bubble_text.text = wrapped
                self.bubble_text.color = color.rgb32(22, 26, 38)
                tw = float(getattr(self.bubble_text, "width", 0.0)) * float(self.bubble_text.scale_x)
                th = float(getattr(self.bubble_text, "height", 0.0)) * float(self.bubble_text.scale_y)
                bw = max(0.10, tw + 0.026)
                bh = max(0.028, th + 0.014)
                self.bubble_bg.scale = (bw, bh)
            bh_cur = float(self.bubble_bg.scale_y)
            by = uy + 0.026 + bh_cur * 0.5
            self.bubble_bg.position = (ux, by, 0.0)
            self.bubble_text.position = (ux, by, 0.0)


class MMOVisuals:
    """Manages all simulated wanderer rigs plus the movable word-wrapped MMO chat & log box."""

    _COMPACT_W: float = 0.82
    _COMPACT_H: float = 0.24
    _COMPACT_LINES: int = 7
    _COMPACT_CHARS: int = 88

    _EXPANDED_W: float = 1.24
    _EXPANDED_H: float = 0.66
    _EXPANDED_LINES: int = 20
    _EXPANDED_CHARS: int = 130

    _MAX_VISUAL_LINES: int = 20
    _DEFAULT_POS: tuple[float, float] = (-0.465, -0.315)
    _DUNGEON_POS: tuple[float, float] = (-0.02, -0.315)
    _EXPANDED_POS: tuple[float, float] = (0.0, 0.01)
    _TAB_ORDER: tuple[str, ...] = ("all", "dialogue", "economy", "combat")

    def __init__(self, sim: MMOSimulator) -> None:
        """Create the explorer rig pool and the movable chat box with its tabs and lock toggle."""
        self.sim = sim
        self.world_root = Entity()
        self.ui_root = PlateGroup(parent=camera.ui)
        self.chat_mode: str = "compact"  # "compact" | "expanded" | "off"
        self.show_chat_box: bool = True
        self.active_tab: str = "all"  # "all" | "dialogue" | "economy" | "combat"
        self.chat_locked: bool = True
        self._dragging_chat: bool = False
        self._drag_offset: tuple[float, float] = (0.0, 0.0)
        self._custom_pos_set: bool = False
        self._compact_pos: tuple[float, float] = self._DEFAULT_POS
        self._expanded_custom_pos_set: bool = False
        self._expanded_pos: tuple[float, float] = self._EXPANDED_POS
        self._in_dungeon: bool = False
        self._scroll_from_bottom: int = 0
        self._max_scroll: int = 0
        self._total_wrapped_lines: int = 0
        self._dragging_scroll: bool = False
        self._scroll_drag_offset_y: float = 0.0
        self._prev_mouse_left: bool = False
        self._sb_x: float = 0.0
        self._sb_track_y: float = 0.0
        self._sb_track_h: float = 0.12
        self._sb_thumb_y: float = 0.0
        self._sb_thumb_h: float = 0.06
        self._sb_btn_h: float = 0.022
        self._sb_w: float = 0.022
        self.chat_input_active: bool = False
        self.chat_input_text: str = ""
        self._pre_input_chat_mode: str | None = None
        self._chat_max_len: int = 120

        # Wanderer rigs stream by proximity (`_stream_wanderer_visuals`: spawn <=66u, despawn >92u, evicted indoors)
        self.wanderers: list[WandererVisual] = []
        self._wanderer_by_id: dict[int, WandererVisual] = {}
        self._last_stream_time: float = -999.0

        # Movable translucent MMO chat box centered locally around (0, 0) inside `self.chat_root`
        self.chat_root = Entity(parent=camera.ui, position=self._DEFAULT_POS)
        self.chat_unlock_frame = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._COMPACT_W + 0.010, self._COMPACT_H + 0.010),
                color=color.rgba32(217, 164, 65, 235),
                enabled=False,
            ),
            11,
        )
        self.chat_bg = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._COMPACT_W, self._COMPACT_H),
                color=color.rgba32(60, 43, 29, 232),
            ),
            12,
        )
        # Clickable [All], [Dialogue], [Economy], and [Combat] filter tabs along the top of the chat box
        self.tab_all_bg = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(0.0, 0.0),
                scale=(0.060, 0.028),
                color=color.rgba32(217, 164, 65, 245),
                on_click=lambda: self.set_chat_tab("all"),
            ),
            24,
        )
        self.tab_all_txt = _chat_layer(
            ThemedText(
                parent=self.chat_root,
                text="All",
                origin=(0, 0),
                position=(0.0, 0.0),
                scale=0.58,
                color=color.rgb32(42, 26, 16),
                use_tags=False,
            ),
            30,
        )
        self.tab_dialogue_bg = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(0.0, 0.0),
                scale=(0.104, 0.028),
                color=color.rgba32(74, 53, 36, 232),
                on_click=lambda: self.set_chat_tab("dialogue"),
            ),
            24,
        )
        self.tab_dialogue_txt = _chat_layer(
            ThemedText(
                parent=self.chat_root,
                text="Dialogue",
                origin=(0, 0),
                position=(0.0, 0.0),
                scale=0.58,
                color=color.rgb32(222, 205, 168),
                use_tags=False,
            ),
            30,
        )
        self.tab_economy_bg = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(0.0, 0.0),
                scale=(0.106, 0.028),
                color=color.rgba32(74, 53, 36, 232),
                on_click=lambda: self.set_chat_tab("economy"),
            ),
            24,
        )
        self.tab_economy_txt = _chat_layer(
            ThemedText(
                parent=self.chat_root,
                text="Economy",
                origin=(0, 0),
                position=(0.0, 0.0),
                scale=0.58,
                color=color.rgb32(222, 205, 168),
                use_tags=False,
            ),
            30,
        )
        self.tab_combat_bg = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(0.0, 0.0),
                scale=(0.094, 0.028),
                color=color.rgba32(74, 53, 36, 232),
                on_click=lambda: self.set_chat_tab("combat"),
            ),
            24,
        )
        self.tab_combat_txt = _chat_layer(
            ThemedText(
                parent=self.chat_root,
                text="Combat",
                origin=(0, 0),
                position=(0.0, 0.0),
                scale=0.58,
                color=color.rgb32(222, 205, 168),
                use_tags=False,
            ),
            30,
        )
        self.chat_hint_txt = _chat_layer(
            ThemedText(
                parent=self.chat_root,
                text="([K] Tab | [G] View)",
                position=(0.0, 0.0),
                scale=0.54,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            30,
        )
        # Clickable Padlock toggle icon on the top-right corner of the compact chat box
        self.lock_btn = PadlockToggleButton(
            parent=self.chat_root,
            position=(0.0, 0.0),
            on_click=self.toggle_chat_lock,
            size=0.026,
            base_order=24 + _CHAT_LAYER,
            locked=True,
        )
        self.close_btn = CloseToggleButton(
            parent=self.chat_root,
            position=(0.0, 0.0),
            on_click=lambda: self.set_chat_mode("off"),
            size=0.026,
            base_order=24 + _CHAT_LAYER,
        )
        self.chat_lines: list[Text] = []
        self._last_chat_state: list[tuple[str, tuple[int, int, int]]] = [("", (0, 0, 0))] * self._MAX_VISUAL_LINES
        for _ in range(self._MAX_VISUAL_LINES):
            t = _chat_layer(
                ThemedText(
                    parent=self.chat_root,
                    text="",
                    position=(0.0, 0.0),
                    scale=0.62,
                    color=color.rgb32(241, 228, 196),
                    use_tags=False,
                ),
                30,
            )
            self.chat_lines.append(t)

        # Vertical Scrollbar + Directional Up/Down Arrows (active in BOTH Compact & Expanded chat!)
        self.scroll_up_bg = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(0.0, 0.0),
                scale=(self._sb_w, self._sb_btn_h),
                color=color.rgba32(98, 72, 48, 240),
                on_click=self._on_scroll_up_click,
            ),
            24,
        )
        self.scroll_up_txt = _chat_layer(
            ThemedText(
                parent=self.chat_root,
                text="^",
                origin=(0, 0),
                position=(0.0, 0.0),
                scale=0.58,
                color=color.rgb32(241, 228, 196),
                use_tags=False,
            ),
            28,
        )
        self.scroll_track = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                position=(0.0, 0.0, -0.01),
                scale=(self._sb_w * 0.86, 0.12),
                color=color.rgba32(52, 36, 24, 230),
            ),
            22,
        )
        self.scroll_thumb = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                position=(0.0, 0.0, -0.02),
                scale=(self._sb_w * 0.78, 0.06),
                color=color.rgba32(201, 160, 90, 245),
            ),
            26,
        )
        self.scroll_down_bg = _chat_layer(
            Entity(
                parent=self.chat_root,
                model="quad",
                collider="box",
                position=(0.0, 0.0),
                scale=(self._sb_w, self._sb_btn_h),
                color=color.rgba32(98, 72, 48, 240),
                on_click=self._on_scroll_down_click,
            ),
            24,
        )
        self.scroll_down_txt = _chat_layer(
            ThemedText(
                parent=self.chat_root,
                text="v",
                origin=(0, 0),
                position=(0.0, 0.0),
                scale=0.54,
                color=color.rgb32(241, 228, 196),
                use_tags=False,
            ),
            28,
        )

        # Interactive chat & slash-command input bar (tucked beneath the chat box, visible while typing)
        self.chat_input_root = Entity(parent=self.chat_root, enabled=False)
        self.chat_input_border = _chat_layer(
            Entity(
                parent=self.chat_input_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._COMPACT_W + 0.008, 0.044),
                color=color.rgba32(217, 164, 65, 245),
            ),
            33,
        )
        self.chat_input_bg = _chat_layer(
            Entity(
                parent=self.chat_input_root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._COMPACT_W, 0.036),
                color=color.rgba32(52, 36, 24, 248),
            ),
            34,
        )
        self.chat_input_txt = _chat_layer(
            ThemedText(
                parent=self.chat_input_root,
                text="> _",
                position=(0.0, 0.0),
                origin=(-0.5, 0.0),
                scale=0.64,
                color=color.rgb32(246, 238, 214),
                use_tags=False,
            ),
            35,
        )

        self._apply_chat_layout()

    @property
    def is_chat_expanded(self) -> bool:
        return self.chat_mode == "expanded"

    def _current_chat_dims(self) -> tuple[float, float, int, int]:
        if self.chat_mode == "expanded":
            return (self._EXPANDED_W, self._EXPANDED_H, self._EXPANDED_LINES, self._EXPANDED_CHARS)
        return (self._COMPACT_W, self._COMPACT_H, self._COMPACT_LINES, self._COMPACT_CHARS)

    def _apply_chat_layout(self) -> None:
        """Position background, header controls, and wrapped text lines for compact or expanded mode."""
        expanded = self.chat_mode == "expanded"
        w, h, n_lines, _ = self._current_chat_dims()
        hw, hh = w * 0.5, h * 0.5
        header_y = hh - 0.020

        self.chat_bg.scale = (w, h)
        self.chat_bg.color = color.rgba32(54, 38, 26, 238) if expanded else color.rgba32(60, 43, 29, 226)
        self.chat_unlock_frame.scale = (w + 0.010, h + 0.010)
        self.chat_unlock_frame.enabled = not self.chat_locked

        self._dragging_chat = False
        if expanded:
            if self._expanded_custom_pos_set:
                self.chat_root.position = self._expanded_pos
            else:
                self.chat_root.position = self._EXPANDED_POS
        else:
            if self._custom_pos_set:
                self.chat_root.position = self._compact_pos
            else:
                self.chat_root.position = self._DUNGEON_POS if self._in_dungeon else self._DEFAULT_POS

        tab_all_x = -hw + 0.038
        tab_dlg_x = -hw + 0.126
        tab_eco_x = -hw + 0.237
        tab_cbt_x = -hw + 0.343
        self.tab_all_bg.position = (tab_all_x, header_y)
        self.tab_all_txt.position = (tab_all_x, header_y)
        self.tab_dialogue_bg.position = (tab_dlg_x, header_y)
        self.tab_dialogue_txt.position = (tab_dlg_x, header_y)
        self.tab_economy_bg.position = (tab_eco_x, header_y)
        self.tab_economy_txt.position = (tab_eco_x, header_y)
        self.tab_combat_bg.position = (tab_cbt_x, header_y)
        self.tab_combat_txt.position = (tab_cbt_x, header_y)

        self.chat_hint_txt.position = (-hw + 0.402, header_y + 0.008)
        self.chat_hint_txt.scale = 0.54 if expanded else 0.48
        self.chat_hint_txt.text = "([Enter] Chat | [K] Tab | [G] Hide)" if expanded else "([Enter] Chat | [K] Tab | [G] Expand)"

        lock_x = hw - 0.056
        self.lock_btn.root.position = (lock_x, header_y, 0.0)
        self.close_btn.root.position = (hw - 0.024, header_y, 0.0)
        self.lock_btn.set_enabled(True)

        left_x = -hw + (0.022 if expanded else 0.018)
        top_y = hh - (0.050 if expanded else 0.046)
        step_y = 0.0290 if expanded else 0.0268
        txt_scale = 0.64 if expanded else 0.62
        for idx, txt in enumerate(self.chat_lines):
            if idx < n_lines:
                txt.enabled = True
                txt.position = (left_x, top_y - idx * step_y)
                txt.scale = txt_scale
            else:
                txt.enabled = False

        # Position vertical scrollbar + directional Up/Down arrows on right edge of text area
        self._sb_w = 0.024 if expanded else 0.020
        self._sb_btn_h = 0.026 if expanded else 0.020
        self._sb_x = hw - (0.020 if expanded else 0.017)
        sb_top_edge = hh - (0.042 if expanded else 0.038)
        sb_bot_edge = -hh + (0.016 if expanded else 0.012)
        up_y = sb_top_edge - self._sb_btn_h * 0.5
        dn_y = sb_bot_edge + self._sb_btn_h * 0.5
        track_top = up_y - self._sb_btn_h * 0.5 - 0.004
        track_bot = dn_y + self._sb_btn_h * 0.5 + 0.004
        self._sb_track_h = max(0.030, track_top - track_bot)
        self._sb_track_y = (track_top + track_bot) * 0.5

        self.scroll_up_bg.position = (self._sb_x, up_y)
        self.scroll_up_bg.scale = (self._sb_w, self._sb_btn_h)
        self.scroll_up_txt.position = (self._sb_x, up_y - 0.001)
        self.scroll_down_bg.position = (self._sb_x, dn_y)
        self.scroll_down_bg.scale = (self._sb_w, self._sb_btn_h)
        self.scroll_down_txt.position = (self._sb_x, dn_y + 0.001)
        self.scroll_track.position = (self._sb_x, self._sb_track_y, -0.01)
        self.scroll_track.scale = (self._sb_w * 0.86, self._sb_track_h)

        # Anchor interactive chat input bar directly below the bottom edge of the chat window
        inp_y = -hh - 0.024
        self.chat_input_border.position = (0.0, inp_y)
        self.chat_input_border.scale = (w + 0.008, 0.044)
        self.chat_input_bg.position = (0.0, inp_y)
        self.chat_input_bg.scale = (w, 0.036)
        self.chat_input_txt.position = (-hw + 0.016, inp_y)
        self.chat_input_txt.scale = 0.66 if expanded else 0.62

        self._reset_chat_lines()
        self._refresh_chat_lines()

    def _reset_chat_lines(self) -> None:
        """Blank every visual chat line AND its cache so stale text from another tab/layout can't linger."""
        for t in self.chat_lines:
            t.text = ""
        self._last_chat_state = [("", (0, 0, 0))] * self._MAX_VISUAL_LINES

    def set_chat_mode(self, mode: str) -> str:
        """Set chat display mode ('compact' | 'expanded' | 'off') and update layout."""
        self.chat_mode = mode if mode in ("compact", "expanded", "off") else "compact"
        self.show_chat_box = self.chat_mode != "off"
        if self.show_chat_box:
            self._apply_chat_layout()
        self.chat_root.enabled = self.show_chat_box
        return self.chat_mode

    def cycle_chat_mode(self) -> str:
        """Cycle chat display mode on [G]: compact -> expanded -> off -> compact."""
        return self.set_chat_mode(cycle_chat_mode(self.chat_mode))

    def set_chat_tab(self, tab: str) -> str:
        """Switch chat filter tab ('all' | 'dialogue' | 'economy' | 'combat') and immediately refresh tab styling."""
        self.active_tab = tab if tab in self._TAB_ORDER else "all"
        is_all = self.active_tab == "all"
        is_dlg = self.active_tab == "dialogue"
        is_eco = self.active_tab == "economy"
        is_cbt = self.active_tab == "combat"
        self.tab_all_bg.color = color.rgba32(217, 164, 65, 245) if is_all else color.rgba32(74, 53, 36, 232)
        self.tab_all_txt.color = color.rgb32(42, 26, 16) if is_all else color.rgb32(222, 205, 168)
        self.tab_dialogue_bg.color = color.rgba32(217, 164, 65, 245) if is_dlg else color.rgba32(74, 53, 36, 232)
        self.tab_dialogue_txt.color = color.rgb32(42, 26, 16) if is_dlg else color.rgb32(222, 205, 168)
        self.tab_economy_bg.color = color.rgba32(217, 164, 65, 245) if is_eco else color.rgba32(74, 53, 36, 232)
        self.tab_economy_txt.color = color.rgb32(42, 26, 16) if is_eco else color.rgb32(222, 205, 168)
        self.tab_combat_bg.color = color.rgba32(217, 164, 65, 245) if is_cbt else color.rgba32(74, 53, 36, 232)
        self.tab_combat_txt.color = color.rgb32(42, 26, 16) if is_cbt else color.rgb32(222, 205, 168)
        self._scroll_from_bottom = 0
        self._reset_chat_lines()
        self._refresh_chat_lines()
        return self.active_tab

    def cycle_chat_tab(self) -> str:
        idx = self._TAB_ORDER.index(self.active_tab)
        return self.set_chat_tab(self._TAB_ORDER[(idx + 1) % len(self._TAB_ORDER)])

    def toggle_chat_lock(self) -> bool:
        """Toggle whether the chat box is locked in place or unlocked for dragging."""
        self.chat_locked = not self.chat_locked
        if self.chat_locked:
            self._dragging_chat = False
            self.chat_unlock_frame.enabled = False
        else:
            self.chat_unlock_frame.enabled = self.chat_mode != "off"
        self.lock_btn.set_locked(self.chat_locked)
        return self.chat_locked

    def _clamp_chat_pos(self, x: float, y: float) -> tuple[float, float]:
        half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        w, h, _, _ = self._current_chat_dims()
        half_w = w * 0.5
        half_h = h * 0.5
        cx = max(-half_screen_w + half_w + 0.015, min(half_screen_w - half_w - 0.015, x))
        cy = max(-0.5 + 0.010 + half_h, min(0.5 - 0.010 - half_h, y))
        return (cx, cy)

    def is_pointer_over_chat(self) -> bool:
        """True if the mouse cursor is currently over the visible chat box."""
        if not self.chat_root.enabled:
            return False
        w, h, _, _ = self._current_chat_dims()
        mx, my = float(mouse.x), float(mouse.y)
        return (
            abs(mx - float(self.chat_root.x)) <= w * 0.5 + 0.008
            and abs(my - float(self.chat_root.y)) <= h * 0.5 + 0.008
        )

    def _pointer_over_chat_buttons(self) -> bool:
        """Avoid starting a drag when the user clicks header tabs, Lock button, or the scrollbar/arrows."""
        w, h, _, _ = self._current_chat_dims()
        hw, hh = w * 0.5, h * 0.5
        header_y = hh - 0.020
        mx, my = float(mouse.x) - float(self.chat_root.x), float(mouse.y) - float(self.chat_root.y)
        if mx >= hw - 0.042:
            return True
        if abs(my - header_y) > 0.016:
            return False
        return (mx <= -hw + 0.315) or (mx >= hw - 0.110)

    def scroll_chat(self, delta_up: int) -> None:
        """Scroll chat history: positive `delta_up` moves toward older messages, negative toward latest."""
        self._scroll_from_bottom = max(0, min(self._max_scroll, self._scroll_from_bottom + int(delta_up)))
        self._refresh_chat_lines()

    def scroll_chat_to_ratio(self, ratio_from_top: float) -> None:
        """Jump scrollbar thumb to `ratio_from_top` in [0.0 (oldest) .. 1.0 (latest)]."""
        r = max(0.0, min(1.0, float(ratio_from_top)))
        self._scroll_from_bottom = int(round(self._max_scroll * (1.0 - r)))
        self._refresh_chat_lines()

    def _on_scroll_up_click(self) -> None:
        step = 3 if self.chat_mode == "expanded" else 1
        self.scroll_chat(step)

    def _on_scroll_down_click(self) -> None:
        step = 3 if self.chat_mode == "expanded" else 1
        self.scroll_chat(-step)

    def _ratio_from_center_y(self, target_center_y: float) -> float:
        travel = max(0.0, self._sb_track_h - self._sb_thumb_h)
        if travel <= 1e-5:
            return 1.0
        top_center = self._sb_track_y + travel * 0.5
        return max(0.0, min(1.0, (top_center - target_center_y) / travel))

    def _update_scroll_drag(self) -> None:
        left_down = bool(mouse.left)
        just_pressed = left_down and not self._prev_mouse_left
        self._prev_mouse_left = left_down

        if not self.chat_root.enabled or not left_down:
            self._dragging_scroll = False
            return

        local_x = float(mouse.x) - float(self.chat_root.x)
        local_y = float(mouse.y) - float(self.chat_root.y)

        if just_pressed:
            track_top = self._sb_track_y + self._sb_track_h * 0.5
            track_bot = self._sb_track_y - self._sb_track_h * 0.5
            if abs(local_x - self._sb_x) <= self._sb_w * 0.85 and track_bot <= local_y <= track_top:
                self._dragging_scroll = True
                if abs(local_y - self._sb_thumb_y) <= self._sb_thumb_h * 0.5 + 0.004:
                    # Grabbed thumb directly: keep cursor-to-thumb offset so it doesn't jump
                    self._scroll_drag_offset_y = self._sb_thumb_y - local_y
                else:
                    # Clicked open track: jump thumb center to cursor and continue dragging
                    self._scroll_drag_offset_y = 0.0
                    self.scroll_chat_to_ratio(self._ratio_from_center_y(local_y))
                return

        if self._dragging_scroll:
            target_center_y = local_y + self._scroll_drag_offset_y
            self.scroll_chat_to_ratio(self._ratio_from_center_y(target_center_y))

    def _sync_scrollbar_visuals(self, n_lines: int) -> None:
        total = max(1, self._total_wrapped_lines)
        max_sc = self._max_scroll
        frac = min(1.0, n_lines / float(total))
        min_thumb = min(self._sb_track_h, 0.024)
        thumb_h = max(min_thumb, self._sb_track_h * frac)
        if max_sc <= 0:
            thumb_y = self._sb_track_y
        else:
            ratio_from_top = 1.0 - (self._scroll_from_bottom / float(max_sc))
            travel = max(0.0, self._sb_track_h - thumb_h)
            top_center = self._sb_track_y + travel * 0.5
            thumb_y = top_center - ratio_from_top * travel
        self._sb_thumb_h = thumb_h
        self._sb_thumb_y = thumb_y
        self.scroll_thumb.scale = (self._sb_w * 0.78, thumb_h)
        self.scroll_thumb.position = (self._sb_x, thumb_y, -0.02)
        can_up = self._scroll_from_bottom < max_sc
        can_dn = self._scroll_from_bottom > 0
        self.scroll_up_bg.color = color.rgba32(98, 72, 48, 240) if can_up else color.rgba32(64, 46, 31, 195)
        self.scroll_up_txt.color = color.rgb32(241, 228, 196) if can_up else color.rgb32(130, 112, 86)
        self.scroll_down_bg.color = color.rgba32(98, 72, 48, 240) if can_dn else color.rgba32(64, 46, 31, 195)
        self.scroll_down_txt.color = color.rgb32(241, 228, 196) if can_dn else color.rgb32(130, 112, 86)
        if self._dragging_scroll and max_sc > 0:
            self.scroll_thumb.color = color.rgba32(168, 206, 255, 252)
        elif max_sc > 0:
            self.scroll_thumb.color = color.rgba32(124, 166, 224, 244)
        else:
            self.scroll_thumb.color = color.rgba32(76, 94, 124, 210)

    def _update_drag(self) -> None:
        if self.chat_locked or self.chat_mode == "off" or not self.chat_root.enabled:
            self._dragging_chat = False
            return
        if mouse.left:
            if not self._dragging_chat:
                if self.is_pointer_over_chat() and not self._pointer_over_chat_buttons():
                    self._dragging_chat = True
                    self._drag_offset = (
                        float(self.chat_root.x) - float(mouse.x),
                        float(self.chat_root.y) - float(mouse.y),
                    )
            if self._dragging_chat:
                nx, ny = self._clamp_chat_pos(
                    float(mouse.x) + self._drag_offset[0],
                    float(mouse.y) + self._drag_offset[1],
                )
                self.chat_root.x = nx
                self.chat_root.y = ny
                if self.chat_mode == "expanded":
                    self._expanded_pos = (nx, ny)
                    self._expanded_custom_pos_set = True
                else:
                    self._compact_pos = (nx, ny)
                    self._custom_pos_set = True
        else:
            self._dragging_chat = False

    def set_dungeon_layout(self, in_dungeon: bool) -> None:
        """Shift compact chat box right when inside a dungeon unless the user moved it to a custom spot."""
        self._in_dungeon = in_dungeon
        if self._custom_pos_set or self.chat_mode != "compact":
            return
        tx, ty = self._DUNGEON_POS if in_dungeon else self._DEFAULT_POS
        self.chat_root.position = (tx, ty)

    def set_visible(self, visible: bool) -> None:
        self.ui_root.enabled = visible
        self.chat_root.enabled = visible and self.show_chat_box

    def _clear_streamed_wanderers(self) -> None:
        if not self._wanderer_by_id:
            return
        for vis in list(self._wanderer_by_id.values()):
            vis.destroy()
        self._wanderer_by_id.clear()
        self.wanderers.clear()
        self._last_stream_time = -999.0

    def _stream_wanderer_visuals(self, px: float, pz: float, *, force: bool = False, now_s: float = 0.0) -> None:
        if not force and (now_s - self._last_stream_time) < WANDERER_STREAM_PERIOD:
            return
        self._last_stream_time = now_s
        spawn_r2 = WANDERER_SPAWN_RANGE * WANDERER_SPAWN_RANGE
        despawn_r2 = WANDERER_DESPAWN_RANGE * WANDERER_DESPAWN_RANGE
        changed = False
        troops = (*getattr(self.sim, "troops", ()), *getattr(self.sim, "crew", ()))
        # Garrison troop and worker rigs are temporary: drop visuals whose simulated person was released, or their
        # last pose stays standing in the world.
        live_ids = {id(sp) for sp in (*self.sim.players, *troops)}
        for key in [k for k in self._wanderer_by_id if k not in live_ids]:
            self._wanderer_by_id.pop(key).destroy()
            changed = True
        for sp in (*self.sim.players, *troops):
            key = id(sp)
            vis = self._wanderer_by_id.get(key)
            if getattr(sp, "in_tavern", False):
                if vis is not None:
                    vis.destroy()
                    del self._wanderer_by_id[key]
                    changed = True
                continue
            d2 = (sp.x - px) ** 2 + (sp.z - pz) ** 2
            if vis is None:
                if d2 <= spawn_r2:
                    self._wanderer_by_id[key] = WandererVisual(sp, self.world_root, self.ui_root)
                    changed = True
            elif d2 > despawn_r2:
                vis.destroy()
                del self._wanderer_by_id[key]
                changed = True
        if changed:
            self.wanderers = list(self._wanderer_by_id.values())

    def set_world_visible(self, visible: bool) -> None:
        """Toggle 3D overworld wanderer bodies (evicted when local player enters an interior zone)."""
        _set_enabled(self.world_root, visible)
        if not visible:
            self._clear_streamed_wanderers()
            _set_enabled(self.ui_root, False)

    def _refresh_chat_lines(self) -> None:
        w, _, n_lines, max_chars = self._current_chat_dims()
        log = self.sim.chat_log
        last_id = id(log[-1]) if log else 0
        pre_key = (
            getattr(self.sim, "chat_revision", 0),
            len(log),
            last_id,
            self.active_tab,
            self.chat_mode,
            n_lines,
            max_chars,
            self._scroll_from_bottom,
            self._dragging_scroll,
        )
        if getattr(self, "_last_chat_refresh_key", None) == pre_key:
            return
        msgs = self.sim.all_messages(tab=self.active_tab)
        probe, text_w = self.chat_lines[0], w - 0.060  # left margin plus the scrollbar
        all_wrapped = wrap_all_chat_messages(
            msgs, max_chars=max_chars, fit=lambda line: wrap_to_width(probe, line, text_w, "  ")
        )
        self._total_wrapped_lines = len(all_wrapped)
        window_lines, self._scroll_from_bottom, self._max_scroll = slice_chat_window(
            all_wrapped,
            visible_lines=n_lines,
            scroll_from_bottom=self._scroll_from_bottom,
        )
        self._last_chat_refresh_key = (
            getattr(self.sim, "chat_revision", 0),
            len(log),
            last_id,
            self.active_tab,
            self.chat_mode,
            n_lines,
            max_chars,
            self._scroll_from_bottom,
            self._dragging_scroll,
        )
        for idx in range(n_lines):
            txt = self.chat_lines[idx]
            if idx < len(window_lines):
                new_s, rgb = window_lines[idx]
                state = (new_s, rgb)
                if self._last_chat_state[idx] != state:
                    self._last_chat_state[idx] = state
                    txt.text = new_s
                    txt.color = color.rgb32(*rgb)
            else:
                self._last_chat_state[idx] = ("", (0, 0, 0))
                if txt.text:
                    txt.text = ""
        for idx in range(n_lines, len(self.chat_lines)):
            if self.chat_lines[idx].text:
                self.chat_lines[idx].text = ""
            self._last_chat_state[idx] = ("", (0, 0, 0))
        self._sync_scrollbar_visuals(n_lines)

    @property
    def is_chat_input_active(self) -> bool:
        return self.chat_input_active

    def open_chat_input(self) -> None:
        """Open the interactive chat/command input bar (auto-showing compact chat if hidden)."""
        if self.chat_mode == "off":
            self._pre_input_chat_mode = "off"
            self.set_chat_mode("compact")
        else:
            self._pre_input_chat_mode = None
        self.chat_input_active = True
        self.chat_input_text = ""
        self.chat_input_root.enabled = True
        self._refresh_chat_input_visual(0.0)

    def close_chat_input(self) -> None:
        """Close the interactive chat input bar and clear buffered text."""
        self.chat_input_active = False
        self.chat_input_text = ""
        self.chat_input_root.enabled = False
        if self._pre_input_chat_mode == "off":
            self._pre_input_chat_mode = None
            self.set_chat_mode("off")

    def _refresh_chat_input_visual(self, time_s: float = 0.0) -> None:
        if not self.chat_input_active:
            return
        cursor = "_" if int(time_s * 2.2) % 2 == 0 else " "
        _, _, _, max_chars = self._current_chat_dims()
        vis_text = self.chat_input_text
        cap = max(24, max_chars - 6)
        if len(vis_text) > cap:
            vis_text = vis_text[-cap:]
        self.chat_input_txt.text = f"> {vis_text}{cursor}"

    def handle_chat_key(self, key: str) -> tuple[bool, str | None]:
        """Process a key event while `chat_input_active` is True.

        Returns `(consumed, submitted_text_or_None)`.
        """
        if not self.chat_input_active:
            return False, None
        if key == "escape":
            self.close_chat_input()
            return True, None
        if key in ("enter", "return"):
            submitted = self.chat_input_text
            self.close_chat_input()
            return True, submitted
        if key in ("backspace", "backspace hold"):
            if self.chat_input_text:
                self.chat_input_text = self.chat_input_text[:-1]
                self._refresh_chat_input_visual(0.0)
            return True, None
        if key == "space":
            if len(self.chat_input_text) < self._chat_max_len:
                self.chat_input_text += " "
                self._refresh_chat_input_visual(0.0)
            return True, None

        # Ignore key-up / mouse / modifier-only events
        if key.endswith(" up") or "mouse" in key or "scroll" in key:
            return True, None

        base_key = key[:-5] if key.endswith(" hold") else key
        shift_held = bool(
            held_keys.get("shift")
            or held_keys.get("left shift")
            or held_keys.get("right shift")
        )
        shift_map = {
            "1": "!", "2": "@", "3": "#", "4": "$", "5": "%",
            "6": "^", "7": "&", "8": "*", "9": "(", "0": ")",
            "-": "_", "=": "+", "[": "{", "]": "}", "\\": "|",
            ";": ":", "'": '"', ",": "<", ".": ">", "/": "?", "`": "~",
        }
        if len(base_key) == 1 and base_key.isprintable():
            if len(self.chat_input_text) < self._chat_max_len:
                if shift_held:
                    ch = shift_map.get(base_key, base_key.upper())
                else:
                    ch = base_key
                self.chat_input_text += ch
                self._refresh_chat_input_visual(0.0)
            return True, None
        return True, None

    def update_chat_only(self, show_chat: bool, time_s: float = 0.0) -> None:
        """Keep the Chat / Combat Log box live even when indoors inside a dungeon."""
        vis = show_chat and self.show_chat_box
        if self.chat_root.enabled != vis:
            self.chat_root.enabled = vis
        if vis:
            self._update_scroll_drag()
            self._update_drag()
            self._refresh_chat_lines()
            self._refresh_chat_input_visual(time_s)

    def update(self, time_s: float, ui_visible: bool, player_pos: tuple[float, float] | None = None) -> None:
        if self.ui_root.enabled != ui_visible:
            self.ui_root.enabled = ui_visible
        show_chat = ui_visible and self.show_chat_box
        if self.chat_root.enabled != show_chat:
            self.chat_root.enabled = show_chat

        px, pz = player_pos if player_pos is not None else (0.0, 0.0)
        if player_pos is not None:
            self._stream_wanderer_visuals(px, pz, now_s=time_s)
        elif not self._wanderer_by_id and self.sim.players:
            self._stream_wanderer_visuals(0.0, 0.0, force=True, now_s=time_s)

        for w in self.wanderers:
            if player_pos is not None:
                dx = w.sp.x - px
                dz = w.sp.z - pz
                in_range = (dx * dx + dz * dz) <= (62.0 * 62.0)
                if not in_range:
                    if w.root.enabled:
                        _set_enabled(w.root, False)
                        _set_enabled(w.shadow, False)
                        _set_enabled(w.fish_root, False)
                        w._clear_card_table()
                        w._hide_ui_plates()
                    continue
            w.update(time_s, self.sim.elapsed, show_ui=ui_visible)

        if self.chat_root.enabled:
            self._update_scroll_drag()
            self._update_drag()
            self._refresh_chat_lines()
            self._refresh_chat_input_visual(time_s)
