"""Bottom-of-screen Active Spell Buff Bar HUD, Player 3D Aura Visual, and Town Cleric Blessing Dialog."""
from __future__ import annotations

import math

from ursina import Entity, Mesh, Text, Vec3, camera, color, mouse, window
from ursina.shaders import unlit_shader

from core.player_effects import ActiveSpellEffect, PlayerEffectManager
from ui.padlock_widget import PadlockToggleButton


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
        active = effects.active_list()[: self._MAX_SLOTS]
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
                slot["clock_root"].enabled = is_clock
                slot["cross_v"].enabled = not is_clock
                slot["cross_h"].enabled = not is_clock
                if is_clock:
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
            icon_style="blue_cross",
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

    def is_pointer_over(self) -> bool:
        return any(b.is_pointer_over() for b in self._bars)

    def update(self, summons, *, show_hud: bool, anchor_x: float, anchor_y: float, step_y: float = 0.09) -> None:
        """Show one strip per summon, stacked upward from `anchor_y`; hide unused strips."""
        live = [
            s for s in (summons or [])
            if s is not None and getattr(s, "alive", False) and not getattr(s, "removed", False)
        ][: self._MAX_SUMMONS]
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
        self.root.enabled = False
        self.buff_bar.root.enabled = False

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

        super().update(merc.hp, merc.max_hp, rested=False)
        short_name = str(getattr(merc, "name", "Mercenary")).split()[0]
        hp_lbl = f"{short_name} · {merc.hp} / {merc.max_hp} HP"
        if self._last_hp_label != hp_lbl:
            self._last_hp_label = hp_lbl
            self._text.text = hp_lbl

        merc_effects = build_mercenary_effect_manager(merc)
        ax, ay = self.buff_anchor
        self.buff_bar.update(merc_effects, show_hud=True, anchor_x=ax, anchor_y=ay)


