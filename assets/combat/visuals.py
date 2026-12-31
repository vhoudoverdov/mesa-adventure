"""Ursina 3D visuals for player weapons, slash FX, MagicProjectiles, damage popups, and CombatVisualManager."""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass

from ursina import Entity, Mesh, Text, Vec3, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.combat.controller import CombatController, CombatEvent
from assets.magic import ChanneledBeam, GroundHazard, MagicProjectile
from assets.monsters import Monster
from ui.theme import ThemedText
from ui.spell_fx_shapes import (
    build_arrow_glyph,
    build_fervor_cross,
    build_frozen_analog_clock,
    build_status_glyph,
    make_rising_ring_mesh,
    pose_status_glyph,
    pose_fervor_cross,
    pose_orbit_bar,
    pose_rising_ring,
    style_orbit_bar,
)
from ui.world_plate import make_plate, set_active_plate
from assets.monsters.visuals import (
    MONSTER_VISUAL_BUILDERS,
    SkeletonVisual,
    _set_enabled,
    _ui_layer,
    _world_to_ui,
    animate_staff_tip_fx,
    build_held_weapon_parts,
    is_dual_wield_weapon_id,
    is_staff_weapon_id,
)
from core.currency import CoinDrop
from core.ko_pose import rest_on_ground


_SPELL_PROJECTILE_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "dragon_fire": ((255, 236, 150), (255, 124, 30), (206, 52, 20)),
    "magic_bolt": ((255, 224, 255), (198, 66, 255), (148, 46, 232)),
    "apprentice_magic_bolt": ((255, 224, 255), (198, 66, 255), (148, 46, 232)),
    "adept_magic_bolt": ((236, 242, 255), (126, 102, 255), (84, 56, 228)),
    "apprentice_tidal_bolt": ((214, 250, 255), (42, 196, 238), (24, 134, 212)),
    "adept_bolt": ((255, 254, 214), (255, 226, 48), (255, 194, 28)),
    "apprentice_ember_bolt": ((255, 226, 150), (244, 96, 30), (180, 44, 16)),
    "adept_fireball": ((255, 240, 160), (248, 118, 24), (196, 48, 14)),
    "adept_void": ((186, 132, 255), (46, 18, 86), (18, 10, 32)),
    "adept_slow": ((208, 244, 255), (96, 186, 236), (54, 126, 196)),
    "apprentice_envenom": ((226, 255, 150), (86, 214, 64), (40, 136, 38)),
    "archmage_chain_lightning": ((248, 254, 255), (112, 226, 255), (244, 226, 98)),
    "archmage_nova": ((255, 246, 214), (244, 168, 86), (186, 94, 244)),
    "sapper_bomb": ((255, 224, 96), (246, 102, 28), (58, 56, 62)),
    "spore_bolt": ((255, 252, 212), (255, 216, 54), (232, 168, 28)),
    # Embalmed acid vials: (glass, fume aura, drip trail) per liquid colour
    "embalmed_vial_green": ((120, 255, 96), (70, 200, 60), (40, 130, 36)),
    "embalmed_vial_red": ((255, 86, 80), (214, 40, 44), (140, 22, 28)),
    "embalmed_vial_blue": ((110, 164, 255), (56, 108, 240), (30, 66, 170)),
    "embalmed_vial_yellow": ((255, 242, 96), (236, 206, 40), (170, 140, 20)),
    "embalmed_vial_violet": ((204, 120, 255), (150, 70, 226), (96, 40, 150)),
    "embalmed_vial_orange": ((255, 176, 70), (240, 120, 24), (170, 76, 14)),
    # Gravestepper poison-tipped throwing star: (steel blades, toxic green tips, dripping venom trail)
    "gravestepper_star": ((176, 186, 198), (110, 240, 80), (50, 150, 60)),
}


_ERRAND_TINT = (138, 226, 255)  # same cool shimmer as Vex's phase flash


def _apply_errand_fade(m_vis, vis: float, time_s: float) -> None:
    """Mercenary errand fade: ghost the rig out (or back in) like Vex's shadow-stealth, down to fully invisible.

    `vis` is 1.0 (fully visible) .. 0.0 (gone); driven by `Monster.errand_fade` (core/merc_errand.py).
    Recolors every rig/equipment part with a shimmering alpha; once `vis` returns to 1.0 the original
    colours are restored and the visual's own colour cache is invalidated so it repaints normally.
    """
    painted = getattr(m_vis, "_errand_painted", False)
    if vis >= 0.999:
        if painted:
            m_vis._errand_painted = False
            for ent, rgb in getattr(m_vis, "_parts", ()):
                ent.color = color.rgb32(*rgb)
            for ent, rgb, _unlit in getattr(m_vis, "_equip_parts", ()):
                ent.color = color.rgb32(*rgb)
            if hasattr(m_vis, "_last_visual_mode"):
                m_vis._last_visual_mode = None
            _set_enabled(m_vis.root, True)
            sh = getattr(m_vis, "shadow", None)
            base_a = getattr(m_vis, "_errand_shadow_alpha", None)
            if sh is not None and base_a is not None:
                sh.alpha = base_a
        return
    m_vis._errand_painted = True
    shimmer = 0.88 + 0.12 * math.sin(time_s * 9.0)
    alpha = int(255 * max(0.0, min(1.0, vis)) * shimmer)
    mix = 0.45 * (1.0 - vis)  # drift toward the cool phase tint as it dissolves
    for ent, rgb in getattr(m_vis, "_parts", ()):
        r, g, b = (int(rgb[i] + (_ERRAND_TINT[i] - rgb[i]) * mix) for i in range(3))
        ent.color = color.rgba32(r, g, b, alpha)
    for ent, rgb, _unlit in getattr(m_vis, "_equip_parts", ()):
        r, g, b = (int(rgb[i] + (_ERRAND_TINT[i] - rgb[i]) * mix) for i in range(3))
        ent.color = color.rgba32(r, g, b, alpha)
    sh = getattr(m_vis, "shadow", None)
    if sh is not None:
        if getattr(m_vis, "_errand_shadow_alpha", None) is None:
            m_vis._errand_shadow_alpha = float(sh.alpha)
        sh.alpha = m_vis._errand_shadow_alpha * vis
    _set_enabled(m_vis.root, vis > 0.02)
    for ui_attr in ("hp_bg", "hp_fill", "label_text"):
        ui_ent = getattr(m_vis, ui_attr, None)
        if ui_ent is not None:
            _set_enabled(ui_ent, False)


class _MagicProjectileVisual:
    """Glowing spinning 3D arcane projectile rendered for any `MagicProjectile` (extensible by `spell_id`)."""

    def __init__(self, proj: MagicProjectile, world_root: Entity) -> None:
        """Build the model for one projectile: a shape per spell (bolt, spear, orb, sky strike, ammunition) in its palette."""
        self.spell_id: str = proj.spell_id
        self.last_pos: tuple[float, float, float] = (proj.x, proj.y, proj.z)
        palette = _SPELL_PROJECTILE_PALETTES.get(proj.spell_id)
        if palette is None:
            from assets.magic import SPELL_CATALOG

            sp = SPELL_CATALOG.get(proj.spell_id)
            if sp is not None:
                c_rgb = tuple(getattr(sp, "core_rgb", (255, 224, 255)))
                a_rgb = tuple(getattr(sp, "color_rgb", (198, 66, 255)))
                t_rgb = tuple(max(12, int(c * 0.72)) for c in a_rgb)
                palette = (c_rgb, a_rgb, t_rgb)
            else:
                palette = ((255, 224, 255), (198, 66, 255), (148, 46, 232))
        core_rgb, aura_rgb, tail_rgb = palette
        self.root = Entity(parent=world_root, position=(proj.x, proj.y, proj.z))
        if proj.spell_id == "adept_bolt":
            # Single vertical yellow sky-strike plunging from above
            self.core = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.35, 0.0),
                scale=(0.14, 1.45, 0.14),
                rotation=(0, 45, 0),
                color=color.rgb32(*core_rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self.aura = Entity(
                parent=self.root,
                model="cube",
                position=(0.04, 1.35, -0.04),
                scale=(0.24, 1.35, 0.24),
                rotation=(0, 22, 8),
                color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 215),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail1 = Entity(
                parent=self.root,
                model="cube",
                position=(-0.05, 2.35, 0.04),
                scale=(0.18, 1.20, 0.18),
                rotation=(0, 35, -7),
                color=color.rgba32(tail_rgb[0], tail_rgb[1], tail_rgb[2], 180),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail2 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, -0.22, 0.0),
                scale=(0.32, 0.32, 0.32),
                rotation=(45, 45, 0),
                color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 220),
                shader=unlit_shader,
                unlit=True,
            )
        elif proj.spell_id == "archmage_entropic_decay":
            # Slow-moving pulsing nebulous orb of shadow/void magic with swirling wisps
            self.core = Entity(
                parent=self.root,
                model="cube",
                scale=(0.44, 0.44, 0.44),
                rotation=(35, 45, 25),
                color=color.rgb32(18, 10, 30),
                shader=unlit_shader,
                unlit=True,
            )
            self.aura = Entity(
                parent=self.root,
                model="cube",
                scale=(0.68, 0.68, 0.68),
                rotation=(20, 35, 50),
                color=color.rgba32(126, 46, 204, 175),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail1 = Entity(
                parent=self.root,
                model="cube",
                position=(0.24, 0.14, -0.18),
                scale=(0.30, 0.30, 0.30),
                rotation=(15, 40, 25),
                color=color.rgba32(186, 84, 248, 155),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail2 = Entity(
                parent=self.root,
                model="cube",
                position=(-0.24, -0.14, 0.18),
                scale=(0.26, 0.26, 0.26),
                rotation=(45, 20, 35),
                color=color.rgba32(42, 18, 68, 185),
                shader=unlit_shader,
                unlit=True,
            )
        elif proj.spell_id == "dragon_fire":
            # A tumbling gout of flame with a smoky-red trail
            def flame(z_off: float, size: float, rgba, spin: float) -> Entity:
                return Entity(
                    parent=self.root, model="cube", position=(0.0, 0.0, z_off), scale=(size, size, size),
                    rotation=(spin, spin, 0), color=color.rgba32(*rgba), shader=unlit_shader, unlit=True,
                )

            self.core = flame(0.0, 0.42, (*core_rgb, 255), 20.0)
            self.aura = flame(-0.18, 0.74, (*aura_rgb, 170), 45.0)
            self.tail1 = flame(-0.62, 0.60, (*tail_rgb, 130), 12.0)
            self.tail2 = flame(-1.05, 0.40, (*tail_rgb, 90), 60.0)
        elif proj.spell_id.startswith("ranged_"):
            # Physical ranged ammunition in flight (bolts, arrows, or pellets)
            if proj.spell_id == "ranged_pellets":
                self.core = Entity(
                    parent=self.root,
                    model="cube",
                    scale=(0.16, 0.14, 0.18),
                    color=color.rgb32(146, 150, 158),
                    shader=lit_with_shadows_shader,
                )
                self.aura = Entity(parent=self.root, enabled=False)
                self.tail1 = Entity(parent=self.root, enabled=False)
                self.tail2 = Entity(parent=self.root, enabled=False)
            else:
                shaft_len = 0.64 if proj.spell_id == "ranged_arrows" else 0.46
                self.core = Entity(
                    parent=self.root,
                    model="cube",
                    position=(0.0, 0.0, 0.0),
                    scale=(0.036, 0.036, shaft_len),
                    color=color.rgb32(166, 124, 74),
                    shader=lit_with_shadows_shader,
                )
                self.aura = Entity(
                    parent=self.root,
                    model="cube",
                    position=(0.0, 0.0, shaft_len * 0.5 + 0.055),
                    scale=(0.068, 0.052, 0.13),
                    color=color.rgb32(228, 238, 252),
                    shader=lit_with_shadows_shader,
                )
                self.tail1 = Entity(
                    parent=self.root,
                    model="cube",
                    position=(0.0, 0.0, -shaft_len * 0.5 + 0.06),
                    scale=(0.095, 0.018, 0.13),
                    color=color.rgb32(176, 52, 46),
                    shader=lit_with_shadows_shader,
                )
                self.tail2 = Entity(
                    parent=self.root,
                    model="cube",
                    position=(0.0, 0.0, -shaft_len * 0.5 + 0.06),
                    scale=(0.018, 0.095, 0.12),
                    color=color.rgb32(154, 44, 38),
                    shader=lit_with_shadows_shader,
                )
        elif proj.spell_id in ("apprentice_holy_bolt", "adept_holy_bolt"):
            # Holy Bolt: long, slender, non-spinning spear of light — straight to the mob, tip first (+Z forward)
            big = proj.spell_id == "adept_holy_bolt"
            shaft_len = 1.15 if big else 0.82
            thick = 0.085 if big else 0.060
            self.core = Entity(
                parent=self.root,
                model="cube",
                scale=(thick, thick, shaft_len),
                color=color.rgb32(*core_rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self.aura = Entity(
                parent=self.root,
                model="cube",
                scale=(thick * 2.3, thick * 2.3, shaft_len * 0.86),
                color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 120),
                shader=unlit_shader,
                unlit=True,
            )
            # Diamond spear-head at the front
            self.tail1 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.0, shaft_len * 0.5 + 0.08),
                scale=(thick * 2.0, thick * 2.0, 0.26 if big else 0.20),
                rotation=(0, 0, 45),
                color=color.rgb32(*core_rgb),
                shader=unlit_shader,
                unlit=True,
            )
            # Fading light streak behind the shaft
            self.tail2 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.0, -shaft_len * 0.5 - 0.32),
                scale=(thick * 0.8, thick * 0.8, 0.62),
                color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 105),
                shader=unlit_shader,
                unlit=True,
            )
        elif proj.spell_id == "sapper_bomb":
            # Tumbling dark-iron black-powder bomb with sputtering bright fuse spark!
            self.core = Entity(
                parent=self.root,
                model="cube",
                scale=(0.24, 0.24, 0.24),
                color=color.rgb32(34, 36, 42),
                shader=lit_with_shadows_shader,
            )
            self.aura = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.18, 0.0),
                scale=(0.14, 0.14, 0.14),
                rotation=(45, 45, 0),
                color=color.rgb32(255, 224, 82),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail1 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.24, -0.14),
                scale=(0.09, 0.09, 0.14),
                color=color.rgba32(255, 112, 32, 220),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail2 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.20, -0.28),
                scale=(0.07, 0.07, 0.10),
                color=color.rgba32(92, 86, 82, 165),
                shader=unlit_shader,
                unlit=True,
            )
        elif proj.spell_id == "gravestepper_star":
            # Flat spinning four-point throwing star (steel blade crossed by a venom-green blade) with a venom trail
            self.core = Entity(
                parent=self.root,
                model="cube",
                scale=(0.34, 0.03, 0.09),
                color=color.rgb32(*core_rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self.aura = Entity(
                parent=self.core,
                model="cube",
                rotation=(0, 90, 0),
                scale=(1.0, 1.25, 1.0),
                color=color.rgb32(*aura_rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail1 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.0, -0.32),
                scale=(0.08, 0.08, 0.40),
                color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 120),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail2 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.0, -0.70),
                scale=(0.05, 0.05, 0.34),
                color=color.rgba32(tail_rgb[0], tail_rgb[1], tail_rgb[2], 80),
                shader=unlit_shader,
                unlit=True,
            )
        elif proj.spell_id.startswith("embalmed_vial_"):
            # Tumbling glass vial of caustic liquid with a cork stopper and a dripping fume trail
            self.core = Entity(
                parent=self.root,
                model="cube",
                scale=(0.20, 0.30, 0.20),
                color=color.rgb32(*core_rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self.aura = Entity(
                parent=self.core,
                model="cube",
                position=(0.0, 0.66, 0.0),
                scale=(0.45, 0.28, 0.45),
                color=color.rgb32(150, 112, 70),
                shader=lit_with_shadows_shader,
            )
            self.tail1 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.0, -0.30),
                scale=(0.22, 0.22, 0.34),
                color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 150),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail2 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, -0.06, -0.66),
                scale=(0.14, 0.14, 0.30),
                color=color.rgba32(tail_rgb[0], tail_rgb[1], tail_rgb[2], 110),
                shader=unlit_shader,
                unlit=True,
            )
        else:
            self.core = Entity(
                parent=self.root,
                model="cube",
                scale=(0.20, 0.20, 0.20),
                rotation=(35, 45, 35),
                color=color.rgb32(*core_rgb),
                shader=unlit_shader,
                unlit=True,
            )
            self.aura = Entity(
                parent=self.root,
                model="cube",
                scale=(0.30, 0.30, 0.30),
                rotation=(15, 25, 40),
                color=color.rgba32(aura_rgb[0], aura_rgb[1], aura_rgb[2], 195),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail1 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.0, -0.26),
                scale=(0.14, 0.14, 0.24),
                color=color.rgba32(tail_rgb[0], tail_rgb[1], tail_rgb[2], 165),
                shader=unlit_shader,
                unlit=True,
            )
            self.tail2 = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.0, -0.48),
                scale=(0.09, 0.09, 0.20),
                color=color.rgba32(tail_rgb[0], tail_rgb[1], tail_rgb[2], 125),
                shader=unlit_shader,
                unlit=True,
            )

    def sync(self, proj: MagicProjectile, time_s: float) -> None:
        self.last_pos = (proj.x, proj.y, proj.z)
        self.root.position = (proj.x, proj.y, proj.z)
        if self.spell_id == "adept_bolt":
            self.root.rotation_y = time_s * 540.0
        elif self.spell_id == "archmage_entropic_decay":
            # Rhythmic nebulous void pulsing + counter-rotating shadow wisps
            pulse = 1.0 + 0.18 * math.sin(time_s * 4.8)
            self.core.scale = (0.44 * pulse, 0.44 * pulse, 0.44 * pulse)
            self.aura.scale = (0.68 * (1.0 + 0.22 * math.cos(time_s * 3.6)),) * 3
            self.core.rotation = (time_s * 75.0, time_s * 95.0, time_s * 60.0)
            self.aura.rotation = (-time_s * 55.0, time_s * 68.0, -time_s * 48.0)
            a1 = time_s * 2.4
            self.tail1.position = (math.cos(a1) * 0.36, math.sin(a1 * 1.3) * 0.22, math.sin(a1) * 0.36)
            self.tail2.position = (-math.cos(a1) * 0.34, -math.sin(a1 * 1.1) * 0.20, -math.sin(a1) * 0.34)
            self.tail1.rotation = (time_s * 120.0, time_s * 90.0, 0.0)
            self.tail2.rotation = (-time_s * 110.0, -time_s * 85.0, 0.0)
        elif self.spell_id in ("apprentice_holy_bolt", "adept_holy_bolt"):
            # Perfectly straight flight: aim down the velocity vector, no spin or wobble
            yaw = math.degrees(math.atan2(proj.vx, proj.vz))
            horiz = max(1e-4, math.hypot(proj.vx, proj.vz))
            self.root.rotation = (-math.degrees(math.atan2(proj.vy, horiz)), yaw, 0.0)
        elif self.spell_id.startswith("ranged_"):
            yaw = math.degrees(math.atan2(proj.vx, proj.vz))
            horiz = max(1e-4, math.hypot(proj.vx, proj.vz))
            pitch = -math.degrees(math.atan2(proj.vy, horiz))
            if self.spell_id == "ranged_pellets":
                self.root.rotation = (time_s * 360.0, yaw, time_s * 240.0)
            else:
                self.root.rotation = (pitch, yaw, 0.0)
        elif self.spell_id == "gravestepper_star":
            # Straight, fast flight along the velocity vector; only the star itself spins flat
            yaw = math.degrees(math.atan2(proj.vx, proj.vz))
            horiz = max(1e-4, math.hypot(proj.vx, proj.vz))
            self.root.rotation = (-math.degrees(math.atan2(proj.vy, horiz)), yaw, 0.0)
            self.core.rotation_y = time_s * 1100.0
        elif self.spell_id.startswith("embalmed_vial_"):
            # Trail follows the flight direction; only the glass tumbles end over end
            self.root.rotation_y = math.degrees(math.atan2(proj.vx, proj.vz))
            self.core.rotation = (time_s * 520.0, 0.0, time_s * 90.0)
        else:
            yaw = math.degrees(math.atan2(proj.vx, proj.vz))
            self.root.rotation_y = yaw
            self.core.rotation = (time_s * 380.0, time_s * 460.0, time_s * 290.0)
            self.aura.rotation = (-time_s * 260.0, time_s * 320.0, -time_s * 210.0)

    def destroy_all(self) -> None:
        destroy(self.root)


