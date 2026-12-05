"""mesa-adventure: Blocky low-poly 3D exploration, fishing, mining & dungeon sandbox powered by Ursina Engine.

Usage examples:
    python main.py                                    # launch at Red-Rock Mesa sunset in crisp native HD
    python main.py --biome valley --time 11.5         # start in Emerald Valley at noon
    python main.py --biome alpine --time 22.0         # start in Alpine Peaks under starlight
    python main.py --tomb                             # launch directly inside the Sunken Sun Tomb
"""
from __future__ import annotations

import argparse
import datetime
import math
from pathlib import Path

from ursina import Entity, Text, Ursina, Vec3, application, camera, color, held_keys, time as utime, window

from world.atmosphere import AtmosphereController, install_fixed_lit_shader
from ui.catch_book import CatchBookUI
from assets.combat import CombatController
from assets.combat.visuals import CombatVisualManager
from assets.monsters import LootChest
from assets.professions.fishing import FISH_CATALOG, FishingSession, find_cast_target
from assets.professions.fishing_visuals import FishingVisuals
from assets.professions.herbalism import find_nearby_herb, gather_herb_node, tick_herbs
from ui.map_ui import FullMapOverlay, OverworldMiniMap, TombBlockMiniMap, cycle_overworld_map_mode
from ui.inventory_ui import InventoryUI
from ui.tavern_lodging_ui import InnLodgingUI, PersonalStashUI, TavernNoticeBoardUI
from assets.magic import ApprenticeBless
from ui.buff_bar_ui import ActiveBuffBarUI, ClericDialogUI, PlayerHealthBarUI, PlayerSpellAuraVisual
from ui.history_book_ui import HistoryBookUI
from ui.thought_bubble import ProfessionThoughtBubble
from core.history import WorldHistory
from core.player_effects import PlayerEffectManager
from assets.professions.mining import MINERAL_CATALOG, MiningSession, find_nearby_deposit, tick_deposits
from assets.professions.mining_visuals import MiningVisuals
from assets.npcs.mmo_sim import MMOSimulator
from assets.npcs.mmo_visuals import MMOVisuals
from core.player import CameraRig, ExplorerController
from core.save_data import DEFAULT_SAVE_PATH, load_profile, save_profile
from core.updater import ManualUpdater, spawn_restarted_game
from world.tomb_dungeon import DIR_LABELS, DIR_OPPOSITE, OVERWORLD_EXIT_ID, TombDungeon
from world.tomb_scene import TombScene
from world.tavern_data import TAVERN_ENTRY_SPAWN, TavernWorldData
from world.tavern_scene import TavernScene
from world.library_data import LIBRARY_ENTRY_SPAWN, LibraryWorldData
from world.library_scene import LibraryScene
from world.temple_data import TEMPLE_ENTRY_SPAWN, TempleWorldData
from world.temple_scene import TempleScene
from assets.tavern_dice import TavernDiceSession
from assets.tavern_darts import TavernDartsSession
from world.tavern_dice_visuals import OPPONENT_SEAT_POS, TavernDiceVisuals
from world.tavern_darts_visuals import TavernDartsVisuals
from world.overworld_data import (
    BIOME_DISPLAY_NAMES,
    CAVERNS_RETURN_SPAWN,
    FAST_TRAVEL_SPOTS,
    GROTTO_RETURN_SPAWN,
    KEEP_RETURN_SPAWN,
    SANCTUM_RETURN_SPAWN,
    TAVERN_RETURN_SPAWN,
    TOMB_RETURN_SPAWN,
    VAULT_RETURN_SPAWN,
    WorldData,
    dominant_biome,
)
from world.overworld_scene import WorldScene


TIME_PRESETS = [
    (6.8, "Golden Dawn"),
    (11.8, "High Noon"),
    (17.5, "Mesa Sunset"),
    (22.2, "Starlit Night"),
]

TIME_SPEEDS = [
    (0.015, "LIVE"),   # ~26.7 minutes per full 24h cycle (unhurried, gradual sky shifts)
    (0.15, "BRISK"),   # ~2.7 minutes per full cycle
    (0.0, "PAUSED"),
]

HELP_TEXT = """MESA-ADVENTURE — Controls (Crisp HD Edition)

  W / A / S / D          Walk / roam relative to camera
  Shift                  Sprint
  Space                  Jump (or Reel In / Strike Ore during a window!)
  LMB / J                Attack with equipped weapon (Short Sword: 1-5 dmg; auto-unsheaths)
  Z                      Sheath / Unsheath weapon (inn patrons react if drawn indoors!)
  F                      Interact (Fish, Mine Ore, Gather Herbs, Enter/Exit Dungeons)
  B                      Pitch an Explorer Camp (or press near your own camp to pack it up)
  M / Tab                Cycle Map (Overworld: Full -> Top-Left Minimap -> Off; Tomb: Full Map)
  C                      Open Catch Book (3D Fishing, Mining & Herbalism journal)
  I                      Open / close Inventory (25-slot grid; click or drag items)
  Y / G                  Wave to nearby explorers / Cycle Chat (Compact -> Expanded -> Off)
  Left / Right / RMB     Orbit camera (or spin 3D preview in Catch Book)
  Up / Down              Tilt camera pitch (or browse Catch Book)
  + / - / Scroll Wheel   Zoom camera in / out
  V                      Cycle camera (3rd-Person / 1st-Person / Isometric)
  U                      Open Fast-Travel destination picker (click or Up/Down + Enter)
  N / T                  Cycle sky preset / Toggle day-night clock speed
  P                      Save PNG screenshot
  X                      Toggle enemy health bars (saved automatically)
  F5                     Check for game updates (git pull) & restart if updated
  F8                     Quick-restart game process (local dev reload)
  H / ?                  Toggle Controls overlay
  F1                     Toggle HUD visibility
  Esc                    Close overlay or quit cleanly"""


def _format_clock(hour_f: float) -> str:
    h = int(hour_f) % 24
    m = int((hour_f - int(hour_f)) * 60.0) % 60
    return f"{h:02d}:{m:02d}"


