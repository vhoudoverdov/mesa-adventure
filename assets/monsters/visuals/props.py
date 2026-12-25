"""Breakable dungeon LootChest 3D rig and floor loot item entity builder."""
from __future__ import annotations

import math
from ursina import Entity, Text, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader
from assets.monsters import LootChest, LootDropItem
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