class _BoltFlashVisual:
    """Brief golden-yellow illumination flash enveloping the target when Adept's Bolt strikes."""

    def __init__(self, x: float, y: float, z: float, world_root: Entity) -> None:
        self.age: float = 0.0
        self.duration: float = 0.42
        self.root = Entity(parent=world_root, position=(x, y, z))
        self.shell = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.95, 0.0),
            scale=(1.05, 1.95, 1.05),
            color=color.rgba32(255, 238, 92, 165),
            shader=unlit_shader,
            unlit=True,
        )
        self.halo = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.08, 0.0),
            scale=(1.55, 0.06, 1.55),
            rotation=(0, 45, 0),
            color=color.rgba32(255, 224, 52, 195),
            shader=unlit_shader,
            unlit=True,
        )

    def update(self, dt: float) -> bool:
        self.age += dt
        if self.age >= self.duration:
            destroy(self.root)
            return False
        t = 1.0 - (self.age / self.duration)
        self.shell.color = color.rgba32(255, 238, 92, int(170 * t))
        self.halo.color = color.rgba32(255, 224, 52, int(200 * t))
        sc = 0.92 + 0.35 * (1.0 - t)
        self.shell.scale = (1.05 * sc, 1.95, 1.05 * sc)
        self.halo.scale = (1.55 * sc, 0.06, 1.55 * sc)
        return True


class _SmiteVisual:
    """Archwizard's Smite: a large white cross blazes over the target's head, then white light envelops its body."""

    DURATION: float = 1.55

    def __init__(self, x: float, y: float, z: float, world_root: Entity, *, ko: bool = True) -> None:
        self.age: float = 0.0
        self.ko = ko
        self.root = Entity(parent=world_root, position=(x, y, z))
        self.cross = Entity(parent=self.root, position=(0.0, 2.75, 0.0))
        # Vertical bar and (thinner-in-depth) cross-arm: staggered Z thickness so the two never Z-fight
        self.cross_v = Entity(
            parent=self.cross,
            model="cube",
            scale=(0.26, 1.50, 0.20),
            color=color.rgba32(255, 255, 255, 0),
            shader=unlit_shader,
            unlit=True,
        )
        self.cross_h = Entity(
            parent=self.cross,
            model="cube",
            position=(0.0, 0.26, 0.0),
            scale=(0.92, 0.24, 0.17),
            color=color.rgba32(255, 255, 255, 0),
            shader=unlit_shader,
            unlit=True,
        )
        self.shell = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.95, 0.0),
            scale=(1.10, 2.00, 1.10),
            color=color.rgba32(255, 255, 255, 0),
            shader=unlit_shader,
            unlit=True,
        )
        self.halo = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.08, 0.0),
            scale=(1.6, 0.06, 1.6),
            rotation=(0, 45, 0),
            color=color.rgba32(255, 250, 220, 0),
            shader=unlit_shader,
            unlit=True,
        )

    def update(self, dt: float) -> bool:
        self.age += dt
        t = self.age / self.DURATION
        if t >= 1.0:
            destroy(self.root)
            return False
        # Phase 1 (0-0.40): cross fades in and grows; phase 2 (0.30-1.0): cross fades while body glows
        cross_in = min(1.0, t / 0.22)
        cross_out = 1.0 if t < 0.45 else max(0.0, 1.0 - (t - 0.45) / 0.35)
        ca = int(235 * cross_in * cross_out)
        sc = 0.75 + 0.25 * cross_in
        self.cross.scale = (sc, sc, sc)
        self.cross.rotation_y = self.age * 70.0
        self.cross.y = 2.75 + 0.06 * math.sin(self.age * 6.0)
        self.cross_v.color = color.rgba32(255, 255, 255, ca)
        self.cross_h.color = color.rgba32(255, 255, 255, ca)
        glow = 0.0 if t < 0.30 else (min(1.0, (t - 0.30) / 0.18) if t < 0.55 else max(0.0, 1.0 - (t - 0.55) / 0.45))
        wsc = 0.94 + 0.26 * glow
        self.shell.scale = (1.10 * wsc, 2.00, 1.10 * wsc)
        self.shell.color = color.rgba32(255, 255, 255, int(190 * glow))
        self.halo.scale = (1.6 * wsc, 0.06, 1.6 * wsc)
        self.halo.color = color.rgba32(255, 250, 220, int(215 * glow))
        return True


class _EntropicDissipationVisual:
    """Nebulous shadow-void dissipation when Archmage's Entropic Decay dissolves on player hit,
    obstacle collision, or duration expiry (inspired by Tesseract/Echo collapse)."""

    DURATION: float = 0.55

    def __init__(self, x: float, y: float, z: float, world_root: Entity) -> None:
        self.age: float = 0.0
        self.root = Entity(parent=world_root, position=(x, y, z))
        self.core = Entity(
            parent=self.root,
            model="cube",
            scale=0.52,
            rotation=(35, 45, 20),
            color=color.rgba32(18, 10, 30, 235),
            shader=unlit_shader,
            unlit=True,
        )
        self.shroud = Entity(
            parent=self.root,
            model="cube",
            scale=0.76,
            rotation=(20, 35, 45),
            color=color.rgba32(138, 52, 218, 195),
            shader=unlit_shader,
            unlit=True,
        )
        self.wisps: list[tuple[Entity, float, float, float]] = []
        for i in range(8):
            ang = i * (math.tau / 8.0)
            vy = 0.45 if i % 2 == 0 else -0.30
            wcol = (182, 86, 255) if i % 2 == 0 else (34, 16, 56)
            w = Entity(
                parent=self.root,
                model="cube",
                scale=0.18,
                color=color.rgba32(wcol[0], wcol[1], wcol[2], 210),
                shader=unlit_shader,
                unlit=True,
            )
            self.wisps.append((w, math.cos(ang) * 1.45, vy, math.sin(ang) * 1.45))

    def update(self, dt: float) -> bool:
        self.age += dt
        t = self.age / self.DURATION
        if t >= 1.0:
            destroy(self.root)
            return False
        fade = max(0.0, 1.0 - t)
        # Core collapses inward (Tesseract-style) while nebulous shroud & wisps dissolve outward
        core_sc = max(0.04, 0.52 * (1.0 - t) ** 1.4)
        self.core.scale = (core_sc, core_sc, core_sc)
        self.core.rotation_y += 240.0 * dt
        self.core.color = color.rgba32(18, 10, 30, int(235 * fade))

        sh_sc = 0.76 + 1.15 * t
        self.shroud.scale = (sh_sc, sh_sc, sh_sc)
        self.shroud.rotation_y -= 150.0 * dt
        self.shroud.color = color.rgba32(138, 52, 218, int(190 * fade * fade))

        for w, vx, vy, vz in self.wisps:
            w.position = (vx * t, vy * t, vz * t)
            wsc = max(0.02, 0.18 * fade)
            w.scale = (wsc, wsc, wsc)
            w.rotation_y += 180.0 * dt
        return True


class _UnwindCoilVisual:
    """Blue upward-tapering animated spiral ('magical coil') starting at player's base and rising to the top."""

    DURATION: float = 2.35
    N_STEPS: int = 28
    follows_player: bool = True

    def __init__(self, x: float, y: float, z: float, world_root: Entity) -> None:
        self.age: float = 0.0
        self.root = Entity(parent=world_root, position=(x, y, z))
        self.segments: list[tuple[Entity, Entity]] = []
        for _ in range(self.N_STEPS):
            outer = Entity(
                parent=self.root,
                model="cube",
                color=color.rgba32(54, 152, 252, 224),
                shader=unlit_shader,
                unlit=True,
            )
            core = Entity(
                parent=self.root,
                model="cube",
                color=color.rgba32(182, 236, 255, 246),
                shader=unlit_shader,
                unlit=True,
            )
            self.segments.append((outer, core))
        self._sync_coil(0.0)

    def _sync_coil(self, t_norm: float) -> None:
        # Rise envelope: draws upward from base over first 70% of lifetime, then gently tapers & fades out
        draw_head = min(1.0, t_norm / 0.58)
        tail_fade = 1.0 if t_norm < 0.72 else max(0.0, 1.0 - (t_norm - 0.72) / 0.28)
        spin = self.age * 2.2
        turns = 3.0 * math.tau
        for idx, (outer, core) in enumerate(self.segments):
            s0 = ((idx / self.N_STEPS) + self.age * 0.26) % 1.0
            if s0 > draw_head:
                _set_enabled(outer, False)
                _set_enabled(core, False)
                continue
            _set_enabled(outer, True)
            _set_enabled(core, True)
            s1 = min(1.02, s0 + 1.0 / self.N_STEPS)
            r0 = 0.86 * (1.0 - 0.81 * s0)
            r1 = 0.86 * (1.0 - 0.81 * min(1.0, s1))
            y0 = 0.08 + s0 * 1.88
            y1 = 0.08 + s1 * 1.88
            a0 = s0 * turns - spin
            a1 = s1 * turns - spin
            x0, z0 = math.cos(a0) * r0, math.sin(a0) * r0
            x1, z1 = math.cos(a1) * r1, math.sin(a1) * r1
            mx, my, mz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
            seg_len = max(0.05, math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2))
            th = 0.078 * (1.0 - 0.44 * s0)
            end_env = (s0 / 0.10) if s0 < 0.10 else ((1.0 - s0) / 0.14 if s0 > 0.86 else 1.0)
            alpha_f = max(0.0, min(1.0, end_env * tail_fade))
            outer.position = Vec3(mx, my, mz)
            outer.look_at(self.root.world_position + Vec3(x1, y1, z1))
            outer.scale = (th, th * 0.78, seg_len * 1.18)
            outer.color = color.rgba32(54, 152, 252, int(224 * alpha_f))
            core.position = Vec3(mx, my, mz)
            core.rotation = outer.rotation
            core.scale = (th * 0.44, th * 0.38, seg_len * 1.14)
            core.color = color.rgba32(182, 236, 255, int(248 * alpha_f))

    def update(self, dt: float) -> bool:
        self.age += dt
        t = self.age / self.DURATION
        if t >= 1.0:
            destroy(self.root)
            return False
        self._sync_coil(t)
        return True


class _PortalSwirlVisual:
    """Intense blue upward swirl for Wizard's Portal: a taller, wider, triple-strand cousin of the Unwind coil."""

    DURATION: float = 1.6
    N_STEPS: int = 34
    STRANDS: int = 3
    follows_player: bool = True

    def __init__(self, x: float, y: float, z: float, world_root: Entity) -> None:
        self.age: float = 0.0
        self.root = Entity(parent=world_root, position=(x, y, z))
        self.segments: list[tuple[Entity, Entity]] = []
        for _ in range(self.N_STEPS * self.STRANDS):
            outer = Entity(
                parent=self.root, model="cube", color=color.rgba32(40, 132, 255, 230), shader=unlit_shader, unlit=True
            )
            core = Entity(
                parent=self.root, model="cube", color=color.rgba32(190, 240, 255, 250), shader=unlit_shader, unlit=True
            )
            self.segments.append((outer, core))
        self._sync_swirl(0.0)

    def _sync_swirl(self, t_norm: float) -> None:
        draw_head = min(1.0, t_norm / 0.50)
        tail_fade = 1.0 if t_norm < 0.70 else max(0.0, 1.0 - (t_norm - 0.70) / 0.30)
        spin = self.age * 4.4
        turns = 3.5 * math.tau
        n = self.N_STEPS
        for idx, (outer, core) in enumerate(self.segments):
            strand, step = divmod(idx, n)
            s0 = ((step / n) + self.age * 0.45) % 1.0
            if s0 > draw_head:
                _set_enabled(outer, False)
                _set_enabled(core, False)
                continue
            _set_enabled(outer, True)
            _set_enabled(core, True)
            s1 = min(1.02, s0 + 1.0 / n)
            phase = strand * (math.tau / self.STRANDS)
            # Wide at the feet, tightening into a spire above the head.
            r0 = 1.15 * (1.0 - 0.78 * s0)
            r1 = 1.15 * (1.0 - 0.78 * min(1.0, s1))
            y0 = 0.05 + s0 * 2.7
            y1 = 0.05 + s1 * 2.7
            a0 = s0 * turns - spin + phase
            a1 = s1 * turns - spin + phase
            x0, z0 = math.cos(a0) * r0, math.sin(a0) * r0
            x1, z1 = math.cos(a1) * r1, math.sin(a1) * r1
            mx, my, mz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
            seg_len = max(0.05, math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2))
            th = 0.115 * (1.0 - 0.45 * s0)
            end_env = (s0 / 0.08) if s0 < 0.08 else ((1.0 - s0) / 0.12 if s0 > 0.88 else 1.0)
            alpha_f = max(0.0, min(1.0, end_env * tail_fade))
            outer.position = Vec3(mx, my, mz)
            outer.look_at(self.root.world_position + Vec3(x1, y1, z1))
            outer.scale = (th, th * 0.78, seg_len * 1.18)
            outer.color = color.rgba32(40, 132, 255, int(230 * alpha_f))
            core.position = Vec3(mx, my, mz)
            core.rotation = outer.rotation
            core.scale = (th * 0.46, th * 0.40, seg_len * 1.14)
            core.color = color.rgba32(190, 240, 255, int(252 * alpha_f))

    def update(self, dt: float) -> bool:
        self.age += dt
        t = self.age / self.DURATION
        if t >= 1.0:
            destroy(self.root)
            return False
        self._sync_swirl(t)
        return True


class _BombExplosionVisual:
    """Short punchy fiery explosion + smoke puff + flying embers where a Sapper bomb detonates."""

    DURATION: float = 0.48

    def __init__(self, x: float, y: float, z: float, world_root: Entity) -> None:
        self.age: float = 0.0
        self.root = Entity(parent=world_root, position=(x, y, z))
        self.core = Entity(
            parent=self.root,
            model="cube",
            scale=0.45,
            rotation=(35, 45, 25),
            color=color.rgba32(255, 244, 152, 245),
            shader=unlit_shader,
            unlit=True,
        )
        self.fire_ring = Entity(
            parent=self.root,
            model="cube",
            scale=(0.85, 0.42, 0.85),
            rotation=(0, 22, 0),
            color=color.rgba32(255, 112, 28, 225),
            shader=unlit_shader,
            unlit=True,
        )
        self.smoke = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.28, 0.0),
            scale=0.70,
            rotation=(18, 45, 12),
            color=color.rgba32(64, 58, 56, 175),
            shader=unlit_shader,
            unlit=True,
        )
        self.embers: list[tuple[Entity, float, float, float]] = []
        for i in range(6):
            ang = i * (2.0 * math.pi / 6.0) + 0.35
            e = Entity(
                parent=self.root,
                model="cube",
                scale=0.14,
                color=color.rgb32(255, 198, 58) if i % 2 == 0 else color.rgb32(255, 96, 26),
                shader=unlit_shader,
                unlit=True,
            )
            self.embers.append((e, math.cos(ang) * 2.1, 1.3 + (i % 3) * 0.45, math.sin(ang) * 2.1))

    def update(self, dt: float) -> bool:
        self.age += dt
        t = self.age / self.DURATION
        if t >= 1.0:
            destroy(self.root)
            return False
        fade = max(0.0, 1.0 - t)
        core_sc = 0.45 + 1.55 * (1.0 - (1.0 - t) ** 2)
        self.core.scale = (core_sc, core_sc * 0.9, core_sc)
        self.core.rotation_y += 220.0 * dt
        self.core.color = color.rgba32(255, 244, 152, int(245 * fade * fade))

        ring_sc = 0.75 + 2.45 * t
        self.fire_ring.scale = (ring_sc, max(0.12, 0.55 * fade), ring_sc)
        self.fire_ring.rotation_y -= 160.0 * dt
        self.fire_ring.color = color.rgba32(255, 106, 24, int(225 * fade))

        sm_sc = 0.65 + 1.95 * t
        self.smoke.y = 0.25 + 1.15 * t
        self.smoke.scale = (sm_sc, sm_sc * 0.85, sm_sc)
        self.smoke.color = color.rgba32(58, 54, 52, int(170 * fade))

        for e, vx, vy, vz in self.embers:
            e.position = (vx * t, max(0.0, vy * t - 2.4 * t * t), vz * t)
            esc = max(0.02, 0.14 * fade)
            e.scale = (esc, esc, esc)
        return True


