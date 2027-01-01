"""Breakable dungeon LootChest 3D rig, floor loot item entity builder, and FlameTotem 3D tiki rig."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import LootChest, LootDropItem
from assets.monsters.base import Monster
from assets.monsters.visuals._common import _set_enabled, _plate_layer, _world_to_plate


def _create_loot_item_entity(item: LootDropItem, parent: Entity) -> Entity:
    """Build a crisp, distinctive 3D blocky treasure drop (sword, gold bar, jewel, chalice, or relic)."""
    root = Entity(parent=parent, position=(item.x, item.y, item.z))

    def box(pos, sc, rgb, rot=(0, 0, 0), emissive=False) -> Entity:
        return Entity(
            parent=root,
            model="cube",
            position=pos,
            scale=sc,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    k = item.kind
    if k == "sword":
        # Gleaming dropped short sword / dagger
        box((0.0, 0.0, -0.18), (0.05, 0.05, 0.18), (118, 72, 42))
        box((0.0, 0.0, -0.06), (0.24, 0.06, 0.06), (248, 202, 62), emissive=True)
        box((0.0, 0.0, 0.22), (0.09, 0.035, 0.50), (222, 236, 252), emissive=True)
    elif k == "gold":
        # Stacked gleaming gold ingots & coins
        box((0.0, 0.0, 0.0), (0.30, 0.12, 0.18), (252, 204, 54), emissive=True)
        box((0.08, 0.10, 0.04), (0.24, 0.10, 0.15), (255, 228, 98), rot=(0, 22, 0), emissive=True)
    elif k in ("ruby", "emerald", "sapphire", "amethyst"):
        gem_cols = {
            "ruby": ((248, 62, 78), (255, 146, 158)),
            "emerald": ((56, 232, 128), (146, 255, 188)),
            "sapphire": ((68, 174, 255), (156, 226, 255)),
            "amethyst": ((204, 96, 252), (238, 168, 255)),
        }
        c_main, c_hi = gem_cols[k]
        box((0.0, 0.04, 0.0), (0.20, 0.20, 0.20), c_main, rot=(35, 45, 35), emissive=True)
        box((0.0, 0.10, 0.0), (0.11, 0.11, 0.11), c_hi, rot=(0, 45, 0), emissive=True)
    elif k == "compass":
        # Gleaming golden-cyan ancient Tomb Compass
        box((0.0, 0.04, 0.0), (0.28, 0.08, 0.28), (248, 202, 62), rot=(0, 45, 0), emissive=True)
        box((0.0, 0.09, 0.0), (0.20, 0.04, 0.20), (34, 48, 68), rot=(0, 45, 0))
        box((0.0, 0.12, 0.04), (0.05, 0.04, 0.16), (255, 76, 68), emissive=True)
    elif k == "chalice":
        # Ancient golden temple goblet
        box((0.0, -0.04, 0.0), (0.18, 0.06, 0.18), (226, 174, 48))
        box((0.0, 0.06, 0.0), (0.07, 0.16, 0.07), (242, 192, 56))
        box((0.0, 0.18, 0.0), (0.22, 0.16, 0.22), (255, 218, 78), emissive=True)
    else:
        # Glowing ancient sun-relic orb
        box((0.0, 0.06, 0.0), (0.22, 0.22, 0.22), (255, 178, 56), rot=(25, 30, 15), emissive=True)
        box((0.0, 0.06, 0.0), (0.30, 0.06, 0.30), (255, 234, 126), rot=(0, 45, 0), emissive=True)

    return root


class LootChestVisual:
    """3D riveted metal treasure chest that bursts open with bouncing 3D loot when shattered."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        """Build the Loot Chest rig under `world_root`, with its ground shadow, nameplate."""
        self.monster = monster
        self.world_root = world_root
        self.root = Entity(parent=world_root, position=(monster.x, monster.y, monster.z), rotation_y=monster.facing_deg)

        iron_dark = (68, 76, 92)
        iron_mid = (98, 110, 128)
        steel_band = (164, 178, 198)
        gold_lock = (252, 206, 62)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
            return Entity(
                parent=par or self.root,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        # Lower riveted metal chest body
        part((0.0, 0.30, 0.0), (1.16, 0.56, 0.74), iron_dark)
        # Steel trim bands & corner brackets
        for bx in (-0.48, 0.0, 0.48):
            part((bx, 0.315, 0.0), (0.12, 0.57, 0.78), steel_band)
        part((0.0, 0.05, 0.0), (1.22, 0.10, 0.81), iron_mid)
        # Iron side handles
        part((-0.62, 0.34, 0.0), (0.08, 0.14, 0.24), steel_band)
        part((0.62, 0.34, 0.0), (0.08, 0.14, 0.24), steel_band)
        # Warm golden treasure glow inside open chest (visible once lid pops!)
        self.inner_glow = part((0.0, 0.46, 0.0), (0.96, 0.14, 0.56), (255, 214, 76), emissive=True)
        self.inner_glow.enabled = False

        # Hinged metal lid pivot (at rear top edge -Z so it swings cleanly backward open!)
        self.lid_pivot = Entity(parent=self.root, position=(0.0, 0.60, -0.36))
        part((0.0, 0.14, 0.36), (1.20, 0.26, 0.78), iron_mid, par=self.lid_pivot)
        part((0.0, 0.28, 0.36), (1.06, 0.14, 0.58), iron_dark, par=self.lid_pivot)
        for bx in (-0.48, 0.0, 0.48):
            part((bx, 0.19, 0.36), (0.13, 0.34, 0.82), steel_band, par=self.lid_pivot)
        # Gleaming golden front lock clasp
        part((0.0, 0.04, 0.78), (0.24, 0.26, 0.08), gold_lock, par=self.lid_pivot, emissive=True)

        # Heavy rune-warded 3D padlock (proud in +Z by >= 0.020u so zero coplanar faces with clasp/lid)
        self.padlock_group = Entity(parent=self.lid_pivot)
        padlock_iron = (44, 38, 56)
        padlock_shackle = (232, 184, 62)
        padlock_rune = (196, 98, 255)
        part((0.0, -0.08, 0.87), (0.22, 0.22, 0.06), padlock_iron, par=self.padlock_group)
        part((0.0, -0.08, 0.90), (0.08, 0.10, 0.04), padlock_rune, par=self.padlock_group, emissive=True)
        part((-0.065, 0.07, 0.87), (0.036, 0.10, 0.036), padlock_shackle, par=self.padlock_group)
        part((0.065, 0.07, 0.87), (0.036, 0.10, 0.036), padlock_shackle, par=self.padlock_group)
        part((0.0, 0.138, 0.87), (0.166, 0.036, 0.036), padlock_shackle, par=self.padlock_group)
        _set_enabled(self.padlock_group, bool(getattr(monster, "is_locked", False)))

        # Ground shadow
        self.shadow = Entity(
            parent=world_root,
            model="cube",
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(1.32, 0.03, 0.92),
            color=color.rgba32(12, 14, 22, 115),
            shader=unlit_shader,
            unlit=True,
        )

        # Overhead gold/amber label when intact
        is_compass = isinstance(monster, LootChest) and monster.special_item == "tomb_compass"
        is_locked = bool(getattr(monster, "is_locked", False))
        if is_locked:
            lbl_txt = "Locked Loot Chest  [Press F]"
            lbl_col = color.rgb32(255, 184, 112)
        elif is_compass:
            lbl_txt = "Compass Chest  [Attack to Open]"
            lbl_col = color.rgb32(148, 242, 255)
        else:
            lbl_txt = "Metal Loot Chest  [Attack to Break]"
            lbl_col = color.rgb32(255, 226, 118)
        self.label_text = _plate_layer(
            Text(
                parent=ui_root,
                text=lbl_txt,
                origin=(0, 0),
                scale=0.62,
                color=lbl_col,
                use_tags=False,
                enabled=False,
            ),
            8,
        )

        self._loot_entities: list[Entity] = []

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.label_text)
        for le in self._loot_entities:
            destroy(le)
        self._loot_entities.clear()

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        _set_enabled(self.root, True)
        _set_enabled(self.shadow, True)
        if not m.alive:
            # Blast lid wide open, drop padlock, and reveal inner golden glow!
            self.root.rotation_z = 0.0
            _set_enabled(self.padlock_group, False)
            t_open = min(1.0, m.death_timer / 0.22)
            self.lid_pivot.rotation_x = -112.0 * t_open
            _set_enabled(self.inner_glow, True)
            _set_enabled(self.label_text, False)

            if isinstance(m, LootChest):
                # Lazily spawn 3D treasure entities for every dropped LootDropItem
                if len(self._loot_entities) < len(m.dropped_loot):
                    for item in m.dropped_loot[len(self._loot_entities):]:
                        self._loot_entities.append(_create_loot_item_entity(item, self.world_root))
                # Sync bouncing physics & gentle gleaming idle hover/spin on floor!
                for item, ent in zip(m.dropped_loot, self._loot_entities):
                    _set_enabled(ent, True)
                    if item.landed:
                        ent.position = (item.x, item.y + math.sin(time_s * 3.2 + item.x) * 0.04, item.z)
                        ent.rotation_y = time_s * 72.0 + item.spin_speed
                    else:
                        ent.position = (item.x, item.y, item.z)
                        ent.rotation_y = m.death_timer * item.spin_speed * 2.0
                        ent.rotation_x = m.death_timer * item.spin_speed
            return

        # Intact chest: sync padlock state, clink shudder on blocked strike, and nearby label
        is_locked_now = bool(getattr(m, "is_locked", False))
        _set_enabled(self.padlock_group, is_locked_now)
        clink_t = float(getattr(m, "locked_clink_timer", 0.0))
        self.root.rotation_z = math.sin(clink_t * 65.0) * 4.5 if clink_t > 0.0 else 0.0

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if not show_ui or dist2 > (18.0 * 18.0):
            _set_enabled(self.label_text, False)
            return
        pos_ui = _world_to_plate(Vec3(m.x, m.y + 1.38, m.z))
        if pos_ui is None:
            _set_enabled(self.label_text, False)
        else:
            _set_enabled(self.label_text, True)
            self.label_text.position = pos_ui


class FlameTotemVisual:
    """3D carved wooden jungle tiki totem with tribal paint, glowing eyes/mouth, and a flickering flame crown."""

    def __init__(self, monster: Monster, world_root: Entity, ui_root: Entity) -> None:
        self.monster = monster
        self.world_root = world_root
        self.root = Entity(
            parent=world_root,
            position=(monster.x, monster.y, monster.z),
            rotation_y=monster.facing_deg,
        )
        self.body = Entity(parent=self.root)
        self._parts: list[tuple[Entity, tuple[int, int, int]]] = []
        self._was_flashing: bool = False
        self._last_label: str = ""

        # Jungle wood & tribal paint palette
        wood_dark = (78, 46, 26)
        wood_mid = (118, 72, 38)
        wood_warm = (146, 92, 48)
        wood_light = (176, 118, 66)
        jungle_deep = (34, 96, 48)
        jungle_leaf = (62, 148, 64)
        jungle_teal = (36, 166, 154)
        paint_red = (206, 52, 42)
        paint_ochre = (238, 178, 52)
        ivory_fang = (242, 232, 206)
        socket_dark = (34, 18, 14)
        ember_orange = (252, 118, 28)
        ember_gold = (255, 214, 68)
        ember_core = (255, 244, 168)

        def part(pos, sc, rgb, par=None, emissive=False, rot=(0, 0, 0)) -> Entity:
            ent = Entity(
                parent=par or self.body,
                model="cube",
                position=pos,
                scale=sc,
                rotation=rot,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )
            if not emissive:
                self._parts.append((ent, rgb))
            return ent

        # Base carved plinth & jungle fern fronds around the foot
        part((0.0, 0.08, 0.0), (0.64, 0.16, 0.60), wood_dark)
        part((0.0, 0.20, 0.0), (0.54, 0.10, 0.50), jungle_deep)
        for ang, lx, lz in ((28, -0.34, 0.26), (-28, 0.34, 0.26), (152, -0.34, -0.26), (-152, 0.34, -0.26)):
            part((lx, 0.24, lz), (0.14, 0.05, 0.34), jungle_leaf, rot=(-24, ang, 0))

        # Lower carved wooden trunk + tribal painted bands
        part((0.0, 0.54, 0.0), (0.46, 0.60, 0.42), wood_mid)
        part((0.0, 0.34, 0.0), (0.52, 0.08, 0.48), jungle_teal)
        part((0.0, 0.56, 0.0), (0.50, 0.09, 0.46), paint_red)
        part((0.0, 0.56, 0.245), (0.26, 0.05, 0.04), paint_ochre)
        part((0.0, 0.74, 0.0), (0.52, 0.07, 0.48), jungle_teal)

        # Main carved Tiki Mask head block
        part((0.0, 1.18, 0.0), (0.56, 0.72, 0.48), wood_warm)

        # Side carved wooden ear-fins with jungle markings
        for sx in (-1.0, 1.0):
            part((sx * 0.34, 1.18, -0.02), (0.12, 0.48, 0.18), wood_dark)
            part((sx * 0.36, 1.28, 0.02), (0.10, 0.10, 0.14), jungle_teal)
            part((sx * 0.36, 1.08, 0.02), (0.10, 0.10, 0.14), paint_ochre)

        # Heavy furrowed carved brow & tribal forehead stripe
        part((0.0, 1.46, 0.27), (0.60, 0.13, 0.10), wood_dark)
        part((0.0, 1.54, 0.25), (0.52, 0.06, 0.08), paint_ochre)
        part((0.0, 1.47, 0.33), (0.14, 0.07, 0.04), paint_red)

        # Recessed dark sockets + glowing ember tiki eyes (proud of head front z=0.24)
        self._eye_glows: list[Entity] = []
        for sx in (-1.0, 1.0):
            part((sx * 0.14, 1.32, 0.258), (0.16, 0.11, 0.04), socket_dark, rot=(0, 0, sx * -10))
            eye = part((sx * 0.14, 1.32, 0.285), (0.10, 0.065, 0.03), ember_gold, emissive=True, rot=(0, 0, sx * -10))
            self._eye_glows.append(eye)

        # Broad carved tiki nose + nostrils
        part((0.0, 1.19, 0.275), (0.11, 0.20, 0.09), wood_light)
        part((0.0, 1.08, 0.295), (0.19, 0.07, 0.07), wood_dark)

        # Wide fierce carved tiki mouth with fiery maw & ivory fangs
        part((0.0, 0.96, 0.258), (0.40, 0.18, 0.045), socket_dark)
        self.mouth_glow = part((0.0, 0.96, 0.284), (0.31, 0.10, 0.03), ember_orange, emissive=True)
        for fx in (-0.11, 0.11):
            part((fx, 1.01, 0.302), (0.045, 0.055, 0.03), ivory_fang)
            part((fx * 0.65, 0.91, 0.302), (0.04, 0.05, 0.03), ivory_fang)

        # Crown headdress & fire-bowl
        part((0.0, 1.59, 0.0), (0.62, 0.12, 0.54), wood_dark)
        for sx in (-1.0, 1.0):
            part((sx * 0.26, 1.72, -0.06), (0.12, 0.24, 0.08), jungle_leaf, rot=(0, 0, sx * -18))
            part((sx * 0.14, 1.76, -0.14), (0.10, 0.26, 0.08), paint_red, rot=(-12, 0, sx * -8))
        part((0.0, 1.68, 0.0), (0.38, 0.08, 0.34), paint_red, emissive=True)

        # Animated 3-tier flickering flame plume atop the totem
        self.flame_outer = part((0.0, 1.84, 0.0), (0.28, 0.28, 0.28), ember_orange, emissive=True, rot=(0, 45, 0))
        self.flame_mid = part((0.0, 1.96, 0.0), (0.18, 0.24, 0.18), ember_gold, emissive=True, rot=(0, 22, 0))
        self.flame_core = part((0.0, 2.04, 0.0), (0.10, 0.14, 0.10), ember_core, emissive=True, rot=(0, 0, 0))

        self.shadow = Entity(
            parent=world_root,
            model="quad",
            rotation_x=90,
            position=(monster.x, monster.y + 0.03, monster.z),
            scale=(0.86, 0.86, 1.0),
            color=color.rgba(10, 8, 6, 130),
            unlit=True,
        )

        # Ally HP bar & nameplate
        self.hp_bg = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.11, 0.011, 1.0), color=color.rgba(18, 16, 14, 210), enabled=False),
            7,
        )
        self.hp_fill = _plate_layer(
            Entity(parent=ui_root, model="quad", scale=(0.11, 0.011, 1.0), color=color.rgb32(252, 164, 58), enabled=False),
            8,
        )
        self.label_text = _plate_layer(
            Text(
                parent=ui_root,
                text="",
                origin=(0, 0),
                scale=0.58,
                color=color.rgb32(255, 214, 118),
                use_tags=False,
                enabled=False,
            ),
            9,
        )

    def destroy_all(self) -> None:
        destroy(self.root)
        destroy(self.shadow)
        destroy(self.hp_bg)
        destroy(self.hp_fill)
        destroy(self.label_text)

    def update(self, time_s: float, px: float, pz: float, show_ui: bool) -> None:
        m = self.monster
        if m.removed:
            for ent in (self.root, self.shadow, self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        _set_enabled(self.root, True)
        _set_enabled(self.shadow, m.alive and not m.is_dissipating)
        self.root.position = (m.x, m.y, m.z)
        self.root.rotation_y = m.facing_deg
        self.shadow.position = (m.x, m.y + 0.03, m.z)

        s_scale = max(0.05, float(getattr(m, "summon_scale", 1.0)))
        self.root.scale = (s_scale, s_scale, s_scale)

        if not m.alive and not m.is_dissipating:
            fall = min(1.0, m.death_timer / 0.35)
            self.body.rotation_z = 82.0 * fall
            self.body.y = -0.14 * fall
            for ent in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
            return

        # Subtle cast recoil & flickering flame animation
        cast_t = float(getattr(m, "cast_anim_timer", 0.0))
        flare = min(1.0, cast_t / 0.35)
        self.body.rotation_x = -8.0 * flare
        self.body.rotation_z = 0.0
        self.body.y = 0.0

        flicker = math.sin(time_s * 11.0 + m.x * 2.1) * 0.06
        flicker2 = math.cos(time_s * 15.0 + m.z * 1.7) * 0.05
        f_boost = 1.0 + 0.45 * flare
        self.flame_outer.scale = (0.28 * f_boost, (0.28 + flicker) * f_boost, 0.28 * f_boost)
        self.flame_outer.rotation_y = (time_s * 65.0) % 360.0
        self.flame_mid.scale = (0.18 * f_boost, (0.24 + flicker2) * f_boost, 0.18 * f_boost)
        self.flame_mid.rotation_y = (-time_s * 95.0) % 360.0
        self.flame_core.scale = (0.10 * f_boost, (0.14 - flicker) * f_boost, 0.10 * f_boost)
        self.mouth_glow.scale = (0.31, 0.10 + 0.04 * flare, 0.03)

        flashing = m.hit_flash_timer > 0.0
        if flashing != self._was_flashing:
            self._was_flashing = flashing
            for ent, rgb in self._parts:
                ent.color = color.rgb32(255, 160, 140) if flashing else color.rgb32(*rgb)

        dist2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        ui_pos = _world_to_plate(Vec3(m.x, m.y + 2.38, m.z)) if (show_ui and not m.is_dissipating) else None
        if ui_pos is not None and dist2 <= (28.0 * 28.0):
            ux, uy = ui_pos
            ratio = max(0.0, min(1.0, m.hp / max(1, m.max_hp)))
            self.hp_bg.position = (ux, uy, 0.0)
            self.hp_fill.scale_x = 0.11 * ratio
            self.hp_fill.position = (ux - 0.055 * (1.0 - ratio), uy, 0.0)
            self.label_text.position = (ux, uy + 0.020, 0.0)
            lbl = f"{m.name} [{m.hp}/{m.max_hp}]"
            if self._last_label != lbl:
                self._last_label = lbl
                self.label_text.text = lbl
            for ent in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, True)
        else:
            for ent in (self.hp_bg, self.hp_fill, self.label_text):
                _set_enabled(ent, False)