def _ui_layer(ent: Entity, order: int) -> Entity:
    """Force deterministic 2D draw order in Panda3D's UI graph (zero Z-fighting or alpha-sort glitches)."""
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class MesaUrsinaApp:
    """Top-level Ursina game coordinator tying together overworld, Tomb zone, explorer, Fishing, Mining, Catch Book, and HUD."""

    def __init__(self, args: argparse.Namespace) -> None:
        install_fixed_lit_shader()
        Text.default_font = "VeraMono.ttf"
        Text.default_resolution = 1080 * Text.size * 2

        self.args = args
        self.save_path: Path | None = None if args.no_save else DEFAULT_SAVE_PATH
        self.profile = load_profile(self.save_path)
        self.profile.get_profession("fishing")
        self.profile.get_profession("mining")
        self.profile.get_profession("herbalism")

        # 1. Overworld + 25-Room Roguelike Dungeons (Sunken Sun Tomb, Echoing Caverns & Ancient Tech Vault) + atmosphere
        self.world_data = WorldData()
        self.world_scene = WorldScene(self.world_data)
        base_seed = getattr(args, "tomb_seed", None)
        self.sun_tomb_dungeon = TombDungeon.generate(num_rooms=25, seed=base_seed, theme="sun_tomb")
        self.caverns_dungeon = TombDungeon.generate(
            num_rooms=25,
            seed=(base_seed + 1000) if base_seed is not None else None,
            theme="echoing_caverns",
        )
        self.vault_dungeon = TombDungeon.generate(
            num_rooms=25,
            seed=(base_seed + 2000) if base_seed is not None else None,
            theme="ancient_vault",
        )
        self.keep_dungeon = TombDungeon.generate(
            num_rooms=25,
            seed=(base_seed + 3000) if base_seed is not None else None,
            theme="shattered_keep",
        )
        self.grotto_dungeon = TombDungeon.generate(
            num_rooms=25,
            seed=(base_seed + 4000) if base_seed is not None else None,
            theme="smugglers_grotto",
        )
        self.sanctum_dungeon = TombDungeon.generate(
            num_rooms=25,
            seed=(base_seed + 5000) if base_seed is not None else None,
            theme="sporecap_sanctum",
        )
        self.tomb_dungeon = self.sun_tomb_dungeon
        self.active_dungeon_theme: str = "sun_tomb"
        self.tomb_scene = TombScene(self.tomb_dungeon)
        self.tavern_data = TavernWorldData()
        self.tavern_data.emergence = self.profile.emergence
        self.tavern_data.sync_lodging_from_profile(
            self.profile.owned_tavern_room,
            self.profile.no_vacancy_hours_remaining,
        )
        self.tavern_data.sync_visiting_explorer()
        self.tavern_scene = TavernScene(self.tavern_data)
        self.tavern_dice = TavernDiceSession()
        self.tavern_dice_vis = TavernDiceVisuals(self.tavern_scene.root)
        self.tavern_darts = TavernDartsSession()
        self.tavern_darts_vis = TavernDartsVisuals(self.tavern_scene.root)
        self.library_data = LibraryWorldData()
        self.library_scene = LibraryScene(self.library_data)
        self.temple_data = TempleWorldData()
        self.temple_scene = TempleScene(self.temple_data)
        self.current_zone: str = "overworld"  # "overworld" | "tomb" | "tavern" | "library"

        self.atmo = AtmosphereController(self.world_data.campfires, self.world_data.shrine_lights)

        # 2. Explorer + Multi-mode camera
        spot = FAST_TRAVEL_SPOTS.get(args.biome, FAST_TRAVEL_SPOTS["valley"])
        self.player = ExplorerController(self.world_data, start_biome=args.biome)
        self.cam_rig = CameraRig(yaw_deg=spot.cam_yaw_deg, mode=args.camera)
        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)

        # 3. Modular Professions (Fishing + Mining) + Combat + 3D Catch Book + Simulated MMO Commons
        self.fishing = FishingSession()
        self.fishing_vis = FishingVisuals()
        self.mining = MiningSession()
        self.mining_vis = MiningVisuals()
        self.combat = CombatController()
        self.combat_vis = CombatVisualManager()
        self.catch_book = CatchBookUI(self.profile)
        self.inventory_ui = InventoryUI(
            self.profile.inventory,
            currency=self.profile.currency,
            on_changed=self.persist,
        )
        self.inn_lodging_ui = InnLodgingUI()
        self.stash_ui = PersonalStashUI(
            self.profile.inventory,
            self.profile.inn_stash,
            on_changed=self._on_stash_changed,
        )
        self.notice_board_ui = TavernNoticeBoardUI()
        self.history_book_ui = HistoryBookUI()
        self.player_effects = PlayerEffectManager()
        self.buff_bar_ui = ActiveBuffBarUI()
        self.player_aura_vis = PlayerSpellAuraVisual()
        self.cleric_dialog_ui = ClericDialogUI(
            on_bless=self._cast_cleric_blessing,
            on_talk=self._talk_to_cleric,
        )
        self.well_rested_until: float = 0.0
        self.full_map = FullMapOverlay()
        self.mmo = MMOSimulator(self.world_data)
        self.mmo.emergence = self.profile.emergence
        self.mmo_vis = MMOVisuals(self.mmo)

        # Restore previously pitched player camps from save file!
        for camp in self.profile.player_camps:
            cy = self.world_data.sample_ground(camp["x"], camp["z"])[0]
            fx, fy, fz = self.world_scene.spawn_player_camp(camp["x"], cy, camp["z"], camp.get("yaw_deg", 0.0))
            self.atmo.add_campfire_light(fx, fy, fz)

        # 4. Simulation state
        self.time_of_day: float = float(args.time) % 24.0
        self.world_history = WorldHistory(start_hour=self.time_of_day)
        self.profile.emergence.history = self.world_history
        self.time_speed_idx: int = 0
        self.elapsed: float = 0.0
        self.fps_ema: float = 60.0
        self.show_hud: bool = True
        self.show_help: bool = False
        self.show_fast_travel: bool = False
        self._ft_keys: list[str] = list(FAST_TRAVEL_SPOTS.keys())
        self._ft_selected: int = 0
        self.overworld_map_mode: str = "off"  # "off" | "full" | "minimap"
        self.toast_until: float = 0.0
        self.repo_dir: Path = Path(__file__).resolve().parent
        self.updater = ManualUpdater(self.repo_dir)
        self._pending_restart_timer: float | None = None

        # 5. Crisp native Ursina HUD (camera.ui)
        self._hud_refresh_accum: float = 0.0
        self._hint_refresh_accum: float = 0.0
        self._hud_pos_check_accum: float = 0.0
        self._build_hud()
        self._restore_hud_positions()

        if getattr(args, "tavern", False):
            self.enter_tavern()
        elif getattr(args, "sanctum", False):
            self.enter_tomb(theme="sporecap_sanctum")
        elif getattr(args, "grotto", False):
            self.enter_tomb(theme="smugglers_grotto")
        elif getattr(args, "keep", False):
            self.enter_tomb(theme="shattered_keep")
        elif getattr(args, "vault", False):
            self.enter_tomb(theme="ancient_vault")
        elif getattr(args, "caverns", False):
            self.enter_tomb(theme="echoing_caverns")
        elif getattr(args, "tomb", False):
            self.enter_tomb(theme="sun_tomb")
        elif args.catch_book:
            self.toggle_catch_book()

    @property
    def is_indoor_safe_zone(self) -> bool:
        """True for peaceful interiors (The Pinecrest Inn, Crownwatch Library, Crownwatch Temple)."""
        return self.current_zone in ("tavern", "library", "temple")

    @property
    def active_world(self):
        if self.current_zone == "tomb":
            return self.tomb_scene.active_world
        if self.current_zone == "tavern":
            return self.tavern_data
        if self.current_zone == "library":
            return self.library_data
        if self.current_zone == "temple":
            return self.temple_data
        return self.world_data

    @property
    def active_deposits(self):
        if self.current_zone == "tomb":
            return self.tomb_scene.active_spec.ore_deposits
        if self.is_indoor_safe_zone:
            return ()
        return self.world_data.ore_deposits

    @property
    def active_monsters(self):
        if self.current_zone == "tomb":
            return self.tomb_scene.active_spec.monsters
        if self.is_indoor_safe_zone:
            return ()
        return self.world_data.monsters

    @property
    def is_profession_busy(self) -> bool:
        return self.fishing.is_active or self.mining.is_active

    def _build_hud(self) -> None:
        self.hud_root = Entity(parent=camera.ui)
        self._status_line: str = ""

        # Draggable Warcraft-style Red Player Health Bar (with Padlock toggle; buffs anchor above it!)
        self.health_bar_ui = PlayerHealthBarUI(parent=self.hud_root)

        # Center-top Toast / Active Fishing / Active Mining Banner
        self.banner_bg = _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0, 0.39), scale=(1.08, 0.058), color=color.rgba32(28, 24, 42, 236), enabled=False), 32)
        self.banner_text = _ui_layer(Text(parent=self.hud_root, text="", origin=(0, 0), position=(0, 0.39), scale=0.92, color=color.rgb32(255, 224, 118), use_tags=False, enabled=False), 34)

        # Bottom-right contextual proximity hint pill (Fish / Mine Ore / Enter or Exit Tomb / Tomb Door)
        self.hint_bg = _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0.64, -0.40), scale=(0.48, 0.048), color=color.rgba32(18, 36, 54, 232), enabled=False), 32)
        self.hint_text = _ui_layer(Text(parent=self.hud_root, text="", origin=(0, 0), position=(0.64, -0.40), scale=0.72, color=color.rgb32(148, 232, 255), use_tags=False, enabled=False), 34)

        # Bottom-left live fog-of-war Tomb Block Mini-Map (shown only inside the Tomb!)
        self.tomb_minimap = TombBlockMiniMap(parent=self.hud_root)
        # Top-left WoW-style persistent local Overworld Mini-Map (cycled via [M])
        self.overworld_minimap = OverworldMiniMap(parent=self.hud_root)
        # Animated overhead white thought bubble for nearby Fishing / Mining interactables
        self.thought_bubble = ProfessionThoughtBubble(parent=self.hud_root)
        self._active_thought_kind: str | None = None

        # Help overlay box
        self.help_root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(Entity(parent=self.help_root, model="quad", position=(0, 0.0), scale=(1.18, 0.74), color=color.rgba32(14, 18, 30, 244)), 50)
        _ui_layer(Text(parent=self.help_root, text=HELP_TEXT, position=(-0.54, 0.32), scale=0.82, color=color.rgb32(230, 236, 246), use_tags=False), 52)

        # [U] Fast-Travel destination picker overlay (always renders & raycasts above Inventory/Map/other panes!)
        self.fast_travel_root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(Entity(parent=self.fast_travel_root, model="quad", collider="box", position=(0, 0.0, -0.20), scale=(2.2, 1.2), color=color.rgba32(6, 8, 14, 148)), 158)
        _ui_layer(Entity(parent=self.fast_travel_root, model="quad", position=(0, 0.0, -0.22), scale=(0.94, 0.72), color=color.rgba32(14, 18, 30, 250)), 160)
        _ui_layer(
            Text(
                parent=self.fast_travel_root,
                text="FAST TRAVEL — SELECT DESTINATION",
                origin=(0, 0),
                position=(0.0, 0.305, -0.26),
                scale=0.92,
                color=color.rgb32(252, 220, 126),
                use_tags=False,
            ),
            165,
        )
        self._ft_row_bgs: list[Entity] = []
        self._ft_row_txts: list[Text] = []
        for idx, bkey in enumerate(self._ft_keys):
            spot = FAST_TRAVEL_SPOTS[bkey]
            col = idx % 2
            row = idx // 2
            bx = -0.215 if col == 0 else 0.215
            by = 0.220 - row * 0.082
            bg = _ui_layer(
                Entity(
                    parent=self.fast_travel_root,
                    model="quad",
                    collider="box",
                    position=(bx, by, -0.25),
                    scale=(0.39, 0.064),
                    color=color.rgba32(26, 34, 52, 240),
                    on_click=(lambda k=bkey: self._select_fast_travel(k)),
                ),
                162,
            )
            txt = _ui_layer(
                Text(
                    parent=self.fast_travel_root,
                    text=spot.label,
                    origin=(0, 0),
                    position=(bx, by, -0.26),
                    scale=0.78,
                    color=color.rgb32(226, 234, 246),
                    use_tags=False,
                ),
                165,
            )
            self._ft_row_bgs.append(bg)
            self._ft_row_txts.append(txt)
        self._refresh_fast_travel_ui()

    def _refresh_fast_travel_ui(self) -> None:
        for idx, (bg, txt) in enumerate(zip(self._ft_row_bgs, self._ft_row_txts)):
            if idx == self._ft_selected:
                bg.color = color.rgba32(58, 92, 134, 246)
                txt.color = color.rgb32(255, 232, 132)
            else:
                bg.color = color.rgba32(26, 34, 52, 236)
                txt.color = color.rgb32(220, 228, 240)

    def toggle_inventory(self) -> None:
        if self.catch_book.is_open or self.full_map.is_open:
            return
        if self.show_fast_travel:
            self.show_fast_travel = False
            self.fast_travel_root.enabled = False
        if self.show_help:
            self.show_help = False
            self.help_root.enabled = False
        self.inventory_ui.toggle()

    def toggle_fast_travel(self) -> None:
        self.show_fast_travel = not self.show_fast_travel
        self.fast_travel_root.enabled = self.show_fast_travel
        if self.show_fast_travel:
            self.show_help = False
            self.help_root.enabled = False
            cur_b = dominant_biome(self.player.x, self.player.z)
            if cur_b in self._ft_keys:
                self._ft_selected = self._ft_keys.index(cur_b)
            self._refresh_fast_travel_ui()

    def _select_fast_travel(self, biome_key: str) -> None:
        self.show_fast_travel = False
        self.fast_travel_root.enabled = False
        self.fast_travel(biome_key)

    def _restore_hud_positions(self) -> None:
        """Apply any saved draggable HUD pane coordinates from the player profile."""
        pos = self.profile.hud_positions
        if not pos:
            return
        if "overworld_minimap" in pos:
            ox, oy = pos["overworld_minimap"]
            self.overworld_minimap.root.x = ox
            self.overworld_minimap.root.y = oy
        if "tomb_minimap" in pos:
            tx, ty = pos["tomb_minimap"]
            self.tomb_minimap.root.x = tx
            self.tomb_minimap.root.y = ty
        if "chat" in pos:
            cx, cy = pos["chat"]
            self.mmo_vis._compact_pos = self.mmo_vis._clamp_chat_pos(cx, cy)
            self.mmo_vis._custom_pos_set = True
            self.mmo_vis._apply_chat_layout()
        if "inventory" in pos:
            ix, iy = pos["inventory"]
            nx, ny = self.inventory_ui._clamp_panel_pos(ix, iy)
            self.inventory_ui.root.x = nx
            self.inventory_ui.root.y = ny
        if "health_bar" in pos:
            hx, hy = pos["health_bar"]
            self.health_bar_ui.root.x = hx
            self.health_bar_ui.root.y = hy

    def _capture_hud_positions(self) -> bool:
        """Snapshot moved HUD pane positions into `profile.hud_positions`; returns True if any changed."""
        if not hasattr(self, "health_bar_ui"):
            return False
        current: dict[str, tuple[float, float]] = {
            "overworld_minimap": (round(float(self.overworld_minimap.root.x), 3), round(float(self.overworld_minimap.root.y), 3)),
            "tomb_minimap": (round(float(self.tomb_minimap.root.x), 3), round(float(self.tomb_minimap.root.y), 3)),
            "inventory": (round(float(self.inventory_ui.root.x), 3), round(float(self.inventory_ui.root.y), 3)),
            "health_bar": (round(float(self.health_bar_ui.root.x), 3), round(float(self.health_bar_ui.root.y), 3)),
        }
        if self.mmo_vis._custom_pos_set:
            current["chat"] = (round(float(self.mmo_vis._compact_pos[0]), 3), round(float(self.mmo_vis._compact_pos[1]), 3))
        changed = False
        for k, xy in current.items():
            prev = self.profile.hud_positions.get(k)
            if prev is None:
                # Only persist non-zero/non-default positions unless already tracked
                if k == "chat" or (k == "health_bar" and (abs(xy[0]) > 0.002 or abs(xy[1] - (-0.452)) > 0.002)) or (k in ("overworld_minimap", "tomb_minimap", "inventory") and (abs(xy[0]) > 0.002 or abs(xy[1]) > 0.002)):
                    self.profile.hud_positions[k] = xy
                    changed = True
            elif abs(prev[0] - xy[0]) > 0.002 or abs(prev[1] - xy[1]) > 0.002:
                self.profile.hud_positions[k] = xy
                changed = True
        return changed

    def persist(self) -> None:
        self._capture_hud_positions()
        save_profile(self.profile, self.save_path)

    def set_toast(self, msg: str, duration: float = 2.8) -> None:
        import textwrap
        wrapped = textwrap.fill(msg, width=52)
        self.banner_text.text = wrapped
        self.banner_text.color = color.rgb32(255, 224, 118)
        tw = float(getattr(self.banner_text, "width", 0.0)) * float(self.banner_text.scale_x)
        th = float(getattr(self.banner_text, "height", 0.0)) * float(self.banner_text.scale_y)
        bw = max(0.32, min(1.22, tw + 0.056))
        bh = max(0.048, th + 0.024)
        by = 0.39 - max(0.0, bh - 0.058) * 0.5
        self.banner_bg.scale = (bw, bh)
        self.banner_bg.position = (0.0, by)
        self.banner_text.position = (0.0, by)
        self.banner_bg.color = color.rgba32(34, 26, 46, 236)
        self.toast_until = self.elapsed + duration

    def enter_tomb(self, room_id: int = 0, entry_dir: str = "S", theme: str = "sun_tomb") -> None:
        """Transition cleanly from the overworld into a 25-room dungeon (`sun_tomb`, `echoing_caverns`, or `ancient_vault`)."""
        self.fishing.cancel()
        self.mining.cancel()
        self.current_zone = "tomb"
        self.active_dungeon_theme = theme
        if theme == "echoing_caverns":
            target_dungeon = self.caverns_dungeon
        elif theme == "ancient_vault":
            target_dungeon = self.vault_dungeon
        elif theme == "shattered_keep":
            target_dungeon = self.keep_dungeon
        elif theme == "smugglers_grotto":
            target_dungeon = self.grotto_dungeon
        elif theme == "sporecap_sanctum":
            target_dungeon = self.sanctum_dungeon
        else:
            target_dungeon = self.sun_tomb_dungeon
        if self.tomb_dungeon is not target_dungeon:
            self.tomb_dungeon = target_dungeon
            self.tomb_scene.set_dungeon(target_dungeon)

        self.world_scene.root.enabled = False
        self.overworld_minimap.set_visible(False)
        self.mmo_vis.set_world_visible(False)
        self.mmo_vis.set_dungeon_layout(True)
        self.atmo.set_outdoor_enabled(False)
        self.tomb_scene.set_active(True)

        self._transition_tomb_room(room_id, entry_dir, announce_entry=True)

        lm_key = (
            "dwarven_minehead"
            if theme == "echoing_caverns"
            else (
                "caldera_vault"
                if theme == "ancient_vault"
                else (
                    "badlands_keep"
                    if theme == "shattered_keep"
                    else (
                        "coast_grotto"
                        if theme == "smugglers_grotto"
                        else ("hollow_sanctum" if theme == "sporecap_sanctum" else "sun_tomb")
                    )
                )
            )
        )
        if lm_key not in self.profile.discovered_landmarks:
            self.profile.discovered_landmarks.add(lm_key)
            self.persist()

    def _transition_tomb_room(self, room_id: int, entry_dir: str, announce_entry: bool = False) -> None:
        """Swap active tomb chamber geometry, teleport explorer to matching doorway, and update compass HUD."""
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        room_world = self.tomb_scene.load_room(room_id)
        spec = self.tomb_scene.active_spec

        self.player.world = room_world
        sx, sz, sf = spec.spawn_for_entry(entry_dir)
        self.player.teleport(sx, sz, sf)
        self.cam_rig.snap_to(self.player, yaw_deg=sf)
        self._refresh_tomb_card()

        if announce_entry:
            self.set_toast(f"Entered {self.tomb_dungeon.display_name} — {len(self.tomb_dungeon.rooms)} Chambers to Explore!", 3.4)
        else:
            self.set_toast(f"Room {spec.room_id + 1:02d}/{len(self.tomb_dungeon.rooms)}: {spec.name} (Depth {spec.depth})", 2.6)

    def _refresh_tomb_card(self) -> None:
        self.tomb_minimap.refresh(self.tomb_dungeon, self.tomb_scene.current_room_id, facing_deg=self.player.facing_deg)

    def exit_tomb(self) -> None:
        """Return cleanly from the active dungeon back to its exterior overworld entrance."""
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        self.current_zone = "overworld"

        self.tomb_scene.set_active(False)
        self.tomb_minimap.set_visible(False)
        self.world_scene.root.enabled = True
        self.atmo.set_outdoor_enabled(True)
        self.mmo_vis.set_dungeon_layout(False)
        self.mmo_vis.set_world_visible(True)
        self.mmo_vis.set_visible(self.show_hud and not self.show_help and not self.catch_book.is_open)

        self.player.world = self.world_data
        if self.active_dungeon_theme == "echoing_caverns":
            rx, rz, rf = CAVERNS_RETURN_SPAWN
            dest_label = "Dwarven Mountains"
        elif self.active_dungeon_theme == "ancient_vault":
            rx, rz, rf = VAULT_RETURN_SPAWN
            dest_label = "Obsidian Caldera"
        elif self.active_dungeon_theme == "shattered_keep":
            rx, rz, rf = KEEP_RETURN_SPAWN
            dest_label = "Petrified Badlands"
        elif self.active_dungeon_theme == "smugglers_grotto":
            rx, rz, rf = GROTTO_RETURN_SPAWN
            dest_label = "Coral Cove"
        elif self.active_dungeon_theme == "sporecap_sanctum":
            rx, rz, rf = SANCTUM_RETURN_SPAWN
            dest_label = "Mushroom Hollow"
        else:
            rx, rz, rf = TOMB_RETURN_SPAWN
            dest_label = "Red-Rock Mesa"
        self.player.teleport(rx, rz, rf)
        self.cam_rig.snap_to(self.player, yaw_deg=rf)
        self.set_toast(f"Emerged into {dest_label}", 2.6)

    def enter_tavern(self) -> None:
        """Zone into the cozy two-story interior of The Pinecrest Inn."""
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        if self.full_map.is_open:
            self.full_map.close_map()

        self.current_zone = "tavern"
        self.world_scene.root.enabled = False
        self.tomb_scene.set_active(False)
        self.overworld_minimap.set_visible(False)
        self.tomb_minimap.set_visible(False)
        self.mmo_vis.set_world_visible(False)
        self.mmo_vis.set_dungeon_layout(False)
        self.atmo.set_outdoor_enabled(False)
        self.tavern_scene.set_active(True)

        self.player.world = self.tavern_data
        sx, sz, sf = TAVERN_ENTRY_SPAWN
        self.player.teleport(sx, sz, sf)
        self.cam_rig.snap_to(self.player, yaw_deg=sf)

        if "valley_tavern" not in self.profile.discovered_landmarks:
            self.profile.discovered_landmarks.add("valley_tavern")
            self.persist()

        was_no_vac = self.tavern_data.no_vacancy_hours_remaining > 0.0
        now_no_vac = self.tavern_data.maybe_roll_occupancy_on_enter()
        self.tavern_data.sync_visiting_explorer()
        if now_no_vac and not was_no_vac:
            self.profile.no_vacancy_hours_remaining = self.tavern_data.no_vacancy_hours_remaining
            self.world_history.record(
                f"All rooms at The Pinecrest Inn became occupied at {self.world_history.calendar.format_short().split()[-1]}.",
                category="inn",
            )
            self.persist()

        if now_no_vac and self.tavern_data.owned_room_number is None:
            self.set_toast(f"Welcome to {self.tavern_data.name} — Busy night! All rooms upstairs are currently full.", 3.6)
        else:
            self.set_toast(f"Welcome to {self.tavern_data.name} — Warm hearth downstairs, guest rooms upstairs!", 3.4)

    def exit_tavern(self) -> None:
        """Step back outside from The Pinecrest Inn into Emerald Valley."""
        if self.tavern_dice.is_active:
            self.stop_tavern_dice()
        if self.tavern_darts.is_active:
            self.stop_tavern_darts()
        if self.inn_lodging_ui.is_open:
            self.inn_lodging_ui.close()
        if self.stash_ui.is_open:
            self.stash_ui.close()
        if self.notice_board_ui.is_open:
            self.notice_board_ui.close()
        self.current_zone = "overworld"
        self.tavern_scene.set_active(False)
        self.world_scene.root.enabled = True
        self.atmo.set_outdoor_enabled(True)
        self.mmo_vis.set_world_visible(True)
        self.mmo_vis.set_visible(self.show_hud and not self.show_help and not self.catch_book.is_open)

        self.player.world = self.world_data
        rx, rz, rf = TAVERN_RETURN_SPAWN
        self.player.teleport(rx, rz, rf)
        self.cam_rig.snap_to(self.player, yaw_deg=rf)
        self.set_toast("Stepped back outside into Emerald Valley", 2.4)

    def enter_library(self) -> None:
        """Step inside the candlelit Crownwatch Library to browse the Chronicle of World History."""
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        if self.full_map.is_open:
            self.full_map.close_map()

        self.current_zone = "library"
        self.world_scene.root.enabled = False
        self.tomb_scene.set_active(False)
        self.tavern_scene.set_active(False)
        self.overworld_minimap.set_visible(False)
        self.tomb_minimap.set_visible(False)
        self.mmo_vis.set_world_visible(False)
        self.mmo_vis.set_dungeon_layout(False)
        self.atmo.set_outdoor_enabled(False)
        self.library_scene.set_active(True)

        self.player.world = self.library_data
        sx, sz, sf = LIBRARY_ENTRY_SPAWN
        self.player.teleport(sx, sz, sf)
        self.cam_rig.snap_to(self.player, yaw_deg=sf)

        if "crownwatch_library" not in self.profile.discovered_landmarks:
            self.profile.discovered_landmarks.add("crownwatch_library")
            self.persist()
        self.world_history.record("You entered Crownwatch Library.", category="travel")
        self.set_toast("Welcome to Crownwatch Library — Approach the central lectern to read the Chronicle!", 3.6)

    def exit_library(self) -> None:
        """Step back outside from Crownwatch Library into Crownwatch Village."""
        if self.history_book_ui.is_open:
            self.history_book_ui.close()
        self.current_zone = "overworld"
        self.library_scene.set_active(False)
        self.world_scene.root.enabled = True
        self.atmo.set_outdoor_enabled(True)
        self.mmo_vis.set_world_visible(True)
        self.mmo_vis.set_visible(self.show_hud and not self.show_help and not self.catch_book.is_open)

        self.player.world = self.world_data
        rx, rz, rf = self.world_data.library_exit_pos()
        self.player.teleport(rx, rz, rf)
        self.cam_rig.snap_to(self.player, yaw_deg=rf)
        self.set_toast("Stepped back outside into Crownwatch Village", 2.4)

    def enter_temple(self) -> None:
        """Step inside Crownwatch Temple to visit the blue-robed Town Cleric."""
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        if self.full_map.is_open:
            self.full_map.close_map()

        self.current_zone = "temple"
        self.world_scene.root.enabled = False
        self.tomb_scene.set_active(False)
        self.tavern_scene.set_active(False)
        self.library_scene.set_active(False)
        self.overworld_minimap.set_visible(False)
        self.tomb_minimap.set_visible(False)
        self.mmo_vis.set_world_visible(False)
        self.mmo_vis.set_dungeon_layout(False)
        self.atmo.set_outdoor_enabled(False)
        self.temple_scene.set_active(True)

        self.player.world = self.temple_data
        sx, sz, sf = TEMPLE_ENTRY_SPAWN
        self.player.teleport(sx, sz, sf)
        self.cam_rig.snap_to(self.player, yaw_deg=sf)

        if "crownwatch_temple" not in self.profile.discovered_landmarks:
            self.profile.discovered_landmarks.add("crownwatch_temple")
            self.persist()
        self.world_history.record("You entered Crownwatch Temple.", category="travel")
        self.set_toast("Welcome to Crownwatch Temple — Speak with Brother Aldric for a Blessing!", 3.6)

    def exit_temple(self) -> None:
        """Step back outside from Crownwatch Temple into Crownwatch Market Square."""
        if self.cleric_dialog_ui.is_open:
            self.cleric_dialog_ui.close()
        self.current_zone = "overworld"
        self.temple_scene.set_active(False)
        self.world_scene.root.enabled = True
        self.atmo.set_outdoor_enabled(True)
        self.mmo_vis.set_world_visible(True)
        self.mmo_vis.set_visible(self.show_hud and not self.show_help and not self.catch_book.is_open)

        self.player.world = self.world_data
        rx, rz, rf = self.world_data.temple_exit_pos()
        self.player.teleport(rx, rz, rf)
        # Keep 3rd-person / isometric camera in the open Crownwatch Square instead of behind the temple portico
        cam_yaw = rf if self.cam_rig.mode == "first_person" else -35.0
        self.cam_rig.snap_to(self.player, yaw_deg=cam_yaw)
        self.set_toast("Stepped back outside into Crownwatch Village", 2.4)

    def _cast_cleric_blessing(self) -> None:
        """Brother Aldric casts Apprentice's Bless (10 min) on the player."""
        spell = ApprenticeBless()
        cleric = self.temple_data.cleric
        if not spell.can_cast_on(cleric.faction, "player"):
            return
        self.player_effects.apply_spell(spell, caster_name=cleric.name)
        line = "May clear skies guide your steps — Apprentice's Bless be upon you!"
        cleric.chat_text = line
        cleric.chat_until = self.elapsed + 5.5
        self.mmo.push_dialogue(cleric.name, "Crownwatch Temple", line, rgb=(176, 224, 255))
        self.world_history.record(f"{cleric.name} cast {spell.name} on you at Crownwatch Temple.", category="world")
        self.set_toast(f"{cleric.name} cast {spell.name} on you (10 min)!", 3.4)

    def _talk_to_cleric(self) -> None:
        cleric = self.temple_data.cleric
        line = cleric.next_dialogue_line()
        cleric.chat_text = line
        cleric.chat_until = self.elapsed + 5.5
        self.mmo.push_dialogue(cleric.name, "Crownwatch Temple", line, rgb=(214, 234, 255))

    def start_tavern_dice(self, opponent=None) -> None:
        """Sit down at the Tavern Dice Table in first-person view for a tabletop match."""
        if self.current_zone != "tavern" or self.tavern_dice.is_active:
            return
        opp = opponent if opponent is not None else self.tavern_data.pick_dice_opponent(self.player.x, self.player.z)
        self.tavern_data.seat_npc_at_dice_table(opp, seat_pos=OPPONENT_SEAT_POS)
        self.tavern_dice.start(opp.name, opp.npc_id, self.profile.currency)
        self.tavern_dice_vis.set_active(True)
        self.player.set_visible(False)
        self.combat_vis.set_sword_visible(False)
        self.toast_until = 0.0
        self.banner_bg.enabled = False
        self.banner_text.enabled = False
        opp.chat_text = "Care for a game of Poker Dice? Set your wager!"
        opp.chat_until = self.elapsed + 4.5
        self.mmo.push_dialogue(opp.name, "Tavern", opp.chat_text, rgb=(255, 228, 152))

    def stop_tavern_dice(self) -> None:
        """Stand up from the Tavern Dice Table and restore normal tavern exploration."""
        if not self.tavern_dice.is_active:
            return
        self.tavern_dice.stop()
        self.tavern_dice_vis.set_active(False)
        self.tavern_data.restore_npc_from_dice_table()
        self.player.set_visible(self.cam_rig.mode != "first_person")
        self.cam_rig.snap_to(self.player, yaw_deg=self.cam_rig.yaw_deg)
        self.set_toast("Stood up from the Dice Table.", 1.8)

    def start_tavern_darts(self) -> None:
        """Step up to the oche in the under-stairs Darts Corridor in first-person view."""
        if self.current_zone != "tavern" or self.tavern_darts.is_active or self.tavern_dice.is_active:
            return
        opp = self.tavern_data.pick_dice_opponent(self.player.x, self.player.z)
        self.tavern_darts.start(opp.name, self.profile.currency)
        self.tavern_darts_vis.set_active(True)
        self.player.set_visible(False)
        self.combat_vis.set_sword_visible(False)
        self.toast_until = 0.0
        self.banner_bg.enabled = False
        self.banner_text.enabled = False

    def stop_tavern_darts(self) -> None:
        """Step away from the Darts Corridor and restore normal tavern exploration."""
        if not self.tavern_darts.is_active:
            return
        self.tavern_darts.stop()
        self.tavern_darts_vis.set_active(False)
        # Always step cleanly back to the oche line beside the fireplace so the player is never boxed in
        self.player.teleport(-4.20, 7.80, -90.0)
        self.player.set_visible(self.cam_rig.mode != "first_person")
        self.cam_rig.snap_to(self.player, yaw_deg=-90.0)
        self.set_toast("Stepped away from the Darts Corridor.", 1.8)

    def _on_stash_changed(self) -> None:
        self.inventory_ui.refresh()
        self.persist()

    def _try_sleep_in_room(self, rm) -> None:
        ok, msg = self.tavern_data.can_sleep_in_room(rm)
        if not ok:
            if rm.occupied and rm.guest_present:
                guest = next((n for n in self.tavern_data.npcs if n.room_number == rm.room_number), None)
                if guest is not None:
                    guest.chat_text = msg
                    guest.chat_until = self.elapsed + 4.5
                    self.mmo.push_dialogue(guest.name, "Tavern", msg, rgb=(255, 188, 148))
                    return
            self.set_toast(msg, 3.2)
            return
        # Rest for ~8 in-game hours: full HP restore, advance day/night clock & vacancy timers, grant Well-Rested!
        self.combat.hp = self.combat.max_hp
        sleep_hours = 8.0
        self.time_of_day = (self.time_of_day + sleep_hours) % 24.0
        self.profile.emergence.tick_game_hours(sleep_hours)
        if self.tavern_data.tick_in_game_hours(sleep_hours):
            self.profile.no_vacancy_hours_remaining = 0.0
        else:
            self.profile.no_vacancy_hours_remaining = self.tavern_data.no_vacancy_hours_remaining
        if rm.room_number == self.tavern_data.rented_room_number:
            self.tavern_data.rented_room_number = None
        self.well_rested_until = self.elapsed + 600.0  # 10 minutes of Well-Rested!
        self.persist()
        self.set_toast(
            f"Slept soundly in Room {rm.room_number}! Full HP ({self.combat.hp}/{self.combat.max_hp}), clock -> {_format_clock(self.time_of_day)}, Well-Rested!",
            4.2,
        )

    def _try_open_room_chest(self, rm) -> None:
        ok, msg = self.tavern_data.can_use_stash_in_room(rm)
        if not ok:
            if rm.occupied and rm.guest_present:
                guest = next((n for n in self.tavern_data.npcs if n.room_number == rm.room_number), None)
                if guest is not None:
                    guest.chat_text = msg
                    guest.chat_until = self.elapsed + 4.5
                    self.mmo.push_dialogue(guest.name, "Tavern", msg, rgb=(255, 188, 148))
                    return
            self.set_toast(msg, 3.4)
            return
        self.stash_ui.open(rm.room_number)

    def fast_travel(self, biome_key: str) -> None:
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        if self.current_zone == "tomb":
            self.exit_tomb()
        elif self.current_zone == "tavern":
            self.exit_tavern()
        elif self.current_zone == "library":
            self.exit_library()
        elif self.current_zone == "temple":
            self.exit_temple()
        spot = FAST_TRAVEL_SPOTS[biome_key]
        self.player.teleport(spot.x, spot.z, spot.facing_deg)
        self.world_history.record(f"You traveled to {spot.label}.", category="travel")
        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)
        self.set_toast(f"Fast-traveled to {spot.label}")

    def cycle_map_mode(self) -> None:
        """Cycle map display on [M]/[Tab]: Overworld (off -> full -> minimap -> off), Tomb (full toggle)."""
        if self.current_zone == "tavern":
            self.set_toast("No map needed inside The Pinecrest Inn — explore both floors!", 2.2)
            return
        if self.current_zone == "library":
            self.set_toast("No map needed inside Crownwatch Library!", 2.2)
            return
        if self.current_zone == "temple":
            self.set_toast("No map needed inside Crownwatch Temple!", 2.2)
            return
        if self.current_zone == "tomb":
            self.toggle_full_map()
            return

        next_mode = cycle_overworld_map_mode(self.overworld_map_mode)
        self.overworld_map_mode = next_mode
        if next_mode == "full":
            self.overworld_minimap.set_visible(False)
            self.show_help = False
            self.help_root.enabled = False
            self.mmo_vis.set_visible(False)
            self.combat_vis.set_ui_visible(False)
            self.full_map.open_overworld_map(
                self.world_data,
                self.profile,
                self.player.x,
                self.player.y,
                self.player.z,
                self.player.facing_deg,
            )
        elif next_mode == "minimap":
            if self.full_map.is_open:
                self.full_map.close_map()
            self.mmo_vis.set_visible(self.show_hud)
            self.combat_vis.set_ui_visible(self.show_hud)
            self.overworld_minimap.set_visible(self.show_hud)
            self.overworld_minimap.update(
                self.world_data,
                self.profile,
                self.player.x,
                self.player.z,
                self.player.facing_deg,
            )
        else:
            if self.full_map.is_open:
                self.full_map.close_map()
            self.overworld_minimap.set_visible(False)
            self.mmo_vis.set_visible(self.show_hud)
            self.combat_vis.set_ui_visible(self.show_hud)

    def toggle_full_map(self) -> None:
        if self.full_map.is_open:
            self.full_map.close_map()
            if self.current_zone == "overworld":
                self.overworld_map_mode = "off"
            self.mmo_vis.set_visible(self.show_hud and self.current_zone == "overworld")
            self.combat_vis.set_ui_visible(self.show_hud)
        else:
            self.show_help = False
            self.help_root.enabled = False
            self.mmo_vis.set_visible(False)
            self.combat_vis.set_ui_visible(False)
            self.overworld_minimap.set_visible(False)
            if self.current_zone == "tomb":
                self.full_map.open_tomb_map(
                    self.tomb_dungeon,
                    self.tomb_scene.current_room_id,
                    self.player.x,
                    self.player.y,
                    self.player.z,
                    facing_deg=self.player.facing_deg,
                )
            else:
                self.overworld_map_mode = "full"
                self.full_map.open_overworld_map(
                    self.world_data,
                    self.profile,
                    self.player.x,
                    self.player.y,
                    self.player.z,
                    self.player.facing_deg,
                )

    def toggle_catch_book(self) -> None:
        self.fishing.cancel()
        self.mining.cancel()
        if self.full_map.is_open:
            self.full_map.close_map()
        self.show_help = False
        self.help_root.enabled = False
        if self.catch_book.is_open:
            self.catch_book.close_book()
            self.hud_root.enabled = self.show_hud
            self.atmo.set_outdoor_enabled(self.current_zone == "overworld")
            self.mmo_vis.set_visible(self.show_hud and self.current_zone == "overworld")
            self.combat_vis.set_world_visible(True)
            self.combat_vis.set_ui_visible(self.show_hud)
        else:
            self.hud_root.enabled = False
            self.mmo_vis.set_visible(False)
            self.combat_vis.set_world_visible(False)
            self.combat_vis.set_ui_visible(False)
            self.atmo.apply_studio_lighting()
            self.catch_book.open_book()

    def _handle_fish_button(self) -> None:
        if not self.fishing.is_active:
            st = self.atmo.update(self.time_of_day, self.elapsed, Vec3(self.player.x, self.player.y, self.player.z))
            ok, msg = self.fishing.try_cast(
                self.player.x,
                self.player.z,
                self.player.facing_deg,
                self.world_data,
                st.phase_name,
                self.profile,
            )
            if ok:
                self.fishing.wait_duration *= self.profile.emergence.fishing_wait_multiplier(self.fishing.biome)
                self.player.facing_deg = self.fishing.cast_deg
                self.player.vx = 0.0
                self.player.vz = 0.0
            self.set_toast(msg, 2.4)
        else:
            msg, res = self.fishing.attempt_reel(self.profile)
            if res is not None:
                beat_pb, _ = self.profile.emergence.record_fish_catch("You", res.species.name, res.size_cm)
                done_notices = self.profile.emergence.record_notice_progress("fish", res.species.biome, 1)
                self.persist()
                notice_tag = f"  [Notice Ready: {done_notices[0].title}!]" if done_notices else ""
                pb_tag = "  [NEW PERSONAL BEST!]" if beat_pb else ""
                self.set_toast(msg + pb_tag + notice_tag, 4.2)
                self.mmo.notify_local_player_catch(
                    self.player.x, self.player.z, res.species, res.size_cm, res.is_shiny, is_new_pb=beat_pb
                )
                if res.is_shiny or res.species.rarity in ("rare", "mythic"):
                    self.profile.emergence.record_event(
                        f"You landed a {res.size_cm:.0f} cm {res.species.name} in {BIOME_DISPLAY_NAMES.get(res.species.biome, res.species.biome).title()}"
                    )
                    self.persist()
            elif msg:
                self.set_toast(msg, 2.2)

    def _handle_mine_button(self) -> None:
        if not self.mining.is_active:
            b_id = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.active_dungeon_theme
            ok, msg = self.mining.try_start(
                self.player.x,
                self.player.z,
                self.active_deposits,
                self.profile,
                world_chip_mult=self.profile.emergence.mining_chip_multiplier(b_id),
            )
            if ok:
                if self.mining.target_deposit is not None:
                    self.mining.chip_duration *= self.profile.emergence.mining_chip_multiplier(self.mining.target_deposit.biome)
                self.player.facing_deg = self.mining.mine_deg
                self.player.vx = 0.0
                self.player.vz = 0.0
            self.set_toast(msg, 2.4)
        else:
            msg, res = self.mining.attempt_strike(self.profile)
            if res is not None:
                done_notices = self.profile.emergence.record_notice_progress("mine", res.mineral.biome, 1)
                self.persist()
                notice_tag = f"  [Notice Ready: {done_notices[0].title}!]" if done_notices else ""
                self.set_toast(msg + notice_tag, 4.2)
                self.mmo.notify_local_player_mine(
                    self.player.x,
                    self.player.z,
                    res.mineral.name,
                    res.carats,
                    res.is_shiny,
                    res.mineral.rarity,
                    in_tomb=(self.current_zone == "tomb"),
                )
            elif msg:
                self.set_toast(msg, 2.2)

    def _handle_herb_button(self) -> bool:
        node = find_nearby_herb(self.player.x, self.player.z, self.world_data.herb_nodes, include_depleted=False)
        if node is None:
            return False
        shiny_bonus = self.profile.emergence.herb_shiny_bonus(node.biome)
        res = gather_herb_node(node, self.profile, shiny_bonus=shiny_bonus)
        done_notices = self.profile.emergence.record_notice_progress("herb", node.biome, 1)
        self.persist()
        shiny_tag = " *SHINY*" if res.is_shiny else ""
        new_tag = " [NEW!]" if res.is_new_species else (" [RECORD!]" if res.is_new_record else "")
        lv_tag = f"  LEVEL UP! Herbalism Lv.{res.new_level}" if res.leveled_up else ""
        notice_tag = f"  [Notice Ready: {done_notices[0].title}!]" if done_notices else ""
        self.set_toast(
            f"Gathered {res.spec.name}{shiny_tag} ({res.weight_g:.1f}g) +{res.xp_gained} XP{new_tag}{lv_tag}{notice_tag}",
            3.8,
        )
        return True

    def _handle_attack_button(self) -> None:
        """Swing the explorer's currently equipped weapon (Short Sword) at enemies in front."""
        if self.fishing.is_active:
            self.fishing.cancel()
        if self.mining.is_active:
            self.mining.cancel()

        if self.cam_rig.mode == "first_person":
            # In first person the crosshair is the aim: strike where the camera is looking
            self.player.facing_deg = self.cam_rig.yaw_deg

        cur_biome = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.active_dungeon_theme
        events = self.combat.try_attack(
            self.player.x,
            self.player.y,
            self.player.z,
            self.player.facing_deg,
            self.active_monsters,
            biome_id=cur_biome,
        )
        self.combat_vis.trigger_events(events)
        unlocked_compass = False
        if self.current_zone == "tomb" and not self.tomb_dungeon.has_compass:
            for m in self.active_monsters:
                if isinstance(m, LootChest) and m.special_item == "tomb_compass" and not m.alive:
                    if self.tomb_dungeon.obtain_compass():
                        unlocked_compass = True
                        self._refresh_tomb_card()
                        self.set_toast(
                            f"Found the Dungeon Compass! Your {self.tomb_dungeon.display_name} map now shows direction!",
                            3.8,
                        )
                    break
        for ev in events:
            if ev.kind == "hit" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(255, 214, 134))
            elif ev.kind == "alert" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(255, 168, 106))
                self.set_toast(ev.message, 3.0)
            elif ev.kind == "kill" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(142, 242, 168))
                cur_b = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.active_dungeon_theme
                bonus_c = self.profile.emergence.bonus_copper_for_biome(cur_b)
                if bonus_c > 0:
                    self.profile.currency.add_copper(bonus_c)
                    self.inventory_ui.refresh_currency()
                    self.mmo.push_combat(f"World Pulse Bounty: +{bonus_c}c!", rgb=(255, 224, 134))
                done_notices = self.profile.emergence.record_notice_progress("hunt", cur_b, 1)
                if done_notices:
                    self.set_toast(f"Notice Ready: {done_notices[0].title}! Claim at The Pinecrest Inn.", 3.6)
                if any(k in ev.message for k in ("Ogre", "Orc", "Pirate", "Zombie")):
                    self.profile.emergence.record_event(f"You {ev.message.lower()}")
                if bonus_c > 0 or done_notices:
                    self.persist()

    def _handle_contextual_action(self) -> None:
        """Execute [F] contextually: active reel/strike -> Tomb doorway -> Ore deposit -> Water."""
        if self.fishing.is_active:
            self._handle_fish_button()
            return
        if self.mining.is_active:
            self._handle_mine_button()
            return

        if self.current_zone == "tomb":
            if self.tomb_scene.active_world.is_near_return_portal(self.player.x, self.player.z):
                self._transition_tomb_room(0, entry_dir="S")
                self.set_toast("Return Portal activated — warped back to Room 01 (Sunlit Vestibule)!", 3.2)
                return
            near_door = self.tomb_scene.active_world.find_nearby_door(self.player.x, self.player.z)
            if near_door is not None:
                direction, target_id = near_door
                if target_id == OVERWORLD_EXIT_ID:
                    self.exit_tomb()
                else:
                    self._transition_tomb_room(target_id, entry_dir=DIR_OPPOSITE[direction])
                return
            if find_nearby_deposit(self.player.x, self.player.z, self.active_deposits, include_depleted=True) is not None:
                self._handle_mine_button()
            return

        if self.current_zone == "tavern":
            if self.tavern_data.is_near_exit(self.player.x, self.player.y, self.player.z):
                self.exit_tavern()
                return
            near_door = self.tavern_data.find_nearby_door(self.player.x, self.player.y, self.player.z)
            if near_door is not None:
                was_locked = near_door.is_locked and not near_door.is_open
                now_open, reaction = self.tavern_data.toggle_door(near_door, sim_time=self.elapsed)
                if was_locked and not now_open:
                    self.set_toast(reaction or f"{near_door.label} door is locked.", 3.0)
                else:
                    state_lbl = "Opened" if now_open else "Closed"
                    self.set_toast(f"{state_lbl} {near_door.label} door", 2.0)
                if reaction:
                    guest = next((n for n in self.tavern_data.npcs if n.room_number == near_door.room_number), None)
                    if guest is not None:
                        self.mmo.push_dialogue(guest.name, "Tavern", reaction, rgb=(248, 224, 168))
                return
            near_win = self.tavern_data.find_nearby_window(self.player.x, self.player.y, self.player.z, radius=2.05)
            if near_win is not None:
                now_open = self.tavern_data.toggle_window_curtain(near_win)
                verb = "Opened" if now_open else "Drew"
                self.set_toast(f"{verb} Room {near_win.room_number} window curtains", 2.0)
                return
            near_bed = self.tavern_data.find_nearby_bed(self.player.x, self.player.y, self.player.z)
            if near_bed is not None:
                self._try_sleep_in_room(near_bed)
                return
            near_chest = self.tavern_data.find_nearby_chest(self.player.x, self.player.y, self.player.z)
            if near_chest is not None:
                self._try_open_room_chest(near_chest)
                return
            near_npc = self.tavern_data.find_nearby_npc(self.player.x, self.player.y, self.player.z)
            if near_npc is not None:
                line = self.tavern_data.talk_to_npc(
                    near_npc,
                    self.player.x,
                    self.player.z,
                    self.elapsed,
                    player_weapon_drawn=self.combat.weapon_drawn,
                )
                self.mmo.push_dialogue(near_npc.name, "Tavern", line, rgb=(255, 228, 152))
                self.set_toast(f'{near_npc.name}: "{line}"', 4.2)
                return
            if self.tavern_data.is_near_notice_board(self.player.x, self.player.y, self.player.z):
                self.notice_board_ui.open(self.profile.emergence)
                return
            if self.tavern_data.is_near_dice_table(self.player.x, self.player.y, self.player.z):
                self.start_tavern_dice()
                return
            if self.tavern_data.is_near_darts_lane(self.player.x, self.player.y, self.player.z):
                self.start_tavern_darts()
            return

        # Overworld priority: Tavern / Dungeon Entrance -> Nearby Ore Deposit -> Nearby Water
        if self.current_zone == "library":
            if self.history_book_ui.is_open:
                self.history_book_ui.close()
                return
            if self.library_data.is_near_exit(self.player.x, self.player.z):
                self.exit_library()
                return
            if self.library_data.is_near_chronicle_lectern(self.player.x, self.player.z):
                self.history_book_ui.open(self.world_history)
                return
            near_lib_npc = self.library_data.find_nearby_npc(self.player.x, self.player.z)
            if near_lib_npc is not None:
                done_msgs = self.profile.emergence.record_message_delivery(near_lib_npc.npc_id, near_lib_npc.name)
                if done_msgs:
                    notice = done_msgs[0]
                    line = f"Ah, thank you for bringing {notice.author}'s '{notice.title}'! I'll tend to it right away."
                    self.persist()
                    self.set_toast(f"Delivered '{notice.title}' to {near_lib_npc.name}! Claim reward at The Pinecrest Inn.", 4.2)
                else:
                    line = near_lib_npc.next_dialogue_line()
                near_lib_npc.chat_text = line
                near_lib_npc.chat_until = self.elapsed + 5.5
                self.mmo.push_dialogue(near_lib_npc.name, "Crownwatch Library", line, rgb=(216, 232, 255))
                return
            return

        if self.current_zone == "temple":
            if self.cleric_dialog_ui.is_open:
                self.cleric_dialog_ui.close()
                return
            if self.temple_data.is_near_exit(self.player.x, self.player.z):
                self.exit_temple()
                return
            near_cleric = self.temple_data.find_nearby_npc(self.player.x, self.player.z)
            if near_cleric is not None:
                done_msgs = self.profile.emergence.record_message_delivery(near_cleric.npc_id, near_cleric.name)
                if done_msgs:
                    notice = done_msgs[0]
                    line = f"Blessings upon you for delivering {notice.author}'s '{notice.title}'!"
                    near_cleric.chat_text = line
                    near_cleric.chat_until = self.elapsed + 5.5
                    self.mmo.push_dialogue(near_cleric.name, "Crownwatch Temple", line, rgb=(214, 234, 255))
                    self.persist()
                    self.set_toast(f"Delivered '{notice.title}' to {near_cleric.name}! Claim reward at The Pinecrest Inn.", 4.2)
                self.cleric_dialog_ui.open()
                return
            return

        if self.world_data.is_near_tavern_entrance(self.player.x, self.player.z):
            self.enter_tavern()
            return
        if self.world_data.is_near_library_entrance(self.player.x, self.player.z):
            self.enter_library()
            return
        if self.world_data.is_near_temple_entrance(self.player.x, self.player.z):
            self.enter_temple()
            return
        if self.world_data.is_near_tomb_entrance(self.player.x, self.player.z):
            self.enter_tomb(theme="sun_tomb")
            return
        if self.world_data.is_near_caverns_entrance(self.player.x, self.player.z):
            self.enter_tomb(theme="echoing_caverns")
            return
        if self.world_data.is_near_vault_entrance(self.player.x, self.player.z):
            self.enter_tomb(theme="ancient_vault")
            return
        if self.world_data.is_near_keep_entrance(self.player.x, self.player.z):
            self.enter_tomb(theme="shattered_keep")
            return
        if self.world_data.is_near_grotto_entrance(self.player.x, self.player.z):
            self.enter_tomb(theme="smugglers_grotto")
            return
        if self.world_data.is_near_sanctum_entrance(self.player.x, self.player.z):
            self.enter_tomb(theme="sporecap_sanctum")
            return
        if find_nearby_deposit(self.player.x, self.player.z, self.world_data.ore_deposits, include_depleted=True) is not None:
            self._handle_mine_button()
            return
        if find_nearby_herb(self.player.x, self.player.z, self.world_data.herb_nodes, include_depleted=False) is not None:
            self._handle_herb_button()
            return
        if find_cast_target(self.player.x, self.player.z, self.player.facing_deg, self.world_data) is not None:
            self._handle_fish_button()
            return

    def try_pitch_camp(self) -> bool:
        """Pitch a 3D camp ~2.85u ahead, or pack up an adjacent player-placed campfire."""
        if self.current_zone == "tavern":
            self.set_toast("No need to pitch a tent — there are warm beds upstairs!", 2.4)
            return False
        if self.current_zone == "library":
            self.set_toast("No need to pitch a tent inside Crownwatch Library!", 2.4)
            return False
        if self.current_zone == "tomb":
            self.set_toast("Can't pitch a camp inside the Sunken Sun Tomb!", 2.4)
            return False
        if self.is_profession_busy:
            self.set_toast("Finish your current activity before pitching camp!", 2.2)
            return False

        # If standing right next to one of the player's own camps, dissipate/pack it up!
        nearest_idx: int | None = None
        nearest_dist = 4.4
        for idx, camp in enumerate(self.profile.player_camps):
            d = math.hypot(self.player.x - float(camp["x"]), self.player.z - float(camp["z"]))
            if d < nearest_dist:
                nearest_dist = d
                nearest_idx = idx
        if nearest_idx is not None:
            camp = self.profile.player_camps.pop(nearest_idx)
            fire_xy = self.world_scene.remove_player_camp(camp["x"], camp["z"])
            if fire_xy is not None:
                self.atmo.remove_campfire_light(fire_xy[0], fire_xy[1])
            self.persist()
            self.set_toast("Campfire dissipated and camp packed up.", 2.6)
            return True

        rad = math.radians(self.player.facing_deg)
        cx = self.player.x + math.sin(rad) * 2.85
        cz = self.player.z + math.cos(rad) * 2.85

        all_players = [(self.player.x, self.player.z)] + [(p.x, p.z) for p in self.mmo.players]
        ok, reason, cy = self.world_data.validate_camp_spot(cx, cz, player_positions=all_players)
        if not ok:
            self.set_toast(reason, 2.6)
            return False

        camp_yaw = (self.player.facing_deg + 180.0) % 360.0
        fx, fy, fz = self.world_scene.spawn_player_camp(cx, cy, cz, yaw_deg=camp_yaw)
        self.atmo.add_campfire_light(fx, fy, fz)

        self.profile.player_camps.append(
            {"x": round(cx, 2), "z": round(cz, 2), "yaw_deg": round(camp_yaw, 1), "unattended_hours": 0.0}
        )
        self.persist()
        self.mmo.notify_local_player_camp(cx, cz)
        b_lbl = BIOME_DISPLAY_NAMES.get(dominant_biome(cx, cz), "the wilds").title()
        self.world_history.record(f"You pitched an Explorer Camp in {b_lbl}.", category="travel")
        self.set_toast("Explorer Camp pitched!", 2.8)
        return True

    def _check_landmarks(self) -> None:
        if self.current_zone != "overworld":
            return
        px, pz = self.player.x, self.player.z
        valid_ids = {lm.id for lm in self.world_data.landmarks}
        for lm in self.world_data.landmarks:
            if lm.id in self.profile.discovered_landmarks:
                continue
            dx, dz = px - lm.x, pz - lm.z
            if dx * dx + dz * dz <= lm.radius * lm.radius:
                self.profile.discovered_landmarks.add(lm.id)
                self.persist()
                found_count = len(self.profile.discovered_landmarks & valid_ids)
                self.set_toast(
                    f"* Discovered: {lm.name} ({found_count}/{len(self.world_data.landmarks)})",
                    3.6,
                )

    def save_screenshot(self, custom_path: str | None = None) -> Path:
        from panda3d.core import Filename

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        out_p = Path(custom_path).resolve() if custom_path else Path(f"mesa-{stamp}.png").resolve()
        application.base.screenshot(namePrefix=Filename.from_os_specific(str(out_p)), defaultFilename=False)
        return out_p

    def handle_input(self, key: str) -> None:
        if key == "f8":
            self.trigger_quick_restart()
            return
        if self.tavern_darts.is_active:
            if key == "escape":
                self.stop_tavern_darts()
            elif key in ("1", "2", "3", "4") and self.tavern_darts.state == TavernDartsSession.WAGER:
                ok, msg = self.tavern_darts.select_wager_index(int(key) - 1, self.profile.currency)
                if msg:
                    self.set_toast(msg, 2.0)
            elif key in ("space", "enter", "return", "left mouse down"):
                was_wager = self.tavern_darts.state == TavernDartsSession.WAGER
                ok, msg = self.tavern_darts.trigger_action(self.profile.currency)
                if was_wager and ok:
                    self.persist()
                    self.inventory_ui.refresh_currency()
                elif msg:
                    self.set_toast(msg, 2.2)
            elif key == "p":
                out_p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {out_p.name}")
            return

        if self.tavern_dice.is_active:
            if key == "escape":
                self.stop_tavern_dice()
            elif key in ("1", "2", "3", "4", "5"):
                idx = int(key) - 1
                if self.tavern_dice.state == TavernDiceSession.WAGER and idx < 4:
                    ok, msg = self.tavern_dice.select_wager_index(idx, self.profile.currency)
                    if msg:
                        self.set_toast(msg, 2.0)
                elif self.tavern_dice.state == TavernDiceSession.PLAYER_HOLD:
                    self.tavern_dice.toggle_hold(idx)
            elif key in ("space", "enter", "return"):
                if self.tavern_dice.state == TavernDiceSession.WAGER:
                    ok, msg = self.tavern_dice.confirm_wager_and_roll(self.profile.currency)
                    if ok:
                        self.persist()
                        self.inventory_ui.refresh_currency()
                    elif msg:
                        self.set_toast(msg, 2.4)
                elif self.tavern_dice.state == TavernDiceSession.PLAYER_HOLD:
                    self.tavern_dice.finish_player_turn()
                elif self.tavern_dice.state == TavernDiceSession.SHOWDOWN:
                    self.tavern_dice.play_again(self.profile.currency)
            elif key == "p":
                out_p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {out_p.name}")
            return

        if self.history_book_ui.is_open:
            self.history_book_ui.handle_input(key)
            return
        if self.cleric_dialog_ui.is_open:
            self.cleric_dialog_ui.handle_input(key)
            return

        if self.inn_lodging_ui.is_open:
            if key == "escape":
                self.inn_lodging_ui.close()
            elif key == "1":
                ok, rm_num, msg = self.tavern_data.rent_room_for_night(self.profile.currency)
                if ok:
                    if rm_num is not None:
                        self.world_history.record(f"You rented Room {rm_num} for the night at The Pinecrest Inn.", category="inn")
                    self.persist()
                    self.inventory_ui.refresh_currency()
                    self.inn_lodging_ui.refresh(self.tavern_data, self.profile.currency)
                inn = next((n for n in self.tavern_data.npcs if n.role == "innkeeper"), None)
                if inn is not None:
                    inn.chat_text = msg
                    inn.chat_until = self.elapsed + 5.5
                    self.mmo.push_dialogue(inn.name, "Tavern", msg, rgb=(255, 228, 152))
                self.set_toast(msg, 3.8)
            elif key == "2":
                ok, rm_num, msg = self.tavern_data.buy_permanent_room(self.profile.currency)
                if ok and rm_num is not None:
                    self.profile.owned_tavern_room = rm_num
                    self.profile.emergence.record_event(f"You purchased the permanent deed to Room {rm_num} at The Pinecrest Inn")
                    self.persist()
                    self.inventory_ui.refresh_currency()
                    self.inn_lodging_ui.refresh(self.tavern_data, self.profile.currency)
                inn = next((n for n in self.tavern_data.npcs if n.role == "innkeeper"), None)
                if inn is not None:
                    inn.chat_text = msg
                    inn.chat_until = self.elapsed + 5.5
                    self.mmo.push_dialogue(inn.name, "Tavern", msg, rgb=(255, 228, 152))
                self.set_toast(msg, 4.2)
            elif key == "3":
                # Supply Bramwell's Inn Pantry using your most recent discovered fish or herb!
                em = self.profile.emergence
                prefer_kind = "fish" if em.pantry.fish <= em.pantry.herbs else "herbs"
                fish_ids = {sp.id: sp.name for sp in FISH_CATALOG}
                from assets.professions.herbalism import HERB_CATALOG
                herb_ids = {h.id: h.name for h in HERB_CATALOG}
                owned_fish = [fish_ids[k] for k, rec in self.profile.catalog.items() if rec.discovered and k in fish_ids]
                owned_herbs = [herb_ids[k] for k, rec in self.profile.catalog.items() if rec.discovered and k in herb_ids]
                chosen_kind = prefer_kind
                if chosen_kind == "fish" and not owned_fish and owned_herbs:
                    chosen_kind = "herbs"
                elif chosen_kind == "herbs" and not owned_herbs and owned_fish:
                    chosen_kind = "fish"
                pool = owned_fish if chosen_kind == "fish" else owned_herbs
                if not pool:
                    msg = "Catch a fish or gather a wild herb first to supply Bramwell's pantry!"
                else:
                    specimen = pool[-1]
                    pay, new_sp = em.pantry.deliver_supply(chosen_kind, specimen, self.profile.currency)
                    em.record_event(f"You supplied fresh {specimen} to The Pinecrest Inn for {new_sp}")
                    self.persist()
                    self.inventory_ui.refresh_currency()
                    self.inn_lodging_ui.refresh(self.tavern_data, self.profile.currency)
                    msg = f"Sold fresh {specimen} for +{pay}c! Tonight's Special: {new_sp}"
                inn = next((n for n in self.tavern_data.npcs if n.role == "innkeeper"), None)
                if inn is not None:
                    inn.chat_text = msg
                    inn.chat_until = self.elapsed + 5.5
                    self.mmo.push_dialogue(inn.name, "Tavern", msg, rgb=(166, 244, 184))
                self.set_toast(msg, 4.0)
            return

        if self.stash_ui.is_open:
            if key in ("escape", "i"):
                self.stash_ui.close()
            return

        if self.notice_board_ui.is_open:
            if key in ("escape", "f"):
                self.notice_board_ui.close()
            elif key in ("1", "2", "3"):
                ok, msg = self.profile.emergence.claim_notice(int(key) - 1, self.profile.currency)
                if ok:
                    self.persist()
                    self.inventory_ui.refresh_currency()
                    self.notice_board_ui.refresh(self.profile.emergence)
                self.set_toast(msg, 3.6)
            return

        if key == "escape":
            if self.show_fast_travel:
                self.toggle_fast_travel()
                return
            if self.catch_book.is_open:
                self.toggle_catch_book()
                return
            if self.full_map.is_open:
                self.toggle_full_map()
                return
            if self.inventory_ui.is_open:
                self.inventory_ui.close()
                return
            if self.show_help:
                self.show_help = False
                self.help_root.enabled = False
                return
            if self.mmo_vis.is_chat_expanded:
                self.mmo_vis.set_chat_mode("compact")
                self.set_toast("Chat: Compact", 1.4)
                return
            self.persist()
            application.quit()
            return

        if key == "u":
            self.toggle_fast_travel()
            return

        if self.show_fast_travel:
            if key in ("up arrow", "w"):
                self._ft_selected = (self._ft_selected - 2) % len(self._ft_keys)
                self._refresh_fast_travel_ui()
            elif key in ("down arrow", "s"):
                self._ft_selected = (self._ft_selected + 2) % len(self._ft_keys)
                self._refresh_fast_travel_ui()
            elif key in ("left arrow", "a"):
                self._ft_selected = (self._ft_selected - 1) % len(self._ft_keys)
                self._refresh_fast_travel_ui()
            elif key in ("right arrow", "d"):
                self._ft_selected = (self._ft_selected + 1) % len(self._ft_keys)
                self._refresh_fast_travel_ui()
            elif key in ("enter", "return", "space"):
                self._select_fast_travel(self._ft_keys[self._ft_selected])
            return

        if key == "c":
            self.toggle_catch_book()
            return

        if self.catch_book.is_open:
            if key in ("up arrow", "w"):
                self.catch_book.move_selection(-1)
            elif key in ("down arrow", "s"):
                self.catch_book.move_selection(1)
            elif key == "1":
                self.catch_book.set_tab("fishing")
            elif key == "2":
                self.catch_book.set_tab("mining")
            elif key == "3":
                self.catch_book.set_tab("herbalism")
            elif key == "tab":
                self.catch_book.toggle_shiny_display()
            elif key == "p":
                p = self.save_screenshot()
                print(f"Saved Catch Book screenshot: {p}")
            return

        if key in ("m", "tab"):
            self.cycle_map_mode()
            return

        if self.full_map.is_open:
            if key == "p":
                out_p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {out_p.name}")
            return

        if key in ("h", "?", "/"):
            self.show_help = not self.show_help
            self.help_root.enabled = self.show_help
            return

        if key == "f1":
            self.show_hud = not self.show_hud
            self.hud_root.enabled = self.show_hud
            return

        if key == "i":
            self.toggle_inventory()
            return

        if key == "right mouse down":
            handled_buff, cancelled_buff = self.buff_bar_ui.handle_right_click(self.player_effects)
            if handled_buff:
                if cancelled_buff is not None:
                    self.player_aura_vis.update(
                        self.player_effects,
                        self.player.x,
                        self.player.y,
                        self.player.z,
                        self.elapsed,
                        visible=(not self.catch_book.is_open and not self.full_map.is_open),
                    )
                    self.set_toast(f"Removed {cancelled_buff.name}.", 2.0)
                return
            if self.inventory_ui.is_open:
                self.inventory_ui.handle_right_click()
                return

        if self.show_help:
            return

        if key == "f":
            self._handle_contextual_action()
        elif key == "r" and self.current_zone == "tavern":
            near_npc = self.tavern_data.find_nearby_npc(self.player.x, self.player.y, self.player.z)
            if near_npc is not None and near_npc.role == "innkeeper":
                self.inn_lodging_ui.open(self.tavern_data, self.profile.currency)
            elif near_npc is not None and near_npc.floor == 1:
                self.start_tavern_dice(opponent=near_npc)
            elif self.tavern_data.is_near_dice_table(self.player.x, self.player.y, self.player.z):
                self.start_tavern_dice()
        elif key in ("j", "left mouse down"):
            if key == "left mouse down" and (
                self.inventory_ui.is_pointer_over()
                or self.mmo_vis.is_pointer_over_chat()
                or self.overworld_minimap.is_pointer_over()
                or self.tomb_minimap.is_pointer_over()
                or self.health_bar_ui.is_pointer_over()
                or self.buff_bar_ui.is_pointer_over()
            ):
                return
            self._handle_attack_button()
        elif key == "b":
            self.try_pitch_camp()
        elif key == "y":
            if self.current_zone == "tomb":
                self.set_toast("Your echo rings softly through the ancient sandstone hall...", 2.2)
            elif self.current_zone == "tavern":
                wave_msg, replies = self.tavern_data.wave_at_npcs(
                    self.player.x, self.player.y, self.player.z, self.elapsed
                )
                for npc, line in replies:
                    self.mmo.push_dialogue(npc.name, "Tavern", line, rgb=(255, 228, 152))
                self.set_toast(wave_msg, 2.6)
            else:
                wave_msg = self.mmo.notify_local_player_wave(self.player.x, self.player.z)
                if not self.is_profession_busy and self.player.grounded:
                    self.player.update_physics(0.0, 0.0, 0.0, self.cam_rig.yaw_deg, False, True)
                self.set_toast(wave_msg, 2.2)
        elif key == "z":
            drawn = self.combat.toggle_sheath()
            self.set_toast("Weapon Drawn" if drawn else "Weapon Sheathed", 1.6)
        elif key == "g":
            mode = self.mmo_vis.cycle_chat_mode()
            lbl = {"compact": "Compact", "expanded": "Expanded", "off": "Hidden"}.get(mode, mode.title())
            self.set_toast(f"Chat: {lbl}", 1.8)
        elif key == "k":
            tab = self.mmo_vis.cycle_chat_tab()
            self.set_toast(f"Chat Tab: {tab.title()}", 1.4)
        elif key == "space":
            if self.fishing.state == FishingSession.BITE:
                self._handle_fish_button()
            elif self.mining.state == MiningSession.STRIKE:
                self._handle_mine_button()
            elif not self.is_profession_busy:
                self.player.update_physics(0.0, 0.0, 0.0, self.cam_rig.yaw_deg, False, True)
        elif key == "v":
            lbl = self.cam_rig.cycle_mode()
            self.set_toast(f"Camera: {lbl}")
        elif key == "n":
            next_idx = 0
            for idx, (hr, _) in enumerate(TIME_PRESETS):
                if hr > self.time_of_day + 0.4:
                    next_idx = idx
                    break
            self.time_of_day, lbl = TIME_PRESETS[next_idx]
            self.set_toast(f"Sky: {lbl} ({_format_clock(self.time_of_day)})")
        elif key == "t":
            self.time_speed_idx = (self.time_speed_idx + 1) % len(TIME_SPEEDS)
            self.set_toast(f"Day/Night Cycle: {TIME_SPEEDS[self.time_speed_idx][1]}")
        elif key in ("+", "=", "scroll up"):
            self.cam_rig.adjust_zoom(1.12)
        elif key in ("-", "_", "scroll down"):
            self.cam_rig.adjust_zoom(1.0 / 1.12)
        elif key == "p":
            out_p = self.save_screenshot()
            self.set_toast(f"Saved screenshot: {out_p.name}")
        elif key == "x":
            self.profile.show_enemy_health_bars = not self.profile.show_enemy_health_bars
            self.persist()
            state = "ON" if self.profile.show_enemy_health_bars else "OFF"
            self.set_toast(f"Enemy Health Bars: {state}", 2.0)
        elif key == "f5":
            self.trigger_manual_update()

    def trigger_quick_restart(self) -> None:
        """Persist current profile and relaunch the game process immediately (for fast local dev iteration)."""
        if self._pending_restart_timer is not None:
            return
        self.set_toast("Restarting mesa-adventure...", 2.0)
        self._pending_restart_timer = 0.12

    def trigger_manual_update(self) -> None:
        """Ad-hoc manual update check: pulls latest `origin/main` if clean and restarts on update."""
        if self._pending_restart_timer is not None:
            return
        if self.updater.is_running:
            self.set_toast("Update check already in progress...", 2.2)
            return
        self.persist()
        if self.updater.start():
            self.set_toast("Checking for updates on origin/main...", 4.0)

    def _compute_contextual_hint(self) -> tuple[str, tuple[int, int, int], tuple[int, int, int]] | None:
        """Return (label, text_rgb, bg_rgb) for the closest interactable object, or None."""
        if self.is_profession_busy or self.show_help or self.full_map.is_open:
            return None

        if self.current_zone == "tomb":
            if self.tomb_scene.active_world.is_near_return_portal(self.player.x, self.player.z):
                return "[F] Return Portal -> Entrance (Room 01)", (148, 244, 255), (18, 38, 52)
            near_door = self.tomb_scene.active_world.find_nearby_door(self.player.x, self.player.z)
            if near_door is not None:
                direction, target_id = near_door
                if target_id == OVERWORLD_EXIT_ID:
                    exit_dest = (
                        "Dwarven Mountains"
                        if self.active_dungeon_theme == "echoing_caverns"
                        else (
                            "Obsidian Caldera"
                            if self.active_dungeon_theme == "ancient_vault"
                            else (
                                "Petrified Badlands"
                                if self.active_dungeon_theme == "shattered_keep"
                                else (
                                    "Coral Cove"
                                    if self.active_dungeon_theme == "smugglers_grotto"
                                    else ("Mushroom Hollow" if self.active_dungeon_theme == "sporecap_sanctum" else "Red-Rock Mesa")
                                )
                            )
                        )
                    )
                    return f"[F] Exit to {exit_dest}", (255, 224, 134), (48, 32, 18)
                tgt = self.tomb_dungeon.get_room(target_id)
                dest_lbl = f"Room {target_id + 1:02d}" if tgt.visited else "Unexplored"
                return f"[F] {DIR_LABELS[direction]} Door -> {dest_lbl}", (166, 242, 224), (24, 38, 36)
            return None

        if self.current_zone == "tavern":
            if (
                self.tavern_dice.is_active
                or self.tavern_darts.is_active
                or self.inn_lodging_ui.is_open
                or self.stash_ui.is_open
                or self.notice_board_ui.is_open
            ):
                return None
            if self.tavern_data.is_near_exit(self.player.x, self.player.y, self.player.z):
                return "[F] Exit to Emerald Valley", (255, 224, 134), (48, 32, 18)
            near_door = self.tavern_data.find_nearby_door(self.player.x, self.player.y, self.player.z)
            if near_door is not None:
                if near_door.is_locked and not near_door.is_open:
                    return f"[F] Try {near_door.label} Door (Locked)", (246, 178, 128), (52, 28, 22)
                verb = "Close" if near_door.is_open else "Open"
                tag = " (Yours)" if near_door.room_number in (self.tavern_data.owned_room_number, self.tavern_data.rented_room_number) else ""
                return f"[F] {verb} {near_door.label}{tag} Door", (246, 214, 138), (46, 30, 20)
            near_win = self.tavern_data.find_nearby_window(self.player.x, self.player.y, self.player.z, radius=2.05)
            if near_win is not None:
                verb = "Draw" if near_win.curtain_open else "Open"
                return f"[F] {verb} Curtains (Room {near_win.room_number})", (196, 232, 255), (28, 38, 52)
            near_bed = self.tavern_data.find_nearby_bed(self.player.x, self.player.y, self.player.z)
            if near_bed is not None:
                return f"[F] Sleep in Bed (Room {near_bed.room_number})", (168, 228, 255), (24, 38, 52)
            near_chest = self.tavern_data.find_nearby_chest(self.player.x, self.player.y, self.player.z)
            if near_chest is not None:
                if near_chest.room_number == self.tavern_data.owned_room_number:
                    return f"[F] Open Personal Stash (Room {near_chest.room_number})", (255, 224, 134), (52, 36, 18)
                return f"[F] Inspect Chest (Room {near_chest.room_number})", (224, 212, 186), (42, 32, 24)
            near_npc = self.tavern_data.find_nearby_npc(self.player.x, self.player.y, self.player.z)
            if near_npc is not None:
                if near_npc.role == "innkeeper":
                    return f"[F] Talk to {near_npc.name}  |  [R] Rooms & Lodging", (255, 234, 166), (48, 30, 18)
                if near_npc.floor == 1:
                    return f"[F] Talk to {near_npc.name}  |  [R] Play Dice", (255, 234, 166), (42, 28, 18)
                return f"[F] Talk to {near_npc.name} ({near_npc.title})", (255, 234, 166), (42, 28, 18)
            if self.tavern_data.is_near_notice_board(self.player.x, self.player.y, self.player.z):
                return "[F] Read Tavern Notice Board", (255, 224, 134), (48, 32, 18)
            if self.tavern_data.is_near_dice_table(self.player.x, self.player.y, self.player.z):
                opp = self.tavern_data.pick_dice_opponent(self.player.x, self.player.z)
                return f"[F] Play Tavern Dice vs {opp.name}", (166, 244, 184), (24, 46, 30)
            if self.tavern_data.is_near_darts_lane(self.player.x, self.player.y, self.player.z):
                return "[F] Play Tavern Darts (Under-Stairs Corridor)", (255, 214, 134), (48, 28, 22)
            return None

        if self.current_zone == "library":
            if self.history_book_ui.is_open:
                return None
            if self.library_data.is_near_exit(self.player.x, self.player.z):
                return "[F] Exit to Crownwatch Village", (255, 224, 134), (48, 32, 18)
            if self.library_data.is_near_chronicle_lectern(self.player.x, self.player.z):
                return "[F] Read World History Chronicle", (255, 232, 152), (46, 30, 22)
            near_lib_npc = self.library_data.find_nearby_npc(self.player.x, self.player.z)
            if near_lib_npc is not None:
                return f"[F] Talk to {near_lib_npc.name}", (214, 232, 255), (32, 36, 56)
            return None

        if self.current_zone == "temple":
            if self.cleric_dialog_ui.is_open:
                return None
            if self.temple_data.is_near_exit(self.player.x, self.player.z):
                return "[F] Exit to Crownwatch Village", (255, 224, 134), (48, 32, 18)
            near_cleric = self.temple_data.find_nearby_npc(self.player.x, self.player.z)
            if near_cleric is not None:
                return f"[F] Ask {near_cleric.name} for a Blessing", (186, 226, 255), (28, 42, 74)
            return None

        if self.world_data.is_near_tavern_entrance(self.player.x, self.player.z):
            return "[F] Enter The Pinecrest Inn", (255, 222, 138), (52, 34, 20)

        if self.world_data.is_near_library_entrance(self.player.x, self.player.z):
            return "[F] Enter Crownwatch Library", (184, 220, 255), (28, 36, 56)

        if self.world_data.is_near_temple_entrance(self.player.x, self.player.z):
            return "[F] Enter Crownwatch Temple", (186, 228, 255), (26, 44, 78)

        if self.world_data.is_near_tomb_entrance(self.player.x, self.player.z):
            return "[F] Enter Sunken Sun Tomb", (255, 224, 134), (52, 34, 18)

        if self.world_data.is_near_caverns_entrance(self.player.x, self.player.z):
            return "[F] Enter Echoing Caverns", (142, 232, 255), (20, 34, 52)

        if self.world_data.is_near_vault_entrance(self.player.x, self.player.z):
            return "[F] Enter Ancient Tech Vault", (102, 240, 248), (18, 34, 44)

        if self.world_data.is_near_keep_entrance(self.player.x, self.player.z):
            return "[F] Enter Shattered Keep", (246, 178, 128), (48, 28, 24)

        if self.world_data.is_near_grotto_entrance(self.player.x, self.player.z):
            return "[F] Enter Smuggler's Grotto", (128, 238, 224), (20, 42, 46)

        if self.world_data.is_near_sanctum_entrance(self.player.x, self.player.z):
            return "[F] Enter Sporecap Sanctum", (255, 198, 96), (48, 28, 34)

        return None

    def _compute_profession_thought(self) -> str | None:
        """Return 'mining' or 'fishing' when near a profession node (for the overhead thought bubble)."""
        if self.is_profession_busy or self.show_help or self.full_map.is_open or self.show_fast_travel:
            return None

        if self.current_zone == "tomb":
            if self.tomb_scene.active_world.is_near_return_portal(self.player.x, self.player.z):
                return None
            if self.tomb_scene.active_world.find_nearby_door(self.player.x, self.player.z) is not None:
                return None
            dep = find_nearby_deposit(
                self.player.x,
                self.player.z,
                self.tomb_scene.active_spec.ore_deposits,
                include_depleted=False,
            )
            return "mining" if dep is not None else None

        if self.is_indoor_safe_zone:
            return None

        if (
            self.world_data.is_near_tavern_entrance(self.player.x, self.player.z)
            or self.world_data.is_near_tomb_entrance(self.player.x, self.player.z)
            or self.world_data.is_near_caverns_entrance(self.player.x, self.player.z)
            or self.world_data.is_near_vault_entrance(self.player.x, self.player.z)
            or self.world_data.is_near_keep_entrance(self.player.x, self.player.z)
            or self.world_data.is_near_grotto_entrance(self.player.x, self.player.z)
            or self.world_data.is_near_sanctum_entrance(self.player.x, self.player.z)
        ):
            return None

        if find_nearby_deposit(self.player.x, self.player.z, self.world_data.ore_deposits, include_depleted=False) is not None:
            return "mining"

        if find_nearby_herb(self.player.x, self.player.z, self.world_data.herb_nodes, include_depleted=False) is not None:
            return "herbalism"

        if find_cast_target(self.player.x, self.player.z, self.player.facing_deg, self.world_data) is not None:
            return "fishing"

        return None

    def update(self) -> None:
        dt = max(1e-4, min(0.05, utime.dt))
        self.elapsed += dt
        self.fps_ema = self.fps_ema * 0.90 + (1.0 / dt) * 0.10

        # Poll manually-triggered updater (never runs automatically)
        upd_res = self.updater.poll_result()
        if upd_res is not None:
            self.set_toast(upd_res.message, 4.5)
            if upd_res.should_restart:
                self.persist()
                self._pending_restart_timer = 2.0

        if self._pending_restart_timer is not None:
            self._pending_restart_timer -= dt
            if self._pending_restart_timer <= 0.0:
                self._pending_restart_timer = None
                self.persist()
                spawn_restarted_game(self.repo_dir)
                application.quit()
                return

        # Always regenerate ore deposits & wild herbs smoothly across overworld and tomb rooms
        tick_deposits(self.world_data.ore_deposits, dt)
        tick_deposits(self.tomb_dungeon.all_deposits, dt)
        tick_herbs(self.world_data.herb_nodes, dt)

        if self.catch_book.is_open:
            from ursina import scene

            scene.fog_density = 0.0
            self.atmo.apply_studio_lighting()
            self.catch_book.update(dt, self.elapsed)
            return

        # Advance day/night clock and decay unattended player-pitched camps (expire after 6 in-game hours away)
        rate = TIME_SPEEDS[self.time_speed_idx][0]
        if rate > 0.0:
            dt_game_hours = dt * rate
            self.time_of_day = (self.time_of_day + dt_game_hours) % 24.0
            self.world_history.advance_hours(dt_game_hours)
            self.profile.emergence.tick_game_hours(dt_game_hours)
            self.tavern_data.sync_visiting_explorer()
            if self.tavern_data.no_vacancy_hours_remaining > 0.0:
                cleared = self.tavern_data.tick_in_game_hours(dt_game_hours)
                self.profile.no_vacancy_hours_remaining = self.tavern_data.no_vacancy_hours_remaining
                if cleared:
                    self.persist()
                    if self.inn_lodging_ui.is_open:
                        self.inn_lodging_ui.refresh(self.tavern_data, self.profile.currency)
                    if self.current_zone == "tavern":
                        inn = next((n for n in self.tavern_data.npcs if n.role == "innkeeper"), None)
                        if inn is not None:
                            inn.chat_text = "Good news, travelers — rooms just opened up upstairs!"
                            inn.chat_until = self.elapsed + 5.5
                            self.mmo.push_dialogue(inn.name, "Tavern", inn.chat_text, rgb=(166, 244, 184))
                        self.set_toast("The Pinecrest Inn now has vacant rooms upstairs!", 3.2)
            if self.profile.player_camps:
                expired_camps = self.profile.tick_camps(
                    dt_game_hours,
                    self.player.x,
                    self.player.z,
                    in_overworld=(self.current_zone == "overworld"),
                )
                if expired_camps:
                    for ec in expired_camps:
                        fire_xy = self.world_scene.remove_player_camp(ec["x"], ec["z"])
                        if fire_xy is not None:
                            self.atmo.remove_campfire_light(fire_xy[0], fire_xy[1])
                    self.persist()

        if (
            not self.show_help
            and not self.full_map.is_open
            and not self.show_fast_travel
            and not self.tavern_dice.is_active
            and not self.tavern_darts.is_active
            and not self.inn_lodging_ui.is_open
            and not self.stash_ui.is_open
            and not self.notice_board_ui.is_open
            and not self.history_book_ui.is_open
            and not self.cleric_dialog_ui.is_open
        ):
            move_f = (1.0 if held_keys["w"] else 0.0) - (1.0 if held_keys["s"] else 0.0)
            move_r = (1.0 if held_keys["d"] else 0.0) - (1.0 if held_keys["a"] else 0.0)
            sprint = bool(held_keys["shift"] or held_keys["left shift"] or held_keys["right shift"])

            if self.fishing.state in (FishingSession.WAITING, FishingSession.BITE) and (abs(move_f) > 0.1 or abs(move_r) > 0.1):
                self.fishing.cancel()
            if self.mining.state in (MiningSession.CHIPPING, MiningSession.STRIKE) and (abs(move_f) > 0.1 or abs(move_r) > 0.1):
                self.mining.cancel()

            fish_msg = self.fishing.update(dt)
            if fish_msg:
                self.set_toast(fish_msg, 2.8)
            mine_msg = self.mining.update(dt)
            if mine_msg:
                self.set_toast(mine_msg, 2.8)

            busy = self.is_profession_busy
            self.player.update_physics(
                dt=dt,
                move_fwd=0.0 if busy else move_f,
                move_right=0.0 if busy else move_r,
                cam_yaw_deg=self.cam_rig.yaw_deg,
                sprint=sprint,
                jump=False,
            )
            self.cam_rig.update(dt, self.player, self.active_world, allow_input=True)
            self.fishing_vis.update(self.fishing, self.player.x, self.player.y, self.player.z, self.elapsed)
            self.mining_vis.update(self.mining, self.player.x, self.player.y, self.player.z, self.elapsed)

            combat_events = self.combat.update(
                dt,
                self.player.x,
                self.player.y,
                self.player.z,
                self.active_monsters,
                self.active_world,
                currency=self.profile.currency,
            )
            self.combat_vis.trigger_events(combat_events)
            for ev in combat_events:
                if ev.kind == "player_ko":
                    if self.current_zone == "tomb":
                        self._transition_tomb_room(0, entry_dir="S")
                    else:
                        spot = FAST_TRAVEL_SPOTS["mesa"]
                        self.player.teleport(spot.x, spot.z, spot.facing_deg)
                        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)
                    self.mmo.push_combat(ev.message, rgb=(255, 96, 88))
                elif ev.kind == "player_hurt":
                    self.mmo.push_combat(ev.message, rgb=(255, 132, 118))
                elif ev.kind == "buff":
                    self.mmo.push_combat(ev.message, rgb=(255, 118, 86))
                elif ev.kind == "coin_pickup":
                    self.persist()
                    self.inventory_ui.refresh_currency()
                    self.mmo.push_combat(f"Looted {ev.message}", rgb=(255, 224, 118))

            self.combat_vis.update(
                dt,
                self.elapsed,
                self.combat,
                self.active_monsters,
                self.player.x,
                self.player.y,
                self.player.z,
                self.player.facing_deg,
                show_sword=(self.combat.weapon_drawn and not self.is_profession_busy),
                first_person=(self.cam_rig.mode == "first_person"),
                show_ui=(self.show_hud and not self.show_help and not self.catch_book.is_open),
                show_health_bars=self.profile.show_enemy_health_bars,
            )
            self._check_landmarks()

        self.profile.emergence.tick_npc_needs(dt, self.time_of_day)
        sky = self.atmo.update(self.time_of_day, self.elapsed, Vec3(self.player.x, self.player.y, self.player.z), dt=dt)
        if self.current_zone == "tomb":
            self.tomb_scene.update(self.elapsed, self.atmo.sun_light, self.atmo.ambient_light, mining_session=self.mining)
            self.mmo_vis.update_chat_only(
                show_chat=(self.show_hud and not self.show_help and not self.catch_book.is_open and not self.full_map.is_open)
            )
        elif self.current_zone == "tavern":
            if self.tavern_dice.is_active:
                finished = self.tavern_dice.update(dt, self.profile.currency)
                if finished:
                    em = self.profile.emergence
                    opp_st = em.get_npc_state(self.tavern_dice.opponent_npc_id)
                    wager = self.tavern_dice.wager_copper
                    if self.tavern_dice.outcome == "win":
                        opp_st.adjust_purse(-wager)
                        opp_st.remember(f"lost {wager}c at Poker Dice" if wager > 0 else "lost a friendly hand of Poker Dice", mood_delta=-0.22)
                    elif self.tavern_dice.outcome == "lose":
                        opp_st.adjust_purse(wager)
                        opp_st.remember(f"won {wager}c at Poker Dice" if wager > 0 else "won a friendly hand of Poker Dice", mood_delta=0.28)
                    if em.records.record_dice_outcome(self.tavern_dice.outcome, holder="You"):
                        em.record_event(f"You set a new {em.records.dice_best_streak}-win Poker Dice streak at The Pinecrest Inn")
                    self.persist()
                    self.inventory_ui.refresh_currency()
                    opp = next((n for n in self.tavern_data.npcs if n.npc_id == self.tavern_dice.opponent_npc_id), None)
                    if opp is not None and self.tavern_dice.opponent_reaction:
                        opp.chat_text = self.tavern_dice.opponent_reaction
                        opp.chat_until = self.elapsed + 5.5
                        self.mmo.push_dialogue(opp.name, "Tavern", opp.chat_text, rgb=(255, 228, 152))
                self.tavern_dice_vis.update(dt, self.tavern_dice, self.profile.currency)
            if self.tavern_darts.is_active:
                finished_d = self.tavern_darts.update(dt, self.profile.currency)
                if finished_d:
                    em = self.profile.emergence
                    if em.records.record_darts_score(self.tavern_darts.player_score, holder="You"):
                        em.record_event(f"You set a new Pinecrest Darts record of {self.tavern_darts.player_score} points")
                    self.persist()
                    self.inventory_ui.refresh_currency()
                    self.mmo.push_dialogue(
                        "Darts",
                        "Tavern",
                        self.tavern_darts.outcome_text,
                        rgb=(255, 228, 152),
                    )
                self.tavern_darts_vis.update(dt, self.tavern_darts, self.profile.currency)
            spoken = self.tavern_data.update(
                dt,
                self.elapsed,
                self.player.x,
                self.player.y,
                self.player.z,
                player_weapon_drawn=self.combat.weapon_drawn,
            )
            for npc, line in spoken:
                self.mmo.push_dialogue(npc.name, "Tavern", line, rgb=(248, 226, 168))
            ui_ok = self.show_hud and not self.show_help and not self.catch_book.is_open and not self.full_map.is_open
            self.tavern_scene.update(
                dt,
                self.elapsed,
                self.atmo.sun_light,
                self.atmo.ambient_light,
                show_ui=ui_ok,
                player_y=self.player.y,
                time_of_day=self.time_of_day,
            )
            self.mmo_vis.update_chat_only(show_chat=(ui_ok and not self.tavern_dice.is_active and not self.tavern_darts.is_active))
        elif self.current_zone == "library":
            from ursina import scene as u_scene

            u_scene.fog_density = 0.0
            self.atmo.sun_light.color = color.rgb32(236, 212, 174)
            self.atmo.ambient_light.color = color.rgb32(158, 138, 114)
            self.library_scene.update(
                self.elapsed,
                time_of_day=self.time_of_day,
                show_ui=(not self.history_book_ui.is_open and not self.inventory_ui.is_open),
            )
            self.history_book_ui.update()
            ui_ok = self.show_hud and not self.show_help and not self.catch_book.is_open and not self.full_map.is_open
            self.mmo_vis.update_chat_only(show_chat=(ui_ok and not self.history_book_ui.is_open))
        elif self.current_zone == "temple":
            from ursina import scene as u_scene

            u_scene.fog_density = 0.0
            self.atmo.sun_light.color = color.rgb32(226, 236, 252)
            self.atmo.ambient_light.color = color.rgb32(154, 166, 188)
            self.temple_scene.update(
                self.elapsed,
                time_of_day=self.time_of_day,
                show_ui=(not self.cleric_dialog_ui.is_open and not self.inventory_ui.is_open),
            )
            ui_ok = self.show_hud and not self.show_help and not self.catch_book.is_open and not self.full_map.is_open
            self.mmo_vis.update_chat_only(show_chat=(ui_ok and not self.cleric_dialog_ui.is_open))
        else:
            ppos = (self.player.x, self.player.z)
            self.profile.emergence.tick_local_ecosystem(
                dt,
                self.player.x,
                self.player.z,
                self.world_data.monsters,
                campfires=self.world_data.campfires,
                phase_name=sky.phase_name,
            )
            self.world_scene.update(dt, self.elapsed, sky=sky, mining_session=self.mining, player_pos=ppos)
            self.mmo.update(
                dt,
                self.player.x,
                self.player.z,
                sky.phase_name,
                local_is_fishing=(self.fishing.state != FishingSession.IDLE),
            )
            self.mmo_vis.update(
                self.elapsed,
                ui_visible=(self.show_hud and not self.show_help and not self.catch_book.is_open and not self.full_map.is_open),
                player_pos=ppos,
            )

        # Tick active player spell effects (Bless, Regen, etc.), orbiting aura FX, & bottom-of-screen Buff Bar HUD
        regen_hp, expired_spells = self.player_effects.tick(dt)
        if regen_hp > 0 and self.combat.hp > 0:
            self.combat.hp = min(self.combat.max_hp, self.combat.hp + regen_hp)
        for exp_name in expired_spells:
            self.set_toast(f"{exp_name} has worn off.", 2.6)
        show_buff_hud = (
            self.show_hud
            and not self.show_help
            and not self.catch_book.is_open
            and not self.full_map.is_open
            and not self.history_book_ui.is_open
        )
        bx_a, by_a = self.health_bar_ui.buff_anchor
        self.buff_bar_ui.update(self.player_effects, show_hud=show_buff_hud, anchor_x=bx_a, anchor_y=by_a)
        self.player_aura_vis.update(
            self.player_effects,
            self.player.x,
            self.player.y,
            self.player.z,
            self.elapsed,
            visible=(not self.catch_book.is_open and not self.full_map.is_open),
        )

        # Update HUD readouts (dirty-checked to prevent Panda3D font atlas thrashing)
        if self.show_hud or self.full_map.is_open:
            self._hud_refresh_accum += dt
            if self._hud_refresh_accum >= 0.20 or not self._status_line:
                self._hud_refresh_accum = 0.0
                clk = _format_clock(self.time_of_day)
                time_part = (
                    f"RM {self.tomb_scene.current_room_id + 1:02d}/{len(self.tomb_dungeon.rooms)}"
                    if self.current_zone == "tomb"
                    else (
                        self.world_history.calendar.format_short()
                        if self.current_zone == "library"
                        else f"{clk} {sky.phase_name}"
                    )
                )
                self._status_line = (
                    f"{time_part} · {self.fps_ema:.0f} FPS · "
                    f"({int(round(self.player.x))}, {int(round(self.player.y))}, {int(round(self.player.z))})"
                )

            if self.show_hud:
                self.health_bar_ui.update(
                    self.combat.hp,
                    self.combat.max_hp,
                    rested=(self.elapsed < self.well_rested_until),
                )

            # Sporadic (every 3s) check to persist moved HUD panes only when actually relocated
            self._hud_pos_check_accum += dt
            if self._hud_pos_check_accum >= 3.0:
                self._hud_pos_check_accum = 0.0
                if self._capture_hud_positions():
                    self.persist()

            if self.full_map.is_open:
                self.full_map.update_status(self._status_line)

            show_tomb_map = self.show_hud and self.current_zone == "tomb" and not self.show_help and not self.full_map.is_open
            self.tomb_minimap.set_visible(show_tomb_map)
            if show_tomb_map:
                self.tomb_minimap.update_heading(self.player.facing_deg)

            show_ow_mini = (
                self.show_hud
                and self.current_zone == "overworld"
                and self.overworld_map_mode == "minimap"
                and not self.show_help
                and not self.full_map.is_open
            )
            self.overworld_minimap.set_visible(show_ow_mini)
            if show_ow_mini:
                self.overworld_minimap.update(
                    self.world_data,
                    self.profile,
                    self.player.x,
                    self.player.z,
                    self.player.facing_deg,
                    status_line=self._status_line,
                )

            # Active Fishing / Mining prompt or toast banner
            if self.fishing.state in (FishingSession.BITE, FishingSession.WAITING) or self.mining.state in (MiningSession.STRIKE, MiningSession.CHIPPING):
                self.banner_bg.scale = (1.08, 0.058)
                self.banner_bg.position = (0.0, 0.39)
                self.banner_text.position = (0.0, 0.39)
            if self.fishing.state == FishingSession.BITE:
                rem = max(0.0, self.fishing.bite_window - self.fishing.timer)
                bars = max(1, int(round((rem / max(0.1, self.fishing.bite_window)) * 10)))
                meter = "#" * bars + "-" * (10 - bars)
                new_b = f"!! BITE !!   PRESS [SPACE] OR [F] TO REEL!   [{meter}]"
                if self.banner_text.text != new_b:
                    self.banner_text.text = new_b
                self.banner_text.color = color.rgb32(255, 232, 92)
                self.banner_bg.color = color.rgba32(22, 34, 58, 240)
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            elif self.fishing.state == FishingSession.WAITING:
                dots = "." * (1 + int(self.fishing.timer * 2.5) % 3)
                new_b = f"FISHING: Watching the bobber{dots:<3}   ([WASD] or [F] cancel)"
                if self.banner_text.text != new_b:
                    self.banner_text.text = new_b
                self.banner_text.color = color.rgb32(176, 228, 252)
                self.banner_bg.color = color.rgba32(18, 28, 46, 232)
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            elif self.mining.state == MiningSession.STRIKE:
                rem = max(0.0, self.mining.strike_window - self.mining.timer)
                bars = max(1, int(round((rem / max(0.1, self.mining.strike_window)) * 10)))
                meter = "#" * bars + "-" * (10 - bars)
                new_b = f"!! VEIN CRACKING !!   PRESS [SPACE] OR [F] TO STRIKE!   [{meter}]"
                if self.banner_text.text != new_b:
                    self.banner_text.text = new_b
                self.banner_text.color = color.rgb32(255, 218, 86)
                self.banner_bg.color = color.rgba32(54, 32, 18, 242)
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            elif self.mining.state == MiningSession.CHIPPING and self.mining.target_deposit is not None:
                dots = "." * (1 + int(self.mining.timer * 2.5) % 3)
                new_b = f"MINING {self.mining.target_deposit.label.upper()}{dots:<3}   ([WASD] or [F] cancel)"
                if self.banner_text.text != new_b:
                    self.banner_text.text = new_b
                self.banner_text.color = color.rgb32(255, 204, 134)
                self.banner_bg.color = color.rgba32(42, 26, 18, 234)
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            elif self.elapsed < self.toast_until and self.banner_text.text:
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            else:
                self.banner_bg.enabled = False
                self.banner_text.enabled = False

            self._hint_refresh_accum += dt
            if self._hint_refresh_accum >= 0.10:
                self._hint_refresh_accum = 0.0
                self._active_thought_kind = self._compute_profession_thought()
                hint = self._compute_contextual_hint()
                if hint is not None:
                    h_lbl, t_rgb, b_rgb = hint
                    if self.hint_text.text != h_lbl:
                        self.hint_text.text = h_lbl
                    self.hint_text.color = color.rgb32(*t_rgb)
                    self.hint_bg.color = color.rgba32(b_rgb[0], b_rgb[1], b_rgb[2], 234)
                    if not self.hint_bg.enabled:
                        self.hint_bg.enabled = True
                        self.hint_text.enabled = True
                elif self.hint_bg.enabled:
                    self.hint_bg.enabled = False
                    self.hint_text.enabled = False

            self.thought_bubble.update(
                dt,
                self.elapsed,
                self._active_thought_kind,
                (self.player.x, self.player.y, self.player.z),
                first_person=(self.cam_rig.mode == "first_person"),
            )
            self.inventory_ui.update(dt)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mesa-adventure",
        description="Blocky low-poly GPU-accelerated 3D exploration, fishing, mining & tomb sandbox built with Ursina.",
    )
    p.add_argument(
        "--biome",
        choices=("mesa", "valley", "alpine", "taiga", "prairie", "dwarven", "fen", "badlands", "coast", "hollow", "caldera", "dark_forest", "crownwatch"),
        default="valley",
    )
    p.add_argument("--time", type=float, default=17.5, help="Starting 24h clock time (default: 17.5 = Mesa Sunset)")
    p.add_argument("--camera", choices=("third_person", "first_person", "isometric"), default="third_person")
    p.add_argument("--tomb", action="store_true", help="Launch directly inside the 25-room Sunken Sun Tomb")
    p.add_argument("--caverns", action="store_true", help="Launch directly inside the 25-room Echoing Caverns")
    p.add_argument("--vault", action="store_true", help="Launch directly inside the 25-room Ancient Tech Vault")
    p.add_argument("--keep", action="store_true", help="Launch directly inside the 25-room Shattered Keep")
    p.add_argument("--grotto", action="store_true", help="Launch directly inside the 25-room Smuggler's Grotto")
    p.add_argument("--sanctum", action="store_true", help="Launch directly inside the 25-room Sporecap Sanctum")
    p.add_argument("--tavern", action="store_true", help="Launch directly inside The Pinecrest Inn tavern")
    p.add_argument("--tomb-seed", type=int, default=None, help="Optional RNG seed for the 25-room roguelike tomb layout")
    p.add_argument("--catch-book", action="store_true", help="Open directly in the 3D Catch Book")
    p.add_argument("--no-save", action="store_true", help="Do not load or overwrite save.json")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    app = Ursina(
        title="mesa-adventure — Blocky 3D Exploration Sandbox",
        size=(1280, 720),
        borderless=False,
        development_mode=False,
        vsync=True,
    )
    window.exit_button.visible = False
    window.fps_counter.enabled = False
    window.entity_counter.enabled = False
    window.collider_counter.enabled = False

    Text.default_font = "VeraMono.ttf"
    Text.default_resolution = 1080 * Text.size * 2

    game = MesaUrsinaApp(args)

    globals()["update"] = game.update
    globals()["input"] = game.handle_input

    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
