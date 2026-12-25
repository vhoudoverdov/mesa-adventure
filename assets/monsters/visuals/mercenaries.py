"""Hired companion 3D rigs (Barbarian Torvald, Rogue Vex & Hedge-Mage Fennick) with dynamic equipment."""
from __future__ import annotations

import math
import textwrap
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from core.blocking import apply_raised_arm_pose
from core.ko_pose import apply_ko_pose, compute_ko_pose
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate
from assets.monsters.visuals.equipment import (
    _classify_merc_weapon_mode,
    _merc_equip_snapshot,
    build_hand_foot_overlays,
    build_head_armor_overlays,
    animate_staff_tip_fx,
    build_held_shield_parts,
    build_held_weapon_parts,
    resolve_armor_visual_palette,
)


def _ko_weapon_pivots(vis) -> list[tuple[Entity, float, Entity | None]]:
    """Held-weapon pivots to drop on KO as (pivot, side, arm it hangs from). Shields stay on the arm."""
    mode = getattr(vis, "_weapon_mode", "")
    if mode == "two_handed":
        return [(vis.weapon_2h_piv, 1.0, None)]
    if mode == "dual_wield":
        return [(vis.weapon_r_piv, 1.0, vis.arm_r), (vis.weapon_l_piv, -1.0, vis.arm_l)]
    if mode == "one_handed":
        return [(vis.weapon_r_piv, 1.0, vis.arm_r)]
    return []


def _restore_merc_weapons(vis) -> None:
    """Put dropped weapon pivots back in the hands (revival / rig reuse)."""
    saved = getattr(vis, "_ko_weapon_saved", None)
    if not saved:
        return
    for piv, (parent, pos, rot, *_rest) in saved.items():
        piv.parent = parent
        piv.position = pos
        piv.rotation = rot
    vis._ko_weapon_saved = None


def _drop_merc_weapons(vis, style: str, elapsed: float) -> None:
    """Let go of the held weapon(s): they leave the hands, fall and settle on the ground beside the body."""
    from core.ko_pose import blend_ko_weapon, ko_weapon_rest

    saved = getattr(vis, "_ko_weapon_saved", None)
    if saved is None:
        saved = {}
        for piv, side, arm in _ko_weapon_pivots(vis):
            start_pos = tuple(piv.get_position(vis.root))
            arm_pitch = float(arm.rotation_x) if arm is not None else 0.0
            start_rot = (arm_pitch + float(piv.rotation_x), 0.0, 0.0) if arm is not None else (float(piv.rotation_x), 0.0, 0.0)
            saved[piv] = (piv.parent, tuple(piv.position), tuple(piv.rotation), start_pos, start_rot, side)
            piv.parent = vis.root
        vis._ko_weapon_saved = saved
    two_handed = getattr(vis, "_weapon_mode", "") == "two_handed"
    for piv, (_parent, _pos, _rot, start_pos, start_rot, side) in saved.items():
        pos, rot = blend_ko_weapon(start_pos, start_rot, ko_weapon_rest(style, side, two_handed), elapsed)
        piv.position = pos
        piv.rotation = rot


def _apply_merc_ko(vis, m: Monster, hip_h: float) -> None:
    """Pose a fallen mercenary rig: kneel-then-face-plant or backward-fall collapse, held while it lingers."""
    style = str(m.ko_style or "")
    if not style:
        _drop_merc_weapons(vis, "kneel", float(m.death_timer))
        vis.body_pivot.rotation = (-90.0 * min(1.0, m.death_timer / 0.45), 0.0, 0.0)
        return
    _drop_merc_weapons(vis, style, float(m.ko_timer))
    pose = compute_ko_pose(style, float(m.ko_timer), hip_h=hip_h, prone_hip_h=0.22)
    apply_ko_pose(pose, vis.body_pivot, vis.leg_l, vis.leg_r, vis.arm_l, vis.arm_r)