class _CosmicNovaVisual:
    """Expanding radial indigo/magenta starlight shockwave with crackling plasma-lightning spokes (Archmage's Nova)."""

    _SPOKES = 6
    _SEGS = 4

    def __init__(self, x: float, y: float, z: float, world_root: Entity, max_radius: float = 3.8) -> None:
        self.age = 0.0
        self.duration = 0.72
        self.max_radius = max_radius
        self.root = Entity(parent=world_root, position=(x, y + 0.14, z))

        self.ring_outer = Entity(
            parent=self.root,
            model=make_rising_ring_mesh(),
            scale=(0.5, 1.5, 0.5),
            color=color.rgba32(176, 86, 255, 224),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
        )
        self.ring_inner = Entity(
            parent=self.root,
            model=make_rising_ring_mesh(),
            position=(0.0, 0.10, 0.0),
            scale=(0.35, 1.15, 0.35),
            color=color.rgba32(255, 168, 244, 232),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
        )

        # 6 radial crackling plasma arcs bursting outward along the shockwave
        self._spokes: list[list[tuple[Entity, Entity]]] = []
        self._sparks: list[Entity] = []
        for _ in range(self._SPOKES):
            segs: list[tuple[Entity, Entity]] = []
            for _ in range(self._SEGS):
                outer = Entity(
                    parent=self.root,
                    model="cube",
                    scale=(0.095, 0.095, 0.35),
                    color=color.rgba32(188, 92, 255, 236),
                    shader=unlit_shader,
                    unlit=True,
                )
                core = Entity(
                    parent=self.root,
                    model="cube",
                    scale=(0.042, 0.042, 0.35),
                    color=color.rgba32(255, 228, 255, 248),
                    shader=unlit_shader,
                    unlit=True,
                )
                segs.append((outer, core))
            self._spokes.append(segs)
            self._sparks.append(
                Entity(
                    parent=self.root,
                    model="cube",
                    scale=(0.20, 0.20, 0.20),
                    color=color.rgba32(255, 206, 255, 238),
                    shader=unlit_shader,
                    unlit=True,
                )
            )

    def update(self, dt: float) -> bool:
        """Grow and fade the nova. Returns False once it has expired and been destroyed."""
        self.age += dt
        if self.age >= self.duration:
            destroy(self.root)
            return False
        t = self.age
        p = t / self.duration
        rad = 0.45 + self.max_radius * p
        fade = max(0.0, 1.0 - p)
        alpha_o = int(232 * fade)
        alpha_c = int(248 * fade)

        self.ring_outer.scale = (rad, 1.35 * fade + 0.25, rad)
        self.ring_outer.color = color.rgba32(176, 86, 255, int(218 * fade))
        self.ring_inner.scale = (rad * 0.78, 1.05 * fade + 0.20, rad * 0.78)
        self.ring_inner.color = color.rgba32(255, 168, 244, int(228 * fade))

        pulse = 0.86 + 0.28 * math.sin(t * 58.0)
        amp = 0.14 + rad * 0.055
        for s_idx, segs in enumerate(self._spokes):
            base_ang = s_idx * (math.tau / self._SPOKES) + t * 0.85
            fx, fz = math.cos(base_ang), math.sin(base_ang)
            rx, rz = -fz, fx
            pts: list[tuple[float, float, float]] = []
            for i in range(self._SEGS + 1):
                frac = i / float(self._SEGS)
                r_cur = 0.22 + (rad - 0.22) * frac
                bx = fx * r_cur
                by = 0.22 + 0.12 * math.sin(frac * math.pi)
                bz = fz * r_cur
                if 0 < i < self._SEGS:
                    env = math.sin(frac * math.pi)
                    lat = env * amp * (
                        0.68 * math.sin(t * 48.0 + s_idx * 1.9 + i * 2.4)
                        + 0.32 * math.cos(t * 76.0 - s_idx * 2.7 - i * 3.1)
                    )
                    vrt = env * amp * (
                        0.64 * math.cos(t * 42.0 + s_idx * 2.2 + i * 2.8)
                        + 0.36 * math.sin(t * 64.0 + i * 1.7)
                    )
                    bx += rx * lat
                    by += vrt
                    bz += rz * lat
                pts.append((bx, by, bz))

            for i, (outer, core) in enumerate(segs):
                p0, p1 = pts[i], pts[i + 1]
                mx, my, mz = (p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5, (p0[2] + p1[2]) * 0.5
                sdx, sdy, sdz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
                seg_len = max(0.05, math.sqrt(sdx * sdx + sdy * sdy + sdz * sdz))
                yaw = math.degrees(math.atan2(sdx, sdz))
                pitch = -math.degrees(math.atan2(sdy, max(1e-5, math.hypot(sdx, sdz))))
                outer.position = (mx, my, mz)
                outer.rotation = (pitch, yaw, 0.0)
                outer.scale = (0.095 * pulse, 0.095 * pulse, seg_len * 1.18)
                outer.color = color.rgba32(188, 92, 255, alpha_o)
                core.position = (mx, my, mz)
                core.rotation = (pitch, yaw, 0.0)
                core.scale = (0.042 * pulse, 0.042 * pulse, seg_len * 1.14)
                core.color = color.rgba32(255, 228, 255, alpha_c)

            tip = pts[-1]
            sp = self._sparks[s_idx]
            sp_sc = (0.18 + 0.08 * math.sin(t * 52.0 + s_idx)) * (0.5 + 0.5 * fade)
            sp.position = tip
            sp.rotation = (t * 280.0, t * 340.0, s_idx * 35.0)
            sp.scale = (sp_sc, sp_sc, sp_sc)
            sp.color = color.rgba32(255, 206, 255, alpha_c)
        return True


class _VoidHazardVisual:
    """Nebulous pitch-black gaping maw / black-hole void expanse on the ground (Adept's Void)."""

    def __init__(self, hazard: GroundHazard, world_root: Entity) -> None:
        """Build the void pool: a jagged black disc, an inner funnel rim, shadow wisps and inward-spiralling motes."""
        self.root = Entity(parent=world_root, position=(hazard.x, hazard.y + 0.02, hazard.z))
        r = max(0.8, float(hazard.radius))
        self.radius = r

        # 3 overlapped pitch-black unlit flat slabs forming a jagged 12-point light-eating void hole
        self._core_slabs: list[Entity] = []
        for idx, (ang, sc_mult, y_off) in enumerate(((0.0, 1.38, 0.004), (30.0, 1.32, 0.008), (60.0, 1.24, 0.012))):
            self._core_slabs.append(
                Entity(
                    parent=self.root,
                    model="cube",
                    position=(0.0, y_off, 0.0),
                    scale=(r * sc_mult, 0.016, r * sc_mult),
                    rotation=(0.0, ang, 0.0),
                    color=color.rgba32(3, 2, 6, 250),
                    shader=unlit_shader,
                    unlit=True,
                )
            )

        # Inner counter-rotating abyssal funnel rim for sunken black-hole depth
        self._inner_ring = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, 0.018, 0.0),
            scale=(r * 0.92, 0.012, r * 0.92),
            rotation=(0.0, 18.0, 0.0),
            color=color.rgba32(10, 5, 18, 242),
            shader=unlit_shader,
            unlit=True,
        )

        # 10 ragged nebulous shadow wisps breathing around the jagged perimeter
        self._wisps: list[tuple[Entity, float, float, float]] = []
        for i in range(10):
            ang = i * (math.tau / 10.0)
            dist = r * (0.76 + (i % 3) * 0.14)
            w_sc = r * (0.34 if i % 2 == 0 else 0.25)
            col = color.rgba32(16, 8, 28, 196) if i % 2 == 0 else color.rgba32(44, 16, 78, 168)
            ent = Entity(
                parent=self.root,
                model="cube",
                position=(math.cos(ang) * dist, 0.028 + (i % 2) * 0.012, math.sin(ang) * dist),
                scale=(w_sc, 0.028, w_sc * 0.78),
                rotation=(0.0, math.degrees(ang) + 25.0, 0.0),
                color=col,
                shader=unlit_shader,
                unlit=True,
            )
            self._wisps.append((ent, ang, dist, w_sc))

        # 6 eerie violet accretion motes spiraling inward and sinking into the gaping center
        self._motes: list[tuple[Entity, float]] = []
        for i in range(6):
            phase = i / 6.0
            m_col = color.rgba32(142, 76, 224, 210) if i % 2 == 0 else color.rgba32(82, 34, 146, 190)
            ent = Entity(
                parent=self.root,
                model="cube",
                position=(0.0, 0.12, 0.0),
                scale=(0.14, 0.14, 0.14),
                color=m_col,
                shader=unlit_shader,
                unlit=True,
            )
            self._motes.append((ent, phase))

    def sync(self, hazard: GroundHazard, time_s: float) -> None:
        self.root.position = (hazard.x, hazard.y + 0.02, hazard.z)
        # Smooth spawn-in and collapse-out envelope
        if hazard.age < 0.35:
            env = 0.15 + 0.85 * (hazard.age / 0.35)
        elif hazard.age > (hazard.max_age - 0.65):
            rem = max(0.0, hazard.max_age - hazard.age)
            env = max(0.05, rem / 0.65)
        else:
            env = 1.0 + 0.04 * math.sin(time_s * 2.8)
        self.root.scale = (env, 1.0, env)

        # Slowly swirl the pitch-black chasm layers in opposing directions
        for idx, slab in enumerate(self._core_slabs):
            spd = 14.0 if idx % 2 == 0 else -11.0
            slab.rotation_y = idx * 30.0 + time_s * spd
        self._inner_ring.rotation_y = -time_s * 24.0

        # Nebulous outer tendrils breathe in and out organically
        for idx, (wisp, base_ang, base_dist, base_sc) in enumerate(self._wisps):
            ang = base_ang + time_s * (0.28 if idx % 2 == 0 else -0.22)
            pulse = 1.0 + 0.14 * math.sin(time_s * 2.3 + idx * 1.1)
            d = base_dist * (0.94 + 0.09 * math.sin(time_s * 1.8 + idx * 0.9))
            wisp.position = (math.cos(ang) * d, 0.028 + 0.018 * math.sin(time_s * 2.6 + idx), math.sin(ang) * d)
            wisp.rotation_y = math.degrees(ang) + time_s * 18.0
            wisp.scale = (base_sc * pulse, 0.032, base_sc * 0.78 * pulse)

        # Accretion motes spiral inward toward the black center and sink into the void
        for idx, (mote, phase) in enumerate(self._motes):
            p = (time_s * 0.42 + phase) % 1.0
            ang = phase * math.tau + time_s * 1.45 + p * 2.6
            rad = self.radius * (1.02 - 0.94 * p)
            my = 0.24 * (1.0 - p) + 0.02
            ms = 0.15 * (1.0 - 0.55 * p)
            mote.position = (math.cos(ang) * rad, my, math.sin(ang) * rad)
            mote.scale = (ms, ms, ms)
            mote.rotation = (time_s * 90.0, time_s * 130.0, idx * 35.0)

    def destroy_all(self) -> None:
        destroy(self.root)


class _MistHazardVisual:
    """Archmage's Venom Mist: a rolling emerald miasma bank with rising toxic bubbles."""

    def __init__(self, hazard: GroundHazard, world_root: Entity) -> None:
        self.root = Entity(parent=world_root, position=(hazard.x, hazard.y + 0.02, hazard.z))
        r = max(0.8, float(hazard.radius))
        self.radius = r
        cr, cg, cb = hazard.color_rgb
        kr, kg, kb = hazard.core_rgb
        self._floor = Entity(
            parent=self.root, model="cube", position=(0.0, 0.01, 0.0), scale=(r * 2.0, 0.014, r * 2.0),
            color=color.rgba32(cr, cg, cb, 120), shader=unlit_shader, unlit=True,
        )
        self._puffs: list[tuple[Entity, float, float, float]] = []
        for i in range(14):
            ang = i * (math.tau / 14.0) + (i % 3) * 0.2
            dist = r * (0.25 + 0.6 * ((i * 37) % 10) / 10.0)
            sc = r * (0.42 + 0.14 * (i % 3))
            col = color.rgba32(cr, cg, cb, 118) if i % 2 == 0 else color.rgba32(kr, kg, kb, 92)
            ent = Entity(
                parent=self.root, model="cube", position=(math.cos(ang) * dist, 0.30, math.sin(ang) * dist),
                scale=(sc, sc * 0.55, sc), rotation=(0.0, ang * 57.0, 0.0), color=col, shader=unlit_shader, unlit=True,
            )
            self._puffs.append((ent, ang, dist, sc))
        self._bubbles: list[tuple[Entity, float]] = []
        for i in range(9):
            ent = Entity(
                parent=self.root, model="cube", scale=(0.14, 0.14, 0.14),
                color=color.rgba32(kr, kg, kb, 220), shader=unlit_shader, unlit=True,
            )
            self._bubbles.append((ent, i / 9.0))

    def sync(self, hazard: GroundHazard, time_s: float) -> None:
        self.root.position = (hazard.x, hazard.y + 0.02, hazard.z)
        if hazard.age < 0.6:
            env = 0.2 + 0.8 * (hazard.age / 0.6)
        elif hazard.age > hazard.max_age - 1.2:
            env = max(0.05, (hazard.max_age - hazard.age) / 1.2)
        else:
            env = 1.0
        self.root.scale = (env, 1.0, env)
        for i, (ent, ang0, dist0, sc) in enumerate(self._puffs):
            ang = ang0 + time_s * (0.32 if i % 2 == 0 else -0.26)
            d = dist0 * (0.9 + 0.12 * math.sin(time_s * 1.4 + i))
            ent.position = (math.cos(ang) * d, 0.26 + 0.20 * (0.5 + 0.5 * math.sin(time_s * 1.7 + i * 0.8)), math.sin(ang) * d)
            pulse = 1.0 + 0.12 * math.sin(time_s * 2.1 + i * 1.3)
            ent.scale = (sc * pulse, sc * 0.55 * pulse, sc * pulse)
            ent.rotation_y = math.degrees(ang) + time_s * 14.0
        for i, (ent, phase) in enumerate(self._bubbles):
            p = (time_s * 0.40 + phase) % 1.0
            ang = phase * math.tau * 3.0 + time_s * 0.9
            rad = self.radius * (0.2 + 0.62 * ((i * 53) % 10) / 10.0)
            sc = 0.16 * (1.0 - 0.5 * p)
            ent.position = (math.cos(ang) * rad, 0.15 + p * 1.5, math.sin(ang) * rad)
            ent.scale = (sc, sc, sc)
            ent.rotation = (time_s * 80.0, time_s * 110.0, 0.0)

    def destroy_all(self) -> None:
        destroy(self.root)


