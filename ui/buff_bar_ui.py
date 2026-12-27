"""Bottom-of-screen Active Spell Buff Bar HUD, Player 3D Aura Visual, and Town Cleric Blessing Dialog."""
from __future__ import annotations

import math

from ursina import Entity, Text, camera, color, mouse, window
from ursina.shaders import unlit_shader

from core.player_effects import ActiveSpellEffect, PlayerEffectManager
from ui.padlock_widget import PadlockToggleButton
from ui.status_icons import icon_texture, resolve_icon_art, tile_colors
from ui.spell_fx_shapes import (
    build_arrow_glyph,
    build_fervor_cross,
    STATUS_GLYPH_STYLES,
    build_frozen_analog_clock,
    build_status_glyph,
    pose_status_glyph,
    make_rising_ring_mesh,
    pose_fervor_cross,
    pose_orbit_bar,
    pose_rising_ring,
    style_orbit_bar,
)

_make_rising_ring_mesh = make_rising_ring_mesh  # backward-compatible alias


from ui.theme import ui_layer as _ui_layer


def _set_enabled(ent: Entity, vis: bool) -> None:
    if ent.enabled != vis:
        ent.enabled = vis


_EMPTY_EFFECTS = PlayerEffectManager()


class ActiveBuffBarUI:
    """Compact bottom-of-screen active spell icon bar (e.g. blue cross on white square for Bless)."""

    _MAX_SLOTS: int = 6

    def __init__(self) -> None:
        self.root = Entity(parent=camera.ui, enabled=False)
        self._slots: list[dict] = []
        self._slot_effects: list[ActiveSpellEffect | None] = [None] * self._MAX_SLOTS
        self._has_any_slot: bool = False
        self._last_anchor_x: float = 0.0
        self._last_anchor_y: float = -0.376
        self._last_tip_text: str = ""
        self._tip_root: Entity | None = None
        self._tip_bg: Entity | None = None
        self._tip_txt: Text | None = None

    def _ensure_tip(self) -> None:
        if self._tip_root is not None:
            return
        self._tip_root = Entity(parent=self.root, enabled=False)
        self._tip_bg = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0, -0.04), scale=(0.30, 0.026), color=color.rgba32(12, 16, 28, 232)),
            48,
        )
        self._tip_txt = _ui_layer(
            Text(
                parent=self._tip_root,
                text="",
                origin=(0, 0),
                position=(0.0, 0.0, -0.06),
                scale=0.52,
                color=color.rgb32(236, 244, 255),
                use_tags=False,
            ),
            49,
        )

    def _ensure_slots(self, count: int) -> None:
        """Grow the pool of buff icons to `count` (capped), each with every glyph variant prebuilt."""
        target = min(self._MAX_SLOTS, max(0, count))
        while len(self._slots) < target:
            slot_root = Entity(parent=self.root, enabled=False)
            border = _ui_layer(
                Entity(parent=slot_root, model="quad", position=(0.0, 0.0, -0.02), scale=(0.056, 0.056), color=color.rgb32(46, 66, 118)),
                44,
            )
            bg = _ui_layer(
                Entity(parent=slot_root, model="quad", position=(0.0, 0.0, -0.03), scale=(0.048, 0.048), color=color.rgb32(248, 250, 255)),
                45,
            )
            # Crisp cross icon (vertical + horizontal bars) centered on the white square
            cross_v = _ui_layer(
                Entity(parent=slot_root, model="quad", position=(0.0, 0.0, -0.04), scale=(0.012, 0.034), color=color.rgb32(42, 108, 224)),
                46,
            )
            cross_h = _ui_layer(
                Entity(parent=slot_root, model="quad", position=(0.0, 0.0, -0.04), scale=(0.034, 0.012), color=color.rgb32(42, 108, 224)),
                46,
            )
            # Tiny white-and-black analog clock icon (two frozen hands + 12/3/6/9 numbers) for Archmage's Stop
            clock_root = Entity(parent=slot_root, enabled=False)
            clk_blk = color.rgb32(18, 20, 26)
            for num_txt, nx, ny in (("12", 0.0, 0.0165), ("3", 0.0175, 0.0), ("6", 0.0, -0.0165), ("9", -0.0175, 0.0)):
                _ui_layer(
                    Text(
                        parent=clock_root,
                        text=num_txt,
                        origin=(0, 0),
                        position=(nx, ny, -0.045),
                        scale=0.34,
                        color=clk_blk,
                        use_tags=False,
                    ),
                    46,
                )
            # Frozen short hour hand (pointing ~10 o'clock) + longer minute hand (pointing ~2 o'clock) + center pin
            _ui_layer(
                Entity(parent=clock_root, model="quad", position=(-0.0052, 0.0030, -0.046), scale=(0.013, 0.0034), rotation_z=-30.0, color=clk_blk),
                47,
            )
            _ui_layer(
                Entity(parent=clock_root, model="quad", position=(0.0068, 0.0040, -0.047), scale=(0.018, 0.0026), rotation_z=30.0, color=clk_blk),
                47,
            )
            _ui_layer(
                Entity(parent=clock_root, model="quad", position=(0.0, 0.0, -0.048), scale=(0.0045, 0.0045), color=clk_blk),
                47,
            )
            # Thief/bandit mask icon: black hat, skin face, purple eye-mask with eye holes
            mask_root = Entity(parent=slot_root, enabled=False)
            hat_blk = color.rgb32(14, 14, 20)
            for mx_, my_, mz_, msx, msy, mcol, mlay in (
                (0.0, 0.0, -0.040, 0.048, 0.048, color.rgb32(52, 44, 78), 46),  # dusky backdrop
                (0.0, 0.0150, -0.044, 0.020, 0.014, hat_blk, 46),  # hat crown
                (0.0, 0.0078, -0.046, 0.040, 0.006, hat_blk, 47),  # hat brim
                (0.0, 0.0010, -0.044, 0.026, 0.015, color.rgb32(236, 200, 160), 46),  # face
                (0.0, 0.0010, -0.046, 0.030, 0.008, color.rgb32(132, 58, 206), 47),  # purple eye-mask
                (-0.0070, 0.0010, -0.048, 0.0065, 0.0035, color.rgb32(250, 246, 255), 48),  # left eye hole
                (0.0070, 0.0010, -0.048, 0.0065, 0.0035, color.rgb32(250, 246, 255), 48),  # right eye hole
                (0.0, -0.0090, -0.046, 0.010, 0.0025, color.rgb32(120, 50, 50), 47),  # smirk
            ):
                _ui_layer(
                    Entity(parent=mask_root, model="quad", position=(mx_, my_, mz_), scale=(msx, msy), color=mcol),
                    mlay,
                )
            # Pixel-art icon (see ui/status_icons.py): one nearest-filtered quad, texture swapped per effect
            art = _ui_layer(
                Entity(parent=slot_root, model="quad", position=(0.0, 0.0, -0.045), scale=(0.040, 0.040), enabled=False),
                46,
            )
            timer_bg = _ui_layer(
                Entity(parent=slot_root, model="quad", position=(0.0, -0.040, -0.03), scale=(0.058, 0.020), color=color.rgba32(14, 18, 30, 210)),
                45,
            )
            timer_txt = _ui_layer(
                Text(
                    parent=slot_root,
                    text="",
                    origin=(0, 0),
                    position=(0.0, -0.040, -0.05),
                    scale=0.52,
                    color=color.rgb32(232, 244, 255),
                    use_tags=False,
                ),
                47,
            )
            self._slots.append({
                "root": slot_root,
                "border": border,
                "bg": bg,
                "cross_v": cross_v,
                "cross_h": cross_h,
                "clock_root": clock_root,
                "mask_root": mask_root,
                "art": art,
                "timer_bg": timer_bg,
                "timer_txt": timer_txt,
                "_last_timer": "",
                "_last_style": None,
                "_last_pos": None,
            })

    def _slot_index_at_pointer(self) -> int:
        if not self.root.enabled:
            return -1
        mx, my = float(mouse.x), float(mouse.y)
        for i, slot in enumerate(self._slots):
            eff = self._slot_effects[i]
            if eff is None or not slot["root"].enabled:
                continue
            sx, sy = float(slot["root"].x), float(slot["root"].y)
            if abs(mx - sx) <= 0.032 and (sy - 0.052) <= my <= (sy + 0.032):
                return i
        return -1

    def spell_at_pointer(self) -> ActiveSpellEffect | None:
        idx = self._slot_index_at_pointer()
        return self._slot_effects[idx] if idx >= 0 else None

    def is_pointer_over(self) -> bool:
        return self._slot_index_at_pointer() >= 0

    def handle_right_click(self, effects: PlayerEffectManager) -> tuple[bool, ActiveSpellEffect | None]:
        """Right-click a buff icon to dismiss it immediately. Debuffs cannot be cancelled this way."""
        eff = self.spell_at_pointer()
        if eff is None:
            return False, None
        cancelled = effects.cancel_buff(eff.spell_id)
        if cancelled is not None:
            self.update(
                effects,
                show_hud=self.root.enabled,
                anchor_x=self._last_anchor_x,
                anchor_y=self._last_anchor_y,
            )
        return True, cancelled

    def update(
        self,
        effects: PlayerEffectManager,
        show_hud: bool = True,
        anchor_x: float = 0.0,
        anchor_y: float = -0.376,
        tip_label: str = "",
    ) -> None:
        """Show one icon and timer per active effect at the anchor, with a tooltip for the hovered one."""
        self._last_anchor_x = anchor_x
        self._last_anchor_y = anchor_y
        if not show_hud:
            _set_enabled(self.root, False)
            if self._tip_root is not None:
                _set_enabled(self._tip_root, False)
            if self._has_any_slot:
                for i in range(len(self._slots)):
                    self._slot_effects[i] = None
                    _set_enabled(self._slots[i]["root"], False)
                self._has_any_slot = False
            return
        active = [e for e in effects.active_list() if not getattr(e, "is_cast_fx", False)][: self._MAX_SLOTS]
        if not active:
            _set_enabled(self.root, False)
            if self._tip_root is not None:
                _set_enabled(self._tip_root, False)
            if self._has_any_slot:
                for i in range(len(self._slots)):
                    self._slot_effects[i] = None
                    _set_enabled(self._slots[i]["root"], False)
                self._has_any_slot = False
            return
        n = len(active)
        self._ensure_slots(n)
        self._ensure_tip()
        _set_enabled(self.root, True)
        self._has_any_slot = True
        n = len(active)
        spacing = 0.072
        start_x = anchor_x - 0.5 * (n - 1) * spacing
        base_y = anchor_y
        hovered_idx = -1
        mx, my = float(mouse.x), float(mouse.y)
        for i, slot in enumerate(self._slots):
            if i < n:
                eff: ActiveSpellEffect = active[i]
                self._slot_effects[i] = eff
                sx = start_x + i * spacing
                _set_enabled(slot["root"], True)
                pos_key = (sx, base_y)
                if slot["_last_pos"] != pos_key:
                    slot["_last_pos"] = pos_key
                    slot["root"].position = (sx, base_y, 0.0)
                is_hov = abs(mx - sx) <= 0.032 and (base_y - 0.052) <= my <= (base_y + 0.032)
                if is_hov:
                    hovered_idx = i
                art_name = resolve_icon_art(eff)
                style_key = (eff.icon_style, bool(eff.is_debuff), is_hov, art_name)
                if slot["_last_style"] != style_key:
                    slot["_last_style"] = style_key
                    is_clock = eff.icon_style == "analog_clock"
                    is_mask = eff.icon_style == "bandit_mask"
                    _set_enabled(slot["clock_root"], is_clock)
                    _set_enabled(slot["mask_root"], is_mask)
                    _set_enabled(slot["cross_v"], not (is_clock or is_mask or art_name))
                    _set_enabled(slot["cross_h"], not (is_clock or is_mask or art_name))
                    _set_enabled(slot["art"], bool(art_name))
                    if art_name:
                        slot["art"].texture = icon_texture(art_name)
                        bg_rgb, border_rgb = tile_colors(art_name, bool(eff.is_debuff), is_hov)
                        slot["bg"].color = color.rgb32(*bg_rgb)
                        slot["border"].color = color.rgb32(*border_rgb)
                    elif is_mask:
                        slot["bg"].color = color.rgb32(52, 44, 78)
                        slot["border"].color = color.rgb32(246, 206, 92) if is_hov else color.rgb32(112, 56, 176)
                    elif is_clock:
                        slot["bg"].color = color.rgb32(250, 252, 255)
                        slot["border"].color = color.rgb32(246, 206, 92) if is_hov else color.rgb32(18, 20, 26)
                    elif eff.is_debuff:
                        slot["bg"].color = color.rgb32(255, 236, 236)
                        slot["cross_v"].color = color.rgb32(204, 42, 42)
                        slot["cross_h"].color = color.rgb32(204, 42, 42)
                        slot["border"].color = color.rgb32(198, 46, 46)
                    elif eff.icon_style == "blue_cross":
                        slot["bg"].color = color.rgb32(248, 250, 255)
                        slot["cross_v"].color = color.rgb32(42, 108, 224)
                        slot["cross_h"].color = color.rgb32(42, 108, 224)
                        slot["border"].color = color.rgb32(246, 206, 92) if is_hov else color.rgb32(46, 86, 168)
                    elif eff.icon_style == "green_cross":
                        slot["bg"].color = color.rgb32(244, 255, 246)
                        slot["cross_v"].color = color.rgb32(48, 178, 86)
                        slot["cross_h"].color = color.rgb32(48, 178, 86)
                        slot["border"].color = color.rgb32(246, 206, 92) if is_hov else color.rgb32(36, 124, 62)
                    else:
                        slot["bg"].color = color.rgb32(255, 242, 238)
                        slot["cross_v"].color = color.rgb32(218, 62, 46)
                        slot["cross_h"].color = color.rgb32(218, 62, 46)
                        slot["border"].color = color.rgb32(246, 206, 92) if is_hov else color.rgb32(142, 38, 32)
                rem_txt = eff.format_remaining()
                show_timer = bool(rem_txt)
                _set_enabled(slot["timer_bg"], show_timer)
                _set_enabled(slot["timer_txt"], show_timer)
                if slot["_last_timer"] != rem_txt:
                    slot["_last_timer"] = rem_txt
                    slot["timer_txt"].text = rem_txt
            else:
                self._slot_effects[i] = None
                _set_enabled(slot["root"], False)

        if hovered_idx >= 0:
            heff = self._slot_effects[hovered_idx]
            if heff is not None:
                tip = f"{heff.name} (Right-click to remove)" if heff.can_cancel_by_click else f"{heff.name} (Cannot remove)"
                if tip_label:
                    tip = f"{tip_label}: {tip}"
                if self._last_tip_text != tip:
                    self._last_tip_text = tip
                    self._tip_txt.text = tip
                    self._tip_bg.scale_x = max(0.22, min(0.56, len(tip) * 0.0092 + 0.032))
                hx = float(self._slots[hovered_idx]["root"].x)
                hy = base_y + 0.052
                if hy + 0.016 > 0.5:
                    # Near the top of the screen (e.g. top-left player bar): show tooltip below the icon row
                    hy = base_y - 0.080
                half_sw = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
                half_tip = float(self._tip_bg.scale_x) * 0.5
                hx = max(-half_sw + half_tip + 0.012, min(half_sw - half_tip - 0.012, hx))
                self._tip_root.position = (hx, hy, 0.0)
                _set_enabled(self._tip_root, True)
            else:
                _set_enabled(self._tip_root, False)
        else:
            _set_enabled(self._tip_root, False)