class BarbarianMercenaryVisual:
    """Fur-clad northern Barbarian mercenary that dynamically renders any equipped weapon
    (1H, two-handed both-hands grip, or dual-wield) and equipped head/chest/leg armor."""

    _DEFAULT_TORSO_RGB = (218, 174, 142)
    _DEFAULT_SLEEVE_RGB = (218, 174, 142)
    _DEFAULT_LEG_RGB = (78, 52, 34)

    REVIVE_HALO_Y = 2.14  # clears the horned helm

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Barbarian Mercenary rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.17
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, ...] | None = None
        self._weapon_mode: str = "two_handed"
        self._weapon_tip_fx = None
        self._was_flashing: bool | None = False

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        skin = self._DEFAULT_TORSO_RGB
        tiger_orange = (224, 122, 34)
        tiger_bright = (242, 146, 48)
        tiger_stripe = (30, 22, 18)
        leather = self._DEFAULT_LEG_RGB
        steel_dk = (66, 70, 80)
        beard = (142, 74, 34)
        horn = (228, 218, 192)
        brass = (218, 172, 54)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False, alpha: int | None = None) -> Entity:
            col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append([e, rgb])
            return e

        # Sturdy tiger-fur-trimmed boots & legs
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.16, 0.54, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.16, 0.54, 0.0))
        self._leg_meshes: list[Entity] = []
        for leg in (self.leg_l, self.leg_r):
            self._leg_meshes.append(part((0.0, -0.22, 0.0), (0.22, 0.44, 0.24), leather, par=leg))
            part((0.0, -0.44, 0.01), (0.26, 0.16, 0.29), tiger_orange, par=leg)
            part((0.0, -0.44, 0.168), (0.22, 0.04, 0.02), tiger_stripe, par=leg)

        # Broad muscular torso + default barbarian war-belt & orange tiger-striped fur mantle
        self._torso_mesh = part((0.0, 0.96, 0.0), (0.62, 0.68, 0.38), skin)
        self._default_chest_parts: list[Entity] = [
            part((0.0, 0.68, 0.0), (0.67, 0.14, 0.43), leather),
            part((0.0, 0.68, 0.225), (0.18, 0.12, 0.035), brass),
            part((0.0, 0.96, 0.02), (0.64, 0.52, 0.40), tiger_orange, rot=(0, 0, 8)),
            part((0.0, 1.28, -0.02), (0.84, 0.22, 0.48), tiger_bright),
            part((0.0, 0.93, -0.23), (0.58, 0.70, 0.10), tiger_orange),
        ]
        for sy_o, sx_o, sw_o in ((1.10, -0.10, 0.42), (0.98, 0.08, 0.46), (0.86, -0.06, 0.42), (0.76, 0.06, 0.36)):
            self._default_chest_parts.append(part((sx_o, sy_o, 0.242), (sw_o, 0.045, 0.024), tiger_stripe, rot=(0, 0, 8)))
        for sx_s in (-0.30, -0.10, 0.10, 0.30):
            self._default_chest_parts.append(part((sx_s, 1.404, -0.02), (0.06, 0.022, 0.46), tiger_stripe))
            self._default_chest_parts.append(part((sx_s, 1.28, 0.236), (0.06, 0.18, 0.022), tiger_stripe))
        for sy_c in (1.16, 1.00, 0.84, 0.68):
            self._default_chest_parts.append(part((0.0, sy_c, -0.294), (0.52, 0.05, 0.022), tiger_stripe))

        # Head, expressive eyes (white sclera, steel-blue iris, fiery brows), braided beard & horned northern helm
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.43, 0.0))
        part((0.0, 0.19, 0.0), (0.40, 0.38, 0.38), skin, par=self.head_pivot)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.092, 0.22, 0.197), (0.078, 0.060, 0.018), (242, 240, 236), par=self.head_pivot)
            part((sgn * 0.090, 0.22, 0.211), (0.044, 0.042, 0.014), (66, 106, 148), par=self.head_pivot)
            part((sgn * 0.094, 0.275, 0.199), (0.092, 0.026, 0.018), beard, par=self.head_pivot)
        part((0.0, 0.04, 0.175), (0.32, 0.20, 0.12), beard, par=self.head_pivot)
        self._default_head_parts: list[Entity] = [
            part((0.0, 0.39, 0.0), (0.44, 0.16, 0.44), steel_dk, par=self.head_pivot),
            part((-0.26, 0.47, 0.02), (0.10, 0.22, 0.10), horn, par=self.head_pivot, rot=(0, 0, 32)),
            part((0.26, 0.47, 0.02), (0.10, 0.22, 0.10), horn, par=self.head_pivot, rot=(0, 0, -32)),
        ]

        # Muscular arms with tiger-fur cuffs
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.44, 1.22, 0.0))
        self._arm_l_mesh = part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), skin, par=self.arm_l)
        part((0.0, -0.38, 0.0), (0.23, 0.14, 0.24), tiger_orange, par=self.arm_l)
        part((0.0, -0.38, 0.13), (0.20, 0.04, 0.03), tiger_stripe, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.44, 1.22, 0.0))
        self._arm_r_mesh = part((0.0, -0.22, 0.0), (0.20, 0.48, 0.22), skin, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.23, 0.14, 0.24), tiger_orange, par=self.arm_r)
        part((0.0, -0.38, 0.13), (0.20, 0.04, 0.03), tiger_stripe, par=self.arm_r)

        # Dynamic weapon attachment pivots: right hand, left hand (dual-wield / shield), and centered 2H grip
        self.weapon_r_piv = Entity(parent=self.arm_r, position=(0.0, -0.44, 0.06))
        self.weapon_l_piv = Entity(parent=self.arm_l, position=(0.0, -0.44, 0.06))
        self.weapon_2h_piv = Entity(parent=self.body_pivot, position=(0.0, 1.02, 0.42), rotation=(-88.0, 0.0, 0.0))

        # Whirlwind slash ring visual (enabled only during Whirlwind spin!)
        self.whirlwind_ring = part((0.0, 0.92, 0.0), (2.9, 0.10, 2.9), (242, 224, 168), rot=(0, 45, 0), emissive=True, alpha=110)
        self.whirlwind_ring.enabled = False

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.94, 0.03, 0.94),
            color=color.rgba32(12, 16, 14, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.156, 0.015), color=color.rgba32(12, 20, 16, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.15, 0.010), color=color.rgb32(76, 232, 134), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(158, 250, 186), enabled=False),
            10,
        )
        self.bubble_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 238), enabled=False),
            11,
        )
        self.bubble_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(28, 24, 22), use_tags=False, enabled=False),
            12,
        )
        self._last_bubble: str = ""
        self._allow_speech_ui: bool = True
        self._sync_equipped_gear()

    def _set_base_part_rgb(self, target_ent: Entity, rgb: tuple[int, int, int]) -> None:
        target_ent.color = color.rgb32(*rgb)
        for pair in self._parts:
            if pair[0] is target_ent:
                pair[1] = rgb
                break

    def _sync_equipped_gear(self) -> None:
        """Rebuild the weapon, off hand and armour parts when the mercenary's equipment snapshot changes."""
        key = _merc_equip_snapshot(self.monster)
        if key == self._equipped_key:
            return
        self._equipped_key = key
        for ent, _, _ in self._equip_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._equip_parts.clear()

        inv = getattr(self.monster, "inventory", None)
        eq_wpn = inv.get_equipped("weapon") if inv is not None else None
        eq_off = inv.get_equipped("offhand") if inv is not None else None
        eq_head = inv.get_equipped("armor", "head") if inv is not None else None
        eq_chest = inv.get_equipped("armor", "chest") if inv is not None else None
        eq_legs = inv.get_equipped("armor", "legs") if inv is not None else None
        eq_hands = inv.get_equipped("armor", "hands") if inv is not None else None
        eq_feet = inv.get_equipped("armor", "feet") if inv is not None else None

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
            self._equip_parts.append((ent, rgb, False))
            return ent

        # 1. Weapon & Offhand
        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        self._weapon_tip_fx = None
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        if self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self._weapon_tip_fx = getattr(self.weapon_2h_piv, "_staff_tip_fx", None)
            self.weapon_2h_piv.position = (0.0, 1.02, 0.42)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
            self.arm_l.rotation = (-74.0, 0.0, -44.0)
            self.arm_r.rotation = (-66.0, 0.0, 44.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-12.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-12.0, 0.0, 0.0)
            self.arm_l.rotation = (-24.0, 8.0, 4.0)
            self.arm_r.rotation = (-24.0, -8.0, -4.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts_r)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-32.0, 0.0, 0.0)
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (-18.0, 0.0, 0.0)
        else:
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (0.0, 0.0, 0.0)

        if eq_off is not None and self._weapon_mode in ("one_handed", "unarmed"):
            self._equip_parts.extend(build_held_shield_parts(self.weapon_l_piv, getattr(eq_off, "item_id", None)))
            self.weapon_l_piv.rotation = (0.0, 0.0, 0.0)

        # 2. Chest Armor
        for dp in self._default_chest_parts:
            dp.enabled = eq_chest is None
        if eq_chest is None:
            self._set_base_part_rgb(self._torso_mesh, self._DEFAULT_TORSO_RGB)
            self._set_base_part_rgb(self._arm_l_mesh, self._DEFAULT_SLEEVE_RGB)
            self._set_base_part_rgb(self._arm_r_mesh, self._DEFAULT_SLEEVE_RGB)
        else:
            torso_rgb, sleeve_rgb, trim_rgb, style = resolve_armor_visual_palette(eq_chest, "robe")
            self._set_base_part_rgb(self._torso_mesh, torso_rgb)
            self._set_base_part_rgb(self._arm_l_mesh, sleeve_rgb)
            self._set_base_part_rgb(self._arm_r_mesh, sleeve_rgb)
            if style == "robe":
                overlay((0.0, 0.44, 0.0), (0.64, 0.36, 0.42), torso_rgb)
                overlay((0.0, 0.29, 0.0), (0.66, 0.08, 0.44), trim_rgb)
                overlay((0.0, 0.96, 0.212), (0.15, 0.62, 0.032), trim_rgb)
            elif style == "plate":
                overlay((0.0, 0.98, 0.0), (0.66, 0.56, 0.42), torso_rgb)
                overlay((0.0, 1.02, 0.232), (0.26, 0.22, 0.032), trim_rgb)
                overlay((0.0, 0.03, 0.0), (0.25, 0.16, 0.27), trim_rgb, parent=self.arm_l)
                overlay((0.0, 0.03, 0.0), (0.25, 0.16, 0.27), trim_rgb, parent=self.arm_r)
            else:
                overlay((0.0, 0.68, 0.0), (0.66, 0.10, 0.42), trim_rgb)

        # 3. Head Armor
        for hp in self._default_head_parts:
            hp.enabled = eq_head is None
        if eq_head is not None:
            build_head_armor_overlays(overlay, eq_head, self.head_pivot, "barbarian")

        # 4. Leg Armor
        if eq_legs is None:
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, self._DEFAULT_LEG_RGB)
        else:
            l_rgb, _, l_acc, l_style = resolve_armor_visual_palette(eq_legs, "tunic")
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, l_rgb)
            if l_style == "plate":
                overlay((0.0, -0.20, 0.142), (0.24, 0.14, 0.036), l_acc, parent=self.leg_l)
                overlay((0.0, -0.20, 0.142), (0.24, 0.14, 0.036), l_acc, parent=self.leg_r)

        # 5. Hand & Foot Armor (simple mitten / boot cubes tinted from the item RGB pair)
        build_hand_foot_overlays(overlay, eq_hands, eq_feet, (self.arm_l, self.arm_r), (self.leg_l, self.leg_r), "barbarian")

        self._was_flashing = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Barbarian Mercenary for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self._sync_equipped_gear()
        if m.alive:
            _restore_merc_weapons(self)
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            _apply_merc_ko(self, m, hip_h=0.54)
            self.whirlwind_ring.enabled = False
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        ww_t = float(getattr(m, "whirlwind_timer", 0.0))
        if ww_t > 0.0:
            spin = float(getattr(m, "whirlwind_spin_deg", time_s * 960.0))
            self.root.rotation_y = m.facing_deg + spin
            self.body_pivot.rotation = (0.0, 0.0, 0.0)
            if self._weapon_mode == "two_handed":
                self.arm_l.rotation = (-82.0, 0.0, -48.0)
                self.arm_r.rotation = (-82.0, 0.0, 48.0)
                self.weapon_2h_piv.position = (0.0, 1.12, 0.44)
                self.weapon_2h_piv.rotation = (-4.0, 0.0, 0.0)
            else:
                self.arm_r.rotation = (-78.0, 0.0, -32.0)
                self.arm_l.rotation = (-78.0, 0.0, 32.0)
            self.whirlwind_ring.enabled = True
            self.whirlwind_ring.rotation_y = spin * 1.4
        else:
            self.whirlwind_ring.enabled = False
            self.root.rotation_y = m.facing_deg
            self.body_pivot.rotation = (0.0, 0.0, 0.0)
            stride = math.sin(m.walk_phase) * m.speed_ratio
            self.body_pivot.y = abs(stride) * 0.06
            self.leg_l.rotation_x = stride * 32.0
            self.leg_r.rotation_x = -stride * 32.0
            if self._weapon_mode == "two_handed":
                # Both hands grip the upright two-handed weapon together and cleave in unison!
                sway = stride * 4.5
                chop = 68.0 * math.sin(min(1.0, m.attack_swing_timer / 0.30) * math.pi) if m.attack_swing_timer > 0.0 else 0.0
                self.arm_l.rotation = (-74.0 + sway + chop * 0.45, 0.0, -44.0)
                self.arm_r.rotation = (-66.0 + sway + chop * 0.45, 0.0, 44.0)
                self.weapon_2h_piv.position = (0.0, 1.02 - chop * 0.002, 0.42 + chop * 0.002)
                self.weapon_2h_piv.rotation = (-88.0 + chop, 0.0, 0.0)
            elif self._weapon_mode == "dual_wield":
                if m.attack_swing_timer > 0.0:
                    slash = 74.0 * math.sin(m.attack_swing_timer * 13.0)
                    self.arm_r.rotation = (-32.0 - slash, -8.0, -4.0)
                    self.arm_l.rotation = (-32.0 + slash * 0.75, 8.0, 4.0)
                else:
                    self.arm_r.rotation = (-24.0 + stride * 20.0, -8.0, -4.0)
                    self.arm_l.rotation = (-24.0 - stride * 20.0, 8.0, 4.0)
            elif self._weapon_mode == "one_handed":
                self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
                swing = -88.0 * math.sin(m.attack_swing_timer * 10.0) if m.attack_swing_timer > 0.0 else (stride * 24.0 - 18.0)
                self.arm_r.rotation = (swing, 0.0, 0.0)
            else:
                self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
                swing = -72.0 * math.sin(m.attack_swing_timer * 10.0) if m.attack_swing_timer > 0.0 else (stride * 24.0)
                self.arm_r.rotation = (swing, 0.0, 0.0)

        apply_raised_arm_pose(self.arm_l, m.shield_raise)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 138, 128) if flashing else color.rgb32(*rgb)
            for ent, rgb, is_unlit in self._equip_parts:
                if not is_unlit:
                    ent.color = color.rgb32(255, 138, 128) if flashing else color.rgb32(*rgb)

        if self._weapon_tip_fx is not None:
            swing_t = max(0.0, min(1.0, float(m.attack_swing_timer) / 0.30))
            animate_staff_tip_fx(self._weapon_tip_fx, time_s, phase=self._phase, cast_t=swing_t, flashing=flashing)

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        p2d = _world_to_plate(Vec3(m.x, m.y + 2.25, m.z)) if dist2 < 34.0 * 34.0 else None
        if show_ui and p2d is not None:
            ux, uy = p2d
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy)
            fw = 0.15 * ratio
            self.hp_fill.scale = (max(0.001, fw), 0.010)
            self.hp_fill.position = (ux - (0.15 - fw) * 0.5, uy)
            self.label_text.position = (ux, uy + 0.014)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, True)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

        speech_txt = str(getattr(m, "speech_text", "") or "")
        if False and self._allow_speech_ui and p2d is not None and speech_txt and time_s < float(getattr(m, "speech_until", 0.0)):
            ux, uy = p2d
            if self._last_bubble != speech_txt:
                self._last_bubble = speech_txt
                self.bubble_text.text = textwrap.fill(speech_txt, width=34)
                raw_w = getattr(self.bubble_text, "width", 0.0)
                raw_h = getattr(self.bubble_text, "height", 0.0)
                tw = (float(raw_w) if isinstance(raw_w, (int, float)) else 0.24) * float(self.bubble_text.scale_x)
                th = (float(raw_h) if isinstance(raw_h, (int, float)) else 0.04) * float(self.bubble_text.scale_y)
                self.bubble_bg.scale = (max(0.15, tw + 0.030), max(0.034, th + 0.018))
            y_off = 0.052 if show_ui else 0.018
            by = uy + y_off + float(self.bubble_bg.scale_y) * 0.5
            self.bubble_bg.position = (ux, by)
            self.bubble_text.position = (ux, by)
            _set_enabled(self.bubble_bg, True)
            _set_enabled(self.bubble_text, True)
        else:
            _set_enabled(self.bubble_bg, False)
            _set_enabled(self.bubble_text, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text, self.bubble_bg, self.bubble_text):
            destroy(e)