class _FlameHazardVisual:
    """Hostile ground (field) or a standing wall in the casting spell's colours: flame, ice, spikes, shadow, arcane."""

    def __init__(self, hazard: GroundHazard, world_root: Entity) -> None:
        self.wall = hazard.half_length > 0.0
        self.root = Entity(parent=world_root, position=(hazard.x, hazard.y + 0.02, hazard.z), rotation=(0.0, hazard.yaw_deg, 0.0))
        half_x = hazard.half_width if self.wall else hazard.radius * 0.72
        half_z = hazard.half_length if self.wall else hazard.radius * 0.72
        outer, inner = hazard.color_rgb, hazard.core_rgb
        tongues = (outer, tuple((a + b) // 2 for a, b in zip(outer, inner)), inner)
        floor = tuple(c // 3 for c in outer)
        # Scorched floor: one strip for a wall, three turned slabs that read as a disc for a field
        for idx, ang in enumerate((0.0,) if self.wall else (0.0, 22.5, 45.0, 67.5)):
            Entity(
                parent=self.root, model="cube", position=(0.0, 0.006 + idx * 0.003, 0.0), rotation=(0.0, ang, 0.0),
                scale=(half_x * 2.0, 0.012, half_z * 2.0), color=color.rgb32(*floor), shader=unlit_shader, unlit=True,
            )
        self._flames: list[tuple[Entity, float, float, float, float]] = []
        count = 42 if self.wall else 48
        for i in range(count):
            if self.wall:
                fx = half_x * 0.55 * math.sin(i * 2.4)
                fz = -half_z + (i + 0.5) * (2.0 * half_z / count)
                height, width = 1.15 + 0.55 * ((i * 37) % 10) / 10.0, 0.30
            else:
                ang = i * 2.399963
                rad = hazard.radius * 0.94 * math.sqrt((i + 0.5) / count)
                fx, fz = math.cos(ang) * rad, math.sin(ang) * rad
                height, width = 0.55 + 0.50 * ((i * 37) % 10) / 10.0, 0.28
            rgb = tongues[i % 3]
            ent = Entity(
                parent=self.root, model="cube", position=(fx, height * 0.5, fz), scale=(width, height, width),
                color=color.rgba32(rgb[0], rgb[1], rgb[2], 205), shader=unlit_shader, unlit=True,
            )
            self._flames.append((ent, fx, fz, height, width))

    def sync(self, hazard: GroundHazard, time_s: float) -> None:
        self.root.position = (hazard.x, hazard.y + 0.02, hazard.z)
        if hazard.age < 0.3:
            env = 0.15 + 0.85 * (hazard.age / 0.3)
        elif hazard.age > hazard.max_age - 0.8:
            env = max(0.05, (hazard.max_age - hazard.age) / 0.8)
        else:
            env = 1.0
        for i, (ent, fx, fz, height, width) in enumerate(self._flames):
            flick = 0.78 + 0.22 * math.sin(time_s * 11.0 + i * 1.7) + 0.12 * math.sin(time_s * 23.0 + i * 0.9)
            tall = max(0.04, height * flick * env)
            ent.position = (fx + 0.04 * math.sin(time_s * 7.0 + i), tall * 0.5, fz)
            ent.scale = (width * (1.12 - 0.2 * flick), tall, width * (1.12 - 0.2 * flick))
            ent.rotation_y = time_s * 90.0 + i * 41.0

    def destroy_all(self) -> None:
        destroy(self.root)


class _UmbralFieldVisual:
    """Archmage's Umbral Field: a pooling, billowing bank of nebulous shadow clouds and drifting twilight wisps."""

    def __init__(self, hazard: GroundHazard, world_root: Entity) -> None:
        self.root = Entity(parent=world_root, position=(hazard.x, hazard.y + 0.02, hazard.z))
        r = max(0.8, float(hazard.radius))
        self.radius = r
        outer, inner = hazard.color_rgb, hazard.core_rgb
        deep = (max(8, outer[0] // 5), max(4, outer[1] // 6), max(16, outer[2] // 5))
        smoky = (max(18, outer[0] // 2), max(10, outer[1] // 2), max(34, outer[2] // 2))
        mid = tuple((a + b) // 2 for a, b in zip(outer, inner))

        # Single non-overlapping 16-gon radial shadow pool (zero self-overlap + depth offset prevents any Z-fighting)
        segs = 16
        c_center = color.rgba32(deep[0], deep[1], deep[2], 205)
        c_edge = color.rgba32(smoky[0], smoky[1], smoky[2], 96)
        verts: list[Vec3] = []
        vcols: list = []
        for i in range(segs):
            a0 = i * (math.tau / segs)
            a1 = ((i + 1) % segs) * (math.tau / segs)
            r0 = r * (0.94 + 0.07 * math.sin(i * 1.9))
            r1 = r * (0.94 + 0.07 * math.sin(((i + 1) % segs) * 1.9))
            verts.extend((
                Vec3(0.0, 0.0, 0.0),
                Vec3(math.cos(a0) * r0, 0.0, math.sin(a0) * r0),
                Vec3(math.cos(a1) * r1, 0.0, math.sin(a1) * r1),
            ))
            vcols.extend((c_center, c_edge, c_edge))
        from world.mesh_utils import release_static_mesh_buffers
        pool_mesh = Mesh(vertices=verts, colors=vcols, mode="triangle", static=True)
        release_static_mesh_buffers(pool_mesh)
        self._pool = Entity(
            parent=self.root, model=pool_mesh, position=(0.0, 0.045, 0.0),
            shader=unlit_shader, unlit=True, double_sided=True,
        )
        self._pool.setDepthWrite(False)
        self._pool.setDepthOffset(1)

        # 18 wide, low, softly-tilted translucent shadow clouds that drift and billow organically
        self._clouds: list[tuple[Entity, float, float, float, float, float, float, tuple[int, int, int], int]] = []
        cloud_palette = ((deep, 128), (smoky, 108), (outer, 92), (mid, 72))
        for i in range(18):
            ang = i * 2.399963
            dist = r * (0.14 + 0.72 * math.sqrt((i + 0.5) / 18.0))
            wx = r * (0.36 + 0.14 * ((i * 37) % 10) / 10.0)
            wy = 0.18 + 0.14 * ((i * 53) % 10) / 10.0
            wz = wx * (0.82 + 0.24 * ((i * 19) % 10) / 10.0)
            y0 = 0.22 + 0.20 * ((i * 29) % 10) / 10.0
            rgb, base_a = cloud_palette[i % len(cloud_palette)]
            tilt_x = ((i * 41) % 25) - 12.0
            tilt_z = ((i * 67) % 25) - 12.0
            ent = Entity(
                parent=self.root, model="cube", position=(math.cos(ang) * dist, y0, math.sin(ang) * dist),
                scale=(wx, wy, wz), rotation=(tilt_x, math.degrees(ang), tilt_z),
                color=color.rgba32(rgb[0], rgb[1], rgb[2], base_a), shader=unlit_shader, unlit=True,
            )
            ent.setDepthWrite(False)
            self._clouds.append((ent, ang, dist, wx, wy, wz, y0, rgb, base_a))

        # 10 faint twilight motes drifting lazily upward through the shadow fog and dissolving
        self._wisps: list[tuple[Entity, float, float, tuple[int, int, int]]] = []
        for i in range(10):
            phase = i / 10.0
            rad_frac = 0.16 + 0.72 * ((i * 47) % 10) / 10.0
            wrgb = inner if i % 3 == 0 else mid
            ent = Entity(
                parent=self.root, model="cube", position=(0.0, 0.12, 0.0), scale=(0.12, 0.12, 0.12),
                color=color.rgba32(wrgb[0], wrgb[1], wrgb[2], 150), shader=unlit_shader, unlit=True,
            )
            ent.setDepthWrite(False)
            self._wisps.append((ent, phase, rad_frac, wrgb))

    def sync(self, hazard: GroundHazard, time_s: float) -> None:
        self.root.position = (hazard.x, hazard.y + 0.02, hazard.z)
        warmup = max(0.0, float(getattr(hazard, "warmup", 0.0)))
        if warmup > 0.0 and hazard.age < warmup:
            # Telegraph phase: shadow spreads over the ground but stays low and translucent until armed
            spread = 0.25 + 0.75 * (hazard.age / warmup)
            surge = 0.30 + 0.22 * (hazard.age / warmup)
            fade = 0.55 + 0.25 * (hazard.age / warmup)
        elif hazard.age > hazard.max_age - 0.85:
            rem = max(0.0, (hazard.max_age - hazard.age) / 0.85)
            spread = 0.35 + 0.65 * rem
            surge = max(0.08, rem)
            fade = max(0.05, rem)
        else:
            # Smoothly billow up over 0.3s once the warmup delay ends
            post = min(1.0, (hazard.age - warmup) / 0.30) if warmup > 0.0 else min(1.0, hazard.age / 0.30)
            spread = 1.0 + 0.03 * math.sin(time_s * 1.9)
            surge = 0.52 + 0.48 * post
            fade = 0.80 + 0.20 * post

        self.root.scale = (spread, 1.0, spread)
        self._pool.rotation_y = time_s * 7.0
        self._pool.alpha = max(0.05, fade)

        for i, (ent, ang0, dist0, wx, wy, wz, y0, rgb, base_a) in enumerate(self._clouds):
            dir_s = 0.22 if i % 2 == 0 else -0.18
            ang = ang0 + time_s * dir_s
            d = dist0 * (0.90 + 0.12 * math.sin(time_s * 1.3 + i * 0.9))
            breathe = 1.0 + 0.14 * math.sin(time_s * 1.8 + i * 1.1)
            lift = (y0 + 0.14 * math.sin(time_s * 1.5 + i * 0.7)) * surge
            ent.position = (math.cos(ang) * d, max(0.14, lift), math.sin(ang) * d)
            ent.scale = (wx * breathe, max(0.05, wy * surge * (0.95 + 0.15 * math.cos(time_s * 1.6 + i))), wz * breathe)
            ent.rotation_y = math.degrees(ang) + time_s * (12.0 if i % 2 == 0 else -10.0)
            ent.color = color.rgba32(rgb[0], rgb[1], rgb[2], max(18, int(base_a * fade)))

        for i, (ent, phase, rad_frac, wrgb) in enumerate(self._wisps):
            p = (time_s * 0.36 + phase) % 1.0
            ang = phase * math.tau * 2.0 + time_s * (0.65 if i % 2 == 0 else -0.55) + p * 1.4
            rad = self.radius * rad_frac * (0.85 + 0.22 * math.sin(p * math.pi))
            wy = (0.10 + p * 1.05) * surge
            sc = max(0.03, (0.13 - 0.07 * p) * surge)
            ent.position = (math.cos(ang) * rad, wy, math.sin(ang) * rad)
            ent.scale = (sc, sc, sc)
            ent.rotation = (time_s * 45.0 + i * 23.0, time_s * 60.0, i * 31.0)
            w_alpha = int(165 * math.sin(p * math.pi) * fade)
            ent.color = color.rgba32(wrgb[0], wrgb[1], wrgb[2], max(0, w_alpha))

    def destroy_all(self) -> None:
        destroy(self.root)


class _ShieldWallVisual:
    """Wizard's Arcane Wall: a translucent purple pane framed by a clean outer border."""

    _HEIGHT = 2.4
    _BORDER = 0.10

    def __init__(self, hazard: GroundHazard, world_root: Entity) -> None:
        self.root = Entity(parent=world_root, position=(hazard.x, hazard.y + 0.02, hazard.z), rotation=(0.0, hazard.yaw_deg, 0.0))
        length, outer, inner = hazard.half_length * 2.0, hazard.color_rgb, hazard.core_rgb
        b = self._BORDER
        inner_h = self._HEIGHT - b * 2.0

        def slab(position, scale, rgb, alpha):
            return Entity(parent=self.root, model="cube", position=position, scale=scale,
                          color=color.rgba32(rgb[0], rgb[1], rgb[2], alpha), shader=unlit_shader, unlit=True)

        self._pane = slab((0.0, self._HEIGHT * 0.5, 0.0), (0.08, inner_h, max(0.1, length - b)), outer, 80)
        self._pane.setDepthWrite(False)
        for z in (-hazard.half_length, hazard.half_length):
            slab((0.0, self._HEIGHT * 0.5, z), (0.16, inner_h, b), inner, 220)
        for y in (b * 0.5, self._HEIGHT - b * 0.5):
            slab((0.0, y, 0.0), (0.16, b, length + b), inner, 220)

    def sync(self, hazard: GroundHazard, time_s: float) -> None:
        self.root.position = (hazard.x, hazard.y + 0.02, hazard.z)
        fade = min(1.0, hazard.age / 0.3, max(0.05, (hazard.max_age - hazard.age) / 0.8))
        self.root.scale_y = max(0.05, fade)

    def destroy_all(self) -> None:
        destroy(self.root)


class _ChainLightningVisual:
    """Persistent, violently vibrating yellow chain of lightning jumping between up to 3 targets."""

    _SEGMENTS = 12
    _JUMP_SEGMENTS = 8
    _MAX_LINKS = 3

    def __init__(self, beam: ChanneledBeam, world_root: Entity) -> None:
        self.root = Entity(parent=world_root)
        self._links: list[tuple[list[Entity], list[Entity], Entity]] = []
        for link_idx in range(self._MAX_LINKS):
            n_seg = self._SEGMENTS if link_idx == 0 else self._JUMP_SEGMENTS
            outer_segs: list[Entity] = []
            core_segs: list[Entity] = []
            for _ in range(n_seg):
                outer_segs.append(
                    Entity(
                        parent=self.root,
                        model="cube",
                        scale=(0.11, 0.11, 0.4),
                        color=color.rgba32(255, 228, 42, 236),
                        shader=unlit_shader,
                        unlit=True,
                        enabled=(link_idx == 0),
                    )
                )
                core_segs.append(
                    Entity(
                        parent=self.root,
                        model="cube",
                        scale=(0.048, 0.048, 0.4),
                        color=color.rgb32(255, 254, 222),
                        shader=unlit_shader,
                        unlit=True,
                        enabled=(link_idx == 0),
                    )
                )
            end_spark = Entity(
                parent=self.root,
                model="cube",
                scale=(0.32, 0.32, 0.32),
                color=color.rgba32(255, 246, 132, 236),
                shader=unlit_shader,
                unlit=True,
                enabled=(link_idx == 0),
            )
            self._links.append((outer_segs, core_segs, end_spark))
        self._origin_spark = Entity(
            parent=self.root,
            model="cube",
            scale=(0.28, 0.28, 0.28),
            color=color.rgba32(255, 240, 96, 232),
            shader=unlit_shader,
            unlit=True,
        )

    def _sync_link(
        self,
        link_idx: int,
        start: tuple[float, float, float],
        end: tuple[float, float, float],
        time_s: float,
        pulse: float,
        sp_sc: float,
    ) -> None:
        outer_segs, core_segs, end_spark = self._links[link_idx]
        ox, oy, oz = start
        tx, ty, tz = end
        dx, dy, dz = tx - ox, ty - oy, tz - oz
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist < 1e-3:
            for e in outer_segs:
                e.enabled = False
            for e in core_segs:
                e.enabled = False
            end_spark.enabled = False
            return
        fx, fy, fz = dx / dist, dy / dist, dz / dist

        # Build orthonormal perpendicular basis (right, up) for high-frequency lateral/vertical vibration
        rx, ry, rz = -fz, 0.0, fx
        r_len = math.hypot(rx, rz)
        if r_len < 1e-4:
            rx, ry, rz = 1.0, 0.0, 0.0
        else:
            rx, rz = rx / r_len, rz / r_len
        ux = ry * fz - rz * fy
        uy = rz * fx - rx * fz
        uz = rx * fy - ry * fx

        amp = min(0.36, 0.14 + dist * 0.024)
        phase = link_idx * 1.9
        n = len(outer_segs)
        pts: list[tuple[float, float, float]] = []
        for i in range(n + 1):
            frac = i / float(n)
            bx = ox + dx * frac
            by = oy + dy * frac
            bz = oz + dz * frac
            if 0 < i < n:
                env = math.sin(frac * math.pi)
                lat = env * amp * (
                    0.68 * math.sin(time_s * 44.0 + i * 2.15 + phase)
                    + 0.32 * math.cos(time_s * 73.0 - i * 3.45 - phase)
                )
                vrt = env * amp * (
                    0.62 * math.cos(time_s * 38.0 + i * 2.65 - phase)
                    + 0.38 * math.sin(time_s * 61.0 + i * 1.95 + phase)
                )
                bx += rx * lat + ux * vrt
                by += ry * lat + uy * vrt
                bz += rz * lat + uz * vrt
            pts.append((bx, by, bz))

        width_scale = 1.0 if link_idx == 0 else 0.88
        for i in range(n):
            p0 = pts[i]
            p1 = pts[i + 1]
            mx = (p0[0] + p1[0]) * 0.5
            my = (p0[1] + p1[1]) * 0.5
            mz = (p0[2] + p1[2]) * 0.5
            sdx, sdy, sdz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
            seg_len = max(0.05, math.sqrt(sdx * sdx + sdy * sdy + sdz * sdz))
            yaw = math.degrees(math.atan2(sdx, sdz))
            pitch = -math.degrees(math.atan2(sdy, max(1e-5, math.hypot(sdx, sdz))))

            outer = outer_segs[i]
            core = core_segs[i]
            outer.enabled = True
            core.enabled = True
            outer.position = (mx, my, mz)
            outer.rotation = (pitch, yaw, 0.0)
            outer.scale = (0.11 * pulse * width_scale, 0.11 * pulse * width_scale, seg_len * 1.14)
            core.position = (mx, my, mz)
            core.rotation = (pitch, yaw, 0.0)
            core.scale = (0.048 * pulse * width_scale, 0.048 * pulse * width_scale, seg_len * 1.12)

        end_spark.enabled = True
        end_spark.position = (tx, ty, tz)
        end_spark.rotation = (-time_s * 260.0 + link_idx * 35.0, time_s * 290.0, 20.0)
        end_spark.scale = (sp_sc * 1.15, sp_sc * 1.15, sp_sc * 1.15)

    def sync(self, beam: ChanneledBeam, time_s: float) -> None:
        """Re-lay the lightning segments along the primary tether and any active chain jumps."""
        pulse = 0.86 + 0.30 * math.sin(time_s * 54.0)
        sp_sc = 0.26 + 0.10 * math.sin(time_s * 48.0)
        self._origin_spark.position = (beam.ox, beam.oy, beam.oz)
        self._origin_spark.rotation = (time_s * 240.0, time_s * 310.0, 45.0)
        self._origin_spark.scale = (sp_sc, sp_sc, sp_sc)

        nodes = [(beam.ox, beam.oy, beam.oz), (beam.tx, beam.ty, beam.tz), *getattr(beam, "chain_points", ())]
        active_links = min(self._MAX_LINKS, max(0, len(nodes) - 1))
        for k in range(self._MAX_LINKS):
            if k < active_links:
                self._sync_link(k, nodes[k], nodes[k + 1], time_s, pulse, sp_sc)
            else:
                outer_segs, core_segs, end_spark = self._links[k]
                for e in outer_segs:
                    e.enabled = False
                for e in core_segs:
                    e.enabled = False
                end_spark.enabled = False

    def destroy_all(self) -> None:
        destroy(self.root)



@dataclass
class _DamagePopup:
    text_entity: Text
    world_pos: Vec3
    age: float = 0.0
    duration: float = 0.85


class _CoinDropVisual:
    """Spinning, glinting 3D blocky coin dropped by a defeated monster."""

    _TIER_RGB = {
        "copper": ((226, 132, 68), (255, 196, 128)),
        "silver": ((208, 220, 236), (246, 252, 255)),
        "gold": ((252, 204, 52), (255, 244, 152)),
        "platinum": ((176, 238, 255), (244, 254, 255)),
    }

    def __init__(self, coin: CoinDrop, world_root: Entity) -> None:
        self.root = Entity(parent=world_root, position=(coin.x, coin.y, coin.z))
        main_rgb, glint_rgb = self._TIER_RGB.get(coin.tier, self._TIER_RGB["copper"])
        Entity(
            parent=self.root,
            model="cube",
            scale=(0.24, 0.24, 0.08),
            color=color.rgb32(*main_rgb),
            shader=unlit_shader,
            unlit=True,
        )
        Entity(
            parent=self.root,
            model="cube",
            scale=(0.12, 0.12, 0.10),
            color=color.rgb32(*glint_rgb),
            shader=unlit_shader,
            unlit=True,
        )

    def sync(self, coin: CoinDrop, time_s: float) -> None:
        self.root.position = (coin.x, coin.y, coin.z)
        self.root.rotation_y = time_s * 340.0 + coin.age * 180.0
        self.root.rotation_z = math.sin(time_s * 9.0 + coin.age * 5.0) * 18.0

    def destroy_all(self) -> None:
        destroy(self.root)


def _build_hide_drop(root: Entity, hide_id: str) -> None:
    """A pelt lying flat: the `HIDE_SHAPES` silhouette as thin stacked slabs."""
    from assets.items.hide_items import HIDE_BY_ID, HIDE_SHAPES, hide_shade

    spec = HIDE_BY_ID.get(hide_id)
    if spec is None:
        return
    k = 0.34
    for i, (x, y, w, h, rot, layer, shade) in enumerate(HIDE_SHAPES[hide_id]):
        Entity(
            parent=root,
            model="cube",
            position=(x * k, layer * 0.022 + i * 0.001, y * k),
            scale=(w * k, 0.03, h * k),
            rotation_y=rot,
            color=color.rgb32(*hide_shade(spec.rgb, shade)),
            shader=lit_with_shadows_shader,
        )


def _build_wood_drop(root: Entity, wood_id: str) -> None:
    """A bundle of cut timber lying flat: the `WOOD_SHAPES` silhouette as stacked logs."""
    from assets.items.wood_items import WOOD_BY_ID, WOOD_SHAPES, wood_shade

    spec = WOOD_BY_ID.get(wood_id)
    if spec is None:
        return
    k = 0.30
    for i, (x, y, w, h, rot, layer, shade) in enumerate(WOOD_SHAPES[wood_id]):
        Entity(
            parent=root,
            model="cube",
            position=(x * k, layer * 0.038 + i * 0.001, y * k),
            scale=(w * k, 0.055, h * k),
            rotation_y=rot,
            color=color.rgb32(*wood_shade(spec.rgb, shade)),
            shader=lit_with_shadows_shader,
        )


class _WorldItemDropVisual:
    """3D dropped inventory item resting on a tomb floor with a subtle rarity-tinted aura."""

    def __init__(self, drop, world_root: Entity) -> None:
        """Build a dropped item: a rarity-tinted floor beacon under a small model chosen by item category."""
        from assets.items import parse_item_rarity

        self.root = Entity(parent=world_root, position=(drop.x, drop.y, drop.z))
        item = drop.item
        rar = parse_item_rarity(getattr(item, "rarity", "common"))
        rar_rgb = rar.color_rgb
        cat = (getattr(item, "category", "") or "").lower()
        sub = (getattr(item, "subtype", "") or "").lower()

        # Subtle glowing floor beacon ring tinted by item rarity
        self.ring = Entity(
            parent=self.root,
            model="cube",
            position=(0.0, -0.10, 0.0),
            scale=(0.56, 0.03, 0.56),
            rotation_y=45.0,
            color=color.rgba32(rar_rgb[0], rar_rgb[1], rar_rgb[2], 145),
            shader=unlit_shader,
            unlit=True,
        )
        # Category-distinct miniature 3D silhouette
        if sub == "hide":
            _build_hide_drop(self.root, str(getattr(item, "item_id", "") or ""))
        elif sub == "wood":
            _build_wood_drop(self.root, str(getattr(item, "item_id", "") or ""))
        elif sub == "staff":
            Entity(parent=self.root, model="cube", scale=(0.08, 0.08, 0.72), color=color.rgb32(114, 76, 46), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.0, 0.36), scale=(0.16, 0.16, 0.16), color=color.rgb32(*rar_rgb), shader=unlit_shader, unlit=True)
        elif sub == "dagger":
            for side, yaw in ((-1, 28.0), (1, -28.0)):
                d_piv = Entity(parent=self.root, position=(side * 0.06, side * 0.015, 0.0), rotation_y=yaw)
                Entity(parent=d_piv, model="cube", scale=(0.07, 0.035, 0.44), color=color.rgb32(214, 226, 244), shader=lit_with_shadows_shader)
                Entity(parent=d_piv, model="cube", position=(0.0, 0.0, -0.14), scale=(0.18, 0.05, 0.05), color=color.rgb32(116, 124, 140), shader=lit_with_shadows_shader)
        elif sub in ("crossbow", "bow", "slingshot"):
            Entity(parent=self.root, model="cube", scale=(0.08, 0.08, 0.52), color=color.rgb32(118, 76, 44), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.02, 0.18), scale=(0.44, 0.045, 0.055), color=color.rgb32(204, 216, 234), shader=lit_with_shadows_shader)
        elif cat == "ammo":
            for bx in (-0.07, 0.0, 0.07):
                Entity(parent=self.root, model="cube", position=(bx, 0.0, 0.0), scale=(0.036, 0.036, 0.42), color=color.rgb32(168, 124, 74), shader=lit_with_shadows_shader)
                Entity(parent=self.root, model="cube", position=(bx, 0.0, 0.22), scale=(0.06, 0.045, 0.08), color=color.rgb32(228, 238, 252), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", scale=(0.22, 0.08, 0.10), color=color.rgb32(96, 58, 36), shader=lit_with_shadows_shader)
        elif sub == "sword":
            Entity(parent=self.root, model="cube", scale=(0.10, 0.04, 0.68), color=color.rgb32(214, 226, 244), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.0, -0.18), scale=(0.28, 0.06, 0.06), color=color.rgb32(236, 192, 72), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.01, 0.08), scale=(0.04, 0.05, 0.44), color=color.rgb32(*rar_rgb), shader=unlit_shader, unlit=True)
        elif cat in ("shield", "offhand") or sub == "shield":
            from assets.items import get_item

            cat_sh = get_item(str(getattr(item, "item_id", "") or "").lower())
            p_rgb = tuple(getattr(cat_sh, "primary_rgb", (128, 84, 48)))
            a_rgb = tuple(getattr(cat_sh, "accent_rgb", (166, 176, 192)))
            e_rgb = tuple(getattr(cat_sh, "emblem_rgb", rar_rgb))
            Entity(parent=self.root, model="cube", scale=(0.36, 0.08, 0.44), color=color.rgb32(*p_rgb), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.015, 0.21), scale=(0.38, 0.09, 0.06), color=color.rgb32(*a_rgb), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.05, 0.0), scale=(0.14, 0.05, 0.14), color=color.rgb32(*e_rgb), shader=unlit_shader, unlit=True)
        elif sub == "mace":
            Entity(parent=self.root, model="cube", scale=(0.075, 0.075, 0.58), color=color.rgb32(118, 76, 44), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.0, 0.28), scale=(0.22, 0.22, 0.22), color=color.rgb32(168, 178, 196), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.0, 0.28), scale=(0.25, 0.08, 0.25), rotation_y=45.0, color=color.rgb32(*rar_rgb), shader=unlit_shader, unlit=True)
        elif sub in ("pickaxe", "fishing_rod", "sickle") or cat == "profession":
            Entity(parent=self.root, model="cube", scale=(0.07, 0.07, 0.62), color=color.rgb32(128, 86, 48), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.0, 0.26), scale=(0.42, 0.08, 0.09), color=color.rgb32(166, 178, 196), shader=lit_with_shadows_shader)
        elif sub == "gem" or "gem" in str(getattr(item, "icon_key", "") or "").lower():
            from assets.items import get_item
            cat_g = get_item(str(getattr(item, "item_id", "") or "").lower())
            g_rgb = tuple(getattr(cat_g, "primary_rgb", rar_rgb)) if cat_g is not None else rar_rgb
            Entity(parent=self.root, model="cube", scale=(0.24, 0.26, 0.24), rotation=(0.0, 45.0, 0.0), color=color.rgb32(*g_rgb), shader=unlit_shader, unlit=True)
            Entity(parent=self.root, model="cube", position=(0.0, 0.14, 0.0), scale=(0.14, 0.10, 0.14), rotation=(0.0, 45.0, 0.0), color=color.rgb32(246, 250, 255), shader=unlit_shader, unlit=True)
        elif cat == "armor":
            from assets.items import get_item
            cat_a = get_item(str(getattr(item, "item_id", "") or "").lower())
            a_rgb = tuple(getattr(cat_a, "primary_rgb", (158, 170, 192))) if cat_a is not None else (158, 170, 192)
            Entity(parent=self.root, model="cube", scale=(0.38, 0.24, 0.34), color=color.rgb32(*a_rgb), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.13, 0.0), scale=(0.40, 0.05, 0.36), color=color.rgb32(*rar_rgb), shader=unlit_shader, unlit=True)
        elif cat == "trinket":
            Entity(parent=self.root, model="cube", scale=(0.24, 0.12, 0.24), rotation_y=45.0, color=color.rgb32(236, 196, 74), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.06, 0.0), scale=(0.14, 0.12, 0.14), rotation_y=45.0, color=color.rgb32(*rar_rgb), shader=unlit_shader, unlit=True)
        elif cat == "consumable":
            from assets.items import get_item
            cat_c = get_item(str(getattr(item, "item_id", "") or "").lower())
            liq_rgb = tuple(getattr(cat_c, "liquid_rgb", (204, 38, 44))) if cat_c is not None else (204, 38, 44)
            Entity(parent=self.root, model="cube", scale=(0.20, 0.28, 0.20), color=color.rgb32(*liq_rgb), shader=unlit_shader, unlit=True)
            Entity(parent=self.root, model="cube", position=(0.0, 0.17, 0.0), scale=(0.10, 0.08, 0.10), color=color.rgb32(226, 186, 78), shader=lit_with_shadows_shader)
        else:
            Entity(parent=self.root, model="cube", scale=(0.28, 0.16, 0.24), color=color.rgb32(138, 98, 58), shader=lit_with_shadows_shader)
            Entity(parent=self.root, model="cube", position=(0.0, 0.09, 0.0), scale=(0.30, 0.05, 0.26), color=color.rgb32(*rar_rgb), shader=unlit_shader, unlit=True)

    def sync(self, drop, time_s: float) -> None:
        if not drop.landed:
            self.root.position = (drop.x, drop.y, drop.z)
            self.root.rotation_y = drop.age * drop.spin_speed
            self.root.rotation_x = math.sin(drop.age * 7.0) * 18.0
        else:
            bob = math.sin(time_s * 3.2 + drop.x * 1.7) * 0.03
            self.root.position = (drop.x, drop.y + bob, drop.z)
            self.root.rotation_y = time_s * 55.0 + drop.x * 20.0
            self.root.rotation_x = 0.0
            self.ring.y = -0.10 - bob

    def destroy_all(self) -> None:
        destroy(self.root)


