"""Bottom-of-screen Active Spell Buff Bar HUD, Player 3D Aura Visual, and Town Cleric Blessing Dialog."""
from __future__ import annotations

import math

from ursina import Entity, Mesh, Text, Vec3, camera, color, mouse, window
from ursina.shaders import unlit_shader

from core.player_effects import ActiveSpellEffect, PlayerEffectManager
from ui.padlock_widget import PadlockToggleButton
from ui.spell_fx_shapes import (
    build_arrow_glyph,
    build_fervor_cross,
    build_frozen_analog_clock,
    make_rising_ring_mesh,
    pose_fervor_cross,
    pose_orbit_bar,
    pose_rising_ring,
    style_orbit_bar,
)

_make_rising_ring_mesh = make_rising_ring_mesh  # backward-compatible alias


def _ui_layer(ent: Entity, order: int) -> Entity:
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class ActiveBuffBarUI:
    """Compact bottom-of-screen active spell icon bar (e.g. blue cross on white square for Bless)."""

    _MAX_SLOTS: int = 6

    def __init__(self) -> None:
        self.root = Entity(parent=camera.ui)
        self._slots: list[dict[str, Entity]] = []
        self._slot_effects: list[ActiveSpellEffect | None] = [None] * self._MAX_SLOTS
        self._last_anchor_x: float = 0.0
        self._last_anchor_y: float = -0.376
        self._last_tip_text: str = ""

        for _ in range(self._MAX_SLOTS):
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
                "timer_bg": timer_bg,
                "timer_txt": timer_txt,
            })

        # Compact hover tooltip above the hovered buff/debuff icon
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
        self._last_anchor_x = anchor_x
        self._last_anchor_y = anchor_y
        if not show_hud:
            self.root.enabled = False
            self._tip_root.enabled = False
            for i in range(self._MAX_SLOTS):
                self._slot_effects[i] = None
            return
        active = [e for e in effects.active_list() if not getattr(e, "is_cast_fx", False)][: self._MAX_SLOTS]
        self.root.enabled = bool(active)
        if not active:
            self._tip_root.enabled = False
            for i in range(self._MAX_SLOTS):
                self._slot_effects[i] = None
                self._slots[i]["root"].enabled = False
            return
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
                slot["root"].enabled = True
                slot["root"].position = (sx, base_y, 0.0)
                is_hov = abs(mx - sx) <= 0.032 and (base_y - 0.052) <= my <= (base_y + 0.032)
                if is_hov:
                    hovered_idx = i
                is_clock = eff.icon_style == "analog_clock"
                is_mask = eff.icon_style == "bandit_mask"
                slot["clock_root"].enabled = is_clock
                slot["mask_root"].enabled = is_mask
                slot["cross_v"].enabled = not (is_clock or is_mask)
                slot["cross_h"].enabled = not (is_clock or is_mask)
                if is_mask:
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
                slot["timer_txt"].text = eff.format_remaining()
            else:
                self._slot_effects[i] = None
                slot["root"].enabled = False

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
                self._tip_root.enabled = True
            else:
                self._tip_root.enabled = False
        else:
            self._tip_root.enabled = False