def build_frozen_analog_clock(parent: Entity | None = None) -> Entity:
    """Build a crisp 3D blocky white-and-black analog clock with numbers (12, 3, 6, 9) and two frozen hands.

    Double-sided (+Z and -Z faces) with strictly staggered Z planes (>= 0.008u spacing) for zero Z-fighting.
    """
    root = Entity(parent=parent)
    blk = color.rgb32(18, 20, 26)
    wht = color.rgb32(250, 252, 255)

    # Black outer analog clock block bezel + top crown lug (z faces at +-0.040)
    Entity(parent=root, model="cube", position=(0.0, 0.0, 0.0), scale=(0.44, 0.44, 0.080), color=blk, shader=unlit_shader, unlit=True)
    Entity(parent=root, model="cube", position=(0.0, 0.246, 0.0), scale=(0.10, 0.052, 0.056), color=blk, shader=unlit_shader, unlit=True)
    # Crisp white clock dial proud of bezel on both sides (z faces at +-0.052, inset to 0.36x0.36)
    Entity(parent=root, model="cube", position=(0.0, 0.0, 0.0), scale=(0.36, 0.36, 0.104), color=wht, shader=unlit_shader, unlit=True)

    # Pixel-blocky numerals (12, 3, 6, 9) + 8 hour ticks proud at z = +-0.062 (inner face buried at +-0.038)
    num_bars: tuple[tuple[float, float, float, float], ...] = (
        # '12' at top
        (-0.022, 0.128, 0.011, 0.042),
        (0.014, 0.144, 0.026, 0.009),
        (0.022, 0.136, 0.009, 0.007),
        (0.014, 0.128, 0.026, 0.009),
        (0.006, 0.120, 0.009, 0.007),
        (0.014, 0.112, 0.026, 0.009),
        # '3' on right
        (0.128, 0.016, 0.024, 0.009),
        (0.130, 0.000, 0.020, 0.009),
        (0.128, -0.016, 0.024, 0.009),
        (0.136, 0.008, 0.009, 0.007),
        (0.136, -0.008, 0.009, 0.007),
        # '6' at bottom
        (0.000, -0.112, 0.024, 0.009),
        (0.000, -0.128, 0.024, 0.009),
        (0.000, -0.144, 0.024, 0.009),
        (-0.008, -0.120, 0.009, 0.007),
        (-0.008, -0.136, 0.009, 0.007),
        (0.008, -0.136, 0.009, 0.007),
        # '9' on left
        (-0.128, 0.016, 0.024, 0.009),
        (-0.128, 0.000, 0.024, 0.009),
        (-0.128, -0.016, 0.024, 0.009),
        (-0.136, 0.008, 0.009, 0.007),
        (-0.120, 0.008, 0.009, 0.007),
        (-0.120, -0.008, 0.009, 0.007),
    )
    tick_angles_deg = (30, 60, 120, 150, 210, 240, 300, 330)
    for sgn in (1.0, -1.0):
        for bx, by, bw, bh in num_bars:
            Entity(
                parent=root,
                model="cube",
                position=(bx * sgn, by, sgn * 0.050),
                scale=(bw, bh, 0.024),
                color=blk,
                shader=unlit_shader,
                unlit=True,
            )
        for ang_d in tick_angles_deg:
            ar = math.radians(ang_d)
            tx = math.sin(ar) * 0.134
            ty = math.cos(ar) * 0.134
            Entity(
                parent=root,
                model="cube",
                position=(tx * sgn, ty, sgn * 0.050),
                scale=(0.013, 0.013, 0.024),
                color=blk,
                shader=unlit_shader,
                unlit=True,
            )
        # Frozen short hour hand (~10 o'clock, outer face +-0.070)
        Entity(
            parent=root,
            model="cube",
            position=(-0.036 * sgn, 0.021, sgn * 0.056),
            scale=(0.088, 0.021, 0.028),
            rotation=(0.0, 0.0, -30.0 * sgn),
            color=blk,
            shader=unlit_shader,
            unlit=True,
        )
        # Frozen longer minute hand (~2 o'clock, outer face +-0.078)
        Entity(
            parent=root,
            model="cube",
            position=(0.050 * sgn, 0.029, sgn * 0.060),
            scale=(0.124, 0.014, 0.036),
            rotation=(0.0, 0.0, 30.0 * sgn),
            color=blk,
            shader=unlit_shader,
            unlit=True,
        )
        # Center arbor pin cap (outer face +-0.086)
        Entity(
            parent=root,
            model="cube",
            position=(0.0, 0.0, sgn * 0.064),
            scale=(0.028, 0.028, 0.044),
            color=blk,
            shader=unlit_shader,
            unlit=True,
        )
    return root