class _GroundItemCalloutOverlay:
    """Floating inventory-styled stat pane suspended above a nearby dropped item with a thin tether line."""

    _PANE_W: float = 0.34

    def __init__(self, ui_root: Entity) -> None:
        def _layer(ent: Entity, order: int) -> Entity:
            ent.setBin("fixed", order)
            ent.setDepthTest(False)
            ent.setDepthWrite(False)
            return ent

        self.root = Entity(parent=ui_root, enabled=False)
        # Thin connector line & glowing anchor dot linking the floating pane to the 3D floor item
        self.line = _layer(
            Entity(parent=self.root, model="quad", position=(0.0, 0.0), scale=(0.10, 0.0028), color=color.rgba32(226, 232, 240, 215)),
            42,
        )
        self.anchor_dot = _layer(
            Entity(parent=self.root, model="quad", position=(0.0, 0.0), scale=(0.011, 0.011), rotation_z=45.0, color=color.rgba32(255, 244, 186, 240)),
            43,
        )
        # Floating RPG tooltip pane matching InventoryUI's hover modal style
        self.pane_root = Entity(parent=self.root, position=(0.0, 0.0))
        self.border = _layer(
            Entity(parent=self.pane_root, model="quad", position=(0.0, 0.0), scale=(self._PANE_W + 0.010, 0.22), color=color.rgba32(226, 232, 240, 235)),
            44,
        )
        self.bg = _layer(
            Entity(parent=self.pane_root, model="quad", position=(0.0, 0.0), scale=(self._PANE_W, 0.21), color=color.rgba32(14, 16, 24, 244)),
            45,
        )
        self.title = _layer(
            ThemedText(parent=self.pane_root, text="", origin=(-0.5, 0.5), position=(-self._PANE_W * 0.5 + 0.018, 0.088), scale=0.68, color=color.white, use_tags=False),
            46,
        )
        self.cat = _layer(
            ThemedText(parent=self.pane_root, text="", origin=(-0.5, 0.5), position=(-self._PANE_W * 0.5 + 0.018, 0.062), scale=0.52, color=color.rgb32(166, 180, 206), use_tags=False),
            46,
        )
        self.body = _layer(
            ThemedText(parent=self.pane_root, text="", origin=(-0.5, 0.5), position=(-self._PANE_W * 0.5 + 0.018, 0.034), scale=0.54, color=color.rgb32(216, 224, 238), use_tags=False),
            46,
        )
        self._pane_w: float = self._PANE_W
        self._pane_h: float = 0.21
        self._last_key: str = ""
        self._last_drop_ident: tuple[Any, int] | None = None

    def update(self, drop, *, show_ui: bool) -> None:
        """Float the stat pane and its connector line over the nearest landed drop, or hide them."""
        if not show_ui or drop is None or drop.picked_up or not drop.landed:
            _set_enabled(self.root, False)
            return

        p2d = _world_to_ui(Vec3(drop.x, drop.y + 0.16, drop.z))
        if p2d is None:
            _set_enabled(self.root, False)
            return

        item = drop.item
        drop_ident = (getattr(drop, "drop_id", None), id(item))
        if self._last_drop_ident != drop_ident:
            self._last_drop_ident = drop_ident
            from assets.items import parse_item_rarity
            from assets.items.rolls import format_affix_label
            from core.currency import format_copper
            from ui.inventory_ui import compute_tooltip_width, wrap_tooltip_line

            rar = parse_item_rarity(getattr(item, "rarity", "common"))
            lines: list[str] = []
            for k, v in (getattr(item, "stats", None) or {}).items():
                lines.extend(wrap_tooltip_line(f"{k}: {v}"))
            for afx in getattr(item, "affixes", ()) or ():
                lbl = format_affix_label(afx)
                if lbl:
                    lines.extend(wrap_tooltip_line(lbl))
            if getattr(item, "value_copper", 0) > 0:
                lines.append(f"Value: {format_copper(item.value_copper)}")
            desc = getattr(item, "description", "") or ""
            if desc:
                if lines:
                    lines.append("")
                words = desc.split()
                cur = ""
                for w in words:
                    if cur and len(cur) + 1 + len(w) > 34:
                        lines.append(cur)
                        cur = w
                    else:
                        cur = f"{cur} {w}".strip()
                if cur:
                    lines.append(cur)
            lines.append("")
            lines.append("[F] Pick Up")

            body_s = "\n".join(lines)
            sub_raw = getattr(item, "subtype", "") or ""
            sub_lbl = f" > {sub_raw.replace('_', ' ').title()}" if sub_raw else ""
            cat_s = f"{rar.label} · {item.category.replace('_', ' ').title()}{sub_lbl}"
            key = f"{drop.drop_id}|{item.name}|{rar.id}|{cat_s}|{body_s}"
            if self._last_key != key:
                self._last_key = key
                self.title.text = item.name
                self.title.color = color.rgb32(*rar.color_rgb)
                self.border.color = color.rgba32(*rar.color_rgb, 235)
                self.line.color = color.rgba32(*rar.color_rgb, 210)
                self.anchor_dot.color = color.rgba32(*rar.color_rgb, 245)
                self.cat.text = cat_s
                self.body.text = body_s
                n_lines = max(3, len(lines))
                self._pane_h = max(0.16, 0.088 + n_lines * 0.024)
                self._pane_w = compute_tooltip_width(self.title, self.cat, self.body, min_w=self._PANE_W)
                self.border.scale = (self._pane_w + 0.010, self._pane_h + 0.010)
                self.bg.scale = (self._pane_w, self._pane_h)
                self.title.position = (-self._pane_w * 0.5 + 0.018, self._pane_h * 0.5 - 0.018)
                self.cat.position = (-self._pane_w * 0.5 + 0.018, self._pane_h * 0.5 - 0.044)
                self.body.position = (-self._pane_w * 0.5 + 0.018, self._pane_h * 0.5 - 0.072)

        ix, iy = float(p2d[0]), float(p2d[1])
        from ursina import window

        half_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        # Suspend the floating stat pane above & slightly to the right (or left near screen edge)
        off_x = 0.14 if ix < half_w - self._pane_w - 0.18 else -0.14
        px_u = max(-half_w + self._pane_w * 0.5 + 0.02, min(half_w - self._pane_w * 0.5 - 0.02, ix + off_x))
        py_u = max(-0.46 + self._pane_h * 0.5, min(0.46 - self._pane_h * 0.5, iy + self._pane_h * 0.5 + 0.11))
        self.pane_root.position = (px_u, py_u)

        # Connect bottom-center of the floating pane to the 3D floor item with a crisp thin line
        ax = px_u
        ay = py_u - self._pane_h * 0.5
        dx = ax - ix
        dy = ay - iy
        seg_len = max(0.004, math.hypot(dx, dy))
        self.line.position = ((ix + ax) * 0.5, (iy + ay) * 0.5)
        self.line.scale = (seg_len, 0.0028)
        self.line.rotation_z = -math.degrees(math.atan2(dy, dx))
        self.anchor_dot.position = (ix, iy)
        _set_enabled(self.root, True)


_TINY_CRITTERS: frozenset[str] = frozenset(
    ("firefly", "butterfly", "frog", "snake", "rattlesnake", "lizard", "crab", "squirrel", "stoat", "glow_moth", "church_mouse")
)
_GIANTS: frozenset[str] = frozenset({
    "green_dragon", "ember_cobra", "scavenger", "ironhorn", "grass_python",
    "raptor", "spitter", "thornback", "tyrant_rex",
    "reef_lobster", "mud_crayfish", "sea_scorpion", "trapjaw_worm", "tidemother",
})