class PlayerHealthBarUI:
    """Draggable Warcraft-style red Player Health Bar with a Padlock icon toggle."""

    def __init__(self, parent: Entity, base_x: float = 0.0, base_y: float = -0.452) -> None:
        """Build the draggable, lockable player health bar."""
        self._bar_w: float = 0.328
        self._panel_w: float = 0.382
        self._panel_h: float = 0.044
        self.locked: bool = True
        self._dragging: bool = False
        self._drag_off_x: float = 0.0
        self._drag_off_y: float = 0.0
        self._last_hp_label: str = ""

        self.root = Entity(parent=parent, position=(base_x, base_y, 0.0))

        self._unlock_frame = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._panel_w + 0.012, self._panel_h + 0.012),
                color=color.rgba32(246, 196, 82, 226),
                enabled=False,
            ),
            23,
        )
        self._frame = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._panel_w, self._panel_h),
                color=color.rgba32(24, 22, 26, 242),
            ),
            24,
        )
        # Red health bar shifted slightly left inside the frame so the padlock sits neatly on the right end
        bar_cx = -0.016
        self._bar_cx = bar_cx
        self._trough = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(bar_cx, 0.0),
                scale=(self._bar_w, 0.028),
                color=color.rgba32(58, 18, 20, 240),
            ),
            26,
        )
        self._fill = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(bar_cx, 0.0),
                scale=(self._bar_w, 0.028),
                color=color.rgb32(198, 38, 42),
            ),
            28,
        )
        self._highlight = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(bar_cx, 0.008),
                scale=(self._bar_w, 0.008),
                color=color.rgba32(238, 86, 84, 150),
            ),
            29,
        )
        self._text = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0, 0),
                position=(bar_cx, 0.0),
                scale=0.64,
                color=color.rgb32(252, 246, 242),
                use_tags=False,
            ),
            31,
        )
        self._lock_btn = PadlockToggleButton(
            parent=self.root,
            position=(self._panel_w * 0.5 - 0.019, 0.0),
            on_click=self.toggle_lock,
            size=0.026,
            base_order=32,
            locked=True,
        )

    def toggle_lock(self) -> bool:
        self.locked = not self.locked
        if self.locked:
            self._dragging = False
            self._unlock_frame.enabled = False
        else:
            self._unlock_frame.enabled = True
        self._lock_btn.set_locked(self.locked)
        return self.locked

    def is_pointer_over(self) -> bool:
        if not self.root.enabled:
            return False
        mx, my = float(mouse.x), float(mouse.y)
        cx, cy = float(self.root.x), float(self.root.y)
        return abs(mx - cx) <= self._panel_w * 0.5 + 0.008 and abs(my - cy) <= self._panel_h * 0.5 + 0.008

    def update(self, hp: int, max_hp: int, rested: bool = False) -> None:
        if not self.root.enabled:
            return
        # Smooth clamped drag while unlocked
        if not self.locked:
            if mouse.left:
                if not self._dragging:
                    if self.is_pointer_over() and not self._lock_btn.is_pointer_over():
                        self._dragging = True
                        self._drag_off_x = float(self.root.x) - float(mouse.x)
                        self._drag_off_y = float(self.root.y) - float(mouse.y)
                if self._dragging:
                    half_sw = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
                    nx = float(mouse.x) + self._drag_off_x
                    ny = float(mouse.y) + self._drag_off_y
                    self.root.x = max(-half_sw + self._panel_w * 0.5 + 0.012, min(half_sw - self._panel_w * 0.5 - 0.012, nx))
                    self.root.y = max(-0.5 + 0.010 + self._panel_h * 0.5, min(0.5 - 0.010 - self._panel_h * 0.5, ny))
            else:
                self._dragging = False

        hp_ratio = max(0.0, min(1.0, hp / max(1, max_hp)))
        fill_w = max(0.001, self._bar_w * hp_ratio)
        fill_x = self._bar_cx - 0.5 * (self._bar_w - fill_w)
        self._fill.scale_x = fill_w
        self._fill.x = fill_x
        self._highlight.scale_x = fill_w
        self._highlight.x = fill_x
        rested_tag = " · RESTED" if rested else ""
        hp_lbl = f"{hp} / {max_hp} HP{rested_tag}"
        if self._last_hp_label != hp_lbl:
            self._last_hp_label = hp_lbl
            self._text.text = hp_lbl

    @property
    def buff_anchor(self) -> tuple[float, float]:
        """Position buffs cleanly directly above the health bar wherever it is dragged."""
        return (float(self.root.x), float(self.root.y) + 0.076)


