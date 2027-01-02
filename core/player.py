"""Ursina 3D blocky explorer character, movement physics, and smooth multi-mode camera rig."""
from __future__ import annotations

import math

from ursina import Entity, Vec3, camera, color, destroy, held_keys, mouse
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.indoor_cutaway import CUTAWAY_DIST, CUTAWAY_FOV
from world.overworld_data import START_SPOTS, WorldData, sample_water_level


# Extensible visual palette registry for equipped Armor items (keyed by item_id or armor subtype).
# Each entry defines (torso_rgb, sleeve_rgb, trim_rgb, style) where style is "robe" | "plate" | "tunic".
ARMOR_VISUAL_STYLES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str]] = {
    "robe": ((62, 78, 152), (52, 66, 134), (218, 182, 74), "robe"),
    "tunic": ((76, 126, 78), (64, 108, 66), (168, 126, 68), "tunic"),
    "mail": ((148, 158, 174), (128, 138, 154), (92, 98, 112), "plate"),
    "plate": ((176, 188, 206), (154, 166, 184), (224, 182, 68), "plate"),
}
_DEFAULT_EXPLORER_TORSO_RGB = (38, 198, 218)
_DEFAULT_EXPLORER_SLEEVE_RGB = (32, 168, 192)


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def front_facing_cam_yaw(facing_deg: float) -> float:
    """Return the outdoor camera yaw that faces the player from the front.

    `CameraRig` places the camera behind `yaw_deg` (at `focus - horiz * dir(yaw_deg)`),
    so rotating 180° from the player's outward facing puts the camera in front of the
    explorer looking back toward them and the building facade behind them instead of
    inside/behind the building.
    """
    return _wrap_deg(facing_deg + 180.0)


INDOOR_ISO_DIST = 17.0
INDOOR_ISO_MAX_PITCH_DEG = 48.0


def indoor_isometric_pose(
    focus: tuple[float, float, float],
    yaw_deg: float,
    pitch_deg: float,
    zoom: float,
    bounds: tuple[float, float, float, float, float],
    base_dist: float = INDOOR_ISO_DIST,
) -> tuple[tuple[float, float, float], float, float]:
    """Isometric camera placement for enclosed rooms. Returns `(position, look_pitch_deg, look_yaw_deg)`.

    The outdoor isometric camera sits ~20 units out and ~11 units up, which puts it above a tomb's
    ceiling. Indoors we use a shorter, flatter orbit, clamp the camera inside the room's walls and
    below the ceiling, then re-aim at the explorer from the clamped position so they stay centered.
    """
    min_x, max_x, min_z, max_z, max_y = bounds
    fx, fy, fz = focus
    dist = base_dist / max(0.85, zoom)
    pitch_r = math.radians(min(pitch_deg, INDOOR_ISO_MAX_PITCH_DEG))
    yaw_r = math.radians(yaw_deg)
    horiz = dist * math.cos(pitch_r)

    px = max(min_x, min(max_x, fx - horiz * math.sin(yaw_r)))
    pz = max(min_z, min(max_z, fz - horiz * math.cos(yaw_r)))
    py = min(max_y, fy + 0.8 + dist * math.sin(pitch_r))

    aim_y = fy + 0.9
    h = math.hypot(fx - px, fz - pz)
    # If a wall squeezed the camera close to the explorer, keep the view angle from going near-vertical.
    py = min(py, aim_y + max(h, 0.5) * 1.43)
    look_yaw = math.degrees(math.atan2(fx - px, fz - pz)) if h > 0.05 else yaw_deg
    look_pitch = math.degrees(math.atan2(py - aim_y, max(h, 0.1)))
    return (px, py, pz), look_pitch, look_yaw


ROOM_FRAME_YAW_OFFSET_DEG = 28.0   # diagonal offset so the room reads as an isometric diorama, not head-on
ROOM_FRAME_PITCH_DEG = 44.0
ROOM_FRAME_SWEEP_DEG = 38.0        # entry ease-in: camera starts this far around and swings into place
REFRAME_EASE_SECONDS = 1.1          # V re-frame: how long the gentle easing rate stays active
REFRAME_ANG_RATE = 4.0               # V re-frame damping rate (default camera uses 12.0)
ROOM_FRAME_FIT_EXTENT = 22.0       # rooms wider than this zoom out (down to the indoor zoom clamp)


def room_entry_framing(
    facing_deg: float, bounds: tuple[float, float, float, float, float]
) -> tuple[float, float, float]:
    """Pure helper: `(yaw_deg, pitch_deg, zoom)` giving a clear diagonal view of a room on entry.

    The camera looks the way the explorer faces (into the room from the doorway), rotated by a diagonal
    offset. Larger rooms zoom out (never below the 0.85 indoor clamp); pitch is high enough to see the floor.
    """
    min_x, max_x, min_z, max_z, _max_y = bounds
    extent = max(max_x - min_x, max_z - min_z)
    zoom = max(0.85, min(1.0, ROOM_FRAME_FIT_EXTENT / max(extent, 1e-3)))
    return facing_deg + ROOM_FRAME_YAW_OFFSET_DEG, ROOM_FRAME_PITCH_DEG, zoom