class PlayerHealthBarUI:
    """Draggable Warcraft-style red Player Health Bar with a Padlock icon toggle."""

    def __init__(self, parent: Entity, base_x: float = 0.0, base_y: float = -0.452) -> None:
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
    if merc is None or not getattr(merc, "alive", False):
        return mgr
    if float(getattr(merc, "bless_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "regen_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "haste_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "enrage_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "fervor_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "fire_ward_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "water_ward_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "shadow_ward_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "stop_timer", 0.0)) > 0.0:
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
    if float(getattr(merc, "slow_timer", 0.0)) > 0.0:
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
        self._bars: list[ActiveBuffBarUI] = [ActiveBuffBarUI() for _ in range(self._MAX_SUMMONS)]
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
                bar.update(PlayerEffectManager(), show_hud=False)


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
        else:
            self._trough.color = color.rgba32(62, 30, 10, 240)
            self._fill.color = color.rgb32(226, 122, 26)
            self._highlight.color = color.rgba32(255, 184, 82, 165)

    def update_errand(self, errand, *, show_hud: bool = True) -> None:
        """Errand view: blue bar that fills as the mercenary's quest turn-in timer runs, with an hourglass."""
        vis = show_hud and errand is not None
        if self.root.enabled != vis:
            self.root.enabled = vis
        if not vis:
            self._dragging = False
            self.buff_bar.update(PlayerEffectManager(), show_hud=False)
            return
        self._set_errand_mode(True)
        self.buff_bar.update(PlayerEffectManager(), show_hud=False)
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
        alive = merc is not None and bool(getattr(merc, "alive", False)) and not bool(getattr(merc, "removed", False))
        vis = show_hud and alive
        if self.root.enabled != vis:
            self.root.enabled = vis
        if not vis:
            self._dragging = False
            self.buff_bar.update(PlayerEffectManager(), show_hud=False)
            return
        self._set_errand_mode(False)

        super().update(merc.hp, merc.max_hp, rested=False)
        short_name = str(getattr(merc, "name", "Mercenary")).split()[0]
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
        self._bars: list[Entity] = [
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
        # Reusable rising-circle aura pool (1 ring for Apprentice/Greenwood, 2 for Adept, up to 4 for higher tiers)
        self._rings: list[Entity] = [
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
        # Reusable 4-arrow downward falling pool (crisp geometric ↓ shape matching Fervor's cross polish)
        self._arrows: list[tuple[Entity, list[Entity]]] = []
        for _ in range(4):
            a_root = Entity(parent=self.root, enabled=False)
            self._arrows.append((a_root, build_arrow_glyph(a_root, pointing_up=False)))
        # Reusable 4-arrow upward rising pool for Haste (matching monster _sync_haste_aura)
        self._rising_arrows_root: Entity = Entity(parent=self.root, enabled=False)
        for ax, az, rot_y in ((0.80, 0.0, 90), (-0.80, 0.0, -90), (0.0, 0.80, 0), (0.0, -0.80, 180)):
            ar = Entity(parent=self._rising_arrows_root, position=(ax, 0.0, az), rotation=(0, rot_y, 0))
            build_arrow_glyph(
                ar,
                pointing_up=True,
                colors=((64, 232, 255, 240), (64, 232, 255, 240), (142, 244, 255, 244), (214, 252, 255, 248)),
            )
        self._clock_root: Entity = build_frozen_analog_clock(self.root)
        self._clock_root.enabled = False
        # Shared Adept's Fervor cross (same builder/pose as monsters in assets/combat/visuals.py)
        self._cross_root: Entity = build_fervor_cross(self.root)
        self._active_ring_count: int = 1
        self._last_spell_id: str = ""
        self._aura_kind: str = "bless"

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
        active = effects.active_list()
        if not visible or not active:
            self.root.enabled = False
            self._last_spell_id = ""
            return
        cycling = len(active) > 1
        eff, slot_p = self.select_active_buff(active, time_s, self._CYCLE_INTERVAL_S)
        self.root.enabled = True
        if self._last_spell_id != eff.spell_id:
            self._last_spell_id = eff.spell_id
            self._aura_kind = self._classify_aura(eff)
            use_rings = self._aura_kind == "rising_rings"
            use_arrows = self._aura_kind == "falling_arrows"
            use_rising_arrows = self._aura_kind == "rising_arrows"
            use_clock = self._aura_kind == "overhead_clock"
            use_cross = self._aura_kind == "overhead_cross"
            self._cross_root.enabled = use_cross
            self._rising_arrows_root.enabled = use_rising_arrows
            self._active_ring_count = max(1, min(len(self._rings), int(getattr(eff, "aura_ring_count", 1))))
            for bar in self._bars:
                bar.enabled = not (use_rings or use_arrows or use_rising_arrows or use_clock or use_cross)
            for idx_r, ring in enumerate(self._rings):
                ring.enabled = use_rings and (idx_r < self._active_ring_count)
            for a_root, _ in self._arrows:
                a_root.enabled = use_arrows
            self._clock_root.enabled = use_clock
            if not (use_rings or use_arrows or use_rising_arrows or use_clock or use_cross):
                c1 = color.rgba32(*eff.color_rgb, 216)
                c2 = color.rgba32(*eff.core_rgb, 234)
                for i, bar in enumerate(self._bars):
                    bar.color = c1 if i % 2 == 0 else c2
                    style_orbit_bar(bar, self._aura_kind, i)

        kind = self._aura_kind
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


class ClericDialogUI:
    """Compact sanctuary dialog when speaking with Brother Aldric in Crownwatch Temple."""

    def __init__(self, on_bless, on_talk, on_close=None) -> None:
        self._on_bless = on_bless
        self._on_talk = on_talk
        self._on_close = on_close
        self.is_open: bool = False

        self.root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, 0.0, -0.18),
                scale=(2.2, 1.2),
                color=color.rgba32(8, 10, 16, 148),
            ),
            130,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.20),
                scale=(0.68, 0.44),
                color=color.rgba32(150, 108, 58, 245),
            ),
            132,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.21),
                scale=(0.65, 0.41),
                color=color.rgba32(107, 79, 54, 252),
            ),
            134,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="BROTHER ALDRIC  —  TOWN CLERIC",
                origin=(0, 0),
                position=(0.0, 0.145, -0.25),
                scale=0.80,
                color=color.rgb32(246, 206, 108),
                use_tags=False,
            ),
            140,
        )
        self.sub_text = _ui_layer(
            Text(
                parent=self.root,
                text="Peace be with you, traveler. How may the Temple assist you?",
                origin=(0, 0),
                position=(0.0, 0.088, -0.25),
                scale=0.60,
                color=color.rgb32(241, 228, 196),
                use_tags=False,
            ),
            140,
        )

        # Button 1: Ask for a Blessing (casts Apprentice's Bless — 10 min!)
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, 0.008, -0.24),
                scale=(0.52, 0.062),
                color=color.rgba32(138, 44, 48, 246),
                on_click=self._handle_bless,
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="[1]  Ask for a Blessing  (Apprentice's Bless · 10 min)",
                origin=(0, 0),
                position=(0.0, 0.008, -0.26),
                scale=0.66,
                color=color.rgb32(255, 240, 204),
                use_tags=False,
            ),
            142,
        )

        # Button 2: Speak with Cleric
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, -0.070, -0.24),
                scale=(0.52, 0.056),
                color=color.rgba32(74, 53, 36, 242),
                on_click=self._handle_talk,
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="[2]  Speak with Brother Aldric",
                origin=(0, 0),
                position=(0.0, -0.070, -0.26),
                scale=0.62,
                color=color.rgb32(241, 228, 196),
                use_tags=False,
            ),
            142,
        )

        # Button 3: Close
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                collider="box",
                position=(0.0, -0.144, -0.24),
                scale=(0.30, 0.048),
                color=color.rgba32(88, 64, 44, 235),
                on_click=self.close,
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="[Esc]  Farewell",
                origin=(0, 0),
                position=(0.0, -0.144, -0.26),
                scale=0.58,
                color=color.rgb32(201, 182, 140),
                use_tags=False,
            ),
            142,
        )

    def open(self) -> None:
        self.is_open = True
        self.root.enabled = True

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.root.enabled = False
        if self._on_close is not None:
            self._on_close()

    def _handle_bless(self) -> None:
        self.close()
        if self._on_bless is not None:
            self._on_bless()

    def _handle_talk(self) -> None:
        self.close()
        if self._on_talk is not None:
            self._on_talk()

    def handle_input(self, key: str) -> bool:
        if not self.is_open:
            return False
        if key in ("escape", "f"):
            self.close()
            return True
        if key in ("1", "enter", "space"):
            self._handle_bless()
            return True
        if key == "2":
            self._handle_talk()
            return True
        return True