def build_mercenary_effect_manager(merc) -> PlayerEffectManager:
    """Build a live `PlayerEffectManager` snapshot of a mercenary's active buffs and debuffs."""
    mgr = PlayerEffectManager()
    if merc is None or not merc.alive:
        return mgr
    if float(merc.bless_timer) > 0.0:
        t = float(merc.bless_timer)
        mgr.active["merc_bless"] = ActiveSpellEffect(
            spell_id="merc_bless",
            name="Bless",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 600.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(136, 212, 255),
            core_rgb=(226, 246, 255),
            icon_style="blue_cross",
        )
    if float(merc.regen_timer) > 0.0:
        t = float(merc.regen_timer)
        mgr.active["merc_regen"] = ActiveSpellEffect(
            spell_id="merc_regen",
            name="Regen",
            effect_type="regen",
            remaining_s=t,
            duration_s=max(t, 120.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(88, 224, 134),
            core_rgb=(210, 255, 224),
            icon_style="green_cross",
        )
    if float(merc.haste_timer) > 0.0:
        t = float(merc.haste_timer)
        mgr.active["merc_haste"] = ActiveSpellEffect(
            spell_id="merc_haste",
            name="Haste",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 30.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(250, 220, 88),
            core_rgb=(255, 246, 186),
            icon_style="blue_cross",
        )
    if float(merc.enrage_timer) > 0.0:
        t = float(merc.enrage_timer)
        mgr.active["merc_enrage"] = ActiveSpellEffect(
            spell_id="merc_enrage",
            name="Enrage",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 30.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(242, 74, 62),
            core_rgb=(255, 196, 146),
            icon_style="red_orb",
        )
    if float(merc.fervor_timer) > 0.0:
        t = float(merc.fervor_timer)
        mgr.active["merc_fervor"] = ActiveSpellEffect(
            spell_id="merc_fervor",
            name="Fervor",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 60.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(228, 62, 54),
            core_rgb=(255, 206, 186),
            icon_style="red_cross",
        )
    if float(merc.fire_ward_timer) > 0.0:
        t = float(merc.fire_ward_timer)
        mgr.active["merc_ward_fire"] = ActiveSpellEffect(
            spell_id="merc_ward_fire",
            name="Ward: Fire",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 300.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(255, 118, 52),
            core_rgb=(255, 226, 174),
            icon_style="ward_ring",
        )
    if float(merc.water_ward_timer) > 0.0:
        t = float(merc.water_ward_timer)
        mgr.active["merc_ward_water"] = ActiveSpellEffect(
            spell_id="merc_ward_water",
            name="Ward: Water",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 300.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(66, 178, 255),
            core_rgb=(204, 240, 255),
            icon_style="ward_ring",
        )
    if float(merc.shadow_ward_timer) > 0.0:
        t = float(merc.shadow_ward_timer)
        mgr.active["merc_ward_shadow"] = ActiveSpellEffect(
            spell_id="merc_ward_shadow",
            name="Ward: Shadow",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 300.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(156, 86, 232),
            core_rgb=(228, 204, 255),
            icon_style="ward_ring",
        )
    if float(getattr(merc, "water_walk_timer", 0.0) or 0.0) > 0.0:
        t = float(merc.water_walk_timer)
        mgr.active["merc_water_walking"] = ActiveSpellEffect(
            spell_id="merc_water_walking",
            name="Water Walking",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 180.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(60, 150, 230),
            core_rgb=(200, 235, 255),
            icon_style="ward_ring",
        )
    if bool(getattr(merc, "stealth_active", False)) and float(getattr(merc, "stealth_timer", 0.0)) > 0.0:
        t = float(merc.stealth_timer)
        mgr.active["merc_stealth"] = ActiveSpellEffect(
            spell_id="merc_stealth",
            name="Shadow Stealth",
            effect_type="buff",
            remaining_s=t,
            duration_s=max(t, 6.0),
            dispellable=False,
            is_debuff=False,
            color_rgb=(132, 168, 246),
            core_rgb=(214, 232, 255),
            icon_style="bandit_mask",
        )
    if float(merc.stop_timer) > 0.0:
        t = float(merc.stop_timer)
        mgr.active["merc_stop"] = ActiveSpellEffect(
            spell_id="archmage_stop",
            name="Archmage's Stop",
            effect_type="debuff",
            remaining_s=t,
            duration_s=max(t, 5.0),
            dispellable=False,
            is_debuff=True,
            speed_multiplier=0.0,
            color_rgb=(246, 248, 252),
            core_rgb=(18, 20, 26),
            icon_style="analog_clock",
            aura_style="overhead_clock",
            is_time_stop=True,
        )
    if float(merc.slow_timer) > 0.0:
        t = float(merc.slow_timer)
        mgr.active["merc_slow"] = ActiveSpellEffect(
            spell_id="merc_slow",
            name="Slowed",
            effect_type="debuff",
            remaining_s=t,
            duration_s=max(t, 12.0),
            dispellable=False,
            is_debuff=True,
            color_rgb=(218, 138, 66),
            core_rgb=(255, 224, 152),
            icon_style="red_orb",
        )
    return mgr


class SummonBuffBarsUI:
    """Stacked buff/debuff icon strips (with hover tooltips) for active summoned player companions."""

    _MAX_SUMMONS: int = 3

    def __init__(self) -> None:
        self._bars: list[ActiveBuffBarUI] = []
        self._live_summons: list = []

    def is_pointer_over(self) -> bool:
        return any(b.is_pointer_over() for b in self._bars)

    def summon_at_pointer(self):
        """Return the summoned companion whose buff strip is currently under the pointer, or None."""
        for i, bar in enumerate(self._bars):
            if i < len(self._live_summons) and bar.is_pointer_over():
                return self._live_summons[i]
        return None

    def update(self, summons, *, show_hud: bool, anchor_x: float, anchor_y: float, step_y: float = 0.09) -> None:
        """Show one strip per summon, stacked upward from `anchor_y`; hide unused strips."""
        live = [
            s for s in (summons or [])
            if s is not None and getattr(s, "alive", False) and not getattr(s, "removed", False)
        ][: self._MAX_SUMMONS]
        self._live_summons = list(live) if show_hud else []
        if show_hud:
            while len(self._bars) < len(live):
                self._bars.append(ActiveBuffBarUI())
        for i, bar in enumerate(self._bars):
            if show_hud and i < len(live):
                eff = build_mercenary_effect_manager(live[i])
                bar.update(
                    eff,
                    show_hud=True,
                    anchor_x=anchor_x,
                    anchor_y=anchor_y + i * step_y,
                    tip_label=str(getattr(live[i], "name", "Summon")),
                )
            else:
                bar.update(_EMPTY_EFFECTS, show_hud=False)


class MercenaryHealthBarUI(PlayerHealthBarUI):
    """Independent draggable orange Mercenary Health Bar with padlock toggle and buff/debuff strip.

    Visible only while a hired mercenary is alive. Shares the exact frame, lock/unlock,
    drag-to-move, and buff-anchor mechanics of `PlayerHealthBarUI`, tinted warm orange.
    """

    DEFAULT_POS: tuple[float, float] = (0.42, -0.452)

    def __init__(
        self,
        parent: Entity,
        base_x: float = DEFAULT_POS[0],
        base_y: float = DEFAULT_POS[1],
    ) -> None:
        super().__init__(parent=parent, base_x=base_x, base_y=base_y)
        # Distinct warm-orange mercenary health palette (vs. red player health bar)
        self._trough.color = color.rgba32(62, 30, 10, 240)
        self._fill.color = color.rgb32(226, 122, 26)
        self._highlight.color = color.rgba32(255, 184, 82, 165)
        self.buff_bar = ActiveBuffBarUI()
        self._errand_mode: bool = False
        self._build_hourglass()
        self.root.enabled = False
        self.buff_bar.root.enabled = False

    # Errand ("away on a quest turn-in") palette: cool slate-blue instead of warm orange
    _ERRAND_TROUGH = (14, 30, 52, 240)
    _ERRAND_FILL = (74, 150, 212)
    _ERRAND_HIGHLIGHT = (170, 218, 255, 165)

    def _build_hourglass(self) -> None:
        """Pixel hourglass glyph at the bar's left end (top/bottom caps, two bulbs, a sand level quad)."""
        gx = -self._panel_w * 0.5 + 0.022
        self._hg_root = Entity(parent=self.root, position=(gx, 0.0), enabled=False)
        parts = (
            # (x, y, w, h, rgba, order)
            (0.0, 0.0155, 0.026, 0.004, (236, 214, 150, 255), 34),  # top cap
            (0.0, -0.0155, 0.026, 0.004, (236, 214, 150, 255), 34),  # bottom cap
            (0.0, 0.0090, 0.020, 0.006, (190, 226, 255, 200), 33),  # upper bulb (wide)
            (0.0, 0.0035, 0.012, 0.006, (190, 226, 255, 200), 33),  # upper bulb (narrow)
            (0.0, 0.0, 0.004, 0.004, (190, 226, 255, 220), 33),  # neck
            (0.0, -0.0035, 0.012, 0.006, (190, 226, 255, 200), 33),  # lower bulb (narrow)
            (0.0, -0.0090, 0.020, 0.006, (190, 226, 255, 200), 33),  # lower bulb (wide)
        )
        for x, y, w, h, rgba, order in parts:
            _ui_layer(
                Entity(parent=self._hg_root, model="quad", position=(x, y), scale=(w, h), color=color.rgba32(*rgba)),
                order,
            )
        # Sand: shrinks in the top bulb as the lower pile grows (driven by errand progress)
        self._hg_sand_top = _ui_layer(
            Entity(parent=self._hg_root, model="quad", position=(0.0, 0.0090), scale=(0.016, 0.004), color=color.rgb32(238, 196, 96)),
            35,
        )
        self._hg_sand_bot = _ui_layer(
            Entity(parent=self._hg_root, model="quad", position=(0.0, -0.0105), scale=(0.016, 0.001), color=color.rgb32(238, 196, 96)),
            35,
        )

    def _set_errand_mode(self, on: bool) -> None:
        if on == self._errand_mode:
            return
        self._errand_mode = on
        self._hg_root.enabled = on
        self._last_hp_label = ""
        if on:
            self._trough.color = color.rgba32(*self._ERRAND_TROUGH)
            self._fill.color = color.rgb32(*self._ERRAND_FILL)
            self._highlight.color = color.rgba32(*self._ERRAND_HIGHLIGHT)
            self._trough.x = 0.018
            self._trough.scale_x = 0.296
        else:
            self._trough.color = color.rgba32(62, 30, 10, 240)
            self._fill.color = color.rgb32(226, 122, 26)
            self._highlight.color = color.rgba32(255, 184, 82, 165)
            self._trough.x = 0.0
            self._trough.scale_x = self._bar_w

    def update_errand(self, errand, *, show_hud: bool = True) -> None:
        """Errand view: blue bar that fills as the mercenary's quest turn-in timer runs, with an hourglass."""
        vis = show_hud and errand is not None
        if self.root.enabled != vis:
            self.root.enabled = vis
        if not vis:
            self._dragging = False
            self.buff_bar.update(_EMPTY_EFFECTS, show_hud=False)
            return
        self._set_errand_mode(True)
        self.buff_bar.update(_EMPTY_EFFECTS, show_hud=False)
        prog = float(errand.progress)
        super().update(int(round(prog * 1000)), 1000, rested=False)
        short_name = str(getattr(errand.merc, "name", "Mercenary")).split()[0]
        lbl = errand.label(short_name)
        if self._last_hp_label != lbl:
            self._last_hp_label = lbl
            self._text.text = lbl
        # sand drains from the top bulb into the bottom one
        self._hg_sand_top.scale_y = max(0.0005, 0.004 * (1.0 - prog))
        self._hg_sand_top.y = 0.0090 - 0.002 * prog
        self._hg_sand_bot.scale_y = max(0.0005, 0.005 * prog)
        self._hg_sand_bot.y = -0.0120 + 0.0025 * prog

    def is_pointer_over(self) -> bool:
        return super().is_pointer_over() or self.buff_bar.is_pointer_over()

    def update_mercenary(self, merc, *, show_hud: bool = True) -> None:
        """Update visibility, drag position, orange HP fill, label, and buff/debuff strip."""
        alive = merc is not None and bool(merc.alive) and not bool(merc.removed)
        vis = show_hud and alive
        if self.root.enabled != vis:
            self.root.enabled = vis
        if not vis:
            self._dragging = False
            self.buff_bar.update(_EMPTY_EFFECTS, show_hud=False)
            return
        self._set_errand_mode(False)

        super().update(merc.hp, merc.max_hp, rested=False)
        short_name = str(merc.name).split()[0]
        hp_lbl = f"{short_name} · {merc.hp} / {merc.max_hp} HP"
        if self._last_hp_label != hp_lbl:
            self._last_hp_label = hp_lbl
            self._text.text = hp_lbl

        merc_effects = build_mercenary_effect_manager(merc)
        ax, ay = self.buff_anchor
        self.buff_bar.update(merc_effects, show_hud=True, anchor_x=ax, anchor_y=ay)


class PlayerSpellAuraVisual:
    """Lightweight player spell aura supporting orbiting motes AND reusable rising glowing circles (`rising_rings`)."""

    def __init__(self) -> None:
        self.root = Entity(enabled=False)
        self._built: bool = False
        self._bars: list[Entity] = []
        self._rings: list[Entity] = []
        self._arrows: list[tuple[Entity, list[Entity]]] = []
        self._rising_arrows_root: Entity | None = None
        self._clock_root: Entity | None = None
        self._cross_root: Entity | None = None
        self._song_notes: list[tuple[Entity, list[Entity]]] = []
        self._active_ring_count: int = 1
        self._last_spell_id: str = ""
        self._aura_kind: str = "bless"

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        self._bars = [
            Entity(
                parent=self.root,
                model="cube",
                scale=(0.09, 0.34, 0.09),
                color=color.rgba32(136, 212, 255, 214),
                shader=unlit_shader,
                unlit=True,
            )
            for _ in range(6)
        ]
        self._rings = [
            Entity(
                parent=self.root,
                model=make_rising_ring_mesh(),
                color=color.rgba32(74, 224, 122, 210),
                shader=unlit_shader,
                unlit=True,
                double_sided=True,
                enabled=False,
            )
            for _ in range(4)
        ]
        for _ in range(4):
            a_root = Entity(parent=self.root, enabled=False)
            self._arrows.append((a_root, build_arrow_glyph(a_root, pointing_up=False)))
        self._rising_arrows_root = Entity(parent=self.root, enabled=False)
        for ax, az, rot_y in ((0.80, 0.0, 90), (-0.80, 0.0, -90), (0.0, 0.80, 0), (0.0, -0.80, 180)):
            ar = Entity(parent=self._rising_arrows_root, position=(ax, 0.0, az), rotation=(0, rot_y, 0))
            build_arrow_glyph(
                ar,
                pointing_up=True,
                colors=((64, 232, 255, 240), (64, 232, 255, 240), (142, 244, 255, 244), (214, 252, 255, 248)),
            )
        self._clock_root = build_frozen_analog_clock(self.root)
        self._clock_root.enabled = False
        self._cross_root = build_fervor_cross(self.root)
        # Passive ambient musical notes (2 staggered eighth-notes drifting gently upward around the player)
        self._song_notes = []
        for _ in range(2):
            n_root = Entity(parent=self.root, enabled=False)
            n_parts = [
                Entity(parent=n_root, model="cube", position=(0.0, 0.0, 0.0), scale=(0.098, 0.074, 0.036), color=color.rgba32(252, 224, 112, 235), shader=unlit_shader, unlit=True),
                Entity(parent=n_root, model="cube", position=(0.038, 0.105, 0.0), scale=(0.024, 0.190, 0.026), color=color.rgba32(252, 224, 112, 235), shader=unlit_shader, unlit=True),
                Entity(parent=n_root, model="cube", position=(0.070, 0.175, 0.0), scale=(0.064, 0.032, 0.026), rotation=(0, 0, -20), color=color.rgba32(252, 224, 112, 235), shader=unlit_shader, unlit=True),
            ]
            self._song_notes.append((n_root, n_parts))

    @staticmethod
    def _classify_aura(eff: ActiveSpellEffect) -> str:
        if eff.aura_style:
            return eff.aura_style
        sid = eff.spell_id.lower()
        if "greenwood" in sid:
            return "rising_rings"
        if "enrage" in sid or eff.effect_type == "enrage":
            return "enrage"
        if eff.effect_type == "regen" or "regen" in sid:
            return "regen"
        if eff.effect_type == "healing" or "heal" in sid:
            return "heal"
        return "bless"

    _CYCLE_INTERVAL_S: float = 2.2

    @staticmethod
    def select_active_buff(
        active: list[ActiveSpellEffect],
        time_s: float,
        cycle_s: float = 2.2,
    ) -> tuple[ActiveSpellEffect, float]:
        """Pick which active buff aura to display in cast order, returning `(effect, slot_progress_0_to_1)`."""
        for ef in active:
            if getattr(ef, "is_time_stop", False) or ef.aura_style == "overhead_clock":
                return ef, 0.5
        for ef in active:
            if getattr(ef, "is_cast_fx", False) or ef.effect_type == "healing":
                return ef, 0.5
        if len(active) <= 1 or cycle_s <= 0.0:
            return active[0], 0.5
        slot_idx = int(max(0.0, time_s) // cycle_s) % len(active)
        slot_p = (max(0.0, time_s) % cycle_s) / cycle_s
        return active[slot_idx], slot_p

    def update(self, effects: PlayerEffectManager, px: float, py: float, pz: float, time_s: float, visible: bool = True) -> None:
        """Animate the aura around the player for each active effect's style in turn."""
        active = effects.active_list()
        # Candlelight is a lasting orb (`ui/candlelight.py`); Morph is a full-body form change with no orbiting aura
        active = [e for e in active if e.aura_style not in ("candlelight", "morph") and not e.morph_form]
        if not visible or not active:
            _set_enabled(self.root, False)
            self._last_spell_id = ""
            return
        cycling = len(active) > 1
        eff, slot_p = self.select_active_buff(active, time_s, self._CYCLE_INTERVAL_S)
        self._ensure_built()
        _set_enabled(self.root, True)
        if self._last_spell_id != eff.spell_id:
            self._last_spell_id = eff.spell_id
            self._aura_kind = self._classify_aura(eff)
            use_rings = self._aura_kind == "rising_rings"
            use_arrows = self._aura_kind == "falling_arrows"
            use_rising_arrows = self._aura_kind == "rising_arrows"
            use_clock = self._aura_kind == "overhead_clock"
            use_cross = self._aura_kind == "overhead_cross"
            use_song = self._aura_kind == "song"
            glyph_kind = STATUS_GLYPH_STYLES.get(self._aura_kind, "")
            glyphs = self.__dict__.setdefault("_status_glyph_roots", {})
            for gk, groot in glyphs.items():
                _set_enabled(groot, gk == glyph_kind)
            if glyph_kind and glyph_kind not in glyphs:
                glyphs[glyph_kind] = build_status_glyph(glyph_kind, self.root)
                _set_enabled(glyphs[glyph_kind], True)
            _set_enabled(self._cross_root, use_cross)
            _set_enabled(self._rising_arrows_root, use_rising_arrows)
            for n_root, _ in self._song_notes:
                _set_enabled(n_root, False)
            self._active_ring_count = max(1, min(len(self._rings), int(getattr(eff, "aura_ring_count", 1))))
            show_bars = not (use_rings or use_arrows or use_rising_arrows or use_clock or use_cross or use_song or bool(glyph_kind))
            for bar in self._bars:
                _set_enabled(bar, show_bars)
            for idx_r, ring in enumerate(self._rings):
                _set_enabled(ring, use_rings and (idx_r < self._active_ring_count))
            for a_root, _ in self._arrows:
                _set_enabled(a_root, use_arrows)
            _set_enabled(self._clock_root, use_clock)
            if show_bars:
                c1 = color.rgba32(*eff.color_rgb, 216)
                c2 = color.rgba32(*eff.core_rgb, 234)
                for i, bar in enumerate(self._bars):
                    bar.color = c1 if i % 2 == 0 else c2
                    style_orbit_bar(bar, self._aura_kind, i)

        kind = self._aura_kind
        if kind == "song":
            # Calm, clearly readable ambient music: 2 staggered eighth-notes drifting gently upward around the player
            period = 3.2
            vis_dur = 2.1
            for idx, (n_root, n_parts) in enumerate(self._song_notes):
                cycle = (time_s + idx * (period * 0.5)) % period
                if cycle < vis_dur:
                    t = cycle / vis_dur
                    fade = (t / 0.20) if t < 0.20 else (max(0.0, (1.0 - t) / 0.30) if t > 0.70 else 1.0)
                    alpha = int(round(235 * fade))
                    rgb = eff.color_rgb if idx == 0 else eff.core_rgb
                    nc = color.rgba32(rgb[0], rgb[1], rgb[2], alpha)
                    for pt in n_parts:
                        pt.color = nc
                    side = 0.48 if idx == 0 else -0.48
                    n_root.position = (
                        px + side + math.sin(t * math.pi * 1.8 + idx) * 0.12,
                        py + 1.48 + t * 0.72,
                        pz + (0.18 if idx == 0 else -0.14),
                    )
                    n_root.rotation_y = (28.0 if idx == 0 else -28.0) + math.sin(t * math.pi) * 18.0
                    _set_enabled(n_root, True)
                else:
                    _set_enabled(n_root, False)
            return
        if kind in STATUS_GLYPH_STYLES:
            groot = self.__dict__.get("_status_glyph_roots", {}).get(STATUS_GLYPH_STYLES[kind])
            if groot is not None:
                pose_status_glyph(groot, px, py, pz, time_s, head_y=2.3)
            return
        if kind == "overhead_cross":
            pose_fervor_cross(self._cross_root, px, py, pz, time_s)
            return
        if kind == "rising_arrows":
            # 4 crisp geometric upward-pointing cyan arrows rising briskly (matching monster _sync_haste_aura)
            p = (time_s * 0.58) % 1.0
            self._rising_arrows_root.position = (px, py + 0.22 + p * 1.48, pz)
            self._rising_arrows_root.rotation_y = time_s * 42.0
            return
        if kind == "overhead_clock":
            # Suspended frozen white-and-black analog clock directly over the stopped player's head (no bob/spin!)
            self._clock_root.position = (px, py + 2.26, pz)
            self._clock_root.rotation = (0.0, 0.0, 0.0)
            return
        if kind == "rising_rings":
            # Staggered glowing circle(s) rising from the character's feet upward and dissipating at the top
            n_rings = self._active_ring_count
            for i in range(n_rings):
                ring = self._rings[i]
                # When cycling multiple buffs, align ring rise cleanly to this buff's cycle slot (0 -> 1)
                if cycling:
                    p = (slot_p + i / float(n_rings)) % 1.0
                else:
                    p = (time_s * 0.56 + i / float(n_rings)) % 1.0
                pose_rising_ring(ring, i, p, px, py, pz, time_s, eff.color_rgb, eff.core_rgb)
            return

        if kind == "falling_arrows":
            # 4 crisp downward-pointed orange arrows slowly descending from top to bottom and phasing out
            p = slot_p if cycling else ((time_s * 0.22) % 1.0)
            ay = py + 1.92 - p * 1.72
            if p < 0.16:
                fade = p / 0.16
            elif p > 0.64:
                fade = max(0.0, (1.0 - p) / 0.36)
            else:
                fade = 1.0
            alpha = int(round(228 * fade))
            r0, g0, b0 = eff.color_rgb
            c_arrow = color.rgba32(r0, g0, b0, alpha)
            rad = 0.88
            for i, (a_root, parts) in enumerate(self._arrows):
                ang = i * (math.pi * 0.5)
                a_root.position = (px + math.cos(ang) * rad, ay, pz + math.sin(ang) * rad)
                a_root.rotation_y = math.degrees(ang) + 90.0
                for pt in parts:
                    pt.color = c_arrow
            return

        # Smooth fade-in/out at slot transitions when cycling between multiple active buffs
        bar_fade = 1.0
        if cycling:
            if slot_p < 0.12:
                bar_fade = slot_p / 0.12
            elif slot_p > 0.88:
                bar_fade = max(0.0, (1.0 - slot_p) / 0.12)
        a1 = int(round(216 * bar_fade))
        a2 = int(round(234 * bar_fade))
        c1 = color.rgba32(*eff.color_rgb, a1)
        c2 = color.rgba32(*eff.core_rgb, a2)

        for i, bar in enumerate(self._bars):
            if cycling:
                bar.color = c1 if i % 2 == 0 else c2
            pose_orbit_bar(bar, kind, i, len(self._bars), px, py, pz, time_s)


from ui.npc_context_menu_ui import (
    ROW_COLOR_ACTION,
    ROW_COLOR_LEAVE,
    ROW_COLOR_TALK,
    TXT_COLOR_GOLD,
    TXT_COLOR_LIGHT,
    TXT_COLOR_MUTED,
    NpcContextMenuUI,
    NpcMenuOption,
)


class ClericDialogUI(NpcContextMenuUI):
    """Compact floating sanctuary menu when speaking with Brother Aldric (Talk / Bless / Revive / Leave)."""

    def __init__(self, on_bless, on_talk, on_close=None, on_revive=None) -> None:
        super().__init__(on_close=on_close)
        self._on_bless = on_bless
        self._on_talk = on_talk
        self._on_revive = on_revive

    def open_revive(self, entries, on_pick, purse: int = 0, target=None) -> None:
        """Submenu: `entries` = (species_id, first_name, level, cost_copper); unaffordable rows are dimmed."""
        from core.currency import format_copper

        options = []
        for sid, name, lv, cost in entries:
            ok = purse >= cost
            options.append(
                NpcMenuOption(
                    f"{name} Lv{lv}: {format_copper(cost)}",
                    (lambda _s=sid: on_pick(_s)),
                    ROW_COLOR_ACTION if ok else ROW_COLOR_LEAVE,
                    TXT_COLOR_GOLD if ok else TXT_COLOR_MUTED,
                )
            )
        options.append(NpcMenuOption("Back", lambda: self.open(target=target), ROW_COLOR_TALK, TXT_COLOR_LIGHT))
        self.open_menu("Revive a Fallen Merc", options, target=target)

    def open(self, title: str = "Brother Aldric", target=None) -> None:
        options = [
            NpcMenuOption("Talk", self._on_talk, ROW_COLOR_TALK, TXT_COLOR_LIGHT),
            NpcMenuOption("Bless", self._on_bless, ROW_COLOR_ACTION, TXT_COLOR_GOLD),
            NpcMenuOption("Revive", self._on_revive, ROW_COLOR_ACTION, TXT_COLOR_GOLD),
            NpcMenuOption("Leave", None, ROW_COLOR_LEAVE, TXT_COLOR_MUTED),
        ]
        self.open_menu(title, options, target=target)