def _make_rising_ring_mesh(
    segments: int = 24,
    inner_r: float = 0.58,
    outer_r: float = 0.70,
    band_h: float = 0.065,
) -> Mesh:
    """Build a crisp hollow glowing circle (horizontal ring + thin vertical rim) visible from all camera angles."""
    verts: list[Vec3] = []
    half_h = band_h * 0.5
    for i in range(segments):
        a0 = (2.0 * math.pi * i) / segments
        a1 = (2.0 * math.pi * (i + 1)) / segments
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)

        # Horizontal annulus quad (2 triangles) — reads clearly from isometric & elevated 3rd-person
        i0 = Vec3(c0 * inner_r, 0.0, s0 * inner_r)
        o0 = Vec3(c0 * outer_r, 0.0, s0 * outer_r)
        i1 = Vec3(c1 * inner_r, 0.0, s1 * inner_r)
        o1 = Vec3(c1 * outer_r, 0.0, s1 * outer_r)
        verts.extend([i0, o0, o1, i0, o1, i1])

        # Thin vertical outer ribbon (2 triangles) — reads clearly from low/side-on 3rd-person
        ob0 = Vec3(c0 * outer_r, -half_h, s0 * outer_r)
        ot0 = Vec3(c0 * outer_r, half_h, s0 * outer_r)
        ob1 = Vec3(c1 * outer_r, -half_h, s1 * outer_r)
        ot1 = Vec3(c1 * outer_r, half_h, s1 * outer_r)
        verts.extend([ob0, ot0, ot1, ob0, ot1, ob1])

    return Mesh(vertices=verts, mode="triangle", static=True)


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
                model=_make_rising_ring_mesh(),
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
        arrow_parts_spec = (
            ((0.0, 0.24, 0.0), (0.09, 0.32, 0.09)),   # vertical shaft
            ((0.0, 0.05, 0.0), (0.30, 0.08, 0.09)),   # arrowhead wide shoulders
            ((0.0, -0.03, 0.0), (0.20, 0.08, 0.09)),  # arrowhead mid taper
            ((0.0, -0.11, 0.0), (0.10, 0.08, 0.09)),  # arrowhead sharp tip
        )
        for _ in range(4):
            a_root = Entity(parent=self.root, enabled=False)
            parts = [
                Entity(
                    parent=a_root,
                    model="cube",
                    position=pos,
                    scale=scl,
                    color=color.rgba32(244, 134, 34, 224),
                    shader=unlit_shader,
                    unlit=True,
                )
                for pos, scl in arrow_parts_spec
            ]
            self._arrows.append((a_root, parts))
        self._clock_root: Entity = build_frozen_analog_clock(self.root)
        self._clock_root.enabled = False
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
            use_clock = self._aura_kind == "overhead_clock"
            self._active_ring_count = max(1, min(len(self._rings), int(getattr(eff, "aura_ring_count", 1))))
            for bar in self._bars:
                bar.enabled = (not use_rings) and (not use_arrows) and (not use_clock)
            for idx_r, ring in enumerate(self._rings):
                ring.enabled = use_rings and (idx_r < self._active_ring_count)
            for a_root, _ in self._arrows:
                a_root.enabled = use_arrows
            self._clock_root.enabled = use_clock
            if (not use_rings) and (not use_arrows) and (not use_clock):
                c1 = color.rgba32(*eff.color_rgb, 216)
                c2 = color.rgba32(*eff.core_rgb, 234)
                for i, bar in enumerate(self._bars):
                    bar.color = c1 if i % 2 == 0 else c2
                    if self._aura_kind == "enrage":
                        bar.model = "sphere"
                        s = 0.21 if i % 2 == 0 else 0.15
                        bar.scale = (s, s, s)
                        bar.rotation = (0.0, 0.0, 0.0)
                    elif self._aura_kind == "regen":
                        bar.model = "cube"
                        # Alternating floating emerald squares & slender vertical motes
                        bar.scale = (0.16, 0.16, 0.06) if i % 2 == 0 else (0.07, 0.26, 0.07)
                        bar.rotation = (0.0, 0.0, 45.0 if i % 2 == 0 else 0.0)
                    elif self._aura_kind == "heal":
                        bar.model = "cube"
                        # Tall light shafts paired with tumbling healing squares
                        bar.scale = (0.08, 0.36, 0.08) if i % 2 == 0 else (0.15, 0.15, 0.15)
                        bar.rotation = (0.0, 0.0, 0.0)
                    else:  # bless: alternating vertical celestial bars & rotated diamond squares
                        bar.model = "cube"
                        bar.scale = (0.08, 0.34, 0.08) if i % 2 == 0 else (0.14, 0.14, 0.14)
                        bar.rotation = (0.0, 0.0, 0.0 if i % 2 == 0 else 45.0)

        kind = self._aura_kind
        if kind == "overhead_clock":
            # Suspended frozen white-and-black analog clock directly over the stopped player's head (no bob/spin!)
            self._clock_root.position = (px, py + 2.26, pz)
            self._clock_root.rotation = (0.0, 0.0, 0.0)
            return
        if kind == "rising_rings":
            # Staggered glowing circle(s) rising from the character's feet upward and dissipating at the top
            n_rings = self._active_ring_count
            r0, g0, b0 = eff.color_rgb
            r1, g1, b1 = eff.core_rgb
            for i in range(n_rings):
                ring = self._rings[i]
                # When cycling multiple buffs, align ring rise cleanly to this buff's cycle slot (0 -> 1)
                if cycling:
                    p = (slot_p + i / float(n_rings)) % 1.0
                else:
                    p = (time_s * 0.56 + i / float(n_rings)) % 1.0
                ry = py + 0.08 + p * 1.78
                rad_sc = 0.88 + 0.32 * p
                # Smooth fade-in near feet, bright mid-rise, smooth dissipation toward top
                if p < 0.14:
                    fade = p / 0.14
                elif p > 0.66:
                    fade = max(0.0, (1.0 - p) / 0.34)
                else:
                    fade = 1.0
                alpha = int(round(220 * fade))
                # Blend toward brighter core tint as the ring rises
                cr = int(r0 + (r1 - r0) * (0.45 * p))
                cg = int(g0 + (g1 - g0) * (0.45 * p))
                cb = int(b0 + (b1 - b0) * (0.45 * p))
                ring.position = (px, ry, pz)
                ring.scale = (rad_sc, 1.0 - 0.35 * p, rad_sc)
                ring.rotation_y = time_s * 48.0 + i * 60.0
                ring.color = color.rgba32(cr, cg, cb, alpha)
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

        rad = 0.80 if kind == "enrage" else 0.78
        spin = time_s * (3.1 if kind == "enrage" else (2.4 if kind == "heal" else 1.85))
        for i, bar in enumerate(self._bars):
            if cycling:
                bar.color = c1 if i % 2 == 0 else c2
            ang = spin + i * (2.0 * math.pi / len(self._bars))
            if kind == "enrage":
                by = 0.92 + math.sin(time_s * 4.8 + i * 1.15) * 0.48
                pulse = 1.0 + 0.16 * math.sin(time_s * 7.5 + i * 0.9)
                base_s = 0.21 if i % 2 == 0 else 0.15
                bar.scale = (base_s * pulse, base_s * pulse, base_s * pulse)
            elif kind == "regen":
                by = 0.34 + ((time_s * 0.72 + i * 0.28) % 1.32)
                bar.rotation_z = 45.0 + time_s * 55.0 if i % 2 == 0 else 0.0
            else:
                by = 0.36 + ((time_s * 0.85 + i * 0.31) % 1.25)
                if i % 2 == 1:
                    bar.rotation_x = 35.0 + time_s * 70.0
                    bar.rotation_z = 45.0 + time_s * 50.0
            bar.position = (
                px + math.cos(ang) * rad,
                py + by,
                pz + math.sin(ang) * rad,
            )
            bar.rotation_y = math.degrees(ang)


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
                color=color.rgba32(8, 12, 22, 150),
            ),
            130,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.20),
                scale=(0.68, 0.44),
                color=color.rgba32(24, 34, 58, 248),
            ),
            132,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0, -0.21),
                scale=(0.64, 0.40),
                color=color.rgba32(34, 48, 82, 248),
            ),
            134,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="BROTHER ALDRIC  —  TOWN CLERIC",
                origin=(0, 0),
                position=(0.0, 0.145, -0.25),
                scale=0.82,
                color=color.rgb32(226, 240, 255),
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
                scale=0.62,
                color=color.rgb32(198, 220, 248),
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
                color=color.rgba32(48, 106, 206, 246),
                on_click=self._handle_bless,
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Ask for a Blessing  (Apprentice's Bless · 10 min)",
                origin=(0, 0),
                position=(0.0, 0.008, -0.26),
                scale=0.66,
                color=color.rgb32(248, 252, 255),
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
                position=(0.0, -0.072, -0.24),
                scale=(0.52, 0.056),
                color=color.rgba32(68, 86, 126, 242),
                on_click=self._handle_talk,
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Speak with Brother Aldric",
                origin=(0, 0),
                position=(0.0, -0.072, -0.26),
                scale=0.64,
                color=color.rgb32(238, 244, 255),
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
                position=(0.0, -0.146, -0.24),
                scale=(0.24, 0.050),
                color=color.rgba32(128, 48, 46, 244),
                on_click=self.close,
            ),
            138,
        )
        _ui_layer(
            Text(
                parent=self.root,
                text="Close",
                origin=(0, 0),
                position=(0.0, -0.146, -0.26),
                scale=0.64,
                color=color.rgb32(252, 240, 228),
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
        return False