class RogueMercenaryVisual:
    """Forestman-proportioned dark-clad leather Shadow-Rogue with ninja cowl & facemask/bandana,
    conditional shadow-stealth, and live 3D weapon (dual-wield, 1H, or 2H) & armor display."""

    _DEFAULT_TORSO_RGB = (30, 32, 38)
    _DEFAULT_SLEEVE_RGB = (30, 32, 38)
    _DEFAULT_LEG_RGB = (20, 22, 28)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Rogue Mercenary rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.21
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, ...] | None = None
        self._weapon_mode: str = "dual_wield"
        self._weapon_tip_fx = None
        self._was_flashing = False
        self._last_visual_mode: tuple[bool, bool, bool] | None = (False, False, False)

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        leather_blk = self._DEFAULT_TORSO_RGB
        leather_dk = self._DEFAULT_LEG_RGB
        leather_br = (58, 46, 38)
        bandana = (24, 26, 34)
        scarf_trim = (78, 30, 38)
        buckle = (146, 154, 168)
        skin = (224, 186, 154)
        eye_dark = (22, 24, 30)
        eye_white = (232, 236, 242)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0)) -> Entity:
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._parts.append([e, rgb])
            return e

        # Legs & wrapped shin-guard stealth boots (Forestman humanoid proportions)
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.56, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        self._leg_meshes: list[Entity] = []
        for leg in (self.leg_l, self.leg_r):
            self._leg_meshes.append(part((0.0, -0.24, 0.0), (0.19, 0.46, 0.21), leather_dk, par=leg))
            part((0.0, -0.46, 0.02), (0.215, 0.16, 0.27), leather_br, par=leg)
            part((0.0, -0.34, 0.0), (0.22, 0.07, 0.24), leather_br, par=leg)

        # Dark leather jerkin, cross-chest strap, utility belt & shoulder capelet
        self._torso_mesh = part((0.0, 0.94, 0.0), (0.56, 0.68, 0.34), leather_blk)
        part((0.0, 1.24, 0.0), (0.60, 0.12, 0.38), scarf_trim)
        self._default_chest_parts: list[Entity] = [
            part((0.0, 0.68, 0.0), (0.59, 0.12, 0.375), leather_br),
            part((0.0, 0.68, 0.205), (0.13, 0.10, 0.04), buckle),
            part((-0.25, 0.68, 0.195), (0.12, 0.14, 0.08), leather_dk),
            part((0.25, 0.68, 0.195), (0.12, 0.14, 0.08), leather_dk),
            part((0.0, 0.96, 0.188), (0.10, 0.62, 0.03), leather_br, rot=(0, 0, -28)),
            part((0.0, 0.90, -0.215), (0.48, 0.58, 0.07), leather_dk),
        ]

        # Head: Ninja cowl + mouth/nose facemask bandana leaving ONLY the eyes visible!
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.32, 0.0))
        part((0.0, 0.21, 0.0), (0.42, 0.38, 0.40), leather_blk, par=self.head_pivot)
        part((0.0, 0.245, 0.204), (0.34, 0.10, 0.024), skin, par=self.head_pivot)
        part((-0.09, 0.245, 0.222), (0.08, 0.055, 0.018), eye_white, par=self.head_pivot)
        part((0.09, 0.245, 0.222), (0.08, 0.055, 0.018), eye_white, par=self.head_pivot)
        part((-0.09, 0.245, 0.238), (0.045, 0.045, 0.014), eye_dark, par=self.head_pivot)
        part((0.09, 0.245, 0.238), (0.045, 0.045, 0.014), eye_dark, par=self.head_pivot)
        part((0.0, 0.09, 0.10), (0.445, 0.20, 0.27), bandana, par=self.head_pivot)
        part((0.0, 0.185, 0.242), (0.47, 0.034, 0.022), scarf_trim, par=self.head_pivot)
        part((-0.07, 0.16, -0.25), (0.07, 0.26, 0.05), scarf_trim, par=self.head_pivot, rot=(18, 0, 12))
        part((0.07, 0.14, -0.25), (0.07, 0.22, 0.05), bandana, par=self.head_pivot, rot=(22, 0, -14))
        self._default_head_parts: list[Entity] = [
            part((0.0, 0.365, 0.01), (0.46, 0.12, 0.46), leather_dk, par=self.head_pivot),
            part((0.0, 0.45, -0.02), (0.38, 0.08, 0.38), leather_blk, par=self.head_pivot),
        ]

        # Arms with dark leather bracers & dynamic weapon attachment pivots
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.40, 1.15, 0.0))
        self._arm_l_mesh = part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), leather_blk, par=self.arm_l)
        part((0.0, -0.38, 0.0), (0.20, 0.14, 0.22), leather_br, par=self.arm_l)
        part((0.0, -0.46, 0.0), (0.15, 0.13, 0.15), leather_dk, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.15, 0.0))
        self._arm_r_mesh = part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), leather_blk, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.20, 0.14, 0.22), leather_br, par=self.arm_r)
        part((0.0, -0.46, 0.0), (0.15, 0.13, 0.15), leather_dk, par=self.arm_r)

        self.weapon_r_piv = Entity(parent=self.arm_r, position=(0.0, -0.46, 0.06))
        self.weapon_l_piv = Entity(parent=self.arm_l, position=(0.0, -0.46, 0.06))
        self.weapon_2h_piv = Entity(parent=self.body_pivot, position=(0.0, 0.96, 0.40), rotation=(-88.0, 0.0, 0.0))

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(12, 14, 22, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(12, 20, 16, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(76, 232, 134), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(158, 250, 186), enabled=False),
            10,
        )
        self.bubble_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 238), enabled=False),
            11,
        )
        self.bubble_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(28, 24, 22), use_tags=False, enabled=False),
            12,
        )
        self._last_bubble: str = ""
        self._allow_speech_ui: bool = True
        self._sync_equipped_gear()

    def _set_base_part_rgb(self, target_ent: Entity, rgb: tuple[int, int, int]) -> None:
        target_ent.color = color.rgb32(*rgb)
        for pair in self._parts:
            if pair[0] is target_ent:
                pair[1] = rgb
                break

    def _sync_equipped_gear(self) -> None:
        """Rebuild the weapon, off hand and armour parts when the mercenary's equipment snapshot changes."""
        key = _merc_equip_snapshot(self.monster)
        if key == self._equipped_key:
            return
        self._equipped_key = key
        for ent, _, _ in self._equip_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._equip_parts.clear()

        inv = getattr(self.monster, "inventory", None)
        eq_wpn = inv.get_equipped("weapon") if inv is not None else None
        eq_off = inv.get_equipped("offhand") if inv is not None else None
        eq_head = inv.get_equipped("armor", "head") if inv is not None else None
        eq_chest = inv.get_equipped("armor", "chest") if inv is not None else None
        eq_legs = inv.get_equipped("armor", "legs") if inv is not None else None
        eq_hands = inv.get_equipped("armor", "hands") if inv is not None else None
        eq_feet = inv.get_equipped("armor", "feet") if inv is not None else None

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
            self._equip_parts.append((ent, rgb, False))
            return ent

        # 1. Weapon & Offhand
        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        self._weapon_tip_fx = None
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        if self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self._weapon_tip_fx = getattr(self.weapon_2h_piv, "_staff_tip_fx", None)
            self.weapon_2h_piv.position = (0.0, 0.96, 0.40)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
            self.arm_l.rotation = (-74.0, 0.0, -40.0)
            self.arm_r.rotation = (-66.0, 0.0, 40.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-8.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-8.0, 0.0, 0.0)
            self.arm_l.rotation = (-20.0, 0.0, 0.0)
            self.arm_r.rotation = (-22.0, 0.0, 0.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts_r)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-32.0, 0.0, 0.0)
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (-18.0, 0.0, 0.0)
        else:
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (0.0, 0.0, 0.0)

        if eq_off is not None and self._weapon_mode in ("one_handed", "unarmed"):
            self._equip_parts.extend(build_held_shield_parts(self.weapon_l_piv, getattr(eq_off, "item_id", None)))
            self.weapon_l_piv.rotation = (0.0, 0.0, 0.0)

        # 2. Chest Armor
        for dp in self._default_chest_parts:
            dp.enabled = eq_chest is None
        if eq_chest is None:
            self._set_base_part_rgb(self._torso_mesh, self._DEFAULT_TORSO_RGB)
            self._set_base_part_rgb(self._arm_l_mesh, self._DEFAULT_SLEEVE_RGB)
            self._set_base_part_rgb(self._arm_r_mesh, self._DEFAULT_SLEEVE_RGB)
        else:
            torso_rgb, sleeve_rgb, trim_rgb, style = resolve_armor_visual_palette(eq_chest, "robe")
            self._set_base_part_rgb(self._torso_mesh, torso_rgb)
            self._set_base_part_rgb(self._arm_l_mesh, sleeve_rgb)
            self._set_base_part_rgb(self._arm_r_mesh, sleeve_rgb)
            if style == "robe":
                overlay((0.0, 0.44, 0.0), (0.58, 0.34, 0.38), torso_rgb)
                overlay((0.0, 0.29, 0.0), (0.60, 0.08, 0.40), trim_rgb)
                overlay((0.0, 0.90, 0.192), (0.14, 0.54, 0.032), trim_rgb)
            elif style == "plate":
                overlay((0.0, 0.91, 0.0), (0.60, 0.52, 0.38), torso_rgb)
                overlay((0.0, 0.94, 0.212), (0.24, 0.20, 0.032), trim_rgb)
                overlay((0.0, 0.03, 0.0), (0.23, 0.15, 0.25), trim_rgb, parent=self.arm_l)
                overlay((0.0, 0.03, 0.0), (0.23, 0.15, 0.25), trim_rgb, parent=self.arm_r)
            else:
                overlay((0.0, 0.68, 0.0), (0.60, 0.10, 0.38), trim_rgb)

        # 3. Head Armor
        for hp in self._default_head_parts:
            hp.enabled = eq_head is None
        if eq_head is not None:
            build_head_armor_overlays(overlay, eq_head, self.head_pivot, "rogue")

        # 4. Leg Armor
        if eq_legs is None:
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, self._DEFAULT_LEG_RGB)
        else:
            l_rgb, _, l_acc, l_style = resolve_armor_visual_palette(eq_legs, "tunic")
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, l_rgb)
            if l_style == "plate":
                overlay((0.0, -0.20, 0.132), (0.22, 0.13, 0.032), l_acc, parent=self.leg_l)
                overlay((0.0, -0.20, 0.132), (0.22, 0.13, 0.032), l_acc, parent=self.leg_r)

        # 5. Hand & Foot Armor (simple mitten / boot cubes tinted from the item RGB pair)
        build_hand_foot_overlays(overlay, eq_hands, eq_feet, (self.arm_l, self.arm_r), (self.leg_l, self.leg_r), "rogue")

        self._last_visual_mode = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Rogue Mercenary for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self._sync_equipped_gear()
        if m.alive:
            _restore_merc_weapons(self)
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            _apply_merc_ko(self, m, hip_h=0.56)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        stride = math.sin(m.walk_phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.06
        self.body_pivot.rotation = (8.0 * m.speed_ratio, 0.0, 0.0)
        self.leg_l.rotation_x = stride * 32.0
        self.leg_r.rotation_x = -stride * 32.0
        if self._weapon_mode == "two_handed":
            sway = stride * 4.5
            chop = 68.0 * math.sin(min(1.0, m.attack_swing_timer / 0.30) * math.pi) if m.attack_swing_timer > 0.0 else 0.0
            self.arm_l.rotation = (-74.0 + sway + chop * 0.45, 0.0, -40.0)
            self.arm_r.rotation = (-66.0 + sway + chop * 0.45, 0.0, 40.0)
            self.weapon_2h_piv.position = (0.0, 0.96 - chop * 0.002, 0.40 + chop * 0.002)
            self.weapon_2h_piv.rotation = (-88.0 + chop, 0.0, 0.0)
        elif self._weapon_mode == "dual_wield":
            swing = -78.0 * math.sin(m.attack_swing_timer * 13.0) if m.attack_swing_timer > 0.0 else (-22.0 + stride * 26.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)
            self.arm_l.rotation = (-swing * 0.65 - 18.0, 0.0, 0.0)
        elif self._weapon_mode == "one_handed":
            self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
            swing = -84.0 * math.sin(m.attack_swing_timer * 11.0) if m.attack_swing_timer > 0.0 else (stride * 24.0 - 18.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)
        else:
            self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
            swing = -72.0 * math.sin(m.attack_swing_timer * 11.0) if m.attack_swing_timer > 0.0 else (stride * 24.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)
        apply_raised_arm_pose(self.arm_l, m.shield_raise)

        # Solid opaque dark leather normally; translucent shadow-stealth ONLY when stealth_active triggers!
        in_stealth = bool(getattr(m, "stealth_active", False))
        phased = getattr(m, "stealth_flash_timer", 0.0) > 0.0
        flashing = m.hit_flash_timer > 0.0
        mode = (flashing, phased, in_stealth)
        if in_stealth or phased or mode != self._last_visual_mode:
            self._last_visual_mode = mode
            alpha = 105 if phased else (int(138 + 26 * math.sin(time_s * 4.2 + self._phase)) if in_stealth else 255)
            for ent, rgb in self._parts:
                if flashing:
                    ent.color = color.rgba32(255, 132, 122, 235)
                elif phased:
                    ent.color = color.rgba32(138, 226, 255, alpha)
                elif in_stealth:
                    ent.color = color.rgba32(rgb[0], rgb[1], rgb[2], alpha)
                else:
                    ent.color = color.rgb32(*rgb)
            for ent, rgb, is_unlit in self._equip_parts:
                if is_unlit and not (flashing or phased or in_stealth):
                    ent.color = color.rgb32(*rgb)
                elif flashing:
                    ent.color = color.rgba32(255, 132, 122, 235)
                elif phased:
                    ent.color = color.rgba32(138, 226, 255, alpha)
                elif in_stealth:
                    ent.color = color.rgba32(rgb[0], rgb[1], rgb[2], alpha)
                else:
                    ent.color = color.rgb32(*rgb)

        if self._weapon_tip_fx is not None:
            swing_t = max(0.0, min(1.0, float(m.attack_swing_timer) / 0.30))
            tip_alpha = (
                105
                if phased
                else (int(138 + 26 * math.sin(time_s * 4.2 + self._phase)) if in_stealth else None)
            )
            animate_staff_tip_fx(
                self._weapon_tip_fx,
                time_s,
                phase=self._phase,
                cast_t=swing_t,
                flashing=flashing,
                alpha_override=tip_alpha,
            )

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        p2d = _world_to_plate(Vec3(m.x, m.y + 2.08, m.z)) if dist2 < 34.0 * 34.0 else None
        if show_ui and p2d is not None:
            ux, uy = p2d
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy)
            fw = 0.14 * ratio
            self.hp_fill.scale = (max(0.001, fw), 0.010)
            self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
            self.label_text.position = (ux, uy + 0.014)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, True)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

        speech_txt = str(getattr(m, "speech_text", "") or "")
        if False and self._allow_speech_ui and p2d is not None and speech_txt and time_s < float(getattr(m, "speech_until", 0.0)):
            ux, uy = p2d
            if self._last_bubble != speech_txt:
                self._last_bubble = speech_txt
                self.bubble_text.text = textwrap.fill(speech_txt, width=34)
                raw_w = getattr(self.bubble_text, "width", 0.0)
                raw_h = getattr(self.bubble_text, "height", 0.0)
                tw = (float(raw_w) if isinstance(raw_w, (int, float)) else 0.24) * float(self.bubble_text.scale_x)
                th = (float(raw_h) if isinstance(raw_h, (int, float)) else 0.04) * float(self.bubble_text.scale_y)
                self.bubble_bg.scale = (max(0.15, tw + 0.030), max(0.034, th + 0.018))
            y_off = 0.052 if show_ui else 0.018
            by = uy + y_off + float(self.bubble_bg.scale_y) * 0.5
            self.bubble_bg.position = (ux, by)
            self.bubble_text.position = (ux, by)
            _set_enabled(self.bubble_bg, True)
            _set_enabled(self.bubble_text, True)
        else:
            _set_enabled(self.bubble_bg, False)
            _set_enabled(self.bubble_text, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text, self.bubble_bg, self.bubble_text):
            destroy(e)