class ExplorerController:
    """Articulated blocky explorer with smooth walk/sprint/jump physics and terrain shadow."""

    # Cheetah gallop cycles slower than human walk_phase so each bound covers long ground
    CHEETAH_STRIDE_PHASE_SCALE: float = 0.58

    def __init__(self, world: WorldData, start_biome: str = "valley") -> None:
        """Place the explorer at the starting biome's spot and build the articulated rig."""
        self.world = world
        spot = START_SPOTS.get(start_biome, START_SPOTS["valley"])

        self.x: float = spot.x
        self.y: float = 0.0
        self.z: float = spot.z
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.vz: float = 0.0
        self.facing_deg: float = spot.facing_deg
        self.grounded: bool = True
        self.in_water: bool = False
        self.water_walking: bool = False  # Water Walking spell: stay on the surface, no wading slowdown
        self.water_sink: float = 0.0  # how far a fading Water Walking has let the feet drop
        self._leap: tuple[float, float, float, float, float, float, float] | None = None  # from x/y/z, to x/y/z, progress
        self.ground_y: float = 0.0
        self.walk_phase: float = 0.0
        self.speed_ratio: float = 0.0
        self.two_handed_grip: bool = False
        self.dual_wield_grip: bool = False
        # Active shield blocking: `has_shield` set by equipment sync, `guarding` by input, `shield_raise` eased 0..1.
        self.has_shield: bool = False
        self.guarding: bool = False
        self.shield_raise: float = 0.0
        self.holding_one_handed_weapon: bool = False
        # Thrusting weapons (Estoc): swing progress 0..1 while a lunge is playing, else 0 (set by `CombatVisualManager`).
        self.thrust_t: float = 0.0
        self.active_emote: str | None = None
        self.emote_timer: float = 0.0
        self.sit_progress: float = 0.0
        self.wave_two_handed_sequence: bool = False
        self.bow_sheath_sequence: bool = False
        self.has_offhand: bool = False
        self._on_wave_unsheath = None
        # KO collapse (`core/ko_pose.py`): `ko_style` is "" while upright; `ko_time` is seconds into the collapse.
        self.ko_style: str = ""
        self.ko_time: float = 0.0
        # Active shapeshift form ("", "werebear", or "cheetah") and claw-swipe progress (0..1)
        self.morph_form: str = ""
        self.morph_swing_t: float = 0.0
        self.morph_swing_side: int = 1

        # Build Ursina 3D articulated explorer rig
        self.root = Entity()
        self.body_pivot = Entity(parent=self.root)

        def part(pos, scale, rgb, parent=None):
            return Entity(
                parent=parent or self.body_pivot,
                model="cube",
                position=pos,
                scale=scale,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        # Articulated leg & arm pivots for crisp stride swing
        self.leg_l_piv = Entity(parent=self.body_pivot, position=(-0.14, 0.50, 0.0))
        self._leg_l_mesh = part((0.0, -0.24, 0.0), (0.20, 0.50, 0.22), (52, 60, 86), parent=self.leg_l_piv)

        self.leg_r_piv = Entity(parent=self.body_pivot, position=(0.14, 0.50, 0.0))
        self._leg_r_mesh = part((0.0, -0.24, 0.0), (0.20, 0.50, 0.22), (52, 60, 86), parent=self.leg_r_piv)

        # Cross-legged ("Indian style") sitting rig â€” enabled only during `/sit` emote
        self._sit_legs_root = Entity(parent=self.body_pivot, enabled=False)
        self._sit_leg_parts: list[Entity] = []
        for l_pos, l_sc, l_ry in (
            ((-0.22, 0.44, 0.14), (0.20, 0.18, 0.40), -42.0),   # left thigh splayed outward
            ((0.22, 0.44, 0.14), (0.20, 0.18, 0.40), 42.0),     # right thigh splayed outward
            ((-0.03, 0.415, 0.28), (0.40, 0.16, 0.17), 22.0),   # left tucked shin (under)
            ((0.03, 0.445, 0.30), (0.40, 0.16, 0.17), -22.0),   # right tucked shin (over)
        ):
            ent = Entity(
                parent=self._sit_legs_root,
                model="cube",
                position=l_pos,
                scale=l_sc,
                rotation_y=l_ry,
                color=color.rgb32(52, 60, 86),
                shader=lit_with_shadows_shader,
            )
            self._sit_leg_parts.append(ent)
        # Tucked campfire boots at the crossed ankles
        self._sit_boot_parts: list[Entity] = []
        for b_pos, b_ry in (((0.18, 0.41, 0.34), 22.0), ((-0.18, 0.44, 0.36), -22.0)):
            sit_boot = Entity(
                parent=self._sit_legs_root,
                model="cube",
                position=b_pos,
                scale=(0.14, 0.13, 0.18),
                rotation_y=b_ry,
                color=color.rgb32(68, 48, 34),
                shader=lit_with_shadows_shader,
            )
            self._sit_boot_parts.append(sit_boot)

        # Teal cloak / torso (stored so equipped Armor can re-tint & layer overlays cleanly)
        self._torso_mesh = part((0.0, 0.78, 0.0), (0.56, 0.58, 0.36), _DEFAULT_EXPLORER_TORSO_RGB)

        # Swinging arms (cleanly spaced outside torso Â±0.28 to avoid shoulder Z-fighting)
        self.arm_l_piv = Entity(parent=self.body_pivot, position=(-0.385, 0.96, 0.0))
        self._arm_l_mesh = part((0.0, -0.20, 0.0), (0.15, 0.44, 0.18), _DEFAULT_EXPLORER_SLEEVE_RGB, parent=self.arm_l_piv)
        self.shield_l_piv = Entity(parent=self.arm_l_piv, position=(-0.02, -0.355, 0.04))

        self.arm_r_piv = Entity(parent=self.body_pivot, position=(0.385, 0.96, 0.0))
        self._arm_r_mesh = part((0.0, -0.20, 0.0), (0.15, 0.44, 0.18), _DEFAULT_EXPLORER_SLEEVE_RGB, parent=self.arm_r_piv)

        # Dynamic Armor overlay container (robes, pauldrons, cuirass trim) â€” empty when unarmored
        self._armor_overlay_parts: list[Entity] = []
        self._equipped_armor_key: str | None = None

        # Inner neck connecting torso to head (enclosed by coral bandana when bareheaded; prevents floating head under helmets)
        part((0.0, 1.12, 0.0), (0.24, 0.20, 0.24), (234, 194, 160))

        # Coral bandana / scarf (encloses lower head base with >=0.015u X/Z overhang; hides when Helm/Hood equipped)
        self._scarf = part((0.0, 1.11, 0.0), (0.48, 0.14, 0.42), (246, 86, 86))

        # Head + western mesa wide-brim explorer hat (cleanly seated into scarf; hat & bandana hide when Helm/Hood equipped!)
        part((0.0, 1.345, 0.0), (0.38, 0.36, 0.38), (246, 208, 174))
        self._hat_brim = part((0.0, 1.565, 0.0), (0.68, 0.10, 0.68), (162, 102, 54))
        self._hat_crown = part((0.0, 1.675, 0.0), (0.36, 0.18, 0.36), (146, 90, 48))

        # Soft ground-projected contact shadow directly beneath feet (helps judge jumps!)
        self.contact_shadow = Entity(
            model="cube",
            scale=(0.86, 0.03, 0.86),
            color=color.rgba32(12, 16, 24, 115),
            shader=unlit_shader,
            unlit=True,
        )

        # Shapeshift rigs (built lazily hidden under `self.root`; toggled by `set_morph_form`)
        self._build_werebear_rig()
        self._build_cheetah_rig()

        # Temporary glowing golden halo shown briefly after respawning
        self._respawn_halo_root: Entity | None = None
        self._respawn_halo_timer: float = 0.0
        from world.mesh_utils import batch_rig_static_bones

        batch_rig_static_bones(self, exclude_attrs=("_armor_overlay_parts",))

        self.teleport(spot.x, spot.z, spot.facing_deg)

    def _build_werebear_rig(self) -> None:
        """Build the bipedal Werebear morph rig (contrasting tan front chest, heavy clawed arms)."""
        self._werebear_root = Entity(parent=self.root, enabled=False)
        self._wb_body = Entity(parent=self._werebear_root)

        def bpart(pos, scale, rgb, parent=None):
            return Entity(
                parent=parent or self._wb_body,
                model="cube",
                position=pos,
                scale=scale,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        fur_dark = (74, 52, 38)
        fur_mid = (92, 66, 48)
        chest_tan = (188, 154, 112)
        muzzle_c = (154, 120, 88)
        nose_c = (26, 22, 20)
        claw_c = (228, 220, 200)
        ear_in = (138, 100, 74)

        # Pelvis, barrel torso, contrasting lighter-tan front chest patch, hunched shoulder hump & stubby tail
        bpart((0.0, 0.56, -0.02), (0.68, 0.28, 0.44), fur_dark)
        bpart((0.0, 1.00, 0.02), (0.82, 0.64, 0.52), fur_dark)
        bpart((0.0, 0.99, 0.295), (0.54, 0.50, 0.07), chest_tan)
        bpart((0.0, 1.36, -0.05), (0.74, 0.24, 0.44), fur_mid)
        bpart((0.0, 0.56, -0.29), (0.18, 0.16, 0.14), fur_mid)

        # Broad hunched bear head, snout, black nose, eyes & rounded ears
        bpart((0.0, 1.56, 0.14), (0.48, 0.44, 0.46), fur_dark)
        bpart((0.0, 1.49, 0.42), (0.28, 0.22, 0.22), muzzle_c)
        bpart((0.0, 1.55, 0.545), (0.12, 0.08, 0.06), nose_c)
        for sx in (-1.0, 1.0):
            bpart((sx * 0.20, 1.81, 0.10), (0.14, 0.14, 0.10), fur_mid)
            bpart((sx * 0.19, 1.81, 0.145), (0.06, 0.08, 0.04), ear_in)
            bpart((sx * 0.13, 1.62, 0.382), (0.07, 0.06, 0.04), nose_c)

        # Two sturdy bipedal legs with broad paws and pale claws
        self._wb_leg_l = Entity(parent=self._wb_body, position=(-0.21, 0.50, 0.0))
        self._wb_leg_r = Entity(parent=self._wb_body, position=(0.21, 0.50, 0.0))
        for leg_piv in (self._wb_leg_l, self._wb_leg_r):
            bpart((0.0, -0.23, 0.0), (0.26, 0.44, 0.28), fur_dark, parent=leg_piv)
            bpart((0.0, -0.46, 0.03), (0.30, 0.10, 0.38), fur_mid, parent=leg_piv)
            for cx in (-0.09, 0.0, 0.09):
                bpart((cx, -0.47, 0.255), (0.05, 0.05, 0.09), claw_c, parent=leg_piv)

        # Two massive forearms with oversized clawed paws (spaced cleanly outside torso X=±0.41)
        self._wb_arm_l = Entity(parent=self._wb_body, position=(-0.56, 1.24, 0.02))
        self._wb_arm_r = Entity(parent=self._wb_body, position=(0.56, 1.24, 0.02))
        for arm_piv in (self._wb_arm_l, self._wb_arm_r):
            bpart((0.0, -0.28, 0.0), (0.26, 0.56, 0.26), fur_mid, parent=arm_piv)
            bpart((0.0, -0.59, 0.04), (0.22, 0.16, 0.30), fur_dark, parent=arm_piv)
            for cx in (-0.07, 0.0, 0.07):
                bpart((cx, -0.62, 0.22), (0.04, 0.06, 0.12), claw_c, parent=arm_piv)

    def _build_cheetah_rig(self) -> None:
        """Build the sleek spotted Cheetah morph rig (quadruped runner with spots, tear streaks & long tail)."""
        self._cheetah_root = Entity(parent=self.root, enabled=False)
        self._ch_body = Entity(parent=self._cheetah_root)

        def cpart(pos, scale, rgb, parent=None):
            return Entity(
                parent=parent or self._ch_body,
                model="cube",
                position=pos,
                scale=scale,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )

        coat = (224, 174, 78)
        belly = (246, 228, 184)
        spot = (44, 34, 24)
        nose_c = (32, 24, 22)

        # Sleek elongated torso, cream belly, dark spots on flanks & back
        cpart((0.0, 0.66, 0.0), (0.40, 0.34, 0.96), coat)
        cpart((0.0, 0.50, 0.02), (0.32, 0.08, 0.84), belly)
        for sx in (-1.0, 1.0):
            for sz, sy in ((-0.30, 0.72), (-0.08, 0.66), (0.14, 0.73), (0.32, 0.65)):
                cpart((sx * 0.205, sy, sz), (0.04, 0.08, 0.08), spot)
        for sz, sx in ((-0.26, -0.06), (-0.04, 0.07), (0.18, -0.05)):
            cpart((sx, 0.835, sz), (0.08, 0.04, 0.08), spot)

        # Neck, agile cat head, pale muzzle, nose, eyes, signature tear streaks & rounded ears
        cpart((0.0, 0.82, 0.46), (0.24, 0.26, 0.24), coat)
        cpart((0.0, 0.94, 0.62), (0.30, 0.26, 0.30), coat)
        cpart((0.0, 0.89, 0.79), (0.18, 0.14, 0.14), belly)
        cpart((0.0, 0.92, 0.865), (0.08, 0.05, 0.04), nose_c)
        for sx in (-1.0, 1.0):
            cpart((sx * 0.09, 0.98, 0.775), (0.05, 0.05, 0.04), nose_c)
            cpart((sx * 0.09, 0.915, 0.775), (0.03, 0.06, 0.03), spot)
            cpart((sx * 0.11, 1.10, 0.58), (0.08, 0.10, 0.06), coat)
            cpart((sx * 0.11, 1.14, 0.58), (0.05, 0.04, 0.04), spot)

        # Long counter-balance tail with dark tip
        self._ch_tail = Entity(parent=self._ch_body, position=(0.0, 0.74, -0.46))
        cpart((0.0, -0.02, -0.32), (0.09, 0.09, 0.64), coat, parent=self._ch_tail)
        cpart((0.0, -0.02, -0.66), (0.11, 0.11, 0.16), spot, parent=self._ch_tail)

        # Four slender running legs (proud of torso X=±0.20 so stride never Z-fights)
        self._ch_leg_fl = Entity(parent=self._ch_body, position=(-0.23, 0.52, 0.34))
        self._ch_leg_fr = Entity(parent=self._ch_body, position=(0.23, 0.52, 0.34))
        self._ch_leg_bl = Entity(parent=self._ch_body, position=(-0.23, 0.52, -0.34))
        self._ch_leg_br = Entity(parent=self._ch_body, position=(0.23, 0.52, -0.34))
        for leg_piv in (self._ch_leg_fl, self._ch_leg_fr, self._ch_leg_bl, self._ch_leg_br):
            cpart((0.0, -0.24, 0.0), (0.12, 0.48, 0.13), coat, parent=leg_piv)
            cpart((0.0, -0.48, 0.015), (0.14, 0.08, 0.19), belly, parent=leg_piv)

    def set_morph_form(self, form: str) -> None:
        """Toggle between human Explorer rig and active shapeshift rig ('werebear' or 'cheetah')."""
        norm = (form or "").strip().lower()
        if norm not in ("", "werebear", "cheetah"):
            norm = ""
        if norm == self.morph_form:
            return
        self.morph_form = norm
        self.body_pivot.enabled = (norm == "")
        self._werebear_root.enabled = (norm == "werebear")
        self._cheetah_root.enabled = (norm == "cheetah")
        self._sync_transforms()

    def set_visible(self, vis: bool) -> None:
        self.root.enabled = vis
        self.contact_shadow.enabled = vis

    def set_equipped_armor(
        self,
        armor_item=None,
        *,
        head_item=None,
        legs_item=None,
        offhand_item=None,
        hands_item=None,
        feet_item=None,
    ) -> None:
        """Reflect equipped Head, Chest, Leg, Hand and Foot Armor plus the Off-Hand Shield on the 3D explorer rig."""
        from assets.items import get_item
        from assets.monsters.visuals.equipment import (
            build_hand_foot_overlays,
            build_head_armor_overlays,
            build_held_shield_parts,
            resolve_armor_visual_spec,
        )

        def _item_key(it) -> str:
            if it is None:
                return ""
            return f"{getattr(it, 'item_id', '')}|{getattr(it, 'subtype', '')}"

        self.has_offhand = offhand_item is not None
        key = f"{_item_key(head_item)}/{_item_key(armor_item)}/{_item_key(legs_item)}/{_item_key(offhand_item)}/{_item_key(hands_item)}/{_item_key(feet_item)}"
        if key == self._equipped_armor_key:
            return
        self._equipped_armor_key = key

        for ent in self._armor_overlay_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._armor_overlay_parts.clear()

        def overlay(pos, sc, rgb, parent=None, rot=(0.0, 0.0, 0.0)) -> Entity:
            ent = Entity(
                parent=parent or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._armor_overlay_parts.append(ent)
            return ent

        def _palette(it, fallback_style: str) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str]:
            iid = str(getattr(it, "item_id", "") or "").lower()
            cat_it = get_item(iid)
            if cat_it is not None and hasattr(cat_it, "primary_rgb"):
                pr = tuple(cat_it.primary_rgb)
                ar = tuple(cat_it.accent_rgb)
                sl = tuple(max(12, int(c * 0.84)) for c in pr)
                acls = getattr(cat_it, "armor_class", "caster")
                st = "robe" if acls == "caster" else ("plate" if acls == "fighter" else "tunic")
                return pr, sl, ar, st
            sub = str(getattr(it, "subtype", "") or "").lower()
            return ARMOR_VISUAL_STYLES.get(iid, ARMOR_VISUAL_STYLES.get(sub, ARMOR_VISUAL_STYLES[fallback_style]))

        # 1. Chest Armor
        if armor_item is None:
            self._torso_mesh.color = color.rgb32(*_DEFAULT_EXPLORER_TORSO_RGB)
            self._arm_l_mesh.color = color.rgb32(*_DEFAULT_EXPLORER_SLEEVE_RGB)
            self._arm_r_mesh.color = color.rgb32(*_DEFAULT_EXPLORER_SLEEVE_RGB)
        else:
            torso_rgb, sleeve_rgb, trim_rgb, style, chest_shape, _ = resolve_armor_visual_spec(armor_item, "robe")
            self._torso_mesh.color = color.rgb32(*torso_rgb)
            self._arm_l_mesh.color = color.rgb32(*sleeve_rgb)
            self._arm_r_mesh.color = color.rgb32(*sleeve_rgb)
            if style == "robe":
                # Every overlay is >=0.015u proud of the layer beneath it on all four sides (torso ±0.28/±0.18)
                # Skirt Y=[0.245, 0.535] & hem Y=[0.225, 0.305] stay clear of all boot cuffs/buckles (<=0.200), plate knees (0.210) & waist sash (0.540)
                overlay((0.0, 0.39, 0.0), (0.62, 0.29, 0.44), torso_rgb)
                overlay((0.0, 0.265, 0.0), (0.66, 0.08, 0.48), trim_rgb)
                overlay((0.0, 0.78, 0.215), (0.14, 0.52, 0.04), trim_rgb)
                if chest_shape in ("mantle", "shroud", "houppelande"):
                    # Wide scholar shoulder mantle: +Y=1.085 clears torso top (1.07) by 0.015u; ±Z=0.195 clears torso (±0.18) and bandana (±0.21) by 0.015u
                    overlay((0.0, 1.02, 0.0), (0.72, 0.13, 0.39), sleeve_rgb)
                elif chest_shape in ("dalmatic", "vestment", "chasuble"):
                    overlay((0.0, 0.58, 0.0), (0.62, 0.08, 0.42), trim_rgb)   # ceremonial waist sash
            elif style == "plate":
                # Cuirass wraps the whole torso (bottom/top >=0.02u beyond 0.49/1.07) yet stays 0.015u clear of the scarf (±0.21)
                overlay((0.0, 0.78, 0.0), (0.62, 0.62, 0.39), torso_rgb)
                overlay((0.0, 0.86, 0.225), (0.26, 0.22, 0.04), trim_rgb)
                overlay((0.0, 0.08, 0.0), (0.24, 0.16, 0.26), trim_rgb, parent=self.arm_l_piv)
                overlay((0.0, 0.08, 0.0), (0.24, 0.16, 0.26), trim_rgb, parent=self.arm_r_piv)
                if chest_shape in ("gothic_plate", "maximilian_plate", "asymmetric_plate", "steel_cuirass"):
                    # Raised Gothic pauldron ridges
                    overlay((-0.02, 0.185, 0.0), (0.16, 0.06, 0.20), torso_rgb, parent=self.arm_l_piv)
                    overlay((0.02, 0.185, 0.0), (0.16, 0.06, 0.20), torso_rgb, parent=self.arm_r_piv)
            else:
                overlay((0.0, 0.55, 0.0), (0.59, 0.09, 0.39), trim_rgb)  # belt: 0.015u clear of the torso bottom (0.49)
                if chest_shape in ("studded_jerkin", "brigandine", "jack_of_plates"):
                    for ry in (0.74, 0.88):
                        overlay((0.0, ry, 0.205), (0.36, 0.05, 0.03), trim_rgb)
                elif chest_shape in ("buff_coat", "cuir_bouilli"):
                    overlay((0.0, 0.07, 0.0), (0.22, 0.10, 0.24), trim_rgb, parent=self.arm_l_piv)
                    overlay((0.0, 0.07, 0.0), (0.22, 0.10, 0.24), trim_rgb, parent=self.arm_r_piv)

        # 2. Head Armor (hides explorer hat & coral bandana when wearing a Helm, Hood, Crown, Wizard Hat, or Cap)
        if head_item is None:
            self._hat_brim.enabled = True
            self._hat_crown.enabled = True
            self._scarf.enabled = True
        else:
            self._hat_brim.enabled = False
            self._hat_crown.enabled = False
            self._scarf.enabled = False
            build_head_armor_overlays(overlay, head_item, self.body_pivot, "player")

        # 3. Leg Armor
        if legs_item is None:
            self._leg_l_mesh.color = color.rgb32(52, 60, 86)
            self._leg_r_mesh.color = color.rgb32(52, 60, 86)
            for sp_ent in self._sit_leg_parts:
                sp_ent.color = color.rgb32(52, 60, 86)
        else:
            l_rgb, _, l_acc, l_style = _palette(legs_item, "tunic")
            self._leg_l_mesh.color = color.rgb32(*l_rgb)
            self._leg_r_mesh.color = color.rgb32(*l_rgb)
            for sp_ent in self._sit_leg_parts:
                sp_ent.color = color.rgb32(*l_rgb)
            if l_style == "plate":
                overlay((0.0, -0.22, 0.12), (0.24, 0.14, 0.06), l_acc, parent=self.leg_l_piv)
                overlay((0.0, -0.22, 0.12), (0.24, 0.14, 0.06), l_acc, parent=self.leg_r_piv)

        # 4. Hand & Foot Armor (simple mitten / boot cubes tinted from the item RGB pair)
        build_hand_foot_overlays(
            overlay, hands_item, feet_item, (self.arm_l_piv, self.arm_r_piv), (self.leg_l_piv, self.leg_r_piv), "explorer"
        )
        boot_rgb = (68, 48, 34) if feet_item is None else _palette(feet_item, "tunic")[0]
        for sb_ent in self._sit_boot_parts:
            sb_ent.color = color.rgb32(*boot_rgb)

        # 5. Off-Hand Shield (held on left arm when equipped)
        self.has_shield = offhand_item is not None
        if offhand_item is not None:
            for sh_ent, _, _ in build_held_shield_parts(self.shield_l_piv, getattr(offhand_item, "item_id", None)):
                self._armor_overlay_parts.append(sh_ent)
        from world.mesh_utils import batch_entity_group_by_parent

        self._armor_overlay_parts = batch_entity_group_by_parent(self._armor_overlay_parts)

    def _finish_wave_unsheath(self, *, restore: bool = True) -> None:
        cb = self._on_wave_unsheath
        was_2h_wave = self.wave_two_handed_sequence or self.bow_sheath_sequence
        self.wave_two_handed_sequence = False
        self.bow_sheath_sequence = False
        self._on_wave_unsheath = None
        if was_2h_wave and restore and cb is not None:
            if bool(cb()):
                self.two_handed_grip = True

    def cancel_wave_unsheath(self) -> None:
        """Cancel any pending automatic 2H unsheath callback (e.g. manual sheath toggle or `/sit`)."""
        self.wave_two_handed_sequence = False
        self.bow_sheath_sequence = False
        self._on_wave_unsheath = None

    def set_emote(
        self,
        emote_id: str | None,
        *,
        two_handed_wave: bool = False,
        bow_sheath: bool = False,
        on_wave_unsheath=None,
    ) -> str | None:
        """Activate or clear a player emote (`/sit`, `/bow`, `/wave`)."""
        if self.wave_two_handed_sequence or self.bow_sheath_sequence:
            self._finish_wave_unsheath(restore=(emote_id != "sit"))
        self.active_emote = emote_id
        self.emote_timer = 0.0
        if emote_id == "wave" and two_handed_wave:
            self.wave_two_handed_sequence = True
            self._on_wave_unsheath = on_wave_unsheath
            self.two_handed_grip = False
        if emote_id == "bow" and bow_sheath:
            self.bow_sheath_sequence = True
            self._on_wave_unsheath = on_wave_unsheath
        if emote_id is not None:
            self.vx = 0.0
            self.vz = 0.0
            self.speed_ratio = 0.0
            if emote_id != "sit":
                self.sit_progress = 0.0
        self._sync_transforms()
        return self.active_emote

    def clear_emote(self, *, restore_weapon: bool = True) -> None:
        if self.active_emote is not None or self.wave_two_handed_sequence or self.bow_sheath_sequence:
            self._finish_wave_unsheath(restore=restore_weapon)
            self.active_emote = None
            self.emote_timer = 0.0
            self._sync_transforms()

    def set_ko_pose(self, style: str, elapsed: float) -> None:
        """Pose the rig `elapsed` seconds into a KO collapse of `style` (see `core/ko_pose.py`)."""
        if not self.ko_style:
            self.active_emote = None
            self.emote_timer = 0.0
            self.sit_progress = 0.0
        self.ko_style = style
        self.ko_time = max(0.0, float(elapsed))
        self.vx = self.vz = 0.0
        self.speed_ratio = 0.0
        self._sync_transforms()

    def clear_ko_pose(self) -> None:
        """Stand the rig back up (called on respawn)."""
        if self.ko_style:
            self.ko_style = ""
            self.ko_time = 0.0
            self._sync_transforms()

    def trigger_respawn_halo(self) -> None:
        """Show a glowing golden halo above the player's head for a few seconds."""
        from ui.spell_fx_shapes import REVIVE_HALO_SECONDS, build_revive_halo

        if self._respawn_halo_root is not None:
            destroy(self._respawn_halo_root)
        self._respawn_halo_root = build_revive_halo(self.body_pivot)
        self._respawn_halo_timer = REVIVE_HALO_SECONDS

    def _update_respawn_halo(self, dt: float) -> None:
        if self._respawn_halo_root is None:
            return
        from ui.spell_fx_shapes import animate_revive_halo

        self._respawn_halo_timer -= dt
        if self._respawn_halo_timer <= 0.0:
            destroy(self._respawn_halo_root)
            self._respawn_halo_root = None
            self._respawn_halo_timer = 0.0
            return
        animate_revive_halo(self._respawn_halo_root, self._respawn_halo_timer, dt)

    def teleport(self, x: float, z: float, facing_deg: float) -> None:
        self._finish_wave_unsheath(restore=True)
        self.active_emote = None
        self.emote_timer = 0.0
        self.sit_progress = 0.0
        self._leap = None
        self.x = x
        self.z = z
        gy, in_w = self.world.sample_ground(x, z)
        self.y = gy
        self.ground_y = gy
        self.vx = self.vy = self.vz = 0.0
        self.grounded = True
        self.in_water = in_w
        self.facing_deg = facing_deg
        self._sync_transforms()

    def blink_to(self, x: float, z: float) -> None:
        """Blink spell: instant step that keeps the current facing (and floor level in multi-storey spaces)."""
        self.x, self.z = x, z
        if hasattr(self.world, "sample_ground_3d"):
            gy, wet = self.world.sample_ground_3d(x, z, self.y)
        else:
            gy, wet = self.world.sample_ground(x, z)
        self.y = self.ground_y = gy
        self.in_water = wet
        self.vx = self.vy = self.vz = 0.0
        self.grounded = True
        self._sync_transforms()

    def start_leap(self, x: float, z: float) -> None:
        """Leap spell: arc to `(x, z)` over about half a second; input is ignored while airborne."""
        if hasattr(self.world, "sample_ground_3d"):
            ty, _ = self.world.sample_ground_3d(x, z, self.y)
        else:
            ty, _ = self.world.sample_ground(x, z)
        self._leap = (self.x, self.y, self.z, x, float(ty), z, 0.0)

    def _step_leap(self, dt: float) -> None:
        x0, y0, z0, x1, y1, z1, t = self._leap
        t = min(1.0, t + dt / 0.55)
        if t >= 1.0:
            self._leap = None
            self.blink_to(x1, z1)
            return
        self._leap = (x0, y0, z0, x1, y1, z1, t)
        self.x, self.z = x0 + (x1 - x0) * t, z0 + (z1 - z0) * t
        self.y = y0 + (y1 - y0) * t + 2.4 * math.sin(math.pi * t)
        self.grounded = False
        self._sync_transforms()

    def shove(self, vx: float, vz: float) -> None:
        """Knock the player off their feet along `(vx, vz)`."""
        self.vx, self.vz = float(vx), float(vz)
        self.vy = 3.0
        self.grounded = False

    def update_physics(
        self,
        dt: float,
        move_fwd: float,
        move_right: float,
        cam_yaw_deg: float,
        sprint: bool,
        jump: bool,
        speed_multiplier: float = 1.0,
        frozen: bool = False,
    ) -> None:
        """Apply camera-relative input, gravity, water and collisions for one frame, then update the rig."""
        dt = min(dt, 0.05)
        if frozen:
            self.vx = 0.0
            self.vy = 0.0
            self.vz = 0.0
            return
        if self._leap is not None:
            self._step_leap(dt)
            return

        if (self.active_emote is not None or self.sit_progress > 0.0) and (
            abs(move_fwd) > 1e-3 or abs(move_right) > 1e-3 or jump
        ):
            self._finish_wave_unsheath(restore=True)
            self.active_emote = None
            self.emote_timer = 0.0
            self.sit_progress = 0.0

        from core.chat_commands import EMOTE_REGISTRY, WAVE_2H_TOTAL_DURATION, compute_sit_progress

        self.sit_progress = compute_sit_progress(
            self.sit_progress,
            sitting_active=bool(self.active_emote == "sit" and self.grounded),
            dt=dt,
        )
        if self.active_emote is not None:
            spec_e = EMOTE_REGISTRY.get(self.active_emote)
            self.emote_timer += dt
            if spec_e is not None and not spec_e.looping and spec_e.duration_s > 0.0:
                dur_s = (
                    WAVE_2H_TOTAL_DURATION
                    if (self.active_emote == "wave" and self.wave_two_handed_sequence)
                    else spec_e.duration_s
                )
                if self.emote_timer >= dur_s:
                    self._finish_wave_unsheath(restore=True)
                    self.active_emote = None
                    self.emote_timer = 0.0

        # Camera looks along (+sin(yaw), +cos(yaw)) in Ursina (+Z = North)
        rad = math.radians(cam_yaw_deg)
        fwd_x, fwd_z = math.sin(rad), math.cos(rad)
        right_x, right_z = math.cos(rad), -math.sin(rad)

        wish_x = fwd_x * move_fwd + right_x * move_right
        wish_z = fwd_z * move_fwd + right_z * move_right
        wlen = math.hypot(wish_x, wish_z)
        if wlen > 1e-4:
            wish_x /= wlen
            wish_z /= wlen

        base_speed = (7.2 if sprint else 4.5) * max(0.15, float(speed_multiplier))
        if self.in_water and not self.water_walking:
            base_speed *= 0.65

        accel = 16.0 if self.grounded else 6.5
        blend = 1.0 - math.exp(-accel * dt)
        self.vx += (wish_x * base_speed - self.vx) * blend
        self.vz += (wish_z * base_speed - self.vz) * blend

        if jump and self.grounded:
            self.vy = 6.9
            self.grounded = False

        self.vy -= 18.0 * dt

        nx = self.x + self.vx * dt
        nz = self.z + self.vz * dt
        if hasattr(self.world, "resolve_collisions_3d"):
            nx, nz = self.world.resolve_collisions_3d(nx, nz, self.y)
        else:
            nx, nz = self.world.resolve_collisions(nx, nz)

        def _sample_g(qx: float, qz: float) -> tuple[float, bool]:
            if hasattr(self.world, "sample_ground_3d"):
                return self.world.sample_ground_3d(qx, qz, self.y)
            return self.world.sample_ground(qx, qz)

        if self.water_walking and isinstance(self.world, WorldData):
            bed = _sample_g

            def _sample_g(qx: float, qz: float) -> tuple[float, bool]:
                gy, wet = bed(qx, qz)
                return (max(gy, float(sample_water_level(qx, qz)) - self.water_sink), wet) if wet else (gy, wet)

        ngy, nw = _sample_g(nx, nz)
        if ngy > self.y + 0.72:
            gx_only, _ = _sample_g(nx, self.z)
            gz_only, _ = _sample_g(self.x, nz)
            if gx_only <= self.y + 0.72:
                nz = self.z
                self.vz = 0.0
                ngy, nw = _sample_g(nx, nz)
            elif gz_only <= self.y + 0.72:
                nx = self.x
                self.vx = 0.0
                ngy, nw = _sample_g(nx, nz)
            else:
                nx, nz = self.x, self.z
                self.vx = self.vz = 0.0
                ngy, nw = _sample_g(nx, nz)

        self.x = nx
        self.z = nz
        self.ground_y = ngy
        self.in_water = nw

        self.y += self.vy * dt
        if self.y <= ngy:
            self.y = ngy
            if self.vy < 0.0:
                self.vy = 0.0
            self.grounded = True
        else:
            if self.grounded and self.vy <= 0.0 and (self.y - ngy) < 0.45:
                self.y = ngy
            else:
                self.grounded = False

        h_spd = math.hypot(self.vx, self.vz)
        self.speed_ratio = min(1.0, h_spd / 6.5)
        if h_spd > 0.25:
            target_deg = math.degrees(math.atan2(self.vx, self.vz))
            diff = _wrap_deg(target_deg - self.facing_deg)
            self.facing_deg = _wrap_deg(self.facing_deg + diff * (1.0 - math.exp(-13.0 * dt)))
            if self.grounded:
                self.walk_phase += dt * (4.8 + h_spd * 1.45)
        else:
            self.walk_phase *= math.exp(-6.0 * dt)

        self._update_respawn_halo(dt)
        self._sync_transforms()

    def _sync_transforms(self) -> None:
        """Pose the rig from current state: walking, sitting, emotes, guarding, weapon carry and KO collapse."""
        from core.chat_commands import (
            BOW_DURATION,
            WAVE_DURATION,
            _smoothstep,
            compute_bow_amount,
            compute_two_handed_wave_state,
            compute_wave_pose,
        )

        self.root.position = (self.x, self.y, self.z)
        self.root.rotation_y = self.facing_deg

        if self.morph_form:
            self._sync_morph_transforms()
            return

        # 0. Knocked out: smooth collapse (kneel -> face-plant, or backward fall) held until respawn
        if self.ko_style:
            from core.ko_pose import apply_ko_pose, compute_ko_pose, rest_on_ground

            pose = compute_ko_pose(self.ko_style, self.ko_time, hip_h=0.50, prone_hip_h=0.20)
            self.leg_l_piv.enabled = True
            self.leg_r_piv.enabled = True
            self._sit_legs_root.enabled = False
            apply_ko_pose(pose, self.body_pivot, self.leg_l_piv, self.leg_r_piv, self.arm_l_piv, self.arm_r_piv)
            rest_on_ground(self.root, self.body_pivot)  # body stays visible on the ground, never clips through
            self.contact_shadow.position = (self.x, self.ground_y + 0.03, self.z)
            self.contact_shadow.rotation_y = self.facing_deg
            sh_w = 0.86 + 0.30 * pose.progress
            self.contact_shadow.scale = (sh_w, 0.03, sh_w)
            return

        # Off-hand shield is tucked away for the duration of a sheath -> bow -> unsheath sequence.
        self.shield_l_piv.enabled = not (self.bow_sheath_sequence and self.active_emote == "bow")

        # 1. Smooth 1.0s cross-legged sitting transition (and smooth stand-up)
        if self.sit_progress > 1e-3 and self.grounded:
            p = _smoothstep(self.sit_progress)
            self.body_pivot.position = (0.0, -0.34 * p, 0.0)
            self.body_pivot.rotation_x = 12.0 * math.sin(p * math.pi) + 5.0 * p
            if p >= 0.72:
                self.leg_l_piv.enabled = False
                self.leg_r_piv.enabled = False
                self._sit_legs_root.enabled = True
            else:
                k = p / 0.72
                self.leg_l_piv.enabled = True
                self.leg_r_piv.enabled = True
                self._sit_legs_root.enabled = False
                self.leg_l_piv.rotation = (-68.0 * k, -16.0 * k, 0.0)
                self.leg_r_piv.rotation = (-68.0 * k, 16.0 * k, 0.0)
            self.arm_l_piv.rotation = (-34.0 * p, 20.0 * p, -10.0 * p)
            self.arm_r_piv.rotation = (-34.0 * p, -20.0 * p, 10.0 * p)
            self.contact_shadow.position = (self.x, self.ground_y + 0.03, self.z)
            self.contact_shadow.rotation_y = self.facing_deg
            sh_w = 0.86 + 0.16 * p
            self.contact_shadow.scale = (sh_w, 0.03, sh_w)
            return

        # 2. Standing respectful /bow emote (legs stay upright & planted on ground while waist hinges forward)
        if self.active_emote == "bow" and self.grounded:
            bow_amt = compute_bow_amount(self.emote_timer, BOW_DURATION)
            bow_deg = 42.0 * bow_amt
            bow_rad = math.radians(bow_deg)
            hip_h = 0.50
            self.leg_l_piv.enabled = True
            self.leg_r_piv.enabled = True
            self._sit_legs_root.enabled = False
            self.body_pivot.position = (0.0, hip_h * (1.0 - math.cos(bow_rad)), -hip_h * math.sin(bow_rad))
            self.body_pivot.rotation_x = bow_deg
            self.leg_l_piv.rotation = (-bow_deg, 0.0, 0.0)
            self.leg_r_piv.rotation = (-bow_deg, 0.0, 0.0)
            self.arm_r_piv.rotation = (-38.0 * bow_amt, -32.0 * bow_amt, 26.0 * bow_amt)
            self.arm_l_piv.rotation = (14.0 * bow_amt, 0.0, -10.0 * bow_amt)
            self.contact_shadow.position = (self.x, self.ground_y + 0.03, self.z)
            self.contact_shadow.rotation_y = self.facing_deg
            self.contact_shadow.scale = (0.86, 0.03, 0.86)
            return

        # 3. Cheerful standing /wave emote (with held weapon in waving hand, or 2H sheath -> wave -> unsheath)
        if self.active_emote == "wave" and self.grounded:
            self.leg_l_piv.enabled = True
            self.leg_r_piv.enabled = True
            self._sit_legs_root.enabled = False
            self.body_pivot.position = (0.0, 0.0, 0.0)
            self.body_pivot.rotation_x = 0.0
            self.leg_l_piv.rotation = (0.0, 0.0, 0.0)
            self.leg_r_piv.rotation = (0.0, 0.0, 0.0)
            if self.wave_two_handed_sequence:
                phase, phase_p, env, osc = compute_two_handed_wave_state(self.emote_timer)
                if phase == "sheath":
                    if phase_p <= 0.65:
                        k = _smoothstep(phase_p / 0.65)
                        self.arm_r_piv.rotation = (-50.0 - 84.0 * k, -28.0 + 10.0 * k, 14.0 - 26.0 * k)
                        self.arm_l_piv.rotation = (-56.0 + 34.0 * k, 28.0 - 16.0 * k, -14.0 + 6.0 * k)
                    else:
                        k = _smoothstep((phase_p - 0.65) / 0.35)
                        self.arm_r_piv.rotation = (-134.0 * (1.0 - k), -18.0 * (1.0 - k), -12.0 * (1.0 - k))
                        self.arm_l_piv.rotation = (-22.0 * (1.0 - k), 12.0 * (1.0 - k), -8.0 * (1.0 - k))
                elif phase == "wave":
                    self.arm_r_piv.rotation = (-148.0 * env, 0.0, (14.0 + osc) * env)
                    self.arm_l_piv.rotation = (0.0, 0.0, -6.0 * env)
                else:
                    if phase_p <= 0.35:
                        k = _smoothstep(phase_p / 0.35)
                        self.arm_r_piv.rotation = (-134.0 * k, -18.0 * k, -12.0 * k)
                        self.arm_l_piv.rotation = (-22.0 * k, 12.0 * k, -8.0 * k)
                    else:
                        k = _smoothstep((phase_p - 0.35) / 0.65)
                        self.arm_r_piv.rotation = (-134.0 + 84.0 * k, -18.0 - 10.0 * k, -12.0 + 26.0 * k)
                        self.arm_l_piv.rotation = (-22.0 - 34.0 * k, 12.0 + 16.0 * k, -8.0 - 6.0 * k)
            elif self.holding_one_handed_weapon or self.dual_wield_grip:
                env, osc = compute_wave_pose(self.emote_timer, WAVE_DURATION)
                self.arm_r_piv.rotation = (-138.0 * env, 0.0, (-16.0 + osc * 0.85) * env)
                if self.dual_wield_grip:
                    self.arm_l_piv.rotation = (-26.0 * (1.0 - 0.35 * env), 8.0, 4.0 - 6.0 * env)
                else:
                    self.arm_l_piv.rotation = (0.0, 0.0, -6.0 * env)
            else:
                env, osc = compute_wave_pose(self.emote_timer, WAVE_DURATION)
                self.arm_r_piv.rotation = (-148.0 * env, 0.0, (14.0 + osc) * env)
                self.arm_l_piv.rotation = (0.0, 0.0, -6.0 * env)
            self.contact_shadow.position = (self.x, self.ground_y + 0.03, self.z)
            self.contact_shadow.rotation_y = self.facing_deg
            self.contact_shadow.scale = (0.86, 0.03, 0.86)
            return

        self.body_pivot.position = (0.0, 0.0, 0.0)
        self.body_pivot.rotation_x = 0.0
        self.leg_l_piv.enabled = True
        self.leg_r_piv.enabled = True
        self._sit_legs_root.enabled = False
        self.leg_l_piv.rotation = (0.0, 0.0, 0.0)
        self.leg_r_piv.rotation = (0.0, 0.0, 0.0)

        swing = math.sin(self.walk_phase) * 32.0 * self.speed_ratio if self.grounded else 18.0
        bob = abs(math.sin(self.walk_phase)) * 0.06 * self.speed_ratio if self.grounded else 0.0

        self.body_pivot.y = bob
        self.leg_l_piv.rotation_x = swing
        self.leg_r_piv.rotation_x = -swing
        if self.two_handed_grip:
            # Both hands reach forward and inward to grip an upright two-handed weapon hilt/haft!
            sway = math.sin(self.walk_phase) * 4.5 * self.speed_ratio if self.grounded else 0.0
            self.arm_l_piv.rotation = (-56.0 + sway, 28.0, -14.0)
            self.arm_r_piv.rotation = (-50.0 + sway, -28.0, 14.0)
        elif self.dual_wield_grip:
            # Agile dual-wield stance: both arms poised forward with a blade in each hand!
            self.arm_l_piv.rotation = (-26.0 - swing * 0.55, 8.0, 4.0)
            self.arm_r_piv.rotation = (-26.0 + swing * 0.55, -8.0, -4.0)
        elif self.holding_one_handed_weapon:
            # Poise right arm slightly forward to grip the carried 1H weapon / upright staff (matching Fennick's carry)
            self.arm_l_piv.rotation = (-swing * 0.85, 0.0, 0.0)
            self.arm_r_piv.rotation = (-20.0 + swing * 0.35, 0.0, 0.0)
        else:
            self.arm_l_piv.rotation = (-swing * 0.85, 0.0, 0.0)
            self.arm_r_piv.rotation = (swing * 0.85, 0.0, 0.0)

        # Gentle raise of the off-hand shield in front of the body while guarding (right mouse held).
        from core.blocking import apply_raised_arm_pose

        apply_raised_arm_pose(self.arm_l_piv, self.shield_raise)

        if self.thrust_t > 1e-4 and self.grounded:
            # Fencing lunge: front foot forward, rear leg extended, sword arm straight out, off-hand flung back.
            from core.thrust_pose import HIP_Y, compute_thrust_pose

            tp = compute_thrust_pose(self.thrust_t)
            lean = math.radians(tp.body_pitch)
            self.body_pivot.position = (
                0.0,
                -tp.body_drop + HIP_Y * (1.0 - math.cos(lean)),
                tp.body_fwd - HIP_Y * math.sin(lean),
            )
            self.body_pivot.rotation_x = tp.body_pitch
            self.leg_r_piv.rotation = (tp.leg_front_x, 0.0, 0.0)
            self.leg_l_piv.rotation = (tp.leg_back_x, 0.0, 0.0)
            self.arm_r_piv.rotation = (tp.arm_sword_x, 0.0, 0.0)
            self.arm_l_piv.rotation = tp.arm_off

        jump_h = max(0.0, self.y - self.ground_y)
        sc = max(0.40, 1.0 - jump_h * 0.20)
        self.contact_shadow.position = (self.x, self.ground_y + 0.03, self.z)
        self.contact_shadow.rotation_y = self.facing_deg
        self.contact_shadow.scale = (0.86 * sc, 0.03, 0.86 * sc)

    def _sync_morph_transforms(self) -> None:
        """Animate the active Werebear or Cheetah morph rig (walk, claw swipe, forearm block, KO)."""
        from core.blocking import smooth

        jump_h = max(0.0, self.y - self.ground_y)
        sc = max(0.40, 1.0 - jump_h * 0.20)
        self.contact_shadow.position = (self.x, self.ground_y + 0.03, self.z)
        self.contact_shadow.rotation_y = self.facing_deg

        if self.morph_form == "werebear":
            if self.ko_style:
                from core.ko_pose import apply_ko_pose, compute_ko_pose, rest_on_ground

                pose = compute_ko_pose(self.ko_style, self.ko_time, hip_h=0.50, prone_hip_h=0.24)
                apply_ko_pose(
                    pose,
                    self._wb_body,
                    self._wb_leg_l,
                    self._wb_leg_r,
                    self._wb_arm_l,
                    self._wb_arm_r,
                )
                rest_on_ground(self.root, self._wb_body)
                sh_w = 1.24 + 0.34 * pose.progress
                self.contact_shadow.scale = (sh_w, 0.03, sh_w)
                return

            swing = math.sin(self.walk_phase) * 26.0 * self.speed_ratio if self.grounded else 14.0
            bob = abs(math.sin(self.walk_phase)) * 0.07 * self.speed_ratio if self.grounded else 0.0
            self._wb_body.position = (0.0, bob, 0.0)
            self._wb_body.rotation = (6.0 * self.speed_ratio, 0.0, 0.0)
            self._wb_leg_l.rotation = (swing, 0.0, 0.0)
            self._wb_leg_r.rotation = (-swing, 0.0, 0.0)

            # Base arm swing
            la = [-swing * 0.75 - 12.0, 0.0, -8.0]
            ra = [swing * 0.75 - 12.0, 0.0, 8.0]

            # Forearm blocking: raise both thick bear forearms up across the chest
            if self.shield_raise > 1e-3:
                k = smooth(self.shield_raise)
                la = [la[0] * (1.0 - k) - 78.0 * k, 42.0 * k, -18.0 * k]
                ra = [ra[0] * (1.0 - k) - 78.0 * k, -42.0 * k, 18.0 * k]

            # Alternating heavy claw swipe
            if self.morph_swing_t > 1e-3:
                arc = math.sin(self.morph_swing_t * math.pi)
                if self.morph_swing_side >= 0:
                    ra = [-95.0 * arc - 15.0, -34.0 * arc, 24.0 * arc]
                    self._wb_body.rotation_y = -18.0 * arc
                else:
                    la = [-95.0 * arc - 15.0, 34.0 * arc, -24.0 * arc]
                    self._wb_body.rotation_y = 18.0 * arc

            self._wb_arm_l.rotation = tuple(la)
            self._wb_arm_r.rotation = tuple(ra)
            self.contact_shadow.scale = (1.24 * sc, 0.03, 1.24 * sc)
            return

        # Cheetah quadruped animation
        if self.ko_style:
            prog = min(1.0, self.ko_time / 0.45)
            self._ch_body.position = (0.0, -0.28 * prog, 0.0)
            self._ch_body.rotation = (0.0, 0.0, 82.0 * prog)
            self._ch_leg_fl.rotation = (18.0 * prog, 0.0, 0.0)
            self._ch_leg_fr.rotation = (-18.0 * prog, 0.0, 0.0)
            self._ch_leg_bl.rotation = (-22.0 * prog, 0.0, 0.0)
            self._ch_leg_br.rotation = (22.0 * prog, 0.0, 0.0)
            self._ch_tail.rotation = (0.0, 0.0, 0.0)
            self.contact_shadow.scale = (1.10, 0.03, 1.26)
            return

        # Long, powerful bounding gallop: fewer lopes per unit distance, stronger
        # outward reach (-50 deg) than inward tuck (+30 deg), single airborne lift per bound.
        stride_phase = self.walk_phase * self.CHEETAH_STRIDE_PHASE_SCALE
        sr = self.speed_ratio
        if self.grounded:
            s_lead = math.sin(stride_phase)
            s_trail = math.sin(stride_phase - 0.35)
            lead = (40.0 * s_lead - 10.0 * s_lead * s_lead) * sr
            trail = (40.0 * s_trail - 10.0 * s_trail * s_trail) * sr
            bob = (0.5 - 0.5 * s_lead) * 0.11 * sr
            pitch = math.cos(stride_phase) * 9.0 * sr
            fl_rx, fr_rx = lead, trail
            bl_rx, br_rx = -trail, -lead
        else:
            bob = 0.0
            pitch = -10.0
            fl_rx, fr_rx = -34.0, -28.0
            bl_rx, br_rx = 30.0, 36.0
        self._ch_body.position = (0.0, bob, 0.0)
        self._ch_body.rotation = (pitch, 0.0, 0.0)
        self._ch_leg_fl.rotation = (fl_rx, 0.0, 0.0)
        self._ch_leg_fr.rotation = (fr_rx, 0.0, 0.0)
        self._ch_leg_bl.rotation = (bl_rx, 0.0, 0.0)
        self._ch_leg_br.rotation = (br_rx, 0.0, 0.0)
        self._ch_tail.rotation = (
            12.0 - 18.0 * sr - pitch * 0.65,
            math.sin(stride_phase * 0.85) * 10.0 * sr,
            0.0,
        )

        # Quick front-paw lunge claw swipe
        if self.morph_swing_t > 1e-3:
            arc = math.sin(self.morph_swing_t * math.pi)
            self._ch_body.position = (0.0, bob + 0.06 * arc, 0.14 * arc)
            if self.morph_swing_side >= 0:
                self._ch_leg_fr.rotation = (-78.0 * arc, -18.0 * arc, 0.0)
            else:
                self._ch_leg_fl.rotation = (-78.0 * arc, 18.0 * arc, 0.0)

        self.contact_shadow.scale = (0.82 * sc, 0.03, 1.26 * sc)


class CameraRig:
    """Smooth exponential-damped isometric-only camera (the sole supported view)."""

    MODES = ("isometric",)
    MODE_LABELS = {"isometric": "ISOMETRIC"}
    ISO_FOV = 48.0
    ISO_DIST = 20.5
    MIN_ZOOM = 0.40
    MAX_ZOOM = 1.75
    DEFAULT_PITCH = 34.0
    PITCH_BOUNDS = (22.0, 56.0)

    def __init__(self, yaw_deg: float = -14.0, mode: str = "isometric") -> None:
        self.mode_idx: int = 0
        self.yaw_deg: float = yaw_deg
        self.target_yaw_deg: float = yaw_deg
        self.pitch_deg: float = self.DEFAULT_PITCH
        self.target_pitch_deg: float = self.pitch_deg
        self.zoom: float = 1.0
        self.target_zoom: float = 1.0

        self.focus = Vec3(0, 0, 0)
        self._initialized = False
        self._reframe_timer: float = 0.0  # >0 while a smooth V re-frame is easing (slower angular rate)

    @property
    def mode(self) -> str:
        return "isometric"

    def _default_pitch(self) -> float:
        return self.DEFAULT_PITCH

    def snap_to(self, player: ExplorerController, yaw_deg: float | None = None, frame_room: bool = True) -> None:
        if yaw_deg is not None:
            self.yaw_deg = self.target_yaw_deg = yaw_deg
        self.pitch_deg = self.target_pitch_deg = self._default_pitch()
        self.zoom = self.target_zoom
        self.focus = Vec3(player.x, player.y, player.z)
        self._initialized = True

        bounds = self._bounds_for(getattr(player, "world", None), player.x, player.y, player.z) if frame_room else None
        if bounds is not None:
            # Indoors: frame the whole room diagonally, then ease in (the damped update() does the sweep).
            yaw, pitch, zoom = room_entry_framing(player.facing_deg if yaw_deg is None else yaw_deg, bounds)
            self.target_yaw_deg = yaw
            self.yaw_deg = yaw - ROOM_FRAME_SWEEP_DEG
            self.target_pitch_deg = pitch
            self.pitch_deg = min(self._pitch_bounds()[1], pitch + 8.0)
            self.target_zoom = zoom
            self.zoom = zoom

    def reframe(self, player: ExplorerController, yaw_deg: float | None = None) -> None:
        """Smoothly re-center behind the explorer (the `V` key): shortest-arc yaw, eased pitch/zoom.

        Unlike `snap_to`, nothing jumps: only the *targets* change and the damped `update()` eases toward
        them at a gentler rate for ~1.1s, so even a 180 degree turn sweeps instead of cutting.
        """
        face = player.facing_deg if yaw_deg is None else yaw_deg
        bounds = self._bounds_for(getattr(player, "world", None), player.x, player.y, player.z)
        if bounds is not None:
            goal_yaw, goal_pitch, goal_zoom = room_entry_framing(face, bounds)
        else:
            goal_yaw, goal_pitch, goal_zoom = face, self._default_pitch(), self.target_zoom
        # Shortest arc: never spin the long way round.
        self.target_yaw_deg = self.yaw_deg + _wrap_deg(goal_yaw - self.yaw_deg)
        self.target_pitch_deg = goal_pitch
        self.target_zoom = goal_zoom
        self._reframe_timer = REFRAME_EASE_SECONDS
    @staticmethod
    def _bounds_for(world, x: float, y: float, z: float):
        if world is None:
            return None
        if hasattr(world, "camera_bounds_for_pos"):
            return world.camera_bounds_for_pos(x, y, z)
        if hasattr(world, "camera_bounds_for_y"):
            return world.camera_bounds_for_y(y)
        return getattr(world, "camera_bounds", None)

    def _pitch_bounds(self) -> tuple[float, float]:
        return self.PITCH_BOUNDS

    def orbit(self, dyaw_deg: float, dpitch_deg: float = 0.0) -> None:
        self.target_yaw_deg += dyaw_deg
        min_p, max_p = self._pitch_bounds()
        self.target_pitch_deg = max(min_p, min(max_p, self.target_pitch_deg + dpitch_deg))

    def adjust_zoom(self, factor: float) -> None:
        self.target_zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, self.target_zoom * factor))

    @property
    def extra_distance(self) -> float:
        """Extra outdoor camera distance beyond default `ISO_DIST` when zoomed out (0 when zoomed in)."""
        return max(0.0, self.ISO_DIST / max(0.1, self.zoom) - self.ISO_DIST)

    def update(self, dt: float, player: ExplorerController, world: WorldData, allow_input: bool = True) -> None:
        """Follow the player with the isometric camera, applying drag and zoom input and keeping it inside interiors."""
        dt = min(dt, 0.05)
        if not self._initialized:
            self.snap_to(player)

        if allow_input:
            yaw_in = (1.0 if (held_keys["right arrow"] or held_keys["e"]) else 0.0) - (
                1.0 if (held_keys["left arrow"] or held_keys["q"]) else 0.0
            )
            pitch_in = (1.0 if held_keys["up arrow"] else 0.0) - (1.0 if held_keys["down arrow"] else 0.0)
            if yaw_in != 0.0 or pitch_in != 0.0:
                self._reframe_timer = 0.0
                self.orbit(yaw_in * 88.0 * dt, pitch_in * 44.0 * dt)

            if mouse.right:
                self._reframe_timer = 0.0
                self.orbit(mouse.velocity[0] * 200.0, -mouse.velocity[1] * 140.0)

        min_p, max_p = self._pitch_bounds()
        self.target_pitch_deg = max(min_p, min(max_p, self.target_pitch_deg))

        ang_rate = REFRAME_ANG_RATE if self._reframe_timer > 0.0 else 12.0
        self._reframe_timer = max(0.0, self._reframe_timer - dt)
        k_ang = 1.0 - math.exp(-ang_rate * dt)
        k_pos = 1.0 - math.exp(-10.0 * dt)
        self.yaw_deg += (self.target_yaw_deg - self.yaw_deg) * k_ang
        self.pitch_deg = max(min_p, min(max_p, self.pitch_deg + (self.target_pitch_deg - self.pitch_deg) * k_ang))
        self.zoom += (self.target_zoom - self.zoom) * k_ang

        target_f = Vec3(player.x, player.y, player.z)
        self.focus += (target_f - self.focus) * k_pos

        yaw_r = math.radians(self.yaw_deg)
        pitch_r = math.radians(self.pitch_deg)

        player.set_visible(True)
        cutaway = bool(getattr(world, "camera_cutaway", False))
        camera.fov = CUTAWAY_FOV if cutaway else self.ISO_FOV
        bounds = (
            world.camera_bounds_for_pos(self.focus.x, self.focus.y, self.focus.z)
            if hasattr(world, "camera_bounds_for_pos")
            else (
                world.camera_bounds_for_y(self.focus.y)
                if hasattr(world, "camera_bounds_for_y")
                else getattr(world, "camera_bounds", None)
            )
        )
        if bounds is not None and cutaway:
            bounds = getattr(world, "camera_cutaway_bounds", bounds)
        if bounds is not None:
            # Indoor zones: keep the camera inside the (raised) room and always aim at the explorer.
            pos, look_p, look_yaw = indoor_isometric_pose(
                (self.focus.x, self.focus.y, self.focus.z),
                self.yaw_deg,
                self.pitch_deg,
                self.zoom,
                bounds,
                base_dist=CUTAWAY_DIST if cutaway else INDOOR_ISO_DIST,
            )
            camera.position = Vec3(*pos)
            camera.rotation = (look_p, look_yaw, 0.0)
            return

        dist = self.ISO_DIST / self.zoom
        horiz = dist * math.cos(pitch_r)
        pos = Vec3(
            self.focus.x - horiz * math.sin(yaw_r),
            self.focus.y + 0.8 + dist * math.sin(pitch_r),
            self.focus.z - horiz * math.cos(yaw_r),
        )
        camera.position = pos
        look_p = math.degrees(math.atan2(pos.y - (self.focus.y + 0.55), max(0.1, horiz)))
        camera.rotation = (look_p, self.yaw_deg, 0.0)