class CombatVisualManager:
    """Renders the player's equipped 3D weapon swing, slash trail, active zone monsters, and damage popups."""

    def __init__(self) -> None:
        """Create the roots and pools for the held weapon, slash arc, sparks and the per-object combat visuals."""
        self.world_root = Entity()
        self.ui_root = Entity(parent=camera.ui)

        # 1. Player's 3D Equipped Weapon + Translucent Slash Arc (dynamically rebuilt per weapon_id!)
        self.sword_pivot = Entity(parent=self.world_root)
        self._weapon_model_root = Entity(parent=self.sword_pivot)
        self._weapon_parts: list[Entity] = []
        self.offhand_pivot = Entity(parent=self.world_root, enabled=False)
        self._offhand_model_root = Entity(parent=self.offhand_pivot)
        self._offhand_parts: list[Entity] = []
        self._weapon_tip_fx = None
        self._is_dual_wield_visual: bool = False
        self._equipped_weapon_id: str | None = "__unset__"

        # Crisp translucent slash glow ribbon visible during the active swing!
        self.slash_arc = Entity(
            parent=self.sword_pivot,
            model="cube",
            position=(0.0, 0.0, 0.86),
            scale=(0.55, 0.04, 0.92),
            color=color.rgba32(255, 244, 186, 155),
            shader=unlit_shader,
            unlit=True,
            enabled=False,
        )
        self.offhand_slash_arc = Entity(
            parent=self.offhand_pivot,
            model="cube",
            position=(0.0, 0.0, 0.56),
            scale=(0.42, 0.04, 0.68),
            color=color.rgba32(255, 244, 186, 155),
            shader=unlit_shader,
            unlit=True,
            enabled=False,
        )
        self.set_equipped_weapon("short_sword")

        # Impact sparks on sword contact
        self._sword_in_hand: bool = False
        self._offhand_in_hand: bool = False
        self._tp_was_swinging: bool = False
        self._mace_swing_seq: int = 0
        self._mace_swing_horizontal: bool = False
        self._sparks = [
            Entity(
                parent=self.world_root,
                model="cube",
                scale=0.11,
                color=color.rgb32(255, 226, 108),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            for _ in range(8)
        ]
        self._spark_origin = Vec3(0, 0, 0)
        self._spark_timer: float = 0.0
        self._bolt_flashes: list[_BoltFlashVisual] = []
        self._nova_waves: list[_CosmicNovaVisual] = []

        # Active zone monster visuals keyed by monster.id
        self._monster_visuals: dict[str, object] = {}
        self._revive_halos: dict[str, float] = {}  # monster id -> seconds left
        self._restorative_auras: dict[str, list[Entity]] = {}
        self._restorative_aura_mode: dict[str, str] = {}
        self._ward_ring_auras: dict[str, list[Entity]] = {}
        self._fervor_cross_auras: dict[str, Entity] = {}
        self._haste_arrow_auras: dict[str, Entity] = {}
        self._slow_arrow_auras: dict[str, tuple[Entity, list[list[Entity]]]] = {}
        self._stop_clock_auras: dict[str, Entity] = {}
        self._song_note_auras: dict[str, list[Entity]] = {}
        self._status_glyphs: dict[tuple[str, str], Entity] = {}
        self._frozen_monster_times: dict[str, float] = {}
        self._frozen_player_time: float | None = None
        self._bolt_visuals: dict[str, _MagicProjectileVisual] = {}
        self._hazard_visuals: dict[str, _VoidHazardVisual] = {}
        self._beam_visuals: dict[str, _ChainLightningVisual] = {}
        self._coin_visuals: dict[str, _CoinDropVisual] = {}
        self._item_drop_visuals: dict[str, _WorldItemDropVisual] = {}
        self._ground_item_callout = _GroundItemCalloutOverlay(self.ui_root)
        self._popups: list[_DamagePopup] = []

    @staticmethod
    def _is_staff_weapon_id(weapon_id: str) -> bool:
        """True if `weapon_id` belongs to any staff/stave/sceptre in `ITEM_CATALOG` (never render a staff as a sword)."""
        return is_staff_weapon_id(weapon_id)

    def set_equipped_weapon(self, weapon_id: str | None) -> None:
        """Rebuild the 3D weapon geometry held in `self.sword_pivot` (and `self.offhand_pivot` for dual-wield)."""
        if weapon_id == self._equipped_weapon_id:
            return
        self._equipped_weapon_id = weapon_id
        for p in self._weapon_parts:
            destroy(p)
        self._weapon_parts.clear()
        for p in self._offhand_parts:
            destroy(p)
        self._offhand_parts.clear()
        self._weapon_tip_fx = None
        self._is_dual_wield_visual = False

        if not weapon_id:
            _set_enabled(self.sword_pivot, False)
            _set_enabled(self.slash_arc, False)
            _set_enabled(self.offhand_pivot, False)
            _set_enabled(self.offhand_slash_arc, False)
            return

        created, (slash_z, slash_len, slash_w) = build_held_weapon_parts(self._weapon_model_root, weapon_id)
        from world.mesh_utils import batch_entity_group_by_parent

        self._weapon_parts.extend(ent for ent, _, _ in created)
        self._weapon_tip_fx = getattr(self._weapon_model_root, "_staff_tip_fx", None)
        self._weapon_parts = batch_entity_group_by_parent(self._weapon_parts)
        self.slash_arc.position = (0.0, 0.0, slash_z)
        self.slash_arc.scale = (slash_w, 0.04, slash_len)

        if is_dual_wield_weapon_id(weapon_id):
            self._is_dual_wield_visual = True
            off_created, _ = build_held_weapon_parts(self._offhand_model_root, weapon_id)
            self._offhand_parts.extend(ent for ent, _, _ in off_created)
            self._offhand_parts = batch_entity_group_by_parent(self._offhand_parts)
            self.offhand_slash_arc.position = (0.0, 0.0, slash_z)
            self.offhand_slash_arc.scale = (slash_w, 0.04, slash_len)
        else:
            _set_enabled(self.offhand_pivot, False)
            _set_enabled(self.offhand_slash_arc, False)

    def set_ui_visible(self, vis: bool) -> None:
        _set_enabled(self.ui_root, vis)
        for mv in self._monster_visuals.values():
            plate = getattr(mv, "_name_plate", None)
            if plate is not None:
                _set_enabled(plate, vis)

    @staticmethod
    def _destroy_monster_visual(vis: object) -> None:
        vis.destroy_all()
        plate = getattr(vis, "_name_plate", None)
        if plate is not None:
            destroy(plate)

    def set_sword_visible(self, vis: bool) -> None:
        _set_enabled(self.sword_pivot, vis)
        _set_enabled(self.offhand_pivot, vis and self._is_dual_wield_visual)
        if not vis:
            _set_enabled(self.slash_arc, False)
            _set_enabled(self.offhand_slash_arc, False)

    def set_world_visible(self, vis: bool) -> None:
        """Toggle all 3D combat visuals, including the camera-parented first-person weapon."""
        _set_enabled(self.world_root, vis)
        if not vis:
            _set_enabled(self.sword_pivot, False)
            _set_enabled(self.offhand_pivot, False)

    def show_revive_halo(self, monster_id: str) -> None:
        """Crown a just-revived ally with the player's respawn halo; its rig may not be built yet."""
        from ui.spell_fx_shapes import REVIVE_HALO_SECONDS

        self._revive_halos[monster_id] = REVIVE_HALO_SECONDS

    def _sync_revive_halo(self, m: Monster, m_vis: object, dt: float) -> None:
        remaining = self._revive_halos.get(m.id)
        if remaining is None:
            return
        from ui.spell_fx_shapes import REVIVE_HALO_Y, animate_revive_halo, build_revive_halo

        remaining -= dt
        halo = getattr(m_vis, "_revive_halo", None)
        if remaining <= 0.0 or not m.alive:
            del self._revive_halos[m.id]
            if halo is not None:
                destroy(halo)
                m_vis._revive_halo = None
            return
        self._revive_halos[m.id] = remaining
        y = getattr(m_vis, "REVIVE_HALO_Y", REVIVE_HALO_Y)
        if halo is None:  # a rebuilt rig (zone change) gets a fresh one
            halo = m_vis._revive_halo = build_revive_halo(m_vis.body_pivot, y)
        animate_revive_halo(halo, remaining, dt, y)

    def _evict_monster_visual(self, mid: int) -> None:
        """Destroy a cached monster rig and any attached aura visuals for `mid`."""
        vis = self._monster_visuals.pop(mid, None)
        if vis is not None:
            self._destroy_monster_visual(vis)
        aura_bars = self._restorative_auras.pop(mid, None)
        if aura_bars is not None:
            for bar in aura_bars:
                destroy(bar)
        self._restorative_aura_mode.pop(mid, None)
        ward_rings = self._ward_ring_auras.pop(mid, None)
        if ward_rings is not None:
            for ring in ward_rings:
                destroy(ring)
        fervor_cross = self._fervor_cross_auras.pop(mid, None)
        if fervor_cross is not None:
            destroy(fervor_cross)
        haste_root = self._haste_arrow_auras.pop(mid, None)
        if haste_root is not None:
            destroy(haste_root)
        slow_entry = self._slow_arrow_auras.pop(mid, None)
        if slow_entry is not None:
            destroy(slow_entry[0])
        clk_root = self._stop_clock_auras.pop(mid, None)
        if clk_root is not None:
            destroy(clk_root)
        for note in self._song_note_auras.pop(mid, None) or ():
            destroy(note)
        for gkey in [k for k in self._status_glyphs if k[0] == mid]:
            destroy(self._status_glyphs.pop(gkey))
        self._frozen_monster_times.pop(mid, None)

    def clear_projectiles(self) -> None:
        for bvis in self._bolt_visuals.values():
            bvis.destroy_all()
        self._bolt_visuals.clear()
        for hvis in self._hazard_visuals.values():
            hvis.destroy_all()
        self._hazard_visuals.clear()
        for bmv in self._beam_visuals.values():
            bmv.destroy_all()
        self._beam_visuals.clear()
        for cvis in self._coin_visuals.values():
            cvis.destroy_all()
        self._coin_visuals.clear()
        for w in self._nova_waves:
            if getattr(w, "root", None) is not None:
                destroy(w.root)
        self._nova_waves.clear()
        for bf in self._bolt_flashes:
            if getattr(bf, "root", None) is not None:
                destroy(bf.root)
        self._bolt_flashes.clear()

    def clear_popups(self) -> None:
        for pop in self._popups:
            destroy(pop.text_entity)
        self._popups.clear()
        self._spark_timer = 0.0

    def spawn_unwind_coil(self, x: float, y: float, z: float) -> None:
        """Spawn the blue upward-tapering magical coil around `(x, y, z)` for Wizard's Unwind."""
        self._nova_waves.append(_UnwindCoilVisual(x, y, z, self.world_root))

    def spawn_portal_swirl(self, x: float, y: float, z: float) -> None:
        """Spawn the intense blue upward swirl around `(x, y, z)` that precedes Wizard's Portal."""
        self._nova_waves.append(_PortalSwirlVisual(x, y, z, self.world_root))

    def trigger_events(self, events: list[CombatEvent]) -> None:
        """Spawn floating damage numbers & impact sparks for combat events."""
        for ev in events:
            if ev.kind == "miss" and ev.target_name:
                t = _ui_layer(
                    Text(
                        parent=self.ui_root,
                        text="PHASED!",
                        origin=(0, 0),
                        scale=0.92,
                        color=color.rgb32(168, 238, 255),
                        use_tags=False,
                        enabled=False,
                    ),
                    12,
                )
                self._popups.append(_DamagePopup(text_entity=t, world_pos=Vec3(ev.x, ev.y, ev.z)))
            if ev.kind == "nova":
                self._nova_waves.append(_CosmicNovaVisual(ev.x, ev.y, ev.z, self.world_root))
            if ev.kind == "explosion":
                self._nova_waves.append(_BombExplosionVisual(ev.x, ev.y, ev.z, self.world_root))
            elif ev.kind == "smite":
                self._nova_waves.append(_SmiteVisual(ev.x, ev.y, ev.z, self.world_root, ko=ev.damage > 0))
            elif ev.kind == "entropic_dissipate":
                self._nova_waves.append(_EntropicDissipationVisual(ev.x, ev.y, ev.z, self.world_root))
            elif ev.kind == "unwind":
                self.spawn_unwind_coil(ev.x, ev.y - 1.25, ev.z)
            elif ev.kind == "portal":
                self.spawn_portal_swirl(ev.x, ev.y - 1.25, ev.z)
            if ev.kind in ("hit", "kill"):
                self._spark_origin = Vec3(ev.x, ev.y - 0.5, ev.z)
                self._spark_timer = 0.28
                txt_str = f"-{ev.damage}  KO!" if ev.kind == "kill" else f"-{ev.damage}"
                txt_col = color.rgb32(255, 232, 92) if ev.kind == "kill" else color.rgb32(255, 134, 92)
                t = _ui_layer(
                    Text(
                        parent=self.ui_root,
                        text=txt_str,
                        origin=(0, 0),
                        scale=1.08 if ev.kind == "kill" else 0.96,
                        color=txt_col,
                        use_tags=False,
                    ),
                    40,
                )
                self._popups.append(_DamagePopup(text_entity=t, world_pos=Vec3(ev.x, ev.y + 0.2, ev.z)))
            elif ev.kind == "player_hurt":
                t = _ui_layer(
                    Text(
                        parent=self.ui_root,
                        text=f"-{ev.damage} HP",
                        origin=(0, 0),
                        scale=0.92,
                        color=color.rgb32(255, 86, 86),
                        use_tags=False,
                    ),
                    40,
                )
                self._popups.append(_DamagePopup(text_entity=t, world_pos=Vec3(ev.x, ev.y + 0.35, ev.z)))
            elif ev.kind == "coin_pickup" and ev.message:
                t = _ui_layer(
                    Text(
                        parent=self.ui_root,
                        text=ev.message,
                        origin=(0, 0),
                        scale=0.92,
                        color=color.rgb32(255, 222, 108),
                        use_tags=False,
                    ),
                    40,
                )
                self._popups.append(_DamagePopup(text_entity=t, world_pos=Vec3(ev.x, ev.y + 0.45, ev.z)))

    def _detach_hand_pivots_to_world(self) -> None:
        if self._sword_in_hand:
            self.sword_pivot.parent = self.world_root
            self._sword_in_hand = False
        if self._offhand_in_hand:
            self.offhand_pivot.parent = self.world_root
            self._offhand_in_hand = False

    def _update_third_person_two_handed_stow(
        self,
        stow_t: float,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
    ) -> None:
        """Sweep a two-handed weapon between front 2H grip (`stow_t=0`) and over-shoulder back stow (`stow_t=1`)."""
        self._detach_hand_pivots_to_world()
        _set_enabled(self.offhand_pivot, False)
        _set_enabled(self.offhand_slash_arc, False)
        _set_enabled(self.slash_arc, False)

        rad = math.radians(facing_deg)
        right_x, right_z = math.cos(rad), -math.sin(rad)
        fwd_x, fwd_z = math.sin(rad), math.cos(rad)
        s = max(0.0, min(1.0, float(stow_t)))
        fwd_off = 0.40 * (1.0 - s) + (-0.28) * s
        right_off = 0.14 * s
        lift = math.sin(s * math.pi) * 0.34
        y_off = 0.84 * (1.0 - s) + 1.06 * s + lift
        self.sword_pivot.position = Vec3(
            px + right_x * right_off + fwd_x * fwd_off,
            py + y_off,
            pz + right_z * right_off + fwd_z * fwd_off,
        )
        self.sword_pivot.rotation = (-88.0 - 68.0 * s, facing_deg, 24.0 * s)

    def _update_third_person_sword(
        self,
        time_s: float,
        combat: CombatController,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        player: object | None = None,
    ) -> None:
        """Pose the held weapon (and off hand) for this frame: rest, swing, thrust, smite, wave or KO."""
        rad = math.radians(facing_deg)
        right_x, right_z = math.cos(rad), -math.sin(rad)
        fwd_x, fwd_z = math.sin(rad), math.cos(rad)
        is_dual_wield = bool(getattr(combat.weapon, "dual_wield", False)) or self._is_dual_wield_visual
        is_two_handed = bool(getattr(combat.weapon, "two_handed", False)) and not is_dual_wield
        is_staff = (not is_two_handed and not is_dual_wield) and (
            self._is_staff_weapon_id(self._equipped_weapon_id or "")
            or self._is_staff_weapon_id(str(getattr(combat.weapon, "id", "") or ""))
        )

        # Waving while holding a 1H or dual-wield weapon: lock weapon directly to the waving right hand!
        if (
            not is_two_handed
            and not combat.is_swinging
            and player is not None
            and getattr(player, "active_emote", None) == "wave"
            and bool(getattr(player, "grounded", False))
            and not bool(getattr(player, "wave_two_handed_sequence", False))
            and hasattr(player, "arm_r_piv")
        ):
            from core.chat_commands import WAVE_DURATION, compute_wave_pose

            env, _ = compute_wave_pose(float(getattr(player, "emote_timer", 0.0)), WAVE_DURATION)
            if self.sword_pivot.parent is not player.arm_r_piv:
                self.sword_pivot.parent = player.arm_r_piv
            self._sword_in_hand = True
            _set_enabled(self.slash_arc, False)
            if is_dual_wield:
                bob = math.sin(time_s * 3.2) * 0.025 * (1.0 - env)
                self.sword_pivot.position = Vec3(
                    0.015 * (1.0 - env),
                    (-0.20 + bob) * (1.0 - env) + (-0.36) * env,
                    0.24 * (1.0 - env) + 0.04 * env,
                )
                self.sword_pivot.rotation = (-12.0 * (1.0 - env) + 76.0 * env, 8.0 + 8.0 * env, 0.0)
                _set_enabled(self.offhand_pivot, True)
                _set_enabled(self.offhand_slash_arc, False)
                if hasattr(player, "arm_l_piv"):
                    if self.offhand_pivot.parent is not player.arm_l_piv:
                        self.offhand_pivot.parent = player.arm_l_piv
                    self._offhand_in_hand = True
                    self.offhand_pivot.position = Vec3(
                        -0.015,
                        (-0.20 - bob) * (1.0 - env) + (-0.36) * env,
                        0.24 * (1.0 - env) + 0.08 * env,
                    )
                    self.offhand_pivot.rotation = (-12.0 + 26.0 * env, -8.0, 0.0)
            else:
                _set_enabled(self.offhand_pivot, False)
                _set_enabled(self.offhand_slash_arc, False)
                if self._offhand_in_hand:
                    self.offhand_pivot.parent = self.world_root
                    self._offhand_in_hand = False
                bob = math.sin(time_s * 3.0) * 0.025 * (1.0 - env)
                rest_pitch = -84.0 if is_staff else -18.0
                rest_yaw = 4.0 if is_staff else 10.0
                rest_y = -0.22 if is_staff else -0.20
                rest_z = 0.20 if is_staff else 0.18
                self.sword_pivot.position = Vec3(
                    0.035 * (1.0 - env),
                    (rest_y + bob) * (1.0 - env) + (-0.36) * env,
                    rest_z * (1.0 - env) + 0.04 * env,
                )
                self.sword_pivot.rotation = (rest_pitch * (1.0 - env) + 76.0 * env, rest_yaw + 6.0 * env, 0.0)
            return

        self._detach_hand_pivots_to_world()
        if is_dual_wield:
            _set_enabled(self.offhand_pivot, True)
            if combat.is_swinging:
                prog = combat.swing_progress
                ease = 1.0 - (1.0 - prog) ** 2
                sweep_r = 72.0 - 152.0 * ease
                sweep_l = -72.0 + 152.0 * ease
                self.sword_pivot.position = Vec3(
                    px + right_x * 0.28 + fwd_x * 0.42,
                    py + 0.90,
                    pz + right_z * 0.28 + fwd_z * 0.42,
                )
                self.sword_pivot.rotation = (6.0 - 14.0 * prog, facing_deg + sweep_r, 16.0)
                self.offhand_pivot.position = Vec3(
                    px - right_x * 0.28 + fwd_x * 0.42,
                    py + 0.86,
                    pz - right_z * 0.28 + fwd_z * 0.42,
                )
                self.offhand_pivot.rotation = (6.0 - 14.0 * prog, facing_deg + sweep_l, -16.0)
                _set_enabled(self.slash_arc, True)
                _set_enabled(self.offhand_slash_arc, True)
            else:
                bob = math.sin(time_s * 3.2) * 0.025
                self.sword_pivot.position = Vec3(
                    px + right_x * 0.40 + fwd_x * 0.24,
                    py + 0.76 + bob,
                    pz + right_z * 0.40 + fwd_z * 0.24,
                )
                self.sword_pivot.rotation = (-12.0, facing_deg + 8.0, 0.0)
                self.offhand_pivot.position = Vec3(
                    px - right_x * 0.40 + fwd_x * 0.24,
                    py + 0.76 - bob,
                    pz - right_z * 0.40 + fwd_z * 0.24,
                )
                self.offhand_pivot.rotation = (-12.0, facing_deg - 8.0, 0.0)
                _set_enabled(self.slash_arc, False)
                _set_enabled(self.offhand_slash_arc, False)
            return

        _set_enabled(self.offhand_pivot, False)
        _set_enabled(self.offhand_slash_arc, False)
        is_ranged = getattr(combat.weapon, "category", "") == "ranged"
        if is_ranged:
            _set_enabled(self.slash_arc, False)
            if combat.is_swinging:
                prog = combat.swing_progress
                kick = math.sin(prog * math.pi)
                self.sword_pivot.position = Vec3(
                    px + right_x * (0.12 if is_two_handed else 0.28) + fwd_x * (0.42 - 0.10 * kick),
                    py + 0.96 + 0.03 * kick,
                    pz + right_z * (0.12 if is_two_handed else 0.28) + fwd_z * (0.42 - 0.10 * kick),
                )
                self.sword_pivot.rotation = (-8.0 * kick, facing_deg, 0.0)
            else:
                bob = math.sin(time_s * 3.0) * 0.025
                self.sword_pivot.position = Vec3(
                    px + right_x * (0.14 if is_two_handed else 0.36) + fwd_x * 0.26,
                    py + 0.82 + bob,
                    pz + right_z * (0.14 if is_two_handed else 0.36) + fwd_z * 0.26,
                )
                self.sword_pivot.rotation = (-6.0, facing_deg + (0.0 if is_two_handed else 4.0), 0.0)
            return
        if combat.is_swinging and bool(getattr(combat.weapon, "is_thrusting", False)) and not is_two_handed:
            # Fencing thrust: lunge forward, front leg ahead, sword arm and blade straight out (`core/thrust_pose.py`).
            from core.thrust_pose import compute_thrust_pose, thrust_hand_offset

            prog = combat.swing_progress
            tp = compute_thrust_pose(prog)
            if player is not None and hasattr(player, "thrust_t"):
                player.thrust_t = max(prog, 1e-3)
            h_right, h_up, h_fwd = thrust_hand_offset(tp)
            self.sword_pivot.position = Vec3(
                px + right_x * h_right + fwd_x * h_fwd,
                py + h_up,
                pz + right_z * h_right + fwd_z * h_fwd,
            )
            self.sword_pivot.rotation = (tp.sword_pitch, facing_deg, 0.0)
            _set_enabled(self.slash_arc, False)
            self._tp_was_swinging = True
            return
        is_mace = bool(getattr(combat.weapon, "is_mace", False))
        if combat.is_swinging and not self._tp_was_swinging:
            self._mace_swing_seq += 1
            self._mace_swing_horizontal = (self._mace_swing_seq % 4 == 0)
        self._tp_was_swinging = combat.is_swinging
        if combat.is_swinging:
            prog = combat.swing_progress
            ease = 1.0 - (1.0 - prog) ** 2
            if is_mace:
                if self._mace_swing_horizontal:
                    # Occasional heavy horizontal bludgeon sweep across the front
                    sweep_yaw = -84.0 + 168.0 * ease
                    self.sword_pivot.position = Vec3(
                        px + right_x * (0.06 if is_two_handed else 0.28) + fwd_x * 0.44,
                        py + (0.94 if is_two_handed else 0.90),
                        pz + right_z * (0.06 if is_two_handed else 0.28) + fwd_z * 0.44,
                    )
                    self.sword_pivot.rotation = (16.0 - 8.0 * prog, facing_deg + sweep_yaw, 68.0)
                else:
                    # Signature downward overhead "smite" like a priest smiting undead
                    smite_pitch = -102.0 + 140.0 * ease
                    self.sword_pivot.position = Vec3(
                        px + right_x * (0.05 if is_two_handed else 0.26) + fwd_x * (0.22 + 0.34 * ease),
                        py + (1.42 if is_two_handed else 1.36) - 0.56 * ease,
                        pz + right_z * (0.05 if is_two_handed else 0.26) + fwd_z * (0.22 + 0.34 * ease),
                    )
                    self.sword_pivot.rotation = (smite_pitch, facing_deg + 6.0 - 10.0 * ease, 4.0)
            else:
                # Crisp 160-degree horizontal-diagonal slash across the explorer's front!
                sweep_yaw = -78.0 + 162.0 * ease
                self.sword_pivot.position = Vec3(
                    px + right_x * (0.04 if is_two_handed else 0.28) + fwd_x * 0.42,
                    py + (0.94 if is_two_handed else 0.92),
                    pz + right_z * (0.04 if is_two_handed else 0.28) + fwd_z * 0.42,
                )
                self.sword_pivot.rotation = (8.0 - 18.0 * prog, facing_deg + sweep_yaw, 18.0)
            _set_enabled(self.slash_arc, True)
        elif is_two_handed:
            bob = math.sin(time_s * 3.0) * 0.025
            # Single two-handed weapon (Zweihander, Tundra Gothic Axe) held straight upright in front with both hands!
            self.sword_pivot.position = Vec3(
                px + fwd_x * 0.40,
                py + 0.84 + bob,
                pz + fwd_z * 0.40,
            )
            self.sword_pivot.rotation = (-88.0, facing_deg, 0.0)
            _set_enabled(self.slash_arc, False)
        elif is_staff:
            # Held upright at right hand (matching Fennick's planted staff carry) so the shaft never clips the ground
            bob = math.sin(time_s * 3.0) * 0.025
            self.sword_pivot.position = Vec3(
                px + right_x * 0.42 + fwd_x * 0.20,
                py + 0.74 + bob,
                pz + right_z * 0.42 + fwd_z * 0.20,
            )
            self.sword_pivot.rotation = (-84.0, facing_deg + 4.0, 0.0)
            _set_enabled(self.slash_arc, False)
        else:
            # Carried forward and angled gently upward at right hand so blades never clip the ground
            bob = math.sin(time_s * 3.0) * 0.025
            self.sword_pivot.position = Vec3(
                px + right_x * 0.42 + fwd_x * 0.18,
                py + 0.76 + bob,
                pz + right_z * 0.42 + fwd_z * 0.18,
            )
            self.sword_pivot.rotation = (-18.0, facing_deg + 10.0, 0.0)
            _set_enabled(self.slash_arc, False)

    def _apply_ko_weapon_drop(
        self,
        combat: CombatController,
        player: object,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
    ) -> None:
        """Knocked out: let go of the weapon(s) so they fall to the ground beside/in front of the body."""
        from core.ko_pose import blend_ko_weapon, ko_weapon_rest

        style = str(getattr(player, "ko_style", "") or "")
        elapsed = float(getattr(player, "ko_time", 0.0))
        rad = math.radians(facing_deg)
        right_x, right_z = math.cos(rad), -math.sin(rad)
        fwd_x, fwd_z = math.sin(rad), math.cos(rad)
        two_handed = bool(getattr(combat.weapon, "two_handed", False)) and not self._is_dual_wield_visual
        _set_enabled(self.slash_arc, False)
        _set_enabled(self.offhand_slash_arc, False)
        pivots = [(self.sword_pivot, 1.0)]
        if self._is_dual_wield_visual:
            pivots.append((self.offhand_pivot, -1.0))
        # Remember the in-hand pose at the moment of the collapse (the normal weapon update stops while KO'd).
        starts = getattr(self, "_ko_weapon_start", None)
        if starts is None:
            starts = {}
            for piv, _side in pivots:
                dx, dz = piv.x - px, piv.z - pz
                starts[piv] = (
                    (dx * right_x + dz * right_z, piv.y - py, dx * fwd_x + dz * fwd_z),
                    (piv.rotation_x, piv.rotation_y - facing_deg, piv.rotation_z),
                )
            self._ko_weapon_start = starts
        for piv, side in pivots:
            held_pos, held_rot = starts[piv]
            (lx, ly, lz), (pitch, yaw, roll) = blend_ko_weapon(
                held_pos, held_rot, ko_weapon_rest(style, side, two_handed), elapsed
            )
            piv.position = Vec3(
                px + right_x * lx + fwd_x * lz,
                py + ly,
                pz + right_z * lx + fwd_z * lz,
            )
            piv.rotation = (pitch, facing_deg + yaw, roll)

    def update_ko_weapon(
        self,
        combat: CombatController,
        player: object,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
    ) -> None:
        """Per-frame weapon drop while the player is knocked out (the full `update` is skipped during KO)."""
        if not (combat.is_weapon_visibly_drawn and self._equipped_weapon_id is not None):
            return
        self._detach_hand_pivots_to_world()
        self._apply_ko_weapon_drop(combat, player, px, py, pz, facing_deg)

    def update(
        self,
        dt: float,
        time_s: float,
        combat: CombatController,
        monsters: list[Monster],
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        show_sword: bool = True,
        show_ui: bool = True,
        show_health_bars: bool = False,
        first_person: bool = False,
        player_is_stopped: bool = False,
        player: object | None = None,
    ) -> None:
        """Sync every combat visual with the controller's state: weapon, creatures, projectiles, hazards, drops and popups."""
        # 1. Sync active zone monster visuals (avoid rebuilding set when monster list is unchanged!)
        if len(self._monster_visuals) > 0:
            active_ids = {m.id for m in monsters if not m.removed}
            if len(active_ids) != len(self._monster_visuals) or any(mid not in active_ids for mid in self._monster_visuals):
                stale = [mid for mid in self._monster_visuals if mid not in active_ids]
                for mid in stale:
                    self._evict_monster_visual(mid)

        for m in monsters:
            if m.removed:
                continue
            cull_r = 34.0 if m.species_id in _TINY_CRITTERS else 46.0  # isometric-only camera
            evict_r = 68.0 if m.species_id in _TINY_CRITTERS else 78.0
            if m.species_id in _GIANTS:
                cull_r, evict_r = 100.0, 130.0
            dx_m = m.x - px
            dz_m = m.z - pz
            dist2 = dx_m * dx_m + dz_m * dz_m
            in_vis_range = dist2 <= (cull_r * cull_r)
            if not in_vis_range:
                existing = self._monster_visuals.get(m.id)
                if existing is not None:
                    if dist2 > (evict_r * evict_r) and not m.is_player_ally:
                        self._evict_monster_visual(m.id)
                        continue
                    _set_enabled(existing.root, False)
                    if hasattr(existing, "shadow"):
                        _set_enabled(existing.shadow, False)
                    for le in getattr(existing, "_loot_entities", ()):
                        _set_enabled(le, False)
                    if hasattr(existing, "hp_bg"):
                        _set_enabled(existing.hp_bg, False)
                    if hasattr(existing, "hp_fill"):
                        _set_enabled(existing.hp_fill, False)
                    if hasattr(existing, "label_text"):
                        _set_enabled(existing.label_text, False)
                    if hasattr(existing, "bubble_bg"):
                        _set_enabled(existing.bubble_bg, False)
                    if hasattr(existing, "bubble_text"):
                        _set_enabled(existing.bubble_text, False)
                aura_bars = self._restorative_auras.get(m.id)
                if aura_bars is not None:
                    for bar in aura_bars:
                        _set_enabled(bar, False)
                clk_far = self._stop_clock_auras.get(m.id)
                if clk_far is not None:
                    _set_enabled(clk_far, False)
                for note in self._song_note_auras.get(m.id, ()):
                    _set_enabled(note, False)
                for gkey, gent in self._status_glyphs.items():
                    if gkey[0] == m.id:
                        _set_enabled(gent, False)
                continue
            existing_vis = self._monster_visuals.get(m.id)
            if existing_vis is None or getattr(existing_vis, "monster", None) is not m:
                if existing_vis is not None:
                    self._destroy_monster_visual(existing_vis)
                builder = MONSTER_VISUAL_BUILDERS.get(m.species_id, SkeletonVisual)
                mon_plate = make_plate()
                mon_plate.enabled = bool(self.ui_root.enabled)
                new_vis = builder(m, self.world_root, mon_plate)
                new_vis._name_plate = mon_plate
                if not m.is_mercenary and m.species_id not in (
                    "ectoplasm",
                    "loot_chest",
                    "machine_elf",
                    "candelabra_wraith",
                ):
                    from world.mesh_utils import batch_rig_static_bones

                    batch_rig_static_bones(new_vis)
                self._monster_visuals[m.id] = new_vis
            if m.alive and m.is_stopped:
                vis_time_s = self._frozen_monster_times.setdefault(m.id, time_s)
            else:
                self._frozen_monster_times.pop(m.id, None)
                vis_time_s = time_s
            m_vis = self._monster_visuals[m.id]
            if hasattr(m_vis, "_allow_speech_ui"):
                m_vis._allow_speech_ui = bool(show_ui)
            set_active_plate(getattr(m_vis, "_name_plate", None))
            m_vis.update(vis_time_s, px, pz, show_ui=(show_ui and show_health_bars))
            self._sync_revive_halo(m, m_vis, dt)
            if not m.alive and not m.removed:
                # Fallen bodies must rest ON the terrain (never clip through) until they disappear.
                _vis_root = getattr(m_vis, "root", None)
                _vis_piv = getattr(m_vis, "body_pivot", None)
                if _vis_root is not None and _vis_piv is not None:
                    rest_on_ground(_vis_root, _vis_piv)
            if m.is_dissipating:
                for ui_attr in ("hp_bg", "hp_fill", "label_text"):
                    ui_ent = getattr(m_vis, ui_attr, None)
                    if ui_ent is not None:
                        _set_enabled(ui_ent, False)
            _apply_errand_fade(m_vis, float(m.errand_fade), time_s)
            mat_s = float(m.summon_transition_scale)
            if (m.alive or m.is_dissipating) and mat_s < 0.999:
                m_vis._was_materializing = True
                m_vis.root.scale = (mat_s, mat_s, mat_s)
                sh_ent = getattr(m_vis, "shadow", None)
                if sh_ent is not None:
                    base_sh = getattr(m_vis, "_base_shadow_scale", None)
                    if base_sh is None:
                        base_sh = (float(sh_ent.scale_x), float(sh_ent.scale_y), float(sh_ent.scale_z))
                        m_vis._base_shadow_scale = base_sh
                    if abs(float(getattr(sh_ent, "rotation_x", 0.0))) > 45.0:
                        sh_ent.scale = (base_sh[0] * mat_s, base_sh[1] * mat_s, base_sh[2])
                    else:
                        sh_ent.scale = (base_sh[0] * mat_s, base_sh[1], base_sh[2] * mat_s)
            elif getattr(m_vis, "_was_materializing", False):
                m_vis._was_materializing = False
                m_vis.root.scale = (1.0, 1.0, 1.0)
                sh_ent = getattr(m_vis, "shadow", None)
                base_sh = getattr(m_vis, "_base_shadow_scale", None)
                if sh_ent is not None and base_sh is not None:
                    sh_ent.scale = base_sh
            self._sync_restorative_aura(m, vis_time_s)
            self._sync_ward_aura(m, vis_time_s)
            self._sync_fervor_aura(m, vis_time_s)
            self._sync_haste_aura(m, vis_time_s)
            self._sync_slow_aura(m, vis_time_s)
            self._sync_stop_clock_aura(m)
            self._sync_song_notes(m, m_vis, vis_time_s)
            self._sync_status_auras(m, vis_time_s)

        # 1b. Sync active magical projectiles
        active_bolts = {b.projectile_id: b for b in combat.projectiles if b.alive}
        stale_bolts = [bid for bid in self._bolt_visuals if bid not in active_bolts]
        for bid in stale_bolts:
            vis = self._bolt_visuals.pop(bid)
            if vis.spell_id == "adept_bolt":
                bx, by, bz = vis.last_pos
                # Snap illumination flash onto the player if struck nearby, otherwise at impact point
                if math.hypot(bx - px, bz - pz) <= 1.65:
                    self._bolt_flashes.append(_BoltFlashVisual(px, py, pz, self.world_root))
                else:
                    self._bolt_flashes.append(_BoltFlashVisual(bx, max(py, by - 0.8), bz, self.world_root))
            vis.destroy_all()
        for bid, bolt in active_bolts.items():
            if bid not in self._bolt_visuals:
                self._bolt_visuals[bid] = _MagicProjectileVisual(bolt, self.world_root)
            self._bolt_visuals[bid].sync(bolt, time_s)
        if self._bolt_flashes:
            self._bolt_flashes = [f for f in self._bolt_flashes if f.update(dt)]
        if self._nova_waves:
            for w in self._nova_waves:
                if getattr(w, "follows_player", False):
                    w.root.position = (px, py, pz)
            self._nova_waves = [w for w in self._nova_waves if w.update(dt)]

        # 1b-ii. Sync active ground hazards (e.g. Ink Blot's Adept's Void)
        active_hazards = {h.hazard_id: h for h in getattr(combat, "hazards", ()) if h.alive}
        stale_hazards = [hid for hid in self._hazard_visuals if hid not in active_hazards]
        for hid in stale_hazards:
            self._hazard_visuals.pop(hid).destroy_all()
        for hid, hz in active_hazards.items():
            if hid not in self._hazard_visuals:
                from assets.magic import SPELL_CATALOG

                style = str(getattr(SPELL_CATALOG.get(hz.spell_id), "aura_style", ""))
                vis_cls = _MistHazardVisual if hz.spell_id == "archmage_venom_mist" else (
                    _UmbralFieldVisual if style == "umbral_field" else
                    _ShieldWallVisual if style == "ward_wall" else
                    _FlameHazardVisual if style in ("flame_field", "flame_wall") else _VoidHazardVisual)
                self._hazard_visuals[hid] = vis_cls(hz, self.world_root)
            self._hazard_visuals[hid].sync(hz, time_s)

        # 1b-iii. Sync active channeled lightning beams (e.g. Overseer's Archmage's Chain Lightning)
        active_beams = {bm.beam_id: bm for bm in getattr(combat, "beams", ()) if bm.alive}
        stale_beams = [bid for bid in self._beam_visuals if bid not in active_beams]
        for bid in stale_beams:
            self._beam_visuals.pop(bid).destroy_all()
        for bid, bm in active_beams.items():
            if bid not in self._beam_visuals:
                self._beam_visuals[bid] = _ChainLightningVisual(bm, self.world_root)
            self._beam_visuals[bid].sync(bm, time_s)

        # 1c. Sync active bouncing currency drops
        active_coins = {c.drop_id: c for c in combat.coin_drops if c.alive}
        stale_coins = [cid for cid in self._coin_visuals if cid not in active_coins]
        for cid in stale_coins:
            self._coin_visuals.pop(cid).destroy_all()
        for cid, coin in active_coins.items():
            if cid not in self._coin_visuals:
                self._coin_visuals[cid] = _CoinDropVisual(coin, self.world_root)
            self._coin_visuals[cid].sync(coin, time_s)

        # 1d. Sync real tomb-chest ground item drops & floating tethered stat callout pane
        active_drops = {d.drop_id: d for d in getattr(combat, "item_drops", ()) if not d.picked_up}
        stale_drops = [did for did in self._item_drop_visuals if did not in active_drops]
        for did in stale_drops:
            self._item_drop_visuals.pop(did).destroy_all()
        for did, drop in active_drops.items():
            if did not in self._item_drop_visuals:
                self._item_drop_visuals[did] = _WorldItemDropVisual(drop, self.world_root)
            self._item_drop_visuals[did].sync(drop, time_s)
        near_drop = combat.find_nearest_ground_item(px, pz) if hasattr(combat, "find_nearest_ground_item") else None
        self._ground_item_callout.update(near_drop, show_ui=show_ui)

        # 2. Update Player's 3D Equipped Weapon & Slash Arc (hidden when unarmed or sheathed!)
        has_wpn = bool(getattr(combat, "has_weapon_equipped", True))
        target_wpn_id = combat.weapon.id if (has_wpn and combat.weapon is not None) else None
        if target_wpn_id != self._equipped_weapon_id:
            self.set_equipped_weapon(target_wpn_id)

        wave_2h_stow_t: float | None = None
        if (
            has_wpn
            and self._equipped_weapon_id is not None
            and player is not None
            and getattr(player, "active_emote", None) == "wave"
            and bool(getattr(player, "grounded", False))
            and bool(getattr(player, "wave_two_handed_sequence", False))
        ):
            from core.chat_commands import compute_two_handed_wave_state

            w_phase, w_prog, _, _ = compute_two_handed_wave_state(float(getattr(player, "emote_timer", 0.0)))
            if w_phase == "sheath":
                wave_2h_stow_t = w_prog
            elif w_phase == "unsheath":
                wave_2h_stow_t = 1.0 - w_prog

        effective_show = bool((show_sword or wave_2h_stow_t is not None) and has_wpn and self._equipped_weapon_id is not None)
        _set_enabled(self.sword_pivot, effective_show)
        _set_enabled(self.offhand_pivot, effective_show and self._is_dual_wield_visual and wave_2h_stow_t is None)
        if not effective_show:
            self._detach_hand_pivots_to_world()
            _set_enabled(self.slash_arc, False)
            _set_enabled(self.offhand_slash_arc, False)
        if player_is_stopped:
            if self._frozen_player_time is None:
                self._frozen_player_time = time_s
            p_time_s = self._frozen_player_time
            p_dt = 0.0
        else:
            self._frozen_player_time = None
            p_time_s = time_s
            p_dt = dt
        if player is not None and hasattr(player, "thrust_t"):
            player.thrust_t = 0.0  # re-armed each frame by `_update_third_person_sword` while a thrust plays
        if not (player is not None and getattr(player, "ko_style", "")):
            self._ko_weapon_start = None
        if effective_show:
            if wave_2h_stow_t is not None:
                self._update_third_person_two_handed_stow(wave_2h_stow_t, px, py, pz, facing_deg)
            else:
                self._update_third_person_sword(p_time_s, combat, px, py, pz, facing_deg, player=player)
                if player is not None and getattr(player, "ko_style", ""):
                    self._apply_ko_weapon_drop(combat, player, px, py, pz, facing_deg)

            if self._weapon_tip_fx is not None:
                swing_prog = max(0.0, min(1.0, float(getattr(combat, "swing_progress", 0.0))))
                cast_t = math.sin(swing_prog * math.pi) if getattr(combat, "is_swinging", False) else 0.0
                animate_staff_tip_fx(self._weapon_tip_fx, p_time_s, cast_t=cast_t)

        # 3. Impact spark burst
        if self._spark_timer > 0.0:
            self._spark_timer = max(0.0, self._spark_timer - dt)
            t_s = 1.0 - (self._spark_timer / 0.28)
            for i, sp in enumerate(self._sparks):
                _set_enabled(sp, True)
                ang = i * (2.0 * math.pi / len(self._sparks)) + 0.3
                sp.position = Vec3(
                    self._spark_origin.x + math.cos(ang) * (0.2 + t_s * 0.95),
                    self._spark_origin.y + 0.3 + t_s * 0.65 - t_s * t_s * 0.5,
                    self._spark_origin.z + math.sin(ang) * (0.2 + t_s * 0.95),
                )
        else:
            for sp in self._sparks:
                _set_enabled(sp, False)

        # 4. Update floating screen-space damage popups
        alive_popups: list[_DamagePopup] = []
        for pop in self._popups:
            pop.age += dt
            if pop.age >= pop.duration:
                destroy(pop.text_entity)
                continue
            wp = Vec3(pop.world_pos.x, pop.world_pos.y + pop.age * 1.15, pop.world_pos.z)
            p2d = _world_to_ui(wp) if show_ui else None
            if p2d is None:
                _set_enabled(pop.text_entity, False)
            else:
                _set_enabled(pop.text_entity, True)
                pop.text_entity.position = p2d
            alive_popups.append(pop)
        self._popups = alive_popups

    def _sync_restorative_aura(self, m: Monster, time_s: float) -> None:
        """Render lightweight orbiting vertical bars for Heal (blue), Regen (green), and Bless (light blue)."""
        if not m.alive:
            mode = ""
        elif m.is_heal_flashing:
            mode = "heal"
        elif m.is_enraged:
            mode = "enrage"
        elif m.is_regenerating:
            mode = "regen"
        elif m.is_blessed:
            mode = "bless"
        else:
            mode = ""

        bars = self._restorative_auras.get(m.id)
        if not mode:
            if bars is not None:
                for bar in bars:
                    _set_enabled(bar, False)
            return

        if bars is None:
            bars = [
                Entity(
                    parent=self.world_root,
                    model="cube",
                    scale=(0.10, 0.36, 0.10),
                    shader=unlit_shader,
                    unlit=True,
                    enabled=False,
                )
                for _ in range(6)
            ]
            self._restorative_auras[m.id] = bars
            self._restorative_aura_mode[m.id] = ""

        if self._restorative_aura_mode.get(m.id) != mode:
            self._restorative_aura_mode[m.id] = mode
            if mode == "heal":
                c1, c2 = color.rgba32(56, 144, 255, 224), color.rgba32(178, 224, 255, 238)
            elif mode == "enrage":
                c1, c2 = color.rgba32(236, 48, 44, 228), color.rgba32(255, 168, 128, 240)
            elif mode == "regen":
                c1, c2 = color.rgba32(74, 224, 122, 220), color.rgba32(194, 255, 210, 236)
            else:  # bless (lighter shade of blue)
                c1, c2 = color.rgba32(136, 212, 255, 214), color.rgba32(226, 246, 255, 232)
            for i, bar in enumerate(bars):
                style_orbit_bar(bar, mode, i)
                bar.color = c1 if i % 2 == 0 else c2

        rad = max(0.76, float(m.collision_radius) + 0.36)
        for i, bar in enumerate(bars):
            _set_enabled(bar, True)
            pose_orbit_bar(bar, mode, i, len(bars), m.x, m.y, m.z, time_s, rad)

    def _sync_song_notes(self, m: Monster, vis: object, time_s: float) -> None:
        """Flutter two Bardic Song notes above any living party ally under a Song (Lirael's own rig draws hers itself)."""
        notes = self._song_note_auras.get(m.id)
        singing = bool(m.alive and m.active_song_id and not getattr(vis, "_song_notes", None))
        if not singing:
            if notes is not None:
                for note in notes:
                    _set_enabled(note, False)
            return
        if notes is None:
            notes = []
            for idx in range(2):
                col = color.rgb32(252, 224, 96) if idx == 0 else color.rgb32(142, 232, 255)
                root = Entity(parent=self.world_root, enabled=False)
                Entity(parent=root, model="cube", scale=(0.075, 0.060, 0.035), color=col, shader=unlit_shader, unlit=True)
                Entity(parent=root, model="cube", position=(0.030, 0.085, 0.0), scale=(0.022, 0.16, 0.025), color=col, shader=unlit_shader, unlit=True)
                notes.append(root)
            self._song_note_auras[m.id] = notes
        rad = max(0.42, float(m.collision_radius))
        top = 1.88 + max(0.0, rad - 0.44) * 2.4  # larger bodies (gargoyle, bear) lift the notes above their heads
        phase = (zlib.crc32(str(m.id).encode("utf-8")) % 97) * 0.07
        for idx, note in enumerate(notes):
            cycle = (time_s * 0.45 + phase + idx * 0.5) % 2.2
            if cycle >= 1.1:
                _set_enabled(note, False)
                continue
            t = cycle / 1.1
            side = (-0.26 if idx == 0 else 0.26) * (rad / 0.44)
            _set_enabled(note, True)
            note.position = (
                m.x + side + math.sin(t * math.pi * 2.0) * 0.10,
                m.y + top + t * 0.52,
                m.z + math.cos(t * math.pi * 2.0) * 0.08,
            )
            note.rotation_y = time_s * 70.0 + idx * 90.0

    def _sync_ward_aura(self, m: Monster, time_s: float) -> None:
        """Render rising ward rings on monsters protected by Shadow Ward (violet), Water Ward/Water Walking (azure), or Fire Ward (crimson)."""
        is_shadow = bool(m.alive and m.is_shadow_warded)
        is_water = bool(m.alive and (m.is_water_warded or m.is_water_walking))
        is_fire = bool(m.alive and m.is_fire_warded)
        active = is_shadow or is_water or is_fire
        rings = self._ward_ring_auras.get(m.id)
        if not active:
            if rings is not None:
                for ring in rings:
                    _set_enabled(ring, False)
            return

        if rings is None:
            rings = [
                Entity(
                    parent=self.world_root,
                    model=make_rising_ring_mesh(),
                    color=color.rgba32(98, 28, 168, 210),
                    shader=unlit_shader,
                    unlit=True,
                    double_sided=True,
                    enabled=False,
                )
                for _ in range(2)
            ]
            self._ward_ring_auras[m.id] = rings

        n_show = 2 if is_shadow else 1
        if is_shadow:
            c_base, c_hi = (98, 28, 168), (168, 96, 224)
        elif is_water:
            c_base, c_hi = (56, 148, 244), (186, 232, 255)
        else:  # fire ward
            c_base, c_hi = (236, 68, 52), (255, 192, 148)
        for i, ring in enumerate(rings):
            if i >= n_show:
                _set_enabled(ring, False)
                continue
            _set_enabled(ring, True)
            p = (time_s * 0.56 + i * 0.5) % 1.0
            pose_rising_ring(ring, i, p, m.x, m.y, m.z, time_s, c_base, c_hi)

    def _sync_fervor_aura(self, m: Monster, time_s: float) -> None:
        """Render a glowing crimson-red cross hovering above the head of a monster inspired by Adept's Fervor."""
        active = bool(m.alive and m.is_fervor_inspired)
        cross = self._fervor_cross_auras.get(m.id)
        if not active:
            if cross is not None:
                _set_enabled(cross, False)
            return

        if cross is None:
            cross = build_fervor_cross(self.world_root)
            self._fervor_cross_auras[m.id] = cross

        _set_enabled(cross, True)
        pose_fervor_cross(cross, m.x, m.y, m.z, time_s)

    def _sync_haste_aura(self, m: Monster, time_s: float) -> None:
        """Render 4 crisp geometric upward-pointing cyan arrows rising briskly on hasted monsters."""
        active = bool(m.alive and m.is_hasted)
        hroot = self._haste_arrow_auras.get(m.id)
        if not active:
            if hroot is not None:
                _set_enabled(hroot, False)
            return

        if hroot is None:
            hroot = Entity(parent=self.world_root, enabled=False)
            rad = max(0.76, float(m.collision_radius) + 0.34)
            for ax, az, rot_y in ((rad, 0.0, 90), (-rad, 0.0, -90), (0.0, rad, 0), (0.0, -rad, 180)):
                ar = Entity(parent=hroot, position=(ax, 0.0, az), rotation=(0, rot_y, 0))
                build_arrow_glyph(
                    ar,
                    pointing_up=True,
                    colors=((64, 232, 255, 240), (64, 232, 255, 240), (142, 244, 255, 244), (214, 252, 255, 248)),
                )
            self._haste_arrow_auras[m.id] = hroot

        _set_enabled(hroot, True)
        # Brisk upward cycle (0.58 cycles/sec — ~2.6x faster than Slow's 0.22)
        p = (time_s * 0.58) % 1.0
        hroot.position = (m.x, m.y + 0.22 + p * 1.48, m.z)
        hroot.rotation_y = time_s * 42.0

    def _sync_slow_aura(self, m: Monster, time_s: float) -> None:
        """Render 4 crisp geometric downward-pointing orange arrows descending on slowed monsters (matching player Slow)."""
        active = bool(m.alive and m.is_slowed)
        entry = self._slow_arrow_auras.get(m.id)
        if not active:
            if entry is not None:
                _set_enabled(entry[0], False)
            return

        if entry is None:
            sroot = Entity(parent=self.world_root, enabled=False)
            rad = max(0.76, float(m.collision_radius) + 0.34)
            parts_groups: list[list[Entity]] = []
            for ax, az, rot_y in ((rad, 0.0, 90), (-rad, 0.0, -90), (0.0, rad, 0), (0.0, -rad, 180)):
                ar = Entity(parent=sroot, position=(ax, 0.0, az), rotation=(0, rot_y, 0))
                parts_groups.append(build_arrow_glyph(ar, pointing_up=False))
            entry = (sroot, parts_groups)
            self._slow_arrow_auras[m.id] = entry

        sroot, parts_groups = entry
        _set_enabled(sroot, True)
        p = (time_s * 0.22) % 1.0
        ay = m.y + 1.92 - p * 1.72
        if p < 0.16:
            fade = p / 0.16
        elif p > 0.64:
            fade = max(0.0, (1.0 - p) / 0.36)
        else:
            fade = 1.0
        c_arrow = color.rgba32(255, 148, 48, int(round(228 * fade)))
        sroot.position = (m.x, ay, m.z)
        for pts in parts_groups:
            for pt in pts:
                pt.color = c_arrow

    _STATUS_GLYPH_ATTRS: tuple[tuple[str, str], ...] = (
        ("poison", "is_poisoned"), ("frailty", "is_frail"), ("silence", "is_silenced"),
        ("sleep", "is_asleep"), ("dread", "is_dreading"), ("charm", "is_charmed"),
    )

    def _sync_status_auras(self, m: Monster, time_s: float) -> None:
        """Poison bubbles, frailty shards, silence seal, sleep Zs, dread eyes and charm hearts over afflicted monsters."""
        hy = float(m.overhead_fx_height)
        for kind, attr in self._STATUS_GLYPH_ATTRS:
            key = (m.id, kind)
            glyph = self._status_glyphs.get(key)
            if not bool(m.alive and getattr(m, attr, False)):
                if glyph is not None:
                    _set_enabled(glyph, False)
                continue
            if glyph is None:
                glyph = build_status_glyph(kind, self.world_root)
                self._status_glyphs[key] = glyph
            _set_enabled(glyph, True)
            pose_status_glyph(glyph, m.x, m.y, m.z, time_s, head_y=hy)

    def _sync_stop_clock_aura(self, m: Monster) -> None:
        """Suspend a completely frozen white-and-black analog clock above a stopped target's head."""
        active = bool(m.alive and float(m.stop_timer) > 0.0)  # Lullaby shows Zs instead of the clock
        clk = self._stop_clock_auras.get(m.id)
        if not active:
            if clk is not None:
                _set_enabled(clk, False)
            return

        if clk is None:
            clk = build_frozen_analog_clock(self.world_root)
            self._stop_clock_auras[m.id] = clk

        _set_enabled(clk, True)
        hy = float(m.overhead_fx_height)
        clk.position = (m.x, m.y + hy, m.z)
        clk.rotation = (0.0, 0.0, 0.0)
