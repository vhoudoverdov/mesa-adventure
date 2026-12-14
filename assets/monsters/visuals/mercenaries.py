"""Hired companion 3D rigs (Barbarian Torvald & Rogue Vex) with dynamic equipment."""
from __future__ import annotations

import math
import textwrap
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import Monster
from core.blocking import apply_raised_arm_pose
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate
from assets.monsters.visuals.equipment import (
    _classify_merc_weapon_mode,
    _merc_equip_snapshot,
    build_held_shield_parts,
    build_held_weapon_parts,
    resolve_armor_visual_palette,
)


class BarbarianMercenaryVisual:
    """Fur-clad northern Barbarian mercenary that dynamically renders any equipped weapon
    (1H, two-handed both-hands grip, or dual-wield) and equipped head/chest/leg armor."""

    _DEFAULT_TORSO_RGB = (218, 174, 142)
    _DEFAULT_SLEEVE_RGB = (218, 174, 142)
    _DEFAULT_LEG_RGB = (78, 52, 34)

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.17
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, str, str, str, str] | None = None
        self._weapon_mode: str = "two_handed"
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

        # Head, fiery braided beard & default horned northern iron helm
        self.head_pivot = Entity(parent=self.body_pivot, position=(0.0, 1.43, 0.0))
        part((0.0, 0.19, 0.0), (0.40, 0.38, 0.38), skin, par=self.head_pivot)
        part((-0.09, 0.22, 0.206), (0.06, 0.055, 0.024), (28, 24, 22), par=self.head_pivot)
        part((0.09, 0.22, 0.206), (0.06, 0.055, 0.024), (28, 24, 22), par=self.head_pivot)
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

        def overlay(pos, sc, rgb, parent=None) -> Entity:
            ent = Entity(
                parent=parent or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._equip_parts.append((ent, rgb, False))
            return ent

        # 1. Weapon & Offhand
        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        if self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self.weapon_2h_piv.position = (0.0, 1.02, 0.42)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
            self.arm_l.rotation = (-74.0, 0.0, -44.0)
            self.arm_r.rotation = (-66.0, 0.0, 44.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self.weapon_r_piv.rotation = (-12.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-12.0, 0.0, 0.0)
            self.arm_l.rotation = (-24.0, 8.0, 4.0)
            self.arm_r.rotation = (-24.0, -8.0, -4.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts_r)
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
            h_rgb, _, h_acc, h_style = resolve_armor_visual_palette(eq_head, "robe")
            if h_style == "plate":
                overlay((0.0, 0.295, 0.0), (0.45, 0.29, 0.45), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.225, 0.242), (0.34, 0.055, 0.024), (24, 28, 36), parent=self.head_pivot)
                overlay((0.0, 0.47, 0.0), (0.10, 0.09, 0.38), h_acc, parent=self.head_pivot)
            elif h_style == "robe":
                overlay((0.0, 0.39, 0.0), (0.46, 0.14, 0.46), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.22, -0.22), (0.44, 0.32, 0.08), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.35, 0.246), (0.42, 0.06, 0.024), h_acc, parent=self.head_pivot)
            else:
                overlay((0.0, 0.38, 0.0), (0.45, 0.16, 0.45), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.32, 0.0), (0.47, 0.06, 0.47), h_acc, parent=self.head_pivot)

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

        self._was_flashing = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self._sync_equipped_gear()
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.45)
            self.body_pivot.rotation = (-90.0 * fall, 0.0, 0.0)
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

        apply_raised_arm_pose(self.arm_l, getattr(m, "shield_raise", 0.0))

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 138, 128) if flashing else color.rgb32(*rgb)
            for ent, rgb, is_unlit in self._equip_parts:
                if not is_unlit:
                    ent.color = color.rgb32(255, 138, 128) if flashing else color.rgb32(*rgb)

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
        self.monster = monster
        self._phase = (abs(hash(monster.id)) % 100) * 0.21
        self._parts: list[list] = []
        self._equip_parts: list[tuple[Entity, tuple[int, int, int], bool]] = []
        self._equipped_key: tuple[str, str, str, str, str] | None = None
        self._weapon_mode: str = "dual_wield"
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
        part((0.0, -0.46, 0.02), (0.15, 0.13, 0.17), leather_dk, par=self.arm_l)

        self.arm_r = Entity(parent=self.body_pivot, position=(0.40, 1.15, 0.0))
        self._arm_r_mesh = part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), leather_blk, par=self.arm_r)
        part((0.0, -0.38, 0.0), (0.20, 0.14, 0.22), leather_br, par=self.arm_r)
        part((0.0, -0.46, 0.02), (0.15, 0.13, 0.17), leather_dk, par=self.arm_r)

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

        def overlay(pos, sc, rgb, parent=None) -> Entity:
            ent = Entity(
                parent=parent or self.body_pivot,
                model="cube",
                position=pos,
                scale=sc,
                color=color.rgb32(*rgb),
                shader=lit_with_shadows_shader,
            )
            self._equip_parts.append((ent, rgb, False))
            return ent

        # 1. Weapon & Offhand
        self._weapon_mode = _classify_merc_weapon_mode(eq_wpn)
        wid = str(getattr(eq_wpn, "item_id", "") or "") if eq_wpn is not None else ""
        if self._weapon_mode == "two_handed" and wid:
            pts, _ = build_held_weapon_parts(self.weapon_2h_piv, wid)
            self._equip_parts.extend(pts)
            self.weapon_2h_piv.position = (0.0, 0.96, 0.40)
            self.weapon_2h_piv.rotation = (-88.0, 0.0, 0.0)
            self.arm_l.rotation = (-74.0, 0.0, -40.0)
            self.arm_r.rotation = (-66.0, 0.0, 40.0)
        elif self._weapon_mode == "dual_wield" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            pts_l, _ = build_held_weapon_parts(self.weapon_l_piv, wid)
            self._equip_parts.extend(pts_r)
            self._equip_parts.extend(pts_l)
            self.weapon_r_piv.rotation = (-8.0, 0.0, 0.0)
            self.weapon_l_piv.rotation = (-8.0, 0.0, 0.0)
            self.arm_l.rotation = (-20.0, 0.0, 0.0)
            self.arm_r.rotation = (-22.0, 0.0, 0.0)
        elif self._weapon_mode == "one_handed" and wid:
            pts_r, _ = build_held_weapon_parts(self.weapon_r_piv, wid)
            self._equip_parts.extend(pts_r)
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
            h_rgb, _, h_acc, h_style = resolve_armor_visual_palette(eq_head, "robe")
            if h_style == "plate":
                overlay((0.0, 0.36, 0.0), (0.47, 0.22, 0.47), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.275, 0.254), (0.38, 0.055, 0.024), (24, 28, 36), parent=self.head_pivot)
                overlay((0.0, 0.50, 0.0), (0.10, 0.09, 0.40), h_acc, parent=self.head_pivot)
            elif h_style == "robe":
                overlay((0.0, 0.40, 0.0), (0.48, 0.14, 0.48), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.23, -0.23), (0.44, 0.32, 0.08), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.35, 0.256), (0.44, 0.06, 0.024), h_acc, parent=self.head_pivot)
            else:
                overlay((0.0, 0.39, 0.0), (0.47, 0.16, 0.47), h_rgb, parent=self.head_pivot)
                overlay((0.0, 0.33, 0.0), (0.49, 0.06, 0.49), h_acc, parent=self.head_pivot)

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

        self._last_visual_mode = None

    def update(self, time_s: float, px: float, pz: float, show_ui: bool = True) -> None:
        m = self.monster
        if m.removed:
            for e in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(e, False)
            return

        self._sync_equipped_gear()
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        if not m.alive:
            fall = min(1.0, m.death_timer / 0.42)
            self.body_pivot.rotation = (-90.0 * fall, 0.0, 0.0)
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
        apply_raised_arm_pose(self.arm_l, getattr(m, "shield_raise", 0.0))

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
