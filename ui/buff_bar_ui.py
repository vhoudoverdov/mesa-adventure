"""Bottom-of-screen Active Spell Buff Bar HUD, Player 3D Aura Visual, and Town Cleric Blessing Dialog."""
from __future__ import annotations

import math

from ursina import Entity, Text, camera, color
from ursina.shaders import unlit_shader

from core.player_effects import ActiveSpellEffect, PlayerEffectManager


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
                "timer_bg": timer_bg,
                "timer_txt": timer_txt,
            })

    def update(self, effects: PlayerEffectManager, show_hud: bool = True) -> None:
        if not show_hud:
            self.root.enabled = False
            return
        active = effects.active_list()[: self._MAX_SLOTS]
        self.root.enabled = bool(active)
        if not active:
            return
        n = len(active)
        spacing = 0.072
        start_x = -0.5 * (n - 1) * spacing
        base_y = -0.415
        for i, slot in enumerate(self._slots):
            if i < n:
                eff: ActiveSpellEffect = active[i]
                slot["root"].enabled = True
                slot["root"].position = (start_x + i * spacing, base_y, 0.0)
                if eff.icon_style == "blue_cross":
                    slot["bg"].color = color.rgb32(248, 250, 255)
                    slot["cross_v"].color = color.rgb32(42, 108, 224)
                    slot["cross_h"].color = color.rgb32(42, 108, 224)
                    slot["border"].color = color.rgb32(46, 86, 168)
                elif eff.icon_style == "green_cross":
                    slot["bg"].color = color.rgb32(244, 255, 246)
                    slot["cross_v"].color = color.rgb32(48, 178, 86)
                    slot["cross_h"].color = color.rgb32(48, 178, 86)
                    slot["border"].color = color.rgb32(36, 124, 62)
                else:
                    slot["bg"].color = color.rgb32(255, 242, 238)
                    slot["cross_v"].color = color.rgb32(218, 62, 46)
                    slot["cross_h"].color = color.rgb32(218, 62, 46)
                    slot["border"].color = color.rgb32(142, 38, 32)
                slot["timer_txt"].text = eff.format_remaining()
            else:
                slot["root"].enabled = False


class PlayerSpellAuraVisual:
    """Lightweight 6-bar orbiting aura around the player when a persistent spell (e.g. Bless) is active."""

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
        self._last_spell_id: str = ""

    def update(self, effects: PlayerEffectManager, px: float, py: float, pz: float, time_s: float, visible: bool = True) -> None:
        active = effects.active_list()
        if not visible or not active:
            self.root.enabled = False
            return
        eff = active[0]
        self.root.enabled = True
        if self._last_spell_id != eff.spell_id:
            self._last_spell_id = eff.spell_id
            c1 = color.rgba32(*eff.color_rgb, 216)
            c2 = color.rgba32(*eff.core_rgb, 234)
            for i, bar in enumerate(self._bars):
                bar.color = c1 if i % 2 == 0 else c2

        rad = 0.78
        spin = time_s * 1.85
        for i, bar in enumerate(self._bars):
            ang = spin + i * (2.0 * math.pi / len(self._bars))
            by = 0.36 + ((time_s * 0.85 + i * 0.31) % 1.25)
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