class HedgeMageMercenaryVisual:
    """Fennick the Prodigy: blue-and-yellow robed hedge-mage in a bent pointed hat, with a back-quiver of scrolls,
    a leather satchel, belt potions, ink-scribbled sleeves and a crystal-topped salvage staff.

    Animations expose his quirks: he raises a parchment when he forgets an incantation, shakes the staff when it
    runs dry, flares the crystal when he casts, and sparks gray when a spell misfires. Equipped weapons, head,
    chest and leg armor still render dynamically like the other mercenaries."""

    _DEFAULT_TORSO_RGB = (40, 88, 176)
    _DEFAULT_SLEEVE_RGB = (36, 80, 164)
    _DEFAULT_LEG_RGB = (26, 36, 78)

    REVIVE_HALO_Y = 2.48  # clears the tall hat

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Hedge Mage Mercenary rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.19
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, ...] | None = None
        self._weapon_mode: str = "one_handed"
        self._custom_staff: bool = False
        self._weapon_tip_fx = None
        self._crystal_ents: list[Entity] = []
        self._spark_ents: list[Entity] = []
        self._was_flashing = False
        self._last_visual_mode: tuple[bool, bool] | None = (False, False)

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        robe = self._DEFAULT_TORSO_RGB
        robe_dk = (28, 62, 132)
        robe_lt = (66, 130, 216)
        pants = self._DEFAULT_LEG_RGB
        gold = (244, 198, 52)
        gold_dk = (200, 152, 34)
        hat_blue = (36, 58, 148)
        hat_dk = (28, 44, 120)
        leather = (126, 78, 44)
        leather_dk = (88, 54, 32)
        boot = (82, 54, 38)
        skin = (230, 176, 140)
        skin_dk = (204, 146, 116)
        hair = (118, 64, 36)
        steel = (150, 158, 172)
        parchment = (238, 224, 184)
        ink = (34, 34, 56)
        soot = (46, 42, 44)
        orange_glass = (232, 150, 42)
        violet_glass = (150, 70, 220)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False) -> Entity:
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                **({"unlit": True} if emissive else {}),
            )
            if not emissive:
                self._parts.append([e, rgb])
            return e

        # Legs: dark navy trousers under the robe hem with sturdy brown boots
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.15, 0.56, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.15, 0.56, 0.0))
        self._leg_meshes: list[Entity] = []
        for leg in (self.leg_l, self.leg_r):
            self._leg_meshes.append(part((0.0, -0.24, 0.0), (0.19, 0.46, 0.21), pants, par=leg))
            part((0.0, -0.46, 0.03), (0.215, 0.16, 0.29), boot, par=leg)

        # Torso + long robe skirt, yellow hem/front panels, belt, collar
        self._torso_mesh = part((0.0, 0.94, 0.0), (0.56, 0.70, 0.36), robe)
        self._default_chest_parts: list[Entity] = [
            part((0.0, 0.44, 0.0), (0.64, 0.40, 0.42), robe),
            part((0.0, 0.262, 0.0), (0.66, 0.06, 0.44), gold),
            part((0.0, 0.46, 0.222), (0.13, 0.44, 0.024), gold),
            part((0.0, 0.97, 0.192), (0.12, 0.52, 0.024), gold),
            part((0.0, 0.66, 0.0), (0.66, 0.08, 0.50), leather_dk),
            part((0.0, 0.66, 0.265), (0.10, 0.09, 0.03), steel),
            part((0.0, 1.26, 0.0), (0.76, 0.14, 0.54), robe_lt),
            part((0.0, 1.30, 0.282), (0.60, 0.03, 0.024), gold),
            part((0.0, 1.10, -0.21), (0.50, 0.62, 0.08), robe_dk),
            part((0.0, 1.00, 0.205), (0.09, 0.62, 0.030), leather, rot=(0, 0, -30)),
        ]
        # Personal effects (always visible): satchel, belt potions, back-quiver of scrolls
        part((0.18, 0.50, 0.17), (0.22, 0.24, 0.14), leather)
        part((0.18, 0.56, 0.2525), (0.14, 0.12, 0.025), leather_dk)
        part((0.18, 0.54, 0.27), (0.045, 0.05, 0.02), steel)
        part((-0.24, 0.50, 0.245), (0.075, 0.11, 0.075), orange_glass)
        part((-0.24, 0.575, 0.245), (0.045, 0.04, 0.045), leather_dk)
        part((-0.13, 0.50, 0.265), (0.085, 0.085, 0.085), violet_glass, rot=(0, 45, 0))
        part((0.12, 1.02, -0.32), (0.24, 0.44, 0.22), leather_dk)
        for sx_s, sy_s, sz_s, rz_s, sh in ((-0.01, 1.34, -0.295, 8, 0.40), (0.09, 1.38, -0.335, -4, 0.42), (0.21, 1.34, -0.295, -12, 0.38), (0.14, 1.25, -0.375, 2, 0.32)):
            part((sx_s, sy_s, sz_s), (0.064, sh, 0.064), parchment, rot=(0, 0, rz_s))
            part((sx_s, sy_s + sh * 0.5 - 0.005, sz_s), (0.088, 0.035, 0.088), (200, 170, 120), rot=(0, 0, rz_s))

        # Head: face with brows, nose, fringe, and a bent pointed blue hat with a gold buckle
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.32, 0.0))
        part((0.0, 0.21, 0.0), (0.42, 0.38, 0.40), skin, par=self.head_pivot)
        part((-0.10, 0.285, 0.212), (0.10, 0.03, 0.02), hair, par=self.head_pivot)
        part((0.10, 0.285, 0.212), (0.10, 0.03, 0.02), hair, par=self.head_pivot, rot=(0, 0, 0))
        for ex_s in (-0.09, 0.09):
            part((ex_s, 0.235, 0.212), (0.08, 0.07, 0.018), (236, 238, 244), par=self.head_pivot)
            part((ex_s, 0.235, 0.226), (0.04, 0.05, 0.014), ink, par=self.head_pivot)
        part((0.0, 0.17, 0.232), (0.06, 0.09, 0.06), (224, 150, 124), par=self.head_pivot)
        part((0.0, 0.085, 0.208), (0.12, 0.028, 0.014), (150, 62, 62), par=self.head_pivot)
        part((0.04, 0.325, 0.216), (0.30, 0.06, 0.032), hair, par=self.head_pivot)
        part((-0.24, 0.22, 0.0), (0.06, 0.20, 0.24), hair, par=self.head_pivot)
        part((0.24, 0.22, 0.0), (0.06, 0.20, 0.24), hair, par=self.head_pivot)
        part((0.0, 0.215, -0.215), (0.40, 0.34, 0.03), hair, par=self.head_pivot)
        self.hat_tip = part((0.075, 0.95, -0.06), (0.13, 0.18, 0.13), hat_blue, par=self.head_pivot, rot=(0, 0, -30))
        self._default_head_parts: list[Entity] = [
            part((0.0, 0.385, 0.0), (0.68, 0.05, 0.68), hat_dk, par=self.head_pivot),
            part((0.0, 0.47, 0.0), (0.44, 0.16, 0.44), hat_blue, par=self.head_pivot),
            part((0.0, 0.43, 0.0), (0.47, 0.05, 0.47), gold_dk, par=self.head_pivot),
            part((0.0, 0.43, 0.250), (0.13, 0.10, 0.03), gold, par=self.head_pivot),
            part((0.0, 0.43, 0.2535), (0.07, 0.035, 0.050), hat_blue, par=self.head_pivot),
            part((0.0, 0.62, -0.02), (0.33, 0.16, 0.33), hat_blue, par=self.head_pivot, rot=(0, 0, 5)),
            part((0.03, 0.77, -0.04), (0.23, 0.16, 0.23), hat_blue, par=self.head_pivot, rot=(0, 0, -12)),
            self.hat_tip,
        ]

        # Arms: blue sleeves with gold cuffs, ink-scribbled reminders (left) and soot-scorched cuffs (right)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.41, 1.15, 0.0))
        self._arm_l_mesh = part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), self._DEFAULT_SLEEVE_RGB, par=self.arm_l)
        part((0.0, -0.38, 0.0), (0.20, 0.12, 0.22), gold, par=self.arm_l)
        part((0.0, -0.47, 0.04), (0.15, 0.13, 0.17), skin, par=self.arm_l)
        part((0.0, -0.20, 0.107), (0.12, 0.012, 0.014), ink, par=self.arm_l)
        part((0.01, -0.235, 0.107), (0.10, 0.012, 0.014), ink, par=self.arm_l)
        part((-0.01, -0.27, 0.107), (0.12, 0.012, 0.014), ink, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.41, 1.15, 0.0))
        self._arm_r_mesh = part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), self._DEFAULT_SLEEVE_RGB, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.20, 0.12, 0.22), gold, par=self.arm_r)
        part((0.0, -0.40, 0.125), (0.13, 0.05, 0.020), soot, par=self.arm_r)
        part((0.0, -0.47, 0.04), (0.15, 0.13, 0.17), skin_dk, par=self.arm_r)

        self.weapon_r_piv = Entity(parent=self.arm_r, position=(0.0, -0.47, 0.06))
        self.weapon_l_piv = Entity(parent=self.arm_l, position=(0.0, -0.47, 0.06))
        self.weapon_2h_piv = Entity(parent=self.body_pivot, position=(0.0, 0.96, 0.40), rotation=(-88.0, 0.0, 0.0))

        # Crumpled parchment he squints at whenever he forgets an incantation
        self.notes_root = Entity(parent=self.body_pivot, position=(-0.10, 1.50, 0.42), rotation=(-12.0, 0.0, 6.0), enabled=False)
        part((0.0, 0.0, 0.0), (0.30, 0.38, 0.02), parchment, par=self.notes_root)
        for ny_s, nw_s in ((0.13, 0.22), (0.065, 0.18), (0.0, 0.23), (-0.065, 0.15), (-0.13, 0.20)):
            part((-0.01, ny_s, 0.0155), (nw_s, 0.018, 0.012), ink, par=self.notes_root)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.86, 0.03, 0.86),
            color=color.rgba32(12, 14, 22, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.146, 0.015), color=color.rgba32(12, 20, 16, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.14, 0.010), color=color.rgb32(76, 232, 134), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(246, 214, 96), enabled=False),
            10,
        )
        self.bubble_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 238), enabled=False),
            11,
        )
        self.bubble_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(28, 24, 22), use_tags=False, enabled=False),
            12,
        )
        self._last_bubble: str = ""
        self._allow_speech_ui: bool = True
        self._sync_equipped_gear()

    def _set_base_part_rgb(self, target_ent: Entity, rgb: tuple[int, int, int]) -> None:
        target_ent.color = color.rgb32(*rgb)
        for pair in self._parts:
            if pair[0] is target_ent:
                pair[1] = rgb
                break

    def _build_prodigy_staff(self, parent: Entity) -> list[tuple[Entity, tuple[int, int, int], bool]]:
        """Salvaged crooked staff topped by a floating orange/violet crystal in a wooden crescent (+Z is the shaft)."""
        created: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._crystal_ents = []
        self._spark_ents = []

        def piece(pos, scl, rgb, *, rot=(0, 0, 0), unlit: bool = False) -> Entity:
            e = Entity(
                parent=parent,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if unlit else lit_with_shadows_shader,
                **({"unlit": True} if unlit else {}),
            )
            created.append((e, rgb, unlit))
            return e

        wood = (122, 80, 46)
        wood_dk = (92, 58, 34)
        wrap = (60, 98, 186)
        piece((0.0, 0.0, 0.52), (0.085, 0.085, 1.60), wood)
        piece((0.0, 0.0, 0.10), (0.102, 0.102, 0.30), wrap)
        piece((0.0, 0.0, -0.26), (0.100, 0.100, 0.10), (200, 152, 34))
        piece((0.045, 0.0, 0.78), (0.090, 0.090, 0.16), wood_dk, rot=(0, 0, 14))
        piece((-0.11, 0.0, 1.42), (0.060, 0.060, 0.30), wood_dk, rot=(0, 18, 0))
        piece((0.11, 0.0, 1.42), (0.060, 0.060, 0.30), wood_dk, rot=(0, -18, 0))
        piece((-0.17, 0.0, 1.62), (0.050, 0.050, 0.22), wood, rot=(0, -22, 0))
        piece((0.17, 0.0, 1.62), (0.050, 0.050, 0.22), wood, rot=(0, 22, 0))
        outer = piece((0.0, 0.0, 1.62), (0.15, 0.15, 0.17), (255, 178, 52), rot=(45, 45, 0), unlit=True)
        inner = piece((0.0, 0.0, 1.50), (0.095, 0.095, 0.105), (176, 82, 244), rot=(45, 45, 0), unlit=True)
        self._crystal_ents.extend((outer, inner))
        for sx_s, sz_s, rgb_s in ((0.18, 1.86, (255, 170, 50)), (-0.20, 1.76, (180, 90, 255)), (0.06, 2.00, (255, 120, 40)), (-0.10, 1.96, (190, 110, 255))):
            self._spark_ents.append(piece((sx_s, 0.0, sz_s), (0.03, 0.03, 0.03), rgb_s, unlit=True))
        return created

    def _sync_equipped_gear(self) -> None:
        """Rebuild the weapon, off hand and armour parts when the mercenary's equipment snapshot changes."""
        key = _merc_equip_snapshot(self.monster)
        if key == self._equipped_key:
            return
        self._equipped_key = key
        for ent, _, _ in self._equip_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._equip_parts.clear()
        self._crystal_ents = []
        self._spark_ents = []

        inv = getattr(self.monster, "inventory", None)
        eq_wpn = inv.get_equipped("weapon") if inv is not None else None
        eq_off = inv.get_equipped("offhand") if inv is not None else None
        eq_head = inv.get_equipped("armor", "head") if inv is not None else None
        eq_chest = inv.get_equipped("armor", "chest") if inv is not None else None
        eq_legs = inv.get_equipped("armor", "legs") if inv is not None else None
        eq_hands = inv.get_equipped("armor", "hands") if inv is not None else None
        eq_feet = inv.get_equipped("armor", "feet") if inv is not None else None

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
            self._equip_parts.append((ent, rgb, False))
            return ent

        # 1. Weapon & Offhand (the default salvage staff, any other staff or weapon, or bare hands)
        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        self._weapon_tip_fx = None
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        self._custom_staff = wid in ("", "simple_wooden_staff")
        if self._custom_staff and eq_wpn is not None:
            self._weapon_mode = "one_handed"
            self._equip_parts.extend(self._build_prodigy_staff(self.weapon_r_piv))
        elif self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self._weapon_tip_fx = getattr(self.weapon_2h_piv, "_staff_tip_fx", None)
            self.weapon_2h_piv.position = (0.0, 0.96, 0.40)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
            self.arm_l.rotation = (-74.0, 0.0, -40.0)
            self.arm_r.rotation = (-66.0, 0.0, 40.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-8.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-8.0, 0.0, 0.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts_r)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-32.0, 0.0, 0.0)
        else:
            self.arm_l.rotation = (0.0, 0.0, 0.0)
            self.arm_r.rotation = (0.0, 0.0, 0.0)

        if eq_off is not None and self._weapon_mode in ("one_handed", "unarmed"):
            self._equip_parts.extend(build_held_shield_parts(self.weapon_l_piv, getattr(eq_off, "item_id", None)))
            self.weapon_l_piv.rotation = (0.0, 0.0, 0.0)

        # 2. Chest Armor
        for dp in self._default_chest_parts:
            dp.enabled = eq_chest is None
        if eq_chest is None:
            self._set_base_part_rgb(self._torso_mesh, self._DEFAULT_TORSO_RGB)
            self._set_base_part_rgb(self._arm_l_mesh, self._DEFAULT_SLEEVE_RGB)
            self._set_base_part_rgb(self._arm_r_mesh, self._DEFAULT_SLEEVE_RGB)
        else:
            torso_rgb, sleeve_rgb, trim_rgb, style = resolve_armor_visual_palette(eq_chest, "robe")
            self._set_base_part_rgb(self._torso_mesh, torso_rgb)
            self._set_base_part_rgb(self._arm_l_mesh, sleeve_rgb)
            self._set_base_part_rgb(self._arm_r_mesh, sleeve_rgb)
            if style == "robe":
                overlay((0.0, 0.44, 0.0), (0.60, 0.40, 0.40), torso_rgb)
                overlay((0.0, 0.262, 0.0), (0.62, 0.06, 0.42), trim_rgb)
                overlay((0.0, 0.90, 0.192), (0.14, 0.54, 0.032), trim_rgb)
            elif style == "plate":
                overlay((0.0, 0.91, 0.0), (0.60, 0.52, 0.38), torso_rgb)
                overlay((0.0, 0.94, 0.212), (0.24, 0.20, 0.032), trim_rgb)
                overlay((0.0, 0.03, 0.0), (0.23, 0.15, 0.25), trim_rgb, parent=self.arm_l)
                overlay((0.0, 0.03, 0.0), (0.23, 0.15, 0.25), trim_rgb, parent=self.arm_r)
            else:
                overlay((0.0, 0.68, 0.0), (0.60, 0.10, 0.38), trim_rgb)

        # 3. Head Armor (replaces the default pointed hat)
        for hp in self._default_head_parts:
            hp.enabled = eq_head is None
        if eq_head is not None:
            build_head_armor_overlays(overlay, eq_head, self.head_pivot, "mage")

        # 4. Leg Armor
        if eq_legs is None:
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, self._DEFAULT_LEG_RGB)
        else:
            l_rgb, _, l_acc, l_style = resolve_armor_visual_palette(eq_legs, "tunic")
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, l_rgb)
            if l_style == "plate":
                overlay((0.0, -0.20, 0.132), (0.22, 0.13, 0.032), l_acc, parent=self.leg_l)
                overlay((0.0, -0.20, 0.132), (0.22, 0.13, 0.032), l_acc, parent=self.leg_r)

        # 5. Hand & Foot Armor (simple mitten / boot cubes tinted from the item RGB pair)
        build_hand_foot_overlays(overlay, eq_hands, eq_feet, (self.arm_l, self.arm_r), (self.leg_l, self.leg_r), "mage")

        self._last_visual_mode = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Hedge Mage Mercenary for this frame: walk cycle, attack swing, hit flash, health bar, nameplate."""
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self._sync_equipped_gear()
        if m.alive:
            _restore_merc_weapons(self)
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            _apply_merc_ko(self, m, hip_h=0.56)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            _set_enabled(self.notes_root, False)
            return

        stride = math.sin(m.walk_phase) * m.speed_ratio
        cast_t = max(0.0, min(1.0, float(getattr(m, "cast_anim_timer", 0.0)) / 0.50))
        notes_on = float(getattr(m, "notes_timer", 0.0)) > 0.0
        shaking = float(getattr(m, "staff_shake_timer", 0.0)) > 0.0
        misfire = float(getattr(m, "misfire_flash_timer", 0.0)) > 0.0
        self.body_pivot.y = abs(stride) * 0.05
        self.body_pivot.rotation = (6.0 * m.speed_ratio, 0.0, 0.0)
        self.leg_l.rotation_x = stride * 30.0
        self.leg_r.rotation_x = -stride * 30.0
        self.hat_tip.rotation_z = -30.0 + math.sin(time_s * 2.6 + self._phase) * 5.0 + stride * 4.0

        if self._custom_staff and self._weapon_mode == "one_handed":
            # Staff arm: planted upright while walking/idle, thrust forward-up when casting, shaken when it runs dry.
            arm_pitch = -20.0 + stride * 8.0 - 58.0 * cast_t
            target_total = -84.0 + 46.0 * cast_t
            if shaking:
                target_total += math.sin(time_s * 58.0) * 11.0
                arm_pitch += math.sin(time_s * 47.0) * 6.0
            self.arm_r.rotation = (arm_pitch, 0.0, 0.0)
            self.weapon_r_piv.rotation = (target_total - arm_pitch, 0.0, 0.0)
        elif self._weapon_mode == "two_handed":
            chop = 68.0 * math.sin(min(1.0, m.attack_swing_timer / 0.30) * math.pi) if m.attack_swing_timer > 0.0 else 0.0
            self.arm_l.rotation = (-74.0 + stride * 4.5 + chop * 0.45, 0.0, -40.0)
            self.arm_r.rotation = (-66.0 + stride * 4.5 + chop * 0.45, 0.0, 40.0)
            self.weapon_2h_piv.position = (0.0, 0.96 - chop * 0.002, 0.40 + chop * 0.002)
            self.weapon_2h_piv.rotation = (-88.0 + chop, 0.0, 0.0)
        elif self._weapon_mode == "dual_wield":
            swing = -78.0 * math.sin(m.attack_swing_timer * 13.0) if m.attack_swing_timer > 0.0 else (-22.0 + stride * 26.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)
            self.arm_l.rotation = (-swing * 0.65 - 18.0, 0.0, 0.0)
        else:
            swing = -84.0 * math.sin(m.attack_swing_timer * 11.0) if m.attack_swing_timer > 0.0 else (stride * 24.0 - 18.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)

        if self._weapon_mode != "two_handed":
            if notes_on:
                # Holds the parchment up to squint at it
                self.arm_l.rotation = (-104.0 + math.sin(time_s * 9.0) * 4.0, 0.0, 14.0)
            else:
                self.arm_l.rotation = (-stride * 24.0, 0.0, 0.0)
                apply_raised_arm_pose(self.arm_l, m.shield_raise)
        _set_enabled(self.notes_root, notes_on)

        # Crystal glow: slow pulse, bright flare while casting, gray flicker when a spell misfires
        if self._crystal_ents:
            pulse = 1.0 + 0.08 * math.sin(time_s * 3.4 + self._phase) + 0.45 * cast_t
            for idx, ce in enumerate(self._crystal_ents):
                base = 0.15 if idx == 0 else 0.095
                ce.scale = (base * pulse, base * pulse, (0.17 if idx == 0 else 0.105) * pulse)
            if misfire:
                self._crystal_ents[0].color = color.rgb32(150, 150, 158)
                self._crystal_ents[1].color = color.rgb32(110, 110, 120)
            else:
                self._crystal_ents[0].color = color.rgb32(255, 178, 52)
                self._crystal_ents[1].color = color.rgb32(176, 82, 244)
            for idx, se in enumerate(self._spark_ents):
                ang = time_s * (2.2 + idx * 0.5) + self._phase + idx * 1.7
                rad = 0.20 + 0.06 * math.sin(time_s * 3.0 + idx) + (0.18 if (cast_t > 0.0 or misfire) else 0.0)
                se.position = (math.cos(ang) * rad, math.sin(ang * 1.3) * 0.12, 1.62 + 0.20 + 0.10 * math.sin(ang))

        # Solid colors normally; red tint on hit flashes
        flashing = m.hit_flash_timer > 0.0
        mode = (flashing, False)
        if mode != self._last_visual_mode:
            self._last_visual_mode = mode
            for ent, rgb in self._parts:
                ent.color = color.rgba32(255, 132, 122, 235) if flashing else color.rgb32(*rgb)
            for ent, rgb, is_unlit in self._equip_parts:
                if is_unlit and not flashing:
                    ent.color = color.rgb32(*rgb)
                elif flashing:
                    ent.color = color.rgba32(255, 132, 122, 235)
                else:
                    ent.color = color.rgb32(*rgb)

        if self._weapon_tip_fx is not None:
            animate_staff_tip_fx(
                self._weapon_tip_fx,
                time_s,
                phase=self._phase,
                cast_t=cast_t,
                misfire=misfire,
                flashing=flashing,
            )

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        p2d = _world_to_plate(Vec3(m.x, m.y + 2.28, m.z)) if dist2 < 34.0 * 34.0 else None
        if show_ui and p2d is not None:
            ux, uy = p2d
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy)
            fw = 0.14 * ratio
            self.hp_fill.scale = (max(0.001, fw), 0.010)
            self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
            self.label_text.position = (ux, uy + 0.014)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, True)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)

        speech_txt = str(getattr(m, "speech_text", "") or "")
        if False and self._allow_speech_ui and p2d is not None and speech_txt and time_s < float(getattr(m, "speech_until", 0.0)):
            ux, uy = p2d
            if self._last_bubble != speech_txt:
                self._last_bubble = speech_txt
                self.bubble_text.text = textwrap.fill(speech_txt, width=34)
                raw_w = getattr(self.bubble_text, "width", 0.0)
                raw_h = getattr(self.bubble_text, "height", 0.0)
                tw = (float(raw_w) if isinstance(raw_w, (int, float)) else 0.24) * float(self.bubble_text.scale_x)
                th = (float(raw_h) if isinstance(raw_h, (int, float)) else 0.04) * float(self.bubble_text.scale_y)
                self.bubble_bg.scale = (max(0.15, tw + 0.030), max(0.034, th + 0.018))
            y_off = 0.052 if show_ui else 0.018
            by = uy + y_off + float(self.bubble_bg.scale_y) * 0.5
            self.bubble_bg.position = (ux, by)
            self.bubble_text.position = (ux, by)
            _set_enabled(self.bubble_bg, True)
            _set_enabled(self.bubble_text, True)
        else:
            _set_enabled(self.bubble_bg, False)
            _set_enabled(self.bubble_text, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text, self.bubble_bg, self.bubble_text):
            destroy(e)



class BardMercenaryVisual:
    """Lirael the Bard 3D rig: woodland merry-man blending Forestman green tunic & feathered cap with
    lively crimson/gold performer flair, slung back-lyre, dynamic equipment, and lightweight occasional
    fluttering musical notes while a Song is active."""

    _DEFAULT_TORSO_RGB = (46, 126, 66)
    _DEFAULT_SLEEVE_RGB = (52, 134, 72)
    _DEFAULT_LEG_RGB = (62, 92, 54)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Bard Mercenary rig under `world_root`, with its ground shadow, health bar, nameplate."""
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.17
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, ...] | None = None
        self._weapon_mode: str = "one_handed"
        self._weapon_tip_fx = None
        self._last_visual_mode: tuple[bool, bool] | None = None

        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z))
        self.body_pivot = Entity(parent=self.root)

        skin = (224, 186, 152)
        tunic = self._DEFAULT_TORSO_RGB
        sleeve = self._DEFAULT_SLEEVE_RGB
        hose = self._DEFAULT_LEG_RGB
        crimson = (168, 44, 58)
        gold = (238, 196, 74)
        leather = (104, 68, 40)
        hair = (118, 72, 38)
        cap_green = (38, 108, 56)

        def part(pos, scl, rgb, *, par=None, rot=(0, 0, 0), emissive: bool = False, alpha: int | None = None) -> Entity:
            col = color.rgba32(rgb[0], rgb[1], rgb[2], alpha) if alpha is not None else color.rgb32(*rgb)
            e = Entity(
                parent=self.body_pivot if par is None else par,
                model="cube",
                position=pos,
                scale=scl,
                rotation=rot,
                color=col,
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append([e, rgb])
            return e

        # Nimble woodland boots & hose
        self.leg_l = Entity(parent=self.body_pivot, position=(-0.14, 0.52, 0.0))
        self.leg_r = Entity(parent=self.body_pivot, position=(0.14, 0.52, 0.0))
        self._leg_meshes: list[Entity] = []
        for leg in (self.leg_l, self.leg_r):
            self._leg_meshes.append(part((0.0, -0.16, 0.0), (0.19, 0.52, 0.20), hose, par=leg))
            part((0.0, -0.43, 0.015), (0.21, 0.14, 0.25), leather, par=leg)
            part((0.0, -0.34, 0.015), (0.234, 0.045, 0.274), gold, par=leg)

        # Forest-green merry-man tunic, crimson sash, brass belt buckle & slung wooden lyre on back
        self._torso_mesh = part((0.0, 0.92, 0.0), (0.50, 0.62, 0.30), tunic)
        self._default_chest_parts: list[Entity] = [
            part((0.0, 0.65, 0.0), (0.54, 0.11, 0.34), leather),
            part((0.0, 0.65, 0.184), (0.14, 0.09, 0.025), gold),
            part((0.0, 0.94, 0.168), (0.11, 0.54, 0.020), crimson, rot=(0, 0, 26)),
            part((0.0, 0.94, -0.168), (0.11, 0.54, 0.020), crimson, rot=(0, 0, -26)),
            part((0.0, 1.19, -0.02), (0.58, 0.14, 0.36), crimson),
            part((0.0, 1.11, -0.02), (0.604, 0.03, 0.384), gold),
        ]
        # Slung back lyre (visible decorative instrument)
        self._back_lyre = Entity(parent=self.body_pivot, position=(0.04, 0.96, -0.22), rotation=(0.0, 0.0, -22.0))
        part((0.0, -0.12, 0.0), (0.30, 0.16, 0.068), (178, 122, 58), par=self._back_lyre)
        part((-0.105, 0.06, 0.0), (0.048, 0.28, 0.046), (146, 94, 42), par=self._back_lyre)
        part((0.105, 0.06, 0.0), (0.048, 0.28, 0.046), (146, 94, 42), par=self._back_lyre)
        part((0.0, 0.20, 0.0), (0.324, 0.05, 0.068), gold, par=self._back_lyre)

        # Expressive head, mischievous grin, curly hair & Forestman-style feathered cap
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.26, 0.0))
        part((0.0, 0.18, 0.0), (0.36, 0.36, 0.36), skin, par=self.head_pivot)
        # Friendly face: bigger eyes with pupils/highlights, nose, ears, blush and a closed smile.
        # Layered in distinct z-planes (white .188 < iris .200 < pupil .209 < highlight .2165) - no Z-fighting.
        for sgn in (-1.0, 1.0):
            part((sgn * 0.0825, 0.21, 0.188), (0.075, 0.060, 0.014), (246, 244, 240), par=self.head_pivot)
            part((sgn * 0.0825, 0.205, 0.200), (0.050, 0.048, 0.012), (48, 126, 74), par=self.head_pivot)
            part((sgn * 0.0825, 0.200, 0.209), (0.026, 0.026, 0.010), (30, 42, 34), par=self.head_pivot)
            part((sgn * 0.0825 + 0.012, 0.212, 0.2165), (0.012, 0.012, 0.008), (255, 255, 255), par=self.head_pivot)
            part((sgn * 0.085, 0.265, 0.190), (0.085, 0.020, 0.014), hair, par=self.head_pivot, rot=(0, 0, sgn * 6))
            part((sgn * 0.120, 0.130, 0.1885), (0.060, 0.030, 0.012), (232, 168, 152), par=self.head_pivot)
            part((sgn * 0.195, 0.140, 0.0), (0.030, 0.100, 0.070), (210, 168, 132), par=self.head_pivot)
            part((sgn * 0.065, 0.088, 0.188), (0.016, 0.016, 0.012), (148, 72, 62), par=self.head_pivot)
        part((0.0, 0.1475, 0.190), (0.060, 0.075, 0.040), (207, 161, 124), par=self.head_pivot)
        part((0.0, 0.1025, 0.192), (0.050, 0.015, 0.044), (185, 138, 102), par=self.head_pivot)  # butts under the bridge (no Y overlap)
        part((0.0, 0.080, 0.188), (0.120, 0.016, 0.012), (148, 72, 62), par=self.head_pivot)
        part((0.0, 0.20, -0.196), (0.38, 0.24, 0.036), hair, par=self.head_pivot)
        self._default_head_parts: list[Entity] = [
            part((0.0, 0.37, -0.01), (0.42, 0.10, 0.44), cap_green, par=self.head_pivot),
            part((0.0, 0.46, -0.02), (0.34, 0.14, 0.36), cap_green, par=self.head_pivot, rot=(-8, 0, 0)),
            part((0.0, 0.326, -0.01), (0.444, 0.035, 0.464), gold, par=self.head_pivot),
            part((0.23, 0.49, -0.02), (0.045, 0.26, 0.09), crimson, par=self.head_pivot, rot=(-16, 0, -24)),
            part((0.27, 0.58, -0.05), (0.035, 0.12, 0.07), gold, par=self.head_pivot, rot=(-22, 0, -28)),
        ]

        # Sleeved arms pivoted outside torso half-width (0.25 -> 0.36)
        self.arm_l = Entity(parent=self.body_pivot, position=(-0.36, 1.16, 0.0))
        self._arm_l_mesh = part((0.0, -0.20, 0.0), (0.17, 0.44, 0.18), sleeve, par=self.arm_l)
        part((0.0, -0.37, 0.0), (0.19, 0.08, 0.20), gold, par=self.arm_l)
        part((0.0, -0.43, 0.0), (0.14, 0.10, 0.14), skin, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.36, 1.16, 0.0))
        self._arm_r_mesh = part((0.0, -0.20, 0.0), (0.17, 0.44, 0.18), sleeve, par=self.arm_r)
        part((0.0, -0.37, 0.0), (0.19, 0.08, 0.20), gold, par=self.arm_r)
        part((0.0, -0.43, 0.0), (0.14, 0.10, 0.14), skin, par=self.arm_r)

        self.weapon_r_piv = Entity(parent=self.arm_r, position=(0.0, -0.42, 0.06))
        self.weapon_l_piv = Entity(parent=self.arm_l, position=(0.0, -0.42, 0.06))
        self.weapon_2h_piv = Entity(parent=self.body_pivot, position=(0.0, 0.96, 0.38), rotation=(-88.0, 0.0, 0.0))

        # Ultra-lightweight occasional fluttering musical notes above Lirael when a Song is active
        self._song_notes: list[Entity] = []
        for idx in range(2):
            note_root = Entity(parent=self.root, enabled=False)
            note_col = color.rgb32(252, 224, 96) if idx == 0 else color.rgb32(142, 232, 255)
            Entity(parent=note_root, model="cube", position=(0.0, 0.0, 0.0), scale=(0.075, 0.060, 0.035), color=note_col, shader=unlit_shader, unlit=True)
            Entity(parent=note_root, model="cube", position=(0.030, 0.085, 0.0), scale=(0.022, 0.16, 0.025), color=note_col, shader=unlit_shader, unlit=True)
            self._song_notes.append(note_root)

        self.shadow = Entity(
            parent=world_root,
            model="cube",
            scale=(0.82, 0.03, 0.82),
            color=color.rgba32(12, 16, 14, 120),
            shader=unlit_shader,
            unlit=True,
            position=(monster.x, monster.y + 0.03, monster.z),
        )
        self.hp_bg = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.156, 0.015), color=color.rgba32(12, 20, 16, 215), enabled=False), 8)
        self.hp_fill = _plate_layer(Entity(parent=ui_root, model="quad", scale=(0.15, 0.010), color=color.rgb32(76, 232, 134), enabled=False), 9)
        self.label_text = _plate_layer(
            Text(parent=ui_root, text=monster.name, origin=(0, -0.5), scale=0.66, color=color.rgb32(158, 250, 186), enabled=False),
            10,
        )
        self.bubble_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.30, 0.055), color=color.rgba32(250, 245, 232, 238), enabled=False),
            11,
        )
        self.bubble_text = _plate_layer(
            Text(parent=ui_root, text="", origin=(0, 0), scale=0.56, color=color.rgb32(28, 24, 22), use_tags=False, enabled=False),
            12,
        )
        self._last_bubble: str = ""
        self._allow_speech_ui: bool = True
        self._sync_equipped_gear()

    def _set_base_part_rgb(self, target_ent: Entity, rgb: tuple[int, int, int]) -> None:
        target_ent.color = color.rgb32(*rgb)
        for pair in self._parts:
            if pair[0] is target_ent:
                pair[1] = rgb
                break

    def _sync_equipped_gear(self) -> None:
        """Rebuild the weapon, off hand and armour parts when the mercenary's equipment snapshot changes."""
        key = _merc_equip_snapshot(self.monster)
        if key == self._equipped_key:
            return
        self._equipped_key = key
        for ent, _, _ in self._equip_parts:
            ent.enabled = False
            ent.parent = None
            destroy(ent)
        self._equip_parts.clear()

        inv = getattr(self.monster, "inventory", None)
        eq_wpn = inv.get_equipped("weapon") if inv is not None else None
        eq_off = inv.get_equipped("offhand") if inv is not None else None
        eq_head = inv.get_equipped("armor", "head") if inv is not None else None
        eq_chest = inv.get_equipped("armor", "chest") if inv is not None else None
        eq_legs = inv.get_equipped("armor", "legs") if inv is not None else None
        eq_hands = inv.get_equipped("armor", "hands") if inv is not None else None
        eq_feet = inv.get_equipped("armor", "feet") if inv is not None else None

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
            self._equip_parts.append((ent, rgb, False))
            return ent

        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        self._weapon_tip_fx = None
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        if self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self._weapon_tip_fx = getattr(self.weapon_2h_piv, "_staff_tip_fx", None)
            self.weapon_2h_piv.position = (0.0, 0.96, 0.38)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-12.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-12.0, 0.0, 0.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts)
            self._weapon_tip_fx = getattr(self.weapon_r_piv, "_staff_tip_fx", None)
            self.weapon_r_piv.rotation = (-32.0, 0.0, 0.0)

        if eq_off is not None and self._weapon_mode != "two_handed":
            oid = str(getattr(eq_off, "item_id", "") or "")
            if oid:
                self._equip_parts.extend(build_held_shield_parts(self.weapon_l_piv, oid))

        has_head = eq_head is not None
        for p in self._default_head_parts:
            _set_enabled(p, not has_head)
        if has_head:
            build_head_armor_overlays(overlay, eq_head, self.head_pivot, "bard")

        has_chest = eq_chest is not None
        for p in self._default_chest_parts:
            _set_enabled(p, not has_chest)
        if has_chest:
            torso_rgb, sleeve_rgb, trim_rgb, _ = resolve_armor_visual_palette(eq_chest, "tunic")
            self._set_base_part_rgb(self._torso_mesh, torso_rgb)
            self._set_base_part_rgb(self._arm_l_mesh, sleeve_rgb)
            self._set_base_part_rgb(self._arm_r_mesh, sleeve_rgb)
            overlay((0.0, 0.65, 0.0), (0.55, 0.11, 0.34), trim_rgb)
            overlay((0.0, 1.19, 0.0), (0.56, 0.10, 0.34), trim_rgb)
        else:
            self._set_base_part_rgb(self._torso_mesh, self._DEFAULT_TORSO_RGB)
            self._set_base_part_rgb(self._arm_l_mesh, self._DEFAULT_SLEEVE_RGB)
            self._set_base_part_rgb(self._arm_r_mesh, self._DEFAULT_SLEEVE_RGB)

        if eq_legs is not None:
            l_rgb, _, _, _ = resolve_armor_visual_palette(eq_legs, "tunic")
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, l_rgb)
        else:
            for lm in self._leg_meshes:
                self._set_base_part_rgb(lm, self._DEFAULT_LEG_RGB)

        build_hand_foot_overlays(overlay, eq_hands, eq_feet, (self.arm_l, self.arm_r), (self.leg_l, self.leg_r), "rogue")
        self._last_visual_mode = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        """Animate the Bard Mercenary for this frame: attack swing, hit flash, health bar, nameplate."""
        m = self.monster
        self._sync_equipped_gear()
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            _apply_merc_ko(self, m, hip_h=0.52)
            for note in self._song_notes:
                _set_enabled(note, False)
            for e in (self.hp_bg, self.hp_fill, self.label_text, self.bubble_bg, self.bubble_text):
                _set_enabled(e, False)
            return
        _restore_merc_weapons(self)

        stride = math.sin(time_s * 7.8 + self._phase) * m.speed_ratio
        self.body_pivot.y = abs(stride) * 0.05
        self.body_pivot.rotation = (5.0 * m.speed_ratio, 0.0, 0.0)
        self.leg_l.rotation_x = stride * 30.0
        self.leg_r.rotation_x = -stride * 30.0

        if self._weapon_mode == "two_handed":
            chop = 68.0 * math.sin(min(1.0, m.attack_swing_timer / 0.30) * math.pi) if m.attack_swing_timer > 0.0 else 0.0
            self.arm_l.rotation = (-74.0 + stride * 4.5 + chop * 0.45, 0.0, -40.0)
            self.arm_r.rotation = (-66.0 + stride * 4.5 + chop * 0.45, 0.0, 40.0)
            self.weapon_2h_piv.position = (0.0, 0.96 - chop * 0.002, 0.38 + chop * 0.002)
            self.weapon_2h_piv.rotation = (-88.0 + chop, 0.0, 0.0)
        elif self._weapon_mode == "dual_wield":
            swing = -78.0 * math.sin(m.attack_swing_timer * 13.0) if m.attack_swing_timer > 0.0 else (-22.0 + stride * 26.0)
            self.arm_r.rotation = (swing, 0.0, 0.0)
            self.arm_l.rotation = (-swing * 0.65 - 18.0, 0.0, 0.0)
        else:
            aim = -76.0 if m.attack_swing_timer > 0.0 else (stride * 22.0 - 20.0)
            self.arm_r.rotation = (aim, 0.0, 0.0)
            self.arm_l.rotation = (-stride * 22.0, 0.0, 0.0)
            apply_raised_arm_pose(self.arm_l, m.shield_raise)

        # Occasional lightweight fluttering musical notes above Lirael when singing
        singing = bool(m.active_song_id)
        for idx, note in enumerate(self._song_notes):
            if singing:
                cycle = (time_s * 0.45 + self._phase + idx * 0.5) % 2.2
                vis = cycle < 1.1
                _set_enabled(note, vis)
                if vis:
                    t = cycle / 1.1
                    side = -0.26 if idx == 0 else 0.26
                    note.position = (
                        side + math.sin(t * math.pi * 2.0) * 0.10,
                        1.88 + t * 0.52,
                        math.cos(t * math.pi * 2.0) * 0.08,
                    )
                    note.rotation_y = time_s * 70.0 + idx * 90.0
            else:
                _set_enabled(note, False)

        flashing = m.hit_flash_timer > 0.0
        mode = (flashing, False)
        if mode != self._last_visual_mode:
            self._last_visual_mode = mode
            for ent, rgb in self._parts:
                ent.color = color.rgba32(255, 132, 122, 235) if flashing else color.rgb32(*rgb)
            for ent, rgb, is_unlit in self._equip_parts:
                if is_unlit and not flashing:
                    ent.color = color.rgb32(*rgb)
                elif flashing:
                    ent.color = color.rgba32(255, 132, 122, 235)
                else:
                    ent.color = color.rgb32(*rgb)

        if self._weapon_tip_fx is not None:
            animate_staff_tip_fx(
                self._weapon_tip_fx,
                time_s,
                phase=self._phase,
                flashing=flashing,
            )

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        p2d = _world_to_plate(Vec3(m.x, m.y + 2.15, m.z)) if dist2 < 34.0 * 34.0 else None
        if show_ui and p2d is not None:
            ux, uy = p2d
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy)
            fw = 0.14 * ratio
            self.hp_fill.scale = (max(0.001, fw), 0.010)
            self.hp_fill.position = (ux - (0.14 - fw) * 0.5, uy)
            self.label_text.position = (ux, uy + 0.014)
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, True)
        else:
            for e in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
        _set_enabled(self.bubble_bg, False)
        _set_enabled(self.bubble_text, False)

    def destroy_all(self) -> None:
        for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text, self.bubble_bg, self.bubble_text):
            destroy(e)
